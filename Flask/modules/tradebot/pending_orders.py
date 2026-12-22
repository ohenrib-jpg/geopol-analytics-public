"""
Trade-Bot — ordres décidés marché fermé, exécutés au cours d'ouverture de la séance suivante (market_hours.py pour la
règle). Les deux moteurs passent par ici de la même façon ; chacun exécute ses propres ordres (colonne engine) dans sa
tâche de gestion des positions.

Cycle d'un ordre (table tradebot_pending_orders) :
- pending : décidé marché fermé ; un ordre de même sens déjà en attente sur le même actif et le même carnet le garde
  (pas d'empilement), un ordre de sens opposé le remplace (replaced) ;
- filled : exécuté au cours d'ouverture de la séance cible, lu dans l'archive des cours, sinon dans la barre quotidienne
  yFinance ; taille et contrôles de risque sont refaits à ce moment, sur l'état du carnet à l'ouverture ;
- blocked : le contrôle de risque refuse l'ouverture à l'exécution (raison dite) ;
- expired : aucun cours d'ouverture lisible trois jours après la séance cible (raison dite, jamais un prix inventé).
"""

import json
import logging
from datetime import date, datetime, timedelta, timezone
from typing import Callable, Optional, Tuple

logger = logging.getLogger(__name__)

TABLE = 'tradebot_pending_orders'
EXPIRY_DAYS = 3
PRICE_SOURCE = 'prices:yfinance'


def ensure_table(db_manager):
    db_manager.execute_update("""
        CREATE TABLE IF NOT EXISTS tradebot_pending_orders (
            id                BIGSERIAL PRIMARY KEY,
            book              VARCHAR(8) NOT NULL,
            engine            VARCHAR(16) NOT NULL,
            asset_id          VARCHAR(32) NOT NULL,
            symbol            VARCHAR(32),
            action            VARCHAR(8) NOT NULL,
            recommendation_id BIGINT,
            layer             VARCHAR(16),
            decided_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            reference_price   REAL,
            market            VARCHAR(16),
            target_session    DATE NOT NULL,
            executes_after    TIMESTAMPTZ NOT NULL,
            params            JSONB,
            status            VARCHAR(16) NOT NULL DEFAULT 'pending',
            status_reason     TEXT,
            fill_price        REAL,
            fill_session      DATE,
            fill_source       VARCHAR(32),
            filled_at         TIMESTAMPTZ
        )
    """)
    db_manager.execute_update("""
        CREATE INDEX IF NOT EXISTS idx_pending_orders_open ON tradebot_pending_orders (book, status) WHERE status = 'pending'
    """)


def defer(db_manager, book: str, engine: str, asset_id: str, symbol: Optional[str], action: str,
          recommendation_id, layer: Optional[str], reference_price, window: dict, params: dict) -> dict:
    """Met un ordre en attente de la prochaine ouverture. Rend {'status': 'pending' | 'kept', 'order_id', ...}."""
    rows = db_manager.execute_query(
        "SELECT id, action FROM tradebot_pending_orders WHERE book = %s AND asset_id = %s AND status = 'pending'",
        (book, asset_id)) or []
    for row in rows:
        if row['action'] == action:
            return {'status': 'kept', 'order_id': row['id']}
    for row in rows:
        set_status(db_manager, row['id'], 'replaced', f'ordre de sens opposé ({action}) décidé ensuite')
    db_manager.execute_update("""
        INSERT INTO tradebot_pending_orders (book, engine, asset_id, symbol, action, recommendation_id, layer, reference_price, market,
                             target_session, executes_after, params)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
    """, (book, engine, asset_id, symbol, action, recommendation_id, layer, reference_price, window.get('market'),
          window['target_session'], window['next_open'], json.dumps(params, default=str)))
    return {'status': 'pending', 'replaced': [r['id'] for r in rows], 'target_session': window['target_session'],
            'market': window.get('market'), 'next_open': window.get('next_open')}


def set_status(db_manager, order_id, status: str, reason: Optional[str] = None, fill: Optional[dict] = None):
    fill = fill or {}
    db_manager.execute_update("""
        UPDATE tradebot_pending_orders SET status = %s, status_reason = %s, fill_price = %s, fill_session = %s, fill_source = %s,
               filled_at = CASE WHEN %s = 'filled' THEN NOW() ELSE filled_at END
        WHERE id = %s
    """, (status, reason, fill.get('price'), fill.get('session'), fill.get('source'), status, order_id))


def pending(db_manager, book: str, engine_prefix: str):
    rows = db_manager.execute_query(
        "SELECT * FROM tradebot_pending_orders WHERE book = %s AND status = 'pending' AND engine LIKE %s "
        "ORDER BY decided_at", (book, engine_prefix + '%')) or []
    return [dict(r) for r in rows]


def _as_date(value) -> Optional[date]:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def first_open(bars, target: date) -> Optional[Tuple[date, float]]:
    """(séance, ouverture) de la première barre quotidienne datée du jour cible ou après, ouverture positive."""
    for day, value in sorted(((_as_date(d), v) for d, v in bars if _as_date(d) is not None), key=lambda x: x[0]):
        if day >= target and value and value > 0:
            return day, float(value)
    return None


def open_from_archive(store, symbol: str, target: date) -> Optional[Tuple[date, float]]:
    since = datetime.combine(target, datetime.min.time(), tzinfo=timezone.utc)
    rows = store.rows(PRICE_SOURCE, symbol, since=since, limit=10)
    return first_open([(r['ts'], (r.get('value') or {}).get('open')) for r in rows], target)


def open_from_yfinance(symbol: str, target: date) -> Optional[Tuple[date, float]]:
    import yfinance as yf
    hist = yf.Ticker(symbol).history(period='10d', interval='1d', auto_adjust=False)
    if hist is None or hist.empty or 'Open' not in hist:
        return None
    return first_open([(ts.date(), float(v)) for ts, v in hist['Open'].items()], target)


def open_from_akshare(symbol: str, target: date, rc=None) -> Optional[Tuple[date, float]]:
    """Cours d'ouverture d'un indice chinois (000300.SS ou sh000300) dans le relevé AkShare des indices principaux
    (correctif du 28/11/2026 : le CSI300 n'a ni barre yFinance ni cours dans l'archive). Seulement si le relevé est de
    la séance cible : un relevé plus récent ne dit pas le cours d'ouverture de la première séance après la cible."""
    from Flask.modules.tradebot import market_hours, quotes
    s = str(symbol or '').strip().upper()
    if s.endswith(('.SS', '.SZ')):
        code = ('sh' if s.endswith('.SS') else 'sz') + s[:-3]
    elif market_hours.is_akshare_code(s):
        code = s.lower()
    else:
        return None
    if rc is None:
        from Flask.utils.redis_cache import redis_conn
        rc = redis_conn()
    raw = rc.get('flux:prices:ak:main_indices') if rc else None
    try:
        payload = json.loads(raw) if raw else None
    except (TypeError, ValueError):
        return None
    data = payload.get('data') if isinstance(payload, dict) else None
    entry = ((data or {}).get('indices') or {}).get(code) if isinstance(data, dict) else None
    if not isinstance(entry, dict) or not entry.get('success') or not entry.get('open'):
        return None
    read_utc = quotes.to_utc(entry.get('timestamp') or data.get('timestamp'))
    if read_utc is None:
        return None
    session = market_hours.last_session_date('shanghai', read_utc)
    return (session, float(entry['open'])) if session == target else None


def session_open(symbol: str, target: date, store=None) -> Optional[dict]:
    """Cours d'ouverture de la séance cible : archive des cours d'abord, barre quotidienne yFinance ensuite, relevé
    AkShare pour un indice chinois enfin."""
    for source, fetch in (('archive', lambda: open_from_archive(store, symbol, target) if store else None),
                          ('yfinance', lambda: open_from_yfinance(symbol, target)),
                          ('akshare', lambda: open_from_akshare(symbol, target))):
        try:
            found = fetch()
        except Exception as e:
            logger.warning('[ORDRES] Ouverture %s (%s) illisible : %s', symbol, source, e)
            found = None
        if found:
            return {'session': found[0].isoformat(), 'price': found[1], 'source': source}
    return None


def execute_due(db_manager, book: str, engine_prefix: str, now: datetime,
                open_fn: Callable[[dict, float], dict], audit_fn: Callable[[str, dict, dict], None],
                fetch_open: Callable[[str, date], Optional[dict]]) -> dict:
    """Exécute les ordres en attente dont la séance cible a commencé (executes_after passé).

    open_fn(ordre, prix) → {'opened': True, ...} ou {'opened': False, 'reason': ...} (taille et risque du moteur).
    audit_fn(événement, ordre, détail) journalise. fetch_open(symbole, séance) → {'session', 'price', 'source'} ou None :
    la première séance cotée à partir de la séance cible (un jour férié reporte l'exécution à la suivante)."""
    now = now if now.tzinfo else now.replace(tzinfo=timezone.utc)
    done = {'filled': [], 'blocked': [], 'expired': [], 'waiting': []}
    for order in pending(db_manager, book, engine_prefix):
        target = _as_date(order['target_session'])
        after = order['executes_after']
        if isinstance(after, str):
            after = datetime.fromisoformat(after)
        if after.tzinfo is None:
            after = after.replace(tzinfo=timezone.utc)
        if now < after:
            done['waiting'].append(order['asset_id'])
            continue
        fill = fetch_open(order.get('symbol') or order['asset_id'], target)
        if not fill:
            if now.date() > target + timedelta(days=EXPIRY_DAYS):
                reason = f"aucun cours d'ouverture lisible pour la séance du {target.isoformat()}"
                set_status(db_manager, order['id'], 'expired', reason)
                audit_fn('order_expired', order, {'reason': reason})
                done['expired'].append(order['asset_id'])
            else:
                done['waiting'].append(order['asset_id'])
            continue
        result = open_fn(order, fill['price'])
        if result.get('opened'):
            set_status(db_manager, order['id'], 'filled', None, fill)
            done['filled'].append(order['asset_id'])
        else:
            set_status(db_manager, order['id'], 'blocked', result.get('reason'), fill)
            audit_fn('order_blocked', order, {'reason': result.get('reason'), 'open_price': fill['price'],
                                              'session': fill['session']})
            done['blocked'].append(order['asset_id'])
    return done
