'use strict';

// ── i18n helper ─────────────────────────────────────────────────
function _dt(key, fallback) {
  return (window.i18n && window.i18n.t) ? (window.i18n.t(key) || fallback) : fallback;
}

// ============================================================================
// SÉCURITÉ XSS — FONCTIONS D'ÉCHAPPEMENT
// ============================================================================

/**
 * Échappe les caractères spéciaux HTML pour prévenir les injections XSS.
 * À utiliser pour les VALEURS SCALAIRES dans le HTML.
 */
function escapeHtml(text) {
    if (text == null) return '';
    const div = document.createElement('div');
    div.textContent = String(text);
    return div.innerHTML;
}

/**
 * Template tag sécurisé pour les variables scalaires.
 * NE PAS utiliser pour des strings HTML pré-construites.
 */
function safeHTML(strings, ...values) {
    return strings.reduce((result, str, i) => {
        const value = values[i] !== undefined ? escapeHtml(String(values[i])) : '';
        return result + str + value;
    }, '');
}

// ============================================================================
// CONVERSION CODES ISO-2 → ISO-3 (pour matching GeoJSON / World Bank)
// ============================================================================

const ISO2_TO_ISO3 = {
    'AT': 'AUT', 'BE': 'BEL', 'BG': 'BGR', 'CY': 'CYP', 'CZ': 'CZE',
    'DE': 'DEU', 'DK': 'DNK', 'EE': 'EST', 'EL': 'GRC', 'ES': 'ESP',
    'FI': 'FIN', 'FR': 'FRA', 'HR': 'HRV', 'HU': 'HUN', 'IE': 'IRL',
    'IT': 'ITA', 'LT': 'LTU', 'LU': 'LUX', 'LV': 'LVA', 'MT': 'MLT',
    'NL': 'NLD', 'PL': 'POL', 'PT': 'PRT', 'RO': 'ROU', 'SE': 'SWE',
    'SI': 'SVN', 'SK': 'SVK', 'UK': 'GBR', 'US': 'USA', 'JP': 'JPN',
    'CN': 'CHN', 'RU': 'RUS', 'BR': 'BRA', 'IN': 'IND', 'CA': 'CAN',
    'AU': 'AUS', 'TR': 'TUR', 'SA': 'SAU', 'ZA': 'ZAF', 'NG': 'NGA',
    'EG': 'EGY', 'MX': 'MEX', 'ID': 'IDN', 'ME': 'MNE', 'RS': 'SRB',
    'MK': 'MKD', 'AL': 'ALB', 'IS': 'ISL', 'NO': 'NOR', 'CH': 'CHE',
    'LI': 'LIE', 'BA': 'BIH', 'KR': 'KOR', 'AR': 'ARG', 'CL': 'CHL',
    'CO': 'COL', 'PE': 'PER', 'VN': 'VNM', 'TH': 'THA', 'MY': 'MYS',
    'PH': 'PHL', 'PK': 'PAK', 'BD': 'BGD', 'UA': 'UKR', 'PL': 'POL',
    'IR': 'IRN', 'IQ': 'IRQ', 'IL': 'ISR', 'AE': 'ARE', 'QA': 'QAT',
    'KW': 'KWT', 'OM': 'OMN', 'MA': 'MAR', 'TN': 'TUN', 'DZ': 'DZA',
    'ET': 'ETH', 'KE': 'KEN', 'TZ': 'TZA', 'GH': 'GHA', 'SN': 'SEN',
    'CM': 'CMR', 'CI': "CIV", 'NZ': 'NZL', 'SG': 'SGP', 'HK': 'HKG',
};

function normalizeToISO3(code) {
    if (!code) return null;
    const c = String(code).toUpperCase().trim();
    if (c.length === 3) return c;
    if (c.length === 2) return ISO2_TO_ISO3[c] || null;
    return null;
}

// ============================================================================
// CLASSE PRINCIPALE
// ============================================================================

class DemographicDashboard {
    constructor() {
        // État
        this.currentTab = 'map';
        this.currentMapIndicator = 'NY.GDP.PCAP.CD';
        this.currentCountry = null;

        // Leaflet
        this.map = null;
        this.geojsonLayer = null;
        this._geoJSONCache = null;

        // Chart.js instances
        this.timelineChart = null;
        this.comparisonChart = null;

        // Caches données
        this.countryDataCache = {};
        this.worldMapCache = {};

        this.init();
    }

    async init() {
        console.log('[DEMO] DemographicDashboard v3.0 init');
        this.setupTabs();
        this.setupEventListeners();
        await this.loadStats();
        this.initMap();
        this.loadWorldMap();
    }

    // =========================================================================
    // NAVIGATION PAR ONGLETS
    // =========================================================================

    setupTabs() {
        document.querySelectorAll('.demo-tab-btn').forEach(btn => {
            btn.addEventListener('click', () => this.switchTab(btn.dataset.tab));
        });
    }

    switchTab(tabName) {
        this.currentTab = tabName;

        document.querySelectorAll('.demo-tab-content').forEach(t => t.classList.add('hidden'));
        document.querySelectorAll('.demo-tab-btn').forEach(b => b.classList.remove('active'));

        const tabEl = document.getElementById(`tab-${tabName}`);
        if (tabEl) tabEl.classList.remove('hidden');

        const btnEl = document.querySelector(`[data-tab="${tabName}"]`);
        if (btnEl) btnEl.classList.add('active');

        // Leaflet requiert invalidateSize() après affichage
        if (tabName === 'map' && this.map) {
            setTimeout(() => this.map.invalidateSize(), 150);
        }
    }

    // =========================================================================
    // EVENT LISTENERS
    // =========================================================================

    setupEventListeners() {
        // Boutons collecte
        const btnStrategic = document.getElementById('btn-collect-strategic');
        const btnFull = document.getElementById('btn-collect-full');
        const btnBootstrap = document.getElementById('btn-collect-bootstrap');
        if (btnStrategic) btnStrategic.addEventListener('click', () => this.collectData('strategic'));
        if (btnFull) btnFull.addEventListener('click', () => this.collectData('full'));
        if (btnBootstrap) btnBootstrap.addEventListener('click', () => this.collectData('bootstrap'));

        // Carte mondiale
        const btnApplyMap = document.getElementById('btn-apply-map');
        const mapSelect = document.getElementById('map-indicator-select');
        if (btnApplyMap) btnApplyMap.addEventListener('click', () => this.loadWorldMap());
        if (mapSelect) mapSelect.addEventListener('change', (e) => { this.currentMapIndicator = e.target.value; });

        // Analyse pays
        const countrySearch = document.getElementById('country-search');
        const countryCodeSelect = document.getElementById('country-code-select');
        const timelineSelect = document.getElementById('timeline-indicator-select');

        if (countrySearch) {
            countrySearch.addEventListener('input', (e) => this.filterCountrySelect(e.target.value));
        }
        if (countryCodeSelect) {
            countryCodeSelect.addEventListener('change', (e) => {
                if (e.target.value) this.loadCountryDashboard(e.target.value);
            });
        }
        if (timelineSelect) {
            timelineSelect.addEventListener('change', (e) => {
                if (this.currentCountry) {
                    const cachedData = this.countryDataCache[this.currentCountry];
                    this.loadTimeline(this.currentCountry, e.target.value, cachedData);
                }
            });
        }

        // Comparaison
        const btnCompare = document.getElementById('btn-compare');
        if (btnCompare) {
            btnCompare.addEventListener('click', () => {
                const indicator = document.getElementById('comparison-indicator-select')?.value;
                const countriesEl = document.getElementById('comparison-countries-select');
                const countries = countriesEl
                    ? Array.from(countriesEl.selectedOptions).map(o => o.value)
                    : [];
                if (indicator && countries.length > 0) {
                    this.loadComparison(indicator, countries);
                } else {
                    this.showNotification(_dt('demo.select_indicator_prompt', 'Sélectionnez un indicateur et au moins un pays'), 'info');
                }
            });
        }

        // Classements
        const btnRankings = document.getElementById('btn-rankings');
        if (btnRankings) {
            btnRankings.addEventListener('click', () => {
                const indicator = document.getElementById('ranking-indicator-select')?.value;
                const order = document.getElementById('ranking-order-select')?.value || 'desc';
                const limit = parseInt(document.getElementById('ranking-limit')?.value || '20');
                if (indicator) this.loadRankings(indicator, order, limit);
            });
        }
    }

    // =========================================================================
    // STATS & PAYS DISPONIBLES
    // =========================================================================

    async loadStats() {
        try {
            const data = await this.fetchData('/demographic/api/stats');
            if (data.success && data.stats) {
                const el1 = document.getElementById('hdr-countries');
                const el2 = document.getElementById('hdr-indicators');
                if (el1) el1.textContent = data.stats.countries || 0;
                if (el2) el2.textContent = data.stats.indicators || 0;

                // Afficher CTA si base vide
                if (!data.stats.has_data || data.stats.countries === 0) {
                    this._showEmptyStateCTA();
                } else {
                    this._hideEmptyStateCTA();
                }
            }
            await this.loadCountrySelect();
        } catch (e) {
            console.error('[DEMO] loadStats error:', e);
        }
    }

    _showEmptyStateCTA() {
        const cta = document.getElementById('empty-state-cta');
        if (cta) cta.classList.remove('hidden');
    }

    _hideEmptyStateCTA() {
        const cta = document.getElementById('empty-state-cta');
        if (cta) cta.classList.add('hidden');
    }

    async loadCountrySelect() {
        try {
            const data = await this.fetchData('/demographic/api/countries');
            if (!data.success || !data.countries) return;

            const select = document.getElementById('country-code-select');
            if (!select) return;

            select.innerHTML = '<option value="">— Sélectionner un pays —</option>';
            data.countries.forEach(c => {
                const opt = document.createElement('option');
                opt.value = c.code;
                const name = escapeHtml(c.name || c.code);
                const indCount = c.indicators || 0;
                opt.textContent = `${c.name || c.code} (${c.code}) — ${indCount} ind.`;
                select.appendChild(opt);
            });
        } catch (e) {
            console.error('[DEMO] loadCountrySelect error:', e);
        }
    }

    filterCountrySelect(searchTerm) {
        const select = document.getElementById('country-code-select');
        if (!select) return;
        const term = searchTerm.toLowerCase();
        Array.from(select.options).forEach(opt => {
            if (!opt.value) return; // Conserver le placeholder
            opt.style.display = opt.textContent.toLowerCase().includes(term) ? '' : 'none';
        });
    }

    // =========================================================================
    // ONGLET 1 — CARTE MONDIALE (CHOROPLÈTHE LEAFLET)
    // =========================================================================

    initMap() {
        const container = document.getElementById('world-map');
        if (!container || this.map) return;

        this.map = L.map('world-map', {
            center: [20, 0],
            zoom: 2,
            minZoom: 1,
            maxZoom: 7,
            worldCopyJump: true,
            zoomControl: true
        });

        // Basemap sombre PMTiles (cohérent avec l'interface)
        var basemapPane = this.map.createPane('basemapPane');
        basemapPane.style.zIndex = 100;
        basemapPane.style.pointerEvents = 'none';
        protomapsL.leafletLayer({
            url: '/static/data/basemap.pmtiles',
            flavor: 'dark',
            attribution: '© OpenStreetMap | Protomaps',
            pane: 'basemapPane',
        }).addTo(this.map);
    }

    async loadWorldMap(indicatorId) {
        if (indicatorId) this.currentMapIndicator = indicatorId;
        const id = this.currentMapIndicator;

        // Mise à jour du sélecteur
        const mapSelect = document.getElementById('map-indicator-select');
        if (mapSelect && mapSelect.value !== id) mapSelect.value = id;

        // Vérifier cache
        if (this.worldMapCache[id]) {
            this._renderChoropleth(this.worldMapCache[id].mapData, this.worldMapCache[id].geoJSON);
            return;
        }

        const mapEl = document.getElementById('world-map');
        if (mapEl) mapEl.style.opacity = '0.6';

        try {
            const [mapData, geoJSON] = await Promise.all([
                this.fetchData(`/demographic/api/world-map/${encodeURIComponent(id)}`),
                this._loadGeoJSON()
            ]);

            if (mapEl) mapEl.style.opacity = '1';

            if (mapData.success && geoJSON) {
                this.worldMapCache[id] = { mapData, geoJSON };
                this._renderChoropleth(mapData, geoJSON);
            } else if (!mapData.countries || mapData.countries.length === 0) {
                this.showNotification(_dt('demo.no_data_indicator', 'Aucune donnée pour cet indicateur. Lancez une Collecte Stratégique.'), 'info');
                this._renderEmptyMap(geoJSON);
            }
        } catch (e) {
            console.error('[DEMO] loadWorldMap error:', e);
            if (mapEl) mapEl.style.opacity = '1';
            this.showNotification('Erreur chargement carte', 'error');
        }
    }

    async _loadGeoJSON() {
        if (this._geoJSONCache) return this._geoJSONCache;
        const url = 'https://cdn.jsdelivr.net/gh/datasets/geo-countries@master/data/countries.geojson';
        try {
            const resp = await fetch(url);
            if (!resp.ok) throw new Error(`GeoJSON HTTP ${resp.status}`);
            this._geoJSONCache = await resp.json();
            return this._geoJSONCache;
        } catch (e) {
            console.error('[DEMO] GeoJSON load failed:', e);
            return null;
        }
    }

    _renderEmptyMap(geoJSON) {
        if (!this.map || !geoJSON) return;
        if (this.geojsonLayer) this.geojsonLayer.remove();
        this.geojsonLayer = L.geoJSON(geoJSON, {
            style: () => ({ fillColor: '#374151', weight: 0.5, color: '#1f2937', fillOpacity: 0.4 })
        }).addTo(this.map);
    }

    _renderChoropleth(mapData, geoJSON) {
        if (!this.map || !geoJSON) return;

        // Construire lookup code→données
        const valueMap = {};
        (mapData.countries || []).forEach(c => {
            const code3 = normalizeToISO3(c.code);
            if (code3) valueMap[code3] = c;
        });

        // Calcul percentiles p5/p95 pour normalisation (évite les outliers)
        const values = Object.values(valueMap)
            .map(c => c.value)
            .filter(v => v != null && !isNaN(v))
            .sort((a, b) => a - b);

        if (values.length === 0) {
            this.showNotification('Pas de données pour cet indicateur', 'info');
            this._renderEmptyMap(geoJSON);
            return;
        }

        const p5 = values[Math.floor(values.length * 0.05)] ?? values[0];
        const p95 = values[Math.floor(values.length * 0.95)] ?? values[values.length - 1];

        // Retirer la couche précédente
        if (this.geojsonLayer) this.geojsonLayer.remove();

        this.geojsonLayer = L.geoJSON(geoJSON, {
            style: (feature) => {
                // Ce GeoJSON utilise 'ISO3166-1-Alpha-3' (pas ISO_A3)
                const code = feature.properties['ISO3166-1-Alpha-3'] || feature.properties.ISO_A3;
                if (!code) return { fillColor: '#374151', weight: 0.3, color: '#1f2937', fillOpacity: 0.2 };
                const d = valueMap[code];
                return {
                    fillColor: d ? this._choroplethColor(d.value, p5, p95) : '#374151',
                    weight: 0.5,
                    opacity: 1,
                    color: '#1f2937',
                    fillOpacity: d ? 0.85 : 0.25
                };
            },
            onEachFeature: (feature, layer) => {
                const code = feature.properties['ISO3166-1-Alpha-3'] || feature.properties.ISO_A3;
                if (!code) return;
                const d = valueMap[code];
                const name = feature.properties.name || feature.properties.ADMIN || code;

                if (d) {
                    const val = this.formatValue(d.value);
                    const indName = escapeHtml(mapData.indicator_name || this.currentMapIndicator);
                    layer.bindTooltip(
                        `<b>${escapeHtml(name)}</b><br>${indName}: <span style="color:#f59e0b;font-weight:600">${val}</span> (${d.year || '—'})`,
                        { direction: 'top', sticky: true }
                    );
                    layer.on('mouseover', function () { this.setStyle({ weight: 2, color: '#f59e0b' }); });
                    layer.on('mouseout', () => { this.geojsonLayer.resetStyle(layer); });
                } else {
                    layer.bindTooltip(
                        `<b>${escapeHtml(name)}</b><br><span style="color:#9ca3af">Pas de données</span>`,
                        { direction: 'top', sticky: true }
                    );
                }
            }
        }).addTo(this.map);

        // Légende et top 5
        this._updateMapLegend(p5, p95, mapData.indicator_name || this.currentMapIndicator);
        this._renderTop5(mapData.countries || []);
    }

    /** Échelle de couleur jaune→orange→rouge (valeurs croissantes = plus chaud) */
    _choroplethColor(value, min, max) {
        if (value == null || isNaN(value)) return '#374151';
        const t = Math.max(0, Math.min(1, (value - min) / (max - min || 1)));
        // Palette: jaune pâle → rouge foncé
        const stops = [
            [254, 240, 138],  // #fef08a  t=0
            [253, 186, 116],  // #fdba74  t=0.25
            [249, 115, 22],   // #f97316  t=0.5
            [220, 38, 38],    // #dc2626  t=0.75
            [127, 29, 29]     // #7f1d1d  t=1
        ];
        const n = stops.length - 1;
        const i = Math.min(Math.floor(t * n), n - 1);
        const f = t * n - i;
        const c1 = stops[i], c2 = stops[i + 1];
        const r = Math.round(c1[0] + f * (c2[0] - c1[0]));
        const g = Math.round(c1[1] + f * (c2[1] - c1[1]));
        const b = Math.round(c1[2] + f * (c2[2] - c1[2]));
        return `rgb(${r},${g},${b})`;
    }

    _updateMapLegend(min, max, indicatorName) {
        const minEl = document.getElementById('legend-min');
        const maxEl = document.getElementById('legend-max');
        const nameEl = document.getElementById('legend-indicator-name');
        if (minEl) minEl.textContent = this.formatValue(min);
        if (maxEl) maxEl.textContent = this.formatValue(max);
        if (nameEl) nameEl.textContent = indicatorName.length > 30 ? indicatorName.slice(0, 30) + '…' : indicatorName;
    }

    _renderTop5(countries) {
        const container = document.getElementById('map-top5');
        if (!container) return;

        const top = (countries || []).slice(0, 5);
        if (top.length === 0) {
            container.innerHTML = '<p class="text-gray-400 text-sm">Aucune donnée</p>';
            return;
        }

        const medals = ['🥇', '🥈', '🥉', '4.', '5.'];
        container.innerHTML = top.map((c, i) => {
            const name = escapeHtml(c.name || c.code || '?');
            const val = this.formatValue(c.value);
            return `<div class="flex justify-between items-center py-1 border-b border-gray-100 last:border-0 text-sm">
                <span>${medals[i]} <span class="font-medium text-gray-700">${name}</span></span>
                <span class="font-semibold text-amber-600">${val}</span>
            </div>`;
        }).join('');
    }

    // =========================================================================
    // ONGLET 2 — ANALYSE PAYS
    // =========================================================================

    async loadCountryDashboard(countryCode) {
        this.currentCountry = countryCode;

        let data;
        if (this.countryDataCache[countryCode]) {
            data = this.countryDataCache[countryCode];
        } else {
            try {
                data = await this.fetchData(`/demographic/api/country/${encodeURIComponent(countryCode)}`);
                if (data.success) this.countryDataCache[countryCode] = data;
            } catch (e) {
                console.error('[DEMO] loadCountryDashboard error:', e);
                this.showNotification(`Erreur chargement données ${countryCode}`, 'error');
                return;
            }
        }

        this._renderKPIs(data);
        this._renderDetailTable(data);

        const timelineIndicator = document.getElementById('timeline-indicator-select')?.value || 'NY.GDP.PCAP.CD';
        this.loadTimeline(countryCode, timelineIndicator, data);
    }

    _renderKPIs(countryData) {
        const reset = () => {
            ['kpi-population', 'kpi-gdp', 'kpi-unemployment', 'kpi-lifeexp', 'kpi-education']
                .forEach(id => { const el = document.getElementById(id); if (el) el.textContent = '—'; });
        };

        if (!countryData.success || !countryData.data) { reset(); return; }

        // Aplatir tous les indicateurs, garder la valeur la plus récente par indicator_id
        const allIndicators = {};
        Object.values(countryData.data).forEach(catIndicators => {
            (catIndicators || []).forEach(ind => {
                const existing = allIndicators[ind.indicator_id];
                if (!existing || ind.year > existing.year) {
                    allIndicators[ind.indicator_id] = ind;
                }
            });
        });

        const set = (id, value) => { const el = document.getElementById(id); if (el) el.textContent = value; };

        const pop = allIndicators['SP.POP.TOTL'];
        const gdp = allIndicators['NY.GDP.PCAP.CD'];
        const unem = allIndicators['SL.UEM.TOTL.ZS'];
        const life = allIndicators['SP.DYN.LE00.IN'];
        const educ = allIndicators['SE.XPD.TOTL.GD.ZS'];

        set('kpi-population', pop ? this.formatValue(pop.value) : '—');
        set('kpi-gdp', gdp ? this.formatValue(gdp.value) + ' $' : '—');
        set('kpi-unemployment', unem ? (Number(unem.value).toFixed(1) + '%') : '—');
        set('kpi-lifeexp', life ? (Number(life.value).toFixed(1) + ' ans') : '—');
        set('kpi-education', educ ? (Number(educ.value).toFixed(1) + '%') : '—');
    }

    loadTimeline(countryCode, indicatorId, countryData = null) {
        const data = countryData || this.countryDataCache[countryCode];
        const canvas = document.getElementById('timeline-chart');
        const noData = document.getElementById('timeline-no-data');

        const showNoData = (msg) => {
            if (canvas) canvas.style.display = 'none';
            if (noData) {
                noData.classList.remove('hidden');
                const p = noData.querySelector('p');
                if (p) p.textContent = msg;
            }
        };

        if (!data || !data.success || !data.data) {
            showNoData(_dt('demo.select_timeline_prompt', 'Sélectionnez un pays pour afficher l\'évolution temporelle'));
            return;
        }

        // Collecter tous les points de la série temporelle pour cet indicateur
        const points = [];
        Object.values(data.data).forEach(catIndicators => {
            (catIndicators || []).forEach(ind => {
                if (ind.indicator_id === indicatorId && ind.year && ind.value != null) {
                    points.push({ year: ind.year, value: ind.value });
                }
            });
        });

        if (points.length === 0) {
            showNoData(_dt('demo.no_country_data', 'Aucune donnée pour cet indicateur dans ce pays'));
            return;
        }

        points.sort((a, b) => a.year - b.year);
        const labels = points.map(p => p.year);
        const values = points.map(p => p.value);

        if (noData) noData.classList.add('hidden');
        if (canvas) canvas.style.display = '';

        if (this.timelineChart) {
            this.timelineChart.destroy();
            this.timelineChart = null;
        }

        this.timelineChart = new Chart(canvas, {
            type: 'line',
            data: {
                labels,
                datasets: [{
                    label: indicatorId,
                    data: values,
                    borderColor: '#f59e0b',
                    backgroundColor: 'rgba(245,158,11,0.08)',
                    borderWidth: 2,
                    pointRadius: 3,
                    pointBackgroundColor: '#f59e0b',
                    tension: 0.3,
                    fill: true
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: true,
                plugins: {
                    legend: { display: false },
                    tooltip: {
                        callbacks: {
                            label: (ctx) => `${this.formatValue(ctx.parsed.y)}`
                        }
                    }
                },
                scales: {
                    x: { grid: { color: 'rgba(0,0,0,0.05)' } },
                    y: {
                        grid: { color: 'rgba(0,0,0,0.05)' },
                        ticks: { callback: (v) => this.formatValue(v) }
                    }
                }
            }
        });
    }

    _renderDetailTable(countryData) {
        const container = document.getElementById('country-detail-table');
        if (!container) return;

        if (!countryData.success || !countryData.data) {
            container.innerHTML = '<p class="text-gray-400 text-center py-6">' + _dt('demo.no_data_available', 'Aucune donnée disponible') + '</p>';
            return;
        }

        const CAT_META = {
            'economy':    { icon: '💰', label: _dt('demo.category_economy', 'Économie'),    badge: 'badge-economy' },
            'population': { icon: '👥', label: _dt('demo.category_population', 'Population'), badge: 'badge-population' },
            'social':     { icon: '🤝', label: _dt('demo.category_social', 'Social'),        badge: 'badge-social' },
            'health':     { icon: '❤', label: _dt('demo.category_health', 'Santé'),         badge: 'badge-health' },
            'education':  { icon: '📚', label: _dt('demo.category_education', 'Éducation'),  badge: 'badge-education' },
            'unknown':    { icon: '📊', label: _dt('demo.category_other', 'Autres'),         badge: '' },
        };

        let totalRows = 0;
        let html = '<div class="detail-panels-wrapper">';

        Object.entries(countryData.data).forEach(([category, indicators]) => {
            if (!indicators || indicators.length === 0) return;
            totalRows += indicators.length;

            const meta = CAT_META[category] || CAT_META['unknown'];

            // Regrouper par indicator_id → garder la valeur la plus récente + liste historique
            const byId = {};
            indicators.forEach(ind => {
                const id = ind.indicator_id;
                if (!byId[id]) {
                    byId[id] = { latest: null, history: [] };
                }
                if (!byId[id].latest || ind.year > byId[id].latest.year) {
                    byId[id].latest = ind;
                }
                byId[id].history.push({ year: ind.year, value: ind.value });
            });

            // Trier l'historique
            Object.values(byId).forEach(d => {
                d.history.sort((a, b) => b.year - a.year);
            });

            const count = Object.keys(byId).length;
            const badgeClass = meta.badge ? `indicator-badge ${meta.badge}` : 'indicator-badge';

            html += `<details class="detail-cat-panel mb-3" open>
                <summary class="detail-cat-summary">
                    <span class="cat-icon">${meta.icon}</span>
                    <span class="cat-label font-semibold text-gray-700">${meta.label}</span>
                    <span class="${badgeClass} ml-2">${count} indicateur${count > 1 ? 's' : ''}</span>
                    <span class="cat-chevron ml-auto text-gray-400">▾</span>
                </summary>
                <div class="detail-cat-body">
                    <div class="detail-ind-grid">`;

            Object.values(byId).forEach(d => {
                const ind = d.latest;
                const name = escapeHtml(ind.indicator_name || ind.indicator || ind.indicator_id || '');
                const val = this.formatValue(ind.value);
                const unit = escapeHtml(ind.unit || '');
                const source = escapeHtml(ind.source || '');

                // Historique compact (max 4 années précédentes)
                const histItems = d.history.slice(1, 5)
                    .map(h => `<span class="hist-item">${h.year}: ${this.formatValue(h.value)}</span>`)
                    .join('');

                html += `<div class="detail-ind-card">
                    <div class="detail-ind-name">${name}</div>
                    <div class="detail-ind-value">${val}<span class="detail-ind-unit">${unit}</span></div>
                    <div class="detail-ind-meta">${ind.year} · <span class="source-badge">${source}</span></div>
                    ${histItems ? `<div class="detail-ind-history">${histItems}</div>` : ''}
                </div>`;
            });

            html += `    </div>
                </div>
            </details>`;
        });

        if (totalRows === 0) {
            html += '<p class="text-gray-400 text-center py-6">Aucun indicateur disponible — lancez une collecte</p>';
        }

        html += '</div>';
        container.innerHTML = html;
    }

    // =========================================================================
    // ONGLET 3 — COMPARAISON MULTI-PAYS
    // =========================================================================

    async loadComparison(indicatorId, countryCodes) {
        const canvas = document.getElementById('comparison-chart');
        const noData = document.getElementById('comparison-no-data');

        try {
            const codesStr = countryCodes.join(',');
            const data = await this.fetchData(
                `/demographic/api/indicator/${encodeURIComponent(indicatorId)}/comparison?countries=${codesStr}`
            );

            if (!data.success || !data.comparison || Object.keys(data.comparison).length === 0) {
                if (canvas) canvas.style.display = 'none';
                if (noData) {
                    noData.classList.remove('hidden');
                    const p = noData.querySelector('p');
                    if (p) p.textContent = _dt('demo.no_comparison_data', 'Aucune donnée de comparaison disponible — lancez une collecte');
                }
                return;
            }

            if (noData) noData.classList.add('hidden');
            if (canvas) canvas.style.display = '';
            this._renderComparisonChart(data, indicatorId);
        } catch (e) {
            console.error('[DEMO] loadComparison error:', e);
            this.showNotification('Erreur chargement comparaison', 'error');
        }
    }

    _renderComparisonChart(data, indicatorId) {
        const canvas = document.getElementById('comparison-chart');
        if (!canvas) return;

        const comparison = data.comparison || {};
        const countries = Object.keys(comparison);
        if (!countries.length) return;

        const COLORS = [
            '#f59e0b', '#3b82f6', '#10b981', '#ef4444', '#8b5cf6',
            '#06b6d4', '#f97316', '#84cc16', '#ec4899', '#14b8a6',
            '#6366f1', '#a78bfa', '#fb923c', '#4ade80', '#60a5fa'
        ];

        // Obtenir la valeur la plus récente par pays
        const labels = [];
        const values = [];
        countries.forEach(code => {
            const cd = comparison[code];
            labels.push(cd.name || code);
            if (cd.data && cd.data.length > 0) {
                const latest = cd.data.reduce((a, b) => a.year > b.year ? a : b);
                values.push(latest.value);
            } else {
                values.push(null);
            }
        });

        if (this.comparisonChart) {
            this.comparisonChart.destroy();
            this.comparisonChart = null;
        }

        this.comparisonChart = new Chart(canvas, {
            type: 'bar',
            data: {
                labels,
                datasets: [{
                    label: data.indicator_name || indicatorId,
                    data: values,
                    backgroundColor: COLORS.slice(0, countries.length).map(c => c + 'bb'),
                    borderColor: COLORS.slice(0, countries.length),
                    borderWidth: 2
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: true,
                plugins: {
                    legend: { display: false },
                    title: {
                        display: true,
                        text: data.indicator_name || indicatorId,
                        font: { size: 14 }
                    },
                    tooltip: {
                        callbacks: {
                            label: (ctx) => `${ctx.dataset.label}: ${this.formatValue(ctx.parsed.y)}`
                        }
                    }
                },
                scales: {
                    x: { grid: { color: 'rgba(0,0,0,0.05)' } },
                    y: {
                        grid: { color: 'rgba(0,0,0,0.05)' },
                        ticks: { callback: (v) => this.formatValue(v) }
                    }
                }
            }
        });
    }

    // =========================================================================
    // ONGLET 4 — CLASSEMENTS
    // =========================================================================

    async loadRankings(indicatorId, order = 'desc', limit = 20) {
        const container = document.getElementById('rankings-table');

        try {
            const url = `/demographic/api/rankings/${encodeURIComponent(indicatorId)}?order=${order}&limit=${limit}`;
            const data = await this.fetchData(url);

            if (!data.success || !data.rankings || data.rankings.length === 0) {
                if (container) container.innerHTML =
                    '<p class="text-gray-400 text-center py-10">Aucun classement disponible — lancez une collecte stratégique.</p>';
                return;
            }

            this._renderRankingTable(data.rankings, data.indicator_name || indicatorId);
        } catch (e) {
            console.error('[DEMO] loadRankings error:', e);
            this.showNotification('Erreur chargement classements', 'error');
        }
    }

    _renderRankingTable(rankings, indicatorName) {
        const container = document.getElementById('rankings-table');
        if (!container) return;

        const maxValue = Math.max(...rankings.map(r => Math.abs(r.value || 0)));

        let html = `<h3 class="text-base font-semibold text-gray-700 mb-4">${escapeHtml(indicatorName)}</h3>`;
        html += '<div class="space-y-2">';

        rankings.forEach(r => {
            const name = escapeHtml(r.country_name || r.country_code || '?');
            const code = escapeHtml(r.country_code || '');
            const value = this.formatValue(r.value);
            const rank = r.rank;
            const pct = maxValue > 0 ? Math.max(5, (Math.abs(r.value || 0) / maxValue) * 100) : 5;
            const medal = rank === 1 ? '🥇' : rank === 2 ? '🥈' : rank === 3 ? '🥉' : `${rank}.`;

            html += `<div class="ranking-row">
                <div class="flex justify-between items-center mb-1">
                    <div class="flex items-center gap-2">
                        <span class="ranking-medal text-base w-7">${medal}</span>
                        <span class="font-medium text-gray-800">${name}</span>
                        <span class="text-xs text-gray-400">${code}</span>
                    </div>
                    <span class="font-semibold text-amber-600 text-sm">${value}</span>
                </div>
                <div class="ranking-bar-bg">
                    <div class="ranking-bar" style="width:${pct.toFixed(1)}%"></div>
                </div>
            </div>`;
        });

        html += '</div>';
        container.innerHTML = html;
    }

    // =========================================================================
    // COLLECTE
    // =========================================================================

    async collectData(type) {
        const btnIdMap = {
            'strategic': 'btn-collect-strategic',
            'full': 'btn-collect-full',
            'bootstrap': 'btn-collect-bootstrap',
        };
        const btnId = btnIdMap[type] || 'btn-collect-full';
        const btn = document.getElementById(btnId);
        if (!btn) return;

        const originalHTML = btn.innerHTML;
        const loadingLabel = type === 'bootstrap' ? _dt('demo.loading', 'Chargement…') : _dt('demo.collecting', 'Collecte en cours…');
        btn.innerHTML = `<i class="fas fa-spinner fa-spin mr-1"></i>${loadingLabel}`;
        btn.disabled = true;

        try {
            const endpointMap = {
                'strategic': '/demographic/api/collect/strategic',
                'full': '/demographic/api/collect/quick',
                'bootstrap': '/demographic/api/collect/bootstrap',
            };
            const endpoint = endpointMap[type] || '/demographic/api/collect/quick';

            const resp = await fetch(endpoint, { method: 'GET' });
            const data = await resp.json();

            if (data.success) {
                this.showNotification(data.message || _dt('demo.collect_success', 'Collecte terminée avec succès !'), 'success');
                // Purger les caches et recharger
                this.worldMapCache = {};
                this.countryDataCache = {};
                setTimeout(async () => {
                    await this.loadStats();
                    await this.loadWorldMap();
                }, 1200);
            } else {
                throw new Error(data.error || 'Erreur inconnue');
            }
        } catch (e) {
            this.showNotification(`Erreur collecte : ${e.message}`, 'error');
        } finally {
            btn.innerHTML = originalHTML;
            btn.disabled = false;
        }
    }

    // =========================================================================
    // UTILITAIRES
    // =========================================================================

    formatValue(value) {
        if (value == null || value === '' || isNaN(Number(value))) return '—';
        const n = Number(value);
        if (Math.abs(n) >= 1e12) return (n / 1e12).toFixed(2) + 'T';
        if (Math.abs(n) >= 1e9)  return (n / 1e9).toFixed(2) + 'Mds';
        if (Math.abs(n) >= 1e6)  return (n / 1e6).toFixed(2) + 'M';
        if (Math.abs(n) >= 1e4)  return (n / 1e3).toFixed(0) + 'K';
        if (Math.abs(n) >= 1e3)  return (n / 1e3).toFixed(1) + 'K';
        return n.toLocaleString('fr-FR', { maximumFractionDigits: 2 });
    }

    async fetchData(url) {
        const resp = await fetch(url);
        if (!resp.ok) throw new Error(`HTTP ${resp.status} — ${url}`);
        return resp.json();
    }

    showNotification(message, type = 'info') {
        const el = document.getElementById('demo-notification');
        if (!el) return;
        el.className = `demo-notification demo-notif-${type}`;
        el.textContent = message;
        el.classList.remove('hidden');
        clearTimeout(this._notifTimeout);
        this._notifTimeout = setTimeout(() => el.classList.add('hidden'), 5000);
    }
}

// ============================================================================
// INITIALISATION
// ============================================================================

document.addEventListener('DOMContentLoaded', () => {
    window.demographicDashboard = new DemographicDashboard();
});
