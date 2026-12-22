"""
Conseil de sécurité de l'ONU : lecture des résolutions et des comptes rendus (votes par État), événements, relevé.

Les fixtures sont de vrais documents du 7 octobre 2026 (`un_texts.json.gz` : texte extrait de 15 résolutions et 12 comptes
rendus ; deux PDF réels : S/RES/2828 et S/PV.10097). L'oracle des votes est indépendant du parseur : le président annonce
lui-même les comptes (« 13 votes in favour, none against and 2 abstentions ») et chaque liste de noms doit les redonner.
"""

import copy
import gzip
import json
import os
from datetime import date, datetime

import pytest

from Flask.modules.game_theory.advisory_common import VALID_ISO2
from Flask.modules.relations import un_docs, un_events, un_names, un_parse, un_runner
from Flask.modules.relations.model import KINDS, LAYERS, SEVERITIES, STANCES
from Flask.modules.relations.store import MemoryStore

FIXTURES = os.path.join(os.path.dirname(__file__), 'fixtures')


def bundle():
    with gzip.open(os.path.join(FIXTURES, 'un_texts.json.gz'), 'rt', encoding='utf-8') as fh:
        return json.load(fh)


TEXTS = bundle()
RES, PV = TEXTS['resolutions'], TEXTS['meetings']


def pdf(name):
    with open(os.path.join(FIXTURES, name), 'rb') as fh:
        return fh.read()


# ---------------------------------------------------------------------------------------------------------------
# Noms d'États
# ---------------------------------------------------------------------------------------------------------------

def test_the_193_member_states_have_distinct_valid_codes():
    assert len(un_names.MEMBERS) == 193
    codes = list(un_names.MEMBERS.values())
    assert len(set(codes)) == 193
    assert set(codes) <= VALID_ISO2
    assert un_names.OBSERVERS['Palestine'] == 'PS' and un_names.OBSERVERS['Holy See'] == 'VA'


@pytest.mark.parametrize('name,iso', [
    ('Denmark', 'DK'), ('United States of America', 'US'), ('United Kingdom of Great Britain and Northern Ireland', 'GB'),
    ('Russian Federation', 'RU'), ('Republic of Korea', 'KR'), ('Democratic Republic of the Congo', 'CD'),
    ('Sierra Leone', 'SL'), ('Türkiye', 'TR'), ('Bolivia (Plurinational State of)', 'BO'), ('Côte d’Ivoire', 'CI'),
    ('Netherlands (Kingdom of the)', 'NL'), ('Congo', 'CG'), ('Guinea-Bissau', 'GW'), ('Syrian Arab Republic', 'SY')])
def test_names_as_written_in_the_records_map_to_one_state(name, iso):
    assert un_names.un_country(name) == iso


def test_an_unknown_name_is_never_guessed():
    assert un_names.un_country('Atlantis') is None and un_names.un_country('') is None


def test_a_name_split_by_the_extraction_is_still_read_but_squeezed_forms_never_collide():
    assert un_names.un_country('Russian Federatio n') == 'RU' and un_names.un_country('Syrian Arab Repu blic') == 'SY'
    assert un_names.un_country('Atlan tis') is None
    by_squeezed = {}
    for key, iso in un_names.NAME_TO_ISO2.items():
        by_squeezed.setdefault(key.replace(' ', ''), set()).add(iso)
    assert all(len(isos) == 1 for isos in by_squeezed.values())          # deux écritures d'un même État, jamais deux États


def test_the_longest_name_wins_and_is_consumed():
    assert un_names.find_states('the United Kingdom of Great Britain and Northern Ireland and France') == ['GB', 'FR']
    assert un_names.find_states('Ireland, the Democratic Republic of the Congo and Papua New Guinea') == ['IE', 'CD', 'PG']
    assert un_names.find_states('Equatorial Guinea and Guinea-Bissau') == ['GQ', 'GW']


# ---------------------------------------------------------------------------------------------------------------
# Accès aux documents
# ---------------------------------------------------------------------------------------------------------------

class Resp:
    def __init__(self, content=b'', status=200):
        self.content, self.status_code = content, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f'HTTP {self.status_code}')


class Session:
    def __init__(self, handler):
        self.handler, self.calls = handler, []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params))
        result = self.handler(params)
        if isinstance(result, Exception):
            raise result
        return result


def test_a_published_symbol_is_a_pdf_and_an_unpublished_one_is_none_not_an_error():
    session = Session(lambda p: Resp(pdf('un_sres_2828.pdf')) if p['s'] == 'S/RES/2828(2026)' else Resp(b'<!doctype html>' + b'x' * 1200))
    assert un_docs.fetch_symbol(session, 'S/RES/2828(2026)', sleep=lambda s: None)[:5] == b'%PDF-'
    assert un_docs.fetch_symbol(session, 'S/RES/2999(2026)', sleep=lambda s: None) is None
    assert session.calls[0][1] == {'s': 'S/RES/2828(2026)', 'l': 'en', 't': 'pdf'}
    assert un_docs.fetch_symbol(Session(lambda p: Resp(status=404)), 'S/PV.1', sleep=lambda s: None) is None


def test_a_transport_failure_is_an_error_after_retries():
    session = Session(lambda p: Resp(status=503))
    with pytest.raises(un_docs.UNFetchError):
        un_docs.fetch_symbol(session, 'S/PV.10220', sleep=lambda s: None)
    assert len(session.calls) == un_docs.RETRIES + 1
    with pytest.raises(un_docs.UNFetchError):
        un_docs.fetch_symbol(Session(lambda p: ConnectionError('reset')), 'S/PV.1', sleep=lambda s: None)


def test_real_pdfs_give_the_text_the_parsers_read():
    text = un_docs.pdf_text(pdf('un_sres_2828.pdf'))
    assert 'Resolution 2828 (2026)' in text and 'Panel of Experts' in text
    meeting = un_parse.parse_meeting(un_docs.pdf_text(pdf('un_spv_10097.pdf')))
    assert meeting['meeting'] == 10097 and meeting['date'] == date(2026, 1, 27)


# ---------------------------------------------------------------------------------------------------------------
# Résolutions
# ---------------------------------------------------------------------------------------------------------------

def test_real_resolution_pdf_end_to_end():
    parsed = un_parse.parse_resolution(un_docs.pdf_text(pdf('un_sres_2828.pdf')))
    assert (parsed['number'], parsed['year'], parsed['meeting'], parsed['date']) == (2828, 2026, 10220, date(2026, 9, 11))
    assert parsed['targets'] == ['SD']
    flags = {k for k, v in parsed['flags'].items() if v}
    assert {'chapter_vii', 'panel_of_experts', 'renewal', 'sanctions'} <= flags and 'new_measures' not in flags


# numéro: (date, séance, pays visés) — faits lus dans l'en-tête et le préambule de chaque texte
RESOLUTIONS = {
    '2770': (date(2025, 1, 24), 9847, []),                      # vacance à la Cour internationale de Justice : thématique
    '2776': (date(2025, 3, 3), 9872, ['SO']),
    '2793': (date(2025, 9, 30), 10009, ['HT']),
    '2795': (date(2025, 10, 31), 10028, ['BA']),                # EUFOR-Althea : le pays vient du sigle, pas du préambule
    '2797': (date(2025, 10, 31), 10030, ['EH', 'MA']),
    '2799': (date(2025, 11, 6), 10036, ['SY']),
    '2802': (date(2025, 11, 14), 10042, ['SD', 'SS']),          # « 10042nd (resumed) meeting », « 14 Novem ber 2025 »
    '2803': (date(2025, 11, 17), 10046, ['PS']),
    '2808': (date(2025, 12, 19), 10075, ['CD']),                # « DRC » en sigle
    '2810': (date(2025, 12, 29), 10081, []),
    '2813': (date(2026, 1, 27), 10097, ['YE']),
    '2816': (date(2026, 2, 12), 10104, ['AF']),
    '2817': (date(2026, 3, 11), 10119, []),                     # six États du Golfe et l'Iran : plus de 3 pays, thématique
    '2828': (date(2026, 9, 11), 10220, ['SD']),
    '2829': (date(2026, 9, 29), 10231, ['HT']),
}


@pytest.mark.parametrize('number', sorted(RESOLUTIONS))
def test_real_resolutions_header_and_subject(number):
    when, meeting, targets = RESOLUTIONS[number]
    parsed = un_parse.parse_resolution(RES[number])
    assert (parsed['number'], parsed['date'], parsed['meeting'], parsed['targets']) == (int(number), when, meeting, targets)


def test_a_header_that_is_not_recognised_is_none_not_a_guess():
    assert un_parse.parse_resolution('Page introuvable') is None
    assert un_parse.parse_resolution(RES['2828'].replace('Resolution 2828 (2026)', 'Décision')) is None
    assert un_parse.parse_resolution(RES['2828'].replace('11 September 2026', 'le onze')) is None


def test_a_split_month_name_is_read():
    assert un_parse.parse_long_date('on 14 Novem ber 2025') == date(2025, 11, 14)
    assert un_parse.parse_long_date('on 14 Smarch 2025') is None
    assert un_parse.parse_long_date('31 February 2025') is None


def test_subject_needs_more_than_a_passing_mention():
    filler = 'The Council expresses its concern about the humanitarian situation. ' * 14                      # plus de 700 caractères
    assert un_parse.subject_countries('The Security Council, ' + filler + 'See also Sudan.')[0] == []        # mention isolée, loin du début
    assert un_parse.subject_countries('The Security Council, Recalling its resolutions concerning Haiti. ' + filler)[0] == ['HT']
    many = 'The Security Council, ' + ' '.join(f'{n} {n} {n} {n}.' for n in ('Chad', 'Niger', 'Mali', 'Togo'))
    assert un_parse.subject_countries(many)[0] == []                  # plus de 3 pays : thématique
    assert un_parse.subject_countries('The Security Council, UNIFIL UNIFIL.')[0] == ['LB']   # un mandat de mission dit le pays


# ---------------------------------------------------------------------------------------------------------------
# Comptes rendus : votes
# ---------------------------------------------------------------------------------------------------------------

# séance: [(objet, sort, résolution, projet, pour, contre, abstentions, vetos)] — chiffres lus dans le texte du président
VOTES = {
    '10000': [('draft resolution', 'vetoed', None, 'S/2025/583', 14, ['US'], [], ['US'])],
    '10001': [('draft resolution', 'rejected', None, 'S/2025/561', 4, ['DK', 'FR', 'GR', 'PA', 'SL', 'SI', 'SO', 'GB', 'US'], ['GY', 'KR'], [])],
    '10006': [('draft resolution', 'rejected', None, 'S/2025/539', 4, ['DK', 'FR', 'GR', 'PA', 'SL', 'SI', 'SO', 'GB', 'US'], ['GY', 'KR'], [])],
    '10009': [('draft resolution', 'adopted', (2793, 2025), 'S/2025/609', 12, [], ['CN', 'PK', 'RU'], [])],
    '10030': [('draft resolution', 'adopted', (2797, 2025), 'S/2025/692', 11, [], ['CN', 'PK', 'RU'], [])],
    '10031': [('draft resolution', 'adopted', (2798, 2025), 'S/2025/693', 13, [], ['RU', 'US'], [])],
    '10036': [('draft resolution', 'adopted', (2799, 2025), 'S/2025/712', 14, [], ['CN'], [])],
    '10041': [('draft resolution', 'adopted', (2800, 2025), 'S/2025/737', 14, [], ['US'], [])],
    '10097': [('draft resolution', 'adopted', (2813, 2026), 'S/2026/40', 13, [], ['CN', 'RU'], [])],
    # 11 mars 2026 : deux votes dans la même séance (l'un adopté, l'autre rejeté avec 9 abstentions)
    '10119': [('draft resolution', 'adopted', (2817, 2026), None, 13, [], ['CN', 'RU'], []),
              ('draft resolution', 'rejected', None, None, 4, ['LV', 'US'], ['BH', 'CO', 'CD', 'DK', 'FR', 'GR', 'LR', 'PA', 'GB'], [])],
    # 7 avril 2026 : double veto (Chine et Russie) ; l'extraction écrit « Russian Federatio n » dans la liste des voix contre
    '10130': [('draft resolution', 'vetoed', None, 'S/2026/273', 11, ['CN', 'RU'], ['CO', 'PK'], ['CN', 'RU'])],
    '10220': [('draft resolution', 'adopted', (2828, 2026), 'S/2026/727', 15, [], [], [])],
    '10224': [('provisional agenda', 'unknown', None, None, 11, ['CN', 'RU'], ['PK', 'SO'], []),
              ('draft resolution', 'not_adopted', None, 'S/2026/740', 11, ['CN', 'RU'], ['PK', 'SO'], [])],
}


@pytest.mark.parametrize('number', sorted(VOTES))
def test_real_votes_match_what_the_president_announced(number):
    meeting = un_parse.parse_meeting(PV[number])
    assert meeting['meeting'] == int(number) and not meeting['unmapped']
    expected = VOTES[number]
    assert len(meeting['votes']) == len(expected)
    for vote, (obj, result, resolution, draft, n_for, against, abstaining, vetoes) in zip(meeting['votes'], expected):
        assert (vote['object'], vote['result'], vote['resolution'], vote['draft']) == (obj, result, resolution, draft)
        assert len(vote['in_favour']) == n_for and vote['against'] == against and vote['abstaining'] == abstaining
        assert vote['vetoes'] == vetoes
        # oracle indépendant : les comptes annoncés par le président redonnent exactement les listes lues
        assert vote['declared'] == {'in_favour': n_for, 'against': len(against), 'abstaining': len(abstaining)}
        assert vote['consistent'] is True
        assert len(vote['in_favour']) + len(vote['against']) + len(vote['abstaining']) == 15 - (1 if number == '10030' else 0)


def test_the_double_veto_is_read_even_though_a_name_was_split_by_the_extraction():
    assert 'Russian Federatio n' in PV['10130']
    vote = un_parse.parse_meeting(PV['10130'])['votes'][0]
    assert vote['result'] == 'vetoed' and vote['vetoes'] == ['CN', 'RU'] and vote['consistent'] and not vote['unmapped']
    events = un_events.vote_events(un_parse.parse_meeting(PV['10130']), vote, 1)
    assert events[0].severity == 4 and events[0].payload['p5_dissent'] == ['CN', 'RU']


def test_page_headers_inside_a_vote_do_not_cut_or_pollute_the_lists():
    text = ('A vote was taken by show of hands.\n31/10/2025 Colombia S/PV.10031\n25-29393 3/10\nIn favour :\nAlgeria, China, '
            'Denmark, France,\nGreece, Guyana, Pakistan, Panama, Republic\nof Korea, Sierra Leone, Slovenia, Somalia, '
            'United Kingdom\nof Great Britain and Northern Ireland\nAgainst :\nNone\nAbstaining :\nRussian Federation, '
            'United States of America\nThe President : The draft resolution received 13 votes in favour, none against '
            'and 2 abstentions. The draft resolution has been adopted as resolution 2798 (2025).')
    votes, unmapped = un_parse.parse_votes(text)
    assert not unmapped and len(votes) == 1
    assert votes[0]['in_favour'] == ['DZ', 'CN', 'DK', 'FR', 'GR', 'GY', 'PK', 'PA', 'KR', 'SL', 'SI', 'SO', 'GB']
    assert votes[0]['abstaining'] == ['RU', 'US'] and votes[0]['against'] == []
    assert votes[0]['consistent'] and votes[0]['resolution'] == (2798, 2025)


def test_an_unknown_name_or_a_wrong_count_makes_the_vote_unusable_never_guessed():
    base = ('In favour :\nFrance, United Kingdom of Great Britain and Northern Ireland\nAgainst :\nNone\nAbstaining :\nNone\n'
            'The President : The draft resolution received 2 votes in favour. The draft resolution has been adopted '
            'unanimously as resolution 1 (2026).')
    ok, _ = un_parse.parse_votes(base)
    assert ok[0]['consistent'] is True
    unknown, unmapped = un_parse.parse_votes(base.replace('France,', 'Atlantis,'))
    assert unmapped == ['Atlantis'] and unknown[0]['consistent'] is False and unknown[0]['in_favour'] == ['GB']
    wrong, _ = un_parse.parse_votes(base.replace('received 2 votes', 'received 3 votes'))
    assert wrong[0]['consistent'] is False
    nothing, _ = un_parse.parse_votes(base.replace('The President :', 'Mr. X :'))
    assert nothing == []                                              # sans annonce du président, rien n'est lu


def test_a_veto_a_failed_vote_and_an_adoption_are_told_apart():
    template = ('In favour :\nFrance\nAgainst :\n{a}\nAbstaining :\nNone\nThe President : The draft resolution received '
                '1 votes in favour, 1 against and no abstentions. {tail}')
    veto, _ = un_parse.parse_votes(template.format(a='United States of America', tail='The draft resolution has not been '
                                                   'adopted, owing to the negative vote of a permanent member of the Council.'))
    assert (veto[0]['result'], veto[0]['vetoes']) == ('vetoed', ['US'])
    failed, _ = un_parse.parse_votes(template.format(a='Denmark', tail='The draft resolution has not been adopted, having '
                                                     'failed to obtain the required number of votes.'))
    assert (failed[0]['result'], failed[0]['vetoes']) == ('rejected', [])
    other, _ = un_parse.parse_votes(template.format(a='Denmark', tail='Something else entirely.'))
    assert other[0]['result'] == 'unknown'


def test_agenda_title_comes_from_the_running_header_and_a_short_record_has_none():
    assert un_parse.parse_meeting(PV['10031'])['agenda'] == 'Colombia'
    assert un_parse.parse_meeting(PV['10006'])['agenda'] == 'Non-proliferation'
    short = un_parse.parse_meeting(PV['10042'])                       # « S/ PV.10 0 42 » : espaces dans le numéro
    assert short['meeting'] == 10042 and short['date'] == date(2025, 11, 13) and short['votes'] == [] and short['agenda'] is None


def test_meeting_targets_use_invited_states_and_leave_out_the_council_members():
    m = un_parse.parse_meeting(PV['10001'])                           # le Conseil parle surtout de l'Iran, qui n'en est pas membre
    assert m['targets'] == ['IR'] and 'IR' not in m['members']
    m = un_parse.parse_meeting(PV['10000'])                           # « The situation in the Middle East, including the Palestinian question »
    assert m['targets'] == ['PS', 'IL'] and m['invited'] == ['IL']
    m = un_parse.parse_meeting(PV['10009'])
    assert m['targets'] == ['HT'] and m['votes'][0]['sponsors'] == ['PA', 'US']   # « submitted by Panama and the United States »
    assert un_parse.parse_meeting(PV['10031'])['votes'][0]['sponsors'] == ['GB']  # « Northern Ireland » n'est pas l'Irlande
    # le Royaume-Uni (membre du Conseil, rédacteur du projet) parle beaucoup avant le vote : il n'est pas l'objet de la séance
    assert un_parse.parse_meeting(PV['10097'])['targets'] == []
    # crise régionale (Iran, Jordanie, États du Golfe) : aucun pays ne ressort nettement, et jamais l'Irlande de « Northern Ireland »
    assert un_parse.parse_meeting(PV['10119'])['targets'] == [] and un_parse.parse_meeting(PV['10130'])['targets'] == []
    assert un_parse.subject_countries('The Security Council, ' + 'United Kingdom of Great Britain and Northern Ireland. ' * 6)[0] == ['GB']
    # la Chine et la France (membres) parlent autant de l'Iran que lui-même avant le vote : seule la question de l'Iran compte
    assert un_parse.parse_meeting(PV['10224'])['targets'] == ['IR']


def test_the_draft_and_its_sponsors_are_found_even_when_it_was_introduced_far_before_the_vote():
    """Le projet est présenté en tête de séance ; le vote vient parfois des dizaines de milliers de caractères plus loin."""
    def draft(number):
        vote = un_parse.parse_meeting(PV[number])['votes'][-1]
        return vote['draft'], vote['sponsors']
    assert draft('10000') == ('S/2025/583', ['DZ', 'DK', 'GR', 'GY', 'PK', 'PA', 'KR', 'SL', 'SI', 'SO'])   # les dix membres élus
    assert draft('10006') == ('S/2025/539', ['CN', 'RU'])
    assert draft('10130') == ('S/2026/273', ['BH', 'JO', 'KW', 'QA', 'SA', 'AE'])                          # les États du Golfe
    assert draft('10001') == ('S/2025/561', [])                                                            # « the President of the Security Council »
    two = un_parse.parse_meeting(PV['10119'])['votes']                                                      # « documents S/… and S/…, each of which… »
    assert [v['draft'] for v in two] == [None, None]                                                       # deux projets : jamais attribués au hasard
    meeting = un_parse.parse_meeting(PV['10000'])
    assert 'S/2025/583' in un_events.vote_events(meeting, meeting['votes'][0], 1)[0].title


def test_unreadable_records_are_none_and_a_missing_date_line_falls_back_to_the_running_header():
    assert un_parse.parse_meeting('rien') is None
    without_weekday = PV['10031'].replace('Friday, 31 October 2025', '')
    assert without_weekday != PV['10031']
    assert un_parse.parse_meeting(without_weekday)['date'] == date(2025, 10, 31)       # date de l'en-tête courant « 31/10/2025 »
    no_date_at_all = without_weekday.replace('31/10/2025', 'xx')
    assert un_parse.parse_meeting(no_date_at_all) is None


# ---------------------------------------------------------------------------------------------------------------
# Événements
# ---------------------------------------------------------------------------------------------------------------

def one(number):
    return un_events.resolution_events(un_parse.parse_resolution(RES[number]))[0]


@pytest.mark.parametrize('number,layer,kind,stance,severity', [
    ('2828', 'sanction', 'regime', 'neutral', 2),                    # reconduction du régime et du groupe d'experts (Soudan)
    ('2776', 'sanction', 'arms_embargo', 'neutral', 2),
    ('2816', 'sanction', 'asset_freeze', 'tighten', 3),              # mesures posées par le texte
    ('2813', 'diplomacy', 'un_resolution', 'neutral', 2),            # mandat de mission
    ('2793', 'diplomacy', 'un_resolution', 'neutral', 3),            # force autorisée
    ('2803', 'diplomacy', 'un_resolution', 'neutral', 3),
    ('2770', 'diplomacy', 'un_resolution', 'neutral', 1)])           # thématique, sans mesure
def test_resolution_classification_on_real_texts(number, layer, kind, stance, severity):
    e = one(number)
    assert (e.layer, e.kind, e.stance, e.severity) == (layer, kind, stance, severity)
    assert e.actor == 'UN' and e.source == 'un_sc_resolutions' and e.source_id == f'S/RES/{number}({e.event_date.year})'


def test_a_thematic_resolution_targets_nobody_and_a_two_country_one_makes_two_events():
    assert one('2770').target == '*'
    events = un_events.resolution_events(un_parse.parse_resolution(RES['2802']))
    assert sorted(e.target for e in events) == ['SD', 'SS'] and len({e.key() for e in events}) == 2


def test_vote_severity_rules():
    sev = un_events.vote_severity
    assert sev({'result': 'adopted', 'against': [], 'abstaining': []}) == 1
    assert sev({'result': 'adopted', 'against': [], 'abstaining': ['KR']}) == 2            # abstention d'un membre non permanent
    assert sev({'result': 'adopted', 'against': [], 'abstaining': ['CN']}) == 3            # abstention d'un membre permanent
    assert sev({'result': 'adopted', 'against': ['DK'], 'abstaining': []}) == 3
    assert sev({'result': 'rejected', 'against': ['DK'], 'abstaining': []}) == 3
    assert sev({'result': 'vetoed', 'against': ['US'], 'abstaining': []}) == 4


def test_vote_events_carry_the_positions_and_every_event_is_valid_for_the_model():
    meeting = un_parse.parse_meeting(PV['10000'])
    events = un_events.vote_events(meeting, meeting['votes'][0], 1)
    assert sorted(e.target for e in events) == ['IL', 'PS']
    e = events[0]
    assert (e.source, e.kind, e.layer, e.severity, e.actor, e.event_date) == ('un_sc_votes', 'un_vote', 'diplomacy', 4, 'UN', date(2025, 9, 18))
    assert e.source_id == 'S/PV.10000:1' and e.payload['vetoes'] == ['US'] and e.payload['p5_dissent'] == ['US']
    assert 'Veto : US' in e.summary and '14 pour, 1 contre' in e.summary and 'veto: US' in e.title
    all_events = []
    for number in RES:
        all_events += un_events.resolution_events(un_parse.parse_resolution(RES[number]))
    for number in VOTES:
        m = un_parse.parse_meeting(PV[number])
        all_events += [ev for i, v in enumerate((v for v in m['votes'] if un_events.is_resolution_vote(v)), 1)
                       for ev in un_events.vote_events(m, v, i)]
    assert all_events
    for ev in all_events:
        assert ev.layer in LAYERS and ev.kind in KINDS and ev.stance in STANCES and ev.severity in SEVERITIES
        assert ev.title and ev.summary and ev.url.startswith('https://undocs.org/')
        json.dumps(ev.to_dict(), default=str)


def test_only_votes_on_draft_resolutions_become_events():
    m = un_parse.parse_meeting(PV['10224'])
    assert [un_events.is_resolution_vote(v) for v in m['votes']] == [False, True]


# ---------------------------------------------------------------------------------------------------------------
# Relevé
# ---------------------------------------------------------------------------------------------------------------

NOW = datetime(2026, 10, 7, 12, 0)


class Docs:
    """Faux accès aux documents : cote -> texte, ou absente (None). Compte les appels."""

    def __init__(self, resolutions=None, meetings=None, fail=None):
        self.table = {}
        for n, text in (resolutions or {}).items():
            self.table[f'S/RES/{n}({un_parse.parse_resolution(text)["year"]})'] = text
        for n, text in (meetings or {}).items():
            self.table[f'S/PV.{n}'] = text
        self.fail, self.calls = fail, []

    def __call__(self, symbol):
        self.calls.append(symbol)
        if self.fail and self.fail(symbol):
            raise un_docs.UNFetchError(f'{symbol} : panne')
        return self.table.get(symbol)


def small_state(res_next=2793, res_year=2025, pv_next=10009):
    state = un_runner.new_state()
    state['res'].update(next=res_next, year=res_year)
    state['pv'].update(next=pv_next)
    return state


# 2793 (Haïti, séance 10009), 2794 et 2795 : numéros consécutifs, comme dans la réalité ; 2797 (10030)
CHAIN_RES = {n: RES[n] for n in ('2793', '2795', '2797')}


def test_run_reads_resolutions_in_order_until_the_first_unpublished_number():
    docs = Docs(resolutions={'2793': RES['2793']})
    store, state = MemoryStore(), small_state()
    report = un_runner.run(store, state=state, fetch=docs, now=NOW)
    assert report['ok'] and report['resolutions']['read'] == 1 and report['resolutions']['new_events'] == 1
    assert state['res'] == {'next': 2794, 'year': 2025} and state['res_targets'] == {'2793': ['HT']}
    assert docs.calls[:3] == ['S/RES/2793(2025)', 'S/RES/2794(2025)', 'S/RES/2794(2026)']      # l'année suivante est essayée aussi
    assert [r['source_id'] for r in store.rows] == ['S/RES/2793(2025)']


def test_run_rolls_over_to_the_new_year_when_the_next_number_is_dated_later():
    docs = Docs(resolutions={'2828': RES['2828'], '2829': RES['2829']})
    state = small_state(res_next=2828, res_year=2025)
    docs.table['S/RES/2828(2026)'] = RES['2828']
    report = un_runner.run(MemoryStore(), state=state, fetch=docs, now=NOW)
    assert report['resolutions']['read'] == 2 and state['res'] == {'next': 2830, 'year': 2026}


def test_an_adopted_vote_takes_the_targets_of_its_resolution_and_waits_for_it_when_unread():
    # séance 10009 : le compte rendu est publié, la résolution 2793 n'est pas encore lue -> séance reportée
    docs = Docs(resolutions={}, meetings={'10009': PV['10009']})
    store, state = MemoryStore(), small_state()
    report = un_runner.run(store, state=state, fetch=docs, now=NOW)
    assert report['meetings']['deferred'] == 1 and store.rows == []
    assert '10009' in state['pv']['missing'] and state['pv']['max_seen'] == 10009
    # le passage suivant : la résolution est publiée -> l'événement de vote est écrit avec les cibles DE LA RÉSOLUTION
    docs.table['S/RES/2793(2025)'] = RES['2793']
    report = un_runner.run(store, state=state, fetch=docs, now=NOW)
    votes = [r for r in store.rows if r['source'] == 'un_sc_votes']
    assert [(v['target'], v['payload']['resolution']) for v in votes] == [('HT', [2793, 2025])]
    assert '10009' not in state['pv']['missing']


def test_a_rejected_vote_takes_the_targets_of_the_meeting():
    docs = Docs(meetings={'10001': PV['10001']})
    store, state = MemoryStore(), small_state(res_next=2900, pv_next=10001)
    un_runner.run(store, state=state, fetch=docs, now=NOW)
    rows = [r for r in store.rows if r['source'] == 'un_sc_votes']
    assert [(r['target'], r['severity'], r['payload']['result']) for r in rows] == [('IR', 3, 'rejected')]


def test_an_inconsistent_vote_is_dropped_and_counted_never_written():
    broken = PV['10001'].replace('received 4 votes in favour, 9 against', 'received 5 votes in favour, 8 against')
    assert broken != PV['10001']
    store, state = MemoryStore(), small_state(res_next=2900, pv_next=10001)
    report = un_runner.run(store, state=state, fetch=Docs(meetings={'10001': broken}), now=NOW)
    assert report['meetings']['inconsistent_votes'] == 1 and store.rows == []


def blank_meeting(n):
    """Compte rendu minimal, sans vote : suffit à marquer un numéro comme publié."""
    return f'United Nations S/PV.{n}\nSecurity Council\n{n}th meeting\nThursday, 13 November 2025, 3.30 p.m.\nNew York\n'


def test_gaps_below_the_highest_read_meeting_are_retried_then_dropped_after_60_days():
    # 10009 et 10013 sont publiés, 10010 à 10012 ne le sont pas : ce sont des trous (sous 10013)
    docs = Docs(resolutions={'2793': RES['2793']}, meetings={'10009': PV['10009'], '10013': blank_meeting(10013)})
    state = small_state()
    un_runner.run(MemoryStore(), state=state, fetch=docs, now=NOW)
    assert state['pv']['max_seen'] == 10013 and set(state['pv']['missing']) == {'10010', '10011', '10012'}
    assert state['pv']['next'] == 10014
    # un trou publié plus tard est lu et disparaît de la liste
    docs.table['S/PV.10011'] = blank_meeting(10011)
    un_runner.run(MemoryStore(), state=state, fetch=docs, now=NOW)
    assert set(state['pv']['missing']) == {'10010', '10012'}
    # 61 jours plus tard, les trous restants sont abandonnés
    report = un_runner.run(MemoryStore(), state=state, fetch=docs, now=datetime(2026, 12, 8, 12, 0))
    assert state['pv']['missing'] == {} and report['meetings']['dropped_gaps'] == 2


def test_the_forward_scan_stops_after_six_absent_numbers_and_does_not_age_them():
    docs = Docs(meetings={'10009': PV['10009']})
    docs.table['S/RES/2793(2025)'] = RES['2793']
    state = small_state()
    un_runner.run(MemoryStore(), state=state, fetch=docs, now=NOW)
    tried = [c for c in docs.calls if c.startswith('S/PV.')]
    assert tried == ['S/PV.10009'] + [f'S/PV.{n}' for n in range(10010, 10016)]               # 6 numéros absents de suite, puis arrêt
    assert state['pv']['missing'] == {} and state['pv']['next'] == 10010                       # au-dessus du plus haut lu : pas des trous


def test_a_transport_failure_stops_the_run_without_moving_the_state_and_is_reported():
    docs = Docs(resolutions={'2793': RES['2793']}, meetings={'10009': PV['10009']}, fail=lambda s: s == 'S/PV.10009')
    state = small_state()
    report = un_runner.run(MemoryStore(), state=state, fetch=docs, now=NOW)
    assert report['ok'] is False and 'S/PV.10009' in report['error']
    assert state['pv']['next'] == 10009 and state['pv']['max_seen'] == 0
    assert state['res']['next'] == 2794                                                         # la phase précédente reste acquise


def test_a_second_run_creates_no_duplicates_and_a_lost_state_replays_idempotently():
    docs = Docs(resolutions={'2793': RES['2793']}, meetings={'10009': PV['10009']})
    store, state = MemoryStore(), small_state()
    first = un_runner.run(store, state=state, fetch=docs, now=NOW)
    n = len(store.rows)
    assert first['new_total'] == n == 2
    second = un_runner.run(store, state=state, fetch=docs, now=NOW)
    assert second['new_total'] == 0 and len(store.rows) == n
    replay = un_runner.run(store, state=small_state(), fetch=docs, now=NOW)                    # état perdu : tout est relu
    assert replay['new_total'] == 0 and len(store.rows) == n


def test_the_time_budget_stops_the_run_and_says_so():
    state = small_state()
    report = un_runner.run(MemoryStore(), state=state, fetch=Docs(resolutions={'2793': RES['2793']}), now=NOW, max_seconds=0)
    assert report['budget_exhausted'] is True and state == small_state()                       # rien lu, rien avancé


def test_meetings_before_2025_are_ignored_and_unreadable_ones_are_counted():
    old = PV['10009'].replace('2025', '2024')
    docs = Docs(meetings={'10009': old, '10010': 'texte illisible'})
    store, state = MemoryStore(), small_state(res_next=2900)
    state['res_targets']['2793'] = ['HT']                              # la résolution est connue : seule la date peut écarter le vote
    report = un_runner.run(store, state=state, fetch=docs, now=NOW)
    assert store.rows == [] and report['meetings']['unparsed'] == [10010] and report['meetings']['read'] == 0
    docs = Docs(meetings={'10009': PV['10009']})                       # même séance datée de 2025 : le vote est écrit
    state = small_state(res_next=2900)
    state['res_targets']['2793'] = ['HT']
    un_runner.run(store, state=state, fetch=docs, now=NOW)
    assert [r['source_id'] for r in store.rows] == ['S/PV.10009:1']


def test_invalid_state_is_replaced_and_publication_goes_through_the_sink():
    published = {}

    def sink(key, value, ttl):
        published[key] = (value, ttl)
    docs = Docs(resolutions={'2793': RES['2793']})
    report = un_runner.run_and_publish(store=MemoryStore(), sink=sink, get=lambda k: {'res': 'cassé'}, fetch=docs, now=NOW,
                                       max_seconds=5)
    assert report['ok'] and un_runner.KEY_STATUS in published and un_runner.KEY_STATE in published
    saved = published[un_runner.KEY_STATE][0]
    assert saved['res'] == {'next': 2768, 'year': 2025} and un_runner._valid_state(saved)        # état neuf, pas l'état cassé
    assert un_runner._valid_state(un_runner.new_state()) and not un_runner._valid_state({'res': {}}) and not un_runner._valid_state(None)


def test_state_that_cannot_be_read_does_not_stop_the_run():
    def broken(key):
        raise RuntimeError('redis down')
    assert un_runner.load_state(broken) == un_runner.new_state()


def test_the_report_is_json_serialisable():
    report = un_runner.run(MemoryStore(), state=small_state(), fetch=Docs(resolutions={'2793': RES['2793']}), now=NOW)
    json.dumps(copy.deepcopy(report), default=str)


def test_state_is_saved_and_progress_logged_every_twenty_documents(caplog):
    import logging
    docs = Docs(meetings={str(n): blank_meeting(n) for n in range(10100, 10145)})              # 45 séances publiées
    snapshots = []
    state = small_state(res_next=2900, pv_next=10100)
    with caplog.at_level(logging.INFO, logger='Flask.modules.relations.un_runner'):
        report = un_runner.run(MemoryStore(), state=state, fetch=docs, now=NOW, save=lambda s: snapshots.append(copy.deepcopy(s)))
    assert report['ok'] and state['pv']['max_seen'] == 10144 and state['pv']['next'] == 10145
    # 1 enregistrement en fin de phase des résolutions, 20 et 40 documents, 1 en fin de relevé
    assert [s['pv']['next'] for s in snapshots] == [10100, 10120, 10140, 10145]
    progress = [r.getMessage() for r in caplog.records if '[UN] en cours' in r.getMessage()]
    assert len(progress) == 2 and '20 document(s) traités' in progress[0] and 'prochaine séance 10120' in progress[0]


def test_gaps_are_recorded_as_soon_as_a_later_number_is_published_so_a_saved_state_keeps_them():
    docs = Docs(meetings={'10100': blank_meeting(10100), '10104': blank_meeting(10104)})
    snapshots = []
    state = small_state(res_next=2900, pv_next=10100)
    un_runner.run(MemoryStore(), state=state, fetch=docs, now=NOW, save=lambda s: snapshots.append(copy.deepcopy(s)))
    assert set(state['pv']['missing']) == {'10101', '10102', '10103'} and state['pv']['next'] == 10105
