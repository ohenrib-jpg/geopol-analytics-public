"""
Catalogue des couches du panneau satellite (audit satellite du 07/12/2026, PR S2 : 1.1 et 1.2).

Constats sur l'ancien catalogue : deux fonds CartoDB encore proposés alors que le fond local (fichier PMTiles du serveur)
les remplace, sous un commentaire qui les disait retirés ; une seule limite par couche, `max_zoom`, que le panneau passait
à Leaflet comme `maxZoom` (au-delà, la couche disparaît, ou la carte est bridée à ce niveau avec le fond local) ;
`min_zoom` posé par type (3 pour tout GIBS, 5 pour l'imagerie XYZ, rien pour FIRMS, GEBCO et WorldCover).

Ces tests lisent le vrai catalogue, sans réseau (sans identifiants Copernicus, le test de connexion n'appelle rien). Ils
vérifient sa cohérence avec les jeux de tuiles qu'il déclare (niveau du `TileMatrixSet` GIBS, résolution des couches
rendues à la demande) et les plages de l'annexe A de l'audit, retenues par l'auteur comme point de départ. Ce que servent
réellement les sources ne se prouve pas ici : contrôle sur le site, § 8.6 de l'audit.

PR S5 (couches mortes, doublons, Q4) : le contenu du catalogue change, pas la règle des plages. OpenStreetMap Standard
est retiré ; les couches GIBS mortes (MODIS Terra, VIIRS SNPP, AMSR2) sont remplacées par des produits vivants, essayés
sur des tuiles réelles le 08/12/2026 (test_gibs_live_products.py). D'où 22 couches GIBS et 40 couches servies.

S21 (3.5) : sept couches GIBS sans clé ajoutées après essai le 09/12/2026 (test_gibs_new_products.py) : 29 couches
GIBS, 49 couches servies. S29 (piste « Ports ») : radar NISAR, essayé le 09/12/2026 (test_gibs_nisar.py) : 30 couches
GIBS, 50 couches servies.
"""

import math
import re
from types import SimpleNamespace

import pytest

from Flask.modules.satellite.services.layer_catalog import LayerCatalog

PMTILES = '/static/data/basemap.pmtiles'

# Annexe A de l'audit : couche → (min_zoom, native_zoom). None : pas de dernier niveau servi (points FIRMS ; fond
# PMTiles, dont la bibliothèque lit le niveau maximal dans le fichier lui-même).
EXPECTED = {
    # Imagerie XYZ : tuiles pré-calculées jusqu'au niveau servi
    'google_satellite': (5, 20), 'google_hybrid': (5, 20), 'esri_world_imagery': (5, 19), 's2cloudless': (5, 15),
    # Fonds : le fond local (sombre, clair) et deux fonds extérieurs (Q4 : OpenStreetMap retiré, doublon du fond local ;
    # OpenTopoMap porte le relief, absent du fichier local)
    'geopol_local': (0, None), 'geopol_local_light': (0, None),
    'esri_world_topomap': (0, 18), 'opentopomap': (0, 17),
    # Feux FIRMS (3.6) : la couche de 24 h démarre au zoom 3 sur la grille du serveur ; les couches sans grille
    # (MODIS, cinq jours), qui dessinent les détections une à une, au zoom 5
    'nasa_firms': (5, None), 'nasa_firms_viirs': (3, None), 'nasa_firms_viirs_5d': (5, None),
    # Points chauds EUMETView (0.9) : SLSTR au zoom 3 (7 606 détections en 24 h dans le monde, sur un canevas), MTG au
    # zoom 5 (7 525 en une heure sur le disque, de nuit) ; relevés du 08/12/2026
    'eumetview_slstr_frp': (3, None), 'eumetview_mtg_frp': (5, None),
    # Rendus à la demande. WorldCover : la source (Planetary Computer) ne sert rien sous le zoom 6 (400, relevé du
    # 08/12/2026, audit satellite 0.7)
    'gebco_bathymetry': (2, 8), 'esa_worldcover': (6, 14),
    # GIBS : le natif est le niveau du jeu de tuiles (vérifié plus bas)
    'gibs_viirs_n21_truecolor': (3, 9), 'gibs_viirs_truecolor': (3, 9), 'gibs_aqua_truecolor': (3, 9),
    'gibs_viirs_n21_m11i2i1': (3, 9), 'gibs_viirs_falsecolor': (3, 9),
    'gibs_viirs_n21_i5_night': (3, 9), 'gibs_viirs_n21_i5_day': (3, 9),
    'gibs_viirs_n20_i5_night': (3, 9), 'gibs_viirs_n20_i5_day': (3, 9),
    # Géostationnaires : jeux de tuiles Level7 (GOES) et Level6 (Himawari), départ au zoom 2
    'gibs_goes_east_firetemp': (2, 7), 'gibs_goes_west_firetemp': (2, 7), 'gibs_himawari_ir': (2, 6),
    'gibs_viirs_n20_dnb': (3, 7), 'gibs_viirs_nightlights': (2, 8),
    'gibs_viirs_n20_ndvi': (3, 8), 'gibs_aqua_ndvi': (3, 9), 'gibs_viirs_n20_snow': (3, 8),
    'gibs_viirs_n20_lst_day': (3, 7), 'gibs_viirs_n20_aod': (2, 6), 'gibs_aqua_water_vapor': (2, 6),
    'gibs_ghrsst_sst': (2, 7), 'gibs_ghrsst_sea_ice': (2, 7),
    # Ajouts de 3.5 (S21), essayés le 09/12/2026 : 30 m (Level12) au zoom 5 pour les alertes OPERA, 6 pour l'imagerie
    # HLS (une date ne couvre que les fauchées du jour) ; inondations au zoom 3 ; produits à 11-25 km et GPW au zoom 2
    'gibs_viirs_flood_3day': (3, 9), 'gibs_opera_dist_alert': (5, 12), 'gibs_hls_s30': (6, 12), 'gibs_hls_l30': (6, 12),
    'gibs_imerg_precipitation': (2, 6), 'gibs_omps_n20_so2_pbl': (2, 6), 'gibs_gpw_population_2020': (2, 7),
    # S29 : radar NISAR, jeu Level13 (15,5 m), départ au zoom 6 (traces de plusieurs centaines de km)
    'gibs_nisar_gcov': (6, 13),
    # Copernicus Sentinel-2 : bandes à 10 m (zoom 14) ; SWIR et indice d'humidité (B8A, B11) à 20 m (zoom 13)
    'copernicus_s2_truecolor': (10, 14), 'copernicus_s2_ndvi': (10, 14), 'copernicus_s2_falsecolor': (10, 14),
    'copernicus_s2_moisture': (10, 13), 'copernicus_s2_swir': (10, 13),
}

MAP_MAX_ZOOM = 18          # maximum d'affichage commun de la carte (annexe A)
EQUATOR_M_PER_PX_Z0 = 156543.03392804097   # résolution au sol d'une tuile de 256 px au zoom 0, à l'équateur (EPSG:3857)


@pytest.fixture
def catalog(monkeypatch):
    for var in ('COPERNICUS_CLIENT_ID', 'COPERNICUS_CLIENT_SECRET'):
        monkeypatch.delenv(var, raising=False)
    return LayerCatalog()


def served(layers):
    """Couches que /satellite/api/layers sert (les couches désactivées en sont exclues)."""
    return {lid: layer for lid, layer in layers.items() if not layer.get('disabled', False)}


def test_aucun_fond_cartodb(catalog):
    layers = catalog.get_all_layers()
    assert not [lid for lid in layers if 'carto' in lid.lower()]
    assert not [lid for lid, layer in layers.items()
                if 'cartocdn' in str(layer.get('url_template', '')) or layer.get('provider') == 'CartoDB']


def test_fonds_locaux_sombre_et_clair_tires_du_fichier_du_serveur(catalog):
    layers = catalog.get_all_layers()
    local = {lid: layer for lid, layer in layers.items() if layer.get('pmtiles_url')}
    assert {lid: (layer['pmtiles_url'], layer['flavor']) for lid, layer in local.items()} == {
        'geopol_local': (PMTILES, 'dark'), 'geopol_local_light': (PMTILES, 'light')}
    assert [lid for lid, layer in layers.items() if layer.get('default')] == ['geopol_local']
    assert all(layer['category'] == 'basemap' and not layer['requires_auth'] for layer in local.values())


def test_plages_de_l_annexe_a_pour_chaque_couche_servie(catalog):
    layers = served(catalog.get_all_layers())
    assert set(layers) == set(EXPECTED)                  # 50 couches servies : ni oubli ni couche sans plage
    got = {lid: (layer.get('min_zoom'), layer.get('native_zoom')) for lid, layer in layers.items()}
    assert got == EXPECTED


def test_une_seule_limite_fine_par_couche(catalog):
    """`max_zoom` (passé tel quel à Leaflet comme maxZoom, la cause du défaut) ne décrit plus aucune couche : le dernier
    niveau servi est `native_zoom`, le maximum d'affichage est celui de la carte."""
    for lid, layer in catalog.get_all_layers().items():
        assert 'max_zoom' not in layer, lid
        assert isinstance(layer.get('min_zoom'), int), lid
        native = layer.get('native_zoom')
        assert native is None or (isinstance(native, int) and native >= layer['min_zoom']), lid
        assert layer['min_zoom'] <= MAP_MAX_ZOOM, lid


def test_gibs_natif_egal_au_niveau_du_jeu_de_tuiles(catalog):
    """GIBS répond 400 au-delà du dernier niveau de son TileMatrixSet (essai du 07/12/2026, niveau 10 d'un jeu Level9) :
    le natif est ce niveau, pour chaque couche et dans l'index des produits que lit /map."""
    gibs = catalog.get_layers_by_type('gibs_wmts')
    assert len(gibs) == 30
    for lid, layer in gibs.items():
        level = int(re.fullmatch(r'GoogleMapsCompatible_Level(\d+)', layer['gibs_tilematrixset']).group(1))
        assert layer['native_zoom'] == layer['gibs_max_zoom'] == level, lid
        assert catalog.get_gibs_products()[layer['gibs_product']]['max_zoom'] == level, lid


def test_couches_rendues_a_la_demande_natif_a_leur_resolution(catalog):
    """Une couche WMS se rend à toute échelle : son natif est le zoom dont le pixel au sol (à l'équateur) est le plus
    proche de sa résolution (10 m → 14, 20 m → 13)."""
    checked = 0
    for lid, layer in catalog.get_all_layers().items():
        if layer.get('type') not in ('wms', 'wms_proxy', 'pc_mosaic') or not layer.get('resolution'):
            continue
        res_m = float(re.fullmatch(r'(\d+(?:\.\d+)?)m', layer['resolution']).group(1))
        assert layer['native_zoom'] == round(math.log2(EQUATOR_M_PER_PX_Z0 / res_m)), lid
        checked += 1
    assert checked == 6                                  # cinq couches Sentinel-2 et WorldCover


def test_couches_eos_meme_schema(monkeypatch):
    """Les couches EOS (ajoutées au catalogue quand une clé EOS est configurée) suivent le même schéma."""
    from Flask.modules.satellite.connectors.eos_connector import EOSConnector
    layers = EOSConnector(api_key='cle-factice').get_layer_catalog()
    assert layers
    for lid, layer in layers.items():
        assert 'max_zoom' not in layer, lid
        res_m = float(layer['resolution'].rstrip('m'))
        assert layer['native_zoom'] == round(math.log2(EQUATOR_M_PER_PX_Z0 / res_m)), lid
        assert layer['min_zoom'] <= layer['native_zoom'], lid


# ── Routes du panneau ────────────────────────────────────────────────────────────────────────────────────────────


class _NoCache:
    def get(self, **kwargs):
        return None

    def set(self, **kwargs):
        pass


@pytest.fixture
def client(catalog):
    from flask import Flask
    from Flask.modules.satellite.routes import create_satellite_blueprint
    app = Flask(__name__)
    app.register_blueprint(create_satellite_blueprint(SimpleNamespace(cache_manager=_NoCache()), layer_catalog=catalog))
    return app.test_client()


def test_api_layers_sans_cartodb_avec_les_deux_fonds_locaux(client):
    body = client.get('/satellite/api/layers?limit=200').get_json()
    assert body['success'] is True
    assert body['pagination']['total'] == len(EXPECTED) == 50
    assert not [lid for lid in body['layers'] if 'carto' in lid]
    assert body['layers']['geopol_local_light']['flavor'] == 'light'


def test_api_layer_url_dit_la_plage_sans_valeur_par_defaut(client):
    """L'ancienne route répondait `max_zoom` = 19 (ou 18) pour toute couche qui n'en déclarait pas : une limite inventée.
    Elle répond désormais la plage du catalogue ; un natif inconnu reste absent (None)."""
    xyz = client.get('/satellite/api/layer-url/opentopomap').get_json()
    assert (xyz['min_zoom'], xyz['native_zoom']) == (0, 17)
    assert 'max_zoom' not in xyz
    local = client.get('/satellite/api/layer-url/geopol_local_light').get_json()
    assert local['type'] == 'pmtiles' and local['url'] == PMTILES
    assert (local['min_zoom'], local['native_zoom']) == (0, None)
    assert 'max_zoom' not in local


def test_grille_des_feux_seulement_pour_la_couche_de_meme_source_et_meme_fenetre(catalog):
    """Audit satellite 3.6 : la grille du monde (firms_grid.py) porte NOAA-20 et NOAA-21 sur 24 h. Une couche qui la
    montre aux petits zooms doit lire la même chose aux grands ; une autre couche (MODIS, cinq jours) ne la montre pas."""
    from Flask.modules.satellite.firms_grid import build_world_grid
    from Flask.modules.satellite.services.firms_service import DEFAULT_SOURCES

    class Spy:
        def get_active_fires(self, bbox, days, source=None, **kwargs):
            self.days, self.source = days, source
            return {'success': False, 'features': [], 'error': 'doublure', 'metadata': {}}
    spy = Spy()
    build_world_grid(spy)                                   # ce que la tâche du serveur demande à FIRMS
    layers = served(catalog.get_all_layers())
    gridded = {lid for lid, layer in layers.items() if layer.get('firms_grid')}
    assert gridded == {'nasa_firms_viirs'}
    layer = layers['nasa_firms_viirs']
    assert tuple(layer['firms_api_source'].split(',')) == tuple(spy.source) == DEFAULT_SOURCES
    assert layer['firms_days'] == spy.days == 1
    # Départ sur la grille, détections une à une plus haut : le départ est sous le seuil des points
    assert layer['min_zoom'] < layer['firms_points_min_zoom'] == 7
