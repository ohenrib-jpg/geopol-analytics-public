"""Taux souverains en points datés (lot 8 de l'audit fonctionnel, 20/12/2026).

Défaut corrigé : les signaux obligataires (`economic:bonds:signals`, lus par les deux moteurs du Trade-Bot et par OMEGA)
rangeaient chaque taux dans un dictionnaire de nombres, sans date ni fréquence. On y rapprochait ainsi :
- un OAT quotidien (Banque de France) et un Bund MENSUEL (moyenne OCDE via FRED, jusqu'à deux mois de retard) pour le
  spread OAT-Bund ;
- un 10 ans US de FRED et un 10 ans US « cinq séances plus tôt » tiré de Yahoo (^TNX), deux séries différentes, pour le
  momentum ;
- sous le nom « 2 ans US », le rendement du bon à 13 semaines (^IRX) quand FRED manquait.

Règles appliquées ici :
1. Chaque taux est un point daté : valeur, date de l'observation, fréquence (D quotidien, M mensuel), source, série.
2. Sources quotidiennes : FRED DGS2/5/10/30 (Trésor US), Banque de France TEC (OAT, courbe), Bundesbank BBSIS (Bund,
   courbe). Repli Yahoo seulement pour 5, 10 et 30 ans US (^FVX, ^TNX, ^TYX), avec la date de la clôture. Pas de 2 ans
   sans source à deux ans.
3. Un point quotidien de plus de `DAILY_MAX_AGE_DAYS` jours est écarté (publié à part comme périmé, jamais utilisé).
4. Un écart (spread) ne se calcule qu'entre deux points de même fréquence : quotidiens à au plus `PAIR_MAX_GAP_DAYS`
   jours d'écart, mensuels du même mois.
5. Le momentum compare deux observations de la MÊME série, `MOMENTUM_LAG` séances d'écart.
6. Les moyennes mensuelles de l'OCDE (FRED IRLTLT01…M156N) sont publiées à part, avec leur mois. Elles n'entrent ni dans
   les écarts quotidiens ni dans le score de stress ; elles servent aux plafonds souverains d'OMEGA si elles ont moins de
   `MONTHLY_MAX_AGE_DAYS` jours et si aucun point quotidien n'existe pour ce taux (décision de l'auteur du 20/12/2026).

Le TEC 10 de la Banque de France et le 10 ans de la Bundesbank sont des taux à maturité constante dérivés d'une courbe,
pas le rendement d'un emprunt de référence : l'écart OAT-Bund calculé ici est un écart de courbes.
"""

from datetime import date, datetime
from typing import Dict, List, Optional, Tuple

DAILY_MAX_AGE_DAYS = 5
PAIR_MAX_GAP_DAYS = 3
MONTHLY_MAX_AGE_DAYS = 62
MOMENTUM_LAG = 5

FRED_DAILY = {'DGS2': 'us_2y', 'DGS5': 'us_5y', 'DGS10': 'us_10y', 'DGS30': 'us_30y'}
FRED_MONTHLY = {
    'IRLTLT01FRM156N': 'fr_10y', 'IRLTLT01DEM156N': 'de_10y', 'IRLTLT01JPM156N': 'jp_10y',
    'IRLTLT01GBM156N': 'gb_10y', 'IRLTLT01ITM156N': 'it_10y', 'IRLTLT01CAM156N': 'ca_10y',
    'IRLTLT01ESM156N': 'es_10y',
}
# Repli quotidien US. ^IRX (bon du Trésor à 13 semaines) n'est pas un 2 ans : il n'y figure pas.
YAHOO_DAILY = {'^FVX': 'us_5y', '^TNX': 'us_10y', '^TYX': 'us_30y'}

SOURCE_FRED = 'FRED (Trésor US)'
SOURCE_FRED_OECD = 'FRED (OCDE, moyenne mensuelle)'
SOURCE_BDF = 'Banque de France (TEC)'
SOURCE_YAHOO = 'Yahoo Finance'


def make_point(value, obs_date, freq: str, source: str, series: str) -> Optional[Dict]:
    """Point daté, ou None si la valeur ou la date manque (une valeur sans date n'est pas un point)."""
    if value is None or not obs_date:
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    d = _parse(obs_date)
    if d is None:
        return None
    return {'value': v, 'date': d.isoformat(), 'freq': freq, 'source': source, 'series': series}


def _parse(s) -> Optional[date]:
    if isinstance(s, datetime):
        return s.date()
    if isinstance(s, date):
        return s
    try:
        return datetime.strptime(str(s)[:10], '%Y-%m-%d').date()
    except (TypeError, ValueError):
        return None


def age_days(point: Optional[Dict], today: date) -> Optional[int]:
    d = _parse((point or {}).get('date'))
    return (today - d).days if d else None


def _valid_observations(entry) -> List[Tuple[str, float]]:
    """Observations chiffrées d'une série FRED en cache, de la plus récente à la plus ancienne."""
    if not isinstance(entry, dict):
        return []
    obs = []
    for o in entry.get('observations') or []:
        if isinstance(o, dict) and o.get('value') is not None and o.get('date'):
            try:
                obs.append((str(o['date'])[:10], float(o['value'])))
            except (TypeError, ValueError):
                continue
    if not obs and entry.get('latest_value') is not None and entry.get('latest_date'):
        obs = [(str(entry['latest_date'])[:10], float(entry['latest_value']))]
    return sorted(obs, reverse=True)


def _cache_data(cache) -> Dict:
    if not isinstance(cache, dict):
        return {}
    data = cache.get('data', cache)
    return data if isinstance(data, dict) else {}


def fred_daily_points(treasury_cache) -> Tuple[Dict[str, Dict], Optional[Dict]]:
    """Points US quotidiens (FRED DGS*) et, pour le 10 ans, l'observation `MOMENTUM_LAG` séances plus tôt."""
    data = _cache_data(treasury_cache) if (isinstance(treasury_cache, dict) and treasury_cache.get('success')) else {}
    points, prev = {}, None
    for sid, key in FRED_DAILY.items():
        obs = _valid_observations(data.get(sid))
        if not obs:
            continue
        p = make_point(obs[0][1], obs[0][0], 'D', SOURCE_FRED, sid)
        if p:
            points[key] = p
            if key == 'us_10y' and len(obs) > MOMENTUM_LAG:
                prev = make_point(obs[MOMENTUM_LAG][1], obs[MOMENTUM_LAG][0], 'D', SOURCE_FRED, sid)
    return points, prev


def yahoo_daily_points(closes_by_ticker: Dict[str, List[Tuple[str, float]]],
                       wanted: List[str]) -> Tuple[Dict[str, Dict], Optional[Dict]]:
    """Repli Yahoo pour les clés `wanted` : dernière clôture datée ; pour ^TNX, la clôture `MOMENTUM_LAG` séances plus tôt.
    `closes_by_ticker` : {ticker: [(date ISO, clôture), …]} dans l'ordre chronologique."""
    points, prev = {}, None
    for ticker, key in YAHOO_DAILY.items():
        if key not in wanted:
            continue
        closes = [(d, c) for d, c in (closes_by_ticker.get(ticker) or []) if c is not None]
        if not closes:
            continue
        p = make_point(closes[-1][1], closes[-1][0], 'D', SOURCE_YAHOO, ticker)
        if p:
            points[key] = p
            if key == 'us_10y' and len(closes) > MOMENTUM_LAG:
                d, c = closes[-1 - MOMENTUM_LAG]
                prev = make_point(c, d, 'D', SOURCE_YAHOO, ticker)
    return points, prev


def tec_points(tec: Optional[Dict]) -> Dict[str, Dict]:
    """Courbe TEC de la Banque de France ({'fr_10y': {'value', 'date'}, …}) en points quotidiens."""
    out = {}
    for key, info in (tec or {}).items():
        if isinstance(info, dict):
            p = make_point(info.get('value'), info.get('date'), 'D', SOURCE_BDF, f'TEC {key[3:].upper()}')
            if p:
                out[key] = p
    return out


def bund_point(res: Optional[Dict]) -> Optional[Dict]:
    if not isinstance(res, dict) or not res.get('success'):
        return None
    return make_point(res.get('value'), res.get('date'), 'D', res.get('source') or 'Deutsche Bundesbank',
                      res.get('series') or 'BBSIS')


def monthly_points(*caches) -> Dict[str, Dict]:
    """Moyennes mensuelles OCDE (FRED) lues dans les caches donnés, premier cache prioritaire."""
    out = {}
    for cache in caches:
        data = _cache_data(cache)
        for sid, key in FRED_MONTHLY.items():
            if key in out:
                continue
            obs = _valid_observations(data.get(sid))
            if obs:
                p = make_point(obs[0][1], obs[0][0], 'M', SOURCE_FRED_OECD, sid)
                if p:
                    out[key] = p
    return out


def split_fresh(points: Dict[str, Dict], today: date,
                max_age: int = DAILY_MAX_AGE_DAYS) -> Tuple[Dict[str, Dict], List[Dict]]:
    """Points quotidiens utilisables (âge <= max_age) et liste des points écartés (périmés), publiée telle quelle."""
    fresh, stale = {}, []
    for key, p in points.items():
        a = age_days(p, today)
        if a is not None and 0 <= a <= max_age:
            fresh[key] = p
        else:
            stale.append({'key': key, **p, 'age_days': a})
    return fresh, stale


def pair_ok(a: Optional[Dict], b: Optional[Dict]) -> bool:
    """Deux points comparables : même fréquence ; quotidiens à <= PAIR_MAX_GAP_DAYS jours, mensuels du même mois."""
    if not a or not b or a.get('freq') != b.get('freq'):
        return False
    da, db = _parse(a.get('date')), _parse(b.get('date'))
    if da is None or db is None:
        return False
    if a['freq'] == 'M':
        return (da.year, da.month) == (db.year, db.month)
    return abs((da - db).days) <= PAIR_MAX_GAP_DAYS


def spread_bps(a: Optional[Dict], b: Optional[Dict]) -> Optional[float]:
    """Écart a − b en points de base, ou None si les deux points ne sont pas comparables."""
    if not pair_ok(a, b):
        return None
    return round((a['value'] - b['value']) * 100, 1)


def flat_values(points: Dict[str, Dict]) -> Dict[str, float]:
    return {k: p['value'] for k, p in points.items()}


def ceiling_levels(daily: Dict[str, Dict], monthly: Dict[str, Dict], today: date,
                   max_age: int = MONTHLY_MAX_AGE_DAYS) -> Dict[str, Dict]:
    """Niveaux pour les plafonds souverains : point quotidien frais, sinon moyenne mensuelle de moins de max_age jours."""
    out = dict(daily)
    for key, p in monthly.items():
        a = age_days(p, today)
        if key not in out and a is not None and 0 <= a <= max_age:
            out[key] = p
    return out
