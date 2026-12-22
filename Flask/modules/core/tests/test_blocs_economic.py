"""
Blocs économiques de `Flask/lib/blocs.py` (étude multi-blocs, addendum 103) : appartenances datées et sourcées, relues le
11/11/2026. Les dates attendues sont celles des sources citées dans le module (ASEAN, CNUCED, OMC, eur-lex, TASS, sectsco),
écrites à la main ; le test vérifie la référence, pas un calcul.
"""

from datetime import date

from Flask.lib import blocs

ROWS = blocs.seed()['members']


def members(code, on):
    return blocs.members_on(ROWS, code, on)


def test_every_economic_bloc_is_sourced_ranked_between_the_political_and_the_military_and_not_a_country_code():
    economic = [b for b in blocs.SEED_BLOCS if b[2] == 'économique']
    assert {b[0] for b in economic} == {'EU-TR', 'BRICS', 'SCO', 'RCEP', 'CPTPP', 'EAEU', 'USMCA'}
    for code, label, kind, rank, source in economic:
        assert rank == 2 and source.strip() and label.strip() and blocs.is_bloc(code)
        assert blocs.members_known(ROWS, code)
    assert blocs.ECONOMIC_LEVEL[0] == 'EU' and 'UN' not in blocs.ECONOMIC_LEVEL
    assert set(blocs.ECONOMIC_LEVEL) & set(blocs.MILITARY_LEVEL) == set()


def test_memberships_follow_their_dates():
    assert 'IN' in members('BRICS', date(2009, 6, 16)) and 'IN' not in members('BRICS', date(2009, 6, 15))
    assert 'IN' in members('SCO', date(2017, 6, 9)) and 'IN' not in members('SCO', date(2016, 12, 31))
    assert 'KZ' in members('EAEU', date(2015, 1, 1)) and 'KZ' not in members('EAEU', date(2014, 12, 31))
    assert {'CN', 'JP'} <= members('RCEP', date(2022, 1, 1)) and 'KR' not in members('RCEP', date(2022, 1, 31))
    assert 'KR' in members('RCEP', date(2022, 2, 1))
    assert 'JP' in members('CPTPP', date(2018, 12, 30)) and 'GB' not in members('CPTPP', date(2024, 12, 14))
    assert 'GB' in members('CPTPP', date(2024, 12, 15))


def test_the_eu_turkey_customs_union_links_turkey_to_the_union_of_the_day_and_lets_the_uk_go_at_the_end_of_transition():
    assert {'TR', 'FR', 'DE', 'GB'} <= members('EU-TR', date(1996, 1, 2))
    assert 'TR' not in members('EU-TR', date(1995, 12, 30))
    assert 'GB' in members('EU-TR', date(2020, 12, 31)) and 'GB' not in members('EU-TR', date(2021, 1, 1))
    assert 'PL' not in members('EU-TR', date(2004, 4, 30)) and 'PL' in members('EU-TR', date(2004, 5, 1))


def test_a_country_with_no_bloc_stays_without_one_and_an_economic_bloc_never_carries_an_alliance_engagement():
    assert blocs.blocs_of(ROWS, 'TW', date(2024, 1, 13)) == []
    engaged = {e['bloc'] for e in blocs.ENGAGEMENTS}
    assert engaged & set(blocs.ECONOMIC_LEVEL) <= {'EU'}           # l'art. 42.7 du TUE, déjà présent
    for country in ('IN', 'CN', 'KZ', 'JP'):
        assert {e['bloc'] for e in blocs.engagements_of(ROWS, country, date(2026, 1, 1))} <= set(blocs.MILITARY_LEVEL)
