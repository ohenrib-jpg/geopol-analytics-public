"""
Trade-Bot v2.2 — le système financier mondial vu comme une organisation (Mintzberg, école de la contingence), PR A1.

Cadre (arbitrage du 10 octobre 2026). L'univers financier mondial est un organisme qui répond à la théorie des organisations :
« la structure est liée à la nature de l'environnement, sans l'être de manière mécanique ou déterministe ». Deux principes :
l'AJUSTEMENT (rapport de l'organisation à son environnement) et la COHÉRENCE (fonctionnement interne : la cohérence entre les
sous-systèmes permet la régulation). La limite de la théorie (des groupes aux buts opposés ou changeants) tient mal ici : la
finance obéit à des règles supranationales indépendantes des États, et les flux d'interaction vont surtout du système vers les
groupes, sauf en fin de cycle schumpétérien ou lors d'un événement anthropique qui brise les équilibres (guerre mondiale,
catastrophe climatique).

Sept familles (configurations de Mintzberg transposées) :
    structure simple          le contrat d'échange : titre, ETF, fonds
    bureaucratie mécaniste    les règles des marchés, y compris supranationales
    bureaucratie prof.        les acteurs financiers
    structure divisionnalisée les entreprises
    adhocratie                les coalitions ad hoc d'États (OPEP+, coalitions de sanctions, alliances technologiques)
    organisation de pouvoir   les gouvernements et leurs orientations politiques
    organisation missionnaire les récits et croyances collectives (lecture validée le 14 octobre 2026)

Mesures (bases d'étude, publiées et archivées ; en A1 elles ne changent aucune décision)
1. Profil de couplage (ajustement). Régression HIÉRARCHIQUE des rendements quotidiens de l'actif, entrés dans l'ordre du sens
   principal des flux, du système vers les groupes :
     système           marché mondial (ACWI, à défaut S&P 500), du jour et de la veille (bêta de Dimson, 1979 : les places
                       ne ferment pas à la même heure) ;
     mécaniste         variation du VIX hors marché : le déclencheur des flux réglés (volatilité cible, appels de marge,
                       coupe-circuits) ;
     professionnelle   écart haut rendement / qualité (HYG − LQD), taux à 10 ans, dollar : les conditions que fixent les
                       acteurs financiers ;
     divisionnalisée   ETF du secteur hors marché : la part propre aux entreprises du secteur (actions et ETF seulement).
   Part d'un niveau = gain de R² ajusté à son entrée. Structure simple = 1 − R² : la dynamique propre du contrat.
   Adhocratie, pouvoir et récits n'ont pas de série quotidienne : leur exposition est DÉCLARÉE a priori et marquée comme
   telle, jusqu'à ce que l'archive des observations permette de la mesurer.
2. Indice d'ajustement : R² de la base (depuis 2025) contre R² des 63 dernières séances. Découplage : chute d'au moins 0,25
   d'un ajustement de base d'au moins 0,2.
3. Cohérence interne, à chaque scan : |Σ ω_f v_f| / Σ ω_f |v_f|, où v_f est la lecture moyenne des contributions du moteur v2
   rangées dans la famille f et ω_f la part de couplage de f (mesurée, ou exposition déclarée).
4. Sens des flux, au niveau du système. Sur 104 semaines glissantes et pour chaque secteur SPDR : corrélation (secteur la
   semaine passée, marché cette semaine) moins corrélation (marché la semaine passée, secteur cette semaine). Moyenne > 0 :
   les groupes mènent le système (flux ascendant). Part commune : R² moyen des secteurs sur le marché.
   H1 : le flux descendant domine. H2 : ses inversions accompagnent une fin de cycle schumpétérien ou une rupture
   anthropique. Calculé depuis 1999 (S&P 500 et ETF sectoriels), pour être confronté à l'histoire.

Module pur : ni Redis ni PostgreSQL (lecture et publication : Flask/modules/tradebot/inertia_runner.py).
"""

import math
from datetime import date
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

FAMILIES = {
    'simple': {'label': 'Structure simple', 'finance': "le contrat d'échange : titre, ETF, fonds",
               'rhythm': None, 'measure': 'series'},
    'mecaniste': {'label': 'Bureaucratie mécaniste', 'finance': 'les règles des marchés, y compris supranationales',
                  'rhythm': 21, 'measure': 'series'},
    'professionnelle': {'label': 'Bureaucratie professionnelle', 'finance': 'les acteurs financiers',
                        'rhythm': 42, 'measure': 'series'},
    'divisionnalisee': {'label': 'Structure divisionnalisée', 'finance': 'les entreprises',
                        'rhythm': 63, 'measure': 'series'},
    'adhocratie': {'label': 'Adhocratie', 'finance': "les coalitions ad hoc d'États : OPEP+, sanctions, alliances technologiques",
                   'rhythm': 10, 'measure': 'a_priori'},
    'pouvoir': {'label': 'Organisation de pouvoir', 'finance': 'les gouvernements et leurs orientations politiques',
                'rhythm': 20, 'measure': 'a_priori'},
    'missionnaire': {'label': 'Organisation missionnaire', 'finance': 'les récits et croyances collectives',
                     'rhythm': 3, 'measure': 'a_priori'},
}
SYSTEM = {'label': "Système (l'organisme)", 'finance': 'le marché mondial'}

# Contributions du moteur v2 → famille dont elles sont la lecture
CONTRIBUTION_FAMILY = {
    'technical': 'simple', 'momentum': 'simple',
    'risk_regime': 'mecaniste',
    'real_rates': 'professionnelle', 'real_cost': 'professionnelle',
    'equity_fragility': 'divisionnalisee', 'logistics': 'divisionnalisee', 'supply_concentration': 'divisionnalisee',
    'game_theory': 'adhocratie',
    'geo_exposure': 'pouvoir',
    'news': 'missionnaire',
}

SYSTEM_SYMBOLS = ('ACWI', '^GSPC')          # marché mondial, à défaut S&P 500 (historique long)
FLOW_SYSTEM = '^GSPC'                        # même place que les secteurs SPDR, historique depuis 1998
GROUP_SYMBOLS = ('XLK', 'XLE', 'XLF', 'XLV', 'XLY', 'XLP', 'XLI', 'XLU', 'XLB', 'XLRE', 'XLC')
FACTOR_SYMBOLS = {'vix': '^VIX', 'hyg': 'HYG', 'lqd': 'LQD', 'tnx': '^TNX', 'dxy': 'DX-Y.NYB'}
LEVEL_FACTORS = {'^TNX'}                     # rendement en points : variation, pas logarithme
SECTOR_ETF = {
    'tech': 'XLK', 'semi': 'SMH', 'energy': 'XLE', 'metals': 'XLB', 'rare': 'REMX', 'agri': 'DBA', 'defense': 'ITA',
    'health': 'XLV', 'consumer': 'XLY', 'finance': 'XLF', 'real_estate': 'XLRE', 'telecom': 'XLC', 'industrial': 'XLI',
}
DIVISIONAL_CLASSES = {'stock', 'strategic_stock', 'equity', 'etf', 'etf_sector', 'etf_strategic'}
NEWS_CLASSES = {'equity_index', 'stock', 'strategic_stock', 'etf_sector', 'crypto'}

MIN_OBS = 60
RECENT_SESSIONS = 63
DECOUPLING_DROP = 0.25
MIN_BASE_FIT = 0.2
FLOW_WINDOW = 104
FLOW_MIN_GROUPS = 5
FLOW_Z = 2.0


# ── Séries ────────────────────────────────────────────────────────────────────────────────────────────────────────────────

def returns_by_date(closes: Sequence[Tuple[date, float]], level: bool = False) -> Dict[date, float]:
    """Rendement de chaque séance par rapport à la précédente : logarithmique, ou différence pour un niveau (taux)."""
    out = {}
    for (_, p0), (d1, p1) in zip(closes, closes[1:]):
        if level:
            out[d1] = p1 - p0
        elif p0 > 0 and p1 > 0:
            out[d1] = math.log(p1 / p0)
    return out


def _design(*cols) -> np.ndarray:
    n = len(cols[0]) if cols else 0
    return np.column_stack([np.ones(n)] + [np.asarray(c, dtype=float) for c in cols])


def _fit(y: np.ndarray, cols: List[np.ndarray]) -> Tuple[float, np.ndarray]:
    """(R² ajusté, résidus) de y sur les colonnes, avec constante."""
    X = _design(*cols)
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ beta
    sst = float(((y - y.mean()) ** 2).sum())
    if sst <= 0:
        return 0.0, resid
    r2 = 1.0 - float((resid ** 2).sum()) / sst
    n, k = len(y), X.shape[1] - 1
    adj = 1.0 - (1.0 - r2) * (n - 1) / (n - k - 1) if n - k - 1 > 0 else r2
    return adj, resid


def _resid(y: np.ndarray, x: np.ndarray) -> np.ndarray:
    return _fit(y, [x])[1]


# ── 1. Couplage et 2. ajustement ──────────────────────────────────────────────────────────────────────────────────────────

def coupling(asset: Dict[date, float], factors: Dict[str, Dict[date, float]], sector: Optional[Dict[date, float]] = None,
             start: Optional[date] = None, last_n: Optional[int] = None, min_obs: int = MIN_OBS) -> Optional[dict]:
    """Parts de couplage de l'actif aux niveaux mesurables, ou None si les séances communes manquent.

    factors : {'sys', 'vix', 'hyg', 'lqd', 'tnx', 'dxy'} → {date: rendement}. sector : facteur du secteur (ou None)."""
    needed = ('sys', 'vix', 'hyg', 'lqd', 'tnx', 'dxy')
    if any(not factors.get(k) for k in needed) or not asset:
        return None
    common = set(asset)
    for k in needed:
        common &= set(factors[k])
    if sector:
        common &= set(sector)
    dates = sorted(d for d in common if start is None or d >= start)
    if last_n:
        dates = dates[-(last_n + 1):]
    if len(dates) < min_obs + 1:
        return None
    cur, prev = dates[1:], dates[:-1]
    y = np.array([asset[d] for d in cur])
    s0 = np.array([factors['sys'][d] for d in cur])
    s1 = np.array([factors['sys'][d] for d in prev])          # Dimson : le marché de la séance commune précédente
    mec = _resid(np.array([factors['vix'][d] for d in cur]), s0)
    credit = np.array([factors['hyg'][d] - factors['lqd'][d] for d in cur])
    rates = np.array([factors['tnx'][d] for d in cur])
    dollar = np.array([factors['dxy'][d] for d in cur])
    steps = [('systeme', [s0, s1]), ('mecaniste', [mec]), ('professionnelle', [credit, rates, dollar])]
    if sector:
        steps.append(('divisionnalisee', [_resid(np.array([sector[d] for d in cur]), s0)]))
    shares, cols, reached = {}, [], 0.0
    for name, new in steps:
        cols = cols + new
        adj, _ = _fit(y, cols)
        level = max(reached, adj, 0.0)
        shares[name] = round(level - reached, 4)
        reached = level
    shares['simple'] = round(max(0.0, 1.0 - reached), 4)
    if not sector:
        shares['divisionnalisee'] = None
    return {'n': int(len(y)), 'r2': round(reached, 4), 'shares': shares}


def fit_index(base: Optional[dict], recent: Optional[dict]) -> dict:
    """Ajustement à l'environnement : R² de la base et des 63 dernières séances, et découplage."""
    r2b = base.get('r2') if base else None
    r2r = recent.get('r2') if recent else None
    delta = round(r2r - r2b, 4) if r2b is not None and r2r is not None else None
    return {'r2_base': r2b, 'r2_recent': r2r, 'delta': delta,
            'decoupled': bool(delta is not None and r2b >= MIN_BASE_FIT and delta <= -DECOUPLING_DROP)}


def a_priori_exposure(asset_id: str, cfg: dict, has_fz_sector: bool) -> dict:
    """Exposition DÉCLARÉE aux familles sans série quotidienne, à partir des tables écrites à la main du moteur v2."""
    from Flask.modules.tradebot import engine_v2
    cls = (cfg or {}).get('class', '')
    adhoc = max((abs(w.get(asset_id, 0.0)) for w in engine_v2.SCENARIO_ASSET_DIRECTION.values()), default=0.0)
    geo = abs(engine_v2._sensitivity(asset_id, cls, engine_v2.GEO_EXPOSURE_SIGN_BY_ASSET,
                                     engine_v2.GEO_EXPOSURE_SIGN_BY_CLASS))
    power = max(geo, 0.5 if (cfg or {}).get('country_expo') else 0.0)
    if cls == 'crypto':
        mission = 1.0
    elif cls in NEWS_CLASSES:
        mission = 0.6 if has_fz_sector else 0.4
    else:
        mission = 0.2
    return {'adhocratie': round(adhoc, 3), 'pouvoir': round(power, 3), 'missionnaire': mission}


def dominant(shares: Dict[str, Optional[float]]) -> Tuple[Optional[str], Optional[float]]:
    """Niveau mesuré qui explique la plus grande part des rendements (système compris)."""
    measured = {k: v for k, v in (shares or {}).items() if v is not None}
    if not measured:
        return None, None
    name = max(measured, key=measured.get)
    return name, measured[name]


def structural_rhythm(family: Optional[str], h_star: Optional[int], system_h: Optional[int]) -> Optional[int]:
    """Rythme propre (séances) du niveau dominant : h* pour le contrat lui-même, h* du marché pour le système."""
    if family == 'simple':
        return h_star
    if family == 'systeme':
        return system_h
    return (FAMILIES.get(family) or {}).get('rhythm')


# ── 3. Cohérence interne ──────────────────────────────────────────────────────────────────────────────────────────────────

def family_readings(contributions: Iterable[dict]) -> Dict[str, float]:
    """Lecture de chaque famille : moyenne pondérée des contributions v2 qui en relèvent."""
    num: Dict[str, float] = {}
    den: Dict[str, float] = {}
    for c in contributions or ():
        fam = CONTRIBUTION_FAMILY.get(c.get('key'))
        if fam is None or c.get('value') is None:
            continue
        w = float(c.get('weight') or 1.0)
        num[fam] = num.get(fam, 0.0) + w * float(c['value'])
        den[fam] = den.get(fam, 0.0) + w
    return {f: num[f] / den[f] for f in num if den[f] > 0}


def coherence(contributions: Iterable[dict], weights: Optional[Dict[str, float]] = None) -> Optional[dict]:
    """Accord des familles sur l'actif (0 : elles s'annulent, 1 : toutes dans le même sens). None sans deux familles."""
    readings = family_readings(contributions)
    weights = weights or {}
    active = {f: v for f, v in readings.items() if abs(v) > 1e-9}
    if len(active) < 2:
        return None
    w = {f: max(float(weights.get(f) or 0.0), 0.05) for f in active}      # un plancher : une famille lue compte toujours
    num = abs(sum(w[f] * v for f, v in active.items()))
    den = sum(w[f] * abs(v) for f, v in active.items())
    return {'value': round(num / den, 3) if den else None, 'families': {f: round(v, 3) for f, v in readings.items()}}


# ── 4. Sens des flux ──────────────────────────────────────────────────────────────────────────────────────────────────────

def weekly_closes(closes: Sequence[Tuple[date, float]]) -> Dict[date, float]:
    """Dernière clôture de chaque semaine ISO, datée du vendredi de la semaine."""
    out: Dict[Tuple[int, int], Tuple[date, float]] = {}
    for d, p in closes:
        y, w, _ = d.isocalendar()
        if (y, w) not in out or d > out[(y, w)][0]:
            out[(y, w)] = (d, p)
    return {date.fromisocalendar(y, w, 5): p for (y, w), (_, p) in out.items()}


def weekly_returns(closes: Sequence[Tuple[date, float]]) -> Dict[date, float]:
    weekly = sorted(weekly_closes(closes).items())
    return {d1: math.log(p1 / p0) for (_, p0), (d1, p1) in zip(weekly, weekly[1:]) if p0 > 0 and p1 > 0}


def _nancorr(x: np.ndarray, y: np.ndarray) -> Optional[float]:
    ok = ~(np.isnan(x) | np.isnan(y))
    if ok.sum() < 20:
        return None
    a, b = x[ok], y[ok]
    if a.std() == 0 or b.std() == 0:
        return None
    return float(np.corrcoef(a, b)[0, 1])


def flow_series(system: Dict[date, float], groups: Dict[str, Dict[date, float]], window: int = FLOW_WINDOW,
                min_groups: int = FLOW_MIN_GROUPS) -> List[dict]:
    """Série hebdomadaire glissante : part commune (R² moyen des groupes sur le système) et asymétrie d'avance-retard
    (moyenne sur les groupes de corr(groupe semaine passée, système) − corr(système semaine passée, groupe))."""
    weeks = sorted(system)
    if len(weeks) < window + 1:
        return []
    names = sorted(groups)
    s = np.array([system[w] for w in weeks])
    g = np.array([[groups[n].get(w, np.nan) for n in names] for w in weeks]) if names else np.empty((len(weeks), 0))
    out = []
    for end in range(window, len(weeks)):
        lo = end - window + 1
        s_now, s_prev = s[lo:end + 1], s[lo - 1:end]
        commons, asyms = [], []
        for j in range(len(names)):
            g_now, g_prev = g[lo:end + 1, j], g[lo - 1:end, j]
            c = _nancorr(g_now, s_now)
            lead = _nancorr(g_prev, s_now)          # le groupe mène le système
            lag = _nancorr(s_prev, g_now)           # le système mène le groupe
            if c is None or lead is None or lag is None:
                continue
            commons.append(c * c)
            asyms.append(lead - lag)
        if len(asyms) >= min_groups:
            out.append({'week': weeks[end].isoformat(), 'common': round(float(np.mean(commons)), 4),
                        'asym': round(float(np.mean(asyms)), 4), 'groups': len(asyms)})
    return out


def flow_regime(series: List[dict], window: int = FLOW_WINDOW, z_limit: float = FLOW_Z) -> dict:
    """Régime actuel du sens des flux, statistiques pour H1 et épisodes d'inversion pour H2."""
    if len(series) < 52:
        return {'regime': 'indetermine', 'points': len(series)}
    asym = np.array([p['asym'] for p in series])
    common = np.array([p['common'] for p in series])
    mean, sd = float(asym.mean()), float(asym.std())
    z = [(a - mean) / sd if sd > 0 else 0.0 for a in asym]
    episodes, cur = [], None
    for p, zi in zip(series, z):
        if zi >= z_limit:
            if cur is None:
                cur = {'start': p['week'], 'end': p['week'], 'peak_z': zi, 'peak_week': p['week']}
            else:
                cur['end'] = p['week']
                if zi > cur['peak_z']:
                    cur.update(peak_z=zi, peak_week=p['week'])
        elif cur is not None:
            episodes.append(cur)
            cur = None
    if cur is not None:
        episodes.append(cur)
    n_indep = max(1.0, len(series) / window)               # fenêtres sans recouvrement
    latest = series[-1]
    return {
        'regime': 'ascendant' if z[-1] >= z_limit else 'descendant',
        'week': latest['week'], 'asym': latest['asym'], 'z': round(z[-1], 2), 'common': latest['common'],
        'common_percentile': round(float((common <= latest['common']).mean()), 3),
        'points': len(series), 'since': series[0]['week'],
        'h1': {'share_descending': round(float((asym < 0).mean()), 3), 'mean_asym': round(mean, 4),
               't_indep': round(mean / sd * math.sqrt(n_indep), 2) if sd > 0 else None, 'windows_indep': round(n_indep, 1)},
        'episodes': [{**e, 'peak_z': round(e['peak_z'], 2)} for e in episodes],
    }
