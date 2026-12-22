"""
Trade-Bot — livre « secteurs » en fonctionnement (mode fantôme) : registre en valeur et pas d'un scan.

Protocole : `protocols/sector_rotation_omega.md` (fixé le 02/12/2026, corrections de S3 et S5 du même jour). Décisions
de la rotation : `sector_book.py`. Ce module tient le livre :

- Registre en valeur, propre au livre (la comptabilité des livres v1 et v2 ne change pas) : chaque position vaut un
  montant signé, réévalué à chaque cours ; un ajustement ne négocie que l'écart entre la position et sa cible, et paie
  frais et glissement du modèle c1 sur cet écart (100 points de base pour une valeur américaine sous 1 $, protocole S5,
  correction du 03/12/2026) ; une vente paie l'emprunt par jour calendaire.
- Exécution : marché ouvert et cours frais, au cours du moment ; sinon, à l'ouverture de la séance suivante (ordre en
  attente, remplacé par un ordre plus récent de la même valeur).
- Marquage : une position n'est jamais réévaluée à un cours d'une séance antérieure à celle de son exécution. Le cache
  des cours peut servir la clôture de la veille après l'ouverture, et l'archive n'écrit la clôture d'une séance que la
  nuit suivante : sans cette règle, une position exécutée à l'ouverture était réévaluée à la clôture de la veille, et
  l'écart de l'ouverture entrait à l'envers dans le résultat jusqu'au cours suivant (défaut relevé le 02/12/2026 en
  relisant le premier jour du livre : la couverture ACWI, hors du cache, y était exposée jusqu'à l'archivage de la
  nuit).
- Disjoncteur commun aux livres : un recul de 10 % depuis le plus haut ferme tout et suspend les décisions 24 heures.
  À la reprise, le recul se mesure depuis la valeur du moment : sans cela, il resterait au-delà de 10 % (aucune position
  ne peut le combler) et le disjoncteur se réarmerait au scan suivant, ce que font les livres v1 et v2 (risk_manager :
  le plus haut n'y est jamais remis à la valeur du moment).

Module pur : les lectures (appréciations d'OMEGA, registre, cours, ouvertures, séances écoulées) sont passées à `run`.
"""

from datetime import date, datetime, timedelta, timezone
from typing import Callable, Dict, List, Optional

from . import sector_book as SB

BPS = 10_000.0
CIRCUIT_BREAKER = 0.10                 # risk_manager.CIRCUIT_BREAKER_THRESHOLD
COOLDOWN = timedelta(hours=24)         # risk_manager.CIRCUIT_BREAKER_COOLDOWN_H


def _iso(dt: Optional[datetime]) -> Optional[str]:
    return dt.isoformat() if dt else None


def _day(value) -> Optional[str]:
    """Date de séance (AAAA-MM-JJ) d'un cours ou d'une exécution, ou None si elle est illisible."""
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10]).isoformat()
    except ValueError:
        return None


def _dt(value) -> Optional[datetime]:
    if not value:
        return None
    dt = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


# ── Registre ──────────────────────────────────────────────────────────────────────────────────────────────────────────

def new(capital: float) -> dict:
    return {'capital': float(capital), 'equity': float(capital), 'peak': float(capital),
            'gross': 0.0, 'fees': 0.0, 'borrow': 0.0, 'positions': {}, 'pending': {},
            'book': None, 'last_rotation': None, 'last_mark': None, 'breaker_until': None}


def mark(st: dict, prices: Dict[str, float], now: datetime, borrow_bps_day: float,
         sessions: Optional[Dict[str, Optional[str]]] = None) -> dict:
    """Réévalue les positions aux cours donnés et prélève l'emprunt des ventes depuis le dernier marquage.

    sessions : séance de chaque cours. Une position datée (séance de son exécution ou de son dernier cours) garde son
    prix devant un cours d'une séance antérieure, ou de séance inconnue : ce cours ne dit rien de ce qu'elle vaut
    depuis."""
    sessions = sessions or {}
    last = _dt(st.get('last_mark'))
    days = max(0.0, (now - last).total_seconds() / 86400.0) if last else 0.0
    borrow = sum(-p['value'] for p in st['positions'].values() if p['value'] < 0) * borrow_bps_day / BPS * days
    pnl = 0.0
    for asset, pos in st['positions'].items():
        price = prices.get(asset)
        if not (price and price > 0 and pos['price'] > 0):
            continue
        held, seen = _day(pos.get('as_of')), _day(sessions.get(asset))
        if held and (seen is None or seen < held):
            continue                                       # cours antérieur à l'exécution : la position garde son prix
        change = pos['value'] * (price / pos['price'] - 1.0)
        pnl += change
        pos['value'] += change
        pos['price'] = price
        if seen:
            pos['as_of'] = seen
    st['gross'] += pnl
    st['borrow'] += borrow
    st['equity'] += pnl - borrow
    st['peak'] = max(st['peak'], st['equity'])
    st['last_mark'] = _iso(now)
    return {'pnl': pnl, 'borrow': borrow}


def trade(st: dict, asset: str, target_value: float, price: float, fee_rate: float,
          as_of: Optional[str] = None) -> Optional[dict]:
    """Porte la position à `target_value` au cours `price` (séance `as_of`) : la position est d'abord réévaluée à ce
    cours, puis seul l'écart se négocie et paie fee_rate (frais et glissement). Rend la transaction, ou None si rien ne
    change."""
    if not price or price <= 0:
        return None
    pos = st['positions'].get(asset)
    if pos and pos['price'] > 0 and pos['price'] != price:
        change = pos['value'] * (price / pos['price'] - 1.0)
        st['gross'] += change
        st['equity'] += change
        pos['value'] += change
        pos['price'] = price
    current = pos['value'] if pos else 0.0
    delta = target_value - current
    if abs(delta) < 1e-6:
        return None
    cost = abs(delta) * fee_rate
    st['fees'] += cost
    st['equity'] -= cost
    if abs(target_value) < 1e-6:
        st['positions'].pop(asset, None)
    else:
        st['positions'][asset] = {'value': target_value, 'price': price, 'as_of': _day(as_of)}
    return {'asset': asset, 'delta': round(delta, 2), 'price': price, 'cost': round(cost, 4)}


def drawdown(st: dict) -> float:
    return (st['peak'] - st['equity']) / st['peak'] if st['peak'] > 0 else 0.0


# ── Un scan ───────────────────────────────────────────────────────────────────────────────────────────────────────────

def run(st: Optional[dict], now: datetime, *, entries: Optional[Dict[str, list]], omega_ok: bool,
        tracked: Dict[str, dict], quote: Callable[[str], Optional[dict]],
        session_open: Callable[[str, str], Optional[float]], next_session: Callable[[str], Optional[dict]],
        sessions_since: Callable[[Optional[str]], Optional[int]], has_prices: Callable[[str], bool],
        costs: dict, capital: float, volatility: Optional[Callable[[str], Optional[float]]] = None,
        low_priced: Optional[Callable[[str, float], bool]] = None) -> dict:
    """Un pas du livre. Rend {'state', 'events'}.

    quote(actif) → {'price', 'open', 'as_of'} : cours frais, place ouverte, séance du cours ; None sans cours frais ;
    next_session(actif) → {'after': ISO, 'session': date ISO} : prochaine séance de la place de l'actif ;
    session_open(actif, séance) → cours d'ouverture de cette séance, ou None tant qu'il n'est pas publié ;
    sessions_since(date ISO de la dernière rotation, ou None) → séances écoulées (None : aucune rotation).
    entries : appréciations « intelligence » d'OMEGA par actif ; omega_ok : publication fraîche ;
    volatility(actif) → σ mesurée ou None : parts des paniers (sans elle, poids égal) ;
    low_priced(actif, cours) → vrai pour une valeur sous 1 $ d'une place américaine (S5, correction du 03/12/2026)."""
    st = st or new(capital)
    events: List[dict] = []
    base_fee = (float(costs.get('fees_bps', 0)) + float(costs.get('slippage_bps', 0))) / BPS
    borrow = float(costs.get('borrow_bps_day', 0))

    def fee(asset: str, price: float) -> float:
        if low_priced is not None and price and low_priced(asset, price):
            return SB.LOW_PRICE_COST_BPS / BPS
        return base_fee

    # 1. Marquage aux cours frais
    prices, sessions = {}, {}
    for asset in st['positions']:
        q = quote(asset)
        if q and q.get('price'):
            prices[asset] = float(q['price'])
            sessions[asset] = q.get('as_of')
    mark(st, prices, now, borrow, sessions)

    # 2. Ordres en attente dont la séance a commencé : ouverture de la séance
    for asset, order in sorted(st['pending'].items()):
        if _dt(order['after']) > now:
            continue
        price = session_open(asset, order['session'])
        if price is None:
            continue                                       # ouverture pas encore publiée : au scan suivant
        done = trade(st, asset, order['target'] * st['equity'], price, fee(asset, price), as_of=order['session'])
        st['pending'].pop(asset)
        events.append({'event': 'sector_fill', 'asset': asset, 'detail': dict(done or {}, session=order['session'],
                                                                              target=order['target'])})

    # 3. Disjoncteur
    until = _dt(st.get('breaker_until'))
    if until and now >= until:
        st['breaker_until'] = None
        until = None
        st['peak'] = st['equity']                          # la pause finie, le recul repart de la valeur du moment
        events.append({'event': 'sector_breaker_off', 'asset': None, 'detail': {'equity': round(st['equity'], 2)}})
    if until is None and drawdown(st) >= CIRCUIT_BREAKER:
        st['breaker_until'] = _iso(now + COOLDOWN)
        events.append({'event': 'sector_breaker_on', 'asset': None,
                       'detail': {'drawdown': round(drawdown(st), 4), 'equity': round(st['equity'], 2),
                                  'cancelled': sorted(st['pending'])}})
        st['pending'] = {}                                 # les ordres en attente tombent, les positions se ferment
        _order(st, {a: 0.0 for a in st['positions']}, now, quote, next_session, fee, events, 'circuit_breaker')
        st['book'], st['last_rotation'] = None, None
        return {'state': st, 'events': events}
    if until is not None:
        return {'state': st, 'events': events}

    # 4. Décision : seulement sur une publication fraîche d'OMEGA
    if not omega_ok or entries is None:
        return {'state': st, 'events': events}
    groups = SB.members(tracked, has_prices=has_prices)
    notes = SB.sector_notes(entries, groups)
    since = sessions_since(st['last_rotation'])
    weekly = st['book'] is None or SB.rotation_due(since)
    out = SB.step(st['book'], notes, since)
    st['book'] = out['state']
    if out['kind'] is None:
        return {'state': st, 'events': events}
    if out['kind'] == 'rotation':
        st['last_rotation'] = now.astimezone(timezone.utc).date().isoformat()
        touched = {a for g in groups.values() for a in g} | {SB.HEDGE} | set(st['positions']) | set(st['pending'])
    else:
        touched = {a for s in out['sectors'] for a in groups.get(s, [])} | {SB.HEDGE}
    sector_weights = SB.weights(st['book'])
    weights = SB.asset_weights(sector_weights, groups, available=has_prices, volatility=volatility)
    events.append({'event': f"sector_{out['kind']}", 'asset': None,
                   'detail': {'cause': 'weekly' if weekly else 'trigger', 'sectors': out['sectors'],
                              'notes': {s: (None if n is None else round(n, 4)) for s, n in notes.items()},
                              'weights': {k: round(v, 4) for k, v in sector_weights.items()},
                              'baskets': SB.basket_rules(sector_weights, groups, available=has_prices,
                                                         volatility=volatility),
                              'equity': round(st['equity'], 2)}})
    _order(st, {a: weights.get(a, 0.0) for a in touched}, now, quote, next_session, fee, events, out['kind'])
    return {'state': st, 'events': events}


def _order(st, targets: Dict[str, float], now, quote, next_session, fee: Callable[[str, float], float], events,
           why) -> None:
    """Cibles en part du capital : exécution au cours du moment si la place est ouverte et le cours frais, sinon ordre
    en attente de l'ouverture suivante (il remplace un ordre plus ancien de la même valeur). Les montants se calculent
    sur la valeur du livre au moment de la décision, pas sur une valeur que les frais des premiers ordres ont déjà
    entamée."""
    equity = st['equity']
    for asset, w in sorted(targets.items()):
        held = (st['positions'].get(asset) or {}).get('value', 0.0)
        if abs(w) < 1e-12 and abs(held) < 1e-6 and asset not in st['pending']:
            continue
        q = quote(asset)
        if q and q.get('open') and q.get('price'):
            st['pending'].pop(asset, None)
            price = float(q['price'])
            done = trade(st, asset, w * equity, price, fee(asset, price), as_of=q.get('as_of'))
            if done:
                events.append({'event': 'sector_trade', 'asset': asset, 'detail': dict(done, target=round(w, 6),
                                                                                       why=why)})
            continue
        nxt = next_session(asset)
        if not nxt:
            events.append({'event': 'sector_unpriced', 'asset': asset, 'detail': {'target': round(w, 6), 'why': why}})
            continue
        st['pending'][asset] = {'target': w, 'after': nxt['after'], 'session': nxt['session'], 'decided_at': _iso(now)}
        events.append({'event': 'sector_deferred', 'asset': asset, 'detail': dict(nxt, target=round(w, 6), why=why)})
