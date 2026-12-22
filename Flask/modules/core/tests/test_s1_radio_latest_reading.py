"""S1 de l'audit du site en ligne (21/12/2026), décision de l'auteur : une anomalie radio porte la valeur de son dernier
relevé, comme son libellé et son niveau.

Constat sur /oracle/events : 20 anomalies radio, toutes à 0,88, dont des événements « modérée ». 0,88 = 0,80 (niveau
majeur) × 1,1 (plusieurs régions) : `upsert_event` gardait le maximum alors que le libellé et les signaux suivaient le
dernier relevé. La valeur entre dans la preuve radio d'OMEGA (`radio_evidence`) et dans la composante « événements » de
l'Oracle.

Base SQLite réelle de l'Oracle dans un dossier temporaire ; anomalies de la forme produite par fft_spectrum_scan. Contrôle
réel : /oracle/events après déploiement (valeur et niveau d'un même événement concordants).
"""

import pytest

from Flask.oracle import oracle_db


@pytest.fixture
def db(monkeypatch, tmp_path):
    monkeypatch.setattr(oracle_db, 'DB_PATH', str(tmp_path / 'oracle.db'))
    oracle_db.init_db()
    yield
    oracle_db.get_connection().close()


def _anomaly(level, confidence, ratio):
    return {'category': 'aviation', 'name': 'Aviation HF', 'freq_khz': 8890.0, 'level': level,
            'confidence': confidence, 'signal_count': 3, 'count_ratio': ratio, 'power_delta': 0.1,
            'n_stations': 6, 'station': 'Kempton Park',
            'triangulation': {'region': 'Océan Indien', 'lat': -30.79, 'lon': 40.75, 'confidence_km': 6838.0,
                              'n_stations': 5, 'dominant_zone': 'night', 'method': 'spherical_cross_zone_constrained'}}


def _events():
    conn = oracle_db.get_connection()
    rows = conn.execute('SELECT confidence, label, signals FROM events').fetchall()
    conn.close()
    return rows


def test_a_radio_event_carries_the_value_of_its_latest_reading(db):
    from Flask.tasks import sdr_tasks
    sdr_tasks._publish_radio_events([_anomaly('major', 0.88, 5.0)])
    sdr_tasks._publish_radio_events([_anomaly('moderate', 0.715, 2.5)])
    rows = _events()
    assert len(rows) == 1                                        # même catégorie, même zone : un événement
    conf, label, signals = rows[0]
    # Avant : 0,88 (le maximum) sous un libellé et un niveau « modérée »
    assert conf == 0.715 and 'modérée' in label and 'level:moderate' in signals


def test_other_events_keep_their_rule(db):
    # Les autres appels (histoires d'articles, autres capteurs) gardent le maximum, inchangé
    first, _ = oracle_db.upsert_event('sep_proton_alert', 'Global', 'SEP', 0.9, [], 'ponctuel', refresh_label=True)
    oracle_db.upsert_event('sep_proton_alert', 'Global', 'SEP', 0.4, [], 'ponctuel', refresh_label=True)
    assert _events()[0][0] == 0.9
