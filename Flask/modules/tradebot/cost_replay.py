"""
Rejeu des trades clos avant le modèle de coûts (audit du 14 octobre 2026, D-1).

Les trades clos avant le modèle c1 portent un résultat brut. Le rejeu recalcule, pour chacun, les frais et le glissement
des deux jambes et l'emprunt des ventes à découvert (sur la durée réelle de détention). Il range le résultat brut dans
pnl_gross et le résultat net dans pnl, puis retire de la caisse et de la valeur de chaque carnet le total des coûts.

Par défaut, il ne fait que compter (simulation). Avec --apply, il écrit. L'opération est idempotente : un trade rejoué
porte cost_model = 'c1-rejeu' et n'est plus repris. La courbe de valeur déjà archivée (Redis) reste brute avant la date
du rejeu : l'écart est imprimé dans le rapport, pour être documenté.

    python -m Flask.modules.tradebot.cost_replay            # simulation
    python -m Flask.modules.tradebot.cost_replay --apply    # écriture
"""

import argparse
import json
import os
import sys
from typing import Dict

from . import costs
from .config import COST_MODEL

REPLAY_TAG = 'c1-rejeu'


def replay(db, model: dict = None, apply: bool = False) -> Dict[str, dict]:
    """{carnet: {trades, gross, fees, slippage, borrow, net}} ; écrit si apply."""
    model = model or COST_MODEL
    rows = db.execute_query(
        "SELECT * FROM tradebot_trades WHERE is_open = FALSE AND cost_model IS NULL "
        "AND exit_price IS NOT NULL ORDER BY closed_at") or []
    report: Dict[str, dict] = {}
    for row in rows:
        trade = dict(row)
        if trade.get('action') not in ('BUY', 'SELL'):
            continue
        settled = costs.settle(trade, float(trade['exit_price']), model, closed_at=trade.get('closed_at'))
        book = trade.get('book') or 'main'
        agg = report.setdefault(book, {'trades': 0, 'gross': 0.0, 'fees': 0.0, 'slippage': 0.0, 'borrow': 0.0, 'net': 0.0})
        agg['trades'] += 1
        for key, value in (('gross', settled['pnl_gross']), ('fees', settled['fees']), ('slippage', settled['slippage']),
                           ('borrow', settled['borrow']), ('net', settled['pnl_net'])):
            agg[key] += value
        if apply:
            db.execute_update(
                "UPDATE tradebot_trades SET pnl = %s, pnl_pct = %s, pnl_gross = %s, fees_paid = %s, slippage_paid = %s, "
                "borrow_paid = %s, cost_model = %s WHERE id = %s AND cost_model IS NULL",
                (settled['pnl_net'], settled['pnl_pct'], settled['pnl_gross'], settled['fees'], settled['slippage'],
                 settled['borrow'], REPLAY_TAG, trade['id']))
    if apply:
        from .portfolio_manager import BOOKS, PortfolioManager
        for book, agg in report.items():
            if book not in BOOKS:
                continue
            pm = PortfolioManager(db, book=book)
            state = pm.get_state()
            total_costs = agg['fees'] + agg['slippage'] + agg['borrow']
            pm._update_portfolio_state(float(state['cash']) - total_costs, float(state['total_value']) - total_costs)
    for agg in report.values():
        for key in ('gross', 'fees', 'slippage', 'borrow', 'net'):
            agg[key] = round(agg[key], 2)
    return report


class _PgDB:
    """execute_query / execute_update sur une connexion psycopg2 (lignes en dictionnaires)."""

    def __init__(self, url):
        import psycopg2
        import psycopg2.extras
        self.conn = psycopg2.connect(url)
        self.extras = psycopg2.extras

    def execute_query(self, sql, params=()):
        with self.conn.cursor(cursor_factory=self.extras.RealDictCursor) as cur:
            cur.execute(sql, params)
            return cur.fetchall()

    def execute_update(self, sql, params=()):
        with self.conn.cursor() as cur:
            cur.execute(sql, params)
        self.conn.commit()


def main(argv=None):
    parser = argparse.ArgumentParser(prog='python -m Flask.modules.tradebot.cost_replay', description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--apply', action='store_true', help='écrire (par défaut : simulation)')
    args = parser.parse_args(argv)
    url = os.environ.get('DATABASE_URL')
    if not url:
        try:
            from dotenv import load_dotenv
            load_dotenv()
            url = os.environ.get('DATABASE_URL')
        except ImportError:
            pass
    if not url:
        print('DATABASE_URL introuvable (environnement ou fichier .env du dossier courant)', file=sys.stderr)
        return 2
    report = replay(_PgDB(url), apply=args.apply)
    print(('ÉCRIT' if args.apply else 'SIMULATION') + ' — modèle : ' + costs.describe(COST_MODEL))
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
