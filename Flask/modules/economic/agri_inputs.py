"""
Intrants agricoles : engrais, gaz, carburants (canal d'intrants d'OMEGA, décision de l'auteur du 24/10/2026).

Une guerre menée à l'étranger atteint l'agriculture des pays soutiens ou sanctionneurs par les intrants : gaz et
pétrole sanctionnés, engrais azotés (fabriqués à partir de gaz), potasse, diesel. Ce module collecte les mesures ;
le canal du graphe les lira (PR suivante). Rien n'est inventé : une source qui échoue le dit, une valeur absente
reste absente.

Sources (évaluées le 24/10/2026, dossier O2, section 5) :

- Banque mondiale, Pink Sheet mensuel (CMO-Historical-Data-Monthly.xlsx) : prix mondiaux de l'urée, du DAP, du TSP,
  du chlorure de potassium, du gaz (Europe, États-Unis) et des quatre cultures (blé, maïs, soja, riz) ;
- INSEE, IPAMPA base 2020 (SDMX ouvert) : prix d'achat des agriculteurs français (carburants, engrais) ;
- Commission européenne, agridata : prix N, P, K de l'UE (agrégat) ;
- Banque mondiale, indicateurs annuels : consommation d'engrais en % de la production nationale (dépendance aux
  importations) et en kg par hectare arable (intensité), par pays.

Lecture (décision de l'auteur) : un prix mensuel est lu par sa variation sur 3 mois en écarts-types robustes de sa
propre histoire, et par son niveau (rang dans les 10 dernières années) ; une valeur annuelle par sa tranche de niveau
dans l'histoire du pays et un intervalle (valeurs des dernières années publiées), jamais comme une valeur ponctuelle
du jour. Une valeur reconduite à l'identique (États-Unis, 2022-2024) élargit l'intervalle et le dit.
"""

import io
import logging
import math
import re
import statistics
from datetime import datetime

logger = logging.getLogger(__name__)

REDIS_KEY = 'economic:agri_inputs:signals'
REDIS_TTL = 8 * 86400            # tâche quotidienne ; les sources sont mensuelles ou annuelles

PINK_SHEET_PAGE = 'https://www.worldbank.org/en/research/commodity-markets'
PINK_SHEET_LINK = re.compile(r'https://thedocs\.worldbank\.org/[^"\']*CMO-Historical-Data-Monthly\.xlsx')
# Colonne du Pink Sheet -> nom interne (unités : $/t, gaz en $/MMBtu)
PINK_SHEET_COLUMNS = {
    'Urea': 'urea', 'DAP': 'dap', 'TSP': 'tsp', 'Potassium chloride': 'potash',
    'Natural gas, Europe': 'gas_eu', 'Natural gas, US': 'gas_us',
    'Wheat, US HRW': 'wheat', 'Maize': 'maize', 'Soybeans': 'soybean', 'Rice, Thai 5%': 'rice',
}

INSEE_URL = 'https://bdm.insee.fr/series/sdmx/data/SERIES_BDM/{ids}?startPeriod={start}'
# IPAMPA base 2020, mensuel, France (identifiants INSEE vérifiés le 24/10/2026)
IPAMPA_SERIES = {
    '010777313': 'fuel', '010777319': 'fertilisers', '010777321': 'nitrogen',
    '010777327': 'phosphate', '010777330': 'potash',
}

AGRIDATA_URL = 'https://api.tech.ec.europa.eu/agrifood/api/fertiliser/prices?beginDate={begin}'
AGRIDATA_PRODUCTS = {'N (Nitrogen)': 'nitrogen', 'P (Phosphorus)': 'phosphate', 'K (Potash)': 'potash'}

WB_URL = ('https://api.worldbank.org/v2/country/{codes}/indicator/{indicator}'
          '?format=json&date={start}:{end}&per_page=1000')
WB_DEPENDENCE = 'AG.CON.FERT.PT.ZS'    # consommation d'engrais en % de la production nationale
WB_INTENSITY = 'AG.CON.FERT.ZS'        # kg par hectare de terre arable
# Grands producteurs des quatre cultures (blé, maïs, soja, riz) et grands importateurs d'engrais
CROP_COUNTRIES = ('US', 'CN', 'IN', 'BR', 'RU', 'UA', 'FR', 'DE', 'PL', 'CA', 'AU', 'AR', 'ID', 'TH', 'VN', 'PK',
                  'BD', 'TR', 'EG', 'KZ')

SHOCK_MONTHS = 3                  # variation lue sur 3 mois
HISTORY_MONTHS = 120              # histoire de référence : 10 ans
MIN_HISTORY = 36                  # moins de 3 ans de variations : pas d'écart-type mesurable
ANNUAL_WINDOW = 3                 # intervalle : les 3 dernières années publiées
ANNUAL_WIDE_WINDOW = 5            # valeur reconduite : intervalle élargi aux 5 dernières années


# ── Lectures (fonctions pures) ───────────────────────────────────────────

def _robust_z(value, sample):
    """Écart à la médiane en écarts absolus médians normalisés (× 1,4826) ; None si l'échantillon est dégénéré."""
    med = statistics.median(sample)
    mad = statistics.median(abs(x - med) for x in sample) * 1.4826
    return round((value - med) / mad, 2) if mad > 0 else None


def price_reading(series):
    """Lecture d'une série mensuelle [(période 'AAAA-MM', valeur)] : dernière valeur, variation sur 3 mois (log) et
    son écart-type robuste sur l'histoire, rang du niveau sur 10 ans. Valeurs absentes (None) écartées, jamais
    remplacées."""
    pts = sorted((p, float(v)) for p, v in series if isinstance(v, (int, float)) and v > 0)
    if not pts:
        return None
    period, value = pts[-1]
    out = {'period': period, 'value': round(value, 2), 'change_3m': None, 'z_3m': None, 'level_rank': None,
           'history_months': len(pts)}
    vals = [v for _, v in pts[-HISTORY_MONTHS:]]
    if len(vals) > 1:
        out['level_rank'] = round(sum(1 for v in vals if v <= value) / len(vals), 2)
    changes = [math.log(pts[i][1] / pts[i - SHOCK_MONTHS][1]) for i in range(SHOCK_MONTHS, len(pts))]
    if changes:
        out['change_3m'] = round(math.exp(changes[-1]) - 1, 4)
        hist = changes[-HISTORY_MONTHS:-1]
        if len(hist) >= MIN_HISTORY:
            out['z_3m'] = _robust_z(changes[-1], hist)
    return out


def annual_reading(series):
    """Lecture d'une série annuelle [(année, valeur)] d'un pays : intervalle des dernières années publiées, tranche de
    niveau dans l'histoire du pays (tiers : bas, moyen, haut), et signal d'une valeur reconduite à l'identique."""
    pts = sorted((int(y), float(v)) for y, v in series if isinstance(v, (int, float)))
    if not pts:
        return None
    year, value = pts[-1]
    recent = [v for _, v in pts[-ANNUAL_WINDOW:]]
    carried = len(recent) == ANNUAL_WINDOW and len(set(round(v, 6) for v in recent)) == 1
    window = [v for _, v in pts[-(ANNUAL_WIDE_WINDOW if carried else ANNUAL_WINDOW):]]
    out = {'year': year, 'value': round(value, 2), 'low': round(min(window), 2), 'high': round(max(window), 2),
           'carried_forward': carried, 'band': None, 'years': len(pts)}
    history = [v for _, v in pts]
    if len(history) >= 6:
        lo, hi = statistics.quantiles(history, n=3)
        out['band'] = 'bas' if value < lo else ('haut' if value > hi else 'moyen')
    return out


# ── Analyse des réponses des sources (fonctions pures) ───────────────────

def parse_pink_sheet_rows(rows):
    """Lignes de la feuille « Monthly Prices » -> {nom: [(AAAA-MM, valeur)]}. La ligne d'en-tête est celle qui nomme
    l'urée ; les cellules « … » ou vides sont des absences."""
    rows = list(rows)
    head = next(i for i, r in enumerate(rows)
                if r and any(isinstance(c, str) and c.strip().startswith('Urea') for c in r))
    cols = {}
    for j, c in enumerate(rows[head]):
        label = str(c or '').replace('*', '').strip()
        for prefix, name in PINK_SHEET_COLUMNS.items():
            if label.startswith(prefix) and name not in cols.values():
                cols[j] = name
    out = {name: [] for name in cols.values()}
    for r in rows[head + 1:]:
        m = re.fullmatch(r'(\d{4})M(\d{2})', str(r[0] or '').strip()) if r else None
        if not m:
            continue
        period = f'{m.group(1)}-{m.group(2)}'
        for j, name in cols.items():
            v = r[j] if j < len(r) else None
            out[name].append((period, float(v) if isinstance(v, (int, float)) else None))
    return out


def parse_pink_sheet(content):
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    return parse_pink_sheet_rows(wb['Monthly Prices'].iter_rows(values_only=True))


def parse_insee_sdmx(xml_text):
    """Réponse SDMX de la BDM de l'INSEE -> {idBank: [(AAAA-MM, valeur)]} ; « NaN » est une absence."""
    out = {}
    for m in re.finditer(r'<Series ([^>]+)>(.*?)</Series>', xml_text, re.S):
        idbank = re.search(r'IDBANK="(\d+)"', m.group(1))
        if not idbank:
            continue
        obs = []
        for period, value in re.findall(r'TIME_PERIOD="([^"]+)" OBS_VALUE="([^"]+)"', m.group(2)):
            try:
                v = float(value)
            except ValueError:
                v = None
            obs.append((period, v if v is not None and not math.isnan(v) else None))
        out[idbank.group(1)] = obs
    return out


_MONTHS = {m: i for i, m in enumerate(('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov',
                                       'Dec'), 1)}


def parse_agridata(rows):
    """Prix des engrais de l'UE (agrégat « European Commission ») -> {nom: [(AAAA-MM, €/t)]}."""
    out = {}
    for r in rows or []:
        name = AGRIDATA_PRODUCTS.get(r.get('product'))
        month = _MONTHS.get(str(r.get('month', ''))[:3])
        if not name or not month or r.get('memberStateName') != 'European Commission':
            continue
        price = r.get('price')
        out.setdefault(name, []).append((f"{int(r['year'])}-{month:02d}",
                                         float(price) if isinstance(price, (int, float)) else None))
    return out


def parse_world_bank(payload):
    """Réponse de l'API de la Banque mondiale -> ({ISO2: [(année, valeur)]}, date de mise à jour)."""
    if not isinstance(payload, list) or len(payload) < 2 or not isinstance(payload[1], list):
        raise ValueError('réponse de la Banque mondiale illisible')
    out = {}
    for r in payload[1]:
        iso2 = (r.get('country') or {}).get('id')
        if iso2 and r.get('date', '').isdigit():
            out.setdefault(iso2, []).append((int(r['date']), r.get('value')))
    return out, (payload[0] or {}).get('lastupdated')


# ── Collecte ─────────────────────────────────────────────────────────────

def fetch_pink_sheet(session):
    page = session.get(PINK_SHEET_PAGE, timeout=(10, 30))
    page.raise_for_status()
    link = PINK_SHEET_LINK.search(page.text)
    if not link:
        raise ValueError('lien du Pink Sheet mensuel introuvable')
    resp = session.get(link.group(0), timeout=(10, 90))
    resp.raise_for_status()
    return parse_pink_sheet(resp.content), link.group(0)


def fetch_ipampa(session, now):
    start = f'{now.year - 11}-01'
    resp = session.get(INSEE_URL.format(ids='+'.join(IPAMPA_SERIES), start=start), timeout=(10, 60))
    resp.raise_for_status()
    raw = parse_insee_sdmx(resp.text)
    return {name: raw[idbank] for idbank, name in IPAMPA_SERIES.items() if idbank in raw}


def fetch_agridata(session, now):
    resp = session.get(AGRIDATA_URL.format(begin=f'01/01/{now.year - 11}'), timeout=(10, 60))
    resp.raise_for_status()
    return parse_agridata(resp.json())


def fetch_world_bank(session, indicator, now):
    resp = session.get(WB_URL.format(codes=';'.join(CROP_COUNTRIES), indicator=indicator, start=now.year - 25,
                                     end=now.year), timeout=(10, 60))
    resp.raise_for_status()
    return parse_world_bank(resp.json())


def build_inputs(session, now=None, previous=None):
    """Lectures de toutes les sources ; chacune dit son état (ok, ou échec et raison), aucune n'en remplace une autre.
    Une source en échec garde sa lecture précédente, marquée reportée avec la date de son calcul (`carried_from`)."""
    now = now or datetime.utcnow()
    previous = previous if isinstance(previous, dict) else {}
    sources, prices, france, eu, countries = {}, {}, {}, {}, {}

    def attempt(name, fn):
        try:
            result = fn()
            sources[name] = {'status': 'ok'}
            return result
        except Exception as e:                       # une source en échec le dit, sans valeur de remplacement
            logger.warning('[AGRI_INPUTS] %s indisponible : %s', name, e)
            sources[name] = {'status': 'echec', 'error': str(e)[:160]}
            return None

    pink = attempt('pink_sheet', lambda: fetch_pink_sheet(session))
    if pink:
        series, url = pink
        prices = {name: price_reading(s) for name, s in series.items()}
        sources['pink_sheet']['url'] = url
        sources['pink_sheet']['period'] = max((r['period'] for r in prices.values() if r), default=None)
    ipampa = attempt('ipampa', lambda: fetch_ipampa(session, now))
    if ipampa:
        france = {name: price_reading(s) for name, s in ipampa.items()}
    agri = attempt('agridata', lambda: fetch_agridata(session, now))
    if agri:
        eu = {name: price_reading(s) for name, s in agri.items()}
    for indicator, field in ((WB_DEPENDENCE, 'import_dependence'), (WB_INTENSITY, 'kg_per_ha')):
        wb = attempt(f'world_bank_{field}', lambda ind=indicator: fetch_world_bank(session, ind, now))
        if wb:
            by_country, updated = wb
            sources[f'world_bank_{field}']['updated'] = updated
            for iso2, series in by_country.items():
                reading = annual_reading(series)
                if reading:
                    countries.setdefault(iso2, {})[field] = reading
    carried = {'pink_sheet': ('prices', prices), 'ipampa': ('france_ipampa', france), 'agridata': ('eu_agridata', eu)}
    for name, (section, current) in carried.items():
        if sources[name]['status'] != 'ok' and previous.get(section):
            current.update(previous[section])
            sources[name]['carried_from'] = previous.get('computed_at')
    for field in ('import_dependence', 'kg_per_ha'):
        if sources[f'world_bank_{field}']['status'] != 'ok':
            for iso2, entry in (previous.get('countries') or {}).items():
                if isinstance(entry, dict) and field in entry:
                    countries.setdefault(iso2, {})[field] = entry[field]
                    sources[f'world_bank_{field}']['carried_from'] = previous.get('computed_at')
    return {'computed_at': now.isoformat() + 'Z', 'sources': sources, 'prices': prices, 'france_ipampa': france,
            'eu_agridata': eu, 'countries': countries,
            'units': {'prices': '$/t (gaz : $/MMBtu)', 'france_ipampa': 'indice base 100 en 2020',
                      'eu_agridata': '€/t', 'import_dependence': '% de la production nationale',
                      'kg_per_ha': 'kg par hectare arable'}}
