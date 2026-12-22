/**
 * Module Utilitaires - GEOPOL Economic Dashboard
 * Fonctions partagées : sécurité, formatage, helpers
 */

// ============================================================================
// SÉCURITÉ : ÉCHAPPEMENT HTML
// ============================================================================

/**
 * Échappe les caractères spéciaux HTML pour prévenir les injections XSS
 * @param {string} text - Texte à échapper
 * @returns {string} Texte échappé
 */
export function escapeHtml(text) {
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
export function safeHTML(strings, ...values) {
    return strings.reduce((result, str, i) => {
        const value = values[i] !== undefined ? escapeHtml(String(values[i])) : '';
        return result + str + value;
    }, '');
}

// ============================================================================
// FORMATAGE DES DONNÉES
// ============================================================================

/**
 * Formate un nombre avec séparateurs de milliers
 * @param {number} num - Nombre à formater
 * @param {number} decimals - Nombre de décimales
 * @returns {string} Nombre formaté
 */
export function formatNumber(num, decimals = 2) {
    if (num === null || num === undefined || isNaN(num)) return 'N/A';
    return new Intl.NumberFormat('fr-FR', {
        minimumFractionDigits: decimals,
        maximumFractionDigits: decimals
    }).format(num);
}

/**
 * Formate un pourcentage avec signe
 * @param {number} value - Valeur à formater
 * @returns {string} Pourcentage formaté
 */
export function formatPercent(value) {
    if (value === null || value === undefined || isNaN(value)) return 'N/A';
    const sign = value >= 0 ? '+' : '';
    return `${sign}${value.toFixed(2)}%`;
}

/**
 * Formate une date ISO en format français
 * @param {string} isoDate - Date ISO
 * @returns {string} Date formatée
 */
export function formatDate(isoDate) {
    if (!isoDate) return 'N/A';
    try {
        return new Date(isoDate).toLocaleDateString('fr-FR', {
            day: '2-digit',
            month: '2-digit',
            year: 'numeric'
        });
    } catch {
        return isoDate;
    }
}

/**
 * Formate une date avec heure
 * @param {string} isoDate - Date ISO
 * @returns {string} Date et heure formatées
 */
export function formatDateTime(isoDate) {
    if (!isoDate) return 'N/A';
    try {
        return new Date(isoDate).toLocaleString('fr-FR');
    } catch {
        return isoDate;
    }
}

// ============================================================================
// HELPERS UI
// ============================================================================

/**
 * Retourne la classe CSS selon la tendance
 * @param {number} value - Valeur de variation
 * @returns {string} Classe CSS
 */
export function getTrendClass(value) {
    if (value > 0) return 'text-green-500';
    if (value < 0) return 'text-red-500';
    return 'text-gray-400';
}

/**
 * Retourne l'icône selon la tendance
 * @param {number} value - Valeur de variation
 * @returns {string} HTML de l'icône
 */
export function getTrendIcon(value) {
    if (value > 0) return '<i class="fas fa-arrow-up"></i>';
    if (value < 0) return '<i class="fas fa-arrow-down"></i>';
    return '<i class="fas fa-minus"></i>';
}

/**
 * Ajoute un badge de statut des données
 * @param {string} containerId - ID du conteneur
 * @param {string} status - Statut ('live', 'cached', 'error')
 * @param {string} source - Source des données
 */
export function addDataStatusBadge(containerId, status, source = '') {
    const container = document.getElementById(containerId);
    if (!container) return;

    const badgeColors = {
        live: 'bg-green-500',
        cached: 'bg-yellow-500',
        error: 'bg-red-500'
    };

    const badgeText = {
        live: 'Temps réel',
        cached: 'Cache',
        error: 'Erreur'
    };

    const badge = document.createElement('span');
    badge.className = `inline-flex items-center px-2 py-1 text-xs font-medium rounded-full ${badgeColors[status] || 'bg-gray-500'} text-white ml-2`;
    badge.innerHTML = safeHTML`${badgeText[status] || status}${source ? ` (${source})` : ''}`;

    container.appendChild(badge);
}

// ============================================================================
// API HELPERS
// ============================================================================

/**
 * Effectue une requête API avec gestion d'erreurs
 * @param {string} url - URL de l'API
 * @param {object} options - Options fetch
 * @returns {Promise<object>} Données de réponse
 */
export async function fetchAPI(url, options = {}) {
    try {
        const response = await fetch(url, {
            headers: {
                'Content-Type': 'application/json',
                ...options.headers
            },
            ...options
        });

        if (!response.ok) {
            throw new Error(`HTTP ${response.status}: ${response.statusText}`);
        }

        return await response.json();
    } catch (error) {
        console.error(`[API Error] ${url}:`, error);
        throw error;
    }
}

// ============================================================================
// DEBOUNCE / THROTTLE
// ============================================================================

/**
 * Debounce une fonction
 * @param {Function} func - Fonction à debouncer
 * @param {number} wait - Délai en ms
 * @returns {Function} Fonction debouncée
 */
export function debounce(func, wait = 300) {
    let timeout;
    return function executedFunction(...args) {
        const later = () => {
            clearTimeout(timeout);
            func(...args);
        };
        clearTimeout(timeout);
        timeout = setTimeout(later, wait);
    };
}

/**
 * Throttle une fonction
 * @param {Function} func - Fonction à throttler
 * @param {number} limit - Limite en ms
 * @returns {Function} Fonction throttlée
 */
export function throttle(func, limit = 300) {
    let inThrottle;
    return function executedFunction(...args) {
        if (!inThrottle) {
            func(...args);
            inThrottle = true;
            setTimeout(() => inThrottle = false, limit);
        }
    };
}
