/**
 * Utilitaires communs pour le module SDR
 *
 * @module sdr/utils
 * @version 1.0.0
 */

/**
 * Collection de fonctions utilitaires pour le dashboard SDR
 */
export class SDRUtils {
    /**
     * Formate un nombre avec séparateurs de milliers
     * @param {number} num - Nombre à formater
     * @param {number} decimals - Nombre de décimales (défaut: 0)
     * @returns {string} Nombre formaté
     */
    static formatNumber(num, decimals = 0) {
        if (num === null || num === undefined) return 'N/A';
        return num.toLocaleString('fr-FR', {
            minimumFractionDigits: decimals,
            maximumFractionDigits: decimals
        });
    }

    /**
     * Formate un pourcentage
     * @param {number} value - Valeur à formater (ex: 0.85 pour 85%)
     * @param {number} decimals - Nombre de décimales (défaut: 1)
     * @returns {string} Pourcentage formaté
     */
    static formatPercent(value, decimals = 1) {
        if (value === null || value === undefined) return 'N/A';
        return `${(value * 100).toFixed(decimals)}%`;
    }

    /**
     * Formate une date/heure
     * @param {Date|string} date - Date à formater
     * @param {boolean} includeSeconds - Inclure les secondes (défaut: false)
     * @returns {string} Date formatée
     */
    static formatDateTime(date, includeSeconds = false) {
        if (!date) return 'N/A';

        const d = typeof date === 'string' ? new Date(date) : date;

        if (isNaN(d.getTime())) return 'Date invalide';

        const options = {
            year: 'numeric',
            month: '2-digit',
            day: '2-digit',
            hour: '2-digit',
            minute: '2-digit',
            second: includeSeconds ? '2-digit' : undefined
        };

        return d.toLocaleString('fr-FR', options);
    }

    /**
     * Formate une durée en secondes
     * @param {number} seconds - Durée en secondes
     * @returns {string} Durée formatée (ex: "2h 30m 15s")
     */
    static formatDuration(seconds) {
        if (!seconds && seconds !== 0) return 'N/A';

        const hours = Math.floor(seconds / 3600);
        const minutes = Math.floor((seconds % 3600) / 60);
        const secs = Math.floor(seconds % 60);

        const parts = [];
        if (hours > 0) parts.push(`${hours}h`);
        if (minutes > 0) parts.push(`${minutes}m`);
        if (secs > 0 || parts.length === 0) parts.push(`${secs}s`);

        return parts.join(' ');
    }

    /**
     * Convertit une fréquence en kHz en chaîne lisible
     * @param {number} khz - Fréquence en kHz
     * @returns {string} Fréquence formatée (ex: "4.625 MHz")
     */
    static formatFrequency(khz) {
        if (!khz && khz !== 0) return 'N/A';

        if (khz >= 1000) {
            return `${(khz / 1000).toFixed(3)} MHz`;
        }
        return `${khz} kHz`;
    }

    /**
     * Détermine la classe CSS pour un niveau d'activité
     * @param {string} activityLevel - Niveau d'activité
     * @returns {string} Classe CSS
     */
    static getActivityLevelClass(activityLevel) {
        const levels = {
            'low': 'activity-level-low',
            'medium': 'activity-level-medium',
            'high': 'activity-level-high',
            'critical': 'activity-level-critical',
            'unknown': 'activity-level-unknown'
        };

        return levels[activityLevel?.toLowerCase()] || 'activity-level-unknown';
    }

    /**
     * Détermine la classe CSS pour un statut de zone
     * @param {string} status - Statut de zone
     * @returns {string} Classe CSS
     */
    static getZoneStatusClass(status) {
        const statusMap = {
            'OPTIMAL': 'status-optimal',
            'STABLE': 'status-stable',
            'WARNING': 'status-warning',
            'HIGH_RISK': 'status-high-risk',
            'CRITICAL': 'status-critical',
            'UNKNOWN': 'status-unknown'
        };

        return statusMap[status] || 'status-unknown';
    }

    /**
     * Détermine la classe CSS pour un niveau d'alerte
     * @param {string} level - Niveau d'alerte
     * @returns {string} Classe CSS
     */
    static getAlertLevelClass(level) {
        const levels = {
            'INFO': 'alert-info',
            'WARNING': 'alert-warning',
            'ERROR': 'alert-error',
            'CRITICAL': 'alert-critical'
        };

        return levels[level] || 'alert-info';
    }

    /**
     * Débounce une fonction
     * @param {Function} func - Fonction à débouncer
     * @param {number} wait - Délai d'attente en ms
     * @returns {Function} Fonction débouncée
     */
    static debounce(func, wait) {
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
     * @param {number} limit - Limite de temps en ms
     * @returns {Function} Fonction throttlée
     */
    static throttle(func, limit) {
        let inThrottle;
        return function(...args) {
            if (!inThrottle) {
                func.apply(this, args);
                inThrottle = true;
                setTimeout(() => inThrottle = false, limit);
            }
        };
    }

    /**
     * Valide une réponse API
     * @param {Object} response - Réponse API
     * @returns {boolean} True si valide
     */
    static validateApiResponse(response) {
        return response &&
               typeof response === 'object' &&
               response.success === true &&
               response.data !== undefined;
    }

    /**
     * Gère les erreurs d'API de manière uniforme
     * @param {Error} error - Erreur
     * @param {string} context - Contexte de l'erreur
     * @returns {Object} Erreur formatée pour l'affichage
     */
    static handleApiError(error, context = 'API') {
        console.error(`❌ ${context} Error:`, error);

        let message = 'Erreur inconnue';
        let code = 'UNKNOWN';

        if (error instanceof TypeError && error.message === 'Failed to fetch') {
            message = 'Erreur de connexion réseau';
            code = 'NETWORK_ERROR';
        } else if (error.response) {
            message = `Erreur HTTP ${error.response.status}`;
            code = `HTTP_${error.response.status}`;
        } else if (error.message) {
            message = error.message;
            code = error.code || 'API_ERROR';
        }

        return {
            success: false,
            error: message,
            code,
            timestamp: new Date().toISOString()
        };
    }

    /**
     * Crée un élément DOM avec attributs et contenu
     * @param {string} tag - Balise HTML
     * @param {Object} attributes - Attributs HTML
     * @param {string|HTMLElement} content - Contenu HTML
     * @returns {HTMLElement} Élément créé
     */
    static createElement(tag, attributes = {}, content = '') {
        const element = document.createElement(tag);

        // Ajouter les attributs
        Object.entries(attributes).forEach(([key, value]) => {
            if (value !== null && value !== undefined) {
                element.setAttribute(key, value);
            }
        });

        // Ajouter le contenu
        if (typeof content === 'string') {
            element.textContent = content;
        } else if (content instanceof HTMLElement) {
            element.appendChild(content);
        }

        return element;
    }

    /**
     * Affiche une notification utilisateur
     * @param {string} message - Message à afficher
     * @param {string} type - Type de notification (success, error, warning, info)
     * @param {number} duration - Durée d'affichage en ms (0 = permanent)
     */
    static showNotification(message, type = 'info', duration = 5000) {
        // Créer l'élément de notification
        const notification = this.createElement('div', {
            class: `sdr-notification notification-${type}`
        }, message);

        // Ajouter au DOM
        document.body.appendChild(notification);

        // Animation d'entrée
        setTimeout(() => notification.classList.add('show'), 10);

        // Suppression automatique si durée > 0
        if (duration > 0) {
            setTimeout(() => {
                notification.classList.remove('show');
                setTimeout(() => notification.remove(), 300);
            }, duration);
        }

        // Retourner l'élément pour contrôle manuel
        return notification;
    }

    /**
     * Récupère un paramètre d'URL
     * @param {string} name - Nom du paramètre
     * @returns {string|null} Valeur du paramètre
     */
    static getUrlParameter(name) {
        const urlParams = new URLSearchParams(window.location.search);
        return urlParams.get(name);
    }

    /**
     * Met à jour l'URL sans recharger la page
     * @param {Object} params - Paramètres à mettre à jour
     */
    static updateUrlParams(params) {
        const url = new URL(window.location);
        Object.entries(params).forEach(([key, value]) => {
            if (value === null || value === undefined) {
                url.searchParams.delete(key);
            } else {
                url.searchParams.set(key, value);
            }
        });
        window.history.pushState({}, '', url);
    }

    /**
     * Vérifie si le navigateur supporte les WebSockets
     * @returns {boolean} True si supporté
     */
    static supportsWebSockets() {
        return 'WebSocket' in window || 'MozWebSocket' in window;
    }

    /**
     * Vérifie si le navigateur supporte les Web Workers
     * @returns {boolean} True si supporté
     */
    static supportsWebWorkers() {
        return 'Worker' in window;
    }

    /**
     * Génère un ID unique
     * @returns {string} ID unique
     */
    static generateId() {
        return Date.now().toString(36) + Math.random().toString(36).substr(2);
    }

    /**
     * Calcule la moyenne d'un tableau de nombres
     * @param {number[]} numbers - Tableau de nombres
     * @returns {number} Moyenne
     */
    static average(numbers) {
        if (!numbers || numbers.length === 0) return 0;
        const sum = numbers.reduce((a, b) => a + b, 0);
        return sum / numbers.length;
    }

    /**
     * Calcule l'écart type d'un tableau de nombres
     * @param {number[]} numbers - Tableau de nombres
     * @returns {number} Écart type
     */
    static standardDeviation(numbers) {
        if (!numbers || numbers.length === 0) return 0;
        const avg = this.average(numbers);
        const squareDiffs = numbers.map(value => Math.pow(value - avg, 2));
        const avgSquareDiff = this.average(squareDiffs);
        return Math.sqrt(avgSquareDiff);
    }

    /**
     * Normalise une valeur entre 0 et 1
     * @param {number} value - Valeur à normaliser
     * @param {number} min - Minimum de la plage
     * @param {number} max - Maximum de la plage
     * @returns {number} Valeur normalisée
     */
    static normalize(value, min, max) {
        if (max === min) return 0;
        return (value - min) / (max - min);
    }

    /**
     * Interpole linéairement entre deux valeurs
     * @param {number} a - Valeur de départ
     * @param {number} b - Valeur d'arrivée
     * @param {number} t - Facteur d'interpolation (0-1)
     * @returns {number} Valeur interpolée
     */
    static lerp(a, b, t) {
        return a + (b - a) * t;
    }
}