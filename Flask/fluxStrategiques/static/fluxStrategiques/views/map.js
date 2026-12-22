// Vue Carte - Carte mondiale des producteurs de materiaux strategiques

import * as api from '../api.js';

// Couleurs du theme
const COLORS = {
    text: '#e2e8f0',
    textMuted: '#94a3b8',
    textDark: '#64748b',
    bgCard: '#1e293b',
    border: '#334155',
    borderLight: '#475569',
    red: '#ef4444',
    orange: '#f97316',
    yellow: '#eab308',
    green: '#22c55e',
    amber: '#f59e0b',
    blue: '#3b82f6'
};

// Coordonnees des pays producteurs (lat, lng)
// Tous les codes ISO utilises dans RARE_EARTHS_CATALOG + SEMICONDUCTORS_CATALOG
const COUNTRY_COORDS = {
    CN: { name: 'Chine', lat: 35.86, lng: 104.20 },
    US: { name: 'Etats-Unis', lat: 37.09, lng: -95.71 },
    MM: { name: 'Myanmar', lat: 19.76, lng: 96.08 },
    AU: { name: 'Australie', lat: -25.27, lng: 133.78 },
    BR: { name: 'Bresil', lat: -14.24, lng: -51.93 },
    NO: { name: 'Norvege', lat: 60.47, lng: 8.47 },
    DE: { name: 'Allemagne', lat: 51.17, lng: 10.45 },
    KZ: { name: 'Kazakhstan', lat: 48.02, lng: 66.92 },
    UA: { name: 'Ukraine', lat: 48.38, lng: 31.17 },
    BE: { name: 'Belgique', lat: 50.50, lng: 4.47 },
    RU: { name: 'Russie', lat: 61.52, lng: 105.32 },
    KR: { name: 'Coree du Sud', lat: 35.91, lng: 127.77 },
    JP: { name: 'Japon', lat: 36.20, lng: 138.25 },
    CA: { name: 'Canada', lat: 56.13, lng: -106.35 },
    MA: { name: 'Maroc', lat: 31.79, lng: -7.09 }
};

// Donnees des materiaux avec leurs producteurs — identiques a RARE_EARTHS_CATALOG + SEMICONDUCTORS_CATALOG
const MATERIALS_MAP_DATA = {
    NEODYMIUM:    { name: 'Neodymium',    producers: ['CN', 'US', 'MM'],       category: 'rare_earth',    color: '#ef4444' },
    DYSPROSIUM:   { name: 'Dysprosium',   producers: ['CN', 'MM'],             category: 'rare_earth',    color: '#f87171' },
    TERBIUM:      { name: 'Terbium',      producers: ['CN'],                   category: 'rare_earth',    color: '#fb923c' },
    EUROPIUM:     { name: 'Europium',     producers: ['CN', 'US'],             category: 'rare_earth',    color: '#fbbf24' },
    LANTHANUM:    { name: 'Lanthanum',    producers: ['CN', 'US', 'AU'],       category: 'rare_earth',    color: '#f59e0b' },
    CERIUM:       { name: 'Cerium',       producers: ['CN', 'US', 'BR'],       category: 'rare_earth',    color: '#d97706' },
    PRASEODYMIUM: { name: 'Praseodymium', producers: ['CN', 'US'],             category: 'rare_earth',    color: '#ea580c' },
    SILICON:      { name: 'Silicon',      producers: ['CN', 'NO', 'BR', 'US'], category: 'semiconductor', color: '#3b82f6' },
    GALLIUM:      { name: 'Gallium',      producers: ['CN', 'DE', 'KZ', 'UA'], category: 'semiconductor', color: '#6366f1' },
    GERMANIUM:    { name: 'Germanium',    producers: ['CN', 'BE', 'RU'],       category: 'semiconductor', color: '#8b5cf6' },
    INDIUM:       { name: 'Indium',       producers: ['CN', 'KR', 'JP', 'CA'], category: 'semiconductor', color: '#a78bfa' },
    ARSENIC:      { name: 'Arsenic',      producers: ['CN', 'MA', 'RU'],       category: 'semiconductor', color: '#7c3aed' },
    SELENIUM:     { name: 'Selenium',     producers: ['JP', 'DE', 'BE', 'CN'], category: 'semiconductor', color: '#2563eb' },
    TELLURIUM:    { name: 'Tellurium',    producers: ['CN', 'JP', 'US', 'BE'], category: 'semiconductor', color: '#1d4ed8' }
};

let mapInstance = null;
let markersGroup = null;

/**
 * Rendu de la vue Carte
 */
export async function render(params, appState) {
    const region = appState.region || 'EU27';
    const materialCode = params.materialCode || null;

    const container = document.createElement('div');

    // En-tete
    container.appendChild(renderHeader(materialCode, region));

    // Conteneur carte + legende
    const mapRow = document.createElement('div');
    mapRow.style.cssText = 'display:grid;grid-template-columns:1fr 280px;gap:1rem;margin-top:1rem;';

    // Carte Leaflet
    const mapContainer = document.createElement('div');
    mapContainer.id = 'flux-map-container';
    mapContainer.style.cssText = 'height:550px;border-radius:12px;border:1px solid #334155;overflow:hidden;background:#0f172a;';
    mapRow.appendChild(mapContainer);

    // Panneau lateral
    mapRow.appendChild(renderSidePanel(materialCode));

    container.appendChild(mapRow);

    // Stats sous la carte
    container.appendChild(renderMapStats());

    // Initialiser la carte apres insertion dans le DOM
    // Le conteneur doit etre dans le DOM et dimensionne avant de creer la carte
    const waitForSize = () => {
        if (mapContainer.offsetWidth > 0 && mapContainer.offsetHeight > 0) {
            initMap(mapContainer, materialCode);
        } else {
            requestAnimationFrame(waitForSize);
        }
    };
    requestAnimationFrame(waitForSize);

    return container;
}

/**
 * En-tete de la vue carte
 */
function renderHeader(materialCode, region) {
    const element = document.createElement('div');
    element.style.cssText = 'margin-bottom:0;';

    const title = materialCode
        ? `Carte des producteurs - ${materialCode}`
        : 'Carte mondiale des producteurs';

    element.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:flex-start;flex-wrap:wrap;gap:1rem;">
            <div>
                <h1 style="color:#e2e8f0;font-size:1.5rem;font-weight:700;margin:0;">${title}</h1>
                <p style="color:#94a3b8;font-size:0.875rem;margin:0.25rem 0 0 0;">
                    Localisation geographique des principaux producteurs de materiaux strategiques
                </p>
            </div>
            <div style="display:flex;align-items:center;gap:0.5rem;">
                <span style="color:#94a3b8;font-size:0.8rem;">Region:</span>
                <span style="color:#f59e0b;font-weight:600;font-size:0.9rem;">${region}</span>
            </div>
        </div>
    `;

    return element;
}

/**
 * Panneau lateral avec legende et filtres
 */
function renderSidePanel(materialCode) {
    const panel = document.createElement('div');
    panel.style.cssText = `
        background:linear-gradient(135deg,#1e293b 0%,rgba(30,41,59,0.8) 100%);
        border:1px solid #334155;
        border-radius:12px;
        padding:1rem;
        overflow-y:auto;
        max-height:550px;
    `.replace(/\n/g, '');

    // Legende materiaux
    const rareEarths = Object.entries(MATERIALS_MAP_DATA).filter(([,v]) => v.category === 'rare_earth');
    const semiconductors = Object.entries(MATERIALS_MAP_DATA).filter(([,v]) => v.category === 'semiconductor');

    const itemStyle = (color, active) => `
        display:flex;
        align-items:center;
        gap:0.5rem;
        padding:0.35rem 0.5rem;
        border-radius:6px;
        cursor:pointer;
        background:${active ? color + '15' : 'transparent'};
        border:1px solid ${active ? color + '40' : 'transparent'};
        transition:all 0.2s;
    `.replace(/\n/g, '');

    const dotStyle = (color) => `width:10px;height:10px;border-radius:50%;background:${color};flex-shrink:0;`;

    const renderMaterialItem = ([code, data]) => {
        const active = !materialCode || materialCode === code;
        return `
            <div class="map-material-toggle" data-code="${code}" style="${itemStyle(data.color, active)}">
                <div style="${dotStyle(data.color)}"></div>
                <span style="color:${active ? '#e2e8f0' : '#64748b'};font-size:0.8rem;font-weight:${active ? '500' : '400'};">${data.name}</span>
                <span style="color:#475569;font-size:0.65rem;margin-left:auto;">${data.producers.length}</span>
            </div>
        `;
    };

    panel.innerHTML = `
        <div style="margin-bottom:1rem;">
            <h3 style="color:#e2e8f0;font-size:0.85rem;font-weight:600;margin:0 0 0.5rem 0;">Filtres</h3>
            <div style="display:flex;gap:0.4rem;margin-bottom:0.75rem;">
                <button class="map-filter-btn" data-filter="all" style="
                    background:#f59e0b;color:white;border:none;border-radius:6px;
                    padding:0.3rem 0.6rem;font-size:0.75rem;font-weight:600;cursor:pointer;">Tous</button>
                <button class="map-filter-btn" data-filter="rare_earth" style="
                    background:transparent;color:#94a3b8;border:1px solid #475569;border-radius:6px;
                    padding:0.3rem 0.6rem;font-size:0.75rem;cursor:pointer;">Terres Rares</button>
                <button class="map-filter-btn" data-filter="semiconductor" style="
                    background:transparent;color:#94a3b8;border:1px solid #475569;border-radius:6px;
                    padding:0.3rem 0.6rem;font-size:0.75rem;cursor:pointer;">Semi-cond.</button>
            </div>
        </div>

        <div style="margin-bottom:0.75rem;">
            <p style="color:#64748b;font-size:0.7rem;text-transform:uppercase;letter-spacing:0.05em;margin:0 0 0.4rem 0;">Terres Rares</p>
            <div style="display:flex;flex-direction:column;gap:0.2rem;">
                ${rareEarths.map(renderMaterialItem).join('')}
            </div>
        </div>

        <div>
            <p style="color:#64748b;font-size:0.7rem;text-transform:uppercase;letter-spacing:0.05em;margin:0 0 0.4rem 0;">Semi-conducteurs</p>
            <div style="display:flex;flex-direction:column;gap:0.2rem;">
                ${semiconductors.map(renderMaterialItem).join('')}
            </div>
        </div>

        <div style="margin-top:1rem;padding-top:0.75rem;border-top:1px solid #334155;">
            <p style="color:#64748b;font-size:0.7rem;text-transform:uppercase;letter-spacing:0.05em;margin:0 0 0.4rem 0;">Legende</p>
            <div style="display:flex;flex-direction:column;gap:0.3rem;">
                <div style="display:flex;align-items:center;gap:0.5rem;">
                    <div style="width:20px;height:20px;border-radius:50%;background:rgba(239,68,68,0.3);border:2px solid #ef4444;"></div>
                    <span style="color:#94a3b8;font-size:0.75rem;">Grand cercle = plus de materiaux produits</span>
                </div>
                <div style="display:flex;align-items:center;gap:0.5rem;">
                    <div style="width:12px;height:12px;border-radius:50%;background:#f59e0b;"></div>
                    <span style="color:#94a3b8;font-size:0.75rem;">Point = pays producteur</span>
                </div>
            </div>
        </div>
    `;

    return panel;
}

/**
 * Statistiques sous la carte
 */
function renderMapStats() {
    // Calculer les stats de concentration
    const countryMaterials = {};
    for (const [code, data] of Object.entries(MATERIALS_MAP_DATA)) {
        for (const country of data.producers) {
            if (!countryMaterials[country]) countryMaterials[country] = [];
            countryMaterials[country].push(code);
        }
    }

    const sorted = Object.entries(countryMaterials).sort((a, b) => b[1].length - a[1].length);
    const top5 = sorted.slice(0, 5);

    const element = document.createElement('div');
    element.style.cssText = 'margin-top:1.5rem;';

    const title = document.createElement('h2');
    title.style.cssText = 'color:#e2e8f0;font-size:1.1rem;font-weight:600;margin:0 0 1rem 0;';
    title.textContent = 'Concentration des producteurs';
    element.appendChild(title);

    const grid = document.createElement('div');
    grid.style.cssText = 'display:grid;grid-template-columns:repeat(5,1fr);gap:1rem;';

    for (const [countryCode, materials] of top5) {
        const country = COUNTRY_COORDS[countryCode];
        if (!country) continue;

        const pct = Math.round(materials.length / 14 * 100);
        const color = pct >= 80 ? COLORS.red : pct >= 50 ? COLORS.orange : pct >= 30 ? COLORS.yellow : COLORS.green;

        const card = document.createElement('div');
        card.style.cssText = `
            background:linear-gradient(135deg,#1e293b 0%,rgba(30,41,59,0.8) 100%);
            border:1px solid #475569;
            border-top:3px solid ${color};
            border-radius:12px;
            padding:1.25rem;
            text-align:center;
        `.replace(/\n/g, '');

        card.innerHTML = `
            <h3 style="color:#e2e8f0;font-size:0.9rem;font-weight:600;margin:0 0 0.5rem 0;">${country.name}</h3>
            <div style="color:${color};font-size:2rem;font-weight:700;line-height:1;margin:0 0 0.25rem 0;">
                ${materials.length}
            </div>
            <p style="color:#94a3b8;font-size:0.75rem;margin:0 0 0.5rem 0;">materiaux (${pct}%)</p>
            <div style="width:100%;height:6px;border-radius:3px;background:#0f172a;">
                <div style="height:6px;border-radius:3px;width:${pct}%;background:${color};"></div>
            </div>
        `;

        grid.appendChild(card);
    }

    element.appendChild(grid);
    return element;
}

/**
 * Initialise la carte Leaflet
 */
async function initMap(container, materialCode) {
    // Charger Leaflet dynamiquement s'il n'est pas disponible
    if (typeof L === 'undefined') {
        try {
            // CSS Leaflet
            if (!document.querySelector('link[href*="leaflet"]')) {
                const link = document.createElement('link');
                link.rel = 'stylesheet';
                link.href = 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.css';
                document.head.appendChild(link);
            }
            // JS Leaflet
            await new Promise((resolve, reject) => {
                const script = document.createElement('script');
                script.src = 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.js';
                script.onload = resolve;
                script.onerror = reject;
                document.head.appendChild(script);
            });
        } catch (e) {
            container.innerHTML = `
                <div style="display:flex;align-items:center;justify-content:center;height:100%;color:#94a3b8;">
                    <div style="text-align:center;">
                        <p style="font-size:1.1rem;margin:0 0 0.5rem 0;">Leaflet non disponible</p>
                        <p style="font-size:0.85rem;color:#64748b;">Impossible de charger la bibliotheque de cartographie.</p>
                    </div>
                </div>
            `;
            return;
        }
    }

    // S'assurer que le conteneur a une taille reelle
    container.style.width = '100%';
    container.style.height = '550px';

    // Creer la carte — NE PAS passer center/zoom dans les options
    // car le conteneur peut ne pas avoir sa taille finale
    mapInstance = L.map(container, {
        minZoom: 2,
        maxZoom: 8,
        zoomControl: true,
        attributionControl: false
    });

    // Exposer pour debug
    window._fluxMap = mapInstance;

    // Fond de carte sombre PMTiles (non-interactif)
    var bp = mapInstance.createPane('basemapPane');
    bp.style.zIndex = 100; bp.style.pointerEvents = 'none';
    protomapsL.leafletLayer({
        url: '/static/data/basemap.pmtiles',
        flavor: 'dark',
        pane: 'basemapPane',
    }).addTo(mapInstance);

    // Attribution discrete
    L.control.attribution({ position: 'bottomright', prefix: false })
        .addAttribution('&copy; OpenStreetMap | Protomaps')
        .addTo(mapInstance);

    // Ajouter les marqueurs
    markersGroup = L.layerGroup().addTo(mapInstance);
    addProducerMarkers(materialCode);

    // Brancher les evenements du panneau lateral
    setupMapEvents(materialCode);

    // Centrer la carte APRES tout le setup, avec invalidateSize
    mapInstance.invalidateSize();
    mapInstance.setView([25, 40], 2, { animate: false });
}

/**
 * Ajoute les marqueurs de producteurs sur la carte
 */
function addProducerMarkers(filterMaterial, filterCategory) {
    if (!markersGroup) return;
    markersGroup.clearLayers();

    // Compter le nombre de materiaux par pays pour dimensionner les cercles
    const countryData = {};

    for (const [code, data] of Object.entries(MATERIALS_MAP_DATA)) {
        // Filtre par materiau
        if (filterMaterial && filterMaterial !== code) continue;
        // Filtre par categorie
        if (filterCategory && filterCategory !== 'all' && data.category !== filterCategory) continue;

        for (const country of data.producers) {
            if (!countryData[country]) {
                countryData[country] = { materials: [], colors: [] };
            }
            countryData[country].materials.push({ code, name: data.name, color: data.color });
            countryData[country].colors.push(data.color);
        }
    }

    // Creer les marqueurs
    for (const [countryCode, data] of Object.entries(countryData)) {
        const coords = COUNTRY_COORDS[countryCode];
        if (!coords) continue;

        const count = data.materials.length;
        const radius = Math.max(8, Math.min(count * 5, 30));
        const primaryColor = data.colors[0];

        // Cercle proportionnel
        const circle = L.circleMarker([coords.lat, coords.lng], {
            radius: radius,
            fillColor: primaryColor,
            fillOpacity: 0.7,
            color: '#ffffff',
            weight: 2,
            opacity: 0.9
        });

        // Popup
        const popup = document.createElement('div');
        popup.style.cssText = 'min-width:180px;font-family:system-ui;';

        const popupTitle = document.createElement('strong');
        popupTitle.style.cssText = 'font-size:14px;color:#1e293b;display:block;margin-bottom:6px;';
        popupTitle.textContent = `${coords.name} (${countryCode})`;
        popup.appendChild(popupTitle);

        const materialsList = document.createElement('div');
        materialsList.style.cssText = 'font-size:12px;';
        for (const mat of data.materials) {
            const line = document.createElement('div');
            line.style.cssText = 'display:flex;align-items:center;gap:6px;margin:3px 0;';
            line.innerHTML = `<span style="width:8px;height:8px;border-radius:50%;background:${mat.color};display:inline-block;"></span>`;
            const text = document.createElement('span');
            text.textContent = mat.name;
            line.appendChild(text);
            materialsList.appendChild(line);
        }
        popup.appendChild(materialsList);

        const countText = document.createElement('div');
        countText.style.cssText = 'margin-top:6px;font-size:11px;color:#64748b;border-top:1px solid #e2e8f0;padding-top:4px;';
        countText.textContent = `${count} materiau${count > 1 ? 'x' : ''} strategique${count > 1 ? 's' : ''}`;
        popup.appendChild(countText);

        circle.bindPopup(popup);
        markersGroup.addLayer(circle);
    }
}

/**
 * Branche les evenements de filtre/toggle dans le panneau lateral
 */
function setupMapEvents(initialMaterial) {
    setTimeout(() => {
        // Filtres par categorie
        document.querySelectorAll('.map-filter-btn').forEach(btn => {
            btn.addEventListener('click', function() {
                // Style actif
                document.querySelectorAll('.map-filter-btn').forEach(b => {
                    b.style.background = 'transparent';
                    b.style.color = '#94a3b8';
                    b.style.border = '1px solid #475569';
                });
                this.style.background = '#f59e0b';
                this.style.color = 'white';
                this.style.border = 'none';

                const filter = this.dataset.filter;
                addProducerMarkers(null, filter);

                // Mettre a jour les items
                document.querySelectorAll('.map-material-toggle').forEach(item => {
                    const code = item.dataset.code;
                    const data = MATERIALS_MAP_DATA[code];
                    const visible = filter === 'all' || data.category === filter;
                    item.style.opacity = visible ? '1' : '0.3';
                });
            });
        });

        // Toggle par materiau individuel
        document.querySelectorAll('.map-material-toggle').forEach(item => {
            item.addEventListener('click', function() {
                const code = this.dataset.code;
                const data = MATERIALS_MAP_DATA[code];

                // Desactiver les filtres categorie
                document.querySelectorAll('.map-filter-btn').forEach(b => {
                    b.style.background = 'transparent';
                    b.style.color = '#94a3b8';
                    b.style.border = '1px solid #475569';
                });

                // Toggle : si deja actif seul, montrer tout
                const allItems = document.querySelectorAll('.map-material-toggle');
                const othersInactive = Array.from(allItems).filter(i => i !== this).every(i => i.style.opacity === '0.3');

                if (othersInactive) {
                    // Tout remonter
                    allItems.forEach(i => i.style.opacity = '1');
                    addProducerMarkers(null, 'all');
                    // Reactiver bouton "Tous"
                    const allBtn = document.querySelector('.map-filter-btn[data-filter="all"]');
                    if (allBtn) {
                        allBtn.style.background = '#f59e0b';
                        allBtn.style.color = 'white';
                        allBtn.style.border = 'none';
                    }
                } else {
                    // Focus sur ce materiau
                    allItems.forEach(i => {
                        i.style.opacity = i.dataset.code === code ? '1' : '0.3';
                    });
                    addProducerMarkers(code);

                    // Zoomer sur les producteurs
                    if (data && mapInstance) {
                        const bounds = [];
                        for (const p of data.producers) {
                            const c = COUNTRY_COORDS[p];
                            if (c) bounds.push([c.lat, c.lng]);
                        }
                        if (bounds.length > 0) {
                            mapInstance.fitBounds(bounds, { padding: [60, 60], maxZoom: 5 });
                        }
                    }
                }
            });
        });
    }, 200);
}

export default { render };
