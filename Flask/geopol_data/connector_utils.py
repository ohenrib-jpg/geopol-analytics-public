# Flask/geopol_data/connector_utils.py
"""
Utilitaires pour les imports conditionnels des connecteurs
Gère les dépendances manquantes avec des fallbacks appropriés
"""

import logging
from typing import Any, Optional, Dict

logger = logging.getLogger(__name__)

class ConnectorImportError(Exception):
    """Exception pour les imports de connecteurs échoués"""
    pass

def safe_import_connector(module_path: str, class_name: str) -> Optional[Any]:
    """
    Import conditionnel d'un connecteur avec gestion d'erreurs

    Args:
        module_path: Chemin du module (ex: 'modules.geopolitical.connectors.world_bank')
        class_name: Nom de la classe à importer

    Returns:
        La classe importée ou None si échec
    """
    try:
        # Construire le chemin d'import dynamique
        parts = module_path.split('.')
        module_name = '.'.join(parts[:-1])

        # Importer le module
        module = __import__(module_name, fromlist=[class_name])

        # Récupérer la classe
        connector_class = getattr(module, class_name)

        logger.info(f"[OK] Connecteur {class_name} importé depuis {module_path}")
        return connector_class

    except ImportError as e:
        logger.warning(f"[WARN] Impossible d'importer {class_name} depuis {module_path}: {e}")
        return None
    except AttributeError as e:
        logger.warning(f"[WARN] Classe {class_name} introuvable dans {module_path}: {e}")
        return None
    except Exception as e:
        logger.error(f"[ERROR] Erreur inattendue lors de l'import de {class_name}: {e}")
        return None

def get_worldbank_connector() -> Optional[Any]:
    """
    Récupère le connecteur World Bank avec fallback

    Returns:
        Classe WorldBankConnector ou None
    """
    # Essayer d'abord l'import depuis le module actuel
    connector = safe_import_connector('Flask.modules.geopolitical.connectors.world_bank', 'WorldBankConnector')

    if connector:
        return connector

    # Essayer l'import alternatif
    connector = safe_import_connector('modules.geopolitical.connectors.world_bank', 'WorldBankConnector')

    if connector:
        return connector

    # Essayer l'ancien chemin
    connector = safe_import_connector('geopol_data.connectors.world_bank', 'WorldBankConnector')

    return connector

def get_usgs_connector() -> Optional[Any]:
    """
    Récupère le connecteur USGS avec fallback

    Returns:
        Classe USGSEarthquakeConnector ou None
    """
    # Essayer d'abord l'import depuis le module actuel
    connector = safe_import_connector('Flask.modules.geopolitical.connectors.earthquake_usgs', 'USGSEarthquakeConnector')

    if connector:
        return connector

    # Essayer l'import alternatif
    connector = safe_import_connector('modules.geopolitical.connectors.earthquake_usgs', 'USGSEarthquakeConnector')

    if connector:
        return connector

    # Essayer l'ancien chemin
    connector = safe_import_connector('geopol_data.connectors.earthquake_usgs', 'USGSEarthquakeConnector')

    return connector

def create_connector_instance(connector_class: Any, **kwargs) -> Optional[Any]:
    """
    Crée une instance d'un connecteur avec gestion d'erreurs

    Args:
        connector_class: Classe du connecteur
        **kwargs: Arguments pour l'initialisation

    Returns:
        Instance du connecteur ou None si échec
    """
    if not connector_class:
        return None

    try:
        instance = connector_class(**kwargs)
        logger.info(f"[OK] Instance créée pour {connector_class.__name__}")
        return instance
    except Exception as e:
        logger.error(f"[ERROR] Impossible de créer une instance de {connector_class.__name__}: {e}")
        return None

def get_connector_with_fallback(module_paths: list, class_name: str, fallback_class: Any = None, **kwargs) -> Any:
    """
    Récupère un connecteur avec plusieurs chemins possibles et fallback

    Args:
        module_paths: Liste de chemins de modules à essayer
        class_name: Nom de la classe à importer
        fallback_class: Classe de fallback si tous les imports échouent
        **kwargs: Arguments pour l'initialisation

    Returns:
        Instance du connecteur ou instance de fallback
    """
    # Essayer chaque chemin
    for module_path in module_paths:
        connector_class = safe_import_connector(module_path, class_name)
        if connector_class:
            instance = create_connector_instance(connector_class, **kwargs)
            if instance:
                return instance

    # Si aucun import n'a réussi et qu'un fallback est fourni
    if fallback_class:
        try:
            instance = fallback_class(**kwargs)
            logger.warning(f"[FALLBACK] Utilisation de {fallback_class.__name__} comme implémentation par défaut")
            return instance
        except Exception as e:
            logger.error(f"[ERROR] Impossible de créer une instance de fallback {fallback_class.__name__}: {e}")

    return None

# ============================================================================
# FONCTIONS SPÉCIFIQUES POUR LES CONNECTEURS PRINCIPAUX
# ============================================================================

def get_worldbank_instance() -> Optional[Any]:
    """
    Récupère une instance du connecteur World Bank

    Returns:
        Instance de WorldBankConnector ou None
    """
    connector_class = get_worldbank_connector()
    return create_connector_instance(connector_class)

def get_usgs_instance() -> Optional[Any]:
    """
    Récupère une instance du connecteur USGS

    Returns:
        Instance de USGSEarthquakeConnector ou None
    """
    connector_class = get_usgs_connector()
    return create_connector_instance(connector_class)

# ============================================================================
# FONCTIONS DE VÉRIFICATION DE SANTÉ
# ============================================================================

def check_connector_health(connector_instance: Any) -> Dict[str, Any]:
    """
    Vérifie la santé d'un connecteur

    Args:
        connector_instance: Instance du connecteur

    Returns:
        Dict avec le statut de santé
    """
    if not connector_instance:
        return {
            'status': 'unavailable',
            'error': 'Connecteur non initialisé'
        }

    try:
        if hasattr(connector_instance, 'health_check'):
            return connector_instance.health_check()
        elif hasattr(connector_instance, 'test_connection'):
            is_healthy = connector_instance.test_connection()
            return {
                'status': 'healthy' if is_healthy else 'unhealthy',
                'service': getattr(connector_instance, 'CONNECTOR_NAME', 'unknown')
            }
        else:
            return {
                'status': 'unknown',
                'service': getattr(connector_instance, 'CONNECTOR_NAME', 'unknown')
            }
    except Exception as e:
        return {
            'status': 'error',
            'error': str(e),
            'service': getattr(connector_instance, 'CONNECTOR_NAME', 'unknown')
        }

# ============================================================================
# GESTION DES DÉPENDANCES CIRCULAIRES
# ============================================================================

def safe_import_module(module_name: str, package: str = None):
    """
    Import sécurisé d'un module avec gestion des dépendances circulaires

    Args:
        module_name: Nom du module
        package: Package parent (optionnel)

    Returns:
        Module importé ou None
    """
    try:
        import importlib
        return importlib.import_module(module_name, package)
    except ImportError as e:
        logger.debug(f"[DEBUG] Import circulaire détecté pour {module_name}: {e}")
        return None
    except Exception as e:
        logger.error(f"[ERROR] Erreur d'import pour {module_name}: {e}")
        return None