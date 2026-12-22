"""
Routes thématiques avancées - Module Thematic
Contient les routes avancées pour la gestion des thèmes avancés (mots-clés pondérés, synonymes, statistiques)
Ces routes utilisent AdvancedThemeManager
"""

import json
import logging
from flask import Blueprint, jsonify, request, Response
from typing import Dict, Any, List
from Flask.utils.access import superadmin_required

logger = logging.getLogger(__name__)


def create_thematic_advanced_blueprint(ctx):
    """
    Crée le blueprint pour les routes thématiques avancées.

    Ces routes utilisent AdvancedThemeManager pour les fonctionnalités étendues:
    - Gestion des mots-clés pondérés
    - Synonymes et contexte
    - Statistiques détaillées
    - Export/import de configurations
    """
    bp = Blueprint('thematic_advanced', __name__, url_prefix='/api')

    db_manager = ctx.db_manager
    advanced_manager = getattr(ctx, 'theme_manager_advanced', None)  # AdvancedThemeManager
    theme_analyzer = getattr(ctx, 'theme_analyzer', None)

    if advanced_manager is None:
        logger.error("[THEMATIC] theme_manager_advanced non initialisé !")

    # ============================================================
    # POST /api/themes/advanced - Crée un thème avancé (avec weighted keywords)
    # ============================================================
    @bp.route('/themes/advanced', methods=['POST'])
    @superadmin_required
    def create_advanced_theme():
        """Crée un thème avec configuration avancée (mots-clés pondérés, synonymes, contexte)"""
        try:
            if advanced_manager is None:
                return jsonify({'error': 'Service thématique avancé non initialisé'}), 500

            data = request.get_json()
            result = advanced_manager.create_advanced_theme(data)

            if result.get('success'):
                # Invalider le cache
                if theme_analyzer:
                    theme_analyzer.clear_cache()
                return jsonify({'message': result.get('message', 'Thème avancé créé'), 'theme_id': result.get('theme_id')})
            else:
                return jsonify({'error': result.get('error', 'Erreur création thème avancé')}), 500

        except Exception as e:
            logger.error(f"Erreur création thème avancé: {e}", exc_info=True)
            return jsonify({'error': str(e)}), 500

    # ============================================================
    # GET /api/themes/<theme_id>/details - Détails complets d'un thème
    # ============================================================
    @bp.route('/themes/<theme_id>/details', methods=['GET'])
    def get_theme_details(theme_id):
        """Retourne les détails complets d'un thème (keywords pondérés, synonymes, contexte, learning stats)"""
        try:
            if advanced_manager is None:
                return jsonify({'error': 'Service thématique avancé non initialisé'}), 500

            theme = advanced_manager.get_theme_with_details(theme_id)
            if theme:
                return jsonify({'success': True, 'theme': theme})
            else:
                return jsonify({'error': 'Thème non trouvé'}), 404

        except Exception as e:
            logger.error(f"Erreur détails thème {theme_id}: {e}", exc_info=True)
            return jsonify({'error': str(e)}), 500

    # ============================================================
    # GET /api/themes/<theme_id>/statistics - Statistiques détaillées
    # ============================================================
    @bp.route('/themes/<theme_id>/statistics', methods=['GET'])
    def get_theme_statistics_advanced(theme_id):
        """Retourne les statistiques détaillées d'un thème (articles, sentiment, top keywords)"""
        try:
            if advanced_manager is None:
                return jsonify({'error': 'Service thématique avancé non initialisé'}), 500

            stats = advanced_manager.get_theme_statistics(theme_id)
            return jsonify({'success': True, 'statistics': stats})

        except Exception as e:
            logger.error(f"Erreur statistiques thème {theme_id}: {e}", exc_info=True)
            return jsonify({'error': str(e)}), 500

    # ============================================================
    # PUT /api/themes/<theme_id>/keywords/<keyword>/weight - Met à jour le poids d'un mot-clé
    # ============================================================
    @bp.route('/themes/<theme_id>/keywords/<keyword>/weight', methods=['PUT'])
    @superadmin_required
    def update_keyword_weight(theme_id, keyword):
        """Met à jour le poids d'un mot-clé dans un thème"""
        try:
            if advanced_manager is None:
                return jsonify({'error': 'Service thématique avancé non initialisé'}), 500

            data = request.get_json()
            weight = data.get('weight')
            if weight is None:
                return jsonify({'error': 'Poids requis'}), 400

            success = advanced_manager.update_keyword_weight(theme_id, keyword, weight)
            if success:
                # Invalider le cache
                if theme_analyzer:
                    theme_analyzer.clear_cache()
                return jsonify({'message': f'Poids du mot-clé "{keyword}" mis à jour'})
            else:
                return jsonify({'error': 'Échec mise à jour poids'}), 500

        except Exception as e:
            logger.error(f"Erreur update keyword weight: {e}", exc_info=True)
            return jsonify({'error': str(e)}), 500

    # ============================================================
    # POST /api/themes/<theme_id>/synonyms - Ajoute un synonyme
    # ============================================================
    @bp.route('/themes/<theme_id>/synonyms', methods=['POST'])
    @superadmin_required
    def add_theme_synonym(theme_id):
        """Ajoute un synonyme pour un mot original dans un thème"""
        try:
            if advanced_manager is None:
                return jsonify({'error': 'Service thématique avancé non initialisé'}), 500

            data = request.get_json()
            original_word = data.get('original_word')
            synonym = data.get('synonym')

            if not original_word or not synonym:
                return jsonify({'error': 'Mot original et synonyme requis'}), 400

            success = advanced_manager.add_synonym(theme_id, original_word, synonym)
            if success:
                # Invalider le cache
                if theme_analyzer:
                    theme_analyzer.clear_cache()
                return jsonify({'message': f'Synonyme "{synonym}" ajouté pour "{original_word}"'})
            else:
                return jsonify({'error': 'Échec ajout synonyme'}), 500

        except Exception as e:
            logger.error(f"Erreur ajout synonyme: {e}", exc_info=True)
            return jsonify({'error': str(e)}), 500

    # ============================================================
    # GET /api/themes/<theme_id>/suggest-keywords - Suggestion de nouveaux mots-clés
    # ============================================================
    @bp.route('/themes/<theme_id>/suggest-keywords', methods=['GET'])
    def suggest_theme_keywords(theme_id):
        """Suggère de nouveaux mots-clés basés sur les articles à haute confiance"""
        try:
            if advanced_manager is None:
                return jsonify({'error': 'Service thématique avancé non initialisé'}), 500

            limit = request.args.get('limit', 10, type=int)
            suggestions = advanced_manager.suggest_new_keywords(theme_id, limit)
            return jsonify({'success': True, 'suggestions': suggestions})

        except Exception as e:
            logger.error(f"Erreur suggestions keywords: {e}", exc_info=True)
            return jsonify({'error': str(e)}), 500

    # ============================================================
    # GET /api/themes/<theme_id>/export - Export configuration d'un thème
    # ============================================================
    @bp.route('/themes/<theme_id>/export', methods=['GET'])
    def export_theme_configuration(theme_id):
        """Exporte la configuration complète d'un thème (JSON)"""
        try:
            if advanced_manager is None:
                return jsonify({'error': 'Service thématique avancé non initialisé'}), 500

            config = advanced_manager.export_theme_config(theme_id)
            if config:
                response = Response(
                    response=json.dumps(config, ensure_ascii=False, indent=2),
                    status=200,
                    mimetype='application/json'
                )
                response.headers['Content-Disposition'] = f'attachment; filename=theme_{theme_id}_export.json'
                return response
            else:
                return jsonify({'error': 'Thème non trouvé'}), 404

        except Exception as e:
            logger.error(f"Erreur export thème {theme_id}: {e}", exc_info=True)
            return jsonify({'error': str(e)}), 500

    # ============================================================
    # POST /api/themes/import - Import configuration de thème
    # ============================================================
    @bp.route('/themes/import', methods=['POST'])
    @superadmin_required
    def import_theme_configuration():
        """Importe une configuration de thème (avec overwrite optionnel)"""
        try:
            if advanced_manager is None:
                return jsonify({'error': 'Service thématique avancé non initialisé'}), 500

            data = request.get_json()
            overwrite = request.args.get('overwrite', 'false').lower() == 'true'

            success = advanced_manager.import_theme_config(data, overwrite=overwrite)
            if success:
                # Invalider le cache après import
                if theme_analyzer:
                    theme_analyzer.clear_cache()
                return jsonify({'message': 'Configuration thème importée avec succès'})
            else:
                return jsonify({'error': 'Échec import configuration'}), 500

        except Exception as e:
            logger.error(f"Erreur import thème: {e}", exc_info=True)
            return jsonify({'error': str(e)}), 500

    logger.info("  ✓ Routes thématiques avancées enregistrées (weighted keywords, synonyms, stats)")
    return bp
