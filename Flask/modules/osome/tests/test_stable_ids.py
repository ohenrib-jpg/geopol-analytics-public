"""Identifiants stables des posts sociaux (audit OSoME, C16) : même identifiant à chaque démarrage de processus, et un
article déjà enregistré garde son identifiant au lieu de devenir un doublon."""

import os
import re
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from Flask import stable_ids as ids

ROOT = Path(__file__).resolve().parents[4]
FLASK_DIR = ROOT / 'Flask'


def _in_fresh_process(code: str, seed: str) -> str:
    env = dict(os.environ, PYTHONHASHSEED=seed, PYTHONPATH=str(ROOT))
    return subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, env=env, check=True).stdout.strip()


# ── Fonctions de hachage ─────────────────────────────────────────────────────

def test_ids_are_identical_in_processes_with_different_hash_salts():
    code = ("from Flask import stable_ids as i;"
            "print(i.rss_post_id('7','https://exemple.org/a'), i.stable_hex('Sommet du G7'), i.stable_int('x'))")
    results = {_in_fresh_process(code, seed) for seed in ('1', '2', '12345', 'random')}
    assert len(results) == 1, 'un identifiant ne doit dépendre ni du processus ni de son démarrage'


def test_the_built_in_hash_is_what_made_ids_unstable():
    """Garde-fou de la raison d'être du module : hash() change d'un processus à l'autre."""
    code = "print(hash('https://exemple.org/a'))"
    assert _in_fresh_process(code, '1') != _in_fresh_process(code, '2')


def test_rss_id_format_and_it_never_collides_with_the_old_scheme():
    pid = ids.rss_post_id('7', 'https://exemple.org/a')
    assert re.fullmatch(r'rss_7_\d{12}', pid)
    old_ids = {'rss_7_%d' % (abs(hash('https://exemple.org/a')) % 10 ** 10)}      # ancien schéma : au plus 10 chiffres
    assert pid not in old_ids
    assert ids.rss_post_id('7', 'https://exemple.org/a') == pid and ids.rss_post_id('8', 'https://exemple.org/a') != pid


def test_hex_ids_keep_the_old_eight_character_shape():
    h = ids.stable_hex('Sommet du G7')
    assert re.fullmatch(r'[0-9a-f]{8}', h) and ids.stable_hex('Sommet du G7') != ids.stable_hex('Sommet du G8')


def test_no_collision_on_a_realistic_volume():
    urls = ['https://exemple.org/article/%d' % n for n in range(50000)]
    assert len({ids.rss_post_id('3', u) for u in urls}) == len(urls)


def test_accents_and_empty_text_do_not_fail():
    assert ids.rss_post_id('1', 'Élections : le résultat du scrutin') != ids.rss_post_id('1', 'Elections : le resultat du scrutin')
    assert re.fullmatch(r'rss_1_\d{12}', ids.rss_post_id('1', ''))


# ── Balayage du code : plus de hash() pour fabriquer un identifiant de post ──

def test_the_aggregator_never_builds_an_id_with_the_salted_builtin_hash():
    source = (FLASK_DIR / 'social_aggregator.py').read_text(encoding='utf-8')
    offenders = [(n + 1, line.strip()) for n, line in enumerate(source.splitlines())
                 if re.search(r'(?<![\w.])hash\(', line) and not line.lstrip().startswith('#')]
    assert not offenders, 'hash() est salé à chaque démarrage : utiliser stable_ids (%s)' % offenders


# ── Réutilisation d'un identifiant déjà enregistré ───────────────────────────

def _post(pid, link='https://exemple.org/a', source='Chatham House'):
    return {'id': pid, 'link': link, 'source': source}


def test_a_known_article_keeps_its_existing_id():
    posts = [_post('rss_7_000000000042')]
    renamed = ids.reuse_known_ids(posts, {('Chatham House', 'https://exemple.org/a'): 'rss_7_999'})
    assert posts[0]['id'] == 'rss_7_999' and renamed == [('rss_7_000000000042', 'rss_7_999')]


def test_only_the_same_source_and_the_same_link_are_matched():
    known = {('Chatham House', 'https://exemple.org/a'): 'rss_7_999'}
    other_source = [_post('rss_8_1', source='RAND')]
    other_link = [_post('rss_7_2', link='https://exemple.org/b')]
    assert ids.reuse_known_ids(other_source, known) == [] and other_source[0]['id'] == 'rss_8_1'
    assert ids.reuse_known_ids(other_link, known) == [] and other_link[0]['id'] == 'rss_7_2'


def test_posts_without_link_and_already_correct_ids_are_left_alone():
    posts = [_post('rss_7_1', link=''), _post('rss_7_999')]
    assert ids.reuse_known_ids(posts, {('Chatham House', 'https://exemple.org/a'): 'rss_7_999'}) == []
    assert [p['id'] for p in posts] == ['rss_7_1', 'rss_7_999']


# ── Enregistrement réel (PostgreSQL local) ───────────────────────────────────

PG_DSN = os.environ.get('GEOPOL_TEST_PG', 'postgresql://geopol_test:geopol_test@127.0.0.1:5432/geopol_test')


@pytest.fixture
def pg():
    psycopg2 = pytest.importorskip('psycopg2')
    try:
        raw = psycopg2.connect(PG_DSN, connect_timeout=3)
    except Exception as e:                                    # pas de PostgreSQL de test : ces tests sont ignorés
        pytest.skip('PostgreSQL de test indisponible : %s' % e)
    raw.autocommit = True
    raw.cursor().execute('DROP TABLE IF EXISTS social_posts')
    raw.close()
    sys.path.insert(0, str(FLASK_DIR))                        # social_aggregator importe `database` à plat
    try:
        from Flask.database_pg import PostgresDatabaseManager
        from Flask.social_aggregator import SocialAggregator
    except Exception as e:
        pytest.skip('module indisponible : %s' % e)
    agg = SocialAggregator.__new__(SocialAggregator)
    agg.db_manager = PostgresDatabaseManager(PG_DSN)
    yield agg
    raw = psycopg2.connect(PG_DSN)
    raw.autocommit = True
    raw.cursor().execute('DROP TABLE IF EXISTS social_posts')
    raw.close()


def _full(pid, link='https://exemple.org/a', source='Chatham House', title='Titre', pub=None):
    return {'id': pid, 'title': title, 'content': 'Contenu', 'link': link, 'pub_date': pub or datetime.utcnow(),
            'source': source, 'source_type': 'rss_institutional', 'author': source, 'engagement': {}}


def _rows(agg, where='1=1'):
    conn = agg.db_manager.get_connection()
    cur = conn.cursor()
    cur.execute('SELECT id, source, link FROM social_posts WHERE %s ORDER BY id' % where)
    out = [tuple(r) for r in cur.fetchall()]
    conn.close()
    return out


def test_the_same_article_under_a_new_salt_is_not_stored_twice(pg):
    pg.save_social_posts([_full('rss_7_111')])                 # identifiant d'un ancien processus
    pg.save_social_posts([_full(ids.rss_post_id(7, 'https://exemple.org/a'))])
    assert _rows(pg) == [('rss_7_111', 'Chatham House', 'https://exemple.org/a')]


def test_two_feeds_carrying_the_same_link_stay_two_posts(pg):
    pg.save_social_posts([_full('rss_7_111'), _full('rss_8_222', source='RAND')])
    pg.save_social_posts([_full(ids.rss_post_id(7, 'https://exemple.org/a')), _full(ids.rss_post_id(8, 'https://exemple.org/a'), source='RAND')])
    assert len(_rows(pg)) == 2


def test_an_old_row_is_not_reused_beyond_the_horizon(pg):
    pg.save_social_posts([_full('rss_7_111')])
    conn = pg.db_manager.get_connection()
    conn.cursor().execute("UPDATE social_posts SET created_at = NOW() - INTERVAL '30 days'")
    conn.commit()
    conn.close()
    pg.save_social_posts([_full(ids.rss_post_id(7, 'https://exemple.org/a'))])
    assert len(_rows(pg)) == 2, 'hors horizon : traité comme un nouvel article'


def test_non_rss_posts_are_never_touched(pg):
    pg.save_social_posts([dict(_full('reddit_abc', link='https://exemple.org/a'), source_type='reddit')])
    pg.save_social_posts([dict(_full('reddit_xyz', link='https://exemple.org/a'), source_type='reddit')])
    assert [r[0] for r in _rows(pg)] == ['reddit_abc', 'reddit_xyz']


def test_a_failing_lookup_never_blocks_the_save(pg, monkeypatch):
    monkeypatch.setattr(pg, 'KNOWN_ID_DAYS', 'abc')            # int('abc') : la recherche échoue, l'enregistrement continue
    assert pg.save_social_posts([_full('rss_7_111')]) == 1
    assert len(_rows(pg)) == 1
