"""
Étude d'événements, défense et crises politiques (addendum 85) : la mesure et la règle de décision, sur des séries
synthétiques. Ce sont des doublures : elles prouvent le calcul, pas le résultat, qui se lit sur le serveur
(`python -m Flask.modules.archive.event_study`, archive `series_archive`). Module nouveau : aucun ancien comportement
à faire échouer ; les tests vérifient la réponse à une entrée réelle, absente ou insuffisante.
"""

from datetime import date, timedelta

from Flask.modules.archive import event_study as es


def _sessions(start=date(2004, 1, 2), n=900):
    days, d = [], start
    while len(days) < n:
        if d.weekday() < 5:
            days.append(d)
        d += timedelta(days=1)
    return days


DAYS = _sessions()


def _flat(value=100.0, days=DAYS):
    return [(d, value) for d in days]


def _with_moves(moves, days=DAYS, value=100.0):
    """Série plate, avec des sauts à des séances données : {séance: variation en %}."""
    out, price = [], value
    for d in days:
        price *= 1 + moves.get(d, 0) / 100
        out.append((d, price))
    return out


def _events(starts, group='crise'):
    return tuple((d.isoformat(), d.isoformat(), group, f'crise {i}', 'test') for i, d in enumerate(starts))


STARTS = [DAYS[100 + 60 * i] for i in range(8)]


def test_a_window_runs_from_the_last_close_before_session_0_to_session_k():
    prices = es.Prices({'^GSPC': _with_moves({DAYS[50]: -2.0, DAYS[52]: -1.0})})
    assert prices.window('^GSPC', DAYS[50], 1) == (-2.0, None)
    assert round(prices.window('^GSPC', DAYS[50], 5)[0], 2) == -2.98
    assert prices.window('^GSPC', DAYS[0], 1) == (None, 'aucune clôture avant la séance 0')
    assert prices.window('^GSPC', DAYS[-2], 5)[0] is None


def test_defence_is_ita_when_it_exists_and_lmt_noc_before():
    late = DAYS[400:]
    prices = es.Prices({'ITA': _flat(days=late), 'LMT': _with_moves({DAYS[200]: 2.0}), 'NOC': _flat()})
    assert es.defence_return(prices, DAYS[200], 1) == (1.0, 'LMT+NOC')        # avant ITA
    assert es.defence_return(prices, DAYS[500], 1) == (0.0, 'ITA')            # un vrai zéro mesuré (série plate)
    assert es.defence_return(es.Prices({'LMT': _flat()}), DAYS[200], 1) == (None, 'absent')   # NOC manquant


def _market_and_defence(defence_share):
    """Chaque crise : le marché perd 3 % ; la défense perd `defence_share` de cette baisse."""
    mkt = _with_moves({d: -3.0 for d in STARTS})
    dfc = _with_moves({d: -3.0 * defence_share for d in STARTS})
    return es.Prices({'^GSPC': mkt, 'LMT': dfc, 'NOC': dfc})


def test_when_defence_falls_less_than_the_market_part_of_the_crisis_becomes_ignorance():
    out = es.run(_market_and_defence(0.4), _events(STARTS))
    decision = out['decision']
    assert decision['change'] and decision['market_down'] == 8
    assert decision['f'] == 0.6                                              # 1 - (-1,2) / (-3)
    assert decision['f_interval'][0] <= 0.6 <= decision['f_interval'][1]


def test_when_defence_falls_like_the_market_nothing_changes():
    decision = es.run(_market_and_defence(1.0), _events(STARTS))['decision']
    assert decision['change'] is False and decision['f'] is None
    assert decision['reason'] == "l'écart médian ne dépasse pas le 75e centile du placebo"


def test_when_the_market_does_not_fall_in_most_crises_nothing_changes():
    prices = es.Prices({'^GSPC': _with_moves({d: 1.0 for d in STARTS}), 'LMT': _flat(), 'NOC': _flat()})
    decision = es.run(prices, _events(STARTS))['decision']
    assert decision['change'] is False and decision['reason'] == 'le marché ne baisse pas dans la majorité des crises'


def test_the_present_case_and_the_midterms_are_measured_but_never_estimated():
    events = _events(STARTS) + _events([DAYS[700]], 'mi_mandat') + _events([DAYS[760]], 'cas_present') \
        + _events([DAYS[820]], 'courte')
    out = es.run(_market_and_defence(0.4), events)
    assert out['decision']['n_crises'] == 8
    assert {e['group'] for e in out['events']} == {'crise', 'mi_mandat', 'cas_present'}   # « courte » : comptée seule


def test_missing_series_give_absent_measures_with_their_reason_never_zero():
    out = es.run(es.Prices({}, errors={'^GSPC': 'RuntimeError: DATABASE_URL absent'}), _events(STARTS))
    w = out['events'][0]['windows'][5]
    assert w['market'] is None and w['gap'] is None and w['absent'].startswith('RuntimeError')
    assert out['decision'] == dict(out['decision'], f=None, change=False, reason='mesures insuffisantes')


def test_the_protocol_list_is_the_one_the_author_validated():
    groups = [e[2] for e in es.EVENTS]
    assert groups.count('crise') == 15 and groups.count('mi_mandat') == 3 and groups.count('cas_present') == 1
    assert es.lapse_count()[2018] == 3 and es.lapse_count()[2026] == 2
