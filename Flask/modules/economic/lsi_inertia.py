"""
LSI Inertia Model — Modèle d'inertie temporelle pour le Logistics Stress Index.

Projette l'impact économique d'une perturbation logistique en tenant compte :
  - du temps de transit maritime par corridor
  - des buffers d'inventaire industriels
  - d'une courbe de récupération exponentielle

Principe :
  stress_event → transit_delay → buffer_consumption → impact_économique
  recovery = exp(-t / halflife) décroissance exponentielle

Usage :
    model = LSIInertiaModel()
    projection = model.project_corridor('Ormuz', stress_score=75)
    # → {impact_date, peak_impact, recovery_50pct, timeline: [...]}
"""

import logging
import math
from datetime import datetime, timedelta
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)


class LSIInertiaModel:
    """Projette l'impact temporel d'une perturbation sur un corridor."""

    # Temps de transit moyen (jours) depuis chaque passage vers les marchés cibles
    TRANSIT_TIMES = {
        'Ormuz':       {'europe': 18, 'asie': 5,  'usa': 35},
        'Malacca':     {'europe': 22, 'asie': 3,  'usa': 20},
        'Suez':        {'europe': 8,  'asie': 20, 'usa': 15},
        'Bab-el-Mandeb': {'europe': 10, 'asie': 18, 'usa': 18},
        'Panama':      {'europe': 12, 'asie': 25, 'usa': 5},
        'Gibraltar':   {'europe': 3,  'asie': 25, 'usa': 10},
        'Bosphore':    {'europe': 5,  'asie': 30, 'usa': 20},
        'Taiwan':      {'europe': 28, 'asie': 2,  'usa': 15},
        'Cap de Bonne-Espérance': {'europe': 25, 'asie': 15, 'usa': 25},
        'Pas-de-Calais': {'europe': 1, 'asie': 30, 'usa': 8},
        'Øresund':     {'europe': 2,  'asie': 35, 'usa': 12},
        'Magellan':    {'europe': 20, 'asie': 30, 'usa': 15},
    }

    # Buffer d'inventaire moyen (jours) — combien de temps les industries
    # peuvent fonctionner sans réapprovisionnement via ce corridor
    INVENTORY_BUFFER = {
        'Ormuz': 15,        # réserves stratégiques pétrole ~90j mais flux quotidien
        'Malacca': 10,      # composants électroniques JIT
        'Suez': 12,         # diversifié
        'Bab-el-Mandeb': 12,
        'Panama': 14,
        'Gibraltar': 20,    # alternatives terrestres
        'Bosphore': 18,     # alternatives pipeline
        'Taiwan': 7,        # semi-conducteurs JIT critique
        'Cap de Bonne-Espérance': 25,  # route alternative, plus de marge
        'Pas-de-Calais': 25,
        'Øresund': 30,
        'Magellan': 30,
    }

    # Demi-vie de récupération (jours) — temps pour que l'impact diminue de 50%
    RECOVERY_HALFLIFE = {
        'Ormuz': 14,
        'Malacca': 12,
        'Suez': 10,
        'Bab-el-Mandeb': 10,
        'Panama': 8,
        'Gibraltar': 5,
        'Bosphore': 7,
        'Taiwan': 21,       # semi-conducteurs : récupération longue
        'Cap de Bonne-Espérance': 5,
        'Pas-de-Calais': 3,
        'Øresund': 3,
        'Magellan': 5,
    }

    def project_corridor(self, passage: str, stress_score: float,
                         target_market: str = 'europe',
                         event_date: Optional[datetime] = None) -> Dict:
        """Projette l'impact temporel d'une perturbation sur un corridor.

        Args:
            passage: Nom du passage stratégique
            stress_score: Score de stress 0-100 (depuis LSI ou delta AIS)
            target_market: 'europe', 'asie', ou 'usa'
            event_date: Date de l'événement (défaut: maintenant)

        Returns:
            Dict avec impact_date, peak_impact, recovery_50pct, timeline
        """
        if event_date is None:
            event_date = datetime.utcnow()

        transit = self.TRANSIT_TIMES.get(passage, {}).get(target_market, 15)
        buffer = self.INVENTORY_BUFFER.get(passage, 15)
        halflife = self.RECOVERY_HALFLIFE.get(passage, 10)

        # L'impact se fait sentir après transit_time - buffer_days
        # Si buffer > transit, l'impact est amorti
        delay_days = max(0, transit - buffer)
        impact_date = event_date + timedelta(days=delay_days)

        # Peak impact = stress normalisé (0-1) × facteur d'amplification
        # Plus le buffer est petit vs transit, plus l'amplification est forte
        buffer_ratio = buffer / max(transit, 1)
        amplification = max(0.3, 1.0 - buffer_ratio)  # 0.3 minimum
        peak_impact = min(100, stress_score * amplification)

        # Date de récupération 50%
        recovery_50 = impact_date + timedelta(days=halflife)

        # Timeline : projection sur 60 jours
        timeline = self._build_timeline(
            event_date, impact_date, peak_impact, halflife, days=60
        )

        return {
            'passage': passage,
            'target_market': target_market,
            'stress_score': stress_score,
            'transit_days': transit,
            'buffer_days': buffer,
            'delay_to_impact': delay_days,
            'impact_date': impact_date.strftime('%Y-%m-%d'),
            'peak_impact': round(peak_impact, 1),
            'recovery_50pct': recovery_50.strftime('%Y-%m-%d'),
            'recovery_halflife_days': halflife,
            'timeline': timeline,
        }

    def _build_timeline(self, event_date: datetime, impact_date: datetime,
                        peak: float, halflife: float, days: int = 60) -> List[Dict]:
        """Construit une timeline jour par jour de l'impact projeté."""
        timeline = []
        decay_rate = math.log(2) / max(halflife, 1)

        for d in range(days):
            date = event_date + timedelta(days=d)
            if date < impact_date:
                # Phase pré-impact : montée linéaire
                if impact_date > event_date:
                    progress = d / max((impact_date - event_date).days, 1)
                    impact = peak * min(1.0, progress)
                else:
                    impact = peak
            else:
                # Phase post-peak : décroissance exponentielle
                days_since_peak = (date - impact_date).days
                impact = peak * math.exp(-decay_rate * days_since_peak)

            timeline.append({
                'date': date.strftime('%Y-%m-%d'),
                'day': d,
                'impact': round(impact, 1),
                'phase': 'transit' if date < impact_date else 'recovery',
            })

        return timeline

    # Mapping marché cible → zones géopolitiques attendues
    _MARKET_ZONES = {
        'europe': ['europe', 'europe_nord', 'europe_sud', 'europe_ouest', 'europe_est'],
        'asie': ['asie', 'asie_sud', 'chine', 'japon', 'coree', 'asean'],
        'usa': ['ameriques', 'ameriques_est', 'ameriques_ouest'],
    }

    # Poids d'impact par catégorie de navire — plus le cargo est critique/JIT,
    # plus une perturbation a un impact fort (buffer réduit)
    _CARGO_CRITICALITY = {
        'tanker': 1.3,      # pétrole/LNG : stocks stratégiques, impact prix rapide
        'cargo': 1.5,       # containers : JIT, impact industriel immédiat
        'passenger': 0.3,   # peu d'impact économique supply-chain
        'fishing': 0.1,     # marginal
        'towing': 0.5,      # support
        'sail/pleasure': 0.0,
        'special': 0.4,
        'other': 0.5,
        'unknown': 0.5,
    }

    def compute_all_corridors(self, ais_deltas: Dict[str, float],
                              target_market: str = 'europe',
                              directional: Optional[Dict] = None,
                              cargo_mix: Optional[Dict] = None) -> List[Dict]:
        """Calcule les projections pour tous les corridors perturbés.

        Phase 4 : si directional est fourni, ajuste le stress en fonction
        de la part du trafic qui se dirige effectivement vers le marché cible.
        Ex: Ormuz rouvert mais 80% → Asie → stress Europe reste élevé.

        Phase 5 (cargo_mix) : si le cargo_mix est fourni, pondère le buffer
        selon la criticité du type de navire dominant (tanker vs cargo vs autres).

        Args:
            ais_deltas: {passage: delta_pct} depuis lsi:transit:volumes
            target_market: 'europe', 'asie', ou 'usa'
            directional: {passage: {a: {zones, pct}, b: {zones, pct}}} depuis lsi:transit:volumes
            cargo_mix: {passage: {category: {count, pct}}} depuis lsi:transit:volumes

        Returns:
            Liste de projections triées par peak_impact décroissant
        """
        target_zones = self._MARKET_ZONES.get(target_market, [])
        projections = []

        for passage, delta in ais_deltas.items():
            if delta is None:
                continue  # passage sans données AIS : pas une perturbation
            d = float(delta)
            # Convertir le delta en stress : baisse = disruption, hausse = congestion
            if d < -20:
                stress = min(100, abs(d) * 1.5)
            elif d > 40:
                stress = min(80, d * 0.8)
            else:
                continue  # variation normale, pas de projection

            # Phase 4 : ajustement directionnel
            dir_info = None
            if directional and passage in directional:
                pdata = directional[passage]
                # Trouver quelle direction (a ou b) mène au marché cible
                target_pct = 0
                target_dir = None
                for d_key in ('a', 'b'):
                    d_data = pdata.get(d_key, {})
                    zones = d_data.get('zones', [])
                    if any(z in target_zones for z in zones):
                        target_pct = d_data.get('pct', 50)
                        target_dir = d_key
                        break

                if target_dir and pdata.get('total_classified', 0) >= 5:
                    # Si seulement 20% du trafic va vers notre marché,
                    # le stress effectif est plus élevé (supply réduit)
                    # Formule : stress_adjusted = stress × (1 + (1 - target_pct/100))
                    # 50% → ×1.5, 20% → ×1.8, 80% → ×1.2
                    supply_factor = 1.0 + (1.0 - target_pct / 100.0)
                    stress = min(100, stress * supply_factor)

                    other_dir = 'b' if target_dir == 'a' else 'a'
                    other_data = pdata.get(other_dir, {})
                    dir_info = {
                        'target_direction': pdata[target_dir].get('label', '?'),
                        'target_pct': target_pct,
                        'other_direction': other_data.get('label', '?'),
                        'other_pct': other_data.get('pct', 0),
                        'supply_factor': round(supply_factor, 2),
                    }

            # Phase 5 : ajustement par type de cargo
            cargo_info = None
            if cargo_mix and passage in cargo_mix:
                pmix = cargo_mix[passage]
                # Calculer le cargo_factor = moyenne pondérée de criticité
                total_w = 0
                weighted_crit = 0.0
                for cat, info in pmix.items():
                    if cat not in self._CARGO_CRITICALITY:
                        continue                 # catégorie sans criticité définie : pas de poids inventé
                    cnt = info.get('count', 0)
                    crit = self._CARGO_CRITICALITY[cat]
                    weighted_crit += cnt * crit
                    total_w += cnt
                if total_w > 0:
                    cargo_factor = weighted_crit / total_w
                    stress = min(100, stress * max(0.5, cargo_factor))
                    # Dominant cargo type
                    dominant = max(pmix.items(), key=lambda x: x[1].get('count', 0))
                    cargo_info = {
                        'cargo_factor': round(cargo_factor, 2),
                        'dominant_type': dominant[0],
                        'dominant_pct': dominant[1].get('pct', 0),
                        'mix': {k: v.get('pct', 0) for k, v in pmix.items()},
                    }

            proj = self.project_corridor(passage, stress, target_market)
            if dir_info:
                proj['directional'] = dir_info
            if cargo_info:
                proj['cargo'] = cargo_info
            projections.append(proj)

        projections.sort(key=lambda p: p['peak_impact'], reverse=True)
        return projections
