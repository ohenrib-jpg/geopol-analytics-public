"""
Routes Flask pour le suivi boursier personnalisé
Gestion des portfolios sectoriels personnalisés (max 4 secteurs, 5 valeurs/secteur)
"""

from flask import Blueprint, jsonify, request
import logging
from datetime import datetime
import json
import sqlite3 # Import sqlite3 for database operations

from Flask.context import AppContext # Added for ctx
from Flask.utils.access import login_quota, login_required_json, superadmin_required

logger = logging.getLogger(__name__)


def create_stocks_portfolio_blueprint(ctx: AppContext): # Changed function signature
    """Crée le blueprint pour le suivi boursier personnalisé"""

    stocks_bp = Blueprint('stocks_portfolio', __name__, url_prefix='/api/stocks')

    # Helper function to get database connection
    def get_db_connection():
        # Directly use economic_db_manager from ctx
        return ctx.economic_db_manager.get_connection()

    # =========================================================================
    # INDICATEURS FIXES (VIX, Or, Pétrole, Uranium)
    # =========================================================================

    @stocks_bp.route('/fixed-indicators', methods=['GET'])
    def get_fixed_indicators():
        """Récupère les indicateurs fixes: VIX, Or, Pétrole, Uranium, Platine, Argent, Nickel, Cuivre"""
        try:
            # Symboles des indicateurs fixes avec noms personnalisés
            symbols = {
                'vix': ('^VIX', 'Volatilité (VIX)'),
                'gold': ('GC=F', 'Or'),
                'oil': ('CL=F', 'Pétrole WTI'),
                'uranium': ('URA', 'Uranium ETF'),
                'platinum': ('PL=F', 'Platine'),
                'silver': ('SI=F', 'Argent'),
                'nickel': ('NI=F', 'Nickel'),
                'copper': ('HG=F', 'Cuivre')
            }

            result = {}

            for key, (symbol, name) in symbols.items():
                try:
                    # Utiliser yfinance_connector injecté
                    data = ctx.yfinance_connector.get_index_data(symbol) # Assumant que cela retourne un dict avec 'success'
                    if data and data.get('success'):
                        current_price = data['current_price']
                        change_percent = data['change_percent']

                        result[key] = {
                            'symbol': symbol,
                            'name': name,
                            'price': float(current_price),
                            'change': float(current_price - (current_price / (1 + change_percent/100))) if change_percent is not None else 0.0, # Approximate change
                            'changePercent': float(change_percent),
                            'timestamp': datetime.utcnow().isoformat()
                        }
                    else:
                        result[key] = None

                except Exception as e:
                    logger.warning(f"[WARN] Erreur récupération {symbol} via yfinance_connector: {e}")
                    result[key] = None

            return jsonify({
                'success': True,
                **result
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur indicateurs fixes: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    # =========================================================================
    # GESTION DES SECTEURS PERSONNALISÉS
    # =========================================================================

    @stocks_bp.route('/portfolios/sectors', methods=['GET'])
    def get_sectors():
        """Liste tous les secteurs configurés par l'utilisateur"""
        try:
            conn = get_db_connection()
            cursor = conn.cursor()

            cursor.execute('''
                SELECT id, sector_name, sector_order, stock_symbols, created_at, updated_at
                FROM user_stock_portfolios
                ORDER BY sector_order ASC
            ''')

            rows = cursor.fetchall()
            conn.close()

            sectors = []
            for row in rows:
                sectors.append({
                    'id': row[0],
                    'sector_name': row[1],
                    'sector_order': row[2],
                    'stock_symbols': json.loads(row[3]) if row[3] else [], # Parse JSON string
                    'created_at': row[4],
                    'updated_at': row[5]
                })

            return jsonify({
                'success': True,
                'sectors': sectors,
                'count': len(sectors)
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur récupération secteurs: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @stocks_bp.route('/portfolios/sectors', methods=['POST'])
    @login_required_json
    def create_sector():
        """Crée un nouveau secteur (max 4)"""
        try:
            data = request.json
            sector_name = data.get('sector_name')
            stock_symbols = json.dumps(data.get('stock_symbols', [])) # Ensure it's stored as JSON string

            if not sector_name:
                return jsonify({
                    'success': False,
                    'error': 'Le nom du secteur est requis'
                }), 400

            # Vérifier le nombre de secteurs existants
            conn = get_db_connection()
            cursor = conn.cursor()

            cursor.execute('SELECT COUNT(*) FROM user_stock_portfolios')
            count = cursor.fetchone()[0]

            if count >= 4:
                conn.close()
                return jsonify({
                    'success': False,
                    'error': 'Maximum 4 secteurs autorisés'
                }), 400

            # Déterminer l'ordre du nouveau secteur
            cursor.execute('SELECT COALESCE(MAX(sector_order), 0) FROM user_stock_portfolios')
            max_order = cursor.fetchone()[0]
            new_order = max_order + 1

            # Insérer le nouveau secteur
            now = datetime.utcnow().isoformat()

            cursor.execute('''
                INSERT INTO user_stock_portfolios
                (user_id, sector_name, sector_order, stock_symbols, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (1, sector_name, new_order, stock_symbols, now, now))

            conn.commit()
            sector_id = cursor.lastrowid
            conn.close()

            logger.info(f"[OK] Secteur créé: {sector_name} (ID: {sector_id})")

            return jsonify({
                'success': True,
                'sector_id': sector_id,
                'message': 'Secteur créé avec succès'
            }), 201

        except Exception as e:
            logger.error(f"[ERROR] Erreur création secteur: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @stocks_bp.route('/portfolios/sectors/<int:sector_id>', methods=['PUT'])
    @login_required_json
    def update_sector(sector_id):
        """Met à jour un secteur existant"""
        try:
            data = request.json
            sector_name = data.get('sector_name')
            stock_symbols = json.dumps(data.get('stock_symbols', [])) # Ensure it's stored as JSON string

            if not sector_name:
                return jsonify({
                    'success': False,
                    'error': 'Le nom du secteur est requis'
                }), 400

            conn = get_db_connection()
            cursor = conn.cursor()

            now = datetime.utcnow().isoformat()

            cursor.execute('''
                UPDATE user_stock_portfolios
                SET sector_name = ?, stock_symbols = ?, updated_at = ?
                WHERE id = ?
            ''', (sector_name, stock_symbols, now, sector_id))

            conn.commit()
            conn.close()

            logger.info(f"[OK] Secteur mis à jour: {sector_name} (ID: {sector_id})")

            return jsonify({
                'success': True,
                'message': 'Secteur mis à jour avec succès'
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur mise à jour secteur: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @stocks_bp.route('/portfolios/sectors/<int:sector_id>', methods=['DELETE'])
    @superadmin_required
    def delete_sector(sector_id):
        """Supprime un secteur"""
        try:
            conn = get_db_connection()
            cursor = conn.cursor()

            cursor.execute('DELETE FROM user_stock_portfolios WHERE id = ?', (sector_id,))

            conn.commit()
            conn.close()

            logger.info(f"[OK] Secteur supprimé (ID: {sector_id})")

            return jsonify({
                'success': True,
                'message': 'Secteur supprimé avec succès'
            })
            
        except Exception as e:
            logger.error(f"Erreur suppression secteur: {e}")
            return jsonify({'error': str(e)}), 500

    # =========================================================================
    # DONNÉES BOURSIÈRES (yFinance)
    # =========================================================================

    @stocks_bp.route('/quote/<symbol>', methods=['GET'])
    def get_quote(symbol):
        """Récupère le prix d'une valeur boursière"""
        try:
            # Utiliser yfinance_connector injecté
            data = ctx.yfinance_connector.get_index_data(symbol)
            if data and data.get('success'):
                return jsonify({
                    'success': True,
                    'symbol': symbol.upper(),
                    'name': data.get('name', symbol),
                    'price': float(data['current_price']),
                    'change': float(data['current_price'] - (data['current_price'] / (1 + data['change_percent']/100))) if data['change_percent'] is not None else 0.0, # Approximate change
                    'changePercent': float(data['change_percent']),
                    'volume': data.get('volume', 0), # yfinance_connector may not return volume
                    'marketCap': None, # yfinance_connector may not return marketCap directly for all types
                    'timestamp': datetime.utcnow().isoformat()
                }), 200
            else:
                return jsonify({
                    'success': False,
                    'error': f'Aucune donnée pour {symbol} via yfinance_connector'
                }), 404

        except Exception as e:
            logger.error(f"[ERROR] Erreur quote {symbol}: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @stocks_bp.route('/quotes/multiple', methods=['POST'])
    @login_quota('query')
    def get_multiple_quotes():
        """Récupère les prix de plusieurs valeurs"""
        try:
            data = request.json
            symbols = data.get('symbols', [])

            if not symbols:
                return jsonify({
                    'success': False,
                    'error': 'Liste de symboles requise'
                }), 400

            quotes = []

            for symbol in symbols:
                try:
                    # Utiliser yfinance_connector injecté
                    data = ctx.yfinance_connector.get_index_data(symbol)
                    if data and data.get('success'):
                        quotes.append({
                            'symbol': symbol.upper(),
                            'name': data.get('name', symbol),
                            'price': float(data['current_price']),
                            'change': float(data['current_price'] - (data['current_price'] / (1 + data['change_percent']/100))) if data['change_percent'] is not None else 0.0,
                            'changePercent': float(data['change_percent']),
                            'volume': data.get('volume', 0)
                        })

                except Exception as e:
                    logger.warning(f"[WARN] Erreur {symbol} via yfinance_connector: {e}")
                    quotes.append({
                        'symbol': symbol.upper(),
                        'name': symbol,
                        'price': 0,
                        'change': 0,
                        'changePercent': 0,
                        'error': str(e)
                    })

            return jsonify({
                'success': True,
                'quotes': quotes,
                'count': len(quotes)
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur quotes multiples: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    # =========================================================================
    # ALERTES BOURSIÈRES : retirées (audit alertes, 7 octobre 2026). /api/stocks/alerts enregistrait des alertes dans une table
    # que le code vivant ne crée pas, sans propriétaire, sans aucun évaluateur ni notification (« Alerte créée avec succès »
    # pour une alerte qui ne se déclenchait jamais), et listait publiquement les alertes de tous. Les alertes de cours
    # se créent dans le système d'alertes de compte : /economic/api/alerts.
    # =========================================================================

    # =========================================================================
    # HEALTH CHECK
    # =========================================================================

    @stocks_bp.route('/health', methods=['GET'])
    def health_check():
        """Vérification de l'état du service"""
        return jsonify({
            'success': True,
            'service': 'Stocks Portfolio API',
            'status': 'operational',
            'features': [
                'Fixed Indicators (VIX, Gold, Oil, Uranium)',
                'Custom Sectors (max 4)',
                'Stock Quotes (yFinance)',
                'Stock Alerts Integration'
            ]
        }), 200

    return stocks_bp