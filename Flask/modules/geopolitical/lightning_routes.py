"""
Routes API pour l'intégration Blitzortung Lightning
Pattern identique à earthquake_routes.py
"""

from flask import Blueprint, jsonify, request, current_app
import logging
import threading
from datetime import datetime
from Flask.utils.access import login_quota, superadmin_required

from .lightning_thinning import compact_feature, thin_strikes

logger = logging.getLogger(__name__)

# Timestamp du dernier snapshot RAG (évite de re-indexer à chaque clic)
_last_rag_push = None
_RAG_PUSH_INTERVAL = 1800  # 30 min entre deux injections RAG


def _push_lightning_to_rag(geojson):
    """Injecte un résumé des frappes foudre dans le RAG (domaine conflict).
    Appelé en background thread, max 1x par _RAG_PUSH_INTERVAL."""
    global _last_rag_push
    import time
    now = time.time()
    if _last_rag_push and (now - _last_rag_push) < _RAG_PUSH_INTERVAL:
        return  # Trop récent, on skip

    features = geojson.get('features', [])
    if not features:
        return

    _last_rag_push = now

    try:
        # Construire un résumé textuel des frappes pour le RAG
        from collections import Counter
        countries = Counter()
        total_strong = 0
        for f in features:
            p = f.get('properties', {})
            country = p.get('country', 'Unknown')
            if country and country != 'Unknown':
                countries[country] += 1
            if p.get('signal_category') == 'strong':
                total_strong += 1

        if not countries:
            return

        top_countries = countries.most_common(10)
        summary_lines = [f"{c}: {n} frappes" for c, n in top_countries]
        summary = (
            f"[Blitzortung EM] {len(features)} décharges électromagnétiques détectées. "
            f"Signaux forts: {total_strong}. "
            f"Répartition: {', '.join(summary_lines)}. "
            f"Snapshot {datetime.utcnow().strftime('%Y-%m-%d %H:%M')} UTC."
        )

        # Insérer dans articles DB pour indexation RAG incrémentale
        app = current_app._get_current_object()
        db = app.config.get('db_manager')
        if not db:
            return

        conn = db.get_connection()
        conn.execute(
            "INSERT OR REPLACE INTO articles (title, content, link, pub_date, feed_url, sentiment_type) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                f"Blitzortung EM snapshot — {len(features)} frappes",
                summary,
                'blitzortung://snapshot',
                datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S'),
                'blitzortung',
                'neutral'
            )
        )
        conn.commit()
        logger.info(f"[Lightning→RAG] Snapshot injecté: {len(features)} frappes, {len(countries)} pays")
    except Exception as e:
        logger.warning(f"[Lightning→RAG] Erreur injection: {e}")


def create_lightning_blueprint(lightning_integration):
    """Crée le blueprint API pour Lightning/EM"""

    bp = Blueprint('lightning_api', __name__, url_prefix='/api/lightning')

    @bp.route('/health', methods=['GET'])
    def get_health():
        """Vérification de santé du service Blitzortung"""
        try:
            status = lightning_integration.get_health_status()
            return jsonify(status), 200
        except Exception as e:
            logger.error(f"[ERROR] Erreur health Lightning: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/config', methods=['GET'])
    def get_config():
        """Récupère la configuration de la couche foudre"""
        try:
            config = lightning_integration.get_layer_config()
            return jsonify({
                'success': True,
                'config': config,
                'timestamp': datetime.utcnow().isoformat()
            }), 200
        except Exception as e:
            logger.error(f"[ERROR] Erreur config lightning: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/config', methods=['POST'])
    @superadmin_required
    def update_config():
        """Met à jour la configuration de la couche"""
        try:
            data = request.get_json() or {}

            max_age_minutes = data.get('max_age_minutes')
            min_signal = data.get('min_signal')
            refresh_interval = data.get('refresh_interval')
            color_by_age = data.get('color_by_age')

            changed = lightning_integration.update_layer_config(
                max_age_minutes=max_age_minutes,
                min_signal=min_signal,
                refresh_interval=refresh_interval,
                color_by_age=color_by_age
            )

            config = lightning_integration.get_layer_config()

            return jsonify({
                'success': True,
                'changed': changed,
                'config': config,
                'message': 'Configuration mise à jour' if changed else 'Aucun changement'
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur update config lightning: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/data', methods=['GET'])
    def get_strikes_data():
        """Récupère les frappes EM brutes"""
        try:
            strikes = lightning_integration.fetch_strikes()
            strikes_data = [s.to_dict() for s in strikes]

            return jsonify({
                'success': True,
                'strikes': strikes_data,
                'count': len(strikes_data),
                'timestamp': datetime.utcnow().isoformat()
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur données foudre: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/geojson', methods=['GET'])
    def get_strikes_geojson():
        """Récupère les frappes EM en format GeoJSON — Redis-first (Celery), fallback direct"""
        try:
            max_age_minutes = request.args.get('max_age_minutes', type=float)
            min_signal = request.args.get('min_signal', type=int)
            # Réductions facultatives (audit /map A7) : sans elles, la réponse est inchangée (14 Mo pour ~36 000 frappes)
            max_features = request.args.get('max_features', type=int)
            max_features = max(500, min(max_features, 50000)) if max_features else None
            compact = request.args.get('compact', '').lower() in ('1', 'true', 'yes')

            def _reduce(geojson_obj):
                """Applique max_features (densité par cellule de 0,1°) puis compact ; renvoie (geojson, total avant réduction)."""
                feats = geojson_obj.get('features', [])
                total = len(feats)
                feats, _meta = thin_strikes(feats, max_features)
                if compact:
                    feats = [compact_feature(f) for f in feats]
                geojson_obj['features'] = feats
                if max_features or compact:
                    geojson_obj['thinning'] = {'total': total, 'kept': len(feats), 'per_cell_cap': _meta['per_cell_cap'],
                                               'max_features': max_features, 'compact': compact}
                return geojson_obj, total

            # ── Priorité 1 : cache Redis (alimenté par Celery toutes les 2 min) ──
            try:
                import redis as _redis
                import json as _json
                _r = _redis.Redis(host='localhost', port=6379, db=0, socket_timeout=2)
                cached = _r.get('lightning:geojson')
                if cached:
                    geojson = _json.loads(cached)
                    features = geojson.get('features', [])

                    # Filtrage post-cache si paramètres fournis
                    if max_age_minutes is not None or min_signal is not None:
                        filtered = []
                        for f in features:
                            p = f.get('properties', {})
                            if max_age_minutes is not None and p.get('age_minutes', 0) > max_age_minutes:
                                continue
                            if min_signal is not None and p.get('signal_strength', 0) < min_signal:
                                continue
                            filtered.append(f)
                        features = filtered

                    geojson['features'] = features
                    geojson['source'] = 'celery_cache'
                    geojson, total_before = _reduce(geojson)
                    logger.info(f"[Lightning] {len(geojson['features'])}/{total_before} frappes — Redis")
                    return jsonify({
                        'success': True,
                        'geojson': geojson,
                        'count': len(geojson['features']),
                        'total': total_before,
                        'config': {
                            'max_age_minutes': max_age_minutes or lightning_integration.layer.max_age_minutes,
                            'min_signal': min_signal or lightning_integration.layer.min_signal,
                            'refresh_interval': lightning_integration.layer.refresh_interval,
                        },
                        'timestamp': datetime.utcnow().isoformat()
                    }), 200
            except Exception as _redis_exc:
                logger.debug(f"[Lightning] Redis indisponible: {_redis_exc}")

            # ── Priorité 2 : appel direct sur connecteur local (fallback gunicorn) ──
            if max_age_minutes is not None or min_signal is not None:
                lightning_integration.update_layer_config(
                    max_age_minutes=max_age_minutes,
                    min_signal=min_signal,
                )

            geojson = lightning_integration.generate_geojson()

            # Injection RAG en arrière-plan (max 1x / 30 min) : avec les frappes COMPLÈTES, avant toute réduction
            if geojson.get('features'):
                threading.Thread(
                    target=_push_lightning_to_rag,
                    args=(dict(geojson),),
                    daemon=True
                ).start()
            geojson, total_before = _reduce(geojson)

            return jsonify({
                'success': True,
                'geojson': geojson,
                'count': len(geojson['features']),
                'total': total_before,
                'config': {
                    'max_age_minutes': lightning_integration.layer.max_age_minutes,
                    'min_signal': lightning_integration.layer.min_signal,
                    'refresh_interval': lightning_integration.layer.refresh_interval,
                },
                'timestamp': datetime.utcnow().isoformat()
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur GeoJSON foudre: {e}")
            import traceback
            traceback.print_exc()
            return jsonify({
                'success': False,
                'error': str(e),
                'traceback': traceback.format_exc()
            }), 500

    @bp.route('/refresh', methods=['POST'])
    @login_quota('query')
    def trigger_refresh():
        """Déclenche un snapshot Celery immédiat (fraîcheur on-demand au toggle)"""
        try:
            from Flask.tasks.scheduled_tasks import lightning_snapshot
            task = lightning_snapshot.delay()
            return jsonify({
                'success': True,
                'queued': True,
                'task_id': task.id,
                'message': 'Snapshot Blitzortung en cours'
            }), 202
        except Exception as e:
            logger.warning(f"[Lightning] Refresh Celery échoué: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/statistics', methods=['GET'])
    def get_statistics():
        """Statistiques sur les frappes EM"""
        try:
            stats = lightning_integration.get_statistics()
            return jsonify({
                'success': True,
                'statistics': stats,
                'timestamp': datetime.utcnow().isoformat()
            }), 200
        except Exception as e:
            logger.error(f"[ERROR] Erreur statistiques lightning: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/toggle', methods=['POST'])
    def toggle_layer():
        """Active/désactive la couche foudre"""
        try:
            data = request.get_json() or {}
            visible = data.get('visible')

            success = lightning_integration.toggle_layer(visible)

            return jsonify({
                'success': success,
                'visible': lightning_integration.layer.visible,
                'message': f'Couche foudre {"activée" if lightning_integration.layer.visible else "désactivée"}'
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur toggle lightning: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/opacity', methods=['POST'])
    def set_opacity():
        """Modifie l'opacité de la couche"""
        try:
            data = request.get_json() or {}
            opacity = data.get('opacity')

            if opacity is None:
                return jsonify({'success': False, 'error': 'Paramètre opacity requis'}), 400

            success = lightning_integration.set_layer_opacity(float(opacity))

            return jsonify({
                'success': success,
                'opacity': lightning_integration.layer.opacity,
                'message': f'Opacité mise à jour: {lightning_integration.layer.opacity}'
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur opacité lightning: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/cache/clear', methods=['POST'])
    @superadmin_required
    def clear_cache():
        """Vide le buffer de frappes EM"""
        try:
            lightning_integration.clear_cache()
            return jsonify({
                'success': True,
                'message': 'Buffer foudre vidé',
                'timestamp': datetime.utcnow().isoformat()
            }), 200
        except Exception as e:
            logger.error(f"[ERROR] Erreur vidage buffer lightning: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    return bp
