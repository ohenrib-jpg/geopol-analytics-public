"""
Tuiles Copernicus (Sentinel-2) servies par le serveur (audit satellite de décembre 2026, 2.1, 2.2 et 2.4 ; décision Q5
de l'auteur du 08/12/2026 : ouvert aux anonymes, avec un quota en tuiles réellement demandées).

Avant : `/advanced/token` donnait à tout visiteur le jeton OAuth du compte Copernicus du serveur, collé dans l'adresse
de chaque tuile ; le quota comptait les jetons (10 par heure pour tout le site), pas les tuiles (constats C1, C3).

Maintenant le navigateur demande les tuiles au serveur, qui les demande à Copernicus avec son jeton, sans jamais le
transmettre :
- tuiles de 512 px (une requête Sentinel Hub par tuile, quatre fois moins de requêtes qu'en 256 px pour la même vue),
  emprise calculée par le serveur depuis z/x/y : aucune taille ni emprise libre ;
- cache disque de 24 h : une tuile déjà demandée ne coûte plus rien ;
- quota en tuiles demandées à Copernicus (après le cache), dans Redis : par visiteur (compte connecté, sinon adresse IP)
  et par heure ; pour le site, par mois, avec une part du jour égale au reste du mois divisé par les jours restants,
  pour que le mois ne s'épuise pas en quelques jours. Sans Redis, le quota ne peut pas être tenu : aucune tuile n'est
  demandée à Copernicus, et le cache reste servi ;
- au plus deux appels à Copernicus en cours par worker gunicorn (le serveur a 2 workers de 4 fils) : au-delà, refus
  immédiat (503, « réessayer ») plutôt qu'un fil bloqué ; le panneau redemande la tuile.

Quotas officiels du compte (Copernicus General Users, API Sentinel Hub), relevés le 08/12/2026 sur
https://documentation.dataspace.copernicus.eu/Quotas.html : 10 000 requêtes et 10 000 unités de traitement par mois,
300 requêtes et 300 unités par minute. Une tuile de 512 px sur trois bandes au plus vaut une requête et au plus une
unité : la limite qui pèse est celle des requêtes.

Partage du quota (Q13 de l'audit satellite, décision de l'auteur du 11/12/2026 : priorité aux traitements du logiciel,
le reliquat aux tuiles du panneau, plus de restriction pour les visiteurs non inscrits) :
- le moteur des ports compte chacune de ses requêtes (API Process) dans le mois (`count_engine_request`), et chaque
  balayage note son coût (`record_scan_cost`) ;
- réserve du moteur pour le reste du mois : le plus fort des derniers coûts d'un balayage, fois les balayages restants
  du mois (`ENGINE_SCANS_PARIS`, le calendrier de Celery) ; tant qu'aucun balayage n'est mesuré, elle est inconnue et
  le dit ;
- les tuiles s'arrêtent au quota du mois (`COPERNICUS_REQUESTS_PER_MONTH`, 10 000 par défaut) moins les requêtes du
  moteur et sa réserve, et au plus à `COPERNICUS_TILES_PER_MONTH` si ce plafond est réglé ;
- 60 tuiles par heure pour un visiteur non inscrit (`COPERNICUS_TILES_PER_HOUR_ANONYMOUS`), 120 pour un compte
  (`COPERNICUS_TILES_PER_HOUR_PER_ACCOUNT`).
L'aperçu des emprises des ports (`/quant/ports/<code>/preview`, superadmin) n'est pas compté.

Période et nuages (audit satellite 3.1, S22) : chaque tuile est demandée pour une période (`TIME`, du jour `from` au
jour `to` inclus), avec un plafond de couverture nuageuse (`MAXCC`) et les acquisitions les plus récentes au-dessus
(`PRIORITY=mostRecent`). Sans `TIME`, Copernicus rend « la dernière image valide », sans date (documentation des
paramètres WMS de CDSE, lue le 09/12/2026) : une tuile sans période est refusée. `MAXCC` porte sur la couverture
moyenne de chaque produit, pas sur la vue : une tuile peut être plus nuageuse que le plafond (même documentation). Les
dates d'acquisition de la vue sont lues à part (`s2_acquisitions.py`).
"""

import calendar
import logging
import math
import os
import threading
import time
from datetime import date, datetime, timezone
from typing import Callable, Optional

logger = logging.getLogger(__name__)

TILE_PX = 512
ZOOM_OFFSET = -1                      # 512 px au niveau z-1 : même résolution qu'une tuile de 256 px au niveau z
WEB_MERCATOR_HALF = 20037508.342789244

OFFICIAL_QUOTA = {
    'requests_per_month': 10_000, 'requests_per_minute': 300, 'processing_units_per_month': 10_000,
    'processing_units_per_minute': 300, 'read_on': '2026-12-08',
    'source': 'https://documentation.dataspace.copernicus.eu/Quotas.html',
}
# Requêtes du mois que le site peut demander au compte (tuiles et moteur des ports) ; plafond des tuiles s'il est réglé
SITE_REQUESTS_PER_MONTH = int(os.environ.get('COPERNICUS_REQUESTS_PER_MONTH') or OFFICIAL_QUOTA['requests_per_month'])
SITE_TILES_PER_MONTH = SITE_REQUESTS_PER_MONTH
TILES_CAP_PER_MONTH = (int(os.environ['COPERNICUS_TILES_PER_MONTH']) if os.environ.get('COPERNICUS_TILES_PER_MONTH')
                       else None)
# Par heure : un compte (l'ancienne variable par visiteur vaut pour les comptes), un visiteur non inscrit (Q13)
VISITOR_TILES_PER_HOUR = int(os.environ.get('COPERNICUS_TILES_PER_HOUR_PER_ACCOUNT')
                             or os.environ.get('COPERNICUS_TILES_PER_HOUR_PER_VISITOR') or 120)
ANONYMOUS_TILES_PER_HOUR = int(os.environ.get('COPERNICUS_TILES_PER_HOUR_ANONYMOUS') or 60)
# Balayages des ports (heure de Paris) : le calendrier de Celery (`scan-port-occupancy`), vérifié par un test
ENGINE_SCANS_PARIS = ((6, 30), (14, 30), (22, 30))
ENGINE_SCANS_KEPT = 9                 # trois jours : la réserve suit le plus coûteux (reconstruction d'un masque)
ENGINE_SCANS_KEY = 'sat:cdse:engine:scans'
UPSTREAM_PER_WORKER = 2
CACHE_TTL_S = 24 * 3600
CACHE_MAX_BYTES = int(os.environ.get('COPERNICUS_TILE_CACHE_MB') or 512) * 1024 * 1024
UPSTREAM_TIMEOUT = (5, 20)
HEALTH_KEY = 'sat:cdse:tiles:last'

MAX_PERIOD_DAYS = 366                 # au-delà, une mosaïque d'acquisitions trop éloignées pour être lue comme une date

_upstream_slots = threading.BoundedSemaphore(UPSTREAM_PER_WORKER)


def parse_period(args, today: date) -> tuple:
    """Période d'une demande (`from`, `to` : AAAA-MM-JJ, jours inclus ; `maxcc` : 0 à 100) lue dans `args` (mapping).

    Returns:
        ({'from': …, 'to': …, 'maxcc': int, 'days': int}, None), ou (None, raison) : valeur absente ou invalide, `to`
        après aujourd'hui (UTC), `from` après `to`, période de plus de MAX_PERIOD_DAYS jours. Aucune valeur n'est mise
        à la place d'une valeur absente.
    """
    raw = {k: (args.get(k) or '').strip() for k in ('from', 'to', 'maxcc')}
    missing = [k for k, v in raw.items() if not v]
    if missing:
        return None, f"période absente ({', '.join(missing)}) : une image Copernicus se demande pour une période datée"
    try:
        start, end = date.fromisoformat(raw['from']), date.fromisoformat(raw['to'])
    except ValueError:
        return None, 'dates invalides (AAAA-MM-JJ)'
    if not raw['maxcc'].isdigit() or not 0 <= int(raw['maxcc']) <= 100:
        return None, 'plafond de nuages invalide (entier de 0 à 100)'
    if end > today:
        return None, f'fin de période après aujourd\'hui ({today.isoformat()}, UTC)'
    if start > end:
        return None, 'début de période après sa fin'
    days = (end - start).days + 1
    if days > MAX_PERIOD_DAYS:
        return None, f'période de plus de {MAX_PERIOD_DAYS} jours'
    return {'from': start.isoformat(), 'to': end.isoformat(), 'maxcc': int(raw['maxcc']), 'days': days}, None


def tile_bbox_3857(z: int, x: int, y: int) -> tuple:
    """Emprise (minx, miny, maxx, maxy) en EPSG:3857 de la tuile z/x/y du schéma XYZ."""
    span = 2 * WEB_MERCATOR_HALF / (2 ** z)
    minx = -WEB_MERCATOR_HALF + x * span
    maxy = WEB_MERCATOR_HALF - y * span
    return (minx, maxy - span, minx + span, maxy)


def url_zoom_range(layer: dict) -> Optional[tuple]:
    """Niveaux z des tuiles de 512 px que le panneau demande pour la couche : de son min_zoom à son natif, décalés de
    ZOOM_OFFSET. None si la couche n'a pas de plage : aucune tuile n'est alors servie."""
    lo, hi = layer.get('min_zoom'), layer.get('native_zoom')
    if not isinstance(lo, int) or not isinstance(hi, int):
        return None
    return lo + ZOOM_OFFSET, hi + ZOOM_OFFSET


# ── Cache disque ─────────────────────────────────────────────────────────────────────────────────────────────────

class TileCache:
    """Tuiles sur disque, gardées CACHE_TTL_S ; au-delà de max_bytes, les plus anciennes sont retirées."""

    def __init__(self, root: str, ttl_s: int = CACHE_TTL_S, max_bytes: int = CACHE_MAX_BYTES,
                 now: Callable[[], float] = time.time):
        self.root, self.ttl_s, self.max_bytes, self._now = root, ttl_s, max_bytes, now
        self._writes = 0
        self._lock = threading.Lock()

    def _path(self, key: str) -> str:
        return os.path.join(self.root, *key.split('/'))

    def get(self, key: str) -> Optional[bytes]:
        path = self._path(key)
        try:
            if self._now() - os.path.getmtime(path) > self.ttl_s:
                return None
            with open(path, 'rb') as f:
                return f.read()
        except OSError:
            return None

    def put(self, key: str, body: bytes) -> None:
        path = self._path(key)
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            tmp = f'{path}.{os.getpid()}.{threading.get_ident()}.tmp'
            with open(tmp, 'wb') as f:
                f.write(body)
            os.replace(tmp, path)
        except OSError as e:
            logger.warning("[COPERNICUS] Cache de tuiles non écrit : %s", e.__class__.__name__)
            return
        with self._lock:
            self._writes += 1
            prune = self._writes % 50 == 0
        if prune:
            self.prune()

    def prune(self) -> None:
        """Retire les tuiles expirées, puis les plus anciennes tant que le cache dépasse max_bytes."""
        files = []
        for dirpath, _, names in os.walk(self.root):
            for name in names:
                p = os.path.join(dirpath, name)
                try:
                    st = os.stat(p)
                except OSError:
                    continue
                files.append((st.st_mtime, st.st_size, p))
        now = self._now()
        total = 0
        keep = []
        for mtime, size, p in files:
            if now - mtime > self.ttl_s:
                _unlink(p)
            else:
                keep.append((mtime, size, p))
                total += size
        for mtime, size, p in sorted(keep):
            if total <= self.max_bytes:
                break
            _unlink(p)
            total -= size


def _unlink(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


# ── Quota ────────────────────────────────────────────────────────────────────────────────────────────────────────

class QuotaUnavailable(RuntimeError):
    """Le compteur partagé ne répond pas : le quota ne peut pas être tenu."""


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _redis_conn():
    from Flask.utils.redis_cache import redis_conn
    return redis_conn()


def _engine_month_key(now: datetime) -> str:
    return f"sat:cdse:engine:m:{now:%Y%m}"


def count_engine_request() -> None:
    """Compte une requête du moteur des ports (API Process) dans le mois. Le moteur passe d'abord : un compteur
    injoignable ne l'arrête jamais (la requête n'est alors pas comptée, et c'est écrit au journal)."""
    try:
        r = _redis_conn()
        if r is None:
            logger.warning('[CDSE] requête du moteur non comptée : Redis injoignable')
            return
        pipe = r.pipeline()
        key = _engine_month_key(_utcnow())
        pipe.incr(key)
        pipe.expire(key, 35 * 86400)
        pipe.execute()
    except Exception as e:
        logger.warning('[CDSE] requête du moteur non comptée : %s', e.__class__.__name__)


def engine_requests_this_month() -> Optional[int]:
    """Requêtes du moteur ce mois-ci ; None si le compteur est illisible."""
    try:
        r = _redis_conn()
        if r is None:
            return None
        return int(r.get(_engine_month_key(_utcnow())) or 0)
    except Exception:
        return None


def record_scan_cost(requests_count: int) -> None:
    """Note le coût d'un balayage (requêtes envoyées), les plus récents d'abord, ENGINE_SCANS_KEPT au plus."""
    import json
    try:
        r = _redis_conn()
        if r is None:
            return
        try:
            kept = json.loads(r.get(ENGINE_SCANS_KEY) or '[]')
        except ValueError:
            kept = []
        kept = [{'requests': int(requests_count), 'at': _utcnow().isoformat()}] + list(kept)
        r.set(ENGINE_SCANS_KEY, json.dumps(kept[:ENGINE_SCANS_KEPT]), ex=40 * 86400)
    except Exception as e:
        logger.warning('[CDSE] coût du balayage non noté : %s', e.__class__.__name__)


def engine_scans_left(now: datetime) -> int:
    """Balayages des ports encore à venir dans le mois en cours (mois UTC, celui des compteurs)."""
    from datetime import timedelta
    from zoneinfo import ZoneInfo
    paris = ZoneInfo('Europe/Paris')
    month_end = (datetime(now.year + (now.month == 12), now.month % 12 + 1, 1, tzinfo=timezone.utc))
    day = now.astimezone(paris).date()
    left = 0
    while True:
        instants = [datetime(day.year, day.month, day.day, h, m, tzinfo=paris).astimezone(timezone.utc)
                    for h, m in ENGINE_SCANS_PARIS]
        if min(instants) >= month_end:
            return left
        left += sum(1 for t in instants if now < t < month_end)
        day += timedelta(days=1)


class TileQuota:
    """Tuiles demandées à Copernicus : par visiteur et par heure, par jour et par mois pour le site (Redis)."""

    def __init__(self, redis_factory: Optional[Callable] = None, month_limit: int = SITE_REQUESTS_PER_MONTH,
                 visitor_limit: int = VISITOR_TILES_PER_HOUR, now: Optional[Callable[[], datetime]] = None,
                 anonymous_limit: int = ANONYMOUS_TILES_PER_HOUR, tiles_cap: Optional[int] = TILES_CAP_PER_MONTH):
        self._redis_factory = redis_factory
        self.month_limit, self.visitor_limit = month_limit, visitor_limit
        self.anonymous_limit, self.tiles_cap = anonymous_limit, tiles_cap
        self._now = now or (lambda: datetime.now(timezone.utc))

    def _visitor_limit(self, identity: str) -> int:
        """Un compte connecté (`u<id>`) ou un visiteur non inscrit (`ip<adresse>`) : Q13."""
        return self.visitor_limit if identity.startswith('u') else self.anonymous_limit

    def _redis(self):
        if self._redis_factory is not None:
            r = self._redis_factory()
        else:
            from Flask.utils.redis_cache import redis_conn
            r = redis_conn()
        if r is None:
            raise QuotaUnavailable('compteur de quota (Redis) injoignable')
        return r

    def _keys(self, identity: Optional[str]):
        now = self._now()
        keys = {'month': f"sat:cdse:tiles:m:{now:%Y%m}", 'day': f"sat:cdse:tiles:d:{now:%Y%m%d}"}
        if identity:
            keys['visitor'] = f"sat:cdse:tiles:v:{identity}:{now:%Y%m%d%H}"
        return keys

    def _day_limit(self, month_limit: int, month_used: int, day_used: int) -> int:
        """Part du jour : reste du mois avant aujourd'hui, divisé par les jours restants (aujourd'hui compris)."""
        now = self._now()
        days_left = calendar.monthrange(now.year, now.month)[1] - now.day + 1
        before_today = max(0, month_used - day_used)
        return max(0, math.floor((month_limit - before_today) / days_left))

    def _engine(self, engine_used: int, scans_raw) -> dict:
        """Requêtes du moteur ce mois-ci et sa réserve pour le reste du mois (inconnue sans balayage mesuré)."""
        import json
        try:
            costs = [int(x['requests']) for x in json.loads(scans_raw or '[]')]
        except (ValueError, TypeError, KeyError):
            costs = []
        scan_cost = max(costs) if costs else None
        left = engine_scans_left(self._now())
        out = {'used': engine_used, 'scan_cost': scan_cost, 'scans_left': left,
               'reserve': scan_cost * left if scan_cost is not None else None,
               'requests_per_month': self.month_limit}
        if scan_cost is None:
            out['reason'] = "réserve inconnue : coût d'un balayage des ports pas encore mesuré"
        return out

    def state(self, identity: Optional[str]) -> dict:
        """Comptes et limites, sans rien compter. Lève QuotaUnavailable sans Redis."""
        r = self._redis()
        keys = self._keys(identity)
        now = self._now()
        try:
            values = r.mget(list(keys.values()) + [_engine_month_key(now), ENGINE_SCANS_KEY])
        except Exception as e:
            raise QuotaUnavailable(f'compteur de quota illisible ({e.__class__.__name__})')
        used = {k: int(v or 0) for k, v in zip(keys, values)}
        engine = self._engine(int(values[len(keys)] or 0), values[len(keys) + 1])
        # Les tuiles ont ce que le moteur laisse : le quota du mois moins ses requêtes et sa réserve (Q13)
        tiles_limit = self.month_limit - engine['used'] - (engine['reserve'] or 0)
        if self.tiles_cap is not None:
            tiles_limit = min(tiles_limit, self.tiles_cap)
        tiles_limit = max(0, tiles_limit)
        out = {
            'month': {'used': used['month'], 'limit': tiles_limit},
            'day': {'used': used['day'], 'limit': self._day_limit(tiles_limit, used['month'], used['day'])},
            'engine': engine,
            'resets': {'visitor_in_s': 3600 - now.minute * 60 - now.second,
                       'day_in_s': 86400 - (now.hour * 3600 + now.minute * 60 + now.second)},
        }
        if identity is not None:
            out['visitor'] = {'used': used.get('visitor', 0), 'limit': self._visitor_limit(identity)}
        for part in ('month', 'day', 'visitor'):
            if part in out:
                out[part]['remaining'] = max(0, out[part]['limit'] - out[part]['used'])
        return out

    def reserve(self, identity: Optional[str]) -> Optional[dict]:
        """Compte une tuile à demander à Copernicus. Renvoie None si elle est permise, sinon le refus :
        {'part': 'month' | 'day' | 'visitor', 'reason', 'retry_after' (secondes, None pour le mois)}.
        `identity` None : sans limite par visiteur (superadmin). Lève QuotaUnavailable sans Redis."""
        s = self.state(identity)
        parts = ('month', 'day', 'visitor') if identity is not None else ('month', 'day')
        full = next((part for part in parts if s[part]['remaining'] <= 0), None)
        if full is not None:
            return self._refusal(full, s)
        # Compté d'abord, vérifié ensuite : deux demandes simultanées n'obtiennent pas toutes deux la dernière place
        keys = self._keys(identity)
        ttl = {'month': 35 * 86400, 'day': 2 * 86400, 'visitor': 3600}
        try:
            r = self._redis()
            pipe = r.pipeline()
            for part, key in keys.items():
                pipe.incr(key)
                pipe.expire(key, ttl[part])
            counts = dict(zip(keys, pipe.execute()[::2]))
            over = next((part for part in parts if int(counts[part]) > s[part]['limit']), None)
            if over is None:
                return None
            pipe = r.pipeline()
            for key in keys.values():
                pipe.decr(key)
            pipe.execute()
        except Exception as e:
            raise QuotaUnavailable(f'compteur de quota illisible ({e.__class__.__name__})')
        return self._refusal(over, s)

    @staticmethod
    def _refusal(part: str, s: dict) -> dict:
        limit = s[part]['limit']
        return {
            'month': {'part': 'month', 'retry_after': None,
                      'reason': f'part des tuiles du mois atteinte ({limit} tuiles Copernicus ; le reste du quota est '
                                f'réservé au balayage des ports)'},
            'day': {'part': 'day', 'retry_after': s['resets']['day_in_s'],
                    'reason': f'part du jour du quota du site atteinte ({limit} tuiles Copernicus)'},
            'visitor': {'part': 'visitor', 'retry_after': s['resets']['visitor_in_s'],
                        'reason': f'quota atteint ({limit} tuiles Copernicus par heure)'},
        }[part]


# ── Jeton OAuth du serveur ───────────────────────────────────────────────────────────────────────────────────────

AUTH_URL = 'https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token'
TOKEN_KEY = 'sat:cdse:token'          # écrit aussi par Flask.tasks.yolo_tasks.refresh_cdse_token (toutes les 50 min)


def _redis_token_get() -> Optional[dict]:
    import json
    from Flask.utils.redis_cache import redis_conn
    r = redis_conn()
    raw = r.get(TOKEN_KEY) if r else None
    return json.loads(raw) if raw else None


def _redis_token_set(payload: dict, ttl: int) -> None:
    import json
    from Flask.utils.redis_cache import redis_conn
    r = redis_conn()
    if r:
        r.set(TOKEN_KEY, json.dumps(payload), ex=ttl)


class TokenProvider:
    """Jeton OAuth du compte Copernicus du serveur, qui ne sort jamais du serveur : en mémoire, sinon dans Redis
    (partagé par les workers, renouvelé par Celery), sinon demandé au service d'identité, en un seul essai et sans
    attente (la tuile suivante réessaiera). Après un échec, aucune nouvelle demande pendant RETRY_AFTER_FAILURE_S :
    l'échec est redit avec sa raison, sans solliciter le service d'identité à chaque tuile."""

    MARGIN_S = 30
    RETRY_AFTER_FAILURE_S = 60

    def __init__(self, credentials: Callable[[], tuple], session=None,
                 store_get: Callable[[], Optional[dict]] = _redis_token_get,
                 store_set: Callable[[dict, int], None] = _redis_token_set, clock: Callable[[], float] = time.time):
        self._credentials, self._session = credentials, session
        self._store_get, self._store_set, self._clock = store_get, store_set, clock
        self._lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        """Oublie le jeton en mémoire et l'échec récent (identifiants changés par le superadmin)."""
        self._token, self._expires_at, self._failed_until, self._failure = None, 0.0, 0.0, None

    def _http(self):
        if self._session is not None:
            return self._session
        import requests
        return requests

    def _fetch(self, client_id: str, client_secret: str) -> tuple:
        try:
            resp = self._http().post(AUTH_URL, data={'grant_type': 'client_credentials', 'client_id': client_id,
                                                     'client_secret': client_secret},
                                     headers={'Content-Type': 'application/x-www-form-urlencoded'}, timeout=(5, 10))
        except Exception as e:
            raise RuntimeError(f"service d'identité injoignable ({e.__class__.__name__})")
        if resp.status_code != 200:
            raise RuntimeError(f"le service d'identité a répondu {resp.status_code}")
        try:
            body = resp.json()
            token, lifetime = body['access_token'], int(body['expires_in'])
        except Exception:
            raise RuntimeError("réponse du service d'identité sans jeton ni durée")
        return token, max(60, lifetime - 60)

    def __call__(self) -> str:
        client_id, client_secret = self._credentials() or (None, None)
        if not client_id or not client_secret:
            raise RuntimeError('identifiants Copernicus absents du serveur')
        with self._lock:
            now = self._clock()
            if self._token and now < self._expires_at - self.MARGIN_S:
                return self._token
            try:
                stored = self._store_get()
            except Exception as e:
                logger.debug("[COPERNICUS] Jeton partagé illisible : %s", e.__class__.__name__)
                stored = None
            fresh = isinstance(stored, dict) and float(stored.get('expires_at') or 0) > now + self.MARGIN_S
            if fresh and stored.get('token'):
                self._token, self._expires_at = stored['token'], float(stored['expires_at'])
                return self._token
            if now < self._failed_until:
                raise RuntimeError(self._failure)
            try:
                token, lifetime = self._fetch(client_id, client_secret)
            except RuntimeError as e:
                self._failed_until, self._failure = now + self.RETRY_AFTER_FAILURE_S, str(e)
                raise
            self._token, self._expires_at = token, now + lifetime
            try:
                self._store_set({'token': token, 'expires_at': now + lifetime, 'obtained_at': now}, lifetime)
            except Exception as e:
                logger.debug("[COPERNICUS] Jeton partagé non écrit : %s", e.__class__.__name__)
            return token


# ── Service ──────────────────────────────────────────────────────────────────────────────────────────────────────

class CopernicusTileService:
    """Une tuile Copernicus : du cache, ou demandée à Copernicus avec le jeton du serveur, dans le quota."""

    def __init__(self, token_provider: Callable[[], str], wms_base: Callable[[], str], cache: TileCache,
                 quota: TileQuota, session=None, health_store: Optional[Callable[[dict], None]] = None,
                 slots: Optional[threading.BoundedSemaphore] = None, now: Optional[Callable[[], datetime]] = None):
        """
        Args:
            token_provider: rend un jeton OAuth valide, ou lève une exception dont le message est la raison ;
            wms_base: rend l'adresse WMS de l'instance Copernicus du site ;
            cache, quota: cache disque et compteur ;
            session: objet offrant `get(url, params=, headers=, timeout=)` (par défaut, `requests`) ;
            health_store: reçoit la trace du dernier appel à Copernicus (santé des sources) ;
            slots: appels simultanés permis (par défaut, deux par worker).
        """
        self._token, self._wms_base, self.cache, self.quota = token_provider, wms_base, cache, quota
        self._session, self._health_store = session, health_store
        self._slots = slots or _upstream_slots
        self._now = now or (lambda: datetime.now(timezone.utc))

    def _http(self):
        if self._session is not None:
            return self._session
        import requests
        return requests

    def _trace(self, success: bool, error: Optional[str] = None) -> None:
        if self._health_store is None:
            return
        try:
            self._health_store({'success': success, 'error': error, 'at': self._now().strftime('%Y-%m-%dT%H:%M:%SZ')})
        except Exception as e:
            logger.debug("[COPERNICUS] Trace non écrite : %s", e.__class__.__name__)

    def get_tile(self, layer_id: str, layer: dict, z: int, x: int, y: int, identity: Optional[str],
                 period: Optional[dict] = None) -> dict:
        """
        Args:
            period: période et plafond de nuages lus par `parse_period` ; sans période, la tuile est refusée.

        Returns:
            {'status': 'hit' | 'fetched', 'body': octets PNG} ;
            ou {'status': 'refused' | 'failed' | 'invalid', 'http_status': …, 'reason': …, 'retry_after': s | None}.
        """
        if not isinstance(period, dict) or not all(period.get(k) is not None for k in ('from', 'to', 'maxcc')):
            return {'status': 'invalid', 'http_status': 400,
                    'reason': 'période absente : une image Copernicus se demande pour une période datée'}
        zrange = url_zoom_range(layer)
        if zrange is None or not layer.get('wms_layers'):
            return {'status': 'invalid', 'http_status': 404, 'reason': "couche sans plage de zoom ni couche WMS"}
        if not zrange[0] <= z <= zrange[1] or not (0 <= x < 2 ** z and 0 <= y < 2 ** z):
            return {'status': 'invalid', 'http_status': 400,
                    'reason': f'tuile hors de la plage de la couche (z {zrange[0]} à {zrange[1]})'}
        key = f"{layer_id}/{period['from']}_{period['to']}_cc{period['maxcc']}/{z}/{x}/{y}.png"
        cached = self.cache.get(key)
        if cached:
            return {'status': 'hit', 'body': cached}

        wms_base = self._wms_base()
        if not wms_base:                    # instance absente du `.env` : rien n'est demandé ni compté (Q14)
            return {'status': 'failed', 'http_status': 503, 'retry_after': None,
                    'reason': 'non configuré : instance Copernicus absente (COPERNICUS_WMS_INSTANCE_ID)'}
        if not self._slots.acquire(blocking=False):
            return {'status': 'refused', 'http_status': 503, 'retry_after': 1,
                    'reason': 'appels à Copernicus déjà en cours : réessayer'}
        try:
            try:
                token = self._token()
            except Exception as e:
                reason = f'jeton Copernicus indisponible ({e})'
                self._trace(False, reason)
                return {'status': 'failed', 'http_status': 503, 'retry_after': 60, 'reason': reason}
            try:
                refusal = self.quota.reserve(identity)
            except QuotaUnavailable as e:
                return {'status': 'refused', 'http_status': 503, 'retry_after': 60,
                        'reason': f'{e} : aucune tuile demandée à Copernicus'}
            if refusal:
                return {'status': 'refused', 'http_status': 429, 'retry_after': refusal['retry_after'],
                        'reason': refusal['reason'], 'quota_exceeded': refusal['part']}
            minx, miny, maxx, maxy = tile_bbox_3857(z, x, y)
            params = {'SERVICE': 'WMS', 'REQUEST': 'GetMap', 'VERSION': '1.3.0', 'LAYERS': layer['wms_layers'],
                      'STYLES': '', 'CRS': 'EPSG:3857', 'BBOX': f'{minx:.6f},{miny:.6f},{maxx:.6f},{maxy:.6f}',
                      'WIDTH': TILE_PX, 'HEIGHT': TILE_PX, 'FORMAT': 'image/png', 'TRANSPARENT': 'TRUE',
                      'TIME': f"{period['from']}/{period['to']}", 'MAXCC': period['maxcc'], 'PRIORITY': 'mostRecent'}
            try:
                resp = self._http().get(wms_base, params=params,
                                        headers={'Authorization': f'Bearer {token}'}, timeout=UPSTREAM_TIMEOUT)
            except Exception as e:
                reason = f'Copernicus injoignable ({e.__class__.__name__})'
                self._trace(False, reason)
                return {'status': 'failed', 'http_status': 502, 'retry_after': None, 'reason': reason}
            content_type = (resp.headers or {}).get('Content-Type', '')
            if resp.status_code != 200:
                reason = f'Copernicus a répondu {resp.status_code}'
                self._trace(False, reason)
                return {'status': 'failed', 'http_status': 502, 'retry_after': None, 'reason': reason}
            if not content_type.startswith('image/') or not resp.content:
                reason = 'réponse de Copernicus sans image'
                self._trace(False, reason)
                return {'status': 'failed', 'http_status': 502, 'retry_after': None, 'reason': reason}
            self.cache.put(key, resp.content)
            self._trace(True)
            return {'status': 'fetched', 'body': resp.content}
        finally:
            self._slots.release()
