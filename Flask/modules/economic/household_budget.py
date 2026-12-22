"""
Flask/modules/economic/household_budget.py
Budget des ménages par niveau de revenu et par type de ménage (décisions de l'auteur du projet, 17/10/2026).

Trois usages des références Eurostat figées dans `data/eurostat_household_budget.json` (household_budget_refresh) :

1. **Poids des profils de l'ICR** : structure de la consommation par type de ménage (enquête sur le budget des
   ménages, HBS, vague 2020), répartie sur les sept composantes de l'ICR. Le logement compte les loyers réels ET les
   loyers imputés des propriétaires (méthode de l'équivalence locative, celle de l'indice américain) : l'IPC officiel
   exclut le logement des propriétaires, ce qui le sous-pondère. Les postes sans composante dans l'ICR (habillement,
   ameublement, alcool et tabac, restaurants, enseignement) sont écartés et leur part est publiée.
2. **Composantes de l'ICR** : moyennes pondérées des sous-indices de l'IPCH (ECOICOP v2) avec les poids officiels de
   l'année. Logement = loyers, entretien, eau et services (sans l'énergie, déjà comptée à part) ; santé = soins et
   assurance santé (dépense qui dépend entièrement des pouvoirs publics) ; divers = loisirs, autres assurances,
   services financiers, soins personnels et protection sociale ; numérique = services de communication.
3. **Taux d'effort par quintile de revenu** : dépenses contraintes de l'enquête, revalorisées poste par poste aux prix
   du dernier mois publié, rapportées au revenu du quintile (EU-SILC). Publié en intervalle : l'année de référence des
   prix du panier est incertaine (la France reprend en 2020 la structure de 2015, avec une dépense estimée).

Une valeur manquante ne se remplace jamais : un poste contraint sans prix rend le taux absent.
"""

import json
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Tuple

REFERENCE_PATH = Path(__file__).resolve().parent / 'data' / 'eurostat_household_budget.json'
HBS_WAVE = '2020'
QUINTILES = ('QU1', 'QU2', 'QU3', 'QU4', 'QU5')
QUINTILE_LABELS = {'QU1': '1er quintile (20 % les plus modestes)', 'QU2': '2e quintile', 'QU3': '3e quintile (médian)',
                   'QU4': '4e quintile', 'QU5': '5e quintile (20 % les plus aisés)'}

# 1. Composantes de l'ICR → postes de l'enquête (COICOP 1999)
PROFILE_POSTS = {
    'housing': ('CP041', 'CP042', 'CP043', 'CP044'),
    'food': ('CP01',),
    'energy': ('CP045',),
    'transport': ('CP07',),
    'health': ('CP06',),
    'digital': ('CP08',),
    'misc': ('CP09', 'CP12'),
}
UNCOVERED_POSTS = ('CP02', 'CP03', 'CP05', 'CP10', 'CP11')
PROFILE_HOUSEHOLD = {'global': None, 'solo': 'A1', 'solo_kids': 'A1_DCH', 'couple': 'A2', 'couple_kids': 'A2_DCH'}

# 2. Composantes de l'ICR → sous-indices de l'IPCH (ECOICOP v2)
COMPONENT_SUBINDICES = {
    'housing': ('CP041', 'CP043', 'CP044'),
    'food': ('CP01',),
    'energy': ('CP045',),
    'transport': ('CP07',),
    'health': ('CP06', 'CP1212'),
    'digital': ('CP083',),
    'misc': ('CP09', 'CP1211', 'CP1213', 'CP1214', 'CP122', 'CP13'),
}

# 3. Dépenses contraintes (périmètre validé le 17/10/2026) : (libellé, postes de l'enquête, sous-indice de prix)
CONSTRAINED = (
    ('loyers réellement payés', ('CP041',), 'CP041'),
    ('entretien du logement', ('CP043',), 'CP043'),
    ('eau et services du logement', ('CP044',), 'CP044'),
    ('énergie du logement', ('CP045',), 'CP045'),
    ('alimentation', ('CP01',), 'CP01'),
    ('carburant et entretien des véhicules', ('CP072',), 'CP072'),
    ('transports collectifs', ('CP073',), 'CP073'),
    ('communication', ('CP083',), 'CP083'),
    ('assurances', ('CP125',), 'CP121'),
    ('santé', ('CP06',), 'CP06'),
)
PRICE_CODES = tuple(sorted({c[2] for c in CONSTRAINED}))
# Lectures possibles de l'enquête : (vague HBS, année de base des prix, des parités et du revenu). Bornes de l'intervalle.
READINGS = {
    'FR': (('2015', 2015), ('2015', 2017), ('2020', 2020)),     # structure 2020 = 2015 ; enquête Budget de famille 2017 ?
    'DE': (('2020', 2018), ('2020', 2020)),                       # vague 2020 (EVS 2018)
}
SQUEEZE_POINTS = 2.0       # hausse du taux d'effort depuis l'enquête, en points de revenu, sur toutes les lectures


@lru_cache(maxsize=1)
def reference() -> dict:
    with open(REFERENCE_PATH, encoding='utf-8') as fh:
        return json.load(fh)


def country_reference(country: str) -> Optional[dict]:
    return (reference().get('countries') or {}).get(country)


def profile_weights(country: str, profile: str) -> Optional[Tuple[Dict[str, float], dict]]:
    """(poids des sept composantes, provenance) tirés de l'enquête ; None sans référence pour ce pays."""
    ref = country_reference(country)
    if not ref or profile not in PROFILE_HOUSEHOLD:
        return None
    wave = ref['hbs'].get(HBS_WAVE) or {}
    hh = PROFILE_HOUSEHOLD[profile]
    shares = wave.get('all_households') if hh is None else (wave.get('by_household_type') or {}).get(hh)
    if not shares:
        return None
    if any(not all(shares.get(code) is not None for code in codes) for codes in PROFILE_POSTS.values()) or \
            shares.get('CP125') is None:
        return None
    raw = {comp: sum(shares[code] for code in codes) for comp, codes in PROFILE_POSTS.items()}
    # L'enquête (COICOP 1999) range la complémentaire santé dans les assurances (CP125, dans « divers ») ; l'indice
    # « santé » l'inclut (décision du 17/10/2026). Sa part des assurances est estimée par les poids de l'IPCH.
    hicp = (ref.get('hicp_weights') or {}).get('per_mille') or {}
    if not hicp.get('CP121') or hicp.get('CP1212') is None:
        return None
    health_insurance = shares['CP125'] * hicp['CP1212'] / hicp['CP121']
    raw['health'] += health_insurance
    raw['misc'] -= health_insurance
    total = sum(raw.values())
    weights = {comp: round(v / total, 4) for comp, v in raw.items()}
    provenance = {'source': f"Eurostat HBS vague {HBS_WAVE} ({'hbs_str_t211' if hh is None else 'hbs_str_t224'})",
                  'household_type': hh or 'TOTAL', 'covered_per_mille': round(total, 1),
                  'uncovered_per_mille': round(sum(shares.get(c) or 0.0 for c in UNCOVERED_POSTS), 1),
                  'health_insurance_per_mille': round(health_insurance, 1),
                  'method': ('logement en équivalence locative (loyers imputés compris) ; complémentaire santé comptée '
                             'en santé, sa part des assurances estimée par les poids de l\'IPCH '
                             f"{(ref.get('hicp_weights') or {}).get('year')}")}
    return weights, provenance


def aggregate_components(rates: Dict[str, float], country: str) -> Tuple[Dict[str, float], Dict[str, dict]]:
    """{composante: 100 + taux annuel pondéré} à partir des taux des sous-indices de l'IPCH, et le détail (sous-indices
    utilisés, absents, poids). Approximation : moyenne des taux annuels avec les poids de l'année."""
    ref = country_reference(country) or {}
    weights = (ref.get('hicp_weights') or {}).get('per_mille') or {}
    out, detail = {}, {}
    for comp, codes in COMPONENT_SUBINDICES.items():
        used = [c for c in codes if rates.get(c) is not None and (len(codes) == 1 or weights.get(c))]
        missing = [c for c in codes if c not in used]
        if not used:
            detail[comp] = {'used': [], 'missing': missing}
            continue
        if len(used) == 1:
            rate = rates[used[0]]
        else:
            w = sum(weights[c] for c in used)
            rate = sum(rates[c] * weights[c] for c in used) / w
        out[comp] = round(100 + rate, 1)
        detail[comp] = {'used': used, 'missing': missing,
                        'weights_per_mille': {c: weights.get(c) for c in used} if len(used) > 1 else None}
    return out, detail


def index_levels_url(country: str, since: str = '2015-01') -> str:
    """Niveaux mensuels (base 2015) des sous-indices des postes contraints, une catégorie par paramètre répété."""
    from urllib.parse import urlencode
    from .real_cost_index import EUROSTAT_API, HICP_DATASET
    params = [('format', 'JSON'), ('lang', 'EN'), ('unit', 'I15'), ('geo', country), ('sinceTimePeriod', since)]
    params += [('coicop18', code) for code in PRICE_CODES]
    return f'{EUROSTAT_API}/{HICP_DATASET}?{urlencode(params)}'


def parse_index_levels(js: Dict, country: str) -> Dict[str, Dict[str, float]]:
    """{sous-indice: {'AAAA-MM': niveau}} ; {} sans donnée."""
    from .real_cost_index import jsonstat_values
    ids = js.get('id') or []
    if 'coicop18' not in ids or 'time' not in ids:
        return {}
    i_cat, i_time = ids.index('coicop18'), ids.index('time')
    out: Dict[str, Dict[str, float]] = {}
    for key, value in jsonstat_values(js, {'geo': country, 'unit': 'I15'}).items():
        out.setdefault(key[i_cat], {})[key[i_time]] = value
    return out


def _annual_mean(series: Dict[str, float], year: int) -> Optional[float]:
    values = [v for month, v in series.items() if month.startswith(f'{year}-')]
    return sum(values) / len(values) if len(values) == 12 else None


def _income(silc: dict, year: int, quintile: str) -> Optional[float]:
    """Revenu équivalent moyen du quintile (euros par an) = part du quintile × 5 × revenu équivalent moyen."""
    row = silc.get(str(year)) or {}
    share = (row.get('income_share_pct') or {}).get(quintile)
    mean = row.get('mean_equivalised_income_eur')
    return share / 100 * 5 * mean if share is not None and mean is not None else None


def effort_by_quintile(country: str, index_levels: Dict[str, Dict[str, float]]) -> dict:
    """Taux d'effort contraint de chaque quintile aujourd'hui, à la date de l'enquête, et sa variation, en intervalle sur
    les lectures possibles de l'enquête. `index_levels` : {sous-indice: {'AAAA-MM': niveau}} (IPCH, base fixe)."""
    ref = country_reference(country)
    if not ref or country not in READINGS:
        return {'status': 'unavailable', 'country': country,
                'reason': "pas de budget des ménages par quintile pour ce pays (source à brancher)"}
    months = [set(index_levels.get(code) or {}) for code in PRICE_CODES]
    common = set.intersection(*months) if months else set()
    missing_prices = [code for code in PRICE_CODES if not index_levels.get(code)]
    if missing_prices or not common:
        return {'status': 'unavailable', 'country': country, 'missing_prices': missing_prices,
                'reason': 'prix des postes contraints incomplets : taux absent'}
    price_month = max(common)
    silc = ref['silc']
    latest_silc = max(int(y) for y, row in silc.items() if row.get('income_share_pct')
                      and row.get('mean_equivalised_income_eur'))
    quintiles, readings_used = {}, []
    for wave, base in READINGS[country]:
        hbs = ref['hbs'].get(wave) or {}
        ppp = (ref.get('ppp_eur_per_pps') or {}).get(str(base))
        bases = {code: _annual_mean(index_levels[code], base) for code in PRICE_CODES}
        if ppp is None or any(v is None for v in bases.values()):
            continue
        readings_used.append({'hbs_wave': wave, 'price_base_year': base, 'ppp_eur_per_pps': ppp})
        for q in QUINTILES:
            shares = (hbs.get('by_quintile') or {}).get(q) or {}
            pps = (hbs.get('mean_spending_pps_ae') or {}).get(q)
            y_now, y_base = _income(silc, latest_silc, q), _income(silc, base, q)
            if pps is None or y_now is None or y_base is None or any(
                    shares.get(code) is None for _, codes, _ in CONSTRAINED for code in codes):
                continue
            spending = pps * ppp
            base_spend = now_spend = 0.0
            posts = {}
            for label, codes, price in CONSTRAINED:
                amount = spending * sum(shares[c] for c in codes) / 1000
                revalued = amount * index_levels[price][price_month] / bases[price]
                base_spend, now_spend = base_spend + amount, now_spend + revalued
                posts[label] = round(revalued / y_now * 100, 2)
            entry = quintiles.setdefault(q, {'readings': []})
            entry['readings'].append({'hbs_wave': wave, 'price_base_year': base,
                                      'effort_now_pct': round(now_spend / y_now * 100, 1),
                                      'effort_base_pct': round(base_spend / y_base * 100, 1),
                                      'constrained_eur_now': round(now_spend), 'income_eur_now': round(y_now),
                                      'posts_pct_of_income': posts})
    if not quintiles:
        return {'status': 'unavailable', 'country': country,
                'reason': 'aucune lecture complète de l\'enquête (prix de base, parités ou revenus absents)'}
    for q, entry in quintiles.items():
        now = [r['effort_now_pct'] for r in entry['readings']]
        change = [round(r['effort_now_pct'] - r['effort_base_pct'], 1) for r in entry['readings']]
        entry.update(label=QUINTILE_LABELS[q], effort_low=min(now), effort_high=max(now),
                     change_low=min(change), change_high=max(change),
                     squeeze_alert=min(change) >= SQUEEZE_POINTS, relief=max(change) <= -SQUEEZE_POINTS,
                     income_eur_now=entry['readings'][0]['income_eur_now'])
    housing = ref.get('housing_cost_share') or {}
    housing_year = max(housing) if housing else None
    return {
        'status': 'ok', 'country': country, 'price_month': price_month, 'silc_year': latest_silc,
        'quintiles': quintiles, 'readings': readings_used,
        'housing_cost_share': ({'year': housing_year, 'below_poverty_line_pct': housing[housing_year].get('B_60'),
                                'above_poverty_line_pct': housing[housing_year].get('A_60'),
                                'all_households_pct': housing[housing_year].get('TOTAL'),
                                'source': 'EU-SILC ilc_mded01 (intérêts d\'emprunt compris)'} if housing_year else None),
        'perimeter': [label for label, _, _ in CONSTRAINED],
        'method': ("dépenses contraintes de l'enquête HBS (SPA par équivalent adulte × parité de l'année de base), "
                   "revalorisées poste par poste par l'IPCH, rapportées au revenu équivalent moyen du quintile "
                   "(EU-SILC) ; intervalle sur les lectures possibles de l'enquête"),
        'sources': {'hbs': f"Eurostat hbs_str_t223, hbs_exp_t133 (vagues {', '.join(sorted({w for w, _ in READINGS[country]}))})",
                    'income': f'Eurostat ilc_di01, ilc_di03 ({latest_silc})',
                    'prices': f'Eurostat prc_hicp_minr, indices base 2015, {price_month}',
                    'ppp': 'Eurostat prc_ppp_ind (consommation individuelle effective)',
                    'fetched_at': reference().get('fetched_at')},
        'squeeze_rule': f'alerte si le taux a monté d\'au moins {SQUEEZE_POINTS:g} points depuis l\'enquête, '
                        'sur toutes les lectures',
    }


# ── États-Unis : enquête sur les dépenses des ménages du BLS (Consumer Expenditure Survey) ───────────────────────────
# Dépenses et revenu après impôts du MÊME échantillon, en dollars par unité de consommation et par an, par quintile.
# Même périmètre contraint que l'Europe (validé le 17/10/2026) ; la santé comprend l'assurance santé.
US_REFERENCE_PATH = Path(__file__).resolve().parent / 'data' / 'bls_ce_quintiles.json'
US_CONSTRAINED = (
    ('loyers réellement payés', ('RNTDWELL',)),
    ('entretien du logement', ('OWNREPSV', 'OWNREPSP')),
    ('eau et services du logement', ('WATER',)),
    ('énergie du logement', ('ELECTRIC', 'NATRLGAS', 'OTHRFUEL')),
    ('alimentation', ('FOODHOME',)),
    ('carburant et entretien des véhicules', ('GASFUEL|GASOIL', 'CAREPAIR')),
    ('transports collectifs', ('PUBTRANS',)),
    ('communication', ('PHONE',)),
    ('assurances', ('500110', '220121', '220122', '350110')),
    ('santé', ('HEALTH',)),
)
US_INCOME, US_MORTGAGE = 'INCAFTTX', 'OWNMORTG'
# « A|B » : série A, sinon B (le BLS a remplacé GASOIL par GASFUEL en 2023 ; GASOIL 2023 vaut 1, repère de rupture)
US_ITEMS = tuple(sorted({c for _, codes in US_CONSTRAINED for code in codes for c in code.split('|')}
                        | {US_INCOME, US_MORTGAGE, 'TOTALEXP'}))
US_COMPARE_YEARS = 5           # sans revalorisation : alerte sur la hausse mesurée par rapport à 5 ans plus tôt

# Revalorisation aux prix courants (décision du 17/10/2026) : chaque poste de l'enquête par son indice de l'IPC-U (moyenne
# des villes, non désaisonnalisé), base = moyenne de l'année d'enquête, comme l'IPCH pour l'Europe.
US_PRICE_SERIES = {
    'RNTDWELL': 'CUUR0000SEHA',                 # loyer de la résidence principale
    'OWNREPSV': 'CUUR0000SEHM', 'OWNREPSP': 'CUUR0000SEHM',
    'WATER': 'CUUR0000SEHG',                    # eau, assainissement, ordures
    'ELECTRIC': 'CUUR0000SEHF01', 'NATRLGAS': 'CUUR0000SEHF02', 'OTHRFUEL': 'CUUR0000SEHE',
    'FOODHOME': 'CUUR0000SAF11',
    'GASFUEL|GASOIL': 'CUUR0000SETB',           # carburants
    'CAREPAIR': 'CUUR0000SETD',
    'PUBTRANS': 'CUUR0000SETG',
    'PHONE': 'CUUR0000SEED',
    '500110': 'CUUR0000SETE',                   # assurance automobile
    '220121': 'CUUR0000SEHD', '220122': 'CUUR0000SEHD', '350110': 'CUUR0000SEHD',   # assurance habitation, locataires
    'HEALTH': 'CUUR0000SAM',                    # soins médicaux, assurance santé comprise
}
# Postes sans indice propre dans l'IPC (le BLS traite les gros travaux des propriétaires comme un investissement) :
# approchés par l'indice des outils, quincaillerie et fournitures, publié comme approximation.
US_PRICE_PROXIES = {'OWNREPSV': 'CUUR0000SEHM (outils et fournitures) pour les services d\'entretien du logement',
                    'OWNREPSP': 'CUUR0000SEHM (outils et fournitures)'}
# Revenu porté au mois des prix : deux lectures, bornes de l'intervalle. Le bas de l'échelle vit surtout de pensions
# indexées sur les prix ; le haut, de salaires.
US_INCOME_INDEXES = (
    ('prix', 'CUUR0000SA0', "revenu indexé sur l'IPC-U (pouvoir d'achat constant depuis l'enquête)"),
    ('salaires', 'CEU0500000003', 'revenu indexé sur le salaire horaire moyen du secteur privé (CES)'),
)
US_LEVEL_SERIES = tuple(sorted(set(US_PRICE_SERIES.values()) | {s for _, s, _ in US_INCOME_INDEXES}))


@lru_cache(maxsize=1)
def us_reference() -> Optional[dict]:
    try:
        with open(US_REFERENCE_PATH, encoding='utf-8') as fh:
            return json.load(fh)
    except FileNotFoundError:
        return None


def _us_effort_year(series: Dict[str, Dict[str, float]], quintile: str, year: int) -> Optional[dict]:
    from .connectors.bls import CE_QUINTILES, ce_series_id

    def value(item):
        for code in item.split('|'):
            v = (series.get(ce_series_id(code, CE_QUINTILES[quintile])) or {}).get(f'{year}-A01')
            if v is not None:
                return v
        return None

    income = value(US_INCOME)
    posts, amounts, total = {}, {}, 0.0
    for label, codes in US_CONSTRAINED:
        values = [value(c) for c in codes]
        if any(v is None for v in values):
            return None
        amounts.update(zip(codes, values))
        posts[label], total = sum(values), total + sum(values)
    if not income or income <= 0:
        return None
    mortgage = value(US_MORTGAGE)
    return {'effort_pct': round(total / income * 100, 1), 'constrained_usd': round(total), 'income_usd': round(income),
            'posts_pct_of_income': {k: round(v / income * 100, 2) for k, v in posts.items()},
            'mortgage_interest_pct_of_income': round(mortgage / income * 100, 1) if mortgage is not None else None,
            'amounts_usd': amounts}


def us_levels_window(reference: Optional[dict] = None, today_year: Optional[int] = None) -> Optional[Tuple[int, int]]:
    """(première, dernière année) des niveaux de prix à demander au BLS : de l'année d'enquête la plus ancienne encore
    utilisable (dernière année publiée moins un) à l'année en cours."""
    from datetime import date
    ref = reference if reference is not None else us_reference()
    if not ref or not ref.get('series'):
        return None
    last = max(int(k[:4]) for s in ref['series'].values() for k in s)
    return last - 1, today_year or date.today().year


def _us_revalue(survey: dict, year: int, levels: Dict[str, Dict[str, float]], month: str,
                price_map: Dict[str, str]) -> List[dict]:
    """Lectures revalorisées d'un quintile : dépenses poste par poste par leur indice, revenu par chacun des indices de
    revenu publiés au mois des prix. Aucune lecture si un indice manque (jamais de repli)."""
    def ratio(sid):
        base = _annual_mean(levels.get(sid) or {}, year)
        now = (levels.get(sid) or {}).get(month)
        return now / base if base and now is not None else None

    spend = 0.0
    for code, amount in survey['amounts_usd'].items():
        r = ratio(price_map[code])
        if r is None:
            return []
        spend += amount * r
    readings = []
    for name, sid, label in US_INCOME_INDEXES:
        r = ratio(sid)
        if r is None:
            continue
        income = survey['income_usd'] * r
        readings.append({'income_index': name, 'income_index_series': sid, 'income_basis': label,
                         'effort_now_pct': round(spend / income * 100, 1),
                         'effort_base_pct': survey['effort_pct'],
                         'constrained_usd_now': round(spend), 'income_usd_now': round(income)})
    return readings


def effort_us(reference: Optional[dict] = None, levels: Optional[Dict[str, Dict[str, float]]] = None,
              levels_error: Optional[str] = None, price_map: Optional[Dict[str, str]] = None) -> dict:
    """Taux d'effort contraint par quintile, tiré de l'enquête du BLS (dernière année où dépenses ET revenu après
    impôts sont publiés : 2023 au 17/10/2026, les impôts de 2024 manquent).

    Avec `levels` ({série: {'AAAA-MM': niveau}}, IPC-U et salaires du BLS) : dépenses revalorisées poste par poste au
    dernier mois commun, revenu porté au même mois par deux indices (prix, salaires) ; intervalle sur ces deux lectures,
    variation depuis l'enquête, alerte au-delà de SQUEEZE_POINTS sur les deux. Sans niveaux complets : valeurs mesurées
    de l'année d'enquête, non revalorisées, la raison publiée, variation mesurée sur cinq ans."""
    ref = reference if reference is not None else us_reference()
    if not ref or not ref.get('series'):
        return {'status': 'unavailable', 'country': 'US',
                'reason': 'référence BLS absente (household_budget_refresh --bls)'}
    price_map = price_map or US_PRICE_SERIES
    series = ref['series']
    years = sorted({int(k[:4]) for s in series.values() for k in s})
    surveys = {}
    for q in QUINTILES:
        latest = next((y for y in reversed(years) if _us_effort_year(series, q, y)), None)
        if latest is not None:
            surveys[q] = (latest, _us_effort_year(series, q, latest),
                          _us_effort_year(series, q, latest - US_COMPARE_YEARS))
    if not surveys:
        return {'status': 'unavailable', 'country': 'US', 'reason': 'séries du BLS incomplètes pour les quintiles'}
    year = max(y for y, _, _ in surveys.values())

    price_ids = sorted(set(price_map.values()))
    levels = levels or {}
    missing_prices = [sid for sid in price_ids if not levels.get(sid) or _annual_mean(levels[sid], year) is None]
    common = set.intersection(*(set(levels[sid]) for sid in price_ids)) if not missing_prices else set()
    month = max(common) if common else None
    if levels_error:
        revaluation = {'status': 'unavailable', 'reason': f'niveaux de prix du BLS indisponibles : {levels_error}'}
    elif missing_prices:
        revaluation = {'status': 'unavailable', 'missing_series': missing_prices,
                       'reason': f"indices de prix absents ou incomplets pour {year} : taux non revalorisé"}
    elif month is None:
        revaluation = {'status': 'unavailable', 'reason': 'aucun mois commun aux indices de prix'}
    else:
        revaluation = {'status': 'ok', 'price_month': month, 'base_year': year}

    quintiles = {}
    for q, (latest, now, base) in surveys.items():
        measured_change = round(now['effort_pct'] - base['effort_pct'], 1) if base else None
        entry = {
            'label': QUINTILE_LABELS[q], 'survey_year': latest, 'income_eur_now': None, 'income_usd': now['income_usd'],
            'mortgage_interest_pct_of_income': now['mortgage_interest_pct_of_income'],
            'survey': {k: v for k, v in now.items() if k != 'amounts_usd'},
            'measured_change_5y': measured_change, 'compared_with': latest - US_COMPARE_YEARS if base else None,
        }
        readings = (_us_revalue(now, latest, levels, month, price_map)
                    if revaluation['status'] == 'ok' and latest == year else [])
        if readings:
            efforts = [r['effort_now_pct'] for r in readings]
            changes = [round(r['effort_now_pct'] - r['effort_base_pct'], 1) for r in readings]
            entry.update(effort_low=min(efforts), effort_high=max(efforts), change_low=min(changes),
                         change_high=max(changes), revalued=True, readings=readings,
                         income_usd_now_low=min(r['income_usd_now'] for r in readings),
                         income_usd_now_high=max(r['income_usd_now'] for r in readings))
        else:
            entry.update(effort_low=now['effort_pct'], effort_high=now['effort_pct'], change_low=measured_change,
                         change_high=measured_change, revalued=False,
                         readings=[{'survey_year': latest, **entry['survey']}])
        entry['squeeze_alert'] = entry['change_low'] is not None and entry['change_low'] >= SQUEEZE_POINTS
        entry['relief'] = entry['change_high'] is not None and entry['change_high'] <= -SQUEEZE_POINTS
        quintiles[q] = entry
    revalued = all(e['revalued'] for e in quintiles.values())
    if revaluation['status'] == 'ok' and not revalued:
        revaluation = {'status': 'partial', 'price_month': month, 'base_year': year,
                       'reason': 'indice de revenu absent au mois des prix pour certains quintiles'}
    return {
        'status': 'ok', 'country': 'US', 'currency': 'USD', 'silc_year': year,
        'price_month': month if revalued else f'{year} (moyenne annuelle)',
        'quintiles': quintiles, 'revaluation': revaluation,
        'change_basis': ('since_survey' if revalued else 'measured_5y'),
        'perimeter': [label for label, _ in US_CONSTRAINED],
        'price_series': dict(price_map),
        'price_proxies': {k: v for k, v in US_PRICE_PROXIES.items() if price_map.get(k) == US_PRICE_SERIES.get(k)},
        'interval_basis': ("deux lectures du revenu au mois des prix (indexé sur les prix, sur les salaires) ; les "
                           "moyennes de l'enquête n'ont pas d'erreur-type dans les séries" if revalued else
                           "une lecture : moyennes de l'enquête, erreurs-types non diffusées dans les séries"),
        'housing_cost_share': None,
        'method': (("dépenses contraintes de l'enquête BLS revalorisées poste par poste par l'IPC-U (base : moyenne "
                    f"{year}) au mois {month}, rapportées au revenu après impôts du quintile porté au même mois ; "
                    "variation depuis l'enquête") if revalued else
                   ("dépenses contraintes et revenu après impôts du même échantillon (BLS Consumer Expenditure "
                    "Survey), par quintile de revenu, année d'enquête, non revalorisés ; variation mesurée sur cinq "
                    "ans")),
        'sources': {'survey': f"BLS Consumer Expenditure Survey, séries CXU…LB01 (fichiers en vrac cx, {year})",
                    'prices': (f'BLS, IPC-U non désaisonnalisé et salaires CES (API), {month}' if revalued else None),
                    'fetched_at': ref.get('fetched_at')},
        'squeeze_rule': (f"alerte si le taux revalorisé a monté d'au moins {SQUEEZE_POINTS:g} points depuis l'enquête, "
                         "sur les deux lectures du revenu" if revalued else
                         f"alerte si le taux a monté d'au moins {SQUEEZE_POINTS:g} points en {US_COMPARE_YEARS} ans"),
    }
