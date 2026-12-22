"""
Couches GIBS vivantes et date réellement servie (audit satellite du 07/12/2026, constats B1, B2, B4, B7, D4 ; PR S5 :
tâche 0.5, le cœur de 0.4, Q4 et la définition unique des couches Copernicus).

Constats sur l'ancien code (`00e4636`) :
- le catalogue proposait des produits dont GIBS ne sert plus de nouvelles images : MODIS Terra (arrêté le 01/12/2026,
  dernières images au 02/12), la bande jour/nuit de Suomi NPP (dernière image au 02/11/2026), la glace de mer AMSR2
  (dernière image au 01/09/2025). Le panneau demandait « hier », GIBS répondait 404 et le panneau affichait un succès ;
- deux couches désactivées pointaient des produits servis en tuiles vectorielles (anomalies thermiques) ;
- la couche `gibs_viirs_ndvi` montrait des fausses couleurs M3-I3-M11, pas un NDVI ;
- aucune couche thermique (le thermique VIIRS I5 est servi sans compte, § 7.5 de l'audit) ;
- la date affichée était la date demandée, pas celle que GIBS sert : un NDVI de 16 jours demandé au 09/10 est l'image
  du 08/10, et la date était « ramenée » par une latence fixe, devinée par produit ;
- OpenStreetMap Standard, doublon extérieur du fond local, retiré à la décision Q4 de l'auteur (08/12/2026) ;
- les couches Copernicus étaient définies deux fois (catalogue et `routes.py`), et l'activation modifiait le catalogue
  partagé à travers une copie superficielle.

Valeurs d'entrée : relevées sur GIBS le 08/12/2026 entre 19:00 et 19:30 UTC (capacités WMTS EPSG:3857 et en-tête
`layer-time-actual` des tuiles). Les doublures (fausse session HTTP) prouvent la logique, pas ce que GIBS sert demain :
commande de contrôle au § 8.6 de l'audit.
"""

from datetime import datetime, timezone
from types import SimpleNamespace

import json
import pytest

from Flask.modules.satellite.services.gibs_service import GIBSService
from Flask.modules.satellite.services.layer_catalog import LayerCatalog

NOW = datetime(2026, 12, 8, 19, 30, tzinfo=timezone.utc)

# Produits dont GIBS ne sert plus d'images récentes : dernière date des capacités WMTS du 08/12/2026.
STOPPED = {
    'MODIS_Terra_CorrectedReflectance_TrueColor': '2026-12-02',
    'MODIS_Terra_CorrectedReflectance_Bands721': '2026-12-02',
    'MODIS_Terra_NDSI_Snow_Cover': '2026-12-02',
    'MODIS_Terra_Land_Surface_Temp_Day': '2026-12-02',
    'MODIS_Terra_Aerosol_Optical_Depth_3km': '2026-12-02',
    'MODIS_Terra_Water_Vapor_5km_Day': '2026-12-02',
    'MODIS_Terra_L3_NDVI_16Day': '2026-11-17',          # dernier composite de Terra, qui ne recevra plus d'images
    'VIIRS_SNPP_DayNightBand': '2026-11-02',
    'VIIRS_SNPP_DayNightBand_At_Sensor_Radiance': '2026-11-02',
    'AMSRU2_Sea_Ice_Concentration_12km': '2025-09-01',
}
VECTOR_ONLY = ('MODIS_Terra_Thermal_Anomalies_Day', 'VIIRS_NOAA20_Thermal_Anomalies_375m_Day')


@pytest.fixture
def catalog(monkeypatch):
    for var in ('COPERNICUS_CLIENT_ID', 'COPERNICUS_CLIENT_SECRET', 'COPERNICUS_WMS_INSTANCE_ID'):
        monkeypatch.delenv(var, raising=False)
    # l'instance vient du `.env`, comme sur le serveur : le code n'a plus de valeur par défaut (Q14)
    monkeypatch.setenv('COPERNICUS_WMS_INSTANCE_ID', 'instance-factice-du-test')
    return LayerCatalog()


def gibs_layers(catalog):
    return catalog.get_layers_by_type('gibs_wmts')


# ── Catalogue ────────────────────────────────────────────────────────────────────────────────────────────────────


def test_aucun_produit_arrete_ni_vectoriel_au_catalogue(catalog):
    products = {lid: layer['gibs_product'] for lid, layer in gibs_layers(catalog).items()}
    assert not {lid: p for lid, p in products.items() if p in STOPPED}
    assert not {lid: p for lid, p in products.items() if p.startswith(('MODIS_Terra_', 'VIIRS_SNPP_', 'AMSRU2_'))}
    assert not {lid: p for lid, p in products.items() if p in VECTOR_ONLY}
    # Plus de couche gardée « désactivée » à côté de son remplaçant
    assert not [lid for lid, layer in catalog.get_all_layers().items() if layer.get('disabled')]


def test_openstreetmap_retire_q4(catalog):
    layers = catalog.get_all_layers()
    assert 'osm_standard' not in layers
    assert not [lid for lid, layer in layers.items() if 'tile.openstreetmap.org' in str(layer.get('url_template', ''))]


def test_carte_thermique_viirs_i5_noaa20_et_noaa21_jour_et_nuit(catalog):
    thermal = {layer['gibs_product']: layer for layer in gibs_layers(catalog).values()
               if 'Brightness_Temp_BandI5' in layer['gibs_product']}
    assert set(thermal) == {f'VIIRS_NOAA{sat}_Brightness_Temp_BandI5_{period}'
                            for sat in ('20', '21') for period in ('Day', 'Night')}
    for layer in thermal.values():   # capacités du 08/12 : PNG, GoogleMapsCompatible_Level9, une image par jour
        assert (layer['gibs_format'], layer['gibs_tilematrixset'], layer['date_support']) == (
            'png', 'GoogleMapsCompatible_Level9', True)


def test_geostationnaires_a_la_derniere_image(catalog):
    geo = {layer['gibs_product']: layer for layer in gibs_layers(catalog).values() if layer.get('gibs_time_step')}
    assert set(geo) == {'GOES-East_ABI_FireTemp', 'GOES-West_ABI_FireTemp', 'Himawari_AHI_Band13_Clean_Infrared'}
    for product, layer in geo.items():
        assert layer['gibs_time_step'] == 'PT10M'
        assert layer['date_support'] is False          # pas de sélecteur de jour : la dernière image, datée à l'heure
    assert geo['GOES-East_ABI_FireTemp']['gibs_tilematrixset'] == 'GoogleMapsCompatible_Level7'
    assert geo['Himawari_AHI_Band13_Clean_Infrared']['gibs_tilematrixset'] == 'GoogleMapsCompatible_Level6'


def test_remplacants_des_couches_arretees(catalog):
    products = {layer['gibs_product'] for layer in gibs_layers(catalog).values()}
    assert {
        'VIIRS_NOAA21_CorrectedReflectance_TrueColor',        # MODIS Terra couleur naturelle
        'VIIRS_NOAA21_CorrectedReflectance_BandsM11-I2-I1',   # MODIS Terra 7-2-1
        'VIIRS_NOAA20_DayNightBand',                          # bande jour/nuit de Suomi NPP
        'GHRSST_L4_MUR_Sea_Ice_Concentration',                # glace de mer AMSR2
        'VIIRS_NOAA20_NDVI_8Day', 'VIIRS_NOAA20_NDSI_Snow_Cover', 'VIIRS_NOAA20_Land_Surface_Temp_Day',
        'VIIRS_NOAA20_AOD_Deep_Blue_Land_Ocean', 'MODIS_Aqua_Water_Vapor_5km_Day',
    } <= products


def test_un_identifiant_ndvi_montre_un_ndvi(catalog):
    """`gibs_viirs_ndvi` montrait des fausses couleurs : une étiquette dit la vérité (règle 5)."""
    for lid, layer in catalog.get_all_layers().items():
        if 'ndvi' in lid.lower():
            assert 'NDVI' in (layer.get('gibs_product') or layer.get('wms_layers') or ''), lid


def test_chaque_couche_gibs_datee_dit_son_delai_habituel(catalog):
    """Le délai au-delà duquel une série est dite en retard ou arrêtée remplace la « latence » fixe qui ramenait la date
    demandée sans le dire."""
    for lid, layer in gibs_layers(catalog).items():
        assert 'gibs_latency_days' not in layer, lid
        if layer.get('gibs_time_step'):
            assert isinstance(layer.get('gibs_max_age_hours'), (int, float)), lid
        elif layer.get('date_support'):
            assert isinstance(layer.get('gibs_max_age_days'), (int, float)), lid


# ── Date servie (GIBSService) ────────────────────────────────────────────────────────────────────────────────────


class FakeGibs:
    """Session HTTP réduite à `head` : réponses de GIBS par (produit, temps) pour la tuile 0/0/0."""

    def __init__(self, answers):
        self.answers = answers            # {(produit, temps): (statut, heure servie) | exception}
        self.calls = []

    def head(self, url, timeout=None):
        product, time = url.split('/best/')[1].split('/')[0], url.split('/default/')[1].split('/')[0]
        self.calls.append((product, time))
        answer = self.answers.get((product, time), (404, None))
        if isinstance(answer, Exception):
            raise answer
        status, actual = answer
        headers = {'layer-time-actual': actual} if actual else {}
        return SimpleNamespace(status_code=status, headers=headers)


def service(answers):
    session = FakeGibs(answers)
    return GIBSService(session=session, now=lambda: NOW), session


AQUA_NDVI = {'gibs_product': 'MODIS_Aqua_L3_NDVI_16Day', 'gibs_format': 'png', 'gibs_tilematrixset':
             'GoogleMapsCompatible_Level9', 'gibs_max_zoom': 9, 'date_support': True, 'gibs_max_age_days': 45}
N21_TC = {'gibs_product': 'VIIRS_NOAA21_CorrectedReflectance_TrueColor', 'gibs_format': 'jpg', 'gibs_tilematrixset':
          'GoogleMapsCompatible_Level9', 'gibs_max_zoom': 9, 'date_support': True, 'gibs_max_age_days': 3}
TERRA_TC = dict(N21_TC, gibs_product='MODIS_Terra_CorrectedReflectance_TrueColor')
GOES_E = {'gibs_product': 'GOES-East_ABI_FireTemp', 'gibs_format': 'png', 'gibs_tilematrixset':
          'GoogleMapsCompatible_Level7', 'gibs_max_zoom': 7, 'date_support': False, 'gibs_time_step': 'PT10M',
          'gibs_max_age_hours': 3}
BLACK_MARBLE = {'gibs_product': 'VIIRS_Black_Marble', 'gibs_format': 'png', 'gibs_tilematrixset':
                'GoogleMapsCompatible_Level8', 'gibs_max_zoom': 8, 'date_support': False}


def test_composite_la_date_servie_est_celle_de_gibs():
    """Relevé du 08/12 : NDVI Aqua de 16 jours demandé au 09/10/2026, GIBS sert l'image du 08/10."""
    gibs, _ = service({('MODIS_Aqua_L3_NDVI_16Day', 'default'): (200, '2026-11-09T00:00:00Z'),
                       ('MODIS_Aqua_L3_NDVI_16Day', '2026-10-09'): (200, '2026-10-08T00:00:00Z')})
    out = gibs.get_wmts_url_for_layer(AQUA_NDVI, '2026-10-09')
    assert (out['date'], out['requested_date'], out['served_check']) == ('2026-10-08', '2026-10-09', 'verified')
    assert '/default/2026-10-08/GoogleMapsCompatible_Level9/' in out['url_template']
    assert out['stale_series'] is False


def test_date_posterieure_a_la_derniere_image_sert_la_derniere_et_le_dit():
    """NDVI Aqua demandé au 07/12 : le dernier composite est celui du 09/11 (l'ancien code ramenait la date à J-60, au
    09/10, par une latence devinée)."""
    gibs, _ = service({('MODIS_Aqua_L3_NDVI_16Day', 'default'): (200, '2026-11-09T00:00:00Z')})
    out = gibs.get_wmts_url_for_layer(AQUA_NDVI, '2026-12-07')
    assert (out['date'], out['requested_date'], out['latest_date']) == ('2026-11-09', '2026-12-07', '2026-11-09')
    assert '/default/2026-11-09/' in out['url_template']


def test_sans_date_la_derniere_journee_complete():
    """Les produits de fauchée (VIIRS) servent dès le jour même une journée partielle : sans date demandée, le service
    prend la veille, sans dépasser la dernière image servie."""
    gibs, _ = service({('VIIRS_NOAA21_CorrectedReflectance_TrueColor', 'default'): (200, '2026-12-08T00:00:00Z'),
                       ('VIIRS_NOAA21_CorrectedReflectance_TrueColor', '2026-12-07'): (200, '2026-12-07T00:00:00Z')})
    out = gibs.get_wmts_url_for_layer(N21_TC)
    assert (out['date'], out['requested_date'], out['served_check']) == ('2026-12-07', None, 'verified')


def test_aucune_image_pour_la_date_demandee_est_un_echec_dit():
    gibs, _ = service({('VIIRS_NOAA21_CorrectedReflectance_TrueColor', 'default'): (200, '2026-12-08T00:00:00Z'),
                       ('VIIRS_NOAA21_CorrectedReflectance_TrueColor', '2022-06-01'): (404, None)})
    out = gibs.get_wmts_url_for_layer(N21_TC, '2022-06-01')     # NOAA-21 n'est servi que depuis le 10/02/2023
    assert out['error'] == 'no_data_for_date'
    assert (out['requested_date'], out['latest_date']) == ('2022-06-01', '2026-12-08')
    assert 'url_template' not in out
    assert '01/06/2022' in out['message'] and '08/12/2026' in out['message']


def test_serie_arretee_dite_avec_sa_derniere_date():
    """Terra : dernière image au 02/12/2026, six jours avant le relevé, pour un délai habituel de trois jours."""
    gibs, _ = service({('MODIS_Terra_CorrectedReflectance_TrueColor', 'default'): (200, '2026-12-02T00:00:00Z')})
    out = gibs.get_wmts_url_for_layer(TERRA_TC, '2026-12-07')
    assert (out['stale_series'], out['latest_date'], out['date']) == (True, '2026-12-02', '2026-12-02')


def test_geostationnaire_heure_de_la_derniere_image_dans_l_adresse():
    """GOES-Est, relevé du 08/12 : dernière image à 18:40 UTC. Une date seule ferait servir l'image de 00:00 UTC."""
    gibs, _ = service({('GOES-East_ABI_FireTemp', 'default'): (200, '2026-12-08T18:40:00Z')})
    out = gibs.get_wmts_url_for_layer(GOES_E, '2026-12-07')
    assert (out['time'], out['date'], out['served_check'], out['stale_series']) == (
        '2026-12-08T18:40:00Z', '2026-12-08', 'verified', False)
    assert '/default/2026-12-08T18:40:00Z/GoogleMapsCompatible_Level7/' in out['url_template']


def test_mosaique_annuelle_dit_son_annee():
    gibs, _ = service({('VIIRS_Black_Marble', 'default'): (200, '2016-01-01T00:00:00Z')})
    out = gibs.get_wmts_url_for_layer(BLACK_MARBLE)
    assert (out['date'], out['served_check']) == ('2016-01-01', 'verified')
    assert '/default/GoogleMapsCompatible_Level8/' in out['url_template']      # adresse sans date, comme avant


def test_gibs_injoignable_la_date_n_est_pas_dite_verifiee():
    gibs, _ = service({('MODIS_Aqua_L3_NDVI_16Day', 'default'): TimeoutError('délai dépassé')})
    out = gibs.get_wmts_url_for_layer(AQUA_NDVI, '2026-12-07')
    assert (out['served_check'], out['date'], out['latest_date']) == ('unverified', '2026-12-07', None)
    assert out['unverified_reason']
    assert out['stale_series'] is False                 # rien n'est affirmé sans réponse


def test_une_verification_par_produit_et_par_date_pendant_dix_minutes():
    gibs, session = service({('VIIRS_NOAA21_CorrectedReflectance_TrueColor', 'default'): (200, '2026-12-08T00:00:00Z'),
                             ('VIIRS_NOAA21_CorrectedReflectance_TrueColor', '2026-12-07'): (200, '2026-12-07T00:00:00Z')})
    gibs.get_wmts_url_for_layer(N21_TC, '2026-12-07')
    gibs.get_wmts_url_for_layer(N21_TC, '2026-12-07')
    assert len(session.calls) == 2


# ── Routes ───────────────────────────────────────────────────────────────────────────────────────────────────────


class _NoCache:
    def get(self, **kwargs):
        return None

    def set(self, **kwargs):
        pass


def blueprint_client(catalog, gibs=None, credentials=None):
    from flask import Flask
    from Flask.modules.satellite.routes import create_satellite_blueprint
    app = Flask(__name__)
    app.register_blueprint(create_satellite_blueprint(SimpleNamespace(cache_manager=_NoCache()), layer_catalog=catalog,
                                                      gibs_service=gibs, copernicus_credentials=credentials))
    return app.test_client()


def test_route_layer_url_aucune_image_pour_la_date(catalog):
    gibs, _ = service({('VIIRS_NOAA21_CorrectedReflectance_TrueColor', 'default'): (200, '2026-12-08T00:00:00Z'),
                       ('VIIRS_NOAA21_CorrectedReflectance_TrueColor', '2022-06-01'): (404, None)})
    lid = next(lid for lid, layer in gibs_layers(catalog).items()
               if layer['gibs_product'] == 'VIIRS_NOAA21_CorrectedReflectance_TrueColor')
    resp = blueprint_client(catalog, gibs).get(f'/satellite/api/layer-url/{lid}?date=2022-06-01')
    body = resp.get_json()
    assert resp.status_code == 404
    assert (body['success'], body['error_code'], body['latest_date']) == (False, 'no_data_for_date', '2026-12-08')


def test_route_layer_url_date_servie(catalog):
    gibs, _ = service({('MODIS_Aqua_L3_NDVI_16Day', 'default'): (200, '2026-11-09T00:00:00Z')})
    body = blueprint_client(catalog, gibs).get('/satellite/api/layer-url/gibs_aqua_ndvi?date=2026-12-07').get_json()
    assert body['success'] is True
    assert (body['date'], body['requested_date'], body['served_check']) == ('2026-11-09', '2026-12-07', 'verified')


def test_copernicus_une_seule_definition_et_catalogue_intact(catalog):
    """Activation au démarrage (identifiants fournis) : les couches servies sont celles du catalogue (nom, plage de
    zoom) ; le catalogue partagé garde son verrou (pas de modification à travers une copie superficielle). L'adresse WMS
    de l'instance ne sort plus (audit satellite 2.1, S13 : le serveur demande les tuiles ; avant, ce test vérifiait
    qu'elle était servie à tout visiteur)."""
    before = {lid: dict(layer) for lid, layer in catalog.get_all_layers().items() if lid.startswith('copernicus_')}
    assert len(before) == 5 and all(layer.get('disabled_until_auth') for layer in before.values())
    client = blueprint_client(catalog, credentials={'client_id': 'id-factice', 'client_secret': 'secret-factice'})
    raw = client.get('/satellite/api/layers?limit=200').get_data(as_text=True)
    served = json.loads(raw)['layers']
    assert catalog.copernicus_wms_base() not in raw and '/ogc/wms/' not in raw
    for lid, layer in before.items():
        got = served[lid]
        assert 'disabled_until_auth' not in got, lid
        assert (got['name'], got['min_zoom'], got['native_zoom']) == (layer['name'], layer['min_zoom'],
                                                                      layer['native_zoom']), lid
        assert 'max_zoom' not in got and 'wms_url' not in got, lid
    after = {lid: layer for lid, layer in catalog.get_all_layers().items() if lid.startswith('copernicus_')}
    assert after == before
    status = client.get('/satellite/api/advanced/status').get_json()
    assert (status['enabled'], status['copernicus_layers_count']) == (True, 5)
