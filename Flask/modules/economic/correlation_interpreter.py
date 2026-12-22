"""
CorrelationInterpreter -- Detection de regimes de marche et anomalies
de correlation entre classes d'actifs. Pas de LLM, regles pures.

12 actifs core :
  SPY, EFA, EEM, TLT, GLD, BZ=F, DX-Y.NYB, ^VIX, BTC-USD, HYG, URA, ZW=F

Couches supplementaires (Redis cache-only) :
  - AKShare : indices asiatiques + futures CN
  - Alpha Vantage : commodites internationales
  - Agro strategique : ble, mais, soja (ZW=F, ZC=F, ZS=F)
"""

import logging
import math
from datetime import datetime
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# Tickers de la matrice core
CORE_TICKERS = [
    'SPY', 'EFA', 'EEM', 'TLT', 'GLD', 'BZ=F',
    'DX-Y.NYB', '^VIX', 'BTC-USD', 'HYG', 'URA', 'ZW=F',
]

TICKER_LABELS = {
    'SPY': 'S&P 500', 'EFA': 'Dvlp. ex-US', 'EEM': 'Émergents',
    'TLT': 'Obligations 20Y', 'GLD': 'Or', 'BZ=F': 'Brent',
    'DX-Y.NYB': 'Dollar (DXY)', '^VIX': 'VIX', 'BTC-USD': 'Bitcoin',
    'HYG': 'High Yield', 'URA': 'Uranium', 'ZW=F': 'Blé',
}

TICKER_CLASSES = {
    'SPY': 'equities', 'EFA': 'equities', 'EEM': 'equities',
    'TLT': 'bonds', 'GLD': 'safe_haven', 'BZ=F': 'energy',
    'DX-Y.NYB': 'forex', '^VIX': 'volatility', 'BTC-USD': 'crypto',
    'HYG': 'credit', 'URA': 'strategic', 'ZW=F': 'agro',
}

# Tickers agricoles strategiques
AGRO_TICKERS = ['ZW=F', 'ZC=F', 'ZS=F']
AGRO_LABELS = {'ZW=F': 'Blé', 'ZC=F': 'Maïs', 'ZS=F': 'Soja'}

# Paires de reference normales (correlation attendue)
# (ticker_a, ticker_b, correlation_normale, description)
REFERENCE_PAIRS = [
    ('SPY', 'EFA',      0.85,  'Actions US ↔ DM'),
    ('SPY', 'EEM',      0.70,  'Actions US ↔ EM'),
    ('SPY', 'TLT',     -0.30,  'Actions ↔ Obligations'),
    ('SPY', 'GLD',     -0.05,  'Actions ↔ Or'),
    ('SPY', '^VIX',    -0.80,  'Actions ↔ VIX'),
    ('SPY', 'HYG',      0.60,  'Actions ↔ High Yield'),
    ('GLD', 'DX-Y.NYB',-0.40,  'Or ↔ Dollar'),
    ('BZ=F', 'SPY',     0.30,  'Pétrole ↔ Actions'),
    ('BTC-USD', 'SPY',  0.40,  'Bitcoin ↔ Actions'),
    ('TLT', 'GLD',      0.20,  'Obligations ↔ Or'),
    ('ZW=F', 'BZ=F',    0.25,  'Blé ↔ Brent'),
    ('URA', 'SPY',      0.50,  'Uranium ↔ Actions'),
]


def pair_rho(matrix: Dict, a: str, b: str) -> Optional[float]:
    """Corrélation d'une paire quel que soit l'ordre de la clé ((a, b) ou (b, a)).
    L'ordre des tickers dans la matrice n'est pas garanti : une recherche dans un
    seul sens renvoyait 0 une fois sur deux."""
    rho = matrix.get((a, b))
    return rho if rho is not None else matrix.get((b, a))


class CorrelationInterpreter:
    """Analyse les correlations rolling et detecte regimes + anomalies."""

    # Seuils
    ANOMALY_THRESHOLD = 0.40  # deviation vs norme pour declencher anomalie
    AGRO_STRESS_PCT = 3.0     # 3 agro en hausse >3% = stress alimentaire
    REGIME_RISK_OFF_PAIRS = [  # Si ces paires cassent, risk-off
        ('SPY', 'TLT'),   # actions baissent + obligations montent
        ('SPY', 'GLD'),   # actions baissent + or monte
        ('SPY', '^VIX'),  # VIX inverse
    ]

    def detect_regime(self, corr_matrix: Dict, returns_5d: Dict) -> Dict:
        """
        Detecte le regime de marche actuel.

        Args:
            corr_matrix: dict {(ticker_a, ticker_b): correlation}
            returns_5d: dict {ticker: rendement_5j_%}

        Returns:
            dict: {regime, confidence, description, color, indicators}
        """
        indicators = []
        risk_off_score = 0
        evaluated = 0      # règles évaluables sur des données mesurées (audit du 16/10/2026, Q5)

        # 1. SPY↔TLT : en risk-off, correlation negative se renforce
        spy_tlt = pair_rho(corr_matrix, 'SPY', 'TLT')
        evaluated += spy_tlt is not None
        if spy_tlt is None:
            pass
        elif spy_tlt < -0.5:
            risk_off_score += 2
            indicators.append('SPY↔TLT fortement negatif')
        elif spy_tlt > 0.3:
            risk_off_score -= 2  # correlation positive = sell-everything
            indicators.append('SPY↔TLT positif (sell everything?)')

        # 2. SPY↔VIX : toujours negatif, mais plus negatif = plus stresse
        spy_vix = pair_rho(corr_matrix, 'SPY', '^VIX')
        evaluated += spy_vix is not None
        if spy_vix is not None and spy_vix < -0.85:
            risk_off_score += 1
            indicators.append('SPY↔VIX tres correle')

        # 3. GLD↔DXY : or monte quand dollar baisse = flight-to-safety classique
        gld_dxy = pair_rho(corr_matrix, 'GLD', 'DX-Y.NYB')
        evaluated += gld_dxy is not None
        if gld_dxy is not None and gld_dxy < -0.6:
            risk_off_score += 1
            indicators.append('GLD↔DXY tres negatif')

        # 4. Direction des actifs
        # (rendements absents : None ; avant : 0)
        spy_ret = returns_5d.get('SPY')
        tlt_ret = returns_5d.get('TLT')
        gld_ret = returns_5d.get('GLD')
        if spy_ret is not None and (tlt_ret is not None or gld_ret is not None):
            evaluated += 1

        if spy_ret is not None and spy_ret < -1 and ((tlt_ret or 0) > 0 or (gld_ret or 0) > 0):
            risk_off_score += 2
            indicators.append('Actions en baisse, refuges en hausse')
        elif spy_ret is not None and tlt_ret is not None and spy_ret > 1 and tlt_ret < 0:
            risk_off_score -= 2
            indicators.append('Actions en hausse, obligations en baisse')

        # 5. Correlations equities synchronisees
        spy_efa = pair_rho(corr_matrix, 'SPY', 'EFA')
        spy_eem = pair_rho(corr_matrix, 'SPY', 'EEM')
        evaluated += spy_efa is not None and spy_eem is not None
        if spy_efa is not None and spy_eem is not None and spy_efa > 0.9 and spy_eem > 0.85:
            risk_off_score += 1  # synchronisation = stress
            indicators.append('Equities globales tres synchronisees')

        # 6. HYG (credit) suit les actions = normal. Divergence = stress credit
        hyg_ret = returns_5d.get('HYG')
        evaluated += spy_ret is not None and hyg_ret is not None
        if spy_ret is not None and hyg_ret is not None and spy_ret > 0 and hyg_ret < -0.5:
            risk_off_score += 2
            indicators.append('Credit diverge des actions (stress)')

        # Classification
        if not evaluated:      # aucune règle évaluable : pas de régime (avant : « TRANSITION », score 0)
            return {'regime': 'UNKNOWN', 'color': '#64748b', 'confidence': 0,
                    'description': 'Aucune corrélation ni rendement mesuré', 'risk_off_score': None,
                    'indicators': [], 'rules_evaluated': 0}
        if risk_off_score >= 4:
            regime = 'RISK-OFF'
            color = '#ef4444'
            confidence = min(95, 50 + risk_off_score * 8)
            description = 'Marches en mode defensif — fuite vers les actifs refuges'
        elif risk_off_score <= -3:
            regime = 'RISK-ON'
            color = '#4ade80'
            confidence = min(95, 50 + abs(risk_off_score) * 8)
            description = 'Appetit pour le risque — flux vers actions et credit'
        else:
            regime = 'TRANSITION'
            color = '#fbbf24'
            confidence = max(30, 50 - abs(risk_off_score) * 5)
            description = 'Regime incertain — signaux mixtes entre classes d\'actifs'

        return {
            'regime': regime,
            'color': color,
            'confidence': confidence,
            'description': description,
            'risk_off_score': risk_off_score,
            'indicators': indicators,
            'rules_evaluated': evaluated,
        }

    def detect_anomalies(self, corr_matrix: Dict, corr_90d: Optional[Dict] = None) -> List[Dict]:
        """
        Detecte les paires dont la correlation actuelle devie de la norme.

        Args:
            corr_matrix: correlations rolling 21j actuelles
            corr_90d: correlations rolling 90j (historiques) si disponibles

        Returns:
            list de dicts: [{pair, current, expected, deviation, description, severity}, ...]
        """
        anomalies = []

        for ticker_a, ticker_b, normal_corr, desc in REFERENCE_PAIRS:
            current = pair_rho(corr_matrix, ticker_a, ticker_b)
            if current is None:
                continue

            # Utiliser la norme 90j si disponible, sinon la constante
            expected = normal_corr
            if corr_90d:
                hist = pair_rho(corr_90d, ticker_a, ticker_b)
                if hist is not None:
                    expected = hist

            deviation = abs(current - expected)
            if deviation < self.ANOMALY_THRESHOLD:
                continue

            # Determiner la severite
            if deviation > 0.7:
                severity = 'critical'
                color = '#ef4444'
            elif deviation > 0.55:
                severity = 'high'
                color = '#ff6b35'
            else:
                severity = 'medium'
                color = '#fbbf24'

            # Direction du changement
            if current > expected:
                direction = 'convergence' if expected < 0 else 'renforcement'
            else:
                direction = 'divergence' if expected > 0 else 'inversion'

            anomalies.append({
                'pair': f"{TICKER_LABELS.get(ticker_a, ticker_a)} ↔ {TICKER_LABELS.get(ticker_b, ticker_b)}",
                'pair_tickers': (ticker_a, ticker_b),
                'current': round(current, 3),
                'expected': round(expected, 3),
                'deviation': round(deviation, 3),
                'direction': direction,
                'description': f"{desc}: ρ={current:.2f} (attendu ~{expected:.2f}) — {direction}",
                'severity': severity,
                'color': color,
            })

        # Trier par deviation decroissante
        anomalies.sort(key=lambda a: a['deviation'], reverse=True)
        return anomalies

    def interpret(self, corr_data: Dict) -> List[Dict]:
        """
        Genere les signaux a partir des donnees de correlation.

        Args:
            corr_data: dict avec cles:
                - corr_matrix_21d: dict {(a,b): rho}
                - returns_5d: dict {ticker: pct}
                - agro_returns_5d: dict {ticker: pct}
                - anomalies: list (pre-calculees)

        Returns:
            list de signaux [{signal, badge, color, description, severity, value}]
        """
        signals = []
        corr_matrix = corr_data.get('corr_matrix_21d', {})
        returns_5d = corr_data.get('returns_5d', {})
        agro_returns = corr_data.get('agro_returns_5d', {})
        anomalies = corr_data.get('anomalies', [])

        # 1. Anomalies de correlation
        critical_anomalies = [a for a in anomalies if a['severity'] == 'critical']
        if len(critical_anomalies) >= 2:
            signals.append({
                'signal': 'MULTIPLE_CORRELATION_BREAKS',
                'badge': 'RUPTURES MULTIPLES',
                'color': '#ef4444',
                'description': f'{len(critical_anomalies)} ruptures de correlation critiques — regime instable',
                'severity': 'critical',
                'value': len(critical_anomalies),
            })
        elif critical_anomalies:
            a = critical_anomalies[0]
            signals.append({
                'signal': 'CORRELATION_BREAK',
                'badge': 'RUPTURE CORRELATION',
                'color': '#ff6b35',
                'description': a['description'],
                'severity': 'high',
                'value': round(a['deviation'], 2),
            })

        # 2. Sell-everything : SPY + TLT tous les deux en baisse
        # Rendements absents : None, aucune règle ne les compare (audit du 16/10/2026, Q5 ; avant : 0)
        spy_ret = returns_5d.get('SPY')
        tlt_ret = returns_5d.get('TLT')
        spy_tlt_corr = pair_rho(corr_matrix, 'SPY', 'TLT')
        if None not in (spy_tlt_corr, spy_ret, tlt_ret) and spy_ret < -0.5 and tlt_ret < -0.5 \
                and spy_tlt_corr > 0.3:
            signals.append({
                'signal': 'SELL_EVERYTHING_CORR',
                'badge': 'SELL EVERYTHING',
                'color': '#ef4444',
                'description': f'Actions ET obligations en baisse correle (ρ={spy_tlt_corr:.2f}) — liquidation',
                'severity': 'critical',
                'value': round(spy_tlt_corr, 2),
            })

        # 3. Emergents decrochent
        eem_ret = returns_5d.get('EEM')
        if eem_ret is not None and spy_ret is not None and eem_ret < -2 and spy_ret > -0.5:
            signals.append({
                'signal': 'EM_DECOUPLING',
                'badge': 'EM DECROCHENT',
                'color': '#ff6b35',
                'description': f'Emergents {eem_ret:+.1f}% vs S&P {spy_ret:+.1f}% — decouplage',
                'severity': 'high',
                'value': round(eem_ret, 2),
            })

        # 4. Dollar squeeze
        dxy_ret = returns_5d.get('DX-Y.NYB')
        if dxy_ret is not None and dxy_ret > 2:
            signals.append({
                'signal': 'DOLLAR_SQUEEZE_CORR',
                'badge': 'DOLLAR SQUEEZE',
                'color': '#ff6b35',
                'description': f'DXY +{dxy_ret:.1f}% — pression sur EM et commodites',
                'severity': 'high',
                'value': round(dxy_ret, 2),
            })

        # 5. Uranium divergence
        ura_ret = returns_5d.get('URA')
        if ura_ret is not None and abs(ura_ret) > 5:
            direction = 'hausse' if ura_ret > 0 else 'baisse'
            signals.append({
                'signal': 'URANIUM_MOVE',
                'badge': f'URANIUM {direction.upper()}',
                'color': '#a78bfa',
                'description': f'Uranium ETF {ura_ret:+.1f}% sur 5j — signal strategique defense/energie',
                'severity': 'medium',
                'value': round(ura_ret, 2),
            })

        # 6. Stress alimentaire global
        agro_vals = {t: agro_returns.get(t) for t in AGRO_TICKERS if agro_returns.get(t) is not None}
        agro_up = sum(1 for v in agro_vals.values() if v > self.AGRO_STRESS_PCT)
        if agro_up >= 3:
            avg_agro = sum(agro_vals.values()) / len(agro_vals)
            signals.append({
                'signal': 'AGRO_STRESS_GLOBAL',
                'badge': 'STRESS ALIMENTAIRE',
                'color': '#ef4444',
                'description': f'Ble+Mais+Soja tous en hausse >3% — risque approvisionnement alimentaire',
                'severity': 'critical',
                'value': round(avg_agro, 2),
            })
        elif agro_up >= 2:
            signals.append({
                'signal': 'AGRO_TENSION',
                'badge': 'TENSION AGRO',
                'color': '#fbbf24',
                'description': f'{agro_up}/3 cereales en hausse >3% — pression alimentaire',
                'severity': 'medium',
                'value': agro_up,
            })

        # 7. Correlation ble↔Brent elevee (crise energie+alimentation couplee)
        wheat_brent = pair_rho(corr_matrix, 'ZW=F', 'BZ=F')
        if wheat_brent is not None and wheat_brent > 0.7:
            signals.append({
                'signal': 'AGRO_ENERGY_COUPLING',
                'badge': 'COUPLAGE AGRO-ENERGIE',
                'color': '#ff6b35',
                'description': f'Ble↔Brent correlation {wheat_brent:.2f} — crise alimentaire+energetique',
                'severity': 'high',
                'value': round(wheat_brent, 2),
            })

        # 8. Bitcoin decouple des actions
        btc_ret = returns_5d.get('BTC-USD')
        spy_btc = pair_rho(corr_matrix, 'SPY', 'BTC-USD')
        if spy_btc is not None and btc_ret is not None and abs(spy_btc) < 0.1 and abs(btc_ret) > 5:
            signals.append({
                'signal': 'BTC_DECOUPLED',
                'badge': 'BTC DECOUPLE',
                'color': '#fbbf24',
                'description': f'Bitcoin {btc_ret:+.1f}% decouple des actions (ρ={spy_btc:.2f})',
                'severity': 'medium',
                'value': round(spy_btc, 2),
            })

        # 9. Credit stress : HYG diverge des equities
        hyg_ret = returns_5d.get('HYG')
        spy_hyg = pair_rho(corr_matrix, 'SPY', 'HYG')
        if None not in (spy_hyg, spy_ret, hyg_ret) and spy_ret > 0 and hyg_ret < -0.5 and spy_hyg < 0.2:
            signals.append({
                'signal': 'CREDIT_STRESS',
                'badge': 'STRESS CREDIT',
                'color': '#ff6b35',
                'description': f'High Yield {hyg_ret:+.1f}% diverge des actions — stress credit',
                'severity': 'high',
                'value': round(hyg_ret, 2),
            })

        return signals

    def compute_regime_score(self, regime: Dict, anomalies: List, signals: List) -> Dict:
        """
        Score composite du sous-onglet correlations (0-100).
        Plus le score est eleve, plus le regime est stresse.
        """
        # Base : risk_off_score normalise (0-40) ; régime inconnu : pas de score (avant : base 20 sans données)
        ros = regime.get('risk_off_score')
        if ros is None:
            return {'score': None, 'level': 'UNKNOWN', 'color': '#64748b', 'anomaly_count': len(anomalies),
                    'signal_count': len(signals)}
        base = min(max((ros + 5) / 10 * 40, 0), 40)

        # Anomalies (0-30)
        anom_count = len(anomalies)
        critical_count = sum(1 for a in anomalies if a.get('severity') == 'critical')
        anom_score = min(anom_count * 5 + critical_count * 10, 30)

        # Signaux (0-30)
        sig_critical = sum(1 for s in signals if s.get('severity') == 'critical')
        sig_high = sum(1 for s in signals if s.get('severity') == 'high')
        sig_score = min(sig_critical * 15 + sig_high * 7 + len(signals) * 2, 30)

        score = round(min(base + anom_score + sig_score, 100), 1)

        if score >= 70:
            level, color = 'CRITICAL', '#ef4444'
        elif score >= 50:
            level, color = 'HIGH', '#ff6b35'
        elif score >= 30:
            level, color = 'ELEVATED', '#ff9f1c'
        elif score >= 15:
            level, color = 'WATCH', '#4aa3ff'
        else:
            level, color = 'STABLE', '#2fd968'

        return {
            'score': score,
            'level': level,
            'color': color,
            'regime': regime['regime'],
            'anomaly_count': anom_count,
            'signal_count': len(signals),
        }
