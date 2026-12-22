"""
RealFFTScanner - Scanner multi-protocoles pour WebSDR publics

Objectif : compter le nombre reel d'emissions sur chaque frequence configuree,
en se connectant aux WebSDR publics qui exposent leurs donnees de spectre.

Protocoles supportes :
  - KiwiSDR WebSocket (/kiwi/{ts}/W/F) -- bins spectraux binaires
  - OpenWebRX WebSocket (/ws/)          -- frames binaires type 1
  - HTTP header detection               -- classification serveur

Aucun dongle SDR requis. Le scanner exploite les interfaces frontend des
WebSDR publics accessibles en reseau.
"""

import asyncio
import logging
import time
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Optional, List, Dict, Any, Tuple
from urllib.parse import urlparse

import numpy as np

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Detection type serveur par header HTTP (Phase 3)
# ---------------------------------------------------------------------------

async def detect_server_type_async(host: str, port: int = 8073,
                                   timeout: float = 5.0) -> str:
    """
    Detecte le type de serveur SDR via le header HTTP `Server:`.

    Retourne:
      - 'kiwisdr'         : KiwiSDR (FFT via WS waterfall)
      - 'openwebrx'       : OpenWebRX (FFT via WS)
      - 'websdr_classic'  : WebSDR classique (pas de FFT WS)
      - 'unknown'         : type inconnu
    """
    try:
        import aiohttp
        url = f"http://{host}:{port}/"
        async with aiohttp.ClientSession() as session:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=timeout),
                                   allow_redirects=False) as resp:
                server_header = (resp.headers.get('Server', '') or '').lower()
                body_start = ''
                try:
                    body_start = (await resp.text())[:2000].lower()
                except Exception:
                    pass

                if 'kiwisdr' in server_header or 'kiwi' in server_header:
                    return 'kiwisdr'
                if 'openwebrx' in server_header or 'openwebrx' in body_start:
                    return 'openwebrx'
                if 'websdr' in server_header or 'websdr' in body_start:
                    return 'websdr_classic'
                # Fallback : page KiwiSDR contient souvent "KiwiSDR" dans le body
                if 'kiwisdr' in body_start or 'kiwi_js' in body_start:
                    return 'kiwisdr'

                return 'unknown'
    except ImportError:
        # aiohttp pas installe, fallback sur heuristique URL
        return _detect_server_type_by_url(f"http://{host}:{port}/")
    except Exception as e:
        logger.debug(f"[ServerDetect] {host}:{port} HTTP detect failed: {e}")
        return _detect_server_type_by_url(f"http://{host}:{port}/")


def detect_server_type_sync(host: str, port: int = 8073,
                            timeout: float = 5.0) -> str:
    """Version synchrone de detect_server_type_async."""
    try:
        import requests
        url = f"http://{host}:{port}/"
        resp = requests.get(url, timeout=timeout, allow_redirects=False)
        server_header = (resp.headers.get('Server', '') or '').lower()
        body_start = resp.text[:2000].lower()

        if 'kiwisdr' in server_header or 'kiwi' in server_header:
            return 'kiwisdr'
        if 'openwebrx' in server_header or 'openwebrx' in body_start:
            return 'openwebrx'
        if 'websdr' in server_header or 'websdr' in body_start:
            return 'websdr_classic'
        if 'kiwisdr' in body_start or 'kiwi_js' in body_start:
            return 'kiwisdr'

        return 'unknown'
    except Exception as e:
        logger.debug(f"[ServerDetect] {host}:{port} sync detect failed: {e}")
        return _detect_server_type_by_url(f"http://{host}:{port}/")


def _detect_server_type_by_url(url: str) -> str:
    """Heuristique de dernier recours basee sur l'URL (obsolete, Phase 3 backup)."""
    u = url.lower()
    if 'kiwisdr.com' in u or 'rx-888.com' in u:
        return 'kiwisdr'
    parsed = urlparse(u)
    port = parsed.port or 80
    if port == 8073:
        return 'kiwisdr'
    if port in (8074, 8075, 8076, 8077, 8078, 8079, 8080, 8081,
                8900, 8901, 8902, 9000, 9001, 9002):
        return 'openwebrx'
    return 'unknown'


# ---------------------------------------------------------------------------
# Utilitaires communs
# ---------------------------------------------------------------------------

def _count_emissions(spectrum_db: np.ndarray,
                     noise_percentile: int = 30,
                     threshold_db: float = 8.0) -> int:
    """
    Compte les emissions detectees dans un vecteur de niveaux en dB.

    Une emission = un pic local dont la hauteur depasse le plancher de
    bruit estime (percentile bas du spectre) d'au moins `threshold_db`.
    """
    if len(spectrum_db) < 4:
        return 0

    noise_floor = float(np.percentile(spectrum_db, noise_percentile))
    threshold = noise_floor + threshold_db

    count = 0
    for i in range(1, len(spectrum_db) - 1):
        if (spectrum_db[i] > threshold
                and spectrum_db[i] >= spectrum_db[i - 1]
                and spectrum_db[i] >= spectrum_db[i + 1]):
            count += 1
    return count


def _extract_freq_window(spectrum_db: np.ndarray,
                         freq_khz: float,
                         total_bw_khz: float = 30000.0,
                         window_pct: float = 0.015) -> np.ndarray:
    """
    Extrait la fenetre spectrale autour d'une frequence cible.

    `total_bw_khz` = bande totale couverte par le spectre (defaut 30 MHz pour
    un KiwiSDR qui couvre 0-30 MHz ou similaire).
    `window_pct`   = +/- fraction de la bande totale autour de la frequence.
    """
    n = len(spectrum_db)
    bin_idx = int((freq_khz / total_bw_khz) * n)
    half_w = max(2, int(n * window_pct))
    start = max(0, bin_idx - half_w)
    end = min(n, bin_idx + half_w)
    return spectrum_db[start:end]


def _activity_level(signal_count: int, avg_power_db: float) -> str:
    """Retourne un label d'activite base sur le comptage et la puissance."""
    if signal_count == 0:
        return 'none'
    if signal_count <= 2:
        return 'low'
    if signal_count <= 6:
        return 'medium'
    if signal_count <= 12:
        return 'high'
    return 'very_high'


# ---------------------------------------------------------------------------
# Scanner KiwiSDR (protocol WebSocket waterfall) -- Phase 1 corrections
# ---------------------------------------------------------------------------

class KiwiSDRScanner:
    """
    Recupere les donnees waterfall FFT d'une station KiwiSDR.

    Protocole corrige (cf. kiwiclient open-source) :
      ws://host:port/kiwi/{timestamp}/W/F
      1. Client -> "SET auth t=kiwi p=#"          (auth avec p=#, PAS p=)
      2. Client -> "SET wf_comp=0"                 (pas de compression)
      3. Client -> "SET wf_speed=1"                (vitesse waterfall)
      4. Client -> "SET zoom=0 start=0"            (vue full-band)
      5. Client -> "SET maxdb=-20 mindb=-130"      (echelle dB)
      6. Client -> "SET keepalive"
      Serveur -> frames binaires : 4 bytes header + uint8[] niveaux
                  header[0] = 'W' (0x57) pour waterfall
    """

    # Plage dB utilisee dans la negociation avec le serveur
    MIN_DB = -130.0
    MAX_DB = -20.0

    # Timeouts Phase 1 : 8s connect + 12s read
    CONNECT_TIMEOUT = 8.0
    READ_TIMEOUT = 12.0

    async def get_spectrum(self, url: str,
                           timeout: float = 12.0) -> Optional[np.ndarray]:
        """
        Tente de recuperer un snapshot du spectre complet depuis ce KiwiSDR.
        Retourne un np.ndarray de niveaux en dB (float32), ou None si echec.
        """
        try:
            import websockets
        except ImportError:
            logger.debug("[KiwiSDR] websockets non installe")
            return None

        parsed = urlparse(url)
        host = parsed.hostname
        port = parsed.port or 8073
        ts = int(time.time() * 1000)
        ws_url = f"ws://{host}:{port}/kiwi/{ts}/W/F"

        try:
            connect_kw = {
                'open_timeout': self.CONNECT_TIMEOUT,
                'close_timeout': 3,
                'ping_interval': None,
            }
            async with websockets.connect(ws_url, **connect_kw) as ws:
                logger.info(f"[KiwiSDR:{host}] connected")

                # Handshake KiwiSDR -- ordre corrige Phase 1
                await ws.send("SET auth t=kiwi p=#")
                await ws.send("SET wf_comp=0")
                await ws.send("SET wf_speed=1")
                await ws.send("SET zoom=0 start=0")
                await ws.send(f"SET maxdb={int(self.MAX_DB)} mindb={int(self.MIN_DB)}")
                await ws.send("SET keepalive")

                logger.debug(f"[KiwiSDR:{host}] auth OK, waiting for frames")

                # Attendre des frames de donnees (max `timeout` secondes)
                deadline = time.monotonic() + timeout
                while time.monotonic() < deadline:
                    remaining = deadline - time.monotonic()
                    try:
                        raw = await asyncio.wait_for(
                            ws.recv(),
                            timeout=min(4.0, remaining)
                        )
                    except asyncio.TimeoutError:
                        break

                    if isinstance(raw, bytes) and len(raw) > 8:
                        parsed_spectrum = self._parse_frame(raw)
                        if parsed_spectrum is not None:
                            logger.info(
                                f"[KiwiSDR:{host}] frame received "
                                f"({len(parsed_spectrum)} bins)"
                            )
                            return parsed_spectrum
                    # Les frames texte (JSON de controle) sont ignorees

                logger.debug(f"[KiwiSDR:{host}] no valid waterfall frame received")

        except Exception as e:
            logger.warning(f"[KiwiSDR:{host}:{port}] error: {e}")

        return None

    def _parse_frame(self, data: bytes) -> Optional[np.ndarray]:
        """
        Parse une frame binaire waterfall KiwiSDR.

        Format :
          Byte 0     : type ('W' = 0x57 = waterfall)
          Bytes 1-3  : flags/sequence (ignores)
          Bytes 4..  : uint8[], niveaux spectraux (0=min, 255=max)
        """
        if len(data) < 8:
            return None

        # Premier byte : type -- accept 'W' (0x57), 'S', or 0x01
        frame_type = data[0]
        if isinstance(frame_type, int):
            if frame_type not in (0x57, 0x53, 0x01):
                return None
        else:
            if data[0:1] not in (b'W', b'S', b'\x01'):
                return None

        payload = data[4:]  # Sauter le header 4 bytes
        if len(payload) < 64:
            return None

        # Convertir uint8 -> dB
        raw = np.frombuffer(payload, dtype=np.uint8).astype(np.float32)
        spectrum_db = (raw / 255.0) * (self.MAX_DB - self.MIN_DB) + self.MIN_DB
        return spectrum_db


# ---------------------------------------------------------------------------
# Scanner OpenWebRX (protocol WebSocket binaire)
# ---------------------------------------------------------------------------

class OpenWebRXScanner:
    """
    Recupere les donnees FFT d'une station OpenWebRX.

    Protocole OpenWebRX (open-source) :
      ws://host:port/ws/
      Serveur -> JSON {"type":"config","value":{...}}
      Client  -> JSON {"type":"dspcontrol","action":"start","params":{...}}
      Serveur -> frames binaires :
                  Byte 0 = type (1=FFT, 2=audio, 3=tune, 4=capabilities)
                  Pour type 1 (FFT) : bytes 1.. = uint8[] niveaux spectraux
    """

    FRAME_TYPE_FFT = 1

    async def get_spectrum(self, url: str,
                           timeout: float = 12.0) -> Optional[np.ndarray]:
        """
        Tente de recuperer un snapshot FFT depuis un serveur OpenWebRX.
        Retourne un np.ndarray de niveaux en dB (float32), ou None si echec.
        """
        try:
            import websockets
        except ImportError:
            return None

        parsed = urlparse(url)
        host = parsed.hostname
        port = parsed.port or 8901
        scheme = 'wss' if parsed.scheme == 'https' else 'ws'
        ws_url = f"{scheme}://{host}:{port}/ws/"

        try:
            connect_kw = {
                'open_timeout': 8,
                'close_timeout': 3,
                'ping_interval': None,
                'additional_headers': {
                    'Origin': f"http://{host}:{port}",
                    'User-Agent': 'Mozilla/5.0 GeopOL-SDR-Monitor/1.0'
                }
            }
            async with websockets.connect(ws_url, **connect_kw) as ws:
                logger.info(f"[OpenWebRX:{host}] connected")

                # Attendre la config du serveur
                config_received = False
                deadline = time.monotonic() + 5.0
                while time.monotonic() < deadline and not config_received:
                    try:
                        msg = await asyncio.wait_for(ws.recv(), timeout=2.0)
                    except asyncio.TimeoutError:
                        break
                    if isinstance(msg, str):
                        try:
                            d = json.loads(msg)
                            if d.get('type') in ('config', 'receiver_details',
                                                  'secondary_demod_timeout', 'sdr_ready'):
                                config_received = True
                        except json.JSONDecodeError:
                            pass

                # Envoyer la commande de demarrage DSP
                start_cmd = json.dumps({
                    "type": "dspcontrol",
                    "action": "start",
                    "params": {
                        "output_rate": 12000,
                        "hd_output_rate": 48000,
                        "offset_freq": 0,
                        "bb_power": True,
                        "squelch_level": -150,
                        "squelch_enabled": False
                    }
                })
                await ws.send(start_cmd)

                # Collecter les frames FFT
                deadline = time.monotonic() + timeout
                while time.monotonic() < deadline:
                    remaining = deadline - time.monotonic()
                    try:
                        msg = await asyncio.wait_for(ws.recv(), timeout=min(4.0, remaining))
                    except asyncio.TimeoutError:
                        break

                    if isinstance(msg, bytes) and len(msg) > 8:
                        parsed_spectrum = self._parse_frame(msg)
                        if parsed_spectrum is not None:
                            logger.info(
                                f"[OpenWebRX:{host}] frame received "
                                f"({len(parsed_spectrum)} bins)"
                            )
                            return parsed_spectrum

                logger.debug(f"[OpenWebRX:{host}] no valid FFT frame received")

        except Exception as e:
            logger.warning(f"[OpenWebRX:{host}:{port}] error: {e}")

        return None

    def _parse_frame(self, data: bytes) -> Optional[np.ndarray]:
        """
        Parse une frame binaire OpenWebRX.

        Format :
          Byte 0 = type (1 = FFT data)
          Pour FFT : bytes 1.. = uint8[] niveaux (0=plancher, 255=max)
        """
        if len(data) < 8:
            return None

        frame_type = data[0]
        if frame_type != self.FRAME_TYPE_FFT:
            return None

        payload = data[1:]
        if len(payload) < 64:
            return None

        raw = np.frombuffer(payload, dtype=np.uint8).astype(np.float32)
        # OpenWebRX : 0 = -80 dB, 255 = 0 dB (environ)
        spectrum_db = (raw / 255.0) * 80.0 - 80.0
        return spectrum_db


# ---------------------------------------------------------------------------
# Orchestrateur principal
# ---------------------------------------------------------------------------

class RealFFTScanner:
    """
    Scanner orchestrateur : choisit KiwiSDR ou OpenWebRX selon le type serveur
    detecte (header HTTP ou heuristique), et retourne les metriques par frequence.
    Quarantaine persistee en Redis (survit aux restarts worker/SIGKILL).
    """

    def __init__(self):
        self._kiwi = KiwiSDRScanner()
        self._owrx = OpenWebRXScanner()
        # Quarantaine memoire (fallback si Redis down)
        self._quarantine: Dict[str, Tuple[int, float]] = {}

    def _redis(self):
        """Connexion Redis optionnelle pour quarantaine persistante."""
        try:
            from Flask.utils.redis_cache import redis_conn
            return redis_conn()
        except Exception:
            return None

    def is_quarantined(self, url: str) -> bool:
        """Verifie si une station est en quarantaine (Redis puis memoire)."""
        r = self._redis()
        if r:
            try:
                key = f"sdr:quarantine:{url}"
                data = r.get(key)
                if data:
                    return True
                return False
            except Exception:
                pass
        # Fallback memoire
        q = self._quarantine.get(url)
        if q is None:
            return False
        fail_count, until = q
        if time.monotonic() > until:
            del self._quarantine[url]
            return False
        return True

    def get_quarantine_fail_count(self, url: str) -> int:
        """Retourne le nombre d'echecs consecutifs d'une station."""
        r = self._redis()
        if r:
            try:
                data = r.get(f"sdr:quarantine:{url}")
                if data:
                    import json as _json
                    return _json.loads(data).get('fail_count', 0)
            except Exception:
                pass
        q = self._quarantine.get(url)
        return q[0] if q else 0

    def record_failure(self, url: str):
        """Enregistre un echec. 3 echecs -> quarantaine progressive persistee en Redis."""
        fail_count = self.get_quarantine_fail_count(url) + 1
        if fail_count >= 3:
            # Backoff : 3 echecs=100min, 6=200min, 9=300min, cap 24h
            backoff_minutes = min(100 * (fail_count // 3), 1440)
            r = self._redis()
            if r:
                try:
                    import json as _json
                    r.setex(
                        f"sdr:quarantine:{url}",
                        int(backoff_minutes * 60),
                        _json.dumps({'fail_count': fail_count, 'backoff_min': backoff_minutes})
                    )
                except Exception:
                    pass
            # Fallback memoire
            until = time.monotonic() + backoff_minutes * 60
            self._quarantine[url] = (fail_count, until)
            logger.warning(f"[RealScanner] Station {url} quarantaine {backoff_minutes}min ({fail_count} echecs)")
            # >= 9 echecs : marquer stale en DB pour le recheck quotidien
            if fail_count >= 9:
                self._mark_station_stale(url)
        else:
            # Pas encore en quarantaine, juste compter
            r = self._redis()
            if r:
                try:
                    import json as _json
                    r.setex(
                        f"sdr:quarantine:{url}",
                        600,  # TTL 10min pour compteur pre-quarantaine
                        _json.dumps({'fail_count': fail_count, 'backoff_min': 0})
                    )
                except Exception:
                    pass
            self._quarantine[url] = (fail_count, 0)

    def record_success(self, url: str):
        """Reset le compteur d'echecs pour une station."""
        r = self._redis()
        if r:
            try:
                r.delete(f"sdr:quarantine:{url}")
            except Exception:
                pass
        if url in self._quarantine:
            del self._quarantine[url]

    def _mark_station_stale(self, url: str):
        """Marque une station comme stale en DB apres trop d'echecs.
        Elle sera re-testee par la tache quotidienne sdr_daily_station_recheck."""
        try:
            from Flask.tasks.sdr_tasks import _get_conn
            conn = _get_conn()
            if conn:
                try:
                    conn.execute(
                        "UPDATE websdr_servers SET status='stale' WHERE url=?",
                        (url,)
                    )
                    conn.commit()
                    logger.info(f"[RealScanner] Station {url} marquee stale (>9 echecs)")
                finally:
                    conn.close()
        except Exception as e:
            logger.debug(f"[RealScanner] mark_station_stale error: {e}")

    async def scan_station(self, station: dict,
                           frequencies_khz: List[float],
                           timeout: float = 12.0,
                           server_type: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """
        Scanne une station et retourne les metriques pour chaque frequence.

        Args:
            station         : dict {'name': str, 'url': str}
            frequencies_khz : liste de frequences en kHz a analyser
            timeout         : delai max en secondes
            server_type     : type force (sinon detection par heuristique URL)

        Returns:
            Dict avec metriques par frequence ou None si inaccessible.
        """
        url = station.get('url', '')

        # Verifier quarantaine
        if self.is_quarantined(url):
            logger.debug(f"[RealScanner] {url} en quarantaine, skip")
            return None

        if server_type is None:
            server_type = _detect_server_type_by_url(url)

        # Phase 3 : ne tenter la FFT que sur kiwisdr et openwebrx
        if server_type == 'websdr_classic':
            logger.debug(f"[RealScanner] {url} est websdr_classic, pas de FFT WS")
            return None
        if server_type == 'unknown':
            # Tenter quand meme en KiwiSDR par defaut
            server_type = 'kiwisdr'

        try:
            if server_type == 'kiwisdr':
                spectrum_db = await self._kiwi.get_spectrum(url, timeout=timeout)
                bw_khz = 30_000.0  # KiwiSDR couvre 0-30 MHz
            else:
                spectrum_db = await self._owrx.get_spectrum(url, timeout=timeout)
                bw_khz = 2_000.0  # OpenWebRX : ~2 MHz

            if spectrum_db is None or len(spectrum_db) < 64:
                self.record_failure(url)
                return None

            self.record_success(url)

            # Phase 5A-3 : noise floor global = percentile 10 du spectre complet
            noise_floor_db = float(np.percentile(spectrum_db, 10))

            results = {}
            for freq_khz in frequencies_khz:
                # Phase 4 : validation plage
                if server_type == 'kiwisdr' and freq_khz > bw_khz:
                    continue  # Hors plage
                window = _extract_freq_window(spectrum_db, freq_khz, bw_khz)
                if len(window) < 2:
                    continue

                sig_count = _count_emissions(window)
                avg_db = float(np.mean(window))
                max_db = float(np.max(window))
                snr_db = round(max_db - noise_floor_db, 2)

                results[freq_khz] = {
                    'signal_count': sig_count,
                    'avg_power_db': round(avg_db, 2),
                    'max_power_db': round(max_db, 2),
                    'noise_floor_db': round(noise_floor_db, 2),
                    'snr_db': snr_db,
                    'activity_level': _activity_level(sig_count, avg_db),
                    'source': 'real',
                }

            return {
                'station': station.get('name', '?'),
                'url': url,
                'server_type': server_type,
                'bw_khz': bw_khz,
                'n_bins': len(spectrum_db),
                'noise_floor_db': round(noise_floor_db, 2),
                'scan_ts': time.time(),
                'frequencies': results,
            }

        except Exception as e:
            logger.info(f"[RealScanner] Erreur scan {url}: {type(e).__name__}: {e}")
            self.record_failure(url)
            return None

    async def scan_best_station(self, stations: List[dict],
                                frequencies_khz: List[float],
                                max_stations: int = 5,
                                timeout_each: float = 12.0) -> Optional[Dict[str, Any]]:
        """
        Essaie les `max_stations` premieres stations et retourne des qu'une repond.
        Les stations sont supposees triees par temps de reponse croissant.
        """
        for station in stations[:max_stations]:
            result = await self.scan_station(station, frequencies_khz, timeout_each)
            if result and result.get('frequencies'):
                logger.info(
                    f"[RealScanner] Scan reel OK via '{result['station']}' "
                    f"({result['server_type']}, {result['n_bins']} bins, "
                    f"bw={result['bw_khz']} kHz)"
                )
                return result

        return None

    async def scan_stations_parallel(self, stations: List[dict],
                                     frequencies_khz: List[float],
                                     max_concurrent: int = 3,
                                     timeout_each: float = 15.0) -> List[Dict[str, Any]]:
        """
        Phase 5 : scan parallele avec semaphore.

        Scanne plusieurs stations simultanement (max `max_concurrent`).
        Retourne la liste de tous les resultats non-None.
        """
        sem = asyncio.Semaphore(max_concurrent)
        results = []

        async def _scan_one(station):
            async with sem:
                try:
                    r = await asyncio.wait_for(
                        self.scan_station(station, frequencies_khz, timeout_each),
                        timeout=timeout_each
                    )
                    if r and r.get('frequencies'):
                        results.append(r)
                except asyncio.TimeoutError:
                    url = station.get('url', '?')
                    logger.warning(f"[RealScanner] Timeout scan parallele {url}")
                    self.record_failure(url)
                except Exception as e:
                    url2 = station.get('url', '?')
                    logger.info(f"[RealScanner] Erreur scan {url2}: {type(e).__name__}: {e}")

        # Filtrer les stations en quarantaine — essayer toutes (sémaphore limite la concurrence)
        active_stations = [s for s in stations if not self.is_quarantined(s.get('url', ''))]
        n_quarantined = len(stations) - len(active_stations)
        if n_quarantined > 0:
            logger.info(f"[RealScanner] {len(active_stations)}/{len(stations)} stations actives ({n_quarantined} en quarantaine)")

        tasks = [_scan_one(s) for s in active_stations]
        await asyncio.gather(*tasks, return_exceptions=True)

        return results


# ---------------------------------------------------------------------------
# API synchrone (pour usage depuis FFTActivityService)
# ---------------------------------------------------------------------------

# Instance globale pour conserver l'etat de quarantaine entre les scans
_global_scanner: Optional[RealFFTScanner] = None


def _get_scanner() -> RealFFTScanner:
    global _global_scanner
    if _global_scanner is None:
        _global_scanner = RealFFTScanner()
    return _global_scanner


def scan_best_station_sync(stations: List[dict],
                           frequencies_khz: List[float],
                           max_stations: int = 5,
                           timeout_total: float = 25.0) -> Optional[Dict[str, Any]]:
    """
    Wrapper synchrone pour `RealFFTScanner.scan_best_station`.
    Cree une nouvelle event loop, lance le scan, retourne le resultat.
    """
    scanner = _get_scanner()
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        result = loop.run_until_complete(
            asyncio.wait_for(
                scanner.scan_best_station(stations, frequencies_khz,
                                          max_stations=max_stations,
                                          timeout_each=min(12.0, timeout_total / max(1, max_stations))),
                timeout=timeout_total
            )
        )
        return result
    except (asyncio.TimeoutError, Exception) as e:
        logger.debug(f"[RealScanner] scan_best_station_sync echoue: {e}")
        return None
    finally:
        loop.close()
        asyncio.set_event_loop(None)


def scan_parallel_sync(stations: List[dict],
                       frequencies_khz: List[float],
                       max_concurrent: int = 3,
                       timeout_total: float = 30.0) -> List[Dict[str, Any]]:
    """
    Phase 5 : wrapper synchrone pour scan parallele.
    Retourne la liste de tous les resultats reussis.
    """
    scanner = _get_scanner()
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        results = loop.run_until_complete(
            asyncio.wait_for(
                scanner.scan_stations_parallel(stations, frequencies_khz,
                                               max_concurrent=max_concurrent),
                timeout=timeout_total
            )
        )
        return results or []
    except (asyncio.TimeoutError, Exception) as e:
        logger.debug(f"[RealScanner] scan_parallel_sync echoue: {e}")
        return []
    finally:
        loop.close()
        asyncio.set_event_loop(None)
