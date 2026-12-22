"""
Flask/context.py
Contexte centralisé de l'application GEOPOL

Ce module définit AppContext, une dataclass qui centralise toutes les
dépendances de l'application pour une injection de dépendances explicite.

Architecture basée sur la méthodologie mini.txt
"""

from dataclasses import dataclass, field
from typing import Optional, Any, Dict
from flask import Flask


@dataclass
class AppContext:
    """
    Contexte central de l'application GEOPOL

    Ce contexte contient toutes les dépendances de l'application :
    - Application Flask
    - Configuration
    - DatabaseManager
    - Analyzers (sentiment, thème, géopolitique, etc.)
    - Services (RSS, API keys, LLM, etc.)
    - Modules fonctionnels

    Usage:
        ctx = AppContext(app=app, config=config)
        ctx.db_manager = init_database(ctx)
        ctx.geo_analyzer = init_analyzers(ctx)
        ...
    """

    # ========================================================================
    # CORE - Éléments essentiels
    # ========================================================================

    app: Flask
    """Instance Flask de l'application"""

    config: Dict[str, Any]
    """Configuration de l'application (depuis .env et settings)"""

    # ========================================================================
    # DATABASE - Gestionnaires de bases de données
    # ========================================================================

    db_manager: Optional[Any] = None
    """DatabaseManager pour rss_analyzer.db (principale)"""

    economic_db_manager: Optional[Any] = None
    """DatabaseManager pour geopol.db (données économiques)"""

    # ========================================================================
    # ANALYZERS - Analyseurs et extracteurs
    # ========================================================================

    # Analyseurs géopolitiques
    geo_narrative_analyzer: Optional[Any] = None
    """GeoNarrativeAnalyzer - Analyse de narratifs géopolitiques"""

    entity_extractor: Optional[Any] = None
    """GeopoliticalEntityExtractor - Extraction d'entités géopolitiques"""

    # Analyseurs de sentiment
    sentiment_analyzer: Optional[Any] = None
    """SentimentAnalyzer - Analyse de sentiment standard"""

    batch_sentiment_analyzer: Optional[Any] = None
    """BatchSentimentAnalyzer - Analyse de sentiment par batch"""

    bayesian_analyzer: Optional[Any] = None
    """BayesianAnalyzer - Analyse bayésienne de sentiment"""

    # Analyseurs thématiques
    theme_analyzer: Optional[Any] = None
    """ThemeAnalyzer - Analyse thématique des articles"""

    theme_manager: Optional[Any] = None
    """ThemeManager - Gestion des thèmes"""

    theme_manager_advanced: Optional[Any] = None
    """ThemeManagerAdvanced - Gestion avancée des thèmes"""

    # Autres analyseurs
    corroboration_engine: Optional[Any] = None
    """CorroborationEngine - Moteur de corroboration d'articles"""

    # ========================================================================
    # SERVICES - Services applicatifs
    # ========================================================================

    # Services RSS et flux
    rss_manager: Optional[Any] = None
    """RSSManager - Gestion des flux RSS"""

    multi_source_aggregator: Optional[Any] = None
    """MultiSourceAggregator - Agrégation multi-sources"""

    # Services API et clés
    api_keys_manager: Optional[Any] = None
    """APIKeysManager - Gestion des clés API"""

    # Services IA et LLM
    llama_client: Optional[Any] = None
    """LlamaClient - Client pour llama.cpp (modèles locaux)"""

    phi_agent: Optional[Any] = None
    """PhiAgent - Agent IA Phi"""

    # Services économiques
    economic_service: Optional[Any] = None
    """EconomicDataService - Service de données économiques"""

    world_bank_connector: Optional[Any] = None
    """WorldBankConnector - Connecteur World Bank API"""

    eurostat_connector: Optional[Any] = None
    """EurostatConnector - Connecteur Eurostat API"""

    eurostat_api_client: Optional[Any] = None
    """EurostatAPIClient - Client API Eurostat"""

    cache_manager: Optional[Any] = None
    """CacheManager - Gestionnaire de cache global"""

    rate_limiter: Optional[Any] = None
    """RateLimiter - Limiteur de taux partagé (Layer 1 pour tous les connecteurs)"""

    commodity_service: Optional[Any] = None
    """CommodityService - Service commodités stratégiques"""

    watchlist_service: Optional[Any] = None
    """WatchlistService - Service surveillance personnalisée"""

    trade_service: Optional[Any] = None
    """TradeService - Service données commerce international"""

    market_service: Optional[Any] = None
    """MarketService - Service données marchés financiers"""

    smart_cache: Optional[Any] = None
    """SmartCache - Cache optimisé flux stratégiques"""

    batch_api_caller: Optional[Any] = None
    """BatchAPICaller - Appeleur API par batch"""

    # Connecteurs économiques
    yfinance_connector: Optional[Any] = None
    """YFinanceConnector - Connecteur Yahoo Finance"""

    akshare_connector: Optional[Any] = None
    """AkShareConnector - Connecteur AkShare"""

    comtrade_connector: Optional[Any] = None
    """ComtradeConnector - Connecteur UN Comtrade"""

    # Services RSS supplémentaires
    rss_aggregator: Optional[Any] = None
    """RSSAggregator - Agrégateur RSS"""

    # Services sociaux (OSOME)
    osome_analyzer: Optional[Any] = None
    """OSoMEAnalyzer - Analyseur OSOME"""

    social_aggregator: Optional[Any] = None
    """SocialAggregator - Agrégateur de données sociales"""

    propagation_detector: Optional[Any] = None
    """PropagationDetector - Détecteur de propagation sociale"""

    osome_scheduler: Optional[Any] = None
    """OSOMEScheduler - Planificateur OSOME"""

    # Services de monitoring
    sdr_monitoring_service: Optional[Any] = None
    """SDRMonitoringService - Service de monitoring SDR"""

    # ========================================================================
    # MODULES FONCTIONNELS - Modules applicatifs
    # ========================================================================

    # Modules principaux
    geopolitical_module: Optional[Any] = None
    """Module géopolitique (routes, logique métier)"""

    economic_module: Optional[Any] = None
    """Module économique (World Bank, Eurostat, etc.)"""

    satellite_module: Optional[Any] = None
    """Module satellite"""

    social_module: Optional[Any] = None
    """Module social (OSOME, propagation)"""

    demographic_module: Optional[Any] = None
    """Module démographique"""

    sdr_module: Optional[Any] = None
    """Module SDR (Software Defined Radio)"""

    security_governance_module: Optional[Any] = None
    """Module sécurité & gouvernance"""

    # Modules RSS et thématiques
    rss_module: Optional[Any] = None
    """Module gestion RSS"""

    thematic_module: Optional[Any] = None
    """Module thématique"""

    # Module IA
    ia_module: Optional[Any] = None
    """Module IA (agents, assistants)"""

    # ========================================================================
    # HELPERS & UTILITIES
    # ========================================================================

    geocoding_proxy: Optional[Any] = None
    """GeocodingProxy - Proxy pour géocodage"""

    data_exporter: Optional[Any] = None
    """DataExporter - Export de données (PDF, CSV, etc.)"""

    continuous_learning: Optional[Any] = None
    """ContinuousLearning - Apprentissage continu"""

    # ========================================================================
    # MÉTHODES UTILITAIRES
    # ========================================================================

    def get_component(self, component_name: str) -> Optional[Any]:
        """
        Récupère un composant par son nom

        Args:
            component_name: Nom du composant (ex: "db_manager", "geo_analyzer")

        Returns:
            Le composant ou None s'il n'existe pas
        """
        return getattr(self, component_name, None)

    def set_component(self, component_name: str, component: Any):
        """
        Définit un composant

        Args:
            component_name: Nom du composant
            component: Instance du composant
        """
        setattr(self, component_name, component)

    def has_component(self, component_name: str) -> bool:
        """
        Vérifie si un composant est défini

        Args:
            component_name: Nom du composant

        Returns:
            True si le composant est défini et non-None
        """
        component = getattr(self, component_name, None)
        return component is not None

    def list_initialized_components(self) -> Dict[str, bool]:
        """
        Liste tous les composants et leur état d'initialisation

        Returns:
            Dictionnaire {component_name: is_initialized}
        """
        components = {}
        for key, value in self.__dataclass_fields__.items():
            if key not in ['app', 'config']:  # Exclure core
                components[key] = self.has_component(key)
        return components


def create_app_context(app: Flask, config: Dict[str, Any]) -> AppContext:
    """
    Factory function pour créer un AppContext

    Args:
        app: Instance Flask
        config: Configuration de l'application

    Returns:
        Instance de AppContext initialisée
    """
    return AppContext(app=app, config=config)
