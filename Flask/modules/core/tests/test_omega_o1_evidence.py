"""
O1 — des preuves qui mesurent un changement, et un pare-feu des sources périmées (audit OMEGA du 22/10/2026, plan
révisé validé par l'auteur).

Constats sur l'export réel du 22/10/2026 : 18 sources actives, dont le volume RSS (+1,0 « risque en hausse » pour une
baisse de 1,1 %) et les posts sociaux (+0,8), 13 anomalies radio valant toutes 0,88 (la confiance de détection, quelle
que soit leur ampleur), le TANKAN compté par son niveau (+24 → 0,48) à chaque balayage ; toute l'exposition du graphe
passait par le LSI, périmé le 22/10 au matin. Ces tests échouaient sur l'ancien code. Graphes et enveloppes sont des
doublures : ils prouvent la logique, pas les données du serveur (commande de contrôle dans la PR).
"""

from datetime import datetime

from Flask.lib import data_catalog
from Flask.lib import omega_directions as od
from Flask.lib import omega_graph as og

SEV = {'critical': 1.0, 'high': 0.8, 'moderate': 0.6}


def _counter(key, severity, pct, polarity):
    return {'id': f'mkt_{key}', 'type': 'market', 'severity': severity, 'pct_change': pct, 'polarity': polarity}


# ── Compteurs : le sens vient de la polarité et du signe de la variation ─────────────────────────────────────────────

def test_a_neutral_counter_is_no_evidence_whatever_its_severity():
    assert od._driver(_counter('news_count', 'critical', -1.1, 'neutral'), SEV) == 0.0      # avant : +1,0
    assert od._driver(_counter('social_posts', 'high', -1.6, 'neutral'), SEV) == 0.0        # avant : +0,8


def test_a_risk_counter_points_the_way_its_variation_goes():
    assert od._driver(_counter('conflict_fatalities', 'critical', -30.0, 'risk'), SEV) == -1.0   # avant : +1,0
    assert od._driver(_counter('conflict_events', 'high', 25.0, 'risk'), SEV) == 0.8


# ── Anomalies radio : ampleur qualifiée par le détecteur, pondérée par la confiance ──────────────────────────────────

def test_a_radio_anomaly_weighs_its_level_times_its_detection_confidence():
    major = '["freq:4625kHz", "ratio:3.33", "level:major"]'
    assert og.radio_evidence(major, 0.88) == 0.704                       # avant : 0,88 quelle que soit l'ampleur
    assert og.radio_evidence(['ratio:0.67', 'level:minor'], 0.88) == 0.0
    assert og.radio_evidence(['ratio:2.0'], 0.88) is None                # niveau illisible : pas de preuve fabriquée


# ── TANKAN : la variation d'un trimestre, dans la fenêtre de sa publication ──────────────────────────────────────────

def test_the_tankan_counts_by_its_quarterly_change_around_its_publication():
    q3 = {'value': 24.0, 'date': '202603', 'previous': 21.0, 'previous_date': '202602'}
    assert og.tankan_evidence(q3, datetime(2026, 10, 22)) == 0.06        # avant : 0,48 (le niveau +24)
    assert og.tankan_evidence(q3, datetime(2027, 1, 20)) is None         # hors fenêtre : plus une nouvelle
    assert og.tankan_evidence({**q3, 'previous': None}, datetime(2026, 10, 22)) is None


def test_quarter_codes_of_the_boj_end_where_the_quarter_ends():
    assert og._quarter_end('202604') == datetime(2026, 12, 31)
    assert og._quarter_end('202601') == datetime(2026, 3, 31)
    assert og._quarter_end('2026-09') is None


# ── Pare-feu des vitalités ───────────────────────────────────────────────────────────────────────────────────────────

def _env(key, stale):
    return data_catalog.CacheEnvelope(key, value={'x': 1}, present=True, age_s=50000 if stale else 60, stale=stale)


def test_nodes_built_on_a_stale_catalogue_key_are_marked_stale():
    nodes = [{'id': 'fin_logistics_stress'}, {'id': 'lsi_chokepoint_suez'}, {'id': 'fin_breadth'},
             {'id': 'fin_fear_greed'}]
    envelopes = {'economic:logistics_stress:signals': _env('economic:logistics_stress:signals', True),
                 'economic:breadth:signals': _env('economic:breadth:signals', False),
                 'economic:market_fear_greed:latest': _env('economic:market_fear_greed:latest', True)}
    marked = og.mark_stale_nodes(nodes, envelopes)
    assert marked == ['fin_logistics_stress', 'lsi_chokepoint_suez']
    assert nodes[0]['source_status'] == data_catalog.CARRIED and nodes[0]['source_age_s'] == 50000
    assert 'stale' not in nodes[3]                                       # clé non déclarée au catalogue : non jugée


def _graph(stale_lsi):
    lsi = {'id': 'fin_logistics_stress', 'type': 'logistics', 'label': 'LSI'}
    if stale_lsi:
        lsi['stale'] = True
    return {'nodes': [{'id': 'evt_7023', 'type': 'event', 'label': 'Conflit à Gaza', 'delta': 0.9},
                      {'id': 'evt_7024', 'type': 'event', 'label': 'Conflit en Israël', 'delta': 0.9},
                      lsi,
                      {'id': 'flux_COPPER_AMERICAS', 'type': 'logistics', 'label': 'Cuivre Amériques'}],
            'links': [{'source': 'evt_7023', 'target': 'fin_logistics_stress', 'type': 'logistics_stress', 'weight': 0.6},
                      {'source': 'evt_7024', 'target': 'fin_logistics_stress', 'type': 'logistics_stress', 'weight': 0.6},
                      {'source': 'fin_logistics_stress', 'target': 'flux_COPPER_AMERICAS', 'type': 'logistics_stress',
                       'weight': 0.45}]}


def test_a_stale_relay_transmits_no_evidence():
    # Le cas du 22/10/2026 : Gaza et Israël atteignaient tous les flux de matériaux par le LSI, périmé ce matin-là
    fresh = od.propagate(_graph(stale_lsi=False), SEV)
    assert fresh['flux_COPPER_AMERICAS']['exposure'] > 0
    stale = od.propagate(_graph(stale_lsi=True), SEV)
    assert 'fin_logistics_stress' not in stale and 'flux_COPPER_AMERICAS' not in stale     # avant : 0,486


def test_a_stale_node_is_no_source():
    node = {'id': 'eco_tankan_mfg', 'type': 'market', 'delta': 0.6, 'stale': True}
    assert od._driver(node, SEV) == 0.0                                  # avant : 0,6
