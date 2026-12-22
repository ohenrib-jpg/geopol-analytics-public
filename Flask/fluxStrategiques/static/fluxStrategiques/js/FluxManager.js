/**
 * FluxManager - Classe principale du module FluxStrategiques
 * Gere l'orchestration des sous-managers et l'etat global
 */
class FluxManager {
    constructor(config = {}) {
        this.apiBase = config.apiBase || '/flux-strategiques/api';
        this.currentRegion = config.region || 'EU27';
        this.userMode = 'beginner'; // 'beginner' ou 'expert'
        this.autoRefreshInterval = config.autoRefreshInterval || 60000; // 1 minute
        this.refreshTimer = null;

        // Sous-managers
        this.managers = {};

        // Cache des donnees
        this.cache = {
            materials: null,
            dashboard: null,
            lastUpdate: null
        };

        // Charts Chart.js
        this.charts = {};
    }

    /**
     * Initialisation du manager
     */
    async init() {
        console.log('[FluxManager] Initialisation...');

        // Charger les preferences utilisateur
        this.loadUserPreferences();

        // Initialiser les sous-managers
        this.initSubManagers();

        // Configurer les event listeners
        this.setupEventListeners();

        // Charger les donnees initiales
        await this.loadInitialData();

        // Demarrer l'auto-refresh
        this.startAutoRefresh();

        // Mettre a jour le timestamp
        this.updateLastUpdateTime();

        console.log('[FluxManager] Initialisation terminee');
    }

    /**
     * Initialise les sous-managers
     */
    initSubManagers() {
        // UserModeManager gere le toggle Debutant/Expert
        if (typeof UserModeManager !== 'undefined') {
            this.managers.userMode = new UserModeManager(this);
            this.managers.userMode.init();
        }

        // FluxAlertsManager gere les alertes GDELT (integre au systeme central)
        if (typeof FluxAlertsManager !== 'undefined') {
            this.managers.alerts = new FluxAlertsManager(this);
            this.managers.alerts.init();
        }

        // MaterialsManager sera charge sur la page dashboard
        if (typeof MaterialsManager !== 'undefined') {
            this.managers.materials = new MaterialsManager(this);
        }

        // WorldMapManager sera charge sur la page dashboard
        if (typeof WorldMapManager !== 'undefined') {
            this.managers.worldMap = new WorldMapManager(this);
        }

        // ComparisonManager sera charge sur la page comparison
        if (typeof ComparisonManager !== 'undefined') {
            this.managers.comparison = new ComparisonManager(this);
        }
    }

    /**
     * Configure les event listeners globaux
     */
    setupEventListeners() {
        // Selecteur de region
        const regionSelector = document.getElementById('region-selector');
        if (regionSelector) {
            regionSelector.value = this.currentRegion;
            regionSelector.addEventListener('change', (e) => {
                this.setRegion(e.target.value);
            });
        }

        // Bouton refresh
        const refreshBtn = document.getElementById('refresh-btn');
        if (refreshBtn) {
            refreshBtn.addEventListener('click', () => {
                this.refresh();
            });
        }

        // Tab alertes
        const alertsTab = document.getElementById('alerts-tab');
        if (alertsTab) {
            alertsTab.addEventListener('click', (e) => {
                e.preventDefault();
                this.showAlertsModal();
            });
        }

        // Fermer modal alertes
        const closeAlertsModal = document.getElementById('close-alerts-modal');
        if (closeAlertsModal) {
            closeAlertsModal.addEventListener('click', () => {
                this.hideAlertsModal();
            });
        }
    }

    /**
     * Charge les donnees initiales
     */
    async loadInitialData() {
        this.showLoading(true);

        try {
            // Charger les materiaux en cache
            await this.fetchMaterials();

            // Charger le dashboard si on est sur cette page
            const dashboardContainer = document.getElementById('dashboard-container');
            if (dashboardContainer) {
                await this.fetchDashboard();
            }

        } catch (error) {
            console.error('[FluxManager] Erreur chargement initial:', error);
            this.showError('Erreur lors du chargement des donnees');
        } finally {
            this.showLoading(false);
        }
    }

    /**
     * Charge les preferences utilisateur depuis localStorage
     */
    loadUserPreferences() {
        const savedMode = localStorage.getItem('flux_user_mode');
        if (savedMode) {
            this.userMode = savedMode;
        }

        const savedRegion = localStorage.getItem('flux_region');
        if (savedRegion) {
            this.currentRegion = savedRegion;
        }
    }

    /**
     * Sauvegarde les preferences utilisateur
     */
    saveUserPreferences() {
        localStorage.setItem('flux_user_mode', this.userMode);
        localStorage.setItem('flux_region', this.currentRegion);
    }

    /**
     * Change la region et recharge les donnees
     */
    async setRegion(region) {
        console.log(`[FluxManager] Changement de region: ${this.currentRegion} -> ${region}`);
        this.currentRegion = region;
        this.saveUserPreferences();
        await this.refresh();
    }

    /**
     * Change le mode utilisateur
     */
    setUserMode(mode) {
        console.log(`[FluxManager] Changement de mode: ${this.userMode} -> ${mode}`);
        this.userMode = mode;
        this.saveUserPreferences();

        // Appliquer le mode au DOM
        document.body.setAttribute('data-mode', mode);

        // Notifier les sous-managers
        Object.values(this.managers).forEach(manager => {
            if (manager.onModeChange) {
                manager.onModeChange(mode);
            }
        });
    }

    /**
     * Rafraichit toutes les donnees
     */
    async refresh() {
        console.log('[FluxManager] Rafraichissement des donnees...');
        this.showLoading(true);

        const refreshBtn = document.getElementById('refresh-btn');
        if (refreshBtn) {
            refreshBtn.querySelector('i').classList.add('fa-spin');
        }

        try {
            // Invalider le cache
            this.cache.materials = null;
            this.cache.dashboard = null;

            // Recharger les donnees
            await this.loadInitialData();

            // Rafraichir les alertes
            if (this.managers.alerts) {
                await this.managers.alerts.loadAlerts();
            }

            // Mettre a jour le timestamp
            this.updateLastUpdateTime();

        } catch (error) {
            console.error('[FluxManager] Erreur rafraichissement:', error);
        } finally {
            this.showLoading(false);
            if (refreshBtn) {
                refreshBtn.querySelector('i').classList.remove('fa-spin');
            }
        }
    }

    /**
     * Demarre l'auto-refresh
     */
    startAutoRefresh() {
        if (this.refreshTimer) {
            clearInterval(this.refreshTimer);
        }

        this.refreshTimer = setInterval(() => {
            this.refresh();
        }, this.autoRefreshInterval);
    }

    /**
     * Arrete l'auto-refresh
     */
    stopAutoRefresh() {
        if (this.refreshTimer) {
            clearInterval(this.refreshTimer);
            this.refreshTimer = null;
        }
    }

    // ============================================================
    // APPELS API
    // ============================================================

    /**
     * Recupere la liste des materiaux
     */
    async fetchMaterials(category = null) {
        if (this.cache.materials && !category) {
            return this.cache.materials;
        }

        let url = `${this.apiBase}/materials`;
        if (category) {
            url += `?category=${category}`;
        }

        const response = await fetch(url);
        const data = await response.json();

        if (data.success) {
            if (!category) {
                this.cache.materials = data.materials;
            }
            return data.materials;
        }

        throw new Error(data.error || 'Erreur recuperation materiaux');
    }

    /**
     * Recupere les donnees du dashboard
     */
    async fetchDashboard() {
        const url = `${this.apiBase}/dashboard?region=${this.currentRegion}`;
        const response = await fetch(url);
        const data = await response.json();

        if (data.success) {
            this.cache.dashboard = data.dashboard || data;
            return this.cache.dashboard;
        }

        throw new Error(data.error || 'Erreur recuperation dashboard');
    }

    /**
     * Recupere l'analyse complete d'un materiau
     */
    async fetchAnalysis(materialCode, profile = 'default') {
        const url = `${this.apiBase}/analyze/${materialCode}?region=${this.currentRegion}&profile=${profile}`;
        const response = await fetch(url);
        const data = await response.json();

        if (data.success) {
            return data.analysis || data;
        }

        throw new Error(data.error || 'Erreur analyse materiau');
    }

    /**
     * Compare plusieurs materiaux
     */
    async compareMaterials(materialCodes) {
        const url = `${this.apiBase}/compare`;
        const response = await fetch(url, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                material_codes: materialCodes,
                region: this.currentRegion
            })
        });
        const data = await response.json();

        if (data.success) {
            return data.comparisons;
        }

        throw new Error(data.error || 'Erreur comparaison materiaux');
    }

    /**
     * Recupere les alertes GDELT pour un materiau
     */
    async fetchGDELTAlerts(materialCode = null) {
        let url = `${this.apiBase}/gdelt/alerts`;
        if (materialCode) {
            url = `${this.apiBase}/gdelt/alerts/${materialCode}`;
        }

        try {
            const response = await fetch(url);
            const data = await response.json();

            if (data.success) {
                return data.alerts || [];
            }
            return [];
        } catch (error) {
            console.warn('[FluxManager] Erreur GDELT alerts:', error);
            return [];
        }
    }

    /**
     * Recupere le risque GDELT pour un materiau
     */
    async fetchGDELTRisk(materialCode) {
        const url = `${this.apiBase}/gdelt/risk/${materialCode}`;

        try {
            const response = await fetch(url);
            const data = await response.json();

            if (data.success) {
                return data.risk;
            }
            return null;
        } catch (error) {
            console.warn('[FluxManager] Erreur GDELT risk:', error);
            return null;
        }
    }

    // ============================================================
    // UI HELPERS
    // ============================================================

    /**
     * Affiche/masque le loading overlay
     */
    showLoading(show) {
        const overlay = document.getElementById('loading-overlay');
        if (overlay) {
            overlay.classList.toggle('hidden', !show);
        }
    }

    /**
     * Affiche une erreur
     */
    showError(message) {
        console.error('[FluxManager]', message);
        // TODO: Toast notification
    }

    /**
     * Affiche la modal des alertes
     */
    showAlertsModal() {
        const modal = document.getElementById('alerts-modal');
        if (modal) {
            modal.classList.remove('hidden');

            // Charger le contenu
            if (this.managers.alerts) {
                this.managers.alerts.renderAlertsModal();
            }
        }
    }

    /**
     * Masque la modal des alertes
     */
    hideAlertsModal() {
        const modal = document.getElementById('alerts-modal');
        if (modal) {
            modal.classList.add('hidden');
        }
    }

    /**
     * Met a jour le timestamp de derniere mise a jour
     */
    updateLastUpdateTime() {
        const element = document.getElementById('last-update');
        if (element) {
            const now = new Date();
            const time = now.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' });
            element.textContent = `Derniere mise a jour: ${time}`;
        }
        this.cache.lastUpdate = new Date();
    }

    // ============================================================
    // HELPERS GRAPHIQUES
    // ============================================================

    /**
     * Retourne la couleur selon le niveau de risque
     */
    getRiskColor(score) {
        if (score === null || score === undefined) return '#64748b';  // absent : jamais « Faible »
        if (score >= 75) return '#ef4444'; // critical - rouge
        if (score >= 50) return '#f97316'; // high - orange
        if (score >= 25) return '#eab308'; // moderate - jaune
        return '#22c55e'; // low - vert
    }

    /**
     * Retourne la classe CSS selon le niveau de risque
     */
    getRiskClass(score) {
        if (score === null || score === undefined) return 'unknown';  // absent : jamais « Faible »
        if (score >= 75) return 'critical';
        if (score >= 50) return 'high';
        if (score >= 25) return 'moderate';
        return 'low';
    }

    /**
     * Retourne le label selon le niveau de risque
     */
    getRiskLabel(score) {
        if (score === null || score === undefined) return 'Inconnu';  // absent : jamais « Faible »
        if (score >= 75) return 'Critique';
        if (score >= 50) return 'Eleve';
        if (score >= 25) return 'Modere';
        return 'Faible';
    }

    /**
     * Formate un score pour l'affichage
     */
    formatScore(score) {
        if (score === null || score === undefined) return '--';
        return Math.round(score);
    }

    /**
     * Detruit le manager proprement
     */
    destroy() {
        this.stopAutoRefresh();

        // Detruire les charts
        Object.values(this.charts).forEach(chart => {
            if (chart && chart.destroy) {
                chart.destroy();
            }
        });

        // Nettoyer les sous-managers
        Object.values(this.managers).forEach(manager => {
            if (manager.destroy) {
                manager.destroy();
            }
        });
    }
}

// Export global
window.FluxManager = FluxManager;
