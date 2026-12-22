"""
Market Breadth Interpreter — Quant Lab
Mesure la divergence entre indices cap-weighted et equal-weight
pour détecter les marchés fragiles sous la surface.

Observation fondatrice : Nasdaq 100 +0.75% pendant que le Composite fait -0.45%
avec 2/3 des valeurs en déclin → seulement 2 semi-conducteurs tiennent le marché.
"""

import logging
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)


class BreadthInterpreter:
    """Analyse la santé réelle du marché sous les indices phares."""

    # ── Seuils ──────────────────────────────────────────────────────
    # Divergence cap-weighted vs equal-weight (en points de %)
    DIVERGENCE_WATCH = 0.5       # écart >= 0.5% = attention
    DIVERGENCE_HIGH = 1.0        # écart >= 1.0% = concentration significative
    DIVERGENCE_EXTREME = 2.0     # écart >= 2.0% = marché très fragile

    # Ratio advance/decline
    AD_WEAK = 0.4                # <40% de titres en hausse = faiblesse
    AD_VERY_WEAK = 0.3           # <30% = marché très étroit

    # Corrélation inter-indices (S&P vs Russell, Nasdaq vs Composite)
    DECORRELATION_THRESHOLD = 1.5  # divergence inter-indices >= 1.5%

    def interpret(self, breadth_data: dict) -> List[Dict]:
        """
        Analyse les données de breadth et retourne une liste de signaux.

        Args:
            breadth_data: dict avec clés :
                - sp500_return: variation S&P 500 (%)
                - rsp_return: variation RSP (S&P equal-weight) (%)
                - ndx_return: variation Nasdaq 100 (%)
                - ixic_return: variation Nasdaq Composite (%)
                - russell_return: variation Russell 2000 (%)
                - sp500_5d: variation S&P 500 5 jours (%)
                - rsp_5d: variation RSP 5 jours (%)
                - ndx_5d: variation Nasdaq 100 5 jours (%)
                - ixic_5d: variation Nasdaq Composite 5 jours (%)

        Returns:
            list of signal dicts [{signal, severity, value, badge, description}, ...]
        """
        signals = []

        # ── 1. Divergence S&P 500 cap-weighted vs equal-weight ─────
        sp_ret = breadth_data.get('sp500_return')
        rsp_ret = breadth_data.get('rsp_return')
        if sp_ret is not None and rsp_ret is not None:
            div_sp = sp_ret - rsp_ret  # >0 = cap-weighted surperforme = concentration
            abs_div = abs(div_sp)

            if abs_div >= self.DIVERGENCE_EXTREME:
                signals.append({
                    'signal': 'SP500_BREADTH_EXTREME',
                    'severity': 'critical',
                    'value': round(div_sp, 2),
                    'badge': f'S&P Breadth {div_sp:+.1f}%',
                    'description': f'Divergence extrême S&P 500 vs Equal-Weight: {div_sp:+.2f}%. '
                                   f'Le marché repose sur une poignée de méga-caps.',
                })
            elif abs_div >= self.DIVERGENCE_HIGH:
                signals.append({
                    'signal': 'SP500_BREADTH_HIGH',
                    'severity': 'high',
                    'value': round(div_sp, 2),
                    'badge': f'S&P Breadth {div_sp:+.1f}%',
                    'description': f'Divergence significative S&P 500 vs Equal-Weight: {div_sp:+.2f}%. '
                                   f'Concentration croissante sur les large-caps.',
                })
            elif abs_div >= self.DIVERGENCE_WATCH:
                signals.append({
                    'signal': 'SP500_BREADTH_WATCH',
                    'severity': 'medium',
                    'value': round(div_sp, 2),
                    'badge': f'S&P Breadth {div_sp:+.1f}%',
                    'description': f'Écart S&P 500 vs Equal-Weight: {div_sp:+.2f}%. À surveiller.',
                })

        # ── 2. Divergence Nasdaq 100 vs Composite ──────────────────
        ndx_ret = breadth_data.get('ndx_return')
        ixic_ret = breadth_data.get('ixic_return')
        if ndx_ret is not None and ixic_ret is not None:
            div_ndx = ndx_ret - ixic_ret

            if abs(div_ndx) >= self.DIVERGENCE_EXTREME:
                signals.append({
                    'signal': 'NASDAQ_BREADTH_EXTREME',
                    'severity': 'critical',
                    'value': round(div_ndx, 2),
                    'badge': f'NDX Breadth {div_ndx:+.1f}%',
                    'description': f'Divergence extrême Nasdaq 100 vs Composite: {div_ndx:+.2f}%. '
                                   f'Quelques titres masquent un déclin généralisé.',
                })
            elif abs(div_ndx) >= self.DIVERGENCE_HIGH:
                signals.append({
                    'signal': 'NASDAQ_BREADTH_HIGH',
                    'severity': 'high',
                    'value': round(div_ndx, 2),
                    'badge': f'NDX Breadth {div_ndx:+.1f}%',
                    'description': f'Divergence Nasdaq 100 vs Composite: {div_ndx:+.2f}%. '
                                   f'Marché tech polarisé.',
                })

        # ── 3. Small-caps vs Large-caps (Russell 2000 vs S&P 500) ──
        russell_ret = breadth_data.get('russell_return')
        if russell_ret is not None and sp_ret is not None:
            div_size = sp_ret - russell_ret  # >0 = large-caps surperforment

            if div_size >= self.DECORRELATION_THRESHOLD:
                signals.append({
                    'signal': 'LARGECAP_DOMINANCE',
                    'severity': 'high',
                    'value': round(div_size, 2),
                    'badge': f'Large vs Small {div_size:+.1f}%',
                    'description': f'Les large-caps surperforment les small-caps de {div_size:.2f}%. '
                                   f'Flight to quality ou concentration excessive.',
                })
            elif div_size <= -self.DECORRELATION_THRESHOLD:
                signals.append({
                    'signal': 'SMALLCAP_RALLY',
                    'severity': 'medium',
                    'value': round(div_size, 2),
                    'badge': f'Small > Large {abs(div_size):.1f}%',
                    'description': f'Les small-caps surperforment de {abs(div_size):.2f}%. '
                                   f'Rotation sectorielle ou risk-on.',
                })

        # ── 4. Tendance 5 jours (divergence persistante) ───────────
        sp_5d = breadth_data.get('sp500_5d')
        rsp_5d = breadth_data.get('rsp_5d')
        if sp_5d is not None and rsp_5d is not None:
            div_5d = sp_5d - rsp_5d
            if abs(div_5d) >= self.DIVERGENCE_HIGH * 2:  # seuil plus strict sur 5j
                signals.append({
                    'signal': 'BREADTH_PERSISTENT_DIVERGENCE',
                    'severity': 'critical' if abs(div_5d) >= 4.0 else 'high',
                    'value': round(div_5d, 2),
                    'badge': f'Breadth 5j {div_5d:+.1f}%',
                    'description': f'Divergence persistante sur 5 jours: {div_5d:+.2f}% '
                                   f'(S&P vs Equal-Weight). Signal structurel de fragilité.',
                })

        # ── 5. Divergence Nasdaq 100 5 jours ───────────────────────
        ndx_5d = breadth_data.get('ndx_5d')
        ixic_5d = breadth_data.get('ixic_5d')
        if ndx_5d is not None and ixic_5d is not None:
            div_ndx_5d = ndx_5d - ixic_5d
            if abs(div_ndx_5d) >= self.DIVERGENCE_HIGH * 2:
                signals.append({
                    'signal': 'NASDAQ_BREADTH_PERSISTENT',
                    'severity': 'high',
                    'value': round(div_ndx_5d, 2),
                    'badge': f'NDX 5j {div_ndx_5d:+.1f}%',
                    'description': f'Divergence tech persistante 5j: {div_ndx_5d:+.2f}% '
                                   f'(NDX 100 vs Composite).',
                })

        return signals

    def compute_breadth_score(self, breadth_data: dict, signals: list) -> dict:
        """
        Calcule un score composite de santé du marché (0-100).
        0 = marché parfaitement sain, 100 = concentration extrême.

        Returns:
            {score, level, components}
        """
        # Un écart ne se calcule qu'entre deux rendements mesurés (audit du 16/10/2026, Q4 ; avant : l'absent valait 0,
        # ce qui inventait un écart égal au rendement mesuré) ; moyenne pondérée des seules composantes mesurées.
        components = {}

        def gap_score(a, b, scale):
            return None if a is None or b is None else min(100, abs(a - b) / scale * 100)

        sp_ret = breadth_data.get('sp500_return')
        rsp_ret = breadth_data.get('rsp_return')
        ndx_ret = breadth_data.get('ndx_return')
        ixic_ret = breadth_data.get('ixic_return')
        russell_ret = breadth_data.get('russell_return')

        sp_score = gap_score(sp_ret, rsp_ret, self.DIVERGENCE_EXTREME)        # Composante 1 : divergence S&P
        ndx_score = gap_score(ndx_ret, ixic_ret, self.DIVERGENCE_EXTREME)     # Composante 2 : divergence Nasdaq
        size_score = gap_score(sp_ret, russell_ret, 3.0)                      # Composante 3 : large vs small
        _data_count = sum(1 for v in (sp_score, ndx_score, size_score) if v is not None)

        # Composante 4 : sévérité des signaux (25%), lue seulement si un écart a été mesuré
        sev_weights = {'critical': 25, 'high': 15, 'medium': 8, 'low': 3}
        sig_score = None if _data_count == 0 else \
            min(100, sum(sev_weights.get(s.get('severity', 'low'), 0) for s in signals))

        parts = [('sp_divergence', sp_score, 0.30), ('ndx_divergence', ndx_score, 0.25),
                 ('size_divergence', size_score, 0.20), ('signal_severity', sig_score, 0.25)]
        for name, value, _w in parts:
            components[name] = round(value, 1) if value is not None else None
        known = [(v, w) for _n, v, w in parts if v is not None]
        score = min(100, round(sum(v * w for v, w in known) / sum(w for _, w in known), 1)) if known else None

        # Niveau
        if score is None:
            level = 'UNKNOWN'
        elif score >= 70:
            level = 'CRITICAL'
        elif score >= 50:
            level = 'HIGH'
        elif score >= 30:
            level = 'ELEVATED'
        elif score >= 15:
            level = 'WATCH'
        else:
            level = 'HEALTHY'

        return {
            'score': score,
            'level': level,
            'components': components,
            'data_available': _data_count,  # FN-04 : 0-3 composantes avec donnees reelles
        }

    def format_summary(self, breadth_data: dict) -> str:
        """Résumé textuel des données breadth."""
        import math

        def _safe(v):
            """Retourne None si la valeur est NaN ou None."""
            if v is None:
                return None
            try:
                return None if math.isnan(v) else v
            except (TypeError, ValueError):
                return None

        parts = []
        sp = _safe(breadth_data.get('sp500_return'))
        rsp = _safe(breadth_data.get('rsp_return'))
        if sp is not None and rsp is not None:
            parts.append(f"S&P 500: {sp:+.2f}% | Equal-Weight: {rsp:+.2f}% (Δ {sp - rsp:+.2f}%)")

        ndx = _safe(breadth_data.get('ndx_return'))
        ixic = _safe(breadth_data.get('ixic_return'))
        if ndx is not None and ixic is not None:
            parts.append(f"Nasdaq 100: {ndx:+.2f}% | Composite: {ixic:+.2f}% (Δ {ndx - ixic:+.2f}%)")

        russell = _safe(breadth_data.get('russell_return'))
        if russell is not None:
            parts.append(f"Russell 2000: {russell:+.2f}%")

        return ' | '.join(parts) if parts else 'Données breadth indisponibles'
