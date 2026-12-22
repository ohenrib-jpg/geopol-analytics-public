"""
Actes de l'UE lus par Cellar (Office des publications de l'Union européenne).

EUR-Lex refuse les lectures automatiques ; Cellar est le canal officiel de réutilisation des textes du Journal
officiel : un acte s'y lit par son numéro CELEX (`publications.europa.eu/resource/celex/32026R1455`), dans la version
publiée au JO (XHTML). La veille Access2Markets (`trade_measures_watch`) dit qu'un acte existe ; ce module en lit le
contenu.

L'extraction est déterministe (expressions régulières, aucun modèle de langue) et vérifiable : chaque date, chaque
droit est rendu avec l'article et la phrase d'où il vient. Seul le dispositif (les articles) est lu pour les dates ;
les considérants (dont les dates racontent l'historique) et les notes de bas de page n'en fournissent pas. Le
résultat porte la classe « extrait automatiquement, non relu » : il n'entre dans aucun calcul sans la règle de
validation décidée par l'auteur.

Une lecture qui échoue le dit (`success: False`, raison) : acte introuvable, page sans article (structure changée).
"""

import gzip
import hashlib
import html as _html
import json
import logging
import os
import re
from datetime import datetime
from typing import Callable, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

CELLAR_URL = 'https://publications.europa.eu/resource/celex/{celex}'
SOURCE = "Office des publications de l'UE (Cellar), Journal officiel"
REDIS_KEY = 'economic:eu_acts:index'
REDIS_TTL = 365 * 86400
EXTRACT_CLASS = 'extrait automatiquement, non relu'
STORE_SUBDIR = os.path.join('SOURCES', 'UE_Actes')

_MONTHS = ('January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October',
           'November', 'December')
_DATE = r'(\d{1,2}) (' + '|'.join(_MONTHS) + r') (\d{4})'
_DATE_RE = re.compile(_DATE)

# Rôle d'une date selon les mots qui la précèdent (dans la même phrase)
_ROLES = (
    ('fin', re.compile(r'(?:until|to|and ending on|expire[sd]? on)\s*$', re.I)),
    ('début', re.compile(r'(?:shall apply from|apply from|with effect from|starting on|as from|from)\s*$', re.I)),
    ('échéance', re.compile(r'\bby\s*$', re.I)),
    ('point de contrôle', re.compile(r'\bon\s*$', re.I)),
)

# Chapitres du tarif reliés aux sujets du canal d'intrants d'OMEGA (option 1 de l'auteur) ; les autres sont relevés,
# hors canal
CHANNEL_CHAPTERS = {'engrais': {'31'}, 'énergie': {'27'},
                    'agriculture': {f'{i:02d}' for i in range(1, 25)}}
OUT_OF_CHANNEL = {'acier et aluminium': {'72', '73', '76'}, 'automobile': {'87'}, 'armement': {'93'},
                  'chimie': {'28', '29', '38'}}

COUNTRIES = {'United States': 'US', 'Russian Federation': 'RU', 'Belarus': 'BY', 'China': 'CN', 'Ukraine': 'UA',
             'Armenia': 'AM', 'Iceland': 'IS', 'Liechtenstein': 'LI', 'Norway': 'NO', 'India': 'IN', 'Turkey': 'TR',
             'Türkiye': 'TR', 'Japan': 'JP', 'United Kingdom': 'GB', 'Canada': 'CA', 'Mexico': 'MX', 'Brazil': 'BR',
             'Argentina': 'AR', 'Indonesia': 'ID', 'Viet Nam': 'VN', 'Korea': 'KR', 'Iran': 'IR', 'Cambodia': 'KH',
             'Morocco': 'MA', 'Egypt': 'EG', 'Saudi Arabia': 'SA', 'Australia': 'AU', 'Chile': 'CL'}

_DUTY_RE = re.compile(
    r'(?P<adv>\d+(?:,\d+)?) % ad valorem(?: \+ (?P<spec>\d+(?:,\d+)?) EUR/tonne)?'
    r'(?: from (?P<start>' + _DATE + r'))?(?: until (?P<end>' + _DATE + r'))?')


_RATE_RE = re.compile(r'customs dut(?:y|ies)[^.;]{0,260}? shall be (\d+(?:,\d+)?) %')


def celex_for(reference: str, kind: str = 'R') -> Optional[str]:
    """« 2026/1455 » → « 32026R1455 » (règlement ; « L » directive, « D » décision). None si illisible."""
    m = re.fullmatch(r'\s*(\d{4})/(\d{1,5})\s*', reference or '')
    return f'3{m.group(1)}{kind}{int(m.group(2)):04d}' if m else None


def iso_date(text: str) -> Optional[str]:
    m = _DATE_RE.search(text or '')
    if not m:
        return None
    try:
        return datetime(int(m.group(3)), _MONTHS.index(m.group(2)) + 1, int(m.group(1))).date().isoformat()
    except ValueError:
        return None


def to_text(xhtml: str) -> str:
    """Texte lisible d'un acte XHTML de Cellar : une ligne par paragraphe ou par ligne de tableau."""
    t = re.sub(r'<(script|style)[^>]*>.*?</\1>', '', xhtml or '', flags=re.S)
    t = re.sub(r'</(p|tr|div|h\d|li)>', '\n', t)
    t = re.sub(r'<td[^>]*>', ' | ', t)
    t = re.sub(r'<[^>]+>', '', t)
    t = _html.unescape(t)
    t = re.sub(r'[ \t\xa0]+', ' ', t)
    return re.sub(r'\n\s*\n+', '\n', t)


def _sentences(block: str) -> List[str]:
    flat = re.sub(r'\s*\|\s*', ' ', block.replace('\n', ' '))
    flat = re.sub(r'\s+', ' ', flat)
    return [s.strip() for s in re.split(r'(?<=[.;:])\s+(?=[A-Z(0-9])', flat) if s.strip()]


def split_act(text: str) -> Tuple[str, Dict[str, str], Dict[str, str]]:
    """(en-tête et considérants, {n° d'article: texte}, {n° d'annexe: texte}) ; notes de bas de page retirées."""
    head_end = text.find('HAVE ADOPTED THIS REGULATION')
    if head_end < 0:
        head_end = text.find('HAS ADOPTED THIS REGULATION')
    body = text[head_end:] if head_end >= 0 else text
    head = text[:head_end] if head_end >= 0 else ''
    annex_at = re.search(r'\n ANNEX(?: [IVX]+)?\n', body)
    enacting = body[:annex_at.start()] if annex_at else body
    annexes_text = body[annex_at.start():] if annex_at else ''
    done = re.search(r'\n Done at [^\n]+\n', enacting)
    if done:
        enacting = enacting[:done.start()]
    articles = {}
    parts = re.split(r'\n Article (\d+[a-z]?)\n', enacting)
    for i in range(1, len(parts) - 1, 2):
        articles[parts[i]] = parts[i + 1]
    annexes = {}
    aparts = re.split(r'\n ANNEX ?([IVX]*)\n', annexes_text)
    for i in range(1, len(aparts) - 1, 2):
        annexes[aparts[i] or 'I'] = aparts[i + 1]
    return head, articles, annexes


def _dates(articles: Dict[str, str]) -> List[Dict]:
    out, seen = [], set()
    for art, block in articles.items():
        for sentence in _sentences(block):
            for m in _DATE_RE.finditer(sentence):
                before = sentence[:m.start()]
                role = next((r for r, pat in _ROLES if pat.search(before)), 'mention')
                if re.search(r'\bof\s*$', before):           # « Regulation … of 9 October 2013 » : un autre acte
                    continue
                key = (art, m.group(0), role)
                if key in seen:
                    continue
                seen.add(key)
                out.append({'date': iso_date(m.group(0)), 'role': role, 'article': art,
                            'text': sentence[:300]})
    return sorted(out, key=lambda d: (d['date'] or '', d['article']))


def _duties(articles: Dict[str, str]) -> List[Dict]:
    out = []
    for art, block in articles.items():
        flat = re.sub(r'\s*\|\s*', ' ', block.replace('\n', ' '))
        flat = re.sub(r'\s+', ' ', flat)
        scope = None
        for piece in re.split(r'(?=with regard to the goods falling under)', flat):
            cn = re.match(r'with regard to the goods falling under CN codes? ([\d ,and]+?):', piece)
            if cn:
                scope = re.sub(r'\s+', ' ', cn.group(1)).strip(' ,')
            for m in _RATE_RE.finditer(piece):            # « the applicable customs duties … shall be 0 % »
                out.append({'article': art, 'cn': scope, 'ad_valorem_pct': float(m.group(1).replace(',', '.')),
                            'specific_eur_t': None, 'from': None, 'until': None,
                            'text': piece[max(0, m.start() - 160):m.end()].strip()[:240]})
            for m in _DUTY_RE.finditer(piece):
                if not (m.group('spec') or m.group('start')) and 'duty' not in piece[max(0, m.start() - 80):m.start()]:
                    continue                                 # un pourcentage sans contexte de droit
                out.append({'article': art, 'cn': scope, 'ad_valorem_pct': float(m.group('adv').replace(',', '.')),
                            'specific_eur_t': float(m.group('spec').replace(',', '.')) if m.group('spec') else None,
                            'from': iso_date(m.group('start') or ''), 'until': iso_date(m.group('end') or ''),
                            'text': piece[max(0, m.start() - 60):m.end() + 10].strip()[:240]})
    return out


def _annex_chapters(annexes: Dict[str, str]) -> Dict[str, List[str]]:
    """Chapitres du tarif (deux chiffres) touchés par chaque annexe : lignes de chapitre (« 31 », « Ex 07 ») et
    codes NC (« 3102 », « 0203 22 19 »)."""
    out = {}
    for num, block in annexes.items():
        block = re.split(r'\n ELI: http', block)[0]         # pied de page du JO (ELI, ISSN) : pas des codes
        # une ligne de deux chiffres est un chapitre quand la première colonne du tableau est le code NC (et non un
        # numéro de catégorie, comme dans le règlement 2026/1384)
        first = re.search(r'\n \|\s*\n ([^\n|]+)\n', block)
        chapter_rows = bool(first and first.group(1).strip().startswith('CN'))
        chapters = set(re.findall(r'\n (?:Ex )?(\d{2})\s*\n', block)) if chapter_rows else set()
        # un numéro d'acte cité (« 2015/2447 ») n'est pas un code NC
        chapters |= {c[:2] for c in re.findall(r'(?<![\d,./])(\d{4})(?: \d{2}){0,3}(?![\d,.%/])', block)
                     if 1 <= int(c[:2]) <= 97 and not 1900 <= int(c) <= 2100}
        out[num] = sorted(chapters)
    return out


def _topics(chapters: Dict[str, List[str]]) -> Tuple[List[str], List[str]]:
    touched = {c for cs in chapters.values() for c in cs}
    inside = [t for t, cs in CHANNEL_CHAPTERS.items() if touched & cs]
    outside = [t for t, cs in OUT_OF_CHANNEL.items() if touched & cs]
    return inside, outside


def extract(xhtml: str) -> Dict:
    """Lecture structurée d'un acte ; `success: False` si la page n'a pas d'article."""
    text = to_text(xhtml)
    head, articles, annexes = split_act(text)
    if not articles:
        return {'success': False, 'error': "aucun article lu (structure de l'acte changée ?)"}
    title = re.search(r'\n ((?:COMMISSION |COUNCIL )?(?:IMPLEMENTING |DELEGATED )?REGULATION \(EU\) '
                      r'(\d{4}/\d+)[^\n]*)\n ([^\n]*)\n ([^\n]*)', head)
    oj = re.search(r'\n (\d{1,2})\.(\d{1,2})\.(\d{4})\n', head)
    chapters = _annex_chapters(annexes)
    inside, outside = _topics(chapters)
    enacting = ' '.join(articles.values())
    countries = sorted({iso for name, iso in COUNTRIES.items()
                        if re.search(r'\b' + re.escape(name) + r'\b', enacting)})
    dates = _dates(articles)
    return {
        'success': True,
        'number': title.group(2) if title else None,
        'type': title.group(1).split(' (EU)')[0].strip() if title else None,
        'act_date': iso_date(title.group(3)) if title else None,
        'title': (title.group(4) if title else '').strip(),
        'oj_date': (f'{oj.group(3)}-{int(oj.group(2)):02d}-{int(oj.group(1)):02d}' if oj else None),
        'articles': len(articles),
        'application': [d for d in dates if d['role'] in ('début', 'fin') and 'apply' in d['text']],
        'dates': dates,
        'rendezvous': [d for d in dates if d['role'] in ('échéance', 'point de contrôle')],
        'duties': _duties(articles),
        'annex_chapters': chapters,
        'channel_topics': inside,
        'out_of_channel_topics': outside,
        'countries_mentioned': countries,
        'class': EXTRACT_CLASS,
        'note': "Dates lues dans le dispositif seulement (considérants et notes exclus) ; chaque valeur porte son "
                "article et sa phrase. Pays : cités dans les articles, pas forcément visés.",
    }


def fetch_act(celex: str, fetch: Callable[[str], Tuple[str, str]],
              now: Optional[datetime] = None) -> Tuple[Dict, Optional[str]]:
    """Lit un acte par Cellar : (extraction, xhtml), xhtml None en cas d'échec. `fetch(url)` rend (xhtml, url de la
    manifestation) ou lève une exception."""
    now = now or datetime.utcnow()
    url = CELLAR_URL.format(celex=celex)
    try:
        xhtml, effective = fetch(url)
    except Exception as e:
        return ({'success': False, 'celex': celex, 'url': url, 'error': f'Cellar : {e}',
                 'retrieved_at': now.isoformat()}, None)
    out = extract(xhtml)
    out.update({'celex': celex, 'url': url, 'manifestation': effective, 'source': SOURCE, 'language': 'eng',
                'retrieved_at': now.isoformat(), 'sha256': hashlib.sha256((xhtml or '').encode('utf-8')).hexdigest()})
    return out, xhtml


def store_act(base_dir: str, celex: str, xhtml: str, extraction: Dict) -> str:
    """Dépôt durable : SOURCES/UE_Actes/<année>/<CELEX>.xhtml.gz et son extraction .json, avec un PROVENANCE.json
    pour l'Archiviste. Rend le chemin du texte."""
    folder = os.path.join(base_dir, STORE_SUBDIR, celex[1:5])
    os.makedirs(folder, exist_ok=True)
    prov = os.path.join(base_dir, STORE_SUBDIR, 'PROVENANCE.json')
    if not os.path.exists(prov):
        with open(prov, 'w', encoding='utf-8') as f:
            json.dump({'source': SOURCE, 'url': 'https://publications.europa.eu/resource/celex/',
                       'category': 'ue_actes', 'method': 'Cellar, négociation de contenu XHTML (anglais)'},
                      f, ensure_ascii=False, indent=1)
    path = os.path.join(folder, f'{celex}.xhtml.gz')
    with gzip.open(path, 'wt', encoding='utf-8') as f:
        f.write(xhtml)
    with open(os.path.join(folder, f'{celex}.json'), 'w', encoding='utf-8') as f:
        json.dump(extraction, f, ensure_ascii=False, indent=1)
    return path


def read_and_store(reference: str, fetch, base_dir: Optional[str], now: Optional[datetime] = None) -> Dict:
    """Numéro d'acte (« 2026/1455 ») → extraction, déposée sous SOURCES/UE_Actes quand `base_dir` est donné."""
    celex = celex_for(reference)
    if not celex:
        return {'success': False, 'reference': reference, 'error': "numéro d'acte illisible"}
    ext, xhtml = fetch_act(celex, fetch, now=now)
    ext['reference'] = reference
    if ext.get('success') and base_dir:
        try:
            ext['stored'] = store_act(base_dir, celex, xhtml, ext)
        except OSError as e:
            ext['stored'] = None
            ext['store_error'] = str(e)
    return ext


def index_entry(ext: Dict) -> Dict:
    """Ce que l'index Redis garde d'une lecture (le texte reste dans le dépôt)."""
    keep = ('success', 'error', 'reference', 'celex', 'number', 'type', 'title', 'act_date', 'oj_date', 'application',
            'rendezvous', 'duties', 'channel_topics', 'out_of_channel_topics', 'countries_mentioned', 'class', 'url',
            'manifestation', 'sha256', 'retrieved_at', 'stored')
    return {k: ext.get(k) for k in keep if k in ext}


def summary_line(ext: Dict) -> str:
    """Résumé d'une ligne pour l'avis de la veille (dates d'application, rendez-vous, chapitres, pays)."""
    if not ext.get('success'):
        return f"lecture Cellar en échec : {ext.get('error')}"
    app = ', '.join(f"{'→ ' if d['role'] == 'fin' else ''}{d['date']}" for d in ext['application'][:3])
    rdv = ', '.join(f"{d['date']} (art. {d['article']})" for d in ext['rendezvous'][:4])
    topics = ', '.join(ext['channel_topics'] + [f'{t} (hors canal)' for t in ext['out_of_channel_topics']])
    countries = ', '.join(ext['countries_mentioned'])
    parts = [f"application {app}" if app else None, f"rendez-vous {rdv}" if rdv else None,
             topics or None, f"pays cités {countries}" if countries else None]
    return ' ; '.join(p for p in parts if p)
