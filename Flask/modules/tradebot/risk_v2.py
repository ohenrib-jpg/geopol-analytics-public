"""
Trade-Bot — regles de risque du moteur v2 (arbitrage du 2026-10-01).

Taille (choix 4)     : 0,5 % du capital perdu si le stop est touche, plafond 10 %
                       du capital par position, modulee par la conviction
                       (x0,5 au seuil d'action, x1 a conviction maximale).
Exposition (choix 5) : 8 positions, 50 % du capital investi au plus,
                       2 positions au plus sur un meme scenario geopolitique
                       (un sous-jacent = un identifiant : une position par actif).
Sorties (choix 6)    : retournement du signal ; stop suiveur des que le gain
                       atteint le risque initial (1R) ; horizon prolonge tant que
                       le signal tient, jusqu'au double.

v2.2 (S2) : stop et horizon au rythme de l'actif (rhythm.stop_and_horizon : 2 σ·√h,
h seances) au lieu des 3/5/8 % et 3/7/14 jours par couche, qui restent le repli
sans base d'inertie ; la taille est en outre multipliee par la part connue de la
conviction (engine_v2.knowledge_scale, audit B-1).

Le module ne lit pas les prix : l'appelant les fournit (testable hors serveur).
"""

import logging
from datetime import datetime, timezone
from typing import Dict, Optional, Tuple

from . import profiles
from .concentration import driver_limit, load_drivers
from .config import COST_MODEL, tradable
from .engine_v2 import V2_THRESHOLDS, scenario_group, size_scale
from .rhythm import stop_and_horizon
from .risk_manager import (CIRCUIT_BREAKER_THRESHOLD, HORIZON_DAYS, STOP_LOSS_PCT)

logger = logging.getLogger(__name__)

RISK_PER_TRADE = 0.005
MAX_POSITION_PCT = 0.10
# Nombre de positions et part investie : ceux du profil en vigueur (profiles.py, addendum 105), communs aux deux carnets ;
# l'equilibre vaut 12 positions et 50 %
MAX_INVESTED_PCT = profiles.PROFILES['equilibre']['max_invested_pct']
MAX_PER_SCENARIO = 2
MAX_HORIZON_FACTOR = 2


def _side(action: str) -> int:
    return 1 if action == 'BUY' else -1


def _age_days(opened_at) -> float:
    if opened_at is None:
        return 0.0
    if isinstance(opened_at, str):
        opened_at = datetime.fromisoformat(opened_at.replace('Z', '+00:00'))
    if opened_at.tzinfo is None:
        opened_at = opened_at.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - opened_at).total_seconds() / 86400.0


class RiskManagerV2:
    """Regles v2 appliquees a un carnet (PortfolioManager)."""

    _UNREAD = object()

    def __init__(self, portfolio_manager, drivers=_UNREAD, profile=_UNREAD, ta_loader=None):
        self.pm = portfolio_manager
        # Moteurs dominants de la direction « intelligence » d'OMEGA (concentration.py) ; lus a la premiere ouverture
        self._drivers = drivers
        # Profil de capacite (profiles.py) ; analyse technique de l'actif, lue seulement pour un pari dans la vague
        self._profile = profile
        self._ta_loader = ta_loader or profiles.load_ta

    def profile(self) -> dict:
        if self._profile is RiskManagerV2._UNREAD:
            self._profile = profiles.load()
        return self._profile

    def limits(self, asset_id: Optional[str], action: Optional[str]) -> dict:
        return profiles.limits(self.profile(), action, lambda: self._ta_loader(asset_id))

    def drivers(self):
        if self._drivers is RiskManagerV2._UNREAD:
            self._drivers = load_drivers(intelligence=True)
        return self._drivers

    # ── Ouverture ────────────────────────────────────────────────────────

    def can_open(self, asset_id: str, state: dict = None, positions: list = None,
                 action: Optional[str] = None) -> Tuple[bool, str]:
        """action : sens du pari (BUY/SELL), qui dit si la capacite offensive s'applique (profiles.limits)."""
        # Rendement ou indice de volatilité : observé, jamais négocié (décision de l'auteur du 05/12/2026, addendum 142)
        if not tradable(asset_id):
            return False, 'not_tradable'
        state = state or self.pm.get_state()
        if state.get('circuit_breaker'):
            return False, 'circuit_breaker_active'
        if (state.get('drawdown_pct') or 0) >= CIRCUIT_BREAKER_THRESHOLD * 100:
            return False, 'drawdown_limit'
        positions = positions if positions is not None else self.pm.get_open_positions()
        if any(p.get('asset_id') == asset_id for p in positions):
            return False, 'already_positioned'
        lim = self.limits(asset_id, action)
        if len(positions) >= lim['max_positions']:
            return False, f"max_positions_{lim['max_positions']}"
        group = scenario_group(asset_id)
        if group and sum(1 for p in positions if scenario_group(p.get('asset_id')) == group) >= MAX_PER_SCENARIO:
            return False, f'scenario_limit_{group}'
        limited = driver_limit(asset_id, positions, self.drivers())
        if limited:
            return False, limited
        equity = float(state.get('total_value') or 0)
        invested = sum(float(p.get('position_value') or 0) for p in positions)
        if equity <= 0 or invested >= equity * lim['max_invested_pct']:
            return False, 'max_invested'
        return True, 'ok'

    def size(self, price: float, layer: str, conviction: float, state: dict = None,
             positions: list = None, rhythm: Optional[dict] = None, knowledge: float = 1.0,
             asset_id: Optional[str] = None, action: Optional[str] = None) -> Dict:
        """Quantite, valeur, stop initial et risque par unite, ou {} si impossible.

        rhythm : entree rythme de l'actif (rhythm.momentum_input : 'sigma', 'sessions', 'crypto') ; sans elle, stop et
        horizon de la couche. knowledge : part connue de la conviction (1 - ignorance). asset_id, action : la part
        investie plafonnee est celle du profil applicable au pari (profiles.limits)."""
        if not price or price <= 0:
            return {}
        state = state or self.pm.get_state()
        positions = positions if positions is not None else self.pm.get_open_positions()
        equity = float(state.get('total_value') or 0)
        cash = float(state.get('cash') or 0)
        paced = stop_and_horizon((rhythm or {}).get('sigma'), (rhythm or {}).get('sessions'),
                                 bool((rhythm or {}).get('crypto')))
        stop_pct = paced['stop_pct'] if paced else STOP_LOSS_PCT.get(layer, 5.0) / 100.0
        horizon = paced['horizon_days'] if paced else HORIZON_DAYS.get(layer, 7)
        knowledge = max(0.0, min(1.0, float(knowledge if knowledge is not None else 1.0)))
        risk_amount = equity * RISK_PER_TRADE * size_scale(conviction) * knowledge
        value = risk_amount / stop_pct
        invested = sum(float(p.get('position_value') or 0) for p in positions)
        # La caisse paie aussi les couts d'entree (frais, glissement : costs.py)
        cost_rate = (COST_MODEL['fees_bps'] + COST_MODEL['slippage_bps']) / 10_000.0
        value = min(value, equity * MAX_POSITION_PCT,
                    max(0.0, equity * self.limits(asset_id, action)['max_invested_pct'] - invested),
                    cash / (1.0 + cost_rate))
        if value < 100:
            return {}
        risk_per_unit = price * stop_pct
        return {
            'quantity': value / price,
            'value': value,
            'risk_per_unit': risk_per_unit,
            'stop_pct': stop_pct * 100,
            'horizon_days': horizon,
            'paced': paced is not None,
            'knowledge': round(knowledge, 4),
        }

    @staticmethod
    def initial_stop(action: str, price: float, risk_per_unit: float) -> float:
        return price - _side(action) * risk_per_unit

    # ── Gestion des positions ouvertes ───────────────────────────────────

    def review(self, trade: dict, price: Optional[float], conv: Optional[float]) -> Dict:
        """Decide du sort d'une position : {'close': raison} ou mises a jour.

        conv : conviction v2 courante de l'actif (None si inconnue).
        """
        if price is None:
            return {}
        side = _side(trade['action'])
        entry = float(trade['entry_price'])
        layer = trade.get('layer', 'medium')
        risk = float(trade.get('risk_per_unit') or entry * STOP_LOSS_PCT.get(layer, 5.0) / 100.0)
        stop = trade.get('stop_price')
        stop = float(stop) if stop is not None else entry - side * risk
        # Horizon de base fixe a l'ouverture (v2.2 : au rythme de l'actif), sinon celui de la couche
        base_horizon = int(trade.get('horizon_base_days') or HORIZON_DAYS.get(layer, 7))
        horizon = int(trade.get('horizon_days') or base_horizon)

        # 1. Stop (initial ou suiveur)
        if side * (price - stop) <= 0:
            trailing = side * (stop - entry) > 0
            return {'close': 'trailing_stop' if trailing else 'stop_loss'}

        # 2. Retournement du signal
        if conv is not None and side * conv <= -V2_THRESHOLDS['exit']:
            return {'close': 'signal_reversal'}

        updates = {}
        # 3. Stop suiveur des 1R de gain : le stop suit le prix a une distance R
        if side * (price - entry) >= risk:
            trail = price - side * risk
            if side * (trail - stop) > 0:
                updates['stop_price'] = round(trail, 6)

        # 4. Horizon : prolonge si le signal tient encore, jusqu'au double
        age = _age_days(trade.get('opened_at'))
        if age >= horizon:
            holds = conv is not None and side * conv >= V2_THRESHOLDS['hold_extend']
            if holds and horizon < base_horizon * MAX_HORIZON_FACTOR:
                updates['horizon_days'] = min(base_horizon * MAX_HORIZON_FACTOR, horizon + base_horizon)
            else:
                return {'close': 'horizon_expiry'}
        return updates
