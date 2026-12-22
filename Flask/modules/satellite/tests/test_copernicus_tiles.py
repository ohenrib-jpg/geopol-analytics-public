"""
Tuiles Copernicus servies par le serveur (audit satellite de décembre 2026, 2.1, 2.2, 2.4 ; constats C1, C3, C4, C5),
PR S13.

Constats sur l'ancien code (8f91750), que ces tests montrent en échec :
- `/satellite/api/advanced/token` donnait à tout visiteur, sans connexion, le jeton OAuth du compte Copernicus du
  serveur (C1) ; `/api/layers` donnait l'adresse WMS de l'instance du compte ;
- le quota comptait les jetons (10 par heure pour tout le site), pas les tuiles ; sans Redis, il répondait « 10
  restants » (C3) ;
- les images du proxy recevaient `no-store` et la limite générale de 100 requêtes par minute (C4) ;
- la politique de sécurité du module bloquait GSAP et Chart.js du gabarit commun (C5).

Doublures : session HTTP, compteur Redis, jeton. Elles prouvent la logique, pas Copernicus réel ni le compte : aucune
tuile n'est demandée à Copernicus par ces tests (quota du compte). Contrôle sur le serveur : § 8.6 de l'audit.
"""

import json
import threading
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from Flask.modules.satellite.services.copernicus_tiles import (
    CopernicusTileService, QuotaUnavailable, TileCache, TileQuota, TokenProvider, tile_bbox_3857)
from Flask.modules.satellite.services.layer_catalog import LayerCatalog

NOW = datetime(2026, 12, 8, 21, 30, 15, tzinfo=timezone.utc)   # décembre : 24 jours restants, aujourd'hui compris
LAYER = {'name': 'Sentinel-2 L2A True Color', 'wms_layers': 'TRUE_COLOR', 'min_zoom': 10, 'native_zoom': 14,
         'requires_auth': True}
PNG = b'\x89PNG\r\n\x1a\n' + b'tuile' * 10
TOKEN = 'jeton-du-serveur-factice'
WMS_BASE = 'https://sh.dataspace.copernicus.eu/ogc/wms/instance-factice'
# Période de chaque tuile (audit satellite 3.1, S22) : sans elle, une tuile est refusée (test_copernicus_period.py)
PERIOD = {'from': '2026-11-08', 'to': '2026-12-08', 'maxcc': 30, 'days': 31}
Q = '?from=2026-11-08&to=2026-12-08&maxcc=30'


# ── Doublures ────────────────────────────────────────────────────────────────────────────────────────────────────

class FakeRedis:
    """Compteurs Redis réduits à ce que le quota appelle ; `race` ajoute une demande concurrente à chaque comptage."""

    def __init__(self, values=None, race=None):
        self.values = dict(values or {})
        self.race = race

    def mget(self, keys):
        return [None if self.values.get(k) is None else str(self.values[k]) for k in keys]

    def pipeline(self):
        redis, ops = self, []

        class Pipe:
            def incr(self, key):
                ops.append(('incr', key))

            def decr(self, key):
                ops.append(('decr', key))

            def expire(self, key, ttl):
                ops.append(('expire', key))

            def execute(self):
                out = []
                for op, key in ops:
                    if op == 'incr' and redis.race and redis.race in key:
                        redis.values[key] = redis.values.get(key, 0) + 1          # l'autre demande passe avant
                    if op in ('incr', 'decr'):
                        redis.values[key] = redis.values.get(key, 0) + (1 if op == 'incr' else -1)
                        out.append(redis.values[key])
                    else:
                        out.append(True)
                return out
        return Pipe()


class Resp:
    def __init__(self, status=200, content=PNG, content_type='image/png'):
        self.status_code, self.content, self.headers = status, content, {'Content-Type': content_type}


class Session:
    def __init__(self, *responses):
        self.responses, self.calls = list(responses), []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append({'url': url, 'params': params, 'headers': headers, 'timeout': timeout})
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def quota(redis=None, month_limit=10_000, visitor_limit=120):
    return TileQuota(redis_factory=lambda: redis, month_limit=month_limit, visitor_limit=visitor_limit, now=lambda: NOW)


def service(tmp_path, session=None, redis=None, token=lambda: TOKEN, slots=None, traces=None, **qkw):
    redis = FakeRedis() if redis is None else redis
    svc = CopernicusTileService(token_provider=token, wms_base=lambda: WMS_BASE, cache=TileCache(str(tmp_path)),
                                quota=quota(redis, **qkw), session=session or Session(),
                                health_store=(traces.append if traces is not None else None), slots=slots,
                                now=lambda: NOW)
    return svc, redis


def counters(redis):
    return {k.split(':')[3]: v for k, v in redis.values.items()}


# ── Emprise et plage ─────────────────────────────────────────────────────────────────────────────────────────────

def test_emprise_des_tuiles_web_mercator():
    half = 20037508.342789244
    assert tile_bbox_3857(0, 0, 0) == pytest.approx((-half, -half, half, half))
    assert tile_bbox_3857(1, 0, 0) == pytest.approx((-half, 0, 0, half))           # quart nord-ouest
    assert tile_bbox_3857(1, 1, 1) == pytest.approx((0, -half, half, 0))           # quart sud-est


@pytest.mark.parametrize('z,x,y', [(8, 100, 100), (14, 9000, 6000), (9, 512, 3), (9, 3, -1)])
def test_tuile_hors_plage_refusee_sans_rien_demander(tmp_path, z, x, y):
    """512 px un niveau plus haut : la couche 10–14 du panneau demande z 9 à 13 ; rien d'autre n'est servi."""
    session = Session()
    svc, redis = service(tmp_path, session=session)
    out = svc.get_tile('copernicus_s2_truecolor', LAYER, z, x, y, 'ip1.2.3.4', PERIOD)
    assert (out['status'], out['http_status']) == ('invalid', 400)
    assert session.calls == [] and redis.values == {}


# ── Appel à Copernicus ───────────────────────────────────────────────────────────────────────────────────────────

def test_tuile_demandee_avec_le_jeton_en_en_tete_puis_servie_du_cache(tmp_path):
    session, traces = Session(Resp()), []
    svc, redis = service(tmp_path, session=session, traces=traces)
    first = svc.get_tile('copernicus_s2_truecolor', LAYER, 9, 260, 180, 'ip1.2.3.4', PERIOD)
    second = svc.get_tile('copernicus_s2_truecolor', LAYER, 9, 260, 180, 'ip5.6.7.8', PERIOD)
    assert (first['status'], first['body']) == ('fetched', PNG)
    assert (second['status'], second['body']) == ('hit', PNG)
    assert len(session.calls) == 1                                  # une tuile déjà vue ne coûte plus rien
    call = session.calls[0]
    assert call['url'] == WMS_BASE and call['headers'] == {'Authorization': f'Bearer {TOKEN}'}
    assert TOKEN not in json.dumps(call['params'])                  # jamais dans l'adresse (avant : access_token=)
    minx, miny, maxx, maxy = tile_bbox_3857(9, 260, 180)
    assert call['params']['BBOX'] == f'{minx:.6f},{miny:.6f},{maxx:.6f},{maxy:.6f}'
    assert (call['params']['WIDTH'], call['params']['HEIGHT'], call['params']['LAYERS'], call['params']['CRS']) == (
        512, 512, 'TRUE_COLOR', 'EPSG:3857')
    assert counters(redis) == {'m': 1, 'd': 1, 'v': 1}             # comptée une fois, au premier appel seulement
    assert traces == [{'success': True, 'error': None, 'at': '2026-12-08T21:30:15Z'}]


@pytest.mark.parametrize('upstream,reason', [
    (Resp(503, b'<ServiceException>instance-factice jeton-du-serveur-factice</ServiceException>', 'text/xml'),
     'Copernicus a répondu 503'),
    (Resp(200, b'<ServiceException>instance-factice</ServiceException>', 'application/vnd.ogc.se_xml'),
     'réponse de Copernicus sans image'),
    (ConnectionError('https://sh.dataspace.copernicus.eu/ogc/wms/instance-factice?access_token=jeton'),
     'Copernicus injoignable (ConnectionError)'),
])
def test_echec_de_copernicus_dit_sans_texte_de_la_source_et_jamais_mis_en_cache(tmp_path, upstream, reason):
    session, traces = Session(upstream, Resp()), []
    svc, _ = service(tmp_path, session=session, traces=traces)
    out = svc.get_tile('copernicus_s2_truecolor', LAYER, 9, 260, 180, 'ip1.2.3.4', PERIOD)
    assert (out['status'], out['http_status'], out['reason']) == ('failed', 502, reason)
    assert 'instance' not in json.dumps(out) and 'jeton' not in json.dumps(out)
    assert traces == [{'success': False, 'error': reason, 'at': '2026-12-08T21:30:15Z'}]
    again = svc.get_tile('copernicus_s2_truecolor', LAYER, 9, 260, 180, 'ip1.2.3.4', PERIOD)
    assert again['status'] == 'fetched'                             # l'échec n'a pas été gardé comme une tuile


def test_appels_deja_pris_refus_immediat_sans_quota_ni_appel(tmp_path):
    slots = threading.BoundedSemaphore(1)
    slots.acquire()                                                  # l'autre fil de ce worker attend Copernicus
    session = Session(Resp())
    svc, redis = service(tmp_path, session=session, slots=slots)
    out = svc.get_tile('copernicus_s2_truecolor', LAYER, 9, 260, 180, 'ip1.2.3.4', PERIOD)
    assert (out['status'], out['http_status'], out['retry_after']) == ('refused', 503, 1)
    assert session.calls == [] and redis.values == {}


def test_jeton_indisponible_aucun_quota_consomme(tmp_path):
    def no_token():
        raise RuntimeError("le service d'identité a répondu 401")
    session, traces = Session(Resp()), []
    svc, redis = service(tmp_path, session=session, token=no_token, traces=traces)
    out = svc.get_tile('copernicus_s2_truecolor', LAYER, 9, 260, 180, 'ip1.2.3.4', PERIOD)
    assert (out['status'], out['http_status']) == ('failed', 503)
    assert out['reason'] == "jeton Copernicus indisponible (le service d'identité a répondu 401)"
    assert session.calls == [] and redis.values == {} and traces[0]['success'] is False


# ── Quota ────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_sans_redis_aucune_tuile_demandee_mais_le_cache_reste_servi(tmp_path):
    session = Session(Resp())
    svc, _ = service(tmp_path, session=session)
    assert svc.get_tile('copernicus_s2_truecolor', LAYER, 9, 260, 180, 'ip1.2.3.4', PERIOD)['status'] == 'fetched'
    svc.quota = quota(None)                                          # Redis tombe
    hit = svc.get_tile('copernicus_s2_truecolor', LAYER, 9, 260, 180, 'ip1.2.3.4', PERIOD)
    miss = svc.get_tile('copernicus_s2_truecolor', LAYER, 9, 261, 180, 'ip1.2.3.4', PERIOD)
    assert hit['status'] == 'hit'
    assert (miss['status'], miss['http_status']) == ('refused', 503) and 'aucune tuile demandée' in miss['reason']
    assert len(session.calls) == 1
    with pytest.raises(QuotaUnavailable):
        quota(None).state('ip1.2.3.4')


def test_part_du_jour_reste_du_mois_divise_par_les_jours_restants():
    redis = FakeRedis({'sat:cdse:tiles:m:202612': 2120, 'sat:cdse:tiles:d:20261208': 120})
    s = quota(redis).state('ip1.2.3.4')
    # 10 000 − 2 000 tuiles avant aujourd'hui = 8 000, sur 24 jours (8 au 31 décembre) : 333 aujourd'hui
    assert s['day'] == {'used': 120, 'limit': 333, 'remaining': 213}
    assert s['month'] == {'used': 2120, 'limit': 10_000, 'remaining': 7880}
    assert s['visitor'] == {'used': 0, 'limit': 60, 'remaining': 60}          # visiteur non inscrit : 60 (Q13)
    assert s['resets'] == {'visitor_in_s': 29 * 60 + 45, 'day_in_s': 2 * 3600 + 29 * 60 + 45}


def test_limite_du_visiteur_refus_dit_avec_l_attente_et_rien_compte(tmp_path):
    redis = FakeRedis({'sat:cdse:tiles:v:ip1.2.3.4:2026120821': 60, 'sat:cdse:tiles:m:202612': 500,   # non inscrit (Q13)
                       'sat:cdse:tiles:d:20261208': 130})
    session = Session(Resp())
    svc, _ = service(tmp_path, session=session, redis=redis)
    out = svc.get_tile('copernicus_s2_truecolor', LAYER, 9, 260, 180, 'ip1.2.3.4', PERIOD)
    assert (out['status'], out['http_status'], out['quota_exceeded']) == ('refused', 429, 'visitor')
    assert out['reason'] == 'quota atteint (60 tuiles Copernicus par heure)' and out['retry_after'] == 29 * 60 + 45
    assert session.calls == [] and redis.values['sat:cdse:tiles:m:202612'] == 500
    other = svc.get_tile('copernicus_s2_truecolor', LAYER, 9, 260, 180, 'ip5.6.7.8', PERIOD)   # un autre visiteur passe
    assert other['status'] == 'fetched'


@pytest.mark.parametrize('values,part', [({'sat:cdse:tiles:m:202612': 10_000}, 'month'),
                                         ({'sat:cdse:tiles:m:202612': 2333, 'sat:cdse:tiles:d:20261208': 333}, 'day')])
def test_quota_du_site_atteint_pour_tous_superadmin_compris(tmp_path, values, part):
    session = Session(Resp())
    svc, _ = service(tmp_path, session=session, redis=FakeRedis(values))
    out = svc.get_tile('copernicus_s2_truecolor', LAYER, 9, 260, 180, None, PERIOD)                # superadmin
    assert (out['status'], out['quota_exceeded']) == ('refused', part) and session.calls == []


def test_superadmin_sans_limite_par_visiteur(tmp_path):
    svc, redis = service(tmp_path, session=Session(Resp()), visitor_limit=0)
    assert svc.get_tile('copernicus_s2_truecolor', LAYER, 9, 260, 180, None, PERIOD)['status'] == 'fetched'
    assert counters(redis) == {'m': 1, 'd': 1}


def test_demande_concurrente_la_derniere_place_n_est_pas_donnee_deux_fois(tmp_path):
    """Compté d'abord, vérifié ensuite : une autre demande passée entre la lecture et le comptage est vue, et ce
    comptage est annulé."""
    redis = FakeRedis({'sat:cdse:tiles:v:ip1.2.3.4:2026120821': 59}, race=':v:')        # non inscrit : 60 (Q13)
    session = Session(Resp())
    svc, _ = service(tmp_path, session=session, redis=redis)
    out = svc.get_tile('copernicus_s2_truecolor', LAYER, 9, 260, 180, 'ip1.2.3.4', PERIOD)
    assert (out['status'], out['quota_exceeded']) == ('refused', 'visitor') and session.calls == []
    assert redis.values['sat:cdse:tiles:v:ip1.2.3.4:2026120821'] == 60       # 59 + la demande concurrente
    assert redis.values['sat:cdse:tiles:m:202612'] == 0 and redis.values['sat:cdse:tiles:d:20261208'] == 0


# ── Jeton du serveur ─────────────────────────────────────────────────────────────────────────────────────────────

class AuthSession:
    def __init__(self, *responses):
        self.responses, self.calls = list(responses), 0

    def post(self, url, data=None, headers=None, timeout=None):
        self.calls += 1
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


class AuthResp:
    def __init__(self, status, body=None):
        self.status_code, self._body = status, body

    def json(self):
        return self._body


def test_jeton_en_memoire_puis_partage_puis_demande_une_seule_fois():
    clock, stored = [1000.0], {}
    auth = AuthSession(AuthResp(200, {'access_token': 'jeton-neuf', 'expires_in': 3600}))
    provider = TokenProvider(lambda: ('id', 'secret'), session=auth, store_get=lambda: stored.get('t'),
                             store_set=lambda payload, ttl: stored.update(t=payload), clock=lambda: clock[0])
    assert provider() == 'jeton-neuf' and provider() == 'jeton-neuf' and auth.calls == 1
    assert stored['t']['token'] == 'jeton-neuf' and stored['t']['expires_at'] == 1000.0 + 3540
    other_worker = TokenProvider(lambda: ('id', 'secret'), session=AuthSession(), store_get=lambda: stored.get('t'),
                                 store_set=lambda payload, ttl: None, clock=lambda: clock[0])
    assert other_worker() == 'jeton-neuf'                                  # lu dans Redis, sans appel


def test_jeton_en_echec_raison_dite_et_pas_de_nouvel_appel_pendant_une_minute():
    clock = [1000.0]
    auth = AuthSession(AuthResp(401, {}), AuthResp(200, {'access_token': 'jeton-neuf', 'expires_in': 3600}))
    provider = TokenProvider(lambda: ('id', 'secret'), session=auth, store_get=lambda: None,
                             store_set=lambda payload, ttl: None, clock=lambda: clock[0])
    for _ in range(3):
        with pytest.raises(RuntimeError, match="le service d'identité a répondu 401"):
            provider()
    assert auth.calls == 1
    clock[0] += 61
    assert provider() == 'jeton-neuf' and auth.calls == 2


def test_jeton_sans_identifiants():
    with pytest.raises(RuntimeError, match='identifiants Copernicus absents du serveur'):
        TokenProvider(lambda: (None, None), session=AuthSession(), store_get=lambda: None)()


# ── Routes ───────────────────────────────────────────────────────────────────────────────────────────────────────

class _NoCache:
    def get(self, **kwargs):
        return None

    def set(self, **kwargs):
        pass


def make_catalog(monkeypatch):
    for var in ('COPERNICUS_CLIENT_ID', 'COPERNICUS_CLIENT_SECRET', 'COPERNICUS_WMS_INSTANCE_ID'):
        monkeypatch.delenv(var, raising=False)
    # l'instance vient du `.env`, comme sur le serveur : le code n'a plus de valeur par défaut (Q14)
    monkeypatch.setenv('COPERNICUS_WMS_INSTANCE_ID', 'instance-factice-du-test')
    return LayerCatalog()


def without_redis(monkeypatch):
    """Sans Redis ni service d'identité réels : une demande de jeton reçoit un jeton factice (que l'ancien code
    donnait). Partagé avec test_copernicus_period.py."""
    import requests
    import Flask.utils.redis_cache as rc
    import Flask.utils.rate_limit as rl
    monkeypatch.setattr(rc, 'redis_conn', lambda: None)
    monkeypatch.setattr(rl, 'redis_conn', lambda: None, raising=False)
    monkeypatch.setattr(requests, 'post', lambda *a, **k: AuthResp(200, {'access_token': TOKEN, 'expires_in': 3600}))
    try:
        import redis as redis_module

        class Down:
            def __init__(self, *a, **k):
                pass

            def __getattr__(self, name):
                raise ConnectionError('Redis absent')
        monkeypatch.setattr(redis_module, 'Redis', Down)
    except ImportError:
        pass


@pytest.fixture
def catalog(monkeypatch):
    return make_catalog(monkeypatch)


@pytest.fixture
def no_redis(monkeypatch):
    without_redis(monkeypatch)


def client_for(catalog, tiles=None, credentials=None):
    from flask import Flask
    from Flask.modules.satellite.routes import create_satellite_blueprint
    app = Flask(__name__)
    kwargs = {'copernicus_tiles': tiles} if tiles is not None else {}
    app.register_blueprint(create_satellite_blueprint(SimpleNamespace(cache_manager=_NoCache()), layer_catalog=catalog,
                                                      copernicus_credentials=credentials, **kwargs))
    return app.test_client()


CREDS = {'client_id': 'id-factice', 'client_secret': 'secret-factice'}


def test_route_du_jeton_retiree(catalog, no_redis):
    resp = client_for(catalog, credentials=CREDS).get('/satellite/api/advanced/token')
    assert resp.status_code == 404 and TOKEN not in resp.get_data(as_text=True)


def test_adresse_de_la_couche_route_du_serveur_sans_instance(catalog, no_redis):
    resp = client_for(catalog, credentials=CREDS).get('/satellite/api/layer-url/copernicus_s2_truecolor')
    raw = resp.get_data(as_text=True)
    body = json.loads(raw)
    assert resp.status_code == 200
    keys = ('type', 'url', 'tile_size', 'zoom_offset', 'min_zoom', 'native_zoom')
    assert tuple(body[k] for k in keys) == (
        'copernicus_tiles', '/satellite/api/copernicus/tile/copernicus_s2_truecolor/{z}/{x}/{y}', 512, -1, 10, 14)
    assert '/ogc/wms/' not in raw and catalog.copernicus_wms_base() not in raw


def test_sans_identifiants_couche_et_tuiles_non_disponibles(catalog, no_redis):
    client = client_for(catalog)
    url = client.get('/satellite/api/layer-url/copernicus_s2_truecolor')
    tile = client.get('/satellite/api/copernicus/tile/copernicus_s2_truecolor/9/260/180')
    assert url.status_code == tile.status_code == 503
    reason = 'non disponible : Copernicus non configuré sur le serveur'
    assert url.get_json()['error'] == tile.get_json()['error'] == reason


def test_route_de_la_tuile_image_mise_en_cache_par_le_navigateur_sans_limite_generale(catalog, no_redis, tmp_path):
    session = Session(Resp())
    svc, _ = service(tmp_path, session=session)
    client = client_for(catalog, tiles=svc, credentials=CREDS)
    first = client.get('/satellite/api/copernicus/tile/copernicus_s2_truecolor/9/260/180' + Q)
    assert first.status_code == 200 and first.data == PNG and first.mimetype == 'image/png'
    assert (first.headers['Cache-Control'], first.headers['X-Tile-Cache']) == ('public, max-age=3600', 'miss')
    for _ in range(105):                         # au-delà des 100 requêtes par minute de la limite générale
        again = client.get('/satellite/api/copernicus/tile/copernicus_s2_truecolor/9/260/180' + Q + '&retry=1')
    assert again.status_code == 200 and again.headers['X-Tile-Cache'] == 'hit' and len(session.calls) == 1


def test_route_de_la_tuile_refus_json_avec_raison_attente_et_sans_cache(catalog, no_redis, tmp_path):
    redis = FakeRedis({'sat:cdse:tiles:v:ip127.0.0.1:2026120821': 60})        # non inscrit : 60 (Q13)
    svc, _ = service(tmp_path, session=Session(), redis=redis)
    resp = client_for(catalog, tiles=svc, credentials=CREDS).get(
        '/satellite/api/copernicus/tile/copernicus_s2_truecolor/9/260/180' + Q)
    body = resp.get_json()
    assert resp.status_code == 429 and resp.headers['Retry-After'] == str(29 * 60 + 45)
    assert (body['success'], body['quota_exceeded'], body['error']) == (
        False, 'visitor', 'quota atteint (60 tuiles Copernicus par heure)')
    assert resp.headers['Cache-Control'].startswith('no-store')


def test_route_de_la_tuile_couche_inconnue(catalog, no_redis, tmp_path):
    svc, _ = service(tmp_path)
    client = client_for(catalog, tiles=svc, credentials=CREDS)
    assert client.get('/satellite/api/copernicus/tile/gibs_aqua_ndvi/9/260/180').status_code == 404
    assert client.get('/satellite/api/copernicus/tile/copernicus_inconnue/9/260/180').status_code == 404


def test_quota_illisible_sans_redis_dit_non_disponible(catalog, no_redis):
    resp = client_for(catalog, credentials=CREDS).get('/satellite/api/advanced/quota')
    body = resp.get_json()
    assert resp.status_code == 503 and body['success'] is False and body['error'].startswith('non disponible')
    assert 'remaining_hourly' not in body                     # avant : « 10 restants » sans compteur


def test_quota_en_tuiles_visiteur_jour_mois(catalog, no_redis, tmp_path):
    redis = FakeRedis({'sat:cdse:tiles:m:202612': 2120, 'sat:cdse:tiles:d:20261208': 120,
                       'sat:cdse:tiles:v:ip127.0.0.1:2026120821': 7})
    svc, _ = service(tmp_path, redis=redis)
    body = client_for(catalog, tiles=svc, credentials=CREDS).get('/satellite/api/advanced/quota').get_json()
    assert body['success'] is True and body['tile_px'] == 512
    assert body['visitor'] == {'used': 7, 'limit': 60, 'remaining': 53}       # non inscrit : 60 (Q13)
    assert body['day'] == {'used': 120, 'limit': 333, 'remaining': 213}
    assert body['month'] == {'used': 2120, 'limit': 10_000, 'remaining': 7880}
    assert body['official_quota']['requests_per_month'] == 10_000


def test_politique_de_securite_scripts_du_gabarit_et_plus_d_hote_copernicus(catalog, no_redis):
    csp = client_for(catalog).get('/satellite/api/advanced/status').headers['Content-Security-Policy']
    script_src = next(p for p in csp.split(';') if p.strip().startswith('script-src'))
    assert 'https://cdnjs.cloudflare.com' in script_src and 'https://cdn.jsdelivr.net' in script_src
    assert 'dataspace.copernicus.eu' not in csp and 'sentinel-hub.com' not in csp
