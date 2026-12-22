"""
Tâche Celery — livre « secteurs » du Trade-Bot, en mode fantôme (protocole
`Flask/modules/tradebot/protocols/sector_rotation_omega.md`, décisions de l'auteur du 02/12/2026).

Lancée par le scan périodique (toutes les 30 minutes), après le carnet v2. Elle relie `sector_live.run` aux lectures du
système et tient le livre à part : aucune entrée des moteurs v1 et v2 ne change, et leur comptabilité non plus.

- Appréciations : `v2_inputs.omega_directions_reading` (direction « intelligence »), publication fraîche seulement.
- Cours : `tradebot_tasks._get_price_quote` (cours frais) ; exécution au cours du moment si la place est ouverte et que
  le cours est de la séance en cours, sinon à l'ouverture suivante (`pending_orders.session_open` : archive, puis
  barre quotidienne yFinance). Couverture : ACWI, sous son propre symbole ; hors du registre, il est coté par la requête
  horaire groupée du cache (`batch_refresh_yfinance`). S'il y manque, sa dernière clôture archivée (au plus une séance
  manquante) sert à le réévaluer, jamais à l'exécuter au cours du moment. Chaque cours porte sa séance : une position
  n'est jamais réévaluée à un cours plus ancien que son exécution (l'archive n'écrit la clôture d'une séance que la nuit
  suivante, vers 00:50 UTC).
- Parts des paniers : σ robuste des 60 dernières séances archivées de chaque valeur (`inertia.robust_sigma`) ; coût de
  100 points de base pour une valeur d'une place américaine sous 1 $ (protocole, S1 et S5, corrections du 03/12/2026).
- Séances écoulées depuis la dernière rotation : jours ouvrés de la place américaine (`market_hours`, jours fériés non
  tabulés, comme le reste du Trade-Bot).
- État : table `tradebot_sector_book` (une ligne) ; journal : `tradebot_audit_log` (événements `shadow_sector_*`,
  livre « sectors ») ; courbe de valeur : `equity_history_key('sectors')`.
"""

import json
import logging
from datetime import date, datetime, timedelta, timezone

from Flask.celery_app import celery_app

logger = logging.getLogger(__name__)

BOOK = 'sectors'
LOCK_KEY = 'tradebot:sectors:lock'
LOCK_TTL = 600


def load_state(db_manager):
    rows = db_manager.execute_query("SELECT state FROM tradebot_sector_book WHERE id = 1") or []
    if not rows:
        return None
    state = rows[0]['state']
    return json.loads(state) if isinstance(state, str) else state


def save_state(db_manager, state):
    db_manager.execute_update("""
        INSERT INTO tradebot_sector_book (id, state, updated_at) VALUES (1, %s, NOW())
        ON CONFLICT (id) DO UPDATE SET state = EXCLUDED.state, updated_at = NOW()
    """, (json.dumps(state, default=str),))


def readers(rc, tracked, store, now):
    """Lectures de `sector_live.run` pour un scan (cours mémorisés le temps du scan)."""
    from Flask.modules.tradebot import market_hours, pending_orders, quotes
    from Flask.modules.tradebot import sector_book as SB
    from Flask.modules.tradebot.inertia import closes_from_rows, log_returns, robust_sigma
    from Flask.tasks.tradebot_tasks import _get_price_quote

    memo = {}

    def symbol(asset):
        if asset == SB.HEDGE:
            return SB.HEDGE
        return ((tracked.get(asset) or {}).get('tickers') or [asset])[0]

    def market(asset):
        cls = None if asset == SB.HEDGE else (tracked.get(asset) or {}).get('class')
        return market_hours.market_of(symbol(asset), cls)

    def raw(asset):
        if asset not in memo:
            try:
                memo[asset] = _get_price_quote(asset, rc, now)
            except Exception as e:
                logger.warning('[TRADEBOT-SECTEURS] Cours %s illisible : %s', asset, e)
                memo[asset] = None
        return memo[asset]

    def archived(asset):
        """Dernière clôture archivée (séance, cours), si elle a au plus une séance de retard ; sinon None."""
        try:
            rows = store.rows(pending_orders.PRICE_SOURCE, symbol(asset), since=now - timedelta(days=10))
        except Exception as e:
            logger.warning('[TRADEBOT-SECTEURS] Clôtures %s illisibles : %s', asset, e)
            return None
        closes = closes_from_rows(rows)
        if not closes:
            return None
        day, price = closes[-1]
        missing = quotes.missing_sessions(day, now.astimezone(timezone.utc).date())
        return (day, price) if missing is not None and missing <= quotes.MISSING_SESSIONS_MAX else None

    def quote(asset):
        q = raw(asset)
        if not q or q.get('stale') or not q.get('price'):
            if asset == SB.HEDGE:                          # couverture hors registre : réévaluée à sa clôture archivée
                found = archived(asset)
                return {'price': found[1], 'open': False, 'as_of': found[0].isoformat()} if found and found[1] else None
            return None
        m = market(asset)
        session = quotes.as_date(q.get('as_of'))
        # Au cours du moment seulement si le cours est de la séance en cours (addendum 120 : le cache peut encore
        # servir la clôture de la veille, tenue pour fraîche)
        live = bool(m) and market_hours.is_open(m, now) and session == market_hours.last_session_date(m, now)
        return {'price': float(q['price']), 'open': live, 'as_of': session.isoformat() if session else None}

    def next_session(asset):
        m = market(asset)
        if not m:
            return None
        after = market_hours.next_open(m, now)
        return {'after': after.isoformat(), 'session': market_hours.session_date(m, after).isoformat()}

    vols = {}

    def volatility(asset):
        """σ robuste des SB.VOL_SESSIONS dernières séances archivées, ou None (moins de clôtures, archive illisible)."""
        if asset not in vols:
            vols[asset] = None
            try:
                rows = store.rows(pending_orders.PRICE_SOURCE, symbol(asset),
                                  since=now - timedelta(days=SB.VOL_LOOKBACK_DAYS))
            except Exception as e:
                logger.warning('[TRADEBOT-SECTEURS] Clôtures %s illisibles : %s', asset, e)
                return None
            closes = closes_from_rows(rows)[-(SB.VOL_SESSIONS + 1):]
            if len(closes) == SB.VOL_SESSIONS + 1:
                vols[asset] = robust_sigma(log_returns([p for _, p in closes]))
        return vols[asset]

    def low_priced(asset, price):
        return market(asset) == 'us' and 0 < price < SB.LOW_PRICE

    def session_open(asset, session):
        found = pending_orders.session_open(symbol(asset), date.fromisoformat(session), store)
        return found['price'] if found else None

    def sessions_since(last):
        if not last:
            return None
        d0 = date.fromisoformat(last)
        today = market_hours.last_session_date('us', now)
        return sum(1 for k in range(1, (today - d0).days + 1) if (d0 + timedelta(days=k)).weekday() < 5)

    return {'quote': quote, 'next_session': next_session, 'session_open': session_open,
            'sessions_since': sessions_since, 'has_prices': lambda a: raw(a) is not None,
            'volatility': volatility, 'low_priced': low_priced}


def step(db_manager, rc, now=None, tracked=None, store=None):
    """Un pas du livre : lectures, `sector_live.run`, état, journal et courbe de valeur."""
    from Flask.modules.tradebot import sector_live, v2_inputs
    from Flask.modules.tradebot.config import COST_MODEL, INITIAL_CAPITAL, get_tracked_assets
    from Flask.modules.tradebot.portfolio_manager import equity_history_key
    from Flask.tasks.tradebot_v2_tasks import _audit

    now = now or datetime.now(timezone.utc)
    if not rc.set(LOCK_KEY, now.isoformat(), nx=True, ex=LOCK_TTL):
        return {'book': BOOK, 'skipped': 'un pas est déjà en cours'}
    try:
        if store is None:
            from Flask.modules.archive.store import PgArchiveStore
            store = PgArchiveStore()
        tracked = tracked if tracked is not None else get_tracked_assets()
        reading = v2_inputs.omega_directions_reading(rc)
        ok = reading is not None and v2_inputs.omega_status(reading, now) == 'ok'
        out = sector_live.run(load_state(db_manager), now, entries=(reading or {}).get('assets'), omega_ok=ok,
                              tracked=tracked, costs=COST_MODEL, capital=INITIAL_CAPITAL,
                              **readers(rc, tracked, store, now))
        state = out['state']
        save_state(db_manager, state)
        for ev in out['events']:
            _audit(db_manager, BOOK, ev['event'], ev['asset'], None, ev['detail'])
        try:
            key = equity_history_key(BOOK)
            rc.lpush(key, json.dumps({'total_value': state['equity'], 'positions_count': len(state['positions']),
                                      'pending': len(state['pending']), 'gross': state['gross'],
                                      'fees': state['fees'], 'borrow': state['borrow'],
                                      'timestamp': now.isoformat()}, default=str))
            rc.ltrim(key, 0, 2879)
        except Exception as e:
            logger.warning('[TRADEBOT-SECTEURS] Courbe de valeur : %s', e)
        return {'book': BOOK, 'omega_ok': ok, 'events': [e['event'] for e in out['events']],
                'equity': round(state['equity'], 2), 'positions': len(state['positions']),
                'pending': len(state['pending'])}
    finally:
        rc.delete(LOCK_KEY)


@celery_app.task(name='geopol.tradebot.sector_step', bind=True, max_retries=0, time_limit=300, soft_time_limit=270)
def sector_step(self):
    try:
        from Flask.tasks.tradebot_v2_tasks import _app_services
        app, rc = _app_services()
        with app.app_context():
            db_manager = app.config.get('db_manager')
            if not db_manager or not rc:
                return {'error': 'db or redis unavailable'}
            return step(db_manager, rc)
    except Exception as e:
        logger.error('[TRADEBOT-SECTEURS] Pas du livre : %s', e, exc_info=True)
        return {'book': BOOK, 'error': str(e)}
