"""
Données océaniques NDBC (Quant-Lab, Eau et climat) : la page restait sur « En attente du cache NDBC » (17/10/2026).

Doublures du micro-service Open-WX-API : elles prouvent la logique (valeurs NDBC en texte, service arrêté), pas le
format réel du service ; le contrôle sur le serveur est dans la PR.
"""

from Flask.modules.satellite.connectors.open_wx import OpenWxConnector


def _connector(responses):
    c = OpenWxConnector()
    c._get = lambda path, params=None, timeout=None: responses.get(path)
    return c


def test_ndbc_values_sent_as_text_are_read_and_missing_ones_stay_absent(monkeypatch):
    monkeypatch.setattr('time.sleep', lambda s: None)
    c = _connector({
        '/api/noaa_weather/ndbc/stations': {'stations': [{'id': '41001', 'name': 'East Hatteras', 'lat': 34.7,
                                                          'lon': -72.7}]},
        '/api/noaa_weather/ndbc/stations/41001': {'latest': {'WTMP': '24.1', 'WVHT': '4.6', 'WSPD': 'MM'}},
    })
    summary = c.fetch_ocean_summary()
    assert summary['readings_count'] == 2                    # « MM » = manquante, jamais 0
    assert summary['stats']['avg_sst_c'] == 24.1 and summary['stats']['max_wave_height_m'] == 4.6
    assert summary['extremes'][0]['alert'] == 'high_waves'


def test_a_stopped_service_is_a_stated_failure_not_an_empty_summary():
    summary = _connector({}).fetch_ocean_summary()
    assert 'error' in summary and 'indisponible' in summary['error']
    assert not summary.get('readings_count')
