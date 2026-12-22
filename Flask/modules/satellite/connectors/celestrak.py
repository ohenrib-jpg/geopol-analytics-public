"""
CelesTrak Connector — EMMA Intelligence Platform
Positions et TLE des satellites actifs (ISS, Starlink, constellations militaires).

Source : https://celestrak.org (public, TLE files)
- Pas d'auth, pas de quota officiel
- Recommandation CelesTrak : 1 fetch max par heure par catalogue
- QuotaBudgetTracker : budget 20/j pour 'celestrak' (marge)

Catalogues utilisés :
  - ISS (Zarya)              : 1 satellite
  - Starlink                 : ~6000 satellites (telecom coverage)
  - OneWeb                   : ~600 (alternative broadband)
  - Active satellites        : ~3000 (tous actifs)
  - Military / Classified    : (NON inclus — en orbite mais non catalogués publiquement)

Output GeoJSON : positions calculées à l'instant T via propagateur SGP4 simplifié.
Fallback si sgp4 non dispo : coordonnées sous-satellite estimées.
"""

import logging
import urllib.request
import urllib.error
import json
import math
from datetime import datetime, timezone
from typing import Dict, List, Any, Optional, Tuple

logger = logging.getLogger(__name__)

# ── Config ────────────────────────────────────────────────────────────────────
_CELESTRAK_BASE = 'https://celestrak.org'
_GP_FORMAT      = 'JSON'   # GP elements en JSON (plus simple que TLE texte)
_CACHE_TTL      = 3600     # 1h — positions recalculées à chaque accès depuis TLE
_TLE_CACHE_TTL  = 7200     # TLE eux-mêmes valables 2h
_TIMEOUT        = 20

# Catalogues disponibles : { nom_interne: (gp_name, url_path, max_sats) }
_CATALOGS = {
    'iss':        ('ISS (ZARYA)', '/SOCRATES/query.php', 1),   # special
    'starlink':   ('STARLINK',   '/SATCAT/groups/starlink.txt', 500),
    'oneweb':     ('ONEWEB',     '/SATCAT/groups/oneweb.txt',   300),
    'active':     ('Active',     '/SATCAT/groups/active.txt',   200),
}

# GP endpoint JSON (groupe par groupe)
_GP_BASE = 'https://celestrak.org/SOCRATES/query.php'
_GP_JSON_TMPL = 'https://celestrak.org/GP/query?GROUP={group}&FORMAT=JSON'

# Groupes GP disponibles
_GP_GROUPS = {
    'iss':      'stations',    # GP group name pour l'ISS
    'starlink': 'starlink',
    'oneweb':   'oneweb',
    'active':   'active',
}

try:
    import sgp4.earth_gravity  # noqa
    from sgp4.api import Satrec, jday
    _SGP4_AVAILABLE = True
    logger.debug('[CELESTRAK] sgp4 disponible — propagation précise activée')
except ImportError:
    _SGP4_AVAILABLE = False
    logger.info('[CELESTRAK] sgp4 non installé — positions approchées uniquement')

# ── Intégration QuotaBudgetTracker ───────────────────────────────────────────
try:
    from Flask.lib.quota_tracker import quota_tracker as _quota_tracker
    _QUOTA_AVAILABLE = True
except ImportError:
    _quota_tracker = None   # type: ignore
    _QUOTA_AVAILABLE = False


class CeleTrakConnector:
    """
    Connecteur CelesTrak — TLE + positions satellites.
    Non-bloquant, quota-aware, fallback statique.
    """

    # Plus de positions statiques — retourne GeoJSON vide si API indisponible

    def __init__(self):
        self._tle_cache: Dict[str, Any] = {}        # {group: {'tle': [...], 'ts': datetime}}
        self._positions_cache: Dict[str, Any] = {}  # {group: {'geojson': ..., 'ts': datetime}}

    # ── API publique ──────────────────────────────────────────────────────────

    def get_positions_geojson(
        self,
        group: str = 'iss',
        max_sats: int = 100,
    ) -> Dict[str, Any]:
        """
        Retourne les positions actuelles d'un groupe de satellites en GeoJSON.

        Args:
            group:    'iss' | 'starlink' | 'oneweb' | 'active'
            max_sats: limite de features retournées
        """
        if group not in _GP_GROUPS:
            group = 'iss'

        # Cache positions (calculées depuis TLE) — durée courte
        cached = self._positions_cache.get(group)
        if cached and (datetime.utcnow() - cached['ts']).total_seconds() < 120:
            return cached['geojson']

        # Récupérer les éléments orbitaux
        elements = self._get_gp_elements(group, max_sats)
        if not elements:
            logger.info('[CELESTRAK] Fallback statique pour %s', group)
            geojson = self._static_geojson(group)
        else:
            positions = self._compute_positions(elements, max_sats)
            geojson = self._to_geojson(positions, group)

        self._positions_cache[group] = {'geojson': geojson, 'ts': datetime.utcnow()}
        return geojson

    def get_iss_geojson(self) -> Dict[str, Any]:
        """Shortcut : position de l'ISS uniquement."""
        return self.get_positions_geojson(group='iss', max_sats=1)

    def get_starlink_geojson(self, max_sats: int = 200) -> Dict[str, Any]:
        """Positions Starlink (sous-ensemble limité)."""
        return self.get_positions_geojson(group='starlink', max_sats=max_sats)

    # ── Fetch GP elements (JSON) ──────────────────────────────────────────────

    def _get_gp_elements(self, group: str, max_sats: int) -> Optional[List[Dict]]:
        """Récupère les éléments orbitaux depuis le cache ou l'API CelesTrak."""
        cached = self._tle_cache.get(group)
        if cached and (datetime.utcnow() - cached['ts']).total_seconds() < _TLE_CACHE_TTL:
            return cached['data']

        # Vérifier quota
        if _QUOTA_AVAILABLE and _quota_tracker:
            if not _quota_tracker.can_request('celestrak'):
                logger.warning('[CELESTRAK] Budget daily épuisé — utilisation cache/statique')
                return cached['data'] if cached else None

        gp_group = _GP_GROUPS.get(group, group)
        url = _GP_JSON_TMPL.format(group=gp_group)

        try:
            req = urllib.request.Request(
                url,
                headers={'User-Agent': 'EMMA-GEOPOL/1.0', 'Accept': 'application/json'}
            )
            with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:
                data = json.loads(resp.read().decode())

            if not isinstance(data, list) or not data:
                return None

            if _QUOTA_AVAILABLE and _quota_tracker:
                _quota_tracker.record_request('celestrak')

            elements = data[:max_sats]
            self._tle_cache[group] = {'data': elements, 'ts': datetime.utcnow()}
            logger.info('[CELESTRAK] %d éléments GP récupérés pour groupe=%s', len(elements), group)
            return elements

        except Exception as exc:
            logger.debug('[CELESTRAK] Erreur fetch GP: %s', exc)
            return cached['data'] if cached else None

    # ── Propagation SGP4 ─────────────────────────────────────────────────────

    def _compute_positions(self, elements: List[Dict], max_sats: int) -> List[Dict]:
        """Calcule les positions sub-satellite à l'instant actuel."""
        positions = []
        now = datetime.now(timezone.utc)

        for elem in elements[:max_sats]:
            try:
                if _SGP4_AVAILABLE:
                    pos = self._sgp4_position(elem, now)
                else:
                    pos = self._approx_position(elem, now)
                if pos:
                    positions.append(pos)
            except Exception:
                continue

        return positions

    @staticmethod
    def _sgp4_position(elem: Dict, now: datetime) -> Optional[Dict]:
        """Propagation précise via sgp4."""
        try:
            sat = Satrec.twoline2rv(elem['TLE_LINE1'], elem['TLE_LINE2'])
            yr, mo, dy = now.year, now.month, now.day
            hr, mn, sc = now.hour, now.minute, now.second + now.microsecond / 1e6
            jd, fr = jday(yr, mo, dy, hr, mn, sc)
            e, r, v = sat.sgp4(jd, fr)
            if e != 0:
                return None
            # Convertir TEME (km) → lat/lng/alt
            x, y, z = r
            alt_km = math.sqrt(x*x + y*y + z*z) - 6371.0
            lat    = math.degrees(math.atan2(z, math.sqrt(x*x + y*y)))
            lng    = math.degrees(math.atan2(y, x)) - (now.hour * 15 + now.minute * 0.25)
            lng    = (lng + 180) % 360 - 180
            return {
                'name':    elem.get('OBJECT_NAME', 'Unknown'),
                'norad':   elem.get('NORAD_CAT_ID'),
                'lat':     round(lat, 4),
                'lng':     round(lng, 4),
                'alt_km':  round(alt_km, 1),
                'inc_deg': float(elem.get('INCLINATION', 0)),
                'type':    elem.get('OBJECT_TYPE', 'payload').lower(),
            }
        except Exception:
            return None

    @staticmethod
    def _approx_position(elem: Dict, now: datetime) -> Optional[Dict]:
        """Position approchée sans sgp4 (précision ~200 km, suffit pour viz)."""
        try:
            # Utiliser RAAN + inclinaison pour estimer la position
            inc  = float(elem.get('INCLINATION', 0))
            raan = float(elem.get('RA_OF_ASC_NODE', 0))
            # Position approchée basée sur l'heure UTC (rotation Terre)
            earth_rot = (now.hour * 15 + now.minute * 0.25 + now.second / 240) % 360
            lng = (raan - earth_rot + 180) % 360 - 180
            lat = inc * math.sin(math.radians(raan + earth_rot)) * 0.8
            lat = max(-inc, min(inc, lat))
            return {
                'name':    elem.get('OBJECT_NAME', 'Unknown'),
                'norad':   elem.get('NORAD_CAT_ID'),
                'lat':     round(lat, 2),
                'lng':     round(lng, 2),
                'alt_km':  round(float(elem.get('SEMIMAJOR_AXIS', 6921)) - 6371, 1),
                'inc_deg': inc,
                'type':    elem.get('OBJECT_TYPE', 'payload').lower(),
                'approx':  True,
            }
        except Exception:
            return None

    # ── Helpers ───────────────────────────────────────────────────────────────

    @staticmethod
    def _to_geojson(positions: List[Dict], group: str) -> Dict:
        features = []
        colors = {'station': '#FFD700', 'starlink': '#44CCFF', 'default': '#BB88FF'}
        for p in positions:
            color = colors.get(p.get('type', ''), colors['default'])
            features.append({
                'type': 'Feature',
                'geometry': {
                    'type': 'Point',
                    'coordinates': [p['lng'], p['lat'], p.get('alt_km', 0)],
                },
                'properties': {
                    'name':    p.get('name', ''),
                    'norad':   p.get('norad'),
                    'alt_km':  p.get('alt_km'),
                    'inc_deg': p.get('inc_deg'),
                    'type':    p.get('type', 'payload'),
                    'color':   color,
                    'approx':  p.get('approx', False),
                    'source':  'CelesTrak',
                    'group':   group,
                },
            })
        return {
            'type': 'FeatureCollection',
            'features': features,
            'meta': {
                'count':      len(features),
                'group':      group,
                'fetched_at': datetime.utcnow().isoformat() + 'Z',
                'source':     'CelesTrak GP elements',
                'sgp4':       _SGP4_AVAILABLE,
            },
        }

    def _static_geojson(self, group: str) -> Dict:
        """Retourne GeoJSON vide — plus de positions statiques."""
        return self._to_geojson([], group)

    def health_check(self) -> Dict[str, Any]:
        try:
            url = _GP_JSON_TMPL.format(group='stations')
            req = urllib.request.Request(url, headers={'User-Agent': 'EMMA-GEOPOL/1.0'})
            with urllib.request.urlopen(req, timeout=8) as resp:
                return {'status': 'ok', 'http': resp.status, 'sgp4': _SGP4_AVAILABLE}
        except Exception as exc:
            return {'status': 'offline', 'error': str(exc), 'sgp4': _SGP4_AVAILABLE}


# Singleton global
celestrak_connector = CeleTrakConnector()
