"""Lecture des fichiers GDELT : périmètre, codes de pays, filtres, dédoublonnage, agrégat journalier, couverture.
Fixture réelle : 124 lignes extraites de trois fichiers du 7 octobre 2026 (dont six copies d'une ligne gardée avec un autre
identifiant d'événement, comme GDELT en produit)."""

import csv
import io
import zipfile
from datetime import date, datetime

import pytest

from Flask.modules.game_theory.advisory_geo import ISO3_TO_ISO2
from Flask.modules.relations import gdelt_events as g
from Flask.modules.relations.scope import (CAMEO_OVERRIDES, KEY_COUNTRIES, KEY_COUNTRIES_BY_REASON, MAX_LAG_DAYS,
                                           TRACKED_BASE_CODES, cameo_to_iso2)
from Flask.modules.relations.tests.helpers import FakeResponse, FakeSession, load_bytes, path

SAMPLE = load_bytes('gdelt_export_sample.txt').decode('utf-8')


def make_zip(text: str, name='20261007180000.export.CSV') -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(name, text)
    return buf.getvalue()


def row(a1='USA', a2='IRN', root='04', base='042', quad=1, gold=1.9, mentions=3, tone=-1.2, sqldate='20261007',
        added='20261007180000', url='https://example.org/a'):
    """Ligne synthétique de 61 colonnes (seules les colonnes lues par le module sont renseignées)."""
    r = [''] * g.N_COLUMNS
    r[0] = '1'
    r[g.C_SQLDATE] = sqldate
    r[g.C_ACTOR1_COUNTRY], r[g.C_ACTOR2_COUNTRY] = a1, a2
    r[g.C_BASE_CODE], r[g.C_ROOT_CODE], r[g.C_QUAD] = base, root, str(quad)
    r[g.C_GOLDSTEIN], r[g.C_MENTIONS], r[g.C_TONE] = str(gold), str(mentions), str(tone)
    r[g.C_DATEADDED], r[g.C_URL] = added, url
    return r


def aggregate(rows):
    agg = g.DayAggregator()
    for r in rows:
        agg.add_row(r)
    return agg


# ---- périmètre et codes de pays ----------------------------------------------------------------------------------

def test_scope_is_about_sixty_key_countries_all_valid_iso2():
    assert 60 <= len(KEY_COUNTRIES) <= 70
    valid = set(ISO3_TO_ISO2.values())
    assert KEY_COUNTRIES <= valid
    assert len(set(KEY_COUNTRIES_BY_REASON['G20'])) == 19
    assert {'US', 'CN', 'RU', 'IN', 'IR', 'PK', 'SA', 'IL', 'UA', 'TW'} <= KEY_COUNTRIES      # hors bloc occidental inclus
    all_listed = [c for group in KEY_COUNTRIES_BY_REASON.values() for c in group]
    assert len(all_listed) == len(set(all_listed)), 'un pays listé deux fois'


def test_cameo_codes_become_iso2_and_regions_are_never_guessed():
    assert cameo_to_iso2('USA') == 'US' and cameo_to_iso2('usa') == 'US' and cameo_to_iso2(' CHN ') == 'CN'
    # écarts CAMEO / ISO alpha-3 vérifiés sur les fichiers réels
    assert cameo_to_iso2('TMP') == 'TL' and cameo_to_iso2('ROM') == 'RO' and cameo_to_iso2('ZAR') == 'CD'
    assert {cameo_to_iso2(c) for c in ('PSE', 'GZA', 'WSB')} == {'PS'}
    # régions et groupes vus dans les fichiers : jamais devinés
    for region in ('EUR', 'AFR', 'WST', 'NMR', 'SEA', 'SAS', 'WAF', 'ASA', 'PGS', 'MEA', 'LAM', 'CAS', 'SAF', 'CRB'):
        assert cameo_to_iso2(region) is None, region
    assert cameo_to_iso2('') is None and cameo_to_iso2(None) is None and cameo_to_iso2('ZZZ') is None
    assert set(CAMEO_OVERRIDES.values()) <= set(ISO3_TO_ISO2.values())


# ---- adresses, créneaux, fraîcheur -------------------------------------------------------------------------------

def test_slot_url_is_https_and_names_the_export_file():
    assert g.slot_url(datetime(2026, 10, 7, 18, 0, 0)) == 'https://data.gdeltproject.org/gdeltv2/20261007180000.export.CSV.zip'
    assert g.slot_url(datetime(2026, 1, 2, 3, 45, 0)).endswith('/20260102034500.export.CSV.zip')


def test_day_slots_are_96_quarter_hours_and_can_be_clipped():
    slots = g.day_slots(date(2026, 10, 7))
    assert len(slots) == 96 and slots[0] == datetime(2026, 10, 7, 0, 0) and slots[-1] == datetime(2026, 10, 7, 23, 45)
    clipped = g.day_slots(date(2026, 10, 7), until=datetime(2026, 10, 7, 18, 0))
    assert len(clipped) == 73 and clipped[-1] == datetime(2026, 10, 7, 18, 0)
    assert g.day_slots(date(2026, 10, 7), until=datetime(2026, 10, 6, 23, 45)) == []        # début de journée


def test_lastupdate_real_file_gives_the_newest_export_slot():
    text = load_bytes('gdelt_lastupdate.txt').decode()
    assert g.parse_lastupdate(text) == datetime(2026, 10, 7, 18, 0, 0)
    assert g.parse_lastupdate('') is None and g.parse_lastupdate('garbage line') is None
    assert g.parse_lastupdate('1 x http://h/notadate.export.CSV.zip') is None


# ---- archive -----------------------------------------------------------------------------------------------------

def test_read_zip_returns_text_and_refuses_oversized_archives():
    assert g.read_zip(make_zip('a\tb\n')) == 'a\tb\n'
    with pytest.raises(ValueError):
        g.read_zip(make_zip('x' * 5000), max_bytes=1000)
    with pytest.raises(Exception):
        g.read_zip(b'not a zip')


# ---- filtres et agrégat, ligne par ligne ---------------------------------------------------------------------------

def test_row_filters_each_drop_reason_is_counted():
    agg = aggregate([
        row(),                                                   # gardée
        row(a1='USA', a2='USA'),                                 # même pays
        row(a1='EUR', a2='USA'),                                 # région
        row(a1='', a2='USA'),                                    # pas de pays
        row(a1='USA', a2='IRL'),                                 # hors périmètre (Irlande)
        row(sqldate='20260930'),                                 # événement de 7 jours
        row(sqldate='20261008'),                                 # daté après l'ajout : incohérent
        row(root='05', base='057', quad=9, url='u2'),            # famille hors 1 à 4
        ['too', 'short'],
        row(tone='abc', url='u3'),
    ])
    assert agg.stats['rows'] == 10 and agg.stats['kept'] == 1
    assert agg.stats['same_country'] == 1 and agg.stats['no_country'] == 2 and agg.stats['out_of_scope'] == 1
    assert agg.stats['stale_date'] == 3 and agg.stats['malformed'] == 2
    assert list(agg.pairs) == [('US', 'IR')]


def test_lag_limit_boundaries():
    kept = aggregate([row(sqldate='20261007', url='a'), row(sqldate='20261006', url='b'),
                      row(sqldate='20261005', url='c')])
    assert kept.stats['kept'] == 3 and MAX_LAG_DAYS == 2
    assert aggregate([row(sqldate='20261004')]).stats['stale_date'] == 1


def test_counters_sum_tone_goldstein_quad_and_tracked_codes():
    agg = aggregate([
        row(root='05', base='057', quad=1, gold=3.4, mentions=2, tone=2.0, url='a'),
        row(root='06', base='062', quad=2, gold=6.0, mentions=5, tone=1.0, url='b'),
        row(root='19', base='190', quad=4, gold=-10.0, mentions=1, tone=-8.0, url='c'),     # base non suivie
        row(root='4', base='042', quad=1, gold=1.9, mentions=0, tone=0.5, url='d'),         # famille sur 1 chiffre
    ])
    p = agg.pairs[('US', 'IR')]
    assert p['n'] == 4 and p['mentions'] == 8 and p['q'] == [2, 1, 0, 1]
    assert p['gold'] == pytest.approx(1.3) and p['tone'] == pytest.approx(-4.5)
    assert p['codes'] == {'r05': 1, 'c057': 1, 'r06': 1, 'c062': 1, 'r19': 1, 'r04': 1, 'c042': 1}
    assert '190' not in ''.join(p['codes']) and {'057', '062', '042'} <= set(TRACKED_BASE_CODES)


def test_direction_is_kept_actor_one_to_actor_two():
    agg = aggregate([row(a1='USA', a2='IRN', url='a'), row(a1='IRN', a2='USA', url='b'), row(a1='IRN', a2='USA', url='c')])
    assert agg.pairs[('US', 'IR')]['n'] == 1 and agg.pairs[('IR', 'US')]['n'] == 2


def test_same_article_same_pair_same_family_counts_once_across_the_day():
    agg = aggregate([row(url='x', root='04', base='042'), row(url='x', root='04', base='043'),
                     row(url='x', root='05', base='057'),             # autre famille : gardée
                     row(url='y', root='04'),                         # autre article : gardée
                     row(url='x', root='04', a2='ISR'),               # autre couple : gardée
                     row(url='', root='04'), row(url='', root='04')]) # sans adresse : jamais dédoublonnée
    assert agg.stats['duplicate'] == 1 and agg.stats['kept'] == 6
    assert agg.pairs[('US', 'IR')]['n'] == 5


# ---- fixture réelle contre un calcul indépendant -------------------------------------------------------------------

def oracle(text):
    """Même règle (documentée dans le module), autre écriture : groupement par dictionnaires de tuples."""
    keep, seen, groups = KEY_COUNTRIES, set(), {}
    for r in csv.reader(io.StringIO(text), delimiter='\t', quoting=csv.QUOTE_NONE):
        a, b = cameo_to_iso2(r[7]), cameo_to_iso2(r[17])
        if not a or not b or a == b or a not in keep or b not in keep:
            continue
        added, sql = datetime.strptime(r[59][:8], '%Y%m%d'), datetime.strptime(r[1], '%Y%m%d')
        if not 0 <= (added - sql).days <= 2:
            continue
        if r[60] and (r[60], a, b, r[28]) in seen:
            continue
        seen.add((r[60], a, b, r[28]))
        groups.setdefault((a, b), []).append(r)
    return groups


def test_real_fixture_matches_independent_oracle():
    expected = oracle(SAMPLE)
    agg = g.DayAggregator()
    agg.add_text(SAMPLE)
    assert set(agg.pairs) == set(expected) and len(expected) >= 10
    for key, rows in expected.items():
        p = agg.pairs[key]
        assert p['n'] == len(rows), key
        assert p['mentions'] == sum(int(r[31] or 0) for r in rows)
        assert p['gold'] == pytest.approx(sum(float(r[30]) for r in rows))
        assert p['tone'] == pytest.approx(sum(float(r[34]) for r in rows))
        assert p['q'] == [sum(1 for r in rows if r[29] == str(q)) for q in (1, 2, 3, 4)]
        assert sum(v for k, v in p['codes'].items() if k.startswith('r')) == p['n']        # une famille par événement
    s = agg.stats
    assert s['rows'] == 124 and s['kept'] == sum(len(v) for v in expected.values())
    assert s['duplicate'] >= 6, 'les six copies construites doivent être comptées une seule fois'
    assert s['stale_date'] >= 10 and s['no_country'] >= 10 and s['same_country'] >= 10 and s['out_of_scope'] >= 10
    assert s['rows'] == sum(s[k] for k in ('kept', 'duplicate', 'stale_date', 'no_country', 'same_country',
                                           'out_of_scope', 'malformed'))


def test_real_fixture_contains_the_old_date_trap():
    """Des lignes du fichier de 2026 portent une date d'événement de 2016 ou de 7 jours : elles sont écartées."""
    lags = [(datetime.strptime(r[59][:8], '%Y%m%d') - datetime.strptime(r[1], '%Y%m%d')).days
            for r in csv.reader(io.StringIO(SAMPLE), delimiter='\t', quoting=csv.QUOTE_NONE)]
    assert max(lags) > 6 and min(lags) >= 0


# ---- lecture d'un jour --------------------------------------------------------------------------------------------

def serving(ok_slots=None, missing=(), failing=(), corrupt=(), text=SAMPLE):
    """Faux GDELT : archive de la fixture pour les créneaux listés (tous si None), 404, erreur 500 ou archive illisible."""
    good = make_zip(text)

    def handler(url, params):
        stamp = url.rsplit('/', 1)[-1][:14]
        if stamp in failing:
            return FakeResponse(status=500)
        if stamp in missing:
            return FakeResponse(status=404)
        if stamp in corrupt:
            return b'this is not a zip'
        if ok_slots is not None and stamp not in ok_slots:
            return FakeResponse(status=404)
        return good
    return FakeSession(handler)


def test_compute_day_reads_96_slots_and_reports_full_coverage():
    s = serving()
    res = g.compute_day(s, date(2026, 10, 6), sleep=lambda x: None)
    assert (res.slots_expected, res.slots_ok, res.slots_missing, res.slots_error) == (96, 96, 0, 0)
    assert res.coverage == 1.0 and len(s.calls) == 96 and res.pairs


def test_compute_day_is_idempotent_whatever_the_number_of_identical_slots():
    """Le même contenu relu dans plusieurs créneaux (ou plusieurs passages) ne change pas l'agrégat : pas de double compte."""
    one = g.compute_day(serving(ok_slots={'20261006000000'}), date(2026, 10, 6), sleep=lambda x: None)
    many = g.compute_day(serving(), date(2026, 10, 6), sleep=lambda x: None)
    assert one.slots_ok == 1 and many.slots_ok == 96
    assert one.pairs == many.pairs and one.rows_kept == many.rows_kept
    again = g.compute_day(serving(), date(2026, 10, 6), sleep=lambda x: None)
    assert again.pairs == many.pairs


def test_missing_error_and_corrupt_slots_lower_the_coverage_and_are_told_apart():
    s = serving(missing={'20261006000000', '20261006001500'}, failing={'20261006003000'}, corrupt={'20261006004500'})
    res = g.compute_day(s, date(2026, 10, 6), sleep=lambda x: None)
    assert (res.slots_ok, res.slots_missing, res.slots_error) == (92, 2, 2)
    assert res.coverage == pytest.approx(92 / 96)


def test_transient_error_is_retried_before_counting_as_an_error():
    state = {'n': 0}
    good = make_zip(SAMPLE)

    def handler(url, params):
        if url.endswith('20261006000000.export.CSV.zip') and state['n'] < 2:
            state['n'] += 1
            return FakeResponse(status=503)
        return good
    res = g.compute_day(FakeSession(handler), date(2026, 10, 6), sleep=lambda x: None)
    assert res.slots_error == 0 and res.slots_ok == 96 and state['n'] == 2


def test_today_is_clipped_at_the_last_published_slot():
    s = serving()
    res = g.compute_day(s, date(2026, 10, 7), until=datetime(2026, 10, 7, 12, 0), sleep=lambda x: None)
    assert res.slots_expected == 49 and len(s.calls) == 49
    assert all('20261007' in c[0] and c[0].rsplit('/', 1)[-1][8:12] <= '1200' for c in s.calls)


def test_nothing_readable_gives_zero_ok_slots_not_an_empty_day():
    res = g.compute_day(serving(ok_slots=set()), date(2026, 10, 6), sleep=lambda x: None)
    assert res.slots_ok == 0 and res.slots_missing == 96 and res.pairs == {} and res.coverage == 0.0


def test_fetch_slot_distinguishes_404_from_errors():
    assert g.fetch_slot(FakeSession(lambda u, p: FakeResponse(status=404)), datetime(2026, 10, 6)) is g._MISSING
    with pytest.raises(Exception):
        g.fetch_slot(FakeSession(lambda u, p: FakeResponse(status=500)), datetime(2026, 10, 6), retries=1,
                     sleep=lambda x: None)


def test_fixture_file_is_the_one_checked_in():
    assert path('gdelt_export_sample.txt').endswith('fixtures/gdelt_export_sample.txt')
