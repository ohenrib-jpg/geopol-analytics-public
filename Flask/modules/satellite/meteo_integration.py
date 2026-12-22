"""
Meteo Integration - Intégration des services météorologiques

Ce module fournit l'intégration avec OpenMeteo pour les données météorologiques.
Fonctionnalités :
- Connexion à l'API OpenMeteo
- Récupération des prévisions et données historiques
- Intégration avec le système de cache
- Routes API pour l'accès aux données
"""

import logging
from typing import Optional, Dict, Any
from Flask.context import AppContext
from .connectors.open_meteo import OpenMeteoConnector

logger = logging.getLogger(__name__)


class MeteoIntegration:
    """
    Service d'intégration météorologique

    Ce service gère la connexion à OpenMeteo et fournit des méthodes
    pour récupérer les données météorologiques.
    """

    def __init__(self, ctx: AppContext):
        """
        Initialise l'intégration météorologique

        Args:
            ctx: Contexte de l'application
        """
        self.ctx = ctx
        self.cache_manager = ctx.cache_manager if hasattr(ctx, 'cache_manager') else None

        # Initialiser le connecteur OpenMeteo avec cache unifié
        self.open_meteo_connector = OpenMeteoConnector(cache_manager=self.cache_manager)

        logger.info("MeteoIntegration initialisée (cache unifié)")

    def get_forecast(self, latitude: float, longitude: float, **kwargs) -> Dict[str, Any]:
        """
        Récupère les prévisions météorologiques

        Args:
            latitude: Latitude de la localisation
            longitude: Longitude de la localisation
            **kwargs: Arguments supplémentaires pour la requête

        Returns:
            Dict: Données de prévision
        """
        return self.open_meteo_connector.get_forecast(latitude, longitude, **kwargs)

    def get_historical_data(self, latitude: float, longitude: float, start_date: str, end_date: str, **kwargs) -> Dict[str, Any]:
        """
        Récupère les données météorologiques historiques

        Args:
            latitude: Latitude de la localisation
            longitude: Longitude de la localisation
            start_date: Date de début
            end_date: Date de fin
            **kwargs: Arguments supplémentaires pour la requête

        Returns:
            Dict: Données historiques
        """
        return self.open_meteo_connector.get_historical_data(latitude, longitude, start_date, end_date, **kwargs)

    def get_current_weather(self, latitude: float, longitude: float) -> Dict[str, Any]:
        """
        Récupère les conditions météorologiques actuelles

        Args:
            latitude: Latitude de la localisation
            longitude: Longitude de la localisation

        Returns:
            Dict: Conditions actuelles
        """
        return self.open_meteo_connector.get_current_weather(latitude, longitude)

    def health_check(self) -> Dict[str, Any]:
        """
        Vérifie la santé du service météorologique

        Returns:
            Dict: Statut de santé
        """
        return self.open_meteo_connector.health_check()


def init_meteo_integration(ctx: AppContext) -> MeteoIntegration:
    """
    Initialise et retourne le service d'intégration météorologique

    Args:
        ctx: Contexte de l'application

    Returns:
        MeteoIntegration: Instance du service
    """
    try:
        meteo_integration = MeteoIntegration(ctx)
        logger.info("✓ MeteoIntegration initialisée avec succès")
        return meteo_integration
    except Exception as e:
        logger.error(f"Échec de l'initialisation de MeteoIntegration: {e}")
        raise


def register_meteo_routes(app: Any, meteo_integration: MeteoIntegration) -> None:
    """
    Enregistre les routes API pour le service météorologique

    Args:
        app: Application Flask
        meteo_integration: Instance de MeteoIntegration
    """
    from flask import Blueprint, jsonify, request

    meteo_bp = Blueprint('meteo_api', __name__, url_prefix='/api/meteo')

    @meteo_bp.route('/health', methods=['GET'])
    def health():
        """Endpoint de santé pour le service météorologique"""
        health_status = meteo_integration.health_check()
        return jsonify({
            "success": health_status.get("status") == "healthy",
            "service": "meteo",
            "status": health_status.get("status"),
            "details": health_status
        })

    @meteo_bp.route('/forecast', methods=['GET'])
    def forecast():
        """Endpoint pour les prévisions météorologiques"""
        latitude = request.args.get('latitude', type=float)
        longitude = request.args.get('longitude', type=float)

        if not latitude or not longitude:
            return jsonify({
                "success": False,
                "error": "Les paramètres latitude et longitude sont requis"
            }), 400

        forecast_data = meteo_integration.get_forecast(latitude, longitude)
        return jsonify({
            "success": True,
            "data": forecast_data
        })

    @meteo_bp.route('/current', methods=['GET'])
    def current():
        """Endpoint pour les conditions actuelles"""
        latitude = request.args.get('latitude', type=float)
        longitude = request.args.get('longitude', type=float)

        if not latitude or not longitude:
            return jsonify({
                "success": False,
                "error": "Les paramètres latitude et longitude sont requis"
            }), 400

        current_data = meteo_integration.get_current_weather(latitude, longitude)
        return jsonify({
            "success": True,
            "data": current_data
        })

    @meteo_bp.route('/historical', methods=['GET'])
    def historical():
        """Endpoint pour les données historiques"""
        latitude = request.args.get('latitude', type=float)
        longitude = request.args.get('longitude', type=float)
        start_date = request.args.get('start_date')
        end_date = request.args.get('end_date')

        if not latitude or not longitude or not start_date or not end_date:
            return jsonify({
                "success": False,
                "error": "Les paramètres latitude, longitude, start_date et end_date sont requis"
            }), 400

        historical_data = meteo_integration.get_historical_data(latitude, longitude, start_date, end_date)
        return jsonify({
            "success": True,
            "data": historical_data
        })

    # Enregistrer le blueprint
    app.register_blueprint(meteo_bp)
    logger.info("✓ Routes API météorologiques enregistrées")