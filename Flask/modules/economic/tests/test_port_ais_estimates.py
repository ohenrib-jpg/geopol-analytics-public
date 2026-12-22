"""
Ports : comptes AIS et estimations des ports sans mesure (audit satellite du 07/12/2026, § 7.4 ; PR S6).

Décisions de l'auteur du 08/12/2026 au soir : un compte AIS manquant ne se déduit pas d'un total et ne vaut pas zéro ; un
total tiré des seuls comptes qui fonctionnent le dit, et n'est exploitable que sur un échantillon conséquent ; un port
sans mesure s'estime par la moyenne de ses propres passages connus les plus récents, pour lire la variation quand une
nouvelle mesure arrive (estimer les variations des flux logistiques).

Sur l'ancien code (`scan_port_occupancy` jusqu'à S5) : `ais_ships_moored` additionnait les navires à quai et au mouillage ;
un port sans position AIS ne portait aucune indication (ni absence, ni raison) ; aucun total ne disait sur combien de
ports il reposait ; Khalifa sans mesure prenait l'occupation de Jebel Ali multipliée par un facteur de taille
(« proxy »), puis, avec des navires AIS, une occupation tirée d'un nombre de postes supposé (capacité de 5 000 EVP par
défaut, plancher de 3 postes). Ces tests y échouent, sauf la garde marquée comme telle.

Doublures : Redis en mémoire, moteur de mesure remplacé par des valeurs fixes, relevé AIS à la forme de `ais_publish`.
Elles prouvent la logique, pas les comptes réels : contrôle sur le serveur au § 8.6 de l'audit.
"""

from datetime import datetime, timedelta

import pytest

from Flask.modules.satellite import port_engine
from Flask.modules.satellite.port_occupancy import STRATEGIC_PORTS

NOW = datetime.utcnow()


def iso(days=0, minutes=0):
    return (NOW - timedelta(days=days, minutes=minutes)).isoformat()


def z(days):
    return (NOW - timedelta(days=days)).strftime('%Y-%m-%dT%H:%M:%SZ')


def counts(moored, at_anchor, in_transit, cargo=0, tanker=0):
    return {'total': moored + at_anchor + in_transit, 'moored': moored, 'at_anchor': at_anchor,
            'in_transit': in_transit, 'cargo': cargo, 'tanker': tanker,
            'other': moored + at_anchor + in_transit - cargo - tanker, 'names': ['NAVIRE']}


def history_day(days_ago, passes):
    """Relevé quotidien de l'historique, avec les passages du jour (un passage se répète d'un jour à l'autre tant que la
    fenêtre de 7 jours le garde : c'est ce que montre l'historique du site, Khalifa à 47,1 du 26/11 au 01/12/2026)."""
    return {'date': (NOW - timedelta(days=days_ago)).strftime('%Y-%m-%d'), 'method': port_engine.METHOD,
            'global_index': 50.0, 'regional': {}, 'ports_measured': 1,
            'ports': {code: occ for code, (_, occ) in passes.items()},
            'passes': {code: {'at': at, 'occupancy': occ} for code, (at, occ) in passes.items()}}


MEASURED = {
    'NLRTM': {'occupancy': 50.0, 'method': 'sar', 'acquired_at': z(1), 'estimated_ships': 12, 'engine': 'process_api'},
    'AEJEA': {'occupancy': 60.0, 'method': 'sar', 'acquired_at': z(2), 'estimated_ships': 10, 'engine': 'process_api'},
    'DEHAM': {'occupancy': 45.0, 'method': 'sar', 'acquired_at': z(1), 'estimated_ships': 8, 'engine': 'process_api'},
    'AEKHL': {'occupancy': None, 'method': None, 'error': 'no_acquisition', 'engine': 'process_api'},
    'ZADUR': {'occupancy': None, 'method': None, 'error': 'no_acquisition', 'engine': 'process_api',
              'last_cycle': {'occupancy': 72.4, 'acquired_at': z(9), 'window_days': 13, 'source': 'sentinel-1'}},
}

HISTORY = [
    # Rotterdam : passages de 100 j (trop ancien), 70 j, 50 j, 25 j (répété 3 jours), 15 j (2 jours), 5 j
    history_day(100, {'NLRTM': (z(100), 99.0)}),
    history_day(70, {'NLRTM': (z(70), 10.0)}),
    history_day(50, {'NLRTM': (z(50), 20.0)}),
    history_day(25, {'NLRTM': (z(25), 40.0), 'AEKHL': (z(30), 47.1)}),
    history_day(24, {'NLRTM': (z(25), 40.0), 'AEKHL': (z(30), 47.1)}),
    history_day(23, {'NLRTM': (z(25), 40.0), 'AEKHL': (z(30), 47.1), 'DEHAM': (z(23), 41.0)}),
    history_day(15, {'NLRTM': (z(15), 44.0), 'AEKHL': (z(20), 45.7)}),
    history_day(14, {'NLRTM': (z(15), 44.0), 'AEKHL': (z(20), 45.7)}),
    history_day(5, {'NLRTM': (z(5), 42.0), 'AEKHL': (z(8), 25.1), 'ZADUR': (z(21), 70.0)}),
]


def run_scan(monkeypatch, store):
    from Flask.tasks import scheduled_tasks
    written = {}
    store = dict(store, **{'sat:cdse:token': {'token': 'jeton-factice'}})
    monkeypatch.setattr(scheduled_tasks, 'redis_conn', lambda: None)
    monkeypatch.setattr(scheduled_tasks, 'redis_get', lambda key: written.get(key, store.get(key)))
    monkeypatch.setattr(scheduled_tasks, 'redis_set', lambda key, value, ttl=None: written.__setitem__(key, value))
    monkeypatch.setattr(port_engine, 'measure_port', lambda port, token, rget, rset: (
        dict(MEASURED[port['code']]) if port['code'] in MEASURED else None))
    monkeypatch.setattr('time.sleep', lambda s: None)
    scheduled_tasks.scan_port_occupancy()
    return written


def ais_store(port_counts, minutes_ago=5):
    """Ce que `ais_publish` écrit : le relevé (`ais:port_counts`) et une clé par port qui a des navires."""
    store = {'ais:port_counts': {'timestamp': iso(minutes=minutes_ago), 'ports': port_counts,
                                 'total_ports_with_ships': len(port_counts)}}
    store.update({f'ais:port:{code}': c for code, c in port_counts.items()})
    return store


# ── AIS ─────────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_ais_a_quai_et_au_mouillage_comptes_a_part(monkeypatch):
    written = run_scan(monkeypatch, {**ais_store({'NLRTM': counts(5, 3, 12, cargo=8, tanker=4)}),
                                     'port:occupancy:history': HISTORY})
    nl = written['port:occupancy:all']['ports']['NLRTM']
    assert 'ais_ships_moored' not in nl                  # avant : 8, les navires au mouillage comptés « à quai »
    ais = nl['ais']
    assert ais['status'] == 'counted'
    assert (ais['moored'], ais['at_anchor'], ais['in_transit'], ais['total']) == (5, 3, 12, 20)
    assert (ais['cargo'], ais['tanker']) == (8, 4)
    assert ais['as_of'] == written['port:occupancy:all']['ais_summary']['as_of']


def test_ais_sans_position_recue_absent_avec_sa_raison_jamais_zero(monkeypatch):
    written = run_scan(monkeypatch, {**ais_store({'NLRTM': counts(5, 3, 12)}), 'port:occupancy:history': HISTORY})
    ports = written['port:occupancy:all']['ports']
    for code in ('CNSHA', 'AEJEA', 'KRPUS'):
        ais = ports[code]['ais']
        assert ais['status'] == 'absent' and ais['reason'] == 'no_positions', code
        assert not any(k in ais for k in ('moored', 'at_anchor', 'total')), code


def test_ais_hors_service_tous_les_ports_absents(monkeypatch):
    written = run_scan(monkeypatch, {'port:occupancy:history': HISTORY})
    out = written['port:occupancy:all']
    assert {p['ais']['reason'] for p in out['ports'].values()} == {'ais_unavailable'}
    summary = out['ais_summary']
    assert summary['ports_counted'] == [] and summary['totals'] is None      # jamais 0
    assert summary['representative'] is False


def test_ais_total_sur_les_seuls_ports_comptes_le_dit_et_n_est_pas_representatif(monkeypatch):
    written = run_scan(monkeypatch, {**ais_store({'NLRTM': counts(5, 3, 12), 'DEHAM': counts(10, 0, 2),
                                                  'AEKHL': counts(4, 1, 0)}),
                                     'port:occupancy:history': HISTORY})
    s = written['port:occupancy:all']['ais_summary']
    assert s['ports_counted'] == ['AEKHL', 'DEHAM', 'NLRTM']
    assert len(s['ports_missing']) == len(STRATEGIC_PORTS) - 3
    assert set(s['ports_missing'].values()) == {'no_positions'}
    assert s['totals'] == {'moored': 19, 'at_anchor': 4, 'in_transit': 14, 'total': 37}
    assert s['partial'] is True and s['representative'] is False
    assert s['coverage_ports'] == pytest.approx(3 / len(STRATEGIC_PORTS), abs=0.001)


def test_ais_total_representatif_quand_tous_les_ports_sont_comptes(monkeypatch):
    every = {p['code']: counts(2, 1, 1) for p in STRATEGIC_PORTS}
    written = run_scan(monkeypatch, {**ais_store(every), 'port:occupancy:history': HISTORY})
    s = written['port:occupancy:all']['ais_summary']
    assert s['partial'] is False and s['representative'] is True
    assert s['totals']['total'] == 4 * len(STRATEGIC_PORTS)


# ── Ports sans mesure : leurs propres passages, jamais un autre port ──────────────────────────────────────────────

def test_khalifa_sans_mesure_estime_par_ses_propres_passages_ni_jebel_ali_ni_ais(monkeypatch):
    written = run_scan(monkeypatch, {**ais_store({'AEKHL': counts(6, 2, 0)}), 'port:occupancy:history': HISTORY})
    khl = written['port:occupancy:all']['ports']['AEKHL']
    assert khl['occupancy'] is None                      # avant : 62,1 (Jebel Ali × 1,036), puis « ais_calibrated »
    assert khl['method'] is None
    assert not any(k.startswith('proxy') for k in khl)
    est = khl['estimate']
    # Trois passages distincts (47,1 ; 45,7 ; 25,1), chacun compté une fois, quel que soit le nombre de jours où
    # l'historique le répète : la moyenne des six relevés quotidiens donnerait 43,0
    assert est['value'] == pytest.approx(39.3)
    assert (est['low'], est['high'], est['n']) == (25.1, 47.1, 3)
    assert (est['from'], est['to']) == (z(30), z(8))
    assert est['method'] == 'mean_of_recent_passes'


def test_port_mesure_variation_a_la_moyenne_de_ses_passages_precedents(monkeypatch):
    written = run_scan(monkeypatch, {'port:occupancy:history': HISTORY})
    var = written['port:occupancy:all']['ports']['NLRTM']['variation']
    # Les 4 passages précédents les plus récents (5, 15, 25 et 50 jours) : 42, 44, 40, 20 → 36,5 ; le passage de 70 jours
    # est le cinquième, celui de 100 jours dépasse l'âge maximal
    assert var['baseline'] == pytest.approx(36.5)
    assert var['points'] == pytest.approx(13.5)
    assert (var['n'], var['from'], var['to']) == (4, z(50), z(5))


def test_trop_peu_de_passages_ni_estimation_ni_variation_avec_le_nombre(monkeypatch):
    written = run_scan(monkeypatch, {'port:occupancy:history': HISTORY})
    ports = written['port:occupancy:all']['ports']
    deham = ports['DEHAM']                               # un seul passage précédent
    assert deham['variation'] is None
    assert (deham['variation_reason'], deham['variation_passes']) == ('too_few_passes', 1)
    durban = ports['ZADUR']                              # deux passages connus : 21 jours (historique), 9 jours (cycle)
    assert durban['estimate'] is None
    assert (durban['estimate_reason'], durban['estimate_passes']) == ('too_few_passes', 2)


def test_garde_entrees_des_moteurs_inchangees(monkeypatch):
    """Garde, qui passe aussi sur l'ancien code : les entrées de la tension du fret, de l'indice portuaire et de l'Oracle
    restent les seules mesures radar de la fenêtre de 7 jours, ni estimation, ni AIS, ni dernier passage du cycle."""
    written = run_scan(monkeypatch, {**ais_store({'AEKHL': counts(6, 2, 0)}), 'port:occupancy:history': HISTORY})
    assert written['port:occupancy:history'][-1]['ports'] == {'NLRTM': 50.0, 'AEJEA': 60.0, 'DEHAM': 45.0}
    index = written['port:occupancy:all']['activity_index']
    assert index['ports_in_index'] == ['AEJEA', 'DEHAM', 'NLRTM']
    assert index['global_index'] == pytest.approx((50 * 14.5 + 60 * 14 + 45 * 8.7) / (14.5 + 14 + 8.7), abs=0.05)


def test_historique_garde_les_passages_dates(monkeypatch):
    """Les passages du jour s'ajoutent à l'historique, à part, avec leur date, dernier passage du cycle compris."""
    written = run_scan(monkeypatch, {'port:occupancy:history': HISTORY})
    today = written['port:occupancy:history'][-1]
    assert today['passes'] == {'NLRTM': {'at': z(1), 'occupancy': 50.0}, 'AEJEA': {'at': z(2), 'occupancy': 60.0},
                               'DEHAM': {'at': z(1), 'occupancy': 45.0}, 'ZADUR': {'at': z(9), 'occupancy': 72.4}}
