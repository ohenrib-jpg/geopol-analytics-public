"""Lecture OBSERVATION SEULE de la synthèse des relations entre États par le Trade-Bot (lot 6b-2)."""

import json
from datetime import datetime, timedelta, timezone

from Flask.modules.relations import shift_runner
from Flask.modules.tradebot import v2_inputs
from Flask.modules.tradebot.cache_contract import CACHE_CONTRACTS
from Flask.modules.tradebot.config import REDIS_KEYS

KEY = 'relations:summary:latest'


class FakeRedis:
    def __init__(self, data=None, ttl=3 * 86400):
        self.data, self._ttl, self.counters = dict(data or {}), ttl, {}

    def get(self, key):
        return self.data.get(key)

    def mget(self, keys):
        return [self.data.get(k) for k in keys]

    def ttl(self, key):
        return self._ttl if key in self.data else -2

    def incr(self, key):
        self.counters[key] = self.counters.get(key, 0) + 1


def summary(age_minutes=30, **over):
    computed = (datetime.now(timezone.utc) - timedelta(minutes=age_minutes)).replace(tzinfo=None).isoformat()
    base = {'computed_at': computed, 'as_of': '2026-10-06', 'lookback_days': 30, 'shifts_available': True, 'candidates': 12,
            'gdelt': {'ok': True, 'freshness': 'ok'},
            'countries': {'CA': {'against_7d': 3, 'against_30d': 9, 'by_30d': 0, 'eased_30d': 0, 'shifts_30d': 0,
                                 'max_severity_30d': 4},
                          'IR': {'against_7d': 3, 'against_30d': 20, 'by_30d': 1, 'eased_30d': 0, 'shifts_30d': 1,
                                 'max_severity_30d': 3},
                          'FR': {'against_7d': 0, 'against_30d': 0, 'by_30d': 2, 'eased_30d': 1, 'shifts_30d': 0,
                                 'max_severity_30d': 0},
                          'AE': {'against_7d': 0, 'against_30d': 1, 'by_30d': 0, 'eased_30d': 0, 'shifts_30d': 1,
                                 'max_severity_30d': 2}},
            'hot_pairs': [{'pair': ['AE', 'IL'], 'metric': 'volume', 'stance': 'neutral', 'severity': 2,
                           'date': '2026-10-06', 'title': 'AE–IL : volume'}]}
    base.update(over)
    return base


def redis_with(value, ttl=3 * 86400):
    return FakeRedis({KEY: json.dumps(value)}, ttl=ttl)


def test_key_and_contract_match_what_the_relations_module_publishes():
    assert KEY == shift_runner.KEY_SUMMARY == v2_inputs.RELATIONS_SUMMARY_KEY
    contract = CACHE_CONTRACTS[KEY]
    assert contract.max_age_s == 10800 and contract.critical is False and contract.fields == {'countries': dict}


def test_the_key_is_not_added_to_the_aggregators_redis_keys():
    """Ajouter la clé à REDIS_KEYS ferait entrer sa présence dans le ratio de santé du scan : lecture explicite à la place."""
    assert KEY not in REDIS_KEYS.values()


def test_fresh_summary_is_reduced_to_a_compact_reading():
    reading = v2_inputs.relations_reading(redis_with(summary()))
    assert reading['as_of'] == '2026-10-06' and reading['gdelt_ok'] is True and reading['shifts_available'] is True
    assert reading['candidates'] == 12 and reading['pairs_in_shift'] == 1 and 1750 <= reading['age_s'] <= 1850
    assert reading['hot_pairs'] == [{'pair': ['AE', 'IL'], 'metric': 'volume', 'stance': 'neutral', 'severity': 2}]
    # pression subie : sur 7 jours d'abord, puis sur 30 jours ; les pays sans pression subie sont omis
    assert [c['country'] for c in reading['most_pressured']] == ['IR', 'CA', 'AE']
    assert reading['most_pressured'][0] == {'country': 'IR', 'against_7d': 3, 'against_30d': 20}
    json.dumps(reading)


def test_absent_stale_or_malformed_summaries_give_none_never_a_neutral_value():
    assert v2_inputs.relations_reading(FakeRedis()) is None
    assert v2_inputs.relations_reading(redis_with(summary(age_minutes=5 * 60))) is None          # 3 h de tolérance
    assert v2_inputs.relations_reading(FakeRedis({KEY: 'not json {'})) is None
    bad = FakeRedis({KEY: json.dumps(summary(countries=['pas', 'un', 'dict']))})
    assert v2_inputs.relations_reading(bad) is None
    assert bad.counters.get('tradebot:cache:schema_violations') == 1                              # violation comptée
    assert v2_inputs.relations_reading(redis_with([1, 2, 3])) is None


def test_a_redis_failure_gives_none():
    class Boom:
        def get(self, key):
            raise RuntimeError('redis hors ligne')

        def ttl(self, key):
            raise RuntimeError('redis hors ligne')
    assert v2_inputs.relations_reading(Boom()) is None


def test_gdelt_down_is_carried_through_so_the_reading_does_not_pose_as_fresh():
    reading = v2_inputs.relations_reading(redis_with(summary(gdelt={'ok': False, 'freshness': 'stale'},
                                                              shifts_available=False)))
    assert reading['gdelt_ok'] is False and reading['shifts_available'] is False


def test_global_readings_archives_the_reading_without_touching_the_engine_inputs():
    rc = redis_with(summary())
    readings = v2_inputs.global_readings(rc, {})
    assert readings['relations']['gdelt_ok'] is True
    from Flask.modules.tradebot import engine_v2
    for name in engine_v2.STRESS_SIGNALS + engine_v2.FRAGILITY_SIGNALS:
        assert name != 'relations', 'la synthèse des relations ne doit alimenter aucune conviction'
    empty = v2_inputs.global_readings(FakeRedis(), {})
    assert empty['relations'] is None
    json.dumps(readings, default=str)
