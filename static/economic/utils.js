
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
 * Module utilitaire partage pour le module economique GEOPOL
 * Version 1.0 - Janvier 2026
 *
 * Optimisations:
 * - Cache localStorage avec TTL
 * - Fonctions de formatage centralisees
 * - Gestion des erreurs unifiee
 * - Throttling et debouncing
 */

console.log('[ECO-UTILS] Module utilitaire charge');

// ============================================================================
// CONFIGURATION
// ============================================================================

const EcoConfig = {
    CACHE_PREFIX: 'geopol_eco_',
    CACHE_TTL_DEFAULT: 5 * 60 * 1000,  // 5 minutes par defaut
    CACHE_TTL_LONG: 15 * 60 * 1000,    // 15 minutes pour donnees stables
    CACHE_TTL_SHORT: 60 * 1000,        // 1 minute pour donnees temps reel
    MAX_RETRIES: 3,
    RETRY_DELAY: 1000,
    THROTTLE_DELAY: 2000
};

// ============================================================================
// SYSTEME DE CACHE LOCALSTORAGE
// ============================================================================

const EcoCache = {
    /**
     * Stocke une valeur dans le cache avec TTL
     * @param {string} key - Cle de cache
     * @param {any} data - Donnees a stocker
     * @param {number} ttl - Duree de vie en ms (defaut: 5 min)
     */
    set(key, data, ttl = EcoConfig.CACHE_TTL_DEFAULT) {
        try {
            const cacheKey = EcoConfig.CACHE_PREFIX + key;
            const cacheEntry = {
                data: data,
                timestamp: Date.now(),
                ttl: ttl
            };
            localStorage.setItem(cacheKey, JSON.stringify(cacheEntry));
            console.log(`[CACHE] Set: ${key} (TTL: ${ttl / 1000}s)`);
        } catch (e) {
            console.warn('[CACHE] Erreur stockage:', e.message);
            // Si localStorage est plein, nettoyer les entrees expirees
            this.cleanup();
        }
    },

    /**
     * Recupere une valeur du cache si non expiree
     * @param {string} key - Cle de cache
     * @returns {any|null} Donnees ou null si expire/inexistant
     */
    get(key) {
        try {
            const cacheKey = EcoConfig.CACHE_PREFIX + key;
            const cached = localStorage.getItem(cacheKey);

            if (!cached) return null;

            const entry = JSON.parse(cached);
            const age = Date.now() - entry.timestamp;

            if (age > entry.ttl) {
                localStorage.removeItem(cacheKey);
                console.log(`[CACHE] Expire: ${key}`);
                return null;
            }

            console.log(`[CACHE] Hit: ${key} (age: ${Math.round(age / 1000)}s)`);
            return entry.data;
        } catch (e) {
            console.warn('[CACHE] Erreur lecture:', e.message);
            return null;
        }
    },

    /**
     * Supprime une entree du cache
     * @param {string} key - Cle de cache
     */
    remove(key) {
        const cacheKey = EcoConfig.CACHE_PREFIX + key;
        localStorage.removeItem(cacheKey);
    },

    /**
     * Nettoie les entrees expirees
     */
    cleanup() {
        const prefix = EcoConfig.CACHE_PREFIX;
        const now = Date.now();
        let cleaned = 0;

        for (let i = 0; i < localStorage.length; i++) {
            const key = localStorage.key(i);
            if (key && key.startsWith(prefix)) {
                try {
                    const entry = JSON.parse(localStorage.getItem(key));
                    if (now - entry.timestamp > entry.ttl) {
                        localStorage.removeItem(key);
                        cleaned++;
                    }
                } catch (e) {
                    localStorage.removeItem(key);
                    cleaned++;
                }
            }
        }

        if (cleaned > 0) {
            console.log(`[CACHE] Nettoyage: ${cleaned} entree(s) supprimee(s)`);
        }
    },

    /**
     * Vide tout le cache economique
     */
    clear() {
        const prefix = EcoConfig.CACHE_PREFIX;
        const keysToRemove = [];

        for (let i = 0; i < localStorage.length; i++) {
            const key = localStorage.key(i);
            if (key && key.startsWith(prefix)) {
                keysToRemove.push(key);
            }
        }

        keysToRemove.forEach(key => localStorage.removeItem(key));
        console.log(`[CACHE] Clear: ${keysToRemove.length} entree(s) supprimee(s)`);
    }
};

// ============================================================================
// FONCTIONS DE FORMATAGE UNIFIEES
// ============================================================================

const EcoFormat = {
    /**
     * Formate une valeur monetaire
     * @param {number} value - Valeur
     * @param {number} decimals - Decimales
     * @returns {string} Valeur formatee
     */
    currency(value, decimals = 2) {
        if (value === null || value === undefined || isNaN(value)) return '--';

        if (value >= 1e12) return `$${(value / 1e12).toFixed(decimals)}T`;
        if (value >= 1e9) return `$${(value / 1e9).toFixed(decimals)}B`;
        if (value >= 1e6) return `$${(value / 1e6).toFixed(decimals)}M`;
        if (value >= 1e3) return `$${(value / 1e3).toFixed(decimals)}K`;
        return `$${value.toFixed(decimals)}`;
    },

    /**
     * Formate un pourcentage
     * @param {number} value - Valeur
     * @param {boolean} showSign - Afficher le signe +
     * @returns {string} Pourcentage formate
     */
    percent(value, showSign = true) {
        if (value === null || value === undefined || isNaN(value)) return '--';
        const sign = (showSign && value >= 0) ? '+' : '';
        return `${sign}${value.toFixed(2)}%`;
    },

    /**
     * Formate un nombre avec separateurs
     * @param {number} value - Valeur
     * @returns {string} Nombre formate
     */
    number(value) {
        if (value === null || value === undefined || isNaN(value)) return '--';
        return value.toLocaleString('fr-FR');
    },

    /**
     * Formate une date
     * @param {string|Date} date - Date
     * @param {string} format - Format ('short', 'long', 'time')
     * @returns {string} Date formatee
     */
    date(date, format = 'short') {
        if (!date) return '--';
        const d = new Date(date);
        if (isNaN(d.getTime())) return '--';

        const options = {
            short: { month: 'short', day: 'numeric' },
            long: { year: 'numeric', month: 'long', day: 'numeric' },
            time: { hour: '2-digit', minute: '2-digit' },
            full: { year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }
        };

        return d.toLocaleDateString('fr-FR', options[format] || options.short);
    }
};

// ============================================================================
// GESTION DES APPELS API
// ============================================================================

const EcoAPI = {
    // Stockage des dernieres requetes pour throttling
    _lastRequests: {},

    /**
     * Effectue une requete API avec cache et retry
     * @param {string} endpoint - URL de l'endpoint
     * @param {Object} options - Options (cache, ttl, method, body)
     * @returns {Promise<Object>} Reponse API
     */
    async fetch(endpoint, options = {}) {
        const {
            cache = true,
            ttl = EcoConfig.CACHE_TTL_DEFAULT,
            method = 'GET',
            body = null,
            retries = EcoConfig.MAX_RETRIES
        } = options;

        const cacheKey = `api_${endpoint}_${method}`;

        // Verifier le cache pour les GET
        if (cache && method === 'GET') {
            const cached = EcoCache.get(cacheKey);
            if (cached) {
                return { ...cached, fromCache: true };
            }
        }

        // Effectuer la requete avec retry
        let lastError = null;
        for (let attempt = 1; attempt <= retries; attempt++) {
            try {
                const fetchOptions = {
                    method,
                    headers: { 'Content-Type': 'application/json' }
                };

                if (body && method !== 'GET') {
                    fetchOptions.body = JSON.stringify(body);
                }

                const response = await fetch(endpoint, fetchOptions);

                // Refus d'accès ou de quota : réessayer ne changerait rien
                if ([401, 403, 429].includes(response.status)) {
                    const denied = await response.json().catch(() => ({}));
                    return { success: false, error: denied.error || `HTTP ${response.status}`,
                             code: denied.code, status: response.status, fromCache: false };
                }

                if (!response.ok) {
                    throw new Error(`HTTP ${response.status}`);
                }

                const data = await response.json();

                // Stocker en cache si GET et succes
                if (cache && method === 'GET' && data.success !== false) {
                    EcoCache.set(cacheKey, data, ttl);
                }

                return { ...data, fromCache: false };

            } catch (error) {
                lastError = error;
                console.warn(`[API] Tentative ${attempt}/${retries} echouee: ${endpoint}`, error.message);

                if (attempt < retries) {
                    await new Promise(r => setTimeout(r, EcoConfig.RETRY_DELAY * attempt));
                }
            }
        }

        console.error(`[API] Echec apres ${retries} tentatives: ${endpoint}`);
        return { success: false, error: lastError?.message || 'Erreur inconnue', fromCache: false };
    },

    /**
     * Effectue plusieurs requetes en parallele
     * @param {Array<{endpoint: string, options: Object}>} requests - Liste des requetes
     * @returns {Promise<Array>} Resultats
     */
    async fetchAll(requests) {
        const promises = requests.map(req =>
            this.fetch(req.endpoint, req.options || {})
        );
        return Promise.all(promises);
    },

    /**
     * Requete throttlee (limite le nombre d'appels)
     * @param {string} key - Cle de throttle
     * @param {Function} fn - Fonction a executer
     * @param {number} delay - Delai minimum entre appels
     * @returns {Promise<any>} Resultat ou null si throttle
     */
    async throttled(key, fn, delay = EcoConfig.THROTTLE_DELAY) {
        const now = Date.now();
        const lastRequest = this._lastRequests[key] || 0;

        if (now - lastRequest < delay) {
            console.warn(`[API] Throttle: ${key} (attendre ${delay - (now - lastRequest)}ms)`);
            return null;
        }

        this._lastRequests[key] = now;
        return fn();
    }
};

// ============================================================================
// GESTION DES GRAPHIQUES CENTRALISEE
// ============================================================================

const EcoCharts = {
    // Stockage des instances de graphiques
    _instances: {},
    // Stockage des ResizeObservers (1 seul global)
    _resizeObserver: null,

    /**
     * Initialise le ResizeObserver global
     */
    _initResizeObserver() {
        if (this._resizeObserver) return;

        this._resizeObserver = new ResizeObserver(entries => {
            entries.forEach(entry => {
                const chartKey = entry.target.dataset.chartKey;
                if (chartKey && this._instances[chartKey]) {
                    // Pour Chart.js
                    if (this._instances[chartKey].resize) {
                        this._instances[chartKey].resize();
                    }
                    // Pour Lightweight Charts
                    if (this._instances[chartKey].applyOptions) {
                        const { width, height } = entry.contentRect;
                        this._instances[chartKey].applyOptions({ width, height });
                    }
                }
            });
        });
    },

    /**
     * Cree ou met a jour un graphique Chart.js
     * @param {string} containerId - ID du conteneur canvas
     * @param {string} key - Cle unique du graphique
     * @param {Object} config - Configuration Chart.js
     * @returns {Chart} Instance du graphique
     */
    createChartJS(containerId, key, config) {
        const canvas = document.getElementById(containerId);
        if (!canvas) {
            console.error(`[CHARTS] Canvas ${containerId} non trouve`);
            return null;
        }

        // Detruire l'instance existante
        this.destroy(key);

        const ctx = canvas.getContext('2d');
        const chart = new Chart(ctx, config);

        this._instances[key] = chart;

        // Observer le redimensionnement
        this._initResizeObserver();
        canvas.dataset.chartKey = key;
        this._resizeObserver.observe(canvas.parentElement);

        console.log(`[CHARTS] Chart.js cree: ${key}`);
        return chart;
    },

    /**
     * Detruit un graphique
     * @param {string} key - Cle du graphique
     */
    destroy(key) {
        if (this._instances[key]) {
            if (this._instances[key].destroy) {
                this._instances[key].destroy();  // Chart.js
            }
            if (this._instances[key].remove) {
                this._instances[key].remove();  // Lightweight Charts
            }
            delete this._instances[key];
            console.log(`[CHARTS] Detruit: ${key}`);
        }
    },

    /**
     * Detruit tous les graphiques
     */
    destroyAll() {
        Object.keys(this._instances).forEach(key => this.destroy(key));
        console.log('[CHARTS] Tous les graphiques detruits');
    },

    /**
     * Recupere une instance de graphique
     * @param {string} key - Cle du graphique
     * @returns {Chart|null} Instance ou null
     */
    get(key) {
        return this._instances[key] || null;
    }
};

// ============================================================================
// COMPOSANTS UI REUTILISABLES
// ============================================================================

const EcoUI = {
    /**
     * Affiche un etat de chargement
     * @param {HTMLElement|string} element - Element ou ID
     * @param {string} message - Message de chargement
     */
    showLoading(element, message = 'Chargement...') {
        const el = typeof element === 'string' ? document.getElementById(element) : element;
        if (!el) return;

        el.innerHTML = safeHTML`
            <div class="loading text-center py-8">
                <div class="loading-spinner inline-block w-8 h-8 border-4 border-blue-500 border-t-transparent rounded-full animate-spin mb-4"></div>
                <p class="text-gray-500">${message}</p>
            </div>
        `;
    },

    /**
     * Affiche une erreur
     * @param {HTMLElement|string} element - Element ou ID
     * @param {string} message - Message d'erreur
     * @param {Function} onRetry - Callback de retry (optionnel)
     */
    showError(element, message, onRetry = null) {
        const el = typeof element === 'string' ? document.getElementById(element) : element;
        if (!el) return;

        const retryButton = onRetry ? `
            <button onclick="(${onRetry.toString()})()" class="mt-3 px-4 py-2 bg-red-600 hover:bg-red-700 text-white rounded-lg text-sm transition">
                <i class="fas fa-sync-alt mr-2"></i>Reessayer
            </button>
        ` : '';

        el.innerHTML = safeHTML`
            <div class="error-message p-4 bg-red-50 border border-red-200 rounded-lg">
                <div class="flex items-center">
                    <i class="fas fa-exclamation-circle text-red-500 mr-3 text-xl"></i>
                    <div>
                        <p class="text-red-700 font-medium">Erreur de chargement</p>
                        <p class="text-red-600 text-sm">${message}</p>
                    </div>
                </div>
                ${retryButton}
            </div>
        `;
    },

    /**
     * Affiche un etat vide
     * @param {HTMLElement|string} element - Element ou ID
     * @param {string} message - Message
     * @param {string} icon - Icone FontAwesome
     */
    showEmpty(element, message, icon = 'fa-inbox') {
        const el = typeof element === 'string' ? document.getElementById(element) : element;
        if (!el) return;

        el.innerHTML = safeHTML`
            <div class="empty-state text-center py-8 text-gray-500">
                <i class="fas ${icon} text-4xl mb-4"></i>
                <p>${message}</p>
            </div>
        `;
    },

    /**
     * Cree un indicateur de tendance
     * @param {number} value - Valeur de variation
     * @returns {Object} Classes et icones
     */
    getTrendIndicator(value) {
        if (value > 0) {
            return {
                class: 'trend-up',
                colorClass: 'text-green-500',
                bgClass: 'bg-green-100',
                icon: 'fa-arrow-up',
                symbol: '+'
            };
        } else if (value < 0) {
            return {
                class: 'trend-down',
                colorClass: 'text-red-500',
                bgClass: 'bg-red-100',
                icon: 'fa-arrow-down',
                symbol: ''
            };
        }
        return {
            class: 'trend-neutral',
            colorClass: 'text-gray-500',
            bgClass: 'bg-gray-100',
            icon: 'fa-minus',
            symbol: ''
        };
    }
};

// ============================================================================
// UTILITAIRES DIVERS
// ============================================================================

const EcoUtils = {
    /**
     * Debounce une fonction
     * @param {Function} fn - Fonction a debouncer
     * @param {number} delay - Delai en ms
     * @returns {Function} Fonction debouncee
     */
    debounce(fn, delay = 300) {
        let timeout;
        return function(...args) {
            clearTimeout(timeout);
            timeout = setTimeout(() => fn.apply(this, args), delay);
        };
    },

    /**
     * Throttle une fonction
     * @param {Function} fn - Fonction a throttler
     * @param {number} delay - Delai minimum en ms
     * @returns {Function} Fonction throttlee
     */
    throttle(fn, delay = 1000) {
        let lastCall = 0;
        return function(...args) {
            const now = Date.now();
            if (now - lastCall >= delay) {
                lastCall = now;
                return fn.apply(this, args);
            }
        };
    },

    /**
     * Genere un ID unique
     * @returns {string} ID unique
     */
    generateId() {
        return 'eco_' + Math.random().toString(36).substr(2, 9);
    },

    /**
     * Copie dans le presse-papiers
     * @param {string} text - Texte a copier
     * @returns {Promise<boolean>} Succes
     */
    async copyToClipboard(text) {
        try {
            await navigator.clipboard.writeText(text);
            return true;
        } catch (e) {
            console.error('[UTILS] Erreur copie:', e);
            return false;
        }
    }
};

// ============================================================================
// EXPORT GLOBAL
// ============================================================================

window.EcoUtils = {
    Config: EcoConfig,
    Cache: EcoCache,
    Format: EcoFormat,
    API: EcoAPI,
    Charts: EcoCharts,
    UI: EcoUI,
    Utils: EcoUtils
};

// Exposer les modules directement sur window pour compatibilité watchlist.js etc.
window.EcoAPI    = EcoAPI;
window.EcoConfig = EcoConfig;
window.EcoCache  = EcoCache;
window.EcoFormat = EcoFormat;

// Nettoyage automatique du cache au chargement
EcoCache.cleanup();

console.log('[ECO-UTILS] Module pret');
