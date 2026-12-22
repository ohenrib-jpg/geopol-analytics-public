"""
Étude du poids conflit → marchés par canaux (`conflict_channels_study.py`, protocole fixé le 15/11/2026, addendum 111)
sur séries SYNTHÉTIQUES : les doublures prouvent le calcul (clôture propre à chaque série en UTC, sens attendu, yen refuge
ou change du pays, variantes), jamais le résultat. Les vraies valeurs se lisent sur le serveur :
`python -m Flask.modules.archive.conflict_channels_study`. Module nouveau : aucun ancien comportement à faire échouer.
"""

import random
from datetime import date, datetime, timedelta, timezone

from Flask.modules.archive import conflict_channels_study as cc
from Flask.modules.archive.multibloc_events import Event


def _days(start, end):
    d, out = start, []
    while d <= end:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


DAYS = _days(date(2018, 1, 1), date(2021, 12, 31))


def _series(jumps=(), size=0.03, days=DAYS):
    """Série plate, avec un saut de `size` le jour de chaque date de `jumps`."""
    out, level = [], 100.0
    for d in days:
        if d in jumps:
            level *= 1 + size
        out.append((d, level))
    return out


def test_each_series_has_its_own_close_in_utc():
    """Un choc à 16 h 30 UTC un mardi : l'ETF de défense clôt à 16 h à New York (20 h UTC) le même jour, sa base est la
    veille ; le change clôt à la fin de la journée de Londres, sa base est aussi la veille."""
    days = [date(2024, 9, 27), date(2024, 9, 30), date(2024, 10, 1), date(2024, 10, 2)]
    prices = cc.ChannelPrices({'ITA': _series(days=days), 'USDTRY=X': _series(days=days)})
    shock = datetime(2024, 10, 1, 16, 30, tzinfo=timezone.utc)
    assert prices.days['ITA'][prices.base('ITA', shock)] == date(2024, 9, 30)
    assert prices.days['USDTRY=X'][prices.base('USDTRY=X', shock)] == date(2024, 9, 30)
    late = datetime(2024, 10, 1, 21, 0, tzinfo=timezone.utc)                  # après 16 h à New York
    assert prices.days['ITA'][prices.base('ITA', late)] == date(2024, 10, 1)
    assert prices.days['USDTRY=X'][prices.base('USDTRY=X', late)] == date(2024, 9, 30)   # journée de Londres en cours


def test_an_unknown_hour_takes_midnight_of_the_local_day():
    war = cc.War('2025-06-13', None, 'Asia/Tehran', 'test', ('IL', 'IR'))
    assert cc._war_instant(war) == datetime(2025, 6, 12, 20, 30, tzinfo=timezone.utc)


def test_the_yen_is_a_refuge_unless_japan_is_a_party_then_it_is_its_currency():
    tw = cc.Shock('interetatique', 't', '2019-01-01', datetime(2019, 1, 1, tzinfo=timezone.utc), ('CN', 'TW'), False,
                  False)
    jp = tw._replace(parties=('CN', 'JP'))
    keys_tw = {(k, s, sign) for k, s, sign in cc.channels_of(tw)}
    keys_jp = {(k, s, sign) for k, s, sign in cc.channels_of(jp)}
    assert ('refuge_yen', 'USDJPY=X', -1) in keys_tw and ('change_TW', 'USDTWD=X', 1) in keys_tw
    assert ('refuge_yen', 'USDJPY=X', -1) not in keys_jp and ('change_JP', 'USDJPY=X', 1) in keys_jp


def _shock_days():
    return [date(2018, 3, 6), date(2018, 7, 3), date(2019, 1, 8), date(2019, 6, 4), date(2020, 1, 7), date(2020, 9, 8)]


def test_a_rise_after_the_shocks_is_supported_where_a_rise_is_expected_and_not_elsewhere():
    days = _shock_days()
    events = tuple(Event(None, 'interetatique', 'interetatique', d.isoformat(), None, f'test {i}', False, ('IN', 'PK'))
                   for i, d in enumerate(days))
    rising = _series(jumps=set(days), size=0.04)
    prices = cc.ChannelPrices({'GC=F': rising, 'ACWI': rising, 'USDINR=X': rising, 'USDPKR=X': _series()})
    out = cc.run(prices, events=events, wars=())
    by = {(c['channel'], c['symbol']): c for c in out['interetatique']['cells']}
    assert by[('or', 'GC=F')]['status'] == 'soutenue' and by[('or', 'GC=F')]['median'] > 0   # hausse attendue
    assert by[('actions_mondiales', 'ACWI')]['status'] == 'non soutenue'                       # baisse attendue
    assert by[('change_pays', 'USDINR=X')]['status'] == 'soutenue'
    assert by[('change_pays', 'USDPKR=X')]['status'] == 'non soutenue'                         # plat
    assert by[('petrole', 'BZ=F')]['n'] == 0 and by[('petrole', 'BZ=F')]['status'] == 'insuffisante'   # série absente
    assert out['interetatique']['supported'] == 2
    assert by[('or', 'GC=F')]['extinction']['median_5'] > 0


def test_the_dollar_is_published_on_both_sides_without_status():
    days = _shock_days()
    events = tuple(Event(None, 'interetatique', 'interetatique', d.isoformat(), None, f't{i}', False, ('CN', 'TW'))
                   for i, d in enumerate(days))
    prices = cc.ChannelPrices({'DX-Y.NYB': _series(jumps=set(days), size=0.04)})
    out = cc.run(prices, events=events, wars=())
    dollar = next(c for c in out['interetatique']['cells'] if c['channel'] == 'dollar')
    assert dollar['status'] == 'publié, hors usage' and dollar['null_support'] is None


def test_confusions_and_the_crimea_variant_stay_out_of_the_main_reading():
    days = _shock_days()
    events = tuple(Event(None, 'interetatique', 'interetatique', d.isoformat(), None, f't{i}', i == 0, ('IN', 'PK'))
                   for i, d in enumerate(days))
    wars = (cc.War('2019-02-27', None, 'Europe/Simferopol', 'Prise du parlement (test)', ('RU', 'UA')),
            cc.War('2019-03-01', None, 'Europe/Moscow', 'Variante (test)', ('RU', 'UA'), variant=True))
    prices = cc.ChannelPrices({'GC=F': _series(jumps=set(days), size=0.04)})
    out = cc.run(prices, events=events, wars=wars)
    main = next(c for c in out['interetatique']['cells'] if c['channel'] == 'or')
    with_conf = next(c for c in out['interetatique']['variants']['avec_confusion'] if c['channel'] == 'or')
    assert main['n'] == 5 and with_conf['n'] == 6
    war_main = next(c for c in out['guerre']['cells'] if c['channel'] == 'or')
    war_var = next(c for c in out['guerre']['variants']['crimee_01_03'] if c['channel'] == 'or')
    assert war_main['n'] == 1 and war_var['n'] == 1                          # une Crimée, jamais les deux


def test_the_list_of_wars_is_the_one_of_the_protocol():
    assert len(cc.WARS) == 16 and sum(w.variant for w in cc.WARS) == 1
    assert cc.WARS[0].day == '2003-03-20' and cc.WARS[-1].day == '2026-02-28'
    assert len([s for s in cc.shocks() if s.group == 'interetatique']) == 32


def test_a_full_run_on_random_series_completes():
    rng = random.Random(4)
    closes = {}
    for symbol in cc.CLOSES:
        level, series = 100.0, []
        for d in _days(date(2000, 1, 3), date(2026, 11, 13)):
            level *= 1 + rng.gauss(0, 0.01)
            series.append((d, level))
        closes[symbol] = series
    out = cc.run(cc.ChannelPrices(closes))
    assert set(cc.summary(out)) >= {'interetatique', 'guerre', 'ensemble', 'extinction', 'series_errors'}
    assert out['series_errors'] == {}
