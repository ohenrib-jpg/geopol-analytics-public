"""
Suivi et transparence du pipeline OSoME (Flask/osome_pipeline.py).

Régression centrale : l'analyse suivait son avancement par la date de *publication* du dernier post
analysé, donc un post inséré après coup avec une date plus ancienne (les 55 000 posts récupérés par
script après la panne de septembre) n'était jamais analysé.
"""

import sqlite3
from datetime import datetime, timedelta

import pytest

from Flask import osome_pipeline as op


class Db:
    """db_manager minimal : une connexion SQLite neuve à chaque appel (comme le vrai gestionnaire)."""
    def __init__(self, path):
        self.path = path

    def get_connection(self):
        return sqlite3.connect(self.path)


class FakeDetector:
    """Détecte une propagation pour tout post dont le contenu contient « copie » ; enregistre comme le vrai."""
    THRESHOLD_CROSS_PLATFORM = 0.30
    THRESHOLD_INTRA_DIFFERENT = 0.50
    MAX_CANDIDATES = 500
    TIME_WINDOW_BY_SOURCE = {'default': 72}

    def __init__(self, db, fail_on=None, raise_on=None):
        self.db, self.seen, self.fail_on, self.raise_on = db, [], fail_on, raise_on

    def _load_rss_themes(self):
        return {}

    def detect_propagation_chain(self, post, rss_themes=None):
        self.seen.append(post['id'])
        if post['id'] == self.raise_on:
            raise KeyboardInterrupt if False else _TimeLimit('limite de temps')
        if post['id'] == self.fail_on:
            raise ValueError('post illisible')
        if 'copie' in (post['content'] or ''):
            return {'origin_post_id': 'orig', 'node_post_id': post['id'], 'node_timestamp': post['pub_date']}
        return None

    def save_propagation(self, data):
        conn = self.db.get_connection()
        conn.execute("INSERT OR IGNORE INTO social_propagation (propagation_id, origin_post_id, node_post_id, node_timestamp) VALUES (?, ?, ?, ?)",
                     ('prop_%s' % data['node_post_id'], data['origin_post_id'], data['node_post_id'], data['node_timestamp']))
        conn.commit()
        conn.close()
        return True


class _TimeLimit(Exception):
    """Même nom que celery.exceptions.SoftTimeLimitExceeded."""


_TimeLimit.__name__ = 'SoftTimeLimitExceeded'


def _ts(dt):
    return dt.strftime('%Y-%m-%d %H:%M:%S')


@pytest.fixture(autouse=True)
def _fresh_state_flag():
    op._state_table_ready = False
    yield
    op._state_table_ready = False


@pytest.fixture
def db(tmp_path):
    d = Db(str(tmp_path / 'osome.db'))
    conn = d.get_connection()
    conn.execute("""CREATE TABLE social_posts (id TEXT PRIMARY KEY, title TEXT, content TEXT, pub_date TIMESTAMP,
                    source TEXT, source_type TEXT, author TEXT, sentiment_score REAL, engagement TEXT, created_at TIMESTAMP)""")
    conn.execute("""CREATE TABLE social_propagation (propagation_id TEXT PRIMARY KEY, origin_post_id TEXT, node_post_id TEXT,
                    node_timestamp TIMESTAMP)""")
    conn.commit()
    conn.close()
    return d


def add_post(db, pid, pub, created, content='texte', source_type='mastodon'):
    conn = db.get_connection()
    conn.execute("INSERT INTO social_posts (id, title, content, pub_date, source, source_type, author, sentiment_score, engagement, created_at) "
                 "VALUES (?, ?, ?, ?, ?, ?, 'a', 0, '{}', ?)", (pid, 't', content, _ts(pub), 'src', source_type, _ts(created)))
    conn.commit()
    conn.close()


def nodes(db):
    conn = db.get_connection()
    rows = {r[0] for r in conn.execute("SELECT node_post_id FROM social_propagation")}
    conn.close()
    return rows


NOW = op.utc_now()


@pytest.fixture(autouse=True)
def _no_settle_delay(monkeypatch):
    """Les tests insèrent des posts « à l'instant » : le délai de stabilisation (voir test_settle_*) est désactivé par défaut."""
    monkeypatch.setattr(op, 'SETTLE_SECONDS', 0)


# ── Curseur sur la date d'insertion ──────────────────────────────────────────

def test_recovered_posts_with_old_pub_date_are_analysed(db):
    """Le cas de la panne de septembre : posts publiés il y a un mois, insérés à l'instant."""
    add_post(db, 'ancien-normal', NOW - timedelta(hours=30), NOW - timedelta(hours=30), 'copie')       # avant le curseur
    add_post(db, 'recupere-1', NOW - timedelta(days=30), NOW - timedelta(minutes=5), 'copie')          # publié il y a 30 jours
    add_post(db, 'recupere-2', NOW - timedelta(days=29), NOW - timedelta(minutes=4), 'copie')
    add_post(db, 'recent', NOW - timedelta(minutes=2), NOW - timedelta(minutes=1), 'copie')
    det = FakeDetector(db)
    out = op.run_incremental(det, db)
    assert out['posts'] == 3 and out['saved'] == 3 and out['caught_up'] is True
    assert nodes(db) == {'recupere-1', 'recupere-2', 'recent'}          # l'ancien est avant le curseur initial (24 h)


def test_posts_inserted_in_the_same_transaction_are_all_analysed_exactly_once(db):
    same = NOW - timedelta(minutes=10)
    for i in range(1200):
        add_post(db, 'p%05d' % i, same - timedelta(hours=i % 7), same, 'copie' if i % 2 == 0 else 'rien')
    det = FakeDetector(db)
    out = op.run_incremental(det, db, batch_size=500)
    assert out['posts'] == 1200 and len(det.seen) == len(set(det.seen)) == 1200
    assert len(nodes(db)) == 600


def test_second_run_only_analyses_new_posts_and_cursor_is_stored_in_database(db):
    add_post(db, 'a', NOW - timedelta(hours=1), NOW - timedelta(hours=1), 'copie')
    det = FakeDetector(db)
    op.run_incremental(det, db)
    cursor = op.get_state(db, op.CURSOR_KEY)
    assert cursor['id'] == 'a' and cursor['bootstrap'] == 'sans_ancien_suivi'
    add_post(db, 'b', NOW - timedelta(hours=40), NOW - timedelta(minutes=1), 'copie')                  # publié il y a 40 h, inséré maintenant
    det2 = FakeDetector(db)
    out = op.run_incremental(det2, db)
    assert det2.seen == ['b'] and out['posts'] == 1
    assert op.run_incremental(FakeDetector(db), db)['posts'] == 0


def test_time_budget_leaves_a_partial_run_and_the_next_one_continues(db):
    for i in range(30):
        add_post(db, 'p%02d' % i, NOW - timedelta(hours=2), NOW - timedelta(minutes=60 - i), 'copie')
    det = FakeDetector(db)
    out = op.run_incremental(det, db, batch_size=10, max_posts=15)          # s'arrête après 15 posts
    assert out['posts'] >= 15 and out['status'] == 'partiel' and out['backlog'] > 0 and out['caught_up'] is False
    out2 = op.run_incremental(FakeDetector(db), db, batch_size=10)
    assert out2['caught_up'] is True
    assert len(nodes(db)) == 30


def test_an_error_on_one_post_does_not_stop_the_batch(db):
    for i in range(5):
        add_post(db, 'p%d' % i, NOW - timedelta(hours=2), NOW - timedelta(minutes=30 - i), 'copie')
    out = op.run_incremental(FakeDetector(db, fail_on='p2'), db)
    assert out['posts'] == 5 and out['errors'] == 1 and out['saved'] == 4


def test_celery_time_limit_is_never_swallowed_and_progress_is_kept(db, monkeypatch):
    monkeypatch.setattr(op, 'SAVE_EVERY', 1)
    for i in range(6):
        add_post(db, 'p%d' % i, NOW - timedelta(hours=2), NOW - timedelta(minutes=30 - i), 'copie')
    with pytest.raises(Exception) as err:
        op.run_incremental(FakeDetector(db, raise_on='p3'), db)
    assert type(err.value).__name__ == 'SoftTimeLimitExceeded'
    assert op.get_state(db, op.CURSOR_KEY)['id'] == 'p2'                    # p0..p2 faits, rien n'est rejoué
    out = op.run_incremental(FakeDetector(db), db)
    assert out['posts'] == 3                                                # p3, p4, p5


def test_bootstrap_from_legacy_watermark_resumes_at_first_unseen_post(db):
    wm = NOW - timedelta(hours=10)
    add_post(db, 'deja-vu', wm - timedelta(hours=1), NOW - timedelta(hours=11), 'copie')
    add_post(db, 'retard', wm + timedelta(hours=1), NOW - timedelta(hours=9), 'copie')               # publié après l'ancien suivi
    add_post(db, 'suite', wm + timedelta(hours=5), NOW - timedelta(hours=4), 'copie')
    det = FakeDetector(db)
    op.run_incremental(det, db, legacy_watermark=wm)
    assert det.seen == ['retard', 'suite']
    assert op.get_state(db, op.CURSOR_KEY)['bootstrap'].startswith('ancien_suivi_')


def test_bootstrap_without_pending_posts_waits_for_new_ones(db):
    wm = NOW
    add_post(db, 'ancien', wm - timedelta(hours=3), NOW - timedelta(hours=3), 'copie')
    assert op.run_incremental(FakeDetector(db), db, legacy_watermark=wm)['posts'] == 0


# ── Rattrapage par dates ─────────────────────────────────────────────────────

SINCE, UNTIL = datetime(2026, 9, 4), datetime(2026, 9, 11)


def _gap(db, n=40):
    for i in range(n):
        add_post(db, 'g%03d' % i, SINCE + timedelta(hours=i * 4), NOW - timedelta(days=20), 'copie' if i % 2 == 0 else 'rien')
    add_post(db, 'hors-periode', UNTIL + timedelta(days=1), NOW - timedelta(days=1), 'copie')


def test_backfill_dry_run_counts_estimates_and_writes_nothing(db):
    _gap(db)
    out = op.backfill(FakeDetector(db), db, SINCE, UNTIL, dry_run=True, sample=10)
    assert out['dry_run'] is True and out['posts_in_period'] == 40 and out['posts_to_analyze'] == 40 and out['nodes_already_in_period'] == 0
    assert out['sample_size'] == 10 and out['estimated_propagations'] > 0 and out['done'] is False
    assert nodes(db) == set()
    assert op.get_state(db, op.BACKFILLS_KEY) is None


def test_backfill_analyses_the_period_regardless_of_cursor_and_is_idempotent(db):
    _gap(db)
    out = op.backfill(FakeDetector(db), db, SINCE, UNTIL, dry_run=False, batch_size=15)
    assert out['done'] is True and out['posts'] == 40 and out['saved'] == 20
    assert nodes(db) == {'g%03d' % i for i in range(0, 40, 2)}            # rien hors période
    again = op.backfill(FakeDetector(db), db, SINCE, UNTIL, dry_run=False)
    assert again['posts'] == 0 and again['done'] is True and len(nodes(db)) == 20
    assert op.get_state(db, op.BACKFILLS_KEY)[-1]['done'] is True


def test_backfill_never_adds_a_second_parent_to_a_post_already_in_a_cascade(db):
    """Une propagation est identifiée par (origine, nœud) : ré-analyser un nœud déjà enregistré pourrait
    ajouter une 2e ligne avec une autre origine. Le rattrapage ignore ces posts, simulation comprise."""
    _gap(db)
    conn = db.get_connection()
    conn.execute("INSERT INTO social_propagation (propagation_id, origin_post_id, node_post_id, node_timestamp) "
                 "VALUES ('prop_ancienne_g000', 'ancienne', 'g000', ?)", (_ts(SINCE + timedelta(hours=1)),))
    conn.commit()
    conn.close()
    sim = op.backfill(FakeDetector(db), db, SINCE, UNTIL, dry_run=True, sample=40)
    assert sim['posts_in_period'] == 40 and sim['posts_to_analyze'] == 39
    out = op.backfill(FakeDetector(db), db, SINCE, UNTIL, dry_run=False)
    assert out['posts'] == 39, 'le post déjà nœud n\'est pas ré-analysé'
    conn = db.get_connection()
    rows = conn.execute("SELECT origin_post_id FROM social_propagation WHERE node_post_id = 'g000'").fetchall()
    conn.close()
    assert rows == [('ancienne',)], 'aucune 2e origine ajoutée'


def test_backfill_resumes_after_an_interruption(db, monkeypatch):
    _gap(db, 30)
    monkeypatch.setattr(op, 'SAVE_EVERY', 5)
    clock = iter([0.0] + [0.0] * 8 + [10_000.0] * 500)                      # le budget de temps expire après quelques posts
    monkeypatch.setattr(op.time, 'monotonic', lambda: next(clock))
    first = op.backfill(FakeDetector(db), db, SINCE, UNTIL, dry_run=False, batch_size=10, max_seconds=100)
    assert first['done'] is False and 0 < first['posts'] < 30
    monkeypatch.undo()
    rest = op.backfill(FakeDetector(db), db, SINCE, UNTIL, dry_run=False, batch_size=10)
    assert rest['done'] is True and first['posts'] + rest['posts'] == 30


def test_backfill_rejects_an_empty_period(db):
    with pytest.raises(ValueError):
        op.backfill(FakeDetector(db), db, UNTIL, SINCE)


# ── Couverture et état transparent ───────────────────────────────────────────

def _coverage_data(db):
    """3 jours à 600 posts : le premier sans propagation (le trou), les autres avec."""
    for d, n_prop in ((3, 0), (2, 30), (1, 25)):
        day = (NOW - timedelta(days=d)).replace(hour=12, minute=0, second=0, microsecond=0)
        for i in range(600):
            add_post(db, 'd%d-%03d' % (d, i), day, day, 'copie' if i < n_prop else 'rien')
    det = FakeDetector(db)
    op.set_state(db, op.CURSOR_KEY, {'created_at': (NOW - timedelta(days=4)).isoformat(), 'id': ''})
    op.run_incremental(det, db)
    conn = db.get_connection()
    conn.execute("DELETE FROM social_propagation WHERE node_post_id LIKE 'd3-%'")        # le jour du trou
    conn.commit()
    conn.close()


def test_daily_coverage_flags_the_day_without_propagation(db):
    _coverage_data(db)
    cov = op.daily_coverage(db, days=5, now=NOW)   # NOW est lu à l'import : sans `now`, un test qui franchit minuit UTC compare deux jours différents
    by_day = {r['date']: r for r in cov['days']}
    d3, d2, today = ((NOW - timedelta(days=k)).strftime('%Y-%m-%d') for k in (3, 2, 0))
    assert by_day[d3]['posts'] == 600 and by_day[d3]['nodes'] == 0 and by_day[d3]['flag'] == 'sans_propagation'
    assert by_day[d2]['nodes'] == 30 and by_day[d2]['rate_pct'] == 5.0 and by_day[d2]['flag'] is None
    assert by_day[today]['flag'] == 'partiel'
    assert cov['gap_days'] == [d3]


def test_pipeline_status_reports_reality_and_never_invents(db):
    _coverage_data(db)
    op.set_state(db, op.LAST_ANALYSIS_KEY, {'finished_at': (NOW - timedelta(hours=12)).isoformat(), 'status': 'ok', 'posts': 10})
    status = op.pipeline_status(db, display_max_nodes=800, detector=FakeDetector(db))
    codes = {a['code'] for a in status['alerts']}
    assert {'collection_stale', 'analysis_stale', 'gap_days'} <= codes
    assert status['gap_days'] and status['collection']['posts_inserted_24h'] >= 0
    limits = {l['key']: l for l in status['limits']}
    assert limits['max_candidates']['value'] == 500 and limits['display_max_nodes']['value'] == 800
    assert 'single_parent' in limits and 'lexical_similarity' in limits
    assert status['schedule'] == {}                      # pas de calendrier fourni : rien n'est inventé


def test_pipeline_status_on_empty_database(db):
    status = op.pipeline_status(db)
    assert status['collection']['last_post_inserted_at'] is None
    assert {a['code'] for a in status['alerts']} == {'cursor_pending'}


def test_beat_schedule_info_reads_the_real_celery_schedule():
    schedules = pytest.importorskip('celery.schedules')
    beat = {
        'fetch-social': {'task': 'Flask.tasks.scheduled_tasks.fetch_social_auto', 'schedule': schedules.crontab(hour='*/4', minute=5),
                         'options': {'queue': 'data'}},
        'analyze-propagation': {'task': 'Flask.tasks.scheduled_tasks.analyze_propagation',
                                'schedule': schedules.crontab(hour='1,7,13,19', minute=30)},
        'other': {'task': 'x.y', 'schedule': schedules.crontab(minute=0)},
    }
    info = op.beat_schedule_info(beat)
    assert info['fetch']['runs_per_day'] == 6 and info['fetch']['times_local'][0] == '00:05'
    assert info['analysis']['times_local'] == ['01:30', '07:30', '13:30', '19:30'] and info['analysis']['runs_per_day'] == 4
    assert 'toutes les 2 h' not in info['fetch']['text'] and 'fois par jour' in info['fetch']['text']
    assert 'other' not in info


def test_next_run_is_computed_in_paris_time_not_in_utc():
    """Constat du 5 octobre : la page annonçait « prochain passage 02:05 » pour un calendrier à 00:05 et 04:05 (heure de Paris) :
    le calcul se faisait en UTC, soit 2 h de décalage en été."""
    schedules = pytest.importorskip('celery.schedules')
    beat = {'f': {'task': 'Flask.tasks.scheduled_tasks.fetch_social_auto', 'schedule': schedules.crontab(hour='*/4', minute=5)},
            'a': {'task': 'Flask.tasks.scheduled_tasks.analyze_propagation', 'schedule': schedules.crontab(hour='1,7,13,19', minute=30)}}
    from datetime import datetime as dt
    summer = op.beat_schedule_info(beat, now=dt(2026, 10, 5, 21, 30))              # 23:30 à Paris (UTC+2)
    assert summer['fetch']['next_run_utc'] == '2026-10-05T22:05:00'                 # 00:05 à Paris
    assert summer['analysis']['next_run_utc'] == '2026-10-05T23:30:00'              # 01:30 à Paris
    after = op.beat_schedule_info(beat, now=dt(2026, 10, 5, 22, 10))               # 00:10 à Paris
    assert after['fetch']['next_run_utc'] == '2026-10-06T02:05:00'                  # 04:05 à Paris
    winter = op.beat_schedule_info(beat, now=dt(2026, 12, 1, 22, 0))               # 23:00 à Paris (UTC+1)
    assert winter['fetch']['next_run_utc'] == '2026-12-01T23:05:00' and winter['analysis']['next_run_utc'] == '2026-12-02T00:30:00'
    exact = op.beat_schedule_info(beat, now=dt(2026, 10, 5, 22, 5))                # à l'heure pile : le passage suivant
    assert exact['fetch']['next_run_utc'] == '2026-10-06T02:05:00'


def test_state_roundtrip_and_upsert(db):
    op.set_state(db, 'k', {'a': 1})
    op.set_state(db, 'k', {'a': 2, 'b': [1, 2]})
    assert op.get_state(db, 'k') == {'a': 2, 'b': [1, 2]}
    assert op.get_state(db, 'absent', 'defaut') == 'defaut'


def test_known_limits_report_the_measured_search_depth():
    """Le plafond de candidats est accompagné de sa conséquence réelle : heures couvertes au rythme d'insertion observé."""
    limits = {l['key']: l for l in op.known_limits(FakeDetector(None), 800, posts_per_hour=190.0)}
    assert limits['max_candidates']['value'] == 500
    assert limits['max_candidates']['extra'] == {'posts_per_hour': 190, 'hours_back': 2.6}
    assert 'extra' not in {l['key']: l for l in op.known_limits(FakeDetector(None), 800)}['max_candidates']
