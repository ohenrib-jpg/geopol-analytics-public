// Orchestrateur principal du module FluxStrategiques
// Responsabilités :
// 1. Initialisation et chargement des dépendances
// 2. Gestion du routing côté client
// 3. Coordination entre les différentes vues
// 4. Gestion de l'état global

import * as api from './api.js';

// État global de l'application
const state = {
    // Configuration
    region: 'EU27',
    // Données en cache
    materials: {},
    alerts: {},
    comparisons: {},
    // État UI
    currentView: null,
    currentMaterial: null,
    currentParams: {},
    isLoading: false,
    lastError: null
};

// Références aux éléments DOM principaux
let appContainer = null;
let viewContainer = null;
let loadingIndicator = null;
let errorDisplay = null;

// Vues disponibles (chargées dynamiquement)
const views = {
    dashboard: null,
    material: null,
    alerts: null,
    comparison: null,
    map: null
};

/**
 * Initialise l'application
 * @param {HTMLElement} container - Élément DOM conteneur
 */
export async function init(container) {
    if (!container) {
        throw new Error('Container element is required');
    }

    appContainer = container;

    // Charger la région sauvegardée depuis localStorage
    const savedRegion = localStorage.getItem('flux_region');
    if (savedRegion) {
        state.region = savedRegion;
    }

    // Créer la structure DOM de base
    renderBaseLayout();

    // Vérifier que l'API est disponible
    try {
        await api.healthCheck();
        console.log('[FluxStrategiques] API health check passed');
    } catch (error) {
        showError('L\'API FluxStrategiques n\'est pas disponible. Veuillez réessayer plus tard.');
        return;
    }

    // Initialiser le routing côté client
    initRouting();

    // Charger la vue initiale basée sur l'URL
    navigateToCurrentURL();
}

/**
 * Crée la structure DOM de base de l'application
 */
function renderBaseLayout() {
    // Vider le conteneur
    appContainer.innerHTML = '';

    // En-tête compact — style EMMA
    const header = document.createElement('header');
    header.className = 'flux-header';
    header.style.cssText = `
        background: rgba(2,4,8,0.97);
        border-bottom: 1px solid rgba(100,240,200,0.18);
        padding: 0.5rem 1.5rem;
        display: flex; align-items: center; gap: 1.5rem;
        flex-wrap: wrap;
    `;
    header.innerHTML = `
        <div style="color:#64f0c8;font-size:0.7rem;letter-spacing:0.12em;font-weight:700;white-space:nowrap;">
            ◆ FLUX STRATÉGIQUES
            <span style="color:#6a8a82;font-weight:400;margin-left:0.75rem;">risques d'approvisionnement</span>
        </div>
        <nav class="flux-nav" style="display:flex;gap:2px;background:rgba(255,255,255,0.03);border:1px solid rgba(100,240,200,0.1);border-radius:6px;padding:3px;">
            <button class="flux-nav__item" data-view="dashboard" style="font-size:0.72rem;padding:0.3rem 0.8rem;border-radius:4px;">◈ Dashboard</button>
            <button class="flux-nav__item" data-view="material"  style="font-size:0.72rem;padding:0.3rem 0.8rem;border-radius:4px;">▣ Matériau</button>
            <button class="flux-nav__item" data-view="alerts"    style="font-size:0.72rem;padding:0.3rem 0.8rem;border-radius:4px;">⚠ Alertes</button>
            <button class="flux-nav__item" data-view="comparison"style="font-size:0.72rem;padding:0.3rem 0.8rem;border-radius:4px;">⊛ Comparer</button>
            <button class="flux-nav__item" data-view="map"       style="font-size:0.72rem;padding:0.3rem 0.8rem;border-radius:4px;">⊕ Carte</button>
        </nav>
        <div class="flux-region-selector" style="margin-left:auto;display:flex;align-items:center;gap:0.5rem;">
            <label style="color:#6a8a82;font-size:0.68rem;letter-spacing:0.08em;">RÉGION</label>
            <select id="region-selector" style="background:#0c1220;color:#64f0c8;border:1px solid rgba(100,240,200,0.2);border-radius:4px;padding:0.25rem 0.5rem;font-size:0.72rem;cursor:pointer;">
                <option value="EU27">UE27</option>
                <option value="US">USA</option>
                <option value="CN">Chine</option>
                <option value="JP">Japon</option>
                <option value="GLOBAL">Global</option>
            </select>
        </div>
    `;

    // Conteneur principal pour le contenu
    viewContainer = document.createElement('main');
    viewContainer.className = 'flux-view-container';
    viewContainer.id = 'flux-view-container';

    // Indicateur de chargement
    loadingIndicator = document.createElement('div');
    loadingIndicator.className = 'flux-loading';
    loadingIndicator.innerHTML = '<div class="flux-loading__spinner"></div><p>Chargement...</p>';
    loadingIndicator.style.display = 'none';

    // Affichage d'erreur
    errorDisplay = document.createElement('div');
    errorDisplay.className = 'flux-error';
    errorDisplay.style.display = 'none';

    // Assembler tout (pas de footer — base.html gère le bas de page)
    appContainer.appendChild(header);
    appContainer.appendChild(loadingIndicator);
    appContainer.appendChild(errorDisplay);
    appContainer.appendChild(viewContainer);

    // Ajouter les écouteurs d'événements
    setupEventListeners();
}

/**
 * Configure les écouteurs d'événements globaux
 */
function setupEventListeners() {
    // Navigation
    document.querySelectorAll('.flux-nav__item').forEach(button => {
        button.addEventListener('click', (e) => {
            const view = e.target.dataset.view;
            navigateToView(view);
        });
    });

    // Sélecteur de région
    const regionSelector = document.getElementById('region-selector');
    if (regionSelector) {
        regionSelector.value = state.region;
        regionSelector.addEventListener('change', (e) => {
            state.region = e.target.value;
            // Sauvegarder la région dans localStorage
            localStorage.setItem('flux_region', state.region);
            // Recharger la vue actuelle avec la nouvelle région
            reloadCurrentView();
        });
    }
}

/**
 * Initialise le routing côté client
 */
function initRouting() {
    // Intercepter les clics sur les liens internes
    document.addEventListener('click', (e) => {
        const link = e.target.closest('a[data-internal]');
        if (link) {
            e.preventDefault();
            const href = link.getAttribute('href');
            navigateToPath(href);
        }
    });

    // Gérer les changements d'URL (historique)
    window.addEventListener('popstate', () => {
        navigateToCurrentURL();
    });
}

/**
 * Navigue vers l'URL actuelle
 */
function navigateToCurrentURL() {
    const path = window.location.pathname;
    const searchParams = new URLSearchParams(window.location.search);

    // Extraire les paramètres de la route FluxStrategiques
    if (path.includes('/flux-strategiques/material/')) {
        const segments = path.split('/');
        const materialCode = segments[segments.length - 1];
        navigateToMaterial(materialCode);
    } else if (path === '/flux-strategiques/material' || path === '/flux-strategiques/material/') {
        navigateToView('material');
    } else if (path.includes('/flux-strategiques/alerts')) {
        const material = searchParams.get('material');
        navigateToAlerts(material);
    } else if (path.includes('/flux-strategiques/compare')) {
        const materials = searchParams.get('materials');
        navigateToComparison(materials ? materials.split(',') : []);
    } else if (path.includes('/flux-strategiques/map')) {
        const material = searchParams.get('material');
        navigateToMap(material);
    } else if (path === '/flux-strategiques/' || path === '/flux-strategiques') {
        // Page d'accueil : Dashboard
        navigateToDashboard();
    } else {
        // Page d'accueil par défaut (fallback)
        navigateToDashboard();
    }
}

/**
 * Navigue vers une vue spécifique
 * @param {string} viewName - Nom de la vue ('material', 'alerts', 'comparison', 'map')
 * @param {object} params - Paramètres de la vue
 */
async function navigateToView(viewName, params = {}) {
    // Mettre à jour l'état
    state.currentView = viewName;
    state.currentMaterial = params.materialCode || null;
    state.currentParams = params;

    // Mettre à jour l'URL (sans recharger la page)
    updateURL(viewName, params);

    // Mettre à jour la navigation active
    updateActiveNavItem(viewName);

    // Charger et afficher la vue
    await loadAndRenderView(viewName, params);
}

/**
 * Navigue vers la page d'un matériau spécifique
 * @param {string} materialCode - Code du matériau
 */
async function navigateToMaterial(materialCode) {
    await navigateToView('material', { materialCode });
}

/**
 * Navigue vers la page des alertes
 * @param {string} materialCode - Code du matériau (optionnel)
 */
async function navigateToAlerts(materialCode = null) {
    await navigateToView('alerts', { materialCode });
}

/**
 * Navigue vers la page de comparaison
 * @param {string[]} materialCodes - Liste des codes matériaux
 */
async function navigateToComparison(materialCodes = []) {
    await navigateToView('comparison', { materialCodes });
}

/**
 * Navigue vers la carte
 * @param {string} materialCode - Code du matériau (optionnel)
 */
async function navigateToMap(materialCode = null) {
    await navigateToView('map', { materialCode });
}

/**
 * Navigue vers le dashboard principal
 */
async function navigateToDashboard() {
    await navigateToView('dashboard');
}

/**
 * Navigue vers un chemin spécifique
 * @param {string} path - Chemin relatif (ex: '/material/NEODYMIUM')
 */
function navigateToPath(path) {
    // Implémentation simplifiée - à compléter selon la structure des routes
    window.history.pushState({}, '', path);
    navigateToCurrentURL();
}

/**
 * Met à jour l'URL dans la barre d'adresse
 * @param {string} viewName - Nom de la vue
 * @param {object} params - Paramètres
 */
function updateURL(viewName, params) {
    let path = '/flux-strategiques';
    const queryParams = new URLSearchParams();

    switch (viewName) {
        case 'dashboard':
            // Reste sur la racine /flux-strategiques/
            break;
        case 'material':
            if (params.materialCode) {
                path += `/material/${params.materialCode}`;
            } else {
                path += '/material';
            }
            break;
        case 'alerts':
            path += '/alerts';
            if (params.materialCode) {
                queryParams.set('material', params.materialCode);
            }
            break;
        case 'comparison':
            path += '/compare';
            if (params.materialCodes && params.materialCodes.length > 0) {
                queryParams.set('materials', params.materialCodes.join(','));
            }
            break;
        case 'map':
            path += '/map';
            if (params.materialCode) {
                queryParams.set('material', params.materialCode);
            }
            break;
    }

    // Ajouter la région si différente de la valeur par défaut
    if (state.region !== 'EU27') {
        queryParams.set('region', state.region);
    }

    const queryString = queryParams.toString();
    const url = queryString ? `${path}?${queryString}` : path;

    window.history.pushState({ view: viewName, params }, '', url);
}

/**
 * Met à jour l'élément de navigation actif
 * @param {string} viewName - Nom de la vue active
 */
function updateActiveNavItem(viewName) {
    document.querySelectorAll('.flux-nav__item').forEach(button => {
        const isActive = button.dataset.view === viewName;
        button.classList.toggle('flux-nav__item--active', isActive);
    });
}

/**
 * Charge et affiche une vue
 * @param {string} viewName - Nom de la vue
 * @param {object} params - Paramètres de la vue
 */
async function loadAndRenderView(viewName, params) {
    try {
        showLoading();

        // Charger dynamiquement le module de la vue si nécessaire
        if (!views[viewName]) {
            views[viewName] = await import(`./views/${viewName}.js`);
        }

        // Nettoyer le conteneur
        viewContainer.innerHTML = '';

        // Rendre la vue
        const viewElement = await views[viewName].render(params, state);
        if (viewElement) {
            viewContainer.appendChild(viewElement);
        }

        hideLoading();
        hideError();
    } catch (error) {
        console.error(`Failed to load view ${viewName}:`, error);
        showError(`Impossible de charger la vue ${viewName}. Veuillez réessayer.`);
    }
}

/**
 * Recharge la vue actuelle avec les paramètres actuels
 */
async function reloadCurrentView() {
    if (state.currentView) {
        // Restaurer les params complets (notamment materialCodes pour la vue comparaison)
        const params = { ...state.currentParams };
        // S'assurer que materialCode est synchronisé si setté séparément
        if (state.currentMaterial && !params.materialCode) {
            params.materialCode = state.currentMaterial;
        }
        await navigateToView(state.currentView, params);
    }
}

/**
 * Affiche l'indicateur de chargement
 */
function showLoading() {
    state.isLoading = true;
    if (loadingIndicator) {
        loadingIndicator.style.display = 'block';
    }
}

/**
 * Masque l'indicateur de chargement
 */
function hideLoading() {
    state.isLoading = false;
    if (loadingIndicator) {
        loadingIndicator.style.display = 'none';
    }
}

/**
 * Affiche un message d'erreur
 * @param {string} message - Message d'erreur
 */
function showError(message) {
    state.lastError = message;
    if (errorDisplay) {
        errorDisplay.innerHTML = `
            <div class="flux-error__content">
                <span class="flux-error__icon">⚠️</span>
                <p>${message}</p>
                <button class="flux-error__retry" onclick="window.location.reload()">Réessayer</button>
            </div>
        `;
        errorDisplay.style.display = 'block';
    }
}

/**
 * Masque le message d'erreur
 */
function hideError() {
    state.lastError = null;
    if (errorDisplay) {
        errorDisplay.style.display = 'none';
    }
}

/**
 * Récupère l'état global (lecture seule)
 * @returns {object} Copie de l'état
 */
export function getState() {
    return { ...state };
}

/**
 * Change la région
 * @param {string} region - Nouvelle région
 */
export function setRegion(region) {
    state.region = region;
    const selector = document.getElementById('region-selector');
    if (selector) {
        selector.value = region;
    }
}

// Export par défaut
export default {
    init,
    getState,
    setRegion,
    navigateToMaterial,
    navigateToAlerts,
    navigateToComparison,
    navigateToMap
};