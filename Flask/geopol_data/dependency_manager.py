# Flask/geopol_data/dependency_manager.py
"""
Gestionnaire centralisé des dépendances
Gère les imports conditionnels et les fallbacks pour les modules manquants
"""

import logging
from typing import Any, Optional, Dict, List
import importlib

logger = logging.getLogger(__name__)

class DependencyManager:
    """
    Gestionnaire centralisé des dépendances
    """

    def __init__(self):
        self._dependency_cache = {}
        self._missing_dependencies = set()

    def import_module(self, module_path: str, class_name: str = None) -> Optional[Any]:
        """
        Import un module avec gestion de cache et d'erreurs

        Args:
            module_path: Chemin du module (ex: 'Flask.modules.geopolitical.connectors.world_bank')
            class_name: Nom de la classe à extraire (optionnel)

        Returns:
            Module ou classe importée, ou None si échec
        """
        # Créer une clé unique pour le cache
        cache_key = f"{module_path}:{class_name}"

        # Vérifier le cache
        if cache_key in self._dependency_cache:
            return self._dependency_cache[cache_key]

        # Vérifier si le module est déjà marqué comme manquant
        if module_path in self._missing_dependencies:
            return None

        try:
            # Importer le module
            module = importlib.import_module(module_path)

            # Si une classe spécifique est demandée, la retourner
            if class_name:
                connector_class = getattr(module, class_name)
                self._dependency_cache[cache_key] = connector_class
                logger.info(f"[OK] {class_name} importé depuis {module_path}")
                return connector_class
            else:
                self._dependency_cache[cache_key] = module
                logger.info(f"[OK] Module {module_path} importé")
                return module

        except ImportError as e:
            logger.warning(f"[WARN] Impossible d'importer {module_path}: {e}")
            self._missing_dependencies.add(module_path)
            self._dependency_cache[cache_key] = None
            return None
        except AttributeError as e:
            logger.warning(f"[WARN] {class_name} introuvable dans {module_path}: {e}")
            self._dependency_cache[cache_key] = None
            return None
        except Exception as e:
            logger.error(f"[ERROR] Erreur inattendue lors de l'import de {module_path}: {e}")
            self._dependency_cache[cache_key] = None
            return None

    def try_import_multiple(self, module_paths: List[str], class_name: str) -> Optional[Any]:
        """
        Essaie d'importer depuis plusieurs chemins possibles

        Args:
            module_paths: Liste de chemins de modules à essayer
            class_name: Nom de la classe à importer

        Returns:
            Première classe trouvée ou None
        """
        for module_path in module_paths:
            result = self.import_module(module_path, class_name)
            if result:
                return result
        return None

    def get_worldbank_connector(self) -> Optional[Any]:
        """
        Récupère le connecteur World Bank

        Returns:
            Classe WorldBankConnector ou None
        """
        # Chemins possibles pour le connecteur World Bank
        worldbank_paths = [
            'Flask.modules.geopolitical.connectors.world_bank',
            'modules.geopolitical.connectors.world_bank',
            'geopol_data.connectors.world_bank',
            'Flask.geopol_data.connectors.world_bank'
        ]

        return self.try_import_multiple(worldbank_paths, 'WorldBankConnector')

    def get_usgs_connector(self) -> Optional[Any]:
        """
        Récupère le connecteur USGS

        Returns:
            Classe USGSEarthquakeConnector ou None
        """
        # Chemins possibles pour le connecteur USGS
        usgs_paths = [
            'Flask.modules.geopolitical.connectors.earthquake_usgs',
            'modules.geopolitical.connectors.earthquake_usgs',
            'geopol_data.connectors.earthquake_usgs',
            'Flask.geopol_data.connectors.earthquake_usgs'
        ]

        return self.try_import_multiple(usgs_paths, 'USGSEarthquakeConnector')

    def get_sdr_monitoring_modules(self) -> Dict[str, Optional[Any]]:
        """
        Récupère les modules sdr_monitoring

        Returns:
            Dict avec les classes importées ou None
        """
        modules = {}

        # Essayer d'importer depuis le vrai module
        try:
            from Flask.geopol_data.sdr_monitoring.anomaly_detector import (
                AnomalyDetector,
                AnomalyDetectionConfig,
                AnomalyLevel
            )
            from Flask.geopol_data.sdr_monitoring.openwebrx_connector import (
                OpenWebRXConnector,
                OpenWebRXConfig
            )
            from Flask.geopol_data.sdr_monitoring.receiverbook_connector import (
                ReceiverBookConnector,
                ReceiverBookConfig
            )

            modules = {
                'AnomalyDetector': AnomalyDetector,
                'AnomalyDetectionConfig': AnomalyDetectionConfig,
                'AnomalyLevel': AnomalyLevel,
                'OpenWebRXConnector': OpenWebRXConnector,
                'OpenWebRXConfig': OpenWebRXConfig,
                'ReceiverBookConnector': ReceiverBookConnector,
                'ReceiverBookConfig': ReceiverBookConfig
            }
            logger.info("[OK] Modules sdr_monitoring importés depuis le vrai module")

        except ImportError:
            # Utiliser le fallback
            try:
                from Flask.geopol_data.sdr_monitoring_fallback import (
                    AnomalyDetector,
                    AnomalyDetectionConfig,
                    AnomalyLevel,
                    OpenWebRXConnector,
                    OpenWebRXConfig,
                    ReceiverBookConnector,
                    ReceiverBookConfig
                )

                modules = {
                    'AnomalyDetector': AnomalyDetector,
                    'AnomalyDetectionConfig': AnomalyDetectionConfig,
                    'AnomalyLevel': AnomalyLevel,
                    'OpenWebRXConnector': OpenWebRXConnector,
                    'OpenWebRXConfig': OpenWebRXConfig,
                    'ReceiverBookConnector': ReceiverBookConnector,
                    'ReceiverBookConfig': ReceiverBookConfig
                }
                logger.warning("[FALLBACK] Modules sdr_monitoring importés depuis le fallback")

            except ImportError as e:
                logger.error(f"[ERROR] Impossible d'importer les modules sdr_monitoring: {e}")

        return modules

    def create_instance(self, class_ref: Any, **kwargs) -> Optional[Any]:
        """
        Crée une instance d'une classe avec gestion d'erreurs

        Args:
            class_ref: Référence à la classe
            **kwargs: Arguments pour l'initialisation

        Returns:
            Instance créée ou None
        """
        if not class_ref:
            return None

        try:
            instance = class_ref(**kwargs)
            logger.info(f"[OK] Instance créée pour {class_ref.__name__}")
            return instance
        except Exception as e:
            logger.error(f"[ERROR] Impossible de créer une instance de {class_ref.__name__}: {e}")
            return None

    def get_dependency_status(self) -> Dict[str, Any]:
        """
        Retourne le statut des dépendances

        Returns:
            Dict avec le statut des dépendances
        """
        return {
            'missing_dependencies': list(self._missing_dependencies),
            'cached_dependencies': len(self._dependency_cache),
            'successful_imports': sum(1 for v in self._dependency_cache.values() if v is not None)
        }

    def clear_cache(self):
        """Vide le cache des dépendances"""
        self._dependency_cache.clear()
        logger.info("Cache des dépendances vidé")

# ============================================================================
# SINGLETON POUR LE GESTIONNAIRE DE DÉPENDANCES
# ============================================================================

_dependency_manager_instance = None

def get_dependency_manager() -> DependencyManager:
    """
    Retourne l'instance singleton du gestionnaire de dépendances

    Returns:
        Instance de DependencyManager
    """
    global _dependency_manager_instance

    if _dependency_manager_instance is None:
        _dependency_manager_instance = DependencyManager()

    return _dependency_manager_instance

# ============================================================================
# FONCTIONS UTILITAIRES POUR LES MODULES EXTERNES
# ============================================================================

def safe_import_worldbank() -> Optional[Any]:
    """
    Import sécurisé du connecteur World Bank

    Returns:
        Instance de WorldBankConnector ou None
    """
    manager = get_dependency_manager()
    connector_class = manager.get_worldbank_connector()
    return manager.create_instance(connector_class)

def safe_import_usgs() -> Optional[Any]:
    """
    Import sécurisé du connecteur USGS

    Returns:
        Instance de USGSEarthquakeConnector ou None
    """
    manager = get_dependency_manager()
    connector_class = manager.get_usgs_connector()
    return manager.create_instance(connector_class)

def safe_import_sdr_modules() -> Dict[str, Optional[Any]]:
    """
    Import sécurisé des modules sdr_monitoring

    Returns:
        Dict avec les classes sdr_monitoring ou None
    """
    manager = get_dependency_manager()
    return manager.get_sdr_monitoring_modules()