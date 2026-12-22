"""
Veille des mesures commerciales de l'UE (Access2Markets, Commission européenne).

Access2Markets n'a pas d'API : sa page d'actualités en français est une liste HTML (date, titre, résumé, lien), environ
deux annonces par mois. La veille la lit chaque jour et **ne fait que détecter** : une annonce qui touche les intrants
agricoles, l'énergie ou les produits agricoles, ou qui annonce une mesure commerciale (droits, contingents, sauvegarde,
sanctions), devient une candidate à lire. Elle n'entre jamais d'elle-même dans l'échéancier du canal d'intrants
(`Flask/lib/scheduled_measures.json`) : une échéance n'y figure qu'après la lecture humaine de son règlement et de son
barème (décision de l'auteur, 25/10/2026).

Une annonce déjà portée par l'échéancier (même lien d'annonce, ou même référence de règlement) est marquée connue. Une
page illisible ou vide est un échec dit (`success: False`, raison), jamais une liste vide présentée comme « rien de
neuf ».
"""

import logging
import re
import unicodedata
from datetime import datetime, timedelta
from html import unescape
from typing import Callable, Dict, Iterable, List, Optional

logger = logging.getLogger(__name__)

REDIS_KEY = 'economic:trade_measures:watch'
REDIS_TTL = 90 * 86400                 # mémoire des annonces déjà vues : une nouvelle n'est signalée qu'une fois
BASE_URL = 'https://trade.ec.europa.eu/access-to-markets/fr/news'
PAGES = (1, 2)                          # vingt annonces, une dizaine de mois au rythme actuel
SOURCE = 'Access2Markets (Commission européenne), actualités'
BOOTSTRAP_DAYS = 30                     # première lecture : seules les annonces du dernier mois sont signalées

_MONTHS = {'janvier': 1, 'fevrier': 2, 'mars': 3, 'avril': 4, 'mai': 5, 'juin': 6, 'juillet': 7, 'aout': 8,
           'septembre': 9, 'octobre': 10, 'novembre': 11, 'decembre': 12}

# Sujets cherchés dans le titre et le résumé (texte en minuscules, accents conservés : « maïs » n'est pas « mais »)
TOPICS = {
    # le MACF (ajustement carbone aux frontières) taxe notamment les engrais importés
    'engrais': (r'engrais', r'fertili[sz]', r'azot', r'potass', r'phosphat', r'urée', r'ammoni', r'\b310[2-5]\b',
                r'\bmacf\b', r'ajustement carbone'),
    'énergie': (r'\bgaz\b', r'\bgnl\b', r'pétrol', r'carburant', r'énergi', r'\b27(?:09|10|11)\b'),
    'agriculture': (r'agricole', r'céréal', r'\bblé\b', r'\bmaïs\b', r'\bsoja\b', r'\briz\b', r'\bsucre\b'),
    'mesure commerciale': (r'droits? de douane', r'droits? antidumping', r'antidumping', r'compensateur',
                           r'sauvegarde', r'contingent', r'prélèvement', r'suspension', r'sanction',
                           r'interdiction', r'libéralis', r'accord commercial', r'tarif', r'\bspg\b',
                           r'préférences'),
}
PRODUCT_TOPICS = {'engrais', 'énergie', 'agriculture'}
ORIGINS = {'russie': (r'russ',), 'biélorussie': (r'biélorus', r'belarus'), 'états-unis': (r'états-unis',),
           'chine': (r'\bchin',), 'ukraine': (r'ukrain',)}
_REG_RE = re.compile(r'\((?:UE|EU|CE)\)\s*(?:n[°o]\s*)?(\d{4}/\d{1,5})')
_ITEM_RE = re.compile(
    r'<li class="ecl-list-item">\s*<a href="(?P<url>[^"]+)"[^>]*>.*?'
    r'<span class="ecl-meta__item">\s*(?P<date>[^<]*?)\s*</span>.*?'
    r'<h3 class="ecl-list-item__title[^"]*">(?P<title>[^<]*)</h3>\s*'
    r'(?:<p class="ecl-list-item__detail[^"]*">(?P<summary>[^<]*)</p>)?', re.S)


def _fold(text: str) -> str:
    return ''.join(c for c in unicodedata.normalize('NFD', text) if unicodedata.category(c) != 'Mn')


def parse_date(text: str) -> Optional[str]:
    """« 09 octobre 2026 » → « 2026-10-09 » ; None si la date ne se lit pas."""
    m = re.match(r'(\d{1,2})\s+(\S+)\s+(\d{4})', _fold(text or '').strip().lower())
    if not m or m.group(2) not in _MONTHS:
        return None
    try:
        return datetime(int(m.group(3)), _MONTHS[m.group(2)], int(m.group(1))).date().isoformat()
    except ValueError:
        return None


def parse_listing(html: str) -> List[Dict]:
    """Annonces d'une page de la liste, dans l'ordre de la page."""
    items = []
    for m in _ITEM_RE.finditer(html or ''):
        title = unescape(m.group('title')).strip()
        summary = unescape(m.group('summary') or '').strip()
        items.append({'url': m.group('url').strip(), 'date': parse_date(m.group('date')),
                      'date_text': m.group('date').strip(), 'title': title, 'summary': summary})
    return items


def classify(item: Dict) -> Dict:
    """Sujets, origines et références de règlement d'une annonce ; candidate si un sujet est touché."""
    raw = f"{item.get('title', '')} {item.get('summary', '')}"
    text = raw.lower()
    topics = [t for t, pats in TOPICS.items() if any(re.search(p, text) for p in pats)]
    origins = [o for o, pats in ORIGINS.items() if any(re.search(p, text) for p in pats)]
    # priorité « intrants » quand un produit suivi par le canal est nommé, sinon simple mesure commerciale
    priority = 'intrants' if set(topics) & PRODUCT_TOPICS else 'mesure' if topics else None
    return dict(item, topics=topics, origins=origins, regulations=sorted(set(_REG_RE.findall(raw))),
                candidate=bool(topics), priority=priority)


def known_references(measures: Iterable[Dict]):
    """Liens d'annonce et références de règlement déjà portés par l'échéancier."""
    urls, regs = set(), set()
    for m in measures or []:
        if m.get('announcement'):
            urls.add(m['announcement'])
        if m.get('regulation'):
            regs.add(m['regulation'])
    return urls, regs


def build_watch(fetch: Callable[[str], str], measures: Iterable[Dict], previous: Optional[Dict] = None,
                now: Optional[datetime] = None) -> Dict:
    """Lit les pages, classe les annonces, marque les connues et les nouvelles depuis la lecture précédente.

    `fetch(url)` rend le HTML ou lève une exception. Un échec garde la liste précédente, datée, et le dit."""
    now = now or datetime.utcnow()
    previous = previous or {}
    seen = set(previous.get('seen') or [])
    items, errors = [], []
    for page in PAGES:
        url = BASE_URL if page == 1 else f'{BASE_URL}?page={page}'
        try:
            parsed = parse_listing(fetch(url))
        except Exception as e:                       # réseau, HTTP, page refusée
            errors.append(f'page {page} : {e}')
            continue
        if not parsed:
            errors.append(f'page {page} : aucune annonce lue (structure de la page changée ?)')
        items.extend(parsed)
    if not items:
        return {'success': False, 'error': '; '.join(errors) or 'aucune annonce', 'computed_at': now.isoformat(),
                'source': SOURCE, 'url': BASE_URL, 'items': previous.get('items') or [],
                'items_as_of': previous.get('computed_at'), 'seen': sorted(seen), 'new': []}

    urls, regs = known_references(measures)
    unique, out = set(), []
    for item in items:
        if item['url'] in unique:                    # une annonce peut figurer sur deux pages
            continue
        unique.add(item['url'])
        c = classify(item)
        c['known'] = c['url'] in urls or bool(set(c['regulations']) & regs)
        c['new'] = c['url'] not in seen
        out.append(c)
    new = [c for c in out if c['new'] and c['candidate'] and not c['known']]
    bootstrap = not seen
    if bootstrap:                                    # sans mémoire : l'historique est enregistré, pas signalé
        cutoff = (now - timedelta(days=BOOTSTRAP_DAYS)).date().isoformat()
        new = [c for c in new if c['date'] and c['date'] >= cutoff]
    return {'success': True, 'partial': bool(errors), 'errors': errors, 'computed_at': now.isoformat(),
            'source': SOURCE, 'url': BASE_URL, 'items': out,
            'candidates': [c['url'] for c in out if c['candidate'] and not c['known']],
            'new': new, 'bootstrap': bootstrap, 'seen': sorted(seen | unique),
            'note': "Détection seulement : une échéance n'entre dans l'échéancier qu'après lecture humaine du "
                    "règlement et de son barème."}


def notice_text(new: List[Dict]) -> str:
    """Message court (texte brut) pour le canal d'alerte."""
    lines = [f'Access2Markets : {len(new)} nouvelle(s) mesure(s) commerciale(s) de l’UE à lire']
    for c in sorted(new, key=lambda c: c.get('priority') != 'intrants')[:8]:   # intrants d'abord
        refs = f" ; règlement {', '.join(c['regulations'])}" if c['regulations'] else ''
        lines.append(f"- {c['date'] or c['date_text']} · {c['title']} [{', '.join(c['topics'])}{refs}]\n  {c['url']}")
        lines.extend(f'  {a}' for a in c.get('acts') or [])     # lecture Cellar : dates, rendez-vous, chapitres
    if len(new) > 8:
        lines.append(f'… et {len(new) - 8} autre(s), clé {REDIS_KEY}')
    lines.append("Rien n'entre dans l'échéancier sans lecture du règlement et de son barème.")
    return '\n'.join(lines)
