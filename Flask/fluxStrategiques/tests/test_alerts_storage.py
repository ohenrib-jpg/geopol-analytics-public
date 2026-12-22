"""Alertes stratégiques : une seule base, celle que lit le site (correctif du 10 octobre 2026).

Constats sur le serveur : DATABASE_BACKEND=postgresql ; la table flux_strategiques_alerts de PostgreSQL a une colonne
`acknowledged` BOOLEAN ; aucune alerte « DS_Agent » n'y figurait. Le démon écrivait dans SQLite, au chemin
« ../instance/geopol.db » résolu depuis le dossier courant (« unable to open database file » sous systemd). Côté site,
« acknowledged = 0 » et « SET acknowledged = 1 » échouaient en PostgreSQL (boolean contre integer).

Les tests marqués `pg` tournent sur un vrai PostgreSQL quand TEST_DATABASE_URL est défini (base jetable) ; sinon ils sont sautés.
"""

import importlib.util
import os
import sqlite3
import time
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[3]
PG_URL = os.environ.get('TEST_DATABASE_URL', '')
pg = pytest.mark.skipif(not PG_URL, reason='TEST_DATABASE_URL non défini (PostgreSQL de test)')


def load_dispatcher():
    spec = importlib.util.spec_from_file_location('ds_agent_alert_dispatcher', ROOT / 'DS_Agent' / 'alert_dispatcher.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ad = load_dispatcher()


def make_alert(title='Accélération soudaine des anomalies thermiques', ts=None):
    return SimpleNamespace(level='WARNING', category='acceleration', title=title,
                           description='Les détections thermiques ont doublé en 24 h au Soudan.',
                           sources=['omega', 'indicators'], evidence={'thermal_total': 8420},
                           timestamp=ts if ts is not None else time.time(),
                           metadata={'risk_score': 0.72, 'topics': ['sudan'], 'confidence': 0.8})


# ── Où écrire ────────────────────────────────────────────────────────────────────────────────────────────────────

def test_a_relative_sqlite_path_is_relative_to_ds_agent_not_to_the_working_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)                                      # systemd peut lancer le démon depuis n'importe où
    assert ad.resolve_sqlite_path('../instance/geopol.db') == (ROOT / 'instance' / 'geopol.db').resolve()
    assert ad.resolve_sqlite_path(None) == (ROOT / 'instance' / 'geopol.db').resolve()
    assert ad.resolve_sqlite_path(str(tmp_path / 'x.db')) == tmp_path / 'x.db'


def test_the_dispatcher_follows_the_site_backend(monkeypatch):
    monkeypatch.setenv('DATABASE_BACKEND', 'postgresql')
    monkeypatch.setenv('DATABASE_URL', 'postgresql://u@h/db')
    assert ad.site_database_url() == 'postgresql://u@h/db'
    monkeypatch.setenv('DATABASE_BACKEND', 'sqlite')
    assert ad.site_database_url() is None


# ── SQLite (installation sans PostgreSQL) ────────────────────────────────────────────────────────────────────────

def sqlite_rows(path):
    con = sqlite3.connect(path)
    try:
        return con.execute('SELECT source, title, created_at, acknowledged FROM flux_strategiques_alerts ORDER BY id').fetchall()
    finally:
        con.close()


def test_sqlite_mode_writes_once_per_title_and_12_hours(tmp_path):
    db = tmp_path / 'geopol.db'
    d = ad.AlertDispatcher(db_path=str(db), database_url='')
    assert d.backend == 'sqlite' and d._db_ok
    now = time.time()
    assert d.dispatch(make_alert(ts=now)) and d.dispatch(make_alert(ts=now + 600))       # 10 min plus tard : doublon
    d.dispatch(make_alert(title='Combinaison inattendue: SDR + thermal + zone obscure', ts=now + 600))
    d.dispatch(make_alert(ts=now + 13 * 3600))                                            # 13 h plus tard : republiée
    rows = sqlite_rows(db)
    assert [r[1][:12] for r in rows] == ['Accélération', 'Combinaison ', 'Accélération']
    assert all(r[0] == 'DS_Agent' for r in rows) and all(r[3] in (0, None) for r in rows)
    assert len(rows[0][2]) == 19 and rows[0][2][10] == ' '                                 # format de CURRENT_TIMESTAMP


def test_site_side_queries_work_on_sqlite(tmp_path):
    from Flask.fluxStrategiques.alerts_integration import FluxStrategiquesAlertsService
    db = tmp_path / 'geopol.db'
    ad.AlertDispatcher(db_path=str(db), database_url='').dispatch(make_alert())
    svc = FluxStrategiquesAlertsService(db_path=str(db))
    assert svc.acknowledge_alert(1)
    assert sqlite_rows(db)[0][3] == 1


# ── PostgreSQL réel ──────────────────────────────────────────────────────────────────────────────────────────────

class PgManager:
    """Le gestionnaire du site, réduit à get_connection (PgConnection : ? → %s), sans recréer tout le schéma."""

    def get_connection(self):
        import psycopg2
        from Flask.database_pg import PgConnection
        return PgConnection(psycopg2.connect(PG_URL))


@pytest.fixture
def pg_clean():
    import psycopg2
    con = psycopg2.connect(PG_URL)
    with con, con.cursor() as cur:
        cur.execute('DROP TABLE IF EXISTS flux_strategiques_alerts')
    con.close()
    yield
    con = psycopg2.connect(PG_URL)
    with con, con.cursor() as cur:
        cur.execute('DROP TABLE IF EXISTS flux_strategiques_alerts')
    con.close()


@pg
def test_postgresql_mode_writes_where_the_site_reads(pg_clean):
    d = ad.AlertDispatcher(database_url=PG_URL)
    assert d.backend == 'postgresql' and d._db_ok                 # table créée au schéma du site si absente
    now = time.time()
    d.dispatch(make_alert(ts=now))
    d.dispatch(make_alert(ts=now + 600))                         # doublon dans les 12 h : ignoré
    con = PgManager().get_connection()
    rows = con.execute('SELECT source, title, created_at, acknowledged FROM flux_strategiques_alerts').fetchall()
    con.close()
    assert len(rows) == 1 and rows[0][0] == 'DS_Agent' and isinstance(rows[0][2], datetime) and rows[0][3] is False


@pg
def test_omega_collector_counts_unacknowledged_alerts_on_postgresql(pg_clean):
    from Flask.lib.omega_collector import OmegaCollector
    ad.AlertDispatcher(database_url=PG_URL).dispatch(make_alert(ts=(datetime.utcnow() - timedelta(hours=1)).timestamp()))
    collector = OmegaCollector.__new__(OmegaCollector)
    collector._get_ctx = lambda: SimpleNamespace(economic_db_manager=PgManager())
    assert collector._collect_flux_alerts() == {'flux_alerts': 1}   # échouait (boolean = integer) et retombait sur SQLite


@pg
def test_acknowledging_an_alert_works_on_postgresql(pg_clean):
    from Flask.fluxStrategiques.alerts_integration import FluxStrategiquesAlertsService
    ad.AlertDispatcher(database_url=PG_URL).dispatch(make_alert())
    svc = FluxStrategiquesAlertsService(db_manager=PgManager())
    assert svc.acknowledge_alert(1)                              # échouait : column is of type boolean
    con = PgManager().get_connection()
    assert con.execute('SELECT acknowledged FROM flux_strategiques_alerts WHERE id = 1').fetchone()[0] is True
    con.close()
