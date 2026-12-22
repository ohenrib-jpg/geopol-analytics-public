"""
Réseau OSoME par sujet (Flask/osome_topics.py, Flask/osome_analyzer.py).

Régression : le menu « Général / Géopolitique / Économie / Sécurité » du
dashboard envoyait bien `topic`, mais le serveur l'ignorait : toutes les
sélections renvoyaient le même réseau.

Les tests d'intégration nécessitent PostgreSQL (le SQL de l'analyseur utilise les
paramètres %s) : GEOPOL_TEST_DATABASE_URL=postgresql://... pytest ...
"""

import os
from datetime import datetime, timedelta

import pytest

from Flask import osome_topics
from Flask.osome_analyzer import OSoMEAnalyzer, truncate_graph

PG_URL = os.environ.get('GEOPOL_TEST_DATABASE_URL')


# ── osome_topics : normalisation et mots-clés ────────────────────────────────

@pytest.mark.parametrize('raw,expected', [
    (None, 'general'), ('', 'general'), ('general', 'general'), ('ALL', 'general'),
    ('Géopolitique', 'geopolitique'), ('geopolitics', 'geopolitique'),
    ('Économie', 'economie'), ('economy', 'economie'),
    ('Sécurité', 'securite'), ('SECURITY', 'securite'),
    ('Ukraine', 'ukraine'),
])
def test_normalize_topic(raw, expected):
    assert osome_topics.normalize_topic(raw) == expected


@pytest.mark.parametrize('text,expected', [
    ('Russia launches missile strike on Kyiv', {'geopolitique', 'securite'}),
    ('Fed raises interest rate as inflation bites', {'economie'}),
    ('Le prix du pétrole grimpe', {'economie'}),
    ('Le prix du petrole grimpe', {'economie'}),         # sans accent
    ('Festival Lumière, les temps modernes', set()),
    ('Cyberattack hits hospital network', {'securite'}),
])
def test_match_topics_with_fallback_keywords(text, expected):
    matchers = osome_topics.build_topic_matchers()
    assert set(osome_topics.match_topics(text, matchers)) == expected


def test_match_requires_word_boundary_on_the_left():
    matchers = osome_topics.build_topic_matchers()
    # « war » ne doit pas être trouvé dans « software » ; « oil » pas dans « spoil »
    assert osome_topics.match_topics('A software update will spoil nothing', matchers) == []


def test_theme_keywords_extend_the_topic():
    themes = {'nuclear': {'keywords': [{'word': 'zirconium', 'weight': 2.0},
                                       {'word': 'generic', 'weight': 0.5}]}}
    matchers = osome_topics.build_topic_matchers(themes)
    assert 'securite' in osome_topics.match_topics('zirconium cladding', matchers)
    assert osome_topics.match_topics('generic remark', matchers) == [], "poids < 1 écarté"


# ── Sous-graphe d'un sujet ───────────────────────────────────────────────────

def _graph():
    nodes = {
        'a': {'id': 'a', 'topics': ['securite'], 'in_degree': 0, 'out_degree': 2},
        'b': {'id': 'b', 'topics': [], 'in_degree': 1, 'out_degree': 0},
        'c': {'id': 'c', 'topics': [], 'in_degree': 1, 'out_degree': 1},
        'd': {'id': 'd', 'topics': [], 'in_degree': 1, 'out_degree': 0},
        'e': {'id': 'e', 'topics': ['securite'], 'in_degree': 0, 'out_degree': 0},
        'x': {'id': 'x', 'topics': ['economie'], 'in_degree': 0, 'out_degree': 1},
        'y': {'id': 'y', 'topics': [], 'in_degree': 1, 'out_degree': 0},
    }
    edges = [{'from': 'a', 'to': 'b'}, {'from': 'a', 'to': 'c'}, {'from': 'c', 'to': 'd'},
             {'from': 'x', 'to': 'y'}]
    return nodes, edges


def test_restrict_to_topic_keeps_matching_posts_and_their_neighbours():
    nodes, edges = _graph()
    sub_nodes, sub_edges = OSoMEAnalyzer._restrict_to_topic(nodes, edges, 'securite')
    # a (sujet) + voisins b, c ; e (sujet, isolé). d est à deux sauts : écarté ; x/y hors sujet.
    assert set(sub_nodes) == {'a', 'b', 'c', 'e'}
    assert [(e['from'], e['to']) for e in sub_edges] == [('a', 'b'), ('a', 'c')]


def test_restrict_to_topic_recomputes_degrees_on_the_subgraph():
    nodes, edges = _graph()
    sub_nodes, _ = OSoMEAnalyzer._restrict_to_topic(nodes, edges, 'securite')
    assert (sub_nodes['a']['in_degree'], sub_nodes['a']['out_degree']) == (0, 2)
    assert (sub_nodes['c']['in_degree'], sub_nodes['c']['out_degree']) == (1, 0), "c → d est hors sous-graphe"
    assert (sub_nodes['e']['in_degree'], sub_nodes['e']['out_degree']) == (0, 0)
    assert nodes['c']['out_degree'] == 1, "le graphe d'origine n'est pas modifié"


def test_restrict_to_unknown_topic_is_empty():
    nodes, edges = _graph()
    sub_nodes, sub_edges = OSoMEAnalyzer._restrict_to_topic(nodes, edges, 'economie-x')
    assert sub_nodes == {} and sub_edges == []


# ── truncate_graph ───────────────────────────────────────────────────────────

def _network(n):
    nodes = [{'id': f'n{i}', 'in_degree': i % 5, 'out_degree': i % 3, 'engagement': i} for i in range(n)]
    edges = [{'from': f'n{i}', 'to': f'n{(i + 1) % n}'} for i in range(n)]
    return {'graph_data': {'nodes': nodes, 'edges': edges}}


def test_truncate_graph_keeps_most_connected_and_prunes_edges():
    net = _network(50)
    truncate_graph(net, 10)
    ids = {n['id'] for n in net['graph_data']['nodes']}
    assert len(ids) == 10 and net['truncated'] == {'shown': 10, 'total': 50}
    assert all(e['from'] in ids and e['to'] in ids for e in net['graph_data']['edges'])
    degrees = [n['in_degree'] + n['out_degree'] for n in net['graph_data']['nodes']]
    assert degrees == sorted(degrees, reverse=True)


def test_truncate_graph_keeps_whole_cascades_and_creates_no_isolated_nodes():
    # 12 cascades de 3 nœuds (chaîne), 10 cascades de 2, 20 nœuds isolés
    nodes, edges = [], []
    for c in range(12):
        ids = [f'c{c}_{k}' for k in range(3)]
        nodes += [{'id': i, 'in_degree': 1, 'out_degree': 1, 'engagement': c} for i in ids]
        edges += [{'from': ids[0], 'to': ids[1]}, {'from': ids[1], 'to': ids[2]}]
    for c in range(10):
        ids = [f'p{c}_{k}' for k in range(2)]
        nodes += [{'id': i, 'in_degree': 1, 'out_degree': 0, 'engagement': 0} for i in ids]
        edges += [{'from': ids[0], 'to': ids[1]}]
    nodes += [{'id': f'iso{k}', 'in_degree': 0, 'out_degree': 0, 'engagement': 0} for k in range(20)]
    net = {'graph_data': {'nodes': nodes, 'edges': edges}}
    truncate_graph(net, 40)
    kept = {n['id'] for n in net['graph_data']['nodes']}
    assert net['truncated'] == {'shown': len(kept), 'total': len(nodes)}
    assert len(kept) <= 40
    # chaque nœud conservé garde au moins un lien : aucun point isolé créé par la coupe
    linked = {e['from'] for e in net['graph_data']['edges']} | {e['to'] for e in net['graph_data']['edges']}
    assert kept == linked
    # les cascades de 3 passent avant celles de 2 et avant les nœuds isolés
    assert sum(1 for i in kept if i.startswith('c')) == 36
    assert not any(i.startswith('iso') for i in kept)


def test_truncate_graph_below_limit_is_untouched():
    net = _network(5)
    truncate_graph(net, 10)
    assert len(net['graph_data']['nodes']) == 5 and net['truncated'] is None


# ── Intégration PostgreSQL ───────────────────────────────────────────────────

@pytest.fixture
def pg_db():
    if not PG_URL:
        pytest.skip('GEOPOL_TEST_DATABASE_URL non défini (PostgreSQL requis)')
    from Flask.database_pg import PostgresDatabaseManager
    manager = PostgresDatabaseManager(PG_URL)
    conn = manager.get_connection()
    cur = conn.cursor()
    for table in ('social_propagation', 'social_posts', 'osome_networks'):
        cur.execute(f"DELETE FROM {table}")
    conn.commit()
    conn.close()
    return manager


def _seed(db):
    now = datetime.now()
    conn = db.get_connection()
    cur = conn.cursor()
    posts = {
        'p1': ('Missile strike reported', 'Russian missile attack on the capital', 'mastodon'),
        'p2': ('Re: missile strike', 'sharing the attack news', 'bluesky'),
        'p3': ('Interest rate decision', 'The central bank holds the interest rate', 'mastodon'),
        'p4': ('Re: rates', 'inflation worries', 'telegram'),
        'p5': ('Festival Lumière', 'Lyon lights up', 'bluesky'),
        'p6': ('Re: festival', 'so pretty', 'telegram'),
    }
    for pid, (title, content, source) in posts.items():
        cur.execute("INSERT INTO social_posts (id, title, content, link, pub_date, source, author) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)", (pid, title, content, 'http://x/' + pid, now, source, 'author_' + pid))
    for i, (origin, node) in enumerate([('p1', 'p2'), ('p3', 'p4'), ('p5', 'p6')]):
        cur.execute(
            "INSERT INTO social_propagation (propagation_id, origin_post_id, origin_source, origin_timestamp, "
            "node_post_id, node_source, node_timestamp, node_author, hop_distance, propagation_speed_hours, "
            "engagement_score, virality_coefficient, sentiment_shift, confidence) "
            "VALUES (?, ?, 'x', ?, ?, 'y', ?, 'a', 1, 1.0, 10, 0.5, 0.0, 0.9)",
            (f'prop{i}', origin, now - timedelta(hours=2), node, now - timedelta(hours=1)))
    conn.commit()
    conn.close()


def test_network_general_returns_everything_and_topic_counts(pg_db):
    _seed(pg_db)
    net = OSoMEAnalyzer(pg_db).build_propagation_network(topic='general', days=7)
    assert net['success'] and net['node_count'] == 6 and net['edge_count'] == 3
    assert net['topic_counts']['securite'] >= 1 and net['topic_counts']['economie'] >= 1


def test_network_topic_filters_the_graph(pg_db):
    _seed(pg_db)
    analyzer = OSoMEAnalyzer(pg_db)
    security = analyzer.build_propagation_network(topic='Sécurité', days=7)
    economy = analyzer.build_propagation_network(topic='economie', days=7)
    ids = lambda net: {n['id'] for n in net['nodes']}
    assert ids(security) == {'p1', 'p2'}
    assert ids(economy) == {'p3', 'p4'}
    assert security['edge_count'] == 1


def test_network_topic_without_match_reports_empty(pg_db):
    _seed(pg_db)
    net = OSoMEAnalyzer(pg_db).build_propagation_network(topic='nuclearxyz', days=7)
    assert net['success'] is False and net['nodes'] == []


def test_create_network_persist_flag(pg_db):
    _seed(pg_db)
    analyzer = OSoMEAnalyzer(pg_db)

    def saved():
        conn = pg_db.get_connection()
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM osome_networks")
        n = cur.fetchone()[0]
        conn.close()
        return n

    assert analyzer.create_osome_network('economie', 7, persist=False)['success']
    assert saved() == 0, "consulter ne doit rien écrire"
    assert analyzer.create_osome_network('economie', 7)['success']
    assert saved() == 1
