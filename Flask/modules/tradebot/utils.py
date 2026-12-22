"""Helpers partages par les modules Trade-Bot.

Centralise safe_json / safe_float pour eviter la duplication
(anciennement _safe_json dans signal_aggregator, context_builder,
decision_framework, cache_contract).
"""

import json
import re
from typing import Callable, Iterable, Optional


def safe_json(raw) -> Optional[dict]:
    """Parse Redis value (bytes/str/dict/None) en dict/list/scalaire.

    Si la valeur n'est pas du JSON (ex: omega:risk_level:last = 'STABLE'),
    retourne la string brute decodee plutot que None.
    """
    if raw is None:
        return None
    if isinstance(raw, bytes):
        raw = raw.decode('utf-8', errors='replace')
    if isinstance(raw, dict):
        return raw
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        if isinstance(raw, str) and raw.strip():
            return raw
        return None


def safe_float(val, default=None):
    """Conversion float tolerante aux None/strings invalides."""
    if val is None:
        return default
    try:
        return float(val)
    except (ValueError, TypeError):
        return default


def _alternation(words) -> str:
    # Les plus longs d'abord : « crude oil » avant « oil »
    return '|'.join(re.escape(w) for w in sorted(words, key=len, reverse=True))


def keyword_matcher(keywords: Iterable[str]) -> Callable[[str], bool]:
    """Retourne un test « le texte contient un de ces mots-cles » mot a mot.

    L'ancienne recherche par inclusion trouvait « oil » dans « turmoil »,
    « or » dans « production » ou « ia » dans « Russia ». Ici un mot-cle ne
    compte que s'il n'est ni precede ni suivi d'une lettre ou d'un chiffre.
    Les sigles en capitales (BTC, ETH, SOL, BCE, OPEC...) gardent leur casse :
    « SOL » ne doit pas trouver le mot francais « sol ».
    """
    words = {k.strip() for k in keywords if k and k.strip()}
    exact = {w for w in words if w.isupper() and len(w) <= 5}
    loose = words - exact
    patterns = []
    if loose:
        patterns.append(re.compile(r'(?<!\w)(?:' + _alternation(loose) + r')(?!\w)', re.IGNORECASE))
    if exact:
        patterns.append(re.compile(r'(?<!\w)(?:' + _alternation(exact) + r')(?!\w)'))
    return lambda text: bool(text) and any(p.search(text) for p in patterns)
