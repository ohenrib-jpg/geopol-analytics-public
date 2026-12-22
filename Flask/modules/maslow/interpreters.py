"""
Flask/modules/maslow/interpreters.py
Normalisation des sources brutes → scores 0-100 (100 = meilleur pour la population).
"""

import logging
from .config import NORMALIZATIONS, SOVEREIGN_RATINGS

logger = logging.getLogger(__name__)


def normalize_source(source_key: str, raw_value, country: str = 'FR') -> float:
    """
    Normalise une valeur brute en score 0-100.
    100 = conditions optimales pour la population.
    0 = conditions critiques.
    """
    # Cas special : rating souverain (valeur statique, pas de Redis)
    if source_key == 'sovereign_rating':
        return float(SOVEREIGN_RATINGS.get(country, 50))

    if raw_value is None:
        return None

    try:
        value = float(raw_value)
    except (ValueError, TypeError):
        return None

    norm = NORMALIZATIONS.get(source_key)
    if not norm:
        logger.warning("[MASLOW] Pas de normalisation pour %s", source_key)
        return None

    min_val, max_val, inverted = norm

    # Clamp
    clamped = max(min_val, min(max_val, value))

    # Normalise 0-1
    if max_val == min_val:
        ratio = 0.5
    else:
        ratio = (clamped - min_val) / (max_val - min_val)

    # Inverse si necessaire (valeur basse = bon)
    if inverted:
        ratio = 1.0 - ratio

    return round(ratio * 100, 1)


def extract_icr_index(redis_data: dict) -> float:
    """Extrait l'indice ICR depuis economic:icr:FR:signals."""
    if not redis_data or not isinstance(redis_data, dict):
        return None
    # Plusieurs formats possibles
    icr = redis_data.get('icr_index') or redis_data.get('index') or redis_data.get('global_icr')
    if icr is None:
        # Chercher dans les profils
        profiles = redis_data.get('profiles', {})
        if 'global' in profiles:
            icr = profiles['global'].get('index')
    return icr


def extract_food_index(redis_data: dict) -> float:
    """
    Extrait un indice alimentaire composite depuis les prix materiaux.
    Moyenne wheat + corn + soybean (normalise sur base FAO ~100 = 2014-2016).
    """
    if not redis_data or not isinstance(redis_data, dict):
        return None

    # Structure reelle: {success, data: {success, commodities: {ZW=F: {current_price}, ...}}}
    inner = redis_data.get('data', redis_data)
    materials = inner.get('commodities', inner) if isinstance(inner, dict) else inner
    food_keys = ['ZW=F', 'ZC=F', 'ZS=F']  # wheat, corn, soybean futures
    prices = []
    for key in food_keys:
        item = materials.get(key, {})
        if isinstance(item, dict):
            p = item.get('current_price') or item.get('price') or item.get('last')
            if p:
                prices.append(float(p))

    if not prices:
        return None

    # Normalise sur base ~FAO : wheat ~600, corn ~450, soybean ~1300 → avg ~780 = base 100
    avg_price = sum(prices) / len(prices)
    fao_base = 780.0
    return (avg_price / fao_base) * 100.0


def extract_fuel_price(redis_data: dict) -> float:
    """Extrait le prix carburant depuis ICR energy component (base 100 → EUR/L)."""
    if not redis_data or not isinstance(redis_data, dict):
        return None
    # ICR signals: components.energy.index (base 100, FR base_price 1.50 EUR/L)
    components = redis_data.get('components', {})
    energy = components.get('energy', {})
    if isinstance(energy, dict):
        idx = energy.get('index')
        if idx is not None:
            return round(float(idx) / 100.0 * 1.50, 3)
    return None


def extract_unemployment(redis_data: dict, country: str = 'FR') -> float:
    """Extrait le taux de chomage depuis IMF WEO snapshot."""
    if not redis_data or not isinstance(redis_data, dict):
        return None
    data = redis_data.get('data', redis_data)
    country_data = data.get(country, {})
    if isinstance(country_data, dict):
        val = country_data.get('unemployment') or country_data.get('unemployment_rate')
        if isinstance(val, dict):
            val = val.get('value')
        return val
    return None


def extract_bis_country(redis_data: dict, country: str = 'FR') -> float:
    """Extrait une valeur BIS pour un pays."""
    if not redis_data or not isinstance(redis_data, dict):
        return None
    data = redis_data.get('data', redis_data)
    if isinstance(data, dict):
        country_val = data.get(country) or data.get(country.lower())
        if isinstance(country_val, dict):
            # BIS format: {indicator, latest_value, ...} ou {value, date, ...}
            return country_val.get('latest_value') or country_val.get('value') or country_val.get('latest')
        if isinstance(country_val, (int, float)):
            return float(country_val)
    return None


def extract_gini(redis_data: dict, country: str = 'FR') -> float:
    """Extrait Gini depuis Eurostat ou WEO."""
    if not redis_data or not isinstance(redis_data, dict):
        return None
    # Eurostat gini stocke dans BIS property prices comme _gini_fr (placeholder)
    # En Phase 1, on utilise une valeur par defaut connue si pas en cache
    data = redis_data.get('data', redis_data)
    if isinstance(data, dict):
        gini = data.get(f'{country}_gini') or data.get('gini')
        if gini:
            return float(gini)
    # Valeur France connue (INSEE 2023)
    if country == 'FR':
        return 29.3
    return None


def extract_debt_gdp(redis_data: dict, country: str = 'FR') -> float:
    """Extrait dette/PIB depuis IMF WEO."""
    if not redis_data or not isinstance(redis_data, dict):
        return None
    data = redis_data.get('data', redis_data)
    country_data = data.get(country, {})
    if isinstance(country_data, dict):
        val = country_data.get('debt_gdp') or country_data.get('gross_debt')
        if isinstance(val, dict):
            val = val.get('value')
        return val
    return None


def extract_weo_field(redis_data: dict, country: str, field: str) -> float:
    """Extrait un champ WEO generique (inflation, gdp_growth, current_account)."""
    if not redis_data or not isinstance(redis_data, dict):
        return None
    data = redis_data.get('data', redis_data)
    country_data = data.get(country, {})
    if isinstance(country_data, dict):
        val = country_data.get(field)
        if isinstance(val, dict):
            val = val.get('value')
        if val is not None:
            return float(val)
    return None


def extract_social_sentiment_fr(redis_data: dict) -> float:
    """Extrait le sentiment moyen des posts en francais."""
    if not redis_data or not isinstance(redis_data, dict):
        return None
    # osome:stats format
    sentiment = redis_data.get('avg_sentiment') or redis_data.get('sentiment_mean')
    if sentiment is not None:
        return float(sentiment)
    # Essayer par langue
    by_lang = redis_data.get('by_language', {})
    fr = by_lang.get('fr', {})
    if fr:
        return fr.get('avg_sentiment') or fr.get('mean')
    return None


def extract_gdelt_tone_fr(redis_data: dict) -> float:
    """Ton GDELT des événements de la France avec les autres pays-clés (`by_country.FR`, fichiers ouverts du module Relations).
    Pas de repli sur le ton global : un pays sans ton mesuré est absent."""
    return _extract_gdelt_tone(redis_data, 'FR')


def extract_cac40_trend(redis_data: dict) -> float:
    """Extrait la variation du CAC40."""
    if not redis_data or not isinstance(redis_data, dict):
        return None
    # Structure reelle: {success, data: {success, indices: {^FCHI: {current_price, change_percent}}}}
    inner = redis_data.get('data', redis_data)
    indices = inner.get('indices', inner) if isinstance(inner, dict) else inner
    cac = indices.get('^FCHI', {})
    if isinstance(cac, dict):
        # change_percent = variation quotidienne (seule dispo via yfinance cache)
        change = cac.get('change_percent') or cac.get('change_52w') or cac.get('ytd_change')
        if change is not None:
            return float(change)
    return None


def extract_trade_balance(redis_data: dict, country: str = 'FR') -> float:
    """Extrait la balance courante (% PIB) depuis IMF WEO."""
    if not redis_data or not isinstance(redis_data, dict):
        return None
    data = redis_data.get('data', redis_data)
    country_data = data.get(country, {})
    if isinstance(country_data, dict):
        val = country_data.get('current_account') or country_data.get('trade_balance')
        # Le WEO peut stocker {value: ..., date: ...}
        if isinstance(val, dict):
            val = val.get('value')
        return val
    return None


def _extract_fred_series(redis_data: dict, series_id: str) -> float:
    """Extrait latest_value d'une série FRED depuis un cache de groupe."""
    if not redis_data or not isinstance(redis_data, dict):
        return None
    # Essayer data, snapshot, puis top-level
    for container_key in ('data', 'snapshot'):
        container = redis_data.get(container_key)
        if isinstance(container, dict):
            series = container.get(series_id, {})
            if isinstance(series, dict):
                val = series.get('latest_value')
                if val is not None:
                    return float(val)
    # Chercher dans snapshot.indicators (format get_economic_snapshot)
    indicators = redis_data.get('snapshot', {}).get('indicators', {}) if 'snapshot' in redis_data else {}
    if series_id in indicators:
        val = indicators[series_id].get('value') or indicators[series_id].get('latest_value')
        if val is not None:
            return float(val)
    # Accès direct top-level
    series = redis_data.get(series_id, {})
    if isinstance(series, dict):
        val = series.get('latest_value')
        if val is not None:
            return float(val)
    return None


def _extract_fred_series_from_group(redis_data: dict, series_id: str) -> float:
    """Extrait une série FRED depuis un cache labor_debt (structure {labor: {...}, debt: {...}})."""
    if not redis_data or not isinstance(redis_data, dict):
        return None
    data = redis_data.get('data', redis_data)
    if not isinstance(data, dict):
        return None
    # Chercher dans les sous-groupes (labor, debt)
    for group_name in ('labor', 'debt', 'trade'):
        group = data.get(group_name, {})
        if isinstance(group, dict) and series_id in group:
            val = group[series_id].get('latest_value')
            if val is not None:
                return float(val)
    # Accès direct
    series = data.get(series_id, {})
    if isinstance(series, dict):
        val = series.get('latest_value')
        if val is not None:
            return float(val)
    return None


def _extract_fred_series_scaled(redis_data: dict, series_id: str, scale: float) -> float:
    """Extrait une série FRED et applique un facteur d'échelle."""
    val = _extract_fred_series(redis_data, series_id)
    if val is not None:
        return val * scale
    return None


def _extract_trade_balance_fred(redis_data: dict) -> float:
    """Extrait la balance commerciale US (Mds $) depuis flux:macro:fred:trade."""
    if not redis_data or not isinstance(redis_data, dict):
        return None
    data = redis_data.get('data', redis_data)
    if not isinstance(data, dict):
        return None
    balance = data.get('balance')
    if balance is not None:
        return float(balance) / 1000.0  # Millions → Milliards $
    return None


def _extract_gdelt_tone(redis_data: dict, country: str) -> float:
    """Ton GDELT d'un pays (`by_country[pays].avg_tone`). Jamais le ton global à sa place : c'est la valeur d'une autre série, et
    un 0.0 mesuré reste 0.0."""
    if not redis_data or not isinstance(redis_data, dict):
        return None
    c_data = (redis_data.get('by_country') or {}).get(country)
    if isinstance(c_data, dict) and isinstance(c_data.get('avg_tone'), (int, float)) and not isinstance(c_data.get('avg_tone'), bool):
        return float(c_data['avg_tone'])
    return None


def _extract_index_trend(redis_data: dict, ticker: str) -> float:
    """Extrait la variation d'un indice boursier (S&P 500, etc.)."""
    if not redis_data or not isinstance(redis_data, dict):
        return None
    inner = redis_data.get('data', redis_data)
    indices = inner.get('indices', inner) if isinstance(inner, dict) else inner
    idx = indices.get(ticker, {})
    if isinstance(idx, dict):
        change = idx.get('change_percent') or idx.get('change_52w') or idx.get('ytd_change')
        if change is not None:
            return float(change)
    return None


# ── Extracteurs BOJ (Japan) ───────────────────────────────────────────────

def _extract_boj_snapshot_field(redis_data: dict, field: str) -> float:
    """Extrait un champ depuis economic:boj:snapshot."""
    if not redis_data or not isinstance(redis_data, dict):
        return None
    # Structure: {policy_rate, usdjpy, call_rate, neer, reer, ppi_yoy, tankan_mfg_di, ...}
    val = redis_data.get(field)
    if val is not None:
        return float(val)
    # Essayer dans 'data' ou 'snapshot'
    for key in ('data', 'snapshot'):
        inner = redis_data.get(key, {})
        if isinstance(inner, dict):
            val = inner.get(field)
            if val is not None:
                return float(val)
    return None


def _extract_boj_tankan_field(redis_data: dict, field: str) -> float:
    """Extrait un champ depuis economic:boj:tankan (dernier trimestre)."""
    if not redis_data or not isinstance(redis_data, dict):
        return None
    # Essayer top-level d'abord
    val = redis_data.get(field)
    if val is not None:
        return float(val)
    # Structure: {quarters: [{date, mfg_di, non_mfg_di, ...}]} ou {latest: {mfg_di, ...}}
    latest = redis_data.get('latest', {})
    if isinstance(latest, dict):
        val = latest.get(field)
        if val is not None:
            return float(val)
    quarters = redis_data.get('quarters', [])
    if quarters and isinstance(quarters, list) and isinstance(quarters[0], dict):
        val = quarters[0].get(field)
        if val is not None:
            return float(val)
    return None


def _extract_boj_bop_field(redis_data: dict, field: str) -> float:
    """Extrait un champ depuis economic:boj:bop (dernier mois)."""
    if not redis_data or not isinstance(redis_data, dict):
        return None
    val = redis_data.get(field)
    if val is not None:
        return float(val)
    latest = redis_data.get('latest', {})
    if isinstance(latest, dict):
        val = latest.get(field)
        if val is not None:
            return float(val)
    months = redis_data.get('months', [])
    if months and isinstance(months, list) and isinstance(months[0], dict):
        val = months[0].get(field)
        if val is not None:
            return float(val)
    return None


def _extract_boj_money_stock_field(redis_data: dict, field: str) -> float:
    """Extrait un champ depuis economic:boj:money_stock (dernier mois)."""
    if not redis_data or not isinstance(redis_data, dict):
        return None
    val = redis_data.get(field)
    if val is not None:
        return float(val)
    latest = redis_data.get('latest', {})
    if isinstance(latest, dict):
        val = latest.get(field)
        if val is not None:
            return float(val)
    months = redis_data.get('months', [])
    if months and isinstance(months, list) and isinstance(months[0], dict):
        val = months[0].get(field)
        if val is not None:
            return float(val)
    return None


def _extract_boj_ppi_yoy(redis_data: dict) -> float:
    """Extrait PPI YoY change depuis economic:boj:ppi."""
    if not redis_data or not isinstance(redis_data, dict):
        return None
    # Essayer yoy_change, ppi_yoy, latest
    for key in ('yoy_change', 'ppi_yoy', 'yoy'):
        val = redis_data.get(key)
        if val is not None:
            return float(val)
    latest = redis_data.get('latest', {})
    if isinstance(latest, dict):
        for key in ('yoy_change', 'ppi_yoy', 'yoy'):
            val = latest.get(key)
            if val is not None:
                return float(val)
    months = redis_data.get('months', [])
    if months and isinstance(months, list) and isinstance(months[0], dict):
        for key in ('yoy_change', 'ppi_yoy', 'yoy'):
            val = months[0].get(key)
            if val is not None:
                return float(val)
    return None


# ── Dispatch extracteur par source ─────────────────────────────────────────

EXTRACTORS = {
    'icr_fr': extract_icr_index,
    'fao_food_index': extract_food_index,
    'fuel_index': extract_fuel_price,
    'eurostat_unemployment': lambda d, c='FR': extract_unemployment(d, c),
    'bis_property_prices': lambda d, c='FR': extract_bis_country(d, c),
    'bis_credit_total': lambda d, c='FR': extract_bis_country(d, c),
    'eurostat_gini': lambda d, c='FR': extract_gini(d, c),
    'imf_debt_gdp': lambda d, c='FR': extract_debt_gdp(d, c),
    'bis_credit_gap': lambda d, c='FR': extract_bis_country(d, c),
    'social_sentiment_fr': extract_social_sentiment_fr,
    'gdelt_tone_fr': extract_gdelt_tone_fr,
    'rss_cohesion_score': lambda d, c='FR': d.get('cohesion_score') if d else None,
    'sovereign_rating': lambda d, c='FR': None,  # Handled directly in normalize
    'cac40_trend': extract_cac40_trend,
    'eurostat_trade_balance': lambda d, c='FR': extract_trade_balance(d, c),
    # ── US sources ──
    'icr_us': extract_icr_index,
    'fred_unemployment': lambda d, c='US': _extract_fred_series(d, 'UNRATE'),
    'fred_umcsent': lambda d, c='US': _extract_fred_series(d, 'UMCSENT'),
    'fred_case_shiller': lambda d, c='US': _extract_fred_series(d, 'CSUSHPINSA'),
    'bis_credit_us': lambda d, c='US': extract_bis_country(d, 'US'),
    'fred_debt_gdp': lambda d, c='US': _extract_fred_series_from_group(d, 'GFDEGDQ188S'),
    'gdelt_tone_us': lambda d, c='US': _extract_gdelt_tone(d, 'US'),
    'social_sentiment_us': lambda d, c='US': d.get('avg_sentiment') if d else None,
    'bis_credit_gap_us': lambda d, c='US': extract_bis_country(d, 'US'),
    'fred_revolving': lambda d, c='US': _extract_fred_series_scaled(d, 'REVOLSL', 0.001),  # Millions → Milliards
    'sp500_trend': lambda d, c='US': _extract_index_trend(d, '^GSPC'),
    'fred_trade_balance': lambda d, c='US': _extract_trade_balance_fred(d),
    # Phase 2B — connecteurs DARES / INSEE / DVF
    'dares_chomage_abc': lambda d, c='FR': d.get('value') if d else None,
    'dvf_affordability': lambda d, c='FR': d.get('affordability_score') if d else None,
    'insee_nuptialite': lambda d, c='FR': d.get('marriages_rate') if d else None,
    'insee_natalite': lambda d, c='FR': d.get('births_rate') if d else None,
    # ── JP sources (BOJ) ──
    'boj_tankan_mfg': lambda d, c='JP': _extract_boj_tankan_field(d, 'mfg_di'),
    'boj_tankan_nonmfg': lambda d, c='JP': _extract_boj_tankan_field(d, 'non_mfg_di'),
    'boj_ppi': lambda d, c='JP': _extract_boj_ppi_yoy(d),
    'boj_policy_rate': lambda d, c='JP': _extract_boj_snapshot_field(d, 'policy_rate'),
    'boj_neer': lambda d, c='JP': _extract_boj_snapshot_field(d, 'neer'),
    'boj_reer': lambda d, c='JP': _extract_boj_snapshot_field(d, 'reer'),
    'boj_current_account': lambda d, c='JP': _extract_boj_bop_field(d, 'current_account'),
    'boj_money_stock': lambda d, c='JP': _extract_boj_money_stock_field(d, 'm2_yoy'),
    'bis_credit_jp': lambda d, c='JP': extract_bis_country(d, 'JP'),
    'bis_credit_gap_jp': lambda d, c='JP': extract_bis_country(d, 'JP'),
    'boj_usdjpy': lambda d, c='JP': _extract_boj_snapshot_field(d, 'usdjpy'),
    'gdelt_tone_jp': lambda d, c='JP': _extract_gdelt_tone(d, 'JP'),
    'nikkei_trend': lambda d, c='JP': _extract_index_trend(d, '^N225'),
    # ── DE sources ──
    'icr_de': extract_icr_index,
    'weo_inflation_de': lambda d, c='DE': extract_weo_field(d, 'DE', 'inflation'),
    'weo_gdp_growth_de': lambda d, c='DE': extract_weo_field(d, 'DE', 'gdp_growth'),
    'bis_property_prices_de': lambda d, c='DE': extract_bis_country(d, 'DE'),
    'bis_credit_de': lambda d, c='DE': extract_bis_country(d, 'DE'),
    'gdelt_tone_de': lambda d, c='DE': _extract_gdelt_tone(d, 'DE'),
    'social_sentiment_de': lambda d, c='DE': d.get('avg_sentiment') if d else None,
    'bis_credit_gap_de': lambda d, c='DE': extract_bis_country(d, 'DE'),
    'dax_trend': lambda d, c='DE': _extract_index_trend(d, '^GDAXI'),
    'weo_trade_balance_de': lambda d, c='DE': extract_trade_balance(d, 'DE'),
    # ── CN sources ──
    'weo_inflation_cn': lambda d, c='CN': extract_weo_field(d, 'CN', 'inflation'),
    'weo_gdp_growth_cn': lambda d, c='CN': extract_weo_field(d, 'CN', 'gdp_growth'),
    'bis_property_prices_cn': lambda d, c='CN': extract_bis_country(d, 'CN'),
    'bis_credit_cn': lambda d, c='CN': extract_bis_country(d, 'CN'),
    'gdelt_tone_cn': lambda d, c='CN': _extract_gdelt_tone(d, 'CN'),
    'social_sentiment_cn': lambda d, c='CN': d.get('avg_sentiment') if d else None,
    'bis_credit_gap_cn': lambda d, c='CN': extract_bis_country(d, 'CN'),
    'shanghai_trend': lambda d, c='CN': _extract_index_trend(d, '000001.SS'),
    'weo_trade_balance_cn': lambda d, c='CN': extract_trade_balance(d, 'CN'),
}
