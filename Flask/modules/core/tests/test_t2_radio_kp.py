"""T2 (dernier tour de l'audit du site, 21/12/2026) : référence des anomalies radio et lecture du Kp.

Défauts mesurés sur le serveur le 21/12/2026 (24 h de `sdr_fft_activity`, `oracle_signals.db`) :
- la « référence » d'une fréquence était la moyenne des 10 dernières lignes, toutes stations confondues, donc d'autres
  stations que celles du scan (tirage aléatoire), sur des récepteurs dont les puissances diffèrent de 20 dB ; comparée
  à son propre passé, chaque station ne confirmait que 65 anomalies sur 317 ;
- le Kp n'était jamais lu (le champ `kp` de NOAA est un texte, « 1M ») : 0 publié dans les 93 signaux de météo spatiale
  enregistrés depuis juin 2026 ; F10.7 et probabilités SEP lus sur la ligne la plus ancienne de fichiers triés du plus
  récent au plus ancien.

Doublures : base SQLite temporaire, scan et Redis remplacés, réponses NOAA de la forme reçue le 21/12/2026. Elles
prouvent la logique, pas les données réelles. Contrôle réel après déploiement : `/api/v1/sdr/space-weather` (Kp non
nul, `kp_time`, `f107_time` du jour) et `/api/v1/sdr/fft/anomalies` (`reference: station`, `n_ref_stations`).
"""

import json
import sqlite3
import urllib.request
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from Flask.tasks import sdr_tasks

FREQ = 8992.0


@pytest.fixture
def sdr_db(monkeypatch, tmp_path):
    path = str(tmp_path / 'sdr.db')
    conn = sqlite3.connect(path)
    conn.execute("""CREATE TABLE sdr_fft_activity (
        id INTEGER PRIMARY KEY AUTOINCREMENT, frequency_khz REAL NOT NULL, scan_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        signal_count INTEGER, avg_power_db REAL, max_power_db REAL, activity_level TEXT, is_anomaly BOOLEAN DEFAULT 0,
        notes TEXT, source TEXT, data_state TEXT, snr_db REAL, noise_floor_db REAL)""")
    conn.commit()
    conn.close()
    monkeypatch.setattr(sdr_tasks, '_get_sdr_db_path', lambda: path)
    return path


def _history(path, rows):
    """rows : (minutes avant maintenant, station, comptage, puissance)."""
    now = datetime.utcnow()
    conn = sqlite3.connect(path)
    for minutes, station, count, power in sorted(rows, key=lambda r: -r[0]):
        conn.execute("INSERT INTO sdr_fft_activity (frequency_khz, scan_time, signal_count, avg_power_db, source, "
                     "data_state) VALUES (?, ?, ?, ?, ?, 'real')",
                     (FREQ, (now - timedelta(minutes=minutes)).strftime('%Y-%m-%d %H:%M:%S'), count, power, station))
    conn.commit()
    conn.close()


# Près du pôle (89,9° N), la zone solaire ne change pas au fil d'une journée (nuit ou jour polaire, selon la saison) :
# les tests de la référence par station n'y dépendent pas de l'heure du lancement
POLAR = (89.9, 10.0)


def _reading(name, count, power, lat=POLAR[0], lon=POLAR[1]):
    return {'name': name, 'lat': lat, 'lon': lon, 'zone': None, 'skip_km': None, 'signal_count': count,
            'avg_power_db': power, 'max_power_db': power, 'snr_db': None}


@pytest.fixture
def scan(monkeypatch, sdr_db):
    """Lance `fft_spectrum_scan` sur un scan donné ; rend les anomalies passées à la publication."""
    from Flask.sdr.services import fft_activity_service as fas
    from Flask.tasks import task_utils

    class _Svc:
        def get_frequency_list(self):
            return [{'khz': FREQ, 'name': 'NATO HF', 'category': 'military'}]

        def _save_monitoring_stats(self, elapsed):
            pass

    published = []
    monkeypatch.setattr(fas, 'FFTActivityService', _Svc)
    monkeypatch.setattr(task_utils, 'redis_conn', lambda: None)
    monkeypatch.setattr(sdr_tasks, 'redis_set', lambda *a, **k: None)
    monkeypatch.setattr(sdr_tasks, 'redis_get', lambda *a, **k: None)
    monkeypatch.setattr(sdr_tasks, '_get_calibration_from_redis', lambda: {})
    monkeypatch.setattr(sdr_tasks, '_get_space_weather_from_redis', lambda: {})   # Kp et Hp60 absents
    monkeypatch.setattr(sdr_tasks, '_publish_radio_events', lambda anomalies: published.extend(anomalies) or 0)

    def run(readings):
        monkeypatch.setattr(sdr_tasks, '_get_stations_with_geo',
                            lambda: [{'name': r['name'], 'lat': r['lat'], 'lon': r['lon']} for r in readings])
        monkeypatch.setattr(sdr_tasks, '_scan_all_stations_raw', lambda *a, **k: {FREQ: readings})
        published.clear()
        assert sdr_tasks.fft_spectrum_scan().get('success') is True
        return list(published)
    return run


def test_a_change_of_stations_is_not_a_radio_anomaly(scan, sdr_db):
    # Deux récepteurs à −60 dB (A, B), deux à −45 dB (C, D), activité stable pour chacun. Le scan précédent n'a lu que
    # A et B ; ce scan ne lit que C et D, à leur niveau habituel.
    hist = []
    for i in range(6):
        hist += [(600 - 60 * i, 'C', 1, -45.0), (590 - 60 * i, 'D', 1, -45.0)]
    for i in range(6):
        hist += [(60 - 5 * i, 'A', 1, -60.0), (58 - 5 * i, 'B', 1, -60.0)]
    _history(sdr_db, hist)
    anomalies = scan([_reading('C', 1, -45.0), _reading('D', 1, -45.0)])
    # Avant : référence = les 10 dernières lignes (A et B, −60 dB), écart +15 dB → anomalie « majeure »
    assert anomalies == []


def test_a_real_surge_on_the_same_stations_is_still_detected(scan, sdr_db):
    # Non-régression : la même station voit 4 fois plus d'émissions que d'habitude → anomalie majeure
    _history(sdr_db, [(600 - 60 * i, s, 1, -50.0) for i in range(6) for s in ('C', 'D')])
    [a] = scan([_reading('C', 4, -50.0), _reading('D', 4, -50.0)])
    assert a['level'] == 'major' and a['count_ratio'] == 4.0 and a['power_delta'] == 0.0
    assert a['n_ref_stations'] == 2 and a['reference'] == 'station'


def test_without_a_geomagnetic_index_the_spatial_rule_is_the_strict_one(scan, sdr_db):
    # Deux stations de la même région (longitudes européennes) ; Kp et Hp60 absents
    _history(sdr_db, [(600 - 60 * i, s, 1, -50.0) for i in range(6) for s in ('C', 'D')])
    [a] = scan([_reading('C', 4, -50.0, 89.9, 2.3), _reading('D', 4, -50.0, 89.9, 8.7)])
    # Avant : Kp absent lu 0 (« calme ») → une région suffit → confirmée ; maintenant exigence stricte (2 régions)
    assert a['spatial_confirmed'] is False
    assert 'absent' in a['spatial_rule']


def test_a_station_without_its_own_history_gives_no_count_ratio(scan, sdr_db):
    # Référence sans aucun signal : rapport indéfini (None), jamais « ×0.0 » ; l'écart de puissance décide seul
    _history(sdr_db, [(600 - 60 * i, s, 0, -50.0) for i in range(6) for s in ('C', 'D')])
    [a] = scan([_reading('C', 3, -36.0), _reading('D', 3, -37.0)])
    assert a['count_ratio'] is None and a['power_delta'] == 13.5 and a['level'] == 'major'


def test_the_reference_of_a_station_is_taken_in_its_current_solar_zone(scan, sdr_db):
    # Deux stations sur l'équateur, à minuit solaire maintenant (heure solaire = UTC + longitude / 15 dans le modèle
    # du SDR). La nuit, elles comptent 4 émissions ; le jour, 1. Leurs dernières lectures sont surtout de jour.
    now = datetime.utcnow()
    lon = -15.0 * (now.hour + now.minute / 60.0)
    lon = (lon + 180.0) % 360.0 - 180.0
    hist = []
    for s in ('C', 'D'):
        hist += [(24 * 60 * k, s, 4, -50.0) for k in (1, 2, 3, 4)]                        # minuits précédents
        hist += [(24 * 60 * k + 60 * h, s, 1, -50.0) for k in (0, 1, 2) for h in (11, 12, 13)]   # midis précédents
    _history(sdr_db, hist)
    anomalies = scan([_reading('C', 4, -50.0, 0.0, lon), _reading('D', 4, -50.0, 0.0, lon + 0.5)])
    # Avant : 10 dernières lectures de la station, jour et nuit mêlés (8 de jour à 1, 2 de nuit à 4) : moyenne 1,6,
    # rapport 2,5 → anomalie « modérée » pour une activité de nuit ordinaire
    assert anomalies == []


def test_the_scan_indexes_the_activity_table(scan, sdr_db, monkeypatch):
    # La table des relevés n'avait aucun index : relue en entier pour chaque fréquence à chaque scan
    monkeypatch.setattr(sdr_tasks, '_ACTIVITY_INDEX_READY', False, raising=False)
    scan([_reading('C', 1, -50.0), _reading('D', 1, -50.0)])
    conn = sqlite3.connect(sdr_db)
    names = {r[1] for r in conn.execute("PRAGMA index_list('sdr_fft_activity')")}
    conn.close()
    assert {'idx_sdr_fft_activity_freq_time', 'idx_sdr_fft_activity_time'} <= names


class _Resp:
    def __init__(self, payload):
        self._b = json.dumps(payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return self._b


# Formes reçues de NOAA le 21/12/2026 (valeurs réduites) : Kp en texte dans `kp`, nombre dans `estimated_kp` ;
# F10.7 et probabilités SEP triés du plus récent au plus ancien
NOAA = {
    'planetary_k_index_1m.json': [
        {'time_tag': '2026-12-21T19:00:00', 'kp_index': 3, 'estimated_kp': 3.33, 'kp': '3P'},
        {'time_tag': '2026-12-21T20:30:00', 'kp_index': 2, 'estimated_kp': 2.0, 'kp': '2Z'},
        {'time_tag': '2026-12-21T22:31:00', 'kp_index': 1, 'estimated_kp': 0.67, 'kp': '1M'},
        {'time_tag': '2026-12-21T22:32:00', 'kp_index': 0, 'estimated_kp': 0.33, 'kp': '0P'},
    ],
    'f107_cm_flux.json': [
        {'time_tag': '2026-12-21T20:00:00', 'flux': 151.0},
        {'time_tag': '2026-11-10T17:00:00', 'flux': 133.0},
    ],
    'solar_probabilities.json': [
        {'date': '2026-12-21T00:00:00', '10mev_protons_1_day': 35, '10mev_protons_2_day': 10,
         '10mev_protons_3_day': 5, 'm_class_1_day': 40, 'x_class_1_day': 5, 'polar_cap_absorption': 'yellow'},
        {'date': '2026-11-22T00:00:00', '10mev_protons_1_day': 1, '10mev_protons_2_day': 1,
         '10mev_protons_3_day': 1, 'm_class_1_day': 5, 'x_class_1_day': 1, 'polar_cap_absorption': 'green'},
    ],
}


def test_noaa_readings_are_the_latest_measured_values(monkeypatch):
    def fake_urlopen(url, timeout=None):
        for name, payload in NOAA.items():
            if url.endswith(name):
                return _Resp(payload)
        raise OSError('non servi dans ce test')
    monkeypatch.setattr(urllib.request, 'urlopen', fake_urlopen)
    sw = sdr_tasks._fetch_noaa_swpc()
    # Avant : Kp absent (conversion de « 1M » en échec, puis lu 0 par la tâche), F10.7 = 133 (10/11), SEP = 1 % (22/11)
    assert sw['kp'] == 0.33 and sw['kp_max_3h'] == 2.0 and sw['kp_time'].startswith('2026-12-21T22:32')
    assert sw['f107'] == 151.0 and sw['f107_time'].startswith('2026-12-21')
    assert sw['sep_10mev_1day'] == 35 and sw['sep_date'].startswith('2026-12-21')
    # Sources non servies : absentes, jamais 0 (échelles, flux X)
    assert 'scale_R' not in sw and 'xray_flux' not in sw


def test_an_absent_kp_gives_no_space_weather_score_to_the_trade_bot():
    from Flask.modules.tradebot.signal_aggregator import SignalAggregator
    me = SimpleNamespace(_SPACE_WX_SENSITIVE=set())
    # Avant : `float(sw.get('kp') or 0)` → Kp 0 → score « calme » (10 × 0,4 = 4,0) dans la composante géopolitique
    assert SignalAggregator._geo_space_weather(me, {'space_weather': {'dst': -10.0}}, 'equity') is None
    full = {'kp': 2.0, 'dst': -10.0, 'goes_sep_active': False, 'ionospheric_state': 'normal'}
    assert SignalAggregator._geo_space_weather(me, {'space_weather': full}, 'equity') == 8.0


def test_the_published_ionospheric_states_weigh_in_the_space_weather_score():
    # Le SDR publie normal / disturbed / blackout ; la table du score lisait quiet / active / minor_storm…, que rien
    # ne publie : bonus toujours 0. Correspondance décidée par l'auteur (21/12/2026) : disturbed = minor_storm (20),
    # blackout = severe_storm (50). Kp 2 sur une classe sensible : 20 points de base.
    from Flask.modules.tradebot.signal_aggregator import SignalAggregator
    me = SimpleNamespace(_SPACE_WX_SENSITIVE={'commodity'})

    def score(state):
        sw = {'kp': 2.0, 'dst': -10.0, 'goes_sep_active': False, 'ionospheric_state': state}
        return SignalAggregator._geo_space_weather(me, {'space_weather': sw}, 'commodity')
    # Avant : 20, 20, 20
    assert (score('normal'), score('disturbed'), score('blackout')) == (20.0, 40.0, 70.0)


def test_a_missing_storm_component_gives_no_space_weather_score():
    # Décision de l'auteur du 22/12/2026 : Dst, protons GOES ou état absents ne valent pas « pas de tempête »
    from Flask.modules.tradebot.signal_aggregator import SignalAggregator
    me = SimpleNamespace(_SPACE_WX_SENSITIVE={'commodity'})
    full = {'kp': 5.0, 'dst': -10.0, 'goes_sep_active': False, 'ionospheric_state': 'disturbed'}
    for missing in ('dst', 'goes_sep_active', 'ionospheric_state'):
        sw = {k: v for k, v in full.items() if k != missing}
        # Avant : 70,0 (Dst lu 0, protons lus « non », état sans bonus) au lieu d'aucun score
        assert SignalAggregator._geo_space_weather(me, {'space_weather': sw}, 'commodity') is None, missing


def test_an_unpublished_g_scale_is_the_one_the_measured_kp_defines():
    from Flask.modules.tradebot.signal_aggregator import SignalAggregator
    me = SimpleNamespace(_SPACE_WX_SENSITIVE={'commodity'})
    sw = {'kp': 5.33, 'dst': -10.0, 'goes_sep_active': False, 'ionospheric_state': 'disturbed'}
    # Kp 5,33 → G1 (NOAA : G1 à Kp 5) : 56,6 (Kp) + 8 (G1) + 20 (état). Avant : G absent lu 0 → 76,6
    assert SignalAggregator._geo_space_weather(me, {'space_weather': sw}, 'commodity') == pytest.approx(84.6)
    sw['scale_G'] = 2            # une échelle publiée prime : 56,6 + 16 + 20
    assert SignalAggregator._geo_space_weather(me, {'space_weather': sw}, 'commodity') == pytest.approx(92.6)


def test_the_ionospheric_state_uses_measured_values_only():
    assert sdr_tasks._ionospheric_state(None, None, None, hp60=None, sep_10mev=None) == 'unknown'
    assert sdr_tasks._ionospheric_state(None, 2e-7, 0, hp60=1.33, sep_10mev=1, dst=-10.0) == 'normal'
    assert sdr_tasks._ionospheric_state(None, 2e-7, 0, hp60=5.3, sep_10mev=1) == 'disturbed'
