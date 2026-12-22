# -*- coding: utf-8 -*-
"""
Monitoring Dashboard - Tableau de bord des performances FluxStrategiques
Phase 3 : Optimisation FluxStrategiques

Dashboard web interne pour visualiser les métriques de performance:
- Temps de réponse par API
- Taux de succès/échec
- Utilisation cache
- Santé des APIs
- Erreurs récentes

Usage:
    - Intégration dans l'application principale via blueprint
    - Ou exécution standalone: python dashboard.py
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any, Dict, List

from flask import Blueprint, render_template, jsonify, request, Response

from .api_metrics import get_metrics_collector

logger = logging.getLogger(__name__)

# Créer le blueprint
monitoring_bp = Blueprint(
    'monitoring',
    __name__,
    url_prefix='/monitoring',
    template_folder='templates',
    static_folder='static'
)


@monitoring_bp.route('/')
def dashboard() -> str:
    """Page principale du dashboard monitoring"""
    return render_template('monitoring/dashboard.html')


@monitoring_bp.route('/api/metrics')
def api_metrics() -> Response:
    """
    Endpoint API pour les métriques au format JSON.

    Query parameters:
        - format: 'full' (default) ou 'summary'
        - refresh: 'true' pour forcer le recalcul
    """
    collector = get_metrics_collector()
    force_refresh = request.args.get('refresh', 'false').lower() == 'true'
    format_type = request.args.get('format', 'full')

    metrics = collector.get_dashboard_metrics()

    if format_type == 'summary':
        summary = {
            'timestamp': metrics['timestamp'],
            'global': metrics['global'],
            'health': metrics['health'],
            'total_apis': len(metrics['by_api']),
            'recent_errors': collector.get_recent_errors(limit=5)
        }
        return jsonify(summary)

    return jsonify(metrics)


@monitoring_bp.route('/api/errors')
def api_errors() -> Response:
    """Retourne les erreurs récentes"""
    collector = get_metrics_collector()
    limit = request.args.get('limit', 20, type=int)
    errors = collector.get_recent_errors(limit=limit)
    return jsonify(errors)


@monitoring_bp.route('/api/health')
def api_health() -> Response:
    """Retourne le statut de santé des APIs"""
    collector = get_metrics_collector()
    metrics = collector.get_dashboard_metrics()

    health_status = {
        'timestamp': metrics['timestamp'],
        'apis': {}
    }

    for api_name, status in metrics['health'].items():
        api_metrics = metrics['by_api'].get(api_name, {})
        health_status['apis'][api_name] = {
            'status': status,
            'success_rate': api_metrics.get('success_rate', 0),
            'avg_response_time_ms': api_metrics.get('avg_response_time_ms', 0),
            'last_call': api_metrics.get('last_call_time')
        }

    # Calculer le statut global
    statuses = list(metrics['health'].values())
    if all(s == 'healthy' for s in statuses):
        global_status = 'healthy'
    elif any(s == 'unhealthy' for s in statuses):
        global_status = 'unhealthy'
    else:
        global_status = 'degraded'

    health_status['global'] = {
        'status': global_status,
        'healthy_count': sum(1 for s in statuses if s == 'healthy'),
        'degraded_count': sum(1 for s in statuses if s == 'degraded'),
        'unhealthy_count': sum(1 for s in statuses if s == 'unhealthy'),
        'total_apis': len(statuses)
    }

    return jsonify(health_status)


@monitoring_bp.route('/api/reset', methods=['POST'])
def api_reset() -> Response:
    """Réinitialise les métriques (nécessite authentification en production)"""
    # En production, ajouter une vérification d'authentification
    collector = get_metrics_collector()
    collector.reset()
    return jsonify({'status': 'success', 'message': 'Métriques réinitialisées'})


@monitoring_bp.route('/api/cache/stats')
def api_cache_stats() -> Response:
    """Retourne les statistiques du cache (si disponible)"""
    # Cette fonctionnalité nécessite l'accès au SmartCache
    # Pour l'instant, retourne des données simulées
    stats = {
        'timestamp': datetime.now().isoformat(),
        'cache_enabled': True,
        'estimated_savings': {
            'api_calls_saved': 0,
            'bandwidth_saved_mb': 0,
            'time_saved_seconds': 0
        }
    }
    return jsonify(stats)


# === TEMPLATES ===
# Les templates sont définis ici sous forme de chaînes pour faciliter le développement
# En production, déplacer ces templates dans des fichiers .html séparés

HTML_TEMPLATE = '''
<!DOCTYPE html>
<html lang="fr">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Monitoring FluxStrategiques</title>
    <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
    <script src="https://cdn.jsdelivr.net/npm/luxon@3.3.0"></script>
    <script src="https://cdn.jsdelivr.net/npm/chartjs-adapter-luxon@1.3.0"></script>
    <style>
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
        }

        body {
            background-color: #f5f7fa;
            color: #333;
            padding: 20px;
        }

        .container {
            max-width: 1400px;
            margin: 0 auto;
        }

        header {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 25px;
            border-radius: 12px;
            margin-bottom: 30px;
            box-shadow: 0 6px 20px rgba(0,0,0,0.1);
        }

        h1 {
            font-size: 2.2rem;
            margin-bottom: 10px;
        }

        .subtitle {
            font-size: 1.1rem;
            opacity: 0.9;
            margin-bottom: 20px;
        }

        .timestamp {
            background: rgba(255,255,255,0.2);
            display: inline-block;
            padding: 6px 12px;
            border-radius: 20px;
            font-size: 0.9rem;
        }

        .dashboard-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
            gap: 25px;
            margin-bottom: 30px;
        }

        .card {
            background: white;
            border-radius: 12px;
            padding: 25px;
            box-shadow: 0 4px 12px rgba(0,0,0,0.08);
            transition: transform 0.2s;
        }

        .card:hover {
            transform: translateY(-4px);
        }

        .card-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 20px;
            padding-bottom: 15px;
            border-bottom: 1px solid #eee;
        }

        .card-title {
            font-size: 1.4rem;
            font-weight: 600;
            color: #2d3748;
        }

        .card-value {
            font-size: 2.5rem;
            font-weight: 700;
            margin: 15px 0;
            text-align: center;
        }

        .card-value.good { color: #10b981; }
        .card-value.warning { color: #f59e0b; }
        .card-value.bad { color: #ef4444; }

        .card-details {
            color: #6b7280;
            font-size: 0.9rem;
            margin-top: 10px;
        }

        .status-badge {
            display: inline-block;
            padding: 6px 12px;
            border-radius: 20px;
            font-size: 0.85rem;
            font-weight: 600;
            text-transform: uppercase;
        }

        .status-healthy { background: #d1fae5; color: #065f46; }
        .status-degraded { background: #fef3c7; color: #92400e; }
        .status-unhealthy { background: #fee2e2; color: #991b1b; }

        .chart-container {
            height: 300px;
            margin-top: 20px;
        }

        .api-table {
            width: 100%;
            border-collapse: collapse;
            margin-top: 15px;
        }

        .api-table th, .api-table td {
            padding: 12px 15px;
            text-align: left;
            border-bottom: 1px solid #e5e7eb;
        }

        .api-table th {
            background-color: #f9fafb;
            font-weight: 600;
            color: #4b5563;
        }

        .api-table tr:hover {
            background-color: #f9fafb;
        }

        .controls {
            display: flex;
            gap: 15px;
            margin-bottom: 25px;
        }

        button {
            background: #667eea;
            color: white;
            border: none;
            padding: 12px 24px;
            border-radius: 8px;
            cursor: pointer;
            font-weight: 600;
            transition: background 0.2s;
        }

        button:hover {
            background: #5a67d8;
        }

        button.secondary {
            background: #9ca3af;
        }

        button.secondary:hover {
            background: #6b7280;
        }

        .refresh-indicator {
            display: none;
            color: #667eea;
            font-size: 0.9rem;
            margin-left: 15px;
        }

        .loading {
            text-align: center;
            padding: 40px;
            color: #6b7280;
        }

        footer {
            text-align: center;
            margin-top: 40px;
            color: #9ca3af;
            font-size: 0.9rem;
        }

        @media (max-width: 768px) {
            .dashboard-grid {
                grid-template-columns: 1fr;
            }

            .card {
                padding: 20px;
            }
        }
    </style>
</head>
<body>
    <div class="container">
        <header>
            <h1>🚀 Monitoring FluxStrategiques</h1>
            <div class="subtitle">Tableau de bord des performances et de la santé des APIs</div>
            <div class="timestamp" id="timestamp">Chargement...</div>
        </header>

        <div class="controls">
            <button onclick="refreshData()">🔄 Actualiser</button>
            <button onclick="toggleAutoRefresh()" id="autoRefreshBtn">▶️ Auto-refresh (30s)</button>
            <button class="secondary" onclick="showErrors()">📋 Voir erreurs</button>
            <span class="refresh-indicator" id="refreshIndicator">Actualisation...</span>
        </div>

        <div class="dashboard-grid">
            <!-- Carte 1: Santé globale -->
            <div class="card">
                <div class="card-header">
                    <div class="card-title">Santé Globale</div>
                    <span class="status-badge" id="globalStatus">Vérification...</span>
                </div>
                <div class="card-value" id="globalSuccessRate">0%</div>
                <div class="card-details">
                    <div>APIs saines: <span id="healthyCount">0</span></div>
                    <div>APIs dégradées: <span id="degradedCount">0</span></div>
                    <div>APIs non saines: <span id="unhealthyCount">0</span></div>
                </div>
            </div>

            <!-- Carte 2: Performance -->
            <div class="card">
                <div class="card-header">
                    <div class="card-title">Performance</div>
                    <div class="card-details">Temps de réponse moyen</div>
                </div>
                <div class="card-value" id="avgResponseTime">0 ms</div>
                <div class="card-details">
                    <div>Total appels: <span id="totalCalls">0</span></div>
                    <div>Cache hits: <span id="cacheHits">0</span> (<span id="cacheRate">0%</span>)</div>
                    <div>Erreurs: <span id="errorCount">0</span></div>
                </div>
            </div>

            <!-- Carte 3: APIs par Tier -->
            <div class="card">
                <div class="card-header">
                    <div class="card-title">APIs par Tier</div>
                </div>
                <div class="chart-container">
                    <canvas id="tierChart"></canvas>
                </div>
            </div>

            <!-- Carte 4: Top APIs lentes -->
            <div class="card">
                <div class="card-header">
                    <div class="card-title">APIs les plus lentes</div>
                </div>
                <div id="slowApis">Chargement...</div>
            </div>
        </div>

        <!-- Tableau détaillé des APIs -->
        <div class="card">
            <div class="card-header">
                <div class="card-title">Détail par API</div>
            </div>
            <table class="api-table" id="apiTable">
                <thead>
                    <tr>
                        <th>API</th>
                        <th>Tier</th>
                        <th>Statut</th>
                        <th>Temps moyen</th>
                        <th>Taux succès</th>
                        <th>Cache hits</th>
                        <th>Appels</th>
                        <th>Dernier appel</th>
                    </tr>
                </thead>
                <tbody id="apiTableBody">
                    <tr><td colspan="8" class="loading">Chargement des données...</td></tr>
                </tbody>
            </table>
        </div>

        <footer>
            <p>FluxStrategiques Monitoring Dashboard • Phase 3 d'optimisation • Actualisé automatiquement toutes les 30 secondes</p>
        </footer>
    </div>

    <script>
        // Variables globales
        let autoRefreshInterval = null;
        let autoRefreshEnabled = false;
        const REFRESH_INTERVAL = 30000; // 30 secondes

        // Éléments DOM
        const timestampEl = document.getElementById('timestamp');
        const globalStatusEl = document.getElementById('globalStatus');
        const globalSuccessRateEl = document.getElementById('globalSuccessRate');
        const healthyCountEl = document.getElementById('healthyCount');
        const degradedCountEl = document.getElementById('degradedCount');
        const unhealthyCountEl = document.getElementById('unhealthyCount');
        const avgResponseTimeEl = document.getElementById('avgResponseTime');
        const totalCallsEl = document.getElementById('totalCalls');
        const cacheHitsEl = document.getElementById('cacheHits');
        const cacheRateEl = document.getElementById('cacheRate');
        const errorCountEl = document.getElementById('errorCount');
        const slowApisEl = document.getElementById('slowApis');
        const apiTableBody = document.getElementById('apiTableBody');
        const refreshIndicator = document.getElementById('refreshIndicator');

        // Charts
        let tierChart = null;

        // Fonctions utilitaires
        function formatTime(ms) {
            if (ms < 1000) return `${Math.round(ms)} ms`;
            return `${(ms / 1000).toFixed(2)} s`;
        }

        function formatDateTime(timestamp) {
            if (!timestamp) return 'Jamais';
            const dt = luxon.DateTime.fromISO(timestamp);
            return dt.toLocaleString(luxon.DateTime.DATETIME_SHORT);
        }

        function getStatusClass(status) {
            switch(status) {
                case 'healthy': return 'status-healthy';
                case 'degraded': return 'status-degraded';
                case 'unhealthy': return 'status-unhealthy';
                default: return '';
            }
        }

        // Charger les données
        async function loadData() {
            showRefreshIndicator();

            try {
                const response = await fetch('/monitoring/api/metrics?format=full');
                if (!response.ok) throw new Error(`HTTP ${response.status}`);

                const data = await response.json();
                updateDashboard(data);
            } catch (error) {
                console.error('Erreur chargement données:', error);
                alert('Erreur lors du chargement des données. Vérifiez la console.');
            } finally {
                hideRefreshIndicator();
            }
        }

        // Mettre à jour le dashboard
        function updateDashboard(data) {
            // Timestamp
            timestampEl.textContent = formatDateTime(data.timestamp);

            // Santé globale
            const healthResponse = data.health || {};
            const statuses = Object.values(healthResponse);
            const healthyCount = statuses.filter(s => s === 'healthy').length;
            const degradedCount = statuses.filter(s => s === 'degraded').length;
            const unhealthyCount = statuses.filter(s => s === 'unhealthy').length;

            let globalStatus = 'healthy';
            if (unhealthyCount > 0) globalStatus = 'unhealthy';
            else if (degradedCount > 0) globalStatus = 'degraded';

            globalStatusEl.textContent = globalStatus.toUpperCase();
            globalStatusEl.className = `status-badge ${getStatusClass(globalStatus)}`;

            globalSuccessRateEl.textContent = `${(data.global.success_rate * 100).toFixed(1)}%`;
            globalSuccessRateEl.className = `card-value ${globalStatus}`;

            healthyCountEl.textContent = healthyCount;
            degradedCountEl.textContent = degradedCount;
            unhealthyCountEl.textContent = unhealthyCount;

            // Performance globale
            avgResponseTimeEl.textContent = formatTime(data.global.avg_response_time_ms);
            totalCallsEl.textContent = data.global.total_calls.toLocaleString();
            cacheHitsEl.textContent = data.global.total_cache_hits.toLocaleString();
            cacheRateEl.textContent = `${(data.global.cache_hit_rate * 100).toFixed(1)}%`;
            errorCountEl.textContent = data.global.total_errors.toLocaleString();

            // APIs lentes
            updateSlowApis(data.by_api);

            // Tableau détaillé
            updateApiTable(data.by_api, healthResponse);

            // Chart par tier
            updateTierChart(data.by_tier);
        }

        function updateSlowApis(byApi) {
            const slowApis = Object.entries(byApi)
                .sort((a, b) => b[1].avg_response_time_ms - a[1].avg_response_time_ms)
                .slice(0, 5);

            if (slowApis.length === 0) {
                slowApisEl.innerHTML = '<div class="card-details">Aucune donnée</div>';
                return;
            }

            let html = '';
            slowApis.forEach(([apiName, metrics]) => {
                html += `
                    <div style="margin-bottom: 10px; padding: 10px; background: #f9fafb; border-radius: 6px;">
                        <div style="font-weight: 600; color: #4b5563;">${apiName}</div>
                        <div style="display: flex; justify-content: space-between; margin-top: 5px;">
                            <span style="color: #6b7280;">${formatTime(metrics.avg_response_time_ms)}</span>
                            <span style="color: ${metrics.success_rate >= 0.95 ? '#10b981' : '#f59e0b'}">
                                ${(metrics.success_rate * 100).toFixed(1)}%
                            </span>
                        </div>
                    </div>
                `;
            });

            slowApisEl.innerHTML = html;
        }

        function updateApiTable(byApi, health) {
            if (Object.keys(byApi).length === 0) {
                apiTableBody.innerHTML = '<tr><td colspan="8" class="loading">Aucune donnée disponible</td></tr>';
                return;
            }

            let html = '';
            Object.entries(byApi).forEach(([apiName, metrics]) => {
                const status = health[apiName] || 'unknown';
                const tier = metrics.tier || 2;

                html += `
                    <tr>
                        <td><strong>${apiName}</strong></td>
                        <td>Tier ${tier}</td>
                        <td><span class="status-badge ${getStatusClass(status)}">${status.toUpperCase()}</span></td>
                        <td>${formatTime(metrics.avg_response_time_ms)}</td>
                        <td>${(metrics.success_rate * 100).toFixed(1)}%</td>
                        <td>${(metrics.cache_hit_rate * 100).toFixed(1)}%</td>
                        <td>${metrics.total_calls.toLocaleString()}</td>
                        <td>${formatDateTime(metrics.last_call_time)}</td>
                    </tr>
                `;
            });

            apiTableBody.innerHTML = html;
        }

        function updateTierChart(byTier) {
            const ctx = document.getElementById('tierChart').getContext('2d');

            // Détruire le chart existant
            if (tierChart) {
                tierChart.destroy();
            }

            const labels = ['Tier 1 (Temps réel)', 'Tier 2 (Économique)', 'Tier 3 (Structurel)'];
            const data = [
                byTier['1']?.avg_response_time_ms || 0,
                byTier['2']?.avg_response_time_ms || 0,
                byTier['3']?.avg_response_time_ms || 0
            ];

            tierChart = new Chart(ctx, {
                type: 'bar',
                data: {
                    labels: labels,
                    datasets: [{
                        label: 'Temps de réponse (ms)',
                        data: data,
                        backgroundColor: [
                            'rgba(102, 126, 234, 0.7)',
                            'rgba(118, 75, 162, 0.7)',
                            'rgba(159, 122, 234, 0.7)'
                        ],
                        borderColor: [
                            'rgb(102, 126, 234)',
                            'rgb(118, 75, 162)',
                            'rgb(159, 122, 234)'
                        ],
                        borderWidth: 1
                    }]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: {
                        legend: {
                            display: false
                        },
                        tooltip: {
                            callbacks: {
                                label: function(context) {
                                    return `Temps moyen: ${formatTime(context.raw)}`;
                                }
                            }
                        }
                    },
                    scales: {
                        y: {
                            beginAtZero: true,
                            title: {
                                display: true,
                                text: 'Millisecondes'
                            }
                        }
                    }
                }
            });
        }

        // Contrôles
        function refreshData() {
            loadData();
        }

        function toggleAutoRefresh() {
            const btn = document.getElementById('autoRefreshBtn');

            if (autoRefreshEnabled) {
                clearInterval(autoRefreshInterval);
                autoRefreshEnabled = false;
                btn.textContent = '▶️ Auto-refresh (30s)';
                btn.style.background = '#667eea';
            } else {
                autoRefreshInterval = setInterval(loadData, REFRESH_INTERVAL);
                autoRefreshEnabled = true;
                btn.textContent = '⏸️ Auto-refresh actif';
                btn.style.background = '#10b981';
                loadData(); // Charger immédiatement
            }
        }

        function showErrors() {
            fetch('/monitoring/api/errors?limit=20')
                .then(r => r.json())
                .then(errors => {
                    if (errors.length === 0) {
                        alert('Aucune erreur récente.');
                        return;
                    }

                    let message = 'Erreurs récentes:\\n\\n';
                    errors.forEach(err => {
                        message += `• ${err.api_name}: ${err.error}\\n`;
                        message += `  à ${err.timestamp}\\n\\n`;
                    });

                    alert(message);
                })
                .catch(err => {
                    alert('Erreur lors de la récupération des erreurs.');
                });
        }

        function showRefreshIndicator() {
            refreshIndicator.style.display = 'inline';
        }

        function hideRefreshIndicator() {
            refreshIndicator.style.display = 'none';
        }

        // Initialisation
        document.addEventListener('DOMContentLoaded', function() {
            loadData();
            // Démarrer l'auto-refresh après 5 secondes
            setTimeout(toggleAutoRefresh, 5000);
        });
    </script>
</body>
</html>
'''

# Pour exécution standalone
if __name__ == "__main__":
    from flask import Flask
    import os
    import sys

    # Ajouter le chemin parent pour les imports
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', '..'))

    app = Flask(__name__)
    app.register_blueprint(monitoring_bp)

    @app.route('/')
    def redirect_to_monitoring():
        from flask import redirect
        return redirect('/monitoring/')

    print("🚀 Dashboard monitoring démarré sur http://localhost:5001")
    print("📊 Accédez à http://localhost:5001/monitoring")
    app.run(port=5001, debug=True)