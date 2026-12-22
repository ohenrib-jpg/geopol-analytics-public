"""
Génère Flask/lib/russian_places.py : noms de lieux russes, en formes de base (pymorphy3), pour situer un article russe
(addendum 115, décisions de l'auteur du 23/11/2026).

Sources versionnées dans tools/ :
- cldr_ru_territories_49.0.0.csv : noms des pays du CLDR d'Unicode, version 49.0.0 (relevé du 23/11/2026) ;
- wikidata_ru_names_2026-11-23.csv : libellés, alias et capitales actuelles (P36 sans date de fin) des entités qui portent
  un code ISO 3166-1 alpha-2 (P297), en russe ;
- wikidata_ru_demonyms_2026-11-23.csv : gentilés (P1549) en russe ;
- wikidata_ru_subdivisions_2026-11-24.csv : divisions de premier niveau de la Russie et de l'Ukraine (code ISO 3166-2,
  P300), libellés et alias russes ; et trois entités russes sans code ISO (ДНР, ЛНР, Республика Крым), rattachées au
  code de l'oblast qu'elles revendiquent ;
- wikidata_ru_settlements_2026-11-24.csv : localités de Russie et d'Ukraine (P17) de 10 000 habitants ou plus (P1082),
  libellés et alias russes, division de premier niveau par P131 ;
- wikidata_ru_foreign_cities_2026-11-24.csv : villes (Q515) hors de Russie et d'Ukraine, de 100 000 habitants ou plus,
  libellé russe : un lieu de Russie ou d'Ukraine moins peuplé qu'une ville étrangère du même nom n'est pas retenu.

Règles :
- seuls les pays que le dictionnaire des lieux connaît déjà ; un nom que deux pays partagent (« Корея », « Конго ») n'est
  pas retenu (règle 8) ;
- alias : ni les sigles de moins de trois lettres (« РК », « КР »), ni un nom de continent (« Америка ») ;
- homonymes de mots courants, sans pays (absents plutôt que faux) : « Того » (« de cela »), « Перу » (« à la plume »),
  « Чад » (« vapeur »), « Чили » (« piment ») ;
- adjectifs (« немецкий », « китайский ») : Wikidata n'en relie que cinq à leur pays ; ils sont dérivés du nom du pays et
  de ses gentilés selon les suffixes réguliers (-ский, -ийский, -йский, -кий), puis gardés seulement si le dictionnaire de
  pymorphy3 les connaît comme adjectifs (décision de l'auteur : dérivation vérifiée, faute de table publiée) ;
- lieux des théâtres et villes : liste écrite ci-dessous, reliée aux lieux canoniques du dictionnaire (omega_zones) ;
- oblasts et localités (addendum 117, décisions de l'auteur du 24/11/2026) : toutes les formes attestées (libellés,
  alias, noms anciens : « Днепропетровск », « Артёмовск », « Луганщина ») mènent au même lieu, sans en préférer aucune.
  Territoires disputés : lieu de théâtre, jamais un pays (Donbass, Zaporijia, Kherson, Crimea ; Kharkiv pour son
  oblast) ; ailleurs, le pays. Écartés : un nom de personne (« Киров », « Пушкин », « Сталин » : nom de famille dans
  le dictionnaire), un adjectif (« Советский », « Мирный »), « Днепр » (le fleuve), une division administrative
  intermédiaire (район, община…). Un nom porté par des lieux différents désigne celui qu'un autre lieu de l'article
  confirme (même division), et à défaut le plus peuplé (décision de l'auteur du 24/11/2026 : un décompte cohérent dans
  son camp ; « Константиновка » du Donbass, 73 000 habitants, plutôt que celle de l'oblast de Zaporijjia). Un nom qui est aussi un nom commun (« Орёл », « Курган »,
  « Изюм ») ne compte qu'avec sa majuscule hors tête de phrase.
Priorités, comme omega_zones : lieu et ville 0, pays, gentilé et adjectif 1, région entière 2. Un pays, une capitale ou un
lieu doit porter une majuscule dans le texte ; un gentilé ou un adjectif s'écrit en minuscules en russe.

Usage : python tools/build_russian_places.py > Flask/lib/russian_places.py
"""
import collections
import csv
import os

from Flask.lib import omega_zones as z
from Flask.lib import sovereignty
from Flask.lib.russian import analyzer, lemmatize

HERE = os.path.dirname(os.path.abspath(__file__))
HOMONYMS = {'того': 'TG', 'перу': 'PE', 'чад': 'TD', 'чили': 'CL'}
CONTINENTS = {'америка', 'европа', 'африка', 'азия', 'австралия и океания'}
# Lieux des théâtres et villes (forme russe usuelle → lieu canonique du dictionnaire des lieux, ou code pays)
PLACES = {
    'сектор Газа': 'Gaza', 'Газа': 'Gaza', 'Западный берег': 'West Bank', 'Голанские высоты': 'Golan',
    'Персидский залив': 'Persian Gulf', 'Ормузский пролив': 'Hormuz', 'Красное море': 'Red Sea',
    'Баб-эль-Мандебский пролив': 'Bab-el-Mandeb', 'Аденский залив': 'Gulf of Aden', 'хуситы': 'Houthis',
    'Донбасс': 'Donbass', 'Крым': 'Crimea', 'Харьков': 'Kharkiv', 'Запорожье': 'Zaporijia', 'Черное море': 'Black Sea',
    'Тайваньский пролив': 'Taiwan Strait', 'Южно-Китайское море': 'South China Sea', 'Кашмир': 'Kashmir',
    'Сахель': 'Sahel', 'Кавказ': 'Caucasus', 'Нагорный Карабах': 'Haut-Karabakh', 'Карабах': 'Karabakh',
    'Ближний Восток': 'Middle East', 'Дарфур': 'Darfur',
    # Territoires à la souveraineté contestée, rattachés selon la classification de l'ONU, avec un repère (décisions de
    # l'auteur du 29/11/2026, addendum 123) ; leurs capitales désignent le même lieu
    'Абхазия': 'Abkhazia', 'Сухум': 'Abkhazia', 'Сухуми': 'Abkhazia', 'Южная Осетия': 'South Ossetia',
    'Цхинвал': 'South Ossetia', 'Цхинвали': 'South Ossetia', 'Приднестровье': 'Transnistria', 'Тирасполь': 'Transnistria',
    'Северный Кипр': 'Northern Cyprus',
    # Un détroit n'est pas le territoire qui le borde (Gibraltar, rattaché au Royaume-Uni ; addendum 122) : le nom est lu,
    # sans lieu ni pays (None), comme « Strait of Gibraltar » en écriture latine
    'Гибралтарский пролив': None,
    # Homonymes qui relèvent du même État (Seine-Saint-Denis, La Réunion) : l'État, comme au registre mondial (addendum 122)
    'Сен-Дени': 'FR',
    # Le pont de Crimée (mesure du 24/11/2026 : non reconnu, un article sur ses attaques prenait un lieu du corps)
    'Крымский мост': 'Crimea', 'Керченский мост': 'Crimea',
    # Villes (pays)
    'Санкт-Петербург': 'RU', 'Белгород': 'RU', 'Курск': 'RU', 'Брянск': 'RU', 'Одесса': 'UA', 'Херсон': 'Kherson',
    'Львов': 'UA', 'Донецк': 'Donbass', 'Луганск': 'Donbass', 'Тель-Авив': 'IL', 'Иерусалим': 'IL', 'Шанхай': 'CN',
}
REGIONS = {'Ближний Восток', 'Кавказ', 'Сахель'}
# Noms propres inconnus du dictionnaire de pymorphy3, qui ramène leurs formes déclinées à d'autres bases (« в Сухуме » →
# « сухум », « в Цхинвале » → « цхинвале », « на Северном Кипре » → « северн кипр » : essai du 29/11/2026) : toutes les
# clés de leur déclinaison mènent au lieu, sauf une clé déjà prise
DECLINED_PLACES = {'Сухум', 'Цхинвал', 'Северный Кипр'}
# Divisions de premier niveau rattachées à un lieu de théâtre (décision de l'auteur du 24/11/2026) : la Russie n'en a pas
# la possession de droit, l'Ukraine plus la possession de fait d'une grande part ; Kherson, nouveau lieu de théâtre
SUBDIVISION_PLACES = {'UA-14': 'Donbass', 'UA-09': 'Donbass', 'UA-23': 'Zaporijia', 'UA-65': 'Kherson',
                      'UA-43': 'Crimea', 'UA-40': 'Crimea', 'UA-63': 'Kharkiv'}
ADMIN_WORDS = {'район', 'община', 'поселение', 'округ', 'сельсовет', 'образование', 'совет', 'волость', 'агломерация',
               'улус', 'громада', 'кожуун', 'наслег'}
NOT_PLACES = {'Днепр'}                                   # le fleuve (décision de l'auteur du 24/11/2026)
# Noms de territoires (CLDR, Wikidata) qui sont aussi un nom de personne, de marque, un prénom ou un autre lieu : écartés
# (territoires rattachés à leur État, addendum 123 ; revue de la table du 29/11/2026 : « Дуглас », Douglas ; « Мэн », aussi
# le Maine ; « Мальвины », de forme de base « Мальвина », un prénom ; « Красный ручей », « Золотая речка », des villages
# de Russie ; « Сарния », une ville du Canada ; « Сен-Пьер », aussi à La Réunion et à la Martinique, que le registre
# mondial lit autrement). « Остров Мэн » et « Фолклендские острова » restent.
NOT_TERRITORY_NAMES = {'Дуглас', 'Мэн', 'Макдоналд', 'Мальвины', 'Диего-Гарсия', 'Красный ручей', 'Золотая речка',
                       'Сарния', 'Сен-Пьер'}
TERRITORY_CODES = frozenset(sovereignty.TERRITORIES)
# Localités rattachées à plusieurs divisions dans Wikidata (anciens rattachements) : division du rattachement sans date
# de fin (P131), vérifié sur Wikidata le 24/11/2026 (Krementchouk : par sa communauté urbaine)
SETTLEMENT_DIVISION = {'Мелитополь': 'UA-23', 'Кременчуг': 'UA-53', 'Сумы': 'UA-59'}


def key(name: str) -> str:
    return lemmatize(name, names=True)[0]


def adjectives(name: str, demonyms) -> set:
    """Adjectifs candidats, gardés s'ils sont connus de pymorphy3 comme adjectifs (forme de base identique)."""
    morph = analyzer()
    n = name.lower()
    cands = set()
    if ' ' not in n and '-' not in n:
        if n.endswith('ия'):
            cands |= {n[:-2] + 'ийский', n[:-2] + 'ский'}
        elif n.endswith(('а', 'я')):
            cands |= {n[:-1] + 'ский', n[:-1] + 'ийский'}
        elif n.endswith('й'):
            cands |= {n[:-1] + 'йский'}
        elif n.endswith('ь'):
            cands |= {n[:-1] + 'ьский'}
        else:
            cands |= {n + 'ский'}
    for d in demonyms:
        d = d.lower()
        if ' ' in d:
            continue
        cands |= {d + 'кий', d + 'ский'}
        if d.endswith('ец'):
            cands |= {d[:-2] + 'ский', d[:-2] + 'йский', d[:-2] + 'цкий'}
        if d.endswith(('анин', 'янин')):
            cands |= {d[:-4] + 'ский', d[:-4] + 'ийский'}
    kept = set()
    for c in cands:
        if morph.word_is_known(c) and any(p.tag.POS == 'ADJF' and p.normal_form == c for p in morph.parse(c)):
            kept.add(c)
    return kept


def build():
    known = set(z._all_codes(z._country_index(None)))
    names = collections.defaultdict(set)          # forme -> codes (pays nommés : priorité 1, majuscule exigée)
    capitals = collections.defaultdict(set)       # capitale -> codes (priorité 0, majuscule exigée)
    with open(os.path.join(HERE, 'cldr_ru_territories_49.0.0.csv'), encoding='utf-8') as fh:
        for r in csv.DictReader(fh):
            cc = r['code'][:2]
            if cc in known:
                names[r['name'].split(' (')[0].replace(' - ', '-')].add(cc)
    with open(os.path.join(HERE, 'wikidata_ru_names_2026-11-23.csv'), encoding='utf-8') as fh:
        for r in csv.DictReader(fh):
            if r['iso'] not in known:
                continue
            if r['kind'] == 'capital':
                capitals[r['name']].add(r['iso'])
            elif r['kind'] == 'label' or (len(r['name'].replace(' ', '')) >= 3 and r['name'].lower() not in CONTINENTS):
                names[r['name']].add(r['iso'])
    demonyms = collections.defaultdict(set)
    with open(os.path.join(HERE, 'wikidata_ru_demonyms_2026-11-23.csv'), encoding='utf-8') as fh:
        for r in csv.DictReader(fh):
            if r['iso'] in known:
                demonyms[r['d']].add(r['iso'])
    by_cc = collections.defaultdict(set)
    for d, ccs in demonyms.items():
        for cc in ccs:
            by_cc[cc].add(d)
    adj = collections.defaultdict(set)
    for name, ccs in names.items():
        for cc in ccs:
            for a in adjectives(name, by_cc.get(cc, ())):
                adj[a].add(cc)
    entries, codes = {}, collections.defaultdict(set)
    shared, excluded, ambiguous = {}, {}, {}
    for table, priority, lower_ok in ((capitals, 0, False), (names, 1, False), (demonyms, 1, True), (adj, 1, True)):
        for form, ccs in table.items():
            if form in NOT_TERRITORY_NAMES:
                continue
            if ccs & TERRITORY_CODES and ccs - TERRITORY_CODES:
                # la capitale d'un territoire ne prend pas le nom de celle d'un État (« Кингстон » : la Jamaïque, pas
                # l'île Norfolk ; « Джорджтаун » : le Guyana, pas les îles Caïmans), comme au registre mondial
                ccs = ccs - TERRITORY_CODES
            k = key(form)
            if not k:
                continue
            codes[k] |= ccs
            entries.setdefault(k, ('cc', sorted(ccs)[0], priority, lower_ok, form))
    for k, ccs in codes.items():
        if len(ccs) > 1:
            shared[k] = tuple(sorted(ccs))
    for k, cc in HOMONYMS.items():
        excluded[k] = cc
    out = {k: v for k, v in entries.items() if k not in shared and k not in excluded}
    places, iso_of, head, population = settlements(set(out) | set(shared) | set(excluded))
    for k, v in places.items():
        if len(v) == 1:
            place, form = next(iter(v.items()))
            kind = 'cc' if len(place) == 2 and place.isupper() else 'place'
            out[k] = (kind, place, 0, False, form)
        else:
            ambiguous[k] = tuple(sorted((p, tuple(sorted(iso_of[(k, p)])), population[(k, p)]) for p in v))
    for form, place in PLACES.items():
        k = key(form)
        priority = 2 if form in REGIONS else 0
        kind = 'none' if place is None else ('cc' if len(place) == 2 and place.isupper() else 'place')
        out[k] = (kind, place, priority, form[:1].islower(), form)
        ambiguous.pop(k, None)                    # liste écrite : décision de l'auteur (« Донецк »)
    for form in sorted(DECLINED_PLACES):
        for k in sorted(keys_of(form)):
            if k not in out and k not in ambiguous and k not in shared:
                out[k] = out[key(form)]
    iso = {k: tuple(sorted(i)) for k, i in iso_of.items() if isinstance(k, str) and k in out}
    for form, place in PLACES.items():
        sub = sorted(c for c, p in SUBDIVISION_PLACES.items() if p == place)
        if sub:
            iso[key(form)] = tuple(sub)
    return out, shared, excluded, ambiguous, iso, sorted(k for k in head if k in out or k in ambiguous)


def clean(name: str) -> str:
    name = name.replace('\u0301', '').split(' (')[0].strip()
    return name[3:] if name.startswith('г. ') else name


def acceptable(name: str):
    """(gardé, nom commun homonyme) pour un nom de lieu : écarté s'il est vide, en minuscules, chiffré, une division
    intermédiaire, un nom de famille ou un adjectif du dictionnaire."""
    if len(name.replace(' ', '')) < 3 or not name[:1].isupper() or any(c.isdigit() for c in name):
        return False, False
    if name in NOT_PLACES or name.split()[-1].lower() in ADMIN_WORDS:
        return False, False
    if ' ' in name or '-' in name:
        return True, False
    morph = analyzer()
    low = name.lower()
    if not morph.word_is_known(low):
        return True, False
    parses = morph.parse(low)
    geo = sum(p.score for p in parses if 'Geox' in p.tag)
    person = sum(p.score for p in parses if {'Surn', 'Name', 'Patr'} & set(p.tag.grammemes))
    adjective = sum(p.score for p in parses if p.tag.POS == 'ADJF')
    if (person and person >= geo) or adjective >= max(geo, 1e-9):
        return False, False                            # « Владимир », « Гусев », « Советский » ; pas « Ростов »
    return True, any(p.tag.POS == 'NOUN' and not ({'Geox', 'Surn', 'Name', 'Patr'} & set(p.tag.grammemes))
                     for p in parses)


CASES = ('nomn', 'gent', 'datv', 'accs', 'ablt', 'loct')


def keys_of(name: str) -> set:
    """Clés d'un nom de lieu telles que la lecture d'un texte les produit, à tous les cas, en tête de phrase et dans la
    phrase : la forme de base d'un mot dépend de sa forme (« Кривой Рог » en tête donne « кривая рог », « по Кривому
    Рогу » donne « кривои рог »)."""
    morph = analyzer()
    words = name.split()
    found = {key(name)}
    for case in CASES:
        forms = []
        for i, w in enumerate(words):
            parses = morph.parse(w.lower())
            prefer = 'ADJF' if i < len(words) - 1 else None    # « Кривой Рог » : l'adjectif, pas « кривая »
            best = (next((p for p in parses if prefer and p.tag.POS == prefer), None)
                    or next((p for p in parses if 'Geox' in p.tag), parses[0]))
            inflected = best.inflect({case}) if best.tag.POS in ('NOUN', 'ADJF') else None
            word = inflected.word if inflected else w.lower()
            forms.append(word[:1].upper() + word[1:] if w[:1].isupper() else word)
        phrase = ' '.join(forms)
        found.add(lemmatize(phrase)[0])
        found.add(' '.join(lemmatize('в ' + phrase)[0].split()[1:]))
    return {k for k in found if k}


FUNCTION_WORDS = {'NPRO', 'PREP', 'CONJ', 'PRCL', 'INTJ', 'ADVB', 'NUMR', 'PRED', 'COMP', 'INFN', 'VERB'}
ADJECTIVE_ENDINGS = ('ий', 'ый', 'ой', 'ая', 'ое', 'ее', 'яя', 'ые', 'ие', 'ии', 'ыи', 'ои')


def valid_key(k: str, base: bool = True) -> bool:
    """Une clé produite par la déclinaison d'un nom est-elle sûre ? Non si un de ses mots fait moins de trois lettres,
    si c'est un mot-outil, un verbe, un nom de personne ou un adjectif plus probable qu'un lieu (mesure du 24/11/2026 :
    « Мы » venait d'un nom décliné, « Сталина » de « Сталино », l'ancien nom de Donetsk)."""
    words = k.split()
    if any(len(w) < 3 for w in words):
        return False
    if len(words) > 1:
        return True
    morph = analyzer()
    parses = morph.parse(k)
    if parses and parses[0].tag.POS in FUNCTION_WORDS:
        return False
    geo = sum(p.score for p in parses if 'Geox' in p.tag)
    person = sum(p.score for p in parses if {'Surn', 'Name', 'Patr'} & set(p.tag.grammemes))
    adjective = sum(p.score for p in parses if p.tag.POS == 'ADJF')
    if (person and person >= geo) or (adjective > geo and morph.word_is_known(k)):
        return False
    if not base and morph.word_is_known(k) and geo == 0:
        return False                                   # forme déclinée qui est un autre mot (« Озёры » → « озеро »)
    return not (k.endswith(ADJECTIVE_ENDINGS) and geo == 0)    # « тихорецкии » : un adjectif inconnu du dictionnaire


def foreign_cities() -> dict:
    """Clés des villes étrangères de 100 000 habitants ou plus (Wikidata) : {clé: population}. Un lieu de Russie ou
    d'Ukraine moins peuplé qu'une ville étrangère du même nom n'est pas retenu (« Нью-Йорк », village de l'oblast de
    Donetsk : mesure du 24/11/2026)."""
    found = {}
    with open(os.path.join(HERE, 'wikidata_ru_foreign_cities_2026-11-24.csv'), encoding='utf-8') as fh:
        for r in csv.DictReader(fh):
            for k in keys_of(clean(r['name'])):
                found[k] = max(found.get(k, 0), int(r['population']))
    return found


def settlements(taken):
    """Oblasts et localités : {clé: {lieu: forme}}, {(clé, lieu) ou clé: codes ISO}, clés homonymes de noms communs.
    Une clé déjà prise (pays, capitale, gentilé, adjectif) garde son sens. Quand une clé désigne des lieux différents,
    le nom actuel d'un lieu (libellé) l'emporte sur l'autre nom ou l'ancien nom d'un autre (alias : « Новороссийск »,
    le port, et non l'ancien nom de Dnipro), et le nom même d'un lieu sur la forme déclinée du nom d'un autre
    (« Самара », la ville, et non le génitif de « Самар ») ; sinon la clé est ambiguë."""
    def place_of(code):
        return SUBDIVISION_PLACES.get(code) or code[:2]
    candidates = collections.defaultdict(dict)     # clé -> lieu -> {'form', 'base', 'codes'}
    head = set()
    foreign = foreign_cities()

    def add(name, codes, population=None, label=False):
        name = clean(name)
        codes = [SETTLEMENT_DIVISION[name]] if name in SETTLEMENT_DIVISION else codes
        ok, common = acceptable(name)
        targets = {place_of(c) for c in codes}
        if not ok or len(targets) != 1:
            return
        place = targets.pop()
        base = key(name)
        for k in keys_of(name):
            if k in taken or not valid_key(k, k == base):
                continue
            if population is not None and foreign.get(k, 0) > population:
                continue                                   # « Нью-Йорк » : la ville étrangère, plus peuplée
            c = candidates[k].setdefault(place, {'form': name, 'base': False, 'label': False, 'codes': set(),
                                                 'population': 0, 'label_population': 0})
            c['base'] = c['base'] or k == base
            c['label'] = c['label'] or (k == base and label)
            size = population if population is not None else 0
            c['population'] = max(c['population'], size)
            if k == base and label:
                c['label_population'] = max(c['label_population'], size)
            c['codes'] |= set(codes)
            if common:
                head.add(k)
    with open(os.path.join(HERE, 'wikidata_ru_subdivisions_2026-11-24.csv'), encoding='utf-8') as fh:
        for r in csv.DictReader(fh):
            add(r['name'], [r['iso']], label=r['kind'] == 'label')
    with open(os.path.join(HERE, 'wikidata_ru_settlements_2026-11-24.csv'), encoding='utf-8') as fh:
        for r in csv.DictReader(fh):
            if r['iso']:
                add(r['name'], r['iso'].split('|'), int(r['population'] or 0), r['kind'] == 'label')
    places = collections.defaultdict(dict)
    iso_of = collections.defaultdict(set)
    population = {}
    for k, by_place in candidates.items():
        labelled = {p: c for p, c in by_place.items() if c['label']}
        based = {p: c for p, c in by_place.items() if c['base']}
        kept = labelled if len(labelled) == 1 else (based if len(based) == 1 else (labelled or based or by_place))
        for p, c in kept.items():
            places[k][p] = c['form']
            iso_of[(k, p)] |= c['codes']
            iso_of[k] |= c['codes']
            population[(k, p)] = c['label_population'] if kept is labelled else c['population']
    return places, iso_of, head, population


if __name__ == '__main__':
    out, shared, excluded, ambiguous, iso, head = build()
    print('"""\nFlask/lib/russian_places.py — GÉNÉRÉ par tools/build_russian_places.py (ne pas éditer à la main).')
    print('Lieux russes en formes de base (addendum 115) : clé -> (genre, pays ou lieu canonique, priorité, minuscule')
    print("permise, forme d'origine). Sources : CLDR 49.0.0, Wikidata (23/11/2026), adjectifs dérivés et vérifiés.")
    print("Genres : 'cc' (pays), 'place' (lieu canonique), 'none' (nom lu sans lieu ni pays : un détroit).")
    print('"""\n\nfrom typing import Dict, Optional, Tuple\n')
    print('RU_PLACES: Dict[str, Tuple[str, Optional[str], int, bool, str]] = {')
    for k in sorted(out):
        print(f'    {k!r}: {out[k]!r},')
    print('}\n')
    print('# Formes partagées par plusieurs pays : non retenues (règle 8)')
    print('RU_SHARED: Dict[str, tuple] = {')
    for k in sorted(shared):
        print(f'    {k!r}: {shared[k]!r},')
    print('}')
    print('# Homonymes de mots courants : aucun pays')
    print(f'RU_HOMONYMS = {excluded!r}')
    print('# Noms portés par des lieux différents (addendum 117) : (lieu, divisions ISO 3166-2, population). Le lieu dont')
    print("# un autre lieu de l'article partage la division ; à défaut, le plus peuplé (décision de l'auteur du 24/11/2026)")
    print('RU_AMBIGUOUS: Dict[str, tuple] = {')
    for k in sorted(ambiguous):
        print(f'    {k!r}: {ambiguous[k]!r},')
    print('}')
    print('# Divisions (ISO 3166-2) de chaque oblast, localité ou lieu de théâtre, pour confirmer un homonyme')
    print('RU_ISO: Dict[str, tuple] = {')
    for k in sorted(iso):
        print(f'    {k!r}: {iso[k]!r},')
    print('}')
    print('# Noms qui sont aussi des noms communs (« Орёл », l\'aigle) : comptés avec leur majuscule hors tête de phrase')
    print(f'RU_HEAD_SENSITIVE = frozenset({head!r})')
