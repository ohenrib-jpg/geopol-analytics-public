"""
Historique des comptes AIS des ports (S30, demande de l'auteur du 09/12/2026 ; protocole `protocols/nisar_ports.md`).

Constat (audit satellite, § 37.5) : `ais_publish` réécrit chaque minute le relevé `ais:port_counts` (15 min de vie) et
une clé par port (30 min) ; l'historique des ports ne garde l'AIS qu'aux heures de balayage. L'état des postes à l'heure
d'un passage radar passé ne se retrouvait donc pas. Désormais un relevé par tranche de 10 minutes est gardé 30 jours
(`ais:port_counts:history`), sans les noms des navires, et se relit à l'heure voulue avec les règles de `ais_by_port` :
un port sans position reçue reste absent, jamais 0.

Sur l'ancien code (`e9f9a83`), ces tests échouent (ni l'écriture ni la lecture n'existent), sauf le dernier, garde-fou :
un connecteur sans position n'écrivait déjà rien. Redis est une doublure en
mémoire : elle prouve la logique, pas ce que reçoit AISStream (commande de contrôle, § 8.6 de l'audit).
"""

import json
from datetime import datetime, timedelta

from Flask.modules.satellite import port_occupancy as po

T0 = datetime(2026, 12, 9, 10, 0, 0)
KEY = 'ais:port_counts:history'


class FakeRedis:
    """Ensembles triés réduits à ce que l'historique emploie."""

    def __init__(self):
        self.z, self.ttl = {}, {}

    def pipeline(self, transaction=False):
        return self

    def execute(self):
        return []

    def zadd(self, key, mapping):
        self.z.setdefault(key, {}).update(mapping)

    def zremrangebyscore(self, key, lo, hi):
        lo = float('-inf') if lo == '-inf' else float(lo)
        hi = float('inf') if hi == '+inf' else float(hi)
        z = self.z.get(key, {})
        for m in [m for m, s in z.items() if lo <= s <= hi]:
            del z[m]

    def zrangebyscore(self, key, lo, hi, withscores=False):
        items = sorted(((m, s) for m, s in self.z.get(key, {}).items() if float(lo) <= s <= float(hi)),
                       key=lambda x: x[1])
        return items if withscores else [m for m, _ in items]

    def expire(self, key, seconds):
        self.ttl[key] = seconds


def counts(moored, at_anchor=0, in_transit=0):
    return {'total': moored + at_anchor + in_transit, 'moored': moored, 'at_anchor': at_anchor,
            'in_transit': in_transit, 'cargo': moored, 'tanker': 0, 'other': at_anchor + in_transit,
            'names': ['NAVIRE A', 'NAVIRE B']}


def snapshot(at, ports):
    return {'timestamp': at.isoformat(), 'ports': ports, 'total_ports_with_ships': len(ports)}


def stored(rc):
    return [json.loads(m) for m, _ in rc.zrangebyscore(KEY, '-inf', '+inf', withscores=True)]


# ── Écriture ─────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_un_releve_par_tranche_de_dix_minutes_le_dernier_de_la_tranche(monkeypatch):
    rc = FakeRedis()
    po.ais_history_append(rc, snapshot(T0 + timedelta(minutes=1), {'NLRTM': counts(4)}))
    po.ais_history_append(rc, snapshot(T0 + timedelta(minutes=7), {'NLRTM': counts(6)}))     # même tranche
    po.ais_history_append(rc, snapshot(T0 + timedelta(minutes=12), {'NLRTM': counts(5)}))    # tranche suivante
    rows = stored(rc)
    assert [r['ports']['NLRTM']['moored'] for r in rows] == [6, 5]
    assert rows[0]['timestamp'] == (T0 + timedelta(minutes=7)).isoformat()


def test_les_noms_des_navires_ne_sont_pas_gardes():
    rc = FakeRedis()
    po.ais_history_append(rc, snapshot(T0, {'NLRTM': counts(4)}))
    assert 'names' not in stored(rc)[0]['ports']['NLRTM']


def test_trente_jours_gardes_au_plus():
    rc = FakeRedis()
    po.ais_history_append(rc, snapshot(T0 - timedelta(days=31), {'NLRTM': counts(1)}))
    po.ais_history_append(rc, snapshot(T0 - timedelta(days=29), {'NLRTM': counts(2)}))
    po.ais_history_append(rc, snapshot(T0, {'NLRTM': counts(3)}))
    assert [r['ports']['NLRTM']['moored'] for r in stored(rc)] == [2, 3]
    assert rc.ttl[KEY] >= 30 * 86400


def test_un_releve_sans_heure_lisible_n_est_pas_garde():
    rc = FakeRedis()
    assert po.ais_history_append(rc, {'timestamp': 'hier', 'ports': {'NLRTM': counts(4)}}) is False
    assert stored(rc) == []


# ── Lecture à l'heure d'un passage ──────────────────────────────────────────────────────────────────────────────────

def test_le_releve_le_plus_proche_du_passage_dans_la_tolerance(monkeypatch):
    monkeypatch.setattr(po, '_ais_zone_codes', lambda: {'NLRTM', 'CNSHA'})
    rc = FakeRedis()
    for minutes, n in ((0, 4), (10, 5), (20, 6)):
        po.ais_history_append(rc, snapshot(T0 + timedelta(minutes=minutes), {'NLRTM': counts(n)}))
    out = po.ais_at(rc, T0 + timedelta(minutes=13), ['NLRTM', 'CNSHA'])
    assert out['snapshot_at'] == (T0 + timedelta(minutes=10)).isoformat() and out['offset_s'] == -180
    assert out['ports']['NLRTM']['status'] == 'counted' and out['ports']['NLRTM']['moored'] == 5
    # Port sans position reçue à cette heure : absent avec sa raison, jamais 0
    assert out['ports']['CNSHA'] == {'status': 'absent', 'reason': 'no_positions',
                                     'as_of': (T0 + timedelta(minutes=10)).isoformat()}


def test_aucun_releve_dans_la_tolerance_tout_est_absent(monkeypatch):
    monkeypatch.setattr(po, '_ais_zone_codes', lambda: {'NLRTM'})
    rc = FakeRedis()
    po.ais_history_append(rc, snapshot(T0, {'NLRTM': counts(4)}))
    out = po.ais_at(rc, T0 + timedelta(hours=2), ['NLRTM'], tolerance_s=900)
    assert out['snapshot_at'] is None
    assert out['ports']['NLRTM'] == {'status': 'absent', 'reason': 'no_snapshot_near', 'as_of': None}


def test_un_port_sans_zone_ais_le_dit(monkeypatch):
    monkeypatch.setattr(po, '_ais_zone_codes', lambda: {'NLRTM'})
    rc = FakeRedis()
    po.ais_history_append(rc, snapshot(T0, {'NLRTM': counts(4)}))
    assert po.ais_at(rc, T0, ['ZADUR'])['ports']['ZADUR']['reason'] == 'no_ais_zone'


# ── Publication ─────────────────────────────────────────────────────────────────────────────────────────────────────

class Connector:
    def __init__(self, positions, ports):
        self.positions, self.ports = positions, ports

    def health(self):
        return {'status': 'healthy' if self.positions else 'warming_up', 'total_positions': self.positions}

    def get_geojson(self):
        return {'vessel_count': 3}

    def get_passage_stats(self):
        return {}

    def get_port_counts(self):
        return self.ports

    def drain_new_types(self):
        return {}

    def known_types_count(self):
        return 0


def test_la_publication_ajoute_son_releve_a_l_historique(monkeypatch):
    import Flask.tasks.scheduled_tasks as T
    rc = FakeRedis()
    monkeypatch.setattr(T, 'redis_set', lambda *a, **k: True)
    monkeypatch.setattr(T, 'redis_conn', lambda: rc)
    T.ais_publish(Connector(500, {'NLRTM': counts(4, 2, 7)}))
    rows = stored(rc)
    assert len(rows) == 1 and rows[0]['ports']['NLRTM']['at_anchor'] == 2       # avant : rien n'était gardé


def test_un_connecteur_sans_position_n_ecrit_rien_dans_l_historique(monkeypatch):
    import Flask.tasks.scheduled_tasks as T
    rc = FakeRedis()
    monkeypatch.setattr(T, 'redis_set', lambda *a, **k: True)
    monkeypatch.setattr(T, 'redis_conn', lambda: rc)
    T.ais_publish(Connector(0, {'NLRTM': counts(4)}))
    assert stored(rc) == []
