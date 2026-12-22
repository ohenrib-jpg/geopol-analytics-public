"""Recherche des candidats de propagation sur toute la fenêtre (audit OSoME, C15 ; réglages et robustesse, A7, C19, C20).

Avant : chaque post n'était comparé qu'aux 500 posts antérieurs les plus récents (2 à 3 h au rythme actuel). L'index
compare à toute la fenêtre temporelle avec **le même score** : ces tests établissent l'équivalence avec la méthode
d'origine (référence recalculée avec `calculate_similarity`, et méthode d'origine réelle sur PostgreSQL), puis la
couverture supplémentaire.
"""

import logging
import os
import random
import sqlite3
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from Flask import candidate_index as ci
from Flask import osome_pipeline as op
from Flask import propagation_detector as pdm
from Flask.propagation_detector import PropagationDetector

ROOT = Path(__file__).resolve().parents[4]
NOW = datetime(2026, 10, 5, 12, 0, 0)


# ── Corpus aléatoire reproductible ───────────────────────────────────────────

TOPICS = [
    ("Zelensky Moscou sanctions Union Européenne gaz livraison hiver accord", ["négociation", "sommet", "Bruxelles"]),
    ("Taiwan Pékin exercice militaire détroit Washington inquiétude flotte", ["manœuvres", "Taipei", "porte-avions"]),
    ("Iran Israël frappe nucléaire Téhéran escalade ONU réunion urgence", ["Netanyahu", "Vienne", "inspection"]),
    ("inflation Banque centrale taux hausse marché obligataire dollar euro", ["Francfort", "Lagarde", "récession"]),
    ("migration Méditerranée Frontex arrivées Lampedusa accord Tunisie", ["Meloni", "Sfax", "quotas"]),
]
NOISE = "alors donc voici hier selon source officiel déclaré ministre porte-parole réaction analyse suite".split()
TYPES = ['reddit', 'mastodon', 'thinktank', 'media', 'youtube', 'telegram', 'rss_institutional']


def make_corpus(n, seed=7, start=NOW - timedelta(hours=400), span_hours=390):
    rnd = random.Random(seed)
    rows = []
    for i in range(n):
        topic, extras = rnd.choice(TOPICS)
        words = topic.split()
        rnd.shuffle(words)
        text = ' '.join(words[:rnd.randint(5, len(words))] + rnd.sample(extras, rnd.randint(0, 2)) + rnd.sample(NOISE, rnd.randint(0, 4)))
        typ = rnd.choice(TYPES)
        pid = ('yt_vid%d_c%d' % (rnd.randint(1, 4), i)) if typ == 'youtube' else '%s_%05d' % (typ[:3], i)
        pub = start + timedelta(seconds=int(i * span_hours * 3600 / n) + rnd.randint(0, 59), microseconds=i)   # dates toutes distinctes
        rows.append((pid, text[:60], text, pub, 'src-' + typ, typ, 'auteur%d' % rnd.randint(1, 30), round(rnd.uniform(-1, 1), 3)))
    return rows


def as_post(row):
    return {'id': row[0], 'title': row[1], 'content': row[2], 'pub_date': row[3], 'source': row[4], 'source_type': row[5],
            'author': row[6], 'sentiment_score': row[7]}


class ListLoader:
    """Charge depuis une liste, comme SqlLoader depuis la base (filtres sur la date d'insertion compris)."""

    def __init__(self, rows, created=None, now=NOW):
        self.entries = [(r, (created or {}).get(r[0], NOW - timedelta(days=30))) for r in rows]
        self.now = now
        self.calls = []

    def cut(self):
        return self.now - timedelta(seconds=ci.SETTLE_SECONDS)

    def rows(self, lo, hi, created_gt=None, created_le=None):
        self.calls.append((lo, hi, created_gt, created_le))
        out = []
        for r, c in self.entries:
            if not (lo <= r[3] < hi):
                continue
            if created_gt is not None and not c > created_gt:
                continue
            if created_le is not None and not c <= created_le:
                continue
            out.append(r)
        return sorted(out, key=lambda r: (r[3], r[0]))


def reference(det, rows, post, cap=None):
    """Méthode d'origine, réécrite sans SQL : fenêtre propre à la source, autres plateformes d'abord, `cap` plus récents."""
    ptype = post['source_type']
    hours = det.TIME_WINDOW_BY_SOURCE.get(ptype, det.TIME_WINDOW_BY_SOURCE['default'])
    cutoff = post['pub_date'] - timedelta(hours=hours)
    cands = [r for r in rows if cutoff <= r[3] < post['pub_date'] and r[0] != post['id']]
    cands.sort(key=lambda r: (0 if r[5] != ptype else 1, -(r[3] - datetime(1970, 1, 1)).total_seconds()))
    if cap:
        cands = cands[:cap]
    text = f"{post['title']} {post['content']}"
    found = []
    for r in cands:
        cross = r[5] != ptype
        if not cross and det._is_same_thread(post['id'], r[0], ptype, r[5]):
            continue
        sim = det.calculate_similarity(text, f"{r[1]} {r[2]}")
        if sim >= (det.THRESHOLD_CROSS_PLATFORM if cross else det.THRESHOLD_INTRA_DIFFERENT):
            found.append((r[0], sim, cross))
    found.sort(key=lambda x: (0 if x[2] else 1, -x[1]))
    return [(pid, sim) for pid, sim, _ in found]


@pytest.fixture(scope='module')
def det():
    return PropagationDetector(db_manager=None)


@pytest.fixture(scope='module')
def corpus():
    return make_corpus(1500)


def build(det, rows, **kw):
    index = ci.CandidateIndex(det, ListLoader(rows, **kw))
    return index


# ── Équivalence avec la méthode d'origine ────────────────────────────────────

def test_the_index_returns_exactly_what_the_original_method_returns_without_its_cap(det, corpus):
    index = build(det, corpus)
    sample = [as_post(r) for r in corpus[300::25]]
    index.prepare(sample)
    checked = matched = 0
    for post in sample:
        expected = reference(det, corpus, post)
        got = [(c['id'], sim) for c, sim in index.find(post)]
        assert got == expected, post['id']
        checked += 1
        matched += bool(expected)
    assert checked >= 40 and matched >= 10, 'le corpus doit produire des correspondances, sinon le test ne prouve rien'


def test_every_source_type_window_and_threshold_level_is_exercised(det, corpus):
    index = build(det, corpus)
    posts = [as_post(r) for r in corpus[600::7]]
    index.prepare(posts)
    levels = {'cross': 0, 'intra': 0}
    for post in posts:
        for cand, sim in index.find(post):
            levels['cross' if cand['source_type'] != post['source_type'] else 'intra'] += 1
    assert levels['cross'] > 0 and levels['intra'] > 0
    assert {as_post(r)['source_type'] for r in corpus[600::7]} >= {'thinktank', 'reddit', 'mastodon', 'youtube'}


def test_ties_are_ordered_by_most_recent_publication_like_the_original_order_by(det):
    rows = [('a', 'x', 'Zelensky Moscou sanctions gaz accord hiver livraison', NOW - timedelta(hours=10), 's', 'reddit', 'u', 0.0),
            ('b', 'x', 'Zelensky Moscou sanctions gaz accord hiver livraison', NOW - timedelta(hours=5), 's', 'reddit', 'u', 0.0),
            ('c', 'x', 'Zelensky Moscou sanctions gaz accord hiver livraison', NOW - timedelta(hours=1), 's', 'reddit', 'u', 0.0)]
    post = dict(as_post(('p', 'x', 'Zelensky Moscou sanctions gaz accord hiver livraison', NOW, 's', 'reddit', 'u', 0.0)))
    index = build(det, rows)
    index.prepare([post])
    assert [c['id'] for c, _ in index.find(post)] == ['c', 'b', 'a']
    assert [pid for pid, _ in reference(det, rows, post)] == ['c', 'b', 'a']


def test_youtube_comments_of_the_same_video_are_still_filtered_as_a_conversation(det):
    text = 'Zelensky Moscou sanctions gaz accord hiver livraison négociation'
    rows = [('yt_vid1_c1', 'x', text, NOW - timedelta(hours=3), 's', 'youtube', 'u', 0.0),
            ('yt_vid2_c2', 'x', text, NOW - timedelta(hours=2), 's', 'youtube', 'u', 0.0)]
    post = as_post(('yt_vid1_c9', 'x', text, NOW, 's', 'youtube', 'u', 0.0))
    index = build(det, rows)
    index.prepare([post])
    assert [c['id'] for c, _ in index.find(post)] == ['yt_vid2_c2'], 'même vidéo : conversation ; autre vidéo : propagation'
    assert [pid for pid, _ in reference(det, rows, post)] == ['yt_vid2_c2']


def test_null_titles_behave_like_the_original_where_none_becomes_text(det):
    rows = [('a', None, 'Zelensky Moscou sanctions gaz accord hiver', NOW - timedelta(hours=2), 's', 'reddit', 'u', None)]
    post = as_post(('p', None, 'Zelensky Moscou sanctions gaz accord hiver', NOW, 's', 'reddit', 'u', None))
    index = build(det, rows)
    index.prepare([post])
    got = [(c['id'], sim) for c, sim in index.find(post)]
    assert got == [(r_id, sim) for r_id, sim in reference(det, rows, post)] and got


# ── Couverture : ce que la méthode des 500 candidats ne voyait pas ───────────

def test_an_origin_older_than_the_500_most_recent_posts_is_found_only_with_the_window(det):
    # même plateforme que le post : la méthode d'origine classe d'abord les AUTRES plateformes, puis les plus récents
    original = ('origine', 'Sommet', 'Zelensky Moscou sanctions Union Européenne gaz livraison hiver accord', NOW - timedelta(hours=60),
                'src', 'reddit', 'auteur', 0.1)
    filler = [('f%04d' % i, 'bruit', 'recette cuisine gâteau chocolat dessert famille dimanche', NOW - timedelta(hours=59) + timedelta(seconds=i * 20),
               'src', 'reddit', 'u', 0.0) for i in range(700)]
    rows = [original] + filler
    post = as_post(('copie', 'Sommet', 'Zelensky Moscou sanctions Union Européenne gaz livraison hiver accord', NOW, 'src', 'reddit', 'u', 0.2))
    assert reference(det, rows, post, cap=500) == [], 'méthode d\'origine : 700 posts plus récents repoussent l\'origine hors des 500'
    index = build(det, rows)
    index.prepare([post])
    found = index.find(post)
    assert [c['id'] for c, _ in found] == ['origine'] and found[0][1] >= det.THRESHOLD_INTRA_DIFFERENT
    assert found[0][0]['sentiment_score'] == 0.1, 'l\'origine porte son sentiment (le sentiment_shift en dépend)'


def test_window_boundaries_are_inclusive_at_the_start_and_exclusive_at_the_post_date(det):
    text = 'Zelensky Moscou sanctions gaz accord hiver livraison négociation'
    post = as_post(('p', 'x', text, NOW, 's', 'mastodon', 'u', 0.0))                     # fenêtre mastodon : 48 h
    rows = [('pile', 'x', text, NOW - timedelta(hours=48), 's', 'reddit', 'u', 0.0),
            ('trop_ancien', 'x', text, NOW - timedelta(hours=48, microseconds=1), 's', 'reddit', 'u', 0.0),
            ('meme_instant', 'x', text, NOW, 's', 'reddit', 'u', 0.0),
            ('posterieur', 'x', text, NOW + timedelta(seconds=1), 's', 'reddit', 'u', 0.0)]
    index = build(det, rows)
    index.prepare([post])
    assert [c['id'] for c, _ in index.find(post)] == ['pile']
    assert [pid for pid, _ in reference(det, rows, post)] == ['pile']


def test_a_post_never_matches_itself(det):
    text = 'Zelensky Moscou sanctions gaz accord hiver livraison négociation'
    rows = [('p', 'x', text, NOW - timedelta(hours=1), 's', 'reddit', 'u', 0.0), ('q', 'x', text, NOW - timedelta(hours=2), 's', 'reddit', 'u', 0.0)]
    index = build(det, rows)
    post = as_post(rows[0])
    index.prepare([post])
    assert [c['id'] for c, _ in index.find(post)] == ['q']


def test_an_explicit_cutoff_overrides_the_source_window(det):
    text = 'Zelensky Moscou sanctions gaz accord hiver livraison négociation'
    rows = [('vieux', 'x', text, NOW - timedelta(hours=100), 's', 'reddit', 'u', 0.0)]
    post = as_post(('p', 'x', text, NOW, 's', 'reddit', 'u', 0.0))
    index = build(det, rows)
    index.prepare([post])
    assert index.find(post) == []                                   # fenêtre reddit : 72 h
    index.prepare([dict(post, source_type='thinktank')])
    assert [c['id'] for c, _ in index.find(dict(post, source_type='thinktank'))] == ['vieux']   # fenêtre think tank : 168 h


# ── Chargement, fenêtre glissante, insertions tardives ───────────────────────

def test_prepare_loads_every_window_of_the_batch_once_and_reuses_it(det, corpus):
    loader = ListLoader(corpus)
    index = ci.CandidateIndex(det, loader)
    batch = [as_post(r) for r in corpus[900:910]]
    summary = index.prepare(batch)
    first_calls = len(loader.calls)
    assert summary['posts'] > 100 and summary['coverage_hours'] >= 48
    index.prepare(batch)
    assert len(loader.calls) == first_calls, 'même lot : rien à recharger'


def test_the_window_slides_forward_and_memory_stays_bounded(det, corpus):
    index = ci.CandidateIndex(det, ListLoader(corpus))
    sizes = []
    for k in range(400, 1400, 100):                                 # lots chronologiques, comme un rattrapage
        index.prepare([as_post(r) for r in corpus[k:k + 20]])
        sizes.append(len(index))
    assert max(sizes) < 0.65 * len(corpus), 'l\'index ne grossit pas avec la période : il glisse avec la fenêtre'
    lo, hi = index.coverage
    assert all(lo <= e.ts for e in index._items) and index._ts == sorted(index._ts)


def test_going_back_in_time_reloads_the_missing_older_part(det, corpus):
    index = ci.CandidateIndex(det, ListLoader(corpus))
    late = [as_post(corpus[1400])]
    index.prepare(late)
    older = as_post(corpus[900])                                    # un post inséré tardivement, publié plus tôt
    index.prepare([older])
    assert [pid for pid, _ in reference(det, corpus, older)] == [c['id'] for c, _ in index.find(older)]


def test_a_recent_insertion_is_invisible_until_it_settles_then_loaded_without_a_full_reload(det):
    text = 'Zelensky Moscou sanctions gaz accord hiver livraison négociation'
    old = ('ancien', 'x', text, NOW - timedelta(hours=5), 's', 'reddit', 'u', 0.0)
    fresh = ('recent', 'x', text, NOW - timedelta(hours=4), 's', 'reddit', 'u', 0.0)
    later = ('tardif', 'x', text, NOW - timedelta(hours=3), 's', 'reddit', 'u', 0.0)
    loader = ListLoader([old, fresh, later], created={'ancien': NOW - timedelta(days=1), 'recent': NOW - timedelta(seconds=30),
                                                      'tardif': NOW + timedelta(minutes=5) - timedelta(seconds=10)}, now=NOW)
    index = ci.CandidateIndex(det, loader)
    post = as_post(('p', 'x', text, NOW - timedelta(hours=1), 's', 'reddit', 'u', 0.0))
    index.prepare([post])
    assert [c['id'] for c, _ in index.find(post)] == ['ancien'], 'inséré il y a 30 s : transaction peut-être encore ouverte'
    loader.now = NOW + timedelta(minutes=5)                         # « recent » a eu le temps de se stabiliser, « tardif » non (il y a 10 s)
    index.prepare([post])
    assert [c['id'] for c, _ in index.find(post)] == ['recent', 'ancien']
    assert index.stats['refreshed'] == 1
    loader.now = NOW + timedelta(minutes=10)
    index.prepare([post])
    assert [c['id'] for c, _ in index.find(post)] == ['tardif', 'recent', 'ancien'] and index.stats['refreshed'] == 2


def test_the_memory_cap_drops_the_oldest_posts_and_says_so(det, corpus, caplog):
    index = ci.CandidateIndex(det, ListLoader(corpus), max_posts=200)
    with caplog.at_level(logging.WARNING):
        index.prepare([as_post(corpus[1400])])
    assert len(index) == 200 and index.stats['trimmed'] > 0
    assert any('plafond' in r.message for r in caplog.records)


def test_aware_and_naive_dates_give_the_same_instant():
    naive = datetime(2026, 10, 5, 12, 0, 0, 123456)
    aware = datetime(2026, 10, 5, 14, 0, 0, 123456, tzinfo=timezone(timedelta(hours=2)))
    assert ci.to_ts(naive) == ci.to_ts(aware) == ci.to_ts('2026-10-05T12:00:00.123456')
    assert ci.to_ts(None) is None and ci.to_ts('pas une date') is None


def test_empty_batch_and_posts_without_date_are_harmless(det):
    index = ci.CandidateIndex(det, ListLoader([]))
    assert index.prepare([])['posts'] == 0 and index.prepare([{'id': 'x', 'pub_date': None}])['posts'] == 0
    assert index.find({'id': 'x', 'pub_date': None, 'title': 't', 'content': 'c'}) == []


# ── Réglages (A7) ────────────────────────────────────────────────────────────

def test_env_settings_accept_valid_values_and_ignore_invalid_ones(monkeypatch, caplog):
    monkeypatch.setenv('OSOME_THRESHOLD_CROSS', '0.4')
    assert pdm._env_float('OSOME_THRESHOLD_CROSS', 0.30) == 0.4
    with caplog.at_level(logging.WARNING):
        monkeypatch.setenv('OSOME_THRESHOLD_CROSS', '7')
        assert pdm._env_float('OSOME_THRESHOLD_CROSS', 0.30) == 0.30
        monkeypatch.setenv('OSOME_THRESHOLD_CROSS', 'abc')
        assert pdm._env_float('OSOME_THRESHOLD_CROSS', 0.30) == 0.30
        monkeypatch.setenv('OSOME_CANDIDATE_MODE', 'turbo')
        assert pdm._env_choice('OSOME_CANDIDATE_MODE', 'recent', ('recent', 'window')) == 'recent'
        monkeypatch.setenv('OSOME_MAX_CANDIDATES', '-3')
        assert pdm._env_int('OSOME_MAX_CANDIDATES', 500) == 500
    assert sum('ignoré' in r.message for r in caplog.records) == 4
    monkeypatch.setenv('OSOME_CANDIDATE_MODE', ' WINDOW ')
    assert pdm._env_choice('OSOME_CANDIDATE_MODE', 'recent', ('recent', 'window')) == 'window'
    monkeypatch.delenv('OSOME_CANDIDATE_MODE')
    assert pdm._env_choice('OSOME_CANDIDATE_MODE', 'recent', ('recent', 'window')) == 'recent'


def test_default_mode_is_the_whole_window_and_the_original_method_stays_available(det, monkeypatch):
    """Décision du 5 octobre 2026 après la simulation en production : `window` par défaut ; `recent` = retour arrière par variable d'environnement."""
    assert PropagationDetector.CANDIDATE_MODE in PropagationDetector.CANDIDATE_MODES
    if 'OSOME_CANDIDATE_MODE' not in os.environ:
        assert PropagationDetector.CANDIDATE_MODE == 'window' and det.new_candidate_index() is not None
    monkeypatch.setattr(PropagationDetector, 'CANDIDATE_MODE', 'recent')
    assert det.new_candidate_index() is None


def test_thread_filtered_types_cover_what_is_same_thread_inspects(det):
    for typ in ('reddit', 'telegram', 'media', 'thinktank', 'rss_institutional', 'bluesky'):
        assert typ not in det.THREAD_FILTERED_TYPES
        assert det._is_same_thread('a_1', 'a_1', typ, typ) is False, 'si ceci change, ajouter le type à THREAD_FILTERED_TYPES'


# ── Sentiment de l'origine (C19) ─────────────────────────────────────────────

def test_sentiment_shift_uses_the_origin_sentiment_and_tolerates_missing_values(det):
    origin = {'pub_date': NOW - timedelta(hours=2), 'sentiment_score': -0.4}
    node = {'pub_date': NOW, 'sentiment_score': 0.3, 'engagement': {}}
    assert det.calculate_propagation_metrics(origin, node)['sentiment_shift'] == pytest.approx(0.7)
    assert det.calculate_propagation_metrics(dict(origin, sentiment_score=None), node)['sentiment_shift'] == pytest.approx(0.3)
    out = det.calculate_propagation_metrics(origin, dict(node, sentiment_score=None))
    assert out['sentiment_shift'] == pytest.approx(0.4) and out['propagation_speed_hours'] == 2.0, 'un NULL ne fait plus échouer tout le calcul'


# ── Pipeline : utilisation de l'index et repli ───────────────────────────────

class _Db:
    def __init__(self, path):
        self.path = path

    def get_connection(self):
        return sqlite3.connect(self.path)


@pytest.fixture(autouse=True)
def _fresh_state_flag():
    op._state_table_ready = False
    yield
    op._state_table_ready = False


def _ts(dt):
    return dt.strftime('%Y-%m-%d %H:%M:%S')


@pytest.fixture
def db(tmp_path):
    d = _Db(str(tmp_path / 'o.db'))
    conn = d.get_connection()
    conn.execute("""CREATE TABLE social_posts (id TEXT PRIMARY KEY, title TEXT, content TEXT, pub_date TIMESTAMP,
                    source TEXT, source_type TEXT, author TEXT, sentiment_score REAL, engagement TEXT, created_at TIMESTAMP)""")
    conn.execute("""CREATE TABLE social_propagation (propagation_id TEXT PRIMARY KEY, origin_post_id TEXT, node_post_id TEXT,
                    node_timestamp TIMESTAMP)""")
    conn.commit()
    conn.close()
    return d


def add_post(db, pid, pub, created):
    conn = db.get_connection()
    conn.execute("INSERT INTO social_posts (id, title, content, pub_date, source, source_type, author, sentiment_score, engagement, created_at) "
                 "VALUES (?, 't', 'texte', ?, 's', 'mastodon', 'u', 0, '{}', ?)", (pid, _ts(pub), _ts(created)))
    conn.commit()
    conn.close()


class IndexedDetector:
    """Détecteur factice : enregistre les index reçus."""

    def __init__(self, fail_prepare=False):
        self.index = None
        self.received = []
        self.prepared = []
        self.fail_prepare = fail_prepare

    def new_candidate_index(self):
        outer = self

        class Idx:
            def prepare(self, posts):
                if outer.fail_prepare:
                    raise RuntimeError('base indisponible')
                outer.prepared.append([p['id'] for p in posts])

            def summary(self):
                return {'posts': 42}
        self.index = Idx()
        return self.index

    def detect_propagation_chain(self, post, rss_themes=None, index=None):
        self.received.append((post['id'], index))
        return None


class PlainDetector:
    """Détecteur sans index (ou en mode `recent`) : aucun argument supplémentaire ne doit lui être passé."""

    def __init__(self):
        self.seen = []

    def detect_propagation_chain(self, post, rss_themes=None):
        self.seen.append(post['id'])
        return None


def test_run_incremental_prepares_the_index_per_batch_and_passes_it_to_the_detector(db, monkeypatch):
    monkeypatch.setattr(op, 'SETTLE_SECONDS', 0)
    for i in range(7):
        add_post(db, 'p%d' % i, NOW - timedelta(hours=i), op.utc_now() - timedelta(minutes=10 - i))
    det = IndexedDetector()
    out = op.run_incremental(det, db, batch_size=3)
    assert out['posts'] == 7 and out['candidate_mode'] == 'window' and out['index'] == {'posts': 42}
    assert [len(b) for b in det.prepared] == [3, 3, 1]
    assert all(idx is det.index for _, idx in det.received)


def test_a_failing_index_falls_back_to_the_original_method_for_the_batch(db, monkeypatch):
    monkeypatch.setattr(op, 'SETTLE_SECONDS', 0)
    add_post(db, 'p0', NOW, op.utc_now() - timedelta(minutes=5))
    det = IndexedDetector(fail_prepare=True)
    out = op.run_incremental(det, db)
    assert out['posts'] == 1 and out['errors'] == 0 and det.received == [('p0', None)]


def test_a_detector_without_index_never_receives_the_index_argument(db, monkeypatch):
    monkeypatch.setattr(op, 'SETTLE_SECONDS', 0)
    add_post(db, 'p0', NOW, op.utc_now() - timedelta(minutes=5))
    det = PlainDetector()
    out = op.run_incremental(det, db)
    assert out['posts'] == 1 and det.seen == ['p0'] and out['candidate_mode'] == 'recent' and 'index' not in out


# ── Délai de stabilisation du curseur (C20) ──────────────────────────────────

def test_a_post_inserted_by_a_slow_transaction_is_not_skipped_by_the_cursor(db, monkeypatch):
    """created_at = début de la transaction : le post `lent` porte une date ANTÉRIEURE à celle de `rapide`, mais n'est visible
    qu'après. Sans délai, l'analyse traiterait `rapide`, avancerait le curseur au-delà, et `lent` serait perdu."""
    monkeypatch.setattr(op, 'SETTLE_SECONDS', 120)
    now = op.utc_now()
    add_post(db, 'rapide', now - timedelta(hours=1), now - timedelta(seconds=300))
    det = PlainDetector()
    op.run_incremental(det, db)
    assert det.seen == ['rapide']
    add_post(db, 'lent', now - timedelta(hours=1), now - timedelta(seconds=290))       # débuté avant « rapide » mais validé maintenant
    add_post(db, 'recent', now - timedelta(minutes=1), now - timedelta(seconds=10))     # trop frais : pas encore analysé
    op.run_incremental(det, db)
    assert det.seen == ['rapide', 'lent'], 'le trop frais attend, rien n\'est sauté'


def test_a_fresh_post_is_analysed_once_it_has_settled(db, monkeypatch):
    monkeypatch.setattr(op, 'SETTLE_SECONDS', 120)
    now = op.utc_now()
    add_post(db, 'frais', now - timedelta(minutes=1), now - timedelta(seconds=30))
    det = PlainDetector()
    assert op.run_incremental(det, db)['posts'] == 0
    monkeypatch.setattr(op, 'SETTLE_SECONDS', 0)
    assert op.run_incremental(det, db)['posts'] == 1 and det.seen == ['frais']


# ── Dates de publication aberrantes (constat de production du 5 octobre 2026 : analyse « 0 post analysé, partielle ») ──────

def test_interval_helpers_merge_and_subtract_exactly():
    assert ci._merge([(5, 8), (1, 3), (3, 4), (7, 10)]) == [(1, 4), (5, 10)]
    assert ci._merge([]) == []
    assert ci._missing((0, 10), [(2, 4), (6, 8)]) == [(0, 2), (4, 6), (8, 10)]
    assert ci._missing((3, 7), [(0, 10)]) == []
    assert ci._missing((0, 3), [(5, 6)]) == [(0, 3)]
    assert ci._missing((0, 10), []) == [(0, 10)]


@pytest.mark.parametrize('odd', [datetime(2011, 12, 13), datetime(1970, 1, 1), datetime(2099, 1, 1)])
def test_a_post_with_an_aberrant_publication_date_does_not_load_the_years_between(det, corpus, odd):
    """Avant : l'index couvrait l'enveloppe du lot, donc 13 ans (≈ 11 000 requêtes, plus de 2 minutes) pour un seul post de 2011."""
    loader = ListLoader(corpus)
    index = ci.CandidateIndex(det, loader)
    batch = [as_post(r) for r in corpus[1000:1005]]
    bizarre = as_post(('bizarre', 'x', 'texte', odd, 's', 'reddit', 'u', 0.0))
    index.prepare(batch + [bizarre])
    assert len(loader.calls) < 60, 'une tranche de 12 h par demi-journée de fenêtre, pas par demi-journée écoulée depuis %s' % odd
    assert index.summary()['coverage_hours'] < 24 * 20
    # et les autres posts du lot gardent exactement leurs résultats
    for post in batch:
        assert [(c['id'], sim) for c, sim in index.find(post)] == reference(det, corpus, post), post['id']


def test_union_of_windows_gives_the_same_results_as_the_envelope_for_distant_posts(det, corpus):
    """Deux groupes éloignés dans le temps : l'espace entre eux n'est pas chargé, les résultats sont ceux de la méthode d'origine."""
    index = build(det, corpus)
    early = [as_post(r) for r in corpus[200:206]]
    late = [as_post(r) for r in corpus[1400:1406]]
    summary = index.prepare(early + late)
    lo, hi = index.coverage
    assert len(index._covered) == 2
    assert summary['coverage_hours'] < (hi - lo) / 3600 - 100, 'seules les fenêtres des posts sont chargées, pas l\'espace qui les sépare'
    for post in early + late:
        assert [(c['id'], sim) for c, sim in index.find(post)] == reference(det, corpus, post), post['id']


def test_a_post_whose_window_is_not_loaded_is_answered_by_the_original_method(corpus):
    seen = []

    class D(PropagationDetector):
        def find_similar_posts(self, post, cutoff_date=None, index=None):
            seen.append((post['id'], index))
            return [('origine', 0.5)]
    index = ci.CandidateIndex(D(db_manager=None), ListLoader(corpus))
    index.prepare([as_post(corpus[1000])])
    covered = as_post(corpus[1000])
    outside = as_post(corpus[100])
    assert index.find(covered) is not None and seen == []
    assert index.find(outside) == [('origine', 0.5)] and seen == [(outside['id'], None)]
    assert index.summary()['fallback'] == 1, 'dit combien de posts ont échappé à l\'index'


def test_covers_follows_the_window_of_each_source_type(det):
    index = ci.CandidateIndex(det, ListLoader([]))
    post = as_post(('p', 't', 'c', NOW, 's', 'thinktank', 'u', 0.0))                 # fenêtre de 168 h
    index.prepare([post])
    assert index.covers(post) and not index.covers(dict(post, pub_date=NOW + timedelta(hours=1)))
    assert not index.covers(dict(post, pub_date=NOW - timedelta(days=30)))
    assert index.covers({'id': 'x', 'pub_date': None}), 'sans date, la méthode d\'origine ne trouve rien non plus'


def _batch_db(db, rows):
    """`rows` : (id, pub_date, created_at) ; tous 'mastodon', comme add_post."""
    for pid, pub, created in rows:
        add_post(db, pid, pub, created)


class RecordingDetector(IndexedDetector):
    def __init__(self):
        super().__init__()
        self.order = []

    def detect_propagation_chain(self, post, rss_themes=None, index=None):
        self.order.append(post['id'])
        return super().detect_propagation_chain(post, rss_themes, index)


def test_incremental_analysis_with_an_index_goes_by_publication_date_inside_each_slice(db, monkeypatch):
    monkeypatch.setattr(op, 'SETTLE_SECONDS', 0)
    monkeypatch.setattr(op, 'INDEX_CHUNK', 4)
    monkeypatch.setattr(op, 'INDEX_GROUP', 2)
    base = op.utc_now() - timedelta(hours=2)
    # ordre d'insertion = a, b, c, d | e, f ; dates de publication à contre-courant, dont une aberrante
    pubs = {'a': NOW - timedelta(hours=1), 'b': datetime(2011, 12, 13), 'c': NOW - timedelta(hours=3), 'd': NOW,
            'e': NOW - timedelta(hours=2), 'f': NOW - timedelta(hours=5)}
    _batch_db(db, [(k, v, base + timedelta(minutes=i)) for i, (k, v) in enumerate(pubs.items())])
    det = RecordingDetector()
    out = op.run_incremental(det, db)
    assert out['posts'] == 6 and out['caught_up'] is True and out['backlog'] == 0
    assert det.order == ['b', 'c', 'a', 'd', 'f', 'e'], 'tranche 1 (a b c d) puis tranche 2 (e f), chacune par date croissante'
    assert [g for g in det.prepared] == [['b', 'c'], ['a', 'd'], ['f', 'e']]


def test_an_interrupted_slice_is_resumed_from_its_start_and_no_post_is_skipped(db, monkeypatch):
    monkeypatch.setattr(op, 'SETTLE_SECONDS', 0)
    monkeypatch.setattr(op, 'INDEX_CHUNK', 4)
    base = op.utc_now() - timedelta(hours=2)
    ids = ['p%d' % i for i in range(10)]
    # publications à contre-courant de l'ordre d'insertion : une interruption en milieu de tranche ne laisse pas un préfixe traité
    _batch_db(db, [(pid, NOW - timedelta(hours=(i * 7) % 10), base + timedelta(minutes=i)) for i, pid in enumerate(ids)])
    det = RecordingDetector()
    clock = {'t': 0.0, 'posts': 0}
    real = det.detect_propagation_chain

    def counting(post, rss_themes=None, index=None):
        clock['posts'] += 1
        clock['t'] = 0.0 if clock['posts'] < 5 else 10_000.0           # le budget de temps est épuisé après 5 posts
        return real(post, rss_themes, index)
    det.detect_propagation_chain = counting
    monkeypatch.setattr(op.time, 'monotonic', lambda: clock['t'])
    first = op.run_incremental(det, db, max_seconds=100)
    assert first['posts'] == 5 and first['status'] == 'partiel'
    assert first['backlog'] == 6, 'seule la première tranche (4 posts) est validée : le curseur n\'a pas bougé au-delà'
    clock.update(t=0.0, posts=-10_000)                                  # plus de limite de temps
    second = op.run_incremental(det, db, max_seconds=100)
    assert second['caught_up'] is True and second['backlog'] == 0
    assert set(det.order) == set(ids), 'aucun post sauté'


def test_a_whole_backlog_with_an_ancient_post_is_analysed_quickly_end_to_end(pg_detector, monkeypatch):
    """Cas réel : une analyse (mode `window`) dont le lot contient un post de 2011 devait charger 13 ans et épuisait son budget de temps."""
    det, db = pg_detector
    monkeypatch.setattr(op, 'SETTLE_SECONDS', 0)
    op._state_table_ready = False
    rows = make_corpus(300, seed=11, start=op.utc_now() - timedelta(hours=60), span_hours=58)
    rows.append(('vieux', 'x', 'Zelensky Moscou sanctions gaz accord', datetime(2011, 12, 13), 's', 'reddit', 'u', 0.0))
    _insert(db, rows)
    op.set_state(db, op.CURSOR_KEY, {'created_at': '2000-01-01T00:00:00', 'id': ''})        # tout est à analyser
    saved = []

    class D(type(det)):
        CANDIDATE_MODE = 'window'
        MAX_CANDIDATES = 500

        def save_propagation(self, prop):
            saved.append(prop['node_post_id'])
            return True

        def _get_existing_hop(self, pid):
            return 0
    window = D(db)
    t0 = time.monotonic()
    out = op.run_incremental(window, db, max_seconds=120)
    assert time.monotonic() - t0 < 60
    assert out['posts'] == 301 and out['caught_up'] is True and out['status'] == 'ok' and out['errors'] == 0
    assert out['candidate_mode'] == 'window' and out['index']['coverage_hours'] < 24 * 20
    assert len(saved) > 0 and out['saved'] == len(saved)


# ── Limites affichées ────────────────────────────────────────────────────────

def test_known_limits_tell_which_candidate_mode_is_in_force(monkeypatch):
    class D(PropagationDetector):
        pass
    D.CANDIDATE_MODE = 'recent'
    keys = [l['key'] for l in op.known_limits(D(None), posts_per_hour=190)]
    assert 'max_candidates' in keys and 'candidate_window' not in keys
    extra = [l for l in op.known_limits(D(None), posts_per_hour=190) if l['key'] == 'max_candidates'][0]['extra']
    assert extra['hours_back'] == round(500 / 190, 1)
    D.CANDIDATE_MODE = 'window'
    limits = op.known_limits(D(None), posts_per_hour=190)
    keys = [l['key'] for l in limits]
    assert 'candidate_window' in keys and 'max_candidates' not in keys and not any('extra' in l for l in limits)


# ── Méthode d'origine réelle sur PostgreSQL ──────────────────────────────────

PG_DSN = os.environ.get('GEOPOL_TEST_PG', 'postgresql://geopol_test:geopol_test@127.0.0.1:5432/geopol_test')


@pytest.fixture
def pg_detector():
    psycopg2 = pytest.importorskip('psycopg2')
    try:
        raw = psycopg2.connect(PG_DSN, connect_timeout=3)
    except Exception as e:
        pytest.skip('PostgreSQL de test indisponible : %s' % e)
    raw.autocommit = True
    cur = raw.cursor()
    cur.execute('DROP TABLE IF EXISTS social_posts')
    cur.execute("""CREATE TABLE social_posts (id TEXT PRIMARY KEY, title TEXT, content TEXT, link TEXT, pub_date TIMESTAMP, source TEXT,
                   source_type TEXT, author TEXT, sentiment_score REAL, sentiment_type TEXT, sentiment_confidence REAL, engagement TEXT,
                   created_at TIMESTAMP DEFAULT NOW())""")
    cur.execute('CREATE INDEX ON social_posts (pub_date)')
    raw.close()
    from Flask.database_pg import PostgresDatabaseManager
    db = PostgresDatabaseManager(PG_DSN)

    class D(PropagationDetector):
        MAX_CANDIDATES = 10 ** 9                       # pour comparer à l'index sans le plafond de la méthode d'origine
    yield D(db), db
    raw = psycopg2.connect(PG_DSN)
    raw.autocommit = True
    raw.cursor().execute('DROP TABLE IF EXISTS social_posts')
    raw.close()


def _insert(db, rows):
    conn = db.get_connection()
    cur = conn.cursor()
    for r in rows:
        cur.execute("INSERT INTO social_posts (id, title, content, link, pub_date, source, source_type, author, sentiment_score, created_at) "
                    "VALUES (%s, %s, %s, '', %s, %s, %s, %s, %s, NOW() - INTERVAL '1 day')", r)
    conn.commit()
    conn.close()


def test_index_equals_the_real_original_method_on_postgresql(pg_detector):
    det, db = pg_detector
    rows = make_corpus(900, seed=11)
    _insert(db, rows)
    index = ci.CandidateIndex(det, ci.SqlLoader(db))
    posts = [as_post(r) for r in rows[200::37]]
    index.prepare(posts)
    compared = with_match = 0
    for post in posts:
        old = [(c['id'], sim) for c, sim in det.find_similar_posts(post)]
        new = [(c['id'], sim) for c, sim in det.find_similar_posts(post, index=index)]
        assert new == old, post['id']
        compared += 1
        with_match += bool(old)
    assert compared >= 15 and with_match >= 5


def test_the_original_method_carries_the_origin_sentiment_now(pg_detector):
    det, db = pg_detector
    text = 'Zelensky Moscou sanctions gaz accord hiver livraison négociation'
    _insert(db, [('o', 'x', text, NOW - timedelta(hours=2), 's', 'reddit', 'u', -0.6)])
    found = det.find_similar_posts(as_post(('p', 'x', text, NOW, 's', 'reddit', 'u', 0.2)))
    assert found and found[0][0]['sentiment_score'] == pytest.approx(-0.6)


def test_posts_sharing_only_the_same_entities_sit_exactly_at_the_cross_platform_threshold(pg_detector):
    # « lundi » et « chacun » n'ont aucun mot commun mais contiennent tous deux la sous-chaîne « un » : entités identiques, score 0,30
    det, db = pg_detector
    older = ('o', '', 'lundi cuisine foot', NOW - timedelta(hours=2), 's1', 'mastodon', 'a', 0.0)
    _insert(db, [older])
    post = as_post(('p', '', 'chacun plage velo', NOW, 's2', 'bluesky', 'b', 0.0))
    found = det.find_similar_posts(post)
    assert found and found[0][1] == pytest.approx(0.30), 'seuil à 0,30 : ce rapprochement sans aucun mot commun est retenu'

    class Strict(PropagationDetector):
        THRESHOLD_CROSS_PLATFORM = 0.31
    assert Strict(db).find_similar_posts(post) == [], 'à 0,31 il disparaît'


def test_comparison_report_shows_what_the_window_adds(pg_detector):
    det, db = pg_detector
    rows = make_corpus(600, seed=5, span_hours=300)
    _insert(db, rows)

    class Capped(PropagationDetector):
        MAX_CANDIDATES = 2                               # plafond volontairement serré pour que la différence soit visible
    capped = Capped(db)
    out = op.compare_candidate_modes(capped, db, NOW - timedelta(days=15), NOW + timedelta(days=1), sample=80)
    assert out['dry_run'] is True and out['sample_size'] == 80 and out['max_candidates'] == 2
    assert out['window']['posts_with_origin'] >= out['legacy']['posts_with_origin']
    assert out['found_only_by_legacy'] == 0, 'la fenêtre complète contient toujours ce que le plafond voyait'
    assert out['found_only_by_window'] > 0 and out['window']['origin_age_hours']['median'] >= out['legacy']['origin_age_hours']['median']
    both = out['same_best_origin'] + out['different_best_origin']
    assert both == out['legacy']['posts_with_origin'], 'tout post trouvé par la méthode d\'origine l\'est aussi par la fenêtre'
    assert set(out['window']['similarity_bands']) == {'<0.35', '0.35-0.50', '0.50-0.70', '>=0.70'}
    variants = out['scoring_variants']
    assert set(variants) == {'entity_word', 'min_lexical_0.10', 'entity_word_and_min_lexical_0.10',
                             'threshold_cross_0.31', 'threshold_cross_0.35', 'threshold_cross_0.40', 'threshold_cross_0.50'}
    for name, report in variants.items():
        assert report['posts_with_origin'] == (out['window']['posts_with_origin'] - report['lost_origin_vs_window']
                                               + report['gained_origin_vs_window']), name
    assert variants['min_lexical_0.10']['settings'] == {'MIN_LEXICAL_OVERLAP': 0.10}
    assert variants['min_lexical_0.10']['posts_with_origin'] <= out['window']['posts_with_origin'], 'une exigence ne fait que retirer'
    assert variants['min_lexical_0.10']['gained_origin_vs_window'] == 0
    for name in ('threshold_cross_0.31', 'threshold_cross_0.35', 'threshold_cross_0.40', 'threshold_cross_0.50'):
        assert variants[name]['gained_origin_vs_window'] == 0 and variants[name]['settings'] == {'THRESHOLD_CROSS_PLATFORM': float(name[-4:])}
        assert variants[name]['posts_with_origin'] <= out['window']['posts_with_origin'], 'un seuil plus haut ne fait que retirer'
    ordered = [variants['threshold_cross_%s' % t]['posts_with_origin'] for t in ('0.31', '0.35', '0.40', '0.50')]
    assert ordered == sorted(ordered, reverse=True), 'plus le seuil monte, moins de posts gardent une origine'
    assert 'scoring_variants' in op.compare_candidate_modes(capped, db, NOW - timedelta(days=15), NOW + timedelta(days=1), sample=10, variants=True)
    assert op.compare_candidate_modes(capped, db, NOW - timedelta(days=15), NOW + timedelta(days=1), sample=10, variants=False)['scoring_variants'] == {}
    with pytest.raises(ValueError):
        op.compare_candidate_modes(capped, db, NOW, NOW - timedelta(days=1))
    conn = db.get_connection()
    cur = conn.cursor()
    cur.execute('SELECT COUNT(*) FROM social_posts')
    assert cur.fetchone()[0] == 600, 'simulation : rien n\'est écrit'
    conn.close()


# ── Qualité du score (A7) : entités en mots entiers, exigence de mots communs ─────────────────────────────

class WordDetector(PropagationDetector):
    ENTITY_MATCH = 'word'


class LexicalDetector(PropagationDetector):
    MIN_LEXICAL_OVERLAP = 0.40       # exigeance forte : les textes de ce corpus se ressemblent, 0,10 n'écarterait aucune paire


class StrictDetector(PropagationDetector):
    ENTITY_MATCH = 'word'
    MIN_LEXICAL_OVERLAP = 0.40


def test_substring_matching_finds_short_acronyms_inside_ordinary_words():
    """Le défaut mesuré en production : « un », « eu », « ue » trouvés dans « jeune », « neutral », « queue »."""
    text = "Un jeune homme a eu une queue neutral devant la mairie"
    found = PropagationDetector(None)._extract_entities(text)
    assert {'un', 'eu', 'ue'} <= found


def test_word_matching_keeps_real_entities_and_drops_fragments():
    d = WordDetector(None)
    assert d._extract_entities("Un jeune homme a eu une queue neutral devant la mairie") == set()
    found = d._extract_entities("L'UE et l'ONU parlent de la Russie, de Trump et de l'OTAN, des sanctions et de la guerre en Ukraine.")
    assert {'ue', 'onu', 'russie', 'otan', 'sanctions', 'guerre', 'ukraine'} <= {x.lower() for x in found}
    assert 'un' not in found and 'eu' not in found, 'les sigles courts exigent les majuscules'
    assert 'EU' not in d._extract_entities("an EU summit") and 'eu' in d._extract_entities("an EU summit")
    assert 'un' in d._extract_entities("the UN assembly") and 'un' not in d._extract_entities("un homme")


def test_word_matching_never_adds_entities_the_original_mode_would_not_find():
    """Mots entiers ⊂ sous-chaînes (hors majuscules ajoutées) : le nouveau mode ne fait que retirer des faux rapprochements."""
    rnd = random.Random(4)
    sub, word = PropagationDetector(None), WordDetector(None)
    for row in make_corpus(300, seed=9):
        text = row[2] + ' ' + rnd.choice(['UE', 'ONU', 'un jeune', 'EU', 'neutral', ''])
        assert word._extract_entities(text) <= sub._extract_entities(text) | {'ue', 'eu', 'un'}


def test_min_lexical_overlap_rejects_pairs_that_share_only_entities():
    a = "Trump Russia NATO Ukraine sanctions"
    b = "Ukraine NATO Russia Trump réunion demain matin Bruxelles"
    assert PropagationDetector(None).calculate_similarity(a, b) > 0
    d = LexicalDetector(None)
    assert d.calculate_similarity("Trump Russia NATO Ukraine", "Ukraine NATO Russia Trump " + ' '.join('autre%d' % i for i in range(60))) == 0.0
    assert d.calculate_similarity(a, a) == 1.0, 'une copie reste une copie'


@pytest.mark.parametrize('cls', [WordDetector, LexicalDetector, StrictDetector], ids=['entites_mots_entiers', 'mots_communs', 'les_deux'])
def test_the_index_equals_the_reference_under_each_scoring_variant(cls, corpus):
    det = cls(db_manager=None)
    index = build(det, corpus)
    sample = [as_post(r) for r in corpus[400::31]]
    index.prepare(sample)
    for post in sample:
        assert [(c['id'], sim) for c, sim in index.find(post)] == reference(det, corpus, post), post['id']


def test_the_lexical_guard_only_removes_matches_never_adds_any(corpus):
    class Demanding(PropagationDetector):
        MIN_LEXICAL_OVERLAP = 0.5              # exigeante : les textes de ce corpus se ressemblent beaucoup, 0,10 n'y écarterait rien
    base, lexical = PropagationDetector(None), Demanding(None)
    ib, il = build(base, corpus), build(lexical, corpus)
    sample = [as_post(r) for r in corpus[500::43]]
    ib.prepare(sample)
    il.prepare(sample)
    removed = 0
    for post in sample:
        with_base = {c['id'] for c, _ in ib.find(post)}
        with_guard = {c['id'] for c, _ in il.find(post)}
        assert with_guard <= with_base
        removed += len(with_base - with_guard)
    assert removed > 0, 'sur ce corpus la garde doit écarter des paires, sinon le test ne prouve rien'


def test_known_limits_report_the_scoring_settings_in_force():
    keys = lambda cls, **kw: [l['key'] for l in op.known_limits(cls(None), **kw)]
    assert 'entity_substring' in keys(PropagationDetector) and 'entity_word' not in keys(PropagationDetector)
    assert 'min_lexical' not in keys(PropagationDetector)
    strict = op.known_limits(StrictDetector(None))
    assert 'entity_word' in [l['key'] for l in strict] and 'entity_substring' not in [l['key'] for l in strict]
    assert [l['value'] for l in strict if l['key'] == 'min_lexical'] == [40]


def test_scoring_env_settings_are_read_like_the_others(monkeypatch):
    monkeypatch.setenv('OSOME_ENTITY_MATCH', 'word')
    monkeypatch.setenv('OSOME_MIN_LEXICAL', '0.15')
    assert pdm._env_choice('OSOME_ENTITY_MATCH', 'substring', PropagationDetector.ENTITY_MATCHES) == 'word'
    assert pdm._env_float('OSOME_MIN_LEXICAL', 0.0) == 0.15
    monkeypatch.setenv('OSOME_MIN_LEXICAL', '2')
    assert pdm._env_float('OSOME_MIN_LEXICAL', 0.0) == 0.0, 'une exigence supérieure à 1 est absurde : ignorée'
