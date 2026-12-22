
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
 * Sélecteur avancé de pays/zones avec filtres stratégiques
 */
class GeopoliticalSelector {
    constructor(containerId, options = {}) {
        this.container = document.getElementById(containerId);
        this.dataService = options.dataService || window.geopoliticalDataService;
        this.onSelectionChange = options.onSelectionChange || (() => {});

        // Configuration
        this.maxSelections = options.maxSelections || 10;
        this.groupingEnabled = options.groupingEnabled || true;

        // État
        this.selectedCountries = new Set();
        this.selectedGroups = new Set();
        this.filters = {
            region: null,
            strategicCategory: null,
            developmentLevel: null
        };

        this.init();
    }

    async init() {
        await this.loadData();
        this.render();
        this.setupEventListeners();
    }

    async loadData() {
        this.countries = await this.dataService.fetchCountries();
        this.groups = this._predefinedGroups();
    }

    render() {
        this.container.innerHTML = safeHTML`
            <div class="geopolitical-selector">
                <div class="selector-header">
                    <h3>Sélection Géopolitique</h3>
                    <div class="selection-summary">
                        <span id="selection-count">0</span> pays sélectionnés
                    </div>
                </div>

                <div class="selector-body">
                    <!-- Filtres -->
                    <div class="filters-section">
                        <div class="filter-group">
                            <label>Région:</label>
                            <select class="region-filter">
                                <option value="">Toutes régions</option>
                                ${this._renderRegionOptions()}
                            </select>
                        </div>

                        <div class="filter-group">
                            <label>Catégorie stratégique:</label>
                            <select class="category-filter">
                                <option value="">Toutes catégories</option>
                                <option value="economy">Puissance Économique</option>
                                <option value="demography">Démographie</option>
                                <option value="stability">Stabilité</option>
                            </select>
                        </div>

                        <div class="filter-group">
                            <label>Niveau de développement:</label>
                            <select class="development-filter">
                                <option value="">Tous niveaux</option>
                                <option value="developed">Développés</option>
                                <option value="developing">En développement</option>
                                <option value="emerging">Émergents</option>
                            </select>
                        </div>
                    </div>

                    <!-- Groupes prédéfinis -->
                    ${this.groupingEnabled ? `
                    <div class="groups-section">
                        <h4>Groupes Géopolitiques</h4>
                        <div class="groups-grid">
                            ${this._renderGroups()}
                        </div>
                    </div>
                    ` : ''}

                    <!-- Liste des pays -->
                    <div class="countries-section">
                        <div class="search-box">
                            <input type="text" placeholder="Rechercher un pays..." class="country-search">
                        </div>
                        <div class="countries-grid" id="countries-grid">
                            ${this._renderCountries()}
                        </div>
                    </div>
                </div>

                <div class="selector-footer">
                    <button class="btn-clear">Effacer la sélection</button>
                    <button class="btn-apply">Appliquer la sélection</button>
                </div>
            </div>
        `;
    }

    _renderRegionOptions() {
        const regions = ['Europe', 'Asie', 'Amérique', 'Afrique', 'Moyen-Orient'];
        return regions.map(region =>
            `<option value="${region}">${region}</option>`
        ).join('');
    }

    _renderGroups() {
        return Object.entries(this.groups).map(([name, countries]) => `
            <div class="group-card" data-group="${name}">
                <div class="group-header">
                    <input type="checkbox" class="group-checkbox" id="group-${name}">
                    <label for="group-${name}">${name}</label>
                </div>
                <div class="group-countries">
                    ${countries.slice(0, 3).map(code =>
                        `<span class="country-badge">${code}</span>`
                    ).join('')}
                    ${countries.length > 3 ? `<span class="more-countries">+${countries.length - 3}</span>` : ''}
                </div>
            </div>
        `).join('');
    }

    _renderCountries() {
        if (!this.countries || !this.countries.success) {
            return '<div class="loading">Chargement des pays...</div>';
        }

        return this.countries.countries
            .filter(country => this._filterCountry(country))
            .map(country => `
                <div class="country-card ${this.selectedCountries.has(country.code) ? 'selected' : ''}"
                     data-code="${country.code}">
                    <div class="country-checkbox">
                        <input type="checkbox" id="country-${country.code}"
                               ${this.selectedCountries.has(country.code) ? 'checked' : ''}>
                    </div>
                    <div class="country-info">
                        <div class="country-name">${country.name}</div>
                        <div class="country-meta">
                            <span class="country-code">${country.code}</span>
                            <span class="country-indicators">${country.indicators} indicateurs</span>
                        </div>
                    </div>
                    <div class="country-actions">
                        <button class="btn-quick-view" title="Vue rapide">👁️</button>
                    </div>
                </div>
            `).join('');
    }

    _filterCountry(country) {
        // Implémenter la logique de filtrage
        return true;
    }

    _predefinedGroups() {
        return {
            'Union Européenne': ['FR', 'DE', 'ES', 'IT', 'NL', 'BE', 'PT', 'PL', 'SE', 'DK'],
            'BRICS': ['BR', 'RU', 'IN', 'CN', 'ZA'],
            'G7': ['US', 'CA', 'GB', 'FR', 'DE', 'IT', 'JP'],
            'ASEAN': ['ID', 'MY', 'SG', 'TH', 'VN', 'PH'],
            'MENA': ['SA', 'AE', 'EG', 'TR', 'IR']
        };
    }

    setupEventListeners() {
        // Filtres
        this.container.querySelectorAll('.region-filter, .category-filter, .development-filter')
            .forEach(filter => {
                filter.addEventListener('change', (e) => {
                    this.filters[e.target.className.replace('-filter', '')] =
                        e.target.value || null;
                    this._updateCountriesList();
                });
            });

        // Recherche
        this.container.querySelector('.country-search').addEventListener('input', (e) => {
            this.searchTerm = e.target.value.toLowerCase();
            this._updateCountriesList();
        });

        // Sélection pays
        this.container.addEventListener('change', (e) => {
            if (e.target.matches('.country-card input[type="checkbox"]')) {
                const countryCode = e.target.closest('.country-card').dataset.code;
                this._toggleCountrySelection(countryCode, e.target.checked);
            }
        });

        // Sélection groupes
        this.container.addEventListener('change', (e) => {
            if (e.target.matches('.group-checkbox')) {
                const groupName = e.target.closest('.group-card').dataset.group;
                this._toggleGroupSelection(groupName, e.target.checked);
            }
        });

        // Boutons
        this.container.querySelector('.btn-clear').addEventListener('click', () => this.clearSelection());
        this.container.querySelector('.btn-apply').addEventListener('click', () => this.applySelection());
    }

    _toggleCountrySelection(countryCode, selected) {
        if (selected) {
            if (this.selectedCountries.size >= this.maxSelections) {
                alert(`Maximum ${this.maxSelections} pays autorisés`);
                return false;
            }
            this.selectedCountries.add(countryCode);
        } else {
            this.selectedCountries.delete(countryCode);
        }
        this._updateSelectionUI();
        return true;
    }

    _toggleGroupSelection(groupName, selected) {
        const countries = this.groups[groupName] || [];

        if (selected) {
            // Vérifier la limite
            const remainingSlots = this.maxSelections - this.selectedCountries.size;
            if (countries.length > remainingSlots) {
                alert(`Ce groupe dépasse la limite de sélection`);
                return;
            }
            countries.forEach(code => this.selectedCountries.add(code));
        } else {
            countries.forEach(code => this.selectedCountries.delete(code));
        }
        this._updateSelectionUI();
    }

    _updateSelectionUI() {
        // Mettre à jour l'affichage
        this.container.querySelectorAll('.country-card').forEach(card => {
            const code = card.dataset.code;
            card.classList.toggle('selected', this.selectedCountries.has(code));
            card.querySelector('input[type="checkbox"]').checked = this.selectedCountries.has(code);
        });

        // Mettre à jour le compteur
        this.container.querySelector('#selection-count').textContent = this.selectedCountries.size;
    }

    _updateCountriesList() {
        this.container.querySelector('#countries-grid').textContent = this._renderCountries();
    }

    clearSelection() {
        this.selectedCountries.clear();
        this._updateSelectionUI();
    }

    applySelection() {
        this.onSelectionChange(Array.from(this.selectedCountries));
    }

    getSelection() {
        return {
            countries: Array.from(this.selectedCountries),
            groups: Array.from(this.selectedGroups)
        };
    }
}

// Export pour modules ES6
if (typeof module !== 'undefined') {
    module.exports = GeopoliticalSelector;
}

// Export global pour navigateur
if (typeof window !== 'undefined') {
    window.GeopoliticalSelector = GeopoliticalSelector;
}