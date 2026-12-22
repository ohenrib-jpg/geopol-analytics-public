"""
Radar NISAR (bande L, NASA-ISRO) dans le panneau, en affichage (audit satellite, piste « Ports » du § 7.4 ; décision Q10
de l'auteur du 08/12/2026 : essai NISAR approuvé ; S29, § 37 de l'audit).

Essai du 09/12/2026, sans compte :
- catalogue public d'ASF : produits GCOV sur l'emprise de mesure des 19 ports du moteur, depuis le 01/07/2026, 1,8 à
  3,8 passages tous les 12 jours selon le port ; Shanghai et Ningbo, deux traces (21:10 et 10:36 UTC) ;
- GIBS : couche `NISAR_L2_Geocoded_Polarimetric_Covariance`, jeu de tuiles Level13, PNG ; tuile pleine au zoom 12 sur
  Yangshan le 03/12 (passage de 10:36 UTC au catalogue), vide le 02/12 ; Singapour et Durban pleines le 02/12 ; une date
  sans image répond 404 (05/12 et 08/12), le temps par défaut donne le 07/12.

La couche est une image en fausses couleurs (composition de la NASA) : aucune valeur n'en est lue, elle n'a pas de
table de couleurs. Sur l'ancien code (`c28b06d`), ces tests échouent : la couche n'existe pas. La fausse session HTTP
prouve la logique, pas ce que GIBS sert : commande au § 8.6 de l'audit.
"""

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from Flask.modules.satellite.services.gibs_service import GIBSService
from Flask.modules.satellite.services.layer_catalog import LayerCatalog

LID = 'gibs_nisar_gcov'
PRODUCT = 'NISAR_L2_Geocoded_Polarimetric_Covariance'
NOW = datetime(2026, 12, 9, 18, 30, tzinfo=timezone.utc)


class FakeGibs:
    def __init__(self, answers, domain):
        self.answers, self.domain = answers, domain

    def head(self, url, timeout=None):
        product, time = url.split('/best/')[1].split('/')[0], url.split('/default/')[1].split('/')[0]
        status, actual = self.answers.get((product, time), (404, None))
        return SimpleNamespace(status_code=status, headers={'layer-time-actual': actual} if actual else {})

    def get(self, url, timeout=None):
        return SimpleNamespace(status_code=200, text=(
            '<Domains xmlns:ows="http://www.opengis.net/ows/1.1"><DimensionDomain>'
            f'<ows:Identifier>time</ows:Identifier><Domain>{self.domain}</Domain></DimensionDomain></Domains>'))


# Domaine relevé le 09/12/2026 (capacités WMTS de GIBS, EPSG:3857)
DOMAIN = ('2025-09-27/2025-09-27/P1D,2025-10-04/2025-10-04/P1D,2025-10-29/2026-03-01/P1D,2026-03-04/2026-04-12/P1D,'
          '2026-04-14/2026-07-27/P1D,2026-08-10/2026-11-15/P1D,2026-11-17/2026-11-28/P1D,2026-11-30/2026-12-04/P1D,'
          '2026-12-06/2026-12-07/P1D')


@pytest.fixture
def layer(monkeypatch):
    for var in ('COPERNICUS_CLIENT_ID', 'COPERNICUS_CLIENT_SECRET', 'COPERNICUS_WMS_INSTANCE_ID'):
        monkeypatch.delenv(var, raising=False)
    return LayerCatalog().get_all_layers()[LID]


def test_la_couche_est_au_catalogue_telle_que_gibs_la_sert(layer):
    assert (layer['gibs_product'], layer['gibs_tilematrixset'], layer['gibs_format']) == (
        PRODUCT, 'GoogleMapsCompatible_Level13', 'png')
    assert layer['type'] == 'gibs_wmts' and layer['requires_auth'] is False
    assert layer['native_zoom'] == layer['gibs_max_zoom'] == 13 and layer['min_zoom'] == 6
    assert layer['date_support'] is True and isinstance(layer['gibs_max_age_days'], int)
    assert 'NISAR' in layer['attribution'] and 'ASF' in layer['attribution']


def test_une_image_en_fausses_couleurs_ne_se_lit_pas_en_valeurs(layer):
    assert 'gibs_colormap' not in layer                       # aucune table : le clic ne donne aucune valeur (S24)
    d = layer['description']
    assert 'fausses couleurs' in d.lower() and 'aucune valeur' in d
    assert 'zone vide' in d and 'acquis' in d and '12 jours' in d    # une trace tous les 12 jours ; vide = non acquis


def test_une_date_sans_image_n_affiche_rien_et_le_dit(layer):
    """05/12 : hors du domaine servi (GIBS répond 404) ; le panneau ne met pas une autre date à sa place."""
    gibs = GIBSService(session=FakeGibs({(PRODUCT, 'default'): (200, '2026-12-07T00:00:00Z')}, DOMAIN),
                       now=lambda: NOW)
    out = gibs.get_wmts_url_for_layer(layer, date='2026-12-05')
    assert out.get('error') == 'no_data_for_date' and out['latest_date'] == '2026-12-07'


def test_sans_date_la_derniere_image_servie_est_datee(layer):
    gibs = GIBSService(session=FakeGibs({(PRODUCT, 'default'): (200, '2026-12-07T00:00:00Z')}, DOMAIN),
                       now=lambda: NOW)
    out = gibs.get_wmts_url_for_layer(layer)
    assert (out['date'], out['served_check'], out['stale_series']) == ('2026-12-07', 'verified', False)
    assert out['first_date'] == '2025-09-27'
