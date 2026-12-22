# Flask/refactored_geopolitical.py
import time
from flask import jsonify

def init_geopolitical(app, db_manager):
    print("\n[GEO] Initializing Geopolitical module...")

    geo_narrative_analyzer = None
    entity_extractor = None
    entity_db_manager = None
    geo_entity_integration = None

    try:
        from geopolitical_entity_extractor import GeopoliticalEntityExtractor
        entity_extractor = GeopoliticalEntityExtractor(model_name="fr_core_news_lg")
        print("[OK] GeopoliticalEntityExtractor initialized")

        from geo_narrative_analyzer import GeoNarrativeAnalyzer
        geo_narrative_analyzer = GeoNarrativeAnalyzer(db_manager, entity_extractor)
        print("[OK] GeoNarrativeAnalyzer initialized")

        from entity_database_manager import EntityDatabaseManager
        entity_db_manager = EntityDatabaseManager(db_manager)
        print("[OK] EntityDatabaseManager initialized")

        from geo_entity_integration import GeoEntityIntegration
        geo_entity_integration = GeoEntityIntegration(
            geo_narrative_analyzer,
            entity_extractor,
            entity_db_manager
        )
        print("[OK] GeoEntityIntegration initialized")

        app.config['GEO_NARRATIVE_ANALYZER'] = geo_narrative_analyzer
        app.config['ENTITY_EXTRACTOR'] = entity_extractor
        app.config['ENTITY_DB_MANAGER'] = entity_db_manager
        app.config['GEO_ENTITY_INTEGRATION'] = geo_entity_integration

        print("[SUCCESS] Geopolitical module ready!")

    except ImportError as e:
        print(f"[WARN] Geopolitical module not available: {e}")
    except Exception as e:
        print(f"[ERROR] Error initializing geopolitical module: {e}")
        import traceback
        traceback.print_exc()

    # Register geopolitical routes
    print("\n[ROUTES] Registering geopolitical routes...")
    try:
        from routes_geo_narrative import register_geo_narrative_routes
        if geo_narrative_analyzer:
            register_geo_narrative_routes(app, db_manager, geo_narrative_analyzer)
            print("[OK] Geo-narrative routes registered")
    except Exception as e:
        print(f"[WARN] Geo-narrative routes: {e}")

    try:
        from entity_routes import register_entity_routes
        if entity_extractor and entity_db_manager:
            register_entity_routes(app, db_manager, entity_extractor, entity_db_manager)
            print("[OK] Entity routes registered")
    except Exception as e:
        print(f"[WARN] Entity routes: {e}")

    try:
        from routes_geo_entity_integrated import register_integrated_routes
        if all([geo_narrative_analyzer, entity_extractor, entity_db_manager, geo_entity_integration]):
            register_integrated_routes(
                app, db_manager, geo_narrative_analyzer,
                entity_extractor, entity_db_manager, geo_entity_integration
            )
            print("[OK] Integrated geo-entity routes registered")
    except Exception as e:
        print(f"[WARN] Integrated routes: {e}")

    @app.route('/api/geo/diagnostic')
    def geo_diagnostic():
        """Diagnostic des modules géopolitiques"""
        return jsonify({
            'status': 'ok',
            'modules': {
                'geo_narrative': app.config.get('GEO_NARRATIVE_ANALYZER') is not None,
                'entity_extractor': app.config.get('ENTITY_EXTRACTOR') is not None,
                'entity_database': app.config.get('ENTITY_DB_MANAGER') is not None,
                'integration': app.config.get('GEO_ENTITY_INTEGRATION') is not None,
                'leaflet_ready': True,
                'spacy_ready': app.config.get('ENTITY_EXTRACTOR') is not None
            },
            'endpoints': {
                'patterns': '/api/geo-narrative/patterns',
                'map_view': '/api/geo-narrative/map-view',
                'enriched_patterns': '/api/geo-entity/patterns-enriched',
                'entity_extraction': '/api/entities/extract',
                'geo_health': '/api/geo/health'
            },
            'configuration': {
                'real_mode': app.config.get('REAL_MODE'),
                'database': app.config.get('DATABASE_PATH'),
            }
        })

    @app.route('/api/geo/health')
    def geo_health():
        """Santé du module géopolitique"""
        return jsonify({
            'status': 'ok',
            'timestamp': time.time(),
            'components': {
                'leaflet': 'loaded',
                'spacy': 'loaded' if app.config.get('ENTITY_EXTRACTOR') else 'missing',
                'database': 'connected',
                'analysis_engine': 'ready' if app.config.get('GEO_NARRATIVE_ANALYZER') else 'offline'
            }
        })

    @app.route('/api/geo/test-leaflet')
    def test_leaflet():
        """Page de test Leaflet isolée"""
        return '''
        <!DOCTYPE html>
        <html>
        <head>
            <title>Test Leaflet - GEOPOL</title>
            <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
            <style>
                body { margin: 0; padding: 20px; font-family: Arial; }
                #testMap { height: 400px; width: 100%; border: 2px solid #007bff; }
                .status { padding: 10px; margin: 10px 0; border-radius: 5px; }
                .success { background: #d4edda; color: #155724; }
                .error { background: #f8d7da; color: #721c24; }
            </style>
        </head>
        <body>
            <h1>🧪 Test Leaflet GEOPOL</h1>
            <div id="status" class="status">Initialisation...</div>
            <div id="testMap"></div>

            <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
            <script>
                let map;

                function updateStatus(message, type = 'success') {
                    const status = document.getElementById('status');
                    status.textContent = message;
                    status.className = 'status ' + type;
                }

                try {
                    // Créer la carte
                    map = L.map('testMap').setView([48.8566, 2.3522], 5);

                    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
                        attribution: '© OpenStreetMap - GEOPOL Test'
                    }).addTo(map);

                    // Ajouter un marqueur
                    L.marker([48.8566, 2.3522])
                        .addTo(map)
                        .bindPopup('Paris - Test réussi!')
                        .openPopup();

                    updateStatus('[OK] Leaflet fonctionne correctement !');

                    // Tester le redimensionnement
                    setTimeout(() => {
                        if (map) {
                            map.invalidateSize();
                            updateStatus('[OK] Redimensionnement testé avec succès');
                        }
                    }, 1000);

                } catch (error) {
                    updateStatus('[ERROR] Erreur Leaflet: ' + error.message, 'error');
                }
            </script>
        </body>
        </html>
        '''

    @app.route('/geopolitical-dashboard')
    def geopolitical_dashboard():
        """Page du dashboard géopolitique principal"""
        from flask import render_template
        return render_template('geopolitical_dashboard.html')