"""
Nouvelles couches GIBS sans clé (audit satellite du 07/12/2026, feuille de route 3.5 ; S21, § 29 de l'audit).

Essais du 09/12/2026 sur des tuiles réelles (capacités WMTS EPSG:3857, en-tête `layer-time-actual`, tables de couleurs
officielles de GIBS) :
- inondations VIIRS NOAA-20 + NOAA-21 sur trois jours : image servie au 07/12, quatre classes (inondation, inondation
  récurrente, eau habituelle, données insuffisantes) ;
- OPERA DIST-ALERT (30 m) : tuiles pleines au zoom 12 en Rondônia le 07/12 et dans l'est de l'Ukraine les 03 et 05/12,
  vides le 07/12 en Ukraine (pas d'acquisition ce jour-là) ;
- HLS Sentinel-2 et Landsat (30 m) : vides sur Paris les 02, 05 et 07/12, pleines en Rondônia (S30 le 07/12, L30 le
  06/12) : une date ne montre que les fauchées du jour ;
- IMERG quotidien (dernière image au 08/12), SO₂ OMPS NOAA-20 de la couche limite (07/12) ;
- densité de population GPW 2020 : GIBS la sert au temps fictif 2899-12-31. Sur l'ancien code, une mosaïque prenait le
  temps servi pour sa date : le panneau aurait dit « mosaïque de 2899 ».

Sur l'ancien code (`455c8b9`), les six tests de ce fichier échouent ; celui de Black Marble seulement parce que le
champ `vintage_label` n'existait pas : la date de cette mosaïque y était déjà juste (garde-fou). Les doublures
(fausse session HTTP) prouvent la logique, pas ce que GIBS sert : commandes au § 8.6.
"""

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from Flask.modules.satellite.services.gibs_service import GIBSService
from Flask.modules.satellite.services.layer_catalog import LayerCatalog

NOW = datetime(2026, 12, 9, 11, 40, tzinfo=timezone.utc)

# Relevé du 09/12/2026 : produit → (TileMatrixSet, format, date servie ou None pour une référence statique)
TRIED = {
    'gibs_viirs_flood_3day': ('VIIRS_Combined_Flood_3-Day', 'GoogleMapsCompatible_Level9', 'png', True),
    'gibs_opera_dist_alert': ('OPERA_L3_DIST-ALERT-HLS_Color_Index', 'GoogleMapsCompatible_Level12', 'png', True),
    'gibs_hls_s30': ('HLS_S30_Nadir_BRDF_Adjusted_Reflectance', 'GoogleMapsCompatible_Level12', 'png', True),
    'gibs_hls_l30': ('HLS_L30_Nadir_BRDF_Adjusted_Reflectance', 'GoogleMapsCompatible_Level12', 'png', True),
    'gibs_imerg_precipitation': ('IMERG_Precipitation_Rate', 'GoogleMapsCompatible_Level6', 'png', True),
    'gibs_omps_n20_so2_pbl': ('OMPS_NOAA20_SO2_Planetary_Boundary_Layer', 'GoogleMapsCompatible_Level6', 'png', True),
    'gibs_gpw_population_2020': ('GPW_Population_Density_2020', 'GoogleMapsCompatible_Level7', 'png', False),
}


class FakeGibs:
    """Session HTTP réduite à `head` et `get` : réponses de GIBS par (produit, temps) pour la tuile 0/0/0."""

    def __init__(self, answers, domain=None):
        self.answers, self.domain = answers, domain

    def head(self, url, timeout=None):
        product, time = url.split('/best/')[1].split('/')[0], url.split('/default/')[1].split('/')[0]
        status, actual = self.answers.get((product, time), (404, None))
        return SimpleNamespace(status_code=status, headers={'layer-time-actual': actual} if actual else {})

    def get(self, url, timeout=None):
        if self.domain is None:
            return SimpleNamespace(status_code=404, text='')
        return SimpleNamespace(status_code=200, text=(
            '<Domains xmlns:ows="http://www.opengis.net/ows/1.1"><DimensionDomain>'
            f'<ows:Identifier>time</ows:Identifier><Domain>{self.domain}</Domain></DimensionDomain></Domains>'))


@pytest.fixture
def layers(monkeypatch):
    for var in ('COPERNICUS_CLIENT_ID', 'COPERNICUS_CLIENT_SECRET', 'COPERNICUS_WMS_INSTANCE_ID'):
        monkeypatch.delenv(var, raising=False)
    return LayerCatalog().get_all_layers()


def test_les_couches_essayees_sont_au_catalogue_telles_que_gibs_les_sert(layers):
    for lid, (product, tms, fmt, dated) in TRIED.items():
        layer = layers[lid]
        assert (layer['gibs_product'], layer['gibs_tilematrixset'], layer['gibs_format']) == (product, tms, fmt), lid
        assert layer['type'] == 'gibs_wmts' and layer['requires_auth'] is False, lid
        assert layer['native_zoom'] == layer['gibs_max_zoom'] == int(tms.rsplit('Level', 1)[1]), lid
        assert layer['date_support'] is dated, lid
        if dated:
            assert isinstance(layer.get('gibs_max_age_days'), int), lid


def test_les_descriptions_disent_ce_qu_une_zone_vide_ou_une_tache_ne_prouve_pas(layers):
    # 30 m : une date ne montre que les acquisitions du jour ; une zone vide n'a pas été observée
    for lid in ('gibs_opera_dist_alert', 'gibs_hls_s30', 'gibs_hls_l30'):
        assert 'zone vide' in layers[lid]['description'] and 'acquis' in layers[lid]['description'], lid
    # Une perturbation n'a pas de cause attribuée ; une ombre de nuage peut passer pour une inondation
    assert 'sans cause attribuée' in layers['gibs_opera_dist_alert']['description']
    assert 'ombres de nuages' in layers['gibs_viirs_flood_3day']['description']
    # Données Copernicus modifiées : attribution du produit Sentinel-2 harmonisé
    assert 'Copernicus Sentinel' in layers['gibs_hls_s30']['attribution']


def test_gpw_sa_date_est_son_millesime_jamais_le_temps_fictif_de_gibs(layers):
    gpw = layers['gibs_gpw_population_2020']
    gibs = GIBSService(session=FakeGibs({('GPW_Population_Density_2020', 'default'): (200, '2899-12-31T00:00:00Z')}),
                       now=lambda: NOW)
    out = gibs.get_wmts_url_for_layer(gpw)
    assert out['served_check'] == 'verified'
    assert out['date'] is None                                   # avant : '2899-12-31', « mosaïque de 2899 »
    assert out['latest_date'] is None
    assert out['vintage_label'].startswith('estimation pour 2020')
    assert out['url_template'].endswith('/GPW_Population_Density_2020/default/GoogleMapsCompatible_Level7/'
                                        '{z}/{y}/{x}.png')


def test_mosaique_sans_millesime_au_temps_fictif_reste_non_datee():
    undated = {'gibs_product': 'Some_Static_Layer', 'gibs_format': 'png', 'gibs_tilematrixset':
               'GoogleMapsCompatible_Level7', 'gibs_max_zoom': 7, 'date_support': False}
    gibs = GIBSService(session=FakeGibs({('Some_Static_Layer', 'default'): (200, '2899-12-31T00:00:00Z')}),
                       now=lambda: NOW)
    out = gibs.get_wmts_url_for_layer(undated)
    assert (out['served_check'], out['date'], out['latest_date'], out['vintage_label']) == (
        'verified', None, None, None)


def test_black_marble_garde_l_annee_de_sa_mosaique(layers):
    """Garde-fou : un temps servi plausible (2016-01-01) reste la date de la mosaïque, comme avant."""
    gibs = GIBSService(session=FakeGibs({('VIIRS_Black_Marble', 'default'): (200, '2016-01-01T00:00:00Z')}),
                       now=lambda: NOW)
    out = gibs.get_wmts_url_for_layer(layers['gibs_viirs_nightlights'])
    assert (out['served_check'], out['date'], out['vintage_label']) == ('verified', '2016-01-01', None)


def test_hls_servi_deux_jours_apres_le_passage_n_est_pas_dit_en_retard(layers):
    """Relevé du 09/12 : dernière image HLS au 07/12 (servie 2 à 4 jours après le passage, selon la NASA)."""
    gibs = GIBSService(session=FakeGibs(
        {('HLS_S30_Nadir_BRDF_Adjusted_Reflectance', 'default'): (200, '2026-12-07T00:00:00Z')},
        domain='2015-11-28/2015-12-11/P1D,2026-03-02/2026-12-07/P1D'), now=lambda: NOW)
    out = gibs.get_wmts_url_for_layer(layers['gibs_hls_s30'])            # demandé : la veille, 08/12
    assert (out['date'], out['requested_date'], out['served_check']) == ('2026-12-07', None, 'verified')
    assert out['first_date'] == '2015-11-28'
    assert out['stale_series'] is False
