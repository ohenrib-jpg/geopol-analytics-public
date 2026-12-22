/**
 * Module Core - Variables globales, securite, gestion des onglets
 * Economic Dashboard - GEOPOL Analytics
 */

// ============================================================================
// VARIABLES GLOBALES (exportees)
// ============================================================================

window.EconomicDashboard = window.EconomicDashboard || {};

const EcoCore = {
    // Instances des graphiques
    charts: {
        france: null,
        international: null,
        trade: null,
        crypto: null,
        mainIndex: null
    },

    // Stockage des series d'indicateurs
    chartSeries: {
        france: { main: null, sma20: null, sma50: null, ema: null },
        international: { main: null, sma20: null, ema: null },
        trade: { main: null },
        crypto: { main: null },
        mainIndex: { main: null }
    },

    // Stockage des donnees brutes pour recalcul
    chartData: {
        france: null,
        international: null,
        trade: null,
        crypto: null,
        mainIndex: null
    },

    // Etat du dashboard
    currentTab: 'france',
    userSectors: [],
    refreshIntervalId: null,
    dashboardDataLoaded: false
};

// Exporter pour les autres modules
window.EconomicDashboard.Core = EcoCore;

// ============================================================================
// SECURITE : ECHAPPEMENT HTML
// ============================================================================

/**
 * Echappe les caracteres speciaux HTML pour prevenir les injections XSS
 * @param {string} text - Texte a echapper
 * @returns {string} Texte echappe
 */
function escapeHtml(text) {
    if (typeof text !== 'string') return text;
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

/**
 * Fonction securisee pour generer du HTML avec echappement automatique
 * @param {TemplateStringsArray} strings - Parties statiques du template
 * @param {...any} values - Valeurs dynamiques a echapper
 * @returns {string} HTML securise
 */
function safeHTML(strings, ...values) {
    return strings.reduce((result, str, i) => {
        const value = values[i] !== undefined ? escapeHtml(String(values[i])) : '';
        return result + str + value;
    }, '');
}

// Exporter les fonctions de securite
window.escapeHtml = escapeHtml;
window.safeHTML = safeHTML;

// ============================================================================
// GESTION DES ONGLETS
// ============================================================================

function switchTab(tabName) {
    // Masquer tous les contenus
    document.querySelectorAll('.tab-content').forEach(content => {
        content.classList.add('hidden');
        content.classList.remove('active');
    });

    // Desactiver tous les boutons
    document.querySelectorAll('.tab-button').forEach(button => {
        button.classList.remove('active');
    });

    // Activer l'onglet selectionne
    const contentEl = document.getElementById(`content-${tabName}`);
    const tabEl = document.getElementById(`tab-${tabName}`);

    if (contentEl) {
        contentEl.classList.remove('hidden');
        contentEl.classList.add('active');
    }
    if (tabEl) {
        tabEl.classList.add('active');
    }

    EcoCore.currentTab = tabName;

    // Charger les donnees specifiques a l'onglet
    switch (tabName) {
        case 'france':
            if (typeof loadFranceData === 'function') loadFranceData();
            break;
        case 'international':
            if (typeof loadInternationalData === 'function') loadInternationalData();
            break;
        case 'stocks':
            if (typeof loadStocksData === 'function') loadStocksData();
            break;
        case 'trade':
            if (typeof loadTradeData === 'function') loadTradeData();
            break;
        case 'crypto':
            if (typeof loadCryptoData === 'function') loadCryptoData();
            break;
        case 'settings':
            if (typeof loadSettings === 'function') loadSettings();
            break;
    }

    console.log(`[Tab] Active: ${tabName}`);
}

// Exporter
window.switchTab = switchTab;

// ============================================================================
// INITIALISATION DU DASHBOARD
// ============================================================================

function initDashboard() {
    console.log('[Dashboard] Initialisation...');

    // Charger l'onglet par defaut
    switchTab('france');

    // Configurer le rafraichissement automatique
    const refreshInterval = document.getElementById('refreshInterval');
    if (refreshInterval) {
        refreshInterval.addEventListener('change', (e) => {
            const interval = parseInt(e.target.value);

            if (EcoCore.refreshIntervalId) {
                clearInterval(EcoCore.refreshIntervalId);
                EcoCore.refreshIntervalId = null;
            }

            if (interval > 0) {
                EcoCore.refreshIntervalId = setInterval(() => {
                    console.log('[Auto] Rafraichissement...');
                    switch (EcoCore.currentTab) {
                        case 'france':
                            if (typeof loadFranceData === 'function') loadFranceData();
                            break;
                        case 'international':
                            if (typeof loadInternationalData === 'function') loadInternationalData();
                            break;
                        case 'stocks':
                            if (typeof loadStocksData === 'function') loadStocksData();
                            break;
                    }
                }, interval * 1000);
                console.log(`[Auto] Active (${interval}s)`);
            }
        });
    }

    console.log('[Dashboard] Initialise');
}

// Initialisation au chargement du DOM
document.addEventListener('DOMContentLoaded', () => {
    // Attendre que tous les modules soient charges
    setTimeout(initDashboard, 100);
});

// Export pour modules ES6
if (typeof module !== 'undefined' && module.exports) {
    module.exports = { EcoCore, escapeHtml, safeHTML, switchTab };
}
