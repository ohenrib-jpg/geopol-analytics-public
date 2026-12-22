/**
 * DASHBOARD ÉCONOMIQUE UNIFIÉ - GEOPOL ANALYTICS
 * Point d'entrée principal avec lazy loading des modules
 *
 * Build: npm run build
 * Dev: npm run dev
 */

// Import des utilitaires (toujours chargés)
import { escapeHtml, safeHTML, debounce } from './modules/utils.js';

// ============================================================================
// ÉTAT GLOBAL
// ============================================================================

const state = {
    currentTab: 'france',
    modules: {},
    initialized: false,
    refreshIntervalId: null
};

// ============================================================================
// LAZY LOADING DES MODULES
// ============================================================================

/**
 * Charge un module à la demande
 * @param {string} moduleName - Nom du module
 * @returns {Promise<object>} Module chargé
 */
async function loadModule(moduleName) {
    if (state.modules[moduleName]) {
        return state.modules[moduleName];
    }

    console.log(`📦 Chargement du module: ${moduleName}`);

    try {
        let module;

        switch (moduleName) {
            case 'france':
                module = await import('./modules/france.js');
                break;
            case 'international':
                module = await import('./modules/international.js');
                break;
            case 'stocks':
                module = await import('./modules/stocks.js');
                break;
            case 'trade':
                module = await import('./modules/trade.js');
                break;
            case 'crypto':
                module = await import('./modules/crypto.js');
                break;
            default:
                throw new Error(`Module inconnu: ${moduleName}`);
        }

        state.modules[moduleName] = module.default || module;
        console.log(`✅ Module ${moduleName} chargé`);

        return state.modules[moduleName];
    } catch (error) {
        console.error(`❌ Erreur chargement module ${moduleName}:`, error);
        throw error;
    }
}

// ============================================================================
// GESTION DES ONGLETS
// ============================================================================

/**
 * Change d'onglet et charge les données correspondantes
 * @param {string} tabName - Nom de l'onglet
 */
export async function switchTab(tabName) {
    // Mettre à jour l'UI des onglets
    document.querySelectorAll('.tab-content').forEach(content => {
        content.classList.add('hidden');
        content.classList.remove('active');
    });

    document.querySelectorAll('.tab-button').forEach(button => {
        button.classList.remove('active');
    });

    const contentEl = document.getElementById(`content-${tabName}`);
    const tabEl = document.getElementById(`tab-${tabName}`);

    if (contentEl) {
        contentEl.classList.remove('hidden');
        contentEl.classList.add('active');
    }

    if (tabEl) {
        tabEl.classList.add('active');
    }

    state.currentTab = tabName;

    // Charger le module et les données
    try {
        const module = await loadModule(tabName);

        if (module.init && !module._initialized) {
            module.init();
            module._initialized = true;
        }

        // Charger les données
        switch (tabName) {
            case 'france':
                await module.loadFranceData();
                break;
            case 'international':
                await module.loadInternationalData();
                break;
            case 'stocks':
                await module.loadStocksData();
                break;
            case 'trade':
                await module.loadTradeData();
                break;
            case 'crypto':
                await module.loadCryptoData();
                break;
        }
    } catch (error) {
        console.error(`Erreur switch tab ${tabName}:`, error);
    }
}

// ============================================================================
// RAFRAÎCHISSEMENT
// ============================================================================

/**
 * Rafraîchit les données de l'onglet courant
 */
export async function refreshCurrentTab() {
    const module = state.modules[state.currentTab];
    if (module && module.refresh) {
        module.refresh();
    }
}

/**
 * Active/désactive le rafraîchissement automatique
 * @param {boolean} enabled - Activer ou non
 * @param {number} intervalMs - Intervalle en millisecondes
 */
export function setAutoRefresh(enabled, intervalMs = 60000) {
    if (state.refreshIntervalId) {
        clearInterval(state.refreshIntervalId);
        state.refreshIntervalId = null;
    }

    if (enabled) {
        state.refreshIntervalId = setInterval(refreshCurrentTab, intervalMs);
        console.log(`🔄 Auto-refresh activé (${intervalMs / 1000}s)`);
    } else {
        console.log('🔄 Auto-refresh désactivé');
    }
}

// ============================================================================
// INITIALISATION
// ============================================================================

/**
 * Initialise le dashboard économique
 */
async function initDashboard() {
    if (state.initialized) return;

    console.log('🚀 Initialisation Dashboard Économique...');

    // Attacher les event listeners aux onglets
    document.querySelectorAll('.tab-button').forEach(button => {
        button.addEventListener('click', (e) => {
            const tabName = button.id.replace('tab-', '');
            switchTab(tabName);
        });
    });

    // Bouton de rafraîchissement global
    const refreshBtn = document.getElementById('refreshButton');
    if (refreshBtn) {
        refreshBtn.addEventListener('click', debounce(refreshCurrentTab, 500));
    }

    // Charger l'onglet initial
    const initialTab = document.querySelector('.tab-button.active');
    const tabName = initialTab ? initialTab.id.replace('tab-', '') : 'france';

    await switchTab(tabName);

    state.initialized = true;
    console.log('✅ Dashboard Économique initialisé');
}

// ============================================================================
// API GLOBALE
// ============================================================================

// Exposer l'API pour les appels depuis le HTML
window.EconomicDashboard = {
    switchTab,
    refreshCurrentTab,
    setAutoRefresh,

    // Accès aux modules (chargés à la demande)
    get france() { return state.modules.france; },
    get international() { return state.modules.international; },
    get stocks() { return state.modules.stocks; },
    get trade() { return state.modules.trade; },
    get crypto() { return state.modules.crypto; },

    // État
    get currentTab() { return state.currentTab; },
    get isInitialized() { return state.initialized; }
};

// Fonctions globales pour compatibilité avec le code existant
window.switchTab = switchTab;
window.refreshFranceData = () => state.modules.france?.refresh();
window.loadFranceData = () => state.modules.france?.loadFranceData();

// ============================================================================
// DÉMARRAGE
// ============================================================================

// Initialisation au chargement du DOM
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initDashboard);
} else {
    initDashboard();
}

console.log('📊 economic-main.js chargé');
