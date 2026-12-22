"""
Catalogue commun des sources (S3b, 15 octobre 2026) : toute clé Redis lue par le pont de la théorie des jeux, le
Trade-Bot et le collecteur d'OMEGA est déclarée, et un écrivain existe dans le code. Trois clés sans écrivain
(`facteur_z:latest`, `lsi:current`, `market:tickers:latest`) avaient nourri des scénarios de valeurs par défaut sans que
personne le voie ; l'inventaire en a trouvé quatre autres (`ais:tanker:anomalies`, `comtrade:flow:{hs}:latest`,
`omega:rag_queries_total`, `sec:corruption:summary`).
"""

import ast
import json
import os
import re

import pytest

from Flask.lib import data_catalog as catalog

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..'))

# Modules lecteurs et préfixes de leurs propres clés (état interne, statistiques), hors du catalogue des sources
READERS = {
    'Flask/modules/game_theory/data_bridge.py': (),
    'Flask/lib/omega_collector.py': (),
    'Flask/modules/tradebot/v2_inputs.py': ('tradebot:', 'news:', 'gt:'),
    'Flask/modules/tradebot/signal_aggregator.py': ('tradebot:',),
    'Flask/modules/tradebot/inertia_runner.py': ('tradebot:',),
    'Flask/modules/tradebot/decision_framework.py': ('tradebot:',),
    'Flask/modules/tradebot/context_builder.py': ('tradebot:',),
}
READ_CALLS = {'get', 'mget', 'hgetall', 'hget', '_get', 'redis_get', '_read', 'read', 'lrange', 'zrange', 'zrevrange',
              'smembers', '_redis_read', '_read_redis_json', '_read_investo', 'read_contracted'}
WRITE_VERBS = re.compile(r'setex|redis_set|\.set\(|hset|_redis_write|sink\(|_push_ring_buffer|persist_indicator')


def _render(node, consts):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return ''.join(v.value if isinstance(v, ast.Constant) else '{}' for v in node.values)
    if isinstance(node, ast.Name):
        return consts.get(node.id)
    return None


def _keyish(s):
    return isinstance(s, str) and ':' in s and ' ' not in s and s[:1].isalpha() and s[:1].islower() \
        and not s.startswith(('http', 'select:'))


def keys_read_by(path):
    tree = ast.parse(open(os.path.join(ROOT, path), encoding='utf-8').read())
    consts = {}
    for n in tree.body:
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            v = _render(n.value, {})
            if v:
                consts[n.targets[0].id] = v
    keys = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Call):
            name = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, 'id', None)
            if name in READ_CALLS:
                for arg in n.args:
                    k = _render(arg, consts)
                    if _keyish(k):
                        keys.add(k)
    return keys


def runtime_keys():
    """Clés lues par nom logique (configuration du Trade-Bot, scénarios lus par le moteur v2, Facteur Z)."""
    from Flask.lib import facteur_z
    from Flask.modules.tradebot import v2_inputs
    from Flask.modules.tradebot.config import REDIS_HISTORY_KEYS, REDIS_KEYS
    keys = set(REDIS_KEYS.values()) | set(REDIS_HISTORY_KEYS.values()) | set(v2_inputs._SCENARIO_KEYS.values())
    keys |= {facteur_z.FZ_KEY, facteur_z.FZ_HISTORY_KEY}
    return {k for k in keys if not k.startswith('tradebot:')}


@pytest.mark.parametrize('path', sorted(READERS))
def test_every_key_read_is_declared_in_the_catalog(path):
    undeclared = sorted(k for k in keys_read_by(path)
                        if not k.startswith(READERS[path]) and catalog.source_key(k.replace('{}', 'X')) is None)
    assert undeclared == [], f'{path} lit des clés absentes du catalogue : {undeclared}'


def test_the_keys_read_by_logical_name_are_declared():
    assert sorted(k for k in runtime_keys() if catalog.source_key(k) is None) == []


@pytest.mark.parametrize('name', sorted(catalog.SOURCES))
def test_every_declared_source_has_a_writer_in_the_code(name):
    src = catalog.SOURCES[name]
    path = os.path.join(ROOT, src.writer)
    assert os.path.isfile(path), f'{name} : écrivain introuvable ({src.writer})'
    text = open(path, encoding='utf-8').read()
    literal = name.split('{', 1)[0]
    assert literal in text, f'{name} : {src.writer} ne mentionne pas la clé'
    assert WRITE_VERBS.search(text), f'{name} : {src.writer} n\'écrit rien dans Redis'


def test_dead_keys_are_never_read():
    read = set()
    for path in READERS:
        read |= keys_read_by(path)
    read |= runtime_keys()
    for dead in catalog.DEAD_KEYS:
        prefix = dead.split('{', 1)[0]
        assert not any(k == dead or ('{' in dead and k.startswith(prefix)) for k in read), dead
        assert catalog.source_key(dead.replace('{hs}', '2603')) is None, dead


def test_the_trade_bot_contract_is_derived_from_the_catalog_unchanged():
    from Flask.modules.tradebot.cache_contract import CACHE_CONTRACTS
    assert len(CACHE_CONTRACTS) == 34 and 'sec:corruption:summary' not in CACHE_CONTRACTS
    regime = CACHE_CONTRACTS['economic:market_regime:signals']
    # fraîcheurs alignées sur la cadence de leur tâche (addendum 60) : 4 h et 8 h la nuit, 12 h
    assert (regime.max_age_s, regime.critical, regime.fields) == (9 * 3600, True, {'composite_score': (int, float)})
    assert CACHE_CONTRACTS['economic:icr:FR:signals'].max_age_s == 13 * 3600
    assert {'maslow:fr:pyramid', 'maslow:us:pyramid', 'omega:resonance:series:flux_risk_global'} <= set(CACHE_CONTRACTS)
    assert CACHE_CONTRACTS['investo:facteur_z'].max_age_s == 10800


# ── Lecture : provenance et âge ────────────────────────────────────────────────────────────────────────────────────

class _Redis:
    def __init__(self, data=None, ttls=None, stamps=None):
        self.data, self.ttls, self.stamps = dict(data or {}), dict(ttls or {}), dict(stamps or {})

    def get(self, k):
        return self.data.get(k)

    def ttl(self, k):
        return self.ttls.get(k, -1) if k in self.data else -2

    def hget(self, h, k):
        return self.stamps.get(k) if h == catalog.INVESTO_STAMPS_KEY else None


def test_a_reading_says_measured_carried_or_absent_with_its_age():
    now = 1_900_000_000.0
    fresh = json.dumps({'score': 40, 'computed_at': now - 600})
    old = json.dumps({'score': 40, 'computed_at': now - 30_000})
    rc = _Redis({'economic:logistics_stress:signals': fresh, 'lsi:rss:signals': old})
    env = catalog.read(rc, 'economic:logistics_stress:signals', now)
    assert env.status == 'measured' and round(env.age_s) == 600
    env = catalog.read(rc, 'lsi:rss:signals', now)
    assert env.status == 'carried' and env.provenance() == {'status': 'carried', 'source': 'lsi:rss:signals',
                                                            'age_s': 30000}
    assert catalog.read(rc, 'lsi:transit:volumes', now).status == 'absent'


def test_the_investo_meter_write_date_gives_the_real_age():
    now = 1_900_000_000.0
    rc = _Redis({'investo:facteur_z': json.dumps([{'id': 'energy', 'z': 1.0}])}, ttls={'investo:facteur_z': 10_000},
                stamps={'investo:facteur_z': json.dumps({'computed_at': now - 5 * 3600, 'version': 'i1+r1'})})
    env = catalog.read(rc, 'investo:facteur_z', now)
    assert env.status == 'carried' and round(env.age_s) == 5 * 3600      # le TTL seul aurait dit 800 s
    batch = catalog.read_many(_PipeRedis(rc), {'fz': 'investo:facteur_z'}, now)
    assert batch['fz'].status == 'carried'


class _PipeRedis:
    """Pipeline minimal (MGET, TTL, HMGET) au-dessus de _Redis."""

    def __init__(self, rc):
        self.rc, self.ops = rc, []

    def pipeline(self, transaction=False):
        self.ops = []
        return self

    def mget(self, keys):
        self.ops.append(lambda: [self.rc.get(k) for k in keys])

    def ttl(self, key):
        self.ops.append(lambda: self.rc.ttl(key))

    def hmget(self, h, keys):
        self.ops.append(lambda: [self.rc.hget(h, k) for k in keys])

    def execute(self):
        return [op() for op in self.ops]


def test_coverage_counts_measured_one_carried_half_and_nothing_else():
    assert catalog.coverage(['measured', 'carried', 'absent', 'unknown']) == 0.375
    assert catalog.coverage([]) is None


def test_inputs_record_a_value_only_when_it_exists():
    inp = catalog.Inputs()
    assert inp.put('x', 1.5, source_key_='manual') and inp.data['x'] == 1.5
    assert not inp.put('y', None, source_key_='lsi:transit:volumes') and 'y' not in inp.data
    inp.unknown('carrier', 'aucune source')
    assert inp.provenance['y']['status'] == 'absent' and inp.provenance['carrier']['status'] == 'unknown'
