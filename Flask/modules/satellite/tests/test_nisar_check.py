"""
Essai technique de la mesure NISAR sur le serveur (S31, `nisar_check.py`). Doublures : catalogue d'ASF, fichier HDF5
fabriqué et lu par plages, cache du moteur. Elles prouvent que le rapport ne contient aucune occupation, aucun compte
de navires, aucun jeton ni adresse signée, et que les ports témoins ne sont pas lus ; pas ce que donne un vrai fichier
(commande dans l'audit, § 37.9).
"""

import json

from Flask.modules.satellite import nisar_check as nc
from Flask.modules.satellite import nisar_p0 as p0
from Flask.modules.satellite import port_engine as engine
from Flask.modules.satellite.tests import test_nisar_occupancy as t

BBOX = t.BBOX


class Resp(t.Resp):
    def __init__(self, status, content=b'', url=None, headers=None, data=None):
        super().__init__(status, content, url, headers)
        self.data = data

    def json(self):
        return self.data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise IOError(self.status_code)


class Session(t.Session):
    def __init__(self, data, features):
        super().__init__(data)
        self.features, self.searches = features, []

    def get(self, url, headers=None, allow_redirects=True, timeout=None, stream=False, params=None):
        if url == p0.ASF_SEARCH:
            self.searches.append(params['intersectsWith'])
            return Resp(200, data={'features': [{'properties': f} for f in self.features]})
        return super().get(url, headers=headers, allow_redirects=allow_redirects, timeout=timeout, stream=stream)


def cache_for(code, bbox, basin, permanent):
    data = {'basin': engine.encode_mask(basin), 'permanent': engine.encode_mask(permanent),
            'legacy': engine.encode_mask(basin), 'bbox_key': engine._bbox_key(bbox), 'version': engine.MASK_VERSION,
            'built_at': '2026-12-08T03:00:00', 'window_days': 60}
    check = {'validated': True, 'reason': None, 'mask_built_at': '2026-12-08T03:00:00'}    # masque contrôlé (Q24)
    store = {f'port:watermask:{code}': data, f'port:watermask_check:{code}': check}
    return lambda key: (store[key], {'source': 'redis'}) if key in store else (None, {'source': None})


def test_le_produit_choisi_est_le_valide_le_plus_recent():
    products = [t.product('NISAR_L2_GCOV_PROVISIONAL_V1') | {'startTime': '2026-12-08T00:00:00Z'},
                t.product() | {'startTime': '2026-11-20T00:00:00Z'},
                t.product() | {'startTime': '2026-12-01T00:00:00Z'},
                t.product() | {'startTime': '2026-12-05T00:00:00Z', 'url': None}]
    assert nc.choose_product(products)['startTime'] == '2026-12-01T00:00:00Z'
    assert nc.choose_product(products[:1]) is None


def test_le_rapport_ne_contient_ni_occupation_ni_jeton_et_les_ports_temoins_ne_sont_pas_lus(monkeypatch, tmp_path):
    monkeypatch.setitem(p0.PORTS, 'XXTST', BBOX)                     # port d'essai : l'emprise des fichiers fabriqués
    masks = t.masks_for_port()
    session = Session(t.make_product_file(t.port_scene_hh(masks['basin'])), [t.product()])
    out_path = tmp_path / 'rapport.json'
    report = nc.run(('NLRTM', 'XXTST', 'ZZZZZ'), session, {'EARTHDATA_TOKEN': t.TOKEN},
                    cache_for('XXTST', BBOX, masks['basin'], masks['permanent']), out_path=str(out_path))
    text = out_path.read_text(encoding='utf-8')
    for word in ('occupancy', 'by_threshold', 'ship_count', 'anchorage_ships', t.TOKEN, 'X-Amz-Signature'):
        assert word not in text, word
    assert json.loads(text) == json.loads(json.dumps(report))
    ports = report['ports']
    assert ports['NLRTM'] == {'port': 'NLRTM', 'error': 'witness_port_reserved_for_calibration'}
    assert ports['ZZZZZ']['error'] == 'unknown_port' and len(session.searches) == 1      # seul XXTST au catalogue
    r = ports['XXTST']
    assert r['error'] == 'awaiting_calibration' and r['registration']['best_shift_px'] == [0, 0]
    assert r['engine_mask'] == {'present': True, 'version': engine.MASK_VERSION,
                                'expected_version': engine.MASK_VERSION, 'bbox_matches': True,
                                'built_at': '2026-12-08T03:00:00', 'window_days': 60, 'source': 'redis',
                                'check': {'validated': True, 'reason': None, 'mask_built_at': '2026-12-08T03:00:00'}}
    lines = nc.summary(report)
    assert 'ÉCHEC : witness_port_reserved_for_calibration' in lines and 'pixels de 20 m' in lines


def test_sans_masque_du_moteur_l_echec_est_dit(monkeypatch, tmp_path):
    monkeypatch.setitem(p0.PORTS, 'XXTST', BBOX)
    session = Session(t.make_product_file(), [t.product()])
    report = nc.run(('XXTST',), session, {'EARTHDATA_TOKEN': t.TOKEN}, lambda key: (None, {'source': None}),
                    out_path=str(tmp_path / 'r.json'))
    r = report['ports']['XXTST']
    assert r['error'] == 'engine_water_mask_missing'
    assert r['engine_mask'] == {'present': False, 'source': None, 'check': None}
    assert 'ÉCHEC : engine_water_mask_missing' in nc.summary(report)


def test_un_masque_d_une_autre_emprise_est_signale(monkeypatch, tmp_path):
    monkeypatch.setitem(p0.PORTS, 'XXTST', BBOX)
    masks = t.masks_for_port()
    session = Session(t.make_product_file(), [t.product()])
    report = nc.run(('XXTST',), session, {'EARTHDATA_TOKEN': t.TOKEN},
                    cache_for('XXTST', [0, 0, 1, 1], masks['basin'], masks['permanent']),
                    out_path=str(tmp_path / 'r.json'))
    r = report['ports']['XXTST']
    assert r['error'] == 'engine_water_mask_missing' and r['engine_mask']['bbox_matches'] is False


# ── Lecture du cache comme le moteur (Redis, puis le second niveau SQLite) ─────────────────────────────────────────

def tier2(tmp_path, rows):
    import sqlite3
    path = tmp_path / 'redis_tier2.db'
    conn = sqlite3.connect(path)
    conn.execute('CREATE TABLE kv (key TEXT PRIMARY KEY, value TEXT NOT NULL, ttl INTEGER DEFAULT 0, ts REAL NOT NULL)')
    conn.executemany('INSERT INTO kv VALUES (?, ?, ?, ?)', rows)
    conn.commit()
    conn.close()
    return str(path)


def test_un_masque_expire_de_redis_est_lu_dans_le_second_niveau_comme_le_fait_le_moteur(tmp_path):
    now = 1_765_000_000.0
    day = 86400
    path = tier2(tmp_path, [('port:watermask:A', '{"v": 1}', 14 * day, now - 20 * day),     # 20 j : Redis expiré
                            ('port:watermask:B', '{"v": 2}', 14 * day, now - 43 * day)])    # 43 j > 3 × 14 j
    get = nc.tiered_get(lambda key: '{"v": 0}' if key == 'port:watermask:R' else None, path, now=now)
    assert get('port:watermask:R') == ({'v': 0}, {'source': 'redis'})
    assert get('port:watermask:A') == ({'v': 1}, {'source': 'sqlite', 'age_days': 20.0})
    assert get('port:watermask:B') == (None, {'source': None, 'tier2': 'expired', 'age_days': 43.0})
    assert get('port:watermask:C') == (None, {'source': None, 'tier2': 'no_key'})
    absent = nc.tiered_get(lambda key: None, str(tmp_path / 'absent.db'))
    assert absent('x') == (None, {'source': None, 'tier2': 'absent'})


def test_le_second_niveau_est_ouvert_en_lecture_seule(tmp_path):
    import os
    path = tier2(tmp_path, [('k', '{"v": 1}', 3600, 1.0)])
    before = os.path.getmtime(path), os.path.getsize(path)
    nc.tiered_get(lambda key: None, path, now=2.0)('k')
    assert (os.path.getmtime(path), os.path.getsize(path)) == before
    assert not os.path.exists(path + '-journal')
