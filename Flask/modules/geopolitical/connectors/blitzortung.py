"""
Connecteur Blitzortung — Données foudre temps réel via WebSocket

Reçoit les frappes foudre via WebSocket persistant (wss://ws1.blitzortung.org/),
les stocke dans un deque circulaire, et expose une interface synchrone pour
les routes/GeoJSON.

Architecture:
    Thread WebSocket daemon (background)
        → deque circulaire (10 000 frappes max)
            → interface synchrone fetch_strikes()
"""

import json
import logging
import threading
import time
from collections import deque
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional, Tuple

try:
    import websockets
    WEBSOCKETS_AVAILABLE = True
except ImportError:
    WEBSOCKETS_AVAILABLE = False

from Flask.modules.core.shared.connectors import ConnectorBase

logger = logging.getLogger(__name__)


def _lzw_decode(compressed: str) -> str:
    """Décode les messages LZW Blitzortung (port de lbr.js decode())"""
    if not compressed:
        return ''
    d = list(compressed)
    dictionary = {}
    c = d[0]
    f = c
    result = [c]
    h = 256
    o = h
    for i in range(1, len(d)):
        a = ord(d[i])
        if a < h:
            entry = d[i]
        elif a in dictionary:
            entry = dictionary[a]
        else:
            entry = f + c
        result.append(entry)
        c = entry[0]
        dictionary[o] = f + c
        o += 1
        f = entry
    return ''.join(result)


# ============================================================================
# DATACLASS : LightningStrike
# ============================================================================

@dataclass
class LightningStrike:
    """Représente une frappe de foudre (ou événement EM) détectée par un capteur Blitzortung"""
    id: str
    latitude: float
    longitude: float
    time: datetime
    polarity: int          # +1 ou -1 (polarité de l'impulsion)
    signal_strength: int   # Force du signal en microcoulombs (mcg)
    region: str            # Nom de la station/région
    station_count: int = 0 # Nombre de stations ayant détecté cette frappe
    deviation: float = 0.0 # Écart de position entre stations (qualité de localisation)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d['time'] = self.time.isoformat() if self.time else None
        d['age_minutes'] = self.get_age_minutes()
        return d

    def get_age_minutes(self) -> float:
        """Retourne l'âge de la frappe en minutes"""
        if self.time is None:
            return 999999.0
        delta = datetime.utcnow() - self.time
        return delta.total_seconds() / 60.0

    def get_age_category(self) -> str:
        """Catégorie d'âge pour la visualisation carte"""
        age = self.get_age_minutes()
        if age < 30:
            return 'recent'
        elif age < 120:
            return 'medium'
        else:
            return 'old'

    def get_signal_category(self) -> str:
        """Catégorie de force de signal"""
        if self.signal_strength > 500:
            return 'strong'
        elif self.signal_strength > 100:
            return 'moderate'
        else:
            return 'weak'


# ============================================================================
# CONNECTEUR : BlitzortungConnector
# ============================================================================

class BlitzortungConnector(ConnectorBase):
    """
    Connecteur temps réel pour les données Blitzortung.

    Utilise un thread WebSocket daemon qui accumule les frappes dans un
    deque circulaire. L'interface publique (fetch_strikes) est synchrone
    et filtre simplement le buffer — pas de WebSocket direct.

    Note: Bien que Blitzortung soit orienté foudre, les capteurs EM
    capturent tout événement électromagnétique, ce qui les rend pertinents
    pour la corrélation avec d'autres sources (SDR, perturbations, etc.).
    """

    CONNECTOR_NAME = 'blitzortung_lightning'
    BASE_URL = 'wss://ws1.blitzortung.org/'
    TIMEOUT_DEFAULT = 30
    REQUIRED_CONFIG = []  # Pas de clé API nécessaire

    # Buffer maximum de frappes (~24h de données selon taux typique)
    MAX_STRIKES = 10000

    # Délais de reconnexion (backoff exponentiel)
    INITIAL_RECONNECT_DELAY = 5    # secondes
    MAX_RECONNECT_DELAY = 300      # secondes (5 minutes)
    MAX_CONSECUTIVE_ERRORS = 10    # Pause longue après N erreurs consécutives
    LONG_PAUSE_DELAY = 600         # secondes (10 minutes) si trop d'erreurs

    def __init__(self, config=None, cache_manager=None, rate_limiter=None):
        super().__init__(config, cache_manager, rate_limiter)

        if not WEBSOCKETS_AVAILABLE:
            raise ImportError(
                "Le paquet 'websockets' est requis pour BlitzortungConnector. "
                "Installer avec: pip install websockets>=12.0"
            )

        # Buffer circulaire thread-safe
        self._strikes: deque = deque(maxlen=self.MAX_STRIKES)
        self._lock = threading.Lock()

        # Contrôle de cycle de vie du thread
        self._running = threading.Event()
        self._running.set()  # Actif par défaut

        # Thread WebSocket daemon
        self._ws_thread: Optional[threading.Thread] = None
        self._reconnect_delay = self.INITIAL_RECONNECT_DELAY
        self._last_connection_time: Optional[datetime] = None
        self._total_strikes_received: int = 0
        self._connection_errors: int = 0
        self._consecutive_errors: int = 0

        # Démarrer le listener
        self._start_ws_listener()

        logger.info(
            f"[{self.CONNECTOR_NAME}] Connecteur initialisé — "
            f"URL: {self.BASE_URL}, thread WebSocket démarré"
        )

    # ========================================================================
    # THREAD WEBSOCKET
    # ========================================================================

    def _start_ws_listener(self):
        """Démarre le thread WebSocket daemon"""
        if self._ws_thread is not None and self._ws_thread.is_alive():
            logger.warning(f"[{self.CONNECTOR_NAME}] Thread déjà actif")
            return

        self._ws_thread = threading.Thread(
            target=self._ws_loop_wrapper,
            name='blitzortung-ws',
            daemon=True  # S'arrête quand le processus principal se termine
        )
        self._ws_thread.start()
        logger.info(f"[{self.CONNECTOR_NAME}] Thread WebSocket démarré (daemon)")

    def _ws_loop_wrapper(self):
        """Wrapper qui gère la boucle de reconnexion"""
        import asyncio

        while self._running.is_set():
            try:
                asyncio.run(self._ws_loop())
                # Connexion réussie → reset compteur erreurs consécutives
                self._consecutive_errors = 0
            except Exception as e:
                self._connection_errors += 1
                self._consecutive_errors += 1
                logger.warning(
                    f"[{self.CONNECTOR_NAME}] Connexion interrompue: {e} "
                    f"(erreurs consécutives: {self._consecutive_errors}, "
                    f"total: {self._connection_errors})"
                )

                # Si trop d'erreurs consécutives, pause longue
                if self._consecutive_errors >= self.MAX_CONSECUTIVE_ERRORS:
                    logger.error(
                        f"[{self.CONNECTOR_NAME}] Trop d'erreurs consécutives "
                        f"({self._consecutive_errors}). Pause {self.LONG_PAUSE_DELAY}s..."
                    )
                    if self._running.wait(timeout=self.LONG_PAUSE_DELAY):
                        continue  # Arrêt demandé pendant la pause
                    self._consecutive_errors = 0  # Reset après pause

            if not self._running.is_set():
                break

            # Backoff exponentiel
            delay = min(self._reconnect_delay * (2 ** min(self._consecutive_errors - 1, 5)),
                        self.MAX_RECONNECT_DELAY)
            logger.info(
                f"[{self.CONNECTOR_NAME}] Reconnexion dans {delay:.0f}s..."
            )
            self._running.wait(timeout=delay)

    async def _ws_loop(self):
        """Boucle WebSocket async — connexion, réception, parse"""
        logger.info(f"[{self.CONNECTOR_NAME}] Connexion WebSocket {self.BASE_URL}...")

        async with websockets.connect(
            self.BASE_URL,
            ping_interval=20,
            ping_timeout=10,
            close_timeout=5
        ) as ws:
            # Reset backoff sur connexion réussie
            self._reconnect_delay = self.INITIAL_RECONNECT_DELAY
            self._last_connection_time = datetime.utcnow()
            logger.info(f"[{self.CONNECTOR_NAME}] WebSocket connecté")

            # Envoyer le message de souscription Blitzortung
            # {"a": 111} = souscription aux données de détection EM
            await ws.send('{"a": 111}')
            logger.debug(f"[{self.CONNECTOR_NAME}] Souscription envoyée")

            async for message in ws:
                if not self._running.is_set():
                    break

                try:
                    # Blitzortung peut envoyer soit du JSON brut, soit des données LZW compressées.
                    # On essaie JSON d'abord (plus rapide, évite la corruption LZW sur du JSON valide).
                    if isinstance(message, (bytes, bytearray)):
                        raw_str = message.decode('utf-8', errors='replace')
                    else:
                        raw_str = message

                    # Tentative 1 : JSON direct
                    decoded = raw_str
                    try:
                        json.loads(raw_str)  # validation rapide
                    except (json.JSONDecodeError, ValueError):
                        # Tentative 2 : décodage LZW puis JSON
                        decoded = _lzw_decode(raw_str)

                    strike = self._parse_message(decoded)
                    if strike:
                        with self._lock:
                            self._strikes.append(strike)
                        self._total_strikes_received += 1
                        # Log toutes les 1000 frappes (réduit le bruit journalctl)
                        if self._total_strikes_received % 1000 == 0:
                            logger.info(
                                f"[{self.CONNECTOR_NAME}] {self._total_strikes_received} frappes reçues "
                                f"(buffer: {len(self._strikes)})"
                            )
                except Exception as e:
                    logger.debug(f"[{self.CONNECTOR_NAME}] Erreur parse message: {e}")
                    continue

    def _parse_message(self, message: str) -> Optional[LightningStrike]:
        """
        Parse un message WebSocket Blitzortung → LightningStrike

        Format typique Blitzortung v2:
        {
            "time": 1710345678901,     // timestamp ms
            "lat": 48.8566,            // latitude
            "lon": 2.3522,             // longitude
            "pol": 1,                  // polarité (+1/-1)
            "sig": 1234,               // force signal
            "stac": 42,                // station ID
            "stacnum": 5,              // nb stations
            "dev": 0.5                 // déviation km
        }

        Note: Le serveur peut aussi envoyer des messages de contrôle
        (sans lat/lon) qu'on ignore silencieusement.
        """
        try:
            data = json.loads(message)

            # Ignorer les messages de contrôle (pas de coordonnées)
            if not isinstance(data, dict):
                return None

            # Extract coordinates (différents noms possibles selon version API)
            lat = data.get('lat') or data.get('latitude')
            lon = data.get('lon') or data.get('lng') or data.get('longitude')

            if lat is None or lon is None:
                return None

            lat = float(lat)
            lon = float(lon)

            # Blitzortung peut envoyer les coordonnées en µdegrés (×10⁶)
            # Ex : lat=48856600 → 48.8566°, lon=2352200 → 2.3522°
            if abs(lat) > 90:
                lat = lat / 1e6
            if abs(lon) > 180:
                lon = lon / 1e6

            # Valider les coordonnées
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                return None

            # Timestamp
            time_raw = data.get('time') or data.get('timestamp') or data.get('unix_time')
            if time_raw is None:
                dt = datetime.utcnow()
            elif isinstance(time_raw, (int, float)):
                # Blitzortung envoie en nanosecondes (19 chiffres), sinon ms ou s
                if time_raw > 1e15:  # nanosecondes
                    dt = datetime.utcfromtimestamp(time_raw / 1e9)
                elif time_raw > 1e12:  # millisecondes
                    dt = datetime.utcfromtimestamp(time_raw / 1000)
                else:
                    dt = datetime.utcfromtimestamp(time_raw)
            elif isinstance(time_raw, str):
                try:
                    dt = datetime.fromisoformat(time_raw.replace('Z', '+00:00'))
                    dt = dt.replace(tzinfo=None)  # Convertir en naive UTC
                except ValueError:
                    dt = datetime.utcnow()
            else:
                dt = datetime.utcnow()

            # Générer un ID unique basé sur timestamp + coords
            strike_id = f"blz_{int(dt.timestamp())}_{int(lat*100)}_{int(lon*100)}"

            # Polarité (Blitzortung: 'pol')
            polarity = data.get('pol', 0)
            polarity = int(polarity)

            # Force du signal (Blitzortung: 'mcg' en microcoulombs, 'mds' = max deviation signal)
            signal = data.get('mcg') or data.get('sig') or data.get('signal_strength') or 0
            signal = int(signal)

            # Région (Blitzortung: 'region' = numéro)
            region = data.get('region') or data.get('stac') or 'unknown'
            if isinstance(region, int):
                region = str(region)

            # Nombre de stations (compter les éléments de 'sig' array si présent)
            sig_array = data.get('sig', [])
            station_count = len(sig_array) if isinstance(sig_array, list) else 0

            # Déviation (Blitzortung: 'delay' ou 'dev')
            deviation = data.get('delay') or data.get('dev') or 0.0
            try:
                deviation = float(deviation)
            except (ValueError, TypeError):
                deviation = 0.0

            return LightningStrike(
                id=strike_id,
                latitude=lat,
                longitude=lon,
                time=dt,
                polarity=polarity,
                signal_strength=signal,
                region=region,
                station_count=station_count,
                deviation=deviation
            )

        except (json.JSONDecodeError, ValueError, TypeError, KeyError) as e:
            logger.debug(f"[{self.CONNECTOR_NAME}] Parse error: {e}")
            return None

    # ========================================================================
    # INTERFACE SYNCHRONE (publique)
    # ========================================================================

    def fetch_strikes(
        self,
        min_signal: Optional[int] = None,
        max_age_minutes: Optional[float] = None,
        bbox: Optional[Tuple[float, float, float, float]] = None
    ) -> List[LightningStrike]:
        """
        Récupère les frappe du buffer avec filtres optionnels.

        Args:
            min_signal: Force de signal minimum (mcg)
            max_age_minutes: Âge maximum en minutes
            bbox: Bounding box (min_lat, min_lon, max_lat, max_lon)

        Returns:
            Liste de LightningStrike filtrée
        """
        now = datetime.utcnow()
        results = []

        with self._lock:
            strikes_copy = list(self._strikes)

        for strike in strikes_copy:
            # Filtre âge
            if max_age_minutes is not None:
                age = (now - strike.time).total_seconds() / 60.0
                if age > max_age_minutes:
                    continue

            # Filtre signal
            if min_signal is not None and strike.signal_strength < min_signal:
                continue

            # Filtre bbox
            if bbox is not None:
                min_lat, min_lon, max_lat, max_lon = bbox
                if not (min_lat <= strike.latitude <= max_lat and
                        min_lon <= strike.longitude <= max_lon):
                    continue

            results.append(strike)

        return results

    def fetch_recent_strikes(self, minutes: int = 60) -> List[LightningStrike]:
        """Raccourci pour les frappes récentes"""
        return self.fetch_strikes(max_age_minutes=minutes)

    def get_strikes_by_region(self, region: str, max_age_minutes: float = 1440) -> List[LightningStrike]:
        """Récupère les frappes d'une région spécifique"""
        with self._lock:
            strikes_copy = list(self._strikes)

        cutoff = datetime.utcnow() - timedelta(minutes=max_age_minutes)
        return [
            s for s in strikes_copy
            if s.region == region and s.time >= cutoff
        ]

    # ========================================================================
    # INTERFACE ConnectorBase
    # ========================================================================

    def test_connection(self) -> bool:
        """
        Vérifie que le thread tourne ET qu'il y a des données récentes (< 10 min)
        """
        if not self._running.is_set():
            return False

        if self._ws_thread is None or not self._ws_thread.is_alive():
            return False

        # Vérifier qu'on a reçu des données récentes
        recent = self.fetch_recent_strikes(minutes=10)
        return len(recent) > 0

    def health_check(self) -> Dict[str, Any]:
        """Statut détaillé du connecteur"""
        thread_alive = self._ws_thread is not None and self._ws_thread.is_alive()

        buffer_size = len(self._strikes)
        last_strike_age = None
        last_strike_time = None

        with self._lock:
            if self._strikes:
                last = self._strikes[-1]
                last_strike_time = last.time.isoformat()
                last_strike_age = round(last.get_age_minutes(), 1)

        connected_since = None
        if self._last_connection_time:
            connected_since = self._last_connection_time.isoformat()

        # Distinguer 3 états :
        # - healthy  : thread actif + données reçues
        # - warming_up : thread actif + buffer vide (démarrage récent)
        # - degraded : thread mort ou trop d'erreurs consécutives
        if thread_alive and buffer_size > 0:
            status = 'healthy'
        elif thread_alive and self._consecutive_errors < self.MAX_CONSECUTIVE_ERRORS:
            status = 'warming_up'
        else:
            status = 'degraded'

        return {
            'service': 'Blitzortung Lightning',
            'status': status,
            'connector': self.CONNECTOR_NAME,
            'thread_running': thread_alive,
            'running_flag': self._running.is_set(),
            'buffer_size': buffer_size,
            'max_buffer': self.MAX_STRIKES,
            'total_received': self._total_strikes_received,
            'last_strike_time': last_strike_time,
            'last_strike_age_minutes': last_strike_age,
            'connected_since': connected_since,
            'connection_errors': self._connection_errors,
            'consecutive_errors': self._consecutive_errors,
            'timestamp': datetime.utcnow().isoformat()
        }

    def get_statistics(self) -> Dict[str, Any]:
        """Statistiques agrégées sur le buffer"""
        with self._lock:
            strikes = list(self._strikes)

        if not strikes:
            return {
                'total': 0,
                'by_polarity': {'positive': 0, 'negative': 0},
                'by_signal': {'strong': 0, 'moderate': 0, 'weak': 0},
                'by_age': {'recent_30m': 0, 'medium_2h': 0, 'old_24h': 0},
                'avg_signal': 0,
                'unique_regions': 0
            }

        now = datetime.utcnow()
        by_polarity = {'positive': 0, 'negative': 0}
        by_signal = {'strong': 0, 'moderate': 0, 'weak': 0}
        by_age = {'recent_30m': 0, 'medium_2h': 0, 'old_24h': 0}
        regions = set()
        total_signal = 0

        for s in strikes:
            # Polarity
            if s.polarity > 0:
                by_polarity['positive'] += 1
            elif s.polarity < 0:
                by_polarity['negative'] += 1

            # Signal
            by_signal[s.get_signal_category()] += 1

            # Age
            age_min = (now - s.time).total_seconds() / 60.0
            if age_min < 30:
                by_age['recent_30m'] += 1
            elif age_min < 120:
                by_age['medium_2h'] += 1
            else:
                by_age['old_24h'] += 1

            regions.add(s.region)
            total_signal += s.signal_strength

        return {
            'total': len(strikes),
            'by_polarity': by_polarity,
            'by_signal': by_signal,
            'by_age': by_age,
            'avg_signal': round(total_signal / len(strikes), 1) if strikes else 0,
            'unique_regions': len(regions),
            'timestamp': now.isoformat()
        }

    # ========================================================================
    # CONTRÔLE DU THREAD
    # ========================================================================

    def stop(self):
        """Arrêt propre du thread WebSocket"""
        logger.info(f"[{self.CONNECTOR_NAME}] Arrêt du thread WebSocket...")
        self._running.clear()
        if self._ws_thread is not None:
            self._ws_thread.join(timeout=10)
            if self._ws_thread.is_alive():
                logger.warning(f"[{self.CONNECTOR_NAME}] Thread n'a pas arrêté dans le délai")
            else:
                logger.info(f"[{self.CONNECTOR_NAME}] Thread arrêté proprement")

    def start(self):
        """Redémarre le thread WebSocket si arrêté"""
        if self._running.is_set():
            logger.warning(f"[{self.CONNECTOR_NAME}] Déjà en cours d'exécution")
            return

        self._running.set()
        self._reconnect_delay = self.INITIAL_RECONNECT_DELAY
        self._start_ws_listener()
        logger.info(f"[{self.CONNECTOR_NAME}] Thread WebSocket redémarré")

    def clear_buffer(self):
        """Vide le buffer de frappes"""
        with self._lock:
            self._strikes.clear()
        logger.info(f"[{self.CONNECTOR_NAME}] Buffer vidé")

    def __del__(self):
        """Nettoyage à la destruction"""
        try:
            self._running.clear()
        except Exception:
            pass
