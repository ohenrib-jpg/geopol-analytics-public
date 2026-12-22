"""Sources en échec à cause du code (lot 7 de l'audit fonctionnel, 20/12/2026 ; journal A18, § 7, B2.4).

Doublures : connecteurs et session HTTP factices. Elles prouvent la logique, pas les réponses réelles des sources ;
contrôle sur le serveur : les messages d'A18 disparaissent du journal après le déploiement (commande de contrôle du lot 7).
"""

import re

import pytest


# ── GDELT : parenthèses seulement autour d'un OU ─────────────────────────────
# A18 : « Parentheses may only be used around OR'd statements » 6 471 fois ; reproduit le 20/12/2026 sur l'API réelle
# avec « (tungsten) AND (…) ».

class _CaptureSession:
    def __init__(self):
        self.queries = []

    def get(self, url, params=None, timeout=None):
        self.queries.append((params or {}).get('query'))
        raise RuntimeError('pas de réseau dans le test')


@pytest.mark.parametrize('material', ['NEODYMIUM', 'LITHIUM', 'COBALT', 'TUNGSTEN', 'GALLIUM', 'GERMANIUM',
                                      'GRAPHITE', 'TITANIUM', 'NICKEL'])
def test_gdelt_queries_put_parentheses_only_around_or_groups(material):
    from Flask.modules.economic.connectors.gdelt import GDELTStructuredConnector
    c = GDELTStructuredConnector()
    c.session = _CaptureSession()
    c.producer_tone_provider = lambda code: None
    seen = []
    c._fetch_articles = lambda query, **kw: (seen.append(query), ([], 'arrêt du test'))[1]
    c.get_geopolitical_risk(material, days=7)
    assert seen, 'aucune requête construite'
    for group in re.findall(r'\(([^()]*)\)', seen[0]):
        assert ' OR ' in group, f'groupe sans OU entre parenthèses : ({group}) dans {seen[0]!r}'


# ── OpenSanctions : non disponible, dit, jamais une liste écrite dans le code ─

class _Sanctions:
    def __init__(self, name):
        self.name = name

    def get_sdn_list(self, limit=50):
        return {'success': True, 'sdn_entries': [{'name': f'{self.name} 1', 'country': 'RU'}]}

    get_sanctions_list = get_sdn_list


class _OpenSanctionsOffline:
    """Connecteur sans clé d'API : liste de pays écrite dans le code, comme le vrai en mode hors ligne."""
    def get_sanctions_summary(self):
        return {'success': True, 'offline': True,
                'sanctioned_countries': [{'country_code': 'RU', 'country_name': 'Russia',
                                          'sanctions_regimes': ['EU', 'US']}]}


class _OpenSanctionsOnline:
    def get_sanctions_summary(self):
        return {'success': True, 'datasets': [{'name': 'us_ofac_sdn', 'entity_count': 12000}]}


@pytest.fixture
def sec(monkeypatch):
    import Flask.security_governance as sg
    for attr, name in (('ofac_connector', 'OFAC'), ('eu_sanctions_connector', 'UE'),
                       ('un_sanctions_connector', 'ONU'), ('dg_tresor_connector', 'France')):
        monkeypatch.setattr(sg, attr, _Sanctions(name))
    monkeypatch.setattr(sg, '_normalize_sanction_entry', lambda e, src: dict(e, source=src))
    return sg


def test_opensanctions_is_declared_unavailable_in_the_aggregate_not_a_call_error(sec, monkeypatch):
    # Lot 8 (20/12/2026) : OpenSanctions lit son instantané public ; sans instantané, la règle du lot 7 tient
    from Flask.security_governance import opensanctions_public as osp
    monkeypatch.setattr(osp, 'load_snapshot', lambda *a, **k: None)
    monkeypatch.setattr(sec, 'opensanctions_connector', _OpenSanctionsOnline())
    out = sec._aggregate_direct_connectors(limit=10)
    status = {s['source']: s for s in out['sources_status']}
    assert status['OpenSanctions']['status'] == 'unavailable'
    assert 'limit' not in (status['OpenSanctions']['error'] or '')          # plus l'erreur d'appel d'A18
    assert {s for s, v in status.items() if v['status'] == 'success'} == {'OFAC', 'UE', 'ONU', 'France'}
    assert all(e['source'] != 'OpenSanctions' for e in out['data'])


@pytest.mark.parametrize('connector', [_OpenSanctionsOffline(), _OpenSanctionsOnline()])
def test_the_opensanctions_fallback_publishes_no_hand_written_entries(sec, monkeypatch, connector):
    from Flask.security_governance import opensanctions_public as osp
    monkeypatch.setattr(osp, 'load_snapshot', lambda *a, **k: None)        # lot 8 : sans instantané public
    monkeypatch.setattr(sec, 'opensanctions_connector', connector)
    out = sec._fetch_opensanctions_sanctions_data(limit=10)
    assert out['status'] == 'unavailable' and out['data'] == [] and out['error'].startswith('non disponible')


# ── Comext : l'API de diffusion, avec les dimensions du jeu ──────────────────
# A18 : « Statut 404 pour ds-045409 », 30 864 fois. Essais réels des 17 et 20/12/2026 : l'adresse de diffusion de
# Comext répond (France, batteries lithium-ion, 269,6 M€ d'importations en septembre 2026) ; le déclarant EU27_2020 ne
# répond qu'avec le partenaire extra-UE. Ici, la réponse JSON-stat est une doublure.

class _ComextResp:
    def __init__(self, payload, status=200):
        self.payload, self.status_code = payload, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f'HTTP {self.status_code}')

    def json(self):
        return self.payload


def _jsonstat(points):
    periods = sorted(points)
    return {'dimension': {'time': {'category': {'index': {p: i for i, p in enumerate(periods)}}}},
            'value': {str(i): points[p] for i, p in enumerate(periods) if points[p] is not None}}


def test_comext_trade_by_product_reads_the_dissemination_api(monkeypatch):
    import Flask.eurostat.hybrid_connector as hc
    calls = []

    def fake_get(url, params=None, timeout=None):
        calls.append((url, dict(params)))
        if params['flow'] == 1:
            return _ComextResp(_jsonstat({'2026-08': 138.0, '2026-09': 269.0, '2026-10': None}))
        return _ComextResp(_jsonstat({'2026-08': 31.0, '2026-09': 45.0}))
    monkeypatch.setattr(hc.requests, 'get', fake_get)
    c = hc.EurostatHybridConnector.__new__(hc.EurostatHybridConnector)
    out = c.get_trade_by_product('850760', region='FR')
    assert out['success'] is True and out['source'] == 'Eurostat Comext'
    assert (out['imports'], out['exports'], out['trade_balance']) == (269.0, 45.0, 45.0 - 269.0)
    assert out['import_period'] == out['export_period'] == '2026-09'
    url, params = calls[0]
    assert 'comext/dissemination' in url and params['partner'] == 'WORLD' and params['reporter'] == 'FR'
    assert 'geo' not in params and 'stk_flow' not in params

    calls.clear()
    c.get_trade_by_product('850760', region='EU27_2020')
    assert calls[0][1]['partner'] == 'EXT_EU27_2020'


def test_comext_balance_needs_the_same_month_and_a_failure_says_so(monkeypatch):
    import Flask.eurostat.hybrid_connector as hc

    def different_months(url, params=None, timeout=None):
        return _ComextResp(_jsonstat({'2026-09': 10.0} if params['flow'] == 1 else {'2026-08': 4.0}))
    monkeypatch.setattr(hc.requests, 'get', different_months)
    c = hc.EurostatHybridConnector.__new__(hc.EurostatHybridConnector)
    out = c.get_trade_by_product('850760', region='FR')
    assert out['success'] is True and out['trade_balance'] is None          # deux mois différents ne se soustraient pas

    monkeypatch.setattr(hc.requests, 'get', lambda url, params=None, timeout=None: _ComextResp({}, status=500))
    out = c.get_trade_by_product('850760', region='FR')
    assert out['success'] is False and out['imports'] is None and out['exports'] is None


# ── Menaces APT : l'étiquette de source dit ce qui a servi ───────────────────
# Le bloc « RSS » importait get_db_manager, absent de Flask.database_pg : il n'a jamais tourné, mais l'étiquette
# annonçait « MITRE ATT&CK + OTX + RSS ».

def test_apt_threats_name_only_the_sources_that_were_used(monkeypatch):
    # Lot 8 (20/12/2026) : les groupes viennent du référentiel ATT&CK en cache (doublure) ; sans base de presse
    # (db_manager absent) ni clé OTX, l'étiquette ne nomme que MITRE ATT&CK.
    from flask import Flask as _Flask
    import Flask.tasks.security_tasks as sec_tasks
    from Flask.security_governance import attack_groups as ag
    stored = {ag.REDIS_KEY: {'success': True, 'source': 'MITRE ATT&CK (Enterprise ATT&CK 20.1)', 'version': '20.1',
                             'groups': [{'attack_id': 'G0007', 'name': 'APT28', 'aliases': [], 'campaigns': []}]}}
    monkeypatch.setenv('ALIENVAULT_OTX_API_KEY', '')
    monkeypatch.setattr(sec_tasks, '_get_app', lambda: _Flask('apt_test'))
    monkeypatch.setattr(sec_tasks, '_redis_get', lambda key: stored.get(key))
    monkeypatch.setattr(sec_tasks, '_redis_set', lambda key, value, ttl=None: stored.__setitem__(key, value))
    monkeypatch.setattr(sec_tasks, '_redis_conn', lambda: None, raising=False)
    import requests
    import time

    def offline(*a, **k):
        raise requests.ConnectionError('pas de réseau dans le test')
    monkeypatch.setattr(requests, 'get', offline)
    monkeypatch.setattr(time, 'sleep', lambda s: None)
    sec_tasks.refresh_apt_threats()
    out = stored['sec:threats:apt']
    assert out['source'] == 'MITRE ATT&CK (Enterprise ATT&CK 20.1)'   # ni OTX (sans clé), ni RSS, ni presse (non lue)
    assert all('RSS' not in a['source'] and 'OTX' not in a['source'] for a in out['data'])
