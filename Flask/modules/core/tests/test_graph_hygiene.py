"""
Hygiene du graphe OMEGA : liens passifs fondes, noeuds parents.

Avec les plafonds de developpement leves, trois defauts de detection produisaient
1 931 des 2 270 liens du graphe de production (2 octobre 2026) :
- faux pays dans les clusters narratifs (« inde » dans « independance ») ;
- joker « Global » reliant une anomalie radio a chaque materiau ;
- grappes regionales de materiaux identiques (n(n-1)/2 liens par region).
"""

import json

import pytest

from Flask.archiviste_v4.core import database as archiviste_db
from Flask.lib import omega_graph


@pytest.fixture(autouse=True)
def empty_archiviste(tmp_path, monkeypatch):
    db = archiviste_db.ArchivisteDatabaseV4(db_path=str(tmp_path / 'archiviste_v4.db'))
    monkeypatch.setattr(archiviste_db, 'ArchivisteDatabaseV4', lambda *a, **k: db)


def test_country_names_are_whole_words():
    from Flask.geo_narrative_analyzer import GeoNarrativeAnalyzer
    analyzer = GeoNarrativeAnalyzer.__new__(GeoNarrativeAnalyzer)
    analyzer.entity_extractor = None
    detect = analyzer._extract_countries_from_text
    assert detect("L'indépendance, un usage anormal du baromètre, une anomalie") == set()
    assert detect("Le Niger et le Nigeria signent un accord") == {'NE', 'NG'}
    assert detect("Frappes en Iran ; Washington et Pékin en contact") == {'IR', 'US', 'CN'}
    assert analyzer._detect_country({'title': "Usage des drones : l'Inde répond", 'feed_url': ''}) == 'IN'


class _Redis:
    def __init__(self, store):
        self.store = store

    def keys(self, pattern):
        prefix = pattern.rstrip('*')
        return [k.encode() for k in self.store if k.startswith(prefix)]

    def get(self, key):
        value = self.store.get(key)
        return json.dumps(value) if value is not None else None


def _build(monkeypatch, store, raw, events=()):
    import Flask.utils.redis_cache as rcache
    from Flask.oracle import oracle_db
    monkeypatch.setattr(oracle_db, 'get_strategic_events', lambda **k: list(events))
    monkeypatch.setattr(rcache, 'redis_get', lambda key: store.get(key))
    monkeypatch.setattr(rcache, 'redis_set', lambda *a, **k: True)
    monkeypatch.setattr(rcache, 'redis_conn', lambda: _Redis(raw))
    return omega_graph.build_omega_graph()


def _cluster(theme, countries, entities=()):
    return {'pattern': theme, 'strength': 6, 'trend': 'stable', 'countries': list(countries),
            'entities': {'all_entities': list(entities)}}


def test_passive_links_carry_information(monkeypatch):
    raw = {f'flux:risk:{m}:{r}': {'risk_score': 90, 'hhi': 0.6}
           for m in ('GALLIUM', 'TERBIUM', 'COBALT') for r in ('EU27', 'ASIAPAC', 'AMERICAS')}
    raw['geo_narrative:patterns:7:2'] = [
        _cluster('Trump · Tariffs', ['US', 'CN']),
        _cluster('Iran · Strikes', ['US', 'IR', 'IL']),
        _cluster('Gulf · Tankers', ['US', 'IR']),
        _cluster('Elections · Kenya', ['KE']),
    ]
    events = [
        {'id': 1, 'type': 'conflict', 'label': 'Anomalie radio', 'location': 'Global',
         'persistence_score': 0.8, 'confidence': 0.7},
        {'id': 2, 'type': 'conflict', 'label': 'Combats au Kivu', 'location': 'RD Congo',
         'persistence_score': 0.8, 'confidence': 0.7},
    ]
    g = _build(monkeypatch, {}, raw, events)
    nodes = {n['id']: n for n in g['nodes']}
    links = g['links']

    def of_type(t):
        return [l for l in links if l['type'] == t]

    # Un noeud par materiau, regions conservees ; pas de grappe regionale
    flux = [n for n in nodes.values() if n['type'] == 'logistics' and n['id'].startswith('flux_')]
    assert len(flux) == 3
    assert all(set(n['regions']) == {'EU27', 'ASIAPAC', 'AMERICAS'} for n in flux)
    assert of_type('co_region') == []
    # Evenement → materiau seulement par un pays producteur (RD Congo → cobalt)
    ev = of_type('event_logistics')
    assert ev and all(nodes[l['source']].get('location') != 'Global' for l in ev)
    assert {nodes[l['target']]['label'].split(' (')[0] for l in ev} == {'COBALT'}
    # Recoupement narratif : deux pays communs (US + IR), pas un seul
    overlap = {frozenset((l['source'], l['target'])) for l in of_type('narrative_overlap')}
    assert overlap == {frozenset(('media_1', 'media_2'))}
    # Les Etats-Unis, cites par trois clusters, deviennent leur parent ; le Kenya
    # (un seul cluster) n'a pas de noeud ; la Chine, productrice, sert de parent
    us = [l for l in of_type('media_event') if l['target'] == 'country_US']
    assert {l['source'] for l in us} == {'media_0', 'media_1', 'media_2'}
    assert nodes['country_US']['label'] == 'États-Unis' and nodes['country_US']['is_parent']
    assert 'country_KE' not in nodes
    assert nodes['producer_CN']['is_parent']
    json.dumps(g)


def test_graph_size_stays_linear_in_clusters(monkeypatch):
    """50 clusters citant tous les Etats-Unis : 50 liens vers le parent, pas 1 225 paires."""
    raw = {'geo_narrative:patterns:7:2': [_cluster(f'Theme {i}', ['US', f'X{i}']) for i in range(50)]}
    g = _build(monkeypatch, {}, raw)
    assert not [l for l in g['links'] if l['type'] == 'narrative_overlap']
    assert len([l for l in g['links'] if l['target'] == 'country_US']) == 50
