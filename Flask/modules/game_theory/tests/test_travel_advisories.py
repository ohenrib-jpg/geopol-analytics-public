"""
Avis aux voyageurs officiels (US, CA, GB, DE, NL) : normalisation des cinq formats, rattachement des pays, consensus,
instantané et changements, panne d'un émetteur, relevé complet.

Les fixtures (`tests/fixtures/advisories_*.json`) sont des extraits RÉELS des cinq flux officiels pris le 7 octobre 2026
(champs réduits à ceux que lit le code) : le piège des codes FIPS américains et les noms britanniques y sont tels
quels. Aucun test n'ouvre de connexion réseau.
"""

import json
import os
from datetime import datetime

import pytest
import requests

import Flask.modules.game_theory.travel_advisory_connector as tac
from Flask.lib.omega_collector import count_advised_against
from Flask.modules.game_theory.advisory_geo import ISO3_TO_ISO2, UK_SLUG_TO_ISO2, us_name_to_iso2
from Flask.modules.game_theory.advisory_geo_ext import fr_slug
from Flask.modules.investo_meter.service import travel_advisory_score

FIXTURES = os.path.join(os.path.dirname(__file__), 'fixtures')


def load(name):
    with open(os.path.join(FIXTURES, f'advisories_{name}.json'), encoding='utf-8') as fh:
        return json.load(fh)


def item(name, level, cat=None):
    return {'Title': f'{name} - Level {level}: texte', 'Category': [cat or 'ZZ'], 'Updated': '2026-10-01T00:00:00-04:00'}


# ---------------------------------------------------------------------------
# États-Unis : le code de pays est du FIPS, le rattachement se fait par le nom
# ---------------------------------------------------------------------------

def test_us_every_real_name_is_recognised():
    out, unmapped = tac.parse_us(load('us'))
    assert unmapped == []
    assert len(out) >= 205
    levels = {e['level'] for e in out.values()}
    assert levels == {1, 2, 3, 4}


@pytest.mark.parametrize('name,iso', [
    ('China', 'CN'), ('Morocco', 'MA'), ('Macau', 'MO'), ('Oman', 'OM'), ('Russia', 'RU'), ('Serbia', 'RS'),
    ('Burma', 'MM'), ('Bermuda', 'BM'), ('Switzerland', 'CH'), ('Israel', 'IL'), ('Iceland', 'IS'),
    ('Nigeria', 'NG'), ('Niger', 'NE'), ('Turkey', 'TR'), ('United Kingdom', 'GB'),
])
def test_us_name_goes_to_its_own_iso_code(name, iso):
    assert us_name_to_iso2(name) == iso


def test_us_fips_code_is_never_read_as_iso():
    # « CH » est le code FIPS de la Chine ; lu comme de l'ISO, l'avis chinois irait à la Suisse
    out, _ = tac.parse_us([item('China', 3, cat='CH'), item('Switzerland', 1, cat='SZ')])
    assert out['CN']['level'] == 3
    assert out['CH']['level'] == 1


def test_us_real_feed_uses_fips_codes_that_differ_from_iso():
    # le défaut qui a motivé la règle : la majorité des codes américains ne sont pas de l'ISO
    differing = [e for e in load('us') if e['Category'][0] != us_name_to_iso2(e['Title'].split(' - Level')[0].strip())]
    assert len(differing) > 100


def test_us_merges_west_bank_and_gaza_keeping_the_higher_level():
    out, _ = tac.parse_us([item('West Bank', 3), item('Gaza', 4)])
    assert out['PS']['level'] == 4


def test_us_french_west_indies_covers_two_territories():
    out, _ = tac.parse_us([item('French West Indies', 2)])
    assert set(out) == {'GP', 'MQ'}


def test_us_unknown_name_is_skipped_and_reported_never_guessed():
    out, unmapped = tac.parse_us([item('Atlantis', 4, cat='CH')])
    assert out == {} and unmapped == ['Atlantis']


def test_us_title_without_level_is_ignored():
    out, unmapped = tac.parse_us([{'Title': 'Avis sans niveau', 'Category': ['FR']}])
    assert out == {} and unmapped == []


# ---------------------------------------------------------------------------
# Canada, Allemagne
# ---------------------------------------------------------------------------

def test_ca_state_is_shifted_to_the_common_scale():
    data = {'data': {
        'AA': {'country-iso': 'FR', 'advisory-state': 0, 'has-regional-advisory': 0, 'date-published': {'date': '2026-09-01'}},
        'BB': {'country-iso': 'IT', 'advisory-state': 3, 'has-regional-advisory': 1, 'date-published': {'date': '2026-09-02'}},
    }}
    out, _ = tac.parse_ca(data)
    assert out['FR']['level'] == 1 and not out['FR']['partial']
    assert out['IT']['level'] == 4 and out['IT']['partial'] is True
    assert out['IT']['updated'] == '2026-09-02'


def test_ca_real_feed_regions_without_iso_code_are_reported():
    out, unmapped = tac.parse_ca(load('ca'))
    assert len(out) >= 225
    assert any('PT-20' in u for u in unmapped) and any('(IC)' in u for u in unmapped)
    assert 'IC' not in out and 'PT-20' not in out


def test_de_levels_and_partial():
    data = {'response': {'contentList': [1, 2, 3, 4], '1': {'countryCode': 'UA', 'warning': True},
                         '2': {'countryCode': 'MX', 'partialWarning': True},
                         '3': {'countryCode': 'EG', 'situationWarning': True},
                         '4': {'countryCode': 'FR'}}}
    out, _ = tac.parse_de(data)
    assert out['UA']['level'] == 4 and not out['UA']['partial']
    assert out['MX']['level'] == 1 and out['MX']['partial'] and out['MX']['regional_level'] == 4
    assert out['EG']['level'] == 2
    assert out['FR']['level'] == 1


def test_de_real_feed():
    out, unmapped = tac.parse_de(load('de'))
    assert unmapped == [] and len(out) >= 195
    assert out['UA']['level'] == 4


# ---------------------------------------------------------------------------
# Royaume-Uni : pages par pays, pays entier ou partie
# ---------------------------------------------------------------------------

def test_uk_every_real_page_name_is_recognised():
    pages = load('uk')
    out, unmapped = tac.parse_uk(pages)
    assert unmapped == []
    assert len(out) >= 225
    assert set(pages) <= set(UK_SLUG_TO_ISO2)


@pytest.mark.parametrize('slug,iso', [('the-gambia', 'GM'), ('democratic-republic-of-the-congo', 'CD'), ('congo', 'CG'),
                                       ('turkey', 'TR'), ('usa', 'US'), ('gabon', 'GA'), ('guinea-bissau', 'GW')])
def test_uk_slug_table_known_pairs(slug, iso):
    assert UK_SLUG_TO_ISO2[slug] == iso


def test_uk_multi_territory_page_covers_each_territory():
    out, _ = tac.parse_uk({'st-martin-and-st-barthelemy': {'details': {'alert_status': []}}})
    assert set(out) == {'MF', 'BL'}


def test_uk_whole_country_versus_parts():
    pages = {
        'syria': {'details': {'alert_status': ['avoid_all_travel_to_whole_country']}, 'public_updated_at': '2026-10-02T08:30:25Z'},
        'niger': {'details': {'alert_status': ['avoid_all_but_essential_travel_to_whole_country']}},
        'ukraine': {'details': {'alert_status': ['avoid_all_travel_to_parts', 'avoid_all_but_essential_travel_to_parts']}},
        'france': {'details': {'alert_status': []}},
    }
    out, _ = tac.parse_uk(pages)
    assert out['SY']['level'] == 4 and not out['SY']['partial'] and out['SY']['updated'] == '2026-10-02T08:30:25Z'
    assert out['NE']['level'] == 3
    # une consigne limitée à des zones ne relève pas le niveau national
    assert out['UA']['level'] == 1 and out['UA']['partial'] and out['UA']['regional_level'] == 4
    assert out['FR']['level'] == 1 and not out['FR']['partial']


# ---------------------------------------------------------------------------
# Pays-Bas : le niveau est la couleur écrite dans le texte
# ---------------------------------------------------------------------------

def test_nl_iso3_table_covers_every_real_code():
    for record in load('nl'):
        assert record['isocode'] in ISO3_TO_ISO2
    assert ISO3_TO_ISO2['XKX'] == 'XK' and ISO3_TO_ISO2['BQ-SA'] == 'BQ'


def test_nl_single_color_is_the_national_level():
    out, unmapped = tac.parse_nl(load('nl'))
    assert unmapped == []
    for iso in ('UA', 'SY', 'ML'):
        assert out[iso]['level'] == 4 and not out[iso]['partial']


def test_nl_several_colors_national_is_the_lowest_regional_the_highest():
    by_code = {r['isocode']: r for r in load('nl')}
    out, _ = tac.parse_nl([by_code['KOR'], by_code['CIV']])
    # Corée du Sud : rouge (frontière), jaune (au sud de la zone démilitarisée), vert pour le reste
    assert out['KR']['level'] == 1 and out['KR']['partial'] and out['KR']['regional_level'] == 4
    # Côte d'Ivoire : rouge (nord), orange (frontière), jaune pour le reste
    assert out['CI']['level'] == 2 and out['CI']['regional_level'] == 4


def test_nl_colors_reads_the_kleurcode_sentences_only():
    text = '<p>De kleurcode van het reisadvies voor Oekraïne is <b>rood</b>.</p> Er staat ook een groen veld.'
    assert tac.nl_colors(text) == [4]
    assert tac.nl_colors('<li>Voor de rest van Montserrat geldt kleurcode groen.</li>') == [1]
    assert tac.nl_colors('Geen kleur hier') == [] and tac.nl_colors(None) == []


def test_nl_record_without_color_is_skipped_and_unknown_code_reported():
    out, unmapped = tac.parse_nl([{'isocode': 'FRA', 'introduction': 'tekst zonder code'},
                                  {'isocode': 'ZZZ', 'introduction': 'kleurcode rood'}])
    assert out == {} and unmapped == ['ZZZ']


# ---------------------------------------------------------------------------
# Agrégat par pays : maximum, consensus, groupe UE
# ---------------------------------------------------------------------------

def e(level, partial=False):
    return {'level': level, 'partial': partial, 'regional_level': None, 'updated': None}


def test_aggregate_keeps_the_old_keys_and_adds_consensus():
    agg = tac.aggregate({'US': {'RU': e(4)}, 'CA': {'RU': e(4)}, 'GB': {'RU': e(3)}}, 'now')
    ru = agg['RU']
    assert ru['risk_level'] == 4 and ru['consensus_level'] == 4
    assert ru['n_issuers'] == 3 and ru['n_high'] == 3
    assert set(ru['sources']) == {'US', 'CA', 'GB'} and ru['details'] == {'US': 4, 'CA': 4, 'GB': 3}
    assert ru['updated_at'] == 'now'


def test_one_outlier_issuer_sets_the_maximum_but_not_the_consensus():
    agg = tac.aggregate({'US': {'XX': e(4)}, 'CA': {'XX': e(1)}, 'GB': {'XX': e(1)}}, 'now')
    assert agg['XX']['risk_level'] == 4
    assert agg['XX']['consensus_level'] == 1
    assert agg['XX']['n_high'] == 1


def test_consensus_is_the_second_highest_level():
    agg = tac.aggregate({'US': {'AA': e(4)}, 'CA': {'AA': e(3)}, 'GB': {'AA': e(1)}, 'DE': {'AA': e(1)}}, 'now')
    assert agg['AA']['consensus_level'] == 3


def test_single_issuer_country_keeps_its_own_level_as_consensus():
    agg = tac.aggregate({'CA': {'AQ': e(2)}}, 'now')
    assert agg['AQ']['risk_level'] == 2 and agg['AQ']['consensus_level'] == 2 and agg['AQ']['n_issuers'] == 1


def test_a_country_does_not_advise_about_itself():
    agg = tac.aggregate({'GB': {'GB': e(4), 'FR': e(1)}}, 'now')
    assert 'GB' not in agg and 'FR' in agg


def test_eu_group_is_a_view_over_the_member_states_that_publish():
    agg = tac.aggregate({'US': {'RU': e(4)}, 'DE': {'RU': e(4), 'FR': e(1)}, 'NL': {'RU': e(3)}}, 'now')
    assert agg['RU']['eu'] == {'members': {'DE': 4, 'NL': 3}, 'n': 2, 'high': 2}
    assert agg['FR']['eu'] == {'members': {'DE': 1}, 'n': 1, 'high': 0}
    only_us = tac.aggregate({'US': {'RU': e(4)}}, 'now')
    assert 'eu' not in only_us['RU']


# ---------------------------------------------------------------------------
# Instantané et changements
# ---------------------------------------------------------------------------

def snap(day, ok, **countries):
    return {'date': day, 'ok': sorted(ok), 'c': {c: {i: list(v) for i, v in row.items()} for c, row in countries.items()}}


def test_compact_snapshot_keeps_only_notable_countries():
    agg = tac.aggregate({'US': {'RU': e(4), 'FR': e(1), 'MX': e(1, partial=True)}, 'CA': {'RU': e(4)}}, 'now')
    s = tac.compact_snapshot(agg, ['US', 'CA'], '2026-10-07')
    assert s['date'] == '2026-10-07' and s['ok'] == ['CA', 'US']
    assert set(s['c']) == {'RU', 'MX'}
    assert s['c']['RU'] == {'US': [4, 0], 'CA': [4, 0]} and s['c']['MX'] == {'US': [1, 1]}
    json.dumps(s)


def test_diff_reports_escalation_easing_and_regional_changes():
    old = snap('2026-10-06', ['US', 'CA'], RU={'US': (3, 0)}, MX={'US': (2, 0)}, FR={'US': (1, 1)})
    new = snap('2026-10-07', ['US', 'CA'], RU={'US': (4, 0)}, MX={'US': (1, 0)}, FR={'US': (1, 0)}, EG={'CA': (3, 0)})
    events = {(ev['country'], ev['issuer']): ev for ev in tac.diff_snapshots(old, new)}
    assert events[('RU', 'US')]['kind'] == 'escalation' and events[('RU', 'US')]['from'] == 3 and events[('RU', 'US')]['to'] == 4
    assert events[('MX', 'US')]['kind'] == 'easing'
    assert events[('FR', 'US')]['kind'] == 'regional_down'
    assert events[('EG', 'CA')]['kind'] == 'escalation' and events[('EG', 'CA')]['from'] == 1   # absent = niveau 1
    assert len(events) == 4


def test_diff_ignores_an_issuer_that_was_not_answering_on_both_days():
    old = snap('2026-10-06', ['US'], RU={'US': (3, 0)})
    # NL vient d'être ajouté et DE était en panne la veille : aucune fausse vague de « hausses »
    new = snap('2026-10-07', ['US', 'NL', 'DE'], RU={'US': (3, 0), 'NL': (4, 0), 'DE': (4, 0)}, SY={'NL': (4, 0)})
    assert tac.diff_snapshots(old, new) == []


def test_diff_events_are_sorted_by_size_of_the_move():
    old = snap('a', ['US'], AA={'US': (1, 0)}, BB={'US': (3, 0)})
    new = snap('b', ['US'], AA={'US': (4, 0)}, BB={'US': (4, 0)})
    events = tac.diff_snapshots(old, new)
    assert [ev['country'] for ev in events] == ['AA', 'BB']


def test_changes_windows_complete_and_incomplete():
    today = snap('2026-10-07', ['US'], RU={'US': (4, 0)})
    history = [snap('2026-09-06', ['US'], RU={'US': (2, 0)}),     # 31 jours : suffit pour la fenêtre de 30 jours
               snap('2026-09-30', ['US'], RU={'US': (3, 0)}),     # 7 jours
               snap('2026-10-06', ['US'], RU={'US': (4, 0)})]
    out = tac.build_changes(history, today)
    w7, w30 = out['windows']['7'], out['windows']['30']
    assert w7['baseline'] == '2026-09-30' and w7['complete'] is True and w7['events'][0]['from'] == 3
    assert w30['baseline'] == '2026-09-06' and w30['complete'] is True and w30['events'][0]['from'] == 2


def test_changes_a_baseline_far_older_than_the_window_is_flagged_incomplete():
    # relevés manqués pendant plus de trois jours : la page doit dire que la comparaison n'est pas celle de la fenêtre
    today = snap('2026-10-07', ['US'], RU={'US': (4, 0)})
    out = tac.build_changes([snap('2026-08-01', ['US'], RU={'US': (2, 0)})], today)
    w7 = out['windows']['7']
    assert w7['baseline'] == '2026-08-01' and w7['age_days'] == 67 and w7['complete'] is False


def test_changes_with_a_short_history_say_so():
    today = snap('2026-10-07', ['US'], RU={'US': (4, 0)})
    out = tac.build_changes([snap('2026-10-05', ['US'], RU={'US': (3, 0)})], today)
    w7 = out['windows']['7']
    assert w7['baseline'] == '2026-10-05' and w7['age_days'] == 2 and w7['complete'] is False
    assert len(w7['events']) == 1


def test_changes_without_any_history():
    out = tac.build_changes([], snap('2026-10-07', ['US']))
    assert out['windows']['7'] == {'baseline': None, 'age_days': 0, 'complete': False, 'events': []}


def test_changes_same_day_runs_keep_the_last_snapshot():
    today = snap('2026-10-07', ['US'], RU={'US': (4, 0)})
    history = [snap('2026-10-06', ['US'], RU={'US': (1, 0)}), snap('2026-10-06', ['US'], RU={'US': (3, 0)})]
    out = tac.build_changes(history, today)
    assert out['windows']['7']['events'][0]['from'] == 3


# ---------------------------------------------------------------------------
# Collecte : faux réseau
# ---------------------------------------------------------------------------

class FakeResponse:
    def __init__(self, payload, status=200):
        self.payload, self.status = payload, status
        self.encoding = 'utf-8'

    @property
    def status_code(self):
        return self.status

    @property
    def content(self):
        return self.payload.encode('utf-8') if isinstance(self.payload, str) else json.dumps(self.payload).encode('utf-8')

    def raise_for_status(self):
        if self.status >= 400:
            raise requests.HTTPError(f'HTTP {self.status}')

    def json(self):
        return self.payload


class Seq(list):
    """Réponses successives d'une même adresse (une charge utile qui est elle-même une liste reste une charge utile)."""


class FakeSession:
    """routes : url -> charge utile, exception à lever, ou Seq de réponses successives."""

    def __init__(self, routes):
        self.routes, self.headers, self.calls = dict(routes), {}, []

    def get(self, url, timeout=None):
        self.calls.append(url)
        if url not in self.routes and url.startswith(FR_PREFIX):
            return FakeResponse('', status=404)           # fiche française sans onglet Sécurité (ou hors extrait)
        route = self.routes[url]
        if isinstance(route, Seq):
            route = route.pop(0) if len(route) > 1 else route[0]
        if isinstance(route, Exception):
            raise route
        if isinstance(route, FakeResponse):
            return route
        return FakeResponse(route)


FR_PREFIX = tac.FR_URL.split('{slug}')[0]


def read_fixture(name):
    with open(os.path.join(FIXTURES, name), encoding='utf-8') as fh:
        return fh.read()


def real_routes():
    uk_pages = load('uk')
    routes = {
        tac.US_URL: load('us'),
        tac.CA_URL: load('ca'),
        tac.DE_URL: load('de'),
        tac.UK_INDEX_URL: {'links': {'children': [{'details': {'country': {'slug': s}}} for s in uk_pages]}},
        tac.NL_URL.format(offset=0): load('nl'),
        tac.NL_URL.format(offset=len(load('nl'))): [],
        tac.NZ_URL: read_fixture('advisories_nz.html'),
        tac.JP_URL: read_fixture('advisories_jp.html'),
        tac.CN_URL: read_fixture('advisories_cn.html'),
    }
    for name, page in json.loads(read_fixture('advisories_fr.json'))['pages'].items():
        routes[tac.FR_URL.format(slug=fr_slug(name))] = page
    for slug, page in uk_pages.items():
        routes[tac.UK_PAGE_URL.format(slug=slug)] = page
    return routes


@pytest.fixture
def small_nl(monkeypatch):
    """Les extraits de test sont plus petits que les flux réels : 15 pays néerlandais, 40 fiches françaises sur 202. On
    baisse les seuils de panne de ces deux émetteurs seulement (les autres extraits sont complets)."""
    monkeypatch.setitem(tac.MIN_COUNTRIES, 'NL', 10)
    monkeypatch.setattr(tac.advisory_ext, 'FR_MIN_READABLE', 0.15)


def connector(routes=None, sleeps=None):
    return tac.TravelAdvisoryConnector(session=FakeSession(routes or real_routes()),
                                       sleep=(sleeps.append if sleeps is not None else (lambda s: None)))


NOW = datetime(2026, 10, 7, 6, 15)


def test_fetch_issuers_all_nine_answer(small_nl):
    out = connector().fetch_issuers(now=NOW)
    assert set(out) == {'US', 'CA', 'GB', 'DE', 'NL', 'JP', 'NZ', 'CN', 'FR'}
    assert all(r['ok'] and not r['stale'] and r['error'] is None for r in out.values())
    assert out['US']['count'] >= 205 and out['GB']['count'] >= 225
    assert out['CA']['unmapped_count'] == 2 and out['US']['unmapped_count'] == 0


def test_fetch_all_keeps_the_old_entry_point(small_nl):
    agg = connector().fetch_all()
    assert agg['SY']['risk_level'] == 4 and agg['SY']['consensus_level'] == 4
    assert agg['FR']['sources'] and 'eu' in agg['FR']


def test_a_transient_error_is_retried(small_nl):
    sleeps = []
    routes = real_routes()
    routes[tac.DE_URL] = Seq([requests.ConnectionError('coupure'), requests.ConnectionError('coupure'), load('de')])
    out = connector(routes, sleeps).fetch_issuers(now=NOW)
    assert out['DE']['ok'] and sleeps == [1, 2]


def test_a_down_issuer_keeps_its_last_levels_marked_stale_for_three_days(small_nl):
    routes = real_routes()
    first = connector(routes).fetch_issuers(now=NOW)
    previous = {i: {'fetched_at': r['fetched_at'], 'entries': r['entries']} for i, r in first.items()}

    routes[tac.CA_URL] = requests.ConnectionError('hors service')
    day2 = connector(routes).fetch_issuers(previous, datetime(2026, 10, 9, 6, 15))        # 2 jours plus tard
    assert day2['CA']['ok'] is False and day2['CA']['stale'] is True
    assert day2['CA']['entries'] == first['CA']['entries'] and 'ConnectionError' in day2['CA']['error']
    assert day2['CA']['fetched_at'] == first['CA']['fetched_at']

    day5 = connector(routes).fetch_issuers(previous, datetime(2026, 10, 11, 6, 15))       # 4 jours plus tard
    assert day5['CA']['stale'] is False and day5['CA']['entries'] == {} and day5['CA']['count'] == 0


def test_a_truncated_answer_is_a_failure_not_a_reading(small_nl):
    routes = real_routes()
    routes[tac.US_URL] = load('us')[:20]
    out = connector(routes).fetch_issuers(now=NOW)
    assert out['US']['ok'] is False and 'format probablement changé' in out['US']['error']


def test_one_failing_uk_page_does_not_lose_the_others(small_nl):
    routes = real_routes()
    routes[tac.UK_PAGE_URL.format(slug='syria')] = FakeResponse({}, status=500)
    out = connector(routes).fetch_issuers(now=NOW)
    assert out['GB']['ok'] and 'SY' not in out['GB']['entries'] and out['GB']['count'] >= 220


# ---------------------------------------------------------------------------
# Relevé complet
# ---------------------------------------------------------------------------

class MemStore:
    def __init__(self):
        self.data, self.hist = {}, []

    def get(self, key):
        return self.data.get(key)

    def set(self, key, value, ttl):
        self.data[key] = json.loads(json.dumps(value))        # ce qui est écrit doit être du JSON

    def persist(self, name, value, key, ttl):
        self.hist.append({'value': json.loads(json.dumps(value)), 'recorded_at': 'x'})
        self.set(key, value, ttl)

    def history(self, name, days, limit):
        return list(self.hist)


def test_refresh_writes_the_compatible_key_status_snapshot_and_changes(small_nl):
    store = MemStore()
    result = tac.refresh(connector(), store, NOW)
    assert result['success'] and result['issuers_ok'] == ['US', 'CA', 'GB', 'DE', 'NL', 'JP', 'NZ', 'CN', 'FR']
    assert result['issuers_stale'] == [] and result['issuers_down'] == []

    latest = store.data[tac.KEY_LATEST]
    sy = latest['SY']
    assert {'risk_level', 'sources', 'details', 'updated_at', 'consensus_level', 'issuers'} <= set(sy)
    assert result['countries'] == len(latest) and result['danger_3plus'] > 20

    status = store.data[tac.KEY_STATUS]['issuers']
    assert all(s['ok'] for s in status.values())
    assert store.data[tac.KEY_ISSUERS]['US']['entries']
    assert len(store.hist) == 1 and store.hist[0]['value']['ok'] == ['CA', 'CN', 'DE', 'FR', 'GB', 'JP', 'NL', 'NZ', 'US']
    assert store.data[tac.KEY_CHANGES]['windows']['7']['baseline'] is None            # premier relevé


def test_refresh_without_any_issuer_leaves_the_last_good_key_alone():
    store = MemStore()
    store.data[tac.KEY_LATEST] = {'SY': {'risk_level': 4}}
    routes = {url: requests.ConnectionError('hors service') for url in real_routes()}
    result = tac.refresh(connector(routes), store, NOW)
    assert result['success'] is False
    assert store.data[tac.KEY_LATEST] == {'SY': {'risk_level': 4}}
    assert store.hist == []
    assert all(not s['ok'] for s in store.data[tac.KEY_STATUS]['issuers'].values())


def test_refresh_next_day_reports_a_change_and_ignores_the_down_issuer(small_nl):
    store = MemStore()
    routes = real_routes()
    tac.refresh(connector(routes), store, datetime(2026, 10, 6, 6, 15))

    # le lendemain : les États-Unis passent la France de 2 (niveau réel de l'extrait) à 3, le Canada ne répond pas
    us = load('us')
    for entry in us:
        if entry['Title'].startswith('France - '):
            entry['Title'] = 'France - Level 3: Reconsider Travel'
    routes[tac.US_URL] = us
    routes[tac.CA_URL] = requests.ConnectionError('hors service')
    result = tac.refresh(connector(routes), store, datetime(2026, 10, 7, 6, 15))

    assert result['issuers_stale'] == ['CA'] and result['issuers_ok'] == ['US', 'GB', 'DE', 'NL', 'JP', 'NZ', 'CN', 'FR']
    events = store.data[tac.KEY_CHANGES]['windows']['7']['events']
    assert [(ev['country'], ev['issuer'], ev['from'], ev['to']) for ev in events] == [('FR', 'US', 2, 3)]
    assert all(ev['issuer'] != 'CA' for ev in events)
    # les niveaux canadiens périmés restent lisibles dans l'agrégat
    assert 'CA' in store.data[tac.KEY_LATEST]['SY']['issuers']


# ---------------------------------------------------------------------------
# Lecteurs : Omega et Investo lisent le consensus
# ---------------------------------------------------------------------------

def test_omega_counts_countries_advised_against_by_at_least_two_issuers():
    advisories = {'A': {'risk_level': 4, 'consensus_level': 1},      # un seul émetteur à 4
                  'B': {'risk_level': 4, 'consensus_level': 3},
                  'C': {'risk_level': 3, 'consensus_level': 3},
                  'D': {'risk_level': 3},                             # ancien format, sans consensus
                  'E': {'risk_level': 2, 'consensus_level': 2}}
    assert count_advised_against(advisories) == 3
    assert count_advised_against({}) == 0 and count_advised_against(None) == 0


def test_investo_travel_component_reads_the_consensus_not_the_maximum():
    assert travel_advisory_score({'risk_level': 4, 'consensus_level': 1}) == 10
    assert travel_advisory_score({'risk_level': 4, 'consensus_level': 4}) == 95
    assert travel_advisory_score({'risk_level': 3}) == 65          # ancien format
    assert travel_advisory_score(2) == 35                           # entier brut
    assert travel_advisory_score({'consensus_level': 9}) == 10      # valeur hors échelle : le plancher


def test_a_real_feed_gives_the_expected_picture(small_nl):
    agg = connector().fetch_all()
    # les dix pays que tous les émetteurs déconseillent restent déconseillés, quelle que soit la définition
    for iso in ('SY', 'AF', 'IR', 'RU', 'BY'):
        assert agg[iso]['consensus_level'] >= 3
    # un pays visiblement sûr ne l'est pas devenu par accident d'appariement (le piège des codes FIPS)
    assert agg['CH']['consensus_level'] == 1 and agg['MA']['consensus_level'] <= 2
    assert agg['BM']['risk_level'] <= 2          # les Bermudes ne portent pas l'avis de la Birmanie
    assert agg['RS']['risk_level'] <= 3          # la Serbie ne porte pas l'avis de la Russie
