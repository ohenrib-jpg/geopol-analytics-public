"""
Flask/lib/russian.py — formes de base des mots russes (décision de l'auteur du 23/11/2026, addendum 115).

Un titre russe décline ses noms : « удары по Киеву », « войне на Украине », « российские войска ». Les noms de pays, de
lieux et les mots-clés russes sont donc comparés sur la forme de base de chaque mot (lemme), donnée par pymorphy3
(analyseur morphologique du russe, licence MIT, dictionnaire OpenCorpora) : « Украине » → « украина », « ударов » →
« удар ». Essai du 23/11/2026 : les cas des noms de pays et des mots de conflit tombent juste ; environ 14 000 mots par
seconde, et chaque mot n'est analysé qu'une fois (cache).

Sans pymorphy3, le russe n'est pas lu (le journal le dit) : aucune valeur n'est devinée.
"""

import logging
import re
from functools import lru_cache
from typing import List, Optional, Tuple

logger = logging.getLogger(__name__)

_WORD = re.compile(r"[0-9A-Za-zА-Яа-яЁё]+")
_CYRILLIC = re.compile(r"[А-Яа-яЁё]")
_STATE = {}


def analyzer():
    """L'analyseur pymorphy3, ou None s'il n'est pas installé (une seule tentative par processus)."""
    if 'morph' not in _STATE:
        try:
            import pymorphy3
            _STATE['morph'] = pymorphy3.MorphAnalyzer()
        except Exception as e:                              # dépendance absente : le russe n'est pas lu
            logger.warning('[RUSSIAN] pymorphy3 indisponible, le russe n\'est pas lu : %s', e)
            _STATE['morph'] = None
    return _STATE['morph']


def available() -> bool:
    return analyzer() is not None


def has_cyrillic(text: Optional[str]) -> bool:
    return bool(_CYRILLIC.search(text or ''))


@lru_cache(maxsize=200_000)
def lemma(word: str, geo: bool = False) -> str:
    """Forme de base d'un mot russe, en minuscules ; un mot latin ou un nombre est rendu tel quel, en minuscules.
    `geo` : préférer la lecture comme nom géographique quand pymorphy3 en propose une (« Львов » est la ville, pas le
    génitif pluriel de « лев » ; « Газа » est Gaza, pas le génitif de « газ ») ; sinon la lecture la plus probable."""
    low = word.lower()
    if not _CYRILLIC.search(low):
        return low
    morph = analyzer()
    if morph is None:
        return low
    parses = morph.parse(low)
    if geo:
        for p in parses:
            if 'Geox' in p.tag:
                return p.normal_form
    return parses[0].normal_form


_SENTENCE_END = re.compile(r'[.!?:;«»"“”—–-]\s*$')

# Mots d'attaque (décisions de l'auteur du 24/11/2026, addendum 116), en formes de base. Un adjectif national juste devant
# un nom d'attaque (« российских ударов ») ou un nom de pays juste devant un verbe d'attaque (« Украина атаковала »)
# désigne l'acteur armé, jamais le lieu de l'action.
ATTACK_NOUNS = ['удар', 'атака', 'обстрел', 'нападение', 'наступление', 'штурм', 'бомбардировка']
ATTACK_VERBS = ['атаковать', 'обстрелять', 'обстреливать', 'ударить', 'бомбить', 'разбомбить', 'штурмовать']
STRIKE_VERBS = ['нанести', 'наносить']                     # seulement suivis de « удар » (« нанесла новый удар »)
# Acteurs armés dont la nationalité ne situe pas (addendum 116) : « украинские беспилотники атаковали Краснодарский
# край », « ВС России ударили по … на Украине », « штурм позиции российскими подразделениями » (mesures du 24/11/2026 :
# situés en Ukraine, en Russie)
ARMED_NOUNS = ['беспилотник', 'дрон', 'БПЛА', 'войска', 'армия', 'ВС', 'силы', 'военные', 'солдат', 'военнослужащий',
               'флот', 'авиация', 'ракета', 'ВСУ', 'подразделение', 'боец',
               # navires de guerre (mesure du 26/11/2026 : « российский корвет » situait en Russie une frappe à Benghazi)
               'корвет', 'корабль', 'фрегат', 'подлодка', 'крейсер', 'эсминец']
_KEYS = {}


def keys(name: str) -> frozenset:
    """Formes de base d'une des listes ci-dessus (calculées une fois)."""
    if name not in _KEYS:
        _KEYS[name] = frozenset(lemmatize(w)[0] for w in globals()[name])
    return _KEYS[name]


def finite_verb(word: str) -> bool:
    """Le mot peut-il être un verbe conjugué au passé ou au présent ? « атаковала », « атакует » : oui ; l'infinitif
    (« пригрозил ударить », « могут нанести ») et le futur (« Иран ударит по базам … если », « закрытие границы
    ударит по городу ») disent une menace, une hypothèse ou une image, pas un acte (mesure du 24/11/2026) : non."""
    morph = analyzer()
    if morph is None:
        return False
    return any(p.tag.POS == 'VERB' and 'futr' not in p.tag for p in morph.parse(word.lower()))


def attacker_role(words: list, start: int, end: int) -> bool:
    """Les mots `words[start:end]` (selon `tokens`), un pays ou une capitale, sont-ils le sujet d'un verbe d'attaque
    conjugué qui les suit (« Украина атаковала », « Россия нанесла новый удар »), seuls ou après un acteur armé
    (« ВС России ударили ») ? Non s'ils ne peuvent pas être sujet (« переговоры с Россией ударили по Каллас », « под
    Киевом ударило ») ou si le verbe est à l'infinitif ou au futur (« пригрозил ударить »)."""
    if end >= len(words):
        return False
    armed = start >= 1 and words[start - 1][0] in keys('ARMED_NOUNS')     # « ВС России ударили », « армия Израиля »
    if not armed and not all(may_be_subject(w) for _l, _c, w in words[start:end]):
        return False
    verb, _cap, raw = words[end]
    if verb in keys('ATTACK_VERBS'):
        return finite_verb(raw)
    if verb in keys('STRIKE_VERBS') and 'удар' in [w for w, _c, _r in words[end + 1:end + 4]]:
        return finite_verb(raw)
    return False


_OPENING_QUOTES = ('«', '"', '„', '“', "'")


def _scan(text: Optional[str], names: bool = False):
    from Flask.lib.omega_zones import _norm
    raw = text or ''
    for m in _WORD.finditer(raw):
        w = m.group(0)
        before = raw[:m.start()]
        initial = not before.strip() or bool(_SENTENCE_END.search(before))
        n = _norm(lemma(w, names or (w[:1].isupper() and not initial)))
        quoted = before.rstrip()[-1:] in _OPENING_QUOTES
        for part in n.split():
            yield part, w[:1].isupper(), w, (initial, quoted)


def tokens(text: Optional[str], names: bool = False) -> List[Tuple[str, bool, str]]:
    """Mots d'un texte : (forme de base normalisée comme `omega_zones._norm`, majuscule dans le texte, mot d'origine).
    Un mot à majuscule prend sa lecture géographique, sauf en tête de phrase, où la majuscule est grammaticale
    (« Газа не будет » : « il n'y aura pas de gaz ») ; `names` : le texte est un nom propre (tables de lieux)."""
    return [(part, cap, w) for part, cap, w, _i in _scan(text, names)]


def initials(text: Optional[str]) -> List[bool]:
    """Pour chaque mot de `tokens(text)` : est-il en tête de phrase ? (« Орёл » en tête peut être l'aigle.)"""
    return [i[0] for _p, _c, _w, i in _scan(text)]


def quoted(text: Optional[str]) -> List[bool]:
    """Pour chaque mot de `tokens(text)` : suit-il un guillemet ouvrant ? (« «Азов» » : un nom d'unité, de navire, de
    club, pas un lieu.)"""
    return [i[1] for _p, _c, _w, i in _scan(text)]


def lemmatize(text: Optional[str], names: bool = False) -> Tuple[str, List[bool]]:
    """(texte de formes de base, normalisé comme `omega_zones._norm`, et pour chaque mot : s'il porte une majuscule
    dans le texte). Le nombre de mots est conservé, pour que la majuscule d'un nom se lise à sa place (`tokens`)."""
    words = tokens(text, names)
    return ' '.join(w for w, _c, _r in words), [c for _w, c, _r in words]


def may_be_subject(word: str) -> bool:
    """Le mot peut-il être au nominatif (sujet) ? « Украина », « Киев », « США » : oui ; « Украину » : non. Sans
    pymorphy3 : oui (le doute ne situe pas)."""
    morph = analyzer()
    if morph is None or not _CYRILLIC.search(word):
        return True
    return any('nomn' in p.tag for p in morph.parse(word.lower()))
