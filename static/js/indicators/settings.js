/**
 * Module Settings
 * Gestion des paramètres utilisateur
 */

import { Utils } from './core.js';

export class SettingsModule {
    constructor(api) {
        this.api = api;
        this.settings = null;
    }

    async init() {
        await this.loadSettings();
    }

    async loadSettings() {
        try {
            this.settings = await this.api.getSettings();
            console.log('[Settings] Settings loaded:', this.settings);
        } catch (error) {
            console.error('[Settings] Error loading settings:', error);
            // Utiliser paramètres par défaut
            this.settings = this.getDefaultSettings();
        }
    }

    getDefaultSettings() {
        return {
            display: {
                showAlerts: true,
                showInternational: true,
                showMarkets: true,
                theme: 'dark'
            },
            refresh: {
                autoRefresh: false,
                interval: 300000 // 5 minutes
            }
        };
    }

    render() {
        if (!this.settings) {
            return `
                <div class="loading-state">
                    <div class="spinner"></div>
                    <p>Chargement des paramètres...</p>
                </div>
            `;
        }

        return `
            <div class="settings-module">
                <h2 class="mb-lg">
                    <i class="fas fa-cog"></i>
                    Paramètres
                </h2>

                <!-- Affichage -->
                <div class="indicator-card mb-md">
                    <h3 class="mb-md">
                        <i class="fas fa-eye"></i>
                        Affichage
                    </h3>

                    <div class="mb-sm">
                        <label>
                            <input type="checkbox" id="showAlerts" ${this.settings.display.showAlerts ? 'checked' : ''}>
                            Afficher les alertes
                        </label>
                    </div>

                    <div class="mb-sm">
                        <label>
                            <input type="checkbox" id="showInternational" ${this.settings.display.showInternational ? 'checked' : ''}>
                            Afficher les indicateurs internationaux
                        </label>
                    </div>

                    <div class="mb-sm">
                        <label>
                            <input type="checkbox" id="showMarkets" ${this.settings.display.showMarkets ? 'checked' : ''}>
                            Afficher les marchés financiers
                        </label>
                    </div>
                </div>

                <!-- Actualisation -->
                <div class="indicator-card mb-md">
                    <h3 class="mb-md">
                        <i class="fas fa-sync-alt"></i>
                        Actualisation
                    </h3>

                    <div class="mb-sm">
                        <label>
                            <input type="checkbox" id="autoRefresh" ${this.settings.refresh.autoRefresh ? 'checked' : ''}>
                            Actualisation automatique
                        </label>
                    </div>

                    <div class="mb-sm">
                        <label>
                            Intervalle (minutes):
                            <select id="refreshInterval" class="ml-sm" style="background: var(--ind-bg-card); color: var(--ind-text-primary); padding: 0.5rem; border-radius: var(--ind-radius-sm);">
                                <option value="60000" ${this.settings.refresh.interval === 60000 ? 'selected' : ''}>1</option>
                                <option value="300000" ${this.settings.refresh.interval === 300000 ? 'selected' : ''}>5</option>
                                <option value="600000" ${this.settings.refresh.interval === 600000 ? 'selected' : ''}>10</option>
                                <option value="1800000" ${this.settings.refresh.interval === 1800000 ? 'selected' : ''}>30</option>
                            </select>
                        </label>
                    </div>
                </div>

                <!-- Actions -->
                <div class="mt-lg">
                    <button id="saveSettingsBtn" class="btn btn-primary">
                        <i class="fas fa-save"></i>
                        Sauvegarder
                    </button>
                    <button id="resetSettingsBtn" class="btn btn-secondary">
                        <i class="fas fa-undo"></i>
                        Réinitialiser
                    </button>
                </div>
            </div>
        `;
    }

    attachEvents() {
        const saveBtn = document.getElementById('saveSettingsBtn');
        const resetBtn = document.getElementById('resetSettingsBtn');

        if (saveBtn) {
            saveBtn.addEventListener('click', () => this.saveSettings());
        }

        if (resetBtn) {
            resetBtn.addEventListener('click', () => this.resetSettings());
        }
    }

    async saveSettings() {
        try {
            // Récupérer les valeurs du formulaire
            const settings = {
                display: {
                    showAlerts: document.getElementById('showAlerts')?.checked || false,
                    showInternational: document.getElementById('showInternational')?.checked || false,
                    showMarkets: document.getElementById('showMarkets')?.checked || false,
                    theme: 'dark'
                },
                refresh: {
                    autoRefresh: document.getElementById('autoRefresh')?.checked || false,
                    interval: parseInt(document.getElementById('refreshInterval')?.value || '300000')
                }
            };

            await this.api.saveSettings(settings);
            this.settings = settings;

            Utils.showAlert('Paramètres sauvegardés avec succès', 'success');
        } catch (error) {
            console.error('[Settings] Error saving:', error);
            Utils.showAlert('Erreur lors de la sauvegarde des paramètres', 'danger');
        }
    }

    async resetSettings() {
        if (!confirm('Êtes-vous sûr de vouloir réinitialiser les paramètres ?')) {
            return;
        }

        this.settings = this.getDefaultSettings();
        const content = this.render();
        document.getElementById('indicators-content').textContent = content;
        this.attachEvents();

        Utils.showAlert('Paramètres réinitialisés', 'info');
    }

    async refresh() {
        await this.loadSettings();
        return this.render();
    }
}
