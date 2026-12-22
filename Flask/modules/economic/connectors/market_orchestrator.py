"""
MarketDataOrchestrator — Point d'entrée unique pour les données de marché.

Remplace les 12 instanciations dispersées de YFinanceConnector par un
singleton configuré avec :
- Rate limiting par module (budgets indépendants)
- Mémoire résiliente (dernières données connues, survivent au cache expiré)
- Round de collecte planifié (1 appel batch au lieu de N individuels)

Usage:
    # Dans init/services.py
    ctx.market_orchestrator = MarketDataOrchestrator(
        yfinance_connector=ctx.yfinance_connector,
        cache_manager=ctx.cache_manager
    )

    # Dans un route/handler
    data = ctx.market_orchestrator.get_indices(module='routes')
"""

import logging
import threading
import time
from datetime import datetime
from typing import Dict, Any, Optional

logger = logging.getLogger(__name__)


class MarketDataOrchestrator:
    """
    Orchestrateur centralisé pour les données de marché financiers.

    Coordonne les accès à YFinance via un connecteur partagé,
    avec rate limiting par module et mémoire résiliente.
    """

    def __init__(self, yfinance_connector=None, cache_manager=None):
        """
        Args:
            yfinance_connector: Instance YFinanceConnector existante (partagée)
            cache_manager: CacheManager global (L1+L2+L3)
        """
        self._yfc = yfinance_connector
        self._cache = cache_manager
        self._lock = threading.Lock()

        # Budgets rate-limit par module (requêtes/minutes)
        self._budgets: Dict[str, Dict] = {}

        # Mémoire résiliente : dernière donnée connue par clé
        self._last_data: Dict[str, Dict] = {}
        self._last_update: Dict[str, float] = {}

        # Statistiques
        self._stats = {
            'total_requests': 0,
            'cache_hits': 0,
            'last_data_fallbacks': 0,
            'collection_rounds': 0,
            'modules': {}
        }

        logger.info("[MARKET_ORCH] Orchestrateur initialisé")

    # ── Configuration des modules ───────────────────────────────

    def register_module(self, name: str, requests_per_minute: int = 10):
        """
        Enregistre un module avec son budget rate-limit.

        Args:
            name: Identifiant du module (ex: 'routes', 'alerts', 'weak')
            requests_per_minute: Quota max de requêtes par minute
        """
        with self._lock:
            self._budgets[name] = {
                'rpm': requests_per_minute,
                'used': 0,
                'window_start': time.time()
            }
            self._stats['modules'][name] = {'requests': 0, 'blocked': 0}
        logger.info("[MARKET_ORCH] Module '%s' enregistré (%d req/min)", name, requests_per_minute)

    def _check_budget(self, module: str) -> bool:
        """
        Vérifie et consomme un quota pour le module.
        Retourne True si la requête est autorisée.
        """
        if module not in self._budgets:
            return True  # Module non enregistré = pas de limite

        budget = self._budgets[module]
        now = time.time()

        with self._lock:
            # Reset de la fenêtre si > 60s
            if now - budget['window_start'] >= 60:
                budget['used'] = 0
                budget['window_start'] = now

            if budget['used'] >= budget['rpm']:
                self._stats['modules'][module]['blocked'] += 1
                logger.warning("[MARKET_ORCH] Budget épuisé pour '%s' (%d/%d)",
                               module, budget['used'], budget['rpm'])
                return False

            budget['used'] += 1
            self._stats['modules'][module]['requests'] += 1
            return True

    # ── Mémoire résiliente ──────────────────────────────────────

    def _store_last_known(self, key: str, data: Dict):
        """Stocke les dernières données connues (survit au cache expiré)."""
        self._last_data[key] = data
        self._last_update[key] = time.time()

    def get_last_known(self, key: str) -> Optional[Dict]:
        """
        Retourne les dernières données connues, même si le cache est expiré.
        Garantit que l'écran affiche toujours quelque chose.
        """
        data = self._last_data.get(key)
        if data:
            age = time.time() - self._last_update.get(key, 0)
            logger.debug("[MARKET_ORCH] last_known('%s') — age: %.0fs", key, age)
            self._stats['last_data_fallbacks'] += 1
        return data

    def get_last_update_time(self, key: str) -> Optional[str]:
        """Retourne le timestamp ISO de la dernière mise à jour pour une clé."""
        ts = self._last_update.get(key)
        if ts:
            return datetime.fromtimestamp(ts).isoformat()
        return None

    # ── API publique — Indices ──────────────────────────────────

    def get_index_data(self, symbol: str, module: str = 'default') -> Dict[str, Any]:
        """
        Récupère les données d'un indice boursier.

        Args:
            symbol: Symbole yfinance (ex: '^FCHI', '^GSPC')
            module: Nom du module appelant (pour rate limit)

        Returns:
            Dict avec success, symbol, name, current_price, change_percent, trend
        """
        self._stats['total_requests'] += 1

        if not self._check_budget(module):
            # Budget épuisé → retourner les dernières données connues
            cached = self.get_last_known(f'index_{symbol}')
            if cached:
                return cached
            return {'success': False, 'error': f'Budget {module} épuisé', 'symbol': symbol}

        if not self._yfc:
            return {'success': False, 'error': 'YFinanceConnector non disponible', 'symbol': symbol}

        try:
            result = self._yfc.get_index_data(symbol)
            if result.get('success'):
                self._store_last_known(f'index_{symbol}', result)
                self._stats['cache_hits'] += 1
            else:
                # Échec API → fallback sur last_known
                cached = self.get_last_known(f'index_{symbol}')
                if cached:
                    return cached
            return result
        except Exception as e:
            logger.error("[MARKET_ORCH] Erreur get_index_data(%s): %s", symbol, e)
            cached = self.get_last_known(f'index_{symbol}')
            return cached or {'success': False, 'error': str(e), 'symbol': symbol}

    def get_all_indices(self, module: str = 'default') -> Dict[str, Any]:
        """
        Récupère tous les indices boursiers surveillés.

        Returns:
            Dict avec success, indices (dict par symbol), timestamp, stats
        """
        self._stats['total_requests'] += 1

        if not self._check_budget(module):
            cached = self.get_last_known('all_indices')
            if cached:
                return cached
            return {'success': False, 'error': f'Budget {module} épuisé', 'indices': {}}

        if not self._yfc:
            return {'success': False, 'error': 'YFinanceConnector non disponible', 'indices': {}}

        try:
            result = self._yfc.get_all_indices()
            if result.get('success'):
                self._store_last_known('all_indices', result)
            else:
                cached = self.get_last_known('all_indices')
                if cached:
                    return cached
            return result
        except Exception as e:
            logger.error("[MARKET_ORCH] Erreur get_all_indices: %s", e)
            cached = self.get_last_known('all_indices')
            return cached or {'success': False, 'error': str(e), 'indices': {}}

    # ── API publique — Matériaux stratégiques ───────────────────

    def get_commodity_data(self, symbol: str, module: str = 'default') -> Dict[str, Any]:
        """Récupère les données d'une commodité."""
        self._stats['total_requests'] += 1

        if not self._check_budget(module):
            cached = self.get_last_known(f'commodity_{symbol}')
            return cached or {'success': False, 'error': f'Budget {module} épuisé', 'symbol': symbol}

        if not self._yfc:
            return {'success': False, 'error': 'YFinanceConnector non disponible', 'symbol': symbol}

        try:
            result = self._yfc.get_commodity_data(symbol)
            if result.get('success'):
                self._store_last_known(f'commodity_{symbol}', result)
            else:
                cached = self.get_last_known(f'commodity_{symbol}')
                if cached:
                    return cached
            return result
        except Exception as e:
            logger.error("[MARKET_ORCH] Erreur get_commodity_data(%s): %s", symbol, e)
            cached = self.get_last_known(f'commodity_{symbol}')
            return cached or {'success': False, 'error': str(e), 'symbol': symbol}

    def get_all_strategic_materials(self, module: str = 'default') -> Dict[str, Any]:
        """Récupère tous les matériaux stratégiques (commodités + actions)."""
        self._stats['total_requests'] += 1

        if not self._check_budget(module):
            cached = self.get_last_known('all_materials')
            return cached or {'success': False, 'error': f'Budget {module} épuisé'}

        if not self._yfc:
            return {'success': False, 'error': 'YFinanceConnector non disponible'}

        try:
            result = self._yfc.get_all_strategic_materials()
            if result.get('success'):
                self._store_last_known('all_materials', result)
            else:
                cached = self.get_last_known('all_materials')
                if cached:
                    return cached
            return result
        except Exception as e:
            logger.error("[MARKET_ORCH] Erreur get_all_strategic_materials: %s", e)
            cached = self.get_last_known('all_materials')
            return cached or {'success': False, 'error': str(e)}

    # ── API publique — Actions stratégiques ─────────────────────

    def get_strategic_stock_data(self, symbol: str, module: str = 'default') -> Dict[str, Any]:
        """Récupère les données d'une action matériau stratégique."""
        self._stats['total_requests'] += 1

        if not self._check_budget(module):
            cached = self.get_last_known(f'stock_{symbol}')
            return cached or {'success': False, 'error': f'Budget {module} épuisé', 'symbol': symbol}

        if not self._yfc:
            return {'success': False, 'error': 'YFinanceConnector non disponible', 'symbol': symbol}

        try:
            result = self._yfc.get_strategic_stock_data(symbol)
            if result.get('success'):
                self._store_last_known(f'stock_{symbol}', result)
            else:
                cached = self.get_last_known(f'stock_{symbol}')
                if cached:
                    return cached
            return result
        except Exception as e:
            logger.error("[MARKET_ORCH] Erreur get_strategic_stock_data(%s): %s", symbol, e)
            cached = self.get_last_known(f'stock_{symbol}')
            return cached or {'success': False, 'error': str(e), 'symbol': symbol}

    # ── API publique — Historique ───────────────────────────────

    def get_historical_data(self, symbol: str, period: str = '6mo',
                            module: str = 'default', timeout: int = 10) -> Dict[str, Any]:
        """
        Récupère les données historiques d'un symbole.

        Args:
            symbol: Symbole yfinance
            period: Période (ex: '6mo', '1y', '5d')
            module: Nom du module appelant
            timeout: Timeout en secondes
        """
        self._stats['total_requests'] += 1

        if not self._check_budget(module):
            cached = self.get_last_known(f'hist_{symbol}_{period}')
            return cached or {'success': False, 'error': f'Budget {module} épuisé'}

        if not self._yfc:
            return {'success': False, 'error': 'YFinanceConnector non disponible'}

        try:
            result = self._yfc.get_historical_data(symbol, period=period, timeout=timeout)
            if result.get('success'):
                cache_key = f'hist_{symbol}_{period}'
                self._store_last_known(cache_key, result)
            else:
                cache_key = f'hist_{symbol}_{period}'
                cached = self.get_last_known(cache_key)
                if cached:
                    return cached
            return result
        except Exception as e:
            logger.error("[MARKET_ORCH] Erreur get_historical_data(%s): %s", symbol, e)
            cached = self.get_last_known(f'hist_{symbol}_{period}')
            return cached or {'success': False, 'error': str(e)}

    def get_any_symbol_price(self, symbol: str, module: str = 'default') -> Dict[str, Any]:
        """Récupère le prix d'un symbole quelconque (ETF, action, indice, future)."""
        self._stats['total_requests'] += 1

        if not self._check_budget(module):
            cached = self.get_last_known(f'any_{symbol}')
            return cached or {'success': False, 'error': f'Budget {module} épuisé', 'symbol': symbol}

        if not self._yfc:
            return {'success': False, 'error': 'YFinanceConnector non disponible', 'symbol': symbol}

        try:
            result = self._yfc.get_any_symbol_price(symbol)
            if result.get('success'):
                self._store_last_known(f'any_{symbol}', result)
            else:
                cached = self.get_last_known(f'any_{symbol}')
                if cached:
                    return cached
            return result
        except Exception as e:
            logger.error("[MARKET_ORCH] Erreur get_any_symbol_price(%s): %s", symbol, e)
            cached = self.get_last_known(f'any_{symbol}')
            return cached or {'success': False, 'error': str(e), 'symbol': symbol}

    # ── Round de collecte (scheduler) ───────────────────────────

    def run_collection_round(self, categories: list = None) -> Dict[str, Any]:
        """
        Round complet de collecte — appelé par APScheduler.

        Met à jour les données pour toutes les catégories demandées
        et stocke les résultats en mémoire résiliente.

        Args:
            categories: Liste des catégories à collecter.
                        Par défaut: ['indices', 'materials']
                        Options: 'indices', 'materials', 'stocks'

        Returns:
            Statistiques du round
        """
        if categories is None:
            categories = ['indices', 'materials']

        round_stats = {
            'started_at': datetime.now().isoformat(),
            'categories': {},
            'errors': []
        }

        logger.info("[MARKET_ORCH] Début round de collecte: %s", categories)

        if 'indices' in categories:
            try:
                result = self.get_all_indices(module='collection_round')
                round_stats['categories']['indices'] = {
                    'success': result.get('success', False),
                    'count': len(result.get('indices', {}))
                }
            except Exception as e:
                round_stats['errors'].append(f"indices: {e}")
                logger.error("[MARKET_ORCH] Erreur round indices: %s", e)

        if 'materials' in categories:
            try:
                result = self.get_all_strategic_materials(module='collection_round')
                round_stats['categories']['materials'] = {
                    'success': result.get('success', False),
                    'commodities': result.get('stats', {}).get('commodities_count', 0),
                    'stocks': result.get('stats', {}).get('stocks_count', 0)
                }
            except Exception as e:
                round_stats['errors'].append(f"materials: {e}")
                logger.error("[MARKET_ORCH] Erreur round materials: %s", e)

        round_stats['finished_at'] = datetime.now().isoformat()
        self._stats['collection_rounds'] += 1

        logger.info("[MARKET_ORCH] Round terminé: %s", round_stats['categories'])
        return round_stats

    # ── Accès au connecteur sous-jacent (compatibilité) ────────

    @property
    def yfinance(self):
        """Accès direct au YFinanceConnector sous-jacent (pour compatibilité)."""
        return self._yfc

    # ── Statistiques ────────────────────────────────────────────

    def get_stats(self) -> Dict[str, Any]:
        """Retourne les statistiques de l'orchestrateur."""
        return {
            'total_requests': self._stats['total_requests'],
            'cache_hits': self._stats['cache_hits'],
            'last_data_fallbacks': self._stats['last_data_fallbacks'],
            'collection_rounds': self._stats['collection_rounds'],
            'registered_modules': list(self._budgets.keys()),
            'modules': self._stats['modules'],
            'last_known_keys': list(self._last_data.keys()),
            'budgets': {
                name: {
                    'rpm': b['rpm'],
                    'used_current_window': b['used']
                }
                for name, b in self._budgets.items()
            }
        }

    def health_check(self) -> Dict[str, Any]:
        """Retourne le statut de santé de l'orchestrateur."""
        yfc_healthy = False
        if self._yfc:
            try:
                yfc_healthy = self._yfc.test_connection()
            except Exception:
                yfc_healthy = False

        return {
            'status': 'healthy' if yfc_healthy else 'degraded',
            'yfinance_connected': yfc_healthy,
            'registered_modules': len(self._budgets),
            'last_known_data_count': len(self._last_data),
            'last_data_age_seconds': {
                key: round(time.time() - ts, 0)
                for key, ts in self._last_update.items()
            } if self._last_update else {}
        }


# ── Fonction d'aide pour l'init ────────────────────────────────

def create_market_orchestrator(yfinance_connector=None, cache_manager=None,
                                modules: Dict[str, int] = None) -> MarketDataOrchestrator:
    """
    Factory function pour créer et configurer l'orchestrateur.

    Args:
        yfinance_connector: Instance YFinanceConnector
        cache_manager: CacheManager global
        modules: Dict {nom: rpm} des modules à enregistrer.
                 Par défaut: routes(10), economic(8), alerts(5),
                 weak(2), scheduled(5), chart(3), collection_round(3)

    Returns:
        MarketDataOrchestrator configuré
    """
    orch = MarketDataOrchestrator(
        yfinance_connector=yfinance_connector,
        cache_manager=cache_manager
    )

    if modules is None:
        modules = {
            'routes': 10,
            'economic': 8,
            'alerts': 5,
            'weak': 2,
            'scheduled': 5,
            'chart': 3,
            'collection_round': 3,
        }

    for name, rpm in modules.items():
        orch.register_module(name, requests_per_minute=rpm)

    return orch
