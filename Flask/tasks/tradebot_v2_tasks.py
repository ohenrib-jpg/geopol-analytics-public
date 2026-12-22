"""
Taches Celery — moteur directionnel v2 du Trade-Bot (PR 2).

Pendant la periode fantome (TRADEBOT_ENGINE = 'v1'), le v2 decide sur les memes
actifs que le v1, au meme moment, mais sur le carnet 'v2' : ses decisions et ses
trades sont enregistres a part et n'affectent pas le portefeuille publie.
Apres la bascule (TRADEBOT_ENGINE = 'v2'), il decide sur le carnet 'main' et le
v1 n'est plus appele.

Les fonctions decide_and_record et manage_positions ne dependent ni de Celery
ni de Flask : les taches leur fournissent la base, Redis et le service LLM.
"""

import json
import logging
from datetime import datetime, timezone

from Flask.celery_app import celery_app

logger = logging.getLogger(__name__)

_NET_ASSESSMENT = {'A': 'decisive', 'B': 'contradictory', 'C': 'ambiguous'}
_SHADOW_LLM_KEY = 'tradebot:v2:llm_calls:{}'


def _audit(db_manager, book, event, asset_id, action, detail):
    event_type = event if book == 'main' else f'shadow_{event}'
    db_manager.execute_update("""
        INSERT INTO tradebot_audit_log (event_type, ticker, action, detail)
        VALUES (%s, %s, %s, %s)
    """, (event_type, asset_id, action, json.dumps(dict(detail, book=book), default=str)))


def _shadow_llm_allowed(rc, book):
    """Le carnet fantome a sa propre enveloppe d'appels distants par jour."""
    if book == 'main' or rc is None:
        return True
    from Flask.modules.tradebot.config import V2_SHADOW_LLM_DAILY
    key = _SHADOW_LLM_KEY.format(datetime.now(timezone.utc).strftime('%Y%m%d'))
    try:
        n = rc.incr(key)
        rc.expire(key, 2 * 86400)
        return n <= V2_SHADOW_LLM_DAILY
    except Exception:
        return False


def decide_and_record(db_manager, rc, asset_id, trigger_data, book,
                      llm_provider=None, dossier_builder=None, quota_consume=None, now=None):
    """Decision v2 pour un actif declenche, enregistrement et execution sur le carnet (now : heure de la decision,
    qui dit si le marche de l'actif est ouvert)."""
    from Flask.modules.tradebot import engine_v2, arbiter_v2
    from Flask.modules.tradebot.config import get_tracked_assets, resolve_asset_id, tradable
    from Flask.modules.tradebot.portfolio_manager import PortfolioManager
    from Flask.modules.tradebot.v2_inputs import load_evaluation, record_review
    from Flask.tasks.tradebot_tasks import _get_price_quote, _insert_returning_id

    asset_id = resolve_asset_id(asset_id)
    # Rendement ou indice de volatilité : observé, jamais négocié ; aucune décision (addendum 142)
    if not tradable(asset_id):
        return {'asset_id': asset_id, 'skipped': 'not_tradable'}
    evaluation = load_evaluation(rc, asset_id)
    if not evaluation:
        return {'asset_id': asset_id, 'skipped': 'no_evaluation'}
    conv, contributions = evaluation['conviction'], evaluation['contributions']

    pm = PortfolioManager(db_manager, book)
    positions = pm.get_open_positions()
    held = next((p for p in positions if p.get('asset_id') == asset_id), None)
    side = 0 if not held else (1 if held['action'] == 'BUY' else -1)

    # v2.2 : conviction lissee au rythme de l'actif, coherence de l'organisation (aucun pari si elle ne tient plus)
    decision = engine_v2.decide(conv, contributions, side, coherence=evaluation.get('coherence'))
    action, path, reason = decision['action'], decision['path'], decision['reason']
    confidence, model_used = decision['confidence'], 'algo'
    arbitration = None

    if path == 'needs_llm':
        # Un conflit identique deja arbitre (cache v2, 15/10/2026) : meme decision, sans appel ni quota
        from Flask.modules.tradebot import decision_cache
        fp = decision_cache.v2_fingerprint(asset_id, conv, engine_v2.ignorance(conv, contributions), side)
        arbitration = decision_cache.get_v2_arbitration(rc, fp)
        if arbitration:
            arbitration['cached'] = True
        else:
            remote_ok = _shadow_llm_allowed(rc, book) and (quota_consume() if quota_consume else True)
            llm = llm_provider() if llm_provider else None
            dossier = None
            if remote_ok and dossier_builder:
                try:
                    dossier = dossier_builder(asset_id, trigger_data)
                except Exception as e:
                    logger.warning("[TRADEBOT-V2] Dossier %s indisponible: %s", asset_id, e)
            label = get_tracked_assets().get(asset_id, {}).get('label', asset_id)
            arbitration = arbiter_v2.arbitrate(llm, asset_id, label, evaluation, dossier, remote_ok)
            decision_cache.put_v2_arbitration(rc, fp, arbitration, decision_cache.v2_ttl(conv))
        rec = arbitration['recommendation']
        if rec:
            action, confidence = rec['action'], rec['confidence']
            path = 'llm_cached' if arbitration.get('cached') else 'llm'
            model_used = arbitration['model_used']
            reason = f"llm:{rec['dominant_layer']}"
        else:
            action, reason = 'WATCH', 'conflict_unresolved'

    raw_quote = _get_price_quote(asset_id, rc)
    # A04 : un cours perime ne sert ni de reference a la decision, ni a ouvrir, ni a fermer
    quote = raw_quote if raw_quote and not raw_quote.get('stale') else None
    evidence = {
        'layers': conv['layers'], 'intensity': conv['intensity'],
        'stratum': decision['stratum'], 'reason': reason,
        'counter': decision.get('counter'),
        'contributions': contributions,
        'position_side': side,
        # v2.2 : OMEGA, lissage, rythme, organisation, ignorance, et pourquoi l'actif a ete examine
        'tables': conv.get('tables'), 'omega': conv.get('omega'), 'omega_status': conv.get('omega_status'),
        'degraded': conv.get('degraded'), 'raw_conviction': conv.get('raw'), 'half_life_h': conv.get('half_life_h'),
        'coherence': evaluation.get('coherence'), 'ignorance': engine_v2.ignorance(conv, contributions),
        'layer': evaluation.get('layer'), 'rhythm': evaluation.get('rhythm'),
        'candidate': trigger_data.get('v2_candidate'),
        'quote': None if not raw_quote else {k: raw_quote.get(k) for k in (
            'source', 'as_of', 'age_s', 'stale', 'missing_sessions')},
        'arbitration': None if not arbitration else {
            'provider': arbitration['provider'], 'rejections': arbitration['rejections'],
            'recommendation': arbitration['recommendation'], 'cached': bool(arbitration.get('cached')),
            'precedents': [p.get('title') for p in arbitration['precedents']],
        },
    }
    arbitrated = (arbitration or {}).get('recommendation') or {}
    rec_json = {'action': action, 'confidence': confidence, 'reason': reason,
                'engine': engine_v2.ENGINE_V2_VERSION, 'book': book,
                'rationale': arbitrated.get('rationale'),
                'counter_argument': arbitrated.get('counter_argument')}
    rec_id = _insert_returning_id(db_manager, """
        INSERT INTO tradebot_recommendations
            (asset_id, action, confidence, tension_score, delta, recommendation_json,
             risk_profile, model_used, decision_path, ghost_mode, confidence_status,
             watch_reason, net_assessment, price_at_recommendation, price_age_s,
             engine_version, book, conviction, v2_evidence)
        VALUES (%s, %s, %s, %s, %s, %s, 'moderate', %s, %s, TRUE, %s, %s, %s, %s, %s,
                %s, %s, %s, %s)
    """, (asset_id, action, confidence, trigger_data.get('tension'), trigger_data.get('delta'),
          json.dumps(rec_json, default=str, ensure_ascii=False), model_used, path,
          'llm_resolved' if path in ('llm', 'llm_cached') else 'resolved', reason,
          _NET_ASSESSMENT.get(decision['stratum']),
          quote['price'] if quote else None, quote['age_s'] if quote else None,
          engine_v2.ENGINE_V2_VERSION, book, conv['conviction'],
          json.dumps(evidence, default=str, ensure_ascii=False)))

    if rc is not None:
        record_review(rc, asset_id, action, conv['conviction'])

    executed = None
    if held and reason == 'signal_reversal' and quote:
        pm.close_position(held['id'], quote['price'], 'signal_reversal')
        _audit(db_manager, book, 'position_closed', asset_id, held['action'],
               {'reason': 'signal_reversal', 'price': quote['price'], 'conviction': conv['conviction']})
        executed = 'closed'
    elif not held and action in ('BUY', 'SELL'):
        from Flask.modules.tradebot import market_hours, pending_orders
        cfg = get_tracked_assets().get(asset_id, {})
        layer = evaluation.get('layer') or cfg.get('layer', 'medium')
        knowledge = engine_v2.knowledge_scale(conv, contributions)
        symbol = _symbol(cfg, asset_id)
        window = market_hours.decision_window(symbol, cfg.get('class'), now or datetime.now(timezone.utc),
                                              (raw_quote or {}).get('as_of'))
        if not window['open']:
            # 27/10/2026 : marché fermé, l'ordre attend l'ouverture de la séance suivante (market_hours.py)
            deferred = pending_orders.defer(
                db_manager, book, engine_v2.ENGINE_V2_VERSION, asset_id, symbol, action, rec_id, layer,
                (raw_quote or {}).get('price'), window,
                {'conviction': conv['conviction'], 'knowledge': knowledge, 'rhythm': evaluation.get('rhythm')})
            if deferred['status'] == 'pending':
                _audit(db_manager, book, 'order_deferred', asset_id, action,
                       dict(deferred, reason=window['reason'], conviction=conv['conviction']))
            executed = f"deferred:{deferred['status']}"
        elif quote and quote['source'] == 'live':
            opened = open_v2(db_manager, book, asset_id, action, quote['price'], rec_id, layer, conv['conviction'],
                             knowledge, evaluation.get('rhythm'), pm, positions,
                             {'session': window['reason']})
            executed = 'opened' if opened.get('opened') else f"blocked:{opened.get('reason')}"

    if book == 'main':
        try:
            from Flask.modules.tradebot.episode_tracker import update_episode
            update_episode(db_manager, asset_id, action, confidence, trigger_data.get('tension', 0),
                           watch_reason=reason)
        except Exception as e:
            logger.debug("[TRADEBOT-V2] episode: %s", e)

    logger.info("[TRADEBOT-V2] %s [%s] %s conv=%+.2f strate=%s voie=%s (%s) %s",
                asset_id, book, action, conv['conviction'], decision['stratum'], path, reason,
                executed or '')
    return {'asset_id': asset_id, 'book': book, 'action': action, 'path': path,
            'reason': reason, 'conviction': conv['conviction'], 'executed': executed,
            'recommendation_id': rec_id}


def _symbol(cfg, asset_id):
    from Flask.modules.tradebot.market_hours import yf_symbol
    tickers = (cfg or {}).get('tickers') or []
    return yf_symbol(tickers[0]) if tickers else asset_id


def open_v2(db_manager, book, asset_id, action, price, rec_id, layer, conviction, knowledge, rhythm, pm=None,
            positions=None, extra=None):
    """Ouverture v2 au prix donne : controle de risque, taille au rythme de l'actif, stop initial, journal.
    Sert a l'execution immediate comme a celle d'un ordre en attente (prix d'ouverture de la seance)."""
    from Flask.modules.tradebot import engine_v2
    from Flask.modules.tradebot.portfolio_manager import PortfolioManager
    from Flask.modules.tradebot.risk_v2 import RiskManagerV2
    pm = pm or PortfolioManager(db_manager, book)
    positions = pm.get_open_positions() if positions is None else positions
    if any(p.get('asset_id') == asset_id for p in positions):
        return {'opened': False, 'reason': 'position déjà ouverte sur cet actif'}
    rm = RiskManagerV2(pm)
    state = pm.get_state()
    ok, why = rm.can_open(asset_id, state, positions, action=action)
    size = rm.size(price, layer, conviction, state, positions, rhythm=rhythm, knowledge=knowledge,
                   asset_id=asset_id, action=action) if ok else {}
    if not size:
        reason = why if not ok else 'size'
        # O3 (11/11/2026) : un refus faute de place est reexamine des qu'une place se libere (blocked_orders.py)
        from Flask.modules.tradebot import blocked_orders
        blocked_orders.mark(book, asset_id, action, reason, len(positions))
        return {'opened': False, 'reason': reason}
    stop = rm.initial_stop(action, price, size['risk_per_unit'])
    pm.open_position(asset_id, action, price, size['quantity'], layer, rec_id,
                     engine_version=engine_v2.ENGINE_V2_VERSION, stop_price=stop,
                     risk_per_unit=size['risk_per_unit'], horizon_days=size['horizon_days'],
                     horizon_base_days=size['horizon_days'])
    _audit(db_manager, book, 'position_opened', asset_id, action,
           dict({'price': price, 'qty': size['quantity'], 'value': size['value'],
                 'layer': layer, 'stop': stop, 'conviction': conviction,
                 'stop_pct': size['stop_pct'], 'horizon_days': size['horizon_days'], 'paced': size['paced'],
                 'knowledge': size['knowledge']}, **(extra or {})))
    return {'opened': True, 'quantity': size['quantity']}


def execute_pending(db_manager, book, now=None, fetch_open=None):
    """Ordres du moteur v2 decides marche ferme : execution au cours d'ouverture de la seance cible."""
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
        return open_v2(db_manager, book, order['asset_id'], order['action'], price, order.get('recommendation_id'),
                       order.get('layer') or 'medium', p.get('conviction'), p.get('knowledge'), p.get('rhythm'),
                       extra={'execution': 'next_open', 'decided_at': order.get('decided_at'),
                              'reference_price': order.get('reference_price'),
                              'session': str(order.get('target_session'))})

    def audit_fn(event, order, detail):
        _audit(db_manager, book, event, order['asset_id'], order['action'], detail)

    return pending_orders.execute_due(db_manager, book, 'v2', now or datetime.now(timezone.utc), open_fn, audit_fn,
                                      fetch_open)


def manage_positions(db_manager, rc, book):
    """Sorties du carnet v2 : stop (initial ou suiveur), retournement, horizon ; puis execution des ordres en attente."""
    from Flask.modules.tradebot.portfolio_manager import PortfolioManager
    from Flask.modules.tradebot.risk_manager import RiskManager
    from Flask.modules.tradebot.risk_v2 import RiskManagerV2
    from Flask.modules.tradebot.v2_inputs import load_convictions
    from Flask.tasks.tradebot_tasks import position_price

    pm = PortfolioManager(db_manager, book)
    if RiskManager(pm).check_circuit_breaker():
        return {'book': book, 'status': 'circuit_breaker_active'}
    try:
        orders = execute_pending(db_manager, book)
    except Exception as e:                           # la gestion des positions ne depend pas des ordres en attente
        logger.warning("[TRADEBOT-V2] Ordres en attente %s : %s", book, e)
        orders = {'error': str(e)}
    rm = RiskManagerV2(pm)
    convictions = load_convictions(rc)
    closed, updated = [], 0
    for trade in pm.get_open_positions():
        price = position_price(trade, rc)                 # pas un cours d'avant l'ouverture (addendum 120)
        verdict = rm.review(trade, price, convictions.get(trade['asset_id']))
        if verdict.get('close'):
            pm.close_position(trade['id'], price, verdict['close'])
            _audit(db_manager, book, 'position_closed', trade['asset_id'], trade['action'],
                   {'reason': verdict['close'], 'price': price,
                    'conviction': convictions.get(trade['asset_id'])})
            closed.append((trade['asset_id'], verdict['close']))
        elif verdict:
            pm.update_stop(trade['id'], verdict.get('stop_price', trade.get('stop_price')),
                           verdict.get('horizon_days'))
            updated += 1
    result = pm.mark_to_market(rc) if rc else {}
    return {'book': book, 'closed': closed, 'updated': updated, 'orders': orders, **(result or {})}


# ── Taches Celery ─────────────────────────────────────────────────────────

def _app_services():
    from Flask.tasks.tradebot_tasks import _get_app, _get_redis
    app = _get_app()
    return app, _get_redis()


@celery_app.task(name='geopol.tradebot.v2_decide', bind=True, max_retries=0,
                 time_limit=300, soft_time_limit=270)
def v2_decide(self, asset_id, trigger_data, book):
    try:
        app, rc = _app_services()
        with app.app_context():
            db_manager = app.config.get('db_manager')
            if not db_manager or not rc:
                return {'error': 'db or redis unavailable'}
            ctx = app.config.get('APP_CONTEXT') or app.config.get('_app_context')

            def llm_provider():
                if ctx is None:
                    return None
                from Flask.modules.tradebot.meta_analyst import MetaAnalyst
                return MetaAnalyst(ctx)._get_llm_service()

            def dossier_builder(aid, tdata):
                from Flask.modules.tradebot.context_builder import ContextBuilder
                return ContextBuilder().build(aid, tdata, rc, db_manager)

            def quota_consume():
                try:
                    from Flask.modules.tradebot.quota_governor import QuotaGovernor
                    return QuotaGovernor(rc).try_consume_llm('tradebot_v2')
                except Exception:
                    return False

            return decide_and_record(db_manager, rc, asset_id, trigger_data, book,
                                     llm_provider=llm_provider, dossier_builder=dossier_builder,
                                     quota_consume=quota_consume)
    except Exception as e:
        logger.error("[TRADEBOT-V2] Decision %s: %s", asset_id, e, exc_info=True)
        return {'asset_id': asset_id, 'error': str(e)}


@celery_app.task(name='geopol.tradebot.v2_manage_positions', bind=True, max_retries=0,
                 time_limit=240, soft_time_limit=200)
def v2_manage_positions(self, book):
    try:
        app, rc = _app_services()
        with app.app_context():
            db_manager = app.config.get('db_manager')
            if not db_manager or not rc:
                return {'error': 'db or redis unavailable'}
            return manage_positions(db_manager, rc, book)
    except Exception as e:
        logger.error("[TRADEBOT-V2] Gestion des positions %s: %s", book, e, exc_info=True)
        return {'book': book, 'error': str(e)}


@celery_app.task(name='geopol.tradebot.compute_inertia', bind=True, max_retries=0,
                 time_limit=900, soft_time_limit=840)
def compute_inertia(self):
    """v2.2 A1 : inertie mesurée de chaque actif suivi, couplage aux niveaux de l'organisation (Mintzberg) et sens des flux
    du système, depuis l'archive des cours (`series_archive`). Publie tradebot:inertia:base et tradebot:organisation:flows.
    Beat : chaque jour à 1 h 40 UTC, après l'archive des cours de 0 h 50. Observation seule : aucune décision n'en dépend."""
    try:
        from Flask.modules.tradebot.inertia_runner import run_and_publish
        from Flask.tasks.tradebot_tasks import _get_redis

        logger.info('[INERTIE] démarrage')
        report = run_and_publish(rc=_get_redis())
        logger.info('[INERTIE] %d actif(s) : %s ; système %s (h*=%s) ; sens des flux %s sur %d semaines ; %.1f s',
                    report['assets'], report['sources'], report['system'].get('symbol'), report['system'].get('h_star'),
                    report['flow_regime'], report['flow_points'], report['seconds'])
        return report
    except Exception as e:
        logger.error('[INERTIE] compute_inertia : %s', e, exc_info=True)
        return {'ok': False, 'error': str(e)}


@celery_app.task(name='geopol.tradebot.market_wave', bind=True, max_retries=0,
                 time_limit=600, soft_time_limit=540)
def market_wave(self):
    """Vague de marché (S&P 500 et ACWI, moyenne de 200 séances, market_wave.py), publiée en observation
    (tradebot:market_wave et son historique). Beat : chaque jour à 2 h 35 UTC, après l'archive des cours de 0 h 50.
    Aucune bascule de profil n'en dépend (addendum 105)."""
    try:
        from Flask.modules.tradebot.market_wave import run_and_publish
        from Flask.tasks.tradebot_tasks import _get_redis

        point = run_and_publish(rc=_get_redis())
        if point.get('success'):
            logger.info('[VAGUE] %s au %s (confirmation %s séances) : %s', point['wave'], point['as_of'],
                        point['confirm'], {k: v['state'] for k, v in point['indices'].items()})
        else:
            logger.warning('[VAGUE] non mesurée : %s', point.get('reason'))
        return point
    except Exception as e:
        logger.error('[VAGUE] %s', e, exc_info=True)
        return {'success': False, 'reason': str(e)}


@celery_app.task(name='geopol.tradebot.omega_bulletin', bind=True, max_retries=0,
                 time_limit=1800, soft_time_limit=1740)
def omega_bulletin(self):
    """S2 : bulletin d'OMEGA. Chaque appreciation directionnelle archivee est notee a l'horizon de l'actif (protocole fixe
    le 14 octobre 2026, omega_bulletin.py) ; l'archive est rejouee avec et sans OMEGA dans la conviction (contrefactuel).
    Publie tradebot:omega:bulletin. Beat : chaque dimanche a 4 h 20 UTC (file lente : relit toute l'archive)."""
    try:
        from Flask.modules.tradebot.omega_bulletin_runner import run
        from Flask.tasks.tradebot_tasks import _get_redis

        report = run(rc=_get_redis())
        overall = report['overall']
        logger.info('[BULLETIN-OMEGA] %d appreciation(s) notee(s), %s de reussite (p=%s) ; couches : %s ; %.1f s',
                    overall['n'], overall['rate'], overall['p_value'],
                    {k: v['verdict'] for k, v in report['layers'].items()}, report['seconds'])
        return {'ok': True, 'overall': overall, 'layers': {k: v['verdict'] for k, v in report['layers'].items()},
                'seconds': report['seconds']}
    except Exception as e:
        logger.error('[BULLETIN-OMEGA] %s', e, exc_info=True)
        return {'ok': False, 'error': str(e)}
