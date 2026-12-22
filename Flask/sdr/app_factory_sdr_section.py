# ============================================================
# MODULE SDR MODULAIRE - Nouvelle architecture unifiée
# ============================================================

    print("\n[SDR] Initialisation du module SDR modulaire...")

    try:
        # Obtenir le port depuis app.config
        port = app.config.get('PORT', 5000)

        # Vérifier les dépendances nécessaires
        try:
            import aiohttp
            import numpy as np
            from bs4 import BeautifulSoup
            print("   [OK] Dépendances trouvées: aiohttp, numpy, beautifulsoup4")
        except ImportError as e:
            print(f"   [ERROR] Dépendances manquantes: {e}")
            print("   Installation: pip install aiohttp numpy beautifulsoup4")
            print("   [WARN] Module SDR désactivé (dépendances manquantes)")
            raise

        # Importer le nouveau module SDR modulaire
        try:
            from .sdr.integration import init_sdr_module_for_legacy_app_factory
        except ImportError as e:
            print(f"   [ERROR] Impossible d'importer le module SDR modulaire: {e}")
            print("   [WARN] Tentative de fallback vers l'ancienne structure...")
            raise

        # Initialiser le module SDR avec la nouvelle architecture
        sdr_init_success = init_sdr_module_for_legacy_app_factory(app, db_manager)

        if sdr_init_success:
            print("[OK] Module SDR modulaire initialisé avec succès")
            print(f"   • Dashboard Page: http://localhost:{port}/sdr/dashboard")
            print(f"   • Global Map: http://localhost:{port}/sdr/global")
            print(f"   • Stats Page: http://localhost:{port}/sdr/global/stats")
            print(f"   • API Health: http://localhost:{port}/api/sdr/health")
            print(f"   • API GeoJSON: http://localhost:{port}/api/sdr/geojson")
            print(f"   • API Stations: http://localhost:{port}/api/sdr/stations")
            print(f"   • API Dashboard: http://localhost:{port}/api/sdr/dashboard/summary")
            print(f"   • API Activity: http://localhost:{port}/api/sdr/activity/current")
            print(f"   • API Network: http://localhost:{port}/api/sdr/network/health")

            # Initialiser le module de géocodage (proxy pour contourner CSP)
            try:
                from .geocoding_proxy import init_geocoding
            except ImportError:
                from geocoding_proxy import init_geocoding

            init_geocoding(app)
            print("[OK] Module de géocodage proxy initialisé")
            print(f"   • API Géocodage: http://localhost:{port}/api/geocoding/nominatim")
            print(f"   • API Géocodage inverse: http://localhost:{port}/api/geocoding/reverse")

        else:
            print("[WARN] Module SDR modulaire non initialisé - fallback vers l'ancienne structure")

            # Fallback vers l'ancienne structure pour compatibilité
            try:
                # Importer les anciens modules avec fallback
                try:
                    from Flask.sdr.services.websdr_checker import WebSDRChecker
                except ImportError:
                    from .geopol_data.connectors.websdr_checker import WebSDRChecker

                try:
                    from .geopol_data.connectors.simple_spectrum import SimpleSpectrumAnalyzer
                except ImportError:
                    # Si l'ancien module n'existe pas, créer un analyseur minimal
                    class SimpleSpectrumAnalyzer:
                        def __init__(self, db_manager=None):
                            self.db_manager = db_manager
                            print("   [WARN] SimpleSpectrumAnalyzer minimal activé")

                from .sdr_global_routes import create_sdr_global_blueprint
                from .geopol_data.routes_sdr_network import init_sdr_network_routes
                from .geopol_data.sdr_routes import create_sdr_api_blueprint
                from .geopol_data import init_sdr_dashboard_module

                # Initialiser les services
                websdr_checker = WebSDRChecker(db_manager)
                spectrum_analyzer = SimpleSpectrumAnalyzer(db_manager)

                # Créer et enregistrer les blueprints
                sdr_global_bp = create_sdr_global_blueprint(db_manager, websdr_checker, spectrum_analyzer)
                app.register_blueprint(sdr_global_bp)

                init_sdr_network_routes(app, db_manager)

                sdr_api_bp = create_sdr_api_blueprint(db_manager, spectrum_analyzer, None)
                app.register_blueprint(sdr_api_bp)

                sdr_dashboard_result = init_sdr_dashboard_module(app, db_manager, spectrum_analyzer)

                # Routes supplémentaires
                @app.route('/sdr/global')
                def sdr_global_map():
                    """Page de la carte globale des WebSDR"""
                    from flask import render_template
                    return render_template('websdr_global.html')

                @app.route('/sdr/global/stats')
                def sdr_global_stats():
                    """Page de statistiques des WebSDR"""
                    from flask import render_template
                    return render_template('sdr_global_stats.html')

                print("[OK] Module SDR initialisé en mode fallback (ancienne structure)")
                print(f"   • Carte globale: http://localhost:{port}/sdr/global")
                print(f"   • Statistiques: http://localhost:{port}/sdr/global/stats")

    except Exception as e:
        print(f"[ERROR] Erreur initialisation module SDR: {e}")
        import traceback
        traceback.print_exc()