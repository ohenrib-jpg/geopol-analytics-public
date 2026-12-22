"""
Validation des règles conditionnelles et des scénarios personnalisés saisis dans
le Quant-Lab (onglet Game Theory).

Ces données sont écrites dans des fichiers JSON partagés, relues par le solveur et
affichées à tous les visiteurs : tout est borné (identifiants, longueurs, nombre
d'éléments, valeurs numériques) avant d'être enregistré.
"""

import math
import re
from typing import Dict, List

RULE_ID_RE = re.compile(r'^[a-z0-9][a-z0-9_-]{0,47}$')
SCENARIO_ID_RE = RULE_ID_RE
COUNTRY_RE = re.compile(r'^[A-Z]{2,3}$')
ACTOR_ID_RE = re.compile(r'^[a-z][a-z0-9_]{1,23}$')
_CONTROL_RE = re.compile(r'[\x00-\x1f\x7f]')

MAX_KEYWORDS = 30
MAX_CONSEQUENCES = 20
MAX_STRATEGIES = 8
MAX_PAYOFF = 1000.0

RULE_FIELDS = ('trigger', 'trigger_keywords', 'consequences', 'priority', 'notes', 'active')


class DuplicateError(ValueError):
    """Identifiant déjà utilisé (réponse HTTP 409)."""


def _text(value, field: str, max_len: int, min_len: int = 0, multiline: bool = False) -> str:
    if value is None:
        value = ''
    if not isinstance(value, str):
        raise ValueError(f'{field} : texte attendu')
    if multiline:
        value = value.replace('\r\n', '\n')
        value = ''.join(c for c in value if c == '\n' or not _CONTROL_RE.match(c))
    else:
        value = _CONTROL_RE.sub(' ', value)
    value = value.strip()
    if len(value) < min_len:
        raise ValueError(f'{field} : {min_len} caractères minimum')
    if len(value) > max_len:
        raise ValueError(f'{field} : {max_len} caractères maximum')
    return value


def _number(value, field: str, low: float, high: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f'{field} : nombre attendu')
    value = float(value)
    if not math.isfinite(value) or value < low or value > high:
        raise ValueError(f'{field} : valeur entre {low:g} et {high:g} attendue')
    return value


def clean_rule_id(rule_id) -> str:
    if not isinstance(rule_id, str) or not RULE_ID_RE.match(rule_id):
        raise ValueError('Identifiant : lettres minuscules, chiffres, « _ » ou « - » (48 max)')
    return rule_id


def clean_conditional(payload: Dict, partial: bool = False) -> Dict:
    """Règle conditionnelle nettoyée. partial=True : seuls les champs fournis
    (modification d'une règle existante, identifiant exclu)."""
    if not isinstance(payload, dict):
        raise ValueError('Objet JSON attendu')
    out = {}
    if not partial:
        out['rule_id'] = clean_rule_id(payload.get('rule_id'))

    if not partial or 'trigger' in payload:
        out['trigger'] = _text(payload.get('trigger'), 'Déclencheur', 200, min_len=3)

    if not partial or 'trigger_keywords' in payload:
        kws = payload.get('trigger_keywords') or []
        if not isinstance(kws, list) or len(kws) > MAX_KEYWORDS:
            raise ValueError(f'Mots-clés : liste de {MAX_KEYWORDS} éléments maximum')
        cleaned = []
        for kw in kws:
            kw = _text(kw, 'Mot-clé', 60).lower()
            if len(kw) >= 2 and kw not in cleaned:
                cleaned.append(kw)
        out['trigger_keywords'] = cleaned

    if not partial or 'consequences' in payload:
        cons = payload.get('consequences')
        if not isinstance(cons, list) or not cons or len(cons) > MAX_CONSEQUENCES:
            raise ValueError(f'Conséquences : 1 à {MAX_CONSEQUENCES} éléments')
        cleaned = []
        for i, c in enumerate(cons, 1):
            if not isinstance(c, dict):
                raise ValueError(f'Conséquence {i} : objet attendu')
            src = str(c.get('source', '')).strip().upper()
            tgt = str(c.get('target', '')).strip().upper()
            if not COUNTRY_RE.match(src) or not COUNTRY_RE.match(tgt) or src == tgt:
                raise ValueError(f'Conséquence {i} : codes pays de 2 ou 3 lettres, distincts')
            cleaned.append({
                'source': src,
                'target': tgt,
                'weight_delta': round(_number(c.get('weight_delta', 0), f'Conséquence {i} (poids)', -1, 1), 3),
                'description': _text(c.get('description'), f'Conséquence {i} (description)', 200),
            })
        out['consequences'] = cleaned

    if not partial or 'priority' in payload:
        prio = payload.get('priority', 5)
        if isinstance(prio, bool) or not isinstance(prio, int) or not 1 <= prio <= 10:
            raise ValueError('Priorité : entier de 1 à 10')
        out['priority'] = prio

    if not partial or 'notes' in payload:
        out['notes'] = _text(payload.get('notes'), 'Notes', 1000, multiline=True)

    if 'active' in payload:
        if not isinstance(payload['active'], bool):
            raise ValueError('active : booléen attendu')
        out['active'] = payload['active']

    return out


def _actor(config: Dict, key: str) -> Dict:
    actor = config.get(key)
    if not isinstance(actor, dict):
        raise ValueError(f'{key} : objet attendu (id, name, strategies)')
    actor_id = actor.get('id')
    if not isinstance(actor_id, str) or not ACTOR_ID_RE.match(actor_id):
        raise ValueError(f'{key}.id : lettres minuscules et chiffres (2 à 24)')
    strategies = actor.get('strategies')
    if not isinstance(strategies, list) or not 2 <= len(strategies) <= MAX_STRATEGIES:
        raise ValueError(f'{key} : 2 à {MAX_STRATEGIES} stratégies')
    cleaned = [_text(s, f'{key} (stratégie)', 40, min_len=1) for s in strategies]
    if len(set(cleaned)) != len(cleaned):
        raise ValueError(f'{key} : stratégies en double')
    return {
        'id': actor_id,
        'name': _text(actor.get('name'), f'{key}.name', 60, min_len=1),
        'strategies': cleaned,
    }


def clean_custom_scenario(config: Dict) -> Dict:
    if not isinstance(config, dict):
        raise ValueError('Objet JSON attendu')
    sid = config.get('scenario_id')
    if not isinstance(sid, str) or not SCENARIO_ID_RE.match(sid):
        raise ValueError('scenario_id : lettres minuscules, chiffres, « _ » ou « - » (48 max)')
    row, col = _actor(config, 'row_actor'), _actor(config, 'col_actor')
    if row['id'] == col['id']:
        raise ValueError('Les deux acteurs doivent avoir des identifiants différents')

    n_row, n_col = len(row['strategies']), len(col['strategies'])
    matrices = {}
    for mkey in ('payoff_A', 'payoff_B'):
        matrix = config.get(mkey)
        if not isinstance(matrix, list) or len(matrix) != n_row:
            raise ValueError(f'{mkey} doit avoir {n_row} lignes')
        rows: List[List[float]] = []
        for i, line in enumerate(matrix):
            if not isinstance(line, list) or len(line) != n_col:
                raise ValueError(f'{mkey}[{i}] doit avoir {n_col} colonnes')
            rows.append([_number(v, f'{mkey}[{i}][{j}]', -MAX_PAYOFF, MAX_PAYOFF)
                         for j, v in enumerate(line)])
        matrices[mkey] = rows

    return {
        'scenario_id': sid,
        'label': _text(config.get('label') or sid, 'Libellé', 80, min_len=1),
        'row_actor': row,
        'col_actor': col,
        **matrices,
    }
