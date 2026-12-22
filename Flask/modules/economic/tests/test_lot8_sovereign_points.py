"""
Lot 8 A de l'audit fonctionnel (20/12/2026) : taux souverains en points datés.

Défaut : `precompute_bond_signals` publiait un dictionnaire de nombres sans date, lu par les deux moteurs du Trade-Bot
(score de stress) et par OMEGA (plafonds souverains, nœud 9F). On y rapprochait un OAT quotidien et un Bund MENSUEL
(moyenne OCDE via FRED, le repli Eurostat n'ayant jamais fonctionné) ; un « 2 ans US » pouvait être le bon à 13 semaines
(^IRX) ; le momentum du 10 ans comparait FRED aujourd'hui et Yahoo il y a cinq séances ; un JGB mensuel de n'importe quel
âge entrait dans les plafonds.

Les tests de la tâche échouent sur l'ancien code (Bund mensuel, ^IRX en 2 ans, momentum Yahoo, JGB de 80 jours dans les
plafonds). Redis, l'application, la Banque de France, la Bundesbank et Yahoo sont des doublures : elles prouvent la logique,
pas les valeurs du serveur. Contrôle des vraies valeurs : commande T8 (§ 4 et 5) et, après déploiement,
`redis-cli GET economic:bonds:signals` (champs `bond_points`, `monthly_reference`, `stale_points`).
La lecture du format de la Bundesbank porte sur une réponse réelle de l'API, relevée le 20/12/2026.
"""

import contextlib
import sys
import types
from datetime import date, timedelta

import pytest

TODAY = date.today()


def _d(n):
    return (TODAY - timedelta(days=n)).isoformat()


def _month_start(days_back):
    d = TODAY - timedelta(days=days_back)
    return d.replace(day=1).isoformat()


def _fred(obs):
    """Série FRED en cache : observations de la plus récente à la plus ancienne, comme get_series()."""
    return {'observations': [{'date': d, 'value': v} for d, v in obs],
            'latest_date': obs[0][0], 'latest_value': obs[0][1]}


def _treasury(dgs10=True, dgs2=True):
    data = {}
    if dgs10:
        # 12 observations : 4.20 (veille) puis 4.10, 4.05, 4.00, 3.98, 3.95 (5 séances plus tôt), …
        vals = [4.20, 4.10, 4.05, 4.00, 3.98, 3.95, 3.90, 3.90, 3.85, 3.80, 3.80, 3.75]
        data['DGS10'] = _fred([(_d(1 + i), v) for i, v in enumerate(vals)])
    if dgs2:
        data['DGS2'] = _fred([(_d(1), 4.30), (_d(2), 4.28)])
    return {'success': True, 'data': data}


class _Hist:
    """Historique Yahoo : DataFrame minimal (colonne Close indexée par des dates)."""
    def __init__(self, closes):
        import pandas as pd
        idx = pd.to_datetime([d for d, _ in closes])
        self.df = pd.DataFrame({'Close': [c for _, c in closes]}, index=idx)


@pytest.fixture
def bond_env(monkeypatch):
    pytest.importorskip('celery')
    from Flask.tasks import scheduled_tasks as st
    from Flask.modules.economic.connectors import bdf_webstat, bundesbank
    from Flask.modules.economic.connectors import yfinance as yfc

    store = {}
    env = {'tec': {'fr_10y': {'value': 3.50, 'date': _d(1)}},
           'bund': {'success': True, 'value': 3.23, 'date': _d(2), 'source': 'Deutsche Bundesbank (BBSIS)',
                    'series': 'BBSIS'},
           'yahoo': {}}

    monkeypatch.setattr(st, 'redis_conn', lambda: None)
    monkeypatch.setattr(st, '_get_app', lambda: type('App', (), {'app_context': staticmethod(contextlib.nullcontext)}))
    monkeypatch.setattr(st, 'redis_get', lambda key: store.get(key))
    monkeypatch.setattr(st, 'redis_set', lambda key, value, ttl: store.__setitem__(key, value))
    monkeypatch.setattr(bdf_webstat, 'get_tec_curve', lambda: env['tec'])
    monkeypatch.setattr(bundesbank, 'get_bund_10y', lambda *a, **k: env['bund'])

    class Ticker:
        def __init__(self, t):
            self.t = t

        def history(self, period=None):
            if self.t not in env['yahoo']:
                raise RuntimeError(f'pas de cours {self.t}')
            return _Hist(env['yahoo'][self.t]).df

    fake_yf = types.ModuleType('yfinance')
    fake_yf.Ticker = Ticker
    monkeypatch.setitem(sys.modules, 'yfinance', fake_yf)

    class Conn:       # connecteur Yahoo de l'ancien code (cours du jour, sans date)
        def get_index_data(self, t):
            closes = env['yahoo'].get(t)
            return {'success': True, 'current_price': closes[-1][1]} if closes else {'success': False}

    monkeypatch.setattr(yfc, 'YFinanceConnector', Conn)
    return st, store, env


def _run(st, store):
    out = st.precompute_bond_signals()
    assert out['success'] is True, out
    return store['economic:bonds:signals']


def test_the_bund_is_the_daily_bundesbank_point_and_the_oecd_monthly_average_stays_apart(bond_env):
    st, store, env = bond_env
    store['flux:macro:fred:treasury_curve'] = _treasury()
    store['flux:macro:fred:sovereign_bonds'] = {'success': True, 'data': {
        'IRLTLT01DEM156N': _fred([(_month_start(35), 2.60)])}}
    res = _run(st, store)
    # Avant : de_10y = 2.60, la moyenne mensuelle OCDE, rapprochée de l'OAT quotidien (spread 90 bps au lieu de 27)
    assert res['bonds']['de_10y'] == 3.23
    assert res['bond_points']['de_10y']['freq'] == 'D' and res['bond_points']['de_10y']['date'] == _d(2)
    assert res['monthly_reference']['de_10y'] == {'value': 2.60, 'date': _month_start(35), 'freq': 'M',
                                                  'source': 'FRED (OCDE, moyenne mensuelle)',
                                                  'series': 'IRLTLT01DEM156N'}
    assert res['oat_bund_spread_bps'] == 27.0
    rows = {r['name']: r for r in res['summary']}
    assert rows['Spread OAT-Bund']['value'] == 27.0
    assert rows['Bund Allemagne 10Y']['source'] == 'Deutsche Bundesbank (BBSIS)'
    assert rows['US Treasury 2Y']['source'] == 'FRED (Trésor US)' and rows['US Treasury 2Y']['series'] == 'DGS2'


def test_the_13_week_bill_is_never_published_as_the_2_year_yield(bond_env):
    st, store, env = bond_env
    store['flux:macro:fred:treasury_curve'] = _treasury(dgs10=False, dgs2=False)
    env['yahoo'] = {'^IRX': [(_d(1), 3.60)], '^TNX': [(_d(i), 4.0 + i / 100) for i in range(8, 0, -1)]}
    res = _run(st, store)
    # Avant : us_2y = 3.60, le rendement du bon à 13 semaines, et une « inversion » 10 ans - 2 ans calculée dessus
    assert 'us_2y' not in res['bonds']
    assert 'curve_inversion' not in res['stress_score']['components']
    assert res['bond_points']['us_10y']['series'] == '^TNX' and res['bond_points']['us_10y']['date'] == _d(1)


def test_the_10_year_momentum_compares_two_observations_of_the_same_series(bond_env):
    st, store, env = bond_env
    store['flux:macro:fred:treasury_curve'] = _treasury()
    # Yahoo publie d'autres valeurs : l'ancien code y prenait le 10 ans « 5 séances plus tôt » (3.20)
    env['yahoo'] = {'^TNX': [(_d(i), 3.20 if i == 6 else 4.0) for i in range(15, 0, -1)]}
    res = _run(st, store)
    assert res['bonds']['us_10y'] == 4.20
    assert res['bonds']['us_10y_5d_ago'] == 3.95             # DGS10, 5 séances plus tôt
    assert res['momentum_reference']['series'] == 'DGS10' and res['momentum_reference']['date'] == _d(6)
    assert res['stress_score']['components']['yield_momentum'] == 50.0       # +25 bps / 50 bps


def test_a_daily_point_older_than_five_days_is_set_aside_not_used(bond_env):
    st, store, env = bond_env
    store['flux:macro:fred:treasury_curve'] = _treasury()
    store['flux:macro:fred:sovereign_bonds'] = {'success': True, 'data': {
        'IRLTLT01DEM156N': _fred([(_month_start(35), 2.60)])}}
    env['bund'] = {**env['bund'], 'date': _d(9)}
    res = _run(st, store)
    # Avant : la Bundesbank n'était pas lue, et le Bund était la moyenne mensuelle (2.60)
    assert 'de_10y' not in res['bonds']
    assert [(s['key'], s['age_days']) for s in res['stale_points']] == [('de_10y', 9)]
    assert res['oat_bund_spread_bps'] is None
    assert 'sovereign_spread' not in res['stress_score']['components']
    assert 'Spread OAT-Bund' not in {r['name'] for r in res['summary']}


def test_two_daily_points_more_than_three_days_apart_give_no_spread(bond_env):
    st, store, env = bond_env
    store['flux:macro:fred:treasury_curve'] = _treasury()
    env['tec'] = {'fr_10y': {'value': 3.50, 'date': _d(0)}}
    env['bund'] = {**env['bund'], 'date': _d(4)}
    res = _run(st, store)
    assert res['bonds']['fr_10y'] == 3.50 and res['bonds']['de_10y'] == 3.23     # niveaux frais, publiés
    assert res['oat_bund_spread_bps'] is None                                    # mais pas rapprochés
    assert not any(s['signal'] == 'FR_SPREAD' for s in res['signals'])


@pytest.mark.parametrize('age,expected', [(40, True), (80, False)])
def test_a_monthly_jgb_counts_for_omega_ceilings_only_under_two_months(bond_env, age, expected):
    from Flask.lib import omega_directions as od
    st, store, env = bond_env
    store['flux:macro:fred:treasury_curve'] = _treasury()
    jgb_date = (TODAY - timedelta(days=age)).isoformat()
    store['flux:macro:fred:sovereign_bonds'] = {'success': True, 'data': {
        'IRLTLT01JPM156N': _fred([(jgb_date, 3.70)])}}        # au-dessus du seuil d'alerte (3,50 %)
    res = _run(st, store)
    # Avant : le JGB mensuel entrait dans les plafonds quel que soit son âge (zone JP même à 80 jours)
    assert ('JP' in od._ceiling_zones(res)) is expected
    assert 'jp_10y' not in res['bonds']                      # jamais parmi les taux quotidiens
    assert res['monthly_reference']['jp_10y']['date'] == jgb_date


# ── Route /bonds/sovereign : écarts au Bund entre points comparables ─────────────────────────────────────────────

@pytest.fixture
def macro_client(monkeypatch):
    from flask import Flask
    from Flask.modules.economic.routes_macro import create_macro_blueprint
    caches = {}
    monkeypatch.setattr('Flask.modules.economic.routes_macro.redis_get', lambda key: caches.get(key))
    app = Flask(__name__)
    app.register_blueprint(create_macro_blueprint(None))
    return app.test_client(), caches


def _pt(v, d, freq='D', src='essai'):
    return {'value': v, 'date': d, 'freq': freq, 'source': src, 'series': 's'}


def test_spreads_to_the_bund_never_mix_a_daily_yield_with_a_monthly_average(macro_client):
    client, caches = macro_client
    month = _month_start(35)
    caches['economic:bonds:signals'] = {
        'success': True, 'timestamp': 't',
        'bond_points': {'fr_10y': _pt(3.50, _d(1)), 'de_10y': _pt(3.23, _d(2)), 'us_10y': _pt(4.20, _d(1))},
        'monthly_reference': {'it_10y': _pt(3.90, month, 'M'), 'de_10y': _pt(2.60, month, 'M'),
                              'gb_10y': _pt(4.50, _month_start(70), 'M')},
    }
    d = client.get('/economic/api/macro/bonds/sovereign').get_json()
    assert d['spreads_vs_bund'] == {'OAT-Bund': 27.0, 'UST-Bund': 97.0, 'BTP-Bund': 130.0}
    assert d['spread_points']['BTP-Bund']['freq'] == 'M' and d['spread_points']['OAT-Bund']['freq'] == 'D'
    # Gilt : moyenne d'un autre mois que celle du Bund → pas d'écart ; et jamais contre le Bund quotidien
    assert 'Gilt-Bund' not in d['spreads_vs_bund']
    assert d['yields'] == {'fr_10y': 3.50, 'de_10y': 3.23, 'us_10y': 4.20}
    assert d['monthly']['it_10y']['date'] == month


# ── Format de la Bundesbank (réponse réelle du 20/12/2026, deux lignes) ──────────────────────────────────────────

BBK_REAL = (
    '\ufeffDATAFLOW;BBK_STD_FREQ;BBK_SEIS_BEARER_REG;BBK_SEIS_ITEM;BBK_SEIS_VALUATION;BBK_STD_CURRENCY;'
    'BBK_SEIS_ISSUER_CLASS;BBK_SEIS_LISTED_SUB;BBK_SEIS_SECURITY_CLASS;BBK_SEIS_MATURITY;BBK_SEIS_INTEREST_TYPE;'
    'BBK_SEIS_INTEREST_RATE;BBK_SEIS_REDEMPTION;BBK_SEIS_CERTIFICATE;BBK_SEIS_COVERAGE;BBK_SEIS_RATING;TIME_PERIOD;'
    'OBS_VALUE;TIME_FORMAT;BBK_DECIMALS;BBK_ID;BBK_UNIT;BBK_UNIT_MULT;BBK_TITLE;WEB_CATEGORY;BBK_DIFF_A\n'
    'BBK:BBSIS(1.0);D;I;ZAR;ZI;EUR;S1311;B;A604;R10XX;R;A;A;_Z;_Z;A;2026-12-17;3.19;P1D;2;'
    'BBSIS.D.I.ZAR.ZI.EUR.S1311.B.A604.R10XX.R.A.A._Z._Z.A;PROZENT;0;Aus der Zinsstruktur abgeleitete Renditen für '
    'Bundeswertpapiere  mit jährl. Kuponzahlungen / RLZ 10 Jahre / Tageswerte;ZRZS;0.05\n'
    'BBK:BBSIS(1.0);D;I;ZAR;ZI;EUR;S1311;B;A604;R10XX;R;A;A;_Z;_Z;A;2026-12-18;3.23;P1D;2;'
    'BBSIS.D.I.ZAR.ZI.EUR.S1311.B.A604.R10XX.R.A.A._Z._Z.A;PROZENT;0;Aus der Zinsstruktur abgeleitete Renditen für '
    'Bundeswertpapiere  mit jährl. Kuponzahlungen / RLZ 10 Jahre / Tageswerte;ZRZS;0.04\n'
)


def test_the_bundesbank_reply_gives_its_latest_dated_value():
    from Flask.modules.economic.connectors.bundesbank import parse_sdmx_csv
    assert parse_sdmx_csv(BBK_REAL) == {'value': 3.23, 'date': '2026-12-18'}
    assert parse_sdmx_csv(BBK_REAL.split('\n')[0] + '\n') is None


def test_a_failing_bundesbank_says_so():
    from Flask.modules.economic.connectors import bundesbank

    class S:
        def get(self, *a, **k):
            return type('R', (), {'status_code': 503, 'text': ''})()
    assert bundesbank.get_bund_10y(session=S()) == {'success': False, 'error': 'Bundesbank HTTP 503'}
