/**
 * WorldMapManager - Gere la carte mondiale Leaflet
 */
class WorldMapManager {
    constructor(parent) {
        this.parent = parent;
        this.map = null;
        this.layers = {};
        this.markers = [];
        this.currentMaterial = null;
    }

    /**
     * Initialise la carte
     */
    initMap(containerId) {
        const container = document.getElementById(containerId);
        if (!container || typeof L === 'undefined') {
            console.warn('[WorldMapManager] Leaflet non disponible');
            return false;
        }

        this.map = L.map(containerId, {
            center: [30, 0],
            zoom: 2,
            minZoom: 1,
            maxZoom: 10,
            zoomControl: true
        });

        // Tile layer sombre PMTiles (theme Mission Control, non-interactif)
        var bp = this.map.createPane('basemapPane');
        bp.style.zIndex = 100; bp.style.pointerEvents = 'none';
        protomapsL.leafletLayer({
            url: '/static/data/basemap.pmtiles',
            flavor: 'dark',
            attribution: '&copy; <a href="https://protomaps.com">Protomaps</a>',
            pane: 'basemapPane',
        }).addTo(this.map);

        // Creer les couches
        this.layers.producers = L.layerGroup().addTo(this.map);
        this.layers.flows = L.layerGroup().addTo(this.map);

        console.log('[WorldMapManager] Carte initialisee');
        return true;
    }

    /**
     * Charge les donnees de production pour un materiau
     */
    async loadMaterialProducers(materialCode) {
        this.currentMaterial = materialCode;
        this.clearMarkers();

        // Donnees de production (a remplacer par appel API)
        const producersData = this.getProducersData(materialCode);

        producersData.forEach(producer => {
            this.addProducerMarker(producer);
        });
    }

    /**
     * Retourne les donnees des producteurs (statique pour l'instant)
     */
    getProducersData(materialCode) {
        const data = {
            NEODYMIUM: [
                { country: 'Chine', lat: 35.86, lng: 104.19, share: 0.70, risk: 'high' },
                { country: 'Myanmar', lat: 21.91, lng: 95.95, share: 0.10, risk: 'critical' },
                { country: 'Australie', lat: -25.27, lng: 133.77, share: 0.08, risk: 'low' }
            ],
            GALLIUM: [
                { country: 'Chine', lat: 35.86, lng: 104.19, share: 0.80, risk: 'high' },
                { country: 'Japon', lat: 36.20, lng: 138.25, share: 0.05, risk: 'low' },
                { country: 'Coree du Sud', lat: 35.90, lng: 127.76, share: 0.05, risk: 'low' }
            ],
            LITHIUM: [
                { country: 'Australie', lat: -25.27, lng: 133.77, share: 0.55, risk: 'low' },
                { country: 'Chili', lat: -35.67, lng: -71.54, share: 0.25, risk: 'low' },
                { country: 'Chine', lat: 35.86, lng: 104.19, share: 0.13, risk: 'moderate' }
            ],
            COBALT: [
                { country: 'RD Congo', lat: -4.03, lng: 21.75, share: 0.70, risk: 'critical' },
                { country: 'Russie', lat: 61.52, lng: 105.31, share: 0.05, risk: 'high' },
                { country: 'Australie', lat: -25.27, lng: 133.77, share: 0.04, risk: 'low' }
            ],
            SILICON: [
                { country: 'Chine', lat: 35.86, lng: 104.19, share: 0.67, risk: 'high' },
                { country: 'Russie', lat: 61.52, lng: 105.31, share: 0.06, risk: 'high' },
                { country: 'Bresil', lat: -14.23, lng: -51.92, share: 0.05, risk: 'moderate' }
            ],
            GERMANIUM: [
                { country: 'Chine', lat: 35.86, lng: 104.19, share: 0.60, risk: 'high' },
                { country: 'Russie', lat: 61.52, lng: 105.31, share: 0.05, risk: 'high' },
                { country: 'Etats-Unis', lat: 37.09, lng: -95.71, share: 0.03, risk: 'low' }
            ]
        };

        return data[materialCode] || [];
    }

    /**
     * Ajoute un marqueur de producteur
     */
    addProducerMarker(producer) {
        if (!this.map) return;

        const colors = {
            critical: '#ef4444',
            high: '#f97316',
            moderate: '#eab308',
            low: '#22c55e'
        };

        const radius = Math.max(8, Math.min(20, producer.share * 30));
        const color = colors[producer.risk] || colors.moderate;

        const marker = L.circleMarker([producer.lat, producer.lng], {
            radius: radius,
            fillColor: color,
            color: '#ffffff',
            weight: 2,
            opacity: 1,
            fillOpacity: 0.8
        });

        marker.bindPopup(this.createPopupContent(producer));
        marker.addTo(this.layers.producers);
        this.markers.push(marker);
    }

    /**
     * Cree le contenu du popup
     */
    createPopupContent(producer) {
        const riskLabels = {
            critical: 'Critique',
            high: 'Eleve',
            moderate: 'Modere',
            low: 'Faible'
        };

        const riskColors = {
            critical: '#ef4444',
            high: '#f97316',
            moderate: '#eab308',
            low: '#22c55e'
        };

        return `
            <div style="min-width: 150px; color: #1e293b;">
                <h4 style="margin: 0 0 8px 0; font-weight: 600;">${producer.country}</h4>
                <p style="margin: 4px 0;">
                    <strong>Part de production:</strong> ${(producer.share * 100).toFixed(0)}%
                </p>
                <p style="margin: 4px 0;">
                    <strong>Risque:</strong>
                    <span style="color: ${riskColors[producer.risk]}; font-weight: 600;">
                        ${riskLabels[producer.risk]}
                    </span>
                </p>
            </div>
        `;
    }

    /**
     * Efface tous les marqueurs
     */
    clearMarkers() {
        this.markers.forEach(marker => {
            marker.remove();
        });
        this.markers = [];

        if (this.layers.producers) {
            this.layers.producers.clearLayers();
        }
        if (this.layers.flows) {
            this.layers.flows.clearLayers();
        }
    }

    /**
     * Ajoute une fleche de flux entre deux points
     */
    addFlowArrow(from, to, volume) {
        if (!this.map) return;

        const polyline = L.polyline([from, to], {
            color: '#f59e0b',
            weight: Math.max(2, Math.min(6, volume / 10)),
            opacity: 0.7,
            dashArray: '10, 10'
        });

        polyline.addTo(this.layers.flows);
    }

    /**
     * Met en surbrillance un pays
     */
    highlightCountry(countryCode, color) {
        // TODO: Ajouter la couche GeoJSON pour les pays
    }

    /**
     * Centre la carte sur une region
     */
    focusOnRegion(region) {
        const centers = {
            EU27: { lat: 50, lng: 10, zoom: 4 },
            USA: { lat: 40, lng: -100, zoom: 4 },
            CHN: { lat: 35, lng: 105, zoom: 4 },
            WORLD: { lat: 20, lng: 0, zoom: 2 }
        };

        const center = centers[region] || centers.WORLD;
        if (this.map) {
            this.map.setView([center.lat, center.lng], center.zoom);
        }
    }

    /**
     * Rafraichit la carte
     */
    refresh() {
        if (this.map) {
            this.map.invalidateSize();
        }
    }

    /**
     * Callback mode change
     */
    onModeChange(mode) {
        // Mode expert: afficher plus de details
        // Mode debutant: simplifier l'affichage
    }

    /**
     * Nettoyage
     */
    destroy() {
        this.clearMarkers();
        if (this.map) {
            this.map.remove();
            this.map = null;
        }
    }
}

// Export global
window.WorldMapManager = WorldMapManager;
