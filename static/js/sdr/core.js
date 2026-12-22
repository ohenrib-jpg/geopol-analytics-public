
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
 * Module principal du dashboard SDR
 * Gestion d'état centralisée et coordination des modules
 *
 * @module sdr/core
 * @version 1.0.0
 */

/**
 * Classe principale du dashboard SDR
 * Gère l'état global, les appels API et la coordination des modules
 */
export class SDRDashboard {
    /**
     * Initialise le dashboard SDR
     * @param {Object} config - Configuration du dashboard
     * @param {string} config.apiBaseUrl - URL de base des APIs SDR
     * @param {boolean} config.autoRefresh - Activer le rafraîchissement automatique
     * @param {number} config.refreshInterval - Intervalle de rafraîchissement en ms
     */
    constructor(config) {
        this.apiBaseUrl = config.apiBaseUrl || '/api/sdr/dashboard';
        this.autoRefresh = config.autoRefresh || false;
        this.refreshInterval = config.refreshInterval || 30000;

        // État global du dashboard
        this.state = {
            globalMetrics: null,
            zoneMetrics: [],
            alerts: [],
            activity: [],
            network: null,
            lastUpdate: null,
            isLoading: false,
            error: null
        };

        // Modules enregistrés
        this.modules = new Map();

        // Timer de rafraîchissement
        this.refreshTimer = null;

        // Élément DOM racine
        this.rootElement = null;

        console.log('🔧 SDRDashboard initialisé avec config:', config);
    }

    /**
     * Initialise le dashboard
     * @param {HTMLElement} rootElement - Élément DOM racine (optionnel)
     */
    async init(rootElement = null) {
        this.rootElement = rootElement || document.getElementById('sdr-app');

        if (!this.rootElement) {
            console.error('❌ Élément DOM #sdr-app non trouvé');
            return;
        }

        // Charger les modules
        await this.loadModules();

        // Charger les données initiales
        await this.loadInitialData();

        // Configurer les écouteurs d'événements
        this.setupEventListeners();

        // Démarrer le rafraîchissement automatique si activé
        if (this.autoRefresh) {
            this.startAutoRefresh();
        }

        console.log('✅ SDRDashboard initialisé avec succès');
    }

    /**
     * Charge les modules SDR
     */
    async loadModules() {
        // Les modules seront importés dynamiquement par l'application
        console.log('📦 Chargement des modules SDR...');

        // Cette méthode sera étendue pour charger des modules spécifiques
        // Ex: await import('./activity.js');
        // Ex: await import('./network.js');
    }

    /**
     * Charge les données initiales depuis les APIs
     */
    async loadInitialData() {
        this.updateState({ isLoading: true, error: null });

        try {
            // Charger les données en parallèle
            // Note: summary et alerts sont sous apiBaseUrl (/api/v1/sdr/dashboard/*)
            // activity et network sont sous l'API principale (/api/v1/sdr/*)
            const apiBase = '/api/v1/sdr';
            const [summary, alerts, activity, network] = await Promise.all([
                this.fetchData('/summary'),
                this.fetchData('/alerts?limit=10'),
                fetch(`${apiBase}/activity/current`).then(r => r.json()).catch(() => ({ success: false, frequencies: [] })),
                fetch(`${apiBase}/network/health`).then(r => r.json()).catch(() => ({ success: false }))
            ]);

            // Mettre à jour l'état
            this.updateState({
                globalMetrics: summary.data?.global || null,
                zoneMetrics: summary.data?.zones ? Object.values(summary.data.zones) : [],
                alerts: alerts.data?.alerts || alerts.alerts || [],
                activity: activity.frequencies || activity.data?.frequencies || [],
                network: network.success ? network : null,
                isLoading: false,
                lastUpdate: new Date()
            });

            console.log('📊 Données chargées:', {
                global: !!summary.data?.global,
                zones: this.state.zoneMetrics.length,
                alerts: this.state.alerts.length,
                activity: this.state.activity.length,
                network: !!this.state.network
            });

        } catch (error) {
            console.error('❌ Erreur chargement données:', error);
            this.updateState({
                isLoading: false,
                error: error.message
            });
        }
    }

    /**
     * Effectue un appel API
     * @param {string} endpoint - Endpoint API (sans la base)
     * @returns {Promise<Object>} Données de l'API
     */
    async fetchData(endpoint) {
        const url = `${this.apiBaseUrl}${endpoint}`;
        console.log(`🌐 Appel API: ${url}`);

        try {
            const response = await fetch(url);

            if (!response.ok) {
                throw new Error(`HTTP ${response.status}: ${response.statusText}`);
            }

            const data = await response.json();

            if (!data.success) {
                throw new Error(data.error || 'Erreur API');
            }

            return data;
        } catch (error) {
            console.error(`❌ Erreur API ${endpoint}:`, error);
            throw error;
        }
    }

    /**
     * Met à jour l'état global
     * @param {Object} newState - Nouvelles valeurs d'état
     */
    updateState(newState) {
        this.state = { ...this.state, ...newState };
        console.log('🔄 État mis à jour:', newState);

        // Notifier les modules du changement d'état
        this.notifyModules();

        // Mettre à jour les éléments statiques (header, footer)
        this.updateStaticElements();

        // Mettre à jour l'interface utilisateur
        this.render();
    }

    /**
     * Notifie tous les modules d'un changement d'état
     */
    notifyModules() {
        for (const [name, module] of this.modules) {
            if (typeof module.onStateUpdate === 'function') {
                module.onStateUpdate(this.state);
            }
        }
    }

    /**
     * Met à jour les éléments statiques du template (header, footer)
     */
    updateStaticElements() {
        // Mettre à jour l'heure de dernière mise à jour
        const lastUpdateElement = document.getElementById('last-update-time');
        if (lastUpdateElement && this.state.lastUpdate) {
            lastUpdateElement.textContent = this.state.lastUpdate.toLocaleTimeString();
        }

        // Mettre à jour les métriques réseau dans le footer
        const netSummary = this.state.network?.summary || this.state.network?.data?.summary;
        if (netSummary) {
            const networkMetricsElement = document.getElementById('network-metrics');
            if (networkMetricsElement) {
                const summary = netSummary;
                networkMetricsElement.innerHTML = safeHTML`
                    <div class="flex flex-col items-center">
                        <span class="text-sm text-slate-300">En ligne:</span>
                        <span class="metric-value online text-xl font-bold">${summary.online || 0}</span>
                    </div>
                    <div class="flex flex-col items-center">
                        <span class="text-sm text-slate-300">Hors ligne:</span>
                        <span class="metric-value offline text-xl font-bold">${summary.offline || 0}</span>
                    </div>
                    <div class="flex flex-col items-center">
                        <span class="text-sm text-slate-300">Latence moyenne:</span>
                        <span class="text-xl font-bold">${summary.avg_latency ? summary.avg_latency.toFixed(0) : 'N/A'} ms</span>
                    </div>
                `;
            }
        }
    }

    /**
     * Enregistre un module
     * @param {string} name - Nom du module
     * @param {Object} module - Instance du module
     */
    registerModule(name, module) {
        this.modules.set(name, module);
        console.log(`📦 Module enregistré: ${name}`);
    }

    /**
     * Configure les écouteurs d'événements
     */
    setupEventListeners() {
        // Écouteur pour le rafraîchissement manuel via événement custom
        document.addEventListener('sdr:refresh', () => {
            this.loadInitialData();
        });

        // Écouteur pour le bouton de rafraîchissement dans le header
        const refreshButton = document.getElementById('sdr-refresh-btn');
        if (refreshButton) {
            refreshButton.addEventListener('click', () => {
                document.dispatchEvent(new Event('sdr:refresh'));
            });
        }

        // Écouteur pour déclencher un scan FFT immédiat puis rafraîchir
        // Priorité au collecteur browser (WebSocket WebSDR direct) si disponible
        document.addEventListener('sdr:scan', () => {
            if (typeof window.triggerBrowserFFTScan === 'function') {
                // Le collecteur browser gère tout (scan + envoi backend + refresh)
                window.triggerBrowserFFTScan();
            } else {
                // Fallback : scan serveur (simulation)
                fetch('/api/v1/sdr/activity/scan', { method: 'POST' })
                    .then(() => this.loadInitialData())
                    .catch(err => console.warn('[SDR] Erreur scan:', err));
            }
        });

        // Écouteur pour le démarrage/arrêt du monitoring
        document.addEventListener('sdr:monitoring:toggle', (event) => {
            this.toggleMonitoring(event.detail.enabled);
        });

        console.log('🎯 Écouteurs d\'événements configurés');
    }

    /**
     * Démarre le rafraîchissement automatique
     */
    startAutoRefresh() {
        if (this.refreshTimer) {
            clearInterval(this.refreshTimer);
        }

        this.refreshTimer = setInterval(() => {
            this.loadInitialData();
        }, this.refreshInterval);

        console.log(`🔄 Rafraîchissement automatique activé (${this.refreshInterval}ms)`);
    }

    /**
     * Arrête le rafraîchissement automatique
     */
    stopAutoRefresh() {
        if (this.refreshTimer) {
            clearInterval(this.refreshTimer);
            this.refreshTimer = null;
            console.log('⏹️ Rafraîchissement automatique arrêté');
        }
    }

    /**
     * Bascule l'état du monitoring
     * @param {boolean} enabled - Activer/désactiver
     */
    async toggleMonitoring(enabled) {
        const endpoint = enabled ? '/monitoring/start' : '/monitoring/stop';
        const method = 'POST';

        try {
            const response = await fetch(`${this.apiBaseUrl}${endpoint}`, { method });
            const data = await response.json();

            if (data.success) {
                console.log(`✅ Monitoring ${enabled ? 'démarré' : 'arrêté'}`);
                this.updateState({ monitoringActive: enabled });
            } else {
                throw new Error(data.error);
            }
        } catch (error) {
            console.error(`❌ Erreur monitoring:`, error);
        }
    }

    /**
     * Rendu de l'interface utilisateur
     */
    render() {
        if (!this.rootElement) return;

        // Rendu basique avec état de chargement
        if (this.state.isLoading) {
            this.rootElement.innerHTML = this.renderLoading();
            return;
        }

        // Rendu d'erreur
        if (this.state.error) {
            this.rootElement.innerHTML = this.renderError();
            return;
        }

        // Rendu normal
        this.rootElement.innerHTML = this.renderDashboard();
    }

    /**
     * Génère le HTML de chargement
     */
    renderLoading() {
        return `
            <div class="sdr-loading">
                <div class="radar-sweep"></div>
                <p>Chargement des données SDR...</p>
            </div>
        `;
    }

    /**
     * Génère le HTML d'erreur
     */
    renderError() {
        return `
            <div class="sdr-error">
                <div class="error-icon">
                    <i class="fas fa-exclamation-triangle"></i>
                </div>
                <h3>Erreur de chargement</h3>
                <p>${this.state.error || 'Une erreur est survenue'}</p>
                <button class="sdr-btn sdr-btn-primary" onclick="document.dispatchEvent(new Event('sdr:refresh'))">
                    <i class="fas fa-sync"></i> Réessayer
                </button>
            </div>
        `;
    }

    /**
     * Génère le HTML du dashboard
     */
    renderDashboard() {
        return `
            <div class="sdr-dashboard">
                <!-- Grille de contenu -->
                <div class="grid grid-cols-1 lg:grid-cols-2 gap-6">
                    <!-- Colonne gauche : Métriques et zones -->
                    <div class="space-y-6">
                        ${this.renderGlobalMetrics()}
                        ${this.renderZoneMetrics()}
                    </div>

                    <!-- Colonne droite : Activité et alertes -->
                    <div class="space-y-6">
                        ${this.renderActivity()}
                        ${this.renderAlerts()}
                    </div>
                </div>
            </div>
        `;
    }

    /**
     * Génère le header du dashboard
     */
    renderHeader() {
        const lastUpdate = this.state.lastUpdate
            ? `Dernière mise à jour: ${this.state.lastUpdate.toLocaleTimeString()}`
            : 'Chargement...';

        return `
            <header class="sdr-header">
                <div class="sdr-header-title">
                    <h1>
                        <i class="fas fa-broadcast-tower"></i>
                        Dashboard SDR
                    </h1>
                    <p class="sdr-subtitle">Surveillance réseau SDR en temps réel</p>
                </div>
                <div class="sdr-header-actions">
                    <button class="sdr-btn sdr-btn-secondary" onclick="document.dispatchEvent(new Event('sdr:refresh'))">
                        <i class="fas fa-sync"></i> Rafraîchir
                    </button>
                    <div class="sdr-last-update">${lastUpdate}</div>
                </div>
            </header>
        `;
    }

    /**
     * Génère les métriques globales
     */
    renderGlobalMetrics() {
        if (!this.state.globalMetrics) return '';

        const { total_active, total_inactive, total_stations, availability_rate } = this.state.globalMetrics;

        return `
            <section class="mb-8">
                <h2 class="text-2xl font-bold mb-4 text-white flex items-center gap-2">
                    <i class="fas fa-globe"></i> Métriques Globales
                </h2>
                <div class="grid grid-cols-2 md:grid-cols-4 gap-4">
                    <div class="bg-slate-800 border border-blue-500 rounded-lg p-4 shadow-lg hover:shadow-blue-500/50 transition-shadow">
                        <div class="text-3xl font-bold text-white">${total_active}</div>
                        <div class="text-sm text-slate-300">Stations Actives</div>
                    </div>
                    <div class="bg-slate-800 border border-blue-500 rounded-lg p-4 shadow-lg hover:shadow-blue-500/50 transition-shadow">
                        <div class="text-3xl font-bold text-white">${total_inactive}</div>
                        <div class="text-sm text-slate-300">Stations Inactives</div>
                    </div>
                    <div class="bg-slate-800 border border-blue-500 rounded-lg p-4 shadow-lg hover:shadow-blue-500/50 transition-shadow">
                        <div class="text-3xl font-bold text-white">${total_stations}</div>
                        <div class="text-sm text-slate-300">Total Stations</div>
                    </div>
                    <div class="bg-slate-800 border border-blue-500 rounded-lg p-4 shadow-lg hover:shadow-blue-500/50 transition-shadow">
                        <div class="text-3xl font-bold text-white">${(availability_rate * 100).toFixed(1)}%</div>
                        <div class="text-sm text-slate-300">Taux Disponibilité</div>
                    </div>
                </div>
            </section>
        `;
    }

    /**
     * Génère les métriques par zone
     */
    renderZoneMetrics() {
        if (!this.state.zoneMetrics.length) return '';

        return `
            <section class="mb-8">
                <h2 class="text-2xl font-bold mb-4 text-white flex items-center gap-2">
                    <i class="fas fa-map"></i> Métriques par Zone
                </h2>
                <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
                    ${this.state.zoneMetrics.map(zone => `
                        <div class="bg-slate-800 border border-slate-700 rounded-lg p-4 shadow">
                            <div class="flex justify-between items-center mb-3">
                                <h3 class="text-lg font-semibold text-white">${zone.name}</h3>
                                <span class="zone-status status-${zone.status} px-2 py-1 rounded text-xs font-bold">${zone.status}</span>
                            </div>
                            <div class="space-y-2">
                                <div class="flex justify-between">
                                    <span class="text-sm text-slate-300">Actives:</span>
                                    <span class="text-sm font-medium text-white">${zone.active}</span>
                                </div>
                                <div class="flex justify-between">
                                    <span class="text-sm text-slate-300">Disponibilité:</span>
                                    <span class="text-sm font-medium text-white">${(zone.availability_rate * 100).toFixed(1)}%</span>
                                </div>
                                <div class="flex justify-between">
                                    <span class="text-sm text-slate-300">Anomalies:</span>
                                    <span class="text-sm font-medium text-white">${zone.anomaly_count}</span>
                                </div>
                            </div>
                        </div>
                    `).join('')}
                </div>
            </section>
        `;
    }

    /**
     * Génère l'activité spectrale avec tendances quotidiennes
     */
    renderActivity() {
        if (!this.state.activity.length) return '';

        // Timestamp du dernier scan (premier item)
        const lastScanRaw = this.state.activity[0]?.timestamp;
        const lastScanStr = lastScanRaw
            ? new Date(lastScanRaw).toLocaleTimeString()
            : '–';
        const freqCount = this.state.activity.length;

        // Indicateur source globale
        const hasReal = this.state.activity.some(f => f.source === 'real');
        const srcGlobalBadge = hasReal
            ? '<span style="background:#14532d;color:#4ade80;padding:2px 6px;border-radius:4px;font-size:9px;vertical-align:middle">LIVE</span>'
            : '<span style="background:#1e293b;color:#94a3b8;padding:2px 6px;border-radius:4px;font-size:9px;vertical-align:middle">SIM</span>';

        // Barres mini-tendance pour chaque fréquence (signal_count max visual)
        const maxCount = Math.max(...this.state.activity.map(f => f.signal_count || 0), 1);

        return `
            <section class="mb-8">
                <div class="flex items-center justify-between mb-4">
                    <h2 class="text-2xl font-bold text-white flex items-center gap-2">
                        <i class="fas fa-chart-line"></i> Activité Spectrale
                        <span class="text-xs font-normal text-slate-400 ml-2">(${freqCount} fréquences surveillées)</span>
                        ${srcGlobalBadge}
                    </h2>
                    <div class="flex items-center gap-3">
                        <span class="text-xs text-slate-400">
                            <i class="fas fa-clock"></i> Scan: ${lastScanStr}
                        </span>
                        <button id="sdr-scan-btn"
                                onclick="document.dispatchEvent(new CustomEvent('sdr:scan'))"
                                class="px-2 py-1 text-xs bg-blue-600 hover:bg-blue-700 text-white rounded">
                            <i class="fas fa-sync-alt"></i> Scanner
                        </button>
                    </div>
                </div>
                <div class="overflow-x-auto">
                    <table class="min-w-full divide-y divide-slate-700">
                        <thead class="bg-slate-800">
                            <tr>
                                <th class="px-4 py-3 text-left text-xs font-medium text-slate-300 uppercase tracking-wider">Fréquence</th>
                                <th class="px-4 py-3 text-left text-xs font-medium text-slate-300 uppercase tracking-wider">Nom</th>
                                <th class="px-4 py-3 text-left text-xs font-medium text-slate-300 uppercase tracking-wider">Catégorie</th>
                                <th class="px-4 py-3 text-left text-xs font-medium text-slate-300 uppercase tracking-wider">Émissions</th>
                                <th class="px-4 py-3 text-left text-xs font-medium text-slate-300 uppercase tracking-wider">Niveau</th>
                                <th class="px-4 py-3 text-left text-xs font-medium text-slate-300 uppercase tracking-wider">Tendance</th>
                            </tr>
                        </thead>
                        <tbody class="bg-slate-800/50 divide-y divide-slate-700">
                            ${this.state.activity.map(freq => {
                                const isReal = freq.source === 'real';
                                const srcBadge = isReal
                                    ? '<span title="Données réelles WebSDR" style="color:#4ade80;font-size:9px;margin-left:4px">●LIVE</span>'
                                    : '<span title="Données simulées" style="color:#94a3b8;font-size:9px;margin-left:4px">●SIM</span>';

                                const pct = Math.round(((freq.signal_count || 0) / maxCount) * 100);
                                const barColor = isReal ? '#4ade80' : '#475569';
                                const trendBar = `
                                    <div style="display:flex;align-items:center;gap:6px;">
                                        <div style="flex:1;height:6px;background:#1e293b;border-radius:3px;overflow:hidden;">
                                            <div style="width:${pct}%;height:100%;background:${barColor};border-radius:3px;transition:width 0.5s;"></div>
                                        </div>
                                        <span style="font-size:10px;color:#94a3b8;min-width:22px">${freq.signal_count || 0}</span>
                                    </div>`;

                                const lvlColors = {
                                    none: '#475569', low: '#22d3ee', medium: '#facc15',
                                    high: '#f97316', very_high: '#ef4444', unknown: '#475569'
                                };
                                const lvlColor = lvlColors[freq.activity_level] || '#475569';

                                return `
                                <tr class="hover:bg-slate-700/50">
                                    <td class="px-4 py-3 whitespace-nowrap text-sm text-slate-300">${freq.frequency_khz} kHz</td>
                                    <td class="px-4 py-3 whitespace-nowrap text-sm text-white font-medium">${escapeHtml(freq.name || '')}${srcBadge}</td>
                                    <td class="px-4 py-3 whitespace-nowrap text-sm">
                                        <span class="category-${freq.category} px-2 py-1 rounded text-xs font-semibold">${freq.category || '–'}</span>
                                    </td>
                                    <td class="px-4 py-3 whitespace-nowrap text-sm text-white font-bold">${freq.signal_count || 0}</td>
                                    <td class="px-4 py-3 whitespace-nowrap text-sm">
                                        <span style="background:${lvlColor}22;color:${lvlColor};padding:2px 6px;border-radius:4px;font-size:11px;font-weight:600">${freq.activity_level || '–'}</span>
                                    </td>
                                    <td class="px-4 py-3" style="min-width:100px">${trendBar}</td>
                                </tr>`;
                            }).join('')}
                        </tbody>
                    </table>
                </div>
            </section>
        `;
    }

    /**
     * Génère les alertes
     */
    renderAlerts() {
        if (!this.state.alerts.length) {
            return `
                <section class="mb-8">
                    <h2 class="text-2xl font-bold mb-4 text-white flex items-center gap-2">
                        <i class="fas fa-bell"></i> Alertes
                    </h2>
                    <div class="bg-slate-800 border border-slate-700 rounded-lg p-6 text-center">
                        <i class="fas fa-check-circle text-4xl text-green-500 mb-3"></i>
                        <p class="text-slate-300">Aucune alerte récente</p>
                    </div>
                </section>
            `;
        }

        return `
            <section class="mb-8">
                <h2 class="text-2xl font-bold mb-4 text-white flex items-center gap-2">
                    <i class="fas fa-bell"></i> Alertes Récentes
                </h2>
                <div class="space-y-3">
                    ${this.state.alerts.map(alert => `
                        <div class="alert-${alert.level?.toLowerCase() || 'info'} p-4 rounded-lg border">
                            <div class="flex justify-between items-center mb-2">
                                <span class="font-bold">${alert.level}</span>
                                <span class="text-sm opacity-75">${alert.timestamp ? new Date(alert.timestamp).toLocaleTimeString() : ''}</span>
                            </div>
                            <div class="mb-1">${alert.message || alert.description}</div>
                            <div class="text-sm">Zone: ${alert.zone || 'N/A'}</div>
                        </div>
                    `).join('')}
                </div>
            </section>
        `;
    }

    /**
     * Génère le pied de page réseau
     */
    renderNetworkFooter() {
        if (!this.state.network) return '';

        const { summary } = this.state.network;

        return `
            <footer class="mt-8 pt-6 border-t border-slate-700">
                <div class="flex items-center justify-between">
                    <h3 class="text-lg font-semibold text-white flex items-center gap-2">
                        <i class="fas fa-network-wired"></i> Santé Réseau
                    </h3>
                    <div class="flex gap-6">
                        <div class="flex flex-col items-center">
                            <span class="text-sm text-slate-300">En ligne:</span>
                            <span class="metric-value online text-xl font-bold">${summary?.online || 0}</span>
                        </div>
                        <div class="flex flex-col items-center">
                            <span class="text-sm text-slate-300">Hors ligne:</span>
                            <span class="metric-value offline text-xl font-bold">${summary?.offline || 0}</span>
                        </div>
                        <div class="flex flex-col items-center">
                            <span class="text-sm text-slate-300">Latence moyenne:</span>
                            <span class="text-xl font-bold">${summary?.avg_latency ? summary.avg_latency.toFixed(0) : 'N/A'} ms</span>
                        </div>
                    </div>
                </div>
            </footer>
        `;
    }

    /**
     * Détruit le dashboard et nettoie les ressources
     */
    destroy() {
        this.stopAutoRefresh();
        this.modules.clear();
        console.log('🧹 SDRDashboard détruit');
    }
}