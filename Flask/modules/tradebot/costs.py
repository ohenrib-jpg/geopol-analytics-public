"""
Trade-Bot — modèle de coûts des positions fictives (audit du 14 octobre 2026, D-1 ; arbitrage : sans effet de levier).

Jusqu'ici le résultat d'un trade était brut : ni frais, ni glissement de prix, ni coût d'emprunt des ventes à découvert.
Le signe était juste (une vente à découvert immobilisait sa valeur entière en garantie), mais le ratio gains/pertes, la
courbe de valeur et le drawdown flattaient le moteur.

Modèle c1 (paramètres dans config.COST_MODEL, réglables par variables d'environnement) :
- frais : fees_bps de la valeur échangée, à l'ouverture et à la clôture ;
- glissement : slippage_bps de la valeur échangée, à chaque jambe (on achète un peu plus cher, on vend un peu moins
  cher que le cours observé) ;
- emprunt des titres vendus à découvert : borrow_bps_day de la valeur d'entrée par jour calendaire de détention ;
- garantie d'une vente à découvert : short_collateral × valeur (1,0 : la valeur entière, aucun effet de levier).

Comptabilité : à l'ouverture, la caisse paie la valeur immobilisée (garantie pour une vente) plus les coûts d'entrée ; à
la clôture, elle reçoit la valeur immobilisée plus le résultat brut, moins les coûts de sortie et l'emprunt. Le résultat
net d'un trade vaut donc résultat brut − frais − glissement − emprunt, et le rendement se calcule sur la valeur de la
position, à l'achat comme à la vente, pour que les deux restent comparables.

Module pur : ni base ni Redis.
"""

from datetime import datetime, timezone
from typing import Optional

BPS = 10_000.0


def side(action: str) -> int:
    return 1 if action == 'BUY' else -1 if action == 'SELL' else 0


def _f(x, default=0.0) -> float:
    try:
        return float(x) if x is not None else default
    except (TypeError, ValueError):
        return default


def entry_costs(action: str, price: float, quantity: float, model: dict) -> dict:
    """Coûts et caisse à l'ouverture : {notional, fees, slippage, locked, cash_out}."""
    notional = price * quantity
    fees = notional * model['fees_bps'] / BPS
    slippage = notional * model['slippage_bps'] / BPS
    locked = notional * (model['short_collateral'] if action == 'SELL' else 1.0)
    return {'notional': notional, 'fees': fees, 'slippage': slippage, 'locked': locked,
            'cash_out': locked + fees + slippage}


def exit_costs(exit_price: float, quantity: float, model: dict) -> dict:
    notional = exit_price * quantity
    return {'fees': notional * model['fees_bps'] / BPS, 'slippage': notional * model['slippage_bps'] / BPS}


def held_days(opened_at, closed_at: Optional[datetime] = None) -> float:
    """Jours calendaires de détention (fraction comprise)."""
    if opened_at is None:
        return 0.0
    if isinstance(opened_at, str):
        opened_at = datetime.fromisoformat(opened_at.replace('Z', '+00:00'))
    if opened_at.tzinfo is None:
        opened_at = opened_at.replace(tzinfo=timezone.utc)
    closed_at = closed_at or datetime.now(timezone.utc)
    if closed_at.tzinfo is None:
        closed_at = closed_at.replace(tzinfo=timezone.utc)
    return max(0.0, (closed_at - opened_at).total_seconds() / 86400.0)


def borrow_cost(action: str, entry_notional: float, days: float, model: dict) -> float:
    return entry_notional * model['borrow_bps_day'] / BPS * days if action == 'SELL' else 0.0


def gross_pnl(action: str, entry_price: float, exit_price: float, quantity: float) -> float:
    return side(action) * (exit_price - entry_price) * quantity


def locked_value(trade: dict, model: dict) -> float:
    """Valeur immobilisée par une position : enregistrée à l'ouverture, sinon déduite (positions antérieures au modèle,
    ouvertes avec la valeur entière en garantie)."""
    locked = trade.get('margin_locked')
    return _f(locked) if locked is not None else _f(trade.get('position_value'))


def settle(trade: dict, exit_price: float, model: dict, closed_at: Optional[datetime] = None) -> dict:
    """Règlement d'une clôture : résultat brut et net, coûts détaillés, caisse reçue, rendement sur la valeur.

    Une position ouverte avant le modèle (cost_model vide) n'a payé aucun coût d'entrée : ils sont réglés ici, pour que
    le résultat net de chaque trade compte tous ses coûts."""
    action, qty, entry = trade['action'], _f(trade['quantity']), _f(trade['entry_price'])
    notional = _f(trade.get('position_value')) or entry * qty
    gross = gross_pnl(action, entry, exit_price, qty)
    out_costs = exit_costs(exit_price, qty, model)
    if trade.get('cost_model'):
        entry_fees, entry_slip, entry_due = _f(trade.get('fees_paid')), _f(trade.get('slippage_paid')), 0.0
    else:
        e = entry_costs(action, entry, qty, model)
        entry_fees, entry_slip = e['fees'], e['slippage']
        entry_due = entry_fees + entry_slip
    borrow = borrow_cost(action, notional, held_days(trade.get('opened_at'), closed_at), model)
    fees = entry_fees + out_costs['fees']
    slippage = entry_slip + out_costs['slippage']
    net = gross - fees - slippage - borrow
    cash_in = locked_value(trade, model) + gross - out_costs['fees'] - out_costs['slippage'] - borrow - entry_due
    return {'pnl_gross': gross, 'fees': fees, 'slippage': slippage, 'borrow': borrow, 'pnl_net': net,
            'cash_in': cash_in, 'pnl_pct': (net / notional * 100.0) if notional else 0.0}


def live_value(trade: dict, mark_price: float, model: dict, now: Optional[datetime] = None) -> float:
    """Valeur d'une position ouverte : valeur immobilisée + résultat latent − emprunt couru (au cours observé, sans
    les coûts de sortie, qui ne sont dus qu'à la clôture)."""
    action, qty, entry = trade['action'], _f(trade['quantity']), _f(trade['entry_price'])
    notional = _f(trade.get('position_value')) or entry * qty
    return (locked_value(trade, model) + gross_pnl(action, entry, mark_price, qty)
            - borrow_cost(action, notional, held_days(trade.get('opened_at'), now), model))


def describe(model: dict) -> str:
    collateral = model['short_collateral']
    return (f"frais {model['fees_bps']:g} pb et glissement {model['slippage_bps']:g} pb à chaque jambe, "
            f"emprunt {model['borrow_bps_day']:g} pb/jour pour les ventes à découvert, garantie "
            f"{collateral * 100:.0f} %" + (' (sans effet de levier)' if collateral >= 1.0 else ''))
