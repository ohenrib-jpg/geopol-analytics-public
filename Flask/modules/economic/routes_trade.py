"""
Routes API pour les données de balances commerciales (COMTRADE) du module Économique.
"""
from flask import Blueprint, jsonify, request, current_app
from Flask.context import AppContext
import logging
from datetime import datetime

logger = logging.getLogger(__name__)

def create_trade_blueprint(ctx: AppContext) -> Blueprint:
    """Crée le blueprint pour les routes de la balance commerciale."""
    api_bp = Blueprint('api_trade', __name__, url_prefix='/api/trade')

    @api_bp.route('/country/<country_code>')
    def get_country_trade_balance(country_code):
        try:
            year = request.args.get('year', type=int)

            if not ctx.trade_service:
                return jsonify({'success': False, 'error': 'Service Trade non initialisé'}), 503

            data = ctx.trade_service.get_country_trade_balance(country_code.upper(), year)

            if data.get('success'):
                return jsonify(data)
            # Source amont indisponible : 503, pas une requête invalide
            return jsonify(data), 503 if data.get('unavailable') else 400

        except Exception as e:
            logger.error(f"[TRADE API] Erreur country {country_code}: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/flows')
    def get_trade_flows():
        try:
            reporter = request.args.get('reporter', '')
            partner = request.args.get('partner', '')
            year = request.args.get('year', type=int)

            if not reporter or not partner:
                return jsonify({'success': False, 'error': 'Paramètres reporter et partner requis'}), 400

            if not ctx.trade_service:
                return jsonify({'success': False, 'error': 'Service Trade non initialisé'}), 503

            data = ctx.trade_service.get_trade_flows(reporter.upper(), partner.upper(), year)

            if data.get('success'):
                return jsonify(data)
            else:
                return jsonify(data), 400

        except Exception as e:
            logger.error(f"[TRADE API] Erreur flows {reporter}-{partner}: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/product/<product_category>')
    def get_product_trade(product_category):
        try:
            country = request.args.get('country', '')
            year = request.args.get('year', type=int)

            if not country:
                return jsonify({'success': False, 'error': 'Paramètre country requis'}), 400

            if not ctx.trade_service:
                return jsonify({'success': False, 'error': 'Service Trade non initialisé'}), 503

            data = ctx.trade_service.get_product_trade(product_category, country.upper(), year)

            if data.get('success'):
                return jsonify(data)
            else:
                return jsonify(data), 400

        except Exception as e:
            logger.error(f"[TRADE API] Erreur product {product_category}: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/all-countries')
    def get_all_countries_trade():
        try:
            year = request.args.get('year', type=int)

            if not ctx.trade_service:
                return jsonify({'success': False, 'error': 'Service Trade non initialisé'}), 503

            data = ctx.trade_service.get_all_countries_trade(year)

            if data.get('success'):
                return jsonify(data)
            else:
                return jsonify(data), 400

        except Exception as e:
            logger.error(f"[TRADE API] Erreur all-countries: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/alerts')
    def get_trade_alerts():
        try:
            threshold = request.args.get('threshold', type=float, default=5.0)
            detect_advanced_str = request.args.get('detect_advanced', 'true').lower()
            detect_advanced = detect_advanced_str == 'true'
            countries_param = request.args.get('countries')

            countries = countries_param.split(',') if countries_param else None

            if not ctx.trade_service:
                return jsonify({'success': False, 'error': 'Service Trade non initialisé'}), 503

            data = ctx.trade_service.get_trade_alerts(
                threshold_percent=threshold,
                countries=countries,
                detect_advanced=detect_advanced
            )

            if data.get('success'):
                return jsonify(data)
            else:
                return jsonify(data), 400

        except Exception as e:
            logger.error(f"[TRADE API] Erreur alerts: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/historical/<country_code>')
    def get_historical_trade_data(country_code):
        try:
            years = request.args.get('years', type=int, default=10)

            if not ctx.trade_service:
                return jsonify({'success': False, 'error': 'Service Trade non initialisé'}), 503

            data = ctx.trade_service.get_historical_trade_data(country_code.upper(), years)

            if data.get('success'):
                return jsonify(data)
            else:
                return jsonify(data), 400

        except Exception as e:
            logger.error(f"[TRADE API] Erreur historical {country_code}: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/available-countries')
    def get_available_countries():
        try:
            if not ctx.trade_service:
                return jsonify({'success': False, 'error': 'Service Trade non initialisé'}), 503

            countries = ctx.trade_service.PRIORITY_COUNTRIES

            return jsonify({
                'success': True,
                'countries': countries,
                'count': len(countries),
                'timestamp': datetime.now().isoformat()
            })

        except Exception as e:
            logger.error(f"[TRADE API] Erreur available-countries: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/available-products')
    def get_available_products():
        try:
            if not ctx.trade_service:
                return jsonify({'success': False, 'error': 'Service Trade non initialisé'}), 503

            products = [
                {
                    'id': category_id,
                    'name': config['name'],
                    'codes': config['codes']
                }
                for category_id, config in ctx.trade_service.PRODUCT_CATEGORIES.items()
            ]

            return jsonify({
                'success': True,
                'products': products,
                'count': len(products),
                'timestamp': datetime.now().isoformat()
            })

        except Exception as e:
            logger.error(f"[TRADE API] Erreur available-products: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    # ========== ROUTES POUR ALERTES COMMERCIALES AVANCÉES (PHASE 3.1) ==========

    @api_bp.route('/alerts/history')
    def get_trade_alerts_history():
        try:
            country_code = request.args.get('country_code')
            days = request.args.get('days', type=int, default=30)

            # Récupérer l'AlertService depuis ctx
            alert_service = ctx.alert_service

            if not alert_service:
                return jsonify({'success': False, 'error': 'Service Alerts non initialisé'}), 503

            # Récupérer l'historique
            history = alert_service.get_trade_alerts_history(
                country_code=country_code,
                days=days
            )

            # Convertir les objets TriggeredAlert en dict
            history_data = [
                {
                    'id': alert.id,
                    'alert_id': alert.alert_id,
                    'indicator_id': alert.indicator_id,
                    'indicator_type': alert.indicator_type,
                    'actual_value': alert.actual_value,
                    'threshold': alert.threshold,
                    'condition': alert.condition,
                    'triggered_at': alert.triggered_at.isoformat() if alert.triggered_at else None,
                    'notified': alert.notified
                }
                for alert in history
            ]

            return jsonify({
                'success': True,
                'history': history_data,
                'count': len(history_data),
                'country_code': country_code,
                'period_days': days,
                'timestamp': datetime.now().isoformat()
            })

        except Exception as e:
            logger.error(f"[TRADE API] Erreur alerts/history: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/alerts/by-country/<country_code>')
    def get_country_trade_alerts(country_code):
        try:
            days = request.args.get('days', type=int, default=30)

            if not ctx.trade_service:
                return jsonify({'success': False, 'error': 'Service Trade non initialisé'}), 503

            # Alertes en cours (détection actuelle)
            current_alerts = ctx.trade_service.get_trade_alerts(
                countries=[country_code.upper()],
                detect_advanced=True
            )

            # Historique des alertes
            alert_service = ctx.alert_service
            history = []

            if alert_service:
                history_objects = alert_service.get_trade_alerts_history(
                    country_code=country_code.upper(),
                    days=days
                )
                history = [
                    {
                        'id': alert.id,
                        'indicator_id': alert.indicator_id,
                        'actual_value': alert.actual_value,
                        'threshold': alert.threshold,
                        'condition': alert.condition,
                        'triggered_at': alert.triggered_at.isoformat() if alert.triggered_at else None
                    }
                    for alert in history_objects
                ]

            return jsonify({
                'success': True,
                'country_code': country_code.upper(),
                'current_alerts': current_alerts.get('alerts', []),
                'history': history,
                'stats': current_alerts.get('stats', {}),
                'period_days': days,
                'timestamp': datetime.now().isoformat()
            })

        except Exception as e:
            logger.error(f"[TRADE API] Erreur alerts/by-country/{country_code}: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/alerts/stats')
    def get_trade_alerts_stats():
        try:
            if not ctx.trade_service:
                return jsonify({'success': False, 'error': 'Service Trade non initialisé'}), 503

            # Récupérer toutes les alertes actuelles
            current_alerts = ctx.trade_service.get_trade_alerts(detect_advanced=True)

            if not current_alerts.get('success'):
                return jsonify(current_alerts), 400
            if current_alerts.get('computed') is False:
                # Détection non branchée : pas de statistiques à zéro qui ressembleraient à « aucune alerte »
                return jsonify({'success': True, 'computed': False, 'stats': None,
                                'message': current_alerts.get('message'), 'timestamp': datetime.now().isoformat()})

            stats = current_alerts.get('stats', {})
            alerts = current_alerts.get('alerts', [])

            # Calculer des stats additionnelles
            countries_affected = len(set(alert.get('country_code') for alert in alerts))

            # Répartition par type pour Phase 3.1
            types_phase_3_1 = ['ANOMALIE_PIB', 'RUPTURE_TENDANCE', 'DEPENDANCE_CRITIQUE']
            phase_3_1_count = sum(1 for alert in alerts if alert.get('type') in types_phase_3_1)

            return jsonify({
                'success': True,
                'stats': {
                    'total_alerts': stats.get('total', 0),
                    'critical': stats.get('critical', 0),
                    'high': stats.get('high', 0),
                    'medium': stats.get('medium', 0),
                    'by_type': stats.get('by_type', {}),
                    'countries_affected': countries_affected,
                    'phase_3_1_alerts': phase_3_1_count
                },
                'coverage': current_alerts.get('coverage'),
                'computed_at': current_alerts.get('computed_at'),
                'timestamp': datetime.now().isoformat()
            })

        except Exception as e:
            logger.error(f"[TRADE API] Erreur alerts/stats: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500
            
    return api_bp
