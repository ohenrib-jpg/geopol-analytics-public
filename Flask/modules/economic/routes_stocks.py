"""
Routes pour les actions (stocks).
"""
from flask import Blueprint, jsonify, request
from Flask.context import AppContext
import logging
from datetime import datetime, timedelta
import sqlite3 # Import sqlite3 for database operations
import os # Import os for path operations
from Flask.utils.access import superadmin_required

logger = logging.getLogger(__name__)

def create_stocks_blueprint(ctx: AppContext) -> Blueprint:
    """Crée le blueprint pour les actions."""
    stock_bp = Blueprint('economic_stocks', __name__, url_prefix='/api/stocks')

    # Configuration par défaut (peut être déplacée vers un config global si nécessaire)
    DEFAULT_INDICATORS = [
        {'symbol': 'SPY', 'name': 'S&P 500 ETF'},
        {'symbol': 'TLT', 'name': '20+ Year Treasury Bond ETF'},
        {'symbol': 'GLD', 'name': 'Gold ETF'}
    ]
    
    VIX_SYMBOL = '^VIX'

    # Helper function to get database connection
    def get_db_connection():
        # Directly use economic_db_manager from ctx
        return ctx.economic_db_manager.get_connection()

    @stock_bp.route('/config', methods=['GET'])
    def get_stock_config():
        try:
            # Récupérer les indicateurs systémiques avec données actuelles
            system_indicators = []
            for indicator in DEFAULT_INDICATORS:
                try:
                    # Utiliser yfinance_connector injecté
                    data = ctx.yfinance_connector.get_index_data(indicator['symbol'])
                    if data and data.get('success'):
                        system_indicators.append({
                            **indicator,
                            'current_price': float(data['current_price']),
                            'current_change': float(data['change_percent'])
                        })
                    else:
                        system_indicators.append({
                            **indicator,
                            'current_price': 0,
                            'current_change': 0
                        })
                except Exception as e:
                    logger.warning(f"Erreur récupération {indicator['symbol']} via yfinance_connector: {e}")
                    system_indicators.append({
                        **indicator,
                        'current_price': 0,
                        'current_change': 0
                    })
            
            # Récupérer les valeurs utilisateur
            conn = get_db_connection()
            cur = conn.cursor()
            cur.execute("""
                SELECT symbol, name FROM user_stock_monitors 
                WHERE active = 1 ORDER BY created_at
            """)
            user_stocks = [{'symbol': row[0], 'name': row[1]} for row in cur.fetchall()]
            conn.close()
            
            return jsonify({
                'system_indicators': system_indicators,
                'user_stocks': user_stocks,
                'max_user_stocks': 5,
                'vix_symbol': VIX_SYMBOL
            })
            
        except Exception as e:
            logger.error(f"Erreur config boursière: {e}")
            return jsonify({'error': str(e)}), 500
    
    @stock_bp.route('/current', methods=['GET'])
    def get_current_stock_data():
        try:
            # Données des indicateurs systémiques
            system_data = []
            for indicator in DEFAULT_INDICATORS:
                try:
                    # Utiliser yfinance_connector injecté
                    data = ctx.yfinance_connector.get_index_data(indicator['symbol'])
                    if data and data.get('success'):
                        system_data.append({
                            'symbol': indicator['symbol'],
                            'name': indicator['name'],
                            'price': float(data['current_price']),
                            'change': float(data['change_percent'])
                        })
                    else:
                        system_data.append({
                            'symbol': indicator['symbol'],
                            'name': indicator['name'],
                            'price': 0,
                            'change': 0
                        })
                except Exception as e:
                    logger.warning(f"Erreur données {indicator['symbol']} via yfinance_connector: {e}")
                    system_data.append({
                        'symbol': indicator['symbol'],
                        'name': indicator['name'],
                        'price': 0,
                        'change': 0
                    })
            
            # Données VIX
            try:
                # Utiliser yfinance_connector injecté
                vix_data = ctx.yfinance_connector.get_index_data(VIX_SYMBOL)
                if vix_data and vix_data.get('success'):
                    vix_value = float(vix_data['current_price'])
                    # Classification du niveau de volatilité
                    if vix_value > 30:
                        vix_level = 'high'
                        vix_desc = 'Volatilité élevée - marché stressé'
                    elif vix_value > 20:
                        vix_level = 'medium'
                        vix_desc = 'Volatilité modérée'
                    else:
                        vix_level = 'low'
                        vix_desc = 'Volatilité faible - marché calme'
                else:
                    vix_value = 0
                    vix_level = 'unknown'
                    vix_desc = 'Données non disponibles'
                    
            except Exception as e:
                logger.warning(f"Erreur VIX via yfinance_connector: {e}")
                vix_value = 0
                vix_level = 'unknown'
                vix_desc = 'Données non disponibles'
            
            # Données utilisateur
            conn = get_db_connection()
            cur = conn.cursor()
            cur.execute("""
                SELECT symbol, name FROM user_stock_monitors 
                WHERE active = 1 ORDER BY created_at
            """)
            user_symbols = [row[0] for row in cur.fetchall()]
            conn.close()
            
            user_data = []
            for symbol in user_symbols:
                try:
                    # Utiliser yfinance_connector injecté
                    data = ctx.yfinance_connector.get_index_data(symbol)
                    if data and data.get('success'):
                        price = float(data['current_price'])
                        change = float(data['change_percent'])
                        name = data['name']
                    else:
                        price = 0
                        change = 0
                        name = symbol # Fallback to symbol if name not available
                    
                    user_data.append({
                        'symbol': symbol,
                        'name': name,
                        'price': price,
                        'change': change
                    })
                except Exception as e:
                    logger.warning(f"Erreur données utilisateur {symbol} via yfinance_connector: {e}")
                    user_data.append({
                        'symbol': symbol,
                        'name': symbol,
                        'price': 0,
                        'change': 0
                    })
            
            return jsonify({
                'timestamp': datetime.utcnow().isoformat(),
                'indicators': {
                    'system': system_data,
                    'vix': {
                        'symbol': VIX_SYMBOL,
                        'value': vix_value,
                        'level': vix_level,
                        'description': vix_desc
                    },
                    'user': user_data
                }
            })
            
        except Exception as e:
            logger.error(f"Erreur données boursières: {e}")
            return jsonify({'error': str(e)}), 500
    
    @stock_bp.route('/user-stocks', methods=['GET', 'POST'])
    @superadmin_required(methods=('POST',))
    def manage_user_stocks():
        try:
            if request.method == 'GET':
                conn = get_db_connection()
                cur = conn.cursor()
                cur.execute("""
                    SELECT symbol, name, created_at FROM user_stock_monitors 
                    WHERE active = 1 ORDER BY created_at
                """)
                stocks = [{'symbol': row[0], 'name': row[1], 'created_at': row[2]} 
                         for row in cur.fetchall()]
                conn.close()
                
                return jsonify({'stocks': stocks})
            
            else:  # POST
                data = request.get_json()
                symbol = data.get('symbol', '').upper()
                name = data.get('name', '')
                
                if not symbol:
                    return jsonify({'error': 'Symbole requis'}), 400
                
                # Vérifier si le symbole existe
                try:
                    # Utiliser yfinance_connector injecté
                    ticker_data = ctx.yfinance_connector.get_index_data(symbol)
                    if ticker_data and ticker_data.get('success'):
                        if not name:
                            name = ticker_data.get('name', symbol)
                    else:
                        return jsonify({'error': f'Symbole invalide ou non trouvé via yFinance: {symbol}'}), 400
                except Exception as e:
                    return jsonify({'error': f'Symbole invalide: {e}'}), 400
                
                # Vérifier la limite (5 valeurs max)
                conn = get_db_connection()
                cur = conn.cursor()
                cur.execute("SELECT COUNT(*) FROM user_stock_monitors WHERE active = 1")
                count = cur.fetchone()[0]
                
                if count >= 5:
                    conn.close()
                    return jsonify({'error': 'Limite de 5 valeurs atteinte'}), 400
                
                # Ajouter ou réactiver
                cur.execute("""
                    INSERT INTO user_stock_monitors (symbol, name)
                    VALUES (?, ?)
                    ON CONFLICT(symbol) DO UPDATE SET
                        active = 1,
                        name = excluded.name
                """, (symbol, name))
                
                conn.commit()
                conn.close()
                
                return jsonify({
                    'success': True,
                    'message': f'Valeur {symbol} ajoutée'
                })
                
        except Exception as e:
            logger.error(f"Erreur gestion valeurs utilisateur: {e}")
            return jsonify({'error': str(e)}), 500
    
    @stock_bp.route('/user-stocks/<symbol>', methods=['DELETE'])
    @superadmin_required
    def remove_user_stock(symbol):
        """Supprime une valeur boursière utilisateur"""
        try:
            conn = get_db_connection()
            cur = conn.cursor()
            cur.execute("""
                UPDATE user_stock_monitors 
                SET active = 0 
                WHERE symbol = ?
            """, (symbol.upper(),))
            
            if cur.rowcount == 0:
                conn.close()
                return jsonify({'error': 'Valeur non trouvée'}), 404
            
            conn.commit()
            conn.close()
            
            return jsonify({
                'success': True,
                'message': f'Valeur {symbol} supprimée'
            })
            
        except Exception as e:
            logger.error(f"Erreur suppression valeur {symbol}: {e}")
            return jsonify({'error': str(e)}), 500
            
    return stock_bp
