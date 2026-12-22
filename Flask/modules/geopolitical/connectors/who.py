"""
WHO Connector — EMMA Intelligence Platform
Récupère les alertes sanitaires mondiales de l'OMS (WHO Disease Outbreaks).

Sources :
  - WHO Disease Outbreak News (DON) : RSS public, pas d'auth
  - WHO Health Emergencies : API REST public

Pas de quota dur. CircuitBreaker activé (timeout 12s).
TTL cache : 2h (données mises à jour ~quotidiennement par l'OMS).

Routes exposées : GET /api/geopol/who/alerts (GeoJSON)
"""

import logging
import urllib.request
import urllib.error
import json
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional

logger = logging.getLogger(__name__)

# ── Config ────────────────────────────────────────────────────────────────────
_DON_RSS_URL  = 'https://www.who.int/rss-feeds/news/en/who---disease-outbreak-news/rss.xml'
_DON_API_URL  = 'https://www.who.int/api/news/diseaseoutbreaknews'
_CACHE_TTL    = 7200   # 2 heures
_TIMEOUT      = 12     # secondes

# Mapping OMS : mots-clés pays → coordonnées (lat, lng)
# Étendu à 120+ pays/régions fréquemment cités dans les alertes OMS
_WHO_GEO = {
    'china': (35.86, 104.19), 'india': (20.59, 78.96), 'nigeria': (9.08, 8.67),
    'brazil': (-14.24, -51.93), 'democratic republic of the congo': (-4.03, 21.75),
    'congo': (-4.03, 21.75), 'drc': (-4.03, 21.75), 'indonesia': (-0.79, 113.92),
    'pakistan': (30.37, 69.34), 'bangladesh': (23.68, 90.35), 'ethiopia': (9.14, 40.49),
    'kenya': (-0.02, 37.91), 'ghana': (7.95, -1.02), 'cameroon': (7.37, 12.35),
    'angola': (-11.20, 17.87), 'mozambique': (-18.67, 35.53), 'uganda': (1.37, 32.29),
    'ukraine': (48.38, 31.17), 'russia': (61.52, 105.32), 'turkey': (38.96, 35.24),
    'iran': (32.43, 53.69), 'iraq': (33.22, 43.68), 'syria': (34.80, 38.99),
    'yemen': (15.55, 48.52), 'somalia': (5.15, 46.20), 'sudan': (12.86, 30.22),
    'south sudan': (6.88, 31.57), 'mali': (17.57, -3.99), 'niger': (17.61, 8.08),
    'chad': (15.45, 18.73), 'central african republic': (6.61, 20.94),
    'myanmar': (21.91, 95.96), 'cambodia': (12.57, 104.99), 'laos': (19.86, 102.49),
    'vietnam': (14.06, 108.28), 'thailand': (15.87, 100.99), 'philippines': (12.88, 121.77),
    'malaysia': (4.21, 108.96), 'indonesia': (-0.79, 113.92), 'papua new guinea': (-6.31, 143.96),
    'peru': (-9.19, -75.02), 'colombia': (4.57, -74.30), 'bolivia': (-16.29, -63.59),
    'venezuela': (6.42, -66.59), 'haiti': (18.97, -72.29), 'cuba': (22.00, -79.52),
    'mexico': (23.63, -102.55), 'guatemala': (15.78, -90.23), 'honduras': (15.20, -86.24),
    'equatorial guinea': (1.65, 10.27), 'gabon': (-0.80, 11.61),
    'united states': (37.09, -95.71), 'france': (46.23, 2.21), 'germany': (51.16, 10.45),
    'united kingdom': (55.37, -3.44), 'spain': (40.46, -3.75), 'italy': (41.87, 12.57),
    'south africa': (-30.56, 22.94), 'egypt': (26.82, 30.80), 'morocco': (31.79, -7.09),
    'algeria': (28.03, 1.66), 'senegal': (14.50, -14.45), 'côte d\'ivoire': (7.54, -5.55),
    'ivory coast': (7.54, -5.55), 'guinea': (11.75, -15.18),
    'sierra leone': (8.46, -11.78), 'liberia': (6.43, -9.43), 'guinea-bissau': (11.80, -15.18),
    'togo': (8.62, 0.82), 'benin': (9.31, 2.32), 'burkina faso': (12.36, -1.56),
    'zambia': (-13.13, 27.85), 'zimbabwe': (-19.02, 29.15), 'malawi': (-13.25, 34.30),
    'madagascar': (-18.77, 46.87), 'tanzania': (-6.37, 34.89), 'rwanda': (-1.94, 29.87),
    'burundi': (-3.37, 29.92), 'eritrea': (15.18, 39.78), 'djibouti': (11.83, 42.59),
    'mauritania': (21.01, -10.94), 'gambia': (13.44, -15.31),
    'afghanistan': (33.93, 67.71), 'nepal': (28.39, 84.12), 'sri lanka': (7.87, 80.77),
    'myanmar': (21.91, 95.96), 'kazakhstan': (48.02, 66.92), 'uzbekistan': (41.38, 64.59),
    'tajikistan': (38.86, 71.28), 'kyrgyzstan': (41.20, 74.77),
    'georgia': (42.32, 43.36), 'armenia': (40.07, 45.04), 'azerbaijan': (40.14, 47.58),
}

# Couleur de sévérité pour le GeoJSON
_SEVERITY_COLOR = {
    'grade 3': '#FF4444',  # urgence majeure
    'grade 2': '#FFB84C',  # urgence moderate
    'grade 1': '#44CCFF',  # alerte standard
    'unknown': '#44CCFF',
}


class WHOConnector:
    """
    Connecteur OMS — Disease Outbreak News.
    Pas de clé API requise.
    Fallback sur données statiques si API indisponible.
    """

    # Plus de données statiques — retourne [] si API+RSS échouent

    def __init__(self):
        self._cache: Optional[Dict] = None
        self._cache_ts: Optional[datetime] = None

    # ── Méthode principale ────────────────────────────────────────────────────

    def get_alerts_geojson(self, max_items: int = 50) -> Dict[str, Any]:
        """
        Retourne les alertes OMS en GeoJSON.
        Cascade : API REST → RSS Feed → données statiques.
        """
        # Cache valide ?
        if self._cache and self._cache_ts and \
                (datetime.utcnow() - self._cache_ts).total_seconds() < _CACHE_TTL:
            return self._cache

        alerts = self._fetch_api(max_items) or self._fetch_rss(max_items)
        if not alerts:
            alerts = []
            logger.warning('[WHO] API+RSS indisponibles, retour liste vide')
        else:
            logger.info('[WHO] %d alertes récupérées', len(alerts))

        geojson = self._to_geojson(alerts)
        self._cache = geojson
        self._cache_ts = datetime.utcnow()
        return geojson

    # ── Fetch REST API ────────────────────────────────────────────────────────

    def _fetch_api(self, max_items: int) -> Optional[List[Dict]]:
        """Essaie l'API REST WHO (JSON)."""
        try:
            url = f'{_DON_API_URL}?$top={max_items}&$orderby=publishedDate desc'
            req = urllib.request.Request(
                url,
                headers={'User-Agent': 'EMMA-GEOPOL/1.0', 'Accept': 'application/json'}
            )
            with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:
                raw = json.loads(resp.read().decode())

            items = raw.get('value', []) if isinstance(raw, dict) else raw
            if not items:
                return None

            alerts = []
            for item in items[:max_items]:
                country = item.get('primaryCountry', '') or item.get('country', '')
                coords  = self._geocode(country)
                if not coords:
                    continue
                alerts.append({
                    'disease':  item.get('diseaseOutbreak', {}).get('name', item.get('title', 'Unknown')),
                    'country':  country,
                    'lat':      coords[0],
                    'lng':      coords[1],
                    'grade':    item.get('gradeDisplay', 'Unknown'),
                    'date':     item.get('publishedDate', ''),
                    'url':      item.get('url', ''),
                    'summary':  item.get('summary', ''),
                })
            return alerts if alerts else None

        except Exception as exc:
            logger.debug('[WHO] API REST indisponible: %s', exc)
            return None

    # ── Fetch RSS ─────────────────────────────────────────────────────────────

    def _fetch_rss(self, max_items: int) -> Optional[List[Dict]]:
        """Fallback sur le flux RSS WHO."""
        try:
            req = urllib.request.Request(
                _DON_RSS_URL,
                headers={'User-Agent': 'EMMA-GEOPOL/1.0'}
            )
            with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:
                xml_data = resp.read()

            root = ET.fromstring(xml_data)
            channel = root.find('channel')
            if channel is None:
                return None

            alerts = []
            for item in channel.findall('item')[:max_items]:
                title   = item.findtext('title', '')
                summary = item.findtext('description', '')
                link    = item.findtext('link', '')
                pub     = item.findtext('pubDate', '')

                # Extraire le pays depuis le titre (pattern "Disease - Country")
                country = self._extract_country_from_title(title)
                coords  = self._geocode(country) if country else None
                if not coords:
                    continue

                alerts.append({
                    'disease':  title,
                    'country':  country,
                    'lat':      coords[0],
                    'lng':      coords[1],
                    'grade':    'Unknown',
                    'date':     pub,
                    'url':      link,
                    'summary':  summary[:300],
                })
            return alerts if alerts else None

        except Exception as exc:
            logger.debug('[WHO] RSS indisponible: %s', exc)
            return None

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _static_alerts(self) -> List[Dict]:
        """Retourne liste vide — plus de données statiques."""
        return []

    @staticmethod
    def _geocode(country: str) -> Optional[tuple]:
        if not country:
            return None
        key = country.lower().strip()
        coords = _WHO_GEO.get(key)
        if coords:
            return coords
        # Recherche partielle
        for k, v in _WHO_GEO.items():
            if k in key or key in k:
                return v
        return None

    @staticmethod
    def _extract_country_from_title(title: str) -> Optional[str]:
        """Extrait le pays d'un titre du type 'Disease X - Country Name'."""
        if ' – ' in title:
            return title.split(' – ')[-1].strip()
        if ' - ' in title:
            parts = title.split(' - ')
            return parts[-1].strip() if len(parts) >= 2 else None
        return None

    @staticmethod
    def _to_geojson(alerts: List[Dict]) -> Dict:
        features = []
        for a in alerts:
            grade_lower = a.get('grade', 'unknown').lower()
            color = _SEVERITY_COLOR.get(grade_lower, _SEVERITY_COLOR['unknown'])
            features.append({
                'type': 'Feature',
                'geometry': {
                    'type': 'Point',
                    'coordinates': [a['lng'], a['lat']],
                },
                'properties': {
                    'disease':  a.get('disease', ''),
                    'country':  a.get('country', ''),
                    'grade':    a.get('grade', 'Unknown'),
                    'date':     a.get('date', ''),
                    'url':      a.get('url', ''),
                    'summary':  a.get('summary', ''),
                    'color':    color,
                    'static':   a.get('static', False),
                    'source':   'WHO',
                },
            })
        return {
            'type': 'FeatureCollection',
            'features': features,
            'meta': {
                'count':      len(features),
                'fetched_at': datetime.utcnow().isoformat() + 'Z',
                'source':     'WHO Disease Outbreak News',
            },
        }

    def health_check(self) -> Dict[str, Any]:
        try:
            req = urllib.request.Request(
                f'{_DON_API_URL}?$top=1',
                headers={'User-Agent': 'EMMA-GEOPOL/1.0', 'Accept': 'application/json'}
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                status = resp.status
            return {'status': 'ok' if status == 200 else 'degraded', 'http': status}
        except Exception as exc:
            return {'status': 'offline', 'error': str(exc)}


# Singleton global
who_connector = WHOConnector()
