"""
Flask/modules/relations/un_parse.py
Lecture des documents officiels du Conseil de sécurité de l'ONU (texte déjà extrait des PDF, aucun réseau) :
- une RÉSOLUTION (`S/RES/2828 (2026)`) : numéro, date, séance, pays visés, mesures décidées ;
- un COMPTE RENDU DE SÉANCE (`S/PV.10220`) : les votes par État (« In favour / Against / Abstaining »), le sort du projet
  (adopté, rejeté faute de voix, veto d'un membre permanent), le titre du point de l'ordre du jour.

Principes (même discipline que les parseurs d'avis) : ce qui n'est pas reconnu n'est jamais deviné. Un nom d'État non
reconnu dans une liste de votes est rendu à part (`unmapped`), jamais attribué ; un pays visé n'est retenu que s'il est
nommé assez souvent pour ne pas être une mention incidente, sinon la cible est « * » (résolution thématique).
Les lectures sont des heuristiques sur du texte libre : les mesures (`flags`) disent ce que le texte contient, pas une
qualification juridique.
"""

import re
from collections import Counter
from datetime import date
from typing import Dict, List, Optional, Tuple

from Flask.modules.relations import countries as C
from Flask.modules.relations.un_names import find_states, un_country

P5 = ('CN', 'FR', 'GB', 'RU', 'US')

# Sigles de pays, lus en majuscules seulement (« CAR » n'est pas « car »)
ABBREVIATIONS = {'DRC': 'CD', 'CAR': 'CF'}
# Missions et opérations : leur nom dit le pays (un mandat de la FINUL est une décision sur le Liban)
MISSIONS = {
    'UNIFIL': ('LB',), 'UNDOF': ('IL', 'SY'), 'UNMISS': ('SS',), 'UNISFA': ('SD', 'SS'), 'UNFICYP': ('CY',),
    'MINUSCA': ('CF',), 'MONUSCO': ('CD',), 'UNSOM': ('SO',), 'UNTMIS': ('SO',), 'UNAMA': ('AF',), 'UNSMIL': ('LY',),
    'UNMHA': ('YE',), 'MINURSO': ('EH',), 'EUFOR': ('BA',), 'UNAMI': ('IQ',), 'UNMIK': ('XK',), 'UNITAMS': ('SD',),
    'BINUH': ('HT',), 'UNMOGIP': ('IN', 'PK'), 'UNVMC': ('CO',), 'MINUSMA': ('ML',), 'UNOWAS': ('SN',),
}
# Noms que la table générale ne connaît pas (territoires et usages de l'ONU)
_EXTRA = {'western sahara': 'EH', 'gaza': 'PS', 'occupied palestinian territory': 'PS'}

MIN_SUBJECT_SCORE = 4          # une mention isolée n'est pas un sujet
MAX_SUBJECTS = 3               # au-delà, la décision est thématique ou régionale : cible « * »
HEAD_CHARS = 700               # le début du préambule dit de quoi parle la résolution : ses mentions comptent triple


_UK_FULL = re.compile(r'United\s+Kingdom\s+of\s+Great\s+Britain\s+and\s+Northern\s+Ireland', re.I)


def _count(text: str) -> Counter:
    counts: Counter = Counter()
    # « Northern Ireland », dans le nom officiel du Royaume-Uni, ne désigne pas l'Irlande
    for match in C._PATTERN.finditer(C.norm_text(_UK_FULL.sub('United Kingdom', text))):
        iso = C.NAME_TO_ISO2.get(match.group(1))
        if iso and iso != C.EU_GROUP:
            counts[iso] += 1
    for name, iso in _EXTRA.items():
        counts[iso] += len(re.findall(r'(?<![a-z])' + name + r'(?![a-z])', text.lower()))
    for sigle, iso in ABBREVIATIONS.items():
        counts[iso] += len(re.findall(r'\b' + sigle + r'\b', text))
    for mission, isos in MISSIONS.items():
        hits = len(re.findall(r'\b' + mission + r'\b', text))
        for iso in isos:
            counts[iso] += 2 * hits
    return +counts


def _dominant(score: Dict[str, int]) -> List[str]:
    """Pays retenus d'après leurs scores : au moins MIN_SUBJECT_SCORE et la moitié du meilleur. Si plus de MAX_SUBJECTS pays
    sont à moins de 40 % du meilleur, aucun ne ressort (crise régionale, thème) : liste vide."""
    if not score:
        return []
    top = max(score.values())
    if sum(1 for v in score.values() if v >= 0.6 * top) > MAX_SUBJECTS:
        return []
    chosen = [iso for iso, v in sorted(score.items(), key=lambda kv: (-kv[1], kv[0])) if v >= max(MIN_SUBJECT_SCORE, top / 2)]
    return chosen if len(chosen) <= MAX_SUBJECTS else []


def subject_countries(text: str, head: int = HEAD_CHARS) -> Tuple[List[str], Dict[str, int]]:
    """Pays visés par un texte : (liste retenue — vide si thématique —, tous les scores). Score = mentions du texte entier
    + 3 × mentions du début. On garde les pays dont le score atteint MIN_SUBJECT_SCORE et la moitié du meilleur."""
    full, first = _count(text), _count(text[:head])
    score = {iso: 3 * first.get(iso, 0) + full.get(iso, 0) for iso in full}
    return _dominant(score), score


# ---------------------------------------------------------------------------------------------------------------
# Dates
# ---------------------------------------------------------------------------------------------------------------

_MONTHS = {m: i for i, m in enumerate(['january', 'february', 'march', 'april', 'may', 'june', 'july', 'august',
                                       'september', 'october', 'november', 'december'], 1)}


# L'extraction du PDF coupe parfois un mot (« 14 Novem ber 2025 ») : un espace dans le nom du mois est toléré
DATE_RE = r'\d{1,2}\s+[A-Za-z](?:\s?[A-Za-z]){2,8}\s+\d{4}'


def parse_long_date(text: str) -> Optional[date]:
    m = re.search(r'(\d{1,2})\s+([A-Za-z](?:\s?[A-Za-z]){2,8})\s+(\d{4})', text or '')
    if not m:
        return None
    month = re.sub(r'\s', '', m.group(2)).lower()
    if month not in _MONTHS:
        return None
    try:
        return date(int(m.group(3)), _MONTHS[month], int(m.group(1)))
    except ValueError:
        return None


# ---------------------------------------------------------------------------------------------------------------
# Résolutions
# ---------------------------------------------------------------------------------------------------------------

_RES_HEADER = re.compile(r'Resolution\s+(\d+)\s*\((\d{4})\)')
_RES_ADOPTED = re.compile(r'Adopted\s+(?:unanimously\s+)?by\s+the\s+Security\s+Council\s+at\s+its\s+(\d[\d\s]*?)\s*(?:st|nd|rd|th)?'
                          r'\s*(?:\(resumed\))?\s+meeting,?\s+on\s+(' + DATE_RE + r')', re.I)


def _flat(text: str) -> str:
    return re.sub(r'\s+', ' ', text or '')


def resolution_flags(body: str) -> Dict[str, bool]:
    """Ce que le texte contient. `renewal` : extension ou reconduction ; `new_measures` : mesures posées par ce texte."""
    t = _flat(body).lower()
    flags = {
        'chapter_vii': 'chapter vii' in t,
        'arms_embargo': 'arms embargo' in t,
        'asset_freeze': bool(re.search(r'asset[s]? freeze|freeze all funds', t)),
        'travel_ban': 'travel ban' in t,
        'panel_of_experts': 'panel of experts' in t,
        'mandate': bool(re.search(r'(?:extend|renew)\w*\s+(?:the\s+)?mandate|mandate\s+(?:of\s+[\w\s()-]{0,60}?)?until', t)),
        'renewal': bool(re.search(r'\b(?:extends?|renews?|reaffirm(?:s)? and renews?|decides to extend|decides to renew)\b', t)),
        'new_measures': bool(re.search(r'decides to impose|decides that all (?:member )?states shall|imposes\b', t)),
        'lifts': bool(re.search(r'decides to (?:terminate|lift)|terminates the (?:measures|sanctions)|lifts the', t)),
        # force ou présence autorisée : « authorizes … all necessary measures », « stabilization force »
        'authorization': bool(re.search(r'authori[sz]es[^.]{0,200}(?:all necessary measures|stabili[sz]ation force|\bforce\b)', t)),
    }
    flags['sanctions'] = any(flags[k] for k in ('arms_embargo', 'asset_freeze', 'travel_ban', 'panel_of_experts')) \
        or 'sanctions' in t
    return flags


def parse_resolution(text: str) -> Optional[dict]:
    """Numéro, année, séance, date, pays visés, mesures. None si l'en-tête n'est pas reconnu (format changé)."""
    header = _RES_HEADER.search(text or '')
    if not header:
        return None
    adopted = _RES_ADOPTED.search(_flat(text))
    day = parse_long_date(adopted.group(2)) if adopted else None
    if day is None:
        stamp = re.search(r'Distr\.:\s*General\s+(' + DATE_RE + r')', _flat(text))
        day = parse_long_date(stamp.group(1)) if stamp else None
    if day is None:
        return None
    start = (text or '').find('The Security Council')
    body = text[start:] if start >= 0 else text
    subjects, scores = subject_countries(body)
    return {'number': int(header.group(1)), 'year': int(header.group(2)),
            'meeting': int(re.sub(r'\s', '', adopted.group(1))) if adopted else None, 'date': day,
            'targets': subjects, 'subject_scores': dict(sorted(scores.items(), key=lambda kv: -kv[1])[:6]),
            'flags': resolution_flags(body)}


# ---------------------------------------------------------------------------------------------------------------
# Comptes rendus de séance : votes
# ---------------------------------------------------------------------------------------------------------------

# En-têtes et pieds courants que l'extraction mêle au texte (« 31/10/2025 Colombia S/PV.10031 », « 25-29393 3/10 »…)
_NOISE = (
    re.compile(r'^\s*\d{2}/\d{2}/\d{4}\s+.+?\s+S/PV\s?\.?\s?\d+\s*$'),
    re.compile(r'^\s*S/PV\s?\.?\s?\d+\s+.+?\s+\d{2}/\d{2}/\d{4}\s*$'),
    re.compile(r'^\s*\d{2}-\d{5}\s+\d+/\d+\s*$'),
    re.compile(r'^\s*\d+/\d+\s+\d{2}-\d{5}\s*$'),
    re.compile(r'^\s*\d{2}-\d{5}\s*\(E\)\s*$'),
)
_HEADER_TITLE = (
    re.compile(r'^\s*\d{2}/\d{2}/\d{4}\s+(?P<title>.+?)\s+S/PV\s?\.?\s?\d+\s*$'),
    re.compile(r'^\s*S/PV\s?\.?\s?\d+\s+(?P<title>.+?)\s+\d{2}/\d{2}/\d{4}\s*$'),
)


def clean_lines(text: str) -> str:
    return '\n'.join(line for line in (text or '').splitlines() if not any(p.match(line) for p in _NOISE))


def agenda_title(text: str) -> Optional[str]:
    """Titre du point de l'ordre du jour, lu dans l'en-tête courant des pages (absent d'un compte rendu d'une page)."""
    titles = Counter()
    for line in (text or '').splitlines():
        for pattern in _HEADER_TITLE:
            m = pattern.match(line)
            if m:
                titles[m.group('title').strip()] += 1
    return titles.most_common(1)[0][0] if titles else None


def vote_country(name: str) -> Optional[str]:
    """Un nom de liste de vote -> ISO2 par la table des noms de l'ONU, ou None s'il n'est pas reconnu avec certitude."""
    return un_country(name)


def _names(block: str) -> Tuple[List[str], List[str]]:
    """Liste de noms séparés par des virgules (« None » = personne) -> (codes ISO, noms non reconnus)."""
    flat = _flat(block).strip(' .')
    if not flat or flat.lower() == 'none':
        return [], []
    isos, unmapped = [], []
    for item in [i.strip() for i in flat.split(',') if i.strip()]:
        iso = vote_country(item)
        if iso:
            if iso not in isos:
                isos.append(iso)
        else:
            unmapped.append(item)
    return isos, unmapped


_VOTE_START = re.compile(r'In\s+favour\s*:', re.I)
_LABELS = re.compile(r'(?:In\s+favour|Against|Abstaining)\s*:', re.I)
# Fin de la liste : la prise de parole du président qui annonce le résultat
_PRESIDENT = re.compile(r'The\s+(?:Acting\s+)?(?:President|Vice-President)\b[^:]{0,80}:', re.I)
_DRAFT_DOC = re.compile(r'document\s+(S/\d{4}/\d+)[^.]{0,300}?(?:text of a\s+)?draft\s+resolution(?:\s+submitted\s+by\s+(?P<by>[^.]+))?', re.I)
_ADOPTED = re.compile(r'adopted\s+(?:unanimously\s+)?as\s+resolution\s+(\d+)\s*\((\d{4})\)', re.I)
_NOT_ADOPTED = re.compile(r'(?:has|was)\s+not\s+been\s+adopted|not\s+been\s+adopted|was\s+not\s+adopted|has\s+not\s+been\s+adopted', re.I)
_VETO = re.compile(r'negative\s+vote\s+of\s+(?:a|one\s+or\s+more)\s+permanent\s+member', re.I)
_FAILED = re.compile(r'failed\s+to\s+obtain\s+the\s+required\s+number', re.I)
_DECLARED = re.compile(r'received\s+(?P<y>\d+|no|none)\s+votes?\s+in\s+favour(?:\s*,\s*(?P<n>\d+|no|none)\s+(?:votes?\s+)?against)?'
                       r'(?:\s*(?:,|and)\s*(?P<a>\d+|no|none)\s+abstentions?)?', re.I)


def _declared(sentence: str) -> Optional[Dict[str, int]]:
    """Comptes annoncés par le président (« 13 votes in favour, none against and 2 abstentions ») : sert de contrôle."""
    m = _DECLARED.search(sentence)
    if not m:
        return None
    num = lambda v: 0 if v is None or v.lower() in ('no', 'none') else int(v)   # noqa: E731
    return {'in_favour': num(m.group('y')), 'against': num(m.group('n')), 'abstaining': num(m.group('a'))}


def parse_votes(text: str) -> Tuple[List[dict], List[str]]:
    """Tous les votes du compte rendu, dans l'ordre : positions par État, objet (projet de résolution, amendement…), sort.
    Rend aussi les noms non reconnus (jamais attribués)."""
    clean = clean_lines(text)
    flat = _flat(clean)
    votes, unmapped_all = [], []
    for start in _VOTE_START.finditer(flat):
        tail = flat[start.end():]
        end = _PRESIDENT.search(tail)
        if not end:
            continue
        block = tail[:end.start()]
        parts = re.split(r'(Against|Abstaining)\s*:', block, flags=re.I)
        lists = {'in_favour': parts[0]}
        for label, content in zip(parts[1::2], parts[2::2]):
            lists['against' if label.lower() == 'against' else 'abstaining'] = content
        positions, unmapped = {}, []
        for key in ('in_favour', 'against', 'abstaining'):
            isos, bad = _names(lists.get(key, ''))
            positions[key] = isos
            unmapped += bad
        after = tail[end.end():end.end() + 600]
        object_match = re.match(r'\s*The\s+([A-Za-z ]{3,40}?)\s+received', after)
        sentence = after[:420]
        if _ADOPTED.search(sentence):
            adopted = _ADOPTED.search(sentence)
            result, number = 'adopted', (int(adopted.group(1)), int(adopted.group(2)))
        elif _NOT_ADOPTED.search(sentence):
            result, number = ('vetoed' if _VETO.search(sentence) else 'rejected' if _FAILED.search(sentence) else 'not_adopted'), None
        else:
            result, number = 'unknown', None
        declared = _declared(sentence)
        consistent = bool(declared) and not unmapped and all(len(positions[k]) == declared[k] for k in positions)
        # le projet est présenté au début de la séance, parfois très loin avant le vote (dizaines de milliers de caractères)
        drafts = list(_DRAFT_DOC.finditer(flat[:start.start()]))
        draft = drafts[-1] if drafts else None
        sponsors = find_states(draft.group('by')) if draft and draft.group('by') else []
        votes.append({
            'object': (object_match.group(1).strip().lower() if object_match else None),
            'draft': draft.group(1) if draft else None, 'sponsors': sponsors, 'result': result,
            'resolution': number, 'in_favour': positions['in_favour'], 'against': positions['against'],
            'abstaining': positions['abstaining'], 'unmapped': unmapped, 'declared': declared,
            'consistent': consistent,
            'vetoes': [iso for iso in positions['against'] if iso in P5] if result == 'vetoed' else [],
            'position': start.start()})
        unmapped_all += unmapped
    return votes, unmapped_all


_INVITED = re.compile(r'I\s+invite\s+(?:the\s+)?(?:representatives?|Permanent\s+Observer|Permanent\s+Representatives?)\s+of\s+'
                      r'(?P<who>[^.]{1,240}?)\s+to\s+participate', re.I)
_SPEAKER = re.compile(r'\b(?:Mr|Mrs|Ms|Miss|Dr|Dame|Sir|Lord|Baroness|Count|Prince|Sheikh|Archbishop|Cardinal)\.?\s+[^()]{1,70}?'
                      r'\([^)]{2,70}\)')
_SUBMITTED = re.compile(r'submitted\s+by\s+[^.]{1,200}\.', re.I)


def invited_states(text: str) -> List[str]:
    """États non membres invités à participer (« I invite the representative of Yemen to participate… ») : les parties
    concernées par le point examiné."""
    out: List[str] = []
    for m in _INVITED.finditer(_flat(text)):
        for iso in find_states(m.group('who')):
            if iso not in out:
                out.append(iso)
    return out


def meeting_targets(pre_vote: str, title: Optional[str], invited: List[str], members: List[str]) -> Tuple[List[str], Dict[str, int]]:
    """Pays visés par un vote : mentions du texte AVANT le vote (sans les attributions d'orateur « M. X (Royaume-Uni) » ni
    la phrase « submitted by »), hors membres du Conseil — ils ne sont pas l'objet de la séance, sauf s'ils sont nommés par
    le titre du point ou invités — plus 3 × le titre et 3 × les États invités."""
    body = _SUBMITTED.sub(' ', _SPEAKER.sub(' ', pre_vote))
    counts = _count(body)
    score = {iso: n for iso, n in counts.items() if iso not in members}
    for iso, n in _count(title or '').items():
        score[iso] = score.get(iso, 0) + 3 * n
    for iso in invited:
        score[iso] = score.get(iso, 0) + 3
    return _dominant(score), score


def parse_meeting(text: str) -> Optional[dict]:
    """Numéro et date de la séance, point de l'ordre du jour, votes. None si ni numéro ni date ne sont lisibles."""
    flat = _flat(text)
    # L'extraction écrit parfois « S/ PV.10 0 42 » : des espaces dans le numéro sont tolérés
    number = re.search(r'S/\s?PV\s?\.?\s?(\d(?:\s?\d){3,4})', flat) \
        or re.search(r'(\d(?:\s?\d){3,4})\s*(?:st|nd|rd|th)\s+meeting', flat)
    stamp = re.search(r'(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),\s+(' + DATE_RE + r')', flat)
    day = parse_long_date(stamp.group(1)) if stamp else None
    if day is None:
        header = re.search(r'(\d{2})/(\d{2})/(\d{4})\s+.+?\s+S/PV', flat)
        if header:
            try:
                day = date(int(header.group(3)), int(header.group(2)), int(header.group(1)))
            except ValueError:
                day = None
    if not number or day is None:
        return None
    votes, unmapped = parse_votes(text)
    title = agenda_title(text)
    clean_flat = _flat(clean_lines(text))
    first_vote = votes[0]['position'] if votes else len(clean_flat)
    members = sorted({iso for v in votes for k in ('in_favour', 'against', 'abstaining') for iso in v[k]})
    invited = invited_states(text)
    targets, scores = meeting_targets(clean_flat[:first_vote], title, invited, members)
    return {'meeting': int(re.sub(r'\s', '', number.group(1))), 'date': day, 'agenda': title, 'votes': votes, 'unmapped': unmapped,
            'invited': invited, 'members': members, 'targets': targets,
            'subject_scores': dict(sorted(scores.items(), key=lambda kv: -kv[1])[:6])}
