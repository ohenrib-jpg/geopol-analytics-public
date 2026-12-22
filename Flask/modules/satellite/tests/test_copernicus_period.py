"""
Images Copernicus datées (audit satellite de décembre 2026, feuille de route 3.1 ; S22, § 30 de l'audit).

Constat sur l'ancien code (`11947c5`) : les tuiles Sentinel-2 étaient demandées sans `TIME` ni `MAXCC`. Copernicus rend
alors « la dernière image valide » (documentation WMS de CDSE, relue le 09/12/2026), sans date : le panneau montrait une
image d'une date inconnue, peut-être ancienne, sous un plafond de nuages qui n'était pas le sien. Ces tests y échouent
tous : `get_tile` ne prenait pas de période, la route servait une tuile sans période, aucune route ne disait les dates
d'acquisition.

Valeurs d'entrée : réponses réelles du catalogue STAC public de CDSE le 09/12/2026 (vue de 2,25 à 2,95° E et de 48,70 à
49,00° N, du 01/11 au 09/12, nuages ≤ 40 %) : trois passages, dont celui du 13/11 sur deux tuiles MGRS. Doublures :
session HTTP, compteur Redis, jeton ; elles prouvent la logique, pas ce que Copernicus sert. Aucune tuile n'est demandée
à Copernicus par ces tests (quota du compte) : commandes de contrôle au § 8.6 de l'audit.
"""

from datetime import date, datetime, timezone
from types import SimpleNamespace

import pytest

from Flask.modules.satellite.services.copernicus_tiles import MAX_PERIOD_DAYS, parse_period
from Flask.modules.satellite.services.s2_acquisitions import LIMIT, S2Acquisitions, parse_bbox
from Flask.modules.satellite.tests.test_copernicus_tiles import (
    CREDS, LAYER, PNG, Resp, Session, _NoCache, client_for, counters, make_catalog, service, without_redis)

TODAY = date(2026, 12, 9)
PERIOD = {'from': '2026-11-09', 'to': '2026-12-09', 'maxcc': 30, 'days': 31}

# Catalogue STAC public de CDSE, 09/12/2026 (réponse réduite aux champs demandés)
STAC_FEATURES = [
    {'id': 'S2A_MSIL2A_20261127T105321_N0513_R051_T31UDQ', 'properties': {
        'datetime': '2026-11-27T10:53:21.024000Z', 'platform': 'sentinel-2a', 'grid:code': 'MGRS-31UDQ',
        'eo:cloud_cover': 33.24}},
    {'id': 'S2A_MSIL2A_20261117T105241_N0513_R051_T31UDQ', 'properties': {
        'datetime': '2026-11-17T10:52:41.024000Z', 'platform': 'sentinel-2a', 'grid:code': 'MGRS-31UDQ',
        'eo:cloud_cover': 32.09}},
    {'id': 'S2B_MSIL2A_20261113T110219_N0513_R094_T31UDQ', 'properties': {
        'datetime': '2026-11-13T11:02:19.025000Z', 'platform': 'sentinel-2b', 'grid:code': 'MGRS-31UDQ',
        'eo:cloud_cover': 3.52}},
    {'id': 'S2B_MSIL2A_20261113T110219_N0513_R094_T31UDP', 'properties': {
        'datetime': '2026-11-13T11:02:19.025000Z', 'platform': 'sentinel-2b', 'grid:code': 'MGRS-31UDP',
        'eo:cloud_cover': 2.89}},
]


@pytest.fixture
def catalog(monkeypatch):
    return make_catalog(monkeypatch)


@pytest.fixture
def no_redis(monkeypatch):
    without_redis(monkeypatch)


# ── Période ──────────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize('args,reason', [
    ({}, 'période absente (from, to, maxcc)'),
    ({'from': '2026-11-09', 'to': '2026-12-09'}, 'période absente (maxcc)'),
    ({'from': '2026-11-31', 'to': '2026-12-09', 'maxcc': '30'}, 'dates invalides'),
    ({'from': '2026-11-09', 'to': '2026-12-09', 'maxcc': '101'}, 'plafond de nuages invalide'),
    ({'from': '2026-11-09', 'to': '2026-12-09', 'maxcc': '-1'}, 'plafond de nuages invalide'),
    ({'from': '2026-11-09', 'to': '2026-12-10', 'maxcc': '30'}, "fin de période après aujourd'hui"),
    ({'from': '2026-12-09', 'to': '2026-12-08', 'maxcc': '30'}, 'début de période après sa fin'),
    ({'from': '2025-12-07', 'to': '2026-12-09', 'maxcc': '30'}, f'période de plus de {MAX_PERIOD_DAYS} jours'),
])
def test_periode_absente_ou_invalide_refusee_sans_valeur_mise_a_sa_place(args, reason):
    period, why = parse_period(args, TODAY)
    assert period is None and why.startswith(reason)


def test_periode_valide_jours_inclus():
    assert parse_period({'from': '2026-12-09', 'to': '2026-12-09', 'maxcc': '0'}, TODAY) == (
        {'from': '2026-12-09', 'to': '2026-12-09', 'maxcc': 0, 'days': 1}, None)
    assert parse_period({'from': '2026-11-09', 'to': '2026-12-09', 'maxcc': '30'}, TODAY)[0]['days'] == 31


# ── Tuiles ───────────────────────────────────────────────────────────────────────────────────────────────────────

def test_tuile_sans_periode_refusee_sans_appel_ni_quota(tmp_path):
    session = Session(Resp())
    svc, redis = service(tmp_path, session=session)
    out = svc.get_tile('copernicus_s2_truecolor', LAYER, 9, 260, 180, 'ip1.2.3.4')
    assert (out['status'], out['http_status']) == ('invalid', 400)          # avant : 'fetched', image sans date
    assert 'période absente' in out['reason']
    assert session.calls == [] and redis.values == {}


def test_tuile_demandee_pour_la_periode_sous_le_plafond_la_plus_recente_au_dessus(tmp_path):
    session = Session(Resp(), Resp())
    svc, redis = service(tmp_path, session=session)
    out = svc.get_tile('copernicus_s2_truecolor', LAYER, 9, 260, 180, 'ip1.2.3.4', PERIOD)
    assert (out['status'], out['body']) == ('fetched', PNG)
    params = session.calls[0]['params']
    assert (params['TIME'], params['MAXCC'], params['PRIORITY']) == ('2026-11-09/2026-12-09', 30, 'mostRecent')
    # Une autre période est une autre image : pas la tuile de la première, tirée du cache
    single_day = {'from': '2026-11-13', 'to': '2026-11-13', 'maxcc': 30, 'days': 1}
    other = svc.get_tile('copernicus_s2_truecolor', LAYER, 9, 260, 180, 'ip1.2.3.4', single_day)
    assert other['status'] == 'fetched' and session.calls[1]['params']['TIME'] == '2026-11-13/2026-11-13'
    assert svc.get_tile('copernicus_s2_truecolor', LAYER, 9, 260, 180, 'ip1.2.3.4', PERIOD)['status'] == 'hit'
    assert counters(redis) == {'m': 2, 'd': 2, 'v': 2}


def test_route_de_la_tuile_sans_periode_refus_dit(catalog, no_redis, tmp_path):
    session = Session(Resp())
    svc, _ = service(tmp_path, session=session)
    resp = client_for(catalog, tiles=svc, credentials=CREDS).get(
        '/satellite/api/copernicus/tile/copernicus_s2_truecolor/9/260/180')
    body = resp.get_json()
    assert resp.status_code == 400                                          # avant : 200 et une image sans date
    assert (body['error_code'], body['error']) == (
        'invalid_period', 'période absente (from, to, maxcc) : une image Copernicus se demande pour une période datée')
    assert session.calls == []


def test_adresse_de_la_couche_dit_que_la_periode_est_requise(catalog, no_redis):
    body = client_for(catalog, credentials=CREDS).get('/satellite/api/layer-url/copernicus_s2_truecolor').get_json()
    assert (body['period_required'], body['acquisitions_url']) == (True, '/satellite/api/copernicus/acquisitions')


# ── Dates d'acquisition ──────────────────────────────────────────────────────────────────────────────────────────

class StacSession:
    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def post(self, url, json=None, timeout=None):
        self.calls.append({'url': url, 'json': json})
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def stac(features, status=200):
    return SimpleNamespace(status_code=status, json=lambda: {'type': 'FeatureCollection', 'features': features})


NOW = datetime(2026, 12, 9, 15, 0, tzinfo=timezone.utc)
BBOX = (2.25, 48.70, 2.95, 49.00)


def test_acquisitions_par_passage_du_plus_recent_avec_les_nuages_de_chaque_tuile():
    session = StacSession(stac(STAC_FEATURES))
    out = S2Acquisitions(session=session, now=lambda: NOW).search(BBOX, PERIOD)
    sent = session.calls[0]['json']
    assert session.calls[0]['url'] == 'https://stac.dataspace.copernicus.eu/v1/search'
    assert (sent['collections'], sent['bbox'], sent['datetime']) == (
        ['sentinel-2-l2a'], list(BBOX), '2026-11-09T00:00:00Z/2026-12-09T23:59:59Z')
    assert (sent['filter-lang'], sent['filter']) == (
        'cql2-json', {'op': '<=', 'args': [{'property': 'eo:cloud_cover'}, 30]})       # le plafond des tuiles
    assert out['success'] is True and (out['products'], out['truncated']) == (4, False)
    assert [(a['datetime'], a['platform'], a['tiles']) for a in out['acquisitions']] == [
        ('2026-11-27T10:53:21Z', 'sentinel-2a', [{'tile': 'MGRS-31UDQ', 'cloud_cover': 33.24}]),
        ('2026-11-17T10:52:41Z', 'sentinel-2a', [{'tile': 'MGRS-31UDQ', 'cloud_cover': 32.09}]),
        ('2026-11-13T11:02:19Z', 'sentinel-2b', [{'tile': 'MGRS-31UDQ', 'cloud_cover': 3.52},
                                                 {'tile': 'MGRS-31UDP', 'cloud_cover': 2.89}]),
    ]
    assert out['read_at'] == '2026-12-09T15:00:00Z'


def test_acquisitions_liste_tronquee_dite_et_lecture_gardee_une_heure():
    many = [dict(STAC_FEATURES[0])] * LIMIT
    clock = [1000.0]
    session = StacSession(stac(many), stac([]))
    svc = S2Acquisitions(session=session, now=lambda: NOW, clock=lambda: clock[0])
    assert svc.search(BBOX, PERIOD)['truncated'] is True
    clock[0] += 3599
    svc.search(BBOX, PERIOD)
    assert len(session.calls) == 1
    clock[0] += 2
    assert svc.search(BBOX, PERIOD)['acquisitions'] == [] and len(session.calls) == 2


@pytest.mark.parametrize('answer,reason', [
    (ConnectionError('stac'), 'catalogue Copernicus injoignable (ConnectionError)'),
    (stac([], status=502), 'le catalogue Copernicus a répondu 502'),
    (SimpleNamespace(status_code=200, json=lambda: {'detail': 'x'}), 'réponse du catalogue Copernicus illisible'),
])
def test_catalogue_en_echec_dit_sans_liste_et_rien_garde(answer, reason):
    session = StacSession(answer, stac(STAC_FEATURES))
    svc = S2Acquisitions(session=session, now=lambda: NOW)
    assert svc.search(BBOX, PERIOD) == {'success': False, 'reason': reason}
    assert svc.search(BBOX, PERIOD)['success'] is True                     # l'échec n'est pas gardé


@pytest.mark.parametrize('raw,ok', [('2.25,48.7,2.95,49', True), ('2.95,48.7,2.25,49', False), ('a,b,c,d', False),
                                    ('0,40,6,42', False), ('2.25,48.7,2.95', False), ('179,10,181,11', False)])
def test_emprise_lue_et_bornee(raw, ok):
    bbox, why = parse_bbox(raw)
    assert (bbox is not None) is ok and (why is None) is ok


def test_route_des_acquisitions(catalog, no_redis):
    from flask import Flask
    from Flask.modules.satellite.routes import create_satellite_blueprint

    def client(svc):
        app = Flask(__name__)
        app.register_blueprint(create_satellite_blueprint(SimpleNamespace(cache_manager=_NoCache()),
                                                          layer_catalog=catalog, s2_acquisitions=svc))
        return app.test_client()

    ok = client(S2Acquisitions(session=StacSession(stac(STAC_FEATURES)), now=lambda: NOW)).get(
        '/satellite/api/copernicus/acquisitions?bbox=2.25,48.7,2.95,49&from=2026-11-09&to=2026-12-08&maxcc=30')
    body = ok.get_json()
    assert ok.status_code == 200 and len(body['acquisitions']) == 3
    assert body['period'] == {'from': '2026-11-09', 'to': '2026-12-08', 'maxcc': 30, 'days': 30}
    down = client(S2Acquisitions(session=StacSession(ConnectionError('x')), now=lambda: NOW)).get(
        '/satellite/api/copernicus/acquisitions?bbox=2.25,48.7,2.95,49&from=2026-11-09&to=2026-12-08&maxcc=30')
    assert down.status_code == 503 and down.get_json()['error'] == (
        'non disponible : catalogue Copernicus injoignable (ConnectionError)')
    wide = client(S2Acquisitions(session=StacSession())).get(
        '/satellite/api/copernicus/acquisitions?bbox=0,40,10,50&from=2026-11-09&to=2026-12-08&maxcc=30')
    assert wide.status_code == 400 and wide.get_json()['error_code'] == 'invalid_bbox'
