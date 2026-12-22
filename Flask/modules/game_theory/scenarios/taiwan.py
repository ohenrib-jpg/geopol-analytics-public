"""
Taiwan Strait Scenario — Game Theory
======================================
Models the strategic interaction around the Taiwan Strait.

Players:
- China (can pressure/blockade/invade)
- US/Taiwan coalition (can deter/defend/negotiate)

Strategies China: [status_quo, grey_zone, partial_blockade, invasion]
Strategies US:    [routine_presence, pacific_reinforcement, show_of_force, direct_intervention]

Key features:
- HIGHEST economic coupling of all scenarios (US-CN interdependence)
- Semiconductor dimension (TSMC = 90% advanced chips)
- Nuclear escalation risk (both sides nuclear)
- Island geography constrains military options
- Grey zone operations as dominant intermediate strategy

Data bridge reads (provenance of every input in data['_inputs'], S3b 15/10/2026):
- AIS transit at Taiwan Strait, press passage « Taiwan »
- TSMC/semiconductor market moves; TSMC disruption risk = TSM falling 3 points or more below SOXX
- PLA exercises and US arms sales: multilingual press detector (« Joint Sword », « Strait Thunder », 军演, 军售...)
- Tech decoupling: state measures against / by China (relations module), same thresholds as the China triple leverage
- Semiconductor and tech Facteur Z (investo:facteur_z), a sentiment gap rescaled by 20 (not a standard deviation)
- US carrier presence and naval build-up in the western Pacific: press corroborated by SDR radio persistence (S3b-bis)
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

CN_STRATEGIES = ['status_quo', 'grey_zone', 'partial_blockade', 'invasion']
US_STRATEGIES = ['routine_presence', 'pacific_reinforcement', 'show_of_force', 'direct_intervention']

# China payoff matrix (row player)
# Higher absolute values: this is the highest-stakes scenario
# Grey zone = preferred: high payoff, low risk
CN_PAYOFF_NOMINAL = np.array([
    #  US: routine  reinforcement  show_force  intervention
    [    0,         -10,           -25,        -50],    # CN: status_quo
    [   25,          15,             0,        -35],    # CN: grey_zone
    [   30,          15,           -10,        -60],    # CN: partial_blockade
    [   20,           0,           -40,        -95],    # CN: invasion
], dtype=float)

# US/Taiwan payoff matrix (column player)
US_PAYOFF_NOMINAL = np.array([
    #  US: routine  reinforcement  show_force  intervention
    [   10,          0,           -15,         -40],    # CN: status_quo
    [  -20,        -10,            5,          -25],    # CN: grey_zone
    [  -45,        -30,          -10,          -20],    # CN: partial_blockade
    [  -80,        -60,          -30,           -5],    # CN: invasion
], dtype=float)

MODIFIERS = {
    'tsmc_supply_threat': {  # semiconductor supply chain at risk
        'cn': np.array([[0,0,0,0], [5,5,5,5], [-10,-10,-10,-10], [-20,-20,-20,-20]]),
        'us': np.array([[0,0,0,0], [-10,-10,-10,-10], [-15,-15,-15,-15], [-25,-25,-25,-25]]),
    },
    'pla_exercises': {  # PLA conducting major exercises near Taiwan
        'cn': np.array([[5,5,0,0], [10,10,5,0], [10,10,5,0], [5,5,0,-5]]),
        'us': np.array([[-5,-5,0,0], [-10,-10,0,5], [-10,-5,0,5], [-5,0,5,10]]),
    },
    'us_arms_sale': {  # US major arms sale to Taiwan
        'cn': np.array([[-5,-5,-5,-5], [5,5,5,5], [5,5,5,5], [0,0,0,0]]),
        'us': np.array([[5,5,5,5], [5,5,5,5], [5,5,10,10], [0,5,10,15]]),
    },
    'economic_decoupling': {  # US-CN tech decoupling accelerates
        'cn': np.array([[0,0,0,0], [10,10,10,10], [15,15,15,15], [10,10,10,10]]),
        'us': np.array([[0,0,0,0], [-5,-5,-5,-5], [-5,-5,-5,-5], [0,0,0,0]]),
    },
    'conflict_high': {  # ConflictDetector/GDELT tension ≥50 in zone
        'cn': np.array([[0,0,0,0], [8,8,8,8], [10,10,10,10], [5,5,5,5]]),
        'us': np.array([[0,0,0,0], [-8,-8,-5,0], [-10,-8,-5,0], [-5,0,5,10]]),
    },
}

FRAME_TAIWAN = frozenset(['escalation', 'status_quo', 'de_escalation'])

SOURCE_RELIABILITY = {
    'ais_transit': 0.75,
    'rss_intel': 0.55,
    'semiconductor_markets': 0.80,
    'lsi_composite': 0.65,
    'military_osint': 0.60,
    'state_measures': 0.80,
    'media_dissonance': 0.55,
}


class TaiwanScenario(ScenarioGame):
    """
    Taiwan Strait strategic game.

    Unique features:
    - Highest economic coupling (US-CN ~75% trade)
    - Semiconductor chokepoint (TSMC)
    - Both sides nuclear-armed (via alliances)
    - Grey zone as dominant equilibrium strategy
    - Japan/Australia/QUAD as key coalition members
    """

    # Joueurs et tiers de la coalition publiée à côté du jeu (coalition_observation)
    COALITION = ('CN', 'US', ['JP', 'AU', 'KR', 'IN', 'RU', 'KP', 'GB', 'FR', 'PH', 'VN', 'DE'])

    EVIDENCE_INPUTS = {
        'ais_transit': ('strait_transit_delta_pct',),
        'rss_intel': ('rss_taiwan_severity',),
        'semiconductor_markets': ('semiconductor_index_change_pct', 'vix'),
        'military_osint': ('pla_exercises_active',),
        'conflict_intel': ('conflict_tension', 'gdelt_event_count'),
        'state_measures': ('measures_against_cn_30d',),
        'media_dissonance': ('sector_dissonance',),
        'naval_posture': ('naval_buildup',),
        'radio_ports': ('zone_disruption_hint',),
    }
    POSITIVE_ONLY_SOURCES = ('radio_ports',)
    UNMEASURED_INPUTS = {}
    # Entrées lues par observe_behavior pour chaque acteur (vérification du 12/12/2026)
    OBSERVATION_INPUTS = {
        'china': {'required': ('strait_transit_delta_pct', 'rss_taiwan_severity', 'pla_exercises_active',
                               'conflict_tension')},
        'us_taiwan': {'required': ('us_carrier_pacific', 'pla_exercises_active')},
    }
    # État calme de référence (convention publiée) : sert à estimer λ du QRE (base.qre_calibration)
    CALM_REFERENCE = {'strait_transit_delta_pct': 0.0, 'rss_taiwan_severity': 10, 'pla_exercises_active': False,
                      'conflict_tension': 5, 'us_carrier_pacific': False, 'tsmc_disruption_risk': False,
                      'us_arms_sale_recent': False, 'tech_decoupling_active': False}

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
                id='china',
                name='China',
                strategies=CN_STRATEGIES,
                type='state',
                capabilities={
                    'naval_conventional': 0.7,
                    'missile_force': 0.85,
                    'amphibious_capacity': 0.5,
                    'economic_leverage': 0.8,
                    'diplomatic_leverage': 0.6,
                    'escalation_tolerance': 0.5,
                }
            ),
            Actor(
                id='us_taiwan',
                name='US/Taiwan',
                strategies=US_STRATEGIES,
                type='coalition',
                capabilities={
                    'naval_conventional': 0.9,
                    'air_superiority': 0.85,
                    'island_defense': 0.7,
                    'economic_leverage': 0.75,
                    'diplomatic_leverage': 0.7,
                    'escalation_tolerance': 0.4,
                }
            ),
        ]

    def build_payoff_matrix(self, data: Dict) -> tuple:
        """Jeu ponctuel : gains nominaux et modificateurs dont la condition est mesurée (postulat de départ)."""
        model = self.payoff_model(data)
        return model.A, model.B

    def payoff_model(self, data: Dict) -> PayoffModel:
        """Jeu ponctuel et jeu à intervalles : un modificateur dont la condition est inconnue n'élargit que les
        intervalles (moindre engagement, base.py)."""
        model = PayoffModel(CN_PAYOFF_NOMINAL, US_PAYOFF_NOMINAL)
        mods = (
            ('tsmc_supply_threat', self.tri(data, 'tsmc_disruption_risk')),          # TSM sous SOXX de 3 points
            ('pla_exercises', self.tri(data, 'pla_exercises_active')),
            ('us_arms_sale', self.tri(data, 'us_arms_sale_recent')),
            ('economic_decoupling', self.tri(data, 'tech_decoupling_active')),     # mesures contre / par la Chine
            ('conflict_high', self.tri(data, 'conflict_tension', lambda v: v >= 50)),   # ConflictDetector + GDELT
        )
        for name, state in mods:
            model.apply(name, state, MODIFIERS[name]['cn'], MODIFIERS[name]['us'])

        # La coalition n'entre pas dans les gains (décision de l'auteur du 07/11/2026) : ajoutée uniformément à toutes
        # les stratégies, elle ne changeait aucun équilibre ; elle est publiée à part (coalition_observation).

        # Economic coupling (US-CN) — highest of all scenarios
        self.apply_coupling(model, 'CN', 'US')

        # S3b : le Facteur Z sectoriel entre comme preuve (dissonance médiatique) ; l'ancien modificateur
        # d'opinion n'était jamais alimenté
        return model

    def observe_behavior(self, data: Dict) -> Dict[str, Optional[np.ndarray]]:
        """Estimated mixed strategies (fixed table). An absent input is never replaced: an actor whose inputs are
        not all observed is discarded by behavior_observation (OBSERVATION_INPUTS)."""
        strait_delta = data.get('strait_transit_delta_pct')
        rss_severity = data.get('rss_taiwan_severity')
        pla_active = data.get('pla_exercises_active')
        conflict = data.get('conflict_tension')

        # China: grey zone dominant when the observed inputs are calm
        cn_obs = np.array([0.4, 0.4, 0.15, 0.05])
        if pla_active:
            cn_obs = np.array([0.2, 0.4, 0.3, 0.1])
        if strait_delta is not None and strait_delta < -15:
            cn_obs = np.array([0.1, 0.3, 0.4, 0.2])
        if strait_delta is not None and strait_delta < -40:
            cn_obs = np.array([0.05, 0.15, 0.4, 0.4])
        if rss_severity is not None and rss_severity > 60:
            cn_obs[0] *= 0.5
            cn_obs[1:] *= 1.2
            cn_obs /= cn_obs.sum()
        if conflict is not None and conflict / 100 > 0.3:
            shift = min(conflict / 100 * 0.3, 0.2)
            cn_obs[0] = max(0.01, cn_obs[0] - shift)
            cn_obs[-1] += shift
            cn_obs /= cn_obs.sum()

        # US/Taiwan
        us_obs = np.array([0.4, 0.3, 0.2, 0.1])
        if data.get('us_carrier_pacific'):
            us_obs = np.array([0.2, 0.3, 0.35, 0.15])
        if pla_active:
            us_obs = np.array([0.15, 0.25, 0.4, 0.2])

        return {'china': cn_obs, 'us_taiwan': us_obs}

    def build_evidence(self, data: Dict) -> List[MassFunction]:
        """Evidence only from observed inputs (S3b): an absent source raises the ignorance."""
        evidence = []
        r = SOURCE_RELIABILITY

        # 1. AIS transit, Taiwan Strait
        if self.observed(data, 'strait_transit_delta_pct'):
            strait_delta = data['strait_transit_delta_pct']
            if strait_delta < -30:
                m = {ESC: 0.5, SQ: 0.1}
            elif strait_delta < -10:
                m = {ESC: 0.25, SQ: 0.3}
            else:
                m = {SQ: 0.5}
            evidence.append(self.mass(m, r['ais_transit']))

        # 2. Press
        if self.observed(data, 'rss_taiwan_severity'):
            rss_score = data['rss_taiwan_severity']
            if rss_score > 70:
                m = {ESC: 0.5, frozenset(['escalation', 'status_quo']): 0.2}
            elif rss_score > 40:
                m = {ESC: 0.25, SQ: 0.25}
            else:
                m = {SQ: 0.3, DE: 0.1}
            evidence.append(self.mass(m, r['rss_intel']))

        # 3. Semiconductor markets (TSMC, VIX); a TSMC drop well below SOXX is a specific signal
        if self.observed(data, 'semiconductor_index_change_pct', 'vix'):
            semi_change = data.get('semiconductor_index_change_pct')
            vix = data.get('vix')
            semi_change = semi_change if semi_change is not None else 0.0
            vix = vix if vix is not None else 0.0
            if semi_change < -5 or vix > 30 or data.get('tsmc_disruption_risk'):
                m = {ESC: 0.45}
            elif semi_change < -2:
                m = {ESC: 0.2, SQ: 0.3}
            else:
                m = {SQ: 0.4}
            evidence.append(self.mass(m, r['semiconductor_markets']))

        # 4. PLA exercises (press detector); before S3b, a constant False gave a status quo mass at every run
        if self.observed(data, 'pla_exercises_active'):
            m = {ESC: 0.4, SQ: 0.2} if data['pla_exercises_active'] else {SQ: 0.4, DE: 0.1}
            evidence.append(self.mass(m, r['military_osint']))

        # 5. Conflict intelligence (ConflictDetector + GDELT)
        # Moindre engagement : une entrée absente prend son domaine (base.conflict_intel_mass), jamais 0
        conflict_mass = self.conflict_intel_mass(data, 0.7)
        if conflict_mass is not None:
            evidence.append(conflict_mass)

        # 6. State measures against China (relations module)
        if self.observed(data, 'measures_against_cn_30d'):
            m = self.state_measures_envelope(
                data, [('measures_against_cn_7d', 'measures_against_cn_30d', 'eased_cn_30d')], r['state_measures'])
            if m is not None:
                evidence.append(m)

        # 7. Semiconductor and tech Facteur Z
        if self.observed(data, 'sector_dissonance'):
            evidence.append(self.media_dissonance_mass(data['sector_dissonance'], r['media_dissonance']))

        # 8. Naval posture in the western Pacific (press, corroborated by SDR) — S3b-bis
        if self.observed(data, 'naval_buildup'):
            evidence.append(self.naval_posture_mass(data['naval_buildup'], bool(data.get('naval_corroborated'))))

        # 9. Radio persistence and Taiwan/China/Korea ports off their normal (weak, positive only)
        if data.get('zone_disruption_hint'):
            evidence.append(self.disruption_hint_mass())

        return self.ignorance_if_empty(evidence)

    def analyze(self, data: Optional[Dict] = None) -> ScenarioResult:
        if data is None:
            data = self._default_data()

        model = self.payoff_model(data)          # jeu ponctuel et jeu à intervalles (moindre engagement)
        A_cn, B_us = model.A, model.B
        nash_result = self.solver.nash(A_cn, B_us)

        evidence = self.build_evidence(data)
        escalation_hyp = frozenset(['escalation'])
        ds_metrics = self.ds_engine.evidence_to_confidence(evidence, escalation_hyp)

        # Minimax robuste sur la composante à somme nulle du jeu, (A − B) / 2 : son intervalle ne porte pas sur la valeur
        # de Nash (game_value), qui reste celle du jeu ponctuel. Il s'élargit des modificateurs dont la condition est
        # inconnue (jeu à intervalles), puis de l'ignorance des preuves.
        Z_lo, Z_hi = model.zero_sum_bounds()
        A_low, A_high, reg_metrics = self.ds_engine.regulate_interval_game(Z_lo, Z_hi, evidence, escalation_hyp)
        robust_result = self.solver.robust_minimax(A_low, A_high, alpha=0.5)

        coupling_result = self.coupling_engine.compute_coupling('CN', 'US')

        deltas, observation, qre = self.delta_signals(nash_result, data, model)

        projections = self._build_projections(nash_result, robust_result, ds_metrics, deltas, data)

        eq_strategies = self.equilibrium_strategies(nash_result)

        coalition = self.alliance_graph.coalition_observation(*self.COALITION)

        return ScenarioResult(
            scenario_id='taiwan',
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
                'game': self.game_publication(A_cn, B_us, A_low, A_high, nash_result, model),
                'conditions': {
                    'strait_transit_delta': data.get('strait_transit_delta_pct'),
                    'pla_exercises': data.get('pla_exercises_active'),
                    'us_arms_sale_recent': data.get('us_arms_sale_recent'),
                    'tsmc_disruption_risk': data.get('tsmc_disruption_risk'),
                    'tsm_vs_soxx_pct': data.get('tsm_vs_soxx_pct'),
                    'tech_decoupling_score': data.get('tech_decoupling_score'),
                    'tech_decoupling_active': data.get('tech_decoupling_active'),
                    'lsi_score': data.get('lsi_score'),
                    'sector_dissonance': data.get('sector_dissonance'),
                    'us_carrier_pacific': data.get('us_carrier_pacific'),
                    'naval_buildup': data.get('naval_buildup'),
                    'sources_available': data.get('sources_available', []),
                },
                'data_quality': self.data_quality(data),
                'regulation_metrics': reg_metrics,
                'economic_coupling': {
                    'status': coupling_result.status,
                    'coupling_index': coupling_result.coupling_index,
                    'escalation_level': coupling_result.escalation_level,
                    'interpretation': coupling_result.interpretation,
                },
                'coalition': coalition,
            }
        )

    def _build_projections(self, nash, robust, ds_metrics, deltas, data):
        projections = [self.short_term_projection(
            ds_metrics, deltas.get('china'),
            lambda d: (f"China deviates from Nash (delta={d:.2f}). "
                       "Possible military preparation or internal political shift."),
            escalation_text="Evidence supports escalation",
            stable_text="Grey zone operations likely",
        )]

        # Semiconductor supply chain impact
        if data.get('tsmc_disruption_risk', False):
            med = {
                'horizon': '2-6 months',
                'signal': 'SUPPLY_CHAIN_RISK',
                'interpretation': (
                    "TSMC disruption would cut 90% of advanced chip production. "
                    "Global tech industry paralysis within 3-6 months. "
                    "Both sides have strong deterrent: China needs chips too."
                ),
                'risk_level': 'high',
            }
        else:
            med = self.monitoring_projection(
                data, '2-6 months', ('tsmc_disruption_risk',),
                "Semiconductor supply chain stable (TSM vs SOXX). Grey zone likely to continue.",
                "Semiconductor supply chain not measured (TSM vs SOXX absent): no reading.")
        projections.append(med)

        projections.append(self.confidence_projection(ds_metrics))
        return projections

    def _default_data(self):
        """No real-time feed: total ignorance, never invented constants (S3b)."""
        return {}
