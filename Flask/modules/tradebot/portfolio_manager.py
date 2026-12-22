"""
Trade-Bot Phase E — Portfolio Manager
Gestion du portefeuille virtuel : positions, cash, mark-to-market.
GHOST_MODE = True : aucun ordre reel, simulation pure.
"""

import json
import logging
from datetime import datetime, timezone

from . import costs
from .config import COST_MODEL, INITIAL_CAPITAL, LEGACY_CAPITAL

logger = logging.getLogger(__name__)


# Carnets : 'main' = portefeuille publie ; 'v2' = portefeuille fantome du moteur v2
# pendant sa periode d'essai (decisions et trades fictifs, sans effet sur 'main').
BOOKS = ('main', 'v2')


def equity_history_key(book='main'):
    return ('tradebot:portfolio:equity_history' if book == 'main'
            else f'tradebot:portfolio:{book}:equity_history')


def mark_status_key(book='main'):
    """Etat du dernier marquage d'un carnet (positions au cours perime, exclusion de la courbe)."""
    return f'tradebot:portfolio:{book}:mark_status'


def starting_capital(state) -> float:
    """Capital de depart memorise dans une ligne tradebot_portfolio ; LEGACY_CAPITAL si la ligne n'en porte pas."""
    try:
        value = float((state or {}).get('initial_capital') or 0)
    except (TypeError, ValueError):
        value = 0.0
    return value if value > 0 else LEGACY_CAPITAL


class PortfolioManager:
    """Gestionnaire du portefeuille virtuel Trade-Bot (un carnet par instance)."""

    def __init__(self, db_manager, book='main'):
        if book not in BOOKS:
            raise ValueError(f'Carnet inconnu: {book}')
        self.db = db_manager
        self.book = book

    # ── Etat portefeuille (une ligne par carnet) ──────────────────────────

    def _state_row(self):
        return self.db.execute_query(
            "SELECT * FROM tradebot_portfolio WHERE COALESCE(book, 'main') = %s ORDER BY id LIMIT 1",
            (self.book,))

    def get_state(self):
        """Lit la ligne du carnet dans tradebot_portfolio. Cree si absente."""
        rows = self._state_row()
        if rows:
            return dict(rows[0])

        # Premiere utilisation : initialiser avec le capital du moment (TRADEBOT_CAPITAL), memorise par le carnet
        self.db.execute_update("""
            INSERT INTO tradebot_portfolio
                (cash, total_value, peak_value, drawdown_pct, circuit_breaker, book, initial_capital)
            VALUES (%s, %s, %s, 0.0, FALSE, %s, %s)
        """, (INITIAL_CAPITAL, INITIAL_CAPITAL, INITIAL_CAPITAL, self.book, INITIAL_CAPITAL))

        rows = self._state_row()
        return dict(rows[0]) if rows else {
            'cash': INITIAL_CAPITAL, 'total_value': INITIAL_CAPITAL,
            'peak_value': INITIAL_CAPITAL, 'drawdown_pct': 0.0,
            'circuit_breaker': False, 'initial_capital': INITIAL_CAPITAL,
        }

    def initial_capital(self, state=None):
        """Capital de depart du carnet : celui memorise a sa creation (LEGACY_CAPITAL pour une ligne non migree)."""
        return starting_capital(state if state is not None else self.get_state())

    def _update_portfolio_state(self, cash, total_value):
        """Met a jour le singleton portefeuille."""
        state = self.get_state()
        peak = max(state.get('peak_value') or starting_capital(state), total_value)
        drawdown = ((peak - total_value) / peak * 100) if peak > 0 else 0.0

        # max_drawdown_pct : le plus haut drawdown jamais atteint (la page
        # publique affichait le drawdown courant sous le libelle « max »)
        self.db.execute_update("""
            UPDATE tradebot_portfolio
            SET cash = %s, total_value = %s, peak_value = %s,
                drawdown_pct = %s,
                max_drawdown_pct = GREATEST(COALESCE(max_drawdown_pct, 0), %s),
                updated_at = NOW()
            WHERE id = (SELECT id FROM tradebot_portfolio
                        WHERE COALESCE(book, 'main') = %s ORDER BY id LIMIT 1)
        """, (cash, total_value, peak, drawdown, drawdown, self.book))

    # ── Positions ─────────────────────────────────────────────────────────

    def open_position(self, asset_id, action, price, quantity, layer, rec_id,
                      engine_version=None, stop_price=None, risk_per_unit=None,
                      horizon_days=None, horizon_base_days=None):
        """Ouvre une position virtuelle : la caisse paie la valeur immobilisee (garantie
        pour une vente a decouvert) et les couts d'entree (frais, glissement, voir costs.py).

        stop_price / risk_per_unit / horizon_days : renseignes par le moteur v2
        (stop suiveur, horizon prolongeable) ; le moteur v1 les laisse vides.
        horizon_base_days : horizon de base (v2.2, au rythme de l'actif), par defaut horizon_days.
        """
        if not price or price <= 0 or not quantity or quantity <= 0:
            logger.warning("[PORTFOLIO] Ouverture refusee pour %s : prix %s, quantite %s", asset_id, price, quantity)
            return None
        entry = costs.entry_costs(action, price, quantity, COST_MODEL)
        position_value = entry['notional']
        state = self.get_state()
        new_cash = state['cash'] - entry['cash_out']

        if new_cash < 0:
            logger.warning(
                "[PORTFOLIO] Cash insuffisant pour %s: need=%.2f have=%.2f",
                asset_id, entry['cash_out'], state['cash']
            )
            return None

        self.db.execute_update("""
            INSERT INTO tradebot_trades
                (asset_id, action, entry_price, quantity, position_value,
                 layer, recommendation_id, last_mark_price, last_mark_at,
                 engine_version, book, stop_price, risk_per_unit, horizon_days,
                 fees_paid, slippage_paid, margin_locked, cost_model, horizon_base_days)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, NOW(), %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (asset_id, action, price, quantity, position_value,
              layer, rec_id, price, engine_version, self.book,
              stop_price, risk_per_unit, horizon_days,
              entry['fees'], entry['slippage'], entry['locked'], COST_MODEL['version'],
              horizon_base_days if horizon_base_days is not None else horizon_days))

        # Les couts d'entree sont perdus des l'ouverture : la valeur totale baisse d'autant
        self._update_portfolio_state(new_cash, state['total_value'] - entry['fees'] - entry['slippage'])

        logger.info(
            "[PORTFOLIO] Position ouverte: %s %s @ %.4f x %.4f = %.2f (couts %.2f, cash=%.2f)",
            action, asset_id, price, quantity, position_value, entry['fees'] + entry['slippage'], new_cash
        )
        return {
            'asset_id': asset_id, 'action': action,
            'price': price, 'quantity': quantity,
            'value': position_value, 'cash_remaining': new_cash,
            'costs': entry['fees'] + entry['slippage'],
        }

    def close_position(self, trade_id, exit_price, reason):
        """Ferme une position : resultat brut, couts de sortie et d'emprunt, resultat net
        (colonne pnl), caisse creditee. Le rendement se calcule sur la valeur de la position."""
        rows = self.db.execute_query(
            "SELECT * FROM tradebot_trades WHERE id = %s AND is_open = TRUE",
            (trade_id,)
        )
        if not rows:
            return None

        trade = dict(rows[0])
        action = trade['action']
        if action not in ('BUY', 'SELL'):
            logger.warning("[PORTFOLIO] Cloture d'une position d'action inconnue (%s) : %s", action, trade_id)
        settled = costs.settle(trade, exit_price, COST_MODEL)
        pnl, pnl_pct = settled['pnl_net'], settled['pnl_pct']

        self.db.execute_update("""
            UPDATE tradebot_trades
            SET is_open = FALSE, exit_price = %s, exit_reason = %s,
                pnl = %s, pnl_pct = %s, closed_at = NOW(),
                last_mark_price = %s, last_mark_at = NOW(),
                pnl_gross = %s, fees_paid = %s, slippage_paid = %s, borrow_paid = %s,
                cost_model = %s
            WHERE id = %s
        """, (exit_price, reason, pnl, pnl_pct, exit_price,
              settled['pnl_gross'], settled['fees'], settled['slippage'], settled['borrow'],
              trade.get('cost_model') or COST_MODEL['version'], trade_id))
        # Le carnet fantome v2 n'alimente pas l'apprentissage : ses trades sont
        # une simulation de comparaison, pas des observations du systeme publie
        if self.book == 'main':
            self._learn_from_trade(trade, pnl)

        state = self.get_state()
        new_cash = state['cash'] + settled['cash_in']
        new_total = new_cash + self._sum_open_positions_value()
        self._update_portfolio_state(new_cash, new_total)

        logger.info(
            "[PORTFOLIO] Position fermee: %s %s pnl net=%.2f (brut %.2f, %.1f%%) reason=%s",
            action, trade['asset_id'], pnl, settled['pnl_gross'], pnl_pct, reason
        )
        return {
            'trade_id': trade_id, 'asset_id': trade['asset_id'],
            'pnl': pnl, 'pnl_pct': pnl_pct, 'reason': reason,
            'pnl_gross': settled['pnl_gross'],
            'costs': settled['fees'] + settled['slippage'] + settled['borrow'],
        }

    def _trade_chain_ids(self, trade):
        """Chaines causales citees par la decision qui a ouvert le trade.

        tradebot_trades n'a pas de colonne causal_chain_ids : l'ancien code lisait
        trade['causal_chain_ids'], toujours vide, et la boucle d'apprentissage
        ne s'executait jamais. On remonte a la decision via recommendation_id.
        """
        rec_id = trade.get('recommendation_id')
        if not rec_id:
            return []
        rows = self.db.execute_query(
            "SELECT causal_chain_ids FROM tradebot_recommendations WHERE id = %s",
            (rec_id,))
        if not rows:
            return []
        raw = rows[0]['causal_chain_ids'] if isinstance(rows[0], dict) else rows[0][0]
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except ValueError:
                return []
        return [str(c) for c in (raw or []) if c]

    def _learn_from_trade(self, trade, pnl):
        """Boucle d'apprentissage : un trade clos = une observation par chaine citee.

        Seuls les trades nourrissent l'apprentissage causal. L'evaluation des
        decisions le faisait aussi, HOLD compris : un prix stable « validait »
        des chaines causales, et une meme chaine etait comptee a chaque
        decision repetee.
        """
        try:
            chain_ids = self._trade_chain_ids(trade)
            if not chain_ids:
                return
            from .causal_learning import update_chain_reliability
            outcome = 'WIN' if pnl > 0 else 'LOSS' if pnl < 0 else 'NEUTRAL'
            opened_at = trade.get('opened_at')
            age_days = 0.0
            if opened_at:
                if isinstance(opened_at, str):
                    opened_at = datetime.fromisoformat(opened_at.replace('Z', '+00:00'))
                if opened_at.tzinfo is None:
                    opened_at = opened_at.replace(tzinfo=timezone.utc)
                age_days = (datetime.now(timezone.utc) - opened_at).total_seconds() / 86400.0
            for cid in chain_ids:
                update_chain_reliability(self.db, cid, outcome, recommendation_age_days=age_days)
            try:
                from Flask.archiviste_v4.core.database import ArchivisteDatabaseV4
                arch_db = ArchivisteDatabaseV4()
                for cid in chain_ids:
                    try:
                        arch_db.validate_causal_chain(cid, outcome == 'WIN')
                    except Exception:
                        pass
            except Exception:
                pass
            logger.info(
                "[PORTFOLIO] Apprentissage causal: %s %s → %s (%d chaines, %.1fj)",
                trade['asset_id'], trade.get('action'), outcome, len(chain_ids), age_days)
        except Exception as e:
            logger.warning("[PORTFOLIO] Causal reliability update failed: %s", e)

    def get_open_positions(self):
        """Liste des positions ouvertes du carnet."""
        rows = self.db.execute_query(
            "SELECT * FROM tradebot_trades WHERE is_open = TRUE "
            "AND COALESCE(book, 'main') = %s ORDER BY opened_at",
            (self.book,))
        return [dict(r) for r in rows] if rows else []

    def get_trade_history(self, limit=50):
        """Historique des trades du carnet (ouvertes et fermees)."""
        rows = self.db.execute_query(
            "SELECT * FROM tradebot_trades WHERE COALESCE(book, 'main') = %s "
            "ORDER BY opened_at DESC LIMIT %s",
            (self.book, limit)
        )
        return [dict(r) for r in rows] if rows else []

    def update_stop(self, trade_id, stop_price, horizon_days=None):
        """Stop suiveur / horizon prolonge (moteur v2)."""
        self.db.execute_update(
            "UPDATE tradebot_trades SET stop_price = %s, "
            "horizon_days = COALESCE(%s, horizon_days) WHERE id = %s AND is_open = TRUE",
            (stop_price, horizon_days, trade_id))

    # ── Mark-to-market ────────────────────────────────────────────────────

    def mark_to_market(self, rc):
        """Re-evalue toutes les positions ouvertes aux prix actuels.

        A04 (plan T2 du 15/10/2026) : une position sans cours frais garde son dernier marquage, signale perime
        (mark_stale). Au-dela de la moitie des positions perimees, la valeur du carnet n'est ni recalculee ni portee
        sur la courbe : une courbe plate faute de cours passerait pour de la stabilite. L'etat du marquage est publie
        (tradebot:portfolio:{carnet}:mark_status)."""
        from Flask.tasks.tradebot_tasks import _get_price_quote
        from . import quotes

        positions = self.get_open_positions()
        if not positions:
            state = self.get_state()
            try:
                rc.setex(mark_status_key(self.book), 6 * 3600, json.dumps(dict(
                    quotes.mark_summary(0, [], datetime.now(timezone.utc)), book=self.book, marked=0)))
            except Exception:
                pass
            return {'positions': 0, 'total_value': state['total_value']}

        marked, stale = 0, []
        for pos in positions:
            quote = _get_price_quote(pos['asset_id'], rc)
            if quote and not quote.get('stale'):
                self.db.execute_update("""
                    UPDATE tradebot_trades
                    SET last_mark_price = %s, last_mark_at = NOW(), mark_stale = FALSE
                    WHERE id = %s
                """, (quote['price'], pos['id']))
                marked += 1
            else:
                self.db.execute_update("UPDATE tradebot_trades SET mark_stale = TRUE WHERE id = %s", (pos['id'],))
                stale.append(pos['asset_id'])

        status = dict(quotes.mark_summary(len(positions), stale, datetime.now(timezone.utc)), book=self.book,
                      marked=marked)
        try:
            rc.setex(mark_status_key(self.book), 6 * 3600, json.dumps(status))
        except Exception:
            pass
        state = self.get_state()
        if status['excluded']:
            logger.warning("[PORTFOLIO] Mark-to-market %s : %d/%d positions sans cours frais (%s), valeur non "
                           "recalculee ni portee sur la courbe", self.book, len(stale), len(positions),
                           ', '.join(status['stale']))
            return {'positions': len(positions), 'marked': marked, 'stale': status['stale'], 'excluded': True,
                    'total_value': state['total_value'], 'cash': state['cash']}

        # Recalculer total_value
        open_value = self._sum_open_positions_value_live(rc)
        new_total = state['cash'] + open_value
        self._update_portfolio_state(state['cash'], new_total)

        # Snapshot pour equity curve (Redis list)
        try:
            snapshot = {
                'total_value': new_total,
                'cash': state['cash'],
                'positions_count': len(positions),
                'stale_positions': len(stale),
                'timestamp': datetime.now(timezone.utc).isoformat(),
            }
            key = equity_history_key(self.book)
            rc.lpush(key, json.dumps(snapshot, default=str))
            rc.ltrim(key, 0, 2879)  # 30j × 48/jour
        except Exception:
            pass

        logger.info(
            "[PORTFOLIO] Mark-to-market: %d/%d positions, total=%.2f",
            marked, len(positions), new_total
        )
        return {
            'positions': len(positions), 'marked': marked, 'stale': status['stale'], 'excluded': False,
            'total_value': new_total, 'cash': state['cash'],
        }

    # ── Circuit breaker ───────────────────────────────────────────────────

    def activate_circuit_breaker(self):
        """Active le circuit breaker et ferme toutes les positions."""
        self.db.execute_update("""
            UPDATE tradebot_portfolio
            SET circuit_breaker = TRUE, cb_activated_at = NOW()
            WHERE id = (SELECT id FROM tradebot_portfolio
                        WHERE COALESCE(book, 'main') = %s ORDER BY id LIMIT 1)
        """, (self.book,))
        logger.warning("[PORTFOLIO] Circuit breaker ACTIVE")

    def deactivate_circuit_breaker(self):
        """Desactive le circuit breaker."""
        self.db.execute_update("""
            UPDATE tradebot_portfolio
            SET circuit_breaker = FALSE, cb_activated_at = NULL
            WHERE id = (SELECT id FROM tradebot_portfolio
                        WHERE COALESCE(book, 'main') = %s ORDER BY id LIMIT 1)
        """, (self.book,))
        logger.info("[PORTFOLIO] Circuit breaker desactive")

    # ── Helpers internes ──────────────────────────────────────────────────

    def _sum_open_positions_value(self):
        """Somme des valeurs immobilisees des positions ouvertes (garantie pour une vente)."""
        rows = self.db.execute_query(
            "SELECT COALESCE(SUM(COALESCE(margin_locked, position_value)), 0) as total "
            "FROM tradebot_trades WHERE is_open = TRUE AND COALESCE(book, 'main') = %s",
            (self.book,))
        return float(rows[0]['total']) if rows else 0.0

    def _sum_open_positions_value_live(self, rc):
        """Somme des valeurs live : valeur immobilisee + PnL latent - emprunt couru."""
        positions = self.get_open_positions()
        total = 0.0
        for pos in positions:
            mark_price = pos.get('last_mark_price') or pos['entry_price']
            total += costs.live_value(pos, float(mark_price), COST_MODEL)
        return total
