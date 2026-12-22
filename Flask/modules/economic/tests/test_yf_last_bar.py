"""Cours yfinance : jamais de retour à une séance plus ancienne (correctif du 10 octobre 2026, cas ADM).

Nuit du 9 au 10 octobre : Yahoo renvoie une série arrêtée au 8 octobre alors que la clôture du 9 (79,89 $) était déjà
publiée ; la clé de cache avait expiré. Le cache reçoit 82,45 $ (+1,36 %) et le carnet principal vend ADM à ce prix.
"""

import json

import pandas as pd

from Flask.modules.economic.services import yf_last_bar


class FakeRedis:
    def __init__(self):
        self.kv, self.ttl = {}, {}

    def get(self, k):
        return self.kv.get(k)

    def setex(self, k, ttl, v):
        self.kv[k], self.ttl[k] = v, ttl


def _closes(values, last_day):
    days = pd.date_range(end=last_day, periods=len(values), freq='B', tz='America/New_York')
    return pd.Series(values, index=days)


ADM_TO_9 = [82.47, 82.21, 81.34, 82.45, 79.89]            # clôtures du 5 au 9 octobre 2026
ADM_TO_8 = ADM_TO_9[:-1]


def test_the_session_date_is_the_exchange_date_of_the_last_bar():
    assert yf_last_bar.bar_date(_closes(ADM_TO_9, '2026-10-09')) == '2026-10-09'
    assert yf_last_bar.bar_date(pd.Series([], dtype=float)) is None


def test_an_older_session_republishes_the_newest_one():
    rc = FakeRedis()
    assert yf_last_bar.newest('ADM', '2026-10-09', 79.89, -3.1, rc=rc) == ('2026-10-09', 79.89, -3.1)
    assert yf_last_bar.newest('ADM', '2026-10-08', 82.45, 1.36, rc=rc) == ('2026-10-09', 79.89, -3.1)
    assert json.loads(rc.kv['yfinance:last_bar:ADM'])['as_of'] == '2026-10-09'
    assert rc.ttl['yfinance:last_bar:ADM'] == yf_last_bar.TTL_S


def test_the_same_or_a_newer_session_is_published():
    rc = FakeRedis()
    yf_last_bar.newest('ADM', '2026-10-09', 80.25, -2.67, rc=rc)
    assert yf_last_bar.newest('ADM', '2026-10-09', 79.89, -3.1, rc=rc) == ('2026-10-09', 79.89, -3.1)   # en séance
    assert yf_last_bar.newest('ADM', '2026-10-12', 80.40, 0.64, rc=rc) == ('2026-10-12', 80.40, 0.64)
    assert json.loads(rc.kv['yfinance:last_bar:ADM'])['price'] == 80.40


def test_without_date_redis_or_finite_price_the_received_price_passes():
    rc = FakeRedis()
    assert yf_last_bar.newest('ADM', None, 79.89, -3.1, rc=rc) == (None, 79.89, -3.1)
    nan = float('nan')
    out = yf_last_bar.newest('ADM', '2026-10-09', nan, 0.0, rc=rc)
    assert out[0] == '2026-10-09' and out[1] != out[1] and rc.kv == {}       # un NaN n'est jamais retenu

    class Down:
        def get(self, k):
            raise ConnectionError('redis')
    assert yf_last_bar.newest('ADM', '2026-10-08', 82.45, 1.36, rc=Down()) == ('2026-10-08', 82.45, 1.36)


def _batch_frame(closes_by_symbol, last_day):
    frames = {sym: pd.DataFrame({'Close': _closes(vals, last_day)}) for sym, vals in closes_by_symbol.items()}
    return pd.concat(frames, axis=1)        # colonnes (symbole, champ), comme group_by='ticker'


def test_the_adm_night_replayed_through_the_batch_download(monkeypatch):
    from Flask.modules.economic.connectors import yfinance as conn
    rc = FakeRedis()
    monkeypatch.setattr(conn, 'newest', lambda *a: yf_last_bar.newest(*a, rc=rc))
    connector = conn.YFinanceConnector()
    written = {}
    monkeypatch.setattr(connector, '_set_cache', lambda key, value, ttl=0: written.__setitem__(key, value))

    monkeypatch.setattr(conn.yf, 'download', lambda *a, **k: _batch_frame({'ADM': ADM_TO_9, 'NVDA': [1, 2, 3, 4, 5]},
                                                                        '2026-10-09'))
    connector.batch_fetch_prices(symbols=['ADM', 'NVDA'])
    assert (written['yfinance_any_ADM']['current_price'], written['yfinance_any_ADM']['as_of']) == (79.89, '2026-10-09')

    # 02 h 30 : la série de Yahoo s'arrête au 8 octobre
    monkeypatch.setattr(conn.yf, 'download', lambda *a, **k: _batch_frame({'ADM': ADM_TO_8, 'NVDA': [1, 2, 3, 4]},
                                                                        '2026-10-08'))
    connector.batch_fetch_prices(symbols=['ADM', 'NVDA'])
    adm = written['yfinance_any_ADM']
    assert (adm['current_price'], adm['change_percent'], adm['as_of']) == (79.89, -3.1, '2026-10-09')

