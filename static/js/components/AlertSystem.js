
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
 * Système d'Alertes Géopolitiques
 * Surveille les indicateurs et déclenche des alertes basées sur des seuils
 */

class AlertSystem {
    constructor(containerId, options = {}) {
        this.container = document.getElementById(containerId);
        this.dataService = options.dataService || window.geopoliticalDataService;

        // Configuration
        this.checkInterval = options.checkInterval || 300000; // 5 minutes
        this.alertHistorySize = options.alertHistorySize || 100;
        this.enabled = options.enabled !== false;

        // Seuils par défaut
        this.defaultThresholds = options.thresholds || this.getDefaultThresholds();

        // État
        this.activeAlerts = new Map(); // code_alert -> alert object
        this.alertHistory = [];
        this.thresholds = new Map();
        this.isMonitoring = false;
        this.lastCheckTime = null;

        // Initialiser les seuils
        this.initializeThresholds();

        this.init();
    }

    init() {
        if (!this.container) {
            console.warn(`Container #${this.containerId} non trouvé pour AlertSystem`);
            return;
        }

        this.render();
        this.setupEventListeners();

        if (this.enabled) {
            this.startMonitoring();
        }
    }

    getDefaultThresholds() {
        return [
            {
                id: 'population_decline',
                name: 'Déclin Démographique',
                indicatorId: 'demo_pjan',
                condition: 'decrease',
                threshold: -1.0, // -1% de déclin annuel
                severity: 'warning',
                countries: 'all',
                message: 'Déclin démographique détecté'
            },
            {
                id: 'high_inflation',
                name: 'Inflation Élevée',
                indicatorId: 'ICP',
                condition: 'above',
                threshold: 5.0, // > 5%
                severity: 'critical',
                countries: 'all',
                message: 'Inflation au-dessus du seuil critique'
            },
            {
                id: 'unemployment_high',
                name: 'Chômage Élevé',
                indicatorId: 'une_rt_a',
                condition: 'above',
                threshold: 10.0, // > 10%
                severity: 'warning',
                countries: 'all',
                message: 'Taux de chômage préoccupant'
            },
            {
                id: 'gdp_growth_low',
                name: 'Croissance Faible',
                indicatorId: 'NY.GDP.MKTP.CD',
                condition: 'below',
                threshold: 1.0, // < 1% de croissance
                severity: 'info',
                countries: 'all',
                message: 'Croissance économique faible'
            },
            {
                id: 'economic_recession',
                name: 'Risque de Récession',
                indicatorId: 'NY.GDP.MKTP.CD',
                condition: 'decrease',
                threshold: -2.0, // -2% de croissance
                severity: 'critical',
                countries: 'all',
                message: 'Signaux de récession détectés'
            }
        ];
    }

    initializeThresholds() {
        // Charger les seuils depuis localStorage ou utiliser les défauts
        const savedThresholds = this.loadThresholds();

        if (savedThresholds && savedThresholds.length > 0) {
            savedThresholds.forEach(threshold => {
                this.thresholds.set(threshold.id, threshold);
            });
        } else {
            this.defaultThresholds.forEach(threshold => {
                this.thresholds.set(threshold.id, threshold);
            });
            this.saveThresholds();
        }
    }

    render() {
        this.container.innerHTML = safeHTML`
            <div class="alert-system">
                <div class="alert-header">
                    <h3><i class="fas fa-bell"></i> Alertes Géopolitiques</h3>
                    <div class="alert-controls">
                        <button class="btn btn-sm ${this.isMonitoring ? 'btn-danger' : 'btn-success'}"
                                id="btn-toggle-monitoring">
                            ${this.isMonitoring ? 'Arrêter' : 'Démarrer'} la surveillance
                        </button>
                        <button class="btn btn-sm btn-outline" id="btn-configure-alerts">
                            <i class="fas fa-cog"></i> Configurer
                        </button>
                        <button class="btn btn-sm btn-outline" id="btn-clear-alerts">
                            <i class="fas fa-trash"></i> Effacer
                        </button>
                    </div>
                </div>

                <div class="alert-body">
                    <!-- Statistiques -->
                    <div class="alert-stats">
                        <div class="stat">
                            <span class="stat-label">Alertes actives</span>
                            <span class="stat-value" id="active-alerts-count">0</span>
                        </div>
                        <div class="stat">
                            <span class="stat-label">Dernière vérification</span>
                            <span class="stat-value" id="last-check-time">--:--</span>
                        </div>
                        <div class="stat">
                            <span class="stat-label">Seuils configurés</span>
                            <span class="stat-value" id="thresholds-count">${this.thresholds.size}</span>
                        </div>
                    </div>

                    <!-- Liste des alertes actives -->
                    <div class="active-alerts-section">
                        <h4><i class="fas fa-exclamation-triangle"></i> Alertes Actives</h4>
                        <div class="alerts-list" id="active-alerts-list">
                            ${this.renderActiveAlerts()}
                        </div>
                    </div>

                    <!-- Historique -->
                    <div class="alert-history-section">
                        <h4><i class="fas fa-history"></i> Historique</h4>
                        <div class="history-list" id="alert-history-list">
                            ${this.renderAlertHistory()}
                        </div>
                    </div>
                </div>

                <!-- Configuration (cachée par défaut) -->
                <div class="alert-configuration" id="alert-configuration" style="display: none;">
                    <h4><i class="fas fa-sliders-h"></i> Configuration des Seuils</h4>
                    <div class="thresholds-list" id="thresholds-list">
                        ${this.renderThresholdsConfig()}
                    </div>
                    <div class="config-actions">
                        <button class="btn btn-primary" id="btn-add-threshold">
                            <i class="fas fa-plus"></i> Ajouter un seuil
                        </button>
                        <button class="btn btn-success" id="btn-save-thresholds">
                            <i class="fas fa-save"></i> Enregistrer
                        </button>
                        <button class="btn btn-outline" id="btn-reset-thresholds">
                            <i class="fas fa-undo"></i> Réinitialiser
                        </button>
                    </div>
                </div>
            </div>
        `;

        this.updateStats();
    }

    renderActiveAlerts() {
        if (this.activeAlerts.size === 0) {
            return `
                <div class="no-alerts">
                    <i class="fas fa-check-circle"></i>
                    <p>Aucune alerte active</p>
                    <p class="small">Tous les indicateurs sont dans les limites normales</p>
                </div>
            `;
        }

        const alerts = Array.from(this.activeAlerts.values())
            .sort((a, b) => b.timestamp - a.timestamp)
            .slice(0, 10);

        return alerts.map(alert => `
            <div class="alert-item alert-${alert.severity}">
                <div class="alert-icon">
                    ${this.getSeverityIcon(alert.severity)}
                </div>
                <div class="alert-content">
                    <div class="alert-title">${alert.name}</div>
                    <div class="alert-message">${alert.message}</div>
                    <div class="alert-meta">
                        <span class="alert-country">${alert.countryCode}</span>
                        <span class="alert-time">${this.formatTime(alert.timestamp)}</span>
                        <span class="alert-value">${alert.currentValue?.toFixed(2) || 'N/A'}</span>
                    </div>
                </div>
                <div class="alert-actions">
                    <button class="btn btn-sm btn-outline" onclick="alertSystem.acknowledgeAlert('${alert.id}')">
                        Marquer comme lue
                    </button>
                </div>
            </div>
        `).join('');
    }

    renderAlertHistory() {
        if (this.alertHistory.length === 0) {
            return '<p class="empty-history">Aucun historique d\'alerte</p>';
        }

        const recentHistory = this.alertHistory.slice(0, 10);

        return recentHistory.map(alert => `
            <div class="history-item history-${alert.severity}">
                <div class="history-icon">
                    ${this.getSeverityIcon(alert.severity)}
                </div>
                <div class="history-content">
                    <div class="history-title">${alert.name}</div>
                    <div class="history-meta">
                        <span class="history-country">${alert.countryCode}</span>
                        <span class="history-time">${this.formatTime(alert.timestamp)}</span>
                        <span class="history-status">${alert.acknowledged ? 'Lue' : 'Non lue'}</span>
                    </div>
                </div>
            </div>
        `).join('');
    }

    renderThresholdsConfig() {
        const thresholds = Array.from(this.thresholds.values());

        if (thresholds.length === 0) {
            return '<p class="no-thresholds">Aucun seuil configuré</p>';
        }

        return thresholds.map(threshold => `
            <div class="threshold-item" data-id="${threshold.id}">
                <div class="threshold-header">
                    <div class="threshold-name">${threshold.name}</div>
                    <div class="threshold-severity badge severity-${threshold.severity}">
                        ${threshold.severity}
                    </div>
                </div>
                <div class="threshold-details">
                    <div class="threshold-field">
                        <label>Indicateur:</label>
                        <span>${threshold.indicatorId}</span>
                    </div>
                    <div class="threshold-field">
                        <label>Condition:</label>
                        <span>${threshold.condition} ${threshold.threshold}</span>
                    </div>
                    <div class="threshold-field">
                        <label>Pays:</label>
                        <span>${threshold.countries === 'all' ? 'Tous' : threshold.countries.join(', ')}</span>
                    </div>
                </div>
                <div class="threshold-actions">
                    <button class="btn btn-sm btn-outline" onclick="alertSystem.editThreshold('${threshold.id}')">
                        <i class="fas fa-edit"></i>
                    </button>
                    <button class="btn btn-sm btn-outline btn-danger"
                            onclick="alertSystem.deleteThreshold('${threshold.id}')">
                        <i class="fas fa-trash"></i>
                    </button>
                    <label class="toggle-switch">
                        <input type="checkbox" ${threshold.enabled !== false ? 'checked' : ''}
                               onchange="alertSystem.toggleThreshold('${threshold.id}', this.checked)">
                        <span class="slider"></span>
                    </label>
                </div>
            </div>
        `).join('');
    }

    setupEventListeners() {
        // Bouton de surveillance
        document.getElementById('btn-toggle-monitoring').addEventListener('click', () => {
            this.toggleMonitoring();
        });

        // Configuration
        document.getElementById('btn-configure-alerts').addEventListener('click', () => {
            this.toggleConfiguration();
        });

        // Effacer les alertes
        document.getElementById('btn-clear-alerts').addEventListener('click', () => {
            this.clearAlerts();
        });

        // Configuration des seuils
        document.getElementById('btn-add-threshold').addEventListener('click', () => {
            this.addThreshold();
        });

        document.getElementById('btn-save-thresholds').addEventListener('click', () => {
            this.saveThresholds();
            this.showNotification('Seuils enregistrés', 'success');
        });

        document.getElementById('btn-reset-thresholds').addEventListener('click', () => {
            this.resetThresholds();
        });
    }

    // === SURVEILLANCE ET DÉTECTION ===

    startMonitoring() {
        if (this.isMonitoring) return;

        this.isMonitoring = true;
        console.log('🚨 Démarrage surveillance alertes géopolitiques');

        // Vérification immédiate
        this.checkThresholds();

        // Vérifications périodiques
        this.monitoringInterval = setInterval(() => {
            this.checkThresholds();
        }, this.checkInterval);

        this.updateUI();
    }

    stopMonitoring() {
        if (!this.isMonitoring) return;

        this.isMonitoring = false;
        clearInterval(this.monitoringInterval);
        console.log('🛑 Arrêt surveillance alertes géopolitiques');

        this.updateUI();
    }

    toggleMonitoring() {
        if (this.isMonitoring) {
            this.stopMonitoring();
        } else {
            this.startMonitoring();
        }
    }

    async checkThresholds() {
        if (!this.enabled || this.thresholds.size === 0) return;

        const startTime = Date.now();
        console.log(`🔍 Vérification des seuils (${this.thresholds.size} règles)`);

        let checks = 0;
        let alertsTriggered = 0;

        // Parcourir tous les seuils activés
        for (const [thresholdId, threshold] of this.thresholds.entries()) {
            if (threshold.enabled === false) continue;

            try {
                const triggered = await this.checkThreshold(threshold);
                checks++;

                if (triggered) {
                    alertsTriggered++;
                }

            } catch (error) {
                console.warn(`Erreur vérification seuil ${thresholdId}:`, error);
            }
        }

        this.lastCheckTime = Date.now();
        this.updateStats();

        console.log(`✅ Vérification terminée: ${checks} seuils, ${alertsTriggered} alertes`);

        if (alertsTriggered > 0) {
            this.notifyNewAlerts();
        }
    }

    async checkThreshold(threshold) {
        // Déterminer les pays à surveiller
        let countries = [];

        if (threshold.countries === 'all') {
            // Récupérer tous les pays disponibles
            const countriesData = await this.dataService.fetchCountries();
            if (countriesData.success) {
                countries = countriesData.countries.map(c => c.code);
            }
        } else if (Array.isArray(threshold.countries)) {
            countries = threshold.countries;
        } else {
            countries = [threshold.countries];
        }

        // Limiter pour éviter trop de requêtes
        countries = countries.slice(0, 10);

        let anyTriggered = false;

        // Vérifier chaque pays
        for (const countryCode of countries) {
            try {
                const triggered = await this.checkCountryThreshold(countryCode, threshold);
                if (triggered) {
                    anyTriggered = true;
                }
            } catch (error) {
                console.warn(`Erreur vérification ${countryCode}:`, error);
            }
        }

        return anyTriggered;
    }

    async checkCountryThreshold(countryCode, threshold) {
        // Récupérer les données de l'indicateur pour ce pays
        const countryData = await this.dataService.fetchCountryData(countryCode);
        if (!countryData.success || !countryData.data) {
            return false;
        }

        // Trouver les indicateurs correspondants
        const indicators = [];
        Object.values(countryData.data).forEach(categoryIndicators => {
            categoryIndicators?.forEach(ind => {
                if (ind.indicator === threshold.indicatorId) {
                    indicators.push(ind);
                }
            });
        });

        if (indicators.length === 0) {
            return false;
        }

        // Prendre la valeur la plus récente
        const latestIndicator = indicators.reduce((latest, current) =>
            current.year > latest.year ? current : latest
        );

        if (!latestIndicator.value) {
            return false;
        }

        const currentValue = latestIndicator.value;
        let triggered = false;

        // Vérifier la condition
        switch (threshold.condition) {
            case 'above':
                triggered = currentValue > threshold.threshold;
                break;
            case 'below':
                triggered = currentValue < threshold.threshold;
                break;
            case 'increase':
                // Comparer avec la valeur précédente si disponible
                if (indicators.length >= 2) {
                    const previous = indicators
                        .filter(ind => ind.year < latestIndicator.year)
                        .reduce((prev, current) =>
                            current.year > prev.year ? current : prev
                        );
                    if (previous) {
                        const change = ((currentValue - previous.value) / previous.value) * 100;
                        triggered = change > threshold.threshold;
                    }
                }
                break;
            case 'decrease':
                if (indicators.length >= 2) {
                    const previous = indicators
                        .filter(ind => ind.year < latestIndicator.year)
                        .reduce((prev, current) =>
                            current.year > prev.year ? current : prev
                        );
                    if (previous) {
                        const change = ((currentValue - previous.value) / previous.value) * 100;
                        triggered = change < threshold.threshold;
                    }
                }
                break;
        }

        if (triggered) {
            this.triggerAlert(countryCode, threshold, currentValue, latestIndicator.year);
        }

        return triggered;
    }

    triggerAlert(countryCode, threshold, currentValue, year) {
        const alertId = `${countryCode}_${threshold.id}_${Date.now()}`;

        const alert = {
            id: alertId,
            thresholdId: threshold.id,
            countryCode,
            name: threshold.name,
            message: threshold.message || `${threshold.indicatorId} hors limites`,
            severity: threshold.severity || 'warning',
            currentValue,
            thresholdValue: threshold.threshold,
            condition: threshold.condition,
            year,
            timestamp: Date.now(),
            acknowledged: false
        };

        // Ajouter aux alertes actives
        this.activeAlerts.set(alertId, alert);

        // Ajouter à l'historique
        this.alertHistory.unshift(alert);
        if (this.alertHistory.length > this.alertHistorySize) {
            this.alertHistory.pop();
        }

        // Mettre à jour l'interface
        this.updateUI();

        // Notification utilisateur
        this.showAlertNotification(alert);

        // Émettre un événement
        this.dispatchAlertEvent(alert);

        return alert;
    }

    // === GESTION DES ALERTES ===

    acknowledgeAlert(alertId) {
        const alert = this.activeAlerts.get(alertId);
        if (alert) {
            alert.acknowledged = true;
            alert.acknowledgedAt = Date.now();

            // Retirer des alertes actives si nécessaire
            if (alert.severity === 'info' || alert.severity === 'warning') {
                this.activeAlerts.delete(alertId);
            }

            this.updateUI();
            this.showNotification('Alerte marquée comme lue', 'success');
        }
    }

    clearAlerts() {
        const count = this.activeAlerts.size;
        this.activeAlerts.clear();
        this.updateUI();
        this.showNotification(`${count} alertes effacées`, 'info');
    }

    // === GESTION DES SEUILS ===

    addThreshold() {
        const newThreshold = {
            id: `threshold_${Date.now()}`,
            name: 'Nouveau seuil',
            indicatorId: 'demo_pjan',
            condition: 'above',
            threshold: 0,
            severity: 'warning',
            countries: 'all',
            message: 'Nouvelle alerte',
            enabled: true
        };

        this.thresholds.set(newThreshold.id, newThreshold);
        this.renderThresholdsConfig();
    }

    editThreshold(thresholdId) {
        const threshold = this.thresholds.get(thresholdId);
        if (!threshold) return;

        // Ouvrir un modal d'édition (simplifié)
        const name = prompt('Nom du seuil:', threshold.name);
        if (name !== null) {
            threshold.name = name;
            this.renderThresholdsConfig();
        }
    }

    deleteThreshold(thresholdId) {
        if (confirm('Supprimer ce seuil ?')) {
            this.thresholds.delete(thresholdId);
            this.renderThresholdsConfig();
            this.updateStats();
        }
    }

    toggleThreshold(thresholdId, enabled) {
        const threshold = this.thresholds.get(thresholdId);
        if (threshold) {
            threshold.enabled = enabled;
        }
    }

    resetThresholds() {
        if (confirm('Réinitialiser tous les seuils aux valeurs par défaut ?')) {
            this.thresholds.clear();
            this.defaultThresholds.forEach(threshold => {
                this.thresholds.set(threshold.id, threshold);
            });
            this.renderThresholdsConfig();
            this.updateStats();
            this.showNotification('Seuils réinitialisés', 'info');
        }
    }

    saveThresholds() {
        const thresholds = Array.from(this.thresholds.values());
        localStorage.setItem('geopolitical_alert_thresholds', JSON.stringify(thresholds));
    }

    loadThresholds() {
        try {
            const saved = localStorage.getItem('geopolitical_alert_thresholds');
            return saved ? JSON.parse(saved) : null;
        } catch (error) {
            console.warn('Erreur chargement seuils:', error);
            return null;
        }
    }

    // === UI ET UTILITAIRES ===

    updateUI() {
        // Mettre à jour la liste des alertes actives
        const activeAlertsList = document.getElementById('active-alerts-list');
        if (activeAlertsList) {
            activeAlertsList.textContent = this.renderActiveAlerts();
        }

        // Mettre à jour l'historique
        const historyList = document.getElementById('alert-history-list');
        if (historyList) {
            historyList.textContent = this.renderAlertHistory();
        }

        // Mettre à jour les stats
        this.updateStats();

        // Mettre à jour le bouton de surveillance
        const toggleBtn = document.getElementById('btn-toggle-monitoring');
        if (toggleBtn) {
            toggleBtn.textContent = this.isMonitoring ? 'Arrêter' : 'Démarrer';
            toggleBtn.className = this.isMonitoring ?
                'btn btn-sm btn-danger' : 'btn btn-sm btn-success';
        }
    }

    updateStats() {
        document.getElementById('active-alerts-count').textContent = this.activeAlerts.size;
        document.getElementById('thresholds-count').textContent = this.thresholds.size;

        if (this.lastCheckTime) {
            document.getElementById('last-check-time').textContent =
                this.formatTime(this.lastCheckTime);
        }
    }

    toggleConfiguration() {
        const configDiv = document.getElementById('alert-configuration');
        if (configDiv.style.display === 'none') {
            configDiv.style.display = 'block';
        } else {
            configDiv.style.display = 'none';
        }
    }

    showAlertNotification(alert) {
        // Créer une notification toast
        const notification = document.createElement('div');
        notification.className = `alert-notification notification-${alert.severity}`;
        notification.innerHTML = safeHTML`
            <div class="notification-icon">${this.getSeverityIcon(alert.severity)}</div>
            <div class="notification-content">
                <div class="notification-title">${alert.name}</div>
                <div class="notification-message">${alert.message}</div>
                <div class="notification-meta">
                    ${alert.countryCode} • ${this.formatTime(alert.timestamp)}
                </div>
            </div>
            <button class="notification-close" onclick="this.parentElement.remove()">&times;</button>
        `;

        document.body.appendChild(notification);

        // Auto-remove après 10 secondes
        setTimeout(() => {
            if (notification.parentNode) {
                notification.remove();
            }
        }, 10000);
    }

    showNotification(message, type = 'info') {
        const notification = document.createElement('div');
        notification.className = `notification notification-${type}`;
        notification.textContent = message;

        document.body.appendChild(notification);
        setTimeout(() => notification.remove(), 3000);
    }

    notifyNewAlerts() {
        // Jouer un son ou afficher une notification globale
        if (this.activeAlerts.size > 0) {
            // Mettre à jour le badge dans l'onglet
            const badge = document.getElementById('alert-count');
            if (badge) {
                badge.textContent = this.activeAlerts.size;
                badge.style.display = 'inline-block';
            }

            // Émettre un événement pour le dashboard
            const event = new CustomEvent('alertSystem:newAlerts', {
                detail: { count: this.activeAlerts.size }
            });
            document.dispatchEvent(event);
        }
    }

    dispatchAlertEvent(alert) {
        const event = new CustomEvent('alertSystem:alertTriggered', {
            detail: alert
        });
        document.dispatchEvent(event);
    }

    getSeverityIcon(severity) {
        const icons = {
            'critical': '🔥',
            'warning': '⚠️',
            'info': 'ℹ️',
            'success': '✅'
        };
        return icons[severity] || '🔔';
    }

    formatTime(timestamp) {
        const date = new Date(timestamp);
        return date.toLocaleTimeString('fr-FR', {
            hour: '2-digit',
            minute: '2-digit'
        });
    }

    // === API PUBLIQUE ===

    async loadAlerts() {
        await this.checkThresholds();
    }

    getActiveAlerts() {
        return Array.from(this.activeAlerts.values());
    }

    getAlertHistory() {
        return this.alertHistory;
    }

    getThresholds() {
        return Array.from(this.thresholds.values());
    }

    addCustomThreshold(threshold) {
        if (!threshold.id) {
            threshold.id = `custom_${Date.now()}`;
        }
        this.thresholds.set(threshold.id, threshold);
        this.saveThresholds();
        this.updateUI();
    }

    setMonitoringInterval(interval) {
        this.checkInterval = interval;
        if (this.isMonitoring) {
            this.stopMonitoring();
            this.startMonitoring();
        }
    }
}

// Export pour modules ES6
if (typeof module !== 'undefined') {
    module.exports = AlertSystem;
}

// Export global pour navigateur
if (typeof window !== 'undefined') {
    window.AlertSystem = AlertSystem;
    window.alertSystem = new AlertSystem(); // Instance globale optionnelle
}