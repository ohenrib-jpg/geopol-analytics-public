"""
Points chauds : l'escalade pousse, pas le niveau ; séries ACLED par HDX HAPI (audit, addendum 79).

Relevé du 04/11/2026 (directions OMEGA de 21:30) : onze hausses de matières premières sur douze tirées de niveaux
de conflits stables, le niveau divisé par 100 inscrit comme une variation (Nigéria 83 : +0,834 au Brent chaque jour,
plus que l'actualité). Décision de l'auteur du 05/11/2026 : seul l'écart des morts du dernier mois à leur normale de
24 mois pousse, dans les deux sens ; le niveau reste un état (guerre sur le territoire).

Depuis le 2 ou 3 novembre, HDX refuse au serveur le téléchargement des fichiers ACLED (contrôle anti-robot) ; HAPI
répond (essai du serveur du 05/11 : Nigéria, Ukraine, Soudan, Yémen, Iran, Israël, Russie, États-Unis, France).

Sessions, séries et graphe sont des doublures : elles prouvent la logique, pas les séries réelles (commande de contrôle
dans la PR).
"""

from datetime import datetime

import pytest

from Flask.lib import omega_directions as od
from Flask.lib import omega_graph as og
from Flask.modules.investo_meter import conflict_index as ci

NOW = datetime(2026, 11, 5, 4, 0)
REF = (2026, 10)


def _series(last, normal=300):
    months = ci.months_back(REF, 30)
    out = {k: {'events': 30, 'fatalities': normal} for k in months}
    out[REF] = {'events': 30, 'fatalities': last}
    return out


def test_a_stable_war_is_no_escalation_a_surge_is_and_a_drop_is_a_de_escalation():
    assert abs(ci.escalation(_series(310), REF)['z']) < 1                # Nigéria au niveau habituel
    assert ci.escalation(_series(900), REF)['z'] >= 2                    # flambée du mois
    assert ci.escalation(_series(30), REF)['z'] <= -2                    # désescalade
    assert ci.escalation({REF: {'events': 1, 'fatalities': 9}}, REF) is None   # série trop courte : pas de mesure


def _index(**countries):
    return {'computed_at': '2026-11-05T03:50:00Z', 'reference_month': '2026-10', 'countries': countries}


NIGERIA = {'score': 83.0, 'lethal': 83.0, 'floor': 60.0, 'data_as_of': '2026-11-05T03:50:00'}


@pytest.mark.parametrize('z, push', [(0.4, 0.0), (3.6, 1.0), (-2.4, -0.8), (None, 0.0)])
def test_a_hotspot_pushes_by_its_escalation_not_by_its_level(z, push):
    # la désescalade tient ici deux mois de suite (z_previous), condition de l'addendum 81
    entry = dict(NIGERIA, escalation=None if z is None else {'z': z, 'month': '2026-10', 'z_previous': z})
    nodes, _ = og.hotspot_nodes(_index(NG=entry), {'NG': 'Nigéria'}, now=NOW)
    node = nodes[0]
    assert node['value'] == 0.83 and node['territory_war']             # le niveau reste un état
    assert node['delta'] == push                                       # avant : 0,83 quel que soit l'écart


def test_a_stable_nigerian_war_no_longer_lifts_brent_every_day():
    entry = dict(NIGERIA, escalation={'z': 0.4, 'month': '2026-10'})
    nodes, _ = og.hotspot_nodes(_index(NG=entry), {'NG': 'Nigéria'}, now=NOW)
    brent = {'BRENT': {'class': 'commodity', 'country_expo': ['NG']}}
    out = od.compute_directions({'nodes': nodes, 'links': []}, brent, regime={'signals': []}, refuge={})
    assert out['assets']['BRENT']['intelligence']['direction'] is None   # avant : « up », +0,83


# ── Séries par HAPI ──────────────────────────────────────────────────────────────────────────────────────────────────

class Resp:
    def __init__(self, status, data=None, text=''):
        self.status_code, self._data, self.text = status, data, text

    def json(self):
        return {'data': self._data}


class HapiSession:
    """Lignes de l'Ukraine relevées le 05/11/2026 : deux unités de niveau 1 à 0 mort, et les autres (ici deux) de niveau
    2, servies par pages de deux lignes ; puis la ressource HDX d'où elles viennent. `busy` : nombre de 429 d'abord."""
    def __init__(self, status=200, busy=0):
        self.status, self.busy, self.calls = status, busy, []
        self.rows = [{'reference_period_start': f'2026-{m:02d}-01T00:00:00', 'admin_level': lvl, 'events': 5,
                      'fatalities': f, 'resource_hdx_id': 'r1'}
                     for m, total in ((9, 3909), (10, 3746)) for lvl, f in ((1, 0), (1, 0), (2, total - 100), (2, 100))]

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params))
        if self.busy:
            self.busy -= 1
            return Resp(429, text='{"error":"Too Many Requests"}')
        if self.status != 200:
            return Resp(self.status, text='{"error":"Invalid app identifier"}')
        if 'metadata/resource' in url:
            return Resp(200, [{'name': 'political-violence-events-and-fatalities_as-of-2026-10-30.xlsx'}])
        start = params['offset']
        return Resp(200, self.rows[start:start + params['limit']])


@pytest.fixture
def fast(monkeypatch):
    from Flask.security_governance import acled_hapi_connector as hapi
    monkeypatch.setattr(hapi, 'PAGE_LIMIT', 2)
    monkeypatch.setattr(hapi, 'MIN_INTERVAL_SECONDS', 0, raising=False)
    monkeypatch.setattr(hapi, 'RETRY_DELAYS', (0, 0, 0), raising=False)
    return hapi


def test_hapi_pages_through_every_row_and_sums_every_admin_level(fast):
    session = HapiSession()
    conn = fast.ACLEDHAPIConnector('app', {'Ukraine': 'UKR'}, session=session, now=NOW)
    totals = conn.get_monthly_totals('Ukraine')
    assert totals[(2026, 9)]['fatalities'] == 3909                      # avant : 0 (deux lignes de niveau 1)
    assert totals[(2026, 10)] == {'events': 20, 'fatalities': 3746, 'fatalities_missing': 0}
    pages = [p['offset'] for u, p in session.calls if 'conflict-events' in u]
    assert pages == [0, 2, 4, 6, 8]                                    # le Nigéria dépassait les 10 000 lignes
    assert conn.served_by('Ukraine') == 'hapi' and conn.data_version('Ukraine') == '2026-10-30'


def test_hapi_waits_and_retries_after_too_many_requests(fast):
    conn = fast.ACLEDHAPIConnector('app', {'Ukraine': 'UKR'}, fallback=None, session=HapiSession(busy=2), now=NOW)
    assert conn.get_monthly_totals('Ukraine')[(2026, 9)]['fatalities'] == 3909   # avant : échec au premier 429
    assert conn.served_by('Ukraine') == 'hapi'


class CachedHDX:
    def get_monthly_totals(self, name, kind):
        return {(2026, 10): {'events': 3, 'fatalities': 12}}

    def data_as_of(self, name, kind):
        return '2026-11-02T05:02:00'


def test_a_hapi_failure_falls_back_on_the_files_and_says_so(fast):
    conn = fast.ACLEDHAPIConnector('app', {'Nigeria': 'NGA'}, fallback=CachedHDX(), session=HapiSession(403), now=NOW)
    assert conn.get_monthly_totals('Nigeria') == {(2026, 10): {'events': 3, 'fatalities': 12}}
    assert conn.served_by('Nigeria') == 'hdx' and conn.data_as_of('Nigeria') == '2026-11-02T05:02:00'
    assert conn.data_version('Nigeria') is None


def test_hapi_is_used_only_with_its_identifier(monkeypatch):
    from Flask.security_governance import acled_hapi_connector as hapi
    hdx = CachedHDX()
    monkeypatch.delenv('HDX_HAPI_APP_IDENTIFIER', raising=False)
    assert hapi.monthly_source(hdx) is hdx
    monkeypatch.setenv('HDX_HAPI_APP_IDENTIFIER', 'Z2VvcG9s')
    assert isinstance(hapi.monthly_source(hdx), hapi.ACLEDHAPIConnector)


# ── Exception de la défense (décision de l'auteur du 05/11/2026) ─────────────────────────────────────────────────────

def test_a_stable_war_still_sustains_defence_demand_and_nothing_else():
    entry = dict(NIGERIA, escalation={'z': 0.4, 'month': '2026-10'})
    nodes, _ = og.hotspot_nodes(_index(NG=entry), {'NG': 'Nigéria'}, now=NOW)
    new_nodes, links = og.conflict_demand_wiring(nodes)
    assets = {'GD': {'class': 'stock', 'sector': 'defense'}, 'BRENT': {'class': 'commodity', 'country_expo': ['NG']}}
    out = od.compute_directions({'nodes': nodes + new_nodes, 'links': links}, assets, regime={'signals': []},
                                refuge={})['assets']
    assert out['GD']['intelligence']['direction'] == 'up'              # avant (escalade seule) : aucun sens
    assert out['BRENT']['intelligence']['direction'] is None           # le niveau ne pousse que la défense


# ── Complétude du mois de référence (addendum 80) ────────────────────────────────────────────────────────────────────
# Le 05/11/2026, HAPI servait le fichier « as-of 2026-10-30 » : octobre y faisait 702 morts au Nigéria, contre 1 048
# dans le fichier national du 4 novembre. Un octobre partiel passait pour une désescalade (Myanmar -2,51, Mali -2,22).

class VersionedACLED:
    def __init__(self, data, version):
        self.data, self.version = data, version

    def get_monthly_totals(self, name, kind):
        return self.data[name][kind]

    def data_as_of(self, name, kind):
        return '2026-11-05T06:05:00'

    def data_version(self, name, kind):
        return self.version


class NoSession:
    def get(self, url, timeout=None):
        raise ConnectionError('hors ligne')


def _partial_october():
    months = ci.months_back(REF, 30)
    pv = {k: {'events': 30, 'fatalities': 1100 + (k[1] % 3) * 50} for k in months}
    pv[REF] = {'events': 20, 'fatalities': 702}                       # octobre partiel
    pv[(2026, 9)] = {'events': 30, 'fatalities': 936}
    return {'Nigeria': {'political_violence': pv, 'demonstration': {k: {'events': 5} for k in months}}}


def test_a_month_the_data_does_not_fully_cover_is_not_measured():
    index = ci.build_index(['NG'], VersionedACLED(_partial_october(), '2026-10-30'), NoSession(), now=NOW)
    esc = index['countries']['NG']['escalation']
    assert esc['month'] == '2026-09' and esc['data_version'] == '2026-10-30'   # avant : octobre partiel
    later = ci.build_index(['NG'], VersionedACLED(_partial_october(), '2026-11-08'), NoSession(), now=NOW)
    assert later['countries']['NG']['escalation']['month'] == '2026-10'   # une version postérieure de 7 jours
    assert ci.last_complete_month(REF, None) is None                    # sans version datée : rien


# ── Désescalade sur deux mois (décision de l'auteur du 05/11/2026, addendum 81) ──────────────────────────────────────
# Relevé du 05/11 : Burkina Faso, 30 morts en septembre contre une médiane de 338,5 (z -1,94), sous blackout
# médiatique ; une sous-déclaration ou l'accalmie d'un cessez-le-feu ne sont pas, seules, un apaisement.

@pytest.mark.parametrize('z, previous, push', [(-2.4, None, 0.0), (-2.4, -0.5, 0.0), (-2.4, -2.1, -0.8),
                                               (3.6, None, 1.0)])
def test_a_de_escalation_counts_only_when_it_holds_two_months(z, previous, push):
    entry = dict(NIGERIA, escalation={'z': z, 'month': '2026-09', 'z_previous': previous})
    nodes, _ = og.hotspot_nodes(_index(NG=entry), {'NG': 'Nigéria'}, now=NOW)
    assert nodes[0]['delta'] == push                                   # avant : -0,8 dès le premier mois


def test_the_index_measures_the_month_before_too():
    series = _series(30, normal=300)
    series[(2026, 9)] = {'events': 3, 'fatalities': 20}
    esc = ci.escalation(series, REF)
    assert esc['z'] <= -2 and esc['z_previous'] <= -2                  # avant : pas de mois précédent
