"""
Ormuz Strait Scenario — Game Theory Prototype
==============================================
Models the strategic interaction around the Strait of Hormuz.

Players:
- Iran (can threaten/close the strait)
- US/Coalition (can escort/deter/strike)

Strategies Iran:    [status_quo, harassment, partial_closure, full_closure]
Strategies US:      [patrol, escort_increase, show_of_force, preemptive_strike]

Payoffs are modeled as:
- Economic impact (oil flow disruption)
- Military cost/risk
- Political capital (domestic + international)
- Escalation risk

Data bridge reads (provenance of every input in data['_inputs'], S3b 15/10/2026):
- AIS transit volumes at Hormuz (lsi:transit:volumes)
- Press signals (lsi:rss:signals, passage « Ormuz »)
- LSI stress score (economic:logistics_stress:signals)
- Oil futures and VIX (yFinance cache)
- State measures against / eased for Iran (relations:summary:latest) → diplomatic tension
- Maritime incidents in the Gulf (sec:acled:recent)
- Energy-sector Facteur Z (investo:facteur_z), a sentiment gap rescaled by 20 (not a standard deviation)
- US carrier presence and naval build-up in the Gulf: press (2 articles in 7 days) corroborated by SDR radio
  persistence (3 days of military, marine or aviation anomalies out of 7) — S3b-bis
"""

import numpy as np
from datetime import datetime
from typing import Dict, List, Optional

from .base import ScenarioGame, Actor, ScenarioResult, PayoffModel, ESC, SQ, DE

from Flask.modules.game_theory.solver import GameSolver, GameResult
from Flask.modules.game_theory.dempster_shafer import DSEngine, MassFunction


# ─────────────────────────────────────────────────────────────────────────
# CONSTANTS
# ─────────────────────────────────────────────────────────────────────────

IRAN_STRATEGIES = ['status_quo', 'harassment', 'partial_closure', 'full_closure']
US_STRATEGIES = ['patrol', 'escort_increase', 'show_of_force', 'preemptive_strike']

# Nominal payoff matrix — Iran (row player)
# Values: composite utility [-100, +100] mixing economic/military/political
# Positive = good for Iran, Negative = bad for Iran
IRAN_PAYOFF_NOMINAL = np.array([
    #  US: patrol  escort   show_force  preemptive
    [    0,       -5,       -15,        -40],    # Iran: status_quo
    [   20,       10,        -5,        -60],    # Iran: harassment
    [   40,       25,        10,        -70],    # Iran: partial_closure
    [   30,       15,        -20,       -90],    # Iran: full_closure
], dtype=float)

# US payoff matrix (column player)
# Positive = good for US
US_PAYOFF_NOMINAL = np.array([
    #  US: patrol  escort   show_force  preemptive
    [    5,        0,       -10,        -50],    # Iran: status_quo
    [  -15,       -5,        5,         -30],    # Iran: harassment
    [  -40,      -25,       -5,         -20],    # Iran: partial_closure
    [  -60,      -45,      -20,          10],    # Iran: full_closure
], dtype=float)

# Payoff modifiers based on observable conditions
MODIFIERS = {
    'oil_price_high': {        # >$90/bbl — Iran gains leverage
        'iran': np.array([[0, 0, 0, 0], [5, 5, 5, 5], [10, 10, 10, 10], [15, 15, 15, 15]]),
        'us': np.array([[0, 0, 0, 0], [-5, -5, -5, -5], [-10, -10, -10, -10], [-15, -15, -15, -15]]),
    },
    'transit_decline': {       # AIS shows -20% traffic — partial closure already in effect
        'iran': np.array([[0, 0, 0, 0], [0, 0, 0, 0], [-10, -10, -10, -10], [-5, -5, -5, -5]]),
        'us': np.array([[0, 0, 0, 0], [0, 0, 0, 0], [5, 5, 5, 5], [5, 5, 5, 5]]),
    },
    'us_carrier_present': {    # CVN in Gulf — deters escalation
        'iran': np.array([[0, 0, -5, -10], [0, -5, -10, -15], [-5, -10, -15, -20], [-10, -15, -25, -30]]),
        'us': np.array([[0, 5, 5, 5], [0, 5, 10, 10], [0, 5, 10, 15], [0, 5, 15, 20]]),
    },
    'diplomatic_tension': {    # JCPOA dead, sanctions max — Iran has less to lose
        'iran': np.array([[5, 5, 5, 5], [10, 10, 10, 10], [10, 10, 10, 10], [5, 5, 5, 5]]),
        'us': np.array([[-5, -5, -5, -5], [-5, -5, -5, -5], [-5, -5, -5, -5], [-5, -5, -5, -5]]),
    },
    'conflict_high': {  # ConflictDetector/GDELT tension ≥50 in zone
        'iran': np.array([[0, 0, 0, 0], [8, 8, 8, 8], [12, 12, 12, 12], [10, 10, 10, 10]]),
        'us': np.array([[0, 0, 0, 0], [-5, -5, 0, 5], [-5, 0, 5, 10], [-5, 0, 10, 15]]),
    },
}

# DS Frame of discernment for Hormuz situation
FRAME_HORMUZ = frozenset(['escalation', 'status_quo', 'de_escalation'])

# Source reliability weights (0-1)
SOURCE_RELIABILITY = {
    'ais_transit': 0.85,      # direct physical observation
    'rss_intel': 0.60,        # news can be propaganda/delayed
    'commodity_markets': 0.75, # markets react fast but can overreact
    'lsi_composite': 0.70,    # our own computed index
    'military_osint': 0.50,   # open source, often incomplete
    'state_measures': 0.80,    # OFAC, Federal Register, EU, UK, Canada (relations module)
    'media_dissonance': 0.55,  # sector Facteur Z (Investo-Meter)
}


class OrmuzScenario(ScenarioGame):
    """
    Strait of Hormuz strategic game.

    Integrates real-time data from our infrastructure to:
    1. Adjust payoff matrices based on conditions
    2. Build DS evidence from multiple sources
    3. Compute Nash equilibrium with uncertainty regulation
    4. Compare predicted vs observed behavior → delta signal
    """

    # Joueurs et tiers de la coalition publiée à côté du jeu (coalition_observation)
    COALITION = ('IR', 'US', ['CN', 'RU', 'PK', 'IN', 'SA', 'QA', 'AE', 'IL', 'GB', 'FR', 'JP', 'YE', 'TR'])

    # Entrées de chaque source de preuve (S3b) et entrées sans source dans le système
    EVIDENCE_INPUTS = {
        'ais_transit': ('transit_delta_pct',),
        'rss_intel': ('rss_hormuz_severity',),
        'commodity_markets': ('oil_price_change_pct', 'vix'),
        'lsi_composite': ('lsi_score',),
        'conflict_intel': ('conflict_tension', 'gdelt_event_count'),
        'state_measures': ('measures_against_ir_30d',),
        'military_osint': ('incident_count',),
        'media_dissonance': ('sector_dissonance',),
        'naval_posture': ('naval_buildup',),
        'radio_ports': ('zone_disruption_hint',),
    }
    # Incidents ACLED/UCDP et indice radio + ports : seul le positif est une preuve
    POSITIVE_ONLY_SOURCES = ('military_osint', 'radio_ports')
    # Entrées lues par observe_behavior pour chaque acteur (vérification du 12/12/2026)
    OBSERVATION_INPUTS = {
        'iran': {'required': ('transit_delta_pct', 'rss_hormuz_severity', 'conflict_tension')},
        'us_coalition': {'required': ('carrier_present',), 'positive_only': ('incident_count',)},
    }
    # État calme de référence (convention publiée) : sert à estimer λ du QRE (base.qre_calibration)
    CALM_REFERENCE = {'transit_delta_pct': 0.0, 'rss_hormuz_severity': 10, 'conflict_tension': 5,
                      'carrier_present': False, 'oil_price': 70.0, 'diplomatic_score': 0.3, 'incident_count': 0}
    UNMEASURED_INPUTS = {}

    def __init__(self):
        self.solver = GameSolver()
        self.ds_engine = DSEngine()
        self.actors = self.define_actors()

        # Alliance graph for coalition modifiers
        from Flask.modules.game_theory.actors import AllianceGraph
        from Flask.modules.game_theory.economic_coupling import EconomicCouplingEngine
        self.alliance_graph = AllianceGraph()
        self.coupling_engine = EconomicCouplingEngine()

    def define_actors(self) -> List[Actor]:
        return [
            Actor(
                id='iran',
                name='Iran',
                strategies=IRAN_STRATEGIES,
                type='state',
                capabilities={
                    'naval_asymmetric': 0.7,   # fast boats, mines, missiles
                    'diplomatic_leverage': 0.5,
                    'economic_resilience': 0.3,
                    'escalation_tolerance': 0.6,
                }
            ),
            Actor(
                id='us_coalition',
                name='US/Coalition',
                strategies=US_STRATEGIES,
                type='coalition',
                capabilities={
                    'naval_conventional': 0.95,
                    'diplomatic_leverage': 0.7,
                    'economic_resilience': 0.8,
                    'escalation_tolerance': 0.4,
                }
            ),
        ]

    def build_payoff_matrix(self, data: Dict) -> tuple:
        """Jeu ponctuel : gains nominaux et modificateurs dont la condition est mesurée (postulat de départ)."""
        model = self.payoff_model(data)
        return model.A, model.B

    def payoff_model(self, data: Dict) -> PayoffModel:
        """
        Jeu ponctuel et jeu à intervalles (moindre engagement, base.py) : un modificateur dont la condition est
        inconnue n'élargit que les intervalles.

        Conditions : prix du pétrole > 90 $, transit d'Ormuz < −20 %, porte-avions américain attesté, tension
        diplomatique (mesures contre l'Iran) > 0,7, tension de conflit ≥ 50.
        """
        model = PayoffModel(IRAN_PAYOFF_NOMINAL, US_PAYOFF_NOMINAL)
        mods = (
            ('oil_price_high', self.tri(data, 'oil_price', lambda v: v > 90)),
            ('transit_decline', self.tri(data, 'transit_delta_pct', lambda v: v < -20)),
            ('us_carrier_present', self.tri(data, 'carrier_present')),
            ('diplomatic_tension', self.tri(data, 'diplomatic_score', lambda v: v > 0.7)),
            ('conflict_high', self.tri(data, 'conflict_tension', lambda v: v >= 50)),   # ConflictDetector + GDELT
        )
        for name, state in mods:
            model.apply(name, state, MODIFIERS[name]['iran'], MODIFIERS[name]['us'])

        # La coalition n'entre pas dans les gains (décision de l'auteur du 07/11/2026) : ajoutée uniformément à toutes
        # les stratégies, elle ne changeait aucun équilibre ; elle est publiée à part (coalition_observation).

        # Check for activated conditional rules (from data bridge)
        for trigger_id in data.get('active_triggers', []):
            self.alliance_graph.activate_rule(trigger_id)

        # S3b : l'ancien modificateur d'opinion (facteur_z:latest, variation en points) n'a jamais été alimenté (clé sans
        # écrivain) ; le Facteur Z sectoriel entre désormais comme preuve (dissonance médiatique : écart de sentiments
        # mis à l'échelle (÷ 20), pas un écart-type)

        # Economic coupling modifier
        # US-Iran already heavily decoupled = low escalation cost
        # But third parties (CN, IN, JP, KR) highly coupled to Gulf oil
        self.apply_coupling(model, 'IR', 'US')
        return model

    def observe_behavior(self, data: Dict) -> Dict[str, Optional[np.ndarray]]:
        """
        Infer observed strategies from real-world signals (fixed table: an estimate, not a measurement).

        AIS data → Iran's actual behavior:
        - Normal transit = status_quo
        - Minor incidents reported = harassment
        - Significant traffic decline = partial_closure
        - Near-zero traffic = full_closure

        Naval press (corroborated by SDR) → US posture:
        - No carrier attested = patrol
        - Carrier attested = show_of_force
        - Incidents reported (positive only) = escort / strike posture

        An absent input is never replaced: an actor whose inputs are not all observed is discarded by
        behavior_observation (OBSERVATION_INPUTS).
        """
        transit_delta = data.get('transit_delta_pct')
        rss_severity = data.get('rss_hormuz_severity')
        incidents = data.get('incident_count')          # liste plafonnée : seul un compte positif est une preuve
        conflict = data.get('conflict_tension')

        # Iran: mostly status quo when the observed inputs are calm
        iran_obs = np.array([0.6, 0.2, 0.15, 0.05])
        if transit_delta is not None and transit_delta < -5:
            iran_obs = np.array([0.3, 0.3, 0.3, 0.1])
        if transit_delta is not None and transit_delta < -20:
            iran_obs = np.array([0.1, 0.2, 0.5, 0.2])
        if transit_delta is not None and transit_delta < -50:
            iran_obs = np.array([0.0, 0.1, 0.3, 0.6])
        if rss_severity is not None and rss_severity > 50:
            iran_obs[0] *= 0.5
            iran_obs[1:] *= 1.3
            iran_obs /= iran_obs.sum()
        if conflict is not None and conflict / 100 > 0.3:
            shift = min(conflict / 100 * 0.3, 0.2)
            iran_obs[0] = max(0.01, iran_obs[0] - shift)
            iran_obs[-1] += shift
            iran_obs /= iran_obs.sum()

        # US coalition
        us_obs = np.array([0.4, 0.3, 0.2, 0.1])  # patrol-heavy when no carrier is attested
        if data.get('carrier_present'):
            us_obs = np.array([0.2, 0.3, 0.4, 0.1])
        if incidents is not None and incidents > 3:
            us_obs = np.array([0.1, 0.2, 0.5, 0.2])

        return {
            'iran': iran_obs,
            'us_coalition': us_obs,
        }

    def build_evidence(self, data: Dict) -> List[MassFunction]:
        """
        Build DS mass functions from intelligence sources.

        Each source provides evidence for {escalation, status_quo, de_escalation}. A source whose inputs are absent
        provides NO evidence (S3b): its absence raises the ignorance instead of posing as a calm status quo.
        """
        evidence = []
        r = SOURCE_RELIABILITY

        # 1. AIS transit
        if self.observed(data, 'transit_delta_pct'):
            transit_delta = data['transit_delta_pct']
            if transit_delta < -30:
                m = {ESC: 0.6, SQ: 0.1}
            elif transit_delta < -10:
                m = {ESC: 0.3, SQ: 0.3}
            elif transit_delta > 10:
                m = {DE: 0.3, SQ: 0.4}
            else:
                m = {SQ: 0.5}
            evidence.append(self.mass(m, r['ais_transit']))

        # 2. Press (passage « Ormuz » of the RSS bridge)
        if self.observed(data, 'rss_hormuz_severity'):
            rss_score = data['rss_hormuz_severity']
            if rss_score > 70:
                m = {ESC: 0.5, frozenset(['escalation', 'status_quo']): 0.2}
            elif rss_score > 40:
                m = {ESC: 0.3, SQ: 0.2}
            elif rss_score > 20:
                m = {SQ: 0.3, frozenset(['escalation', 'status_quo']): 0.2}
            else:
                m = {SQ: 0.3, DE: 0.1}
            evidence.append(self.mass(m, r['rss_intel']))

        # 3. Commodity markets (oil daily change, VIX) — only what is observed
        if self.observed(data, 'oil_price_change_pct', 'vix'):
            oil_change = data.get('oil_price_change_pct')
            vix = data.get('vix')
            oil_change = oil_change if oil_change is not None else 0.0
            vix = vix if vix is not None else 0.0
            if oil_change > 5 or vix > 35:
                m = {ESC: 0.5}
            elif oil_change > 2 or vix > 25:
                m = {ESC: 0.25, SQ: 0.25}
            else:
                m = {SQ: 0.3, DE: 0.1}
            evidence.append(self.mass(m, r['commodity_markets']))

        # 4. LSI composite
        if self.observed(data, 'lsi_score'):
            lsi_score = data['lsi_score']
            if lsi_score > 70:
                m = {ESC: 0.5, frozenset(['escalation', 'status_quo']): 0.3}
            elif lsi_score > 45:
                m = {ESC: 0.2, SQ: 0.3}
            else:
                m = {SQ: 0.4, DE: 0.1}
            evidence.append(self.mass(m, r['lsi_composite']))

        # 5. Conflict intelligence (ConflictDetector + GDELT)
        # Moindre engagement : une entrée absente prend son domaine (base.conflict_intel_mass), jamais 0
        conflict_mass = self.conflict_intel_mass(data, 0.7)
        if conflict_mass is not None:
            evidence.append(conflict_mass)

        # 6. State measures against Iran (relations module)
        if self.observed(data, 'measures_against_ir_30d'):
            m = self.state_measures_envelope(
                data, [('measures_against_ir_7d', 'measures_against_ir_30d', 'eased_ir_30d')], r['state_measures'])
            if m is not None:
                evidence.append(m)

        # 7. Maritime incidents in the Gulf (ACLED/UCDP; capped list: only a positive count is evidence)
        if self.observed(data, 'incident_count'):
            evidence.append(self.incidents_mass(data['incident_count'], r['military_osint']))

        # 8. Energy-sector Facteur Z (media dissonance: sentiment gap rescaled by 20, not a standard deviation)
        if self.observed(data, 'sector_dissonance'):
            evidence.append(self.media_dissonance_mass(data['sector_dissonance'], r['media_dissonance']))

        # 9. Naval posture in the Gulf (press, corroborated by SDR radio persistence) — S3b-bis
        if self.observed(data, 'naval_buildup'):
            evidence.append(self.naval_posture_mass(data['naval_buildup'], bool(data.get('naval_corroborated'))))

        # 10. Radio persistence and Gulf ports off their normal: possible disruption (weak, positive only)
        if data.get('zone_disruption_hint'):
            evidence.append(self.disruption_hint_mass())

        return self.ignorance_if_empty(evidence)

    def analyze(self, data: Optional[Dict] = None) -> ScenarioResult:
        """
        Full analysis pipeline:
        1. Build condition-adjusted payoff matrices
        2. Collect DS evidence from all sources
        3. Regulate payoffs with uncertainty intervals
        4. Solve: Nash equilibrium + Robust minimax
        5. Compare predicted vs observed → delta signal
        6. Project implications

        Args:
            data: real-time data dict (from data_bridge.py or manual)
                  If None, uses neutral defaults.
        """
        if data is None:
            data = self._default_data()

        # 1. Build payoff matrices
        model = self.payoff_model(data)          # jeu ponctuel et jeu à intervalles (moindre engagement)
        A_iran, B_us = model.A, model.B

        # 2. Nash equilibrium on nominal game
        nash_result = self.solver.nash(A_iran, B_us)

        # 3. DS evidence → confidence → interval regulation
        evidence = self.build_evidence(data)
        escalation_hyp = frozenset(['escalation'])
        ds_metrics = self.ds_engine.evidence_to_confidence(evidence, escalation_hyp)

        # 4. Robust minimax with DS-regulated intervals
        # Minimax robuste sur la composante à somme nulle du jeu, (A − B) / 2 : son intervalle ne porte pas sur la valeur
        # de Nash (game_value), qui reste celle du jeu ponctuel. Il s'élargit des modificateurs dont la condition est
        # inconnue (jeu à intervalles), puis de l'ignorance des preuves.
        Z_lo, Z_hi = model.zero_sum_bounds()
        A_low, A_high, reg_metrics = self.ds_engine.regulate_interval_game(Z_lo, Z_hi, evidence, escalation_hyp)
        robust_result = self.solver.robust_minimax(A_low, A_high, alpha=0.5)

        # 4b. Economic coupling analysis
        coupling_result = self.coupling_engine.compute_coupling('IR', 'US')

        deltas, observation, qre = self.delta_signals(nash_result, data, model)

        # 6. Build projections
        projections = self._build_projections(
            nash_result, robust_result, ds_metrics, deltas, data
        )

        eq_strategies = self.equilibrium_strategies(nash_result)

        return ScenarioResult(
            scenario_id='ormuz',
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
                'game': self.game_publication(A_iran, B_us, A_low, A_high, nash_result, model),
                'conditions': {
                    'oil_price': data.get('oil_price'),
                    'transit_delta': data.get('transit_delta_pct'),
                    'diplomatic_score': data.get('diplomatic_score'),
                    'incident_count': data.get('incident_count'),
                    'lsi_score': data.get('lsi_score'),
                    'sector_dissonance': data.get('sector_dissonance'),
                    'carrier_present': data.get('carrier_present'),
                    'naval_buildup': data.get('naval_buildup'),
                    'naval_corroborated': data.get('naval_corroborated'),
                    'sources_available': data.get('sources_available', []),
                },
                'data_quality': self.data_quality(data),
                'regulation_metrics': reg_metrics,
                'economic_coupling': {
                    'status': coupling_result.status,
                    'coupling_index': coupling_result.coupling_index,
                    'escalation_level': coupling_result.escalation_level,
                    'basic_needs_affected': coupling_result.basic_needs_affected,
                    'capital_flight': coupling_result.capital_flight_score,
                    'interpretation': coupling_result.interpretation,
                },
                'coalition': self.alliance_graph.coalition_observation(*self.COALITION),
            }
        )

    def _build_projections(self, nash: GameResult, robust: GameResult,
                           ds_metrics: Dict, deltas: Dict, data: Dict) -> List[Dict]:
        """Build strategic projections based on analysis."""
        projections = [self.short_term_projection(
            ds_metrics, deltas.get('iran'),
            lambda d: (f"Iran deviates from Nash equilibrium (delta={d:.2f}). "
                       "Possible surprise action or internal constraint not captured by model."),
            escalation_text="Combined evidence supports escalation; Nash equilibrium shifts toward aggressive strategies",
            stable_text="Low deviation; current equilibrium appears sustainable",
            escalation_threshold=0.6,
        )]

        # Projection 2: Medium-term (inertia-aware)
        transit_delta = data.get('transit_delta_pct')
        if transit_delta is not None and transit_delta < -15:
            med_term = {
                'horizon': '4-6 weeks',
                'signal': 'SUPPLY_IMPACT',
                'interpretation': (
                    f"Transit decline ({transit_delta:.1f}%) will propagate "
                    "to oil markets in ~45 days (Hormuz→Rotterdam transit time). "
                    "Economic impact date aligned with LSI inertia model."
                ),
                'risk_level': 'elevated',
            }
        else:
            med_term = self.monitoring_projection(
                data, '4-6 weeks', ('transit_delta_pct',),
                "Transit levels normal. No supply-side propagation expected.",
                "Hormuz transit not measured: no reading of the supply-side propagation.")
        projections.append(med_term)

        # Projection 3: Confidence assessment
        conflict = ds_metrics['conflict']
        projections.append(self.confidence_projection(
            ds_metrics, "Sources converge." if conflict < 0.2 else "Sources disagree: treat projections with caution."))

        return projections

    def _default_data(self) -> Dict:
        """No real-time feed: no evidence at all (total ignorance), never neutral-looking defaults (S3b)."""
        return {}
