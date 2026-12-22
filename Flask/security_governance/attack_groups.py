"""Groupes de menace (APT) d'après MITRE ATT&CK, en données réelles (lot 8 de l'audit fonctionnel, 20/12/2026).

Défaut corrigé : la tâche des menaces APT publiait huit groupes écrits dans le code, avec une sévérité (« Critical »,
« High ») et un nombre de techniques inventés, ce nombre affiché comme « IOCs » ; sans clé OTX (cas du serveur, A18), la
« dernière activité » restait « — ». Or MITRE publie librement le référentiel ATT&CK au format STIX :
- les groupes (`intrusion-set`), leurs alias, leur description (avec l'attribution établie par MITRE, en texte) ;
- les relations « uses » vers les techniques et les logiciels : nombre réel de techniques documentées ;
- les campagnes datées (`campaign`, first_seen / last_seen) et leur attribution (« attributed-to ») à un groupe.

Essai du 20/12/2026 : Enterprise ATT&CK 20.1 (modifié le 05/11/2026), 55 Mo, 26 699 objets, 178 groupes actifs
(ni révoqués ni dépréciés), 57 campagnes ; lecture en 0,7 s, 272 Mo de mémoire au pic. APT28 : 93 techniques, 29 logiciels.

Rien n'est déduit qui ne soit publié : pas de sévérité, pas de pays rangé dans un champ (l'attribution reste la phrase de
MITRE), « dernière activité documentée » = fin de la dernière campagne attribuée par MITRE ou date du dernier rapport OTX.
Une mention dans la presse n'est pas une activité : elle est comptée à part, comme mention (règle 8).
"""

import re
from typing import Dict, Iterable, List, Optional, Tuple

import requests

INDEX_URL = 'https://raw.githubusercontent.com/mitre-attack/attack-stix-data/master/index.json'
COLLECTION = 'Enterprise ATT&CK'
REDIS_KEY = 'sec:attack:groups'
REDIS_TTL = 8 * 86400
UA = {'User-Agent': 'GEOPOL-Analytics/1.0'}

_CITATION = re.compile(r'\s*\(Citation:[^)]*\)')
_MD_LINK = re.compile(r'\[([^\]]+)\]\([^)]+\)')

# Contexte cyber exigé pour compter une mention de presse (un alias comme « Lazarus » ou « Sandworm » a d'autres sens)
CYBER_CONTEXT = re.compile(
    r'cyber|hack|pirat|malware|ransomware|rançongiciel|phishing|hameçonn|espionn|espionage|backdoor|botnet|'
    r'zero-day|0-day|intrusion|APT\b|threat actor|state-sponsored|wiper|exploit', re.IGNORECASE)
MIN_ALIAS_LEN = 4


def first_sentence(description: str) -> Optional[str]:
    """Première phrase de la description MITRE, sans citations ni liens (l'attribution y figure quand MITRE l'établit)."""
    if not description:
        return None
    text = _MD_LINK.sub(r'\1', _CITATION.sub('', description)).strip()
    m = re.match(r'(.+?\.)(\s|$)', text)
    return (m.group(1) if m else text)[:400]


def _live(o: Dict) -> bool:
    return not o.get('revoked') and not o.get('x_mitre_deprecated')


def parse_bundle(bundle: Dict, version: str = None, modified: str = None) -> Dict:
    """Groupes actifs d'un paquet STIX ATT&CK, avec techniques, logiciels et campagnes attribuées."""
    objs = bundle.get('objects') or []
    groups = {o['id']: o for o in objs if o.get('type') == 'intrusion-set' and _live(o)}
    campaigns = {o['id']: o for o in objs if o.get('type') == 'campaign' and _live(o)}
    live_ids = {o['id'] for o in objs if _live(o)}
    techniques, software, attributed = {}, {}, {}
    for o in objs:
        if o.get('type') != 'relationship' or not _live(o):
            continue
        src, tgt, rel = o.get('source_ref', ''), o.get('target_ref', ''), o.get('relationship_type')
        if tgt not in live_ids:
            continue
        if rel == 'uses' and src in groups:
            if tgt.startswith('attack-pattern--'):
                techniques.setdefault(src, set()).add(tgt)
            elif tgt.startswith(('malware--', 'tool--')):
                software.setdefault(src, set()).add(tgt)
        elif rel == 'attributed-to' and src in campaigns and tgt in groups:
            attributed.setdefault(tgt, []).append(campaigns[src])
    out = []
    for gid, g in groups.items():
        ext = next((r for r in g.get('external_references') or [] if r.get('source_name') == 'mitre-attack'), {})
        camps = sorted(({'name': c.get('name'), 'first_seen': (c.get('first_seen') or '')[:10] or None,
                         'last_seen': (c.get('last_seen') or '')[:10] or None}
                        for c in attributed.get(gid, [])), key=lambda c: c['last_seen'] or '', reverse=True)
        out.append({
            'attack_id': ext.get('external_id'),
            'url': ext.get('url'),
            'name': g.get('name'),
            'aliases': [a for a in g.get('aliases') or [] if a != g.get('name')],
            'attribution': first_sentence(g.get('description')),
            'techniques': len(techniques.get(gid, ())),
            'software': len(software.get(gid, ())),
            'created': (g.get('created') or '')[:10] or None,
            'modified': (g.get('modified') or '')[:10] or None,
            'campaigns': camps,
        })
    out.sort(key=lambda x: x['name'] or '')
    return {'success': True, 'source': f'MITRE ATT&CK ({COLLECTION} {version})' if version else 'MITRE ATT&CK',
            'version': version, 'release_modified': modified, 'groups': out}


def fetch_groups(session=None, previous: Optional[Dict] = None) -> Dict:
    """Télécharge la dernière version d'Enterprise ATT&CK si elle diffère de `previous` ; sinon rend `previous`."""
    http = session or requests
    try:
        index = http.get(INDEX_URL, headers=UA, timeout=30).json()
        coll = next(c for c in index.get('collections', []) if c.get('name') == COLLECTION)
        latest = coll['versions'][0]
        if previous and previous.get('success') and previous.get('version') == latest.get('version'):
            return previous
        bundle = http.get(latest['url'], headers=UA, timeout=(15, 180)).json()
        return parse_bundle(bundle, latest.get('version'), (latest.get('modified') or '')[:10])
    except Exception as e:
        return {'success': False, 'error': f'MITRE ATT&CK : {type(e).__name__}: {e}'}


def mention_patterns(groups: Iterable[Dict]) -> List[Tuple[str, 're.Pattern']]:
    """Un motif par groupe : son nom et ses alias d'au moins MIN_ALIAS_LEN caractères, en mots entiers, casse respectée."""
    out = []
    for g in groups:
        names = sorted({n for n in [g.get('name'), *(g.get('aliases') or [])] if n and len(n) >= MIN_ALIAS_LEN},
                       key=len, reverse=True)
        if names:
            out.append((g['attack_id'], re.compile(r'(?<![\w-])(?:' + '|'.join(map(re.escape, names)) + r')(?![\w-])')))
    return out


def count_mentions(rows: Iterable[Tuple], groups: List[Dict]) -> Dict[str, Dict]:
    """rows : (titre, extrait, date). Mentions d'un groupe dans un article au contexte cyber, et date de la dernière."""
    pats = mention_patterns(groups)
    out = {}
    for title, excerpt, when in rows:
        text = f'{title or ""} {excerpt or ""}'
        if not CYBER_CONTEXT.search(text):
            continue
        day = str(when)[:10] if when else None
        for gid, pat in pats:
            if pat.search(text):
                m = out.setdefault(gid, {'count': 0, 'last': None})
                m['count'] += 1
                if day and (m['last'] is None or day > m['last']):
                    m['last'] = day
    return out


MENTIONS_SQL = (
    "SELECT title, LEFT(COALESCE(content, ''), 1500), pub_date FROM articles "
    "WHERE pub_date >= %s AND (title || ' ' || LEFT(COALESCE(content, ''), 1500)) ~* %s")
# Filtre SQL large (PostgreSQL) ; le contexte et les alias sont ensuite vérifiés en Python, ligne par ligne
SQL_CONTEXT = r'cyber|hack|pirat|malware|ransomware|rançongiciel|phishing|hameçonn|espion|backdoor|botnet|exploit|wiper|APT'


def build_threat_records(attack: Dict, mentions: Dict[str, Dict], otx: Dict[str, Dict], today: str) -> List[Dict]:
    """Une ligne par groupe ATT&CK, triée par l'indice daté le plus récent (activité documentée ou mention)."""
    records = []
    for g in attack.get('groups') or []:
        gid = g['attack_id']
        camp = (g.get('campaigns') or [None])[0]
        o = otx.get(gid) or {}
        acts = [(camp['last_seen'], f"campagne « {camp['name']} » (MITRE)")] if camp and camp.get('last_seen') else []
        if o.get('last'):
            acts.append((o['last'], 'dernier rapport OTX'))
        last_act = max(acts) if acts else (None, None)
        m = (mentions or {}).get(gid) or {}
        records.append({
            'menace': g['name'], 'type': 'APT', 'attack_id': gid, 'url': g.get('url'),
            'aliases': g.get('aliases', [])[:8],
            'attribution': g.get('attribution'),          # phrase de MITRE, telle quelle (anglais)
            'techniques': g.get('techniques'), 'logiciels': g.get('software'),
            'mise_a_jour_attack': g.get('modified'),
            'derniere_campagne': camp,
            'derniere_activite': last_act[0], 'derniere_activite_source': last_act[1],
            'otx_pulses': o.get('count'),               # None : OTX non interrogé (pas de clé)
            'mentions_presse_30j': m.get('count', 0) if mentions is not None else None,
            'derniere_mention_presse': m.get('last'),
            'severite': None,                           # aucune source ne publie de sévérité par groupe
            'iocs': None,                               # le nombre de techniques n'est pas un nombre d'IOC
            'source': attack.get('source'),
        })
    # Tri par l'indice daté le plus récent, activité documentée ou mention de presse (la plus récente des deux), puis par
    # la mise à jour ATT&CK ; un groupe cité hier passe devant une campagne de 2017
    records.sort(key=lambda r: (max(r['derniere_activite'] or '', r['derniere_mention_presse'] or ''),
                                r['mise_a_jour_attack'] or ''), reverse=True)
    return records
