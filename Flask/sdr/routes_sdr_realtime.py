"""
Routes SDR pour le spectre en temps réel

Ce module contient les routes pour:
- Le dashboard du spectre temps réel
- Les connexions WebSocket pour les données de spectre
- Les API pour les données temps réel
"""

from flask import Blueprint, render_template, jsonify, request, current_app
import asyncio
import json
import logging
from datetime import datetime
from typing import Dict, Any, Optional

from Flask.context import AppContext
from .services.websdr_client import WebSDRClient, WebSDRSimpleScanner
from .services.fft_processor import FFTRealProcessor, create_fft_processor
from .services.signal_detector import SignalDetector, create_signal_detector
from .services.spectrum_analyzer_real import SpectrumAnalyzerReal, create_spectrum_analyzer_real
from Flask.utils.access import login_quota

logger = logging.getLogger(__name__)

# Blueprint pour les routes temps réel
sdr_realtime_bp = Blueprint(
    'sdr_realtime',
    __name__,
    url_prefix='/api/v1/sdr/realtime',
    template_folder='templates',
    static_folder='static'
)


@sdr_realtime_bp.route('/')
def realtime_dashboard():
    """
    Page principale du dashboard du spectre temps réel
    """
    try:
        # Récupérer les fréquences configurées
        ctx = getattr(current_app, 'app_context', None)
        if ctx and hasattr(ctx, 'sdr_analyzer'):
            frequencies = ctx.sdr_analyzer.get_frequency_list()
        else:
            # Fallback: fréquences par défaut
            frequencies = [
                {'id': 1, 'khz': '4625', 'name': 'UVB-76', 'category': 'military'},
                {'id': 2, 'khz': '5800', 'name': 'The Pip', 'category': 'military'},
                {'id': 3, 'khz': '8992', 'name': 'NATO', 'category': 'military'},
                {'id': 4, 'khz': '6000', 'name': 'BBC World', 'category': 'broadcast'},
                {'id': 5, 'khz': '9410', 'name': 'VOA', 'category': 'broadcast'},
                {'id': 6, 'khz': '11710', 'name': 'CRI', 'category': 'broadcast'},
                {'id': 7, 'khz': '2182', 'name': 'Maritime', 'category': 'maritime'},
                {'id': 8, 'khz': '8414', 'name': 'DSC', 'category': 'maritime'},
            ]

        return render_template('sdr_realtime_spectrum.html', frequencies=frequencies)

    except Exception as e:
        logger.error(f"[SDR Realtime] Erreur chargement dashboard: {e}")
        return render_template('error.html', error=str(e)), 500


@sdr_realtime_bp.route('/spectrum')
def spectrum_page():
    """
    Alternative: page simple du spectre
    """
    try:
        return render_template('sdr_spectrum_viz.html')
    except Exception as e:
        logger.error(f"[SDR Realtime] Erreur chargement page spectrum: {e}")
        return render_template('error.html', error=str(e)), 500


@sdr_realtime_bp.route('/websocket')
def websocket_handler():
    """
    Handler pour les connexions WebSocket
    Reçoit les demandes de spectre et renvoie les données en temps réel
    
    Note: Flask standard ne supporte pas nativement async. 
    Cette route retourne un message d'erreur suggérant d'utiliser l'API REST.
    """
    return jsonify({
        'error': 'WebSocket non supporté via cette route',
        'message': 'Utilisez /api/v1/sdr/realtime/spectrum/<frequency> pour les données temps réel',
        'alternative': 'API REST disponible'
    }), 400


async def handle_websocket_message(data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """
    Traite un message WebSocket et renvoie la réponse
    """
    action = data.get('action')

    if action == 'spectrum':
        frequency = data.get('frequency')
        name = data.get('name', 'Inconnue')

        # Récupérer le contexte de l'application
        ctx = getattr(current_app, 'app_context', None)

        if ctx and hasattr(ctx, 'sdr_analyzer'):
            analyzer = ctx.sdr_analyzer
            use_websocket = True
        else:
            # Créer un analyseur temporaire
            analyzer = create_spectrum_analyzer_real(use_websocket=True)
            use_websocket = analyzer.use_websocket

        try:
            # Analyser le spectre en temps réel
            result = await analyzer.analyze_frequency_real(
                frequency_hz=frequency,
                duration=2.0
            )

            if result:
                # Préparer les données pour l'UI
                response = {
                    'type': 'spectrum',
                    'timestamp': result.timestamp,
                    'server_info': result.server_info,
                    'fft_bins': result.fft_bins.tolist()[:200],  # Limiter pour réduire la taille
                    'amplitude': result.amplitude.tolist()[:200],
                    'detected_signals': result.detected_signals,
                    'noise_floor': result.noise_floor,
                    'dynamic_range': result.dynamic_range,
                    'activity_level': result.activity_level,
                    'metadata': {
                        'frequency': frequency,
                        'name': name,
                        'sampling_rate': analyzer.sampling_rate if hasattr(analyzer, 'sampling_rate') else 48000
                    }
                }
                return response
            else:
                # Données simulées si pas de résultat
                return {
                    'type': 'spectrum',
                    'timestamp': datetime.utcnow().isoformat(),
                    'server_info': {'name': 'Simulation Mode', 'url': 'N/A'},
                    'fft_bins': [],
                    'amplitude': [],
                    'detected_signals': [],
                    'noise_floor': 0,
                    'dynamic_range': 0,
                    'activity_level': 'none',
                    'metadata': {
                        'frequency': frequency,
                        'name': name,
                        'simulated': True
                    }
                }

        except Exception as e:
            logger.error(f"[SDR Realtime] Erreur analyse spectrale: {e}")
            return {
                'type': 'error',
                'error': str(e),
                'timestamp': datetime.utcnow().isoformat()
            }

    elif action == 'ping':
        return {
            'type': 'pong',
            'timestamp': datetime.utcnow().isoformat()
        }

    else:
        return {
            'type': 'error',
            'error': f'Action inconnue: {action}',
            'timestamp': datetime.utcnow().isoformat()
        }


@sdr_realtime_bp.route('/spectrum/<int:frequency>')
def get_spectrum_data(frequency: int):
    """
    API pour obtenir les données de spectre pour une fréquence donnée
    Méthode HTTP alternative au WebSocket
    """
    try:
        ctx = getattr(current_app, 'app_context', None)

        if ctx and hasattr(ctx, 'sdr_analyzer'):
            analyzer = ctx.sdr_analyzer
        else:
            analyzer = create_spectrum_analyzer_real(use_websocket=True)

        # Analyser le spectre
        result = asyncio.run(analyzer.analyze_frequency_real(
            frequency_hz=frequency * 1000,  # Convertir kHz en Hz
            duration=2.0
        ))

        if result:
            response = {
                'success': True,
                'data': {
                    'frequency': frequency,
                    'timestamp': result.timestamp,
                    'server_info': result.server_info,
                    'fft_bins': result.fft_bins.tolist()[:100],
                    'amplitude': result.amplitude.tolist()[:100],
                    'detected_signals': result.detected_signals,
                    'noise_floor': result.noise_floor,
                    'dynamic_range': result.dynamic_range,
                    'activity_level': result.activity_level
                }
            }
        else:
            response = {
                'success': False,
                'error': 'Impossible de récupérer les données',
                'data': None
            }

        return jsonify(response)

    except Exception as e:
        logger.error(f"[SDR Realtime] Erreur API spectrum: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@sdr_realtime_bp.route('/servers/available')
def get_available_servers():
    """
    API pour obtenir la liste des serveurs SDR disponibles
    """
    try:
        scanner = WebSDRSimpleScanner()
        # Pour l'instant, retourne la liste des serveurs configurés
        # Une implémentation complète testerait chaque serveur
        servers = WebSDRClient.PUBLIC_SERVERS

        response = {
            'success': True,
            'servers': [
                {
                    'name': server['name'],
                    'url': server['http_url'],
                    'available': True  # À tester en temps réel
                }
                for server in servers
            ]
        }

        return jsonify(response)

    except Exception as e:
        logger.error(f"[SDR Realtime] Erreur API servers: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@sdr_realtime_bp.route('/test-connection/<int:frequency>')
def test_connection(frequency: int):
    """
    API pour tester la connexion à un serveur pour une fréquence donnée
    """
    try:
        from .services.websdr_client import WebSDRClient

        client = WebSDRClient()
        http_ok = asyncio.run(client.test_connection_http())

        response = {
            'success': True,
            'http_test': http_ok,
            'server': client.server_config['name'],
            'url': client.server_config['http_url'],
            'test_frequency': frequency,
            'timestamp': datetime.utcnow().isoformat()
        }

        return jsonify(response)

    except Exception as e:
        logger.error(f"[SDR Realtime] Erreur test connexion: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@sdr_realtime_bp.route('/monitoring/start', methods=['POST'])
@login_quota('job')
def start_monitoring():
    """
    API pour démarrer le monitoring continu
    """
    try:
        data = request.get_json() or {}
        frequency = data.get('frequency')
        interval = data.get('interval', 5)

        ctx = getattr(current_app, 'app_context', None)

        if ctx and hasattr(ctx, 'sdr_monitoring_service'):
            service = ctx.sdr_monitoring_service
            service.start_monitoring(interval=interval * 60)  # Convertir minutes en secondes

            response = {
                'success': True,
                'message': 'Monitoring démarré',
                'frequency': frequency,
                'interval': interval
            }
        else:
            response = {
                'success': False,
                'error': 'Service de monitoring non disponible'
            }

        return jsonify(response)

    except Exception as e:
        logger.error(f"[SDR Realtime] Erreur démarrage monitoring: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@sdr_realtime_bp.route('/monitoring/stop', methods=['POST'])
def stop_monitoring():
    """
    API pour arrêter le monitoring continu
    """
    try:
        ctx = getattr(current_app, 'app_context', None)

        if ctx and hasattr(ctx, 'sdr_monitoring_service'):
            service = ctx.sdr_monitoring_service
            service.stop_monitoring()

            response = {
                'success': True,
                'message': 'Monitoring arrêté'
            }
        else:
            response = {
                'success': False,
                'error': 'Service de monitoring non disponible'
            }

        return jsonify(response)

    except Exception as e:
        logger.error(f"[SDR Realtime] Erreur arrêt monitoring: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


# ============================================================================
# FACTORY FUNCTION POUR L'INITIALISATION
# ============================================================================

def init_sdr_realtime_routes(app, db_manager=None):
    """
    Initialise les routes SDR temps réel

    Args:
        app: Instance Flask
        db_manager: Gestionnaire de base de données
    """
    try:
        # Enregistrer le blueprint
        app.register_blueprint(sdr_realtime_bp)

        # Initialiser les services dans le contexte de l'application
        if not hasattr(app, 'app_context'):
            app.app_context = None

        # Créer l'analyseur spectral réel
        analyzer = create_spectrum_analyzer_real(
            db_manager=db_manager,
            use_websocket=True
        )

        # Créer le service de monitoring
        from .services.fft_activity_service import FFTActivityService
        monitoring_service = FFTActivityService(db_manager=db_manager)

        # Stocker dans le contexte de l'application
        if app.app_context:
            app.app_context.sdr_analyzer = analyzer
            app.app_context.sdr_monitoring_service = monitoring_service

        logger.info("[SDR Realtime] Routes et services initialisés")
        return True

    except Exception as e:
        logger.error(f"[SDR Realtime] Erreur initialisation routes: {e}")
        return False


# ============================================================================
# DÉMONSTRATION
# ============================================================================

def demo_realtime_routes():
    """
    Démonstration de l'utilisation des routes temps réel
    """
    print("\n" + "=" * 60)
    print("DÉMO: Routes SDR Temps Réel")
    print("=" * 60)

    # 1. Créer l'analyseur
    print("1. Création de l'analyseur spectral...")
    analyzer = create_spectrum_analyzer_real(use_websocket=True)

    # 2. Tester une analyse
    print("\n2. Test analyse spectrale...")
    try:
        import asyncio
        result = asyncio.run(analyzer.analyze_frequency_real(frequency_hz=1000000, duration=2.0))

        if result:
            print("   ✅ Analyse réussie")
            print(f"   - Serveur: {result.server_info['name']}")
            print(f"   - Signaux: {len(result.detected_signals)}")
            print(f"   - Activité: {result.activity_level}")
        else:
            print("   ⚠️  Analyse échouée (mode fallback)")

    except Exception as e:
        print(f"   ❌ Erreur: {e}")

    print("\n" + "=" * 60)


if __name__ == "__main__":
    # Configuration logging
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )

    # Exécuter la démo
    demo_realtime_routes()