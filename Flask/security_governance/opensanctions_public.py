"""OpenSanctions sans clé d'API : données publiques du jeu « sanctions » (lot 8 de l'audit fonctionnel, 20/12/2026).

Défaut corrigé : sans `OPENSANCTIONS_API_KEY` (cas du serveur), le connecteur rendait une liste de pays écrite dans le code
(« données de référence »), avec des totaux à 0 présentés comme un succès, et l'agrégation des sanctions déclarait la
source non disponible. Or OpenSanctions publie librement, à chaque version (plusieurs fois par jour) :
- `index.json` : version, date de mise à jour, liste des fichiers ;
- `statistics.json` : nombre de cibles par pays et par programme de sanctions ;
- `targets.simple.csv` (≈ 86 Mo, 75 000 lignes) : une ligne par cible (nom, type, pays, programmes, première et dernière
  observation par OpenSanctions).

Essai du 20/12/2026 depuis l'environnement de développement : version « 20261220134704-fpd » (13:47 UTC),
74 846 cibles ; lecture en flux du fichier CSV en 2,7 s, 29 Mo de mémoire.

L'instantané garde les statistiques entières, les `RECENT_LIMIT` cibles vues le plus récemment pour la première fois, et
pour chaque pays les `PER_COUNTRY_LIMIT` plus récentes. « first_seen » est la date à laquelle OpenSanctions a vu la cible
pour la première fois, pas la date officielle de désignation : il est publié sous ce nom.
"""

import csv
import heapq
import logging
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional

import requests

logger = logging.getLogger(__name__)

INDEX_URL = 'https://data.opensanctions.org/datasets/latest/sanctions/index.json'
REDIS_KEY = 'sec:opensanctions:snapshot'
REDIS_TTL = 3 * 86400
RECENT_LIMIT = 300
PER_COUNTRY_LIMIT = 25
MAX_AGE_HOURS = 72          # au-delà, l'instantané n'est plus servi
SOURCE = 'OpenSanctions (jeu « sanctions », données publiques)'
UA = {'User-Agent': 'GEOPOL-Analytics/1.0'}


def _split(v: str) -> List[str]:
    return [x.strip() for x in (v or '').split(';') if x.strip()]


def target_from_row(row: Dict) -> Dict:
    return {
        'id': row.get('id'),
        'name': row.get('name'),
        'schema': row.get('schema'),
        'countries': [c.upper() for c in _split(row.get('countries'))],
        'programs': _split(row.get('program_ids')),
        'datasets': _split(row.get('dataset')),
        'first_seen': (row.get('first_seen') or None),
        'last_change': (row.get('last_change') or None),
    }


def _keep(heap: list, item: tuple, limit: int):
    if len(heap) < limit:
        heapq.heappush(heap, item)
    elif item[0] > heap[0][0]:
        heapq.heapreplace(heap, item)


def scan_targets(lines, recent_limit: int = RECENT_LIMIT, per_country_limit: int = PER_COUNTRY_LIMIT) -> Dict:
    """Lit les lignes du CSV (texte, en-tête compris) et garde les cibles les plus récemment apparues."""
    recent, by_country, n = [], {}, 0
    for row in csv.DictReader(lines):
        n += 1
        fs = row.get('first_seen') or ''
        item = (fs, row.get('id') or '', row)
        _keep(recent, item, recent_limit)
        for cc in _split(row.get('countries')):
            _keep(by_country.setdefault(cc.upper(), []), item, per_country_limit)

    def ordered(heap):
        return [target_from_row(r) for _, _, r in sorted(heap, key=lambda x: (x[0], x[1]), reverse=True)]

    return {'rows': n, 'recent': ordered(recent), 'by_country': {cc: ordered(h) for cc, h in by_country.items()}}


def build_snapshot(session=None, timeout: int = 120) -> Dict:
    """Instantané complet, ou {'success': False, 'error'} (jamais de liste écrite à la main à la place)."""
    http = session or requests
    try:
        index = http.get(INDEX_URL, headers=UA, timeout=30).json()
        stats = http.get(index['statistics_url'], headers=UA, timeout=30).json()
        csv_url = next(r['url'] for r in index.get('resources', []) if r.get('name') == 'targets.simple.csv')
        resp = http.get(csv_url, headers=UA, timeout=(15, timeout), stream=True)
        resp.raise_for_status()
        scanned = scan_targets(line.decode('utf-8', 'replace') for line in resp.iter_lines())
    except Exception as e:
        logger.warning('[OPENSANCTIONS] instantané public : %s', e)
        return {'success': False, 'error': f'OpenSanctions (données publiques) : {type(e).__name__}: {e}'}
    targets = stats.get('targets') or {}
    return {
        'success': True,
        'source': SOURCE,
        'version': index.get('version'),
        'updated_at': index.get('updated_at'),
        'last_change': stats.get('last_change'),
        'target_count': stats.get('target_count'),
        'rows_read': scanned['rows'],
        'countries': [{'code': c.get('code', '').upper(), 'label': c.get('label'), 'count': c.get('count')}
                      for c in targets.get('countries') or []],
        'schemata': targets.get('schemata') or [],
        'programs': (stats.get('sanctions') or {}).get('programs') or [],
        'recent': scanned['recent'],
        'by_country': scanned['by_country'],
        'built_at': datetime.now(timezone.utc).isoformat(),
    }


def load_snapshot(redis_get: Optional[Callable] = None, now: Optional[datetime] = None) -> Optional[Dict]:
    """Instantané en cache s'il a moins de MAX_AGE_HOURS heures, sinon None."""
    if redis_get is None:
        from Flask.utils.redis_cache import redis_get
    snap = redis_get(REDIS_KEY)
    if not isinstance(snap, dict) or not snap.get('success'):
        return None
    try:
        built = datetime.fromisoformat(str(snap.get('built_at')))
    except ValueError:
        return None
    now = now or datetime.now(timezone.utc)
    if built.tzinfo is None:
        built = built.replace(tzinfo=timezone.utc)
    if (now - built).total_seconds() > MAX_AGE_HOURS * 3600:
        return None
    return snap


ABSENT = ('non disponible : instantané public OpenSanctions absent ou de plus de 72 h '
          '(tâche tasks.security.refresh_opensanctions_snapshot)')


def country_names(snap: Dict) -> Dict[str, str]:
    return {c['code']: c.get('label') or c['code'] for c in snap.get('countries') or [] if c.get('code')}


def summary(snap: Optional[Dict]) -> Dict:
    """Résumé : cibles par pays et par programme, publiés par OpenSanctions (pas de liste de régimes écrite à la main)."""
    if not snap:
        return {'success': False, 'error': ABSENT}
    return {
        'success': True, 'source': SOURCE, 'mode': 'public_bulk',
        'version': snap.get('version'), 'updated_at': snap.get('updated_at'),
        'target_count': snap.get('target_count'),
        'sanctioned_countries': [{'country_code': c['code'], 'country_name': c.get('label'), 'target_count': c.get('count')}
                                 for c in snap.get('countries') or []],
        'total_sanctioned_countries': len(snap.get('countries') or []),
        'programs': snap.get('programs'),
        'recent': (snap.get('recent') or [])[:50],
    }


def by_country(snap: Optional[Dict], code: str, limit: int = 100) -> Dict:
    """Cibles d'un pays : total publié par OpenSanctions et cibles les plus récemment apparues (au plus PER_COUNTRY_LIMIT)."""
    if not snap:
        return {'success': False, 'error': ABSENT}
    code = (code or '').upper()
    total = next((c.get('count') for c in snap.get('countries') or [] if c.get('code') == code), 0)
    items = (snap.get('by_country') or {}).get(code, [])[:limit]
    persons = [t for t in items if t.get('schema') == 'Person']
    companies = [t for t in items if t.get('schema') in ('Company', 'Organization', 'LegalEntity')]
    others = [t for t in items if t not in persons and t not in companies]
    # total 0 : le pays n'a aucune cible dans le jeu publié (vraie mesure, la statistique couvre tous les pays cités)
    return {
        'success': True, 'source': SOURCE, 'mode': 'public_bulk', 'country': code,
        'version': snap.get('version'), 'updated_at': snap.get('updated_at'),
        'total': total, 'shown': len(items),
        'persons': persons, 'companies': companies, 'others': others,
        'summary': {'persons_count': len(persons), 'companies_count': len(companies), 'others_count': len(others)},
    }


def aggregate_entries(snap: Optional[Dict], limit: int = 50) -> List[Dict]:
    """Entrées pour l'agrégation des sanctions : cibles les plus récemment apparues, avec leurs pays et programmes."""
    if not snap:
        return []
    names = country_names(snap)
    out = []
    for t in (snap.get('recent') or [])[:limit]:
        countries = [names.get(c, c) for c in t.get('countries') or []]
        out.append({
            'pays': ', '.join(countries) if countries else None,
            'nom': t.get('name'),
            'programme': ', '.join(t.get('programs') or []) or None,
            'type': t.get('schema'),
            'date_ajout': (t.get('first_seen') or '')[:10] or None,     # première observation par OpenSanctions
            'raison': '; '.join(t.get('datasets') or []) or None,
        })
    return out
