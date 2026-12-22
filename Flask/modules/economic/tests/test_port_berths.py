"""
Occupation des ports, méthode « postes réels » (décisions de l'auteur du 02/11/2026 ; audit, addenda 66 et 67).

Essai du 02/11/2026 sur le serveur (API Process) : 92 % de la bande mesurée à Houston, 91 % à Ningbo, 70 % à Singapour
était de l'eau où aucun navire n'a été vu en 60 jours (rivage sans poste) ; à Singapour, autant de pixels de postes très
occupés étaient classés terre que la bande entière n'en comptait. L'occupation publiée était diluée (Ningbo 1,2 %).

Scènes synthétiques : elles prouvent la logique, pas les valeurs réelles. Contrôle sur le serveur : `port:occupancy:all`
(occupation au radar, ancienne méthode jointe dans `legacy`, optique en validation), commande de l'addendum 67.
"""

import numpy as np
import pytest

from Flask.modules.satellite import port_engine as pe

H, W, LAND = 120, 120, 40
BUSY = (0, 30)          # postes occupés 90 % du temps (eau 10 % du temps)
USED = (30, 60)         # postes parfois occupés (eau 60 % du temps)
# rangées 60-120 : rivage où aucun navire n'accoste (eau 100 % du temps)
SHIPS = [(2, 28), (35, 45)]                         # navires à quai le jour de la mesure, colonnes 42-47
TRUTH = sum(r1 - r0 for r0, r1 in SHIPS) / (USED[1] - BUSY[0]) * 100       # 36 rangées sur 60 postes : 60 %


def _frequency():
    freq = np.full((H, W), 100)
    freq[:, :LAND] = 0
    freq[BUSY[0]:BUSY[1], LAND:LAND + 9] = 10
    freq[USED[0]:USED[1], LAND:LAND + 9] = 60
    return freq


def _sar(ships=True, seed=3):
    rng = np.random.default_rng(seed)
    db = 10 * np.log10(10 ** (-22 / 10) * rng.gamma(4.0, 1 / 4.0, (H, W)))
    db[:, :LAND] = -8 + rng.normal(0, 2, (H, LAND))
    db[:, LAND:LAND + 2] = 2                                      # écho du mur de quai
    if ships:
        for r0, r1 in SHIPS:
            db[r0:r1, LAND + 2:LAND + 8] = 3
    code = np.clip(np.round((np.clip(db, pe.DB_MIN, pe.DB_MAX) - pe.DB_MIN) * pe.DB_SCALE), 0, 255)
    return code.astype(np.uint8)


def _optical():
    scl = np.where(np.arange(W)[None, :] < LAND, 5, 6) * np.ones((H, 1))
    mndwi = np.where(scl == 6, 150, 60)
    nir = np.where(scl == 6, 10, 60)                              # eau 0,02 ; terre 0,12
    for r0, r1 in SHIPS:
        nir[r0:r1, LAND + 2:LAND + 8] = 100                       # navire 0,20
    return np.dstack([scl, mndwi, nir]).astype(np.uint8)


def _fake_process(s1_valid=True):
    full, zeros = np.full((H, W), 255, np.uint8), np.zeros((H, W), np.uint8)

    def process(token, payload, timeout=60):
        kind = payload['input']['data'][0]['type']
        if 'ORBIT' in payload['evalscript']:
            return np.dstack([_frequency(), np.full((H, W), 20), zeros]).astype(np.uint8), {}
        if kind == 'sentinel-1-grd':
            return np.dstack([_sar(), full if s1_valid else zeros, zeros]), {'dates': ['2026-11-01T05:50:00Z']}
        return _optical(), {'dates': ['2026-11-01T10:20:00Z']}
    return process


def _measure(monkeypatch, **kw):
    monkeypatch.setattr(pe, 'process', _fake_process(**kw))
    # Masque contrôlé et validé (Q24 : sans contrôle validé, aucune mesure ; vérifié par test_port_masks_checked.py)
    monkeypatch.setattr(pe, 'check_water_mask', lambda port, masks: {'validated': True, 'reason': None})
    cache = {}
    return pe.measure_port({'code': 'TEST', 'bbox': [54.64, 24.80, 54.67, 24.835]}, 't',
                           cache.get, lambda k, v, ttl: cache.__setitem__(k, v))


def test_occupancy_is_measured_on_real_berths_not_diluted_by_the_shoreline(monkeypatch):
    out = _measure(monkeypatch)
    # Avant : ~8 % (rivage sans poste au dénominateur, postes très occupés classés terre)
    assert out['occupancy'] == pytest.approx(TRUTH, abs=6)
    assert out['method'] == 'sar'
    assert out['legacy']['occupancy'] < TRUTH / 2                   # ancienne méthode publiée à côté


def test_optical_is_published_in_validation_never_as_the_value(monkeypatch):
    out = _measure(monkeypatch, s1_valid=False)
    # Avant : la mesure optique devenait la valeur du port (méthode « optique »)
    assert out['occupancy'] is None and out['method'] is None and out['error'] == 'no_acquisition'
    assert out['optical_occupancy'] == pytest.approx(TRUTH, abs=6)


def test_infrared_reference_is_the_permanent_water_not_the_crowded_basin():
    """Essai du 02/11/2026 : référence prise sur tout le bassin, le seuil montait à 0,60 (Busan), aucun navire vu."""
    scl = np.full((H, W), 6, np.uint8)
    nir = np.full((H, W), 10, np.uint8)
    nir[:, :60] = np.where(np.arange(H)[:, None] % 4 < 2, 100, 10)  # bassin encombré : un pixel sur deux est un navire
    water = np.ones((H, W), bool)
    permanent = np.zeros((H, W), bool)
    permanent[:, 80:] = True
    det = pe.detect_ships_nir(scl, nir, np.ones((H, W), bool), water, permanent)
    assert det['threshold'] == pytest.approx(pe.NIR_MIN)
    assert det['ships'][:, :60].mean() == pytest.approx(0.5, abs=0.05)


def test_the_activity_index_reads_radar_measures_only_and_is_absent_without_them():
    from Flask.modules.satellite import port_occupancy as po
    measured = {'NLRTM': {'occupancy': 40.0, 'method': 'sar', 'legacy': {'occupancy': 20.0}},
                'AEKHL': {'occupancy': 55.0, 'method': 'proxy'},          # estimation par analogie
                'CNNGB': {'occupancy': None, 'method': None, 'optical_occupancy': 30.0},
                'ILHFA': {'occupancy': 70.0, 'method': 'sar'}}            # capacité non sourcée
    idx = po.compute_port_activity_index(measured)
    assert idx['global_index'] == 40.0 and idx['ports_in_index'] == ['NLRTM']
    assert idx['legacy_global_index'] == 20.0 and idx['method'] == pe.METHOD
    # Avant : 0 sans aucune mesure
    assert po.compute_port_activity_index({'CNNGB': measured['CNNGB']})['global_index'] is None


def test_freight_normals_do_not_mix_the_former_method():
    from datetime import date, datetime, timedelta
    from Flask.modules.economic import freight_tension as ft
    now = datetime(2026, 11, 3, 12)
    legacy = [{'date': (date(2026, 11, 3) - timedelta(days=d)).isoformat(),
               'ports': {'DJJIB': 20 + d % 2, 'ZADUR': 15, 'MAPTM': 70, 'GRPIR': 25}} for d in range(1, 30)]
    ports = {'ports': {c: {'occupancy': v, 'method': 'sar'}
                       for c, v in (('DJJIB', 45), ('ZADUR', 40), ('MAPTM', 60), ('GRPIR', 50))}}
    result = ft.build(None, None, ports, legacy, {}, None, None, now)
    # Avant : normales de l'ancienne méthode (bande entière), écart fabriqué par le seul changement de méthode
    assert result['components']['congestion'].get('z') is None


def test_the_oracle_restarts_the_port_component_when_the_method_changes():
    from Flask.oracle import components as C
    comp = next(c for c in C.COMPONENTS if c.name == 'ports')
    book = {'ports': {'mean': 22.0, 'var': 4.0, 'n': 200}}          # histoire apprise sous l'ancienne méthode
    value = {'activity_index': {'global_index': 45.0, 'method': pe.METHOD}}
    s = C.score(comp, comp.extract(value), book, basis=comp.basis(value))
    assert s['status'] == 'warming'                                 # avant : z = +11,5 σ, « mesuré »
    assert book['ports']['n'] == 1 and book['ports']['basis'] == pe.METHOD


def test_weak_signals_cut_the_port_series_at_the_change_of_method():
    from Flask.modules.weak_signals import recorders
    new = recorders._ports({'method': 'postes_reels', 'global_index': 45.0, 'regional': {'asie': 50.0}})
    old = recorders._ports({'global_index': 22.0})
    assert {m for m, _, _ in new} == {'log.port_berth_occupancy'} and {m for m, _, _ in old} == {'log.port_activity'}


def test_a_cloudy_season_is_covered_by_the_120_day_window(monkeypatch):
    """Santos, relevé du 03/11/2026 : 2 vues claires par pixel sur 60 jours, 10 sur 120 (addendum 71). Depuis la
    construction B (Q24, 10/12/2026), le masque est fait d'emblée sur 120 jours, en une requête, et 8 vues claires sont
    exigées : 10 vues suffisent, 2 ne suffisent pas (pas de masque, port sans valeur, plutôt qu'un masque deviné)."""
    from datetime import datetime as _dt
    views = {'n': 10}

    def process(token, payload, timeout=60):
        rng = payload['input']['data'][0]['dataFilter']['timeRange']
        days = (_dt.fromisoformat(rng['to'][:-1]) - _dt.fromisoformat(rng['from'][:-1])).days
        assert days == pe.MASK_DAYS == 120
        return np.dstack([_frequency(), np.full((H, W), views['n']), np.zeros((H, W))]).astype(np.uint8), {}

    monkeypatch.setattr(pe, 'process', process)
    port = {'code': 'BRSSZ', 'bbox': [-46.34, -23.965, -46.305, -23.94]}
    masks = pe.fetch_water_masks(port, 't')
    assert masks is not None and masks['window_days'] == 120
    views['n'] = 2
    # sans masque : la cause et les valeurs mesurées (S38 ; avant : None, sans cause)
    shortfall = pe.fetch_water_masks(port, 't')['shortfall']
    assert shortfall['cause'] == 'clear_views' and shortfall['unknown_share'] == 1.0
