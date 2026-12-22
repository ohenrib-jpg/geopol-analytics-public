"""
Détecteur d'événements géopolitiques sur la presse (S3b, 15 octobre 2026) : exercices de l'APL, ventes d'armes à
Taïwan, Cachemire, frontière sino-indienne, médiation indo-pakistanaise. Ces déclencheurs étaient des constantes ; le
Cachemire n'avait aucune entrée dans le pont RSS. Le détecteur ne nourrit pas le score logistique (LSI).
"""

from datetime import datetime, timedelta

from Flask.modules.economic import rss_logistics_bridge as rb


class DB:
    def __init__(self, rows):
        self.rows = rows

    def execute_query(self, query, params):
        return self.rows


def row(title, content='', days_ago=0):
    return (title, content, 'https://example.org/feed', -0.4, (datetime.utcnow() - timedelta(days=days_ago)).isoformat())


def test_a_theme_needs_the_place_and_the_event_in_the_same_article():
    assert rb.match_event_themes("pla launches 'strait thunder' drills around taiwan", 'en') == ['pla_drills']
    assert rb.match_event_themes('exercices militaires chinois autour de taïwan', 'fr') == ['pla_drills']
    assert rb.match_event_themes('解放军在台湾周边举行军事演习', 'zh') == ['pla_drills']
    assert rb.match_event_themes('taiwan election results', 'en') == []                    # lieu sans événement
    assert rb.match_event_themes('military drills in the baltic', 'en') == []              # événement sans lieu
    assert rb.match_event_themes('ceasefire violation along the line of control in kashmir', 'en') == ['kashmir_tension']


def test_event_signals_are_published_for_every_theme_with_a_recent_window():
    bridge = rb.RSSLogisticsBridge(DB([
        row("PLA drills encircle Taiwan", "live-fire exercises"),
        row("Exercices militaires chinois autour de Taïwan", "la marine pour les manœuvres dans le détroit", days_ago=5),
        row("Galwan: troops face-off in Ladakh", "standoff"),
        row("Markets close higher"),
    ]))
    out = bridge.compute_signal()
    ev = out['event_signals']
    assert set(ev) == set(rb.EVENT_MARKERS)
    assert (ev['pla_drills']['articles'], ev['pla_drills']['recent']) == (2, 1)
    assert ev['india_china_border']['articles'] == 1 and ev['kashmir_tension'] == dict(
        ev['kashmir_tension'], articles=0, recent=0, score=0.0)
    assert ev['pla_drills']['score'] == rb.event_score(2) and rb.event_score(1) == 30.0
    # Le LSI ne bouge pas : aucun de ces articles ne parle de perturbation logistique
    assert out['score'] == 0 and out['passage_scores'] == {}
