"""
Règle unique d'horodatage des articles (Flask/article_dates.py).

Les erreurs de date revenaient parce que chaque flux a ses défauts (futur, absente, 1970,
fuseau ignoré) et que chaque chemin d'ingestion les traitait à sa façon.
"""

import sqlite3
import time
from datetime import datetime, timedelta

import pytest

from Flask.article_dates import (
    MIN_VALID_DATE, coerce_pub_date, parse_date_text, repair_article_dates, resolve_pub_date, to_naive_utc,
)

NOW = datetime(2026, 10, 4, 12, 0, 0)


def _struct(dt):
    return time.struct_time(dt.timetuple())


# ── to_naive_utc ─────────────────────────────────────────────────────────────

def test_struct_time_is_taken_as_utc_unchanged():
    assert to_naive_utc(_struct(datetime(2026, 10, 4, 8, 30, 15))) == datetime(2026, 10, 4, 8, 30, 15)


def test_iso_string_with_offset_is_converted_to_utc():
    # PostgreSQL ignorerait le décalage d'un TIMESTAMP : 14:00+02:00 doit devenir 12:00 UTC
    assert to_naive_utc('2026-10-04T14:00:00+02:00') == datetime(2026, 10, 4, 12, 0, 0)
    assert to_naive_utc('2026-10-04T12:00:00Z') == datetime(2026, 10, 4, 12, 0, 0)


def test_naive_values_are_assumed_utc():
    assert to_naive_utc('2026-10-04 12:00:00') == datetime(2026, 10, 4, 12, 0, 0)
    assert to_naive_utc(datetime(2026, 10, 4, 12, 0)) == datetime(2026, 10, 4, 12, 0)


def test_unusable_values_give_none():
    for bad in (None, '', 'pas une date', (2026, 13, 40, 0, 0, 0), 12):
        assert to_naive_utc(bad) is None


# ── resolve_pub_date ─────────────────────────────────────────────────────────

def test_plausible_date_is_kept():
    when = NOW - timedelta(hours=5)
    assert resolve_pub_date({'published_parsed': _struct(when)}, NOW) == (when, None)


def test_small_clock_skew_is_tolerated():
    when = NOW + timedelta(minutes=30)
    assert resolve_pub_date({'published_parsed': _struct(when)}, NOW) == (when, None)


def test_future_date_is_replaced_by_now():
    # Cas réel : un article du 25 octobre publié un 4 octobre
    assert resolve_pub_date({'published_parsed': _struct(datetime(2026, 10, 25, 9, 0))}, NOW) == (NOW, 'future')


def test_unix_epoch_is_invalid():
    assert resolve_pub_date({'published_parsed': _struct(datetime(1970, 1, 1))}, NOW) == (NOW, 'invalid')


def test_missing_date_falls_back_to_updated_then_to_now():
    updated = NOW - timedelta(days=1)
    assert resolve_pub_date({'updated_parsed': _struct(updated)}, NOW) == (updated, None)
    assert resolve_pub_date({}, NOW) == (NOW, 'missing')


def test_unreadable_published_falls_back_to_next_field():
    created = NOW - timedelta(hours=2)
    entry = {'published_parsed': (2026, 99, 99, 0, 0, 0), 'created_parsed': _struct(created)}
    assert resolve_pub_date(entry, NOW) == (created, None)


def test_attribute_style_entry_like_feedparser():
    class Entry:                      # sans .get : accès par attribut
        published_parsed = _struct(datetime(2026, 10, 3, 6, 0))
    assert resolve_pub_date(Entry(), NOW) == (datetime(2026, 10, 3, 6, 0), None)


# ── repair_article_dates ─────────────────────────────────────────────────────

def _db():
    conn = sqlite3.connect(':memory:')
    conn.execute("CREATE TABLE articles (id INTEGER PRIMARY KEY, feed_url TEXT, pub_date TIMESTAMP, created_at TIMESTAMP)")
    rows = [
        # (feed, pub_date, created_at)
        ('http://ok', NOW - timedelta(hours=3), NOW - timedelta(hours=2)),        # valide
        ('http://bad', NOW + timedelta(days=20), NOW - timedelta(hours=4)),       # futur
        ('http://bad', NOW + timedelta(days=3), NOW - timedelta(hours=1)),        # futur
        ('http://epoch', datetime(1970, 1, 1), NOW - timedelta(hours=6)),         # époque Unix
        ('http://nocreated', NOW + timedelta(days=9), None),                      # irréparable : pas de created_at
    ]
    conn.executemany("INSERT INTO articles (feed_url, pub_date, created_at) VALUES (?, ?, ?)", rows)
    conn.commit()
    return conn


def test_repair_resets_bad_dates_to_ingestion_time():
    conn = _db()
    res = repair_article_dates(conn, NOW)
    assert res['repaired'] == 3
    assert res['feeds'][0] == ('http://bad', 2)                # flux fautif en tête
    rows = {r[0]: r for r in conn.execute("SELECT id, pub_date, created_at FROM articles")}
    assert rows[2][1] == rows[2][2] and rows[3][1] == rows[3][2] and rows[4][1] == rows[4][2]
    assert rows[1][1] != rows[1][2]                             # l'article valide n'est pas touché
    assert str(rows[5][1]).startswith(str((NOW + timedelta(days=9)).year))   # sans created_at : laissé tel quel


def test_repair_is_idempotent():
    conn = _db()
    repair_article_dates(conn, NOW)
    again = repair_article_dates(conn, NOW)
    assert again == {'repaired': 0, 'feeds': []}


def test_min_valid_date_is_year_2000():
    assert MIN_VALID_DATE == datetime(2000, 1, 1)


# ── parse_date_text : sources européennes, américaines, russes, chinoises ────

D = datetime


@pytest.mark.parametrize('text, expected', [
    # relatifs : l'ancien code ne reconnaissait ni « il y a », ni « vor », ni le russe / chinois
    ('3 hours ago', D(2026, 10, 4, 9)), ('an hour ago', D(2026, 10, 4, 11)),
    ('il y a 3 heures', D(2026, 10, 4, 9)), ('il y a une heure', D(2026, 10, 4, 11)), ('il y a 2 jours', D(2026, 10, 2, 12)),
    ('hace 3 horas', D(2026, 10, 4, 9)), ('hace una hora', D(2026, 10, 4, 11)),
    ('vor 3 Stunden', D(2026, 10, 4, 9)), ('vor einer Stunde', D(2026, 10, 4, 11)), ('vor 2 Tagen', D(2026, 10, 2, 12)),
    ('3 ore fa', D(2026, 10, 4, 9)), ("un'ora fa", D(2026, 10, 4, 11)),
    ('há 3 horas', D(2026, 10, 4, 9)), ('3 horas atrás', D(2026, 10, 4, 9)),
    ('3 часа назад', D(2026, 10, 4, 9)), ('час назад', D(2026, 10, 4, 11)), ('5 минут назад', D(2026, 10, 4, 11, 55)),
    ('2 дня назад', D(2026, 10, 2, 12)),
    ('3小时前', D(2026, 10, 4, 9)), ('3 个小时前', D(2026, 10, 4, 9)), ('15分钟前', D(2026, 10, 4, 11, 45)),
    ('2天前', D(2026, 10, 2, 12)), ('半小时前', D(2026, 10, 4, 11, 30)),
    ('刚刚', NOW), ("à l'instant", NOW), ('только что', NOW), ('just now', NOW),
    # hier / aujourd'hui
    ('hier à 15:30', D(2026, 10, 3, 15, 30)), ('Yesterday at 3:30 PM', D(2026, 10, 3, 15, 30)),
    ('вчера в 15:30', D(2026, 10, 3, 15, 30)), ('昨天 15:30', D(2026, 10, 3, 15, 30)),
    ('昨天下午3点30分', D(2026, 10, 3, 15, 30)), ("aujourd'hui 09:05", D(2026, 10, 4, 9, 5)),
    ('ayer a las 15:30', D(2026, 10, 3, 15, 30)), ('gestern, 15:30', D(2026, 10, 3, 15, 30)), ('前天', D(2026, 10, 2, 12)),
    # mois en toutes lettres, abréviations pointées, génitif russe
    ('4 oct. 2026', D(2026, 10, 4)), ('4 oct. 2026 à 15:30', D(2026, 10, 4, 15, 30)),
    ('Oct 4, 2026', D(2026, 10, 4)), ('October 4, 2026 3:30 PM', D(2026, 10, 4, 15, 30)),
    ('Oct 4, 2026 · 3:30 PM UTC', D(2026, 10, 4, 15, 30)),
    ('Sun Oct 04 15:30:00 +0000 2026', D(2026, 10, 4, 15, 30)), ('Sun, 04 Oct 2026 15:30:00 GMT', D(2026, 10, 4, 15, 30)),
    ('Sun, 04 Oct 2026 17:30:00 +0200', D(2026, 10, 4, 15, 30)),
    ('dimanche 4 octobre 2026', D(2026, 10, 4)), ('mar 4 oct 2026', D(2026, 10, 4)),
    ('4 октября 2026 г. в 15:30', D(2026, 10, 4, 15, 30)), ('4 окт 2026', D(2026, 10, 4)), ('4 жовтня 2026', D(2026, 10, 4)),
    ('4 de octubre de 2026', D(2026, 10, 4)), ('4 ottobre 2026', D(2026, 10, 4)), ('4. Oktober 2026', D(2026, 10, 4)),
    ('4 de outubro de 2026', D(2026, 10, 4)), ('4 ago 2026', D(2026, 8, 4)), ('4 set 2026', D(2026, 9, 4)),
    # chinois et formats année en premier
    ('2026年10月4日', D(2026, 10, 4)), ('2026年10月4日 15:30', D(2026, 10, 4, 15, 30)), ('２０２６年１０月４日', D(2026, 10, 4)),
    ('10月4日 15:30', D(2026, 10, 4, 15, 30)), ('2026/10/04 15:30', D(2026, 10, 4, 15, 30)),
    ('2026-10-04T15:30:00+08:00', D(2026, 10, 4, 7, 30)), ('2026-10-04T15:30:00Z', D(2026, 10, 4, 15, 30)),
    # année absente : l'année courante, ou la précédente si la date serait dans le futur
    ('4 oct', D(2026, 10, 4)), ('1 nov', D(2025, 11, 1)),
    # horodatage Unix
    ('1759593000', D(2025, 10, 4, 15, 50)), ('1759593000000', D(2025, 10, 4, 15, 50)),
])
def test_parse_date_text(text, expected):
    assert parse_date_text(text, NOW) == expected


@pytest.mark.parametrize('text', ['', '   ', 'pas une date', '15:30', 'oct 2026', None])
def test_parse_date_text_never_invents_a_date(text):
    assert parse_date_text(text, NOW) is None


def test_numeric_dates_are_disambiguated_by_plausibility():
    # Régression : « 09/11/2026 » (11 septembre pour une source américaine) était lu 9 novembre : futur
    assert parse_date_text('09/11/2026', NOW) == D(2026, 9, 11)
    assert parse_date_text('09/11/2026 18:00', NOW) == D(2026, 9, 11, 18)
    assert parse_date_text('25/12/2025', NOW) == D(2025, 12, 25)          # 25 ne peut être qu'un jour
    assert parse_date_text('12/25/2025', NOW) == D(2025, 12, 25)
    # les deux lectures sont passées : le réglage de la source tranche
    assert parse_date_text('10/04/2026', NOW) == D(2026, 4, 10)
    assert parse_date_text('10/04/2026', NOW, dayfirst=False) == D(2026, 10, 4)
    # le point est l'usage russe/allemand : jour d'abord, même avec une heure « du futur » (fuseau en avance)
    assert parse_date_text('04.10.2026, 15:30', NOW) == D(2026, 10, 4, 15, 30)


def test_source_timezone_is_applied_to_untagged_local_time():
    # Un site chinois affiche l'heure de Pékin sans fuseau : 15:30 locales = 07:30 UTC, pas une heure du futur
    assert parse_date_text('2026-10-04 15:30', NOW, source_utc_offset_hours=8) == D(2026, 10, 4, 7, 30)
    # « aujourd'hui » est le jour de la source, pas celui d'UTC
    assert parse_date_text('今天 02:00', D(2026, 10, 3, 20), source_utc_offset_hours=8) == D(2026, 10, 3, 18)


# ── coerce_pub_date : le point d'entrée des chemins d'ingestion ──────────────

def test_coerce_accepts_every_input_type():
    assert coerce_pub_date(D(2026, 10, 4, 8, 30), NOW) == (D(2026, 10, 4, 8, 30), None)
    assert coerce_pub_date(_struct(D(2026, 10, 4, 8, 30)), NOW) == (D(2026, 10, 4, 8, 30), None)
    assert coerce_pub_date('2026-10-04T10:30:00+02:00', NOW) == (D(2026, 10, 4, 8, 30), None)
    assert coerce_pub_date('il y a 3 heures', NOW) == (D(2026, 10, 4, 9), None)


def test_coerce_replaces_future_invalid_and_missing_by_now():
    assert coerce_pub_date('2099-01-01T00:00:00Z', NOW) == (NOW, 'future')
    assert coerce_pub_date(D(1970, 1, 1), NOW) == (NOW, 'invalid')
    assert coerce_pub_date('n importe quoi', NOW) == (NOW, 'missing')
    assert coerce_pub_date(None, NOW) == (NOW, 'missing')


def test_coerce_naive_local_datetime_with_source_offset():
    assert coerce_pub_date(D(2026, 10, 4, 15, 30), NOW, source_utc_offset_hours=8) == (D(2026, 10, 4, 7, 30), None)


# ── Flux RSS : feedparser ne lit pas, ou lit de travers, les dates non anglaises ──

def test_feedparser_misread_chinese_date_is_caught_by_raw_text():
    feedparser = pytest.importorskip('feedparser')
    xml = """<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>
    <item><title>RU</title><link>http://a/1</link><pubDate>4 октября 2026 г. 15:30</pubDate></item>
    <item><title>ZH</title><link>http://a/2</link><pubDate>2026年10月4日 15:30</pubDate></item>
    <item><title>FR</title><link>http://a/3</link><pubDate>dimanche 4 octobre 2026 15:30</pubDate></item>
    <item><title>OK</title><link>http://a/4</link><pubDate>Sun, 04 Oct 2026 17:30:00 +0200</pubDate></item>
    <item><title>FUTUR</title><link>http://a/5</link><pubDate>Sun, 25 Oct 2099 15:30:00 GMT</pubDate></item>
    </channel></rss>"""
    entries = {e.title: e for e in feedparser.parse(xml).entries}
    now = D(2026, 10, 5, 12)
    assert resolve_pub_date(entries['RU'], now) == (D(2026, 10, 4, 15, 30), None)          # feedparser : None
    assert resolve_pub_date(entries['FR'], now) == (D(2026, 10, 4, 15, 30), None)          # feedparser : None
    # feedparser lit « 2026年10月4日 » comme le 1er octobre : le texte brut le contredit
    assert resolve_pub_date(entries['ZH'], now) == (D(2026, 10, 4, 15, 30), 'misparsed')
    assert resolve_pub_date(entries['OK'], now) == (D(2026, 10, 4, 15, 30), None)          # fuseau explicite : conservé
    assert resolve_pub_date(entries['FUTUR'], now) == (now, 'future')


def test_text_only_entry_dict_like_xml_fallback():
    later = D(2026, 10, 5, 12)
    assert resolve_pub_date({'pubDate': 'Sun, 04 Oct 2026 15:30:00 GMT'}, later) == (D(2026, 10, 4, 15, 30), None)
    assert resolve_pub_date({'published': '3 часа назад'}, later) == (D(2026, 10, 5, 9), None)


# ── Réparation des publications sociales ─────────────────────────────────────

def test_repair_social_posts_table():
    conn = sqlite3.connect(':memory:')
    conn.execute("CREATE TABLE social_posts (id TEXT PRIMARY KEY, source TEXT, pub_date TIMESTAMP, created_at TIMESTAMP)")
    conn.executemany("INSERT INTO social_posts VALUES (?, ?, ?, ?)", [
        ('ok', 'tg_a', NOW - timedelta(hours=1), NOW - timedelta(minutes=30)),
        ('f1', 'weibo_b', NOW + timedelta(days=60), NOW - timedelta(hours=2)),
        ('f2', 'weibo_b', NOW + timedelta(hours=9), NOW - timedelta(hours=1)),      # heure de Pékin prise pour de l'UTC
    ])
    conn.commit()
    res = repair_article_dates(conn, NOW, table='social_posts', group_by='source')
    assert res == {'repaired': 2, 'feeds': [('weibo_b', 2)]}
    assert conn.execute("SELECT COUNT(*) FROM social_posts WHERE pub_date = created_at").fetchone()[0] == 2


def test_repair_refuses_unknown_table():
    with pytest.raises(ValueError):
        repair_article_dates(sqlite3.connect(':memory:'), NOW, table='users; DROP TABLE x')
