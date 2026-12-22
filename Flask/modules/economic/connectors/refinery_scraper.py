"""
Scraper de raffineries mondiales — abarrelfull.wikidot.com
Parse la liste complete et structure par zone/pays.
Geocoding via cache statique des principales raffineries.
"""

import re
import logging
import requests

logger = logging.getLogger(__name__)

SOURCE_URL = 'http://abarrelfull.wikidot.com/list-of-global-oil-refineries'

# Regions/continents tels qu'organises sur le site
REGIONS = {
    'Africa': ['Algeria', 'Angola', 'Cameroon', 'Chad', 'Congo',
               "C\u00f4te d'Ivoire", 'Egypt', 'Gabon', 'Ghana', 'Kenya',
               'Libya', 'Morroco', 'Nigeria', 'Senegal', 'South Africa',
               'Sudan', 'Tunisia', 'Zambia'],
    'Asia': ['Bangladesh', 'China', 'India', 'Indonesia', 'Japan',
             'Malaysia', 'Myanmar', 'Pakistan', 'Papua New Guinea',
             'Philippines', 'Singapore', 'South Korea', 'Sri Lanka',
             'Taiwan', 'Thailand', 'Vietnam'],
    'Australasia': ['Australia', 'New Zealand'],
    'Central Asia & Russia': ['Azerbaijan', 'Kazakhstan', 'Kyrgyzstan',
                              'Russia', 'Turkmenistan', 'Uzbekistan'],
    'Europe': ['Albania', 'Austria', 'Bosnia and Herzegovina', 'Belarus',
               'Belgium', 'Bulgaria', 'Croatia', 'Czech Republic', 'Denmark',
               'Finland', 'France', 'Germany', 'Greece', 'Hungary', 'Ireland',
               'Italy', 'Lithuania', 'Macedonia', 'Norway', 'Poland',
               'Portugal', 'Romania', 'Serbia', 'Slovakia', 'Spain',
               'Sweden', 'Switzerland', 'The Netherlands', 'Turkey',
               'Ukraine', 'United Kingdom'],
    'Middle East': ['Bahrain', 'Iran', 'Iraq', 'Israel', 'Jordan', 'Kuwait',
                    'Lebanon', 'Oman', 'Qatar', 'Saudi Arabia', 'Syria',
                    'United Arab Emirates', 'Yemen'],
    'North America': ['Canada', 'Mexico', 'Puerto Rico', 'United States'],
    'South & Central America': ['Argentina', 'Aruba', 'Bolivia', 'Brazil',
                                'Chile', 'Colombia', 'Costa Rica', 'Cuba',
                                'Curacao', 'Dominican Republic', 'Ecuador',
                                'El Salvador', 'Jamaica', 'Martinique',
                                'Netherlands Antilles', 'Nicaragua', 'Paraguay',
                                'Peru', 'Suriname', 'Trinidad and Tobago',
                                'Uruguay', 'Venezuela', 'Virgin Islands'],
}

# Reverse mapping country -> region
COUNTRY_TO_REGION = {}
for region, countries in REGIONS.items():
    for c in countries:
        COUNTRY_TO_REGION[c.lower()] = region

# Coordonnees approximatives de raffineries majeures (geocoding statique)
# Format: 'nom normalise': (lat, lon)
REFINERY_COORDS = {
    # USA
    'baytown refinery': (29.76, -95.01),
    'port arthur refinery': (29.87, -93.93),
    'deer park refining': (29.67, -95.12),
    'galveston bay refinery': (29.36, -94.91),
    'garyville refinery': (30.06, -90.62),
    'baton rouge refinery': (30.50, -91.19),
    'lake charles refinery': (30.22, -93.22),
    'whiting refinery': (41.68, -87.49),
    'wood river refinery': (38.87, -90.10),
    'toledo refinery': (41.63, -83.51),
    'el segundo refinery': (33.92, -118.42),
    'martinez refinery': (38.02, -122.13),
    'philadelphia energy solutions': (39.92, -75.13),
    # Europe
    'donges refinery': (47.31, -2.08),
    'feyzin refinery': (45.67, 4.86),
    "gonfreville l'orcher refinery": (49.49, 0.22),
    'grandpuits refinery': (48.58, 2.96),
    'provence refinery': (43.42, 5.06),
    'fos sur mer refinery': (43.44, 4.94),
    'lavera marseilles refinery': (43.40, 5.02),
    'port jerome gravenchon refinery': (49.49, 0.57),
    'antwerp refinery': (51.27, 4.35),
    'rotterdam refinery': (51.89, 4.38),
    'pernis refinery': (51.88, 4.39),
    'karlsruhe refinery': (49.03, 8.36),
    'leuna refinery': (51.32, 12.01),
    'schwedt refinery': (53.06, 14.28),
    'gelsenkirchen refinery': (51.53, 7.10),
    'ingolstadt refinery': (48.78, 11.42),
    'grangemouth refinery': (56.00, -3.71),
    'stanlow refinery': (53.28, -2.82),
    'lindsey refinery': (53.63, -0.26),
    'fawley refinery': (50.83, -1.33),
    'sarroch refinery': (39.08, 9.02),
    'tarragona refinery': (41.11, 1.22),
    'gothenburg refinery': (57.69, 11.81),
    # Middle East
    'ras tanura refinery': (26.65, 50.05),
    'yanbu refinery': (24.08, 38.06),
    'jubail refinery': (27.01, 49.66),
    'jamnagar refinery': (22.25, 69.65),
    'ruwais refinery': (24.11, 52.73),
    'abadan refinery': (30.35, 48.26),
    'isfahan refinery': (32.62, 51.62),
    'mina al-ahmadi refinery': (29.06, 48.16),
    'shuaiba refinery': (29.04, 48.17),
    # Asia
    'ulsan refinery': (35.50, 129.38),
    'yeosu refinery': (34.74, 127.74),
    'jurong island refinery': (1.27, 103.70),
    'negishi yokahama refinery': (35.40, 139.65),
    'chiba refinery': (35.60, 140.10),
    'zhenhai refinery': (29.95, 121.72),
    'dalian refinery': (38.92, 121.64),
    'singapore refinery': (1.27, 103.70),
    # South America
    'paulinia refinery': (-22.76, -47.15),
    'duque de caxias refinery': (-22.56, -43.28),
    'paraguana refinery': (11.75, -70.22),
    'cartagena refinery': (10.38, -75.51),
    # Africa
    'skikda refinery': (36.88, 6.91),
    'luanda refinery': (8.83, 13.23),
    'sapref refinery': (-29.92, 30.97),
}


def _normalize_name(name):
    """Normalise le nom pour le matching."""
    return re.sub(r'\s+', ' ', name.lower().strip())


def _parse_capacity(cap_str):
    """Parse '231,000 bpd' ou '567,000' -> int."""
    if not cap_str:
        return None
    cap_str = cap_str.replace(',', '').strip()
    m = re.search(r'([\d]+)', cap_str)
    if m:
        return int(m.group(1))
    return None


def _find_coords(name):
    """Cherche les coordonnees dans le cache statique."""
    norm = _normalize_name(name)
    if norm in REFINERY_COORDS:
        return REFINERY_COORDS[norm]
    # Partial match
    for key, coords in REFINERY_COORDS.items():
        if key in norm or norm in key:
            return coords
    return None


def scrape_refineries(timeout=30):
    """Scrape la liste complete des raffineries.

    Returns:
        list of dict: [{name, operator, capacity_bpd, country, region, lat, lon, status}, ...]
    """
    try:
        resp = requests.get(SOURCE_URL, timeout=timeout,
                           headers={'User-Agent': 'GeopolAnalytics/1.0'},
                           allow_redirects=True)
        if resp.status_code != 200:
            logger.error("[REFINERY] HTTP %d", resp.status_code)
            return []
    except Exception as e:
        logger.error("[REFINERY] Fetch error: %s", e)
        return []

    # Extraire le contenu de la page
    content_match = re.search(
        r'id="page-content">(.*?)<div id="page-options',
        resp.text, re.DOTALL
    )
    if not content_match:
        logger.error("[REFINERY] page-content not found")
        return []

    content = content_match.group(1)

    # Parser les sections par pays (h3 headings)
    refineries = []
    current_country = None
    current_status = 'active'

    # Trouver tous les h3/h4 headings et leur contenu
    sections = re.split(r'<h[34]\s+id="toc\d+"[^>]*>\s*<span>(.*?)</span>\s*</h[34]>', content)

    # sections[0] = before first heading, sections[1] = heading text, sections[2] = content, etc.
    i = 1
    while i < len(sections):
        heading = sections[i].strip()
        body = sections[i + 1] if i + 1 < len(sections) else ''
        i += 2

        # Determiner si c'est un pays, un operateur group, ou un statut
        heading_lower = heading.lower()

        # Skip region headings
        if any(heading_lower.startswith(r.lower()) for r in
               ['african', 'asian', 'australasian', 'central asian',
                'european', 'middle eastern', 'north american',
                'south and central', 'us oil', 'canadian', 'mexican',
                'most recent', 'refinery news', 'refining blog',
                'australian', 'new zealand', 'indian oil']):
            continue

        # Check si c'est un statut
        if heading_lower in ('closed', 'shut down', 'idle'):
            current_status = 'closed'
            # Parse entries in this section with current_country
            _parse_section_entries(body, current_country, current_status, refineries)
            current_status = 'active'
            continue

        # Check si c'est un sous-groupe (operator name like "Total Refineries", "Others", "Cosmo Oil")
        if heading_lower in ('others', 'total refineries', 'petrobras',
                             'heavy oil upgraders', 'nippon oil corporation',
                             'cosmo oil', 'idemitsu kosan'):
            # Sub-group under current country
            _parse_section_entries(body, current_country, current_status, refineries)
            continue

        # Otherwise it's a country (or US state)
        # Check if it's a US state
        us_states = {
            'alabama', 'alaska', 'arkansas', 'california', 'colorado',
            'delaware', 'georgia', 'hawaii', 'illinois', 'indiana',
            'kansas', 'kentucky', 'louisiana', 'michigan', 'minnesota',
            'mississippi', 'montana', 'nevada', 'new jersey', 'new mexico',
            'north dakota', 'ohio', 'oklahoma', 'oregon', 'pennsylvania',
            'tennessee', 'texas', 'utah', 'virginia', 'washington',
            'west virginia', 'wisconsin', 'wyoming',
        }
        ca_provinces = {
            'alberta', 'british columbia', 'new brunswick', 'newfoundland',
            'nova scotia', 'ontario', 'quebec', 'saskatchewan',
        }

        if heading_lower in us_states:
            current_country = 'United States'
        elif heading_lower in ca_provinces:
            current_country = 'Canada'
        else:
            current_country = heading
            current_status = 'active'

        _parse_section_entries(body, current_country, current_status, refineries)

    # Ajouter region et coordonnees
    for ref in refineries:
        country = ref.get('country', '')
        ref['region'] = COUNTRY_TO_REGION.get(country.lower(), 'Unknown')
        coords = _find_coords(ref['name'])
        if coords:
            ref['lat'] = coords[0]
            ref['lon'] = coords[1]

    logger.info("[REFINERY] Scraped %d refineries from %d countries",
                len(refineries), len(set(r['country'] for r in refineries)))
    return refineries


def _parse_section_entries(html_body, country, status, result_list):
    """Parse les entrees de raffineries dans un bloc HTML."""
    if not html_body or not country:
        return

    # Clean HTML links but keep text
    clean = re.sub(r'<a[^>]*>(.*?)</a>', r'\1', html_body)
    # Remove remaining tags
    clean = re.sub(r'<[^>]+>', '\n', clean)
    # Split by newlines
    lines = [l.strip() for l in clean.split('\n') if l.strip()]

    for line in lines:
        # Skip section headers and empty
        if not line or len(line) < 5:
            continue

        # Pattern 1: "Name Refinery, (Operator), 231,000 bpd"
        m = re.match(
            r'(.+?(?:Refinery|Refining|Upgrader|Splitter|Terminal|Plant).*?)'
            r',?\s*\(?([A-Za-z][^)]*?)\)?,?\s*([\d,]+)\s*(?:bpd|bbl/d|b/d)',
            line, re.IGNORECASE
        )
        if m:
            name = m.group(1).strip().rstrip(',')
            operator = m.group(2).strip().rstrip(',')
            capacity = _parse_capacity(m.group(3))
            result_list.append({
                'name': name,
                'operator': operator,
                'capacity_bpd': capacity,
                'country': country,
                'status': status,
            })
            continue

        # Pattern 2: "Name Refinery, Operator, 567,000" (no parentheses)
        m2 = re.match(
            r'(.+?(?:Refinery|Refining|Upgrader|Splitter|Ltd).*?)'
            r',\s*([A-Za-z][\w\s]*?),?\s*([\d,]+)',
            line, re.IGNORECASE
        )
        if m2:
            name = m2.group(1).strip().rstrip(',')
            operator = m2.group(2).strip()
            capacity = _parse_capacity(m2.group(3))
            result_list.append({
                'name': name,
                'operator': operator,
                'capacity_bpd': capacity,
                'country': country,
                'status': status,
            })
            continue

        # Pattern 3: "Name Refinery (Operator), capacity" — parentheses but no comma before
        m3 = re.match(
            r'(.+?(?:Refinery|Refining|Upgrader))\s*\(([^)]+)\),?\s*([\d,]+)',
            line, re.IGNORECASE
        )
        if m3:
            name = m3.group(1).strip()
            operator = m3.group(2).strip()
            capacity = _parse_capacity(m3.group(3))
            result_list.append({
                'name': name,
                'operator': operator,
                'capacity_bpd': capacity,
                'country': country,
                'status': status,
            })
            continue

        # Pattern 4: Just a refinery name without capacity
        if re.search(r'refinery|refining|upgrader', line, re.IGNORECASE):
            # Try to extract operator from parentheses
            op_match = re.search(r'\(([^)]+)\)', line)
            operator = op_match.group(1) if op_match else ''
            name = re.sub(r'\([^)]+\)', '', line).strip().rstrip(',')
            if len(name) > 3:
                result_list.append({
                    'name': name,
                    'operator': operator,
                    'capacity_bpd': None,
                    'country': country,
                    'status': status,
                })


def get_refineries_geojson(refineries):
    """Convertit la liste en GeoJSON pour affichage carte."""
    features = []
    for ref in refineries:
        lat = ref.get('lat')
        lon = ref.get('lon')
        if lat is None or lon is None:
            continue
        features.append({
            'type': 'Feature',
            'geometry': {
                'type': 'Point',
                'coordinates': [lon, lat],
            },
            'properties': {
                'name': ref['name'],
                'operator': ref.get('operator', ''),
                'capacity_bpd': ref.get('capacity_bpd'),
                'country': ref.get('country', ''),
                'region': ref.get('region', ''),
                'status': ref.get('status', 'active'),
            },
        })
    return {'type': 'FeatureCollection', 'features': features}


def get_summary_by_region(refineries):
    """Resume par region : nb raffineries, capacite totale."""
    summary = {}
    for ref in refineries:
        region = ref.get('region', 'Unknown')
        if region not in summary:
            summary[region] = {'count': 0, 'total_capacity': 0, 'countries': set()}
        summary[region]['count'] += 1
        if ref.get('capacity_bpd'):
            summary[region]['total_capacity'] += ref['capacity_bpd']
        summary[region]['countries'].add(ref.get('country', ''))

    # Convert sets to lists for JSON
    for region in summary:
        summary[region]['countries'] = sorted(summary[region]['countries'])
    return summary
