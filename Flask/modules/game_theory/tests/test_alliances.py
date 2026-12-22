"""
Alliances et engagements (liste validée par l'auteur le 06/11/2026, addendum 89) : appartenances datées, nature de
chaque lien, et aucune collision avec la validation des pays d'édition des flux (un bloc n'est jamais un code
ISO 3166-1).
Les appartenances sont la référence versée (`SEED_MEMBERS`) : la base du serveur peut en diverger par configuration.
"""

from datetime import date

from Flask.lib import blocs as B

ROWS = [(b, c, s, u) for b, c, s, u, _src in B.SEED_MEMBERS]
TODAY = date(2026, 11, 6)


def test_no_bloc_code_can_be_taken_for_a_country():
    from Flask.lib.feed_countries import country_error
    from Flask.modules.game_theory.advisory_common import VALID_ISO2
    codes = {c for c, *_ in B.SEED_BLOCS}
    assert not (codes - {'EU'}) & set(VALID_ISO2)          # « EU » : bloc reconnu, déjà refusé comme pays
    assert country_error('FR') is None and country_error('NATO') is not None


def test_memberships_are_dated():
    assert len(B.members_on(ROWS, 'NATO', TODAY)) == 32                       # nato.int, relu le 06/11/2026
    assert 'SE' not in B.members_on(ROWS, 'NATO', date(2024, 3, 6))           # Suède : 07/03/2024
    assert 'FI' in B.members_on(ROWS, 'NATO', date(2023, 4, 4))
    assert 'SY' not in B.members_on(ROWS, 'RSII', date(2025, 1, 1))           # chute du gouvernement Assad
    assert B.members_on(ROWS, 'RU-KP', date(2024, 12, 3)) == set()            # en vigueur le 04/12/2024
    assert B.members_on(ROWS, 'AES', TODAY) == {'ML', 'BF', 'NE'}


def test_each_engagement_says_its_nature_condition_and_source():
    natures = {B.DEFENCE, B.JOINT_FORCE, B.COOPERATION}
    blocs = {c for c, *_ in B.SEED_BLOCS}
    for e in B.ENGAGEMENTS:
        assert e['nature'] in natures and e['bloc'] in blocs and e['source'] and e['condition']
    nature = {(e['bloc'], e['nature']) for e in B.ENGAGEMENTS}
    assert ('NORDEFCO', B.COOPERATION) in nature and ('RSII', B.COOPERATION) in nature   # aucune obligation
    assert ('GCC', B.DEFENCE) in nature and ('GCC', B.JOINT_FORCE) in nature           # accord de 2000, Bouclier


def test_a_country_reads_its_engagements_on_a_date():
    fr = {e['bloc'] for e in B.engagements_of(ROWS, 'FR', TODAY)}
    assert fr == {'NATO', 'EU'}                                                # art. 5 et art. 42.7
    assert {e['bloc'] for e in B.engagements_of(ROWS, 'FR', date(2008, 1, 1))} == {'NATO'}   # avant Lisbonne
    us = {e['bloc'] for e in B.engagements_of(ROWS, 'US', TODAY)}
    assert us == {'NATO', 'US-JP', 'US-PH', 'US-KR', 'ANZUS'}
    am = next(e for e in B.engagements_of(ROWS, 'AM', TODAY) if e['bloc'] == 'CSTO')
    assert 'gelée' in am['status']                                             # Arménie : participation gelée


def test_an_alliance_is_not_a_belligerence():
    # L'engagement de l'OTAN ne couvre pas la guerre qu'un allié mène au dehors (art. 6), et rien n'y est « déclenché »
    nato = next(e for e in B.ENGAGEMENTS if e['bloc'] == 'NATO')
    assert 'art. 6' in nato['condition'] and nato['invoked'] == ['septembre-octobre 2001, après les attentats du '
                                                                 '11 septembre']


def test_the_politico_meter_reads_the_eu_as_before():
    # Le Politico-Meter ne lit que le bloc d'une personnalité dont le « pays » est un bloc (EU) : 27 membres, inchangé
    assert len(B.members_on(ROWS, 'EU', TODAY)) == 27
