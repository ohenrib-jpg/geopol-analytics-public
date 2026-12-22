/**
 * Modèle normalisé pour toutes les données démographiques
 * Transforme les données brutes des différentes sources en format standard
 */
class UnifiedIndicator {
    constructor(rawData, metadata = {}) {
        // Données de base
        this.id = rawData.indicator_id;
        this.name = this._normalizeIndicatorName(rawData.indicator_id);
        this.countryCode = rawData.country_code;
        this.countryName = rawData.country_name;
        this.value = parseFloat(rawData.value);
        this.year = parseInt(rawData.year);
        this.source = rawData.source;
        this.originalCategory = rawData.category;
        this.unit = this._normalizeUnit(rawData.unit);

        // Métadonnées enrichies
        this.strategicCategory = this._mapToStrategicCategory(rawData.category, rawData.indicator_id);
        this.geopoliticalWeight = this._calculateGeopoliticalWeight();
        this.trend = metadata.trend || null;
        this.confidence = metadata.confidence || 0.8;
        this.lastUpdated = metadata.lastUpdated || new Date().toISOString();

        // Calculs dérivés
        this.normalizedValue = null;
        this.percentile = null;
        this.comparativeScore = null;
    }

    // === Méthodes de normalisation ===

    _normalizeIndicatorName(indicatorId) {
        const nameMap = {
            'demo_pjan': 'Population totale',
            'NY.GDP.MKTP.CD': 'Produit Intérieur Brut (PIB)',
            'SP.POP.TOTL': 'Population totale (World Bank)',
            'ICP': 'Indice des Prix à la Consommation',
            'une_rt_a': 'Taux de chômage',
            'nama_10_gdp': 'PIB (Eurostat)'
        };
        return nameMap[indicatorId] || indicatorId;
    }

    _normalizeUnit(unit) {
        const unitMap = {
            'persons': 'habitants',
            'USD': '$',
            'EUR': '€',
            '%': '%',
            'index': 'indice'
        };
        return unitMap[unit] || unit || 'unité';
    }

    _mapToStrategicCategory(originalCategory, indicatorId) {
        // Mapping vers catégories géopolitiques
        const strategicMap = {
            'population': 'Démographie Stratégique',
            'economy': 'Puissance Économique',
            'social': 'Capacités Sociales',
            'health': 'Santé Publique',
            'education': 'Capital Humain'
        };

        // Mapping spécifique par indicateur
        const indicatorMap = {
            'NY.GDP.MKTP.CD': 'Puissance Économique',
            'demo_pjan': 'Démographie Stratégique',
            'ICP': 'Stabilité Économique',
            'une_rt_a': 'Marché du Travail'
        };

        return indicatorMap[indicatorId] || strategicMap[originalCategory] || 'Autre';
    }

    _calculateGeopoliticalWeight() {
        // Poids géopolitique de l'indicateur (0-1)
        const weightMap = {
            'Puissance Économique': 0.9,
            'Démographie Stratégique': 0.8,
            'Stabilité Économique': 0.7,
            'Capacités Sociales': 0.6,
            'Santé Publique': 0.5,
            'Capital Humain': 0.7,
            'Marché du Travail': 0.6
        };
        return weightMap[this.strategicCategory] || 0.5;
    }

    // === Méthodes publiques ===

    formatValue() {
        if (this.value >= 1e12) return `${(this.value / 1e12).toFixed(2)} T${this.unit}`;
        if (this.value >= 1e9) return `${(this.value / 1e9).toFixed(2)} M${this.unit}`;
        if (this.value >= 1e6) return `${(this.value / 1e6).toFixed(2)} M${this.unit}`;
        if (this.value >= 1e3) return `${(this.value / 1e3).toFixed(1)} k${this.unit}`;
        return `${this.value.toLocaleString('fr-FR')} ${this.unit}`;
    }

    toJSON() {
        return {
            id: this.id,
            name: this.name,
            countryCode: this.countryCode,
            countryName: this.countryName,
            value: this.value,
            year: this.year,
            source: this.source,
            strategicCategory: this.strategicCategory,
            unit: this.unit,
            formattedValue: this.formatValue(),
            geopoliticalWeight: this.geopoliticalWeight,
            trend: this.trend,
            confidence: this.confidence
        };
    }
}

// Export pour modules ES6
if (typeof module !== 'undefined') {
    module.exports = UnifiedIndicator;
}

// Export global pour navigateur
if (typeof window !== 'undefined') {
    window.UnifiedIndicator = UnifiedIndicator;
}