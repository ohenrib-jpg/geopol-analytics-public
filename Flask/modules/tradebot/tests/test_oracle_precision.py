"""
Facteur de précision de l'Oracle commun aux deux moteurs (décision de l'auteur du 01/11/2026 : « il faut harmoniser les
deux moteurs, sinon la comparaison devient caduque ») ; audit, addendum 60.

Le v1 multipliait sa confiance par 0,85 + 0,278 × précision moyenne de trois domaines de l'Oracle ; le v2 n'avait pas de
facteur. Les précisions publiées venaient de validations de composites fabriqués (addendum 58).

Redis est une doublure : elle prouve la logique, pas les précisions réelles. Contrôle sur le serveur :
    redis-cli GET oracle:domain_precision
"""

import json
from datetime import datetime, timezone

import pytest

from Flask.modules.tradebot import oracle_precision as P
from Flask.modules.tradebot import v2_inputs
from Flask.oracle.components import METHOD

LEGACY = {'economic': 0.9, 'political': 0.9, 'emotional': 0.9}


def test_only_precisions_of_the_current_oracle_method_give_a_factor():
    assert P.factor(LEGACY) is None                                             # avant (v1) : 1,10
    assert P.factor({'method': METHOD}) is None
    assert P.factor({**LEGACY, 'supply': 0.3, 'method': METHOD}) == pytest.approx(0.85 + 0.278 * 0.75)


class FakeRedis:
    def __init__(self, value):
        self.value = value

    def get(self, key):
        return json.dumps(self.value) if key == P.KEY and self.value is not None else None


def test_the_v1_confidence_ignores_the_precisions_of_the_old_method(monkeypatch):
    import Flask.utils.redis_cache as rcache
    from Flask.modules.tradebot.algo_decider import AlgoDecider
    decider = AlgoDecider.__new__(AlgoDecider)
    monkeypatch.setattr(rcache, 'redis_conn', lambda: FakeRedis(LEGACY))
    assert decider._apply_oracle_precision_adjustment(0.6, {}) == 0.6            # avant : 0,6 × 1,10
    monkeypatch.setattr(rcache, 'redis_conn', lambda: FakeRedis({**LEGACY, 'method': METHOD}))
    assert decider._apply_oracle_precision_adjustment(0.6, {}) == pytest.approx(0.6 * P.factor({**LEGACY,
                                                                                                'method': METHOD}))


def test_the_v2_conviction_takes_the_same_factor_before_deciding():
    from Flask.modules.tradebot import engine_v2 as e
    inputs = {'ta': None, 'change_pct': None, 'news': None, 'z': {'regime': 2.0, 'refuge': 2.0}, 'geo_z': None,
              'scenarios': {}, 'icr_tension': None, 'lsi_score': None, 'real_rate_10y': 2.5, 'supply_hhi': None}
    now = datetime(2026, 11, 1, 9, tzinfo=timezone.utc)
    cfg = {'class': 'commodity_future'}
    plain = v2_inputs.assess('GOLD', cfg, inputs, None, lambda cs: None, None, now)
    scaled = v2_inputs.assess('GOLD', cfg, inputs, None, lambda cs: None, None, now, oracle_factor=0.85)
    assert plain['conviction']['oracle_factor'] is None
    assert scaled['conviction']['conviction'] == pytest.approx(plain['conviction']['conviction'] * 0.85, abs=1e-4)
    assert scaled['smoothed'] == plain['smoothed']                              # l'état lissé n'est pas touché
    assert e.V2_THRESHOLDS['act'] > 0


def test_the_v2_reads_the_factor_with_the_global_readings():
    class Rc(FakeRedis):
        def mget(self, keys):
            return [None] * len(keys)
    readings = v2_inputs.global_readings(Rc({**LEGACY, 'method': METHOD}), {})
    assert readings['oracle_precision_factor'] == P.factor({**LEGACY, 'method': METHOD})
    assert v2_inputs.global_readings(Rc(LEGACY), {})['oracle_precision_factor'] is None


class DossierRedis:
    def __init__(self, values):
        self.values = values

    def get(self, key):
        v = self.values.get(key)
        return json.dumps(v) if v is not None else None


def test_the_v1_dossier_names_the_oracle_domains_or_says_the_precision_is_unavailable():
    from Flask.modules.tradebot.tradebot_tools import get_oracle_history
    legacy = get_oracle_history(DossierRedis({'oracle:domain_precision': LEGACY}))
    assert 'non disponible' in legacy['reliability_summary']                 # avant : résumé vide
    assert legacy['domain_precision'] == {} and legacy['precision_factor'] is None
    current = get_oracle_history(DossierRedis({'oracle:domain_precision': {**LEGACY, 'supply': 0.3, 'method': METHOD},
                                               'oracle:source_weights': {'economic': 0.4, 'method': METHOD}}))
    assert 'economique: 90% (haute)' in current['reliability_summary']        # avant : clés eco/pol/emo inexistantes
    assert 'approvisionnement: 30% (faible)' in current['reliability_summary']
    assert current['source_weights'] == {'economic': 0.4}
