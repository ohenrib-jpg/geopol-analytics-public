"""
Classifier automatique de tickers.
Determine secteur, couche d'inertie, classe d'actif et pays d'exposition
a partir de yFinance .info et/ou d'heuristiques par pattern de ticker.
"""
import logging
from datetime import datetime
from typing import Optional, Tuple

logger = logging.getLogger(__name__)

# Version de la taxonomie : 2 = secteur 'tech' (Technology n'est plus 'semi',
# Consumer Defensive n'est plus 'agri'). La tache de classification quotidienne
# reclasse une fois les entrees automatiques de version inferieure.
TAXONOMY_VERSION = 2

# ── Mapping secteur yFinance → secteur Investo-Meter ──────────────────────

_YF_SECTOR_MAP = {
    'Technology':        'tech',      # semi-conducteurs : industries ci-dessous
    'Healthcare':        'health',
    'Energy':            'energy',
    'Basic Materials':   'metals',
    'Utilities':         'energy',
    'Consumer Defensive':'consumer',  # agroalimentaire : industries ci-dessous
    'Consumer Cyclical': 'consumer',
    'Industrials':       'industrial',   # affine par industry ci-dessous (defense)
    'Financial Services':'finance',
    'Real Estate':       'real_estate',
    'Communication Services': 'telecom',
}

# Industries specifiques qui overrident le secteur generique
_YF_INDUSTRY_OVERRIDES = {
    # Semi-conducteurs
    'Semiconductors':                    'semi',
    'Semiconductor Equipment & Materials':'semi',
    'Semiconductor Memory':              'semi',
    'Fabless Semiconductors':            'semi',
    'Electronic Components':             'semi',
    # Tech & Logiciel (libelles yFinance anciens et recents)
    'Software—Application':              'tech',
    'Software—Infrastructure':           'tech',
    'Software - Application':            'tech',
    'Software - Infrastructure':         'tech',
    'Information Technology Services':   'tech',
    'Consumer Electronics':              'tech',
    'Computer Hardware':                 'tech',
    'Communication Equipment':           'tech',
    'Scientific & Technical Instruments':'tech',
    'Electronic Gaming & Multimedia':    'telecom',
    # Defense
    'Aerospace & Defense':               'defense',
    'Defense':                           'defense',
    # Agri
    'Farm Products':                     'agri',
    'Agricultural Inputs':               'agri',
    'Packaged Foods':                    'agri',
    'Beverages—Non-Alcoholic':           'agri',
    'Confectioners':                     'agri',
    # Metals
    'Gold':                              'metals',
    'Silver':                            'metals',
    'Copper':                            'metals',
    'Steel':                             'metals',
    'Aluminum':                          'metals',
    'Industrial Metals & Mining':        'metals',
    'Other Industrial Metals & Mining':  'metals',
    'Other Precious Metals & Mining':    'metals',
    # Rare / strategique
    'Specialty Chemicals':               'rare',
    'Specialty Mining & Metals':         'rare',
    # Energie
    'Oil & Gas E&P':                     'energy',
    'Oil & Gas Integrated':              'energy',
    'Oil & Gas Midstream':               'energy',
    'Oil & Gas Refining & Marketing':    'energy',
    'Uranium':                           'energy',
    'Solar':                             'energy',
    'Nuclear':                           'energy',
    # Sante
    'Biotechnology':                     'health',
    'Drug Manufacturers—General':        'health',
    'Drug Manufacturers—Specialty & Generic': 'health',
    'Medical Devices':                   'health',
    'Medical Instruments & Supplies':    'health',
    'Diagnostics & Research':            'health',
    'Health Care Plans':                 'health',
    'Health Care Providers':             'health',
}

# Industries non-matieres : detection DYNAMIQUE par substring (aucune liste
# exhaustive de tickers). Couvre n'importe quel ticker yFinance des secteurs
# finance / immobilier / telecom / consommation / industrie sans enumeration.
_YF_INDUSTRY_KEYWORDS = {
    'finance':     ['bank', 'insurance', 'asset management', 'capital market',
                    'credit', 'mortgage', 'financial', 'investment', 'exchange'],
    'real_estate': ['reit', 'real estate'],
    'telecom':     ['telecom', 'internet content', 'entertainment', 'broadcast',
                    'media', 'advertis', 'publish', 'electronic gaming'],
    'tech':        ['software', 'information technology', 'computer', 'data processing'],
    'consumer':    ['auto', 'restaurant', 'retail', 'apparel', 'leisure',
                    'travel', 'lodging', 'hotel', 'casino', 'gambling',
                    'furnish', 'textile', 'footwear', 'home improvement'],
    'industrial':  ['machinery', 'railroad', 'airline', 'airport', 'shipping',
                    'freight', 'logistics', 'construction', 'engineering',
                    'waste', 'conglomerate', 'staffing', 'rental',
                    'industrial distribution'],
}

# ── Mapping pays (yFinance, GDELT, ACLED) → codes ISO ─────────────────────
# Source unique, partagee avec InvestoMeterService. Les anciennes
# approximations (Royaume-Uni → DE, Japon → US, Inde → CN, Canada → US...)
# dataient d'un referentiel de 10 pays : les 51 pays Investo sont couverts.

COUNTRY_NAME_TO_ISO = {
    'united states': 'US', 'united states of america': 'US', 'usa': 'US',
    'china': 'CN', 'france': 'FR', 'germany': 'DE', 'russia': 'RU',
    'russian federation': 'RU', 'saudi arabia': 'SA', 'brazil': 'BR',
    'australia': 'AU', 'congo': 'CD', 'democratic republic of the congo': 'CD',
    'dr congo': 'CD', 'drc': 'CD', 'congo (kinshasa)': 'CD', 'taiwan': 'TW',
    'taiwan, province of china': 'TW', 'japan': 'JP', 'south korea': 'KR',
    'republic of korea': 'KR', 'korea, south': 'KR', 'korea': 'KR', 'india': 'IN',
    'united kingdom': 'GB', 'uk': 'GB', 'great britain': 'GB', 'england': 'GB',
    'canada': 'CA', 'mexico': 'MX', 'indonesia': 'ID', 'turkey': 'TR',
    'türkiye': 'TR', 'turkiye': 'TR', 'south africa': 'ZA', 'nigeria': 'NG',
    'chile': 'CL', 'peru': 'PE', 'colombia': 'CO', 'argentina': 'AR',
    'israel': 'IL', 'iran': 'IR', 'iran (islamic republic of)': 'IR',
    'switzerland': 'CH', 'netherlands': 'NL', 'sweden': 'SE', 'norway': 'NO',
    'denmark': 'DK', 'spain': 'ES', 'italy': 'IT', 'portugal': 'PT',
    'ireland': 'IE', 'singapore': 'SG', 'hong kong': 'HK', 'hong kong sar': 'HK',
    'new zealand': 'NZ', 'thailand': 'TH', 'vietnam': 'VN', 'viet nam': 'VN',
    'philippines': 'PH', 'malaysia': 'MY', 'poland': 'PL', 'czech republic': 'CZ',
    'hungary': 'HU', 'romania': 'RO', 'ukraine': 'UA', 'egypt': 'EG',
    'morocco': 'MA', 'kenya': 'KE', 'qatar': 'QA', 'kuwait': 'KW', 'bahrain': 'BH',
    'united arab emirates': 'AE', 'uae': 'AE', 'greece': 'GR', 'finland': 'FI',
    'belgium': 'BE', 'austria': 'AT', 'luxembourg': 'LU', 'cayman islands': 'KY',
    'bermuda': 'BM',
}

# Pays hors referentiel Investo (pas de ligne heatmap) : proxy regional
# explicite, pour qu'un actif n'y perde pas tout score geopolitique.
_REGIONAL_PROXY = {
    # Perou et Ukraine : suivis par l'Investo-Meter depuis le 10 octobre 2026, plus de proxy
    'TR': 'GR', 'CZ': 'PL', 'HU': 'PL', 'RO': 'PL',
    'EG': 'SA', 'MA': 'ES', 'KE': 'ZA', 'BH': 'SA',
}


def country_code(name):
    """Code ISO-2 d'un nom de pays (insensible a la casse), None si inconnu."""
    if not name:
        return None
    return COUNTRY_NAME_TO_ISO.get(str(name).strip().lower())


# ── Futures : mapping ticker → secteur ────────────────────────────────────

_FUTURES_SECTOR = {
    'GC=F': 'metals', 'SI=F': 'metals', 'HG=F': 'metals', 'PL=F': 'metals',
    'PA=F': 'metals',
    'CL=F': 'energy', 'BZ=F': 'energy', 'NG=F': 'energy', 'RB=F': 'energy',
    'HO=F': 'energy',
    'ZW=F': 'agri', 'ZC=F': 'agri', 'ZS=F': 'agri', 'KC=F': 'agri',
    'CC=F': 'agri', 'SB=F': 'agri', 'CT=F': 'agri', 'OJ=F': 'agri',
    'LE=F': 'agri', 'HE=F': 'agri', 'GF=F': 'agri',
    # Indices actions, taux, devises : marches financiers
    'ES=F': 'finance', 'NQ=F': 'finance', 'YM=F': 'finance', 'RTY=F': 'finance',
    'ZN=F': 'finance', 'ZB=F': 'finance', 'ZF=F': 'finance', 'ZT=F': 'finance',
    '6E=F': 'finance', '6J=F': 'finance', '6B=F': 'finance', '6S=F': 'finance',
    'DX=F': 'finance',
    'LBS=F': 'industrial',
}

_FUTURES_ENERGY = {'CL=F', 'BZ=F', 'NG=F', 'RB=F', 'HO=F'}


# ── ETFs connus : mapping ticker → secteur ────────────────────────────────

_ETF_SECTOR = {
    'URA': 'energy', 'SOXX': 'semi', 'SMH': 'semi', 'XLV': 'health',
    'IBB': 'health', 'XBI': 'health', 'ITA': 'defense', 'PPA': 'defense',
    'DFEN': 'defense', 'LIT': 'rare', 'REMX': 'rare', 'BATT': 'rare',
    'XLE': 'energy', 'VDE': 'energy', 'USO': 'energy', 'UNG': 'energy',
    'GLD': 'metals', 'SLV': 'metals', 'COPX': 'metals', 'CPER': 'metals',
    'GDX': 'metals', 'GDXJ': 'metals', 'SIL': 'metals',
    'DBA': 'agri', 'MOO': 'agri', 'WEAT': 'agri', 'CORN': 'agri',
    'SOYB': 'agri',
    # Fonds sectoriels des secteurs non-matieres (auparavant classes 'other'
    # et re-verifies chaque semaine sans fin)
    'XLK': 'tech', 'VGT': 'tech', 'IGV': 'tech', 'CIBR': 'tech',
    'XLF': 'finance', 'KRE': 'finance', 'KBE': 'finance', 'VFH': 'finance',
    'VNQ': 'real_estate', 'IYR': 'real_estate', 'XLRE': 'real_estate',
    'XLC': 'telecom', 'VOX': 'telecom',
    'XLP': 'consumer', 'XLY': 'consumer', 'VDC': 'consumer', 'VCR': 'consumer',
    'XLI': 'industrial', 'VIS': 'industrial',
    'XLB': 'metals', 'XLU': 'energy',
}

_ETF_STRATEGIC = {'URA', 'LIT', 'REMX', 'BATT'}


def classify_ticker(ticker: str, yf_info: dict = None) -> dict:
    """
    Classifie un ticker pour le registre dynamique.

    Args:
        ticker: symbole yFinance (ex: 'AAPL', 'BTC-USD', 'ZW=F')
        yf_info: dict yFinance Ticker.info (optionnel, evite un appel API)

    Returns:
        dict avec sector, asset_class, inertia_layer, country_expo, expo_status, ccy,
        classification_source, classified_at
    """
    ticker = ticker.upper().strip()
    info = yf_info or {}

    asset_class = _detect_asset_class(ticker, info)
    sector = _detect_sector(ticker, info, asset_class)
    layer = _detect_inertia_layer(ticker, asset_class, sector)
    country_expo = _detect_country_expo(ticker, info, asset_class)
    ccy = info.get('currency', 'USD') or 'USD'
    source = 'yfinance_auto' if info.get('quoteType') else 'heuristic'

    result = {
        'sector': sector,
        'asset_class': asset_class,
        'inertia_layer': layer,
        'country_expo': country_expo,
        'expo_status': exposure_status(asset_class, country_expo),
        'ccy': ccy,
        'classification_source': source,
        'classified_at': datetime.utcnow().isoformat(),
        'taxonomy_v': TAXONOMY_VERSION,
    }

    logger.info("[CLASSIFIER] %s → sector=%s, class=%s, layer=%s, expo=%s (%s)",
                ticker, sector, asset_class, layer, country_expo, source)
    return result


def _detect_asset_class(ticker: str, info: dict) -> str:
    """Determine la classe d'actif."""
    quote_type = (info.get('quoteType') or '').upper()

    if quote_type == 'CRYPTOCURRENCY' or ticker.endswith('-USD') and _is_crypto_pattern(ticker):
        return 'crypto'
    if quote_type == 'FUTURE' or ticker.endswith('=F'):
        return 'commodity_future'
    if quote_type == 'CURRENCY' or ticker.endswith('=X'):
        return 'forex'
    if quote_type == 'INDEX' or ticker.startswith('^'):
        return 'equity_index'
    if quote_type == 'ETF':
        if ticker in _ETF_STRATEGIC:
            return 'etf_strategic'
        return 'etf'
    if quote_type == 'MUTUALFUND':
        return 'etf'
    if quote_type in ('EQUITY', ''):
        # Heuristiques supplementaires
        if ticker.endswith('-USD') and _is_crypto_pattern(ticker):
            return 'crypto'
        if ticker.endswith('=F'):
            return 'commodity_future'
        if ticker.endswith('=X'):
            return 'forex'
        if ticker.startswith('^'):
            return 'equity_index'
        if ticker in _ETF_SECTOR:
            return 'etf_strategic' if ticker in _ETF_STRATEGIC else 'etf'
        return 'stock'

    return 'stock'


def _detect_sector(ticker: str, info: dict, asset_class: str) -> str:
    """Determine le secteur Investo-Meter."""
    # 1. Futures : mapping direct ; inconnu = 'other' (et non energie par defaut :
    #    ES=F, ZN=F, 6E=F etaient classes energie et jamais re-verifies)
    if asset_class == 'commodity_future':
        return _FUTURES_SECTOR.get(ticker, 'other')

    # 2. ETFs connus
    if asset_class in ('etf', 'etf_strategic') and ticker in _ETF_SECTOR:
        return _ETF_SECTOR[ticker]

    # 3. Crypto → secteur crypto
    if asset_class == 'crypto':
        return 'crypto'

    # 4. Forex → pas de secteur specifique
    if asset_class == 'forex':
        return 'other'

    # 5. yFinance industry override (plus precis que sector)
    industry = info.get('industry', '')
    if industry in _YF_INDUSTRY_OVERRIDES:
        return _YF_INDUSTRY_OVERRIDES[industry]

    # 5b. Industries non-matieres : detection dynamique par substring
    if industry:
        industry_l = industry.lower()
        for sector, keywords in _YF_INDUSTRY_KEYWORDS.items():
            for kw in keywords:
                if kw in industry_l:
                    return sector

    # 6. yFinance sector generique
    yf_sector = info.get('sector', '')
    if yf_sector in _YF_SECTOR_MAP:
        return _YF_SECTOR_MAP[yf_sector]

    # 7. Indices → pas de secteur specifique
    if asset_class == 'equity_index':
        return 'other'

    return 'other'


def _detect_inertia_layer(ticker: str, asset_class: str, sector: str) -> str:
    """Determine la couche d'inertie."""
    if asset_class == 'crypto':
        return 'fast'
    if asset_class == 'forex':
        return 'fast'
    if asset_class == 'commodity_future':
        if ticker in _FUTURES_ENERGY:
            return 'fast'
        return 'slow'
    if asset_class == 'etf_strategic':
        return 'slow'
    if asset_class in ('equity_index', 'stock', 'etf'):
        return 'medium'
    return 'medium'


def _detect_country_expo(ticker: str, info: dict, asset_class: str) -> list:
    """Determine les pays d'exposition.

    Consulte GEO_EXPOSURE_ZONES (tradebot/config) pour les actifs connus
    avant de tomber sur les fallbacks statiques.
    """
    if asset_class == 'crypto':
        return []

    if asset_class == 'forex':
        return []

    # ── Lookup dans GEO_EXPOSURE_ZONES (source de verite pour 40+ actifs) ──
    try:
        from Flask.modules.tradebot.config import GEO_EXPOSURE_ZONES, _TICKER_TO_ASSET_ID
        asset_id = _TICKER_TO_ASSET_ID.get(ticker)
        if asset_id and asset_id in GEO_EXPOSURE_ZONES:
            zones = GEO_EXPOSURE_ZONES[asset_id]
            if zones:
                return zones
    except Exception:
        pass

    code = country_code(info.get('country'))
    if code:
        try:
            from Flask.modules.investo_meter.service import COUNTRIES
            known = {c['code'] for c in COUNTRIES}
        except Exception:
            known = set(COUNTRY_NAME_TO_ISO.values())
        if code in known:
            return [code]
        if code in _REGIONAL_PROXY:
            return [_REGIONAL_PROXY[code]]

    # Pays inconnu (audit du 14 octobre 2026, F-2) : aucune exposition plutot que ['US'] par defaut. Une cotation
    # americaine ne dit pas ou l'entreprise produit ni ou le fonds investit (EWZ : Bresil) ; l'exposition inconnue est
    # signalee (exposure_status) et comptee (ticker_registry.exposure_coverage), jamais inventee. Un contrat a terme
    # sans zone connue est un marche mondial, pas un marche americain.
    return []


# Classes dont l'exposition pays est attendue : sans pays connu, elle est « inconnue » (et non mondiale)
EXPOSED_CLASSES = ('stock', 'etf', 'etf_strategic', 'equity_index')


def legacy_us_default(meta: dict) -> bool:
    """Entree classee automatiquement avant F-2 avec l'exposition ['US'] : peut-etre le defaut d'alors, a verifier."""
    expo = meta.get('country_expo')
    return (not meta.get('expo_status') and meta.get('classification_source') != 'manual'
            and (expo == '["US"]' or expo == ['US']))


def legacy_unverified_exposure(meta: dict) -> bool:
    """Exposition classée automatiquement avant F-2 (sans état enregistré), quel que soit son pays : elle n'a jamais
    été vérifiée (audit, addendum 63). Relevé du 01/11/2026 : BP, Shell, Equinor, Rio Tinto, Glencore, ASML et Linde
    portaient ['DE'], écrit le 28/09/2026 par une voie que le code versionné ne contient pas ; seul l'ancien défaut ['US']
    était revérifié."""
    expo = meta.get('country_expo')
    return (not meta.get('expo_status') and meta.get('classification_source') != 'manual'
            and expo not in (None, '', '[]', []))


def exposure_from_profile(ticker: str, asset_class: str, fundamentals) -> Optional[Tuple[list, str]]:
    """(exposition, etat) d'une entree a partir du profil yFinance en cache (pays declare), sans appel reseau ;
    None si l'exposition d'une action ou d'un ETF ne peut pas etre tranchee sans profil."""
    fund = fundamentals if isinstance(fundamentals, dict) else {}
    if asset_class in EXPOSED_CLASSES and not fund.get('quote_type'):
        return None
    expo = _detect_country_expo(ticker, {'country': fund.get('country')}, asset_class)
    return expo, exposure_status(asset_class, expo)


def exposure_status(asset_class: str, country_expo: list) -> str:
    """'known' (pays d'exposition connus), 'global' (crypto, devises, matieres premieres : marche mondial par nature)
    ou 'unknown' (action, ETF ou indice dont le pays n'est pas connu)."""
    if country_expo:
        return 'known'
    return 'unknown' if asset_class in EXPOSED_CLASSES else 'global'


def _is_crypto_pattern(ticker: str) -> bool:
    """Detecte si un ticker est probablement crypto (ex: BTC-USD, ETH-USD)."""
    crypto_bases = {
        'BTC', 'ETH', 'SOL', 'ADA', 'XRP', 'DOT', 'AVAX', 'MATIC',
        'LINK', 'UNI', 'ATOM', 'NEAR', 'APT', 'ARB', 'OP', 'DOGE',
        'SHIB', 'LTC', 'BCH', 'FIL', 'ICP', 'HBAR', 'VET', 'ALGO',
        'AAVE', 'MKR', 'CRV', 'SNX', 'COMP', 'SUSHI', 'YFI',
        'BNB', 'TRX', 'TON', 'SUI', 'SEI', 'PEPE', 'WIF', 'BONK',
    }
    if '-USD' in ticker:
        base = ticker.split('-')[0]
        return base in crypto_bases
    return False
