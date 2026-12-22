/**
 * Système de modules pour le dashboard SDR
 * Gestion de l'enregistrement, initialisation et communication des modules
 *
 * @module sdr/modules
 * @version 1.0.0
 */

/**
 * Interface de base pour tous les modules SDR
 */
export class SDRModule {
    /**
     * Initialise un module SDR
     * @param {SDRDashboard} dashboard - Instance du dashboard principal
     */
    constructor(dashboard) {
        this.dashboard = dashboard;
        this.name = this.constructor.name;
        this.initialized = false;
        this.enabled = true;
    }

    /**
     * Initialise le module (à implémenter par les sous-classes)
     */
    async init() {
        this.initialized = true;
        console.log(`✅ Module ${this.name} initialisé`);
    }

    /**
     * Méthode appelée lors de la mise à jour de l'état
     * @param {Object} state - Nouvel état du dashboard
     */
    onStateUpdate(state) {
        // À implémenter par les sous-classes si nécessaire
    }

    /**
     * Méthode appelée lors de la destruction du module
     */
    destroy() {
        this.initialized = false;
        console.log(`🧹 Module ${this.name} détruit`);
    }

    /**
     * Active/désactive le module
     * @param {boolean} enabled - État d'activation
     */
    setEnabled(enabled) {
        this.enabled = enabled;
        console.log(`⚙️ Module ${this.name} ${enabled ? 'activé' : 'désactivé'}`);
    }
}

/**
 * Système de gestion des modules
 */
export class SDRModuleSystem {
    /**
     * Initialise le système de modules
     * @param {SDRDashboard} dashboard - Instance du dashboard principal
     */
    constructor(dashboard) {
        this.dashboard = dashboard;
        this.modules = new Map();
        this.moduleStates = new Map();
    }

    /**
     * Enregistre un module
     * @param {string} name - Nom du module
     * @param {Function} moduleClass - Classe du module
     * @returns {SDRModule} Instance du module créé
     */
    registerModule(name, moduleClass) {
        if (this.modules.has(name)) {
            console.warn(`⚠️ Module ${name} déjà enregistré`);
            return this.modules.get(name);
        }

        try {
            const moduleInstance = new moduleClass(this.dashboard);
            this.modules.set(name, moduleInstance);
            this.moduleStates.set(name, {
                enabled: true,
                initialized: false
            });

            console.log(`📦 Module ${name} enregistré`);
            return moduleInstance;
        } catch (error) {
            console.error(`❌ Erreur enregistrement module ${name}:`, error);
            throw error;
        }
    }

    /**
     * Initialise tous les modules enregistrés
     */
    async initAll() {
        const initPromises = [];

        for (const [name, module] of this.modules) {
            const state = this.moduleStates.get(name);
            if (state.enabled && !state.initialized) {
                initPromises.push(
                    module.init().then(() => {
                        state.initialized = true;
                        console.log(`✅ Module ${name} initialisé`);
                    }).catch(error => {
                        console.error(`❌ Erreur initialisation module ${name}:`, error);
                        state.initialized = false;
                    })
                );
            }
        }

        await Promise.all(initPromises);
        console.log(`🎯 Tous les modules initialisés (${initPromises.length} modules)`);
    }

    /**
     * Initialise un module spécifique
     * @param {string} name - Nom du module
     */
    async initModule(name) {
        if (!this.modules.has(name)) {
            throw new Error(`Module ${name} non enregistré`);
        }

        const module = this.modules.get(name);
        const state = this.moduleStates.get(name);

        if (!state.enabled) {
            console.warn(`⚠️ Module ${name} désactivé, impossible d'initialiser`);
            return;
        }

        if (state.initialized) {
            console.warn(`⚠️ Module ${name} déjà initialisé`);
            return;
        }

        try {
            await module.init();
            state.initialized = true;
            console.log(`✅ Module ${name} initialisé`);
        } catch (error) {
            console.error(`❌ Erreur initialisation module ${name}:`, error);
            throw error;
        }
    }

    /**
     * Désactive un module
     * @param {string} name - Nom du module
     */
    disableModule(name) {
        if (!this.modules.has(name)) {
            console.warn(`⚠️ Module ${name} non enregistré`);
            return;
        }

        const module = this.modules.get(name);
        const state = this.moduleStates.get(name);

        state.enabled = false;
        module.setEnabled(false);

        console.log(`⚙️ Module ${name} désactivé`);
    }

    /**
     * Active un module
     * @param {string} name - Nom du module
     */
    enableModule(name) {
        if (!this.modules.has(name)) {
            console.warn(`⚠️ Module ${name} non enregistré`);
            return;
        }

        const module = this.modules.get(name);
        const state = this.moduleStates.get(name);

        state.enabled = true;
        module.setEnabled(true);

        console.log(`⚙️ Module ${name} activé`);
    }

    /**
     * Récupère un module par son nom
     * @param {string} name - Nom du module
     * @returns {SDRModule} Instance du module
     */
    getModule(name) {
        if (!this.modules.has(name)) {
            throw new Error(`Module ${name} non enregistré`);
        }
        return this.modules.get(name);
    }

    /**
     * Liste tous les modules enregistrés
     * @returns {Array} Liste des modules
     */
    listModules() {
        return Array.from(this.modules.entries()).map(([name, module]) => ({
            name,
            className: module.constructor.name,
            enabled: this.moduleStates.get(name).enabled,
            initialized: this.moduleStates.get(name).initialized
        }));
    }

    /**
     * Notifie tous les modules d'un changement d'état
     * @param {Object} state - Nouvel état du dashboard
     */
    notifyAll(state) {
        for (const [name, module] of this.modules) {
            const moduleState = this.moduleStates.get(name);
            if (moduleState.enabled && moduleState.initialized) {
                try {
                    module.onStateUpdate(state);
                } catch (error) {
                    console.error(`❌ Erreur notification module ${name}:`, error);
                }
            }
        }
    }

    /**
     * Envoie un message à un module spécifique
     * @param {string} moduleName - Nom du module cible
     * @param {string} message - Type de message
     * @param {any} data - Données du message
     */
    sendMessage(moduleName, message, data) {
        if (!this.modules.has(moduleName)) {
            console.warn(`⚠️ Module ${moduleName} non enregistré`);
            return;
        }

        const module = this.modules.get(moduleName);
        const state = this.moduleStates.get(moduleName);

        if (!state.enabled || !state.initialized) {
            console.warn(`⚠️ Module ${moduleName} non actif`);
            return;
        }

        // Vérifier si le module a une méthode pour gérer le message
        if (typeof module.handleMessage === 'function') {
            try {
                module.handleMessage(message, data);
            } catch (error) {
                console.error(`❌ Erreur message module ${moduleName}:`, error);
            }
        } else {
            console.warn(`⚠️ Module ${moduleName} ne gère pas les messages`);
        }
    }

    /**
     * Envoie un message à tous les modules
     * @param {string} message - Type de message
     * @param {any} data - Données du message
     */
    broadcastMessage(message, data) {
        for (const [name, module] of this.modules) {
            const state = this.moduleStates.get(name);
            if (state.enabled && state.initialized) {
                if (typeof module.handleMessage === 'function') {
                    try {
                        module.handleMessage(message, data);
                    } catch (error) {
                        console.error(`❌ Erreur broadcast module ${name}:`, error);
                    }
                }
            }
        }
    }

    /**
     * Nettoie tous les modules
     */
    async destroyAll() {
        const destroyPromises = [];

        for (const [name, module] of this.modules) {
            const state = this.moduleStates.get(name);
            if (state.initialized) {
                destroyPromises.push(
                    Promise.resolve().then(() => {
                        module.destroy();
                        state.initialized = false;
                        console.log(`🧹 Module ${name} nettoyé`);
                    }).catch(error => {
                        console.error(`❌ Erreur nettoyage module ${name}:`, error);
                    })
                );
            }
        }

        await Promise.all(destroyPromises);
        this.modules.clear();
        this.moduleStates.clear();
        console.log('🧹 Tous les modules nettoyés');
    }

    /**
     * Récupère les statistiques du système de modules
     * @returns {Object} Statistiques
     */
    getStats() {
        let total = 0;
        let enabled = 0;
        let initialized = 0;

        for (const state of this.moduleStates.values()) {
            total++;
            if (state.enabled) enabled++;
            if (state.initialized) initialized++;
        }

        return {
            total,
            enabled,
            initialized,
            disabled: total - enabled,
            uninitialized: total - initialized
        };
    }
}

/**
 * Module de base pour les visualisations
 */
export class VisualizationModule extends SDRModule {
    constructor(dashboard) {
        super(dashboard);
        this.chart = null;
        this.containerId = null;
    }

    /**
     * Crée un conteneur pour la visualisation
     * @param {string} containerId - ID du conteneur
     */
    createContainer(containerId) {
        this.containerId = containerId;

        // Créer le conteneur s'il n'existe pas
        let container = document.getElementById(containerId);
        if (!container) {
            container = document.createElement('div');
            container.id = containerId;
            container.className = 'sdr-visualization-container';
            this.dashboard.rootElement.appendChild(container);
        }

        return container;
    }

    /**
     * Met à jour la visualisation
     * @param {Object} data - Données à visualiser
     */
    updateVisualization(data) {
        // À implémenter par les sous-classes
    }

    /**
     * Nettoie la visualisation
     */
    destroy() {
        if (this.chart) {
            this.chart.destroy();
            this.chart = null;
        }
        super.destroy();
    }
}

/**
 * Module de base pour les données en temps réel
 */
export class RealtimeModule extends SDRModule {
    constructor(dashboard) {
        super(dashboard);
        this.ws = null;
        this.reconnectAttempts = 0;
        this.maxReconnectAttempts = 5;
        this.reconnectDelay = 1000;
    }

    /**
     * Établit une connexion WebSocket
     * @param {string} url - URL WebSocket
     */
    connectWebSocket(url) {
        if (this.ws) {
            this.disconnectWebSocket();
        }

        try {
            this.ws = new WebSocket(url);

            this.ws.onopen = () => {
                console.log(`✅ WebSocket connecté: ${url}`);
                this.reconnectAttempts = 0;
                this.onWebSocketOpen();
            };

            this.ws.onmessage = (event) => {
                this.onWebSocketMessage(event);
            };

            this.ws.onerror = (error) => {
                console.error('❌ Erreur WebSocket:', error);
                this.onWebSocketError(error);
            };

            this.ws.onclose = (event) => {
                console.log(`🔌 WebSocket déconnecté: ${event.code} ${event.reason}`);
                this.onWebSocketClose(event);
                this.attemptReconnect(url);
            };

        } catch (error) {
            console.error('❌ Erreur création WebSocket:', error);
            this.attemptReconnect(url);
        }
    }

    /**
     * Déconnecte le WebSocket
     */
    disconnectWebSocket() {
        if (this.ws) {
            this.ws.close();
            this.ws = null;
        }
    }

    /**
     * Tente de se reconnecter
     * @param {string} url - URL WebSocket
     */
    attemptReconnect(url) {
        if (this.reconnectAttempts >= this.maxReconnectAttempts) {
            console.error(`❌ Nombre maximum de tentatives de reconnexion atteint (${this.maxReconnectAttempts})`);
            return;
        }

        this.reconnectAttempts++;
        const delay = this.reconnectDelay * Math.pow(2, this.reconnectAttempts - 1);

        console.log(`🔄 Tentative de reconnexion ${this.reconnectAttempts} dans ${delay}ms`);

        setTimeout(() => {
            this.connectWebSocket(url);
        }, delay);
    }

    /**
     * Envoie des données via WebSocket
     * @param {any} data - Données à envoyer
     */
    sendWebSocketData(data) {
        if (this.ws && this.ws.readyState === WebSocket.OPEN) {
            const message = typeof data === 'string' ? data : JSON.stringify(data);
            this.ws.send(message);
        } else {
            console.warn('⚠️ WebSocket non connecté, impossible d\'envoyer');
        }
    }

    /**
     * Méthode appelée lors de l'ouverture du WebSocket
     */
    onWebSocketOpen() {
        // À implémenter par les sous-classes
    }

    /**
     * Méthode appelée lors de la réception d'un message
     * @param {MessageEvent} event - Événement de message
     */
    onWebSocketMessage(event) {
        // À implémenter par les sous-classes
    }

    /**
     * Méthode appelée lors d'une erreur WebSocket
     * @param {Event} error - Événement d'erreur
     */
    onWebSocketError(error) {
        // À implémenter par les sous-classes
    }

    /**
     * Méthode appelée lors de la fermeture du WebSocket
     * @param {CloseEvent} event - Événement de fermeture
     */
    onWebSocketClose(event) {
        // À implémenter par les sous-classes
    }

    /**
     * Nettoie le module
     */
    destroy() {
        this.disconnectWebSocket();
        super.destroy();
    }
}