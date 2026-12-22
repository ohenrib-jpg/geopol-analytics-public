/**
 * Module Charts - GEOPOL Economic Dashboard
 * Utilitaires pour les graphiques (Lightweight Charts / Chart.js)
 */

import { formatNumber, formatDate } from './utils.js';

// ============================================================================
// CONFIGURATION DES GRAPHIQUES
// ============================================================================

export const chartDefaults = {
    layout: {
        background: { type: 'solid', color: '#1a1a2e' },
        textColor: '#d1d5db',
    },
    grid: {
        vertLines: { color: 'rgba(42, 46, 57, 0.5)' },
        horzLines: { color: 'rgba(42, 46, 57, 0.5)' },
    },
    crosshair: {
        mode: 1, // Normal
        vertLine: {
            width: 1,
            color: 'rgba(224, 227, 235, 0.3)',
            style: 0,
        },
        horzLine: {
            width: 1,
            color: 'rgba(224, 227, 235, 0.3)',
            style: 0,
        },
    },
    timeScale: {
        borderColor: 'rgba(197, 203, 206, 0.3)',
        timeVisible: true,
        secondsVisible: false,
    },
    rightPriceScale: {
        borderColor: 'rgba(197, 203, 206, 0.3)',
    },
};

// ============================================================================
// CRÉATION DE GRAPHIQUES
// ============================================================================

/**
 * Crée un graphique Lightweight Charts
 * @param {HTMLElement|string} container - Conteneur ou ID
 * @param {object} options - Options du graphique
 * @returns {object} Instance du graphique
 */
export function createChart(container, options = {}) {
    const element = typeof container === 'string'
        ? document.getElementById(container)
        : container;

    if (!element) {
        console.error('[Charts] Container not found:', container);
        return null;
    }

    // Vérifier que LightweightCharts est disponible
    if (typeof LightweightCharts === 'undefined') {
        console.error('[Charts] LightweightCharts library not loaded');
        return null;
    }

    const chart = LightweightCharts.createChart(element, {
        ...chartDefaults,
        width: element.clientWidth,
        height: options.height || 300,
        ...options
    });

    // Redimensionnement automatique
    const resizeObserver = new ResizeObserver(entries => {
        for (const entry of entries) {
            chart.applyOptions({ width: entry.contentRect.width });
        }
    });
    resizeObserver.observe(element);

    return chart;
}

/**
 * Crée une série de type ligne
 * @param {object} chart - Instance du graphique
 * @param {object} options - Options de la série
 * @returns {object} Instance de la série
 */
export function createLineSeries(chart, options = {}) {
    return chart.addLineSeries({
        color: options.color || '#2962FF',
        lineWidth: options.lineWidth || 2,
        crosshairMarkerVisible: true,
        crosshairMarkerRadius: 4,
        ...options
    });
}

/**
 * Crée une série de type candlestick
 * @param {object} chart - Instance du graphique
 * @param {object} options - Options de la série
 * @returns {object} Instance de la série
 */
export function createCandlestickSeries(chart, options = {}) {
    return chart.addCandlestickSeries({
        upColor: '#26a69a',
        downColor: '#ef5350',
        borderDownColor: '#ef5350',
        borderUpColor: '#26a69a',
        wickDownColor: '#ef5350',
        wickUpColor: '#26a69a',
        ...options
    });
}

/**
 * Crée une série de type area
 * @param {object} chart - Instance du graphique
 * @param {object} options - Options de la série
 * @returns {object} Instance de la série
 */
export function createAreaSeries(chart, options = {}) {
    return chart.addAreaSeries({
        lineColor: options.color || '#2962FF',
        topColor: options.topColor || 'rgba(41, 98, 255, 0.4)',
        bottomColor: options.bottomColor || 'rgba(41, 98, 255, 0)',
        lineWidth: 2,
        ...options
    });
}

// ============================================================================
// INDICATEURS TECHNIQUES
// ============================================================================

/**
 * Calcule une moyenne mobile simple (SMA)
 * @param {Array} data - Données [{time, value}]
 * @param {number} period - Période
 * @returns {Array} Données SMA
 */
export function calculateSMA(data, period = 20) {
    const result = [];
    for (let i = period - 1; i < data.length; i++) {
        let sum = 0;
        for (let j = 0; j < period; j++) {
            sum += data[i - j].value;
        }
        result.push({
            time: data[i].time,
            value: sum / period
        });
    }
    return result;
}

/**
 * Calcule une moyenne mobile exponentielle (EMA)
 * @param {Array} data - Données [{time, value}]
 * @param {number} period - Période
 * @returns {Array} Données EMA
 */
export function calculateEMA(data, period = 20) {
    const result = [];
    const multiplier = 2 / (period + 1);

    // Premier EMA = SMA
    let sum = 0;
    for (let i = 0; i < period; i++) {
        sum += data[i].value;
    }
    let ema = sum / period;
    result.push({ time: data[period - 1].time, value: ema });

    // EMA suivants
    for (let i = period; i < data.length; i++) {
        ema = (data[i].value - ema) * multiplier + ema;
        result.push({ time: data[i].time, value: ema });
    }

    return result;
}

/**
 * Calcule les bandes de Bollinger
 * @param {Array} data - Données [{time, value}]
 * @param {number} period - Période
 * @param {number} stdDev - Nombre d'écarts-types
 * @returns {object} {upper, middle, lower}
 */
export function calculateBollingerBands(data, period = 20, stdDev = 2) {
    const sma = calculateSMA(data, period);
    const upper = [];
    const lower = [];

    for (let i = period - 1; i < data.length; i++) {
        let sum = 0;
        for (let j = 0; j < period; j++) {
            sum += Math.pow(data[i - j].value - sma[i - period + 1].value, 2);
        }
        const std = Math.sqrt(sum / period);
        const idx = i - period + 1;

        upper.push({
            time: sma[idx].time,
            value: sma[idx].value + (std * stdDev)
        });
        lower.push({
            time: sma[idx].time,
            value: sma[idx].value - (std * stdDev)
        });
    }

    return { upper, middle: sma, lower };
}

// ============================================================================
// FORMATAGE DES DONNÉES
// ============================================================================

/**
 * Convertit les données API en format Lightweight Charts
 * @param {Array} apiData - Données de l'API
 * @param {string} valueField - Champ valeur
 * @returns {Array} Données formatées
 */
export function formatChartData(apiData, valueField = 'close') {
    if (!Array.isArray(apiData)) return [];

    return apiData
        .filter(item => item && item.date && item[valueField] !== undefined)
        .map(item => ({
            time: item.date,
            value: parseFloat(item[valueField])
        }))
        .sort((a, b) => new Date(a.time) - new Date(b.time));
}

/**
 * Convertit les données OHLC en format Lightweight Charts
 * @param {Array} apiData - Données OHLC
 * @returns {Array} Données formatées
 */
export function formatCandlestickData(apiData) {
    if (!Array.isArray(apiData)) return [];

    return apiData
        .filter(item => item && item.date)
        .map(item => ({
            time: item.date,
            open: parseFloat(item.open),
            high: parseFloat(item.high),
            low: parseFloat(item.low),
            close: parseFloat(item.close)
        }))
        .sort((a, b) => new Date(a.time) - new Date(b.time));
}

// ============================================================================
// GÉNÉRATION DE DONNÉES FALLBACK
// ============================================================================

/**
 * Génère des données de fallback pour les graphiques
 * @param {number} days - Nombre de jours
 * @param {number} baseValue - Valeur de base
 * @param {number} volatility - Volatilité (%)
 * @returns {Array} Données générées
 */
export function generateFallbackData(days = 180, baseValue = 7500, volatility = 2) {
    const data = [];
    const now = new Date();
    let value = baseValue;

    for (let i = days; i >= 0; i--) {
        const date = new Date(now);
        date.setDate(date.getDate() - i);

        // Skip weekends
        if (date.getDay() === 0 || date.getDay() === 6) continue;

        // Random walk
        const change = (Math.random() - 0.5) * 2 * (baseValue * volatility / 100);
        value = Math.max(value + change, baseValue * 0.5);

        data.push({
            time: date.toISOString().split('T')[0],
            value: Math.round(value * 100) / 100
        });
    }

    return data;
}
