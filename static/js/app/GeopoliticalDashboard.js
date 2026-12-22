
// ============================================================================
// SÉCURITÉ : ÉCHAPPEMENT HTML
// ============================================================================

/**
 * Échappe les caractères spéciaux HTML pour prévenir les injections XSS
 * @param {string} text - Texte à échapper
 * @returns {string} Texte échappé
 */
function escapeHtml(text) {
    if (typeof text !== 'string') return text;
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

/**
 * Fonction sécurisée pour générer du HTML avec échappement automatique des variables
 * @param {TemplateStringsArray} strings - Parties statiques du template
 * @param {...any} values - Valeurs dynamiques à échapper
 * @returns {string} HTML sécurisé
 */
function safeHTML(strings, ...values) {
    return strings.reduce((result, str, i) => {
        const value = values[i] !== undefined ? escapeHtml(String(values[i])) : '';
        return result + str + value;
    }, '');
}

/**
 * Dashboard Géopolitique Principal - GEOPOL Analytics v3.0
 * Application unifiée pour l'analyse comparative des indicateurs stratégiques
 * Intègre: Sélecteur, Visualisations, Profils Pays, Alertes
 */

class GeopoliticalDashboard {
    constructor(options = {}) {
        // Configuration
        this.containerId = options.containerId || 'geopolitical-dashboard';
        this.dataService = options.dataService || new GeopoliticalDataService();
        this.theme = options.theme || 'light';

        // Composants
        this.selector = null;
        this.visualization = null;
        this.countryProfile = null;
        this.alertSystem = null;

        // État
        this.currentSelection = {
            countries: [],
            indicators: [],
            timeRange: { start: null, end: null }
        };

        // Cache
        this.cache = new Map();
        this.initialized = false;

        // Métriques
        this.metrics = {
            loadTime: 0,
            apiCalls: 0,
            errors: 0
        };

        this.init();
    }

    async init() {
        console.log('🌍 Initialisation Dashboard Géopolitique v3.0');
        const startTime = performance.now();

        try {
            // Initialiser le service de données
            await this.initializeDataService();

            // Créer l'interface
            this.render();

            // Initialiser les composants
            await this.initializeComponents();

            // Charger les données initiales
            await this.loadInitialData();

            // Démarrer les mises à jour en arrière-plan
            this.startBackgroundUpdates();

            this.initialized = true;
            this.metrics.loadTime = performance.now() - startTime;

            console.log(`✅ Dashboard initialisé en ${this.metrics.loadTime.toFixed(0)}ms`);
            this.showNotification('Dashboard géopolitique prêt', 'success');

        } catch (error) {
            console.error('❌ Erreur initialisation dashboard:', error);
            this.showError('Erreur initialisation dashboard', error);
        }
    }

    async initializeDataService() {
        // Initialiser le service avec configuration avancée
        this.dataService.scheduleBackgroundUpdates();

        // Vérifier la connectivité aux APIs
        await this.testAPIConnectivity();
    }

    async testAPIConnectivity() {
        try {
            const [stats, countries, indicators] = await Promise.all([
                this.dataService.fetchCountries(),
                this.dataService.fetchIndicators(),
                this.dataService.fetchCountryData('FR').catch(() => ({ success: false }))
            ]);

            console.log('📊 Connectivité API:',
                `Pays: ${stats.success ? stats.countries.length : 'erreur'}`,
                `Indicateurs: ${indicators.success ? indicators.indicators.length : 'erreur'}`
            );

            return {
                stats: stats.success,
                countries: countries.success,
                data: indicators.success
            };

        } catch (error) {
            console.warn('⚠️ Tests de connectivité échoués:', error);
            return { error: error.message };
        }
    }

    render() {
        const container = document.getElementById(this.containerId);
        if (!container) {
            console.error(`Container #${this.containerId} non trouvé`);
            return;
        }

        container.innerHTML = safeHTML`
            <div class="geopolitical-dashboard ${this.theme}-theme">
                <!-- En-tête avec métriques et contrôles -->
                <header class="dashboard-header">
                    <div class="header-left">
                        <h1><i class="fas fa-globe-europe"></i> Dashboard Géopolitique</h1>
                        <p class="subtitle">Analyse comparative des indicateurs stratégiques</p>
                    </div>
                    <div class="header-right">
                        <div class="metrics-panel">
                            <div class="metric">
                                <span class="metric-label">Pays</span>
                                <span class="metric-value" id="metric-countries">--</span>
                            </div>
                            <div class="metric">
                                <span class="metric-label">Indicateurs</span>
                                <span class="metric-value" id="metric-indicators">--</span>
                            </div>
                            <div class="metric">
                                <span class="metric-label">Fraîcheur</span>
                                <span class="metric-value" id="metric-freshness">--</span>
                            </div>
                        </div>
                        <div class="controls">
                            <button class="btn btn-primary" id="btn-refresh">
                                <i class="fas fa-sync-alt"></i> Actualiser
                            </button>
                            <button class="btn btn-secondary" id="btn-collect">
                                <i class="fas fa-download"></i> Collecter
                            </button>
                            <button class="btn btn-outline" id="btn-export">
                                <i class="fas fa-file-export"></i> Exporter
                            </button>
                        </div>
                    </div>
                </header>

                <!-- Corps principal avec sidebar et contenu -->
                <div class="dashboard-body">
                    <!-- Sidebar de sélection -->
                    <aside class="dashboard-sidebar">
                        <div class="sidebar-section">
                            <h3><i class="fas fa-filter"></i> Sélection</h3>
                            <div id="geopolitical-selector-container"></div>
                        </div>

                        <div class="sidebar-section">
                            <h3><i class="fas fa-chart-line"></i> Indicateurs</h3>
                            <div class="indicators-list" id="indicators-list">
                                <div class="loading-indicator">Chargement...</div>
                            </div>
                        </div>

                        <div class="sidebar-section">
                            <h3><i class="fas fa-cog"></i> Options</h3>
                            <div class="options-panel">
                                <label class="option">
                                    <input type="checkbox" id="option-normalize" checked>
                                    Normaliser les données
                                </label>
                                <label class="option">
                                    <input type="checkbox" id="option-trends" checked>
                                    Afficher les tendances
                                </label>
                                <label class="option">
                                    <input type="checkbox" id="option-alerts">
                                    Alertes actives
                                </label>
                                <div class="option-group">
                                    <label>Période:</label>
                                    <select id="option-time-range">
                                        <option value="latest">Dernière année</option>
                                        <option value="5">5 dernières années</option>
                                        <option value="10">10 dernières années</option>
                                        <option value="all">Toutes les données</option>
                                    </select>
                                </div>
                            </div>
                        </div>
                    </aside>

                    <!-- Contenu principal -->
                    <main class="dashboard-main">
                        <!-- Onglets de navigation -->
                        <nav class="dashboard-tabs">
                            <button class="tab-btn active" data-tab="analysis">
                                <i class="fas fa-chart-bar"></i> Analyse
                            </button>
                            <button class="tab-btn" data-tab="profiles">
                                <i class="fas fa-flag"></i> Profils Pays
                            </button>
                            <button class="tab-btn" data-tab="comparison">
                                <i class="fas fa-balance-scale"></i> Comparaison
                            </button>
                            <button class="tab-btn" data-tab="alerts">
                                <i class="fas fa-bell"></i> Alertes
                                <span class="badge" id="alert-count">0</span>
                            </button>
                            <button class="tab-btn" data-tab="insights">
                                <i class="fas fa-lightbulb"></i> Insights
                            </button>
                        </nav>

                        <!-- Contenu des onglets -->
                        <div class="tab-content active" id="tab-analysis">
                            <div class="tab-header">
                                <h2>Analyse Comparative</h2>
                                <div class="tab-controls">
                                    <select id="analysis-indicator-select">
                                        <option value="">Sélectionnez un indicateur...</option>
                                    </select>
                                    <button class="btn btn-sm" id="btn-compare">
                                        <i class="fas fa-play"></i> Analyser
                                    </button>
                                </div>
                            </div>
                            <div class="visualization-container">
                                <div id="comparative-visualization"></div>
                            </div>
                            <div class="analysis-insights" id="analysis-insights">
                                <h4><i class="fas fa-brain"></i> Insights Automatiques</h4>
                                <div class="insights-content">Sélectionnez des données pour générer des insights...</div>
                            </div>
                        </div>

                        <div class="tab-content" id="tab-profiles">
                            <div class="tab-header">
                                <h2>Profils Stratégiques des Pays</h2>
                                <div class="tab-controls">
                                    <select id="profile-country-select">
                                        <option value="">Sélectionnez un pays...</option>
                                    </select>
                                </div>
                            </div>
                            <div class="profiles-grid" id="profiles-grid">
                                <div class="loading-profiles">Chargement des profils...</div>
                            </div>
                        </div>

                        <div class="tab-content" id="tab-comparison">
                            <div class="tab-header">
                                <h2>Comparaison Multi-Indicateurs</h2>
                                <p>Sélectionnez plusieurs indicateurs pour comparaison approfondie</p>
                            </div>
                            <div class="multi-comparison" id="multi-comparison">
                                <div class="comparison-setup">
                                    <div class="setup-section">
                                        <h4>1. Sélection des indicateurs</h4>
                                        <div class="indicators-selector" id="multi-indicators-selector"></div>
                                    </div>
                                    <div class="setup-section">
                                        <h4>2. Sélection des pays</h4>
                                        <div class="countries-selector" id="multi-countries-selector"></div>
                                    </div>
                                    <div class="setup-actions">
                                        <button class="btn btn-primary" id="btn-run-comparison">
                                            <i class="fas fa-play-circle"></i> Exécuter la comparaison
                                        </button>
                                    </div>
                                </div>
                                <div class="comparison-results" id="comparison-results">
                                    <p class="placeholder">Les résultats de comparaison apparaîtront ici</p>
                                </div>
                            </div>
                        </div>

                        <div class="tab-content" id="tab-alerts">
                            <div class="tab-header">
                                <h2>Système d'Alertes Géopolitiques</h2>
                                <button class="btn btn-sm" id="btn-configure-alerts">
                                    <i class="fas fa-cog"></i> Configurer
                                </button>
                            </div>
                            <div class="alerts-container">
                                <div class="alerts-list" id="alerts-list">
                                    <div class="alert-empty">
                                        <i class="fas fa-bell-slash"></i>
                                        <p>Aucune alerte active</p>
                                        <p class="small">Configurez des seuils pour recevoir des alertes</p>
                                    </div>
                                </div>
                                <div class="alerts-config" id="alerts-config">
                                    <h4>Seuils d'alerte</h4>
                                    <div class="thresholds-list" id="thresholds-list"></div>
                                </div>
                            </div>
                        </div>

                        <div class="tab-content" id="tab-insights">
                            <div class="tab-header">
                                <h2>Insights Stratégiques</h2>
                                <p>Analyses avancées et recommandations</p>
                            </div>
                            <div class="insights-container">
                                <div class="insights-generator">
                                    <button class="btn btn-primary" id="btn-generate-insights">
                                        <i class="fas fa-magic"></i> Générer des insights
                                    </button>
                                    <select id="insights-scope">
                                        <option value="current">Données actuelles</option>
                                        <option value="trends">Analyses de tendances</option>
                                        <option value="forecast">Projections</option>
                                        <option value="risks">Analyse des risques</option>
                                    </select>
                                </div>
                                <div class="insights-output" id="insights-output">
                                    <div class="insight-placeholder">
                                        <i class="fas fa-chart-network"></i>
                                        <h4>Insights Géopolitiques</h4>
                                        <p>Générez des analyses avancées basées sur vos données</p>
                                    </div>
                                </div>
                            </div>
                        </div>
                    </main>
                </div>

                <!-- Pied de page avec stats -->
                <footer class="dashboard-footer">
                    <div class="footer-left">
                        <span class="footer-text">
                            <i class="fas fa-database"></i>
                            <span id="footer-stats">Chargement des statistiques...</span>
                        </span>
                    </div>
                    <div class="footer-right">
                        <span class="footer-text">
                            <i class="fas fa-clock"></i> Dernière mise à jour:
                            <span id="last-update">--:--</span>
                        </span>
                        <span class="footer-text">
                            <i class="fas fa-sync-alt"></i> Prochaine mise à jour:
                            <span id="next-update">--:--</span>
                        </span>
                    </div>
                </footer>
            </div>
        `;

        this.setupEventListeners();
    }

    setupEventListeners() {
        // Boutons d'en-tête
        document.getElementById('btn-refresh').addEventListener('click', () => this.refreshData());
        document.getElementById('btn-collect').addEventListener('click', () => this.collectData());
        document.getElementById('btn-export').addEventListener('click', () => this.exportData());

        // Onglets
        document.querySelectorAll('.tab-btn').forEach(btn => {
            btn.addEventListener('click', (e) => this.switchTab(e.target.dataset.tab));
        });

        // Options
        document.getElementById('option-normalize').addEventListener('change', (e) => {
            this.currentSelection.normalize = e.target.checked;
            this.updateVisualization();
        });

        document.getElementById('option-time-range').addEventListener('change', (e) => {
            this.currentSelection.timeRange = this.parseTimeRange(e.target.value);
            this.updateVisualization();
        });

        // Analyse
        document.getElementById('btn-compare').addEventListener('click', () => this.runAnalysis());

        // Comparaison multiple
        document.getElementById('btn-run-comparison').addEventListener('click', () => this.runMultiComparison());

        // Alertes
        document.getElementById('btn-configure-alerts').addEventListener('click', () => this.configureAlerts());

        // Insights
        document.getElementById('btn-generate-insights').addEventListener('click', () => this.generateInsights());
    }

    async initializeComponents() {
        // Initialiser le sélecteur géopolitique
        this.selector = new GeopoliticalSelector('geopolitical-selector-container', {
            dataService: this.dataService,
            onSelectionChange: (countries) => {
                this.currentSelection.countries = countries;
                this.updateSelectionMetrics();
                this.updateVisualization();
            }
        });

        // Initialiser la visualisation comparative
        this.visualization = new ComparativeVisualization('comparative-visualization', {
            dataService: this.dataService,
            chartTypes: ['bar', 'line', 'radar'],
            normalizeData: true
        });

        // Initialiser le système d'alertes (si disponible)
        if (typeof AlertSystem !== 'undefined') {
            this.alertSystem = new AlertSystem('alerts-list', {
                dataService: this.dataService,
                onAlertTriggered: (alert) => this.handleAlert(alert)
            });
        }

        // Charger les listes de sélection
        await this.populateSelectors();
    }

    async populateSelectors() {
        try {
            const [countries, indicators] = await Promise.all([
                this.dataService.fetchCountries(),
                this.dataService.fetchIndicators()
            ]);

            if (countries.success) {
                this.populateCountrySelectors(countries.countries);
            }

            if (indicators.success) {
                this.populateIndicatorSelectors(indicators.indicators);
            }

        } catch (error) {
            console.error('Erreur chargement sélecteurs:', error);
        }
    }

    populateCountrySelectors(countries) {
        const selectors = [
            'profile-country-select',
            'multi-countries-selector'
        ];

        selectors.forEach(selectorId => {
            const select = document.getElementById(selectorId);
            if (!select) return;

            select.innerHTML = safeHTML`<option value="">Sélectionnez un pays...</option>`;
            countries.forEach(country => {
                const option = document.createElement('option');
                option.value = country.code;
                option.textContent = `${country.name} (${country.code})`;
                select.appendChild(option);
            });
        });

        // Mettre à jour la métrique
        document.getElementById('metric-countries').textContent = countries.length;
    }

    populateIndicatorSelectors(indicators) {
        const select = document.getElementById('analysis-indicator-select');
        if (!select) return;

        select.innerHTML = safeHTML`<option value="">Sélectionnez un indicateur...</option>`;
        indicators.forEach(indicator => {
            const option = document.createElement('option');
            option.value = indicator.id;
            option.textContent = `${indicator.id} (${indicator.source}) - ${indicator.category}`;
            option.dataset.source = indicator.source;
            option.dataset.category = indicator.category;
            select.appendChild(option);
        });

        // Mettre à jour la métrique
        document.getElementById('metric-indicators').textContent = indicators.length;
    }

    async loadInitialData() {
        try {
            // Charger les données de base
            const [stats, latestUpdate] = await Promise.all([
                this.dataService.fetchCountries(),
                this.getLatestUpdateTime()
            ]);

            // Mettre à jour les métriques
            this.updateMetrics(stats, latestUpdate);

            // Charger les données pour la France par défaut
            if (stats.success && stats.countries.length > 0) {
                const france = stats.countries.find(c => c.code === 'FR');
                if (france) {
                    this.currentSelection.countries = ['FR'];
                    await this.updateVisualization();
                }
            }

        } catch (error) {
            console.warn('Erreur chargement données initiales:', error);
        }
    }

    updateMetrics(stats, latestUpdate) {
        // Mettre à jour les métriques d'en-tête
        if (stats.success) {
            document.getElementById('metric-countries').textContent = stats.countries.length;

            // Calculer la fraîcheur des données
            const currentYear = new Date().getFullYear();
            const freshness = latestUpdate ? currentYear - latestUpdate.getFullYear() : '?';
            document.getElementById('metric-freshness').textContent = `${freshness} an(s)`;

            // Mettre à jour le pied de page
            const lastUpdate = latestUpdate ? latestUpdate.toLocaleTimeString('fr-FR') : '--:--';
            document.getElementById('last-update').textContent = lastUpdate;

            // Calculer la prochaine mise à jour (30 minutes)
            const nextUpdate = new Date(Date.now() + 30 * 60000);
            document.getElementById('next-update').textContent = nextUpdate.toLocaleTimeString('fr-FR', {
                hour: '2-digit',
                minute: '2-digit'
            });

            // Statistiques détaillées
            const totalIndicators = stats.countries.reduce((sum, c) => sum + (c.indicators || 0), 0);
            document.getElementById('footer-stats').textContent =
                `${stats.countries.length} pays • ${totalIndicators} indicateurs • Fraîcheur: ${freshness} an(s)`;
        }
    }

    async getLatestUpdateTime() {
        try {
            // Récupérer la date la plus récente des données
            const response = await this.dataService.fetchCountryData('FR');
            if (response.success && response.data) {
                let latestYear = 0;
                Object.values(response.data).forEach(indicators => {
                    indicators.forEach(ind => {
                        if (ind.year > latestYear) latestYear = ind.year;
                    });
                });
                return new Date(latestYear, 0, 1);
            }
        } catch (error) {
            // Ignorer les erreurs
        }
        return new Date(); // Fallback à maintenant
    }

    async runAnalysis() {
        const indicatorSelect = document.getElementById('analysis-indicator-select');
        const indicatorId = indicatorSelect.value;

        if (!indicatorId) {
            this.showNotification('Veuillez sélectionner un indicateur', 'warning');
            return;
        }

        if (this.currentSelection.countries.length === 0) {
            this.showNotification('Veuillez sélectionner au moins un pays', 'warning');
            return;
        }

        try {
            this.showLoading('analysis');

            const options = {
                startYear: this.currentSelection.timeRange.start,
                normalize: document.getElementById('option-normalize').checked
            };

            await this.visualization.updateData(
                indicatorId,
                this.currentSelection.countries,
                options
            );

            // Générer des insights automatiques
            await this.generateAnalysisInsights(indicatorId);

            this.hideLoading('analysis');
            this.showNotification('Analyse terminée', 'success');

        } catch (error) {
            console.error('Erreur analyse:', error);
            this.showError('Erreur lors de l\'analyse', error);
        }
    }

    async updateVisualization() {
        if (!this.visualization || this.currentSelection.countries.length === 0) {
            return;
        }

        // Si un indicateur est sélectionné, mettre à jour la visualisation
        const indicatorSelect = document.getElementById('analysis-indicator-select');
        if (indicatorSelect.value) {
            await this.runAnalysis();
        }
    }

    async generateAnalysisInsights(indicatorId) {
        const insightsContainer = document.getElementById('analysis-insights');
        if (!insightsContainer) return;

        try {
            // Récupérer les données pour analyse
            const data = await this.dataService.compareIndicator(
                indicatorId,
                this.currentSelection.countries,
                { normalize: false }
            );

            if (!data.success) {
                insightsContainer.querySelector('.insights-content').innerHTML =
                    '<p class="text-muted">Impossible de générer des insights</p>';
                return;
            }

            // Générer des insights basiques
            const insights = this.generateBasicInsights(data);

            insightsContainer.querySelector('.insights-content').innerHTML = `
                <div class="insights-grid">
                    ${insights.map(insight => `
                        <div class="insight-card">
                            <div class="insight-icon">${insight.icon}</div>
                            <div class="insight-text">${insight.text}</div>
                        </div>
                    `).join('')}
                </div>
            `;

        } catch (error) {
            console.warn('Erreur génération insights:', error);
        }
    }

    generateBasicInsights(data) {
        const insights = [];

        if (!data.data || Object.keys(data.data).length === 0) {
            return [{ icon: '⚠️', text: 'Données insuffisantes pour analyse' }];
        }

        // Trouver le pays avec la valeur la plus élevée
        const countries = Object.entries(data.data);
        const values = countries.map(([code, info]) => {
            const latest = info.data && info.data.length > 0 ?
                info.data.reduce((a, b) => b.year > a.year ? b : a) : null;
            return { code, name: info.name, value: latest ? latest.value : 0 };
        }).sort((a, b) => b.value - a.value);

        if (values.length > 0 && values[0].value > 0) {
            insights.push({
                icon: '🥇',
                text: `<strong>${values[0].name}</strong> a la valeur la plus élevée`
            });
        }

        // Vérifier la dispersion
        if (values.length >= 3) {
            const avg = values.reduce((sum, v) => sum + v.value, 0) / values.length;
            const variance = values.reduce((sum, v) => sum + Math.pow(v.value - avg, 2), 0) / values.length;
            const cv = (Math.sqrt(variance) / avg) * 100;

            if (cv > 50) {
                insights.push({
                    icon: '📊',
                    text: 'Forte dispersion entre les pays'
                });
            } else if (cv < 20) {
                insights.push({
                    icon: '📈',
                    text: 'Valeurs relativement homogènes'
                });
            }
        }

        // Vérifier les tendances (si données temporelles)
        const hasTimeData = countries.some(([_, info]) =>
            info.data && info.data.length > 1
        );

        if (hasTimeData) {
            insights.push({
                icon: '📅',
                text: 'Données temporelles disponibles pour analyse de tendance'
            });
        }

        return insights.length > 0 ? insights : [
            { icon: 'ℹ️', text: 'Sélectionnez plus de données pour des insights détaillés' }
        ];
    }

    async runMultiComparison() {
        // Implémentation de la comparaison multi-indicateurs
        this.showNotification('Fonctionnalité en développement', 'info');
    }

    async configureAlerts() {
        // Configuration des alertes
        this.showNotification('Configuration des alertes en développement', 'info');
    }

    async generateInsights() {
        // Génération d'insights avancés
        this.showNotification('Génération d\'insights en développement', 'info');
    }

    async refreshData() {
        try {
            this.showNotification('Actualisation des données...', 'info');

            // Effacer le cache
            this.dataService.clearCache();
            this.cache.clear();

            // Recharger les données
            await this.loadInitialData();
            await this.populateSelectors();

            this.showNotification('Données actualisées', 'success');

        } catch (error) {
            this.showError('Erreur actualisation', error);
        }
    }

    async collectData() {
        try {
            this.showNotification('Collecte de données démographiques...', 'info');

            // Utiliser l'API de collecte rapide
            const response = await fetch('/demographic/api/collect/quick');
            const data = await response.json();

            if (data.success) {
                this.showNotification(
                    `Collecte terminée: ${data.total_indicators || 0} indicateurs`,
                    'success'
                );

                // Actualiser les données après collecte
                setTimeout(() => this.refreshData(), 2000);

            } else {
                throw new Error(data.error || 'Erreur inconnue');
            }

        } catch (error) {
            this.showError('Erreur collecte', error);
        }
    }

    exportData() {
        // Exporter les données actuelles
        if (!this.currentSelection.countries.length) {
            this.showNotification('Sélectionnez des données à exporter', 'warning');
            return;
        }

        this.showNotification('Export en développement', 'info');
    }

    switchTab(tabName) {
        // Désactiver tous les onglets
        document.querySelectorAll('.tab-content').forEach(content => {
            content.classList.remove('active');
        });

        document.querySelectorAll('.tab-btn').forEach(btn => {
            btn.classList.remove('active');
        });

        // Activer l'onglet sélectionné
        const tabContent = document.getElementById(`tab-${tabName}`);
        const tabButton = document.querySelector(`[data-tab="${tabName}"]`);

        if (tabContent) tabContent.classList.add('active');
        if (tabButton) tabButton.classList.add('active');

        // Charger les données spécifiques à l'onglet si nécessaire
        switch (tabName) {
            case 'profiles':
                this.loadCountryProfiles();
                break;
            case 'alerts':
                this.loadAlerts();
                break;
        }
    }

    async loadCountryProfiles() {
        // Charger les profils pays
        const container = document.getElementById('profiles-grid');
        if (!container) return;

        container.innerHTML = safeHTML`<div class="loading">Chargement des profils...</div>`;

        try {
            const countries = await this.dataService.fetchCountries();
            if (!countries.success) throw new Error('Échec chargement pays');

            // Limiter à 6 profils pour la démo
            const sampleCountries = countries.countries.slice(0, 6);

            const profilesHtml = sampleCountries.map(country => `
                <div class="profile-card">
                    <div class="profile-header">
                        <h4>${country.name}</h4>
                        <span class="country-code">${country.code}</span>
                    </div>
                    <div class="profile-stats">
                        <div class="stat">
                            <span class="stat-label">Indicateurs</span>
                            <span class="stat-value">${country.indicators || 0}</span>
                        </div>
                        <div class="stat">
                            <span class="stat-label">Dernière MAJ</span>
                            <span class="stat-value">${country.latest_year || 'N/A'}</span>
                        </div>
                    </div>
                    <div class="profile-actions">
                        <button class="btn btn-sm" onclick="dashboard.viewProfile('${country.code}')">
                            <i class="fas fa-eye"></i> Voir
                        </button>
                        <button class="btn btn-sm" onclick="dashboard.compareProfile('${country.code}')">
                            <i class="fas fa-balance-scale"></i> Comparer
                        </button>
                    </div>
                </div>
            `).join('');

            container.innerHTML = profilesHtml;

        } catch (error) {
            container.innerHTML = safeHTML`<p class="error">Erreur chargement: ${error.message}</p>`;
        }
    }

    async loadAlerts() {
        // Charger les alertes
        if (this.alertSystem) {
            await this.alertSystem.loadAlerts();
        }
    }

    startBackgroundUpdates() {
        // Mettre à jour les métriques périodiquement
        setInterval(() => {
            this.updateMetricsFromCache();
        }, 60000); // Toutes les minutes

        // Mettre à jour l'heure de la prochaine mise à jour
        setInterval(() => {
            const nextUpdate = new Date(Date.now() + 30 * 60000);
            document.getElementById('next-update').textContent =
                nextUpdate.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' });
        }, 60000);
    }

    updateMetricsFromCache() {
        // Mettre à jour l'heure de dernière mise à jour
        const now = new Date();
        document.getElementById('last-update').textContent =
            now.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' });
    }

    updateSelectionMetrics() {
        // Mettre à jour l'affichage de la sélection
        const count = this.currentSelection.countries.length;
        const badge = document.querySelector('.selection-badge');
        if (badge) {
            badge.textContent = count;
            badge.style.display = count > 0 ? 'inline-block' : 'none';
        }
    }

    parseTimeRange(range) {
        const currentYear = new Date().getFullYear();

        switch (range) {
            case 'latest':
                return { start: currentYear, end: currentYear };
            case '5':
                return { start: currentYear - 5, end: currentYear };
            case '10':
                return { start: currentYear - 10, end: currentYear };
            case 'all':
                return { start: 2000, end: currentYear }; // Arbitraire
            default:
                return { start: null, end: null };
        }
    }

    showNotification(message, type = 'info') {
        const notification = document.createElement('div');
        notification.className = `notification notification-${type}`;
        notification.innerHTML = safeHTML`
            <div class="notification-content">
                <span>${message}</span>
                <button class="notification-close">&times;</button>
            </div>
        `;

        notification.querySelector('.notification-close').addEventListener('click', () => {
            notification.remove();
        });

        document.body.appendChild(notification);

        setTimeout(() => notification.remove(), 5000);
    }

    showError(message, error) {
        console.error(message, error);
        this.showNotification(`${message}: ${error.message || 'Erreur inconnue'}`, 'error');
    }

    showLoading(elementId) {
        const element = document.getElementById(elementId);
        if (element) {
            element.classList.add('loading');
        }
    }

    hideLoading(elementId) {
        const element = document.getElementById(elementId);
        if (element) {
            element.classList.remove('loading');
        }
    }

    // Méthodes utilitaires pour les interactions
    viewProfile(countryCode) {
        this.currentSelection.countries = [countryCode];
        this.switchTab('analysis');
        this.showNotification(`Profil ${countryCode} chargé`, 'info');
    }

    compareProfile(countryCode) {
        this.currentSelection.countries.push(countryCode);
        this.updateSelectionMetrics();
        this.showNotification(`${countryCode} ajouté à la comparaison`, 'info');
    }
}

// Export pour modules ES6
if (typeof module !== 'undefined') {
    module.exports = GeopoliticalDashboard;
}

// Export global pour navigateur
if (typeof window !== 'undefined') {
    window.GeopoliticalDashboard = GeopoliticalDashboard;
}