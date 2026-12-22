"""
Livre « secteurs » en fonctionnement (`sector_live.py` ; protocole `protocols/sector_rotation_omega.md`).

Module nouveau : ces tests prouvent la logique du registre et d'un scan sur des doublures (cours, ouvertures, séances,
appréciations d'OMEGA) dont le résultat se calcule à la main : marquage et emprunt, ajustement de l'écart seul,
exécution au cours du moment ou à l'ouverture suivante, déclencheur, publication périmée, disjoncteur. Ils ne disent
rien des cours ni des appréciations réels du serveur. Le test du marquage à un cours antérieur à l'exécution échoue sur
la version d'avant l'addendum 137 ; celui des parts par volatilité et du coût sous 1 $, sur la version d'avant la
correction de S1 et S5 du 03/12/2026.
"""

from datetime import datetime, timedelta, timezone

import pytest

from Flask.modules.tradebot import sector_live as L

COSTS = {'fees_bps': 5.0, 'slippage_bps': 10.0, 'borrow_bps_day': 2.0}
FEE = 15 / 1e4
T0 = datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc)
TRACKED = {**{a: {'class': 'stock', 'sector': 'defense'} for a in ('D1', 'D2', 'D3')},
           **{a: {'class': 'stock', 'sector': 'semi'} for a in ('S1', 'S2', 'S3')}}


def _entries(defense, semi):
    out = {a: ['up', defense, 1.0, 'fast', 'pays'] for a in ('D1', 'D2', 'D3')}
    out.update({a: ['down', semi, 1.0, 'fast', 'pays'] for a in ('S1', 'S2', 'S3')})
    return out


class _Market:
    """Cours (frais), place ouverte ou non, ouvertures publiées, séances écoulées : tout se règle à la main."""
    def __init__(self, price=100.0, open_=True, sessions=None):
        self.prices = {a: price for a in list(TRACKED) + ['ACWI']}
        self.open, self.opens, self.sessions = open_, {}, sessions
        self.as_of = None                                                  # séance des cours (None : non dite)

    def quote(self, asset):
        return {'price': self.prices[asset], 'open': self.open, 'as_of': self.as_of} if asset in self.prices else None

    def next_session(self, asset):
        return {'after': (T0 + timedelta(hours=18)).isoformat(), 'session': '2026-12-04'}

    def session_open(self, asset, session):
        return self.opens.get((asset, session))


def _run(st, m, now=T0, entries=None, ok=True, **extra):
    return L.run(st, now, entries=entries, omega_ok=ok, tracked=TRACKED, quote=m.quote, session_open=m.session_open,
                 next_session=m.next_session, sessions_since=lambda last: m.sessions, has_prices=lambda a: True,
                 costs=COSTS, capital=100_000.0, **extra)


def test_marking_moves_the_positions_and_charges_the_borrow_of_sales():
    st = L.new(100_000.0)
    st['positions'] = {'A': {'value': 10_000.0, 'price': 100.0}, 'B': {'value': -5_000.0, 'price': 50.0}}
    st['last_mark'] = T0.isoformat()
    out = L.mark(st, {'A': 110.0, 'B': 45.0}, T0 + timedelta(days=1), 2.0)
    assert out['pnl'] == pytest.approx(1_000.0 + 500.0)
    assert out['borrow'] == pytest.approx(5_000.0 * 2 / 1e4 * 1)
    assert st['equity'] == pytest.approx(100_000.0 + 1_500.0 - 1.0)
    assert st['positions']['B'] == {'value': pytest.approx(-4_500.0), 'price': 45.0}


def test_an_adjustment_trades_only_the_gap_after_repricing():
    st = L.new(100_000.0)
    st['positions'] = {'A': {'value': 10_000.0, 'price': 100.0}}
    done = L.trade(st, 'A', 4_000.0, 110.0, FEE)
    # réévaluée à 110 : 11 000 ; seul l'écart (−7 000) se négocie
    assert done['delta'] == pytest.approx(-7_000.0) and done['cost'] == pytest.approx(7_000.0 * FEE)
    assert st['equity'] == pytest.approx(100_000.0 + 1_000.0 - 7_000.0 * FEE)
    assert L.trade(st, 'A', 4_000.0, 110.0, FEE) is None                  # rien à négocier
    L.trade(st, 'A', 0.0, 110.0, FEE)
    assert 'A' not in st['positions']


def test_the_first_scan_rotates_and_trades_at_the_current_price_when_markets_are_open():
    out = _run(None, _Market(), entries=_entries(0.5, 0.5))
    st, kinds = out['state'], [e['event'] for e in out['events']]
    assert kinds[0] == 'sector_rotation' and out['events'][0]['detail']['cause'] == 'weekly'
    assert kinds.count('sector_trade') == 6                               # exposition nette nulle : pas d'ACWI
    assert st['positions']['D1']['value'] == pytest.approx(100_000.0 / 6)
    assert st['positions']['S1']['value'] == pytest.approx(-100_000.0 / 6)   # montants sur la valeur de la décision
    assert st['fees'] == pytest.approx(100_000.0 * FEE)


def test_closed_markets_defer_to_the_next_opening_price():
    m = _Market(open_=False)
    out = _run(None, m, entries=_entries(0.5, 0.5))
    assert out['state']['positions'] == {} and len(out['state']['pending']) == 6
    assert {e['event'] for e in out['events']} == {'sector_rotation', 'sector_deferred'}
    # Avant l'ouverture, rien ; après, au cours d'ouverture publié de la séance
    later = T0 + timedelta(hours=20)
    m.opens = {(a, '2026-12-04'): 120.0 for a in TRACKED}
    m.open, m.sessions = True, 1
    out = _run(out['state'], m, now=later, entries=_entries(0.5, 0.5))
    st = out['state']
    assert st['pending'] == {} and [e['event'] for e in out['events']].count('sector_fill') == 6
    assert st['positions']['D1'] == {'value': pytest.approx(100_000.0 / 6), 'price': 120.0, 'as_of': '2026-12-04'}


def test_a_fill_at_the_opening_is_never_marked_back_to_the_previous_close():
    # Exécution à l'ouverture du 04/12 (120). Au scan suivant, le cours disponible est encore la clôture du 03/12
    # (100) : cache pas encore rafraîchi, ou archive écrite la nuit suivante. L'ancien code y réévaluait les positions,
    # et l'écart de l'ouverture entrait à l'envers dans le résultat (couverture ACWI du livre, 02/12/2026).
    m = _Market(open_=False)
    st = _run(None, m, entries=_entries(0.5, 0.5))['state']
    m.opens = {(a, '2026-12-04'): 120.0 for a in TRACKED}
    m.open, m.sessions = True, 1
    fill = T0 + timedelta(hours=20)
    st = _run(st, m, now=fill, entries=_entries(0.5, 0.5))['state']
    gross = st['gross']
    m.prices, m.as_of = {a: 100.0 for a in m.prices}, '2026-12-03'
    st = _run(st, m, now=fill + timedelta(minutes=30), entries=_entries(0.5, 0.5))['state']
    assert st['positions']['D1']['price'] == 120.0 and st['gross'] == gross
    # Un cours de la séance de l'exécution, lui, réévalue la position
    m.prices, m.as_of = {a: 126.0 for a in m.prices}, '2026-12-04'
    st = _run(st, m, now=fill + timedelta(hours=1), entries=_entries(0.5, 0.5))['state']
    assert st['positions']['D1'] == {'value': pytest.approx(100_000.0 / 6 * 1.05), 'price': 126.0,
                                     'as_of': '2026-12-04'}


def test_a_us_quote_under_one_dollar_pays_the_low_price_cost_and_baskets_follow_volatility():
    # Corrections de S1 et S5 du 03/12/2026. S1 cote 0,50 $ : 100 points de base au lieu de 15. Défense : σ 0,01,
    # 0,02 et 0,04, parts 4/7, 2/7, 1/7 ; semi-conducteurs sans volatilité mesurée : poids égal, dit dans l'événement.
    m = _Market()
    m.prices['S1'] = 0.5
    sigma = {'D1': 0.01, 'D2': 0.02, 'D3': 0.04}
    out = _run(None, m, entries=_entries(0.5, 0.5), volatility=sigma.get, low_priced=lambda a, p: p < 1.0)
    st, rotation = out['state'], out['events'][0]['detail']
    assert rotation['baskets'] == {'defense': 'inverse_volatility', 'semi': 'equal'}
    assert st['positions']['D1']['value'] == pytest.approx(50_000.0 * 4 / 7)
    assert st['positions']['D3']['value'] == pytest.approx(50_000.0 * 1 / 7)
    assert st['positions']['S1']['value'] == pytest.approx(-50_000.0 / 3)
    costs = {e['asset']: e['detail']['cost'] for e in out['events'] if e['event'] == 'sector_trade'}
    assert costs['S1'] == pytest.approx(50_000.0 / 3 * 0.01, abs=1e-3)
    assert costs['S2'] == pytest.approx(50_000.0 / 3 * FEE, abs=1e-3)
    assert st['fees'] == pytest.approx(50_000.0 * FEE + 2 * 50_000.0 / 3 * FEE + 50_000.0 / 3 * 0.01)


def test_a_trigger_trades_its_sector_and_the_world_hedge_only():
    m = _Market()
    st = _run(None, m, entries=_entries(0.5, 0.5))['state']
    m.sessions = 1
    out = _run(st, m, now=T0 + timedelta(hours=1), entries=_entries(0.5, 0.1))   # semi-conducteurs −0,5 → −0,1
    traded = sorted(e['asset'] for e in out['events'] if e['event'] == 'sector_trade')
    assert out['events'][0]['event'] == 'sector_trigger' and traded == ['ACWI', 'S1', 'S2', 'S3']
    assert out['state']['positions']['ACWI']['value'] < 0                    # exposition nette +0,4 couverte


def test_a_stale_omega_publication_decides_nothing_but_the_book_is_still_marked():
    m = _Market()
    st = _run(None, m, entries=_entries(0.5, 0.5))['state']
    m.prices = {a: 110.0 if a.startswith('D') else 100.0 for a in m.prices}
    out = _run(st, m, now=T0 + timedelta(hours=1), entries=_entries(0.0, 0.0), ok=False)
    assert out['events'] == [] and out['state']['gross'] == pytest.approx(3 * 100_000.0 / 6 * 0.10)


def test_the_circuit_breaker_closes_everything_and_waits_a_day():
    m = _Market()
    st = _run(None, m, entries=_entries(0.5, 0.5))['state']
    m.prices = {a: (70.0 if a.startswith('D') else 100.0) for a in m.prices}  # la défense perd 30 % : −10 % du capital
    m.sessions = 1
    out = _run(st, m, now=T0 + timedelta(hours=1), entries=_entries(0.5, 0.5))
    assert out['events'][0]['event'] == 'sector_breaker_on'
    assert out['state']['positions'] == {} and out['state']['book'] is None
    quiet = _run(out['state'], m, now=T0 + timedelta(hours=5), entries=_entries(0.5, 0.5))
    assert quiet['events'] == []                                         # suspendu 24 h
    paused_equity = quiet['state']['equity']                             # run modifie l'état sur place
    back = _run(quiet['state'], m, now=T0 + timedelta(hours=26), entries=_entries(0.5, 0.5))
    # La pause finie, le recul repart de la valeur du moment : le disjoncteur ne se réarme pas aussitôt
    assert [e['event'] for e in back['events']][:2] == ['sector_breaker_off', 'sector_rotation']
    assert back['state']['peak'] == pytest.approx(paused_equity)


def test_an_asset_without_any_session_is_reported_not_guessed():
    m = _Market(open_=False)
    m.next_session = lambda asset: None
    out = _run(None, m, entries=_entries(0.5, 0.5))
    assert {e['event'] for e in out['events']} == {'sector_rotation', 'sector_unpriced'}
    assert out['state']['pending'] == {} and out['state']['positions'] == {}
