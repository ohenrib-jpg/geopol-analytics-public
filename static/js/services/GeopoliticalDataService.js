/**
 * Service de gestion des données avec cache intelligent et requêtes asynchrones
 */
class GeopoliticalDataService {
    constructor() {
        this.baseUrl = '/demographic/api';
        this.cache = new Map();
        this.pendingRequests = new Map();
        this.updateQueue = [];
        this.isUpdating = false;

        // Configuration
        this.cacheTTL = 5 * 60 * 1000; // 5 minutes
        this.maxConcurrentRequests = 3;
        this.retryAttempts = 3;

        // Métriques
        this.metrics = {
            cacheHits: 0,
            cacheMisses: 0,
            apiCalls: 0,
            errors: 0
        };

        // Initialiser le cache
        this._initCache();
    }

    // === Méthodes principales ===

    async fetchCountries() {
        const cacheKey = 'countries';
        const cached = this._getFromCache(cacheKey);
        if (cached) return cached;

        return this._fetchWithCache('/countries', cacheKey);
    }

    async fetchIndicators() {
        const cacheKey = 'indicators';
        const cached = this._getFromCache(cacheKey);
        if (cached) return cached;

        return this._fetchWithCache('/indicators', cacheKey);
    }

    async fetchCountryData(countryCode, year = null) {
        const cacheKey = `country_${countryCode}_${year || 'latest'}`;
        const cached = this._getFromCache(cacheKey);
        if (cached) return cached;

        const url = year ?
            `/country/${countryCode}?year=${year}` :
            `/country/${countryCode}`;

        return this._fetchWithCache(url, cacheKey);
    }

    async compareIndicator(indicatorId, countryCodes, options = {}) {
        const { startYear, endYear, normalize = true } = options;
        const cacheKey = `compare_${indicatorId}_${countryCodes.join('_')}_${startYear || 'all'}`;

        const cached = this._getFromCache(cacheKey);
        if (cached) return cached;

        const params = new URLSearchParams();
        params.append('countries', countryCodes.join(','));
        if (startYear) params.append('start_year', startYear);
        if (endYear) params.append('end_year', endYear);

        const url = `/indicator/${indicatorId}/comparison?${params.toString()}`;
        const data = await this._fetchWithCache(url, cacheKey);

        if (normalize && data.success) {
            data.normalized = this._normalizeComparisonData(data.data, indicatorId);
        }

        return data;
    }

    async fetchGeopoliticalProfile(countryCode) {
        const cacheKey = `profile_${countryCode}`;
        const cached = this._getFromCache(cacheKey);
        if (cached) return cached;

        // Récupérer tous les indicateurs disponibles pour ce pays
        const [countryData, indicators] = await Promise.all([
            this.fetchCountryData(countryCode),
            this.fetchIndicators()
        ]);

        if (!countryData.success || !indicators.success) {
            throw new Error('Failed to fetch profile data');
        }

        // Construire le profil stratégique
        const profile = this._buildGeopoliticalProfile(countryCode, countryData.data, indicators.indicators);
        this._saveToCache(cacheKey, profile);

        return profile;
    }

    // === Méthodes de cache ===

    _initCache() {
        // Restaurer depuis localStorage si disponible
        try {
            const saved = localStorage.getItem('geopolitical_cache');
            if (saved) {
                const parsed = JSON.parse(saved);
                parsed.forEach(([key, { data, timestamp }]) => {
                    if (Date.now() - timestamp < this.cacheTTL) {
                        this.cache.set(key, data);
                    }
                });
            }
        } catch (e) {
            console.warn('Cache restoration failed:', e);
        }

        // Nettoyage périodique
        setInterval(() => this._cleanupCache(), this.cacheTTL);
    }

    _getFromCache(key) {
        const cached = this.cache.get(key);
        if (cached) {
            this.metrics.cacheHits++;
            return cached;
        }
        this.metrics.cacheMisses++;
        return null;
    }

    _saveToCache(key, data) {
        this.cache.set(key, data);

        // Sauvegarder dans localStorage (limité aux données importantes)
        if (key.startsWith('countries') || key.startsWith('indicators') || key.startsWith('profile_')) {
            this._persistCache();
        }
    }

    async _fetchWithCache(url, cacheKey) {
        // Gérer les requêtes en cours
        if (this.pendingRequests.has(cacheKey)) {
            return this.pendingRequests.get(cacheKey);
        }

        const request = this._makeRequest(url)
            .then(data => {
                this._saveToCache(cacheKey, data);
                this.pendingRequests.delete(cacheKey);
                return data;
            })
            .catch(error => {
                this.pendingRequests.delete(cacheKey);
                this.metrics.errors++;
                throw error;
            });

        this.pendingRequests.set(cacheKey, request);
        this.metrics.apiCalls++;

        return request;
    }

    async _makeRequest(url) {
        let lastError;

        for (let attempt = 0; attempt < this.retryAttempts; attempt++) {
            try {
                const response = await fetch(`${this.baseUrl}${url}`);

                if (!response.ok) {
                    throw new Error(`HTTP ${response.status}`);
                }

                const data = await response.json();

                if (!data.success) {
                    throw new Error(data.error || 'API returned unsuccessful');
                }

                return data;
            } catch (error) {
                lastError = error;
                if (attempt < this.retryAttempts - 1) {
                    // Attente exponentielle
                    await new Promise(resolve =>
                        setTimeout(resolve, Math.pow(2, attempt) * 1000)
                    );
                }
            }
        }

        throw lastError;
    }

    // === Méthodes de normalisation ===

    _normalizeComparisonData(rawData, indicatorId) {
        // Normaliser les valeurs pour comparaison (0-100)
        const allValues = Object.values(rawData)
            .flatMap(country => country.data.map(d => d.value))
            .filter(v => v != null);

        if (allValues.length === 0) return rawData;

        const min = Math.min(...allValues);
        const max = Math.max(...allValues);
        const range = max - min || 1;

        const normalized = {};
        Object.entries(rawData).forEach(([countryCode, countryData]) => {
            normalized[countryCode] = {
                ...countryData,
                normalizedData: countryData.data.map(point => ({
                    ...point,
                    normalizedValue: ((point.value - min) / range) * 100
                }))
            };
        });

        return normalized;
    }

    _buildGeopoliticalProfile(countryCode, countryData, allIndicators) {
        // Construire un profil stratégique complet
        const profile = {
            countryCode,
            strategicCategories: {},
            strengths: [],
            weaknesses: [],
            trends: [],
            lastUpdated: new Date().toISOString()
        };

        // Analyser par catégorie stratégique
        Object.entries(countryData).forEach(([category, indicators]) => {
            if (!indicators || indicators.length === 0) return;

            const unifiedIndicators = indicators.map(ind => new UnifiedIndicator(ind));

            profile.strategicCategories[category] = {
                count: unifiedIndicators.length,
                indicators: unifiedIndicators,
                averageWeight: unifiedIndicators.reduce((sum, ind) =>
                    sum + ind.geopoliticalWeight, 0) / unifiedIndicators.length,
                latestYear: Math.max(...unifiedIndicators.map(ind => ind.year))
            };

            // Identifier forces/faiblesses
            unifiedIndicators.forEach(indicator => {
                // Logique d'analyse simplifiée
                if (indicator.geopoliticalWeight > 0.7) {
                    profile.strengths.push({
                        indicator: indicator.name,
                        value: indicator.formatValue(),
                        weight: indicator.geopoliticalWeight
                    });
                }
            });
        });

        // Limiter les listes
        profile.strengths = profile.strengths.slice(0, 5);
        profile.weaknesses = profile.weaknesses.slice(0, 5);

        return profile;
    }

    // === Gestion des mises à jour ===

    scheduleBackgroundUpdates() {
        // Mettre à jour les données en arrière-plan
        if (this.isUpdating) return;

        this.isUpdating = true;

        // Mise à jour des données prioritaires
        this._updatePriorityData().finally(() => {
            this.isUpdating = false;

            // Planifier la prochaine mise à jour
            setTimeout(() => this.scheduleBackgroundUpdates(), 30 * 60 * 1000); // 30 minutes
        });
    }

    async _updatePriorityData() {
        const updateTasks = [];

        // 1. Mettre à jour les indicateurs essentiels
        const essentialIndicators = ['demo_pjan', 'NY.GDP.MKTP.CD'];
        essentialIndicators.forEach(indicator => {
            updateTasks.push(
                this.compareIndicator(indicator, ['FR', 'DE', 'ES', 'IT', 'UK'], { normalize: false })
                    .catch(e => console.warn(`Failed to update ${indicator}:`, e))
            );
        });

        // 2. Mettre à jour les profils des pays clés
        const keyCountries = ['FR', 'DE', 'ES', 'IT', 'UK', 'US', 'CN', 'RU'];
        keyCountries.forEach(country => {
            updateTasks.push(
                this.fetchCountryData(country)
                    .catch(e => console.warn(`Failed to update ${country}:`, e))
            );
        });

        await Promise.allSettled(updateTasks);
        console.log('Background update completed');
    }

    // === Utilitaires ===

    getMetrics() {
        return { ...this.metrics };
    }

    clearCache() {
        this.cache.clear();
        localStorage.removeItem('geopolitical_cache');
    }

    _persistCache() {
        try {
            const toPersist = Array.from(this.cache.entries())
                .map(([key, data]) => [key, { data, timestamp: Date.now() }])
                .filter(([key]) => key.startsWith('countries') || key.startsWith('indicators'));

            localStorage.setItem('geopolitical_cache', JSON.stringify(toPersist));
        } catch (e) {
            console.warn('Cache persistence failed:', e);
        }
    }

    _cleanupCache() {
        const now = Date.now();
        for (const [key, data] of this.cache.entries()) {
            // Supprimer les entrées expirées (sauf persistantes)
            if (!key.startsWith('countries') && !key.startsWith('indicators')) {
                this.cache.delete(key);
            }
        }
    }
}

// Export pour modules ES6
if (typeof module !== 'undefined') {
    module.exports = GeopoliticalDataService;
}

// Export global pour navigateur
if (typeof window !== 'undefined') {
    window.GeopoliticalDataService = GeopoliticalDataService;
}