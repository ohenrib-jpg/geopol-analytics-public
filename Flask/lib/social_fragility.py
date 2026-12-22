"""
Fragilité sociale : troisième dimension de la couche de fragilité d'OMEGA (addenda 93 et 94).

L'étude du protocole (écrit et validé avant tout résultat, `Flask/modules/archive/social_fragility_study.py`) a été
lancée sur le serveur le 07/11/2026 ; l'histoire a décidé, pays par pays :
- États-Unis : r = 2,457, intervalle [1,206 ; 3,909] sur 21 mois de baisse en stress : la dimension entre dans la
  couche, F = r − 1 borné à 1 ;
- France : r = 1,527, intervalle [0,925 ; 2,077] : observation publiée, hors des moteurs ;
- Allemagne : 9 mois de baisse en stress, moins de 10 : indécidable, observation publiée.

Chaque jour, l'état de chaque pays est recalculé avec les mêmes séries et les mêmes règles que l'étude : centiles sans
donnée future, stress si deux séries sur trois le sont, état du mois m pour le marché du mois m + 2 (délai de
publication). Un pays en stress, dont l'étude a validé l'amplitude, fragilise ses actifs d'origine ; un pays sans
mesure du mois voulu reste absent. La dimension amplifie les baisses ; elle ne donne jamais de direction.
"""

import logging
from datetime import datetime
from typing import Callable, Dict, Optional

logger = logging.getLogger(__name__)

REDIS_KEY = 'omega:social_fragility:latest'
REDIS_TTL = 3 * 86400
STUDY = {'date': '2026-11-07', 'protocol': 'addendum 93', 'module': 'Flask.modules.archive.social_fragility_study'}
DECISIONS = {
    'US': {'decision': 'entre dans la couche', 'fragility': 1.0, 'r': 2.4573, 'interval': [1.2055, 3.9086],
           'down_months_stressed': 21},
    'FR': {'decision': 'observation, hors des moteurs', 'fragility': None, 'r': 1.5269, 'interval': [0.9254, 2.0772],
           'down_months_stressed': 16},
    'DE': {'decision': 'indécidable', 'fragility': None, 'r': None, 'interval': None, 'down_months_stressed': 9},
}


def target_month(now: datetime) -> str:
    """Mois de données qui vaut pour le marché du mois courant (état du mois m pour le mois m + 2)."""
    from Flask.modules.archive.social_fragility_study import PUBLICATION_LAG, shift_month
    return shift_month(f'{now.year:04d}-{now.month:02d}', -PUBLICATION_LAG)


def compute(get: Callable, now: Optional[datetime] = None) -> Dict:
    from Flask.modules.archive import social_fragility_study as S
    now = now or datetime.utcnow()
    month = target_month(now)
    countries = {}
    for cc in DECISIONS:
        series, errors = S.fetch_series(get, cc)
        by_series = {name: S.percentile_states(data, S.COUNTRIES[cc]['series'][name][2])
                     for name, data in series.items()}
        state = S.country_states(by_series).get(month)
        decided = DECISIONS[cc]
        countries[cc] = {
            'state_month': month,
            'measured': state is not None,                       # absent : moins de deux séries mesurées ce mois-là
            'stress': state['stress'] if state else None,
            'severity': state['severity'] if state else None,
            'series': state['series'] if state else {},
            'decision': decided['decision'],
            'fragility': decided['fragility'] if state and state['stress'] and decided['fragility'] else None,
            'errors': errors,
        }
    return {'computed_at': now.isoformat(), 'study': STUDY, 'decisions': DECISIONS, 'countries': countries,
            'precursors': S.precursors(get)}


def country_fragility(payload: Optional[Dict], country: Optional[str]) -> Optional[float]:
    """Amplitude sociale du pays d'origine d'un actif : celle de l'étude quand le pays est en stress, sinon None."""
    if not isinstance(payload, dict) or not country:
        return None
    entry = (payload.get('countries') or {}).get(country) or {}
    value = entry.get('fragility')
    return float(value) if isinstance(value, (int, float)) and value > 0 else None
