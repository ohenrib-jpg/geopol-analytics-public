"""
Routes de compatibilité SDR - blueprint /api/sdr-global

Ce blueprint restaure les routes /api/sdr-global/* utilisées par websdr_global.html
qui existaient dans l'ancien sdr_global_routes.py (supprimé lors de la migration).
"""

import logging
import sqlite3
import urllib.request
import urllib.error
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from flask import Blueprint, jsonify, request
from Flask.utils.access import login_quota, login_required_json, superadmin_required

logger = logging.getLogger(__name__)


def create_sdr_compat_blueprint(
    db_manager: Any = None,
    sdr_service: Optional[Any] = None
) -> Blueprint:
    """
    Crée le blueprint de compatibilité /api/sdr-global

    Args:
        db_manager: Gestionnaire de base de données
        sdr_service: Service FFT (FFTActivityService)

    Returns:
        Blueprint Flask configuré
    """
    bp = Blueprint('sdr_global_compat', __name__, url_prefix='/api/sdr-global')

    def _get_db_conn():
        """Obtient une connexion optimisée vers sdr.db"""
        project_root = Path(__file__).parent.parent.parent
        db_path = project_root / 'instance' / 'sdr.db'
        if not db_path.exists():
            db_path = project_root / 'instance' / 'geopol.db'
        conn = sqlite3.connect(str(db_path), timeout=30)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=15000")
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    def _ensure_auto_geocoded_column():
        """S'assure que la colonne auto_geocoded existe dans websdr_servers"""
        try:
            conn = _get_db_conn()
            cursor = conn.cursor()
            cursor.execute("PRAGMA table_info(websdr_servers)")
            columns = [row[1] for row in cursor.fetchall()]
            if 'auto_geocoded' not in columns:
                cursor.execute(
                    'ALTER TABLE websdr_servers ADD COLUMN auto_geocoded BOOLEAN DEFAULT 0'
                )
                conn.commit()
                logger.info("[SDR COMPAT] Colonne auto_geocoded ajoutée à websdr_servers")
            conn.close()
        except Exception as e:
            logger.warning(f"[SDR COMPAT] Impossible d'ajouter auto_geocoded: {e}")

    def _geocode_location(location_str: str):
        """
        Résout une ville/pays en coordonnées lat/lon via l'API Nominatim (OpenStreetMap).
        Aucune clé API requise. Retourne (lat, lon) ou (None, None) si échec.
        """
        import urllib.parse
        import json as _json

        if not location_str or not location_str.strip():
            return None, None

        try:
            query = urllib.parse.quote_plus(location_str.strip())
            url = (
                f"https://nominatim.openstreetmap.org/search"
                f"?q={query}&format=json&limit=1"
            )
            req = urllib.request.Request(
                url,
                headers={
                    'User-Agent': 'GeoPolSDR/1.0 (geopolitical-analytics)',
                    'Accept-Language': 'en'
                }
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = _json.loads(resp.read().decode('utf-8'))
                if data:
                    lat = float(data[0]['lat'])
                    lon = float(data[0]['lon'])
                    logger.info(
                        f"[SDR COMPAT] Géocodage '{location_str}' → lat={lat:.4f}, lon={lon:.4f}"
                    )
                    return lat, lon
        except Exception as e:
            logger.warning(f"[SDR COMPAT] Échec géocodage '{location_str}': {e}")

        return None, None

    # Migrer la colonne auto_geocoded au démarrage du blueprint
    _ensure_auto_geocoded_column()

    def _rows_to_geojson(rows) -> dict:
        """
        Convertit les lignes de websdr_servers en GeoJSON FeatureCollection.
        Colonnes attendues : id, name, url, location, latitude, longitude,
                             status, freq_range, sdr_type
        """
        features = []
        for row in rows:
            (rid, name, url, location, lat, lon, status, freq_range, sdr_type) = row

            # Normaliser le statut pour le frontend (online→active, offline→inactive)
            status_norm = 'active' if status in ('online', 'up', 'active') else (
                'inactive' if status in ('offline', 'down', 'inactive') else 'unknown'
            )

            feature = {
                'type': 'Feature',
                'geometry': {
                    'type': 'Point',
                    'coordinates': [float(lon or 0), float(lat or 0)]
                },
                'properties': {
                    'id': rid,
                    'name': name or 'Serveur inconnu',
                    'url': url or '',
                    'location': location or '',
                    'status': status_norm,
                    'freq_range': freq_range or '0-30',
                    'type': sdr_type or 'websdr'
                }
            }
            features.append(feature)

        return {
            'success': True,
            'type': 'FeatureCollection',
            'features': features,
            'count': len(features),
            'timestamp': datetime.utcnow().isoformat()
        }

    def _get_servers_geojson_response():
        """Helper partagé: retourne les serveurs en GeoJSON depuis websdr_servers."""
        conn = _get_db_conn()
        cursor = conn.cursor()
        cursor.execute('''
            SELECT id, name, url, location, latitude, longitude,
                   status, freq_range, sdr_type
            FROM websdr_servers
            WHERE latitude IS NOT NULL AND longitude IS NOT NULL
            ORDER BY status DESC, name
        ''')
        rows = cursor.fetchall()
        conn.close()
        return _rows_to_geojson(rows)

    @bp.route('/servers/geojson', methods=['GET'])
    def get_servers_geojson():
        """Retourne les serveurs au format GeoJSON — endpoint attendu par websdr_global.html"""
        try:
            return jsonify(_get_servers_geojson_response())
        except Exception as e:
            logger.error(f"[SDR COMPAT] Erreur servers/geojson: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/servers/check', methods=['GET'])
    def get_servers_check():
        """Retourne les serveurs WebSDR au format GeoJSON (compatible websdr_global.html)"""
        try:
            return jsonify(_get_servers_geojson_response())

        except Exception as e:
            logger.error(f"[SDR COMPAT] Erreur servers/check GET: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/servers/check', methods=['POST'])
    @login_quota('job')
    def scan_servers():
        """Vérifie tous les serveurs en parallèle et met à jour la DB"""
        try:
            from .services.websdr_checker import WebSDRChecker
            checker = WebSDRChecker()

            # Récupérer tous les serveurs à scanner
            conn = _get_db_conn()
            cursor = conn.cursor()
            cursor.execute('SELECT id, url FROM websdr_servers WHERE url IS NOT NULL')
            servers_to_check = cursor.fetchall()
            conn.close()

            logger.info(f"[SDR SCAN] Scan de {len(servers_to_check)} serveurs en parallèle")

            # Scan parallèle — max 10 threads pour ne pas saturer le réseau
            def _check_one(server_id, url):
                result = checker.check_server(url)
                checker._update_server_status(server_id, result['status'], result.get('response_time'))
                return result['status']

            online_count = 0
            with ThreadPoolExecutor(max_workers=10) as pool:
                futures = {pool.submit(_check_one, sid, url): sid for sid, url in servers_to_check}
                for future in as_completed(futures, timeout=30):
                    try:
                        if future.result() == 'online':
                            online_count += 1
                    except Exception:
                        pass

            logger.info(f"[SDR SCAN] Terminé — {online_count}/{len(servers_to_check)} en ligne")

            # Retourner le GeoJSON mis à jour
            conn2 = _get_db_conn()
            cursor2 = conn2.cursor()
            cursor2.execute('''
                SELECT id, name, url, location, latitude, longitude,
                       status, freq_range, sdr_type
                FROM websdr_servers
                WHERE latitude IS NOT NULL AND longitude IS NOT NULL
                ORDER BY status DESC, name
            ''')
            rows = cursor2.fetchall()
            conn2.close()

            result = _rows_to_geojson(rows)
            result['scan_triggered'] = True
            result['scanned'] = len(servers_to_check)
            result['online'] = online_count
            return jsonify(result)

        except Exception as e:
            logger.error(f"[SDR COMPAT] Erreur servers/check POST: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/servers/custom', methods=['POST'])
    @login_required_json
    def add_custom_server():
        """
        Ajoute un serveur personnalisé.
        Accepte latitude/longitude séparés OU coordinates:[lon, lat] (format GeoJSON).
        Vérifie immédiatement l'accessibilité du serveur après insertion.
        """
        try:
            data = request.get_json()
            if not data:
                return jsonify({'success': False, 'error': 'Corps JSON manquant'}), 400

            name = data.get('name', '').strip()
            url = data.get('url', '').strip()
            location = data.get('location', '').strip()
            freq_range = data.get('freq_range', '0-30')
            sdr_type = data.get('type', 'custom')

            if not name or not url:
                return jsonify({'success': False, 'error': 'Nom et URL requis'}), 400

            # Accepter latitude/longitude séparés OU coordinates:[lon, lat] (format GeoJSON du JS)
            lat = data.get('latitude')
            lon = data.get('longitude')
            coordinates = data.get('coordinates')
            if coordinates and isinstance(coordinates, (list, tuple)) and len(coordinates) == 2:
                # GeoJSON: [longitude, latitude]
                lon = coordinates[0]
                lat = coordinates[1]

            # Géocodage automatique si les coordonnées sont absentes
            auto_geocoded = False
            geocode_info = None
            if (lat is None or lon is None) and location:
                lat, lon = _geocode_location(location)
                if lat is not None and lon is not None:
                    auto_geocoded = True
                    geocode_info = f"Géocodé automatiquement depuis '{location}'"
                else:
                    geocode_info = f"Géocodage échoué pour '{location}' — serveur ajouté sans coordonnées"
                    logger.warning(f"[SDR COMPAT] {geocode_info}")

            conn = _get_db_conn()
            cursor = conn.cursor()
            # Calculer freq_min_khz / freq_max_khz depuis freq_range ("min-max" MHz)
            fmin_khz, fmax_khz = 0, 30000
            if freq_range and '-' in freq_range:
                try:
                    parts = freq_range.split('-', 1)
                    fmin_khz = float(parts[0]) * 1000
                    fmax_khz = float(parts[1]) * 1000
                except (ValueError, IndexError):
                    pass
            cursor.execute('''
                INSERT INTO websdr_servers
                (name, url, location, latitude, longitude, status, freq_range, sdr_type, auto_geocoded,
                 freq_min_khz, freq_max_khz)
                VALUES (?, ?, ?, ?, ?, 'unknown', ?, ?, ?, ?, ?)
            ''', (name, url, location, lat, lon, freq_range, sdr_type, 1 if auto_geocoded else 0,
                  fmin_khz, fmax_khz))
            new_id = cursor.lastrowid
            conn.commit()
            conn.close()

            # Vérification immédiate de l'accessibilité du serveur
            initial_status = 'unknown'
            initial_reachable = None
            initial_response_time = None
            try:
                from .services.websdr_checker import WebSDRChecker
                checker = WebSDRChecker()
                check_result = checker.check_server(url)
                initial_status = check_result.get('status', 'unknown')
                initial_reachable = check_result.get('accessible', False)
                initial_response_time = check_result.get('response_time')
                # Mettre à jour le statut en DB
                conn2 = _get_db_conn()
                cursor2 = conn2.cursor()
                cursor2.execute(
                    'UPDATE websdr_servers SET status = ?, last_seen = ?, response_time = ? WHERE id = ?',
                    (initial_status, datetime.utcnow().isoformat(), initial_response_time, new_id)
                )
                conn2.commit()
                conn2.close()
                logger.info(
                    f"[SDR COMPAT] Serveur '{name}' vérifié immédiatement → {initial_status} "
                    f"(rt={initial_response_time})"
                )
            except Exception as check_err:
                logger.warning(f"[SDR COMPAT] Check immédiat échoué pour '{url}': {check_err}")

            response = {
                'success': True,
                'message': f'Serveur "{name}" ajouté avec succès',
                'id': new_id,
                'coordinates': {'latitude': lat, 'longitude': lon},
                'auto_geocoded': auto_geocoded,
                'initial_status': initial_status,
                'reachable': initial_reachable,
                'response_time': initial_response_time,
                'timestamp': datetime.utcnow().isoformat()
            }
            if geocode_info:
                response['geocode_info'] = geocode_info
            return jsonify(response)

        except Exception as e:
            logger.error(f"[SDR COMPAT] Erreur add custom server: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/servers/refresh', methods=['POST'])
    @login_quota('job')
    def refresh_servers():
        """
        Déclenche un check immédiat de tous les serveurs WebSDR enregistrés
        et retourne les résultats mis à jour.
        Route : POST /api/sdr-global/servers/refresh
        """
        try:
            logger.info("[SDR COMPAT] Refresh manuel des serveurs SDR déclenché")
            from .services.websdr_checker import WebSDRChecker
            checker = WebSDRChecker(db_manager)
            results = checker.check_all_servers()

            online = sum(1 for r in results if r.get('status') == 'online')
            offline = sum(1 for r in results if r.get('status') == 'offline')
            unknown = len(results) - online - offline

            logger.info(
                f"[SDR COMPAT] Refresh terminé : {len(results)} serveurs "
                f"— {online} online / {offline} offline / {unknown} unknown"
            )

            return jsonify({
                'success': True,
                'message': f'{len(results)} serveurs vérifiés',
                'summary': {
                    'total': len(results),
                    'online': online,
                    'offline': offline,
                    'unknown': unknown
                },
                'results': [
                    {
                        'id': r.get('id'),
                        'name': r.get('name'),
                        'url': r.get('url'),
                        'status': r.get('status'),
                        'response_time': r.get('response_time'),
                        'checked_at': r.get('checked_at')
                    }
                    for r in results
                ],
                'timestamp': datetime.utcnow().isoformat()
            })

        except Exception as e:
            logger.error(f"[SDR COMPAT] Erreur refresh serveurs: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/servers/<int:server_id>', methods=['DELETE'])
    @bp.route('/servers/custom/<int:server_id>', methods=['DELETE'])
    @superadmin_required
    def delete_custom_server(server_id: int):
        """Supprime un serveur (custom ou non — nettoyage serveurs morts)"""
        try:
            conn = _get_db_conn()
            cursor = conn.cursor()

            # Vérifier que le serveur existe
            cursor.execute('SELECT name FROM websdr_servers WHERE id = ?', (server_id,))
            row = cursor.fetchone()
            if not row:
                conn.close()
                return jsonify({'success': False, 'error': 'Serveur non trouvé'}), 404

            name = row[0]
            cursor.execute('DELETE FROM websdr_servers WHERE id = ?', (server_id,))
            conn.commit()
            conn.close()

            return jsonify({
                'success': True,
                'message': f'Serveur "{name}" supprimé',
                'timestamp': datetime.utcnow().isoformat()
            })

        except Exception as e:
            logger.error(f"[SDR COMPAT] Erreur delete server {server_id}: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/test/connection', methods=['POST'])
    def test_connection():
        """Teste la connexion à un serveur WebSDR"""
        import urllib.request
        import urllib.error

        try:
            data = request.get_json()
            if not data:
                return jsonify({'success': False, 'error': 'Corps JSON manquant'}), 400

            url = data.get('url', '').strip()
            if not url:
                return jsonify({'success': False, 'error': 'URL manquante'}), 400

            # Tester la connexion HTTP simple
            start_time = datetime.utcnow()
            try:
                req = urllib.request.Request(url, headers={'User-Agent': 'GeoPolSDR/1.0'})
                with urllib.request.urlopen(req, timeout=5) as resp:
                    status_code = resp.status
                    response_time = (datetime.utcnow() - start_time).total_seconds()
                    reachable = status_code < 400
            except urllib.error.URLError as e:
                reachable = False
                response_time = None
                status_code = 0

            status = 'online' if reachable else ('offline' if status_code == 0 else 'online')
            return jsonify({
                'success': True,
                'url': url,
                'reachable': reachable,
                'status_code': status_code,
                'response_time_seconds': response_time,
                # Champ 'result' attendu par websdr_global.html pour afficher le statut
                'result': {
                    'status': status,
                    'response_time': int(response_time * 1000) if response_time else None,
                    'accessible': reachable,
                    'status_code': status_code
                },
                'timestamp': datetime.utcnow().isoformat()
            })

        except Exception as e:
            logger.error(f"[SDR COMPAT] Erreur test connexion: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/servers/stats', methods=['GET'])
    def get_servers_stats():
        """Retourne les statistiques globales des serveurs WebSDR"""
        try:
            conn = _get_db_conn()
            cursor = conn.cursor()

            cursor.execute('''
                SELECT
                    COUNT(*) as total,
                    SUM(CASE WHEN status IN ('online', 'up') THEN 1 ELSE 0 END) as online,
                    SUM(CASE WHEN status IN ('offline', 'down') THEN 1 ELSE 0 END) as offline,
                    AVG(CASE WHEN status IN ('online', 'up') THEN response_time ELSE NULL END) as avg_response_time,
                    COUNT(DISTINCT country) as countries
                FROM websdr_servers
            ''')
            row = cursor.fetchone()
            conn.close()

            total, online, offline, avg_rt, countries = row if row else (0, 0, 0, None, 0)
            total = total or 0
            online = online or 0
            offline = offline or 0

            return jsonify({
                'success': True,
                'statistics': {
                    'total_servers': total,
                    'online_servers': online,
                    'offline_servers': offline,
                    'unknown_servers': total - (online + offline),
                    'availability_rate': online / total if total > 0 else 0,
                    'avg_response_time_seconds': float(avg_rt) if avg_rt else None,
                    'countries_count': countries or 0
                },
                'timestamp': datetime.utcnow().isoformat()
            })

        except Exception as e:
            logger.error(f"[SDR COMPAT] Erreur servers/stats: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    return bp


def create_sdr_network_blueprint() -> Blueprint:
    """
    Crée le blueprint /api/sdr-network pour la couche cartographique SDR.

    Route :
      GET /geojson  → stations WebSDR/KiwiSDR au format GeoJSON FeatureCollection
                      Attendu par geopol_map.js → addSDRNetworkLayer()
    """
    bp = Blueprint('sdr_network', __name__, url_prefix='/api/sdr-network')

    def _get_conn():
        project_root = Path(__file__).parent.parent.parent
        db_path = project_root / 'instance' / 'sdr.db'
        if not db_path.exists():
            db_path = project_root / 'instance' / 'geopol.db'
        conn = sqlite3.connect(str(db_path), timeout=30)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=15000")
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    @bp.route('/geojson')
    def sdr_network_geojson():
        """Retourne les stations SDR au format GeoJSON pour la carte Leaflet."""
        try:
            conn = _get_conn()
            cursor = conn.cursor()
            cursor.execute('''
                SELECT id, name, url, location, latitude, longitude,
                       status, freq_range, sdr_type
                FROM websdr_servers
                WHERE latitude IS NOT NULL AND longitude IS NOT NULL
                ORDER BY status DESC, name
            ''')
            rows = cursor.fetchall()
            conn.close()

            features = []
            for (rid, name, url, location, lat, lon, status, freq_range, sdr_type) in rows:
                status_norm = (
                    'active' if status in ('online', 'up', 'active') else
                    ('inactive' if status in ('offline', 'down', 'inactive') else 'unknown')
                )
                features.append({
                    'type': 'Feature',
                    'geometry': {
                        'type': 'Point',
                        'coordinates': [float(lon), float(lat)],
                    },
                    'properties': {
                        'id': rid,
                        'name': name or 'Serveur inconnu',
                        'url': url or '',
                        'location': location or '',
                        'status': status_norm,
                        'freq_range': freq_range or '0-30',
                        'type': sdr_type or 'websdr',
                    },
                })

            return jsonify({
                'success': True,
                'type': 'FeatureCollection',
                'features': features,
                'count': len(features),
                'timestamp': datetime.utcnow().isoformat(),
            })

        except Exception as e:
            logger.error(f"[SDR NETWORK] Erreur geojson: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    return bp
