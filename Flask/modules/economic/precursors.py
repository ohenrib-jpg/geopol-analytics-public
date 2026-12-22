"""Indicateurs précurseurs de crise (Boyer, Lamfalussy) mesurés et publiés, sans entrée dans aucun moteur
(lot 8 de l'audit fonctionnel ; décision de l'auteur du 20/12/2026 : « mesure d'abord »).

Défaut corrigé : `PRECURSOR_INDICATORS` (Flask/modules/tradebot/config.py) n'était lu par aucun code. Il citait en outre
une série FRED « CAPE » qui n'existe pas (le CAPE est publié par R. Shiller) et le TED, arrêté en 2022.

Chaque indicateur est un point daté (valeur, date de l'observation, fréquence, source, série) ou une absence avec sa raison.
Le seuil de la configuration est publié à côté, comme repère : aucune alerte n'en est tirée, aucun moteur ne lit cette clé.
"""

from datetime import date, datetime
from typing import Callable, Dict, Optional

REDIS_KEY = 'economic:precursors'
REDIS_TTL = 3 * 86400

# Séries FRED lues directement (identifiant → (indicateur, groupe, fréquence))
FRED_SERIES = {
    'BAMLH0A0HYM2': ('credit_spread_hy', 'risk_appetite', 'D'),
    'NETFI': ('us_current_account', 'external_imbalance', 'Q'),
    'BOPGSTB': ('us_trade_balance', 'external_imbalance', 'M'),
    'TOTBKCR': ('bank_credit_growth', 'credit_cycle', 'W'),
}


def absent(reason: str, **meta) -> Dict:
    return {'value': None, 'status': 'absent', 'reason': reason, **meta}


def measured(value, obs_date, freq: str, source: str, series: str, **extra) -> Dict:
    return {'value': value, 'date': str(obs_date)[:10] if obs_date else None, 'freq': freq, 'source': source,
            'series': series, 'status': 'mesuré', **extra}


def _valid_obs(entry) -> list:
    if not isinstance(entry, dict):
        return []
    out = [(str(o['date'])[:10], float(o['value'])) for o in entry.get('observations') or []
           if isinstance(o, dict) and o.get('value') is not None and o.get('date')]
    return sorted(out, reverse=True)


def from_fred(entry, sid: str, freq: str, yoy_weeks: Optional[int] = None) -> Dict:
    """Point daté d'une série FRED (get_series), ou glissement sur `yoy_weeks` observations hebdomadaires."""
    if not isinstance(entry, dict) or entry.get('success') is False:
        return absent(f"FRED {sid} : {(entry or {}).get('error', 'pas de réponse')}", series=sid)
    obs = _valid_obs(entry)
    if not obs:
        return absent(f'FRED {sid} : aucune observation chiffrée', series=sid)
    if yoy_weeks is None:
        return measured(obs[0][1], obs[0][0], freq, 'FRED', sid, title=entry.get('title'), units=entry.get('units'))
    if len(obs) <= yoy_weeks:
        return absent(f'FRED {sid} : {len(obs)} observations, {yoy_weeks + 1} nécessaires au glissement annuel', series=sid)
    cur, prev = obs[0], obs[yoy_weeks]
    return measured(round((cur[1] / prev[1] - 1) * 100, 2), cur[0], freq, 'FRED', sid, unit='% sur un an',
                    reference_date=prev[0], title=entry.get('title'))


def from_bis_cache(cache, country: str, label: str) -> Dict:
    data = (cache or {}).get('data') if isinstance(cache, dict) else None
    entry = (data or {}).get(country) if isinstance(data, dict) else None
    if not isinstance(entry, dict) or entry.get('latest_value') is None:
        return absent(f'BRI {label} {country} : absent du cache', series=label)
    return measured(entry['latest_value'], entry.get('latest_date'), 'Q', 'BRI (BIS)', label, unit=entry.get('unit'))


def build(fred: Dict[str, Dict], bis_total, bis_gap, vix_entry, cp_point: Optional[Dict], spy_pe: Optional[Dict],
          cape: Optional[Dict], thresholds: Dict, now: Optional[datetime] = None) -> Dict:
    """Assemble les indicateurs. `thresholds` : PRECURSOR_INDICATORS de la configuration (repères publiés tels quels)."""
    now = now or datetime.now()
    ind = {
        'valuation_excess': {
            'pe_ratio_sp500': spy_pe or absent('P/E non lu'),
            'shiller_cape': cape or absent('CAPE non lu'),
        },
        'external_imbalance': {
            'us_current_account': from_fred(fred.get('NETFI'), 'NETFI', 'Q'),
            'us_trade_balance': from_fred(fred.get('BOPGSTB'), 'BOPGSTB', 'M'),
        },
        'credit_cycle': {
            'credit_to_gdp': from_bis_cache(bis_total, 'US', 'crédit total au secteur privé non financier (% PIB)'),
            'credit_gap': from_bis_cache(bis_gap, 'US', 'écart crédit/PIB à sa tendance'),
            'bank_credit_growth': from_fred(fred.get('TOTBKCR'), 'TOTBKCR', 'W', yoy_weeks=52),
        },
        'risk_appetite': {
            'vix': from_fred(vix_entry, 'VIXCLS', 'D'),
            'cp_tbill_spread': (measured(cp_point['value'], cp_point['date'], 'D', cp_point['source'], 'DCPF3M-DTB3')
                                if cp_point else absent('écart DCPF3M − DTB3 absent ou de plus de 5 jours')),
            'credit_spread_hy': from_fred(fred.get('BAMLH0A0HYM2'), 'BAMLH0A0HYM2', 'D'),
        },
    }
    # Repères de la configuration, publiés à côté de la mesure (aucune alerte n'en est tirée)
    for group, items in ind.items():
        for name, point in items.items():
            ref = ((thresholds or {}).get(group) or {}).get(name) or {}
            refs = {k: v for k, v in ref.items() if k in ('threshold', 'danger_above', 'threshold_below')}
            if refs:
                point['reference'] = refs
    n = sum(1 for g in ind.values() for p in g.values() if p.get('status') == 'mesuré')
    total = sum(len(g) for g in ind.values())
    return {'success': True, 'indicators': ind, 'measured': n, 'total': total, 'engine_input': False,
            'timestamp': now.isoformat()}


def read_cape_from_shiller(get: Callable, today: date) -> Dict:
    """CAPE de R. Shiller (ie_data.xls, mensuel). Absent si le fichier ou la bibliothèque xlrd manque."""
    import io
    import re
    try:
        import xlrd  # noqa: F401  (lecture des .xls par pandas)
        import pandas as pd
    except ImportError:
        return absent('CAPE : bibliothèque xlrd absente, fichier .xls de R. Shiller non lisible', series='CAPE')
    try:
        page = get('https://shillerdata.com/').text
        m = re.search(r'//img1\.wsimg\.com/[^"\s]+?/ie_data\.xls[^"\s]*', page)
        if not m:
            return absent('CAPE : lien ie_data.xls introuvable sur shillerdata.com', series='CAPE')
        x = pd.read_excel(io.BytesIO(get('https:' + m.group(0)).content), sheet_name='Data', header=7)
        col = next((c for c in x.columns if str(c).strip().upper() == 'CAPE'), None)
        if col is None:
            return absent('CAPE : colonne absente du fichier', series='CAPE')
        last = x.dropna(subset=[col]).iloc[-1]
        y, mth = str(last['Date']).split('.')[0], str(last['Date']).split('.')[1][:2].ljust(2, '0')
        return measured(round(float(last[col]), 2), f'{y}-{mth}-01', 'M', 'R. Shiller (ie_data.xls)', 'CAPE')
    except Exception as e:
        return absent(f'CAPE : {type(e).__name__}: {e}', series='CAPE')
