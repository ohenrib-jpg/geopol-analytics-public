"""
Flask/lib/personalities.py
Personnalités inscrites au Politico-Meter (`pm_personalities`), lues pour situer un article dont le titre ne nomme aucun lieu
mais une personnalité (décision de l'auteur du 29/11/2026, addendum 129). Limite assumée par l'auteur : seules les
personnalités inscrites sont lues ; une personnalité inscrite sous un bloc (« EU ») ne désigne aucun pays.

Règles :
- la correspondance est celle du Politico-Meter (`politico_meter.service._compile_keyword`) : mots entiers pour un mot-clé
  en ASCII, sous-chaîne pour les autres (« Путин » dans « Путина ») ;
- un mot-clé en alphabet latin (accents compris) doit porter ses majuscules dans le texte, telles qu'inscrites ou en
  capitales (décision de l'auteur du 30/11/2026, addendum 130) : un nom propre s'écrit avec sa majuscule, un mot commun
  non (« a narwhal tusk », « il prezzo dei meloni », « el príncipe rubio »). Exception : un mot-clé lu en sous-chaîne
  (accentué) compte aussi en minuscules au début d'un mot dérivé, qui désigne la personnalité ou son mouvement
  (« mélenchoniste », décision de l'auteur du 01/12/2026, addendum 131). Les mots-clés en d'autres alphabets restent lus
  comme au Politico-Meter. La reconnaissance propre au Politico-Meter est inchangée ;
- seules les personnalités actives (`enabled`) d'un pays que le dictionnaire des lieux connaît comptent (pas un bloc) ;
- un registre illisible (base absente, table manquante, erreur) le dit dans le journal et ne désigne rien ; il est relu au
  plus une fois par heure.
"""

import json
import logging
import os
import re
import time
import unicodedata
from typing import List, Optional, Set, Tuple

logger = logging.getLogger(__name__)

REFRESH_SECONDS = 3600
_ISO = re.compile(r'^[A-Z]{2}$')
_STATE: dict = {'loaded_at': None, 'entries': None, 'error': None}


def _keywords(raw) -> List[str]:
    if isinstance(raw, list):
        return [k for k in raw if isinstance(k, str)]
    text = (raw or '').strip()
    if text.startswith('['):
        try:
            return [k for k in json.loads(text) if isinstance(k, str)]
        except ValueError:
            return []
    return [k.strip() for k in text.split(',') if k.strip()]


def _latin_script(word: str) -> bool:
    """Toutes les lettres du mot-clé sont latines (« Mélenchon », « Erdoğan » ; pas « Путин » ni « 习近平 »)."""
    letters = [c for c in word if c.isalpha()]
    return bool(letters) and all('LATIN' in unicodedata.name(c, '') for c in letters)


def _carries_capitals(keyword: str, found: str) -> bool:
    """Le texte trouvé porte chaque majuscule du mot-clé (« Tusk », « TUSK », pas « tusk ») ; un mot-clé inscrit sans
    majuscule doit en porter une à son initiale."""
    capitals = [i for i, c in enumerate(keyword) if c.isupper()]
    if not capitals or len(found) != len(keyword):
        return found[:1].isupper()
    return all(found[i].isupper() for i in capitals)


class _Keyword:
    """Mot-clé compilé comme au Politico-Meter (insensible à la casse), puis, en alphabet latin, tenu à ses majuscules."""

    def __init__(self, keyword: str):
        from Flask.modules.politico_meter.service import _NON_LATIN_RE, _compile_keyword
        self.keyword = keyword
        self.pattern = _compile_keyword(keyword)
        self.cased = _latin_script(keyword)
        self.substring = bool(_NON_LATIN_RE.search(keyword))       # lu en sous-chaîne par le Politico-Meter

    def search(self, text: str) -> bool:
        if not self.cased:
            return self.pattern.search(text) is not None
        for m in self.pattern.finditer(text):
            if _carries_capitals(self.keyword, m.group(0)):
                return True
            if self.substring and text[m.end():m.end() + 1].isalpha():
                return True                                         # mot dérivé : « mélenchoniste »
        return False


def compile_entries(rows) -> List[Tuple[object, str, str]]:
    """[(motif, code pays, nom)] des personnalités actives d'un pays ISO. `rows` : dicts `country_code`, `name`,
    `keywords`, `enabled`."""
    from Flask.lib import omega_zones
    states = set(omega_zones._all_codes(omega_zones._country_index(None)))
    out = []
    for row in rows:
        code = (row.get('country_code') or '').strip().upper()
        if not row.get('enabled', True) or not _ISO.match(code) or code not in states:
            continue                                        # bloc (« EU ») ou code inconnu : aucun pays
        for word in {row.get('name') or ''} | set(_keywords(row.get('keywords'))):
            word = word.strip()
            if len(word) >= 3:
                out.append((_Keyword(word), code, row.get('name') or word))
    return out


def _read_registry() -> List[dict]:
    url = os.environ.get('DATABASE_URL', '')
    if not url:
        raise RuntimeError('DATABASE_URL absent')
    import psycopg2
    conn = psycopg2.connect(url)
    try:
        cur = conn.cursor()
        cur.execute("SELECT country_code, name, keywords, enabled FROM pm_personalities")
        return [{'country_code': c, 'name': n, 'keywords': k, 'enabled': e} for c, n, k, e in cur.fetchall()]
    finally:
        conn.close()


def entries() -> List[Tuple[object, str, str]]:
    """Personnalités compilées, relues au plus une fois par heure ; [] si le registre est illisible (et le journal le dit)."""
    now = time.monotonic()
    if _STATE['entries'] is not None and _STATE['loaded_at'] is not None and now - _STATE['loaded_at'] < REFRESH_SECONDS:
        return _STATE['entries']
    try:
        _STATE.update(entries=compile_entries(_read_registry()), error=None)
    except Exception as exc:
        if _STATE['error'] is None:
            logger.warning('[PERSONNALITÉS] registre du Politico-Meter illisible : %s', exc)
        _STATE.update(entries=[], error=f'{type(exc).__name__}: {exc}'[:200])
    _STATE['loaded_at'] = now
    return _STATE['entries']


def set_entries(rows: Optional[list]) -> None:
    """Pose le registre (tests, ou chargement par l'appelant) ; None le fera relire."""
    if rows is None:
        _STATE.update(entries=None, loaded_at=None, error=None)
    else:
        _STATE.update(entries=compile_entries(rows), loaded_at=time.monotonic(), error=None)


def countries_named(text: str) -> Set[str]:
    """Pays des personnalités inscrites que nomme `text`."""
    if not text:
        return set()
    return {code for pattern, code, _name in entries() if pattern.search(text)}
