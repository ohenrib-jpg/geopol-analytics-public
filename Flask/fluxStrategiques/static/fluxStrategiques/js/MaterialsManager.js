/**
 * MaterialsManager - Gere les materiaux strategiques
 */
class MaterialsManager {
    constructor(parent) {
        this.parent = parent;
        this.materials = [];
        this.currentMaterial = null;
        this.currentCategory = 'all';
    }

    /**
     * Charge la liste des materiaux
     */
    async loadMaterials(category = 'all') {
        try {
            this.currentCategory = category;
            const categoryParam = category !== 'all' ? category : null;
            this.materials = await this.parent.fetchMaterials(categoryParam);
            return this.materials;
        } catch (error) {
            console.error('[MaterialsManager] Erreur chargement:', error);
            return [];
        }
    }

    /**
     * Charge les details d'un materiau
     */
    async loadMaterialDetail(code) {
        try {
            const analysis = await this.parent.fetchAnalysis(code);
            this.currentMaterial = analysis;
            return analysis;
        } catch (error) {
            console.error('[MaterialsManager] Erreur detail:', error);
            return null;
        }
    }

    /**
     * Filtre les materiaux par categorie
     */
    filterByCategory(category) {
        if (category === 'all') {
            return this.materials;
        }
        return this.materials.filter(m => m.category === category);
    }

    /**
     * Trie les materiaux
     */
    sortMaterials(materials, field = 'score', order = 'desc') {
        return [...materials].sort((a, b) => {
            const valA = a[field] || 0;
            const valB = b[field] || 0;
            return order === 'desc' ? valB - valA : valA - valB;
        });
    }

    /**
     * Recherche un materiau par code ou nom
     */
    searchMaterials(query) {
        const q = query.toLowerCase();
        return this.materials.filter(m => {
            return (m.code && m.code.toLowerCase().includes(q)) ||
                   (m.name && m.name.toLowerCase().includes(q));
        });
    }

    /**
     * Retourne l'icone selon la categorie
     */
    getCategoryIcon(category) {
        const icons = {
            rare_earth: 'gem',
            semiconductor: 'microchip',
            critical_metal: 'industry',
            default: 'atom'
        };
        return icons[category] || icons.default;
    }

    /**
     * Retourne la couleur selon la categorie
     */
    getCategoryColor(category) {
        const colors = {
            rare_earth: '#8b5cf6',
            semiconductor: '#3b82f6',
            critical_metal: '#f59e0b'
        };
        return colors[category] || '#64748b';
    }

    /**
     * Formate les donnees pour l'affichage
     */
    formatMaterialForDisplay(material) {
        return {
            code: material.code,
            name: material.name || material.code,
            category: material.category || 'unknown',
            categoryLabel: this.getCategoryLabel(material.category),
            categoryIcon: this.getCategoryIcon(material.category),
            categoryColor: this.getCategoryColor(material.category),
            // Score absent : null (affiché « — », classe « unknown »), jamais 0 « Faible »
            score: material.score ?? material.composite_score ?? null,
            riskClass: this.parent.getRiskClass(material.score ?? material.composite_score ?? null),
            riskLabel: this.parent.getRiskLabel(material.score ?? material.composite_score ?? null),
            riskColor: this.parent.getRiskColor(material.score ?? material.composite_score ?? null)
        };
    }

    /**
     * Retourne le label de la categorie
     */
    getCategoryLabel(category) {
        const labels = {
            rare_earth: 'Terre Rare',
            semiconductor: 'Semi-conducteur',
            critical_metal: 'Metal Critique'
        };
        return labels[category] || 'Materiau';
    }

    /**
     * Callback mode change
     */
    onModeChange(mode) {
        // Adapter l'affichage si necessaire
    }
}

// Export global
window.MaterialsManager = MaterialsManager;
