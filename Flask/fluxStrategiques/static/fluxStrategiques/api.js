// API client centralisé pour le module FluxStrategiques
// Interdiction d'utiliser fetch() ailleurs dans le code

const API_BASE = '/flux-strategiques/api';

/**
 * Effectue une requête GET vers l'API FluxStrategiques
 * @param {string} path - Chemin de l'endpoint (sans le préfixe /flux-strategiques/api)
 * @returns {Promise<any>} Données JSON ou erreur
 */
export async function apiGet(path) {
    const url = `${API_BASE}${path.startsWith('/') ? path : '/' + path}`;
    const response = await fetch(url);
    if (!response.ok) {
        throw new Error(`API error ${response.status}: ${path}`);
    }
    return await response.json();
}

/**
 * Effectue une requête POST vers l'API FluxStrategiques
 * @param {string} path - Chemin de l'endpoint
 * @param {object} data - Données à envoyer (seront converties en JSON)
 * @returns {Promise<any>} Données JSON ou erreur
 */
export async function apiPost(path, data) {
    const url = `${API_BASE}${path.startsWith('/') ? path : '/' + path}`;
    const response = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data)
    });
    if (!response.ok) {
        throw new Error(`API error ${response.status}: ${path}`);
    }
    return await response.json();
}

// Endpoints spécifiques pour une utilisation plus intuitive

/**
 * Récupère les informations de base d'un matériau
 * @param {string} materialCode - Code du matériau (ex: 'NEODYMIUM')
 * @returns {Promise<object>} Informations du matériau
 */
export async function getMaterial(materialCode) {
    return apiGet(`/materials/${materialCode}`);
}

/**
 * Récupère le score de risque et les indicateurs d'un matériau
 * @param {string} materialCode - Code du matériau
 * @param {string} region - Région (défaut: 'EU27')
 * @returns {Promise<object>} Analyse de risque
 */
export async function getMaterialRisk(materialCode, region = 'EU27') {
    return apiGet(`/materials/${materialCode}/risk?region=${encodeURIComponent(region)}`);
}

/**
 * Récupère les données GDELT pour un matériau (articles et métriques)
 * @param {string} materialCode - Code du matériau
 * @param {object} options - Options
 * @param {number} options.days - Nombre de jours (défaut: 30)
 * @param {number} options.maxResults - Nombre max de résultats (défaut: 50)
 * @returns {Promise<object>} Articles et métriques GDELT
 */
export async function getGdeltData(materialCode, options = {}) {
    const { days = 30, maxResults = 50 } = options;
    return apiGet(`/gdelt/${materialCode}?days=${days}&max_results=${maxResults}`);
}

/**
 * Récupère le score de risque géopolitique GDELT
 * @param {string} materialCode - Code du matériau
 * @param {object} options - Options
 * @param {number} options.days - Nombre de jours (défaut: 30)
 * @returns {Promise<object>} Score de risque GDELT
 */
export async function getGdeltRisk(materialCode, options = {}) {
    const { days = 30 } = options;
    return apiGet(`/gdelt/risk/${materialCode}?days=${days}`);
}

/**
 * Récupère les alertes GDELT pour un matériau
 * @param {string} materialCode - Code du matériau
 * @param {object} options - Options de filtrage
 * @param {string} options.region - Région (défaut: 'EU27')
 * @param {number} options.hours - Nombre d'heures (défaut: 72)
 * @returns {Promise<object>} Liste d'alertes
 */
export async function getGdeltAlerts(materialCode, options = {}) {
    const { region = 'EU27', hours = 72 } = options;
    return apiGet(`/gdelt/alerts/${materialCode}?region=${encodeURIComponent(region)}&hours=${hours}`);
}

/**
 * Recupere les alertes GDELT pour plusieurs matériaux prioritaires (sans sélection requise)
 * @param {object} options - Options de filtrage
 * @param {string} options.region - Région (défaut: 'EU27')
 * @param {number} options.hours - Nombre d'heures (défaut: 48)
 * @returns {Promise<object>} Liste d'alertes tous matériaux
 */
export async function getGdeltAlertsGlobal(options = {}) {
    const { region = 'EU27', hours = 48, materials } = options;
    const params = new URLSearchParams();
    if (region) params.set('region', region);
    if (hours) params.set('hours', hours);
    if (materials) params.set('materials', materials);
    return apiGet(`/gdelt/alerts?${params}`);
}

/**
 * Recupere les alertes stockees en base (generees par le job background)
 * @param {object} options - Options de filtrage
 * @param {number} options.hours - Nombre d'heures (defaut: 72)
 * @param {string} options.material - Code materiau (optionnel)
 * @param {string} options.severity - Filtre severite (optionnel)
 * @param {string} options.category - Filtre categorie (optionnel)
 * @param {number} options.limit - Nombre max (defaut: 50)
 * @returns {Promise<object>} Liste d'alertes stockees
 */
export async function getStoredAlerts(options = {}) {
    const { hours = 72, material = '', severity = '', category = '', limit = 50 } = options;
    let url = `/alerts?hours=${hours}&limit=${limit}`;
    if (material) url += `&material=${encodeURIComponent(material)}`;
    if (severity) url += `&severity=${encodeURIComponent(severity)}`;
    if (category) url += `&category=${encodeURIComponent(category)}`;
    return apiGet(url);
}

/**
 * Dernier passage du générateur d'alertes (« a tourné sans rien trouver » ≠ « n'a jamais tourné »)
 * @returns {Promise<object>} { last_run: {at, stats, unavailable, error}|null, age_hours, stale }
 */
export async function getAlertsStatus() {
    return apiGet('/alerts/status');
}

/**
 * Récupère les données de commerce international COMTRADE pour un matériau
 * @param {string} materialCode - Code du matériau
 * @param {object} options - Options
 * @param {string} options.region - Région (défaut: 'EU27')
 * @param {number} options.year - Année (défaut: 2023)
 * @returns {Promise<object>} Données de commerce (imports, exports, dependency ratio)
 */
export async function getComtradeData(materialCode, options = {}) {
    const { region = 'EU27', year = 2023 } = options;
    return apiGet(`/comtrade/${materialCode}?region=${encodeURIComponent(region)}&year=${year}`);
}

/**
 * Teste la connexion à l'API COMTRADE
 * @returns {Promise<object>} Status de la connexion COMTRADE
 */
export async function testComtradeConnection() {
    return apiGet('/comtrade/test');
}

/**
 * Récupère le prix d'une commodité depuis Alpha Vantage
 * @param {string} commodityCode - Code commodité (COPPER, ALUMINUM, WTI, etc.)
 * @param {object} options - Options
 * @param {string} options.interval - Intervalle (daily, weekly, monthly)
 * @returns {Promise<object>} Prix de la commodité
 */
export async function getAlphaVantageCommodity(commodityCode, options = {}) {
    const { interval = 'monthly' } = options;
    return apiGet(`/alpha-vantage/commodity/${commodityCode}?interval=${interval}`);
}

/**
 * Récupère le cours d'un ETF depuis Alpha Vantage
 * @param {string} symbol - Symbole ETF (LIT, REMX, URA, etc.)
 * @returns {Promise<object>} Cours de l'ETF
 */
export async function getAlphaVantageETF(symbol) {
    return apiGet(`/alpha-vantage/etf/${symbol}`);
}

/**
 * Récupère le prix proxy d'un matériau stratégique depuis Alpha Vantage
 * @param {string} materialCode - Code matériau (NEODYMIUM, LITHIUM, etc.)
 * @returns {Promise<object>} Prix proxy du matériau
 */
export async function getAlphaVantageMaterial(materialCode) {
    return apiGet(`/alpha-vantage/material/${materialCode}`);
}

/**
 * Récupère le taux de change entre deux devises depuis Alpha Vantage
 * @param {string} fromCurrency - Devise source (USD, EUR, etc.)
 * @param {string} toCurrency - Devise cible
 * @returns {Promise<object>} Taux de change
 */
export async function getAlphaVantageForex(fromCurrency, toCurrency) {
    return apiGet(`/alpha-vantage/forex/${fromCurrency}/${toCurrency}`);
}

/**
 * Récupère une série économique FRED
 * @param {string} seriesId - ID série FRED (ex: 'GDP', 'UNRATE')
 * @param {object} options - Options
 * @param {number} options.limit - Nombre de points (défaut: 12)
 * @returns {Promise<object>} Série économique
 */
export async function getFredSeries(seriesId, options = {}) {
    const { limit = 12 } = options;
    return apiGet(`/fred/series/${seriesId}?limit=${limit}`);
}

/**
 * Récupère un groupe de séries FRED
 * @param {string} groupName - Nom groupe (macro, industrial, energy, etc.)
 * @returns {Promise<object>} Groupe de séries
 */
export async function getFredGroup(groupName) {
    return apiGet(`/fred/group/${groupName}`);
}

/**
 * Récupère un snapshot des indicateurs économiques clés
 * @returns {Promise<object>} Snapshot économique
 */
export async function getFredSnapshot() {
    return apiGet('/fred/snapshot');
}

/**
 * Récupère les indices PPI commodités
 * @returns {Promise<object>} Indices commodités
 */
export async function getFredCommodities() {
    return apiGet('/fred/commodities');
}

/**
 * Récupère les indicateurs de risque (VIX, TED, Yield Curve)
 * @returns {Promise<object>} Indicateurs de risque
 */
export async function getFredRisk() {
    return apiGet('/fred/risk');
}

/**
 * Récupère la balance commerciale US
 * @returns {Promise<object>} Balance commerciale
 */
export async function getFredTrade() {
    return apiGet('/fred/trade');
}

/**
 * Récupère les données d'un indice asiatique
 * @param {string} indexCode - Code indice (sh000001, sz399001, hsi, etc.)
 * @returns {Promise<object>} Données de l'indice
 */
export async function getAkshareIndex(indexCode) {
    return apiGet(`/akshare/index/${indexCode}`);
}

/**
 * Récupère les données d'une action A-share chinoise
 * @param {string} stockCode - Code action (ex: '600519')
 * @returns {Promise<object>} Données de l'action
 */
export async function getAkshareStock(stockCode) {
    return apiGet(`/akshare/stock/${stockCode}`);
}

/**
 * Récupère le résumé du marché asiatique
 * @returns {Promise<object>} Résumé marché
 */
export async function getAkshareSummary() {
    return apiGet('/akshare/summary');
}

/**
 * Récupère tous les indices principaux asiatiques
 * @returns {Promise<object>} Indices principaux
 */
export async function getAkshareMainIndices() {
    return apiGet('/akshare/main-indices');
}

/**
 * Récupère le prix proxy d'un matériau via marchés chinois
 * @param {string} materialCode - Code matériau
 * @returns {Promise<object>} Prix proxy
 */
export async function getAkshareMaterial(materialCode) {
    return apiGet(`/akshare/material/${materialCode}`);
}

/**
 * Compare plusieurs matériaux
 * @param {string[]} materialCodes - Liste des codes matériaux
 * @param {string} region - Région (défaut: 'EU27')
 * @returns {Promise<object>} Données comparatives
 */
export async function compareMaterials(materialCodes, region = 'EU27') {
    // Utilise GET avec paramètre query (recommandé)
    const materialsParam = materialCodes.join(',');
    return apiGet(`/compare?materials=${encodeURIComponent(materialsParam)}&region=${encodeURIComponent(region)}`);
}

/**
 * Récupère les données d'un indice mondial (CAC 40, S&P 500, etc.)
 * @param {string} symbol - Symbole indice (^FCHI, ^GSPC, ^IXIC, etc.)
 * @returns {Promise<object>} Données de l'indice
 */
export async function getYFinanceIndex(symbol) {
    return apiGet(`/yfinance/index/${symbol}`);
}

/**
 * Récupère les données d'une commodité (or, argent, pétrole, cuivre, etc.)
 * @param {string} symbol - Symbole commodité (GC=F, SI=F, CL=F, HG=F, etc.)
 * @returns {Promise<object>} Données de la commodité
 */
export async function getYFinanceCommodity(symbol) {
    return apiGet(`/yfinance/commodity/${symbol}`);
}

/**
 * Récupère les données d'une action stratégique (MP Materials, TSMC, etc.)
 * @param {string} symbol - Symbole action (MP, TSM, NVDA, etc.)
 * @returns {Promise<object>} Données de l'action
 */
export async function getYFinanceStock(symbol) {
    return apiGet(`/yfinance/stock/${symbol}`);
}

/**
 * Récupère tous les indices mondiaux surveillés
 * @returns {Promise<object>} Liste des indices avec données
 */
export async function getYFinanceAllIndices() {
    return apiGet('/yfinance/all-indices');
}

/**
 * Récupère toutes les commodités et actions stratégiques
 * @returns {Promise<object>} Liste des commodités et actions
 */
export async function getYFinanceAllMaterials() {
    return apiGet('/yfinance/all-materials');
}

/**
 * Récupère les données historiques d'un indice/action/commodité
 * @param {string} symbol - Symbole
 * @param {object} options - Options
 * @param {string} options.period - Période (1d, 5d, 1mo, 3mo, 6mo, 1y, 2y, 5y, 10y, ytd, max)
 * @returns {Promise<object>} Données historiques
 */
export async function getYFinanceHistorical(symbol, options = {}) {
    const { period = '6mo' } = options;
    return apiGet(`/yfinance/historical/${symbol}?period=${encodeURIComponent(period)}`);
}

/**
 * Vérifie la santé de l'API
 * @returns {Promise<object>} Status de santé
 */
export async function healthCheck() {
    return apiGet('/health');
}

/**
 * Recupere les donnees du dashboard avec les 14 materiaux strategiques
 * @param {string} region - Region (defaut: 'EU27')
 * @returns {Promise<object>} Donnees du dashboard avec materiaux et resume
 */
export async function getDashboard(region = 'EU27') {
    return apiGet(`/dashboard?region=${encodeURIComponent(region)}`);
}

/**
 * Recupere la liste des themes (pour filtres dashboard)
 * @returns {Promise<object>} Liste des themes avec id, name, keywords
 */
export async function getThemes() {
    // Utilise l'endpoint global /api/themes (pas le prefixe flux-strategiques)
    const response = await fetch('/api/themes');
    if (!response.ok) {
        throw new Error(`API error ${response.status}: /api/themes`);
    }
    return await response.json();
}

/**
 * Recupere les donnees du dashboard depuis le cache uniquement (instantane)
 * @param {string} region - Region (defaut: 'EU27')
 * @returns {Promise<object>} Donnees en cache avec info fraicheur
 */
export async function getDashboardCached(region = 'EU27') {
    return apiGet(`/dashboard/cached?region=${encodeURIComponent(region)}`);
}

/**
 * Recupere les donnees du dashboard pour un tier specifique
 * @param {string} region - Region (defaut: 'EU27')
 * @param {string} tier - Niveau de priorite (tier1, tier2, tier3)
 * @returns {Promise<object>} Donnees du tier avec info fraicheur
 */
export async function getDashboardTier(region = 'EU27', tier = 'tier1') {
    return apiGet(`/dashboard/tier/${tier}?region=${encodeURIComponent(region)}`);
}

/**
 * Recupere les donnees du dashboard de maniere progressive (SSE)
 * @param {string} region - Region
 * @param {function} onTierComplete - Callback appele quand un tier est charge
 * @returns {Promise<void>}
 */
export async function getDashboardProgressive(region = 'EU27', onTierComplete) {
    return new Promise((resolve, reject) => {
        const eventSource = new EventSource(
            `${API_BASE}/dashboard/progressive?region=${encodeURIComponent(region)}`
        );

        eventSource.onmessage = (event) => {
            const data = JSON.parse(event.data);
            if (data.tier && onTierComplete) {
                onTierComplete(data.tier, data);
            }
            if (data.complete) {
                eventSource.close();
                resolve(data);
            }
        };

        eventSource.onerror = (error) => {
            eventSource.close();
            reject(error);
        };
    });
}

/**
 * Recupere les statistiques de cache et performance
 * @returns {Promise<object>} Statistiques cache et metriques API
 */
export async function getCacheStats() {
    return apiGet('/cache/stats');
}

/**
 * Recupere le rapport de fraicheur des donnees
 * @returns {Promise<object>} Rapport fraicheur par type de donnees
 */
export async function getFreshnessReport() {
    return apiGet('/cache/freshness');
}

/**
 * Recupere les metriques de performance des APIs
 * @returns {Promise<object>} Metriques detaillees par API et par tier
 */
export async function getAPIMetrics() {
    return apiGet('/monitoring/metrics');
}

/**
 * Gestionnaire d'erreurs API centralisé
 * @param {Error} error - Erreur capturée
 * @param {string} context - Contexte de l'erreur (pour le logging)
 */
export function handleApiError(error, context = 'API call') {
    console.error(`[FluxStrategiques] ${context} failed:`, error);
    // Ici on pourrait envoyer l'erreur à un service de monitoring
    // Pour l'instant on se contente de logger
}

// Export par defaut pour compatibilite
export default {
    apiGet,
    apiPost,
    getMaterial,
    getMaterialRisk,
    getGdeltData,
    getGdeltRisk,
    getGdeltAlerts,
    getGdeltAlertsGlobal,
    getComtradeData,
    testComtradeConnection,
    getAlphaVantageCommodity,
    getAlphaVantageETF,
    getAlphaVantageMaterial,
    getAlphaVantageForex,
    getFredSeries,
    getFredGroup,
    getFredSnapshot,
    getFredCommodities,
    getFredRisk,
    getFredTrade,
    getAkshareIndex,
    getAkshareStock,
    getAkshareSummary,
    getAkshareMainIndices,
    getAkshareMaterial,
    getYFinanceIndex,
    getYFinanceCommodity,
    getYFinanceStock,
    getYFinanceAllIndices,
    getYFinanceAllMaterials,
    getYFinanceHistorical,
    compareMaterials,
    getDashboard,
    getDashboardCached,
    getDashboardTier,
    getDashboardProgressive,
    getCacheStats,
    getFreshnessReport,
    getAPIMetrics,
    healthCheck,
    handleApiError,
    getThemes
};