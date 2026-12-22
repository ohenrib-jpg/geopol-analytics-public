"""
China Triple Leverage Scenario — Game Theory
=============================================
Models China's use of three state levers against the Western technology coalition:
critical minerals (rare earths, gallium, germanium, graphite), energy purchasing power,
and artificial intelligence (open models priced to undercut). The administrator counts AI
as both a state lever and a strategic weapon (10/10/2026).

Players:
- China (row):            [status_quo, targeted_controls, double_lever, triple_lever]
- Tech coalition (col):   [engagement, chip_controls, broad_decoupling, allied_reshoring]
  (United States, European Union, Japan, Netherlands)

Before this module, both Trade-Bot engines read game_theory:china_triple_leverage:latest,
but no scenario produced it: the game-theory contribution of the Nasdaq, Nvidia, TSMC,
rare earths, lithium, copper or uranium on this theme was always empty (audit 10/10/2026).

Data bridge reads (all already produced by the system):
- Measures against / by China, easings, bilateral shifts (relations:summary:latest)
- Structural concentration of China-dominated materials (flux:hhi_temporal:*) — annual
  series, weak evidence of leverage CAPACITY, not of intent
- Markets: rare-earth miners against semiconductors (REMX, MP vs SOXX, NVDA), Brent, VIX
- Taiwan scenario escalation belief (shared actor, shared semiconductor exposure)
- Sector media dissonance (investo:facteur_z: rare, semi, energy)
Chinese crude imports are not measured by the system: the energy lever stays in the
Dempster-Shafer ignorance, with Brent's move as a weak hint only.

Payoffs are hand-set like the four other scenarios: stakes are more diffuse than a strait
blockade but more durable (a supply diversification, once started, does not reverse).
"""

import numpy as np
from datetime import datetime
from typing import Dict, List, Optional

from .base import ScenarioGame, Actor, ScenarioResult, PayoffModel, any3

from Flask.modules.game_theory.solver import GameSolver
from Flask.modules.game_theory.dempster_shafer import DSEngine, MassFunction


# -----------------------------------------------------------------------
# CONSTANTS
# -----------------------------------------------------------------------

CN_STRATEGIES = ['status_quo', 'targeted_controls', 'double_lever', 'triple_lever']
WEST_STRATEGIES = ['engagement', 'chip_controls', 'broad_decoupling', 'allied_reshoring']

# China payoff matrix (row player)
CN_PAYOFF_NOMINAL = np.array([
    #  W: engagement  chip_controls  decoupling  reshoring
    [     10,          -5,           -15,        -10],    # CN: status_quo
    [     15,           5,            -5,         -8],    # CN: targeted_controls (mineral licences)
    [     20,          10,             0,         -5],    # CN: double_lever (minerals + AI price war)
    [     15,           5,           -10,        -20],    # CN: triple_lever (embargo + energy + AI)
], dtype=float)

# Tech coalition payoff matrix (column player)
WEST_PAYOFF_NOMINAL = np.array([
    #  W: engagement  chip_controls  decoupling  reshoring
    [     10,           5,           -10,         -5],    # CN: status_quo
    [    -10,           0,           -10,          5],    # CN: targeted_controls
    [    -20,         -10,           -12,          0],    # CN: double_lever
    [    -35,         -25,           -20,        -10],    # CN: triple_lever
], dtype=float)

LEVER_ROWS = np.array([0.0, 1.0, 1.0, 1.0])[:, None]       # rows where a lever is used

MODIFIERS = {
    'mineral_dominance': {      # China's structural share of critical materials is high
        'cn': np.array([[0, 0, 0, 0], [4, 4, 4, 4], [6, 6, 6, 6], [8, 8, 8, 8]]),
        'west': np.array([[0, 0, 0, 0], [-5, -5, 0, 0], [-5, -5, 0, 0], [-5, -5, 0, 0]]),
    },
    'western_pressure': {       # many measures against China: retaliation incentive
        'cn': np.array([[-5, -5, -5, -5], [5, 5, 5, 5], [5, 5, 5, 5], [5, 5, 5, 5]]),
        'west': np.array([[0, 0, 3, 3], [0, 0, 3, 3], [0, 0, 3, 3], [0, 0, 3, 3]]),
    },
    'chinese_retaliation': {    # China already takes measures: reshoring pays, engagement does not
        'cn': np.zeros((4, 4)),
        'west': np.array([[-8, 0, 0, 8], [-8, 0, 0, 8], [-8, 0, 0, 8], [-8, 0, 0, 8]]),
    },
    'taiwan_coupling': {        # Taiwan escalation: levers bundled with military pressure
        'cn': np.array([[0, 0, 0, 0], [0, 0, 0, 0], [3, 3, 3, 3], [5, 5, 5, 5]]),
        'west': np.array([[0, 0, 5, 0], [0, 0, 5, 0], [0, 0, 5, 0], [0, 0, 5, 0]]),
    },
    'ai_price_war': {           # semiconductors fall while rare-earth miners rise
        'cn': np.array([[0, 0, 0, 0], [0, 0, 0, 0], [5, 5, 5, 5], [5, 5, 5, 5]]),
        'west': np.array([[0, 0, 0, 0], [-5, 0, 0, 0], [-5, 0, 0, 0], [-5, 0, 0, 0]]),
    },
}

FRAME_CN_LEVERAGE = frozenset(['escalation', 'status_quo', 'de_escalation'])

SOURCE_RELIABILITY = {
    'state_measures': 0.80,      # OFAC, Federal Register, EU, UK, Canada (relations module)
    'market_divergence': 0.70,
    'mineral_concentration': 0.50,  # annual series: capacity, not intent
    'taiwan_coupling': 0.70,
    'media_dissonance': 0.55,
    'energy_hint': 0.40,
}

THRESHOLDS = {
    'hhi_dominance': 0.5,
    'measures_against_7d': 3,
    'measures_against_30d': 10,
    'measures_by_30d': 3,
    'taiwan_belief': 0.3,
    'divergence_pct': 3.0,
}


class ChinaTripleLeverageScenario(ScenarioGame):
    """China's critical minerals / energy / AI levers against the Western tech coalition."""

    # Joueurs et tiers de la coalition publiée à côté du jeu (coalition_observation)
    COALITION = ('CN', 'US', ['JP', 'NL', 'DE', 'FR', 'GB', 'KR', 'AU', 'RU', 'IN'])

    EVIDENCE_INPUTS = {
        'state_measures': ('relations_available',),
        'market_divergence': ('minerals_vs_semis_pct',),
        'mineral_concentration': ('hhi_critical',),
        'taiwan_coupling': ('taiwan_escalation_belief',),
        'media_dissonance': ('sector_dissonance',),
        'energy_hint': ('brent_change_pct',),
    }
    # Entrées lues par observe_behavior pour chaque acteur (vérification du 12/12/2026)
    OBSERVATION_INPUTS = {
        'china': {'required': ('measures_by_cn_30d', 'minerals_vs_semis_pct')},
        'tech_coalition': {'required': ('measures_against_cn_7d', 'measures_against_cn_30d')},
    }
    # État calme de référence (convention publiée) : sert à estimer λ du QRE (base.qre_calibration)
    CALM_REFERENCE = {'measures_by_cn_30d': 0, 'minerals_vs_semis_pct': 0.0, 'measures_against_cn_7d': 0,
                      'measures_against_cn_30d': 0, 'hhi_critical': 0.4, 'taiwan_escalation_belief': 0.1}
    UNMEASURED_INPUTS = {'chinese_crude_imports': "importations chinoises de brut (levier énergétique)"}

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
                    'mineral_leverage': 0.9,
                    'energy_purchasing_power': 0.7,
                    'ai_open_models': 0.7,
                    'economic_leverage': 0.8,
                    'escalation_tolerance': 0.5,
                }
            ),
            Actor(
                id='tech_coalition',
                name='US/EU/Japan/Netherlands',
                strategies=WEST_STRATEGIES,
                type='coalition',
                capabilities={
                    'chip_technology': 0.9,
                    'export_controls': 0.85,
                    'reshoring_capacity': 0.5,
                    'economic_leverage': 0.8,
                    'escalation_tolerance': 0.45,
                }
            ),
        ]

    # ── Payoffs ──────────────────────────────────────────────────────────

    def modifier_states(self, data: Dict) -> Dict[str, Optional[bool]]:
        """État de chaque modificateur : vrai, faux ou inconnu (entrée absente ; logique de Kleene pour le « ou »)."""
        t = THRESHOLDS
        return {
            'mineral_dominance': self.tri(data, 'hhi_critical', lambda v: v >= t['hhi_dominance']),
            'western_pressure': any3(self.tri(data, 'measures_against_cn_7d', lambda v: v >= t['measures_against_7d']),
                                     self.tri(data, 'measures_against_cn_30d',
                                              lambda v: v >= t['measures_against_30d'])),
            'chinese_retaliation': self.tri(data, 'measures_by_cn_30d', lambda v: v >= t['measures_by_30d']),
            'taiwan_coupling': self.tri(data, 'taiwan_escalation_belief', lambda v: v >= t['taiwan_belief']),
            'ai_price_war': self.tri(data, 'minerals_vs_semis_pct', lambda v: v >= t['divergence_pct']),
        }

    def active_modifiers(self, data: Dict) -> List[str]:
        """Modificateurs dont la condition est mesurée et vraie."""
        return [name for name, state in self.modifier_states(data).items() if state is True]

    def build_payoff_matrix(self, data: Dict) -> tuple:
        """Jeu ponctuel : gains nominaux et modificateurs dont la condition est mesurée (postulat de départ)."""
        model = self.payoff_model(data)
        return model.A, model.B

    def payoff_model(self, data: Dict) -> PayoffModel:
        """Jeu ponctuel et jeu à intervalles : un modificateur dont la condition est inconnue n'élargit que les
        intervalles (moindre engagement, base.py)."""
        model = PayoffModel(CN_PAYOFF_NOMINAL, WEST_PAYOFF_NOMINAL)
        for name, state in self.modifier_states(data).items():
            model.apply(name, state, MODIFIERS[name]['cn'], MODIFIERS[name]['west'])

        # La coalition n'entre pas dans les gains (décision de l'auteur du 07/11/2026) : ajoutée uniformément à toutes
        # les stratégies, elle ne changeait aucun équilibre ; elle est publiée à part (coalition_observation).

        self.apply_coupling(model, 'CN', 'US')
        return model

    # ── Observed behaviour ───────────────────────────────────────────────

    def observe_behavior(self, data: Dict) -> Dict[str, Optional[np.ndarray]]:
        """Estimated mixed strategies (fixed table). An absent input is never replaced: an actor whose inputs are
        not all observed is discarded by behavior_observation (OBSERVATION_INPUTS)."""
        by_cn = data.get('measures_by_cn_30d')
        cn_obs = np.array([0.55, 0.30, 0.10, 0.05])
        if by_cn is not None and by_cn >= 1:
            cn_obs = np.array([0.35, 0.40, 0.15, 0.10])
        if by_cn is not None and by_cn >= THRESHOLDS['measures_by_30d']:
            cn_obs = np.array([0.20, 0.40, 0.25, 0.15])
        divergence = data.get('minerals_vs_semis_pct')
        if divergence is not None and divergence >= THRESHOLDS['divergence_pct']:
            shift = min(0.15, cn_obs[0])
            cn_obs[0] -= shift
            cn_obs[2] += shift

        against_7d = data.get('measures_against_cn_7d')
        against_30d = data.get('measures_against_cn_30d')
        west_obs = np.array([0.35, 0.35, 0.15, 0.15])
        if against_30d is not None and against_30d >= THRESHOLDS['measures_against_30d']:
            west_obs = np.array([0.15, 0.35, 0.30, 0.20])
        if against_7d is not None and against_7d >= THRESHOLDS['measures_against_7d']:
            west_obs = np.array([0.10, 0.35, 0.35, 0.20])
        return {'china': cn_obs / cn_obs.sum(), 'tech_coalition': west_obs / west_obs.sum()}

    # ── Evidence (Dempster-Shafer) ───────────────────────────────────────

    def _mass(self, masses: Dict, reliability: float) -> MassFunction:
        frame = FRAME_CN_LEVERAGE
        masses = dict(masses)
        masses[frame] = max(0.0, 1.0 - sum(v for k, v in masses.items() if k != frame))
        return self.ds_engine.discount(self.ds_engine.create_mass(frame, masses), reliability)

    def build_evidence(self, data: Dict) -> List[MassFunction]:
        esc, sq = frozenset(['escalation']), frozenset(['status_quo'])
        evidence = []

        # 1. Measures against China (relations module: OFAC, Federal Register, EU, UK, Canada)
        # Moindre engagement : une entrée absente prend son domaine (enveloppe des masses, base.py), jamais 0
        if data.get('relations_available'):
            m = self.state_measures_envelope(
                data, [('measures_against_cn_7d', 'measures_against_cn_30d', 'eased_cn_30d')],
                SOURCE_RELIABILITY['state_measures'])
            if m is not None:
                evidence.append(m)

            # 2. Measures taken BY China
            def by_china(by30):
                if by30 >= THRESHOLDS['measures_by_30d']:
                    return {esc: 0.45}
                if by30 >= 1:
                    return {esc: 0.25, sq: 0.25}
                return {sq: 0.35}
            m = self.envelope_mass(by_china, SOURCE_RELIABILITY['state_measures'],
                                   {'by30': self.candidates(data, 'measures_by_cn_30d', (0, 1, 3))})
            if m is not None:
                evidence.append(m)

        # 3. Markets: rare-earth miners against semiconductors
        divergence = data.get('minerals_vs_semis_pct')
        if divergence is not None:
            if divergence >= 5:
                m = {esc: 0.45}
            elif divergence >= 2:
                m = {esc: 0.25, sq: 0.25}
            elif divergence <= -2:
                m = {sq: 0.35}
            else:
                m = {sq: 0.2}
            evidence.append(self._mass(m, SOURCE_RELIABILITY['market_divergence']))

        # 4. Structural concentration (capacity, not intent: weak)
        hhi = data.get('hhi_critical')
        if hhi is not None:
            m = {esc: 0.2} if hhi >= 0.6 else {sq: 0.15}
            evidence.append(self._mass(m, SOURCE_RELIABILITY['mineral_concentration']))

        # 5. Taiwan coupling
        belief = data.get('taiwan_escalation_belief')
        if belief is not None:
            e = min(0.4, float(belief) * 0.8)
            evidence.append(self._mass({esc: e, sq: max(0.05, 0.3 - e)}, SOURCE_RELIABILITY['taiwan_coupling']))

        # 6. Media dissonance on rare earths, semiconductors, energy
        dissonance = data.get('sector_dissonance')
        if dissonance is not None:
            if dissonance >= 2:
                m = {esc: 0.3}
            elif dissonance >= 1:
                m = {esc: 0.15, sq: 0.15}
            else:
                m = {sq: 0.2}
            evidence.append(self._mass(m, SOURCE_RELIABILITY['media_dissonance']))

        # 7. Energy lever: not measured (Chinese crude imports); Brent's move as a weak hint only
        brent = data.get('brent_change_pct')
        if brent is not None and brent >= 3:
            evidence.append(self._mass({esc: 0.15}, SOURCE_RELIABILITY['energy_hint']))

        if not evidence:            # nothing observed: total ignorance, never an invented status quo
            evidence.append(self.ds_engine.create_mass(FRAME_CN_LEVERAGE, {FRAME_CN_LEVERAGE: 1.0}))
        return evidence

    # ── Analysis ─────────────────────────────────────────────────────────

    def analyze(self, data: Optional[Dict] = None) -> ScenarioResult:
        if data is None:
            data = self._default_data()

        model = self.payoff_model(data)          # jeu ponctuel et jeu à intervalles (moindre engagement)
        A_cn, B_w = model.A, model.B
        nash_result = self.solver.nash(A_cn, B_w)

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

        projections = self._build_projections(ds_metrics, deltas, data)

        eq_strategies = self.equilibrium_strategies(nash_result)

        return ScenarioResult(
            scenario_id='china_triple_leverage',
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
                'game': self.game_publication(A_cn, B_w, A_low, A_high, nash_result, model),
                'conditions': {
                    'measures_against_cn_7d': data.get('measures_against_cn_7d'),
                    'measures_against_cn_30d': data.get('measures_against_cn_30d'),
                    'measures_by_cn_30d': data.get('measures_by_cn_30d'),
                    'hhi_critical': data.get('hhi_critical'),
                    'minerals_vs_semis_pct': data.get('minerals_vs_semis_pct'),
                    'taiwan_escalation_belief': data.get('taiwan_escalation_belief'),
                    'sector_dissonance': data.get('sector_dissonance'),
                    'brent_change_pct': data.get('brent_change_pct'),
                    'active_modifiers': self.active_modifiers(data),
                    'sources_available': data.get('sources_available', []),
                },
                'regulation_metrics': reg_metrics,
                'economic_coupling': {
                    'status': coupling_result.status,
                    'coupling_index': coupling_result.coupling_index,
                    'escalation_level': coupling_result.escalation_level,
                    'interpretation': coupling_result.interpretation,
                },
                'data_quality': self.data_quality(data),
                'coalition': self.alliance_graph.coalition_observation(*self.COALITION),
            }
        )

    def _build_projections(self, ds_metrics, deltas, data):
        projections = [self.short_term_projection(
            ds_metrics, deltas.get('china'),
            lambda d: (f"China deviates from Nash (delta={d:.2f}): levers used beyond what the payoffs "
                       "justify, or held back for a negotiation."),
            escalation_text="Evidence supports a wider use of the levers",
            stable_text="Targeted licences rather than embargo",
            horizon='2-6 weeks',
        )]

        if 'mineral_dominance' in self.active_modifiers(data) and \
                (data.get('measures_by_cn_30d') is not None and data['measures_by_cn_30d'] >= THRESHOLDS['measures_by_30d']):
            med = {
                'horizon': '3-9 months',
                'signal': 'SUPPLY_CHAIN_RISK',
                'interpretation': (
                    "Export controls on rare earths, gallium and germanium would reach chips, electric "
                    "vehicles and defence within 3 to 9 months; allied reshoring takes years."
                ),
                'risk_level': 'high',
            }
        else:
            med = self.monitoring_projection(
                data, '3-9 months', ('measures_by_cn_30d', 'hhi_critical'),
                "Leverage capacity intact, not in use at scale.",
                "Measures taken by China or critical-material concentration not measured: no reading.")
        projections.append(med)

        projections.append(self.confidence_projection(ds_metrics, 'Energy lever unmeasured (Chinese crude imports).'))
        return projections

    def _default_data(self):
        return {'sources_available': []}
