"""
Flask/modules/game_theory/advisory_ext.py
Normalisation des avis aux voyageurs de quatre émetteurs ajoutés au lot 6b-3, hors du groupe des cinq du lot 6a :

- NZ : SafeTravel (ministère néo-zélandais), liste des destinations ; cinq niveaux, codes ISO, date par pays.
- JP : « Liste des informations de danger » du ministère japonais (une page, quatre niveaux, zones par pays).
- CN : rappels de sécurité du ministère chinois (cs.mfa.gov.cn) : AUCUN niveau publié, des rappels datés ; le niveau est
       déduit de la formule du titre, la date est celle de la liste (identique à « 发布时间 » de la page, vérifié).
- FR : onglet « Sécurité » des fiches du ministère français ; le texte est libre : seuls les territoires entiers
       « formellement déconseillés » (rouge) et la présence de zones rouges se lisent de façon fiable.

Chaque normaliseur rend (entrées par pays ISO, éléments non reconnus), comme ceux du lot 6a, sans réseau ; les erreurs de
structure (page tronquée, format changé) sont levées en ValueError : l'émetteur est alors en panne, jamais « vide ».
La NATURE de la couverture (`advisory_common.COVERAGE_*`) dit ce que signifie l'absence d'un pays.

Échelle commune 1 à 4 (1 précautions normales, 2 vigilance accrue, 3 déconseillé sauf raison impérative, 4 ne pas voyager).
"""

import html as _html
import json
import re
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional, Tuple

from bs4 import BeautifulSoup

from Flask.modules.game_theory.advisory_common import VALID_ISO2, entry, isos, merge
from Flask.modules.game_theory.advisory_geo_ext import FR_NAME_TO_ISO2, JP_CODE_TO_ISO2, zh_countries

Entries = Dict[str, dict]

# ---------------------------------------------------------------------------------------------------------------
# Nouvelle-Zélande
# ---------------------------------------------------------------------------------------------------------------

NZ_LEVELS = {'normal': 1, 'low': 1, 'medium': 2, 'high': 3, 'avoid': 4}
NZ_NAME_CODES = {'Kosovo': 'XK'}            # le code est vide dans la liste
NZ_MULTI_CODES = {'il': ('IL', 'PS')}       # « Israel and the Occupied Palestinian Territories »


def nz_props(page: str) -> dict:
    """Données de la liste, portées par un attribut HTML (JSON échappé) du composant des destinations."""
    i = page.find('&quot;adviceLevels&quot;')
    if i < 0:
        raise ValueError('liste néo-zélandaise : composant des destinations introuvable')
    start = max(page.rfind('="', 0, i), page.rfind("='", 0, i)) + 2
    quote = page[start - 1]
    end = page.find(quote, i)
    if start < 2 or end < 0:
        raise ValueError('liste néo-zélandaise : attribut illisible')
    try:
        return json.loads(_html.unescape(page[start:end]))
    except ValueError as exc:
        raise ValueError(f'liste néo-zélandaise : JSON illisible ({exc})')


def _nz_date(text: Optional[str]) -> Optional[str]:
    try:
        return datetime.strptime(str(text).strip(), '%d %B %Y').strftime('%Y-%m-%d')
    except (TypeError, ValueError):
        return None


def parse_nz(page: str) -> Tuple[Entries, List[str]]:
    data = nz_props(page).get('data')
    if not isinstance(data, list) or len(data) < 100:
        raise ValueError(f'liste néo-zélandaise : {len(data) if isinstance(data, list) else 0} destinations seulement')
    out: Entries = {}
    unmapped: List[str] = []
    for item in data:
        title = str((item.get('link') or {}).get('title') or item.get('code') or '?')
        level = NZ_LEVELS.get(item.get('adviceLevel'))
        if level is None:
            unmapped.append(f"{title} (niveau « {item.get('adviceLevel')} »)")
            continue
        raw = str(item.get('code') or '').strip().lower()
        codes = NZ_MULTI_CODES.get(raw) or ((raw.upper(),) if raw else (NZ_NAME_CODES.get(title),))
        for code in codes:
            if code not in VALID_ISO2:
                unmapped.append(f'{title} ({code})')
                continue
            merge(out, code, entry(level, updated=_nz_date(item.get('updatedDate'))))
    return out, unmapped


# ---------------------------------------------------------------------------------------------------------------
# Japon
# ---------------------------------------------------------------------------------------------------------------

# Niveaux japonais (1 « soyez très prudent », 2 « évitez les voyages non indispensables », 3 « ne voyagez pas »,
# 4 « évacuez ») -> échelle commune. Les niveaux 3 et 4 se confondent au sommet (4).
JP_LEVELS = {1: 2, 2: 3, 3: 4, 4: 4}
_JP_REGION_SUFFIX = '県州省市郡区島'        # « 全土 » ou « 全域 » précédé de l'un d'eux désigne une subdivision, pas le pays


def jp_is_whole(text: str, name: str) -> bool:
    """La mention vise-t-elle le PAYS ENTIER (ou le reste du pays) ? « 全土 », « …発出地域以外のインド全域 », « …を除く
    リビア全土 » oui ; « バロチスタン州全域 », « カサイ3州全域 », « …アドゥヤマンの全域 » non (une subdivision)."""
    text = text.strip()
    if text.startswith('全土') or text.startswith('全域'):
        return True
    for m in re.finditer('全土', text):
        if m.start() == 0 or text[m.start() - 1] not in _JP_REGION_SUFFIX:
            return True
    bare = re.sub(r'[（(].*?[）)]', '', name).strip()
    return bool(bare) and (bare + '全域') in text


_JP_DATE = re.compile(r'更新日[：:]\s*(\d{4})年\s*(\d{1,2})月\s*(\d{1,2})日')
JP_MIN_LISTED = 60                          # pays listés avec un niveau ; en dessous, la page est tenue pour tronquée


def parse_jp(page: str) -> Tuple[Entries, List[str]]:
    """Le niveau national est celui de la mention « pays entier » (« 全土 », « …発出地域以外の…全域 » : le reste du pays) ;
    les autres zones portent le niveau régional. Un pays absent de la liste n'a pas de consigne : niveau 1."""
    soup = BeautifulSoup(page, 'html.parser')
    blocks = {lvl: soup.find('details', id=f'level-{lvl}') for lvl in (1, 2, 3, 4)}
    if sum(1 for b in blocks.values() if b is not None) < 4:
        raise ValueError('liste japonaise : les quatre niveaux ne sont pas tous présents')
    stamp = _JP_DATE.search(soup.get_text(' ', strip=True))
    updated = f'{int(stamp.group(1)):04d}-{int(stamp.group(2)):02d}-{int(stamp.group(3)):02d}' if stamp else None
    per_country: Dict[str, dict] = {}
    unmapped: List[str] = []
    for lvl, block in blocks.items():
        for dt in block.find_all('dt'):
            link = dt.find('a')
            match = re.search(r'_(\d{3})\.html', (link.get('href') if link else '') or '')
            name = dt.get_text(' ', strip=True)
            code = match.group(1) if match else None
            if code not in JP_CODE_TO_ISO2:
                unmapped.append(f'{name} ({code})')
                continue
            dd = dt.find_next_sibling('dd')
            text = dd.get_text(' ', strip=True) if dd else ''
            slot = per_country.setdefault(JP_CODE_TO_ISO2[code], {'whole': 0, 'part': 0})
            kind = 'whole' if jp_is_whole(text, name) else 'part'
            slot[kind] = max(slot[kind], JP_LEVELS[lvl])
    if len(per_country) < JP_MIN_LISTED:
        raise ValueError(f'liste japonaise : {len(per_country)} pays seulement (minimum {JP_MIN_LISTED})')
    out: Entries = {}
    for iso, slot in per_country.items():
        national = slot['whole'] or 1
        partial = slot['part'] > national
        out[iso] = entry(national, partial=partial, regional_level=slot['part'] if partial else None, updated=updated)
    for iso in set(JP_CODE_TO_ISO2.values()) - set(out):
        out[iso] = entry(1, updated=updated)
    return out, unmapped


# ---------------------------------------------------------------------------------------------------------------
# Chine : rappels de sécurité
# ---------------------------------------------------------------------------------------------------------------

CN_ACTIVE_DAYS = 365       # un rappel n'est pas retiré par le ministère : on le tient pour en vigueur un an, sauf rappel plus récent
CN_MIN_ITEMS = 5
# Formules des titres -> niveau. On teste du plus haut au plus bas : le premier groupe qui correspond l'emporte.
CN_LEVEL_PHRASES = (
    (4, ('暂勿前往', '暂缓前往', '切勿前往', '不得前往', '立即撤离', '尽快撤离', '撤离')),
    (3, ('避免前往', '避免赴')),
    (2, ('谨慎前往', '谨慎赴', '谨慎出行', '加强安全防范', '注意安全', '规避安全风险', '防范安全风险', '提高警惕')),
)
_CN_REGION = re.compile(r'边境|地区|地带|首都|东部|西部|南部|北部|中部|省|州|流域|区域|海域|沿海')
_CN_WITH_SURROUNDINGS = re.compile(r'^[及和与以及]*其?周边(?:地区|地带|国家)?')
_CN_AFTER_NAME = 12        # caractères examinés après le dernier nom de pays pour y chercher une zone


def cn_level(title: str) -> Optional[int]:
    for level, phrases in CN_LEVEL_PHRASES:
        if any(p in title for p in phrases):
            return level
    return None


def cn_items(list_page: str) -> List[dict]:
    """Rappels de la liste « 按时间排序 » : [{title, date (ISO), url}]. La date est celle de la liste (identique à
    « 发布时间 » de la page de chaque rappel sur la liste lsyj, vérifié ; l'autre liste, `lsbh/aqtx`, republie en bloc
    des rappels anciens sous une même date : on ne l'utilise pas)."""
    soup = BeautifulSoup(list_page, 'html.parser')
    items = []
    for li in soup.select('ul.news_list li'):
        a, span = li.find('a'), li.find('span')
        if not a or not span:
            continue
        stamp = re.match(r'\s*(\d{4})-(\d{2})-(\d{2})', span.get_text())
        if not stamp:
            continue
        items.append({'title': (a.get('title') or a.get_text()).strip(), 'date': '-'.join(stamp.groups()),
                      'url': a.get('href') or ''})
    return items


def parse_cn(list_page: str, today: Optional[date] = None) -> Tuple[Entries, List[str]]:
    """Un pays reçoit le dernier rappel valable à l'échelle du pays (niveau déduit de la formule) et, à part, le dernier
    rappel limité à une zone (niveau régional). Un rappel ne vise pas un pays dont le nom est suivi de « 周边 » (les
    abords : « 伊朗周边地区 »), et le nom « 中国 » (citoyens chinois) n'est jamais un pays visé."""
    today = today or date.today()
    items = cn_items(list_page)
    if len(items) < CN_MIN_ITEMS:
        raise ValueError(f'rappels chinois : {len(items)} rappels lus seulement (minimum {CN_MIN_ITEMS})')
    horizon = today - timedelta(days=CN_ACTIVE_DAYS)
    national: Dict[str, Tuple[str, int]] = {}
    regional: Dict[str, Tuple[str, int]] = {}
    unmapped: List[str] = []
    for item in items:
        title, day = item['title'], item['date']
        level = cn_level(title)
        if level is None:
            unmapped.append(f'sans formule reconnue : {title[:40]}')
            continue
        try:
            when = date.fromisoformat(day)
        except ValueError:
            continue
        if when < horizon or when > today + timedelta(days=2):
            continue
        found = [(iso, s, e) for iso, s, e in zh_countries(title) if iso != 'CN']
        if not found:
            continue
        tail = title[found[-1][2]:found[-1][2] + _CN_AFTER_NAME]
        partial = bool(_CN_REGION.search(_CN_WITH_SURROUNDINGS.sub('', tail)))      # « 伊朗及周边地区 » : le pays entier, et ses abords
        for iso, _start, end in found:
            after = title[end:end + 3]
            if after.startswith('周边'):
                continue
            target = regional if partial else national
            if iso not in target or day >= target[iso][0]:
                target[iso] = (day, level)
    out: Entries = {}
    for iso in set(national) | set(regional):
        nat_day, nat_level = national.get(iso, (None, 1))
        part_day, part_level = regional.get(iso, (None, 0))
        has_regional = part_level > nat_level
        out[iso] = entry(nat_level, partial=has_regional, regional_level=part_level if has_regional else None,
                         updated=max(d for d in (nat_day, part_day) if d))
    return out, unmapped


# ---------------------------------------------------------------------------------------------------------------
# France : onglet « Sécurité », rouge seulement
# ---------------------------------------------------------------------------------------------------------------

FR_MIN_READABLE = 0.75     # part des fiches dont le bloc « Zones de vigilance » doit se lire ; en dessous, panne
FR_MIN_WHOLE_RED = 5       # territoires entiers rouges attendus (13 le 7 octobre 2026) ; en dessous, la lecture est en doute
_FR_UPDATED = re.compile(r'Derni[èe]re actualisation le\s*(\d{2})/(\d{2})/(\d{4})')
_FR_RED = re.compile(r'formellement\s+d[ée]conseill|(?:zone|r[ée]gion)s?\s+(?:en\s+)?rouge|(?:plac|class)[ée]e?s?\s+en\s+rouge', re.I)
_FR_WHOLE_WORD = r"(?:l['’]ensemble|la\s+totalit[ée]|l['’]int[ée]gralit[ée])\s+(?:du|de\s+l[a’']\s*|de\s+la\s+)?\s*(?:territoire|pays)"
# « l'ensemble du territoire … est formellement déconseillé / placé en rouge » et « formellement déconseillé … l'ensemble du territoire »
_FR_WHOLE_RED = (
    re.compile(_FR_WHOLE_WORD + r"[^.]{0,90}?(?:formellement\s+d[ée]conseill|class[ée]e?\s+en\s+(?:zone\s+)?rouge|"
               r"plac[ée]e?\s+en\s+(?:zone\s+)?rouge|zone\s+rouge|en\s+rouge)", re.I),
    re.compile(r"formellement\s+d[ée]conseill[^.]{0,70}?" + _FR_WHOLE_WORD, re.I),
)
_FR_EXCEPTION = re.compile(r"ou\s+d[ée]conseill|sauf\s+raison|[àa]\s+l['’]exception|\bhors\b|\bhormis\b|\bsauf\b|"
                           r"non\s+compris|\bexcept", re.I)


def _fr_sentences(text: str) -> List[str]:
    return [s.strip() for s in re.split(r'(?<=[.!?])\s+', text) if s.strip()]


def fr_zone_text(page: str) -> Optional[str]:
    """Texte du bloc « Zones de vigilance » (après « Dernière actualisation le… », avant « Risques encourus ») ; None si
    la page n'a pas ce bloc."""
    soup = BeautifulSoup(page, 'html.parser')
    main = soup.find('main') or soup
    for tag in main.find_all(['script', 'style']):
        tag.decompose()
    text = re.sub(r'\s+', ' ', _html.unescape(main.get_text(' ')))
    start = text.find('Dernière actualisation le')
    if start < 0:
        return None
    end = text.find('Risques encourus', start)
    return text[start:end] if end > start else text[start:start + 4000]


_FR_NAMES_BY_LENGTH = sorted(FR_NAME_TO_ISO2, key=len, reverse=True)


def _fr_about_another_country(sentence: str, name: str) -> bool:
    """La phrase nomme-t-elle un AUTRE pays sans nommer celui de la fiche ? (fiche de la Géorgie : « il est formellement
    déconseillé de se rendre dans l'ensemble du territoire de la Russie » vise la Russie). Le plus long nom l'emporte et
    son texte est consommé : « Soudan » ne compte pas dans « Soudan du Sud »."""
    text = sentence.lower()
    own = False
    other = False
    for candidate in _FR_NAMES_BY_LENGTH:
        key = candidate.lower()
        pattern = r'(?<![\wÀ-ÿ])' + re.escape(key).replace(r'\-', '[ -]') + r'(?![\wÀ-ÿ])'
        if re.search(pattern, text):
            text = re.sub(pattern, ' ', text)
            if candidate == name:
                own = True
            else:
                other = True
    return other and not own


def fr_is_whole_red(sentence: str, name: str) -> bool:
    """Phrase qui déclare rouge le territoire ENTIER : « L'ensemble du territoire est formellement déconseillé »,
    « Tout déplacement au Niger est formellement déconseillé », « il est formellement déconseillé de se rendre dans
    l'ensemble du territoire de la Russie ». Toute exception (« à l'exception de », « hors », « ou déconseillée sauf raison
    impérative ») la disqualifie : c'est alors une zone rouge, pas le pays."""
    if not _FR_RED.search(sentence) or _FR_EXCEPTION.search(sentence):
        return False
    if _fr_about_another_country(sentence, name):
        return False
    if any(p.search(sentence) for p in _FR_WHOLE_RED):
        return True
    country = re.escape(name).replace(r'\-', '[ -]').replace(r'\ ', r'\s+')
    return bool(re.search(r"(?:tout|toute|tous|les)\s+(?:d[ée]placements?|voyages?)\s+(?:vers\s+|[àa]\s+|au\s+|aux\s+|en\s+|"
                          r"dans\s+(?:l[ea]\s+|l['’]|les\s+)?)?(?:l[ea]\s+|l['’])?" + country +
                          r"\b[^.]{0,40}?formellement\s+d[ée]conseill", sentence, re.I)) or bool(
        re.search(r"formellement\s+d[ée]conseill[ée]s?\s+de\s+se\s+rendre\s+(?:[àa]\s+|au\s+|aux\s+|en\s+|dans\s+(?:l[ea]\s+|l['’]))?"
                  r"(?:l[ea]\s+|l['’])?" + country + r"\b", sentence, re.I))


# « Il est formellement déconseillé de se déplacer à pied une fois la nuit tombée » (Guyana, en vigilance renforcée) est une
# consigne de conduite, pas une zone rouge.
_FR_CONDUCT = re.compile(r"formellement\s+d[ée]conseill[ée]e?s?\s+de\s+(?:se\s+d[ée]placer|sortir|circuler|marcher|voyager)\s+"
                         r"(?:[àa]\s+pied|seuls?|la\s+nuit|de\s+nuit|une\s+fois|en\s+(?:transports|bus|taxi|voiture))", re.I)


def _fr_marker_for_another_country(sentence: str, name: str, marker) -> bool:
    """« … appartient à Kaliningrad, en Russie (zone rouge) » (fiche de la Lituanie) : le rouge qualifie le pays nommé juste
    avant (« en <pays> »), pas celui de la fiche."""
    before = sentence[:marker.start()].rstrip(' (').lower()
    for candidate in _FR_NAMES_BY_LENGTH:
        if candidate == name:
            continue
        key = re.escape(candidate.lower()).replace(r'\-', '[ -]')
        if re.search(r"\b(?:en|au|aux|[àa])\s+(?:la\s+|le\s+|les\s+|l['’])?" + key + r"$", before):
            return True
    return False


def _fr_red_zone_sentence(sentence: str, name: str) -> bool:
    """Phrase qui désigne une zone rouge DU PAYS de la fiche (pas une consigne de conduite, pas le rouge d'un voisin)."""
    return any(not _FR_CONDUCT.match(sentence, m.start()) and not _fr_marker_for_another_country(sentence, name, m)
               for m in _FR_RED.finditer(sentence))


def fr_classify(zone_text: str, name: str) -> Optional[dict]:
    """Rouge seulement. Territoire entier rouge -> niveau 4 ; zones rouges sans territoire entier -> niveau national
    inconnu (1 par défaut), consigne partielle de niveau 4 ; sinon rien (aucune lecture fiable)."""
    updated = None
    stamp = _FR_UPDATED.search(zone_text)
    if stamp:
        updated = f'{stamp.group(3)}-{stamp.group(2)}-{stamp.group(1)}'
    sentences = _fr_sentences(zone_text)
    whole = next((s for s in sentences if fr_is_whole_red(s, name)), None)
    if whole is not None:
        return {'level': 4, 'partial': False, 'updated': updated, 'evidence': whole[:200]}
    zone = next((s for s in sentences if _fr_red_zone_sentence(s, name)), None)
    if zone is not None:
        return {'level': 1, 'partial': True, 'updated': updated, 'evidence': zone[:200]}
    return None


def parse_fr(pages: Dict[str, Optional[str]]) -> Tuple[Entries, List[str]]:
    """`pages` : {nom français de la fiche: HTML de l'onglet Sécurité, ou None si la fiche est absente ou en erreur}."""
    out: Entries = {}
    unreadable: List[str] = []
    seen, readable, whole = 0, 0, 0
    for name, page in pages.items():
        seen += 1
        if name not in FR_NAME_TO_ISO2:
            unreadable.append(f'{name} (nom inconnu)')
            continue
        zone = fr_zone_text(page) if page else None
        if zone is None:
            unreadable.append(name)
            continue
        readable += 1
        verdict = fr_classify(zone, name)
        if verdict is None:
            continue
        whole += verdict['level'] == 4
        for code in isos(FR_NAME_TO_ISO2[name]):
            merge(out, code, entry(verdict['level'], partial=verdict['partial'],
                                   regional_level=4 if verdict['partial'] else None, updated=verdict['updated']))
    if not seen or readable / seen < FR_MIN_READABLE:
        raise ValueError(f'fiches françaises : {readable} lisibles sur {seen} (minimum {int(FR_MIN_READABLE * 100)} %)')
    if whole < FR_MIN_WHOLE_RED:
        raise ValueError(f'fiches françaises : {whole} territoires entiers rouges lus seulement (minimum {FR_MIN_WHOLE_RED}) : '
                         'format probablement changé')
    return out, unreadable
