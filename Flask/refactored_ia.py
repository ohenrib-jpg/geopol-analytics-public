# Flask/refactored/ia.py
import os
import traceback
from llama_client import get_llama_client
from rag_pipeline import create_rag_pipeline
from api_keys_manager import get_api_keys_manager
from services.remote_llm_service import create_remote_llm_service
from services.report_generator import create_report_generator
from sentiment_analyzer import SentimentAnalyzer
from bayesian_analyzer import BayesianSentimentAnalyzer
from corroboration_engine import CorroborationEngine
from batch_sentiment_analyzer import create_batch_analyzer
from routes_api_keys import init_api_keys_routes
from assistant_routes import create_assistant_blueprint
from learning_routes import create_learning_blueprint
from continuous_learning import start_passive_learning, get_learning_engine
from orchestrator import get_orchestrator
from phi_agent import get_phi_agent
from tools import Tools
from dev_routes import init_dev_assistant

def init_ia(app, db_manager):
    print("\n[IA] Initialisation des managers...")

    llama_client = None
    sentiment_analyzer = None
    batch_analyzer = None
    bayesian_analyzer = None
    corroboration_engine = None

    # 1. IA Llama/Mistral
    llama_client = get_llama_client()
    app.config['LLAMA_CLIENT'] = llama_client
    print("[OK] LlamaClient initialisé")

    # 2. RAG Pipeline (pour l'enrichissement de contexte)
    rag_pipeline = create_rag_pipeline(db_manager=db_manager)
    app.config['RAG_PIPELINE'] = rag_pipeline
    print("[OK] RAG Pipeline initialisé")

    # 3. Gestionnaire de Clés API
    api_keys_manager = get_api_keys_manager(db_manager)
    app.config['API_KEYS_MANAGER'] = api_keys_manager
    print("[OK] API Keys Manager initialisé")

    # 4. Service IA Distante (Remote LLM)
    remote_llm_service = create_remote_llm_service(api_keys_manager)
    app.config['REMOTE_LLM_SERVICE'] = remote_llm_service
    print("[OK] Remote LLM Service initialisé")

    # 5. Dispatcher de rapports (aiguilleur local/distant)
    report_generator = create_report_generator(
        local_llm_service=llama_client,
        remote_llm_service=remote_llm_service,
        rag_pipeline=rag_pipeline,
        api_keys_manager=api_keys_manager
    )
    app.config['REPORT_GENERATOR'] = report_generator
    print("[OK] Report Generator (dispatcher) initialisé")

    # 6. Analyseur de sentiment
    sentiment_analyzer = SentimentAnalyzer()
    print("[OK] SentimentAnalyzer initialisé")

    # 7. Analyseur bayésien
    bayesian_analyzer = BayesianSentimentAnalyzer()
    print("[OK] BayesianSentimentAnalyzer initialisé")

    # 8. Moteur de corroboration
    corroboration_engine = CorroborationEngine()
    print("[OK] CorroborationEngine initialisé")

    # 9. Batch Analyzer
    if sentiment_analyzer and corroboration_engine and bayesian_analyzer:
        batch_analyzer = create_batch_analyzer(
            sentiment_analyzer,
            corroboration_engine,
            bayesian_analyzer
        )
        print("[OK] BatchAnalyzer initialisé")
    else:
        batch_analyzer = None

    # Store in app.config
    app.config['SENTIMENT_ANALYZER'] = sentiment_analyzer
    app.config['BAYESIAN_ANALYZER'] = bayesian_analyzer
    app.config['CORROBORATION_ENGINE'] = corroboration_engine
    app.config['BATCH_ANALYZER'] = batch_analyzer

    # ============================================================
    # ROUTES ET MODULES IA
    # ============================================================
    # Routes API Keys Manager
    print("\n[API] Initialisation du gestionnaire de clés API...")
    init_api_keys_routes(app, db_manager)
    print("[OK] Gestionnaire de clés API enregistré")

    # Routes Assistant IA
    print("\n[IA] Initialisation de l'Assistant IA...")
    assistant_bp = create_assistant_blueprint(db_manager)
    app.register_blueprint(assistant_bp)
    print("[OK] Assistant IA enregistré")

    # Section Apprentissage Passif
    print("\n[IA] Initialisation de l'apprentissage passif...")
    learning_engine = start_passive_learning(db_manager, sentiment_analyzer)
    app.config['LEARNING_ENGINE'] = learning_engine
    learning_bp = create_learning_blueprint(db_manager)
    app.register_blueprint(learning_bp)
    print("[OK] Routes apprentissage enregistrées")
    print("[OK] Apprentissage passif démarré")

    # Dev Assistant
    print("\n[DEV] Initialisation du Dev Assistant...")
    current_file_dir = os.path.dirname(os.path.abspath(__file__)) # Flask/refactored
    flask_dir = os.path.dirname(current_file_dir) # Flask
    base_dir = os.path.dirname(flask_dir) # GEO

    orchestrator = get_orchestrator()
    phi_agent = get_phi_agent()
    tools = Tools(base_dir)

    orchestrator.set_phi_agent(phi_agent)
    orchestrator.set_tools(tools)

    api_keys_manager = app.config.get('API_KEYS_MANAGER')

    init_dev_assistant(
        app,
        orchestrator,
        phi_agent,
        tools,
        api_keys_manager
    )
    print("[OK] Dev Assistant initialisé")
