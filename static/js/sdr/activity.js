/**
 * Module d'activité spectrale FFT
 * Gère l'affichage et l'analyse des données spectrales en temps réel
 *
 * @module sdr/activity
 * @version 1.0.0
 */

import { SDRModule } from './modules.js';
import { SDRUtils } from './utils.js';

/**
 * Module d'activité spectrale FFT
 */
export class FFTActivityModule extends SDRModule {
    /**
     * Initialise le module d'activité FFT
     * @param {SDRDashboard} dashboard - Instance du dashboard principal
     */
    constructor(dashboard) {
        super(dashboard);
        this.name = 'FFTActivity';
        this.containerId = 'sdr-activity-container';
        this.frequencies = [];
        this.filteredFrequencies = [];
        this.currentFilter = 'all';
        this.sortField = 'frequency_khz';
        this.sortDirection = 'asc';
        this.chart = null;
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

        // Initialiser les filtres
        this.initializeFilters();

        console.log('✅ Module FFTActivity initialisé');
    }

    /**
     * Crée le conteneur pour l'activité FFT
     */
    createContainer() {
        // Vérifier si le conteneur existe déjà
        let container = document.getElementById(this.containerId);
        if (!container) {
            container = document.createElement('div');
            container.id = this.containerId;
            container.className = 'sdr-activity-module';

            // Insérer après la section d'activité existante
            const activitySection = document.querySelector('.sdr-section:has(h2 i.fa-chart-line)');
            if (activitySection) {
                activitySection.parentNode.insertBefore(container, activitySection.nextSibling);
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

        // Écouteurs pour les filtres (à ajouter lorsque les filtres seront créés)
        document.addEventListener('sdr:activity:filter', (event) => {
            this.setFilter(event.detail.filter);
        });

        document.addEventListener('sdr:activity:sort', (event) => {
            this.setSort(event.detail.field, event.detail.direction);
        });

        document.addEventListener('sdr:activity:refresh', () => {
            this.refreshData();
        });
    }

    /**
     * Initialise les filtres et contrôles
     */
    initializeFilters() {
        const controlsHtml = `
            <div class="sdr-activity-controls">
                <div class="controls-header">
                    <h3><i class="fas fa-filter"></i> Filtres d'activité</h3>
                </div>
                <div class="controls-body">
                    <div class="filter-group">
                        <label>Catégorie:</label>
                        <div class="filter-buttons">
                            <button class="filter-btn ${this.currentFilter === 'all' ? 'active' : ''}" data-filter="all">
                                Toutes
                            </button>
                            <button class="filter-btn ${this.currentFilter === 'military' ? 'active' : ''}" data-filter="military">
                                Militaire
                            </button>
                            <button class="filter-btn ${this.currentFilter === 'broadcast' ? 'active' : ''}" data-filter="broadcast">
                                Broadcast
                            </button>
                            <button class="filter-btn ${this.currentFilter === 'emergency' ? 'active' : ''}" data-filter="emergency">
                                Urgence
                            </button>
                        </div>
                    </div>
                    <div class="sort-group">
                        <label>Trier par:</label>
                        <select class="sort-select">
                            <option value="frequency_khz" ${this.sortField === 'frequency_khz' ? 'selected' : ''}>
                                Fréquence
                            </option>
                            <option value="signal_count" ${this.sortField === 'signal_count' ? 'selected' : ''}>
                                Nombre de signaux
                            </option>
                            <option value="activity_level" ${this.sortField === 'activity_level' ? 'selected' : ''}>
                                Niveau d'activité
                            </option>
                            <option value="name" ${this.sortField === 'name' ? 'selected' : ''}>
                                Nom
                            </option>
                        </select>
                        <button class="sort-direction" data-direction="${this.sortDirection === 'asc' ? 'desc' : 'asc'}">
                            ${this.sortDirection === 'asc' ? '↑' : '↓'}
                        </button>
                    </div>
                    <div class="stats-group">
                        <div class="stat">
                            <span class="stat-label">Fréquences:</span>
                            <span class="stat-value" id="activity-count">0</span>
                        </div>
                        <div class="stat">
                            <span class="stat-label">Signaux totaux:</span>
                            <span class="stat-value" id="total-signals">0</span>
                        </div>
                        <div class="stat">
                            <span class="stat-label">Activité moyenne:</span>
                            <span class="stat-value" id="avg-activity">N/A</span>
                        </div>
                    </div>
                </div>
            </div>
        `;

        this.container.innerHTML = controlsHtml;

        // Ajouter les écouteurs d'événements pour les contrôles
        this.container.querySelectorAll('.filter-btn').forEach(button => {
            button.addEventListener('click', (e) => {
                const filter = e.target.dataset.filter;
                this.setFilter(filter);
            });
        });

        const sortSelect = this.container.querySelector('.sort-select');
        sortSelect.addEventListener('change', (e) => {
            this.setSort(e.target.value, this.sortDirection);
        });

        const sortDirectionBtn = this.container.querySelector('.sort-direction');
        sortDirectionBtn.addEventListener('click', (e) => {
            const newDirection = e.target.dataset.direction;
            this.setSort(this.sortField, newDirection);
        });
    }

    /**
     * Met à jour l'affichage avec les données d'activité
     */
    updateDisplay() {
        if (!this.container || !this.filteredFrequencies.length) {
            this.container.innerHTML += `
                <div class="sdr-activity-table">
                    <div class="no-data">
                        <i class="fas fa-chart-line"></i>
                        <p>Aucune donnée d'activité disponible</p>
                    </div>
                </div>
            `;
            return;
        }

        const tableHtml = `
            <div class="sdr-activity-table">
                <table>
                    <thead>
                        <tr>
                            <th data-sort="frequency_khz">Fréquence</th>
                            <th data-sort="name">Nom</th>
                            <th data-sort="category">Catégorie</th>
                            <th data-sort="signal_count">Signaux</th>
                            <th data-sort="activity_level">Niveau</th>
                            <th>Actions</th>
                        </tr>
                    </thead>
                    <tbody>
                        ${this.filteredFrequencies.map(freq => this.renderFrequencyRow(freq)).join('')}
                    </tbody>
                </table>
            </div>
        `;

        // Ajouter la table après les contrôles
        const existingTable = this.container.querySelector('.sdr-activity-table');
        if (existingTable) {
            existingTable.remove();
        }
        this.container.insertAdjacentHTML('beforeend', tableHtml);

        // Ajouter les écouteurs pour le tri des colonnes
        this.container.querySelectorAll('th[data-sort]').forEach(th => {
            th.addEventListener('click', () => {
                const field = th.dataset.sort;
                this.setSort(field, this.sortDirection === 'asc' ? 'desc' : 'asc');
            });
        });

        // Mettre à jour les statistiques
        this.updateStats();
    }

    /**
     * Génère une ligne de tableau pour une fréquence
     * @param {Object} frequency - Données de fréquence
     */
    renderFrequencyRow(frequency) {
        const activityClass = SDRUtils.getActivityLevelClass(frequency.activity_level);
        const categoryClass = `category-${frequency.category}`;

        return `
            <tr class="frequency-row" data-frequency="${frequency.frequency_khz}">
                <td class="frequency-cell">
                    <strong>${SDRUtils.formatFrequency(frequency.frequency_khz)}</strong>
                </td>
                <td class="name-cell">${frequency.name}</td>
                <td class="category-cell">
                    <span class="${categoryClass}">${frequency.category}</span>
                </td>
                <td class="signals-cell">
                    <div class="signal-indicator">
                        <div class="signal-bar" style="width: ${Math.min(frequency.signal_count * 10, 100)}%"></div>
                        <span class="signal-count">${frequency.signal_count}</span>
                    </div>
                </td>
                <td class="activity-cell">
                    <span class="activity-level ${activityClass}">${frequency.activity_level}</span>
                </td>
                <td class="actions-cell">
                    <button class="action-btn details-btn" title="Détails" data-frequency="${frequency.frequency_khz}">
                        <i class="fas fa-info-circle"></i>
                    </button>
                    <button class="action-btn chart-btn" title="Historique" data-frequency="${frequency.frequency_khz}">
                        <i class="fas fa-chart-bar"></i>
                    </button>
                </td>
            </tr>
        `;
    }

    /**
     * Met à jour les statistiques d'activité
     */
    updateStats() {
        if (!this.filteredFrequencies.length) return;

        const totalSignals = this.filteredFrequencies.reduce((sum, freq) => sum + freq.signal_count, 0);
        const avgActivity = this.calculateAverageActivity();

        document.getElementById('activity-count').textContent = this.filteredFrequencies.length;
        document.getElementById('total-signals').textContent = totalSignals;
        document.getElementById('avg-activity').textContent = avgActivity;
    }

    /**
     * Calcule le niveau d'activité moyen
     */
    calculateAverageActivity() {
        if (!this.filteredFrequencies.length) return 'N/A';

        const activityValues = {
            'unknown': 0,
            'low': 1,
            'medium': 2,
            'high': 3,
            'critical': 4
        };

        const total = this.filteredFrequencies.reduce((sum, freq) => {
            return sum + (activityValues[freq.activity_level] || 0);
        }, 0);

        const average = total / this.filteredFrequencies.length;

        // Convertir la valeur moyenne en libellé
        if (average >= 3.5) return 'Critique';
        if (average >= 2.5) return 'Élevée';
        if (average >= 1.5) return 'Moyenne';
        if (average >= 0.5) return 'Faible';
        return 'Inconnue';
    }

    /**
     * Définit le filtre d'activité
     * @param {string} filter - Filtre à appliquer
     */
    setFilter(filter) {
        this.currentFilter = filter;

        // Mettre à jour les boutons de filtre
        this.container.querySelectorAll('.filter-btn').forEach(btn => {
            btn.classList.toggle('active', btn.dataset.filter === filter);
        });

        // Appliquer le filtre
        this.applyFilter();

        // Mettre à jour l'affichage
        this.updateDisplay();
    }

    /**
     * Applique le filtre actuel aux fréquences
     */
    applyFilter() {
        if (this.currentFilter === 'all') {
            this.filteredFrequencies = [...this.frequencies];
        } else {
            this.filteredFrequencies = this.frequencies.filter(
                freq => freq.category === this.currentFilter
            );
        }

        // Appliquer le tri
        this.applySort();
    }

    /**
     * Définit le tri
     * @param {string} field - Champ de tri
     * @param {string} direction - Direction de tri (asc/desc)
     */
    setSort(field, direction) {
        this.sortField = field;
        this.sortDirection = direction;

        // Mettre à jour le bouton de direction
        const directionBtn = this.container.querySelector('.sort-direction');
        directionBtn.dataset.direction = direction === 'asc' ? 'desc' : 'asc';
        directionBtn.textContent = direction === 'asc' ? '↑' : '↓';

        // Mettre à jour la sélection du champ
        const sortSelect = this.container.querySelector('.sort-select');
        if (sortSelect) sortSelect.value = field;

        // Appliquer le tri
        this.applySort();

        // Mettre à jour l'affichage
        this.updateDisplay();
    }

    /**
     * Applique le tri actuel aux fréquences filtrées
     */
    applySort() {
        this.filteredFrequencies.sort((a, b) => {
            let valueA = a[this.sortField];
            let valueB = b[this.sortField];

            // Gérer les valeurs nulles/indéfinies
            if (valueA === null || valueA === undefined) valueA = '';
            if (valueB === null || valueB === undefined) valueB = '';

            // Conversion pour le tri numérique
            if (this.sortField === 'frequency_khz' || this.sortField === 'signal_count') {
                valueA = Number(valueA);
                valueB = Number(valueB);
            }

            // Comparaison
            if (valueA < valueB) return this.sortDirection === 'asc' ? -1 : 1;
            if (valueA > valueB) return this.sortDirection === 'asc' ? 1 : -1;
            return 0;
        });
    }

    /**
     * Rafraîchit les données d'activité
     */
    async refreshData() {
        try {
            const response = await this.dashboard.fetchData('/activity/current');
            this.frequencies = response.data?.frequencies || [];

            // Appliquer le filtre et le tri
            this.applyFilter();
            this.applySort();

            // Mettre à jour l'affichage
            this.updateDisplay();

            console.log(`📡 Données d'activité rafraîchies: ${this.frequencies.length} fréquences`);
        } catch (error) {
            console.error('❌ Erreur rafraîchissement activité:', error);
        }
    }

    /**
     * Méthode appelée lors de la mise à jour de l'état
     * @param {Object} state - Nouvel état du dashboard
     */
    onStateUpdate(state) {
        if (state.activity && state.activity !== this.frequencies) {
            this.frequencies = state.activity;
            this.applyFilter();
            this.applySort();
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