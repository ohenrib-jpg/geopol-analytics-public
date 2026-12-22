"""Indicateurs « France » de la Banque mondiale : valeurs mesurées et datées, jamais inventées (audit fonctionnel, lot 5).

Journal du serveur (A18) : « Erreur WorldBank pour France: 0 », 638 fois en 30 jours. Le connecteur rend
{'data': [...]} ; la route le lisait comme une liste (`gdp_data[0]` → KeyError 0), puis publiait des valeurs inventées
(croissance 1,0, chômage 7,5, inflation 2,5, taux 4,0) avec `success: True` (règles 1, 5 et 6 de REGLES_DU_PROJET.md).

Doublure : un connecteur qui rend le format réel de `WorldBankConnector.get_indicator`
(Flask/modules/geopolitical/connectors/world_bank.py). Elle prouve la lecture, pas les données de la Banque mondiale ;
contrôle sur le serveur : `curl -s localhost:5000/api/economic/indicators/france` (selon le port de gunicorn).
"""
from flask import Flask

from Flask.modules.economic.routes_indicators import create_indicators_blueprint

INVENTED = (1.0, 7.5, 2.5, 4.0)


class _Ctx:
    def __init__(self, connector):
        self.world_bank_connector = connector


class _Connector:
    def __init__(self, series):
        self.series = series

    def get_indicator(self, country, code):
        rows = self.series.get(code)
        if isinstance(rows, Exception):
            raise rows
        return None if rows is None else {'data': rows, 'success': True}


def _get(connector):
    app = Flask(__name__)
    app.register_blueprint(create_indicators_blueprint(_Ctx(connector)))
    return app.test_client().get('/api/economic/indicators/france')


def test_values_are_the_latest_measured_ones_with_their_year():
    r = _get(_Connector({
        'NY.GDP.MKTP.KD.ZG': [{'value': 0.9, 'date': '2023'}, {'value': 1.1, 'date': '2024'}, {'value': None, 'date': '2025'}],
        'SL.UEM.TOTL.ZS': [{'value': 7.3, 'date': '2024'}],
        'FP.CPI.TOTL.ZG': None,                                   # série absente à la Banque mondiale
    }))
    body = r.get_json()
    assert r.status_code == 200 and body['success'] is True
    assert body['indicators'] == {'gdp_growth': 1.1, 'unemployment': 7.3}
    assert body['years'] == {'gdp_growth': '2024', 'unemployment': '2024'}
    assert body['missing'] == ['inflation']
    assert 'interest_rate' not in body['indicators']               # jamais mesuré : absent


def test_nothing_measured_is_an_explicit_failure_without_invented_values():
    for connector in (_Connector({}), _Connector({code: RuntimeError('délai') for code in
                                                 ('NY.GDP.MKTP.KD.ZG', 'SL.UEM.TOTL.ZS', 'FP.CPI.TOTL.ZG')})):
        r = _get(connector)
        body = r.get_json()
        assert r.status_code == 502 and body['success'] is False
        assert body['indicators'] == {}
        assert not any(v in INVENTED for v in body['indicators'].values())
        assert 'error' in body
