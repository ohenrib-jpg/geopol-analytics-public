"""
Red Sea / Houthis Scenario — Game Theory
=========================================
Models the strategic interaction around Bab-el-Mandeb / Red Sea.

Players:
- Houthis/Iran proxy (can harass/block shipping)
- US/Coalition (can escort/strike/deter)

Strategies Houthis: [passive_patrol, selective_fire, systematic_attack, total_blockade]
Strategies US:      [patrol, reinforced_escort, targeted_strikes, major_operation]

Key difference vs Ormuz:
- Non-state actor (Houthis) with lower conventional capability but high asymmetric capacity
- Iran as puppet master: payoffs include Iran's strategic benefit
- Egypt/Suez revenue as collateral damage
- Global shipping rerouting (Cape of Good Hope) as economic lever
- Lower nuclear escalation risk than Ormuz

Data bridge reads (provenance of every input in data['_inputs'], S3b 15/10/2026):
- AIS transit volumes at Suez / Bab-el-Mandeb (lsi:transit:volumes)
- Press signals (lsi:rss:signals, passages « Suez » and « Bab-el-Mandeb »)
- LSI stress score (economic:logistics_stress:signals), VIX
- State measures against Yemen and Iran (relations:summary:latest)
- Coastal and maritime incidents in Yemen, US strikes (sec:acled:recent)
- Energy and agriculture Facteur Z (investo:facteur_z), a sentiment gap rescaled by 20 (not a standard deviation)
- Container freight: home-made tension index (logistics:freight_tension:latest; flux:macro:fred:harpex holds the BDRY
  dry-bulk ETF, not containers) — S3b-bis
- Naval build-up in the Red Sea: press corroborated by SDR radio persistence — S3b-bis
Unmeasured: Iranian support to the Houthis, Suez canal revenue (modifiers no longer applied from invented constants).
"""

import numpy as np
from datetime import datetime
from typing import Dict, List, Optional

from .base import ScenarioGame, Actor, ScenarioResult, PayoffModel, ESC, SQ, DE

from Flask.modules.game_theory.solver import GameSolver, GameResult
from Flask.modules.game_theory.dempster_shafer import DSEngine, MassFunction


# -----------------------------------------------------------------------
# CONSTANTS
# -----------------------------------------------------------------------

HOUTHI_STRATEGIES = ['passive_patrol', 'selective_fire', 'systematic_attack', 'total_blockade']
US_STRATEGIES = ['patrol', 'reinforced_escort', 'targeted_strikes', 'major_operation']

# Nominal payoff matrix -- Houthis (row player)
# Non-state actor: lower absolute values, asymmetric warfare advantage
# Positive = good for Houthis
HOUTHI_PAYOFF_NOMINAL = np.array([
    #  US: patrol  escort   strikes  major_op
    [    5,        0,       -20,     -50],    # Houthis: passive_patrol
    [   30,       20,         5,     -40],    # Houthis: selective_fire
    [   35,       25,        10,     -55],    # Houthis: systematic_attack
    [   25,       10,       -15,     -70],    # Houthis: total_blockade
], dtype=float)

# US payoff matrix (column player)
# Positive = good for US
US_PAYOFF_NOMINAL = np.array([
    #  US: patrol  escort   strikes  major_op
    [    5,       -5,       -15,     -40],    # Houthis: passive_patrol
    [  -25,      -10,         5,     -20],    # Houthis: selective_fire
    [  -40,      -25,        -5,     -10],    # Houthis: systematic_attack
    [  -50,      -35,       -10,      15],    # Houthis: total_blockade
], dtype=float)

# Payoff modifiers
MODIFIERS = {
    'shipping_crisis': {  # container rates spike >100%
        'houthi': np.array([[0,0,0,0], [10,10,10,10], [15,15,15,15], [20,20,20,20]]),
        'us': np.array([[0,0,0,0], [-10,-10,-10,-10], [-15,-15,-15,-15], [-20,-20,-20,-20]]),
    },
    'suez_decline': {  # Suez transit -30%+
        'houthi': np.array([[0,0,0,0], [5,5,5,5], [10,10,10,10], [5,5,5,5]]),
        'us': np.array([[0,0,0,0], [-5,-5,-5,-5], [-10,-10,-10,-10], [-5,-5,-5,-5]]),
    },
    'iran_support_visible': {  # clear Iranian involvement detected
        'houthi': np.array([[5,5,5,5], [10,10,10,10], [10,10,10,10], [5,5,5,5]]),
        'us': np.array([[-5,-5,-5,0], [-5,-5,-5,5], [-5,-5,0,10], [-5,0,5,15]]),
    },
    'egypt_pressure': {  # Egypt loses Suez revenue, lobbies for action
        'houthi': np.array([[0,0,-5,-10], [0,-5,-10,-15], [-5,-10,-15,-20], [-10,-15,-20,-25]]),
        'us': np.array([[0,5,5,5], [5,5,10,10], [5,10,15,15], [10,10,15,20]]),
    },
    'conflict_high': {  # ConflictDetector/GDELT tension ≥50 in zone
        'houthi': np.array([[0,0,0,0], [10,10,10,10], [12,12,12,12], [8,8,8,8]]),
        'us': np.array([[0,0,0,0], [-8,-8,-5,0], [-8,-5,0,5], [-5,0,5,10]]),
    },
}

FRAME_RED_SEA = frozenset(['escalation', 'status_quo', 'de_escalation'])

SOURCE_RELIABILITY = {
    'ais_transit': 0.80,
    'rss_intel': 0.55,
    'shipping_rates': 0.65,   # indice maison (S3b-bis), pas un indice de taux publié
    'lsi_composite': 0.70,
    'military_osint': 0.45,
    'state_measures': 0.80,
    'media_dissonance': 0.55,
}


class RedSeaScenario(ScenarioGame):
    """
    Red Sea / Houthis strategic game.

    Key features vs Ormuz:
    - Asymmetric actor (Houthis = non-state, Iran-backed)
    - Egypt as major collateral stakeholder (Suez revenue)
    - Global shipping reroute as economic weapon
    - Lower nuclear threshold but higher proxy war risk
    """

    # Joueurs et tiers de la coalition publiée à côté du jeu (coalition_observation)
    COALITION = ('IR', 'US', ['CN', 'RU', 'SA', 'EG', 'GB', 'FR', 'IL', 'QA', 'AE', 'YE', 'TR'])

    EVIDENCE_INPUTS = {
        'ais_transit': ('suez_transit_delta_pct',),
        'rss_intel': ('rss_red_sea_severity',),
        'lsi_composite': ('lsi_score',),
        'conflict_intel': ('conflict_tension', 'gdelt_event_count'),
        'state_measures': ('measures_against_ye_30d', 'measures_against_ir_30d'),
        'military_osint': ('incident_count', 'us_strikes_reported'),
        'media_dissonance': ('sector_dissonance',),
        'shipping_rates': ('freight_tension_z',),
        'naval_posture': ('naval_buildup',),
        'radio_ports': ('zone_disruption_hint',),
    }
    # Incidents ACLED/UCDP et indice radio + ports : seul le positif est une preuve
    POSITIVE_ONLY_SOURCES = ('military_osint', 'radio_ports')
    # Entrées lues par observe_behavior pour chaque acteur (vérification du 12/12/2026)
    OBSERVATION_INPUTS = {
        'houthis': {'required': ('suez_transit_delta_pct', 'rss_red_sea_severity', 'conflict_tension'),
                    'positive_only': ('incident_count',)},
        'us_coalition': {'positive_only': ('us_strikes_reported', 'incident_count')},
    }
    # État calme de référence (convention publiée) : sert à estimer λ du QRE (base.qre_calibration)
    CALM_REFERENCE = {'suez_transit_delta_pct': 0.0, 'rss_red_sea_severity': 10, 'conflict_tension': 5,
                      'freight_tension_z': 0.0, 'us_strikes_reported': False, 'incident_count': 0}
    UNMEASURED_INPUTS = {
        'iran_support_detected': "soutien iranien aux Houthis",
        'egypt_suez_revenue_drop': "recettes du canal de Suez",
    }

    def __init__(self):
        self.solver = GameSolver()
        self.ds_engine = DSEngine()
        self.actors = self.define_actors()

        from Flask.modules.game_theory.actors import AllianceGraph
        from Flask.modules.game_theory.economic_coupling import EconomicCouplingEngine
        self.alliance_graph = AllianceGraph()
        self.coupling_engine = EconomicCouplingEngine()

    def define_actors(self) -> List[Actor]:
        return [
            Actor(
                id='houthis',
                name='Houthis/Iran proxy',
                strategies=HOUTHI_STRATEGIES,
                type='non-state',
                capabilities={
                    'naval_asymmetric': 0.6,
                    'anti_ship_missiles': 0.5,
                    'drone_swarm': 0.65,
                    'diplomatic_leverage': 0.15,
                    'economic_resilience': 0.2,
                    'escalation_tolerance': 0.8,
                }
            ),
            Actor(
                id='us_coalition',
                name='US/Coalition',
                strategies=US_STRATEGIES,
                type='coalition',
                capabilities={
                    'naval_conventional': 0.95,
                    'air_superiority': 0.95,
                    'diplomatic_leverage': 0.65,
                    'economic_resilience': 0.8,
                    'escalation_tolerance': 0.35,
                }
            ),
        ]

    def build_payoff_matrix(self, data: Dict) -> tuple:
        """Jeu ponctuel : gains nominaux et modificateurs dont la condition est mesurée (postulat de départ)."""
        model = self.payoff_model(data)
        return model.A, model.B

    def payoff_model(self, data: Dict) -> PayoffModel:
        """Jeu ponctuel et jeu à intervalles : un modificateur dont la condition est inconnue n'élargit que les
        intervalles (moindre engagement, base.py). Le soutien iranien et les recettes de Suez n'ont aucune source dans
        le système : leurs modificateurs sont toujours inconnus."""
        model = PayoffModel(HOUTHI_PAYOFF_NOMINAL, US_PAYOFF_NOMINAL)
        mods = (
            # Crise du fret : indice maison de tension du fret conteneurs à 2 écarts-types ou plus (S3b-bis)
            ('shipping_crisis', self.tri(data, 'freight_tension_z', lambda v: v >= 2)),
            ('suez_decline', self.tri(data, 'suez_transit_delta_pct', lambda v: v < -30)),
            ('iran_support_visible', self.tri(data, 'iran_support_detected')),
            ('egypt_pressure', self.tri(data, 'egypt_suez_revenue_drop', lambda v: v > 20)),
            ('conflict_high', self.tri(data, 'conflict_tension', lambda v: v >= 50)),   # ConflictDetector + GDELT
        )
        for name, state in mods:
            model.apply(name, state, MODIFIERS[name]['houthi'], MODIFIERS[name]['us'])

        # La coalition n'entre pas dans les gains (décision de l'auteur du 07/11/2026) : ajoutée uniformément à toutes
        # les stratégies, elle ne changeait aucun équilibre ; elle est publiée à part (coalition_observation).

        # S3b : le Facteur Z sectoriel entre comme preuve (dissonance médiatique) ; l'ancien modificateur
        # d'opinion n'était jamais alimenté
        return model

    def observe_behavior(self, data: Dict) -> Dict[str, Optional[np.ndarray]]:
        """Estimated mixed strategies (fixed table). An absent input is never replaced: an actor whose inputs are
        not all observed is discarded by behavior_observation (OBSERVATION_INPUTS)."""
        suez_delta = data.get('suez_transit_delta_pct')
        rss_severity = data.get('rss_red_sea_severity')
        incidents = data.get('incident_count')          # liste plafonnée : seul un compte positif est une preuve
        conflict = data.get('conflict_tension')

        # Houthis: selective fire when the observed inputs are calm
        houthi_obs = np.array([0.3, 0.4, 0.2, 0.1])
        if incidents is not None and incidents > 5:
            houthi_obs = np.array([0.1, 0.2, 0.5, 0.2])
        if incidents is not None and incidents > 10:
            houthi_obs = np.array([0.05, 0.1, 0.4, 0.45])
        if suez_delta is not None and suez_delta < -40:
            houthi_obs = np.array([0.0, 0.1, 0.3, 0.6])
        if rss_severity is not None and rss_severity > 50:
            houthi_obs[0] *= 0.5
            houthi_obs[1:] *= 1.3
            houthi_obs /= houthi_obs.sum()
        if conflict is not None and conflict / 100 > 0.3:
            shift = min(conflict / 100 * 0.3, 0.2)
            houthi_obs[0] = max(0.01, houthi_obs[0] - shift)
            houthi_obs[-1] += shift
            houthi_obs /= houthi_obs.sum()

        # US coalition: only positive signals exist (strikes reported, incidents), never a measured calm
        us_obs = None
        if data.get('us_strikes_reported'):
            us_obs = np.array([0.1, 0.2, 0.5, 0.2])
        if incidents is not None and incidents > 8:
            us_obs = np.array([0.1, 0.15, 0.45, 0.3])

        return {'houthis': houthi_obs, 'us_coalition': us_obs}

    def build_evidence(self, data: Dict) -> List[MassFunction]:
        """Evidence only from observed inputs (S3b): an absent source raises the ignorance."""
        evidence = []
        r = SOURCE_RELIABILITY

        # 1. AIS transit (Suez / Bab-el-Mandeb)
        if self.observed(data, 'suez_transit_delta_pct'):
            suez_delta = data['suez_transit_delta_pct']
            if suez_delta < -40:
                m = {ESC: 0.6, SQ: 0.1}
            elif suez_delta < -15:
                m = {ESC: 0.3, SQ: 0.3}
            elif suez_delta > 5:
                m = {DE: 0.3, SQ: 0.4}
            else:
                m = {SQ: 0.5}
            evidence.append(self.mass(m, r['ais_transit']))

        # 2. Press
        if self.observed(data, 'rss_red_sea_severity'):
            rss_score = data['rss_red_sea_severity']
            if rss_score > 70:
                m = {ESC: 0.5, frozenset(['escalation', 'status_quo']): 0.2}
            elif rss_score > 40:
                m = {ESC: 0.3, SQ: 0.2}
            else:
                m = {SQ: 0.3, DE: 0.1}
            evidence.append(self.mass(m, r['rss_intel']))

        # 3. Container freight: home-made tension index (AIS rerouting via the Cape, container lines, port congestion),
        #    in standard deviations; its reliability follows its own coverage (S3b-bis)
        if self.observed(data, 'freight_tension_z'):
            z = data['freight_tension_z']
            if z >= 2:
                m = {ESC: 0.6}
            elif z >= 1:
                m = {ESC: 0.3, SQ: 0.2}
            elif z <= -1:
                m = {DE: 0.2, SQ: 0.3}
            else:
                m = {SQ: 0.4}
            # Couverture de l'indice du fret : absente, la fiabilité prend son plancher (0,35), la valeur la moins
            # engagée de son domaine (moindre engagement)
            coverage = data.get('freight_coverage')
            coverage = 0.0 if coverage is None else coverage
            evidence.append(self.mass(m, r['shipping_rates'] * max(0.35, min(1.0, coverage))))

        # 4. LSI composite
        if self.observed(data, 'lsi_score'):
            lsi_score = data['lsi_score']
            if lsi_score > 60:
                m = {ESC: 0.4, frozenset(['escalation', 'status_quo']): 0.3}
            elif lsi_score > 40:
                m = {ESC: 0.2, SQ: 0.3}
            else:
                m = {SQ: 0.4, DE: 0.1}
            evidence.append(self.mass(m, r['lsi_composite']))

        # 5. Conflict intelligence (ConflictDetector + GDELT)
        # Moindre engagement : une entrée absente prend son domaine (base.conflict_intel_mass), jamais 0
        conflict_mass = self.conflict_intel_mass(data, 0.7)
        if conflict_mass is not None:
            evidence.append(conflict_mass)

        # 6. State measures against Yemen (Houthis) and Iran (their backer)
        if self.observed(data, 'measures_against_ye_30d', 'measures_against_ir_30d'):
            # Le pays le plus visé compte ; un pays non lu prend son domaine (moindre engagement), jamais 0
            m = self.state_measures_envelope(data, [
                ('measures_against_ye_7d', 'measures_against_ye_30d', 'eased_ye_30d'),
                ('measures_against_ir_7d', 'measures_against_ir_30d', 'eased_ir_30d')], r['state_measures'])
            if m is not None:
                evidence.append(m)

        # 7. Coastal / maritime incidents and US strikes (ACLED/UCDP; capped list: only positives are evidence)
        if self.observed(data, 'incident_count', 'us_strikes_reported'):
            # Liste plafonnée, frappes signalées seulement quand il y en a : un compte ou un signal absent est inconnu
            # (domaine), jamais nul ; l'enveloppe garde ce qui vaut pour toutes ses valeurs (moindre engagement)
            def incidents(count, strikes):
                return {ESC: 0.4} if count + (3 if strikes else 0) >= 3 else {ESC: 0.2, SQ: 0.2}
            m = self.envelope_mass(incidents, r['military_osint'], {
                'count': self.candidates(data, 'incident_count', (0, 3)),
                'strikes': self.candidates(data, 'us_strikes_reported', (False, True)),
            })
            if m is not None:
                evidence.append(m)

        # 8. Energy and agriculture Facteur Z
        if self.observed(data, 'sector_dissonance'):
            evidence.append(self.media_dissonance_mass(data['sector_dissonance'], r['media_dissonance']))

        # 9. Naval posture in the Red Sea and Gulf of Aden (press, corroborated by SDR) — S3b-bis
        if self.observed(data, 'naval_buildup'):
            evidence.append(self.naval_posture_mass(data['naval_buildup'], bool(data.get('naval_corroborated'))))

        # 10. Radio persistence and Djibouti off its normal (weak, positive only)
        if data.get('zone_disruption_hint'):
            evidence.append(self.disruption_hint_mass())

        return self.ignorance_if_empty(evidence)

    def analyze(self, data: Optional[Dict] = None) -> ScenarioResult:
        if data is None:
            data = self._default_data()

        model = self.payoff_model(data)          # jeu ponctuel et jeu à intervalles (moindre engagement)
        A_houthi, B_us = model.A, model.B
        nash_result = self.solver.nash(A_houthi, B_us)

        evidence = self.build_evidence(data)
        escalation_hyp = frozenset(['escalation'])
        ds_metrics = self.ds_engine.evidence_to_confidence(evidence, escalation_hyp)

        # Minimax robuste sur la composante à somme nulle du jeu, (A − B) / 2 : son intervalle ne porte pas sur la valeur
        # de Nash (game_value), qui reste celle du jeu ponctuel. Il s'élargit des modificateurs dont la condition est
        # inconnue (jeu à intervalles), puis de l'ignorance des preuves.
        Z_lo, Z_hi = model.zero_sum_bounds()
        A_low, A_high, reg_metrics = self.ds_engine.regulate_interval_game(Z_lo, Z_hi, evidence, escalation_hyp)
        robust_result = self.solver.robust_minimax(A_low, A_high, alpha=0.5)

        deltas, observation, qre = self.delta_signals(nash_result, data, model)

        projections = self._build_projections(nash_result, robust_result, ds_metrics, deltas, data)

        eq_strategies = self.equilibrium_strategies(nash_result)

        coalition = self.alliance_graph.coalition_observation(*self.COALITION)

        return ScenarioResult(
            scenario_id='red_sea',
            actors=self.actors,
            game_value=nash_result.value,
            equilibrium_strategies=eq_strategies,
            delta_signals=deltas,
            ds_metrics=ds_metrics,
            projections=projections,
            metadata={
                'timestamp': datetime.utcnow().isoformat(),
                'robust_interval': robust_result.robust_interval,
                'robust_value': robust_result.value,
                'n_equilibria': nash_result.metadata.get('n_equilibria'),
                'equilibrium_error': nash_result.metadata.get('error'),
                'observed_behavior': observation,
                'qre': qre,
                'game': self.game_publication(A_houthi, B_us, A_low, A_high, nash_result, model),
                'conditions': {
                    'suez_transit_delta': data.get('suez_transit_delta_pct'),
                    'incident_count': data.get('incident_count'),
                    'us_strikes_reported': data.get('us_strikes_reported'),
                    'freight_tension_z': data.get('freight_tension_z'),
                    'naval_buildup': data.get('naval_buildup'),
                    'lsi_score': data.get('lsi_score'),
                    'sector_dissonance': data.get('sector_dissonance'),
                    'sources_available': data.get('sources_available', []),
                },
                'data_quality': self.data_quality(data),
                'regulation_metrics': reg_metrics,
                'coalition': coalition,
            }
        )

    def _build_projections(self, nash, robust, ds_metrics, deltas, data):
        projections = [self.short_term_projection(
            ds_metrics, deltas.get('houthis'),
            lambda d: (f"Houthis deviate from Nash (delta={d:.2f}). "
                       "Possible new weapon system, Iranian resupply, or internal decision shift."),
            escalation_text="Evidence supports escalation; shipping rerouting likely to accelerate",
            stable_text="Moderate activity",
        )]

        # Medium-term (shipping impact)
        suez_delta = data.get('suez_transit_delta_pct')
        if suez_delta is not None and suez_delta < -20:
            med = {
                'horizon': '4-8 weeks',
                'signal': 'SHIPPING_REROUTE',
                'interpretation': (
                    f"Suez transit down {suez_delta:.0f}%. "
                    "Cape of Good Hope rerouting adds 10-14 days transit. "
                    "Insurance premiums and container rates will propagate to consumer prices."
                ),
                'risk_level': 'elevated',
            }
        else:
            med = self.monitoring_projection(
                data, '4-8 weeks', ('suez_transit_delta_pct',),
                "Suez transit near normal. No major rerouting detected.",
                "Suez transit not measured: no reading of the shipping impact.")
        projections.append(med)

        # Confidence
        projections.append(self.confidence_projection(ds_metrics))
        return projections

    def _default_data(self):
        """No real-time feed: total ignorance, never invented constants (S3b)."""
        return {}
