"""
Routes pour les indicateurs économiques.
"""
from flask import Blueprint, jsonify, request
from Flask.context import AppContext
import logging
from datetime import datetime, timedelta
from Flask.utils.access import login_quota

logger = logging.getLogger(__name__)

def create_indicators_blueprint(ctx: AppContext) -> Blueprint:
    """Crée le blueprint pour les indicateurs."""
    api_bp = Blueprint('economic_api_indicators', __name__, url_prefix='/api/economic')

    # ==========================================
    # INDICATEURS FINANCIERS (YFINANCE)
    # ==========================================
    
    @api_bp.route('/financial/fetch', methods=['POST'])
    @login_quota('query')
    def fetch_financial():
        """Récupère des données financières"""
        try:
            data = request.get_json()
            symbols = data.get('symbols', [])
            period = data.get('period', '1mo')
            
            if not symbols:
                return jsonify({'success': False, 'error': 'Symboles manquants'}), 400
            
            results = ctx.economic_service.fetch_financial_data(symbols, period)
            
            return jsonify({
                'success': True,
                'data': results,
                'count': len(results)
            })
            
        except Exception as e:
            logger.error(f"[ERROR] Erreur fetch_financial: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500
    
    @api_bp.route('/financial/latest')
    def get_latest_financial():
        """Récupère les derniers indicateurs financiers"""
        try:
            limit = request.args.get('limit', 50, type=int)
            all_data = ctx.economic_service.get_all_indicators()
            data = []
            for category_indicators in all_data.values():
                data.extend(category_indicators)
            data = data[:limit]

            return jsonify({
                'success': True,
                'data': data,
                'count': len(data)
            })

        except Exception as e:
            logger.error(f"[ERROR] Erreur get_latest_financial: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500
    
    @api_bp.route('/indices')
    def get_major_indices():
        """Récupère les principaux indices boursiers"""
        try:
            configs = ctx.economic_service.get_indicators_by_category('indices')
            data = []
            for cfg in configs:
                indicator = ctx.economic_service.get_indicator_by_id(cfg['id'])
                if indicator:
                    data.append(indicator)

            return jsonify({
                'success': True,
                'data': data,
                'timestamp': datetime.now().isoformat()
            })

        except Exception as e:
            logger.error(f"[ERROR] Erreur get_major_indices: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500
    
    @api_bp.route('/commodities')
    def get_commodities():
        """Récupère les prix des matières premières"""
        try:
            configs = ctx.economic_service.get_indicators_by_category('commodities')
            data = []
            for cfg in configs:
                indicator = ctx.economic_service.get_indicator_by_id(cfg['id'])
                if indicator:
                    data.append(indicator)

            return jsonify({
                'success': True,
                'data': data
            })

        except Exception as e:
            logger.error(f"[ERROR] Erreur get_commodities: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500
    
    @api_bp.route('/currencies')
    def get_currencies():
        """Récupère les taux de change"""
        try:
            configs = ctx.economic_service.get_indicators_by_category('forex')
            data = []
            for cfg in configs:
                indicator = ctx.economic_service.get_indicator_by_id(cfg['id'])
                if indicator:
                    data.append(indicator)

            return jsonify({
                'success': True,
                'data': data
            })
            
        except Exception as e:
            logger.error(f"[ERROR] Erreur get_currencies: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500
    
    # ==========================================
    # BANQUE MONDIALE
    # ==========================================
    
    @api_bp.route('/worldbank/fetch', methods=['POST'])
    @login_quota('query')
    def fetch_worldbank():
        """Récupère des données Banque Mondiale"""
        try:
            data = request.get_json()
            countries = data.get('countries', [])
            indicator = data.get('indicator', 'NY.GDP.MKTP.CD')
            years = data.get('years', 5)
            
            if not countries:
                return jsonify({'success': False, 'error': 'Pays manquants'}), 400
            
            results = ctx.economic_service.fetch_world_bank_data(countries, indicator, years)
            
            return jsonify({
                'success': True,
                'data': results,
                'indicator': indicator
            })
            
        except Exception as e:
            logger.error(f"[ERROR] Erreur fetch_worldbank: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500
    
    @api_bp.route('/worldbank/country/<country_code>')
    def get_wb_by_country(country_code):
        """Récupère les indicateurs d'un pays"""
        try:
            limit = request.args.get('limit', 20, type=int)
            data = ctx.economic_service.get_wb_indicators_by_country(country_code, limit)
            
            return jsonify({
                'success': True,
                'country': country_code,
                'data': data,
                'count': len(data)
            })
            
        except Exception as e:
            logger.error(f"[ERROR] Erreur get_wb_by_country: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500
    
    @api_bp.route('/brics')
    def get_brics():
        """Récupère les indicateurs des pays BRICS"""
        try:
            return jsonify({
                'success': True,
                'data': [],
                'message': 'Données BRICS non disponibles — aucune source configurée'
            })
            
        except Exception as e:
            logger.error(f"[ERROR] Erreur get_brics: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500
    
    # ==========================================
    # SÉRIES TEMPORELLES
    # ==========================================
    
    @api_bp.route('/timeseries/<indicator_key>')
    def get_timeseries(indicator_key):
        """Récupère une série temporelle"""
        try:
            indicator_type = request.args.get('type', 'price')
            days = request.args.get('days', 30, type=int)
            
            data = ctx.economic_service.get_time_series(indicator_key, indicator_type, days)
            
            return jsonify({
                'success': True,
                'indicator': indicator_key,
                'type': indicator_type,
                'data': data,
                'count': len(data)
            })
            
        except Exception as e:
            logger.error(f"[ERROR] Erreur get_timeseries: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500
    
    @api_bp.route('/timeseries/save', methods=['POST'])
    def save_timeseries():
        """Sauvegarde un point de série temporelle"""
        try:
            data = request.get_json()
            
            ctx.economic_service.save_time_series(
                indicator_key=data['indicator_key'],
                indicator_type=data['indicator_type'],
                date=data['date'],
                value=data['value'],
                metadata=data.get('metadata')
            )
            
            return jsonify({
                'success': True,
                'message': 'Point sauvegardé'
            })
            
        except Exception as e:
            logger.error(f"[ERROR] Erreur save_timeseries: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500
    
    # ==========================================
    # DASHBOARD COMPLET
    # ==========================================
    
    @api_bp.route('/dashboard')
    def get_economic_dashboard():
        """Récupère toutes les données pour le dashboard"""
        try:
            all_data = ctx.economic_service.get_all_indicators()

            return jsonify({
                'success': True,
                'data': {
                    'indices': all_data.get('indices', []),
                    'commodities': all_data.get('commodities', []),
                    'currencies': all_data.get('forex', []),
                }
            })

        except Exception as e:
            logger.error(f"[ERROR] Erreur get_economic_dashboard: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    # ==========================================
    # INDICATEURS PAR PAYS
    # ==========================================

    @api_bp.route('/indicators/france')
    def get_france_indicators():
        """
        Indicateurs économiques de la France, lus à la Banque mondiale (WDI).

        Chaque valeur publiée est mesurée : la plus récente non nulle de la série, avec son année. Un indicateur que la
        Banque mondiale ne fournit pas reste absent ; aucun n'est remplacé par une valeur par défaut. Audit fonctionnel
        du 18/12/2026, lot 5 : l'appel levait `KeyError: 0` à chaque fois (le connecteur rend un dictionnaire
        {'data': [...]}, lu comme une liste), et la route publiait alors des valeurs inventées (croissance 1,0, chômage
        7,5, inflation 2,5, taux 4,0) avec `success: True`.
        """
        series = {
            'gdp_growth': 'NY.GDP.MKTP.KD.ZG',
            'unemployment': 'SL.UEM.TOTL.ZS',
            'inflation': 'FP.CPI.TOTL.ZG',
        }
        indicators, years, missing = {}, {}, []
        connector = getattr(ctx, 'world_bank_connector', None)
        if not connector:
            return jsonify({'success': False, 'country': 'France', 'country_code': 'FRA',
                            'error': 'connecteur Banque mondiale indisponible', 'indicators': {}}), 503
        for key, code in series.items():
            try:
                result = connector.get_indicator('FRA', code)
            except Exception as e:
                logger.warning(f"[WARN] Banque mondiale, France, {code} : {e}")
                result = None
            rows = (result.get('data') or []) if isinstance(result, dict) else []
            dated = [r for r in rows if isinstance(r, dict) and r.get('value') is not None]
            if not dated:
                missing.append(key)
                continue
            latest = max(dated, key=lambda r: str(r.get('date') or ''))
            indicators[key] = latest['value']
            years[key] = latest.get('date')
        return jsonify({
            'success': bool(indicators),
            'country': 'France',
            'country_code': 'FRA',
            'source': 'Banque mondiale (WDI)',
            'indicators': indicators,
            'years': years,
            'missing': missing,
            **({} if indicators else {'error': 'aucune donnée de la Banque mondiale'}),
        }), (200 if indicators else 502)

    return api_bp
