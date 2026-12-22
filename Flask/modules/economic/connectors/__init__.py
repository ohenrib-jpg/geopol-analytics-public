# Flask/modules/economic/connectors/__init__.py
from .fred import FREDConnector
from .coingecko import CoinGeckoConnector
from .coincap import CoinCapConnector
from .coinmarketcap import CoinMarketCapConnector
from .stockdata import StockDataConnector
from .alpha_vantage import AlphaVantageConnector
from .yfinance import YFinanceConnector
try:
    from .akshare import AKShareConnector
except ImportError:            # bibliothèque akshare absente (environnement de test) : les autres connecteurs restent utilisables
    AKShareConnector = None
from .comtrade import ComtradeConnector
from .open_prices import OpenPricesConnector
from .carburants_gouv import CarburantsGouvConnector
from .fao import FAOFoodIndexConnector
from .boj import BOJConnector

__all__ = [
    'FREDConnector',
    'CoinGeckoConnector',
    'CoinCapConnector',
    'CoinMarketCapConnector',
    'StockDataConnector',
    'AlphaVantageConnector',
    'YFinanceConnector',
    'AKShareConnector',
    'ComtradeConnector',
    'OpenPricesConnector',
    'CarburantsGouvConnector',
    'FAOFoodIndexConnector',
    'BOJConnector',
]
