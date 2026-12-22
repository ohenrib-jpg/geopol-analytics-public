"""
Routes API pour les commodités du module Économique.
"""
from flask import Blueprint, jsonify, request
from Flask.context import AppContext
import logging

logger = logging.getLogger(__name__)

def create_commodities_blueprint(ctx: AppContext) -> Blueprint:
    """Crée le blueprint pour les routes des commodités."""
    api_bp = Blueprint('api_commodities', __name__, url_prefix='/api/commodities')

    @api_bp.route('/')
    def get_all_commodities():
        try:
            force_refresh = request.args.get('force_refresh', 'false').lower() == 'true'

            if not ctx.commodity_service:
                return jsonify({'success': False, 'error': 'Service Commodity non initialisé'}), 503

            commodities = ctx.commodity_service.get_all_commodities(force_refresh=force_refresh, cache_only=not force_refresh)

            return jsonify({
                'success': True,
                'data': commodities,
                'count': len(commodities),
                'categories': {
                    'metaux_precieux': len([c for c in commodities if c.get('category') == 'metaux_precieux']),
                    'energie': len([c for c in commodities if c.get('category') == 'energie']),
                    'metaux_industriels': len([c for c in commodities if c.get('category') == 'metaux_industriels']),
                    'etf_strategique': len([c for c in commodities if c.get('category') == 'etf_strategique'])
                }
            })

        except Exception as e:
            logger.error(f"[API] Erreur commodités: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/precious-metals')
    def get_precious_metals():
        try:
            force_refresh = request.args.get('force_refresh', 'false').lower() == 'true'

            if not ctx.commodity_service:
                return jsonify({'success': False, 'error': 'Service Commodity non initialisé'}), 503

            metals = ctx.commodity_service.get_precious_metals(force_refresh=force_refresh, cache_only=not force_refresh)

            return jsonify({
                'success': True,
                'data': metals,
                'count': len(metals)
            })

        except Exception as e:
            logger.error(f"[API] Erreur métaux précieux: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/energy')
    def get_energy_commodities():
        try:
            force_refresh = request.args.get('force_refresh', 'false').lower() == 'true'

            if not ctx.commodity_service:
                return jsonify({'success': False, 'error': 'Service Commodity non initialisé'}), 503

            energy = ctx.commodity_service.get_energy_commodities(force_refresh=force_refresh, cache_only=not force_refresh)

            return jsonify({
                'success': True,
                'data': energy,
                'count': len(energy)
            })

        except Exception as e:
            logger.error(f"[API] Erreur énergie: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/agricultural')
    def get_agricultural_commodities():
        try:
            force_refresh = request.args.get('force_refresh', 'false').lower() == 'true'

            if not ctx.commodity_service:
                return jsonify({'success': False, 'error': 'Service Commodity non initialisé'}), 503

            agricultural = ctx.commodity_service.get_agricultural_commodities(force_refresh=force_refresh, cache_only=not force_refresh)

            return jsonify({
                'success': True,
                'data': agricultural,
                'count': len(agricultural),
                'note': 'Données Alpha Vantage - Mise à jour mensuelle'
            })

        except Exception as e:
            logger.error(f"[API] Erreur agricole: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    # ============================================================
    # HISTORIQUE DES PRIX (via yFinance)
    # ============================================================

    # Symboles autorisés pour l'endpoint historique
    ALLOWED_HISTORY_SYMBOLS = {
        # Métaux précieux
        'GC=F', 'SI=F', 'PL=F', 'PA=F',
        # Énergie
        'CL=F', 'BZ=F', 'NG=F', 'URA',
        # Métaux industriels (NI=F, ZN=F, ALI=F délistés YF 2024)
        'HG=F',
        # ETFs stratégiques
        'LIT', 'REMX', 'BATT', 'COPX',
        # Matières agricoles
        'ZW=F', 'ZC=F', 'ZS=F', 'ZO=F', 'CC=F', 'KC=F', 'CT=F', 'SB=F',
    }

    VALID_PERIODS = {'1mo', '3mo', '6mo', '1y'}

    @api_bp.route('/history/<symbol>')
    def get_commodity_history(symbol):
        """Données historiques de prix pour une commodité.
        Query params: period (1mo, 3mo, 6mo, 1y) — défaut 1mo
        """
        try:
            if symbol not in ALLOWED_HISTORY_SYMBOLS:
                return jsonify({'success': False, 'error': f'Symbole non autorisé: {symbol}'}), 400

            period = request.args.get('period', '1mo')
            if period not in VALID_PERIODS:
                return jsonify({'success': False, 'error': f'Période invalide. Valeurs: {", ".join(sorted(VALID_PERIODS))}'}), 400

            yfinance = getattr(ctx, 'yfinance_connector', None)
            if not yfinance:
                return jsonify({'success': False, 'error': 'Connecteur yFinance non disponible'}), 503

            result = yfinance.get_historical_data(symbol, period=period)

            if result.get('success'):
                from datetime import datetime as _dt
                return jsonify({
                    'success': True,
                    'symbol': symbol,
                    'name': result.get('name', symbol),
                    'period': period,
                    'data': result.get('data', []),
                    'records': result.get('records', 0),
                    'timestamp': _dt.now().isoformat()
                })
            else:
                return jsonify({
                    'success': False,
                    'error': result.get('error', 'Données non disponibles')
                }), 404

        except Exception as e:
            logger.error(f"[API] Erreur historique {symbol}: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    # ============================================================
    # FUTURES CHINOISES (via AkShare)
    # ============================================================

    # Traduction à la volée des noms chinois → français/anglais
    # Appliquée au niveau route pour être indépendante du cache connecteur
    FUTURES_TRANSLATION = {
        'copper':            {'fr': 'Cuivre',              'en': 'Copper'},
        'aluminum':          {'fr': 'Aluminium',           'en': 'Aluminum'},
        'nickel':            {'fr': 'Nickel',              'en': 'Nickel'},
        'zinc':              {'fr': 'Zinc',                'en': 'Zinc'},
        'stainless':         {'fr': 'Acier inoxydable',    'en': 'Stainless Steel'},
        'tin':               {'fr': 'Étain',               'en': 'Tin'},
        'lead':              {'fr': 'Plomb',               'en': 'Lead'},
        'gold':              {'fr': 'Or',                  'en': 'Gold'},
        'silver':            {'fr': 'Argent',              'en': 'Silver'},
        'crude_oil':         {'fr': 'Pétrole brut',        'en': 'Crude Oil'},
        'coking_coal':       {'fr': 'Charbon à coke',      'en': 'Coking Coal'},
        'coke':              {'fr': 'Coke',                'en': 'Coke'},
        'rebar':             {'fr': 'Acier (barres)',      'en': 'Rebar'},
        'iron_ore':          {'fr': 'Minerai de fer',      'en': 'Iron Ore'},
        'glass':             {'fr': 'Verre',               'en': 'Glass'},
        'rubber':            {'fr': 'Caoutchouc',          'en': 'Rubber'},
        'pta':               {'fr': 'PTA',                 'en': 'PTA'},
        'soda_ash':          {'fr': 'Carbonate de sodium', 'en': 'Soda Ash'},
        'mn_silicon':        {'fr': 'Silico-manganèse',    'en': 'Manganese Silicon'},
        'ferrosilicon':      {'fr': 'Ferrosilicium',       'en': 'Ferrosilicon'},
        'lithium_carbonate': {'fr': 'Carbonate de lithium','en': 'Lithium Carbonate'},
        'soybean_meal':      {'fr': 'Tourteau de soja',    'en': 'Soybean Meal'},
        'soybean_oil':       {'fr': 'Huile de soja',       'en': 'Soybean Oil'},
        'rapeseed_oil':      {'fr': 'Huile de colza',      'en': 'Rapeseed Oil'},
        'cotton':            {'fr': 'Coton',               'en': 'Cotton'},
    }

    def _translate_future(data):
        """Applique la traduction FR/EN sur un résultat de future."""
        if not data or not data.get('success'):
            return data
        commodity = data.get('commodity', '')
        tr = FUTURES_TRANSLATION.get(commodity)
        if tr:
            data['name_zh'] = data.get('name_zh', data.get('name', ''))
            data['name'] = tr['fr']
            data['name_en'] = tr['en']
        return data

    @api_bp.route('/futures')
    def get_chinese_futures():
        """Tous les commodity futures chinois, optionnellement filtrés par catégorie.
        Query params: category (base_metals, precious_metals, energy, steel, industrial, tech_metals, agriculture)
        """
        try:
            akshare = getattr(ctx, 'akshare_connector', None)
            if not akshare:
                return jsonify({'success': False, 'error': 'AkShare non disponible'}), 503

            categories = request.args.getlist('category') or None
            data = akshare.get_all_commodity_futures(categories=categories)

            # Traduire tous les futures dans la réponse
            if data.get('futures'):
                data['futures'] = [_translate_future(f) for f in data['futures']]

            return jsonify(data)

        except Exception as e:
            logger.error(f"[API] Erreur futures chinoises: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/futures/<commodity>')
    def get_chinese_future(commodity):
        """Données d'un contrat à terme chinois spécifique (ex: copper, gold, iron_ore)."""
        try:
            akshare = getattr(ctx, 'akshare_connector', None)
            if not akshare:
                return jsonify({'success': False, 'error': 'AkShare non disponible'}), 503

            data = akshare.get_commodity_future(commodity)
            data = _translate_future(data)
            data['_translated'] = True
            return jsonify(data)

        except Exception as e:
            logger.error(f"[API] Erreur future {commodity}: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/futures/categories')
    def get_futures_categories():
        """Liste des catégories et commodités disponibles."""
        try:
            akshare = getattr(ctx, 'akshare_connector', None)
            if not akshare:
                return jsonify({'success': False, 'error': 'AkShare non disponible'}), 503

            from Flask.modules.economic.connectors.akshare import AKShareConnector
            by_category = {}
            for key, info in AKShareConnector.COMMODITY_FUTURES.items():
                cat = info['category']
                if cat not in by_category:
                    by_category[cat] = []
                by_category[cat].append({
                    'key': key,
                    'exchange': info['exchange'],
                    'unit': info['unit'],
                })

            return jsonify({
                'success': True,
                'categories': by_category,
                'total': len(AKShareConnector.COMMODITY_FUTURES)
            })

        except Exception as e:
            logger.error(f"[API] Erreur catégories futures: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    return api_bp
