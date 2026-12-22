/**
 * Module de gestion des alertes SDR
 * Gère l'affichage et la notification des alertes et anomalies
 *
 * @module sdr/alerts
 * @version 1.0.0
 */

import { SDRModule } from './modules.js';
import { SDRUtils } from './utils.js';

/**
 * Module de gestion des alertes SDR
 */
export class AlertsModule extends SDRModule {
    /**
     * Initialise le module d'alertes
     * @param {SDRDashboard} dashboard - Instance du dashboard principal
     */
    constructor(dashboard) {
        super(dashboard);
        this.name = 'Alerts';
        this.containerId = 'sdr-alerts-container';
        this.alerts = [];
        this.filteredAlerts = [];
        this.currentFilter = 'all';
        this.alertSound = null;
        this.notificationPermission = null;
        this.unreadCount = 0;
    }

    /**
     * Initialise le module
     */
    async init() {
        await super.init();

        // Créer le conteneur
        this.createContainer();

        // Configurer les écouteurs d'événements
        this.setupEventListeners();

        // Initialiser les notifications
        this.initializeNotifications();

        console.log('✅ Module Alerts initialisé');
    }

    /**
     * Crée le conteneur pour les alertes
     */
    createContainer() {
        // Vérifier si le conteneur existe déjà
        let container = document.getElementById(this.containerId);
        if (!container) {
            container = document.createElement('div');
            container.id = this.containerId;
            container.className = 'sdr-alerts-module';

            // Insérer après la section d'alertes existante
            const alertsSection = document.querySelector('.sdr-section:has(h2 i.fa-bell)');
            if (alertsSection) {
                alertsSection.parentNode.insertBefore(container, alertsSection.nextSibling);
            } else {
                this.dashboard.rootElement.appendChild(container);
            }
        }

        this.container = container;
    }

    /**
     * Configure les écouteurs d'événements
     */
    setupEventListeners() {
        // Écouteur pour les mises à jour d'état
        this.dashboard.modules.registerModule(this.name, this);

        // Écouteurs pour les filtres
        document.addEventListener('sdr:alerts:filter', (event) => {
            this.setFilter(event.detail.filter);
        });

        document.addEventListener('sdr:alerts:clear', () => {
            this.clearAlerts();
        });

        document.addEventListener('sdr:alerts:mark-all-read', () => {
            this.markAllAsRead();
        });

        // Écouteur pour les nouvelles alertes
        document.addEventListener('sdr:alerts:new', (event) => {
            this.handleNewAlert(event.detail.alert);
        });
    }

    /**
     * Initialise le système de notifications
     */
    initializeNotifications() {
        // Vérifier la permission de notifications
        if ('Notification' in window) {
            this.notificationPermission = Notification.permission;

            if (this.notificationPermission === 'default') {
                // Demander la permission
                Notification.requestPermission().then(permission => {
                    this.notificationPermission = permission;
                    console.log(`📢 Permission notifications: ${permission}`);
                });
            }
        }

        // Charger le son d'alerte
        this.alertSound = new Audio('data:audio/wav;base64,UklGRigAAABXQVZFZm10IBIAAAABAAEAQB8AAEAfAAABAAgAZGF0YQ');

        console.log('🔔 Système de notifications initialisé');
    }

    /**
     * Met à jour l'affichage avec les alertes
     */
    updateDisplay() {
        if (!this.container) return;

        // Appliquer les filtres
        this.applyFilter();

        const contentHtml = `
            <div class="sdr-alerts-content">
                ${this.renderAlertsHeader()}
                ${this.renderAlertsControls()}
                ${this.renderAlertsList()}
                ${this.renderAlertsStats()}
            </div>
        `;

        this.container.innerHTML = contentHtml;

        // Ajouter les écouteurs d'événements
        this.addAlertsEventListeners();
    }

    /**
     * Génère l'en-tête des alertes
     */
    renderAlertsHeader() {
        const unreadBadge = this.unreadCount > 0 ? `<span class="unread-badge">${this.unreadCount}</span>` : '';

        return `
            <div class="sdr-alerts-header">
                <h2>
                    <i class="fas fa-bell"></i>
                    Alertes & Anomalies
                    ${unreadBadge}
                </h2>
                <div class="alerts-actions">
                    <button class="sdr-btn sdr-btn-secondary" id="refresh-alerts">
                        <i class="fas fa-sync"></i>
                    </button>
                    <button class="sdr-btn sdr-btn-secondary" id="mark-all-read">
                        <i class="fas fa-check-double"></i>
                    </button>
                    <button class="sdr-btn sdr-btn-danger" id="clear-alerts">
                        <i class="fas fa-trash"></i>
                    </button>
                </div>
            </div>
        `;
    }

    /**
     * Génère les contrôles d'alertes
     */
    renderAlertsControls() {
        return `
            <div class="sdr-alerts-controls">
                <div class="controls-section">
                    <label>Filtrer par niveau:</label>
                    <div class="filter-buttons">
                        <button class="filter-btn ${this.currentFilter === 'all' ? 'active' : ''}" data-filter="all">
                            Toutes
                        </button>
                        <button class="filter-btn ${this.currentFilter === 'critical' ? 'active' : ''}" data-filter="critical">
                            Critiques
                        </button>
                        <button class="filter-btn ${this.currentFilter === 'warning' ? 'active' : ''}" data-filter="warning">
                            Avertissements
                        </button>
                        <button class="filter-btn ${this.currentFilter === 'info' ? 'active' : ''}" data-filter="info">
                            Informations
                        </button>
                    </div>
                </div>
                <div class="controls-section">
                    <label>Filtrer par état:</label>
                    <div class="filter-buttons">
                        <button class="filter-btn" data-filter="unread">
                            Non lues <span class="filter-count">${this.getUnreadCount()}</span>
                        </button>
                        <button class="filter-btn" data-filter="read">
                            Lues
                        </button>
                    </div>
                </div>
            </div>
        `;
    }

    /**
     * Génère la liste des alertes
     */
    renderAlertsList() {
        if (!this.filteredAlerts.length) {
            return `
                <div class="sdr-alerts-list">
                    <div class="no-alerts">
                        <i class="fas fa-check-circle"></i>
                        <h3>Aucune alerte</h3>
                        <p>Tout fonctionne normalement</p>
                    </div>
                </div>
            `;
        }

        return `
            <div class="sdr-alerts-list">
                ${this.filteredAlerts.map(alert => this.renderAlertItem(alert)).join('')}
            </div>
        `;
    }

    /**
     * Génère un élément d'alerte
     * @param {Object} alert - Données de l'alerte
     */
    renderAlertItem(alert) {
        const alertClass = SDRUtils.getAlertLevelClass(alert.level);
        const readClass = alert.read ? 'read' : 'unread';
        const timestamp = alert.timestamp ? SDRUtils.formatDateTime(alert.timestamp) : 'N/A';

        return `
            <div class="sdr-alert-item ${alertClass} ${readClass}" data-alert-id="${alert.id}">
                <div class="alert-header">
                    <div class="alert-level">
                        <i class="fas ${this.getAlertIcon(alert.level)}"></i>
                        <span>${alert.level}</span>
                    </div>
                    <div class="alert-meta">
                        <span class="alert-time">${timestamp}</span>
                        <span class="alert-zone">${alert.zone || 'Global'}</span>
                        ${!alert.read ? '<span class="alert-unread">Nouveau</span>' : ''}
                    </div>
                </div>
                <div class="alert-body">
                    <h4 class="alert-title">${alert.title || 'Alerte SDR'}</h4>
                    <p class="alert-message">${alert.message || alert.description || 'Aucun message'}</p>
                </div>
                <div class="alert-footer">
                    <div class="alert-actions">
                        <button class="action-btn read-btn" title="${alert.read ? 'Marquer non lue' : 'Marquer lue'}">
                            <i class="fas ${alert.read ? 'fa-envelope' : 'fa-envelope-open'}"></i>
                        </button>
                        <button class="action-btn details-btn" title="Détails">
                            <i class="fas fa-info-circle"></i>
                        </button>
                        <button class="action-btn dismiss-btn" title="Ignorer">
                            <i class="fas fa-times"></i>
                        </button>
                    </div>
                    <div class="alert-source">
                        Source: ${alert.source || 'Système'}
                    </div>
                </div>
            </div>
        `;
    }

    /**
     * Génère les statistiques d'alertes
     */
    renderAlertsStats() {
        const criticalCount = this.alerts.filter(a => a.level === 'CRITICAL').length;
        const warningCount = this.alerts.filter(a => a.level === 'WARNING').length;
        const infoCount = this.alerts.filter(a => a.level === 'INFO').length;

        return `
            <div class="sdr-alerts-stats">
                <div class="stats-grid">
                    <div class="stat-item stat-critical">
                        <div class="stat-value">${criticalCount}</div>
                        <div class="stat-label">Critiques</div>
                    </div>
                    <div class="stat-item stat-warning">
                        <div class="stat-value">${warningCount}</div>
                        <div class="stat-label">Avertissements</div>
                    </div>
                    <div class="stat-item stat-info">
                        <div class="stat-value">${infoCount}</div>
                        <div class="stat-label">Informations</div>
                    </div>
                    <div class="stat-item stat-total">
                        <div class="stat-value">${this.alerts.length}</div>
                        <div class="stat-label">Total</div>
                    </div>
                </div>
            </div>
        `;
    }

    /**
     * Ajoute les écouteurs d'événements pour les alertes
     */
    addAlertsEventListeners() {
        // Boutons de contrôle
        document.getElementById('refresh-alerts')?.addEventListener('click', () => this.refreshData());
        document.getElementById('mark-all-read')?.addEventListener('click', () => this.markAllAsRead());
        document.getElementById('clear-alerts')?.addEventListener('click', () => this.clearAlerts());

        // Boutons de filtre
        document.querySelectorAll('.filter-btn').forEach(btn => {
            btn.addEventListener('click', (e) => {
                const filter = e.target.dataset.filter;
                this.setFilter(filter);
            });
        });

        // Actions sur les alertes
        document.querySelectorAll('.sdr-alert-item').forEach(item => {
            const alertId = item.dataset.alertId;

            // Bouton lecture
            item.querySelector('.read-btn')?.addEventListener('click', (e) => {
                e.stopPropagation();
                this.toggleReadStatus(alertId);
            });

            // Bouton détails
            item.querySelector('.details-btn')?.addEventListener('click', (e) => {
                e.stopPropagation();
                this.showAlertDetails(alertId);
            });

            // Bouton ignorer
            item.querySelector('.dismiss-btn')?.addEventListener('click', (e) => {
                e.stopPropagation();
                this.dismissAlert(alertId);
            });

            // Clic sur l'alerte
            item.addEventListener('click', () => {
                this.showAlertDetails(alertId);
            });
        });
    }

    /**
     * Obtient l'icône appropriée pour un niveau d'alerte
     * @param {string} level - Niveau d'alerte
     * @returns {string} Classe Font Awesome
     */
    getAlertIcon(level) {
        const icons = {
            'CRITICAL': 'fa-exclamation-circle',
            'WARNING': 'fa-exclamation-triangle',
            'ERROR': 'fa-times-circle',
            'INFO': 'fa-info-circle'
        };
        return icons[level] || 'fa-bell';
    }

    /**
     * Obtient le nombre d'alertes non lues
     * @returns {number} Nombre d'alertes non lues
     */
    getUnreadCount() {
        return this.alerts.filter(alert => !alert.read).length;
    }

    /**
     * Définit le filtre d'alertes
     * @param {string} filter - Filtre à appliquer
     */
    setFilter(filter) {
        this.currentFilter = filter;

        // Mettre à jour les boutons de filtre
        document.querySelectorAll('.filter-btn').forEach(btn => {
            btn.classList.toggle('active', btn.dataset.filter === filter);
        });

        // Appliquer le filtre
        this.applyFilter();

        // Mettre à jour l'affichage
        this.updateDisplay();
    }

    /**
     * Applique le filtre actuel aux alertes
     */
    applyFilter() {
        if (this.currentFilter === 'all') {
            this.filteredAlerts = [...this.alerts];
        } else if (this.currentFilter === 'unread') {
            this.filteredAlerts = this.alerts.filter(alert => !alert.read);
        } else if (this.currentFilter === 'read') {
            this.filteredAlerts = this.alerts.filter(alert => alert.read);
        } else {
            this.filteredAlerts = this.alerts.filter(alert =>
                alert.level?.toLowerCase() === this.currentFilter?.toLowerCase()
            );
        }

        // Trier par date (les plus récentes en premier)
        this.filteredAlerts.sort((a, b) => {
            const timeA = a.timestamp ? new Date(a.timestamp).getTime() : 0;
            const timeB = b.timestamp ? new Date(b.timestamp).getTime() : 0;
            return timeB - timeA;
        });
    }

    /**
     * Rafraîchit les données d'alertes
     */
    async refreshData() {
        try {
            const response = await this.dashboard.fetchData('/alerts?limit=50');
            this.alerts = response.data?.alerts || [];

            // Mettre à jour le compteur de non lus
            this.unreadCount = this.getUnreadCount();

            // Mettre à jour l'affichage
            this.updateDisplay();

            console.log(`🔔 Alertes rafraîchies: ${this.alerts.length} alertes`);
        } catch (error) {
            console.error('❌ Erreur rafraîchissement alertes:', error);
        }
    }

    /**
     * Marque toutes les alertes comme lues
     */
    markAllAsRead() {
        this.alerts.forEach(alert => {
            alert.read = true;
        });
        this.unreadCount = 0;
        this.updateDisplay();
        SDRUtils.showNotification('Toutes les alertes marquées comme lues', 'success');
    }

    /**
     * Efface toutes les alertes
     */
    clearAlerts() {
        if (confirm('Voulez-vous vraiment effacer toutes les alertes ?')) {
            this.alerts = [];
            this.filteredAlerts = [];
            this.unreadCount = 0;
            this.updateDisplay();
            SDRUtils.showNotification('Toutes les alertes effacées', 'success');
        }
    }

    /**
     * Bascule le statut de lecture d'une alerte
     * @param {string} alertId - ID de l'alerte
     */
    toggleReadStatus(alertId) {
        const alert = this.alerts.find(a => a.id === alertId);
        if (alert) {
            alert.read = !alert.read;
            this.unreadCount = this.getUnreadCount();
            this.updateDisplay();
        }
    }

    /**
     * Affiche les détails d'une alerte
     * @param {string} alertId - ID de l'alerte
     */
    showAlertDetails(alertId) {
        const alert = this.alerts.find(a => a.id === alertId);
        if (!alert) return;

        // Marquer comme lue
        if (!alert.read) {
            alert.read = true;
            this.unreadCount = this.getUnreadCount();
        }

        // Créer une modale avec les détails
        const modalHtml = `
            <div class="alert-details-modal">
                <div class="modal-header">
                    <h3>
                        <i class="fas ${this.getAlertIcon(alert.level)}"></i>
                        ${alert.title || 'Détails de l\'alerte'}
                    </h3>
                    <button class="modal-close">&times;</button>
                </div>
                <div class="modal-body">
                    <div class="alert-details-grid">
                        <div class="detail-item">
                            <label>Niveau:</label>
                            <span class="alert-level ${SDRUtils.getAlertLevelClass(alert.level)}">
                                ${alert.level}
                            </span>
                        </div>
                        <div class="detail-item">
                            <label>Date:</label>
                            <span>${alert.timestamp ? SDRUtils.formatDateTime(alert.timestamp, true) : 'N/A'}</span>
                        </div>
                        <div class="detail-item">
                            <label>Zone:</label>
                            <span>${alert.zone || 'Global'}</span>
                        </div>
                        <div class="detail-item">
                            <label>Source:</label>
                            <span>${alert.source || 'Système'}</span>
                        </div>
                    </div>
                    <div class="alert-message-full">
                        <label>Message:</label>
                        <p>${alert.message || alert.description || 'Aucun message'}</p>
                    </div>
                    ${alert.details ? `
                        <div class="alert-additional-details">
                            <label>Détails supplémentaires:</label>
                            <pre>${JSON.stringify(alert.details, null, 2)}</pre>
                        </div>
                    ` : ''}
                </div>
                <div class="modal-footer">
                    <button class="sdr-btn sdr-btn-secondary" id="close-details">
                        Fermer
                    </button>
                </div>
            </div>
        `;

        // Afficher la modale
        SDRUtils.showNotification('Détails de l\'alerte affichés', 'info');
    }

    /**
     * Ignore une alerte
     * @param {string} alertId - ID de l'alerte
     */
    dismissAlert(alertId) {
        this.alerts = this.alerts.filter(a => a.id !== alertId);
        this.unreadCount = this.getUnreadCount();
        this.updateDisplay();
        SDRUtils.showNotification('Alerte ignorée', 'info');
    }

    /**
     * Gère une nouvelle alerte
     * @param {Object} alert - Nouvelle alerte
     */
    handleNewAlert(alert) {
        // Ajouter l'alerte
        this.alerts.unshift({
            ...alert,
            id: alert.id || SDRUtils.generateId(),
            timestamp: alert.timestamp || new Date().toISOString(),
            read: false
        });

        // Mettre à jour le compteur
        this.unreadCount = this.getUnreadCount();

        // Jouer un son d'alerte (si critique)
        if (alert.level === 'CRITICAL' && this.alertSound) {
            this.alertSound.play().catch(console.error);
        }

        // Afficher une notification système
        this.showSystemNotification(alert);

        // Mettre à jour l'affichage
        this.updateDisplay();
    }

    /**
     * Affiche une notification système
     * @param {Object} alert - Alerte à notifier
     */
    showSystemNotification(alert) {
        if (this.notificationPermission !== 'granted') return;

        const options = {
            body: alert.message || alert.description || 'Nouvelle alerte SDR',
            icon: '/static/favicon.ico',
            tag: 'sdr-alert',
            requireInteraction: alert.level === 'CRITICAL'
        };

        new Notification(`Alerte SDR: ${alert.level}`, options);
    }

    /**
     * Méthode appelée lors de la mise à jour de l'état
     * @param {Object} state - Nouvel état du dashboard
     */
    onStateUpdate(state) {
        if (state.alerts && JSON.stringify(state.alerts) !== JSON.stringify(this.alerts)) {
            this.alerts = state.alerts.map(alert => ({
                ...alert,
                read: alert.read || false
            }));
            this.unreadCount = this.getUnreadCount();
            this.updateDisplay();
        }
    }

    /**
     * Nettoie le module
     */
    destroy() {
        if (this.container) {
            this.container.remove();
        }
        super.destroy();
    }
}