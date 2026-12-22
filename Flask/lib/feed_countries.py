"""
Pays déclaré des flux RSS : état, liste proposée à valider, application de la liste validée (décision de l'auteur du
29/10/2026).

Le pays d'un flux est celui de son édition (deux éditions d'un même média sont deux flux), un code ISO 3166-1 à deux
lettres ; vide tant qu'il n'est pas renseigné, il est alors absent. Il n'y a pas de catégorie « international » : c'est
la configuration (thèmes, flux) qui définit l'aire d'étude, pas le logiciel.

La proposition ne déclare rien : elle classe chaque flux pour la relecture.
- « conflit » : le pays déjà renseigné contredit l'extension nationale du domaine (un flux .ge déclaré GB) ; en tête,
  car l'émetteur fait confiance au pays déclaré, et le tri initial du Politico-Meter, qui remplit la même colonne, a
  été mal fait (signalé par l'auteur le 29/10/2026) ;
- « déclaré » : un pays est déjà renseigné (configuration des flux ou Politico-Meter), à revoir aussi ;
- « extension » : l'extension nationale du domaine propose un pays, à confirmer ;
- « à vérifier » : domaine générique (.com, .org...), à vérifier sur le site.
Dans chaque classe, les flux qui ont apporté le plus d'articles sur 7 jours d'abord : ils pèsent le plus.

Commandes (sur le serveur, depuis /var/www/geopol) :
    python -m Flask.lib.feed_countries --summary
    python -m Flask.lib.feed_countries --propose --out /var/www/geopol/flux_pays.csv
    python -m Flask.lib.feed_countries --apply /var/www/geopol/flux_pays.csv            (simulation)
    python -m Flask.lib.feed_countries --apply /var/www/geopol/flux_pays.csv --commit   (écriture)

Le fichier est un CSV séparé par des points-virgules (ouvrable tel quel dans un tableur français). Deux colonnes sont
lues à l'application :
- `pays_valide` : un code ISO l'écrit ; `-` efface le pays (absent) ; une cellule vide ne change rien ;
- `bloc_valide` (facultative) : le bloc de l'institution d'un flux institutionnel transnational ou supranational (EU,
  UN ; décision de l'auteur du 29/10/2026). Une institution n'a pas de pays d'édition : le bloc écrit vide le pays, un
  pays validé retire le bloc, et une ligne ne peut porter à la fois un pays et un bloc. `-` retire le bloc.
"""

import csv
import io
import os
from typing import Dict, Iterable, List, Optional

from Flask.lib.emitter import tld_country

BASES = ('conflit', 'déclaré', 'extension', 'à vérifier')
CLEAR = '-'                                     # efface la valeur (une cellule vide ne change rien)
COLUMNS = ('id', 'nom', 'url', 'actif', 'articles_7j', 'base', 'pays_declare', 'pays_propose', 'pays_valide',
           'bloc_valide')


def country_error(value) -> Optional[str]:
    """Pourquoi une valeur n'est pas un pays d'édition, ou None si c'en est un : un code de la norme ISO 3166-1 (la
    liste déjà tenue par les avis aux voyageurs, Kosovo compris). Un bloc (EU) n'est pas un pays ; deux lettres
    quelconques non plus (relevé du 29/10/2026 : BU, KA, TU, KO, UC, RC dans la liste validée)."""
    from Flask.lib.blocs import is_bloc
    from Flask.modules.game_theory.advisory_common import VALID_ISO2
    typed = str(value or '').strip()
    code = typed.upper()
    if is_bloc(code):
        return f"{typed} est un bloc, pas un pays : indiquer le pays de l'édition (ses blocs s'en déduisent)"
    if code not in VALID_ISO2:
        return f"« {typed} » n'est pas un code pays ISO 3166-1 (FR, GB, BF, BG, TR, KR...)"
    return None


def _iso(value) -> Optional[str]:
    """Code pays ISO 3166-1, ou None (vide, bloc, code inconnu)."""
    code = str(value or '').strip().upper()
    return code if code and country_error(code) is None else None


def propose(feeds: Iterable[dict], volumes: Dict[str, int]) -> List[dict]:
    """Une ligne par flux : sa base de proposition, le pays déjà déclaré, le pays proposé (jamais écrit tel quel)."""
    rows = []
    for f in feeds:
        raw = str(f.get('country') or '').strip().upper()
        declared = raw or None                           # un code de bloc déclaré (EU) est montré tel quel
        tld = tld_country(f.get('url'))
        if declared and not _iso(raw):
            base = 'conflit'                             # un bloc n'est pas le pays d'une édition
        elif declared:
            base = 'conflit' if tld and tld != declared else 'déclaré'
        else:
            base = 'extension' if tld else 'à vérifier'
        rows.append({'id': f['id'], 'nom': f.get('name') or '', 'url': f.get('url') or '',
                     'actif': 'oui' if f.get('enabled') else 'non',
                     'articles_7j': volumes.get(f.get('url') or '', 0),   # aucun article en 7 jours : vraie mesure
                     'base': base, 'pays_declare': declared or '', 'pays_propose': tld or declared or '',
                     'pays_valide': '', 'bloc_valide': ''})
    rows.sort(key=lambda r: (BASES.index(r['base']), -r['articles_7j'], r['nom'].lower()))
    return rows


def to_csv(rows: List[dict]) -> str:
    out = io.StringIO()
    out.write('﻿')                                    # BOM : le tableur reconnaît l'UTF-8
    writer = csv.DictWriter(out, fieldnames=COLUMNS, delimiter=';')
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def read_validated(text: str, bloc_codes: Optional[Iterable[str]] = None) -> dict:
    """{'changes': [(id, pays | None)], 'blocs': [(id, bloc | None)], 'errors': [ligne : raison]} depuis les colonnes
    `pays_valide` et `bloc_valide` (facultative) ; vide : inchangé ; `-` : effacé (None). Un bloc vide le pays du flux."""
    from Flask.lib.blocs import is_bloc
    changes, blocs, errors = [], [], []
    reader = csv.DictReader(io.StringIO(text.lstrip('\ufeff')), delimiter=';')
    if 'pays_valide' not in (reader.fieldnames or []) or 'id' not in (reader.fieldnames or []):
        return {'changes': [], 'blocs': [], 'errors': ['colonnes id et pays_valide absentes']}
    for n, row in enumerate(reader, start=2):
        raw = (row.get('pays_valide') or '').strip()
        bloc = (row.get('bloc_valide') or '').strip().upper()
        if not raw and not bloc:
            continue
        where = f'ligne {n} (id {row.get("id")}, {(row.get("nom") or "")[:40]})'
        try:
            fid = int(row.get('id') or '')
        except ValueError:
            errors.append(f'ligne {n} : identifiant illisible')
            continue
        if bloc == CLEAR:
            blocs.append((fid, None))                        # le flux n'est plus celui d'une institution
            bloc = ''
            if not raw:
                continue
        if bloc:
            if raw == CLEAR:
                raw = ''                                     # bloc écrit : le pays est vidé de toute façon
            if not is_bloc(bloc, bloc_codes):
                errors.append(f'{where} : « {bloc} » n\'est pas un bloc connu (EU, UN...)')
            elif raw:
                errors.append(f'{where} : un flux institutionnel porte un bloc, pas de pays (pays_valide à vider)')
            else:
                blocs.append((fid, bloc))
                changes.append((fid, None))                  # une institution n'a pas de pays d'édition
            continue
        if raw == CLEAR:
            changes.append((fid, None))                      # pays effacé : absent
            continue
        code = _iso(raw)
        if code is None:
            errors.append(f'{where} : {country_error(raw)}')
            continue
        changes.append((fid, code))
    return {'changes': changes, 'blocs': blocs, 'errors': errors}


# ── Base de données (serveur) ─────────────────────────────────────────────────────────────────────────────────────────

def _connect():
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    import psycopg2
    import psycopg2.extras
    db_url = os.environ.get('DATABASE_URL', '')
    if 'postgresql' not in db_url:
        raise RuntimeError('DATABASE_URL absent ou non PostgreSQL')
    return psycopg2.connect(db_url, connect_timeout=5, cursor_factory=psycopg2.extras.RealDictCursor)


def load(conn) -> tuple:
    with conn.cursor() as cur:
        cur.execute("SELECT id, name, url, enabled, country FROM rss_feeds ORDER BY id")
        feeds = list(cur.fetchall())
        cur.execute("SELECT feed_url, COUNT(*) AS n FROM articles WHERE created_at >= NOW() - INTERVAL '7 days' "
                    "GROUP BY feed_url")
        volumes = {r['feed_url']: r['n'] for r in cur.fetchall()}
    return feeds, volumes


def apply(conn, changes: List[tuple], commit: bool = False, blocs: Optional[List[tuple]] = None) -> dict:
    """Écrit les pays validés (None : vidé) et les blocs des flux institutionnels ; simulation sans `commit`, qui
    n'écrit rien, pas même les tables. Rend ce qui change réellement."""
    from Flask.lib import blocs as B
    with conn.cursor() as cur:
        cur.execute("SELECT id, name, url, country FROM rss_feeds")
        current = {r['id']: r for r in cur.fetchall()}
    feed_blocs = {}
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT feed_url, bloc FROM feed_blocs")
            feed_blocs = {B.feed_key(r['feed_url']): r['bloc'] for r in cur.fetchall()}
    except Exception:
        conn.rollback()                                      # table pas encore créée : aucun bloc déclaré
    done, unknown = [], []
    if commit and blocs:
        B.ensure(conn)
    with conn.cursor() as cur:
        for fid, code in changes:
            if fid not in current:
                unknown.append(fid)
                continue
            before = feed_blocs.get(B.feed_key(current[fid]['url']))
            if code and before:                              # un pays d'édition validé retire le bloc d'institution
                done.append({'id': fid, 'nom': current[fid]['name'], 'bloc_avant': before, 'bloc_apres': None})
                if commit:
                    B.set_feed_bloc(conn, current[fid]['url'], None)
            if (current[fid]['country'] or '').upper() == (code or ''):
                continue
            done.append({'id': fid, 'nom': current[fid]['name'], 'avant': current[fid]['country'], 'apres': code})
            if commit:
                cur.execute("UPDATE rss_feeds SET country = %s, updated_at = NOW() WHERE id = %s", (code, fid))
        for fid, bloc in blocs or []:
            if fid not in current:
                unknown.append(fid)
                continue
            before = feed_blocs.get(B.feed_key(current[fid]['url']))
            if before == bloc:
                continue
            done.append({'id': fid, 'nom': current[fid]['name'], 'bloc_avant': before, 'bloc_apres': bloc})
            if commit:
                B.set_feed_bloc(conn, current[fid]['url'], bloc)
    if commit:
        conn.commit()
    else:
        conn.rollback()
    return {'commit': commit, 'changes': done, 'unknown_ids': sorted(set(unknown))}


def main(argv=None) -> int:
    import argparse
    import json
    parser = argparse.ArgumentParser(description='Pays déclaré des flux RSS')
    parser.add_argument('--summary', action='store_true', help='état des déclarations')
    parser.add_argument('--propose', action='store_true', help='liste proposée à valider (CSV)')
    parser.add_argument('--out', help='fichier de sortie de --propose (sinon : écran)')
    parser.add_argument('--apply', metavar='CSV', help='appliquer les colonnes pays_valide et bloc_valide d\'un fichier '
                                                       'relu')
    parser.add_argument('--commit', action='store_true', help='écrire (sans : simulation)')
    args = parser.parse_args(argv)
    conn = _connect()
    try:
        if args.summary or args.propose:
            feeds, volumes = load(conn)
            rows = propose(feeds, volumes)
            if args.summary:
                active = [r for r in rows if r['actif'] == 'oui']
                by_base = {b: sum(1 for r in active if r['base'] == b) for b in BASES}
                arts = {b: sum(r['articles_7j'] for r in active if r['base'] == b) for b in BASES}
                print(json.dumps({'flux_actifs': len(active), 'par_base': by_base, 'articles_7j_par_base': arts},
                                 ensure_ascii=False, indent=1))
            if args.propose:
                text = to_csv(rows)
                if args.out:
                    with open(args.out, 'w', encoding='utf-8', newline='') as fh:
                        fh.write(text)
                    print(f'{len(rows)} flux écrits dans {args.out}')
                else:
                    print(text)
        if args.apply:
            with open(args.apply, encoding='utf-8') as fh:
                parsed = read_validated(fh.read())
            for e in parsed['errors']:
                print('ERREUR', e)
            if parsed['errors']:
                print('Rien n\'est écrit tant que le fichier contient des erreurs.')
                return 1
            print(json.dumps(apply(conn, parsed['changes'], commit=args.commit, blocs=parsed['blocs']),
                             ensure_ascii=False, indent=1, default=str))
    finally:
        conn.close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
