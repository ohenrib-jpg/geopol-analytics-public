"""
Millésimes Sentinel-2 cloudless d'EOX (audit satellite du 07/12/2026, feuille de route 3.3 ; PR S20).

Constats sur l'ancien code (`f44129d`) : le panneau n'offrait qu'une mosaïque, celle de 2023, sous le nom « Sentinel-2
Cloudless Mosaic », sans année. Une mosaïque annuelle est une référence statique : elle porte son millésime (règle 2 de
REGLES_DU_PROJET.md). L'attribution se réduisait à « © EOX IT Services GmbH », sans la licence que la mosaïque impose.

Relevé du 09/12/2026 dans les capacités WMTS d'EOX (`tiles.maps.eox.at/wmts/1.0.0/WMTSCapabilities.xml`) : millésimes
2016 (`s2cloudless`) et 2017 à 2025 (`s2cloudless-AAAA`), en EPSG:3857 ; 2016 et 2017 sous CC BY 4.0, 2018 à 2025 sous
CC BY-NC-SA 4.0 (usage non commercial ; le site l'est, décision Q6 de l'auteur du 08/12/2026) ; le millésime 2018
« contient des données Sentinel modifiées de 2017 et 2018 ». Une tuile du zoom 10 sur Paris, demandée pour chacun des
dix millésimes, est servie (16 à 27 ko), différente des neuf autres.

Les tests lisent le catalogue réel ; ils ne vérifient pas ce qu'EOX sert : commande de contrôle au § 8.6 de l'audit.
"""

from types import SimpleNamespace

from flask import Flask

from Flask.cache_manager import CacheManager
from Flask.modules.satellite.routes import create_satellite_blueprint
from Flask.modules.satellite.services.layer_catalog import LayerCatalog

EOX = 'https://tiles.maps.eox.at/wmts/1.0.0/'
YEARS = list(range(2025, 2015, -1))                       # du plus récent au plus ancien


def _layer():
    return LayerCatalog().get_all_layers()['s2cloudless']


def test_chaque_millesime_de_2016_a_2025_est_offert_le_plus_recent_par_defaut():
    layer = _layer()
    vintages = layer.get('vintages')
    assert vintages, "une seule mosaïque, celle de 2023, sans année"
    assert [v['year'] for v in vintages] == YEARS
    assert layer['vintage'] == 2025
    assert layer['url_template'] == vintages[0]['url_template']
    assert layer['attribution'] == vintages[0]['attribution']


def test_chaque_millesime_pointe_sa_mosaique_chez_eox():
    for v in _layer()['vintages']:
        eox_layer = 's2cloudless' if v['year'] == 2016 else f"s2cloudless-{v['year']}"
        assert v['url_template'] == f'{EOX}{eox_layer}_3857/default/GoogleMapsCompatible/{{z}}/{{y}}/{{x}}.jpg', v


def test_licence_et_attribution_propres_a_chaque_millesime():
    for v in _layer()['vintages']:
        free = v['year'] <= 2017
        assert v['license'] == ('CC BY 4.0' if free else 'CC BY-NC-SA 4.0'), v['year']
        assert v['license_url'] == ('https://creativecommons.org/licenses/by/4.0/' if free
                                    else 'https://creativecommons.org/licenses/by-nc-sa/4.0/')
        attribution = v['attribution']
        assert f"EOxCloudless {v['year']}" in attribution
        assert 'EOX IT Services GmbH' in attribution
        assert f"Copernicus Sentinel data {v['data_years']}" in attribution
        assert v['license_url'] in attribution and v['license'] in attribution
    by_year = {v['year']: v for v in _layer()['vintages']}
    assert by_year[2018]['data_years'] == '2017 & 2018'      # relevé d'EOX : le millésime 2018 mêle deux années
    assert by_year[2024]['data_years'] == '2024'


def test_le_nom_dit_une_mosaique_annuelle_et_pas_l_etat_actuel():
    layer = _layer()
    assert 'mosaïque annuelle' in layer['name']
    assert 'Cloudless Mosaic' not in layer['name']


def test_l_api_sert_les_millesimes_au_panneau(tmp_path):
    app = Flask(__name__)
    cache = CacheManager(cache_dir=tmp_path, use_redis=False)          # le limiteur de débit du module en a besoin
    deps = SimpleNamespace(cache_manager=cache)
    app.register_blueprint(create_satellite_blueprint(deps, layer_catalog=LayerCatalog()))
    body = app.test_client().get('/satellite/api/layers?limit=200').get_json()
    layer = body['layers']['s2cloudless']
    assert [v['year'] for v in layer['vintages']] == YEARS
    assert layer['vintage'] == 2025
