"""Suite de S1 (audit du site en ligne, 21/12/2026), décision de l'auteur : les trois autres capteurs de l'Oracle (alertes
de protons SEP, ionosphère, radiations) portent, comme les anomalies radio, la valeur de leur dernier relevé.

Défaut commun : le libellé suivait le dernier relevé, la valeur gardait le maximum. Champs absents vus en chemin dans les
mêmes fonctions : probabilité SEP absente affichée « 0 % », échelles NOAA absentes affichées G0/S0/R0, valeur de repli
0,5 pour une discrimination radiation sans valeur, flux absents écrits « e=0 ».

Base SQLite réelle de l'Oracle dans un dossier temporaire ; relevés de la forme reçue par les fonctions de publication.
Contrôle réel : /oracle/events après déploiement.
"""

import json

import pytest

from Flask.oracle import oracle_db


@pytest.fixture
def db(monkeypatch, tmp_path):
    monkeypatch.setattr(oracle_db, 'DB_PATH', str(tmp_path / 'oracle.db'))
    oracle_db.init_db()
    yield


def _events():
    conn = oracle_db.get_connection()
    rows = conn.execute('SELECT type, confidence, label, signals FROM events').fetchall()
    conn.close()
    return [(r[0], r[1], r[2], json.loads(r[3])) for r in rows]


def test_a_sep_alert_carries_its_latest_reading_and_no_invented_zero(db):
    from Flask.tasks import sdr_tasks
    sdr_tasks._dispatch_sep_oracle_event({'sep_10mev_1day': 70, 'sep_10mev_2day': 50,
                                          'polar_cap_absorption': 'red', 'm_class_1day': 40}, {})
    sdr_tasks._dispatch_sep_oracle_event({'sep_10mev_1day': 35, 'polar_cap_absorption': 'yellow'}, {})
    [(etype, conf, label, signals)] = _events()
    # Avant : 0,7 (le maximum) sous un libellé à 35 %, et « 0% (J+2) », « X-flare=0% » pour des valeurs absentes
    assert etype == 'sep_proton_alert' and conf == 0.5
    assert '35%' in label and '0%' not in label and 'n.d.' in label


def test_an_ionospheric_event_carries_its_latest_reading_and_no_invented_scale(db):
    from Flask.tasks import sdr_tasks
    sdr_tasks._dispatch_iono_oracle_event('disturbed', 7.0, 150.0, {'xray_class': 'M1', 'scale_G': 3, 'scale_R': 1})
    sdr_tasks._dispatch_iono_oracle_event('disturbed', 5.0, 150.0, {'xray_class': 'C2'})
    [(etype, conf, label, signals)] = _events()
    # Avant : 0,7 (Kp 7, le maximum) sous un libellé à Kp 5, et G0/S0/R0 pour des échelles absentes
    assert etype == 'ionospheric_disturbance' and conf == 0.5
    assert 'Kp=5.0' in label and 'G?/S?/R?' in label and 'scale_R:?' in signals


def test_a_radiation_event_carries_its_latest_reading_and_no_default_value(db):
    from Flask.tasks import sdr_tasks
    sat = {'NGRM-1': {'anomaly': 'spike', 'electron_flux': 1200.0}}
    sdr_tasks._dispatch_radiation_oracle_event({'discrimination': 'localized', 'region': 'Europe', 'confidence': 0.8,
                                                'affected_sats': ['NGRM-1']}, sat)
    sdr_tasks._dispatch_radiation_oracle_event({'discrimination': 'localized', 'region': 'Europe', 'confidence': 0.5,
                                                'affected_sats': ['NGRM-1']}, sat)
    [(etype, conf, label, signals)] = _events()
    # Avant : 0,8 gardé ; flux de protons absent écrit « p=0 »
    assert etype == 'radiation_localized_anomaly' and conf == 0.5
    assert 'NGRM-1:e=1200,p=n.d.' in signals
    # Sans valeur publiée par la discrimination : pas d'événement (avant : 0,5 par défaut)
    sdr_tasks._dispatch_radiation_oracle_event({'discrimination': 'solar', 'region': 'Global'}, {})
    assert [e[0] for e in _events()] == ['radiation_localized_anomaly']
