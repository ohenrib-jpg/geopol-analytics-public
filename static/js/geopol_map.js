// =============================================================================
// geopol_map.js — GEOPOL Analytics Strategic Map
// Refonte v2 — 2026-03-14 ; audit /map lots 1-2 — 2026-10 (AUDIT_CARTE_2026-10.md)
// Dépend de : static/js/map_safe.js (insertion sûre), static/js/osome_platform_blocs.js (blocs OSoME)
// =============================================================================

// Insertion sûre (audit /map C19) : tout texte venu d'une source externe passe par ces aides
const _S = (typeof window !== 'undefined' && window.MapSafe) || {
    escHtml: v => String(v == null ? '' : v).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])),
    safeUrl: u => (typeof u === 'string' && /^https?:\/\/[^\s"'<>`]+$/i.test(u.trim())) ? u.trim() : '',
    safeColor: (c, f) => /^#[0-9a-f]{3,8}$/i.test(String(c)) ? c : (f || '#888'),
    sanitizeHtml: h => String(h == null ? '' : h).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])),
};

// Traduction des textes générés ici (audit /map A8) : static/js/map_i18n.js ; sans lui, le texte français d'origine
const _T = (typeof window !== 'undefined' && window.MapI18n) || {
    tr: (k, f, v) => String(f).replace(/\{(\w+)\}/g, (m, n) => (v && v[n] != null ? v[n] : m)),
    num: (v, d, signed) => { const n = Number(v); if (!Number.isFinite(n)) return ''; const t = n.toFixed(d === undefined ? 2 : d); return signed && n > 0 ? '+' + t : t; },
    lang: () => 'fr',
};
const _tr = (key, fallback, vars) => _escHtml(_T.tr(key, fallback, vars));    // texte traduit prêt pour du HTML

// Accessibilité (audit /map A9) : static/js/map_a11y.js ; sans lui, panneau inchangé (pas d'ARIA ni de réglage de mouvement)
const _A = (typeof window !== 'undefined' && window.MapA11y) || {
    initTabs: () => null, statusLabel: (s, tr, tip) => tip || '', reducedMotion: () => false,
};

// ---------------------------------------------------------------------------
// GLOBALS
// ---------------------------------------------------------------------------
let map;
let geojsonLayer;
let currentCountry = null;

// Layers
let narrativesLayer = null;
let geopoliticalLayerGroup = null;
let sdrNetworkLayerGroup = null;
let osomeLayerGroup = null;
let earthquakesLayerGroup = null;
let airTrafficLayerGroup = null;
let maritimeTrafficLayerGroup = null;
let conflictsLayerGroup = null;
let rssGeoLayerGroup = null;
let marketAnomaliesLayerGroup = null;
let localConflictsLayerGroup = null;
let lightningLayerGroup = null;
let cablesLayerGroup = null;
let landingPointsLayerGroup = null;

// State
let narrativesPeriod = 7;
let currentPatterns = [];
let osomePeriod = 7;
let osomeNetworkData = null;
let currentMagnitudeFilter = 4.5;
// (zone selectors supprimés — snapshot mondial pour air + maritime)
let conflictsDays = 7;
let localConflictsDays = 7;
let lightningMaxAge = 180; // minutes
let lightningRefreshInterval = null;
let weatherStationsData = null;
let windVelocityLayer = null;
let windRefreshInterval = null;
let weatherHeatLayer = null;
let globalTimelineHours = 168; // 7 days default

// Intervals
let airTrafficRefreshInterval = null;
let maritimeRefreshInterval = null;
let earthquakesRefreshInterval = null;
let conflictsRefreshInterval = null;

// Config
const CONFIG = {
    geojsonUrl: '/static/data/countries_simplified.geojson',
    apiBaseUrl: '/api/geopol',
    defaultCenter: [25, 10],
    defaultZoom: 3,
    maxZoom: 18,
    minZoom: 2,
    pmtilesUrl: '/static/data/basemap.pmtiles',
    pmtilesFlavor: 'dark',
    tileAttribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OSM</a> | <a href="https://protomaps.com">Protomaps</a> | GEOPOL Analytics',
};

const FLAGS = {
    'FR':'&#x1F1EB;&#x1F1F7;','US':'&#x1F1FA;&#x1F1F8;','GB':'&#x1F1EC;&#x1F1E7;','DE':'&#x1F1E9;&#x1F1EA;',
    'ES':'&#x1F1EA;&#x1F1F8;','IT':'&#x1F1EE;&#x1F1F9;','CN':'&#x1F1E8;&#x1F1F3;','JP':'&#x1F1EF;&#x1F1F5;',
    'RU':'&#x1F1F7;&#x1F1FA;','BR':'&#x1F1E7;&#x1F1F7;','IN':'&#x1F1EE;&#x1F1F3;','CA':'&#x1F1E8;&#x1F1E6;',
    'AU':'&#x1F1E6;&#x1F1FA;','MX':'&#x1F1F2;&#x1F1FD;','KR':'&#x1F1F0;&#x1F1F7;','SA':'&#x1F1F8;&#x1F1E6;',
    'TR':'&#x1F1F9;&#x1F1F7;','PL':'&#x1F1F5;&#x1F1F1;','NL':'&#x1F1F3;&#x1F1F1;','BE':'&#x1F1E7;&#x1F1EA;',
    'UA':'&#x1F1FA;&#x1F1E6;','IL':'&#x1F1EE;&#x1F1F1;','IR':'&#x1F1EE;&#x1F1F7;','EG':'&#x1F1EA;&#x1F1EC;',
    'NG':'&#x1F1F3;&#x1F1EC;','ZA':'&#x1F1FF;&#x1F1E6;',
};

const COUNTRY_COORDS = {
    'FR':[46.2276,2.2137],'DE':[51.1657,10.4515],'UK':[55.3781,-3.4360],'GB':[55.3781,-3.4360],
    'US':[37.0902,-95.7129],'ES':[40.4637,-3.7492],'IT':[41.8719,12.5674],
    'CN':[35.8617,104.1954],'JP':[36.2048,138.2529],'RU':[61.5240,105.3188],
    'BR':[-14.2350,-51.9253],'IN':[20.5937,78.9629],'CA':[56.1304,-106.3468],
    'AU':[-25.2744,133.7751],'MX':[23.6345,-102.5528],'KR':[35.9078,127.7669],
    'SA':[23.8859,45.0792],'TR':[38.9637,35.2433],'PL':[51.9194,19.1451],
    'NL':[52.1326,5.2913],'BE':[50.5039,4.4699],'UA':[48.3794,31.1656],
    'IL':[31.0461,34.8516],'IR':[32.4279,53.6880],'EG':[26.8206,30.8025],
    'NG':[9.082,8.6753],'ZA':[-30.5595,22.9375],'SE':[60.1282,18.6435],
    'NO':[60.472,8.4689],'FI':[61.9241,25.7482],'DK':[56.2639,9.5018],
    'AT':[47.5162,14.5501],'CH':[46.8182,8.2275],'PT':[39.3999,-8.2245],
    'GR':[39.0742,21.8243],'CZ':[49.8175,15.473],'RO':[45.9432,24.9668],
    'HU':[47.1625,19.5033],'BG':[42.7339,25.4858],'TH':[15.87,100.9925],
    'VN':[14.0583,108.2772],'PH':[12.8797,121.774],'ID':[-0.7893,113.9213],
    'MY':[4.2105,101.9758],'SG':[1.3521,103.8198],'PK':[30.3753,69.3451],
    'BD':[23.685,90.3563],'LK':[7.8731,80.7718],'AF':[33.9391,67.7099],
    'IQ':[33.2232,43.6793],'SY':[34.8021,38.9968],'LB':[33.8547,35.8623],
    'JO':[30.5852,36.2384],'KW':[29.3117,47.4818],'QA':[25.3548,51.1839],
    'AE':[23.4241,53.8478],'OM':[21.4735,55.9754],'YE':[15.5527,48.5164],
    'ET':[9.145,40.4897],'KE':[-0.0236,37.9062],'TZ':[-6.369,34.8888],
    'DZ':[28.0339,1.6596],'MA':[31.7917,-7.0926],'TN':[33.8869,9.5375],
    'LY':[26.3351,17.2283],'SD':[12.8628,30.2176],'CO':[4.5709,-74.2973],
    'VE':[6.4238,-66.5897],'PE':[-9.19,-75.0152],'CL':[-35.6751,-71.543],
    'AR':[-38.4161,-63.6167],'CU':[21.5218,-77.7812],
};


const VESSEL_COLORS = {
    cargo: '#1E90FF', tanker: '#FF8C00', passenger: '#00e5ff',
    military: '#ff6b6b', fishing: '#90EE90',
};

// ---------------------------------------------------------------------------
// INITIALIZATION
// ---------------------------------------------------------------------------
function initMap() {
    map = L.map('map', {
        center: CONFIG.defaultCenter,
        zoom: CONFIG.defaultZoom,
        maxZoom: CONFIG.maxZoom,
        minZoom: CONFIG.minZoom,
        zoomControl: true,
        worldCopyJump: false,
        maxBounds: [[-85, -180], [85, 180]],
        maxBoundsViscosity: 0.5,
        // « Réduire les animations » : pas de zoom animé ni de fondu (A9)
        ...(_A.reducedMotion(window) ? { zoomAnimation: false, fadeAnimation: false, markerZoomAnimation: false } : {}),
    });

    // PMTiles local — basemap pane (sous le GeoJSON, non-interactif)
    var basemapPane = map.createPane('basemapPane');
    basemapPane.style.zIndex = 100;
    basemapPane.style.pointerEvents = 'none';
    protomapsL.leafletLayer({
        url: CONFIG.pmtilesUrl,
        flavor: CONFIG.pmtilesFlavor,
        attribution: CONFIG.tileAttribution,
        pane: 'basemapPane',
    }).addTo(map);

    // Narratives layer group
    narrativesLayer = L.layerGroup().addTo(map);

    // Init panes
    _createPane('geopoliticalPane', 450, true); // noPointerEvents par défaut — activé dans toggleGeopoliticalEntities
    _createPane('sdrNetworkPane', 455);
    _createPane('osomePane', 460);
    _createPane('weatherPane', 500);
    _createPane('windPane', 510);
    _createPane('earthquakesPane', 550);
    _createPane('narrativesPane', 650, true); // noPointerEvents
    _createPane('rssGeoPane', 440);
    _createPane('marketAnomaliesPane', 445);
    _createPane('conflictsPane', 560);
    _createPane('lightningPane', 565);
    _createPane('cablesPane', 395);
    _createPane('maritimeTrafficPane', 910);
    _createPane('airTrafficPane', 912);

    // Satellite Intelligence Manager
    if (typeof SatelliteIntelligenceManager !== 'undefined') {
        window.satIntel = new SatelliteIntelligenceManager(map);
        window.satIntel.initPanes();
    }

    // Load base GeoJSON
    loadGeoJSON();
}

function _createPane(name, zIndex, noPointerEvents) {
    if (!map.getPane(name)) {
        const pane = map.createPane(name);
        pane.style.zIndex = zIndex;
        if (noPointerEvents) pane.style.pointerEvents = 'none';
    }
}

// ---------------------------------------------------------------------------
// GEOJSON COUNTRIES
// ---------------------------------------------------------------------------
function loadGeoJSON() {
    fetch(CONFIG.geojsonUrl)
        .then(r => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
        .then(data => {
            geojsonLayer = L.geoJSON(data, {
                style: styleCountry,
                onEachFeature: onEachCountry,
            }).addTo(map);
        })
        .catch(err => console.error('[GeoJSON] Load failed:', err));
}

function styleCountry() {
    return { fillColor: '#1a2332', weight: 0.5, opacity: 0.8, color: '#2d3a4a', fillOpacity: 0.7 };
}

function onEachCountry(feature, layer) {
    layer.on({ mouseover: highlightCountry, mouseout: resetHighlight, click: onCountryClick });
    const name = feature.properties.NAME || feature.properties.name || '';
    if (name) layer.bindTooltip(name, { permanent: false, direction: 'top', className: '' });
}

function highlightCountry(e) {
    e.target.setStyle({ weight: 2, color: '#f59e0b', fillOpacity: 0.9 });
    if (!L.Browser.ie && !L.Browser.opera && !L.Browser.edge) e.target.bringToFront();
}

function resetHighlight(e) {
    if (currentCountry && e.target.feature.properties.ISO_A2 === currentCountry.code) return;
    geojsonLayer.resetStyle(e.target);
}

function onCountryClick(e) {
    const props = e.target.feature.properties;
    const codePriority = [props.WB_A2, props.ISO_A2_EH, props.FIPS_10, props.iso_a2, props.ISO2, props.ISO_A2];
    let code = null;
    for (const c of codePriority) {
        if (c && c !== '-99' && c !== '-099') { code = c.toUpperCase(); break; }
    }
    if (!code) {
        const nameMap = {'France':'FR','Spain':'ES','Germany':'DE','Italy':'IT','United Kingdom':'GB','United States':'US','China':'CN','Japan':'JP','Russia':'RU','Brazil':'BR','India':'IN','Canada':'CA','Australia':'AU'};
        code = nameMap[props.NAME] || nameMap[props.NAME_EN] || null;
    }
    if (!code) return;

    map.fitBounds(e.target.getBounds(), { padding: [50, 50], maxZoom: 6 });
    loadCountryData(code, props.NAME || props.NAME_EN || code);
}

// ---------------------------------------------------------------------------
// COUNTRY DATA DISPLAY
// ---------------------------------------------------------------------------
async function loadCountryData(code, name) {
    showLoading(name);
    try {
        const ctrl = new AbortController();
        const timer = setTimeout(() => ctrl.abort(), 15000);
        const r = await fetch(CONFIG.apiBaseUrl + '/country/' + code, { signal: ctrl.signal });
        clearTimeout(timer);
        if (!r.ok) throw new Error('HTTP ' + r.status);
        const data = await r.json();
        if (data.success && data.snapshot) {
            currentCountry = { code, name, data: data.snapshot };
            displayCountryData(data.snapshot);
            _setSourceHealth('worldbank', 'ok');
        } else {
            throw new Error(data.error || 'No data');
        }
    } catch (err) {
        showError(err.name === 'AbortError'
            ? 'Timeout — données non disponibles pour ' + name
            : 'Données non disponibles pour ' + name);
        _setSourceHealth('worldbank', 'err');
    }
}

function displayCountryData(s) {
    const flag = FLAGS[s.country_code] || '&#127758;';
    const fmt = s.formatted || {};

    let html = `<div class="country-header">
        <div class="country-flag">${flag}</div>
        <div class="country-info"><h2>${_escHtml(s.country_name)}</h2><div class="code">${_escHtml(s.country_code)} &middot; ${_escHtml(s.data_year || 'N/A')}</div></div>
    </div>`;

    html += `<div class="data-section"><h3>${_tr('map.cp_economy', 'Économie')}</h3>
        <div class="data-row"><span class="data-label">${_tr('map.cp_gdp', 'PIB')}</span><span class="data-value">${_escHtml(fmt.gdp || 'N/A')}</span></div>
        <div class="data-row"><span class="data-label">${_tr('map.cp_gdp_pc', 'PIB/hab')}</span><span class="data-value">${_fmtCurrency(s.gdp_per_capita)}</span></div>`;
    if (s.gdp_growth != null) html += `<div class="data-row"><span class="data-label">${_tr('map.cp_growth', 'Croissance')}</span><span class="data-value ${s.gdp_growth>=0?'positive':'negative'}">${s.gdp_growth>=0?'+':''}${s.gdp_growth.toFixed(1)}%</span></div>`;
    if (s.unemployment != null) html += `<div class="data-row"><span class="data-label">${_tr('map.cp_unemployment', 'Chômage')}</span><span class="data-value">${s.unemployment.toFixed(1)}%</span></div>`;
    if (s.inflation != null) html += `<div class="data-row"><span class="data-label">${_tr('map.cp_inflation', 'Inflation')}</span><span class="data-value">${s.inflation.toFixed(1)}%</span></div>`;
    html += '</div>';

    html += `<div class="data-section"><h3>${_tr('map.cp_demography', 'Démographie')}</h3>
        <div class="data-row"><span class="data-label">${_tr('map.cp_population', 'Population')}</span><span class="data-value">${_escHtml(fmt.population || 'N/A')}</span></div>`;
    if (s.urban_population != null) html += `<div class="data-row"><span class="data-label">${_tr('map.cp_urbanisation', 'Urbanisation')}</span><span class="data-value">${s.urban_population.toFixed(1)}%</span></div>`;
    if (s.life_expectancy != null) html += `<div class="data-row"><span class="data-label">${_tr('map.cp_life_exp', 'Espérance de vie')}</span><span class="data-value">${s.life_expectancy.toFixed(1)} ${_tr('map.cp_years', 'ans')}</span></div>`;
    html += '</div>';

    if (s.military_spending_pct != null) {
        const mi = s.scores?.military_intensity || 'UNKNOWN';
        html += `<div class="data-section"><h3>${_tr('map.cp_military', 'Militaire')}</h3>
            <div class="data-row"><span class="data-label">${_tr('map.cp_mil_spend', 'Dépenses (% PIB)')}</span><span class="data-value">${s.military_spending_pct.toFixed(2)}%</span></div>
            <div class="data-row"><span class="data-label">${_tr('map.cp_intensity', 'Intensité')}</span><span class="data-value"><span class="score-badge score-${_intensityCls(mi)}">${_escHtml(mi)}</span></span></div>
        </div>`;
    }

    if (s.pm25 != null) {
        const er = s.scores?.environmental_risk || 'UNKNOWN';
        html += `<div class="data-section"><h3>${_tr('map.cp_environment', 'Environnement')}</h3>
            <div class="data-row"><span class="data-label">PM2.5</span><span class="data-value">${s.pm25.toFixed(1)} ug/m3</span></div>
            <div class="data-row"><span class="data-label">${_tr('map.cp_risk', 'Risque')}</span><span class="data-value"><span class="score-badge score-${_riskCls(er)}">${_escHtml(er)}</span></span></div>
        </div>`;
    }

    html += `<div class="metadata">${_tr('map.cp_source', 'Source')}: ${_escHtml(s.source)} &middot; ${_tr('map.cp_updated', 'MAJ')}: ${_escHtml(new Date(s.last_updated).toLocaleString(_T.lang()))}</div>`;

    document.getElementById('sidebar-content').innerHTML = html;
    // Show sidebar
    const sb = document.getElementById('sidebar');
    if (sb && sb.classList.contains('hidden')) toggleSidebar();
}

function showLoading(name) {
    document.getElementById('sidebar-content').innerHTML = `<div class="loading"><div class="spinner"></div><p>${_tr('map.cp_loading', 'Chargement {name}…', { name })}</p></div>`;
}

function showError(msg) {
    document.getElementById('sidebar-content').innerHTML = `<div class="placeholder-msg"><span class="ph-icon" style="color:var(--danger);">&#9888;</span><p style="color:var(--danger);">${_escHtml(msg)}</p></div>`;
}

function _fmtCurrency(v) {
    if (v == null) return 'N/A';
    return new Intl.NumberFormat('fr-FR', { style: 'currency', currency: 'USD', minimumFractionDigits: 0, maximumFractionDigits: 0 }).format(v);
}
function _intensityCls(i) { return {LOW:'low',MEDIUM:'medium',HIGH:'high',VERY_HIGH:'critical'}[i] || 'unknown'; }
function _riskCls(r) { return {LOW:'low',MEDIUM:'medium',HIGH:'high',CRITICAL:'critical'}[r] || 'unknown'; }

// ---------------------------------------------------------------------------
// SOURCE HEALTH MANAGEMENT
// ---------------------------------------------------------------------------
function _setSourceHealth(source, status) {
    const dot = document.getElementById('src-' + source);
    if (!dot) return;
    dot.className = 'source-dot ' + status;
}

function checkSourceHealth() {
    // Quick health checks for each source
    const checks = [
        { id: 'worldbank', url: CONFIG.apiBaseUrl + '/status' },
        { id: 'meteo', url: '/api/weather/health' },
        { id: 'usgs', url: '/api/earthquakes/health' },
        { id: 'narrative', url: '/api/geo-narrative/health' },
    ];
    // Signals health (multi-source)
    fetch('/api/signals/health', { signal: AbortSignal.timeout(5000) })
        .then(r => r.ok ? r.json() : null)
        .then(data => {
            if (!data || !data.sources) return;
            const s = data.sources;
            if (s.gdelt) _setSourceHealth('gdelt', (s.gdelt.status === 'available' || s.gdelt.status === 'ok') ? 'ok' : 'warn');
            if (s.acled) _setSourceHealth('acled', s.acled.status === 'available' ? 'ok' : s.acled.status === 'no_credentials' ? 'warn' : 'err');
            if (s.rss) _setSourceHealth('rss', s.rss.status === 'available' ? 'ok' : 'warn');
        })
        .catch(() => {
            _setSourceHealth('gdelt', 'err');
            _setSourceHealth('acled', 'err');
        });
    checks.forEach(c => {
        fetch(c.url, { signal: AbortSignal.timeout(5000) })
            .then(r => _setSourceHealth(c.id, r.ok ? 'ok' : 'warn'))
            .catch(() => _setSourceHealth(c.id, 'err'));
    });
}

// ---------------------------------------------------------------------------
// TIMELINE
// ---------------------------------------------------------------------------
function setTimelinePreset(hours) {
    globalTimelineHours = hours;
    document.getElementById('timelineSlider').value = hours;
    _updateTimelineDisplay(hours);

    // Update active preset button
    document.querySelectorAll('.timeline-preset').forEach(btn => {
        btn.classList.toggle('active', parseInt(btn.dataset.hours) === hours);
    });

    // Propagate to active layers
    _propagateTimeline(hours);
}

function onTimelineSlide(val) {
    const hours = parseInt(val);
    globalTimelineHours = hours;
    _updateTimelineDisplay(hours);

    // Deselect preset buttons
    document.querySelectorAll('.timeline-preset').forEach(btn => btn.classList.remove('active'));
    // Select matching if exists
    document.querySelectorAll('.timeline-preset').forEach(btn => {
        if (parseInt(btn.dataset.hours) === hours) btn.classList.add('active');
    });

    // Debounced propagation
    clearTimeout(window._timelineDebounce);
    window._timelineDebounce = setTimeout(() => _propagateTimeline(hours), 300);
}

function _updateTimelineDisplay(hours) {
    const el = document.getElementById('timelineValue');
    if (!el) return;
    if (hours < 24) el.textContent = hours + 'h';
    else if (hours < 168) el.textContent = Math.round(hours/24) + ' jours';
    else el.textContent = Math.round(hours/24) + 'j';
}

function _propagateTimeline(hours) {
    const days = Math.max(1, Math.min(30, Math.round(hours / 24)));
    const on = id => !!document.getElementById(id)?.checked;
    // Chaque couche garde son curseur ; la fenêtre du bas les règle toutes d'un coup (audit /map, C21 :
    // « Couverture RSS » et « Tensions locales » ne la suivaient pas)
    const sync = (valueId, sliderId) => {
        const v = document.getElementById(valueId); if (v) v.textContent = days;
        const sl = document.getElementById(sliderId); if (sl) sl.value = days;
    };

    narrativesPeriod = days;      sync('narratives-days-value', 'narratives-days-slider');
    osomePeriod = days;           sync('osome-days-value', 'osome-days-slider');
    conflictsDays = days;         sync('conflicts-days-value', 'conflicts-days-slider');
    localConflictsDays = days;    sync('local-conflicts-days-value', 'local-conflicts-days-slider');

    if (on('toggle-narratives')) loadNarrativesData();
    if (on('toggle-osome')) loadOSoMENetwork();
    if (on('toggle-conflicts')) loadConflictsLayer();
    if (on('toggle-local-conflicts')) loadLocalConflictsLayer();
    if (on('toggle-rss-geo')) loadRSSGeoLayer();            // lit globalTimelineHours

    // Globe 3D : mêmes jours (recharge les couches visibles qui en dépendent)
    if (window.globe3d && typeof window.globe3d.setDays === 'function') window.globe3d.setDays(days);
}

// ---------------------------------------------------------------------------
// PANEL TABS
// ---------------------------------------------------------------------------
// Onglets du panneau : rôles ARIA et clavier câblés par MapA11y.initTabs (audit /map, A9). Sans lui (script absent),
// le comportement historique est conservé.
let _tabsController = null;
function switchTab(tabId) {
    if (_tabsController) { _tabsController.select(tabId); return; }
    document.querySelectorAll('.panel-tab').forEach(t => t.classList.remove('active'));
    document.querySelectorAll('.tab-content').forEach(t => t.classList.remove('active'));
    const tab = document.querySelector(`.panel-tab[data-tab="${tabId}"]`);
    const content = document.getElementById(tabId);
    if (tab) tab.classList.add('active');
    if (content) content.classList.add('active');
}

function _updateTabDots() {
    // Géo dot
    const geoActive = document.getElementById('toggle-geopol-entities')?.checked
        || document.getElementById('toggle-narratives')?.checked
        || document.getElementById('toggle-osome')?.checked
        || document.getElementById('toggle-osome-flows')?.checked;
    _setTabDot('tab-dot-geo', geoActive);

    // Signaux dot
    const signalsActive = document.getElementById('toggle-conflicts')?.checked
        || document.getElementById('toggle-rss-geo')?.checked
        || document.getElementById('toggle-market-anomalies')?.checked
        || document.getElementById('toggle-local-conflicts')?.checked;
    _setTabDot('tab-dot-signals', signalsActive);

    // Env dot (climat + séismes + foudre + SDR)
    const envActive = document.getElementById('toggle-climate')?.checked
        || document.getElementById('toggle-weather-3d')?.checked
        || document.getElementById('toggle-earthquakes')?.checked
        || document.getElementById('toggle-lightning')?.checked
        || document.getElementById('toggle-sdr')?.checked;
    _setTabDot('tab-dot-env', envActive);

    // Mobilité dot
    const mobActive = document.getElementById('toggle-airtraffic')?.checked
        || document.getElementById('toggle-maritime')?.checked
        || document.getElementById('toggle-cables')?.checked;
    _setTabDot('tab-dot-mobility', mobActive);

    // Satellite dot
    const satActive = document.getElementById('toggle-fires')?.checked
        || document.getElementById('toggle-fires-3d')?.checked
        || document.getElementById('toggle-nightlights')?.checked
        || document.getElementById('toggle-modis')?.checked;
    _setTabDot('tab-dot-satellite', satActive);
}

function _setTabDot(id, active) {
    const el = document.getElementById(id);
    if (!el) return;
    el.classList.toggle('active', !!active);
    // Le point est décoratif (aria-hidden) : l'information « des couches sont actives » est dite en texte caché
    const hidden = el.parentElement && el.parentElement.querySelector('.tab-dot-text');
    if (hidden) hidden.textContent = active ? ' (' + _T.tr('map.tab_has_active', 'couches actives') + ')' : '';
}

function toggleSidebar() {
    const sb = document.getElementById('sidebar');
    const icon = document.getElementById('toggle-sidebar-icon');
    if (!sb) return;
    sb.classList.toggle('hidden');
    if (icon) icon.innerHTML = sb.classList.contains('hidden') ? '&#9664;' : '&#9654;';
    if (map) setTimeout(() => map.invalidateSize(), 300);
}

// Show/hide sub-controls when parent toggle changes
function _syncSubControls(toggleId, subId) {
    const cb = document.getElementById(toggleId);
    const sub = document.getElementById(subId);
    if (cb && sub) sub.style.display = cb.checked ? 'block' : 'none';
}

// ---------------------------------------------------------------------------
// GEOPOLITICAL ENTITIES
// ---------------------------------------------------------------------------
function addGeopoliticalEntitiesLayer() {
    if (!map) return;
    if (!geopoliticalLayerGroup) geopoliticalLayerGroup = L.layerGroup();

    fetch('/api/geopol/geopolitical-entities')
        .then(r => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
        .then(data => {
            if (!data || !data.features) return;
            geopoliticalLayerGroup.clearLayers();
            const layer = L.geoJSON(data, {
                pane: 'geopoliticalPane',
                style: function(f) {
                    const c = f.properties.color;
                    return c ? { fillColor: c, color: c, weight: 2, opacity: 0.8, fillOpacity: 0.5 }
                        : { fillColor: '#3388ff', weight: 2, opacity: 0.7, fillOpacity: 0.3 };
                },
                onEachFeature: function(f, layer) {
                    const p = f.properties;
                    let alliances = '';
                    if (p.alliances?.length) {
                        alliances = p.alliances.map(a =>
                            `<span style="background:${_S.safeColor(a.color, '#3388ff')};color:#fff;padding:2px 6px;border-radius:3px;margin:2px;display:inline-block;font-size:10px;">${_escHtml(a.name)}</span>`
                        ).join(' ');
                    }
                    layer.bindPopup(`<div style="min-width:180px">
                        <h4 style="margin:0 0 6px;color:#f59e0b;">${_escHtml(p.name || _T.tr('map.pop_zone', 'Zone'))}</h4>
                        ${p.iso_code ? '<p style="margin:2px 0"><strong>'+_tr('map.pop_code', 'Code')+':</strong> '+_escHtml(p.iso_code)+'</p>' : ''}
                        ${p.primary_alliance ? '<p style="margin:2px 0"><strong>'+_tr('map.pop_alliance', 'Alliance')+':</strong> '+_escHtml(p.primary_alliance)+'</p>' : ''}
                        ${alliances ? '<div style="margin-top:6px">'+alliances+'</div>' : ''}
                    </div>`);
                }
            });
            geopoliticalLayerGroup.addLayer(layer);
            if (!map.hasLayer(geopoliticalLayerGroup)) geopoliticalLayerGroup.addTo(map);
        })
        .catch(err => console.warn('[Geopolitical] Load failed:', err));
}

function toggleGeopoliticalEntities(enabled) {
    if (!map) return;
    const pane = map.getPane('geopoliticalPane');
    if (enabled) {
        if (pane) pane.style.pointerEvents = 'auto';
        if (!geopoliticalLayerGroup || geopoliticalLayerGroup.getLayers().length === 0) {
            addGeopoliticalEntitiesLayer();
        } else if (!map.hasLayer(geopoliticalLayerGroup)) {
            geopoliticalLayerGroup.addTo(map);
        }
    } else {
        if (pane) pane.style.pointerEvents = 'none';
        if (geopoliticalLayerGroup && map.hasLayer(geopoliticalLayerGroup)) map.removeLayer(geopoliticalLayerGroup);
    }
    _setToggleStatus('status-geopol-entities', enabled ? 'on' : '');
    _syncGlobeLayer('entities', enabled);
    _updateTabDots();
}

// ---------------------------------------------------------------------------
// NARRATIVES (transnational patterns)
// ---------------------------------------------------------------------------
function toggleNarrativesLayer(enabled) {
    _syncSubControls('toggle-narratives', 'sub-narratives');
    const statsEl = document.getElementById('narratives-stats');
    if (enabled) {
        _setToggleStatus('status-narratives', 'on');
        loadNarrativesData();
        if (statsEl) statsEl.classList.add('visible');
    } else {
        _setToggleStatus('status-narratives', '');
        clearNarrativesLayer();
        if (statsEl) statsEl.classList.remove('visible');
    }
    _syncGlobeLayer('narratives', enabled);
    _updateTabDots();
}

async function loadNarrativesData() {
    try {
        const r = await fetch('/api/geo-narrative/geojson?days=' + narrativesPeriod + '&min_countries=2');
        if (!r.ok) throw new Error('HTTP ' + r.status);
        const data = await r.json();
        currentPatterns = data.patterns || [];
        drawNarrativesLayer(currentPatterns);
        _updateNarrativesStats(currentPatterns);
        _setSourceHealth('narrative', 'ok');
        if (currentPatterns.length === 0) _setToggleStatus('status-narratives', 'on');
    } catch (err) {
        console.warn('[Narratives] Load failed:', err);
        drawNarrativesLayer([]);
        _setToggleStatus('status-narratives', 'err');
        _setSourceHealth('narrative', 'err');
    }
}

window.updateNarrativesPeriod = function(days) {
    narrativesPeriod = parseInt(days);
    const el = document.getElementById('narratives-days-value');
    if (el) el.textContent = days;
    if (document.getElementById('toggle-narratives')?.checked) loadNarrativesData();
};

function drawNarrativesLayer(patterns) {
    clearNarrativesLayer();
    if (!map || !patterns?.length) return;

    // Compter patterns par pays
    const counts = {};
    patterns.forEach(p => (p.countries || []).forEach(c => { counts[c] = (counts[c] || 0) + 1; }));

    // Agréger les liens par paire de pays (éviter les doublons)
    const linkMap = {};
    patterns.forEach(p => {
        const cs = p.countries || [];
        for (let i = 0; i < cs.length; i++) {
            for (let j = i + 1; j < cs.length; j++) {
                const key = [cs[i], cs[j]].sort().join('-');
                if (!linkMap[key]) linkMap[key] = { a: cs[i], b: cs[j], strength: 0, count: 0 };
                linkMap[key].strength = Math.max(linkMap[key].strength, p.strength || 1);
                linkMap[key].count++;
            }
        }
    });

    // Dessiner les liens (arcs courbés, dédupliqués)
    Object.values(linkMap).forEach(link => {
        const a = COUNTRY_COORDS[link.a], b = COUNTRY_COORDS[link.b];
        if (!a || !b) return;
        const arcPts = _narrativeArc(a, b, 12);
        const w = Math.min(2.5, 0.6 + link.count * 0.3);
        const op = Math.min(0.55, 0.15 + link.count * 0.05);
        L.polyline(arcPts, {
            pane: 'narrativesPane', color: '#34d399', weight: w, opacity: op,
            smoothFactor: 1.5, interactive: false,
            dashArray: link.count < 3 ? '6 4' : null
        }).addTo(narrativesLayer);
    });

    // Dessiner les nœuds pays (par-dessus les liens)
    const maxCount = Math.max(1, ...Object.values(counts));
    Object.entries(counts).forEach(([country, count]) => {
        const coords = COUNTRY_COORDS[country];
        if (!coords) return;
        const r = 4 + (count / maxCount) * 6;
        const op = 0.5 + (count / maxCount) * 0.4;

        // Halo externe
        L.circleMarker(coords, {
            radius: r + 4, color: 'transparent', fillColor: '#60a5fa', fillOpacity: op * 0.2, weight: 0
        }).addTo(narrativesLayer);

        // Nœud principal
        const m = L.circleMarker(coords, {
            radius: r, color: '#1e40af', fillColor: '#60a5fa', fillOpacity: op, weight: 1.2
        });
        m.bindPopup('<div style="padding:6px"><strong>' + _escHtml(country) + '</strong><br>' + _tr('map.pop_patterns', 'Patterns') + ': ' + count + '</div>');
        m.addTo(narrativesLayer);
    });
}

function _narrativeArc(a, b, segments) {
    // Arc courbé entre deux points (déviation perpendiculaire proportionnelle à la distance)
    const pts = [];
    const dLat = b[0] - a[0], dLng = b[1] - a[1];
    const dist = Math.sqrt(dLat * dLat + dLng * dLng);
    // Déviation perpendiculaire (courbure)
    const offset = dist * 0.15;
    const perpLat = -dLng / dist * offset;
    const perpLng = dLat / dist * offset;
    for (let i = 0; i <= segments; i++) {
        const t = i / segments;
        const s = Math.sin(t * Math.PI); // parabole 0→1→0
        pts.push([
            a[0] + dLat * t + perpLat * s,
            a[1] + dLng * t + perpLng * s
        ]);
    }
    return pts;
}

function clearNarrativesLayer() {
    if (narrativesLayer) narrativesLayer.clearLayers();
}

function _updateNarrativesStats(patterns) {
    const ce = document.getElementById('narratives-count');
    const co = document.getElementById('narratives-countries');
    if (ce) ce.textContent = patterns.length;
    if (co) {
        const s = new Set();
        patterns.forEach(p => (p.countries || []).forEach(c => s.add(c)));
        co.textContent = s.size;
    }
}

// ---------------------------------------------------------------------------
// SDR NETWORK
// ---------------------------------------------------------------------------
function toggleSDRNetwork(enabled) {
    if (enabled) {
        if (!sdrNetworkLayerGroup) addSDRNetworkLayer();
        else if (!map.hasLayer(sdrNetworkLayerGroup)) sdrNetworkLayerGroup.addTo(map);
        _setToggleStatus('status-sdr', 'on');
    } else {
        if (sdrNetworkLayerGroup && map.hasLayer(sdrNetworkLayerGroup)) map.removeLayer(sdrNetworkLayerGroup);
        _setToggleStatus('status-sdr', '');
    }
    _syncGlobeLayer('sdr', enabled);
    _updateTabDots();
}

function addSDRNetworkLayer() {
    if (!sdrNetworkLayerGroup) sdrNetworkLayerGroup = L.layerGroup();

    fetch('/api/sdr-network/geojson')
        .then(r => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
        .then(geojson => {
            sdrNetworkLayerGroup.clearLayers();
            const layer = L.geoJSON(geojson, {
                pane: 'sdrNetworkPane',
                pointToLayer: (f, ll) => L.circleMarker(ll, {
                    radius: f.properties.radius || 5, fillColor: f.properties.color || '#00ff00',
                    color: '#000', weight: 1, opacity: 1, fillOpacity: 0.8
                }),
                onEachFeature: (f, layer) => {
                    if (f.properties.popup_html) layer.bindPopup(_S.sanitizeHtml(f.properties.popup_html));
                    if (f.properties.name) layer.bindTooltip(_escHtml(f.properties.name), { permanent: false, direction: 'top' });
                }
            });
            sdrNetworkLayerGroup.addLayer(layer);
            if (!map.hasLayer(sdrNetworkLayerGroup)) sdrNetworkLayerGroup.addTo(map);
            _setSourceHealth('sdr', 'ok');
        })
        .catch(err => {
            console.warn('[SDR] Load failed:', err);
            _setSourceHealth('sdr', 'err');
        });
}

// ---------------------------------------------------------------------------
// WEATHER
// ---------------------------------------------------------------------------
// ---------------------------------------------------------------------------
// CONDITIONS CLIMATIQUES — couche unifiée (vent + température + pression + pluie + nuages)
// Style inspiré zoom.earth : vent animé, heatmaps, labels compacts
// ---------------------------------------------------------------------------
let _climateActive = false;
let _climateStationsLoaded = false;
let _climateLabelLayer = null;
let _rainViewerData = null;
let _rainRadarFrames = [];    // tuiles radar actives
let _rainRadarIdx = 0;
let _rainAnimInterval = null;
let _aqiHeatLayer = null;          // heatmap qualité air
let _aqiLabelLayer = null;         // labels AQI

function _getClimateLayers() {
    return Array.from(document.querySelectorAll('.climate-layer-cb:checked')).map(cb => cb.value);
}

async function toggleClimateLayer(enabled) {
    _climateActive = enabled;
    _setToggleStatus('status-climate', enabled ? 'loading' : '');
    const sub = document.getElementById('sub-climate');
    if (sub) sub.style.display = enabled ? 'block' : 'none';

    if (enabled) {
        // Charger vent + stations en parallèle
        const layers = _getClimateLayers();
        const promises = [];
        if (layers.includes('wind')) promises.push(_loadClimateWind());
        promises.push(_ensureClimateStations());
        await Promise.allSettled(promises);
        _renderClimateOverlays();
        _setToggleStatus('status-climate', 'on');
        if (!windRefreshInterval) {
            windRefreshInterval = setInterval(() => {
                if (_climateActive && _getClimateLayers().includes('wind')) _loadClimateWind();
            }, 30 * 60 * 1000);
        }
    } else {
        // Retirer toutes les couches climat
        if (windVelocityLayer && map.hasLayer(windVelocityLayer)) map.removeLayer(windVelocityLayer);
        if (weatherHeatLayer && map.hasLayer(weatherHeatLayer)) map.removeLayer(weatherHeatLayer);
        if (_climateLabelLayer && map.hasLayer(_climateLabelLayer)) map.removeLayer(_climateLabelLayer);
        _stopRainRadar();
        if (_aqiHeatLayer && map.hasLayer(_aqiHeatLayer)) map.removeLayer(_aqiHeatLayer);
        if (_aqiLabelLayer && map.hasLayer(_aqiLabelLayer)) map.removeLayer(_aqiLabelLayer);
        if (windRefreshInterval) { clearInterval(windRefreshInterval); windRefreshInterval = null; }
    }
    _syncGlobeLayer('weather', enabled);
    _updateTabDots();
}

function updateClimateLayers() {
    if (!_climateActive) return;
    const layers = _getClimateLayers();

    // Vent animé
    if (layers.includes('wind')) {
        if (!windVelocityLayer || !map.hasLayer(windVelocityLayer)) _loadClimateWind();
    } else {
        if (windVelocityLayer && map.hasLayer(windVelocityLayer)) map.removeLayer(windVelocityLayer);
    }

    // Re-render overlays (température, pression, pluie, nuages)
    _renderClimateOverlays();
}

async function _loadClimateWind(_retryCount) {
    _retryCount = _retryCount || 0;
    try {
        const _fc = window.fetchCached || fetch;
        const r = await _fc('/api/weather/wind-grid');
        if (!r.ok) throw new Error('HTTP ' + r.status);
        const data = await r.json();
        if (!Array.isArray(data) || data.length < 2) {
            if (data.error) console.warn('[Climate:Wind]', data.error);
            // Retry si cache pas encore prêt (Celery pending) — max 3 fois, 30s entre
            // On préserve l'ancien layer pendant les retries
            if (_retryCount < 3) {
                setTimeout(function() { _loadClimateWind(_retryCount + 1); }, 30000);
            }
            return;
        }
        if (typeof L.velocityLayer !== 'function') {
            console.warn('[Climate:Wind] leaflet-velocity non chargé');
            return;
        }
        // Créer le nouveau layer AVANT de retirer l'ancien (atomic swap)
        var newLayer = L.velocityLayer({
            displayValues: true,
            displayOptions: {
                velocityType: 'Wind',
                displayPosition: 'bottomleft',
                displayEmptyString: '',
                speedUnit: 'km/h',
                angleConvention: 'bearingCCW',
            },
            data: data,
            maxVelocity: 30,
            velocityScale: 0.005,
            particleAge: 80,
            lineWidth: 1.0,
            particleMultiplier: 1 / 350,
            colorScale: [
                '#a8e6cf',  // 0-5 km/h  brise légère
                '#64f0c8',  // 5-10      brise
                '#40c4ff',  // 10-15     modéré
                '#ffd54f',  // 15-20     fort
                '#ff9800',  // 20-25     très fort
                '#ff5252',  // 25-30     violent
                '#d500f9',  // 30+       tempête
            ],
            paneName: 'windPane',
        });
        // Retirer l'ancien seulement maintenant que le nouveau est prêt
        if (windVelocityLayer && map.hasLayer(windVelocityLayer)) map.removeLayer(windVelocityLayer);
        windVelocityLayer = newLayer;
        windVelocityLayer.addTo(map);
        _setSourceHealth('meteo', 'ok');
    } catch (err) {
        console.warn('[Climate:Wind] Load failed:', err);
        // Préserver l'ancien layer, retry sur erreur réseau
        if (_retryCount < 3) {
            setTimeout(function() { _loadClimateWind(_retryCount + 1); }, 30000);
        } else {
            _setSourceHealth('meteo', 'err');
        }
    }
}

async function _ensureClimateStations() {
    if (_climateStationsLoaded && weatherStationsData) return;
    try {
        const _fc = window.fetchCached || fetch;
        const r = await _fc('/api/weather/stations');
        if (!r.ok) throw new Error('HTTP ' + r.status);
        const data = await r.json();
        if (data.success && data.stations) {
            weatherStationsData = data.stations;
            _climateStationsLoaded = true;
        }
    } catch (err) {
        console.warn('[Climate:Stations] Load failed:', err);
    }
}

function _renderClimateOverlays() {
    if (!weatherStationsData || !weatherStationsData.length) return;
    const layers = _getClimateLayers();
    const showTemp = layers.includes('temperature');
    const showPressure = layers.includes('pressure');
    const showRain = layers.includes('precipitation');
    const showAqi = layers.includes('air_quality');

    // --- Heatmap température (zoom.earth style) ---
    if (weatherHeatLayer && map.hasLayer(weatherHeatLayer)) map.removeLayer(weatherHeatLayer);
    if (showTemp) {
        const heatData = [];
        weatherStationsData.forEach(st => {
            const t = st.metrics?.temperature;
            if (t && t.value != null) heatData.push([st.lat, st.lon, Math.max(0, t.value + 40)]);
        });
        if (heatData.length) {
            weatherHeatLayer = L.heatLayer(heatData, {
                radius: 65, blur: 55, maxZoom: 6, max: 85,
                gradient: {
                    0.0: '#1a237e',   // très froid (bleu nuit)
                    0.15: '#1565c0',  // froid
                    0.30: '#00bcd4',  // frais (cyan)
                    0.45: '#4caf50',  // tempéré (vert)
                    0.55: '#8bc34a',  // doux
                    0.65: '#ffeb3b',  // chaud (jaune)
                    0.78: '#ff9800',  // très chaud (orange)
                    0.88: '#f44336',  // caniculaire (rouge)
                    1.0: '#880e4f',   // extrême (bordeaux)
                },
                pane: 'weatherPane',
            });
            weatherHeatLayer.addTo(map);
        }
    }

    // --- Pluie : radar animé RainViewer (tuiles réelles, pas heatmap) ---
    _stopRainRadar();
    if (showRain) _startRainRadar();

    // --- Qualité de l'air : heatmap AQI + labels ---
    if (_aqiHeatLayer && map.hasLayer(_aqiHeatLayer)) map.removeLayer(_aqiHeatLayer);
    if (_aqiLabelLayer && map.hasLayer(_aqiLabelLayer)) map.removeLayer(_aqiLabelLayer);
    if (showAqi) {
        const aqiHeatData = [];
        const aqiLabels = L.layerGroup();
        weatherStationsData.forEach(st => {
            const aq = st.metrics?.air_quality;
            if (aq && aq.value != null) {
                // Intensité inversée : AQI bas = bon (faible intensité heatmap), haut = mauvais (forte)
                aqiHeatData.push([st.lat, st.lon, Math.min(aq.value, 150)]);
                // Label compact
                const c = aq.color || '#888';
                let html = '<div style="text-align:center;pointer-events:none;text-shadow:0 0 4px #000,0 0 8px #000">';
                html += `<div style="font-size:10px;font-weight:700;color:${c};line-height:1.1">${Math.round(aq.value)}</div>`;
                html += '<div style="font-size:7px;color:#94a3b8;line-height:1">AQI</div>';
                html += '</div>';
                const icon = L.divIcon({ className: '', html, iconSize: [30, 20], iconAnchor: [15, 10] });
                L.marker([st.lat, st.lon], { pane: 'weatherPane', icon, interactive: false }).addTo(aqiLabels);
            }
        });
        if (aqiHeatData.length) {
            _aqiHeatLayer = L.heatLayer(aqiHeatData, {
                radius: 60, blur: 50, maxZoom: 6, max: 120,
                gradient: {
                    0.0:  '#00e400',  // Excellent
                    0.17: '#50f050',  // Bon
                    0.33: '#ffff00',  // Modéré
                    0.50: '#ff7e00',  // Mauvais
                    0.67: '#ff0000',  // Très mauvais
                    1.0:  '#8f3f97',  // Extrême
                },
                pane: 'weatherPane',
            });
            _aqiHeatLayer.addTo(map);
        }
        _aqiLabelLayer = aqiLabels;
        _aqiLabelLayer.addTo(map);
    }

    // --- Labels compacts température + pression (zoom.earth style) ---
    if (_climateLabelLayer && map.hasLayer(_climateLabelLayer)) map.removeLayer(_climateLabelLayer);
    if (showTemp || showPressure) {
        _climateLabelLayer = L.layerGroup();
        weatherStationsData.forEach(st => {
            const t = st.metrics?.temperature;
            const p = st.metrics?.pressure;
            if (!t && !p) return;

            let html = '<div style="text-align:center;pointer-events:none;text-shadow:0 0 4px #000,0 0 8px #000">';
            if (showTemp && t && t.value != null) {
                const tc = t.color || _tempToColor(t.value);
                const fl = st.metrics?.feels_like;
                const flTxt = (fl && fl.value != null && Math.abs(fl.value - t.value) >= 3)
                    ? `<span style="font-size:8px;color:#94a3b8"> (${Math.round(fl.value)}°)</span>` : '';
                html += `<div style="font-size:11px;font-weight:700;color:${tc};line-height:1.1">${Math.round(t.value)}&deg;${flTxt}</div>`;
            }
            // Rafales fortes (>40 km/h) — indicateur visuel
            const gust = st.metrics?.wind_gust;
            if (gust && gust.value != null && gust.value > 40) {
                html += `<div style="font-size:8px;color:#ff5252;line-height:1;font-weight:700">\u{1F4A8}${Math.round(gust.value)}</div>`;
            }
            if (showPressure && p && p.value != null) {
                html += `<div style="font-size:8px;color:#94a3b8;line-height:1">${Math.round(p.value)}</div>`;
            }
            html += '</div>';

            const icon = L.divIcon({ className: '', html, iconSize: [40, 24], iconAnchor: [20, 12] });
            L.marker([st.lat, st.lon], { pane: 'weatherPane', icon, interactive: false }).addTo(_climateLabelLayer);
        });
        _climateLabelLayer.addTo(map);
    }
}

// ---------------------------------------------------------------------------
// RainViewer — radar pluie + satellite nuages (tuiles animées, gratuit, sans clé)
// API: https://api.rainviewer.com/public/weather-maps.json
// ---------------------------------------------------------------------------
async function _ensureRainViewerData() {
    if (_rainViewerData && (Date.now() - (_rainViewerData._ts || 0)) < 10 * 60 * 1000) return;
    try {
        const r = await fetch('https://api.rainviewer.com/public/weather-maps.json');
        if (!r.ok) throw new Error('HTTP ' + r.status);
        _rainViewerData = await r.json();
        _rainViewerData._ts = Date.now();
    } catch (e) {
        console.warn('[RainViewer] Fetch failed:', e);
        _rainViewerData = null;
    }
}

function _startRainRadar() {
    _ensureRainViewerData().then(() => {
        if (!_rainViewerData) return;
        const host = _rainViewerData.host || 'https://tilecache.rainviewer.com';
        const past = _rainViewerData.radar?.past || [];
        if (!past.length) { console.warn('[RainViewer] No radar frames'); return; }

        // Créer les tile layers pour chaque frame (invisibles sauf la courante)
        _rainRadarFrames.forEach(f => { if (f.layer && map.hasLayer(f.layer)) map.removeLayer(f.layer); });
        _rainRadarFrames = past.slice(-8).map(frame => ({
            time: frame.time,
            layer: L.tileLayer(host + frame.path + '/256/{z}/{x}/{y}/6/1_1.png', {
                opacity: 0, pane: 'weatherPane', zIndex: 300,
                attribution: '<a href="https://rainviewer.com">RainViewer</a>',
            }),
        }));
        // Color scheme 6 = Universal Blue, smooth=1, snow=1

        _rainRadarIdx = _rainRadarFrames.length - 1;
        _rainRadarFrames[_rainRadarIdx].layer.setOpacity(0.6).addTo(map);

        _rainAnimInterval = setInterval(() => {
            _rainRadarFrames[_rainRadarIdx].layer.setOpacity(0);
            _rainRadarIdx = (_rainRadarIdx + 1) % _rainRadarFrames.length;
            if (!map.hasLayer(_rainRadarFrames[_rainRadarIdx].layer)) {
                _rainRadarFrames[_rainRadarIdx].layer.addTo(map);
            }
            _rainRadarFrames[_rainRadarIdx].layer.setOpacity(0.6);
        }, 800);  // ~800ms par frame → boucle de ~6.4s
    });
}

function _stopRainRadar() {
    if (_rainAnimInterval) { clearInterval(_rainAnimInterval); _rainAnimInterval = null; }
    _rainRadarFrames.forEach(f => { if (f.layer && map.hasLayer(f.layer)) map.removeLayer(f.layer); });
    _rainRadarFrames = [];
}

function _tempToColor(t) {
    if (t <= -10) return '#1565c0';
    if (t <= 0) return '#00bcd4';
    if (t <= 10) return '#4caf50';
    if (t <= 20) return '#8bc34a';
    if (t <= 30) return '#ffeb3b';
    if (t <= 38) return '#ff9800';
    return '#f44336';
}

// ---------------------------------------------------------------------------
// HELPERS VISUELS — Séismes & Foudre
// ---------------------------------------------------------------------------

/**
 * Génère un L.divIcon pour un séisme : noyau coloré + N anneaux d'onde.
 * @param {number} magnitude
 * @param {string} color  — ex. '#ff6b00'
 */
function _makeEqIcon(magnitude, color) {
    const coreR   = Math.max(3, Math.min(10, Math.round(magnitude * 1.6)));
    const boxSize = coreR * 2 * 5;           // doit contenir l'expansion 5× des anneaux
    const nRings  = magnitude >= 5.5 ? 3 : magnitude >= 4.0 ? 2 : 1;
    let rings = '';
    for (let i = 1; i <= nRings; i++) {
        rings += `<div class="eq-ring r${i}" style="width:${coreR*2}px;height:${coreR*2}px;border-color:${color}"></div>`;
    }
    // Label magnitude pour M5+
    const label = magnitude >= 5.0
        ? `<div style="position:absolute;top:-14px;left:50%;transform:translateX(-50%);font-size:9px;font-weight:700;color:${color};text-shadow:0 0 3px #000,0 0 6px #000;white-space:nowrap;pointer-events:none">M${magnitude.toFixed(1)}</div>`
        : '';
    return L.divIcon({
        html: `<div class="eq-scene" style="width:${boxSize}px;height:${boxSize}px">
                   ${label}
                   <div class="eq-core" style="width:${coreR*2}px;height:${coreR*2}px;background:${color}"></div>
                   ${rings}
               </div>`,
        className: '',
        iconSize:   [boxSize, boxSize],
        iconAnchor: [boxSize / 2, boxSize / 2],
        popupAnchor:[0, -(boxSize / 2 + 4)],
    });
}

// ---------------------------------------------------------------------------
// EARTHQUAKES
// ---------------------------------------------------------------------------
async function toggleEarthquakesLayer(enabled) {
    _syncSubControls('toggle-earthquakes', 'sub-earthquakes');
    if (enabled) {
        _setToggleStatus('status-earthquakes', 'on');
        await loadEarthquakesLayer();
        if (!earthquakesRefreshInterval) {
            earthquakesRefreshInterval = setInterval(loadEarthquakesLayer, 5 * 60 * 1000);
        }
    } else {
        _setToggleStatus('status-earthquakes', '');
        if (earthquakesLayerGroup && map.hasLayer(earthquakesLayerGroup)) map.removeLayer(earthquakesLayerGroup);
        if (earthquakesRefreshInterval) { clearInterval(earthquakesRefreshInterval); earthquakesRefreshInterval = null; }
    }
    _updateTabDots();
    _syncGlobeLayer('earthquakes', enabled);
}

async function loadEarthquakesLayer() {
    try {
        const r = await fetch('/api/earthquakes/geojson?min_magnitude=' + currentMagnitudeFilter);
        if (!r.ok) throw new Error('HTTP ' + r.status);
        const data = await r.json();
        if (!data.success || !data.geojson) throw new Error('Bad data');

        if (!earthquakesLayerGroup) earthquakesLayerGroup = L.layerGroup();
        else earthquakesLayerGroup.clearLayers();

        data.geojson.features.forEach(f => {
            const p = f.properties;
            const [lon, lat] = f.geometry.coordinates;
            const m = L.marker([lat, lon], {
                pane: 'earthquakesPane',
                icon: _makeEqIcon(p.magnitude, p.color),
                interactive: true,
            });
            const eqUrl = _S.safeUrl(p.url);
            m.bindPopup(`<div style="min-width:180px">
                <h4 style="margin:0 0 6px;color:${_S.safeColor(p.color)}">M${_escHtml(p.magnitude)}</h4>
                <p style="margin:2px 0;font-weight:600">${_escHtml(p.place)}</p>
                <p style="margin:2px 0"><strong>${_tr('map.pop_date', 'Date')}:</strong> ${_escHtml(p.time_formatted)}</p>
                <p style="margin:2px 0"><strong>${_tr('map.pop_depth', 'Prof.')}:</strong> ${_escHtml(Number(p.depth).toFixed(1))} km (${_escHtml(p.depth_category)})</p>
                ${p.tsunami ? `<p style="margin:6px 0;padding:4px;background:rgba(255,0,0,0.1);border-left:3px solid #f00;font-weight:600">${_tr('map.pop_tsunami', 'ALERTE TSUNAMI')}</p>` : ''}
                ${eqUrl ? `<p style="margin:4px 0 0;font-size:10px"><a href="${_escHtml(eqUrl)}" target="_blank" rel="noopener noreferrer" style="color:#3b82f6">${_tr('map.pop_usgs', 'Détails USGS')}</a></p>` : ''}
            </div>`);
            m.bindTooltip(_escHtml('M' + p.magnitude + ' - ' + p.place), { direction: 'top', offset: [0, -10] });
            earthquakesLayerGroup.addLayer(m);
        });

        if (!map.hasLayer(earthquakesLayerGroup)) earthquakesLayerGroup.addTo(map);
        _setSourceHealth('usgs', 'ok');
    } catch (err) {
        console.warn('[Earthquakes] Load failed:', err);
        _setSourceHealth('usgs', 'err');
        _setToggleStatus('status-earthquakes', 'err');
    }
}

function updateEarthquakeMagnitude(val) {
    currentMagnitudeFilter = parseFloat(val);
    const el = document.getElementById('magnitude-value');
    if (el) el.textContent = currentMagnitudeFilter.toFixed(1);
    if (document.getElementById('toggle-earthquakes')?.checked) loadEarthquakesLayer();
}

// Rafraîchissements à la demande (Celery) : comptes connectés uniquement (quota côté serveur)
function _canTriggerRefresh() {
    return !!(window.GEOPOL_USER && window.GEOPOL_USER.authenticated);
}

// ---------------------------------------------------------------------------
// LIGHTNING (Blitzortung EM)
// ---------------------------------------------------------------------------
async function toggleLightningLayer(enabled) {
    _syncSubControls('toggle-lightning', 'sub-lightning');
    const statsEl = document.getElementById('lightning-stats');
    if (enabled) {
        _setToggleStatus('status-lightning', 'on');
        // Snapshot Celery immédiat (buffer WebSocket ~100ms) → fraîcheur on-demand.
        // Réservé aux comptes connectés ; les visiteurs lisent le dernier snapshot planifié.
        if (_canTriggerRefresh()) {
            fetch('/api/lightning/refresh', { method: 'POST' }).catch(() => {});
            await new Promise(r => setTimeout(r, 800));  // laisse le worker snapshotter Redis
        }
        await loadLightningLayer();
        if (statsEl) statsEl.classList.add('visible');
        if (!lightningRefreshInterval) lightningRefreshInterval = setInterval(loadLightningLayer, 2 * 60 * 1000);
    } else {
        _setToggleStatus('status-lightning', '');
        if (lightningLayerGroup && map.hasLayer(lightningLayerGroup)) map.removeLayer(lightningLayerGroup);
        if (statsEl) statsEl.classList.remove('visible');
        if (lightningRefreshInterval) { clearInterval(lightningRefreshInterval); lightningRefreshInterval = null; }
    }
    _updateTabDots();
    _syncGlobeLayer('lightning', enabled);
}

// Canvas renderer partagé pour foudre — beaucoup plus rapide que des divIcons SVG
const _lightningCanvas = L.canvas({ padding: 0.5 });

function _renderLightning(data) {
    const features = data.geojson?.features || [];
    if (!lightningLayerGroup) lightningLayerGroup = L.layerGroup();
    else lightningLayerGroup.clearLayers();

    features.forEach(f => {
        const [lon, lat] = f.geometry.coordinates;
        const p = f.properties;
        const age = p.age_minutes || 180;
        const alpha = Math.max(0.15, 1 - age / 250);
        const radius = age < 2 ? 6 : (age < 30 ? 4 : 2.5);

        const m = L.circleMarker([lat, lon], {
            renderer: _lightningCanvas,
            pane: 'lightningPane',
            radius: radius,
            fillColor: _S.safeColor(p.color, '#ffd54f'),
            fillOpacity: alpha,
            color: age < 2 ? '#fff' : 'rgba(255,255,255,0.3)',
            weight: age < 2 ? 1.5 : 0.5,
            interactive: true,
        });

        // Contenu construit à l'ouverture seulement (Leaflet accepte une fonction) : pas 12 000 chaînes HTML d'avance
        m.bindPopup(() => `<div style="min-width:160px;">
            <div style="font-size:12px;font-weight:bold;color:${_S.safeColor(p.color)}">${_tr('map.pop_lightning_title', 'Décharge EM — {age} min', { age })}</div>
            <div style="font-size:11px;color:#aaa">${_escHtml(p.time_formatted || '')}</div>
            <div style="font-size:11px;margin-top:4px;">
                <b>${_tr('map.pop_signal', 'Signal')}:</b> ${_escHtml(p.signal_strength)} (${_escHtml(p.signal_category)})<br>
                <b>${_tr('map.pop_polarity', 'Polarité')}:</b> ${_escHtml(p.polarity_label)}<br>
                <b>${_tr('map.pop_stations', 'Stations')}:</b> ${_escHtml(p.station_count)}<br>
                <b>${_tr('map.pop_deviation', 'Déviation')}:</b> ${_escHtml(p.deviation != null ? Number(p.deviation).toFixed(2) : _T.tr('map.pop_na', 'N/D'))}
            </div>
        </div>`);
        lightningLayerGroup.addLayer(m);
    });

    if (!map.hasLayer(lightningLayerGroup)) lightningLayerGroup.addTo(map);

    _setToggleStatus('status-lightning', features.length > 0 ? 'on' : '');
    _setSourceHealth('blitzortung', features.length > 0 ? 'ok' : 'warn');
    const lc = document.getElementById('lightning-count');
    // « 12 000 sur 36 603 » quand le serveur a éclairci la densité : jamais un nombre qui laisse croire à l'exhaustivité
    if (lc) lc.textContent = (data.total && data.total > features.length)
        ? _T.tr('map.lightning_count', '{n} sur {total}', { n: features.length, total: data.total })
        : features.length;
}

// Plafond de densité (audit /map A7) : le serveur éclaircit les orages (≤ 1 frappe sur ~11 km² au-delà du plafond, les plus
// récentes et les plus fortes d'abord) et allège chaque frappe : 12 000 frappes / ~2 Mo au lieu de 36 603 / 14 Mo.
const LIGHTNING_MAX_FEATURES = 12000;

async function loadLightningLayer() {
    const cacheKey = 'geopol_lightning2_' + lightningMaxAge + '_' + LIGHTNING_MAX_FEATURES;
    try { localStorage.removeItem('geopol_lightning_' + lightningMaxAge); } catch (e) { /* ancien cache de 14 Mo, jamais relu */ }
    try {
        // Afficher le cache local s'il existe (données récentes)
        const cached = localStorage.getItem(cacheKey);
        if (cached) {
            try {
                _renderLightning(JSON.parse(cached));
                console.log('[Lightning] Cache affiché, mise à jour en arrière-plan...');
            } catch(e) { /* cache corrompu */ }
        } else {
            _setToggleStatus('status-lightning', 'loading');
        }

        const _fc = window.fetchCached || fetch;
        const r = await _fc(`/api/lightning/geojson?max_age_minutes=${lightningMaxAge}&max_features=${LIGHTNING_MAX_FEATURES}&compact=1`);
        if (!r.ok) throw new Error('HTTP ' + r.status);
        const data = await r.json();
        if (!data.success || !data.geojson) throw new Error('Bad data');

        try { localStorage.setItem(cacheKey, JSON.stringify(data)); } catch(e) { /* quota */ }
        _renderLightning(data);
    } catch (err) {
        console.warn('[Lightning] Load failed:', err);
        if (!localStorage.getItem(cacheKey)) {
            _setToggleStatus('status-lightning', 'err');
            _setSourceHealth('blitzortung', 'err');
        }
    }
}

function updateLightningAge(val) {
    lightningMaxAge = parseInt(val) || 180;
    const el = document.getElementById('lightning-age-value');
    if (el) el.textContent = lightningMaxAge;
    if (document.getElementById('toggle-lightning')?.checked) loadLightningLayer();
}

// ---------------------------------------------------------------------------
// OSoME NETWORK — réseaux de diffusion par BLOCS de plateformes
// ---------------------------------------------------------------------------
// Les positions sont SYMBOLIQUES (audit /map, C4-C8 ; static/js/osome_platform_blocs.js) : chaque plateforme
// représente le bloc idéologique et culturel dominant de ses utilisateurs (Weibo → Chine, VKontakte → Russie,
// Telegram → Eurasie / Moyen-Orient, Mastodon → Europe, Bluesky → Amérique du Nord…), jamais la localisation
// d'un compte. Avant : 4 plateformes sur 8 étaient placées ; les autres (63 % des nœuds) s'empilaient sur
// Londres sous « Autres ».
let _osomeLoadSeq = 0;

async function toggleOSoMELayer(enabled) {
    _syncSubControls('toggle-osome', 'sub-osome');
    const statsEl = document.getElementById('osome-stats');
    const legendEl = document.getElementById('osome-legend');
    if (enabled) {
        _setToggleStatus('status-osome', 'loading');
        await loadOSoMENetwork();
        if (statsEl) statsEl.classList.add('visible');
        if (legendEl) legendEl.style.display = '';
    } else {
        _osomeLoadSeq++;                      // abandonne un chargement en cours
        _setToggleStatus('status-osome', '');
        clearOSoMELayer();
        if (statsEl) statsEl.classList.remove('visible');
        if (legendEl) legendEl.style.display = 'none';
    }
    _updateTabDots();
}

async function loadOSoMENetwork() {
    const seq = ++_osomeLoadSeq;
    try {
        const r = await fetch('/api/osome/network', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ topic: 'general', days: osomePeriod })
        });
        if (!r.ok) throw new Error('HTTP ' + r.status);
        const data = await r.json();
        if (seq !== _osomeLoadSeq) return;                 // une requête plus récente a pris le relais
        if (!data || !data.success || !data.network) {
            clearOSoMELayer();
            _setToggleStatus('status-osome', 'warn', (data && data.message) || _T.tr('map.st_osome_none', 'Aucune propagation dans la période'));
            return;
        }
        osomeNetworkData = data.network;
        drawOSoMENetwork(osomeNetworkData);
        _setToggleStatus('status-osome', 'on');
        _setSourceHealth('osome', 'ok');
    } catch (err) {
        if (seq !== _osomeLoadSeq) return;
        console.warn('[OSoME] Load failed:', err);
        _setToggleStatus('status-osome', 'err');
        _setSourceHealth('osome', 'err');
    }
}

function _osomeMinDegree() {
    const v = parseInt(document.getElementById('osome-degree-slider')?.value, 10);
    return isNaN(v) ? 1 : Math.max(1, v);
}

function _osomeMinConfidence() {
    const v = parseFloat(document.getElementById('osome-conf-select')?.value);
    return isNaN(v) ? 0 : Math.max(0, v);
}

function updateOSoMEConfidenceFilter() {
    if (osomeNetworkData) drawOSoMENetwork(osomeNetworkData);       // le filtre s'applique réellement
}

function drawOSoMENetwork(network) {
    clearOSoMELayer();
    const B = window.OSOME_PLATFORM_BLOCS;
    const allNodes = network.graph_data?.nodes || network.nodes || [];
    const allEdges = network.graph_data?.edges || network.edges || [];
    if (!map || !allNodes.length || !B) { _updateOSoMEStats(allNodes.length, allEdges.length, 0, 0, 0); return; }

    const degOf = n => n.degree != null ? n.degree : ((n.in_degree || 0) + (n.out_degree || 0));
    const minDeg = _osomeMinDegree();
    const nodes = allNodes.filter(n => degOf(n) >= minDeg);

    // Les nœuds n'ont pas de viralité (elle est portée par les liens, de 0 à ~400, non bornée) :
    // un nœud est « viral » si le lien le plus viral qui l'atteint est dans les 10 % les plus forts (plancher 0,7).
    const nodeVir = {};
    allEdges.forEach(e => { const t = e.target ?? e.to, v = e.virality || 0; if (v > (nodeVir[t] || 0)) nodeVir[t] = v; });
    const sortedVir = Object.values(nodeVir).sort((a, b) => a - b);
    const viralCut = sortedVir.length ? Math.max(0.7, sortedVir[Math.floor(sortedVir.length * 0.9)]) : Infinity;

    // Regrouper par bloc de plateforme
    const groups = {};
    nodes.forEach(n => {
        const cfg = B.resolve(n.source);
        (groups[cfg.key] = groups[cfg.key] || { cfg, nodes: [] }).nodes.push(n);
    });
    const totals = {};
    allNodes.forEach(n => { const k = B.resolve(n.source).key; totals[k] = (totals[k] || 0) + 1; });

    osomeLayerGroup = L.layerGroup();
    const nodePositions = {}, nodePlatform = {};

    // Rayon (degrés) et étirement en longitude de chaque bloc : le rayon croît doucement avec l'effectif ;
    // l'étirement garde le nuage rond en Mercator
    const geo = {};
    Object.values(groups).forEach(({ cfg, nodes: pNodes }) => {
        geo[cfg.key] = {
            maxR: Math.min(4.5, 1.2 + Math.sqrt(pNodes.length) * 0.12),
            lonStretch: Math.min(2.2, 1 / Math.max(0.01, Math.cos(cfg.lat * Math.PI / 180))),
        };
    });
    // Étiquettes : au-dessus de leur bloc, sauf (1) deux blocs voisins en longitude (Berlin / Moscou, San Francisco / Los Angeles) :
    // elles alternent au-dessus / en dessous ; (2) si l'emplacement tombe dans le nuage d'un autre bloc (Think tanks / Bluesky) :
    // en dessous. Sans calcul de pixels : valable à tout niveau de zoom.
    const insideOtherCloud = (key, lat, lng) => Object.values(groups).some(({ cfg: o }) =>
        o.key !== key && Math.abs(lat - o.lat) < geo[o.key].maxR + 0.8 && Math.abs(lng - o.lng) < (geo[o.key].maxR + 0.8) * geo[o.key].lonStretch);
    const labelSide = {};
    let prevGroup = null;
    Object.values(groups).sort((a, b) => a.cfg.lng - b.cfg.lng).forEach(g => {
        const { cfg } = g;
        let side = 'above';
        if (prevGroup && Math.abs(cfg.lng - prevGroup.cfg.lng) < 30 && Math.abs(cfg.lat - prevGroup.cfg.lat) < 25)
            side = labelSide[prevGroup.cfg.key] === 'above' ? 'below' : 'above';
        if (side === 'above' && insideOtherCloud(cfg.key, cfg.lat + geo[cfg.key].maxR + 0.8, cfg.lng)) side = 'below';
        labelSide[cfg.key] = side;
        prevGroup = g;
    });

    Object.values(groups).forEach(({ cfg, nodes: pNodes }) => {
        const { maxR, lonStretch } = geo[cfg.key];

        // Étiquette de la plateforme (nom réel, jamais « Autres » pour une plateforme connue des données)
        const total = totals[cfg.key] || pNodes.length;
        const count = pNodes.length < total ? `${pNodes.length}/${total}` : String(total);
        const labelIcon = L.divIcon({
            className: '', iconSize: [110, 20], iconAnchor: [55, 22],
            html: `<div style="text-align:center;font-size:10px;font-weight:700;color:${_S.safeColor(cfg.color)};text-shadow:0 0 4px #000,0 0 8px #000;white-space:nowrap">${_escHtml(cfg.label)} (${count})</div>`
        });
        const labelLat = labelSide[cfg.key] === 'above' ? cfg.lat + maxR + 0.8 : cfg.lat - maxR - 2.2;
        L.marker([labelLat, cfg.lng], { pane: 'osomePane', icon: labelIcon, interactive: true })
            .bindTooltip(_escHtml(cfg.bloc + ' — placement symbolique'), { direction: 'top', offset: [0, -10] })
            .addTo(osomeLayerGroup);

        // Dispersion déterministe (graine = identifiant du post), uniforme en surface
        pNodes.forEach((node, idx) => {
            const seed = Math.abs(_hashCode(node.id || String(idx)));
            const angle = (seed % 628) / 100;
            const radius = 0.25 + Math.sqrt(((seed >> 8) % 100) / 100) * maxR;
            const lat = cfg.lat + radius * Math.cos(angle);
            const lon = cfg.lng + radius * Math.sin(angle) * lonStretch;
            nodePositions[node.id] = [lat, lon];
            nodePlatform[node.id] = cfg;

            const degree = degOf(node);
            const vir = nodeVir[node.id] || 0;
            const viral = vir >= viralCut, hub = degree >= 5;
            const m = L.circleMarker([lat, lon], {
                pane: 'osomePane', radius: Math.min(3.5 + Math.sqrt(degree) * 1.6, 12),
                color: viral ? '#ff3b3b' : (hub ? '#ffffff' : 'rgba(255,255,255,0.55)'),
                weight: viral ? 2.5 : (hub ? 2 : 0.8),
                fillColor: cfg.color, fillOpacity: 0.78
            });
            const author = node.author || String(node.id || '').substring(0, 16) || '?';
            const link = _S.safeUrl(node.link);
            m.bindPopup(`<div style="padding:6px;min-width:150px;max-width:260px;font-family:system-ui">
                <div style="color:${_S.safeColor(cfg.color)};font-weight:700;font-size:11px;margin-bottom:2px">${_escHtml(cfg.label)} <span style="color:#94a3b8;font-weight:400">· ${_escHtml(cfg.bloc)}</span></div>
                <div style="font-size:10px;color:#e2e8f0">@${_escHtml(author)}</div>
                ${node.title ? `<div style="font-size:10px;color:#cbd5e1;margin-top:3px">${_escHtml(String(node.title).substring(0, 120))}</div>` : ''}
                <div style="font-size:10px;color:#94a3b8;margin-top:2px">${_tr('map.pop_degree', 'Degré')} : ${degree} · ${_tr('map.pop_virality', 'Viralité (lien max)')} : ${vir.toFixed(2)}</div>
                ${link ? `<div style="margin-top:3px"><a href="${_escHtml(link)}" target="_blank" rel="noopener noreferrer" style="color:#3b82f6;font-size:10px">${_tr('map.pop_source', 'Source')}</a></div>` : ''}
            </div>`);
            m.addTo(osomeLayerGroup);
        });
    });

    osomeLayerGroup.addTo(map);

    // Liens : arcs, couleur = plateforme d'origine, épaisseur et opacité ∝ log(viralité)
    let shownEdges = 0;
    const showEdges = document.getElementById('osome-show-edges')?.checked !== false;
    // Confiance des liens (audit A5) : filtre choisi, puis les 150 plus viraux ; les liens faibles sont pâles ET en pointillé
    const OC = window.OsomeConfidence || { visible: () => true, band: () => 'unknown', style: () => ({ alpha: 1, dash: null }) };
    const minConf = _osomeMinConfidence();
    const drawable = allEdges
        .filter(e => (e.virality || e.value || 0) > 0.05 && nodePositions[e.source ?? e.from] && nodePositions[e.target ?? e.to]);
    const eligible = drawable.filter(e => OC.visible(e, minConf));
    const edges = eligible
        .sort((a, b) => (b.virality || b.value || 0) - (a.virality || a.value || 0))
        .slice(0, 150);
    shownEdges = edges.length;
    // Nombre de liens que la règle de confiance écarte, sur TOUS les liens reçus (indépendamment des autres filtres) : « 647 sur 941 »
    const hiddenByConfidence = allEdges.filter(e => !OC.visible(e, minConf)).length;
    if (showEdges && edges.length) {
        const edgesLayer = L.layerGroup();
        edges.forEach(e => {
            const sId = e.source ?? e.from, tId = e.target ?? e.to;
            const from = nodePositions[sId], to = nodePositions[tId];
            const v = e.virality || e.value || 0.3;
            const vn = Math.min(1, Math.log10(1 + v) / 2);          // 0 → 0 ; 100 → 1
            const color = _S.safeColor(nodePlatform[sId]?.color, '#ff9800');
            const arcPts = _narrativeArc(from, to, 10);
            const st = OC.style(OC.band(e.confidence));
            const w = 1 + vn * 2.5, op = (0.2 + vn * 0.35) * st.alpha;
            L.polyline(arcPts, { pane: 'osomePane', color, weight: w + 3, opacity: op * 0.3, smoothFactor: 1.5, interactive: false }).addTo(edgesLayer);
            L.polyline(arcPts, { pane: 'osomePane', color, weight: w, opacity: op, smoothFactor: 1.5, interactive: false, dashArray: st.dash || null }).addTo(edgesLayer);
        });
        edgesLayer.addTo(map);
        window._osomeEdgesLayer = edgesLayer;
    }

    _updateOSoMEStats(allNodes.length, allEdges.length, nodes.length, shownEdges, hiddenByConfidence);
    _renderOSoMELegend(groups, totals);
}

function _renderOSoMELegend(groups, totals) {
    const box = document.getElementById('osome-legend-items');
    if (!box) return;
    box.innerHTML = Object.values(groups)
        .sort((a, b) => b.nodes.length - a.nodes.length)
        .map(({ cfg, nodes }) => `<span class="llegend-item" title="${_escHtml(cfg.bloc)}"><span class="llegend-color" style="background:${_S.safeColor(cfg.color)};border-radius:50%"></span>${_escHtml(cfg.label)} ${nodes.length}</span>`)
        .join('');
}

function clearOSoMELayer() {
    if (osomeLayerGroup && map) { try { map.removeLayer(osomeLayerGroup); } catch(e) {} osomeLayerGroup = null; }
    if (window._osomeEdgesLayer && map) { try { map.removeLayer(window._osomeEdgesLayer); } catch(e) {} window._osomeEdgesLayer = null; }
}

// Affiche « affichés » et, quand le filtre ou le plafond réduit l'affichage, « sur N » (audit /map, C6)
function _updateOSoMEStats(totalNodes, totalEdges, shownNodes, shownEdges, hiddenByConfidence) {
    const n = document.getElementById('osome-nodes-count');
    const e = document.getElementById('osome-edges-count');
    const info = document.getElementById('osome-filtered-info');
    if (n) n.textContent = shownNodes;
    if (e) e.textContent = shownEdges;
    if (info) {
        const reduced = shownNodes < totalNodes || shownEdges < totalEdges;
        let text = reduced ? _T.tr('map.osome_of_total', ' (sur {nodes} nœuds · {links} liens)', { nodes: totalNodes, links: totalEdges }) : '';
        // Les liens masqués par le filtre de confiance sont dits, jamais perdus en silence
        if (hiddenByConfidence > 0) text += _T.tr('map.osome_hidden_conf', ' · {n} liens de confiance insuffisante masqués', { n: hiddenByConfidence });
        info.textContent = text;
    }
}

function updateOSoMEPeriod(days) {
    osomePeriod = parseInt(days);
    const el = document.getElementById('osome-days-value');
    if (el) el.textContent = days;
    if (document.getElementById('toggle-osome')?.checked) loadOSoMENetwork();
}

function updateOSoMEDegreeFilter(val) {
    const el = document.getElementById('osome-degree-value');
    if (el) el.textContent = val;
    if (osomeNetworkData) drawOSoMENetwork(osomeNetworkData);     // le filtre s'applique réellement (il ne faisait que redessiner)
}

function toggleOSoMEEdges(show) {
    if (window._osomeEdgesLayer && map) {
        if (show && !map.hasLayer(window._osomeEdgesLayer)) window._osomeEdgesLayer.addTo(map);
        else if (!show && map.hasLayer(window._osomeEdgesLayer)) map.removeLayer(window._osomeEdgesLayer);
    }
    // Si pas encore de couche de liens mais réseau chargé, redessiner
    if (show && !window._osomeEdgesLayer && osomeNetworkData) drawOSoMENetwork(osomeNetworkData);
}

function _hashCode(str) {
    let h = 0;
    for (let i = 0; i < str.length; i++) { h = ((h << 5) - h) + str.charCodeAt(i); h = h & h; }
    return h;
}

// ---------------------------------------------------------------------------
// AIR TRAFFIC
// ---------------------------------------------------------------------------
const AIR_TRAFFIC_REFRESH_MS = 60000;  // 60s (snapshot mondial, pas besoin de 30s)

async function toggleAirTraffic(enabled) {
    if (enabled) {
        _setToggleStatus('status-airtraffic', 'on');
        if (_canTriggerRefresh()) {
            fetch('/api/geopol/air-traffic/refresh', { method: 'POST' }).catch(() => {});
        }
        await loadAirTrafficLayer();
        if (!airTrafficRefreshInterval) airTrafficRefreshInterval = setInterval(loadAirTrafficLayer, AIR_TRAFFIC_REFRESH_MS);
        const el = document.getElementById('air-stats');
        if (el) el.style.display = '';
    } else {
        _setToggleStatus('status-airtraffic', '');
        if (airTrafficLayerGroup && map.hasLayer(airTrafficLayerGroup)) map.removeLayer(airTrafficLayerGroup);
        if (airTrafficRefreshInterval) { clearInterval(airTrafficRefreshInterval); airTrafficRefreshInterval = null; }
        const el = document.getElementById('air-stats');
        if (el) el.style.display = 'none';
    }
    _updateTabDots();
    _syncGlobeLayer('air', enabled);
}

// Renderer canvas partagé — bien plus rapide que SVG pour >200 marqueurs
const _airCanvas = L.canvas({ padding: 0.5 });

async function loadAirTrafficLayer() {
    try {
        const r = await fetch('/api/geopol/air-traffic/geojson');
        if (!r.ok) throw new Error('HTTP ' + r.status);
        const data = await r.json();
        const features = (data.features || []).filter(f => f?.geometry?.coordinates);

        if (!airTrafficLayerGroup) airTrafficLayerGroup = L.layerGroup();
        else airTrafficLayerGroup.clearLayers();

        features.forEach(f => {
            const [lon, lat] = f.geometry.coordinates;
            if (isNaN(lat) || isNaN(lon)) return;
            const p = f.properties;
            const cs = p.callsign || p.icao24 || '?';
            const cat = p.air_category || 'unknown';
            const color = _S.safeColor(p.air_color, '#888');
            const radius = cat === 'military' ? 5 : cat === 'emergency' ? 6 : 4;

            const m = L.circleMarker([lat, lon], {
                renderer: _airCanvas,
                pane: 'airTrafficPane', radius, fillColor: color,
                color: '#fff', weight: 1, fillOpacity: 0.85
            });

            const catLabel = cat === 'military' ? _T.tr('map.pop_air_military', 'Militaire')
                           : cat === 'emergency' ? _T.tr('map.pop_air_emergency', 'URGENCE')
                           : cat === 'no_transponder' ? _T.tr('map.pop_air_no_transponder', 'Transpondeur N/A')
                           : cat;

            m.bindTooltip(_escHtml(`${cs} — ${catLabel}`), { direction: 'top', offset: [0, -6] });
            m.bindPopup(`<div style="min-width:160px">
                <h4 style="margin:0 0 4px;color:${color}">${_escHtml(cs)}</h4>
                <div style="font-size:11px"><strong>${_tr('map.pop_category', 'Catégorie')}:</strong> ${_escHtml(catLabel)}</div>
                <div style="font-size:11px"><strong>${_tr('map.pop_country', 'Pays')}:</strong> ${_escHtml(p.origin_country || '?')}</div>
                <div style="font-size:11px"><strong>${_tr('map.pop_alt', 'Alt')}:</strong> ${_escHtml(p.altitude || '?')} &middot; <strong>${_tr('map.pop_speed', 'Vit')}:</strong> ${_escHtml(p.velocity || '?')}</div>
            </div>`);
            airTrafficLayerGroup.addLayer(m);
        });

        if (!map.hasLayer(airTrafficLayerGroup)) airTrafficLayerGroup.addTo(map);
        _setToggleStatus('status-airtraffic', features.length > 0 ? 'on' : '');
        _setSourceHealth('opensky', 'ok');

        // Stats
        const notEl = document.getElementById('air-notable-count');
        const totEl = document.getElementById('air-total-count');
        if (notEl) notEl.textContent = features.length;
        if (totEl) totEl.textContent = data.total_aircraft || '?';
        console.log(`[AirTraffic] ${features.length} notables / ${data.total_aircraft || '?'} total`);
    } catch (err) {
        console.warn('[AirTraffic] Load failed:', err);
        _setToggleStatus('status-airtraffic', 'err');
        _setSourceHealth('opensky', 'err');
    }
}

// ---------------------------------------------------------------------------
// MARITIME TRAFFIC — snapshot mondial des 12 passages stratégiques
// ---------------------------------------------------------------------------
const MARITIME_REFRESH_MS = 120000;

async function toggleMaritimeTraffic(enabled) {
    if (enabled) {
        _setToggleStatus('status-maritime', 'on');
        await loadMaritimeTrafficLayer();
        if (!maritimeRefreshInterval) maritimeRefreshInterval = setInterval(loadMaritimeTrafficLayer, MARITIME_REFRESH_MS);
        const el = document.getElementById('maritime-stats');
        if (el) el.style.display = '';
    } else {
        _setToggleStatus('status-maritime', '');
        if (maritimeTrafficLayerGroup && map.hasLayer(maritimeTrafficLayerGroup)) map.removeLayer(maritimeTrafficLayerGroup);
        if (maritimeRefreshInterval) { clearInterval(maritimeRefreshInterval); maritimeRefreshInterval = null; }
        const el = document.getElementById('maritime-stats');
        if (el) el.style.display = 'none';
    }
    _updateTabDots();
    _syncGlobeLayer('maritime', enabled);
}

function _renderMaritime(data) {
    const features = data.features || [];
    if (!maritimeTrafficLayerGroup) maritimeTrafficLayerGroup = L.layerGroup();
    else maritimeTrafficLayerGroup.clearLayers();

    features.forEach(f => {
        if (!f?.geometry?.coordinates) return;
        const [lon, lat] = f.geometry.coordinates;
        if (isNaN(lat) || isNaN(lon)) return;
        const p        = f.properties;
        const category = p.category || p.vessel_type || p.type || 'unknown';
        const color    = _S.safeColor(p.color, _vesselColor(category));
        const heading  = Number(p.heading) || 0;
        const name     = p.name || p.vessel_name || _T.tr('map.pop_ship_default', 'Navire');

        const icon = _makeShipIcon(heading, color);
        const m    = L.marker([lat, lon], { pane: 'maritimeTrafficPane', icon, interactive: true });

        let body = `<strong style="color:${color}">${_escHtml(name)}</strong><br>
            <div style="font-size:11px">
            <strong>${_tr('map.pop_type', 'Type')} :</strong> ${_escHtml(category)}<br>
            <strong>SOG :</strong> ${(Number(p.sog) || 0).toFixed(1)} ${_tr('map.pop_knots', 'nds')} &nbsp;
            <strong>${_tr('map.pop_heading', 'Cap')} :</strong> ${heading}°<br>
            <strong>${_tr('map.pop_status', 'Statut')} :</strong> ${_escHtml(p.nav_label || '—')}<br>`;
        if (p.destination) body += `<strong>${_tr('map.pop_dest', 'Dest')} :</strong> ${_escHtml(p.destination)}<br>`;
        if (p.passage)     body += `<strong>${_tr('map.pop_passage', 'Passage')} :</strong> <em>${_escHtml(p.passage)}</em><br>`;
        if (p.mmsi)        body += `<strong>MMSI :</strong> ${_escHtml(p.mmsi)}`;
        body += '</div>';
        m.bindPopup(`<div style="min-width:185px">${body}</div>`);
        m.bindTooltip(`${_escHtml(name)} (${_escHtml(category)})`, { direction: 'top', offset: [0, -9] });
        maritimeTrafficLayerGroup.addLayer(m);
    });

    if (!map.hasLayer(maritimeTrafficLayerGroup)) maritimeTrafficLayerGroup.addTo(map);
    _setToggleStatus('status-maritime', features.length > 0 ? 'on' : '');

    const vcEl = document.getElementById('maritime-vessel-count');
    if (vcEl) vcEl.textContent = features.length;
}

async function loadMaritimeTrafficLayer() {
    const cacheKey = 'geopol_maritime_all';
    try {
        // Cache local pour affichage instantané
        const cached = localStorage.getItem(cacheKey);
        if (cached) {
            try {
                const cachedData = JSON.parse(cached);
                if ((cachedData.features || []).length > 0) {
                    _renderMaritime(cachedData);
                }
            } catch(e) { /* cache corrompu */ }
        } else {
            _setToggleStatus('status-maritime', 'loading');
        }

        const r = await fetch('/api/geopol/maritime-traffic/geojson');
        if (!r.ok) throw new Error('HTTP ' + r.status);
        const data = await r.json();

        if ((data.features || []).length > 0 && data.source === 'aisstream') {
            try { localStorage.setItem(cacheKey, JSON.stringify(data)); } catch(e) { /* quota */ }
        }
        _renderMaritime(data);
        console.log(`[Maritime] ${(data.features || []).length} navires (${data.source})`);
    } catch (err) {
        console.warn('[Maritime] Load failed:', err);
        if (!localStorage.getItem(cacheKey)) {
            _setToggleStatus('status-maritime', 'err');
        }
    }
}

/**
 * Icône SVG navire orienté selon le cap (heading en degrés, 0 = Nord).
 * Proue pointant vers le haut par défaut, rotation CSS applique le cap.
 */
function _makeShipIcon(heading, color) {
    const deg = heading || 0;
    return L.divIcon({
        html: `<div style="transform:rotate(${deg}deg);transform-origin:center;width:14px;height:18px;display:flex;align-items:center;justify-content:center;line-height:0">
            <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 14 18" width="14" height="18" style="display:block">
                <polygon points="7,0 13,14 7,11 1,14" fill="${color}" stroke="rgba(255,255,255,0.55)" stroke-width="0.7"/>
                <rect x="3" y="13" width="8" height="3" rx="1.5" fill="${color}" opacity="0.75"/>
                <line x1="7" y1="11" x2="7" y2="14" stroke="rgba(255,255,255,0.3)" stroke-width="0.6"/>
            </svg></div>`,
        className: '', iconSize: [14, 18], iconAnchor: [7, 9], popupAnchor: [0, -9]
    });
}

function _vesselColor(type) {
    if (!type) return '#aaa';
    const t = type.toLowerCase();
    for (const [k, c] of Object.entries(VESSEL_COLORS)) { if (t.includes(k)) return c; }
    return '#aaa';
}

/**
 * Synchronise une couche 2D avec le Globe 3D si celui-ci est actuellement affiché.
 * @param {string} layerKey — clé dans Globe3DManager._layerDefs
 * @param {boolean} enabled — état de la couche
 */
function _syncGlobeLayer(layerKey, enabled) {
    if (!window.globe3d) return;
    const c = document.getElementById('globe-3d-container');
    if (!c || !c.style.display || c.style.display === 'none') return;
    window.globe3d.toggleLayer(layerKey, enabled);
    if (enabled) window.globe3d.refreshLayer(layerKey);
}

// ---------------------------------------------------------------------------
// CONFLICTS (GDELT + ACLED)
// ---------------------------------------------------------------------------
async function toggleConflictsLayer(enabled) {
    _syncSubControls('toggle-conflicts', 'sub-conflicts');
    const statsEl = document.getElementById('conflicts-stats');
    if (enabled) {
        _setToggleStatus('status-conflicts', 'on');
        await loadConflictsLayer();
        if (statsEl) statsEl.classList.add('visible');
        if (!conflictsRefreshInterval) conflictsRefreshInterval = setInterval(loadConflictsLayer, 5 * 60 * 1000);
    } else {
        _setToggleStatus('status-conflicts', '');
        if (conflictsLayerGroup && map.hasLayer(conflictsLayerGroup)) map.removeLayer(conflictsLayerGroup);
        if (conflictsRefreshInterval) { clearInterval(conflictsRefreshInterval); conflictsRefreshInterval = null; }
        if (statsEl) statsEl.classList.remove('visible');
    }
    _updateTabDots();
    _syncGlobeLayer('conflicts', enabled);
}

function _renderConflicts(data) {
    const features = data.features || [];
    if (!conflictsLayerGroup) conflictsLayerGroup = L.layerGroup();
    else conflictsLayerGroup.clearLayers();

    let totalFatalities = 0;

    features.forEach(f => {
        const [lon, lat] = f.geometry.coordinates;
        const p = f.properties;
        if (lat === 0 && lon === 0) return;

        totalFatalities += (p.fatalities || 0);
        const isCritical = (p.fatalities || 0) >= 10;
        const radius = Math.max(4, Math.min(14, 4 + Math.sqrt(p.fatalities || 1) * 2));

        const m = L.circleMarker([lat, lon], {
            pane: 'conflictsPane',
            radius: radius,
            fillColor: _S.safeColor(p.color, '#ef4444'),
            color: isCritical ? '#fff' : 'rgba(255,255,255,0.4)',
            weight: isCritical ? 2 : 1,
            fillOpacity: isCritical ? 0.95 : 0.75,
            className: isCritical ? 'conflict-critical' : '',
        });

        let popupHtml = `<div style="min-width:200px;max-width:300px">
            <h4 style="margin:0 0 6px;color:${_S.safeColor(p.color, '#ef4444')};font-size:13px">${_escHtml(p.event_type || _T.tr('map.pop_conflict', 'Conflit'))}</h4>
            <div style="font-size:11px;margin-bottom:4px"><strong>${_escHtml(p.country || '')}</strong>${p.location ? ' — ' + _escHtml(p.location) : ''}</div>`;
        if (p.title) popupHtml += `<div style="font-size:11px;color:#94a3b8;margin-bottom:4px">${_escHtml(p.title.substring(0, 150))}</div>`;
        if (p.actors) popupHtml += `<div style="font-size:10px"><strong>${_tr('map.pop_actors', 'Acteurs')}:</strong> ${_escHtml(p.actors)}</div>`;
        popupHtml += `<div style="font-size:10px;margin-top:4px">
            <span style="color:${p.fatalities > 0 ? '#ef4444' : '#64748b'}"><strong>${_tr('map.pop_fatalities', 'Victimes')}:</strong> ${_escHtml(p.fatalities || 0)}</span>
            &middot; <span style="color:#64748b">${_escHtml(p.source || '')}</span>
            &middot; ${_escHtml(p.date || '')}
        </div>`;
        const srcUrl = _S.safeUrl(p.url);
        if (srcUrl) popupHtml += `<div style="margin-top:4px"><a href="${_escHtml(srcUrl)}" target="_blank" rel="noopener noreferrer" style="color:#3b82f6;font-size:10px">${_tr('map.pop_source', 'Source')}</a></div>`;
        popupHtml += '</div>';

        m.bindPopup(popupHtml);
        m.bindTooltip(_escHtml(`${p.event_type || _T.tr('map.pop_conflict', 'Conflit')} — ${p.country || ''}`), { direction: 'top', offset: [0, -6] });
        conflictsLayerGroup.addLayer(m);
    });

    if (!map.hasLayer(conflictsLayerGroup)) conflictsLayerGroup.addTo(map);

    const ce = document.getElementById('conflicts-count');
    const cf = document.getElementById('conflicts-fatalities');
    if (ce) ce.textContent = features.length;
    if (cf) cf.textContent = totalFatalities;

    const meta = data.metadata || {};
    const srcs = meta.sources || {};
    if (srcs.gdelt) _setSourceHealth('gdelt', srcs.gdelt.status === 'ok' ? 'ok' : 'warn');
    if (srcs.acled) _setSourceHealth('acled', srcs.acled.status === 'ok' ? 'ok' : srcs.acled.status === 'error' ? 'err' : 'warn');

    _setToggleStatus('status-conflicts', features.length > 0 ? 'on' : 'on');
}

async function loadConflictsLayer() {
    const cacheKey = 'geopol_conflicts_' + conflictsDays;
    try {
        // 1) Afficher immédiatement le cache local s'il existe
        const cached = localStorage.getItem(cacheKey);
        if (cached) {
            try {
                _setToggleStatus('status-conflicts', 'on');
                _renderConflicts(JSON.parse(cached));
                console.log('[Conflicts] Cache affiché, mise à jour en arrière-plan...');
            } catch(e) { /* cache corrompu */ }
        } else {
            _setToggleStatus('status-conflicts', 'loading');
        }

        // 2) Fetch frais — lecture Redis résiliente uniquement (jamais d'appel API)
        const r = await fetch(`/api/signals/conflicts/geojson?days=${conflictsDays}&limit=300`);
        if (!r.ok) throw new Error('HTTP ' + r.status);
        const data = await r.json();

        // 3) Mettre à jour le cache et le rendu
        try { localStorage.setItem(cacheKey, JSON.stringify(data)); } catch(e) { /* quota */ }
        _renderConflicts(data);
    } catch (err) {
        console.warn('[Conflicts] Load failed:', err);
        if (!localStorage.getItem(cacheKey)) {
            _setToggleStatus('status-conflicts', 'err');
            _setSourceHealth('gdelt', 'err');
        }
    }
}

function updateConflictsDays(val) {
    conflictsDays = parseInt(val);
    const el = document.getElementById('conflicts-days-value');
    if (el) el.textContent = val;
    if (document.getElementById('toggle-conflicts')?.checked) loadConflictsLayer();
}

// ---------------------------------------------------------------------------
// RSS GEOGRAPHIC COVERAGE
// ---------------------------------------------------------------------------
async function toggleRSSGeoLayer(enabled) {
    const statsEl = document.getElementById('rss-geo-stats');
    if (enabled) {
        _setToggleStatus('status-rss-geo', 'on');
        await loadRSSGeoLayer();
        if (statsEl) statsEl.classList.add('visible');
    } else {
        _setToggleStatus('status-rss-geo', '');
        if (rssGeoLayerGroup && map.hasLayer(rssGeoLayerGroup)) map.removeLayer(rssGeoLayerGroup);
        if (statsEl) statsEl.classList.remove('visible');
    }
    _syncGlobeLayer('rssGeo', enabled);
    _updateTabDots();
}

async function loadRSSGeoLayer() {
    try {
        const days = Math.max(1, Math.round(globalTimelineHours / 24));
        const r = await fetch(`/api/signals/rss-geo/geojson?days=${days}&limit=200`);
        if (!r.ok) throw new Error('HTTP ' + r.status);
        const data = await r.json();
        const features = data.features || [];

        if (!rssGeoLayerGroup) rssGeoLayerGroup = L.layerGroup();
        else rssGeoLayerGroup.clearLayers();

        features.forEach(f => {
            const [lon, lat] = f.geometry.coordinates;
            const p = f.properties;

            const m = L.circleMarker([lat, lon], {
                pane: 'rssGeoPane',
                radius: p.radius || 8,
                fillColor: _S.safeColor(p.color, '#22d3ee'),
                color: 'rgba(255,255,255,0.2)',
                weight: 1,
                fillOpacity: 0.6,
            });

            const titles = (p.recent_titles || []).map(t => `<li style="margin:2px 0">${_escHtml(t)}</li>`).join('');
            m.bindPopup(`<div style="min-width:180px;max-width:280px">
                <h4 style="margin:0 0 6px;color:${_S.safeColor(p.color, '#22d3ee')}">${_escHtml(p.country)} — ${_tr('map.pop_articles_count', '{n} articles', { n: p.article_count })}</h4>
                <ul style="margin:4px 0;padding-left:16px;font-size:11px;color:#94a3b8">${titles}</ul>
                <div style="font-size:10px;color:#64748b;margin-top:4px">${_tr('map.pop_latest', 'Dernier')}: ${_escHtml(p.latest_date || 'N/A')}</div>
            </div>`);
            m.bindTooltip(_escHtml(`${p.country}: ${_T.tr('map.pop_articles_count', '{n} articles', { n: p.article_count })}`), { direction: 'top', offset: [0, -6] });
            rssGeoLayerGroup.addLayer(m);
        });

        if (!map.hasLayer(rssGeoLayerGroup)) rssGeoLayerGroup.addTo(map);

        // Stats
        const meta = data.metadata || {};
        const rc = document.getElementById('rss-geo-countries');
        const rt = document.getElementById('rss-geo-total');
        if (rc) rc.textContent = meta.countries || features.length;
        if (rt) rt.textContent = meta.total_articles || 0;

        _setSourceHealth('rss', 'ok');
    } catch (err) {
        console.warn('[RSS Geo] Load failed:', err);
        _setToggleStatus('status-rss-geo', 'err');
        _setSourceHealth('rss', 'err');
    }
}

// ---------------------------------------------------------------------------
// MARKET ANOMALIES
// ---------------------------------------------------------------------------
// Le « prix du matériau » est celui d'un PROXY boursier (action minière ou ETF) : la couche montre une
// EXPOSITION des pays producteurs, pas un événement local (audit /map, A2). Le serveur distingue « aucune
// anomalie » (status ok) de « aucune donnée » (no_data) et de « en calcul » (warming) — audit C1-C2.
let _marketRetry = null;

async function toggleMarketAnomaliesLayer(enabled) {
    const statsEl = document.getElementById('market-anomalies-stats');
    if (enabled) {
        _setToggleStatus('status-market-anomalies', 'loading');
        await loadMarketAnomaliesLayer();
        if (statsEl) statsEl.classList.add('visible');
    } else {
        clearTimeout(_marketRetry); _marketRetry = null;
        _setToggleStatus('status-market-anomalies', '');
        if (marketAnomaliesLayerGroup && map.hasLayer(marketAnomaliesLayerGroup)) map.removeLayer(marketAnomaliesLayerGroup);
        if (statsEl) statsEl.classList.remove('visible');
    }
    _updateTabDots();
    _syncGlobeLayer('marketAnomalies', enabled);
}

function _setMarketNote(text, tone) {
    const el = document.getElementById('market-anomalies-note');
    if (!el) return;
    el.textContent = text || '';
    el.style.display = text ? '' : 'none';
    el.style.color = tone === 'warn' ? 'var(--warning)' : 'var(--text-muted)';
}

async function loadMarketAnomaliesLayer(_attempt) {
    _attempt = _attempt || 0;
    clearTimeout(_marketRetry); _marketRetry = null;
    try {
        const r = await fetch('/api/signals/market-anomalies/geojson');
        if (!r.ok) throw new Error('HTTP ' + r.status);
        const data = await r.json();
        const features = data.features || [];
        const meta = data.metadata || {};

        if (!marketAnomaliesLayerGroup) marketAnomaliesLayerGroup = L.layerGroup();
        else marketAnomaliesLayerGroup.clearLayers();

        features.forEach(f => {
            const [lon, lat] = f.geometry.coordinates;
            const p = f.properties;
            const isUp = p.z_score > 0;
            const color = _S.safeColor(p.color, isUp ? '#ef4444' : '#3b82f6');

            const m = L.circleMarker([lat, lon], {
                pane: 'marketAnomaliesPane',
                radius: p.radius || 10,
                fillColor: color,
                color: '#fff',
                weight: 2,
                fillOpacity: p.is_top_mover ? 0.55 : 0.8,
                dashArray: p.is_top_mover ? '3 3' : null,                  // sous le seuil : contour pointillé (la forme, pas que l'orange)
                className: (!p.is_top_mover && Math.abs(p.z_score) >= 5) ? 'anomaly-blink' : '',     // clignote : choc très fort seulement
            });

            const arrow = isUp ? '&#9650;' : '&#9660;';
            const dir = p.direction === 'hausse_anormale' ? _tr('map.pop_dir_up', 'Hausse')
                : (p.direction === 'baisse_anormale' ? _tr('map.pop_dir_down', 'Baisse') : _tr('map.pop_dir_move', 'Mouvement'));
            // Détail par proxy : « MP : +4,2 % (z 3,8) » — un matériau = la médiane de ses proxys (audit A2)
            const detail = Array.isArray(p.proxies_detail) ? p.proxies_detail : [];
            const proxyLines = detail.map(d => `<div style="font-size:11px;padding-left:8px">${_escHtml(d.ticker)} : ${_escHtml(_T.num(d.return_pct, 1, true))} % (z ${_escHtml(_T.num(d.z, 1, true))})</div>`).join('');
            const move20 = p.move_20d_pct != null ? ` · ${_tr('map.pop_move_20d', '20 séances')} ${_escHtml(_T.num(p.move_20d_pct, 1, true))} %` : '';
            m.bindPopup(`<div style="min-width:200px">
                <h4 style="margin:0 0 6px;color:${color}">${arrow} ${_escHtml(p.material)}</h4>
                <div style="font-size:11px"><strong>${p.reference_days ? _tr('map.pop_robust_z', 'z robuste du jour') : _tr('map.pop_z_legacy', 'z-score du cours')} :</strong> <span style="color:${color}">${_escHtml(_T.num(p.z_score, 2, true))}</span>${p.reference_days ? ` <span style="color:#94a3b8">(${_tr('map.pop_vs_year', 'contre {n} séances', { n: p.reference_days })})</span>` : ''}</div>
                <div style="font-size:11px"><strong>${_tr('map.pop_direction', 'Direction')} :</strong> ${dir}${p.is_top_mover ? ` <span style="color:#ff9800">(${_tr('map.pop_below_threshold', 'sous le seuil')})</span>` : ''}</div>
                ${p.return_pct != null ? `<div style="font-size:11px"><strong>${_tr('map.pop_move_day', 'Variation du jour')} :</strong> ${_escHtml(_T.num(p.return_pct, 1, true))} %${move20}</div>` : ''}
                <div style="font-size:11px"><strong>${_tr('map.pop_producer', 'Pays producteur')} :</strong> ${_escHtml(p.country)}</div>
                ${proxyLines ? `<div style="font-size:11px"><strong>${_tr('map.pop_proxies', 'Proxys boursiers')} (${_tr('map.pop_indirect', 'indicateurs indirects')}) :</strong></div>${proxyLines}` : ''}
                ${p.volatility ? `<div style="font-size:11px"><strong>${_tr('map.pop_vol', 'Volatilité annualisée')} :</strong> ${_escHtml(_T.num(p.volatility, 1))} %</div>` : ''}
                <div style="font-size:10px;color:#94a3b8;margin-top:5px">${_tr('map.pop_exposure', 'Exposition du pays producteur au mouvement de cours du proxy boursier : ni le cours du métal, ni un événement local.')}</div>
            </div>`);
            m.bindTooltip(_escHtml(`${p.material} z=${_T.num(p.z_score, 1, true)} (${p.country})`), { direction: 'top', offset: [0, -6] });
            marketAnomaliesLayerGroup.addLayer(m);
        });

        if (!map.hasLayer(marketAnomaliesLayerGroup)) marketAnomaliesLayerGroup.addTo(map);

        // Compteurs
        const mc = document.getElementById('market-anomalies-count');
        const mp = document.getElementById('market-anomalies-countries');
        if (mc) mc.textContent = meta.anomalies || 0;
        if (mp) mp.textContent = meta.countries_affected || 0;

        // État honnête de la couche
        if (meta.status === 'warming') {
            _setToggleStatus('status-market-anomalies', 'loading', _T.tr('map.anom_warming_tip', 'Calcul en cours côté serveur'));
            _setMarketNote(_T.tr('map.anom_warming_note', 'Données en cours de calcul — nouvel essai automatique.'), 'warn');
            if (_attempt < 4 && document.getElementById('toggle-market-anomalies')?.checked) {
                _marketRetry = setTimeout(() => loadMarketAnomaliesLayer(_attempt + 1), 45000);
            }
        } else if (meta.status === 'no_data') {
            const noProxy = meta.reason === 'catalogue_vide';
            _setToggleStatus('status-market-anomalies', 'warn', noProxy ? _T.tr('map.anom_noproxy_tip', 'Aucun proxy boursier chargé') : _T.tr('map.anom_down_tip', 'Source de cours indisponible'));
            _setMarketNote(noProxy
                ? _T.tr('map.anom_noproxy_note', 'Aucun proxy boursier chargé côté serveur (catalogues des matériaux) : aucun calcul possible — voir le journal du serveur.')
                : _T.tr('map.anom_nodata_note', 'Cours de marché indisponibles : aucun calcul possible pour le moment (ce n\'est pas « aucune anomalie »).'), 'warn');
        } else if (features.length === 0) {
            _setToggleStatus('status-market-anomalies', 'on', _T.tr('map.anom_none_tip', 'Aucune anomalie notable'));
            _setMarketNote(_T.tr('map.anom_note_none', 'Aucune anomalie : {n} matériaux analysés ({k} proxys boursiers), seuil |z| ≥ {thr}.',
                { n: meta.materials_analyzed != null ? meta.materials_analyzed : '?', k: meta.tickers_analyzed != null ? meta.tickers_analyzed : '?', thr: _T.num(meta.threshold || 3.5, 1) }));
        } else if (!meta.anomalies && meta.notable_movers) {
            _setToggleStatus('status-market-anomalies', 'on', _T.tr('map.anom_status_notable', 'Aucune anomalie au seuil'));
            _setMarketNote(_T.tr('map.anom_note_notable', 'Aucune anomalie au seuil (|z| ≥ {thr}) ; {n} mouvements notables sous le seuil, en orange.',
                { thr: _T.num(meta.threshold || 3.5, 1), n: meta.notable_movers }));
        } else {
            _setToggleStatus('status-market-anomalies', 'on');
            // Réponse d'avant la nouvelle méthode (cache Redis pas encore recalculé) : pas de « ? » à la place du nombre de signaux
            _setMarketNote(meta.independent_signals != null
                ? _T.tr('map.anom_note_ok', '{a} matériaux signalés, soit {s} signaux boursiers indépendants (plusieurs matériaux partagent un proxy). Exposition des pays producteurs, pas un événement local.',
                    { a: meta.anomalies || 0, s: meta.independent_signals })
                : _T.tr('map.anom_note_ok_simple', '{a} matériaux signalés. Exposition des pays producteurs, pas un événement local.', { a: meta.anomalies || 0 }));
        }
    } catch (err) {
        console.warn('[Market Anomalies] Load failed:', err);
        _setToggleStatus('status-market-anomalies', 'err');
        _setMarketNote(_T.tr('map.anom_load_fail', 'Chargement impossible.'), 'warn');
    }
}

// ---------------------------------------------------------------------------
// LOCAL CONFLICTS (RSS + SpaCy NER)
// ---------------------------------------------------------------------------
async function toggleLocalConflictsLayer(enabled) {
    const subEl = document.getElementById('sub-local-conflicts');
    const statsEl = document.getElementById('local-conflicts-stats');
    if (enabled) {
        _setToggleStatus('status-local-conflicts', 'on');
        if (subEl) subEl.style.display = '';
        await loadLocalConflictsLayer();
        if (statsEl) statsEl.classList.add('visible');
    } else {
        _setToggleStatus('status-local-conflicts', '');
        if (subEl) subEl.style.display = 'none';
        if (localConflictsLayerGroup && map.hasLayer(localConflictsLayerGroup)) map.removeLayer(localConflictsLayerGroup);
        if (statsEl) statsEl.classList.remove('visible');
    }
    _updateTabDots();
    _syncGlobeLayer('localConflicts', enabled);
}

function _renderLocalConflicts(data) {
    // Supporte les deux formats : {geojson: {features}} (Celery) et {features} (cold-cache/FeatureCollection)
    const features = data.geojson?.features || data.features || [];
    if (!localConflictsLayerGroup) localConflictsLayerGroup = L.layerGroup();
    else localConflictsLayerGroup.clearLayers();

    features.forEach(f => {
        const [lon, lat] = f.geometry.coordinates;
        const p = f.properties;
        const radius = p.marker_size || 12;

        const m = L.circleMarker([lat, lon], {
            radius: radius,
            fillColor: _S.safeColor(p.color, '#ff8c3c'),
            color: p.severity === 'critical' ? '#ff0000' : _S.safeColor(p.color, '#ff8c3c'),
            weight: p.severity === 'critical' ? 3 : 1,
            fillOpacity: 0.55,
            pane: 'conflictsPane',
        });

        const actors = (p.actors || []).slice(0, 5).map(_escHtml).join(', ');
        const articles = (p.sample_articles || []).slice(0, 3).map(a =>
            `<div style="font-size:10px;margin:2px 0;padding-left:8px;border-left:2px solid #555;">
                <em>${_escHtml(a.title?.substring(0, 80))}</em>
                <span style="color:#888">(${_escHtml(a.source)})</span>
            </div>`
        ).join('');

        m.bindPopup(`<div style="min-width:200px;">
            <div style="font-size:13px;font-weight:bold;color:${_S.safeColor(p.color, '#ff8c3c')}">${_tr('map.pop_tension_in', '{loc} — {score}/100', { loc: p.location, score: p.tension_score })}</div>
            <div style="font-size:11px;color:#aaa">${_escHtml(String(p.severity || '').toUpperCase())} · ${_tr('map.pop_articles_count', '{n} articles', { n: p.article_count })} · ${_tr('map.pop_sentiment', 'sentiment')} ${p.avg_sentiment != null ? Number(p.avg_sentiment).toFixed(2) : 'N/A'}</div>
            ${actors ? `<div style="font-size:11px;margin-top:4px;"><strong>${_tr('map.pop_actors', 'Acteurs')}:</strong> ${actors}</div>` : ''}
            ${articles ? `<div style="margin-top:4px;"><strong>${_tr('map.pop_articles', 'Articles')}:</strong>${articles}</div>` : ''}
        </div>`);
        m.bindTooltip(`${_escHtml(p.location)} : ${_escHtml(p.tension_score)}/100`, { direction: 'top', offset: [0, -8] });
        localConflictsLayerGroup.addLayer(m);
    });

    if (!map.hasLayer(localConflictsLayerGroup)) localConflictsLayerGroup.addTo(map);

    _setToggleStatus('status-local-conflicts', features.length > 0 ? 'on' : '');
    const cc = document.getElementById('local-conflicts-count');
    const ca = document.getElementById('local-conflicts-articles');
    if (cc) cc.textContent = features.length;
    if (ca) ca.textContent = data.articles_analyzed || 0;
}

async function loadLocalConflictsLayer() {
    const cacheKey = 'geopol_local_conflicts_' + localConflictsDays;
    try {
        // 1) Afficher immédiatement le cache local s'il existe
        const cached = localStorage.getItem(cacheKey);
        if (cached) {
            try {
                const cachedData = JSON.parse(cached);
                _setToggleStatus('status-local-conflicts', 'on');
                _renderLocalConflicts(cachedData);
                console.log('[Local Conflicts] Cache affiché, mise à jour en arrière-plan...');
            } catch(e) { /* cache corrompu, on continue */ }
        } else {
            _setToggleStatus('status-local-conflicts', 'loading');
        }

        // 2) Fetch frais en arrière-plan
        const r = await fetch(`/api/signals/local-conflicts/geojson?days=${localConflictsDays}&min_articles=1`);
        if (!r.ok) throw new Error('HTTP ' + r.status);
        const data = await r.json();

        // 3) Mettre à jour le cache et le rendu
        try { localStorage.setItem(cacheKey, JSON.stringify(data)); } catch(e) { /* quota */ }
        _renderLocalConflicts(data);
    } catch (err) {
        console.warn('[Local Conflicts] Load failed:', err);
        // Si le fetch échoue mais qu'on avait un cache, on garde l'affichage
        if (!localStorage.getItem(cacheKey)) {
            _setToggleStatus('status-local-conflicts', 'err');
        }
    }
}

function updateLocalConflictsDays(val) {
    localConflictsDays = parseInt(val) || 7;
    const el = document.getElementById('local-conflicts-days-value');
    if (el) el.textContent = localConflictsDays;
    const cb = document.getElementById('toggle-local-conflicts');
    if (cb?.checked) loadLocalConflictsLayer();
}

// HTML escape helper (contenu ET attributs entre guillemets ; 0 reste « 0 ») — static/js/map_safe.js
function _escHtml(str) { return _S.escHtml(str); }

// ---------------------------------------------------------------------------
// STATUS HELPERS
// ---------------------------------------------------------------------------
// État d'une couche : on | loading | warn | err | '' (audit /map, C21 : loading et warn étaient posés par le code
// mais sans rendu) ; `tip` s'affiche au survol du point.
const _statusTip = state => ({
    on: _T.tr('map.st_on', 'Actif'), loading: _T.tr('map.st_loading', 'Chargement…'),
    warn: _T.tr('map.st_warn', 'Aucune donnée ou données partielles'), err: _T.tr('map.st_err', 'Erreur de chargement'),
}[state]);
function _setToggleStatus(id, state, tip) {
    const el = document.getElementById(id);
    if (!el) return;
    const known = state === 'on' || state === 'err' || state === 'loading' || state === 'warn';
    el.className = 'ltoggle-status' + (known ? ' ' + state : '');
    el.title = known ? (tip || _statusTip(state)) : '';
    _labelToggleStatus(el, known ? state : '', known ? (tip || null) : null);
}
// Texte alternatif du point d'état (audit /map, A9) : un lecteur d'écran lit « Actif », « Erreur de chargement »…
// L'état « inactif » est dit aussi (le point vide ne serait sinon rien pour lui).
function _labelToggleStatus(el, state, tip) {
    el.setAttribute('role', 'img');
    el.setAttribute('aria-label', _A.statusLabel(state, _T.tr, tip));
}
function _initStatusLabels() {
    document.querySelectorAll('.ltoggle-status').forEach(el => {
        const state = ['on', 'loading', 'warn', 'err'].find(s => el.classList.contains(s)) || '';
        _labelToggleStatus(el, state, el.title || null);
    });
}

// ---------------------------------------------------------------------------
// CÂBLES SOUS-MARINS (TeleGeography — cache 7j)
// ---------------------------------------------------------------------------
async function toggleSubmarineCables(enabled) {
    if (enabled) {
        _setToggleStatus('status-cables', 'on');
        await loadSubmarineCablesLayer();
    } else {
        _setToggleStatus('status-cables', '');
        if (cablesLayerGroup && map.hasLayer(cablesLayerGroup)) map.removeLayer(cablesLayerGroup);
        if (landingPointsLayerGroup && map.hasLayer(landingPointsLayerGroup)) map.removeLayer(landingPointsLayerGroup);
    }
    _syncGlobeLayer('submarineCables', enabled);
    _updateTabDots();
}

async function loadSubmarineCablesLayer() {
    try {
        _setToggleStatus('status-cables', 'loading');
        const [rCables, rLandings] = await Promise.all([
            fetch('/api/geopol/submarine-cables/geojson').then(r => r.ok ? r.json() : null).catch(() => null),
            fetch('/api/geopol/submarine-cables/landing-points/geojson').then(r => r.ok ? r.json() : null).catch(() => null)
        ]);

        // Câbles (MultiLineString → polylines Leaflet)
        if (!cablesLayerGroup) cablesLayerGroup = L.layerGroup();
        else cablesLayerGroup.clearLayers();

        const features = rCables?.features || [];
        features.forEach(feat => {
            const props = feat.properties || {};
            const color = _S.safeColor(props.color, '#4db6ff');
            const name  = props.name  || 'Câble inconnu';
            const tip   = [
                `<b>${_escHtml(name)}</b>`,
                props.owners  ? _escHtml(props.owners)  : null,
                props.rfs     ? `RFS\u00a0: ${_escHtml(props.rfs)}` : null,
                props.length_km ? `${_escHtml(props.length_km)}\u00a0km` : null
            ].filter(Boolean).join('<br>');

            const coords = feat?.geometry?.type === 'MultiLineString'
                ? feat.geometry.coordinates
                : feat?.geometry?.type === 'LineString'
                    ? [feat.geometry.coordinates]
                    : [];

            coords.forEach(line => {
                const latlngs = line.map(c => [c[1], c[0]]);
                L.polyline(latlngs, {
                    pane: 'cablesPane',
                    color, weight: 1.5, opacity: 0.65, interactive: true
                }).bindTooltip(tip, { sticky: true }).addTo(cablesLayerGroup);
            });
        });
        if (!map.hasLayer(cablesLayerGroup)) cablesLayerGroup.addTo(map);

        // Points d'atterrage (cercles)
        if (!landingPointsLayerGroup) landingPointsLayerGroup = L.layerGroup();
        else landingPointsLayerGroup.clearLayers();

        (rLandings?.features || []).forEach(feat => {
            if (feat?.geometry?.type !== 'Point') return;
            const [lng, lat] = feat.geometry.coordinates;
            const props = feat.properties || {};
            L.circleMarker([lat, lng], {
                pane: 'cablesPane',
                radius: 3, weight: 1, color: '#fff',
                fillColor: '#4db6ff', fillOpacity: 0.85, interactive: true
            }).bindTooltip(_escHtml(props.name || "Point d'atterrage"), { sticky: true })
              .addTo(landingPointsLayerGroup);
        });
        if (!map.hasLayer(landingPointsLayerGroup)) landingPointsLayerGroup.addTo(map);

        const nC = features.length;
        const nL = rLandings?.features?.length || 0;
        _setToggleStatus('status-cables', nC > 0 ? 'on' : '');
        console.log(`[Cables] ${nC} câbles, ${nL} points d'atterrage`);
    } catch (err) {
        console.warn('[Cables] Load failed:', err);
        _setToggleStatus('status-cables', 'err');
    }
}

// ---------------------------------------------------------------------------
// GLOBE 3D — état des cases → couches du globe (audit /map, C9, C12, C14)
// ---------------------------------------------------------------------------
// Avant : à la bascule en 3D, les cases cochées en 2D restaient cochées mais le globe était vide (toutes les
// couches du globe démarraient à « non visible »).
const GLOBE_LAYER_TOGGLES = {
    air: 'toggle-airtraffic', conflicts: 'toggle-conflicts', earthquakes: 'toggle-earthquakes',
    lightning: 'toggle-lightning', sdr: 'toggle-sdr', entities: 'toggle-geopol-entities',
    narratives: 'toggle-narratives', weather: 'toggle-weather-3d', maritime: 'toggle-maritime',
    localConflicts: 'toggle-local-conflicts', marketAnomalies: 'toggle-market-anomalies',
    submarineCables: 'toggle-cables', rssGeo: 'toggle-rss-geo', cableLandings: 'toggle-cable-landings',
    activeFires: 'toggle-fires-3d', osomeFlows: 'toggle-osome-flows',
};
// Commutateurs propres au globe : (clé de couche → pastille d'état)
const GLOBE_ONLY_STATUS = {
    weather: 'status-weather-3d', cableLandings: 'status-cable-landings',
    activeFires: 'status-fires-3d', osomeFlows: 'status-osome-flows',
};

/** Pose la visibilité de chaque couche du globe d'après les cases, règle la fenêtre, charge les couches visibles. */
function syncGlobeFromToggles() {
    const g = window.globe3d;
    if (!g) return Promise.resolve();
    g.setDays(Math.max(1, Math.min(30, Math.round(globalTimelineHours / 24))));
    Object.entries(GLOBE_LAYER_TOGGLES).forEach(([key, id]) => {
        const el = document.getElementById(id);
        if (g._layerDefs[key]) g._layerDefs[key].visible = !!(el && el.checked);
    });
    return g.loadVisible().then(() => {
        Object.keys(GLOBE_ONLY_STATUS).forEach(_refreshGlobeOnlyStatus);
        _updateFiresCount3D();
    });
}

function _refreshGlobeOnlyStatus(key) {
    const g = window.globe3d, id = GLOBE_ONLY_STATUS[key];
    if (!g || !id) return;
    const el = document.getElementById(GLOBE_LAYER_TOGGLES[key]);
    if (!el || !el.checked) { _setToggleStatus(id, ''); return; }
    const n = (g._data[key] || []).length;
    const meta = g._meta && g._meta[key];
    if (!n && meta && meta.kind === 'state') {       // couche calculée côté serveur : en cours, ou en échec (raison donnée)
        // Code de raison du serveur → texte, comme en 2D (feux : clé absente, sources muettes ou en échec…)
        const SIM = window.SatelliteIntelligenceManager;
        const reason = key === 'activeFires' && SIM && SIM.firesReason ? SIM.firesReason(meta.reason) : (meta.reason || '?');
        _setToggleStatus(id, meta.status === 'warming' ? 'loading' : 'warn', meta.status === 'warming'
            ? _T.tr('map.fires_warming', 'Calcul en cours côté serveur')
            : _T.tr('map.fires_error', 'Grille des feux indisponible côté serveur ({reason})', { reason }));
        return;
    }
    _setToggleStatus(id, n > 0 ? 'on' : 'warn', n > 0 ? _T.tr('map.st_items', '{n} éléments', { n }) : _T.tr('map.st_none', 'Aucune donnée reçue'));
}

function _updateFiresCount3D() {
    const g = window.globe3d;
    const box = document.getElementById('fires-count-display'), el = document.getElementById('fires-count');
    if (!g || !box || !el) return;
    const on = document.getElementById('toggle-fires-3d')?.checked;
    const shown = (g._data.activeFires || []).length, meta = g._meta.activeFires;
    if (!on || !shown) { if (on === false) box.style.display = 'none'; return; }
    el.textContent = meta && meta.kind === 'grid'
        ? _T.tr('map.fires_grid_count', '{cells} cellules · {n} détections', { cells: shown, n: meta.total })
        : (meta ? `${shown} sur ${meta.total}` : String(shown));
    box.style.display = '';
}

/** Commutateur propre au globe (météo, feux, atterrages, flux OSoME) : montre/cache, charge, met l'état à jour. */
async function toggleGlobeOnlyLayer(key, enabled) {
    const g = window.globe3d;
    if (!g) return;
    const id = GLOBE_ONLY_STATUS[key];
    if (enabled && id) _setToggleStatus(id, 'loading');
    g.toggleLayer(key, enabled);
    if (enabled) await g.refreshLayer(key);        // données fraîches ; la requête en vol est partagée avec toggleLayer
    _refreshGlobeOnlyStatus(key);
    if (key === 'activeFires') _updateFiresCount3D();
    _updateTabDots();
}

// ---------------------------------------------------------------------------
// INIT ON LOAD
// ---------------------------------------------------------------------------
document.addEventListener('DOMContentLoaded', function() {
    // Accessibilité du panneau : onglets clavier/ARIA, texte alternatif des points d'état (audit /map, A9)
    _tabsController = _A.initTabs(document);
    _initStatusLabels();
    _updateTabDots();

    // Init map
    initMap();

    // Recalculate size
    setTimeout(() => { if (map) map.invalidateSize(); }, 100);

    // Load geopolitical entities only if checkbox is checked
    const geoToggle = document.getElementById('toggle-geopol-entities');
    if (geoToggle && geoToggle.checked) {
        setTimeout(addGeopoliticalEntitiesLayer, 800);
    }

    // Check source health (toutes les 5 min pour préserver le rate limit)
    setTimeout(checkSourceHealth, 3000);
    setInterval(checkSourceHealth, 300000);

    // Final resize
    setTimeout(() => { if (map) map.invalidateSize(); }, 1500);
});
