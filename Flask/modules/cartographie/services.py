"""
Module Cartographie - Services

CartographieService encapsule la logique métier principale du module cartographie.
Ce service est conçu pour être testable en isolation et indépendant
de l'architecture globale de l'application.
"""


class CartographieService:
    """Service principal du module cartographie.

    Responsabilités:
    - Gestion des patterns géopolitiques
    - Configuration des couches cartographiques
    - Coordination des données géospatiales
    - Intégration avec les connecteurs météo et sismique
    """

    def __init__(self, ctx):
        """Initialise le service cartographie.

        Args:
            ctx (AppContext): Contexte de l'application
        """
        self.ctx = ctx
        self.app = ctx.app
        self.config = ctx.config
        # Logger est optionnel - utiliser un logger nul si non disponible
        self.logger = ctx.logger if hasattr(ctx, 'logger') and ctx.logger else self._create_null_logger()
        self._initialized = False

    def initialize_cartographie(self):
        """Initialisation principale du service cartographie.

        Cette méthode orchestrer l'initialisation complète du module cartographie
        en suivant un processus séquentiel et sécurisé.

        Returns:
            bool: True si l'initialisation a réussi

        Raises:
            RuntimeError: En cas d'erreur d'initialisation
        """
        try:
            # Vérifier que le service n'est pas déjà initialisé
            if self._initialized:
                self.logger.warning("CartographieService déjà initialisé")
                return True

            # Charger la configuration cartographique
            self._load_cartographie_configuration()

            # Initialiser les composants cartographiques
            self._init_cartographie_components()

            # Marquer comme initialisé
            self._initialized = True
            self.logger.info("CartographieService initialisé avec succès")

            return True

        except Exception as e:
            self.logger.error(f"Échec de l'initialisation de CartographieService: {e}", exc_info=True)
            raise RuntimeError(f"Échec de l'initialisation de CartographieService: {e}") from e

    def _load_cartographie_configuration(self):
        """Charge et valide la configuration cartographique.

        Cette méthode charge la configuration spécifique au module cartographie
        et valide les paramètres critiques pour le bon fonctionnement.

        Raises:
            ValueError: Si la configuration est invalide
        """
        # Vérifier la configuration de base
        if not self.config:
            raise ValueError("Configuration non disponible")

        # Charger les paramètres cartographiques
        self.default_view = self.config.get('CARTOGRAPHIE_DEFAULT_VIEW', {
            'center': [20, 0],  # lat, lon
            'zoom': 2
        })

        self.patterns_config = self.config.get('CARTOGRAPHIE_PATTERNS', {
            'default_days': 7,
            'default_min_countries': 2,
            'max_days': 30,
            'max_min_countries': 10
        })

        self.layers_config = self.config.get('CARTOGRAPHIE_LAYERS', {
            'geopolitical_entities': {
                'enabled': True,
                'opacity': 0.7,
                'z_index': 350
            },
            'weather': {
                'enabled': False,
                'opacity': 0.6,
                'z_index': 200
            },
            'earthquakes': {
                'enabled': False,
                'opacity': 0.8,
                'z_index': 400
            }
        })

        self.logger.debug(f"Configuration cartographique chargée: {len(self.layers_config)} couches")

    def _init_cartographie_components(self):
        """Initialise les composants cartographiques.

        Initialise les services et connecteurs nécessaires au module cartographie.
        Implémente un mécanisme de fallback pour les composants non disponibles.
        """
        # Initialisation des connecteurs (si disponibles)
        self._init_connectors()

        # Initialisation du cache cartographique
        self._init_cache()

        # Initialisation des données de base
        self._init_base_data()

    def _init_connectors(self):
        """Initialise les connecteurs météo et sismique."""
        try:
            # Connecteur météo OpenMeteo
            try:
                from Flask.modules.satellite.connectors.open_meteo import OpenMeteoConnector
                self.weather_connector = OpenMeteoConnector()
                self.logger.info("Connecteur météo OpenMeteo initialisé")
            except Exception as e:
                self.logger.warning(f"Connecteur météo non disponible: {e}")
                self.weather_connector = None

            # Connecteur sismique USGS
            try:
                from Flask.modules.geopolitical.connectors.earthquake_usgs import USGSEarthquakeConnector
                self.earthquake_connector = USGSEarthquakeConnector()
                self.logger.info("Connecteur sismique USGS initialisé")
            except Exception as e:
                self.logger.warning(f"Connecteur sismique non disponible: {e}")
                self.earthquake_connector = None

        except Exception as e:
            self.logger.error(f"Erreur lors de l'initialisation des connecteurs: {e}")

    def _init_cache(self):
        """Initialise le cache cartographique."""
        try:
            # Vérifier si un cache manager est disponible dans le contexte
            cache_manager = self.ctx.get_component('cache_manager')
            if cache_manager:
                self.cache_manager = cache_manager
                self.logger.info("Cache manager cartographique initialisé")
            else:
                self.logger.warning("Cache manager non disponible - mode dégradé")
                self.cache_manager = None

        except Exception as e:
            self.logger.error(f"Erreur lors de l'initialisation du cache: {e}")
            self.cache_manager = None

    def _init_base_data(self):
        """Initialise les données de base cartographiques."""
        # Source unique de coordonnées via module geo_coding centralisé
        try:
            from Flask.modules.geopolitical.geo_coding import COUNTRY_COORDS
            self.country_coordinates = COUNTRY_COORDS
        except Exception as e:
            self.logger.warning(f"geo_coding non disponible, fallback coordonnées minimales: {e}")
            self.country_coordinates = {
                'FR': [46.2276, 2.2137], 'DE': [51.1657, 10.4515],
                'US': [37.0902, -95.7129], 'CN': [35.8617, 104.1954],
                'RU': [61.5240, 105.3188], 'UA': [48.3794, 31.1656],
            }

        # Couches cartographiques par défaut
        self.available_layers = {
            'geopolitical_entities': {
                'name': 'Entités Géopolitiques',
                'description': 'Zones géopolitiques et frontières',
                'type': 'vector',
                'enabled': True,
                'opacity': 0.7,
                'z_index': 350
            },
            'weather': {
                'name': 'Conditions Météo',
                'description': 'Données météorologiques en temps réel',
                'type': 'raster',
                'enabled': False,
                'opacity': 0.6,
                'z_index': 200
            },
            'earthquakes': {
                'name': 'Séismes',
                'description': 'Activité sismique mondiale',
                'type': 'point',
                'enabled': False,
                'opacity': 0.8,
                'z_index': 400
            }
        }

        self.logger.info(f"Données de base cartographiques initialisées: {len(self.country_coordinates)} pays, {len(self.available_layers)} couches")

    def _create_null_logger(self):
        """Crée un logger nul pour éviter les erreurs si aucun logger n'est disponible.

        Returns:
            object: Logger nul avec les méthodes de base
        """
        class NullLogger:
            def debug(self, msg, *args, **kwargs):
                pass

            def info(self, msg, *args, **kwargs):
                pass

            def warning(self, msg, *args, **kwargs):
                pass

            def error(self, msg, *args, **kwargs):
                pass

            def exception(self, msg, *args, **kwargs):
                pass

        return NullLogger()

    def get_status(self):
        """Retourne l'état du service cartographie.

        Returns:
            dict: État détaillé du service
        """
        return {
            'initialized': self._initialized,
            'config_loaded': bool(self.config),
            'app_configured': bool(self.app),
            'connectors': {
                'weather': self.weather_connector is not None,
                'earthquakes': self.earthquake_connector is not None
            },
            'cache_available': self.cache_manager is not None,
            'base_data_loaded': len(self.country_coordinates) > 0
        }

    def get_patterns(self, days: int = 7, min_countries: int = 2):
        """
        Récupère les patterns géopolitiques enrichis depuis GeoNarrativeAnalyzer.

        Args:
            days: Nombre de jours de recherche
            min_countries: Nombre minimum de pays par pattern

        Returns:
            list: Liste de patterns, ou None si l'analyseur est indisponible
        """
        try:
            # Valider les paramètres
            if days < 1 or days > self.patterns_config['max_days']:
                raise ValueError(f"Paramètre days invalide: {days}")
            if min_countries < 2 or min_countries > self.patterns_config['max_min_countries']:
                raise ValueError(f"Paramètre min_countries invalide: {min_countries}")

            patterns = self._get_real_patterns_from_analyzer(days, min_countries)
            if patterns:
                return patterns

            self.logger.warning("GeoNarrativeAnalyzer indisponible — pas de patterns")
            return None

        except Exception as e:
            self.logger.error(f"Erreur lors de la récupération des patterns: {e}")
            return None

    def _get_real_patterns_from_analyzer(self, days: int, min_countries: int):
        """
        Récupère les vrais patterns depuis GeoNarrativeAnalyzer.

        Args:
            days: Nombre de jours
            min_countries: Nombre minimum de pays

        Returns:
            list: Liste de patterns réels, ou None si non disponible
        """
        try:
            analyzer = self.ctx.get_component('geo_narrative_analyzer') or self.ctx.app.config.get('geo_narrative_analyzer')
            if analyzer is None:
                # Fallback : chercher dans app.config
                analyzer = self.ctx.app.config.get('geo_narrative_analyzer')
            if analyzer is None:
                return None

            patterns = analyzer.detect_transnational_patterns(
                days=days,
                min_countries=min_countries
            )
            if patterns:
                self.logger.info(f"[OK] {len(patterns)} patterns réels depuis GeoNarrativeAnalyzer")
            return patterns or None
        except Exception as e:
            self.logger.warning(f"GeoNarrativeAnalyzer indisponible: {e}")
            return None

    def get_available_layers(self):
        """Retourne la liste des couches cartographiques disponibles.

        Returns:
            dict: Dictionnaire des couches disponibles
        """
        return self.available_layers.copy()

    def get_country_coordinates(self):
        """Retourne les coordonnées des pays.

        Returns:
            dict: Coordonnées des pays
        """
        return self.country_coordinates.copy()

    def get_default_view(self):
        """Retourne la vue par défaut de la carte.

        Returns:
            dict: Configuration de la vue par défaut
        """
        return self.default_view.copy()

    def enable_layer(self, layer_name: str, opacity: float = None):
        """Active une couche cartographique.

        Args:
            layer_name: Nom de la couche
            opacity: Opacité de la couche (optionnel)

        Returns:
            bool: True si succès
        """
        if layer_name in self.available_layers:
            self.available_layers[layer_name]['enabled'] = True
            if opacity is not None:
                self.available_layers[layer_name]['opacity'] = max(0.0, min(1.0, opacity))
            self.logger.info(f"Couche {layer_name} activée (opacité: {self.available_layers[layer_name]['opacity']})")
            return True
        else:
            self.logger.warning(f"Couche inconnue: {layer_name}")
            return False

    def disable_layer(self, layer_name: str):
        """Désactive une couche cartographique.

        Args:
            layer_name: Nom de la couche

        Returns:
            bool: True si succès
        """
        if layer_name in self.available_layers:
            self.available_layers[layer_name]['enabled'] = False
            self.logger.info(f"Couche {layer_name} désactivée")
            return True
        else:
            self.logger.warning(f"Couche inconnue: {layer_name}")
            return False

    def get_weather_data(self, latitude: float, longitude: float):
        """Récupère les données météo pour une position.

        Args:
            latitude: Latitude
            longitude: Longitude

        Returns:
            dict: Données météo ou None
        """
        if not self.weather_connector:
            self.logger.warning("Connecteur météo non disponible")
            return None

        try:
            return self.weather_connector.get_current_weather(latitude, longitude)
        except Exception as e:
            self.logger.error(f"Erreur lors de la récupération des données météo: {e}")
            return None

    def get_earthquake_data(self, days: int = 7, min_magnitude: float = 4.5):
        """Récupère les données sismiques.

        Args:
            days: Nombre de jours
            min_magnitude: Magnitude minimale

        Returns:
            list: Liste de séismes ou None
        """
        if not self.earthquake_connector:
            self.logger.warning("Connecteur sismique non disponible")
            return None

        try:
            earthquakes = self.earthquake_connector.fetch_earthquakes_by_feed('all_week')
            if earthquakes:
                # Filtrer par magnitude
                filtered = [eq for eq in earthquakes if eq.magnitude >= min_magnitude]
                return filtered
            return []
        except Exception as e:
            self.logger.error(f"Erreur lors de la récupération des données sismiques: {e}")
            return None