/**
 * Cache Monitoring Dashboard - GEOPOL
 * Phase 3.3.3 - Invalidation Intelligente
 */

// Configuration
const API_BASE = '/economic/api/cache';
const REFRESH_INTERVAL = 30000; // 30 secondes
const CHART_MAX_DAYS = 7;

// State
let hitRateChart = null;
let responseTimeChart = null;
let refreshTimer = null;

// Initialize dashboard on page load
document.addEventListener('DOMContentLoaded', () => {
    console.log('[CACHE-MONITOR] Initialisation du dashboard');

    // Setup event listeners
    setupEventListeners();

    // Load initial data
    loadAllData();

    // Setup auto-refresh
    refreshTimer = setInterval(loadAllData, REFRESH_INTERVAL);
});

// Cleanup on page unload
window.addEventListener('beforeunload', () => {
    if (refreshTimer) {
        clearInterval(refreshTimer);
    }
});

/**
 * Setup event listeners for interactive elements
 */
function setupEventListeners() {
    // Refresh button
    document.getElementById('refresh-btn').addEventListener('click', () => {
        loadAllData();
    });

    // Pattern presets
    document.querySelectorAll('.pattern-preset').forEach(btn => {
        btn.addEventListener('click', () => {
            document.getElementById('pattern-input').value = btn.dataset.pattern;
        });
    });

    // Invalidation actions
    document.getElementById('invalidate-pattern-btn').addEventListener('click', invalidatePattern);
    document.getElementById('invalidate-source-btn').addEventListener('click', invalidateSource);
    document.getElementById('invalidate-type-btn').addEventListener('click', invalidateType);
    document.getElementById('cleanup-btn').addEventListener('click', cleanupCache);
}

/**
 * Load all dashboard data
 */
async function loadAllData() {
    console.log('[CACHE-MONITOR] Chargement des données...');

    try {
        // Parallel load for better performance
        await Promise.all([
            checkCacheHealth(),
            loadCacheStats(),
            loadCacheMetrics()
        ]);
    } catch (error) {
        console.error('[CACHE-MONITOR] Erreur chargement données:', error);
        showNotification('Erreur lors du chargement des données', 'error');
    }
}

/**
 * Check cache health status
 */
async function checkCacheHealth() {
    try {
        const response = await fetch(`${API_BASE}/health`);
        const data = await response.json();

        const statusIndicator = document.getElementById('status-indicator');
        const statusText = document.getElementById('status-text');

        if (data.success && data.status === 'healthy') {
            statusIndicator.className = 'w-4 h-4 rounded-full bg-green-500 mr-3';
            statusText.textContent = 'Cache opérationnel';
        } else {
            statusIndicator.className = 'w-4 h-4 rounded-full bg-red-500 mr-3';
            statusText.textContent = data.error || 'Cache non disponible';
        }
    } catch (error) {
        console.error('[CACHE-MONITOR] Erreur health check:', error);
        const statusIndicator = document.getElementById('status-indicator');
        const statusText = document.getElementById('status-text');
        statusIndicator.className = 'w-4 h-4 rounded-full bg-red-500 mr-3';
        statusText.textContent = 'Erreur de connexion';
    }
}

/**
 * Load basic cache statistics
 */
async function loadCacheStats() {
    try {
        const response = await fetch(`${API_BASE}/stats`);
        const data = await response.json();

        if (!data.success) {
            throw new Error(data.error || 'Erreur inconnue');
        }

        const stats = data.data;

        // Update stats cards
        document.getElementById('total-entries').textContent = stats.total_entries || 0;
        document.getElementById('fresh-entries').textContent = stats.fresh_entries || 0;
        document.getElementById('stale-entries').textContent = stats.stale_entries || 0;

    } catch (error) {
        console.error('[CACHE-MONITOR] Erreur stats:', error);
    }
}

/**
 * Load detailed cache metrics and update charts
 */
async function loadCacheMetrics() {
    try {
        const response = await fetch(`${API_BASE}/metrics?days=${CHART_MAX_DAYS}`);
        const data = await response.json();

        if (!data.success) {
            throw new Error(data.error || 'Erreur inconnue');
        }

        const metrics = data.data;

        // Update summary stats
        updateSummaryStats(metrics.summary);

        // Update charts
        updateHitRateChart(metrics.daily_history);
        updateResponseTimeChart(metrics.daily_history);

        // Update source breakdown
        updateSourceBreakdown(metrics.summary);

    } catch (error) {
        console.error('[CACHE-MONITOR] Erreur métriques:', error);
    }
}

/**
 * Update summary statistics
 */
function updateSummaryStats(summary) {
    if (!summary || summary.length === 0) {
        return;
    }

    // Aggregate across all sources/types
    let totalHits = 0;
    let totalMisses = 0;
    let totalSize = 0;
    let avgResponseTime = 0;
    let count = 0;

    summary.forEach(stat => {
        totalHits += stat.total_hits || 0;
        totalMisses += stat.total_misses || 0;
        totalSize += stat.total_size_mb || 0;
        if (stat.avg_response_time_ms > 0) {
            avgResponseTime += stat.avg_response_time_ms;
            count++;
        }
    });

    const hitRate = totalHits + totalMisses > 0
        ? (totalHits / (totalHits + totalMisses) * 100).toFixed(2)
        : '0.00';

    avgResponseTime = count > 0 ? (avgResponseTime / count).toFixed(2) : '0.00';

    // Update UI
    document.getElementById('hit-rate').textContent = `${hitRate}%`;
    document.getElementById('total-hits').textContent = totalHits;
    document.getElementById('total-misses').textContent = totalMisses;
    document.getElementById('avg-response-time').textContent = avgResponseTime;
    document.getElementById('cache-size').textContent = totalSize.toFixed(2);
}

/**
 * Update hit rate chart
 */
function updateHitRateChart(dailyHistory) {
    const ctx = document.getElementById('hit-rate-chart');

    // Group by date and aggregate
    const dateMap = new Map();
    dailyHistory.forEach(entry => {
        if (!dateMap.has(entry.date)) {
            dateMap.set(entry.date, { hits: 0, misses: 0 });
        }
        const data = dateMap.get(entry.date);
        data.hits += entry.hits || 0;
        data.misses += entry.misses || 0;
    });

    // Sort by date
    const dates = Array.from(dateMap.keys()).sort();
    const hitRates = dates.map(date => {
        const data = dateMap.get(date);
        const total = data.hits + data.misses;
        return total > 0 ? (data.hits / total * 100).toFixed(2) : 0;
    });

    if (hitRateChart) {
        hitRateChart.destroy();
    }

    hitRateChart = new Chart(ctx, {
        type: 'line',
        data: {
            labels: dates,
            datasets: [{
                label: 'Taux de Hit (%)',
                data: hitRates,
                borderColor: 'rgb(34, 197, 94)',
                backgroundColor: 'rgba(34, 197, 94, 0.1)',
                tension: 0.4,
                fill: true
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: true,
            plugins: {
                legend: {
                    labels: { color: 'white' }
                }
            },
            scales: {
                y: {
                    beginAtZero: true,
                    max: 100,
                    ticks: { color: 'white' },
                    grid: { color: 'rgba(255, 255, 255, 0.1)' }
                },
                x: {
                    ticks: { color: 'white' },
                    grid: { color: 'rgba(255, 255, 255, 0.1)' }
                }
            }
        }
    });
}

/**
 * Update response time chart
 */
function updateResponseTimeChart(dailyHistory) {
    const ctx = document.getElementById('response-time-chart');

    // Group by date and aggregate
    const dateMap = new Map();
    dailyHistory.forEach(entry => {
        if (!dateMap.has(entry.date)) {
            dateMap.set(entry.date, { total: 0, count: 0 });
        }
        const data = dateMap.get(entry.date);
        if (entry.avg_response_time_ms > 0) {
            data.total += entry.avg_response_time_ms;
            data.count++;
        }
    });

    // Sort by date
    const dates = Array.from(dateMap.keys()).sort();
    const responseTimes = dates.map(date => {
        const data = dateMap.get(date);
        return data.count > 0 ? (data.total / data.count).toFixed(2) : 0;
    });

    if (responseTimeChart) {
        responseTimeChart.destroy();
    }

    responseTimeChart = new Chart(ctx, {
        type: 'line',
        data: {
            labels: dates,
            datasets: [{
                label: 'Temps de Réponse (ms)',
                data: responseTimes,
                borderColor: 'rgb(59, 130, 246)',
                backgroundColor: 'rgba(59, 130, 246, 0.1)',
                tension: 0.4,
                fill: true
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: true,
            plugins: {
                legend: {
                    labels: { color: 'white' }
                }
            },
            scales: {
                y: {
                    beginAtZero: true,
                    ticks: { color: 'white' },
                    grid: { color: 'rgba(255, 255, 255, 0.1)' }
                },
                x: {
                    ticks: { color: 'white' },
                    grid: { color: 'rgba(255, 255, 255, 0.1)' }
                }
            }
        }
    });
}

/**
 * Update source performance breakdown
 */
function updateSourceBreakdown(summary) {
    const container = document.getElementById('source-stats');

    if (!summary || summary.length === 0) {
        container.innerHTML = safeHTML`<p class="text-gray-400">Aucune donnée disponible</p>`;
        return;
    }

    let html = '';

    summary.forEach(stat => {
        const hitRate = stat.hit_rate_percent || 0;
        const hitRateColor = hitRate >= 80 ? 'text-green-500' : hitRate >= 60 ? 'text-yellow-500' : 'text-red-500';

        html += `
            <div class="bg-gray-700 rounded-lg p-4">
                <div class="flex items-center justify-between mb-3">
                    <div>
                        <h4 class="font-semibold">${stat.cache_source} - ${stat.cache_type}</h4>
                        <p class="text-sm text-gray-400">${stat.total_entries} entrées</p>
                    </div>
                    <div class="text-right">
                        <div class="text-2xl font-bold ${hitRateColor}">${hitRate.toFixed(1)}%</div>
                        <div class="text-xs text-gray-400">hit rate</div>
                    </div>
                </div>
                <div class="grid grid-cols-3 gap-4 text-sm">
                    <div>
                        <div class="text-gray-400">Hits</div>
                        <div class="font-semibold">${stat.total_hits || 0}</div>
                    </div>
                    <div>
                        <div class="text-gray-400">Misses</div>
                        <div class="font-semibold">${stat.total_misses || 0}</div>
                    </div>
                    <div>
                        <div class="text-gray-400">Réponse</div>
                        <div class="font-semibold">${(stat.avg_response_time_ms || 0).toFixed(1)}ms</div>
                    </div>
                </div>
            </div>
        `;
    });

    container.innerHTML = html;
}

/**
 * Invalidate cache by pattern
 */
async function invalidatePattern() {
    const pattern = document.getElementById('pattern-input').value.trim();

    if (!pattern) {
        showNotification('Veuillez entrer un pattern', 'error');
        return;
    }

    if (!confirm(`Êtes-vous sûr de vouloir invalider toutes les entrées correspondant à "${pattern}" ?`)) {
        return;
    }

    try {
        const response = await fetch(`${API_BASE}/invalidate/pattern`, {
            method: 'DELETE',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ pattern })
        });

        const data = await response.json();

        if (data.success) {
            showNotification(
                `${data.deleted_count} entrée(s) supprimée(s) pour le pattern "${pattern}"`,
                'success'
            );
            // Reload data
            loadAllData();
        } else {
            showNotification(data.error || 'Erreur lors de l\'invalidation', 'error');
        }
    } catch (error) {
        console.error('[CACHE-MONITOR] Erreur invalidation pattern:', error);
        showNotification('Erreur de connexion', 'error');
    }
}

/**
 * Invalidate cache by source
 */
async function invalidateSource() {
    const source = document.getElementById('source-select').value;

    if (!source) {
        showNotification('Veuillez sélectionner une source', 'error');
        return;
    }

    if (!confirm(`Êtes-vous sûr de vouloir invalider toutes les entrées de la source "${source}" ?`)) {
        return;
    }

    try {
        const response = await fetch(`${API_BASE}/invalidate/source/${source}`, {
            method: 'DELETE'
        });

        const data = await response.json();

        if (data.success) {
            showNotification(
                `${data.deleted_count} entrée(s) supprimée(s) pour la source "${source}"`,
                'success'
            );
            // Reload data
            loadAllData();
        } else {
            showNotification(data.error || 'Erreur lors de l\'invalidation', 'error');
        }
    } catch (error) {
        console.error('[CACHE-MONITOR] Erreur invalidation source:', error);
        showNotification('Erreur de connexion', 'error');
    }
}

/**
 * Invalidate cache by type
 */
async function invalidateType() {
    const type = document.getElementById('type-select').value;

    if (!type) {
        showNotification('Veuillez sélectionner un type', 'error');
        return;
    }

    if (!confirm(`Êtes-vous sûr de vouloir invalider toutes les entrées de type "${type}" ?`)) {
        return;
    }

    try {
        const response = await fetch(`${API_BASE}/invalidate/type/${type}`, {
            method: 'DELETE'
        });

        const data = await response.json();

        if (data.success) {
            showNotification(
                `${data.deleted_count} entrée(s) supprimée(s) pour le type "${type}"`,
                'success'
            );
            // Reload data
            loadAllData();
        } else {
            showNotification(data.error || 'Erreur lors de l\'invalidation', 'error');
        }
    } catch (error) {
        console.error('[CACHE-MONITOR] Erreur invalidation type:', error);
        showNotification('Erreur de connexion', 'error');
    }
}

/**
 * Cleanup old cache entries
 */
async function cleanupCache() {
    const days = parseInt(document.getElementById('cleanup-days').value);

    if (isNaN(days) || days < 1) {
        showNotification('Veuillez entrer un nombre de jours valide', 'error');
        return;
    }

    if (!confirm(`Êtes-vous sûr de vouloir supprimer toutes les entrées de plus de ${days} jours ?`)) {
        return;
    }

    try {
        const response = await fetch(`${API_BASE}/cleanup`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ days })
        });

        const data = await response.json();

        if (data.success) {
            showNotification(
                `${data.deleted_count} entrée(s) supprimée(s) (>${days} jours)`,
                'success'
            );
            // Reload data
            loadAllData();
        } else {
            showNotification(data.error || 'Erreur lors du nettoyage', 'error');
        }
    } catch (error) {
        console.error('[CACHE-MONITOR] Erreur cleanup:', error);
        showNotification('Erreur de connexion', 'error');
    }
}

/**
 * Show notification message
 */
function showNotification(message, type = 'info') {
    const resultDiv = document.getElementById('action-result');

    const colors = {
        success: 'bg-green-600',
        error: 'bg-red-600',
        warning: 'bg-yellow-600',
        info: 'bg-blue-600'
    };

    const icons = {
        success: 'fa-check-circle',
        error: 'fa-exclamation-circle',
        warning: 'fa-exclamation-triangle',
        info: 'fa-info-circle'
    };

    resultDiv.className = `mt-4 p-4 rounded-lg ${colors[type]}`;
    resultDiv.innerHTML = safeHTML`<i class="fas ${icons[type]} mr-2"></i>${message}`;
    resultDiv.classList.remove('hidden');

    // Auto-hide after 5 seconds
    setTimeout(() => {
        resultDiv.classList.add('hidden');
    }, 5000);
}
