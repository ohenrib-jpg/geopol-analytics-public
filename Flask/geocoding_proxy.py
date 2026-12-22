# Flask/geocoding_proxy.py - Proxy de géocodage pour contourner les restrictions CSP
import requests
import logging
from flask import Blueprint, request, jsonify
from typing import Dict, Any, Optional
import json

logger = logging.getLogger(__name__)

class GeocodingProxy:
    def __init__(self, app=None):
        self.app = app
        self.nominatim_base_url = "https://nominatim.openstreetmap.org"
        self.user_agent = 'GEOPOL-Analytics/1.0 (contact@geopol-analytics.com)'
        if app:
            self.init_app(app)

    def init_app(self, app):
        self.app = app
        # Register blueprint if app is provided and it's not already registered
        if not hasattr(app, 'extensions') or 'geocoding_proxy' not in app.extensions:
            geocoding_bp = Blueprint('geocoding_proxy', __name__, url_prefix='/api/geocoding')

            @geocoding_bp.route('/nominatim', methods=['GET'])
            def nominatim_proxy_route():
                return self.nominatim_proxy()

            @geocoding_bp.route('/reverse', methods=['GET'])
            def reverse_geocoding_route():
                return self.reverse_geocoding()
            
            app.register_blueprint(geocoding_bp)
            app.extensions['geocoding_proxy'] = self # Store self in extensions to avoid re-registering
            logger.info("[GEOCODING] Module de géocodage routes enregistrées via init_app")
        else:
            logger.debug("[GEOCODING] Module de géocodage routes déjà enregistrées")

    def nominatim_proxy(self):
        """
        Proxy pour l'API Nominatim d'OpenStreetMap
        Contourne les restrictions CSP en faisant la requête côté serveur
        """
        location_query = request.args.get('q', '')

        if not location_query:
            return jsonify({
                'success': False,
                'error': 'Paramètre de localisation manquant (q)'
            }), 400

        try:
            nominatim_url = f"{self.nominatim_base_url}/search"
            params = {
                'format': 'json',
                'q': location_query,
                'limit': 1
            }
            headers = {
                'User-Agent': self.user_agent
            }

            logger.info(f"[GEOCODING] Requête Nominatim pour: {location_query}")

            response = requests.get(nominatim_url, params=params, headers=headers, timeout=10)
            response.raise_for_status()

            data = response.json()

            if data and len(data) > 0:
                result = data[0]
                formatted_result = {
                    'lat': float(result['lat']),
                    'lon': float(result['lon']),
                    'display_name': result['display_name'],
                    'type': result.get('type', 'unknown'),
                    'success': True
                }
                logger.info(f"[GEOCODING] Succès pour {location_query}: {formatted_result['lat']}, {formatted_result['lon']}")
                return jsonify(formatted_result)
            else:
                logger.warning(f"[GEOCODING] Aucun résultat trouvé pour: {location_query}")
                return jsonify({
                    'success': False,
                    'error': 'Aucun résultat trouvé pour cette localisation'
                }), 404

        except requests.exceptions.RequestException as e:
            logger.error(f"[GEOCODING] Erreur de requête Nominatim: {e}")
            return jsonify({
                'success': False,
                'error': f"Erreur de connexion au service de géocodage: {str(e)}"
            }), 500
        except Exception as e:
            logger.error(f"[GEOCODING] Erreur inattendue: {e}")
            return jsonify({
                'success': False,
                'error': f"Erreur inattendue: {str(e)}"
            }), 500

    def reverse_geocoding(self):
        """
        Géocodage inverse (coordonnées vers adresse)
        """
        lat = request.args.get('lat')
        lon = request.args.get('lon')

        if not lat or not lon:
            return jsonify({
                'success': False,
                'error': 'Coordonnées manquantes (lat, lon)'
            }), 400

        try:
            reverse_url = f"{self.nominatim_base_url}/reverse"
            params = {
                'format': 'json',
                'lat': lat,
                'lon': lon,
                'zoom': 18
            }
            headers = {
                'User-Agent': self.user_agent
            }

            logger.info(f"[GEOCODING] Géocodage inverse pour: {lat}, {lon}")

            response = requests.get(reverse_url, params=params, headers=headers, timeout=10)
            response.raise_for_status()

            data = response.json()

            return jsonify({
                'success': True,
                'display_name': data.get('display_name', 'Inconnu'),
                'address': data.get('address', {}),
                'raw': data
            })

        except Exception as e:
            logger.error(f"[GEOCODING] Erreur géocodage inverse: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

def init_geocoding(app):
    """
    Initialise le module de géocodage
    Pour compatibilité, instancie GeocodingProxy et appelle init_app
    """
    geocoding_proxy_instance = GeocodingProxy()
    geocoding_proxy_instance.init_app(app)
    return geocoding_proxy_instance # Return the instance for potential further use