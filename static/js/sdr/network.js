/**
 * Module de santé réseau SDR
 * Gère l'affichage et la surveillance de l'état du réseau SDR
 *
 * @module sdr/network
 * @version 1.0.0
 */

import { SDRModule } from './modules.js';
import { SDRUtils } from './utils.js';

/**
 * Module de santé réseau SDR
 */
export class NetworkHealthModule extends SDRModule {
    /**
     * Initialise le module de santé réseau
     * @param {SDRDashboard} dashboard - Instance du dashboard principal
     */
    constructor(dashboard) {
        super(dashboard);
        this.name = 'NetworkHealth';
        this.containerId = 'sdr-network-container';
        this.servers = [];
        this.networkSummary = null;
        this.map = null;
        this.mapMarkers = [];
    }

    /**
     * Initialise le module
     */
    async init() {
        await super.init();

        // Créer le conteneur
        this.createContainer();

        // Configurer les écouteurs d'événements
        this.setupEventListeners();

        // Initialiser la carte (si Leaflet est disponible)
        this.initializeMap();

        console.log('✅ Module NetworkHealth initialisé');
    }

    /**
     * Crée le conteneur pour la santé réseau
     */
    createContainer() {
        // Vérifier si le conteneur existe déjà
        let container = document.getElementById(this.containerId);
        if (!container) {
            container = document.createElement('div');
            container.id = this.containerId;
            container.className = 'sdr-network-module';

            // Insérer après la section réseau existante
            const networkSection = document.querySelector('.sdr-network-footer');
            if (networkSection) {
                networkSection.parentNode.insertBefore(container, networkSection.nextSibling);
            } else {
                this.dashboard.rootElement.appendChild(container);
            }
        }

        this.container = container;
    }

    /**
     * Configure les écouteurs d'événements
     */
    setupEventListeners() {
        // Écouteur pour les mises à jour d'état
        this.dashboard.modules.registerModule(this.name, this);

        // Écouteur pour le rafraîchissement réseau
        document.addEventListener('sdr:network:refresh', () => {
            this.refreshData();
        });

        // Écouteur pour le redimensionnement de la fenêtre
        window.addEventListener('resize', () => {
            this.handleResize();
        });
    }

    /**
     * Initialise la carte Leaflet (si disponible)
     */
    initializeMap() {
        // Vérifier si Leaflet est disponible
        if (typeof L === 'undefined') {
            console.log('⚠️ Leaflet non disponible, carte désactivée');
            return;
        }

        // Créer le conteneur de la carte
        const mapContainer = document.createElement('div');
        mapContainer.id = 'sdr-network-map';
        mapContainer.className = 'sdr-network-map';
        this.container.appendChild(mapContainer);

        // Initialiser la carte
        try {
            this.map = L.map(mapContainer).setView([20, 0], 2);

            // Basemap PMTiles (non-interactif)
            var bp = this.map.createPane('basemapPane');
            bp.style.zIndex = 100; bp.style.pointerEvents = 'none';
            protomapsL.leafletLayer({
                url: '/static/data/basemap.pmtiles',
                flavor: 'dark',
                attribution: '© OpenStreetMap | Protomaps',
                pane: 'basemapPane',
            }).addTo(this.map);

            console.log('🗺️ Carte réseau initialisée');
        } catch (error) {
            console.error('❌ Erreur initialisation carte:', error);
            this.map = null;
        }
    }

    /**
     * Met à jour l'affichage avec les données réseau
     */
    updateDisplay() {
        if (!this.container) return;

        // Générer le contenu HTML
        const contentHtml = `
            <div class="sdr-network-content">
                ${this.renderNetworkHeader()}
                <div class="sdr-network-grid">
                    <div class="network-summary-section">
                        ${this.renderNetworkSummary()}
                    </div>
                    <div class="network-servers-section">
                        ${this.renderServersList()}
                    </div>
                </div>
                ${this.renderMapContainer()}
            </div>
        `;

        this.container.innerHTML = contentHtml;

        // Mettre à jour la carte si disponible
        this.updateMap();

        // Ajouter les écouteurs d'événements
        this.addServerEventListeners();
    }

    /**
     * Génère l'en-tête réseau
     */
    renderNetworkHeader() {
        return `
            <div class="sdr-network-header">
                <h2>
                    <i class="fas fa-network-wired"></i>
                    Santé du Réseau SDR
                </h2>
                <div class="network-actions">
                    <button class="sdr-btn sdr-btn-secondary" id="refresh-network">
                        <i class="fas fa-sync"></i> Rafraîchir
                    </button>
                    <button class="sdr-btn sdr-btn-secondary" id="toggle-map">
                        <i class="fas fa-map"></i> Carte
                    </button>
                </div>
            </div>
        `;
    }

    /**
     * Génère le résumé réseau
     */
    renderNetworkSummary() {
        if (!this.networkSummary) {
            return `
                <div class="network-summary">
                    <div class="summary-loading">
                        <i class="fas fa-spinner fa-spin"></i>
                        <p>Chargement des données réseau...</p>
                    </div>
                </div>
            `;
        }

        const { online, offline, avg_latency, total_servers } = this.networkSummary;
        const availability = total_servers > 0 ? (online / total_servers * 100).toFixed(1) : 0;

        return `
            <div class="network-summary">
                <h3><i class="fas fa-chart-pie"></i> Résumé Réseau</h3>
                <div class="summary-metrics">
                    <div class="summary-metric metric-online">
                        <div class="metric-icon">
                            <i class="fas fa-server"></i>
                        </div>
                        <div class="metric-content">
                            <div class="metric-value">${online}</div>
                            <div class="metric-label">Serveurs en ligne</div>
                        </div>
                    </div>
                    <div class="summary-metric metric-offline">
                        <div class="metric-icon">
                            <i class="fas fa-server"></i>
                        </div>
                        <div class="metric-content">
                            <div class="metric-value">${offline}</div>
                            <div class="metric-label">Serveurs hors ligne</div>
                        </div>
                    </div>
                    <div class="summary-metric metric-availability">
                        <div class="metric-icon">
                            <i class="fas fa-percentage"></i>
                        </div>
                        <div class="metric-content">
                            <div class="metric-value">${availability}%</div>
                            <div class="metric-label">Disponibilité</div>
                        </div>
                    </div>
                    <div class="summary-metric metric-latency">
                        <div class="metric-icon">
                            <i class="fas fa-tachometer-alt"></i>
                        </div>
                        <div class="metric-content">
                            <div class="metric-value">${avg_latency ? avg_latency.toFixed(0) : 'N/A'} ms</div>
                            <div class="metric-label">Latence moyenne</div>
                        </div>
                    </div>
                </div>
            </div>
        `;
    }

    /**
     * Génère la liste des serveurs
     */
    renderServersList() {
        if (!this.servers.length) {
            return `
                <div class="network-servers">
                    <h3><i class="fas fa-server"></i> Serveurs SDR</h3>
                    <div class="no-servers">
                        <i class="fas fa-server"></i>
                        <p>Aucun serveur disponible</p>
                    </div>
                </div>
            `;
        }

        return `
            <div class="network-servers">
                <h3><i class="fas fa-server"></i> Serveurs SDR (${this.servers.length})</h3>
                <div class="servers-table-container">
                    <table class="servers-table">
                        <thead>
                            <tr>
                                <th>Nom</th>
                                <th>Localisation</th>
                                <th>Statut</th>
                                <th>Latence</th>
                                <th>Activité</th>
                                <th>Actions</th>
                            </tr>
                        </thead>
                        <tbody>
                            ${this.servers.map(server => this.renderServerRow(server)).join('')}
                        </tbody>
                    </table>
                </div>
            </div>
        `;
    }

    /**
     * Génère une ligne de tableau pour un serveur
     * @param {Object} server - Données du serveur
     */
    renderServerRow(server) {
        const statusClass = server.status === 'online' ? 'status-online' : 'status-offline';
        const activityClass = this.getActivityLevelClass(server.activity_level);
        const latency = server.latency ? `${server.latency} ms` : 'N/A';
        const configId = server.config_id || server.id;
        const deleteButton = configId ? `
            <button class="sdr-btn sdr-btn-danger sdr-btn-sm delete-server-btn"
                    data-server-id="${configId}"
                    title="Supprimer ce serveur de la configuration">
                <i class="fas fa-trash"></i>
            </button>
        ` : '';

        return `
            <tr class="server-row" data-server-id="${configId}">
                <td class="server-name">
                    <i class="fas fa-server"></i>
                    <span>${server.name || 'Serveur SDR'}</span>
                </td>
                <td class="server-location">
                    ${server.location || 'N/A'}
                    ${server.country ? `<span class="country-flag">${server.country}</span>` : ''}
                </td>
                <td class="server-status">
                    <span class="status-indicator ${statusClass}"></span>
                    <span class="status-text">${server.status === 'online' ? 'En ligne' : 'Hors ligne'}</span>
                </td>
                <td class="server-latency">${latency}</td>
                <td class="server-activity">
                    <span class="activity-level ${activityClass}">${server.activity_level || 'unknown'}</span>
                </td>
                <td class="server-actions">
                    ${deleteButton}
                </td>
            </tr>
        `;
    }

    /**
     * Génère le conteneur de la carte
     */
    renderMapContainer() {
        if (!this.map) {
            return `
                <div class="network-map-container">
                    <div class="map-unavailable">
                        <i class="fas fa-map"></i>
                        <p>Carte non disponible (Leaflet requis)</p>
                    </div>
                </div>
            `;
        }

        return `
            <div class="network-map-container">
                <div class="map-header">
                    <h3><i class="fas fa-globe"></i> Carte des Serveurs</h3>
                    <div class="map-legend">
                        <div class="legend-item">
                            <span class="legend-marker marker-online"></span>
                            <span>En ligne</span>
                        </div>
                        <div class="legend-item">
                            <span class="legend-marker marker-offline"></span>
                            <span>Hors ligne</span>
                        </div>
                        <div class="legend-item">
                            <span class="legend-marker marker-high-activity"></span>
                            <span>Activité élevée</span>
                        </div>
                    </div>
                </div>
                <div id="sdr-network-map" class="sdr-network-map"></div>
            </div>
        `;
    }

    /**
     * Met à jour la carte avec les serveurs
     */
    updateMap() {
        if (!this.map || !this.servers.length) return;

        // Supprimer les marqueurs existants
        this.mapMarkers.forEach(marker => marker.remove());
        this.mapMarkers = [];

        // Ajouter les marqueurs pour chaque serveur
        this.servers.forEach(server => {
            if (server.lat && server.lon) {
                const marker = this.createMapMarker(server);
                marker.addTo(this.map);
                this.mapMarkers.push(marker);
            }
        });

        // Ajuster la vue de la carte si des marqueurs existent
        if (this.mapMarkers.length > 0) {
            const group = new L.featureGroup(this.mapMarkers);
            this.map.fitBounds(group.getBounds().pad(0.1));
        }
    }

    /**
     * Crée un marqueur de carte pour un serveur
     * @param {Object} server - Données du serveur
     * @returns {L.Marker} Marqueur Leaflet
     */
    createMapMarker(server) {
        // Déterminer la couleur du marqueur
        let markerColor = 'gray';
        if (server.status === 'online') {
            markerColor = server.activity_level === 'high' ? 'red' : 'green';
        }

        // Créer l'icône
        const icon = L.divIcon({
            className: `server-marker marker-${server.status} activity-${server.activity_level}`,
            html: `<div class="marker-inner" style="background-color: ${markerColor}"></div>`,
            iconSize: [20, 20],
            iconAnchor: [10, 10]
        });

        // Créer le marqueur
        const marker = L.marker([server.lat, server.lon], { icon });

        // Ajouter un popup d'information
        const popupContent = `
            <div class="server-popup">
                <h4>${server.name || 'Serveur SDR'}</h4>
                <div class="popup-details">
                    <p><strong>Statut:</strong> ${server.status === 'online' ? 'En ligne' : 'Hors ligne'}</p>
                    <p><strong>Localisation:</strong> ${server.location || 'N/A'}</p>
                    <p><strong>Latence:</strong> ${server.latency ? server.latency + ' ms' : 'N/A'}</p>
                    <p><strong>Activité:</strong> ${server.activity_level || 'unknown'}</p>
                </div>
            </div>
        `;

        marker.bindPopup(popupContent);

        return marker;
    }

    /**
     * Détermine la classe CSS pour un niveau d'activité
     * @param {string} activityLevel - Niveau d'activité
     * @returns {string} Classe CSS
     */
    getActivityLevelClass(activityLevel) {
        const levels = {
            'low': 'activity-level-low',
            'medium': 'activity-level-medium',
            'high': 'activity-level-high',
            'critical': 'activity-level-critical',
            'unknown': 'activity-level-unknown'
        };

        return levels[activityLevel?.toLowerCase()] || 'activity-level-unknown';
    }

    /**
     * Ajoute les écouteurs d'événements pour les serveurs
     */
    addServerEventListeners() {
        // Bouton de rafraîchissement
        const refreshBtn = document.getElementById('refresh-network');
        if (refreshBtn) {
            refreshBtn.addEventListener('click', () => {
                this.refreshData();
            });
        }

        // Bouton d'affichage de la carte
        const toggleMapBtn = document.getElementById('toggle-map');
        if (toggleMapBtn) {
            toggleMapBtn.addEventListener('click', () => {
                this.toggleMap();
            });
        }

        // Clic sur les lignes de serveurs
        document.querySelectorAll('.server-row').forEach(row => {
            row.addEventListener('click', (e) => {
                const serverId = row.dataset.serverId;
                this.showServerDetails(serverId);
            });
        });

        // Boutons de suppression
        document.querySelectorAll('.delete-server-btn').forEach(btn => {
            btn.addEventListener('click', (e) => {
                e.stopPropagation(); // Empêche le déclenchement du clic sur la ligne
                const serverId = btn.dataset.serverId;
                this.deleteServer(serverId);
            });
        });
    }

    /**
     * Supprime un serveur de la configuration
     * @param {string} serverId - ID du serveur à supprimer
     */
    async deleteServer(serverId) {
        if (!confirm('Êtes-vous sûr de vouloir supprimer ce serveur de la configuration ?')) {
            return;
        }

        try {
            const response = await this.dashboard.fetchData(`/servers/${serverId}`, {
                method: 'DELETE'
            });

            if (response.success) {
                alert('Serveur supprimé avec succès');
                // Rafraîchir la liste des serveurs
                this.refreshData();
            } else {
                alert(`Erreur lors de la suppression: ${response.error}`);
            }
        } catch (error) {
            console.error('❌ Erreur suppression serveur:', error);
            alert('Erreur lors de la suppression du serveur');
        }
    }

    /**
     * Rafraîchit les données réseau
     */
    async refreshData() {
        try {
            const response = await this.dashboard.fetchData('/network/health');
            this.networkSummary = response.data?.summary || null;
            this.servers = response.data?.servers || [];

            // Mettre à jour l'affichage
            this.updateDisplay();

            console.log(`🌐 Données réseau rafraîchies: ${this.servers.length} serveurs`);
        } catch (error) {
            console.error('❌ Erreur rafraîchissement réseau:', error);
        }
    }

    /**
     * Bascule l'affichage de la carte
     */
    toggleMap() {
        const mapContainer = document.querySelector('.network-map-container');
        if (mapContainer) {
            mapContainer.classList.toggle('visible');
        }
    }

    /**
     * Affiche les détails d'un serveur
     * @param {string} serverId - ID du serveur
     */
    showServerDetails(serverId) {
        const server = this.servers.find(s => s.id === serverId);
        if (!server) return;

        // Créer une modale avec les détails du serveur
        const modalHtml = `
            <div class="server-details-modal">
                <div class="modal-header">
                    <h3>
                        <i class="fas fa-server"></i>
                        ${server.name || 'Serveur SDR'}
                    </h3>
                    <button class="modal-close">&times;</button>
                </div>
                <div class="modal-body">
                    <div class="server-info-grid">
                        <div class="info-item">
                            <label>Statut:</label>
                            <span class="status-indicator ${server.status === 'online' ? 'online' : 'offline'}"></span>
                            <span>${server.status === 'online' ? 'En ligne' : 'Hors ligne'}</span>
                        </div>
                        <div class="info-item">
                            <label>Localisation:</label>
                            <span>${server.location || 'N/A'}</span>
                        </div>
                        <div class="info-item">
                            <label>Pays:</label>
                            <span>${server.country || 'N/A'}</span>
                        </div>
                        <div class="info-item">
                            <label>Latence:</label>
                            <span>${server.latency ? server.latency + ' ms' : 'N/A'}</span>
                        </div>
                        <div class="info-item">
                            <label>Activité:</label>
                            <span class="activity-level ${this.getActivityLevelClass(server.activity_level)}">
                                ${server.activity_level || 'unknown'}
                            </span>
                        </div>
                        <div class="info-item">
                            <label>Dernière mise à jour:</label>
                            <span>${server.last_update ? SDRUtils.formatDateTime(server.last_update) : 'N/A'}</span>
                        </div>
                    </div>
                    ${server.description ? `
                        <div class="server-description">
                            <label>Description:</label>
                            <p>${server.description}</p>
                        </div>
                    ` : ''}
                </div>
            </div>
        `;

        // Afficher la modale
        SDRUtils.showNotification('Détails du serveur affichés', 'info');
    }

    /**
     * Gère le redimensionnement de la fenêtre
     */
    handleResize() {
        if (this.map) {
            setTimeout(() => {
                this.map.invalidateSize();
            }, 100);
        }
    }

    /**
     * Méthode appelée lors de la mise à jour de l'état
     * @param {Object} state - Nouvel état du dashboard
     */
    onStateUpdate(state) {
        if (state.network) {
            this.networkSummary = state.network.summary || null;
            this.servers = state.network.servers || [];
            this.updateDisplay();
        }
    }

    /**
     * Nettoie le module
     */
    destroy() {
        if (this.map) {
            this.map.remove();
            this.map = null;
        }
        if (this.container) {
            this.container.remove();
        }
        super.destroy();
    }
}