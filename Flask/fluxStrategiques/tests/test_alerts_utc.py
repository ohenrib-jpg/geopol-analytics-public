"""
Horodatage des alertes des flux stratégiques (relevé du 25/10/2026, `/flux-strategiques/api/alerts?hours=168`).

L'alerte 838 « créée le 25 Oct 2026 20:28:28 GMT » ; la trace `flux:alerts:last_run` du même cycle, écrite 29 secondes plus tard
par Python en UTC : `19:28:57Z`. En PostgreSQL la colonne est `TIMESTAMP DEFAULT NOW()` : l'heure locale du serveur (Paris), sans
fuseau ; Flask sérialise un datetime naïf avec le suffixe « GMT ». L'âge affiché était faux de 1 h (hiver) ou 2 h (été), et
`get_alerts(hours=24)` comparait cette heure locale à `utcnow()`.

Les doublures (fausse connexion) prouvent la logique, pas le fuseau de la base du serveur : voir la commande de contrôle du PR.
"""
import time
from datetime import datetime, timedelta

import pytest

from Flask.fluxStrategiques import alerts_integration as ai
from Flask.fluxStrategiques.alerts_generator import FluxAlertsGenerator


@pytest.fixture(autouse=True)
def far_from_utc(monkeypatch):
    """Serveur à l'heure d'Auckland (UTC+12/13) : toute confusion local/UTC fait un écart d'au moins 12 h."""
    monkeypatch.setenv('TZ', 'Pacific/Auckland')
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


class Cur:
    def __init__(self, rows=None):
        self.statements, self.rows, self.lastrowid, self.rowcount = [], rows or [], 7, 1

    def execute(self, sql, params=None):
        self.statements.append((' '.join(sql.split()), list(params or [])))

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return [0]


class Conn:
    def __init__(self, rows=None):
        self.cur = Cur(rows)

    def cursor(self):
        return self.cur

    def commit(self):
        pass

    def close(self):
        pass


def service(conn):
    svc = ai.FluxStrategiquesAlertsService.__new__(ai.FluxStrategiquesAlertsService)
    svc.get_db_connection = lambda: conn
    return svc


def near_utc_now(text, seconds=5):
    return abs((datetime.utcnow() - datetime.strptime(text[:19].replace('T', ' '), '%Y-%m-%d %H:%M:%S')).total_seconds()) < seconds


def test_a_published_alert_carries_an_explicit_utc_creation_time():
    """Avant : aucune heure dans l'INSERT ; `NOW()` de PostgreSQL = heure locale du serveur."""
    conn = Conn()
    assert service(conn).publish_alert(title='t', material_code='LITHIUM', severity='high') == 7
    sql, params = conn.cur.statements[0]
    assert 'created_at' in sql
    stamp = [p for p in params if isinstance(p, str) and p[:2] == '20' and len(p) == 19]
    assert len(stamp) == 1 and near_utc_now(stamp[0])


def test_an_acknowledgement_carries_an_explicit_utc_time():
    conn = Conn()
    service(conn).acknowledge_alert(3)
    sql, params = conn.cur.statements[0]
    assert 'CURRENT_TIMESTAMP' not in sql and near_utc_now(params[1])


def row(created):
    return (1, 'LITHIUM', 'titre', 'desc', 'high', 'supply_chain', 'RSS_INTERNAL', 'EU27', 61.4, None, created, False)


def test_alert_times_are_published_as_utc_iso_whatever_the_database_returns():
    pg = datetime(2026, 10, 25, 19, 28, 28)                      # psycopg2 : datetime naïf (UTC après correction)
    sqlite = '2026-10-25 19:28:28'                               # SQLite : texte
    out = service(Conn([row(pg), row(sqlite)])).get_alerts(hours=24)
    assert [a['created_at'] for a in out] == ['2026-10-25T19:28:28Z', '2026-10-25T19:28:28Z']     # avant : « GMT » posé sur l'heure locale


def test_an_absent_creation_time_stays_absent():
    assert service(Conn([row(None)])).get_alerts(hours=24)[0]['created_at'] is None


def test_the_duplicate_window_is_measured_in_utc():
    """Avant : `datetime.now()` (heure locale) comparé à des heures de création maintenant en UTC."""
    conn = Conn()
    gen = FluxAlertsGenerator.__new__(FluxAlertsGenerator)
    gen._alerts_service = type('S', (), {'get_db_connection': staticmethod(lambda: conn)})()
    gen._is_duplicate('LITHIUM', 'titre')
    cutoff = conn.cur.statements[0][1][-1]
    expected = datetime.utcnow() - timedelta(hours=12)
    assert abs((expected - datetime.strptime(cutoff, '%Y-%m-%d %H:%M:%S')).total_seconds()) < 5


def test_the_process_really_runs_far_from_utc():
    """Garde du test lui-même : sans fuseau lointain, les autres échecs ne prouveraient rien."""
    assert abs((datetime.now() - datetime.utcnow()).total_seconds()) > 11 * 3600
