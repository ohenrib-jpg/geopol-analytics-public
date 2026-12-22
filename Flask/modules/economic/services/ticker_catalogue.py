"""
Catalogue des tickers de la SEC (fichier company_tickers.json d'EDGAR) : la recherche de l'Investo-Meter et de
l'Explorateur de tickers, et la porte des recherches vers le Trade-Bot (une inscription n'est une recherche,
`investo_search`, que si son ticker est au catalogue ; arbitrage du 15/10/2026).

Le fichier est téléchargé chaque jour depuis la SEC (`refresh_catalogue`, tâche Celery quotidienne) et daté
(`catalogue_info`) : déposé une fois à la main, il ne connaissait aucune introduction en bourse postérieure (Anthropic,
ANT, constat de l'auteur du 28/11/2026, addendum 121). Un échec garde le fichier en place et le dit. Chaque processus
relit le fichier quand il change (inode, date, taille) : une mise à jour faite par le worker Celery est vue par les
processus web sans redémarrage.

Recherche : ticker exact > ticker commençant par la requête > nom contenant la requête.
"""
import json
import logging
import os
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

_catalogue: Optional[Dict[str, Dict]] = None
_catalogue_list: Optional[List[Dict]] = None
_loaded_sig: Optional[tuple] = None

# Racine projet = /var/www/geopol ou equivalent local
_PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..'))
SEC_FILE = os.path.join(_PROJECT_ROOT, 'FINANCES', 'company_tickers.json')
# État du catalogue : date et provenance du dernier téléchargement réussi, dernière tentative (réussie ou non)
META_FILE = os.path.join(_PROJECT_ROOT, 'FINANCES', 'company_tickers.meta.json')
SEC_URL = 'https://www.sec.gov/files/company_tickers.json'
# La SEC exige des outils automatiques un User-Agent qui déclare leur auteur (nom et adresse de contact) ; un client
# anonyme reçoit un 403 « Request Rate Threshold Exceeded » (essai du 28/11/2026). Variable du .env du serveur.
USER_AGENT_ENV = 'SEC_USER_AGENT'
# Garde contre un téléchargement tronqué : un fichier qui perd plus d'un dixième des tickers du catalogue en place est
# refusé, avec les deux comptes dans la raison (seuil de prudence, pas une mesure : à revoir sur un refus légitime).
MAX_LOSS = 0.10
ADDED_KEPT = 200   # tickers nouveaux consignés dans l'état (le compte, lui, est complet)


def _file_mtime() -> Optional[float]:
    try:
        return os.stat(SEC_FILE).st_mtime
    except OSError:
        return None


def _file_sig() -> Optional[tuple]:
    """Signature du fichier (inode, date en nanosecondes, taille) : un remplacement (os.replace, nouvel inode) ou une
    réécriture se voient même dans une seule tranche d'horloge du noyau, où deux dates de modification sont égales."""
    try:
        st = os.stat(SEC_FILE)
    except OSError:
        return None
    return st.st_ino, st.st_mtime_ns, st.st_size


def _parse(raw) -> List[Dict]:
    """Entrées du fichier SEC ({"0": {"cik_str", "ticker", "title"}, ...}) ; ValueError sur une autre forme. Un nom
    absent reste absent (None) : il ne rend pas le fichier illisible (une entrée sans nom vidait tout le catalogue)."""
    if not isinstance(raw, dict):
        raise ValueError('forme inattendue (objet JSON attendu)')
    items = []
    for entry in raw.values():
        if not isinstance(entry, dict) or 'ticker' not in entry:
            raise ValueError('entrée sans ticker')
        ticker = str(entry.get('ticker') or '').strip().upper()
        if not ticker:
            continue
        items.append({'ticker': ticker, 'name': entry.get('title') or None, 'cik': entry.get('cik_str'),
                      'source': 'SEC'})
    return items


def _load_catalogue():
    """Charge le catalogue (une fois par processus, puis à chaque changement du fichier)."""
    global _catalogue, _catalogue_list, _loaded_sig
    sig = _file_sig()
    if _catalogue is not None and sig == _loaded_sig:
        return
    _loaded_sig = sig
    if sig is None:
        logger.warning(f"[TICKER_CAT] Fichier catalogue introuvable: {SEC_FILE}")
        _catalogue, _catalogue_list = {}, []
        return
    try:
        with open(SEC_FILE, 'r', encoding='utf-8') as f:
            items = _parse(json.load(f))
        # Construit à part puis substitué d'un coup : une recherche d'un autre fil ne voit jamais un catalogue partiel
        _catalogue_list = items
        _catalogue = {item['ticker']: item for item in items}
        logger.info(f"[TICKER_CAT] Catalogue charge: {len(_catalogue)} tickers SEC")
    except Exception as e:
        logger.error(f"[TICKER_CAT] Erreur chargement catalogue: {e}")
        _catalogue, _catalogue_list = {}, []


def search(query: str, limit: int = 20) -> List[Dict]:
    """
    Recherche dans le catalogue SEC.
    Priorite : ticker exact > ticker startswith > nom contains.
    """
    _load_catalogue()
    if not query or not _catalogue:
        return []

    q = query.upper().strip()
    q_lower = query.lower().strip()

    exact = []
    prefix = []
    contains = []

    for item in _catalogue_list:
        ticker = item['ticker']
        name_lower = (item['name'] or '').lower()

        if ticker == q:
            exact.append(item)
        elif ticker.startswith(q):
            prefix.append(item)
        elif q_lower in name_lower or q in ticker:
            contains.append(item)

        if len(exact) + len(prefix) + len(contains) >= limit * 3:
            break

    results = exact + prefix + contains
    return results[:limit]


def get_ticker_info(ticker: str) -> Optional[Dict]:
    """Retourne les infos d'un ticker exact, ou None."""
    _load_catalogue()
    return _catalogue.get(ticker.upper()) if _catalogue else None


def catalogue_size() -> int:
    """Nombre de tickers dans le catalogue."""
    _load_catalogue()
    return len(_catalogue) if _catalogue else 0


# ── Mise à jour depuis la SEC ─────────────────────────────────────────────────────────────────────────────────────


def _read_meta() -> Dict:
    try:
        with open(META_FILE, 'r', encoding='utf-8') as f:
            meta = json.load(f)
        return meta if isinstance(meta, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_atomic(path: str, payload: Dict):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f'{path}.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False)
    os.replace(tmp, path)


def _http_get(url: str, headers: Dict) -> Tuple[int, bytes]:
    import requests
    resp = requests.get(url, headers=headers, timeout=60)
    return resp.status_code, resp.content


def _iso(ts: Optional[float]) -> Optional[str]:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat() if ts is not None else None


def refresh_catalogue(user_agent: Optional[str] = None, fetch: Optional[Callable] = None,
                      now: Optional[datetime] = None) -> Dict:
    """Télécharge le fichier des tickers de la SEC et remplace le catalogue en place.

    Sans User-Agent déclaré (SEC_USER_AGENT), aucun appel. Tout échec (User-Agent absent, réseau, statut HTTP,
    fichier illisible ou tronqué) garde le catalogue en place et le dit : {'success': False, 'reason': ...}, consigné
    dans l'état (dernière tentative) sans toucher la date du dernier téléchargement réussi. `fetch(url, headers)` ->
    (statut, octets) : doublure des tests."""
    now = now or datetime.now(timezone.utc)
    meta = _read_meta()

    def fail(reason: str) -> Dict:
        logger.warning(f"[TICKER_CAT] Mise à jour du catalogue SEC refusée : {reason}")
        meta['last_attempt'] = {'at': now.isoformat(), 'success': False, 'reason': reason}
        try:
            _write_atomic(META_FILE, meta)
        except OSError as e:
            logger.error(f"[TICKER_CAT] État du catalogue non écrit : {e}")
        return {'success': False, 'reason': reason}

    ua = (user_agent if user_agent is not None else os.environ.get(USER_AGENT_ENV, '')).strip()
    if not ua:
        return fail(f'{USER_AGENT_ENV} non configuré (la SEC refuse un client anonyme)')
    try:
        status, body = (fetch or _http_get)(SEC_URL, {'User-Agent': ua, 'Accept': 'application/json'})
    except Exception as e:
        return fail(f'réseau : {type(e).__name__}: {e}'[:300])
    if status != 200:
        return fail(f'HTTP {status}')
    try:
        raw = json.loads(body)
        items = _parse(raw)
    except ValueError as e:
        return fail(f'fichier illisible : {e}'[:300])
    if not items:
        return fail('fichier sans ticker')

    # Comparaison avec le catalogue en place : sans lui (absent ou illisible), les changements sont inconnus (None, avec
    # la raison), jamais « 0 nouveau, 0 retiré » ; la garde contre un fichier tronqué ne peut pas jouer, et c'est dit
    current, uncompared = set(), None
    if _file_mtime() is None:
        uncompared = 'pas de catalogue en place'
    else:
        try:
            with open(SEC_FILE, 'r', encoding='utf-8') as f:
                current = {item['ticker'] for item in _parse(json.load(f))}
        except (OSError, ValueError) as e:
            uncompared = f'catalogue en place illisible : {e}'[:200]
            logger.warning(f"[TICKER_CAT] {uncompared} ; remplacé sans comparaison")
    new = {item['ticker'] for item in items}
    if uncompared is None and len(new) < (1 - MAX_LOSS) * len(current):
        return fail(f'fichier tronqué ? {len(new)} tickers contre {len(current)} en place')

    try:
        _write_atomic(SEC_FILE, raw)
    except OSError as e:
        return fail(f'écriture du catalogue : {e}'[:300])
    added = sorted(new - current) if uncompared is None else None
    removed = len(current - new) if uncompared is None else None
    meta.update({
        'source': SEC_URL,
        'downloaded_at': now.isoformat(),
        'count': len(new),
        'added_count': None if added is None else len(added),
        'added': None if added is None else added[:ADDED_KEPT],
        'removed_count': removed,
        'uncompared': uncompared,
        'last_attempt': {'at': now.isoformat(), 'success': True},
    })
    try:
        _write_atomic(META_FILE, meta)
    except OSError as e:
        logger.error(f"[TICKER_CAT] État du catalogue non écrit : {e}")
    changes = (f"{len(added)} nouveaux, {removed} retirés" if uncompared is None
               else f"changements inconnus ({uncompared})")
    logger.info(f"[TICKER_CAT] Catalogue SEC mis à jour : {len(new)} tickers, {changes}")
    return {'success': True, 'count': len(new), 'added_count': meta['added_count'], 'added': meta['added'],
            'removed_count': removed, 'uncompared': uncompared, 'downloaded_at': now.isoformat()}


def catalogue_info() -> Dict:
    """Provenance et date du catalogue (une référence statique est datée) : date du dernier téléchargement réussi
    (`downloaded_at`) ; un fichier déposé à la main n'en a pas (None) et seule sa date de modification est connue,
    publiée sous ce nom. `last_attempt` dit la dernière mise à jour tentée, et sa raison si elle a échoué."""
    meta = _read_meta()
    return {
        'source': SEC_URL,
        'count': catalogue_size(),
        'downloaded_at': meta.get('downloaded_at'),
        'file_modified_at': _iso(_file_mtime()),
        'last_attempt': meta.get('last_attempt'),
    }
