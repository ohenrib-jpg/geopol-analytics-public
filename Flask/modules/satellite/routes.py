"""
Routes du module Satellite - Blueprint complet (v2)

Fournit toutes les routes API attendues par le frontend (satellite.js) :
- /satellite/api/layers          -> catalogue complet des couches
- /satellite/api/layers/<id>     -> metadonnees d'une couche
- /satellite/api/layer-url/<id>  -> URL (XYZ template, WMS, ou GIBS WMTS)
- /satellite/api/use-cases       -> liste des cas d'usage
- /satellite/api/recommend       -> recommandation de couches
- /satellite/api/copernicus/tile/<id>/<z>/<x>/<y> -> tuile Copernicus servie par le serveur (jeton gardé, quota)
- /satellite/api/advanced/quota  -> tuiles Copernicus restantes (visiteur, jour, mois)
- /satellite/api/advanced/status -> statut mode avance
- /satellite/api/advanced/enable -> activer mode avance (superadmin)
- /satellite/api/advanced/disable-> desactiver mode avance (superadmin)
- /satellite/api/health          -> health check
- /satellite/api/cache/clear     -> vider les détections YOLO en cache (superadmin)
- /satellite/                    -> page satellite_panel.html
"""

import os
import logging
import time
from datetime import datetime, timezone
from typing import Optional
from flask import Blueprint, jsonify, request, render_template, session
from Flask.context import AppContext
from .services.indices_service import NOT_AVAILABLE, IndicesUnavailable
from .services.copernicus_tiles import (HEALTH_KEY as _TILES_HEALTH_KEY, OFFICIAL_QUOTA as _CDSE_OFFICIAL_QUOTA,
                                        TILE_PX, ZOOM_OFFSET, CopernicusTileService, QuotaUnavailable, TileCache,
                                        TileQuota, TokenProvider, parse_period)
from .services.s2_acquisitions import S2Acquisitions, parse_bbox
from .services.gibs_colormap import GIBSColormapReader
from .schemas import validate_json, get_validation_error_response, YOLO_DETECT_SCHEMA, ADVANCED_ENABLE_SCHEMA, LAYER_URL_SCHEMA, INDICES_STATISTICS_SCHEMA, INDICES_REPORT_SCHEMA, INDICES_COMPARE_SCHEMA
from Flask.utils.access import login_quota, superadmin_required

logger = logging.getLogger(__name__)

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
# Routes d'images : limite de débit propre (une vue = 12 à 20 tuiles), en-tête de cache conservé (audit satellite C4, 2.4)
_TILE_PATHS = ('/satellite/api/copernicus/tile/', '/satellite/api/proxy/wms/')
_TILE_REQUESTS_PER_MINUTE = 600


def _wms_getmap_url(layer: dict, bbox, width: int, height: int) -> Optional[str]:
    """Adresse GetMap d'une couche WMS pour une emprise (min_lon, min_lat, max_lon, max_lat), en EPSG:4326 ; None
    s'il manque à la couche son adresse ou son nom de couche WMS. En WMS 1.3.0, l'axe de l'EPSG:4326 est latitude
    d'abord et le paramètre s'appelle CRS ; avant 1.3.0, longitude d'abord et SRS. Reprend la formule de l'ancien
    `Flask/Satellite/satellite_sources.py`, retiré avec ce paquet (audit satellite, lot 5)."""
    wms_url, wms_layers = layer.get('wms_url'), layer.get('wms_layers')
    if not wms_url or not wms_layers:
        return None
    version = layer.get('wms_version', '1.3.0')
    min_lon, min_lat, max_lon, max_lat = bbox
    if version == '1.3.0':
        ref, bbox_str = 'CRS', f"{min_lat},{min_lon},{max_lat},{max_lon}"
    else:
        ref, bbox_str = 'SRS', f"{min_lon},{min_lat},{max_lon},{max_lat}"
    return (f"{wms_url}?SERVICE=WMS&VERSION={version}&REQUEST=GetMap&LAYERS={wms_layers}&{ref}=EPSG:4326"
            f"&BBOX={bbox_str}&WIDTH={width}&HEIGHT={height}&FORMAT={layer.get('wms_format', 'image/png')}"
            f"&TRANSPARENT=TRUE")


def _public_layer(layer: dict) -> dict:
    """Fiche d'une couche telle qu'elle sort vers le navigateur. Une couche servie par le proxy du serveur garde son
    adresse WMS côté serveur : celle des couches EOS contient la clé du compte (`…/api/gis/wms/<clé>`). Le navigateur
    n'en a pas besoin, `/api/layer-url` lui donne l'adresse du proxy (audit satellite, S17)."""
    if layer.get('use_proxy'):
        return {k: v for k, v in layer.items() if k != 'wms_url'}
    return layer


def _get_user_friendly_error(exception: Exception) -> str:
    """
    Convertit une exception technique en un message d'erreur compréhensible pour l'utilisateur.

    Args:
        exception: Exception capturée

    Returns:
        Message d'erreur convivial
    """
    error_msg = str(exception).lower()

    # Catégorisation des erreurs courantes
    if 'connection' in error_msg or 'timeout' in error_msg:
        return "Impossible de se connecter au service distant. Vérifiez votre connexion Internet."

    elif 'authentication' in error_msg or 'credentials' in error_msg or 'token' in error_msg:
        return "Erreur d'authentification. Les identifiants sont incorrects ou ont expiré."

    elif 'not found' in error_msg or '404' in error_msg:
        return "La ressource demandée n'a pas été trouvée."

    elif 'rate limit' in error_msg or 'too many requests' in error_msg:
        return "Trop de requêtes envoyées. Veuillez patienter quelques instants."

    elif 'validation' in error_msg or 'invalid' in error_msg:
        return "Les données fournies sont invalides. Vérifiez le format des paramètres."

    elif 'permission' in error_msg or 'access denied' in error_msg or 'forbidden' in error_msg:
        return "Vous n'avez pas les autorisations nécessaires pour accéder à cette ressource."

    elif 'file not found' in error_msg:
        return "Fichier nécessaire non trouvé. Le système peut nécessiter une réinstallation."

    elif 'import' in error_msg:
        return "Une dépendance système est manquante. Contactez l'administrateur."

    elif 'memory' in error_msg or 'out of memory' in error_msg:
        return "Mémoire insuffisante. Essayez de réduire la charge de travail."

    # Par défaut, retourner un message générique mais plus convivial
    return "Une erreur technique est survenue. L'équipe technique a été notifiée."


def _make_error_response(exception: Exception, status_code: int = 500, include_debug: Optional[bool] = None) -> dict:
    """
    Crée une réponse d'erreur conviviale pour l'utilisateur.

    Args:
        exception: Exception capturée
        status_code: Code HTTP (par défaut 500)
        include_debug: Inclure l'erreur technique dans la réponse (pour le débogage).
                     Si None, utilise FLASK_DEBUG de l'environnement.

    Returns:
        Dictionnaire de réponse d'erreur
    """
    if include_debug is None:
        include_debug = os.environ.get('FLASK_DEBUG', 'false').lower() == 'true'

    error_response = {
        'success': False,
        'error': _get_user_friendly_error(exception)
    }
    if include_debug:
        error_response['debug_error'] = str(exception)
        error_response['exception_type'] = exception.__class__.__name__

    return error_response


def create_satellite_blueprint(ctx: AppContext, copernicus_credentials=None,
                                layer_catalog=None, gibs_service=None,
                                firms_service=None, indices_service=None,
                                image_acquisition_service=None, worldcover_service=None,
                                copernicus_tiles=None, s2_acquisitions=None, gibs_reader=None) -> Blueprint:
    """Cree le blueprint complet pour les routes satellite.

    Args:
        ctx: AppContext
        copernicus_credentials: dict optionnel {'client_id': ..., 'client_secret': ...}
        layer_catalog: Instance de LayerCatalog (nouveau)
        gibs_service: Instance de GIBSService (nouveau)
        firms_service: Instance de FIRMSService (nouveau)
        indices_service: Instance de IndicesService (nouveau)
        image_acquisition_service: Instance de ImageAcquisitionService (Copernicus + fallback)
        worldcover_service: Instance de WorldCoverService (ESA WorldCover vérifiée, audit satellite 0.7)
        copernicus_tiles: CopernicusTileService (essais) ; par défaut, celui du serveur (jeton gardé, cache, quota)
        s2_acquisitions: S2Acquisitions (essais) ; par défaut, le catalogue STAC public de CDSE (audit satellite 3.1)
        gibs_reader: GIBSColormapReader (essais) ; par défaut, celui du service GIBS (audit satellite 3.8)
    """

    bp = Blueprint('satellite', __name__, url_prefix='/satellite')

    # Référence au CacheManager global
    cache_manager = ctx.cache_manager

    # Rate limiting global (100 requêtes/minute par IP)
    def check_rate_limit(ip):
        """Vérifie si l'IP a dépassé la limite de 100 requêtes par minute."""
        cache_key = f"rate_limit:{ip}"
        now = time.time()
        window = 60  # 60 secondes
        limit = 100

        # Récupérer ou initialiser la liste des timestamps
        cache_entry = cache_manager.get(source="rate_limit", identifier=cache_key)
        if cache_entry:
            timestamps = cache_entry['data']['timestamps']
        else:
            timestamps = []

        # Nettoyer les timestamps hors fenêtre
        timestamps = [ts for ts in timestamps if now - ts < window]

        if len(timestamps) >= limit:
            return False, window  # Limite dépassée

        # Ajouter timestamp actuel
        timestamps.append(now)
        # Stocker dans le cache avec TTL = fenêtre + 1 seconde
        cache_manager.set(
            source="rate_limit",
            identifier=cache_key,
            data={'timestamps': timestamps},
            ttl_hours=(window + 1) / 3600  # Convertir en heures
        )
        return True, window - (now - timestamps[0]) if timestamps else window


    @bp.before_request
    def apply_rate_limit():
        """Applique le rate limiting global à toutes les routes (sauf exemptions)."""
        # Exempter certaines routes
        exempt_paths = ['/satellite/api/health', '/satellite/api/cache/stats', '/satellite/health']
        if request.path in exempt_paths:
            return
        if request.path.startswith(_TILE_PATHS):
            # Tuiles : la limite générale (100 par minute) serait dépassée par un simple déplacement de carte
            from Flask.utils.rate_limit import client_ip as _client_ip, hit as _hit
            if not _hit('sat_tiles', _client_ip(), _TILE_REQUESTS_PER_MINUTE, 60):
                response = jsonify({'success': False, 'retry_after': 60,
                                    'error': f'Trop de tuiles demandées ({_TILE_REQUESTS_PER_MINUTE} par minute).'})
                response.status_code = 429
                response.headers['Retry-After'] = '60'
                return response
            return

        # Derrière nginx, remote_addr vaut 127.0.0.1 pour tous : un compteur commun
        # limiterait l'ensemble des visiteurs à 100 requêtes par minute.
        from Flask.utils.rate_limit import client_ip as _client_ip
        client_ip = _client_ip()
        allowed, retry_after = check_rate_limit(client_ip)
        if not allowed:
            response = jsonify({
                'success': False,
                'error': 'Trop de requêtes. Limite: 100 requêtes par minute.',
                'retry_after': retry_after
            })
            response.status_code = 429
            response.headers['Retry-After'] = str(retry_after)
            return response

    @bp.after_request
    def add_security_headers(resp):
        """Applique les en-têtes de sécurité HTTP à toutes les réponses."""
        # Headers de sécurité recommandés par OWASP
        response_headers = {
            'X-Content-Type-Options': 'nosniff',
            'X-Frame-Options': 'DENY',
            'X-XSS-Protection': '1; mode=block',
            'Referrer-Policy': 'strict-origin-when-cross-origin',
            'Permissions-Policy': 'geolocation=(), microphone=(), camera=()'
        }

        # Content Security Policy (CSP) - politique restrictive par défaut
        # Autorise uniquement les ressources provenant de la même origine et les CDN connus
        csp_policy = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline' 'unsafe-eval' https://unpkg.com https://*.unpkg.com https://cdnjs.cloudflare.com https://cdn.jsdelivr.net; "  # GSAP et Chart.js du gabarit commun (C5)
            "style-src 'self' 'unsafe-inline' https://unpkg.com https://*.unpkg.com https://cdnjs.cloudflare.com; "  # nécessaire pour Tailwind
            "img-src 'self' data: blob: https://tile.openstreetmap.org https://*.tile.openstreetmap.org https://*.openstreetmap.org https://tile.openstreetmap.fr https://*.openstreetmap.fr https://tiles.stadiamaps.com https://*.stadiamaps.com https://tiles.maps.eox.at https://*.maps.eox.at https://server.arcgisonline.com https://*.arcgisonline.com https://mt1.google.com https://*.google.com https://*.googleapis.com https://*.gstatic.com https://gibs.earthdata.nasa.gov https://*.earthdata.nasa.gov https://firms.modaps.eosdis.nasa.gov https://*.modaps.eosdis.nasa.gov https://oceandata.sci.gsfc.nasa.gov https://*.sci.gsfc.nasa.gov https://earthexplorer.usgs.gov https://*.usgs.gov https://planetarycomputer.microsoft.com https://www.gebco.net https://*.gebco.net https://*.tile.opentopomap.org https://tiles.openseamap.org https://*.openseamap.org; "
            "connect-src 'self' https://tile.openstreetmap.org https://*.openstreetmap.org https://tile.openstreetmap.fr https://*.openstreetmap.fr https://tiles.stadiamaps.com https://*.stadiamaps.com https://tiles.maps.eox.at https://*.maps.eox.at https://server.arcgisonline.com https://*.arcgisonline.com https://mt1.google.com https://*.google.com https://*.googleapis.com https://*.gstatic.com https://gibs.earthdata.nasa.gov https://*.earthdata.nasa.gov https://firms.modaps.eosdis.nasa.gov https://*.modaps.eosdis.nasa.gov; "
            "font-src 'self' data: https://cdnjs.cloudflare.com; "
            "frame-ancestors 'none'; "
            "base-uri 'self'; "
            "form-action 'self'; "
            "object-src 'none';"
        )
        response_headers['Content-Security-Policy'] = csp_policy

        # HSTS - seulement en production (HTTPS)
        if request.is_secure:
            response_headers['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains'

        # Cache-Control pour les routes API (éviter la mise en cache des données dynamiques), sauf les images de tuiles,
        # qui gardent leur propre en-tête (un refus ou une erreur reste non mis en cache)
        tile_image = request.path.startswith(_TILE_PATHS) and resp.status_code == 200
        if request.path.startswith('/satellite/api') and not tile_image:
            response_headers['Cache-Control'] = 'no-store, max-age=0, must-revalidate'
            response_headers['Pragma'] = 'no-cache'
            response_headers['Expires'] = '0'

        for header, value in response_headers.items():
            resp.headers[header] = value
        return resp

    # --- Etat du mode avance (mutable via closure) ---
    advanced_state = {
        'enabled': False,
        'client_id': None,
        'client_secret': None,
        'copernicus_layers': {}
    }

    def _get_copernicus_layers(client_id, client_secret):
        """Couches Copernicus à déverrouiller : celles du catalogue, seule définition (nom, plage de zoom, bandes ; audit
        satellite, D4 ; PR S5). L'adresse WMS de l'instance n'en fait pas partie : elle ne sert qu'au serveur, qui
        demande les tuiles (audit satellite 2.1 ; avant, elle sortait dans `/api/layers`)."""
        if not layer_catalog:
            return {}
        return {lid: {} for lid in layer_catalog.get_all_layers() if lid.startswith('copernicus_')}

    def _get_all_layers():
        """Retourne toutes les couches (catalogue, couches Copernicus déverrouillées si le mode avancé est actif)."""
        layers = {}

        # 1. Couches du catalogue, seule définition des couches (l'ancien repli `Flask/Satellite/` n'en était qu'une
        # enveloppe, retirée au lot 5 de l'audit satellite)
        if layer_catalog:
            layers.update(layer_catalog.get_all_layers())
        else:
            logger.error("[SATELLITE] Catalogue des couches indisponible (layer_catalog=None) — liste vide")

        # 2. Couches Copernicus du catalogue, déverrouillées quand le mode avancé est actif. Sur une copie : le
        # catalogue est partagé par toutes les requêtes et garde son verrou (get_all_layers n'en copie que l'index)
        if advanced_state['enabled'] and advanced_state['copernicus_layers']:
            for lid in advanced_state['copernicus_layers']:
                if lid in layers:
                    layers[lid] = {k: v for k, v in layers[lid].items() if k != 'disabled_until_auth'}

        return layers

    # Auto-activation si credentials fournis au demarrage
    if copernicus_credentials:
        cid = copernicus_credentials.get('client_id', '')
        csec = copernicus_credentials.get('client_secret', '')
        if cid and csec:
            advanced_state['enabled'] = True
            advanced_state['client_id'] = cid
            advanced_state['client_secret'] = csec
            advanced_state['copernicus_layers'] = _get_copernicus_layers(cid, csec)
            logger.info(f"[SATELLITE] Mode avance auto-active ({len(advanced_state['copernicus_layers'])} couches Copernicus)")

    # ========================================
    # PAGE PRINCIPALE
    # ========================================

    @bp.route('/')
    def satellite_page():
        """Page principale du panneau satellite."""
        return render_template('satellite_panel.html')

    # ========================================
    # API - COUCHES
    # ========================================

    @bp.route('/api/layers')
    def api_layers():
        """Retourne toutes les couches disponibles avec pagination.

        Query params:
            use_case: filtre par cas d'usage (fires, observation, nightlights, etc.)
            page: numéro de page (default 1)
            limit: nombre d'éléments par page (default 200, max 200)
        """
        try:
            layers = _get_all_layers()

            # Exclure les couches désactivées (CORS bloqué, source morte, etc.)
            layers = {
                lid: layer for lid, layer in layers.items()
                if not layer.get('disabled', False)
            }

            # Filtre par use_case si specifie
            use_case_filter = request.args.get('use_case')
            if use_case_filter:
                layers = {
                    lid: layer for lid, layer in layers.items()
                    if use_case_filter in layer.get('use_case', [])
                }

            # Pagination
            page = max(1, int(request.args.get('page', 1)))
            limit = min(200, max(1, int(request.args.get('limit', 200))))
            offset = (page - 1) * limit
            
            layer_list = list(layers.items())
            paginated_layers = {lid: _public_layer(layer) for lid, layer in layer_list[offset:offset + limit]}
            
            total = len(layers)
            total_pages = (total + limit - 1) // limit
            has_next = page < total_pages
            has_prev = page > 1

            return jsonify({
                'success': True,
                'layers': paginated_layers,
                'pagination': {
                    'page': page,
                    'limit': limit,
                    'total': total,
                    'total_pages': total_pages,
                    'has_next': has_next,
                    'has_prev': has_prev
                },
                'advanced_enabled': advanced_state['enabled'],
                'use_cases': layer_catalog.get_use_cases() if layer_catalog else {}
            })
        except Exception as e:
            logger.error(f"[SATELLITE] Erreur /api/layers: {e}")
            error_response = _make_error_response(e, 500)
            error_response.update({
                'layers': {},
                'pagination': {},
                'advanced_enabled': False
            })
            return jsonify(error_response), 500

    @bp.route('/api/use-cases')
    def api_use_cases():
        """Retourne la liste des cas d'usage disponibles."""
        try:
            if layer_catalog:
                use_cases = layer_catalog.get_use_cases()
                # Compter les couches par use case
                all_layers = _get_all_layers()
                counts = {}
                for uc in use_cases:
                    counts[uc] = len([
                        l for l in all_layers.values()
                        if uc in l.get('use_case', [])
                    ])
                return jsonify({
                    'success': True,
                    'use_cases': use_cases,
                    'counts': counts
                })
            return jsonify({'success': True, 'use_cases': {}, 'counts': {}})
        except Exception as e:
            logger.error(f"[SATELLITE] Erreur /api/use-cases: {e}")
            return jsonify(_make_error_response(e, 500)), 500

    @bp.route('/api/layers/<layer_id>')
    def api_layer_detail(layer_id):
        """Retourne les metadonnees d'une couche specifique."""
        try:
            layers = _get_all_layers()
            if layer_id not in layers:
                return jsonify({
                    'success': False,
                    'error': f'Couche {layer_id} non trouvee'
                }), 404

            return jsonify({
                'success': True,
                'layer_id': layer_id,
                'layer': _public_layer(layers[layer_id])
            })
        except Exception as e:
            logger.error(f"[SATELLITE] Erreur /api/layers/{layer_id}: {e}")
            return jsonify(_make_error_response(e, 500)), 500

    @bp.route('/api/layer-url/<layer_id>', methods=['GET', 'POST'])
    def api_layer_url(layer_id):
        """Genere l'URL pour une couche (XYZ template, WMS, ou GIBS WMTS).

        Query params (GET):
            date: YYYY-MM-DD (pour les couches GIBS avec date_support)
            bbox: W,S,E,N (pour les couches WMS)
        """
        try:
            layers = _get_all_layers()
            if layer_id not in layers:
                return jsonify({
                    'success': False,
                    'error': f'Couche {layer_id} non trouvee'
                }), 404

            layer = layers[layer_id]

            # --- Couche GIBS WMTS (nouveau) ---
            if layer.get('type') == 'gibs_wmts' and gibs_service:
                date = request.args.get('date') if request.method == 'GET' else (
                    (request.get_json(silent=True) or {}).get('date')
                )
                result = gibs_service.get_wmts_url_for_layer(layer, date)
                served = {k: result.get(k) for k in ('requested_date', 'latest_date', 'served_check',
                                                     'unverified_reason', 'stale_series', 'max_age_days',
                                                     'max_age_hours', 'time', 'first_date', 'first_date_reason',
                                                     'vintage_label')}
                if result.get('error'):
                    # Aucune image servie pour cette date (ou plus aucune) : un échec dit, pas une couche vide
                    return jsonify({'success': False, 'error_code': result['error'], 'error': result['message'],
                                    'type': 'gibs_wmts', 'layer_id': layer_id, **served}), 404
                return jsonify({
                    'success': True,
                    'url': result['url_template'],
                    'type': 'gibs_wmts',
                    'layer_id': layer_id,
                    'date': result['date'],              # date de l'image servie (vérifiée sur GIBS si served_check)
                    **served,
                    'max_zoom': result['max_zoom'],      # dernier niveau du TileMatrixSet (lu par /map)
                    'min_zoom': layer.get('min_zoom'),
                    'native_zoom': layer.get('native_zoom'),
                    'format': result['format'],
                    'gibs_product': result['product'],
                    'date_support': layer.get('date_support', False)
                })

            # --- Mosaïque du Planetary Computer (ESA WorldCover) : adresse vérifiée par le serveur, tuiles lues par le
            #     navigateur ; une source en échec rend la couche « non disponible » avec sa raison (audit satellite 0.7)
            if layer.get('type') == 'pc_mosaic':
                resolved = worldcover_service.get_tile_template() if worldcover_service else {
                    'success': False, 'error': 'service WorldCover absent du serveur'}
                if not resolved.get('success'):
                    return jsonify({'success': False, 'error_code': 'source_unavailable',
                                    'error': f"non disponible : {resolved.get('error')}", 'type': 'pc_mosaic',
                                    'layer_id': layer_id, 'checked_at': resolved.get('checked_at')}), 503
                return jsonify({
                    'success': True,
                    'url': resolved['url_template'],
                    'type': 'xyz',
                    'layer_id': layer_id,
                    'min_zoom': layer.get('min_zoom'),
                    'native_zoom': layer.get('native_zoom'),
                    'source_min_zoom': resolved.get('source_min_zoom'),
                    'attribution': resolved.get('attribution'),
                    'vintage': resolved.get('vintage'),
                    'checked_at': resolved.get('checked_at'),
                    'date_support': False
                })

            # --- Fond local PMTiles (lu directement par le navigateur) ---
            # Plage du catalogue ; un natif inconnu reste absent (None), sans limite inventée (audit satellite, 1.2)
            if layer.get('pmtiles_url'):
                return jsonify({
                    'success': True,
                    'url': layer['pmtiles_url'],
                    'type': 'pmtiles',
                    'layer_id': layer_id,
                    'flavor': layer.get('flavor'),
                    'min_zoom': layer.get('min_zoom'),
                    'native_zoom': layer.get('native_zoom'),
                    'date_support': False
                })

            # --- Couche XYZ (tuiles) ---
            if 'url_template' in layer:
                return jsonify({
                    'success': True,
                    'url': layer['url_template'],
                    'type': 'xyz',
                    'layer_id': layer_id,
                    'min_zoom': layer.get('min_zoom'),
                    'native_zoom': layer.get('native_zoom'),
                    'subdomains': layer.get('subdomains'),
                    'date_support': False
                })

            # --- Couche WMS ---
            bbox = None
            width = 512
            height = 512

            if request.method == 'POST':
                data = request.get_json(silent=True) or {}
                bbox_raw = data.get('bbox')
                if isinstance(bbox_raw, list) and len(bbox_raw) == 4:
                    bbox = tuple(bbox_raw)
                elif isinstance(bbox_raw, str):
                    parts = bbox_raw.split(',')
                    if len(parts) == 4:
                        bbox = tuple(float(p) for p in parts)
                width = data.get('width', 512)
                height = data.get('height', 512)
            else:
                bbox_str = request.args.get('bbox')
                if bbox_str:
                    parts = bbox_str.split(',')
                    if len(parts) == 4:
                        bbox = tuple(float(p) for p in parts)
                width = request.args.get('width', 512, type=int)
                height = request.args.get('height', 512, type=int)

            # Couches Copernicus : tuiles servies par le serveur, qui garde le jeton et tient le quota (audit
            # satellite 2.1 ; avant : adresse WMS de l'instance, et jeton demandé par le navigateur à /advanced/token)
            if layer.get('requires_auth'):
                if not advanced_state['enabled'] or layer.get('disabled_until_auth'):
                    return jsonify({'success': False, 'error_code': 'not_configured', 'type': 'copernicus_tiles',
                                    'layer_id': layer_id,
                                    'error': 'non disponible : Copernicus non configuré sur le serveur'}), 503
                return jsonify({
                    'success': True,
                    'url': f'/satellite/api/copernicus/tile/{layer_id}/{{z}}/{{x}}/{{y}}',
                    'type': 'copernicus_tiles',
                    'layer_id': layer_id,
                    'tile_size': TILE_PX,
                    'zoom_offset': ZOOM_OFFSET,
                    'min_zoom': layer.get('min_zoom'),
                    'native_zoom': layer.get('native_zoom'),
                    'attribution': layer.get('attribution'),
                    'requires_auth': True,
                    'date_support': False,
                    # Période et plafond de nuages obligatoires sur chaque tuile (audit satellite 3.1) ; dates
                    # d'acquisition de la vue lues sur le catalogue public
                    'period_required': True,
                    'acquisitions_url': '/satellite/api/copernicus/acquisitions',
                })

            # Couches WMS publiques
            if layer.get('type') in ('wms', 'wms_proxy'):
                # Couches avec proxy CORS (OceanColor, Landsat, etc.)
                if layer.get('use_proxy'):
                    proxy_url = f'/satellite/api/proxy/wms/{layer_id}'
                    return jsonify({
                        'success': True,
                        'url': proxy_url,
                        'type': 'wms_proxy',
                        'layer_id': layer_id,
                        'wms_layers': layer.get('wms_layers'),
                        'wms_format': layer.get('wms_format', 'image/png'),
                        'wms_version': layer.get('wms_version', '1.3.0'),
                        'date_support': False,
                        'use_proxy': True
                    })

                wms_url = layer.get('wms_url')
                if bbox and layer.get('type') == 'wms':
                    wms_url = _wms_getmap_url(layer, bbox, width, height) or wms_url

                if wms_url:
                    return jsonify({
                        'success': True,
                        'url': wms_url,
                        'type': 'wms',
                        'layer_id': layer_id,
                        'wms_layers': layer.get('wms_layers'),
                        'wms_format': layer.get('wms_format', 'image/png'),
                        'date_support': False
                    })

            return jsonify({
                'success': False,
                'error': 'Impossible de generer l\'URL pour cette couche'
            }), 400

        except Exception as e:
            logger.error(f"[SATELLITE] Erreur /api/layer-url/{layer_id}: {e}")
            return jsonify(_make_error_response(e, 500)), 500

    @bp.route('/api/recommend', methods=['GET', 'POST'])
    def api_recommend():
        """Recommande des couches en fonction du contexte."""
        try:
            use_case = None
            if request.method == 'POST':
                data = request.get_json(silent=True) or {}
                use_case = data.get('use_case', 'general')
            else:
                use_case = request.args.get('use_case', 'general')

            recommendations = {
                'general': ['gibs_viirs_n21_truecolor', 's2cloudless', 'esri_world_imagery'],
                'conflict': ['gibs_viirs_n21_truecolor', 'gibs_viirs_n20_dnb', 'gibs_viirs_n21_i5_night',
                             'google_hybrid', 'esri_world_imagery'],
                'environment': ['gibs_viirs_n20_ndvi', 'gibs_viirs_n20_snow', 'esa_worldcover', 'opentopomap'],
                'maritime': ['gebco_bathymetry', 'gibs_ghrsst_sst', 'google_satellite'],
                'fires': ['nasa_firms_viirs', 'gibs_viirs_n21_m11i2i1', 'gibs_viirs_n21_i5_night', 'nasa_firms'],
                'thermal': ['gibs_viirs_n21_i5_night', 'gibs_viirs_n20_i5_night', 'gibs_goes_east_firetemp',
                            'gibs_himawari_ir'],
                'agriculture': ['gibs_viirs_n20_ndvi', 'esa_worldcover', 's2cloudless'],
                'nightlights': ['gibs_viirs_n20_dnb', 'gibs_viirs_nightlights', 'google_hybrid'],
            }

            if advanced_state['enabled']:
                adv_recs = {
                    'environment': ['copernicus_s2_ndvi', 'copernicus_s2_moisture'],
                    'fires': ['copernicus_s2_swir', 'copernicus_s2_truecolor'],
                    'agriculture': ['copernicus_s2_ndvi', 'copernicus_s2_moisture'],
                    'general': ['copernicus_s2_falsecolor', 'copernicus_s2_truecolor', 'copernicus_s2_swir'],
                }
                for key, layers_list in adv_recs.items():
                    if key in recommendations:
                        recommendations[key] = layers_list + recommendations[key]

            layer_ids = recommendations.get(use_case, recommendations['general'])

            all_layers = _get_all_layers()
            recommended = []
            for lid in layer_ids:
                if lid in all_layers:
                    info = dict(_public_layer(all_layers[lid]))
                    info['id'] = lid
                    recommended.append(info)

            return jsonify({
                'success': True,
                'use_case': use_case,
                'recommendations': recommended,
                'count': len(recommended)
            })
        except Exception as e:
            logger.error(f"[SATELLITE] Erreur /api/recommend: {e}")
            return jsonify(_make_error_response(e, 500)), 500

    # ========================================
    # API - TUILES COPERNICUS (servies par le serveur ; audit satellite 2.1, 2.2, 2.4)
    # ========================================
    # Le jeton OAuth du compte reste sur le serveur (avant : /advanced/token le donnait à tout visiteur, constat C1) ;
    # le quota compte les tuiles réellement demandées à Copernicus, après le cache (avant : les jetons, constat C3).

    _copernicus_token = TokenProvider(lambda: (advanced_state.get('client_id'), advanced_state.get('client_secret')))
    _tile_quota = TileQuota()

    def _tile_trace(trace):
        """Dernier appel à Copernicus (succès ou raison), lu par la santé des sources ; jamais le jeton."""
        import json as _json
        from Flask.utils.redis_cache import redis_conn
        r = redis_conn()
        if r:
            r.set(_TILES_HEALTH_KEY, _json.dumps(trace), ex=86400)

    if copernicus_tiles is None and layer_catalog is not None:
        copernicus_tiles = CopernicusTileService(
            token_provider=_copernicus_token, wms_base=layer_catalog.copernicus_wms_base,
            cache=TileCache(os.environ.get('COPERNICUS_TILE_CACHE_DIR')
                            or os.path.join(_REPO_ROOT, 'cache', 'copernicus_tiles')),
            quota=_tile_quota, health_store=_tile_trace)
    tile_quota = copernicus_tiles.quota if copernicus_tiles is not None else _tile_quota

    def _visitor_identity():
        """Qui consomme le quota par visiteur : le compte connecté, sinon l'adresse IP ; None pour le superadmin."""
        from Flask.utils.access import is_authenticated, is_superadmin
        from Flask.utils.rate_limit import client_ip as _client_ip
        if is_superadmin():
            return None
        if is_authenticated():
            from flask_login import current_user
            return f'u{current_user.get_id()}'
        return f'ip{_client_ip()}'

    @bp.route('/api/copernicus/tile/<layer_id>/<int:z>/<int:x>/<int:y>')
    def api_copernicus_tile(layer_id, z, x, y):
        """Tuile Copernicus de 512 px : du cache, ou demandée à Copernicus par le serveur, dans le quota. Un refus ou un
        échec est une réponse JSON avec sa raison (jamais une image vide)."""
        from flask import Response
        layer = _get_all_layers().get(layer_id) if layer_id.startswith('copernicus_') else None
        if layer is None:
            return jsonify({'success': False, 'error': f'Couche Copernicus {layer_id} non trouvee'}), 404
        if copernicus_tiles is None or not advanced_state['enabled'] or layer.get('disabled_until_auth'):
            return jsonify({'success': False, 'error_code': 'not_configured',
                            'error': 'non disponible : Copernicus non configuré sur le serveur'}), 503
        period, why = parse_period(request.args, datetime.now(timezone.utc).date())
        if period is None:
            return jsonify({'success': False, 'error_code': 'invalid_period', 'error': why}), 400
        result = copernicus_tiles.get_tile(layer_id, layer, z, x, y, _visitor_identity(), period)
        if result['status'] in ('hit', 'fetched'):
            resp = Response(result['body'], mimetype='image/png')
            resp.headers['Cache-Control'] = 'public, max-age=3600'
            resp.headers['X-Tile-Cache'] = 'hit' if result['status'] == 'hit' else 'miss'
            return resp
        resp = jsonify({'success': False, 'error_code': result['status'], 'error': result['reason'],
                        'quota_exceeded': result.get('quota_exceeded'), 'retry_after': result.get('retry_after')})
        resp.status_code = result['http_status']
        if result.get('retry_after'):
            resp.headers['Retry-After'] = str(int(result['retry_after']))
        return resp

    acquisitions = s2_acquisitions or S2Acquisitions()
    reader = gibs_reader or (GIBSColormapReader(gibs_service) if gibs_service else None)

    @bp.route('/api/gibs/value')
    def api_gibs_value():
        """Valeur d'une couche GIBS en un point (`layer`, `lat`, `lon`, `date` facultative) : couleur du pixel au niveau
        natif, lue dans la table de couleurs officielle de GIBS, rendue en intervalle ou en classe, avec la date de
        l'image servie (audit satellite 3.8). Une lecture impossible est dite avec sa raison, sans valeur."""
        layer_id = request.args.get('layer', '')
        layer = _get_all_layers().get(layer_id)
        if layer is None or layer.get('type') != 'gibs_wmts':
            return jsonify({'success': False, 'error_code': 'unknown_layer',
                            'error': f'couche GIBS {layer_id} absente du catalogue'}), 404
        try:
            lat, lon = float(request.args.get('lat', '')), float(request.args.get('lon', ''))
        except ValueError:
            return jsonify({'success': False, 'error_code': 'invalid_point',
                            'error': 'point invalide (lat et lon en degrés)'}), 400
        if reader is None:
            return jsonify({'success': False, 'error_code': 'not_configured',
                            'error': 'non disponible : service GIBS absent du serveur'}), 503
        date = request.args.get('date') or None
        result = reader.read(layer_id, layer, lat, lon, date)
        if not result.get('success'):
            status = {'not_readable': 422, 'invalid_point': 400, 'no_data_for_date': 404, 'no_data': 404,
                      'unknown_color': 422}.get(result.get('error_code'), 503)
            return jsonify({'success': False, 'error_code': result.get('error_code'),
                            'error': result.get('reason')}), status
        return jsonify({**result, 'lat': lat, 'lon': lon})

    @bp.route('/api/copernicus/acquisitions')
    def api_copernicus_acquisitions():
        """Acquisitions Sentinel-2 qui recoupent la vue (`bbox=W,S,E,N`), dans la période (`from`, `to`) et sous le
        plafond de nuages (`maxcc`) des tuiles : ce que montre l'image, daté (audit satellite 3.1). Lu sur le
        catalogue STAC public de CDSE, hors du quota des tuiles. Un échec est dit avec sa raison, sans liste."""
        period, why = parse_period(request.args, datetime.now(timezone.utc).date())
        if period is None:
            return jsonify({'success': False, 'error_code': 'invalid_period', 'error': why}), 400
        bbox, why = parse_bbox(request.args.get('bbox'))
        if bbox is None:
            return jsonify({'success': False, 'error_code': 'invalid_bbox', 'error': why}), 400
        result = acquisitions.search(bbox, period)
        if not result.get('success'):
            return jsonify({'success': False, 'error_code': 'source_unavailable',
                            'error': f"non disponible : {result.get('reason')}"}), 503
        return jsonify({**result, 'period': period, 'bbox': list(bbox)})

    @bp.route('/api/advanced/quota')
    def api_advanced_quota():
        """Tuiles Copernicus demandées et restantes : pour le visiteur (par heure), pour le site (part du jour, mois),
        sans rien compter. Sans compteur partagé, le quota n'est pas lisible : c'est dit (aucune valeur par défaut)."""
        try:
            state = tile_quota.state(_visitor_identity())
        except QuotaUnavailable as e:
            return jsonify({'success': False, 'error': f'non disponible : {e}'}), 503
        return jsonify({'success': True, 'unit': 'tuiles Copernicus demandées par le serveur (après cache)',
                        'tile_px': TILE_PX, 'official_quota': _CDSE_OFFICIAL_QUOTA, **state})

    # ========================================
    # API - MODE AVANCE
    # ========================================

    @bp.route('/api/advanced/status')
    def api_advanced_status():
        """Retourne le statut du mode avance."""
        return jsonify({
            'success': True,
            'enabled': advanced_state['enabled'],
            'copernicus_layers_count': len(advanced_state['copernicus_layers']),
            'provider': 'Copernicus Dataspace' if advanced_state['enabled'] else None
        })

    # Les identifiants Copernicus valent pour tous les visiteurs : les changer ou couper le mode avancé est réservé au
    # superadmin (audit satellite du 07/12/2026, constat C2, PR S3 ; avant : tout inscrit). Suppression pure : Q5.
    @bp.route('/api/advanced/enable', methods=['POST'])
    @superadmin_required
    def api_advanced_enable():
        """Active le mode avance avec les credentials Copernicus (superadmin)."""
        try:
            data = request.get_json(silent=True) or {}

            # Validation JSON schema
            is_valid, errors = validate_json(data, ADVANCED_ENABLE_SCHEMA, allow_additional=False)
            if not is_valid:
                error_response, status_code = get_validation_error_response(errors)
                return jsonify(error_response), status_code

            client_id = data.get('client_id', '').strip()
            client_secret = data.get('client_secret', '').strip()

            advanced_state['enabled'] = True
            advanced_state['client_id'] = client_id
            advanced_state['client_secret'] = client_secret
            advanced_state['copernicus_layers'] = _get_copernicus_layers(client_id, client_secret)
            _copernicus_token.reset()   # le jeton en mémoire venait peut-être d'autres identifiants

            logger.info(f"[SATELLITE] Mode avance active - {len(advanced_state['copernicus_layers'])} couches Copernicus")

            return jsonify({
                'success': True,
                'message': 'Mode avance active',
                'copernicus_layers_count': len(advanced_state['copernicus_layers'])
            })
        except Exception as e:
            logger.error(f"[SATELLITE] Erreur activation mode avance: {e}")
            return jsonify(_make_error_response(e, 500)), 500

    @bp.route('/api/advanced/disable', methods=['POST'])
    @superadmin_required
    def api_advanced_disable():
        """Desactive le mode avance, pour tous les visiteurs (superadmin)."""
        advanced_state['enabled'] = False
        advanced_state['client_id'] = None
        advanced_state['client_secret'] = None
        advanced_state['copernicus_layers'] = {}
        _copernicus_token.reset()

        logger.info("[SATELLITE] Mode avance desactive")

        return jsonify({
            'success': True,
            'message': 'Mode avance desactive'
        })

    # ========================================
    # API - PROXY WMS (contournement CORS)
    # ========================================

    @bp.route('/api/proxy/wms/<layer_id>')
    def api_proxy_wms(layer_id):
        """Proxy WMS pour contourner les restrictions CORS.

        Accepte les paramètres standards WMS (BBOX, WIDTH, HEIGHT, etc.)
        et relaie la requête au serveur WMS distant, retournant l'image.
        """
        try:
            import requests as req
            from flask import Response

            layers = _get_all_layers()
            if layer_id not in layers or not layers[layer_id].get('use_proxy'):
                return jsonify({'success': False, 'error': f'Couche proxy {layer_id} non trouvee'}), 404

            layer = layers[layer_id]
            wms_url = layer.get('wms_url')
            if not wms_url:
                return jsonify({'success': False, 'error': 'URL WMS manquante'}), 500

            # Construire les paramètres WMS depuis la query string
            wms_params = {
                'SERVICE': 'WMS',
                'VERSION': layer.get('wms_version', '1.3.0'),
                'REQUEST': 'GetMap',
                'LAYERS': layer.get('wms_layers', ''),
                'FORMAT': layer.get('wms_format', 'image/png'),
                'TRANSPARENT': 'TRUE',
            }

            # Repasser les paramètres de la requête client
            bbox = request.args.get('BBOX') or request.args.get('bbox')
            if bbox:
                wms_params['BBOX'] = bbox
            width = request.args.get('WIDTH') or request.args.get('width', '512')
            height = request.args.get('HEIGHT') or request.args.get('height', '512')
            wms_params['WIDTH'] = width
            wms_params['HEIGHT'] = height

            crs = request.args.get('CRS') or request.args.get('crs', 'EPSG:4326')
            wms_params['CRS'] = crs
            wms_params['SRS'] = crs  # compatibilité WMS 1.1.1

            # Requête au serveur WMS distant
            resp = req.get(wms_url, params=wms_params, timeout=20, stream=True)

            if resp.status_code != 200:
                logger.warning(f"[PROXY WMS] {layer_id}: serveur distant retourne {resp.status_code}")
                return jsonify({
                    'success': False,
                    'error': f'Serveur WMS distant: {resp.status_code}'
                }), resp.status_code

            content_type = resp.headers.get('Content-Type', layer.get('wms_format', 'image/png'))
            return Response(resp.content, content_type=content_type, headers={
                'Cache-Control': 'public, max-age=3600',
                'Access-Control-Allow-Origin': '*'
            })

        except Exception as e:
            # Le texte d'une exception peut contenir l'adresse de la source, clé EOS comprise : seul son type sort, vers
            # le visiteur comme vers le journal
            logger.error(f"[PROXY WMS] Erreur {layer_id}: {e.__class__.__name__}")
            return jsonify({'success': False, 'error': f'source injoignable ({e.__class__.__name__})'}), 502

    # ========================================
    # API - SANTE & CACHE
    # ========================================

    @bp.route('/api/health')
    def api_health():
        """Health check du module satellite."""
        layers = _get_all_layers()

        # Compter par type
        gibs_count = len([l for l in layers.values() if l.get('type') == 'gibs_wmts'])
        xyz_count = len([l for l in layers.values() if l.get('type') == 'xyz'])
        wms_count = len([l for l in layers.values() if l.get('type') == 'wms'])
        date_count = len([l for l in layers.values() if l.get('date_support')])

        # Compter par use case
        use_case_counts = {}
        for layer in layers.values():
            for uc in layer.get('use_case', []):
                use_case_counts[uc] = use_case_counts.get(uc, 0) + 1

        result = {
            'status': 'healthy',
            'module': 'satellite',
            'catalog_loaded': layer_catalog is not None,
            'gibs_available': gibs_service is not None,
            'firms_mode': firms_service.mode if firms_service else 'unavailable',
            'total_layers': len(layers),
            'gibs_layers': gibs_count,
            'xyz_layers': xyz_count,
            'wms_layers': wms_count,
            'date_enabled_layers': date_count,
            'advanced_enabled': advanced_state['enabled'],
            'copernicus_layers': len(advanced_state['copernicus_layers']),
            'layers_by_use_case': use_case_counts
        }

        return jsonify(result)

    @bp.route('/api/cache/clear', methods=['POST'])
    @superadmin_required
    def api_cache_clear():
        """Vide les détections YOLO gardées en cache (source `yolo_detection` du gestionnaire de cache), seul cache
        du panneau qu'on puisse vider sans effet de bord : les compteurs de débit (`rate_limit`) restent, les vider
        lèverait les limites. Avant le lot 5 de l'audit satellite, la route recréait un objet `SatelliteSources` et
        répondait « Cache vide » sans rien vider. Le nombre rendu est celui des fichiers effacés sur disque ; les
        entrées en mémoire et dans Redis (s'il est joint) de la même source sont effacées aussi, sans être comptées.
        Limite : `clear_source` rend 0 aussi quand il échoue (il consigne l'erreur) ; la route ne peut pas les
        distinguer."""
        try:
            if cache_manager is None:
                return jsonify({'success': False, 'error_code': 'cache_unavailable',
                                'error': 'non disponible : gestionnaire de cache absent'}), 503
            removed = cache_manager.clear_source('yolo_detection')
            logger.info(f"[SATELLITE] Cache YOLO vidé : {removed} fichier(s) sur disque")
            return jsonify({
                'success': True,
                'cleared': {'yolo_detection': {'disk_files': removed}},
                'kept': ['rate_limit'],
                'message': (f"{removed} fichier(s) de détections YOLO effacé(s) sur disque (entrées en mémoire, et "
                            f"dans Redis s'il est joint, effacées sans être comptées) ; compteurs de débit conservés"),
            })
        except Exception as e:
            logger.error(f"[SATELLITE] Erreur vidage cache: {e}")
            return jsonify(_make_error_response(e, 500)), 500

    @bp.route('/api/cache/stats')
    def api_cache_stats():
        """Retourne les statistiques du cache (Redis, mémoire, disque)."""
        try:
            stats = cache_manager.get_stats()
            return jsonify({
                'success': True,
                'cache_stats': stats
            })
        except Exception as e:
            logger.error(f"[SATELLITE] Erreur récupération stats cache: {e}")
            return jsonify(_make_error_response(e, 500)), 500

    @bp.route('/api/cache/performance')
    def api_cache_performance():
        """Retourne les métriques de performance du cache (hit rate, temps d'accès, etc.)."""
        try:
            stats = cache_manager.get_stats()
            # Extraire uniquement les métriques de performance
            performance_stats = stats.get('performance', {})
            # Ajouter des métriques supplémentaires si nécessaire
            return jsonify({
                'success': True,
                'performance': performance_stats,
                'timestamp': time.time()
            })
        except Exception as e:
            logger.error(f"[SATELLITE] Erreur récupération performance cache: {e}")
            return jsonify(_make_error_response(e, 500)), 500

    # ========================================
    # API - DETECTION YOLO
    # ========================================

    # Cache pour les réponses YOLO (600 secondes = 10 minutes) - Utilise CacheManager global
    # _yolo_cache = {}  # Remplacé par cache_manager
    # _yolo_cache_lock = threading.Lock()  # Plus besoin, cache_manager gère la concurrence

    @bp.route('/api/yolo/detect', methods=['POST'])
    @login_quota('query')
    def api_yolo_detect():
        """Détection YOLO via Celery worker (modèle chargé hors gunicorn).

        Body JSON:
            layer_id:  ID de la couche active (optionnel, fallback OSM)
            bounds:    "lng_min,lat_min,lng_max,lat_max"
            zoom:      Niveau de zoom (8-16, default 14)
            date:      Date YYYY-MM-DD optionnelle (couches GIBS)

        Returns:
            {success, detections, statistics, temporal_comparison, count}
        """
        data = request.get_json(silent=True)
        if not data:
            return jsonify({'success': False, 'error': 'JSON requis', 'detections': []}), 400

        # Validation JSON schema
        is_valid, errors = validate_json(data, YOLO_DETECT_SCHEMA, allow_additional=False)
        if not is_valid:
            error_response, status_code = get_validation_error_response(errors)
            error_response['detections'] = []
            return jsonify(error_response), status_code

        layer_id = data.get('layer_id') or 'openstreetmap'
        bbox_str = data.get('bounds')
        zoom = int(data.get('zoom', 14))
        detect_date = data.get('date')

        # Validation des paramètres
        try:
            parts = [float(p.strip()) for p in bbox_str.split(',')]
            if len(parts) != 4:
                raise ValueError(f"bbox_str invalide: {bbox_str}")
            lng_min, lat_min, lng_max, lat_max = parts
            if not (-180 <= lng_min <= 180) or not (-180 <= lng_max <= 180):
                raise ValueError("Longitude invalide")
            if not (-90 <= lat_min <= 90) or not (-90 <= lat_max <= 90):
                raise ValueError("Latitude invalide")
            zoom = max(8, min(16, zoom))
        except Exception as e:
            return jsonify({
                'success': False,
                'error': f'Paramètres invalides: {str(e)}',
                'detections': []
            }), 400

        # Quota YOLO (50/jour via Redis)
        from Flask.tasks.yolo_tasks import _yolo_quota_check
        allowed, remaining, used = _yolo_quota_check()
        if not allowed:
            return jsonify({
                'success': False,
                'error': f'Quota YOLO atteint ({used}/50 détections aujourd\'hui). Réessayez demain.',
                'detections': [],
                'quota': {'used': used, 'remaining': 0, 'limit': 50}
            }), 429

        # Cache check via CacheManager
        cache_key = f"{layer_id}:{bbox_str}:{zoom}:{detect_date or 'default'}"
        cache_entry = cache_manager.get(source="yolo_detection", identifier=cache_key)
        if cache_entry:
            cached_result = cache_entry['data']['result']
            logger.info(f"[YOLO] Cache hit pour {cache_key}")
            return jsonify({
                'success': True,
                'detections': cached_result.get('detections', []),
                'statistics': cached_result.get('statistics', {}),
                'temporal_comparison': cached_result.get('temporal_comparison', {}),
                'count': len([d for d in cached_result.get('detections', []) if not d.get('error')]),
                'cached': True,
                'quota': {'used': used, 'remaining': remaining, 'limit': 50}
            })

        # Dispatch Celery — synchrone avec timeout (l'utilisateur attend le résultat)
        try:
            from Flask.tasks.yolo_tasks import yolo_detect
            task = yolo_detect.delay(layer_id, bbox_str, zoom, detect_date)
            result = task.get(timeout=90)

            # Stocker dans le cache (TTL 10 minutes)
            if result.get('success'):
                cache_manager.set(
                    source="yolo_detection",
                    identifier=cache_key,
                    data={'result': result, 'cached_time': time.time()},
                    ttl_hours=0.1667
                )

            result['cached'] = False
            result['quota'] = {'used': used + 1, 'remaining': remaining - 1, 'limit': 50}
            return jsonify(result), 200 if result.get('success') else 500

        except Exception as e:
            logger.error(f"[YOLO] Erreur Celery detect: {e}", exc_info=True)
            return jsonify({
                'success': False,
                'error': f'erreur interne ({e.__class__.__name__})',   # jamais le texte de l'exception (audit 2.4)
                'detections': []
            }), 500

    @bp.route('/api/yolo/_detect_legacy', methods=['POST'])
    def api_yolo_detect_legacy():
        """[DÉSACTIVÉ] Détection d'objets YOLO sur une zone satellite avec cache.

        Body JSON:
            layer_id:  ID de la couche active (optionnel, fallback OSM)
            bounds:    "lng_min,lat_min,lng_max,lat_max"
            zoom:      Niveau de zoom (8-16, default 14)

        Returns:
            {success, detections: [...], statistics: {...}, temporal_comparison: {...}, count}
        """
        data = request.get_json(silent=True)
        if not data:
            return jsonify({'success': False, 'error': 'JSON requis', 'detections': []}), 400

        # Validation JSON schema
        is_valid, errors = validate_json(data, YOLO_DETECT_SCHEMA, allow_additional=False)
        if not is_valid:
            error_response, status_code = get_validation_error_response(errors)
            error_response['detections'] = []
            return jsonify(error_response), status_code

        layer_id = data.get('layer_id') or 'openstreetmap'
        bbox_str = data.get('bounds')
        zoom = int(data.get('zoom', 14))
        detect_date = data.get('date')  # Optionnel : date GIBS YYYY-MM-DD

        # Validation des paramètres
        try:
            parts = [float(p.strip()) for p in bbox_str.split(',')]
            if len(parts) != 4:
                raise ValueError(f"bbox_str invalide: {bbox_str}")
            lng_min, lat_min, lng_max, lat_max = parts
            
            # Validation des coordonnées géographiques
            if not (-180 <= lng_min <= 180) or not (-180 <= lng_max <= 180):
                raise ValueError("Longitude invalide")
            if not (-90 <= lat_min <= 90) or not (-90 <= lat_max <= 90):
                raise ValueError("Latitude invalide")
            
            # Validation du zoom
            zoom = max(8, min(16, zoom))
            
        except Exception as e:
            return jsonify({
                'success': False, 
                'error': f'Paramètres invalides: {str(e)}',
                'detections': []
            }), 400

        # Génération de la clé de cache (inclure la date si fournie)
        cache_key = f"{layer_id}:{bbox_str}:{zoom}:{detect_date or 'default'}"
        now = time.time()
        
        # Vérification du cache via CacheManager
        cache_entry = cache_manager.get(source="yolo_detection", identifier=cache_key)
        if cache_entry:
            # Données trouvées dans le cache (automatiquement valides grâce au TTL)
            cached_result = cache_entry['data']['result']
            cached_time = cache_entry['data']['cached_time']
            logger.info(f"[YOLO] Cache hit pour {cache_key} (via CacheManager)")
            return jsonify({
                'success': True,
                'detections': cached_result.get('detections', []),
                'statistics': cached_result.get('statistics', {}),
                'temporal_comparison': cached_result.get('temporal_comparison', {}),
                'count': len([d for d in cached_result.get('detections', []) if not d.get('error')]),
                'cached': True
            })

        try:
            from Flask.modules.satellite.services.yolo_service import YOLOSatelliteDetector
            detector = YOLOSatelliteDetector()
            result = detector.detect_in_bounds(layer_id, bbox_str, zoom, layer_catalog, detect_date)
            
            # Stocker dans le cache via CacheManager (TTL 10 minutes = 0.1667 heures)
            cache_manager.set(
                source="yolo_detection",
                identifier=cache_key,
                data={'result': result, 'cached_time': now},
                ttl_hours=0.1667  # 600 secondes
            )
            
            # detect_in_bounds() retourne toujours une liste
            if isinstance(result, list):
                # Cas d'erreur structurée : zone trop large (seul élément avec class='zone_trop_large')
                if result and isinstance(result[0], dict) and result[0].get('class') == 'zone_trop_large':
                    return jsonify({
                        'success': False,
                        'error': result[0].get('error', 'Zone trop large — zoomez davantage'),
                        'detections': []
                    }), 400
                # Cas normal : liste de vraies détections
                return jsonify({
                    'success': True,
                    'detections': result,
                    'count': len(result),
                    'statistics': {},
                    'temporal_comparison': {},
                    'cached': False
                })
            elif isinstance(result, dict) and 'detections' in result:
                # Format dict (compatibilité future)
                return jsonify({
                    'success': True,
                    'detections': result.get('detections', []),
                    'statistics': result.get('statistics', {}),
                    'temporal_comparison': result.get('temporal_comparison', {}),
                    'count': len(result.get('detections', [])),
                    'cached': False
                })
            else:
                logger.error(f"[YOLO] Format de résultat inattendu: {type(result)}")
                return jsonify({
                    'success': False,
                    'error': f'Format de résultat inattendu: {type(result)}',
                    'detections': []
                }), 500

        except ImportError as e:
            err = str(e)
            if 'ultralytics' in err or 'Pillow' in err:
                return jsonify({
                    'success': False,
                    'error': f'Dépendances manquantes: {err}',
                    'detections': []
                })
            logger.error(f"[SATELLITE] Import error YOLO: {e}")
            return jsonify({'success': False, 'error': err, 'detections': []}), 500

        except FileNotFoundError as e:
            logger.warning(f"[SATELLITE] Modèle YOLO manquant: {e}")
            return jsonify({
                'success': False,
                'error': 'Modèle YOLO non trouvé. Installez-le dans la racine du projet.',
                'detections': []
            })

        except Exception as e:
            logger.error(f"[SATELLITE] Erreur YOLO detect: {e}", exc_info=True)
            return jsonify({
                'success': False, 
                'error': f'erreur interne ({e.__class__.__name__})',
                'detections': []
            }), 500

    # ========================================
    # NOUVELLES ROUTES - Comparaison temporelle avancée
    # ========================================

    @bp.route('/api/yolo/history', methods=['GET'])
    def api_yolo_history():
        """Récupère l'historique des détections pour une zone.

        Query parameters:
            layer_id: ID de la couche
            bounds: "lng_min,lat_min,lng_max,lat_max"
            zoom: niveau de zoom (8-16)
            limit: nombre maximum d'entrées (défaut 10)

        Returns:
            Liste des enregistrements avec timestamp, détections et statistiques.
        """
        layer_id = request.args.get('layer_id')
        bbox_str = request.args.get('bounds')
        zoom = request.args.get('zoom', type=int, default=14)
        limit = request.args.get('limit', type=int, default=10)

        if not layer_id or not bbox_str:
            return jsonify({'success': False, 'error': 'layer_id et bounds requis', 'history': []}), 400

        try:
            parts = [float(p.strip()) for p in bbox_str.split(',')]
            if len(parts) != 4:
                raise ValueError(f"bbox_str invalide: {bbox_str}")
            lng_min, lat_min, lng_max, lat_max = parts
            bbox = (lng_min, lat_min, lng_max, lat_max)
        except Exception as e:
            return jsonify({'success': False, 'error': f'Bounds invalides: {str(e)}', 'history': []}), 400

        try:
            from Flask.modules.satellite.services.yolo_service import YOLOSatelliteDetector
            detector = YOLOSatelliteDetector()
            history = detector.get_detection_history(layer_id, bbox, zoom, limit)
            # Convertir les DetectionRecord en dict serializable
            history_data = []
            for record in history:
                history_data.append({
                    'timestamp': record.timestamp,
                    'layer_id': record.layer_id,
                    'bbox': record.bbox,
                    'zoom': record.zoom,
                    'detections': record.detections,
                    'stats': record.stats,
                    'detection_metrics': record.detection_metrics
                })
            return jsonify({
                'success': True,
                'history': history_data,
                'count': len(history_data)
            })
        except Exception as e:
            logger.error(f"[SATELLITE] Erreur récupération historique: {e}", exc_info=True)
            return jsonify({'success': False, 'error': f'erreur interne ({e.__class__.__name__})', 'history': []}), 500

    @bp.route('/api/yolo/compare', methods=['POST'])
    @login_quota('query')
    def api_yolo_compare():
        """Compare deux timestamps de détections via Celery worker.

        Body JSON:
            layer_id: ID de la couche
            bounds: "lng_min,lat_min,lng_max,lat_max"
            zoom: niveau de zoom
            timestamp1: timestamp UNIX première détection
            timestamp2: timestamp UNIX seconde détection

        Returns:
            Comparaison détaillée entre les deux timestamps.
        """
        data = request.get_json(silent=True)
        if not data:
            return jsonify({'success': False, 'error': 'JSON requis', 'comparison': {}}), 400

        layer_id = data.get('layer_id')
        bbox_str = data.get('bounds')
        zoom = data.get('zoom', 14)
        timestamp1 = data.get('timestamp1')
        timestamp2 = data.get('timestamp2')

        if not layer_id or not bbox_str or timestamp1 is None or timestamp2 is None:
            return jsonify({'success': False, 'error': 'Paramètres manquants', 'comparison': {}}), 400

        try:
            parts = [float(p.strip()) for p in bbox_str.split(',')]
            if len(parts) != 4:
                raise ValueError(f"bbox_str invalide: {bbox_str}")
            zoom = max(8, min(16, int(zoom)))
            timestamp1 = float(timestamp1)
            timestamp2 = float(timestamp2)
        except Exception as e:
            return jsonify({'success': False, 'error': f'Paramètres invalides: {str(e)}', 'comparison': {}}), 400

        # Quota YOLO
        from Flask.tasks.yolo_tasks import _yolo_quota_check
        allowed, remaining, used = _yolo_quota_check()
        if not allowed:
            return jsonify({
                'success': False,
                'error': f'Quota YOLO atteint ({used}/50). Réessayez demain.',
                'comparison': {}
            }), 429

        try:
            from Flask.tasks.yolo_tasks import yolo_compare
            task = yolo_compare.delay(layer_id, bbox_str, zoom, timestamp1, timestamp2)
            result = task.get(timeout=90)
            return jsonify(result), 200 if result.get('success') else (404 if 'non disponibles' in result.get('error', '') else 500)
        except Exception as e:
            logger.error(f"[SATELLITE] Erreur Celery compare: {e}", exc_info=True)
            return jsonify({'success': False, 'error': f'erreur interne ({e.__class__.__name__})', 'comparison': {}}), 500

    # ========================================
    # INDICES ET STATISTIQUES SPATIALES
    # ========================================

    @bp.route('/api/indices/statistics', methods=['POST'])
    def api_indices_statistics():
        """Calcule les statistiques d'un indice sur une zone géographique."""
        try:
            # Validation des données
            data = request.get_json()
            if not data:
                return jsonify({'success': False, 'error': 'Données JSON requises'}), 400

            is_valid, errors = validate_json(data, INDICES_STATISTICS_SCHEMA)
            if not is_valid:
                return jsonify({
                    'success': False,
                    'error': 'Validation des données échouée',
                    'validation_errors': errors
                }), 400

            # Extraction des paramètres
            layer_id = data.get('layer_id')
            bounds_str = data.get('bounds')
            zoom = data.get('zoom', 14)
            date = data.get('date')

            # Parser le bbox
            try:
                bounds_parts = [float(p.strip()) for p in bounds_str.split(',')]
                if len(bounds_parts) != 4:
                    raise ValueError(f"bounds invalide: {bounds_str}")
                lng_min, lat_min, lng_max, lat_max = bounds_parts
                bbox = (lng_min, lat_min, lng_max, lat_max)
            except Exception as e:
                return jsonify({'success': False, 'error': f'Format bounds invalide: {e}'}), 400

            # Vérifier que le service est disponible
            if not indices_service:
                return jsonify({'success': False, 'error': 'Service d\'indices non disponible'}), 503

            # Calculer les statistiques
            statistics = indices_service.calculate_statistics(layer_id, bbox, zoom, date)

            # Ajouter des métadonnées de réponse
            response = {
                'success': True,
                'data': statistics,
                'cached': statistics.get('cached', False),
                'timestamp': time.time()
            }

            return jsonify(response)

        except IndicesUnavailable as e:
            # Façade non branchée (audit satellite 0.8, B8) : dite, avec sa raison
            return jsonify({'success': False, 'error_code': 'not_available', 'error': str(e)}), 503
        except ValueError as e:
            logger.warning(f"[INDICES] Erreur validation: {e}")
            return jsonify({'success': False, 'error': str(e)}), 400
        except Exception as e:
            logger.error(f"[INDICES] Erreur calcul statistiques: {e}", exc_info=True)
            return jsonify({'success': False, 'error': f'erreur interne ({e.__class__.__name__})'}), 500

    @bp.route('/api/indices/report', methods=['POST'])
    @login_quota('report')
    def api_indices_report():
        """Génère un rapport analytique complet avec visualisations."""
        try:
            # Validation des données
            data = request.get_json()
            if not data:
                return jsonify({'success': False, 'error': 'Données JSON requises'}), 400

            is_valid, errors = validate_json(data, INDICES_REPORT_SCHEMA)
            if not is_valid:
                return jsonify({
                    'success': False,
                    'error': 'Validation des données échouée',
                    'validation_errors': errors
                }), 400

            # Extraction des paramètres
            layer_id = data.get('layer_id')
            bounds_str = data.get('bounds')
            zoom = data.get('zoom', 14)
            date = data.get('date')
            report_format = data.get('format', 'json')

            # Parser le bbox
            try:
                bounds_parts = [float(p.strip()) for p in bounds_str.split(',')]
                if len(bounds_parts) != 4:
                    raise ValueError(f"bounds invalide: {bounds_str}")
                lng_min, lat_min, lng_max, lat_max = bounds_parts
                bbox = (lng_min, lat_min, lng_max, lat_max)
            except Exception as e:
                return jsonify({'success': False, 'error': f'Format bounds invalide: {e}'}), 400

            # Vérifier que le service est disponible
            if not indices_service:
                return jsonify({'success': False, 'error': 'Service d\'indices non disponible'}), 503

            # Option 1: Si des statistiques sont fournies, les utiliser
            # Option 2: Sinon, calculer les statistiques
            if data.get('statistics'):
                statistics = data.get('statistics')
            else:
                # Calculer les statistiques d'abord
                statistics = indices_service.calculate_statistics(layer_id, bbox, zoom, date)

            # Générer le rapport
            report = indices_service.generate_report(statistics, format=report_format)

            # Préparer la réponse
            response = {
                'success': True,
                'data': report,
                'cached': report.get('cached', False),
                'timestamp': time.time()
            }

            return jsonify(response)

        except IndicesUnavailable as e:
            # Façade non branchée (audit satellite 0.8, B8) : dite, avec sa raison
            return jsonify({'success': False, 'error_code': 'not_available', 'error': str(e)}), 503
        except ValueError as e:
            logger.warning(f"[INDICES] Erreur validation: {e}")
            return jsonify({'success': False, 'error': str(e)}), 400
        except Exception as e:
            logger.error(f"[INDICES] Erreur génération rapport: {e}", exc_info=True)
            return jsonify({'success': False, 'error': f'erreur interne ({e.__class__.__name__})'}), 500

    @bp.route('/api/indices/compare', methods=['POST'])
    def api_indices_compare():
        """Compare les statistiques d'un indice entre deux dates."""
        try:
            # Validation des données
            data = request.get_json()
            if not data:
                return jsonify({'success': False, 'error': 'Données JSON requises'}), 400

            is_valid, errors = validate_json(data, INDICES_COMPARE_SCHEMA)
            if not is_valid:
                return jsonify({
                    'success': False,
                    'error': 'Validation des données échouée',
                    'validation_errors': errors
                }), 400

            # Extraction des paramètres
            layer_id = data.get('layer_id')
            bounds_str = data.get('bounds')
            zoom = data.get('zoom', 14)
            date1 = data.get('date1')
            date2 = data.get('date2')

            # Parser le bbox
            try:
                bounds_parts = [float(p.strip()) for p in bounds_str.split(',')]
                if len(bounds_parts) != 4:
                    raise ValueError(f"bounds invalide: {bounds_str}")
                lng_min, lat_min, lng_max, lat_max = bounds_parts
                bbox = (lng_min, lat_min, lng_max, lat_max)
            except Exception as e:
                return jsonify({'success': False, 'error': f'Format bounds invalide: {e}'}), 400

            # Vérifier que le service est disponible
            if not indices_service:
                return jsonify({'success': False, 'error': 'Service d\'indices non disponible'}), 503

            # Effectuer la comparaison
            comparison = indices_service.compare_indices(layer_id, bbox, zoom, date1, date2)

            # Préparer la réponse
            response = {
                'success': True,
                'data': comparison,
                'cached': comparison.get('cached', False),
                'timestamp': time.time()
            }

            return jsonify(response)

        except IndicesUnavailable as e:
            # Façade non branchée (audit satellite 0.8, B8) : dite, avec sa raison
            return jsonify({'success': False, 'error_code': 'not_available', 'error': str(e)}), 503
        except ValueError as e:
            logger.warning(f"[INDICES] Erreur validation: {e}")
            return jsonify({'success': False, 'error': str(e)}), 400
        except Exception as e:
            logger.error(f"[INDICES] Erreur comparaison indices: {e}", exc_info=True)
            return jsonify({'success': False, 'error': f'erreur interne ({e.__class__.__name__})'}), 500

    @bp.route('/api/indices/ndvi', methods=['POST'])
    def api_indices_ndvi():
        """Calcule le NDVI (Normalized Difference Vegetation Index)."""
        try:
            # Validation des données
            data = request.get_json()
            if not data:
                return jsonify({'success': False, 'error': 'Données JSON requises'}), 400

            is_valid, errors = validate_json(data, INDICES_STATISTICS_SCHEMA)
            if not is_valid:
                return jsonify({
                    'success': False,
                    'error': 'Validation des données échouée',
                    'validation_errors': errors
                }), 400

            # Extraction des paramètres
            layer_id = data.get('layer_id')
            bounds_str = data.get('bounds')
            zoom = data.get('zoom', 14)
            date = data.get('date')

            # Parser le bbox
            try:
                bounds_parts = [float(p.strip()) for p in bounds_str.split(',')]
                if len(bounds_parts) != 4:
                    raise ValueError(f"bounds invalide: {bounds_str}")
                lng_min, lat_min, lng_max, lat_max = bounds_parts
                bbox = (lng_min, lat_min, lng_max, lat_max)
            except Exception as e:
                return jsonify({'success': False, 'error': f'Format bounds invalide: {e}'}), 400

            # Vérifier que le service est disponible
            if not indices_service:
                return jsonify({'success': False, 'error': 'Service d\'indices non disponible'}), 503

            # Calculer le NDVI
            ndvi_result = indices_service.calculate_ndvi(layer_id, bbox, zoom, date)

            # Préparer la réponse
            response = {
                'success': True,
                'data': ndvi_result,
                'cached': ndvi_result.get('cached', False),
                'timestamp': time.time()
            }

            return jsonify(response)

        except IndicesUnavailable as e:
            # Façade non branchée (audit satellite 0.8, B8) : dite, avec sa raison
            return jsonify({'success': False, 'error_code': 'not_available', 'error': str(e)}), 503
        except ValueError as e:
            logger.warning(f"[INDICES] Erreur validation NDVI: {e}")
            return jsonify({'success': False, 'error': str(e)}), 400
        except Exception as e:
            logger.error(f"[INDICES] Erreur calcul NDVI: {e}", exc_info=True)
            return jsonify({'success': False, 'error': f'erreur interne ({e.__class__.__name__})'}), 500

    @bp.route('/api/indices/ndwi', methods=['POST'])
    def api_indices_ndwi():
        """Calcule le NDWI (Normalized Difference Water Index)."""
        try:
            # Validation des données
            data = request.get_json()
            if not data:
                return jsonify({'success': False, 'error': 'Données JSON requises'}), 400

            is_valid, errors = validate_json(data, INDICES_STATISTICS_SCHEMA)
            if not is_valid:
                return jsonify({
                    'success': False,
                    'error': 'Validation des données échouée',
                    'validation_errors': errors
                }), 400

            # Extraction des paramètres
            layer_id = data.get('layer_id')
            bounds_str = data.get('bounds')
            zoom = data.get('zoom', 14)
            date = data.get('date')

            # Parser le bbox
            try:
                bounds_parts = [float(p.strip()) for p in bounds_str.split(',')]
                if len(bounds_parts) != 4:
                    raise ValueError(f"bounds invalide: {bounds_str}")
                lng_min, lat_min, lng_max, lat_max = bounds_parts
                bbox = (lng_min, lat_min, lng_max, lat_max)
            except Exception as e:
                return jsonify({'success': False, 'error': f'Format bounds invalide: {e}'}), 400

            # Vérifier que le service est disponible
            if not indices_service:
                return jsonify({'success': False, 'error': 'Service d\'indices non disponible'}), 503

            # Calculer le NDWI
            ndwi_result = indices_service.calculate_ndwi(layer_id, bbox, zoom, date)

            # Préparer la réponse
            response = {
                'success': True,
                'data': ndwi_result,
                'cached': ndwi_result.get('cached', False),
                'timestamp': time.time()
            }

            return jsonify(response)

        except IndicesUnavailable as e:
            # Façade non branchée (audit satellite 0.8, B8) : dite, avec sa raison
            return jsonify({'success': False, 'error_code': 'not_available', 'error': str(e)}), 503
        except ValueError as e:
            logger.warning(f"[INDICES] Erreur validation NDWI: {e}")
            return jsonify({'success': False, 'error': str(e)}), 400
        except Exception as e:
            logger.error(f"[INDICES] Erreur calcul NDWI: {e}", exc_info=True)
            return jsonify({'success': False, 'error': f'erreur interne ({e.__class__.__name__})'}), 500

    @bp.route('/api/indices/ndmi', methods=['POST'])
    def api_indices_ndmi():
        """Calcule le NDMI (Normalized Difference Moisture Index)."""
        try:
            # Validation des données
            data = request.get_json()
            if not data:
                return jsonify({'success': False, 'error': 'Données JSON requises'}), 400

            is_valid, errors = validate_json(data, INDICES_STATISTICS_SCHEMA)
            if not is_valid:
                return jsonify({
                    'success': False,
                    'error': 'Validation des données échouée',
                    'validation_errors': errors
                }), 400

            # Extraction des paramètres
            layer_id = data.get('layer_id')
            bounds_str = data.get('bounds')
            zoom = data.get('zoom', 14)
            date = data.get('date')

            # Parser le bbox
            try:
                bounds_parts = [float(p.strip()) for p in bounds_str.split(',')]
                if len(bounds_parts) != 4:
                    raise ValueError(f"bounds invalide: {bounds_str}")
                lng_min, lat_min, lng_max, lat_max = bounds_parts
                bbox = (lng_min, lat_min, lng_max, lat_max)
            except Exception as e:
                return jsonify({'success': False, 'error': f'Format bounds invalide: {e}'}), 400

            # Vérifier que le service est disponible
            if not indices_service:
                return jsonify({'success': False, 'error': 'Service d\'indices non disponible'}), 503

            # Calculer le NDMI
            ndmi_result = indices_service.calculate_ndmi(layer_id, bbox, zoom, date)

            # Préparer la réponse
            response = {
                'success': True,
                'data': ndmi_result,
                'cached': ndmi_result.get('cached', False),
                'timestamp': time.time()
            }

            return jsonify(response)

        except IndicesUnavailable as e:
            # Façade non branchée (audit satellite 0.8, B8) : dite, avec sa raison
            return jsonify({'success': False, 'error_code': 'not_available', 'error': str(e)}), 503
        except ValueError as e:
            logger.warning(f"[INDICES] Erreur validation NDMI: {e}")
            return jsonify({'success': False, 'error': str(e)}), 400
        except Exception as e:
            logger.error(f"[INDICES] Erreur calcul NDMI: {e}", exc_info=True)
            return jsonify({'success': False, 'error': f'erreur interne ({e.__class__.__name__})'}), 500

    @bp.route('/api/indices/available', methods=['GET'])
    def api_indices_available():
        """Liste les couches d'indices disponibles (NDVI, NDWI, etc.)."""
        try:
            if not indices_service:
                return jsonify({'success': False, 'error': 'Service d\'indices non disponible'}), 503

            # Retourner les indices supportés
            indices = {
                'ndvi': {
                    'name': 'NDVI - Normalized Difference Vegetation Index',
                    'description': 'Indice de végétation par différence normalisée',
                    'formula': '(NIR - Red) / (NIR + Red)',
                    'range': [-1, 1],
                    'interpretation': {
                        '-1 to 0': 'Eau, nuages, neige',
                        '0.1 to 0.3': 'Sol nu, désert',
                        '0.3 to 0.6': 'Végétation clairsemée',
                        '0.6 to 0.9': 'Végétation dense'
                    }
                },
                'ndwi': {
                    'name': 'NDWI - Normalized Difference Water Index',
                    'description': 'Indice d\'eau par différence normalisée',
                    'formula': '(Green - NIR) / (Green + NIR)',
                    'range': [-1, 1],
                    'interpretation': {
                        '-1 to 0': 'Sol nu, végétation',
                        '0.1 to 0.3': 'Humidité modérée',
                        '0.3 to 1': 'Eau libre, surfaces humides'
                    }
                },
                'ndmi': {
                    'name': 'NDMI - Normalized Difference Moisture Index',
                    'description': 'Indice d\'humidité par différence normalisée',
                    'formula': '(NIR - SWIR) / (NIR + SWIR)',
                    'range': [-1, 1],
                    'interpretation': {
                        '-1 to 0': 'Sol sec, surfaces arides',
                        '0.1 to 0.3': 'Humidité modérée',
                        '0.3 to 1': 'Humidité élevée, végétation saine'
                    }
                }
            }

            # Définitions publiées pour mémoire ; aucun calcul n'est branché (audit satellite 0.8, B8)
            for definition in indices.values():
                definition['available'] = False
            return jsonify({
                'success': True,
                'available': False,
                'reason': NOT_AVAILABLE,
                'indices': indices,
                'count': len(indices),
                'timestamp': time.time()
            })

        except Exception as e:
            logger.error(f"[INDICES] Erreur liste indices: {e}", exc_info=True)
            return jsonify({'success': False, 'error': f'erreur interne ({e.__class__.__name__})'}), 500

    # ========================================
    # COMPATIBILITE - anciennes routes
    # ========================================

    @bp.route('/health')
    def health_compat():
        return api_health()

    @bp.route('/layers')
    def layers_compat():
        return api_layers()

    # ========================================
    # YOLO SUR IMAGE SENTINEL-2 (Copernicus)
    # ========================================

    @bp.route('/api/yolo/detect-sentinel2', methods=['POST'])
    @login_quota('query')
    def api_yolo_detect_sentinel2():
        """Détection YOLO sur image Sentinel-2 réelle via Celery worker.

        Body JSON:
            - bbox: "lon_min,lat_min,lon_max,lat_max" (requis)
            - date: "YYYY-MM-DD" (optionnel, défaut: récent)
            - max_cloud: int 0-100 (optionnel, défaut: 20)
        """
        data = request.get_json()
        if not data or 'bbox' not in data:
            return jsonify({
                'success': False,
                'error': 'Paramètre "bbox" requis (format: "lon_min,lat_min,lon_max,lat_max")'
            }), 400

        # Quota YOLO
        from Flask.tasks.yolo_tasks import _yolo_quota_check
        allowed, remaining, used = _yolo_quota_check()
        if not allowed:
            return jsonify({
                'success': False,
                'error': f'Quota YOLO atteint ({used}/50). Réessayez demain.',
                'quota': {'used': used, 'remaining': 0, 'limit': 50}
            }), 429

        try:
            from Flask.tasks.yolo_tasks import yolo_detect_sentinel2
            task = yolo_detect_sentinel2.delay(
                bbox_str=data['bbox'],
                date=data.get('date'),
                max_cloud=data.get('max_cloud', 20)
            )
            result = task.get(timeout=150)

            if result.get('success'):
                result['quota'] = {'used': used + 1, 'remaining': remaining - 1, 'limit': 50}
                return jsonify(result)
            else:
                status = 400 if 'invalide' in result.get('error', '') else 500
                return jsonify(result), status

        except Exception as e:
            logger.error(f"[SATELLITE] Erreur Celery YOLO Sentinel-2: {e}", exc_info=True)
            return jsonify({
                'success': False,
                'error': _get_user_friendly_error(e)
            }), 500

    @bp.route('/api/yolo/quota', methods=['GET'])
    def api_yolo_quota():
        """Retourne le quota YOLO journalier sans l'incrémenter."""
        from Flask.tasks.yolo_tasks import _yolo_quota_status
        return jsonify({'success': True, **_yolo_quota_status()})

    @bp.route('/api/yolo/sources-status', methods=['GET'])
    def api_yolo_sources_status():
        """État des sources d'images satellite disponibles."""
        if image_acquisition_service is None:
            return jsonify({
                'success': False,
                'error': 'Service d\'acquisition non initialisé'
            }), 503

        try:
            status = image_acquisition_service.get_sources_status()
            return jsonify({
                'success': True,
                'sources': status
            })
        except Exception as e:
            logger.error(f"[SATELLITE] Erreur sources-status: {e}", exc_info=True)
            return jsonify({'success': False, 'error': f'erreur interne ({e.__class__.__name__})'}), 500

    @bp.route('/api/yolo/search-sentinel2', methods=['GET'])
    def api_yolo_search_sentinel2():
        """Recherche d'images Sentinel-2 disponibles.

        Query params:
            - bbox: "lon_min,lat_min,lon_max,lat_max" (requis)
            - start_date: "YYYY-MM-DD" (optionnel)
            - end_date: "YYYY-MM-DD" (optionnel)
            - max_cloud: int (défaut: 30)
            - limit: int (défaut: 5)
        """
        if image_acquisition_service is None:
            return jsonify({
                'success': False,
                'error': 'Service d\'acquisition non initialisé'
            }), 503

        bbox_str = request.args.get('bbox')
        if not bbox_str:
            return jsonify({
                'success': False,
                'error': 'Paramètre "bbox" requis'
            }), 400

        # Seule la lecture de bbox répond 400 : une ValueError du service (adresse invalide, réponse illisible de
        # requests) porterait son texte dans la réponse (audit satellite 2.4).
        try:
            parts = [float(p.strip()) for p in bbox_str.split(',')]
        except ValueError:
            parts = []
        if len(parts) != 4:
            return jsonify({'success': False, 'error': 'bbox invalide'}), 400
        bbox = tuple(parts)

        try:
            images = image_acquisition_service.search_sentinel2(
                bbox=bbox,
                start_date=request.args.get('start_date'),
                end_date=request.args.get('end_date'),
                max_cloud=request.args.get('max_cloud', 30, type=int),
                limit=request.args.get('limit', 5, type=int)
            )

            return jsonify({
                'success': True,
                'images': images,
                'count': len(images)
            })

        except Exception as e:
            logger.error(f"[SATELLITE] Erreur search-sentinel2: {e}", exc_info=True)
            return jsonify({'success': False, 'error': f'erreur interne ({e.__class__.__name__})'}), 500

    return bp
