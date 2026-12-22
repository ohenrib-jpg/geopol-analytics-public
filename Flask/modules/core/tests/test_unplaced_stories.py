"""
Un article sans lieu reconnu ne forme pas d'histoire, et une histoire sans lieu n'est liée à rien (décision de l'auteur
du 14/11/2026, addendum 110).

Constat du 14/11/2026 sur le serveur (239 événements actifs situés « Global ») : tous les articles d'un type que le
détecteur ne situait pas tombaient dans une seule histoire « Global », que le modèle de langue intitulait d'après son titre
le plus saillant. « Démission du président du Paraguay » (106 articles) contenait un article sur le Pentagone ; des
histoires « Conflict Escalation » ouvertes depuis août, les MTV VMAs et l'Oktoberfest ; 118 histoires de presse
restaient actives, jamais silencieuses. Dans le graphe d'OMEGA, la crise politique « Global » était reliée par des liens
causaux à des élections en Haïti, au Soudan du Sud, au Pakistan et au Brésil : `_locations_linked` tenait « Global »
pour lié à tout. Ces tests échouent sur l'ancien code ; les doublures prouvent la logique, pas l'état du serveur.
"""

from Flask.lib import intelligence_engine as ie
from Flask.tasks import event_detector_tasks as det


def _art(i, title, source='https://www.example.fr/rss'):
    return {'id': i, 'title': title, 'summary': '', 'source_name': source}


def test_an_article_without_a_recognised_place_forms_no_story():
    arts = [_art(1, 'Watch: Madonna and Taylor Swift win big at the MTV VMAs after a war of words'),
            _art(2, 'Helicopter crash kills two near the bay'),
            _art(3, 'Paraguay: the opposition says the election was rigged and refuses to concede')]
    stories = det._story_buckets(arts)
    assert {s['location'] for s in stories} == {'Paraguay'}                   # avant : « Global » aussi
    assert all(3 in s['article_ids'] and 1 not in s['article_ids'] and 2 not in s['article_ids'] for s in stories)


def test_a_located_article_still_forms_its_story():
    stories = det._story_buckets([_art(1, 'Riots in Paris: curfew extended until Monday')])
    assert [(s['type'], s['location']) for s in stories] == [('social_unrest', 'France')]


def test_an_unplaced_event_is_linked_to_nothing():
    assert ie._locations_linked('Global', 'Brésil') is False                  # avant : True, « lié à tout »
    assert ie._locations_linked('Global', 'Global') is False
    assert ie._locations_linked('Brésil', 'Brésil') is True
    assert ie._locations_linked('Iran', 'Hormuz') is True                     # régions liées : inchangé


def test_no_causal_chain_from_an_unplaced_political_crisis_to_elections_elsewhere():
    events = [{'type': 'political_crisis', 'location': 'Global', 'label': 'Démission du président du Paraguay'},
              {'type': 'election', 'location': 'Brésil', 'label': 'Amende de la cour électorale contre Meta'},
              {'type': 'election', 'location': 'Haïti', 'label': 'Élection présidentielle en Haïti'}]
    assert ie._detect_causal_chains(events) == []                             # avant : deux chaînes
    same_country = [{'type': 'political_crisis', 'location': 'Brésil', 'label': 'Résultat contesté'},
                    {'type': 'election', 'location': 'Brésil', 'label': 'Élection présidentielle'}]
    assert len(ie._detect_causal_chains(same_country)) == 1
