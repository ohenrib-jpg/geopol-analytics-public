"""
Le détecteur d'événements reconnaît tous les pays, pas une centaine (règle de l'auteur du 29/10/2026 : aucune aire
d'étude présupposée).

Constat du 14/11/2026 sur le serveur : « Démission du président du Paraguay » (crise politique, `evt_8673`) était située
« Global », donc rattachée à aucun pays. Relevé dans le conteneur de développement, sur les tables du système : 100 des
201 noms français des fiches « Conseils aux voyageurs » et 100 des 193 noms des membres de l'ONU n'étaient pas reconnus ;
« Guinée-Bissao » était rattachée à la Guinée, « Democratic Republic of the Congo » au Congo-Brazzaville (indications
fausses, règle 8). Ces tests échouent sur l'ancien `omega_zones` ; ils lisent les vraies tables, pas une copie.
"""

import pytest

from Flask.lib import omega_zones as oz
from Flask.lib.omega_graph import _country_names
from Flask.modules.game_theory.advisory_geo import US_NAME_TO_ISO2
from Flask.modules.game_theory.advisory_geo_ext import FR_NAME_TO_ISO2
from Flask.modules.relations.un_names import MEMBERS

NAMES = _country_names()


def _countries(title):
    loc = oz.locate(title, names=NAMES)
    return loc, oz.countries_named(loc, NAMES)


def test_the_paraguay_resignation_is_located_in_paraguay():
    assert _countries('Démission du président du Paraguay') == ('Paraguay', ['PY'])     # avant : ('Global', [])
    assert _countries('Paraguay president resigns')[1] == ['PY']


@pytest.mark.parametrize('title,cc', [
    ('Crise politique en Guinée-Bissao', 'GW'),                                          # avant : GN
    ('Clashes in the Democratic Republic of the Congo', 'CD'),                           # avant : CG
    ('Republic of Korea parliament votes', 'KR'),                                        # avant : aucun
    ('Grève dans les mines du Pérou', 'PE'), ('Copper strike in Chile', 'CL'), ('Argentina default fears', 'AR'),
    ('Coup attempt in Bolivia', 'BO'), ('Manifestations en Ouzbékistan', 'UZ'), ('Elections in Sri Lanka', 'LK'),
])
def test_countries_missing_from_the_old_dictionary_are_recognised(title, cc):
    assert _countries(title)[1] == [cc]


def _table_names():
    for table in (FR_NAME_TO_ISO2, US_NAME_TO_ISO2, MEMBERS):
        for name, cc in table.items():
            if isinstance(cc, str):
                yield name, cc


def test_every_name_of_the_system_tables_is_recognised_or_deliberately_withheld():
    places = {oz._norm(p) for p in oz.PLACE_COUNTRIES}
    excluded = {oz._norm(n) for n in oz.WORLD_EXCLUDED}
    wrong = []
    for name, cc in _table_names():
        key = oz._norm(oz._strip_parenthesis(name))
        if key in places or key in oz.AMBIGUOUS or key in excluded:
            continue                    # règle propre : Hong Kong → Chine, Gaza → IL et PS ; homonymes sans pays
        loc, found = _countries(f'Crise politique : {name}')
        # un territoire désigne son État (décisions de l'auteur du 29/11/2026, addendum 122 : Groenland → Danemark,
        # Martinique → France, Macao → Chine) ; un pays, lui-même
        if found != [oz.state_of(cc)]:
            wrong.append((name, cc, loc, found))
    assert wrong == []


@pytest.mark.parametrize('title', [
    'Dominique de Villepin critique le gouvernement',        # un prénom, pas la Dominique
    'Maurice Lévy quitte Publicis',                          # un prénom, pas Maurice
    'Michael Jordan buys a new team',                        # un nom, pas la Jordanie
    'Chad Smith resigns as CEO',                             # un prénom, pas le Tchad
    'Grenade lancée contre un commissariat',                 # une arme, pas la Grenade
])
def test_a_first_name_or_a_common_noun_names_no_country(title):
    assert _countries(title)[1] == []


def test_compounds_keep_their_own_country():
    assert _countries('Riots in Northern Ireland')[1] == ['GB']                          # pas l'Irlande
    assert _countries("Émeutes en Irlande du Nord")[1] == ['GB']
    assert _countries("Cyclone sur l'île Maurice")[1] == ['MU']
    assert _countries('Manifestations à Hong Kong')[1] == ['CN']                         # convention du 11/11/2026
