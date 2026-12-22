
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
 * FFT Activity Monitor - Comptage Spectral Temps Reel
 *
 * Ce module gere l'affichage et le controle du monitoring FFT.
 * Il affiche les comptages de signaux par frequence, sans ecoute.
 *
 * Version: 1.0.0
 */

class FFTActivityMonitor {
    constructor(config = {}) {
        this.apiBaseUrl = config.apiBaseUrl || '/api/sdr/dashboard';
        this.refreshInterval = config.refreshInterval || 60000;
        this.autoRefreshTimer = null;
        this.activityTrendChart = null;
        this.isMonitoring = false;
    }

    /**
     * Initialise le module FFT Activity
     */
    async init() {
        console.log('[FFT Activity] Initialisation...');

        // Charger les donnees initiales
        await this.loadCurrentActivity();
        await this.loadNetworkHealth();
        await this.loadMonitoringStatus();

        // Peupler le selecteur de frequences
        this.populateFrequencySelector();

        // Demarrer le rafraichissement automatique
        this.startAutoRefresh();

        console.log('[FFT Activity] Initialisation terminee');
    }

    /**
     * Charge l'activite spectrale actuelle
     */
    async loadCurrentActivity() {
        try {
            const response = await fetch(`${this.apiBaseUrl}/activity/current`);
            const data = await response.json();

            if (data.success) {
                this.updateActivityTables(data.frequencies);
            } else {
                console.error('[FFT Activity] Erreur:', data.error);
            }
        } catch (error) {
            console.error('[FFT Activity] Erreur chargement activite:', error);
        }
    }

    /**
     * Met a jour les tableaux d'activite par categorie
     */
    updateActivityTables(frequencies) {
        const military = frequencies.filter(f => f.category === 'military');
        const broadcast = frequencies.filter(f => f.category === 'broadcast');
        const emergency = frequencies.filter(f =>
            f.category === 'emergency' || f.category === 'maritime'
        );

        this.renderFrequencyTable('militaryFreqTable', military);
        this.renderFrequencyTable('broadcastFreqTable', broadcast);
        this.renderFrequencyTable('emergencyFreqTable', emergency);
    }

    /**
     * Affiche un tableau de frequences
     */
    renderFrequencyTable(tableId, frequencies) {
        const tbody = document.querySelector(`#${tableId} tbody`);
        if (!tbody) return;

        if (frequencies.length === 0) {
            tbody.innerHTML = safeHTML`<tr><td colspan="5" class="text-center">Aucune donnee</td></tr>`;
            return;
        }

        tbody.innerHTML = frequencies.map(freq => {
            const levelBadge = this.getActivityLevelBadge(freq.activity_level);
            const trendIcon = this.getTrendIcon(freq.trend);
            const signalBar = this.getSignalBar(freq.signal_count);

            return `
                <tr>
                    <td><strong>${freq.frequency_khz}</strong> kHz</td>
                    <td><code>${freq.frequency_id}</code></td>
                    <td>${signalBar} <span class="ms-1">${freq.signal_count}</span></td>
                    <td>${levelBadge}</td>
                    <td>${trendIcon}</td>
                </tr>
            `;
        }).join('');
    }

    /**
     * Retourne un badge colore pour le niveau d'activite
     */
    getActivityLevelBadge(level) {
        const badges = {
            'low': '<span class="badge bg-success">Faible</span>',
            'normal': '<span class="badge bg-info">Normal</span>',
            'high': '<span class="badge bg-warning">Eleve</span>',
            'extreme': '<span class="badge bg-danger">Extreme</span>',
            'unknown': '<span class="badge bg-secondary">?</span>'
        };
        return badges[level] || badges['unknown'];
    }

    /**
     * Retourne une icone de tendance
     */
    getTrendIcon(trend) {
        const icons = {
            'up': '<i class="fas fa-arrow-up text-danger"></i>',
            'down': '<i class="fas fa-arrow-down text-success"></i>',
            'stable': '<i class="fas fa-minus text-muted"></i>'
        };
        return icons[trend] || icons['stable'];
    }

    /**
     * Retourne une barre visuelle pour le nombre de signaux
     */
    getSignalBar(count) {
        const maxBars = 10;
        const filled = Math.min(Math.ceil(count / 5), maxBars);
        const empty = maxBars - filled;

        let color = 'bg-success';
        if (count >= 15) color = 'bg-warning';
        if (count >= 30) color = 'bg-danger';

        return `<div class="progress" style="width: 60px; height: 8px; display: inline-block;">
            <div class="progress-bar ${color}" style="width: ${filled * 10}%"></div>
        </div>`;
    }

    /**
     * Charge la sante du reseau SDR
     */
    async loadNetworkHealth() {
        try {
            const response = await fetch(`${this.apiBaseUrl}/network/health`);
            const data = await response.json();

            if (data.success) {
                this.updateNetworkHealth(data.summary, data.servers);
            }
        } catch (error) {
            console.error('[FFT Activity] Erreur chargement sante reseau:', error);
        }
    }

    /**
     * Met a jour l'affichage de la sante reseau
     */
    updateNetworkHealth(summary, servers) {
        // Mise a jour des compteurs
        document.getElementById('serversOnline').textContent = summary.online || 0;
        document.getElementById('serversOffline').textContent = summary.offline || 0;
        document.getElementById('avgLatency').textContent =
            summary.avg_latency_ms ? `${Math.round(summary.avg_latency_ms)}ms` : '-';

        // Liste des serveurs
        const serversList = document.getElementById('serversList');
        if (serversList && servers) {
            serversList.innerHTML = servers.slice(0, 5).map(server => {
                const statusIcon = server.status === 'online'
                    ? '<i class="fas fa-circle text-success"></i>'
                    : '<i class="fas fa-circle text-danger"></i>';

                return `
                    <div class="d-flex justify-content-between align-items-center mb-1">
                        <span>${statusIcon} ${server.name}</span>
                        <small class="text-muted">${server.latency_ms || '-'}ms</small>
                    </div>
                `;
            }).join('');
        }
    }

    /**
     * Charge le statut du monitoring
     */
    async loadMonitoringStatus() {
        try {
            const response = await fetch(`${this.apiBaseUrl}/monitoring/status`);
            const data = await response.json();

            if (data.success) {
                this.updateMonitoringStatus(data.status);
            }
        } catch (error) {
            console.error('[FFT Activity] Erreur chargement statut:', error);
        }
    }

    /**
     * Met a jour l'affichage du statut de monitoring
     */
    updateMonitoringStatus(status) {
        this.isMonitoring = status.active;

        const statusDiv = document.getElementById('monitoringStatus');
        const statusText = document.getElementById('monitoringStatusText');
        const startBtn = document.getElementById('startMonitoringBtn');
        const stopBtn = document.getElementById('stopMonitoringBtn');

        if (status.active) {
            statusDiv.className = 'alert alert-success mb-3';
            statusText.innerHTML = safeHTML`<strong>Monitoring ACTIF</strong> -
                ${status.frequencies_monitored} frequences,
                dernier scan: ${status.last_scan ? new Date(status.last_scan).toLocaleTimeString() : 'jamais'}`;
            startBtn.disabled = true;
            stopBtn.disabled = false;
        } else {
            statusDiv.className = 'alert alert-warning mb-3';
            statusText.innerHTML = safeHTML`<strong>Monitoring INACTIF</strong> - Cliquez sur "Demarrer" pour commencer`;
            startBtn.disabled = false;
            stopBtn.disabled = true;
        }
    }

    /**
     * Peuple le selecteur de frequences
     */
    populateFrequencySelector() {
        const selector = document.getElementById('frequencySelector');
        if (!selector) return;

        // Frequences predefinies
        const frequencies = [
            { khz: 4625, id: 'UVB-76', name: 'The Buzzer' },
            { khz: 5800, id: 'The_Pip', name: 'The Pip' },
            { khz: 8992, id: 'NATO', name: 'NATO STANAG' },
            { khz: 11175, id: 'HFGCS', name: 'US Air Force' },
            { khz: 6000, id: 'BBC', name: 'BBC World Service' },
            { khz: 9410, id: 'VOA', name: 'Voice of America' },
            { khz: 2182, id: 'Distress', name: 'Maritime Distress' }
        ];

        frequencies.forEach(freq => {
            const option = document.createElement('option');
            option.value = freq.khz;
            option.textContent = `${freq.khz} kHz - ${freq.name}`;
            selector.appendChild(option);
        });
    }

    /**
     * Charge et affiche la tendance d'activite pour une frequence
     */
    async loadActivityTrend(frequencyKhz) {
        try {
            const response = await fetch(
                `${this.apiBaseUrl}/activity/daily/${frequencyKhz}?days=30`
            );
            const data = await response.json();

            if (data.success && data.history) {
                this.renderActivityTrendChart(frequencyKhz, data.history);
            }
        } catch (error) {
            console.error('[FFT Activity] Erreur chargement tendance:', error);
        }
    }

    /**
     * Affiche le graphique de tendance
     */
    renderActivityTrendChart(frequencyKhz, history) {
        const ctx = document.getElementById('activityTrendChart');
        if (!ctx) return;

        // Detruire le graphique existant
        if (this.activityTrendChart) {
            this.activityTrendChart.destroy();
        }

        const labels = history.map(h => h.date);
        const avgSignals = history.map(h => h.avg_signals || 0);
        const anomalyScores = history.map(h => h.anomaly_score || 0);

        this.activityTrendChart = new Chart(ctx, {
            type: 'line',
            data: {
                labels: labels,
                datasets: [
                    {
                        label: 'Signaux moyens/heure',
                        data: avgSignals,
                        borderColor: '#3d5afe',
                        backgroundColor: 'rgba(61, 90, 254, 0.1)',
                        fill: true,
                        tension: 0.3
                    },
                    {
                        label: 'Score anomalie',
                        data: anomalyScores,
                        borderColor: '#ff6b00',
                        backgroundColor: 'transparent',
                        borderDash: [5, 5],
                        yAxisID: 'y1'
                    }
                ]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    title: {
                        display: true,
                        text: `Tendance ${frequencyKhz} kHz (30 derniers jours)`,
                        color: '#e0e0e0'
                    },
                    legend: {
                        labels: { color: '#e0e0e0' }
                    }
                },
                scales: {
                    x: {
                        ticks: { color: '#b0b0b0' },
                        grid: { color: 'rgba(255,255,255,0.1)' }
                    },
                    y: {
                        type: 'linear',
                        position: 'left',
                        ticks: { color: '#b0b0b0' },
                        grid: { color: 'rgba(255,255,255,0.1)' },
                        title: {
                            display: true,
                            text: 'Signaux/heure',
                            color: '#b0b0b0'
                        }
                    },
                    y1: {
                        type: 'linear',
                        position: 'right',
                        ticks: { color: '#ff6b00' },
                        grid: { display: false },
                        title: {
                            display: true,
                            text: 'Score anomalie (sigma)',
                            color: '#ff6b00'
                        }
                    }
                }
            }
        });
    }

    /**
     * Declenche un scan manuel
     */
    async triggerScan() {
        const btn = document.getElementById('scanNowBtn');
        btn.disabled = true;
        btn.innerHTML = safeHTML`<i class="fas fa-spinner fa-spin"></i> Scan en cours...`;

        try {
            const response = await fetch(`${this.apiBaseUrl}/activity/scan`, {
                method: 'POST'
            });
            const data = await response.json();

            if (data.success) {
                console.log('[FFT Activity] Scan termine:', data);
                // Recharger les donnees
                await this.loadCurrentActivity();
            } else {
                alert('Erreur lors du scan: ' + data.error);
            }
        } catch (error) {
            console.error('[FFT Activity] Erreur scan:', error);
            alert('Erreur lors du scan');
        } finally {
            btn.disabled = false;
            btn.innerHTML = safeHTML`<i class="fas fa-satellite-dish"></i> Scanner maintenant`;
        }
    }

    /**
     * Demarre le monitoring continu
     */
    async startMonitoring() {
        try {
            const response = await fetch(`${this.apiBaseUrl}/monitoring/start`, {
                method: 'POST'
            });
            const data = await response.json();

            if (data.success) {
                this.isMonitoring = true;
                await this.loadMonitoringStatus();
            } else {
                alert('Erreur: ' + data.error);
            }
        } catch (error) {
            console.error('[FFT Activity] Erreur demarrage:', error);
        }
    }

    /**
     * Arrete le monitoring continu
     */
    async stopMonitoring() {
        try {
            const response = await fetch(`${this.apiBaseUrl}/monitoring/stop`, {
                method: 'POST'
            });
            const data = await response.json();

            if (data.success) {
                this.isMonitoring = false;
                await this.loadMonitoringStatus();
            } else {
                alert('Erreur: ' + data.error);
            }
        } catch (error) {
            console.error('[FFT Activity] Erreur arret:', error);
        }
    }

    /**
     * Demarre le rafraichissement automatique
     */
    startAutoRefresh() {
        if (this.autoRefreshTimer) {
            clearInterval(this.autoRefreshTimer);
        }

        this.autoRefreshTimer = setInterval(async () => {
            await this.loadCurrentActivity();
            await this.loadNetworkHealth();
            await this.loadMonitoringStatus();
        }, this.refreshInterval);
    }

    /**
     * Arrete le rafraichissement automatique
     */
    stopAutoRefresh() {
        if (this.autoRefreshTimer) {
            clearInterval(this.autoRefreshTimer);
            this.autoRefreshTimer = null;
        }
    }
}

// Exporter pour utilisation globale
window.FFTActivityMonitor = FFTActivityMonitor;
