"""
BondSignalInterpreter — Interprétation automatique des signaux obligataires.
Règles déterministes, pas de LLM.

Signaux détectés :
- RISK_UP / EASING : variation 10Y US > ±15 bps sur 5 jours
- INVERSION / NORMALIZATION : spread 10Y-2Y US
- FR_SPREAD : spread OAT-Bund > 80 bps
- FLIGHT_TO_QUALITY : VIX > 30 + 10Y en baisse
- GROWTH / HAWKISH : corrélation actions/obligations
"""

import logging
from datetime import datetime

logger = logging.getLogger(__name__)

# Écart maximal entre les dates de deux taux rapprochés (spread) — voir Flask/modules/economic/sovereign_yields.py.
PAIR_MAX_GAP_DAYS = 3


def _pair_ok(dates, a: str, b: str) -> bool:
    """Deux taux rapprochables. Sans `dates` (appel sans points datés), aucun contrôle : comportement antérieur.
    Avec `dates` ({clé: 'AAAA-MM-JJ'}), les deux dates doivent exister et différer d'au plus PAIR_MAX_GAP_DAYS jours
    (lot 8 de l'audit fonctionnel : un OAT quotidien était rapproché d'un Bund mensuel)."""
    if dates is None:
        return True
    try:
        da = datetime.strptime(str(dates[a])[:10], '%Y-%m-%d')
        db = datetime.strptime(str(dates[b])[:10], '%Y-%m-%d')
    except (KeyError, TypeError, ValueError):
        return False
    return abs((da - db).days) <= PAIR_MAX_GAP_DAYS


class BondSignalInterpreter:
    """Analyse les rendements obligataires et génère des signaux macro."""

    # Seuils configurables
    DELTA_THRESHOLD_BPS = 15    # variation significative en basis points
    SPREAD_OAT_BUND_WARN = 80  # bps
    VIX_FLIGHT_THRESHOLD = 30

    def interpret(self, bond_data: dict, equity_data: dict = None, vix: float = None, dates: dict = None) -> list:
        """
        Analyse les données obligataires et retourne une liste de signaux.

        Args:
            bond_data: dict avec clés possibles :
                - us_10y: float (rendement actuel)
                - us_10y_5d_ago: float (rendement il y a 5 jours)
                - us_2y: float (rendement 2Y)
                - us_30y: float (rendement 30Y)
                - fr_10y: float (OAT 10Y)
                - de_10y: float (Bund 10Y)
            equity_data: dict optionnel :
                - sp500_change_5d: float (variation S&P 500 sur 5 jours, en %)
            vix: float optionnel (indice VIX)
            dates: dict optionnel {clé: date de l'observation} ; s'il est donné, un écart n'est calculé qu'entre deux
                taux datés à au plus PAIR_MAX_GAP_DAYS jours d'écart

        Returns:
            list de dicts: [{signal, badge, color, description, severity}, ...]
        """
        signals = []

        us_10y = bond_data.get('us_10y')
        us_10y_prev = bond_data.get('us_10y_5d_ago')
        us_2y = bond_data.get('us_2y')
        fr_10y = bond_data.get('fr_10y')
        de_10y = bond_data.get('de_10y')

        # 1. Variation 10Y US sur 5 jours
        if us_10y is not None and us_10y_prev is not None:
            delta_bps = (us_10y - us_10y_prev) * 100  # en basis points
            if delta_bps > self.DELTA_THRESHOLD_BPS:
                signals.append({
                    'signal': 'RISK_UP',
                    'badge': 'RISK UP',
                    'color': '#ff5f63',
                    'description': f'Prime de risque en hausse — 10Y US +{delta_bps:.0f} bps sur 5 jours',
                    'severity': 'high',
                    'value': round(delta_bps, 1),
                })
            elif delta_bps < -self.DELTA_THRESHOLD_BPS:
                signals.append({
                    'signal': 'EASING',
                    'badge': 'EASING',
                    'color': '#fbbf24',
                    'description': f'Anticipation de ralentissement — 10Y US {delta_bps:.0f} bps sur 5 jours',
                    'severity': 'medium',
                    'value': round(delta_bps, 1),
                })

        # 2. Inversion de courbe 10Y-2Y
        if us_10y is not None and us_2y is not None and _pair_ok(dates, 'us_10y', 'us_2y'):
            spread_10y_2y = us_10y - us_2y
            if spread_10y_2y < 0:
                signals.append({
                    'signal': 'INVERSION',
                    'badge': 'INVERSION',
                    'color': '#ff5f63',
                    'description': f'Inversion de courbe — signal récessif historique (spread {spread_10y_2y*100:.0f} bps)',
                    'severity': 'critical',
                    'value': round(spread_10y_2y * 100, 1),
                })
            elif spread_10y_2y < 0.25 and spread_10y_2y > 0:
                signals.append({
                    'signal': 'NORMALIZATION',
                    'badge': 'NORMALIZATION',
                    'color': '#69f0ae',
                    'description': f'Normalisation de courbe — spread {spread_10y_2y*100:.0f} bps (faiblement positif)',
                    'severity': 'low',
                    'value': round(spread_10y_2y * 100, 1),
                })

        # 3. Spread OAT-Bund (risque souverain FR)
        if fr_10y is not None and de_10y is not None and _pair_ok(dates, 'fr_10y', 'de_10y'):
            spread_oat_bund = (fr_10y - de_10y) * 100  # en bps
            if spread_oat_bund > self.SPREAD_OAT_BUND_WARN:
                signals.append({
                    'signal': 'FR_SPREAD',
                    'badge': 'FR SPREAD',
                    'color': '#ffb84c',
                    'description': f'Risque souverain FR élevé — spread OAT-Bund {spread_oat_bund:.0f} bps',
                    'severity': 'high',
                    'value': round(spread_oat_bund, 1),
                })

        # 4. Flight to quality (VIX élevé + taux en baisse)
        if vix is not None and us_10y is not None and us_10y_prev is not None:
            delta_bps = (us_10y - us_10y_prev) * 100
            if vix > self.VIX_FLIGHT_THRESHOLD and delta_bps < -5:
                signals.append({
                    'signal': 'FLIGHT_TO_QUALITY',
                    'badge': 'FLIGHT TO QUALITY',
                    'color': '#44ccff',
                    'description': f'Fuite vers les obligations — VIX {vix:.1f}, taux en baisse',
                    'severity': 'medium',
                    'value': round(vix, 1),
                })

        # 5. Corrélation actions/obligations
        if equity_data and us_10y is not None and us_10y_prev is not None:
            delta_bps = (us_10y - us_10y_prev) * 100
            sp500_chg = equity_data.get('sp500_change_5d')
            if sp500_chg is None:
                pass
            elif delta_bps > 10 and sp500_chg > 0:
                signals.append({
                    'signal': 'GROWTH',
                    'badge': 'GROWTH',
                    'color': '#69f0ae',
                    'description': 'Hausse des taux acceptée — croissance anticipée par les marchés',
                    'severity': 'low',
                    'value': round(sp500_chg, 2),
                })
            elif delta_bps > 10 and sp500_chg < -1:
                signals.append({
                    'signal': 'HAWKISH',
                    'badge': 'HAWKISH',
                    'color': '#ff5f63',
                    'description': f'Marché pénalisé par la hausse des taux — S&P 500 {sp500_chg:+.1f}%',
                    'severity': 'high',
                    'value': round(sp500_chg, 2),
                })

        return signals

    def format_bond_summary(self, bond_data: dict, points: dict = None) -> list:
        """Résumé des rendements. Avec `points` ({clé: {value, date, freq, source, series}}), chaque ligne porte la
        source et la date réelles du point, et un écart n'est publié qu'entre points rapprochables. Sans `points`, la
        source est inconnue (None) : les anciennes étiquettes (« ^TNX », « ^IRX », « FRED ») ne disaient pas d'où
        venait la valeur (lot 8 de l'audit fonctionnel ; ^IRX est le bon à 13 semaines, pas un 2 ans)."""
        LABELS = {
            'us_10y': 'US Treasury 10Y',
            'us_2y': 'US Treasury 2Y',
            'us_30y': 'US Treasury 30Y',
            'us_5y': 'US Treasury 5Y',
            'fr_10y': 'OAT France 10Y',
            'de_10y': 'Bund Allemagne 10Y',
        }
        dates = {k: p.get('date') for k, p in points.items()} if points else None
        summary = []
        for key, label in LABELS.items():
            val = bond_data.get(key)
            if val is not None:
                p = (points or {}).get(key) or {}
                summary.append({
                    'name': label,
                    'value': round(val, 3),
                    'unit': '%',
                    'source': p.get('source'),
                    'series': p.get('series'),
                    'date': p.get('date'),
                })
        # Spreads calculés
        us_10y = bond_data.get('us_10y')
        us_2y = bond_data.get('us_2y')
        if us_10y is not None and us_2y is not None and _pair_ok(dates, 'us_10y', 'us_2y'):
            summary.append({
                'name': 'Spread 10Y-2Y',
                'value': round((us_10y - us_2y) * 100, 1),
                'unit': 'bps',
                'source': 'calc',
                'date': max(dates['us_10y'], dates['us_2y']) if dates else None,
            })
        fr_10y = bond_data.get('fr_10y')
        de_10y = bond_data.get('de_10y')
        if fr_10y is not None and de_10y is not None and _pair_ok(dates, 'fr_10y', 'de_10y'):
            summary.append({
                'name': 'Spread OAT-Bund',
                'value': round((fr_10y - de_10y) * 100, 1),
                'unit': 'bps',
                'source': 'calc',
                'date': max(dates['fr_10y'], dates['de_10y']) if dates else None,
            })
        return summary

    def compute_bond_stress_score(self, bond_data: dict, equity_data: dict = None, vix: float = None,
                                  dates: dict = None) -> dict:
        """
        Score composite de stress obligataire (0-100, haut = stress).

        Calcule uniquement a partir de donnees REELLES (aucun fallback) :
        - C1 inversion de courbe 10Y-2Y (30%)
        - C2 momentum 10Y sur 5 jours (25%)
        - C3 spread souverain OAT-Bund (20%)
        - C4 niveau VIX (15%)
        - C5 signal HAWKISH : taux en hausse + actions en baisse (10%)

        Les composantes absentes sont ignorees ; le score est renormalise
        sur les poids disponibles. Si aucune donnee -> score = None.
        `dates` : comme pour interpret(), un ecart n'entre que si ses deux taux sont rapprochables.
        """
        us_10y = bond_data.get('us_10y')
        us_10y_prev = bond_data.get('us_10y_5d_ago')
        us_2y = bond_data.get('us_2y')
        fr_10y = bond_data.get('fr_10y')
        de_10y = bond_data.get('de_10y')

        components = {}
        total = 0.0
        weight_sum = 0.0

        # C1 : Inversion de courbe (30%)
        if us_10y is not None and us_2y is not None and _pair_ok(dates, 'us_10y', 'us_2y'):
            spread = us_10y - us_2y  # en points de %
            if spread < 0:
                c1 = min(100.0, abs(spread) * 400.0)  # -25 bps -> 100
            elif spread < 0.25:
                c1 = 20.0  # normalisation fragile
            else:
                c1 = 0.0
            components['curve_inversion'] = round(c1, 1)
            total += c1 * 0.30
            weight_sum += 0.30

        # C2 : Momentum 10Y sur 5 jours (25%)
        if us_10y is not None and us_10y_prev is not None:
            delta_bps = (us_10y - us_10y_prev) * 100
            c2 = min(100.0, max(0.0, delta_bps / 50.0 * 100.0))
            components['yield_momentum'] = round(c2, 1)
            total += c2 * 0.25
            weight_sum += 0.25

        # C3 : Spread souverain OAT-Bund (20%)
        if fr_10y is not None and de_10y is not None and _pair_ok(dates, 'fr_10y', 'de_10y'):
            spread_oat = (fr_10y - de_10y) * 100  # en bps
            c3 = min(100.0, max(0.0, (spread_oat - 40.0) / 80.0 * 100.0))
            components['sovereign_spread'] = round(c3, 1)
            total += c3 * 0.20
            weight_sum += 0.20

        # C4 : Niveau VIX (15%)
        if vix is not None:
            c4 = min(100.0, max(0.0, (vix - 15.0) / 25.0 * 100.0))
            components['vix_stress'] = round(c4, 1)
            total += c4 * 0.15
            weight_sum += 0.15

        # C5 : HAWKISH (10%) — taux hausse + actions baisse
        if equity_data and equity_data.get('sp500_change_5d') is not None \
                and us_10y is not None and us_10y_prev is not None:
            delta_bps = (us_10y - us_10y_prev) * 100
            sp500_chg = equity_data['sp500_change_5d']
            c5 = 100.0 if (delta_bps > 10 and sp500_chg < -1) else 0.0
            components['hawkish'] = round(c5, 1)
            total += c5 * 0.10
            weight_sum += 0.10

        if weight_sum == 0:
            return {'score': None, 'level': 'UNKNOWN', 'components': {}}

        score = round(min(100.0, total / weight_sum), 1)

        if score >= 70:
            level = 'CRITICAL'
        elif score >= 50:
            level = 'HIGH'
        elif score >= 30:
            level = 'ELEVATED'
        elif score >= 15:
            level = 'WATCH'
        else:
            level = 'CALM'

        return {'score': score, 'level': level, 'components': components}
