"""Audit des observations du 10 octobre 2026 : qualité des entrées du moteur v2 et de l'archive.

- La variation du jour manquait dans 15 % des évaluations (cache de cours expiré entre deux rafraîchissements) : la couche
  tactique disparaissait et la conviction sautait. Le dernier cours connu de moins de 2 h est reporté, avec son âge.
- Le score géopolitique sautait entre quelques niveaux d'un scan à l'autre : ses sept sous-sources, les composantes de la
  tension et les clés Redis absentes sont archivées pour identifier la source intermittente avant tout report.
- Les directions OMEGA sont archivées (observation seule) pour juger le moteur d'intelligence à l'horizon de chaque actif.
"""

import json
from datetime import datetime, timedelta, timezone

from Flask.modules.tradebot import v2_inputs
from Flask.modules.tradebot.signal_aggregator import SignalAggregator

NOW = datetime(2026, 10, 10, 2, 32, tzinfo=timezone.utc)
FRESH = {'current_price': 79.89, 'change_percent': -3.1}


def _memory(minutes_ago, price=79.89, change=-3.1):
    return {'price': price, 'change': change, 'at': (NOW - timedelta(minutes=minutes_ago)).isoformat()}


def test_a_quote_read_at_this_scan_is_used_as_is():
    assert v2_inputs.carried_quote(FRESH, _memory(10, price=1.0), NOW) == (FRESH, 0)


def test_a_missing_quote_is_carried_for_two_hours_with_its_age():
    yf, age = v2_inputs.carried_quote(None, _memory(60), NOW)
    assert (yf['current_price'], yf['change_percent'], age) == (79.89, -3.1, 3600)
    yf, age = v2_inputs.carried_quote({'current_price': 79.89, 'change_percent': None}, _memory(30), NOW)
    assert (yf['change_percent'], age) == (-3.1, 1800)                  # variation du jour seule manquante


def test_an_old_or_unreadable_memory_is_never_used():
    assert v2_inputs.carried_quote(None, _memory(121), NOW) == (None, None)
    assert v2_inputs.carried_quote(None, None, NOW) == (None, None)
    assert v2_inputs.carried_quote(None, {'price': 1, 'change': 0, 'at': 'hier'}, NOW) == (None, None)
    assert v2_inputs.carried_quote(None, _memory(-5), NOW) == (None, None)        # horloge incohérente


def test_a_carried_quote_never_passes_for_a_fresh_one():
    memory = {'price': 79.89, 'change': -3.1, 'at': NOW.isoformat()}
    assert v2_inputs.carried_quote(None, memory, NOW)[1] == 1


class _Pipe:
    def __init__(self, rc):
        self.rc, self.ops = rc, []

    def __getattr__(self, name):
        return lambda *a, **k: self.ops.append((name, a))

    def execute(self):
        for name, args in self.ops:
            getattr(self.rc, name)(*args)


class _Redis:
    def __init__(self):
        self.kv, self.h = {}, {}

    def get(self, k):
        return self.kv.get(k)

    def mget(self, keys):
        return [self.kv.get(k) for k in keys]

    def setex(self, k, ttl, v):
        self.kv[k] = v

    def expire(self, k, ttl):
        pass

    def hgetall(self, k):
        return dict(self.h.get(k, {}))

    def hset(self, k, f, v):
        self.h.setdefault(k, {})[f] = v

    def pipeline(self):
        return _Pipe(self)


TRACKED = {'ADM': {'label': 'ADM', 'class': 'stock', 'layer': 'medium'},
           'GOLD': {'label': 'Or', 'class': 'commodity_future', 'layer': 'fast'}}


def _scan(rc, quotes, missing=('omega_resonance',)):
    raw = {'_rss_sentiment': {}, '_redis_missing': list(missing)}
    results = {a: {'components': {'geopolitical': 61.5, 'price_momentum': 40.0}, 'tension': 30.0, 'coverage': 0.8,
                   'geo_parts': {'omega': 55.0, 'rss': None}} for a in TRACKED}
    return v2_inputs.evaluate_all(rc, TRACKED, raw, {}, results, quotes.get, persist=True)


def test_the_scan_carries_a_missing_quote_and_archives_its_age(monkeypatch):
    from Flask.modules.tradebot import config
    monkeypatch.setattr(config, 'get_ta_summary_symbols', lambda: {})
    rc = _Redis()
    _scan(rc, {'ADM': dict(FRESH), 'GOLD': {'current_price': 2400.0, 'change_percent': 0.4}})
    _, _, obs = _scan(rc, {'GOLD': {'current_price': 2401.0, 'change_percent': 0.5}})       # cache d'ADM expiré
    adm, gold = obs['assets']['ADM'], obs['assets']['GOLD']
    assert (adm['price'], adm['change_pct']) == (79.89, -3.1) and adm['quote_age_s'] >= 1
    assert gold['quote_age_s'] == 0
    # La mémoire n'est réécrite que par un cours lu : l'heure d'ADM reste celle du premier scan
    first_at = json.loads(rc.h[v2_inputs.QUOTE_MEMORY_KEY]['ADM'])['at']
    _scan(rc, {})
    assert json.loads(rc.h[v2_inputs.QUOTE_MEMORY_KEY]['ADM'])['at'] == first_at
    # Archive enrichie : composantes de la tension, sous-sources géopolitiques, clés absentes
    assert adm['components']['price_momentum'] == 40.0 and adm['geo_parts'] == {'omega': 55.0, 'rss': None}
    assert obs['readings']['redis_missing'] == ['omega_resonance']


def test_omega_directions_are_archived_in_compact_form():
    rc = _Redis()
    assert v2_inputs.omega_directions_reading(rc) is None
    rc.kv['omega:directions'] = json.dumps({
        'computed_at': '2026-10-10T02:00:00', 'orientation': {'value': -0.6},
        'assets': {'ADM': {'direction': 'down', 'score': -1.08, 'coherence': 0.87, 'layer': 'medium',
                           'explanation': [{'path': 'long texte'}]},
                   'GOLD': {'direction': 'up', 'score': 0.6, 'coherence': 1.0, 'layer': 'fast',
                            'explanation': [{'path': 'Orientation du marché (+0.60, refuge)'}]}}})
    # v2.2 : la nature de la source principale suit (bulletin d'OMEGA, notes par nature de source)
    assert v2_inputs.omega_directions_reading(rc) == {
        'computed_at': '2026-10-10T02:00:00', 'orientation': -0.6, 'orientation_components': {},
        'assets': {'ADM': ['down', -1.08, 0.87, 'medium', 'autre'], 'GOLD': ['up', 0.6, 1.0, 'fast', 'orientation']},
        # v2.3 : publication sans partie « intelligence » (anterieure) : la direction complete sert aux deux
        'assets_full': {'ADM': ['down', -1.08, 0.87, 'medium', 'autre'], 'GOLD': ['up', 0.6, 1.0, 'fast', 'orientation']},
        # 15/11/2026 (addendum 110) : les chemins publiés, archivés tels quels ; aucun moteur ne les lit
        'explanations': {'ADM': {'paths': [[None, 'long texte']], 'components': [], 'driver': None},
                         'GOLD': {'paths': [[None, 'Orientation du marché (+0.60, refuge)']], 'components': [],
                                  'driver': None}}}


def test_the_geopolitical_score_keeps_its_seven_sub_sources():
    agg = SignalAggregator()
    score = agg._score_geopolitical({'omega_risk': 60.0}, {}, 'ADM', {'class': 'stock'})
    parts = agg._geo_parts['ADM']
    assert set(parts) == {'omega', 'conflict', 'sanctions', 'rss', 'space_weather', 'corruption', 'societal'}
    assert parts['omega'] == 60.0 and score is not None
