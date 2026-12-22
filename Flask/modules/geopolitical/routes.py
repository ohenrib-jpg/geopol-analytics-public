"Routes du module géopolitique"

import json
import os
import time

from flask import Blueprint, jsonify, request, render_template

from Flask.context import AppContext
from Flask.utils.access import login_quota, superadmin_required

# Chemin vers le GeoJSON simplifié des pays (résolu une seule fois au chargement du module)
_COUNTRIES_GEOJSON_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))),
    'static', 'data', 'countries_simplified.geojson'
)


def create_geo_narrative_routes(ctx: AppContext) -> Blueprint:
    """Crée les routes pour geo_narrative"""
    bp = Blueprint('geo_narrative', __name__, url_prefix='/api/geo/narrative')

    @bp.route('/analyze', methods=['POST'])
    @login_quota('query')
    def analyze_narrative():
        """Analyse un narratif géopolitique"""
        data = request.get_json()
        text_to_analyze = data.get('text')
        if not text_to_analyze:
            return jsonify({'error': 'Le champ "text" est manquant'}), 400

        # Utiliser l'analyzer depuis ctx
        analyzer = ctx.geo_narrative_analyzer
        if not analyzer:
            return jsonify({'error': 'Le service GeoNarrativeAnalyzer n\'est pas disponible'}), 503

        result = analyzer.analyze(text_to_analyze)
        return jsonify(result)

    return bp


def create_entity_routes(ctx: AppContext) -> Blueprint:
    """Crée les routes pour l'extraction d'entités"""
    bp = Blueprint('entity', __name__, url_prefix='/api/geo/entity')

    @bp.route('/extract', methods=['POST'])
    def extract_entities():
        """Extrait les entités géopolitiques"""
        data = request.get_json()
        text_to_extract = data.get('text')
        if not text_to_extract:
            return jsonify({'error': 'Le champ "text" est manquant'}), 400
        
        extractor = ctx.entity_extractor
        if not extractor:
            return jsonify({'error': 'Le service GeopoliticalEntityExtractor n\'est pas disponible'}), 503

        entities = extractor.extract(text_to_extract)
        return jsonify({'entities': entities})

    return bp


def create_geo_entity_integrated_routes(ctx: AppContext) -> Blueprint:
    """Crée les routes intégrées geo + entity"""
    bp = Blueprint('geo_integrated', __name__, url_prefix='/api/geo/integrated')

    @bp.route('/analyze', methods=['POST'])
    @login_quota('query')
    def integrated_analysis():
        """Analyse intégrée narratif + entités"""
        data = request.get_json()
        text_to_process = data.get('text')
        if not text_to_process:
            return jsonify({'error': 'Le champ "text" est manquant'}), 400

        analyzer = ctx.geo_narrative_analyzer
        extractor = ctx.entity_extractor

        if not analyzer or not extractor:
            return jsonify({'error': 'Un ou plusieurs services d\'analyse ne sont pas disponibles'}), 503

        narrative = analyzer.analyze(text_to_process)
        entities = extractor.extract(text_to_process)

        return jsonify({
            'narrative': narrative,
            'entities': entities
        })

    return bp

def create_geo_narrative_map_routes(ctx: AppContext) -> Blueprint:
    """
    Crée les routes cartographiques pour les narratifs transnationaux.

    Prefix : /api/geo-narrative
    Routes :
      GET /geojson   → patterns transnationaux (attendu par geopol_map.js)
      GET /health    → santé du service
    """
    bp = Blueprint('geo_narrative_map', __name__, url_prefix='/api/geo-narrative')

    @bp.route('/geojson')
    def narratives_geojson():
        """Retourne les patterns transnationaux pour la carte Leaflet + globe 3D.

        Retourne à la fois :
        - `patterns` : format original consommé par geopol_map.js (2D)
        - `features`  : GeoJSON FeatureCollection consommé par globe3d.js (3D)
        """
        import time as _time

        try:
            days = int(request.args.get('days', 7))
            min_countries = int(request.args.get('min_countries', 2))
        except ValueError:
            days, min_countries = 7, 2

        source = 'fallback'

        # Redis cache-first (écrit par Celery precompute_narrative_patterns)
        try:
            import redis as _rlib
            _r = _rlib.Redis(host='localhost', port=6379, db=0,
                             decode_responses=True, socket_connect_timeout=1)
            _cached = _r.get(f'geo_narrative:patterns:{days}:{min_countries}')
            if _cached:
                patterns = json.loads(_cached)
                source = 'redis_cache'
            else:
                patterns = None
        except Exception:
            patterns = None

        if patterns is None:
            analyzer = ctx.geo_narrative_analyzer
            if analyzer:
                patterns = analyzer.detect_transnational_patterns(
                    days=days, min_countries=min_countries
                )
                source = 'analyzer'
            else:
                patterns = []

        # Coordonnées centres pays pour le globe 3D
        _COORDS = {
            'FR': (46.23, 2.21), 'DE': (51.17, 10.45), 'GB': (55.38, -3.44),
            'US': (37.09, -95.71), 'ES': (40.46, -3.75), 'IT': (41.87, 12.57),
            'CN': (35.86, 104.20), 'JP': (36.20, 138.25), 'RU': (61.52, 105.32),
            'BR': (-14.24, -51.93), 'IN': (20.59, 78.96), 'SA': (23.89, 45.08),
            'TR': (38.96, 35.24), 'NG': (9.08, 8.68), 'ZA': (-30.56, 22.94),
            'CA': (56.13, -106.35), 'AU': (-25.27, 133.78), 'MX': (23.63, -102.55),
            'AR': (-38.42, -63.62), 'EG': (26.82, 30.80), 'IR': (32.43, 53.69),
            'IL': (31.05, 34.85), 'UA': (48.38, 31.17), 'PL': (51.92, 19.15),
            'KR': (35.91, 127.77), 'TW': (23.70, 120.96), 'TH': (15.87, 100.99),
            'ID': (-0.79, 113.92), 'VN': (14.06, 108.28), 'PK': (30.38, 69.35),
            'AF': (33.93, 67.71), 'IQ': (33.22, 43.68), 'SY': (34.80, 38.99),
            'YE': (15.55, 48.52), 'SD': (12.86, 30.22), 'ET': (9.15, 40.49),
            'CD': (-4.03, 21.76), 'ML': (17.57, -3.99), 'SN': (14.50, -14.45),
            'UK': (55.38, -3.44),  # alias GB
        }

        # Agréger les pays pour le globe : un point par pays impliqué dans ≥1 pattern
        country_counts = {}
        for p in patterns:
            strength = p.get('strength', 1)
            for c in (p.get('countries') or []):
                cu = c.upper()
                if cu not in country_counts:
                    country_counts[cu] = {'count': 0, 'max_strength': 0, 'labels': []}
                country_counts[cu]['count'] += 1
                country_counts[cu]['max_strength'] = max(country_counts[cu]['max_strength'], strength)
                pat_label = str(p.get('pattern', ''))[:40]
                if pat_label and pat_label not in country_counts[cu]['labels']:
                    country_counts[cu]['labels'].append(pat_label)

        features = []
        for cu, info in country_counts.items():
            coords = _COORDS.get(cu)
            if not coords:
                continue
            features.append({
                'type': 'Feature',
                'geometry': {'type': 'Point', 'coordinates': [coords[1], coords[0]]},
                'properties': {
                    'country': cu,
                    'pattern_count': info['count'],
                    'strength': info['max_strength'],
                    'label': cu + ' (' + str(info['count']) + ' patterns)',
                    'patterns_preview': '; '.join(info['labels'][:2]),
                }
            })

        return jsonify({
            'success': True,
            'patterns': patterns,
            'features': features,   # consommé par globe3d.js
            'count': len(patterns),
            'days': days,
            'min_countries': min_countries,
            'source': source,
            'timestamp': _time.time(),
        })

    @bp.route('/health')
    def narratives_health():
        analyzer = ctx.geo_narrative_analyzer
        return jsonify({
            'success': True,
            'status': 'ok' if analyzer else 'unavailable',
            'analyzer': analyzer is not None,
        })

    @bp.route('/influence-map')
    def narratives_influence_map():
        """
        Réseau d'influence narratif : nœuds (pays) + arêtes (patterns communs).
        Attendu par geo-narrative.js → generateInfluenceMap().
        """
        try:
            days = int(request.args.get('days', 7))
            min_countries = int(request.args.get('min_countries', 2))
        except ValueError:
            days, min_countries = 7, 2

        analyzer = ctx.geo_narrative_analyzer
        if not analyzer:
            return jsonify({'success': False, 'error': 'GeoNarrativeAnalyzer non disponible'}), 503

        try:
            patterns = analyzer.detect_transnational_patterns(days=days, min_countries=min_countries)
        except Exception as e:
            patterns = []

        _coords = {
            'FR': [46.23,  2.21], 'DE': [51.17, 10.45], 'UK': [55.38, -3.44],
            'US': [37.09, -95.71], 'ES': [40.46,  -3.75], 'IT': [41.87, 12.57],
            'CN': [35.86, 104.20], 'JP': [36.20, 138.25], 'RU': [61.52, 105.32],
            'BR': [-14.24, -51.93], 'IN': [20.59, 78.96], 'SA': [23.89, 45.08],
            'TR': [38.96, 35.24], 'NG': [9.08, 8.68], 'ZA': [-30.56, 22.94],
        }

        countries = set()
        for p in patterns:
            countries.update(p.get('countries', []))

        nodes = [{
            'id': c, 'label': c,
            'x': _coords.get(c, [0, 0])[1],
            'y': _coords.get(c, [0, 0])[0],
            'size': sum(1 for p in patterns if c in p.get('countries', [])),
        } for c in countries]

        edges = []
        for p in patterns:
            clist = p.get('countries', [])
            for i in range(len(clist)):
                for j in range(i + 1, len(clist)):
                    edges.append({
                        'source': clist[i], 'target': clist[j],
                        'weight': p.get('strength', 1),
                        'label': p.get('pattern', '')[:30],
                    })

        return jsonify({
            'success': True,
            'influence_network': {
                'nodes': nodes,
                'edges': edges,
                'metadata': {
                    'total_patterns': len(patterns),
                    'countries_analyzed': len(countries),
                    'analysis_period': f'{days} jours',
                },
            },
        })

    @bp.route('/map-view')
    def narratives_map_view():
        """
        Page HTML autonome avec carte Leaflet des narratifs transnationaux.
        Ouverte dans un nouvel onglet par geo-narrative.js → openMapView().
        """
        html = """<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Narratifs Transnationaux — GEOPOL Analytics</title>
<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.css"/>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { font-family: 'Segoe UI', Arial, sans-serif; background: #0f172a; color: #e2e8f0; }
  .header { background: #1e293b; padding: 14px 20px; display: flex; align-items: center; gap: 12px; border-bottom: 1px solid #334155; }
  .header h1 { font-size: 1.2rem; color: #60a5fa; }
  .controls { background: #1e293b; padding: 10px 20px; display: flex; gap: 14px; align-items: center; border-bottom: 1px solid #334155; }
  .controls label { font-size: 0.85rem; color: #94a3b8; }
  .controls input[type=range] { width: 120px; }
  .controls span { font-size: 0.85rem; color: #60a5fa; font-weight: 600; min-width: 30px; }
  .controls button { background: #3b82f6; color: white; border: none; border-radius: 6px; padding: 6px 14px; cursor: pointer; font-size: 0.85rem; }
  .controls button:hover { background: #2563eb; }
  .main { display: flex; height: calc(100vh - 100px); }
  #map { flex: 1; }
  .sidebar { width: 320px; background: #1e293b; overflow-y: auto; border-left: 1px solid #334155; }
  .sidebar-header { padding: 12px 16px; font-size: 0.9rem; font-weight: 600; color: #94a3b8; background: #0f172a; }
  .pattern-item { padding: 12px 16px; border-bottom: 1px solid #334155; cursor: pointer; transition: background 0.15s; }
  .pattern-item:hover { background: #263348; }
  .pattern-text { font-size: 0.85rem; color: #e2e8f0; font-weight: 500; margin-bottom: 6px; }
  .pattern-meta { display: flex; gap: 8px; flex-wrap: wrap; }
  .badge { font-size: 0.7rem; padding: 2px 7px; border-radius: 10px; }
  .badge-blue { background: #1e40af; color: #bfdbfe; }
  .badge-green { background: #065f46; color: #a7f3d0; }
  .badge-orange { background: #92400e; color: #fde68a; }
  .countries { font-size: 0.75rem; color: #64748b; margin-top: 4px; }
  .loading { padding: 30px; text-align: center; color: #64748b; }
  .source-badge { font-size: 0.7rem; padding: 2px 8px; border-radius: 10px; margin-left: auto; }
  .source-db { background: #064e3b; color: #6ee7b7; }
  .source-mock { background: #4c1d95; color: #c4b5fd; }
</style>
</head>
<body>
<div class="header">
  <span style="font-size:1.5rem">🌍</span>
  <h1>Narratifs Transnationaux — GEOPOL Analytics</h1>
  <span id="sourceBadge" class="source-badge source-db" style="display:none"></span>
</div>
<div class="controls">
  <label>Jours : <input type="range" id="daysSlider" min="1" max="30" value="7" oninput="document.getElementById('daysVal').textContent=this.value"> <span id="daysVal">7</span></label>
  <label>Min. pays : <input type="range" id="countriesSlider" min="2" max="8" value="2" oninput="document.getElementById('countriesVal').textContent=this.value"> <span id="countriesVal">2</span></label>
  <button onclick="loadData()">🔄 Actualiser</button>
  <span id="countLabel" style="margin-left:auto; font-size:0.8rem; color:#64748b;"></span>
</div>
<div class="main">
  <div id="map"></div>
  <div class="sidebar">
    <div class="sidebar-header">Patterns détectés</div>
    <div id="patternList"><div class="loading">Chargement…</div></div>
  </div>
</div>
<script src="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.js"></script>
<script src="/static/js/lib/protomaps-leaflet.js"></script>
<script>
const map = L.map('map', { center: [20, 10], zoom: 2, maxZoom: 10, zoomControl: true });
// Fond de carte local (fichier PMTiles servi par le site, comme /map)
map.createPane('basemapPane');
map.getPane('basemapPane').style.zIndex = 100;
map.getPane('basemapPane').style.pointerEvents = 'none';
protomapsL.leafletLayer({
  url: '/static/data/basemap.pmtiles', flavor: 'dark',
  attribution: '© OpenStreetMap | Protomaps', pane: 'basemapPane'
}).addTo(map);

const COORDS = {
  FR:[46.23,2.21],DE:[51.17,10.45],UK:[55.38,-3.44],US:[37.09,-95.71],
  ES:[40.46,-3.75],IT:[41.87,12.57],CN:[35.86,104.20],JP:[36.20,138.25],
  RU:[61.52,105.32],BR:[-14.24,-51.93],IN:[20.59,78.96],SA:[23.89,45.08],
  TR:[38.96,35.24],NG:[9.08,8.68],ZA:[-30.56,22.94],CA:[56.13,-106.35],
  AU:[-25.27,133.78],MX:[23.63,-102.55],AR:[-38.42,-63.62],EG:[26.82,30.80]
};
const STRENGTH_COLORS = ['#60a5fa','#34d399','#fbbf24','#f87171','#c084fc'];
function strengthColor(s) { return STRENGTH_COLORS[Math.min(Math.floor(s/2), 4)]; }

let linesLayer = L.layerGroup().addTo(map);
let markersLayer = L.layerGroup().addTo(map);

function loadData() {
  const days = document.getElementById('daysSlider').value;
  const mc = document.getElementById('countriesSlider').value;
  document.getElementById('patternList').innerHTML = '<div class="loading">Analyse en cours…</div>';
  linesLayer.clearLayers();
  markersLayer.clearLayers();

  fetch(`/api/geo-narrative/geojson?days=${days}&min_countries=${mc}`)
    .then(r => r.json())
    .then(data => {
      const patterns = data.patterns || [];
      document.getElementById('countLabel').textContent = `${patterns.length} pattern(s)`;
      const badge = document.getElementById('sourceBadge');
      badge.style.display = 'inline';
      badge.textContent = data.source === 'mock' ? '⚠ données mock' : '● données réelles';
      badge.className = 'source-badge ' + (data.source === 'mock' ? 'source-mock' : 'source-db');

      // Agréger pays
      const countryCount = {};
      patterns.forEach(p => (p.countries || []).forEach(c => {
        countryCount[c] = (countryCount[c] || 0) + (p.strength || 1);
      }));

      // Markers pays
      Object.entries(countryCount).forEach(([c, score]) => {
        const coord = COORDS[c];
        if (!coord) return;
        L.circleMarker(coord, {
          radius: 6 + Math.min(score, 10),
          fillColor: '#3b82f6', color: '#93c5fd', weight: 1.5,
          fillOpacity: 0.8
        }).bindTooltip(`${c} — score ${score}`).addTo(markersLayer);
      });

      // Lignes entre pays
      patterns.forEach((p, idx) => {
        const cl = (p.countries || []).filter(c => COORDS[c]);
        const color = strengthColor(p.strength || 1);
        for (let i = 0; i < cl.length; i++) {
          for (let j = i+1; j < cl.length; j++) {
            L.polyline([COORDS[cl[i]], COORDS[cl[j]]], {
              color, weight: 1 + (p.strength || 1) * 0.3,
              opacity: 0.5, dashArray: '4 4'
            }).bindTooltip(p.pattern || '').addTo(linesLayer);
          }
        }
      });

      // Liste sidebar
      const listEl = document.getElementById('patternList');
      if (!patterns.length) { listEl.innerHTML = '<div class="loading">Aucun pattern détecté</div>'; return; }
      listEl.innerHTML = patterns.slice(0, 30).map(p => `
        <div class="pattern-item">
          <div class="pattern-text">"${p.pattern || ''}"</div>
          <div class="pattern-meta">
            <span class="badge badge-blue">Force : ${p.strength || '?'}</span>
            <span class="badge badge-green">${(p.countries||[]).length} pays</span>
            ${p.total_occurrences ? `<span class="badge badge-orange">${p.total_occurrences} ×</span>` : ''}
          </div>
          <div class="countries">${(p.countries||[]).join(' · ')}</div>
        </div>
      `).join('');
    })
    .catch(e => {
      document.getElementById('patternList').innerHTML = `<div class="loading" style="color:#f87171">Erreur : ${e.message}</div>`;
    });
}

loadData();
</script>
</body>
</html>"""
        from flask import Response as _Response
        return _Response(html, mimetype='text/html')

    return bp


def create_geopolitical_diagnostic_routes(ctx: AppContext) -> Blueprint:
    """Crée les routes de diagnostic pour le module géopolitique."""
    bp = Blueprint('geo_diagnostic', __name__, url_prefix='/api/geo')

    @bp.route('/diagnostic')
    def geo_diagnostic():
        """Diagnostic des composants géopolitiques chargés dans le contexte."""
        return jsonify({
            'status': 'ok',
            'modules': {
                'geo_narrative_analyzer': ctx.geo_narrative_analyzer is not None,
                'entity_extractor': ctx.entity_extractor is not None,
                # Les modules suivants ne sont pas dans le contexte, mais on garde la structure
                'entity_database': False, 
                'integration': False,
                'leaflet_ready': True, # On suppose que le front l'aura
                'spacy_ready': ctx.entity_extractor is not None
            },
            'endpoints': {
                'narrative_analysis': '/api/geo/narrative/analyze',
                'entity_extraction': '/api/geo/entity/extract',
                'integrated_analysis': '/api/geo/integrated/analyze',
                'health': '/api/geo/health'
            },
            'configuration': {
                'real_mode': ctx.config.get('REAL_MODE'),
                'database': ctx.config.get('database_path'),
            }
        })

    @bp.route('/health')
    def geo_health():
        """Santé du module géopolitique."""
        return jsonify({
            'status': 'ok',
            'timestamp': time.time(),
            'components': {
                'leaflet': 'loaded',
                'spacy': 'loaded' if ctx.entity_extractor is not None else 'missing',
                'database': 'connected' if ctx.db_manager is not None else 'disconnected',
                'analysis_engine': 'ready' if ctx.geo_narrative_analyzer is not None else 'offline'
            }
        })

    return bp


# ---------------------------------------------------------------------------
# Alliances géopolitiques mondiales (données statiques)
# ---------------------------------------------------------------------------

_ALLIANCES = {
    'OTAN': {
        'name': 'OTAN (NATO)',
        'color': '#3b82f6',
        'members': ['US', 'CA', 'GB', 'FR', 'DE', 'IT', 'ES', 'PL', 'NL', 'BE',
                    'PT', 'NO', 'DK', 'TR', 'GR', 'CZ', 'HU', 'RO', 'BG', 'SK',
                    'SI', 'HR', 'AL', 'ME', 'MK', 'LT', 'LV', 'EE', 'IS', 'LU', 'FI', 'SE'],
    },
    'BRICS': {
        'name': 'BRICS+',
        'color': '#ef4444',
        'members': ['BR', 'RU', 'IN', 'CN', 'ZA', 'EG', 'ET', 'IR', 'SA', 'AE'],
    },
    'UE': {
        'name': 'Union Européenne',
        'color': '#eab308',
        'members': ['FR', 'DE', 'IT', 'ES', 'PL', 'NL', 'BE', 'PT', 'GR', 'CZ',
                    'HU', 'RO', 'BG', 'SK', 'SI', 'HR', 'AT', 'IE', 'DK', 'FI',
                    'SE', 'LT', 'LV', 'EE', 'LU', 'MT', 'CY'],
    },
    'LIGUE_ARABE': {
        'name': 'Ligue Arabe',
        'color': '#22c55e',
        'members': ['SA', 'AE', 'EG', 'IQ', 'JO', 'KW', 'LB', 'LY', 'MA', 'OM',
                    'QA', 'SD', 'SY', 'TN', 'YE', 'BH', 'DZ', 'DJ', 'MR', 'PS', 'SO', 'KM'],
    },
    'UA': {
        'name': 'Union Africaine',
        'color': '#a855f7',
        'members': ['DZ', 'AO', 'BJ', 'BW', 'BF', 'BI', 'CM', 'CV', 'CF', 'TD',
                    'KM', 'CG', 'CD', 'DJ', 'EG', 'GQ', 'ER', 'SZ', 'ET', 'GA',
                    'GM', 'GH', 'GN', 'GW', 'CI', 'KE', 'LS', 'LR', 'LY', 'MG',
                    'MW', 'ML', 'MR', 'MU', 'MA', 'MZ', 'NA', 'NE', 'NG', 'RW',
                    'ST', 'SN', 'SC', 'SL', 'SO', 'ZA', 'SS', 'SD', 'TZ', 'TG',
                    'TN', 'UG', 'ZM', 'ZW'],
    },
    'ASEAN': {
        'name': 'ASEAN',
        'color': '#06b6d4',
        'members': ['BN', 'KH', 'ID', 'LA', 'MY', 'MM', 'PH', 'SG', 'TH', 'VN'],
    },
    'OCS': {
        'name': "Organisation de Coopération de Shanghai",
        'color': '#f97316',
        'members': ['CN', 'RU', 'IN', 'PK', 'KZ', 'KG', 'TJ', 'UZ', 'IR'],
    },
}


def create_geopol_entities_routes(ctx: AppContext) -> Blueprint:
    """
    Crée la route /api/geopol/geopolitical-entities.

    Retourne un GeoJSON des zones d'influence géopolitiques (OTAN, BRICS, UE, …)
    en enrichissant le fichier countries_simplified.geojson avec les données d'alliance.
    Attendu par geopol_map.js → addGeopoliticalEntitiesLayer().
    """
    import datetime as _dt
    bp = Blueprint('geopol_entities', __name__, url_prefix='/api/geopol')

    @bp.route('/geopolitical-entities')
    def get_geopolitical_entities():
        try:
            if not os.path.exists(_COUNTRIES_GEOJSON_PATH):
                return jsonify({
                    'type': 'FeatureCollection',
                    'features': [],
                    'error': 'Fichier GeoJSON des pays non disponible',
                }), 503

            with open(_COUNTRIES_GEOJSON_PATH, 'r', encoding='utf-8') as fh:
                countries_geojson = json.load(fh)

            # Mapping code ISO-2 → liste des alliances
            country_alliances: dict = {}
            for alliance_id, alliance_data in _ALLIANCES.items():
                for code in alliance_data['members']:
                    country_alliances.setdefault(code, []).append({
                        'id': alliance_id,
                        'name': alliance_data['name'],
                        'color': alliance_data['color'],
                    })

            enriched = []
            for feature in countries_geojson.get('features', []):
                props = feature.get('properties', {})
                iso2 = (
                    props.get('ISO_A2') or
                    props.get('iso_a2') or
                    (props.get('ADM0_A3', '') or '')[:2]
                )
                if iso2 not in country_alliances:
                    continue
                alliances = country_alliances[iso2]
                primary = alliances[0]
                enriched.append({
                    'type': 'Feature',
                    'geometry': feature['geometry'],
                    'properties': {
                        'name': props.get('NAME') or props.get('name') or props.get('ADMIN', 'Unknown'),
                        'iso_code': iso2,
                        'alliances': alliances,
                        'primary_alliance': primary['name'],
                        'color': primary['color'],
                        'health_status': 'stable',
                        'alliance_count': len(alliances),
                    },
                })

            return jsonify({
                'type': 'FeatureCollection',
                'features': enriched,
                'metadata': {
                    'total_countries': len(enriched),
                    'alliances': list(_ALLIANCES.keys()),
                    'generated_at': _dt.datetime.utcnow().isoformat(),
                },
            }), 200

        except Exception as e:
            return jsonify({
                'type': 'FeatureCollection',
                'features': [],
                'error': str(e),
            }), 500

    return bp


def create_geocoding_routes() -> Blueprint:
    """
    Route /api/geopol/country-coords — source unique de coordonnées pays.

    Retourne le dictionnaire COUNTRY_COORDS du module geo_coding.py
    pour que le frontend (geopol_map.js) n'ait plus de données hardcodées.
    """
    from .geo_coding import COUNTRY_COORDS, get_stats

    bp = Blueprint('geocoding', __name__, url_prefix='/api/geopol')

    @bp.route('/country-coords')
    def country_coords():
        return jsonify(COUNTRY_COORDS)

    @bp.route('/geocoding-stats')
    def geocoding_stats():
        return jsonify(get_stats())

    return bp


def create_profiles_routes() -> Blueprint:
    """
    Routes /api/geopol/profiles — sauvegarde/restauration de profils carte.

    Endpoints attendus par config_manager.js :
      GET    /api/geopol/profiles             -> liste tous les profils
      GET    /api/geopol/profiles/<name>      -> charge un profil
      POST   /api/geopol/profiles             -> sauvegarde un profil
      POST   /api/geopol/profiles/from-state  -> cree un profil depuis l'etat courant
      DELETE /api/geopol/profiles/<name>      -> supprime un profil
      GET    /api/geopol/profiles/validate    -> valide un profil

    Stockage : fichier JSON dans instance/geopol_profiles.json
    """
    import os as _os
    import logging as _logging

    bp = Blueprint('geopol_profiles', __name__, url_prefix='/api/geopol')
    _logger = _logging.getLogger(__name__)

    def _profiles_path():
        from flask import current_app
        return _os.path.join(current_app.instance_path, 'geopol_profiles.json')

    def _load_profiles():
        try:
            path = _profiles_path()
            if _os.path.exists(path):
                import json
                with open(path, 'r', encoding='utf-8') as f:
                    return json.load(f)
        except Exception as e:
            _logger.warning(f"Erreur chargement profils: {e}")
        return {}

    def _save_profiles(profiles):
        try:
            path = _profiles_path()
            _os.makedirs(_os.path.dirname(path), exist_ok=True)
            import json
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(profiles, f, indent=2, ensure_ascii=False)
            return True
        except Exception as e:
            _logger.error(f"Erreur sauvegarde profils: {e}")
            return False

    _DEFAULT_PROFILES = {
        'default': {
            'name': 'default',
            'description': 'Vue par defaut',
            'layers': {},
            'center': [25, 10],
            'zoom': 3,
        },
        'analyst': {
            'name': 'analyst',
            'description': 'Vue analyste — narratives + conflits + entites',
            'layers': {
                'narratives': True, 'conflicts': True,
                'geopolitical_entities': True, 'local_conflicts': True,
            },
            'center': [48, 15],
            'zoom': 4,
        },
        'meteo': {
            'name': 'meteo',
            'description': 'Vue meteo — meteo + foudre + seismes',
            'layers': {
                'weather': True, 'lightning': True, 'earthquakes': True,
            },
            'center': [25, 10],
            'zoom': 3,
        },
    }

    @bp.route('/profiles', methods=['GET'])
    def list_profiles():
        stored = _load_profiles()
        all_profiles = {**_DEFAULT_PROFILES, **stored}
        return jsonify({
            'success': True,
            'profiles': {k: {'name': v.get('name', k), 'description': v.get('description', '')} for k, v in all_profiles.items()},
            'count': len(all_profiles),
        })

    @bp.route('/profiles/<name>', methods=['GET'])
    def get_profile(name):
        stored = _load_profiles()
        if name in stored:
            return jsonify({'success': True, 'profile': stored[name]})
        if name in _DEFAULT_PROFILES:
            return jsonify({'success': True, 'profile': _DEFAULT_PROFILES[name]})
        return jsonify({'success': False, 'error': f'Profil "{name}" introuvable'}), 404

    @bp.route('/profiles', methods=['POST'])
    @superadmin_required
    def save_profile():
        from flask import request
        data = request.get_json()
        if not data or 'name' not in data:
            return jsonify({'success': False, 'error': 'Champ "name" manquant'}), 400
        name = data['name']
        profile = data.get('profile', data)
        profile['name'] = name
        stored = _load_profiles()
        stored[name] = profile
        if _save_profiles(stored):
            return jsonify({'success': True, 'profile': profile})
        return jsonify({'success': False, 'error': 'Erreur de sauvegarde'}), 500

    @bp.route('/profiles/from-state', methods=['POST'])
    @superadmin_required
    def create_from_state():
        from flask import request
        from datetime import datetime as _dt
        data = request.get_json()
        if not data or 'name' not in data:
            return jsonify({'success': False, 'error': 'Champ "name" manquant'}), 400
        name = data['name']
        profile = {
            'name': name,
            'description': data.get('description', ''),
            'layers': data.get('current_state', {}).get('layers', {}),
            'center': data.get('current_state', {}).get('center', [25, 10]),
            'zoom': data.get('current_state', {}).get('zoom', 3),
            'created_at': _dt.now().isoformat(),
        }
        stored = _load_profiles()
        stored[name] = profile
        if _save_profiles(stored):
            return jsonify({'success': True, 'profile': profile})
        return jsonify({'success': False, 'error': 'Erreur de sauvegarde'}), 500

    @bp.route('/profiles/<name>', methods=['DELETE'])
    @superadmin_required
    def delete_profile(name):
        stored = _load_profiles()
        if name in stored:
            del stored[name]
            _save_profiles(stored)
            return jsonify({'success': True})
        if name in _DEFAULT_PROFILES:
            return jsonify({'success': False, 'error': 'Impossible de supprimer un profil par defaut'}), 400
        return jsonify({'success': False, 'error': f'Profil "{name}" introuvable'}), 404

    @bp.route('/profiles/validate', methods=['GET'])
    def validate_profile():
        from flask import request
        data = request.get_json(silent=True) or {}
        name = data.get('name', '')
        stored = _load_profiles()
        all_profiles = {**_DEFAULT_PROFILES, **stored}
        valid = name in all_profiles
        return jsonify({'success': True, 'valid': valid})

    return bp
