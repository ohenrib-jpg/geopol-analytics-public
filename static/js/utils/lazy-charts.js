/**
 * Lazy Charts - Chargement paresseux des graphiques Chart.js
 * Charge les graphiques uniquement quand ils sont visibles
 */

const LazyCharts = {
    // Registre des graphiques a charger
    pendingCharts: new Map(),

    // Graphiques deja charges
    loadedCharts: new Map(),

    // Observer pour detecter la visibilite
    observer: null,

    /**
     * Initialise le lazy loading
     */
    init() {
        if (this.observer) return;

        // Creer l'IntersectionObserver
        this.observer = new IntersectionObserver(
            (entries) => this.handleIntersection(entries),
            {
                root: null,
                rootMargin: '100px', // Precharger 100px avant
                threshold: 0.1
            }
        );

        console.log('[LazyCharts] Initialized');
    },

    /**
     * Enregistre un graphique pour chargement paresseux
     * @param {string} containerId - ID du conteneur
     * @param {Function} loadFn - Fonction pour charger le graphique
     * @param {Object} options - Options supplementaires
     */
    register(containerId, loadFn, options = {}) {
        const container = document.getElementById(containerId);
        if (!container) {
            console.warn(`[LazyCharts] Container not found: ${containerId}`);
            return;
        }

        // Ajouter placeholder de chargement
        if (!container.querySelector('.lazy-placeholder')) {
            container.innerHTML = safeHTML`
                <div class="lazy-placeholder flex items-center justify-center h-full text-slate-500">
                    <div class="text-center">
                        <i class="fas fa-chart-line text-4xl mb-2 opacity-50"></i>
                        <p class="text-sm">Graphique en attente...</p>
                    </div>
                </div>
            `;
        }

        // Enregistrer
        this.pendingCharts.set(containerId, { loadFn, options });

        // Observer le conteneur
        this.observer.observe(container);
    },

    /**
     * Gere l'intersection (visibilite)
     */
    handleIntersection(entries) {
        entries.forEach(entry => {
            if (entry.isIntersecting) {
                const containerId = entry.target.id;

                if (this.pendingCharts.has(containerId)) {
                    this.loadChart(containerId);
                }
            }
        });
    },

    /**
     * Charge un graphique
     */
    async loadChart(containerId) {
        const chartInfo = this.pendingCharts.get(containerId);
        if (!chartInfo) return;

        const container = document.getElementById(containerId);
        if (!container) return;

        console.log(`[LazyCharts] Loading: ${containerId}`);

        try {
            // Afficher indicateur de chargement
            container.innerHTML = safeHTML`
                <div class="lazy-loading flex items-center justify-center h-full text-blue-400">
                    <div class="text-center">
                        <i class="fas fa-spinner fa-spin text-3xl mb-2"></i>
                        <p class="text-sm">Chargement...</p>
                    </div>
                </div>
            `;

            // Charger le graphique
            const chart = await chartInfo.loadFn(containerId);

            // Enregistrer comme charge
            this.loadedCharts.set(containerId, chart);
            this.pendingCharts.delete(containerId);

            // Arreter d'observer
            this.observer.unobserve(container);

            console.log(`[LazyCharts] Loaded: ${containerId}`);

        } catch (error) {
            console.error(`[LazyCharts] Error loading ${containerId}:`, error);
            container.innerHTML = safeHTML`
                <div class="lazy-error flex items-center justify-center h-full text-red-400">
                    <div class="text-center">
                        <i class="fas fa-exclamation-triangle text-3xl mb-2"></i>
                        <p class="text-sm">Erreur de chargement</p>
                        <button onclick="LazyCharts.retry('${containerId}')" class="mt-2 px-3 py-1 bg-red-500/20 rounded text-xs hover:bg-red-500/30">
                            Réessayer
                        </button>
                    </div>
                </div>
            `;
        }
    },

    /**
     * Force le chargement d'un graphique
     */
    forceLoad(containerId) {
        if (this.pendingCharts.has(containerId)) {
            this.loadChart(containerId);
        }
    },

    /**
     * Reessaye le chargement
     */
    retry(containerId) {
        const container = document.getElementById(containerId);
        if (container && this.pendingCharts.has(containerId)) {
            this.loadChart(containerId);
        }
    },

    /**
     * Detruit un graphique
     */
    destroy(containerId) {
        const chart = this.loadedCharts.get(containerId);
        if (chart && typeof chart.destroy === 'function') {
            chart.destroy();
        }
        this.loadedCharts.delete(containerId);
        this.pendingCharts.delete(containerId);
    },

    /**
     * Met a jour un graphique existant
     */
    update(containerId, data) {
        const chart = this.loadedCharts.get(containerId);
        if (chart && typeof chart.update === 'function') {
            if (data) {
                chart.data = data;
            }
            chart.update();
        }
    },

    /**
     * Retourne les statistiques
     */
    getStats() {
        return {
            pending: this.pendingCharts.size,
            loaded: this.loadedCharts.size,
            total: this.pendingCharts.size + this.loadedCharts.size
        };
    }
};

// Initialiser au chargement du DOM
document.addEventListener('DOMContentLoaded', () => {
    LazyCharts.init();
});

// Export pour modules
if (typeof module !== 'undefined' && module.exports) {
    module.exports = LazyCharts;
}
