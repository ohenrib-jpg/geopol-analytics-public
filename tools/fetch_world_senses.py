"""
Relève, pour chaque nom du registre mondial des lieux, le nombre d'articles Wikipédia (sitelinks) de l'élément Wikidata
le plus connu qui porte ce nom (libellé ou alias, en anglais ou en français), parmi les lieux (éléments à coordonnées,
P625) et parmi le reste (personnes, organisations, objets, notions). Écrit tools/world_places/wikidata_senses_<date>.tsv.gz
(nom, lieu, autre), lu par tools/build_world_places.py : un nom dont le sens le plus connu n'est pas un lieu n'est pas
retenu (« Hamas », « Iskander », « Vulcan » ; mesure du 27/11/2026).

Avec --people : pour chaque nom de personne du registre (wikidata_person_names), le nombre d'articles Wikipédia de la
personne la plus connue qui le porte comme nom de famille (P734) ou prénom (P735) ; écrit
wikidata_famous_people_<date>.tsv.gz (nom, articles) : « Obama », « Mandela » sont plus connus comme personnes que les
villes qui portent ces noms (mesure du 27/11/2026).

Avec --places : pour chaque lieu du registre (identifiant GeoNames), le nombre d'articles Wikipédia de l'élément Wikidata
qui porte cet identifiant (P1566) ; écrit wikidata_place_fame_<date>.tsv.gz (identifiant, articles) : la notoriété propre
d'un lieu, qui départage deux homonymes (Valencia d'Espagne et du Venezuela, décision de l'auteur du 28/11/2026).

Avec --supplement <date> : les mêmes relevés, et ceux des noms de personnes et des marques (wikidata_person_names,
wikidata_brands, relevés le 27/11/2026 avec QLever), pour les lieux des territoires (Flask/lib/sovereignty.py), entrés
au registre après le relevé de build_world_places.DATE (décisions de l'auteur du 29/11/2026, addendum 122) ; écrit
wikidata_<table>_<date>.tsv.gz, que build_world_places lit après le relevé de DATE (SUPPLEMENTS). Les tables de DATE ne
gardent que les noms que Wikidata connaît : « absent des tables » ne désigne pas un nom nouveau, d'où la liste des
territoires.

Service : https://query.wikidata.org/sparql, par lots, en série. Usage :
PYTHONPATH=. python3 tools/fetch_world_senses.py [--people | --places | --supplement <date>]
"""
import csv
import gzip
import json
import os
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_world_places as b                                    # noqa: E402

BATCH = 400
ENDPOINT = 'https://query.wikidata.org/sparql'
QUERY = """SELECT ?l ?place (MAX(?s) AS ?n) WHERE {
  VALUES ?l { %s }
  { ?i rdfs:label ?l } UNION { ?i skos:altLabel ?l }
  ?i wikibase:sitelinks ?s .
  BIND(EXISTS { ?i wdt:P625 ?c } AS ?place)
} GROUP BY ?l ?place"""


PEOPLE_QUERY = """SELECT ?l (MAX(?s) AS ?n) WHERE {
  VALUES ?l { %s }
  ?x rdfs:label ?l . ?h wdt:P734|wdt:P735 ?x . ?h wikibase:sitelinks ?s .
} GROUP BY ?l"""


FAME_QUERY = """SELECT ?gn (MAX(?s) AS ?n) WHERE {
  VALUES ?gn { %s }
  ?i wdt:P1566 ?gn . ?i wikibase:sitelinks ?s .
} GROUP BY ?gn"""

# Mêmes colonnes que wikidata_person_names (relevé QLever du 27/11/2026) : personnes qui portent le nom comme nom de
# famille (P734), comme prénom (P735), et ensemble
PERSON_COUNT_QUERY = """SELECT ?l (COUNT(DISTINCT ?f) AS ?family) (COUNT(DISTINCT ?g) AS ?given)
       (COUNT(DISTINCT ?h) AS ?people) WHERE {
  VALUES ?l { %s }
  ?x rdfs:label ?l .
  { ?f wdt:P734 ?x . BIND(?f AS ?h) } UNION { ?g wdt:P735 ?x . BIND(?g AS ?h) }
} GROUP BY ?l"""

# Mêmes règles que wikidata_brands : entreprises et marques (et leurs sous-classes) d'au moins 20 articles Wikipédia
BRAND_QUERY = """SELECT DISTINCT ?l WHERE {
  VALUES ?l { %s }
  { ?i rdfs:label ?l } UNION { ?i skos:altLabel ?l }
  ?i wikibase:sitelinks ?s . FILTER(?s >= 20)
  ?i wdt:P31/wdt:P279* ?t . VALUES ?t { wd:Q4830453 wd:Q431289 }
}"""


def literal(name, lang):
    return json.dumps(name, ensure_ascii=False) + '@' + lang


def ask(values, query=QUERY):
    body = urllib.parse.urlencode({'query': query % ' '.join(values)}).encode()
    req = urllib.request.Request(ENDPOINT, data=body, headers={
        'Accept': 'application/sparql-results+json', 'User-Agent': 'geo-registry-build/0.1',
        'Content-Type': 'application/x-www-form-urlencoded'})
    for attempt in range(6):
        try:
            # adresse fixe en https (ENDPOINT)
            with urllib.request.urlopen(req, timeout=120) as r:          # nosec B310
                return json.load(r)['results']['bindings']
        except Exception as e:
            wait = 10 * (attempt + 1)
            print(f'  échec ({e}), nouvel essai dans {wait} s', file=sys.stderr)
            time.sleep(wait)
    raise RuntimeError('Wikidata ne répond pas')


def main():
    _places, names = b.read_places()
    forms = sorted({n for ns in names.values() for n in ns if any(c.isalpha() for c in n)})
    found = {}
    for i in range(0, len(forms), BATCH):
        chunk = forms[i:i + BATCH]
        values = [literal(f, lang) for f in chunk for lang in ('en', 'fr')]
        for row in ask(values):
            name = row['l']['value']
            kind = 'place' if row['place']['value'] == 'true' else 'other'
            entry = found.setdefault(name, {'place': 0, 'other': 0})
            entry[kind] = max(entry[kind], int(row['n']['value']))
        print(f'{min(i + BATCH, len(forms))}/{len(forms)}', file=sys.stderr, flush=True)
        time.sleep(1)
    path = os.path.join(b.SRC, f'wikidata_senses_{b.DATE}.tsv.gz')
    with gzip.open(path, 'wt', encoding='utf-8', newline='') as fh:
        w = csv.writer(fh, delimiter='\t')
        w.writerow(['label', 'place', 'other'])
        for name in sorted(found):
            w.writerow([name, found[name]['place'], found[name]['other']])
    print(f'{len(found)} noms relevés : {path}', file=sys.stderr)


def people():
    with b._open(f'wikidata_person_names_{b.DATE}.tsv.gz') as fh:
        labels = sorted({r['label'] for r in csv.DictReader(fh, delimiter='\t')})
    found = {}
    for i in range(0, len(labels), BATCH // 2):
        chunk = labels[i:i + BATCH // 2]
        for row in ask([literal(f, lang) for f in chunk for lang in ('en', 'fr')], PEOPLE_QUERY):
            name = row['l']['value']
            found[name] = max(found.get(name, 0), int(row['n']['value']))
        print(f'{min(i + BATCH // 2, len(labels))}/{len(labels)}', file=sys.stderr, flush=True)
        time.sleep(1)
    path = os.path.join(b.SRC, f'wikidata_famous_people_{b.DATE}.tsv.gz')
    with gzip.open(path, 'wt', encoding='utf-8', newline='') as fh:
        w = csv.writer(fh, delimiter='\t')
        w.writerow(['label', 'sitelinks'])
        for name in sorted(found):
            w.writerow([name, found[name]])
    print(f'{len(found)} noms relevés : {path}', file=sys.stderr)


def place_fame():
    places, _names = b.read_places()
    ids = sorted(p for p in places if p.isdigit())
    found = {}
    for i in range(0, len(ids), BATCH):
        chunk = ids[i:i + BATCH]
        for row in ask([json.dumps(g) for g in chunk], FAME_QUERY):
            found[row['gn']['value']] = int(row['n']['value'])
        print(f'{min(i + BATCH, len(ids))}/{len(ids)}', file=sys.stderr, flush=True)
        time.sleep(1)
    path = os.path.join(b.SRC, f'wikidata_place_fame_{b.DATE}.tsv.gz')
    with gzip.open(path, 'wt', encoding='utf-8', newline='') as fh:
        w = csv.writer(fh, delimiter='\t')
        w.writerow(['geonameid', 'sitelinks'])
        for g in sorted(found, key=int):
            w.writerow([g, found[g]])
    print(f'{len(found)} lieux relevés sur {len(ids)} : {path}', file=sys.stderr)


def _write(table, date, header, rows):
    path = os.path.join(b.SRC, f'{table}_{date}.tsv.gz')
    with gzip.open(path, 'wt', encoding='utf-8', newline='') as fh:
        w = csv.writer(fh, delimiter='\t')
        w.writerow(header)
        w.writerows(rows)
    print(f'{len(rows)} lignes : {path}', file=sys.stderr)


def _batches(items, size, query, langs, read):
    for i in range(0, len(items), size):
        chunk = items[i:i + size]
        values = [literal(f, lang) for f in chunk for lang in langs] if langs else chunk
        for row in ask(values, query):
            read(row)
        print(f'  {min(i + size, len(items))}/{len(items)}', file=sys.stderr, flush=True)
        time.sleep(1)


def supplement(date):
    """Relevés des noms et des lieux des territoires (voir l'en-tête)."""
    from Flask.lib.sovereignty import TERRITORIES
    places, names = b.read_places()
    places = {p: v for p, v in places.items() if v[0] in TERRITORIES}
    forms = sorted({n for p in places for n in names[p] if any(c.isalpha() for c in n)})
    old_senses = {r['label'] for r in b._rows('wikidata_senses')}
    old_people = {r['label'] for r in b._rows('wikidata_person_names')}
    old_fame = {r['geonameid'] for r in b._rows('wikidata_place_fame')}
    old_famous = {r['label'] for r in b._rows('wikidata_famous_people')}
    new_senses = [f for f in forms if f not in old_senses]
    new_people = [f for f in forms if f not in old_people]
    new_ids = sorted(p for p in places if p.isdigit() and p not in old_fame)
    print(f'{len(new_senses)} noms sans sens, {len(new_people)} sans relevé de personnes, {len(new_ids)} lieux sans '
          f'notoriété', file=sys.stderr)

    found = {}

    def read_sense(row):
        entry = found.setdefault(row['l']['value'], {'place': 0, 'other': 0})
        kind = 'place' if row['place']['value'] == 'true' else 'other'
        entry[kind] = max(entry[kind], int(row['n']['value']))
    _batches(new_senses, BATCH, QUERY, ('en', 'fr'), read_sense)
    _write('wikidata_senses', date, ['label', 'place', 'other'],
           [[n, found[n]['place'], found[n]['other']] for n in sorted(found)])

    people = {}

    def read_people(row):
        n = row['l']['value']
        old = people.get(n, (0, 0, 0))
        people[n] = tuple(max(o, int(row[k]['value'])) for o, k in zip(old, ('family', 'given', 'people')))
    _batches(new_people, 50, PERSON_COUNT_QUERY, ('mul', 'en', 'fr'), read_people)
    _write('wikidata_person_names', date, ['label', 'family', 'given', 'people'],
           [[n, *people[n]] for n in sorted(people)])

    brands = set()
    _batches(new_people, 100, BRAND_QUERY, ('mul', 'en', 'fr'), lambda row: brands.add(row['l']['value']))
    _write('wikidata_brands', date, ['label'], [[n] for n in sorted(brands)])

    famous = {}

    def read_famous(row):
        famous[row['l']['value']] = max(famous.get(row['l']['value'], 0), int(row['n']['value']))
    persons = sorted(n for n in people if people[n][2] and n not in old_famous)
    _batches(persons, BATCH // 2, PEOPLE_QUERY, ('en', 'fr'), read_famous)
    _write('wikidata_famous_people', date, ['label', 'sitelinks'], [[n, famous[n]] for n in sorted(famous)])

    fame = {}
    _batches([json.dumps(g) for g in new_ids], BATCH, FAME_QUERY, None,
             lambda row: fame.__setitem__(row['gn']['value'], int(row['n']['value'])))
    _write('wikidata_place_fame', date, ['geonameid', 'sitelinks'], [[g, fame[g]] for g in sorted(fame, key=int)])


if __name__ == '__main__':
    if '--supplement' in sys.argv:
        supplement(sys.argv[sys.argv.index('--supplement') + 1])
    elif '--people' in sys.argv:
        people()
    elif '--places' in sys.argv:
        place_fame()
    else:
        main()
