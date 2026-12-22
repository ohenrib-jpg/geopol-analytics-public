"""Carte des sanctions de l'UE, liste du Royaume-Uni, liste du Canada : extraits réels du 7 octobre 2026."""

from datetime import date

import pytest

from Flask.modules.relations.collectors import canada_sema as ca
from Flask.modules.relations.collectors import eu_sanctions_map as eu
from Flask.modules.relations.collectors import uk_sanctions as uk
from Flask.modules.relations.tests.helpers import FakeSession, load_bytes, load_json

EU = load_json('eu_sanctions_map_sample.json')
UK_XML = load_bytes('uk_sanctions_sample.xml')
CA_XML = load_bytes('canada_sema_sample.xml')


# ---- carte des sanctions de l'UE ---------------------------------------------------------------------------------

@pytest.mark.parametrize('title,family', [
    ('Restrictions on admission', 'travel_ban'), ('Asset freeze and prohibition to make funds available', 'asset_freeze'),
    ('Financial measures', 'asset_freeze'), ('Prohibition to satisfy claims', 'asset_freeze'),
    ('Arms export', 'arms'), ('Embargo on dual-use goods', 'arms'),
    ('Restrictions on equipment used for internal repression', 'arms'),
    ('Restrictions on goods', 'trade'), ('Crude oil', 'trade'), ('Restrictions on services', 'trade'),
])
def test_measure_families(title, family):
    assert eu.measure_family(title) == family


def eu_events(since=date(2020, 1, 1)):
    return [e for r in EU['data'] if (e := eu.event_of(r, since))]


def test_every_sample_regime_gives_one_event_with_its_target_and_actor():
    events = eu_events()
    assert len(events) == len(EU['data'])
    by_target = {}
    for e in events:
        by_target.setdefault(e.target, []).append(e)
    assert 'BY' in by_target and 'KP' in by_target and 'CD' in by_target and 'IR' in by_target
    assert '*' in by_target                                      # régimes thématiques (armes chimiques, cyber)
    belarus = by_target['BY'][0]
    assert (belarus.kind, belarus.severity, belarus.layer, belarus.actor) == ('embargo', 4, 'trade', 'EU')
    assert set(belarus.payload['measure_families']) >= {'asset_freeze', 'travel_ban', 'trade'}
    taliban = next(e for e in events if 'Taliban' in e.title)
    assert taliban.actor == 'UN' and taliban.target == 'AF'      # régime adopté par l'ONU seule
    isil = next(e for e in events if e.payload['programme'] == ['EUAQ', 'TAQA'])
    assert isil.actor == 'EU' and isil.target == '*'             # « ONU et UE » : la carte est celle de l'UE


def test_event_identity_changes_when_the_regime_is_amended():
    regime = EU['data'][0]
    first = eu.event_of(regime, date(2020, 1, 1))
    amended = dict(regime, amendment=regime['amendment'] + 86400 * 3)
    second = eu.event_of(amended, date(2020, 1, 1))
    assert first.source_id != second.source_id and first.source_id.startswith(f"{regime['id']}:")


def test_old_amendments_are_outside_the_window_and_url_points_to_the_legal_act():
    assert eu_events(date(2099, 1, 1)) == []
    e = eu_events()[0]
    assert e.url.startswith('https://eur-lex.europa.eu/') and e.payload['legal_acts']


def test_eu_collect_reads_the_whole_map_and_flags_a_missing_amendment():
    regimes = EU['data'] + [dict(EU['data'][0], id=999, amendment=None)]
    session = FakeSession(lambda url, params: {'data': regimes})
    result = eu.collect(session, None, today=date(2026, 10, 7), sleep=lambda s: None)
    assert result.scanned == len(regimes) and result.skipped >= 1
    assert result.since == date(2025, 10, 7)


# ---- liste du Royaume-Uni ------------------------------------------------------------------------------------------

def test_uk_parse_reads_dates_regimes_and_measures_and_applies_the_window():
    rows = uk.parse_designations(UK_XML, date(2026, 1, 1))
    assert len(rows) == 10                                     # les 11 extraits moins celui de 2012
    assert {r['date'] for r in rows} == {date(2026, 10, 1), date(2026, 10, 2), date(2026, 9, 8), date(2026, 7, 22)}
    assert all(r['regime'] and r['id'] for r in rows)
    assert len(uk.parse_designations(UK_XML, date(2000, 1, 1))) == 11


def test_uk_events_group_by_regime_and_day_and_target_the_regime_country():
    events = uk.events_of(uk.parse_designations(UK_XML, date(2026, 1, 1)))
    russia_1 = next(e for e in events if e.target == 'RU' and e.event_date == date(2026, 10, 1))
    assert russia_1.payload['count'] == 4 and russia_1.actor == 'GB' and russia_1.kind == 'designation'
    assert russia_1.title == 'UK sanctions: 4 designations under Russia'
    assert next(e for e in events if e.target == 'RU' and e.event_date == date(2026, 10, 2)).payload['count'] == 2
    human_rights = next(e for e in events if e.event_date == date(2026, 9, 8))
    assert human_rights.target == '*' and human_rights.payload['count'] == 3          # régime thématique
    assert human_rights.payload['measures'].get('AssetFreeze', 0) >= 1
    assert next(e for e in events if e.target == 'LY').title == 'UK sanctions: 1 designation under Libya'
    assert len({e.key() for e in events}) == len(events)


def test_uk_collect_downloads_the_list_and_counts_designations():
    session = FakeSession(lambda url, params: UK_XML)
    result = uk.collect(session, None, today=date(2026, 10, 7), sleep=lambda s: None)
    assert result.since == date(2025, 10, 7) and result.scanned == 10 and len(result.events) == 4
    again = uk.collect(session, date(2026, 10, 2), today=date(2026, 10, 7), sleep=lambda s: None)
    assert again.since == date(2026, 9, 18)                    # recouvrement de 14 jours
    assert {e.event_date for e in again.events} == {date(2026, 10, 1), date(2026, 10, 2)}


# ---- liste du Canada -------------------------------------------------------------------------------------------------

def test_canada_parse_splits_the_bilingual_country_and_reads_names():
    rows = ca.parse_records(CA_XML, date(2020, 1, 1))
    assert len(rows) == 13
    countries = {r['country'] for r in rows}
    assert {'Russia', 'Iran', 'Belarus', 'Extremist Settler Violence', 'Myanmar (Burma)'} <= countries
    assert all(r['name'] for r in rows)


def test_canada_events_group_by_country_and_day():
    events = ca.events_of(ca.parse_records(CA_XML, date(2026, 1, 1)))
    iran = [e for e in events if e.target == 'IR']
    assert {(e.event_date, e.payload['count']) for e in iran} == {(date(2026, 9, 22), 3), (date(2026, 8, 13), 2)}
    assert next(e for e in events if e.target == 'RU').title == 'Canada sanctions: 3 listings under Russia'
    assert any(e.target == '*' for e in events)                # « Extremist Settler Violence » : thématique
    assert all(e.actor == 'CA' and e.layer == 'sanction' and e.stance == 'tighten' for e in events)


def test_canada_collect():
    session = FakeSession(lambda url, params: CA_XML)
    result = ca.collect(session, None, today=date(2026, 10, 7), sleep=lambda s: None)
    assert result.scanned == 10 and len(result.events) == 4


# ---- garde-fous XML --------------------------------------------------------------------------------------------------

BILLION_LAUGHS = (b'<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;&lol;&lol;">]>'
                  b'<Designations><Designation><RegimeName>&lol2;</RegimeName></Designation></Designations>')


def test_xml_with_entity_declarations_is_refused():
    from Flask.modules.relations.collectors.common import iter_xml_end_events
    with pytest.raises(ValueError, match='DOCTYPE'):
        list(iter_xml_end_events(BILLION_LAUGHS))
    with pytest.raises(ValueError, match='DOCTYPE'):
        uk.parse_designations(BILLION_LAUGHS, date(2000, 1, 1))
    with pytest.raises(ValueError, match='DOCTYPE'):
        ca.parse_records(BILLION_LAUGHS, date(2000, 1, 1))


def test_oversized_xml_is_refused():
    from Flask.modules.relations.collectors.common import iter_xml_end_events
    with pytest.raises(ValueError, match='trop gros'):
        list(iter_xml_end_events(b'<a/>' * 10, max_bytes=20))

