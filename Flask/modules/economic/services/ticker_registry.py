"""
Registre dynamique de tickers (demand-driven).
ZSET Redis economic:watched_tickers + HASH par ticker.
Cap 500 tickers, auto-cleanup >30 jours d'inactivite.
"""
import json
import hashlib
import time
import logging
from datetime import datetime, timedelta, timezone
from typing import List, Dict, Optional

from Flask.utils.redis_cache import redis_conn, redis_get

logger = logging.getLogger(__name__)

ZSET_KEY = 'economic:watched_tickers'
META_PREFIX = 'economic:ticker_meta:'
MAX_TICKERS = 500

# ── Qui fait entrer un ticker dans l'univers du Trade-Bot (F-1, arbitrages des 14 et 15 octobre 2026) ────────────────
# Le Trade-Bot n'évalue que ses propres découvertes, son socle (seed), les inscriptions du super-administrateur (manual)
# et les recherches de l'Investo-Meter que le super-administrateur a validées (validated). Une recherche (investo_search,
# ou visitor pour un symbole hors catalogue) passe 7 jours en quarantaine, invisible du bot, puis devient candidate si
# elle a un prix et une classification ; elle n'entre dans le bot que validée.
BOT_SOURCES = frozenset({'seed', 'tradebot', 'intelligence', 'omega', 'conflict', 'sanctions', 'hhi', 'narrative',
                         'manual', 'validated'})
SEARCH_SOURCE = 'investo_search'
VALIDATED_SOURCE = 'validated'
CANDIDATE_SOURCES = frozenset({SEARCH_SOURCE, 'visitor', 'SEC'})     # 'SEC' : recherches inscrites avant le 15/10/2026
QUARANTINE_DAYS = 7
MIN_TAXONOMY = 2


def _redis():
    """Obtient la connexion Redis."""
    return redis_conn()


def yf_price_cache_key(ticker: str) -> str:
    """Cle Redis du prix yFinance d'un ticker, telle qu'ecrite par cache_manager :
    yfinance_{md5('yfinance:yfinance_any_<ticker>')}."""
    raw_key = f'yfinance:yfinance_any_{ticker}'
    return f"yfinance_{hashlib.md5(raw_key.encode(), usedforsecurity=False).hexdigest()}"


def store_yf_price(ticker: str, price_data: dict, ttl: int = 1800):
    """Ecrit un prix au format du cache yFinance (enveloppe cache_manager).

    Les taches ecrivaient sous 'yfinance_any_<ticker>', une cle que ni le
    connecteur, ni _yf_price, ni le Trade-Bot ne lisent : ecriture morte.
    """
    r = _redis()
    if not r:
        return
    now = datetime.now()
    entry = {
        'data': price_data,
        'cached_at': now.isoformat(),
        'cached_at_utc': datetime.now(timezone.utc).isoformat(),      # lu par le Trade-Bot (A04)
        'expires_at': datetime.fromtimestamp(now.timestamp() + ttl).isoformat(),
        'source': 'yfinance',
        'identifier': f'yfinance_any_{ticker}',
        'compressed': False,
    }
    r.setex(yf_price_cache_key(ticker), ttl, json.dumps(entry, default=str, ensure_ascii=False))


def _yf_price(ticker: str) -> Optional[dict]:
    """Lit le prix yfinance depuis Redis.

    Les données yfinance sont stockées par cache_manager sous la clé hashée
    yfinance_{md5('yfinance:yfinance_any_<ticker>')} avec une enveloppe
    {data: {...}, cached_at, ...}. On reproduit le hashing et on déplie
    l'enveloppe avant de renvoyer le dict de prix réel.
    """
    data = redis_get(yf_price_cache_key(ticker))
    if isinstance(data, dict) and isinstance(data.get('data'), dict):
        data = data['data']
    return data


def register_ticker(ticker: str, name: str = '', source: str = SEARCH_SOURCE,
                    sector: str = None, asset_class: str = None,
                    inertia_layer: str = None, country_expo: list = None, catalogue: str = None) -> Dict:
    """
    Inscrit un ticker dans le registre.
    Si sector/asset_class/inertia_layer sont fournis, stockes comme classification manuelle.
    Sinon, le bootstrap classifiera automatiquement via yFinance.
    Une recherche (source par defaut investo_search) entre en quarantaine pour QUARANTINE_DAYS jours.
    `catalogue` : catalogue où la recherche a trouvé le ticker (SEC, Yahoo), noté sur une inscription nouvelle.
    Retourne {'success': bool, 'ticker': str, 'status': str}.
    """
    r = _redis()
    if not r:
        return {'success': False, 'error': 'Redis indisponible'}

    ticker = ticker.upper().strip()
    if not ticker:
        return {'success': False, 'error': 'Ticker vide'}

    now = time.time()
    meta_key = f'{META_PREFIX}{ticker}'
    if r.zscore(ZSET_KEY, ticker) is not None:
        # Deja inscrit : on marque l'activite sans reecrire la fiche. Auparavant
        # source/status etaient ecrases ('SEC', 'pending') : un ticker ajoute par
        # le Trade-Bot sortait de son perimetre des qu'un visiteur l'ajoutait.
        r.zadd(ZSET_KEY, {ticker: now})
        if name and not r.hget(meta_key, 'name'):
            r.hset(meta_key, 'name', name)
        r.hincrby(meta_key, 'requests', 1)
        result = {'success': True, 'ticker': ticker, 'already_registered': True,
                  'status': r.hget(meta_key, 'status') or 'unknown'}
        # Une decouverte du Trade-Bot (sa propre chaine causale) reprend a son compte un ticker deja inscrit par une
        # recherche : jusqu'ici l'ajout etait journalise mais le ticker restait hors de l'univers du bot.
        previous = r.hget(meta_key, 'source') or ''
        if source in BOT_SOURCES and previous not in BOT_SOURCES:
            r.hset(meta_key, mapping={'source': source, 'first_source': previous,
                                      'adopted_at': datetime.utcnow().isoformat()})
            result['adopted_from'] = previous
        return result

    current_count = r.zcard(ZSET_KEY)
    if current_count >= MAX_TICKERS:
        return {'success': False, 'error': f'Limite de {MAX_TICKERS} tickers atteinte'}

    r.zadd(ZSET_KEY, {ticker: now})

    registered = datetime.utcnow()
    meta = {
        'name': name,
        'source': source,
        'status': 'pending',
        'registered_at': registered.isoformat(),
        'last_refreshed': '',
        'requests': 1,
    }
    if source in CANDIDATE_SOURCES:
        meta['quarantine_until'] = (registered + timedelta(days=QUARANTINE_DAYS)).isoformat()
    if catalogue:
        meta['catalogue'] = catalogue

    # Classification manuelle si fournie
    if sector or asset_class or inertia_layer or country_expo is not None:
        if sector:
            meta['sector'] = sector
        if asset_class:
            meta['asset_class'] = asset_class
        if inertia_layer:
            meta['inertia_layer'] = inertia_layer
        if country_expo is not None:
            meta['country_expo'] = json.dumps(country_expo)
        meta['classification_source'] = 'manual'
        meta['classified_at'] = datetime.utcnow().isoformat()

    r.hset(meta_key, mapping=meta)

    logger.info(f"[TICKER_REG] Ticker inscrit: {ticker} ({name})")
    return {'success': True, 'ticker': ticker, 'status': 'pending'}


def unregister_ticker(ticker: str) -> Dict:
    """Retire un ticker du registre."""
    r = _redis()
    if not r:
        return {'success': False, 'error': 'Redis indisponible'}

    ticker = ticker.upper().strip()
    removed = r.zrem(ZSET_KEY, ticker)
    r.delete(f'{META_PREFIX}{ticker}')

    if removed:
        logger.info(f"[TICKER_REG] Ticker retire: {ticker}")
    return {'success': True, 'removed': bool(removed)}


def get_active_tickers(max_age_days: int = 30) -> List[Dict]:
    """
    Retourne les tickers actifs (inscrits il y a moins de max_age_days).
    Enrichi avec les metadonnees et le prix courant Redis.
    """
    r = _redis()
    if not r:
        return []

    cutoff = time.time() - (max_age_days * 86400)
    tickers = r.zrangebyscore(ZSET_KEY, cutoff, '+inf', withscores=True)

    results = []
    for ticker, score in tickers:
        if isinstance(ticker, bytes):
            ticker = ticker.decode()

        meta = r.hgetall(f'{META_PREFIX}{ticker}')
        price_data = _yf_price(ticker)

        # Parse country_expo si JSON
        country_expo_raw = meta.get('country_expo', '[]')
        try:
            country_expo = json.loads(country_expo_raw) if country_expo_raw else []
        except (json.JSONDecodeError, TypeError):
            country_expo = []

        entry = {
            'ticker': ticker,
            'name': meta.get('name', ''),
            'source': meta.get('source', ''),
            'status': meta.get('status', 'unknown'),
            'registered_at': meta.get('registered_at', ''),
            'last_refreshed': meta.get('last_refreshed', ''),
            'last_active': datetime.fromtimestamp(score).isoformat(),
            'sector': meta.get('sector', ''),
            'asset_class': meta.get('asset_class', ''),
            'inertia_layer': meta.get('inertia_layer', ''),
            'country_expo': country_expo,
            'expo_status': _expo_status(meta, country_expo),
            'ccy': meta.get('ccy', ''),
            'classification_source': meta.get('classification_source', ''),
            'taxonomy_v': meta.get('taxonomy_v', ''),
            'quarantine_until': quarantine_end(meta) or '',
            'requests': int(meta.get('requests') or 1),
            'candidate_status': meta.get('candidate_status', ''),
        }

        if price_data and isinstance(price_data, dict):
            entry['current_price'] = price_data.get('current_price')
            entry['change_percent'] = price_data.get('change_percent')
            entry['trend'] = price_data.get('trend')
        else:
            entry['current_price'] = None
            entry['change_percent'] = None
            entry['trend'] = None

        results.append(entry)

    return results


def touch_ticker(ticker: str):
    """Met a jour le timestamp d'activite d'un ticker deja inscrit.

    Le score du ZSET sert de date d'activite : get_active_tickers(90 j) ecarte
    les tickers non touches. xx=True : ne reinscrit pas un ticker retire.
    """
    r = _redis()
    if r:
        r.zadd(ZSET_KEY, {ticker.upper(): time.time()}, xx=True)


def set_ticker_status(ticker: str, status: str):
    """Met a jour le statut d'un ticker (pending/bootstrapping/active/error)."""
    r = _redis()
    if r:
        r.hset(f'{META_PREFIX}{ticker.upper()}', 'status', status)


def set_ticker_refreshed(ticker: str):
    """Marque le ticker comme rafraichi maintenant."""
    r = _redis()
    if r:
        r.hset(f'{META_PREFIX}{ticker.upper()}', 'last_refreshed',
               datetime.utcnow().isoformat())


def get_ticker_count() -> int:
    """Nombre de tickers dans le registre."""
    r = _redis()
    return r.zcard(ZSET_KEY) if r else 0


# Sources jamais purgées : socle du Trade-Bot (seed), inscriptions et validations du super-administrateur
PROTECTED_SOURCES = frozenset({'seed', 'manual', VALIDATED_SOURCE})


def cleanup_inactive(max_age_days: int = 30) -> int:
    """Supprime les tickers inactifs depuis plus de max_age_days, sauf les sources protégées (seed, manual).
    Aucune tâche ne l'appelle aujourd'hui ; la protection vaut pour le jour où une tâche le fera."""
    r = _redis()
    if not r:
        return 0

    cutoff = time.time() - (max_age_days * 86400)
    old_tickers = r.zrangebyscore(ZSET_KEY, '-inf', cutoff)
    removed = 0
    for ticker in old_tickers:
        if isinstance(ticker, bytes):
            ticker = ticker.decode()
        source = r.hget(f'{META_PREFIX}{ticker}', 'source')
        source = source.decode() if isinstance(source, bytes) else source
        if source in PROTECTED_SOURCES:
            continue
        r.zrem(ZSET_KEY, ticker)
        r.delete(f'{META_PREFIX}{ticker}')
        removed += 1

    if removed:
        logger.info(f"[TICKER_REG] Cleanup: {removed} tickers inactifs supprimes")
    return removed


def manual_entries_to_review() -> List[Dict]:
    """Tickers en source 'manual' sans classification manuelle : jusqu'au 14/10/2026, une inscription anonyme d'un ticker
    absent du catalogue recevait 'manual' et entrait dans l'univers du Trade-Bot. Liste à revoir par le super-administrateur
    (les inscriptions manuelles faites sans classification apparaissent aussi)."""
    r = _redis()
    if not r:
        return []
    out = []
    for ticker in r.zrange(ZSET_KEY, 0, -1):
        ticker = ticker.decode() if isinstance(ticker, bytes) else ticker
        meta = {(k.decode() if isinstance(k, bytes) else k): (v.decode() if isinstance(v, bytes) else v)
                for k, v in (r.hgetall(f'{META_PREFIX}{ticker}') or {}).items()}
        if meta.get('source') == 'manual' and meta.get('classification_source') != 'manual':
            out.append({'ticker': ticker, 'name': meta.get('name'), 'registered_at': meta.get('registered_at'),
                        'status': meta.get('status')})
    return out


# ── Recherches de l'Investo-Meter : quarantaine, puis candidates à valider (F-1, arbitrage du 15/10/2026) ─────────────

def _decoded_meta(r, ticker: str) -> Dict:
    return {(k.decode() if isinstance(k, bytes) else k): (v.decode() if isinstance(v, bytes) else v)
            for k, v in (r.hgetall(f'{META_PREFIX}{ticker}') or {}).items()}


def _parse_utc(value) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(str(value)).replace(tzinfo=None)
    except (TypeError, ValueError):
        return None


def quarantine_end(meta: Dict) -> Optional[str]:
    """Fin de quarantaine d'une recherche : celle enregistrée, sinon inscription + 7 jours (inscriptions d'avant le
    15/10/2026). None pour une source qui n'est pas une recherche."""
    if meta.get('source') not in CANDIDATE_SOURCES:
        return None
    if meta.get('quarantine_until'):
        return meta['quarantine_until']
    registered = _parse_utc(meta.get('registered_at'))
    return (registered + timedelta(days=QUARANTINE_DAYS)).isoformat() if registered else None


def is_classified(meta: Dict) -> bool:
    """Secteur, classe d'actif et couche connus, par une classification manuelle ou automatique de taxonomie >= 2."""
    if not (meta.get('sector') and meta.get('asset_class') and meta.get('inertia_layer')):
        return False
    if meta.get('classification_source') == 'manual':
        return True
    try:
        return int(meta.get('taxonomy_v') or 0) >= MIN_TAXONOMY
    except (TypeError, ValueError):
        return False


def candidate_state(meta: Dict, price, now: datetime):
    """État d'une recherche : ('quarantine' | 'eligible' | 'incomplete' | 'rejected', raisons) ; ('', []) sinon."""
    if meta.get('source') not in CANDIDATE_SOURCES:
        return '', []
    if meta.get('candidate_status') == 'rejected':
        return 'rejected', []
    end = _parse_utc(quarantine_end(meta))
    if end and end > now:
        return 'quarantine', []
    missing = []
    if meta.get('status') == 'error':
        missing.append('ticker en erreur (symbole inconnu ou sans cours)')
    if not (isinstance(price, (int, float)) and price > 0):
        missing.append('pas de prix')
    if not is_classified(meta):
        missing.append('classification incomplète')
    return ('incomplete', missing) if missing else ('eligible', [])


def _candidate_row(ticker: str, meta: Dict, price, state: str, missing: List[str]) -> Dict:
    try:
        expo = json.loads(meta.get('country_expo') or '[]')
    except (TypeError, ValueError):
        expo = []
    return {'ticker': ticker, 'name': meta.get('name', ''), 'source': meta.get('source', ''), 'state': state,
            'missing': missing, 'registered_at': meta.get('registered_at', ''),
            'quarantine_until': quarantine_end(meta) or '', 'requests': int(meta.get('requests') or 1),
            'price': price, 'sector': meta.get('sector', ''), 'asset_class': meta.get('asset_class', ''),
            'inertia_layer': meta.get('inertia_layer', ''), 'country_expo': expo,
            'expo_status': _expo_status(meta, expo), 'status': meta.get('status', '')}


def search_candidates(now: Optional[datetime] = None) -> Dict:
    """Recherches de l'Investo-Meter par état : éligibles (quarantaine finie, prix, classification), incomplètes,
    en quarantaine ; nombre d'écartées. Aucune n'est évaluée par le Trade-Bot avant validation."""
    r = _redis()
    if not r:
        return {'error': 'Redis indisponible'}
    now = now or datetime.utcnow()
    groups = {'eligible': [], 'incomplete': [], 'quarantine': []}
    rejected = 0
    for raw in r.zrange(ZSET_KEY, 0, -1):
        ticker = raw.decode() if isinstance(raw, bytes) else raw
        meta = _decoded_meta(r, ticker)
        if meta.get('source') not in CANDIDATE_SOURCES:
            continue
        price = (_yf_price(ticker) or {}).get('current_price')
        state, missing = candidate_state(meta, price, now)
        if state == 'rejected':
            rejected += 1
        elif state in groups:
            groups[state].append(_candidate_row(ticker, meta, price, state, missing))
    groups['eligible'].sort(key=lambda c: (-c['requests'], c['registered_at']))
    groups['incomplete'].sort(key=lambda c: (-c['requests'], c['registered_at']))
    groups['quarantine'].sort(key=lambda c: c['quarantine_until'])
    return dict(groups, rejected=rejected, quarantine_days=QUARANTINE_DAYS, computed_at=now.isoformat())


def validate_candidate(ticker: str, author: str = '', note: str = '', now: Optional[datetime] = None) -> Dict:
    """Fait entrer une recherche éligible dans l'univers du Trade-Bot (source 'validated', protégée de la purge)."""
    r = _redis()
    if not r:
        return {'success': False, 'error': 'Redis indisponible'}
    ticker = ticker.upper().strip()
    if r.zscore(ZSET_KEY, ticker) is None:
        return {'success': False, 'error': 'Ticker absent du registre'}
    now = now or datetime.utcnow()
    meta = _decoded_meta(r, ticker)
    state, missing = candidate_state(meta, (_yf_price(ticker) or {}).get('current_price'), now)
    if state != 'eligible':
        return {'success': False, 'error': "Ce ticker n'est pas un candidat éligible", 'state': state, 'missing': missing}
    r.hset(f'{META_PREFIX}{ticker}', mapping={
        'source': VALIDATED_SOURCE, 'first_source': meta.get('source', ''), 'validated_at': now.isoformat(),
        'validated_by': author, 'validation_note': note[:200]})
    r.zadd(ZSET_KEY, {ticker: time.time()})          # activité : le Trade-Bot lit les tickers actifs depuis 90 jours
    logger.info("[TICKER_REG] Candidat valide par %s : %s (%s)", author or '?', ticker, meta.get('source'))
    return {'success': True, 'ticker': ticker, 'source': VALIDATED_SOURCE, 'first_source': meta.get('source', '')}


def reject_candidate(ticker: str, author: str = '', note: str = '', now: Optional[datetime] = None) -> Dict:
    """Écarte une recherche : elle reste suivie par l'Investo-Meter mais n'est plus proposée au Trade-Bot.

    Une recherche déjà validée peut aussi être écartée (décision de l'auteur du 28/11/2026 : SFRX, une société de
    chasse aux épaves validée le 24/10, cotée 0,0026 $, dont chaque évaluation ne mesurait que l'échelon de cotation) :
    la validation est révoquée, le ticker reprend sa source d'origine et sort de l'univers du Trade-Bot ; l'Investo-Meter
    le suit toujours."""
    r = _redis()
    if not r:
        return {'success': False, 'error': 'Redis indisponible'}
    ticker = ticker.upper().strip()
    meta = _decoded_meta(r, ticker) if r.zscore(ZSET_KEY, ticker) is not None else {}
    revoked = meta.get('source') == VALIDATED_SOURCE and meta.get('first_source') in CANDIDATE_SOURCES
    if meta.get('source') not in CANDIDATE_SOURCES and not revoked:
        return {'success': False, 'error': "Ce ticker n'est pas une recherche de l'Investo-Meter"}
    if not revoked and meta.get('candidate_status') == 'rejected':
        # Déjà écartée : rien n'est réécrit (un second rejet effaçait la date, l'auteur et la note du premier ; SFRX,
        # rejeté le 28/11 à 08:26:42 CET, portait le 29/11 la date d'une seconde commande, addendum 121)
        return {'success': True, 'ticker': ticker, 'revoked': False, 'already_rejected': True,
                'rejected_at': meta.get('rejected_at'), 'first_source': meta.get('first_source', '')}
    mapping = {'candidate_status': 'rejected', 'rejected_at': (now or datetime.utcnow()).isoformat(),
               'rejected_by': author, 'rejection_note': note[:200]}
    if revoked:
        mapping['source'] = meta['first_source']
        mapping['validation_revoked_at'] = mapping['rejected_at']
    r.hset(f'{META_PREFIX}{ticker}', mapping=mapping)
    return {'success': True, 'ticker': ticker, 'revoked': revoked, 'first_source': meta.get('first_source', '')}


# ── Couverture des expositions pays (audit du 14 octobre 2026, F-2) ─────────────────────────────────────────────────────
EXPO_COVERAGE_KEY = 'economic:ticker_expo_coverage'
EXPO_ALERT_SHARE = 0.05


def _expo_status(meta: dict, country_expo: list) -> str:
    """Etat de l'exposition d'une entree : celui enregistre, sinon deduit (entree anterieure a F-2)."""
    status = meta.get('expo_status')
    if status in ('known', 'unknown', 'global'):
        return status
    from .ticker_classifier import exposure_status, legacy_unverified_exposure
    if legacy_unverified_exposure(meta):
        return 'unverified'                  # classee avant F-2 sans verification, quel que soit le pays : en cours
    return exposure_status(meta.get('asset_class', ''), country_expo)


def exposure_coverage(entries: List[Dict]) -> Dict:
    """Part des actions, ETF et indices du registre dont le pays d'exposition est inconnu (alerte au-dela de 5 %) ;
    les entrees encore marquees du defaut ['US'] d'avant F-2 sont comptees a part, en cours de verification."""
    from .ticker_classifier import EXPOSED_CLASSES
    relevant = [e for e in entries if e.get('asset_class') in EXPOSED_CLASSES]
    unknown = sorted(e['ticker'] for e in relevant if e.get('expo_status') == 'unknown')
    unverified = sorted(e['ticker'] for e in relevant if e.get('expo_status') == 'unverified')
    share = len(unknown) / len(relevant) if relevant else 0.0
    return {'assets': len(relevant), 'unknown': len(unknown), 'unverified': len(unverified),
            'share_unknown': round(share, 4), 'threshold': EXPO_ALERT_SHARE, 'alert': share > EXPO_ALERT_SHARE,
            'unknown_tickers': unknown[:100], 'unverified_tickers': unverified[:100],
            'computed_at': datetime.utcnow().isoformat()}


def publish_exposure_coverage(r=None) -> Optional[Dict]:
    """Calcule la couverture sur tout le registre, la publie (economic:ticker_expo_coverage) et alerte au-dela de 5 %."""
    r = r or _redis()
    if not r:
        return None
    coverage = exposure_coverage(get_active_tickers(max_age_days=3650))
    r.setex(EXPO_COVERAGE_KEY, 7 * 86400, json.dumps(coverage))
    if coverage['alert']:
        logger.warning("[TICKER_REG] %d/%d actions, ETF et indices sans pays d'exposition connu (%.1f %% > 5 %%) : %s",
                       coverage['unknown'], coverage['assets'], coverage['share_unknown'] * 100,
                       ', '.join(coverage['unknown_tickers'][:20]))
    return coverage
