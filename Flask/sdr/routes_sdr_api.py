"""
Routes API pour le module SDR - Fonctionnalités principales

Ce fichier contient les routes API pour :
- Gestion des stations SDR
- Analyse spectrale
- Monitoring réseau
- Intégration avec les systèmes externes

Suivant le pattern des autres modules économiques
"""

from flask import Blueprint, jsonify, request
from Flask.context import AppContext
import logging
import json
import asyncio
from datetime import datetime
from typing import Optional, Any
from Flask.utils.access import login_quota, public_rate_limit

logger = logging.getLogger(__name__)


def create_sdr_api_blueprint(
    db_manager: Any = None,
    sdr_analyzer: Optional[Any] = None,
    sdr_service: Optional[Any] = None
) -> Blueprint:
    """
    Crée le blueprint pour les routes API SDR principales

    Args:
        db_manager: Gestionnaire de base de données
        sdr_analyzer: Instance de SDRAnalyzer
        sdr_service: Instance de service SDR (FFTActivityService)

    Returns:
        Blueprint Flask configuré
    """
    api_bp = Blueprint('sdr_api', __name__, url_prefix='/api/v1/sdr')

    @api_bp.route('/health')
    def health_check():
        """Vérification de santé du module SDR"""
        try:
            status = {
                'status': 'healthy',
                'timestamp': datetime.utcnow().isoformat(),
                'components': {
                    'database': bool(db_manager),
                    'sdr_analyzer': bool(sdr_analyzer),
                    'sdr_service': bool(sdr_service)
                }
            }

            # Ajouter des informations de monitoring si disponible
            if sdr_service and hasattr(sdr_service, 'get_monitoring_status'):
                status['monitoring'] = sdr_service.get_monitoring_status()

            return jsonify({
                'success': True,
                'data': status
            })

        except Exception as e:
            logger.error(f"[SDR API] Erreur health check: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/stations')
    def get_stations():
        """Récupère la liste des stations SDR configurées"""
        try:
            if not sdr_service:
                return jsonify({'success': False, 'error': 'Service SDR non disponible'}), 503

            stations = sdr_service.get_configured_servers()

            return jsonify({
                'success': True,
                'stations': stations,
                'count': len(stations),
                'timestamp': datetime.utcnow().isoformat()
            })

        except Exception as e:
            logger.error(f"[SDR API] Erreur récupération stations: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/stations/<int:station_id>')
    def get_station_detail(station_id: int):
        """Récupère les détails d'une station spécifique"""
        try:
            if not sdr_service:
                return jsonify({'success': False, 'error': 'Service SDR non disponible'}), 503

            station = sdr_service.get_server_detail(station_id)

            if not station:
                return jsonify({'success': False, 'error': 'Station non trouvée'}), 404

            return jsonify({
                'success': True,
                'station': station,
                'timestamp': datetime.utcnow().isoformat()
            })

        except Exception as e:
            logger.error(f"[SDR API] Erreur détail station {station_id}: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/geojson')
    def get_sdr_geojson():
        """Retourne les données SDR au format GeoJSON pour cartographie"""
        try:
            if not sdr_service:
                return jsonify({'success': False, 'error': 'Service SDR non disponible'}), 503

            servers = sdr_service.get_servers_for_map()

            # Convertir au format GeoJSON
            geojson_data = {
                'type': 'FeatureCollection',
                'features': []
            }

            for server in servers:
                feature = {
                    'type': 'Feature',
                    'geometry': {
                        'type': 'Point',
                        'coordinates': [server.get('longitude', 0), server.get('latitude', 0)]
                    },
                    'properties': {
                        'id': server.get('id'),
                        'name': server.get('name', 'Unknown'),
                        'url': server.get('url', ''),
                        'status': server.get('status', 'unknown'),
                        'country': server.get('country', 'Unknown'),
                        'last_check': server.get('last_check'),
                        'availability': server.get('availability', 0)
                    }
                }
                geojson_data['features'].append(feature)

            return jsonify({
                'success': True,
                'geojson': geojson_data,
                'count': len(geojson_data['features']),
                'timestamp': datetime.utcnow().isoformat()
            })

        except Exception as e:
            logger.error(f"[SDR API] Erreur GeoJSON: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/activity/current')
    def get_current_activity():
        """Retourne l'activité spectrale temps réel"""
        try:
            if not sdr_service:
                return jsonify({'success': False, 'error': 'Service SDR non disponible'}), 503

            activity = sdr_service.get_current_activity()
            frequencies = sdr_service.get_frequency_list()

            # Combiner config et données
            result = []
            has_real = False
            for freq_config in frequencies:
                freq_khz = freq_config['khz']
                data = activity.get(freq_khz, {})
                source = data.get('source', 'simulation')
                if source == 'real':
                    has_real = True

                result.append({
                    'frequency_khz': freq_khz,
                    'frequency_id': freq_config['id'],
                    'name': freq_config['name'],
                    'category': freq_config['category'],
                    'signal_count': data.get('signal_count', 0),
                    'avg_power_db': data.get('avg_power_db'),
                    'max_power_db': data.get('max_power_db'),
                    'activity_level': data.get('activity_level', 'unknown'),
                    'source': source,
                    'timestamp': data.get('timestamp')
                })

            return jsonify({
                'success': True,
                'frequencies': result,
                'count': len(result),
                'data_source': 'real' if has_real else 'simulation',
                'timestamp': datetime.utcnow().isoformat()
            })

        except Exception as e:
            logger.error(f"[SDR API] Erreur activité courante: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/network/health')
    def get_network_health():
        """Retourne la santé du réseau SDR"""
        try:
            if not sdr_service:
                return jsonify({'success': False, 'error': 'Service SDR non disponible'}), 503

            summary = sdr_service.get_network_health_summary()
            servers = sdr_service.get_servers_for_map()

            return jsonify({
                'success': True,
                'summary': summary,
                'servers': servers,
                'timestamp': datetime.utcnow().isoformat()
            })

        except Exception as e:
            logger.error(f"[SDR API] Erreur santé réseau: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/activity/scan', methods=['POST'])
    @login_quota('job')
    def trigger_scan():
        """Déclenche un scan manuel de toutes les fréquences"""
        try:
            if not sdr_service:
                return jsonify({'success': False, 'error': 'Service SDR non disponible'}), 503

            # scan_all_frequencies() est synchrone
            results = sdr_service.scan_all_frequencies()

            # Détecter si au moins un résultat est réel
            has_real = any(v.get('source') == 'real' for v in results.values())

            return jsonify({
                'success': True,
                'scanned_frequencies': len(results),
                'data_source': 'real' if has_real else 'simulation',
                'results': {
                    str(k): {
                        'signal_count': v.get('signal_count'),
                        'activity_level': v.get('activity_level'),
                        'avg_power_db': v.get('avg_power_db'),
                        'max_power_db': v.get('max_power_db'),
                        'source': v.get('source', 'simulation')
                    } for k, v in results.items()
                },
                'timestamp': datetime.utcnow().isoformat()
            })

        except Exception as e:
            logger.error(f"[SDR API] Erreur scan manuel: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/calibration/trigger', methods=['POST'])
    @login_quota('job')
    def trigger_calibration():
        """Déclenche une recalibration ionosphérique manuelle (channel sounding).
        Utile après un redémarrage serveur ou en conditions Kp élevées.
        Lance la tâche Celery channel_calibration_scan en asynchrone."""
        try:
            from Flask.tasks.sdr_tasks import channel_calibration_scan
            result = channel_calibration_scan.apply_async(queue='data')
            logger.info('[SDR API] Calibration manuelle déclenchée — task_id=%s', result.id)
            return jsonify({
                'success': True,
                'task_id': result.id,
                'message': 'Calibration ionosphérique lancée (~2 min)',
            })
        except Exception as e:
            logger.error('[SDR API] Erreur trigger calibration: %s', e)
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/calibration/status', methods=['GET'])
    def calibration_status():
        """État actuel de la calibration : âge, Kp, nombre de mesures, état."""
        try:
            import redis as _r, os, json
            r = _r.from_url(
                os.environ.get('REDIS_URL', 'redis://localhost:6379/0'),
                decode_responses=True, socket_timeout=2,
            )
            raw = r.get('sdr:channel:calibration')
            if not raw:
                return jsonify({
                    'success': True,
                    'status': 'NONE',
                    'message': 'Aucune calibration en cache — lancer /calibration/trigger',
                })
            data = json.loads(raw)
            ts = data.get('timestamp')
            age_min = None
            status = 'OK'
            if ts:
                from datetime import datetime
                cal_time = datetime.fromisoformat(ts.replace('Z', '+00:00')) if 'Z' in ts else datetime.fromisoformat(ts)
                age_min = round((datetime.utcnow() - cal_time.replace(tzinfo=None)).total_seconds() / 60, 1)
                if age_min > 90:
                    status = 'STALE'
                elif age_min > 60:
                    status = 'AGING'

            kp = data.get('kp_at_calibration')
            if kp and kp >= 5:
                status = 'STORM'

            # Phase 6 — Bz depuis space weather
            sw_raw = r.get('sdr:space_weather:latest')
            bz_gsm = None
            dst = None
            k_boulder = None
            goes_sep_active = False
            if sw_raw:
                try:
                    sw_data = json.loads(sw_raw)
                    bz_gsm = sw_data.get('bz_gsm')
                    dst = sw_data.get('dst')
                    k_boulder = sw_data.get('k_boulder')
                    goes_sep_active = sw_data.get('goes_sep_active', False)
                except Exception:
                    pass

            return jsonify({
                'success': True,
                'status': status,
                'age_minutes': age_min,
                'timestamp': ts,
                'kp': kp,
                'ionospheric_condition': data.get('ionospheric_condition'),
                'n_measurements': data.get('calibrated_pairs', 0),
                'n_stations': data.get('stations_used', 0),
                'correction_factors': data.get('per_station_corrections', {}),
                # Phase 6
                'kp_mode': data.get('kp_mode'),
                'ema_alpha': data.get('ema_alpha'),
                'ema_n_updates': data.get('ema_n_updates', 0),
                'snr_pockets': data.get('snr_pockets', []),
                'bz_gsm': bz_gsm,
                # Phase 6F
                'dst': dst,
                'k_boulder': k_boulder,
                'goes_sep_active': goes_sep_active,
            })
        except Exception as e:
            logger.warning('[SDR API] calibration/status: %s', e)
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/activity/history')
    def get_activity_history():
        """
        Retourne l'historique des scans par fréquence pour calculer les tendances.

        Paramètres GET :
          freq_khz  (float, requis)  : fréquence cible
          hours     (int, défaut 24) : fenêtre temporelle
        """
        try:
            if not sdr_service:
                return jsonify({'success': False, 'error': 'Service SDR non disponible'}), 503

            freq_khz = request.args.get('freq_khz', type=float)
            hours = request.args.get('hours', default=24, type=int)

            if not freq_khz:
                return jsonify({'success': False, 'error': 'freq_khz requis'}), 400

            history = sdr_service.get_frequency_history(freq_khz, hours=hours)

            return jsonify({
                'success': True,
                'freq_khz': freq_khz,
                'hours': hours,
                'history': history,
                'count': len(history),
                'timestamp': datetime.utcnow().isoformat()
            })

        except Exception as e:
            logger.error(f"[SDR API] Erreur historique: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/activity/daily-counts')
    def get_daily_counts():
        """
        Retourne le nombre d'émissions par fréquence, agrégé par heure sur N jours.
        Permet de tracer les courbes de tendance quotidienne.

        Paramètres GET :
          days  (int, défaut 7)
        """
        try:
            if not sdr_service:
                return jsonify({'success': False, 'error': 'Service SDR non disponible'}), 503

            days = request.args.get('days', default=7, type=int)
            counts = sdr_service.get_daily_emission_counts(days=days)

            return jsonify({
                'success': True,
                'days': days,
                'data': counts,
                'timestamp': datetime.utcnow().isoformat()
            })

        except Exception as e:
            logger.error(f"[SDR API] Erreur daily counts: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/activity/report-fft', methods=['POST'])
    @login_quota('query')
    def report_fft_from_browser():
        """
        Reçoit les données FFT collectées par le navigateur depuis un WebSDR public.
        Le browser se connecte au WebSDR en WS, parse les bins FFT, compte les
        émissions par fréquence, et envoie les résultats ici.

        Corps JSON attendu :
        {
          "station": "Nom de la station",
          "station_url": "http://...",
          "server_type": "kiwisdr|openwebrx",
          "bw_khz": 30000,
          "n_bins": 1024,
          "frequencies": {
            "4625": {"signal_count": 3, "avg_power_db": -78.5, "max_power_db": -62.1, "activity_level": "low"},
            ...
          }
        }
        """
        try:
            data = request.get_json(silent=True) or {}

            if not data.get('frequencies'):
                return jsonify({'success': False, 'error': 'frequencies requis'}), 400

            if not sdr_service:
                return jsonify({'success': False, 'error': 'Service SDR non disponible'}), 503

            station = data.get('station', 'browser')
            server_type = data.get('server_type', 'unknown')
            freq_data = data.get('frequencies', {})
            saved = 0

            for freq_str, metrics in freq_data.items():
                try:
                    freq_khz = float(freq_str)
                    result = {
                        'signal_count': int(metrics.get('signal_count', 0)),
                        'avg_power_db': float(metrics.get('avg_power_db', 0)),
                        'max_power_db': float(metrics.get('max_power_db', 0)),
                        'activity_level': metrics.get('activity_level', 'unknown'),
                        'source': 'real',
                        'notes': f"browser:{station}:{server_type}"
                    }
                    sdr_service._save_fft_result(freq_khz, result)
                    # Mettre à jour le cache mémoire
                    if hasattr(sdr_service, 'current_activity'):
                        from datetime import datetime
                        result['timestamp'] = datetime.utcnow().isoformat()
                        sdr_service.current_activity[freq_khz] = result
                    saved += 1
                except Exception as fe:
                    logger.warning(f"[SDR API] Erreur save freq {freq_str}: {fe}")

            if hasattr(sdr_service, 'last_scan_time'):
                from datetime import datetime
                sdr_service.last_scan_time = datetime.utcnow()

            logger.info(f"[SDR API] FFT browser reçue: {saved} fréquences depuis '{station}' ({server_type})")

            return jsonify({
                'success': True,
                'saved_frequencies': saved,
                'station': station,
                'timestamp': datetime.utcnow().isoformat()
            })

        except Exception as e:
            logger.error(f"[SDR API] Erreur report-fft: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/monitoring/status')
    def get_monitoring_status():
        """Retourne le statut du monitoring FFT"""
        try:
            if not sdr_service:
                return jsonify({'success': False, 'error': 'Service SDR non disponible'}), 503

            status = sdr_service.get_monitoring_status()

            return jsonify({
                'success': True,
                'status': status,
                'timestamp': datetime.utcnow().isoformat()
            })

        except Exception as e:
            logger.error(f"[SDR API] Erreur statut monitoring: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/monitoring/start', methods=['POST'])
    @login_quota('job')
    def start_monitoring():
        """⇒⇒ Démarre le monitoring continu"""
        try:
            if not sdr_service:
                return jsonify({'success': False, 'error': 'Service SDR non disponible'}), 503

            # Lire l'intervalle optionnel depuis le corps JSON (défaut: 60s)
            data = request.get_json(silent=True) or {}
            interval = int(data.get('interval', 60))
            sdr_service.start_monitoring(interval=interval)

            return jsonify({
                'success': True,
                'message': 'Monitoring démarré',
                'interval_seconds': interval,
                'timestamp': datetime.utcnow().isoformat()
            })

        except Exception as e:
            logger.error(f"[SDR API] Erreur démarrage monitoring: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/monitoring/stop', methods=['POST'])
    def stop_monitoring():
        """⇒⇒ Arrête le monitoring continu"""
        try:
            if not sdr_service:
                return jsonify({'success': False, 'error': 'Service SDR non disponible'}), 503

            sdr_service.stop_monitoring()

            return jsonify({
                'success': True,
                'message': 'Monitoring arrêté',
                'timestamp': datetime.utcnow().isoformat()
            })

        except Exception as e:
            logger.error(f"[SDR API] Erreur arrêt monitoring: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/layers/search', methods=['POST'])
    @public_rate_limit('sdr_layers_search', 120, 60)
    def search_layers():
        """⇒⇒ Recherche de couches spectrales selon critères"""
        try:
            if not sdr_service:
                return jsonify({'success': False, 'error': 'Service SDR non disponible'}), 503

            data = request.get_json()
            if not data:
                return jsonify({'success': False, 'error': 'Corps JSON manquant'}), 400

            frequencies = data.get('frequencies', [])
            types = data.get('types', [])
            zones = data.get('zones', [])

            # Rechercher les couches correspondant aux critères
            results = sdr_service.search_spectral_layers(
                frequencies=frequencies,
                types=types,
                zones=zones
            )

            return jsonify({
                'success': True,
                'results': results,
                'count': len(results),
                'criteria': {
                    'frequencies': frequencies,
                    'types': types,
                    'zones': zones
                },
                'timestamp': datetime.utcnow().isoformat()
            })

        except Exception as e:
            logger.error(f"[SDR API] Erreur recherche couches: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/copernicus/test')
    def test_copernicus():
        """⇒⇒ Test de connexion au service Copernicus Sentinel-1"""
        try:
            if not sdr_service:
                return jsonify({'success': False, 'error': 'Service SDR non disponible'}), 503

            # Tester la connexion au service Copernicus
            copernicus_status = sdr_service.test_copernicus_connection()

            return jsonify({
                'success': True,
                'copernicus': copernicus_status,
                'timestamp': datetime.utcnow().isoformat()
            })

        except Exception as e:
            logger.error(f"[SDR API] Erreur test Copernicus: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/monitoring/advanced')
    def get_advanced_monitoring():
        """⇒⇒ Retourne des métriques avancées de monitoring"""
        try:
            if not sdr_service:
                return jsonify({'success': False, 'error': 'Service SDR non disponible'}), 503

            # Obtenir les métriques avancées
            advanced_metrics = sdr_service.get_advanced_monitoring_metrics()

            return jsonify({
                'success': True,
                'metrics': advanced_metrics,
                'timestamp': datetime.utcnow().isoformat()
            })

        except Exception as e:
            logger.error(f"[SDR API] Erreur monitoring avancé: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/realtime/spectrum', methods=['POST'])
    def realtime_spectrum():
        """Analyse spectrale temps réel avec FFT réelle"""
        try:
            if not sdr_service:
                return jsonify({'success': False, 'error': 'Service SDR non disponible'}), 503

            data = request.get_json() or {}
            frequency_hz = data.get('frequency')
            name = data.get('name', 'Inconnue')

            if not frequency_hz:
                return jsonify({'success': False, 'error': 'Fréquence manquante'}), 400

            # Utiliser le nouveau service SpectrumAnalyzerReal
            try:
                from .services.spectrum_analyzer_real import create_spectrum_analyzer_real

                analyzer = create_spectrum_analyzer_real(
                    db_manager=sdr_service.db_manager if hasattr(sdr_service, 'db_manager') else None,
                    use_websocket=True
                )

                result = asyncio.run(analyzer.analyze_frequency_real(
                    frequency_hz=frequency_hz,
                    duration=2.0
                ))

                if result:
                    return jsonify({
                        'success': True,
                        'data': {
                            'frequency': frequency_hz,
                            'name': name,
                            'timestamp': result.timestamp,
                            'server_info': result.server_info,
                            'fft_bins': result.fft_bins.tolist()[:100],
                            'amplitude': result.amplitude.tolist()[:100],
                            'detected_signals': result.detected_signals,
                            'noise_floor': result.noise_floor,
                            'dynamic_range': result.dynamic_range,
                            'activity_level': result.activity_level
                        }
                    })
                else:
                    return jsonify({'success': False, 'error': 'Analyse échouée'}), 500

            except ImportError:
                return jsonify({'success': False, 'error': 'Services réels non disponibles'}), 503

        except Exception as e:
            logger.error(f"[SDR API] Erreur spectre temps réel: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/realtime/servers', methods=['GET'])
    def realtime_servers():
        """Obtenir la liste des serveurs OpenWebRX disponibles"""
        try:
            from .services.websdr_client import WebSDRClient

            client = WebSDRClient()
            servers = client.PUBLIC_SERVERS

            return jsonify({
                'success': True,
                'servers': [
                    {
                        'name': server['name'],
                        'url': server['http_url'],
                        'test_url': f"http://{server['url']}:{server['port']}"
                    }
                    for server in servers
                ]
            })

        except Exception as e:
            logger.error(f"[SDR API] Erreur récupération serveurs: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/fft/latest', methods=['GET'])
    def get_fft_latest():
        """
        Snapshot Redis du dernier scan FFT (sdr:fft:latest).
        Inclut l'état de calibration ionosphérique (Phase 4).
        """
        try:
            import redis as _r, os, json
            r = _r.from_url(
                os.environ.get('REDIS_URL', 'redis://localhost:6379/0'),
                decode_responses=True, socket_timeout=2,
            )
            raw = r.get('sdr:fft:latest')
            if not raw:
                return jsonify({'success': True, 'data': None, 'channel_calibration': None})
            data = json.loads(raw)
            return jsonify({
                'success':              True,
                'timestamp':            data.get('timestamp'),
                'real_count':           data.get('real_count', 0),
                'ionospheric_state':    data.get('ionospheric_state'),
                'channel_calibration':  data.get('channel_calibration'),
                'skip_methods':         data.get('skip_methods'),
                'data':                 data.get('data', {}),
            })
        except Exception as e:
            logger.warning('[SDR API] fft/latest: %s', e)
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/muf/latest', methods=['GET'])
    def get_muf_latest():
        """
        Phase 5D — MUF observée par trajet station→émetteur.
        Extrait depuis sdr:channel:calibration (clé muf_paths).
        Inclut comparaison MUF théorique Davies/Martyn.
        """
        try:
            import redis as _r, os, json
            r = _r.from_url(
                os.environ.get('REDIS_URL', 'redis://localhost:6379/0'),
                decode_responses=True, socket_timeout=2,
            )
            raw = r.get('sdr:channel:calibration')
            if not raw:
                return jsonify({'success': True, 'muf_paths': {}, 'timestamp': None})
            data = json.loads(raw)
            muf_paths = data.get('muf_paths', {})
            # Statistiques agrégées
            obs_values = [v['muf_khz'] for v in muf_paths.values()]
            theo_values = [v['muf_theoretical_khz'] for v in muf_paths.values()
                          if 'muf_theoretical_khz' in v]
            ratios = [v['muf_ratio'] for v in muf_paths.values()
                      if v.get('muf_ratio')]
            summary = {
                'n_paths': len(muf_paths),
                'muf_obs_min_khz': min(obs_values) if obs_values else None,
                'muf_obs_max_khz': max(obs_values) if obs_values else None,
                'muf_theo_min_khz': min(theo_values) if theo_values else None,
                'muf_theo_max_khz': max(theo_values) if theo_values else None,
                'ratio_avg': round(sum(ratios)/len(ratios), 3) if ratios else None,
            }
            return jsonify({
                'success': True,
                'timestamp': data.get('timestamp'),
                'ionospheric_condition': data.get('ionospheric_condition'),
                'kp': data.get('kp_at_calibration'),
                'summary': summary,
                'muf_paths': muf_paths,
            })
        except Exception as e:
            logger.warning('[SDR API] muf/latest: %s', e)
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/fft/anomalies', methods=['GET'])
    def get_fft_anomalies():
        """
        Snapshot Redis des anomalies + triangulations du dernier scan FFT (sdr:fft:anomalies).
        Alimenté par Celery fft_spectrum_scan (*/10 min), TTL 700s.
        Jamais de calcul live — cache-only.
        """
        try:
            import redis as _r, os, json
            r = _r.from_url(
                os.environ.get('REDIS_URL', 'redis://localhost:6379/0'),
                decode_responses=True, socket_timeout=2,
            )
            raw = r.get('sdr:fft:anomalies')
            if not raw:
                return jsonify({
                    'success':    True,
                    'anomalies':  [],
                    'scanned':    0,
                    'timestamp':  None,
                    'status':     'warming',
                    'message':    'En attente du prochain scan Celery (cycle 10 min)...',
                })
            data = json.loads(raw)
            return jsonify({
                'success':   True,
                'timestamp': data.get('timestamp'),
                'scanned':   data.get('scanned', 0),
                'anomalies': data.get('anomalies', []),
                'count':     len(data.get('anomalies', [])),
                'status':    'ok',
            })
        except Exception as e:
            logger.warning('[SDR API] fft/anomalies: %s', e)
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/space-weather', methods=['GET'])
    def get_space_weather():
        """
        Snapshot Redis météo spatiale (sdr:space_weather:latest).
        Alimenté par Celery fetch_space_weather (*/15 min), TTL 20 min.
        Sources : NOAA SWPC (Kp/F10.7/X-ray) + GIRO ionosondes + empirique F10.7.
        Cache-only — jamais d'appel API live sur cette route.
        """
        try:
            import redis as _r, os, json
            r = _r.from_url(
                os.environ.get('REDIS_URL', 'redis://localhost:6379/0'),
                decode_responses=True, socket_timeout=2,
            )
            raw = r.get('sdr:space_weather:latest')
            if not raw:
                return jsonify({
                    'success':           True,
                    'status':            'warming',
                    'ionospheric_state': 'unknown',
                    'message':           'En attente du premier cycle Celery (fetch_space_weather, */15 min)...',
                })
            data = json.loads(raw)
            # Forward all fields stored by fetch_space_weather task
            result = {
                'success':           True,
                'status':            'ok',
                'timestamp':         data.get('timestamp'),
                'kp':                data.get('kp'),
                'kp_max_3h':         data.get('kp_max_3h'),
                'f107':              data.get('f107'),
                'f107_source':       data.get('f107_source'),
                'xray_class':        data.get('xray_class'),
                'xray_flux':         data.get('xray_flux'),
                'scale_G':           data.get('scale_G', 0),
                'scale_S':           data.get('scale_S', 0),
                'scale_R':           data.get('scale_R', 0),
                'hp60':              data.get('hp60'),
                'sep_10mev_1day':    data.get('sep_10mev_1day'),
                'polar_cap_absorption': data.get('polar_cap_absorption'),
                'ionospheric_state': data.get('ionospheric_state', 'normal'),
                'fof2_giro':         data.get('fof2_giro', {}),
                'fof2_eis':          data.get('fof2_eis', {}),
                'n_giro_stations':   data.get('n_giro_stations', 0),
                'n_eis_stations':    data.get('n_eis_stations', 0),
                'n_stations_total':  data.get('n_stations_total', 0),
            }
            return jsonify(result)
        except Exception as e:
            logger.warning('[SDR API] space-weather: %s', e)
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/events/history', methods=['GET'])
    def get_sdr_events_history():
        """
        Historique des événements SDR (anomalies radio + perturbations ionosphériques)
        depuis Oracle DB. Paramètre ?days=7 (défaut) pour la fenêtre temporelle.
        """
        try:
            from Flask.oracle.oracle_db import get_connection
        except ImportError:
            from oracle.oracle_db import get_connection

        days = request.args.get('days', 7, type=int)
        days = min(days, 30)

        try:
            conn = get_connection()
            rows = conn.execute("""
                SELECT id, type, label, location, confidence, status,
                       signals, created_at, updated_at
                FROM events
                WHERE (type LIKE 'radio_surge_%'
                       OR type LIKE 'ionospheric_%')
                  AND created_at >= datetime('now', ? || ' days')
                ORDER BY created_at DESC
                LIMIT 200
            """, (f'-{days}',)).fetchall()
            conn.close()

            events = []
            for r in rows:
                d = dict(r)
                if d.get('signals'):
                    try:
                        d['signals'] = json.loads(d['signals'])
                    except Exception:
                        d['signals'] = []
                events.append(d)

            return jsonify({
                'success': True,
                'events':  events,
                'count':   len(events),
                'days':    days,
            })
        except Exception as e:
            logger.warning('[SDR API] events/history: %s', e)
            return jsonify({'success': False, 'error': str(e)}), 500

    return api_bp