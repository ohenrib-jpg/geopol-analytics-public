/**
 * Cache Manager - Gestion du cache local avec expiration
 * Utilise localStorage avec TTL (Time To Live)
 */

const CacheManager = {
    // Prefix pour eviter les conflits avec d'autres apps
    PREFIX: 'geopol_cache_',

    // Durees de cache par defaut (en minutes)
    DEFAULT_TTL: {
        indices: 5,          // Indices boursiers: 5 min
        commodities: 10,     // Matieres premieres: 10 min
        crypto: 2,           // Crypto: 2 min (volatile)
        macro: 60,           // Indicateurs macro: 1h
        trade: 120,          // Commerce: 2h
        settings: 1440,      // Parametres: 24h
        static: 10080        // Donnees statiques: 7 jours
    },

    /**
     * Stocke une donnee dans le cache
     * @param {string} key - Cle du cache
     * @param {any} data - Donnees a stocker
     * @param {number} ttlMinutes - Duree de vie en minutes
     */
    set(key, data, ttlMinutes = 60) {
        try {
            const cacheKey = this.PREFIX + key;
            const cacheData = {
                data: data,
                timestamp: Date.now(),
                expiry: Date.now() + (ttlMinutes * 60 * 1000)
            };
            localStorage.setItem(cacheKey, JSON.stringify(cacheData));
            return true;
        } catch (e) {
            console.warn('[Cache] Erreur stockage:', e.message);
            // Si quota depasse, nettoyer le cache
            if (e.name === 'QuotaExceededError') {
                this.cleanup();
            }
            return false;
        }
    },

    /**
     * Recupere une donnee du cache
     * @param {string} key - Cle du cache
     * @returns {any|null} - Donnees ou null si expire/absent
     */
    get(key) {
        try {
            const cacheKey = this.PREFIX + key;
            const cached = localStorage.getItem(cacheKey);

            if (!cached) return null;

            const cacheData = JSON.parse(cached);

            // Verifier expiration
            if (Date.now() > cacheData.expiry) {
                localStorage.removeItem(cacheKey);
                return null;
            }

            return cacheData.data;
        } catch (e) {
            console.warn('[Cache] Erreur lecture:', e.message);
            return null;
        }
    },

    /**
     * Recupere avec fallback si cache expire
     * @param {string} key - Cle du cache
     * @param {Function} fetchFn - Fonction pour recuperer les donnees fraiches
     * @param {number} ttlMinutes - Duree de vie
     */
    async getOrFetch(key, fetchFn, ttlMinutes = 60) {
        // Essayer le cache d'abord
        const cached = this.get(key);
        if (cached !== null) {
            console.log(`[Cache] Hit: ${key}`);
            return cached;
        }

        // Sinon, recuperer les donnees fraiches
        console.log(`[Cache] Miss: ${key}, fetching...`);
        try {
            const data = await fetchFn();
            if (data) {
                this.set(key, data, ttlMinutes);
            }
            return data;
        } catch (e) {
            console.error(`[Cache] Fetch error for ${key}:`, e);
            return null;
        }
    },

    /**
     * Invalide une entree du cache
     * @param {string} key - Cle a invalider
     */
    invalidate(key) {
        const cacheKey = this.PREFIX + key;
        localStorage.removeItem(cacheKey);
    },

    /**
     * Invalide toutes les entrees commencant par un prefix
     * @param {string} prefix - Prefix des cles a invalider
     */
    invalidateByPrefix(prefix) {
        const fullPrefix = this.PREFIX + prefix;
        const keysToRemove = [];

        for (let i = 0; i < localStorage.length; i++) {
            const key = localStorage.key(i);
            if (key && key.startsWith(fullPrefix)) {
                keysToRemove.push(key);
            }
        }

        keysToRemove.forEach(key => localStorage.removeItem(key));
        console.log(`[Cache] Invalidated ${keysToRemove.length} entries with prefix: ${prefix}`);
    },

    /**
     * Nettoie les entrees expirees
     */
    cleanup() {
        const keysToRemove = [];
        const now = Date.now();

        for (let i = 0; i < localStorage.length; i++) {
            const key = localStorage.key(i);
            if (key && key.startsWith(this.PREFIX)) {
                try {
                    const cached = JSON.parse(localStorage.getItem(key));
                    if (cached.expiry && now > cached.expiry) {
                        keysToRemove.push(key);
                    }
                } catch (e) {
                    // Entree corrompue, supprimer
                    keysToRemove.push(key);
                }
            }
        }

        keysToRemove.forEach(key => localStorage.removeItem(key));
        console.log(`[Cache] Cleaned ${keysToRemove.length} expired entries`);
    },

    /**
     * Vide tout le cache GEOPOL
     */
    clear() {
        const keysToRemove = [];

        for (let i = 0; i < localStorage.length; i++) {
            const key = localStorage.key(i);
            if (key && key.startsWith(this.PREFIX)) {
                keysToRemove.push(key);
            }
        }

        keysToRemove.forEach(key => localStorage.removeItem(key));
        console.log(`[Cache] Cleared ${keysToRemove.length} entries`);
    },

    /**
     * Retourne les statistiques du cache
     */
    getStats() {
        let totalSize = 0;
        let count = 0;
        let expired = 0;
        const now = Date.now();

        for (let i = 0; i < localStorage.length; i++) {
            const key = localStorage.key(i);
            if (key && key.startsWith(this.PREFIX)) {
                count++;
                const item = localStorage.getItem(key);
                totalSize += item ? item.length : 0;

                try {
                    const cached = JSON.parse(item);
                    if (cached.expiry && now > cached.expiry) {
                        expired++;
                    }
                } catch (e) {}
            }
        }

        return {
            entries: count,
            expired: expired,
            sizeKB: Math.round(totalSize / 1024 * 100) / 100,
            maxSizeKB: 5120 // localStorage limite ~5MB
        };
    }
};

// Nettoyer au demarrage
document.addEventListener('DOMContentLoaded', () => {
    CacheManager.cleanup();
});

// Export pour modules
if (typeof module !== 'undefined' && module.exports) {
    module.exports = CacheManager;
}
