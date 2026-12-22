"""
Détecteur de vague de marché (décisions de l'auteur du 11/11/2026, addendum 105) : publié en OBSERVATION seulement.

Règle (fixée avant tout calcul) :
- Par indice (S&P 500 `^GSPC`, MSCI ACWI `ACWI`, clôtures de l'archive des prix), à chaque séance close :
  « haussier » si la clôture est au-dessus de sa moyenne de 200 séances ET que cette moyenne monte (au-dessus de sa
  valeur de SLOPE_SESSIONS séances plus tôt) ; « baissier » dans le cas symétrique ; « neutre » sinon. Moins de
  200 + SLOPE_SESSIONS séances : aucun état (absent, pas neutre).
- Confirmation : l'état déclaré d'un indice ne change que lorsque l'état brut tient CONFIRM séances de suite (5 en profil
  « équilibre » ou « prudent », 3 en profil « offensif », décision de l'auteur : sortir d'une vague plus vite qu'on n'y
  entre). Avant la première confirmation, l'état déclaré est absent.
- Vague : « haussiere » si les deux indices sont déclarés haussiers le même jour, « baissiere » s'ils sont tous deux
  baissiers, « aucune » sinon ; absente si l'un des deux n'a pas d'état ce jour-là. Seuls les jours cotés par les deux
  indices comptent (les calendriers diffèrent).

Vagues sectorielles (décisions de l'auteur du 11/11/2026, addendum 106) : le même détecteur sur un fonds sectoriel
seul (SOXX pour la chaîne des semi-conducteurs), publié à côté de la vague du marché. Une fois validée, la vague d'un
secteur REMPLACERA celle du marché pour les actifs de sa chaîne (un secteur peut porter sa propre vague contre le
marché) ; l'appartenance à la chaîne est la référence sourcée `fluxStrategiques/materials/chain_members.py`
(addendum 107). Rien de cela n'agit avant validation.

Le détecteur ne bascule aucun profil : la bascule reste un geste de l'administrateur (profiles.py) tant que la validation
sur l'archive (wave_study.py, protocole de l'addendum 105) et une décision datée de l'auteur ne l'ont pas changé.
"""

import json
import logging
from datetime import datetime, timezone
from typing import Dict, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

SOURCE = 'prices:yfinance'
INDICES = ('^GSPC', 'ACWI')
SECTOR_FUNDS = {'semi': 'SOXX'}     # secteur → fonds dont la vague est mesurée seule (observation)
SINGLE_STATES = {'haussier': 'haussiere', 'baissier': 'baissiere', 'neutre': 'aucune'}
SMA_SESSIONS = 200
SLOPE_SESSIONS = 20          # « la moyenne monte » : au-dessus de sa valeur de 20 séances plus tôt (à valider)
CONFIRM = {'prudent': 5, 'equilibre': 5, 'offensif': 3}
REDIS_KEY = 'tradebot:market_wave'
HISTORY_KEY = 'tradebot:market_wave:history'
HISTORY_POINTS = 400
REDIS_TTL = 3 * 86400        # une publication quotidienne ; trois jours sans passage : la clé s'éteint


def raw_states(closes: Sequence[Tuple[object, float]]) -> List[Tuple[object, Optional[str]]]:
    """[(jour, 'haussier' | 'baissier' | 'neutre' | None)] : état brut de chaque séance (None faute d'historique)."""
    out, window, total, smas = [], [], 0.0, []
    for day, close in closes:
        window.append(close)
        total += close
        if len(window) > SMA_SESSIONS:
            total -= window.pop(0)
        sma = total / SMA_SESSIONS if len(window) == SMA_SESSIONS else None
        smas.append(sma)
        past = smas[-1 - SLOPE_SESSIONS] if len(smas) > SLOPE_SESSIONS else None
        if sma is None or past is None:
            out.append((day, None))
        elif close > sma and sma > past:
            out.append((day, 'haussier'))
        elif close < sma and sma < past:
            out.append((day, 'baissier'))
        else:
            out.append((day, 'neutre'))
    return out


def declared_states(raw: Sequence[Tuple[object, Optional[str]]], confirm: int) -> List[Tuple[object, Optional[str]]]:
    """[(jour, état déclaré)] : un état brut n'est déclaré qu'après `confirm` séances de suite."""
    out, declared, candidate, run = [], None, None, 0
    for day, state in raw:
        if state is None:
            candidate, run = None, 0
        elif state == candidate:
            run += 1
        else:
            candidate, run = state, 1
        if candidate is not None and run >= confirm and candidate != declared:
            declared = candidate
        out.append((day, declared))
    return out


def combine(a: Dict[object, Optional[str]], b: Dict[object, Optional[str]]) -> List[Tuple[object, Optional[str]]]:
    """Vague des deux indices sur leurs jours communs."""
    out = []
    for day in sorted(set(a) & set(b)):
        sa, sb = a[day], b[day]
        if sa is None or sb is None:
            out.append((day, None))
        elif sa == sb == 'haussier':
            out.append((day, 'haussiere'))
        elif sa == sb == 'baissier':
            out.append((day, 'baissiere'))
        else:
            out.append((day, 'aucune'))
    return out


def wave_series(closes_by_index: Dict[str, Sequence[Tuple[object, float]]], confirm: int) -> dict:
    """{'indices': {indice: [(jour, déclaré)]}, 'wave': [(jour, vague)]}."""
    declared = {idx: declared_states(raw_states(closes), confirm) for idx, closes in closes_by_index.items()}
    a, b = (dict(declared[idx]) for idx in INDICES)
    return {'indices': declared, 'wave': combine(a, b)}


def sector_wave(store, sector: str, confirm: int) -> dict:
    """Vague d'un secteur, lue sur son fonds seul (SECTOR_FUNDS) : état déclaré du jour, ou l'échec dit."""
    fund = SECTOR_FUNDS[sector]
    try:
        closes = store.closes(SOURCE, fund)
    except Exception as e:
        return {'success': False, 'fund': fund, 'reason': f'{fund} illisible dans l\'archive : {e}'}
    if len(closes) < SMA_SESSIONS + SLOPE_SESSIONS:
        return {'success': False, 'fund': fund,
                'reason': f'{fund} : {len(closes)} séance(s), il en faut {SMA_SESSIONS + SLOPE_SESSIONS}'}
    day, state = declared_states(raw_states(closes), confirm)[-1]
    return {'success': True, 'fund': fund, 'as_of': str(day), 'close': closes[-1][1],
            'wave': SINGLE_STATES.get(state) if state else None}


def current(store, profile: str) -> dict:
    """État du jour, lu dans l'archive des prix : vague, état de chaque indice, dernière séance, ou l'échec dit ;
    vagues sectorielles à part (`sectors`), chacune avec son succès ou son échec."""
    confirm = CONFIRM.get(profile, CONFIRM['equilibre'])
    sectors = {sector: sector_wave(store, sector, confirm) for sector in SECTOR_FUNDS}
    reading = _market(store, profile, confirm)
    reading['sectors'] = sectors
    return reading


def _market(store, profile: str, confirm: int) -> dict:
    closes = {}
    for idx in INDICES:
        try:
            closes[idx] = store.closes(SOURCE, idx)
        except Exception as e:
            return {'success': False, 'reason': f'{idx} illisible dans l\'archive : {e}', 'confirm': confirm}
        if len(closes[idx]) < SMA_SESSIONS + SLOPE_SESSIONS:
            return {'success': False, 'reason': f'{idx} : {len(closes[idx])} séance(s), il en faut '
                                                f'{SMA_SESSIONS + SLOPE_SESSIONS}', 'confirm': confirm}
    series = wave_series(closes, confirm)
    if not series['wave']:
        return {'success': False, 'reason': 'aucun jour coté par les deux indices', 'confirm': confirm}
    day, wave = series['wave'][-1]
    return {
        'success': True, 'as_of': str(day), 'wave': wave, 'confirm': confirm, 'profile': profile,
        'indices': {idx: {'as_of': str(series['indices'][idx][-1][0]), 'state': series['indices'][idx][-1][1],
                          'close': closes[idx][-1][1]} for idx in INDICES},
        'observation': True,       # aucune bascule n'en dépend (addendum 105)
    }


def publish(rc, reading: dict, now: Optional[datetime] = None) -> dict:
    """Écrit l'état du jour et l'ajoute à l'historique (un point par jour), archivé par l'archive des séries."""
    point = dict(reading, computed_at=(now or datetime.now(timezone.utc)).isoformat())
    # 'date' : horodatage lu par l'archive des séries (sources.TS_FIELDS) ; la séance mesurée, sinon le jour du calcul
    point['date'] = point.get('as_of') or point['computed_at'][:10]
    rc.setex(REDIS_KEY, REDIS_TTL, json.dumps(point, default=str))
    try:
        history = json.loads(rc.get(HISTORY_KEY) or '[]')
    except (TypeError, ValueError):
        history = []
    history = [h for h in history if h.get('date') != point['date']] + [point]
    rc.set(HISTORY_KEY, json.dumps(history[-HISTORY_POINTS:], default=str))
    return point


def run_and_publish(rc=None, store=None) -> dict:
    from Flask.modules.tradebot import profiles
    if store is None:
        from Flask.modules.archive.store import PgArchiveStore
        store = PgArchiveStore()
    if rc is None:
        from Flask.utils.redis_cache import redis_conn
        rc = redis_conn()
    reading = current(store, profiles.read(rc)['profile'])
    return publish(rc, reading)
