/**
 * SDR FFT Collector - Collecteur de données spectrales WebSDR
 *
 * Fonctionnement :
 *   1. Récupère la liste des fréquences surveillées depuis l'API
 *   2. Essaie de se connecter aux stations WebSDR configurées via WebSocket
 *   3. Parse les bins FFT reçus (KiwiSDR ou OpenWebRX)
 *   4. Compte les émissions par fréquence d'intérêt
 *   5. Envoie les résultats au backend (POST /api/v1/sdr/activity/report-fft)
 *
 * Usage :
 *   const collector = new SDRFFTCollector();
 *   collector.on('done', (result) => console.log(result));
 *   collector.on('status', (msg) => updateUI(msg));
 *   await collector.collect();
 */

export class SDRFFTCollector {

    constructor(apiBase = '/api/v1/sdr') {
        this.apiBase = apiBase;
        this._listeners = {};

        // Paramètres d'analyse
        this.NOISE_PERCENTILE = 30;   // Percentile bas pour estimer le bruit
        this.THRESHOLD_DB = 8.0;      // Seuil au-dessus du bruit pour détecter un signal
        this.MIN_BINS_REQUIRED = 64;  // Minimum de bins pour une analyse valide
        this.WS_TIMEOUT_MS = 10000;   // Timeout connexion WebSocket
        this.COLLECT_DURATION_MS = 4000; // Durée de collecte FFT par station
    }

    // ------------------------------------------------------------------
    // Gestion des événements
    // ------------------------------------------------------------------

    on(event, fn) { this._listeners[event] = fn; return this; }

    _emit(event, data) {
        if (this._listeners[event]) this._listeners[event](data);
    }

    // ------------------------------------------------------------------
    // Point d'entrée principal
    // ------------------------------------------------------------------

    /**
     * Déclenche la collecte complète.
     * Retourne { success, station, server_type, frequencies, error }
     */
    async collect() {
        try {
            this._emit('status', { phase: 'init', msg: 'Récupération des fréquences...' });
            const freqs = await this._getFrequencies();
            if (!freqs.length) {
                return { success: false, error: 'Aucune fréquence configurée' };
            }

            this._emit('status', { phase: 'stations', msg: 'Récupération des stations...' });
            const stations = await this._getStations();
            if (!stations.length) {
                return { success: false, error: 'Aucune station disponible' };
            }

            // Essayer les stations dans l'ordre de latence
            for (const station of stations.slice(0, 8)) {
                this._emit('status', {
                    phase: 'connecting',
                    msg: `Connexion à ${station.name}...`,
                    station
                });

                const result = await this._scanStation(station, freqs);
                if (result) {
                    // Envoyer au backend
                    this._emit('status', { phase: 'saving', msg: 'Envoi des données au serveur...' });
                    await this._reportToBackend(result);
                    this._emit('done', result);
                    return result;
                }
            }

            this._emit('status', { phase: 'failed', msg: 'Aucune station accessible' });
            return { success: false, error: 'Aucune station WebSDR accessible depuis le navigateur' };

        } catch (err) {
            console.error('[FFTCollector] Erreur:', err);
            this._emit('status', { phase: 'error', msg: err.message });
            return { success: false, error: err.message };
        }
    }

    // ------------------------------------------------------------------
    // Récupération des données de configuration
    // ------------------------------------------------------------------

    async _getFrequencies() {
        try {
            const r = await fetch(`${this.apiBase}/activity/current`);
            const d = await r.json();
            return (d.frequencies || []).map(f => ({
                khz: f.frequency_khz,
                name: f.name,
                category: f.category
            }));
        } catch (e) {
            console.warn('[FFTCollector] Erreur récup fréquences:', e);
            return [];
        }
    }

    async _getStations() {
        try {
            const r = await fetch(`${this.apiBase}/stations`);
            const d = await r.json();
            const online = (d.stations || []).filter(s => s.status === 'online' || s.is_active);

            // Priorité aux KiwiSDR (port 8073 ou domaine kiwisdr.com) :
            // seul protocole dont la connectivité WS est confirmée depuis navigateur.
            // Les OpenWebRX (ports 8074+) sont tentés en fallback.
            const isKiwi = s => {
                const u = s.url || '';
                return u.includes('kiwisdr.com') || u.includes(':8073') || u.includes('rx-888.com');
            };
            const kiwi = online.filter(isKiwi).sort((a, b) => (a.response_time || 9999) - (b.response_time || 9999));
            const other = online.filter(s => !isKiwi(s)).sort((a, b) => (a.response_time || 9999) - (b.response_time || 9999));
            return [...kiwi, ...other];
        } catch (e) {
            console.warn('[FFTCollector] Erreur récup stations:', e);
            return [];
        }
    }

    // ------------------------------------------------------------------
    // Scanner une station (détecte le type et appelle le bon parser)
    // ------------------------------------------------------------------

    async _scanStation(station, frequencies) {
        const serverType = this._detectType(station.url);
        try {
            let binsDb = null;
            let bwKhz = 30000; // KiwiSDR couvre 0-30 MHz

            if (serverType === 'kiwisdr') {
                binsDb = await this._fetchKiwiSDR(station.url);
                bwKhz = 30000;
            } else {
                binsDb = await this._fetchOpenWebRX(station.url);
                bwKhz = 2000; // OpenWebRX : bande variable, on suppose ~2 MHz
            }

            if (!binsDb || binsDb.length < this.MIN_BINS_REQUIRED) return null;

            // Analyser chaque fréquence d'intérêt
            const freqResults = {};
            for (const freq of frequencies) {
                const window = this._extractWindow(binsDb, freq.khz, bwKhz);
                if (window.length < 2) continue;

                const sigCount = this._countEmissions(window);
                const avgDb = window.reduce((s, v) => s + v, 0) / window.length;
                const maxDb = Math.max(...window);

                freqResults[freq.khz] = {
                    signal_count: sigCount,
                    avg_power_db: Math.round(avgDb * 10) / 10,
                    max_power_db: Math.round(maxDb * 10) / 10,
                    activity_level: this._activityLevel(sigCount, avgDb)
                };
            }

            if (!Object.keys(freqResults).length) return null;

            return {
                success: true,
                station: station.name,
                station_url: station.url,
                server_type: serverType,
                bw_khz: bwKhz,
                n_bins: binsDb.length,
                frequencies: freqResults
            };
        } catch (e) {
            console.debug(`[FFTCollector] ${station.name} échoué:`, e.message);
            return null;
        }
    }

    // ------------------------------------------------------------------
    // Connecteur KiwiSDR
    // ------------------------------------------------------------------

    async _fetchKiwiSDR(url) {
        const { host, port, scheme } = this._parseUrl(url, 8073);
        const ts = Date.now();
        const wsScheme = scheme === 'https' ? 'wss' : 'ws';
        const wsUrl = `${wsScheme}://${host}:${port}/kiwi/${ts}/W/F`;
        const MIN_DB = -130;
        const MAX_DB = -20;

        return new Promise((resolve) => {
            const timeout = setTimeout(() => {
                try { ws.close(); } catch (_) {}
                resolve(null);
            }, this.WS_TIMEOUT_MS);

            let ws;
            try {
                ws = new WebSocket(wsUrl);
            } catch (e) {
                clearTimeout(timeout);
                resolve(null);
                return;
            }

            let resolved = false;
            const done = (result) => {
                if (resolved) return;
                resolved = true;
                clearTimeout(timeout);
                try { ws.close(); } catch (_) {}
                resolve(result);
            };

            ws.binaryType = 'arraybuffer';
            let cfgLoaded = false;

            // Étape 1 : envoyer uniquement l'auth à l'ouverture
            ws.onopen = () => {
                try { ws.send('SET auth t=kiwi p='); } catch (e) { done(null); }
            };

            ws.onerror = () => done(null);
            ws.onclose = () => done(null);

            ws.onmessage = (event) => {
                if (!(event.data instanceof ArrayBuffer)) return;
                const bytes = new Uint8Array(event.data);
                if (!bytes.length) return;

                // Frame MSG (byte0 = 'M' = 0x4D) : messages de contrôle
                if (bytes[0] === 0x4D) {
                    if (!cfgLoaded) {
                        const text = new TextDecoder().decode(bytes);
                        // Étape 2 : démarrer le waterfall après cfg_loaded
                        if (text.includes('cfg_loaded')) {
                            cfgLoaded = true;
                            try {
                                ws.send('SET zoom=0 start=0.000000');
                                ws.send('SET maxdb=' + MAX_DB + ' mindb=' + MIN_DB);
                                ws.send('SET wf_comp=0');   // active le flux waterfall
                                ws.send('SET wf_speed=4');
                            } catch (e) { done(null); }
                        }
                    }
                    return;
                }

                // Frame Waterfall (byte0 = 'W' = 0x57)
                // Dès le premier snapshot reçu → analyser et fermer (économie CPU)
                if (bytes[0] === 0x57 && bytes.length > 8) {
                    const payload = bytes.slice(4); // 4 octets de header
                    if (payload.length >= this.MIN_BINS_REQUIRED) {
                        const dbArray = new Float32Array(payload.length);
                        for (let i = 0; i < payload.length; i++) {
                            dbArray[i] = (payload[i] / 255) * (MAX_DB - MIN_DB) + MIN_DB;
                        }
                        done(dbArray); // fermeture immédiate après 1 snapshot
                    }
                }
            };
        });
    }

    // ------------------------------------------------------------------
    // Connecteur OpenWebRX
    // ------------------------------------------------------------------

    async _fetchOpenWebRX(url) {
        const { host, port, scheme } = this._parseUrl(url, 8901);
        const wsScheme = scheme === 'https' ? 'wss' : 'ws';
        const wsUrl = `${wsScheme}://${host}:${port}/ws/`;

        return new Promise((resolve) => {
            const timeout = setTimeout(() => {
                ws.close();
                resolve(null);
            }, this.WS_TIMEOUT_MS);

            let ws;
            try {
                ws = new WebSocket(wsUrl);
            } catch (e) {
                clearTimeout(timeout);
                resolve(null);
                return;
            }

            let resolved = false;
            const done = (result) => {
                if (resolved) return;
                resolved = true;
                clearTimeout(timeout);
                try { ws.close(); } catch (_) {}
                resolve(result);
            };

            ws.binaryType = 'arraybuffer';
            this._lastOwrxBins = null;
            let configReceived = false;

            ws.onopen = () => {
                // Attendre la config du serveur, puis envoyer start
                setTimeout(() => {
                    if (!configReceived) {
                        try {
                            ws.send(JSON.stringify({
                                type: 'dspcontrol',
                                action: 'start',
                                params: {
                                    output_rate: 12000,
                                    hd_output_rate: 48000,
                                    offset_freq: 0,
                                    bb_power: true,
                                    squelch_level: -150,
                                    squelch_enabled: false
                                }
                            }));
                        } catch (e) {}
                    }
                    setTimeout(() => done(this._lastOwrxBins), this.COLLECT_DURATION_MS);
                }, 1500);
            };

            ws.onerror = () => done(null);
            ws.onclose = () => done(this._lastOwrxBins || null);

            ws.onmessage = (event) => {
                if (event.data instanceof ArrayBuffer) {
                    const bytes = new Uint8Array(event.data);
                    // OpenWebRX : byte 0 = type (1 = FFT)
                    if (bytes.length > 8 && bytes[0] === 1) {
                        const payload = bytes.slice(1);
                        if (payload.length >= 64) {
                            const dbArray = new Float32Array(payload.length);
                            for (let i = 0; i < payload.length; i++) {
                                dbArray[i] = (payload[i] / 255) * 80 - 80;
                            }
                            this._lastOwrxBins = dbArray;
                        }
                    }
                } else if (typeof event.data === 'string') {
                    try {
                        const d = JSON.parse(event.data);
                        if (d.type === 'config' || d.type === 'receiver_details') {
                            configReceived = true;
                            ws.send(JSON.stringify({
                                type: 'dspcontrol',
                                action: 'start',
                                params: {
                                    output_rate: 12000,
                                    hd_output_rate: 48000,
                                    offset_freq: 0,
                                    bb_power: true,
                                    squelch_level: -150,
                                    squelch_enabled: false
                                }
                            }));
                        }
                    } catch (_) {}
                }
            };
        });
    }

    // ------------------------------------------------------------------
    // Analyse spectrale
    // ------------------------------------------------------------------

    /**
     * Extrait la fenêtre spectrale autour d'une fréquence cible.
     * bwKhz = bande totale couverte par les bins (ex: 30000 pour un KiwiSDR 0-30 MHz)
     */
    _extractWindow(bins, freqKhz, bwKhz) {
        const n = bins.length;
        const binIdx = Math.floor((freqKhz / bwKhz) * n);
        const halfW = Math.max(2, Math.floor(n * 0.015)); // ±1.5% de la bande
        const start = Math.max(0, binIdx - halfW);
        const end = Math.min(n, binIdx + halfW);
        return Array.from(bins.slice(start, end));
    }

    /**
     * Compte les émissions (pics au-dessus du plancher de bruit).
     */
    _countEmissions(windowDb) {
        if (windowDb.length < 2) return 0;

        // Plancher de bruit = percentile bas
        const sorted = [...windowDb].sort((a, b) => a - b);
        const noiseFloor = sorted[Math.floor(sorted.length * this.NOISE_PERCENTILE / 100)];
        const threshold = noiseFloor + this.THRESHOLD_DB;

        let count = 0;
        for (let i = 1; i < windowDb.length - 1; i++) {
            if (windowDb[i] > threshold
                && windowDb[i] >= windowDb[i - 1]
                && windowDb[i] >= windowDb[i + 1]) {
                count++;
            }
        }
        return count;
    }

    _activityLevel(sigCount, avgDb) {
        if (sigCount === 0) return 'none';
        if (sigCount <= 2) return 'low';
        if (sigCount <= 6) return 'medium';
        if (sigCount <= 12) return 'high';
        return 'very_high';
    }

    // ------------------------------------------------------------------
    // Envoi au backend
    // ------------------------------------------------------------------

    async _reportToBackend(result) {
        try {
            await fetch(`${this.apiBase}/activity/report-fft`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(result)
            });
        } catch (e) {
            console.warn('[FFTCollector] Erreur envoi backend:', e);
        }
    }

    // ------------------------------------------------------------------
    // Utilitaires
    // ------------------------------------------------------------------

    _detectType(url) {
        const u = url.toLowerCase();
        const portMatch = u.match(/:(\d+)/);
        const port = portMatch ? parseInt(portMatch[1]) : 80;

        if (u.includes('kiwisdr.com') || u.includes('rx-888.com')) return 'kiwisdr';
        if (port === 8073) return 'kiwisdr';
        if (port >= 8074) return 'openwebrx';
        return 'kiwisdr';
    }

    _parseUrl(url, defaultPort) {
        try {
            const u = new URL(url);
            return {
                host: u.hostname,
                port: u.port ? parseInt(u.port) : defaultPort,
                scheme: u.protocol.replace(':', '')
            };
        } catch (_) {
            return { host: url, port: defaultPort, scheme: 'http' };
        }
    }
}
