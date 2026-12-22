"""
CarryTradeInterpreter -- Detection deterministe des signaux de carry trade.
Pas de LLM, regles pures.

Signaux detectes :
- CARRY_SPREAD_HIGH / EXTREME : differentiel de taux US-JP
- CHF_CARRY_ACTIVE : differentiel US-CH
- JPY_DEPRECIATION / APPRECIATION : variation forex JPY 5 jours
- VIX_CARRY_STRESS : VIX eleve + JPY en hausse (unwind)
- CROSS_SESSION_CONTAGION : propagation close US -> open Asie
- YIELD_CURVE_CARRY_SHIFT : variation rapide du spread 10Y-3M

Un taux directeur à 0 % (BNS depuis 2025) est une valeur réelle : les absences
se testent avec `is None`, jamais par la valeur de vérité du nombre.
"""

import logging
from datetime import datetime

logger = logging.getLogger(__name__)


class CarryTradeInterpreter:
    """Analyse les differentiels de taux, forex et correlations inter-sessions."""

    # --- Taux directeurs — dernier recours si ni la source ni la dernière valeur connue
    # (economic:carry_trade:last_rates) ne sont disponibles. Signalés comme tels.
    POLICY_RATES = {
        'BOJ': 0.50,   # Bank of Japan
        'SNB': 0.00,   # Swiss National Bank (0 % depuis juin 2025)
        'FED': 4.33,   # Federal Reserve
        'ECB': 2.25,   # European Central Bank
    }
    RATE_KEYS = {'FED': 'fed_rate', 'BOJ': 'boj_rate', 'SNB': 'snb_rate', 'ECB': 'ecb_rate'}

    # --- Seuils configurables ---
    SPREAD_HIGH_PCT = 3.5       # differentiel US-JP declenchant medium
    SPREAD_EXTREME_PCT = 4.5    # differentiel US-JP declenchant high
    CHF_SPREAD_PCT = 2.5        # differentiel US-CH
    JPY_MOVE_PCT = 2.0          # variation JPY/USD 5j significative
    VIX_STRESS_LEVEL = 25       # VIX seuil de stress carry
    CROSS_SESSION_PCT = 1.5     # amplitude propagation inter-sessions
    YIELD_SHIFT_BPS = 20        # variation spread 10Y-3M en 5j

    def _rate(self, carry_data: dict, bank: str) -> float:
        value = carry_data.get(self.RATE_KEYS[bank])
        return float(value) if value is not None else self.POLICY_RATES[bank]

    @staticmethod
    def _curve_shift_bps(carry_data: dict):
        """Variation en points de base du spread 10Y-3M sur 5 séances (même source
        pour les deux dates : ^TNX et ^IRX)."""
        now, before = carry_data.get('curve_10y_3m'), carry_data.get('curve_10y_3m_5d_ago')
        if now is None or before is None:
            return None
        return (now - before) * 100

    def interpret(self, carry_data: dict) -> list:
        """
        Analyse les donnees carry trade et retourne une liste de signaux.

        Args:
            carry_data: dict avec cles :
                - fed_rate: float (taux directeur US ou FEDFUNDS)
                - boj_rate: float (taux BOJ)
                - snb_rate: float (taux SNB)
                - usdjpy: float (cours actuel USD/JPY)
                - usdjpy_5d: float (cours il y a 5 jours)
                - usdchf: float (cours actuel USD/CHF)
                - usdchf_5d: float (cours il y a 5 jours)
                - vix: float (indice VIX)
                - curve_10y_3m: float (spread 10Y - 3 mois, en %)
                - curve_10y_3m_5d_ago: float (même spread 5 séances plus tôt)
                - sp500_close_pct: float (variation % close S&P 500)
                - nikkei_open_pct: float (variation % open Nikkei)
                - hsi_open_pct: float (variation % open Hang Seng)

        Returns:
            list de dicts: [{signal, badge, color, description, severity, value}, ...]
        """
        signals = []

        fed = self._rate(carry_data, 'FED')
        boj = self._rate(carry_data, 'BOJ')
        snb = self._rate(carry_data, 'SNB')

        # 1. Differentiel US-JP
        spread_jp = fed - boj
        if spread_jp > self.SPREAD_EXTREME_PCT:
            signals.append({
                'signal': 'CARRY_SPREAD_EXTREME',
                'badge': 'CARRY EXTREME',
                'color': '#ff5f63',
                'description': f'Differentiel US-JP extreme : {spread_jp:.2f}% — risque de denouement brutal',
                'severity': 'high',
                'value': round(spread_jp, 2),
            })
        elif spread_jp > self.SPREAD_HIGH_PCT:
            signals.append({
                'signal': 'CARRY_SPREAD_HIGH',
                'badge': 'CARRY ACTIF',
                'color': '#fbbf24',
                'description': f'Differentiel US-JP eleve : {spread_jp:.2f}% — carry trade attractif',
                'severity': 'medium',
                'value': round(spread_jp, 2),
            })

        # 2. Differentiel US-CH
        spread_ch = fed - snb
        if spread_ch > self.CHF_SPREAD_PCT:
            signals.append({
                'signal': 'CHF_CARRY_ACTIVE',
                'badge': 'CHF CARRY',
                'color': '#fbbf24',
                'description': f'Differentiel US-CH : {spread_ch:.2f}% — carry CHF actif',
                'severity': 'medium',
                'value': round(spread_ch, 2),
            })

        # 2b. Differentiel EUR carry (ECB vs BOJ et FED)
        ecb = self._rate(carry_data, 'ECB')
        spread_eur_jp = ecb - boj
        if spread_eur_jp > self.CHF_SPREAD_PCT:
            signals.append({
                'signal': 'EUR_JPY_CARRY_ACTIVE',
                'badge': 'EUR/JPY CARRY',
                'color': '#fbbf24',
                'description': f'Differentiel ECB-BOJ : {spread_eur_jp:.2f}% — carry EUR/JPY actif',
                'severity': 'medium',
                'value': round(spread_eur_jp, 2),
            })
        spread_fed_ecb = fed - ecb
        if spread_fed_ecb > self.CHF_SPREAD_PCT:
            signals.append({
                'signal': 'EUR_USD_CARRY_ACTIVE',
                'badge': 'EUR/USD CARRY',
                'color': '#60a5fa',
                'description': f'Differentiel FED-ECB : {spread_fed_ecb:.2f}% — carry EUR/USD actif (dollar fort)',
                'severity': 'medium',
                'value': round(spread_fed_ecb, 2),
            })

        # 2c. GBP carry (BoE vs BOJ)
        boe = carry_data.get('boe_rate')
        if boe is not None:
            spread_gbp_jp = boe - boj
            if spread_gbp_jp > self.CHF_SPREAD_PCT:
                signals.append({
                    'signal': 'GBP_JPY_CARRY_ACTIVE',
                    'badge': 'GBP/JPY CARRY',
                    'color': '#fbbf24',
                    'description': f'Differentiel BoE-BOJ : {spread_gbp_jp:.2f}% — carry GBP/JPY actif',
                    'severity': 'medium',
                    'value': round(spread_gbp_jp, 2),
                })

        # 3. Variation JPY/USD 5 jours
        usdjpy = carry_data.get('usdjpy')
        usdjpy_5d = carry_data.get('usdjpy_5d')
        jpy_move = None
        if usdjpy and usdjpy_5d and usdjpy_5d > 0:
            jpy_move = ((usdjpy - usdjpy_5d) / usdjpy_5d) * 100
            if jpy_move > self.JPY_MOVE_PCT:
                signals.append({
                    'signal': 'JPY_DEPRECIATION',
                    'badge': 'JPY FAIBLIT',
                    'color': '#ff5f63',
                    'description': f'Yen en baisse de {jpy_move:.1f}% sur 5j — pression carry',
                    'severity': 'high',
                    'value': round(jpy_move, 2),
                })
            elif jpy_move < -self.JPY_MOVE_PCT:
                signals.append({
                    'signal': 'JPY_APPRECIATION',
                    'badge': 'JPY REMONTE',
                    'color': '#ff5f63',
                    'description': f'Yen en hausse de {abs(jpy_move):.1f}% sur 5j — possible denouement carry',
                    'severity': 'critical',
                    'value': round(jpy_move, 2),
                })

        # 4. VIX + JPY stress (unwind en cours)
        vix = carry_data.get('vix')
        if vix and vix > self.VIX_STRESS_LEVEL and jpy_move is not None and jpy_move < -1:
            signals.append({
                'signal': 'VIX_CARRY_STRESS',
                'badge': 'UNWIND',
                'color': '#ef4444',
                'description': f'VIX {vix:.1f} + JPY en hausse — denouement carry trade probable',
                'severity': 'critical',
                'value': round(vix, 1),
            })

        # 5. Contagion inter-sessions
        sp_close = carry_data.get('sp500_close_pct')
        nk_open = carry_data.get('nikkei_open_pct')
        hsi_open = carry_data.get('hsi_open_pct')
        if sp_close is not None and nk_open is not None:
            if abs(sp_close) > self.CROSS_SESSION_PCT and sp_close * nk_open > 0:
                corr_str = 'baisse' if sp_close < 0 else 'hausse'
                signals.append({
                    'signal': 'CROSS_SESSION_CONTAGION',
                    'badge': 'CONTAGION',
                    'color': '#f97316',
                    'description': f'Propagation {corr_str} US→Asie — S&P {sp_close:+.1f}% / Nikkei {nk_open:+.1f}%',
                    'severity': 'high',
                    'value': round(sp_close, 2),
                })

        # 6. Variation rapide du spread de courbe
        delta_spread = self._curve_shift_bps(carry_data)
        if delta_spread is not None:
            if abs(delta_spread) > self.YIELD_SHIFT_BPS:
                direction = 'pentification' if delta_spread > 0 else 'aplatissement'
                signals.append({
                    'signal': 'YIELD_CURVE_CARRY_SHIFT',
                    'badge': 'COURBE SHIFT',
                    'color': '#a78bfa',
                    'description': f'{direction.capitalize()} rapide — spread 10Y-3M {delta_spread:+.0f} bps / 5j',
                    'severity': 'medium',
                    'value': round(delta_spread, 1),
                })

        return signals

    def compute_carry_pressure_index(self, carry_data: dict) -> dict:
        """
        Calcule le Carry Pressure Index (CPI) composite 0-100.

        Composantes :
          - Differentiel de taux (30%) : US-JP + US-CH normalises
          - Volatilite forex (25%) : vol realisee 5j JPY + CHF
          - Correlation inter-sessions (20%) : amplitude propagation
          - VIX stress (15%) : normalise
          - Momentum courbe taux (10%) : variation spread 10Y-3M

        Une composante sans donnée vaut None et son poids est redistribué : une
        absence de cours ne doit pas ressembler à un marché calme.

        Returns:
            dict: {score, level, components, color}
        """
        components = {}

        fed = self._rate(carry_data, 'FED')
        boj = self._rate(carry_data, 'BOJ')
        snb = self._rate(carry_data, 'SNB')

        # C1 : Differentiel de taux (30%)
        spread_jp = fed - boj
        spread_ch = fed - snb
        # Normalisation : 0% diff → 0, 6% diff → 100
        c1_jp = min(max(spread_jp / 6.0, 0), 1) * 100
        c1_ch = min(max(spread_ch / 6.0, 0), 1) * 100
        c1 = (c1_jp * 0.6 + c1_ch * 0.4)  # JPY pese plus
        components['rate_differential'] = {'score': round(c1, 1), 'weight': 30,
                                           'detail': f'US-JP {spread_jp:.2f}% | US-CH {spread_ch:.2f}%'}

        # C2 : Volatilite forex (25%)
        usdjpy = carry_data.get('usdjpy')
        usdjpy_5d = carry_data.get('usdjpy_5d')
        usdchf = carry_data.get('usdchf')
        usdchf_5d = carry_data.get('usdchf_5d')
        vol_jpy = abs((usdjpy - usdjpy_5d) / usdjpy_5d * 100) if usdjpy and usdjpy_5d and usdjpy_5d > 0 else None
        vol_chf = abs((usdchf - usdchf_5d) / usdchf_5d * 100) if usdchf and usdchf_5d and usdchf_5d > 0 else None
        # Normalisation : 0% vol → 0, 5% vol → 100
        if vol_jpy is None and vol_chf is None:
            c2 = None
            fx_detail = 'N/A'
        else:
            if vol_jpy is None or vol_chf is None:
                blended = vol_jpy if vol_jpy is not None else vol_chf
            else:
                blended = vol_jpy * 0.6 + vol_chf * 0.4
            c2 = min(max(blended / 5.0, 0), 1) * 100
            fx_detail = ' | '.join(f'{name} {v:.2f}%' for name, v in (('JPY', vol_jpy), ('CHF', vol_chf))
                                   if v is not None)
        components['forex_volatility'] = {'score': round(c2, 1) if c2 is not None else None,
                                          'weight': 25, 'detail': fx_detail}

        # C3 : Correlation inter-sessions (20%)
        sp_close = carry_data.get('sp500_close_pct')
        nk_open = carry_data.get('nikkei_open_pct')
        hsi_open = carry_data.get('hsi_open_pct')
        asia = [abs(v) for v in (nk_open, hsi_open) if v is not None]
        if sp_close is None or not asia:
            c3 = None
            cross_detail = 'N/A'
        else:
            # Si meme signe et amplitude forte → score eleve
            asia_avg = sum(asia) / len(asia)
            lead = nk_open if nk_open is not None else hsi_open
            same_sign = 1 if sp_close * lead > 0 else 0
            c3 = min(max(abs(sp_close) * asia_avg * same_sign / 4.0, 0), 1) * 100
            cross_detail = f'S&P {sp_close:+.1f}% → ' + ' / '.join(
                f'{n} {v:+.1f}%' for n, v in (('NK', nk_open), ('HSI', hsi_open)) if v is not None)
        components['cross_session'] = {'score': round(c3, 1) if c3 is not None else None,
                                       'weight': 20, 'detail': cross_detail}

        # C4 : VIX stress (15%)
        vix = carry_data.get('vix')
        if vix is None:
            c4 = None  # FN-02 : pas de fallback neutre
        else:
            # Normalisation : VIX 12 → 0, VIX 40 → 100
            c4 = min(max((vix - 12) / 28.0, 0), 1) * 100
        components['vix_stress'] = {'score': round(c4, 1) if c4 is not None else None, 'weight': 15,
                                    'detail': f'VIX {vix:.1f}' if vix is not None else 'N/A'}

        # C5 : Momentum courbe de taux (10%)
        shift = self._curve_shift_bps(carry_data)
        if shift is not None:
            c5 = min(max(abs(shift) / 50.0, 0), 1) * 100
        else:
            c5 = None
        components['yield_momentum'] = {'score': round(c5, 1) if c5 is not None else None, 'weight': 10,
                                        'detail': f'{shift:+.0f} bps / 5j (10Y-3M)' if shift is not None else 'N/A'}

        # Score composite (FN-02 : redistribue poids si composante None)
        _cparts = [(c1, 0.30), (c2, 0.25), (c3, 0.20), (c4, 0.15), (c5, 0.10)]
        _active_sum = sum(s * w for s, w in _cparts if s is not None)
        _active_w = sum(w for s, w in _cparts if s is not None)
        score = round(min(max(_active_sum / _active_w if _active_w > 0 else 0, 0), 100), 1)

        # Niveau
        if score >= 75:
            level, color = 'CRITICAL', '#ef4444'
        elif score >= 50:
            level, color = 'HIGH', '#f97316'
        elif score >= 25:
            level, color = 'MODERATE', '#fbbf24'
        else:
            level, color = 'LOW', '#4ade80'

        return {
            'score': score,
            'level': level,
            'color': color,
            'components': components,
        }

    def format_carry_summary(self, carry_data: dict) -> list:
        """Retourne un resume des metriques carry trade actuelles. La source affichée
        est celle réellement utilisée (rate_sources), y compris une valeur de secours."""
        fed = self._rate(carry_data, 'FED')
        boj = self._rate(carry_data, 'BOJ')
        snb = self._rate(carry_data, 'SNB')
        sources = carry_data.get('rate_sources') or {}

        def src(bank, default):
            if carry_data.get(self.RATE_KEYS[bank]) is None:
                return 'valeur de secours'
            return sources.get(self.RATE_KEYS[bank], default)

        summary = [
            {'name': 'Taux Fed (US)', 'value': round(fed, 2), 'unit': '%', 'source': src('FED', 'FRED')},
            {'name': 'Taux BOJ (JP)', 'value': round(boj, 2), 'unit': '%', 'source': src('BOJ', 'BOJ')},
            {'name': 'Taux SNB (CH)', 'value': round(snb, 2), 'unit': '%', 'source': src('SNB', 'FRED')},
            {'name': 'Spread US-JP', 'value': round(fed - boj, 2), 'unit': '%', 'source': 'calc'},
            {'name': 'Spread US-CH', 'value': round(fed - snb, 2), 'unit': '%', 'source': 'calc'},
        ]

        usdjpy = carry_data.get('usdjpy')
        if usdjpy:
            summary.append({'name': 'USD/JPY', 'value': round(usdjpy, 2), 'unit': '', 'source': 'yFinance'})
        usdchf = carry_data.get('usdchf')
        if usdchf:
            summary.append({'name': 'USD/CHF', 'value': round(usdchf, 4), 'unit': '', 'source': 'yFinance'})

        vix = carry_data.get('vix')
        if vix:
            summary.append({'name': 'VIX', 'value': round(vix, 1), 'unit': '',
                            'source': sources.get('vix', 'yFinance')})

        return summary
