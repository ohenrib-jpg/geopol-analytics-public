"""
Flask/modules/economic/household_budget_refresh.py
Téléchargement des références Eurostat du budget des ménages, figées dans `data/eurostat_household_budget.json`
(décisions de l'auteur du projet, 17/10/2026 : taux d'effort par quintile, poids des profils tirés de l'enquête).

Références statiques, sourcées et millésimées (REGLES_DU_PROJET.md, classe « statique ») : elles changent une fois par an
(EU-SILC, poids de l'IPCH) ou tous les cinq ans (enquête sur le budget des ménages). On les rafraîchit à la main :

    python -m Flask.modules.economic.household_budget_refresh --out Flask/modules/economic/data/eurostat_household_budget.json

Jeux lus (API de diffusion d'Eurostat) :
- hbs_str_t223 : structure de la consommation par quintile de revenu (‰) ;
- hbs_str_t224 : structure par type de ménage (‰) ; hbs_str_t211 : ensemble des ménages (‰) ;
- hbs_exp_t133 : dépense moyenne par quintile, en SPA par équivalent adulte ;
- prc_ppp_ind : parités de pouvoir d'achat de la consommation individuelle effective (euros par SPA) ;
- ilc_di01 et ilc_di03 : parts de revenu par quintile et revenu équivalent moyen (EU-SILC) ;
- ilc_mded01 : part du coût du logement dans le revenu disponible (intérêts d'emprunt compris) ;
- prc_hicp_iw : poids de l'IPCH (ECOICOP v2) des sous-indices agrégés en composantes de l'ICR.
"""

import argparse
import json
from datetime import datetime, timezone
from urllib.parse import urlencode

from .real_cost_index import EUROSTAT_API, jsonstat_values

COUNTRIES = ('FR', 'DE')
HBS_WAVES = ('2015', '2020')
QUINTILES = ('QU1', 'QU2', 'QU3', 'QU4', 'QU5')
HOUSEHOLD_TYPES = ('A1', 'A1_DCH', 'A2', 'A2_DCH')
HBS_CODES = ('CP01', 'CP02', 'CP03', 'CP04', 'CP041', 'CP042', 'CP043', 'CP044', 'CP045', 'CP05', 'CP06', 'CP07',
             'CP071', 'CP072', 'CP073', 'CP08', 'CP083', 'CP09', 'CP10', 'CP11', 'CP12', 'CP125')
HICP_WEIGHT_CODES = ('CP01', 'CP041', 'CP043', 'CP044', 'CP045', 'CP06', 'CP07', 'CP072', 'CP073', 'CP083', 'CP09',
                     'CP121', 'CP1211', 'CP1212', 'CP1213', 'CP1214', 'CP1215', 'CP122', 'CP13')
SILC_YEARS = tuple(str(y) for y in range(2015, 2026))
PPP_YEARS = tuple(str(y) for y in range(2014, 2022))


def url(dataset: str, params) -> str:
    return f'{EUROSTAT_API}/{dataset}?{urlencode([("format", "JSON"), ("lang", "EN")] + list(params))}'


def _get(fetch, dataset, params):
    js = fetch(url(dataset, params))
    if 'id' not in js:
        raise RuntimeError(f'{dataset} : réponse sans données ({str(js)[:200]})')
    return js, dict(zip(js['id'], range(len(js['id']))))


def _rows(js, ids, **wanted):
    """{clé lisible: valeur} pour les cellules qui correspondent au filtre."""
    out = []
    for key, value in jsonstat_values(js, {}).items():
        cell = {dim: key[i] for dim, i in ids.items()}
        if all(cell.get(k) == v for k, v in wanted.items()):
            out.append((cell, value))
    return out


def build_reference(fetch) -> dict:
    """Toutes les références, pour la France et l'Allemagne. `fetch(url)` rend le JSON (injectable pour les tests)."""
    ref = {'fetched_at': datetime.now(timezone.utc).isoformat(), 'source': 'Eurostat, API de diffusion',
           'datasets': {}, 'countries': {}}
    geo = [('geo', c) for c in COUNTRIES]
    hbs_params = geo + [('coicop', c) for c in HBS_CODES] + [('time', w) for w in HBS_WAVES]

    js, ids = _get(fetch, 'hbs_str_t223', hbs_params)
    ref['datasets']['hbs_str_t223'] = js.get('updated')
    by_quintile = _rows(js, ids, unit='PM')
    js, ids = _get(fetch, 'hbs_str_t224', hbs_params + [('hhcomp', h) for h in HOUSEHOLD_TYPES])
    ref['datasets']['hbs_str_t224'] = js.get('updated')
    by_type = _rows(js, ids, unit='PM')
    js, ids = _get(fetch, 'hbs_str_t211', hbs_params)
    ref['datasets']['hbs_str_t211'] = js.get('updated')
    overall = _rows(js, ids, unit='PM')
    js, ids = _get(fetch, 'hbs_exp_t133', geo + [('time', w) for w in HBS_WAVES] + [('unit', 'PPS_AE')])
    ref['datasets']['hbs_exp_t133'] = js.get('updated')
    spending = _rows(js, ids, unit='PPS_AE')
    js, ids = _get(fetch, 'prc_ppp_ind', geo + [('na_item', 'PPP_EU27_2020'), ('ppp_cat', 'A01')]
                   + [('time', y) for y in PPP_YEARS])
    ref['datasets']['prc_ppp_ind'] = js.get('updated')
    ppp = _rows(js, ids, na_item='PPP_EU27_2020', ppp_cat='A01')
    js, ids = _get(fetch, 'ilc_di01', geo + [('unit', 'EUR'), ('statinfo', 'SHARE'), ('statinfo', 'TC')]
                   + [('quant_inc', q) for q in QUINTILES] + [('time', y) for y in SILC_YEARS])
    ref['datasets']['ilc_di01'] = js.get('updated')
    distribution = _rows(js, ids, unit='EUR')
    js, ids = _get(fetch, 'ilc_di03', geo + [('unit', 'EUR'), ('statinfo', 'MEAN_EI'), ('age', 'TOTAL'),
                                             ('sex', 'T')] + [('time', y) for y in SILC_YEARS])
    ref['datasets']['ilc_di03'] = js.get('updated')
    mean_income = _rows(js, ids, statinfo='MEAN_EI', age='TOTAL', sex='T', unit='EUR')
    js, ids = _get(fetch, 'ilc_mded01', geo + [('hhcomp', 'TOTAL')] + [('time', y) for y in SILC_YEARS[-3:]])
    ref['datasets']['ilc_mded01'] = js.get('updated')
    housing_cost = _rows(js, ids, hhcomp='TOTAL', unit='PC')
    js, ids = _get(fetch, 'prc_hicp_iw', geo + [('coicop18', c) for c in HICP_WEIGHT_CODES] + [('lastTimePeriod', '1')])
    ref['datasets']['prc_hicp_iw'] = js.get('updated')
    weights = _rows(js, ids, statinfo='IW')

    for cc in COUNTRIES:
        country = {'hbs': {}, 'ppp_eur_per_pps': {}, 'silc': {}, 'housing_cost_share': {}, 'hicp_weights': {}}
        for wave in HBS_WAVES:
            block = {'by_quintile': {}, 'by_household_type': {}, 'all_households': {}, 'mean_spending_pps_ae': {}}
            for cell, v in by_quintile:
                if cell['geo'] == cc and cell['time'] == wave and cell['quant_inc'] in QUINTILES:
                    block['by_quintile'].setdefault(cell['quant_inc'], {})[cell['coicop']] = v
            for cell, v in by_type:
                if cell['geo'] == cc and cell['time'] == wave:
                    block['by_household_type'].setdefault(cell['hhcomp'], {})[cell['coicop']] = v
            for cell, v in overall:
                if cell['geo'] == cc and cell['time'] == wave:
                    block['all_households'][cell['coicop']] = v
            for cell, v in spending:
                if cell['geo'] == cc and cell['time'] == wave:
                    block['mean_spending_pps_ae'][cell['quant_inc']] = v
            country['hbs'][wave] = block
        for cell, v in ppp:
            if cell['geo'] == cc:
                country['ppp_eur_per_pps'][cell['time']] = v
        for cell, v in distribution:
            if cell['geo'] == cc:
                key = 'income_share_pct' if cell['statinfo'] == 'SHARE' else 'top_cut_eur'
                country['silc'].setdefault(cell['time'], {}).setdefault(key, {})[cell['quant_inc']] = v
        for cell, v in mean_income:
            if cell['geo'] == cc:
                country['silc'].setdefault(cell['time'], {})['mean_equivalised_income_eur'] = v
        for cell, v in housing_cost:
            if cell['geo'] == cc:
                country['housing_cost_share'].setdefault(cell['time'], {})[cell['rskpovth']] = v
        for cell, v in weights:
            if cell['geo'] == cc:
                country['hicp_weights']['year'] = cell['time']
                country['hicp_weights'].setdefault('per_mille', {})[cell['coicop18']] = v
        ref['countries'][cc] = country
    return ref


def _requests_fetch(address: str) -> dict:
    import requests
    resp = requests.get(address, timeout=60)
    resp.raise_for_status()
    return resp.json()


def build_bls_reference(text: str, fetched_at: str) -> dict:
    """Extrait du fichier en vrac cx.data.1.AllData les séries par quintile des postes du taux d'effort américain."""
    from .connectors.bls import ce_series_ids, parse_bulk_data
    from .household_budget import US_ITEMS
    wanted = set(ce_series_ids(US_ITEMS))
    series = parse_bulk_data(text, wanted)
    series = {sid: {k: v for k, v in pts.items() if int(k[:4]) >= 2010} for sid, pts in series.items()}
    return {'fetched_at': fetched_at, 'source': 'BLS, fichiers en vrac cx (Consumer Expenditure Survey)',
            'file': 'cx.data.1.AllData', 'items': list(US_ITEMS), 'series': series,
            'missing_series': sorted(wanted - set(series))}


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--out', required=True)
    parser.add_argument('--bls', action='store_true', help='référence BLS (BLS_CONTACT_EMAIL requis) au lieu d\'Eurostat')
    parser.add_argument('--bls-file', help='fichier cx.data.1.AllData déjà téléchargé (aucune requête)')
    args = parser.parse_args(argv)
    if args.bls or args.bls_file:
        if args.bls_file:
            with open(args.bls_file, encoding='utf-8') as fh:
                text = fh.read()
        else:
            from .connectors.bls import fetch_bulk
            got = fetch_bulk('cx', 'cx.data.1.AllData')
            if not got['success']:
                raise SystemExit(got['error'])
            text = got['text']
        ref = build_bls_reference(text, datetime.now(timezone.utc).isoformat())
        with open(args.out, 'w', encoding='utf-8') as fh:
            json.dump(ref, fh, ensure_ascii=False, indent=1, sort_keys=True)
        print(f"référence BLS écrite dans {args.out} ({len(ref['series'])} séries, manquantes : {ref['missing_series']})")
        return
    ref = build_reference(_requests_fetch)
    with open(args.out, 'w', encoding='utf-8') as fh:
        json.dump(ref, fh, ensure_ascii=False, indent=1, sort_keys=True)
    print(f"références écrites dans {args.out} ({ref['fetched_at']})")


if __name__ == '__main__':
    main()
