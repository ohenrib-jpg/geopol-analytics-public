"""Lot 8 de l'audit fonctionnel (20/12/2026) : bouées NDBC lues directement.

Défaut : le résumé océanique passait par le service local Open-WX, qui listait 1 945 bouées sans en lire aucune fiche
(A18). Lignes réelles de `latest_obs.txt` relevées le 20/12/2026 ; la session HTTP est une doublure. Contrôle sur le
serveur : commande L8 (`env:ocean:summary`, `env:ocean:status`).
"""

from datetime import datetime, timezone

from Flask.modules.satellite.connectors import ndbc

REAL = """#STN       LAT      LON  YYYY MM DD hh mm WDIR WSPD   GST WVHT  DPD APD MWD   PRES  PTDY  ATMP  WTMP  DEWP  VIS   TIDE
#text      deg      deg   yr mo day hr mn degT  m/s   m/s   m   sec sec degT   hPa   hPa  degC  degC  degC  nmi     ft
22101    37.24   126.02  2026 12 20 18 00  20   5.0    MM  0.5   0   MM  MM     MM    MM   2.0  11.3    MM   MM     MM
46059    38.067 -129.895 2026 12 20 18 20 300  16.0  19.0  6.7  11  9.0 296 1010.0    MM    MM  15.3    MM   MM     MM
41001    34.70   -72.30  2026 12 12 06 00  MM    MM    MM   MM  MM  MM  MM     MM    MM    MM   MM    MM   MM     MM
"""
NOW = datetime(2026, 12, 20, 19, 0, tzinfo=timezone.utc)


def test_the_latest_observations_file_gives_dated_values_and_missing_ones_stay_absent():
    st = ndbc.parse_latest_obs(REAL)
    assert [s['id'] for s in st] == ['22101', '46059', '41001']
    assert st[1]['observed_at'] == datetime(2026, 12, 20, 18, 20, tzinfo=timezone.utc)
    assert st[1]['values'] == {'WTMP': 15.3, 'WVHT': 6.7, 'WSPD': 16.0, 'ATMP': None, 'PRES': 1010.0}


def test_the_summary_keeps_recent_observations_and_flags_high_waves():
    s = ndbc.summarize(ndbc.parse_latest_obs(REAL), now=NOW)
    assert s['buoys_count'] == 3 and s['sampled'] == 2          # la bouée du 12/12 n'entre pas
    assert s['stats'] == {'avg_sst_c': 13.3, 'sst_count': 2, 'max_wave_height_m': 6.7, 'avg_wave_height_m': 3.6,
                          'max_wind_ms': 16.0}
    assert [(e['buoy_id'], e['alert']) for e in s['extremes']] == [('46059', 'high_waves')]
    assert s['observed_until'] == '2026-12-20T18:20:00+00:00'


def test_a_failing_ndbc_says_so():
    class S:
        def get(self, *a, **k):
            return type('R', (), {'status_code': 503, 'text': ''})()
    assert ndbc.fetch_ocean_summary(session=S()) == {'error': 'NDBC HTTP 503'}
    old = ndbc.summarize(ndbc.parse_latest_obs(REAL), now=datetime(2026, 12, 25, tzinfo=timezone.utc))
    assert 'error' in old and 'readings' not in old
