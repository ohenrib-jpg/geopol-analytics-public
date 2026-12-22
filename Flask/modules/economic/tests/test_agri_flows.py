"""
Flux d'engrais par bloc (canal d'intrants d'OMEGA, PR B) : part de la Russie et de la Biélorussie par importateur,
intervalle des plateformes de réexportation (Belgique, Pays-Bas), comparaison des blocs sur un panel constant, et
honnêteté de la collecte.

Les valeurs viennent des réponses réelles de COMTRADE (aperçu public, interrogé le 25/10/2026) : engrais potassiques
(SH 3104) et azotés (3102) importés par la France, la Belgique, les Pays-Bas et le Brésil en 2021 et 2025. Le
connecteur est doublé : les tests prouvent la logique, pas les données du serveur (commande de contrôle dans la PR).
"""

import json

import pytest

from Flask.modules.economic import agri_flows as af
from Flask.modules.economic.connectors.comtrade import ComtradeConnector

# (année, déclarant, SH, partenaire, valeur USD, poids net kg, poids estimé) — partenaires : 0 Monde, 643 Russie,
# 112 Biélorussie, 56 Belgique, 528 Pays-Bas, 156 Chine
REAL = [
    (2021, 56, '3104', 0, 507320508.602, None, False), (2021, 56, '3104', 112, 96188912.062, 282262700.0, False),
    (2021, 56, '3104', 156, 148846.39, 231170.8, False), (2021, 56, '3104', 528, 25303667.116, 84447470.0, False),
    (2021, 56, '3104', 643, 39693335.842, 101745000.0, False),
    (2021, 528, '3104', 0, 190483080.345, 657040276.0, False), (2021, 528, '3104', 56, 41465147.285, 95975540.0, False),
    (2021, 528, '3104', 112, 6122937.773, 24183600.0, False), (2021, 528, '3104', 643, 1386596.247, 3491670.0, False),
    (2021, 251, '3104', 0, 269418625.763, 831007386.45, True),
    (2021, 251, '3104', 56, 46620056.467, 121300870.0, False),
    (2021, 251, '3104', 112, 1885903.325, 6255425.0, False), (2021, 251, '3104', 156, 131056.493, 240517.0, False),
    (2021, 251, '3104', 528, 2466572.192, 5770951.0, False), (2021, 251, '3104', 643, 22189499.279, 65585070.0, False),
    (2021, 76, '3104', 0, 4752430483.0, 13175347271.505, True), (2021, 76, '3104', 56, 11193591.0, 21176920.0, False),
    (2021, 76, '3104', 112, 595824378.0, 2390096790.0, False),
    (2021, 76, '3104', 643, 1500368411.0, 3607888688.0, False),
    (2025, 56, '3104', 0, 409596763.124, None, False), (2025, 56, '3104', 528, 16791549.302, 46872173.06, False),
    (2025, 56, '3104', 643, 4347666.913, 13316394.0, False),
    (2025, 528, '3104', 0, 197601930.797, 587583485.0, False), (2025, 528, '3104', 56, 33163291.811, 56438537.0, False),
    (2025, 528, '3104', 643, 272753.068, 624784.0, False),
    (2025, 251, '3104', 0, 246453393.013, None, False), (2025, 251, '3104', 56, 33688958.376, 71576652.0, False),
    (2025, 251, '3104', 528, 2304279.937, 2957570.0, False), (2025, 251, '3104', 643, 9125120.452, 26026883.0, False),
    (2025, 76, '3104', 0, 4668714769.0, None, False), (2025, 76, '3104', 56, 9518926.0, 15130000.0, False),
    (2025, 76, '3104', 112, 3193007.0, 10300000.0, False), (2025, 76, '3104', 643, 2050884141.0, 6195923832.0, False),
]


def _records(rows=REAL):
    """Lignes au format de l'API (champs utiles de la réponse réelle)."""
    return [{'refYear': y, 'period': str(y), 'reporterCode': rep, 'flowCode': 'M', 'cmdCode': hs, 'partnerCode': p,
             'partner2Code': 0, 'primaryValue': v, 'netWgt': w, 'isNetWgtEstimated': est} for y, rep, hs, p, v, w, est
            in rows]


class _Connector(ComtradeConnector):
    """Vrai connecteur, appel HTTP doublé : renvoie les lignes réelles et retient les paramètres envoyés."""

    def __init__(self, rows=REAL, fail_for=(), fail_all=False, monthly=(), fail_monthly=False):
        super().__init__(config={'api_keys': ['test']})
        self.rows, self.fail_for, self.fail_all, self.sent = rows, set(fail_for), fail_all, []
        self.monthly, self.fail_monthly, self.sent_monthly = monthly, fail_monthly, []

    def _request(self, params, label, freq='A'):
        codes = params['reporterCode'].split(',')
        if freq == 'M':
            self.sent_monthly.append(params)
            if self.fail_monthly:
                return None, {'success': False, 'error_type': 'rate_limit', 'error': 'Quota epuise (403)'}
            periods = params['period'].split(',')
            return {'data': [{'period': ym, 'refYear': int(ym[:4]), 'reporterCode': rep, 'flowCode': 'M',
                              'cmdCode': hs, 'partnerCode': p, 'primaryValue': v, 'netWgt': None}
                             for ym, rep, hs, p, v in self.monthly if str(rep) in codes and ym in periods]}, None
        self.sent.append(params)
        if self.fail_all or set(codes) & self.fail_for:
            return None, {'success': False, 'error_type': 'rate_limit', 'error': 'Quota epuise (403)'}
        return {'data': [r for r in _records(self.rows) if str(r['reporterCode']) in codes]}, None

    def db_cache_get(self, key, max_age_s):
        return None


# ── Connecteur : tous les partenaires, jamais une réponse tronquée ───────

def test_the_connector_keeps_every_partner_and_the_world_row():
    c = _Connector()
    resp = c.get_partner_series(['FR'], ['3104'], [2021, 2025])
    assert resp['success'] is True and 'partnerCode' not in c.sent[0] and c.sent[0]['period'] == '2021,2025'
    fr = resp['values']['251']['3104']
    assert set(fr['2021']) == {'0', '56', '112', '156', '528', '643'}
    assert fr['2021']['643'] == {'value_usd': 22189499.279, 'net_wgt_kg': 65585070.0, 'wgt_estimated': False}
    assert fr['2025']['0']['net_wgt_kg'] is None                      # poids non déclaré : absent, pas zéro


def test_a_truncated_answer_is_a_failure(monkeypatch):
    c = _Connector()
    monkeypatch.setattr(ComtradeConnector, 'PARTNER_MAX_RECORDS', 3)
    resp = c.get_partner_series(['FR'], ['3104'], [2021])
    assert resp['success'] is False and resp['error_type'] == 'truncated'


# ── Lectures ─────────────────────────────────────────────────────────────

def _values(rows=REAL):
    return _Connector(rows).get_partner_series(['FR', 'BE', 'NL', 'BR'], ['3104'], [2021, 2025])['values']


def test_french_potash_through_belgium_is_an_interval():
    values = _values()
    hubs = af.hubs_from(values, [2021])[('3104', 2021)]
    r = af.importer_reading(values['251']['3104']['2021'], '251', hubs)
    assert r['share_ru'] == 0.0824 and r['share_by'] == 0.007
    assert r['share_rb'] == {'low': 0.0894, 'high': 0.2716, 'estimate': 0.1361}
    assert r['via_hubs']['BE'] == {'imports_usd': 46620056, 'hub_share_rb': 0.2678, 'cap_usd': 46620056}
    assert r['weight_t'] == 831007 and r['weight_estimated'] is True          # poids estimé par COMTRADE, signalé


def test_an_unread_hub_widens_the_interval_and_gives_no_estimate():
    values = _values()
    r = af.importer_reading(values['251']['3104']['2021'], '251', {'56': None, '528': None})
    assert r['share_rb']['low'] == 0.0894 and r['share_rb']['high'] == 0.2716     # ventes entières : plafond
    assert r['share_rb']['estimate'] is None


def test_belarusian_potash_reaches_brazil_as_russian():
    """Brésil : la part russe et biélorusse ne bouge pas (44 %), la Biélorussie disparaît au profit de la Russie."""
    values = _values()
    hubs = af.hubs_from(values, [2021, 2025])
    old = af.importer_reading(values['76']['3104']['2021'], '76', hubs[('3104', 2021)])
    new = af.importer_reading(values['76']['3104']['2025'], '76', hubs[('3104', 2025)])
    assert (old['share_ru'], old['share_by']) == (0.3157, 0.1254)
    assert (new['share_ru'], new['share_by']) == (0.4393, 0.0007)
    assert (old['share_rb']['low'], new['share_rb']['low']) == (0.4411, 0.44)


def test_a_bloc_is_compared_on_the_countries_declared_both_years():
    rows = [r for r in REAL if not (r[0] == 2025 and r[1] == 251)]            # France : 2025 non déclarée
    values = _values(rows)
    hubs = af.hubs_from(values, [2021, 2025])
    out = af.bloc_reading(values, {'FR': '251', 'BE': '56', 'NL': '528'}, [2021, 2025], hubs)
    agg = out['aggregate']['3104']
    assert agg['2025']['missing'] == ['FR'] and agg['2021']['missing'] == []
    change = out['change']['3104']
    assert (change['from'], change['to'], change['panel']) == (2021, 2025, ['BE', 'NL'])
    assert change['share_rb_from']['low'] == 0.2055 and change['share_rb_to']['low'] == 0.0076
    assert agg['2025']['weight_t'] is None                                   # la Belgique ne déclare pas le poids
    assert out['change']['3102'] is None and out['aggregate']['3102']['2021'] is None    # produit non déclaré


# ── Composition : noyaux disjoints, cercles signalés ─────────────────────

def test_cores_never_overlap_and_shared_circle_members_are_named():
    b = af.blocs()
    cores = [set(x['core']) | ({x['core_total']} if x['core_total'] else set()) for x in b.values()]
    assert all(not (cores[i] & cores[j]) for i in range(3) for j in range(i + 1, 3))
    assert len(b['eu']['core']) == 27 and b['eu']['core_total'] == 'EU27'
    partners = af.eu_partners()
    assert len(partners['partners']) == 84 and partners['retrieved'] == '2026-10-25'
    brazil = next(p for p in partners['partners'] if p['iso2'] == 'BR')
    assert brazil['status'] == 'Provisionally applied since 1 May 2026'           # Mercosur, accord intérimaire
    assert {'BR', 'EG', 'ZA'} <= set(b['eu']['circle']) and {'BR', 'EG', 'ZA'} <= set(b['brics']['core'])
    assert 'EU27' in b['us']['circle'] and 'JP' in b['us']['circle'] and len(b['us']['circle']) == 22


@pytest.mark.parametrize('iso', sorted({i for b in af.blocs().values() for i in b['core'] + b['circle']}
                                       - {'XK', 'LI'}))
def test_every_bloc_member_is_a_comtrade_reporter(iso):
    assert ComtradeConnector.reporter_code(iso)


# ── Noyau européen : l'UE des 27 d'un bloc, la prise de chaque membre ───

EU27_ROWS = [
    (2021, 97, '3104', 0, 1109823430.075, 3439690573.906, True),
    (2021, 97, '3104', 112, 326707503.59, 1013455140.0, False),
    (2021, 97, '3104', 643, 242399587.296, 759094915.0, False),
    (2025, 97, '3104', 0, 1112617546.52, None, False), (2025, 97, '3104', 643, 192327446.466, 567843523.981, True),
]


def _flows(rows=REAL + EU27_ROWS, **kw):
    from datetime import datetime
    c = _Connector(rows, **kw)
    return c, af.build_flows(c, now=datetime(2026, 10, 25))


def test_the_eu_core_is_read_as_one_without_counting_trade_between_members():
    c, out = _flows()
    core = out['blocs']['eu']['core']
    agg = core['aggregate']['3104']
    assert agg['2021']['total_of'] == 'EU27' and agg['2021']['share_rb'] == {'low': 0.5128, 'high': 0.5128}
    assert core['change']['3104']['share_rb_to'] == {'low': 0.1729, 'high': 0.1729}
    assert core['change_members']['3104']['panel'] == ['BE', 'FR', 'NL']          # les membres restent lus
    assert all(len(p['reporterCode'].split(',')) <= af.CHUNK for p in c.sent)


def test_each_member_take_of_russian_and_belarusian_potash():
    _, out = _flows()
    take = out['blocs']['eu']['core']['take_ratio']
    # 2021 : la Belgique a 135,9 des 167,5 M$ russes et biélorusses directs des trois membres, mais 482,0 des
    # 851,4 M$ de leurs importations hors UE (total moins les achats aux autres membres)
    assert take['BE']['3104']['2021'] == 1.433 and take['FR']['3104']['2021'] == 0.555
    assert take['NL']['3104']['2021'] == 0.256


def test_a_bloc_member_of_the_brics_core_is_flagged_in_the_eu_circle():
    _, out = _flows()
    assert out['blocs']['eu']['circle']['shared']['BR'] == 'brics'
    assert out['blocs']['us']['circle']['shared'] == {'EU27': 'eu'}
    assert out['blocs']['eu']['not_reporting'] == ['LI', 'XK']                # nommés, jamais estimés
    assert out['blocs']['eu']['failed'] == {} and out['blocs']['eu']['status'] == 'ok'
    brazil = out['blocs']['eu']['circle']['importers']['BR']['3104']['2025']
    assert brazil == out['blocs']['brics']['core']['importers']['BR']['3104']['2025']     # une seule lecture
    assert 'BR' not in (out['blocs']['eu']['circle']['aggregate_own']['3104']['2025'] or {}).get('reporters', [])


def test_a_country_read_for_one_bloc_costs_no_second_call():
    c, _ = _flows()
    sent = [code for p in c.sent for code in p['reporterCode'].split(',')]
    assert len(sent) == len(set(sent)) and sent.count('97') == 1


# ── Collecte : un bloc en échec le dit ───────────────────────────────────

def test_a_failing_bloc_says_so_and_keeps_only_its_previous_reading():
    previous = {'computed_at': '2026-10-19T05:41:00Z',
                'blocs': {'brics': {'status': 'ok', 'core': {'aggregate': {'3104': {'2021': {'total_usd': 1}}}}}}}
    from datetime import datetime
    c = _Connector(fail_for={'76'})
    out = af.build_flows(c, now=datetime(2026, 10, 25), previous=previous)
    assert c.sent[0]['reporterCode'].startswith('40,56,100')                  # plateformes (bloc européen) d'abord
    assert out['years'] == [2021, 2024, 2025]
    brics = out['blocs']['brics']
    assert brics['status'] == 'echec' and '403' in brics['error']
    assert brics['carried_from'] == '2026-10-19T05:41:00Z' and brics['core'] == previous['blocs']['brics']['core']
    eu = out['blocs']['eu']
    assert eu['core']['importers']['FR']['3104']['2021']['share_rb']['estimate'] == 0.1361
    assert eu['failed']['BR'] and 'BR' not in eu['circle']['importers']        # lot du Brésil en échec : nommé
    assert eu['status'] == 'partiel'


def test_without_a_previous_reading_a_failed_bloc_stays_empty():
    from datetime import datetime
    out = af.build_flows(_Connector(fail_for={'76'}), now=datetime(2026, 10, 25))
    assert 'core' not in out['blocs']['brics'] and 'carried_from' not in out['blocs']['brics']


class _Redis:
    def __init__(self):
        self.data = {}

    def get(self, k):
        return self.data.get(k)

    def setex(self, k, ttl, v):
        self.data[k] = v


def test_the_task_writes_nothing_when_every_bloc_fails(monkeypatch):
    from Flask.modules.economic.connectors import comtrade
    from Flask.tasks import agri_flows_tasks as t
    rc = _Redis()
    monkeypatch.setattr(t, 'redis_conn', lambda: rc)
    monkeypatch.setattr(t, '_economic_db', lambda: None)
    monkeypatch.setattr(comtrade, 'ComtradeConnector', lambda **k: _Connector(fail_all=True))
    result = t.collect_agri_flows.run()
    assert result['success'] is False and rc.data == {}
    monkeypatch.setattr(comtrade, 'ComtradeConnector', lambda **k: _Connector())
    result = t.collect_agri_flows.run()
    assert result['success'] is True
    stored = json.loads(rc.data[af.REDIS_KEY])
    assert stored['blocs']['eu']['core']['importers']['BE']['3104']['2021']['share_by'] == 0.1896


# ── Lecture mensuelle : les retournements que la moyenne annuelle écrase ─

# Aperçu public de COMTRADE, interrogé le 25/10/2026 (mois, déclarant, SH, partenaire, valeur USD) : France (251),
# UE des 27 (97), États-Unis (842), Brésil (76) ; partenaires 0 Monde, 643 Russie, 112 Biélorussie
MONTHLY = [
    ('202410', 251, '3102', 0, 144622494.776), ('202410', 251, '3102', 643, 16179641.184),
    ('202411', 251, '3102', 0, 149346124.769), ('202411', 251, '3102', 643, 12670663.554),
    ('202412', 251, '3102', 0, 120391494.646), ('202412', 251, '3102', 643, 12653173.407),
    ('202510', 251, '3102', 0, 259264472.169), ('202510', 251, '3102', 643, 1357512.479),
    ('202511', 251, '3102', 0, 240898923.581), ('202511', 251, '3102', 643, 839824.254),
    ('202512', 251, '3102', 0, 312358132.989), ('202512', 251, '3102', 643, 5145996.283),
    ('202410', 251, '3104', 0, 16511712.378), ('202410', 251, '3104', 643, 1054797.191),
    ('202411', 251, '3104', 0, 20078379.551), ('202411', 251, '3104', 643, 125224.145),
    ('202412', 251, '3104', 0, 9704112.598), ('202412', 251, '3104', 643, 26947.153),
    ('202510', 251, '3104', 0, 20828408.178), ('202510', 251, '3104', 643, 3106974.097),
    ('202511', 251, '3104', 0, 19982841.494), ('202512', 251, '3104', 0, 12307722.652),
    ('202410', 842, '3102', 0, 199643191.0), ('202410', 842, '3102', 643, 31011068.0),
    ('202411', 842, '3102', 0, 139678942.0), ('202411', 842, '3102', 643, 26447117.0),
    ('202412', 842, '3102', 0, 229517947.0), ('202412', 842, '3102', 643, 57307475.0),
    ('202510', 842, '3102', 0, 195730737.0), ('202510', 842, '3102', 643, 73594568.0),
    ('202511', 842, '3102', 0, 215824047.0), ('202511', 842, '3102', 643, 115692882.0),
    ('202512', 842, '3102', 0, 246572851.0), ('202512', 842, '3102', 643, 59389291.0),
    ('202410', 76, '3102', 0, 681457222.0), ('202410', 76, '3102', 643, 144663568.0),
    ('202411', 76, '3102', 0, 587152202.0), ('202411', 76, '3102', 643, 92302448.0),
    ('202412', 76, '3102', 0, 499505243.0), ('202412', 76, '3102', 643, 103440956.0),
    ('202510', 76, '3102', 0, 821355512.0), ('202510', 76, '3102', 643, 182330412.0),
    ('202511', 76, '3102', 0, 638490473.0), ('202511', 76, '3102', 643, 119220540.0),
    ('202512', 76, '3102', 0, 709672725.0), ('202512', 76, '3102', 643, 99180580.0),
    ('202506', 97, '3102', 0, 310494551.309), ('202506', 97, '3102', 643, 167078151.3),
    ('202506', 97, '3102', 112, 1615830.964),
    ('202507', 97, '3102', 0, 217301339.041), ('202507', 97, '3102', 643, 17736077.752),
    ('202507', 97, '3102', 112, 36841.592),
    ('202508', 97, '3102', 0, 217737989.599), ('202508', 97, '3102', 643, 20133627.142),
    ('202508', 97, '3102', 112, 19050.071),
    ('202510', 97, '3102', 0, 359173446.965), ('202510', 97, '3102', 643, 23958498.553),
    ('202511', 97, '3102', 0, 481941074.886), ('202511', 97, '3102', 643, 76246948.591),
    ('202512', 97, '3102', 0, 992268873.787), ('202512', 97, '3102', 643, 114501301.645),
    ('202605', 97, '3102', 0, 172819626.128), ('202605', 97, '3102', 643, 6946572.735),
    ('202605', 97, '3102', 112, 13379.097),
    # juin 2026 (déclaré : 106 792 023 $, dont 14 949 033 russes et 193 065 biélorusses) retiré : mois manquant simulé
    ('202607', 97, '3102', 0, 184223509.188), ('202607', 97, '3102', 643, 9931770.865),
    ('202608', 97, '3102', 0, 317784687.288), ('202608', 97, '3102', 643, 13143953.302),
]


def _monthly_out(**kw):
    from datetime import datetime
    c = _Connector(monthly=MONTHLY, **kw)
    return c, af.build_flows(c, now=datetime(2026, 10, 25))['monthly']


def test_the_window_is_the_24_months_before_the_current_one():
    from datetime import datetime
    months = af.month_window(datetime(2026, 10, 25))
    assert (months[0], months[-1], len(months)) == ('202410', '202609', 24)
    assert af.month_shift('202601', -1) == '202512'


def test_french_potash_from_russia_rises_at_the_end_of_2025():
    _, m = _monthly_out()
    fr = m['importers']['FR']
    assert fr['3104']['latest'] == '2025-12' and fr['3104']['lag_months'] == 10
    assert (fr['3104']['share_rb_3m'], fr['3104']['share_rb_3m_prev_year'], fr['3104']['delta_pts']) == \
        (0.0585, 0.0261, 3.2)
    assert (fr['3102']['share_rb_3m'], fr['3102']['share_rb_3m_prev_year'], fr['3102']['delta_pts']) == \
        (0.009, 0.1002, -9.1)
    assert fr['3104']['months']['2025-11'] == 0.0                # mois déclaré sans ligne russe : zéro mesuré


def test_american_nitrogen_from_russia_almost_doubles():
    _, m = _monthly_out()
    us = m['blocs']['us']['3102']
    assert (us['share_rb_3m'], us['share_rb_3m_prev_year'], us['delta_pts']) == (0.3779, 0.2018, 17.6)


def test_a_missing_month_is_named_and_estimated_beside_the_measure():
    _, m = _monthly_out()
    eu = m['blocs']['eu']['3102']
    assert eu['latest'] == '2026-08' and eu['share_rb_3m'] is None and eu['delta_pts'] is None   # jamais comblé
    assert eu['missing_months'] == ['2026-06']
    est = eu['share_rb_3m_estimated']
    assert (est['interpolated'], est['history_months'], est['class']) == ('2026-06', 7, 'estimée')
    # bornes : part et volume entre les 12 derniers mois déclarés (juin 2025 à 54,3 % fait la borne haute)
    assert (est['low'], est['high'], est['estimate']) == (0.0422, 0.3762, 0.0463)
    assert est['low'] <= 0.0628 <= est['high']               # part réelle juin-août 2026, avec juin déclaré
    assert eu['share_rb_3m_prev_year'] == 0.2771
    assert eu['delta_pts_estimated'] == {'low': -23.5, 'high': 9.9, 'estimate': -23.1}
    assert eu['months']['2026-07'] == 0.0539 and '2026-06' not in eu['months']


def test_no_estimate_without_both_neighbours_or_enough_history():
    cells = {ym: {'0': {'value_usd': 100.0}, '643': {'value_usd': 10.0}} for ym in
             ('202601', '202602', '202603', '202604', '202605', '202606', '202608')}
    assert af.estimated_window(cells, ['202606', '202607', '202608'])['interpolated'] == '2026-07'
    del cells['202606']
    assert af.estimated_window(cells, ['202606', '202607', '202608']) is None          # deux mois manquants
    cells['202609'] = cells['202608']
    assert af.estimated_window(cells, ['202607', '202608', '202609']) is None          # voisin (juin) absent
    few = {ym: cells[ym] for ym in ('202605', '202608')}
    assert af.estimated_window(few, ['202606', '202607', '202608']) is None             # histoire trop courte


def test_the_brics_monthly_aggregate_names_its_panel():
    _, m = _monthly_out()
    brics = m['blocs']['brics']['3102']
    assert brics['panel'] == ['BR'] and 'CN' in brics['missing']
    assert (brics['share_rb_3m'], brics['share_rb_3m_prev_year'], brics['delta_pts']) == (0.1847, 0.1925, -0.8)


def test_monthly_calls_ask_twelve_months_at_most():
    c, m = _monthly_out()
    assert m['status'] == 'ok' and m['window'] == ['2024-10', '2026-09']
    assert all(len(p['period'].split(',')) <= af.MONTHS_PER_CALL for p in c.sent_monthly)
    assert all(len(p['reporterCode'].split(',')) <= af.MONTHLY_CHUNK for p in c.sent_monthly)


def test_a_failed_monthly_reading_keeps_only_the_previous_one():
    from datetime import datetime
    previous = {'computed_at': '2026-10-19T05:41:00Z', 'monthly': {'status': 'ok', 'importers': {'FR': {}},
                                                                   'blocs': {}}}
    c = _Connector(monthly=MONTHLY, fail_monthly=True)
    out = af.build_flows(c, now=datetime(2026, 10, 25), previous=previous)
    assert out['monthly']['status'] == 'echec' and '403' in out['monthly']['error']
    assert out['monthly']['carried_from'] == '2026-10-19T05:41:00Z'
    assert out['blocs']['eu']['status'] == 'ok'                  # l'annuel n'en dépend pas


def test_a_lagging_member_does_not_freeze_the_bloc_window():
    """Serveur, 25/10/2026 : la Chine ne déclare ses mois que jusqu'à décembre 2024 ; le noyau BRICS disparaissait."""
    china = [('202312', 156, '3102', 0, 100.0), ('202311', 156, '3102', 0, 100.0), ('202310', 156, '3102', 0, 100.0),
             ('202412', 156, '3102', 0, 100.0), ('202411', 156, '3102', 0, 100.0), ('202410', 156, '3102', 0, 100.0)]
    from datetime import datetime
    c = _Connector(monthly=MONTHLY + china)
    m = af.build_flows(c, now=datetime(2026, 10, 25))['monthly']
    brics = m['blocs']['brics']['3102']
    assert brics['latest'] == '2025-12' and brics['panel'] == ['BR'] and brics['stale'] == {'CN': '2024-12'}
    assert 'CN' not in brics['missing'] and brics['share_rb_3m'] == 0.1847
