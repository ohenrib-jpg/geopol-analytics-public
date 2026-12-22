"""
Taches Celery — Trade-Bot P0
Scan periodique des signaux, detection de triggers, stockage historique.
"""

import json
import logging
import math
import time
from datetime import datetime, timedelta, timezone

from Flask.celery_app import celery_app

logger = logging.getLogger(__name__)


def _get_app():
    """Cree/recupere l'app Flask — utilise le cache partage."""
    from Flask.tasks.task_utils import _get_app as _shared_get_app
    return _shared_get_app()


def _get_redis():
    """Obtient une connexion Redis."""
    try:
        from Flask.utils.redis_cache import redis_conn
        return redis_conn()
    except Exception:
        return None


def _last_price_key(asset_id):
    return f'tradebot:last_price:{asset_id}'


def remember_price(rc, asset_id, price, as_of=None):
    """Memorise le dernier prix connu d'un actif (identifiant canonique), date en UTC, avec sa seance (as_of) quand
    elle est connue. Sans seance fournie, celle deja memorisee est gardee si le prix est le meme cours."""
    if not rc or price is None:
        return
    from Flask.modules.tradebot.config import LAST_PRICE_MAX_AGE_S, resolve_asset_id
    from Flask.modules.tradebot.utils import safe_json
    try:
        key = _last_price_key(resolve_asset_id(asset_id))
        if as_of is None:
            known = safe_json(rc.get(key))
            if isinstance(known, dict) and known.get('as_of') and known.get('price') is not None \
                    and abs(float(known['price']) - float(price)) < 1e-9:
                as_of = known['as_of']
        memo = {'price': float(price), 'at': datetime.now(timezone.utc).isoformat()}
        if as_of:
            memo['as_of'] = str(as_of)[:10]
        rc.setex(key, LAST_PRICE_MAX_AGE_S, json.dumps(memo))
    except Exception as e:
        logger.debug("[TRADEBOT] remember_price(%s): %s", asset_id, e)


def _is_continuous_market(asset_id):
    from Flask.modules.tradebot import quotes
    from Flask.modules.tradebot.config import get_tracked_assets
    cfg = get_tracked_assets().get(asset_id) or {}
    return quotes.is_continuous(cfg.get('class'), (cfg.get('tickers') or [asset_id])[0])


def _get_price_quote(asset_id, rc, now=None):
    """Prix d'un actif : {'price', 'age_s', 'source', 'as_of', 'stale', 'missing_sessions'} ou None.

    1. Cache yFinance (cles hashees par cache_manager, enveloppe {data, cached_at}).
    2. A defaut, dernier prix connu memorise par le Trade-Bot : le cache yFinance
       ne vit qu'une heure, si bien que la nuit, le week-end ou entre deux
       rafraichissements une decision restait sans prix (21 % des decisions
       jusqu'au 2026-10-01) et ne pouvait jamais etre evaluee. Marche ferme,
       le dernier cours EST le prix courant.

    A04 (plan T2 du 15/10/2026) : la fraicheur se juge a la seance du cours (Flask/modules/tradebot/quotes.py), les
    ages en UTC. Un cours perime est rendu avec stale=True : il ne sert ni a ouvrir, ni a fermer, ni a evaluer
    (_get_current_price ne rend que des cours frais).
    """
    if not rc:
        return None
    try:
        from Flask.modules.tradebot import quotes
        from Flask.modules.tradebot.config import (
            LAST_PRICE_MAX_AGE_S, get_yfinance_redis_keys, resolve_asset_id,
            yf_cache_key as _yf_cache_key,
        )
        from Flask.modules.tradebot.utils import safe_json
        now = now or datetime.now(timezone.utc)
        resolved = resolve_asset_id(asset_id)
        continuous = _is_continuous_market(resolved)
        keys = get_yfinance_redis_keys().get(resolved, []) or [f'yfinance_any_{asset_id}']
        for logical_key in keys:
            envelope = safe_json(rc.get(_yf_cache_key(logical_key)))
            if not isinstance(envelope, dict):
                continue
            data = envelope['data'] if isinstance(envelope.get('data'), dict) else envelope
            price = data.get('current_price') or data.get('regularMarketPrice')
            if price is None:
                continue
            # cached_at_utc depuis le 15/10/2026 ; cached_at seul est l'heure locale du serveur (cache_manager)
            fresh = quotes.freshness(data.get('as_of'), envelope.get('cached_at_utc') or envelope.get('cached_at'),
                                     now, continuous)
            if not fresh['stale']:
                remember_price(rc, resolved, price, data.get('as_of'))
            return {'price': float(price), 'age_s': fresh['age_s'] or 0, 'source': 'live', 'as_of': data.get('as_of'),
                    'stale': fresh['stale'], 'missing_sessions': fresh['missing_sessions']}

        # Indices chinois codés à la manière d'AkShare (sh000300) : yFinance ne les cote pas toujours (CSI300 :
        # aucun cours du 17/10 au 28/11/2026), le module économique les range toutes les 3 h (correctif du 28/11/2026)
        akshare = _akshare_quote(resolved, rc, now)
        if akshare:
            return akshare

        last = safe_json(rc.get(_last_price_key(resolved)))
        if isinstance(last, dict) and last.get('price') is not None:
            fresh = quotes.freshness(last.get('as_of'), last.get('at'), now, continuous)
            if fresh['age_s'] is not None and fresh['age_s'] <= LAST_PRICE_MAX_AGE_S:
                return {'price': float(last['price']), 'age_s': fresh['age_s'], 'source': 'last_known',
                        'as_of': last.get('as_of'), 'stale': fresh['stale'],
                        'missing_sessions': fresh['missing_sessions']}
    except Exception as e:
        logger.debug("[TRADEBOT] _get_price_quote(%s): %s", asset_id, e)
    return None


AKSHARE_INDICES_KEY = 'flux:prices:ak:main_indices'


def _akshare_quote(asset_id, rc, now):
    """Cours d'un indice chinois coté par AkShare (ticker sh000300, sz399001), lu dans le relevé des indices principaux
    que range la tâche precompute_flux_akshare (toutes les 3 h), ou None. La séance du cours se déduit de l'heure du
    relevé sur le calendrier de Shanghai : le champ « date » d'AkShare est le jour du relevé (un samedi pour la séance
    du vendredi). Même format que _get_price_quote, source 'akshare'."""
    from Flask.modules.tradebot import market_hours, quotes
    from Flask.modules.tradebot.config import get_tracked_assets
    from Flask.modules.tradebot.utils import safe_json
    cfg = get_tracked_assets().get(asset_id) or {}
    codes = [str(t).lower() for t in (cfg.get('tickers') or []) if market_hours.is_akshare_code(t)]
    if not codes:
        return None
    payload = safe_json(rc.get(AKSHARE_INDICES_KEY))
    data = payload.get('data') if isinstance(payload, dict) else None
    if not isinstance(data, dict):
        return None
    indices = data.get('indices') or {}
    for code in codes:
        entry = indices.get(code)
        if not isinstance(entry, dict) or not entry.get('success') or entry.get('current_price') is None:
            continue
        read_at = entry.get('timestamp') or data.get('timestamp')
        read_utc = quotes.to_utc(read_at)
        if read_utc is None:
            continue
        as_of = market_hours.last_session_date('shanghai', read_utc).isoformat()
        fresh = quotes.freshness(as_of, read_utc, now, False)
        price = float(entry['current_price'])
        if not fresh['stale']:
            remember_price(rc, asset_id, price, as_of)
        return {'price': price, 'age_s': fresh['age_s'], 'source': 'akshare', 'as_of': as_of,
                'stale': fresh['stale'], 'missing_sessions': fresh['missing_sessions']}
    return None


def _utcnow():
    """Heure courante (UTC) des règles de cours des positions ; les tests la fixent."""
    return datetime.now(timezone.utc)


def _trade_market(trade):
    """Place de cotation de l'actif d'une position (None : inconnue)."""
    from Flask.modules.tradebot import market_hours
    from Flask.modules.tradebot.config import get_tracked_assets, resolve_asset_id
    asset_id = resolve_asset_id(trade.get('asset_id', ''))
    cfg = get_tracked_assets().get(asset_id) or {}
    symbol = (cfg.get('tickers') or [asset_id])[0]
    return market_hours.market_of(symbol, cfg.get('class'))


def quote_predates_position(trade, quote, now=None):
    """Le cours `quote` est-il d'une séance antérieure à l'ouverture de la position `trade` ?

    Correctif du 28/11/2026 (addendum 120) : un ordre décidé marché fermé s'exécute au cours d'ouverture de la séance
    suivante (archive), mais la gestion des positions lisait le cache des cours, qui peut encore servir la clôture de
    la veille, tenue pour fraîche (une séance manquante est tolérée). NVDA (v2, 23/11) : ouverte à 167,04 après une
    clôture du vendredi à 125,53, la vente « gagnait » 41 $, le stop suiveur est descendu à 139,00 et le cours réel l'a
    franchi une heure après ; AMAT (v1, 05/11) : ouverte à 347,60, fermée 1,4 s après sur un faux stop de perte, à la
    clôture précédente (369,40). La séance du cours se compare à celle de l'ouverture (place de l'actif) ; place ou
    séance inconnues : l'heure du relevé à celle de l'ouverture."""
    from Flask.modules.tradebot import market_hours, quotes
    opened = quotes.to_utc(trade.get('opened_at'))
    if opened is None or not quote:
        return False
    market = _trade_market(trade)
    as_of = quotes.as_date(quote.get('as_of'))
    if market and as_of:
        return as_of < market_hours.session_date(market, opened)
    age = quote.get('age_s')
    if age is None:
        return False
    now = quotes.to_utc(now) if now else _utcnow()
    return now - timedelta(seconds=age) < opened


def quote_before_current_session(trade, quote, now=None):
    """Place ouverte, le cours `quote` est-il d'une séance antérieure à la séance en cours ?

    Correctif du 05/12/2026 (addendum 140, décision de l'auteur) : quote_predates_position écarte un cours antérieur à
    l'ouverture de la position, mais une fois la place ouverte, le cache peut encore servir la clôture de la veille,
    tenue pour fraîche. AMAT (v1, 04/12) : vente ouverte le 01/12, fermée à l'horizon à 16:13 CET à 344,08, la clôture
    du 03/12, alors que la séance avait ouvert à 325,08 ; onze sorties sur quarante-neuf faites place ouverte depuis le
    14/10. Places boursières seulement (market_hours.EXCHANGES) : cryptomonnaies, contrats à terme et change, cotés en
    continu ou presque, gardent la seule règle de fraîcheur. Séance du cours inconnue : l'heure du relevé. Un jour férié
    non tabulé (place tenue pour ouverte) repousse la sortie à la séance suivante."""
    from Flask.modules.tradebot import market_hours, quotes
    market = _trade_market(trade)
    if not quote or market not in market_hours.EXCHANGES:
        return False
    now = quotes.to_utc(now) if now else _utcnow()
    if not market_hours.is_open(market, now):
        return False
    session = market_hours.last_session_date(market, now)
    as_of = quotes.as_date(quote.get('as_of'))
    if as_of is not None:
        return as_of < session
    age = quote.get('age_s')
    if age is None:
        return True                       # ni séance ni heure du relevé, place ouverte : on attend un cours daté
    return market_hours.last_session_date(market, now - timedelta(seconds=age)) < session


def position_price(trade, rc, now=None):
    """Cours d'une position ouverte pour ses stops, son horizon et ses sorties (les deux moteurs) : un cours frais, de
    la séance de l'ouverture ou d'une séance suivante, et, place ouverte, de la séance en cours (addendum 140) ; sinon
    None, et la position attend le cours suivant."""
    quote = _get_price_quote(trade['asset_id'], rc)
    if (not quote or quote.get('stale') or quote_predates_position(trade, quote, now)
            or quote_before_current_session(trade, quote, now)):
        return None
    return quote['price']


def _get_current_price(asset_id, rc):
    """Prix courant (float) d'un cours frais, ou None (absent ou perime) — voir _get_price_quote."""
    quote = _get_price_quote(asset_id, rc)
    return quote['price'] if quote and not quote.get('stale') else None


def _insert_returning_id(db_manager, sql, params):
    """INSERT ... RETURNING id dans une transaction commitee.

    execute_query ne commite pas et execute_update ne renvoie rien : l'id
    etait jusqu'ici relu par « derniere decision de cet actif », ce qui
    pouvait rattacher un trade a la mauvaise decision.
    """
    get_conn = getattr(db_manager, 'get_connection', None)
    if get_conn is not None:
        conn = get_conn()
        try:
            cur = conn.cursor()
            cur.execute(sql + ' RETURNING id', params)
            row = cur.fetchone()
            conn.commit()
            if row is None:
                return None
            return row['id'] if isinstance(row, dict) else row[0]
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
    db_manager.execute_update(sql, params)
    return None


@celery_app.task(name='geopol.tradebot.periodic_scan',
                 bind=True, max_retries=1, time_limit=600,
                 soft_time_limit=540)
def tradebot_periodic_scan(self):
    """
    Scan periodique des signaux Trade-Bot.
    Lit les caches Redis, calcule les tensions par actif,
    detecte les triggers et stocke le resultat.
    Appele toutes les 30min par Beat.
    """
    try:
        rc = _get_redis()
        if not rc:
            logger.warning("[TRADEBOT] Redis indisponible, scan annule")
            return {'error': 'Redis unavailable'}

        from Flask.modules.tradebot.signal_aggregator import SignalAggregator, record_dispatch
        aggregator = SignalAggregator()
        result = aggregator.scan(rc, persist=True)

        # Dernier prix connu de chaque actif (evaluation la nuit et le week-end)
        for aid, price in (result.get('prices') or {}).items():
            remember_price(rc, aid, price)

        # Archive des lectures brutes du moteur v2 (PostgreSQL, pas dans Redis)
        observation = result.pop('v2_observation', None)
        if observation:
            try:
                _persist_v2_observation(observation)
            except Exception as obs_err:
                logger.warning("[TRADEBOT-V2] Archive des lectures: %s", obs_err)

        # Stocker le resultat du scan dans Redis
        scan_json = json.dumps(result, default=str, ensure_ascii=False)
        rc.setex('tradebot:last_scan', 3600, scan_json)  # TTL 1h

        # Stocker l'historique des tensions (liste capped)
        history_entry = {
            'scanned_at': result['scanned_at'],
            'global_stress': result['global_stress'],
            'tensions': {
                aid: {
                    'tension': a['tension'],
                    'delta': a['delta'],
                    'triggered': a['triggered'],
                }
                for aid, a in result.get('assets', {}).items()
            },
        }
        rc.lpush('tradebot:scan_history', json.dumps(history_entry, default=str))
        rc.ltrim('tradebot:scan_history', 0, 287)  # garder 6 jours (288 x 30min)

        triggers = result.get('triggers', [])
        alive = sum(1 for v in result.get('redis_health', {}).values() if v)
        total = len(result.get('redis_health', {}))

        logger.info(
            "[TRADEBOT] Scan OK — stress=%.1f, triggers=%s, redis=%d/%d",
            result['global_stress'], triggers or 'none', alive, total
        )

        # Si triggers detectes, lancer l'analyse contextuelle du moteur v1
        # Budget : max 5 contexts par scan pour preserver les quotas LLM.
        # L'agregateur trie deja : seuil critique d'abord, puis ecart le plus atypique.
        # Moteur v2 : en periode fantome, il decide sur le carnet 'v2' ; apres la bascule,
        # il remplace le v1. Depuis la v2.2, il choisit ses propres candidats, a son rythme.
        from Flask.modules.tradebot.config import TRADEBOT_ENGINE
        from Flask.tasks.tradebot_v2_tasks import v2_decide, v2_manage_positions
        v2_book = 'main' if TRADEBOT_ENGINE == 'v2' else 'v2'
        MAX_CONTEXTS_PER_SCAN = 5
        if triggers:
            for asset_id in triggers[:MAX_CONTEXTS_PER_SCAN]:
                record_dispatch(rc, asset_id, result['assets'][asset_id]['tension'])
                if TRADEBOT_ENGINE != 'v2':
                    _build_trigger_context.delay(asset_id, result['assets'][asset_id])
            if len(triggers) > MAX_CONTEXTS_PER_SCAN:
                logger.info(
                    "[TRADEBOT] Budget: %d/%d triggers traites (quota protection)",
                    MAX_CONTEXTS_PER_SCAN, len(triggers)
                )

        # O3 (11/11/2026) : un actif refuse faute de place est reexamine des qu'une place se libere, dans les deux
        # carnets (blocked_orders.py), par la decision normale de son moteur, dans le budget de contextes du scan
        from Flask.modules.tradebot import blocked_orders
        if TRADEBOT_ENGINE != 'v2':
            budget = max(0, MAX_CONTEXTS_PER_SCAN - len(triggers[:MAX_CONTEXTS_PER_SCAN]))
            try:
                # Hors budget : la note reste, l'actif passe a un scan suivant
                freed_v1 = blocked_orders.due('main', len(_open_assets('main')), rc, limit=budget,
                                              skip=triggers[:MAX_CONTEXTS_PER_SCAN])
            except Exception as freed_err:
                logger.warning("[TRADEBOT] Places liberees (v1) : %s", freed_err)
                freed_v1 = []
            freed_v1 = [a for a in freed_v1 if a in (result.get('assets') or {})]
            for asset_id in freed_v1:
                _build_trigger_context.delay(asset_id, result['assets'][asset_id])
            if freed_v1:
                logger.info("[TRADEBOT] Places liberees (v1) : %s", ', '.join(freed_v1))

        # v2.2 : candidats propres au moteur v2 (rhythm.select_candidates), au plus 5 par scan
        try:
            held_v2 = _open_assets(v2_book)
            freed_v2 = blocked_orders.due(v2_book, len(held_v2), rc, limit=MAX_CONTEXTS_PER_SCAN)
            candidates = v2_candidates(rc, result, held_v2, freed_v2)
        except Exception as cand_err:
            logger.warning("[TRADEBOT-V2] Candidats : %s", cand_err)
            candidates = []
        for asset_id, why in candidates:
            v2_decide.delay(asset_id, dict(result['assets'][asset_id], v2_candidate=why), v2_book)
        if candidates:
            logger.info("[TRADEBOT-V2] Candidats [%s] : %s", v2_book,
                        ', '.join(f'{a} ({w})' for a, w in candidates))

        # Sorties du carnet v2 (retournement, stop suiveur, horizon) a chaque scan,
        # jour et nuit : les cryptos cotent en continu
        v2_manage_positions.delay(v2_book)

        # Livre « secteurs » (rotation dirigee par OMEGA, protocole du 02/12/2026), en mode fantome, a chaque scan :
        # il n'entre dans aucun des deux autres moteurs
        try:
            from Flask.tasks.tradebot_sector_tasks import sector_step
            sector_step.delay()
        except Exception as sector_err:
            logger.warning("[TRADEBOT-SECTEURS] Lancement du pas : %s", sector_err)

        # ── Watchlist autonome (Phase 7) ──────────────────────────────
        # Evaluation apres chaque scan — ajouts/retraits selon signaux
        watchlist_result = {}
        try:
            from Flask.modules.tradebot.watchlist_manager import evaluate_watchlist
            watchlist_result = evaluate_watchlist(rc, result)
        except Exception as wl_err:
            logger.warning("[TRADEBOT] Watchlist evaluation error: %s", wl_err)

        # ── Audit PG : trace immutable de chaque scan ────────────────
        try:
            _persist_scan_audit(result, triggers, watchlist_result)
        except Exception:
            pass  # Redis reste la source temps reel

        return {
            'global_stress': result['global_stress'],
            'triggers': triggers,
            'redis_alive': f'{alive}/{total}',
            'watchlist': watchlist_result,
        }

    except Exception as e:
        logger.error("[TRADEBOT] Scan error: %s", e, exc_info=True)
        raise self.retry(exc=e, countdown=120)


@celery_app.task(name='geopol.tradebot.build_trigger_context',
                 bind=True, max_retries=1, time_limit=600,
                 soft_time_limit=540)
def _build_trigger_context(self, asset_id, trigger_data):
    """
    Pipeline autonome complet pour un actif declencheur :
    1. Construit le dossier contextuel (Redis + disque, zero quota)
    2. AlgoDecider tente une decision algorithmique
    3. Si algo = 'needs_llm' → convoque le LLM automatiquement
    4. Enregistre la decision (algo ou LLM) dans Redis + PostgreSQL

    Le super-admin peut toujours questionner/overrider via /api/analyze.
    En ghost mode, aucun ordre reel n'est passe.
    """
    from Flask.modules.tradebot.config import resolve_asset_id, tradable
    # Rendement ou indice de volatilité : observé, jamais négocié ; aucune décision (addendum 142)
    if not tradable(resolve_asset_id(asset_id)):
        return {'asset_id': asset_id, 'skipped': 'not_tradable'}
    try:
        rc = _get_redis()
        if not rc:
            return {'error': 'Redis unavailable'}

        # ── Etape 0 : Verifier le cache de decision ────────────────────
        # Si les signaux sont identiques au scan precedent, reutiliser
        from Flask.modules.tradebot.decision_cache import (
            fingerprint, get_cached_decision, put_cached_decision,
        )
        # La direction OMEGA fait partie de l'empreinte : si elle change, la decision
        # en cache ne vaut plus
        try:
            from Flask.modules.tradebot.utils import safe_json as _sj
            _dirs = _sj(rc.get('omega:directions')) or {}
            _omega_entry = (_dirs.get('assets') or {}).get(asset_id) or {}
            trigger_data = {**trigger_data, 'omega_direction': _omega_entry.get('direction')}
        except Exception:
            pass
        fp = fingerprint(asset_id, trigger_data)
        cached = get_cached_decision(rc, fp)
        if cached:
            # Decision en cache = zero appel LLM, zero context build
            rc.setex(
                f'tradebot:decision:{asset_id}', 3600,
                json.dumps(cached, default=str, ensure_ascii=False)
            )
            return {
                'asset_id': asset_id,
                'action': cached.get('action'),
                'confidence': cached.get('confidence'),
                'decision_path': 'cached',
                'tension': trigger_data.get('tension'),
            }

        app = _get_app()
        with app.app_context():
            from Flask.modules.tradebot.context_builder import ContextBuilder
            from Flask.modules.tradebot.algo_decider import AlgoDecider

            db_manager = None
            try:
                _ctx = app.config.get('APP_CONTEXT') or app.config.get('_app_context')
                if _ctx and hasattr(_ctx, 'get_component'):
                    db_manager = _ctx.get_component('db_manager')
                else:
                    db_manager = app.config.get('db_manager')
            except Exception:
                pass

            # ── Etape 1 : Construire le dossier complet ─────────────────
            builder = ContextBuilder()
            dossier = builder.build(asset_id, trigger_data, rc, db_manager)

            # Stocker le dossier dans Redis (dashboard consultation)
            dossier_json = json.dumps(dossier, default=str, ensure_ascii=False)
            rc.setex(f'tradebot:context:{asset_id}', 3600, dossier_json)

            # ── Etape 2 : Decision algorithmique ────────────────────────
            # Recuperer les metriques temporelles du dernier scan
            temporal_dynamics = None
            cross_asset = None
            try:
                last_scan_raw = rc.get('tradebot:last_scan')
                if last_scan_raw:
                    if isinstance(last_scan_raw, bytes):
                        last_scan_raw = last_scan_raw.decode('utf-8', errors='replace')
                    last_scan = json.loads(last_scan_raw)
                    temporal_dynamics = last_scan.get('temporal_dynamics')
                    cross_asset = last_scan.get('cross_asset_coherence')
            except Exception:
                pass

            decider = AlgoDecider()
            decision_framework = dossier.get('decision_framework', {})
            algo_decision = decider.evaluate(
                asset_id, trigger_data, decision_framework,
                temporal_dynamics=temporal_dynamics,
                cross_asset=cross_asset,
                db_manager=db_manager,
            )

            decision_dict = algo_decision.to_dict()
            decision_path = algo_decision.decision_path

            logger.info(
                "[TRADEBOT] %s %s — path=%s, action=%s, confidence=%.2f "
                "(tension=%.1f, reason=%s)",
                asset_id, algo_decision.rationale[:80],
                decision_path, algo_decision.action,
                algo_decision.confidence,
                trigger_data.get('tension', 0),
                trigger_data.get('trigger_reason', '?'),
            )

            # ── Etape 3 : Si besoin, convoquer le LLM ──────────────────
            llm_analysis = None
            if decision_path == 'needs_llm':
                try:
                    from Flask.modules.tradebot.meta_analyst import MetaAnalyst

                    ctx = app.config.get('APP_CONTEXT') or app.config.get('_app_context')
                    if ctx and hasattr(ctx, 'get_component'):
                        analyst = MetaAnalyst(ctx)
                        llm_analysis = analyst.analyze(dossier, 'moderate')

                        if llm_analysis and llm_analysis.get('recommendation'):
                            # Le LLM confirme ou decline la direction OMEGA, jamais ne l'inverse
                            from Flask.modules.tradebot.algo_decider import apply_omega_guard
                            rec = apply_omega_guard(
                                llm_analysis['recommendation'],
                                decision_framework.get('omega_direction'),
                            )
                            decision_dict = {
                                **rec,
                                'decision_path': 'llm',
                                'ghost_mode': True,
                                'decided_at': datetime.utcnow().isoformat(),
                                'model_used': llm_analysis.get('model_used'),
                                'confidence_status': 'llm_resolved',
                            }
                            decision_path = 'llm'

                            # Phase IV : si rebuttal a ete applique, compter 2 appels
                            rebuttal = llm_analysis.get('rebuttal')
                            if rebuttal and rebuttal.get('adjusted_recommendation'):
                                logger.info(
                                    "[TRADEBOT] LLM decision for %s: %s (conf=%.2f, "
                                    "rebuttal=applied)",
                                    asset_id,
                                    decision_dict.get('action', '?'),
                                    decision_dict.get('confidence', 0),
                                )

                        elif llm_analysis and llm_analysis.get('error') == 'llm_budget_exhausted':
                            from Flask.modules.tradebot.quota_governor import LLMBudget
                            llm_budget = LLMBudget(_get_redis())
                            logger.info(
                                "[TRADEBOT] LLM budget epuise (headroom=%.2f), "
                                "decision algo conservee",
                                llm_budget.headroom,
                            )
                    else:
                        logger.warning("[TRADEBOT] AppContext not available for LLM — decision stays algo")
                except Exception as llm_err:
                    logger.warning(
                        "[TRADEBOT] LLM call failed for %s: %s",
                        asset_id, llm_err
                    )

            # ── Etape 4 : Stocker la decision ───────────────────────────
            # Redis (dashboard temps reel)
            rc.setex(
                f'tradebot:decision:{asset_id}',
                3600,
                json.dumps(decision_dict, default=str, ensure_ascii=False)
            )

            # Cache de decision par empreinte (evite appels LLM redondants)
            put_cached_decision(
                rc, fp, decision_dict,
                layer=trigger_data.get('layer', 'medium'),
            )

            # Historique decisions (liste capped)
            history_entry = {
                'asset_id': asset_id,
                'action': decision_dict.get('action', 'UNKNOWN'),
                'confidence': decision_dict.get('confidence', 0),
                'confidence_status': decision_dict.get('confidence_status', 'resolved'),
                'watch_reason': decision_dict.get('watch_reason'),
                'decision_path': decision_path,
                'tension': trigger_data.get('tension', 0),
                'decided_at': decision_dict.get('decided_at'),
            }
            rc.lpush(
                'tradebot:decision_history',
                json.dumps(history_entry, default=str)
            )
            rc.ltrim('tradebot:decision_history', 0, 499)  # garder 500 decisions

            # ── S3.1 : Feedback Trade-Bot → Oracle ─────────────────────
            # Enregistrer le couple (decision, contexte Oracle) pour que P4
            # puisse comparer les predictions Oracle aux decisions de marche
            try:
                oracle_ctx = dossier.get('decision_framework', {}).get('oracle', {})
                if oracle_ctx.get('available'):
                    feedback_entry = {
                        'asset_id': asset_id,
                        'action': decision_dict.get('action', 'UNKNOWN'),
                        'confidence': decision_dict.get('confidence', 0),
                        'tension_at_decision': trigger_data.get('tension', 0),
                        'oracle_tension': oracle_ctx.get('tension_score'),
                        'oracle_confidence': oracle_ctx.get('confidence'),
                        'oracle_timestamp': oracle_ctx.get('timestamp'),
                        'decided_at': decision_dict.get('decided_at'),
                    }
                    rc.lpush(
                        'oracle:tradebot_decisions',
                        json.dumps(feedback_entry, default=str)
                    )
                    rc.ltrim('oracle:tradebot_decisions', 0, 199)
                    # TTL 60 jours sur la liste
                    rc.expire('oracle:tradebot_decisions', 60 * 86400)
            except Exception as _fb_err:
                logger.debug("[TRADEBOT] Oracle feedback error: %s", _fb_err)

            # PostgreSQL (historique permanent — TOUTES les decisions)
            # Transparence totale : chaque cycle est trace, y compris
            # WATCH et HOLD. Audit trail complet depuis le premier scan.
            record_recommendation.delay(
                asset_id,
                trigger_data,
                {
                    'recommendation': decision_dict,
                    'analysis': (llm_analysis or {}).get('analysis', ''),
                    'rebuttal': (llm_analysis or {}).get('rebuttal'),
                    'archiviste': dossier.get('archiviste', {}),
                    'risk_profile': 'moderate',
                    'model_used': decision_dict.get('model_used', 'algo'),
                    'ghost_mode': True,
                    'decision_path': decision_path,
                }
            )

            return {
                'asset_id': asset_id,
                'action': decision_dict.get('action'),
                'confidence': decision_dict.get('confidence'),
                'decision_path': decision_path,
                'tension': trigger_data.get('tension'),
            }

    except Exception as e:
        logger.error("[TRADEBOT] Pipeline error %s: %s", asset_id, e, exc_info=True)
        return {'asset_id': asset_id, 'error': str(e)}


@celery_app.task(name='geopol.tradebot.record_recommendation',
                 bind=True, max_retries=2, time_limit=300,
                 soft_time_limit=270)
def record_recommendation(self, asset_id, scan_data, analysis_result):
    """
    Enregistre une recommandation LLM dans PostgreSQL.
    Appele depuis la route /api/analyze ou depuis un trigger automatique futur.
    """
    try:
        app = _get_app()
        with app.app_context():
            db_manager = app.config.get('db_manager')
            if not db_manager:
                logger.warning("[TRADEBOT] db_manager indisponible, record skip")
                return {'recorded': False, 'reason': 'no db_manager'}

            recommendation = analysis_result.get('recommendation') or {}
            rec_json = json.dumps(recommendation, default=str, ensure_ascii=False)
            analysis_text = (analysis_result.get('analysis') or '')[:10000]

            # Phase IV : donnees rebuttal
            rebuttal_applied = recommendation.get('rebuttal_applied', False)
            conf_before = recommendation.get('confidence_before_rebuttal')
            conf_after = recommendation.get('confidence_after_rebuttal')

            # Evidence supporting/contradicting depuis le rebuttal
            rebuttal_data = analysis_result.get('rebuttal') or {}
            supporting = json.dumps(
                rebuttal_data.get('supporting', [])[:5],
                default=str, ensure_ascii=False
            ) if rebuttal_data else None
            contradicting = json.dumps(
                rebuttal_data.get('contradicting', [])[:5],
                default=str, ensure_ascii=False
            ) if rebuttal_data else None

            # Compter les sections Archiviste et chaines causales du dossier
            archiviste_ctx = analysis_result.get('archiviste') or {}
            archiviste_count = len(archiviste_ctx.get('source_documents', []))
            chains_raw = archiviste_ctx.get('causal_chains', [])
            chains_count = len(chains_raw)

            # Phase V : capturer prix baseline + chain_ids pour feedback loop
            from Flask.modules.tradebot.config import ENGINE_VERSION, resolve_asset_id
            asset_id = resolve_asset_id(asset_id)  # un sous-jacent = un identifiant
            rc = _get_redis()
            quote = _get_price_quote(asset_id, rc)
            # Un cours perime (A04) ne sert pas de reference : la decision reste sans prix plutot que mal evaluee
            baseline_price = quote['price'] if quote and not quote.get('stale') else None
            chain_ids = json.dumps(
                [c.get('chain_id') for c in chains_raw if c.get('chain_id')],
                ensure_ascii=False
            ) if chains_raw else None

            # created_at : DEFAULT NOW() de PostgreSQL. L'ancien utcnow() sans
            # fuseau etait lu dans le fuseau de la session (1 a 2 h d'ecart).
            rec_id = _insert_returning_id(db_manager, """
                INSERT INTO tradebot_recommendations
                    (asset_id, action, confidence, tension_score, delta,
                     analysis_text, recommendation_json, risk_profile,
                     model_used, decision_path, ghost_mode,
                     confidence_status, watch_reason, net_assessment,
                     archiviste_sections_count, causal_chains_found,
                     rebuttal_applied, confidence_before_rebuttal,
                     confidence_after_rebuttal,
                     supporting_evidence, contradicting_evidence,
                     price_at_recommendation, causal_chain_ids,
                     engine_version, price_age_s)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """, (
                asset_id,
                recommendation.get('action', 'UNKNOWN'),
                recommendation.get('confidence'),
                scan_data.get('tension'),
                scan_data.get('delta'),
                analysis_text,
                rec_json,
                analysis_result.get('risk_profile', 'moderate'),
                analysis_result.get('model_used'),
                analysis_result.get('decision_path', 'algo'),
                analysis_result.get('ghost_mode', True),
                recommendation.get('confidence_status', 'resolved'),
                recommendation.get('watch_reason'),
                recommendation.get('net_assessment'),
                archiviste_count,
                chains_count,
                rebuttal_applied,
                conf_before,
                conf_after,
                supporting,
                contradicting,
                baseline_price,
                chain_ids,
                ENGINE_VERSION,
                quote['age_s'] if quote else None,
            ))

            logger.info(
                "[TRADEBOT] Recommendation recorded: %s %s (confidence=%.2f)",
                recommendation.get('action', '?'), asset_id,
                recommendation.get('confidence', 0),
            )

            # Axe 3 : mise a jour des episodes decisionnels
            try:
                from Flask.modules.tradebot.episode_tracker import update_episode
                update_episode(
                    db_manager, asset_id,
                    recommendation.get('action', 'UNKNOWN'),
                    recommendation.get('confidence', 0),
                    scan_data.get('tension', 0),
                    watch_reason=recommendation.get('watch_reason'),
                )
            except Exception as ep_err:
                logger.debug("[TRADEBOT] Episode tracker skip: %s", ep_err)

            # Phase E : execution position virtuelle
            action = recommendation.get('action', 'UNKNOWN')
            if action in ('BUY', 'SELL'):
                try:
                    from Flask.modules.tradebot.portfolio_manager import PortfolioManager
                    from Flask.modules.tradebot.risk_manager import RiskManager
                    from Flask.modules.tradebot.config import get_tracked_assets

                    pm = PortfolioManager(db_manager)
                    rm = RiskManager(pm)

                    if not rm.check_circuit_breaker():
                        asset_cfg = get_tracked_assets().get(asset_id, {})
                        layer = asset_cfg.get('layer', 'medium')
                        can_open, reason = rm.can_open_position(asset_id, layer, action)
                        window = _market_window(asset_id, asset_cfg, quote)
                        if can_open and not window['open']:
                            # 27/10/2026 : marche ferme, l'ordre attend l'ouverture de la seance suivante
                            _defer_v1(db_manager, asset_id, action, rec_id, layer, quote, window,
                                      recommendation.get('confidence'))
                        elif can_open:
                            # Ouverture seulement sur un cours frais : un dernier
                            # cours de la veille sert a evaluer, pas a entrer.
                            price = baseline_price if quote and quote['source'] == 'live' else None
                            if price and price > 0:
                                qty, pos_val = rm.calculate_position_size(
                                    price, layer, confidence=recommendation.get('confidence'),
                                    asset_id=asset_id, action=action)
                                if qty > 0:
                                    if rec_id is None:
                                        rec_rows = db_manager.execute_query("""
                                            SELECT id FROM tradebot_recommendations
                                            WHERE asset_id = %s AND COALESCE(book, 'main') = 'main'
                                            ORDER BY created_at DESC LIMIT 1
                                        """, (asset_id,))
                                        rec_id = rec_rows[0]['id'] if rec_rows else None

                                    pm.open_position(
                                        asset_id, action, price, qty, layer, rec_id,
                                        engine_version=ENGINE_VERSION,
                                    )
                                    db_manager.execute_update("""
                                        INSERT INTO tradebot_audit_log
                                            (event_type, ticker, action, detail)
                                        VALUES ('position_opened', %s, %s, %s)
                                    """, (asset_id, action, json.dumps({
                                        'price': price, 'qty': qty,
                                        'value': pos_val, 'layer': layer,
                                    }, default=str)))
                                else:
                                    # Part investie ou caisse epuisee : refus de capacite (blocked_orders.py)
                                    from Flask.modules.tradebot import blocked_orders
                                    blocked_orders.mark('main', asset_id, action, 'size',
                                                        len(pm.get_open_positions()))
                        else:
                            logger.info(
                                "[TRADEBOT-E] Position blocked %s: %s",
                                asset_id, reason
                            )
                            # O3 (11/11/2026) : reexamen des qu'une place se libere (blocked_orders.py)
                            from Flask.modules.tradebot import blocked_orders
                            blocked_orders.mark('main', asset_id, action, reason, len(pm.get_open_positions()))
                except Exception as portfolio_err:
                    logger.debug("[TRADEBOT-E] Portfolio skip: %s", portfolio_err)

            return {'recorded': True, 'asset_id': asset_id}

    except Exception as e:
        logger.error("[TRADEBOT] Record error: %s", e, exc_info=True)
        raise self.retry(exc=e, countdown=60)


# ── Ordres decides marche ferme (27/10/2026, market_hours.py) ─────────────

def _market_window(asset_id, asset_cfg, quote, now=None):
    from Flask.modules.tradebot import market_hours
    tickers = (asset_cfg or {}).get('tickers') or []
    symbol = market_hours.yf_symbol(tickers[0]) if tickers else asset_id
    window = market_hours.decision_window(symbol, (asset_cfg or {}).get('class'), now or datetime.now(timezone.utc),
                                          (quote or {}).get('as_of'))
    window['symbol'] = symbol
    return window


def _audit_v1(db_manager, event, asset_id, action, detail):
    db_manager.execute_update("""
        INSERT INTO tradebot_audit_log (event_type, ticker, action, detail)
        VALUES (%s, %s, %s, %s)
    """, (event, asset_id, action, json.dumps(detail, default=str)))


def _defer_v1(db_manager, asset_id, action, rec_id, layer, quote, window, confidence):
    from Flask.modules.tradebot import pending_orders
    from Flask.modules.tradebot.config import ENGINE_VERSION
    if rec_id is None:
        rows = db_manager.execute_query("""
            SELECT id FROM tradebot_recommendations
            WHERE asset_id = %s AND COALESCE(book, 'main') = 'main'
            ORDER BY created_at DESC LIMIT 1
        """, (asset_id,))
        rec_id = rows[0]['id'] if rows else None
    deferred = pending_orders.defer(db_manager, 'main', ENGINE_VERSION, asset_id, window.get('symbol'), action, rec_id,
                                    layer, (quote or {}).get('price'), window, {'confidence': confidence})
    if deferred['status'] == 'pending':
        _audit_v1(db_manager, 'order_deferred', asset_id, action, dict(deferred, reason=window['reason']))
    return deferred


def open_v1(db_manager, pm, rm, asset_id, action, price, layer, confidence, rec_id, extra=None):
    """Ouverture v1 au prix donne (controle de risque, taille, journal) ; sert aussi aux ordres en attente."""
    from Flask.modules.tradebot.config import ENGINE_VERSION
    from Flask.modules.tradebot import blocked_orders
    positions = pm.get_open_positions()
    if any(p.get('asset_id') == asset_id for p in positions):
        return {'opened': False, 'reason': 'position déjà ouverte sur cet actif'}
    can_open, reason = rm.can_open_position(asset_id, layer, action)
    if not can_open:
        # O3 (11/11/2026) : un refus faute de place est reexamine des qu'une place se libere (blocked_orders.py)
        blocked_orders.mark('main', asset_id, action, reason, len(positions))
        return {'opened': False, 'reason': reason}
    qty, pos_val = rm.calculate_position_size(price, layer, confidence=confidence, asset_id=asset_id, action=action)
    if not qty or qty <= 0:
        blocked_orders.mark('main', asset_id, action, 'size', len(positions))
        return {'opened': False, 'reason': 'size'}
    if not pm.open_position(asset_id, action, price, qty, layer, rec_id, engine_version=ENGINE_VERSION):
        blocked_orders.mark('main', asset_id, action, 'cash', len(positions))
        return {'opened': False, 'reason': 'cash'}
    _audit_v1(db_manager, 'position_opened', asset_id, action,
              dict({'price': price, 'qty': qty, 'value': pos_val, 'layer': layer}, **(extra or {})))
    return {'opened': True, 'quantity': qty}


def execute_pending_v1(db_manager, pm, rm, now=None, fetch_open=None):
    """Ordres du moteur v1 decides marche ferme : execution au cours d'ouverture de la seance cible."""
    from Flask.modules.tradebot import pending_orders
    if fetch_open is None:
        from Flask.modules.archive.store import PgArchiveStore
        store = PgArchiveStore()

        def fetch_open(symbol, target):
            return pending_orders.session_open(symbol, target, store)

    def open_fn(order, price):
        p = order.get('params') or {}
        if isinstance(p, str):
            p = json.loads(p)
        return open_v1(db_manager, pm, rm, order['asset_id'], order['action'], price, order.get('layer') or 'medium',
                       p.get('confidence'), order.get('recommendation_id'),
                       extra={'execution': 'next_open', 'decided_at': order.get('decided_at'),
                              'reference_price': order.get('reference_price'),
                              'session': str(order.get('target_session'))})

    def audit_fn(event, order, detail):
        _audit_v1(db_manager, event, order['asset_id'], order['action'], detail)

    return pending_orders.execute_due(db_manager, 'main', 'v1', now or datetime.now(timezone.utc), open_fn, audit_fn,
                                      fetch_open)


# ── Phase V : validation des outcomes ──────────────────────────────────────

# Horizons par couche d'inertie (jours)
_OUTCOME_HORIZONS = {'fast': 3, 'medium': 7, 'slow': 14}
_EVAL_BATCH = 500
_EVAL_TIME_BUDGET_S = 420
# Au-dela de ce retard sur l'horizon, on lit la cloture historique du jour
# de l'horizon plutot que le prix courant
_EVAL_LATE_TOLERANCE_S = 86400


class _HorizonCloses:
    """Clotures journalieres yFinance, une requete par actif et par passage.

    Sert a evaluer a leur horizon les decisions dont l'evaluation a pris du
    retard (arriere accumule jusqu'au 2026-10-01).
    """

    def __init__(self, tracked):
        self.tracked = tracked
        self._series = {}

    def _ticker(self, asset_id):
        tickers = self.tracked.get(asset_id, {}).get('tickers') or [asset_id]
        return tickers[0]

    def _load(self, asset_id):
        try:
            import yfinance as yf
            df = yf.Ticker(self._ticker(asset_id)).history(period='6mo', interval='1d',
                                                           auto_adjust=False)
            closes = df['Close'].dropna() if df is not None and not df.empty else None
            if closes is None or closes.empty:
                return []
            return [(ts.date(), float(v)) for ts, v in closes.items()]
        except Exception as e:
            logger.debug("[TRADEBOT-V] Historique %s indisponible: %s", asset_id, e)
            return []

    def close_on(self, asset_id, when):
        """Derniere cloture connue au jour `when` (ou avant), sinon None."""
        if asset_id not in self._series:
            self._series[asset_id] = self._load(asset_id)
        day = when.date()
        best = None
        for d, close in self._series[asset_id]:
            if d <= day:
                best = close
            else:
                break
        return best


@celery_app.task(name='geopol.tradebot.validate_outcomes',
                 bind=True, max_retries=1, time_limit=600,
                 soft_time_limit=540)
def validate_tradebot_outcomes(self):
    """
    Phase V-1 : evalue les decisions Trade-Bot arrivees a leur horizon.

    Compare le prix de reference au prix courant et etiquette la decision
    (measurement.classify_outcome) : WIN/LOSS/NEUTRAL pour un pari BUY/SELL,
    STABLE/MISSED/NEUTRAL pour une abstention HOLD, NEUTRAL pour un WATCH.

    Toutes les decisions arrivees a horizon sont traitees, par lots, dans un
    budget de temps : l'ancien plafond de 200 par jour pour ~230 decisions
    creees laissait le retard grossir. La tache tourne toutes les 3 h pour que
    le prix lu reste proche de l'horizon.

    L'apprentissage causal ne se nourrit plus ici (un HOLD « stable » validait
    des chaines causales) : il passe par la cloture des trades
    (PortfolioManager.close_position).
    """
    try:
        app = _get_app()
        with app.app_context():
            db_manager = app.config.get('db_manager')
            if not db_manager:
                return {'evaluated': 0, 'reason': 'no db_manager'}

            rc = _get_redis()
            if not rc:
                return {'evaluated': 0, 'reason': 'no redis'}
            return evaluate_pending_outcomes(db_manager, rc)

    except Exception as e:
        logger.error("[TRADEBOT-V] Erreur validation: %s", e, exc_info=True)
        return {'evaluated': 0, 'error': str(e)}


def evaluate_pending_outcomes(db_manager, rc, now=None, history=None, time_budget_s=None):
    """Coeur de validate_tradebot_outcomes, sans contexte Flask (testable)."""
    from Flask.modules.tradebot.config import get_tracked_assets, resolve_asset_id
    from Flask.modules.tradebot.measurement import classify_outcome

    tracked = get_tracked_assets()
    min_horizon = min(_OUTCOME_HORIZONS.values())
    now = now or datetime.now(timezone.utc)
    budget = time_budget_s if time_budget_s is not None else _EVAL_TIME_BUDGET_S
    started = time.monotonic()
    prices = {}          # un prix par actif et par passage
    history = history or _HorizonCloses(tracked)
    counts = {}
    evaluated = skipped_no_price = 0
    last_id = 0

    while time.monotonic() - started < budget:
        rows = db_manager.execute_query("""
            SELECT id, asset_id, action, price_at_recommendation, created_at
            FROM tradebot_recommendations
            WHERE outcome IS NULL
              AND price_at_recommendation IS NOT NULL
              AND created_at <= %s - make_interval(days => %s)
              AND id > %s
            ORDER BY id ASC
            LIMIT %s
        """, (now, min_horizon, last_id, _EVAL_BATCH))
        if not rows:
            break
        last_id = rows[-1]['id']

        for row in rows:
            asset_id = resolve_asset_id(row.get('asset_id', ''))
            action = row.get('action', 'HOLD')
            baseline = row.get('price_at_recommendation')
            created_at = row.get('created_at')
            if not baseline or created_at is None:
                continue
            if created_at.tzinfo is None:
                created_at = created_at.replace(tzinfo=timezone.utc)

            layer_id = tracked.get(asset_id, {}).get('layer', 'medium')
            horizon_days = _OUTCOME_HORIZONS.get(layer_id, 7)
            if (now - created_at).total_seconds() < horizon_days * 86400:
                continue

            target = created_at + timedelta(days=horizon_days)
            if (now - target).total_seconds() > _EVAL_LATE_TOLERANCE_S:
                # Evaluation en retard : le prix d'aujourd'hui mesurerait
                # un autre horizon. On prend la cloture du jour de l'horizon.
                current_price = history.close_on(asset_id, target)
            else:
                if asset_id not in prices:
                    prices[asset_id] = _get_current_price(asset_id, rc)
                current_price = prices[asset_id]
            if current_price is None:
                skipped_no_price += 1
                continue

            pct_change = (current_price - baseline) / baseline * 100
            outcome = classify_outcome(action, pct_change)
            db_manager.execute_update("""
                UPDATE tradebot_recommendations
                SET outcome = %s,
                    price_at_evaluation = %s,
                    outcome_pct_change = %s,
                    outcome_evaluated_at = NOW()
                WHERE id = %s AND outcome IS NULL
            """, (outcome, current_price, round(pct_change, 4), row['id']))
            evaluated += 1
            key = f'{action}:{outcome}'
            counts[key] = counts.get(key, 0) + 1

        if len(rows) < _EVAL_BATCH:
            break

    if evaluated:
        refresh_metrics_summary(db_manager, rc)
        refresh_metrics_summary(db_manager, rc, 'v2')

    logger.info(
        "[TRADEBOT-V] Evaluation: %d decisions evaluees %s, %d sans prix, %.0fs",
        evaluated, counts, skipped_no_price, time.monotonic() - started,
    )
    return {
        'evaluated': evaluated,
        'by_action_outcome': counts,
        'skipped_no_price': skipped_no_price,
    }


# ── Mesure : synthese des metriques (tableau de bord + page publique) ──────

_METRICS_KEY = 'tradebot:metrics:summary'
_METRICS_TTL = 600


def _metrics_key(book):
    return _METRICS_KEY if book == 'main' else f'{_METRICS_KEY}:{book}'


def compute_metrics_summary(db_manager, rc, book='main'):
    """Lit trades, courbe de valeur et decisions d'un carnet, puis calcule la synthese."""
    from Flask.modules.tradebot.config import (
        ENGINE_VERSION, INITIAL_CAPITAL, LLM_TARGET_SHARE_PCT, TRADEBOT_ENGINE,
    )
    from Flask.modules.tradebot import measurement
    from Flask.modules.tradebot.engine_v2 import ENGINE_V2_VERSION
    from Flask.modules.tradebot.portfolio_manager import equity_history_key, starting_capital

    in_book = "COALESCE(book, 'main') = %s"
    trades = [dict(r) for r in (db_manager.execute_query(f"""
        SELECT asset_id, action, pnl, pnl_pct, exit_reason, is_open,
               opened_at, closed_at, engine_version
        FROM tradebot_trades WHERE {in_book}
    """, (book,)) or [])]

    points = []
    if rc:
        for raw in rc.lrange(equity_history_key(book), 0, -1) or []:
            try:
                points.append(json.loads(raw))
            except (TypeError, ValueError):
                continue

    stored_dd, capital = None, INITIAL_CAPITAL
    try:
        rows = db_manager.execute_query(
            f"SELECT max_drawdown_pct, initial_capital FROM tradebot_portfolio WHERE {in_book} ORDER BY id LIMIT 1",
            (book,))
        if rows:
            stored_dd = rows[0]['max_drawdown_pct']
            capital = starting_capital(rows[0])          # capital memorise par le carnet (TRADEBOT_CAPITAL)
    except Exception:
        pass

    cols = """action, outcome, outcome_pct_change, decision_path, model_used,
              price_at_recommendation, engine_version"""
    recent = [dict(r) for r in (db_manager.execute_query(f"""
        SELECT {cols} FROM tradebot_recommendations
        WHERE created_at >= NOW() - INTERVAL '14 days' AND {in_book}
    """, (book,)) or [])]
    evaluated = [dict(r) for r in (db_manager.execute_query(f"""
        SELECT {cols} FROM tradebot_recommendations
        WHERE outcome IS NOT NULL AND action IN ('BUY', 'SELL', 'HOLD') AND {in_book}
    """, (book,)) or [])]
    # Moteur en service sur ce carnet : v2 sur le carnet fantome ou apres la bascule
    engine = ENGINE_V2_VERSION if (book == 'v2' or TRADEBOT_ENGINE == 'v2') else ENGINE_VERSION
    current = [dict(r) for r in (db_manager.execute_query(f"""
        SELECT {cols} FROM tradebot_recommendations WHERE engine_version = %s AND {in_book}
    """, (engine, book)) or [])]

    summary = measurement.summarize(
        trades, points, evaluated, capital,
        stored_max_drawdown=stored_dd, llm_target_pct=LLM_TARGET_SHARE_PCT,
    )
    # Sur l'historique, seules les decisions evaluees sont lues : on n'en garde
    # que les paris et les abstentions (leur part LLM ne representerait rien)
    summary['decisions'] = {k: summary['decisions'][k]
                            for k in ('directional_calls', 'abstentions')}
    last_14d = measurement.decision_metrics(recent)
    summary['decisions_14d'] = last_14d
    summary['current_engine'] = {
        'version': engine,
        'decisions': measurement.decision_metrics(current),
        'trades': measurement.trade_metrics(
            [t for t in trades if t.get('engine_version') == engine]),
    }
    summary['book'] = book
    # L'alerte porte sur la periode recente : c'est elle qui reflete le moteur en service
    summary['llm_alert'] = measurement.llm_share_alert(
        last_14d['llm_share_pct'], LLM_TARGET_SHARE_PCT)
    summary['llm_target_pct'] = LLM_TARGET_SHARE_PCT
    summary['computed_at'] = datetime.now(timezone.utc).isoformat()
    return summary


def refresh_metrics_summary(db_manager, rc, book='main'):
    """Recalcule la synthese d'un carnet et la met en cache 10 min."""
    summary = compute_metrics_summary(db_manager, rc, book)
    if rc:
        try:
            rc.setex(_metrics_key(book), _METRICS_TTL, json.dumps(summary, default=str))
        except Exception as e:
            logger.debug("[TRADEBOT] metrics cache: %s", e)
    return summary


def get_metrics_summary(db_manager, rc, book='main'):
    """Synthese en cache, recalculee si absente."""
    if rc:
        try:
            raw = rc.get(_metrics_key(book))
            if raw:
                return json.loads(raw)
        except Exception:
            pass
    return refresh_metrics_summary(db_manager, rc, book)


# ── Phase E : mark-to-market periodique ──────────────────────────────────

@celery_app.task(name='geopol.tradebot.mark_to_market',
                 bind=True, max_retries=1, time_limit=120,
                 soft_time_limit=100)
def tradebot_mark_to_market(self):
    """
    Phase E : re-evalue toutes les positions ouvertes toutes les 30min.
    Stop-loss, horizon expiry, circuit breaker.
    """
    try:
        app = _get_app()
        with app.app_context():
            db_manager = app.config.get('db_manager')
            if not db_manager:
                return {'status': 'no_db_manager'}

            rc = _get_redis()
            if not rc:
                return {'status': 'no_redis'}

            from Flask.modules.tradebot.portfolio_manager import PortfolioManager
            from Flask.modules.tradebot.risk_manager import RiskManager

            pm = PortfolioManager(db_manager)
            rm = RiskManager(pm)

            # 1. Check circuit breaker (desactiver si >24h)
            if rm.check_circuit_breaker():
                return {'status': 'circuit_breaker_active'}

            # 2. Ordres du v1 decides marche ferme : execution au cours d'ouverture (apres la bascule, le v2 execute
            # les siens dans v2_manage_positions)
            from Flask.modules.tradebot.config import TRADEBOT_ENGINE
            orders = None
            if TRADEBOT_ENGINE != 'v2':
                try:
                    orders = execute_pending_v1(db_manager, pm, rm)
                except Exception as order_err:
                    logger.warning("[TRADEBOT-E] Ordres en attente : %s", order_err)
                    orders = {'error': str(order_err)}

            # 3. Mark-to-market toutes les positions
            result = pm.mark_to_market(rc)

            # 4. Stop-loss + horizon expiry sur positions ouvertes (regles v1).
            # Apres la bascule, les sorties du carnet principal suivent les regles
            # v2 (geopol.tradebot.v2_manage_positions) : on ne double pas.
            closed_count = 0 if TRADEBOT_ENGINE == 'v2' else close_v1_positions(db_manager, pm, rm, rc)

            # 5. Re-check circuit breaker apres clotures
            rm.check_circuit_breaker()

            # 6. Update Redis pour dashboard temps reel
            state = pm.get_state()
            rc.setex('tradebot:portfolio:state', 1800,
                     json.dumps(state, default=str))

            result['closed'] = closed_count
            result['orders'] = orders
            logger.info("[TRADEBOT-E] Mark-to-market: %s", result)
            return result

    except Exception as e:
        logger.error("[TRADEBOT-E] Mark-to-market error: %s", e, exc_info=True)
        return {'status': 'error', 'error': str(e)}


def close_v1_positions(db_manager, pm, rm, rc):
    """Sorties du moteur v1 (stop de perte, horizon) au cours de chaque position (position_price : jamais un cours
    d'une séance antérieure à l'ouverture, addendum 120). Rend le nombre de positions fermées."""
    closed = 0
    for trade in pm.get_open_positions():
        price = position_price(trade, rc)
        if not price:
            continue
        reason = 'stop_loss' if rm.check_stop_loss(trade, price) else (
            'horizon_expiry' if rm.check_horizon_expiry(trade) else None)
        if not reason:
            continue
        pm.close_position(trade['id'], price, reason)
        db_manager.execute_update("""
            INSERT INTO tradebot_audit_log
                (event_type, ticker, action, detail)
            VALUES ('position_closed', %s, %s, %s)
        """, (trade['asset_id'], trade['action'], json.dumps({'reason': reason, 'price': price}, default=str)))
        closed += 1
    return closed


# ── Audit PG : persistance immutable ──────────────────────────────────────

def _persist_scan_audit(result, triggers, watchlist_result):
    """Ligne compacte de chaque scan dans tradebot_audit_log, sans contexte Flask (worker Celery) ; file de reprise
    en cas d'echec (audit.py, A05)."""
    from Flask.modules.tradebot.audit import persist
    detail = {
        'global_stress': result.get('global_stress', 0),
        'assets_count': len(result.get('assets', {})),
        'triggers': triggers or [],
        'watchlist_adds': watchlist_result.get('executed_additions', 0),
        'watchlist_removes': watchlist_result.get('executed_removals', 0),
        'scanned_at': result.get('scanned_at', ''),
    }
    persist('scan', None, 'SCAN', detail)


def _finite(value):
    """NaN et infinis -> None (refuses par JSONB), recursivement."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {k: _finite(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_finite(v) for v in value]
    return value


def v2_candidates(rc, result, held, freed=()):
    """Actifs que le moteur v2 examine a ce scan : conviction lissee au-dela du seuil d'action, et un motif
    (nouveau, franchissement, acceleration, reexamen du au rythme de l'actif, place liberee apres un refus de capacite).
    held : actifs en position (geres par v2_manage_positions) ; freed : blocked_orders.due."""
    from datetime import datetime, timezone
    from Flask.modules.tradebot.config import tradable
    from Flask.modules.tradebot.rhythm import select_candidates
    from Flask.modules.tradebot.v2_inputs import load_last_reviews
    # Un rendement ou un indice de volatilité n'est jamais candidat : observé, jamais négocié (addendum 142)
    entries = {aid: a['v2'] for aid, a in (result.get('assets') or {}).items()
               if isinstance(a.get('v2'), dict) and tradable(aid)}
    freed = [a for a in freed if tradable(a)]
    return select_candidates(entries, load_last_reviews(rc), held, datetime.now(timezone.utc), freed=freed)


def _open_assets(book):
    """Actifs en position ouverte sur un carnet (pool PostgreSQL du Trade-Bot, delais bornes)."""
    import os
    from Flask.modules.tradebot import pg
    if not os.environ.get('DATABASE_URL'):
        return []
    with pg.cursor(dict_rows=False) as cur:
        cur.execute("SELECT DISTINCT asset_id FROM tradebot_trades WHERE is_open = TRUE "
                    "AND COALESCE(book, 'main') = %s", (book,))
        return [r[0] for r in cur.fetchall()]


def _persist_v2_observation(observation):
    """Une ligne par scan periodique dans tradebot_v2_observations (pool PostgreSQL du Trade-Bot, delais bornes)."""
    import os
    from Flask.modules.tradebot import pg
    if not os.environ.get('DATABASE_URL'):
        return
    with pg.cursor(dict_rows=False) as cur:
        cur.execute(
            """INSERT INTO tradebot_v2_observations (observed_at, readings, assets)
               VALUES (%s, %s, %s)""",
            (observation['observed_at'],
             json.dumps(_finite(observation['readings']), default=str, ensure_ascii=False),
             json.dumps(_finite(observation['assets']), default=str, ensure_ascii=False)))


@celery_app.task(name='geopol.tradebot.daily_snapshot',
                 bind=True, max_retries=1, time_limit=300,
                 soft_time_limit=240)
def tradebot_daily_snapshot(self):
    """
    Consolidation quotidienne : resume les scans + decisions du jour
    dans tradebot_audit_log (event_type='daily_snapshot').
    Appele 1x/jour par Beat a 23h55 UTC.
    """
    import os
    import psycopg2
    import psycopg2.extras
    db_url = os.environ.get('DATABASE_URL', '')
    if not db_url:
        return {'error': 'no DATABASE_URL'}

    try:
        from Flask.modules.tradebot import pg
        conn = pg.connect()                      # delai de connexion borne (A05)
        try:
            with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute('SET statement_timeout = %s', (pg.EXPORT_TIMEOUT_MS,))
                # Decisions du jour
                cur.execute("""
                    SELECT asset_id, action, confidence, tension_score, decision_path,
                           ghost_mode, created_at, COALESCE(book, 'main') AS book,
                           engine_version
                    FROM tradebot_recommendations
                    WHERE created_at >= CURRENT_DATE
                    ORDER BY created_at
                """)
                decisions = [dict(r) for r in cur.fetchall()]

                # Scans du jour (depuis audit_log)
                cur.execute("""
                    SELECT COUNT(*) as scan_count,
                           AVG((detail->>'global_stress')::float) as avg_stress,
                           MAX((detail->>'global_stress')::float) as max_stress,
                           MIN((detail->>'global_stress')::float) as min_stress
                    FROM tradebot_audit_log
                    WHERE event_type = 'scan' AND created_at >= CURRENT_DATE
                """)
                scan_stats = dict(cur.fetchone() or {})

                # Watchlist operations du jour
                cur.execute("""
                    SELECT COUNT(*) FILTER (WHERE action = 'ADD') as additions,
                           COUNT(*) FILTER (WHERE action = 'REMOVE') as removals
                    FROM tradebot_audit_log
                    WHERE event_type LIKE 'watchlist_%%' AND created_at >= CURRENT_DATE
                """)
                wl_stats = dict(cur.fetchone() or {})

                # Outcomes evalues du jour
                cur.execute("""
                    SELECT outcome, COUNT(*) as cnt
                    FROM tradebot_recommendations
                    WHERE outcome_evaluated_at >= CURRENT_DATE
                      AND outcome IS NOT NULL
                    GROUP BY outcome
                """)
                outcomes = {r['outcome']: r['cnt'] for r in cur.fetchall()}

            snapshot = {
                'date': datetime.utcnow().strftime('%Y-%m-%d'),
                'scans': scan_stats,
                'decisions_count': len(decisions),
                'decisions': decisions,
                'watchlist': wl_stats,
                'outcomes_evaluated': outcomes,
            }

            with conn.cursor() as cur:
                cur.execute(
                    """INSERT INTO tradebot_audit_log
                       (event_type, ticker, action, detail, created_at)
                       VALUES ('daily_snapshot', NULL, 'SNAPSHOT', %s, NOW())""",
                    (json.dumps(snapshot, default=str, ensure_ascii=False),)
                )
            conn.commit()
            logger.info("[TRADEBOT] Daily snapshot persiste: %d decisions, %s scans",
                        len(decisions), scan_stats.get('scan_count', 0))
            return snapshot
        finally:
            conn.close()
    except Exception as e:
        logger.error("[TRADEBOT] Daily snapshot error: %s", e, exc_info=True)
        return {'error': str(e)}


# ═══════════════════════════════════════════════════════════════════════════
# Tache 6 : Calibration confiance vs win rate (Chantier 5 Mermaid)
# ═══════════════════════════════════════════════════════════════════════════

@celery_app.task(bind=True, name='geopol.tradebot.calibrate_confidence',
                 queue='data', time_limit=600, soft_time_limit=540,
                 max_retries=0)
def calibrate_confidence(self):
    """Calcule le win rate par bracket de confiance.

    Seuls les paris (BUY/SELL) comptent : un HOLD « stable » n'est pas un gain
    et gonflait la confiance apparente des brackets eleves.

    Lit toutes les recommendations avec outcome evalue, les groupe en
    brackets de confiance (0-30, 30-50, 50-70, 70-85, 85-100), et
    stocke les stats dans Redis pour que le MetaAnalyst puisse ajuster
    ses seuils.
    """
    rc = _get_redis()
    if not rc:
        return {'error': 'Redis indisponible'}

    try:
        app = _get_app()
        with app.app_context():
            db_manager = app.config.get('db_manager')
            if not db_manager:
                return {'error': 'db_manager indisponible'}

            rows = db_manager.execute_query("""
                SELECT r.confidence, r.outcome, r.action,
                       r.outcome_pct_change, r.decision_path
                FROM tradebot_recommendations r
                WHERE r.outcome IS NOT NULL
                  AND r.confidence IS NOT NULL
                  AND r.action IN ('BUY', 'SELL')
                  AND COALESCE(r.book, 'main') = 'main'
            """)

            if not rows:
                result = {
                    'status': 'no_data',
                    'total_evaluated': 0,
                    'message': 'Aucun outcome evalue, calibration impossible',
                }
                rc.setex('tradebot:calibration:confidence',
                         86400, json.dumps(result))
                return result

            # Brackets de confiance
            brackets = {
                '0-30':  {'min': 0,  'max': 30,  'wins': 0, 'losses': 0, 'total': 0,
                          'avg_pnl': 0.0, 'by_path': {'algo': 0, 'llm': 0}},
                '30-50': {'min': 30, 'max': 50,  'wins': 0, 'losses': 0, 'total': 0,
                          'avg_pnl': 0.0, 'by_path': {'algo': 0, 'llm': 0}},
                '50-70': {'min': 50, 'max': 70,  'wins': 0, 'losses': 0, 'total': 0,
                          'avg_pnl': 0.0, 'by_path': {'algo': 0, 'llm': 0}},
                '70-85': {'min': 70, 'max': 85,  'wins': 0, 'losses': 0, 'total': 0,
                          'avg_pnl': 0.0, 'by_path': {'algo': 0, 'llm': 0}},
                '85-100':{'min': 85, 'max': 100, 'wins': 0, 'losses': 0, 'total': 0,
                          'avg_pnl': 0.0, 'by_path': {'algo': 0, 'llm': 0}},
            }

            pnl_accum = {k: [] for k in brackets}

            for row in rows:
                conf = float(row['confidence'])
                # Normaliser en pourcentage si stocke en decimal (0-1)
                if conf <= 1.0:
                    conf = conf * 100
                outcome = row['outcome']
                pnl = float(row['outcome_pct_change'] or 0)
                path = row.get('decision_path') or 'algo'

                for bname, b in brackets.items():
                    if b['min'] <= conf < b['max'] or (b['max'] == 100 and conf == 100):
                        b['total'] += 1
                        if outcome == 'WIN':
                            b['wins'] += 1
                        elif outcome == 'LOSS':
                            b['losses'] += 1
                        pnl_accum[bname].append(pnl)
                        if path in b['by_path']:
                            b['by_path'][path] += 1
                        break

            # Calculer win rates et PnL moyen
            for bname, b in brackets.items():
                if b['total'] > 0:
                    b['win_rate'] = round(b['wins'] / b['total'] * 100, 1)
                    pnls = pnl_accum[bname]
                    b['avg_pnl'] = round(sum(pnls) / len(pnls), 3) if pnls else 0.0
                else:
                    b['win_rate'] = None

            # Detecter la miscalibration : confiance haute + win rate bas
            miscalibrated = []
            for bname, b in brackets.items():
                if b['total'] >= 5 and b['win_rate'] is not None:
                    expected_wr = (b['min'] + b['max']) / 2
                    if b['win_rate'] < expected_wr * 0.6:
                        miscalibrated.append({
                            'bracket': bname,
                            'win_rate': b['win_rate'],
                            'expected': round(expected_wr, 1),
                            'n': b['total'],
                        })

            result = {
                'status': 'calibrated',
                'total_evaluated': len(rows),
                'brackets': brackets,
                'miscalibrated': miscalibrated,
                'calibrated_at': datetime.utcnow().isoformat(),
            }

            rc.setex('tradebot:calibration:confidence',
                     86400, json.dumps(result, default=str))

            if miscalibrated:
                logger.warning(
                    "[TRADEBOT] Miscalibration detectee: %s", miscalibrated)
            else:
                logger.info(
                    "[TRADEBOT] Calibration OK: %d outcomes, %d brackets actifs",
                    len(rows),
                    sum(1 for b in brackets.values() if b['total'] > 0))

            return result
    except Exception as e:
        logger.error("[TRADEBOT] Calibration error: %s", e, exc_info=True)
        return {'error': str(e)}
