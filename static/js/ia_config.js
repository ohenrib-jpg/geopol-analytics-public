// Variables globales
let providersData = {};
let preferencesData = {};
let performanceData = {};
let usageData = {};
let securityData = {};
let cacheData = {};

// Initialisation
document.addEventListener('DOMContentLoaded', function() {
    loadProviders();
    loadPreferences();
    loadPerformanceStats();
    loadUsageStats();
    loadSecurityStatus();
    loadCacheStatus();
});

// Charger les providers
async function loadProviders() {
    try {
        const response = await fetch('/api/config/ia/providers');
        const data = await response.json();

        providersData = data.providers;
        preferencesData = data.preferences;

        let html = '';
        for (const [providerName, provider] of Object.entries(providersData)) {
            html += `
                <div class="bg-white rounded-lg shadow p-4 border-l-4 border-${provider.status === 'online' ? 'green' : 'red'}-500">
                    <div class="flex justify-between items-start mb-3">
                        <div>
                            <h3 class="font-bold text-lg">${provider.name}</h3>
                            <p class="text-sm text-gray-600">${provider.model}</p>
                        </div>
                        <span class="inline-block px-2 py-1 rounded-full text-xs font-medium ${
                            provider.status === 'online' ? 'bg-green-100 text-green-800' :
                            provider.status === 'offline' ? 'bg-red-100 text-red-800' :
                            'bg-yellow-100 text-yellow-800'
                        }">
                            ${provider.status}
                        </span>
                    </div>

                    <div class="grid grid-cols-2 gap-4 mb-3">
                        <div>
                            <label class="block text-xs font-medium text-gray-700 mb-1">Actif</label>
                            <input type="checkbox" ${provider.enabled ? 'checked' : ''} onchange="toggleProvider('${providerName}'); loadProviders()" class="w-4 h-4">
                        </div>
                        <div>
                            <label class="block text-xs font-medium text-gray-700 mb-1">Modèle</label>
                            <select onchange="updateProviderModel('${providerName}')" class="w-full px-2 py-1 border border-gray-300 rounded">
                                <option value="${provider.config.model}">${provider.config.model}</option>
                                <option value="custom">Autre...</option>
                            </select>
                        </div>
                    </div>

                    <div class="space-y-2">
                        ${provider.errors.map(error =>
                            `<div class="text-sm text-red-600"><i class="fas fa-exclamation-triangle mr-1"></i>${error}</div>`
                        ).join('')}
                        ${provider.warnings.map(warning =>
                            `<div class="text-sm text-yellow-600"><i class="fas fa-exclamation mr-1"></i>${warning}</div>`
                        ).join('')}
                    </div>

                    <div class="mt-3 pt-3 border-t border-gray-200">
                        <button onclick="testProvider('${providerName}')" class="px-3 py-1 bg-blue-600 text-white text-xs rounded hover:bg-blue-700 transition">
                            <i class="fas fa-plug mr-1"></i>
                            Tester
                        </button>
                        <button onclick="showProviderConfig('${providerName}')" class="px-3 py-1 bg-gray-600 text-white text-xs rounded hover:bg-gray-700 transition ml-2">
                            <i class="fas fa-cog mr-1"></i>
                            Config
                        </button>
                    </div>
                </div>
            `;
        }

        document.getElementById('providers-list').innerHTML = html;
    } catch (error) {
        console.error('Erreur chargement providers:', error);
        showMessage('Erreur', 'Impossible de charger les providers IA', 'error');
    }
}

// Charger les préférences
function loadPreferences() {
    // Remplir les champs de formulaire
    document.getElementById('default-provider').value = preferencesData.default_provider || 'openrouter';
    document.getElementById('ai-preference').value = preferencesData.ai_preference || 'remote';
    document.getElementById('rag-enabled').checked = preferencesData.rag_enabled !== false;
    document.getElementById('auto-switch-provider').checked = preferencesData.auto_switch_provider !== false;
    document.getElementById('batch-processing').checked = preferencesData.batch_processing !== false;
    document.getElementById('performance-monitoring').checked = preferencesData.performance_monitoring !== false;
}

// Sauvegarder les préférences
async function savePreferences() {
    try {
        const preferences = {
            default_provider: document.getElementById('default-provider').value,
            ai_preference: document.getElementById('ai-preference').value,
            rag_enabled: document.getElementById('rag-enabled').checked,
            auto_switch_provider: document.getElementById('auto-switch-provider').checked,
            batch_processing: document.getElementById('batch-processing').checked,
            performance_monitoring: document.getElementById('performance-monitoring').checked
        };

        const response = await fetch('/api/config/ia/preferences', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
            },
            body: JSON.stringify({ preferences })
        });

        const data = await response.json();
        if (data.success) {
            showMessage('Succès', 'Préférences sauvegardées', 'success');
        } else {
            showMessage('Erreur', data.message || 'Erreur lors de la sauvegarde', 'error');
        }
    } catch (error) {
        console.error('Erreur sauvegarde préférences:', error);
        showMessage('Erreur', 'Erreur lors de la sauvegarde', 'error');
    }
}

// Réinitialiser aux valeurs par défaut
async function resetToDefaults() {
    if (!confirm('Voulez-vous vraiment réinitialiser toutes les configurations aux valeurs par défaut ?')) {
        return;
    }

    try {
        const response = await fetch('/api/config/ia/reset?confirm=true', {
            method: 'POST'
        });

        const data = await response.json();
        if (data.success) {
            showMessage('Succès', 'Configuration réinitialisée', 'success');
            loadProviders();
            loadPreferences();
        } else {
            showMessage('Erreur', data.message || 'Erreur lors de la réinitialisation', 'error');
        }
    } catch (error) {
        console.error('Erreur réinitialisation:', error);
        showMessage('Erreur', 'Erreur lors de la réinitialisation', 'error');
    }
}

// Tester un provider
async function testProvider(providerName) {
    try {
        const response = await fetch('/api/config/ia/providers/test', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
            },
            body: JSON.stringify({ provider: providerName })
        });

        const data = await response.json();
        if (data.success) {
            showMessage('Succès', `${providerName} connecté avec succès (${data.response_time}s)`, 'success');
            // Mettre à jour le statut
            loadProviders();
        } else {
            showMessage('Erreur', data.message || 'Erreur lors du test', 'error');
        }
    } catch (error) {
        console.error('Erreur test provider:', error);
        showMessage('Erreur', 'Erreur lors du test', 'error');
    }
}

// Activer/désactiver un provider
async function toggleProvider(providerName) {
    const provider = providersData[providerName];
    provider.enabled = !provider.enabled;

    try {
        const response = await fetch('/api/config/ia/providers/config', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
            },
            body: JSON.stringify({
                provider: providerName,
                config: { enabled: provider.enabled }
            })
        });

        const data = await response.json();
        if (data.success) {
            showMessage('Succès', provider.enabled ? 'Provider activé' : 'Provider désactivé', 'success');
        } else {
            showMessage('Erreur', data.message || 'Erreur lors de la modification', 'error');
        }
    } catch (error) {
        console.error('Erreur toggle provider:', error);
        showMessage('Erreur', 'Erreur lors de la modification', 'error');
    }
}

// Charger les statistiques de performance
async function loadPerformanceStats() {
    try {
        const response = await fetch('/api/config/ia/performance/stats');
        const data = await response.json();
        performanceData = data.stats;

        // Mettre à jour les compteurs
        document.querySelector('[data-total-requests]').textContent = performanceData.total_requests;
        document.querySelector('[data-success-rate]').textContent = `${(performanceData.success_rate * 100).toFixed(1)}%`;
        document.querySelector('[data-avg-response]').textContent = `${performanceData.avg_response_time.toFixed(2)}s`;

        // Générer les graphiques
        generatePerformanceChart(performanceData);
        generateTrendsChart(performanceData);
    } catch (error) {
        console.error('Erreur chargement stats performance:', error);
    }
}

// Charger les statistiques d'utilisation
async function loadUsageStats() {
    try {
        const response = await fetch('/api/config/ia/usage/stats');
        const data = await response.json();
        usageData = data.stats;

        // Mettre à jour les compteurs
        document.querySelector('[data-requests-today]').textContent = usageData.requests_today;
        document.querySelector('[data-tokens-used]').textContent = usageData.tokens_used;
        document.querySelector('[data-cost-estimate]').textContent = `$${usageData.cost_estimate.toFixed(2)}`;

        // Générer les graphiques
        generateUsageChart(usageData);
        generateTopModels(usageData);
    } catch (error) {
        console.error('Erreur chargement stats utilisation:', error);
    }
}

// Charger le statut de sécurité
async function loadSecurityStatus() {
    try {
        const response = await fetch('/api/config/ia/security/status');
        const data = await response.json();
        securityData = data.security;

        document.getElementById('encryption-status').textContent = securityData.encryption_enabled ? 'activé' : 'désactivé';
        document.getElementById('rate-limit').textContent = `${securityData.max_requests_per_minute || 60} req/min`;

        // Charger la whitelist IP
        loadIPWhitelist();
    } catch (error) {
        console.error('Erreur chargement statut sécurité:', error);
    }
}

// Charger le statut du cache
async function loadCacheStatus() {
    try {
        const response = await fetch('/api/config/ia/cache/status');
        const data = await response.json();
        cacheData = data.cache;

        document.getElementById('cache-status').textContent = cacheData.enabled ? 'activé' : 'désactivé';
        document.getElementById('redis-status').textContent = cacheData.redis_enabled ? 'activé' : 'désactivé';
        document.getElementById('cache-items').textContent = cacheData.items_count;
        document.getElementById('cache-memory').textContent = cacheData.memory_usage;
    } catch (error) {
        console.error('Erreur chargement statut cache:', error);
    }
}

// Générer le graphique de performance
function generatePerformanceChart(stats) {
    const ctx = document.getElementById('performance-chart').getContext('2d');
    const labels = Object.keys(stats.requests_by_provider);
    const data = Object.values(stats.requests_by_provider).map(p => p.avg_time);

    new Chart(ctx, {
        type: 'bar',
        data: {
            labels: labels,
            datasets: [{
                label: 'Temps de réponse moyen (s)',
                data: data,
                backgroundColor: 'rgba(59, 130, 246, 0.6)',
                borderColor: 'rgba(59, 130, 246, 1)',
                borderWidth: 1
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            scales: {
                y: {
                    beginAtZero: true
                }
            }
        }
    });
}

// Générer le graphique des tendances
function generateTrendsChart(stats) {
    const ctx = document.getElementById('trends-chart').getContext('2d');
    const labels = stats.performance_trend.map(t => t.hour);
    const data = stats.performance_trend.map(t => t.avg_time);

    new Chart(ctx, {
        type: 'line',
        data: {
            labels: labels,
            datasets: [{
                label: 'Temps de réponse moyen (s)',
                data: data,
                borderColor: 'rgba(16, 185, 129, 1)',
                backgroundColor: 'rgba(16, 185, 129, 0.2)',
                tension: 0.4
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            scales: {
                y: {
                    beginAtZero: true
                }
            }
        }
    });
}

// Générer le graphique d'utilisation
function generateUsageChart(stats) {
    const ctx = document.getElementById('usage-chart').getContext('2d');
    const labels = Object.keys(stats.usage_by_provider);
    const data = Object.values(stats.usage_by_provider).map(p => p.requests);

    new Chart(ctx, {
        type: 'doughnut',
        data: {
            labels: labels,
            datasets: [{
                data: data,
                backgroundColor: [
                    '#3B82F6',
                    '#10B86D',
                    '#F59E0B',
                    '#EF4444',
                    '#8B5CF6'
                ]
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: {
                    position: 'bottom'
                }
            }
        }
    });
}

// Générer la liste des top modèles
function generateTopModels(stats) {
    const container = document.getElementById('top-models');
    const topModels = stats.top_models.slice(0, 5);

    let html = '';
    topModels.forEach((model, index) => {
        html += `
            <div class="flex items-center justify-between p-3 bg-gray-50 rounded-lg">
                <div class="flex items-center space-x-2">
                    <span class="text-sm font-semibold text-gray-700">${index + 1}. ${model.model}</span>
                    <span class="text-xs text-gray-500">(${model.provider})</span>
                </div>
                <div class="text-right">
                    <div class="text-sm font-medium text-blue-600">${model.request_count} req</div>
                    <div class="text-xs text-gray-500">${model.tokens} tokens</div>
                </div>
            </div>
        `;
    });

    container.innerHTML = html;
}

// Vider le cache
async function clearCache() {
    if (!confirm('Voulez-vous vraiment vider tout le cache ?')) {
        return;
    }

    try {
        const response = await fetch('/api/config/ia/cache/clear', {
            method: 'POST'
        });

        const data = await response.json();
        if (data.success) {
            showMessage('Succès', 'Cache vidé', 'success');
            loadCacheStatus();
        } else {
            showMessage('Erreur', data.message || 'Erreur lors de la vidange', 'error');
        }
    } catch (error) {
        console.error('Erreur vidange cache:', error);
        showMessage('Erreur', 'Erreur lors de la vidange', 'error');
    }
}

// Charger la whitelist IP
async function loadIPWhitelist() {
    // Cette fonction serait implémentée pour charger les IPs autorisées
    const whitelist = ['127.0.0.1', '192.168.1.1', '10.0.0.1'];
    const container = document.getElementById('ip-whitelist');

    let html = whitelist.map(ip =>
        `<div class="flex items-center justify-between p-2 bg-gray-50 rounded">
            <span class="text-sm text-gray-700">${ip}</span>
            <button onclick="removeIP('${ip}')" class="text-red-600 hover:text-red-800 text-xs">
                <i class="fas fa-trash"></i>
            </button>
        </div>`
    ).join('');

    container.innerHTML = html;
}

// Supprimer une IP de la whitelist
function removeIP(ip) {
    if (confirm(`Voulez-vous supprimer ${ip} de la whitelist ?`)) {
        // Implémentation de la suppression
        console.log('Supprimer IP:', ip);
        loadIPWhitelist();
    }
}

// Ajouter une IP à la whitelist
function addIP() {
    const ip = prompt('Entrez l\'adresse IP à ajouter:');
    if (ip && confirm(`Ajouter ${ip} à la whitelist ?`)) {
        // Implémentation de l\'ajout
        console.log('Ajouter IP:', ip);
        loadIPWhitelist();
    }
}

// Afficher un message
function showMessage(title, text, type) {
    const messagesDiv = document.getElementById('messages');
    const message = document.createElement('div');
    message.className = `mb-4 p-4 rounded-lg border ${type === 'success' ? 'border-green-500 bg-green-50' :
                                 type === 'error' ? 'border-red-500 bg-red-50' :
                                 'border-yellow-500 bg-yellow-50'}`;
    message.innerHTML = `
        <div class="flex justify-between items-center">
            <div>
                <h3 class="font-bold ${type === 'success' ? 'text-green-800' :
                               type === 'error' ? 'text-red-800' : 'text-yellow-800'}">${title}</h3>
                <p class="text-sm ${type === 'success' ? 'text-green-700' :
                               type === 'error' ? 'text-red-700' : 'text-yellow-700'}">${text}</p>
            </div>
            <button onclick="this.parentElement.parentElement.remove()" class="text-gray-400 hover:text-gray-600">
                <i class="fas fa-times"></i>
            </button>
        </div>
    `;
    messagesDiv.appendChild(message);

    // Auto-suppression après 5 secondes
    setTimeout(() => {
        if (message.parentNode) {
            message.remove();
        }
    }, 5000);
}

// Rafraîchir automatiquement toutes les 30 secondes
setInterval(() => {
    if (currentTab === 'providers') loadProviders();
    if (currentTab === 'performance') loadPerformanceStats();
    if (currentTab === 'analytics') loadUsageStats();
    if (currentTab === 'cache') loadCacheStatus();
}, 30000);