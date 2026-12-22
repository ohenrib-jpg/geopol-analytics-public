# Flask/modules/core/config.py
"""
Configuration du module Core
Gestion des chemins et paramètres de base
"""

import os
from pathlib import Path

# ============================================================================
# CHEMINS DE FICHIERS
# ============================================================================

# Dossier racine du projet
# Flask/modules/core/config.py -> Flask/modules -> Flask -> GEO (racine)
BASE_DIR = Path(__file__).parent.parent.parent.parent
FLASK_DIR = BASE_DIR / 'Flask'
STATIC_DIR = BASE_DIR / 'static'
TEMPLATES_DIR = BASE_DIR / 'templates'

# Dossier de données
DATA_DIR = STATIC_DIR / 'data'
DATA_DIR.mkdir(parents=True, exist_ok=True)

# Fichiers GeoJSON
GEOJSON_FILE = DATA_DIR / 'countries.geojson'
SIMPLIFIED_GEOJSON_FILE = DATA_DIR / 'countries_simplified.geojson'

# ============================================================================
# CONFIGURATION CACHE (pour compatibilité avec config_manager.py)
# ============================================================================

class CacheConfig:
    """Configuration du cache en mémoire"""

    # Durée de validité du cache (en heures)
    TTL_HOURS = int(os.getenv('GEOPOL_CACHE_TTL_HOURS', 24))

    # Taille maximale du cache (nombre d'entrées)
    MAX_SIZE = int(os.getenv('GEOPOL_CACHE_MAX_SIZE', 1000))

    # Activer/désactiver le cache
    ENABLED = os.getenv('GEOPOL_CACHE_ENABLED', 'true').lower() == 'true'
