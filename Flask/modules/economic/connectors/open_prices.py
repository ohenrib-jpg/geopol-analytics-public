"""
Open Prices Connector — API Open Food Facts
Prix réels de produits alimentaires en supermarché, géolocalisés.
API publique sans authentification (lectures).
https://prices.openfoodfacts.org/api/docs
"""

import logging
import requests
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any

from Flask.modules.core.shared.connectors import ConnectorBase

logger = logging.getLogger(__name__)

# Catégories du panier ICR — mapping vers tags Open Prices
BASKET_CATEGORIES = {
    'dry_goods': {
        'label': 'Produits secs',
        'tags': ['en:pastas', 'en:rices', 'en:flours', 'en:cereals', 'en:breads'],
    },
    'fresh_produce': {
        'label': 'Fruits & Légumes',
        'tags': ['en:fruits', 'en:vegetables', 'en:fresh-foods'],
    },
    'proteins': {
        'label': 'Protéines animales',
        'tags': ['en:meats', 'en:poultries', 'en:eggs', 'en:fishes'],
    },
    'dairy': {
        'label': 'Produits laitiers',
        'tags': ['en:dairies', 'en:milks', 'en:cheeses', 'en:butters', 'en:yogurts'],
    },
    'frozen': {
        'label': 'Surgelés',
        'tags': ['en:frozen-foods'],
    },
    'beverages': {
        'label': 'Boissons',
        'tags': ['en:beverages', 'en:waters', 'en:juices'],
    },
}


class OpenPricesConnector(ConnectorBase):
    """Connecteur vers l'API Open Prices (Open Food Facts)"""

    CONNECTOR_NAME = 'open_prices'
    BASE_URL = "https://prices.openfoodfacts.org/api/v1"
    REQUIRED_CONFIG = []
    TIMEOUT_DEFAULT = 15

    def __init__(self, config: Optional[Dict[str, Any]] = None, **kwargs):
        config = config or {}
        super().__init__(config, **kwargs)
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'GeopolAnalytics/2.0 (ICR module)',
            'Accept': 'application/json',
        })
        self.logger.info("[OPEN_PRICES] Connecteur initialisé")

    def test_connection(self) -> bool:
        try:
            self._apply_rate_limit()
            resp = self.session.get(
                f"{self.BASE_URL}/prices/stats",
                timeout=self.TIMEOUT_DEFAULT,
            )
            return resp.status_code == 200
        except Exception as e:
            self.logger.error("[OPEN_PRICES] Test connexion: %s", e)
            return False

    def health_check(self) -> Dict[str, Any]:
        ok = self.test_connection()
        return {
            'status': 'healthy' if ok else 'unhealthy',
            'service': 'Open Prices (Open Food Facts)',
            'base_url': self.BASE_URL,
        }

    # ── Méthodes métier ──────────────────────────────────────────────

    def get_category_avg_price(self, category_tag: str,
                                country: str = 'FR',
                                days: int = 90,
                                max_pages: int = 3) -> Optional[Dict]:
        """Prix moyen pour une catégorie de produits dans un pays.

        Args:
            category_tag: tag Open Prices (ex: 'en:pastas')
            country: code ISO 2 lettres
            days: fenêtre temporelle
            max_pages: pages max à parcourir (10 résultats/page)

        Returns:
            {'avg_price': float, 'count': int, 'currency': str, 'category': str}
        """
        cache_key = f"op_cat_{country}_{category_tag}_{days}"
        cached = self._get_cached(cache_key)
        if cached:
            return cached

        date_from = (datetime.utcnow() - timedelta(days=days)).strftime('%Y-%m-%d')
        prices = []

        for page in range(1, max_pages + 1):
            try:
                self._apply_rate_limit()
                resp = self.session.get(
                    f"{self.BASE_URL}/prices",
                    params={
                        'category_tag': category_tag,
                        'location_osm_address_country__code': country.upper(),
                        'currency': 'EUR' if country in ('FR', 'DE', 'ES', 'IT', 'BE', 'NL') else 'USD',
                        'date__gte': date_from,
                        'price_is_discounted': 'false',
                        'page': page,
                        'page_size': 50,
                    },
                    timeout=self.TIMEOUT_DEFAULT,
                )
                if resp.status_code != 200:
                    break

                data = resp.json()
                items = data.get('items', [])
                if not items:
                    break

                for item in items:
                    p = item.get('price')
                    if p and isinstance(p, (int, float)) and 0.01 < p < 500:
                        prices.append(p)

            except Exception as e:
                self.logger.debug("[OPEN_PRICES] Page %d: %s", page, e)
                break

        if not prices:
            return None

        result = {
            'avg_price': round(sum(prices) / len(prices), 2),
            'median_price': round(sorted(prices)[len(prices) // 2], 2),
            'count': len(prices),
            'currency': 'EUR',
            'category': category_tag,
            'period_days': days,
        }
        self._set_cache(cache_key, result, ttl=86400)
        return result

    def get_basket_prices(self, country: str = 'FR',
                           days: int = 90) -> Dict[str, Any]:
        """Prix du panier de référence ICR pour un pays.

        Agrège les prix moyens par catégorie du panier commun.
        """
        cache_key = f"op_basket_{country}_{days}"
        cached = self._get_cached(cache_key)
        if cached:
            return cached

        basket = {}
        total_price = 0.0
        categories_found = 0

        for cat_key, cat_def in BASKET_CATEGORIES.items():
            cat_prices = []
            for tag in cat_def['tags']:
                result = self.get_category_avg_price(tag, country, days, max_pages=2)
                if result and result.get('avg_price'):
                    cat_prices.append(result['avg_price'])

            if cat_prices:
                avg = round(sum(cat_prices) / len(cat_prices), 2)
                basket[cat_key] = {
                    'label': cat_def['label'],
                    'avg_price': avg,
                    'sub_categories': len(cat_prices),
                }
                total_price += avg
                categories_found += 1

        result = {
            'success': categories_found > 0,
            'country': country,
            'basket': basket,
            'basket_total': round(total_price, 2),
            'categories_found': categories_found,
            'categories_total': len(BASKET_CATEGORIES),
            'confidence': round(categories_found / len(BASKET_CATEGORIES) * 100),
            'period_days': days,
            'timestamp': datetime.utcnow().isoformat(),
        }
        if categories_found > 0:
            self._set_cache(cache_key, result, ttl=86400)
        return result

    def get_price_evolution(self, country: str = 'FR',
                             category_tag: str = 'en:pastas',
                             months: int = 12) -> Optional[Dict]:
        """Évolution des prix sur N mois pour une catégorie.

        Retourne un point par mois (prix moyen).
        """
        cache_key = f"op_evol_{country}_{category_tag}_{months}"
        cached = self._get_cached(cache_key)
        if cached:
            return cached

        points = []
        now = datetime.utcnow()

        for m in range(months):
            date_end = now - timedelta(days=30 * m)
            date_start = date_end - timedelta(days=30)

            try:
                self._apply_rate_limit()
                resp = self.session.get(
                    f"{self.BASE_URL}/prices",
                    params={
                        'category_tag': category_tag,
                        'location_osm_address_country__code': country.upper(),
                        'currency': 'EUR',
                        'date__gte': date_start.strftime('%Y-%m-%d'),
                        'date__lte': date_end.strftime('%Y-%m-%d'),
                        'price_is_discounted': 'false',
                        'page_size': 50,
                    },
                    timeout=self.TIMEOUT_DEFAULT,
                )
                if resp.status_code != 200:
                    continue

                data = resp.json()
                prices = [
                    item['price'] for item in data.get('items', [])
                    if item.get('price') and 0.01 < item['price'] < 500
                ]
                if prices:
                    points.append({
                        'month': date_end.strftime('%Y-%m'),
                        'avg_price': round(sum(prices) / len(prices), 2),
                        'count': len(prices),
                    })
            except Exception as e:
                self.logger.debug("[OPEN_PRICES] Evol mois %d: %s", m, e)

        if not points:
            return None

        result = {
            'category': category_tag,
            'country': country,
            'points': list(reversed(points)),
            'months': months,
            'timestamp': datetime.utcnow().isoformat(),
        }
        self._set_cache(cache_key, result, ttl=86400)
        return result
