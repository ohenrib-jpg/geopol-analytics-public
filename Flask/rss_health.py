"""Santé des flux RSS : état par flux, quarantaine, passage en inactif, candidats à la suppression.

Pourquoi ce module. La collecte RSS parcourait les flux un par un, avec un délai de 15 s par requête, et
avalait toute erreur : réseau coupé, page 404, HTML renvoyé à la place d'un flux, flux vide, tout devenait
« zéro article ». Rien n'était retenu d'un passage à l'autre : une source morte coûtait donc son délai
complet toutes les 2 heures, indéfiniment, et la seule façon de l'écarter était de la décocher à la main.

Ici, chaque passage consigne ce qui s'est réellement passé (`FetchResult`), et un état par flux, enregistré
en base (table `rss_feed_health`), pilote la suite :

  ok  →  degraded (1er échec : on réessaie à chaque passage)
      →  quarantined (3 échecs de suite : le flux est sauté jusqu'à `next_retry_at`, délai croissant)
      →  auto_disabled (échecs continus depuis 14 jours : `rss_feeds.enabled` passe à faux, motif enregistré)

Exception : un flux dont le site **refuse l'accès** à ce serveur (HTTP 401, 403, 429, page de contrôle anti-robot)
n'est pas une source morte : il est mis en quarantaine (un essai par semaine au plus) mais jamais passé en inactif
ni proposé à la suppression (`AUTO_DISABLE_BLOCKED`). Un succès remet tout à zéro. Un flux écarté automatiquement n'est jamais réactivé tout seul : s'il redevient
joignable, il est signalé (`recovered_at`) et c'est l'administrateur qui décide. Un flux que l'administrateur
réactive à la main repart d'un état neuf. La suppression n'est jamais automatique : ce module ne fait que
dresser la liste des candidats (`deletion_candidates`).

Les dates sont en UTC sans fuseau (voir `article_dates.py`). Le SQL utilise les placeholders `?` du dépôt
(PostgreSQL et SQLite).
"""

import ipaddress
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse

import requests

logger = logging.getLogger(__name__)

STATE_TABLE = 'rss_feed_health'

# ── Seuils (paramètres : à ajuster selon le portrait réel des flux) ──────────
QUARANTINE_AFTER = 3                  # échecs consécutifs avant de sauter le flux
BACKOFF_HOURS = (6, 24, 72, 168)      # délai avant le réessai, croissant (le dernier se répète)
DISABLE_AFTER_DAYS = 14               # échecs continus depuis N jours → inactif automatique
SILENT_AFTER_DAYS = 90                # répond mais aucun article neuf depuis N jours → « muet »
DELETE_AFTER_DISABLED_DAYS = 90       # inactif automatique depuis N jours, toujours en échec → candidat
DELETE_AFTER_SILENT_DAYS = 180        # muet depuis N jours → candidat
PROBE_DISABLED_EVERY_DAYS = 7         # un flux écarté est resondé une fois par semaine
AUTO_DISABLE_BLOCKED = False          # un site qui refuse l'accès à ce serveur n'est pas une source morte : on ne le désactive pas
BLOCKED_STATUSES = (401, 403, 429)
CHALLENGE_MARKERS = ('just a moment', 'cloudflare', 'captcha', 'access denied', 'attention required', 'enable javascript',
                     'verify you are human', 'pardon our interruption', 'checking your browser')

# ── Téléchargement ───────────────────────────────────────────────────────────
CONNECT_TIMEOUT = 5
READ_TIMEOUT = 10
TOTAL_DEADLINE = 25                   # secondes, tout compris : un serveur qui goutte à goutte ne bloque plus
MAX_BYTES = 5_000_000
PARALLEL_FETCHES = 8
HOST_MIN_INTERVAL = 1.0               # secondes entre deux requêtes vers le même site ; jamais deux requêtes simultanées vers un site
USER_AGENT = 'Geopol-Analytics/1.0'

STATUS_OK, STATUS_DEGRADED, STATUS_QUARANTINED, STATUS_DISABLED = 'ok', 'degraded', 'quarantined', 'auto_disabled'

_state_table_ready = False


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _dt(value: Any) -> Optional[datetime]:
    if value is None or value == '':
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=None) if value.tzinfo else value
    try:
        d = datetime.fromisoformat(str(value).replace('Z', '+00:00').replace(' ', 'T', 1))
        return d.astimezone(timezone.utc).replace(tzinfo=None) if d.tzinfo else d
    except ValueError:
        return None


# ── Téléchargement et classement de ce qui s'est passé ───────────────────────

@dataclass
class FetchResult:
    url: str
    ok: bool
    outcome: str                      # ok | timeout | dns | ssl | connection | http_<code> | not_a_feed | too_large
    http_status: Optional[int] = None
    error: Optional[str] = None
    entries: List[Any] = field(default_factory=list)
    elapsed: float = 0.0
    suggested_url: Optional[str] = None      # flux découvert dans la page HTML reçue à la place d'un flux (`<link rel="alternate">`)

    def brief(self) -> Dict[str, Any]:
        return {'url': self.url, 'ok': self.ok, 'outcome': self.outcome, 'kind': kind_of(self.outcome),
                'http_status': self.http_status, 'entries': len(self.entries), 'seconds': round(self.elapsed, 1),
                'suggested_url': self.suggested_url}


def kind_of(outcome: Optional[str]) -> Optional[str]:
    """Famille d'un résultat (ou d'une `last_error` enregistrée, dont le début est le résultat) :
    ok | blocked (le site refuse l'accès) | gone (404, 410) | server_error (5xx) | network | not_a_feed | client_error."""
    o = (outcome or '').split(':')[0].strip()
    if not o:
        return None
    if o == 'ok':
        return 'ok'
    if o == 'blocked_page' or (o.startswith('http_') and o[5:].isdigit() and int(o[5:]) in BLOCKED_STATUSES):
        return 'blocked'
    if o in ('http_404', 'http_410'):
        return 'gone'
    if o.startswith('http_5'):
        return 'server_error'
    if o in ('dns', 'connection', 'ssl', 'timeout'):
        return 'network'
    if o in ('not_a_feed', 'too_large'):
        return 'not_a_feed'
    return 'client_error'


_LINK_TAG = re.compile(r'<link\b[^>]*>', re.I)
_ATTR = re.compile(r'([a-zA-Z_:][-a-zA-Z0-9_:.]*)\s*=\s*(?:"([^"]*)"|\'([^\']*)\')')
_FEED_TYPES = ('application/rss+xml', 'application/atom+xml', 'application/rdf+xml', 'application/feed+json')


def discover_feed_url(html: str, base_url: str) -> Optional[str]:
    """Premier flux annoncé par une page HTML (`<link rel="alternate" type="application/rss+xml" href=…>`), ou None."""
    for tag in _LINK_TAG.findall(html or ''):
        attrs = {m.group(1).lower(): (m.group(2) if m.group(2) is not None else m.group(3)) for m in _ATTR.finditer(tag)}
        if 'alternate' in (attrs.get('rel') or '').lower().split() and (attrs.get('type') or '').lower() in _FEED_TYPES and attrs.get('href'):
            return urljoin(base_url, attrs['href'].strip())
    return None


_DNS_HINTS = ('name or service not known', 'getaddrinfo', 'nameresolution', 'name resolution', 'no address associated',
              'nodename nor servname')


def _classify_exception(exc: BaseException) -> str:
    if isinstance(exc, requests.exceptions.SSLError):
        return 'ssl'
    if isinstance(exc, requests.exceptions.Timeout):
        return 'timeout'
    text = str(exc).lower()
    if isinstance(exc, requests.exceptions.ConnectionError):
        return 'dns' if any(h in text for h in _DNS_HINTS) else 'connection'
    return 'connection'


def fetch_feed(url: str, get: Callable = requests.get) -> FetchResult:
    """Télécharge et analyse un flux, en disant précisément ce qui s'est passé. Ne lève jamais d'exception.

    Un flux « valide mais vide » est un succès (le flux répond) ; une page HTML renvoyée à la place d'un
    flux, ou un XML illisible sans aucune entrée, est un échec `not_a_feed`.
    """
    import feedparser                  # import tardif : le module reste importable sans feedparser (tests, CLI)

    t0 = time.monotonic()

    def done(ok, outcome, **kw):
        return FetchResult(url=url, ok=ok, outcome=outcome, elapsed=time.monotonic() - t0, **kw)

    try:
        resp = get(url, timeout=(CONNECT_TIMEOUT, READ_TIMEOUT), stream=True, allow_redirects=True,
                   headers={'User-Agent': USER_AGENT, 'Accept': 'application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9, */*;q=0.5'})
    except Exception as e:
        return done(False, _classify_exception(e), error=str(e)[:300])

    try:
        status = getattr(resp, 'status_code', 200)
        if status >= 400:
            return done(False, 'http_%d' % status, http_status=status, error='HTTP %d' % status)
        body = bytearray()
        try:
            for chunk in resp.iter_content(chunk_size=16384):
                body += chunk
                if len(body) > MAX_BYTES:
                    return done(False, 'too_large', http_status=status, error='réponse de plus de %d octets' % MAX_BYTES)
                if time.monotonic() - t0 > TOTAL_DEADLINE:
                    return done(False, 'timeout', http_status=status, error='délai total de %d s dépassé' % TOTAL_DEADLINE)
        except Exception as e:
            return done(False, _classify_exception(e), http_status=status, error=str(e)[:300])
    finally:
        try:
            resp.close()
        except Exception:
            pass

    try:
        parsed = feedparser.parse(bytes(body))
    except Exception as e:
        return done(False, 'not_a_feed', http_status=status, error=str(e)[:300])
    entries = list(getattr(parsed, 'entries', []) or [])
    recognised = bool(entries) or bool(parsed.get('version'))
    if not recognised:
        text = bytes(body[:200_000]).decode('utf-8', errors='ignore')
        if any(m in text[:6000].lower() for m in CHALLENGE_MARKERS):
            return done(False, 'blocked_page', http_status=status, error='page de contrôle anti-robot à la place du flux')
        found = discover_feed_url(text, url)
        return done(False, 'not_a_feed', http_status=status,
                    error='la réponse n\'est pas un flux RSS/Atom' + (' — flux annoncé par la page : %s' % found if found else ''),
                    suggested_url=found)
    return done(True, 'ok', http_status=status, entries=entries)


def _host(url: str) -> str:
    return (urlparse(url).hostname or url).lower()


def _spread_by_host(urls: List[str]) -> List[str]:
    """Ordre de soumission qui éloigne les flux d'un même site (un tour par site) : les requêtes de plusieurs
    flux d'un même site ne se suivent pas, et les travailleurs n'attendent pas tous le même site."""
    seen: Dict[str, int] = {}
    keyed = []
    for u in urls:
        h = _host(u)
        keyed.append((seen.get(h, 0), h, u))
        seen[h] = seen.get(h, 0) + 1
    return [u for _, _, u in sorted(keyed)]


def fetch_many(urls: List[str], workers: int = PARALLEL_FETCHES, fetch: Callable = fetch_feed) -> Dict[str, FetchResult]:
    """Télécharge plusieurs flux en parallèle. Une source morte ne retient plus les autres.

    Politesse : jamais deux requêtes simultanées vers le même site, et au moins `HOST_MIN_INTERVAL` secondes entre
    deux requêtes vers lui. La collecte séquentielle d'origine espaçait naturellement les requêtes ; en parallèle, les
    flux d'un même site (plusieurs flux d'un même journal, plusieurs sous-forums…) partaient d'un coup, ce qui expose
    à des refus (429, 403) que le site n'opposerait pas à un lecteur de flux à rythme normal.
    """
    out: Dict[str, FetchResult] = {}
    if not urls:
        return out
    locks = {_host(u): threading.Lock() for u in urls}
    last_end: Dict[str, float] = {}

    def one(u):
        host = _host(u)
        with locks[host]:
            wait = HOST_MIN_INTERVAL - (time.monotonic() - last_end.get(host, -1e9))
            if wait > 0:
                time.sleep(wait)
            try:
                return fetch(u)
            except Exception as e:                   # `fetch` ne doit pas lever ; filet pour un `fetch` injecté
                return FetchResult(url=u, ok=False, outcome='connection', error=str(e)[:300])
            finally:
                last_end[host] = time.monotonic()

    ordered = _spread_by_host(list(dict.fromkeys(urls)))
    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(ordered)))) as pool:
        for u, res in zip(ordered, pool.map(one, ordered)):
            out[u] = res
    return out


# ── Chercher le vrai flux d'un site ──────────────────────────────────────────

SUGGEST_BUDGET_SECONDS = 30                  # + une dernière requête (≤ 25 s) : reste sous le délai par défaut de 60 s du proxy
_FEED_SUFFIXES = ('/feed/', '/feed', '/rss', '/rss.xml', '/atom.xml', '/index.xml', '/feed.xml', '/rss/')


def candidate_urls(url: str) -> List[str]:
    """Adresses de flux courantes à essayer pour un site : à côté de la page enregistrée, puis à la racine du site."""
    p = urlparse(url)
    base = '%s://%s' % (p.scheme or 'https', p.netloc)
    path = p.path.rstrip('/')
    out: List[str] = []
    if path:
        out += [base + path + sfx for sfx in _FEED_SUFFIXES]
    out += [base + sfx for sfx in _FEED_SUFFIXES]
    return [u for u in dict.fromkeys(out) if u != url]


def is_public_http_url(url: str) -> bool:
    """Adresse http(s) vers un hôte qui n'est ni local ni une adresse privée écrite en clair (garde-fou des routes qui
    téléchargent une adresse saisie par un administrateur)."""
    try:
        p = urlparse((url or '').strip())
    except ValueError:
        return False
    host = (p.hostname or '').lower()
    if p.scheme not in ('http', 'https') or not host or host == 'localhost' or host.endswith('.local'):
        return False
    try:
        ip = ipaddress.ip_address(host)
        return not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast)
    except ValueError:
        return True                                       # un nom de domaine


def suggest_feed_urls(url: str, fetch: Optional[Callable] = None, budget: float = SUGGEST_BUDGET_SECONDS,
                      max_results: int = 3) -> Dict[str, Any]:
    """Cherche un flux valide pour un site dont l'adresse enregistrée n'en est pas un : flux annoncé par la page, puis
    adresses courantes. Ne renvoie que des flux qui répondent réellement avec au moins un article ; le choix reste à l'administrateur
    (chaque proposition indique un titre d'article pour juger de sa pertinence)."""
    fetch = fetch or fetch_feed
    t0 = time.monotonic()
    first = fetch(url)
    candidates = []
    if first.suggested_url:
        candidates.append((first.suggested_url, 'annoncé par la page'))
    candidates += [(c, 'adresse courante') for c in candidate_urls(url)]
    tried, found = set(), []
    for cand, source in candidates:
        if cand in tried or cand == url or not is_public_http_url(cand):
            continue
        if time.monotonic() - t0 > budget:
            break
        tried.add(cand)
        res = fetch(cand)
        if res.ok and res.entries:
            first_entry = res.entries[0]
            title = first_entry.get('title') if hasattr(first_entry, 'get') else getattr(first_entry, 'title', '')
            found.append({'url': cand, 'entries': len(res.entries), 'source': source, 'sample_title': (title or '')[:120]})
            if len(found) >= max_results:
                break
    return {'suggestions': found, 'tested': len(tried), 'original': first.brief(),
            'host_changes': [f['url'] for f in found if _host(f['url']) != _host(url)]}


# ── État d'un flux et règles de transition (fonctions pures) ─────────────────

def new_state() -> Dict[str, Any]:
    return {'status': STATUS_OK, 'consecutive_failures': 0, 'first_failure_at': None, 'last_attempt_at': None,
            'last_success_at': None, 'last_new_article_at': None, 'last_error': None, 'last_http_status': None,
            'next_retry_at': None, 'auto_disabled_at': None, 'recovered_at': None, 'disabled_reason': None}


def is_due(state: Dict[str, Any], now: datetime) -> bool:
    """Faut-il interroger ce flux à ce passage ?"""
    status = state.get('status') or STATUS_OK
    if status == STATUS_DISABLED:
        return False                                  # sondé séparément, une fois par semaine
    if status == STATUS_QUARANTINED:
        retry = _dt(state.get('next_retry_at'))
        return retry is None or now >= retry
    return True


def probe_due(state: Dict[str, Any], now: datetime) -> bool:
    """Un flux écarté automatiquement est-il à resonder ?"""
    if state.get('status') != STATUS_DISABLED:
        return False
    retry = _dt(state.get('next_retry_at'))
    return retry is None or now >= retry


def apply_outcome(state: Dict[str, Any], result: FetchResult, new_articles: int, now: datetime) -> Tuple[Dict[str, Any], List[str]]:
    """Nouvel état après un passage, et les événements à journaliser (`quarantined`, `auto_disabled`, `recovered`)."""
    st = dict(new_state(), **(state or {}))
    events: List[str] = []
    st['last_attempt_at'] = now
    st['last_http_status'] = result.http_status

    if result.ok:
        if st['status'] == STATUS_DISABLED:
            # Le flux écarté répond de nouveau : on le signale, c'est à l'administrateur de le réactiver.
            if not st.get('recovered_at'):
                events.append('recovered')
            st['recovered_at'] = now
            st['next_retry_at'] = now + timedelta(days=PROBE_DISABLED_EVERY_DAYS)
        else:
            if st['status'] in (STATUS_QUARANTINED, STATUS_DEGRADED):
                events.append('recovered')
            st['status'] = STATUS_OK
            st['next_retry_at'] = None
        st['consecutive_failures'] = 0
        st['first_failure_at'] = None
        st['last_error'] = None
        st['last_success_at'] = now
        if new_articles > 0:
            st['last_new_article_at'] = now
        return st, events

    st['consecutive_failures'] = int(st.get('consecutive_failures') or 0) + 1
    st['first_failure_at'] = _dt(st.get('first_failure_at')) or now
    st['last_error'] = result.outcome + (': ' + result.error if result.error and result.error != 'HTTP %s' % result.http_status else '')
    st['last_error'] = st['last_error'][:300]

    if st['status'] == STATUS_DISABLED:
        st['recovered_at'] = None
        st['next_retry_at'] = now + timedelta(days=PROBE_DISABLED_EVERY_DAYS)
        return st, events

    failing_for = now - st['first_failure_at']
    blocked = kind_of(result.outcome) == 'blocked'
    if failing_for >= timedelta(days=DISABLE_AFTER_DAYS) and (AUTO_DISABLE_BLOCKED or not blocked):
        st['status'] = STATUS_DISABLED
        st['auto_disabled_at'] = now
        st['disabled_reason'] = 'en échec depuis %d jours (%s)' % (failing_for.days, result.outcome)
        st['next_retry_at'] = now + timedelta(days=PROBE_DISABLED_EVERY_DAYS)
        events.append('auto_disabled')
    elif st['consecutive_failures'] >= QUARANTINE_AFTER:
        step = min(st['consecutive_failures'] - QUARANTINE_AFTER, len(BACKOFF_HOURS) - 1)
        if st['status'] != STATUS_QUARANTINED:
            events.append('quarantined')
        st['status'] = STATUS_QUARANTINED
        st['next_retry_at'] = now + timedelta(hours=BACKOFF_HOURS[step])
    else:
        st['status'] = STATUS_DEGRADED
        st['next_retry_at'] = None
    return st, events


def silent_days(state: Dict[str, Any], now: datetime) -> Optional[int]:
    """Nombre de jours sans article neuf pour un flux qui répond ; None s'il n'est pas « muet » ou si on ne sait pas."""
    if state.get('status') not in (STATUS_OK, None):
        return None
    last = _dt(state.get('last_new_article_at'))
    if last is None:
        return None
    days = (now - last).days
    return days if days >= SILENT_AFTER_DAYS else None


# ── Enregistrement en base ───────────────────────────────────────────────────

_COLUMNS = ('status', 'consecutive_failures', 'first_failure_at', 'last_attempt_at', 'last_success_at',
            'last_new_article_at', 'last_error', 'last_http_status', 'next_retry_at', 'auto_disabled_at',
            'recovered_at', 'disabled_reason')


def ensure_table(db_manager) -> None:
    global _state_table_ready
    if _state_table_ready:
        return
    conn = db_manager.get_connection()
    try:
        conn.cursor().execute(
            f"CREATE TABLE IF NOT EXISTS {STATE_TABLE} (feed_url TEXT PRIMARY KEY, status TEXT, "
            "consecutive_failures INTEGER, first_failure_at TIMESTAMP, last_attempt_at TIMESTAMP, "
            "last_success_at TIMESTAMP, last_new_article_at TIMESTAMP, last_error TEXT, last_http_status INTEGER, "
            "next_retry_at TIMESTAMP, auto_disabled_at TIMESTAMP, recovered_at TIMESTAMP, disabled_reason TEXT, "
            "updated_at TIMESTAMP)")
        conn.commit()
        _state_table_ready = True
    finally:
        conn.close()


def load_states(db_manager) -> Dict[str, Dict[str, Any]]:
    """État de tous les flux connus (vide si la table est illisible : la collecte ne doit jamais en dépendre)."""
    try:
        ensure_table(db_manager)
        conn = db_manager.get_connection()
        try:
            cur = conn.cursor()
            cur.execute(f"SELECT feed_url, {', '.join(_COLUMNS)} FROM {STATE_TABLE}")
            out = {}
            for row in cur.fetchall():
                st = dict(zip(_COLUMNS, [row[i + 1] for i in range(len(_COLUMNS))]))
                for k in ('first_failure_at', 'last_attempt_at', 'last_success_at', 'last_new_article_at',
                          'next_retry_at', 'auto_disabled_at', 'recovered_at'):
                    st[k] = _dt(st[k])
                st['consecutive_failures'] = int(st['consecutive_failures'] or 0)
                out[row[0]] = st
            return out
        finally:
            conn.close()
    except Exception as e:
        logger.warning("[RSS-HEALTH] état des flux illisible : %s", e)
        return {}


def save_state(db_manager, feed_url: str, state: Dict[str, Any]) -> None:
    ensure_table(db_manager)
    conn = db_manager.get_connection()
    try:
        values = [state.get(c) for c in _COLUMNS]
        sets = ', '.join('%s = EXCLUDED.%s' % (c, c) for c in _COLUMNS + ('updated_at',))
        conn.cursor().execute(
            f"INSERT INTO {STATE_TABLE} (feed_url, {', '.join(_COLUMNS)}, updated_at) "
            f"VALUES (?, {', '.join('?' * len(_COLUMNS))}, ?) ON CONFLICT (feed_url) DO UPDATE SET {sets}",
            [feed_url] + values + [utc_now()])
        conn.commit()
    finally:
        conn.close()


def delete_state(db_manager, feed_url: str) -> None:
    """Oublie l'état d'un flux supprimé (ses articles restent en base : `articles.feed_url` n'est pas une clé étrangère)."""
    ensure_table(db_manager)
    conn = db_manager.get_connection()
    try:
        conn.cursor().execute(f"DELETE FROM {STATE_TABLE} WHERE feed_url = ?", (feed_url,))
        conn.commit()
    finally:
        conn.close()


def refresh_last_articles(db_manager) -> int:
    """Date du dernier article ingéré par flux, d'après la table `articles` (une passe, hors collecte).
    Ne fait qu'avancer `last_new_article_at` : un flux jamais ingéré garde None. Renvoie le nombre de flux mis à jour."""
    ensure_table(db_manager)
    conn = db_manager.get_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT feed_url, MAX(created_at) FROM articles WHERE feed_url IS NOT NULL GROUP BY feed_url")
        latest = {r[0]: _dt(r[1]) for r in cur.fetchall() if r[1] is not None}
    finally:
        conn.close()
    states = load_states(db_manager)
    updated = 0
    for url, last in latest.items():
        st = states.get(url) or new_state()
        current = _dt(st.get('last_new_article_at'))
        if current is None or last > current:
            st['last_new_article_at'] = last
            save_state(db_manager, url, st)
            updated += 1
    return updated


# ── Vue d'ensemble et candidats à la suppression ─────────────────────────────

def deletion_reason(feed: Dict[str, Any], state: Dict[str, Any], now: datetime) -> Optional[str]:
    """Pourquoi ce flux est candidat à la suppression (jamais supprimé automatiquement), sinon None."""
    if kind_of(state.get('last_error')) == 'blocked':
        return None                                   # vivant mais fermé à ce serveur : on ne propose jamais de le supprimer
    disabled_at = _dt(state.get('auto_disabled_at'))
    if state.get('status') == STATUS_DISABLED and disabled_at and not state.get('recovered_at') \
            and now - disabled_at >= timedelta(days=DELETE_AFTER_DISABLED_DAYS):
        return 'panne_prolongee'
    last = _dt(state.get('last_new_article_at'))
    if state.get('status') in (STATUS_OK, None) and last is not None and now - last >= timedelta(days=DELETE_AFTER_SILENT_DAYS):
        return 'muet_prolonge'
    return None


def summary(feeds: List[Dict[str, Any]], states: Dict[str, Dict[str, Any]], now: Optional[datetime] = None) -> Dict[str, Any]:
    """Liste des flux avec leur santé, et les totaux. `feeds` vient de `db_manager.get_rss_feeds()`."""
    now = now or utc_now()
    rows, totals = [], {'ok': 0, 'degraded': 0, 'quarantined': 0, 'auto_disabled': 0, 'silent': 0, 'delete_candidates': 0,
                        'recovered': 0, 'disabled_by_hand': 0, 'blocked': 0}
    for f in feeds:
        st = states.get(f.get('url')) or new_state()
        silent = silent_days(st, now) if f.get('enabled') else None
        reason = deletion_reason(f, st, now)
        status = st.get('status') or STATUS_OK
        if not f.get('enabled') and status != STATUS_DISABLED:
            totals['disabled_by_hand'] += 1             # décoché par l'administrateur : hors du suivi de santé
        else:
            totals[status] += 1
        kind = kind_of(st.get('last_error')) if status != STATUS_OK else None
        if kind == 'blocked' and f.get('enabled'):
            totals['blocked'] += 1
        if silent is not None:
            totals['silent'] += 1
        if reason:
            totals['delete_candidates'] += 1
        if st.get('recovered_at') and status == STATUS_DISABLED:
            totals['recovered'] += 1
        iso = lambda v: _dt(v).isoformat() if _dt(v) else None
        rows.append({'id': f.get('id'), 'name': f.get('name'), 'url': f.get('url'), 'enabled': bool(f.get('enabled')),
                     'is_default': bool(f.get('is_default')), 'status': status,
                     'consecutive_failures': st.get('consecutive_failures') or 0, 'last_error': st.get('last_error'),
                     'last_success_at': iso(st.get('last_success_at')), 'last_new_article_at': iso(st.get('last_new_article_at')),
                     'next_retry_at': iso(st.get('next_retry_at')), 'auto_disabled_at': iso(st.get('auto_disabled_at')),
                     'recovered': bool(st.get('recovered_at')) and status == STATUS_DISABLED,
                     'disabled_reason': st.get('disabled_reason'), 'silent_days': silent, 'delete_candidate': reason,
                     'kind': kind})
    return {'feeds': rows, 'totals': totals, 'thresholds': thresholds()}


def thresholds() -> Dict[str, Any]:
    """Seuils en vigueur, pour que la page les affiche telles que le code les applique."""
    return {'quarantine_after_failures': QUARANTINE_AFTER, 'backoff_hours': list(BACKOFF_HOURS),
            'disable_after_days': DISABLE_AFTER_DAYS, 'silent_after_days': SILENT_AFTER_DAYS,
            'delete_after_disabled_days': DELETE_AFTER_DISABLED_DAYS, 'delete_after_silent_days': DELETE_AFTER_SILENT_DAYS,
            'probe_disabled_every_days': PROBE_DISABLED_EVERY_DAYS, 'auto_disable_blocked': AUTO_DISABLE_BLOCKED, 'timeouts': {'connect': CONNECT_TIMEOUT, 'read': READ_TIMEOUT, 'total': TOTAL_DEADLINE}}
