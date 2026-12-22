"""
Fragilité sociale : étude sur l'histoire, selon le protocole écrit avant tout résultat (addendum 93, validé par
l'auteur le 07/11/2026 : « l'histoire décide de l'amplitude »).

Pour la France, l'Allemagne et les États-Unis, trois séries mensuelles (prix alimentaires à la consommation, ventes au
détail en volume, confiance des ménages) sont situées par leur centile dans leur propre histoire jusqu'au mois
précédent. Un pays est en stress quand au moins deux de ses trois séries le sont. L'état du mois m s'applique au
marché du mois m + 2 (délais de publication). Sur les mois de baisse de l'indice national, r = médiane des baisses en
stress / médiane des baisses hors stress ; si la borne basse de l'intervalle bootstrap dépasse 1, la dimension entre
dans la couche de fragilité avec F = r − 1, bornée à [0, 1]. Sinon : observation publiée, hors des moteurs.

Les précurseurs mondiaux (FAO, engrais, gaz) sont mesurés et publiés, sans amplification propre.

Sur le serveur : python -m Flask.modules.archive.social_fragility_study
"""

import csv
import io
import json
import random
import re
from bisect import bisect_left
from datetime import date
from typing import Callable, Dict, List, Optional, Tuple

ARCHIVE_SOURCE = 'prices:yfinance'
MIN_HISTORY = 60                       # mois d'histoire avant qu'un centile ait un sens
SEVERITIES = ((99, 'critique'), (95, 'élevée'), (90, 'modérée'))
PUBLICATION_LAG = 2                    # mois : l'état du mois m vaut pour le marché du mois m + 2
BOOTSTRAP_DRAWS = 2000
BOOTSTRAP_SEED = 20261107              # fixée avec le protocole
MIN_STRESSED_DOWN_MONTHS = 10
EPISODES = (('crise alimentaire 2007-2008', '2007-07', '2008-12'),
            ('crise alimentaire 2010-2011', '2010-07', '2011-12'),
            ('Covid', '2020-03', '2020-12'),
            ('inflation 2022', '2022-01', '2022-12'))

EUROSTAT_API = 'https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data'
FRED_CSV = 'https://fred.stlouisfed.org/graph/fredgraph.csv?id={id}'
WORLD_BANK_PAGE = 'https://www.worldbank.org/en/research/commodity-markets'

# (série, source, sens du stress : +1 hausse, -1 baisse, transformation)
COUNTRIES = {
    'FR': {'index': '^FCHI', 'series': {
        'food_prices': ('eurostat', ('prc_hicp_minr', {'unit': 'RCH_A', 'coicop18': 'CP01'}), +1, 'level'),
        'retail_volume': ('eurostat', ('sts_trtu_m', {'indic_bt': 'VOL_SLS', 'nace_r2': 'G47', 's_adj': 'SCA',
                                                      'unit': 'I21'}), -1, 'yoy'),
        'consumer_confidence': ('eurostat', ('ei_bsco_m', {'indic': 'BS-CSMCI', 's_adj': 'SA', 'unit': 'BAL'}), -1,
                                'level')}},
    'DE': {'index': '^GDAXI', 'series': None},           # mêmes séries que la France (Eurostat), autre pays
    'US': {'index': '^GSPC', 'series': {
        'food_prices': ('fred', 'CPIUFDSL', +1, 'yoy'),
        'retail_volume': ('fred', 'RRSFS', -1, 'yoy'),
        'consumer_confidence': ('fred', 'UMCSENT', -1, 'level')}},
}
COUNTRIES['DE']['series'] = COUNTRIES['FR']['series']

Monthly = Dict[str, float]             # {'AAAA-MM': valeur}


# ── Séries ──────────────────────────────────────────────────────────────────────────────────────────────────────────

def month_of(text: str) -> Optional[str]:
    m = re.match(r'^(\d{4})[-M](\d{2})', str(text or '').strip())
    return f'{m.group(1)}-{m.group(2)}' if m else None


def eurostat_url(dataset: str, filters: Dict[str, str], geo: str) -> str:
    query = '&'.join([f'{k}={v}' for k, v in filters.items()] + [f'geo={geo}', 'format=JSON', 'lang=EN'])
    return f'{EUROSTAT_API}/{dataset}?{query}'


def parse_eurostat(js: Dict, geo: str) -> Monthly:
    from Flask.modules.economic.real_cost_index import jsonstat_values
    ids = js.get('id') or []
    if 'time' not in ids:
        return {}
    i_time = ids.index('time')
    return {month_of(key[i_time]): float(v) for key, v in jsonstat_values(js, {'geo': geo}).items()
            if month_of(key[i_time]) and v is not None}


def parse_fred_csv(text: str) -> Monthly:
    out = {}
    for row in csv.reader(io.StringIO(text)):
        if len(row) >= 2 and month_of(row[0]):
            try:
                out[month_of(row[0])] = float(row[1])
            except ValueError:
                continue                                 # « . » : valeur absente chez FRED, jamais un zéro
    return out


def shift_month(month: str, k: int) -> str:
    y, m = int(month[:4]), int(month[5:7]) - 1 + k
    return f'{y + m // 12:04d}-{m % 12 + 1:02d}'


def yoy(series: Monthly) -> Monthly:
    """Variation sur 12 mois (%), seulement quand le mois d'un an avant est mesuré."""
    return {m: round((v / series[shift_month(m, -12)] - 1) * 100, 3) for m, v in series.items()
            if series.get(shift_month(m, -12))}


# ── Centiles et stress ──────────────────────────────────────────────────────────────────────────────────────────────

def percentile_states(series: Monthly, direction: int) -> Dict[str, Dict]:
    """Pour chaque mois, le centile défavorable de la valeur dans l'histoire jusqu'au mois précédent et sa sévérité ;
    absent avant MIN_HISTORY mois. direction +1 : une hausse est défavorable ; -1 : une baisse."""
    months = sorted(series)
    out, past = {}, []
    for m in months:
        v = series[m] * direction
        if len(past) >= MIN_HISTORY:
            rank = bisect_left(past, v)
            pct = round(100.0 * rank / len(past), 2)
            severity = next((label for threshold, label in SEVERITIES if pct >= threshold), None)
            out[m] = {'value': series[m], 'percentile': pct, 'severity': severity}
        past.insert(bisect_left(past, v), v)
    return out


_RANK = {label: i for i, (_t, label) in enumerate(reversed(SEVERITIES), 1)}


def country_states(by_series: Dict[str, Dict[str, Dict]]) -> Dict[str, Dict]:
    """Un pays est en stress un mois si au moins deux séries mesurées le sont ; la sévérité du pays est la seconde
    plus forte (la corroboration la borne) ; absent si moins de deux séries sont mesurées."""
    months = sorted(set().union(*[set(s) for s in by_series.values()])) if by_series else []
    out = {}
    for m in months:
        present = {name: s[m] for name, s in by_series.items() if m in s}
        if len(present) < 2:
            continue
        stressed = sorted((_RANK[x['severity']] for x in present.values() if x['severity']), reverse=True)
        severity = next(label for label, r in _RANK.items() if r == stressed[1]) if len(stressed) >= 2 else None
        out[m] = {'stress': len(stressed) >= 2, 'severity': severity,
                  'series': {n: x['severity'] for n, x in present.items()}}
    return out


# ── Marchés et décision ─────────────────────────────────────────────────────────────────────────────────────────────

def monthly_returns(closes: List[Tuple[date, float]]) -> Monthly:
    """Rendement (%) de la dernière clôture du mois sur la dernière clôture du mois précédent."""
    last: Dict[str, float] = {}
    for day, close in sorted(closes):
        last[f'{day.year:04d}-{day.month:02d}'] = close
    months = sorted(last)
    return {m: round((last[m] / last[p] - 1) * 100, 4) for p, m in zip(months, months[1:])
            if shift_month(p, 1) == m and last[p]}


def _median(values: List[float]) -> Optional[float]:
    s = sorted(values)
    n = len(s)
    return None if not n else (s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2)


def decide(returns: Monthly, states: Dict[str, Dict]) -> Dict:
    """r et son intervalle bootstrap sur les mois de baisse, état du mois m - PUBLICATION_LAG."""
    stressed, calm = [], []
    for m, ret in returns.items():
        state = states.get(shift_month(m, -PUBLICATION_LAG))
        if ret >= 0 or state is None:
            continue
        (stressed if state['stress'] else calm).append(-ret)
    out = {'down_months_stressed': len(stressed), 'down_months_calm': len(calm),
           'median_drop_stressed': _median(stressed), 'median_drop_calm': _median(calm)}
    if len(stressed) < MIN_STRESSED_DOWN_MONTHS or not calm:
        reason = f'moins de {MIN_STRESSED_DOWN_MONTHS} mois de baisse en stress' if calm else 'aucun mois calme'
        return dict(out, r=None, interval=None, decision='indécidable', reason=reason)
    r = out['median_drop_stressed'] / out['median_drop_calm']
    rng = random.Random(BOOTSTRAP_SEED)
    draws = sorted(_median([rng.choice(stressed) for _ in stressed]) / _median([rng.choice(calm) for _ in calm])
                   for _ in range(BOOTSTRAP_DRAWS))
    low, high = draws[int(0.05 * BOOTSTRAP_DRAWS)], draws[int(0.95 * BOOTSTRAP_DRAWS) - 1]
    enters = low > 1
    return dict(out, r=round(r, 4), interval=[round(low, 4), round(high, 4)],
                decision='entre dans la couche' if enters else 'observation, hors des moteurs',
                fragility=round(min(1.0, max(0.0, r - 1)), 4) if enters else None)


def episodes(states: Dict[str, Dict]) -> Dict:
    """Allumage de la dimension dans chaque épisode de contrôle, et part des mois actifs hors épisodes."""
    inside, out = set(), {}
    for name, start, end in EPISODES:
        months = [m for m in states if start <= m <= end]
        inside |= set(months)
        out[name] = {'months_measured': len(months), 'months_active': sum(states[m]['stress'] for m in months)}
    rest = [m for m in states if m not in inside]
    share = round(sum(states[m]['stress'] for m in rest) / len(rest), 4) if rest else None
    out['hors épisodes'] = {'months_measured': len(rest), 'share_active': share}
    return out


# ── Collecte ────────────────────────────────────────────────────────────────────────────────────────────────────────

def fetch_series(get: Callable, country: str) -> Tuple[Dict[str, Monthly], Dict[str, str]]:
    series, errors = {}, {}
    for name, (source, ref, _direction, transform) in COUNTRIES[country]['series'].items():
        try:
            if source == 'eurostat':
                dataset, filters = ref
                resp = get(eurostat_url(dataset, filters, country), timeout=60)
                raw = parse_eurostat(resp.json(), country)
            else:
                resp = get(FRED_CSV.format(id=ref), timeout=60)
                raw = parse_fred_csv(resp.text)
            data = yoy(raw) if transform == 'yoy' else raw
            if not data:
                raise ValueError('série vide')
            series[name] = data
        except Exception as exc:
            errors[name] = f'{type(exc).__name__}: {exc}'[:200]
    return series, errors


def study_country(country: str, series: Dict[str, Monthly], closes: List[Tuple[date, float]]) -> Dict:
    by_series = {name: percentile_states(data, COUNTRIES[country]['series'][name][2]) for name, data in series.items()}
    states = country_states(by_series)
    last = max(states) if states else None
    return {
        'index': COUNTRIES[country]['index'],
        'series_span': {n: [min(d), max(d)] for n, d in series.items()},
        'latest': {'month': last, **(states[last] if last else {})},
        'episodes': episodes(states),
        'decision': (decide(monthly_returns(closes), states) if closes
                     else {'decision': 'indécidable', 'reason': "indice absent de l'archive"}),
    }


def world_bank_url(get: Callable) -> Optional[str]:
    page = get(WORLD_BANK_PAGE, timeout=60, headers={'User-Agent': 'Mozilla/5.0'}).text
    links = re.findall(r'https://thedocs\.worldbank\.org[^"\']*CMO-Historical-Data-Monthly\.xlsx', page)
    return links[0] if links else None


def precursors(get: Callable) -> Dict:
    """Précurseurs mondiaux : centile défavorable du dernier mois (variation sur 12 mois), sans amplification."""
    out = {}
    try:
        from Flask.modules.economic.connectors.fao import FAO_CSV_URL
        rows = list(csv.reader(io.StringIO(get(FAO_CSV_URL, timeout=60).text)))
        fao = {month_of(r[0]): float(r[1]) for r in rows if len(r) > 1 and month_of(r[0]) and r[1].strip()}
        states = percentile_states(yoy(fao), +1)
        out['fao_food_price_index'] = {'month': max(states), **states[max(states)]}
    except Exception as exc:
        out['fao_food_price_index'] = {'error': f'{type(exc).__name__}: {exc}'[:200]}
    try:
        import openpyxl
        url = world_bank_url(get)
        if not url:
            raise ValueError('lien du fichier mensuel introuvable sur la page de la Banque mondiale')
        book = openpyxl.load_workbook(io.BytesIO(get(url, timeout=120).content), read_only=True, data_only=True)
        sheet = book['Monthly Prices']
        header = list(sheet.iter_rows(min_row=5, max_row=5, values_only=True))[0]
        wanted = {'Natural gas, Europe': 'gas_europe', 'Natural gas, US': 'gas_us', 'Urea': 'urea', 'DAP': 'dap',
                  'Potassium chloride': 'potash'}
        cols = {wanted[k]: i for i, h in enumerate(header) for k in wanted if h and str(h).strip().startswith(k)}
        series = {name: {} for name in cols}
        for row in sheet.iter_rows(min_row=7, values_only=True):
            m = month_of(row[0]) if row and row[0] else None
            for name, i in cols.items():
                if m and isinstance(row[i], (int, float)):
                    series[name][m] = float(row[i])
        for name, data in series.items():
            states = percentile_states(yoy(data), +1)
            out[name] = {'month': max(states), **states[max(states)], 'source': url}
    except Exception as exc:
        out['world_bank'] = {'error': f'{type(exc).__name__}: {exc}'[:200]}
    return out


def run(get: Callable, store=None) -> Dict:
    result = {'protocol': 'addendum 93', 'countries': {}, 'precursors': precursors(get)}
    for country in COUNTRIES:
        series, errors = fetch_series(get, country)
        closes = []
        if store is not None:
            try:
                closes = store.closes(ARCHIVE_SOURCE, COUNTRIES[country]['index'])
            except Exception as exc:
                errors['index'] = f'{type(exc).__name__}: {exc}'[:200]
        result['countries'][country] = dict(study_country(country, series, closes), errors=errors)
    return result


if __name__ == '__main__':
    import requests
    from Flask.modules.archive.store import PgArchiveStore
    print(json.dumps(run(requests.get, PgArchiveStore()), ensure_ascii=False, indent=1, default=str))
