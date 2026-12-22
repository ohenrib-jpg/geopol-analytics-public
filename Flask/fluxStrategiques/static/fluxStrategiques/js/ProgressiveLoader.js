/**
 * ProgressiveLoader - Chargement progressif des données par tier
 * Phase 2 : Optimisation FluxStrategiques
 *
 * Fonctionnalites :
 * - Chargement par niveau de priorite (Tier 1 → 2 → 3)
 * - Mise a jour progressive de l'UI
 * - Indicateurs de fraicheur des donnees
 * - Gestion des timeouts par tier
 */

import * as api from '../api.js';

// Configuration des tiers
const TIER_CONFIG = {
    tier1: {
        name: 'Temps reel',
        timeout: 5000,  // 5 secondes
        apis: ['gdelt', 'yfinance', 'alpha_vantage'],
        color: '#22c55e',  // vert
        icon: 'fa-bolt'
    },
    tier2: {
        name: 'Economique',
        timeout: 10000,  // 10 secondes
        apis: ['fred', 'akshare'],
        color: '#3b82f6',  // bleu
        icon: 'fa-chart-line'
    },
    tier3: {
        name: 'Structurel',
        timeout: 15000,  // 15 secondes
        apis: ['world_bank', 'eurostat', 'comtrade'],
        color: '#8b5cf6',  // violet
        icon: 'fa-database'
    }
};

/**
 * Etat du chargement progressif
 */
class LoadingState {
    constructor() {
        this.tiers = {
            tier1: { loaded: false, loading: false, data: null, error: null },
            tier2: { loaded: false, loading: false, data: null, error: null },
            tier3: { loaded: false, loading: false, data: null, error: null }
        };
        this.freshness = {};
        this.listeners = [];
    }

    setTierLoading(tier, loading) {
        this.tiers[tier].loading = loading;
        this.notify();
    }

    setTierData(tier, data, freshness = null) {
        this.tiers[tier].loaded = true;
        this.tiers[tier].loading = false;
        this.tiers[tier].data = data;
        if (freshness) {
            this.freshness[tier] = freshness;
        }
        this.notify();
    }

    setTierError(tier, error) {
        this.tiers[tier].loading = false;
        this.tiers[tier].error = error;
        this.notify();
    }

    subscribe(listener) {
        this.listeners.push(listener);
        return () => {
            this.listeners = this.listeners.filter(l => l !== listener);
        };
    }

    notify() {
        this.listeners.forEach(listener => listener(this));
    }

    get isFullyLoaded() {
        return Object.values(this.tiers).every(t => t.loaded || t.error);
    }

    get hasAnyData() {
        return Object.values(this.tiers).some(t => t.data !== null);
    }
}

/**
 * Charge les donnees du dashboard de maniere progressive
 * @param {string} region - Region pour le dashboard
 * @param {function} onUpdate - Callback appele a chaque mise a jour
 * @returns {Promise<object>} Donnees completes du dashboard
 */
export async function loadDashboardProgressive(region, onUpdate) {
    const state = new LoadingState();

    // S'abonner aux mises a jour
    if (onUpdate) {
        state.subscribe(onUpdate);
    }

    // 1. Essayer de charger depuis le cache d'abord
    try {
        const cached = await api.getDashboardCached(region);
        if (cached && cached.success && cached.data) {
            state.setTierData('cached', cached.data, cached.freshness);
            onUpdate && onUpdate(state, 'cached', cached.data);
        }
    } catch (e) {
        console.log('Pas de cache disponible');
    }

    // 2. Charger progressivement par tier
    const loadTier = async (tierKey, endpoint) => {
        state.setTierLoading(tierKey, true);
        try {
            const result = await api.getDashboardTier(region, tierKey);
            if (result && result.success) {
                state.setTierData(tierKey, result.data, result.freshness);
                return result.data;
            }
            return null;
        } catch (error) {
            console.error(`Erreur chargement ${tierKey}:`, error);
            state.setTierError(tierKey, error.message);
            return null;
        }
    };

    // Charger tier 1 en premier (priorite max)
    await loadTier('tier1');

    // Charger tier 2 et tier 3 en parallele
    await Promise.all([
        loadTier('tier2'),
        loadTier('tier3')
    ]);

    return state;
}

/**
 * Cree un indicateur de progression pour les tiers
 * @param {LoadingState} state - Etat du chargement
 * @returns {HTMLElement}
 */
export function createProgressIndicator(state) {
    const container = document.createElement('div');
    container.className = 'flux-progress-indicator';
    container.innerHTML = `
        <div class="flex items-center gap-4 p-3 bg-slate-800/50 rounded-lg">
            ${Object.entries(TIER_CONFIG).map(([key, config]) => `
                <div class="flex items-center gap-2" data-tier="${key}">
                    <i class="fas ${config.icon}" style="color: ${config.color}"></i>
                    <span class="text-sm text-slate-400">${config.name}</span>
                    <span class="tier-status">
                        <i class="fas fa-circle-notch fa-spin text-slate-500"></i>
                    </span>
                </div>
            `).join('')}
        </div>
    `;

    return container;
}

/**
 * Met a jour l'indicateur de progression
 * @param {HTMLElement} indicator - Element indicateur
 * @param {LoadingState} state - Etat du chargement
 */
export function updateProgressIndicator(indicator, state) {
    Object.entries(state.tiers).forEach(([tier, tierState]) => {
        const tierElement = indicator.querySelector(`[data-tier="${tier}"]`);
        if (!tierElement) return;

        const statusElement = tierElement.querySelector('.tier-status');
        if (!statusElement) return;

        if (tierState.loaded) {
            statusElement.innerHTML = '<i class="fas fa-check-circle text-green-500"></i>';
        } else if (tierState.loading) {
            statusElement.innerHTML = '<i class="fas fa-circle-notch fa-spin text-amber-500"></i>';
        } else if (tierState.error) {
            statusElement.innerHTML = '<i class="fas fa-exclamation-circle text-red-500"></i>';
        }
    });
}

/**
 * Cree un badge de fraicheur pour une donnee
 * @param {object} freshness - Info de fraicheur {age_seconds, label, api_source}
 * @returns {string} HTML du badge
 */
export function createFreshnessBadge(freshness) {
    if (!freshness) return '';

    const age = freshness.age_seconds || 0;
    let color, icon;

    if (age < 300) {
        // < 5 min = temps reel
        color = '#22c55e';
        icon = 'fa-bolt';
    } else if (age < 3600) {
        // < 1h = recent
        color = '#3b82f6';
        icon = 'fa-clock';
    } else if (age < 86400) {
        // < 24h = aujourd'hui
        color = '#f59e0b';
        icon = 'fa-calendar-day';
    } else {
        // > 24h = ancien
        color = '#6b7280';
        icon = 'fa-calendar';
    }

    return `
        <span class="flux-freshness-badge inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs"
              style="background-color: ${color}20; color: ${color}"
              title="Source: ${freshness.api_source || 'inconnu'}">
            <i class="fas ${icon}"></i>
            ${freshness.label || formatAge(age)}
        </span>
    `;
}

/**
 * Formate un age en secondes en label lisible
 * @param {number} seconds
 * @returns {string}
 */
function formatAge(seconds) {
    if (seconds < 60) return 'Temps reel';
    if (seconds < 3600) return `${Math.floor(seconds / 60)} min`;
    if (seconds < 86400) return `${Math.floor(seconds / 3600)} h`;
    return `${Math.floor(seconds / 86400)} j`;
}

/**
 * Cree un squelette de chargement pour les materiaux
 * @param {number} count - Nombre de squelettes
 * @returns {string} HTML des squelettes
 */
export function createMaterialSkeletons(count = 14) {
    return Array(count).fill(0).map(() => `
        <div class="flux-material-card flux-material-card--skeleton animate-pulse">
            <div class="border rounded-lg p-4 bg-slate-800/50 border-slate-700">
                <div class="flex justify-between items-start mb-3">
                    <div>
                        <div class="h-5 w-24 bg-slate-700 rounded mb-2"></div>
                        <div class="h-3 w-16 bg-slate-700 rounded"></div>
                    </div>
                    <div class="h-10 w-10 bg-slate-700 rounded"></div>
                </div>
                <div class="mt-3 space-y-2">
                    <div class="h-3 w-full bg-slate-700 rounded"></div>
                    <div class="h-3 w-3/4 bg-slate-700 rounded"></div>
                </div>
                <div class="mt-4 h-9 bg-slate-700 rounded"></div>
            </div>
        </div>
    `).join('');
}

/**
 * Fusionne les donnees de plusieurs tiers
 * @param {object} tier1Data
 * @param {object} tier2Data
 * @param {object} tier3Data
 * @returns {object} Donnees fusionnees
 */
export function mergeTierData(tier1Data, tier2Data, tier3Data) {
    const merged = {
        materials: {},
        summary: {},
        freshness: {}
    };

    // Fusionner les materiaux de chaque tier
    [tier1Data, tier2Data, tier3Data].forEach((tierData, index) => {
        if (!tierData || !tierData.materials) return;

        Object.entries(tierData.materials).forEach(([code, data]) => {
            if (!merged.materials[code]) {
                merged.materials[code] = { code, indicators: {} };
            }
            // Fusionner les indicateurs
            Object.assign(merged.materials[code], data);
            if (data.indicators) {
                Object.assign(merged.materials[code].indicators, data.indicators);
            }
        });

        // Mettre a jour la fraicheur
        if (tierData.freshness) {
            merged.freshness[`tier${index + 1}`] = tierData.freshness;
        }
    });

    return merged;
}

export default {
    loadDashboardProgressive,
    createProgressIndicator,
    updateProgressIndicator,
    createFreshnessBadge,
    createMaterialSkeletons,
    mergeTierData,
    LoadingState,
    TIER_CONFIG
};
