"""
Politico-meter — Routes HTML + API
====================================
Blueprint unifie : pages HTML et endpoints JSON.
"""

import logging
from flask import Blueprint, jsonify, request, render_template
from Flask.utils.access import login_quota, superadmin_required

logger = logging.getLogger(__name__)


def create_politico_meter_blueprint(ctx, service):
    """Cree le blueprint politico-meter avec toutes les routes."""

    bp = Blueprint('politico_meter', __name__, url_prefix='/politico-meter')

    # ──────────────────────────────────────────────────────────────────────
    # Pages HTML
    # ──────────────────────────────────────────────────────────────────────

    @bp.route('/')
    def index():
        """Vue principale — classement + sentiment."""
        countries = service.get_countries()
        country = request.args.get('country', 'FR')
        return render_template('politico_meter.html',
                               countries=countries,
                               selected_country=country)

    @bp.route('/config')
    def config_page():
        """Vue configuration — gestion personnalites/pays."""
        countries = service.get_countries()
        return render_template('politico_meter_config.html',
                               countries=countries)

    # ──────────────────────────────────────────────────────────────────────
    # API — Donnees
    # ──────────────────────────────────────────────────────────────────────

    @bp.route('/api/countries')
    def api_countries():
        """Liste des pays."""
        try:
            return jsonify({'status': 'ok', 'countries': service.get_countries()})
        except Exception as e:
            logger.error("[POLITICO] api_countries: %s", e)
            return jsonify({'status': 'error', 'error': str(e)}), 500

    @bp.route('/api/personalities')
    def api_personalities():
        """Personnalites avec agregats (vue principale)."""
        try:
            country = request.args.get('country', 'FR')
            days = int(request.args.get('days', 30))
            data = service.get_personalities_with_aggregates(country, days)
            return jsonify({'status': 'ok', 'personalities': data})
        except Exception as e:
            logger.error("[POLITICO] api_personalities: %s", e)
            return jsonify({'status': 'error', 'error': str(e)}), 500

    @bp.route('/api/personality/<int:pid>/articles')
    def api_personality_articles(pid):
        """Articles mentionnant une personnalite."""
        try:
            origin = request.args.get('origin', 'all')
            sentiment = request.args.get('sentiment')
            limit = int(request.args.get('limit', 20))
            data = service.get_personality_articles(pid, origin, sentiment, limit)
            return jsonify({'status': 'ok', 'articles': data['articles'],
                           'total_count': data['total_count'], 'count_30d': data['count_30d']})
        except Exception as e:
            logger.error("[POLITICO] api_articles: %s", e)
            return jsonify({'status': 'error', 'error': str(e)}), 500

    @bp.route('/api/personality/<int:pid>/sparkline')
    def api_sparkline(pid):
        """Donnees sparkline (mentions/jour)."""
        try:
            days = int(request.args.get('days', 30))
            data = service.get_sparkline_data(pid, days)
            return jsonify({'status': 'ok', 'data': data})
        except Exception as e:
            logger.error("[POLITICO] api_sparkline: %s", e)
            return jsonify({'status': 'error', 'error': str(e)}), 500

    @bp.route('/api/stats')
    def api_stats():
        """Statistiques resumees."""
        try:
            country = request.args.get('country', 'FR')
            data = service.get_summary_stats(country)
            return jsonify({'status': 'ok', **data})
        except Exception as e:
            logger.error("[POLITICO] api_stats: %s", e)
            return jsonify({'status': 'error', 'error': str(e)}), 500

    # ──────────────────────────────────────────────────────────────────────
    # API — Actions (scan, agregation)
    # ──────────────────────────────────────────────────────────────────────

    @bp.route('/api/scan', methods=['POST'])
    @superadmin_required
    def api_scan():
        """Lance un scan des articles + posts sociaux."""
        try:
            import redis
            r = redis.Redis()
            lock_key = 'lock:politico_scan'
            if not r.set(lock_key, '1', nx=True, ex=300):
                return jsonify({'status': 'busy', 'message': 'Scan deja en cours'}), 429

            try:
                data = request.get_json(silent=True) or {}
                pid = data.get('personality_id')
                rss_result = service.scan_articles(personality_id=pid)
                social_result = service.scan_social_posts(personality_id=pid)
                return jsonify({
                    'status': 'ok',
                    'rss': rss_result,
                    'social': social_result,
                })
            finally:
                r.delete(lock_key)
        except Exception as e:
            logger.error("[POLITICO] api_scan: %s", e)
            return jsonify({'status': 'error', 'error': str(e)}), 500

    @bp.route('/api/scrape-wikipedia', methods=['POST'])
    @login_quota('job')
    def api_scrape_wikipedia():
        """Scrape Wikipedia — dispatche vers Celery pour éviter le timeout gunicorn."""
        try:
            data = request.get_json(silent=True) or {}
            pid = data.get('personality_id')
            if pid:
                # Une seule personnalité — assez rapide pour rester synchrone
                result = service.scrape_wikipedia(pid)
                return jsonify({'status': 'ok', 'results': [result]})
            # Toutes les personnalités → Celery
            from Flask.tasks.politico_tasks import scrape_wikipedia_all
            task = scrape_wikipedia_all.apply_async()
            return jsonify({'status': 'ok', 'message': 'Wikipedia scrape dispatched to Celery',
                            'task_id': task.id})
        except Exception as e:
            logger.error("[POLITICO] api_scrape_wikipedia: %s", e)
            return jsonify({'status': 'error', 'error': str(e)}), 500

    @bp.route('/api/recalc-scope', methods=['POST'])
    def api_recalc_scope():
        """Recalcule le scope NAT/INT des mentions RSS + social existantes."""
        try:
            rss_result = service.recalc_scope()
            social_result = service.recalc_scope_social()
            return jsonify({
                'status': 'ok',
                'rss': rss_result,
                'social': social_result,
            })
        except Exception as e:
            logger.error("[POLITICO] api_recalc_scope: %s", e)
            return jsonify({'status': 'error', 'error': str(e)}), 500

    @bp.route('/api/backfill-source-country', methods=['POST'])
    @superadmin_required
    def api_backfill_source_country():
        """Injecte source_country dans les engagement JSON des posts existants."""
        try:
            result = service.backfill_source_country()
            return jsonify({'status': 'ok', **result})
        except Exception as e:
            logger.error("[POLITICO] backfill_source_country: %s", e)
            return jsonify({'status': 'error', 'error': str(e)}), 500

    @bp.route('/api/aggregate', methods=['POST'])
    @login_quota('job')
    def api_aggregate():
        """Recalcule les agregats quotidiens — dispatche vers Celery."""
        try:
            from Flask.tasks.politico_tasks import aggregate_daily
            task = aggregate_daily.apply_async(queue='data')
            return jsonify({'status': 'ok', 'message': 'Agregation dispatchee vers Celery',
                            'task_id': task.id})
        except Exception as e:
            logger.error("[POLITICO] api_aggregate: %s", e)
            return jsonify({'status': 'error', 'error': str(e)}), 500

    # ──────────────────────────────────────────────────────────────────────
    # API — CRUD Personnalites
    # ──────────────────────────────────────────────────────────────────────

    @bp.route('/api/personality', methods=['POST'])
    def api_add_personality():
        """Ajouter une personnalite."""
        try:
            data = request.get_json()
            if not data or not data.get('name') or not data.get('country_code'):
                return jsonify({'status': 'error', 'error': 'name et country_code requis'}), 400
            pid = service.add_personality(
                country_code=data['country_code'],
                name=data['name'],
                role=data.get('role', ''),
                affiliation=data.get('affiliation', ''),
                keywords=data.get('keywords'),
                wiki_url=data.get('wiki_url', ''),
                born=data.get('born', ''),
            )
            if pid:
                return jsonify({'status': 'ok', 'id': pid})
            return jsonify({'status': 'error', 'error': 'Echec insertion'}), 500
        except Exception as e:
            logger.error("[POLITICO] api_add_personality: %s", e)
            return jsonify({'status': 'error', 'error': str(e)}), 500

    @bp.route('/api/personality/<int:pid>', methods=['PUT'])
    def api_update_personality(pid):
        """Modifier une personnalite."""
        try:
            data = request.get_json()
            if not data:
                return jsonify({'status': 'error', 'error': 'Donnees manquantes'}), 400
            ok = service.update_personality(pid, **data)
            return jsonify({'status': 'ok' if ok else 'error'})
        except Exception as e:
            logger.error("[POLITICO] api_update: %s", e)
            return jsonify({'status': 'error', 'error': str(e)}), 500

    @bp.route('/api/personality/<int:pid>', methods=['DELETE'])
    @superadmin_required
    def api_delete_personality(pid):
        """Supprimer une personnalite et ses donnees."""
        try:
            ok = service.delete_personality(pid)
            return jsonify({'status': 'ok' if ok else 'error'})
        except Exception as e:
            logger.error("[POLITICO] api_delete: %s", e)
            return jsonify({'status': 'error', 'error': str(e)}), 500

    # ──────────────────────────────────────────────────────────────────────
    # API — CRUD Pays
    # ──────────────────────────────────────────────────────────────────────

    @bp.route('/api/country', methods=['POST'])
    def api_add_country():
        """Ajouter un pays."""
        try:
            data = request.get_json()
            if not data or not data.get('code') or not data.get('label'):
                return jsonify({'status': 'error', 'error': 'code et label requis'}), 400
            ok = service.add_country(
                code=data['code'],
                label=data['label'],
                flag=data.get('flag', ''),
                lang=data.get('lang', ''),
            )
            return jsonify({'status': 'ok' if ok else 'error'})
        except Exception as e:
            logger.error("[POLITICO] api_add_country: %s", e)
            return jsonify({'status': 'error', 'error': str(e)}), 500

    # ──────────────────────────────────────────────────────────────────────
    # API — Configuration flux RSS NAT/INT
    # ──────────────────────────────────────────────────────────────────────

    @bp.route('/api/feeds')
    def api_feeds():
        """Liste des flux RSS avec flag is_nat pour le pays demande."""
        try:
            country = request.args.get('country', 'FR')
            feeds = service.get_rss_feeds(country)
            return jsonify({'status': 'ok', 'feeds': feeds, 'country': country})
        except Exception as e:
            logger.error("[POLITICO] api_feeds: %s", e)
            return jsonify({'status': 'error', 'error': str(e)}), 500

    @bp.route('/api/feeds/bulk', methods=['POST'])
    @superadmin_required
    def api_feeds_bulk():
        """Sauvegarde en masse les flux NAT pour un pays."""
        try:
            data = request.get_json()
            if not data or 'country' not in data or 'nat_feed_ids' not in data:
                return jsonify({'status': 'error', 'error': 'country et nat_feed_ids requis'}), 400
            try:
                n = service.set_feeds_country_bulk(data['nat_feed_ids'], data['country'])
            except ValueError as e:
                return jsonify({'status': 'error', 'error': str(e)}), 400
            return jsonify({'status': 'ok', 'updated': n})
        except Exception as e:
            logger.error("[POLITICO] api_feeds_bulk: %s", e)
            return jsonify({'status': 'error', 'error': str(e)}), 500

    @bp.route('/api/country/<code>', methods=['DELETE'])
    @superadmin_required
    def api_delete_country(code):
        """Supprimer un pays et toutes ses donnees."""
        try:
            ok = service.delete_country(code)
            return jsonify({'status': 'ok' if ok else 'error'})
        except Exception as e:
            logger.error("[POLITICO] api_delete_country: %s", e)
            return jsonify({'status': 'error', 'error': str(e)}), 500

    return bp
