"""
Routes pour le dashboard SDR - Interface utilisateur et API de données

Ce fichier contient les routes pour :
- Résumé global du dashboard
- Métriques par zone géopolitique
- Timeline d'évolution
- Alertes et anomalies
- Données pour graphiques

Suivant le pattern des autres modules de dashboard
"""

import sqlite3

from flask import Blueprint, jsonify, request, render_template
from Flask.context import AppContext
import logging
from datetime import datetime
from typing import Optional, Any
from Flask.utils.access import login_required_json, superadmin_required

logger = logging.getLogger(__name__)


def create_sdr_dashboard_blueprint(
    db_manager: Any = None,
    dashboard_manager: Optional[Any] = None,
    sdr_analyzer: Optional[Any] = None
) -> Blueprint:
    """
    Crée le blueprint pour le dashboard SDR

    Args:
        db_manager: Gestionnaire de base de données
        dashboard_manager: Instance de DashboardManager
        sdr_analyzer: Instance de SDRAnalyzer

    Returns:
        Blueprint Flask configuré
    """
    bp = Blueprint('sdr_dashboard', __name__, url_prefix='/api/v1/sdr/dashboard')

    # Si dashboard_manager n'est pas fourni, le créer
    if not dashboard_manager:
        from .services.dashboard_manager import DashboardManager
        dashboard_manager = DashboardManager(db_manager, sdr_analyzer)

    @bp.route('/summary', methods=['GET'])
    def get_dashboard_summary():
        """
        Récupère le résumé complet du dashboard

        Returns:
            Métriques globales, par zone, alertes récentes
        """
        try:
            # Résumé DB (stations, zones, alertes)
            summary = dashboard_manager.get_dashboard_summary()

            # Snapshot Celery FFT depuis Redis (indépendant du DB)
            celery_scan = None
            try:
                import redis as _r, os as _os, json as _json
                _rc = _r.from_url(
                    _os.environ.get('REDIS_URL', 'redis://localhost:6379/0'),
                    decode_responses=True, socket_timeout=2,
                )
                raw = _rc.get('sdr:fft:latest')
                if raw:
                    fft = _json.loads(raw)
                    ts  = fft.get('timestamp')
                    ago_s = None
                    if ts:
                        try:
                            delta = (datetime.utcnow() - datetime.fromisoformat(ts)).total_seconds()
                            ago_s = int(delta)
                        except Exception:
                            pass
                    celery_scan = {
                        'timestamp':           ts,
                        'age_seconds':         ago_s,
                        'real_count':          fft.get('real_count', 0),
                        'skip_methods':        fft.get('skip_methods'),
                        'channel_calibration': fft.get('channel_calibration'),
                    }
            except Exception:
                pass

            return jsonify({
                'success':     True,
                'data':        summary.to_dict(),
                'celery_scan': celery_scan,
                'timestamp':   datetime.utcnow().isoformat(),
            })

        except Exception as e:
            logger.error(f"[SDR DASHBOARD] Erreur résumé dashboard: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/global', methods=['GET'])
    def get_global_metrics():
        """
        Récupère les métriques globales uniquement

        Returns:
            {total_active, total_inactive, total_stations, availability_rate}
        """
        try:
            global_metrics = dashboard_manager._get_global_metrics()

            return jsonify({
                'success': True,
                'global': global_metrics,
                'timestamp': datetime.utcnow().isoformat()
            })

        except Exception as e:
            logger.error(f"[SDR DASHBOARD] Erreur métriques globales: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/zones', methods=['GET'])
    def get_zone_metrics():
        """
        Récupère les métriques par zone géopolitique

        Returns:
            Métriques détaillées par zone
        """
        try:
            zone_metrics = dashboard_manager._get_zone_metrics()

            return jsonify({
                'success': True,
                'zones': zone_metrics,
                'num_zones': len(zone_metrics),
                'timestamp': datetime.utcnow().isoformat()
            })

        except Exception as e:
            logger.error(f"[SDR DASHBOARD] Erreur métriques zones: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/timeline', methods=['GET'])
    def get_timeline():
        """
        Récupère la timeline d'évolution

        Query params:
            - hours: int (default: 24)
            - interval_minutes: int (default: 30)

        Returns:
            Timeline [{timestamp, active_stations, availability_rate}, ...]
        """
        try:
            hours = request.args.get('hours', 24, type=int)
            interval_minutes = request.args.get('interval_minutes', 30, type=int)

            timeline = dashboard_manager.get_timeline_data(hours, interval_minutes)

            return jsonify({
                'success': True,
                'timeline': timeline,
                'period_hours': hours,
                'interval_minutes': interval_minutes,
                'num_points': len(timeline),
                'timestamp': datetime.utcnow().isoformat()
            })

        except Exception as e:
            logger.error(f"[SDR DASHBOARD] Erreur timeline: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/alerts', methods=['GET'])
    def get_recent_alerts():
        """
        Récupère les alertes/anomalies récentes

        Query params:
            - limit: int (default: 10)

        Returns:
            Liste des anomalies récentes
        """
        try:
            limit = request.args.get('limit', 10, type=int)

            anomalies = dashboard_manager._get_recent_anomalies(limit)

            return jsonify({
                'success': True,
                'alerts': anomalies,
                'count': len(anomalies),
                'scan': dashboard_manager.get_fft_scan_status(),     # dernier scan FFT : « calme » ≠ « scan en panne »
                'timestamp': datetime.utcnow().isoformat()
            })

        except Exception as e:
            logger.error(f"[SDR DASHBOARD] Erreur alertes récentes: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/charts/zone-distribution', methods=['GET'])
    def get_zone_distribution():
        """
        Données pour graphique de distribution par zone (camembert)

        Returns:
            {labels: [...], values: [...]}
        """
        try:
            distribution = dashboard_manager.get_zone_distribution()

            return jsonify({
                'success': True,
                'data': distribution,
                'chart_type': 'pie',
                'timestamp': datetime.utcnow().isoformat()
            })

        except Exception as e:
            logger.error(f"[SDR DASHBOARD] Erreur distribution zones: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/charts/status-distribution', methods=['GET'])
    def get_status_distribution():
        """
        Données pour graphique de distribution des statuts (camembert)

        Returns:
            {labels: [...], values: [...], colors: [...]}
        """
        try:
            distribution = dashboard_manager.get_status_distribution()

            return jsonify({
                'success': True,
                'data': distribution,
                'chart_type': 'pie',
                'timestamp': datetime.utcnow().isoformat()
            })

        except Exception as e:
            logger.error(f"[SDR DASHBOARD] Erreur distribution statuts: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/charts/availability-trend', methods=['GET'])
    def get_availability_trend():
        """
        Données pour graphique de tendance de disponibilité (ligne)

        Query params:
            - hours: int (default: 24)

        Returns:
            [{timestamp, availability_rate}, ...]
        """
        try:
            hours = request.args.get('hours', 24, type=int)

            trend = dashboard_manager.get_availability_trend(hours)

            return jsonify({
                'success': True,
                'data': trend,
                'chart_type': 'line',
                'period_hours': hours,
                'timestamp': datetime.utcnow().isoformat()
            })

        except Exception as e:
            logger.error(f"[SDR DASHBOARD] Erreur tendance disponibilité: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/charts/anomaly-timeline', methods=['GET'])
    def get_anomaly_timeline():
        """
        Données pour graphique timeline des anomalies

        Query params:
            - hours: int (default: 24)

        Returns:
            [{timestamp, total_count, critical_count}, ...]
        """
        try:
            hours = request.args.get('hours', 24, type=int)

            timeline = dashboard_manager.get_anomaly_timeline(hours)

            return jsonify({
                'success': True,
                'data': timeline,
                'chart_type': 'bar',
                'period_hours': hours,
                'timestamp': datetime.utcnow().isoformat()
            })

        except Exception as e:
            logger.error(f"[SDR DASHBOARD] Erreur timeline anomalies: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/activity/heatmap', methods=['GET'])
    def get_activity_heatmap():
        """
        Retourne les données pour la heatmap de la carte

        Returns:
            {servers: [{lat, lon, status, activity_level}, ...]}
        """
        try:
            from .services.fft_activity_service import get_fft_activity_service

            fft_service = get_fft_activity_service(db_manager)
            if not fft_service:
                return jsonify({
                    'success': False,
                    'error': 'FFT Activity Service non disponible'
                }), 503

            heatmap_data = fft_service.get_activity_heatmap_data()

            return jsonify({
                'success': True,
                'servers': heatmap_data,
                'count': len(heatmap_data),
                'timestamp': datetime.utcnow().isoformat()
            })

        except Exception as e:
            logger.error(f"[SDR DASHBOARD] Erreur heatmap: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    # ========================================================================
    # ROUTES POUR LA GESTION DES FRÉQUENCES SURVEILLÉES
    # Toutes les connexions DB passent par dashboard_manager._get_db_conn()
    # pour éviter tout calcul de chemin fragile.
    # ========================================================================

    def _get_freq_conn():
        """Connexion vers sdr.db via dashboard_manager (chemin déjà validé)"""
        conn = dashboard_manager._get_db_conn()
        conn.row_factory = sqlite3.Row
        return conn

    def _row_to_freq(row):
        return {
            'id': row['id'],
            'khz': row['khz'],
            'name': row['name'],
            'category': row['category'],
            'min_freq': row['min_freq'],
            'max_freq': row['max_freq'],
            'description': row['description'],
            'is_active': bool(row['is_active']),
            'created_at': row['created_at'],
            # Données FFT activité (NULL si pas encore scannée)
            'signal_count': row['signal_count'] if 'signal_count' in row.keys() else None,
            'avg_power_db': row['avg_power_db'] if 'avg_power_db' in row.keys() else None,
            'max_power_db': row['max_power_db'] if 'max_power_db' in row.keys() else None,
            'activity_level': row['activity_level'] if 'activity_level' in row.keys() else 'unavailable',
            'data_state': row['data_state'] if 'data_state' in row.keys() else 'unavailable',
            'last_scan': row['scan_time'] if 'scan_time' in row.keys() else None,
        }

    @bp.route('/frequencies', methods=['GET'])
    def get_frequencies():
        """Récupère la liste des fréquences surveillées avec leur dernière activité FFT"""
        try:
            conn = _get_freq_conn()
            cursor = conn.cursor()
            # LEFT JOIN avec la dernière entrée réelle de sdr_fft_activity par fréquence
            cursor.execute('''
                SELECT f.id, f.khz, f.name, f.category, f.min_freq, f.max_freq,
                       f.description, f.is_active, f.created_at,
                       a.signal_count, a.avg_power_db, a.max_power_db,
                       a.activity_level, a.data_state, a.scan_time
                FROM sdr_configured_frequencies f
                LEFT JOIN (
                    SELECT frequency_khz, signal_count, avg_power_db, max_power_db,
                           activity_level, data_state, scan_time
                    FROM sdr_fft_activity
                    WHERE id IN (
                        SELECT MAX(id) FROM sdr_fft_activity GROUP BY frequency_khz
                    )
                ) a ON a.frequency_khz = f.khz
                ORDER BY f.khz
            ''')
            rows = cursor.fetchall()
            conn.close()
            return jsonify({
                'success': True,
                'frequencies': [_row_to_freq(r) for r in rows],
                'count': len(rows),
                'timestamp': datetime.utcnow().isoformat()
            })
        except Exception as e:
            logger.error(f"[SDR DASHBOARD] Erreur récupération fréquences: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/frequencies', methods=['POST'])
    @superadmin_required     # liste de surveillance PARTAGÉE par tous les visiteurs (arbitrage du 7 octobre : super-admin seul)
    def add_frequency():
        """Ajoute une nouvelle fréquence à surveiller"""
        try:
            data = request.get_json()
            if not data:
                return jsonify({'success': False, 'error': 'Données JSON manquantes'}), 400
            khz = data.get('khz')
            if khz is None:
                return jsonify({'success': False, 'error': 'Fréquence (khz) obligatoire'}), 400
            name = data.get('name', f'Fréquence {khz} kHz')
            category = data.get('category', 'custom')
            min_freq = data.get('min_freq')
            max_freq = data.get('max_freq')
            description = data.get('description', '')

            conn = _get_freq_conn()
            cursor = conn.cursor()
            cursor.execute('SELECT id FROM sdr_configured_frequencies WHERE khz = ?', (khz,))
            if cursor.fetchone():
                conn.close()
                return jsonify({'success': False, 'error': f'La fréquence {khz} kHz existe déjà'}), 400
            cursor.execute('''
                INSERT INTO sdr_configured_frequencies
                (khz, name, category, min_freq, max_freq, description, is_active)
                VALUES (?, ?, ?, ?, ?, ?, 1)
            ''', (khz, name, category, min_freq, max_freq, description))
            frequency_id = cursor.lastrowid
            conn.commit()
            conn.close()
            logger.info(f"[SDR DASHBOARD] Fréquence ajoutée: {khz} kHz ({name})")
            return jsonify({
                'success': True,
                'frequency': {
                    'id': frequency_id, 'khz': khz, 'name': name, 'category': category,
                    'min_freq': min_freq, 'max_freq': max_freq, 'description': description, 'is_active': True
                },
                'message': f'Fréquence {khz} kHz ajoutée avec succès',
                'timestamp': datetime.utcnow().isoformat()
            })
        except Exception as e:
            logger.error(f"[SDR DASHBOARD] Erreur ajout fréquence: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/frequencies/categories', methods=['GET'])
    def get_frequency_categories():
        """Retourne la liste des catégories de fréquences disponibles"""
        categories = [
            {'id': 'amateur',   'name': 'Radio Amateur', 'description': 'Bandes amateur HF/VHF/UHF'},
            {'id': 'broadcast', 'name': 'Broadcast',     'description': 'Radio AM/FM/Shortwave'},
            {'id': 'aviation',  'name': 'Aviation',      'description': 'Communications aéronautiques'},
            {'id': 'marine',    'name': 'Marine',         'description': 'Communications maritimes'},
            {'id': 'military',  'name': 'Militaire',      'description': 'Communications militaires'},
            {'id': 'utility',   'name': 'Utilitaire',     'description': 'Services utilitaires'},
            {'id': 'weather',   'name': 'Météo',          'description': 'Bulletins météo'},
            {'id': 'cb',        'name': 'CB Radio',       'description': 'Citizen Band'},
            {'id': 'pmr',       'name': 'PMR',            'description': 'Radio Mobile Privée'},
            {'id': 'custom',    'name': 'Personnalisé',   'description': 'Fréquences personnalisées'}
        ]
        return jsonify({'success': True, 'categories': categories, 'timestamp': datetime.utcnow().isoformat()})

    @bp.route('/frequencies/toggle/<int:frequency_id>', methods=['POST'])
    @superadmin_required     # idem : activer / désactiver une fréquence change ce que la détection voit pour tout le site
    def toggle_frequency(frequency_id: int):
        """Active/désactive une fréquence"""
        try:
            conn = _get_freq_conn()
            cursor = conn.cursor()
            cursor.execute('SELECT is_active FROM sdr_configured_frequencies WHERE id = ?', (frequency_id,))
            row = cursor.fetchone()
            if not row:
                conn.close()
                return jsonify({'success': False, 'error': 'Fréquence non trouvée'}), 404
            new_state = 0 if row['is_active'] else 1
            cursor.execute('UPDATE sdr_configured_frequencies SET is_active = ? WHERE id = ?', (new_state, frequency_id))
            conn.commit()
            conn.close()
            return jsonify({
                'success': True,
                'frequency_id': frequency_id,
                'is_active': bool(new_state),
                'message': 'Fréquence activée' if new_state else 'Fréquence désactivée',
                'timestamp': datetime.utcnow().isoformat()
            })
        except Exception as e:
            logger.error(f"[SDR DASHBOARD] Erreur toggle fréquence: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/frequencies/<int:frequency_id>', methods=['GET', 'PUT', 'DELETE'])
    @superadmin_required(methods=('PUT', 'DELETE'))
    def manage_frequency(frequency_id: int):
        """
        GET    → récupère une fréquence par son ID
        PUT    → modifie une fréquence existante (body JSON avec les champs à changer)
        DELETE → supprime une fréquence
        """
        try:
            conn = _get_freq_conn()
            cursor = conn.cursor()

            if request.method == 'GET':
                cursor.execute('''
                    SELECT id, khz, name, category, min_freq, max_freq, description, is_active, created_at
                    FROM sdr_configured_frequencies WHERE id = ?
                ''', (frequency_id,))
                row = cursor.fetchone()
                conn.close()
                if not row:
                    return jsonify({'success': False, 'error': 'Fréquence non trouvée'}), 404
                return jsonify({'success': True, 'frequency': _row_to_freq(row), 'timestamp': datetime.utcnow().isoformat()})

            elif request.method == 'PUT':
                data = request.get_json()
                if not data:
                    conn.close()
                    return jsonify({'success': False, 'error': 'Données JSON manquantes'}), 400
                cursor.execute('SELECT id FROM sdr_configured_frequencies WHERE id = ?', (frequency_id,))
                if not cursor.fetchone():
                    conn.close()
                    return jsonify({'success': False, 'error': 'Fréquence non trouvée'}), 404
                updates, params = [], []
                for field in ['khz', 'name', 'category', 'min_freq', 'max_freq', 'description', 'is_active']:
                    if field in data:
                        updates.append(f'{field} = ?')
                        params.append(data[field])
                if not updates:
                    conn.close()
                    return jsonify({'success': False, 'error': 'Aucun champ à modifier'}), 400
                params.append(frequency_id)
                cursor.execute(f"UPDATE sdr_configured_frequencies SET {', '.join(updates)} WHERE id = ?", params)
                conn.commit()
                cursor.execute('''
                    SELECT id, khz, name, category, min_freq, max_freq, description, is_active, created_at
                    FROM sdr_configured_frequencies WHERE id = ?
                ''', (frequency_id,))
                row = cursor.fetchone()
                conn.close()
                logger.info(f"[SDR DASHBOARD] Fréquence {frequency_id} modifiée")
                return jsonify({'success': True, 'frequency': _row_to_freq(row), 'message': 'Fréquence modifiée avec succès', 'timestamp': datetime.utcnow().isoformat()})

            elif request.method == 'DELETE':
                cursor.execute('SELECT khz, name FROM sdr_configured_frequencies WHERE id = ?', (frequency_id,))
                row = cursor.fetchone()
                if not row:
                    conn.close()
                    return jsonify({'success': False, 'error': 'Fréquence non trouvée'}), 404
                khz, name = row['khz'], row['name']
                cursor.execute('DELETE FROM sdr_configured_frequencies WHERE id = ?', (frequency_id,))
                conn.commit()
                conn.close()
                logger.info(f"[SDR DASHBOARD] Fréquence supprimée: {khz} kHz ({name})")
                return jsonify({'success': True, 'message': f'Fréquence {khz} kHz supprimée', 'timestamp': datetime.utcnow().isoformat()})

        except Exception as e:
            logger.error(f"[SDR DASHBOARD] Erreur gestion fréquence {frequency_id}: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    return bp


def create_sdr_dashboard_page_blueprint() -> Blueprint:
    """
    Crée le blueprint pour la page HTML du dashboard

    Returns:
        Blueprint Flask
    """

    bp = Blueprint('sdr_dashboard_page', __name__, url_prefix='/sdr')

    @bp.route('/dashboard')
    def dashboard_page():
        """Page HTML du dashboard SDR (accessible via /sdr/dashboard)"""
        return render_template('sdr_dashboard.html')

    @bp.route('/')
    def sdr_index():
        """Redirection de /sdr/ vers /sdr/global (page principale)"""
        from flask import redirect
        return redirect('/sdr/global')

    @bp.route('/global')
    def global_map_page():
        """Page de la carte globale des WebSDR (accessible via /sdr/global)"""
        return render_template('websdr_global.html')

    @bp.route('/global/stats')
    def global_stats_page():
        """Statistiques des WebSDR : jamais construites (le gabarit sdr_global_stats.html n'existe pas ; audit
        fonctionnel du 17/12/2026, F1). La page le dit, au lieu d'une erreur 500."""
        return render_template('page_unavailable.html',
                               message="Les statistiques des récepteurs WebSDR n'existent pas. La carte des "
                                       "récepteurs est disponible.",
                               back_url='/sdr/global',
                               back_label='Carte des WebSDR'), 404

    return bp