"""
Gentilés de tous les pays du dictionnaire des lieux, en français et en anglais (addendum 113) : table générée depuis le
relevé Wikidata du 15/11/2026. Les titres marqués « réel » viennent des histoires « Global » relevées sur le serveur le
14/11/2026 : non situés par l'ancienne table, ils le sont par la nouvelle (les tests correspondants échouent sur
l'ancien code). Le relevé est versionné ; la table se régénère par `tools/build_world_demonyms.py`.
"""

import pytest

from Flask.lib import omega_zones as z
from Flask.lib.world_demonyms import SHARED_DEMONYMS, WORLD_DEMONYMS


@pytest.mark.parametrize('title, place', [
    ("‘We kept silent’: After Vucic’s election setback, Serbian broadcaster apologises for years of media bias",
     'RS'),                                                                            # réel
    ('Kenyans Made a Living Writing College Essays. Then A.I. Arrived.', 'KE'),      # réel
    ('Malaysian woman who stabbed boyfriend to death over sex demand gets 12 years', 'MY'),   # réel
    ('Les éleveurs tchadiens fuient les inondations près du lac', 'TD'),             # construit : gentilé français
    # (« Les soldats tchadiens attaqués… » : nationalité d'un acteur armé, sans lieu depuis l'addendum 118)
])
def test_a_demonym_of_any_country_places_the_article(title, place):
    assert z.countries_named(z.locate(title)) == [place]


def test_a_demonym_two_countries_share_is_not_taken_and_the_hand_written_one_stays():
    assert 'congolese' in SHARED_DEMONYMS and 'Congolese' not in WORLD_DEMONYMS
    assert z.ALL_DEMONYMS['Congolese'] == 'CD'                    # table écrite à la main, inchangée
    assert z.locate('Dominican officials meet') == 'Global'       # République dominicaine ou Dominique : absent


def test_georgian_names_no_country():
    assert not any(cc == 'GE' for cc in WORLD_DEMONYMS.values())
    assert z.locate('Georgian voters head to the polls') == 'Global'


@pytest.mark.parametrize('title', ['Naval incident in the Indian Ocean', "Incident naval dans l'océan Indien",
                                   'Latin American leaders meet', 'Les dirigeants latino-américains se réunissent'])
def test_a_demonym_inside_a_sea_or_a_continent_names_no_country(title):
    # Sans ces noms composés, la nouvelle table lirait l'Inde dans l'océan ; l'ancienne lisait déjà les États-Unis dans
    # « Latin American » (ce cas échoue sur l'ancien code)
    assert z.locate(title) == 'Global'


def test_english_demonyms_keep_their_capital_and_french_ones_are_lower_case():
    assert WORLD_DEMONYMS['Serbian'] == 'RS' and WORLD_DEMONYMS['serbe'] == 'RS'
    assert all(f[:1].isupper() or f[:1].islower() for f in WORLD_DEMONYMS)
    assert z.locate('they serbian the dish') == 'Global'          # anglais sans majuscule : aucun pays
