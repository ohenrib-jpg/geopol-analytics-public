"""
OpenMeteo Routes - Routes spécifiques pour l'intégration OpenMeteo

Ce fichier contient les routes supplémentaires pour l'intégration OpenMeteo
qui ne sont pas couvertes par les routes générales de meteo_integration.py
"""

from flask import Blueprint, jsonify, request
from typing import Dict, Any
import logging

logger = logging.getLogger(__name__)


def create_open_meteo_blueprint(meteo_integration) -> Blueprint:
    """
    Crée et configure le blueprint pour les routes OpenMeteo spécifiques

    Args:
        meteo_integration: Instance de MeteoIntegration

    Returns:
        Blueprint: Blueprint configuré
    """
    open_meteo_bp = Blueprint('open_meteo_api', __name__, url_prefix='/api/open-meteo')

    @open_meteo_bp.route('/extended-forecast', methods=['GET'])
    def extended_forecast():
        """
        Endpoint pour les prévisions étendues avec plus de détails

        Args:
            latitude: Latitude de la localisation
            longitude: Longitude de la localisation
            days: Nombre de jours de prévision (max 16)
            hourly: Variables horaires supplémentaires
            daily: Variables quotidiennes supplémentaires

        Returns:
            JSON: Données de prévision étendues
        """
        latitude = request.args.get('latitude', type=float)
        longitude = request.args.get('longitude', type=float)
        days = request.args.get('days', default=7, type=int)
        hourly = request.args.get('hourly', default='temperature_2m,relativehumidity_2m,windspeed_10m,pressure_msl')
        daily = request.args.get('daily', default='temperature_2m_max,temperature_2m_min,precipitation_sum,windspeed_10m_max')

        if not latitude or not longitude:
            return jsonify({
                "success": False,
                "error": "Les paramètres latitude et longitude sont requis"
            }), 400

        # Limiter à 16 jours maximum
        days = min(days, 16)

        try:
            forecast_data = meteo_integration.get_forecast(
                latitude=latitude,
                longitude=longitude,
                hourly=hourly,
                daily=daily,
                forecast_days=days
            )

            return jsonify({
                "success": True,
                "location": {"latitude": latitude, "longitude": longitude},
                "period": {"days": days, "start": forecast_data.get('daily', {}).get('time', [])[0] if forecast_data.get('daily') else None},
                "data": forecast_data
            })

        except Exception as e:
            logger.error(f"Erreur dans extended_forecast: {e}")
            return jsonify({
                "success": False,
                "error": f'erreur interne ({e.__class__.__name__})'
            }), 500

    @open_meteo_bp.route('/weather-alerts', methods=['GET'])
    def weather_alerts():
        """
        Endpoint pour les alertes météorologiques (simulé - OpenMeteo ne fournit pas d'alertes réelles)

        Args:
            latitude: Latitude de la localisation
            longitude: Longitude de la localisation

        Returns:
            JSON: Alertes météorologiques simulées
        """
        latitude = request.args.get('latitude', type=float)
        longitude = request.args.get('longitude', type=float)

        if not latitude or not longitude:
            return jsonify({
                "success": False,
                "error": "Les paramètres latitude et longitude sont requis"
            }), 400

        # Récupérer les données actuelles pour simuler des alertes
        current_data = meteo_integration.get_current_weather(latitude, longitude)

        # Simuler des alertes basées sur les conditions actuelles
        alerts = []

        if current_data.get('current_weather'):
            temperature = current_data['current_weather'].get('temperature')
            windspeed = current_data['current_weather'].get('windspeed')

            if temperature and temperature > 30:
                alerts.append({
                    "type": "heat_warning",
                    "severity": "moderate",
                    "description": f"Température élevée: {temperature}°C",
                    "advice": "Évitez les activités extérieures prolongées"
                })

            if temperature and temperature > 35:
                alerts.append({
                    "type": "heat_warning",
                    "severity": "severe",
                    "description": f"Canicule: {temperature}°C",
                    "advice": "Restez hydraté et à l'abri du soleil"
                })

            if windspeed and windspeed > 20:
                alerts.append({
                    "type": "wind_warning",
                    "severity": "moderate",
                    "description": f"Vents forts: {windspeed} km/h",
                    "advice": "Soyez prudent avec les objets légers"
                })

            if windspeed and windspeed > 30:
                alerts.append({
                    "type": "wind_warning",
                    "severity": "severe",
                    "description": f"Vents violents: {windspeed} km/h",
                    "advice": "Évitez les déplacements inutiles"
                })

        return jsonify({
            "success": True,
            "location": {"latitude": latitude, "longitude": longitude},
            "alerts": alerts,
            "current_conditions": current_data.get('current_weather', {})
        })

    @open_meteo_bp.route('/comparison', methods=['GET'])
    def weather_comparison():
        """
        Endpoint pour comparer les conditions météorologiques entre deux localisations

        Args:
            lat1, lon1: Première localisation
            lat2, lon2: Deuxième localisation

        Returns:
            JSON: Comparaison des conditions météorologiques
        """
        lat1 = request.args.get('lat1', type=float)
        lon1 = request.args.get('lon1', type=float)
        lat2 = request.args.get('lat2', type=float)
        lon2 = request.args.get('lon2', type=float)

        if not lat1 or not lon1 or not lat2 or not lon2:
            return jsonify({
                "success": False,
                "error": "Tous les paramètres de localisation sont requis (lat1, lon1, lat2, lon2)"
            }), 400

        try:
            current1 = meteo_integration.get_current_weather(lat1, lon1)
            current2 = meteo_integration.get_current_weather(lat2, lon2)

            return jsonify({
                "success": True,
                "location1": {
                    "coordinates": {"latitude": lat1, "longitude": lon1},
                    "conditions": current1.get('current_weather', {})
                },
                "location2": {
                    "coordinates": {"latitude": lat2, "longitude": lon2},
                    "conditions": current2.get('current_weather', {})
                },
                "comparison": {
                    "temperature_difference":
                        current1.get('current_weather', {}).get('temperature', 0) -
                        current2.get('current_weather', {}).get('temperature', 0),
                    "windspeed_difference":
                        current1.get('current_weather', {}).get('windspeed', 0) -
                        current2.get('current_weather', {}).get('windspeed', 0)
                }
            })

        except Exception as e:
            logger.error(f"Erreur dans weather_comparison: {e}")
            return jsonify({
                "success": False,
                "error": f'erreur interne ({e.__class__.__name__})'
            }), 500

    return open_meteo_bp