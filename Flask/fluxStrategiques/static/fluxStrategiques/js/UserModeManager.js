/**
 * UserModeManager - Gere le mode Debutant/Expert
 * Permet de basculer entre une vue pedagogique et une vue technique
 */
class UserModeManager {
    constructor(parent) {
        this.parent = parent;
        this.mode = 'beginner'; // 'beginner' ou 'expert'
        this.storageKey = 'flux_user_mode';
    }

    /**
     * Initialisation du manager
     */
    init() {
        // Charger le mode sauvegarde
        this.loadFromStorage();

        // Configurer les boutons
        this.setupToggleButtons();

        // Appliquer le mode initial
        this.applyMode();

        console.log(`[UserModeManager] Mode initial: ${this.mode}`);
    }

    /**
     * Configure les boutons de toggle
     */
    setupToggleButtons() {
        const beginnerBtn = document.getElementById('mode-beginner');
        const expertBtn = document.getElementById('mode-expert');

        if (beginnerBtn) {
            beginnerBtn.addEventListener('click', () => {
                this.setMode('beginner');
            });
        }

        if (expertBtn) {
            expertBtn.addEventListener('click', () => {
                this.setMode('expert');
            });
        }
    }

    /**
     * Change le mode
     */
    setMode(mode) {
        if (mode === this.mode) return;

        console.log(`[UserModeManager] Changement: ${this.mode} -> ${mode}`);
        this.mode = mode;

        // Sauvegarder
        this.saveToStorage();

        // Appliquer
        this.applyMode();

        // Notifier le parent
        if (this.parent) {
            this.parent.setUserMode(mode);
        }
    }

    /**
     * Bascule entre les modes
     */
    toggleMode() {
        const newMode = this.mode === 'beginner' ? 'expert' : 'beginner';
        this.setMode(newMode);
    }

    /**
     * Applique le mode au DOM
     */
    applyMode() {
        // Appliquer l'attribut data-mode au body
        document.body.setAttribute('data-mode', this.mode);

        // Mettre a jour les boutons
        const beginnerBtn = document.getElementById('mode-beginner');
        const expertBtn = document.getElementById('mode-expert');

        if (beginnerBtn) {
            beginnerBtn.classList.toggle('active', this.mode === 'beginner');
        }
        if (expertBtn) {
            expertBtn.classList.toggle('active', this.mode === 'expert');
        }

        // Afficher/masquer les elements selon le mode
        this.toggleModeElements();
    }

    /**
     * Affiche/masque les elements selon le mode
     */
    toggleModeElements() {
        // Elements mode debutant uniquement
        document.querySelectorAll('[data-mode-beginner]').forEach(el => {
            el.style.display = this.mode === 'beginner' ? '' : 'none';
        });

        // Elements mode expert uniquement
        document.querySelectorAll('[data-mode-expert]').forEach(el => {
            el.style.display = this.mode === 'expert' ? '' : 'none';
        });

        // Classes conditionnelles
        document.querySelectorAll('[data-mode-class]').forEach(el => {
            const classes = JSON.parse(el.dataset.modeClass);
            if (classes.beginner) {
                el.classList.toggle(classes.beginner, this.mode === 'beginner');
            }
            if (classes.expert) {
                el.classList.toggle(classes.expert, this.mode === 'expert');
            }
        });
    }

    /**
     * Charge le mode depuis localStorage
     */
    loadFromStorage() {
        try {
            const saved = localStorage.getItem(this.storageKey);
            if (saved && (saved === 'beginner' || saved === 'expert')) {
                this.mode = saved;
            }
        } catch (e) {
            console.warn('[UserModeManager] Erreur lecture localStorage:', e);
        }
    }

    /**
     * Sauvegarde le mode dans localStorage
     */
    saveToStorage() {
        try {
            localStorage.setItem(this.storageKey, this.mode);
        } catch (e) {
            console.warn('[UserModeManager] Erreur ecriture localStorage:', e);
        }
    }

    /**
     * Retourne le mode actuel
     */
    getMode() {
        return this.mode;
    }

    /**
     * Verifie si on est en mode debutant
     */
    isBeginner() {
        return this.mode === 'beginner';
    }

    /**
     * Verifie si on est en mode expert
     */
    isExpert() {
        return this.mode === 'expert';
    }

    /**
     * Callback quand le mode change (appele par le parent)
     */
    onModeChange(mode) {
        if (mode !== this.mode) {
            this.mode = mode;
            this.applyMode();
        }
    }

    /**
     * Genere le contenu pedagogique pour un concept
     */
    getPedagogyContent(concept) {
        const content = {
            hhi: {
                title: "Indice de Concentration (HHI)",
                description: "L'indice HHI mesure a quel point la production d'un materiau est concentree dans peu de pays. Plus l'indice est eleve (proche de 1), plus la dependance a quelques fournisseurs est forte, ce qui augmente le risque.",
                example: "Par exemple, si un seul pays produit 90% d'un materiau, le HHI sera tres eleve (environ 0.81), indiquant un risque critique de dependance."
            },
            geopolitical: {
                title: "Risque Geopolitique",
                description: "Ce score evalue la stabilite politique des pays producteurs en utilisant les indicateurs de gouvernance mondiale (WGI). Les tensions, sanctions ou conflits dans ces pays peuvent perturber l'approvisionnement.",
                example: "Si les principaux producteurs sont dans des zones de conflit ou sous sanctions, le score de risque geopolitique sera eleve."
            },
            volatility: {
                title: "Volatilite des Prix",
                description: "Mesure les variations de prix du materiau sur les marches. Une forte volatilite indique une instabilite qui peut affecter les couts de production et la planification.",
                example: "Un materiau dont le prix a double puis chute de 50% en un an aura un score de volatilite eleve."
            },
            dependency: {
                title: "Dependance aux Importations",
                description: "Indique le pourcentage des besoins d'une region (ex: UE) qui depend des importations. Une forte dependance signifie une vulnerabilite aux perturbations des chaines d'approvisionnement.",
                example: "Si l'UE importe 95% de ses besoins en lithium, la dependance aux importations est critique."
            }
        };

        return content[concept] || null;
    }

    /**
     * Genere une explication simplifiee d'un score
     */
    getScoreExplanation(score, type = 'general') {
        if (score >= 75) {
            return {
                level: 'critical',
                icon: 'exclamation-triangle',
                message: "Risque critique - Action immediate recommandee",
                color: '#ef4444'
            };
        }
        if (score >= 50) {
            return {
                level: 'high',
                icon: 'exclamation-circle',
                message: "Risque eleve - Surveillance renforcee necessaire",
                color: '#f97316'
            };
        }
        if (score >= 25) {
            return {
                level: 'moderate',
                icon: 'info-circle',
                message: "Risque modere - A surveiller",
                color: '#eab308'
            };
        }
        return {
            level: 'low',
            icon: 'check-circle',
            message: "Risque faible - Situation stable",
            color: '#22c55e'
        };
    }

    /**
     * Genere les recommandations en fonction du mode
     */
    formatRecommendations(recommendations, score) {
        if (this.isBeginner()) {
            // Version simplifiee pour debutants
            if (score >= 75) {
                return [
                    "Ce materiau presente un risque majeur pour les approvisionnements",
                    "Diversifier les sources d'approvisionnement est essentiel",
                    "Envisager des alternatives ou du recyclage"
                ];
            }
            if (score >= 50) {
                return [
                    "Ce materiau necessite une attention particuliere",
                    "Surveiller les evolutions geopolitiques",
                    "Preparer des plans de contingence"
                ];
            }
            return [
                "La situation est relativement stable",
                "Continuer la veille strategique habituelle"
            ];
        }

        // Version complete pour experts
        return recommendations || [];
    }
}

// Export global
window.UserModeManager = UserModeManager;
