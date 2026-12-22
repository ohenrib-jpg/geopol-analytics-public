"""
Connector EOS LandViewer — Couches satellite via WMS EOS.

EOS LandViewer fournit un accès WMS gratuit à :
- Sentinel-2 (10m, multispectral)
- Landsat 8/9 (30m, multispectral)
- CBERS-4 (20m)

L'API key est gratuite sur : https://eos.com/landviewer/

Configuration (.env) :
    EOS_API_KEY=<clé API>
"""

import os
import logging
from typing import Dict, Optional

import requests

logger = logging.getLogger(__name__)


class EOSConnector:
    """
    Gestionnaire des couches satellite EOS LandViewer.

    Utilise l'API WMS d'EOS pour fournir des couches satellite
    avec support d'indices spectraux pré-calculés.
    """

    BASE_WMS_URL = "https://api-connect.eos.com/api/gis/wms"

    # Produits disponibles via EOS WMS
    PRODUCTS = {
        'sentinel2': {
            'name': 'Sentinel-2 L2A',
            'resolution': '10m',
            'revisit': '5 jours',
            'bands': ['B02', 'B03', 'B04', 'B08', 'B11', 'B12'],
        },
        'landsat8': {
            'name': 'Landsat 8 OLI',
            'resolution': '30m',
            'revisit': '16 jours',
            'bands': ['B2', 'B3', 'B4', 'B5', 'B6', 'B7'],
        },
        'landsat9': {
            'name': 'Landsat 9 OLI-2',
            'resolution': '30m',
            'revisit': '16 jours',
            'bands': ['B2', 'B3', 'B4', 'B5', 'B6', 'B7'],
        },
    }

    def __init__(self, api_key: Optional[str] = None):
        """
        Initialise le connecteur EOS.

        Args:
            api_key: Clé API EOS. Si None, lit depuis EOS_API_KEY env var.
        """
        self.api_key = api_key or os.environ.get('EOS_API_KEY', '')
        self.enabled = bool(self.api_key)
        self._session = requests.Session()
        self._session.headers.update({
            'Accept': 'application/json',
            'User-Agent': 'GEOPOL-Analytics/1.0'
        })

        if self.enabled:
            logger.info("[EOS] Connecteur initialise avec API key")
        else:
            logger.info("[EOS] Pas de API key — couches EOS desactivees")

    def is_available(self) -> bool:
        """Retourne True si le connecteur est configuré et utilisable."""
        return self.enabled

    def get_wms_url(self, product: str = 'sentinel2') -> str:
        """
        Retourne l'URL WMS de base pour un produit donné.

        Args:
            product: Identifiant du produit (sentinel2, landsat8, landsat9)

        Returns:
            URL WMS complète avec API key
        """
        return f"{self.BASE_WMS_URL}/{self.api_key}"

    def get_layer_catalog(self) -> Dict[str, Dict]:
        """
        Retourne les définitions de couches EOS pour le catalogue.

        Returns:
            Dictionnaire de couches indexées par ID
        """
        if not self.enabled:
            return {}

        wms_base = self.get_wms_url()

        layers = {
            # Sentinel-2 True Color via EOS
            'eos_s2_truecolor': {
                'name': 'EOS Sentinel-2 True Color',
                'description': 'Imagerie Sentinel-2 couleurs naturelles via EOS LandViewer',
                'type': 'wms_proxy', 'category': 'satellite',
                'use_case': ['observation', 'general', 'copernicus'],
                'requires_auth': True,
                'wms_url': wms_base,
                'wms_layers': 'sentinel_2_l2a',
                'wms_version': '1.1.1',
                'wms_format': 'image/png',
                'attribution': '© EOS Data Analytics / Copernicus Sentinel',
                'resolution': '10m', 'coverage': 'Global',
                'min_zoom': 10, 'native_zoom': 14,  # 10 m
                'use_proxy': True, 'proxy_layer_id': 'eos_s2_truecolor',
                'eos_product': 'sentinel2',
            },
            # Sentinel-2 NDVI via EOS
            'eos_s2_ndvi': {
                'name': 'EOS Sentinel-2 NDVI',
                'description': 'Indice de végétation NDVI pré-calculé via EOS (Sentinel-2)',
                'type': 'wms_proxy', 'category': 'thematic',
                'use_case': ['environment', 'agriculture', 'copernicus'],
                'requires_auth': True,
                'wms_url': wms_base,
                'wms_layers': 'sentinel_2_l2a_ndvi',
                'wms_version': '1.1.1',
                'wms_format': 'image/png',
                'attribution': '© EOS Data Analytics / Copernicus Sentinel',
                'resolution': '10m', 'coverage': 'Global',
                'min_zoom': 10, 'native_zoom': 14,  # 10 m
                'use_proxy': True, 'proxy_layer_id': 'eos_s2_ndvi',
                'eos_product': 'sentinel2',
            },
            # Sentinel-2 False Color (NIR)
            'eos_s2_falsecolor': {
                'name': 'EOS Sentinel-2 False Color',
                'description': 'Faux couleurs infrarouge (NIR-R-G) via EOS — végétation en rouge',
                'type': 'wms_proxy', 'category': 'satellite',
                'use_case': ['observation', 'agriculture', 'environment', 'copernicus'],
                'requires_auth': True,
                'wms_url': wms_base,
                'wms_layers': 'sentinel_2_l2a_false_color',
                'wms_version': '1.1.1',
                'wms_format': 'image/png',
                'attribution': '© EOS Data Analytics / Copernicus Sentinel',
                'resolution': '10m', 'coverage': 'Global',
                'min_zoom': 10, 'native_zoom': 14,  # 10 m
                'use_proxy': True, 'proxy_layer_id': 'eos_s2_falsecolor',
                'eos_product': 'sentinel2',
            },
            # Landsat 8 True Color via EOS
            'eos_l8_truecolor': {
                'name': 'EOS Landsat 8 True Color',
                'description': 'Imagerie Landsat 8 couleurs naturelles via EOS LandViewer',
                'type': 'wms_proxy', 'category': 'satellite',
                'use_case': ['observation', 'general', 'agriculture'],
                'requires_auth': True,
                'wms_url': wms_base,
                'wms_layers': 'landsat_8_l1',
                'wms_version': '1.1.1',
                'wms_format': 'image/png',
                'attribution': '© EOS Data Analytics / USGS Landsat',
                'resolution': '30m', 'coverage': 'Global',
                'min_zoom': 8, 'native_zoom': 12,  # 30 m
                'use_proxy': True, 'proxy_layer_id': 'eos_l8_truecolor',
                'eos_product': 'landsat8',
            },
            # Landsat 8 NDVI via EOS
            'eos_l8_ndvi': {
                'name': 'EOS Landsat 8 NDVI',
                'description': 'Indice de végétation NDVI Landsat 8 via EOS',
                'type': 'wms_proxy', 'category': 'thematic',
                'use_case': ['environment', 'agriculture'],
                'requires_auth': True,
                'wms_url': wms_base,
                'wms_layers': 'landsat_8_l1_ndvi',
                'wms_version': '1.1.1',
                'wms_format': 'image/png',
                'attribution': '© EOS Data Analytics / USGS Landsat',
                'resolution': '30m', 'coverage': 'Global',
                'min_zoom': 8, 'native_zoom': 12,  # 30 m
                'use_proxy': True, 'proxy_layer_id': 'eos_l8_ndvi',
                'eos_product': 'landsat8',
            },
        }

        logger.info(f"[EOS] {len(layers)} couches disponibles")
        return layers

    def health_check(self) -> Dict:
        """
        Vérifie la connectivité avec l'API EOS.

        Returns:
            Dict avec statut et latence
        """
        if not self.enabled:
            return {'status': 'disabled', 'reason': 'No API key'}

        try:
            # Test simple : requête WMS GetCapabilities sur une petite zone
            test_url = self.get_wms_url()
            params = {
                'SERVICE': 'WMS',
                'VERSION': '1.1.1',
                'REQUEST': 'GetMap',
                'LAYERS': 'sentinel_2_l2a',
                'SRS': 'EPSG:4326',
                'BBOX': '2.3,48.8,2.4,48.9',
                'WIDTH': '64',
                'HEIGHT': '64',
                'FORMAT': 'image/png',
            }
            resp = self._session.get(test_url, params=params, timeout=15)
            if resp.status_code == 200:
                content_type = resp.headers.get('Content-Type', '')
                if content_type.startswith('image'):
                    return {'status': 'ok', 'latency_ms': int(resp.elapsed.total_seconds() * 1000)}
                else:
                    return {'status': 'error', 'reason': f'Unexpected content-type: {content_type}'}
            else:
                return {'status': 'error', 'reason': f'HTTP {resp.status_code}'}
        except requests.exceptions.Timeout:
            return {'status': 'timeout', 'reason': 'Request timed out'}
        except Exception as e:
            return {'status': 'error', 'reason': str(e)}
