"""
Routes API pour Dashboard Marchés 3 Zones (Europe | USA | Asie)
Paramétrage utilisateur + Intégration RAG
"""

from flask import Blueprint, jsonify, request
import logging
import sqlite3
import json
from datetime import datetime
from typing import Dict, Any

# Imports modules
from yfinance_connector import YFinanceConnector
from akshare_connector import akshare_connector
from technical_indicators import tech_indicators, signal_generator
from rag_market_data_exporter import rag_market_exporter
from Flask.config import Config
DB_PATH = Config.DB_PATH

logger = logging.getLogger(__name__)

# Blueprint
markets_dashboard_bp = Blueprint('markets_dashboard', __name__, url_prefix='/api/markets-dashboard')


# ============================================================================
# ROUTE 1 : Vue Comparative 3 Zones
# ============================================================================

@markets_dashboard_bp.route('/comparison', methods=['GET'])
def get_markets_comparison():
    """
    Récupère les données comparatives des 3 zones géographiques
    avec indicateurs techniques et signaux

    Query params:
        - period: 1mo, 3mo, 6mo, 1y (défaut: 6mo)
        - indicators: rsi,macd,sma (défaut: tous)
    """
    try:
        period = request.args.get('period', '6mo')
        indicators_param = request.args.get('indicators', 'all')

        # Récupérer préférences utilisateur
        prefs = _get_user_preferences()

        # Récupérer instruments par zone
        instruments_europe = _get_zone_instruments('europe')
        instruments_usa = _get_zone_instruments('usa')
        instruments_asia = _get_zone_instruments('asia')

        # Collecter données avec indicateurs techniques
        europe_data = _collect_zone_data(instruments_europe, 'europe', period, prefs)
        usa_data = _collect_zone_data(instruments_usa, 'usa', period, prefs)
        asia_data = _collect_zone_data(instruments_asia, 'asia', period, prefs)

        # Créer snapshot RAG
        snapshot_id = rag_market_exporter.create_market_snapshot(
            europe_data,
            usa_data,
            asia_data
        )

        # Exporter vers RAG si activé
        if prefs.get('enable_rag_export', True):
            rag_market_exporter.export_to_rag(snapshot_id)

        return jsonify({
            'success': True,
            'timestamp': datetime.now().isoformat(),
            'period': period,
            'zones': {
                'europe': europe_data,
                'usa': usa_data,
                'asia': asia_data
            },
            'snapshot_id': snapshot_id
        })

    except Exception as e:
        logger.error(f"Error in markets comparison: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


# ============================================================================
# ROUTE 2 : Préférences Utilisateur
# ============================================================================

@markets_dashboard_bp.route('/preferences', methods=['GET'])
def get_user_preferences():
    """Récupère les préférences utilisateur"""
    try:
        prefs = _get_user_preferences()
        return jsonify({
            'success': True,
            'preferences': prefs
        })

    except Exception as e:
        logger.error(f"Error getting preferences: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@markets_dashboard_bp.route('/preferences', methods=['PUT'])
def update_user_preferences():
    """Met à jour les préférences utilisateur"""
    try:
        data = request.get_json()

        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        # Construire requête UPDATE dynamique
        fields = []
        values = []

        allowed_fields = [
            'show_rsi', 'show_macd', 'show_sma', 'show_ema',
            'show_bollinger', 'show_stochastic', 'show_atr',
            'rsi_period', 'macd_fast', 'macd_slow', 'macd_signal', 'sma_periods',
            'show_buy_signals', 'show_sell_signals', 'signal_strength_threshold',
            'show_europe', 'show_usa', 'show_asia',
            'chart_type', 'chart_period',
            'auto_refresh_enabled', 'refresh_interval',
            'enable_rag_export', 'rag_export_frequency'
        ]

        for field in allowed_fields:
            if field in data:
                fields.append(f"{field} = ?")
                values.append(data[field])

        if not fields:
            return jsonify({'success': False, 'error': 'No valid fields to update'}), 400

        fields.append("updated_at = ?")
        values.append(datetime.now().isoformat())
        values.append('default_user')

        query = f"UPDATE user_market_preferences SET {', '.join(fields)} WHERE user_id = ?"
        cursor.execute(query, values)
        conn.commit()
        conn.close()

        logger.info(f"User preferences updated: {len(fields)-1} fields")

        return jsonify({'success': True, 'updated_fields': len(fields)-1})

    except Exception as e:
        logger.error(f"Error updating preferences: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


# ============================================================================
# ROUTE 3 : Instruments Personnalisés
# ============================================================================

@markets_dashboard_bp.route('/instruments', methods=['GET'])
def get_custom_instruments():
    """Liste tous les instruments personnalisés"""
    try:
        zone = request.args.get('zone')  # Filtre optionnel par zone

        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        if zone:
            cursor.execute('''
                SELECT id, symbol, name, type, exchange, zone, data_source,
                       source_symbol, display_order, is_active, show_in_comparison
                FROM custom_market_instruments
                WHERE user_id = ? AND zone = ? AND is_active = 1
                ORDER BY display_order, name
            ''', ('default_user', zone))
        else:
            cursor.execute('''
                SELECT id, symbol, name, type, exchange, zone, data_source,
                       source_symbol, display_order, is_active, show_in_comparison
                FROM custom_market_instruments
                WHERE user_id = ? AND is_active = 1
                ORDER BY zone, display_order, name
            ''', ('default_user',))

        rows = cursor.fetchall()
        conn.close()

        instruments = []
        for row in rows:
            instruments.append({
                'id': row[0],
                'symbol': row[1],
                'name': row[2],
                'type': row[3],
                'exchange': row[4],
                'zone': row[5],
                'data_source': row[6],
                'source_symbol': row[7],
                'display_order': row[8],
                'is_active': bool(row[9]),
                'show_in_comparison': bool(row[10])
            })

        return jsonify({
            'success': True,
            'instruments': instruments,
            'count': len(instruments)
        })

    except Exception as e:
        logger.error(f"Error getting instruments: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@markets_dashboard_bp.route('/instruments', methods=['POST'])
def add_custom_instrument():
    """Ajoute un instrument personnalisé (ETF, action, indice)"""
    try:
        data = request.get_json()

        # Validation
        required = ['symbol', 'name', 'type', 'exchange', 'zone', 'data_source', 'source_symbol']
        if not all(field in data for field in required):
            return jsonify({'success': False, 'error': 'Champs manquants'}), 400

        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        cursor.execute('''
            INSERT INTO custom_market_instruments
            (user_id, symbol, name, type, exchange, zone, data_source, source_symbol,
             description, sector, industry, country)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            'default_user',
            data['symbol'],
            data['name'],
            data['type'],
            data['exchange'],
            data['zone'],
            data['data_source'],
            data['source_symbol'],
            data.get('description'),
            data.get('sector'),
            data.get('industry'),
            data.get('country')
        ))

        instrument_id = cursor.lastrowid
        conn.commit()
        conn.close()

        logger.info(f"Custom instrument added: {data['symbol']} (ID: {instrument_id})")

        return jsonify({
            'success': True,
            'id': instrument_id,
            'symbol': data['symbol']
        })

    except Exception as e:
        logger.error(f"Error adding instrument: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@markets_dashboard_bp.route('/instruments/<int:instrument_id>', methods=['DELETE'])
def delete_custom_instrument(instrument_id):
    """Supprime (désactive) un instrument personnalisé"""
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        # Soft delete
        cursor.execute('''
            UPDATE custom_market_instruments
            SET is_active = 0, last_updated = ?
            WHERE id = ? AND user_id = ?
        ''', (datetime.now().isoformat(), instrument_id, 'default_user'))

        conn.commit()

        if cursor.rowcount == 0:
            conn.close()
            return jsonify({'success': False, 'error': 'Instrument non trouvé'}), 404

        conn.close()

        logger.info(f"Instrument {instrument_id} désactivé")

        return jsonify({'success': True})

    except Exception as e:
        logger.error(f"Error deleting instrument: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


# ============================================================================
# ROUTE 4 : Export RAG
# ============================================================================

@markets_dashboard_bp.route('/rag-export', methods=['POST'])
def trigger_rag_export():
    """Force un export manuel vers le RAG"""
    try:
        # Créer un snapshot immédiat
        instruments_europe = _get_zone_instruments('europe')
        instruments_usa = _get_zone_instruments('usa')
        instruments_asia = _get_zone_instruments('asia')

        prefs = _get_user_preferences()

        europe_data = _collect_zone_data(instruments_europe, 'europe', '1mo', prefs)
        usa_data = _collect_zone_data(instruments_usa, 'usa', '1mo', prefs)
        asia_data = _collect_zone_data(instruments_asia, 'asia', '1mo', prefs)

        snapshot_id = rag_market_exporter.create_market_snapshot(
            europe_data, usa_data, asia_data
        )

        # Exporter vers RAG
        rag_data = rag_market_exporter.export_to_rag(snapshot_id)

        return jsonify({
            'success': True,
            'snapshot_id': snapshot_id,
            'exported': bool(rag_data),
            'context_preview': rag_data.get('context', '')[:200] if rag_data else None
        })

    except Exception as e:
        logger.error(f"Error triggering RAG export: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@markets_dashboard_bp.route('/rag-latest', methods=['GET'])
def get_latest_rag_export():
    """Récupère le dernier export RAG"""
    try:
        rag_data = rag_market_exporter.get_latest_export()

        if not rag_data:
            return jsonify({
                'success': False,
                'error': 'Aucun export RAG disponible'
            }), 404

        return jsonify({
            'success': True,
            'data': rag_data
        })

    except Exception as e:
        logger.error(f"Error getting latest RAG export: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


# ============================================================================
# FONCTIONS UTILITAIRES
# ============================================================================

def _get_user_preferences() -> Dict[str, Any]:
    """Récupère les préférences utilisateur"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    cursor.execute('SELECT * FROM user_market_preferences WHERE user_id = ?', ('default_user',))
    row = cursor.fetchone()
    conn.close()

    if not row:
        return {}

    # Convertir en dict
    columns = [desc[0] for desc in cursor.description]
    return dict(zip(columns, row))


def _get_zone_instruments(zone: str) -> list:
    """Récupère les instruments d'une zone"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    cursor.execute('''
        SELECT symbol, name, type, exchange, data_source, source_symbol, show_in_comparison
        FROM custom_market_instruments
        WHERE zone = ? AND is_active = 1
        ORDER BY display_order, name
    ''', (zone,))

    rows = cursor.fetchall()
    conn.close()

    instruments = []
    for row in rows:
        instruments.append({
            'symbol': row[0],
            'name': row[1],
            'type': row[2],
            'exchange': row[3],
            'data_source': row[4],
            'source_symbol': row[5],
            'show_in_comparison': bool(row[6])
        })

    return instruments


def _collect_zone_data(instruments: list, zone: str, period: str,
                       prefs: Dict[str, Any]) -> Dict[str, Any]:
    """
    Collecte les données d'une zone avec indicateurs techniques

    Args:
        instruments: Liste des instruments de la zone
        zone: Nom de la zone
        period: Période des données
        prefs: Préférences utilisateur

    Returns:
        Dict avec données enrichies
    """
    zone_data = {
        'zone': zone,
        'instruments': [],
        'timestamp': datetime.now().isoformat()
    }

    for instrument in instruments:
        try:
            # Récupérer données selon la source
            if instrument['data_source'] == 'yfinance':
                # Utiliser l'orchestrateur si disponible
                try:
                    from flask import current_app
                    orchestrator = current_app.config.get('market_orchestrator')
                except Exception:
                    orchestrator = None

                if orchestrator:
                    hist_result = orchestrator.get_historical_data(
                        instrument['source_symbol'], period=period, module='routes')
                    hist = hist_result.get('data') if hist_result and hist_result.get('success') else None
                else:
                    yf = YFinanceConnector()
                    hist_result = yf.get_historical_data(instrument['source_symbol'], period=period)
                    hist = hist_result.get('data') if hist_result and hist_result.get('success') else None

            elif instrument['data_source'] == 'akshare':
                hist = akshare_connector.get_historical_data(instrument['source_symbol'], days=180)

            else:
                logger.warning(f"Unsupported data source: {instrument['data_source']}")
                continue

            if hist is None or len(hist) < 20:
                logger.warning(f"Insufficient data for {instrument['symbol']}")
                continue

            # Calculer indicateurs techniques
            hist_with_indicators = tech_indicators.calculate_all_indicators(hist)

            # Générer signaux
            signals = signal_generator.generate_combined_signals(hist_with_indicators)

            # Extraire dernières valeurs
            latest = hist_with_indicators.iloc[-1]

            instrument_data = {
                **instrument,
                'current_price': float(latest['close']),
                'indicators': {
                    'RSI_14': float(latest.get('RSI_14', 0)) if prefs.get('show_rsi', True) else None,
                    'MACD': float(latest.get('MACD', 0)) if prefs.get('show_macd', True) else None,
                    'SMA_20': float(latest.get('SMA_20', 0)) if prefs.get('show_sma', True) else None,
                    'SMA_50': float(latest.get('SMA_50', 0)) if prefs.get('show_sma', True) else None,
                },
                'signal': signals,
                'timestamp': datetime.now().isoformat()
            }

            zone_data['instruments'].append(instrument_data)

        except Exception as e:
            logger.error(f"Error collecting data for {instrument['symbol']}: {e}")
            continue

    return zone_data


def init_markets_dashboard_routes(app):
    """Initialise les routes du dashboard marchés"""
    app.register_blueprint(markets_dashboard_bp)
    logger.info("Routes Markets Dashboard enregistrées")
    logger.info("   • GET /api/markets-dashboard/comparison")
    logger.info("   • GET/PUT /api/markets-dashboard/preferences")
    logger.info("   • GET/POST/DELETE /api/markets-dashboard/instruments")
    logger.info("   • POST /api/markets-dashboard/rag-export")
    logger.info("   • GET /api/markets-dashboard/rag-latest")
