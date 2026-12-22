"""
Génère Flask/lib/world_demonyms.py depuis un relevé CSV de Wikidata (gentilés, propriété P1549, en français et en
anglais, des entités qui portent un code ISO 3166-1 alpha-2, P297). Relevé du 15/11/2026 :

    SELECT ?iso ?d (LANG(?d) AS ?lang) WHERE { ?c wdt:P297 ?iso ; wdt:P1549 ?d . FILTER(LANG(?d) IN ("fr","en")) }

Règles (addendum 113) : seuls les pays que le dictionnaire des lieux connaît déjà ; les formes de Wikidata, et leur
pluriel régulier (français : + s, sauf finale s ou x ; anglais : + s après -an et -i), sans féminin fabriqué ; une
forme partagée par plusieurs de ces pays (« Congolese ») n'est pas retenue (règle 8) ; ni les gentilés de la Géorgie
(homonyme de l'État américain, comme le nom du pays) ; ni une forme de moins de quatre lettres. Le français est écrit en
minuscules (un gentilé adjectif s'y écrit ainsi) ; l'anglais garde sa majuscule (exigée dans le texte).

Usage : python tools/build_world_demonyms.py relevé.csv > Flask/lib/world_demonyms.py
"""
import collections
import csv
import sys

from Flask.lib import omega_zones as z

EXCLUDED_COUNTRIES = {'GE': "homonyme de l'État américain (Georgia, Géorgie)"}


def forms(value: str, lang: str):
    v = value.strip()
    if lang == 'fr':
        v = v.lower()
        return [v] if v.endswith(('s', 'x')) else [v, v + 's']
    return [v, v + 's'] if v.endswith(('an', 'i')) else [v]


def build(path):
    known = set(z._all_codes(z._country_index(None)))
    rows = [r for r in csv.DictReader(open(path, encoding='utf-8')) if r['iso'] in known]
    out, codes = {}, collections.defaultdict(set)
    for r in rows:
        if r['iso'] in EXCLUDED_COUNTRIES:
            continue
        for f in forms(r['d'], r['lang']):
            if len(z._norm(f).replace(' ', '')) < 4:
                continue
            codes[z._norm(f)].add(r['iso'])
            out.setdefault(f, r['iso'])
    shared = {k: sorted(v) for k, v in codes.items() if len(v) > 1}
    kept = {f: cc for f, cc in out.items() if z._norm(f) not in shared}
    return kept, shared


if __name__ == '__main__':
    kept, shared = build(sys.argv[1])
    print('"""\nFlask/lib/world_demonyms.py — GÉNÉRÉ par tools/build_world_demonyms.py (ne pas éditer à la main).')
    print("Gentilés de Wikidata (P1549), français et anglais, relevé du 15/11/2026, pour les pays du dictionnaire des")
    print("lieux (addendum 113). Les gentilés écrits à la main dans omega_zones.DEMONYMS passent avant ceux-ci.")
    print('"""\n\nfrom typing import Dict\n')
    print('WORLD_DEMONYMS: Dict[str, str] = {')
    for f in sorted(kept, key=lambda f: (kept[f], f)):
        print(f'    {f!r}: {kept[f]!r},')
    print('}\n')
    print('# Formes partagées par plusieurs pays : non retenues (règle 8 de REGLES_DU_PROJET.md)')
    print('SHARED_DEMONYMS: Dict[str, tuple] = {')
    for k in sorted(shared):
        print(f'    {k!r}: {tuple(shared[k])!r},')
    print('}')
    print('EXCLUDED_COUNTRIES = ' + repr(EXCLUDED_COUNTRIES))
