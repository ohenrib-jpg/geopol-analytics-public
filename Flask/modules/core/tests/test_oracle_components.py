"""
Oracle : composantes sur leur échelle propre, cinq domaines, absence reçue comme ignorance (décisions de l'auteur du
01/11/2026 ; audit, addendum 58).

Constat du 31/10/2026 sur le serveur : trois composantes lisaient des tables que plus rien ne remplit, GDELT une colonne
inexistante, les comptages RSS échouaient (motifs LIKE '%x%' passés avec params=()), ACLED saturait, et chaque échec
valait 0,5. La fusion de Dempster-Shafer recevait ce 0,5 comme une preuve « stable », la base l'enregistrait (colonnes
NOT NULL DEFAULT 0.5), la validation P4, les poids et la calibration P5 s'en nourrissaient.

Redis, le catalogue, la base de l'Oracle et PostgreSQL sont des doublures : elles prouvent la logique, pas les valeurs
réelles. Contrôle sur le serveur, après deux jours d'échauffement :
    .venv/bin/python -c "import sqlite3, json; c = sqlite3.connect('instance/oracle_signals.db'); \
r = c.execute('SELECT timestamp, eco_composite, sup_composite, pol_composite, emo_composite, gt_composite, coverage \
FROM signals_history WHERE method = \\"composantes\\" ORDER BY id DESC LIMIT 3').fetchall(); print(*r, sep='\\n')"
"""

import json
import pickle

import pytest

from Flask.lib import data_catalog as catalog
from Flask.oracle import components as C
from Flask.oracle import fusion_engine as FE
from Flask.oracle import game_theory_bridge as GT
from Flask.oracle import lora_trainer as LT
from Flask.oracle import oracle_db
from Flask.oracle import signal_extractor as SE


class BookRedis:
    """Doublure du hash de l'histoire propre des composantes."""

    def __init__(self):
        self.h = {}

    def hgetall(self, key):
        return dict(self.h)

    def pipeline(self):
        rc = self

        class Pipe:
            def hset(self, key, field, value):
                rc.h[field] = value

            def expire(self, *a):
                pass

            def execute(self):
                pass
        return Pipe()


# ── Échelle propre ───────────────────────────────────────────────────────────────────────────────────────────────────

def test_a_source_is_read_against_its_own_history_after_its_warm_up():
    rc = BookRedis()
    for i in range(C.WARMUP_RUNS):                                             # 49, 51, 49… : moyenne 50, σ 1
        out = C.collect(rc, persist=True, read=catalog.store_reader(
            {'economic:logistics_stress:signals': {'score': 50.0 + (1 if i % 2 else -1)}}))
        assert out['supply']['components']['lsi']['status'] == 'warming'      # échauffement : aucune valeur
        assert out['supply']['components']['lsi']['value'] is None
    usual = C.collect(rc, read=catalog.store_reader({'economic:logistics_stress:signals': {'score': 50.0}}))
    assert usual['supply']['components']['lsi']['value'] == pytest.approx(0.5, abs=0.02)   # niveau habituel
    high = C.collect(rc, read=catalog.store_reader({'economic:logistics_stress:signals': {'score': 53.0}}))
    assert high['supply']['components']['lsi']['value'] == 1.0                 # +3 σ et plus : tension pleine
    n = json.loads(rc.h['lsi'])['n']
    C.collect(rc, persist=False, read=catalog.store_reader({'economic:logistics_stress:signals': {'score': 53.0}}))
    assert json.loads(rc.h['lsi'])['n'] == n                                   # une lecture sans persist n'apprend rien


def test_a_carried_value_is_read_but_teaches_nothing():
    rc = BookRedis()
    rc.h['lsi'] = json.dumps({'mean': 50.0, 'var': 1.0, 'n': 100})
    read = catalog.store_reader({'economic:logistics_stress:signals': {'score': 50.0}},
                                ages={'economic:logistics_stress:signals': 10 * 86400})
    out = C.collect(rc, persist=True, read=read)
    lsi = out['supply']['components']['lsi']
    assert lsi['source_status'] == 'carried' and lsi['value'] is not None
    assert json.loads(rc.h['lsi'])['n'] == 100


def test_a_failed_or_missing_source_is_absent_and_the_domain_composite_covers_only_what_is_measured():
    store = {'sec:acled:summary': {'success': False, 'error': 'quota'},
             'logistics:freight_tension:latest': {'z': 1.5}}
    out = C.collect(None, read=catalog.store_reader(store))
    assert out['political']['components']['acled_events']['status'] == 'absent'   # avant : 0,5 par défaut
    assert out['political']['composite'] is None and out['political']['coverage'] == 0.0
    assert out['supply']['composite'] == pytest.approx(0.75)                     # le fret seul (+1,5 σ)
    assert out['supply']['coverage'] == 0.25
    assert out['economic']['composite'] is None


def test_oracle_events_count_zero_as_a_measure_and_a_failure_as_absent(monkeypatch):
    import Flask.oracle.oracle_db as db
    monkeypatch.setattr(db, 'get_events_summary', lambda: {'total_active': 0, 'avg_confidence': 0.0,
                                                           'max_confidence': 0.0, 'top_events': []})
    assert SE.events_context()['value'] == 0.0
    monkeypatch.setattr(db, 'get_events_summary', lambda: (_ for _ in ()).throw(RuntimeError('base verrouillée')))
    assert SE.events_context()['value'] is None


# ── Sentiment social et requêtes ─────────────────────────────────────────────────────────────────────────────────────

def _post(score, kind='negative', conf=0.8):
    return {'sentiment_score': score, 'sentiment_type': kind, 'sentiment_confidence': conf}


def test_unanalysed_social_posts_are_not_a_neutral_sentiment():
    rows = [_post(-0.4)] * SE.MIN_SOCIAL_POSTS + [_post(0.0, 'neutral', 0.0)] * 30
    out = SE.social_sentiment(rows)
    assert out['value'] == -0.4 and out['unanalysed'] == 30                     # avant : moyenne tirée vers 0
    assert SE.social_sentiment([_post(-0.4)] * (SE.MIN_SOCIAL_POSTS - 1))['value'] is None
    assert SE.social_sentiment(None)['value'] is None                           # base injoignable


def test_a_query_without_parameters_keeps_its_like_patterns(monkeypatch):
    seen = {}

    class Cur:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def execute(self, sql, params):
            seen['params'] = params

        def fetchall(self):
            return []

    class Conn:
        def cursor(self, **kw):
            return Cur()

        def close(self):
            pass

    import sys
    import types
    psycopg2 = types.ModuleType('psycopg2')                                    # doublure : le pilote n'est pas requis
    psycopg2.extras = types.SimpleNamespace(RealDictCursor=object)
    monkeypatch.setitem(sys.modules, 'psycopg2', psycopg2)
    monkeypatch.setitem(sys.modules, 'psycopg2.extras', psycopg2.extras)
    monkeypatch.setenv('DATABASE_URL', 'postgresql://x')
    monkeypatch.setattr(psycopg2, 'connect', lambda *a, **k: Conn(), raising=False)
    assert SE._rss_query("SELECT 1 WHERE title LIKE '%sanction%'") == []
    assert seen['params'] is None                                       # avant : () → « tuple index out of range »
    monkeypatch.setattr(psycopg2, 'connect', lambda *a, **k: (_ for _ in ()).throw(OSError('refus')))
    assert SE._rss_query('SELECT 1') is None                                   # échec dit, pas « aucun article »


# ── Théorie des jeux ─────────────────────────────────────────────────────────────────────────────────────────────────

def test_game_theory_counts_only_scenarios_with_a_known_risk_and_observed_inputs():
    assert GT.summarize({})['composite'] is None                                # avant : 0,5
    out = GT.summarize({'ormuz': {'overall_risk': 'high', 'data_coverage': 0.6},
                        'red_sea': {'data_coverage': 0.8},                       # risque absent : avant « moderate »
                        'taiwan': {'overall_risk': 'critical', 'data_coverage': 0.0},   # a priori seuls
                        'kashmir': {'overall_risk': 'elevated'}})
    assert out['composite'] == pytest.approx((0.70 + 0.50) / 2)                # 0,5 calculé : une mesure
    assert set(out['raw']) == {'ormuz', 'kashmir'} and set(out['skipped']) >= {'red_sea', 'taiwan'}
    read = catalog.store_reader({'game_theory:china_triple_leverage:latest': {'overall_risk': 'low',
                                                                              'data_coverage': 1.0}})
    assert GT.extract_gt_signals(read=read)['sources'] == ['game_theory:china_triple_leverage']


# ── Fusion ───────────────────────────────────────────────────────────────────────────────────────────────────────────

PRIOR = {'economic': 0.21, 'supply': 0.21, 'political': 0.21, 'emotional': 0.21, 'game_theory': 0.16}


def test_the_prior_weights_are_those_agreed():
    assert oracle_db.DEFAULT_WEIGHTS == PRIOR


@pytest.fixture
def engine(monkeypatch):
    monkeypatch.setattr(FE, '_get_adaptive_uncertainty', lambda: dict(FE._BASE_UNCERTAINTY))
    monkeypatch.setattr(LT, 'load_calibration', lambda: None)
    e = FE.FusionEngine()
    monkeypatch.setattr(e, '_get_weights', lambda: dict(PRIOR))
    return e


def test_an_absent_domain_enters_the_fusion_as_ignorance(engine):
    res = engine.fuse({'economic': {'composite': 0.8, 'coverage': 1.0}, 'political': {'composite': None}})
    assert res['raw_tension'] == 0.8                                            # avant : ~0,56 (0,5 partout ailleurs)
    assert res['domain_scores']['political'] is None and res['domains_measured'] == ['economic']
    assert res['corroborations'] == [] and res['contradictions'] == []


def test_no_measured_domain_publishes_no_belief(engine):
    res = engine.fuse({d: {'composite': None} for d in C.DOMAINS})
    assert res['available'] is False and res['tension_score'] is None           # avant : tension « modérée »
    assert res['ds_bel_tension'] is None and res['ds_bel_stable'] is None


def test_a_partly_covered_domain_leaves_more_ignorance(engine):
    full = engine.fuse({'economic': {'composite': 0.8, 'coverage': 1.0}})
    thin = engine.fuse({'economic': {'composite': 0.8, 'coverage': 0.15}})
    assert thin['ds_pl_tension'] - thin['ds_bel_tension'] > full['ds_pl_tension'] - full['ds_bel_tension']
    assert thin['ds_bel_tension'] < full['ds_bel_tension']


# ── Base de l'Oracle ─────────────────────────────────────────────────────────────────────────────────────────────────

_OLD_SIGNALS = """CREATE TABLE signals_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp TEXT NOT NULL,
    eco_volatility REAL NOT NULL DEFAULT 0.5, eco_commodity REAL NOT NULL DEFAULT 0.5,
    eco_trade REAL NOT NULL DEFAULT 0.5, eco_composite REAL NOT NULL DEFAULT 0.5,
    pol_gdelt REAL NOT NULL DEFAULT 0.5, pol_acled REAL NOT NULL DEFAULT 0.5,
    pol_sanctions REAL NOT NULL DEFAULT 0.0, pol_composite REAL NOT NULL DEFAULT 0.5,
    emo_sentiment REAL NOT NULL DEFAULT 0.5, emo_propagation REAL NOT NULL DEFAULT 0.5,
    emo_negative REAL NOT NULL DEFAULT 0.5, emo_composite REAL NOT NULL DEFAULT 0.5,
    data_quality REAL NOT NULL DEFAULT 1.0, sources_used TEXT, raw_data TEXT,
    gt_composite REAL NOT NULL DEFAULT 0.5, gt_nash_deviation REAL NOT NULL DEFAULT 0.0,
    gt_escalation REAL NOT NULL DEFAULT 0.0)"""


@pytest.fixture
def db(monkeypatch, tmp_path):
    monkeypatch.setattr(oracle_db, 'DB_PATH', str(tmp_path / 'oracle.db'))
    return oracle_db


def test_the_old_history_is_kept_as_is_and_absence_is_stored_as_null(db):
    conn = db.get_connection()
    conn.execute(_OLD_SIGNALS)
    conn.execute("INSERT INTO signals_history (id, timestamp, eco_composite) VALUES (41, '2026-10-30T10:00:00', 0.5)")
    conn.commit()
    conn.close()
    db.init_db()
    sid = db.insert_signals({'timestamp': '2026-11-01T08:45:00', 'economic': {'composite': 0.62},
                             'political': {'composite': None}, 'game_theory': {'composite': None},
                             'coverage': {'economic': 0.3}})                     # avant : NOT NULL → IntegrityError
    conn = db.get_connection()
    rows = {r['id']: dict(r) for r in conn.execute('SELECT * FROM signals_history')}
    conn.close()
    assert rows[41]['method'] == 'legacy' and rows[41]['eco_composite'] == 0.5  # ancienne ligne, même identifiant
    assert sid > 41 and rows[sid]['method'] == C.METHOD
    assert rows[sid]['pol_composite'] is None and rows[sid]['gt_composite'] is None
    db.init_db()                                                                # idempotent
    assert db.get_recent_signals(5)[0]['id'] == sid


def _outcome(conn, fid, notes):
    conn.execute("INSERT INTO forecast_outcome (forecast_id, timestamp_validation, reality_tension, notes) "
                 "VALUES (?, '2026-11-01', 0.5, ?)", (fid, json.dumps(notes)))


def test_weights_learn_only_from_validations_of_the_current_method(db, monkeypatch):
    import redis
    monkeypatch.setattr(redis, 'from_url', lambda *a, **k: (_ for _ in ()).throw(OSError('pas de Redis')))
    db.init_db()
    conn = db.get_connection()
    legacy = {'domain_precision': {'economic': 0.95, 'political': 0.2, 'emotional': 0.2, 'game_theory': 0.2}}
    for i in range(10):
        _outcome(conn, i, legacy)
    conn.commit()
    conn.close()
    assert db.get_forecast_source_weights() == PRIOR                            # avant : poids tirés des 0,5
    notes = [{'method': C.METHOD, 'domain_precision': {d: 0.8 for d in C.DOMAINS}}] * 4
    assert db.weights_from_precision(notes) is None                              # pas encore assez de précisions
    w = db.weights_from_precision(notes * 2)
    assert w['method'] == C.METHOD and sum(w[d] for d in C.DOMAINS) == pytest.approx(1.0, abs=1e-3)


def test_a_forecast_of_the_old_method_is_not_validated_against_the_new_one(db, monkeypatch):
    from Flask.tasks import oracle_tasks as OT
    db.init_db()
    old_id = db.insert_signals({'timestamp': '2026-09-01T10:00:00'})
    conn = db.get_connection()
    conn.execute("UPDATE signals_history SET method = 'legacy', eco_composite = 0.5 WHERE id = ?", (old_id,))
    conn.execute("INSERT INTO forecast_history (timestamp_t, signal_snapshot_id, tension_score, confidence, "
                 "horizon_weeks) VALUES ('2026-09-01T10:00:00', ?, 0.42, 0.6, 4)", (old_id,))
    conn.commit()
    conn.close()
    monkeypatch.setattr(SE.SignalExtractor, 'extract',
                        lambda self, persist=False: {'economic': {'composite': 0.7, 'coverage': 1.0}})
    monkeypatch.setattr(FE.FusionEngine, 'fuse', lambda self, snap: {'tension_score': 0.7})
    import Flask.utils.redis_cache as rcache
    monkeypatch.setattr(rcache, 'redis_conn', lambda: None)
    monkeypatch.setattr(OT, '_update_source_weights', lambda conn: None)
    assert OT.validate_oracle_forecasts.run()['validated'] == 1
    rows = db.get_recent_outcomes(5)
    assert rows[0]['scenario_realized'] == 'inconclusive'
    assert rows[0]['precision_score'] is None                                   # avant : 0.0, compté dans les moyennes
    assert rows[0]['notes']['method'] == 'legacy'


# ── Calibration P5 ───────────────────────────────────────────────────────────────────────────────────────────────────

class _Shift:
    def predict(self, X):
        return [X[0][0] + 0.3]


def test_a_calibration_trained_before_the_change_of_method_is_not_applied(monkeypatch, tmp_path):
    path = tmp_path / 'calib.pkl'
    monkeypatch.setattr(LT, 'CALIB_PATH', path)
    monkeypatch.setattr(LT, '_CALIB_CACHE', None)
    path.write_bytes(pickle.dumps({'version': 1, 'bias_reg': _Shift()}))
    assert LT.correct_tension(0.5) == 0.5                                        # avant : 0.8
    assert LT.correct_tension(None) is None
    monkeypatch.setattr(LT, '_CALIB_CACHE', None)
    path.write_bytes(pickle.dumps({'version': 2, 'method': C.METHOD, 'bias_reg': _Shift()}))
    assert LT.correct_tension(0.5) == pytest.approx(0.8)


def test_training_samples_skip_forecasts_with_a_missing_input():
    full = {f: 0.5 for f in LT.FEATURES} | {'scenario_realized': 'neutre', 'reality_tension': 0.5}
    gap = dict(full, sup_composite=None)
    inconclusive = dict(full, scenario_realized='inconclusive')
    X, y, t, skipped = LT.rows_to_samples([full, gap, inconclusive])
    assert len(X) == 1 and skipped == 2                                         # avant : `or 0.5`


# ── Scénarios ────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_the_scenario_prompt_says_which_domain_is_not_measured(monkeypatch):
    from Flask.oracle import scenario_generator as SG
    fusion = {'tension_score': 0.6, 'confidence': 0.5, 'ds_bel_tension': 0.2, 'ds_pl_tension': 0.7,
              'domain_scores': {'economic': 0.6, 'supply': None}, 'timestamp': '2026-11-01T08:45:00'}
    regime = {'label': 'Régime', 'status': 'measured', 'z': 0.6}
    snap = {'economic': {'coverage': 0.35, 'components': {'regime': regime}}}
    prompt = SG._build_user_prompt(fusion, '', snap)
    assert 'Approvisionnement' in prompt and 'non mesuré' in prompt               # avant : 0.50 par défaut
    assert 'Régime +0.6σ' in prompt


# ── OMEGA : fiabilité de l'Oracle ────────────────────────────────────────────────────────────────────────────────────

def test_omega_does_not_invent_a_reliability_for_oracle_events():
    from Flask.lib import omega_graph as G
    assert G.oracle_reliability_of({'domain_precision': {}}) is None             # avant : 0,5
    assert G.oracle_reliability_of(None) is None
    assert G.oracle_reliability_of({'domain_precision': {'economic': 0.8, 'supply': 0.6}}) == pytest.approx(0.7)


# ── Formes relevées sur le serveur (01/11/2026, après le déploiement de #179) ─────────────────────────────────────────

def test_energy_and_ports_are_read_in_the_shape_their_writers_publish():
    store = {'energy:esi:all': {'FR': {'score': 40.0, 'level': 'MODERATE'}, 'JP': {'score': 70.0}},
             'port:occupancy:all': {'ports': {}, 'activity_index': {'global_index': 62.5, 'regional': {}}}}
    out = C.collect(None, read=catalog.store_reader(store))
    assert out['economic']['components']['energy']['raw'] == 55.0              # avant : absent (champ esi_score)
    assert out['supply']['components']['ports']['raw'] == 62.5                  # avant : absent (champ value)


def test_a_source_written_every_four_hours_learns_between_two_writes():
    rc = BookRedis()
    rc.h['regime'] = json.dumps({'mean': 30.0, 'var': 4.0, 'n': 30})
    key = 'economic:market_regime:signals'
    C.collect(rc, persist=True, read=catalog.store_reader({key: {'composite_score': 29.4}}, ages={key: 3 * 3600}))
    assert json.loads(rc.h['regime'])['n'] == 31                                # avant : « reportée », jamais apprise
    C.collect(rc, persist=True, read=catalog.store_reader({key: {'composite_score': 29.4}}, ages={key: 12 * 3600}))
    assert json.loads(rc.h['regime'])['n'] == 31                                # au-delà de sa cadence : n'apprend rien
