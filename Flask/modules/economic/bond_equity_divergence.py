"""
BondEquityDivergenceInterpreter — Detection de divergence obligations/actions.

Quand les yields obligataires montent (marches anticipent risque/inflation)
pendant que les actions montent aussi, c'est un signal de DENI speculatif.
Cette divergence precede historiquement les corrections majeures.

Composantes du score de divergence (0-100) :
1. Yield Momentum : variation des taux 10Y sur 5j/30j
2. Equity Momentum : variation des indices actions sur 5j/30j
3. SPY-TLT Decorrelation : quand bonds et actions montent ensemble (anormal)
4. Sovereign Stress : OAT-Bund spread + niveaux absolus JGB/T-Bond
5. Leverage Concentration : signal HHI amplifie par volume ETF

Signaux :
- BOND_EQUITY_DIVERGENCE : yields up + equities up = tension
- SOVEREIGN_CEILING : taux absolus proches des seuils critiques
- CORRELATION_BREAK : SPY-TLT decorrelation anormale
- LEVERAGE_CONCENTRATION : HHI eleve + effet de levier
- DENIAL_PHASE : divergence prolongee (>5j) sans correction
"""

import logging
from datetime import datetime
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


# Seuils critiques par zone (en %)
YIELD_CEILINGS = {
    'us_10y': {'warn': 4.80, 'critical': 5.20, 'label': 'T-Bond 10Y'},
    'us_30y': {'warn': 5.00, 'critical': 5.50, 'label': 'T-Bond 30Y'},
    'fr_10y': {'warn': 3.50, 'critical': 4.00, 'label': 'OAT 10Y'},
    'de_10y': {'warn': 2.80, 'critical': 3.10, 'label': 'Bund 10Y'},
    'jp_10y': {'warn': 3.50, 'critical': 4.00, 'label': 'JGB 10Y'},
}

# Seuils de divergence
DIVERGENCE_LEVELS = {
    'STABLE':   {'max': 25, 'label': 'Alignement normal',    'color': '#4ade80'},
    'TENSION':  {'max': 45, 'label': 'Tension latente',      'color': '#eab308'},
    'STRESS':   {'max': 65, 'label': 'Divergence active',    'color': '#f97316'},
    'CRITIQUE': {'max': 100, 'label': 'Divergence critique', 'color': '#ef4444'},
}


def cached_quant_inputs(redis_get) -> dict:
    """Entrées lues dans les caches des autres modules du Quant-Lab :
      - spy_tlt_corr / spy_tlt_corr_90d : matrices 'corr_matrix_21d' / 'corr_matrix_90d'
        de economic:correlations:signals (clés 'A|B', ordre quelconque) ;
      - hhi_score : score CRI 0-100 de economic:concentration:signals.
    (Les anciennes clés lues, 'correlation_matrix' et 'score', n'existaient pas :
    ces deux composantes restaient toujours à 0.)"""
    out = {}
    corr = redis_get('economic:correlations:signals')
    if isinstance(corr, dict):
        def _pair(matrix):
            matrix = matrix if isinstance(matrix, dict) else {}
            val = matrix.get('SPY|TLT')
            return matrix.get('TLT|SPY') if val is None else val
        current, baseline = _pair(corr.get('corr_matrix_21d')), _pair(corr.get('corr_matrix_90d'))
        if current is not None:
            out['spy_tlt_corr'] = float(current)
            if baseline is not None:
                out['spy_tlt_corr_90d'] = float(baseline)
    conc = redis_get('economic:concentration:signals')
    if isinstance(conc, dict):
        cri = conc.get('concentration_score')
        if isinstance(cri, dict) and cri.get('score') is not None:
            out['hhi_score'] = float(cri['score'])
    return out


class BondEquityDivergenceInterpreter:
    """Detecte la divergence entre marches obligataires et actions."""

    def detect(self, data: dict) -> dict:
        """
        Analyse les donnees et produit un score de divergence 0-100.

        Args:
            data: dict avec cles possibles :
                - bonds: dict (us_10y, us_2y, us_30y, fr_10y, de_10y, us_10y_5d_ago)
                - equities: dict (sp500_return_5d, sp500_return_30d)
                - spy_tlt_corr: float (correlation SPY-TLT 21j, normal ~ -0.30)
                - spy_tlt_corr_90d: float (correlation SPY-TLT 90j baseline)
                - vix: float
                - hhi_score: float (0-100, concentration HHI)
                - yield_curve_spread: float (10Y-2Y en %)
                - oat_bund_spread: float (en bps)

        Returns:
            dict complet avec score, composantes, signaux, niveau
        """
        bonds = data.get('bonds', {})
        equities = data.get('equities', {})
        signals = []

        # Chaque composante non mesurée vaut None et sort du score, ramené aux budgets des composantes mesurées
        # (audit du 16/10/2026, Q6 ; avant : 0 point, lu comme « pas de divergence »).

        # ── 1. Yield Momentum (0-25 pts) ────────────────────────────────
        yield_score = None
        us_10y = bonds.get('us_10y')
        us_10y_prev = bonds.get('us_10y_5d_ago')

        if us_10y is not None and us_10y_prev is not None:
            delta_bps = (us_10y - us_10y_prev) * 100
            # Yields en hausse = pression, > +20 bps en 5j = fort
            if delta_bps > 30:
                yield_score = 25
            elif delta_bps > 20:
                yield_score = 20
            elif delta_bps > 10:
                yield_score = 15
            elif delta_bps > 5:
                yield_score = 8
            elif delta_bps < -15:
                # Yields en forte baisse = flight to quality, pas de divergence
                yield_score = 0
            else:
                yield_score = max(0, delta_bps * 0.5)

            yield_score = round(min(25, yield_score), 1)

        # ── 2. Equity Momentum (0-25 pts) : se lit contre la tension obligataire, donc il faut les deux ──
        equity_score = None
        sp500_5d = equities.get('sp500_return_5d')

        if sp500_5d is None or yield_score is None:
            pass
        # Actions en hausse PENDANT que yields montent = divergence
        elif sp500_5d > 0 and yield_score > 5:
            # Plus les actions montent pendant la tension obligataire, plus c'est divergent
            equity_score = min(25, sp500_5d * 5)
        elif sp500_5d < -2:
            # Correction en cours = pas de divergence
            equity_score = 0
        else:
            # Actions stables ou en hausse avec des taux calmes = normal
            equity_score = 0

        if equity_score is not None:
            equity_score = round(min(25, max(0, equity_score)), 1)

        # ── 3. SPY-TLT Decorrelation (0-20 pts) ─────────────────────────
        corr_score = None
        spy_tlt = data.get('spy_tlt_corr')
        spy_tlt_baseline = data.get('spy_tlt_corr_90d')      # None : pas de référence (avant : −0,30 inventé)

        if spy_tlt is not None:
            corr_score = 0
            # Normal: SPY-TLT ~ -0.30 (inverse)
            # Anormal: SPY-TLT > 0 (bonds et actions montent ensemble)
            # Tres anormal: SPY-TLT > +0.20
            if spy_tlt > 0.20:
                corr_score = 20
                signals.append({
                    'type': 'CORRELATION_BREAK', 'severity': 'high',
                    'detail': f'SPY-TLT correlation {spy_tlt:+.2f} (normal: ~-0.30) — bonds et actions montent ensemble',
                })
            elif spy_tlt > 0:
                corr_score = 12
                signals.append({
                    'type': 'CORRELATION_BREAK', 'severity': 'medium',
                    'detail': f'SPY-TLT correlation {spy_tlt:+.2f} — decorrelation en cours',
                })
            elif spy_tlt_baseline is not None and spy_tlt > spy_tlt_baseline + 0.20:
                corr_score = 6
            # Deviation par rapport au baseline mesuré (90 j)
            if spy_tlt_baseline is not None and spy_tlt - spy_tlt_baseline > 0.30 and corr_score < 15:
                corr_score = 15
            corr_score = round(min(20, max(0, corr_score)), 1)

        # ── 4. Sovereign Stress (0-20 pts) ───────────────────────────────
        sovereign_score = 0
        sovereign_measured = False
        sovereign_alerts = []

        for key, thresholds in YIELD_CEILINGS.items():
            val = bonds.get(key)
            if val is None:
                continue
            sovereign_measured = True
            if val >= thresholds['critical']:
                sovereign_score += 6
                sovereign_alerts.append(
                    f"{thresholds['label']}: {val:.2f}% (seuil critique {thresholds['critical']}%)"
                )
            elif val >= thresholds['warn']:
                sovereign_score += 3
                sovereign_alerts.append(
                    f"{thresholds['label']}: {val:.2f}% (seuil alerte {thresholds['warn']}%)"
                )

        # OAT-Bund spread (risque souverain zone euro)
        oat_bund = data.get('oat_bund_spread')
        # Stress de crédit : successeur du TED (DCPF3M − DTB3, lot 8). Il ne compte que si ses seuils sont calés.
        from Flask.modules.economic.credit_spread import CP_TBILL_THRESHOLDS, stress_points
        cp = data.get('cp_tbill_spread') if isinstance(data.get('cp_tbill_spread'), dict) else None
        cp_val = cp.get('value') if cp else None
        cp_pts = stress_points(cp_val)
        sovereign_measured = sovereign_measured or oat_bund is not None or cp_pts is not None
        if oat_bund is not None and oat_bund > 100:
            sovereign_score += 4
            sovereign_alerts.append(f'Spread OAT-Bund: {oat_bund:.0f} bps (>100 = stress)')
        elif oat_bund is not None and oat_bund > 80:
            sovereign_score += 2

        if cp_pts:
            sovereign_score += cp_pts
            if cp_pts >= 3:
                ted_eq = max(t for t, c in CP_TBILL_THRESHOLDS.items() if cp_val > c)
                sovereign_alerts.append(f"Écart CP financier − T-bill 3 mois : {cp_val:.2f} pt au {cp['date']} "
                                        f"(seuil calé sur TED > {ted_eq:.1f})")

        sovereign_score = round(min(20, sovereign_score), 1) if sovereign_measured else None
        if sovereign_alerts:
            signals.append({
                'type': 'SOVEREIGN_CEILING', 'severity': 'high' if sovereign_score > 10 else 'medium',
                'detail': '; '.join(sovereign_alerts[:3]),
            })

        # ── 5. Leverage & Concentration (0-10 pts) ───────────────────────
        leverage_score = None
        hhi = data.get('hhi_score')          # None : concentration non lue (avant : 0)
        if hhi is None:
            pass
        elif hhi > 70:
            leverage_score = 10
            signals.append({
                'type': 'LEVERAGE_CONCENTRATION', 'severity': 'high',
                'detail': f'Concentration HHI {hhi:.0f}/100 — risque de correction amplifiee',
            })
        elif hhi > 50:
            leverage_score = 5
            signals.append({
                'type': 'LEVERAGE_CONCENTRATION', 'severity': 'medium',
                'detail': f'Concentration HHI {hhi:.0f}/100',
            })
        elif hhi > 30:
            leverage_score = 2
        else:
            leverage_score = 0
        if leverage_score is not None:
            leverage_score = round(min(10, leverage_score), 1)

        # ── Score composite : points mesurés / budgets mesurés × 100 (identique au total quand tout est mesuré) ──
        budgets = [(yield_score, 25), (equity_score, 25), (corr_score, 20), (sovereign_score, 20),
                   (leverage_score, 10)]
        measured = [(v, b) for v, b in budgets if v is not None]
        score = round(min(100, max(0, 100 * sum(v for v, _ in measured) / sum(b for _, b in measured))), 1) \
            if measured else None

        # Classification
        level, level_info = self._classify(score)

        # Signal principal de divergence
        if (yield_score or 0) > 10 and (equity_score or 0) > 10:
            signals.insert(0, {
                'type': 'BOND_EQUITY_DIVERGENCE', 'severity': 'high' if score > 50 else 'medium',
                'detail': (f'Yields +{((us_10y - us_10y_prev) * 100):.0f} bps / '
                           f'S&P500 {sp500_5d:+.1f}% (5j) — '
                           f'marches actions en deni de la tension obligataire')
                          if us_10y and us_10y_prev else
                          f'Divergence bonds/equities active — score {score:.0f}/100',
            })

        # Signal de deni prolonge
        vix = data.get('vix')
        if score is not None and score > 45 and vix is not None and vix < 20:
            signals.append({
                'type': 'DENIAL_PHASE', 'severity': 'high',
                'detail': f'Divergence {score:.0f}/100 avec VIX bas ({vix:.1f}) — complaisance des marches',
            })

        # Composantes pour le frontend
        components = {
            'yield_momentum': {
                'score': yield_score, 'max': 25,
                'label': 'Momentum Yields',
                'detail': f'10Y US: {us_10y:.2f}%' if us_10y else 'N/A',
            },
            'equity_momentum': {
                'score': equity_score, 'max': 25,
                'label': 'Momentum Actions',
                'detail': f'S&P500 5j: {sp500_5d:+.1f}%' if sp500_5d is not None else 'N/A',
            },
            'correlation': {
                'score': corr_score, 'max': 20,
                'label': 'Decorrelation SPY-TLT',
                'detail': f'Corr: {spy_tlt:+.2f}' if spy_tlt is not None else 'N/A',
            },
            'sovereign': {
                'score': sovereign_score, 'max': 20,
                'label': 'Stress Souverain',
                'detail': f'{len(sovereign_alerts)} alertes' if sovereign_alerts else
                          ('RAS' if sovereign_score is not None else 'N/A'),
            },
            'leverage': {
                'score': leverage_score, 'max': 10,
                'label': 'Concentration/Levier',
                'detail': f'HHI: {hhi:.0f}' if hhi is not None else 'N/A',
            },
        }

        # Yields absolus pour affichage
        yields_display = {}
        bond_dates = data.get('bond_dates') or {}      # {clé: {date, freq, source}} (lot 8 : taux en points datés)
        for key in ('us_10y', 'us_2y', 'us_30y', 'fr_10y', 'de_10y', 'jp_10y'):
            val = bonds.get(key)
            if val is not None:
                label = YIELD_CEILINGS.get(key, {}).get('label', key)
                ceiling = YIELD_CEILINGS.get(key, {})
                status = 'critical' if val >= ceiling.get('critical', 999) else \
                         'warn' if val >= ceiling.get('warn', 999) else 'ok'
                yields_display[key] = {
                    'value': round(val, 2), 'label': label, 'status': status,
                    **{k: v for k, v in (bond_dates.get(key) or {}).items() if k in ('date', 'freq', 'source')},
                }

        return {
            'success': True,
            'score': score,
            'level': level,
            'level_label': level_info['label'],
            'level_color': level_info['color'],
            'components': components,
            'yields': yields_display,
            'vix': round(vix, 1) if vix is not None else None,
            'yield_curve_spread': data.get('yield_curve_spread'),
            'oat_bund_spread': oat_bund,
            'signals': signals[:12],
            'computed_at': datetime.utcnow().isoformat(),
        }

    def _classify(self, score) -> Tuple[str, dict]:
        if score is None:      # aucune composante mesurée (avant : 0 « STABLE »)
            return 'UNKNOWN', {'label': 'Inconnu', 'color': '#64748b'}
        for level, info in DIVERGENCE_LEVELS.items():
            if score <= info['max']:
                return level, info
        return 'CRITIQUE', DIVERGENCE_LEVELS['CRITIQUE']
