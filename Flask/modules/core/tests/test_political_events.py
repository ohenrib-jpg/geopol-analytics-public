"""
Crises politiques et élections dans le détecteur d'événements, OMEGA et les directions (décision de l'auteur du 27/10/2026).

Constat sur le serveur le 27/10 : l'élection présidentielle brésilienne (second tour le 25/10, Lula élu, Bolsonaro soutenu
par Trump dénonçant une fraude, Russie et Chine premières à féliciter) a fait 72 articles le dimanche et 269 le lundi ; le
détecteur ne connaissait aucun type politique : aucun événement, rien dans OMEGA (PBR sans direction) ni dans l'Oracle,
alors que Petrobras ouvrait à −17 %.

Les titres d'élection sont les vrais titres de la base du serveur (relevé du 27/10). Le titre de contestation est construit
d'après les faits rapportés par l'auteur (le relevé n'en listait pas). Graphes et événements sont des doublures : ils
prouvent la logique, pas les données du serveur.
"""

import pytest

from Flask.lib import omega_directions as od
from Flask.lib import omega_graph as og
from Flask.lib import omega_zones as oz
from Flask.tasks import event_detector_tasks as det

_REGIME = {'regime': 'EXPANSION', 'transitions': [], 'signals': []}


def _found(*titles):
    arts = [{'id': i, 'title': t, 'summary': '', 'source_name': 'test'} for i, t in enumerate(titles)]
    return {(c['type'], oz.zone_of(c['location'])) for c in det._match_articles(arts)}


@pytest.mark.parametrize('title', [
    'Bolsonaro and Lula face off in knife-edge Brazil election',
    'Brazil votes today: Lula, Bolsonaro deliver final push to their campaigns',
    'Présidentielle au Brésil : En Amazonie, « la politique de Lula sur la déforestation a porté ses fruits »',
])
def test_a_national_election_is_detected_where_it_happens(title):
    assert ('election', 'BR') in _found(title)                          # avant : aucun événement


def test_a_contested_result_is_a_political_crisis():
    found = _found('Bolsonaro, backed by Trump, says Brazil election was rigged and refuses to concede')
    assert ('political_crisis', 'BR') in found


@pytest.mark.parametrize('title', [
    'Agricultural runoff pollutes the river after heavy rain',                  # ruissellement, pas un second tour
    "Un coup de pouce de l'État pour les PME",                                    # « coup » n'est pas un coup d'État
    'Parliament votes on the 2027 budget',                                       # vote au parlement
])
def test_ordinary_words_do_not_make_a_political_event(title):
    assert not any(t in ('election', 'political_crisis') for t, _ in _found(title))


def test_the_validator_knows_both_types():
    assert 'political_crisis :' in det._VALIDATION_PROMPT and 'election :' in det._VALIDATION_PROMPT
    assert det._EVENT_DOMAIN['political_crisis'] == det._EVENT_DOMAIN['election'] == 'geopolitique'


# ── OMEGA : une crise politique est un risque pour le pays, une élection un rendez-vous ──────────────────────────────

def test_a_political_crisis_enters_the_graph_and_an_election_as_a_dated_rendezvous():
    events = [{'id': 1, 'type': 'political_crisis', 'location': 'Brésil', 'confidence': 0.8, 'age_days': 0.5},
              {'id': 2, 'type': 'election', 'location': 'Brésil', 'confidence': 0.9, 'age_days': 1.0},
              {'id': 3, 'type': 'election', 'location': 'Brazil', 'confidence': 0.7, 'age_days': 2.0}]
    kept = og.select_events(events)
    crisis = next(e for e in kept if e['type'] == 'political_crisis')
    assert crisis['_evidence'] == pytest.approx(0.8 * 2 ** (-0.5 / 7), abs=1e-3)     # avant : capteur, sans preuve
    elections = [e for e in kept if e['type'] == 'election']
    assert len(elections) == 1 and len(elections[0]['merged']) == 1                # une histoire par pays
    assert not og.carries_supply_risk({'_etype': 'political_crisis'})              # une crise ne coupe pas une récolte


def _event(nid, etype, delta):
    return {'id': nid, 'type': 'event', 'label': nid, 'location': 'Brésil', 'delta': delta, 'value': 0.6,
            '_etype': etype, 'event_type': etype, 'zone': 'BR'}


def test_a_political_crisis_in_brazil_weighs_on_brazilian_equities_not_an_election():
    """Chemin déjà en place (événement situé → actifs exposés au pays) : il prouve que le nouveau type l'emprunte, et
    qu'un rendez-vous (variation nulle) ne donne aucune direction."""
    assets = {'PBR': {'class': 'stock', 'country_expo': ['BR'], 'tickers': ['PBR']}}
    crisis = od.compute_directions({'nodes': [_event('evt_br', 'political_crisis', 0.8)], 'links': []}, assets,
                                   regime=_REGIME, refuge={})
    assert crisis['assets']['PBR']['intelligence']['direction'] == 'down'
    vote = od.compute_directions({'nodes': [_event('evt_vote', 'election', 0.0)], 'links': []}, assets,
                                 regime=_REGIME, refuge={})
    assert vote['assets']['PBR']['intelligence']['direction'] is None          # rendez-vous : aucune direction


# ── Plafond des candidats (relevé du serveur du 28/10/2026) ──────────────────────────────────────────────────────────

def test_a_small_story_of_another_type_is_not_crowded_out_by_big_ones():
    """Sur 2 904 articles en 6 heures, les 10 plus gros candidats, tous types confondus, laissaient sous le plafond la
    crise politique au Brésil (4 articles, rang 21), les trois crises diplomatiques et six des sept histoires de
    sanctions. Ici : 21 histoires d'élection de 3 articles chacune, et une crise politique d'un seul article."""
    places = ['France', 'Allemagne', 'Italie', 'Espagne', 'Japon', 'Inde', 'Mexique', 'Canada', 'Pologne', 'Suède',
              'Norvège', 'Kenya', 'Nigeria', 'Égypte', 'Turquie', 'Grèce', 'Portugal', 'Chili', 'Pérou', 'Argentine',
              'Colombie']
    titles = [f'{p} : élection présidentielle, jour {k}' for p in places for k in range(3)]
    titles.append('Bolsonaro says the Brazil result was rigged and refuses to concede')
    arts = [{'id': i, 'title': t, 'summary': '', 'source_name': 'test'} for i, t in enumerate(titles)]
    # Plafond de 20, celui du relevé (40 depuis l'addendum 78) : la règle de priorité se vérifie à plafond atteint
    kept = det.select_candidates(det._story_buckets(arts), limit=20)
    assert ('political_crisis', 'BR') in {(c['type'], oz.zone_of(c['location'])) for c in kept}   # avant : écartée
    assert len(kept) == 20
    assert [c['article_count'] for c in kept] == sorted((c['article_count'] for c in kept), reverse=True)
