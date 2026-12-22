"""
Service de commerce international (COMTRADE) branché en production par Flask/init/services.py.

Remplace le bouchon qui répondait « détection non disponible » (audit alertes, 7/10/2026) et le service hérité en
double de Flask/economic/services/ (supprimé, audit du 14/10/2026, A06), qui transformait une panne COMTRADE en
« succès » avec des zéros. Les alertes sont calculées par la tâche quotidienne compute_trade_alerts
(Flask/modules/economic/trade_alerts.py) : la page lit l'instantané, elle ne déclenche jamais d'appels COMTRADE.
"""

import logging
from datetime import datetime, timezone
from typing import Optional

from Flask.modules.economic import trade_alerts

logger = logging.getLogger(__name__)

ISO3_TO_ISO2 = {'FRA': 'FR', 'DEU': 'DE', 'USA': 'US', 'CHN': 'CN', 'JPN': 'JP', 'GBR': 'GB', 'ITA': 'IT',
                'ESP': 'ES', 'BRA': 'BR', 'RUS': 'RU', 'CAN': 'CA', 'AUS': 'AU', 'IND': 'IN', 'KOR': 'KR',
                'MEX': 'MX', 'NLD': 'NL', 'POL': 'PL'}


class TradeService:
    """Données de commerce international (COMTRADE) et alertes commerciales calibrées."""

    PRIORITY_COUNTRIES = trade_alerts.PRIORITY_COUNTRIES
    PRODUCT_CATEGORIES = {
        'rare_earths': {'name': 'Terres rares', 'codes': ['280530']},
        'semiconductors': {'name': 'Semi-conducteurs', 'codes': ['854231']},
        'strategic_metals': {'name': 'Métaux stratégiques', 'codes': ['811292']},
        'lithium': {'name': 'Lithium', 'codes': ['280519']},
        'silicon': {'name': 'Silicium', 'codes': ['280461']},
    }

    def __init__(self, comtrade_connector, redis_client=None):
        self.comtrade_connector = comtrade_connector
        self._rc = redis_client

    @staticmethod
    def _last_complete_year() -> int:
        return datetime.now(timezone.utc).year - 1

    def get_country_trade_balance(self, country_code, year=None):
        """Balance des produits stratégiques d'un pays (couverture publiée ; unavailable si rien n'est mesuré)."""
        if not self.comtrade_connector:
            return {'success': False, 'unavailable': True, 'error': 'COMTRADE connector non disponible'}
        return self.comtrade_connector.get_trade_balance(country_code, 'all', str(year or self._last_complete_year()))

    def get_trade_flows(self, reporter, partner, year=None):
        """Flux bilatéraux (tous produits) entre deux pays."""
        if not self.comtrade_connector:
            return {'success': False, 'unavailable': True, 'error': 'COMTRADE connector non disponible'}
        year = year or self._last_complete_year()
        r_num = self.comtrade_connector.reporter_code(ISO3_TO_ISO2.get(reporter, reporter))
        p_num = self.comtrade_connector.reporter_code(ISO3_TO_ISO2.get(partner, partner))
        if not r_num or not p_num:
            return {'success': False, 'error': f'Pays inconnu de COMTRADE : {reporter if not r_num else partner}',
                    'reporter': reporter, 'partner': partner, 'year': year}

        imports = self.comtrade_connector.get_trade_data(r_num, 'TOTAL', int(year), 'M', p_num)
        exports = self.comtrade_connector.get_trade_data(r_num, 'TOTAL', int(year), 'X', p_num)
        got_m, got_x = self.comtrade_connector._flows_measured(imports, exports)
        if not got_m and not got_x:
            return {'success': False, 'unavailable': True,
                    'error': f'Données non disponibles pour {reporter}→{partner} ({year})',
                    'reporter': reporter, 'partner': partner, 'year': year}
        m = imports.get('imports') if got_m else None
        x = exports.get('exports') if got_x else None
        return {
            'success': True,
            'reporter': reporter,
            'partner': partner,
            'year': year,
            'imports': m,
            'exports': x,
            'balance': round(x - m, 2) if got_m and got_x else None,
            'partial': not (got_m and got_x),
            'unit': 'Millions USD',
            'source': 'UN Comtrade',
            'donnees_reelles': True,
        }

    def get_product_trade(self, product_category, country, year=None):
        """Commerce d'un produit (code HS/CN) pour un pays ou une région agrégée."""
        if not self.comtrade_connector:
            return {'success': False, 'unavailable': True, 'error': 'COMTRADE connector non disponible'}
        return self.comtrade_connector.get_trade_by_cn(product_category, country, year or self._last_complete_year())

    def get_all_countries_trade(self, year=None):
        """Non calculé : dit qu'il ne calcule rien plutôt que de répondre « succès » sans données."""
        if not self.comtrade_connector:
            return {'success': False, 'unavailable': True, 'error': 'COMTRADE connector non disponible'}
        return {'success': True, 'computed': False, 'countries': [],
                'message': 'Vue tous pays non calculée : voir les alertes commerciales et la balance par pays'}

    def _snapshot(self) -> Optional[dict]:
        return trade_alerts.load(self._rc, self.comtrade_connector)

    def get_trade_alerts(self, threshold_percent=5.0, countries=None, detect_advanced=True):
        """Dernier calcul des alertes calibrées (tâche quotidienne). threshold_percent est sans effet : les seuils
        sont calibrés sur l'historique de chaque série (voir trade_alerts)."""
        snap = self._snapshot()
        if not snap:
            return {'success': True, 'computed': False, 'alerts': [],
                    'message': (f"{trade_alerts.NON_DISPONIBLE} : le calcul quotidien (compute_trade_alerts) "
                                f"n'a pas encore produit de résultat")}
        out = {k: v for k, v in snap.items() if k != 'history'}
        if countries:
            wanted = {str(c).upper() for c in countries}
            out['alerts'] = [a for a in snap.get('alerts', []) if a.get('country_code') in wanted]
            out['stats'] = trade_alerts.stats_of(out['alerts'])
        return out

    def get_historical_trade_data(self, country_code, years=10):
        """Séries annuelles du dernier calcul. Une année absente reste absente (None), jamais zéro."""
        snap = self._snapshot()
        series = ((snap or {}).get('history') or {}).get(country_code)
        if not series:
            return {'success': False, 'unavailable': True, 'country_code': country_code,
                    'error': f'Aucune série COMTRADE mesurée pour {country_code} au dernier calcul'}
        all_years = sorted({int(y) for by_flow in series.values() for pts in by_flow.values() for y in pts})
        kept = all_years[-int(years):] if years else all_years
        rows = []
        for y in kept:
            products = {}
            for hs, by_flow in series.items():
                products[hs] = {'name': trade_alerts.STRATEGIC_PRODUCTS.get(hs, hs),
                                'imports': (by_flow.get('M') or {}).get(str(y)),
                                'exports': (by_flow.get('X') or {}).get(str(y))}
            rows.append({'year': y, 'products': products})
        return {
            'success': True,
            'country_code': country_code,
            'country_name': self.PRIORITY_COUNTRIES.get(country_code, {}).get('name', country_code),
            'historical_data': rows,
            'unit': 'USD',
            'computed_at': snap.get('computed_at'),
            'note': 'Valeurs annuelles COMTRADE ; une valeur absente (null) n\'est pas déclarée, ce n\'est pas zéro',
        }
