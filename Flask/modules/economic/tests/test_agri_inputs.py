"""
Intrants agricoles (canal d'intrants d'OMEGA, décisions de l'auteur du 24/10/2026) : lecture des prix mensuels en
écarts-types de leur propre histoire, des valeurs annuelles en tranches et en intervalles, et honnêteté des sources.

Les extraits viennent des réponses réelles des sources, interrogées le 24/10/2026 (Pink Sheet de la Banque mondiale,
BDM de l'INSEE, agridata, API de la Banque mondiale). Les sessions HTTP sont des doublures : elles prouvent la logique,
pas les données du serveur (commande de contrôle dans la PR).
"""

import json

import pytest

from Flask.modules.economic import agri_inputs as ai


# ── Lectures ─────────────────────────────────────────────────────────────

def _monthly(values, start=(2015, 1)):
    y, m = start
    out = []
    for v in values:
        out.append((f'{y}-{m:02d}', v))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def test_a_price_is_read_against_its_own_history():
    calm = [100.0 * (1.01 if i % 2 else 0.99) for i in range(60)]
    shock = calm + [calm[-1] * 1.10, calm[-1] * 1.25, calm[-1] * 1.40]
    r = ai.price_reading(_monthly(shock))
    assert r['change_3m'] == 0.4 and r['z_3m'] > 3 and r['level_rank'] == 1.0
    assert ai.price_reading(_monthly(calm))['z_3m'] < 1


def test_a_missing_month_is_left_out_never_filled():
    r = ai.price_reading(_monthly([100.0, None, 110.0, 'nd', 120.0]))
    assert r['value'] == 120.0 and r['history_months'] == 3
    assert r['change_3m'] is None and r['z_3m'] is None          # moins de 4 mois publiés : pas de variation sur 3 mois
    assert ai.price_reading(_monthly([None, None])) is None


def test_a_short_history_gives_no_standard_deviation():
    r = ai.price_reading(_monthly([100.0 + i for i in range(20)]))
    assert r['change_3m'] is not None and r['z_3m'] is None


# Banque mondiale, AG.CON.FERT.PT.ZS, États-Unis 2010-2024 (relevé du 24/10/2026)
US_DEPENDENCE = [(2010, 128.711119197104), (2011, 131.050211207123), (2012, 133.628067032617),
                 (2013, 127.151938021705), (2014, 121.210459071377), (2015, 123.11560448964),
                 (2016, 117.267971828234), (2017, 110.404234003059), (2018, 109.30406593347),
                 (2019, 104.671619953788), (2020, 106.612565636333), (2021, 110.002613535155),
                 (2022, 100.791156267608), (2023, 100.791156267608), (2024, 100.791156267608)]


def test_a_carried_forward_value_widens_the_interval_and_says_so():
    r = ai.annual_reading(US_DEPENDENCE)
    assert r['carried_forward'] is True and r['year'] == 2024
    assert (r['low'], r['high']) == (100.79, 110.0)                # cinq ans au lieu de trois
    assert r['band'] == 'bas'                                      # dans l'histoire des États-Unis


def test_an_annual_value_is_a_band_and_an_interval_not_a_point():
    fr = [(2020, 567.44), (2021, 600.0), (2022, 567.439018153925), (2023, 844.414254047155),
          (2024, 988.689761716339), (2015, 400.0), (2016, 410.0)]
    r = ai.annual_reading(fr)
    assert (r['low'], r['high'], r['carried_forward']) == (567.44, 988.69, False)
    assert r['band'] == 'haut'
    assert ai.annual_reading([(2024, None)]) is None
    assert ai.annual_reading([(2023, 1.0), (2024, 2.0)])['band'] is None   # trop peu d'années pour une tranche


# ── Analyse des réponses ─────────────────────────────────────────────────

def _pink_rows():
    """Structure de la feuille « Monthly Prices » (en-tête ligne 5, unités, mois « AAAAMmm », « … » absent)."""
    head = [None] * 62
    for j, label in {7: 'Natural gas, US', 8: 'Natural gas, Europe', 10: 'Natural gas index', 24: 'Soybeans',
                     30: 'Maize', 32: 'Rice, Thai 5% ', 37: 'Wheat, US HRW', 58: 'DAP', 59: 'TSP', 60: 'Urea ',
                     61: 'Potassium chloride **'}.items():
        head[j] = label
    units = [None] * 62
    row = [None] * 62
    row[0], row[8], row[60], row[61], row[37] = '2026M09', 25.42, 407.5, 367.5, 347
    old = [None] * 62
    old[0], old[8], old[60] = '1960M01', 0.14, '…'
    return [('World Bank Commodity Price Data',), (None,), (None,), (None,), tuple(head), tuple(units), tuple(old),
            tuple(row)]


def test_the_pink_sheet_columns_are_found_by_name():
    out = ai.parse_pink_sheet_rows(_pink_rows())
    assert out['gas_eu'] == [('1960-01', 0.14), ('2026-09', 25.42)]
    assert out['urea'] == [('1960-01', None), ('2026-09', 407.5)]          # « … » : absent
    assert out['potash'][-1] == ('2026-09', 367.5) and out['wheat'][-1] == ('2026-09', 347.0)
    assert set(out) == {'gas_us', 'gas_eu', 'soybean', 'maize', 'rice', 'wheat', 'dap', 'tsp', 'urea', 'potash'}


INSEE_XML = ('<message:DataSet><Series IDBANK="010777313" FREQ="M" TITLE_FR="IPAMPA - Carburants">'
             '<Obs TIME_PERIOD="2026-08" OBS_VALUE="249.1" OBS_STATUS="A"/>'
             '<Obs TIME_PERIOD="2026-07" OBS_VALUE="230.7" OBS_STATUS="A"/></Series>'
             '<Series IDBANK="010777330" FREQ="M"><Obs TIME_PERIOD="2024-10" OBS_VALUE="NaN" OBS_STATUS="O"/>'
             '</Series></message:DataSet>')


def test_insee_series_keep_their_identifier_and_nan_is_absent():
    out = ai.parse_insee_sdmx(INSEE_XML)
    assert out['010777313'] == [('2026-08', 249.1), ('2026-07', 230.7)]
    assert out['010777330'] == [('2024-10', None)]


def test_agridata_keeps_the_eu_aggregate():
    rows = [{'year': 2026, 'quarter': 'Q3', 'month': 'Sep', 'memberStateName': 'European Commission',
             'product': 'N (Nitrogen)', 'price': 469.0, 'unit': '€/tonne'},
            {'year': 2026, 'month': 'Aug', 'memberStateName': 'European Commission', 'product': 'K (Potash)',
             'price': 364.0},
            {'year': 2026, 'month': 'Aug', 'memberStateName': 'France', 'product': 'K (Potash)', 'price': 1.0}]
    assert ai.parse_agridata(rows) == {'nitrogen': [('2026-09', 469.0)], 'potash': [('2026-08', 364.0)]}


def test_an_unreadable_world_bank_answer_fails_loudly():
    with pytest.raises(ValueError):
        ai.parse_world_bank([{'message': [{'id': '120', 'value': 'Invalid value'}]}])
    by_country, updated = ai.parse_world_bank([{'lastupdated': '2026-10-08'}, [
        {'country': {'id': 'US'}, 'date': '2024', 'value': 100.79}, {'country': {'id': 'US'}, 'date': '2023',
                                                                     'value': None}]])
    assert by_country == {'US': [(2024, 100.79), (2023, None)]} and updated == '2026-10-08'


# ── Collecte : une source en échec le dit ────────────────────────────────

class _Resp:
    def __init__(self, status=200, text='', content=b'', payload=None):
        self.status_code, self.text, self.content, self._payload = status, text, content, payload

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f'HTTP {self.status_code}')


class _Session:
    """Pink Sheet en panne (521) ; INSEE, agridata et Banque mondiale répondent."""

    def get(self, url, timeout=None):
        if 'worldbank.org/en/research' in url:
            return _Resp(521)
        if 'bdm.insee.fr' in url:
            return _Resp(text=INSEE_XML)
        if 'agrifood' in url:
            return _Resp(payload=[{'year': 2026, 'month': 'Sep', 'memberStateName': 'European Commission',
                                   'product': 'N (Nitrogen)', 'price': 469.0}])
        if 'api.worldbank.org' in url:
            return _Resp(payload=[{'lastupdated': '2026-10-08'},
                                  [{'country': {'id': 'US'}, 'date': str(y), 'value': v} for y, v in US_DEPENDENCE]])
        return _Resp(404)


def test_a_failing_source_says_so_and_keeps_only_its_previous_reading():
    previous = {'computed_at': '2026-10-23T05:23:00Z', 'prices': {'urea': {'period': '2026-08', 'value': 390.0}}}
    out = ai.build_inputs(_Session(), previous=previous)
    assert out['sources']['pink_sheet']['status'] == 'echec' and '521' in out['sources']['pink_sheet']['error']
    assert out['sources']['pink_sheet']['carried_from'] == '2026-10-23T05:23:00Z'
    assert out['prices'] == {'urea': {'period': '2026-08', 'value': 390.0}}     # la veille, datée ; rien d'autre
    assert out['sources']['ipampa']['status'] == 'ok' and out['france_ipampa']['fuel']['value'] == 249.1
    assert out['countries']['US']['import_dependence']['carried_forward'] is True


def test_without_a_previous_reading_a_failed_source_stays_empty():
    out = ai.build_inputs(_Session())
    assert out['prices'] == {} and 'carried_from' not in out['sources']['pink_sheet']


class _Redis:
    def __init__(self):
        self.data = {}

    def get(self, k):
        return self.data.get(k)

    def setex(self, k, ttl, v):
        self.data[k] = v


def test_the_task_writes_nothing_when_every_source_fails(monkeypatch):
    import requests
    from Flask.tasks import agri_inputs_tasks as t

    class _Down:
        headers = {}

        def get(self, url, timeout=None):
            return _Resp(503)

    rc = _Redis()
    monkeypatch.setattr(t, 'redis_conn', lambda: rc)
    monkeypatch.setattr(requests, 'Session', _Down)
    result = t.collect_agri_inputs.run()
    assert result['success'] is False and rc.data == {}
    monkeypatch.setattr(requests, 'Session', lambda: type('S', (_Session,), {'headers': {}})())
    result = t.collect_agri_inputs.run()
    assert result['success'] is True
    stored = json.loads(rc.data[ai.REDIS_KEY])
    assert stored['sources']['pink_sheet']['status'] == 'echec'


def test_the_workbook_is_read_from_its_monthly_prices_sheet():
    import io
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Monthly Prices'
    for row in _pink_rows():
        ws.append(list(row))
    buf = io.BytesIO()
    wb.save(buf)
    assert ai.parse_pink_sheet(buf.getvalue())['urea'][-1] == ('2026-09', 407.5)
