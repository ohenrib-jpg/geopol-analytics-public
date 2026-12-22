"""
Refuge Flow Interpreter — Quant Lab
Détecte les mouvements de flight-to-safety (équités → refuges).

Observation fondatrice : USD + Or + CHF montent ensemble pendant que
les equity baissent → les "chevronnés" sortent en cash ("Cash is King").
Le USD sert de passerelle pour se désengager des futures toxiques.
"""

import logging
from typing import Dict, List

logger = logging.getLogger(__name__)


class RefugeFlowInterpreter:
    """Analyse les flux de refuge (USD, Or, CHF, Bitcoin) vs equity."""

    # ── Seuils ──────────────────────────────────────────────────────
    # Mouvements individuels significatifs (%)
    MOVE_WATCH = 0.5
    MOVE_HIGH = 1.0
    MOVE_EXTREME = 2.0

    # Concordance : nombre de refuges en hausse simultanée
    CONCORDANCE_HIGH = 3      # 3+ refuges en hausse = flight confirmé
    CONCORDANCE_WATCH = 2     # 2 refuges en hausse = attention

    # Divergence equity-refuge (%)
    DIVERGENCE_FLIGHT = 1.5   # equity baisse + refuge monte de >1.5% combiné

    def interpret(self, refuge_data: dict) -> List[Dict]:
        """
        Analyse les flux refuge et retourne une liste de signaux.

        Args:
            refuge_data: dict avec clés :
                - usd_return: variation USD Index (%)
                - gold_return: variation Or (%)
                - chf_return: variation CHF vs EUR (%), EUR/CHF inversé
                - btc_return: variation Bitcoin (%) — anti-refuge potentiel
                - sp500_return: variation S&P 500 (%)
                - ndx_return: variation Nasdaq 100 (%)
                - vix_value: niveau VIX actuel
                - vix_change: variation VIX (%)
                - usd_5d: variation USD 5 jours (%)
                - gold_5d: variation Or 5 jours (%)
                - sp500_5d: variation S&P 500 5 jours (%)

        Returns:
            list of signal dicts
        """
        signals = []

        # FN-05 : distinguer donnee absente vs 0% reel
        usd = refuge_data.get('usd_return', 0) or 0
        gold = refuge_data.get('gold_return', 0) or 0
        chf = refuge_data.get('chf_return', 0) or 0
        btc = refuge_data.get('btc_return', 0) or 0
        sp500 = refuge_data.get('sp500_return', 0) or 0
        ndx = refuge_data.get('ndx_return', 0) or 0
        vix = refuge_data.get('vix_value', 0) or 0
        vix_chg = refuge_data.get('vix_change', 0) or 0
        _data_keys = ['usd_return', 'gold_return', 'chf_return', 'sp500_return', 'vix_value']
        _data_count = sum(1 for k in _data_keys if refuge_data.get(k) is not None)

        # ── 1. Flight to Safety — concordance refuges ──────────────
        refuges_up = []
        if usd > self.MOVE_WATCH:
            refuges_up.append(('USD', usd))
        if gold > self.MOVE_WATCH:
            refuges_up.append(('Or', gold))
        if chf > self.MOVE_WATCH:
            refuges_up.append(('CHF', chf))

        equity_down = sp500 < -self.MOVE_WATCH or ndx < -self.MOVE_WATCH

        if len(refuges_up) >= self.CONCORDANCE_HIGH and equity_down:
            names = ', '.join(f'{n} +{v:.1f}%' for n, v in refuges_up)
            signals.append({
                'signal': 'FLIGHT_TO_SAFETY_CONFIRMED',
                'severity': 'critical',
                'value': len(refuges_up),
                'badge': f'Flight to Safety ({len(refuges_up)} refuges)',
                'description': f'Flight to safety confirmé: {names} en hausse '
                               f'pendant que S&P {sp500:+.1f}%. Cash is King.',
            })
        elif len(refuges_up) >= self.CONCORDANCE_WATCH and equity_down:
            names = ', '.join(f'{n} +{v:.1f}%' for n, v in refuges_up)
            signals.append({
                'signal': 'FLIGHT_TO_SAFETY_EMERGING',
                'severity': 'high',
                'value': len(refuges_up),
                'badge': f'Flux refuge ({len(refuges_up)})',
                'description': f'Flux refuge émergent: {names} en hausse, '
                               f'S&P {sp500:+.1f}%. Surveillance renforcée.',
            })
        elif len(refuges_up) >= self.CONCORDANCE_WATCH:
            signals.append({
                'signal': 'REFUGE_ACCUMULATION',
                'severity': 'medium',
                'value': len(refuges_up),
                'badge': f'Refuges actifs ({len(refuges_up)})',
                'description': f'{len(refuges_up)} valeurs refuge en hausse simultanée. '
                               f'Pas encore de flight (equity stable).',
            })

        # ── 2. USD passerelle — Cash is King ──────────────────────
        if usd > self.MOVE_HIGH and sp500 < -self.MOVE_WATCH:
            signals.append({
                'signal': 'USD_CASH_BRIDGE',
                'severity': 'high',
                'value': round(usd, 2),
                'badge': f'USD Passerelle +{usd:.1f}%',
                'description': f'USD +{usd:.2f}% avec S&P {sp500:+.2f}%. '
                               f'Le dollar sert de passerelle de désengagement (Cash is King).',
            })

        # ── 3. Or en mode refuge ──────────────────────────────────
        if gold > self.MOVE_HIGH:
            sev = 'high' if gold > self.MOVE_EXTREME else 'medium'
            signals.append({
                'signal': 'GOLD_REFUGE_ACTIVE',
                'severity': sev,
                'value': round(gold, 2),
                'badge': f'Or +{gold:.1f}%',
                'description': f'Or en hausse de {gold:.2f}%. '
                               f'{"Mouvement fort — aversion au risque." if gold > self.MOVE_EXTREME else "Valeur refuge active."}',
            })

        # ── 4. Bitcoin — anti-refuge ou corrélé ? ─────────────────
        if btc < -self.MOVE_HIGH and len(refuges_up) >= 2:
            signals.append({
                'signal': 'BTC_RISK_OFF',
                'severity': 'medium',
                'value': round(btc, 2),
                'badge': f'BTC Risk-Off {btc:+.1f}%',
                'description': f'Bitcoin {btc:+.2f}% pendant que refuges montent. '
                               f'BTC traité comme actif risqué (risk-off).',
            })
        elif btc > self.MOVE_HIGH and gold > self.MOVE_HIGH:
            signals.append({
                'signal': 'BTC_DIGITAL_GOLD',
                'severity': 'medium',
                'value': round(btc, 2),
                'badge': f'BTC Digital Gold +{btc:.1f}%',
                'description': f'Bitcoin +{btc:.2f}% avec Or +{gold:.2f}%. '
                               f'BTC traité comme or numérique.',
            })

        # ── 5. VIX spike ──────────────────────────────────────────
        if vix_chg > 15:  # VIX monte de +15% en une séance
            signals.append({
                'signal': 'VIX_FEAR_SPIKE',
                'severity': 'critical' if vix_chg > 30 else 'high',
                'value': round(vix_chg, 1),
                'badge': f'VIX Spike +{vix_chg:.0f}%',
                'description': f'VIX en hausse de {vix_chg:.1f}% (niveau {vix:.0f}). '
                               f'{"Panique." if vix >= 30 else "Stress croissant."}',
            })

        # ── 6. Tendance 5 jours — flight persistant ───────────────
        usd_5d = refuge_data.get('usd_5d', 0) or 0
        gold_5d = refuge_data.get('gold_5d', 0) or 0
        sp_5d = refuge_data.get('sp500_5d', 0) or 0

        if usd_5d > 1.0 and gold_5d > 1.0 and sp_5d < -1.0:
            signals.append({
                'signal': 'PERSISTENT_FLIGHT_5D',
                'severity': 'critical',
                'value': round(usd_5d + gold_5d, 1),
                'badge': f'Flight 5j persistant',
                'description': f'Flight to safety persistant sur 5 jours: '
                               f'USD +{usd_5d:.1f}%, Or +{gold_5d:.1f}%, S&P {sp_5d:+.1f}%. '
                               f'Repositionnement structurel en cours.',
            })

        return signals

    def compute_refuge_score(self, refuge_data: dict, signals: list) -> dict:
        """
        Score composite de pression refuge (0-100).
        0 = risk-on total, 100 = flight to safety extrême.

        Returns:
            {score, level, components}
        """
        # Une composante sans donnée vaut None et sort de la moyenne (audit du 16/10/2026, Q4 ; avant : 0 avec son
        # poids, ce qui tirait l'indice vers « RISK-ON »)
        components = {}
        usd = refuge_data.get('usd_return')
        gold = refuge_data.get('gold_return')
        sp500 = refuge_data.get('sp500_return')
        vix = refuge_data.get('vix_value')
        _rfi_keys = ['usd_return', 'gold_return', 'sp500_return', 'vix_value']
        _rfi_data_count = sum(1 for k in _rfi_keys if refuge_data.get(k) is not None)

        # Composante 1 : mouvement USD (20%) ; Composante 2 : mouvement Or (20%)
        usd_score = None if usd is None else (min(100, abs(usd) / self.MOVE_EXTREME * 100) if usd > 0 else 0)
        gold_score = None if gold is None else (min(100, abs(gold) / self.MOVE_EXTREME * 100) if gold > 0 else 0)
        # Composante 3 : equity stress (25%)
        eq_score = None if sp500 is None else min(100, abs(min(0, sp500)) / 3.0 * 100)
        # Composante 4 : VIX (15%)
        vix_score = None if vix is None else min(100, max(0, (vix - 15) / 25 * 100))
        # Composante 5 : sévérité des signaux (20%) — lue seulement si des données ont pu en produire
        sev_weights = {'critical': 30, 'high': 18, 'medium': 8, 'low': 3}
        sig_score = None if _rfi_data_count == 0 else \
            min(100, sum(sev_weights.get(s.get('severity', 'low'), 0) for s in signals))

        parts = [('usd_flow', usd_score, 0.20), ('gold_flow', gold_score, 0.20), ('equity_stress', eq_score, 0.25),
                 ('vix_level', vix_score, 0.15), ('signal_severity', sig_score, 0.20)]
        for name, value, _w in parts:
            components[name] = round(value, 1) if value is not None else None
        known = [(v, w) for _n, v, w in parts if v is not None]
        score = min(100, round(sum(v * w for v, w in known) / sum(w for _, w in known), 1)) if known else None

        if score is None:
            level = 'UNKNOWN'
        elif score >= 70:
            level = 'FLIGHT'
        elif score >= 50:
            level = 'STRESS'
        elif score >= 30:
            level = 'CAUTION'
        elif score >= 15:
            level = 'WATCH'
        else:
            level = 'RISK-ON'

        return {
            'score': score,
            'data_available': _rfi_data_count,  # FN-05 : 0-4 composantes avec donnees
            'level': level,
            'components': components,
        }

    def format_summary(self, refuge_data: dict) -> str:
        """Résumé textuel des flux refuge."""
        import math

        def _safe(v):
            if v is None:
                return None
            try:
                return None if math.isnan(v) else v
            except (TypeError, ValueError):
                return None

        parts = []
        for key, label in [('usd_return', 'USD'), ('gold_return', 'Or'),
                           ('chf_return', 'CHF'), ('btc_return', 'BTC')]:
            val = _safe(refuge_data.get(key))
            if val is not None:
                parts.append(f"{label}: {val:+.2f}%")

        sp = _safe(refuge_data.get('sp500_return'))
        if sp is not None:
            parts.append(f"S&P: {sp:+.2f}%")

        vix = _safe(refuge_data.get('vix_value'))
        if vix is not None:
            parts.append(f"VIX: {vix:.0f}")

        return ' | '.join(parts) if parts else 'Données refuge indisponibles'
