"""
Custom Scenario Manager — persistence + dynamic SCENARIO_REGISTRY.
"""

import os
import json
import logging
from datetime import datetime
from typing import List, Dict, Optional

logger = logging.getLogger(__name__)

_DATA_DIR = os.path.join(os.path.dirname(__file__), 'data')
_FILE = os.path.join(_DATA_DIR, 'custom_scenarios.json')

# Keep track of hardcoded scenario IDs to prevent collisions
_BUILTIN_IDS = frozenset({'ormuz', 'red_sea', 'taiwan', 'kashmir', 'china_triple_leverage'})
MAX_CUSTOM_SCENARIOS = 20


class CustomScenarioManager:

    @classmethod
    def load_all(cls) -> List[Dict]:
        if not os.path.exists(_FILE):
            return []
        try:
            with open(_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"[CUSTOM_SCENARIOS] Load error: {e}")
            return []

    @classmethod
    def _save_all(cls, scenarios: List[Dict]):
        os.makedirs(_DATA_DIR, exist_ok=True)
        # Écriture atomique : les autres workers et Celery relisent ce fichier
        tmp = f'{_FILE}.{os.getpid()}.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(scenarios, f, indent=2, ensure_ascii=False)
        os.replace(tmp, _FILE)

    @classmethod
    def create(cls, config: Dict) -> Dict:
        from .validation import DuplicateError, clean_custom_scenario
        clean = clean_custom_scenario(config)
        sid = clean['scenario_id']
        if sid in _BUILTIN_IDS:
            raise DuplicateError(f"Identifiant réservé à un scénario intégré : {sid}")

        existing = cls.load_all()
        if any(s.get('scenario_id') == sid for s in existing):
            raise DuplicateError(f"Le scénario « {sid} » existe déjà")
        if len(existing) >= MAX_CUSTOM_SCENARIOS:
            raise ValueError(f"{MAX_CUSTOM_SCENARIOS} scenarios personnalises au maximum")

        clean['created_at'] = datetime.utcnow().isoformat()
        clean['created_by'] = 'admin'
        existing.append(clean)
        cls._save_all(existing)

        # Register dynamically
        cls._register_one(clean)

        logger.info(f"[CUSTOM_SCENARIOS] Created: {sid}")
        return clean

    @classmethod
    def delete(cls, scenario_id: str) -> bool:
        if scenario_id in _BUILTIN_IDS:
            raise ValueError(f"Impossible de supprimer un scenario builtin: {scenario_id}")

        existing = cls.load_all()
        filtered = [s for s in existing if s['scenario_id'] != scenario_id]
        if len(filtered) == len(existing):
            return False

        cls._save_all(filtered)

        # Unregister from SCENARIO_REGISTRY
        from .projector import SCENARIO_REGISTRY
        SCENARIO_REGISTRY.pop(scenario_id, None)
        try:
            from Flask.utils.redis_cache import redis_conn
            rc = redis_conn()
            if rc:
                rc.delete(f'game_theory:{scenario_id}:latest', f'game_theory:{scenario_id}:llm_context')
        except Exception:
            pass

        logger.info(f"[CUSTOM_SCENARIOS] Deleted: {scenario_id}")
        return True

    @classmethod
    def register_all(cls):
        """Load all custom scenarios into SCENARIO_REGISTRY at startup."""
        scenarios = cls.load_all()
        for config in scenarios:
            try:
                cls._register_one(config)
            except Exception as e:
                logger.error(f"[CUSTOM_SCENARIOS] Failed to register {config.get('scenario_id')}: {e}")

    @classmethod
    def sync_registry(cls):
        """Aligne SCENARIO_REGISTRY sur le fichier : un scénario créé ou supprimé
        depuis un autre worker gunicorn (ou avant le démarrage de Celery) est pris
        en compte sans redémarrage."""
        from .projector import SCENARIO_REGISTRY
        on_disk = {s.get('scenario_id') for s in cls.load_all()}
        for sid in [k for k, reg in SCENARIO_REGISTRY.items() if 'config' in reg]:
            if sid not in on_disk:
                SCENARIO_REGISTRY.pop(sid, None)
        cls.register_all()

    @classmethod
    def _register_one(cls, config: Dict):
        from .projector import SCENARIO_REGISTRY
        from .scenarios.generic import GenericScenario

        sid = config['scenario_id']
        current = SCENARIO_REGISTRY.get(sid)
        if current is not None and ('config' not in current or current['config'] == config):
            return  # scénario intégré, ou déjà enregistré à l'identique

        SCENARIO_REGISTRY[sid] = {
            'class': GenericScenario,
            'label': config.get('label', sid),
            'row_actor': config['row_actor']['id'],
            'col_actor': config['col_actor']['id'],
            'data_collector': 'collect_generic_data',
            'config': config,  # Marker for generic scenarios
        }
