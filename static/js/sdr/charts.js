/**
 * Module de graphiques SDR
 * Gère la création et la mise à jour des visualisations Chart.js
 *
 * @module sdr/charts
 * @version 1.0.0
 */

import { VisualizationModule } from './modules.js';
import { SDRUtils } from './utils.js';

/**
 * Module de graphiques SDR
 */
export class SDRChartsModule extends VisualizationModule {
    /**
     * Initialise le module de graphiques
     * @param {SDRDashboard} dashboard - Instance du dashboard principal
     */
    constructor(dashboard) {
        super(dashboard);
        this.name = 'Charts';
        this.containerId = 'sdr-charts-container';
        this.charts = new Map();
        this.chartData = {};
        this.chartConfigs = {};
    }

    /**
     * Initialise le module
     */
    async init() {
        await super.init();

        // Vérifier que Chart.js est disponible
        if (typeof Chart === 'undefined') {
            console.error('❌ Chart.js non disponible');
            return;
        }

        // Configurer le thème Chart.js
        this.configureChartTheme();

        // Créer le conteneur
        this.createContainer();

        // Initialiser les graphiques
        this.initializeCharts();

        console.log('✅ Module Charts initialisé');
    }

    /**
     * Configure le thème global Chart.js
     */
    configureChartTheme() {
        // Configuration globale de Chart.js
        Chart.defaults.font.family = "'Segoe UI', system-ui, sans-serif";
        Chart.defaults.color = '#e0e0e0';
        Chart.defaults.plugins.tooltip.backgroundColor = 'rgba(15, 23, 42, 0.95)';
        Chart.defaults.plugins.tooltip.titleColor = '#f59e0b';
        Chart.defaults.plugins.tooltip.bodyColor = '#cbd5e1';
        Chart.defaults.plugins.tooltip.borderColor = '#3d5afe';
        Chart.defaults.plugins.tooltip.borderWidth = 1;
        Chart.defaults.plugins.legend.labels.color = '#e0e0e0';

        // Thème SDR spécifique
        this.sdrChartTheme = {
            backgroundColor: 'rgba(30, 41, 59, 0.7)',
            borderColor: '#3d5afe',
            pointBackgroundColor: '#f59e0b',
            pointBorderColor: '#ffffff',
            pointRadius: 4,
            pointHoverRadius: 6,
            tension: 0.1
        };

        console.log('🎨 Thème Chart.js configuré');
    }

    /**
     * Crée le conteneur pour les graphiques
     */
    createContainer() {
        // Vérifier si le conteneur existe déjà
        let container = document.getElementById(this.containerId);
        if (!container) {
            container = document.createElement('div');
            container.id = this.containerId;
            container.className = 'sdr-charts-module';

            // Insérer après les sections principales
            const lastSection = document.querySelector('.sdr-grid');
            if (lastSection) {
                lastSection.parentNode.insertBefore(container, lastSection.nextSibling);
            } else {
                this.dashboard.rootElement.appendChild(container);
            }
        }

        this.container = container;
    }

    /**
     * Initialise tous les graphiques
     */
    initializeCharts() {
        // Configuration des graphiques
        this.chartConfigs = {
            'timeline': {
                title: 'Évolution Temporelle',
                icon: 'fas fa-chart-line',
                type: 'line',
                endpoint: '/timeline?hours=24',
                updateInterval: 60000,
                containerId: 'chart-timeline'
            },
            'zone-distribution': {
                title: 'Distribution par Zone',
                icon: 'fas fa-chart-pie',
                type: 'doughnut',
                endpoint: '/charts/zone-distribution',
                updateInterval: 120000,
                containerId: 'chart-zone-distribution'
            },
            'status-distribution': {
                title: 'Distribution des Statuts',
                icon: 'fas fa-chart-pie',
                type: 'pie',
                endpoint: '/charts/status-distribution',
                updateInterval: 120000,
                containerId: 'chart-status-distribution'
            },
            'availability-trend': {
                title: 'Tendance de Disponibilité',
                icon: 'fas fa-chart-area',
                type: 'line',
                endpoint: '/charts/availability-trend?hours=24',
                updateInterval: 60000,
                containerId: 'chart-availability-trend'
            },
            'anomaly-timeline': {
                title: 'Timeline des Anomalies',
                icon: 'fas fa-chart-bar',
                type: 'bar',
                endpoint: '/charts/anomaly-timeline?hours=24',
                updateInterval: 60000,
                containerId: 'chart-anomaly-timeline'
            }
        };

        // Créer la grille de graphiques
        this.createChartsGrid();

        // Initialiser chaque graphique
        Object.entries(this.chartConfigs).forEach(([chartId, config]) => {
            this.initializeChart(chartId, config);
        });

        // Démarrer la mise à jour périodique
        this.startAutoUpdate();
    }

    /**
     * Crée la grille de graphiques
     */
    createChartsGrid() {
        const gridHtml = `
            <div class="sdr-charts-header">
                <h2>
                    <i class="fas fa-chart-bar"></i>
                    Visualisations Avancées
                </h2>
                <div class="charts-controls">
                    <button class="sdr-btn sdr-btn-secondary" id="refresh-charts">
                        <i class="fas fa-sync"></i> Rafraîchir
                    </button>
                    <button class="sdr-btn sdr-btn-secondary" id="toggle-grid">
                        <i class="fas fa-th"></i> Disposition
                    </button>
                </div>
            </div>
            <div class="sdr-charts-grid">
                ${Object.entries(this.chartConfigs).map(([chartId, config]) => `
                    <div class="chart-container" id="${config.containerId}">
                        <div class="chart-header">
                            <h3>
                                <i class="${config.icon}"></i>
                                ${config.title}
                            </h3>
                            <div class="chart-actions">
                                <button class="chart-action-btn" data-chart="${chartId}" title="Plein écran">
                                    <i class="fas fa-expand"></i>
                                </button>
                                <button class="chart-action-btn" data-chart="${chartId}" title="Exporter">
                                    <i class="fas fa-download"></i>
                                </button>
                                <button class="chart-action-btn" data-chart="${chartId}" title="Paramètres">
                                    <i class="fas fa-cog"></i>
                                </button>
                            </div>
                        </div>
                        <div class="chart-wrapper">
                            <canvas id="chart-${chartId}"></canvas>
                        </div>
                        <div class="chart-footer">
                            <div class="chart-stats">
                                <span class="stat-label">Dernière mise à jour:</span>
                                <span class="stat-value" id="chart-update-${chartId}">-</span>
                            </div>
                            <div class="chart-status">
                                <span class="status-indicator status-loading"></span>
                                <span class="status-text">Chargement...</span>
                            </div>
                        </div>
                    </div>
                `).join('')}
            </div>
        `;

        this.container.innerHTML = gridHtml;

        // Ajouter les écouteurs d'événements
        this.addChartEventListeners();
    }

    /**
     * Ajoute les écouteurs d'événements pour les graphiques
     */
    addChartEventListeners() {
        // Bouton de rafraîchissement
        document.getElementById('refresh-charts')?.addEventListener('click', () => {
            this.refreshAllCharts();
        });

        // Bouton de disposition
        document.getElementById('toggle-grid')?.addEventListener('click', () => {
            this.toggleGridLayout();
        });

        // Boutons d'actions des graphiques
        document.querySelectorAll('.chart-action-btn').forEach(btn => {
            btn.addEventListener('click', (e) => {
                const chartId = e.target.closest('.chart-action-btn').dataset.chart;
                const action = e.target.closest('i').className;

                if (action.includes('fa-expand')) {
                    this.showFullscreenChart(chartId);
                } else if (action.includes('fa-download')) {
                    this.exportChart(chartId);
                } else if (action.includes('fa-cog')) {
                    this.showChartSettings(chartId);
                }
            });
        });
    }

    /**
     * Initialise un graphique spécifique
     * @param {string} chartId - ID du graphique
     * @param {Object} config - Configuration du graphique
     */
    initializeChart(chartId, config) {
        const canvas = document.getElementById(`chart-${chartId}`);
        if (!canvas) {
            console.error(`❌ Canvas non trouvé pour le graphique ${chartId}`);
            return;
        }

        // Créer le graphique avec une configuration de base
        const chart = new Chart(canvas, this.getChartConfig(chartId, config));

        // Stocker le graphique
        this.charts.set(chartId, {
            instance: chart,
            config: config,
            lastUpdate: null,
            data: null
        });

        // Charger les données initiales
        this.updateChartData(chartId);

        console.log(`📊 Graphique ${chartId} initialisé`);
    }

    /**
     * Obtient la configuration Chart.js pour un graphique
     * @param {string} chartId - ID du graphique
     * @param {Object} config - Configuration du graphique
     * @returns {Object} Configuration Chart.js
     */
    getChartConfig(chartId, config) {
        const baseConfig = {
            type: config.type,
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: {
                        position: 'top',
                        labels: {
                            color: '#e0e0e0',
                            font: {
                                size: 12
                            }
                        }
                    },
                    tooltip: {
                        mode: 'index',
                        intersect: false,
                        callbacks: {
                            label: (context) => {
                                const label = context.dataset.label || '';
                                const value = context.parsed.y ?? context.parsed;
                                return `${label}: ${value}`;
                            }
                        }
                    }
                },
                scales: config.type === 'line' || config.type === 'bar' ? {
                    x: {
                        grid: {
                            color: 'rgba(71, 85, 105, 0.3)'
                        },
                        ticks: {
                            color: '#b0b0b0'
                        }
                    },
                    y: {
                        beginAtZero: true,
                        grid: {
                            color: 'rgba(71, 85, 105, 0.3)'
                        },
                        ticks: {
                            color: '#b0b0b0'
                        }
                    }
                } : {}
            }
        };

        // Configurations spécifiques par type
        switch (chartId) {
            case 'timeline':
                return {
                    ...baseConfig,
                    data: {
                        labels: [],
                        datasets: [{
                            label: 'Stations Actives',
                            ...this.sdrChartTheme,
                            data: []
                        }]
                    }
                };

            case 'zone-distribution':
                return {
                    ...baseConfig,
                    options: {
                        ...baseConfig.options,
                        plugins: {
                            ...baseConfig.options.plugins,
                            tooltip: {
                                callbacks: {
                                    label: (context) => {
                                        const label = context.label || '';
                                        const value = context.parsed;
                                        const total = context.dataset.data.reduce((a, b) => a + b, 0);
                                        const percentage = Math.round((value / total) * 100);
                                        return `${label}: ${value} (${percentage}%)`;
                                    }
                                }
                            }
                        }
                    },
                    data: {
                        labels: [],
                        datasets: [{
                            data: [],
                            backgroundColor: [
                                '#3d5afe', '#f59e0b', '#10b981', '#ef4444', '#8b5cf6'
                            ],
                            borderColor: '#1e293b',
                            borderWidth: 2
                        }]
                    }
                };

            case 'availability-trend':
                return {
                    ...baseConfig,
                    data: {
                        labels: [],
                        datasets: [{
                            label: 'Taux de Disponibilité (%)',
                            ...this.sdrChartTheme,
                            fill: true,
                            data: []
                        }]
                    },
                    options: {
                        ...baseConfig.options,
                        scales: {
                            y: {
                                beginAtZero: false,
                                min: 0,
                                max: 100,
                                ticks: {
                                    callback: (value) => `${value}%`
                                }
                            }
                        }
                    }
                };

            default:
                return baseConfig;
        }
    }

    /**
     * Met à jour les données d'un graphique
     * @param {string} chartId - ID du graphique
     */
    async updateChartData(chartId) {
        const chartInfo = this.charts.get(chartId);
        if (!chartInfo) return;

        try {
            // Mettre à jour le statut
            this.updateChartStatus(chartId, 'loading');

            // Récupérer les données
            const response = await this.dashboard.fetchData(chartInfo.config.endpoint);
            const data = response.data;

            // Traiter les données selon le type de graphique
            const processedData = this.processChartData(chartId, data);

            // Mettre à jour le graphique
            this.updateChartInstance(chartId, processedData);

            // Mettre à jour le timestamp
            chartInfo.lastUpdate = new Date();
            chartInfo.data = data;

            this.updateChartStatus(chartId, 'success');
            this.updateChartTimestamp(chartId);

            console.log(`📈 Graphique ${chartId} mis à jour`);
        } catch (error) {
            console.error(`❌ Erreur mise à jour graphique ${chartId}:`, error);
            this.updateChartStatus(chartId, 'error');
        }
    }

    /**
     * Traite les données pour un graphique spécifique
     * @param {string} chartId - ID du graphique
     * @param {Object} data - Données brutes
     * @returns {Object} Données traitées
     */
    processChartData(chartId, data) {
        switch (chartId) {
            case 'timeline':
                return {
                    labels: data.timeline?.map(item => {
                        const date = new Date(item.timestamp);
                        return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
                    }) || [],
                    datasets: [{
                        label: 'Stations Actives',
                        data: data.timeline?.map(item => item.active_stations) || []
                    }]
                };

            case 'zone-distribution':
                return {
                    labels: data.labels || [],
                    datasets: [{
                        data: data.values || []
                    }]
                };

            case 'status-distribution':
                return {
                    labels: data.labels || [],
                    datasets: [{
                        data: data.values || [],
                        backgroundColor: data.colors || []
                    }]
                };

            case 'availability-trend':
                return {
                    labels: data.data?.map(item => {
                        const date = new Date(item.timestamp);
                        return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
                    }) || [],
                    datasets: [{
                        label: 'Disponibilité (%)',
                        data: data.data?.map(item => item.availability_rate) || []
                    }]
                };

            case 'anomaly-timeline':
                return {
                    labels: data.data?.map(item => {
                        const date = new Date(item.timestamp);
                        return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
                    }) || [],
                    datasets: [{
                        label: 'Anomalies Totales',
                        data: data.data?.map(item => item.total_count) || []
                    }]
                };

            default:
                return data;
        }
    }

    /**
     * Met à jour l'instance Chart.js avec de nouvelles données
     * @param {string} chartId - ID du graphique
     * @param {Object} data - Données à mettre à jour
     */
    updateChartInstance(chartId, data) {
        const chartInfo = this.charts.get(chartId);
        if (!chartInfo || !chartInfo.instance) return;

        const chart = chartInfo.instance;

        // Mettre à jour les labels
        if (data.labels) {
            chart.data.labels = data.labels;
        }

        // Mettre à jour les datasets
        if (data.datasets) {
            data.datasets.forEach((dataset, index) => {
                if (chart.data.datasets[index]) {
                    Object.assign(chart.data.datasets[index], dataset);
                } else {
                    chart.data.datasets[index] = dataset;
                }
            });
        }

        // Mettre à jour le graphique
        chart.update('none');
    }

    /**
     * Met à jour le statut d'un graphique
     * @param {string} chartId - ID du graphique
     * @param {string} status - Statut (loading, success, error)
     */
    updateChartStatus(chartId, status) {
        const container = document.getElementById(`chart-${chartId}`)?.closest('.chart-container');
        if (!container) return;

        const statusElement = container.querySelector('.chart-status');
        if (!statusElement) return;

        const indicator = statusElement.querySelector('.status-indicator');
        const text = statusElement.querySelector('.status-text');

        if (!indicator || !text) return;

        // Mettre à jour les classes
        indicator.className = 'status-indicator';
        indicator.classList.add(`status-${status}`);

        // Mettre à jour le texte
        const statusTexts = {
            'loading': 'Chargement...',
            'success': 'À jour',
            'error': 'Erreur'
        };
        text.textContent = statusTexts[status] || status;
    }

    /**
     * Met à jour le timestamp d'un graphique
     * @param {string} chartId - ID du graphique
     */
    updateChartTimestamp(chartId) {
        const chartInfo = this.charts.get(chartId);
        if (!chartInfo || !chartInfo.lastUpdate) return;

        const element = document.getElementById(`chart-update-${chartId}`);
        if (element) {
            element.textContent = chartInfo.lastUpdate.toLocaleTimeString([], {
                hour: '2-digit',
                minute: '2-digit',
                second: '2-digit'
            });
        }
    }

    /**
     * Rafraîchit tous les graphiques
     */
    async refreshAllCharts() {
        const promises = Array.from(this.charts.keys()).map(chartId =>
            this.updateChartData(chartId)
        );

        await Promise.all(promises);
        SDRUtils.showNotification('Graphiques rafraîchis', 'success');
    }

    /**
     * Bascule la disposition de la grille
     */
    toggleGridLayout() {
        const grid = this.container.querySelector('.sdr-charts-grid');
        if (grid) {
            grid.classList.toggle('grid-compact');
        }
    }

    /**
     * Affiche un graphique en plein écran
     * @param {string} chartId - ID du graphique
     */
    showFullscreenChart(chartId) {
        const chartInfo = this.charts.get(chartId);
        if (!chartInfo) return;

        // Créer une modale plein écran
        const modalHtml = `
            <div class="chart-fullscreen-modal">
                <div class="modal-header">
                    <h3>${chartInfo.config.title}</h3>
                    <button class="modal-close">&times;</button>
                </div>
                <div class="modal-body">
                    <canvas id="fullscreen-chart-${chartId}" width="800" height="400"></canvas>
                </div>
            </div>
        `;

        // Afficher la modale
        SDRUtils.showNotification('Graphique en plein écran', 'info');
    }

    /**
     * Exporte un graphique
     * @param {string} chartId - ID du graphique
     */
    exportChart(chartId) {
        const chartInfo = this.charts.get(chartId);
        if (!chartInfo || !chartInfo.instance) return;

        const canvas = document.getElementById(`chart-${chartId}`);
        if (!canvas) return;

        // Créer un lien de téléchargement
        const link = document.createElement('a');
        link.download = `sdr-chart-${chartId}-${new Date().toISOString().split('T')[0]}.png`;
        link.href = canvas.toDataURL('image/png');
        link.click();

        SDRUtils.showNotification('Graphique exporté', 'success');
    }

    /**
     * Affiche les paramètres d'un graphique
     * @param {string} chartId - ID du graphique
     */
    showChartSettings(chartId) {
        const chartInfo = this.charts.get(chartId);
        if (!chartInfo) return;

        // Créer une modale de paramètres
        const modalHtml = `
            <div class="chart-settings-modal">
                <div class="modal-header">
                    <h3>Paramètres: ${chartInfo.config.title}</h3>
                    <button class="modal-close">&times;</button>
                </div>
                <div class="modal-body">
                    <form class="chart-settings-form" data-chart="${chartId}">
                        <div class="form-group">
                            <label>Intervalle de mise à jour:</label>
                            <select name="updateInterval">
                                <option value="30000" ${chartInfo.config.updateInterval === 30000 ? 'selected' : ''}>30 secondes</option>
                                <option value="60000" ${chartInfo.config.updateInterval === 60000 ? 'selected' : ''}>1 minute</option>
                                <option value="120000" ${chartInfo.config.updateInterval === 120000 ? 'selected' : ''}>2 minutes</option>
                                <option value="300000" ${chartInfo.config.updateInterval === 300000 ? 'selected' : ''}>5 minutes</option>
                            </select>
                        </div>
                        <div class="form-group">
                            <label>Période de données:</label>
                            <select name="timeRange">
                                <option value="1">1 heure</option>
                                <option value="6">6 heures</option>
                                <option value="24" selected>24 heures</option>
                                <option value="168">7 jours</option>
                            </select>
                        </div>
                        <div class="form-group">
                            <label>Type de graphique:</label>
                            <select name="chartType">
                                <option value="line" ${chartInfo.config.type === 'line' ? 'selected' : ''}>Ligne</option>
                                <option value="bar" ${chartInfo.config.type === 'bar' ? 'selected' : ''}>Barres</option>
                                <option value="pie" ${chartInfo.config.type === 'pie' ? 'selected' : ''}>Camembert</option>
                                <option value="doughnut" ${chartInfo.config.type === 'doughnut' ? 'selected' : ''}>Anneau</option>
                            </select>
                        </div>
                    </form>
                </div>
                <div class="modal-footer">
                    <button class="sdr-btn sdr-btn-primary" id="apply-settings">Appliquer</button>
                    <button class="sdr-btn sdr-btn-secondary" id="cancel-settings">Annuler</button>
                </div>
            </div>
        `;

        // Afficher la modale
        SDRUtils.showNotification('Paramètres du graphique', 'info');
    }

    /**
     * Démarre la mise à jour automatique des graphiques
     */
    startAutoUpdate() {
        // Arrêter toute mise à jour existante
        this.stopAutoUpdate();

        // Démarrer la mise à jour pour chaque graphique
        Array.from(this.charts.entries()).forEach(([chartId, chartInfo]) => {
            if (chartInfo.config.updateInterval > 0) {
                const timer = setInterval(() => {
                    this.updateChartData(chartId);
                }, chartInfo.config.updateInterval);

                chartInfo.updateTimer = timer;
            }
        });

        console.log('🔄 Mise à jour automatique des graphiques démarrée');
    }

    /**
     * Arrête la mise à jour automatique des graphiques
     */
    stopAutoUpdate() {
        Array.from(this.charts.values()).forEach(chartInfo => {
            if (chartInfo.updateTimer) {
                clearInterval(chartInfo.updateTimer);
                chartInfo.updateTimer = null;
            }
        });

        console.log('⏹️ Mise à jour automatique des graphiques arrêtée');
    }

    /**
     * Méthode appelée lors de la mise à jour de l'état
     * @param {Object} state - Nouvel état du dashboard
     */
    onStateUpdate(state) {
        // Mettre à jour les graphiques avec les nouvelles données
        // (cette méthode peut être étendue pour des mises à jour en temps réel)
    }

    /**
     * Nettoie le module
     */
    destroy() {
        this.stopAutoUpdate();

        // Détruire tous les graphiques
        Array.from(this.charts.values()).forEach(chartInfo => {
            if (chartInfo.instance) {
                chartInfo.instance.destroy();
            }
        });

        this.charts.clear();

        if (this.container) {
            this.container.remove();
        }

        super.destroy();
    }
}