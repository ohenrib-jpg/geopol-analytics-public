"""OFAC : page « Recent Actions » réelle du 7 octobre 2026 (dix actions)."""

from datetime import date

from Flask.modules.relations.collectors import ofac_actions as ofac
from Flask.modules.relations.tests.helpers import FakeSession, load_bytes

PAGE = load_bytes('ofac_recent_actions_page.html')


def by_id(items, action_id):
    return next(i for i in items if i['id'] == action_id)


def summary(item):
    return sorted((e.target, e.kind, e.stance, e.severity) for e in ofac.events_of(item))


def test_parse_page_reads_date_title_and_address():
    items = ofac.parse_page(PAGE)
    assert len(items) == 10
    first = items[0]
    assert first['date'] == date(2026, 10, 5) and first['id'] == '20261005'
    assert first['href'] == '/recent-actions/20261005' and first['title'].startswith('Designations Removals')
    assert {i['id'] for i in items} >= {'20261002', '20260929', '20260929_33', '20260928'}   # plusieurs actions le même jour


def test_segments_are_classified_one_by_one():
    cases = {
        'Counter Terrorism Designations': ('designation', 'tighten', 3),
        'Designations Removals': ('delisting', 'ease', 2),
        'Issuance of Amended Venezuela General Licenses': ('general_license', 'ease', 2),
        'Iran-related Designations and Designations Updates': ('designation', 'tighten', 3),
        'Designations Updates': None,
        'Publication of Iran-related OFAC Alert': None,
        'Publication of Amended Iran-related Frequently Asked Question': None,
    }
    for segment, expected in cases.items():
        assert ofac.classify_segment(segment) == expected, segment


def test_real_actions_become_events_per_country_or_thematic():
    items = ofac.parse_page(PAGE)
    assert summary(by_id(items, '20261005')) == [('*', 'delisting', 'ease', 2)]
    assert summary(by_id(items, '20261002')) == [('*', 'designation', 'tighten', 3)]
    assert ('IR', 'designation', 'tighten', 3) in summary(by_id(items, '20261001'))       # programme Iran
    assert ('*', 'designation', 'tighten', 3) in summary(by_id(items, '20261001'))        # organisations criminelles
    assert summary(by_id(items, '20260929')) == [('IR', 'designation', 'tighten', 3)]
    assert summary(by_id(items, '20260928')) == [('VE', 'general_license', 'ease', 2)]
    assert summary(by_id(items, '20260923')) == [('CD', 'delisting', 'ease', 2)]
    assert ('ET', 'delisting', 'ease', 2) in summary(by_id(items, '20260918'))
    # actions réglementaires sans désignation : pas d'événement
    assert summary(by_id(items, '20260929_33')) == [] and summary(by_id(items, '20260924')) == []


def test_event_fields():
    e = ofac.events_of(by_id(ofac.parse_page(PAGE), '20260928'))[0]
    assert (e.source, e.source_id, e.actor, e.layer, e.event_date) == ('ofac_actions', '20260928', 'US', 'sanction',
                                                                         date(2026, 9, 28))
    assert e.url == 'https://ofac.treasury.gov/recent-actions/20260928'


def test_collect_stops_at_the_window_and_follows_pages():
    pages = {0: PAGE, 1: b'<html><body><div class="view-content"></div></body></html>'}
    session = FakeSession(lambda url, params: pages[params['page']])
    result = ofac.collect(session, date(2026, 9, 20), today=date(2026, 10, 7), sleep=lambda s: None)
    assert result.since == date(2026, 9, 13)
    assert [p['page'] for _, p in session.calls] == [0, 1]           # page 0 ne descend pas sous la fenêtre : on lit la 1
    assert result.scanned == 10 and len(result.events) >= 8


def test_collect_first_run_backfills_until_the_window_is_reached():
    old = PAGE.replace(b'October 05, 2026', b'January 05, 2026').replace(b'October 02, 2026', b'January 02, 2026')
    pages = {0: PAGE, 1: old}
    session = FakeSession(lambda url, params: pages.get(params['page'], b'<html></html>'))
    result = ofac.collect(session, None, today=date(2026, 10, 7), sleep=lambda s: None)
    assert result.since == date(2026, 4, 10)
    assert len(session.calls) == 2 and all(e.event_date >= date(2026, 4, 10) for e in result.events)
