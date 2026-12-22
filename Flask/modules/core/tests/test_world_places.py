"""
Registre mondial des lieux, phase 1 (décisions de l'auteur du 27/11/2026, addendum 119) : localités de 15 000 habitants
ou plus et divisions de premier niveau de GeoNames, en écriture latine, lues par `locate` après les tables écrites.

Titres marqués « réel » : relevé de production du 27/11/2026 (addendum 118) ; les autres sont construits. Les tests
marqués « avant » échouent sur l'ancien code (le lieu n'y était pas lu, ou l'était à tort). Les tests lisent le registre
généré et versionné (Flask/lib/world_places.json.gz) : ils prouvent les règles sur les vraies données de GeoNames, pas sur
les articles du serveur (commande de mesure : voir l'addendum 119).
"""

import gzip
import json
import os

import pytest

from Flask.lib import omega_zones as oz
from Flask.tasks import event_detector_tasks as ed

NAMES = {'UA': 'Ukraine', 'RU': 'Russie', 'US': 'États-Unis', 'IT': 'Italie', 'FR': 'France', 'CA': 'Canada',
         'SY': 'Syrie', 'YE': 'Yémen', 'NG': 'Nigeria', 'IN': 'Inde', 'PK': 'Pakistan', 'JP': 'Japon', 'AT': 'Autriche',
         'MX': 'Mexique', 'BR': 'Brésil', 'IL': 'Israël', 'PS': 'Palestine', 'EG': 'Égypte', 'OM': 'Oman',
         'ZA': 'Afrique du Sud', 'ES': 'Espagne', 'PT': 'Portugal', 'MA': 'Maroc', 'TN': 'Tunisie', 'CM': 'Cameroun',
         'NG': 'Nigeria', 'PA': 'Panama', 'SN': 'Sénégal', 'UZ': 'Ouzbékistan', 'DE': 'Allemagne', 'QA': 'Qatar',
         'IQ': 'Irak', 'PH': 'Philippines', 'IR': 'Iran', 'GB': 'Royaume-Uni', 'VE': 'Venezuela', 'HT': 'Haïti', 'BY': 'Biélorussie'}
REGISTRY = os.path.join(os.path.dirname(oz.__file__), 'world_places.json.gz')


def _registry():
    with gzip.open(REGISTRY, 'rt', encoding='utf-8') as fh:
        return json.load(fh)


def _locate(title, summary=''):
    return oz.locate(title, summary, names=NAMES)


# ── Lieux que les tables écrites ne connaissaient pas ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize('title, expected', [
    ('Explosion rocks market in Kramatorsk', 'Donbass'),                 # avant : Global
    ('Shelling of Kupyansk continues', 'Kharkiv'),                       # avant : Global
    ('Strike on Pokrovsk kills two', 'Donbass'),                         # avant : Global ; pas l'ancien nom d'Engels
    ('Two people killed in airstrike on Hodeida port', 'Yémen'),         # avant : Global
    ('Clashes erupt in Homs', 'Syrie'),                                  # avant : Global ; Homs de Libye, 4 fois moins peuplée
    ('Attaque de drones à Kharkov', 'Kharkiv'),                          # avant : Global ; graphie de la presse russe
    ('Inondations à Nancy', 'France'),                                   # avant : Global
    ('Protests in Lagos over fuel prices', 'Nigeria'),                   # avant : Global
    ('Rafah crossing reopens', 'Gaza'),                                  # avant : Global
])
def test_a_registered_place_locates_the_article(title, expected):
    assert _locate(title) == expected


def test_a_claimed_republic_is_its_theatre_place():                      # réel ; avant : Russie (« Russian » du corps)
    title = 'Drone attack disrupts TV, radio broadcasts in Lugansk People’s Republic — authorities'
    body = 'Specialists from the Russian Television and Radio Broadcasting Network are working to restore the equipment'
    assert _locate(title, body) == 'Donbass'


def test_a_place_inside_a_region_of_another_country_is_a_smaller_homonym():   # réel (corps) ; avant : Kharkiv aussi
    # Sosnovy Bor est une ville russe de 65 000 habitants ; « in the Kharkov Region » désigne un village homonyme
    assert _locate('Sosnovy Bor in the Kharkov Region liberated') == 'Kharkiv'
    assert _locate('Fire in Sosnovy Bor nuclear plant town') == 'Russie'


# ── Homonymes ────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_an_unresolved_homonym_without_a_clear_majority_locates_nothing():
    # Victoria : Canada (290 000 habitants), États-Unis (95 000), Philippines… : aucun deux fois plus peuplé que le suivant
    assert _locate('Fire in Victoria forces evacuations') == 'Global'


def test_another_place_of_the_article_confirms_a_homonym():
    assert _locate('Fire in Victoria forces evacuations', 'Officials in British Columbia said') == 'Canada'
    assert _locate('Fire in Victoria, Texas forces evacuations') == 'États-Unis'


def test_a_division_without_population_shared_by_two_countries_locates_nothing():
    assert _locate('Floods hit Punjab') == 'Global'


# ── Noms qui sont aussi des mots, des personnes ou des marques ──────────────────────────────────────────────────────

@pytest.mark.parametrize('title', [
    'Nice Weather Ahead For The Weekend',                                 # titre anglais à majuscules
    'Reading List: Books To Read',
    'Orange Raises Prices',
])
def test_a_common_english_word_is_never_a_place(title):
    assert _locate(title) == 'Global'


@pytest.mark.parametrize('title', [
    'Jackson says talks will resume',
    'Florence Pugh joins cast',
    'Toyota recalls 1 million cars',
    'Lagos traders protest fuel prices',
    'Le maire de Vienne démissionne',
])
def test_a_person_brand_or_french_word_needs_a_place_preposition(title):
    assert _locate(title) == 'Global'


@pytest.mark.parametrize('title, expected', [
    ('Floods in Florence', 'Italie'),
    ('Rencontre à Vienne sur le nucléaire iranien', 'Autriche'),
])
def test_after_a_place_preposition_the_name_is_a_place(title, expected):
    assert _locate(title) == expected


def test_a_lowercase_name_is_not_a_place():
    assert _locate('the kramatorsk plant was mentioned in passing') == 'Global'


# ── Tables écrites et autres lectures ────────────────────────────────────────────────────────────────────────────────

def test_the_written_tables_keep_their_meaning():
    assert _locate('Strike in Kherson') == 'Kherson'
    assert _locate('Drone attack on Kyiv oblast') == 'Ukraine'
    assert 'tripoli' not in _registry()['places'] and 'tripoli' not in _registry()['ambiguous']


def test_naming_mode_does_not_read_the_registry():
    # `countries_in` (titres d'événements, causes des chaînes) garde ses tables : le registre ne situe qu'un article
    assert oz.countries_in('Explosion rocks market in Kramatorsk', NAMES) == []


def test_a_missing_registry_is_reported_and_locates_nothing(monkeypatch, caplog):
    saved = dict(oz._WORLD_REGISTRY)
    oz._WORLD_REGISTRY.clear()
    def fail(*_a, **_k):
        raise FileNotFoundError('world_places.json.gz')
    monkeypatch.setattr(gzip, 'open', fail)
    try:
        assert _locate('Explosion rocks market in Kramatorsk') == 'Global'
        assert 'registre mondial des lieux illisible' in caplog.text
    finally:
        oz._WORLD_REGISTRY.clear()
        oz._WORLD_REGISTRY.update(saved)


# ── Nom du média à la fin d'un titre ─────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize('title, expected', [
    ('Tanker seized in Gulf waters, crew detained - The Times of India', 'Tanker seized in Gulf waters, crew detained'),
    ('Ceasefire talks stall again in Doha | France 24', 'Ceasefire talks stall again in Doha'),
    ('Ukraine war - live: Russia strikes Kyiv', 'Ukraine war - live: Russia strikes Kyiv'),
    ('Russia - Ukraine', 'Russia - Ukraine'),
])
def test_a_trailing_publisher_name_is_removed(title, expected):
    assert oz.without_publisher(title) == expected


def test_a_publisher_name_does_not_locate_the_article():                  # avant : Inde
    assert _locate('Tanker seized in Gulf waters, crew detained - The Times of India') == 'Global'


# ── Projet d'attaque déjoué ─────────────────────────────────────────────────────────────────────────────────────────

def test_a_foiled_plot_is_not_an_act():                                    # réel ; avant : conflit
    assert ed.not_an_act(oz._norm('What is known about FSB foiling terrorist attack targeting senior military officer'))
    # « thwarts » rapporte souvent une attaque interceptée : ce n'est pas un projet (mesure du 27/11/2026)
    assert not ed.not_an_act(oz._norm('Bahrain thwarts drone attack, Iran claims targeting US military radar'))


# ── Règles de construction, sur le registre généré ──────────────────────────────────────────────────────────────────

def test_the_registry_follows_its_build_rules():
    data = _registry()
    places, ambiguous, head = data['places'], data['ambiguous'], set(data['head'])
    strict, titled = set(data['strict']), set(data['titled'])
    for word in ('nice', 'reading', 'split', 'mobile', 'orange', 'hamburg', 'manila'):
        assert word in strict or (word not in places and word not in ambiguous)   # mot courant : lieu notable, ou rien
    assert 'hamburg' in strict and 'manila' in strict and 'qom' in strict
    assert {'cape town', 'salt lake city'} <= titled
    for name in ('hamas', 'iskander', 'vulcan', 'maga', 'toyota', 'obama', 'mandela', 'jackson', 'les'):
        assert name not in places and name not in ambiguous                     # plus connu comme autre chose
    for name in ('florence', 'nancy', 'vienne'):
        assert name in head                                                     # après préposition seulement
    assert places['kharkov'][0] == 'Kharkiv' and places['zaporozhye'][0] == 'Zaporijia'
    assert places['avdiivka'][0] == 'Donbass' and places['simferopol'][0] == 'Crimea'
    assert places['jabalia'][0] == 'Gaza'
    assert 'GeoNames' in data['source'] and 'CC BY 4.0' in data['source']


# ── Corrections tirées de la mesure du 27/11/2026 (198 044 articles, 30 jours) ───────────────────────────────────────

@pytest.mark.parametrize('title', [
    'Trump Throws Vance Under Bus as MAGA Crackup Over Losses Turns Vicious',        # réel ; avant : Cameroun (Maga)
    "La France insoumise annonce vouloir sortir de l’OTAN et tourner le dos",       # réel ; avant : Nigeria (Otan)
])
def test_an_acronym_in_capitals_is_not_a_place(title):
    assert _locate(title) in ('Global', 'France')                 # France : « La France insoumise », règle existante


@pytest.mark.parametrize('title', [
    'Ce que cache le débat proposé par Édouard Philippe à David Lisnard',            # réel ; avant : Panama (David)
    'Police : le syndicat Alliance lance un ultimatum à Laurent Nuñez',               # réel ; avant : Guyane
    'Portugal and Morocco will host the 2027 Dakar Rally after attacks on the kingdom',   # réel (corps) ; avant : Sénégal
])
def test_a_place_followed_by_another_proper_name_is_part_of_that_name(title):
    assert _locate(title) in ('Global', 'Portugal')


def test_a_place_followed_by_a_word_saying_what_it_is_still_counts():
    assert _locate('Ambulance nurse wounded in Ukrainian drone strike on Zaporozhye Region') == 'Zaporijia'   # réel
    assert _locate('Russian Troops Liberate Two Communities In Kramatorsk Area') == 'Donbass'   # titre à majuscules


def test_every_word_of_a_compound_name_must_be_capitalised():
    # « Spanish Village » est une localité de Californie ; « Spanish village » : un village espagnol (réel ; avant : É.-U.)
    assert _locate('Spanish village gathers for memorial Mass for train crash victims') == 'Espagne'


def test_a_continent_is_not_a_place():
    assert _locate('Africa: Security Council Live - Can Conflict Resolution Keep Pace') == 'Global'   # réel ; avant : Tunisie


def test_a_compound_of_common_words_counts_outside_title_case():
    assert _locate("Cape Town court shuts down Ramaphosa's Farmgate scandal") == 'Afrique du Sud'    # réel ; avant : Global


def test_a_name_better_known_as_something_else_is_not_a_place():
    # Wikidata : Hamas (organisation) et Iskander (missile) sont plus connus que les lieux qui portent ces noms
    assert _locate('Le chef de la sécurité intérieure du Hamas tué à Gaza dans une frappe israélienne') == 'Gaza'   # réel ; avant : Allemagne
    assert _locate('La Russie va lancer 30 missiles Iskander') == 'Russie'                          # réel ; avant : Ouzbékistan


def test_a_past_war_is_not_an_act():                                                              # réel ; avant : conflit
    text = oz._norm('11-Novembre en Corse : la Corse commémore ses milliers de morts de la Grande Guerre')
    assert not ed._hits('conflict_escalation', text, 'fr')
    assert ed._hits('conflict_escalation', oz._norm('Missile strike kills five, the largest attack since World War II'),
                    'en')


@pytest.mark.parametrize('title, expected', [
    ('Explosions heard in Hamburg port overnight', 'Allemagne'),
    ('Protesters gathered in Manila on Sunday', 'Philippines'),
    ('Several drones were shot down near Qom', 'Iran'),
])
def test_a_notable_place_named_like_a_common_word_counts_mid_sentence(title, expected):   # avant : Global
    assert _locate(title) == expected


@pytest.mark.parametrize('title', [
    'Hamburg prices rise again',                       # tête de phrase : la majuscule est grammaticale
    'Explosions Heard In Hamburg Port Overnight',      # titre à majuscules
    'Officials of the European Union met in private',  # « Union » après une majuscule
])
def test_a_common_word_place_does_not_count_where_its_capital_says_nothing(title):
    assert _locate(title) == 'Global'


def test_a_former_name_made_of_common_words_is_not_a_place():      # réel ; avant : Maroc (ancien nom de Casablanca)
    assert _locate('White House insider calls for impeachment', 'White House under lockdown as car crashes nearby') \
        == 'Global'


def test_a_place_in_capitals_in_a_dateline_still_counts():         # réel ; un sigle a cinq lettres au plus
    assert _locate('Ex-law school dean declines to testify', 'DUMAGUETE CITY — Former law dean declined') == 'Philippines'


# ── Corrections tirées de la seconde mesure du 27/11/2026 (192 698 articles) ───────────────────────────────────────

@pytest.mark.parametrize('title, body', [
    ("En 1942, la Grande-Bretagne a testé un navire de glace", ''),                       # réel ; avant : France
    ("589 millions d’enfants vivent dans une zone de guerre, selon l’ONG Save the Children", ''),   # réel ; avant : Bénin
    ('LOCAL ELECTIONS 2026: DA goes on coalition offensive as battle for Nelson Mandela Bay begins', ''),  # réel ; Ghana
    ("Who Is Jon Ossoff, Democrat Senator Dubbed As The 'Next Barack Obama’?", ''),       # réel ; avant : Japon
    ('The media regulator has a vendetta against the ABC’s Four Corners', ''),             # réel ; avant : É.-U.
])
def test_a_name_inside_a_longer_proper_name_or_a_person_is_not_a_place(title, body):
    assert _locate(title, body) == 'Global'


def test_a_commune_of_tahiti_is_placed_in_french_polynesia():
    # réel ; avant le 27/11 : Albanie ; avant le 29/11 : « Global » (Tahiti n'était pas reconnu) ; Tahiti est rattaché à la
    # Polynésie française, donc à la France (addendum 122)
    assert _locate("Élections municipales à Tumara'a", 'Tahiti le 5 novembre 2026. Les prochaines élections anticipées') \
        == 'Polynésie française'


def test_a_place_joined_to_another_place_by_a_hyphen_still_counts_first():
    assert _locate('Five killed in attacks on the city bus', 'The military attacked a Lisichansk-Lugansk city bus') \
        == 'Donbass'


# ── Seuil des homonymes (décision de l'auteur du 28/11/2026) : 1,67 fois le suivant, et au moins aussi connu ─────────

def test_the_most_populous_homonym_wins_at_two_thirds_more_when_it_is_as_well_known():
    # Peterborough : Royaume-Uni 163 000 habitants (84 articles Wikipédia), Canada 86 000 (44) ; 1,9 fois : avant, rien
    assert _locate('Fire in Peterborough forces evacuations') == 'Royaume-Uni'


def test_the_most_populous_homonym_does_not_win_when_it_is_less_known():
    # Valencia : Venezuela 1,62 million (72 articles), Espagne 824 000 (138) : la presse parle surtout de l'espagnole
    assert _locate('Floods in Valencia kill dozens') == 'Global'
    assert _locate('Floods in Valencia kill dozens', 'Spanish authorities said') == 'Espagne'


# ── Corrections tirées de la troisième mesure (28/11/2026, 193 709 articles) ────────────────────────────────────────

def test_a_country_possessive_before_a_place_does_not_make_it_part_of_a_name():         # réel ; avant : États-Unis
    assert _locate('Nvidia spy scandal', 'A car bomb killed the chief navigator of Russia’s St. Petersburg-based '
                   'Air Defence Forces Army') == 'Russie'
    assert _locate('Ukraine’s Zaporizhzhia faces threat as Russian drones close in') == 'Zaporijia'


def test_the_white_house_is_not_a_place_of_the_registry():                              # réel ; avant : Algérie, France
    assert _locate('La Maison Blanche confirme un prochain sommet inédit', 'La Maison Blanche a officialisé') == 'Global'


def test_a_short_name_better_known_as_something_else_is_not_a_place():                 # réel ; avant : Nigeria (Otan)
    assert _locate('Guerre en Ukraine : une adhésion à l’Otan contre un retrait du Donbass ?') == 'Donbass'


def test_a_compound_of_common_words_shadowed_by_a_better_known_place_is_not_a_place():  # réel ; avant : Bahamas
    assert _locate('How to donate your Halloween candy on Long Island through Treats for Troops') == 'Global'


def test_a_name_with_lowercase_linking_words_is_a_place():
    assert _locate('Protests in Port-au-Prince turn violent') == 'Haïti'


def test_a_homonym_more_populous_but_less_known_needs_confirmation():                  # réel ; avant : Biélorussie
    assert _locate('Attaque du Café de la Plage à Brest', 'Douze prévenus ont comparu au tribunal de Brest') == 'Global'


def test_a_place_followed_by_a_hyphen_and_a_name_that_is_no_place_is_part_of_it():    # réel ; avant : Portugal
    assert _locate('Procès de la Madone à Porto-Vecchio : la justice au cœur des tensions') == 'Global'
