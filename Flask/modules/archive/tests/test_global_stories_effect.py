"""
Effet passé des histoires « Global » (`global_stories_effect.py`) sur des événements et des analyses SYNTHÉTIQUES : les
doublures prouvent les comptes (exposition jour par jour, cas des conflits, citations par libellé, libellés génériques
écartés), pas l'état de la base du serveur, qui se lit par `python -m Flask.modules.archive.global_stories_effect`.
Module nouveau : aucun ancien comportement à faire échouer.
"""

from Flask.modules.archive import global_stories_effect as g

EVENTS = [
    {'id': 1, 'type': 'political_crisis', 'label': 'Démission du président du Paraguay', 'location': 'Global',
     'created_at': '2026-11-01T08:00:00', 'updated_at': '2026-11-03T08:00:00'},
    {'id': 2, 'type': 'conflict_escalation', 'label': 'Conflict Escalation', 'location': 'global',
     'created_at': '2026-11-02T08:00:00', 'updated_at': '2026-11-02T20:00:00'},
    {'id': 3, 'type': 'conflict_escalation', 'label': 'Combats au Soudan', 'location': 'Soudan',
     'created_at': '2026-11-01T08:00:00', 'updated_at': '2026-11-04T08:00:00'},
    {'id': 4, 'type': 'radio_anomaly', 'label': 'Capteur radio sans lieu', 'location': 'Global',
     'created_at': '2026-11-01T08:00:00', 'updated_at': '2026-11-04T08:00:00'},          # capteur : hors de la presse
]


def test_exposure_counts_press_stories_only_and_their_share_day_by_day():
    out = g.exposure(EVENTS, {1: 106, 2: 40, 3: 12})
    assert out['stories'] == 2 and out['by_type'] == {'political_crisis': 1, 'conflict_escalation': 1}
    assert out['articles'] == 146
    assert (out['first_day'], out['last_day'], out['days_with_global']) == ('2026-11-01', '2026-11-03', 3)
    # 01/11 : 1 sur 2 ; 02/11 : 2 sur 3 ; 03/11 : 1 sur 2
    assert out['share_of_active_press_stories'] == {'median': 0.5, 'max': 0.667}
    assert [c['id'] for c in out['conflict_stories']] == [2]          # le cas dangereux (demande de défense)


def test_an_analysis_citing_a_global_label_is_counted_and_a_generic_label_is_not_searched():
    recs = [{'id': 1, 'asset_id': 'ITA', 'action': 'BUY', 'created_at': '2026-11-02T10:00:00+00:00',
             'analysis_text': "La démission du président du Paraguay et une Conflict Escalation mondiale..."},
            {'id': 2, 'asset_id': 'GOLD', 'action': 'HOLD', 'created_at': '2026-11-02T10:00:00+00:00',
             'analysis_text': 'Conflict escalation in the Middle East'},
            {'id': 3, 'asset_id': 'ITA', 'action': 'SELL', 'created_at': '2026-11-20T10:00:00+00:00',
             'analysis_text': 'Démission du président du Paraguay'}]                      # après la fermeture
    out = g.citations(recs, EVENTS)
    assert (out['recommendations'], out['citing']) == (2, 1)
    assert out['by_asset'] == {'ITA': 1} and out['by_action'] == {'BUY': 1}
    assert out['labels_not_searched'] == ['Conflict Escalation'] and out['labels_searched'] == 1


def test_generic_labels():
    assert g.generic('Conflict Escalation') and g.generic('Crise')
    assert not g.generic('Démission du président du Paraguay')
