"""
Un titre qui ne nomme aucun lieu mais une personnalité inscrite au Politico-Meter est situé dans le pays de cette personnalité
(décision de l'auteur du 29/11/2026, addendum 129). Limite assumée par l'auteur : seules les personnalités inscrites sont lues.

Constat (relevé du serveur du 30/11/2026, 14 jours) : 4 536 titres nomment une personnalité inscrite, dont 2 309 sans aucun
lieu. Leur lieu venait du résumé, parfois faux (« Raskin: Entire Trump Admin Is a Business… » : Turquie ; « Netanyahu… » :
le Golan, donc la Syrie ; « Пашинян… » : le Karabakh), ou il n'y en avait pas (« Mélenchon appelle à sévèrement punir les
policiers… » : Global).

Règles tranchées ailleurs et reprises : un lieu nommé par le titre garde la priorité ; plusieurs pays, aucun (règle 8) ; un
bloc (« EU ») n'est pas un pays ; pour un conflit, une crise diplomatique ou des sanctions, le pays d'un responsable ne situe
pas l'article (addendum 118). Doublure : le registre (`personalities.set_entries`), tiré des fiches de départ du
Politico-Meter ; le contenu réel de `pm_personalities` se lit sur le serveur (commande de l'addendum 129).
"""

import pytest

from Flask.lib import omega_zones as z
from Flask.lib import personalities

REGISTRY = [
    {'country_code': 'US', 'name': 'Donald Trump', 'keywords': '["Donald Trump", "Trump"]', 'enabled': True},
    {'country_code': 'FR', 'name': 'Jean-Luc Mélenchon', 'keywords': '["Jean-Luc Mélenchon", "Mélenchon", "Melenchon"]',
     'enabled': True},
    {'country_code': 'RU', 'name': 'Vladimir Putin', 'keywords': '["Vladimir Putin", "Putin", "Путин"]', 'enabled': True},
    {'country_code': 'CN', 'name': 'Xi Jinping', 'keywords': '["Xi Jinping"]', 'enabled': True},
    {'country_code': 'EU', 'name': 'Friedrich Merz', 'keywords': '["Friedrich Merz", "Merz"]', 'enabled': True},
    {'country_code': 'AM', 'name': 'Nikol Pashinyan', 'keywords': '["Pashinyan", "Пашинян"]', 'enabled': False},
    {'country_code': 'US', 'name': 'Marco Rubio', 'keywords': '["Marco Rubio", "Rubio"]', 'enabled': True},
    {'country_code': 'US', 'name': 'Elon Musk', 'keywords': '["Elon Musk", "Musk"]', 'enabled': True},
]


@pytest.fixture(autouse=True)
def registry():
    personalities.set_entries(REGISTRY)
    yield
    personalities.set_entries(None)


@pytest.mark.parametrize('title, summary, place', [
    ("Garcia: Congress Will Go 'Directly to the Court' to Hold Trump, Family Accountable", '', 'États-Unis'),
    ('Mélenchon appelle à «sévèrement punir» les policiers qui ont manifesté devant Beauvau', '', 'France'),
    # le résumé nommait la Turquie : la personnalité du titre passe avant
    ('Raskin: Entire Trump Admin Is a Business Doing Governing on the Side',
     'Like Turkey under its president, the administration mixes business and power.', 'États-Unis'),
    ('Путин включил в состав СПЧ ведущую Тутту Ларсен', '', 'Russie'),
])
def test_a_title_naming_one_personality_and_no_place_takes_its_country(title, summary, place):
    assert z.locate(title, summary) == place


@pytest.mark.parametrize('title, summary, place', [
    ('Trump, Putin and Xi Jinping in historic trilateral meeting', '', 'Global'),     # trois pays : aucun
    ('„Schon immer da“: Friedrich Merz outet sich als Fan von Schlager-Star', '', 'Global'),   # un bloc n'est pas un pays
    ('Пашинян опубликовал проект новой конституции', 'Карабах', 'Karabakh'),          # inactive dans le registre
    ('Macron visits Kyiv as Trump calls Putin', '', 'Ukraine'),                       # le lieu du titre garde la priorité
])
def test_the_personality_rule_does_not_override_what_it_cannot_establish(title, summary, place):
    assert z.locate(title, summary) == place


def test_in_a_conflict_the_country_of_an_official_does_not_place_the_article():
    title, summary = 'Raskin: Entire Trump Admin Is a Business Doing Governing on the Side', 'Turkey'
    assert z.locate(title, summary, institutions=True) == 'Turquie'                   # comme avant (addendum 118)


def test_an_unreadable_registry_places_nothing(monkeypatch):
    personalities.set_entries(None)
    monkeypatch.setattr(personalities, '_read_registry', lambda: (_ for _ in ()).throw(RuntimeError('table absente')))
    assert z.locate('Trump pardons turkeys Freedom and Feathers', '') == 'Global'
    assert personalities._STATE['error'] and 'table absente' in personalities._STATE['error']


# --- un nom propre porte sa majuscule (décision de l'auteur du 30/11/2026, addendum 130) ------------------------------------
# Relevé du 30/11/2026 : « Scientists X-Ray a Narwhal Tusk… » était lu comme Donald Tusk, la reconnaissance du Politico-Meter
# ignorant la casse. Les homonymes ci-dessous sont ceux des mots-clés réels du registre de départ (Trump, Rubio, Musk, inscrits
# sous les États-Unis) : l'ancienne lecture les situait aux États-Unis.

@pytest.mark.parametrize('title', [
    'The trump card of the opposition',                     # « trump » : l'atout
    'El príncipe rubio sorprende en la gala',               # « rubio » : blond
    'Notes of musk and amber: the perfumes of the winter',  # « musk » : le musc
])
def test_a_common_word_is_not_a_personality(title):
    assert z.locate(title, '') == 'Global'


@pytest.mark.parametrize('title, place', [
    ('Rubio warns of new tariffs on European steel', 'États-Unis'),
    ('MÉLENCHON appelle à sévèrement punir les policiers', 'France'),     # en capitales : la majuscule y est
    ('trump card as Trump speaks to the press', 'États-Unis'),             # une seule occurrence à majuscule suffit
    ('путин включил в состав СПЧ ведущую', 'Russie'),                      # autre alphabet : lu comme au Politico-Meter
])
def test_a_proper_noun_with_its_capital_still_places_the_article(title, place):
    assert z.locate(title, '') == place


@pytest.mark.parametrize('title, place', [
    # relevé du 01/12/2026 (addendum 131) : trois titres justes perdus par la majuscule ; un mot dérivé d'un nom accentué,
    # lu en sous-chaîne, désigne la personnalité ou son mouvement
    ('Comment se passe la révolution mélenchoniste dans les mairies de banlieue lyonnaise?', 'France'),
    ('Présidentielle 2027 Coming out mélenchoniste chez les Arnault', 'France'),
])
def test_a_word_derived_from_an_accented_name_still_places_the_article(title, place):
    assert z.locate(title, '') == place

