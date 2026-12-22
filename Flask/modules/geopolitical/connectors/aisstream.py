"""
AISStreamConnector — Trafic maritime temps réel via AISStream.io

Architecture identique à BlitzortungConnector :
  - Thread daemon avec boucle asyncio de reconnexion exponentielle
  - Dict {MMSI → VesselState} mis à jour en continu
  - Deux types de messages fusionnés : PositionReport + ShipStaticData
  - Endpoint REST qui lit le dict pour retourner un GeoJSON

Passages stratégiques surveillés (12 choke points mondiaux) :
  Gibraltar, Pas-de-Calais, Øresund, Bosphore, Bab-el-Mandeb,
  Ormuz, Malacca, Taïwan, Cap de Bonne-Espérance,
  Suez, Panama, Magellan

Usage :
    connector = AISStreamConnector(api_key='xxx')
    connector.start()
    geojson = connector.get_geojson()
    connector.stop()
"""

import json
import logging
import os
import threading
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# ─── Passages stratégiques mondiaux ──────────────────────────────────────────
# Format AISStream BoundingBox : [[lat_min, lon_min], [lat_max, lon_max]]
#   bbox        : zone de souscription (affichage carte), volontairement large
#   count_bbox  : zone de COMPTAGE du transit, resserrée sur le détroit lui-même.
#                 Les grandes zones englobaient des ports et mouillages (Jebel Ali
#                 et Khalifa dans Ormuz, golfe d'Izmit dans le Bosphore, Djibouti
#                 dans Bab-el-Mandeb...), comptés à tort comme du transit.
STRATEGIC_PASSAGES: List[Dict[str, Any]] = [
    {'name': 'Gibraltar',              'bbox': [[34.5, -7.0],   [37.5, -1.0]],
     'count_bbox': [[35.70, -6.20], [36.30, -5.00]]},
    {'name': 'Pas-de-Calais',          'bbox': [[50.0, -2.0],   [52.5,  3.5]],
     'count_bbox': [[50.60,  0.80], [51.50,  2.30]]},
    {'name': 'Øresund',                'bbox': [[54.5, 11.5],   [56.5, 13.5]],
     'count_bbox': [[55.30, 12.40], [56.20, 12.95]]},
    {'name': 'Bosphore',               'bbox': [[40.5, 28.5],   [41.5, 30.0]],
     'count_bbox': [[40.97, 28.93], [41.26, 29.17]]},
    {'name': 'Bab-el-Mandeb',          'bbox': [[10.5, 41.5],   [14.0, 45.0]],
     'count_bbox': [[12.20, 42.90], [13.20, 43.80]]},
    {'name': 'Ormuz',                  'bbox': [[24.5, 54.5],   [27.5, 58.5]],
     'count_bbox': [[25.90, 55.80], [27.00, 57.30]]},
    {'name': 'Malacca',                'bbox': [[-2.0, 98.0],   [ 7.0,106.0]],
     'count_bbox': [[ 1.00, 98.50], [ 6.00,104.20]]},
    {'name': 'Taiwan',                 'bbox': [[21.0,118.0],   [27.5,123.0]],
     'count_bbox': [[22.80,118.80], [25.60,120.60]]},
    {'name': 'Cap de Bonne-Espérance', 'bbox': [[-37.0, 16.0], [-32.0, 28.0]],
     'count_bbox': [[-37.00, 16.50], [-33.50, 21.00]]},
    {'name': 'Suez',                   'bbox': [[27.5, 31.0],   [32.0, 34.5]],
     'count_bbox': [[29.80, 32.15], [31.45, 32.65]]},
    {'name': 'Panama',                 'bbox': [[ 7.0,-81.5],   [11.0,-76.5]],
     'count_bbox': [[ 8.85,-79.95], [ 9.42,-79.50]]},
    {'name': 'Magellan',               'bbox': [[-55.0,-75.0], [-51.0,-66.0]],
     'count_bbox': [[-54.00,-72.00], [-52.30,-68.00]]},
]

# Un navire « en transit » fait route : ni au mouillage (1) ni amarré (5), et au
# moins TRANSIT_MIN_SOG noeuds (les SOG ~0 sont des navires à l'arrêt).
TRANSIT_MIN_SOG = 1.0
_STOPPED_NAV_STATUSES = {1, 5}

# ─── Ports stratégiques — bboxes pour comptage navires au port ───────────────
# Format identique aux passages. Les navires dans ces zones avec nav_status
# 1 (ancre) ou 5 (amarré) sont comptés comme "au port".
# 4 ports chevauchent des passages existants (Singapour/Malacca, Pirée/Bosphore-proche,
# Colón/Panama, Jebel Ali+Khalifa/Ormuz) → double tag passage+port.
STRATEGIC_PORT_BBOXES: List[Dict[str, Any]] = [
    # ── Asie
    {'code': 'CNSHA', 'name': 'Shanghai',              'bbox': [[30.58, 122.00], [30.67, 122.14]]},  # Yangshan
    {'code': 'SGSIN', 'name': 'Singapour',             'bbox': [[ 1.20, 103.70], [ 1.35, 103.90]]},
    {'code': 'CNNGB', 'name': 'Ningbo-Zhoushan',       'bbox': [[29.87, 121.88], [29.98, 122.02]]},
    {'code': 'KRPUS', 'name': 'Busan',                 'bbox': [[35.04, 128.78], [35.10, 128.85]]},
    {'code': 'TWKHH', 'name': 'Kaohsiung',             'bbox': [[22.57, 120.26], [22.65, 120.34]]},
    # ── Europe
    {'code': 'NLRTM', 'name': 'Rotterdam',             'bbox': [[51.88, 3.95],   [51.98, 4.10]]},
    {'code': 'BEANR', 'name': 'Anvers',                'bbox': [[51.28, 4.25],   [51.36, 4.35]]},
    {'code': 'DEHAM', 'name': 'Hambourg',              'bbox': [[53.50, 9.90],   [53.55, 10.00]]},
    {'code': 'GRPIR', 'name': 'Le Pirée',              'bbox': [[37.93, 23.555], [37.97, 23.625]]},  # quais conteneurs II-III
    {'code': 'MAPTM', 'name': 'Tanger Med',            'bbox': [[35.87, -5.53],  [35.90, -5.48]]},
    # ── Amériques
    {'code': 'USLAX', 'name': 'Los Angeles/Long Beach', 'bbox': [[33.70, -118.30], [33.78, -118.18]]},
    {'code': 'USHOU', 'name': 'Houston',               'bbox': [[29.60, -95.03], [29.70, -94.96]]},  # Barbours Cut + Bayport
    {'code': 'BRSSZ', 'name': 'Santos',                'bbox': [[-23.98, -46.35], [-23.93, -46.28]]},
    {'code': 'PACLN', 'name': 'Colón',                 'bbox': [[ 9.34, -79.93],  [ 9.40, -79.87]]},
    # ── Moyen-Orient
    {'code': 'AEJEA', 'name': 'Jebel Ali',             'bbox': [[24.97, 55.02],  [25.03, 55.10]]},
    {'code': 'AEKHL', 'name': 'Khalifa',               'bbox': [[24.79, 54.63],  [24.84, 54.68]]},
    # ── Afrique
    {'code': 'ZADUR', 'name': 'Durban',                'bbox': [[-29.90, 31.01], [-29.86, 31.06]]},
    {'code': 'DJJIB', 'name': 'Djibouti',              'bbox': [[11.57, 43.05],  [11.62, 43.16]]},  # Doraleh + ancien port
    # ── Méditerranée orientale (02/11/2026, décision de l'auteur)
    {'code': 'ILHFA', 'name': 'Haïfa',                 'bbox': [[32.80, 34.98],  [32.84, 35.06]]},  # port historique + Bayport
]

# Navires au port : nav_status 1 (ancre), 5 (amarré), 3 (manoeuvre réduite)
_PORT_NAV_STATUSES = {1, 3, 5}

# ─── Zones de veille militaire (décision de l'auteur du 02/11/2026, addendum 69) ─────
# Hors des passages : elles ne comptent aucun volume de transit et n'entrent dans aucun indice ; seuls les navires
# militaires (type 35) y sont relevés, pour suivre les déplacements de grandes flottes (bases de la flotte russe de la
# Baltique : Baltiysk, Kronstadt). Zones resserrées sur les approches, pour ne pas souscrire tout le trafic de la mer.
MILITARY_WATCH_ZONES: List[Dict[str, Any]] = [
    {'name': 'Baltique : Kaliningrad',      'bbox': [[54.30, 18.50], [55.80, 21.50]]},   # Baltiysk, baie de Gdańsk
    {'name': 'Baltique : golfe de Finlande', 'bbox': [[59.20, 22.50], [60.80, 30.50]]},   # Kronstadt, Saint-Pétersbourg
]

# Toutes les bboxes pour la souscription AISStream (passages + ports + veille militaire)
_ALL_BBOXES = ([p['bbox'] for p in STRATEGIC_PASSAGES] + [p['bbox'] for p in STRATEGIC_PORT_BBOXES]
               + [z['bbox'] for z in MILITARY_WATCH_ZONES])

# ─── Catégories de navires (code AIS Type) ───────────────────────────────────
# (category_label, hex_color)
# Types 31 à 39 (UIT-R M.1371) : 31-32 remorquage, 33 dragage, 34 plongée, 35 opérations militaires, 36 voile,
# 37 plaisance. Avant le 02/11/2026, 31 à 35 étaient tous « remorquage » : les navires militaires y étaient confondus.
_SHIP_CATEGORIES: List = [
    (range(20, 30),  'wing-in-ground',  '#b3e5fc'),
    (range(30, 31),  'fishing',         '#ce93d8'),
    (range(31, 33),  'towing',          '#fff176'),
    (range(33, 35),  'special',         '#ffd54f'),
    (range(35, 36),  'military',        '#e57373'),
    (range(36, 38),  'sail/pleasure',   '#a5d6a7'),
    (range(38, 40),  'other',           '#90a4ae'),
    (range(50, 60),  'special',         '#ffd54f'),
    (range(60, 70),  'passenger',       '#81c784'),
    (range(70, 80),  'cargo',           '#64b5f6'),
    (range(80, 90),  'tanker',          '#ff8a65'),
    (range(90, 100), 'other',           '#90a4ae'),
]


def _ship_category(ship_type: int):
    """Retourne (label, couleur_hex) selon le type AIS."""
    for rng, label, color in _SHIP_CATEGORIES:
        if ship_type in rng:
            return label, color
    return 'unknown', '#90a4ae'


def _nav_status_label(status: int) -> str:
    """Libellé du statut de navigation AIS (0-15)."""
    labels = {
        0:  'En route (moteur)',
        1:  'À l\'ancre',
        2:  'Hors contrôle',
        3:  'Manœuvrabilité réduite',
        4:  'Contraint tirant d\'eau',
        5:  'Amarré',
        6:  'Échoué',
        7:  'Pêche',
        8:  'En route (voile)',
        15: 'Non défini',
    }
    return labels.get(status, f'Status {status}')


# ─── Connecteur principal ─────────────────────────────────────────────────────

class AISStreamConnector:
    """
    Connecteur WebSocket AISStream.io — architecture identique à BlitzortungConnector.

    Maintient un dict {MMSI → vessel_dict} mis à jour en temps réel.
    Les positions de plus de MAX_AGE_SECONDS ne comptent plus ; les navires sans position depuis
    FORGET_AFTER_SECONDS sont oubliés à chaque lecture (avant le 02/11/2026, aucun n'était jamais oublié).
    """

    WS_URL               = 'wss://stream.aisstream.io/v0/stream'
    MAX_VESSELS          = 500          # plafond retourné en GeoJSON
    MAX_AGE_SECONDS      = 900          # 15 min — purge les navires inactifs
    FORGET_AFTER_SECONDS = 6 * 3600     # navire sans position depuis 6 h : oublié (mémoire bornée)
    MAX_CONSECUTIVE_ERR  = 5
    INITIAL_RECONNECT    = 5.0          # secondes
    MAX_RECONNECT        = 120.0

    def __init__(self, api_key: Optional[str] = None,
                 bounding_boxes: Optional[List] = None):
        self._api_key   = api_key or os.environ.get('AISSTREAM_API_KEY', '')
        self._bboxes    = bounding_boxes or _ALL_BBOXES

        # État des navires : {mmsi_str → dict}
        self._vessels:      Dict[str, dict] = {}
        # Données statiques reçues avant PositionReport : {mmsi_str → dict}
        self._static_cache: Dict[str, dict] = {}
        # Registre des types (le type d'un navire ne change pas) : chargé depuis Redis au démarrage, complété par les
        # données statiques reçues ; les nouveaux types attendent d'être enregistrés (`drain_new_types`). Sans lui, un
        # redémarrage oubliait tous les types, et les données statiques, rares pour chaque navire (relevé du 02/11/2026 :
        # 103 navires sur 156 sans type dans les zones de comptage), mettaient des heures à revenir (addendum 70).
        self._known_types: Dict[str, int] = {}
        self._new_types: Dict[str, int] = {}
        self._lock          = threading.RLock()

        # Cycle de vie thread
        self._running           = threading.Event()
        self._ws_thread:        Optional[threading.Thread] = None
        self._reconnect_delay   = self.INITIAL_RECONNECT
        self._consecutive_errs  = 0

        # Statistiques
        self._total_messages    = 0
        self._total_positions   = 0
        self._connection_errors = 0
        self._connected         = False
        self._last_msg_time:    Optional[datetime] = None

    # ── Contrôle du cycle de vie ──────────────────────────────────────────────

    def start(self) -> None:
        """Démarre le thread WebSocket daemon."""
        if not self._api_key:
            logger.warning('[AISStream] AISSTREAM_API_KEY manquante — trafic maritime désactivé.')
            return
        if self._ws_thread and self._ws_thread.is_alive():
            return
        self._running.set()
        self._ws_thread = threading.Thread(
            target=self._loop_wrapper,
            name='aisstream-ws',
            daemon=True,
        )
        self._ws_thread.start()
        logger.info('[AISStream] Thread daemon démarré — %d passages surveillés', len(self._bboxes))

    def stop(self) -> None:
        """Arrête le thread proprement."""
        self._running.clear()
        logger.info('[AISStream] Arrêt demandé.')

    # ── Boucle de reconnexion (thread) ───────────────────────────────────────

    def _loop_wrapper(self) -> None:
        import asyncio
        while self._running.is_set():
            try:
                asyncio.run(self._ws_loop())
                self._consecutive_errs = 0
            except Exception as exc:
                self._connection_errors += 1
                self._consecutive_errs  += 1
                # Première erreur en WARNING, les suivantes en DEBUG (évite le spam)
                if self._consecutive_errs == 1:
                    logger.warning('[AISStream] Connexion interrompue: %s', exc)
                else:
                    logger.debug('[AISStream] Connexion interrompue: %s (consécutif: %d)',
                                 exc, self._consecutive_errs)

                if self._consecutive_errs >= self.MAX_CONSECUTIVE_ERR:
                    pause = self.MAX_RECONNECT
                    logger.warning('[AISStream] Trop d\'erreurs, pause %ds — reconnexion automatique.', pause)
                    if not self._running.wait(timeout=pause):
                        break
                    self._consecutive_errs = 0

            if not self._running.is_set():
                break

            delay = min(
                self._reconnect_delay * (2 ** min(self._consecutive_errs - 1, 5)),
                self.MAX_RECONNECT,
            )
            logger.debug('[AISStream] Reconnexion dans %.0fs…', delay)
            self._running.wait(timeout=delay)

    # ── Boucle WebSocket async ───────────────────────────────────────────────

    async def _ws_loop(self) -> None:
        import websockets  # noqa: PLC0415

        logger.debug('[AISStream] Connexion à %s…', self.WS_URL)
        async with websockets.connect(
            self.WS_URL,
            ping_interval=30,
            ping_timeout=10,
            close_timeout=5,
            max_size=2 ** 20,   # 1 MB
        ) as ws:
            self._connected = True
            self._reconnect_delay = self.INITIAL_RECONNECT
            logger.info('[AISStream] Connecté — envoi souscription (< 3s requis)')

            # Souscription — doit être envoyée dans les 3 secondes
            sub = {
                'APIKey': self._api_key,
                'BoundingBoxes': self._bboxes,
                'FilterMessageTypes': ['PositionReport', 'ShipStaticData'],
            }
            await ws.send(json.dumps(sub))
            logger.debug('[AISStream] Souscription envoyée (%d zones)', len(self._bboxes))

            async for message in ws:
                if not self._running.is_set():
                    break
                try:
                    self._process(message if isinstance(message, str)
                                  else message.decode('utf-8', errors='replace'))
                except Exception as exc:
                    logger.debug('[AISStream] Erreur parse: %s', exc)

        self._connected = False

    # ── Traitement des messages ───────────────────────────────────────────────

    def _process(self, raw: str) -> None:
        """Parse un message JSON AISStream et met à jour self._vessels."""
        try:
            msg = json.loads(raw)
        except json.JSONDecodeError:
            return

        self._total_messages += 1
        msg_type = msg.get('MessageType', '')
        meta     = msg.get('MetaData') or msg.get('Metadata') or {}
        mmsi     = meta.get('MMSI')
        if not mmsi:
            return
        mmsi_key = str(mmsi)
        self._last_msg_time = datetime.utcnow()

        if msg_type == 'PositionReport':
            self._handle_position(mmsi_key, meta, msg.get('Message', {}).get('PositionReport', {}))

        elif msg_type == 'ShipStaticData':
            self._handle_static(mmsi_key, meta, msg.get('Message', {}).get('ShipStaticData', {}))

    def _handle_position(self, mmsi_key: str, meta: dict, pr: dict) -> None:
        lat = meta.get('latitude')
        lon = meta.get('longitude')
        if lat is None or lon is None:
            return

        # TrueHeading = 511 signifie « non disponible » → fallback sur COG
        heading = pr.get('TrueHeading', 511)
        if heading == 511:
            heading = pr.get('Cog', 0) or 0

        with self._lock:
            vessel = self._vessels.get(mmsi_key, {
                'mmsi':      int(mmsi_key),
                'name':      meta.get('ShipName', mmsi_key),
                'ship_type': self._known_types.get(mmsi_key, 0),
                'callsign':  '',
                'imo':       0,
                'destination': '',
            })
            vessel.update({
                'lat':        round(float(lat), 6),
                'lon':        round(float(lon), 6),
                'heading':    round(float(heading) % 360, 1),
                'cog':        round(float(pr.get('Cog', 0) or 0), 1),
                'sog':        round(float(pr.get('Sog', 0) or 0), 2),
                'nav_status': pr.get('NavigationalStatus', 15),
                'last_update': datetime.utcnow().isoformat(),
            })
            # Fusionner les données statiques reçues auparavant
            if mmsi_key in self._static_cache:
                vessel.update(self._static_cache.pop(mmsi_key))
            self._vessels[mmsi_key] = vessel

        self._total_positions += 1
        if self._total_positions % 200 == 0:
            logger.info('[AISStream] %d positions reçues (navires actifs: %d)',
                        self._total_positions, len(self._vessels))

    def _handle_static(self, mmsi_key: str, meta: dict, sd: dict) -> None:
        static = {
            'name':        (sd.get('Name') or meta.get('ShipName') or mmsi_key).strip(),
            'callsign':    (sd.get('CallSign') or '').strip(),
            'imo':         sd.get('ImoNumber', 0) or 0,
            'destination': (sd.get('Destination') or '').strip(),
        }
        ship_type = sd.get('Type', 0) or 0
        with self._lock:
            if ship_type:
                static['ship_type'] = ship_type
                if self._known_types.get(mmsi_key) != ship_type:
                    self._known_types[mmsi_key] = ship_type
                    self._new_types[mmsi_key] = ship_type
            elif mmsi_key not in self._known_types:
                static['ship_type'] = 0          # type 0 : « non disponible », n'efface pas un type connu
            if mmsi_key in self._vessels:
                self._vessels[mmsi_key].update(static)
            else:
                # Position pas encore reçue → mise en cache
                self._static_cache[mmsi_key] = static

    # ── Registre des types ────────────────────────────────────────────────────

    def load_known_types(self, types: Dict[str, int]) -> int:
        """Charge le registre (MMSI → type) et l'applique aux navires déjà vus sans type ; rend le nombre chargé."""
        clean = {}
        for k, v in (types or {}).items():
            try:
                t = int(v)
            except (TypeError, ValueError):
                continue
            if t:
                clean[k.decode() if isinstance(k, bytes) else str(k)] = t
        with self._lock:
            self._known_types.update(clean)
            for k, v in self._vessels.items():
                if not v.get('ship_type') and k in self._known_types:
                    v['ship_type'] = self._known_types[k]
        return len(clean)

    def known_types_count(self) -> int:
        with self._lock:
            return len(self._known_types)

    def requeue_new_types(self, types: Dict[str, int]) -> None:
        """Remet en file des types dont l'enregistrement a échoué."""
        with self._lock:
            for k, v in types.items():
                self._new_types.setdefault(k, v)

    def drain_new_types(self) -> Dict[str, int]:
        """Types appris depuis le dernier appel (à enregistrer), puis oubliés de la file."""
        with self._lock:
            out, self._new_types = self._new_types, {}
        return out

    # ── Accesseurs publics ────────────────────────────────────────────────────

    def _forget_stale(self) -> None:
        """Oublie les navires sans position depuis FORGET_AFTER_SECONDS, et les données statiques en attente d'une
        position au-delà de 50 000 entrées : sans cela, le dictionnaire grossissait sans fin."""
        horizon = (datetime.utcnow() - timedelta(seconds=self.FORGET_AFTER_SECONDS)).isoformat()
        with self._lock:
            stale = [k for k, v in self._vessels.items() if (v.get('last_update') or '') < horizon]
            for k in stale:
                del self._vessels[k]
            if len(self._static_cache) > 50_000:
                self._static_cache.clear()

    def _active_vessels(self, max_age_seconds: Optional[int] = None) -> List[dict]:
        """Tous les navires actifs (position reçue depuis moins de max_age_seconds)."""
        self._forget_stale()
        cutoff = datetime.utcnow() - timedelta(
            seconds=max_age_seconds or self.MAX_AGE_SECONDS
        )
        with self._lock:
            active = []
            for v in self._vessels.values():
                if not v.get('lat') or not v.get('lon'):
                    continue
                try:
                    if datetime.fromisoformat(v['last_update']) < cutoff:
                        continue
                except (KeyError, ValueError):
                    continue
                active.append(dict(v))
        return active

    def get_vessels(self, max_age_seconds: Optional[int] = None) -> List[dict]:
        """
        Navires actifs pour l'AFFICHAGE : triés par SOG décroissant, plafond MAX_VESSELS.
        Ne pas s'en servir pour compter : le plafond écarte les navires lents ou à
        quai (voir get_passage_stats / get_port_counts, calculés sur tous les navires).
        """
        active = self._active_vessels(max_age_seconds)
        active.sort(key=lambda x: x.get('sog', 0), reverse=True)
        return active[:self.MAX_VESSELS]

    def get_geojson(self) -> dict:
        """Retourne les navires en GeoJSON FeatureCollection."""
        vessels = self.get_vessels()
        features = []
        for v in vessels:
            cat, color = _ship_category(v.get('ship_type', 0))
            features.append({
                'type': 'Feature',
                'geometry': {
                    'type': 'Point',
                    'coordinates': [v['lon'], v['lat']],
                },
                'properties': {
                    'mmsi':        v['mmsi'],
                    'name':        v.get('name', str(v['mmsi'])),
                    'callsign':    v.get('callsign', ''),
                    'heading':     v.get('heading', 0),
                    'cog':         v.get('cog', 0),
                    'sog':         v.get('sog', 0),
                    'nav_status':  v.get('nav_status', 15),
                    'nav_label':   _nav_status_label(v.get('nav_status', 15)),
                    'ship_type':   v.get('ship_type', 0),
                    'category':    cat,
                    'color':       color,
                    'destination': v.get('destination', ''),
                    'imo':         v.get('imo', 0),
                    'last_update': v.get('last_update', ''),
                    # Passage stratégique d'appartenance
                    'passage':     self._find_passage(v['lat'], v['lon']),
                    # Port stratégique d'appartenance
                    'port_code':   self._find_port(v['lat'], v['lon']),
                },
            })
        return {
            'type':          'FeatureCollection',
            'features':      features,
            'vessel_count':  len(features),
            'timestamp':     datetime.utcnow().isoformat(),
        }

    def health(self) -> dict:
        """Retourne l'état de santé du connecteur."""
        count = len(self._active_vessels())
        if self._connected and count > 0:
            status = 'healthy'
        elif self._connected:
            status = 'warming_up'
        elif not self._api_key:
            status = 'no_api_key'
        else:
            status = 'degraded'
        return {
            'status':          status,
            'connected':       self._connected,
            'vessel_count':    count,
            'total_messages':  self._total_messages,
            'total_positions': self._total_positions,
            'connection_errors': self._connection_errors,
            'last_message':    self._last_msg_time.isoformat() if self._last_msg_time else None,
            'passages_watched': len(self._bboxes),
        }

    # ── Utilitaires ───────────────────────────────────────────────────────────

    @staticmethod
    def _find_passage(lat: float, lon: float) -> str:
        """Retourne le nom du passage stratégique contenant (lat, lon), ou ''.
        Utilise la zone de comptage resserrée sur le détroit (count_bbox)."""
        for p in STRATEGIC_PASSAGES:
            (lat_min, lon_min), (lat_max, lon_max) = p.get('count_bbox', p['bbox'])
            if lat_min <= lat <= lat_max and lon_min <= lon <= lon_max:
                return p['name']
        return ''

    @staticmethod
    def _find_passage_zone(lat: float, lon: float) -> str:
        """Passage dont la zone de souscription (large) contient (lat, lon), ou ''. Sert à la veille des flottes
        militaires, qui manœuvrent autour du détroit et pas seulement dans sa zone de comptage."""
        for p in STRATEGIC_PASSAGES + MILITARY_WATCH_ZONES:
            (lat_min, lon_min), (lat_max, lon_max) = p['bbox']
            if lat_min <= lat <= lat_max and lon_min <= lon <= lon_max:
                return p['name']
        return ''

    @staticmethod
    def is_underway(vessel: dict) -> bool:
        """Navire en route (transit), par opposition à un navire au mouillage ou à quai."""
        if vessel.get('nav_status') in _STOPPED_NAV_STATUSES:
            return False
        return float(vessel.get('sog') or 0) >= TRANSIT_MIN_SOG

    def get_passage_stats(self) -> Dict[str, Any]:
        """Navires présents dans les zones de comptage des passages, sur TOUS les
        navires actifs (sans le plafond d'affichage), avec la dernière position reçue
        par passage pour distinguer « pas de trafic » de « pas de données »."""
        vessels = []
        military = []
        last_seen: Dict[str, str] = {}
        zone_last_seen: Dict[str, str] = {}
        for v in self._active_vessels():
            cat, _ = _ship_category(v.get('ship_type', 0))
            zone = self._find_passage_zone(v['lat'], v['lon'])
            if zone:
                ts = v.get('last_update', '')
                if ts > zone_last_seen.get(zone, ''):
                    zone_last_seen[zone] = ts
                if cat == 'military':
                    military.append({'passage': zone, 'mmsi': v.get('mmsi'), 'name': v.get('name', ''),
                                     'sog': v.get('sog', 0), 'cog': v.get('cog'),
                                     'underway': self.is_underway(v)})
            passage = self._find_passage(v['lat'], v['lon'])
            if not passage:
                continue
            vessels.append({
                'passage': passage,
                'mmsi': v.get('mmsi'),
                'cog': v.get('cog'),
                'sog': v.get('sog', 0),
                'nav_status': v.get('nav_status', 15),
                'underway': self.is_underway(v),
                'category': cat,
                'destination': v.get('destination', ''),
            })
            ts = v.get('last_update', '')
            if ts > last_seen.get(passage, ''):
                last_seen[passage] = ts
        return {
            'timestamp': datetime.utcnow().isoformat(),
            'connected': self._connected,
            'vessels': vessels,
            'last_seen': last_seen,
            'military': military,                 # navires de type 35 dans la zone de souscription du passage
            'zone_last_seen': zone_last_seen,     # dernière position reçue dans cette zone (couverture)
            'passages': [p['name'] for p in STRATEGIC_PASSAGES],
            'watch_zones': [z['name'] for z in MILITARY_WATCH_ZONES],   # veille militaire seulement
        }

    @staticmethod
    def _find_port(lat: float, lon: float) -> str:
        """Retourne le code du port stratégique contenant (lat, lon), ou ''."""
        for p in STRATEGIC_PORT_BBOXES:
            (lat_min, lon_min), (lat_max, lon_max) = p['bbox']
            if lat_min <= lat <= lat_max and lon_min <= lon <= lon_max:
                return p['code']
        return ''

    def get_port_counts(self) -> Dict[str, Dict]:
        """Compte les navires au port (moored/anchor) par port stratégique.

        Retourne un dict {code_port → {total, moored, cargo, tanker, names[]}}
        utilisable pour calibrer le port occupancy satellite.
        """
        # Tous les navires actifs : get_vessels() (tri par vitesse + plafond) écartait
        # justement les navires amarrés ou au mouillage, ceux qu'on veut compter ici.
        vessels = self._active_vessels()
        counts: Dict[str, Dict] = {}

        for v in vessels:
            port_code = self._find_port(v.get('lat', 0), v.get('lon', 0))
            if not port_code:
                continue

            if port_code not in counts:
                counts[port_code] = {
                    'total': 0, 'moored': 0, 'at_anchor': 0, 'in_transit': 0,
                    'cargo': 0, 'tanker': 0, 'other': 0,
                    'names': [],
                }

            c = counts[port_code]
            c['total'] += 1

            nav = v.get('nav_status', 15)
            if nav == 5:
                c['moored'] += 1
            elif nav == 1:
                c['at_anchor'] += 1
            else:
                c['in_transit'] += 1

            cat, _ = _ship_category(v.get('ship_type', 0))
            if cat == 'cargo':
                c['cargo'] += 1
            elif cat == 'tanker':
                c['tanker'] += 1
            else:
                c['other'] += 1

            name = v.get('name', str(v.get('mmsi', '?')))
            if name and len(c['names']) < 10:
                c['names'].append(name)

        return counts
