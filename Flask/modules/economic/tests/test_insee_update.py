"""
Mise à jour « INSEE » (tâche update_insee_data, wrapper Flask/insee_scraper.py), audit fonctionnel du 17/12/2026, B1.3.

Le relevé A15 du 16/12/2026 : 2 passages sur 2 en échec, « EurostatHybridConnector.__init__() missing 2 required
positional arguments ». La tâche construisait le wrapper, qui construisait le connecteur Eurostat sans ses dépendances,
puis appelait une méthode absente du wrapper. Le connecteur de l'application (`app.config['eurostat_connector']`) est
désormais utilisé, comme par `update_eurostat_data`.

Doublures : un faux connecteur et une application Flask minimale prouvent la logique, pas les données réelles. Contrôle
sur le serveur après déploiement : la prochaine exécution de 19:00 dans le journal (`update_insee_data` … succeeded),
ou la commande A15 (partie 1).
"""

import pytest
from flask import Flask

import Flask.tasks.scheduled_tasks as st
from Flask.insee_scraper import INSEEScraper, INSEEAPIWrapperMigrated


class FakeConnector:
    def __init__(self, indicators):
        self.indicators = indicators
        self.calls = []

    def _result(self, ids):
        res = {i: self.indicators.get(i, {'success': False, 'error': 'absent'}) for i in ids}
        ok = sum(1 for r in res.values() if r.get('success'))
        return {'success': ok > 0, 'indicators': res,
                'summary': {'total': len(ids), 'successful': ok, 'failed': len(ids) - ok}}

    def get_all_indicators(self):
        self.calls.append('all')
        return self._result(['gdp', 'inflation', 'unemployment', 'gini', 'debt'])

    def get_multiple_indicators(self, ids):
        self.calls.append(tuple(ids))
        return self._result(ids)


def _indicator(name, change=None):
    d = {'success': True, 'indicator_name': name, 'value': 2.1, 'unit': '%', 'period': '2026-Q3',
         'source': 'Eurostat', 'reliability': 'official'}
    if change is not None:
        d['change_percent'] = change
    return d


@pytest.fixture
def app_with(monkeypatch):
    def make(connector):
        app = Flask('insee_test')
        if connector is not None:
            app.config['eurostat_connector'] = connector
        monkeypatch.setattr(st, '_get_app', lambda: app)
        monkeypatch.setattr(st, 'redis_conn', lambda: None)       # verrou anti-doublon sans Redis
        return app
    return make


def test_the_task_uses_the_application_connector_and_counts_the_indicators_obtained(app_with):
    conn = FakeConnector({'gdp': _indicator('PIB'), 'inflation': _indicator('IPCH'), 'unemployment': _indicator('Chômage')})
    app_with(conn)
    out = st.update_insee_data()
    assert conn.calls == ['all']
    assert out['success'] is True
    assert out['indicators'] == 3 and out['failed'] == 2 and out['requested'] == 5


def test_no_indicator_obtained_is_a_failure(app_with):
    app_with(FakeConnector({}))
    out = st.update_insee_data()
    assert out == {'success': False, 'error': 'aucun indicateur obtenu', 'requested': 5}


def test_without_a_connector_the_task_says_so(app_with):
    app_with(None)
    assert st.update_insee_data() == {'success': False, 'error': 'no connector'}


def test_the_wrapper_uses_the_connector_it_is_given_and_keeps_an_absent_change_absent():
    conn = FakeConnector({'gdp': _indicator('PIB', change=0.4), 'inflation': _indicator('IPCH')})
    out = INSEEAPIWrapperMigrated(conn).get_indicators()
    assert out['success'] is True
    assert out['indicators']['gdp']['change_percent'] == 0.4
    assert out['indicators']['inflation']['change_percent'] is None      # jamais 0 inventé


def test_the_wrapper_reads_the_application_connector_inside_the_application():
    conn = FakeConnector({'gdp': _indicator('PIB')})
    app = Flask('insee_ctx')
    app.config['eurostat_connector'] = conn
    with app.app_context():
        out = INSEEScraper().get_indicators()
    assert out['success'] is True and list(out['indicators']) == ['gdp']


def test_outside_the_application_the_wrapper_fails_explicitly_instead_of_raising():
    out = INSEEScraper().get_indicators()
    assert out == {'success': False, 'error': 'connecteur Eurostat indisponible', 'indicators': {}}
