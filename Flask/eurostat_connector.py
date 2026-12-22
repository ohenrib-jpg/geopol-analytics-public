"""
Point d'entrée de compatibilité - redirige vers le nouveau module eurostat
"""
import warnings
warnings.warn(
    "eurostat_connector.py est déprécié. Utilisez 'from Flask.eurostat import EurostatConnector'",
    DeprecationWarning,
    stacklevel=2
)

# Réexporte toutes les classes depuis le nouveau module
from Flask.eurostat import (
    EurostatConnector,
    EurostatHybridConnector,
    EurostatAPIClient,
    SQLiteCache,
    EurostatDataset
)

__all__ = [
    'EurostatConnector',
    'EurostatHybridConnector',
    'EurostatAPIClient',
    'SQLiteCache',
    'EurostatDataset'
]