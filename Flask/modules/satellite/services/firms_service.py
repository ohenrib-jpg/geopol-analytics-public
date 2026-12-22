"""
Service NASA FIRMS (Fire Information for Resource Management System) : détections de feux actifs.

Sources (audit satellite du 07/12/2026, 0.1) : VIIRS de NOAA-20 et NOAA-21 par défaut, fusionnés ; chaque détection
garde son satellite. Suomi NPP (`VIIRS_SNPP_NRT`) ne livre plus rien depuis son arrêt du 02/11/2026 : il reste
demandable par son nom (série OMEGA épinglée, 0.2 a), jamais par défaut.

Fenêtre : `days=N` = les N × 24 dernières heures, comptées sur l'heure d'acquisition (UTC). L'API FIRMS, elle, travaille
par jours UTC calendaires : sans date, « aujourd'hui et les jours précédents » ; avec une date D, les jours D à
D + n − 1 ; n de 1 à 5 (« Invalid day range. Expects [1..5]. », réponse de l'API le 08/12/2026). Une requête d'un jour
est donc vide juste après minuit UTC (mesuré le 08/12/2026 à 00:51 UTC : 0 détection sur l'Europe, contre 429 la
veille). Le service demande les jours calendaires qui couvrent la fenêtre, 5 au plus par requête, et ne garde que les
détections de la fenêtre.

Échecs (règle 4 du projet) : une réponse qui n'est pas un CSV de détections (clé refusée, quota, plage refusée), une
erreur HTTP ou réseau, des détections hors des jours demandés donnent `success: False` et la raison, jamais une
collection vide lue comme « aucun feu ». La clé n'apparaît dans aucun message ni journal (les exceptions de requests
citent l'URL, qui la contient). Une source qui ne renvoie aucune détection n'est en échec que si l'appelant le demande
(`empty_is_failure`) : sur le monde entier, ou sur une emprise qui en compte toujours, zéro n'est pas une mesure.

Sans clé : `mode = 'wms_only'` et un échec qui le dit.
"""

import csv
import io
import logging
import os
import re
import threading
import time
from collections import OrderedDict
from datetime import date, datetime, timedelta, timezone
from typing import Iterable, Optional

logger = logging.getLogger(__name__)

API_BASE = "https://firms.modaps.eosdis.nasa.gov/api"
MAX_DAY_RANGE = 5           # jours calendaires par requête FIRMS (au-delà : HTTP 400 « Invalid day range »)
MAX_WINDOW_DAYS = 10        # fenêtre glissante la plus longue servie (trois requêtes FIRMS au plus)

# Sources FIRMS servies → satellite. Toute autre valeur est refusée avant la requête (elle entrerait telle quelle dans
# l'URL, avec la clé du serveur).
SOURCES = {
    'VIIRS_NOAA20_NRT': 'NOAA-20',
    'VIIRS_NOAA21_NRT': 'NOAA-21',
    'VIIRS_SNPP_NRT': 'Suomi NPP',      # arrêté le 02/11/2026 (13:00 UTC) : jamais par défaut, gardé pour la série OMEGA
    'MODIS_NRT': 'MODIS',               # Aqua (Terra arrêté) ; le satellite exact est lu dans la colonne du CSV
}
DEFAULT_SOURCES = ('VIIRS_NOAA20_NRT', 'VIIRS_NOAA21_NRT')
# Colonne « satellite » des CSV FIRMS → nom
SATELLITE_CODES = {'N20': 'NOAA-20', 'N21': 'NOAA-21', 'N': 'Suomi NPP', 'A': 'Aqua', 'T': 'Terra'}

EMPTY_REASON = "aucune détection dans l'emprise sur la fenêtre : source muette ou en panne (zéro n'y est pas une mesure)"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def parse_sources(source) -> tuple:
    """Sources demandées (None, liste, ou chaîne séparée par des virgules) → (sources valides, sources refusées)."""
    if source is None or source == '' or source == []:
        return DEFAULT_SOURCES, ()
    items = source.split(',') if isinstance(source, str) else list(source)
    wanted, refused = [], []
    for s in (str(x).strip() for x in items):
        if not s:
            continue
        (wanted if s in SOURCES else refused).append(s)
    return tuple(dict.fromkeys(wanted)), tuple(refused)


def calendar_requests(first: date, last: date) -> list:
    """Requêtes FIRMS qui couvrent les jours UTC `first` à `last` (`last` = aujourd'hui), 5 jours au plus chacune.

    La plus récente sans date (« aujourd'hui et les n − 1 jours précédents », la forme déjà employée par le service), les
    plus anciennes avec leur date de début (« jours D à D + n − 1 », documentation de l'API). Chaque élément :
    (date du paramètre ou None, n, premier jour, dernier jour).
    """
    out = []
    end = last
    while end >= first:
        n = min(MAX_DAY_RANGE, (end - first).days + 1)
        start = end - timedelta(days=n - 1)
        out.append((None if end == last else start.isoformat(), n, start, end))
        end = start - timedelta(days=1)
    return out


def acquired_at(acq_date, acq_time) -> Optional[datetime]:
    """Heure d'acquisition UTC d'une détection FIRMS (« 2026-12-07 », « 949 » = 09:49) ; None si illisible."""
    try:
        d = datetime.strptime(str(acq_date).strip(), '%Y-%m-%d')
    except (TypeError, ValueError):
        return None
    digits = ''.join(ch for ch in str(acq_time or '') if ch.isdigit())
    if not digits or len(digits) > 4:
        return None
    hhmm = digits.zfill(4)
    hh, mm = int(hhmm[:2]), int(hhmm[2:])
    if hh > 23 or mm > 59:
        return None
    return d.replace(tzinfo=timezone.utc) + timedelta(hours=hh, minutes=mm)


class FIRMSService:
    """Détections de feux actifs NASA FIRMS (API par emprise, CSV converti en GeoJSON)."""

    API_BASE = API_BASE

    def __init__(self, cache_manager=None):
        self.map_key = os.environ.get('NASA_FIRMS_MAP_KEY', '')
        # CacheManager global si fourni, sinon cache local
        self.cache_manager = cache_manager
        # Cache LRU local (toujours tenu ; seul cache quand il n'y a pas de CacheManager)
        self._cache = OrderedDict()
        self._cache_lock = threading.Lock()
        self._cache_max_size = 100
        self._cache_ttl = 900  # 15 minutes
        self._memory_usage = 0

    @property
    def api_available(self) -> bool:
        """Indique si l'API FIRMS est disponible (MAP_KEY configuré)."""
        return bool(self.map_key)

    @property
    def mode(self) -> str:
        """Mode de fonctionnement : 'api' ou 'wms_only'."""
        return 'api' if self.api_available else 'wms_only'

    # ── Messages ─────────────────────────────────────────────────────────────

    def _redact(self, text) -> str:
        """Message sûr : sans la clé (ni l'URL qui la porte), sur une ligne, tronqué."""
        s = str(text or '')
        if self.map_key:
            s = s.replace(self.map_key, '[clé]')
        s = re.sub(r'(/api/area/csv/)[^/\s]+', r'\1[clé]', s)
        s = ' '.join(s.split())
        return s[:200]

    # ── Requête d'une source ─────────────────────────────────────────────────

    def _request(self, source: str, bbox: str, n: int, start_date: Optional[str]) -> tuple:
        """Un appel FIRMS → (texte CSV, None) ou (None, raison)."""
        import requests
        url = f"{API_BASE}/area/csv/{self.map_key}/{source}/{bbox}/{n}" + (f"/{start_date}" if start_date else '')
        try:
            resp = requests.get(url, timeout=30)
        except Exception as e:                  # réseau, délai : le message de requests cite l'URL, donc la clé
            return None, self._redact(f"{e.__class__.__name__} : {e}")
        if resp.status_code != 200:
            return None, self._redact(f"HTTP {resp.status_code} : {(resp.text or '').strip()[:160]}")
        return resp.text, None

    def _parse(self, text: str, source: str, first: date, last: date) -> tuple:
        """CSV FIRMS → (détections, raison d'échec). Une réponse sans en-tête latitude/longitude est un échec (texte
        d'erreur de l'API) ; une détection datée hors des jours demandés aussi (réponse lue de travers : écartée)."""
        reader = csv.reader(io.StringIO(text or ''))
        header = next(reader, None)
        cols = [h.strip().lower() for h in (header or [])]
        if 'latitude' not in cols or 'longitude' not in cols:
            excerpt = (text or '').strip().splitlines()[:2]
            return None, self._redact('réponse FIRMS sans détections lisibles : ' + (' / '.join(excerpt) or 'vide'))
        idx = {name: cols.index(name) for name in cols}
        bright = idx.get('bright_ti4', idx.get('brightness'))

        def cell(parts, i):
            return parts[i].strip() if i is not None and i < len(parts) else None

        def num(parts, i):
            v = cell(parts, i)
            try:
                return float(v) if v not in (None, '') else None
            except ValueError:
                return None

        features, outside = [], set()
        default_sat = SOURCES.get(source)
        for parts in reader:
            if not parts:
                continue
            try:
                lat = float(parts[idx['latitude']])
                lon = float(parts[idx['longitude']])
            except (ValueError, IndexError):
                continue
            acq_date = cell(parts, idx.get('acq_date'))
            try:
                day = date.fromisoformat(acq_date) if acq_date else None
            except ValueError:
                day = None
            if day is not None and not (first <= day <= last):
                outside.add(acq_date)
                continue
            code = cell(parts, idx.get('satellite'))
            features.append({
                'type': 'Feature',
                'geometry': {'type': 'Point', 'coordinates': [lon, lat]},
                'properties': {
                    'source': source,
                    'satellite': SATELLITE_CODES.get(code, code or default_sat),
                    'brightness': num(parts, bright),
                    'confidence': cell(parts, idx.get('confidence')),
                    'acq_date': acq_date,
                    'acq_time': cell(parts, idx.get('acq_time')),
                    'frp': num(parts, idx.get('frp')),
                    'daynight': cell(parts, idx.get('daynight')),
                },
            })
        if outside:
            return None, (f"détections datées hors des jours demandés ({', '.join(sorted(outside)[:3])}, "
                          f"demandés : {first.isoformat()} à {last.isoformat()}) : réponse écartée")
        return features, None

    def _fetch_source(self, source: str, bbox: str, since: datetime, now: datetime) -> dict:
        """Détections d'une source acquises dans [since, now] → {'success', 'features', 'error', 'undated'}."""
        features, undated = [], 0
        for start_date, n, first, last in calendar_requests(since.date(), now.date()):
            text, error = self._request(source, bbox, n, start_date)
            if error is None:
                chunk, error = self._parse(text, source, first, last)
            if error is not None:
                return {'success': False, 'features': [], 'error': error, 'undated': 0}
            for f in chunk:
                t = acquired_at(f['properties']['acq_date'], f['properties']['acq_time'])
                if t is None:
                    undated += 1                # sans heure lisible, une détection ne se place dans aucune fenêtre
                elif since <= t <= now:
                    features.append(f)
        return {'success': True, 'features': features, 'error': None, 'undated': undated}

    # ── Point d'entrée ───────────────────────────────────────────────────────

    def get_active_fires(self, bbox: str, days: int = 1, source=None, empty_is_failure: bool = False) -> dict:
        """Détections des `days` × 24 dernières heures dans `bbox` (« W,S,E,N »), sources fusionnées.

        Returns:
            FeatureCollection avec `success`, `error` (si échec) et `metadata` : statut de chaque source (satellite,
            succès, nombre, raison), fenêtre (début, fin, heures), doublons exacts retirés, détections sans heure
            lisible, `partial` quand une source échoue et que l'autre répond.
        """
        try:
            days = int(days)
        except (TypeError, ValueError):
            days = 1
        days = min(max(days, 1), MAX_WINDOW_DAYS)
        wanted, refused = parse_sources(source)
        now = _utcnow()
        since = now - timedelta(days=days)
        meta = {'mode': self.mode, 'bbox': bbox, 'window_hours': days * 24,
                'window_start': since.isoformat(timespec='minutes'), 'window_end': now.isoformat(timespec='minutes'),
                'sources': {}}

        def failure(reason):
            return {'type': 'FeatureCollection', 'features': [], 'success': False, 'error': reason,
                    'metadata': {**meta, 'count': 0}}

        if refused:
            return failure(f"source FIRMS inconnue : {', '.join(refused)[:80]} (servies : {', '.join(SOURCES)})")
        if not wanted:
            return failure('aucune source FIRMS demandée')
        if not self.api_available:
            reason = "clé NASA_FIRMS_MAP_KEY absente de l'environnement de ce processus"
            meta['sources'] = {s: {'satellite': SOURCES[s], 'success': False, 'count': 0, 'error': reason} for s in wanted}
            return failure(reason)

        cache_key = f"{bbox}:{days}:{','.join(wanted)}:{int(empty_is_failure)}"
        cached = self._cache_get(cache_key)
        if cached is not None:
            return cached

        merged, seen, duplicates, undated = [], set(), 0, 0
        for src in wanted:
            r = self._fetch_source(src, bbox, since, now)
            undated += r['undated']
            ok, error = r['success'], r['error']
            if ok and not r['features'] and empty_is_failure:
                ok, error = False, EMPTY_REASON
            meta['sources'][src] = {'satellite': SOURCES[src], 'success': ok, 'count': len(r['features']) if ok else 0,
                                    'error': error}
            if not ok:
                logger.warning(f"[FIRMS] {src} en échec : {error}")
                continue
            for f in r['features']:
                p = f['properties']
                key = (p.get('satellite'), p.get('acq_date'), p.get('acq_time'), *f['geometry']['coordinates'])
                if key in seen:                 # doublon exact (même satellite, même instant, même position)
                    duplicates += 1
                    continue
                seen.add(key)
                merged.append(f)

        statuses = meta['sources'].values()
        success = any(s['success'] for s in statuses)
        meta.update({'count': len(merged), 'duplicates_removed': duplicates, 'undated_dropped': undated,
                     'partial': success and not all(s['success'] for s in statuses)})
        result = {'type': 'FeatureCollection', 'features': merged, 'success': success,
                  'error': None if success else '; '.join(f"{src} : {s['error']}" for src, s in meta['sources'].items()),
                  'metadata': meta}
        if success and not meta['partial']:
            self._cache_put(cache_key, result)
        logger.info(f"[FIRMS] {len(merged)} détections ({', '.join(wanted)}, {days * 24} h)"
                    + ('' if success else f" — échec : {result['error']}"))
        return result

    # ── Cache ────────────────────────────────────────────────────────────────

    def _cache_get(self, cache_key: str) -> Optional[dict]:
        if self.cache_manager:
            try:
                entry = self.cache_manager.get(source="firms", identifier=cache_key)
                if entry:
                    return entry['data']['geojson']
            except Exception as e:
                logger.debug(f"[FIRMS] CacheManager illisible : {e}")
        with self._cache_lock:
            self._cleanup_expired_entries()
            cached = self._cache.get(cache_key)
            if cached and (time.time() - cached['timestamp']) < self._cache_ttl:
                self._cache.move_to_end(cache_key)
                return cached['data']
        return None

    def _cache_put(self, cache_key: str, result: dict):
        if self.cache_manager:
            try:
                self.cache_manager.set(source="firms", identifier=cache_key,
                                       data={'geojson': result, 'cached_time': time.time()},
                                       ttl_hours=self._cache_ttl / 3600)
            except Exception as e:
                logger.debug(f"[FIRMS] CacheManager non écrit : {e}")
        self._store_in_cache(cache_key, result)

    def _store_in_cache(self, cache_key: str, geojson: dict):
        """Stocke un résultat dans le cache avec gestion LRU et TTL."""
        with self._cache_lock:
            self._cleanup_expired_entries()
            if cache_key in self._cache:
                del self._cache[cache_key]
            self._cache[cache_key] = {'data': geojson, 'timestamp': time.time()}
            if len(self._cache) > self._cache_max_size:
                del self._cache[next(iter(self._cache))]
            self._update_memory_usage()

    def _cleanup_expired_entries(self):
        """Nettoie les entrées expirées du cache."""
        current_time = time.time()
        for key in [k for k, e in self._cache.items() if current_time - e['timestamp'] > self._cache_ttl]:
            del self._cache[key]

    def _update_memory_usage(self):
        """Estimation grossière de la mémoire occupée par le cache."""
        self._memory_usage = sum(len(str(e['data'])) for e in self._cache.values())

    def get_cache_stats(self) -> dict:
        """Retourne les statistiques du cache."""
        with self._cache_lock:
            return {
                'total_entries': len(self._cache),
                'max_entries': self._cache_max_size,
                'memory_usage_bytes': self._memory_usage,
                'ttl_seconds': self._cache_ttl,
                'oldest_entry_age': self._get_oldest_entry_age()
            }

    def _get_oldest_entry_age(self) -> float:
        """Retourne l'âge de l'entrée la plus ancienne en secondes."""
        if not self._cache:
            return 0.0
        return time.time() - min(entry['timestamp'] for entry in self._cache.values())

    def clear_cache(self):
        """Nettoie complètement le cache."""
        with self._cache_lock:
            self._cache.clear()
            self._memory_usage = 0
        logger.info("[FIRMS] Cache FIRMS vidé")

    def get_health(self) -> dict:
        """Retourne l'etat du service FIRMS."""
        return {
            'map_key_configured': self.api_available,
            'mode': self.mode,
            'default_sources': list(DEFAULT_SOURCES),
            'cache_entries': len(self._cache),
            'cache_stats': self.get_cache_stats()
        }
