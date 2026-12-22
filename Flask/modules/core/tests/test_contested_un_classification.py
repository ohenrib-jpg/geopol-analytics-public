"""
Souverainetés contestées : l'État de la classification de l'ONU, avec un repère (décisions de l'auteur du 29/11/2026,
addendum 123).

Constat (lecture des titres le 29/11/2026, avant la correction) : le Karabakh comptait pour l'Arménie et l'Azerbaïdjan ;
le Golan pour aucun pays (« Golan », []) ; l'Ossétie du Sud et Tskhinvali, en anglais, nulle part (« Global ») ;
l'Abkhazie, la Transnistrie et Chypre du Nord pour leur État, mais sans repère ; en russe, aucun de ces lieux n'était lu
(« Абхазия », « Приднестровье », « Сухум » : « Global »).

Règles de l'auteur : Karabakh, l'Azerbaïdjan seul (« Exact, vérifié sur les dernières sources disponibles ») ; Golan,
Abkhazie, Ossétie du Sud, Transnistrie, Chypre du Nord : « suivre la classification acceptée par l'ONU [...] avec de toute
façon une pastille ». Résolutions lues sur documents.un.org le 29/11/2026 : S/RES/497 (1981), S/RES/541 (1983),
A/RES/72/282 (2018), A/RES/77/293 (2023).

Tables réelles du système (omega_zones, sovereignty, table russe générée) : ces tests vérifient la lecture des titres, pas
les articles du serveur (commande de l'addendum 123).
"""

import pytest

from Flask.lib import omega_zones as z


def _where(title):
    loc = z.locate(title, '')
    return loc, z.countries_named(loc)


@pytest.mark.parametrize('title', [
    'Clashes in Nagorno-Karabakh',
    'Le Haut-Karabakh vidé de sa population',
    'Протесты в Нагорном Карабахе',
    'Карабах: переговоры',
])
def test_karabakh_counts_for_azerbaijan_alone(title):
    loc, countries = _where(title)
    assert countries == ['AZ']
    assert z.sovereignty_of(loc) is None                   # plus de partage de jure / de facto (septembre 2023)


@pytest.mark.parametrize('title, state', [
    ('Israeli strikes on the Golan Heights', 'SY'),
    ('Plateau du Golan : frappes', 'SY'),
    ('Израиль усилил войска на Голанских высотах', 'SY'),
    ('Abkhazia elections', 'GE'),
    ('Protest in Sukhumi', 'GE'),
    ('Протесты в Абхазии', 'GE'),
    ('Взрыв в Сухуме: есть пострадавшие', 'GE'),          # forme déclinée inconnue de pymorphy3
    ('South Ossetia border', 'GE'),
    ('Tskhinvali talks', 'GE'),
    ('Выборы в Южной Осетии', 'GE'),
    ('Обстрел Цхинвала', 'GE'),
    ('Transnistria gas crisis', 'MD'),
    ('Tiraspol protests', 'MD'),
    ('Ситуация в Приднестровье обострилась', 'MD'),
    ('Митинг в Тирасполе', 'MD'),
    ('Northern Cyprus talks', 'CY'),
    ('Chypre du Nord : négociations', 'CY'),
    ('Election in Turkish Republic of Northern Cyprus', 'CY'),
    ('На Северном Кипре прошли выборы', 'CY'),
])
def test_a_contested_territory_counts_for_its_un_state_with_a_marker(title, state):
    loc, countries = _where(title)
    assert countries == [state]
    marker = z.sovereignty_of(loc)
    assert marker is not None and marker['de_jure'] == [state] and marker['attached_to'] == [state]


def test_the_marker_names_an_authority_that_is_not_a_state_apart_from_the_codes():
    golan = z.sovereignty_of('Golan Heights')
    assert (golan['de_jure'], golan['de_facto'], golan['de_facto_names']) == (['SY'], ['IL'], ['Israël'])
    abkhazia = z.sovereignty_of('Sukhumi')
    assert abkhazia['de_facto'] == []                      # aucun code inventé pour une autorité séparatiste
    assert abkhazia['de_facto_names'] == ['autorités séparatistes (soutien russe)']
    assert '77/293' in abkhazia['note'] and abkhazia['as_of'] == '2026-11-29'
    cyprus = z.sovereignty_of('Chypre du Nord')
    assert cyprus['de_facto'] == [] and '541' in cyprus['note']
    assert z.sovereignty_of('Chypre') is None and z.sovereignty_of('Georgia') is None


# ── Table russe régénérée : noms de territoires qui sont aussi autre chose (tools/build_russian_places.py) ──

@pytest.mark.parametrize('title, label, countries', [
    ('Майкл Дуглас приехал в Москву', 'Russie', ['RU']),       # Douglas, l'acteur, pas l'île de Man
    ('Губернатор штата Мэн', 'Global', []),                    # le Maine, pas l'île de Man
    ('Беспорядки в Кингстоне', 'Jamaïque', ['JM']),            # la capitale d'un État, pas celle de l'île Norfolk
    ('Наводнение в Джорджтауне', 'Guyana', ['GY']),           # pas George Town des îles Caïmans
    ('Стадион в Сен-Дени эвакуирован', 'France', ['FR']),     # Seine-Saint-Denis ou La Réunion : la France
    ('Танкер задержан в Гибралтарском проливе', 'Global', []),  # un détroit n'est pas Gibraltar
    ('Танкер задержан в Гибралтарском проливе у берегов Марокко', 'Maroc', ['MA']),
    ('Беспорядки в Гибралтаре', 'Gibraltar', ['GB']),
])
def test_the_russian_names_of_territories_do_not_take_another_sense(title, label, countries):
    assert _where(title) == (label, countries)
