"""
Catalogue Centralisé des Couches Satellite

Ce module fournit un catalogue unifié pour toutes les couches satellite
publiques et privées (Copernicus) disponibles dans GEOPOL Analytics.

Architecture:
- Couches XYZ (tuiles directes): ESRI, Google, s2cloudless, OpenTopoMap ; fonds locaux PMTiles
- Couches WMS (services map): NASA FIRMS, ESA WorldCover, GEBCO, etc.
- Couches GIBS WMTS (NASA): produits VIIRS, MODIS Aqua, GHRSST, géostationnaires (GOES, Himawari), datés de l'image
  que GIBS sert (GIBSService)
- Couches Copernicus (Sentinel-2): si credentials valides

Le catalogue est initialisé une fois au démarrage et partagé via le contexte.

Plage de zoom d'une couche (audit satellite du 07/12/2026, 1.2 ; valeurs de l'annexe A) :
- `min_zoom` : niveau le plus large exploitable ; le panneau y démarre la couche quand on la sélectionne ;
- `native_zoom` : dernier niveau réellement servi par la source (niveau du TileMatrixSet GIBS, dernier niveau d'un jeu
  de tuiles XYZ, résolution de la donnée pour un WMS rendu à la demande). Au-delà, le panneau agrandit les tuiles de ce
  niveau (`maxNativeZoom` de Leaflet) et le dit. Absent (None) quand la source n'a pas de dernier niveau : points FIRMS,
  fond PMTiles (la bibliothèque lit le niveau maximal dans le fichier).
Le maximum d'affichage est celui de la carte (18), commun à toutes les couches : aucune couche ne porte de `max_zoom`.
"""

import hashlib
import json
import os
import logging
from typing import Dict, List, Any, Optional
import requests

logger = logging.getLogger(__name__)


# ── Millésimes Sentinel-2 cloudless d'EOX (audit satellite du 07/12/2026, 3.3) ──────────────────────────────────────
# Une mosaïque annuelle sans nuages, à 10 m, par année : (année, années des données, licence). Relevés dans les capacités
# WMTS d'EOX le 09/12/2026 ; le millésime 2018 contient aussi des données de 2017. 2016 et 2017 sont sous CC BY 4.0, les
# suivants sous CC BY-NC-SA 4.0 : usage non commercial, ce qu'est le site (décision Q6 de l'auteur du 08/12/2026).
# Chaque millésime a été essayé sur une tuile réelle (zoom 10, Paris) : servie, différente des neuf autres.
_S2CLOUDLESS = (
    (2025, '2025', 'by-nc-sa'), (2024, '2024', 'by-nc-sa'), (2023, '2023', 'by-nc-sa'), (2022, '2022', 'by-nc-sa'),
    (2021, '2021', 'by-nc-sa'), (2020, '2020', 'by-nc-sa'), (2019, '2019', 'by-nc-sa'), (2018, '2017 & 2018', 'by-nc-sa'),
    (2017, '2017', 'by'), (2016, '2016', 'by'),
)
_CC_LICENSES = {
    'by': ('CC BY 4.0', 'https://creativecommons.org/licenses/by/4.0/'),
    'by-nc-sa': ('CC BY-NC-SA 4.0', 'https://creativecommons.org/licenses/by-nc-sa/4.0/'),
}


def s2cloudless_vintages() -> List[Dict[str, Any]]:
    """Millésimes Sentinel-2 cloudless, du plus récent au plus ancien : adresse des tuiles, licence et attribution
    (formule d'EOX : « EOxCloudless … by EOX IT Services GmbH (Contains modified Copernicus Sentinel data …) »)."""
    vintages = []
    for year, data_years, license_key in _S2CLOUDLESS:
        eox_layer = 's2cloudless' if year == 2016 else f's2cloudless-{year}'
        license_name, license_url = _CC_LICENSES[license_key]
        vintages.append({
            'year': year, 'data_years': data_years, 'license': license_name, 'license_url': license_url,
            'url_template': (f'https://tiles.maps.eox.at/wmts/1.0.0/{eox_layer}_3857/default/GoogleMapsCompatible/'
                             '{z}/{y}/{x}.jpg'),
            'attribution': (f'<a href="https://cloudless.eox.at" target="_blank" rel="noopener">EOxCloudless {year}</a> '
                            f'by EOX IT Services GmbH (contains modified Copernicus Sentinel data {data_years}), '
                            f'<a href="{license_url}" target="_blank" rel="noopener">{license_name}</a>'),
        })
    return vintages


class LayerCatalog:
    """
    Catalogue central des couches satellite.

    Gère l'ensemble des couches disponibles, leur catégorisation,
    et leur inclusion conditionnelle selon les credentials.

    Attributes:
        all_layers (Dict[str, Dict]): Toutes les couches indexées par ID
        gibs_products (Dict[str, Dict]): Produits GIBS mappés par product_id
        use_cases (Dict[str, int]): Count d'usage par catégorie
        layers_by_category (Dict[str, Dict]): Index par catégorie
        layers_by_type (Dict[str, Dict]): Index par type (xyz, wms, gibs_wmts)
        copernicus_enabled (bool): Si les couches Copernicus sont chargées
    """

    def __init__(self):
        """Initialise le catalogue avec toutes les couches disponibles."""
        self.all_layers: Dict[str, Dict] = {}
        self.gibs_products: Dict[str, Dict] = {}
        self.use_cases: Dict[str, int] = {}
        self.layers_by_category: Dict[str, Dict] = {}
        self.layers_by_type: Dict[str, Dict] = {}
        self.copernicus_enabled: bool = False

        # Credentials Copernicus (optionnels)
        self._copernicus_client_id = os.environ.get('COPERNICUS_CLIENT_ID')
        self._copernicus_client_secret = os.environ.get('COPERNICUS_CLIENT_SECRET')
        # Instance WMS du compte : seulement celle du `.env` ; sans elle, Copernicus n'est pas configuré (aucune valeur
        # par défaut dans le code : Q14 de l'audit satellite, 11/12/2026)
        self._copernicus_wms_instance_id = (os.environ.get('COPERNICUS_WMS_INSTANCE_ID') or '').strip() or None

        # NASA FIRMS MAP_KEY — requis depuis 2023 pour le WMS
        firms_map_key = os.environ.get('NASA_FIRMS_MAP_KEY', '')
        if firms_map_key:
            self._firms_wms_url = f'https://firms.modaps.eosdis.nasa.gov/mapserver/wms/{firms_map_key}'
        else:
            self._firms_wms_url = 'https://firms.modaps.eosdis.nasa.gov/mapserver/wms/0'  # clé publique test

        # Initialiser les couches
        self._init_all_layers()

        # Noms et descriptions traduits (audit satellite 3.9)
        self._attach_translations()

        # Pré-calculer les index
        self._build_indexes()

        logger.info(f"[LayerCatalog] Initialisé avec {len(self.all_layers)} couches")

    # ========================================
    # MÉTHODES PUBLIQUES - Interface du catalogue
    # ========================================

    def get_all_layers(self) -> Dict[str, Dict]:
        """Retourne toutes les couches disponibles."""
        return self.all_layers.copy()

    def get_gibs_products(self) -> Dict[str, Dict]:
        """Retourne les produits GIBS indexés par product_id."""
        return self.gibs_products.copy()

    def get_date_supported_layers(self) -> List[str]:
        """Retourne la liste des couches qui supportent le paramètre date."""
        return [
            layer_id for layer_id, layer in self.all_layers.items()
            if layer.get('date_support', False)
        ]

    def get_use_cases(self) -> Dict[str, int]:
        """Retourne les cas d'usage disponibles avec leur nombre de couches."""
        return self.use_cases.copy()

    def get_layers_by_category(self, category: str) -> Dict[str, Dict]:
        """Filtre les couches par catégorie."""
        return self.layers_by_category.get(category, {}).copy()

    def get_layers_by_type(self, layer_type: str) -> Dict[str, Dict]:
        """Filtre les couches par type (xyz, wms, gibs_wmts)."""
        return self.layers_by_type.get(layer_type, {}).copy()

    def copernicus_wms_base(self) -> Optional[str]:
        """Adresse WMS de l'instance Copernicus du site : seule définition, lue aussi par les routes à l'activation du
        mode avancé (audit satellite, D4 ; PR S5). None sans `COPERNICUS_WMS_INSTANCE_ID` (Q14)."""
        if not self._copernicus_wms_instance_id:
            return None
        return f'https://sh.dataspace.copernicus.eu/ogc/wms/{self._copernicus_wms_instance_id}'

    # ========================================
    # INITIALISATION DES COUCHES
    # ========================================

    # Traductions des noms et descriptions (audit satellite 3.9, S25) : `layer_i18n.json`, à côté du module. Chacune
    # porte l'empreinte du français qu'elle rend ; si le français a changé depuis, la traduction n'est pas servie (le
    # panneau garde le français) : une traduction ne dit jamais autre chose que le texte d'origine.
    I18N_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'layer_i18n.json')

    @staticmethod
    def french_fingerprint(layer: Dict) -> str:
        text = f"{layer.get('name', '')}\n{layer.get('description', '')}"
        return hashlib.sha1(text.encode('utf-8')).hexdigest()[:12]

    def _attach_translations(self) -> None:
        try:
            with open(self.I18N_FILE, encoding='utf-8') as f:
                table = json.load(f).get('layers', {})
        except (OSError, ValueError) as e:
            logger.warning("[LayerCatalog] Traductions des couches illisibles (%s) : noms en français",
                           e.__class__.__name__)
            return
        stale = []
        for lid, layer in self.all_layers.items():
            entry = table.get(lid)
            if not entry:
                continue
            if entry.get('fr_sha1') != self.french_fingerprint(layer):
                stale.append(lid)
                continue
            layer['i18n'] = {lang: v for lang, v in entry.items() if lang != 'fr_sha1' and isinstance(v, dict)}
        if stale:
            logger.warning("[LayerCatalog] Traductions périmées (français modifié), non servies : %s", ', '.join(stale))

    def _init_all_layers(self):
        """Initialise toutes les catégories de couches."""
        logger.info("[LayerCatalog] Chargement des couches...")

        # 1. Couches XYZ (tuiles publiques)
        self._init_xyz_layers()
        logger.info(f"  - XYZ: {len(self.all_layers)} couches")

        # 2. Couches WMS publiques (sans auth)
        self._init_wms_layers()
        wms_count = len([l for l in self.all_layers.values() if l.get('type') == 'wms'])
        logger.info(f"  - WMS publiques: {wms_count} couches")

        # 2 bis. Points chauds EUMETView (Sentinel-3 SLSTR, MTG), sans clé
        self._init_eumetview_layers()

        # 3. Couches GIBS WMTS (NASA)
        self._init_gibs_layers()
        gibs_count = len([l for l in self.all_layers.values() if l.get('type') == 'gibs_wmts'])
        logger.info(f"  - GIBS WMTS: {gibs_count} produits")

        # 4. Couches Copernicus — toujours ajoutées pour l'onglet "Avancé"
        # Si les credentials sont valides → couches actives
        # Sinon → couches avec requires_auth=True et disabled_until_auth=True (badge 🔒)
        has_valid_credentials = self._test_copernicus_connection()
        cop_count = self._init_copernicus_layers(auth_valid=has_valid_credentials)
        if cop_count:
            if has_valid_credentials:
                self.copernicus_enabled = True
                logger.info(f"  - Copernicus: {cop_count} couches activées")
            else:
                logger.info(f"  - Copernicus: {cop_count} couches visibles (non authentifiées — badge 🔒)")

    def _init_xyz_layers(self):
        """Initialise les couches de type XYZ (tuiles directes), organisées par provider."""
        xyz_layers = {
            # ── Google ──────────────────────────────────────────────
            'google_satellite': {
                'name': 'Google Satellite',
                'description': 'Imagerie satellite pure Google',
                'type': 'satellite', 'category': 'satellite',
                'provider': 'Google',
                'use_case': ['observation'],
                'requires_auth': False,
                'url_template': 'https://mt1.google.com/vt/lyrs=s&x={x}&y={y}&z={z}',
                'min_zoom': 5, 'native_zoom': 20,
                'attribution': '© Google'
            },
            'google_hybrid': {
                'name': 'Google Hybrid',
                'description': 'Satellite + routes et labels Google',
                'type': 'satellite', 'category': 'satellite',
                'provider': 'Google',
                'use_case': ['observation', 'general', 'navigation'],
                'requires_auth': False,
                'url_template': 'https://mt1.google.com/vt/lyrs=y&x={x}&y={y}&z={z}',
                'min_zoom': 5, 'native_zoom': 20,
                'attribution': '© Google'
            },
            # ── ESRI ────────────────────────────────────────────────
            'esri_world_imagery': {
                'name': 'ESRI World Imagery',
                'description': 'Imagerie satellite mondiale ESRI',
                'type': 'satellite', 'category': 'satellite',
                'provider': 'ESRI',
                'use_case': ['observation', 'general'],
                'requires_auth': False,
                'url_template': 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
                'min_zoom': 5, 'native_zoom': 19,
                'attribution': '© Esri'
            },
            'esri_world_topomap': {
                'name': 'ESRI World Topo Map',
                'description': 'Carte topographique mondiale ESRI',
                'type': 'basemap', 'category': 'basemap',
                'provider': 'ESRI',
                'use_case': ['general', 'navigation', 'reference'],
                'requires_auth': False,
                'url_template': 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}',
                'min_zoom': 0, 'native_zoom': 18,
                'attribution': '© Esri'
            },
            # ── Sentinel / EOX ──────────────────────────────────────
            # Mosaïque annuelle : le panneau choisit le millésime (le plus récent par défaut) et dit son année ;
            # `url_template` et `attribution` sont ceux du millésime par défaut.
            's2cloudless': {
                'name': 'Sentinel-2 cloudless (EOX), mosaïque annuelle',
                'description': ('Mosaïque mondiale Sentinel-2 sans nuages à 10 m, une par année de 2016 à 2025 : '
                                "l'image d'une année, pas l'état actuel"),
                'type': 'xyz', 'category': 'satellite',
                'provider': 'EOX',
                'use_case': ['observation', 'general'],
                'requires_auth': False,
                'vintages': s2cloudless_vintages(),
                'vintage': _S2CLOUDLESS[0][0],
                'url_template': s2cloudless_vintages()[0]['url_template'],
                'min_zoom': 5, 'native_zoom': 15,
                'attribution': s2cloudless_vintages()[0]['attribution'],
                'resolution': '10m',
                'coverage': 'Global'
            },
            # ── Fonds locaux (fichier PMTiles servi par le site, comme /map) ──
            # Le même fichier, en deux styles de protomaps-leaflet : aucun service de tuiles extérieur pour le fond.
            # Les fonds CartoDB, que ces deux styles remplacent, sont retirés (audit satellite du 07/12/2026, 1.1).
            'geopol_local': {
                'name': 'GEOPOL — fond local sombre',
                'description': 'Carte vectorielle hébergée sur le serveur (OpenStreetMap / Protomaps), fond par défaut',
                'type': 'basemap', 'category': 'basemap',
                'provider': 'GEOPOL (local)',
                'use_case': ['general', 'presentation', 'overlay', 'nightlights', 'reference'],
                'requires_auth': False,
                'pmtiles_url': '/static/data/basemap.pmtiles',
                'flavor': 'dark',
                'default': True,
                'min_zoom': 0, 'native_zoom': None,
                'attribution': '© OpenStreetMap | Protomaps'
            },
            'geopol_local_light': {
                'name': 'GEOPOL — fond local clair',
                'description': 'La même carte hébergée sur le serveur, en clair (lecture de jour, impression)',
                'type': 'basemap', 'category': 'basemap',
                'provider': 'GEOPOL (local)',
                'use_case': ['general', 'presentation', 'overlay', 'reference'],
                'requires_auth': False,
                'pmtiles_url': '/static/data/basemap.pmtiles',
                'flavor': 'light',
                'min_zoom': 0, 'native_zoom': None,
                'attribution': '© OpenStreetMap | Protomaps'
            },
            # OpenStreetMap Standard retiré (décision Q4 de l'auteur, 08/12/2026) : doublon extérieur du fond local.
            # ── OpenTopoMap ─────────────────────────────────────────
            'opentopomap': {
                'name': 'OpenTopoMap',
                'description': 'Carte topographique open source (contours, reliefs, altitudes)',
                'type': 'basemap', 'category': 'basemap',
                'provider': 'OpenTopoMap',
                'use_case': ['navigation', 'environment', 'reference', 'military'],
                'requires_auth': False,
                'url_template': 'https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png',
                'subdomains': ['a', 'b', 'c'],
                'min_zoom': 0, 'native_zoom': 17,
                'attribution': '© OpenTopoMap (CC-BY-SA), © OpenStreetMap contributors, SRTM'
            },
        }

        self.all_layers.update(xyz_layers)

    def _init_wms_layers(self):
        """Initialise les sources WMS publiques."""
        # Feux FIRMS (audit satellite 3.6) : la couche VIIRS de 24 h a la même source et la même fenêtre que la grille
        # du monde calculée par le serveur (firms_grid.py, NOAA-20 et NOAA-21, 24 h glissantes) ; elle démarre au zoom 3
        # sur cette grille (`firms_grid`) et passe aux détections une à une à partir du zoom 7 (`firms_points_min_zoom`).
        # Les couches sans grille (MODIS, cinq jours) démarrent au zoom 5 : au zoom 3, l'emprise couvre presque le
        # monde, soit de l'ordre de 74 000 détections en 24 h (39 006 de NOAA-20 et 35 075 de NOAA-21, relevé du
        # 07/12/2026) et cinq fois plus en cinq jours.
        wms_layers = {
            # NASA FIRMS (Active Fires) — API GeoJSON (WMS FIRMS déprécié depuis 2023)
            'nasa_firms': {
                'name': 'NASA FIRMS Active Fires',
                'description': 'Feux actifs MODIS (Aqua) des 24 dernières heures (fenêtre glissante), via API FIRMS',
                'type': 'firms_api', 'category': 'thematic',
                'use_case': ['fires', 'environment', 'emergency'],
                'requires_auth': False,
                'firms_api_source': 'MODIS_NRT',
                'firms_days': 1,
                'min_zoom': 5, 'native_zoom': None,
                'attribution': '© NASA FIRMS',
                'coverage': 'Global',
                'update_frequency': 'Temps reel'
            },
            # GEBCO Bathymetry
            'gebco_bathymetry': {
                'name': 'GEBCO Bathymetry',
                'description': 'Bathymétrie océanique mondiale (fond marin)',
                'type': 'wms', 'category': 'thematic',
                'use_case': ['maritime', 'environment', 'oceanography'],
                'requires_auth': False,
                'wms_url': 'https://wms.gebco.net/mapserv',
                'wms_layers': 'GEBCO_LATEST',
                'wms_version': '1.3.0',
                'wms_format': 'image/png',
                'min_zoom': 2, 'native_zoom': 8,  # grille de 15 secondes d'arc (~460 m)
                'attribution': '© GEBCO',
                'coverage': 'Global (oceans)'
            },
            # ESA WorldCover 2021 : Terrascope ne répond plus (audit satellite B10, 07 et 08/12/2026) ; même donnée lue
            # par le navigateur sur le Microsoft Planetary Computer, à l'adresse que le serveur vérifie
            # (services/worldcover_service.py, audit satellite 0.7)
            'esa_worldcover': {
                'name': 'ESA WorldCover 2021',
                'description': ('Couverture terrestre de 2021 (10 m, ESA) : couvert arboré (vert foncé), arbustes '
                                '(orange), prairies (jaune), cultures (rose), bâti (rouge), sol nu (gris), neige et glace '
                                '(blanc), eaux permanentes (bleu), zones humides (bleu-vert), mangroves (vert), mousses et '
                                'lichens (beige). Carte de 2021, pas l\'état présent'),
                'type': 'pc_mosaic', 'category': 'thematic',
                'use_case': ['environment', 'agriculture', 'landuse'],
                'requires_auth': False,
                'min_zoom': 6, 'native_zoom': 14,   # la source ne sert rien sous le zoom 6 ; 10 m → 14
                'source_min_zoom': 6,
                'attribution': '© ESA WorldCover project 2021 · CC BY 4.0 · Microsoft Planetary Computer',
                'provider': 'ESA (Microsoft Planetary Computer)',
                'resolution': '10m',
                'vintage': 2021,
                'coverage': 'Global (terres émergées)',
            },
            # Couches FIRMS via API GeoJSON (WMS FIRMS déprécié depuis 2023)
            # NOAA-20 et NOAA-21 fusionnés (audit satellite du 07/12/2026, 0.1 : Suomi NPP arrêté le 02/11/2026)
            'nasa_firms_viirs': {
                'name': 'NASA FIRMS VIIRS Active Fires',
                'description': 'Feux actifs VIIRS des 24 dernières heures (fenêtre glissante), NOAA-20 et NOAA-21, via API FIRMS',
                'type': 'firms_api', 'category': 'thematic',
                'use_case': ['fires', 'environment', 'emergency'],
                'requires_auth': False,
                'firms_api_source': 'VIIRS_NOAA20_NRT,VIIRS_NOAA21_NRT',
                'firms_days': 1,
                'firms_grid': True, 'firms_points_min_zoom': 7,
                'min_zoom': 3, 'native_zoom': None,
                'attribution': '© NASA FIRMS',
                'coverage': 'Global',
                'update_frequency': 'Temps reel'
            },
            # FIRMS 5 jours : 120 h glissantes (l'API sert 5 jours UTC par requête ; le service en fait deux)
            'nasa_firms_viirs_5d': {
                'name': 'NASA FIRMS VIIRS Active Fires (5 jours)',
                'description': 'Feux actifs VIIRS des 5 derniers jours (120 h glissantes), NOAA-20 et NOAA-21 — meilleure couverture des zones nuageuses',
                'type': 'firms_api', 'category': 'thematic',
                'use_case': ['fires', 'environment', 'emergency'],
                'requires_auth': False,
                'firms_api_source': 'VIIRS_NOAA20_NRT,VIIRS_NOAA21_NRT',
                'firms_days': 5,
                'min_zoom': 5, 'native_zoom': None,
                'attribution': '© NASA FIRMS',
                'coverage': 'Global',
                'update_frequency': 'Temps reel'
            },
        }

        self.all_layers.update(wms_layers)

    def _init_eumetview_layers(self):
        """Points chauds EUMETView (audit satellite, 0.9) : source européenne, indépendante de la NASA, servie à part de
        FIRMS (jamais additionnée). Un point chaud peut être un feu, une torchère ou un volcan. Volumes relevés le
        08/12/2026 : SLSTR, 7 606 détections en 24 h dans le monde (S3A et S3B), d'où le départ au zoom 3, points dessinés
        sur un canevas ; MTG, 7 525 détections en une heure sur le disque, de nuit, d'où le départ au zoom 5."""
        self.all_layers.update({
            'eumetview_slstr_frp': {
                'name': 'Sentinel-3 SLSTR — points chauds (24 h)',
                'description': ('Points chauds (feux, torchères de gaz, volcans) détectés par Sentinel-3A et 3B en 24 h '
                                'glissantes : puissance radiative (MW) et son incertitude publiée, heure d\'observation. '
                                'Source européenne (Copernicus, EUMETSAT), indépendante de FIRMS ; nuages et passages '
                                'limitent ce qui est vu.'),
                'type': 'eumetview_frp', 'category': 'thematic',
                'use_case': ['fires', 'environment', 'emergency'],
                'requires_auth': False,
                'frp_product': 'slstr', 'frp_hours': 24, 'product_status': 'operational',
                'min_zoom': 3, 'native_zoom': None,
                'attribution': 'Contains modified Copernicus Sentinel data · EUMETSAT (EUMETView)',
                'coverage': 'Global',
                'update_frequency': 'Passages de Sentinel-3A et 3B ; délai relevé le 08/12/2026 : environ 3 h 30',
            },
            'eumetview_mtg_frp': {
                'name': 'MTG FCI — points chauds, dernière heure (démonstration)',
                'description': ('Points chauds détectés toutes les 10 minutes par MTG, satellite géostationnaire à 0° de '
                                'longitude (Europe, Afrique, Moyen-Orient, Atlantique), sur la dernière heure. Produit '
                                'au statut « démonstration » : un suivi, pas une série. Rien n\'est observé hors du '
                                'disque du satellite.'),
                'type': 'eumetview_frp', 'category': 'thematic',
                'use_case': ['fires', 'environment', 'emergency'],
                'requires_auth': False,
                'frp_product': 'mtg', 'frp_hours': 1, 'product_status': 'demonstration',
                'min_zoom': 5, 'native_zoom': None,
                'attribution': 'Contains modified EUMETSAT data · MTG FRP (LSA SAF, demonstration) · EUMETView',
                'coverage': 'Disque MTG (Europe, Afrique, Moyen-Orient, Atlantique)',
                'update_frequency': 'Toutes les 10 min ; délai relevé le 08/12/2026 : environ 20 min',
            },
        })

    def _init_gibs_layers(self):
        """Initialise les couches NASA GIBS WMTS."""
        # Produits essayés sur des tuiles réelles le 08/12/2026 (audit satellite, § 7.5 et compte rendu de S5) : chacun
        # sert une image au zoom 3 sur l'Afrique du Nord ou sa zone de couverture. Retirés : MODIS Terra (arrêté le
        # 01/12/2026), bande jour/nuit de Suomi NPP (arrêtée le 02/11/2026), glace de mer AMSR2 (dernière image au
        # 01/09/2025), anomalies thermiques servies en tuiles vectorielles (les couches FIRMS les remplacent).
        # Délai habituel (`gibs_max_age_days`, `gibs_max_age_hours`) : au-delà, la dernière image servie est dite en
        # retard ou arrêtée ; écart relevé le 08/12 entre la dernière date servie et le jour, avec une marge.
        # Table de couleurs officielle (`gibs_colormap`, audit satellite 3.8) : seulement pour les produits dont toutes
        # les couleurs des tuiles sont exactement celles de la table (essai du 09/12/2026, § 32) ; la valeur d'un
        # point s'y lit en intervalle (services/gibs_colormap.py). Sans elle, l'image se regarde et ne se lit pas.
        gibs_definitions = {
            # ── Couleur naturelle ─────────────────────────────────────────────────
            'gibs_viirs_n21_truecolor': {
                'name': 'VIIRS NOAA-21 True Color',
                'description': 'Couleurs naturelles VIIRS NOAA-21 (375 m), passage de début d\'après-midi',
                'type': 'gibs_wmts', 'category': 'satellite',
                'use_case': ['observation', 'general', 'weather'],
                'requires_auth': False,
                'gibs_product': 'VIIRS_NOAA21_CorrectedReflectance_TrueColor',
                'gibs_format': 'jpg',
                'gibs_tilematrixset': 'GoogleMapsCompatible_Level9',
                'gibs_max_zoom': 9,
                'date_support': True, 'gibs_max_age_days': 3,
                'min_zoom': 3,
                'attribution': '© NASA GIBS',
                'intelligence_value': 'Image quotidienne mondiale, suivi général'
            },
            'gibs_viirs_truecolor': {
                'name': 'VIIRS NOAA-20 True Color',
                'description': 'Couleurs naturelles VIIRS NOAA-20 (375 m), même orbite que NOAA-21, autre passage',
                'type': 'gibs_wmts', 'category': 'satellite',
                'use_case': ['observation', 'general'],
                'requires_auth': False,
                'gibs_product': 'VIIRS_NOAA20_CorrectedReflectance_TrueColor',
                'gibs_format': 'jpg',
                'gibs_tilematrixset': 'GoogleMapsCompatible_Level9',
                'gibs_max_zoom': 9,
                'date_support': True, 'gibs_max_age_days': 3,
                'min_zoom': 3,
                'attribution': '© NASA GIBS'
            },
            'gibs_aqua_truecolor': {
                'name': 'MODIS Aqua True Color',
                'description': 'Couleurs naturelles MODIS Aqua (250 m) ; satellite en fin de mission',
                'type': 'gibs_wmts', 'category': 'satellite',
                'use_case': ['observation', 'general'],
                'requires_auth': False,
                'gibs_product': 'MODIS_Aqua_CorrectedReflectance_TrueColor',
                'gibs_format': 'jpg',
                'gibs_tilematrixset': 'GoogleMapsCompatible_Level9',
                'gibs_max_zoom': 9,
                'date_support': True, 'gibs_max_age_days': 3,
                'min_zoom': 3,
                'attribution': '© NASA GIBS'
            },
            # ── Fausses couleurs ──────────────────────────────────────────────────
            'gibs_viirs_n21_m11i2i1': {
                'name': 'VIIRS NOAA-21 Fausses Couleurs (M11-I2-I1)',
                'description': 'Équivalent VIIRS du composite MODIS 7-2-1 : brûlis et sols nus en brun-rouge, '
                               'végétation en vert, eau sombre',
                'type': 'gibs_wmts', 'category': 'thematic',
                'use_case': ['fires', 'environment', 'agriculture', 'observation'],
                'requires_auth': False,
                'gibs_product': 'VIIRS_NOAA21_CorrectedReflectance_BandsM11-I2-I1',
                'gibs_format': 'jpg',
                'gibs_tilematrixset': 'GoogleMapsCompatible_Level9',
                'gibs_max_zoom': 9,
                'date_support': True, 'gibs_max_age_days': 3,
                'min_zoom': 3,
                'attribution': '© NASA GIBS',
                'intelligence_value': 'Surfaces brûlées, végétation et sols en une image'
            },
            'gibs_viirs_falsecolor': {
                'name': 'VIIRS NOAA-20 Fausses Couleurs (M3-I3-M11)',
                'description': 'Infrarouge réfléchi (1,6 et 2,25 µm) : lumière du soleil, pas de la chaleur ; '
                               'seuls les feux très intenses y apparaissent',
                'type': 'gibs_wmts', 'category': 'thematic',
                'use_case': ['environment', 'observation'],
                'requires_auth': False,
                'gibs_product': 'VIIRS_NOAA20_CorrectedReflectance_BandsM3-I3-M11',
                'gibs_format': 'jpg',
                'gibs_tilematrixset': 'GoogleMapsCompatible_Level9',
                'gibs_max_zoom': 9,
                'date_support': True, 'gibs_max_age_days': 3,
                'min_zoom': 3,
                'attribution': '© NASA GIBS'
            },
            # ── Thermique : température de brillance VIIRS, bande I5 (11,45 µm, 375 m) ──
            # Aucune valeur n'en entre dans un calcul du système ; la valeur d'un point cliqué s'affiche, en intervalle.
            **{
                f'gibs_viirs_n{sat}_i5_{period.lower()}': {
                    'name': f'VIIRS NOAA-{sat} Thermique I5 ({label})',
                    'description': (f'Infrarouge thermique VIIRS NOAA-{sat}, bande I5 (11,45 µm, 375 m), passage de '
                                    f'{label.lower()} : température de brillance des surfaces et des sommets des '
                                    f'nuages' + (' ; sans soleil, les écarts tiennent aux surfaces elles-mêmes'
                                                 if period == 'Night' else '')),
                    'type': 'gibs_wmts', 'category': 'thematic',
                    'use_case': ['thermal', 'fires', 'environment'],
                    'requires_auth': False,
                    'gibs_product': f'VIIRS_NOAA{sat}_Brightness_Temp_BandI5_{period}',
                    'gibs_colormap': 'VIIRS_Brightness_Temp_BandI5',
                    'gibs_format': 'png',
                    'gibs_tilematrixset': 'GoogleMapsCompatible_Level9',
                    'gibs_max_zoom': 9,
                    'date_support': True, 'gibs_max_age_days': 3,
                    'min_zoom': 3,
                    'attribution': '© NASA GIBS',
                    'intelligence_value': 'Carte thermique quotidienne mondiale'
                }
                for sat in ('21', '20') for period, label in (('Night', 'Nuit'), ('Day', 'Jour'))
            },
            # ── Thermique géostationnaire : la dernière image (une toutes les 10 minutes) ──
            'gibs_goes_east_firetemp': {
                'name': 'GOES-Est Fire Temperature (dernière image)',
                'description': 'Composite « Fire Temperature » de l\'imageur ABI de GOES-Est (3,9, 2,2 et 1,6 µm ; '
                               '2 km) : les feux du rouge (moins chauds) au jaune puis au blanc (les plus chauds). '
                               'Amériques et Atlantique',
                'type': 'gibs_wmts', 'category': 'thematic',
                'use_case': ['thermal', 'fires', 'emergency'],
                'requires_auth': False,
                'gibs_product': 'GOES-East_ABI_FireTemp',
                'gibs_format': 'png',
                'gibs_tilematrixset': 'GoogleMapsCompatible_Level7',
                'gibs_max_zoom': 7,
                'date_support': False, 'gibs_time_step': 'PT10M', 'gibs_max_age_hours': 3,
                'min_zoom': 2,
                'attribution': '© NASA GIBS / NOAA',
                'coverage': 'Disque de GOES-Est (Amériques, Atlantique)'
            },
            'gibs_goes_west_firetemp': {
                'name': 'GOES-Ouest Fire Temperature (dernière image)',
                'description': 'Composite « Fire Temperature » de l\'imageur ABI de GOES-Ouest (3,9, 2,2 et 1,6 µm ; '
                               '2 km). Ouest des Amériques et Pacifique',
                'type': 'gibs_wmts', 'category': 'thematic',
                'use_case': ['thermal', 'fires', 'emergency'],
                'requires_auth': False,
                'gibs_product': 'GOES-West_ABI_FireTemp',
                'gibs_format': 'png',
                'gibs_tilematrixset': 'GoogleMapsCompatible_Level7',
                'gibs_max_zoom': 7,
                'date_support': False, 'gibs_time_step': 'PT10M', 'gibs_max_age_hours': 3,
                'min_zoom': 2,
                'attribution': '© NASA GIBS / NOAA',
                'coverage': 'Disque de GOES-Ouest (Pacifique, ouest des Amériques)'
            },
            'gibs_himawari_ir': {
                'name': 'Himawari Infrarouge 10,4 µm (dernière image)',
                'description': 'Bande 13 de l\'imageur AHI de Himawari (infrarouge thermique, 2 km) : température des '
                               'nuages et des surfaces. Asie de l\'Est, Océanie, Pacifique ouest',
                'type': 'gibs_wmts', 'category': 'thematic',
                'use_case': ['thermal', 'weather'],
                'requires_auth': False,
                'gibs_product': 'Himawari_AHI_Band13_Clean_Infrared',
                'gibs_format': 'png',
                'gibs_tilematrixset': 'GoogleMapsCompatible_Level6',
                'gibs_max_zoom': 6,
                'date_support': False, 'gibs_time_step': 'PT10M', 'gibs_max_age_hours': 3,
                'min_zoom': 2,
                'attribution': '© NASA GIBS / JMA',
                'coverage': 'Disque de Himawari (Asie de l\'Est, Océanie)'
            },
            # ── Lumières nocturnes ────────────────────────────────────────────────
            'gibs_viirs_n20_dnb': {
                'name': 'VIIRS NOAA-20 Day/Night Band (quotidien)',
                'description': 'Bande jour/nuit VIIRS NOAA-20 (750 m), passage de nuit : lumières, et nuages selon '
                               'l\'éclairage de la Lune. Une zone sombre n\'est pas à elle seule une coupure de courant',
                'type': 'gibs_wmts', 'category': 'satellite',
                'use_case': ['nightlights', 'energy', 'development', 'population'],
                'requires_auth': False,
                'gibs_product': 'VIIRS_NOAA20_DayNightBand',
                'gibs_format': 'png',
                'gibs_tilematrixset': 'GoogleMapsCompatible_Level7',
                'gibs_max_zoom': 7,
                'date_support': True, 'gibs_max_age_days': 3,
                'min_zoom': 3,
                'attribution': '© NASA GIBS / NOAA',
                'intelligence_value': 'Lumières nocturnes quotidiennes'
            },
            'gibs_viirs_nightlights': {
                'name': 'VIIRS Black Marble (mosaïque annuelle)',
                'description': 'Lumières nocturnes VIIRS, mosaïque annuelle sans nuages : une année ancienne, dite à la '
                               'sélection, et non l\'état actuel',
                'type': 'gibs_wmts', 'category': 'satellite',
                'use_case': ['nightlights', 'energy', 'development', 'population'],
                'requires_auth': False,
                'gibs_product': 'VIIRS_Black_Marble',
                'gibs_format': 'png',
                'gibs_tilematrixset': 'GoogleMapsCompatible_Level8',
                'gibs_max_zoom': 8,
                'date_support': False,
                'min_zoom': 2,
                'attribution': '© NASA GIBS',
                'intelligence_value': 'Repère de développement et de densité, à dater'
            },
            # ── Végétation ────────────────────────────────────────────────────────
            'gibs_viirs_n20_ndvi': {
                'name': 'VIIRS NOAA-20 NDVI (8 jours glissants)',
                'description': 'Indice de végétation NDVI VIIRS NOAA-20, composite glissant de 8 jours',
                'type': 'gibs_wmts', 'category': 'thematic',
                'use_case': ['environment', 'agriculture'],
                'requires_auth': False,
                'gibs_product': 'VIIRS_NOAA20_NDVI_8Day',
                'gibs_colormap': 'MODIS_NDVI',
                'gibs_format': 'png',
                'gibs_tilematrixset': 'GoogleMapsCompatible_Level8',
                'gibs_max_zoom': 8,
                'date_support': True, 'gibs_max_age_days': 4,
                'min_zoom': 3,
                'attribution': '© NASA GIBS',
                'intelligence_value': 'Surveillance végétation, stress agricole'
            },
            'gibs_aqua_ndvi': {
                'name': 'MODIS Aqua NDVI (16 jours)',
                'description': 'Indice de végétation NDVI MODIS Aqua, composite de 16 jours (l\'image porte la date '
                               'du début de sa période)',
                'type': 'gibs_wmts', 'category': 'thematic',
                'use_case': ['environment', 'agriculture'],
                'requires_auth': False,
                'gibs_product': 'MODIS_Aqua_L3_NDVI_16Day',
                'gibs_colormap': 'MODIS_L3_NDVI',
                'gibs_format': 'png',
                'gibs_tilematrixset': 'GoogleMapsCompatible_Level9',
                'gibs_max_zoom': 9,
                'date_support': True, 'gibs_max_age_days': 45,
                'min_zoom': 3,
                'attribution': '© NASA GIBS'
            },
            # ── Neige, surface, atmosphère ────────────────────────────────────────
            'gibs_viirs_n20_snow': {
                'name': 'VIIRS NOAA-20 Snow Cover',
                'description': 'Couverture neigeuse VIIRS NOAA-20 (NDSI)',
                'type': 'gibs_wmts', 'category': 'thematic',
                'use_case': ['environment', 'water', 'climate'],
                'requires_auth': False,
                'gibs_product': 'VIIRS_NOAA20_NDSI_Snow_Cover',
                'gibs_colormap': 'MODIS_NDSI_Snow_Cover',
                'gibs_format': 'png',
                'gibs_tilematrixset': 'GoogleMapsCompatible_Level8',
                'gibs_max_zoom': 8,
                'date_support': True, 'gibs_max_age_days': 3,
                'min_zoom': 3,
                'attribution': '© NASA GIBS',
                'intelligence_value': 'Enneigement, ressources en eau'
            },
            'gibs_viirs_n20_lst_day': {
                'name': 'VIIRS NOAA-20 Land Surface Temperature (jour)',
                'description': 'Température de surface terrestre VIIRS NOAA-20, passage de jour',
                'type': 'gibs_wmts', 'category': 'thematic',
                'use_case': ['thermal', 'environment', 'urban', 'climate'],
                'requires_auth': False,
                'gibs_product': 'VIIRS_NOAA20_Land_Surface_Temp_Day',
                'gibs_colormap': 'MODIS_Land_Surface_Temp',
                'gibs_format': 'png',
                'gibs_tilematrixset': 'GoogleMapsCompatible_Level7',
                'gibs_max_zoom': 7,
                'date_support': True, 'gibs_max_age_days': 3,
                'min_zoom': 3,
                'attribution': '© NASA GIBS',
                'intelligence_value': 'Îlots de chaleur, sécheresse'
            },
            'gibs_viirs_n20_aod': {
                'name': 'VIIRS NOAA-20 Aerosol Optical Depth',
                'description': 'Épaisseur optique des aérosols (algorithme Deep Blue, terres et océans) : poussières, '
                               'fumées, pollution',
                'type': 'gibs_wmts', 'category': 'thematic',
                'use_case': ['environment', 'health', 'pollution'],
                'requires_auth': False,
                'gibs_product': 'VIIRS_NOAA20_AOD_Deep_Blue_Land_Ocean',
                'gibs_colormap': 'MODIS_VIIRS_AOD',
                'gibs_format': 'png',
                'gibs_tilematrixset': 'GoogleMapsCompatible_Level6',
                'gibs_max_zoom': 6,
                'date_support': True, 'gibs_max_age_days': 3,
                'min_zoom': 2,
                'attribution': '© NASA GIBS'
            },
            'gibs_aqua_water_vapor': {
                'name': 'MODIS Aqua Water Vapor',
                'description': 'Vapeur d\'eau atmosphérique (infrarouge proche, jour) ; satellite en fin de mission',
                'type': 'gibs_wmts', 'category': 'thematic',
                'use_case': ['weather', 'environment'],
                'requires_auth': False,
                'gibs_product': 'MODIS_Aqua_Water_Vapor_5km_Day',
                'gibs_colormap': 'MODIS_Water_Vapor',
                'gibs_format': 'png',
                'gibs_tilematrixset': 'GoogleMapsCompatible_Level6',
                'gibs_max_zoom': 6,
                'date_support': True, 'gibs_max_age_days': 3,
                'min_zoom': 2,
                'attribution': '© NASA GIBS'
            },
            # ── Mer et glace ──────────────────────────────────────────────────────
            'gibs_ghrsst_sst': {
                'name': 'Sea Surface Temperature (MUR L4)',
                'description': 'Température de surface de la mer multi-source (GHRSST MUR L4, résolution 1km)',
                'type': 'gibs_wmts', 'category': 'thematic',
                'use_case': ['maritime', 'environment', 'fisheries', 'oceanography'],
                'requires_auth': False,
                'gibs_product': 'GHRSST_L4_MUR_Sea_Surface_Temperature',
                'gibs_colormap': 'GHRSST_Sea_Surface_Temperature',
                'gibs_format': 'png',
                'gibs_tilematrixset': 'GoogleMapsCompatible_Level7',
                'gibs_max_zoom': 7,
                'date_support': True, 'gibs_max_age_days': 5,
                'min_zoom': 2,
                'attribution': '© NASA GIBS / GHRSST',
                'intelligence_value': 'Suivi courants marins, zones de pêche, El Niño/La Niña'
            },
            'gibs_ghrsst_sea_ice': {
                'name': 'Sea Ice Concentration (MUR L4)',
                'description': 'Concentration de glace de mer (GHRSST MUR L4), Arctique et Antarctique',
                'type': 'gibs_wmts', 'category': 'thematic',
                'use_case': ['environment', 'climate', 'maritime'],
                'requires_auth': False,
                'gibs_product': 'GHRSST_L4_MUR_Sea_Ice_Concentration',
                'gibs_colormap': 'GHRSST_Sea_Ice_Concentration',
                'gibs_format': 'png',
                'gibs_tilematrixset': 'GoogleMapsCompatible_Level7',
                'gibs_max_zoom': 7,
                'date_support': True, 'gibs_max_age_days': 5,
                'min_zoom': 2,
                'attribution': '© NASA GIBS / GHRSST',
                'intelligence_value': 'Suivi des glaces, routes arctiques'
            },
            # ── Événements, atmosphère, population (audit satellite 3.5) ─────────────────────────────────────────
            # Produits essayés sur des tuiles réelles le 09/12/2026 (audit, § 29) ; descriptions tirées de celles de la
            # NASA (Worldview, dépôt nasa-gibs/worldview) et des tables de couleurs officielles de GIBS.
            'gibs_viirs_flood_3day': {
                'name': 'VIIRS Inondations (fenêtre de 3 jours)',
                'description': 'Détections d\'eau VIIRS de NOAA-20 et NOAA-21 cumulées sur trois jours : rouge, '
                               'inondation (eau hors des références) ; jaune, inondation récurrente ; cyan, eau de '
                               'surface habituelle ; gris, données insuffisantes. Les ombres de nuages peuvent passer '
                               'pour de l\'eau : la NASA conseille de comparer avec les fausses couleurs M11-I2-I1 de '
                               'la même période',
                'type': 'gibs_wmts', 'category': 'thematic',
                'use_case': ['water', 'emergency', 'environment'],
                'requires_auth': False,
                'gibs_product': 'VIIRS_Combined_Flood_3-Day',
                'gibs_colormap': 'MODIS_Flood',
                'gibs_format': 'png',
                'gibs_tilematrixset': 'GoogleMapsCompatible_Level9',
                'gibs_max_zoom': 9,
                'date_support': True, 'gibs_max_age_days': 3,
                'min_zoom': 3,
                'attribution': '© NASA GIBS / LANCE',
                'intelligence_value': 'Détection d\'inondations à vérifier sur l\'imagerie'
            },
            'gibs_opera_dist_alert': {
                'name': 'OPERA Perturbations de la végétation (DIST-ALERT, 30 m)',
                'description': 'Baisse du couvert végétal par pixel de 30 m (Landsat et Sentinel-2 harmonisés), sans '
                               'cause attribuée : première détection, provisoire (deuxième détection), confirmée, pour '
                               'une perte de moins ou de plus de 50 % (rouge : confirmée, 50 % et plus) ; « terminée » '
                               'quand le couvert est revenu. Noir : observé, sans perturbation. Une date ne montre '
                               'que les zones acquises ce jour-là : une zone vide n\'a pas été observée, ce qui ne dit '
                               'rien de son état',
                'type': 'gibs_wmts', 'category': 'thematic',
                'use_case': ['environment', 'agriculture', 'emergency'],
                'requires_auth': False,
                'gibs_product': 'OPERA_L3_DIST-ALERT-HLS_Color_Index',
                'gibs_colormap': 'OPERA_Vegetation_Disturbance_Status',
                'gibs_format': 'png',
                'gibs_tilematrixset': 'GoogleMapsCompatible_Level12',
                'gibs_max_zoom': 12,
                'date_support': True, 'gibs_max_age_days': 6,
                'min_zoom': 5,
                'attribution': '© NASA GIBS / OPERA (JPL)',
                'coverage': 'Zones acquises à la date choisie (Landsat 8 et 9, Sentinel-2)'
            },
            **{
                f'gibs_hls_{code.lower()}': {
                    'name': f'HLS {label} couleurs naturelles (30 m)',
                    'description': (f'Couleurs naturelles {label} harmonisées par la NASA (HLS), à 30 m, servies '
                                    f'2 à 4 jours après le passage. Une date ne montre que les fauchées acquises ce '
                                    f'jour-là : une zone vide n\'a pas été acquise ; essayer les jours voisins. Sans '
                                    f'clé ni quota, au contraire de Copernicus (10 m)'),
                    'type': 'gibs_wmts', 'category': 'satellite',
                    'use_case': ['observation', 'general', 'urban', 'agriculture'],
                    'requires_auth': False,
                    'gibs_product': f'HLS_{code}_Nadir_BRDF_Adjusted_Reflectance',
                    'gibs_format': 'png',
                    'gibs_tilematrixset': 'GoogleMapsCompatible_Level12',
                    'gibs_max_zoom': 12,
                    'date_support': True, 'gibs_max_age_days': 6,
                    'min_zoom': 6,
                    'attribution': '© NASA GIBS / HLS' + (' ; contient des données Copernicus Sentinel modifiées'
                                                          if code == 'S30' else ' ; Landsat USGS/NASA'),
                    'coverage': 'Fauchées acquises à la date choisie'
                }
                for code, label in (('S30', 'Sentinel-2'), ('L30', 'Landsat 8 et 9'))
            },
            # Radar NISAR (bande L) : essai du 09/12/2026 (audit, piste « Ports », décision Q10 ; § 37). Description
            # tirée de celle de la NASA (Worldview). Affichage seulement : composition en fausses couleurs, sans table.
            'gibs_nisar_gcov': {
                'name': 'NISAR Radar bande L (fausses couleurs, 15 m)',
                'description': 'Rétrodiffusion radar de NISAR (NASA-ISRO), corrigée du relief, de jour comme de nuit, à '
                               'travers nuages et fumées ; une même trace est revue tous les 12 jours, et l\'image est '
                               'servie quelques jours après le passage. Fausses couleurs : polarisation directe (HH ou '
                               'VV) en rouge et bleu, croisée (HV ou VH) en vert ; végétation verte, villes et sols peu '
                               'végétalisés orange ou jaune, eau calme, sable sec et sol gelé bleus, eau agitée parfois '
                               'rouge. Des surfaces différentes peuvent prendre la même couleur. Une date ne montre que '
                               'les traces acquises ce jour-là : une zone vide n\'a pas été acquise. Image, pas une '
                               'mesure : aucune valeur n\'en est lue',
                'type': 'gibs_wmts', 'category': 'satellite',
                'use_case': ['maritime', 'observation', 'emergency'],
                'requires_auth': False,
                'gibs_product': 'NISAR_L2_Geocoded_Polarimetric_Covariance',
                'gibs_format': 'png',
                'gibs_tilematrixset': 'GoogleMapsCompatible_Level13',
                'gibs_max_zoom': 13,
                'date_support': True, 'gibs_max_age_days': 6,
                'min_zoom': 6,
                'attribution': '© NASA GIBS / NISAR (NASA-ISRO ; JPL, ASF DAAC)',
                'coverage': 'Traces acquises à la date choisie (orbite répétée tous les 12 jours)'
            },
            'gibs_imerg_precipitation': {
                'name': 'IMERG Précipitations (quotidien)',
                'description': 'Taux de pluie et de neige (mm/h) estimé par l\'algorithme IMERG : micro-ondes des '
                               'satellites de la constellation GPM, infrarouge des géostationnaires, pluviomètres ; '
                               'grille de 0,1° (11 km à l\'équateur). Image quotidienne de la NASA, faite des '
                               'estimations rapides (« Early ») puis des définitives (« Final », environ 4 mois après)',
                'type': 'gibs_wmts', 'category': 'thematic',
                'use_case': ['weather', 'water', 'agriculture', 'emergency'],
                'requires_auth': False,
                'gibs_product': 'IMERG_Precipitation_Rate',
                'gibs_colormap': 'GPM_Precipitation_Rate',
                'gibs_format': 'png',
                'gibs_tilematrixset': 'GoogleMapsCompatible_Level6',
                'gibs_max_zoom': 6,
                'date_support': True, 'gibs_max_age_days': 3,
                'min_zoom': 2,
                'attribution': '© NASA GIBS / GPM (PPS)'
            },
            'gibs_omps_n20_so2_pbl': {
                'name': 'OMPS NOAA-20 Dioxyde de soufre (couche limite)',
                'description': 'Colonne de SO₂ de la couche limite (vers 0,9 km d\'altitude), en unités Dobson, '
                               'échelle de moins de 1,5 à 4,5 DU et plus : pollution près de la surface, panaches. '
                               'Capteur à '
                               '25 km, une image par jour',
                'type': 'gibs_wmts', 'category': 'thematic',
                'use_case': ['pollution', 'environment', 'health', 'energy'],
                'requires_auth': False,
                'gibs_product': 'OMPS_NOAA20_SO2_Planetary_Boundary_Layer',
                'gibs_colormap': 'OMPS_SO2_Planetary_Boundary_Layer',
                'gibs_format': 'png',
                'gibs_tilematrixset': 'GoogleMapsCompatible_Level6',
                'gibs_max_zoom': 6,
                'date_support': True, 'gibs_max_age_days': 3,
                'min_zoom': 2,
                'attribution': '© NASA GIBS / NOAA'
            },
            # Référence statique : GIBS la sert au temps fictif 2899-12-31 ; son millésime est celui de l'estimation.
            'gibs_gpw_population_2020': {
                'name': 'Densité de population 2020 (GPWv4)',
                'description': 'Habitants par km², grille d\'environ 1 km (CIESIN, SEDAC) : recensements et registres '
                               'nationaux répartis sur quelque 12,5 millions d\'unités administratives, ajustés aux '
                               'totaux par pays des World Population Prospects de l\'ONU (révision 2015). Une '
                               'estimation pour 2020, non un comptage de cette année-là',
                'type': 'gibs_wmts', 'category': 'thematic',
                'use_case': ['population', 'development', 'urban'],
                'requires_auth': False,
                'gibs_product': 'GPW_Population_Density_2020',
                'gibs_colormap': 'GPW_Population_Density_2020',
                'gibs_format': 'png',
                'gibs_tilematrixset': 'GoogleMapsCompatible_Level7',
                'gibs_max_zoom': 7,
                'date_support': False,
                'vintage_label': 'estimation pour 2020 (GPWv4, révision 2015 des totaux de l\'ONU)',
                'min_zoom': 2,
                'attribution': '© NASA GIBS / CIESIN SEDAC',
            },
        }

        # Ajouter au catalogue
        self.all_layers.update(gibs_definitions)

        # Natif : le dernier niveau du TileMatrixSet (gibs_max_zoom). GIBS répond 400 au-delà (essai du 07/12/2026,
        # niveau 10 d'un jeu Level9) : le panneau agrandit les tuiles de ce niveau au lieu de les demander.
        for lid, layer in gibs_definitions.items():
            layer['native_zoom'] = layer['gibs_max_zoom']

        # Construire l'index des produits GIBS
        for layer_id, layer_data in gibs_definitions.items():
            product_id = layer_data.get('gibs_product')
            if product_id:
                self.gibs_products[product_id] = {
                    'layer_id': layer_id,
                    'name': layer_data['name'],
                    'format': layer_data.get('gibs_format', 'jpg'),
                    'tilematrixset': layer_data.get('gibs_tilematrixset', 'GoogleMapsCompatible_Level9'),
                    'max_zoom': layer_data['gibs_max_zoom']
                }

    def _init_copernicus_layers(self, auth_valid: bool = False) -> int:
        """
        Ajoute les couches Copernicus Sentinel-2.

        Toujours ajoutées pour que l'onglet "Avancé" soit peuplé.
        Si auth_valid=False, les couches reçoivent disabled_until_auth=True (le frontend affiche le badge 🔒).
        Aucune adresse WMS : celle de l'instance (`copernicus_wms_base`) ne sert qu'au serveur, qui demande les tuiles
        avec son jeton (audit satellite 2.1) ; elle ne sort pas dans `/api/layers`.

        Args:
            auth_valid: True si les credentials Copernicus sont valides et actifs

        Returns:
            Nombre de couches ajoutées
        """
        copernicus_layers = {}

        # Définir les couches disponibles sur Copernicus Dataspace
        # Note: Ces IDs correspondent au Configuration Utility CDSE (underscores, pas tirets)
        # Plage : départ au zoom 10 (chaque tuile coûte des unités de traitement ; le panneau n'en demande aucune
        # en dessous) ; natif à la résolution des bandes : 14 pour 10 m, 13 pour 20 m (SWIR, indice d'humidité).
        layers_definitions = {
            'copernicus_s2_truecolor': {
                'name': 'Sentinel-2 L2A True Color',
                'description': 'Imagerie Sentinel-2 en couleurs naturelles (RVB) via Copernicus Dataspace',
                'type': 'wms', 'category': 'satellite',
                'use_case': ['copernicus', 'observation', 'general'],
                'requires_auth': True,
                'wms_layers': 'TRUE_COLOR',
                'wms_version': '1.3.0',
                'wms_format': 'image/png',
                'attribution': '© Copernicus Sentinel Data',
                'resolution': '10m',
                'coverage': 'Global',
                'min_zoom': 10, 'native_zoom': 14
            },
            'copernicus_s2_ndvi': {
                'name': 'Sentinel-2 NDVI',
                'description': 'Indice de végétation NDVI (Normalized Difference Vegetation Index)',
                'type': 'wms', 'category': 'thematic',
                'use_case': ['copernicus', 'environment', 'agriculture'],
                'requires_auth': True,
                'wms_layers': 'NDVI',
                'wms_version': '1.3.0',
                'wms_format': 'image/png',
                'attribution': '© Copernicus Sentinel Data',
                'resolution': '10m',
                'coverage': 'Global',
                'min_zoom': 10, 'native_zoom': 14
            },
            'copernicus_s2_falsecolor': {
                'name': 'Sentinel-2 False Color Infrared',
                'description': 'Fausses couleurs infrarouge (NIR-R-G) pour végétation et structures',
                'type': 'wms', 'category': 'satellite',
                'use_case': ['copernicus', 'observation', 'agriculture'],
                'requires_auth': True,
                'wms_layers': 'FALSE_COLOR',
                'wms_version': '1.3.0',
                'wms_format': 'image/png',
                'attribution': '© Copernicus Sentinel Data',
                'resolution': '10m',
                'coverage': 'Global',
                'min_zoom': 10, 'native_zoom': 14
            },
            'copernicus_s2_moisture': {
                'name': 'Sentinel-2 Soil Moisture Index',
                'description': 'Indice d\'humidité du sol (Moisture Index)',
                'type': 'wms', 'category': 'thematic',
                'use_case': ['copernicus', 'environment', 'agriculture', 'drought'],
                'requires_auth': True,
                'wms_layers': 'MOISTURE_INDEX',
                'wms_version': '1.3.0',
                'wms_format': 'image/png',
                'attribution': '© Copernicus Sentinel Data',
                'resolution': '20m',  # B8A et B11, bandes à 20 m
                'coverage': 'Global',
                'min_zoom': 10, 'native_zoom': 13
            },
            'copernicus_s2_swir': {
                'name': 'Sentinel-2 SWIR (Shortwave Infrared)',
                'description': 'Bande infrarouge à ondes courtes - détection incendies, minéraux, végétation stress',
                'type': 'wms', 'category': 'thematic',
                'use_case': ['copernicus', 'fires', 'environment', 'geology'],
                'requires_auth': True,
                'wms_layers': 'SWIR',
                'wms_version': '1.3.0',
                'wms_format': 'image/png',
                'attribution': '© Copernicus Sentinel Data',
                'resolution': '20m',  # Résolution SWIR = 20m
                'coverage': 'Global',
                'min_zoom': 10, 'native_zoom': 13
            },
        }

        # Si pas authentifié, marquer les couches avec disabled_until_auth
        if not auth_valid:
            for layer in layers_definitions.values():
                layer['disabled_until_auth'] = True

        copernicus_layers.update(layers_definitions)
        self.all_layers.update(copernicus_layers)

        count = len(copernicus_layers)
        logger.info(f"[LayerCatalog] Copernicus activé: {count} couches ajoutées")
        return count

    def _test_copernicus_connection(self) -> bool:
        """
        Teste la connexion et la validité des credentials Copernicus via OAuth2.

        Utilise le flow client_credentials pour obtenir un token d'accès,
        puis teste un GetMap sur la couche TRUE_COLOR.

        Returns:
            True si les credentials sont valides et le service WMS répond
        """
        if not self._copernicus_client_id or not self._copernicus_client_secret:
            logger.debug("[LayerCatalog] Copernicus: credentials manquants")
            return False
        if not self._copernicus_wms_instance_id:
            logger.warning("[LayerCatalog] Copernicus: COPERNICUS_WMS_INSTANCE_ID absent — non configuré")
            return False

        try:
            # Étape 1 : Obtenir un token OAuth2 via client_credentials
            token_url = 'https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token'
            token_data = {
                'grant_type': 'client_credentials',
                'client_id': self._copernicus_client_id,
                'client_secret': self._copernicus_client_secret
            }
            token_resp = requests.post(token_url, data=token_data, timeout=10)
            if token_resp.status_code != 200:
                logger.warning(f"[LayerCatalog] Copernicus: échec OAuth2 ({token_resp.status_code}) — credentials invalides")
                return False

            token_json = token_resp.json()
            access_token = token_json.get('access_token')
            if not access_token:
                logger.warning("[LayerCatalog] Copernicus: pas de access_token dans la réponse OAuth2")
                return False

            # Étape 2 : Tester un GetMap WMS avec le token
            wms_url = f'https://sh.dataspace.copernicus.eu/ogc/wms/{self._copernicus_wms_instance_id}'
            test_params = {
                'SERVICE': 'WMS',
                'VERSION': '1.3.0',
                'REQUEST': 'GetMap',
                'LAYERS': 'TRUE_COLOR',
                'CRS': 'EPSG:4326',
                'BBOX': '48.8,2.3,48.9,2.4',
                'WIDTH': '64',
                'HEIGHT': '64',
                'FORMAT': 'image/png'
            }
            headers = {'Authorization': f'Bearer {access_token}'}
            wms_resp = requests.get(wms_url, params=test_params, headers=headers, timeout=15)

            if wms_resp.status_code == 200 and wms_resp.headers.get('Content-Type', '').startswith('image'):
                logger.info("[LayerCatalog] Copernicus: OAuth2 + WMS GetMap réussi")
                return True
            else:
                logger.warning(f"[LayerCatalog] Copernicus: GetMap retourne {wms_resp.status_code} ({wms_resp.headers.get('Content-Type', 'unknown')})")

        except requests.exceptions.Timeout:
            logger.warning("[LayerCatalog] Copernicus: timeout lors du test de connexion")
        except Exception as e:
            logger.warning(f"[LayerCatalog] Copernicus: test de connexion échoué - {e}")

        return False

    # ========================================
    # INDEXATION
    # ========================================

    def _build_indexes(self):
        """Construit les index rapides après chargement de toutes les couches."""
        # Index par use_case
        self.use_cases = {}
        for layer in self.all_layers.values():
            for uc in layer.get('use_case', []):
                self.use_cases[uc] = self.use_cases.get(uc, 0) + 1

        # Index par catégorie
        self.layers_by_category = {}
        for layer_id, layer in self.all_layers.items():
            cat = layer.get('category', 'other')
            if cat not in self.layers_by_category:
                self.layers_by_category[cat] = {}
            self.layers_by_category[cat][layer_id] = layer

        # Index par type
        self.layers_by_type = {}
        for layer_id, layer in self.all_layers.items():
            ltype = layer.get('type', 'unknown')
            if ltype not in self.layers_by_type:
                self.layers_by_type[ltype] = {}
            self.layers_by_type[ltype][layer_id] = layer
