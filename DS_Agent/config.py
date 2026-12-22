import os

# Configuration générale du projet
PROJECT_ROOT = ".."
MAX_FILES = 15

# === Phase 2 : Client indicateurs temps réel ===
FLASK_API_BASE = 'http://localhost:5000'  # API principale Flask
INDICATORS_CACHE_TTL = 60  # secondes
INDICATORS_TIMEOUT = 20.0  # secondes (augmenté pour endpoints lents comme gdelt alerts ~12s, osome metrics ~4s)
ENABLE_INDICATORS = True
ENABLE_INDICATORS_SNAPSHOT = True

# === Phase 3 : Analyse croisée RAG + Indicateurs ===
ENABLE_CROSS_ANALYSIS = True
CROSS_ANALYSIS_CONFIDENCE_THRESHOLD = 0.7  # Seuil minimal d'alerte (pour mention dans prompt)
CROSS_ANALYSIS_MAX_INSIGHTS = 10  # Nombre max d'insights à inclure dans le prompt
ENABLE_INSIGHTS_STORE = True
INSIGHTS_DB_PATH = '../instance/geopol.db'  # Chemin vers la base de données insights

# Seuils CrossAnalyzer (peut être ajustés)
CROSS_ANALYSIS_THRESHOLDS = {
    'media_overweight': 0.65,
    'undercovered': 0.75,
    'divergence': 0.60,
    'corroboration': 0.80
}
CROSS_ANALYSIS_MIN_RAG_ARTICLES = 5

