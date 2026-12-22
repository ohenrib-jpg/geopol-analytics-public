"""
LogisticsStressIndex (LSI) -- Indicateur composite de stress logistique mondial.
Croise primes d'assurance maritime (proxy), volumes chokepoints, dépendances
commerciales, concentration fournisseurs, densité AIS et volatilité FX.

10 composantes pondérées (poids des classes ci-dessous) :
  BDI anomalie (double horizon 30j/1an), tanker spread FX-adjusted, HHI route concentration, trade dependency,
  FX volatility corridors, AIS chokepoint density delta, price volatility commodities, energy corridor ESI
  (vulnérabilité des importateurs DE, FR, IT, JP, GB), presse maritime (RSS) ;
  occupation des ports (écart de chaque port à ses passages précédents, pondéré par la capacité ; décision Q26 de
  l'auteur du 11/12/2026, protocole `protocols/lsi_ports.md` : 0,15, les autres ×0,85).

Une composante sans donnée vaut None : elle est exclue et son poids redistribué
(confidence = part des composantes disponibles). Une source en panne ne doit pas
faire passer la logistique pour « fluide ».

Niveaux :
  FLUIDE     (0-25)  -- Flux normaux, primes stables
  TENDU      (25-45) -- Tensions naissantes, primes en hausse
  PERTURBE   (45-65) -- Perturbations actives, rerouting probable
  CRITIQUE   (65-85) -- Disruptions majeures, primes x2+
  BLOQUE     (85-100)-- Fermeture de route, embargo, conflit actif

Inputs (100% Redis cache, 0 appel API) :
  - BDI + tanker ETFs (yFinance, pré-cachés par Celery)
  - FX corridors (USDCNY, USDRUB, EURUSD, USDBRL, USDSAR)
  - HHI matériaux (flux:risk:*)
  - Trade dependency (flux:risk:*)
  - AIS chokepoint density (map:maritime:*)
  - Price volatility commodities (flux:prices:yf:*)
  - Energy ESI supplier countries (energy:esi:all)
"""

import logging
import math
from datetime import datetime
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


# ── Niveaux LSI ──────────────────────────────────────────────────────────────
LSI_LEVELS = {
    'FLUIDE':    {'code': 1, 'label': 'Fluide',    'color': '#22c55e', 'max': 25},
    'TENDU':     {'code': 2, 'label': 'Tendu',     'color': '#eab308', 'max': 45},
    'PERTURBE':  {'code': 3, 'label': 'Perturbé',  'color': '#f97316', 'max': 65},
    'CRITIQUE':  {'code': 4, 'label': 'Critique',  'color': '#ef4444', 'max': 85},
    'BLOQUE':    {'code': 5, 'label': 'Bloqué',    'color': '#991b1b', 'max': 100},
}
LSI_UNKNOWN = {'code': 0, 'label': 'Inconnu', 'color': '#64748b', 'max': None}

# ── Corridors commerciaux et FX associés ─────────────────────────────────────
# origin : pays d'origine des marchandises (ISO) ; destination : région des flux stratégiques (EU27, AMERICAS, ASIAPAC).
# Le graphe OMEGA relie un corridor aux matériaux que ses pays d'origine produisent, pour sa région de destination (O2).
_ME_ORIGIN = ['SA', 'AE', 'IQ', 'IR', 'KW', 'QA', 'OM', 'BH']
TRADE_CORRIDORS = {
    'CN_EU':  {'fx': 'USDCNY',  'route': ['Malacca', 'Suez'],       'label': 'Chine → Europe',
               'origin': ['CN'], 'destination': 'EU27'},
    'CN_US':  {'fx': 'USDCNY',  'route': ['Malacca', 'Panama'],     'label': 'Chine → USA',
               'origin': ['CN'], 'destination': 'AMERICAS'},
    'ME_EU':  {'fx': 'USDSAR',  'route': ['Hormuz', 'Suez'],        'label': 'Moyen-Orient → Europe',
               'origin': _ME_ORIGIN, 'destination': 'EU27'},
    'ME_Asia':{'fx': 'USDSAR',  'route': ['Hormuz', 'Malacca'],     'label': 'Moyen-Orient → Asie',
               'origin': _ME_ORIGIN, 'destination': 'ASIAPAC'},
    'RU_EU':  {'fx': 'USDRUB',  'route': ['Bosphore'],              'label': 'Russie → Europe',
               'origin': ['RU'], 'destination': 'EU27'},
    'BR_EU':  {'fx': 'USDBRL',  'route': ['Atlantique'],            'label': 'Brésil → Europe',
               'origin': ['BR'], 'destination': 'EU27'},
    'US_EU':  {'fx': 'EURUSD',  'route': ['Atlantique'],            'label': 'USA → Europe',
               'origin': ['US'], 'destination': 'EU27'},
}

# ── Chokepoints mondiaux ─────────────────────────────────────────────────────
CHOKEPOINTS = {
    'Hormuz':   {'oil_mbpd': 21.0, 'share_global': 0.21, 'risk_base': 0.7},
    'Malacca':  {'oil_mbpd': 16.0, 'share_global': 0.16, 'risk_base': 0.3},
    'Suez':     {'oil_mbpd': 9.0,  'share_global': 0.09, 'risk_base': 0.6},
    'Panama':   {'oil_mbpd': 1.0,  'share_global': 0.01, 'risk_base': 0.4},
    'Bosphore': {'oil_mbpd': 3.0,  'share_global': 0.03, 'risk_base': 0.5},
}

# ── Tickers yFinance pour le shipping ────────────────────────────────────────
SHIPPING_TICKERS = {
    'bdi_proxy': 'BDRY',       # Breakwave Dry Bulk Shipping ETF (proxy BDI)
    'tanker_1':  'NAT',        # Nordic American Tankers
    'tanker_2':  'STNG',       # Scorpio Tankers
    'tanker_3':  'FRO',        # Frontline (VLCC)
}

FX_TICKERS = {
    'USDCNY': 'CNY=X',
    'USDRUB': 'RUB=X',
    'EURUSD': 'EURUSD=X',
    'USDBRL': 'BRL=X',
    'USDSAR': 'SAR=X',
}


class LogisticsStressIndex:
    """Calcule l'indice LSI à partir de données Redis pré-cachées."""

    # ── Pondérations (10 composantes, somme = 1.0) ──────────────────────
    # Ports (Q26, 11/12/2026, `protocols/lsi_ports.md`) : 0,15 ; les neuf autres gardent leurs proportions (×0,85)
    W_PORTS = 0.15
    _K = 1 - W_PORTS
    W_BDI = 0.16 * _K
    W_TANKER = 0.16 * _K
    W_HHI = 0.11 * _K
    W_TRADE_DEP = 0.11 * _K
    W_FX = 0.08 * _K
    W_AIS = 0.09 * _K
    W_VOLATILITY = 0.09 * _K
    W_ENERGY = 0.09 * _K
    W_RSS = 0.11 * _K   # Signal prédictif RSS multilingue (avancé vs AIS)

    # Composante des ports (protocole § 3 à 5), fixée avant tout calcul
    PORTS_SCALE = 4.0           # score = min(100, 4 × écart absolu moyen en points) : 25 points = 100
    PORTS_MIN = 6               # ports avec un écart, au moins
    PORTS_MIN_REGIONS = 2       # régions, au moins
    PORTS_SIGNAL_POINTS = 15.0  # un port à plus de 15 points de sa normale est signalé

    def detect(self, data: Dict) -> Dict:
        """Point d'entrée principal. data contient les clés Redis pré-collectées.

        Args:
            data: dict avec clés optionnelles :
                - shipping: {bdi_proxy, tanker_1..3} → {price, avg_30d, avg_1y}
                - fx: {USDCNY, USDRUB, ...} → {current, avg_30d, avg_1y, volatility_30d}
                - flux_risk: [{material, hhi, dependency, ...}, ...]
                - ais_density: {chokepoint: density_delta_pct}
                - commodities_vol: {avg_volatility_30d}
                - energy_esi: {country_code: esi_score} (from Redis energy:esi:all)

        Returns:
            dict avec score, level, composantes, signaux, corridors
        """
        components = {}
        signals = []

        # ── 1. BDI anomalie (double horizon) ──────────────────────────────
        bdi_score, bdi_signals = self._score_bdi(data.get('shipping', {}))
        components['bdi_anomaly'] = bdi_score
        signals.extend(bdi_signals)

        # ── 2. Tanker spread FX-adjusted ──────────────────────────────────
        tanker_score, tanker_signals = self._score_tanker_spread(
            data.get('shipping', {}), data.get('fx', {})
        )
        components['tanker_spread'] = tanker_score
        signals.extend(tanker_signals)

        # ── 3. HHI route concentration ────────────────────────────────────
        hhi_score, hhi_signals = self._score_hhi(data.get('flux_risk', []))
        components['hhi_concentration'] = hhi_score
        signals.extend(hhi_signals)

        # ── 4. Trade dependency ───────────────────────────────────────────
        dep_score, dep_signals = self._score_trade_dependency(data.get('flux_risk', []))
        components['trade_dependency'] = dep_score
        signals.extend(dep_signals)

        # ── 5. FX volatility corridors ────────────────────────────────────
        fx_score, fx_signals = self._score_fx_volatility(data.get('fx', {}))
        components['fx_volatility'] = fx_score
        signals.extend(fx_signals)

        # ── 6. AIS chokepoint density ─────────────────────────────────────
        ais_score, ais_signals = self._score_ais_density(data.get('ais_density', {}))
        components['ais_chokepoints'] = ais_score
        signals.extend(ais_signals)

        # ── 7. Price volatility commodities ───────────────────────────────
        vol_score, vol_signals = self._score_commodity_volatility(
            data.get('commodities_vol', {})
        )
        components['commodity_volatility'] = vol_score
        signals.extend(vol_signals)

        # ── 8. Energy corridor ESI ────────────────────────────────────────
        energy_score, energy_signals = self._score_energy_corridor(
            data.get('energy_esi', {})
        )
        components['energy_corridor'] = energy_score
        signals.extend(energy_signals)

        # ── 9. RSS maritime/logistique (signal prédictif) ─────────────────
        rss_score, rss_signals = self._score_rss_logistics(
            data.get('rss_logistics', {})
        )
        components['rss_maritime'] = rss_score
        signals.extend(rss_signals)

        # ── 10. Occupation des ports (Q26, protocols/lsi_ports.md) ─────────
        ports_score, ports_signals, ports_detail = self._score_ports(data.get('ports'))
        components['ports_congestion'] = ports_score
        signals.extend(ports_signals)

        # ── Score composite : moyenne pondérée des composantes disponibles ──
        _lsi_parts = [
            (components['bdi_anomaly'], self.W_BDI),
            (components['tanker_spread'], self.W_TANKER),
            (components['hhi_concentration'], self.W_HHI),
            (components['trade_dependency'], self.W_TRADE_DEP),
            (components['fx_volatility'], self.W_FX),
            (components['ais_chokepoints'], self.W_AIS),
            (components['commodity_volatility'], self.W_VOLATILITY),
            (components['energy_corridor'], self.W_ENERGY),
            (components['rss_maritime'], self.W_RSS),
            (components['ports_congestion'], self.W_PORTS),
        ]
        _available = [(s, w) for s, w in _lsi_parts if s is not None]
        _weight = sum(w for _, w in _available)
        # Aucune composante mesurée : pas de score (audit du 16/10/2026, Q1 ; avant : 0 « Fluide »)
        composite = max(0, min(100, sum(s * w for s, w in _available) / _weight)) if _weight > 0 else None

        # ── Classification ────────────────────────────────────────────────
        level, level_info = self._classify(composite)

        # ── Analyse corridors ─────────────────────────────────────────────
        corridors = self._analyze_corridors(data)

        # ── Chokepoints à risque ──────────────────────────────────────────
        chokepoints_risk = self._analyze_chokepoints(data)

        # ── Confiance : part des composantes alimentées par des données ────
        available = sum(1 for v in components.values() if v is not None)
        confidence = round(available / len(components) * 100)

        return {
            'score': round(composite, 1) if composite is not None else None,
            'level': level,
            'level_label': level_info['label'],
            'level_color': level_info['color'],
            'confidence': confidence,
            'components': {k: (round(v, 1) if v is not None else None) for k, v in components.items()},
            'weights': {
                'bdi_anomaly': self.W_BDI, 'tanker_spread': self.W_TANKER,
                'hhi_concentration': self.W_HHI, 'trade_dependency': self.W_TRADE_DEP,
                'fx_volatility': self.W_FX, 'ais_chokepoints': self.W_AIS,
                'commodity_volatility': self.W_VOLATILITY,
                'energy_corridor': self.W_ENERGY, 'rss_maritime': self.W_RSS,
                'ports_congestion': self.W_PORTS,
            },
            'ports': ports_detail,
            'signals': signals[:12],
            'corridors': corridors,
            'chokepoints': chokepoints_risk,
            'provenance': self._flux_provenance(data.get('flux_risk', [])),
            'computed_at': datetime.utcnow().isoformat(),
        }

    # ──────────────────────────────────────────────────────────────────────
    # Entrées : Flux stratégiques et matières premières (lecture pure, testable)
    # ──────────────────────────────────────────────────────────────────────

    FLUX_REGION = 'EU27'   # marché cible du LSI (projections d'inertie : Europe)

    @staticmethod
    def flux_items(payloads: Dict) -> List[Dict]:
        """Entrées HHI et dépendance tirées de `flux:risk:{MAT}:{REGION}`, là où precompute_flux_risk les écrit
        (`indicators.concentration`, `indicators.trade_dependency`). Un score absent reste None, avec sa provenance."""
        def part(payload, name):
            ind = ((payload.get('indicators') or {}).get(name) or {}) if isinstance(payload, dict) else {}
            score = ind.get('risk_score') if isinstance(ind, dict) else None
            return (float(score) if isinstance(score, (int, float)) else None), (ind.get('data_source') or None)

        items = []
        for key, payload in sorted(payloads.items()):
            parts = key.split(':')
            if len(parts) != 4 or parts[3] != LogisticsStressIndex.FLUX_REGION or not isinstance(payload, dict):
                continue
            hhi, hhi_src = part(payload, 'concentration')
            dep, dep_src = part(payload, 'trade_dependency')
            items.append({'material': parts[2], 'hhi_score': hhi, 'hhi_source': hhi_src,
                          'dependency_score': dep, 'dependency_source': dep_src})
        return items

    @staticmethod
    def _flux_provenance(flux_risk: List) -> Dict:
        """Pour chaque composante matériaux, nombre d'entrées mesurées par source."""
        out = {'hhi_concentration': {}, 'trade_dependency': {}}
        for item in flux_risk or []:
            if not isinstance(item, dict):
                continue
            for comp, score_key, src_key in (('hhi_concentration', 'hhi_score', 'hhi_source'),
                                             ('trade_dependency', 'dependency_score', 'dependency_source')):
                if item.get(score_key) is not None:
                    src = item.get(src_key) or 'inconnue'
                    out[comp][src] = out[comp].get(src, 0) + 1
        return out

    @staticmethod
    def commodity_volatility(prices: Dict) -> Dict:
        """Volatilité annualisée ESTIMÉE : moyenne des |variations du jour| des matières × √252.
        Une variation nulle mesurée compte (avant : écartée, ce qui gonflait l'estimation)."""
        changes = [abs(float(info['change_percent'])) for info in (prices or {}).values()
                   if isinstance(info, dict) and isinstance(info.get('change_percent'), (int, float))]
        if not changes:
            return {}
        return {'avg_volatility_30d': sum(changes) / len(changes) * (252 ** 0.5), 'n': len(changes),
                'estimated': True, 'method': 'moyenne |Δ1j| × √252'}

    # ──────────────────────────────────────────────────────────────────────
    # Composante 1 : BDI anomalie (double horizon)
    # ──────────────────────────────────────────────────────────────────────

    def _score_ports(self, ports_all) -> Tuple[Optional[float], List, Dict]:
        """Occupation des ports (protocole `protocols/lsi_ports.md`) : moyenne, pondérée par la capacité, des écarts
        absolus de chaque port mesuré au radar par la méthode en cours à la moyenne de ses passages précédents ; 0 à la
        normale, 25 points d'écart moyen = 100. Absente (None) sous 6 ports ou 2 régions. Rend (score, signaux,
        détail : ports retenus, régions, écart moyen, ou la raison de l'absence)."""
        from Flask.modules.satellite.port_engine import METHOD
        from Flask.modules.satellite.port_occupancy import STRATEGIC_PORTS
        signals: List = []
        ports = ports_all.get('ports') if isinstance(ports_all, dict) else None
        if not isinstance(ports, dict):
            return None, signals, {'n': 0, 'reason': 'aucun balayage des ports en cache'}
        meta = {p['code']: p for p in STRATEGIC_PORTS}
        rows = []
        for code, p in ports.items():
            if not isinstance(p, dict) or p.get('method') != 'sar' or p.get('basis') != METHOD:
                continue
            m = meta.get(code) or {}
            cap = m.get('capacity_teu')
            var = p.get('variation') if isinstance(p.get('variation'), dict) else {}
            occ, dev = p.get('occupancy'), var.get('points')
            if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
                       for v in (occ, dev, cap)) or cap <= 0:
                continue
            rows.append({'code': code, 'region': m.get('region'), 'capacity_teu': cap, 'occupancy': occ,
                         'deviation': round(float(dev), 1), 'baseline': var.get('baseline')})
        regions = sorted({r['region'] for r in rows if r['region']})
        detail = {'n': len(rows), 'regions': regions, 'ports': rows, 'method': METHOD}
        if len(rows) < self.PORTS_MIN or len(regions) < self.PORTS_MIN_REGIONS:
            detail['reason'] = (f'{len(rows)} port(s) avec un écart à ses passages précédents, dans {len(regions)} '
                                f'région(s) : il en faut {self.PORTS_MIN}, dans {self.PORTS_MIN_REGIONS} régions')
            return None, signals, detail
        weight = sum(r['capacity_teu'] for r in rows)
        mean_abs = sum(r['capacity_teu'] * abs(r['deviation']) for r in rows) / weight
        detail['mean_abs_deviation'] = round(mean_abs, 2)
        for r in rows:
            if abs(r['deviation']) <= self.PORTS_SIGNAL_POINTS:
                continue
            signals.append({
                'type': 'PORT_CONGESTION' if r['deviation'] > 0 else 'PORT_SLACK',
                'severity': 'high' if abs(r['deviation']) >= 25 else 'medium',
                'detail': (f"{r['code']} {r['deviation']:+.1f} points vs ses passages précédents "
                           f"(moyenne {r['baseline']} %)"),
            })
        return min(100.0, self.PORTS_SCALE * mean_abs), signals, detail

    def _score_bdi(self, shipping: Dict) -> Tuple[float, List]:
        """BDI proxy anomalie vs moyennes 30j et 1an."""
        signals = []
        bdi = shipping.get('bdi_proxy', {})
        if not bdi or not bdi.get('price'):
            return None, signals

        price = float(bdi['price'])
        avg_30d = float(bdi.get('avg_30d', price))
        avg_1y = float(bdi.get('avg_1y', price))

        # Écart tactique (30j) et structurel (1an)
        if avg_30d > 0:
            delta_30d = (price - avg_30d) / avg_30d * 100
        else:
            delta_30d = 0

        if avg_1y > 0:
            delta_1y = (price - avg_1y) / avg_1y * 100
        else:
            delta_1y = 0

        # Score : hausse BDI = stress (coûts de fret en hausse)
        # Baisse BDI = aussi un signal (effondrement du commerce)
        abs_delta_30d = abs(delta_30d)
        abs_delta_1y = abs(delta_1y)

        # Double horizon : 60% structurel + 40% tactique
        score_30d = min(100, abs_delta_30d * 2.5)  # 40% d'écart = 100
        score_1y = min(100, abs_delta_1y * 2.0)    # 50% d'écart = 100
        score = 0.6 * score_1y + 0.4 * score_30d

        if abs_delta_30d > 20:
            signals.append({
                'type': 'BDI_SPIKE' if delta_30d > 0 else 'BDI_CRASH',
                'severity': 'high' if abs_delta_30d > 40 else 'medium',
                'detail': f'BDI {delta_30d:+.1f}% vs 30j',
            })
        if abs_delta_1y > 30:
            signals.append({
                'type': 'BDI_STRUCTURAL_SHIFT',
                'severity': 'high',
                'detail': f'BDI {delta_1y:+.1f}% vs 1 an',
            })

        return score, signals

    # ──────────────────────────────────────────────────────────────────────
    # Composante 2 : Tanker spread FX-adjusted
    # ──────────────────────────────────────────────────────────────────────

    def _score_tanker_spread(self, shipping: Dict, fx: Dict) -> Tuple[float, List]:
        """Spread tanker ETFs ajusté par les mouvements FX."""
        signals = []
        tanker_prices = []

        for key in ('tanker_1', 'tanker_2', 'tanker_3'):
            t = shipping.get(key, {})
            if t.get('price') and t.get('avg_1y'):
                price = float(t['price'])
                avg = float(t['avg_1y'])
                if avg > 0:
                    tanker_prices.append((price - avg) / avg * 100)

        if not tanker_prices:
            return None, signals

        # Moyenne des spreads tanker
        raw_spread = sum(tanker_prices) / len(tanker_prices)

        # Correction FX : si les monnaies des exportateurs chutent,
        # les primes en USD baissent artificiellement → on corrige
        fx_adjustment = 1.0
        fx_adjustments = []
        for corridor, info in TRADE_CORRIDORS.items():
            fx_key = info['fx']
            fx_data = fx.get(fx_key, {})
            if fx_data.get('current') and fx_data.get('avg_1y'):
                current = float(fx_data['current'])
                baseline = float(fx_data['avg_1y'])
                if baseline > 0:
                    fx_adjustments.append(current / baseline)

        if fx_adjustments:
            fx_adjustment = sum(fx_adjustments) / len(fx_adjustments)

        adjusted_spread = abs(raw_spread) * fx_adjustment

        # Score : 0-100
        score = min(100, adjusted_spread * 2.0)  # 50% spread ajusté = 100

        if adjusted_spread > 25:
            signals.append({
                'type': 'TANKER_PREMIUM_HIGH',
                'severity': 'high' if adjusted_spread > 50 else 'medium',
                'detail': f'Spread tanker {raw_spread:+.1f}% (FX adj: ×{fx_adjustment:.2f})',
            })

        return score, signals

    # ──────────────────────────────────────────────────────────────────────
    # Composante 3 : HHI route concentration
    # ──────────────────────────────────────────────────────────────────────

    def _score_hhi(self, flux_risk: List) -> Tuple[float, List]:
        """Score basé sur la concentration HHI des matériaux stratégiques."""
        signals = []
        if not flux_risk:
            return None, signals

        hhi_values = []
        critical_materials = []
        for item in flux_risk:
            if not isinstance(item, dict):
                continue
            hhi = item.get('hhi_score')
            if hhi is not None:                     # un 0 mesuré compte (avant : écarté)
                hhi_values.append(float(hhi))
                if float(hhi) > 70:
                    critical_materials.append(item.get('material', '?'))

        if not hhi_values:
            return None, signals

        # Score = moyenne pondérée (les HHI élevés comptent plus)
        avg_hhi = sum(hhi_values) / len(hhi_values)
        max_hhi = max(hhi_values)
        score = 0.6 * avg_hhi + 0.4 * max_hhi  # Tiré vers le haut par le pire cas

        if critical_materials:
            signals.append({
                'type': 'HHI_CRITICAL_CONCENTRATION',
                'severity': 'high',
                'detail': f'{len(critical_materials)} matériaux HHI>70: {", ".join(critical_materials[:3])}',
            })

        return min(100, score), signals

    # ──────────────────────────────────────────────────────────────────────
    # Composante 4 : Trade dependency
    # ──────────────────────────────────────────────────────────────────────

    def _score_trade_dependency(self, flux_risk: List) -> Tuple[float, List]:
        """Score de dépendance aux imports stratégiques."""
        signals = []
        if not flux_risk:
            return None, signals

        dep_values = []
        for item in flux_risk:
            if not isinstance(item, dict):
                continue
            dep = item.get('dependency_score')
            if dep is not None:
                dep_values.append(float(dep))

        if not dep_values:
            return None, signals

        avg_dep = sum(dep_values) / len(dep_values)
        max_dep = max(dep_values)
        score = 0.7 * avg_dep + 0.3 * max_dep

        if max_dep > 80:
            signals.append({
                'type': 'CRITICAL_IMPORT_DEPENDENCY',
                'severity': 'critical',
                'detail': f'Dépendance max {max_dep:.0f}% sur un matériau stratégique',
            })

        return min(100, score), signals

    # ──────────────────────────────────────────────────────────────────────
    # Composante 5 : FX volatility corridors
    # ──────────────────────────────────────────────────────────────────────

    def _score_fx_volatility(self, fx: Dict) -> Tuple[float, List]:
        """Volatilité des paires FX sur les corridors commerciaux."""
        signals = []
        if not fx:
            return None, signals

        vol_values = []
        stressed_pairs = []
        for pair, data in fx.items():
            if not isinstance(data, dict):
                continue
            vol = data.get('volatility_30d', 0)
            if vol:
                vol_f = float(vol)
                vol_values.append(vol_f)
                if vol_f > 15:  # >15% annualisé = stress
                    stressed_pairs.append(f'{pair} ({vol_f:.1f}%)')

        if not vol_values:
            return None, signals

        avg_vol = sum(vol_values) / len(vol_values)
        # Normalisation : 5% vol = calme, 25% = stress max
        score = min(100, max(0, (avg_vol - 5) / 20 * 100))

        if stressed_pairs:
            signals.append({
                'type': 'FX_CORRIDOR_STRESS',
                'severity': 'high' if avg_vol > 20 else 'medium',
                'detail': f'FX volatiles: {", ".join(stressed_pairs[:3])}',
            })

        return score, signals

    # ──────────────────────────────────────────────────────────────────────
    # Composante 6 : AIS chokepoint density
    # ──────────────────────────────────────────────────────────────────────

    # Pondération stratégique des passages (énergie + commerce mondial)
    _PASSAGE_WEIGHT = {
        'Ormuz': 1.5,       # 21% pétrole mondial
        'Malacca': 1.4,     # 25% commerce mondial
        'Suez': 1.3,        # 12% commerce mondial
        'Bab-el-Mandeb': 1.3,  # accès Suez
        'Panama': 1.2,      # Amériques
        'Gibraltar': 1.1,   # Méditerranée
        'Bosphore': 1.1,    # Mer Noire
        'Taiwan': 1.2,      # semi-conducteurs
        'Cap de Bonne-Espérance': 1.0,
        'Pas-de-Calais': 0.9,
        'Øresund': 0.8,
        'Magellan': 0.7,
    }

    def _score_ais_density(self, ais: Dict) -> Tuple[float, List]:
        """Variation de densité AIS aux chokepoints, pondérée par importance."""
        signals = []
        if not ais:
            return None, signals

        weighted_deltas = []
        disrupted = []
        for cp, delta_pct in ais.items():
            if delta_pct is None:
                continue
            d = float(delta_pct)
            w = self._PASSAGE_WEIGHT.get(cp, 1.0)
            weighted_deltas.append(abs(d) * w)
            # Baisse > 30% = probable disruption (rerouting)
            if d < -30:
                disrupted.append(f'{cp} ({d:+.0f}%)')
            # Hausse > 50% = congestion (backlog, waiting)
            elif d > 50:
                disrupted.append(f'{cp} (+{d:.0f}% congestion)')

        if not weighted_deltas:
            return None, signals

        avg_delta = sum(weighted_deltas) / len(weighted_deltas)
        score = min(100, avg_delta * 1.5)  # 66% variation pondérée = 100

        if disrupted:
            signals.append({
                'type': 'CHOKEPOINT_DISRUPTION',
                'severity': 'critical' if any(float(ais.get(k, 0) or 0) < -50 for k in ais) else 'high',
                'detail': f'Chokepoints perturbés: {", ".join(disrupted[:3])}',
            })

        return score, signals

    # ──────────────────────────────────────────────────────────────────────
    # Composante 7 : Commodity price volatility
    # ──────────────────────────────────────────────────────────────────────

    def _score_commodity_volatility(self, vol_data: Dict) -> Tuple[float, List]:
        """Volatilité des prix des matières premières (pétrole, métaux)."""
        signals = []
        if not vol_data:
            return None, signals

        avg_vol = float(vol_data.get('avg_volatility_30d', 0))
        if avg_vol <= 0:
            return None, signals

        # Normalisation : 10% = calme, 50% = extrême
        score = min(100, max(0, (avg_vol - 10) / 40 * 100))

        if avg_vol > 30:
            signals.append({
                'type': 'COMMODITY_VOLATILITY_HIGH',
                'severity': 'high' if avg_vol > 45 else 'medium',
                'detail': f'Volatilité commodités {avg_vol:.1f}% (annualisée)',
            })

        return score, signals

    # ──────────────────────────────────────────────────────────────────────
    # Composante 8 : Energy corridor ESI
    # ──────────────────────────────────────────────────────────────────────

    # Importateurs exposés aux corridors énergétiques (Ormuz, Bosphore, Suez, Malacca).
    # L'ESI mesure la VULNÉRABILITÉ énergétique (0-100, plus haut = plus vulnérable) ;
    # les pays exportateurs (Russie) y apparaissent naturellement peu vulnérables,
    # ce qui ne dit rien du stress des corridors : on suit donc les importateurs.
    ENERGY_IMPORTER_COUNTRIES = ['DE', 'FR', 'IT', 'JP', 'GB']

    def _score_energy_corridor(self, energy_esi: Dict) -> Tuple[float, List]:
        """Vulnérabilité moyenne des grands importateurs dépendants des corridors.

        Args:
            energy_esi: dict pays_code → ESI (0-100, plus haut = plus vulnérable),
                        issu de la clé Redis energy:esi:all

        Returns:
            (score, signals) -- score 0-100 (100 = stress max), None sans donnée
        """
        signals = []
        if not energy_esi or not isinstance(energy_esi, dict):
            return None, signals

        values = {}
        for country in self.ENERGY_IMPORTER_COUNTRIES:
            esi = energy_esi.get(country)
            if esi is None:
                continue
            try:
                values[country] = float(esi.get('score')) if isinstance(esi, dict) else float(esi)
            except (ValueError, TypeError):
                continue

        if not values:
            return None, signals

        score = max(0, min(100, sum(values.values()) / len(values)))

        exposed = [f'{c} (ESI {v:.0f})' for c, v in sorted(values.items(), key=lambda x: -x[1]) if v >= 60]
        if exposed:
            signals.append({
                'type': 'ENERGY_CORRIDOR_STRESS',
                'severity': 'high' if score > 70 else 'medium',
                'detail': f'Importateurs énergétiques exposés: {", ".join(exposed[:3])}',
            })

        return score, signals

    def _score_rss_logistics(self, rss_data: Dict) -> Tuple[float, List]:
        """Score basé sur les signaux RSS de perturbation maritime/logistique.

        Signal prédictif : détecte les disruptions dans la presse avant
        qu'elles ne se matérialisent dans les données AIS (avance 24-48h).

        Args:
            rss_data: Résultat de RSSLogisticsBridge.compute_signal() pré-caché
                      dans Redis lsi:rss:signals

        Returns:
            (score, signals) -- score 0-100 (100 = forte activité disruption)
        """
        signals = []
        if not rss_data or not isinstance(rss_data, dict):
            return None, signals

        score = float(rss_data.get('score', 0))
        passage_scores = rss_data.get('passage_scores', {})
        producer_alerts = rss_data.get('producer_alerts', [])
        refiner_alerts = rss_data.get('refiner_alerts', [])

        # Signaux pour les passages sous tension
        for passage, pscore in passage_scores.items():
            if pscore > 30:
                signals.append({
                    'type': 'RSS_PASSAGE_ALERT',
                    'severity': 'high' if pscore > 60 else 'medium',
                    'detail': f'Signal RSS perturbation {passage} (score {pscore:.0f})',
                    'passage': passage,
                })

        # Signaux producteur/raffineur
        for alert in producer_alerts[:3]:
            if alert.get('avg_severity', 0) > 1.5:
                signals.append({
                    'type': 'RSS_PRODUCER_STRESS',
                    'severity': 'high' if alert['avg_severity'] > 2 else 'medium',
                    'detail': f"Producteur {alert['label']} ({alert['type']}): "
                              f"{alert['articles']} articles, sev {alert['avg_severity']:.1f}",
                })

        for alert in refiner_alerts[:3]:
            if alert.get('avg_severity', 0) > 1.5:
                signals.append({
                    'type': 'RSS_REFINER_STRESS',
                    'severity': 'high' if alert['avg_severity'] > 2 else 'medium',
                    'detail': f"Raffineur {alert['label']} ({alert['type']}): "
                              f"{alert['articles']} articles, sev {alert['avg_severity']:.1f}",
                })

        return min(100, score), signals

    # ──────────────────────────────────────────────────────────────────────
    # Classification
    # ──────────────────────────────────────────────────────────────────────

    def _classify(self, score: Optional[float]) -> Tuple[str, Dict]:
        """Classifie le score en niveau LSI ; sans score, niveau INCONNU."""
        if score is None:
            return 'INCONNU', LSI_UNKNOWN
        for level, info in LSI_LEVELS.items():
            if score <= info['max']:
                return level, info
        return 'BLOQUE', LSI_LEVELS['BLOQUE']

    # ──────────────────────────────────────────────────────────────────────
    # Analyse corridors commerciaux
    # ──────────────────────────────────────────────────────────────────────

    def _analyze_corridors(self, data: Dict) -> List[Dict]:
        """Analyse le stress par corridor commercial."""
        fx = data.get('fx', {})
        corridors = []

        for corridor_id, info in TRADE_CORRIDORS.items():
            fx_key = info['fx']
            fx_data = fx.get(fx_key, {})

            stress = 0
            factors = []

            # FX stress
            if fx_data.get('volatility_30d'):
                vol = float(fx_data['volatility_30d'])
                if vol > 10:
                    stress += min(40, vol)
                    factors.append(f'FX vol {vol:.1f}%')

            # FX trend (dépréciation = stress)
            if fx_data.get('current') and fx_data.get('avg_1y'):
                change = (float(fx_data['current']) - float(fx_data['avg_1y'])) / float(fx_data['avg_1y']) * 100
                if abs(change) > 5:
                    stress += min(30, abs(change))
                    factors.append(f'FX {change:+.1f}% vs 1an')

            # Chokepoint stress (routes du corridor)
            ais = data.get('ais_density', {})
            for cp in info.get('route', []):
                cp_delta = ais.get(cp)
                if cp_delta is not None and abs(float(cp_delta)) > 20:
                    stress += min(30, abs(float(cp_delta)) * 0.5)
                    factors.append(f'{cp} {float(cp_delta):+.0f}%')

            corridors.append({
                'id': corridor_id,
                'label': info['label'],
                'route': info['route'],
                'stress': min(100, round(stress)),
                'factors': factors,
            })

        # Trier par stress décroissant
        corridors.sort(key=lambda c: c['stress'], reverse=True)
        return corridors

    # ──────────────────────────────────────────────────────────────────────
    # Analyse chokepoints
    # ──────────────────────────────────────────────────────────────────────

    def _analyze_chokepoints(self, data: Dict) -> List[Dict]:
        """Analyse le risque par chokepoint mondial."""
        ais = data.get('ais_density', {})
        result = []

        for cp_name, cp_info in CHOKEPOINTS.items():
            density_delta = ais.get(cp_name)
            risk = cp_info['risk_base'] * 100  # baseline géopolitique

            if density_delta is not None:
                d = float(density_delta)
                # Baisse de trafic = disruption
                if d < -20:
                    risk += abs(d) * 0.5
                # Congestion
                elif d > 30:
                    risk += d * 0.3

            result.append({
                'name': cp_name,
                'oil_mbpd': cp_info['oil_mbpd'],
                'share_global': cp_info['share_global'],
                'risk': min(100, round(risk)),
                'density_delta': round(float(density_delta), 1) if density_delta is not None else None,
            })

        result.sort(key=lambda c: c['risk'], reverse=True)
        return result
