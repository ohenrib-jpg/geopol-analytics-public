"""
Service d'acquisition d'images satellite unifié.

Sources (par ordre de préférence) :
1. Copernicus Data Space (OAuth2) — images Sentinel-2 réelles, 10m résolution
2. GIBS WMTS (NASA) — produits terrestres, sans auth
3. Fallback tile assembly — ESRI/OSM/Google (déjà existant via YOLO)

Ce service sépare l'acquisition d'images de l'inférence YOLO,
permettant de réutiliser les images pour d'autres analyses (NDVI, SWIR, etc.).

Version: 1.0.0
Author: GEOPOL Analytics
"""

import os
import logging
import time
from io import BytesIO
from datetime import datetime, timedelta
from typing import Dict, List, Tuple, Optional, Any

import requests
import numpy as np

logger = logging.getLogger(__name__)

# URL endpoints Copernicus
COPERNICUS_AUTH_URL = "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token"
COPERNICUS_CATALOG_URL = "https://catalogue.dataspace.copernicus.eu/resto/api/collections/Sentinel2/search.json"
COPERNICUS_ODATA_URL = "https://zipper.dataspace.copernicus.eu/odata/v1/Products"

# Headers par défaut (User-Agent requis par Copernicus)
_DEFAULT_HEADERS = {
    'User-Agent': 'GEOPOL-Satellite/1.0 (research; contact@geopol-analytics.local)'
}


class CopernicusOAuth2:
    """Gestion du token OAuth2 Copernicus avec cache et retry."""

    def __init__(self, client_id: str, client_secret: str):
        self.client_id = client_id
        self.client_secret = client_secret
        self._token: Optional[str] = None
        self._expiry: Optional[float] = None

    def get_token(self) -> str:
        """Obtient un token valide (cache ou refresh)."""
        if self._token and self._expiry and time.time() < self._expiry:
            return self._token

        data = {
            "grant_type": "client_credentials",
            "client_id": self.client_id,
            "client_secret": self.client_secret
        }

        for attempt in range(3):
            try:
                resp = requests.post(
                    COPERNICUS_AUTH_URL,
                    data=data,
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                    timeout=15
                )
                resp.raise_for_status()
                token_data = resp.json()
                self._token = token_data["access_token"]
                self._expiry = time.time() + token_data.get("expires_in", 600) - 60
                logger.info(f"[COPERNICUS_AUTH] Token obtenu (expire dans ~{token_data.get('expires_in', 600)}s)")
                return self._token
            except Exception as e:
                logger.warning(f"[COPERNICUS_AUTH] Tentative {attempt+1}/3 échouée: {e}")
                if attempt < 2:
                    time.sleep(2 ** attempt)

        raise Exception("Echec authentification OAuth2 Copernicus après 3 tentatives")


class ImageAcquisitionService:
    """
    Service unifié d'acquisition d'images satellite.

    Priorité : Copernicus (vraies images Sentinel-2) → GIBS → tile assembly
    """

    def __init__(self, copernicus_credentials: Optional[Dict] = None):
        """
        Args:
            copernicus_credentials: dict avec 'client_id' et 'client_secret'
                                   Si None, tente de charger depuis .env
        """
        self.copernicus = None

        # Tenter d'initialiser Copernicus
        if copernicus_credentials:
            cid = copernicus_credentials.get('client_id')
            csec = copernicus_credentials.get('client_secret')
            if cid and csec:
                self.copernicus = CopernicusOAuth2(cid, csec)
                logger.info("[IMG_ACQ] Copernicus OAuth2 initialisé")
        else:
            # Auto-detect depuis .env
            cid = os.environ.get('COPERNICUS_CLIENT_ID')
            csec = os.environ.get('COPERNICUS_CLIENT_SECRET')
            if cid and csec:
                self.copernicus = CopernicusOAuth2(cid, csec)
                logger.info("[IMG_ACQ] Copernicus OAuth2 auto-détecté depuis .env")

        if not self.copernicus:
            logger.warning("[IMG_ACQ] Copernicus indisponible — fallback tile assembly uniquement")

    # ─── RECHERCHE D'IMAGES SENTINEL-2 ──────────────────────

    def search_sentinel2(
        self,
        bbox: Tuple[float, float, float, float],
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        max_cloud: int = 30,
        limit: int = 5
    ) -> List[Dict]:
        """
        Recherche des images Sentinel-2 via catalogue Copernicus (public, sans auth).

        Args:
            bbox: (lon_min, lat_min, lon_max, lat_max)
            start_date: YYYY-MM-DD (défaut: 30 jours avant end_date)
            end_date: YYYY-MM-DD (défaut: aujourd'hui)
            max_cloud: couverture nuageuse max %
            limit: nombre max de résultats

        Returns:
            Liste de {id, title, date, cloud_cover, geometry}
        """
        if end_date is None:
            end_date = datetime.now().strftime('%Y-%m-%d')
        if start_date is None:
            start_dt = datetime.strptime(end_date, '%Y-%m-%d') - timedelta(days=30)
            start_date = start_dt.strftime('%Y-%m-%d')

        params = {
            'box': f'{bbox[0]},{bbox[1]},{bbox[2]},{bbox[3]}',
            'startDate': f'{start_date}T00:00:00Z',
            'completionDate': f'{end_date}T23:59:59Z',
            'cloudCover': f'[0,{max_cloud}]',
            'maxRecords': limit,
            'processingLevel': 'S2MSI2A',
            'sortParam': 'startDate',
            'sortOrder': 'descending'
        }

        try:
            resp = requests.get(COPERNICUS_CATALOG_URL, params=params, headers=_DEFAULT_HEADERS, timeout=30)
            resp.raise_for_status()
            features = resp.json().get('features', [])

            results = []
            for f in features:
                props = f.get('properties', {})
                results.append({
                    'id': props.get('productIdentifier', ''),
                    'title': props.get('title', ''),
                    'date': props.get('startDate', ''),
                    'cloud_cover': props.get('cloudCover', 100),
                    'geometry': f.get('geometry'),
                    'platform': props.get('platform', 'Sentinel-2')
                })

            logger.info(f"[IMG_ACQ] {len(results)} images Sentinel-2 trouvées")
            return results

        except Exception as e:
            logger.error(f"[IMG_ACQ] Erreur recherche Sentinel-2: {e}")
            return []

    # ─── TÉLÉCHARGEMENT D'IMAGES ────────────────────────────

    def get_quicklook(self, product_id: str) -> Optional[np.ndarray]:
        """
        Télécharge le quicklook (preview) d'un produit Sentinel-2.

        Stratégies :
        1. OData Assets('QUICKLOOK') — authentifié
        2. Thumbnail via catalogue RESTO — public

        Args:
            product_id: identifiant Copernicus du produit

        Returns:
            Image RGB numpy array (H, W, 3) ou None
        """
        from PIL import Image

        if self.copernicus:
            # Stratégie 1 : OData authentifié
            try:
                token = self.copernicus.get_token()
                url = f"{COPERNICUS_ODATA_URL}('{product_id}')/Assets('QUICKLOOK')/$value"
                resp = requests.get(
                    url,
                    headers={**_DEFAULT_HEADERS, 'Authorization': f'Bearer {token}'},
                    timeout=60
                )
                if resp.status_code == 200 and len(resp.content) > 1000:
                    img = Image.open(BytesIO(resp.content)).convert('RGB')
                    logger.info(f"[IMG_ACQ] Quicklook OData OK pour {product_id}")
                    return np.array(img)
            except Exception as e:
                logger.debug(f"[IMG_ACQ] Quicklook OData échoué: {e}")

        # Stratégie 2 : Thumbnail public RESTO
        try:
            resp = requests.get(
                COPERNICUS_CATALOG_URL,
                params={'q': product_id, 'maxRecords': 1},
                headers=_DEFAULT_HEADERS,
                timeout=30
            )
            if resp.status_code == 200:
                features = resp.json().get('features', [])
                if features:
                    thumb_url = features[0].get('properties', {}).get('thumbnail')
                    if thumb_url:
                        resp2 = requests.get(thumb_url, headers=_DEFAULT_HEADERS, timeout=30)
                        if resp2.status_code == 200 and len(resp2.content) > 500:
                            img = Image.open(BytesIO(resp2.content)).convert('RGB')
                            logger.info(f"[IMG_ACQ] Thumbnail RESTO OK pour {product_id}")
                            return np.array(img)
        except Exception as e:
            logger.debug(f"[IMG_ACQ] Thumbnail RESTO échoué: {e}")

        return None

    def get_best_image(
        self,
        bbox: Tuple[float, float, float, float],
        date: Optional[str] = None,
        max_cloud: int = 20
    ) -> Optional[np.ndarray]:
        """
        Récupère la meilleure image Sentinel-2 disponible pour une zone.

        Cherche dans une fenêtre de 30 jours avant la date cible.

        Args:
            bbox: (lon_min, lat_min, lon_max, lat_max)
            date: date cible YYYY-MM-DD (défaut: aujourd'hui)
            max_cloud: couverture nuageuse max %

        Returns:
            Image RGB numpy array (H, W, 3) ou None
        """
        if date is None:
            date = datetime.now().strftime('%Y-%m-%d')

        end_dt = datetime.strptime(date, '%Y-%m-%d')
        start_dt = end_dt - timedelta(days=30)

        images = self.search_sentinel2(
            bbox=bbox,
            start_date=start_dt.strftime('%Y-%m-%d'),
            end_date=end_dt.strftime('%Y-%m-%d'),
            max_cloud=max_cloud,
            limit=10
        )

        if not images:
            logger.warning("[IMG_ACQ] Aucune image Sentinel-2 disponible")
            return None

        # Trier par nuage (plus clair d'abord)
        images.sort(key=lambda x: x.get('cloud_cover', 100))
        best = images[0]
        logger.info(f"[IMG_ACQ] Meilleure image: {best['title']} (cloud={best['cloud_cover']}%)")

        return self.get_quicklook(best['id'])

    # ─── RÉSUMÉ DES SOURCES ─────────────────────────────────

    def get_sources_status(self) -> Dict:
        """Retourne l'état de chaque source d'images."""
        sources = {
            'copernicus': {
                'available': self.copernicus is not None,
                'type': 'sentinel2_l2a',
                'resolution': '10m',
                'auth': 'OAuth2' if self.copernicus else 'non configuré'
            },
            'gibs': {
                'available': True,
                'type': 'gibs_wmts',
                'resolution': '250m-1km',
                'auth': 'aucune'
            },
            'tile_assembly': {
                'available': True,
                'type': 'xyz_tiles',
                'resolution': 'variable',
                'auth': 'aucune',
                'sources': ['ESRI', 'OSM', 'Google']
            }
        }

        # Tester la connexion Copernicus
        if self.copernicus:
            try:
                self.copernicus.get_token()
                sources['copernicus']['status'] = 'connecté'
            except Exception:
                sources['copernicus']['status'] = 'erreur connexion'
        else:
            sources['copernicus']['status'] = 'non configuré'

        return sources
