"""
Generic parameterizable scenario for Game Theory.
Accepts configuration at init — no hardcoded actors or payoffs.
"""

import numpy as np
from datetime import datetime
from typing import Dict, List, Optional

from .base import ScenarioGame, Actor, ScenarioResult
from ..solver import GameSolver
from ..dempster_shafer import DSEngine


class GenericScenario(ScenarioGame):
    """
    A fully parameterizable 2-player game scenario.

    Config dict:
        scenario_id: str
        label: str
        row_actor: {id, name, strategies: [str]}
        col_actor: {id, name, strategies: [str]}
        payoff_A: [[float]]   # NxM row player payoffs
        payoff_B: [[float]]   # NxM col player payoffs
    """

    def __init__(self, config: dict):
        self.config = config
        self.solver = GameSolver()
        self.ds_engine = DSEngine()
        self.actors = self.define_actors()

    def define_actors(self) -> List[Actor]:
        ra = self.config['row_actor']
        ca = self.config['col_actor']
        return [
            Actor(id=ra['id'], name=ra['name'], strategies=ra['strategies']),
            Actor(id=ca['id'], name=ca['name'], strategies=ca['strategies']),
        ]

    def build_payoff_matrix(self, data: Dict) -> tuple:
        A = np.array(self.config['payoff_A'], dtype=float)
        B = np.array(self.config['payoff_B'], dtype=float)
        return A, B

    def observe_behavior(self, data: Dict) -> Dict[str, Optional[np.ndarray]]:
        """No live feed for a custom scenario: no observed behaviour (before 12/12/2026, a uniform strategy was
        presented as observed, which gave a meaningless delta)."""
        return {a.id: None for a in self.actors}

    def build_evidence(self, data: Dict) -> list:
        """No live feed: total ignorance (before 12/12/2026, constant masses 0.1 / 0.2 / 0.7 were published as belief
        and plausibility)."""
        return self.ignorance_if_empty([])

    def analyze(self, data: Optional[Dict] = None) -> ScenarioResult:
        data = data or {}

        # 1. Payoff matrices supplied by the author of the scenario
        A, B = self.build_payoff_matrix(data)

        # 2. Nash equilibrium (a solver failure is published as such: no uniform strategy, no 0.0 value)
        nash = self.solver.nash(A, B)

        # 3. Dempster-Shafer: no evidence, total ignorance
        evidence = self.build_evidence(data)
        esc_hyp = frozenset({'escalation'})
        ds_metrics = self.ds_engine.evidence_to_confidence(evidence, esc_hyp)

        # 4. Robust minimax on the zero-sum component (A - B) / 2, intervals widened by the ignorance (same pipeline as
        # the built-in scenarios; before 12/12/2026 a wrong call raised TypeError and (value - 1, value + 1) was
        # published instead)
        A_zs = (A - B) / 2
        A_low, A_high, reg_metrics = self.ds_engine.regulate_game(A_zs, evidence, esc_hyp)
        robust = self.solver.robust_minimax(A_low, A_high, alpha=0.5)

        # 5. Delta: no observed behaviour, so no delta
        deltas, observation, qre = self.delta_signals(nash, data)

        # 6. Projections
        projections = [{
            'horizon': 'N/A',
            'signal': 'CUSTOM',
            'risk_level': 'info',
            'interpretation': f'Scenario personnalise "{self.config.get("label", "?")}". '
                              f'Pas de flux de donnees en temps reel — analyse purement theorique '
                              f'basee sur les matrices de payoff fournies.',
        }, self.short_term_projection(
            ds_metrics, None, lambda d: '', escalation_text='', stable_text='', horizon='N/A',
        )]

        return ScenarioResult(
            scenario_id=self.config.get('scenario_id', 'generic'),
            actors=self.actors,
            game_value=nash.value,
            equilibrium_strategies=self.equilibrium_strategies(nash),
            delta_signals=deltas,
            ds_metrics=ds_metrics,
            projections=projections,
            metadata={
                'timestamp': datetime.utcnow().isoformat(),
                'robust_interval': robust.robust_interval,
                'robust_value': robust.value,
                'n_equilibria': nash.metadata.get('n_equilibria'),
                'equilibrium_error': nash.metadata.get('error'),
                'observed_behavior': observation,
                'qre': qre,
                'game': self.game_publication(A, B, A_low, A_high, nash),
                'regulation_metrics': reg_metrics,
                'data_quality': self.data_quality(data),
                'source': 'generic_scenario',
                'conditions': {},
            },
        )
