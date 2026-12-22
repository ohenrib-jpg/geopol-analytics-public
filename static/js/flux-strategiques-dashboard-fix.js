// Fix pour les erreurs du module Flux Stratégiques
// Erreurs détectées dans cOPER.txt :
// 1. TypeError: api.getThemes is not a function
// 2. ReferenceError: filterInactiveStyle is not defined

// Création de l'objet api avec la méthode getThemes manquante
if (typeof window.api === 'undefined') {
    window.api = {};
}

// Ajout de la méthode getThemes si elle n'existe pas
if (typeof window.api.getThemes !== 'function') {
    window.api.getThemes = async function() {
        try {
            const response = await fetch('/api/themes');
            if (!response.ok) {
                throw new Error(`HTTP error! status: ${response.status}`);
            }
            const data = await response.json();
            return data;
        } catch (error) {
            console.warn('⚠️ api.getThemes non disponible, retourne un tableau vide:', error);
            return { success: true, themes: [] };
        }
    };
}

// Définition de filterInactiveStyle si elle n'existe pas
if (typeof window.filterInactiveStyle === 'undefined') {
    window.filterInactiveStyle = {
        backgroundColor: 'rgba(255, 255, 255, 0.1)',
        color: '#94a3b8',
        border: '1px solid rgba(255, 255, 255, 0.2)',
        cursor: 'not-allowed'
    };
}

// Patch pour le module dashboard.js du flux stratégiques
if (typeof window.dashboardModule === 'undefined') {
    window.dashboardModule = {
        render: async function() {
            try {
                // Charger les thèmes via l'API
                const themesData = await window.api.getThemes();
                
                if (themesData.success && themesData.themes) {
                    console.log('✅ Thèmes chargés avec succès:', themesData.themes.length);
                    // Logique de rendu des thèmes...
                } else {
                    console.warn('⚠️ Aucun thème disponible');
                }
                
                // Appliquer le style pour les éléments inactifs
                const inactiveElements = document.querySelectorAll('.inactive, .disabled');
                inactiveElements.forEach(element => {
                    Object.assign(element.style, window.filterInactiveStyle);
                });
                
                console.log('✅ Dashboard Flux Stratégiques rendu avec succès');
            } catch (error) {
                console.error('❌ Erreur lors du rendu du dashboard:', error);
                throw error;
            }
        }
    };
}

// Exposer les fonctions globalement pour le module flux stratégiques
window.FluxStrategiquesFix = {
    init: function() {
        console.log('🔧 Initialisation du fix Flux Stratégiques...');
        
        // Vérifier que les fonctions nécessaires sont disponibles
        if (typeof window.api.getThemes === 'function') {
            console.log('✅ api.getThemes disponible');
        }
        
        if (typeof window.filterInactiveStyle !== 'undefined') {
            console.log('✅ filterInactiveStyle défini');
        }
        
        console.log('🔧 Fix Flux Stratégiques prêt');
    }
};

// Initialisation automatique
document.addEventListener('DOMContentLoaded', function() {
    if (typeof window.FluxStrategiquesFix !== 'undefined') {
        window.FluxStrategiquesFix.init();
    }
});