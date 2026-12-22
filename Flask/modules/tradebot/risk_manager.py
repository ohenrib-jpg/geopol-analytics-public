"""
Trade-Bot Phase E — Risk Manager
Position sizing, circuit breaker, stop-loss, horizon expiry.
"""

import logging
from datetime import datetime, timedelta, timezone

from . import profiles
from .concentration import MAX_POSITIONS, driver_limit, load_drivers
from .config import INITIAL_CAPITAL, tradable

logger = logging.getLogger(__name__)

# ── Constantes ────────────────────────────────────────────────────────────
CIRCUIT_BREAKER_THRESHOLD = 0.10    # 10% drawdown = pause 24h
CIRCUIT_BREAKER_COOLDOWN_H = 24     # heures avant desactivation auto
# Plafond total commun aux deux carnets (concentration.py, decision de l'auteur du 11/11/2026 ; avant : 8) ; plafonds par
# couche du v1 relevés dans la même proportion (× 1,5 arrondi : avant 3, 4, 2), sans quoi leur somme (9) tenait le v1
# sous le plafond total
MAX_SIMULTANEOUS_BY_LAYER = {'fast': 4, 'medium': 6, 'slow': 3}
MAX_TOTAL_POSITIONS = MAX_POSITIONS
# Profils (profiles.py, addendum 105) : plafond total et part investie du profil applicable au pari ; plafonds par couche
# dans la même proportion que le plafond total (arrondis : prudent 3/4/2, équilibre 4/6/3, offensif 5/8/4)


def layer_caps(max_positions: int) -> dict:
    return {layer: round(cap * max_positions / MAX_TOTAL_POSITIONS) for layer, cap in MAX_SIMULTANEOUS_BY_LAYER.items()}

# Stop-loss par couche (% de perte max avant fermeture)
STOP_LOSS_PCT = {'fast': 3.0, 'medium': 5.0, 'slow': 8.0}

# Horizons max par couche (jours) — au-dela, fermeture automatique
HORIZON_DAYS = {'fast': 3, 'medium': 7, 'slow': 14}

# Taille des positions : regle unique du moteur v2 (risk_v2.RiskManagerV2.size), voir
# calculate_position_size ; l'ancienne regle (2 % du capital, plafond par couche) est retiree.


class RiskManager:
    """Gestionnaire de risque du portefeuille virtuel."""

    _UNREAD = object()

    def __init__(self, portfolio_manager, drivers=_UNREAD, profile=_UNREAD, ta_loader=None):
        self.pm = portfolio_manager
        # Moteurs dominants de la direction complete d'OMEGA, celle que lit le v1 (concentration.py)
        self._drivers = drivers
        # Profil de capacite, commun aux deux carnets (profiles.py)
        self._profile = profile
        self._ta_loader = ta_loader or profiles.load_ta

    def profile(self) -> dict:
        if self._profile is RiskManager._UNREAD:
            self._profile = profiles.load()
        return self._profile

    def limits(self, asset_id, action) -> dict:
        return profiles.limits(self.profile(), action, lambda: self._ta_loader(asset_id))

    def drivers(self):
        if self._drivers is RiskManager._UNREAD:
            self._drivers = load_drivers(intelligence=False)
        return self._drivers

    def can_open_position(self, asset_id, layer, action=None):
        """Verifie si on peut ouvrir une position. action (BUY/SELL) : dit si la capacite offensive s'applique.
        Retourne (ok: bool, reason: str)."""
        # Rendement ou indice de volatilité : observé, jamais négocié (décision de l'auteur du 05/12/2026, addendum 142)
        if not tradable(asset_id):
            return False, 'not_tradable'
        state = self.pm.get_state()

        # 1. Circuit breaker actif ?
        if state.get('circuit_breaker'):
            return False, 'circuit_breaker_active'

        positions = self.pm.get_open_positions()

        # 2. Deja une position ouverte sur cet actif ?
        for pos in positions:
            if pos.get('asset_id') == asset_id:
                return False, 'already_positioned'

        # 3. Limite par couche (proportionnelle au plafond total du profil applicable)
        lim = self.limits(asset_id, action)
        layer_count = sum(1 for p in positions if p.get('layer') == layer)
        max_layer = layer_caps(lim['max_positions']).get(layer, 3)
        if layer_count >= max_layer:
            return False, 'layer_limit_%s_%d' % (layer, max_layer)

        # 4. Limite totale
        if len(positions) >= lim['max_positions']:
            return False, 'max_positions_%d' % lim['max_positions']

        # 4 bis. Au plus deux positions par moteur dominant d'OMEGA (O3, 11/11/2026, concentration.py)
        limited = driver_limit(asset_id, positions, self.drivers())
        if limited:
            return False, limited

        # 5. Cash suffisant pour au moins 1 position minimale
        if state.get('cash', 0) < 100:
            return False, 'insufficient_cash'

        return True, 'ok'

    def calculate_position_size(self, price, layer, confidence=None, asset_id=None, action=None):
        """Taille de position : la regle unique du moteur v2 (audit du 2026-10-14, D-2).

        Auparavant 2 % du capital en valeur de position, sans lien avec le stop ; le v2
        risque 0,5 % du capital jusqu'au stop de la couche : ses positions etaient cinq
        fois plus grosses et les deux carnets n'etaient pas comparables. Le v1 n'a pas de
        conviction : sa confiance (0,5 a 1) module la taille comme la conviction du v2
        (de la moitie au plein risque). asset_id, action : part investie du profil applicable au pari (profiles.py).
        Retourne (quantity, position_value)."""
        from .risk_v2 import RiskManagerV2
        from .engine_v2 import V2_THRESHOLDS
        conf = 1.0 if confidence is None else max(0.0, min(1.0, float(confidence)))
        act = V2_THRESHOLDS['act']
        conviction = act + (1.0 - act) * max(0.0, min(1.0, (conf - 0.5) / 0.5))
        sized = RiskManagerV2(self.pm, drivers=None, profile=self.profile(), ta_loader=self._ta_loader).size(
            price, layer, conviction, asset_id=asset_id, action=action)
        if not sized:
            return 0.0, 0.0
        return sized['quantity'], sized['value']

    def check_circuit_breaker(self):
        """Verifie et gere le circuit breaker.
        - Si drawdown >= seuil : active le CB et ferme toutes les positions
        - Si CB actif mais > 24h : desactive
        Retourne True si CB actif (trading interdit)."""
        state = self.pm.get_state()

        if state.get('circuit_breaker'):
            # Verifier cooldown
            cb_at = state.get('cb_activated_at')
            if cb_at:
                if isinstance(cb_at, str):
                    try:
                        cb_at = datetime.fromisoformat(
                            cb_at.replace('Z', '+00:00')
                        )
                    except Exception:
                        cb_at = None

                if cb_at:
                    if cb_at.tzinfo is None:
                        cb_at = cb_at.replace(tzinfo=timezone.utc)
                    elapsed = (datetime.now(timezone.utc) - cb_at).total_seconds() / 3600
                    if elapsed >= CIRCUIT_BREAKER_COOLDOWN_H:
                        self.pm.deactivate_circuit_breaker()
                        logger.info("[RISK] Circuit breaker desactive apres %.1fh", elapsed)
                        return False

            return True

        # CB pas actif — verifier drawdown
        drawdown = state.get('drawdown_pct', 0)
        if drawdown >= CIRCUIT_BREAKER_THRESHOLD * 100:
            logger.warning(
                "[RISK] Drawdown %.1f%% >= seuil %.0f%% — CIRCUIT BREAKER",
                drawdown, CIRCUIT_BREAKER_THRESHOLD * 100
            )
            # Fermer toutes les positions
            self._close_all_positions('circuit_breaker')
            self.pm.activate_circuit_breaker()
            return True

        return False

    def check_stop_loss(self, trade, current_price):
        """Verifie si la position doit etre fermee par stop-loss.
        Retourne True si stop-loss declenche."""
        if current_price is None:
            return False

        layer = trade.get('layer', 'medium')
        max_loss_pct = STOP_LOSS_PCT.get(layer, 5.0)
        entry = trade.get('entry_price', 0)
        action = trade.get('action', 'BUY')

        if entry <= 0:
            return False

        if action == 'BUY':
            pnl_pct = ((current_price - entry) / entry) * 100
        else:  # SELL (short)
            pnl_pct = ((entry - current_price) / entry) * 100

        if pnl_pct <= -max_loss_pct:
            logger.info(
                "[RISK] Stop-loss %s %s: pnl=%.1f%% <= -%.1f%%",
                action, trade.get('asset_id', '?'), pnl_pct, max_loss_pct
            )
            return True

        return False

    def check_horizon_expiry(self, trade):
        """Verifie si la position depasse son horizon temporel.
        Retourne True si expiree."""
        layer = trade.get('layer', 'medium')
        max_days = HORIZON_DAYS.get(layer, 7)
        opened_at = trade.get('opened_at')

        if not opened_at:
            return False

        if isinstance(opened_at, str):
            try:
                opened_at = datetime.fromisoformat(
                    opened_at.replace('Z', '+00:00')
                )
            except Exception:
                return False

        if opened_at.tzinfo is None:
            opened_at = opened_at.replace(tzinfo=timezone.utc)
        age_days = (datetime.now(timezone.utc) - opened_at).days
        if age_days >= max_days:
            logger.info(
                "[RISK] Horizon expiry %s: %d jours >= %d (layer=%s)",
                trade.get('asset_id', '?'), age_days, max_days, layer
            )
            return True

        return False

    def _close_all_positions(self, reason):
        """Ferme toutes les positions ouvertes (circuit breaker)."""
        from Flask.tasks.tradebot_tasks import _get_current_price, _get_redis
        rc = _get_redis()

        positions = self.pm.get_open_positions()
        for pos in positions:
            price = _get_current_price(pos['asset_id'], rc) if rc else None
            exit_price = price or pos.get('last_mark_price') or pos['entry_price']
            self.pm.close_position(pos['id'], exit_price, reason)

        logger.warning(
            "[RISK] %d positions fermees (reason=%s)", len(positions), reason
        )
