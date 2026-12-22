# Flask/refactored/rss.py

from multi_source_aggregator import get_multi_source_aggregator
from routes_feeds import create_feeds_blueprint
from rss_manager import RSSManager

def init_rss(app, db_manager):
    rss_manager = None
    multi_source_agg = None

    print("\n[API] Initialisation du Multi-Source Aggregator avec flux RSS de la DB...")
    multi_source_agg = get_multi_source_aggregator(db_manager=db_manager)
    print(f"[OK] Multi-Source Aggregator initialisé avec {len(multi_source_agg.sources)} sources")
    app.config['MULTI_SOURCE_ENABLED'] = True

    # 3. RSS Manager
    rss_manager = RSSManager(db_manager)
    print("[OK] RSSManager initialisé")

    # Store in app.config if needed by other modules
    app.config['RSS_MANAGER'] = rss_manager

    print("\n[RSS] Initialisation du module Gestion des Flux RSS...")
    feeds_api_bp = create_feeds_blueprint(db_manager)
    app.register_blueprint(feeds_api_bp)

    print("[OK] Module Gestion des Flux RSS enregistré avec succès")
    print(f"   • API: http://localhost:5000/api/feeds")
    app.config['FEEDS_MANAGEMENT_ENABLED'] = True
