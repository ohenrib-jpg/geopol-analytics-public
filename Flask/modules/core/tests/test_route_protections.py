"""
Arbitrage des routes d'action (page « Arbitrage des routes ») : chaque vue porte le
contrôle d'accès choisi, placé SOUS ses décorateurs @route (sinon Flask enregistrerait
la fonction non protégée).

La vérification sur l'application complète (create_app, url_map réel, réponses 401 /
403 / 429 de chaque URL, doublons compris) se fait hors CI : elle demande toutes les
dépendances du projet. Ce test garde la trace de l'arbitrage dans le code.
"""

import ast
import os

import pytest

FLASK_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))

# (fichier relatif à Flask/, vue, décorateur attendu)
PROTECTIONS = [
    ('modules/api_monitoring/routes.py', 'reset_stats', 'superadmin_required'),
    ('archiviste_v4/routes/api_routes.py', 'cleanup_cache', 'superadmin_required'),
    ('archiviste_v4/routes/api_routes.py', 'clear_cache', 'superadmin_required'),
    ('archiviste_v4/routes/api_routes.py', 'reset_archiviste_metrics', 'superadmin_required'),
    ('modules/articles/routes.py', 'clear_articles_cache', 'superadmin_required'),
    ('modules/economic/routes_cache.py', 'cleanup_old_cache', 'superadmin_required'),
    ('modules/economic/routes_cache.py', 'invalidate_cache_key', 'superadmin_required'),
    ('modules/economic/routes_cache.py', 'invalidate_cache_pattern', 'superadmin_required'),
    ('modules/economic/routes_cache.py', 'invalidate_cache_source', 'superadmin_required'),
    ('modules/economic/routes_cache.py', 'invalidate_cache_type', 'superadmin_required'),
    ('modules/economic/routes_portfolio.py', 'delete_sector', 'superadmin_required'),
    ('modules/economic/routes_france.py', 'clear_france_cache', 'superadmin_required'),
    ('modules/economic/routes_international.py', 'clear_international_cache', 'superadmin_required'),
    ('modules/economic/routes_macro.py', 'game_theory_conditionals_delete', 'superadmin_required'),
    ('modules/economic/routes_macro.py', 'game_theory_custom_scenarios_delete', 'superadmin_required'),
    # Quant-Lab Game Theory : création et modification des règles et scénarios partagés
    ('modules/economic/routes_macro.py', 'game_theory_conditionals_create', 'superadmin_required'),
    ('modules/economic/routes_macro.py', 'game_theory_conditionals_update', 'superadmin_required'),
    ('modules/economic/routes_macro.py', 'game_theory_custom_scenarios_create', 'superadmin_required'),
    ('modules/economic/routes_watchlist.py', 'remove_by_symbol', 'superadmin_required'),
    ('modules/geopolitical/earthquake_routes.py', 'clear_cache', 'superadmin_required'),
    ('modules/geopolitical/lightning_routes.py', 'clear_cache', 'superadmin_required'),
    ('modules/osome/routes_social.py', 'remove_instance', 'superadmin_required'),
    ('modules/osome/routes_social.py', 'reset_instance_blacklist', 'superadmin_required'),
    ('modules/politico_meter/routes.py', 'api_delete_country', 'superadmin_required'),
    ('modules/politico_meter/routes.py', 'api_delete_personality', 'superadmin_required'),
    ('modules/politico_meter/routes.py', 'api_scan', 'superadmin_required'),
    ('routes_feeds.py', 'reset_feeds', 'superadmin_required'),
    ('modules/satellite/routes.py', 'api_cache_clear', 'superadmin_required'),
    ('sdr/routes_sdr_compat.py', 'delete_custom_server', 'superadmin_required'),
    ('sdr/routes_sdr_dashboard.py', 'manage_frequency', "superadmin_required(methods=('PUT', 'DELETE'))"),
    # Liste de surveillance partagée : ajout et bascule passent en super-admin (arbitrage du 7 octobre ; ils étaient `login_required_json`)
    ('sdr/routes_sdr_dashboard.py', 'add_frequency', 'superadmin_required'),
    ('sdr/routes_sdr_dashboard.py', 'toggle_frequency', 'superadmin_required'),
    ('security_governance/__init__.py', 'cleanup_cache', 'superadmin_required'),
    ('modules/thematic/routes.py', 'delete_theme', 'superadmin_required'),
    ('archiviste_v4/routes/api_routes.py', 'ingest_sources', 'superadmin_required'),
    ('modules/economic/routes_stocks.py', 'manage_user_stocks', "superadmin_required(methods=('POST',))"),
    ('modules/economic/routes_watchlist.py', 'add_to_watchlist', 'superadmin_required'),
    ('modules/economic/routes_watchlist.py', 'add_to_watchlist_named', 'superadmin_required'),
    ('modules/osome/routes.py', 'start_scheduler', 'superadmin_required'),
    ('routes_feeds.py', 'purge_dead_feeds', 'superadmin_required'),
    ('routes_feeds.py', 'suggest_feed_url', 'superadmin_required'),
    ('routes_feeds.py', 'replace_feed_url', 'superadmin_required'),
    ('modules/politico_meter/routes.py', 'api_backfill_source_country', 'superadmin_required'),
    ('modules/politico_meter/routes.py', 'api_feeds_bulk', 'superadmin_required'),
    ('routes_feeds.py', 'add_bulk_feeds', 'superadmin_required'),
    ('routes_feeds.py', 'test_feed', 'superadmin_required'),
    ('modules/thematic/routes_advanced.py', 'import_theme_configuration', 'superadmin_required'),
    ('modules/core/omega_routes.py', 'receive_ds_agent_report', 'superadmin_required'),
    ('modules/core/omega_routes.py', 'update_thresholds', 'superadmin_required'),
    ('modules/economic/routes_stocks.py', 'remove_user_stock', 'superadmin_required'),
    ('modules/economic/routes_watchlist.py', 'remove_from_watchlist', 'superadmin_required'),
    ('modules/economic/routes_watchlist.py', 'update_watchlist_order', 'superadmin_required'),
    ('modules/geopolitical/earthquake_routes.py', 'update_config', 'superadmin_required'),
    ('modules/geopolitical/lightning_routes.py', 'update_config', 'superadmin_required'),
    ('modules/osome/routes.py', 'update_scheduler_config', 'superadmin_required'),
    ('modules/osome/routes.py', 'stop_scheduler', 'superadmin_required'),
    ('routes_feeds.py', 'add_feed', 'superadmin_required'),
    ('routes_feeds.py', 'update_feed', 'superadmin_required'),
    ('routes_feeds.py', 'delete_feed', 'superadmin_required'),
    ('routes_feeds.py', 'update_feeds', 'superadmin_required'),
    ('modules/rss/routes.py', 'legacy_update_feeds', 'superadmin_required'),
    ('modules/thematic/routes.py', 'create_theme', 'superadmin_required'),
    ('modules/thematic/routes.py', 'update_theme', 'superadmin_required'),
    ('modules/thematic/routes_advanced.py', 'update_keyword_weight', 'superadmin_required'),
    ('modules/thematic/routes_advanced.py', 'add_theme_synonym', 'superadmin_required'),
    ('modules/thematic/routes_advanced.py', 'create_advanced_theme', 'superadmin_required'),
    ('modules/economic/routes_portfolio.py', 'create_sector', 'login_required_json'),
    ('modules/economic/routes_portfolio.py', 'update_sector', 'login_required_json'),
    ('sdr/routes_sdr_compat.py', 'add_custom_server', 'login_required_json'),
    ('archiviste_v4/routes/api_routes.py', 'resilient_analysis', "login_quota('report')"),
    # Archives externes : 11 sources interrogées par recherche
    ('archiviste_v4/routes/api_routes.py', 'archive_search', "login_quota('query')"),
    ('modules/articles/routes_batch.py', 'full_analysis_single_article', "login_quota('query')"),
    ('modules/articles/routes_batch.py', 'batch_analyze_coherent', "login_quota('job')"),
    ('modules/articles/routes_batch.py', 'batch_analyze_specific_articles', "login_quota('job')"),
    ('modules/articles/routes_batch.py', 'batch_analyze_bayesian', "login_quota('job')"),
    ('modules/articles/routes_batch.py', 'batch_process_corroboration', "login_quota('job')"),
    ('modules/core/omega_routes.py', 'trigger_sweep', "login_quota('job')"),
    ('modules/demographic/routes.py', 'collect_data', "login_quota('job')"),
    ('modules/economic/routes_indicators.py', 'fetch_financial', "login_quota('query')"),
    ('modules/economic/routes_indicators.py', 'fetch_worldbank', "login_quota('query')"),
    ('modules/economic/routes_portfolio.py', 'get_multiple_quotes', "login_quota('query')"),
    ('modules/economic/routes_international.py', 'refresh_all_international', "login_quota('job')"),
    ('fluxStrategiques/app_integration.py', 'api_trigger_alert_generation', "login_quota('job')"),
    # Flux stratégiques : publier / acquitter une alerte = écriture dans une table GLOBALE (étaient ouvertes aux anonymes)
    ('fluxStrategiques/app_integration.py', 'api_publish_alert', 'superadmin_required'),
    ('fluxStrategiques/app_integration.py', 'api_acknowledge_alert', 'superadmin_required'),
    ('modules/geopolitical/routes.py', 'integrated_analysis', "login_quota('query')"),
    ('modules/geopolitical/routes.py', 'analyze_narrative', "login_quota('query')"),
    ('modules/geopolitical/traffic_routes.py', 'refresh_air_traffic', "login_quota('query')"),
    ('modules/geopolitical/lightning_routes.py', 'trigger_refresh', "login_quota('query')"),
    ('modules/ia/routes.py', 'generate_deep_analysis', "login_quota('report')"),
    ('modules/ia/routes.py', 'generate_ia_report', "login_quota('report')"),
    ('modules/ia/routes.py', 'ia_analyze', "login_quota('report')"),
    ('modules/ia/routes.py', 'rag_generate', "login_quota('report')"),
    ('modules/ia/routes.py', 'rag_index_domain', "login_quota('job')"),
    ('modules/ia/routes.py', 'rag_index_incremental', "login_quota('job')"),
    ('modules/ia/routes.py', 'rag_search', "login_quota('query')"),
    ('learning_routes.py', 'test_prediction', "login_quota('query')"),
    ('learning_routes.py', 'trigger_learning', "login_quota('job')"),
    ('oracle/routes.py', 'oracle_calibration_train', "login_quota('job')"),
    ('oracle/routes.py', 'oracle_refresh', "login_quota('job')"),
    ('oracle/routes.py', 'oracle_validate', "login_quota('job')"),
    ('modules/osome/routes.py', 'analyze_propagation', "login_quota('job')"),
    ('modules/osome/routes_social.py', 'fetch_social_posts', "login_quota('job')"),
    ('modules/osome/routes_social.py', 'fetch_social_posts_compat', "login_quota('job')"),
    ('modules/osome/routes_social.py', 'reanalyze_all_neutral', "login_quota('job')"),
    ('modules/osome/routes_social.py', 'reanalyze_sentiment', "login_quota('job')"),
    ('modules/politico_meter/routes.py', 'api_aggregate', "login_quota('job')"),
    ('modules/politico_meter/routes.py', 'api_scrape_wikipedia', "login_quota('job')"),
    ('routes_geo_entity_integrated.py', 'generate_report', "login_quota('report')"),
    ('modules/satellite/routes.py', 'api_indices_report', "login_quota('report')"),
    ('modules/satellite/routes.py', 'api_yolo_compare', "login_quota('query')"),
    ('modules/satellite/routes.py', 'api_yolo_detect', "login_quota('query')"),
    ('modules/satellite/routes.py', 'api_yolo_detect_sentinel2', "login_quota('query')"),
    ('sdr/routes_sdr_compat.py', 'scan_servers', "login_quota('job')"),
    ('sdr/routes_sdr_compat.py', 'refresh_servers', "login_quota('job')"),
    ('sdr/routes_sdr_api.py', 'report_fft_from_browser', "login_quota('query')"),
    ('sdr/routes_sdr_api.py', 'trigger_scan', "login_quota('job')"),
    ('sdr/routes_sdr_api.py', 'trigger_calibration', "login_quota('job')"),
    ('sdr/routes_sdr_api.py', 'start_monitoring', "login_quota('job')"),
    ('sdr/routes_sdr_realtime.py', 'start_monitoring', "login_quota('job')"),
    ('modules/thematic/__init__.py', 'analyze_text', "login_quota('query')"),
    ('modules/thematic/__init__.py', 'generate_report', "login_quota('query')"),
    ('archiviste_v4/routes/api_routes.py', 'validate_chain', "public_rate_limit('causal_validate', 30, 3600)"),
    ('archiviste_v4/routes/api_routes.py', 'search_documents', "public_rate_limit('archiviste_search', 120, 60)"),
    ('modules/auth/routes.py', 'login', "public_rate_limit('auth_login', 60, 300)"),
    ('modules/auth/routes.py', 'logout', "public_rate_limit('auth_logout', 60, 60)"),
    ('modules/auth/routes.py', 'register', "public_rate_limit('auth_register', 40, 3600)"),
    # Gestion du compte par son titulaire (connexion exigée ; en plus, limite par compte dans le corps de la vue)
    ('modules/auth/routes.py', 'change_password', 'login_required_json'),
    ('modules/auth/routes.py', 'export_data', 'login_required_json'),
    ('modules/auth/routes.py', 'delete_account', 'login_required_json'),
    # Sécurité du compte (lot 4d) : liens reçus par e-mail (visiteurs, limités par adresse IP) et actions du compte connecté
    ('modules/auth/routes.py', 'forgot_password', "public_rate_limit('auth_forgot', 10, 3600)"),
    ('modules/auth/routes.py', 'reset_password', "public_rate_limit('auth_reset', 20, 3600)"),
    ('modules/auth/routes.py', 'confirm_email', "public_rate_limit('auth_confirm', 30, 3600)"),
    ('modules/auth/routes.py', 'resend_verification', 'login_required_json'),
    ('modules/auth/routes.py', 'change_email', 'login_required_json'),
    ('modules/auth/routes.py', 'logout_all', 'login_required_json'),
    ('modules/core/config_routes.py', 'validate_profile', "public_rate_limit('profile_validate', 60, 60)"),
    ('modules/misc_routes/__init__.py', 'contact', "public_rate_limit('contact', 10, 3600)"),
    ('sdr/routes_sdr_api.py', 'search_layers', "public_rate_limit('sdr_layers_search', 120, 60)"),
    # Aperçus de contrôle des bbox portuaires (consomment le quota Copernicus)
    ('modules/economic/routes_macro.py', 'port_bbox_preview_sheet', 'superadmin_required'),
    ('modules/economic/routes_macro.py', 'port_bbox_preview', 'superadmin_required'),
    # Alertes économiques = alertes de compte (propriété vérifiée dans la vue ; lecture publique)
    ('modules/economic/routes_alerts.py', 'create_alert', 'login_required_json'),
    ('modules/economic/routes_alerts.py', 'update_alert', 'login_required_json'),
    ('modules/economic/routes_alerts.py', 'delete_alert', 'login_required_json'),
    ('modules/economic/routes_alerts.py', 'toggle_alert', 'login_required_json'),
    # Moteur d'alertes géopolitiques (en mémoire) : écritures réservées aux comptes
    # Profils de carte PARTAGÉS (fichier du serveur) : préréglages communs, écriture super-admin.
    # Les profils personnels sont une fonction de compte (/auth/map-profiles, @require_registered).
    ('modules/core/config_routes.py', 'create_profile', 'superadmin_required'),
    ('modules/core/config_routes.py', 'update_profile', 'superadmin_required'),
    ('modules/core/config_routes.py', 'delete_profile', 'superadmin_required'),
    ('modules/core/config_routes.py', 'create_profile_from_state', 'superadmin_required'),
    ('modules/geopolitical/routes.py', 'save_profile', 'superadmin_required'),
    ('modules/geopolitical/routes.py', 'create_from_state', 'superadmin_required'),
    ('modules/geopolitical/routes.py', 'delete_profile', 'superadmin_required'),
]

# Lectures classées « coûteuses » par erreur (le mot « triggered ») ou qui ne font que
# lire des valeurs pré-calculées : elles restent publiques, la page les appelle au chargement.
STAY_PUBLIC = [
    ('modules/economic/routes_alerts.py', 'get_triggered'),
    ('modules/osome/routes_social.py', 'compare_rss_vs_social'),
]

ACCESS = ('superadmin_required', 'login_required_json', 'login_quota', 'public_rate_limit')


def _routed_views(path, name):
    tree = ast.parse(open(os.path.join(FLASK_DIR, path), encoding='utf-8').read())
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            decos = [ast.unparse(d) for d in node.decorator_list]
            if any('.route(' in d for d in decos):
                yield decos


@pytest.mark.parametrize('path,view,expected', PROTECTIONS,
                         ids=[f'{p}::{v}' for p, v, _ in PROTECTIONS])
def test_view_carries_arbitrated_protection(path, view, expected):
    views = list(_routed_views(path, view))
    assert views, f'vue introuvable : {path}::{view}'
    for decos in views:
        assert expected in decos, decos
        last_route = max(i for i, d in enumerate(decos) if '.route(' in d)
        assert decos.index(expected) > last_route, 'le contrôle doit être sous @route'


@pytest.mark.parametrize('path,view', STAY_PUBLIC)
def test_read_only_views_stay_public(path, view):
    for decos in _routed_views(path, view):
        assert not any(d.startswith(ACCESS) for d in decos), decos
