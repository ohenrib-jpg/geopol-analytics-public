# Flask/insee_scraper.py
"""
Wrappers de compatibilité INSEE → Eurostat
Migration transparente pour utiliser Eurostat API au lieu du scraping INSEE SDMX
"""

import logging
from datetime import datetime
from typing import Dict, Any

logger = logging.getLogger(__name__)

# ========================================================================
# WRAPPERS DE MIGRATION VERS EUROSTAT
# ========================================================================
# Ces wrappers maintiennent l'interface INSEE tout en utilisant Eurostat
# en arrière-plan. Cela permet une migration transparente sans casser
# le code existant dans indicators_data_collector.py et les routes.
# ========================================================================

class INSEEScraper:
    """
    Wrapper de compatibilité : utilise EurostatHybridConnector en interne
    Émule l'interface INSEEScraper pour migration transparente

    Avantages de la migration Eurostat :
    - API JSON moderne (vs SDMX XML lent)
    - Pas de téléchargement massif au démarrage (180s → 50s)
    - Cache SQLite intelligent
    - Fallback multi-sources (World Bank, OECD)
    - Données harmonisées EU (IPCH, BIT, SEC 2010)
    """

    def __init__(self, connector=None):
        # Le connecteur Eurostat exige ses dépendances (client d'API, cache) : il est construit une fois par
        # l'application (Flask/init/services.py). Jusqu'au 17/12/2026, ce wrapper le construisait sans argument et
        # échouait à chaque appel. Il est passé ici, ou lu dans l'application au premier usage.
        self._connector = connector
        logger.info("[MIGRATION] INSEEScraper (compat) -> Eurostat backend")

    @property
    def eurostat(self):
        if self._connector is None:
            try:
                from flask import current_app
                self._connector = current_app.config.get('eurostat_connector')
            except RuntimeError:          # hors d'un contexte d'application
                self._connector = None
        return self._connector

    def get_indicators(self, force_refresh: bool = False) -> Dict[str, Any]:
        """
        Récupère les indicateurs via Eurostat (compatibilité INSEE)

        Args:
            force_refresh: Force le rafraîchissement du cache (ignoré - Eurostat gère le cache)

        Returns:
            Dict avec format compatible routes existantes :
            {
                'success': bool,
                'indicators': {
                    'indicator_id': {
                        'name': str,
                        'value': float,
                        'unit': str,
                        'period': str,
                        'change_percent': float,
                        'source': str,
                        'reliability': str
                    }
                },
                'source': str,
                'timestamp': str
            }
        """
        try:
            if self.eurostat is None:
                return {'success': False, 'error': 'connecteur Eurostat indisponible', 'indicators': {}}
            # Récupérer indicateurs Eurostat
            result = self.eurostat.get_multiple_indicators([
                'gdp', 'inflation', 'unemployment', 'gini'
            ])

            if not result.get('success'):
                logger.warning("[WARN] Eurostat API error, fallback actif")
                return {'success': False, 'error': 'Eurostat API error'}

            # Convertir format Eurostat -> format INSEE attendu
            indicators_formatted = {}

            for indicator_id, indicator_data in result['indicators'].items():
                if indicator_data.get('success'):
                    indicators_formatted[indicator_id] = {
                        'name': indicator_data['indicator_name'],
                        'value': indicator_data['value'],
                        'unit': indicator_data['unit'],
                        'period': indicator_data['period'],
                        'change_percent': indicator_data.get('change_percent'),   # absente : None (règle 1)
                        'source': f"{indicator_data['source']} (via Eurostat)",
                        'reliability': indicator_data.get('reliability', 'official')
                    }

            logger.info(f"[OK] {len(indicators_formatted)} indicateurs récupérés via Eurostat")

            return {
                'success': True,
                'indicators': indicators_formatted,
                'source': 'Eurostat (migration INSEE)',
                'timestamp': datetime.now().isoformat()
            }

        except Exception as e:
            logger.error(f"[ERROR] Erreur INSEEScraper (compat): {e}")
            return {
                'success': False,
                'error': str(e),
                'indicators': {}
            }

    def force_refresh(self):
        """
        Force le rafraîchissement (compatibilité)

        Note : Eurostat gère le cache automatiquement via TTL SQLite.
        Cette méthode est conservée pour compatibilité mais n'a pas d'effet.
        """
        logger.info("[MIGRATION] Force refresh via Eurostat")
        return self.get_indicators(force_refresh=True)


class INSEEAPIWrapperMigrated:
    """
    Wrapper Eurostat qui émule l'interface INSEEAPIWrapper

    Utilisé par indicators_data_collector.py via :
    from insee_scraper import INSEEAPIWrapperMigrated as INSEEAPIWrapper

    Cette approche permet de migrer vers Eurostat sans modifier
    une seule ligne dans le code métier (collecteur, routes, jobs).
    """

    def __init__(self, connector=None):
        self.scraper = INSEEScraper(connector)
        logger.info("[MIGRATION] INSEEAPIWrapper -> Eurostat via INSEEScraper")

    def get_indicators(self, force_refresh: bool = False) -> Dict[str, Any]:
        """
        Alias pour get_indicators (compatibilité API)

        Args:
            force_refresh: Force refresh (passé au scraper mais ignoré)

        Returns:
            Dict des indicateurs (format compatible avec routes existantes)
        """
        return self.scraper.get_indicators(force_refresh)

    def get_economic_indicators(self, force_refresh: bool = False) -> Dict[str, Any]:
        """
        Alias pour get_economic_indicators (compatibilité API legacy)

        Args:
            force_refresh: Force refresh (passé au scraper mais ignoré)

        Returns:
            Dict des indicateurs (format compatible avec routes existantes)
        """
        return self.scraper.get_indicators(force_refresh)


# ========================================================================
# NOTES DE MIGRATION
# ========================================================================
#
# FICHIERS ARCHIVÉS (code obsolète supprimé) :
# - INSEEBDMClient : Client SDMX lent (19MB XML × 5 = 95MB au démarrage)
# - EconomicDataCollector : Collecteur basé sur scraping
# - INSEEAPIWrapper : Ancienne interface (remplacée par INSEEAPIWrapperMigrated)
#
# AVANTAGES DE LA MIGRATION :
# - Démarrage : 180s → 50s (-74%)
# - API moderne : JSON au lieu de SDMX XML
# - Cache intelligent : SQLite avec TTL
# - Fallback robuste : Eurostat → World Bank → OECD → Référence
# - Données harmonisées : IPCH, BIT, SEC 2010 (identiques INSEE)
#
# COMPATIBILITÉ :
# - Aucune modification du code métier requis
# - Format de retour identique
# - Interface API préservée
#
# DOCUMENTATION COMPLÈTE :
# - RAPPORT_MIGRATION_INSEE_API.md : Plan de migration
# - MAPPING_INSEE_EUROSTAT.md : Correspondances indicateurs
# - RAPPORT_MIGRATION_TESTS.md : Tests et validation
#
# Date migration : 2026-01-03
# ========================================================================


if __name__ == "__main__":
    # Test rapide du wrapper
    logging.basicConfig(level=logging.INFO)

    print("\n" + "="*60)
    print("🧪 TEST WRAPPER EUROSTAT (Migration INSEE)")
    print("="*60)

    wrapper = INSEEAPIWrapperMigrated()
    data = wrapper.get_indicators()

    if data.get('success'):
        print(f"\n✅ {len(data['indicators'])} indicateurs récupérés")
        print(f"📅 Source : {data['source']}")
        print(f"🕐 Timestamp : {data['timestamp']}")

        print("\n📊 Indicateurs :")
        for indicator_id, indicator_data in data['indicators'].items():
            print(f"\n  {indicator_data['name']} :")
            print(f"    Valeur : {indicator_data['value']} {indicator_data['unit']}")
            print(f"    Période : {indicator_data['period']}")
            print(f"    Source : {indicator_data['source']}")
    else:
        print(f"\n❌ Erreur : {data.get('error', 'Unknown')}")

    print("\n" + "="*60)
