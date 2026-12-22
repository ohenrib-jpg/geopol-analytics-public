"""
Service FFT Activity - Monitoring continu de l'activite spectrale

Ce service est responsable de :
- Monitoring continu des frequences configurees
- Capture FFT reelle via WebSDR (KiwiSDR / OpenWebRX)
- Modele 3 etats : real / stale / unavailable (ZERO simulation)
- Scan parallele avec quarantaine des stations defaillantes

Version refonte : simulation supprimee, donnees reelles uniquement.
"""

import logging
import threading
import time
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Any, Optional

logger = logging.getLogger(__name__)

# Phase 4 : frequence 121.5 MHz = frequence de detresse, interdite
FORBIDDEN_FREQUENCIES_KHZ = [121500.0]


class FFTActivityService:
    """Service de monitoring continu de l'activite FFT - donnees reelles uniquement"""

    def __init__(self, db_manager: Optional[Any] = None):
        self.db_manager = db_manager
        self.monitoring_active = False
        self.monitoring_thread = None
        self.monitoring_interval = 300  # 5 minutes (était 60s — trop fréquent)
        self.current_activity = {}  # Cache des activites courantes
        self.last_scan_time = None
        self._cached_frequencies = []
        self._freq_cache_time = None

        # Phase 2 : derniere donnee reelle connue par frequence
        self.last_known_data: Dict[float, Dict[str, Any]] = {}

        # Configuration FFT
        self.fft_window_size = 1024
        self.sample_rate = 48000

        # Initialiser la DB
        try:
            self._init_db()
        except Exception as _init_err:
            logger.warning(f"[FFT] _init_db() au demarrage echouee: {_init_err}")

        # Restaurer last_known_data depuis la DB pour eviter le fallback unavailable apres redemarrage
        self._restore_last_known_from_db()

        logger.info("[FFT] FFTActivityService initialise (mode reel uniquement, zero simulation)")

    def _get_db_connection(self):
        """Obtient une connexion optimisée à la base de données SDR"""
        project_root = Path(__file__).parent.parent.parent.parent
        db_path = project_root / 'instance' / 'sdr.db'
        if not db_path.exists():
            db_path = project_root / 'instance' / 'geopol.db'
        conn = sqlite3.connect(str(db_path), timeout=30)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=15000")
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    def _init_db(self):
        """Initialise les tables necessaires"""
        try:
            conn = self._get_db_connection()
            cursor = conn.cursor()

            # Table pour le suivi de l'activite FFT
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS sdr_fft_activity (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    frequency_khz REAL NOT NULL,
                    scan_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    signal_count INTEGER,
                    avg_power_db REAL,
                    max_power_db REAL,
                    activity_level TEXT,
                    is_anomaly BOOLEAN DEFAULT 0,
                    notes TEXT
                )
            ''')

            # Table pour les statistiques de monitoring
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS sdr_monitoring_stats (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    stat_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    total_servers INTEGER,
                    online_servers INTEGER,
                    avg_response_time REAL,
                    total_frequencies INTEGER,
                    active_frequencies INTEGER,
                    scan_duration_seconds REAL
                )
            ''')

            # Table des frequences configurees
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS sdr_configured_frequencies (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    khz REAL NOT NULL UNIQUE,
                    name TEXT,
                    category TEXT,
                    min_freq REAL,
                    max_freq REAL,
                    description TEXT,
                    is_active BOOLEAN DEFAULT 1,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')

            # Migration : colonne 'source'
            try:
                cursor.execute("ALTER TABLE sdr_fft_activity ADD COLUMN source TEXT DEFAULT 'unknown'")
                conn.commit()
            except Exception:
                pass

            # Migration : colonne 'data_state' (Phase 2)
            try:
                cursor.execute("ALTER TABLE sdr_fft_activity ADD COLUMN data_state TEXT DEFAULT 'real'")
                conn.commit()
            except Exception:
                pass

            # Phase 3 : colonne server_type dans websdr_servers
            try:
                cursor.execute("ALTER TABLE websdr_servers ADD COLUMN server_type TEXT DEFAULT 'unknown'")
                conn.commit()
            except Exception:
                pass

            # Phase 4 fix : colonnes snr_db / noise_floor_db dans sdr_fft_activity
            for col in ['snr_db', 'noise_floor_db']:
                try:
                    cursor.execute(f"ALTER TABLE sdr_fft_activity ADD COLUMN {col} REAL")
                    conn.commit()
                except Exception:
                    pass

            # Phase 5A-2 : colonnes freq_min_khz / freq_max_khz (numériques, en kHz)
            for col, default in [('freq_min_khz', 0), ('freq_max_khz', 30000)]:
                try:
                    cursor.execute(f"ALTER TABLE websdr_servers ADD COLUMN {col} REAL DEFAULT {default}")
                    conn.commit()
                except Exception:
                    pass
            # Peuplement depuis freq_range TEXT existant ("min-max" en MHz)
            try:
                cursor.execute("SELECT id, freq_range FROM websdr_servers WHERE freq_min_khz=0 AND freq_max_khz=30000 AND freq_range IS NOT NULL")
                for row_id, fr in cursor.fetchall():
                    if fr and '-' in fr:
                        parts = fr.split('-', 1)
                        try:
                            fmin = float(parts[0]) * 1000  # MHz → kHz
                            fmax = float(parts[1]) * 1000
                            cursor.execute("UPDATE websdr_servers SET freq_min_khz=?, freq_max_khz=? WHERE id=?",
                                           (fmin, fmax, row_id))
                        except (ValueError, IndexError):
                            pass
                conn.commit()
            except Exception:
                pass

            # Inserer les bandes par defaut si la table est vide
            cursor.execute('SELECT COUNT(*) FROM sdr_configured_frequencies')
            if cursor.fetchone()[0] == 0:
                default_bands = [
                    # HF - Shortwave & Amateur
                    (4625, 'UVB-76 The Buzzer', 'military', 4.6, 4.7, 'Station russe mysterieuse - 4625 kHz'),
                    (5800, 'The Pip', 'military', 5.7, 5.9, 'Station marqueur russe - 5800 kHz'),
                    (8992, 'NATO HF', 'military', 8.9, 9.0, 'Communications NATO - 8992 kHz'),
                    (7000, 'Amateur 40m', 'amateur', 7.0, 7.3, 'Bande amateur 40m - 7000-7300 kHz'),
                    (14175, 'Amateur 20m', 'amateur', 14.0, 14.35, 'Bande amateur 20m - 14000-14350 kHz'),
                    # Broadcast
                    (6000, 'BBC World Service', 'broadcast', 5.9, 6.2, 'BBC World Service - 6000 kHz'),
                    (9410, 'Voice of America', 'broadcast', 9.4, 9.5, 'VOA - 9410 kHz'),
                    (11710, 'China Radio Int.', 'broadcast', 11.7, 11.8, 'Radio Chine Internationale - 11710 kHz'),
                    # Marine & Aviation (Phase 4 : PAS 121.5 MHz)
                    (2182, 'Maritime Distress', 'marine', 2.1, 2.2, 'Frequence de detresse maritime - 2182 kHz'),
                    (8414, 'Marine DSC', 'marine', 8.4, 8.5, 'Digital Selective Calling - 8414 kHz'),
                    (8890, 'Aviation HF', 'aviation', 8.8, 9.0, 'Communications aeriennes HF - 8890 kHz'),
                    # Signaux speciaux
                    (3330, 'Oddity HF', 'utility', 3.3, 3.4, 'Signaux divers - 3330 kHz'),
                    (17000, 'Time Signal WWV', 'utility', 17.0, 17.1, 'Signal horaire - 17000 kHz'),
                ]
                for khz, name, cat, min_f, max_f, desc in default_bands:
                    cursor.execute('''
                        INSERT OR IGNORE INTO sdr_configured_frequencies
                        (khz, name, category, min_freq, max_freq, description, is_active)
                        VALUES (?, ?, ?, ?, ?, ?, 1)
                    ''', (khz, name, cat, min_f, max_f, desc))

            # Phase 4 : supprimer 121.5 MHz si elle existe
            for forbidden_khz in FORBIDDEN_FREQUENCIES_KHZ:
                cursor.execute('DELETE FROM sdr_configured_frequencies WHERE khz = ?', (forbidden_khz,))

            conn.commit()
            conn.close()

        except Exception as e:
            logger.error(f"[FFT] Erreur initialisation DB: {e}")

    def _restore_last_known_from_db(self):
        """Restaure last_known_data depuis la DB au demarrage pour eviter le fallback unavailable"""
        try:
            conn = self._get_db_connection()
            cursor = conn.cursor()
            # Recuperer la donnee reelle la plus recente par frequence
            cursor.execute('''
                SELECT frequency_khz, signal_count, avg_power_db, max_power_db,
                       activity_level, scan_time, source
                FROM sdr_fft_activity
                WHERE data_state = 'real'
                  AND id IN (
                      SELECT MAX(id) FROM sdr_fft_activity
                      WHERE data_state = 'real'
                      GROUP BY frequency_khz
                  )
            ''')
            rows = cursor.fetchall()
            conn.close()
            for row in rows:
                freq_khz, signal_count, avg_power, max_power, activity_level, scan_time, source = row
                self.last_known_data[float(freq_khz)] = {
                    'signal_count': signal_count or 0,
                    'avg_power_db': avg_power or -80.0,
                    'max_power_db': max_power or -80.0,
                    'activity_level': activity_level or 'unknown',
                    'timestamp': scan_time,
                    'source': source or 'unknown',
                    'data_state': 'real'
                }
            if self.last_known_data:
                logger.info(f"[FFT] last_known_data restaure: {len(self.last_known_data)} frequences depuis DB")
        except Exception as e:
            logger.warning(f"[FFT] Impossible de restaurer last_known_data: {e}")

    def start_monitoring(self, interval: int = 60):
        """Demarre le monitoring continu"""
        if self.monitoring_active:
            logger.warning("[FFT] Monitoring deja actif")
            return False

        self.monitoring_interval = interval
        self.monitoring_active = True

        self.monitoring_thread = threading.Thread(
            target=self._monitoring_loop,
            daemon=True,
            name='FFTMonitoringThread'
        )
        self.monitoring_thread.start()

        logger.info(f"[FFT] Monitoring FFT demarre (intervalle: {interval}s, mode reel uniquement)")
        return True

    def stop_monitoring(self):
        """Arrete le monitoring continu"""
        if not self.monitoring_active:
            logger.warning("[FFT] Monitoring deja inactif")
            return False

        self.monitoring_active = False

        if self.monitoring_thread and self.monitoring_thread.is_alive():
            self.monitoring_thread.join(timeout=5)

        logger.info("[FFT] Monitoring FFT arrete")
        return True

    def _monitoring_loop(self):
        """Boucle principale de monitoring"""
        logger.info("[FFT] Boucle de monitoring FFT demarree (zero simulation)")

        # Log de demarrage : nombre de serveurs par type, frequences configurees
        self._log_startup_info()

        while self.monitoring_active:
            try:
                start_time = time.time()
                logger.info("[FFT] Debut du scan FFT...")

                # Health check des serveurs WebSDR retiré de la boucle FFT
                # → géré par Celery (check-sdr-servers, 3x/jour)

                # Analyse spectrale FFT -- donnees reelles uniquement
                scan_results = self.scan_all_frequencies()

                # Mettre a jour le cache
                self.current_activity = scan_results
                self.last_scan_time = datetime.utcnow()

                scan_duration = time.time() - start_time
                logger.info(f"[FFT] Scan FFT termine en {scan_duration:.2f}s")

                self._save_monitoring_stats(scan_duration)

            except Exception as e:
                logger.error(f"[FFT] Erreur dans la boucle de monitoring: {e}")

            # Attendre l'intervalle suivant
            if self.monitoring_active:
                for _ in range(self.monitoring_interval):
                    if not self.monitoring_active:
                        break
                    time.sleep(1)

    def _log_startup_info(self):
        """Log les infos de demarrage : serveurs par type, frequences configurees."""
        try:
            conn = self._get_db_connection()
            c = conn.cursor()

            # Serveurs par type
            try:
                c.execute("""
                    SELECT COALESCE(server_type, 'unknown') as stype, COUNT(*)
                    FROM websdr_servers
                    GROUP BY stype
                """)
                type_counts = {r[0]: r[1] for r in c.fetchall()}
                logger.info(f"[FFT] Serveurs par type: {type_counts}")
            except Exception:
                pass

            # Frequences configurees
            c.execute("SELECT COUNT(*) FROM sdr_configured_frequencies WHERE is_active = 1")
            freq_count = c.fetchone()[0]
            logger.info(f"[FFT] Frequences actives configurees: {freq_count}")

            conn.close()
        except Exception as e:
            logger.debug(f"[FFT] Erreur log startup: {e}")

    def _save_monitoring_stats(self, scan_duration: float):
        """Sauvegarde les statistiques de monitoring"""
        try:
            conn = self._get_db_connection()
            cursor = conn.cursor()

            total_servers = 0
            online_servers = 0
            avg_response_time = 0.0

            try:
                cursor.execute('SELECT COUNT(*) FROM websdr_servers')
                total_servers = cursor.fetchone()[0]

                cursor.execute('SELECT COUNT(*) FROM websdr_servers WHERE status = "online"')
                online_servers = cursor.fetchone()[0]

                cursor.execute('SELECT AVG(response_time) FROM websdr_servers WHERE status = "online"')
                avg_response_time = cursor.fetchone()[0] or 0.0
            except sqlite3.OperationalError as e:
                if "no such table: websdr_servers" in str(e):
                    logger.warning("[FFT] Table websdr_servers non trouvee")
                else:
                    raise

            cursor.execute('SELECT COUNT(DISTINCT frequency_khz) FROM sdr_fft_activity')
            total_frequencies = cursor.fetchone()[0]

            cursor.execute('SELECT COUNT(DISTINCT frequency_khz) FROM sdr_fft_activity WHERE activity_level != "none"')
            active_frequencies = cursor.fetchone()[0]

            cursor.execute('''
                INSERT INTO sdr_monitoring_stats
                (total_servers, online_servers, avg_response_time,
                 total_frequencies, active_frequencies, scan_duration_seconds)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (total_servers, online_servers, avg_response_time,
                  total_frequencies, active_frequencies, scan_duration))

            conn.commit()
            conn.close()

        except Exception as e:
            logger.error(f"[FFT] Erreur sauvegarde stats monitoring: {e}")

    # =========================================================================
    # RECUPERATION REELLE -- stations WebSDR de la DB via real_scanner
    # =========================================================================

    def _get_all_online_stations(self) -> list:
        """Retourne toutes les stations online triees par temps de reponse"""
        try:
            conn = self._get_db_connection()
            c = conn.cursor()
            c.execute("""
                SELECT id, name, url, COALESCE(server_type, 'unknown') as server_type
                FROM websdr_servers
                WHERE status = 'online'
                ORDER BY CASE WHEN response_time IS NULL THEN 9999 ELSE response_time END ASC
            """)
            rows = c.fetchall()
            conn.close()
            return [{'id': r[0], 'name': r[1], 'url': r[2], 'server_type': r[3]} for r in rows]
        except Exception as e:
            logger.error(f"[FFT] Erreur recuperation stations: {e}")
            return []

    def _fetch_real_fft_parallel(self, stations: list, freq_list: list) -> Optional[dict]:
        """
        Phase 5 : scan parallele des stations.
        Retourne un dict {freq_khz: metrics} fusionne depuis toutes les stations qui repondent.
        """
        try:
            from .real_scanner import scan_parallel_sync
            results = scan_parallel_sync(
                stations=stations,
                frequencies_khz=freq_list,
                max_concurrent=3,
                timeout_total=30.0
            )
            if not results:
                return None

            # Fusionner les resultats (premier resultat par frequence gagne)
            merged = {}
            for r in results:
                station_name = r.get('station', '?')
                for freq_khz, metrics in r.get('frequencies', {}).items():
                    if freq_khz not in merged:
                        metrics['station'] = station_name
                        metrics['server_type'] = r.get('server_type', 'unknown')
                        merged[freq_khz] = metrics

            if merged:
                logger.info(
                    f"[FFT] Scan parallele: {len(merged)} frequences depuis "
                    f"{len(results)} station(s)"
                )
            return merged if merged else None

        except Exception as e:
            logger.warning(f"[FFT] Echec scan parallele: {e}")
            return None

    def _fetch_real_fft_sequential(self, stations: list, freq_list: list) -> Optional[dict]:
        """
        Fallback sequentiel : essaie les stations une par une.
        """
        try:
            from .real_scanner import scan_best_station_sync
            result = scan_best_station_sync(
                stations=stations,
                frequencies_khz=freq_list,
                max_stations=6,
                timeout_total=25.0
            )
            if result and result.get('frequencies'):
                logger.info(
                    f"[FFT] Donnees reelles depuis '{result['station']}' "
                    f"({result['server_type']}, {result['n_bins']} bins)"
                )
                return result['frequencies']
            return None
        except Exception as e:
            logger.warning(f"[FFT] Echec scan sequentiel: {e}")
            return None

    # =========================================================================
    # SCAN PRINCIPAL -- zero simulation
    # =========================================================================

    def scan_all_frequencies(self) -> Dict[float, Dict[str, Any]]:
        """
        Analyse toutes les frequences configurees.
        Donnees reelles uniquement. Si aucune station ne repond :
        - Frequences deja vues : etat 'stale' avec derniere donnee connue
        - Frequences jamais vues : etat 'unavailable'
        JAMAIS de donnees simulees.
        """
        self._init_db()

        frequencies = self.get_frequency_list()
        self._cached_frequencies = frequencies
        self._freq_cache_time = datetime.utcnow()

        if not frequencies:
            logger.warning("[FFT] Aucune frequence active en DB")
            return {}

        # Phase 4 : filtrer les frequences interdites
        freq_khz_list = [
            f['khz'] for f in frequencies
            if f['khz'] not in FORBIDDEN_FREQUENCIES_KHZ
        ]

        results = {}

        # Tentative de recuperation reelle (parallele puis sequentiel)
        online_stations = self._get_all_online_stations()

        # Phase 3 : filtrer les websdr_classic (pas de FFT WS)
        fft_stations = [s for s in online_stations if s.get('server_type') != 'websdr_classic']
        real_metrics = None

        if fft_stations:
            # Phase 5 : essayer d'abord le scan parallele
            real_metrics = self._fetch_real_fft_parallel(fft_stations, freq_khz_list)
            # Fallback sequentiel
            if real_metrics is None:
                real_metrics = self._fetch_real_fft_sequential(fft_stations, freq_khz_list)

        if real_metrics is None:
            logger.info("[FFT] Aucune station WebSDR joignable -- mode stale/unavailable")

        # Traitement par frequence -- modele 3 etats
        now_iso = datetime.utcnow().isoformat()
        for freq in frequencies:
            freq_khz = freq['khz']

            # Phase 4 : frequence interdite
            if freq_khz in FORBIDDEN_FREQUENCIES_KHZ:
                results[freq_khz] = {
                    'signal_count': 0,
                    'avg_power_db': None,
                    'max_power_db': None,
                    'activity_level': 'none',
                    'data_state': 'unavailable',
                    'source': 'none',
                    'reason': 'frequence interdite (detresse)',
                    'timestamp': now_iso,
                }
                continue

            if real_metrics and freq_khz in real_metrics:
                # ETAT REAL : donnees live
                analysis_result = real_metrics[freq_khz]
                analysis_result['data_state'] = 'real'
                analysis_result['timestamp'] = now_iso
                # Stocker comme derniere donnee connue
                self.last_known_data[freq_khz] = analysis_result.copy()
            elif freq_khz in self.last_known_data:
                # ETAT STALE : derniere donnee reelle connue
                analysis_result = self.last_known_data[freq_khz].copy()
                analysis_result['data_state'] = 'stale'
                # Calculer l'age
                last_ts = analysis_result.get('timestamp', '')
                try:
                    last_dt = datetime.fromisoformat(last_ts)
                    age_seconds = (datetime.utcnow() - last_dt).total_seconds()
                    analysis_result['stale_age_seconds'] = int(age_seconds)
                except Exception:
                    analysis_result['stale_age_seconds'] = -1
                logger.debug(
                    f"[FFT] station {freq.get('name', freq_khz)}: "
                    f"capture failed, marking stale"
                )
            else:
                # ETAT UNAVAILABLE : aucune donnee jamais captee
                analysis_result = {
                    'signal_count': 0,
                    'avg_power_db': None,
                    'max_power_db': None,
                    'activity_level': 'none',
                    'data_state': 'unavailable',
                    'source': 'none',
                    'timestamp': now_iso,
                }
                logger.debug(
                    f"[FFT] station {freq.get('name', freq_khz)}: "
                    f"no data ever captured, marking unavailable"
                )

            results[freq_khz] = analysis_result
            self._save_fft_result(freq_khz, analysis_result)

        return results

    def _save_fft_result(self, frequency_khz: float, result: Dict[str, Any]):
        """Sauvegarde un resultat FFT dans la base de donnees"""
        try:
            conn = self._get_db_connection()
            cursor = conn.cursor()

            source = result.get('source', 'none')
            data_state = result.get('data_state', 'unavailable')
            notes = result.get('notes', f"state:{data_state}")

            cursor.execute('''
                INSERT INTO sdr_fft_activity
                (frequency_khz, signal_count, avg_power_db, max_power_db,
                 activity_level, source, data_state, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                frequency_khz,
                result.get('signal_count', 0),
                result.get('avg_power_db'),
                result.get('max_power_db'),
                result.get('activity_level', 'unknown'),
                source,
                data_state,
                notes
            ))

            conn.commit()
            conn.close()

        except Exception as e:
            logger.error(f"[FFT] Erreur sauvegarde resultat FFT: {e}")

    def get_current_activity(self) -> Dict[float, Dict[str, Any]]:
        """Retourne l'activite spectrale courante (cache ou DB si vide/perime)"""
        cache_stale = (
            self.last_scan_time is None
            or (datetime.utcnow() - self.last_scan_time).total_seconds() > 120
        )
        if not self.current_activity or cache_stale:
            return self._load_current_activity_from_db()
        return self.current_activity

    def _load_current_activity_from_db(self) -> Dict[float, Dict[str, Any]]:
        """Charge l'activite courante depuis la base de donnees"""
        try:
            conn = self._get_db_connection()
            cursor = conn.cursor()

            cursor.execute('''
                WITH latest_activity AS (
                    SELECT
                        frequency_khz,
                        signal_count,
                        avg_power_db,
                        max_power_db,
                        activity_level,
                        scan_time,
                        COALESCE(source, 'none') as source,
                        COALESCE(data_state, 'unknown') as data_state,
                        ROW_NUMBER() OVER (PARTITION BY frequency_khz ORDER BY scan_time DESC) as rn
                    FROM sdr_fft_activity
                )
                SELECT
                    frequency_khz,
                    signal_count,
                    avg_power_db,
                    max_power_db,
                    activity_level,
                    scan_time,
                    source,
                    data_state
                FROM latest_activity
                WHERE rn = 1
            ''')

            rows = cursor.fetchall()
            conn.close()

            activity = {}
            for row in rows:
                freq_khz = row[0]
                scan_time = row[5]
                source = row[6]
                data_state = row[7]

                # Calculer l'age pour les donnees stale
                stale_age = None
                if data_state == 'real' and scan_time:
                    try:
                        scan_dt = datetime.fromisoformat(scan_time.replace('Z', '+00:00'))
                        age = (datetime.utcnow() - scan_dt.replace(tzinfo=None)).total_seconds()
                        if age > 300:  # >5 min = stale
                            data_state = 'stale'
                            stale_age = int(age)
                    except Exception:
                        pass

                activity[freq_khz] = {
                    'signal_count': row[1],
                    'avg_power_db': row[2],
                    'max_power_db': row[3],
                    'activity_level': row[4],
                    'timestamp': scan_time,
                    'source': source,
                    'data_state': data_state,
                    'stale_age_seconds': stale_age,
                }

            return activity

        except Exception as e:
            logger.error(f"[FFT] Erreur chargement activite DB: {e}")
            return {}

    def get_frequency_list(self) -> List[Dict[str, Any]]:
        """Recupere la liste des frequences configurees (hors frequences interdites)"""
        try:
            conn = self._get_db_connection()
            cursor = conn.cursor()

            cursor.execute('''
                SELECT id, khz, name, category
                FROM sdr_configured_frequencies
                WHERE is_active = 1
                ORDER BY khz
            ''')

            rows = cursor.fetchall()
            conn.close()

            return [
                {'id': row[0], 'khz': row[1], 'name': row[2], 'category': row[3]}
                for row in rows
                if row[1] not in FORBIDDEN_FREQUENCIES_KHZ
            ]

        except Exception as e:
            logger.error(f"[FFT] Erreur recuperation frequences: {e}")
            return []

    def get_activity_heatmap_data(self) -> List[Dict[str, Any]]:
        """Retourne les donnees pour la heatmap de la carte"""
        try:
            conn = self._get_db_connection()
            cursor = conn.cursor()

            cursor.execute('''
                SELECT
                    w.name,
                    w.latitude,
                    w.longitude,
                    w.status,
                    COALESCE(w.server_type, 'unknown') as server_type,
                    CASE
                        WHEN w.status = 'online' AND w.response_time < 1 THEN 'high'
                        WHEN w.status = 'online' AND w.response_time < 3 THEN 'medium'
                        WHEN w.status = 'online' THEN 'low'
                        ELSE 'none'
                    END as activity_level
                FROM websdr_servers w
                WHERE w.latitude IS NOT NULL AND w.longitude IS NOT NULL
            ''')

            rows = cursor.fetchall()
            conn.close()

            return [
                {
                    'name': row[0],
                    'lat': float(row[1]),
                    'lon': float(row[2]),
                    'status': row[3],
                    'server_type': row[4],
                    'activity_level': row[5]
                }
                for row in rows
            ]

        except Exception as e:
            logger.error(f"[FFT] Erreur heatmap: {e}")
            return []

    def get_servers_for_map(self) -> List[Dict[str, Any]]:
        """Retourne les donnees des serveurs pour la cartographie"""
        try:
            conn = self._get_db_connection()
            cursor = conn.cursor()

            cursor.execute('''
                SELECT
                    name, url, location, country, latitude, longitude,
                    status, last_seen, response_time,
                    COALESCE(server_type, 'unknown') as server_type
                FROM websdr_servers
                WHERE latitude IS NOT NULL AND longitude IS NOT NULL
            ''')

            rows = cursor.fetchall()
            conn.close()

            return [
                {
                    'name': row[0],
                    'url': row[1],
                    'location': row[2],
                    'country': row[3],
                    'latitude': float(row[4]),
                    'longitude': float(row[5]),
                    'status': row[6],
                    'last_check': row[7],
                    'response_time': float(row[8]) if row[8] else None,
                    'server_type': row[9]
                }
                for row in rows
            ]

        except Exception as e:
            logger.error(f"[FFT] Erreur serveurs pour carte: {e}")
            return []

    def get_server_detail(self, server_id: int) -> Optional[Dict[str, Any]]:
        """Retourne les details d'un serveur specifique"""
        try:
            conn = self._get_db_connection()
            cursor = conn.cursor()

            cursor.execute('''
                SELECT
                    id, name, url, location, country, latitude, longitude,
                    status, last_seen, response_time, freq_range,
                    COALESCE(server_type, 'unknown') as server_type
                FROM websdr_servers
                WHERE id = ?
            ''', (server_id,))

            row = cursor.fetchone()
            conn.close()

            if row:
                return {
                    'id': row[0],
                    'name': row[1],
                    'url': row[2],
                    'location': row[3],
                    'country': row[4],
                    'latitude': float(row[5]),
                    'longitude': float(row[6]),
                    'status': row[7],
                    'last_check': row[8],
                    'response_time': float(row[9]) if row[9] else None,
                    'freq_range': row[10],
                    'server_type': row[11]
                }

            return None

        except Exception as e:
            logger.error(f"[FFT] Erreur detail serveur: {e}")
            return None

    def get_network_health_summary(self) -> Dict[str, Any]:
        """Retourne un resume de la sante du reseau"""
        try:
            conn = self._get_db_connection()
            cursor = conn.cursor()

            cursor.execute('''
                SELECT
                    COUNT(*) as total,
                    SUM(CASE WHEN status = 'online' THEN 1 ELSE 0 END) as online,
                    SUM(CASE WHEN status = 'offline' THEN 1 ELSE 0 END) as offline,
                    AVG(CASE WHEN status = 'online' THEN response_time ELSE NULL END) as avg_latency
                FROM websdr_servers
            ''')

            row = cursor.fetchone()
            conn.close()

            if row:
                total, online, offline, avg_latency = row
                return {
                    'total_servers': total,
                    'online': online,
                    'offline': offline,
                    'availability_rate': online / total if total > 0 else 0,
                    'avg_latency_seconds': float(avg_latency) if avg_latency else None
                }

            return {
                'total_servers': 0,
                'online': 0,
                'offline': 0,
                'availability_rate': 0,
                'avg_latency_seconds': None
            }

        except Exception as e:
            logger.error(f"[FFT] Erreur sante reseau: {e}")
            return {'error': str(e)}

    def get_monitoring_status(self) -> Dict[str, Any]:
        """Retourne le statut du monitoring"""
        return {
            'active': self.monitoring_active,
            'interval_seconds': self.monitoring_interval,
            'last_scan': self.last_scan_time.isoformat() if self.last_scan_time else None,
            'frequencies_monitored': len(self.current_activity),
            'thread_active': self.monitoring_thread.is_alive() if self.monitoring_thread else False,
            'mode': 'real_only',
        }

    def get_configured_servers(self) -> List[Dict[str, Any]]:
        """Retourne la liste des serveurs configures"""
        try:
            conn = self._get_db_connection()
            cursor = conn.cursor()

            cursor.execute('''
                SELECT id, name, url, location, country, status, last_seen,
                       response_time, COALESCE(server_type, 'unknown') as server_type
                FROM websdr_servers
                ORDER BY status DESC, name
            ''')

            rows = cursor.fetchall()
            conn.close()

            return [{
                'id': row[0],
                'name': row[1],
                'url': row[2],
                'location': row[3],
                'country': row[4],
                'status': row[5] or 'unknown',
                'is_active': row[5] in ('online', 'up'),
                'last_seen': row[6],
                'response_time': float(row[7]) if row[7] else None,
                'server_type': row[8]
            } for row in rows]

        except Exception as e:
            logger.error(f"[FFT] Erreur serveurs configures: {e}")
            return []

    def get_frequency_history(self, freq_khz: float, hours: int = 24) -> list:
        """Retourne l'historique des scans pour une frequence donnee."""
        try:
            conn = self._get_db_connection()
            cursor = conn.cursor()
            cursor.execute('''
                SELECT scan_time, signal_count, avg_power_db, max_power_db,
                       activity_level,
                       COALESCE(source, 'none') as source,
                       COALESCE(data_state, 'unknown') as data_state
                FROM sdr_fft_activity
                WHERE frequency_khz = ?
                  AND scan_time >= datetime('now', ? || ' hours')
                ORDER BY scan_time ASC
            ''', (freq_khz, f'-{hours}'))
            rows = cursor.fetchall()
            conn.close()
            return [
                {
                    'scan_time': r[0],
                    'signal_count': r[1],
                    'avg_power_db': r[2],
                    'max_power_db': r[3],
                    'activity_level': r[4],
                    'source': r[5],
                    'data_state': r[6],
                }
                for r in rows
            ]
        except Exception as e:
            logger.error(f"[FFT] Erreur get_frequency_history: {e}")
            return []

    def get_daily_emission_counts(self, days: int = 7) -> dict:
        """
        Retourne le nombre d'emissions agrege par heure pour chaque frequence.
        """
        try:
            conn = self._get_db_connection()
            cursor = conn.cursor()
            cursor.execute('''
                SELECT
                    frequency_khz,
                    strftime('%Y-%m-%dT%H:00', scan_time) as hour,
                    SUM(signal_count) as total_signals,
                    COUNT(*) as scan_count,
                    MAX(CASE WHEN source='real' THEN 1 ELSE 0 END) as has_real,
                    MAX(CASE WHEN data_state='real' THEN 1 ELSE 0 END) as has_live
                FROM sdr_fft_activity
                WHERE scan_time >= datetime('now', ? || ' days')
                GROUP BY frequency_khz, hour
                ORDER BY frequency_khz, hour ASC
            ''', (f'-{days}',))
            rows = cursor.fetchall()
            conn.close()

            result: dict = {}
            for r in rows:
                fk = r[0]
                if fk not in result:
                    result[fk] = []
                result[fk].append({
                    'hour': r[1],
                    'signal_count': r[2] or 0,
                    'scan_count': r[3],
                    'source': 'real' if r[4] else 'none',
                    'data_state': 'real' if r[5] else 'stale',
                })
            return result
        except Exception as e:
            logger.error(f"[FFT] Erreur get_daily_emission_counts: {e}")
            return {}

    def detect_and_update_server_types(self):
        """
        Phase 3 : detecte le type de chaque serveur online via header HTTP
        et met a jour la colonne server_type dans la DB.
        """
        try:
            from .real_scanner import detect_server_type_sync
            conn = self._get_db_connection()
            c = conn.cursor()
            c.execute("SELECT id, url FROM websdr_servers WHERE status = 'online'")
            rows = c.fetchall()

            updated = 0
            for row in rows:
                server_id, url = row
                try:
                    parsed = urlparse(url)
                    host = parsed.hostname
                    port = parsed.port or 80
                    stype = detect_server_type_sync(host, port, timeout=5.0)
                    c.execute("UPDATE websdr_servers SET server_type = ? WHERE id = ?",
                              (stype, server_id))
                    updated += 1
                    logger.debug(f"[FFT] Serveur {url} -> type={stype}")
                except Exception as e:
                    logger.debug(f"[FFT] Detection type echouee pour {url}: {e}")

            conn.commit()
            conn.close()
            logger.info(f"[FFT] Types de serveur mis a jour: {updated}/{len(rows)}")

        except Exception as e:
            logger.error(f"[FFT] Erreur detect_and_update_server_types: {e}")


def get_fft_activity_service(db_manager: Optional[Any] = None) -> Optional[FFTActivityService]:
    """
    Factory function pour obtenir une instance du service FFT
    """
    try:
        return FFTActivityService(db_manager)
    except Exception as e:
        logger.error(f"[FFT] Erreur creation FFTActivityService: {e}")
        return None
