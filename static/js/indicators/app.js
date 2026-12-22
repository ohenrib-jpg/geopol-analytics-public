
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
 * Application Principale
 * Orchestration de tous les modules
 */

import { IndicatorsAPI, Utils, eventBus } from './core.js';
import { FranceModule } from './france.js';
import { InternationalModule } from './international.js';
import { MarketsModule } from './markets.js';
import { SettingsModule } from './settings.js';

class IndicatorsApp {
    constructor() {
        this.api = new IndicatorsAPI();
        this.modules = {};
        this.currentTab = 'france';
        this.autoRefreshTimer = null;
    }

    /**
     * Initialise l'application
     */
    async init() {
        console.log('[App] Initializing Indicators App...');

        // Créer les modules
        this.modules = {
            france: new FranceModule(this.api),
            international: new InternationalModule(this.api),
            markets: new MarketsModule(this.api),
            settings: new SettingsModule(this.api)
        };

        // Initialiser le module actuel
        await this.modules[this.currentTab].init();

        // Attacher les événements
        this.attachEvents();

        // Afficher le contenu initial
        await this.switchTab(this.currentTab);

        // Mettre à jour le statut
        this.updateStatus();

        console.log('[App] Initialized successfully');
        Utils.showAlert('Application chargée avec succès', 'success', 3000);
    }

    /**
     * Attache les événements globaux
     */
    attachEvents() {
        // Onglets
        const tabButtons = document.querySelectorAll('.tab-btn');
        tabButtons.forEach(btn => {
            btn.addEventListener('click', () => {
                const tab = btn.dataset.tab;
                this.switchTab(tab);
            });
        });

        // Bouton Actualiser
        const refreshBtn = document.getElementById('refreshBtn');
        if (refreshBtn) {
            refreshBtn.addEventListener('click', () => this.refresh());
        }

        // Bouton Exporter
        const exportBtn = document.getElementById('exportBtn');
        if (exportBtn) {
            exportBtn.addEventListener('click', () => this.export());
        }

        // EventBus
        eventBus.on('tab:switch', (tab) => this.switchTab(tab));
        eventBus.on('data:refresh', () => this.refresh());
    }

    /**
     * Change d'onglet
     */
    async switchTab(tabName) {
        try {
            // Mettre à jour les boutons
            document.querySelectorAll('.tab-btn').forEach(btn => {
                btn.classList.toggle('active', btn.dataset.tab === tabName);
            });

            this.currentTab = tabName;

            // Afficher l'état de chargement
            const content = document.getElementById('indicators-content');
            content.innerHTML = safeHTML`
                <div class="loading-state">
                    <div class="spinner"></div>
                    <p>Chargement...</p>
                </div>
            `;

            // Initialiser le module si nécessaire
            const module = this.modules[tabName];
            if (!module.data) {
                await module.init();
            }

            // Rendre le contenu
            const html = module.render();
            content.innerHTML = html;

            // Post-render pour les modules qui en ont besoin
            if (tabName === 'markets') {
                if (module.renderChart) {
                    await module.renderChart();
                }

                // Setup event listeners pour suivi personnalisé
                if (module.setupEventListeners) {
                    module.setupEventListeners();
                }

                // Attacher event pour changement de période
                const periodSelect = document.getElementById('periodSelect');
                if (periodSelect) {
                    periodSelect.addEventListener('change', (e) => module.changePeriod(e.target.value));
                }
            }

            if (tabName === 'settings' && module.attachEvents) {
                module.attachEvents();
            }

            console.log(`[App] Switched to tab: ${tabName}`);

        } catch (error) {
            console.error('[App] Error switching tab:', error);
            Utils.showAlert(`Erreur lors du chargement de l'onglet ${tabName}`, 'danger');
        }
    }

    /**
     * Rafraîchit les données
     */
    async refresh() {
        try {
            Utils.showAlert('Actualisation des données...', 'info', 2000);

            // Vider le cache
            this.api.clearCache();

            // Rafraîchir le module actuel
            const module = this.modules[this.currentTab];
            const html = await module.refresh();

            const content = document.getElementById('indicators-content');
            content.innerHTML = html;

            // Post-render
            if (this.currentTab === 'markets' && module.renderChart) {
                await module.renderChart();
            }

            if (this.currentTab === 'settings' && module.attachEvents) {
                module.attachEvents();
            }

            this.updateStatus();

            Utils.showAlert('Données actualisées', 'success', 2000);

        } catch (error) {
            console.error('[App] Error refreshing:', error);
            Utils.showAlert('Erreur lors de l\'actualisation', 'danger');
        }
    }

    /**
     * Exporte les données
     */
    async export() {
        try {
            Utils.showAlert('Export en cours...', 'info', 2000);
            await this.api.exportData('json');
            Utils.showAlert('Export réussi', 'success');
        } catch (error) {
            console.error('[App] Error exporting:', error);
            Utils.showAlert('Erreur lors de l\'export', 'danger');
        }
    }

    /**
     * Met à jour le statut
     */
    updateStatus() {
        // Status de connexion
        const statusEl = document.getElementById('connectionStatus');
        if (statusEl) {
            statusEl.textContent = 'Connecté';
        }

        // Dernière mise à jour
        const lastUpdateEl = document.getElementById('lastUpdate');
        if (lastUpdateEl) {
            const now = new Date();
            lastUpdateEl.textContent = `Dernière MAJ: ${now.toLocaleTimeString('fr-FR')}`;
        }

        // Nombre d'indicateurs
        const dataCountEl = document.getElementById('dataCount');
        if (dataCountEl) {
            const module = this.modules[this.currentTab];
            let count = 0;

            if (module.data) {
                if (Array.isArray(module.data)) {
                    count = module.data.length;
                } else if (typeof module.data === 'object') {
                    count = Object.keys(module.data).length;
                }
            }

            dataCountEl.textContent = `${count} indicateurs`;
        }
    }

    /**
     * Configure l'auto-refresh
     */
    setupAutoRefresh(enabled, interval = 300000) {
        if (this.autoRefreshTimer) {
            clearInterval(this.autoRefreshTimer);
            this.autoRefreshTimer = null;
        }

        if (enabled) {
            this.autoRefreshTimer = setInterval(() => {
                console.log('[App] Auto-refresh triggered');
                this.refresh();
            }, interval);

            console.log(`[App] Auto-refresh enabled (${interval / 1000}s)`);
        } else {
            console.log('[App] Auto-refresh disabled');
        }
    }

    /**
     * Détruit l'application
     */
    destroy() {
        if (this.autoRefreshTimer) {
            clearInterval(this.autoRefreshTimer);
        }

        // Détruire les graphiques Chart.js si présents
        Object.values(this.modules).forEach(module => {
            if (module.chart) {
                module.chart.destroy();
            }
        });

        console.log('[App] Destroyed');
    }
}

// Initialiser l'application au chargement de la page
let app = null;

document.addEventListener('DOMContentLoaded', async () => {
    try {
        app = new IndicatorsApp();
        await app.init();

        // Rendre l'app accessible globalement pour debug
        window.indicatorsApp = app;
    } catch (error) {
        console.error('[App] Fatal error during initialization:', error);
        Utils.showAlert('Erreur fatale lors de l\'initialisation', 'danger');
    }
});

// Cleanup au déchargement
window.addEventListener('beforeunload', () => {
    if (app) {
        app.destroy();
    }
});

export default IndicatorsApp;
