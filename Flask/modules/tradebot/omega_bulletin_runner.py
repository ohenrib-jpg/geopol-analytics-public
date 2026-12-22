"""
Bulletin d'OMEGA : lecture de l'archive, notation et publication (omega_bulletin.py pour le protocole).

Une seule lecture de l'archive des observations (curseur côté serveur : elle grossit d'un scan toutes les 30 minutes) :
le rejeu (replay_v2) évalue chaque scan avec et sans OMEGA dans la conviction ; on garde, par actif et par jour, la première
appréciation OMEGA dotée d'un sens et le premier pari de chaque moteur. Les clôtures viennent de `series_archive`, l'horizon
de chaque actif de la base d'inertie publiée.

Publication : tradebot:omega:bulletin (tâche hebdomadaire `geopol.tradebot.omega_bulletin`, tableau de bord
super-administrateur). Commande, sans rien écrire :

    python -m Flask.modules.tradebot.omega_bulletin_runner
"""

import argparse
import json
import logging
import os
import sys
import time
from datetime import date, datetime, time as dtime, timedelta, timezone
from typing import Dict, Iterable, Optional

from . import omega_bulletin as B
from .inertia import closes_from_rows
from .replay_v2 import WITH_OMEGA, WITHOUT_OMEGA, parse_dt, replay
from .utils import safe_json

logger = logging.getLogger(__name__)

KEY = 'tradebot:omega:bulletin'
TTL = 9 * 86400
PRICE_SOURCE = 'prices:yfinance'
OBSERVATIONS_SQL = 'SELECT observed_at, readings, assets FROM tradebot_v2_observations ORDER BY observed_at, id'
ROW_LIMIT = 1000


def collect(rows: Iterable[dict], tracked: Dict[str, dict]) -> dict:
    """Une passe sur l'archive : appréciations OMEGA et paris des deux moteurs (premiers du jour), désaccords."""
    omega_calls, full_calls, bets = {}, {}, {WITH_OMEGA: {}, WITHOUT_OMEGA: {}}
    counts: Dict[str, int] = {}
    scans, first, last = set(), None, None
    for observed_at, asset_id, _a, out, om in replay(rows, tracked, {WITH_OMEGA: True, WITHOUT_OMEGA: False}):
        at = parse_dt(observed_at)
        if at is None:
            continue
        scans.add(observed_at)
        first, last = min(first or at, at), max(last or at, at)
        cfg = tracked.get(asset_id, {})
        day = (asset_id, at.date())
        ev_with, dec_with = out[WITH_OMEGA]
        dec_without = out[WITHOUT_OMEGA][1]
        for k, v in B.counterfactual([(asset_id, dec_with['action'], dec_without['action'])]).items():
            counts[k] = counts.get(k, 0) + v
        entry = om.get('entry')
        if (om.get('status') == 'ok' and isinstance(entry, (list, tuple)) and entry and entry[0] in ('up', 'down')
                and day not in omega_calls):
            omega_calls[day] = {'asset': asset_id, 'at': at, 'side': 1 if entry[0] == 'up' else -1,
                                'layer': entry[3] if len(entry) > 3 else None,
                                'kind': entry[4] if len(entry) > 4 else None,
                                'domain': B.domain_of(cfg), 'tables': ev_with['conviction'].get('tables')}
        # v2.3 (A1) : la direction complete d'OMEGA (orientation de marche comprise), qui n'entre plus dans le moteur,
        # reste notee a part
        full = om.get('entry_full')
        if (om.get('status') == 'ok' and isinstance(full, (list, tuple)) and full and full[0] in ('up', 'down')
                and day not in full_calls):
            full_calls[day] = {'asset': asset_id, 'at': at, 'side': 1 if full[0] == 'up' else -1,
                               'layer': full[3] if len(full) > 3 else None,
                               'kind': full[4] if len(full) > 4 else None, 'domain': B.domain_of(cfg)}
        for name, (_ev, dec) in out.items():
            if dec['action'] in ('BUY', 'SELL') and day not in bets[name]:
                bets[name][day] = {'asset': asset_id, 'at': at, 'side': 1 if dec['action'] == 'BUY' else -1,
                                   'domain': B.domain_of(cfg)}
    return {'omega_calls': list(omega_calls.values()), 'full_calls': list(full_calls.values()),
            'bets': {k: list(v.values()) for k, v in bets.items()},
            'counts': counts, 'scans': len(scans), 'first': first, 'last': last}


def load_closes(store, symbols: Dict[str, str], since: date) -> Dict[str, list]:
    out = {}
    start = datetime.combine(since, dtime(), tzinfo=timezone.utc)
    for asset_id, symbol in symbols.items():
        if not symbol:
            continue
        try:
            out[asset_id] = closes_from_rows(store.rows(PRICE_SOURCE, symbol, since=start, limit=ROW_LIMIT))
        except Exception as exc:
            logger.warning('[BULLETIN-OMEGA] %s : clôtures illisibles : %s', symbol, exc)
    return out


def compute(rows: Iterable[dict], tracked: Dict[str, dict], base_assets: Dict[str, dict], store,
            now: Optional[datetime] = None) -> dict:
    from .inertia_runner import asset_symbol
    data = collect(rows, tracked)
    assets = ({c['asset'] for c in data['omega_calls']} | {c['asset'] for c in data['full_calls']}
              | {c['asset'] for v in data['bets'].values() for c in v})
    symbols = {a: (base_assets.get(a) or {}).get('symbol') or asset_symbol(tracked.get(a, {})) for a in assets}
    horizons = {a: B.horizon_of(base_assets.get(a), tracked.get(a, {}).get('layer')) for a in assets}
    since = (data['first'].date() - timedelta(days=7)) if data['first'] else date.today()
    closes = load_closes(store, symbols, since)
    graded = B.grade(B.first_daily(data['omega_calls']), closes, horizons)
    result = B.bulletin(graded, now)
    # Direction complete (orientation de marche comprise), archivee depuis la v2.3 : notee sans entrer dans le moteur
    result['full_directions'] = B.stats(B.grade(B.first_daily(data['full_calls']), closes, horizons))
    result['observations'] = {'scans': data['scans'], 'from': B._iso(data['first']), 'to': B._iso(data['last'])}
    result['counterfactual'] = {
        'decisions': data['counts'],
        'bets_with_omega': B.stats(B.grade(B.first_daily(data['bets'][WITH_OMEGA]), closes, horizons)),
        'bets_without_omega': B.stats(B.grade(B.first_daily(data['bets'][WITHOUT_OMEGA]), closes, horizons)),
    }
    return result


def iter_observations(url: str, batch: int = 50):
    """Lignes de l'archive, en flux (curseur nommé côté serveur), en session de lecture seule."""
    import psycopg2
    import psycopg2.extras
    conn = psycopg2.connect(url)
    conn.set_session(readonly=True)
    try:
        with conn.cursor(name='omega_bulletin', cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.itersize = batch
            cur.execute(OBSERVATIONS_SQL)
            for row in cur:
                yield row
    finally:
        conn.close()


def _database_url() -> Optional[str]:
    url = os.environ.get('DATABASE_URL')
    if not url:
        try:
            from dotenv import load_dotenv
            load_dotenv()
            url = os.environ.get('DATABASE_URL')
        except ImportError:
            pass
    return url


def run(rc=None, publish: bool = True) -> dict:
    started = time.monotonic()
    url = _database_url()
    if not url:
        raise RuntimeError('DATABASE_URL introuvable')
    from Flask.modules.archive.store import PgArchiveStore
    from .config import get_tracked_assets
    from .inertia_runner import KEY_BASE
    if rc is None and publish:
        from Flask.utils.redis_cache import redis_conn
        rc = redis_conn()
    base = safe_json(rc.get(KEY_BASE)) if rc is not None else None
    result = compute(iter_observations(url), get_tracked_assets(), (base or {}).get('assets') or {}, PgArchiveStore())
    result['seconds'] = round(time.monotonic() - started, 1)
    if publish and rc is not None:
        rc.setex(KEY, TTL, json.dumps(result, ensure_ascii=False, default=str))
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(prog='python -m Flask.modules.tradebot.omega_bulletin_runner', description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--publish', action='store_true', help='publier aussi dans Redis (tableau de bord)')
    args = parser.parse_args(argv)
    rc = None
    if args.publish:
        from Flask.utils.redis_cache import redis_conn
        rc = redis_conn()
    else:
        try:
            from Flask.utils.redis_cache import redis_conn
            rc = redis_conn()               # lecture de la base d'inertie seulement
        except Exception:
            rc = None
    try:
        result = run(rc, publish=args.publish)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, ensure_ascii=False, default=str))
    return 0


if __name__ == '__main__':
    sys.exit(main())
