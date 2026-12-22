/**
 * Module International - GEOPOL Economic Dashboard
 * Gestion de l'onglet indicateurs internationaux
 */

import { escapeHtml, fetchAPI } from './utils.js';

let chartInternational = null;
let selectedIndicators = [];

/**
 * Charge les données internationales
 */
export async function loadInternationalData() {
    console.log('🌍 Chargement des données internationales...');

    try {
        // Charger les indicateurs disponibles
        const available = await fetchAPI('/economic/api/international/available-indicators');
        if (available.success) {
            renderAvailableIndicators(available.data);
        }

        // Charger les indicateurs sélectionnés
        const selected = await fetchAPI('/economic/api/international/selected-indicators');
        if (selected.success) {
            renderSelectedIndicators(selected.data);
        }

        console.log('✅ Données internationales chargées');
    } catch (error) {
        console.error('❌ Erreur chargement international:', error);
        showInternationalError();
    }
}

function renderAvailableIndicators(indicators) {
    const container = document.getElementById('availableIndicators');
    if (!container) return;

    if (!indicators || indicators.length === 0) {
        container.innerHTML = safeHTML`
            <p class="text-gray-400 text-center py-4">
                Aucun indicateur disponible
            </p>
        `;
        return;
    }

    container.innerHTML = indicators.map(ind => `
        <div class="flex items-center justify-between p-3 bg-gray-800 rounded-lg hover:bg-gray-700 transition cursor-pointer"
             onclick="window.EconomicDashboard.international.addIndicator('${escapeHtml(ind.id)}')">
            <div>
                <span class="text-white font-medium">${escapeHtml(ind.name)}</span>
                <span class="text-gray-400 text-sm ml-2">${escapeHtml(ind.category || '')}</span>
            </div>
            <i class="fas fa-plus text-blue-400"></i>
        </div>
    `).join('');
}

function renderSelectedIndicators(indicators) {
    const container = document.getElementById('selectedIndicatorsGrid');
    if (!container) return;

    if (!indicators || indicators.length === 0) {
        container.innerHTML = safeHTML`
            <div class="col-span-full text-center py-8">
                <i class="fas fa-globe text-gray-600 text-4xl mb-3"></i>
                <p class="text-gray-400">Sélectionnez des indicateurs à suivre</p>
            </div>
        `;
        return;
    }

    container.innerHTML = indicators.map(ind => `
        <div class="bg-gray-800 rounded-xl p-4 border border-gray-700">
            <div class="flex justify-between items-start mb-2">
                <span class="text-white font-medium">${escapeHtml(ind.name)}</span>
                <button onclick="window.EconomicDashboard.international.removeIndicator('${escapeHtml(ind.id)}')"
                        class="text-gray-500 hover:text-red-400 transition">
                    <i class="fas fa-times"></i>
                </button>
            </div>
            <div class="text-2xl font-bold text-white mb-1">
                ${ind.value != null ? ind.value.toLocaleString('fr-FR') : 'N/A'}
            </div>
            <div class="text-sm text-gray-400">
                ${escapeHtml(ind.country || '')} • ${escapeHtml(ind.period || '')}
            </div>
        </div>
    `).join('');
}

function showInternationalError() {
    const container = document.getElementById('selectedIndicatorsGrid');
    if (!container) return;

    container.innerHTML = safeHTML`
        <div class="col-span-full bg-red-900/20 border border-red-600/50 rounded-xl p-6 text-center">
            <i class="fas fa-exclamation-circle text-red-400 text-3xl mb-3"></i>
            <p class="text-red-200 font-semibold">Erreur de chargement</p>
            <button onclick="window.EconomicDashboard.international.refresh()"
                    class="mt-4 bg-red-600 hover:bg-red-700 text-white px-4 py-2 rounded-lg text-sm">
                Réessayer
            </button>
        </div>
    `;
}

export async function addIndicator(indicatorId) {
    try {
        await fetchAPI('/economic/api/international/selected-indicators', {
            method: 'POST',
            body: JSON.stringify({ indicator_id: indicatorId })
        });
        await loadInternationalData();
    } catch (error) {
        console.error('Erreur ajout indicateur:', error);
    }
}

export async function removeIndicator(indicatorId) {
    try {
        await fetchAPI(`/economic/api/international/selected-indicators/${indicatorId}`, {
            method: 'DELETE'
        });
        await loadInternationalData();
    } catch (error) {
        console.error('Erreur suppression indicateur:', error);
    }
}

export function refresh() {
    console.log('🔄 Rafraîchissement International...');
    loadInternationalData();
}

export function init() {
    console.log('✅ Module International initialisé');
}

export default {
    loadInternationalData,
    addIndicator,
    removeIndicator,
    refresh,
    init
};
