"""
Routes Investo-meter — Blueprint HTML + API.
Prefixe: /investo-meter
"""

import logging
import re
from datetime import datetime
from flask import Blueprint, render_template, jsonify, request
from flask_login import current_user

from Flask.modules.economic.routes_tickers import _clean_ticker
from Flask.utils.access import is_superadmin, login_required_json

logger = logging.getLogger(__name__)

REPORT_ID_RE = re.compile(r'^[A-Za-z0-9_\-]{1,64}$')
REPORT_QUOTA_PER_DAY = 5


def _int_arg(name, default, lo=1, hi=200):
    """Parametre entier borne ; valeur invalide → defaut (et non une erreur 500)."""
    try:
        return max(lo, min(hi, int(request.args.get(name, default))))
    except (TypeError, ValueError):
        return default


def _server_error(route, exc):
    """Journalise le detail, renvoie un message generique au client."""
    logger.error("[INVESTO] %s: %s", route, exc)
    return jsonify({'success': False, 'error': 'Erreur interne'}), 500


def create_investo_meter_blueprint(ctx, service):
    """Cree le blueprint investo-meter avec toutes les routes."""

    bp = Blueprint('investo_meter', __name__, url_prefix='/investo-meter')
    from .service import COUNTRIES, SECTORS
    country_codes = {c['code'] for c in COUNTRIES}
    sector_ids = {s['id'] for s in SECTORS}

    # ------------------------------------------------------------------ HTML
    @bp.route('/')
    def index():
        return render_template('investo_meter.html')

    # ------------------------------------------------------------------ API
    # CACHE-ONLY : gunicorn ne fait JAMAIS de compute lourd.
    # Si le cache Redis est vide, retourne warming=true.
    # Beat (precompute_board, precompute_sectors, etc.) remplit le cache.

    @bp.route('/api/countries')
    def api_countries():
        try:
            cache = service._redis_read('investo:countries')
            if cache:
                return jsonify({'success': True, 'countries': cache,
                                'computed_at': datetime.utcnow().isoformat() + 'Z'})
            return jsonify({'success': True, 'countries': [], 'warming': True,
                            'computed_at': datetime.utcnow().isoformat() + 'Z'})
        except Exception as e:
            return _server_error('/api/countries', e)

    @bp.route('/api/risk-formula')
    def api_risk_formula():
        """Formule du risque pays (E-1) : version, composantes et poids nominaux, regles ; pour chaque pays du dernier
        calcul, poids effectifs, etat des composantes et couverture. Lecture du cache seulement."""
        try:
            from .service import RISK_COMPONENTS, RISK_FORMULA_NOTES, RISK_FORMULA_VERSION
            cache = service._redis_read('investo:countries') or []
            countries = {c['code']: c.get('risk_formula') for c in cache
                         if isinstance(c, dict) and c.get('code') and c.get('risk_formula')}
            return jsonify({'success': True, 'version': RISK_FORMULA_VERSION,
                            'components': [{'id': cid, 'label': label, 'weight': w, 'country_specific': own}
                                           for cid, label, w, own in RISK_COMPONENTS],
                            'notes': RISK_FORMULA_NOTES,
                            'heatmap_base': ('STRUCTURELLE : valeurs de reference ecrites a la main, ponderees par le '
                                             'risque pays mesure quand il existe ; jamais une mesure en soi.'),
                            'countries': countries, 'warming': not cache})
        except Exception as e:
            return _server_error('/api/risk-formula', e)

    @bp.route('/api/sectors')
    def api_sectors():
        from .service import SECTORS
        return jsonify({'success': True, 'sectors': SECTORS})

    @bp.route('/api/heatmap')
    def api_heatmap():
        try:
            cache = service._redis_read('investo:heatmap')
            if cache:
                return jsonify({'success': True, 'heatmap': cache})
            # Calcul horaire pas encore passe : base structurelle, signalee comme telle par
            # _enriched False, et non les valeurs de demonstration de la page (10 pays)
            from .service import HEATMAP_BASE
            return jsonify({'success': True, 'heatmap': {**HEATMAP_BASE, '_enriched': False,
                                                         '_nature': 'STRUCTURELLE'},
                            'warming': True})
        except Exception as e:
            return _server_error('/api/heatmap', e)

    @bp.route('/api/assets')
    def api_assets():
        try:
            # Seul investo:assets:all est precalcule (Beat) : les cles par secteur
            # n'etaient jamais ecrites → ?sector= renvoyait toujours une liste vide
            sector = request.args.get('sector')
            if sector and sector not in sector_ids:
                return jsonify({'success': False, 'error': 'Secteur inconnu'}), 404
            cache = service._redis_read('investo:assets:all')
            if cache:
                if sector:
                    cache = [a for a in cache if isinstance(a, dict) and a.get('sector') == sector]
                return jsonify({'success': True, 'assets': cache, 'count': len(cache)})
            return jsonify({'success': True, 'assets': [], 'count': 0, 'warming': True})
        except Exception as e:
            return _server_error('/api/assets', e)

    @bp.route('/api/fx')
    def api_fx():
        """Taux de conversion vers l'EUR (cache Beat uniquement)."""
        try:
            cache = service._redis_read('investo:fx:eur')
            if cache:
                return jsonify({'success': True, 'fx': cache})
            return jsonify({'success': True, 'fx': {'base': 'EUR', 'rates': {'EUR': 1.0}},
                            'warming': True})
        except Exception as e:
            return _server_error('/api/fx', e)

    @bp.route('/api/alerts')
    def api_alerts():
        try:
            full_cache = service._redis_read('investo:alerts') or []
            severity = request.args.get('severity')
            country = request.args.get('country')
            sector = request.args.get('sector')
            limit = _int_arg('limit', 20)
            result = full_cache
            if severity:
                result = [a for a in result if a.get('severity') == severity]
            if country:
                result = [a for a in result if a.get('country') == country]
            if sector:
                result = [a for a in result if a.get('sector') == sector]
            data = result[:limit]
            sev_counts = {}
            for a in full_cache:
                s = a.get('severity', 'low')
                sev_counts[s] = sev_counts.get(s, 0) + 1
            return jsonify({
                'success': True, 'alerts': data, 'count': len(data),
                'total': len(full_cache),
                'severity_counts': sev_counts,
                'warming': len(full_cache) == 0,
                'computed_at': (service._redis_read('investo:alerts:meta') or {}).get('computed_at'),
            })
        except Exception as e:
            return _server_error('/api/alerts', e)

    @bp.route('/api/insight')
    def api_insight():
        """Retourne l'insight cache. Ne fait JAMAIS d'appel LLM synchrone.
        Si le cache est vide, retourne le fallback statique — Beat le remplira."""
        try:
            cache = service._redis_read('investo:insight:daily') if service._redis else None
            if cache:
                return jsonify({'success': True, 'insight': cache})
            # Fallback statique — jamais de cold cache LLM
            from datetime import datetime
            fallback = {
                'generated': datetime.utcnow().isoformat(),
                'model': 'fallback',
                'confidence': 0,
                'sources': 0,
                'text': 'Insight en cours de génération par le moteur d\'intelligence. Actualisation automatique sous peu.',
                'tags': [],
            }
            return jsonify({'success': True, 'insight': fallback})
        except Exception as e:
            return _server_error('/api/insight', e)

    @bp.route('/api/weak-signals')
    def api_weak_signals():
        try:
            cache = service._redis_read('investo:weak_signals')
            if cache:
                return jsonify({'success': True, 'signals': cache})
            return jsonify({'success': True, 'signals': [], 'warming': True})
        except Exception as e:
            return _server_error('/api/weak-signals', e)

    # ------------------------------------------------------------------ Phase 2
    @bp.route('/api/country/<code>')
    def api_country_detail(code):
        code = (code or '').upper()
        if code not in country_codes:
            return jsonify({'success': False, 'error': 'Pays inconnu'}), 404
        try:
            data = service.get_country_detail(code)
            if data is None:
                return jsonify({'success': False, 'error': 'Pays inconnu'}), 404
            return jsonify({'success': True, 'country': data})
        except Exception as e:
            return _server_error('/api/country/', e)

    @bp.route('/api/sector/<sector_id>')
    def api_sector_detail(sector_id):
        if sector_id not in sector_ids:
            return jsonify({'success': False, 'error': 'Secteur inconnu'}), 404
        try:
            data = service.get_sector_detail(sector_id)
            if data is None:
                return jsonify({'success': False, 'error': 'Secteur inconnu'}), 404
            return jsonify({'success': True, 'sector': data})
        except Exception as e:
            return _server_error('/api/sector/', e)

    @bp.route('/api/risk-history')
    def api_risk_history():
        try:
            cache = service._redis_read('investo:risk_history')
            if not cache:
                from .service import same_basket_history
                cache = same_basket_history(service._redis_read('investo:risk_snapshots') or [])
            return jsonify({'success': True, 'history': cache,
                            'warming': len(cache) == 0})
        except Exception as e:
            return _server_error('/api/risk-history', e)

    # ------------------------------------------------------------------ Phase 3
    @bp.route('/api/asset/<path:ticker>')
    def api_asset_detail(ticker):
        ticker = _clean_ticker(ticker)
        if not ticker:
            return jsonify({'success': False, 'error': 'Actif inconnu'}), 404
        try:
            # Cache-first dans le service (qui marque aussi le ticker comme actif)
            data = service.get_asset_detail(ticker)
            if data is None:
                return jsonify({'success': False, 'error': 'Actif inconnu'}), 404
            return jsonify({'success': True, 'asset': data})
        except Exception as e:
            return _server_error('/api/asset/', e)

    @bp.route('/api/supply-chain/<path:ticker>')
    def api_supply_chain(ticker):
        ticker = _clean_ticker(ticker)
        if not ticker:
            return jsonify({'success': False, 'error': 'Actif inconnu'}), 404
        try:
            data = service.get_supply_chain_graph(ticker)
            return jsonify(data)
        except Exception as e:
            return _server_error('/api/supply-chain/', e)

    @bp.route('/api/causal-graph/<path:ticker>')
    def api_causal_graph(ticker):
        ticker = _clean_ticker(ticker)
        if not ticker:
            return jsonify({'success': False, 'error': 'Actif inconnu'}), 404
        try:
            data = service.get_causal_graph(ticker)
            return jsonify(data)
        except Exception as e:
            return _server_error('/api/causal-graph/', e)

    @bp.route('/api/portfolio')
    def api_portfolio():
        try:
            tickers_param = request.args.get('tickers', '')
            tickers = [t for t in (_clean_ticker(x) for x in tickers_param.split(',')[:100]) if t]
            if not tickers:
                return jsonify({'success': True, 'assets': [], 'summary': {}})
            data = service.get_portfolio(tickers)
            return jsonify({'success': True, **data})
        except Exception as e:
            return _server_error('/api/portfolio', e)

    # ------------------------------------------------------------------ Facteur Z
    @bp.route('/api/facteur-z')
    def api_facteur_z():
        try:
            cache = service._redis_read('investo:facteur_z')
            if cache:
                return jsonify({'success': True, 'facteur_z': cache,
                                'computed_at': datetime.utcnow().isoformat() + 'Z'})
            return jsonify({'success': True, 'facteur_z': [], 'warming': True,
                            'computed_at': datetime.utcnow().isoformat() + 'Z'})
        except Exception as e:
            return _server_error('/api/facteur-z', e)

    # ------------------------------------------------------------------ Macro Pulse
    @bp.route('/api/macro-pulse')
    def api_macro_pulse():
        try:
            cache = service._redis_read('investo:macro_pulse')
            if cache:
                return jsonify({'success': True, 'macro_pulse': cache})
            # Cache froid : en préparation, sans chiffre (un score de pouls à 0 serait fabriqué)
            return jsonify({'success': True, 'macro_pulse': None, 'warming': True})
        except Exception as e:
            return _server_error('/api/macro-pulse', e)

    # ------------------------------------------------------------------ Sector Sentiment
    @bp.route('/api/sector-sentiment')
    def api_sector_sentiment():
        try:
            cache = service._redis_read('investo:sector_sentiment')
            if cache:
                return jsonify({'success': True, 'sectors': cache})
            return jsonify({'success': True, 'sectors': [], 'warming': True})
        except Exception as e:
            return _server_error('/api/sector-sentiment', e)

    # ------------------------------------------------------------------ Emerging Signals
    @bp.route('/api/emerging-signals')
    def api_emerging_signals():
        try:
            cache = service._redis_read('investo:emerging_signals')
            if cache:
                return jsonify({'success': True, 'signals': cache, 'count': len(cache)})
            return jsonify({'success': True, 'signals': [], 'count': 0, 'warming': True})
        except Exception as e:
            return _server_error('/api/emerging-signals', e)

    # ------------------------------------------------------------------ Phase 4
    @bp.route('/api/report/generate', methods=['POST'])
    @login_required_json
    def api_generate_report():
        """Rapport IA a la demande : comptes connectes, 5 par 24 h (illimite super-admin).
        Chaque rapport coute jusqu'a deux appels LLM."""
        try:
            from Flask.utils.rate_limit import hit, remaining_ttl
            data = request.get_json(silent=True) or {}
            if not is_superadmin() and not hit('investo_report', str(current_user.id),
                                               REPORT_QUOTA_PER_DAY, 86400):
                hours = max(1, round(remaining_ttl('investo_report', str(current_user.id)) / 3600))
                return jsonify({'success': False, 'code': 'QUOTA_EXCEEDED',
                                'error': 'Quota de %d rapports par 24 h atteint (nouvel essai dans ~%d h)'
                                         % (REPORT_QUOTA_PER_DAY, hours)}), 429
            topic = data.get('topic', 'general')
            sector = data.get('sector')
            country = data.get('country')
            lang = data.get('lang') or request.accept_languages.best_match(
                ['fr', 'en', 'es', 'ru', 'zh'], default='fr')
            result = service.generate_investment_report(
                topic=topic, sector=sector, country=country, lang=lang)
            if not result.get('success'):
                # Detail technique dans les logs, message lisible au client
                logger.warning("[INVESTO] Rapport non genere: %s", result.get('error'))
                if not str(result.get('error', '')).startswith(('Secteur', 'Pays')):
                    result = {'success': False, 'error': 'Generation indisponible pour le moment'}
            return jsonify(result)
        except Exception as e:
            return _server_error('/api/report/generate', e)

    @bp.route('/api/reports')
    def api_reports_history():
        try:
            reports = service.get_reports_history()
            return jsonify({'success': True, 'reports': reports, 'count': len(reports)})
        except Exception as e:
            return _server_error('/api/reports', e)

    @bp.route('/api/reports/<report_id>')
    def api_report_content(report_id):
        """Retourne le contenu HTML d'un rapport Beat par son ID (ex: latest_global)."""
        if not REPORT_ID_RE.match(report_id or ''):
            return jsonify({'success': False, 'error': 'Report not found'}), 404
        try:
            from pathlib import Path
            import json as _json
            reports_dir = Path(__file__).parent.parent.parent.parent / 'instance' / 'reports'
            report_file = reports_dir / f'{report_id}.json'
            if not report_file.exists():
                return jsonify({'success': False, 'error': 'Report not found'}), 404
            data = _json.loads(report_file.read_text(encoding='utf-8'))
            return jsonify({
                'success': True,
                'content': data.get('html_content', data.get('html', '')),
                'domain': data.get('domain', ''),
                'lang': data.get('lang', 'en'),
                'generated_at': data.get('generated_at', ''),
                'model': data.get('model', ''),
            })
        except Exception as e:
            return _server_error('/api/reports/', e)

    @bp.route('/api/alerts-center')
    def api_alerts_center():
        try:
            severity = request.args.get('severity')
            country = request.args.get('country')
            sector = request.args.get('sector')
            sort_by = request.args.get('sort', 'severity')
            limit = _int_arg('limit', 50)
            data = service.get_alerts_full(
                severity=severity, country=country, sector=sector,
                sort_by=sort_by, limit=limit)
            return jsonify({'success': True, **data})
        except Exception as e:
            return _server_error('/api/alerts-center', e)

    # ------------------------------------------------------------------ User prefs sync
    @bp.route('/api/user/prefs')
    def api_user_prefs():
        if not current_user.is_authenticated:
            return jsonify({'success': False, 'error': 'Not authenticated'}), 401
        try:
            data = service.get_user_prefs(current_user.id)
            return jsonify({'success': True, **data})
        except Exception as e:
            return _server_error('/api/user/prefs', e)

    @bp.route('/api/user/watchlist', methods=['PUT'])
    def api_save_watchlist():
        if not current_user.is_authenticated:
            return jsonify({'success': False, 'error': 'Not authenticated'}), 401
        try:
            data = request.get_json(silent=True) or {}
            ok = service.save_user_watchlist(current_user.id, data.get('watchlist', []))
            return jsonify({'success': ok})
        except Exception as e:
            return _server_error('/api/user/watchlist PUT', e)

    @bp.route('/api/user/portfolio', methods=['PUT'])
    def api_save_portfolio():
        if not current_user.is_authenticated:
            return jsonify({'success': False, 'error': 'Not authenticated'}), 401
        try:
            data = request.get_json(silent=True) or {}
            ok = service.save_user_portfolio(current_user.id, data.get('portfolio', []))
            return jsonify({'success': ok})
        except Exception as e:
            return _server_error('/api/user/portfolio PUT', e)

    @bp.route('/api/user/settings', methods=['PUT'])
    def api_save_settings():
        if not current_user.is_authenticated:
            return jsonify({'success': False, 'error': 'Not authenticated'}), 401
        try:
            data = request.get_json(silent=True) or {}
            ok = service.save_user_settings(current_user.id, data.get('settings', {}))
            return jsonify({'success': ok})
        except Exception as e:
            return _server_error('/api/user/settings PUT', e)

    return bp
