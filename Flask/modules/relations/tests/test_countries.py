"""Reconnaissance des pays dans un texte libre anglais : pièges de noms imbriqués, d'États américains, d'adjectifs."""

import pytest

from Flask.modules.relations.countries import find_countries, is_thematic, norm_text, targets_of_regime


@pytest.mark.parametrize('text,expected', [
    ('Modifying the Scope of Products of Canada Subject to the Additional Duties Imposed To Offset Canadian '
     'Discrimination', ['CA']),
    ('PJSC Aeroflot, 1 Arbat St., 119019, Moscow, Russia; Order Renewing Temporary Denial', ['RU']),
    ('International Traffic in Arms Regulations: Syria Country Policy Revision', ['SY']),
    # noms qui en contiennent d'autres : le plus long l'emporte
    ('Papua New Guinea, South Sudan and Guinea-Bissau', ['PG', 'SS', 'GW']),
    ('the Dominican Republic and Dominica', ['DO', 'DM']),
    ('Nigeria and Niger', ['NG', 'NE']),
    # l'État américain n'est pas le pays ; le Nouveau-Mexique n'est pas le Mexique
    ('Savannah, Georgia and New Mexico', []),
    ('the Republic of Georgia', ['GE']),
    # variantes d'écriture
    ("Côte d'Ivoire, Côte d’Ivoire and Cote d Ivoire", ['CI']),
    ("the Democratic People's Republic of Korea, Hong Kong, Turkey and the European Union", ['KP', 'HK', 'TR', 'EU']),
    ('Ivory Coast and Burma', ['CI', 'MM']),
    # adjectifs : « Indian » (tribus) et « Korean » seul sont exclus
    ('Iranian and Venezuelan officials', ['IR', 'VE']),
    ('Indian tribes and the Korean war', []),
    ('', []),
])
def test_find_countries(text, expected):
    assert find_countries(text) == expected


def test_find_countries_excludes_and_deduplicates():
    assert find_countries('United States imports from Canada and Canadian firms', exclude=('US',)) == ['CA']
    assert find_countries('Russia, Russian Federation and Russian banks') == ['RU']


def test_norm_text_removes_accents_and_punctuation():
    assert norm_text("Côte d'Ivoire — Türkiye!") == 'cote d ivoire turkiye'


@pytest.mark.parametrize('regime,expected', [
    ('The Russia (Sanctions) (EU Exit) Regulations 2019', ['RU']),
    ('The Republic of Guinea-Bissau (Sanctions) (EU Exit) Regulations 2019', ['GW']),
    ('The Guinea (Sanctions) (EU Exit) Regulations 2019', ['GN']),
    ("The Democratic People's Republic of Korea (Sanctions) (EU Exit) Regulations 2019", ['KP']),
    ('The Democratic Republic of the Congo (Sanctions) (EU Exit) Regulations 2019', ['CD']),
    ('Russian Harmful Foreign Activities Sanctions', ['RU']),
    ('The Global Human Rights Sanctions Regulations 2020', ['*']),
    ('The Cyber (Sanctions) (EU Exit) Regulations 2020', ['*']),
    ("Isil (Da'esh) and Al-Qaeda (United Nations Sanctions) (EU Exit) Regulations 2019", ['*']),
    ('Hamas Terrorist Attacks', ['*']),
])
def test_targets_of_regime(regime, expected):
    assert targets_of_regime(regime) == expected


def test_thematic_regimes_are_recognised():
    assert is_thematic('The Global Human Rights Sanctions Regulations 2020')
    assert is_thematic('The Cyber (Sanctions) (EU Exit) Regulations 2020')
    assert not is_thematic('The Russia (Sanctions) (EU Exit) Regulations 2019')
