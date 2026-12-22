"""
Signaux faibles de l'Investo-Meter, sans valeur fabriquée (décisions de l'auteur du 29/11/2026, addenda 127 et 128).

Addendum 127 : « défauts jugés graves, puisqu'ils faussent complètement les résultats, et sont contraires au sérieux des
données ». Le panneau comptait des articles sur 3 jours, et publiait des valeurs fabriquées :
- une variation de +100 % sans base ;
- des comptes de 0 quand la base manquait ;
- « 1 article » et ±1 pour les signaux structurels ;
- une source structurelle en échec se taisait.

Addendum 128 : « On va fonder le panneau sur ce module » (le module des signaux faibles). La part de chaque secteur dans la
presse, son écart et son niveau sont ceux du module (`weak_signals:status`), jamais calculés par l'Investo-Meter. Le
briefing quotidien, que le dossier du Trade-Bot reprend, les cite tels quels.

Doublures : le Redis (état publié par le module) et le connecteur BRI. Ces tests prouvent la logique, pas les données
réelles : commande de contrôle de l'addendum 128.
"""

import json

from Flask.modules.investo_meter.service import InvestoMeterService


class _Redis:
    def __init__(self, store=None):
        self.store = dict(store or {})

    def get(self, key):
        return json.dumps(self.store[key]) if key in self.store else None

    def setex(self, key, ttl, value):
        self.store[key] = json.loads(value) if isinstance(value, str) else value


class _Bis:
    def __init__(self, gap=None, reer=None, fail=False):
        self.gap, self.reer, self.fail = gap, reer, fail

    def get_credit_gap(self, iso2):
        if self.fail:
            raise RuntimeError('BRI injoignable')
        return {'latest_value': self.gap} if self.gap is not None else None

    def get_reer(self, iso2):
        if self.fail:
            raise RuntimeError('BRI injoignable')
        return {'latest_value': self.reer} if self.reer is not None else None


def _status(*rows, generated_at='2026-11-29T12:00:00+00:00'):
    return {'generated_at': generated_at, 'series': [dict(r) for r in rows]}


def _row(sector, **kw):
    row = {'metric': 'med.sector_share', 'subject': f'sector:{sector}', 'days': 40, 'last_day': '2026-11-29',
           'status': 'ok', 'level': 'none', 'n': 28, 'needed': 14, 'direction': None, 'z': 0.4, 'percentile': 0.6,
           'raw': 4.2}
    row.update(kw)
    return row


def _service(status=None, bis=None):
    svc = InvestoMeterService.__new__(InvestoMeterService)
    svc._redis = _Redis({'weak_signals:status': status} if status is not None else {})
    svc.ctx = type('Ctx', (), {'db_manager': None})()
    svc._get_bis_connector = lambda: bis
    return svc


def _sector(signals, sector):
    return next(s for s in signals if s['sector'] == sector and not s.get('structural'))


def test_the_panel_reads_the_weak_signals_module_and_computes_nothing():
    status = _status(_row('energy', z=3.9, level='active', direction='up', raw=6.8))
    energy = _sector(_service(status, _Bis()).get_weak_signals(force=True), 'energy')
    assert (energy['share'], energy['z'], energy['level'], energy['direction'], energy['status']) == (
        6.8, 3.9, 'active', 'up', 'ok')                                # avant : un compte d'articles et ses seuils
    assert 'count' not in energy and 'trend' not in energy


def test_a_series_in_construction_keeps_its_status():
    status = _status(_row('semi', status='building', level='none', z=None, n=5, needed=14, raw=2.0))
    semi = _sector(_service(status, _Bis()).get_weak_signals(force=True), 'semi')
    assert (semi['status'], semi['z'], semi['n'], semi['needed']) == ('building', None, 5, 14)


def test_an_unpublished_module_says_so_and_gives_no_value():
    signals = _service(None, _Bis()).get_weak_signals(force=True)
    press = [s for s in signals if not s.get('structural')]
    assert press and all(s['share'] is None and s['z'] is None and s.get('error') for s in press)   # avant : comptes à 0


def test_a_sector_the_module_does_not_measure_says_so():
    metals = _sector(_service(_status(_row('energy')), _Bis()).get_weak_signals(force=True), 'metals')
    assert metals['share'] is None and 'non mesuré' in metals['error']


def test_a_structural_signal_has_a_value_not_a_fake_count_or_trend():
    signals = _service(_status(), _Bis(gap=12.3)).get_weak_signals(force=True)
    gap = next(s for s in signals if s.get('structural') and s['title'].startswith('Credit gap'))
    assert gap['count'] is None and gap['trend'] is None            # avant : 1 article, tendance +1
    assert gap['value'] == 12.3 and gap['direction'] == 'up'


def test_a_failing_structural_source_says_so():
    signals = _service(_status(), _Bis(fail=True)).get_weak_signals(force=True)
    failures = [s for s in signals if s.get('structural') and s.get('error')]
    assert {s['title'] for s in failures} >= {'Credit gap BRI', 'REER BRI'}    # avant : rien, en silence


def test_the_daily_briefing_cites_the_module_as_it_is():
    svc = _service(_status(_row('energy', z=2.7, level='watch', direction='up', raw=6.1)), _Bis(gap=16.0))
    svc.get_weak_signals(force=True)
    context = ' '.join(svc._insight_context())
    assert 'part 6.10 %' in context and 'ecart +2.7' in context and 'a surveiller' in context
    assert '+100' not in context and '1 articles' not in context    # avant : « (60 articles, +100 %) », « 1 articles »
