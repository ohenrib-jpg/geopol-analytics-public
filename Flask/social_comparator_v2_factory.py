# Flask/social_comparator_v2_factory.py
"""
Factory pour SocialComparatorV2 (singleton pattern)
"""

import logging
from typing import Optional
try:
    from .database import DatabaseManager
    from .social_comparator_v2 import SocialComparatorV2
except ImportError:
    from database import DatabaseManager
    from social_comparator_v2 import SocialComparatorV2

logger = logging.getLogger(__name__)

_comparator_v2_instance: Optional[SocialComparatorV2] = None


def get_social_comparator_v2(db_manager: DatabaseManager) -> SocialComparatorV2:
    """
    Récupère ou crée une instance singleton de SocialComparatorV2

    Args:
        db_manager: Instance du gestionnaire de base de données

    Returns:
        Instance de SocialComparatorV2
    """
    global _comparator_v2_instance

    if _comparator_v2_instance is None:
        logger.info("🆕 Création instance SocialComparatorV2")
        _comparator_v2_instance = SocialComparatorV2(db_manager)

    return _comparator_v2_instance


def reset_comparator_v2():
    """Réinitialise l'instance singleton (pour tests)"""
    global _comparator_v2_instance
    _comparator_v2_instance = None
    logger.info("[MIGRATION] Instance SocialComparatorV2 réinitialisée")


__all__ = ['get_social_comparator_v2', 'reset_comparator_v2']
