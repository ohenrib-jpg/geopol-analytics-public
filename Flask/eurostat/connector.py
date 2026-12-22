from .hybrid_connector import EurostatHybridConnector

class EurostatConnector(EurostatHybridConnector):
    """Alias pour compatibilité avec le code existant"""
    pass

# Réexporte toutes les classes pour imports simples
__all__ = [
    'SQLiteCache',
    'EurostatAPIClient',
    'EurostatHybridConnector',
    'EurostatConnector',
    'EurostatDataset'
]