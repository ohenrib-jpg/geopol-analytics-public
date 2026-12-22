"""
CascadeInterpreter -- Detection deterministe des cascades de crise systemique.
Pas de LLM, regles pures.

6 composantes :
  1. VIX Regime (15%) : niveau + structure terme + spike
  2. ETF Stress (20%) : dispersion sectorielle + amplitude leveraged + flight-to-safety + contagion
  3. Spread souverain (15%) : courbe 10Y-2Y + spread US-DE + mouvement 5j
  4. Facteur Z sectoriel (15%) : dissonance RSS/Social
  5. Carry Pressure (15%) : CPI existant
  6. Correlation cross-marches (20%) : sync indices + actions/obligations + USD squeeze
"""

import logging
from datetime import datetime
from typing import Optional


def _num(v) -> Optional[float]:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def leverage_deviation(lr) -> Optional[float]:
    """|levier effectif / levier théorique − 1| ; None si l'un des deux manque (avant : théorique 3,0 et effectif 0
    par défaut, ce qui fabriquait un écart de 100 %)."""
    if not isinstance(lr, dict):
        return None
    actual, theoretical = _num(lr.get('actual')), _num(lr.get('theoretical'))
    if actual is None or not theoretical:
        return None
    return abs(actual / theoretical - 1)


def _weighted(parts) -> Optional[float]:
    """Moyenne pondérée des sous-parties mesurées (None exclues) ; None si aucune."""
    known = [(v, w) for v, w in parts if v is not None]
    return sum(v * w for v, w in known) / sum(w for _, w in known) if known else None


def cascade_context_inputs(carry: Optional[dict], facteur_z, facteur_z_history) -> dict:
    """Entrées carry et Facteur Z du CCI, lues dans Redis. Une valeur absente reste None (audit du 16/10/2026, Q3 ;
    avant : CPI 0, tendance « stable » sans historique et « rising » face à une moyenne précédente absente comptée 0)."""
    d = {}
    if isinstance(carry, dict) and carry.get('success'):
        cpi = carry.get('cpi')
        d['carry_cpi'] = _num(cpi.get('score')) if isinstance(cpi, dict) else None
        sc = carry.get('signal_count')
        d['carry_signal_count'] = int(sc) if _num(sc) is not None else len(carry.get('signals') or [])
    if isinstance(facteur_z, list):
        z_vals = [abs(float(x['z'])) for x in facteur_z if isinstance(x, dict) and _num(x.get('z')) is not None]
        if z_vals:
            avg = sum(z_vals) / len(z_vals)
            d['facteur_z_avg'] = avg
            d['facteur_z_divergent'] = sum(1 for z in z_vals if z > 1.5)
            prev = facteur_z_history[-2] if isinstance(facteur_z_history, list) and len(facteur_z_history) >= 2 \
                else None
            prev_avg = _num(prev.get('avg_z')) if isinstance(prev, dict) else None
            d['facteur_z_trend'] = None if prev_avg is None else (
                'rising' if avg > prev_avg + 0.2 else 'falling' if avg < prev_avg - 0.2 else 'stable')
    return d

logger = logging.getLogger(__name__)


class CascadeInterpreter:
    """Analyse 6 vecteurs de contagion et calcule le Crisis Cascade Index."""

    # --- Seuils VIX ---
    VIX_CALM = 16
    VIX_WATCH = 20
    VIX_ELEVATED = 25
    VIX_PANIC = 30
    VIX_SPIKE_PCT = 20  # % variation 1j pour spike

    # --- Seuils ETF ---
    SECTOR_DISP_LOW = 1.0     # ecart-type rendements sectoriels (%)
    SECTOR_DISP_MED = 2.0
    SECTOR_DISP_HIGH = 3.0
    LEVERAGE_DEV_LOW = 0.05   # deviation ratio leveraged vs theorique
    LEVERAGE_DEV_MED = 0.10
    LEVERAGE_DEV_HIGH = 0.20
    SAFETY_SPREAD_LOW = 2.0   # spread flight-to-safety (%)
    SAFETY_SPREAD_MED = 4.0
    SAFETY_SPREAD_HIGH = 6.0
    CONTAGION_SECTOR_COUNT = 2  # nb secteurs en baisse >1%

    # --- Seuils spread souverain ---
    CURVE_FLAT_BPS = 50       # spread 10Y-2Y en bps
    SPREAD_US_DE_HIGH = 2.0   # spread US-DE 10Y en %
    SPREAD_US_DE_EXTREME = 2.5
    YIELD_MOVE_BPS = 20       # mouvement 5j en bps

    # --- Seuils correlation ---
    CROSS_CORR_HIGH = 0.85
    DXY_SQUEEZE_PCT = 2.0     # DXY variation 5j

    def interpret(self, cascade_data: dict) -> list:
        """
        Analyse les donnees multi-vecteurs et retourne des signaux.

        Args:
            cascade_data: dict avec cles :
                - vix, vix_prev: VIX actuel et veille
                - vix_3m: VIX 3 mois (pour structure terme)
                - sector_returns_5d: dict {XLE: -1.2, XLF: 0.5, ...} rendements 5j (%)
                - leveraged_ratios: dict {TQQQ: {actual: 3.2, theoretical: 3.0}, ...}
                - etf_gld_5d, etf_tlt_5d, etf_spy_5d: rendements 5j (%)
                - sectors_down_count: int (nb secteurs en baisse >1% sur 5j)
                - spread_10y_2y: float (spread en %)
                - spread_us_de: float (spread US-DE 10Y en %)
                - yield_10y_move_5d: float (mouvement 10Y 5j en bps)
                - facteur_z_avg: float (|Z| moyen)
                - facteur_z_divergent: int (nb secteurs |Z|>1.5)
                - facteur_z_trend: str ('rising', 'stable', 'falling')
                - carry_cpi: float (CPI score 0-100)
                - carry_signal_count: int
                - corr_sp_nk_5d: float (correlation S&P/Nikkei 5j)
                - corr_sp_stoxx_5d: float (correlation S&P/EuroStoxx 5j)
                - bonds_equities_both_down: bool
                - dxy_move_5d: float (variation DXY 5j %)

        Returns:
            list de dicts: [{signal, badge, color, description, severity, value}, ...]
        """
        signals = []

        # ── 1. VIX Regime ───────────────────────────────────────────
        vix = cascade_data.get('vix')
        vix_prev = cascade_data.get('vix_prev')
        vix_3m = cascade_data.get('vix_3m')

        if vix is not None:
            if vix > self.VIX_PANIC:
                signals.append({
                    'signal': 'VIX_PANIC',
                    'badge': 'VIX PANIQUE',
                    'color': '#ef4444',
                    'description': f'VIX a {vix:.1f} — zone de panique, sell-off generalise',
                    'severity': 'critical',
                    'value': round(vix, 1),
                })
            elif vix > self.VIX_ELEVATED:
                signals.append({
                    'signal': 'VIX_ELEVATED',
                    'badge': 'VIX ELEVE',
                    'color': '#ff9f1c',
                    'description': f'VIX a {vix:.1f} — stress marche significatif',
                    'severity': 'high',
                    'value': round(vix, 1),
                })

            # Spike 1j
            if vix_prev and vix_prev > 0:
                spike = ((vix - vix_prev) / vix_prev) * 100
                if spike > self.VIX_SPIKE_PCT:
                    signals.append({
                        'signal': 'VIX_SPIKE',
                        'badge': 'VIX SPIKE',
                        'color': '#ef4444',
                        'description': f'VIX +{spike:.0f}% en 24h — choc de volatilite',
                        'severity': 'critical',
                        'value': round(spike, 1),
                    })

            # Structure terme (backwardation = stress)
            if vix_3m and vix_3m > 0:
                term_ratio = vix / vix_3m
                if term_ratio > 1.0:
                    signals.append({
                        'signal': 'VIX_BACKWARDATION',
                        'badge': 'BACKWARDATION',
                        'color': '#ff6b35',
                        'description': f'VIX en backwardation (ratio {term_ratio:.2f}) — stress court terme',
                        'severity': 'high',
                        'value': round(term_ratio, 2),
                    })

        # ── 2. ETF Stress ───────────────────────────────────────────
        # 2a. Dispersion sectorielle
        sector_returns = cascade_data.get('sector_returns_5d', {})
        if sector_returns and len(sector_returns) >= 5:
            vals = list(sector_returns.values())
            mean_r = sum(vals) / len(vals)
            std_r = (sum((v - mean_r) ** 2 for v in vals) / len(vals)) ** 0.5
            if std_r > self.SECTOR_DISP_HIGH:
                signals.append({
                    'signal': 'SECTOR_DISPERSION_EXTREME',
                    'badge': 'DISPERSION EXTREME',
                    'color': '#ef4444',
                    'description': f'Ecart-type sectoriel {std_r:.2f}% — rotation panique',
                    'severity': 'critical',
                    'value': round(std_r, 2),
                })
            elif std_r > self.SECTOR_DISP_MED:
                signals.append({
                    'signal': 'SECTOR_DISPERSION_HIGH',
                    'badge': 'DISPERSION',
                    'color': '#ff9f1c',
                    'description': f'Ecart-type sectoriel {std_r:.2f}% — divergence inter-sectorielle',
                    'severity': 'high',
                    'value': round(std_r, 2),
                })

        # 2b. Amplitude leveraged
        lev_ratios = cascade_data.get('leveraged_ratios', {})
        for name, lr in lev_ratios.items():
            dev = leverage_deviation(lr)
            if dev is None:
                continue
            if dev > self.LEVERAGE_DEV_HIGH:
                signals.append({
                    'signal': f'LEVERAGE_STRESS_{name}',
                    'badge': f'{name} STRESS',
                    'color': '#ef4444',
                    'description': f'{name} deviation {dev:.0%} vs ratio theorique — rebalancement force',
                    'severity': 'critical',
                    'value': round(dev * 100, 1),
                })
            elif dev > self.LEVERAGE_DEV_MED:
                signals.append({
                    'signal': f'LEVERAGE_DEVIATION_{name}',
                    'badge': f'{name} DEVIATION',
                    'color': '#ff9f1c',
                    'description': f'{name} deviation {dev:.0%} — volatility decay eleve',
                    'severity': 'high',
                    'value': round(dev * 100, 1),
                })

        # 2c. Flight-to-Safety
        gld_5d = cascade_data.get('etf_gld_5d')
        tlt_5d = cascade_data.get('etf_tlt_5d')
        spy_5d = cascade_data.get('etf_spy_5d')
        if None not in (gld_5d, tlt_5d, spy_5d) and gld_5d > 0 and tlt_5d > 0 and spy_5d < 0:
            safety_spread = (gld_5d + tlt_5d) - spy_5d
            if safety_spread > self.SAFETY_SPREAD_HIGH:
                signals.append({
                    'signal': 'FLIGHT_TO_SAFETY_EXTREME',
                    'badge': 'FUITE MASSIVE',
                    'color': '#ef4444',
                    'description': f'GLD+TLT +{gld_5d+tlt_5d:.1f}% vs SPY {spy_5d:+.1f}% — fuite vers refuges',
                    'severity': 'critical',
                    'value': round(safety_spread, 2),
                })
            elif safety_spread > self.SAFETY_SPREAD_LOW:
                signals.append({
                    'signal': 'FLIGHT_TO_SAFETY',
                    'badge': 'FLIGHT-TO-SAFETY',
                    'color': '#fbbf24',
                    'description': f'Refuges en hausse, indices en baisse — rotation defensive',
                    'severity': 'medium',
                    'value': round(safety_spread, 2),
                })

        # 2d. Contagion cross-sectorielle
        sectors_down = cascade_data.get('sectors_down_count')
        if sectors_down is None:
            pass
        elif sectors_down >= 8:
            signals.append({
                'signal': 'CROSS_SECTOR_CONTAGION_EXTREME',
                'badge': 'SELL-OFF GENERALISE',
                'color': '#ef4444',
                'description': f'{sectors_down}/11 secteurs en baisse >1% — capitulation',
                'severity': 'critical',
                'value': sectors_down,
            })
        elif sectors_down >= 5:
            signals.append({
                'signal': 'CROSS_SECTOR_CONTAGION',
                'badge': 'CONTAGION SECTORIELLE',
                'color': '#ff6b35',
                'description': f'{sectors_down}/11 secteurs en baisse >1% — contagion elargie',
                'severity': 'high',
                'value': sectors_down,
            })

        # ── 3. Spread souverain ─────────────────────────────────────
        spread_10y2y = cascade_data.get('spread_10y_2y')
        if spread_10y2y is not None:
            spread_bps = spread_10y2y * 100
            if spread_bps < 0:
                signals.append({
                    'signal': 'YIELD_CURVE_INVERTED',
                    'badge': 'COURBE INVERSEE',
                    'color': '#ef4444',
                    'description': f'Courbe inversee ({spread_bps:.0f} bps) — signal recessif',
                    'severity': 'critical',
                    'value': round(spread_bps, 0),
                })
            elif spread_bps < self.CURVE_FLAT_BPS:
                signals.append({
                    'signal': 'YIELD_CURVE_FLAT',
                    'badge': 'COURBE PLATE',
                    'color': '#fbbf24',
                    'description': f'Spread 10Y-2Y aplati ({spread_bps:.0f} bps) — pression',
                    'severity': 'medium',
                    'value': round(spread_bps, 0),
                })

        spread_us_de = cascade_data.get('spread_us_de')
        if spread_us_de is not None:
            if spread_us_de > self.SPREAD_US_DE_EXTREME:
                signals.append({
                    'signal': 'SPREAD_US_DE_EXTREME',
                    'badge': 'SPREAD US-DE',
                    'color': '#ff6b35',
                    'description': f'Spread US-DE {spread_us_de:.2f}% — tension credit transatlantique',
                    'severity': 'high',
                    'value': round(spread_us_de, 2),
                })

        yield_move = cascade_data.get('yield_10y_move_5d')
        if yield_move is not None and abs(yield_move) > self.YIELD_MOVE_BPS:
            direction = 'hausse' if yield_move > 0 else 'baisse'
            signals.append({
                'signal': 'YIELD_SHARP_MOVE',
                'badge': f'TAUX {direction.upper()}',
                'color': '#ff9f1c',
                'description': f'10Y US {yield_move:+.0f} bps en 5j — stress obligataire',
                'severity': 'high',
                'value': round(yield_move, 0),
            })

        # ── 4. Facteur Z ───────────────────────────────────────────
        fz_avg = cascade_data.get('facteur_z_avg')
        fz_divergent = cascade_data.get('facteur_z_divergent', 0)
        if fz_avg is not None and fz_avg > 2.0:
            signals.append({
                'signal': 'FACTEUR_Z_EXTREME',
                'badge': 'DISSONANCE EXTREME',
                'color': '#ef4444',
                'description': f'|Z| moyen = {fz_avg:.2f} — narratif RSS/Social tres divergent',
                'severity': 'critical',
                'value': round(fz_avg, 2),
            })
        elif fz_avg is not None and fz_avg > 1.5:
            signals.append({
                'signal': 'FACTEUR_Z_HIGH',
                'badge': 'DISSONANCE',
                'color': '#fbbf24',
                'description': f'|Z| moyen = {fz_avg:.2f} sur {fz_divergent} secteurs — tension narrative',
                'severity': 'medium',
                'value': round(fz_avg, 2),
            })

        # ── 5. Carry Pressure ───────────────────────────────────────
        carry_cpi = cascade_data.get('carry_cpi')
        carry_sigs = cascade_data.get('carry_signal_count', 0)
        if carry_cpi is None:
            pass
        elif carry_cpi > 60:
            signals.append({
                'signal': 'CARRY_PRESSURE_HIGH',
                'badge': 'CARRY PRESSION',
                'color': '#ff6b35',
                'description': f'Carry Pressure Index {carry_cpi:.0f}/100 — risque de denouement',
                'severity': 'high',
                'value': round(carry_cpi, 1),
            })
        elif carry_cpi > 40:
            signals.append({
                'signal': 'CARRY_PRESSURE_ELEVATED',
                'badge': 'CARRY ELEVE',
                'color': '#fbbf24',
                'description': f'CPI {carry_cpi:.0f}/100 avec {carry_sigs} signaux actifs',
                'severity': 'medium',
                'value': round(carry_cpi, 1),
            })

        # ── 6. Correlation cross-marches ────────────────────────────
        corr_sp_nk = cascade_data.get('corr_sp_nk_5d')
        corr_sp_stoxx = cascade_data.get('corr_sp_stoxx_5d')
        if corr_sp_nk is not None and corr_sp_nk > self.CROSS_CORR_HIGH:
            signals.append({
                'signal': 'SYNC_GLOBAL',
                'badge': 'SYNC GLOBALE',
                'color': '#ff6b35',
                'description': f'Correlation S&P (J) / Nikkei (J+1) {corr_sp_nk:.2f} — marches synchronises',
                'severity': 'high',
                'value': round(corr_sp_nk, 2),
            })

        both_down = cascade_data.get('bonds_equities_both_down')
        if both_down:
            signals.append({
                'signal': 'SELL_EVERYTHING',
                'badge': 'SELL EVERYTHING',
                'color': '#ef4444',
                'description': 'Actions ET obligations en baisse — liquidation generalisee',
                'severity': 'critical',
                'value': 1,
            })

        dxy_move = cascade_data.get('dxy_move_5d')
        if dxy_move is not None and dxy_move > self.DXY_SQUEEZE_PCT:
            signals.append({
                'signal': 'USD_SQUEEZE',
                'badge': 'DOLLAR SQUEEZE',
                'color': '#ff6b35',
                'description': f'DXY +{dxy_move:.1f}% en 5j — dollar squeeze, pression EM',
                'severity': 'high',
                'value': round(dxy_move, 1),
            })

        return signals

    def compute_cascade_index(self, cascade_data: dict) -> dict:
        """
        Calcule le Crisis Cascade Index (CCI) composite 0-100.

        Composantes :
          1. VIX Regime (15%)
          2. ETF Stress (20%)
          3. Spread souverain (15%)
          4. Facteur Z sectoriel (15%)
          5. Carry Pressure (15%)
          6. Correlation cross-marches (20%)

        Returns:
            dict: {score, level, color, components, active_vectors}
        """
        components = {}
        import math

        # ── C1 : VIX Regime (15%) ───────────────────────────────────
        vix = cascade_data.get('vix')
        vix_prev = cascade_data.get('vix_prev')
        vix_3m = cascade_data.get('vix_3m')

        # FN-03 : VIX absent → composante None (pas de fallback 15)
        if vix is None:
            c1 = None
            components['vix_regime'] = {'score': None, 'weight': 15, 'detail': 'N/A'}
        else:
            # Niveau VIX : 12→0, 40→100
            vix_level = min(max((vix - 12) / 28.0, 0), 1) * 100

            # Structure terme bonus
            term_bonus = 0
            if vix_3m and vix_3m > 0:
                ratio = vix / vix_3m
                if ratio > 1.0:
                    term_bonus = min(30, (ratio - 1.0) * 150)  # backwardation boost

            # Spike bonus
            spike_bonus = 0
            if vix_prev and vix_prev > 0:
                spike_pct = ((vix - vix_prev) / vix_prev) * 100
                if spike_pct > 20:
                    spike_bonus = 25

            c1 = min(vix_level + term_bonus + spike_bonus, 100)
            components['vix_regime'] = {
                'score': round(c1, 1), 'weight': 15,
                'detail': f'VIX {vix:.1f} | terme {vix/vix_3m:.2f}' if vix_3m else f'VIX {vix:.1f}',
            }

        # ── C2 : ETF Stress (20%) ──────────────────────────────────
        # Chaque vecteur sans aucune donnée vaut None : son poids est redistribué
        # au lieu de tirer l'indice vers « calme ».
        # 2a. Dispersion sectorielle (5/20)
        sector_returns = cascade_data.get('sector_returns_5d', {})
        # Chaque sous-vecteur non mesuré vaut None et sort de la moyenne (audit du 16/10/2026, Q3 ; avant : 0 « calme »)
        std_r = None
        if sector_returns and len(sector_returns) >= 5:
            vals = list(sector_returns.values())
            mean_r = sum(vals) / len(vals)
            std_r = (sum((v - mean_r) ** 2 for v in vals) / len(vals)) ** 0.5
            c2a = min(max(std_r / 4.0, 0), 1) * 100  # 0%→0, 4%→100
        else:
            c2a = None

        # 2b. Amplitude leveraged (5/20)
        lev_devs = [d for d in (leverage_deviation(lr) for lr in (cascade_data.get('leveraged_ratios') or {}).values())
                    if d is not None]
        avg_lev_dev = sum(lev_devs) / len(lev_devs) if lev_devs else None
        c2b = min(max(avg_lev_dev / 0.25, 0), 1) * 100 if avg_lev_dev is not None else None  # 0→0, 25%→100

        # 2c. Flight-to-Safety (5/20) : mesuré si les trois rendements le sont (0 si la fuite n'a pas lieu)
        gld_5d = cascade_data.get('etf_gld_5d')
        tlt_5d = cascade_data.get('etf_tlt_5d')
        spy_5d = cascade_data.get('etf_spy_5d')
        safety_spread = None
        if None in (gld_5d, tlt_5d, spy_5d):
            c2c = None
        elif gld_5d > 0 and tlt_5d > 0 and spy_5d < 0:
            safety_spread = (gld_5d + tlt_5d) - spy_5d
            c2c = min(max(safety_spread / 8.0, 0), 1) * 100  # 0→0, 8%→100
        else:
            c2c = 0

        # 2d. Contagion cross-sectorielle (5/20)
        sectors_down = cascade_data.get('sectors_down_count')
        c2d = min(max(sectors_down / 11.0, 0), 1) * 100 if sectors_down is not None else None

        c2 = _weighted([(c2a, 1), (c2b, 1), (c2c, 1), (c2d, 1)])
        if c2 is not None:
            def _f(v, fmt):
                return format(v, fmt) if v is not None else '—'
            components['etf_stress'] = {
                'score': round(c2, 1), 'weight': 20,
                'detail': f"disp {_f(std_r, '.1f')}% | lev {_f(avg_lev_dev, '.0%')} | "
                          f"safety {_f(safety_spread, '.1f')}% | {_f(sectors_down, 'd')}/11 down",
            }
        else:
            components['etf_stress'] = {'score': None, 'weight': 20, 'detail': 'N/A'}

        # ── C3 : Spread souverain (15%) ─────────────────────────────
        spread_10y2y = cascade_data.get('spread_10y_2y')
        spread_us_de = cascade_data.get('spread_us_de')
        yield_move = cascade_data.get('yield_10y_move_5d')

        # Courbe 10Y-2Y : inversee → 100, >100bps → 0
        c3a = None
        if spread_10y2y is not None:
            bps = spread_10y2y * 100
            if bps < 0:
                c3a = min(80 + abs(bps), 100)
            elif bps < 50:
                c3a = max(0, 60 - bps)
            else:
                c3a = 0

        # Spread US-DE : 0→0, 3%→100
        c3b = min(max(spread_us_de / 3.0, 0), 1) * 100 if spread_us_de is not None else None

        # Mouvement 10Y 5j : 0→0, 50bps→100
        c3c = min(max(abs(yield_move) / 50.0, 0), 1) * 100 if yield_move is not None else None

        # Parties mesurées seulement (avant : une partie absente comptait 0 avec son poids)
        c3 = _weighted([(c3a, 0.40), (c3b, 0.30), (c3c, 0.30)])
        if c3 is None:
            components['sovereign_spread'] = {'score': None, 'weight': 15, 'detail': 'N/A'}
        else:
            components['sovereign_spread'] = {
                'score': round(c3, 1), 'weight': 15,
                'detail': ' | '.join(x for x in (
                    f'10Y-2Y {spread_10y2y * 100:.0f}bps' if spread_10y2y is not None else '10Y-2Y —',
                    f'US-DE {spread_us_de:.2f}%' if spread_us_de is not None else 'US-DE —',
                    f'move {yield_move:+.0f}bps' if yield_move is not None else 'move —')),
            }

        # ── C4 : Facteur Z sectoriel (15%) ──────────────────────────
        fz_avg = cascade_data.get('facteur_z_avg')
        fz_divergent = cascade_data.get('facteur_z_divergent', 0)
        fz_trend = cascade_data.get('facteur_z_trend')      # None : pas d'historique comparable

        if fz_avg is None:
            c4 = None
            components['facteur_z'] = {'score': None, 'weight': 15, 'detail': 'N/A'}
        else:
            # |Z| moyen : 0→0, 3→100
            c4_base = min(max(fz_avg / 3.0, 0), 1) * 100
            # Bonus nb divergents : 0→0, 4+→+20
            c4_div = min(max(fz_divergent / 4.0, 0), 1) * 20
            # Bonus tendance haussiere
            c4_trend = 20 if fz_trend == 'rising' else 0
            c4 = min(c4_base + c4_div + c4_trend, 100)
            components['facteur_z'] = {
                'score': round(c4, 1), 'weight': 15,
                'detail': f"|Z|={fz_avg:.2f} | {fz_divergent} divg | {fz_trend or 'tendance inconnue'}",
            }

        # ── C5 : Carry Pressure (15%) ───────────────────────────────
        carry_cpi = cascade_data.get('carry_cpi')
        carry_sigs = cascade_data.get('carry_signal_count', 0)

        if carry_cpi is None:
            c5 = None
            components['carry_pressure'] = {'score': None, 'weight': 15, 'detail': 'N/A'}
        else:
            # Lecture directe CPI normalisee
            c5_base = min(max(carry_cpi, 0), 100)
            # Bonus nb signaux : +10 par signal au-dela de 1
            c5_sig_bonus = min(max((carry_sigs - 1) * 10, 0), 30)
            c5 = min(c5_base + c5_sig_bonus, 100)
            components['carry_pressure'] = {
                'score': round(c5, 1), 'weight': 15,
                'detail': f'CPI {carry_cpi:.0f} | {carry_sigs} signaux',
            }

        # ── C6 : Correlation cross-marches (20%) ────────────────────
        corrs = [abs(c) for c in (cascade_data.get('corr_sp_nk_5d'),
                                  cascade_data.get('corr_sp_stoxx_5d')) if c is not None]
        both_down = cascade_data.get('bonds_equities_both_down')
        dxy_move = cascade_data.get('dxy_move_5d')

        if not corrs and both_down is None and dxy_move is None:
            c6 = None
            components['cross_market'] = {'score': None, 'weight': 20, 'detail': 'N/A'}
        else:
            # Correlation globale : 0.5→0, 1.0→100
            avg_corr = sum(corrs) / len(corrs) if corrs else None
            c6a = min(max((avg_corr - 0.5) / 0.5, 0), 1) * 100 if avg_corr is not None else None

            # Sell everything : actions + obligations en baisse (None : l'une des deux séries manque)
            c6b = None if both_down is None else (100 if both_down else 0)

            # Dollar squeeze : DXY +2% = 33, +4% = 100
            c6c = None if dxy_move is None else (
                min(max((abs(dxy_move) - 1) / 3.0, 0), 1) * 100 if dxy_move > 0 else 0)

            # Parties mesurées seulement (avant : corrélation, vente généralisée et dollar absents comptaient 0)
            c6 = _weighted([(c6a, 0.40), (c6b, 0.35), (c6c, 0.25)])
            components['cross_market'] = {
                'score': round(c6, 1), 'weight': 20,
                'detail': ' | '.join((f'corr {avg_corr:.2f}' if avg_corr is not None else 'corr —',
                                      f'sell-all={both_down}' if both_down is not None else 'sell-all —',
                                      f'DXY {dxy_move:+.1f}%' if dxy_move is not None else 'DXY —')),
            }

        # ── Score composite CCI (FN-03 : redistribue si composante None) ──
        _cparts = [(c1, 0.15), (c2, 0.20), (c3, 0.15),
                   (c4, 0.15), (c5, 0.15), (c6, 0.20)]
        _composite = _weighted(_cparts)
        score = round(min(max(_composite, 0), 100), 1) if _composite is not None else None

        # Compter vecteurs actifs (composante > 30) ; un vecteur sans donnée n'est pas actif
        active_vectors = sum(1 for c in [c1, c2, c3, c4, c5, c6] if c is not None and c > 30)

        # Niveau (aucune composante mesurée : UNKNOWN ; avant : 0 « CALM »)
        if score is None:
            level, color = 'UNKNOWN', '#64748b'
        elif score >= 80:
            level, color = 'CRITICAL', '#ef4444'
        elif score >= 60:
            level, color = 'HIGH', '#ff6b35'
        elif score >= 40:
            level, color = 'ELEVATED', '#ff9f1c'
        elif score >= 20:
            level, color = 'WATCH', '#4aa3ff'
        else:
            level, color = 'CALM', '#2fd968'

        return {
            'score': score,
            'level': level,
            'color': color,
            'components': components,
            'active_vectors': active_vectors,
        }

    def format_cascade_summary(self, cascade_data: dict) -> list:
        """Retourne un resume des metriques cascade actuelles."""
        summary = []

        vix = cascade_data.get('vix')
        if vix is not None:
            summary.append({'name': 'VIX', 'value': round(vix, 1), 'unit': '', 'source': 'yFinance'})

        vix_3m = cascade_data.get('vix_3m')
        if vix and vix_3m:
            summary.append({'name': 'VIX/VIX3M', 'value': round(vix / vix_3m, 2),
                           'unit': '', 'source': 'calc'})

        spy_5d = cascade_data.get('etf_spy_5d')
        if spy_5d is not None:
            summary.append({'name': 'SPY 5j', 'value': round(spy_5d, 2), 'unit': '%', 'source': 'yFinance'})

        gld_5d = cascade_data.get('etf_gld_5d')
        if gld_5d is not None:
            summary.append({'name': 'GLD 5j', 'value': round(gld_5d, 2), 'unit': '%', 'source': 'yFinance'})

        tlt_5d = cascade_data.get('etf_tlt_5d')
        if tlt_5d is not None:
            summary.append({'name': 'TLT 5j', 'value': round(tlt_5d, 2), 'unit': '%', 'source': 'yFinance'})

        spread = cascade_data.get('spread_10y_2y')
        if spread is not None:
            summary.append({'name': 'Spread 10Y-2Y', 'value': round(spread * 100, 0),
                           'unit': 'bps', 'source': 'yFinance'})

        carry = cascade_data.get('carry_cpi')
        if carry is not None:
            summary.append({'name': 'Carry CPI', 'value': round(carry, 1),
                           'unit': '/100', 'source': 'Redis'})

        fz = cascade_data.get('facteur_z_avg')
        if fz is not None:
            summary.append({'name': 'Facteur Z', 'value': round(fz, 2),
                           'unit': '|Z|', 'source': 'Redis'})

        sectors_down = cascade_data.get('sectors_down_count')
        if sectors_down is not None:
            summary.append({'name': 'Secteurs en baisse', 'value': sectors_down,
                           'unit': '/11', 'source': 'calc'})

        dxy = cascade_data.get('dxy_move_5d')
        if dxy is not None:
            summary.append({'name': 'DXY 5j', 'value': round(dxy, 2), 'unit': '%', 'source': 'yFinance'})

        return summary
