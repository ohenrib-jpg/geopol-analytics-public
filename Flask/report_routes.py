"""
Flask/report_routes.py - Routes pour la génération de rapports avancés
"""
import logging
from flask import Blueprint, request, jsonify, Response, stream_with_context, current_app

logger = logging.getLogger(__name__)

# Création du Blueprint
report_bp = Blueprint('report_routes', __name__)

def init_report_routes(app, db_manager, llama_client):
    """
    Initialise les routes de génération de rapports et les dépendances nécessaires.
    Cette fonction sera appelée depuis app_factory.py.
    """
    try:
        # Import des classes nécessaires
        from .api_keys_manager import get_api_keys_manager
        from .remote_llm_client import RemoteLLMClient
        from .rag_pipeline import RAGPipeline
        from .report_generator import ReportGenerator

        # Récupération ou création des managers et clients
        # 1. APIKeysManager (devrait déjà être dans app.config, mais on s'assure)
        if 'API_KEYS_MANAGER' in app.config:
            api_keys_manager = app.config['API_KEYS_MANAGER']
        else:
            api_keys_manager = get_api_keys_manager(db_manager)
            app.config['API_KEYS_MANAGER'] = api_keys_manager
        
        # 2. RemoteLLMClient
        remote_llm_client = RemoteLLMClient(api_keys_manager)
        
        # 3. RAGPipeline
        rag_pipeline = RAGPipeline(db_manager=db_manager)
        
        # 4. ReportGenerator (le coeur de notre nouvelle fonctionnalité)
        report_generator = ReportGenerator(
            rag_pipeline=rag_pipeline,
            llama_client=llama_client, # Récupéré depuis l'app factory
            remote_llm_client=remote_llm_client,
            db_manager=db_manager
        )
        
        # Stocker le générateur dans la config de l'app pour y accéder dans les routes
        app.config['REPORT_GENERATOR'] = report_generator
        
        # Enregistrer le blueprint
        app.register_blueprint(report_bp)
        logger.info("[OK] Blueprint et services de génération de rapports initialisés et enregistrés.")

    except Exception as e:
        logger.error(f"[ERROR] Échec de l'initialisation des routes de rapport : {e}", exc_info=True)


@report_bp.route('/api/reports/generate-stream', methods=['POST'])
def generate_report_stream_route():
    """
    Route pour générer un rapport en streaming.
    Accepte: {'report_type': str, 'query': str, 'ai_choice': str}
    """
    try:
        data = request.get_json()
        if not data:
            return jsonify({"error": "Invalid request, JSON body required."}), 400

        report_type = data.get('report_type')
        query = data.get('query')
        ai_choice = data.get('ai_choice', 'local')

        if not all([report_type, query]):
            return jsonify({"error": "Les paramètres 'report_type' et 'query' sont requis."}), 400

        # Récupérer le générateur depuis la config de l'application
        report_generator = current_app.config.get('REPORT_GENERATOR')
        if not report_generator:
            logger.error("Le ReportGenerator n'a pas été trouvé dans la configuration de l'application.")
            return jsonify({"error": "Le service de génération de rapports n'est pas initialisé."}), 500

        # Lancer la génération en streaming
        stream = report_generator.generate_report_stream(report_type, query, ai_choice)
        
        # Retourner une réponse en streaming
        return Response(stream_with_context(stream), mimetype='text/event-stream')

    except Exception as e:
        logger.error(f"Erreur dans la route /api/reports/generate-stream: {e}", exc_info=True)
        # Ceci ne sera probablement pas envoyé si le stream est déjà démarré,
        # mais c'est une sécurité.
        return jsonify({"error": "Une erreur interne est survenue."}), 500


@report_bp.route('/api/reports/ai-choices', methods=['GET'])
def get_ai_choices_route():
    """
    Route pour obtenir la liste des IA disponibles pour la génération.
    """
    try:
        report_generator = current_app.config.get('REPORT_GENERATOR')
        if not report_generator:
            return jsonify({"error": "Le service de génération de rapports n'est pas initialisé."}), 500
            
        choices = report_generator.get_available_ai_choices()
        return jsonify({"success": True, "choices": choices}), 200

    except Exception as e:
        logger.error(f"Erreur dans la route /api/reports/ai-choices: {e}", exc_info=True)
        return jsonify({"error": "Une erreur interne est survenue."}), 500

