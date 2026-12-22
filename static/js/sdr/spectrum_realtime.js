/**
 * SDR Realtime Spectrum - Gestion WebSocket et visualisation spectrale
 *
 * Ce module gère la connexion WebSocket pour recevoir les données de spectre
 * en temps réel et met à jour la visualisation avec Plotly.js
 */

class SpectrumRealtime {
    constructor(options = {}) {
        this.options = {
            wsEndpoint: '/api/sdr/websocket',
            apiBase: '/api/sdr',
            refreshInterval: 2000,
            maxDataPoints: 1024,
            autoScale: true,
            plotlyDivId: 'spectrum-canvas',
            logContainerId: 'event-log',
            ...options
        };

        // État
        this.state = {
            ws: null,
            connected: false,
            scanning: false,
            currentFreq: null,
            currentFreqName: null,
            plotlyInitialized: false,
            lastData: null,
            samplingRate: 48000
        };

        // Éléments DOM
        this.elements = {};

        // Configuration Plotly
        this.plotlyConfig = {
            responsive: true,
            displayModeBar: false
        };

        this.init();
    }

    init() {
        this.cacheElements();
        this.initPlotly();
        this.setupEventListeners();
        this.log('info', 'Spectre temps réel initialisé');
    }

    cacheElements() {
        const ids = [
            'plotlyDiv', 'statusIndicator', 'statusText', 'lastUpdate',
            'serverName', 'currentFreq', 'activityLevel', 'signalCount',
            'snrValue', 'noiseFloor', 'signalsContainer', 'eventLog',
            'btnStart', 'btnStop'
        ];

        ids.forEach(id => {
            this.elements[id] = document.getElementById(id);
        });

        // Si certains éléments n'existent pas, les rendre optionnels
        this.elements.plotlyDiv = this.elements.plotlyDiv || document.getElementById(this.options.plotlyDivId);
        this.elements.eventLog = this.elements.eventLog || document.getElementById(this.options.logContainerId);
    }

    initPlotly() {
        if (this.state.plotlyInitialized) return;

        const trace = {
            x: [],
            y: [],
            type: 'scatter',
            mode: 'lines',
            line: {
                color: '#4CAF50',
                width: 2
            },
            fill: 'tozeroy',
            fillcolor: 'rgba(76, 175, 80, 0.2)'
        };

        const layout = {
            title: '',
            paper_bgcolor: '#1e1e1e',
            plot_bgcolor: '#1e1e1e',
            font: {
                color: '#ffffff',
                size: 11
            },
            xaxis: {
                title: 'Fréquence (Hz)',
                gridcolor: '#333',
                zerolinecolor: '#333',
                tickfont: { size: 10 }
            },
            yaxis: {
                title: 'Amplitude (dB)',
                gridcolor: '#333',
                zerolinecolor: '#333',
                tickfont: { size: 10 }
            },
            margin: {
                l: 50,
                r: 30,
                t: 10,
                b: 40
            },
            showlegend: false
        };

        try {
            Plotly.newPlot(this.elements.plotlyDiv, [trace], layout, this.plotlyConfig);
            this.state.plotlyInitialized = true;
            this.log('success', 'Graphique spectral initialisé');
        } catch (e) {
            this.log('error', `Erreur initialisation Plotly: ${e.message}`);
        }
    }

    setupEventListeners() {
        // Boucles de contrôle
        if (this.elements.btnStart) {
            this.elements.btnStart.addEventListener('click', () => this.start());
        }

        if (this.elements.btnStop) {
            this.elements.btnStop.addEventListener('click', () => this.stop());
        }

        // Fermeture propre
        window.addEventListener('beforeunload', () => this.cleanup());
    }

    // Connexion WebSocket
    connectWebSocket() {
        if (this.state.ws && this.state.ws.readyState === WebSocket.OPEN) {
            this.log('warning', 'WebSocket déjà connecté');
            return;
        }

        try {
            const wsUrl = `ws://${window.location.host}${this.options.wsEndpoint}`;
            this.log('info', `Connexion à ${wsUrl}`);

            this.state.ws = new WebSocket(wsUrl);

            this.state.ws.onopen = () => this.onOpen();
            this.state.ws.onmessage = (event) => this.onMessage(event);
            this.state.ws.onclose = () => this.onClose();
            this.state.ws.onerror = (error) => this.onError(error);

        } catch (e) {
            this.log('error', `Erreur connexion WebSocket: ${e.message}`);
        }
    }

    onOpen() {
        this.state.connected = true;
        this.updateConnectionStatus(true);
        this.log('success', 'WebSocket connecté');

        // Envoyer une demande de données si une fréquence est sélectionnée
        if (this.state.currentFreq) {
            this.requestSpectrumData();
        }
    }

    onMessage(event) {
        try {
            const data = JSON.parse(event.data);
            this.handleWebSocketData(data);
        } catch (e) {
            this.log('error', `Erreur parsing message: ${e.message}`);
        }
    }

    onClose() {
        this.state.connected = false;
        this.updateConnectionStatus(false);
        this.log('warning', 'WebSocket déconnecté');

        // Tentative de reconnexion si en scan
        if (this.state.scanning) {
            setTimeout(() => {
                if (this.state.scanning) this.connectWebSocket();
            }, 3000);
        }
    }

    onError(error) {
        this.log('error', `Erreur WebSocket: ${error}`);
        this.updateConnectionStatus(false);
    }

    handleWebSocketData(data) {
        if (!data) return;

        // Mettre à jour les informations du serveur
        if (this.elements.serverName && data.server_info && data.server_info.name) {
            this.elements.serverName.textContent = data.server_info.name;
        }

        if (this.elements.lastUpdate && data.timestamp) {
            const time = new Date(data.timestamp).toLocaleTimeString();
            this.elements.lastUpdate.textContent = time;
        }

        // Mettre à jour les métriques
        if (this.elements.activityLevel && data.activity_level) {
            this.elements.activityLevel.textContent = data.activity_level;
        }

        if (this.elements.noiseFloor && data.noise_floor !== undefined) {
            this.elements.noiseFloor.textContent = `${data.noise_floor.toFixed(2)} dB`;
        }

        // Mettre à jour le graphique
        if (data.fft_bins && data.amplitude) {
            this.updatePlot(data.fft_bins, data.amplitude);
            this.state.lastData = data;
        }

        // Mettre à jour les signaux
        if (data.detected_signals) {
            this.updateSignalsDisplay(data.detected_signals);

            if (this.elements.signalCount) {
                this.elements.signalCount.textContent = data.detected_signals.length;
            }

            if (data.detected_signals.length > 0 && this.elements.snrValue) {
                const avgSnr = data.detected_signals.reduce((sum, s) => {
                    return sum + (s.metadata?.snr || 0);
                }, 0) / data.detected_signals.length;
                this.elements.snrValue.textContent = `${avgSnr.toFixed(1)} dB`;
            }
        }
    }

    requestSpectrumData() {
        if (this.state.ws && this.state.ws.readyState === WebSocket.OPEN && this.state.currentFreq) {
            const message = {
                action: 'spectrum',
                frequency: this.state.currentFreq,
                name: this.state.currentFreqName
            };
            this.state.ws.send(JSON.stringify(message));
            this.log('info', `Demande de spectre: ${this.state.currentFreqName} (${this.state.currentFreq} Hz)`);
        }
    }

    // Fonctions de contrôle publiques
    start() {
        if (!this.state.currentFreq) {
            this.log('warning', 'Veuillez sélectionner une fréquence avant de démarrer');
            return;
        }

        this.state.scanning = true;

        if (this.elements.btnStart) this.elements.btnStart.disabled = true;
        if (this.elements.btnStop) this.elements.btnStop.disabled = false;
        if (this.elements.statusText) this.elements.statusText.textContent = 'Actif';
        if (this.elements.statusIndicator) this.elements.statusIndicator.className = 'status-indicator active';

        // Connexion WebSocket
        this.connectWebSocket();

        this.log('success', 'Scan temps réel démarré');
    }

    stop() {
        this.state.scanning = false;

        if (this.elements.btnStart) this.elements.btnStart.disabled = false;
        if (this.elements.btnStop) this.elements.btnStop.disabled = true;
        if (this.elements.statusText) this.elements.statusText.textContent = 'Arrêté';
        if (this.elements.statusIndicator) this.elements.statusIndicator.className = 'status-indicator inactive';

        // Fermer la connexion WebSocket
        if (this.state.ws) {
            this.state.ws.close();
            this.state.ws = null;
        }

        this.log('info', 'Scan temps réel arrêté');
    }

    selectFrequency(khz, name) {
        this.state.currentFreq = khz * 1000;
        this.state.currentFreqName = name;

        if (this.elements.currentFreq) {
            this.elements.currentFreq.textContent = `${khz} kHz (${name})`;
        }

        // Mettre à jour les boutons actifs
        const buttons = document.querySelectorAll('.freq-btn');
        buttons.forEach(btn => {
            btn.classList.remove('active');
            if (btn.dataset.freq === khz) {
                btn.classList.add('active');
            }
        });

        this.log('info', `Fréquence sélectionnée: ${name} (${khz} kHz)`);

        // Si en scan, envoyer la nouvelle demande
        if (this.state.scanning && this.state.connected) {
            this.requestSpectrumData();
        }
    }

    updatePlot(fft_bins, amplitude) {
        if (!this.state.plotlyInitialized || !this.elements.plotlyDiv) return;

        const nPoints = Math.min(fft_bins.length, this.options.maxDataPoints);
        const x = Array.from({length: nPoints}, (_, i) => i * (this.state.samplingRate / nPoints));
        const y = amplitude ? amplitude.slice(0, nPoints) : fft_bins.slice(0, nPoints);

        try {
            Plotly.update(this.elements.plotlyDiv, {
                x: [x],
                y: [y]
            });

            if (this.options.autoScale) {
                Plotly.relayout(this.elements.plotlyDiv, {
                    'yaxis.autorange': true
                });
            }
        } catch (e) {
            this.log('error', `Erreur mise à jour graphique: ${e.message}`);
        }
    }

    updateSignalsDisplay(signals) {
        if (!this.elements.signalsContainer) return;

        if (signals.length === 0) {
            this.elements.signalsContainer.innerHTML = safeHTML`<div class="sdr-loading"><p>Aucun signal détecté</p></div>`;
            return;
        }

        const sortedSignals = [...signals].sort((a, b) => b.amplitude - a.amplitude);

        const html = sortedSignals.map(signal => {
            const typeClass = `type-${signal.signal_type.toLowerCase()}`;
            const confPercent = (signal.confidence * 100).toFixed(0);

            return `
                <div class="signal-card">
                    <div class="signal-header">
                        <div class="signal-freq">${signal.frequency_hz.toFixed(0)} Hz</div>
                        <div class="signal-type ${typeClass}">${signal.signal_type}</div>
                    </div>
                    <div class="signal-details">
                        <div class="signal-detail">
                            <span class="label">Amplitude</span>
                            <span class="value">${signal.amplitude.toFixed(2)} dB</span>
                        </div>
                        <div class="signal-detail">
                            <span class="label">Bande</span>
                            <span class="value">${signal.bandwidth_hz.toFixed(0)} Hz</span>
                        </div>
                        <div class="signal-detail">
                            <span class="label">Confiance</span>
                            <span class="value">${confPercent}%</span>
                        </div>
                        <div class="signal-detail">
                            <span class="label">Date</span>
                            <span class="value">${new Date(signal.timestamp).toLocaleTimeString()}</span>
                        </div>
                    </div>
                    <div class="confidence-bar">
                        <div class="confidence-fill" style="width: ${confPercent}%"></div>
                    </div>
                </div>
            `;
        }).join('');

        this.elements.signalsContainer.innerHTML = html;
    }

    // Utilities
    updateConnectionStatus(connected) {
        if (!this.elements.statusIndicator || !this.elements.statusText) return;

        if (connected) {
            this.elements.statusIndicator.className = 'status-indicator active';
            this.elements.statusText.textContent = this.state.scanning ? 'Actif' : 'Connecté';
        } else {
            this.elements.statusIndicator.className = 'status-indicator inactive';
            this.elements.statusText.textContent = 'Déconnecté';
        }
    }

    log(level, message) {
        if (!this.elements.eventLog) return;

        const levelClass = level.toLowerCase();
        const entry = document.createElement('div');
        entry.className = `log-entry ${levelClass}`;
        entry.innerHTML = safeHTML`<span class="timestamp">[${new Date().toLocaleTimeString()}]</span> ${message}`;

        this.elements.eventLog.appendChild(entry);
        this.elements.eventLog.scrollTop = this.elements.eventLog.scrollHeight;

        // Garder seulement les 100 dernières entrées
        const entries = this.elements.eventLog.querySelectorAll('.log-entry');
        if (entries.length > 100) {
            entries[0].remove();
        }
    }

    refreshServerInfo() {
        fetch(`${this.options.apiBase}/health`)
            .then(response => response.json())
            .then(data => {
                if (data.success) {
                    this.log('success', 'Information serveur actualisée');
                } else {
                    this.log('error', 'Erreur actualisation serveur');
                }
            })
            .catch(err => {
                this.log('error', `Erreur réseau: ${err.message}`);
            });
    }

    resetPlot() {
        if (!this.state.plotlyInitialized || !this.elements.plotlyDiv) return;

        try {
            Plotly.relayout(this.elements.plotlyDiv, {
                'xaxis.autorange': true,
                'yaxis.autorange': true
            });
            this.log('info', 'Graphique réinitialisé');
        } catch (e) {
            this.log('error', `Erreur réinitialisation: ${e.message}`);
        }
    }

    toggleAutoScale() {
        this.options.autoScale = !this.options.autoScale;
        const btn = event.target;
        if (btn) {
            btn.textContent = this.options.autoScale ? 'Auto-scale: ON' : 'Auto-scale: OFF';
        }
        this.log('info', `Auto-scale: ${this.options.autoScale ? 'activé' : 'désactivé'}`);
    }

    clearSignals() {
        if (this.elements.signalsContainer) {
            this.elements.signalsContainer.innerHTML = safeHTML`<div class="sdr-loading"><p>En attente de détection...</p></div>`;
        }

        if (this.elements.signalCount) {
            this.elements.signalCount.textContent = '0';
        }

        if (this.elements.snrValue) {
            this.elements.snrValue.textContent = '- dB';
        }

        this.log('info', 'Liste des signaux effacée');
    }

    clearLogs() {
        if (this.elements.eventLog) {
            this.elements.eventLog.textContent = '';
        }
        this.log('info', 'Journal effacé');
    }

    cleanup() {
        if (this.state.ws) {
            this.state.ws.close();
            this.state.ws = null;
        }
        this.log('info', 'Nettoyage effectué');
    }
}

// Export pour usage global
window.SpectrumRealtime = SpectrumRealtime;

// Fonctions utilitaires globales (pour compatibilité)
window.spectrumRealtime = null;

function initSpectrumRealtime(options = {}) {
    if (!window.spectrumRealtime) {
        window.spectrumRealtime = new SpectrumRealtime(options);
    }
    return window.spectrumRealtime;
}

function selectFrequency(khz, name) {
    if (window.spectrumRealtime) {
        window.spectrumRealtime.selectFrequency(khz, name);
    }
}

function startRealtimeScan() {
    if (window.spectrumRealtime) {
        window.spectrumRealtime.start();
    }
}

function stopRealtimeScan() {
    if (window.spectrumRealtime) {
        window.spectrumRealtime.stop();
    }
}

function resetSpectrumPlot() {
    if (window.spectrumRealtime) {
        window.spectrumRealtime.resetPlot();
    }
}

function toggleAutoScale() {
    if (window.spectrumRealtime) {
        window.spectrumRealtime.toggleAutoScale();
    }
}

function clearDetectedSignals() {
    if (window.spectrumRealtime) {
        window.spectrumRealtime.clearSignals();
    }
}

function clearEventLog() {
    if (window.spectrumRealtime) {
        window.spectrumRealtime.clearLogs();
    }
}

function refreshServerInfo() {
    if (window.spectrumRealtime) {
        window.spectrumRealtime.refreshServerInfo();
    }
}

function selectCustomFrequency() {
    const input = document.getElementById('custom-freq');
    if (!input) return;

    const khz = input.value;
    if (!khz || isNaN(khz)) {
        if (window.spectrumRealtime) {
            window.spectrumRealtime.log('error', 'Veuillez entrer une fréquence valide');
        }
        return;
    }

    selectFrequency(khz, 'Personnalisée');
}

function toggleFullscreen() {
    const container = document.querySelector('.spectrum-realtime-container');
    if (!container) return;

    if (!document.fullscreenElement) {
        container.requestFullscreen().catch(err => {
            if (window.spectrumRealtime) {
                window.spectrumRealtime.log('error', `Erreur plein écran: ${err.message}`);
            }
        });
    } else {
        document.exitFullscreen();
    }
}