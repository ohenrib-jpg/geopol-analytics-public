"""
Strategic Projector — Top-level orchestrator.
=============================================
Combines solver + DS engine + data bridge + scenarios into a single
callable interface for the rest of the application.

Used by:
- Celery tasks (periodic strategic assessment)
- API routes (on-demand analysis)
- Oracle (enriches geopolitical context)
- Data snapshot (LLM prompt material)
"""

from typing import Dict, Optional, List
from datetime import datetime

from .solver import GameSolver
from .dempster_shafer import DSEngine
from .data_bridge import GameDataBridge
from .scenarios.ormuz import OrmuzScenario
from .scenarios.red_sea import RedSeaScenario
from .scenarios.taiwan import TaiwanScenario
from .scenarios.kashmir import KashmirScenario
from .scenarios.china_leverage import ChinaTripleLeverageScenario
from .scenarios.base import ScenarioResult


# Scenario registry: id -> (class, label, actors_key_row, actors_key_col)
# Custom scenarios are appended dynamically by CustomScenarioManager.register_all()
SCENARIO_REGISTRY = {
    'ormuz': {
        'class': OrmuzScenario,
        'label': 'Strait of Hormuz',
        'row_actor': 'iran',
        'col_actor': 'us_coalition',
        'data_collector': 'collect_ormuz_data',
    },
    'red_sea': {
        'class': RedSeaScenario,
        'label': 'Red Sea / Houthis',
        'row_actor': 'houthis',
        'col_actor': 'us_coalition',
        'data_collector': 'collect_red_sea_data',
    },
    'taiwan': {
        'class': TaiwanScenario,
        'label': 'Taiwan Strait',
        'row_actor': 'china',
        'col_actor': 'us_taiwan',
        'data_collector': 'collect_taiwan_data',
    },
    'kashmir': {
        'class': KashmirScenario,
        'label': 'Kashmir / India-Pakistan',
        'row_actor': 'pakistan',
        'col_actor': 'india',
        'data_collector': 'collect_kashmir_data',
    },
    # Lu par les deux moteurs du Trade-Bot depuis leur creation, jamais produit avant le 10/10/2026
    'china_triple_leverage': {
        'class': ChinaTripleLeverageScenario,
        'label': 'China triple leverage (minerals, energy, AI)',
        'row_actor': 'china',
        'col_actor': 'tech_coalition',
        'data_collector': 'collect_china_leverage_data',
    },
}

# Register custom (user-created) scenarios at import time
try:
    from .custom_scenarios import CustomScenarioManager
    CustomScenarioManager.register_all()
except Exception:
    pass  # Graceful: no custom scenarios if file missing or error


def _dominant(pair):
    """{'action', 'probability'} de la stratégie la plus probable à l'équilibre principal, ou None."""
    action, prob = pair
    if action is None:
        return None
    return {'action': action, 'probability': round(prob, 3)}


class StrategicProjector:
    """
    Main entry point for game theory analysis.

    Usage:
        projector = StrategicProjector()

        # Single scenario
        result = projector.analyze('ormuz')

        # All scenarios
        results = projector.analyze_all()

        # Summary for LLM/Oracle
        summary = projector.get_summary('ormuz')
        all_summaries = projector.get_all_summaries()
    """

    def __init__(self):
        self.solver = GameSolver()
        self.ds_engine = DSEngine()
        self.data_bridge = GameDataBridge()

        # Lazy-init scenarios
        self._scenarios = {}
        self._results: Dict[str, ScenarioResult] = {}
        self._analysis_times: Dict[str, datetime] = {}

    def _get_scenario(self, scenario_id: str):
        """Lazy-load scenario instance."""
        if scenario_id not in self._scenarios:
            reg = SCENARIO_REGISTRY.get(scenario_id)
            if not reg:
                raise ValueError(f"Unknown scenario: {scenario_id}")
            # Generic scenarios need config passed to constructor
            if 'config' in reg:
                self._scenarios[scenario_id] = reg['class'](reg['config'])
            else:
                self._scenarios[scenario_id] = reg['class']()
        return self._scenarios[scenario_id]

    def analyze(self, scenario_id: str, data: Optional[Dict] = None) -> ScenarioResult:
        """
        Run analysis for a single scenario.

        Args:
            scenario_id: one of 'ormuz', 'red_sea', 'taiwan', 'kashmir', 'china_triple_leverage'
            data: optional override data. If None, pulls from live Redis caches.
        """
        reg = SCENARIO_REGISTRY.get(scenario_id)
        if not reg:
            # Scénario créé depuis un autre processus (worker gunicorn, Celery)
            from .custom_scenarios import CustomScenarioManager
            CustomScenarioManager.sync_registry()
            reg = SCENARIO_REGISTRY.get(scenario_id)
        if not reg:
            raise ValueError(f"Unknown scenario: {scenario_id}")

        scenario = self._get_scenario(scenario_id)

        if data is None:
            collector = getattr(self.data_bridge, reg['data_collector'], None)
            if collector:
                data = collector()

        result = scenario.analyze(data)
        self._results[scenario_id] = result
        self._analysis_times[scenario_id] = datetime.utcnow()
        return result

    # Backward-compatible method
    def analyze_ormuz(self, data: Optional[Dict] = None) -> ScenarioResult:
        return self.analyze('ormuz', data)

    def analyze_all(self) -> Dict[str, ScenarioResult]:
        """Run all scenarios and return results."""
        results = {}
        for sid in SCENARIO_REGISTRY:
            try:
                results[sid] = self.analyze(sid)
            except Exception as e:
                import logging
                logging.getLogger(__name__).error(f"[GAME_THEORY] Scenario {sid} failed: {e}")
        return results

    def get_summary(self, scenario_id: str = 'ormuz') -> Dict:
        """
        Get a concise summary for a scenario.
        Runs fresh analysis if none cached.
        """
        if scenario_id not in self._results:
            self.analyze(scenario_id)

        r = self._results[scenario_id]
        reg = SCENARIO_REGISTRY[scenario_id]
        meta = r.metadata
        quality = meta.get('data_quality') or {}

        # Dominant strategies (generic for any scenario)
        row_actor = reg['row_actor']
        col_actor = reg['col_actor']

        row_strats = r.equilibrium_strategies.get(row_actor, {})
        col_strats = r.equilibrium_strategies.get(col_actor, {})

        # Aucune stratégie dominante inventée quand le solveur n'a trouvé aucun équilibre
        row_dominant = max(row_strats.items(), key=lambda x: x[1]) if row_strats else (None, None)
        col_dominant = max(col_strats.items(), key=lambda x: x[1]) if col_strats else (None, None)

        # Risk level : le pire niveau lu. Une projection « undetermined » (ignorance dominante, entrée non mesurée) n'en
        # porte aucun ; sans aucun niveau lu, le risque global est « undetermined », jamais « low » (avant le
        # 12/12/2026, un scénario sans aucune donnée publiait « low » ou « high »).
        risk_levels = [p['risk_level'] for p in r.projections
                       if p['risk_level'] not in ('info', 'undetermined')]
        overall_risk = next((lvl for lvl in ('critical', 'high', 'elevated', 'moderate', 'low') if lvl in risk_levels),
                            'undetermined')

        return {
            'scenario': scenario_id,
            'label': reg['label'],
            'timestamp': meta.get('timestamp', ''),
            'game_value': r.game_value,
            'row_actor': row_actor,
            'col_actor': col_actor,
            # Distribution complète de l'équilibre (panneau « Équilibre de Nash »)
            'equilibrium_strategies': {
                actor: ({s: round(float(p), 4) for s, p in strats.items()} if strats else None)
                for actor, strats in r.equilibrium_strategies.items()
            },
            'n_equilibria': meta.get('n_equilibria'),
            'equilibrium_error': meta.get('equilibrium_error'),
            # Comportement observé de chaque acteur (stratégie estimée, ou absente avec ses entrées manquantes)
            'observed_behavior': meta.get('observed_behavior', {}),
            'row_dominant_strategy': _dominant(row_dominant),
            'col_dominant_strategy': _dominant(col_dominant),
            # Backward-compatible aliases for ormuz
            'iran_dominant_strategy': _dominant(row_dominant) if scenario_id == 'ormuz' else None,
            'us_dominant_strategy': _dominant(col_dominant) if scenario_id == 'ormuz' else None,
            # Delta publié = écart certain (borne basse) ; intervalle [Δmin ; Δmax] sur les entrées manquantes
            'delta_signals': r.delta_signals,
            'delta_intervals': {a: (i or {}).get('delta_interval')
                                for a, i in (meta.get('observed_behavior') or {}).items()},
            # Prédiction du Delta : QRE au λ estimé sur le calme (indice de rationalité) et verdict de calibration
            'qre': meta.get('qre'),
            'ds_confidence': r.ds_metrics.get('confidence'),
            'ds_ignorance': r.ds_metrics.get('ignorance'),
            'escalation_belief': r.ds_metrics.get('belief'),
            'escalation_plausibility': r.ds_metrics.get('plausibility'),
            # Intervalle [pessimiste, optimiste] du minimax robuste sur la composante à somme nulle (A − B) / 2 du jeu :
            # il n'encadre pas game_value (valeur de Nash pour l'acteur en ligne). None en cas d'échec du solveur.
            'robust_interval': meta.get('robust_interval'),
            'robust_value': meta.get('robust_value'),
            'robust_alpha': 0.5,
            # Le jeu calculé : matrices courantes, équilibres trouvés, intervalles, sensibilité à alpha (lot 2)
            'game': meta.get('game'),
            'overall_risk': overall_risk,
            'projections': r.projections,
            'data_sources': meta.get('conditions', {}),
            # S3b : provenance des preuves — part des sources observées (mesurée 1, reportée 0,5), sources absentes,
            # entrées sans aucune source, et statut de chaque entrée. Le Trade-Bot affaiblit le scénario d'autant.
            'data_coverage': quality.get('data_coverage'),
            'missing_sources': quality.get('missing_sources', []),
            'unmeasured_inputs': quality.get('unmeasured_inputs', {}),
            'evidence_status': quality.get('evidence_status', {}),
            'input_provenance': quality.get('inputs', {}),
        }

    def get_all_summaries(self) -> Dict[str, Dict]:
        """Get summaries for all scenarios (cached or freshly computed)."""
        summaries = {}
        for sid in SCENARIO_REGISTRY:
            try:
                summaries[sid] = self.get_summary(sid)
            except Exception:
                pass
        return summaries

    def get_llm_context(self, scenario_id: str = None) -> str:
        """
        Format analysis as natural language for LLM consumption.
        If scenario_id is None, formats all available scenarios.
        """
        if scenario_id:
            return self._format_llm_single(scenario_id)

        # All scenarios
        lines = []
        for sid in SCENARIO_REGISTRY:
            if sid in self._results:
                lines.append(self._format_llm_single(sid))
        return ' || '.join(lines) if lines else self._format_llm_single('ormuz')

    def _format_llm_single(self, scenario_id: str) -> str:
        summary = self.get_summary(scenario_id)
        reg = SCENARIO_REGISTRY[scenario_id]

        def _strat(actor, dom):
            return f"{actor}>{dom['action']} ({dom['probability']:.0%})" if dom else f"{actor}>no equilibrium"

        lines = []
        lines.append(
            f"[GAME THEORY -- {reg['label']}] Risk={summary['overall_risk'].upper()}"
        )
        lines.append(
            f"Nash eq: {_strat(reg['row_actor'], summary['row_dominant_strategy'])}, "
            f"{_strat(reg['col_actor'], summary['col_dominant_strategy'])}"
        )

        # Deviations: only for actors whose behaviour is observed (a None delta is no signal)
        for actor_id, delta in summary['delta_signals'].items():
            if delta is not None and delta > 0.2:
                lines.append(
                    f"ALERT: {actor_id} DEVIATES from Nash (delta={delta:.2f}) -- "
                    "potential surprise/preparation signal"
                )
        unobserved = [a for a, d in summary['delta_signals'].items() if d is None]
        if unobserved:
            lines.append(f"Behaviour not observed: {', '.join(unobserved)}")

        lines.append(
            f"DS: Bel(escalation)={summary['escalation_belief']:.2f}, "
            f"Pl={summary['escalation_plausibility']:.2f}, "
            f"confidence={summary['ds_confidence']:.2f}"
        )

        for proj in summary['projections']:
            if proj['risk_level'] in ('critical', 'high', 'elevated'):
                lines.append(f"> {proj['horizon']}: {proj['signal']} -- {proj['interpretation'][:100]}")
                break

        return ' | '.join(lines)

    def to_dict(self, scenario_id: str = 'ormuz') -> Dict:
        """Full serializable result for API routes."""
        if scenario_id not in self._results:
            self.analyze(scenario_id)

        r = self._results[scenario_id]
        return {
            'scenario_id': r.scenario_id,
            'label': SCENARIO_REGISTRY[scenario_id]['label'],
            'game_value': r.game_value,
            'equilibrium_strategies': r.equilibrium_strategies,
            'delta_signals': r.delta_signals,
            'ds_metrics': r.ds_metrics,
            'projections': r.projections,
            'metadata': {
                k: v for k, v in r.metadata.items()
                if k != 'regulation_metrics'
            },
            'analysis_time': self._analysis_times[scenario_id].isoformat()
            if scenario_id in self._analysis_times else None,
        }

    def to_dict_all(self) -> Dict[str, Dict]:
        """Full serializable results for all scenarios."""
        results = {}
        for sid in SCENARIO_REGISTRY:
            if sid in self._results:
                results[sid] = self.to_dict(sid)
        return results

    @staticmethod
    def list_scenarios() -> List[Dict]:
        """List available scenarios with metadata."""
        return [
            {
                'id': sid,
                'label': reg['label'],
                'row_actor': reg['row_actor'],
                'col_actor': reg['col_actor'],
            }
            for sid, reg in SCENARIO_REGISTRY.items()
        ]
