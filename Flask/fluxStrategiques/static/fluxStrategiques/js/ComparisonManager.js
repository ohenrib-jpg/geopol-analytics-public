/**
 * ComparisonManager - Gere la comparaison multi-materiaux
 */
class ComparisonManager {
    constructor(parent) {
        this.parent = parent;
        this.selectedMaterials = [];
        this.comparisonData = null;
        this.maxSelection = 4;
        this.minSelection = 2;
        this.chart = null;
        this.colors = [
            '#f59e0b', // amber
            '#3b82f6', // blue
            '#10b981', // green
            '#ef4444'  // red
        ];
    }

    /**
     * Ajoute un materiau a la selection
     */
    addMaterial(code) {
        if (this.selectedMaterials.length >= this.maxSelection) {
            console.warn('[ComparisonManager] Maximum atteint');
            return false;
        }
        if (this.selectedMaterials.includes(code)) {
            return false;
        }
        this.selectedMaterials.push(code);
        return true;
    }

    /**
     * Retire un materiau de la selection
     */
    removeMaterial(code) {
        const index = this.selectedMaterials.indexOf(code);
        if (index !== -1) {
            this.selectedMaterials.splice(index, 1);
            return true;
        }
        return false;
    }

    /**
     * Bascule la selection d'un materiau
     */
    toggleMaterial(code) {
        if (this.selectedMaterials.includes(code)) {
            return this.removeMaterial(code);
        }
        return this.addMaterial(code);
    }

    /**
     * Vide la selection
     */
    clearSelection() {
        this.selectedMaterials = [];
        this.comparisonData = null;
    }

    /**
     * Verifie si la comparaison est possible
     */
    canCompare() {
        return this.selectedMaterials.length >= this.minSelection;
    }

    /**
     * Execute la comparaison
     */
    async runComparison() {
        if (!this.canCompare()) {
            console.warn('[ComparisonManager] Selection insuffisante');
            return null;
        }

        try {
            const results = await this.parent.compareMaterials(this.selectedMaterials);
            this.comparisonData = results;
            return results;
        } catch (error) {
            console.error('[ComparisonManager] Erreur comparaison:', error);
            return null;
        }
    }

    /**
     * Retourne le classement par score
     */
    getRanking() {
        if (!this.comparisonData) return [];

        return [...this.comparisonData].sort((a, b) => {
            const scoreA = a.composite_score ?? -1;   // scores absents en dernier
            const scoreB = b.composite_score ?? -1;
            return scoreB - scoreA;
        });
    }

    /**
     * Retourne le gagnant (plus faible risque)
     */
    getWinner() {
        if (!this.comparisonData || this.comparisonData.length === 0) return null;

        return this.comparisonData.reduce((min, curr) => {
            if (curr.composite_score == null) return min;
            if (min.composite_score == null) return curr;
            return curr.composite_score < min.composite_score ? curr : min;
        });
    }

    /**
     * Retourne le perdant (plus fort risque)
     */
    getLoser() {
        if (!this.comparisonData || this.comparisonData.length === 0) return null;

        return this.comparisonData.reduce((max, curr) => {
            if (curr.composite_score == null) return max;
            if (max.composite_score == null) return curr;
            return curr.composite_score > max.composite_score ? curr : max;
        });
    }

    /**
     * Prepare les donnees pour le graphique radar
     */
    getRadarChartData() {
        if (!this.comparisonData) return null;

        const labels = ['Concentration', 'Geopolitique', 'Volatilite', 'Dependance'];

        const datasets = this.comparisonData.map((result, index) => {
            const ind = result.indicators || {};
            return {
                label: result.material_name || result.material_code,
                data: [
                    ind.concentration?.risk_score ?? null,        // null : trou dans le radar, pas 0
                    ind.geopolitical?.weighted_risk_score ?? null,
                    ind.price_volatility?.risk_score ?? null,
                    ind.trade_dependency?.risk_score ?? null
                ],
                backgroundColor: this.hexToRgba(this.colors[index] || '#64748b', 0.2),
                borderColor: this.colors[index] || '#64748b',
                borderWidth: 2,
                pointBackgroundColor: this.colors[index] || '#64748b'
            };
        });

        return { labels, datasets };
    }

    /**
     * Prepare les donnees pour le tableau comparatif
     */
    getTableData() {
        if (!this.comparisonData) return null;

        const headers = ['Indicateur', ...this.comparisonData.map(r =>
            r.material_name || r.material_code
        )];

        const indicators = [
            { key: 'composite_score', label: 'Score Global', direct: true },
            { key: 'concentration', label: 'Concentration (HHI)', field: 'risk_score' },
            { key: 'geopolitical', label: 'Risque Geopolitique', field: 'weighted_risk_score' },
            { key: 'price_volatility', label: 'Volatilite Prix', field: 'risk_score' },
            { key: 'trade_dependency', label: 'Dependance Import', field: 'risk_score' }
        ];

        const rows = indicators.map(ind => {
            const cells = [ind.label];

            this.comparisonData.forEach(result => {
                let value = '--';
                if (ind.direct) {
                    value = result[ind.key] || 0;
                } else if (result.indicators && result.indicators[ind.key]) {
                    value = result.indicators[ind.key][ind.field] || 0;
                }
                cells.push(Math.round(value));
            });

            return cells;
        });

        return { headers, rows };
    }

    /**
     * Export CSV
     */
    exportToCSV() {
        const tableData = this.getTableData();
        if (!tableData) return null;

        let csv = tableData.headers.join(';') + '\n';
        tableData.rows.forEach(row => {
            csv += row.join(';') + '\n';
        });

        return csv;
    }

    /**
     * Telecharge le CSV
     */
    downloadCSV(filename = 'comparaison_materiaux.csv') {
        const csv = this.exportToCSV();
        if (!csv) return;

        const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
        const link = document.createElement('a');
        link.href = URL.createObjectURL(blob);
        link.download = filename;
        link.click();
    }

    /**
     * Convertit hex en rgba
     */
    hexToRgba(hex, alpha) {
        const r = parseInt(hex.slice(1, 3), 16);
        const g = parseInt(hex.slice(3, 5), 16);
        const b = parseInt(hex.slice(5, 7), 16);
        return `rgba(${r}, ${g}, ${b}, ${alpha})`;
    }

    /**
     * Callback mode change
     */
    onModeChange(mode) {
        // Adapter l'affichage si necessaire
    }

    /**
     * Nettoyage
     */
    destroy() {
        if (this.chart) {
            this.chart.destroy();
            this.chart = null;
        }
        this.clearSelection();
    }
}

// Export global
window.ComparisonManager = ComparisonManager;
