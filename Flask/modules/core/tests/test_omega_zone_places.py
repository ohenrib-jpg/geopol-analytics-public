"""
`omega_zones.zone_of` lit la table des lieux infranationaux (décision de l'auteur du 11/11/2026, addendum 106).

Constat : `zone_of` ignorait `PLACE_COUNTRIES` ; une histoire située à Hong Kong, au Tigré, au Darfour ou à Goma n'avait
aucune zone, alors que `countries_named` la rattachait à son pays : elle n'était ni fusionnée avec les histoires de même
type de ce pays (C6), ni regroupée dans son théâtre (O3). Ces tests échouent sur l'ancien `zone_of` (None). Les
événements sont des doublures : ils prouvent la logique, pas les histoires du serveur.
"""

from Flask.lib import omega_directions as od
from Flask.lib import omega_zones as oz

NAMES = {'CN': 'Chine', 'ET': 'Éthiopie', 'SD': 'Soudan', 'CD': 'RD Congo', 'FR': 'France'}


def test_a_subnational_place_takes_the_zone_of_its_country():
    assert oz.zone_of('Hong Kong', NAMES) == 'CN'
    assert oz.zone_of('Tigray', NAMES) == oz.zone_of('Amhara', NAMES) == 'ET'
    assert oz.zone_of('Darfour', NAMES) == 'SD'
    assert oz.zone_of('Goma', NAMES) == oz.zone_of('Ituri', NAMES) == 'GREAT_LAKES'      # RD Congo, Grands Lacs


def test_theatre_places_and_unknown_places_are_unchanged():
    assert oz.zone_of('Gaza', NAMES) == 'ISRAEL_PALESTINE' and oz.zone_of('Cachemire', NAMES) == 'KASHMIR'
    assert oz.zone_of('Paris', NAMES) is None                       # une ville situe un article, pas une zone
    assert oz.zone_of('Atlantique Nord', NAMES) is None


def test_a_place_whose_countries_span_two_zones_has_none(monkeypatch):
    monkeypatch.setitem(oz.PLACE_COUNTRIES, 'Frontière test', ['ET', 'SD'])
    assert oz.zone_of('Frontière test', NAMES) is None              # règle 8 : aucune zone supposée


def test_a_hong_kong_story_merges_with_a_chinese_story_of_the_same_type():
    events = [{'id': 1, 'type': 'social_unrest', 'location': 'Hong Kong', 'e': 0.7},
              {'id': 2, 'type': 'social_unrest', 'location': 'Chine', 'e': 0.5}]
    merged = oz.merge_events(events, 'e', NAMES)
    assert len(merged) == 1 and merged[0]['zone'] == 'CN'        # avant : deux sources


def test_a_hong_kong_event_shares_the_chinese_theatre():
    nodes = {'hk': {'type': 'event', 'location': 'Hong Kong'}, 'cn': {'type': 'event', 'location': 'Chine'}}
    assert od.theatre_of(nodes, 'hk', NAMES) == od.theatre_of(nodes, 'cn', NAMES) == 'CN'
