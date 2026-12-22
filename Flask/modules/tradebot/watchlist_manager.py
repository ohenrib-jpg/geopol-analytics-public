"""
Trade-Bot P0 — Watchlist Manager (Phase 7)
Gestion autonome de la watchlist : ajouts et retraits de tickers
en fonction des signaux, outcomes, et conditions de marche.

3 couches d'inertie dictent la politique de rotation :
  - fast  : rotation frequente, signal mort apres 5 jours
  - medium: rotation moderee, signal mort apres 14 jours
  - slow  : tres stable, signal mort apres 30 jours

Garde-fous : max 3 ajouts/jour, 2 retraits/jour, seed proteges.
"""

import json
import logging
import time
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# ── Politiques par couche d'inertie ────────────────────────────────────────

LAYER_POLICY = {
    'fast': {
        'dead_signal_days': 5,       # jours consecutifs parmi les actifs les plus calmes
        'min_scans_before_remove': 240,   # 5j * 48 scans/jour
        'rotation_priority': 1,      # retire en premier
    },
    'medium': {
        'dead_signal_days': 14,
        'min_scans_before_remove': 672,
        'rotation_priority': 2,
    },
    'slow': {
        'dead_signal_days': 30,
        'min_scans_before_remove': 1440,
        'rotation_priority': 3,      # retire en dernier
    },
}

# Audit du 10/10/2026 : aucun retrait n'etait possible. La tension ne descend jamais sous 19 (33 147 evaluations) alors
# que le seuil absolu etait 10 (8 pour la couche lente), et l'historique des scans s'arrete a 6 jours (288 scans) quand
# la couche moyenne en exigeait 14 et la lente 30. Le « signal mort » devient RELATIF (l'actif reste dans le quintile le
# plus calme de l'univers suivi) et se compte par actif, sans dependre de la longueur de l'historique.
DEAD_QUANTILE = 0.20
DEAD_STREAK_KEY = 'tradebot:watchlist:dead_streak'
# Ticker sans aucun cours pendant 3 jours (symbole inconnu de Yahoo, place non couverte : GAZP.ME, ILUKA.AX...) : suspendu
# (statut 'error' du registre), il n'est plus evalue. Jamais si la chaine de prix est en panne pour tout l'univers.
PRICE_SEEN_KEY = 'tradebot:watchlist:price_seen'
NO_PRICE_DAYS = 3
MAX_SUSPENSIONS_PER_DAY = 3
MIN_PRICED_SHARE = 0.8
STATE_TTL = 7 * 86400

# Limites journalieres
MAX_ADDITIONS_PER_DAY = 3
MAX_REMOVALS_PER_DAY = 2

# Cle Redis pour le journal d'operations
WATCHLIST_LOG_KEY = 'tradebot:watchlist_log'
WATCHLIST_DAILY_KEY = 'tradebot:watchlist_ops_today'

# Tickers proteges — jamais retires automatiquement :
#  - source d'enregistrement 'seed' (champ `source` du registre)
#  - classification sectorielle manuelle (champ `classification_source`)
PROTECTED_SOURCES = {'seed'}
PROTECTED_CLASSIFICATIONS = {'manual'}


def evaluate_watchlist(rc, scan_result: Dict) -> Dict:
    """
    Evalue la watchlist apres un scan. Retourne les actions a prendre.

    Args:
        rc: connexion Redis
        scan_result: resultat de SignalAggregator.scan()

    Returns:
        {
            'additions': [{'ticker': str, 'reason': str, 'layer': str}],
            'removals': [{'ticker': str, 'reason': str}],
            'executed_additions': int,
            'executed_removals': int,
        }
    """
    if not rc:
        return {'additions': [], 'removals': [], 'executed_additions': 0, 'executed_removals': 0}

    # Budget du jour (un compteur d'hier ne compte pas aujourd'hui)
    daily_ops = _get_daily_ops(rc)
    if daily_ops.get('date') != datetime.utcnow().strftime('%Y-%m-%d'):
        daily_ops = {}
    additions_left = MAX_ADDITIONS_PER_DAY - daily_ops.get('additions', 0)
    removals_left = MAX_REMOVALS_PER_DAY - daily_ops.get('removals', 0)
    suspensions_left = MAX_SUSPENSIONS_PER_DAY - daily_ops.get('suspensions', 0)

    result = {
        'additions': [],
        'removals': [],
        'suspensions': [],
        'executed_additions': 0,
        'executed_removals': 0,
    }

    # Etat tenu a chaque scan periodique, quel que soit le budget du jour
    streaks = _update_dead_streaks(rc, scan_result.get('assets', {}))
    no_price = _find_price_suspensions(rc, scan_result)

    # ── 0. Suspendre les tickers sans cours ───────────────────────────
    for ticker_info in no_price[:max(0, suspensions_left)]:
        if _execute_suspension(rc, ticker_info['ticker'], ticker_info['reason']):
            result['suspensions'].append(ticker_info)

    # ── 1. Detecter les retraits (signaux morts) ──────────────────────
    if removals_left > 0:
        dead_tickers = _find_dead_signals(rc, scan_result, streaks)
        for ticker_info in dead_tickers[:removals_left]:
            success = _execute_removal(rc, ticker_info['ticker'], ticker_info['reason'])
            if success:
                result['removals'].append(ticker_info)
                result['executed_removals'] += 1

    # ── 2. Detecter les ajouts (stress sectoriel emergent) ────────────
    if additions_left > 0:
        candidates = _find_addition_candidates(rc, scan_result)
        for candidate in candidates[:additions_left]:
            success = _execute_addition(rc, candidate['ticker'], candidate['name'],
                                        candidate['layer'], candidate['reason'],
                                        source=candidate.get('source', 'tradebot'),
                                        causal_chain=candidate.get('causal_chain'))
            if success:
                result['additions'].append(candidate)
                result['executed_additions'] += 1

    if result['executed_additions'] or result['executed_removals'] or result['suspensions']:
        logger.info(
            "[WATCHLIST] Bilan: +%d ajout(s), -%d retrait(s), %d suspension(s)",
            result['executed_additions'], result['executed_removals'], len(result['suspensions'])
        )

    return result


def _hash_json(rc, key: str) -> Dict:
    try:
        raw = rc.hgetall(key) or {}
    except Exception:
        return {}
    out = {}
    for k, v in raw.items():
        k = k.decode() if isinstance(k, bytes) else k
        v = v.decode() if isinstance(v, bytes) else v
        try:
            out[k] = json.loads(v)
        except (json.JSONDecodeError, TypeError):
            continue
    return out


def _write_hash_json(rc, key: str, values: Dict):
    """Remplace le hash (les actifs sortis de l'univers disparaissent)."""
    try:
        pipe = rc.pipeline()
    except Exception:
        pipe = None
    target = pipe if pipe is not None else rc
    try:
        target.delete(key)
        for k, v in values.items():
            target.hset(key, k, json.dumps(v))
        target.expire(key, STATE_TTL)
        if pipe is not None:
            pipe.execute()
    except Exception as e:
        logger.debug("[WATCHLIST] etat %s : %s", key, e)


def _update_dead_streaks(rc, assets: Dict) -> Dict[str, int]:
    """Scans consecutifs ou chaque actif reste dans le quintile le plus calme de l'univers (tension la plus basse)."""
    tensions = sorted(a['tension'] for a in assets.values() if a.get('tension') is not None)
    if len(tensions) < 10:
        return {}
    cutoff = tensions[int(DEAD_QUANTILE * (len(tensions) - 1))]
    previous = _hash_json(rc, DEAD_STREAK_KEY)
    streaks = {}
    for aid, a in assets.items():
        if a.get('tension') is None:
            continue
        before = previous.get(aid) if isinstance(previous.get(aid), int) else 0
        streaks[aid] = before + 1 if a['tension'] <= cutoff else 0
    _write_hash_json(rc, DEAD_STREAK_KEY, streaks)
    return streaks


def _find_dead_signals(rc, scan_result: Dict, streaks: Optional[Dict[str, int]] = None) -> List[Dict]:
    """Tickers restes parmi les plus calmes de l'univers pendant toute la duree de leur couche (5, 14 ou 30 jours)."""
    if streaks is None:
        streaks = _update_dead_streaks(rc, scan_result.get('assets', {}))
    dead = []
    for asset_id, n in streaks.items():
        if n < LAYER_POLICY['fast']['min_scans_before_remove']:
            continue
        layer = _get_ticker_layer(rc, asset_id)
        policy = LAYER_POLICY.get(layer, LAYER_POLICY['medium'])
        if n < policy['min_scans_before_remove'] or _is_protected(rc, asset_id):
            continue
        dead.append({
            'ticker': asset_id,
            'reason': f'signal mort depuis {n // 48} j (parmi les {int(DEAD_QUANTILE * 100)} % les plus calmes '
                      f'de l\'univers sur {n} scans, couche {layer})',
            'consecutive_dead': n,
            'layer': layer,
            'priority': policy['rotation_priority'],
        })
    dead.sort(key=lambda x: (x['priority'], -x['consecutive_dead']))
    return dead


def _find_price_suspensions(rc, scan_result: Dict, now: Optional[datetime] = None) -> List[Dict]:
    """Tickers du registre sans aucun cours depuis NO_PRICE_DAYS jours. Les actifs du tableau statique (cles de prix
    configurees), les tickers proteges et les scans ou la chaine de prix est en panne ne suspendent rien."""
    from .config import TRACKED_ASSETS
    assets = scan_result.get('assets', {}) or {}
    prices = scan_result.get('prices') or {}
    if not assets:
        return []
    now = now or datetime.utcnow()
    now_iso = now.isoformat()
    known = _hash_json(rc, PRICE_SEEN_KEY)
    priced_share = sum(1 for a in assets if prices.get(a) is not None) / len(assets)
    state, out = {}, []
    for aid in assets:
        rec = known.get(aid) if isinstance(known.get(aid), dict) else {}
        if prices.get(aid) is not None:
            state[aid] = {'seen': now_iso, 'missing_since': None}
            continue
        since = rec.get('missing_since') or now_iso
        state[aid] = {'seen': rec.get('seen'), 'missing_since': since}
        if aid in TRACKED_ASSETS or priced_share < MIN_PRICED_SHARE:
            continue
        try:
            missing = now - datetime.fromisoformat(since)
        except (TypeError, ValueError):
            continue
        if missing >= timedelta(days=NO_PRICE_DAYS) and not _is_protected(rc, aid):
            out.append({'ticker': aid, 'reason': f'aucun cours depuis le {since[:10]} '
                                                 f'(au moins {NO_PRICE_DAYS} jours)'})
    _write_hash_json(rc, PRICE_SEEN_KEY, state)
    return out


def _find_addition_candidates(rc, scan_result: Dict) -> List[Dict]:
    """
    Identifie des tickers a ajouter bases sur les signaux actuels.

    Strategies :
    1. Actifs correles a un ticker en tension haute
    2. Producteurs strategiques d'un secteur en stress
    """
    candidates = []
    assets = scan_result.get('assets', {})

    # Trouver les secteurs en stress (tension moyenne > 40)
    from .config import get_tracked_assets, INERTIA_LAYERS

    tracked = get_tracked_assets()
    sector_tensions = {}
    for asset_id, data in assets.items():
        cfg = tracked.get(asset_id, {})
        sector = cfg.get('sector', 'other')
        if sector not in sector_tensions:
            sector_tensions[sector] = []
        sector_tensions[sector].append(data.get('tension', 0))

    stressed_sectors = []
    for sector, tensions in sector_tensions.items():
        avg = sum(tensions) / len(tensions) if tensions else 0
        if avg > 40:
            stressed_sectors.append((sector, avg))

    # La decouverte par l'intelligence (strategie 3) et les correles d'un actif tendu (strategie 1) ne dependent pas d'un
    # secteur en stress ; seule la strategie 2 en a besoin (audit du 10/10/2026 : tout s'arretait sans secteur > 40).

    # Chercher des tickers correles non encore suivis
    already_tracked = set(tracked.keys())

    # Strategie 1 : tickers correles des actifs en tension haute
    for asset_id, data in assets.items():
        if data.get('tension', 0) < 45:
            continue
        cfg = tracked.get(asset_id, {})
        correlated = cfg.get('correlated', [])
        for corr_ticker in correlated:
            corr_upper = corr_ticker.upper().replace('-', '-')
            if corr_upper not in already_tracked and not _is_registered(rc, corr_upper):
                layer = cfg.get('layer', 'medium')
                candidates.append({
                    'ticker': corr_upper,
                    'name': corr_upper,
                    'layer': layer,
                    'reason': f'correle a {asset_id} (tension {data["tension"]:.1f}, '
                              f'secteur {cfg.get("sector", "?")})',
                })
                already_tracked.add(corr_upper)

    # Strategie 2 : producteurs strategiques via STRATEGIC_PRODUCERS
    try:
        from .config import STRATEGIC_PRODUCERS
        for sector, avg_tension in stressed_sectors:
            producers = STRATEGIC_PRODUCERS.get(sector, [])
            for ticker in producers:
                if ticker not in already_tracked and not _is_registered(rc, ticker):
                    candidates.append({
                        'ticker': ticker,
                        'name': ticker,   # pas de label dans la config
                        'layer': 'medium',
                        'reason': f'producteur strategique secteur {sector} '
                                  f'(tension moyenne {avg_tension:.1f})',
                    })
                    already_tracked.add(ticker)
    except (ImportError, AttributeError):
        pass  # STRATEGIC_PRODUCERS pas encore defini

    # Strategie 3 : decouverte par intelligence Redis
    try:
        from .ticker_discovery import discover_candidates
        intel_candidates = discover_candidates(rc, scan_result)
        for c in intel_candidates:
            if c['ticker'] not in already_tracked:
                candidates.append(c)
                already_tracked.add(c['ticker'])
    except Exception as exc:
        logger.debug("[WATCHLIST] Intelligence discovery skip: %s", exc)

    # Limiter et trier par pertinence (priority_score puis tension)
    candidates.sort(
        key=lambda x: x.get('priority_score', 0),
        reverse=True,
    )
    return candidates[:MAX_ADDITIONS_PER_DAY]


def _execute_addition(rc, ticker: str, name: str, layer: str, reason: str,
                      source: str = 'tradebot',
                      causal_chain: list = None) -> bool:
    """Inscrit un ticker dans le registre avec log et chaine causale."""
    try:
        from Flask.modules.economic.services.ticker_registry import register_ticker
        result = register_ticker(
            ticker, name=name, source=source,
            inertia_layer=layer
        )
        if not result.get('success'):
            logger.warning("[WATCHLIST] Echec ajout %s: %s", ticker, result.get('error'))
            return False

        # Stocker la chaine causale discovery dans le metadata du ticker
        if causal_chain:
            try:
                meta_key = f'economic:ticker_meta:{ticker}'
                rc.hset(meta_key, 'discovery_chain',
                        json.dumps(causal_chain, ensure_ascii=False))
                rc.hset(meta_key, 'discovery_reason', reason)
                rc.hset(meta_key, 'discovery_source', source)
            except Exception:
                pass

        # Bootstrap Celery
        try:
            from Flask.celery_app import celery_app
            celery_app.send_task(
                'Flask.tasks.ticker_tasks.bootstrap_ticker_history',
                kwargs={'ticker': ticker, 'name': name},
                queue='celery'
            )
        except Exception:
            pass

        _log_operation(rc, 'ADD', ticker, reason, source=source,
                       causal_chain=causal_chain)
        _increment_daily_ops(rc, 'additions')
        logger.info("[WATCHLIST] +ADD %s (%s, %s) — %s", ticker, layer, source, reason)
        return True
    except Exception as e:
        logger.error("[WATCHLIST] Erreur ajout %s: %s", ticker, e)
        return False


def _execute_suspension(rc, ticker: str, reason: str) -> bool:
    """Statut 'error' au registre : le ticker n'est plus evalue (get_tracked_assets) ; un nouvel ajout depuis le catalogue
    relance son amorcage."""
    try:
        from Flask.modules.economic.services.ticker_registry import META_PREFIX
        key = f'{META_PREFIX}{ticker.upper()}'
        rc.hset(key, 'status', 'error')
        rc.hset(key, 'error_reason', reason)
        _log_operation(rc, 'SUSPEND', ticker, reason)
        _increment_daily_ops(rc, 'suspensions')
        logger.info("[WATCHLIST] SUSPEND %s — %s", ticker, reason)
        return True
    except Exception as e:
        logger.error("[WATCHLIST] Erreur suspension %s: %s", ticker, e)
        return False


def _execute_removal(rc, ticker: str, reason: str) -> bool:
    """Retire un ticker du registre avec log."""
    try:
        from Flask.modules.economic.services.ticker_registry import unregister_ticker
        result = unregister_ticker(ticker)
        if not result.get('success'):
            return False

        _log_operation(rc, 'REMOVE', ticker, reason)
        _increment_daily_ops(rc, 'removals')
        logger.info("[WATCHLIST] -REMOVE %s — %s", ticker, reason)
        return True
    except Exception as e:
        logger.error("[WATCHLIST] Erreur retrait %s: %s", ticker, e)
        return False


# ── Helpers ────────────────────────────────────────────────────────────────

def _load_scan_history(rc, max_entries: int = 1440) -> List[Dict]:
    """Charge l'historique des scans depuis Redis (plus recent d'abord)."""
    raw = rc.lrange('tradebot:scan_history', 0, max_entries - 1)
    history = []
    for entry in (raw or []):
        if isinstance(entry, bytes):
            entry = entry.decode('utf-8', errors='replace')
        try:
            history.append(json.loads(entry))
        except (json.JSONDecodeError, TypeError):
            continue
    return history


def _get_ticker_layer(rc, ticker: str) -> str:
    """Determine la couche d'inertie d'un ticker."""
    from Flask.modules.economic.services.ticker_registry import META_PREFIX
    meta = rc.hgetall(f'{META_PREFIX}{ticker}')
    if meta:
        layer = meta.get('inertia_layer', '') or meta.get(b'inertia_layer', b'')
        if isinstance(layer, bytes):
            layer = layer.decode()
        if layer in LAYER_POLICY:
            return layer

    # Fallback : verifier dans TRACKED_ASSETS statique
    from .config import TRACKED_ASSETS
    for aid, cfg in TRACKED_ASSETS.items():
        tickers = cfg.get('tickers', [])
        if ticker in tickers or aid == ticker:
            return cfg.get('layer', 'medium')

    return 'medium'


def _registry_tickers(asset_id: str) -> List[str]:
    """Tickers du registre derriere un asset_id du scan.

    get_tracked_assets() cle les actifs connus par un asset_id stable
    (NASDAQ, BTC, EUR_JPY...) alors que le registre est cle par ticker yFinance
    (^IXIC, BTC-USD, EURJPY=X) ; pour les autres, asset_id == ticker.
    """
    from .config import TRACKED_ASSETS
    tickers = list((TRACKED_ASSETS.get(asset_id) or {}).get('tickers', []))
    if asset_id not in tickers:
        tickers.append(asset_id)
    return tickers


def _is_protected(rc, asset_id: str) -> bool:
    """Verifie si un actif est protege (seed ou classe manuellement — jamais retire auto).

    'seed' est une valeur du champ `source` (enregistrement), pas de
    `classification_source` (qui vaut yfinance_auto / heuristic / manual) :
    l'ancienne lecture de ce seul champ ne protegeait jamais les tickers seed.
    """
    from Flask.modules.economic.services.ticker_registry import META_PREFIX
    for ticker in _registry_tickers(asset_id):
        values = rc.hmget(f'{META_PREFIX}{ticker}', ['source', 'classification_source'])
        source, classification = [v.decode() if isinstance(v, bytes) else (v or '')
                                  for v in (values or [None, None])]
        if source in PROTECTED_SOURCES or classification in PROTECTED_CLASSIFICATIONS:
            return True
    return False


def _is_registered(rc, ticker: str) -> bool:
    """Verifie si un ticker est deja inscrit pour le Trade-Bot. Une recherche de l'Investo-Meter (en quarantaine ou
    candidate) ne compte pas : la decouverte du bot peut la reprendre a son compte avec sa chaine causale (F-1)."""
    from Flask.modules.economic.services.ticker_registry import BOT_SOURCES, META_PREFIX, ZSET_KEY
    if not rc.zscore(ZSET_KEY, ticker):
        return False
    source = rc.hget(f'{META_PREFIX}{ticker}', 'source')
    source = source.decode() if isinstance(source, bytes) else source
    return source is None or source in BOT_SOURCES


def _get_daily_ops(rc) -> Dict:
    """Recupere le compteur d'operations du jour."""
    raw = rc.get(WATCHLIST_DAILY_KEY)
    if raw:
        if isinstance(raw, bytes):
            raw = raw.decode()
        try:
            return json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            pass
    return {'additions': 0, 'removals': 0, 'date': ''}


def _increment_daily_ops(rc, op_type: str):
    """Incremente le compteur journalier."""
    ops = _get_daily_ops(rc)
    today = datetime.utcnow().strftime('%Y-%m-%d')
    if ops.get('date') != today:
        ops = {'additions': 0, 'removals': 0, 'date': today}
    ops[op_type] = ops.get(op_type, 0) + 1
    rc.setex(WATCHLIST_DAILY_KEY, 86400, json.dumps(ops))


def _log_operation(rc, action: str, ticker: str, reason: str,
                   source: str = 'tradebot', causal_chain: list = None):
    """Ajoute une entree au journal d'operations (audit trail Redis + PG)."""
    entry = {
        'action': action,
        'ticker': ticker,
        'reason': reason,
        'source': source,
        'timestamp': datetime.utcnow().isoformat(),
    }
    if causal_chain:
        entry['causal_chain'] = causal_chain

    rc.lpush(WATCHLIST_LOG_KEY, json.dumps(entry, ensure_ascii=False))
    rc.ltrim(WATCHLIST_LOG_KEY, 0, 499)  # garder 500 dernieres ops (temps reel)

    # Persistance PostgreSQL (immutable, tracabilite legale)
    _persist_audit('watchlist_' + action.lower(), ticker, action, entry)


def get_watchlist_log(rc, limit: int = 50) -> List[Dict]:
    """Retourne le journal des operations watchlist."""
    raw = rc.lrange(WATCHLIST_LOG_KEY, 0, limit - 1)
    log = []
    for entry in (raw or []):
        if isinstance(entry, bytes):
            entry = entry.decode('utf-8', errors='replace')
        try:
            log.append(json.loads(entry))
        except (json.JSONDecodeError, TypeError):
            continue
    return log


def _persist_audit(event_type: str, ticker: str, action: str, detail: dict):
    """INSERT immutable dans tradebot_audit_log (PostgreSQL), sans contexte Flask (appele depuis Celery).
    Un echec n'est plus perdu : file de reprise Redis, rejouee a l'ecriture suivante (audit.py, A05)."""
    from .audit import persist
    persist(event_type, ticker, action, detail)
