"""Federal Register : classification des actes réels de l'été 2026 et collecte (pagination, fenêtre, doublons)."""

from datetime import date

import pytest

from Flask.modules.relations.collectors import federal_register as fr
from Flask.modules.relations.tests.helpers import FakeSession, load_json

SAMPLE = load_json('federal_register_sample.json')
ALL_DOCS = [d for group in ('presdoc', 'bis', 'ustr', 'state') for d in SAMPLE[group]]


def by_title(prefix, group=None):
    docs = SAMPLE[group] if group else ALL_DOCS
    found = [d for d in docs if d['title'].startswith(prefix)]
    assert found, prefix
    return found[0]


def summary(doc):
    return sorted((e.target, e.layer, e.kind, e.stance, e.severity) for e in fr.events_of(doc))


# (début de titre, résultat attendu) : actes réels du 7 octobre 2026 et des semaines précédentes
EXPECTED = [
    # la « guerre commerciale » États-Unis–Canada, telle que publiée
    ('Modifying the Scope of Products of Canada', [('CA', 'trade', 'tariff', 'neutral', 3)]),
    ('Excluding Certain Canadian Products From Importation', [('CA', 'trade', 'import_ban', 'tighten', 4)]),
    ('Temporary Suspension of Additional Duties To Offset Canadian', [('CA', 'trade', 'tariff', 'ease', 2)]),
    # états d'urgence
    ('Continuation of the National Emergency With Respect to the Situation in and in Relation to Syria',
     [('SY', 'sanction', 'national_emergency', 'neutral', 2)]),
    ('Continuation of the National Emergency With Respect to Persons Who Commit',
     [('*', 'sanction', 'national_emergency', 'neutral', 2)]),
    ('Declaring a National Emergency To Secure', [('*', 'sanction', 'national_emergency', 'tighten', 3)]),
    # entrée, procurement, importations générales
    ('Restriction on Entry of Certain Nonimmigrant Workers', [('*', 'travel', 'entry_restriction', 'tighten', 3)]),
    ('Restoring Reciprocity in Government Procurement', [('*', 'trade', 'other', 'tighten', 2)]),
    ('Adjusting Imports of Polysilicon', [('*', 'trade', 'tariff', 'tighten', 3)]),
    ('Presidential Determination on the Revocation of Presidential Determinations Related to Lebanon',
     [('LB', 'sanction', 'other', 'ease', 2)]),
    # BIS
    ('URAL Airlines', [('RU', 'trade', 'export_control', 'neutral', 3)]),
    ('Removal From the Entity List', [('TR', 'trade', 'export_control', 'ease', 3)]),
    ('Revisions to the Entity List', [('CN', 'trade', 'export_control', 'tighten', 3),
                                     ('HK', 'trade', 'export_control', 'tighten', 3)]),
    ('Notice of Reduction of Tariffs on Patented Pharmaceuticals', [('GB', 'trade', 'tariff', 'ease', 2)]),
    # USTR
    ('Notice of Conforming Amendment to Product Exclusion: China', [('CN', 'trade', 'tariff', 'ease', 2)]),
    ('Continuation of Actions: China', [('CN', 'trade', 'tariff', 'neutral', 3)]),
    ('Request for Public Comments and Notice of Public Hearing Relating to the Operation of the Agreement',
     [('CA', 'trade', 'other', 'neutral', 1), ('MX', 'trade', 'other', 'neutral', 1)]),
    # État
    ('International Traffic in Arms Regulations: Syria Country Policy Revision',
     [('SY', 'trade', 'export_control', 'neutral', 3)]),
    ('Waiver of Sanctions on Syria', [('SY', 'sanction', 'designation', 'ease', 3)]),
    ('Revocation of the Designation of Al-Nusrah', [('*', 'sanction', 'designation', 'ease', 2)]),
    ('Foreign Terrorist Organization Designation of Los Tiguerones', [('*', 'sanction', 'designation', 'tighten', 2)]),
]


@pytest.mark.parametrize('prefix,expected', EXPECTED, ids=[e[0][:40] for e in EXPECTED])
def test_classification_of_real_documents(prefix, expected):
    assert summary(by_title(prefix)) == sorted(expected)


@pytest.mark.parametrize('prefix', [
    'National Manufacturing Day', 'Inaugurating the Era of Super Intelligence', 'Gold Star Mother',
    'Agency Information Collection Activities', 'Fiscal Year 2027 Tariff-Rate Quota', 'Streamlining Export Controls',
    'International Traffic in Arms Regulations: Modification of U.S. Munitions List C',
    'Notice of Determinations; Culturally Significant Objects', '2026 Review of Notorious Markets',
    'Request for Comments on Significant Foreign Trade Barriers',
])
def test_routine_or_off_topic_documents_are_ignored(prefix):
    assert summary(by_title(prefix)) == []


def test_ofac_notices_are_left_to_the_ofac_collector():
    assert SAMPLE['ofac'], 'extrait OFAC absent'
    assert all(fr.events_of(d) == [] for d in SAMPLE['ofac'])


def test_events_carry_source_actor_date_and_payload():
    doc = by_title('Excluding Certain Canadian Products From Importation')
    e = fr.events_of(doc)[0]
    assert (e.source, e.actor, e.event_date) == ('federal_register', 'US', date(2026, 9, 14))
    assert e.source_id == doc['document_number'] and e.url.startswith('https://www.federalregister.gov/')
    assert e.payload['document_number'] == doc['document_number']
    assert e.payload['agencies'] == ['executive-office-of-the-president']
    assert e.key() == ('federal_register', doc['document_number'], 'US', 'CA')


def test_no_event_targets_the_united_states_itself():
    events = [e for d in ALL_DOCS for e in fr.events_of(d)]
    assert len(events) > 35 and all(e.target != 'US' and e.actor == 'US' for e in events)


# ---- collecte : pagination, fenêtre, doublons --------------------------------------------------------------------

def fake_api(calls_log=None):
    def handler(url, params):
        params = dict((k, v) for k, v in (params or []) if k != 'fields[]') if isinstance(params, list) else params
        if params is None:                                    # deuxième page demandée par `next_page_url`
            return {'results': SAMPLE['ustr'][5:], 'next_page_url': None}
        if params.get('conditions[type][]') == 'PRESDOCU':
            return {'results': SAMPLE['presdoc'], 'next_page_url': None}
        agency = params.get('conditions[agencies][]')
        group = {'industry-and-security-bureau': 'bis', 'state-department': 'state'}.get(agency)
        if group:
            return {'results': SAMPLE[group], 'next_page_url': None}
        # USTR : première page avec lien vers la suivante
        return {'results': SAMPLE['ustr'][:5], 'next_page_url': 'https://www.federalregister.gov/api/v1/page2'}
    return handler


def test_collect_first_run_reads_a_180_day_window_and_follows_pagination():
    session = FakeSession(fake_api())
    result = fr.collect(session, None, today=date(2026, 10, 7), sleep=lambda s: None)
    assert result.since == date(2026, 4, 10)
    first_params = dict(session.calls[0][1])
    assert first_params['conditions[publication_date][gte]'] == '2026-04-10' and first_params['per_page'] == 1000
    assert any(url.endswith('/page2') for url, _ in session.calls)             # la page suivante a été suivie
    assert result.scanned == len({d['document_number'] for d in ALL_DOCS})        # chaque acte lu une seule fois
    assert result.skipped == sum(1 for d in {d['document_number']: d for d in ALL_DOCS}.values() if not fr.events_of(d))
    numbers = {e.source_id for e in result.events}
    assert by_title('Excluding Certain Canadian Products')['document_number'] in numbers


def test_collect_next_run_starts_from_the_last_event_with_overlap_and_ignores_duplicates():
    session = FakeSession(fake_api())
    result = fr.collect(session, date(2026, 10, 1), today=date(2026, 10, 7), sleep=lambda s: None)
    assert result.since == date(2026, 9, 24)
    keys = [e.key() for e in result.events]
    assert len(keys) == len(set(keys))


def test_collect_counts_a_document_returned_by_two_queries_once():
    doc = SAMPLE['presdoc'][1]

    def handler(url, params):
        return {'results': [doc], 'next_page_url': None}

    result = fr.collect(FakeSession(handler), None, today=date(2026, 10, 7), sleep=lambda s: None)
    assert result.scanned == 1


def test_collect_retries_then_fails_loudly():
    import requests

    def handler(url, params):
        return requests.ConnectionError('hors service')

    sleeps = []
    with pytest.raises(requests.ConnectionError):
        fr.collect(FakeSession(handler), None, today=date(2026, 10, 7), sleep=sleeps.append)
    assert sleeps == [1, 2]
