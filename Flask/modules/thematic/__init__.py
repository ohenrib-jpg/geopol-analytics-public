"""
Module Thematic
Gestion de l'analyse thématique et des flux stratégiques
"""

import logging
import json
from datetime import datetime
from flask import Blueprint, jsonify, request

from Flask.utils.access import login_quota, superadmin_required
from Flask.context import AppContext
from .services import ThematicAnalysisService

logger = logging.getLogger(__name__)


def init_thematic(ctx: AppContext) -> AppContext:
    """
    Initialise le module Thematic

    Actions:
    1. Créer les services d'analyse thématique
    2. Créer les blueprints thématiques
    3. Enregistrer les routes sur l'application Flask
    4. Stocker les composants dans le contexte

    Args:
        ctx: AppContext avec les composants déjà initialisés

    Returns:
        AppContext avec le module Thematic initialisé
    """
    logger.info("[MODULE] Initialisation module Thematic...")

    try:
        # Initialiser les services
        thematic_service = ThematicAnalysisService(ctx)
        logger.info("[OK] ThematicAnalysisService initialisé")

        # ============================================================
        # 4. CRÉATION DES THÈMES PAR DÉFAUT (CRITIQUE - avant routes)
        # ============================================================
        logger.info("\n[THEMATIC-4] Création des thèmes par défaut...")
        try:
            _create_default_themes(ctx.db_manager)
            logger.info("  ✓ Thèmes par défaut créés/vérifiés")
        except Exception as e:
            logger.error(f"  [FAIL] Échec création thèmes par défaut: {e}", exc_info=True)
            # Ne pas bloquer, mais l'API risque de ne pas fonctionner

        # ============================================================
        # 4.5 INVALIDATION DU CACHE THEMEANALYZER (après thèmes)
        # ============================================================
        try:
            if hasattr(ctx, 'theme_analyzer'):
                ctx.theme_analyzer.clear_cache()
                logger.info("[THEMATIC] Cache ThemeAnalyzer invalidé")
        except Exception as e:
            logger.warning(f"[WARN] Échec invalidation cache: {e}")

        # ============================================================
        # 5. BLUEPRINT THÉMATIQUE (Analyse de texte) + API basique
        # ============================================================
        logger.info("\n[THEMATIC-5] Initialisation du blueprint thématique...")

        # 5a. Blueprint pour l'API thématique basique (CRUD)
        try:
            from .routes import create_thematic_blueprint
            basic_bp = create_thematic_blueprint(ctx)
            ctx.app.register_blueprint(basic_bp)
            logger.info("  ✓ Blueprint thématique basique enregistré")
        except Exception as e:
            logger.error(f"  [FAIL] Blueprint thématique basique: {e}", exc_info=True)

        # 5b. Blueprint pour l'analyse de texte (endpoints /thematic/analyze, etc.)
        thematic_bp = Blueprint('thematic', __name__, url_prefix='/thematic')

        @thematic_bp.route('/analyze', methods=['POST'])
        @login_quota('query')
        def analyze_text():
            """Analyse un texte pour extraire les thèmes"""
            data = request.get_json()
            text = data.get('text', '')

            if not text:
                return jsonify({'error': 'Text is required'}), 400

            themes = thematic_service.thematic.extract_themes(text)
            return jsonify({
                'status': 'success',
                'themes': themes
            })

        @thematic_bp.route('/sentiment', methods=['POST'])
        def analyze_sentiment():
            """Analyse le sentiment par thème"""
            data = request.get_json()
            text = data.get('text', '')

            if not text:
                return jsonify({'error': 'Text is required'}), 400

            sentiment = thematic_service.analyze_sentiment_by_theme(text)
            return jsonify({
                'status': 'success',
                'sentiment': sentiment
            })

        @thematic_bp.route('/report', methods=['POST'])
        @login_quota('query')
        def generate_report():
            """Génère un rapport complet d'analyse thématique"""
            data = request.get_json()
            text = data.get('text', '')

            if not text:
                return jsonify({'error': 'Text is required'}), 400

            report = thematic_service.thematic.generate_theme_report(text)
            return jsonify({
                'status': 'success',
                'report': report
            })

        @thematic_bp.route('/trends')
        def get_trends():
            """Retourne les tendances thématiques"""
            period = request.args.get('period', 'week')
            trends = thematic_service.get_theme_trends(period)
            return jsonify({
                'status': 'success',
                'trends': trends
            })

        @thematic_bp.route('/health')
        def health_check():
            """Vérifie la santé du module thématique"""
            return jsonify({
                'status': 'healthy',
                'module': 'thematic',
                'services': ['theme_extraction', 'sentiment_analysis', 'report_generation']
            })

        # 3e copie de la re-analyse de TOUS les articles (cf. misc_routes, thematic/routes)
        @thematic_bp.route('/reanalyze-articles', methods=['POST'])
        @superadmin_required
        def reanalyze_articles():
            """Réanalyse tous les articles avec les thèmes actuels"""
            try:
                logger.info("[THEMATIC] Démarrage de la ré-analyse des articles...")
                theme_analyzer = ctx.theme_analyzer
                theme_analyzer.reanalyze_all_articles()

                conn = ctx.db_manager.get_connection()
                cursor = conn.cursor()

                cursor.execute("SELECT COUNT(*) FROM articles")
                total_articles = cursor.fetchone()[0]

                cursor.execute("""
                    SELECT COUNT(DISTINCT article_id)
                    FROM theme_analyses
                    WHERE confidence >= 0.15
                """)
                analyzed_articles = cursor.fetchone()[0]

                cursor.execute("""
                    SELECT theme_id, COUNT(DISTINCT article_id) as count
                    FROM theme_analyses
                    WHERE confidence >= 0.15
                    GROUP BY theme_id
                """)

                theme_counts = {row[0]: row[1] for row in cursor.fetchall()}
                conn.close()

                logger.info(f"[THEMATIC] Ré-analyse terminée: {analyzed_articles}/{total_articles} articles")

                return jsonify({
                    'success': True,
                    'total_articles': total_articles,
                    'analyzed_articles': analyzed_articles,
                    'theme_counts': theme_counts
                })

            except Exception as e:
                logger.error(f"[ERROR] Ré-analyse échouée: {e}")
                return jsonify({'success': False, 'error': str(e)}), 500

        ctx.app.register_blueprint(thematic_bp)
        logger.info("  ✓ Blueprint thématique basique enregistré")

        # ============================================================
        # 6. BLUEPRINT API THÉMATIQUES AVANCÉES (advanced manager)
        # ============================================================
        logger.info("\n[THEMATIC-6] Initialisation des routes thématiques avancées...")
        try:
            from .routes_advanced import create_thematic_advanced_blueprint
            advanced_bp = create_thematic_advanced_blueprint(ctx)
            ctx.app.register_blueprint(advanced_bp)
            logger.info("  ✓ Routes thématiques avancées enregistrées")
            logger.info("     API avancées: /api/themes/advanced, /api/themes/<id>/details, /api/themes/<id>/statistics, etc.")
        except Exception as e:
            logger.error(f"  [FAIL] Routes thématiques avancées: {e}", exc_info=True)

        # NOTE: GET /api/themes/<theme_id> (détails simple) est maintenant dans routes_advanced.py
        # Sous /api/themes/<id>/details pour éviter la confusion avec la liste

        # Stocker les composants dans le contexte
        ctx.set_component('thematic_service', thematic_service.thematic)
        ctx.set_component('thematic_analysis_service', thematic_service)
        ctx.set_component('thematic_blueprint', thematic_bp)
        # Les blueprints d'API sont enregistrés directement : basic_bp (CRUD) et advanced_bp (avancé)
        ctx.set_component('thematic_initialized', True)

        # 🆕 CRÉATION DES THÈMES PAR DÉFAUT
        try:
            _create_default_themes(ctx.db_manager)
        except Exception as e:
            logger.warning(f"[WARN] Échec création thèmes par défaut: {e}")

        # 🆕 INVALIDER LE CACHE DU THEMEANALYZER (créé avant les thèmes)
        try:
            if hasattr(ctx, 'theme_analyzer'):
                ctx.theme_analyzer.clear_cache()
                logger.info("[THEMATIC] Cache ThemeAnalyzer invalidé après création thèmes")
        except Exception as e:
            logger.warning(f"[WARN] Échec invalidation cache: {e}")

        logger.info("[OK] Module Thematic initialisé avec succès")
        logger.info("     • Routes analyse: /thematic/*")
        logger.info("     • Routes API: /api/themes, /api/themes/<id>")
        logger.info("     • Routes avancées: /api/themes/* (CRUD complet, stats, export, import)")
        return ctx

    except Exception as e:
        logger.error(f"[ERROR] Échec de l'initialisation de Thematic: {e}")
        ctx.thematic_module = {'initialized': False, 'error': str(e)}
        return ctx


# ============================================================================
# FONCTION UTILITAIRE : CRÉATION DES THÈMES PAR DÉFAUT
# ============================================================================

def _create_default_themes(db_manager):
    """Crée les thèmes par défaut si aucun n'existe"""
    import json

    conn = db_manager.get_connection()
    cursor = conn.cursor()

    # Vérifier s'il y a déjà des thèmes
    cursor.execute("SELECT COUNT(*) FROM themes")
    existing_count = cursor.fetchone()[0]

    if existing_count > 0:
        logger.info(f"[THEMATIC] {existing_count} thème(s) existant(s), pas de création par défaut")
        conn.close()
        return

    # Définir les thèmes par défaut
    default_themes = [
        {
            'id': 'geopolitique',
            'name': 'Géopolitique',
            'keywords': [
                'guerre', 'conflit', 'armée', 'militaire', 'diplomatie', 'traité',
                'sanctions', 'crise', 'terrorisme', 'insurrection', 'révolte',
                'géopolitique', 'stratégique', 'défense', 'sécurité nationale',
                'iran', 'israël', 'ukraine', 'russie', 'chine', 'usa', 'otan'
            ],
            'color': '#ef4444',  # rouge
            'description': 'Conflits, tensions géopolitiques et sécurité'
        },
        {
            'id': 'economie',
            'name': 'Économie',
            'keywords': [
                'économie', 'croissance', 'inflation', 'taux', 'banque', 'montétaire',
                'marché', 'bourse', 'action', 'obligation', 'devise', 'forex',
                'commerce', 'export', 'import', 'tarif', 'douane', 'PIB', 'chômage',
                'emploi', 'investissement', 'industrie', 'production', 'PIL'
            ],
            'color': '#22c55e',  # vert
            'description': 'Indicateurs économiques, marchés financiers, commerce'
        },
        {
            'id': 'technologie',
            'name': 'Technologie',
            'keywords': [
                'technologie', 'innovation', 'IA', 'intelligence artificielle',
                'numérique', 'logiciel', 'application', 'cloud', 'informatique',
                'sécurité informatique', 'cyber', 'data', 'données', 'big data',
                'IA générative', 'machine learning', 'robotique', 'automatisation',
                'semi-conducteur', 'puce', 'processeur', 'crypto', 'blockchain'
            ],
            'color': '#3b82f6',  # bleu
            'description': 'Innovations technologiques, IA,数字化转型'
        },
        {
            'id': 'environnement',
            'name': 'Environnement',
            'keywords': [
                'environnement', 'climat', 'changement climatique', 'réchauffement',
                'CO2', 'carbone', 'émission', 'pollution', 'écologie', 'développement durable',
                'énergie renouvelable', 'solaire', 'éolien', 'nucléaire', 'hydrogène',
                'biodiversité', 'forêt', 'océan', 'pollution plastique', ' recycling'
            ],
            'color': '#10b981',  # émeraude
            'description': 'Climat, énergie, biodiversité, développement durable'
        },
        {
            'id': 'santépublique',
            'name': 'Santé Publique',
            'keywords': [
                'santé', 'publique', 'hôpital', 'médecin', 'vaccin', 'vaccination',
                'pandémie', 'épidémie', 'virus', 'maladie', 'soins', 'médecine',
                'recherche médicale', 'essai clinique', 'OMS', 'pharmaceutique',
                'médicament', 'épidémiologie', 'prévention'
            ],
            'color': '#f59e0b',  #ambre
            'description': 'Politiques de santé, épidémies, systèmes de soins'
        }
    ]

    created_count = 0
    try:
        for theme in default_themes:
            try:
                keywords_json = json.dumps(theme['keywords'], ensure_ascii=False)
                cursor.execute("""
                    INSERT INTO themes (id, name, keywords, color, description)
                    VALUES (?, ?, ?, ?, ?)
                """, (
                    theme['id'],
                    theme['name'],
                    keywords_json,
                    theme['color'],
                    theme['description']
                ))
                created_count += 1
                logger.info(f"[THEMATIC] Thème par défaut créé: {theme['id']}")
            except Exception as e:
                logger.warning(f"[WARN] Échec création thème {theme['id']}: {e}")

        conn.commit()
        conn.close()

        if created_count:
            logger.info(f"[SUCCESS] {created_count} thème(s) par défaut créé(s)")
        else:
            logger.info("[INFO] Aucun thème par défaut créé")

    except Exception as e:
        logger.error(f"[ERROR] Erreur lors de la création des thèmes par défaut: {e}")
        try:
            conn.close()
        except:
            pass