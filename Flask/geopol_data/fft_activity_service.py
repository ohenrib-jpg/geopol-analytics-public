# Flask/geopol_data/fft_activity_service.py
"""
Service de Comptage d'Activité Spectrale FFT.

Ce service:
1. Vérifie la santé du réseau mondial SDR
2. COMPTE les émissions sur les fréquences sélectionnées
3. Stocke les comptages journaliers pour comparaison
4. NE fait PAS d'écoute ni de décodage

Version: 1.0.0
"""

import asyncio
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional
import threading
import time
import numpy as np

logger = logging.getLogger(__name__)


class FFTActivityService:
    """
    Service principal de monitoring d'activité spectrale.

    Fonctionnalités:
    - Collecte FFT depuis serveurs KiwiSDR
    - Comptage de signaux (pas de décodage)
    - Stockage horaire et agrégation journalière
    - Détection d'anomalies par comparaison historique
    """

    # Fréquences à monitorer (15 sélectionnées)
    MONITORED_FREQUENCIES = [
        # Militaire/Diplomatique (6)
        {'khz': 4625, 'id': 'UVB-76', 'category': 'military', 'name': 'The Buzzer'},
        {'khz': 5800, 'id': 'The_Pip', 'category': 'military', 'name': 'The Pip'},
        {'khz': 8992, 'id': 'NATO', 'category': 'military', 'name': 'NATO STANAG'},
        {'khz': 11175, 'id': 'HFGCS', 'category': 'military', 'name': 'US Air Force Global'},
        {'khz': 6998, 'id': 'ALE', 'category': 'military', 'name': 'ALE Networks'},
        {'khz': 8130, 'id': 'Bear_Net', 'category': 'military', 'name': 'Russian Air Force'},

        # Broadcast International (5)
        {'khz': 6000, 'id': 'BBC', 'category': 'broadcast', 'name': 'BBC World Service'},
        {'khz': 9410, 'id': 'VOA', 'category': 'broadcast', 'name': 'Voice of America'},
        {'khz': 11710, 'id': 'CRI', 'category': 'broadcast', 'name': 'China Radio Int.'},
        {'khz': 15300, 'id': 'RFI', 'category': 'broadcast', 'name': 'Radio France Int.'},
        {'khz': 17705, 'id': 'DW', 'category': 'broadcast', 'name': 'Deutsche Welle'},

        # Maritime/Urgence (4)
        {'khz': 2182, 'id': 'Distress_MF', 'category': 'emergency', 'name': 'Maritime Distress'},
        {'khz': 8414, 'id': 'DSC', 'category': 'maritime', 'name': 'Digital Selective Call'},
        {'khz': 14300, 'id': 'Emergency', 'category': 'emergency', 'name': 'Amateur Emergency'},
        {'khz': 5680, 'id': 'SAR', 'category': 'emergency', 'name': 'Search and Rescue'},
    ]

    # Serveurs KiwiSDR fiables
    KIWISDR_SERVERS = [
        {'url': 'kiwisdr.com', 'port': 8073, 'location': 'USA East', 'lat': 40.71, 'lon': -74.01},
        {'url': 'sdr.hu', 'port': 8073, 'location': 'Hungary', 'lat': 47.50, 'lon': 19.04},
        {'url': 'rx.linkfanel.net', 'port': 8073, 'location': 'Netherlands', 'lat': 52.37, 'lon': 4.90},
        {'url': 'sdr.dl1san.de', 'port': 8073, 'location': 'Germany', 'lat': 51.05, 'lon': 13.74},
        {'url': 'kiwisdr.northlandradio.nz', 'port': 8073, 'location': 'New Zealand', 'lat': -35.73, 'lon': 174.32},
        {'url': 'priyom.kiwisdr.com', 'port': 8073, 'location': 'Netherlands', 'lat': 52.00, 'lon': 5.00},
        {'url': 'sdr.vk7jj.com', 'port': 8073, 'location': 'Australia', 'lat': -42.88, 'lon': 147.33},
        # Serveurs supplémentaires pour couverture globale
        {'url': 'vk2ddm.zapto.org', 'port': 8073, 'location': 'Australia', 'lat': -33.87, 'lon': 151.21},
        {'url': 'm0rkm.ddns.net', 'port': 8073, 'location': 'United Kingdom', 'lat': 51.51, 'lon': -0.13},
        {'url': 'iw5ela.ddns.net', 'port': 8073, 'location': 'Italy', 'lat': 41.90, 'lon': 12.50},
        {'url': 'rv6lci.ddns.net', 'port': 8073, 'location': 'Russia', 'lat': 55.75, 'lon': 37.62},
        {'url': 'py2raf.ddns.net', 'port': 8073, 'location': 'Brazil', 'lat': -15.79, 'lon': -47.88},
        {'url': 'zs1ru.ddns.net', 'port': 8073, 'location': 'South Africa', 'lat': -33.92, 'lon': 18.42},
        {'url': 'ja6wfm.ddns.net', 'port': 8073, 'location': 'Japan', 'lat': 35.68, 'lon': 139.76},
        {'url': 'dl4sdr.de', 'port': 8073, 'location': 'Germany', 'lat': 51.17, 'lon': 10.45},
        {'url': 'oe5tvl.synology.me', 'port': 8073, 'location': 'Austria', 'lat': 48.21, 'lon': 16.37},
        {'url': 'plonsk.proxy.kiwisdr.com', 'port': 8073, 'location': 'Poland', 'lat': 52.62, 'lon': 20.37},
        # Serveurs supplémentaires pour couverture continentale
        {'url': 'sdr.ewll.net', 'port': 8073, 'location': 'USA West', 'lat': 37.77, 'lon': -122.41},
        {'url': 've7sdr.kiwisdr.com', 'port': 8073, 'location': 'Canada', 'lat': 49.28, 'lon': -123.12},
        {'url': 'lu4aa.org', 'port': 8073, 'location': 'Argentina', 'lat': -34.60, 'lon': -58.38},
        {'url': 'vr2x.kiwisdr.com', 'port': 8073, 'location': 'Hong Kong', 'lat': 22.32, 'lon': 114.17},
        {'url': 'vu2ns.kiwisdr.com', 'port': 8073, 'location': 'India', 'lat': 28.61, 'lon': 77.23},
        {'url': 'zl2al.kiwisdr.com', 'port': 8073, 'location': 'New Zealand', 'lat': -41.29, 'lon': 174.78},
        {'url': '5b4nc.ddns.net', 'port': 8073, 'location': 'Cyprus', 'lat': 35.18, 'lon': 33.38},
        {'url': '5z4b.kiwisdr.com', 'port': 8073, 'location': 'Kenya', 'lat': -1.29, 'lon': 36.82},
        {'url': 'cn8um.kiwisdr.com', 'port': 8073, 'location': 'Morocco', 'lat': 33.97, 'lon': -6.85},
    ]

    # Configuration
    SCAN_INTERVAL_MINUTES = 15  # Intervalle entre scans
    SCAN_DURATION_SECONDS = 5   # Durée de collecte par fréquence
    HISTORY_DAYS = 30           # Jours d'historique pour comparaison

    def __init__(self, db_manager):
        """
        Initialise le service FFT Activity.

        Args:
            db_manager: Instance de DatabaseManager
        """
        self.db = db_manager
        self.kiwi_manager = None
        self._monitoring_active = False
        self._monitoring_thread = None
        self._last_scan_time = None

        # Cache mémoire pour données temps réel
        self._activity_cache: Dict[int, dict] = {}
        self._network_health_cache: Dict[str, dict] = {}

        # Initialiser les tables
        self._init_database_tables()

        # Initialiser le gestionnaire KiwiSDR
        self._init_kiwi_manager()

    def _init_database_tables(self):
        """Crée les tables nécessaires si elles n'existent pas."""
        conn = self.db.get_connection()
        cursor = conn.cursor()

        try:
            # Table: Comptage horaire
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS fft_activity_hourly (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    frequency_khz INTEGER NOT NULL,
                    frequency_id TEXT,
                    category TEXT,
                    hour_bucket DATETIME NOT NULL,
                    signal_count INTEGER DEFAULT 0,
                    avg_power_db REAL,
                    peak_power_db REAL,
                    noise_floor_db REAL,
                    activity_level TEXT,
                    server_name TEXT,
                    samples_count INTEGER DEFAULT 0,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(frequency_khz, hour_bucket, server_name)
                )
            """)

            # Table: Agrégation journalière
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS fft_activity_daily (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    frequency_khz INTEGER NOT NULL,
                    frequency_id TEXT,
                    category TEXT,
                    date DATE NOT NULL,
                    total_signals INTEGER DEFAULT 0,
                    avg_signals_per_hour REAL,
                    max_signals_hour INTEGER,
                    min_signals_hour INTEGER,
                    avg_power_db REAL,
                    peak_power_db REAL,
                    observations_count INTEGER DEFAULT 0,
                    anomaly_score REAL DEFAULT 0.0,
                    trend TEXT,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(frequency_khz, date)
                )
            """)

            # Table: Santé réseau SDR
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS sdr_network_health (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    server_name TEXT NOT NULL,
                    server_url TEXT NOT NULL,
                    latitude REAL,
                    longitude REAL,
                    location TEXT,
                    status TEXT DEFAULT 'unknown',
                    response_time_ms INTEGER,
                    last_fft_success DATETIME,
                    last_fft_failure DATETIME,
                    consecutive_failures INTEGER DEFAULT 0,
                    total_scans INTEGER DEFAULT 0,
                    successful_scans INTEGER DEFAULT 0,
                    checked_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(server_url)
                )
            """)

            # Table: Serveurs SDR configurés
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS sdr_configured_servers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    url TEXT NOT NULL,
                    port INTEGER NOT NULL,
                    location TEXT NOT NULL,
                    latitude REAL,
                    longitude REAL,
                    is_active BOOLEAN DEFAULT 1,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(url, port)
                )
            """)

            # Index pour performances
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_fft_hourly_freq_hour
                ON fft_activity_hourly(frequency_khz, hour_bucket)
            """)

            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_fft_daily_freq_date
                ON fft_activity_daily(frequency_khz, date)
            """)

            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_fft_daily_date
                ON fft_activity_daily(date)
            """)

            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_network_health_status
                ON sdr_network_health(status)
            """)

            conn.commit()
            logger.info("[FFT Activity] Tables initialisees")

            # Insérer les serveurs par défaut
            self._init_default_servers(cursor, conn)

        except Exception as e:
            logger.error(f"[FFT Activity] Erreur init tables: {e}")
            conn.rollback()
        finally:
            conn.close()

    def _init_default_servers(self, cursor, conn):
        """Insère les serveurs KiwiSDR par défaut."""
        for server in self.KIWISDR_SERVERS:
            try:
                # Insérer dans sdr_network_health (pour la santé réseau)
                cursor.execute("""
                    INSERT OR IGNORE INTO sdr_network_health
                    (server_name, server_url, latitude, longitude, location, status)
                    VALUES (?, ?, ?, ?, ?, 'unknown')
                """, (
                    server['location'],
                    f"{server['url']}:{server['port']}",
                    server['lat'],
                    server['lon'],
                    server['location']
                ))

                # Insérer dans sdr_configured_servers (pour la configuration)
                cursor.execute("""
                    INSERT OR IGNORE INTO sdr_configured_servers
                    (url, port, location, latitude, longitude, is_active)
                    VALUES (?, ?, ?, ?, ?, 1)
                """, (
                    server['url'],
                    server['port'],
                    server['location'],
                    server['lat'],
                    server['lon']
                ))
            except Exception as e:
                logger.warning(f"[FFT Activity] Erreur insertion serveur {server['url']}: {e}")
        conn.commit()

    def get_configured_servers(self):
        """Récupère la liste des serveurs configurés depuis la base de données."""
        conn = self.db.get_connection()
        cursor = conn.cursor()

        try:
            cursor.execute("""
                SELECT id, url, port, location, latitude, longitude, is_active
                FROM sdr_configured_servers
                WHERE is_active = 1
                ORDER BY location
            """)

            servers = []
            for row in cursor.fetchall():
                servers.append({
                    'id': row[0],
                    'url': row[1],
                    'port': row[2],
                    'location': row[3],
                    'lat': row[4],
                    'lon': row[5],
                    'is_active': row[6]
                })
            return servers
        except Exception as e:
            logger.error(f"[FFT Activity] Erreur récupération serveurs configurés: {e}")
            return []
        finally:
            conn.close()

    def _init_kiwi_manager(self):
        """Initialise le gestionnaire KiwiSDR."""
        try:
            from .connectors.kiwisdr_client import KiwiSDRManager
            self.kiwi_manager = KiwiSDRManager()

            # Ajouter les serveurs
            configured_servers = self.get_configured_servers()
            for server in configured_servers:
                self.kiwi_manager.add_server(server['url'], server['port'])

            logger.info(f"[FFT Activity] {len(configured_servers)} serveurs KiwiSDR configures")

        except ImportError as e:
            logger.warning(f"[FFT Activity] Module KiwiSDR non disponible: {e}")
            self.kiwi_manager = None

    # =========================================================================
    # COLLECTE ET COMPTAGE
    # =========================================================================

    async def scan_all_frequencies(self) -> Dict[int, dict]:
        """
        Scanne toutes les fréquences monitorées.

        Returns:
            Dict {frequency_khz: activity_metrics}
        """
        if not self.kiwi_manager:
            logger.warning("[FFT Activity] KiwiSDR Manager non disponible — aucune donnee retournee")
            return {}

        results = {}
        current_hour = datetime.utcnow().replace(minute=0, second=0, microsecond=0)

        for freq_config in self.MONITORED_FREQUENCIES:
            freq_khz = freq_config['khz']

            try:
                # Scanner sur tous les serveurs
                server_results = await self.kiwi_manager.scan_frequency(
                    freq_khz,
                    duration_seconds=self.SCAN_DURATION_SECONDS
                )

                # Agréger les résultats de tous les serveurs
                valid_results = [
                    r for r in server_results.values()
                    if r.get('status') == 'success'
                ]

                if valid_results:
                    avg_signals = np.mean([r['signal_count'] for r in valid_results])
                    avg_power = np.mean([r['avg_power_db'] for r in valid_results])
                    peak_power = max(r['peak_power_db'] for r in valid_results)

                    activity = {
                        'frequency_khz': freq_khz,
                        'frequency_id': freq_config['id'],
                        'category': freq_config['category'],
                        'name': freq_config['name'],
                        'signal_count': int(avg_signals),
                        'avg_power_db': round(avg_power, 2),
                        'peak_power_db': round(peak_power, 2),
                        'noise_floor_db': round(avg_power - 15, 2),  # Estimation
                        'activity_level': self._classify_activity(int(avg_signals)),
                        'servers_responded': len(valid_results),
                        'timestamp': datetime.utcnow().isoformat()
                    }

                    results[freq_khz] = activity

                    # Sauvegarder en base
                    self._save_hourly_activity(activity, current_hour)

                    # Mettre en cache
                    self._activity_cache[freq_khz] = activity

            except Exception as e:
                logger.error(f"[FFT Activity] Erreur scan {freq_khz} kHz: {e}")

        self._last_scan_time = datetime.utcnow()
        return results

    # _generate_simulated_data SUPPRIMEE (Phase 7 Verite des Donnees 2026-08-12)
    # Les donnees SDR ne sont retournees que si KiwiSDR est disponible.

    def _classify_activity(self, signal_count: int) -> str:
        """Classifie le niveau d'activité."""
        if signal_count < 5:
            return 'low'
        elif signal_count < 15:
            return 'normal'
        elif signal_count < 30:
            return 'high'
        else:
            return 'extreme'

    def _save_hourly_activity(self, activity: dict, hour_bucket: datetime):
        """Sauvegarde l'activité horaire en base."""
        try:
            success = self.db.execute_update("""
                INSERT OR REPLACE INTO fft_activity_hourly
                (frequency_khz, frequency_id, category, hour_bucket,
                 signal_count, avg_power_db, peak_power_db, noise_floor_db,
                 activity_level, server_name, samples_count)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                activity['frequency_khz'],
                activity.get('frequency_id'),
                activity.get('category'),
                hour_bucket.isoformat(),
                activity['signal_count'],
                activity.get('avg_power_db'),
                activity.get('peak_power_db'),
                activity.get('noise_floor_db'),
                activity.get('activity_level'),
                'aggregated',
                activity.get('servers_responded', 1)
            ))

            if success:
                logger.debug(f"[FFT Activity] Sauvegarde {activity['frequency_khz']} kHz: {activity['signal_count']} signaux")

        except Exception as e:
            logger.error(f"[FFT Activity] Erreur sauvegarde: {e}")

    # =========================================================================
    # AGRÉGATION JOURNALIÈRE
    # =========================================================================

    def aggregate_daily(self, date: datetime = None):
        """
        Agrège les données horaires en statistiques journalières.

        Args:
            date: Date à agréger (défaut: hier)
        """
        if date is None:
            date = (datetime.utcnow() - timedelta(days=1)).date()
        elif isinstance(date, datetime):
            date = date.date()

        conn = self.db.get_connection()
        cursor = conn.cursor()

        try:
            # Pour chaque fréquence
            for freq_config in self.MONITORED_FREQUENCIES:
                freq_khz = freq_config['khz']

                # Récupérer les données horaires du jour
                cursor.execute("""
                    SELECT signal_count, avg_power_db, peak_power_db
                    FROM fft_activity_hourly
                    WHERE frequency_khz = ?
                    AND DATE(hour_bucket) = ?
                """, (freq_khz, date.isoformat()))

                rows = cursor.fetchall()

                if rows:
                    signal_counts = [r[0] for r in rows if r[0] is not None]
                    power_values = [r[1] for r in rows if r[1] is not None]
                    peak_values = [r[2] for r in rows if r[2] is not None]

                    if signal_counts:
                        total_signals = sum(signal_counts)
                        avg_signals = np.mean(signal_counts)
                        max_signals = max(signal_counts)
                        min_signals = min(signal_counts)
                        avg_power = np.mean(power_values) if power_values else None
                        peak_power = max(peak_values) if peak_values else None

                        # Calculer score d'anomalie
                        anomaly_score = self._calculate_anomaly_score(
                            freq_khz, avg_signals, date
                        )

                        # Déterminer tendance
                        trend = self._calculate_trend(freq_khz, avg_signals, date)

                        # Sauvegarder
                        cursor.execute("""
                            INSERT OR REPLACE INTO fft_activity_daily
                            (frequency_khz, frequency_id, category, date,
                             total_signals, avg_signals_per_hour, max_signals_hour,
                             min_signals_hour, avg_power_db, peak_power_db,
                             observations_count, anomaly_score, trend, updated_at)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                        """, (
                            freq_khz,
                            freq_config['id'],
                            freq_config['category'],
                            date.isoformat(),
                            total_signals,
                            round(avg_signals, 2),
                            max_signals,
                            min_signals,
                            round(avg_power, 2) if avg_power else None,
                            round(peak_power, 2) if peak_power else None,
                            len(rows),
                            round(anomaly_score, 2),
                            trend
                        ))

            conn.commit()
            logger.info(f"[FFT Activity] Agregation journaliere terminee pour {date}")

        except Exception as e:
            logger.error(f"[FFT Activity] Erreur agregation: {e}")
            conn.rollback()
        finally:
            conn.close()

    def _calculate_anomaly_score(self, frequency_khz: int,
                                  current_avg: float,
                                  current_date) -> float:
        """
        Calcule un score d'anomalie basé sur l'historique.

        Score = (current - mean) / std_dev
        """
        conn = self.db.get_connection()
        cursor = conn.cursor()

        try:
            # Récupérer la moyenne et écart-type des 30 derniers jours
            cursor.execute("""
                SELECT AVG(avg_signals_per_hour),
                       AVG(avg_signals_per_hour * avg_signals_per_hour) -
                       AVG(avg_signals_per_hour) * AVG(avg_signals_per_hour) as variance
                FROM fft_activity_daily
                WHERE frequency_khz = ?
                AND date < ?
                AND date >= DATE(?, '-30 days')
            """, (frequency_khz, current_date, current_date))

            row = cursor.fetchone()

            if row and row[0] is not None:
                mean = row[0]
                variance = row[1] if row[1] and row[1] > 0 else 1
                std_dev = np.sqrt(variance)

                if std_dev > 0:
                    return (current_avg - mean) / std_dev
                return 0.0

            return 0.0

        finally:
            conn.close()

    def _calculate_trend(self, frequency_khz: int,
                         current_avg: float,
                         current_date) -> str:
        """Calcule la tendance (up, down, stable)."""
        conn = self.db.get_connection()
        cursor = conn.cursor()

        try:
            # Moyenne des 7 derniers jours
            cursor.execute("""
                SELECT AVG(avg_signals_per_hour)
                FROM fft_activity_daily
                WHERE frequency_khz = ?
                AND date < ?
                AND date >= DATE(?, '-7 days')
            """, (frequency_khz, current_date, current_date))

            row = cursor.fetchone()

            if row and row[0] is not None:
                prev_avg = row[0]
                diff_pct = ((current_avg - prev_avg) / prev_avg * 100) if prev_avg > 0 else 0

                if diff_pct > 20:
                    return 'up'
                elif diff_pct < -20:
                    return 'down'

            return 'stable'

        finally:
            conn.close()

    # =========================================================================
    # SANTÉ RÉSEAU
    # =========================================================================

    async def check_network_health(self) -> Dict[str, dict]:
        """
        Vérifie la santé de tous les serveurs SDR.

        Returns:
            Dict {server_url: health_status}
        """
        if not self.kiwi_manager:
            return self._get_cached_health()

        health_results = await self.kiwi_manager.check_servers_health()

        # Sauvegarder en base
        for server_id, health in health_results.items():
            self._update_server_health(server_id, health)
            self._network_health_cache[server_id] = health

        return health_results

    def _update_server_health(self, server_id: str, health: dict):
        """Met à jour la santé d'un serveur en base."""
        try:
            status = health.get('status', 'unknown')
            response_time = health.get('response_time_ms')

            if status == 'online':
                self.db.execute_update("""
                    UPDATE sdr_network_health SET
                        status = ?,
                        response_time_ms = ?,
                        last_fft_success = CURRENT_TIMESTAMP,
                        consecutive_failures = 0,
                        total_scans = total_scans + 1,
                        successful_scans = successful_scans + 1,
                        checked_at = CURRENT_TIMESTAMP
                    WHERE server_url = ?
                """, (status, response_time, server_id))
            else:
                self.db.execute_update("""
                    UPDATE sdr_network_health SET
                        status = ?,
                        last_fft_failure = CURRENT_TIMESTAMP,
                        consecutive_failures = consecutive_failures + 1,
                        total_scans = total_scans + 1,
                        checked_at = CURRENT_TIMESTAMP
                    WHERE server_url = ?
                """, (status, server_id))

        except Exception as e:
            logger.error(f"[FFT Activity] Erreur update health: {e}")

    def _get_cached_health(self) -> Dict[str, dict]:
        """Retourne la santé en cache."""
        return self._network_health_cache

    def get_network_health_summary(self) -> dict:
        """
        Retourne un résumé de la santé du réseau.

        Returns:
            Dict avec stats globales
        """
        conn = self.db.get_connection()
        cursor = conn.cursor()

        try:
            cursor.execute("""
                SELECT
                    COUNT(*) as total,
                    SUM(CASE WHEN status = 'online' THEN 1 ELSE 0 END) as online,
                    SUM(CASE WHEN status = 'offline' THEN 1 ELSE 0 END) as offline,
                    SUM(CASE WHEN status = 'error' THEN 1 ELSE 0 END) as error,
                    AVG(CASE WHEN status = 'online' THEN response_time_ms END) as avg_latency
                FROM sdr_network_health
            """)

            row = cursor.fetchone()

            if row:
                total = row[0] or 0
                online = row[1] or 0
                return {
                    'total_servers': total,
                    'online': online,
                    'offline': row[2] or 0,
                    'error': row[3] or 0,
                    'availability_percent': round(online / total * 100, 1) if total > 0 else 0,
                    'avg_latency_ms': round(row[4], 1) if row[4] else None,
                    'last_check': datetime.utcnow().isoformat()
                }

            return {'total_servers': 0, 'online': 0}

        finally:
            conn.close()

    def get_servers_for_map(self) -> List[dict]:
        """
        Retourne les serveurs avec coordonnées pour la carte.

        Returns:
            Liste de serveurs avec lat/lon et status
        """
        conn = self.db.get_connection()
        cursor = conn.cursor()

        try:
            cursor.execute("""
                SELECT
                    snh.server_name,
                    snh.server_url,
                    snh.latitude,
                    snh.longitude,
                    snh.location,
                    snh.status,
                    snh.response_time_ms,
                    snh.checked_at,
                    scs.id as config_id
                FROM sdr_network_health snh
                LEFT JOIN sdr_configured_servers scs ON
                    scs.url || ':' || scs.port = snh.server_url
                WHERE snh.latitude IS NOT NULL AND snh.longitude IS NOT NULL
            """)

            servers = []
            for row in cursor.fetchall():
                servers.append({
                    'name': row[0],
                    'url': row[1],
                    'lat': row[2],
                    'lon': row[3],
                    'location': row[4],
                    'status': row[5],
                    'latency_ms': row[6],
                    'last_check': row[7],
                    'config_id': row[8]
                })

            return servers

        finally:
            conn.close()

    # =========================================================================
    # REQUÊTES DASHBOARD
    # =========================================================================

    def get_current_activity(self) -> Dict[int, dict]:
        """Retourne l'activité actuelle en cache."""
        if not self._activity_cache:
            # Charger depuis la base
            conn = self.db.get_connection()
            cursor = conn.cursor()

            try:
                cursor.execute("""
                    SELECT frequency_khz, frequency_id, category,
                           signal_count, avg_power_db, peak_power_db,
                           activity_level, hour_bucket
                    FROM fft_activity_hourly
                    WHERE hour_bucket >= datetime('now', '-1 hour')
                    ORDER BY hour_bucket DESC
                """)

                for row in cursor.fetchall():
                    freq_khz = row[0]
                    if freq_khz not in self._activity_cache:
                        self._activity_cache[freq_khz] = {
                            'frequency_khz': freq_khz,
                            'frequency_id': row[1],
                            'category': row[2],
                            'signal_count': row[3],
                            'avg_power_db': row[4],
                            'peak_power_db': row[5],
                            'activity_level': row[6],
                            'timestamp': row[7]
                        }

            finally:
                conn.close()

        return self._activity_cache

    def get_daily_comparison(self, frequency_khz: int, days: int = 30) -> List[dict]:
        """
        Retourne l'historique journalier pour comparaison.

        Args:
            frequency_khz: Fréquence
            days: Nombre de jours

        Returns:
            Liste de données journalières
        """
        conn = self.db.get_connection()
        cursor = conn.cursor()

        try:
            cursor.execute("""
                SELECT date, total_signals, avg_signals_per_hour,
                       max_signals_hour, min_signals_hour,
                       avg_power_db, anomaly_score, trend
                FROM fft_activity_daily
                WHERE frequency_khz = ?
                AND date >= DATE('now', ?)
                ORDER BY date ASC
            """, (frequency_khz, f'-{days} days'))

            return [{
                'date': row[0],
                'total_signals': row[1],
                'avg_signals': row[2],
                'max_signals': row[3],
                'min_signals': row[4],
                'avg_power_db': row[5],
                'anomaly_score': row[6],
                'trend': row[7]
            } for row in cursor.fetchall()]

        finally:
            conn.close()

    def get_activity_heatmap_data(self) -> List[dict]:
        """
        Retourne les données pour la heatmap de la carte.

        Returns:
            Liste avec activité par serveur/zone
        """
        # Combiner santé réseau et activité
        servers = self.get_servers_for_map()
        activity = self.get_current_activity()

        # Calculer activité agrégée
        total_signals = sum(a.get('signal_count', 0) for a in activity.values())
        avg_activity = total_signals / len(activity) if activity else 0

        for server in servers:
            # Estimer activité basée sur la catégorie de fréquences
            server['activity_level'] = self._classify_activity(int(avg_activity))
            server['signal_count'] = int(avg_activity)

        return servers

    def get_frequency_list(self) -> List[dict]:
        """Retourne la liste des fréquences monitorées."""
        return self.MONITORED_FREQUENCIES.copy()

    # =========================================================================
    # MONITORING CONTINU
    # =========================================================================

    def start_monitoring(self):
        """Démarre le monitoring en arrière-plan."""
        if self._monitoring_active:
            logger.warning("[FFT Activity] Monitoring deja actif")
            return

        self._monitoring_active = True
        self._monitoring_thread = threading.Thread(
            target=self._monitoring_loop,
            daemon=True
        )
        self._monitoring_thread.start()
        logger.info("[FFT Activity] Monitoring demarre")

    def stop_monitoring(self):
        """Arrête le monitoring."""
        self._monitoring_active = False
        if self._monitoring_thread:
            self._monitoring_thread.join(timeout=5)
        logger.info("[FFT Activity] Monitoring arrete")

    def _monitoring_loop(self):
        """Boucle principale de monitoring."""
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        while self._monitoring_active:
            try:
                # Scanner toutes les fréquences
                loop.run_until_complete(self.scan_all_frequencies())

                # Vérifier santé réseau toutes les 4 itérations (~1h)
                if hasattr(self, '_health_check_counter'):
                    self._health_check_counter += 1
                else:
                    self._health_check_counter = 0

                if self._health_check_counter >= 4:
                    loop.run_until_complete(self.check_network_health())
                    self._health_check_counter = 0

                # Attendre l'intervalle
                time.sleep(self.SCAN_INTERVAL_MINUTES * 60)

            except Exception as e:
                logger.error(f"[FFT Activity] Erreur monitoring: {e}")
                time.sleep(60)  # Attente en cas d'erreur

        loop.close()

    def get_monitoring_status(self) -> dict:
        """Retourne le statut du monitoring."""
        return {
            'active': self._monitoring_active,
            'last_scan': self._last_scan_time.isoformat() if self._last_scan_time else None,
            'frequencies_monitored': len(self.MONITORED_FREQUENCIES),
            'servers_configured': len(self.KIWISDR_SERVERS),
            'cache_size': len(self._activity_cache),
            'scan_interval_minutes': self.SCAN_INTERVAL_MINUTES
        }


# Singleton pour accès global
_fft_service_instance = None


def get_fft_activity_service(db_manager=None) -> Optional[FFTActivityService]:
    """
    Retourne l'instance singleton du service FFT Activity.

    Args:
        db_manager: Instance DatabaseManager (requis au premier appel)
    """
    global _fft_service_instance

    if _fft_service_instance is None and db_manager is not None:
        _fft_service_instance = FFTActivityService(db_manager)

    return _fft_service_instance
