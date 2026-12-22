"""
Kashmir Scenario — Game Theory
================================
Models the strategic interaction at the India-Pakistan Line of Control.

Players:
- Pakistan (can escalate/infiltrate/strike)
- India (can respond/retaliate/mobilize)

Strategies Pakistan: [diplomacy, infiltration, limited_strikes, nuclear_escalation]
Strategies India:    [restraint, proportional_response, surgical_strikes, full_mobilization]

Key features:
- NUCLEAR dimension dominates: both declared nuclear states
- Kashmir as permanent flashpoint (since 1947)
- China-Pakistan axis vs India-US alignment (QUAD)
- Low economic coupling (PK-IN ~0.1)
- High escalation speed: hours from border incident to nuclear risk
- Afghanistan fallout and Taliban as wild card

Data bridge reads (provenance of every input in data['_inputs'], S3b 15/10/2026):
- Press detector « kashmir_tension » / « kashmir_terror » / « india_china_border » / « india_pakistan_mediation »
  (lsi:rss:signals, multilingual; the RSS bridge never had a Kashmir passage, so this input was always empty)
- Armed incidents in Jammu-and-Kashmir and Azad Kashmir over 7 days (sec:acled:recent; capped list, positives only)
- State measures against India / Pakistan, India–China bilateral shift (relations:summary:latest)
- Defence-sector Facteur Z (investo:facteur_z), a sentiment gap rescaled by 20 (not a standard deviation)
Unmeasured: Indian or Pakistani nuclear posture.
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

PK_STRATEGIES = ['diplomacy', 'infiltration', 'limited_strikes', 'nuclear_escalation']
IN_STRATEGIES = ['restraint', 'proportional_response', 'surgical_strikes', 'full_mobilization']

# Pakistan payoff (row player)
# Nuclear strategies have extreme payoffs (catastrophic for both but deterrent)
PK_PAYOFF_NOMINAL = np.array([
    #  IN: restraint  proportional  surgical  mobilization
    [    5,           0,           -10,       -20],    # PK: diplomacy
    [   20,          10,            -5,       -30],    # PK: infiltration
    [   15,           5,           -15,       -50],    # PK: limited_strikes
    [  -30,         -40,           -60,       -90],    # PK: nuclear (mutual destruction)
], dtype=float)

# India payoff (column player)
IN_PAYOFF_NOMINAL = np.array([
    #  IN: restraint  proportional  surgical  mobilization
    [   10,           5,           -5,        -30],    # PK: diplomacy
    [  -15,          -5,            5,        -15],    # PK: infiltration
    [  -25,         -10,            0,        -10],    # PK: limited_strikes
    [  -40,         -50,           -65,       -85],    # PK: nuclear (mutual destruction)
], dtype=float)

MODIFIERS = {
    'ceasefire_violations': {  # LoC ceasefire violations spike
        'pk': np.array([[0,0,0,0], [5,5,5,5], [5,5,5,5], [0,0,0,0]]),
        'in': np.array([[0,0,0,0], [-5,-5,0,5], [-5,-5,0,5], [0,0,0,0]]),
    },
    'terror_attack_india': {  # major terror attack on Indian soil
        'pk': np.array([[-10,-10,-10,-10], [-5,-5,-5,-5], [5,5,5,5], [0,0,0,0]]),
        'in': np.array([[-10,-10,5,10], [-10,-5,10,15], [-5,0,15,20], [0,0,0,0]]),
    },
    'china_border_tension': {  # Sino-Indian border tension (LAC)
        'pk': np.array([[5,5,5,5], [10,10,10,10], [10,10,10,10], [5,5,5,5]]),
        'in': np.array([[-5,-5,-5,-5], [-10,-10,-10,-10], [-10,-10,-10,-10], [-5,-5,-5,-5]]),
    },
    'nuclear_test_signal': {  # either side signals nuclear posture
        'pk': np.array([[0,0,-5,-10], [0,-5,-10,-15], [-5,-10,-15,-20], [-10,-15,-30,-50]]),
        'in': np.array([[0,0,-5,-10], [0,-5,-10,-15], [-5,-10,-15,-20], [-10,-15,-30,-50]]),
    },
    'us_mediation': {  # US actively mediating
        'pk': np.array([[5,5,5,5], [-5,-5,-5,-5], [-10,-10,-10,-10], [-15,-15,-15,-15]]),
        'in': np.array([[5,5,5,5], [5,5,0,-5], [0,0,-5,-10], [-5,-10,-15,-20]]),
    },
    'conflict_high': {  # ConflictDetector/GDELT tension ≥50 in zone
        'pk': np.array([[0,0,0,0], [8,8,8,8], [10,10,10,10], [5,5,5,5]]),
        'in': np.array([[0,0,0,0], [-5,-5,0,5], [-8,-5,0,5], [-5,0,5,10]]),
    },
}

FRAME_KASHMIR = frozenset(['escalation', 'status_quo', 'de_escalation'])

SOURCE_RELIABILITY = {
    'rss_intel': 0.50,
    'social_media': 0.40,
    'military_osint': 0.55,
    'diplomatic_signals': 0.65,
    'nuclear_posture': 0.70,
    'conflict_intel': 0.70,
    'state_measures': 0.80,
    'media_dissonance': 0.55,
}

# Incidents armés au Cachemire sur 7 jours (ACLED/UCDP), seuils hebdomadaires (les anciens seuils portaient sur
# 30 jours de « violations du cessez-le-feu », une entrée qui n'a jamais été alimentée)
INCIDENTS_HIGH, INCIDENTS_MEDIUM, INCIDENTS_MODIFIER = 8, 4, 5


class KashmirScenario(ScenarioGame):
    """
    Kashmir / India-Pakistan strategic game.

    Unique features:
    - Both declared nuclear states = mutual assured destruction
    - China as Pakistan's strategic ally (CPEC)
    - Low bilateral coupling = low economic deterrence
    - Escalation ladder is very short: border incident -> nuclear risk
    - Terror attacks as trigger events
    """

    # Joueurs et tiers de la coalition publiée à côté du jeu (coalition_observation)
    COALITION = ('PK', 'IN', ['CN', 'US', 'RU', 'SA', 'TR', 'IR', 'IL', 'GB', 'FR', 'AF'])

    EVIDENCE_INPUTS = {
        'rss_intel': ('rss_kashmir_severity',),
        'military_osint': ('kashmir_incidents_7d',),
        'diplomatic_signals': ('mediation_active', 'terror_attack_recent'),
        'nuclear_posture': ('nuclear_posture_change',),
        'conflict_intel': ('conflict_tension', 'gdelt_event_count'),
        'state_measures': ('measures_against_in_30d', 'measures_against_pk_30d'),
        'media_dissonance': ('sector_dissonance',),
    }
    POSITIVE_ONLY_SOURCES = ('military_osint',)         # incidents ACLED/UCDP : seul un compte positif est une preuve
    # Entrées lues par observe_behavior pour chaque acteur (vérification du 12/12/2026)
    OBSERVATION_INPUTS = {
        'pakistan': {'required': ('rss_kashmir_severity', 'terror_attack_recent', 'conflict_tension'),
                     'positive_only': ('kashmir_incidents_7d',)},
        'india': {'required': ('terror_attack_recent',), 'positive_only': ('kashmir_incidents_7d',)},
    }
    # État calme de référence (convention publiée) : sert à estimer λ du QRE (base.qre_calibration)
    CALM_REFERENCE = {'rss_kashmir_severity': 10, 'terror_attack_recent': False, 'conflict_tension': 5,
                      'kashmir_incidents_7d': 0, 'lac_tension': False, 'mediation_active': False}
    UNMEASURED_INPUTS = {'nuclear_posture_change': "posture nucléaire indienne ou pakistanaise"}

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
                id='pakistan',
                name='Pakistan',
                strategies=PK_STRATEGIES,
                type='state',
                capabilities={
                    'nuclear_arsenal': 0.7,
                    'asymmetric_warfare': 0.65,
                    'conventional_military': 0.45,
                    'diplomatic_leverage': 0.4,
                    'economic_resilience': 0.25,
                    'escalation_tolerance': 0.6,
                }
            ),
            Actor(
                id='india',
                name='India',
                strategies=IN_STRATEGIES,
                type='state',
                capabilities={
                    'nuclear_arsenal': 0.75,
                    'conventional_military': 0.7,
                    'air_superiority': 0.65,
                    'economic_leverage': 0.6,
                    'diplomatic_leverage': 0.65,
                    'escalation_tolerance': 0.45,
                }
            ),
        ]

    def build_payoff_matrix(self, data: Dict) -> tuple:
        """Jeu ponctuel : gains nominaux et modificateurs dont la condition est mesurée (postulat de départ)."""
        model = self.payoff_model(data)
        return model.A, model.B

    def payoff_model(self, data: Dict) -> PayoffModel:
        """Jeu ponctuel et jeu à intervalles : un modificateur dont la condition est inconnue n'élargit que les
        intervalles (moindre engagement, base.py). La posture nucléaire n'a aucune source dans le système : son
        modificateur est toujours inconnu. Les incidents armés (liste plafonnée) ne sont lus que positifs : un compte
        absent est inconnu, jamais nul."""
        model = PayoffModel(PK_PAYOFF_NOMINAL, IN_PAYOFF_NOMINAL)
        mods = (
            ('ceasefire_violations', self.tri(data, 'kashmir_incidents_7d', lambda v: v > INCIDENTS_MODIFIER)),
            ('terror_attack_india', self.tri(data, 'terror_attack_recent')),
            ('china_border_tension', self.tri(data, 'lac_tension')),
            ('nuclear_test_signal', self.tri(data, 'nuclear_posture_change')),
            # Médiation en cours (détecteur de presse ; tout médiateur, pas seulement les États-Unis)
            ('us_mediation', self.tri(data, 'mediation_active')),
            ('conflict_high', self.tri(data, 'conflict_tension', lambda v: v >= 50)),   # ConflictDetector + GDELT
        )
        for name, state in mods:
            model.apply(name, state, MODIFIERS[name]['pk'], MODIFIERS[name]['in'])

        # La coalition n'entre pas dans les gains (décision de l'auteur du 07/11/2026) : ajoutée uniformément à toutes
        # les stratégies, elle ne changeait aucun équilibre ; elle est publiée à part (coalition_observation).

        # Economic coupling (PK-IN very low)
        self.apply_coupling(model, 'PK', 'IN')

        # S3b : le Facteur Z sectoriel entre comme preuve (dissonance médiatique) ; l'ancien modificateur
        # d'opinion n'était jamais alimenté
        return model

    def observe_behavior(self, data: Dict) -> Dict[str, Optional[np.ndarray]]:
        """Estimated mixed strategies (fixed table). An absent input is never replaced: an actor whose inputs are
        not all observed is discarded by behavior_observation (OBSERVATION_INPUTS)."""
        rss_severity = data.get('rss_kashmir_severity')
        incidents = data.get('kashmir_incidents_7d')    # liste plafonnée : seul un compte positif est une preuve
        terror = data.get('terror_attack_recent')
        conflict = data.get('conflict_tension')

        # Pakistan: mostly diplomatic when the observed inputs are calm
        pk_obs = np.array([0.5, 0.3, 0.15, 0.05])
        if incidents is not None and incidents > 2:
            pk_obs = np.array([0.3, 0.4, 0.2, 0.1])
        if incidents is not None and incidents > INCIDENTS_HIGH - 1:
            pk_obs = np.array([0.1, 0.3, 0.4, 0.2])
        if terror:
            # Pakistan under pressure to show strength
            pk_obs = np.array([0.2, 0.35, 0.3, 0.15])
        if rss_severity is not None and rss_severity > 60:
            pk_obs[0] *= 0.5
            pk_obs[1:] *= 1.3
            pk_obs /= pk_obs.sum()
        if conflict is not None and conflict / 100 > 0.3:
            shift = min(conflict / 100 * 0.3, 0.2)
            pk_obs[0] = max(0.01, pk_obs[0] - shift)
            pk_obs[-1] += shift
            pk_obs /= pk_obs.sum()

        # India
        in_obs = np.array([0.4, 0.3, 0.2, 0.1])
        if terror:
            in_obs = np.array([0.1, 0.2, 0.5, 0.2])  # India retaliates post-attack
        if incidents is not None and incidents > INCIDENTS_MODIFIER:
            in_obs = np.array([0.2, 0.3, 0.3, 0.2])

        return {'pakistan': pk_obs, 'india': in_obs}

    def build_evidence(self, data: Dict) -> List[MassFunction]:
        """Evidence only from observed inputs (S3b). Before this audit, the nuclear-posture and diplomatic sources
        produced a status quo mass at every run from constants (False), and the press source never had a feed."""
        evidence = []
        r = SOURCE_RELIABILITY

        # 1. Press (Kashmir / LoC detector)
        if self.observed(data, 'rss_kashmir_severity'):
            rss_score = data['rss_kashmir_severity']
            if rss_score > 70:
                m = {ESC: 0.5, frozenset(['escalation', 'status_quo']): 0.2}
            elif rss_score > 40:
                m = {ESC: 0.25, SQ: 0.3}
            else:
                m = {SQ: 0.3, DE: 0.15}
            evidence.append(self.mass(m, r['rss_intel']))

        # 2. Armed incidents in Kashmir (ACLED/UCDP, 7 days; capped list: only a positive count is evidence)
        if self.observed(data, 'kashmir_incidents_7d'):
            n = data['kashmir_incidents_7d']
            if n >= INCIDENTS_HIGH:
                m = {ESC: 0.6, SQ: 0.1}
            elif n >= INCIDENTS_MEDIUM:
                m = {ESC: 0.3, SQ: 0.3}
            else:
                m = {SQ: 0.4, ESC: 0.1}
            evidence.append(self.mass(m, r['military_osint']))

        # 3. Diplomatic signals: mediation under way, or a terror attack
        if self.observed(data, 'mediation_active', 'terror_attack_recent'):
            if data.get('mediation_active'):
                m = {DE: 0.4, SQ: 0.3}
            elif data.get('terror_attack_recent'):
                m = {ESC: 0.5, frozenset(['escalation', 'status_quo']): 0.2}
            else:
                m = {SQ: 0.4}
            evidence.append(self.mass(m, r['diplomatic_signals']))

        # 4. Nuclear posture: no source in the system (unknown) — kept for a future feed
        if self.observed(data, 'nuclear_posture_change'):
            m = {ESC: 0.6} if data['nuclear_posture_change'] else {SQ: 0.3, DE: 0.1}
            evidence.append(self.mass(m, r['nuclear_posture']))

        # 5. Conflict intelligence (ConflictDetector + GDELT)
        # Moindre engagement : une entrée absente prend son domaine (base.conflict_intel_mass), jamais 0
        conflict_mass = self.conflict_intel_mass(data, r['conflict_intel'])
        if conflict_mass is not None:
            evidence.append(conflict_mass)

        # 6. State measures against India or Pakistan (relations module)
        if self.observed(data, 'measures_against_in_30d', 'measures_against_pk_30d'):
            # Le pays le plus visé compte ; un pays non lu prend son domaine (moindre engagement), jamais 0
            m = self.state_measures_envelope(data, [
                ('measures_against_in_7d', 'measures_against_in_30d', 'eased_in_30d'),
                ('measures_against_pk_7d', 'measures_against_pk_30d', 'eased_pk_30d')], r['state_measures'])
            if m is not None:
                evidence.append(m)

        # 7. Defence-sector Facteur Z
        if self.observed(data, 'sector_dissonance'):
            evidence.append(self.media_dissonance_mass(data['sector_dissonance'], r['media_dissonance']))

        return self.ignorance_if_empty(evidence)

    def analyze(self, data: Optional[Dict] = None) -> ScenarioResult:
        if data is None:
            data = self._default_data()

        model = self.payoff_model(data)          # jeu ponctuel et jeu à intervalles (moindre engagement)
        A_pk, B_in = model.A, model.B
        nash_result = self.solver.nash(A_pk, B_in)

        evidence = self.build_evidence(data)
        escalation_hyp = frozenset(['escalation'])
        ds_metrics = self.ds_engine.evidence_to_confidence(evidence, escalation_hyp)

        # Minimax robuste sur la composante à somme nulle du jeu, (A − B) / 2 : son intervalle ne porte pas sur la valeur
        # de Nash (game_value), qui reste celle du jeu ponctuel. Il s'élargit des modificateurs dont la condition est
        # inconnue (jeu à intervalles), puis de l'ignorance des preuves.
        Z_lo, Z_hi = model.zero_sum_bounds()
        A_low, A_high, reg_metrics = self.ds_engine.regulate_interval_game(Z_lo, Z_hi, evidence, escalation_hyp)
        robust_result = self.solver.robust_minimax(A_low, A_high, alpha=0.5)

        coupling_result = self.coupling_engine.compute_coupling('PK', 'IN')

        deltas, observation, qre = self.delta_signals(nash_result, data, model)

        projections = self._build_projections(nash_result, robust_result, ds_metrics, deltas, data)

        eq_strategies = self.equilibrium_strategies(nash_result)

        coalition = self.alliance_graph.coalition_observation(*self.COALITION)

        return ScenarioResult(
            scenario_id='kashmir',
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
                'game': self.game_publication(A_pk, B_in, A_low, A_high, nash_result, model),
                'conditions': {
                    'kashmir_incidents_7d': data.get('kashmir_incidents_7d'),
                    'terror_attack': data.get('terror_attack_recent'),
                    'lac_tension': data.get('lac_tension'),
                    'mediation': data.get('mediation_active'),
                    'sector_dissonance': data.get('sector_dissonance'),
                    'sources_available': data.get('sources_available', []),
                },
                'data_quality': self.data_quality(data),
                'regulation_metrics': reg_metrics,
                'economic_coupling': {
                    'status': coupling_result.status,
                    'coupling_index': coupling_result.coupling_index,
                    'interpretation': coupling_result.interpretation,
                },
                'coalition': coalition,
            }
        )

    def _build_projections(self, nash, robust, ds_metrics, deltas, data):
        projections = [self.short_term_projection(
            ds_metrics, deltas.get('pakistan'),
            lambda d: (f"Pakistan deviates from Nash (delta={d:.2f}). "
                       "Possible infiltration escalation or internal political pressure."),
            escalation_text="Evidence supports escalation",
            stable_text="LoC stable",
        )]

        # Nuclear dimension
        # Seuil nucléaire : signal de posture, ou escalade lue sur le milieu de [Bel, Pl] hors ignorance dominante
        if data.get('nuclear_posture_change', False) or (
                not self.is_undetermined(ds_metrics) and self.escalation_midpoint(ds_metrics) > 0.7):
            med = {
                'horizon': '2-4 weeks',
                'signal': 'NUCLEAR_THRESHOLD',
                'interpretation': (
                    "Nuclear posture signals detected. Kashmir has the shortest "
                    "escalation ladder of all scenarios: border incident to nuclear "
                    "risk in hours. International mediation critical."
                ),
                'risk_level': 'critical',
            }
        elif data.get('terror_attack_recent', False):
            med = {
                'horizon': '2-4 weeks',
                'signal': 'RETALIATION_CYCLE',
                'interpretation': (
                    "Post-attack retaliation dynamics: India likely to conduct "
                    "surgical strikes (Balakot precedent 2019). Risk of escalation spiral."
                ),
                'risk_level': 'elevated',
            }
        else:
            # La posture nucléaire n'a aucune source dans le système (UNMEASURED_INPUTS) : son absence n'est pas un calme
            med = self.monitoring_projection(
                data, '2-4 weeks', ('nuclear_posture_change', 'terror_attack_recent'),
                "No immediate nuclear risk. Status quo likely to hold.",
                "Nuclear posture has no source in the system: the nuclear risk is not read.")
        projections.append(med)

        projections.append(self.confidence_projection(ds_metrics))
        return projections

    def _default_data(self):
        """No real-time feed: total ignorance, never invented constants (S3b)."""
        return {}
