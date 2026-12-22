"""
Flask/services/report_citations.py
Contrôle automatique des citations d'un rapport (décision du 9 octobre 2026) : chaque phrase qui cite des articles est comparée au
texte de ces articles — celui que le modèle a RÉELLEMENT reçu (titre + extrait), pas l'article entier.

Ce qui est vérifié, et seulement cela : les éléments précis de la phrase, c'est-à-dire
  - les nombres (3,9 %, 102,78, 31 000…) ;
  - les noms propres et sigles (Musalem, Zimbabwe, OMC…) ;
  - à défaut d'élément précis, le vocabulaire partagé avec les sources citées.
Pour chaque phrase suspecte, le contrôle dit POURQUOI :
  number_unsourced   un nombre de la phrase ne figure ni dans les articles cités, ni dans le corpus, ni dans les données de marché
                     ni dans le contexte documentaire : il vient du modèle ;
  misattributed      les éléments précis existent dans le corpus mais pas dans les articles cités (mauvais numéro de renvoi ?) ;
  weak_support       moins d'un tiers des éléments précis se retrouvent dans les articles cités ;
  no_overlap         aucun élément précis, et presque aucun mot en commun avec les articles cités.

Limites assumées : c'est un détecteur d'ALERTES, pas un verdict. Une affirmation abstraite sans nom ni chiffre (« la compétition
géoéconomique est passée des droits de douane aux blocus de ressources ») n'est pas vérifiable par cette méthode ; un nom traduit
(Ormuz / Hormuz) ou un fait situé au-delà de l'extrait reçu peut déclencher une alerte à tort. Rien n'est retiré du rapport :
les alertes vont dans l'archive (`quality.citation_check`) et dans le journal, pour relecture.
"""

import re
import unicodedata
from typing import Dict, List, Optional, Sequence, Set, Tuple

try:
    from Flask.services.report_markdown import DATA_REF, REF_CLOSE, REF_OPEN
    from Flask.services.report_sources import is_fragile
except ImportError:                                                  # exécution depuis le dossier Flask/
    from services.report_markdown import DATA_REF, REF_CLOSE, REF_OPEN
    from services.report_sources import is_fragile

MAX_FLAGGED = 25                       # alertes conservées dans l'archive (les plus graves d'abord)
WEAK_RATIO = 1 / 3
NO_OVERLAP_RATIO = 0.08
MIN_CONTENT_STEMS = 8                  # sous ce nombre de mots significatifs, « aucun recoupement » ne veut rien dire

_MARK = re.compile(re.escape(REF_OPEN) + r'([0-9, ]+)' + re.escape(REF_CLOSE))
_NUMBER = re.compile(r'(?<![\w.])(\d{1,3}(?:[  ,]\d{3}(?!\d))+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)')
_WORD = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ][A-Za-zÀ-ÖØ-öø-ÿ'’-]*")
_SENTENCE_END = re.compile(r'(?<=[.!?])\s+(?=[A-ZÀ-Ý0-9⟦("“\'*\-•])')

_COMMON_CAPS = {
    'the', 'this', 'that', 'these', 'those', 'however', 'while', 'meanwhile', 'conversely', 'consequently', 'furthermore',
    'moreover', 'overall', 'indeed', 'although', 'despite', 'given', 'thus', 'therefore', 'across', 'amid', 'after', 'before',
    'during', 'since', 'with', 'without', 'under', 'over', 'between', 'within', 'many', 'some', 'most', 'several', 'both',
    'each', 'such', 'also', 'still', 'yet', 'then', 'now', 'today', 'cette', 'ces', 'dans', 'pour', 'mais', 'alors', 'ainsi',
    'enfin', 'selon', 'depuis', 'avec', 'sans', 'sous', 'entre', 'dont', 'comme', 'pendant', 'apres', 'avant',
    'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday', 'lundi', 'mardi', 'mercredi', 'jeudi',
    'vendredi', 'samedi', 'dimanche', 'january', 'february', 'march', 'april', 'may', 'june', 'july', 'august', 'september',
    'october', 'november', 'december', 'janvier', 'fevrier', 'mars', 'avril', 'mai', 'juin', 'juillet', 'aout', 'septembre',
    'octobre', 'novembre', 'decembre', 'scenario', 'likelihood', 'horizon', 'indicators', 'impact', 'strategic', 'driving',
    'hypothesis', 'leading', 'basis', 'probabilite', 'justification',
}
_STOP = {
    'which', 'their', 'there', 'would', 'could', 'should', 'about', 'these', 'those', 'while', 'where', 'being', 'other', 'under',
    'between', 'through', 'across', 'amid', 'after', 'before', 'during', 'within', 'without', 'among', 'around', 'against',
    'because', 'since', 'still', 'those', 'dans', 'pour', 'avec', 'sans', 'sous', 'entre', 'cette', 'comme', 'plus', 'moins',
    'aussi', 'leurs', 'depuis', 'selon', 'alors', 'ainsi', 'dont', 'tout', 'tous', 'toute', 'toutes', 'fait', 'faire',
}


def _fold(text: str) -> str:
    return ''.join(c for c in unicodedata.normalize('NFKD', text or '') if not unicodedata.combining(c)).lower()


def _norm_number(raw: str) -> str:
    """'25,121.57' → '25121.57' ; '3,9' → '3.9' ; '31 000' → '31000'."""
    s = raw.replace(' ', '').replace(' ', '')
    if ',' in s and '.' in s:
        s = s.replace(',', '')                                  # virgule des milliers
    elif ',' in s:
        head, _, tail = s.rpartition(',')
        s = head.replace(',', '') + ('.' + tail if len(tail) != 3 else tail)   # « 3,9 » décimal ; « 31,000 » milliers
    return s.strip('.')


def numbers_in(text: str) -> Set[str]:
    return {_norm_number(m.group(1)) for m in _NUMBER.finditer(text or '')}


def _evidence_numbers(text: str) -> Set[str]:
    nums = numbers_in(text)
    extra = set()
    for n in nums:                                              # « 96.31 » est aussi trouvé comme « 96 » dans une source arrondie
        if '.' in n:
            extra.add(n.split('.')[0])
    return nums | extra


def _is_year(n: str) -> bool:
    return n.isdigit() and len(n) == 4 and 1900 <= int(n) <= 2100


def specific_numbers(sentence: str) -> Set[str]:
    """Nombres vérifiables : on écarte les années, les entiers à un chiffre et les énumérations (« 1. », « 3 scénarios »)."""
    out = set()
    sentence = re.sub(r'\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}[/.]\d{1,2}[/.]\d{2,4}\b|\b\d{1,2}:\d{2}\b', ' ', sentence)   # dates, heures
    for n in numbers_in(sentence):
        if not n or _is_year(n):
            continue
        digits = re.sub(r'\D', '', n)
        if len(digits) < 2 and '.' not in n:
            continue
        out.add(n)
    return out


def proper_stems(sentence: str) -> Set[str]:
    """Radicaux (5 lettres) des noms propres et sigles hors début de phrase."""
    stems = set()
    words = list(_WORD.finditer(sentence))
    for i, m in enumerate(words):
        w = _strip_possessive(m.group(0))
        if len(w) < 3:
            continue
        acronym = w.isupper() and len(w) >= 3
        capitalised = w[0].isupper() and not w.isupper()
        if acronym or capitalised:
            f = _fold(w)
            if f in _COMMON_CAPS:
                continue
            stems.add(f[:5])
    return stems


def content_stems(text: str) -> Set[str]:
    return {_fold(w)[:5] for w in (m.group(0) for m in _WORD.finditer(text or '')) if len(w) >= 6 and _fold(w) not in _STOP}


def _strip_possessive(word: str) -> str:
    return re.sub(r"['’]s$", '', word.strip("'’-"))


def stems_of(text: str) -> Set[str]:
    return {_fold(_strip_possessive(m.group(0)))[:5] for m in _WORD.finditer(text or '') if len(m.group(0)) >= 3}


# ── Découpage du texte en phrases portant leurs renvois ──────────────────────

def sentences_with_refs(text: str) -> List[Tuple[str, List[int], bool]]:
    """[(phrase sans renvois, [numéros de renvoi du rapport], renvoie aux données ?)] pour chaque phrase qui cite quelque chose.
    Titres et lignes vides sont ignorés ; une ligne de tableau est une phrase ; un renvoi placé juste après le point
    appartient à la phrase qui précède."""
    out: List[Tuple[str, List[int], bool]] = []
    for line in (text or '').split('\n'):
        raw = line.strip()
        if not raw or raw.startswith('#') or raw.startswith('@@'):
            continue
        # tableaux (calendrier, synthèse) et puces « **Indicateur :** à surveiller » : des recommandations, pas des affirmations
        # appuyées sur une source
        if raw.startswith('|') or re.match(r'^[-*•]\s+\*\*[^*]{2,80}\*\*\s*:', raw) or re.match(r'^[-*•]\s+\*\*[^*]{2,80}:\*\*', raw):
            continue
        parts = _SENTENCE_END.split(raw)
        merged: List[str] = []
        lead = re.compile(r'^\s*(?:(?:' + re.escape(REF_OPEN) + r'[0-9, ]+' + re.escape(REF_CLOSE) + r'|' + re.escape(DATA_REF) + r')\s*)+')
        for part in parts:
            m = lead.match(part) if merged else None
            if m:                                            # « … risk. ⟦3⟧ Next » : le renvoi suit le point, il cite la phrase d'avant
                merged[-1] += ' ' + m.group(0).strip()
                part = part[m.end():]
                if not part.strip(' .,;'):
                    continue
            merged.append(part)
        for sent in merged:
            nums = [int(n) for m in _MARK.finditer(sent) for n in m.group(1).split(',') if n.strip().isdigit()]
            has_data = DATA_REF in sent
            if nums or has_data:
                clean = _MARK.sub('', sent).replace(DATA_REF, '')
                clean = re.sub(r'[*_`>]|^\s*[-•]\s+|\s{2,}', ' ', clean).strip()
                out.append((clean, sorted(set(nums)), has_data))
    return out


# ── Contrôle ─────────────────────────────────────────────────────────────────

def check_citations(text: str, order: Sequence[Tuple[str, int]], articles: Sequence[dict], snapshot_text: str = '',
                    evidence_text: str = '') -> Dict:
    """Résultat : {'checked', 'uncheckable', 'ok', 'flagged': [...], 'by_kind': {...}, 'fragile_only': n, 'source_types': {...}}.
    `order[k-1]` = ('a', numéro d'article du corpus) | ('r', numéro de document) pour le renvoi k du rapport."""
    by_ref = {a['ref']: a for a in articles if 'ref' in a}
    article_text = {ref: f"{a.get('title') or ''} {a.get('content') or ''}" for ref, a in by_ref.items()}
    corpus_numbers = {ref: _evidence_numbers(t) for ref, t in article_text.items()}
    corpus_stems = {ref: stems_of(t) for ref, t in article_text.items()}
    extra_text = f'{snapshot_text} {evidence_text}'
    extra_numbers, extra_stems = _evidence_numbers(extra_text), stems_of(extra_text)
    all_numbers = set().union(*corpus_numbers.values(), extra_numbers) if corpus_numbers else set(extra_numbers)
    # Un nom présent dans une grande part du corpus (« China », « World », « Europe ») ne distingue rien : seuls les noms rares comptent
    doc_freq: Dict[str, int] = {}
    for stems in corpus_stems.values():
        for st in stems:
            doc_freq[st] = doc_freq.get(st, 0) + 1
    max_df = max(2, int(0.10 * len(corpus_stems)))

    result = {'checked': 0, 'uncheckable': 0, 'ok': 0, 'flagged': [], 'by_kind': {}, 'fragile_only': 0, 'source_types': {}}
    for _, (kind, num) in enumerate(order, 1):
        if kind == 'a' and num in by_ref:
            st = by_ref[num].get('source_type') or ''
            if st:
                result['source_types'][st] = result['source_types'].get(st, 0) + 1

    severity = {'number_unsourced': 0, 'misattributed': 1, 'weak_support': 2, 'no_overlap': 3}
    flagged = []
    for sentence, marks, has_data in sentences_with_refs(text):
        cited = [order[m - 1][1] for m in marks if 1 <= m <= len(order) and order[m - 1][0] == 'a' and order[m - 1][1] in by_ref]
        has_rag = any(1 <= m <= len(order) and order[m - 1][0] == 'r' for m in marks)
        if not cited and not has_data and not has_rag:
            continue
        nums = specific_numbers(sentence)
        props = {p for p in proper_stems(sentence) if doc_freq.get(p, 0) <= max_df}
        specifics = len(nums) + len(props)
        c_numbers = set().union(*(corpus_numbers[r] for r in cited)) if cited else set()
        c_stems = set().union(*(corpus_stems[r] for r in cited)) if cited else set()
        # Les chiffres peuvent venir des articles cités OU des données de marché / du contexte documentaire (le prompt l'autorise :
        # « chaque chiffre vient des données, du corpus ou du contexte ») ; les noms, des articles cités (+ données si renvoi [Data] / [R…])
        pool_numbers = c_numbers | extra_numbers
        pool_stems = c_stems | (extra_stems if (has_data or has_rag) else set())

        fragile_only = bool(cited) and all(is_fragile(by_ref[r].get('source_type') or '') for r in cited) and not has_data
        missing_nums = sorted(n for n in nums if n not in pool_numbers and n.split('.')[0] not in pool_numbers)
        missing_props = sorted(p for p in props if p not in pool_stems)
        found = len(nums) - len(missing_nums) + len(props) - len(missing_props)
        reason, suggest = '', []
        if specifics:
            result['checked'] += 1
            unsourced = [n for n in missing_nums if n not in all_numbers and n.split('.')[0] not in all_numbers]
            elsewhere_n = [n for n in missing_nums if n not in unsourced]
            elsewhere_p = {p: [r for r, s in corpus_stems.items() if p in s and r not in cited] for p in missing_props}
            elsewhere_p = {p: refs for p, refs in elsewhere_p.items() if refs}
            if unsourced:
                reason = 'number_unsourced'                       # un nombre qui ne vient de nulle part : le signal le plus fiable
            elif found == 0 and specifics >= 2:
                # rien de précis de la phrase dans les articles cités : mauvais numéro (si ailleurs) ou affirmation du modèle (sinon)
                if elsewhere_n or elsewhere_p:
                    reason = 'misattributed'
                    for refs in elsewhere_p.values():
                        suggest.extend(refs[:2])
                    for n in elsewhere_n:
                        suggest.extend([r for r, s_ in corpus_numbers.items() if n in s_ and r not in cited][:2])
                else:
                    reason = 'weak_support'
            elif specifics >= 4 and found / specifics < WEAK_RATIO:
                reason = 'weak_support'
        else:
            stems = content_stems(sentence)
            if cited and len(stems) >= MIN_CONTENT_STEMS:
                result['checked'] += 1
                overlap = len(stems & c_stems) / len(stems)
                if overlap < NO_OVERLAP_RATIO:
                    reason = 'no_overlap'
            else:
                result['uncheckable'] += 1
                continue
        if fragile_only:
            result['fragile_only'] += 1
        if not reason:
            result['ok'] += 1
            if fragile_only:                                      # exacte mais ne repose que sur des sources fragiles
                flagged.append({'kind': 'fragile_only', 'sentence': sentence[:220], 'refs': marks, 'missing': [], 'suggest': []})
                result['by_kind']['fragile_only'] = result['by_kind'].get('fragile_only', 0) + 1
            continue
        result['by_kind'][reason] = result['by_kind'].get(reason, 0) + 1
        flagged.append({'kind': reason, 'sentence': sentence[:220], 'refs': marks,
                        'missing': (missing_nums + missing_props)[:6],
                        'suggest': [f"{(by_ref[r].get('title') or '')[:80]} — {by_ref[r].get('source') or ''}"
                                    for r in sorted({r for r in suggest})[:3]], 'fragile_only': fragile_only})
    flagged.sort(key=lambda f: severity.get(f['kind'], 9) if f['kind'] in severity else 8)
    result['flagged'] = flagged[:MAX_FLAGGED]
    result['flagged_total'] = len(flagged)
    return result


def summary_line(check: Dict) -> str:
    kinds = ', '.join(f'{k} {v}' for k, v in sorted((check.get('by_kind') or {}).items()))
    return (f"{check.get('checked', 0)} phrases contrôlées, {check.get('flagged_total', 0)} alertes"
            + (f' ({kinds})' if kinds else '') + f", {check.get('uncheckable', 0)} non vérifiables")
