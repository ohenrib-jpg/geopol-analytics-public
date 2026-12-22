"""
Lot 5 de l'audit satellite (S17) : retrait de l'ancien paquet `Flask/Satellite/`, dont deux routes du panneau
dépendaient encore.

1. `/satellite/api/cache/clear` recréait un objet `SatelliteSources` et répondait « Cache vide, sources rechargées »
   sans rien vider : les détections YOLO gardées en cache restaient. La route vide la source `yolo_detection` du
   gestionnaire de cache, dit combien de fichiers elle a effacés sur disque, et garde les compteurs de débit
   (`rate_limit`), dont l'effacement lèverait les limites. Le premier test échoue sur l'ancien code (691bf2e) : les
   détections y restent en cache.
2. `/satellite/api/layer-url/<id>?bbox=…` d'une couche WMS passait par `SatelliteSources.get_layer_url`. Une fonction
   du module reprend sa formule. Garde : l'adresse GetMap d'une couche WMS 1.3.0 du catalogue reste identique, lettre
   pour lettre (passe sur l'ancien code comme sur le nouveau). Correction : avant 1.3.0, le paramètre de référence
   spatiale d'une requête GetMap s'appelle SRS (WMS 1.1.1), pas CRS ; l'ancien code écrivait CRS pour toutes les
   versions. Aucune couche du catalogue n'est en 1.1.1 aujourd'hui ; ce test échoue sur l'ancien code (CRS).

Doublures : application Flask réduite au blueprint, utilisateurs simulés par un en-tête de test, catalogue réduit pour
le cas 1.1.1. Le gestionnaire de cache est le vrai (`Flask/cache_manager.py`), dans un dossier temporaire, sans Redis.
Elles prouvent la logique, pas l'état du serveur : contrôle réel au § 8.6 de l'audit.
"""

from types import SimpleNamespace

import pytest
from flask import Flask
from flask_login import LoginManager, UserMixin

from Flask.cache_manager import CacheManager
from Flask.modules.satellite.routes import create_satellite_blueprint
from Flask.modules.satellite.services.layer_catalog import LayerCatalog

USER = {'X-Test-User': 'user'}
ADMIN = {'X-Test-User': 'admin'}
DETECTIONS = ('yolo:s2cloudless:2.30,48.80,2.40,48.90:15', 'yolo:s2cloudless:5.30,43.20,5.40,43.30:15')
LIMIT_KEY = 'rate_limit:203.0.113.9'                    # adresse de documentation (RFC 5737)


class _User(UserMixin):
    def __init__(self, uid, superadmin=False):
        self.id = uid
        self.is_superadmin = superadmin


def _app(cache, catalog):
    app = Flask(__name__)
    app.secret_key = 'test'
    lm = LoginManager(app)

    @lm.request_loader
    def load(req):
        role = req.headers.get('X-Test-User')
        if role == 'user':
            return _User(1)
        if role == 'admin':
            return _User(2, superadmin=True)
        return None

    app.register_blueprint(create_satellite_blueprint(SimpleNamespace(cache_manager=cache), layer_catalog=catalog))
    return app.test_client()


@pytest.fixture
def cache(tmp_path):
    manager = CacheManager(cache_dir=tmp_path, use_redis=False)
    for ident in DETECTIONS:
        assert manager.set(source='yolo_detection', identifier=ident, data={'detections': [], 'count': 0})
    assert manager.set(source='rate_limit', identifier=LIMIT_KEY, data={'timestamps': [1.0]}, ttl_hours=1)
    return manager


def test_le_vidage_efface_les_detections_yolo_et_le_dit(cache):
    client = _app(cache, LayerCatalog())
    response = client.post('/satellite/api/cache/clear', headers=ADMIN)
    assert response.status_code == 200
    body = response.get_json()
    for ident in DETECTIONS:                                   # avant : les détections restaient en cache
        assert cache.get(source='yolo_detection', identifier=ident) is None
    assert body['cleared'] == {'yolo_detection': {'disk_files': 2}}
    assert body['kept'] == ['rate_limit']


def test_garde_le_vidage_garde_les_compteurs_de_debit(cache):
    client = _app(cache, LayerCatalog())
    assert client.post('/satellite/api/cache/clear', headers=ADMIN).status_code == 200
    assert cache.get(source='rate_limit', identifier=LIMIT_KEY)['data'] == {'timestamps': [1.0]}


def test_garde_le_vidage_reste_reserve_au_superadmin(cache):
    client = _app(cache, LayerCatalog())
    assert client.post('/satellite/api/cache/clear').status_code == 401
    assert client.post('/satellite/api/cache/clear', headers=USER).status_code == 403
    for ident in DETECTIONS:
        assert cache.get(source='yolo_detection', identifier=ident) is not None


def test_garde_adresse_getmap_wms_130_inchangee(cache):
    client = _app(cache, LayerCatalog())
    body = client.get('/satellite/api/layer-url/gebco_bathymetry?bbox=-10,40,5,50&width=256&height=128').get_json()
    assert body['success'] is True and body['type'] == 'wms'
    # WMS 1.3.0 en EPSG:4326 : latitude d'abord (min_lat, min_lon, max_lat, max_lon)
    assert body['url'] == ('https://wms.gebco.net/mapserv?SERVICE=WMS&VERSION=1.3.0&REQUEST=GetMap'
                           '&LAYERS=GEBCO_LATEST&CRS=EPSG:4326&BBOX=40.0,-10.0,50.0,5.0&WIDTH=256&HEIGHT=128'
                           '&FORMAT=image/png&TRANSPARENT=TRUE')


class _Catalog111:
    """Catalogue réduit à une couche WMS 1.1.1 fictive (aucune couche du vrai catalogue n'est en 1.1.1)."""
    LAYER = {'name': 'Essai 1.1.1', 'type': 'wms', 'wms_url': 'https://wms.example.org/wms', 'wms_layers': 'essai',
             'wms_version': '1.1.1', 'wms_format': 'image/png'}
    copernicus_wms_base = None                          # lu à la création du blueprint (tuiles Copernicus), non utilisé

    def get_all_layers(self):
        return {'essai_111': dict(self.LAYER)}

    def get_layers_by_type(self, layer_type):
        return {k: v for k, v in self.get_all_layers().items() if v['type'] == layer_type}


def test_getmap_wms_111_ecrit_srs_en_longitude_d_abord(cache):
    client = _app(cache, _Catalog111())
    body = client.get('/satellite/api/layer-url/essai_111?bbox=-10,40,5,50').get_json()
    assert body['success'] is True
    assert '&SRS=EPSG:4326&' in body['url'] and 'CRS=' not in body['url']   # avant : CRS=EPSG:4326
    assert '&BBOX=-10.0,40.0,5.0,50.0&' in body['url']


# ── Clé EOS hors des réponses publiques (constat en chemin, S17) ─────────────
# Avec `EOS_API_KEY` sur le serveur, `__init__.py` ajoutait au catalogue les couches EOS du connecteur, dont `wms_url`
# contient la clé (`https://api-connect.eos.com/api/gis/wms/<clé>`). `/api/layers`, `/api/layers/<id>` et
# `/api/recommend` renvoyaient les fiches entières à tout visiteur. Le test de la liste et celui du détail échouent
# sur l'ancien code (691bf2e). Clé fictive ; la présence d'une vraie clé sur le serveur n'est pas vérifiée (§ 25).
# Depuis Q16, `__init__.py` ne les liste plus (test_eos_layers_not_listed.py) ; ces tests restent comme garde-fou pour
# le jour où elles seront branchées : le catalogue ci-dessous les ajoute lui-même.

FAKE_EOS_KEY = 'cle-eos-factice-0123456789'


def _eos_catalog():
    from Flask.modules.satellite.connectors.eos_connector import EOSConnector
    catalog = LayerCatalog()
    catalog.all_layers.update(EOSConnector(api_key=FAKE_EOS_KEY).get_layer_catalog())   # comme `__init__.py` avant Q16
    catalog._build_indexes()
    return catalog


def test_la_liste_des_couches_ne_livre_pas_la_cle_eos(cache):
    client = _app(cache, _eos_catalog())
    response = client.get('/satellite/api/layers')
    assert 'eos_s2_truecolor' in response.get_json()['layers']        # la couche reste listée
    assert FAKE_EOS_KEY not in response.get_data(as_text=True)        # avant : dans `wms_url` de chaque couche EOS


def test_le_detail_d_une_couche_eos_ne_livre_pas_la_cle(cache):
    client = _app(cache, _eos_catalog())
    response = client.get('/satellite/api/layers/eos_s2_truecolor')
    assert response.get_json()['layer']['wms_layers'] == 'sentinel_2_l2a'
    assert FAKE_EOS_KEY not in response.get_data(as_text=True)


def test_garde_les_recommandations_ne_livrent_pas_la_cle(cache):
    client = _app(cache, _eos_catalog())
    for use_case in ('general', 'observation', 'copernicus', 'environment', 'fires', 'maritime'):
        assert FAKE_EOS_KEY not in client.get(f'/satellite/api/recommend?use_case={use_case}').get_data(as_text=True)


def test_garde_le_proxy_garde_la_cle_cote_serveur(cache, monkeypatch):
    import requests
    seen = []

    class _Resp:
        status_code, content, headers = 200, b'\x89PNG', {'Content-Type': 'image/png'}

    monkeypatch.setattr(requests, 'get', lambda url, **kw: seen.append(url) or _Resp())
    client = _app(cache, _eos_catalog())
    response = client.get('/satellite/api/proxy/wms/eos_s2_truecolor?BBOX=0,0,1,1&WIDTH=256&HEIGHT=256')
    assert response.status_code == 200 and response.data == b'\x89PNG'
    assert seen == [f'https://api-connect.eos.com/api/gis/wms/{FAKE_EOS_KEY}']
