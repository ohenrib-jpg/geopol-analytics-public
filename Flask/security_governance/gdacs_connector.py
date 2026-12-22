"""
Connecteur GDACS - Global Disaster Alert Coordination System
Source: https://www.gdacs.org/ (ONU / JRC Commission Europeenne)
Auth: Aucune requise
Format: RSS 2.0 XML avec namespaces georss/gdacs

4 types d'evenements :
  - EQ : Seismes (magnitude, profondeur, population affectee)
  - FL : Inondations (severite, pays, zone inondee)
  - TC : Cyclones tropicaux (categorie, vitesse vent, trajectoire)
  - WF : Feux de foret (superficie, intensite)

3 niveaux d'alerte : Green (faible), Orange (modere), Red (critique)

Refresh recommande : 1x/heure (Beat queue data)
"""

import requests
import logging
import xml.etree.ElementTree as ET
from datetime import datetime
from typing import Dict, Any, List, Optional

logger = logging.getLogger(__name__)

GDACS_RSS_URL = "https://www.gdacs.org/xml/rss.xml"
GDACS_RSS_7D_URL = "https://www.gdacs.org/xml/rss_7d.xml"

EVENT_TYPE_LABELS = {
    'EQ': 'Seisme',
    'FL': 'Inondation',
    'TC': 'Cyclone tropical',
    'WF': 'Feu de foret',
    'VO': 'Eruption volcanique',
    'DR': 'Secheresse',
    'TS': 'Tsunami',
}

ALERT_LEVEL_SCORES = {
    'Green': 1,
    'Orange': 2,
    'Red': 3,
}

# Namespaces XML GDACS
NS = {
    'gdacs': 'http://www.gdacs.org',
    'georss': 'http://www.georss.org/georss',
    'geo': 'http://www.w3.org/2003/01/geo/wgs84_pos#',
    'dc': 'http://purl.org/dc/elements/1.1/',
}


class GDACSConnector:
    """
    Connecteur GDACS — catastrophes naturelles en temps reel.
    Parse le flux RSS XML et structure les evenements pour GEOPOL.
    """

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'GEOPOL-Analytics/1.0 (+https://geopolanalytics.fr)',
            'Accept': 'application/xml',
        })

    def _fetch_rss(self, url: str = GDACS_RSS_URL, timeout: int = 30) -> Optional[str]:
        """Recupere le flux RSS brut."""
        try:
            resp = self.session.get(url, timeout=timeout)
            resp.raise_for_status()
            return resp.text
        except requests.RequestException as e:
            logger.error(f"[GDACS] Erreur fetch RSS: {e}")
            return None

    def _parse_item(self, item: ET.Element) -> Optional[Dict[str, Any]]:
        """Parse un element <item> du RSS en dict structure."""
        try:
            title = item.findtext('title', '').strip()
            description = item.findtext('description', '').strip()
            link = item.findtext('link', '').strip()
            pub_date = item.findtext('pubDate', '').strip()

            # GDACS namespace fields
            event_type = item.findtext('gdacs:eventtype', '', NS).strip()
            alert_level = item.findtext('gdacs:alertlevel', '', NS).strip()
            event_id = item.findtext('gdacs:eventid', '', NS).strip()
            episode_id = item.findtext('gdacs:episodeid', '', NS).strip()
            severity_text = item.findtext('gdacs:severity', '', NS).strip()
            population_text = item.findtext('gdacs:population', '', NS).strip()
            vulnerability = item.findtext('gdacs:vulnerability', '', NS).strip()
            country = item.findtext('gdacs:country', '', NS).strip()
            iso3 = item.findtext('gdacs:iso3', '', NS).strip()

            # Coordonnees GeoRSS
            point_text = item.findtext('georss:point', '', NS).strip()
            lat, lng = None, None
            if point_text:
                parts = point_text.split()
                if len(parts) == 2:
                    lat, lng = float(parts[0]), float(parts[1])

            # Fallback geo namespace
            if lat is None:
                lat_text = item.findtext('geo:lat', '', NS)
                lng_text = item.findtext('geo:long', '', NS)
                if lat_text and lng_text:
                    lat, lng = float(lat_text), float(lng_text)

            # Parse severity value
            severity_value = self._parse_severity(severity_text, event_type)

            # Parse population
            population = self._parse_population(population_text)

            # Parse date
            event_date = None
            if pub_date:
                try:
                    event_date = datetime.strptime(pub_date, '%a, %d %b %Y %H:%M:%S %Z').isoformat()
                except ValueError:
                    try:
                        event_date = datetime.strptime(pub_date[:25], '%a, %d %b %Y %H:%M:%S').isoformat()
                    except ValueError:
                        event_date = pub_date

            return {
                'event_id': event_id,
                'episode_id': episode_id,
                'event_type': event_type,
                'event_type_label': EVENT_TYPE_LABELS.get(event_type, event_type),
                'title': title,
                'description': description,
                'link': link,
                'alert_level': alert_level,
                'alert_score': ALERT_LEVEL_SCORES.get(alert_level, 0),
                'severity_text': severity_text,
                'severity_value': severity_value,
                'population_affected': population,
                'vulnerability': vulnerability,
                'country': country,
                'iso3': iso3,
                'lat': lat,
                'lng': lng,
                'date': event_date,
            }
        except Exception as e:
            logger.warning(f"[GDACS] Erreur parse item: {e}")
            return None

    def _parse_severity(self, text: str, event_type: str) -> Optional[float]:
        """Extrait la valeur numerique de severite."""
        if not text:
            return None
        try:
            # Format typique : "Magnitude 5.2" ou "Category 3" ou "100000 ha"
            import re
            numbers = re.findall(r'[\d.]+', text)
            if numbers:
                return float(numbers[0])
        except (ValueError, IndexError):
            pass
        return None

    def _parse_population(self, text: str) -> Optional[int]:
        """Extrait le nombre de personnes affectees."""
        if not text:
            return None
        try:
            import re
            numbers = re.findall(r'[\d]+', text.replace(',', ''))
            if numbers:
                return int(numbers[0])
        except (ValueError, IndexError):
            pass
        return None

    def get_latest_events(self, use_7d: bool = False) -> Dict[str, Any]:
        """
        Recupere les evenements recents depuis GDACS.

        Args:
            use_7d: Si True, utilise le flux 7 jours au lieu du flux courant

        Returns:
            Dict avec events[], stats, alert_summary
        """
        url = GDACS_RSS_7D_URL if use_7d else GDACS_RSS_URL
        xml_content = self._fetch_rss(url)
        if not xml_content:
            return {'success': False, 'error': 'Fetch failed', 'events': []}

        try:
            root = ET.fromstring(xml_content)
        except ET.ParseError as e:
            logger.error(f"[GDACS] XML parse error: {e}")
            return {'success': False, 'error': f'XML parse: {e}', 'events': []}

        channel = root.find('channel')
        if channel is None:
            return {'success': False, 'error': 'No channel element', 'events': []}

        events = []
        for item in channel.findall('item'):
            parsed = self._parse_item(item)
            if parsed:
                events.append(parsed)

        # Tri par score d'alerte decroissant, puis par date
        events.sort(key=lambda e: (-e['alert_score'], e.get('date', '') or ''), reverse=False)

        # Stats par type et par alerte
        stats = self._compute_stats(events)

        return {
            'success': True,
            'source': 'GDACS',
            'source_url': 'https://www.gdacs.org/',
            'description': 'Global Disaster Alert Coordination System (ONU/JRC)',
            'fetched_at': datetime.utcnow().isoformat(),
            'period': '7_days' if use_7d else 'current',
            'total_events': len(events),
            'events': events,
            'stats': stats,
        }

    def _compute_stats(self, events: List[Dict]) -> Dict[str, Any]:
        """Calcule les statistiques agregees."""
        by_type = {}
        by_alert = {'Green': 0, 'Orange': 0, 'Red': 0}
        countries_affected = set()
        total_population = 0

        for ev in events:
            etype = ev.get('event_type', 'UNKNOWN')
            by_type[etype] = by_type.get(etype, 0) + 1

            alert = ev.get('alert_level', '')
            if alert in by_alert:
                by_alert[alert] += 1

            if ev.get('iso3'):
                countries_affected.add(ev['iso3'])

            if ev.get('population_affected'):
                total_population += ev['population_affected']

        return {
            'by_type': {k: {'count': v, 'label': EVENT_TYPE_LABELS.get(k, k)} for k, v in by_type.items()},
            'by_alert': by_alert,
            'countries_affected': len(countries_affected),
            'countries_list': sorted(countries_affected),
            'total_population_affected': total_population,
            'red_alerts': [e for e in events if e.get('alert_level') == 'Red'],
        }

    def get_overview(self) -> Dict[str, Any]:
        """
        Vue d'ensemble pour le cache Redis (sec:gdacs:overview).
        Combine le flux courant et fournit un resume structure.
        """
        data = self.get_latest_events(use_7d=False)
        if not data.get('success'):
            return data

        # Construire la vue overview pour le frontend
        overview = {
            'success': True,
            'source': 'GDACS',
            'fetched_at': data['fetched_at'],
            'total_events': data['total_events'],
            'stats': data['stats'],
            'red_alerts': data['stats'].get('red_alerts', []),
            'orange_alerts': [e for e in data['events'] if e.get('alert_level') == 'Orange'],
            'recent_events': data['events'][:20],
            'geojson': self._to_geojson(data['events']),
        }
        return overview

    def _to_geojson(self, events: List[Dict]) -> Dict[str, Any]:
        """Convertit les evenements en GeoJSON pour affichage carte."""
        features = []
        for ev in events:
            if ev.get('lat') is not None and ev.get('lng') is not None:
                features.append({
                    'type': 'Feature',
                    'geometry': {
                        'type': 'Point',
                        'coordinates': [ev['lng'], ev['lat']],
                    },
                    'properties': {
                        'event_id': ev['event_id'],
                        'type': ev['event_type'],
                        'type_label': ev['event_type_label'],
                        'title': ev['title'],
                        'alert_level': ev['alert_level'],
                        'alert_score': ev['alert_score'],
                        'severity': ev['severity_text'],
                        'country': ev['country'],
                        'iso3': ev['iso3'],
                        'population': ev['population_affected'],
                        'date': ev['date'],
                        'link': ev['link'],
                    }
                })

        return {
            'type': 'FeatureCollection',
            'features': features,
        }
