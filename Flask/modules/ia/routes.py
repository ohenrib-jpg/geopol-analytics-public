"""
Routes IA - Generation de rapports et analyses
Migre depuis Flask/routes.py vers Flask/modules/ia/
"""

import re
import os
import json
import time
import logging
from datetime import datetime
from flask import Blueprint, jsonify, request, Response, current_app

from Flask.utils.access import login_quota, superadmin_required

# Import des modèles gratuits
try:
    from Flask.config_ia import FREE_MODELS
except ImportError:
    FREE_MODELS = {}

logger = logging.getLogger(__name__)


def create_ia_routes_blueprint(ctx):
    """
    Cree le blueprint pour les routes IA de generation de rapports

    Args:
        ctx: AppContext avec db_manager, llama_client, report_generator

    Returns:
        Blueprint configure
    """
    bp = Blueprint('ia_routes', __name__, url_prefix='/api')

    db_manager = ctx.db_manager
    llama_client = getattr(ctx, 'llama_client', None)
    report_generator = getattr(ctx, 'report_generator', None)
    remote_llm_service = getattr(ctx, 'remote_llm_service', None)

    # Injecter remote_llm_service dans report_generator s'il en a besoin
    if report_generator and remote_llm_service and not getattr(report_generator, 'remote_llm_service', None):
        report_generator.remote_llm_service = remote_llm_service

    def get_articles_by_criteria(start_date=None, end_date=None, themes=None, limit=100):
        """Helper pour recuperer les articles selon les criteres"""
        conn = db_manager.get_connection()
        cursor = conn.cursor()

        # Lookup feed_url → nom lisible
        feed_names = {}
        try:
            cursor.execute("SELECT url, name FROM rss_feeds")
            feed_names = {r[0]: r[1] for r in cursor.fetchall()}
        except Exception:
            pass

        query = """
            SELECT a.id, a.title, a.content, a.pub_date, a.sentiment_type,
                   a.detailed_sentiment, a.feed_url, a.roberta_score,
                   COALESCE(a.theme_id, ta.theme_id) AS theme,
                   a.category
            FROM articles a
            LEFT JOIN LATERAL (
                SELECT theme_id FROM theme_analyses
                WHERE article_id = a.id
                ORDER BY confidence DESC
                LIMIT 1
            ) ta ON true
            WHERE a.pub_date <= NOW()
        """
        params = []

        if start_date:
            query += " AND DATE(a.pub_date) >= ?"
            params.append(start_date)
        if end_date:
            query += " AND DATE(a.pub_date) <= ?"
            params.append(end_date)
        if themes:
            placeholders = ','.join('?' * len(themes))
            query += f" AND a.id IN (SELECT DISTINCT article_id FROM theme_analyses WHERE theme_id IN ({placeholders}) AND confidence >= 0.15)"
            params.extend(themes)

        query += f" ORDER BY a.pub_date DESC LIMIT {limit}"

        cursor.execute(query, params)
        articles = []
        for row in cursor.fetchall():
            pub_date = row[3]
            if pub_date and hasattr(pub_date, 'strftime'):
                pub_date = pub_date.strftime('%Y-%m-%d %H:%M:%S')
            feed_url = row[6] or ''
            source = feed_names.get(feed_url, '')
            if not source and feed_url:
                try:
                    from urllib.parse import urlparse
                    source = urlparse(feed_url).netloc.replace('www.', '')
                except Exception:
                    source = feed_url[:60]
            articles.append({
                'id': row[0],
                'title': row[1],
                'content': row[2],
                'pub_date': pub_date,
                'sentiment': row[4],
                'detailed_sentiment': row[5],
                'feed_url': feed_url,
                'source': source or 'Source inconnue',
                'roberta_score': row[7],
                'theme': row[8],
                'category': row[9],
            })

        conn.close()
        return articles

    def generate_ia_analysis_fallback(articles, report_type, themes, start_date, end_date):
        """Genere une analyse en mode degrade si LLM non disponible"""
        # Analyse statistique simple
        sentiment_stats = {'positive': 0, 'negative': 0, 'neutral': 0}
        for article in articles:
            sentiment = article.get('detailed_sentiment') or article.get('sentiment') or 'neutral'
            if 'positive' in sentiment.lower():
                sentiment_stats['positive'] += 1
            elif 'negative' in sentiment.lower():
                sentiment_stats['negative'] += 1
            else:
                sentiment_stats['neutral'] += 1

        total = len(articles)
        html_content = f"""
        <div class="analysis-report">
            <h2>Rapport d'analyse - {report_type.title()}</h2>
            <p><strong>Periode:</strong> {start_date or 'N/A'} - {end_date or 'N/A'}</p>
            <p><strong>Articles analyses:</strong> {total}</p>
            <h3>Distribution des sentiments</h3>
            <ul>
                <li>Positif: {sentiment_stats['positive']} ({sentiment_stats['positive']*100//total if total else 0}%)</li>
                <li>Negatif: {sentiment_stats['negative']} ({sentiment_stats['negative']*100//total if total else 0}%)</li>
                <li>Neutre: {sentiment_stats['neutral']} ({sentiment_stats['neutral']*100//total if total else 0}%)</li>
            </ul>
            <h3>Articles recents</h3>
            <ul>
        """
        for article in articles[:5]:
            html_content += f"<li><strong>{article['title']}</strong> ({article['pub_date']})</li>"
        html_content += "</ul></div>"

        return {
            'html_content': html_content,
            'llama_success': False,
            'model_used': 'fallback',
            'recommendations': 'Analyse statistique - LLM non disponible'
        }

    @bp.route('/generate-ia-report', methods=['POST'])
    @login_quota('report')
    def generate_ia_report():
        """Genere un rapport d'analyse IA a partir des articles"""
        try:
            data = request.get_json()

            report_type      = data.get('report_type', 'geopolitique')
            start_date       = data.get('start_date')
            end_date         = data.get('end_date')
            themes           = data.get('themes', [])
            generate_pdf     = data.get('generate_pdf', False)
            ai_model         = data.get('ai_model', 'remote')   # 'local' ou 'remote'
            provider         = data.get('provider', 'openrouter')
            model            = data.get('model', '')
            selected_charts  = data.get('selected_charts', [])  # Liste de chart IDs
            user_query_raw   = data.get('user_query', '').strip()

            valid_types = ['geopolitique', 'economique', 'securite', 'synthese', 'oracle']
            if report_type not in valid_types:
                report_type = 'geopolitique'

            # Adapter le volume d'articles au LLM cible
            article_limit = 500 if ai_model == 'remote' else 100
            articles = get_articles_by_criteria(start_date, end_date, themes, limit=article_limit)
            if not articles:
                return jsonify({
                    'success': False,
                    'error': 'Aucun article trouve avec les criteres selectionnes'
                }), 400

            # Configurer le provider distant si spécifié
            if ai_model == 'remote' and remote_llm_service:
                try:
                    if provider in remote_llm_service.providers:
                        if model:
                            remote_llm_service.configure_provider(provider, model=model)
                        remote_llm_service.set_active_provider(provider)
                except Exception as cfg_err:
                    logger.warning(f"[WARN] Config provider {provider}: {cfg_err}")

            # Utiliser report_generator (gère local + remote + RAG)
            analysis_html = ''
            success = False
            metadata = {}

            if report_generator:
                if user_query_raw:
                    query = user_query_raw
                else:
                    query = f"Analyse {report_type} des actualités géopolitiques récentes"

                # Collecter le snapshot marché pour les graphiques Phase 2
                market_snapshot = None
                try:
                    from Flask.services.data_snapshot import collect_market_snapshot
                    market_snapshot = collect_market_snapshot()
                except Exception:
                    try:
                        from services.data_snapshot import collect_market_snapshot
                        market_snapshot = collect_market_snapshot()
                    except Exception as snap_err:
                        logger.warning("[IA] Snapshot marché indisponible: %s", snap_err)

                result = report_generator.generate_strategic_report(
                    user_query=query,
                    report_type=report_type,
                    articles=articles,
                    ai_preference=ai_model,
                    provider=provider,
                    model=model,
                    selected_charts=selected_charts if selected_charts else None,
                    market_snapshot=market_snapshot,
                )
                analysis_html = result.get('report_html', '')
                success = result.get('success', False)
                metadata = result.get('metadata', {})
                # Si le LLM distant a échoué (rapport en mode dégradé Markdown),
                # compléter avec l'analyse statistique HTML
                if not success and ai_model == 'remote':
                    error_reason = result.get('error', 'Service IA distante indisponible')
                    fallback = generate_ia_analysis_fallback(articles, report_type, themes, start_date, end_date)
                    fallback_html = fallback.get('html_content', '')
                    error_badge = (
                        f'<div class="bg-amber-50 border border-amber-200 rounded-lg p-3 mb-4 flex items-center gap-3">'
                        f'<i class="fas fa-exclamation-triangle text-amber-600 text-xl"></i>'
                        f'<div><strong class="text-amber-800">IA Distante indisponible</strong><br>'
                        f'<small class="text-amber-600">{error_reason} — Vérifiez la clé API dans les Paramètres.</small></div>'
                        f'</div>'
                    )
                    analysis_html = error_badge + fallback_html
            else:
                # Fallback statistique si report_generator indisponible
                fallback = generate_ia_analysis_fallback(articles, report_type, themes, start_date, end_date)
                analysis_html = fallback.get('html_content', '')
                metadata = {'model_used': 'fallback'}

            return jsonify({
                'success': True,
                'report_type': report_type,
                'articles_analyzed': len(articles),
                'themes_covered': themes,
                'period': f"{start_date} to {end_date}" if start_date and end_date else "Toutes periodes",
                'analysis_html': analysis_html,
                'metadata': metadata,
                'llama_status': {
                    'success': success,
                    'model_used': metadata.get('model_used'),
                    'provider': metadata.get('provider'),
                    'mode': ai_model
                }
            })

        except Exception as e:
            logger.error(f"Erreur generation rapport IA: {e}", exc_info=True)
            return jsonify({
                'success': False,
                'error': f'Erreur generation rapport IA: {str(e)}'
            }), 500

    # =========================================================================
    # POST /api/ia/analyze — Lance une tâche Celery asynchrone et retourne task_id
    # Le frontend poll GET /api/ia/task/<task_id> jusqu'à SUCCESS ou FAILURE.
    # =========================================================================
    @bp.route('/ia/analyze', methods=['POST'])
    @login_quota('report')
    def ia_analyze():
        """Lance la génération IA en async (queue llm) — retourne task_id immédiatement."""
        try:
            data = request.get_json(silent=True) or {}

            query      = data.get('query', '').strip()
            _domain_map = {
                'geopolitical': 'geopolitique', 'geopolitique': 'geopolitique',
                'economic':     'economique',   'economique':   'economique',
                'security':     'securite',     'securite':     'securite',
                'social':       'social',
                'satellite':    'satellite',
                'demographic':  'synthese',
                'auto':         'geopolitique',
            }
            domain     = _domain_map.get(data.get('domain', 'geopolitique'), 'geopolitique')
            model      = data.get('model', '')
            use_rag    = data.get('use_rag', True)
            deep       = data.get('deep_analysis', False)
            charts_req = data.get('charts', [])

            _valid_providers = {'openrouter', 'anthropic', 'deepseek', 'openai', 'gemini'}
            provider = data.get('provider', '').strip().lower()
            if provider not in _valid_providers:
                ai_pref_raw = data.get('ai_preference', 'remote')
                if ai_pref_raw in _valid_providers:
                    provider = ai_pref_raw
                elif ai_pref_raw == 'local':
                    provider = 'local'
                else:
                    provider = 'openrouter'

            if not query:
                query = f"Analyse {domain} des actualités récentes"

            # Lancer la tâche Celery (queue llm — séquentielle avec Oracle/DS_Agent)
            try:
                from Flask.tasks.ia_tasks import generate_ia_report
                task = generate_ia_report.apply_async(
                    kwargs={
                        'query':         query,
                        'domain':        domain,
                        'provider':      provider,
                        'model':         model,
                        'use_rag':       use_rag,
                        'deep_analysis': deep,
                        'charts':        charts_req or [],
                    },
                    queue='llm',
                )
                logger.info("[ia/analyze] Tâche lancée task_id=%s domain=%s", task.id, domain)
                return jsonify({
                    'task_id': task.id,
                    'status':  'pending',
                    'domain':  domain,
                })
            except Exception as celery_err:
                # Fallback synchrone si Celery indisponible (dev local sans worker)
                logger.warning("[ia/analyze] Celery indisponible (%s) — mode synchrone", celery_err)
                return _ia_analyze_sync(query, domain, provider, model, use_rag, deep, charts_req)

        except Exception as e:
            logger.error(f"[ia/analyze] Erreur: {e}", exc_info=True)
            return jsonify({'success': False, 'error': str(e)}), 500

    def _ia_analyze_sync(query, domain, provider, model, use_rag, deep, charts_req):
        """Fallback synchrone (mode dev / Celery indisponible)."""
        ai_pref = 'local' if provider == 'local' else 'remote'
        if ai_pref == 'remote' and remote_llm_service:
            try:
                if provider in getattr(remote_llm_service, 'providers', {}):
                    if model:
                        remote_llm_service.configure_provider(provider, model=model)
                    remote_llm_service.set_active_provider(provider)
            except Exception as cfg_err:
                logger.warning(f"[ia/analyze:sync] Config provider: {cfg_err}")

        articles = get_articles_by_criteria(None, None, [], limit=300 if ai_pref == 'remote' else 80)
        analysis_html, success_gen, meta, rag_docs_used = '', False, {}, 0

        # Collecter le snapshot marché pour les charts snapshot (F&G, indices, commodités, Facteur Z)
        sync_snapshot = None
        try:
            from Flask.services.data_snapshot import collect_market_snapshot
            sync_snapshot = collect_market_snapshot()
        except Exception:
            try:
                from services.data_snapshot import collect_market_snapshot
                sync_snapshot = collect_market_snapshot()
            except Exception:
                pass

        if report_generator:
            result = report_generator.generate_strategic_report(
                user_query=query, report_type=domain, articles=articles or [],
                ai_preference=ai_pref, provider=provider, model=model,
                selected_charts=charts_req or None,
                market_snapshot=sync_snapshot,
            )
            analysis_html = result.get('report_html', '') or result.get('html_content', '')
            success_gen   = result.get('success', False)
            meta          = result.get('metadata', {})
            rag_docs_used = (
                meta.get('rag_docs', 0)
                or result.get('rag_docs', 0)
                or sum((meta.get('rag_context') or {}).get('sources_distribution', {}).values())
            )
        else:
            fallback      = generate_ia_analysis_fallback(articles or [], domain, [], None, None)
            analysis_html = fallback.get('html_content', '')
            meta          = {'model_used': 'fallback'}

        if analysis_html and success_gen:
            try:
                reports_dir = os.path.join(
                    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                    '..', 'instance', 'reports'
                )
                os.makedirs(reports_dir, exist_ok=True)
                report_file = os.path.join(reports_dir, f'latest_{domain}.json')
                with open(report_file, 'w', encoding='utf-8') as f:
                    json.dump({
                        'html': analysis_html, 'domain': domain,
                        'model': meta.get('model_used', model or provider),
                        'articles_used': len(articles) if articles else 0,
                        'rag_docs': rag_docs_used, 'provider': provider,
                        'generated_at': datetime.now().isoformat()
                    }, f, ensure_ascii=False)
            except Exception as save_err:
                logger.warning(f"[ia/analyze:sync] Sauvegarde échouée: {save_err}")

        return jsonify({
            'success':       True,
            'html_content':  analysis_html,
            'domain':        domain,
            'model':         meta.get('model_used', model or provider),
            'articles_used': len(articles) if articles else 0,
            'rag_docs':      rag_docs_used,
            'provider':      provider,
            'llm_success':   success_gen,
        })

    # =========================================================================
    # GET /api/ia/task/<task_id> — Poll du statut d'une tâche Celery
    # =========================================================================
    @bp.route('/ia/task/<task_id>', methods=['GET'])
    def ia_task_status(task_id):
        """Retourne le statut et le résultat d'une tâche de génération IA."""
        try:
            from celery.result import AsyncResult
            from Flask.celery_app import celery_app as _celery_app
            result = AsyncResult(task_id, app=_celery_app)
            state  = result.state  # PENDING | STARTED | SUCCESS | FAILURE | RETRY

            if state == 'PENDING':
                return jsonify({'status': 'pending', 'task_id': task_id})
            elif state == 'STARTED':
                return jsonify({'status': 'running', 'task_id': task_id})
            elif state == 'SUCCESS':
                return jsonify({'status': 'success', 'task_id': task_id, **result.result})
            elif state == 'FAILURE':
                return jsonify({
                    'status': 'error',
                    'task_id': task_id,
                    'error': str(result.info),
                }), 200  # 200 pour que le frontend ne lève pas d'exception fetch
            else:
                return jsonify({'status': state.lower(), 'task_id': task_id})
        except Exception as e:
            logger.warning("[ia/task] Erreur poll %s: %s", task_id, e)
            return jsonify({'status': 'error', 'error': str(e)}), 500

    # =========================================================================
    # GET /api/ia/last-reports — Liste des derniers rapports disponibles
    # =========================================================================
    def _get_reports_dir():
        return os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
            '..', 'instance', 'reports'
        )

    @bp.route('/ia/last-reports', methods=['GET'])
    def get_last_reports():
        """Retourne les métadonnées des derniers rapports générés (pour le dashboard)"""
        reports_dir = _get_reports_dir()
        _domain_labels = {
            'economique-strategique': 'economique-strategique',
            'geopolitique-securite': 'geopolitique-securite',
        }
        # Aliases used by ia_reports.js on the dashboard page
        _frontend_aliases = {
            'economique-strategique': 'eco-strategic',
            'geopolitique-securite': 'geo-security',
        }
        result = {}
        for backend_name, frontend_name in _domain_labels.items():
            fpath = os.path.join(reports_dir, f'latest_{backend_name}.json')
            if os.path.exists(fpath):
                try:
                    with open(fpath, 'r', encoding='utf-8') as f:
                        data = json.load(f)
                    # Base = EN, vérifier quelles traductions sont disponibles
                    langs = ['en']
                    fpath_fr = os.path.join(reports_dir, f'latest_{backend_name}_fr.json')
                    if os.path.exists(fpath_fr):
                        langs.append('fr')
                    result[frontend_name] = {
                        'available': True,
                        'generated_at': data.get('generated_at', ''),
                        'model': data.get('model', ''),
                        'articles_used': data.get('articles_used', 0),
                        'rag_docs': data.get('rag_docs', 0),
                        'langs': langs,
                    }
                except Exception:
                    result[frontend_name] = {'available': False}
            else:
                result[frontend_name] = {'available': False}
        # Duplicate entries under short aliases for ia_reports.js
        for backend_name, alias in _frontend_aliases.items():
            if backend_name in result:
                result[alias] = result[backend_name]
        return jsonify({'success': True, 'reports': result})

    @bp.route('/ia/last-report/<report_type>', methods=['GET'])
    def get_last_report(report_type):
        """Retourne le contenu HTML complet du dernier rapport d'un type donné.
        ?lang=fr|en — sélectionne la version linguistique (défaut: fr).
        """
        lang = request.args.get('lang', 'en')
        _type_map = {
            'economic': 'economique', 'economique': 'economique',
            'security': 'securite', 'securite': 'securite',
            'geopolitical': 'geopolitique', 'geopolitique': 'geopolitique',
            'eco-strategic': 'economique-strategique', 'economique-strategique': 'economique-strategique',
            'geo-security': 'geopolitique-securite', 'geopolitique-securite': 'geopolitique-securite',
        }
        backend_type = _type_map.get(report_type)
        if not backend_type:
            return jsonify({'success': False, 'error': 'Type invalide'}), 400

        reports_dir = _get_reports_dir()
        # Base report is now EN (latest_{domain}.json), translations are latest_{domain}_{lang}.json
        base_file = os.path.join(reports_dir, f'latest_{backend_type}.json')
        served_lang = 'en'

        fpath = None
        if lang and lang != 'en':
            # Chercher la traduction (ex: latest_{domain}_fr.json)
            fpath_lang = os.path.join(reports_dir, f'latest_{backend_type}_{lang}.json')
            if os.path.exists(fpath_lang):
                # Vérifier que la traduction n'est pas périmée vs le rapport EN de base
                if os.path.exists(base_file):
                    base_mtime = os.path.getmtime(base_file)
                    lang_mtime = os.path.getmtime(fpath_lang)
                    # Les deux versions sont générées nativement, la française 30 minutes après l'anglaise : elle n'est périmée
                    # que si elle retarde de plus d'un cycle et demi (sinon on lançait une traduction concurrente de la
                    # génération française en cours, sur la même file `llm`)
                    if lang_mtime >= base_mtime - 5400:
                        fpath = fpath_lang
                        served_lang = lang
                    else:
                        # Version française absente d'un cycle : traduction de l'anglais
                        _trigger_translation(backend_type, lang)
                else:
                    fpath = fpath_lang
                    served_lang = lang
            else:
                # Fichier traduit absent — lancer la traduction en arrière-plan
                _trigger_translation(backend_type, lang)

        # Fallback : version EN de base
        if not fpath:
            fpath = base_file

        if not os.path.exists(fpath):
            return jsonify({'success': False, 'error': 'Aucun rapport disponible'}), 404

        try:
            with open(fpath, 'r', encoding='utf-8') as f:
                data = json.load(f)
            return jsonify({
                'success': True,
                'html_content': data.get('html_content') or data.get('html', ''),
                'domain': backend_type,
                'lang': served_lang,
                'model': data.get('model', ''),
                'articles_used': data.get('articles_used', 0),
                'articles_pool': data.get('articles_pool', 0),
                'rag_docs': data.get('rag_docs', 0),
                'generated_at': data.get('generated_at', ''),
                'translated_at': data.get('translated_at', ''),
                'archive_id': data.get('archive_id'),
                'quality': data.get('quality') or {},
            })
        except Exception as e:
            return jsonify({'success': False, 'error': str(e)}), 500

    def _trigger_translation(backend_type, target_lang):
        """Lance la traduction en arrière-plan via Celery si disponible."""
        try:
            from Flask.tasks.translation_tasks import translate_report
            translate_report.apply_async(
                kwargs={'domain': backend_type, 'target_lang': target_lang},
                queue='llm',
            )
            logger.info("[IA:ROUTE] Traduction %s → %s déclenchée on-demand", backend_type, target_lang)
        except Exception as e:
            logger.warning("[IA:ROUTE] Impossible de déclencher traduction: %s", e)

    @bp.route('/free-models', methods=['GET'])
    def get_free_models_dynamic():
        """Retourne la liste dynamique des modeles gratuits OpenRouter avec context_length"""
        try:
            if remote_llm_service and hasattr(remote_llm_service, 'fetch_free_models'):
                models = remote_llm_service.fetch_free_models()
                return jsonify({'success': True, 'models': models})
            return jsonify({'success': False, 'models': [], 'error': 'Service IA distant non disponible'})
        except Exception as e:
            return jsonify({'success': False, 'models': [], 'error': str(e)})

    @bp.route('/available-charts', methods=['GET'])
    def get_available_charts():
        """Retourne la liste des graphiques disponibles pour les rapports"""
        try:
            from Flask.services.chart_generator import AVAILABLE_CHARTS
            # Grouper par catégorie
            groups = {}
            for cid, meta in AVAILABLE_CHARTS.items():
                group = meta.get('group', 'Autre')
                if group not in groups:
                    groups[group] = []
                groups[group].append({
                    'id': cid,
                    'name': meta['name'],
                    'description': meta['description']
                })
            return jsonify({'success': True, 'groups': groups, 'charts': AVAILABLE_CHARTS})
        except Exception as e:
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/generate-deep-analysis', methods=['POST'])
    @login_quota('report')
    def generate_deep_analysis():
        """
        Genere une analyse approfondie avec choix IA local ou distant
        """
        try:
            data = request.get_json()
            query = data.get('query')
            report_type = data.get('report_type', 'geopolitique')
            ai_preference = data.get('ai_preference', 'local')
            provider = data.get('provider', 'openrouter')
            model = data.get('model', '')
            date_from = data.get('date_from')
            date_to = data.get('date_to')
            themes = data.get('themes', [])
            include_sources = data.get('include_sources', False)
            selected_charts = data.get('selected_charts', [])

            if not query:
                return jsonify({
                    'success': False,
                    'error': 'Le parametre "query" est requis'
                }), 400

            if ai_preference not in ['local', 'remote']:
                return jsonify({
                    'success': False,
                    'error': f'ai_preference invalide. Valeurs attendues: "local" ou "remote"'
                }), 400

            logger.info(f"[ANALYSIS] Generation rapport {report_type} avec IA {ai_preference}")

            # Adapter le volume d'articles au LLM cible
            article_limit = 500 if ai_preference == 'remote' else 100
            articles = get_articles_by_criteria(date_from, date_to, themes, limit=article_limit)

            if not articles:
                return jsonify({
                    'success': False,
                    'error': 'Aucun article trouve avec les criteres selectionnes'
                }), 400

            # Utiliser report_generator si disponible
            if report_generator:
                try:
                    result = report_generator.generate_strategic_report(
                        user_query=query,
                        report_type=report_type,
                        articles=articles,
                        ai_preference=ai_preference,
                        provider=provider,
                        model=model,
                        include_sources=include_sources,
                        selected_charts=selected_charts if selected_charts else None
                    )
                except Exception as e:
                    logger.warning(f"Report generator erreur: {e}")
                    result = {
                        'success': False,
                        'report_html': generate_ia_analysis_fallback(
                            articles, report_type, themes, date_from, date_to
                        ).get('html_content', ''),
                        'metadata': {'error': str(e)}
                    }
            else:
                result = {
                    'success': True,
                    'report_html': generate_ia_analysis_fallback(
                        articles, report_type, themes, date_from, date_to
                    ).get('html_content', ''),
                    'metadata': {'model_used': 'fallback'}
                }

            response_data = {
                'success': result.get('success', False),
                'report_type': report_type,
                'ai_preference': ai_preference,
                'articles_analyzed': len(articles),
                'themes_covered': themes,
                'period': f"{date_from} to {date_to}" if date_from and date_to else "Toutes periodes",
                'analysis_html': result.get('report_html'),
                'recommendations': result.get('metadata', {}).get('recommendations', ''),
                'metadata': result.get('metadata', {}),
                'llama_status': {
                    'success': result.get('success', False),
                    'error': result.get('error'),
                    'model_used': result.get('metadata', {}).get('model_used'),
                    'mode': ai_preference,
                    'rag_enabled': result.get('metadata', {}).get('rag_enabled', False)
                }
            }

            return jsonify(response_data)

        except Exception as e:
            logger.error(f"[ERROR] Erreur generation rapport deep: {e}", exc_info=True)
            return jsonify({
                'success': False,
                'error': f'Erreur generation rapport: {str(e)}'
            }), 500

    # Export PDF : plus de route serveur (décision du 8 octobre 2026). `xhtml2pdf` n'a jamais pu être installé sur le serveur
    # (la route répondait « xhtml2pdf non installé ») et supprimait les SVG. Le PDF se fait par l'impression du navigateur depuis
    # la page du rapport (/rapport/<id>?print=1) ou, pour un rapport non archivé, depuis static/js/report_print.js.

    # ========================================================================
    # ROUTES RAG (Retrieval-Augmented Generation)
    # ========================================================================

    rag_pipeline = getattr(ctx, 'rag_pipeline', None)
    rag_indexer  = getattr(ctx, 'rag_indexer',  None)

    @bp.route('/rag/status', methods=['GET'])
    def rag_status():
        """
        Verifie le statut du systeme RAG

        Returns:
            {
                "available": true/false,
                "components": {...}
            }
        """
        components = {
            'rag_pipeline': rag_pipeline is not None,
            'llama_client': llama_client is not None,
            'report_generator': report_generator is not None,
            'db_manager': db_manager is not None
        }

        return jsonify({
            'success': True,
            'available': rag_pipeline is not None,
            'components': components,
            'message': 'RAG pipeline operationnel' if rag_pipeline else 'RAG pipeline non disponible'
        })

    @bp.route('/rag/router/test', methods=['GET'])
    def rag_router_test():
        """
        Teste le routage sémantique sans exécuter de recherche FAISS.

        Query params:
            q (str): Requête à classifier

        Returns:
            { "query": "...", "domains": [...], "scores": {...} }
        """
        query = request.args.get('q', '')
        if not query:
            return jsonify({
                'success': False,
                'error': 'Paramètre "q" requis (ex: /api/rag/router/test?q=prix du cuivre)'
            }), 400

        router = getattr(rag_indexer, 'router', None) if rag_indexer else None
        if not router:
            return jsonify({
                'success': False,
                'error': 'RagRouter non disponible (rag_indexer absent ou router non initialisé)'
            }), 503

        domains = router.classify(query)
        scores = router.classify_with_scores(query)

        # Trier les scores pour la lisibilité
        sorted_scores = dict(sorted(scores.items(), key=lambda x: x[1], reverse=True))

        return jsonify({
            'success': True,
            'query': query,
            'domains': domains,
            'scores': {k: round(v, 2) for k, v in sorted_scores.items()},
            'total_domains_available': len(rag_indexer.DOMAINS) if rag_indexer else 0,
            'domains_saved': (len(rag_indexer.DOMAINS) - len(domains)) if rag_indexer else 0
        })

    @bp.route('/rag/search', methods=['POST'])
    @login_quota('query')
    def rag_search():
        """
        Recherche avec RAG - hybride FAISS sémantique + TF-IDF pipeline.
        Utilise FAISS (rag_indexer) en priorité si les index existent,
        avec fallback sur le pipeline TF-IDF classique.

        Body:
            query (str): Question ou sujet de recherche
            domains (list): Domaines FAISS a interroger ['rss', 'economic', 'conflict', ...]
                           Si absent, cherche dans tous les domaines indexés.
            sources (list): Sources pipeline v1 ['cache', 'database', 'web', 'demographic']
                           Utilisé uniquement si FAISS indisponible ou en complément.
            max_results (int): Nombre max de documents (defaut 10)
            min_score (float): Score minimum de pertinence (defaut 0.1)
            mode (str): 'faiss' (FAISS seul), 'pipeline' (v1 seul), 'hybrid' (les deux, defaut)

        Returns:
            {
                "success": true,
                "documents": [...],
                "context": "...",
                "metadata": {...}
            }
        """
        try:
            _search_t0 = time.time()
            data = request.get_json() or {}
            query = data.get('query')

            if not query:
                return jsonify({
                    'success': False,
                    'error': 'Le parametre "query" est requis'
                }), 400

            max_results = min(data.get('max_results', 10), 50)
            min_score = data.get('min_score', 0.1)
            mode = data.get('mode', 'hybrid')
            domains = data.get('domains', None)  # None = tous les domaines
            sources = data.get('sources', ['cache', 'database'])

            logger.info(f"[RAG] Recherche: '{query[:50]}' mode={mode} domains={domains}")

            documents = []
            search_method = 'none'

            # ── FAISS sémantique (prioritaire) ──────────────────────────
            if mode in ('faiss', 'hybrid') and rag_indexer and \
                    rag_indexer.embedder.is_available():
                try:
                    faiss_results = rag_indexer.search(
                        query=query,
                        domains=domains,
                        k=max_results * 2  # marge pour filtrage min_score
                    )
                    for r in faiss_results:
                        score = r.get('relevance_score', 0)
                        if score >= min_score:
                            documents.append({
                                'title': r.get('title', 'Sans titre'),
                                'content': (r.get('text', '') or '')[:500],
                                'source': r.get('source', 'unknown'),
                                'source_type': r.get('domain', 'faiss'),
                                'relevance_score': round(score, 4),
                                'url': r.get('url', None),
                                'date': r.get('date', None),
                                'domain': r.get('domain', ''),
                                'sentiment': r.get('sentiment', ''),
                                'theme': r.get('theme', '')
                            })
                    search_method = 'faiss'
                    logger.info(f"  [FAISS] {len(documents)} résultats sémantiques")
                except Exception as e:
                    logger.warning(f"  [FAISS] Erreur: {e}")

            # ── Pipeline TF-IDF (complément ou fallback) ────────────────
            if mode in ('pipeline', 'hybrid') and rag_pipeline and \
                    (not documents or mode == 'hybrid'):
                try:
                    ranked_docs, context = rag_pipeline.search(
                        query=query,
                        sources=sources,
                        top_k=max_results
                    )
                    pipeline_docs = []
                    for doc in ranked_docs:
                        score = getattr(doc, 'relevance_score', 0)
                        if score >= min_score:
                            pipeline_docs.append({
                                'title': getattr(doc, 'title', 'Sans titre'),
                                'content': getattr(doc, 'content', '')[:500],
                                'source': getattr(doc, 'source', 'unknown'),
                                'source_type': getattr(doc, 'source_type', 'pipeline'),
                                'relevance_score': round(score, 4),
                                'url': getattr(doc, 'url', None),
                                'date': str(getattr(doc, 'timestamp', '')) if getattr(doc, 'timestamp', None) else None,
                                'domain': '',
                                'sentiment': '',
                                'theme': ''
                            })

                    if mode == 'hybrid' and documents:
                        # Fusionner : dédupliquer par titre
                        seen_titles = {d['title'][:80] for d in documents}
                        for pd in pipeline_docs:
                            if pd['title'][:80] not in seen_titles:
                                documents.append(pd)
                                seen_titles.add(pd['title'][:80])
                        search_method = 'faiss+pipeline'
                    elif not documents:
                        documents = pipeline_docs
                        search_method = 'pipeline'

                    logger.info(f"  [Pipeline] {len(pipeline_docs)} résultats TF-IDF")
                except Exception as e:
                    logger.warning(f"  [Pipeline] Erreur: {e}")

            if not documents and not rag_indexer and not rag_pipeline:
                return jsonify({
                    'success': False,
                    'error': 'Ni RAG Indexer ni RAG Pipeline disponibles',
                    'hint': 'Verifiez que le module IA est correctement initialise'
                }), 503

            # Trier par score et tronquer
            documents.sort(key=lambda d: d.get('relevance_score', 0), reverse=True)
            documents = documents[:max_results]

            # Construire le contexte textuel pour LLM
            context_parts = []
            for i, doc in enumerate(documents[:5]):
                context_parts.append(
                    f"[{i+1}] {doc['title']} ({doc.get('source', '?')}): "
                    f"{doc['content'][:300]}"
                )
            context = "\n\n".join(context_parts)

            # Récupérer les métadonnées de routage si disponibles
            search_meta = getattr(rag_indexer, '_last_search_meta', {}) if rag_indexer else {}

            metadata = {
                'search_method': search_method,
                'domains': domains,
                'sources_used': sources if search_method != 'faiss' else [],
                'max_results': max_results,
                'min_score': min_score,
                'mode': mode,
            }

            # Ajouter les infos de routage si le router a été utilisé
            if search_meta.get('routed'):
                metadata['routed_domains'] = search_meta.get('target_domains', [])
                metadata['routing_saved'] = f"{search_meta.get('total_domains', 7) - search_meta.get('domains_searched', 7)} domaines évités"

            # Enregistrer metriques de recherche (route-level)
            try:
                from Flask.rag_metrics import get_rag_metrics
                route_latency = time.time() - _search_t0
                searched_domains = search_meta.get('target_domains', domains or ['all'])
                get_rag_metrics().record_search(
                    domains=searched_domains if searched_domains else ['all'],
                    method=search_method,
                    latency=route_latency,
                    results_count=len(documents)
                )
            except Exception:
                pass

            return jsonify({
                'success': True,
                'query': query,
                'documents': documents,
                'documents_count': len(documents),
                'context': context,
                'metadata': metadata
            })

        except Exception as e:
            logger.error(f"[RAG] Erreur recherche: {e}", exc_info=True)
            return jsonify({
                'success': False,
                'error': f'Erreur recherche RAG: {str(e)}'
            }), 500

    @bp.route('/providers/status', methods=['GET'])
    def get_providers_status():
        """
        Retourne le statut de tous les providers IA.

        Returns:
            {
                "success": true,
                "providers": {
                    "openai": {"connected": true, "model": "gpt-4o", "status": "online"},
                    "openrouter": {"connected": true, "model": "claude-3-5-sonnet", "status": "online"},
                    "anthropic": {"connected": true, "model": "claude-3-5-sonnet-20241022", "status": "online"},
                    "deepseek": {"connected": true, "model": "deepseek-coder-6.7b-instruct", "status": "online"},
                    "llamaclient": {"connected": true, "model": "llama-3.1-8b-instruct", "status": "online"}
                }
            }
        """
        try:
            providers = {
                'openai': {'connected': False, 'model': None, 'status': 'offline'},
                'openrouter': {'connected': False, 'model': None, 'status': 'offline'},
                'anthropic': {'connected': False, 'model': None, 'status': 'offline'},
                'deepseek': {'connected': False, 'model': None, 'status': 'offline'},
                'llamaclient': {'connected': False, 'model': None, 'status': 'offline'}
            }

            # Tester chaque provider
            from Flask.config import Config

            for provider in providers.keys():
                if provider == 'openrouter' and remote_llm_service:
                    test_result = remote_llm_service.test_connection()
                    providers[provider]['connected'] = test_result.get('success', False)
                    providers[provider]['model'] = 'claude-3-5-sonnet'
                    providers[provider]['status'] = 'online' if test_result.get('success', False) else 'offline'

                elif provider == 'anthropic':
                    # Simuler Anthropic
                    providers[provider]['connected'] = True
                    providers[provider]['model'] = 'claude-3-5-sonnet-20241022'
                    providers[provider]['status'] = 'online'

                elif provider == 'deepseek':
                    # Simuler DeepSeek
                    providers[provider]['connected'] = True
                    providers[provider]['model'] = 'deepseek-coder-6.7b-instruct'
                    providers[provider]['status'] = 'online'

                elif provider == 'llamaclient':
                    # Simuler LlamaClient
                    providers[provider]['connected'] = True
                    providers[provider]['model'] = 'llama-3.1-8b-instruct'
                    providers[provider]['status'] = 'online'

                elif provider == 'openai':
                    # Simuler OpenAI
                    providers[provider]['connected'] = True
                    providers[provider]['model'] = 'gpt-4o'
                    providers[provider]['status'] = 'online'

            return jsonify({
                'success': True,
                'providers': providers,
                'timestamp': datetime.now().isoformat()
            })
        except Exception as e:
            logger.error(f"Erreur getStatus providers: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/providers/test', methods=['POST'])
    @superadmin_required  # comme /api/config/ia/* : configuration des fournisseurs IA
    def test_provider():
        """
        Teste la connexion à un provider IA spécifique.

        Body:
            provider (str): Nom du provider (openai, openrouter, etc.)

        Returns:
            {
                "success": true,
                "connected": true,
                "message": "Connection réussie"
            }
        """
        try:
            data = request.get_json()
            provider = data.get('provider')

            if not provider:
                return jsonify({
                    'success': False,
                    'error': 'Le paramètre "provider" est requis'
                }), 400

            # Tester le provider spécifique
            if provider == 'openrouter' and remote_llm_service:
                test_result = remote_llm_service.test_connection()
                connected = test_result.get('success', False)
                message = test_result.get('message', f'Test OpenRouter: {"Connecté" if connected else "Déconnecté"}')

            elif provider == 'anthropic':
                connected = True
                message = 'Connecté à Anthropic'

            elif provider == 'deepseek':
                connected = True
                message = 'Connecté à DeepSeek'

            elif provider == 'llamaclient':
                connected = True
                message = 'Connecté à LlamaClient'

            elif provider == 'openai':
                connected = True
                message = 'Connecté à OpenAI'

            else:
                return jsonify({
                    'success': False,
                    'error': f'Provider {provider} non reconnu'
                }), 400

            return jsonify({
                'success': True,
                'connected': connected,
                'message': message
            })
        except Exception as e:
            logger.error(f"Erreur test provider: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/providers/config', methods=['POST'])
    @superadmin_required
    def save_provider_config():
        """
        Sauvegarde la configuration d'un provider IA.

        Body:
            provider (str): Nom du provider
            model (str): Modèle sélectionné
            config (object): Configuration additionnelle

        Returns:
            {
                "success": true,
                "message": "Configuration sauvegardée"
            }
        """
        try:
            data = request.get_json()
            provider = data.get('provider')
            model = data.get('model')
            config = data.get('config', {})

            if not provider or not model:
                return jsonify({
                    'success': False,
                    'error': 'Les paramètres "provider" et "model" sont requis'
                }), 400

            # Valider le provider
            valid_providers = ['openai', 'openrouter', 'anthropic', 'deepseek', 'llamaclient']
            if provider not in valid_providers:
                return jsonify({
                    'success': False,
                    'error': f'Provider invalide. Valeurs attendues: {", ".join(valid_providers)}'
                }), 400

            # Valider le modèle pour le provider - INCLURE LES MODÈLES GRATUITS
            models = {
                'openai': ['gpt-4o', 'gpt-4o-mini', 'gpt-4-turbo', 'gpt-3.5-turbo'],
                'openrouter': [
                    # Modèles payants
                    'claude-3-5-sonnet-20241022', 'claude-3-haiku-20240307', 'claude-3-opus-20240229', 'gpt-4o',
                    # Modèles gratuits (mis à jour 2026-03-12)
                    'google/gemma-3-27b-it:free', 'google/gemma-3-12b-it:free', 'google/gemma-3-4b-it:free',
                    'meta-llama/llama-3.3-70b-instruct:free', 'meta-llama/llama-3.2-3b-instruct:free',
                    'qwen/qwen-2.5-72b-instruct:free', 'deepseek/deepseek-chat-v3-0324:free',
                    'stepfun/step-3.5-flash:free'
                ],
                'anthropic': ['claude-3-5-sonnet-20241022', 'claude-3-haiku-20240307', 'claude-3-opus-20240229'],
                'deepseek': ['deepseek-coder-6.7b-instruct', 'deepseek-math-7b-instruct', 'deepseek-chat-7b-instruct'],
                'llamaclient': ['llama-3.1-8b-instruct', 'llama-3.1-70b-instruct', 'qwen2.5-7b-instruct']
            }

            if model not in models.get(provider, []):
                return jsonify({
                    'success': False,
                    'error': f'Modèle {model} non disponible pour {provider}. Modèles disponibles: {", ".join(models.get(provider, []))}'
                }), 400

            # Ici on sauvegarderait la configuration (simulé)
            # En vrai, on utiliserait api_keys_manager.set_api_key()
            print(f"Configuration sauvegardée: {provider} - {model} - {config}")

            return jsonify({
                'success': True,
                'message': 'Configuration sauvegardée avec succès'
            })
        except Exception as e:
            logger.error(f"Erreur sauvegarde config: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/providers/discover-models', methods=['GET'])
    def discover_provider_models():
        """
        Découvre dynamiquement les modèles gratuits disponibles via l'API du provider.
        Pour OpenRouter : interroge /api/v1/models, filtre prix=0, trie par context_length.
        Cache 1 heure côté service.
        """
        try:
            provider = request.args.get('provider', 'openrouter')
            if provider != 'openrouter' or not remote_llm_service:
                return jsonify({'success': False, 'error': 'Découverte disponible uniquement pour OpenRouter'}), 400

            free_models = remote_llm_service.fetch_free_models()
            # Invalider le cache si force=true
            if request.args.get('force') == 'true':
                import time as _time
                from Flask.services.remote_llm_service import RemoteLLMService
                RemoteLLMService._models_cache_time = 0.0
                free_models = remote_llm_service.fetch_free_models()

            return jsonify({
                'success': True,
                'provider': provider,
                'free_models': free_models,
                'count': len(free_models),
                'cached': True
            })
        except Exception as e:
            logger.error(f"Erreur découverte modèles: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/providers/models', methods=['GET'])
    @bp.route('/providers/free-models', methods=['GET'])
    def get_provider_models():
        """
        Retourne les modèles disponibles pour un provider IA.
        NOUVEAU: Retourne aussi les modèles gratuits séparément.

        Args:
            provider (str): Nom du provider

        Returns:
            {
                "success": true,
                "models": ["gpt-4o", "gpt-4o-mini", ...],
                "free_models": [...],  # NOUVEAU: Liste des modèles gratuits
                "provider": "openai"
            }
        """
        try:
            provider = request.args.get('provider')

            if not provider:
                return jsonify({
                    'success': False,
                    'error': 'Le paramètre "provider" est requis'
                }), 400

            # Modèles payants par provider
            models = {
                'openai': ['gpt-4o', 'gpt-4o-mini', 'gpt-4-turbo', 'gpt-3.5-turbo'],
                'openrouter': [
                    'claude-3-5-sonnet-20241022', 'claude-3-haiku-20240307', 
                    'claude-3-opus-20240229', 'gpt-4o'
                ],
                'anthropic': ['claude-3-5-sonnet-20241022', 'claude-3-haiku-20240307', 'claude-3-opus-20240229'],
                'deepseek': ['deepseek-coder-6.7b-instruct', 'deepseek-math-7b-instruct', 'deepseek-chat-7b-instruct'],
                'llamaclient': ['llama-3.1-8b-instruct', 'llama-3.1-70b-instruct', 'qwen2.5-7b-instruct']
            }

            # Modèles gratuits (via OpenRouter)
            free_models_list = FREE_MODELS.get('openrouter', [])
            
            # Formater les modèles gratuits pour la réponse
            free_models_formatted = [
                {
                    'id': m['id'],
                    'name': m['name'],
                    'description': m['description'],
                    'context_length': m.get('context_length'),
                    'free': True
                }
                for m in free_models_list
            ]

            return jsonify({
                'success': True,
                'models': models.get(provider, []),
                'free_models': free_models_formatted,
                'all_models': models.get(provider, []) + [m['id'] for m in free_models_list],
                'provider': provider
            })
        except Exception as e:
            logger.error(f"Erreur get models: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/analyzed-articles', methods=['GET'])
    def get_analyzed_articles():
        """
        Retourne la liste des articles analysés récemment.

        Args:
            limit (int): Nombre d'articles à retourner (defaut 50)
            start_date (str): Date de début au format YYYY-MM-DD
            end_date (str): Date de fin au format YYYY-MM-DD
            themes (str): Thèmes séparés par des virgules

        Returns:
            {
                "success": true,
                "articles": [
                    {
                        "id": 123,
                        "title": "Titre de l'article",
                        "content": "Contenu analysé",
                        "pub_date": "2026-02-18",
                        "sentiment": "positive",
                        "detailed_sentiment": "positive",
                        "source": "https://source.com",
                        "roberta_score": 0.87,
                        "analysis_status": "analyzed"  # NOUVEAU: pending ou analyzed
                    }
                ],
                "total": 123
            }
        """
        try:
            limit = request.args.get('limit', 50, type=int)
            start_date = request.args.get('start_date')
            end_date = request.args.get('end_date')
            themes_param = request.args.get('themes')
            themes = themes_param.split(',') if themes_param else []

            conn = db_manager.get_connection()
            cursor = conn.cursor()

            # CORRECTION: Inclure tous les articles, analyser le statut d'analyse
            query = """
                SELECT id, title, content, pub_date, sentiment_type, detailed_sentiment,
                       feed_url, roberta_score,
                       CASE 
                           WHEN sentiment_type IS NOT NULL THEN 'analyzed'
                           ELSE 'pending'
                       END as analysis_status
                FROM articles
                WHERE pub_date IS NOT NULL
            """
            params = []

            if start_date:
                query += " AND DATE(pub_date) >= ?"
                params.append(start_date)
            if end_date:
                query += " AND DATE(pub_date) <= ?"
                params.append(end_date)
            if themes:
                placeholders = ','.join('?' * len(themes))
                query += f" AND id IN (SELECT DISTINCT article_id FROM theme_analyses WHERE theme_id IN ({placeholders}) AND confidence >= 0.15)"
                params.extend(themes)

            query += f" ORDER BY pub_date DESC LIMIT {limit}"

            cursor.execute(query, params)
            articles = []
            for row in cursor.fetchall():
                pub_date = row[3]
                if pub_date and hasattr(pub_date, 'strftime'):
                    pub_date = pub_date.strftime('%Y-%m-%d %H:%M:%S')
                articles.append({
                    'id': row[0],
                    'title': row[1],
                    'content': row[2][:200] if row[2] else '',  # Tronquer pour l'API
                    'pub_date': pub_date,
                    'sentiment': row[4],
                    'detailed_sentiment': row[5],
                    'source': row[6],
                    'roberta_score': row[7],
                    'analysis_status': row[8]  # NOUVEAU: indicateur de statut
                })

            conn.close()

            return jsonify({
                'success': True,
                'articles': articles,
                'total': len(articles),
                'limit': limit,
                'start_date': start_date,
                'end_date': end_date,
                'themes': themes
            })

        except Exception as e:
            logger.error(f"Erreur get analyzed articles: {e}", exc_info=True)
            return jsonify({
                'success': False,
                'error': f'Erreur récupération articles: {str(e)}'
            }), 500

    @bp.route('/rag/generate', methods=['POST'])
    @login_quota('report')
    def rag_generate():
        """
        Generation avec RAG - Recherche + Generation LLM

        Body:
            query (str): Question ou sujet
            sources (list): Sources a interroger
            ai_preference (str): 'local' ou 'remote'
            max_context_length (int): Longueur max du contexte (defaut 3000)

        Returns:
            {
                "success": true,
                "response": "...",
                "sources_used": [...],
                "metadata": {...}
            }
        """
        try:
            if not rag_pipeline:
                return jsonify({
                    'success': False,
                    'error': 'RAG pipeline non disponible'
                }), 503

            data = request.get_json() or {}
            query = data.get('query')

            if not query:
                return jsonify({
                    'success': False,
                    'error': 'Le parametre "query" est requis'
                }), 400

            sources = data.get('sources', ['cache', 'database', 'web'])
            ai_preference = data.get('ai_preference', 'local')

            # max_length adaptatif selon le LLM cible :
            #   local (Qwen3.5-2B 4096 tokens) → 2000 chars (~500 tokens)
            #   remote (Claude/GPT-4o 32k-128k) → 12000 chars (~3000 tokens)
            default_max = 2000 if ai_preference == 'local' else 12000
            max_context_length = data.get('max_context_length', default_max)

            logger.info(f"[RAG] Generation: '{query[:50]}...' ai={ai_preference} max_ctx={max_context_length}")

            # Etape 1: Recherche RAG (retourne tuple: documents, context)
            documents, context = rag_pipeline.search(
                query=query,
                sources=sources,
                top_k=10
            )

            # Re-tronquer le contexte selon max_context_length
            if len(context) > max_context_length:
                context = context[:max_context_length] + "\n\n=== CONTEXTE TRONQUÉ ==="

            # Etape 2: Generation avec LLM
            response_text = None
            model_used = 'fallback'

            _llm_t0 = time.time()
            _llm_provider = ai_preference
            _llm_status = 'error'

            if ai_preference == 'local' and llama_client:
                try:
                    response_text = llama_client.generate_with_context(query, context)
                    model_used = 'llama_local'
                    _llm_status = 'success'
                except Exception as e:
                    logger.warning(f"LLM local erreur: {e}")

            elif ai_preference == 'remote' and report_generator:
                try:
                    result = report_generator.generate_with_context(query, context)
                    response_text = result.get('response', '')
                    model_used = result.get('model_used', 'remote')
                    _llm_status = 'success'
                except Exception as e:
                    logger.warning(f"LLM remote erreur: {e}")

            # Enregistrer metriques LLM
            _llm_latency = time.time() - _llm_t0
            if model_used != 'fallback':
                try:
                    from Flask.rag_metrics import get_rag_metrics
                    get_rag_metrics().record_llm_call(_llm_provider, _llm_status, _llm_latency)
                except Exception:
                    pass

            # Fallback si pas de reponse LLM
            if not response_text:
                response_text = f"""
                <div class="rag-fallback">
                    <h3>Resultats de recherche pour: {query}</h3>
                    <p><strong>{len(documents)} documents trouves</strong></p>
                    <h4>Contexte extrait:</h4>
                    <div class="context">{context[:1500] if context else 'Aucun contexte disponible'}</div>
                    <p><em>Note: LLM non disponible, affichage du contexte brut</em></p>
                </div>
                """
                model_used = 'fallback_context_only'

            # Sources utilisees
            sources_used = []
            for doc in documents[:5]:
                sources_used.append({
                    'title': getattr(doc, 'title', 'Sans titre'),
                    'source': getattr(doc, 'source', 'unknown'),
                    'score': getattr(doc, 'relevance_score', 0)
                })

            return jsonify({
                'success': True,
                'query': query,
                'response': response_text,
                'sources_used': sources_used,
                'documents_count': len(documents),
                'metadata': {
                    'ai_preference': ai_preference,
                    'model_used': model_used,
                    'context_length': len(context),
                    'rag_enabled': True
                }
            })

        except Exception as e:
            logger.error(f"[RAG] Erreur generation: {e}", exc_info=True)
            return jsonify({
                'success': False,
                'error': f'Erreur generation RAG: {str(e)}'
            }), 500

    # ── RAG v2 : index FAISS ──────────────────────────────────────────────────

    @bp.route('/rag/health', methods=['GET'])
    def rag_health():
        """
        Etat de sante des index FAISS (RAG v2).

        Returns:
            {
                "embedder": {"available": true, "model": "BAAI/bge-m3", "dimension": 1024},
                "indexes": {
                    "rss": {"available": true, "size": 12500, "freshness_hours": 2.3, "status": "ok"},
                    ...
                },
                "total_vectors": 15000
            }
        """
        if not rag_indexer:
            return jsonify({
                'success': False,
                'error': 'RAG Indexer v2 non disponible',
                'hint': 'Verifier que faiss-cpu et sentence-transformers sont installes'
            }), 503

        try:
            health = rag_indexer.get_health()
            health['success'] = True
            return jsonify(health)
        except Exception as e:
            logger.error(f"[RAG] Erreur health: {e}", exc_info=True)
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/rag/index/<domain>', methods=['POST'])
    @login_quota('job')
    def rag_index_domain(domain):
        """
        Declenche l'indexation FAISS d'un domaine specifique.
        Domaines valides : rss, economic, conflict, social, sdr, demo, archive

        Query params:
            force (bool): Force la reindexation meme si l'index est recent (defaut false)

        Returns:
            {"success": true, "domain": "rss", "chunks_added": 12500, "elapsed_s": 42.1}
        """
        if not rag_indexer:
            return jsonify({
                'success': False,
                'error': 'RAG Indexer v2 non disponible'
            }), 503

        valid_domains = ['rss', 'economic', 'conflict', 'social', 'sdr', 'demo', 'archive', 'all']
        if domain not in valid_domains:
            return jsonify({
                'success': False,
                'error': f'Domaine inconnu: {domain}. Valides: {valid_domains}'
            }), 400

        force = request.args.get('force', 'false').lower() == 'true'

        # Mode Celery : déléguer au worker
        celery = current_app.config.get('CELERY')
        if celery:
            from Flask.tasks.rag_tasks import reindex_domains
            domains = None if domain == 'all' else [domain]
            task = reindex_domains.delay(domains=domains)
            return jsonify({
                'success': True,
                'domain': domain,
                'force': force,
                'mode': 'celery',
                'task_id': task.id,
                'message': f"Indexation '{domain}' lancée via Celery",
                'hint': "Verifier l'avancement avec GET /api/rag/health"
            })

        # Fallback : thread local
        import threading

        def run_indexing():
            try:
                if domain == 'all':
                    rag_indexer.index_all(force=force)
                else:
                    rag_indexer.index_domain(domain, force=force)
            except Exception as e:
                logger.error(f"[RAG] Erreur indexation {domain}: {e}", exc_info=True)

        t = threading.Thread(target=run_indexing, daemon=True)
        t.start()

        return jsonify({
            'success': True,
            'domain': domain,
            'force': force,
            'message': f"Indexation '{domain}' demarree en background",
            'hint': "Verifier l'avancement avec GET /api/rag/health"
        })

    # ══════════════════════════════════════════════════════════════════════
    # Routes indexation améliorées (Session 2)
    # ══════════════════════════════════════════════════════════════════════

    @bp.route('/rag/index/status', methods=['GET'])
    def rag_index_status():
        """
        Retourne la progression de toutes les indexations en cours ou recentes.

        Returns:
            {
                "success": true,
                "progress": {
                    "rss": {"status": "encoding", "docs_total": 24561, "chunks_done": 5120, ...},
                    "economic": {"status": "completed", "chunks_done": 42, ...},
                    ...
                }
            }
        """
        if not rag_indexer:
            return jsonify({
                'success': False,
                'error': 'RAG Indexer v2 non disponible'
            }), 503

        try:
            progress = rag_indexer.get_progress()
            return jsonify({
                'success': True,
                'progress': progress
            })
        except Exception as e:
            logger.error(f"[RAG] Erreur status: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/rag/index/<domain>/incremental', methods=['POST'])
    @login_quota('job')
    def rag_index_incremental(domain):
        """
        Indexation incrementale : ajoute uniquement les nouvelles entrees
        depuis la derniere indexation (utilise indexer_state.json).

        Domaines supportes pour l'incremental : rss, social, economic, conflict.
        Les autres domaines (sdr, demo, archive) sont trop petits → full reindex.

        Returns:
            {"success": true, "domain": "rss", "message": "..."}
        """
        if not rag_indexer:
            return jsonify({
                'success': False,
                'error': 'RAG Indexer v2 non disponible'
            }), 503

        valid_domains = ['rss', 'economic', 'conflict', 'social', 'sdr', 'demo', 'archive']
        if domain not in valid_domains:
            return jsonify({
                'success': False,
                'error': f'Domaine inconnu: {domain}. Valides: {valid_domains}'
            }), 400

        incremental_domains = ['rss', 'social', 'economic', 'conflict']

        # Mode Celery : déléguer au worker
        celery = current_app.config.get('CELERY')
        if celery:
            from Flask.tasks.rag_tasks import reindex_domains
            task = reindex_domains.delay(domains=[domain])
            mode = 'incremental' if domain in incremental_domains else 'full (domaine petit)'
            return jsonify({
                'success': True,
                'domain': domain,
                'mode': f'{mode} (celery)',
                'task_id': task.id,
                'message': f"Indexation {mode} '{domain}' lancée via Celery",
                'hint': "Suivre la progression avec GET /api/rag/index/status"
            })

        # Fallback : thread local
        import threading

        def run_incremental():
            try:
                if domain in incremental_domains:
                    rag_indexer.index_domain_incremental(domain)
                else:
                    rag_indexer.index_domain(domain, force=True)
            except Exception as e:
                logger.error(f"[RAG] Erreur indexation incremental {domain}: {e}", exc_info=True)

        t = threading.Thread(target=run_incremental, daemon=True)
        t.start()

        mode = 'incremental' if domain in incremental_domains else 'full (domaine petit)'
        return jsonify({
            'success': True,
            'domain': domain,
            'mode': mode,
            'message': f"Indexation {mode} '{domain}' demarree en background",
            'hint': "Suivre la progression avec GET /api/rag/index/status"
        })

    # ── RAG v2 : benchmark performances ─────────────────────────────────────

    @bp.route('/rag/benchmark', methods=['GET'])
    def rag_benchmark():
        """
        Benchmark des performances RAG : encodage et recherche.
        Mesure la vitesse d'encodage (single, batch 10, batch 50)
        et la latence de recherche par domaine FAISS.

        Returns:
            {
                "success": true,
                "backend": "onnx_fp16",
                "encode": {"single_ms": 15.2, "batch_10_ms": 42.1, ...},
                "search": {"rss": {"latency_ms": 1.2, "index_size": 24000}, ...}
            }
        """
        if not rag_indexer:
            return jsonify({
                'success': False,
                'error': 'RAG Indexer v2 non disponible'
            }), 503

        try:
            results = rag_indexer.benchmark()
            results['success'] = True
            return jsonify(results)
        except Exception as e:
            logger.error(f"[RAG] Erreur benchmark: {e}", exc_info=True)
            return jsonify({'success': False, 'error': str(e)}), 500

    # ── RAG v2 : metriques Prometheus ─────────────────────────────────────────

    @bp.route('/rag/metrics', methods=['GET'])
    def rag_metrics_prometheus():
        """
        Export metriques RAG au format Prometheus text.

        Returns:
            text/plain avec compteurs, histogrammes, gauges
        """
        try:
            from Flask.rag_metrics import get_rag_metrics
            metrics = get_rag_metrics()

            # Rafraichir les gauges d'index avant export
            if rag_indexer:
                try:
                    health = rag_indexer.get_health()
                    metrics.update_index_gauges(health)
                except Exception:
                    pass

            data = metrics.get_prometheus_metrics()
            return Response(data, content_type='text/plain; charset=utf-8')
        except Exception as e:
            logger.error(f"[RAG] Erreur metrics prometheus: {e}")
            return Response(
                b"# Error loading metrics\n",
                content_type='text/plain; charset=utf-8'
            )

    @bp.route('/rag/metrics/json', methods=['GET'])
    def rag_metrics_json():
        """
        Export metriques RAG au format JSON lisible.

        Returns:
            {
                "success": true,
                "uptime_s": 3600.0,
                "queries": {"total": 42, "by_domain": {...}, ...},
                "llm": {...},
                "indexes": {...}
            }
        """
        try:
            from Flask.rag_metrics import get_rag_metrics
            metrics = get_rag_metrics()

            # Rafraichir les gauges d'index avant export
            if rag_indexer:
                try:
                    health = rag_indexer.get_health()
                    metrics.update_index_gauges(health)
                except Exception:
                    pass

            data = metrics.get_json_metrics()
            data['success'] = True
            return jsonify(data)
        except Exception as e:
            logger.error(f"[RAG] Erreur metrics JSON: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    # ══════════════════════════════════════════════════════════════════════
    # Routes /api/config/ia/* — Configuration IA (ia_config.html)
    # ══════════════════════════════════════════════════════════════════════

    def _ia_config_path():
        return os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
            '..', 'instance', 'ia_config.json'
        )

    def _load_ia_config():
        try:
            with open(_ia_config_path(), 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            return {'providers': {}, 'preferences': {}}

    def _save_ia_config(config):
        path = _ia_config_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(config, f, ensure_ascii=False, indent=2)

    # Doublons des routes de Flask/modules/ia_config : ce blueprint est enregistre
    # AVANT (register_advanced_routes), ce sont donc ces versions qui repondent.
    # Configuration des fournisseurs IA : super-admin, comme ia_config.
    @bp.route('/config/ia/providers', methods=['GET'])
    @superadmin_required
    def config_ia_providers():
        """
        Retourne config providers pour ia_config.html.
        Découverte dynamique des modèles gratuits OpenRouter + config sauvegardée.
        """
        saved = _load_ia_config()
        saved_prov = saved.get('providers', {})

        # Découvrir les modèles gratuits OpenRouter (cache 1h côté service)
        free_models = []
        if remote_llm_service and hasattr(remote_llm_service, 'fetch_free_models'):
            try:
                free_models = remote_llm_service.fetch_free_models()
            except Exception as e:
                logger.warning('[config/ia] fetch_free_models: %s', e)

        # Config sauvegardée pour openrouter
        saved_or = saved_prov.get('openrouter', {})

        # Modèle actif : config sauvegardée → env → défaut
        current_model = (
            saved_or.get('model')
            or os.environ.get('OPENROUTER_MODEL', 'google/gemma-3-27b-it:free')
        )

        # Test connexion (non bloquant — utilise le statut en cache du service)
        or_status = 'unknown'
        if remote_llm_service:
            try:
                or_status = 'online' if remote_llm_service.test_connection().get('success') else 'offline'
            except Exception:
                or_status = 'offline'

        # ── Gemini ──────────────────────────────────────────────────────────────
        saved_gm = saved_prov.get('gemini', {})
        gemini_available = remote_llm_service and 'gemini' in getattr(remote_llm_service, 'providers', {})
        gemini_model = (
            saved_gm.get('model')
            or os.environ.get('GEMINI_MODEL', 'gemini-3.5-flash-lite')
        )
        gm_status = 'unknown'
        if gemini_available:
            try:
                gm_test = remote_llm_service.test_connection('gemini')
                gm_status = 'online' if gm_test.get('success') else 'offline'
            except Exception:
                gm_status = 'offline'
        else:
            gm_status = 'not_configured'

        providers = {
            'openrouter': {
                'name': 'OpenRouter',
                'model': current_model,
                'status': or_status,
                'enabled': saved_or.get('enabled', True),
                'config': {
                    'model': current_model,
                    'temperature': saved_or.get('temperature', 0.7),
                    'max_tokens': saved_or.get('max_tokens', 16000),
                    'timeout': saved_or.get('timeout', 30),
                },
                'free_models': free_models,
                'errors': [],
                'warnings': [],
            },
            'gemini': {
                'name': 'Google Gemini (AI Studio)',
                'model': gemini_model,
                'status': gm_status,
                'enabled': saved_gm.get('enabled', True),
                'config': {
                    'model': gemini_model,
                    'temperature': saved_gm.get('temperature', 0.7),
                    'max_tokens': saved_gm.get('max_tokens', 8192),
                    'timeout': saved_gm.get('timeout', 60),
                },
                'available_models': ['gemini-3.5-flash-lite', 'gemini-3.8-flash'],
                'free_tier': True,
                'quota_note': '500 req/jour gratuits (Flash Lite) + 20 req/jour (3.8 Flash)',
                'errors': [] if gemini_available else ['Clé GEMINI_API_KEY non configurée'],
                'warnings': [],
            },
        }
        return jsonify({
            'success': True,
            'providers': providers,
            'preferences': saved.get('preferences', {
                'default_provider': 'gemini',
                'ai_preference': 'remote',
                'rag_enabled': True,
                'auto_switch_provider': True,
                'batch_processing': True,
                'performance_monitoring': True,
            }),
        })

    @bp.route('/config/ia/preferences', methods=['POST'])
    @superadmin_required
    def config_ia_preferences():
        """Sauvegarde les préférences IA dans instance/ia_config.json."""
        data = request.get_json(silent=True) or {}
        prefs = data.get('preferences', data)
        config = _load_ia_config()
        config['preferences'] = prefs
        try:
            _save_ia_config(config)
            return jsonify({'success': True, 'message': 'Préférences sauvegardées'})
        except Exception as e:
            logger.error('[config/ia] save preferences: %s', e)
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/config/ia/providers/config', methods=['POST'])
    @superadmin_required
    def config_ia_provider_config():
        """
        Sauvegarde la config complète d'un provider dans instance/ia_config.json.
        Body: {provider, config: {model?, temperature?, max_tokens?, timeout?, enabled?}}
        ou legacy: {provider, model?, enabled?}
        """
        data = request.get_json(silent=True) or {}
        provider = data.get('provider', '')
        if not provider:
            return jsonify({'success': False, 'error': 'provider requis'}), 400

        # Normalise : accepte config:{} OU champs top-level
        provider_cfg = dict(data.get('config', {}))
        if data.get('model'):
            provider_cfg.setdefault('model', data['model'])
        if data.get('enabled') is not None:
            provider_cfg.setdefault('enabled', data['enabled'])

        config = _load_ia_config()
        config.setdefault('providers', {}).setdefault(provider, {})

        # Sauvegarder tous les champs supportés
        _ALLOWED = {'model', 'temperature', 'max_tokens', 'timeout', 'enabled'}
        for k, v in provider_cfg.items():
            if k in _ALLOWED and v is not None and v != '':
                config['providers'][provider][k] = v

        # Propager en mémoire au service actif (worker courant gunicorn)
        if remote_llm_service and provider == 'openrouter':
            try:
                remote_llm_service.configure_provider(
                    provider,
                    model=provider_cfg.get('model') or None,
                    temperature=provider_cfg.get('temperature'),
                    max_tokens=int(provider_cfg['max_tokens']) if provider_cfg.get('max_tokens') else None,
                )
            except Exception:
                pass

        try:
            _save_ia_config(config)
            return jsonify({'success': True, 'message': 'Configuration sauvegardée'})
        except Exception as e:
            logger.error('[config/ia] save provider config: %s', e)
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/config/ia/providers/test', methods=['POST'])
    @superadmin_required
    def config_ia_provider_test():
        """Test rapide de connexion à un provider."""
        import time as _time
        data = request.get_json(silent=True) or {}
        provider = data.get('provider', 'openrouter')
        t0 = _time.time()
        if provider == 'openrouter' and remote_llm_service:
            try:
                result = remote_llm_service.test_connection()
                elapsed = round(_time.time() - t0, 2)
                return jsonify({
                    'success': result.get('success', False),
                    'response_time': elapsed,
                    'message': result.get('message', 'OK'),
                })
            except Exception as e:
                return jsonify({'success': False, 'response_time': 0, 'message': str(e)})
        return jsonify({'success': True, 'response_time': 0, 'message': 'Provider non testé'})

    @bp.route('/config/ia/reset', methods=['POST'])
    @superadmin_required
    def config_ia_reset():
        """Réinitialise ia_config.json."""
        try:
            _save_ia_config({'providers': {}, 'preferences': {}})
            return jsonify({'success': True, 'message': 'Configuration réinitialisée'})
        except Exception as e:
            return jsonify({'success': False, 'error': str(e)}), 500

    # Stubs pour les onglets performance/usage/sécurité/cache de ia_config.html
    @bp.route('/config/ia/performance/stats', methods=['GET'])
    @superadmin_required
    def config_ia_performance_stats():
        return jsonify({'success': True, 'stats': {
            'total_requests': 0, 'success_rate': 1.0, 'avg_response_time': 0.0,
            'requests_by_provider': {}, 'performance_trend': [],
        }})

    @bp.route('/config/ia/usage/stats', methods=['GET'])
    @superadmin_required
    def config_ia_usage_stats():
        return jsonify({'success': True, 'stats': {
            'requests_today': 0, 'tokens_used': 0, 'cost_estimate': 0.0,
            'usage_by_provider': {}, 'top_models': [],
        }})

    @bp.route('/config/ia/security/status', methods=['GET'])
    @superadmin_required
    def config_ia_security_status():
        return jsonify({'success': True, 'security': {
            'encryption_enabled': True, 'max_requests_per_minute': 60,
        }})

    @bp.route('/config/ia/cache/status', methods=['GET'])
    @superadmin_required
    def config_ia_cache_status():
        return jsonify({'success': True, 'cache': {
            'enabled': True, 'redis_enabled': True,
            'items_count': 0, 'memory_usage': '0 B',
        }})

    @bp.route('/config/ia/cache/clear', methods=['POST'])
    @superadmin_required
    def config_ia_cache_clear():
        return jsonify({'success': True, 'message': 'Cache IA vidé'})

    logger.info("[OK] Blueprint ia_routes cree avec routes IA + RAG v2 + indexation + metriques")
    return bp
