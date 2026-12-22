"""
Trade-Bot — mesure de performance.

Fonctions pures (aucun acces Redis/PG) : les taches et les routes leur passent
les lignes deja lues, ce qui les rend testables hors serveur.

Principes (arbitrage du 2026-10-01) :
- un pari = une decision directionnelle (BUY/SELL) ; un HOLD ou un WATCH est
  une abstention, evaluee a part et jamais comptee comme un gain ;
- les metriques publiques portent sur les trades clos : esperance, profit
  factor, drawdown maximal, Sharpe, taux de reussite des seuls trades.
"""

import math
from datetime import datetime, timezone
from typing import Dict, Iterable, List, Optional

# Bande de neutralite (en %) autour du prix de reference, a l'horizon
DIRECTIONAL_BAND_PCT = 2.0
# Abstention : prix reste dans +/-2 % = abstention justifiee ; au-dela de 5 % = mouvement manque
HOLD_STABLE_PCT = 2.0
HOLD_MISSED_PCT = 5.0
# Sharpe annualise seulement avec assez de jours de marche
MIN_DAYS_FOR_SHARPE = 20
TRADING_DAYS_PER_YEAR = 252

DIRECTIONAL_ACTIONS = ('BUY', 'SELL')

# Anciennes etiquettes des HOLD (avant le 2026-10-01) : WIN = prix stable, LOSS = mouvement manque
_LEGACY_HOLD_OUTCOMES = {'WIN': 'STABLE', 'LOSS': 'MISSED'}


def classify_outcome(action: str, pct_change: float) -> str:
    """Etiquette d'evaluation d'une decision a son horizon.

    BUY/SELL -> WIN / LOSS / NEUTRAL selon le sens du pari.
    HOLD     -> STABLE (abstention justifiee) / MISSED (mouvement manque) / NEUTRAL.
    WATCH    -> NEUTRAL (observation, aucun engagement).
    """
    if action == 'BUY':
        signed = pct_change
    elif action == 'SELL':
        signed = -pct_change
    elif action == 'HOLD':
        move = abs(pct_change)
        if move <= HOLD_STABLE_PCT:
            return 'STABLE'
        if move > HOLD_MISSED_PCT:
            return 'MISSED'
        return 'NEUTRAL'
    else:
        return 'NEUTRAL'
    if signed > DIRECTIONAL_BAND_PCT:
        return 'WIN'
    if signed < -DIRECTIONAL_BAND_PCT:
        return 'LOSS'
    return 'NEUTRAL'


def _num(v) -> Optional[float]:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _round(v, nd=2):
    return round(v, nd) if v is not None else None


def _as_utc(dt) -> Optional[datetime]:
    if dt is None:
        return None
    if isinstance(dt, str):
        try:
            dt = datetime.fromisoformat(dt.replace('Z', '+00:00'))
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def trade_metrics(trades: Iterable[dict]) -> Dict:
    """Metriques sur les trades clos (pnl renseigne)."""
    closed = [t for t in trades
              if not t.get('is_open') and _num(t.get('pnl')) is not None]
    pnls = [_num(t['pnl']) for t in closed]
    pcts = [_num(t.get('pnl_pct')) for t in closed if _num(t.get('pnl_pct')) is not None]
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p < 0]

    holding = []
    for t in closed:
        o, c = _as_utc(t.get('opened_at')), _as_utc(t.get('closed_at'))
        if o and c:
            holding.append((c - o).total_seconds() / 86400.0)

    exits: Dict[str, int] = {}
    for t in closed:
        reason = t.get('exit_reason') or 'unknown'
        exits[reason] = exits.get(reason, 0) + 1

    n = len(closed)
    gross_loss = -sum(losses)
    return {
        'closed_trades': n,
        'wins': len(wins),
        'losses': len(losses),
        'win_rate_pct': _round(100.0 * len(wins) / n, 1) if n else None,
        'total_pnl': _round(sum(pnls)) if n else 0.0,
        'expectancy': _round(sum(pnls) / n) if n else None,
        'expectancy_pct': _round(sum(pcts) / len(pcts), 3) if pcts else None,
        'avg_win': _round(sum(wins) / len(wins)) if wins else None,
        'avg_loss': _round(sum(losses) / len(losses)) if losses else None,
        # None tant qu'aucune perte : un ratio infini n'est pas une information
        'profit_factor': _round(sum(wins) / gross_loss, 2) if gross_loss > 0 else None,
        'avg_holding_days': _round(sum(holding) / len(holding), 1) if holding else None,
        'exit_reasons': exits,
    }


def equity_metrics(points: Iterable[dict], initial_capital: float) -> Dict:
    """Drawdown maximal et Sharpe annualise depuis la courbe de valeur.

    points : [{'timestamp': iso, 'total_value': float}, ...] dans n'importe quel ordre.
    Le Sharpe utilise la derniere valeur de chaque jour UTC (rendements journaliers,
    taux sans risque nul) et n'est publie qu'a partir de MIN_DAYS_FOR_SHARPE jours.
    """
    series = []
    for p in points:
        ts = _as_utc(p.get('timestamp'))
        v = _num(p.get('total_value'))
        if ts and v is not None and v > 0:
            series.append((ts, v))
    series.sort(key=lambda x: x[0])

    peak = initial_capital
    max_dd = 0.0
    for _, v in series:
        peak = max(peak, v)
        max_dd = max(max_dd, (peak - v) / peak * 100.0)

    daily: Dict[str, float] = {}
    for ts, v in series:
        daily[ts.strftime('%Y-%m-%d')] = v  # derniere valeur du jour (serie triee)
    closes = [daily[d] for d in sorted(daily)]
    rets = [(b - a) / a for a, b in zip(closes, closes[1:]) if a > 0]

    sharpe = None
    if len(rets) >= MIN_DAYS_FOR_SHARPE:
        mean = sum(rets) / len(rets)
        var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)
        if var > 0:
            sharpe = mean / math.sqrt(var) * math.sqrt(TRADING_DAYS_PER_YEAR)

    return {
        'max_drawdown_pct': round(max_dd, 2),
        'sharpe': _round(sharpe, 2),
        'days_observed': len(closes),
        'sharpe_min_days': MIN_DAYS_FOR_SHARPE,
    }


def _hold_label(outcome: Optional[str]) -> Optional[str]:
    return _LEGACY_HOLD_OUTCOMES.get(outcome, outcome)


def decision_metrics(rows: Iterable[dict]) -> Dict:
    """Paris directionnels, abstentions et voie de decision.

    rows : decisions avec action, outcome, outcome_pct_change, decision_path,
    model_used, price_at_recommendation.
    """
    rows = list(rows)
    total = len(rows)

    calls = [r for r in rows if r.get('action') in DIRECTIONAL_ACTIONS and r.get('outcome')]
    call_w = sum(1 for r in calls if r['outcome'] == 'WIN')
    call_l = sum(1 for r in calls if r['outcome'] == 'LOSS')
    signed = []
    for r in calls:
        pct = _num(r.get('outcome_pct_change'))
        if pct is not None:
            signed.append(pct if r['action'] == 'BUY' else -pct)

    holds = [r for r in rows if r.get('action') == 'HOLD' and r.get('outcome')]
    stable = sum(1 for r in holds if _hold_label(r['outcome']) == 'STABLE')
    missed = sum(1 for r in holds if _hold_label(r['outcome']) == 'MISSED')

    by_action: Dict[str, int] = {}
    by_path: Dict[str, int] = {}
    for r in rows:
        a = r.get('action') or 'UNKNOWN'
        by_action[a] = by_action.get(a, 0) + 1
        p = r.get('decision_path') or 'algo'
        by_path[p] = by_path.get(p, 0) + 1

    # Part LLM : decisions tranchees par un LLM (y compris un arbitrage v2 repris du cache) + decisions qui en attendaient un
    llm_like = by_path.get('llm', 0) + by_path.get('llm_cached', 0) + by_path.get('needs_llm', 0)
    priced = sum(1 for r in rows if _num(r.get('price_at_recommendation')) is not None)
    pending = sum(1 for r in rows if not r.get('outcome')
                  and _num(r.get('price_at_recommendation')) is not None)

    return {
        'decisions': total,
        'by_action': by_action,
        'by_path': by_path,
        'llm_share_pct': _round(100.0 * llm_like / total, 1) if total else None,
        'priced_pct': _round(100.0 * priced / total, 1) if total else None,
        'pending_evaluation': pending,
        'directional_calls': {
            'evaluated': len(calls),
            'wins': call_w,
            'losses': call_l,
            'neutral': len(calls) - call_w - call_l,
            'hit_rate_pct': _round(100.0 * call_w / (call_w + call_l), 1) if (call_w + call_l) else None,
            'avg_signed_move_pct': _round(sum(signed) / len(signed), 3) if signed else None,
        },
        'abstentions': {
            'evaluated': len(holds),
            'stable': stable,
            'missed': missed,
            'neutral': len(holds) - stable - missed,
            'justified_pct': _round(100.0 * stable / len(holds), 1) if holds else None,
        },
    }


def llm_share_alert(share_pct: Optional[float], target_pct: float) -> Optional[str]:
    """Message d'alerte quand la part LLM depasse la cible arbitree."""
    if share_pct is None or share_pct <= target_pct:
        return None
    return (f"Part LLM {share_pct:.0f} % au-dessus de la cible {target_pct:.0f} % : "
            "signaux systeme non exploites ou peu clairs")


def summarize(trades: List[dict], equity_points: List[dict], decision_rows: List[dict],
              initial_capital: float, stored_max_drawdown: Optional[float] = None,
              llm_target_pct: Optional[float] = None) -> Dict:
    """Synthese complete pour le tableau de bord et la page publique."""
    eq = equity_metrics(equity_points, initial_capital)
    if stored_max_drawdown is not None:
        eq['max_drawdown_pct'] = round(max(eq['max_drawdown_pct'], float(stored_max_drawdown)), 2)
    dec = decision_metrics(decision_rows)
    return {
        'trades': trade_metrics(trades),
        'equity': eq,
        'decisions': dec,
        'llm_alert': (llm_share_alert(dec['llm_share_pct'], llm_target_pct)
                      if llm_target_pct is not None else None),
    }
