"""
MarketRegimeDetector -- Classification des regimes de marche par synthese
multi-facteurs. Pas de LLM, regles pures.

5 regimes :
  EXPANSION  -- Croissance normale, volatilite basse, correlations stables
  EUPHORIA   -- Complaisance, VIX comprime, risk-on extreme, spreads ecrases
  STRESS     -- Deterioration, VIX en hausse, ruptures de correlation
  CRISIS     -- Flight-to-safety, deleveraging, cascades actives
  RECOVERY   -- Sortie de crise, VIX en baisse, normalisation progressive

Inputs (100% Redis cache, 0 appel API) :
  - Carry Trade Pressure Index (CPI 0-100)
  - Crisis Cascade Index (CCI 0-100)
  - Correlation Regime Score (0-100)
  - VIX (niveau, term structure, variation 5j)
  - Fear & Greed composite (0-100)
  - Facteur Z sectoriel (dissonance RSS/Social)
  - Returns cross-asset 5j (SPY, TLT, GLD, BZ=F, DXY)
  - Nombre de signaux actifs (carry + cascade + correlation)
"""

import logging
from datetime import datetime
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


# ── Regimes et leurs codes numeriques pour l'historique ─────────────────────
REGIMES = {
    'EXPANSION': {'code': 1, 'label': 'Expansion', 'color': '#22c55e'},
    'EUPHORIA':  {'code': 2, 'label': 'Euphoria',  'color': '#f59e0b'},
    'STRESS':    {'code': 3, 'label': 'Stress',     'color': '#f97316'},
    'CRISIS':    {'code': 4, 'label': 'Crisis',     'color': '#ef4444'},
    'RECOVERY':  {'code': 5, 'label': 'Recovery',   'color': '#3b82f6'},
    # Aucune composante mesurée : pas de régime (audit du 16/10/2026, Q2 ; avant : composite 50 ou EXPANSION)
    'UNKNOWN':   {'code': 0, 'label': 'Inconnu',    'color': '#64748b'},
}


def regime_inputs(carry: Optional[dict], cascade: Optional[dict], corr: Optional[dict],
                  fear_greed: Optional[dict], bonds: Optional[dict], facteur_z) -> dict:
    """Entrées du détecteur lues dans les clés Redis du Quant-Lab. Une valeur absente reste None : le détecteur
    l'ignore (avant le 16/10/2026, la tâche passait 0 pour les rendements et les indices, « TRANSITION » pour le
    régime de corrélation, et le détecteur ne voyait jamais l'absence)."""
    def num(v):
        return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None

    d = {}
    if isinstance(carry, dict):
        cpi = carry.get('cpi')
        d['cpi_score'] = num(cpi.get('score')) if isinstance(cpi, dict) else None
        d['carry_signals'] = len(carry.get('signals') or [])
    if isinstance(cascade, dict):
        cci = cascade.get('cci')
        d['cci_score'] = num(cci.get('score')) if isinstance(cci, dict) else None
        d['cascade_signals'] = len(cascade.get('signals') or [])
        cd = cascade.get('cascade_data') or {}
        for out_key, src_key in (('vix', 'vix'), ('vix_prev', 'vix_prev'), ('vix_3m', 'vix_3m'),
                                 ('spy_5d', 'etf_spy_5d'), ('tlt_5d', 'etf_tlt_5d'), ('gld_5d', 'etf_gld_5d'),
                                 ('dxy_5d', 'dxy_move_5d'), ('brent_5d', 'etf_brent_5d')):
            d[out_key] = num(cd.get(src_key))
    if isinstance(corr, dict) and corr.get('success'):
        reg = corr.get('regime')
        d['corr_regime'] = (reg.get('regime') or None) if isinstance(reg, dict) else None
        rs = corr.get('regime_score')
        d['corr_regime_score'] = num(rs.get('score')) if isinstance(rs, dict) else None
        d['corr_signals'] = len(corr.get('signals') or [])
        d['corr_anomalies'] = len(corr.get('anomalies') or [])
        d['btc_5d'] = num((corr.get('returns_5d') or {}).get('BTC-USD'))
    if isinstance(fear_greed, dict):
        d['fg_score'] = num(fear_greed.get('value')) if fear_greed.get('value') is not None \
            else num(fear_greed.get('score'))
    if d.get('vix') is None and isinstance(bonds, dict):
        d['vix'] = num(bonds.get('vix'))
    if isinstance(facteur_z, list):
        z_vals = [abs(float(x['z'])) for x in facteur_z if isinstance(x, dict) and num(x.get('z')) is not None]
        if z_vals:
            d['facteur_z'] = sum(z_vals) / len(z_vals)
    return d


class MarketRegimeDetector:
    """Synthetise les indices Quant Lab en un regime de marche unifie."""

    # ── Seuils VIX ──────────────────────────────────────────────────────────
    VIX_COMPLACENT = 13      # VIX tres bas → euphoria signal
    VIX_CALM = 16            # zone normale
    VIX_ELEVATED = 22        # stress naissant
    VIX_HIGH = 28            # stress confirme
    VIX_PANIC = 35           # crise

    # ── Seuils indices composites ───────────────────────────────────────────
    CPI_LOW = 25             # carry pressure faible
    CPI_HIGH = 55            # carry pressure elevee
    CPI_CRITICAL = 75        # carry pressure critique

    CCI_LOW = 20             # cascade faible
    CCI_ELEVATED = 40        # cascade notable
    CCI_HIGH = 60            # cascade active
    CCI_CRITICAL = 80        # cascade critique

    CORR_REGIME_LOW = 25     # correlations normales
    CORR_REGIME_HIGH = 55    # anomalies notables
    CORR_REGIME_CRITICAL = 75  # ruptures majeures

    # ── Seuils Fear & Greed ─────────────────────────────────────────────────
    FG_EXTREME_FEAR = 20
    FG_FEAR = 35
    FG_GREED = 65
    FG_EXTREME_GREED = 80

    # ── Seuils returns cross-asset ──────────────────────────────────────────
    EQUITY_STRONG_UP = 3.0   # SPY +3% en 5j → euphoria/expansion
    EQUITY_DROP = -2.0       # SPY -2% en 5j → stress
    EQUITY_CRASH = -5.0      # SPY -5% en 5j → crisis
    GOLD_FLIGHT = 3.0        # GLD +3% en 5j → flight-to-safety
    BOND_FLIGHT = 2.0        # TLT +2% en 5j → flight-to-safety
    DXY_SQUEEZE = 2.0        # DXY +2% en 5j → dollar squeeze

    # ── Poids des composantes dans le score composite ───────────────────────
    WEIGHTS = {
        'vix_component':   0.20,   # VIX regime
        'indices_composite': 0.25, # CPI + CCI + Corr Regime moyennes
        'fear_greed':      0.15,   # Market F&G
        'cross_asset':     0.20,   # Returns cross-asset
        'signal_density':  0.20,   # Nombre de signaux actifs
    }

    def detect(self, regime_data: dict) -> dict:
        """
        Analyse les donnees multi-facteurs et classifie le regime de marche.

        Args:
            regime_data: dict avec cles :
                - vix: float (VIX actuel)
                - vix_prev: float (VIX veille)
                - vix_3m: float (VIX 3 mois, term structure)
                - cpi_score: float (Carry Pressure Index 0-100)
                - cci_score: float (Crisis Cascade Index 0-100)
                - corr_regime_score: float (Correlation Regime Score 0-100)
                - corr_regime: str (RISK-ON / RISK-OFF / TRANSITION)
                - fg_score: float (Fear & Greed composite 0-100)
                - facteur_z: float (dissonance sectorielle)
                - spy_5d: float (return SPY 5j %)
                - tlt_5d: float (return TLT 5j %)
                - gld_5d: float (return GLD 5j %)
                - brent_5d: float (return Brent 5j %)
                - dxy_5d: float (return DXY 5j %)
                - carry_signals: int (nb signaux carry actifs)
                - cascade_signals: int (nb signaux cascade actifs)
                - corr_signals: int (nb signaux correlation actifs)
                - corr_anomalies: int (nb anomalies correlation)

        Returns:
            dict avec regime, confidence, scores, signals, transitions
        """
        # ── Composantes individuelles (chacune produit un score 0-100) ──
        vix_score, vix_signals = self._score_vix(regime_data)
        indices_score, indices_signals = self._score_indices(regime_data)
        fg_score, fg_signals = self._score_fear_greed(regime_data)
        cross_score, cross_signals = self._score_cross_asset(regime_data)
        density_score, density_signals = self._score_signal_density(regime_data)

        # ── Score composite pondere (FN-01 : ignore composantes None) ──
        _parts = [
            (vix_score, self.WEIGHTS['vix_component'], 'vix'),
            (indices_score, self.WEIGHTS['indices_composite'], 'indices'),
            (fg_score, self.WEIGHTS['fear_greed'], 'fg'),
            (cross_score, self.WEIGHTS['cross_asset'], 'cross'),
            (density_score, self.WEIGHTS['signal_density'], 'density'),
        ]
        active_sum, active_weight = 0.0, 0.0
        for _s, _w, _name in _parts:
            if _s is not None:
                active_sum += _s * _w
                active_weight += _w
        composite = active_sum / active_weight if active_weight > 0 else None
        # Penalite confiance si composantes manquantes
        _missing = sum(1 for _s, _, _ in _parts if _s is None)
        _conf_penalty = _missing * 0.15  # -15% confiance par composante manquante
        # Composantes absentes : None dans la réponse ET dans la classification (avant : 50 « neutre », qui
        # faisait basculer la zone ambiguë en STRESS quand le VIX manquait)

        # ── Classification du regime ────────────────────────────────────
        if composite is None:
            regime, confidence = 'UNKNOWN', 0.0
        else:
            regime, confidence = self._classify(
                composite, vix_score, indices_score, fg_score,
                cross_score, density_score, regime_data
            )
            confidence = max(0.0, confidence - _conf_penalty)

        # ── Signaux agreges ─────────────────────────────────────────────
        all_signals = vix_signals + indices_signals + fg_signals + \
            cross_signals + density_signals

        # ── Transitions detectees ───────────────────────────────────────
        transitions = self._detect_transitions(regime_data, composite, regime) if composite is not None else []

        def _r(v):
            return round(v, 1) if v is not None else None

        return {
            'regime': regime,
            'regime_label': REGIMES[regime]['label'],
            'regime_color': REGIMES[regime]['color'],
            'regime_code': REGIMES[regime]['code'],
            'composite_score': _r(composite),
            'confidence': round(confidence, 2),
            'components': {
                'vix': {'score': _r(vix_score), 'weight': self.WEIGHTS['vix_component']},
                'indices': {'score': _r(indices_score), 'weight': self.WEIGHTS['indices_composite']},
                'fear_greed': {'score': _r(fg_score), 'weight': self.WEIGHTS['fear_greed']},
                'cross_asset': {'score': _r(cross_score), 'weight': self.WEIGHTS['cross_asset']},
                'signal_density': {'score': _r(density_score), 'weight': self.WEIGHTS['signal_density']},
            },
            'signals': all_signals,
            'transitions': transitions,
            'inputs': {
                'vix': regime_data.get('vix'),
                'cpi': regime_data.get('cpi_score'),
                'cci': regime_data.get('cci_score'),
                'corr_regime': regime_data.get('corr_regime'),
                'fg': regime_data.get('fg_score'),
                'spy_5d': regime_data.get('spy_5d'),
            },
            'timestamp': datetime.utcnow().isoformat(),
        }

    # ══════════════════════════════════════════════════════════════════════
    # COMPOSANTE 1 : VIX Regime (20%)
    # ══════════════════════════════════════════════════════════════════════

    def _score_vix(self, d: dict) -> Tuple[float, List[dict]]:
        vix = d.get('vix')
        if vix is None:
            return None, [{'code': 'VIX_UNAVAILABLE', 'severity': 'info',
                           'text': 'VIX indisponible — composante ignoree'}]
        vix_prev = d.get('vix_prev')     # absents : pas de variation ni de structure par terme évaluées
        vix_3m = d.get('vix_3m')
        signals = []
        score = 0

        # Niveau absolu
        if vix >= self.VIX_PANIC:
            score = 90
            signals.append({'code': 'VIX_PANIC', 'severity': 'critical',
                            'text': f'VIX en zone panique ({vix:.1f})'})
        elif vix >= self.VIX_HIGH:
            score = 70
            signals.append({'code': 'VIX_HIGH', 'severity': 'high',
                            'text': f'VIX eleve ({vix:.1f})'})
        elif vix >= self.VIX_ELEVATED:
            score = 50
            signals.append({'code': 'VIX_ELEVATED', 'severity': 'medium',
                            'text': f'VIX au-dessus du seuil ({vix:.1f})'})
        elif vix <= self.VIX_COMPLACENT:
            score = 15  # bas mais signe de complaisance potentielle
            signals.append({'code': 'VIX_COMPLACENT', 'severity': 'info',
                            'text': f'VIX comprime ({vix:.1f}) — complaisance'})
        else:
            score = 30  # zone normale

        # Spike 1 jour
        if vix_prev is not None and vix_prev > 0:
            vix_change = ((vix - vix_prev) / vix_prev) * 100
            if vix_change > 25:
                score = min(score + 20, 100)
                signals.append({'code': 'VIX_SPIKE', 'severity': 'critical',
                                'text': f'Spike VIX +{vix_change:.0f}% en 1j'})
            elif vix_change < -15:
                score = max(score - 10, 0)
                signals.append({'code': 'VIX_DECLINE', 'severity': 'info',
                                'text': f'VIX en forte baisse ({vix_change:.0f}%)'})

        # Structure terme (contango vs backwardation)
        if vix_3m is not None and vix_3m > 0:
            term_ratio = vix / vix_3m
            if term_ratio > 1.15:  # backwardation — stress court terme
                score = min(score + 10, 100)
                signals.append({'code': 'VIX_BACKWARDATION', 'severity': 'high',
                                'text': f'VIX backwardation (spot/3M = {term_ratio:.2f})'})
            elif term_ratio < 0.85:  # contango excessif — complaisance
                signals.append({'code': 'VIX_CONTANGO_DEEP', 'severity': 'info',
                                'text': f'Contango profond (spot/3M = {term_ratio:.2f})'})

        return score, signals

    # ══════════════════════════════════════════════════════════════════════
    # COMPOSANTE 2 : Indices composites CPI + CCI + Corr (25%)
    # ══════════════════════════════════════════════════════════════════════

    def _score_indices(self, d: dict) -> Tuple[float, List[dict]]:
        cpi = d.get('cpi_score')
        cci = d.get('cci_score')
        corr = d.get('corr_regime_score')
        if cpi is None and cci is None and corr is None:
            return None, [{'code': 'INDICES_UNAVAILABLE', 'severity': 'info',
                           'text': 'CPI/CCI/Corr indisponibles — composante ignoree'}]
        signals = []

        # Moyenne ponderee des indices disponibles (cascade pese plus) : un indice
        # absent n'est pas compté comme « calme » (0)
        parts = [(v, w) for v, w in ((cpi, 0.30), (cci, 0.40), (corr, 0.30)) if v is not None]
        score = sum(v * w for v, w in parts) / sum(w for _, w in parts)
        known = [v for v, _w in parts]

        # Signaux de seuil (indices mesurés seulement)
        if cci is None:
            pass
        elif cci >= self.CCI_CRITICAL:
            signals.append({'code': 'CASCADE_CRITICAL', 'severity': 'critical',
                            'text': f'Crisis Cascade Index critique ({cci:.0f}/100)'})
        elif cci >= self.CCI_HIGH:
            signals.append({'code': 'CASCADE_HIGH', 'severity': 'high',
                            'text': f'Cascade active ({cci:.0f}/100)'})

        if cpi is None:
            pass
        elif cpi >= self.CPI_CRITICAL:
            signals.append({'code': 'CARRY_CRITICAL', 'severity': 'critical',
                            'text': f'Carry pressure critique ({cpi:.0f}/100)'})
        elif cpi >= self.CPI_HIGH:
            signals.append({'code': 'CARRY_HIGH', 'severity': 'high',
                            'text': f'Carry pressure elevee ({cpi:.0f}/100)'})

        if corr is not None and corr >= self.CORR_REGIME_CRITICAL:
            signals.append({'code': 'CORR_BREAKS', 'severity': 'critical',
                            'text': f'Ruptures de correlation majeures ({corr:.0f}/100)'})

        # Convergence : 3 indices au-dessus de 50 = signal fort
        above_50 = sum(1 for x in known if x >= 50)
        if above_50 >= 3:
            score = min(score + 10, 100)
            signals.append({'code': 'TRIPLE_STRESS', 'severity': 'critical',
                            'text': f'Convergence 3 indices > 50 (CPI:{cpi:.0f} CCI:{cci:.0f} Corr:{corr:.0f})'})
        elif len(known) == 3 and max(known) < 25:     # « calme » seulement si les trois sont mesurés
            signals.append({'code': 'INDICES_CALM', 'severity': 'info',
                            'text': 'Tous les indices en zone calme'})

        return score, signals

    # ══════════════════════════════════════════════════════════════════════
    # COMPOSANTE 3 : Fear & Greed (15%)
    # ══════════════════════════════════════════════════════════════════════

    def _score_fear_greed(self, d: dict) -> Tuple[float, List[dict]]:
        fg = d.get('fg_score')
        signals = []

        if fg is None:
            return None, []  # composante ignorée, poids redistribué

        # Inverser : F&G=0 (extreme fear) → score stress=100
        # F&G=100 (extreme greed) → score stress=15 (complaisance)
        if fg <= self.FG_EXTREME_FEAR:
            score = 85 + (self.FG_EXTREME_FEAR - fg)  # 85-105 (cap a 100)
            score = min(score, 100)
            signals.append({'code': 'EXTREME_FEAR', 'severity': 'critical',
                            'text': f'Fear & Greed en peur extreme ({fg:.0f}/100)'})
        elif fg <= self.FG_FEAR:
            score = 60 + (self.FG_FEAR - fg)
            signals.append({'code': 'MARKET_FEAR', 'severity': 'high',
                            'text': f'Marche en zone de peur ({fg:.0f}/100)'})
        elif fg >= self.FG_EXTREME_GREED:
            score = 20  # complaisance = risque latent mais pas stress actif
            signals.append({'code': 'EXTREME_GREED', 'severity': 'medium',
                            'text': f'Complaisance extreme ({fg:.0f}/100) — risque de retournement'})
        elif fg >= self.FG_GREED:
            score = 25
            signals.append({'code': 'MARKET_GREED', 'severity': 'info',
                            'text': f'Marche en zone d\'avidite ({fg:.0f}/100)'})
        else:
            score = 40  # zone neutre

        return score, signals

    # ══════════════════════════════════════════════════════════════════════
    # COMPOSANTE 4 : Returns cross-asset 5j (20%)
    # ══════════════════════════════════════════════════════════════════════

    def _score_cross_asset(self, d: dict) -> Tuple[float, List[dict]]:
        spy = d.get('spy_5d')
        if spy is None:      # toutes les règles partent des actions : sans SPY, pas de lecture (avant : base 40)
            return None, [{'code': 'CROSS_ASSET_UNAVAILABLE', 'severity': 'info',
                           'text': 'Rendement SPY 5j indisponible — composante ignoree'}]
        tlt = d.get('tlt_5d')
        gld = d.get('gld_5d')
        dxy = d.get('dxy_5d')
        signals = []
        score = 40  # base neutre

        # ── Equities ───────────────────────────────────────────────────
        if spy <= self.EQUITY_CRASH:
            score += 35
            signals.append({'code': 'EQUITY_CRASH', 'severity': 'critical',
                            'text': f'Chute actions ({spy:+.1f}% 5j)'})
        elif spy <= self.EQUITY_DROP:
            score += 20
            signals.append({'code': 'EQUITY_DROP', 'severity': 'high',
                            'text': f'Baisse notable actions ({spy:+.1f}% 5j)'})
        elif spy >= self.EQUITY_STRONG_UP:
            score -= 15
            signals.append({'code': 'EQUITY_RALLY', 'severity': 'info',
                            'text': f'Rally actions ({spy:+.1f}% 5j)'})

        # ── Flight-to-safety ───────────────────────────────────────────
        if gld is not None and gld >= self.GOLD_FLIGHT and spy < 0:
            score += 15
            signals.append({'code': 'GOLD_FLIGHT', 'severity': 'high',
                            'text': f'Flight-to-gold ({gld:+.1f}%) + equities baisse'})

        if tlt is not None and tlt >= self.BOND_FLIGHT and spy < 0:
            score += 10
            signals.append({'code': 'BOND_FLIGHT', 'severity': 'high',
                            'text': f'Flight-to-bonds ({tlt:+.1f}%) + equities baisse'})

        # ── Dollar squeeze ─────────────────────────────────────────────
        if dxy is not None and dxy >= self.DXY_SQUEEZE:
            score += 10
            signals.append({'code': 'DXY_SQUEEZE', 'severity': 'medium',
                            'text': f'Dollar squeeze ({dxy:+.1f}% 5j)'})

        # ── Sell everything (actions + bonds + or en baisse) ───────────
        if tlt is not None and gld is not None and spy < -1.5 and tlt < -1.0 and gld < -0.5:
            score += 20
            signals.append({'code': 'SELL_EVERYTHING', 'severity': 'critical',
                            'text': f'Sell everything : SPY {spy:+.1f}% TLT {tlt:+.1f}% GLD {gld:+.1f}%'})

        # ── Risk-on total (actions + emergents + crypto en hausse) ─────
        btc = d.get('btc_5d')
        if btc is not None and gld is not None and spy > 1.5 and btc > 3 and gld < 0:
            score = max(score - 15, 0)
            signals.append({'code': 'RISK_ON_TOTAL', 'severity': 'info',
                            'text': f'Risk-on generalisé : SPY {spy:+.1f}% BTC {btc:+.1f}%'})

        return max(0, min(100, score)), signals

    # ══════════════════════════════════════════════════════════════════════
    # COMPOSANTE 5 : Densite de signaux (20%)
    # ══════════════════════════════════════════════════════════════════════

    def _score_signal_density(self, d: dict) -> Tuple[float, List[dict]]:
        counts = [d.get(k) for k in ('carry_signals', 'cascade_signals', 'corr_signals')]
        if all(c is None for c in counts):      # aucune source lue (avant : 0 signal, donc « calme »)
            return None, []
        anomalies_n = d.get('corr_anomalies') or 0
        signals = []

        total = sum(c for c in counts if c is not None)
        # Score lineaire : 0 signaux → 0, 15+ signaux → 100
        score = min(total * 6.67, 100)

        # Bonus anomalies de correlation
        if anomalies_n >= 5:
            score = min(score + 15, 100)
            signals.append({'code': 'ANOMALY_CLUSTER', 'severity': 'high',
                            'text': f'{anomalies_n} anomalies de correlation actives'})

        if total >= 12:
            signals.append({'code': 'SIGNAL_OVERLOAD', 'severity': 'critical',
                            'text': f'{total} signaux actifs simultanement'})
        elif total >= 8:
            signals.append({'code': 'SIGNAL_DENSE', 'severity': 'high',
                            'text': f'{total} signaux actifs'})
        elif total <= 2:
            signals.append({'code': 'SIGNAL_SPARSE', 'severity': 'info',
                            'text': f'Faible activite ({total} signaux)'})

        return score, signals

    # ══════════════════════════════════════════════════════════════════════
    # CLASSIFICATION
    # ══════════════════════════════════════════════════════════════════════

    def _classify(self, composite: float, vix_s: float, indices_s: float,
                  fg_s: float, cross_s: float, density_s: float,
                  d: dict) -> Tuple[str, float]:
        """
        Classifie le regime a partir du score composite et des composantes.
        Retourne (regime, confidence).
        """
        # Valeurs absentes : None, chaque condition ne porte que sur ce qui est mesuré (avant : VIX 18, SPY 0)
        vix = d.get('vix')
        fg = d.get('fg_score')
        spy = d.get('spy_5d')
        corr_regime = d.get('corr_regime')

        def at_least(v, threshold):
            return v is not None and v >= threshold

        # ── CRISIS : composite >= 70 OU conditions critiques ───────────
        if composite >= 70:
            conf = min(0.6 + (composite - 70) * 0.013, 0.95)
            return 'CRISIS', conf

        if at_least(vix, self.VIX_PANIC) and at_least(indices_s, 60):
            return 'CRISIS', 0.85

        # ── STRESS : composite 45-70 ──────────────────────────────────
        if composite >= 45:
            conf = 0.5 + (composite - 45) * 0.016
            # Upgrade vers CRISIS si signals tres denses
            if at_least(density_s, 80) and at_least(vix_s, 70):
                return 'CRISIS', min(conf + 0.1, 0.90)
            return 'STRESS', min(conf, 0.90)

        # ── EUPHORIA : composite < 25 + conditions de complaisance ────
        if composite < 25:
            euphoria_signals = 0
            if vix is not None and vix <= self.VIX_COMPLACENT:
                euphoria_signals += 1
            if fg is not None and fg >= self.FG_EXTREME_GREED:
                euphoria_signals += 1
            if at_least(spy, self.EQUITY_STRONG_UP):
                euphoria_signals += 1
            if corr_regime == 'RISK-ON':
                euphoria_signals += 1

            if euphoria_signals >= 2:
                conf = 0.5 + euphoria_signals * 0.1
                return 'EUPHORIA', min(conf, 0.90)

        # ── RECOVERY : composite 25-45 + VIX en baisse + corr TRANSITION
        if 25 <= composite < 45:
            vix_prev = d.get('vix_prev')
            vix_declining = vix is not None and vix_prev is not None and vix < vix_prev * 0.95
            is_transition = corr_regime == 'TRANSITION'

            if vix_declining and (is_transition or (indices_s is not None and indices_s > 30)):
                return 'RECOVERY', 0.55

        # ── EXPANSION : defaut si rien d'autre ne matche ──────────────
        if composite < 35:
            conf = 0.6 + (35 - composite) * 0.01
            return 'EXPANSION', min(conf, 0.85)

        # Zone ambigue : classer par le score le plus pertinent
        if at_least(vix_s, 50) or at_least(cross_s, 50):
            return 'STRESS', 0.45
        if fg_s is not None and cross_s is not None and fg_s <= 30 and cross_s <= 30:
            return 'EXPANSION', 0.50

        return 'EXPANSION', 0.40

    # ══════════════════════════════════════════════════════════════════════
    # DETECTION DE TRANSITIONS
    # ══════════════════════════════════════════════════════════════════════

    def _detect_transitions(self, d: dict, composite: float,
                            current_regime: str) -> List[dict]:
        """Detecte les patterns de transition imminente."""
        transitions = []
        vix = d.get('vix')
        vix_prev = d.get('vix_prev')
        fg = d.get('fg_score')
        cci = d.get('cci_score')
        cpi = d.get('cpi_score')
        vix_known = vix is not None and vix_prev is not None     # avant : VIX absent remplacé par 18

        # ── Euphoria → Stress (retournement) ───────────────────────────
        if current_regime == 'EUPHORIA':
            if vix_known and vix > vix_prev * 1.10:  # VIX en hausse > 10%
                transitions.append({
                    'from': 'EUPHORIA', 'to': 'STRESS',
                    'probability': 0.4,
                    'trigger': f'VIX en hausse ({vix:.1f} vs {vix_prev:.1f}) depuis regime euphorique',
                })

        # ── Expansion → Euphoria (surchauffe) ──────────────────────────
        if current_regime == 'EXPANSION':
            if fg is not None and fg >= 75 and vix is not None and vix <= self.VIX_CALM:
                transitions.append({
                    'from': 'EXPANSION', 'to': 'EUPHORIA',
                    'probability': 0.35,
                    'trigger': f'F&G eleve ({fg:.0f}) + VIX bas ({vix:.1f}) — surchauffe possible',
                })

        # ── Stress → Crisis (escalade) ─────────────────────────────────
        if current_regime == 'STRESS':
            if cci is not None and cpi is not None and cci >= self.CCI_HIGH and cpi >= self.CPI_HIGH:
                transitions.append({
                    'from': 'STRESS', 'to': 'CRISIS',
                    'probability': 0.5,
                    'trigger': f'CCI ({cci:.0f}) + CPI ({cpi:.0f}) convergent vers crise',
                })

        # ── Crisis → Recovery (sortie) ─────────────────────────────────
        if current_regime == 'CRISIS':
            if vix_known and cci is not None and vix < vix_prev * 0.90 and cci < self.CCI_HIGH:
                transitions.append({
                    'from': 'CRISIS', 'to': 'RECOVERY',
                    'probability': 0.35,
                    'trigger': f'VIX en baisse ({vix:.1f}) + CCI en retrait ({cci:.0f})',
                })

        # ── Recovery → Expansion (normalisation) ───────────────────────
        if current_regime == 'RECOVERY':
            if composite < 25 and vix is not None and vix <= self.VIX_CALM:
                transitions.append({
                    'from': 'RECOVERY', 'to': 'EXPANSION',
                    'probability': 0.45,
                    'trigger': f'Score composite bas ({composite:.0f}) + VIX normalise ({vix:.1f})',
                })

        return transitions
