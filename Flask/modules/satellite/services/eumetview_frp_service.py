"""
Points chauds EUMETView : Sentinel-3A et 3B SLSTR, MTG FCI (puissance radiative des feux, FRP), sans clé.

Audit satellite de décembre 2026, 0.9 (§ 7.3 et 7.5) : source thermique européenne, indépendante de la NASA. Elle est
servie à part et n'est jamais additionnée à FIRMS. Un point chaud SLSTR peut être un feu, une torchère de gaz ou un
volcan (description de la couche par EUMETSAT) : le panneau dit « point chaud », pas « feu ».

Lecture du WFS d'EUMETView (`view.eumetsat.int/geoserver/ows`), essayée sur des données réelles le 08/12/2026 :
- **Heure d'observation : `Datetime`** (UTC, sans suffixe ; « 2026-12-08T07:46:12 » pour SLSTR, « 2026-12-08 20:02:26 »
  pour MTG). L'angle zénithal solaire calculé à cette heure retrouve celui que publie le produit (`SZA`) à 0,1° près en
  moyenne, sur 7 606 détections SLSTR de 24 h. `time`, l'heure du granule qui indexe la couche, la précède d'une orbite
  (98 à 102 min) pour 6 149 d'entre elles et la suit de 5 min au plus pour les autres : la requête porte sur `time`
  élargi de 110 min, et la fenêtre se compte sur `Datetime`.
- **Emprise** : `BBOX(geom, …)` sans système de référence lit l'emprise en latitude, longitude (essai : l'emprise demandée
  en longitude 10 à 40° est revenue en latitude 10 à 12°) ; avec `'EPSG:4326'`, en longitude, latitude. Il est toujours
  donné.
- **Ordre et plafond** : `sortBy=time D` sert les granules les plus récents d'abord. Une réponse qui atteint le plafond
  ne couvre pas toute la fenêtre : elle le dit (`truncated`, et l'heure du plus ancien granule servi), et son nombre de
  détections n'est qu'un minimum.
- **Volumes et délais** : SLSTR, 2 939 (3A) et 4 667 (3B) détections en 24 h dans le monde, dernier granule servi 3 h 26
  après son heure ; MTG, 7 525 détections en une heure sur le disque (de nuit), délai de 20 min.

MTG est géostationnaire, à 0° de longitude : au-delà de 81,3° de distance angulaire de ce point (arccos du rapport du
rayon terrestre à celui de l'orbite), la Terre n'est pas visible. Une emprise entièrement hors du disque est refusée,
sans requête, avec cette raison : zéro y serait structurel, pas une mesure. Le produit MTG est au statut
« démonstration » (LSA SAF, § 7.5 de l'audit) : le panneau l'affiche.

Échecs (règle 4 du projet) : réseau, HTTP, réponse qui n'est pas une collection GeoJSON (une exception GeoServer arrive en
XML) donnent `success: False` et la raison, par satellite ; un satellite en échec n'empêche pas l'autre (`partial`).
Une valeur absente reste absente : FRP, incertitude ou confiance non publiées valent None, jamais 0. Une détection sans
heure d'observation lisible est écartée et comptée.

Attributions (§ 7.5) : « Contains modified Copernicus Sentinel data [année] » (Sentinel-3), « Contains modified EUMETSAT
data [année] » (MTG), avec l'année des détections servies.
"""

import logging
import math
import re
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Optional

logger = logging.getLogger(__name__)

WFS_URL = 'https://view.eumetsat.int/geoserver/ows'
TIMEOUT_S = 60
CACHE_TTL_S = 300               # MTG se renouvelle toutes les 10 min, SLSTR à chaque granule
CACHE_MAX = 64
HEALTH_TTL_S = 600

EARTH_RADIUS_KM = 6378.137
GEO_ORBIT_RADIUS_KM = 42164.0
DISK_LIMIT_DEG = math.degrees(math.acos(EARTH_RADIUS_KM / GEO_ORBIT_RADIUS_KM))   # ≈ 81,3°

# Produits servis. `layers` : (code, nom de la couche WFS, satellite). `granule_lead` : avance possible de `time` sur
# l'heure d'observation (mesurée, voir plus haut), dont la requête élargit la fenêtre.
PRODUCTS = {
    'slstr': {
        'label': 'Sentinel-3 SLSTR',
        'layers': (('S3A', 'copernicus:sentinel3a_slstr_level2_frp', 'Sentinel-3A'),
                   ('S3B', 'copernicus:sentinel3b_slstr_level2_frp', 'Sentinel-3B')),
        'default_hours': 24, 'max_hours': 48,
        'granule_lead': timedelta(minutes=110),
        'max_features': 20000,
        'status': 'operational',
        'disk_center_lon': None,
        'health_hours': 12,
        'attribution': 'Contains modified Copernicus Sentinel data {year} · EUMETSAT (EUMETView)',
    },
    'mtg': {
        'label': 'MTG FCI',
        'layers': (('MTG', 'mtg_fd:frp', 'MTG FCI (0°)'),),
        'default_hours': 1, 'max_hours': 3,
        'granule_lead': timedelta(minutes=15),
        'max_features': 10000,
        'status': 'demonstration',
        'disk_center_lon': 0.0,
        'health_hours': 1,
        'attribution': 'Contains modified EUMETSAT data {year} · MTG FRP (LSA SAF, demonstration) · EUMETView',
    },
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _iso(t: Optional[datetime]) -> Optional[str]:
    return t.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ') if t else None


def observed_at(raw) -> Optional[datetime]:
    """`Datetime` du WFS (« 2026-12-08T07:46:12 » ou « 2026-12-08 20:02:26 », UTC) → datetime UTC, ou None."""
    s = str(raw or '').strip()
    if not s:
        return None
    s = s.replace(' ', 'T', 1)
    if s.endswith('Z'):
        s = s[:-1]
    try:
        t = datetime.fromisoformat(s)
    except ValueError:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return t.astimezone(timezone.utc)


def _num(v) -> Optional[float]:
    """Nombre publié, ou None (absent, non numérique, non fini) : jamais 0 à la place."""
    if v is None or isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def parse_bbox(bbox) -> Optional[tuple]:
    """« W,S,E,N » (forme normalisée des routes) ou 4 nombres → (w, s, e, n), ou None."""
    try:
        parts = bbox.split(',') if isinstance(bbox, str) else list(bbox)
        w, s, e, n = (float(p) for p in parts)
    except (TypeError, ValueError, AttributeError):
        return None
    if not all(math.isfinite(v) for v in (w, s, e, n)):
        return None
    if not (-180 <= w < e <= 180 and -90 <= s < n <= 90):
        return None
    return w, s, e, n


def outside_disk(bbox: tuple, center_lon: float) -> bool:
    """Vrai si toute l'emprise est hors du disque visible d'un satellite géostationnaire placé à `center_lon`.

    Le point de l'emprise le plus proche du point sous le satellite (latitude 0) est celui qui borne la latitude et la
    longitude relatives vers 0 : cos(distance) = cos(lat) × cos(Δlon), maximal pour |lat| et |Δlon| minimaux."""
    w, s, e, n = bbox
    lat = min(max(0.0, s), n)
    dlon = min(max(0.0, w - center_lon), e - center_lon)
    dlon = abs((dlon + 180.0) % 360.0 - 180.0)
    cos_d = math.cos(math.radians(lat)) * math.cos(math.radians(dlon))
    return math.degrees(math.acos(max(-1.0, min(1.0, cos_d)))) > DISK_LIMIT_DEG


def _fmt(v: float) -> str:
    return format(v, '.4f').rstrip('0').rstrip('.')


def _exception_text(text: str) -> str:
    """Texte d'une exception GeoServer (XML), sinon le début de la réponse, sur une ligne."""
    m = re.search(r'<ows:ExceptionText>(.*?)</ows:ExceptionText>', text or '', re.S)
    s = m.group(1) if m else (text or 'vide')
    return ' '.join(s.split())[:160]


class EUMETViewFRPService:
    """Points chauds SLSTR (Sentinel-3A, 3B) et MTG, lus sur le WFS d'EUMETView."""

    def __init__(self):
        self._cache = OrderedDict()
        self._lock = threading.Lock()
        self._health = None

    # ── Requête d'une couche WFS ─────────────────────────────────────────────

    def _request(self, typename: str, bbox: Optional[tuple], since_query: datetime, count: int) -> tuple:
        """Un GetFeature → (liste des features brutes, None) ou (None, raison)."""
        import requests
        cql = f"time AFTER {_iso(since_query)}"
        if bbox is not None:
            w, s, e, n = bbox
            cql = f"BBOX(geom,{_fmt(w)},{_fmt(s)},{_fmt(e)},{_fmt(n)},'EPSG:4326') AND " + cql
        params = {'service': 'WFS', 'version': '2.0.0', 'request': 'GetFeature', 'typeNames': typename,
                  'outputFormat': 'application/json', 'count': str(count), 'sortBy': 'time D', 'CQL_FILTER': cql}
        try:
            resp = requests.get(WFS_URL, params=params, timeout=TIMEOUT_S)
        except Exception as e:
            return None, ' '.join(f"{e.__class__.__name__} : {e}".split())[:200]
        if resp.status_code != 200:
            return None, f"HTTP {resp.status_code} : {_exception_text(resp.text)}"
        try:
            data = resp.json()
        except ValueError:
            return None, 'réponse WFS qui n\'est pas du GeoJSON : ' + _exception_text(resp.text)
        if not isinstance(data, dict) or not isinstance(data.get('features'), list):
            return None, 'réponse WFS sans liste de détections'
        return data['features'], None

    @staticmethod
    def _feature(raw: dict, product: str, satellite: str) -> Optional[dict]:
        """Feature WFS → feature servie (champs publiés, None quand absents), ou None si sa position est illisible."""
        if not isinstance(raw, dict):
            return None
        coords = (raw.get('geometry') or {}).get('coordinates') or []
        lon, lat = (_num(coords[0]), _num(coords[1])) if len(coords) >= 2 else (None, None)
        if lon is None or lat is None or not (-180 <= lon <= 180 and -90 <= lat <= 90):
            return None
        p = raw.get('properties') or {}
        t = observed_at(p.get('Datetime'))
        props = {
            'product': product,
            'satellite': satellite,
            'observed_at': _iso(t),
            'frp': _num(p.get('FRP')),              # MW
            'frp_err': _num(p.get('FRPerr')),       # MW, incertitude publiée par le produit
            'confidence': _num(p.get('Confidence')),
            'sza': _num(p.get('SZA')),
        }
        if 'UsedChannel' in p:                      # SLSTR : canal de la mesure (S7, ou F1 quand S7 sature)
            props['channel'] = p.get('UsedChannel') or None
        for src, dst in (('BT', 'bt_k'), ('BT_mir_k', 'bt_mir_k'), ('BT_tir_k', 'bt_tir_k')):
            if src in p:
                props[dst] = _num(p.get(src))
        return {'type': 'Feature', 'geometry': {'type': 'Point', 'coordinates': [lon, lat]}, 'properties': props}

    def _fetch_layer(self, spec: dict, typename: str, satellite: str, product: str, bbox: tuple, since: datetime,
                     now: datetime) -> dict:
        count = spec['max_features']
        raw, error = self._request(typename, bbox, since - spec['granule_lead'], count)
        status = {'satellite': satellite, 'layer': typename, 'success': error is None, 'count': 0, 'error': error,
                  'latest_observation': None, 'truncated': False, 'undated_dropped': 0, 'invalid_dropped': 0}
        if error is not None:
            return {'status': status, 'features': []}
        kept, latest = [], None
        for item in raw:
            f = self._feature(item, product, satellite)
            if f is None:
                status['invalid_dropped'] += 1
                continue
            t = observed_at(f['properties']['observed_at'])
            if t is None:
                status['undated_dropped'] += 1
                continue
            if since <= t <= now:
                kept.append(f)
                latest = t if latest is None or t > latest else latest
        status['count'] = len(kept)
        status['latest_observation'] = _iso(latest)
        if len(raw) >= count:
            # Plafond atteint : les granules les plus anciens de la fenêtre manquent ; le nombre est un minimum
            granules = [observed_at((item.get('properties') or {}).get('time')) for item in raw if isinstance(item, dict)]
            granules = [g for g in granules if g is not None]
            status['truncated'] = True
            status['granules_since'] = _iso(min(granules)) if granules else None
        return {'status': status, 'features': kept}

    # ── Point d'entrée ───────────────────────────────────────────────────────

    def get_hotspots(self, product: str, bbox, hours=None, empty_is_failure: bool = False) -> dict:
        """Points chauds de `product` ('slstr' ou 'mtg') observés dans les `hours` dernières heures dans `bbox`.

        Returns:
            {'type': 'FeatureCollection', 'features', 'success', 'error', 'metadata'} ; `metadata.satellites` donne,
            par satellite, succès, nombre, raison, dernière observation servie, plafond atteint.
        """
        spec = PRODUCTS.get(product)
        now = _utcnow()
        meta = {'product': product, 'satellites': {}}

        def failure(reason, **extra):
            meta.update(extra)
            meta['count'] = 0
            return {'type': 'FeatureCollection', 'features': [], 'success': False, 'error': reason, 'metadata': meta}

        if spec is None:
            return failure(f"produit inconnu : {str(product)[:40]} (servis : {', '.join(PRODUCTS)})")
        box = parse_bbox(bbox)
        if box is None:
            return failure('emprise invalide (W,S,E,N attendus, W < E et S < N)')
        try:
            hours = int(hours) if hours is not None else spec['default_hours']
        except (TypeError, ValueError):
            hours = spec['default_hours']
        hours = min(max(hours, 1), spec['max_hours'])
        since = now - timedelta(hours=hours)
        meta.update({'label': spec['label'], 'status': spec['status'], 'bbox': ','.join(_fmt(v) for v in box),
                     'window_hours': hours, 'window_start': _iso(since), 'window_end': _iso(now),
                     'attribution': spec['attribution'].format(year=now.year)})

        center = spec['disk_center_lon']
        if center is not None and outside_disk(box, center):
            return failure(f"emprise hors du disque de {spec['label']} : satellite géostationnaire à {center:g}° de "
                           f"longitude, Terre invisible au-delà de {DISK_LIMIT_DEG:.1f}° de distance angulaire ; "
                           "aucune détection possible ici, ce n'est pas une mesure", outside_disk=True)

        key = f"{product}:{meta['bbox']}:{hours}:{int(empty_is_failure)}"
        cached = self._cache_get(key)
        if cached is not None:
            return cached

        merged = []
        for code, typename, satellite in spec['layers']:
            r = self._fetch_layer(spec, typename, satellite, product, box, since, now)
            st = r['status']
            if st['success'] and not r['features'] and empty_is_failure:
                st.update({'success': False, 'error': "aucune détection sur l'emprise : zéro n'y est pas une mesure"})
            meta['satellites'][code] = st
            if not st['success']:
                logger.warning(f"[EUMETView] {typename} en échec : {st['error']}")
                continue
            merged.extend(r['features'])

        statuses = meta['satellites'].values()
        success = any(s['success'] for s in statuses)
        meta.update({'count': len(merged), 'partial': success and not all(s['success'] for s in statuses),
                     'truncated': any(s.get('truncated') for s in statuses)})
        result = {'type': 'FeatureCollection', 'features': merged, 'success': success,
                  'error': None if success else '; '.join(f"{s['satellite']} : {s['error']}" for s in statuses),
                  'metadata': meta}
        if success and not meta['partial']:
            self._cache_put(key, result)
        logger.info(f"[EUMETView] {product} : {len(merged)} détections ({hours} h)"
                    + ('' if success else f" — échec : {result['error']}"))
        return result

    # ── Santé : dernière détection servie par couche ─────────────────────────

    def get_health(self) -> dict:
        """Dernière observation servie dans le monde par chaque couche, avec son âge en minutes.

        Le WFS trie par granule (`time`), pas par observation : `sortBy=Datetime` rend le même ordre (essai du
        08/12/2026), et l'observation la plus récente peut venir d'un granule plus ancien, observé jusqu'à une orbite
        après son heure. D'où deux requêtes : le dernier granule servi sur la fenêtre `health_hours`, puis les détections
        des granules qui peuvent contenir une observation plus récente (`granule_lead` avant lui), dont on garde la plus
        récente. Une couche sans granule sur sa fenêtre est muette (`success: False`) : sur le monde entier, zéro n'est
        pas une mesure. Mis en cache 10 min."""
        with self._lock:
            if self._health and time.time() - self._health[0] < HEALTH_TTL_S:
                return self._health[1]
        now = _utcnow()
        jobs = [(code, product, spec, typename, satellite) for product, spec in PRODUCTS.items()
                for code, typename, satellite in spec['layers']]
        # Les couches sont indépendantes : interrogées en parallèle (≈ 9 s en série, mesuré le 08/12/2026).
        with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
            entries = list(pool.map(lambda j: self._layer_health(*j[1:], now), jobs))
        layers = {job[0]: entry for job, entry in zip(jobs, entries)}
        health = {'success': True, 'checked_at': _iso(now), 'layers': layers}
        with self._lock:
            self._health = (time.time(), health)
        return health

    def _layer_health(self, product: str, spec: dict, typename: str, satellite: str, now: datetime) -> dict:
        entry = {'product': product, 'satellite': satellite, 'status': spec['status'], 'success': False,
                 'window_hours': spec['health_hours'], 'latest_observation': None, 'age_minutes': None,
                 'error': None}
        raw, error = self._request(typename, None, now - timedelta(hours=spec['health_hours']), 1)
        first = raw[0] if raw and isinstance(raw[0], dict) else None
        granule = observed_at((first.get('properties') or {}).get('time')) if first else None
        if error is None and granule is not None:
            raw, error = self._request(typename, None, granule - spec['granule_lead'], spec['max_features'])
        if error is not None:
            entry['error'] = error
            return entry
        times = [observed_at((f.get('properties') or {}).get('Datetime')) for f in (raw or [])
                 if isinstance(f, dict)] if granule is not None else []
        times = [t for t in times if t is not None and t <= now]
        if not times:
            entry['error'] = (f"aucune détection servie dans le monde en {spec['health_hours']} h : "
                              "couche muette (zéro n'y est pas une mesure)")
            return entry
        latest = max(times)
        entry.update({'success': True, 'latest_observation': _iso(latest),
                      'age_minutes': round((now - latest).total_seconds() / 60)})
        return entry

    # ── Cache ────────────────────────────────────────────────────────────────

    def _cache_get(self, key: str) -> Optional[dict]:
        with self._lock:
            hit = self._cache.get(key)
            if hit and time.time() - hit[0] < CACHE_TTL_S:
                self._cache.move_to_end(key)
                return hit[1]
            if hit:
                del self._cache[key]
        return None

    def _cache_put(self, key: str, result: dict):
        with self._lock:
            self._cache[key] = (time.time(), result)
            self._cache.move_to_end(key)
            while len(self._cache) > CACHE_MAX:
                self._cache.popitem(last=False)
