"""
Génère Flask/lib/world_places.json.gz : le registre mondial des lieux en écriture latine (anglais, français et autres
graphies attestées), pour situer un article que les tables écrites d'omega_zones ne situent pas (registre des lieux,
phase 1 ; décisions de l'auteur du 27/11/2026 : GeoNames, seuil de 15 000 habitants, règle automatique).

Sources versionnées dans tools/world_places/ (relevé du 27/11/2026) :
- geonames_cities15000_2026-11-27.tsv.gz : localités de 15 000 habitants ou plus de GeoNames (cities15000, licence
  CC BY 4.0, https://www.geonames.org) : identifiant, nom, nom ASCII, pays, division de premier niveau, population,
  classe de lieu ;
- geonames_admin1_2026-11-27.tsv : divisions de premier niveau de GeoNames (admin1CodesASCII) ;
- geonames_alternatenames_2026-11-27.tsv.gz : autres noms de ces localités et divisions (alternateNamesV2), en
  écriture latine dans toutes les langues, et en cyrillique (russe, ukrainien, sans langue) pour la phase suivante :
  identifiant, langue, nom, et les marques de GeoNames (préféré, court, familier, ancien) ;
- wikidata_person_names_2026-11-27.tsv.gz : pour les noms du registre, le nombre de personnes de Wikidata qui les
  portent comme nom de famille (P734) ou prénom (P735), libellés mul, en, fr (requête QLever du 27/11/2026) ;
- wikidata_brands_2026-11-27.tsv.gz : libellés et alias (mul, en, fr) des entreprises et marques de Wikidata qui ont au
  moins 20 articles Wikipédia (sitelinks), restreints aux noms du registre ;
- wikidata_place_fame_2026-11-27.tsv.gz : pour chaque lieu (identifiant GeoNames, P1566), le nombre d'articles
  Wikipédia de son élément Wikidata (tools/fetch_world_senses.py --places ; 29 418 lieux sur 35 238 trouvés) ;
- wikidata_famous_people_2026-11-27.tsv.gz : pour chaque nom de personne du registre, le nombre d'articles Wikipédia
  de la personne la plus connue qui le porte (tools/fetch_world_senses.py --people) ;
- wikidata_senses_2026-11-27.tsv.gz : pour chaque nom, le nombre d'articles Wikipédia de l'élément le plus connu qui le
  porte, parmi les lieux (P625) et parmi le reste (tools/fetch_world_senses.py, service Wikidata du 27/11/2026) ;
- tools/dictionaries/ : dictionnaires Hunspell anglais (SCOWL, licence en.license) et français (Grammalecte, MPL 2.0),
  dépôt wooorm/dictionaries.

Règles :
- localités habitées (classes PPL*), sauf les quartiers d'une ville (PPLX) et les lieux historiques, abandonnés ou
  détruits (PPLH, PPLQ, PPLW, PPLCH) ; et divisions de premier niveau ;
- tous les noms attestés en écriture latine (nom, nom ASCII, autres noms, anciens noms compris), sauf les noms
  familiers (« Paname ») et les codes (aéroports, postes) : la presse russe en anglais écrit « Kharkov », « Lugansk »,
  que GeoNames n'étiquette pas comme anglais ;
- un nom que les tables écrites d'omega_zones connaissent garde leur sens (pays, capitales, États américains, lieux des
  théâtres, homonymes déjà tranchés) ;
- territoires disputés : lieu de théâtre, jamais un pays, comme la table russe (Donbass, Zaporijia, Kherson, Crimea,
  Kharkiv pour son oblast ; Gaza et West Bank) ; ailleurs, le pays de GeoNames ; un pays que le dictionnaire des lieux ne
  connaît pas : aucun ;
- écartés (absents plutôt que faux) : un continent (« Africa », autre nom d'un gouvernorat tunisien) ; un nom dont le
  sens le plus connu n'est pas un lieu : l'élément de Wikidata le plus connu qui le porte (libellé ou alias, anglais
  ou français ; nombre d'articles Wikipédia) n'a pas de coordonnées et l'est plus que le lieu sous le plus connu de ses
  noms (« Hamas », « Iskander », « Vulcan », « MAGA », « Toyota » : mesure du 27/11/2026 ; « Köln » reste Cologne), ou
  dont la personne la plus connue qui le porte (nom de famille ou prénom) l'est plus (« Obama », « Mandela »,
  « Jackson », « Lincoln » ; « Florence », « Houston » restent des villes) ; un
  nom de moins de quatre lettres qui est un mot courant (« Les », autre nom de Lezhë) ; un nom de moins de quatre
  lettres ou un mot courant de l'anglais (Hunspell) qui n'est pas lui-même le nom d'un lieu notable dans Wikidata (moins
  de NOTABLE articles Wikipédia : « Union », « Hope », « As ») ;
- écartés aussi : un nom fait de mots courants qu'un lieu deux fois plus connu porte hors du registre (bâtiment, île :
  « Maison Blanche », « Long Island ») ; un nom de cinq lettres au plus plus connu comme autre chose (« Otan ») ;
- comptés en milieu de phrase seulement, hors titre à majuscules, ni en tête de phrase ni après un autre mot à
  majuscule : un mot courant anglais ou un nom court d'un lieu notable (« Hamburg », « Manila », « Nice », « Qom ») ;
- comptés hors des titres à majuscules seulement : un nom composé dont tous les mots sont des mots courants (« Cape
  Town », « Salt Lake City ») ; écarté s'il n'est qu'un ancien nom (« White House », traduction ancienne du nom de
  Casablanca) ;
- comptés seulement après une préposition de lieu (« in Florence », « à Nancy ») : un mot courant du français
  (« Vienne », « Sens »), un nom de personne porté par au moins 50 personnes dans Wikidata (« Jackson », « Lincoln »,
  « Florence »), le nom d'une entreprise ou d'une marque connue (« Toyota », « Nokia ») ;
- autres noms d'une division : anglais et français seulement (« Lagos » est aussi le nom espagnol d'un État du Soudan
  du Sud) ;
- un nom que portent des lieux de pays ou de théâtres différents : le nom de GeoNames d'un lieu ou son nom dans une
  langue l'emporte sur la variante sans langue ou l'ancien nom d'un autre lieu (« Pokrovsk », du Donbass, et non une
  variante du nom d'Engels) ; sinon le nom est homonyme (« Vienne » : l'Autriche ou l'Isère), et la lecture (omega_zones) le tranche : le lieu qu'un autre lieu de
  l'article confirme (même pays ou même division), à défaut le plus peuplé s'il l'est nettement (WORLD_DOMINANCE) et
  s'il est aussi au moins aussi connu que le suivant (articles Wikipédia), et rien quand l'un des lieux est une division
  sans population ;
- les entités sans code GeoNames que la table russe rattache déjà à une division (républiques « populaires » de Donetsk
  et de Lougansk, « République de Crimée ») : noms longs seulement.

Usage : PYTHONPATH=. python3 tools/build_world_places.py   (écrit Flask/lib/world_places.json.gz et un résumé)
"""
import collections
import csv
import gzip
import io
import json
import os
import re
import sys

from Flask.lib import omega_zones as z

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, 'world_places')
DICTS = os.path.join(HERE, 'dictionaries')
DATE = '2026-11-27'
# Compléments des tables Wikidata pour les noms et les lieux entrés après le relevé de DATE (territoires rattachés à
# leur État, décisions de l'auteur du 29/11/2026, addendum 122) : tools/fetch_world_senses.py --supplement <date>.
# Chaque table lit son relevé de DATE puis ses compléments ; un nom relevé deux fois garde la plus grande valeur.
SUPPLEMENTS = ('2026-11-29',)
# Territoires admis au registre le 29/11/2026 (leurs lieux n'y étaient pas le 27/11 ; les autres territoires, déjà
# présents comme pays du dictionnaire des lieux, gardent leurs entrées). Mesure du 29/11/2026 avant ces deux règles :
# - leurs divisions sont des paroisses, communes, villages ou îles sans population (Jersey, Guernesey, île de Man,
#   Mayotte, Guam, Porto Rico, Mariannes) ; un homonyme dont l'un des lieux est une division sans population ne désigne
#   rien : « Sada » (commune de Mayotte) effaçait Saada du Yémen, « Rota » (Mariannes) la base de Rota en Espagne,
#   « Asan » (Guam) la ville coréenne ; « Saint Martin » (paroisses de Guernesey et Jersey) l'île des Antilles. Leurs
#   divisions n'entrent pas, sauf celle qui est le territoire entier (« Réunion ») ; leurs villes entrent ;
# - le nom de GeoNames d'un de leurs lieux l'emportait par son seul rang sur la variante d'un lieu d'un autre pays
#   (« El Marsa » : du port de Laâyoune et non plus de La Marsa, Tunisie ; « Saint Laurent » : d'une paroisse de Jersey) ;
#   il ne l'emporte plus seul : les autres lieux restent ses homonymes, que la population, la notoriété et l'article
#   tranchent (omega_zones : des homonymes du même État désignent cet État, « Saint-Denis » → France).
ADMITTED_2026_11_29 = frozenset({'AS', 'AX', 'BV', 'CC', 'CX', 'EH', 'FK', 'FO', 'GG', 'GI', 'GS', 'GU', 'HM', 'IM',
                                 'IO', 'JE', 'MP', 'NF', 'PM', 'PN', 'PR', 'RE', 'SJ', 'TF', 'TK', 'UM', 'VI', 'WF',
                                 'YT'})
OUT = os.path.join(HERE, '..', 'Flask', 'lib', 'world_places.json.gz')

EXCLUDED_CLASSES = {'PPLX', 'PPLH', 'PPLQ', 'PPLW', 'PPLCH'}
FAMILIAR, HISTORIC = 5, 6                          # colonnes « familier » et « ancien » de l'extrait des autres noms
NAMED, VARIANT, OLD = 2, 1, 0                      # nom de GeoNames ou nom d'une langue ; variante sans langue ; ancien nom
DIVISION_LANGUAGES = {'en', 'fr'}                  # autres noms d'une division : anglais et français seulement
# Divisions de GeoNames rattachées à un lieu de théâtre (décisions de l'auteur du 24/11/2026, comme la table russe ;
# Gaza et la Cisjordanie selon PLACE_COUNTRIES, la « Judea and Samaria Area » israélienne comprise)
# Entités sans code GeoNames, rattachées à la division qu'elles revendiquent, comme dans la table russe (ДНР, ЛНР,
# Республика Крым) ; les sigles (« DPR » : aussi le parlement indonésien) ne sont pas retenus (règle 8)
CLAIMED = {"Donetsk People's Republic": 'UA.05', "Lugansk People's Republic": 'UA.14',
           "Luhansk People's Republic": 'UA.14', 'Republic of Crimea': 'UA.11',
           'République populaire de Donetsk': 'UA.05', 'République populaire de Lougansk': 'UA.14',
           'République de Crimée': 'UA.11'}
THEATRE_ADMIN1 = {'UA.05': 'Donbass', 'UA.14': 'Donbass', 'UA.26': 'Zaporijia', 'UA.08': 'Kherson',
                  'UA.11': 'Crimea', 'UA.20': 'Crimea', 'UA.07': 'Kharkiv',
                  'PS.GZ': 'Gaza', 'PS.WE': 'West Bank', 'IL.WE': 'West Bank'}
PERSON_THRESHOLD = 50                              # personnes de Wikidata qui portent le nom
MIN_LETTERS = 4
CREDIBLE = 20                                      # notoriété relevée crédible (l'identifiant GeoNames mène parfois à
                                                   # un élément mineur : Port-au-Prince, 1 article)
SHADOW = 2                                         # homonyme hors du registre deux fois plus connu : il masque le lieu
NOTABLE = 50                                       # articles Wikipédia d'un lieu notable (nom court, mot courant anglais)
# Continents (mesure du 27/11/2026 : « Africa » est aussi un autre nom d'un gouvernorat tunisien, « Asia » d'une
# province philippine) : un continent ne désigne aucun pays
CONTINENTS = {'africa', 'afrique', 'europe', 'asia', 'asie', 'america', 'amerique', 'americas', 'ameriques', 'oceania',
              'oceanie', 'antarctica', 'antarctique', 'eurasia', 'eurasie', 'north america', 'south america',
              'latin america', 'central america', 'amerique du nord', 'amerique du sud', 'amerique latine',
              'amerique centrale'}
FUNCTION_WORDS = {'of', 'the', 'and', 'on', 'upon', 'de', 'du', 'des', 'la', 'le', 'les', 'l', 'd', 'el', 'al', 'en',
                  'sur', 'et', 'y', 'am', 'an', 'der', 'im', 'in', 'del', 'di', 'da', 'do', 'dos', 'das', 'los', 'las'}


def _open(name):
    path = os.path.join(SRC, name)
    return gzip.open(path, 'rt', encoding='utf-8') if name.endswith('.gz') else open(path, encoding='utf-8')


def _latin(name: str) -> bool:
    import unicodedata
    plain = unicodedata.normalize('NFKD', name)
    return bool(re.search('[A-Za-z]', name)) and all(c < 'ɐ' or unicodedata.combining(c) for c in plain)


def dictionaries():
    from spylls.hunspell import Dictionary
    return Dictionary.from_files(os.path.join(DICTS, 'en')), Dictionary.from_files(os.path.join(DICTS, 'fr'))


def curated_keys():
    """Noms que les tables écrites connaissent déjà : ils gardent leur sens."""
    _pattern, entries, _display, _states = z._gazetteer(None)
    return set(entries) | set(z.AMBIGUOUS) | set(z.COMMON_SENSES)


def _rows(table):
    """Lignes d'une table Wikidata : son relevé de DATE, puis ses compléments (SUPPLEMENTS) s'ils existent."""
    for date in (DATE,) + SUPPLEMENTS:
        name = f'{table}_{date}.tsv.gz'
        if date != DATE and not os.path.exists(os.path.join(SRC, name)):
            continue
        with _open(name) as fh:
            yield from csv.DictReader(fh, delimiter='\t')


def senses():
    """Noms de personnes (nombre de porteurs) et noms d'entreprises ou de marques, en clés normalisées."""
    people = collections.Counter()
    for r in _rows('wikidata_person_names'):
        people[z._norm(r['label'])] = max(people[z._norm(r['label'])], int(r['people']))
    brands = {z._norm(r['label']) for r in _rows('wikidata_brands')}
    return people, brands


def read_places():
    """{identifiant: (pays, division, population ou None, nom)} et {identifiant: {nom latin: rang}} (rang : NAMED,
    VARIANT ou OLD)."""
    # Pays du dictionnaire des lieux, et territoires rattachés à leur État (addendum 122 : leurs villes entrent au
    # registre avec leur propre code, qui départage les homonymes ; omega_zones les rattache à leur État)
    from Flask.lib.sovereignty import TERRITORIES
    known = set(z._all_codes(z._country_index(None))) | set(TERRITORIES)
    places, names = {}, collections.defaultdict(dict)

    def add(pid, name, rank):
        names[pid][name] = max(names[pid].get(name, OLD), rank)
    with _open(f'geonames_cities15000_{DATE}.tsv.gz') as fh:
        for r in csv.DictReader(fh, delimiter='\t'):
            if r['class'] in EXCLUDED_CLASSES or r['country'] not in known:
                continue
            places[r['id']] = (r['country'], f"{r['country']}.{r['admin1']}", int(r['population']), r['name'])
            add(r['id'], r['name'], NAMED)
            add(r['id'], r['asciiname'], NAMED)
    with _open(f'geonames_admin1_{DATE}.tsv') as fh:
        rows = list(csv.DictReader(fh, delimiter='\t'))
    divisions = collections.Counter(r['code'].split('.')[0] for r in rows)
    with _open(f'geonames_admin1_{DATE}.tsv') as fh:
        for r in csv.DictReader(fh, delimiter='\t'):
            cc = r['code'].split('.')[0]
            if cc in ADMITTED_2026_11_29 and divisions[cc] > 1:
                continue                                   # paroisse, commune, village d'un territoire (voir plus haut)
            if cc in known:
                places[r['id']] = (cc, r['code'], None, r['name'])
                add(r['id'], r['name'], NAMED)
                add(r['id'], r['asciiname'], NAMED)
    with _open(f'geonames_alternatenames_{DATE}.tsv.gz') as fh:
        for line in fh:
            f = line.rstrip('\n').split('\t')
            if f[0] not in places or f[FAMILIAR] == '1' or not _latin(f[2]):
                continue
            if places[f[0]][2] is None and f[1] not in DIVISION_LANGUAGES:
                continue                                   # « Lagos », nom espagnol de l'État des Lacs (Soudan du Sud)
            add(f[0], f[2], OLD if f[HISTORIC] == '1' else (NAMED if f[1] else VARIANT))
    for i, (name, admin1) in enumerate(sorted(CLAIMED.items())):
        places[f'claimed{i}'] = (admin1.split('.')[0], admin1, None, name)
        add(f'claimed{i}', name, NAMED)
    return places, names


def place_of(cc: str, admin1: str) -> str:
    return THEATRE_ADMIN1.get(admin1) or cc


def build():
    en, fr = dictionaries()
    taken = curated_keys()
    people, brands = senses()
    places, names = read_places()
    candidates = collections.defaultdict(dict)        # clé -> lieu -> [pays, divisions, population, rang, notoriété]
    forms = collections.defaultdict(set)
    dropped = collections.Counter()
    wiki = wikidata_senses()
    famous = famous_people()
    own = place_fame()
    for pid, (cc, admin1, population, _name) in places.items():
        place = place_of(cc, admin1)
        # notoriété du lieu : articles Wikipédia du lieu le plus connu qui porte l'un de ses noms (« Cologne » pour Köln)
        fame = max((wiki.get(n, (0, 0))[0] for n in names[pid]), default=0)
        for name, rank in names[pid].items():
            k = z._norm(name)
            if not k or any(ch.isdigit() for ch in k):
                continue
            if k in taken:
                dropped['tables écrites'] += 1
                continue
            if k in CONTINENTS:
                dropped['continent'] += 1
                continue
            if len(k.replace(' ', '')) < MIN_LETTERS and fame < NOTABLE:
                dropped['moins de quatre lettres, lieu peu connu'] += 1
                continue
            c = candidates[k].setdefault(place, [cc, set(), None, OLD, 0, 0])
            c[4] = max(c[4], fame)
            c[5] = max(c[5], own.get(pid, 0))
            c[1].add(admin1)
            if population is not None:
                c[2] = max(c[2] or 0, population)
            c[3] = max(c[3], rank)
            forms[k].add(name)
    common_en = {}

    def english(word):
        if word not in common_en:
            common_en[word] = en.lookup(word)
        return common_en[word]

    out, ambiguous, head, titled, strict = {}, {}, [], [], []
    stats = collections.Counter()
    for k, by_place in candidates.items():
        # le nom de GeoNames d'un lieu ou son nom dans une langue l'emporte sur la variante sans langue ou l'ancien nom
        # d'un autre lieu (« Pokrovsk », du Donbass, et non la variante du nom d'Engels) ; pas sur le nom d'une langue :
        # « Vienne » est aussi le nom français de Vienne d'Autriche (essai du 27/11/2026 : la règle de la table russe,
        # libellé avant alias, la donnait à l'Isère)
        best = max(c[3] for c in by_place.values())
        top = {p: c for p, c in by_place.items() if c[3] == best}
        # un lieu d'un territoire admis le 29/11/2026 ne prend jamais seul un nom par son rang : les autres lieux restent
        # ses homonymes (« El Marsa » : La Marsa de Tunisie et le port de Laâyoune)
        if len(top) < len(by_place) and all(c[0] in ADMITTED_2026_11_29 for c in top.values()):
            top = by_place
        by_place = top
        words = k.split()
        lowered = {f.lower() for f in forms[k]} | {k}
        fame = max(c[4] for c in by_place.values())
        other = max((wiki[f][1] for f in forms[k] if f in wiki), default=0)
        other = max([other] + [famous[f] for f in forms[k] if f in famous])      # « Obama », « Mandela »
        bare = {re.sub(r"^(?:La|Le|Les|L'|The|El|Al) ", '', f) for f in forms[k]}     # « La Maison Blanche »
        label = max((wiki[f][0] for f in forms[k] | bare if f in wiki), default=0)
        mine = max(c[5] for c in by_place.values())
        compound = len(words) > 1 and all(w in FUNCTION_WORDS or english(w) or fr.lookup(w) for w in words)
        if compound and mine >= CREDIBLE and label > SHADOW * mine:
            # nom fait de mots courants qu'un lieu bien plus connu porte hors du registre (bâtiment, île) : « Maison
            # Blanche » (la Maison-Blanche, pas une localité d'Île-de-France), « Long Island » (New York, pas les
            # Bahamas) ; mesure du 28/11/2026. Pas pour les autres noms : la notoriété relevée par l'identifiant GeoNames
            # est souvent celle d'un élément mineur (Shenzhen : 1 article), la règle écartait Luzhou, Niagara Falls
            stats['nom de mots courants porté par un lieu bien plus connu hors du registre'] += 1
            continue
        if len(k.replace(' ', '')) <= 5 and other > label:
            stats['nom court plus connu comme autre chose'] += 1      # « Otan » (Nigeria) ; la notoriété du nom même
            continue
        if other > fame:
            stats['sens le plus connu autre qu\'un lieu (Wikidata)'] += 1
            continue
        short = len(k.replace(' ', '')) < MIN_LETTERS
        if short and (any(w in FUNCTION_WORDS or english(w) or fr.lookup(w) for w in words)):
            stats['nom court qui est un mot courant'] += 1          # « Les », autre nom de Lezhë (Albanie)
            continue
        if (len(words) == 1 and any(english(w) for w in lowered)) or short:
            # la notoriété du nom lui-même : il doit être le nom d'un lieu notable dans Wikidata (« Qom », « Hamburg ») ;
            # pas celle du lieu sous un autre nom (essai du 27/11/2026 : « As », « Le », « Pa » héritaient de leur ville)
            own = max((wiki[f][0] for f in forms[k] if f in wiki), default=0)
            if own < NOTABLE:
                stats['mot courant anglais ou nom court, lieu peu connu sous ce nom'] += 1
                continue
            strict.append(k)                          # « Hamburg », « Manila », « Qom »
            stats['en milieu de phrase seulement : mot courant anglais ou nom court, lieu notable'] += 1
        is_head = False
        if compound and best == OLD:
            stats['ancien nom fait de mots courants'] += 1     # « White House », ancien nom de Casablanca
            continue
        if k in strict or compound:
            titled.append(k)
            stats['hors titre à majuscules : nom composé de mots courants, ou mot courant'] += 1
        if len(words) == 1 and any(fr.lookup(w) for w in lowered):
            is_head = True
            stats['après préposition : mot courant français'] += 1
        if people.get(k, 0) >= PERSON_THRESHOLD:
            is_head = True
            stats['après préposition : nom de personne'] += 1
        elif k in brands:
            is_head = True
            stats['après préposition : entreprise ou marque'] += 1
        if len(by_place) == 1:
            place, (cc, divs, _pop, _rank, _fame, _own) = next(iter(by_place.items()))
            out[k] = [place, ' '.join(sorted(divs))]
        else:
            options = sorted([place, ' '.join(sorted(divs)), pop, mine]
                             for place, (_cc, divs, pop, _r, _f, mine) in by_place.items())
            ambiguous[k] = options
            stats['homonymes de lieux différents'] += 1
        if is_head:
            head.append(k)
    stats.update({f'écarté avant filtre : {r}': n for r, n in dropped.items()})
    return out, ambiguous, sorted(head), sorted(titled), sorted(strict), stats


def wikidata_senses():
    """{nom: (articles du lieu le plus connu, articles de l'élément le plus connu qui n'est pas un lieu)}."""
    out = {}
    for r in _rows('wikidata_senses'):
        old = out.get(r['label'], (0, 0))
        out[r['label']] = (max(old[0], int(r['place'])), max(old[1], int(r['other'])))
    return out


def place_fame():
    """{identifiant GeoNames: articles Wikipédia de l'élément Wikidata qui porte cet identifiant (P1566)}."""
    out = {}
    for r in _rows('wikidata_place_fame'):
        out[r['geonameid']] = max(out.get(r['geonameid'], 0), int(r['sitelinks']))
    return out


def famous_people():
    """{nom: articles Wikipédia de la personne la plus connue qui le porte comme nom de famille ou prénom}."""
    out = {}
    for r in _rows('wikidata_famous_people'):
        out[r['label']] = max(out.get(r['label'], 0), int(r['sitelinks']))
    return out


def write(out, ambiguous, head, titled, strict):
    # places : clé -> [lieu, divisions] ; ambiguous : clé -> [[lieu, divisions, population ou None, notoriété propre
    # (articles Wikipédia de l'élément Wikidata du lieu, par son identifiant GeoNames ; 0 si inconnue)]] ; une division
    # s'écrit « pays.code » (GeoNames admin1), son pays est donc toujours lisible
    data = {'source': 'GeoNames cities15000 et admin1 (CC BY 4.0), relevé du ' + DATE + ' ; compléments Wikidata du '
                      + ', '.join(SUPPLEMENTS) + ' ; tools/build_world_places.py',
            'places': out, 'ambiguous': ambiguous, 'head': head, 'titled': titled, 'strict': strict}
    raw = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode='wb', mtime=0) as gz:          # sortie reproductible
        gz.write(raw)
    with open(OUT, 'wb') as fh:
        fh.write(buf.getvalue())
    return len(raw), len(buf.getvalue())


if __name__ == '__main__':
    out, ambiguous, head, titled, strict, stats = build()
    size, packed = write(out, ambiguous, head, titled, strict)
    print(f'{len(out)} noms à un seul lieu, {len(ambiguous)} homonymes, {len(head)} après préposition, '
          f'{len(titled)} hors titre à majuscules ; '
          f'{size} octets, {packed} compressés', file=sys.stderr)
    for reason, n in sorted(stats.items()):
        print(f'  {reason} : {n}', file=sys.stderr)
