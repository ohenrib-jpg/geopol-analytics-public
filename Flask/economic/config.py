"""
Configuration centrale du module economique GEOPOL Analytics
"""
import os
from typing import Dict

class EconomicConfig:
    """Configuration du module economique"""

    # Durees de cache par source de donnees (en heures)
    CACHE_DURATIONS = {
        'yfinance': 2,        # Donnees boursieres: 2h
        'eurostat': 24,       # Donnees macro UE: 24h
        'fred': 12,           # Donnees Fed US: 12h
        'akshare': 1,         # Donnees asiatiques: 1h (marches plus volatiles)
        'comtrade': 24,       # Balances commerciales: 24h
        'alpha_vantage': 4,   # Alpha Vantage: 4h
        'coingecko': 1,       # CoinGecko crypto: 1h
        'default': 12         # Par defaut: 12h
    }

    # Fallback en cas d'echec API (utiliser cache expire)
    USE_STALE_CACHE_ON_ERROR = True

    # Duree max du cache expire utilisable en fallback (en jours)
    MAX_STALE_CACHE_DAYS = 7

    # Limites de surveillance personnalisee
    MAX_WATCHLIST_INDICES = 8
    MAX_WATCHLIST_ETFS = 10
    MAX_CRYPTO_WATCHLIST = 3

    # Configuration du scheduler
    SCHEDULER_ENABLED = True
    DATA_REFRESH_INTERVAL_MINUTES = 120  # 2 heures
    ALERT_CHECK_INTERVAL_MINUTES = 15    # 15 minutes
    CACHE_CLEANUP_HOUR = 2               # 2h du matin
    CACHE_CLEANUP_AGE_DAYS = 30          # Supprimer donnees > 30 jours

    # Configuration des APIs
    API_KEYS = {
        'fred': os.getenv('FRED_API_KEY', ''),
        'alpha_vantage': os.getenv('ALPHA_VANTAGE_API_KEY', ''),
        'comtrade': os.getenv('COMTRADE_API_KEY', '')
    }

    # Retry logic pour appels API
    API_RETRY_ATTEMPTS = 3
    API_RETRY_BACKOFF = 2  # Backoff exponentiel (secondes)
    API_TIMEOUT = 30       # Timeout requetes (secondes)

    # Indicateurs France par defaut
    DEFAULT_FRANCE_INDICATORS = [
        {
            'name': 'PIB France',
            'source': 'eurostat',
            'dataset_code': 'namq_10_gdp',
            'unit': 'Md EUR'
        },
        {
            'name': 'Inflation France',
            'source': 'eurostat',
            'dataset_code': 'prc_hicp_midx',
            'unit': '%'
        },
        {
            'name': 'Chomage France',
            'source': 'eurostat',
            'dataset_code': 'une_rt_m',
            'unit': '%'
        },
        {
            'name': 'CAC 40',
            'source': 'yfinance',
            'symbol': '^FCHI',
            'unit': 'EUR'
        }
    ]

    # Indicateurs internationaux par defaut
    DEFAULT_INTERNATIONAL_INDICES = [
        {'symbol': '^GSPC', 'name': 'S&P 500', 'region': 'USA'},
        {'symbol': '^DJI', 'name': 'Dow Jones', 'region': 'USA'},
        {'symbol': '^IXIC', 'name': 'NASDAQ', 'region': 'USA'},
        {'symbol': '^FCHI', 'name': 'CAC 40', 'region': 'France'},
        {'symbol': '^GDAXI', 'name': 'DAX', 'region': 'Allemagne'},
        {'symbol': '^FTSE', 'name': 'FTSE 100', 'region': 'UK'},
        {'symbol': '^N225', 'name': 'Nikkei 225', 'region': 'Japon'},
        {'symbol': '000001.SS', 'name': 'Shanghai Composite', 'region': 'Chine'},
        {'symbol': '^HSI', 'name': 'Hang Seng', 'region': 'Hong Kong'}
    ]

    # Indices asiatiques via AkShare (donnees plus precises pour la Chine)
    # Miroir de AKShareConnector.ASIAN_INDICES — à mettre à jour en parallèle
    AKSHARE_ASIAN_INDICES = [
        # SSE — Shanghai
        {'symbol': 'sh000001', 'name': 'Shanghai Composite',  'region': 'Chine',     'exchange': 'SSE'},
        {'symbol': 'sh000005', 'name': 'SSE 100',             'region': 'Chine',     'exchange': 'SSE'},
        {'symbol': 'sh000010', 'name': 'Shanghai Dividend',   'region': 'Chine',     'exchange': 'SSE'},
        {'symbol': 'sh000016', 'name': 'SSE 50',              'region': 'Chine',     'exchange': 'SSE'},
        {'symbol': 'sh000030', 'name': 'Shanghai Tech',       'region': 'Chine',     'exchange': 'SSE'},
        {'symbol': 'sh000040', 'name': 'Shanghai Financial',  'region': 'Chine',     'exchange': 'SSE'},
        {'symbol': 'sh000042', 'name': 'Shanghai Industrial', 'region': 'Chine',     'exchange': 'SSE'},
        {'symbol': 'sh000045', 'name': 'Shanghai Pharma',     'region': 'Chine',     'exchange': 'SSE'},
        # SZSE — Shenzhen
        {'symbol': 'sz399001', 'name': 'Shenzhen Component',  'region': 'Chine',     'exchange': 'SZSE'},
        {'symbol': 'sz399004', 'name': 'SZSE 100',            'region': 'Chine',     'exchange': 'SZSE'},
        {'symbol': 'sz399005', 'name': 'SME Board Index',     'region': 'Chine',     'exchange': 'SZSE'},
        {'symbol': 'sz399006', 'name': 'ChiNext',             'region': 'Chine',     'exchange': 'SZSE'},
        {'symbol': 'sz399007', 'name': 'Shenzhen A-Share',    'region': 'Chine',     'exchange': 'SZSE'},
        {'symbol': 'sz399321', 'name': 'SZSE Small-Mid Cap',  'region': 'Chine',     'exchange': 'SZSE'},
        # CSI — Cross-exchange
        {'symbol': 'sh000300', 'name': 'CSI 300',             'region': 'Chine',     'exchange': 'CSI'},
        {'symbol': 'sh000905', 'name': 'CSI 500',             'region': 'Chine',     'exchange': 'CSI'},
        {'symbol': 'sh000852', 'name': 'CSI 1000',            'region': 'Chine',     'exchange': 'CSI'},
        {'symbol': 'sh000688', 'name': 'CSI STAR Market',     'region': 'Chine',     'exchange': 'CSI'},
        {'symbol': 'sh000941', 'name': 'CSI New Energy',      'region': 'Chine',     'exchange': 'CSI'},
        # HKEX — Hong Kong
        {'symbol': 'hsi',    'name': 'Hang Seng Index',              'region': 'Hong Kong', 'exchange': 'HKEX'},
        {'symbol': 'hktech', 'name': 'Hang Seng Tech',               'region': 'Hong Kong', 'exchange': 'HKEX'},
        {'symbol': 'hkcei',  'name': 'Hang Seng China Enterprises',  'region': 'Hong Kong', 'exchange': 'HKEX'},
    ]

    # ETFs chinois stratégiques — récupérés via get_etf_data() du connecteur AkShare
    AKSHARE_ASIAN_ETFS = [
        {'symbol': '510300', 'name': 'CSI 300 ETF',            'sector': 'broad',             'exchange': 'SSE'},
        {'symbol': '510050', 'name': 'Shanghai 50 ETF',        'sector': 'broad',             'exchange': 'SSE'},
        {'symbol': '159949', 'name': 'ChiNext ETF',            'sector': 'broad',             'exchange': 'SZSE'},
        {'symbol': '515030', 'name': 'STAR 50 ETF',            'sector': 'technology',        'exchange': 'SSE'},
        {'symbol': '515210', 'name': 'Semiconductor ETF',      'sector': 'semiconductors',    'exchange': 'SSE'},
        {'symbol': '515100', 'name': 'New Energy ETF',         'sector': 'energy_transition', 'exchange': 'SSE'},
        {'symbol': '515290', 'name': 'New Energy Vehicle ETF', 'sector': 'energy_transition', 'exchange': 'SSE'},
        {'symbol': '518280', 'name': 'Gold ETF',               'sector': 'commodities',       'exchange': 'SSE'},
        {'symbol': '512820', 'name': 'Banking ETF',            'sector': 'finance',           'exchange': 'SSE'},
        {'symbol': '159661', 'name': 'Medical ETF',            'sector': 'healthcare',        'exchange': 'SZSE'},
    ]

    # Actions A-shares chinoises notables (pour watchlist)
    NOTABLE_CHINA_STOCKS = [
        {'symbol': '600519', 'name': 'Kweichow Moutai', 'sector': 'Consommation'},
        {'symbol': '601318', 'name': 'Ping An Insurance', 'sector': 'Finance'},
        {'symbol': '600036', 'name': 'China Merchants Bank', 'sector': 'Finance'},
        {'symbol': '000858', 'name': 'Wuliangye Yibin', 'sector': 'Consommation'},
        {'symbol': '300750', 'name': 'CATL', 'sector': 'Technologie/Batteries'},
        {'symbol': '002594', 'name': 'BYD', 'sector': 'Automobile/EV'},
    ]

    # ============================================================
    # INDICATEURS INTERNATIONAUX - Configuration complete
    # ============================================================

    # Categories d'indicateurs internationaux
    INTERNATIONAL_CATEGORIES = ['macro', 'forex', 'debt', 'commodities', 'indices', 'safe_haven', 'synthetic', 'japan']

    # Indicateurs internationaux par categorie
    INTERNATIONAL_INDICATORS = {
        # Categorie 1: Stabilite Macro-Financiere
        'macro': [
            {'id': 'fed_rate', 'name': 'Taux Fed', 'source': 'fred', 'series': 'FEDFUNDS', 'unit': '%', 'category': 'macro'},
            {'id': 'us_yield_curve', 'name': 'Courbe des taux US (10Y-2Y)', 'source': 'fred', 'series': 'T10Y2Y', 'unit': '%', 'category': 'macro'},
            {'id': 'us_inflation', 'name': 'Inflation USA (CPI)', 'source': 'fred', 'series': 'CPIAUCSL', 'unit': '%', 'category': 'macro'},
            {'id': 'us_unemployment', 'name': 'Chomage USA', 'source': 'fred', 'series': 'UNRATE', 'unit': '%', 'category': 'macro'},
            {'id': 'us_gdp', 'name': 'PIB USA', 'source': 'fred', 'series': 'GDP', 'unit': 'Md USD', 'category': 'macro'},
            {'id': 'us_industrial', 'name': 'Production Industrielle USA', 'source': 'fred', 'series': 'INDPRO', 'unit': 'indice', 'category': 'macro'},
        ],

        # Categorie 2: Systemes Monetaires (Forex)
        'forex': [
            {'id': 'dxy', 'name': 'Dollar Index (DXY)', 'source': 'yfinance', 'symbol': 'DX-Y.NYB', 'unit': 'indice', 'category': 'forex'},
            {'id': 'eur_usd', 'name': 'EUR/USD', 'source': 'yfinance', 'symbol': 'EURUSD=X', 'unit': '', 'category': 'forex'},
            {'id': 'usd_cny', 'name': 'USD/CNY', 'source': 'yfinance', 'symbol': 'CNY=X', 'unit': '', 'category': 'forex'},
            {'id': 'usd_jpy', 'name': 'USD/JPY', 'source': 'yfinance', 'symbol': 'JPY=X', 'unit': '', 'category': 'forex'},
            {'id': 'gbp_usd', 'name': 'GBP/USD', 'source': 'yfinance', 'symbol': 'GBPUSD=X', 'unit': '', 'category': 'forex'},
            {'id': 'usd_chf', 'name': 'USD/CHF', 'source': 'yfinance', 'symbol': 'CHF=X', 'unit': '', 'category': 'forex'},
            {'id': 'usd_rub', 'name': 'USD/RUB', 'source': 'yfinance', 'symbol': 'RUB=X', 'unit': '', 'category': 'forex'},
            {'id': 'usd_try', 'name': 'USD/TRY', 'source': 'yfinance', 'symbol': 'TRY=X', 'unit': '', 'category': 'forex'},
            {'id': 'usd_brl', 'name': 'USD/BRL', 'source': 'yfinance', 'symbol': 'BRL=X', 'unit': '', 'category': 'forex'},
            {'id': 'usd_zar', 'name': 'USD/ZAR', 'source': 'yfinance', 'symbol': 'ZAR=X', 'unit': '', 'category': 'forex'},
        ],

        # Categorie 3: Dette Souveraine
        'debt': [
            {'id': 'us_10y', 'name': 'Taux US 10 ans', 'source': 'fred', 'series': 'DGS10', 'unit': '%', 'category': 'debt'},
            {'id': 'us_2y', 'name': 'Taux US 2 ans', 'source': 'fred', 'series': 'DGS2', 'unit': '%', 'category': 'debt'},
            {'id': 'de_10y', 'name': 'Bund Allemand 10 ans', 'source': 'fred', 'series': 'IRLTLT01DEM156N', 'unit': '%', 'category': 'debt'},
            {'id': 'vix', 'name': 'VIX (Volatilite)', 'source': 'yfinance', 'symbol': '^VIX', 'unit': 'indice', 'category': 'debt'},
            {'id': 'emb', 'name': 'iShares Emergents Bonds', 'source': 'yfinance', 'symbol': 'EMB', 'unit': 'USD', 'category': 'debt'},
        ],

        # Categorie 4: Matieres Premieres Strategiques
        'commodities': [
            {'id': 'brent', 'name': 'Petrole Brent', 'source': 'yfinance', 'symbol': 'BZ=F', 'unit': 'USD/barrel', 'category': 'commodities'},
            {'id': 'wti', 'name': 'Petrole WTI', 'source': 'yfinance', 'symbol': 'CL=F', 'unit': 'USD/barrel', 'category': 'commodities'},
            {'id': 'gas_us', 'name': 'Gaz Naturel Henry Hub', 'source': 'yfinance', 'symbol': 'NG=F', 'unit': 'USD/MMBtu', 'category': 'commodities'},
            {'id': 'gold', 'name': 'Or', 'source': 'yfinance', 'symbol': 'GC=F', 'unit': 'USD/oz', 'category': 'commodities'},
            {'id': 'silver', 'name': 'Argent', 'source': 'yfinance', 'symbol': 'SI=F', 'unit': 'USD/oz', 'category': 'commodities'},
            {'id': 'copper', 'name': 'Cuivre', 'source': 'yfinance', 'symbol': 'HG=F', 'unit': 'USD/lb', 'category': 'commodities'},
            {'id': 'wheat', 'name': 'Ble', 'source': 'yfinance', 'symbol': 'ZW=F', 'unit': 'USD/bushel', 'category': 'commodities'},
            {'id': 'corn', 'name': 'Mais', 'source': 'yfinance', 'symbol': 'ZC=F', 'unit': 'USD/bushel', 'category': 'commodities'},
            {'id': 'lithium_etf', 'name': 'Lithium ETF', 'source': 'yfinance', 'symbol': 'LIT', 'unit': 'USD', 'category': 'commodities'},
            {'id': 'rare_earth_etf', 'name': 'Terres Rares ETF', 'source': 'yfinance', 'symbol': 'REMX', 'unit': 'USD', 'category': 'commodities'},
        ],

        # Categorie 5: Indices Boursiers Mondiaux
        'indices': [
            {'id': 'sp500', 'name': 'S&P 500', 'source': 'yfinance', 'symbol': '^GSPC', 'unit': 'points', 'category': 'indices'},
            {'id': 'nasdaq', 'name': 'NASDAQ Composite', 'source': 'yfinance', 'symbol': '^IXIC', 'unit': 'points', 'category': 'indices'},
            {'id': 'dow_jones', 'name': 'Dow Jones', 'source': 'yfinance', 'symbol': '^DJI', 'unit': 'points', 'category': 'indices'},
            {'id': 'msci_world', 'name': 'MSCI World ETF', 'source': 'yfinance', 'symbol': 'URTH', 'unit': 'USD', 'category': 'indices'},
            {'id': 'msci_em', 'name': 'MSCI Emerging Markets', 'source': 'yfinance', 'symbol': 'EEM', 'unit': 'USD', 'category': 'indices'},
            {'id': 'nikkei', 'name': 'Nikkei 225', 'source': 'yfinance', 'symbol': '^N225', 'unit': 'points', 'category': 'indices'},
            {'id': 'eurostoxx', 'name': 'Euro Stoxx 50', 'source': 'yfinance', 'symbol': '^STOXX50E', 'unit': 'points', 'category': 'indices'},
            {'id': 'ftse', 'name': 'FTSE 100', 'source': 'yfinance', 'symbol': '^FTSE', 'unit': 'points', 'category': 'indices'},
            {'id': 'dax', 'name': 'DAX', 'source': 'yfinance', 'symbol': '^GDAXI', 'unit': 'points', 'category': 'indices'},
            # Indices asiatiques via AkShare (donnees plus precises)
            {'id': 'shanghai',       'name': 'Shanghai Composite',         'source': 'akshare', 'symbol': 'sh000001', 'unit': 'points', 'category': 'indices'},
            {'id': 'sse50',          'name': 'SSE 50',                     'source': 'akshare', 'symbol': 'sh000016', 'unit': 'points', 'category': 'indices'},
            {'id': 'csi300',         'name': 'CSI 300',                    'source': 'akshare', 'symbol': 'sh000300', 'unit': 'points', 'category': 'indices'},
            {'id': 'csi500',         'name': 'CSI 500',                    'source': 'akshare', 'symbol': 'sh000500', 'unit': 'points', 'category': 'indices'},
            {'id': 'shenzhen',       'name': 'Shenzhen Component',         'source': 'akshare', 'symbol': 'sz399001', 'unit': 'points', 'category': 'indices'},
            {'id': 'chinext',        'name': 'ChiNext',                    'source': 'akshare', 'symbol': 'sz399006', 'unit': 'points', 'category': 'indices'},
            {'id': 'csi_new_energy', 'name': 'CSI New Energy',             'source': 'akshare', 'symbol': 'sh000907', 'unit': 'points', 'category': 'indices'},
            {'id': 'hangseng',       'name': 'Hang Seng Index',            'source': 'akshare', 'symbol': 'hsi',       'unit': 'points', 'category': 'indices'},
            {'id': 'hk_tech',        'name': 'Hang Seng Tech',             'source': 'akshare', 'symbol': 'hktech',    'unit': 'points', 'category': 'indices'},
        ],

        # Categorie 6: Valeurs Refuges
        'safe_haven': [
            {'id': 'gold_safe', 'name': 'Or (Refuge)', 'source': 'yfinance', 'symbol': 'GC=F', 'unit': 'USD/oz', 'category': 'safe_haven'},
            {'id': 'bitcoin', 'name': 'Bitcoin', 'source': 'yfinance', 'symbol': 'BTC-USD', 'unit': 'USD', 'category': 'safe_haven'},
            {'id': 'chf', 'name': 'Franc Suisse (CHF/USD)', 'source': 'yfinance', 'symbol': 'CHF=X', 'unit': '', 'category': 'safe_haven'},
            {'id': 'jpy', 'name': 'Yen Japonais (JPY/USD)', 'source': 'yfinance', 'symbol': 'JPY=X', 'unit': '', 'category': 'safe_haven'},
            {'id': 'treasury_etf', 'name': 'US Treasury ETF', 'source': 'yfinance', 'symbol': 'TLT', 'unit': 'USD', 'category': 'safe_haven'},
        ],

        # Categorie 7B: Japon (BOJ — Bank of Japan)
        'japan': [
            {'id': 'boj_policy_rate', 'name': 'Taux Directeur BOJ', 'source': 'boj', 'series': 'MADR1M', 'db': 'IR01', 'unit': '%', 'category': 'japan'},
            {'id': 'boj_call_rate', 'name': 'Call Rate Overnight', 'source': 'boj', 'series': 'STRDCLUCON', 'db': 'FM01', 'unit': '%', 'category': 'japan'},
            {'id': 'boj_usdjpy', 'name': 'USD/JPY (BOJ)', 'source': 'boj', 'series': 'FXERM06', 'db': 'FM08', 'unit': 'JPY/USD', 'category': 'japan'},
            {'id': 'boj_tankan_mfg', 'name': 'TANKAN Mfg DI', 'source': 'boj', 'series': 'TK99F1000601GCQ01000', 'db': 'CO', 'unit': '%pt', 'category': 'japan'},
            {'id': 'boj_tankan_nonmfg', 'name': 'TANKAN Non-Mfg DI', 'source': 'boj', 'series': 'TK99F2000601GCQ01000', 'db': 'CO', 'unit': '%pt', 'category': 'japan'},
            {'id': 'boj_ppi', 'name': 'PPI Japon (CGPI)', 'source': 'boj', 'series': 'PRCG20_2200000000', 'db': 'PR01', 'unit': 'index', 'category': 'japan'},
            {'id': 'boj_neer', 'name': 'NEER Japon', 'source': 'boj', 'series': 'FX180110001', 'db': 'FM09', 'unit': 'index', 'category': 'japan'},
            {'id': 'boj_reer', 'name': 'REER Japon', 'source': 'boj', 'series': 'FX180110002', 'db': 'FM09', 'unit': 'index', 'category': 'japan'},
            {'id': 'boj_current_account', 'name': 'Compte Courant JP', 'source': 'boj', 'series': 'BPBP6JYNCB', 'db': 'BP01', 'unit': 'JPY 100M', 'category': 'japan'},
            {'id': 'boj_m2', 'name': 'Masse Monetaire M2', 'source': 'boj', 'series': 'MAM1NAM2M2MO', 'db': 'MD02', 'unit': 'JPY 100M', 'category': 'japan'},
        ],

        # Categorie 8: Indicateurs Synthetiques (Stress/Risque)
        'synthetic': [
            {'id': 'vix_stress', 'name': 'VIX (Stress Global)', 'source': 'yfinance', 'symbol': '^VIX', 'unit': 'indice', 'category': 'synthetic'},
            # TED Spread retiré (lot 8, 20/12/2026) : TEDRATE est arrêté depuis le 21/01/2022, sa dernière valeur
            # s'affichait comme courante. Successeur publié par les signaux obligataires (DCPF3M − DTB3, daté).
            {'id': 'yield_curve', 'name': 'Courbe des taux (10Y-2Y)', 'source': 'fred', 'series': 'T10Y2Y', 'unit': '%', 'category': 'synthetic'},
            {'id': 'credit_spread', 'name': 'High Yield Spread', 'source': 'yfinance', 'symbol': 'HYG', 'unit': 'USD', 'category': 'synthetic'},
        ],
    }

    # Indicateurs par defaut pour les widgets internationaux
    DEFAULT_INTERNATIONAL_WIDGETS = ['vix', 'dxy', 'brent', 'gold', 'eur_usd', 'sp500']

    # Indicateurs pour le bandeau d'alerte rapide
    INTERNATIONAL_ALERT_INDICATORS = ['vix', 'dxy', 'brent', 'us_10y', 'gold']

    # Commodites strategiques
    STRATEGIC_COMMODITIES = [
        {'symbol': 'GC=F', 'name': 'Or', 'unit': 'USD/oz'},
        {'symbol': 'SI=F', 'name': 'Argent', 'unit': 'USD/oz'},
        {'symbol': 'PL=F', 'name': 'Platine', 'unit': 'USD/oz'},
        {'symbol': 'HG=F', 'name': 'Cuivre', 'unit': 'USD/lb'},
        {'symbol': 'CL=F', 'name': 'Petrole WTI', 'unit': 'USD/barrel'},
        {'symbol': 'BZ=F', 'name': 'Petrole Brent', 'unit': 'USD/barrel'},
        {'symbol': 'NG=F', 'name': 'Gaz naturel', 'unit': 'USD/MMBtu'}
    ]

    # Top cryptomonnaies disponibles
    TOP_CRYPTOCURRENCIES = [
        {'symbol': 'BTC-USD', 'name': 'Bitcoin'},
        {'symbol': 'ETH-USD', 'name': 'Ethereum'},
        {'symbol': 'BNB-USD', 'name': 'Binance Coin'},
        {'symbol': 'XRP-USD', 'name': 'Ripple'},
        {'symbol': 'ADA-USD', 'name': 'Cardano'},
        {'symbol': 'SOL-USD', 'name': 'Solana'},
        {'symbol': 'DOT-USD', 'name': 'Polkadot'},
        {'symbol': 'DOGE-USD', 'name': 'Dogecoin'},
        {'symbol': 'MATIC-USD', 'name': 'Polygon'},
        {'symbol': 'LTC-USD', 'name': 'Litecoin'}
    ]

    # Configuration export RAG
    RAG_EXPORT_CATEGORIES = [
        'france_indicators',
        'international_indicators',
        'financial_markets',
        'strategic_commodities',
        'cryptocurrencies',
        'watchlist_portfolio',
        'alert_events'
    ]

    RAG_FORMAT_VERSION = '1.0'

    @classmethod
    def get_cache_duration(cls, source: str) -> int:
        """Retourne la duree de cache pour une source donnee"""
        return cls.CACHE_DURATIONS.get(source, cls.CACHE_DURATIONS['default'])

    @classmethod
    def get_api_key(cls, api_name: str) -> str:
        """Retourne la cle API pour un service donne"""
        return cls.API_KEYS.get(api_name, '')

    @classmethod
    def validate_watchlist_limits(cls, watchlist_type: str, current_count: int) -> bool:
        """Verifie si on peut ajouter un element a la watchlist"""
        if watchlist_type == 'index':
            return current_count < cls.MAX_WATCHLIST_INDICES
        elif watchlist_type == 'etf':
            return current_count < cls.MAX_WATCHLIST_ETFS
        return False

    @classmethod
    def validate_crypto_limit(cls, current_count: int) -> bool:
        """Verifie si on peut ajouter une crypto"""
        return current_count < cls.MAX_CRYPTO_WATCHLIST

    # ============================================================
    # CONFIGURATION MONITORING (Nouveau pour la version améliorée)
    # ============================================================

    # Activation du monitoring des performances
    MONITORING_ENABLED = True

    # Seuils d'alertes pour le monitoring
    MONITORING_ALERT_THRESHOLDS = {
        'high_failure_rate': 0.30,  # 30% d'échecs
        'high_fallback_rate': 0.50,  # 50% de fallback (cache)
        'slow_response_time_ms': 500,  # >500ms considéré comme lent
        'critical_response_time_ms': 1000  # >1000ms considéré comme critique
    }

    # Configuration du logging pour le monitoring
    MONITORING_LOG_LEVEL = 'INFO'  # Niveau: DEBUG, INFO, WARNING, ERROR
    MONITORING_LOG_FILE = 'logs/economic_monitoring.log'
    MONITORING_MAX_LOG_SIZE_MB = 10  # Rotation des logs à 10MB
    MONITORING_LOG_BACKUP_COUNT = 5  # Garder 5 fichiers de backup

    # Fréquence de calcul des métriques
    MONITORING_METRICS_INTERVAL_MINUTES = 5  # Calcul toutes les 5 minutes

    # Seuil de santé global
    HEALTH_SCORE_THRESHOLDS = {
        'excellent': 90,
        'good': 70,
        'degraded': 50,
        'critical': 0
    }

    # Configuration des alertes
    ALERT_NOTIFICATIONS_ENABLED = False  # Désactivé par défaut
    ALERT_NOTIFICATION_METHOD = 'log'  # Méthode: log, email, slack, webhook
    ALERT_NOTIFICATION_WEBHOOK_URL = ''  # URL pour les notifications webhook

    # Destinataires pour les alertes (si ALERT_NOTIFICATION_METHOD = 'email')
    ALERT_EMAIL_RECIPIENTS = []  # Liste des emails pour les alertes

    # Configuration Redis pour le cache L3 (optionnel)
    REDIS_ENABLED = False
    REDIS_HOST = 'localhost'
    REDIS_PORT = 6379
    REDIS_DB = 0
    REDIS_PASSWORD = None
    REDIS_DEFAULT_TTL_SECONDS = 3600  # 1 heure
