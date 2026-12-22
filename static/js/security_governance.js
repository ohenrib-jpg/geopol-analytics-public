
// ============================================================================
// SÉCURITÉ : ÉCHAPPEMENT HTML
// ============================================================================

/**
 * Échappe les caractères spéciaux HTML pour prévenir les injections XSS
 * @param {string} text - Texte à échapper
 * @returns {string} Texte échappé
 */
function escapeHtml(text) {
    if (typeof text !== 'string') return text;
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

/**
 * Fonction sécurisée pour générer du HTML avec échappement automatique des variables
 * @param {TemplateStringsArray} strings - Parties statiques du template
 * @param {...any} values - Valeurs dynamiques à échapper
 * @returns {string} HTML sécurisé
 */
function safeHTML(strings, ...values) {
    return strings.reduce((result, str, i) => {
        const value = values[i] !== undefined ? escapeHtml(String(values[i])) : '';
        return result + str + value;
    }, '');
}

/**
 * Module Sécurité & Gouvernance - JavaScript
 * Gestion avancée des données de sécurité
 */

class SecurityGovernanceDashboard {
    constructor() {
        this.baseURL = '/security-governance';
        this.cache = new Map();
        this.cacheDuration = 300000; // 5 minutes
        this.initialized = false;
    }

    async init() {
        if (this.initialized) return;
        
        console.log('🛡️ Initialisation module Sécurité & Gouvernance');
        
        // Charger les données initiales
        await this.loadAllData();
        
        // Configurer les événements
        this.setupEventListeners();
        
        // Initialiser les graphiques
        this.initCharts();
        
        this.initialized = true;
    }

    async loadAllData() {
        try {
            const endpoints = [
                { key: 'sanctions', url: `${this.baseURL}/api/sanctions` },
                { key: 'corruption', url: `${this.baseURL}/api/corruption` },
                { key: 'threats', url: `${this.baseURL}/api/threats` },
                { key: 'ocha_summary', url: `${this.baseURL}/api/ocha/summary` },
                { key: 'acled_summary', url: `${this.baseURL}/api/acled/summary?days=7` },
                { key: 'incidents_summary', url: `${this.baseURL}/api/incidents/security-summary` }
            ];

            const promises = endpoints.map(async ({ key, url }) => {
                const data = await this.fetchWithCache(url, key);
                return { key, data };
            });

            const results = await Promise.allSettled(promises);
            
            results.forEach(result => {
                if (result.status === 'fulfilled') {
                    this.handleData(result.value.key, result.value.data);
                } else {
                    console.error(`❌ Erreur chargement ${result.reason.key}:`, result.reason);
                }
            });

            // Mettre à jour l'interface
            this.updateUI();

        } catch (error) {
            console.error('❌ Erreur chargement données:', error);
            this.showNotification('Erreur de chargement des données', 'error');
        }
    }

    async fetchWithCache(url, key) {
        const now = Date.now();
        const cached = this.cache.get(key);
        
        if (cached && (now - cached.timestamp < this.cacheDuration)) {
            console.log(`📦 Utilisation cache: ${key}`);
            return cached.data;
        }

        try {
            console.log(`🌐 Chargement: ${key}`);
            const response = await fetch(url);
            
            if (!response.ok) {
                throw new Error(`HTTP ${response.status}: ${response.statusText}`);
            }

            const data = await response.json();
            
            // Mettre en cache
            this.cache.set(key, {
                data,
                timestamp: now
            });

            return data;
        } catch (error) {
            console.error(`❌ Erreur fetch ${key}:`, error);
            
            // Retourner les données en cache même si expirées
            if (cached) {
                console.log(`⚠️ Utilisation données expirées: ${key}`);
                return cached.data;
            }
            
            throw error;
        }
    }

    handleData(key, data) {
        switch (key) {
            case 'sanctions':
                this.processSanctions(data);
                break;
            case 'corruption':
                this.processCorruption(data);
                break;
            case 'threats':
                this.processThreats(data);
                break;
            case 'ocha_summary':
                this.processOCHA(data);
                break;
            case 'acled_summary':
                this.processACLED(data);
                break;
            case 'incidents_summary':
                this.processIncidents(data);
                break;
        }
    }

    processSanctions(data) {
        if (!data.success) return;

        const stats = {
            total: data.data?.length || 0,
            bySource: (() => {
                const counts = { ofac: 0, eu: 0, france: 0, onu: 0 };
                data.data?.forEach(entry => {
                    const source = entry.source || '';
                    // Sources normalisées par le backend: "OFAC", "UE", "France", "ONU"
                    if (source === 'France') {
                        counts.france++;
                    } else if (source === 'UE') {
                        counts.eu++;
                    } else if (source === 'OFAC') {
                        counts.ofac++;
                    } else if (source === 'ONU') {
                        counts.onu++;
                    }
                });
                return counts;
            })(),
            sourcesActive: data.sources_status ? data.sources_status.filter(s => s.status === 'success').length : 0,
            sourcesTotal: data.sources_status ? data.sources_status.length : 0,
            countries: [...new Set(data.data?.map(s => s.pays_cible).filter(Boolean))].slice(0, 10),
            // Sévérité publiée par la source ; sans elle, « inconnue » (lot 8 : plus de « Élevée » par défaut)
            severity: {
                high: data.data?.filter(s => s.severite === 'Élevée').length || 0,
                medium: data.data?.filter(s => s.severite === 'Moyenne').length || 0,
                low: data.data?.filter(s => s.severite === 'Faible').length || 0,
                unknown: data.data?.filter(s => !s.severite).length || 0
            }
        };

        window.sanctionsData = stats;
        console.log('Sanctions stats:', stats);
        console.log('Sanctions data sample:', data.data?.slice(0, 5).map(d => ({ source: d.source, pays_cible: d.pays_cible })));
    }

    processCorruption(data) {
        if (!data.success || !data.data) return;

        // Filtrer uniquement les "Indice Perception" avec score numérique
        // (exclure "Affaire Majeure" et "Blanchiment Argent" dont le score est textuel)
        const indices = data.data.filter(d =>
            d.type_corruption === 'Indice Perception' ||
            (d.score_corruption !== undefined && !isNaN(parseFloat(d.score_corruption)))
        );

        const scores = indices
            .map(d => parseFloat(d.score_corruption))
            .filter(s => !isNaN(s));

        const stats = {
            totalCountries: indices.length,
            averageScore: scores.length > 0 ?
                Math.round(scores.reduce((a, b) => a + b, 0) / scores.length) : 0,
            bestScore: scores.length > 0 ? Math.max(...scores) : 0,
            worstScore: scores.length > 0 ? Math.min(...scores) : 0,
            distribution: {
                excellent: scores.filter(s => s >= 80).length,
                good: scores.filter(s => s >= 60 && s < 80).length,
                moderate: scores.filter(s => s >= 40 && s < 60).length,
                poor: scores.filter(s => s >= 20 && s < 40).length,
                veryPoor: scores.filter(s => s < 20).length
            }
        };

        window.corruptionData = stats;
    }

    processThreats(data) {
        if (!data.success || !data.data) return;
        
        const stats = {
            total: data.data.length,
            byType: {
                apt: data.data.filter(t => t.type === 'APT').length,
                vulnerability: data.data.filter(t => t.type === 'Vulnerabilité').length,
                malware: data.data.filter(t => t.type?.includes('malware')).length,
                ransomware: data.data.filter(t => t.type?.includes('ransomware')).length
            },
            bySeverity: {
                critical: data.data.filter(t => t.severite === 'High' || t.severite === 'Critique').length,
                high: data.data.filter(t => t.severite === 'Élevée').length,
                medium: data.data.filter(t => t.severite === 'Moyenne').length,
                low: data.data.filter(t => t.severite === 'Faible').length,
                unknown: data.data.filter(t => !t.severite).length
            },
            recent: data.data
                .sort((a, b) => new Date(b.derniere_activite) - new Date(a.derniere_activite))
                .slice(0, 5)
        };

        window.threatsData = stats;
    }

    processOCHA(data) {
        if (!data.success) return;
        
        window.ochaData = data;
    }

    processACLED(data) {
        if (!data.success) return;
        window.acledData = data;
        // Mettre à jour le compteur du dashboard principal immédiatement
        const el = document.getElementById('dashboard-acled-events');
        if (el) el.textContent = data.total_events || 0;
    }

    processIncidents(data) {
        if (!data.success) return;
        
        window.incidentsData = data;
    }

    updateUI() {
        // Mettre à jour les compteurs
        this.updateCounters();
        
        // Mettre à jour les graphiques
        this.updateCharts();
        
        // Mettre à jour les listes
        this.updateLists();
    }

    updateCounters() {
        // Sanctions
        if (window.sanctionsData) {
            document.querySelectorAll('.sanctions-total').forEach(el => {
                el.textContent = window.sanctionsData.total;
            });
        }

        // Corruption
        if (window.corruptionData) {
            document.querySelectorAll('.corruption-avg').forEach(el => {
                el.textContent = window.corruptionData.averageScore;
            });
            document.querySelectorAll('.corruption-countries').forEach(el => {
                el.textContent = window.corruptionData.totalCountries;
            });
        }

        // Threats
        if (window.threatsData) {
            document.querySelectorAll('.threats-total').forEach(el => {
                el.textContent = window.threatsData.total;
            });
        }
    }

    initCharts() {
        // Initialiser les graphiques Chart.js
        this.sanctionsChart = this.createDonutChart('sanctionsChart', ['OFAC', 'UE', 'France'], [0, 0, 0]);
        this.corruptionChart = this.createBarChart('corruptionChart', ['Excellent', 'Bon', 'Modéré', 'Mauvais', 'Très mauvais'], [0, 0, 0, 0, 0]);
        this.threatsChart = this.createPieChart('threatsChart', ['APT', 'Vulnérabilités', 'Malware', 'Ransomware'], [0, 0, 0, 0]);
    }

    updateCharts() {
        // Mettre à jour le graphique des sanctions
        if (window.sanctionsData && this.sanctionsChart) {
            const data = [
                window.sanctionsData.bySource.ofac,
                window.sanctionsData.bySource.eu,
                window.sanctionsData.bySource.france
            ];
            this.updateChartData(this.sanctionsChart, data);
        }
        
        // Mettre à jour le graphique de corruption
        if (window.corruptionData && this.corruptionChart) {
            const data = [
                window.corruptionData.distribution.excellent,
                window.corruptionData.distribution.good,
                window.corruptionData.distribution.moderate,
                window.corruptionData.distribution.poor,
                window.corruptionData.distribution.veryPoor
            ];
            this.updateChartData(this.corruptionChart, data);
        }
        
        // Mettre à jour le graphique des menaces
        if (window.threatsData && this.threatsChart) {
            const data = [
                window.threatsData.byType.apt,
                window.threatsData.byType.vulnerability,
                window.threatsData.byType.malware,
                window.threatsData.byType.ransomware
            ];
            this.updateChartData(this.threatsChart, data);
        }
    }

    createDonutChart(canvasId, labels, data) {
        const ctx = document.getElementById(canvasId)?.getContext('2d');
        if (!ctx) return null;
        
        return new Chart(ctx, {
            type: 'doughnut',
            data: {
                labels: labels,
                datasets: [{
                    data: data,
                    backgroundColor: [
                        '#ef4444', // Red
                        '#3b82f6', // Blue
                        '#8b5cf6'  // Purple
                    ],
                    borderWidth: 1
                }]
            },
            options: {
                responsive: true,
                plugins: {
                    legend: {
                        position: 'bottom'
                    }
                }
            }
        });
    }

    createBarChart(canvasId, labels, data) {
        const ctx = document.getElementById(canvasId)?.getContext('2d');
        if (!ctx) return null;
        
        return new Chart(ctx, {
            type: 'bar',
            data: {
                labels: labels,
                datasets: [{
                    label: 'Nombre de pays',
                    data: data,
                    backgroundColor: [
                        '#10b981', // Green
                        '#34d399', // Light Green
                        '#fbbf24', // Yellow
                        '#f97316', // Orange
                        '#ef4444'  // Red
                    ]
                }]
            },
            options: {
                responsive: true,
                scales: {
                    y: {
                        beginAtZero: true
                    }
                }
            }
        });
    }

    createPieChart(canvasId, labels, data) {
        const ctx = document.getElementById(canvasId)?.getContext('2d');
        if (!ctx) return null;
        
        return new Chart(ctx, {
            type: 'pie',
            data: {
                labels: labels,
                datasets: [{
                    data: data,
                    backgroundColor: [
                        '#8b5cf6', // Purple
                        '#f59e0b', // Amber
                        '#ef4444', // Red
                        '#3b82f6'  // Blue
                    ]
                }]
            },
            options: {
                responsive: true,
                plugins: {
                    legend: {
                        position: 'right'
                    }
                }
            }
        });
    }

    updateChartData(chart, newData) {
        if (chart && chart.data) {
            chart.data.datasets[0].data = newData;
            chart.update();
        }
    }

    updateLists() {
        // Mettre à jour la liste des sanctions
        this.updateSanctionsList();
        
        // Mettre à jour la liste des menaces
        this.updateThreatsList();
    }

    updateSanctionsList() {
        const container = document.getElementById('sanctions-dynamic-list');
        if (!container || !window.sanctionsData?.countries) return;

        container.innerHTML = window.sanctionsData.countries.map(country => safeHTML`
            <div class="bg-red-50 border border-red-200 rounded-lg px-3 py-2">
                <div class="font-medium text-red-800">${country}</div>
            </div>
        `).join('');
    }

    updateThreatsList() {
        const container = document.getElementById('threats-dynamic-list');
        if (!container || !window.threatsData?.recent) return;

        container.innerHTML = window.threatsData.recent.map(threat => {
            const severityClass = threat.severite === 'High' ? 'bg-red-100 text-red-800' : 'bg-yellow-100 text-yellow-800';
            const safeName = escapeHtml(threat.menace || 'Menace non nommée');
            const safeSeverite = escapeHtml(threat.severite || 'Non classé');
            const safeType = escapeHtml(threat.type || 'Type inconnu');
            return `
            <div class="border border-gray-200 rounded-lg p-3">
                <div class="flex justify-between items-center">
                    <div class="font-medium">${safeName}</div>
                    <span class="text-xs px-2 py-1 rounded-full ${severityClass}">
                        ${safeSeverite}
                    </span>
                </div>
                <div class="text-sm text-gray-600 mt-1">${safeType}</div>
            </div>
            `;
        }).join('');
    }

    setupEventListeners() {
        // Rafraîchir les données
        document.addEventListener('click', (e) => {
            if (e.target.matches('[data-action="refresh"]')) {
                this.refreshData();
            }
            
            if (e.target.matches('[data-action="export"]')) {
                this.exportData();
            }
            
            if (e.target.matches('[data-action="notify"]')) {
                this.setupNotifications();
            }
        });
        
        // Recherche
        const searchInput = document.querySelector('#search-input');
        if (searchInput) {
            searchInput.addEventListener('input', (e) => {
                this.searchData(e.target.value);
            });
        }
    }

    async refreshData() {
        this.showNotification('Actualisation des données en cours...', 'info');
        
        // Vider le cache
        this.cache.clear();
        
        // Recharger les données
        await this.loadAllData();
        
        this.showNotification('Données actualisées avec succès', 'success');
    }

    exportData() {
        const exportData = {
            sanctions: window.sanctionsData,
            corruption: window.corruptionData,
            threats: window.threatsData,
            ocha: window.ochaData,
            acled: window.acledData,
            incidents: window.incidentsData,
            timestamp: new Date().toISOString()
        };
        
        const blob = new Blob([JSON.stringify(exportData, null, 2)], { type: 'application/json' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `geopol-security-${new Date().toISOString().split('T')[0]}.json`;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        URL.revokeObjectURL(url);
        
        this.showNotification('Données exportées avec succès', 'success');
    }

    searchData(query) {
        if (!query.trim()) {
            // Réinitialiser l'affichage
            this.updateLists();
            return;
        }
        
        const normalizedQuery = query.toLowerCase();
        
        // Filtrer les sanctions
        if (window.sanctionsData?.countries) {
            const filtered = window.sanctionsData.countries.filter(country =>
                country.toLowerCase().includes(normalizedQuery)
            );

            const container = document.getElementById('sanctions-dynamic-list');
            if (container) {
                container.innerHTML = filtered.map(country => safeHTML`
                    <div class="bg-red-50 border border-red-200 rounded-lg px-3 py-2">
                        <div class="font-medium text-red-800">${country}</div>
                    </div>
                `).join('');
            }
        }
    }

    setupNotifications() {
        if (!('Notification' in window)) {
            this.showNotification('Les notifications ne sont pas supportées par votre navigateur', 'error');
            return;
        }
        
        if (Notification.permission === 'granted') {
            this.scheduleNotifications();
        } else if (Notification.permission !== 'denied') {
            Notification.requestPermission().then(permission => {
                if (permission === 'granted') {
                    this.scheduleNotifications();
                }
            });
        }
    }

    scheduleNotifications() {
        // Planifier des notifications périodiques
        setInterval(() => {
            if (window.threatsData?.total > 10) {
                this.sendNotification('Menaces critiques', `${window.threatsData.total} menaces actives détectées`);
            }
        }, 3600000); // Toutes les heures
    }

    sendNotification(title, body) {
        new Notification(title, {
            body: body,
            icon: '/static/img/security-icon.png'
        });
    }

    showNotification(message, type = 'info') {
        const colors = {
            info: 'bg-blue-100 text-blue-800',
            success: 'bg-green-100 text-green-800',
            warning: 'bg-yellow-100 text-yellow-800',
            error: 'bg-red-100 text-red-800'
        };

        const notification = document.createElement('div');
        const iconName = type === 'success' ? 'check-circle' : type === 'error' ? 'exclamation-circle' : 'info-circle';
        notification.className = `fixed top-4 right-4 ${colors[type]} px-6 py-3 rounded-lg shadow-lg z-50 transition-opacity duration-300`;
        notification.innerHTML = `
            <div class="flex items-center">
                <i class="fas fa-${iconName} mr-2"></i>
                <span>${escapeHtml(message)}</span>
            </div>
        `;

        document.body.appendChild(notification);

        setTimeout(() => {
            notification.style.opacity = '0';
            setTimeout(() => {
                document.body.removeChild(notification);
            }, 300);
        }, 3000);
    }

    clearCache() {
        console.log('🧹 Nettoyage du cache');
        this.cache.clear();
    }
}

// Fonctions globales pour les boutons HTML
function showAPTThreats() {
    console.log('Fonction showAPTThreats appelée');
    // À implémenter : afficher les menaces APT spécifiques
    alert('Fonction showAPTThreats - À implémenter');
}

function showOCHAMap() {
    console.log('Fonction showOCHAMap appelée');
    // À implémenter : afficher la carte OCHA/HDX
    alert('Fonction showOCHAMap - À implémenter');
}

function refreshAllData() {
    console.log('🔄 Actualisation de toutes les données');
    if (window.securityDashboard) {
        window.securityDashboard.clearCache();
        window.securityDashboard.loadAllData();
        window.securityDashboard.showNotification('Données actualisées', 'success');
    } else {
        console.error('Dashboard non initialisé');
        alert('Le dashboard n\'est pas encore initialisé. Veuillez attendre le chargement.');
    }
}

// Initialiser le dashboard
document.addEventListener('DOMContentLoaded', () => {
    window.securityDashboard = new SecurityGovernanceDashboard();
    window.securityDashboard.init();
});