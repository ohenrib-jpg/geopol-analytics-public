"""
Fenêtre radar des ports : audit satellite du 07/12/2026 (§ 7.4), PR S4, décision Q10 de l'auteur (option A, 08/12/2026).

Constat : la fenêtre de mesure du moteur (MEASURE_DAYS = 7) est plus courte que le cycle de 12 jours de Sentinel-1.
Shanghai, Ningbo, Singapour et Durban ont une image radar à chaque cycle (catalogue relevé le 08/12), que le moteur ne
voyait qu'une semaine sur deux, ou moins ; le dernier passage n'était montré nulle part. Option A : sans passage sur
7 jours, le dernier passage du cycle (13 jours) est mesuré et publié à part (`last_cycle`), daté, pour l'affichage. La
valeur publiée (`occupancy`), seule lue par la tension du fret, l'indice portuaire (Oracle, signaux faibles, archive),
reste celle de la fenêtre de 7 jours : leurs entrées ne changent pas, pas de bascule.

Les quatre premiers tests échouent sur l'ancien code (7b35bf3 ; S2 n'a pas changé port_engine.py) ; les deux gardes (un passage sur 7 jours suffit, entrées
des consommateurs inchangées) y passent : elles protègent l'option A contre une évolution future.
Doublure : l'API Process répond selon la collection et la fenêtre demandée, avec un seul passage radar d'un âge donné.
Elle prouve la logique, pas les données : contrôle réel au § 8.6 de l'audit (/economic/api/macro/quant/ports/overview).
"""

from datetime import datetime, timedelta

import numpy as np

from Flask.modules.economic import freight_tension as ft
from Flask.modules.economic.tests.test_port_engine import H, LAND, W, _sar_scene, _water
from Flask.modules.satellite import port_engine as pe
from Flask.modules.satellite.port_occupancy import compute_port_activity_index

FMT = '%Y-%m-%dT%H:%M:%SZ'
CYCLE = 13                    # un cycle de Sentinel-1 (12 jours) et une marge
DURBAN_AGE = 8.2              # Durban : dernier passage le 29/11 à 16:36, balayage le 07/12 à 21:39 (relevé du 08/12)


def _engine(monkeypatch, pass_age_days):
    """Fausse API Process : un seul passage radar, `pass_age_days` jours avant la requête (None : aucun) ; l'optique a
    une image claire de la veille. Renvoie les requêtes (collection, jours) et les dates des passages servis."""
    water = _water()
    zeros = np.zeros((H, W), np.uint8)
    full = np.full((H, W), 255, np.uint8)
    optical = np.dstack([np.where(water, 6, 5), np.where(water, 150, 60), np.where(water, 10, 60)]).astype(np.uint8)
    calls, passes = [], []

    def fake_process(token, payload, timeout=60):
        data = payload['input']['data'][0]
        span = data['dataFilter']['timeRange']
        end = datetime.strptime(span['to'], FMT)
        days = round((end - datetime.strptime(span['from'], FMT)).total_seconds() / 86400)
        calls.append((data['type'], days))
        if data['type'] == 'sentinel-1-grd':
            if pass_age_days is not None and pass_age_days <= days:
                passes.append((end - timedelta(days=pass_age_days)).strftime(FMT))
                return np.dstack([_sar_scene(), full, zeros]), {'dates': [passes[-1]]}
            return np.dstack([zeros, zeros, zeros]), {'dates': []}
        return optical, {'dates': [(end - timedelta(days=1)).strftime(FMT)]}

    monkeypatch.setattr(pe, 'process', fake_process)
    return calls, passes


def _port(cache, code='ZADUR'):
    """Port aux masques d'eau déjà en cache (aucune requête pour eux)."""
    port = {'code': code, 'bbox': [31.02, -29.88, 31.05, -29.85]}
    water = _water()
    freq = np.where(water, 100, 0)
    freq[:, LAND:LAND + 10] = 60                                    # quai fréquenté sur toute sa longueur
    masks = pe.masks_from_frequency(freq, np.full((H, W), 20))
    cache[f'port:watermask:{code}'] = {**{k: pe.encode_mask(m) for k, m in masks.items()},
                                       'bbox_key': pe._bbox_key(port['bbox']), 'version': pe.MASK_VERSION,
                                       'built_at': '2026-12-11T03:00:00'}
    # Masque contrôlé et validé (Q24 : sans contrôle validé, aucune mesure ; vérifié par test_port_masks_checked.py)
    cache[f'port:watermask_check:{code}'] = {'validated': True, 'reason': None, 'mask_built_at': '2026-12-11T03:00:00'}
    return port


def _store(cache):
    return lambda key, value, ttl: cache.__setitem__(key, value)


def test_sans_passage_sur_7_jours_le_dernier_passage_du_cycle_est_publie_a_part(monkeypatch):
    cache = {}
    calls, passes = _engine(monkeypatch, pass_age_days=DURBAN_AGE)
    result = pe.measure_port(_port(cache), 't', cache.get, _store(cache))

    # La valeur publiée reste celle de la fenêtre de 7 jours : absente, avec sa raison
    assert result['occupancy'] is None and result['method'] is None
    assert result['error'] == 'no_acquisition'
    assert result['sources']['s1']['error'] == 'no_acquisition'
    # Le dernier passage du cycle, mesuré de la même façon, daté, à part (avant : jamais cherché)
    cycle = result['last_cycle']
    assert cycle['window_days'] == CYCLE
    assert cycle['acquired_at'] == passes[-1]
    assert cycle['source'] == 'sentinel-1' and cycle['occupancy'] > 20
    assert ('sentinel-1-grd', CYCLE) in calls


def test_le_cycle_est_cherche_une_fois_par_jour_la_fenetre_de_7_jours_a_chaque_balayage(monkeypatch):
    cache = {}
    calls, _ = _engine(monkeypatch, pass_age_days=DURBAN_AGE)
    port = _port(cache)
    first = pe.measure_port(port, 't', cache.get, _store(cache))
    second = pe.measure_port(port, 't', cache.get, _store(cache))

    # La fenêtre de 7 jours est interrogée à chaque balayage (double puis simple polarisation) : la valeur publiée garde
    # son rythme ; le dernier passage du cycle est gardé en cache pour la journée (une requête de plus par port et par jour)
    assert calls.count(('sentinel-1-grd', pe.MEASURE_DAYS)) == 4
    assert calls.count(('sentinel-1-grd', CYCLE)) == 1
    assert second['occupancy'] is None and second['last_cycle'] == first['last_cycle']


def test_aucun_passage_sur_tout_le_cycle_est_dit_tel_quel(monkeypatch):
    cache = {}
    _engine(monkeypatch, pass_age_days=None)                       # aucun passage, même sur 13 jours
    result = pe.measure_port(_port(cache), 't', cache.get, _store(cache))
    assert result['occupancy'] is None and result['error'] == 'no_acquisition'
    assert result['last_cycle']['occupancy'] is None
    assert result['last_cycle']['error'] == 'no_acquisition' and result['last_cycle']['window_days'] == CYCLE


def test_la_requete_du_cycle_echoue_l_echec_est_dit_et_rien_n_est_garde(monkeypatch):
    cache = {}
    calls, _ = _engine(monkeypatch, pass_age_days=None)
    fake = pe.process

    def failing(token, payload, timeout=60):
        data = payload['input']['data'][0]
        span = data['dataFilter']['timeRange']
        days = round((datetime.strptime(span['to'], FMT) - datetime.strptime(span['from'], FMT)).total_seconds() / 86400)
        if data['type'] == 'sentinel-1-grd' and days == CYCLE:
            raise RuntimeError('HTTP 503')
        return fake(token, payload, timeout)

    monkeypatch.setattr(pe, 'process', failing)
    result = pe.measure_port(_port(cache), 't', cache.get, _store(cache))
    # L'échec est dit tel quel, jamais « aucun passage » ; rien n'est gardé : le balayage suivant cherche de nouveau
    assert result['occupancy'] is None and result['error'] == 'no_acquisition'
    assert result['last_cycle'] == {'occupancy': None, 'error': 'request_failed', 'source': 'sentinel-1',
                                    'window_days': CYCLE}
    assert not any(key.startswith('port:engine:cycle:') for key in cache)


def test_garde_un_passage_sur_7_jours_suffit_aucune_recherche_sur_13(monkeypatch):
    cache = {}
    calls, passes = _engine(monkeypatch, pass_age_days=2.5)
    result = pe.measure_port(_port(cache), 't', cache.get, _store(cache))
    assert result['method'] == 'sar' and result['occupancy'] > 20 and result['acquired_at'] == passes[-1]
    assert 'last_cycle' not in result
    assert {days for kind, days in calls} == {pe.MEASURE_DAYS}


def test_garde_les_entrees_des_consommateurs_ne_changent_pas():
    """Option A : la tension du fret et l'indice portuaire (lu par l'Oracle, les signaux faibles et l'archive) ne lisent
    que `occupancy` des ports mesurés au radar ; un `last_cycle` n'y change rien."""
    base = {
        'GRPIR': {'occupancy': 55.0, 'method': 'sar', 'acquired_at': '2026-12-06T04:30:00Z'},
        'DJJIB': {'occupancy': 40.0, 'method': 'sar', 'acquired_at': '2026-12-05T15:10:00Z'},
        'MAPTM': {'occupancy': 61.0, 'method': 'sar', 'acquired_at': '2026-12-07T06:00:00Z'},
        'ZADUR': {'occupancy': None, 'method': None, 'error': 'no_acquisition'},
    }
    with_cycle = {code: dict(p) for code, p in base.items()}
    with_cycle['ZADUR']['last_cycle'] = {'occupancy': 72.0, 'acquired_at': '2026-11-29T16:36:00Z',
                                         'window_days': CYCLE, 'source': 'sentinel-1'}

    assert compute_port_activity_index(with_cycle) == compute_port_activity_index(base)
    now = datetime(2026, 12, 7, 21, 39)
    common = dict(transit=None, ais_history=None, port_history=[], closes_by_symbol={}, own_history=[],
                  sdr_memory=None, now=now)
    assert ft.build(ports_all={'ports': with_cycle}, **common) == ft.build(ports_all={'ports': base}, **common)
    # Durban reste hors de la congestion : la route du Cap ne compte que Tanger Med
    radar = {code: p for code, p in with_cycle.items() if p.get('method') == 'sar'}
    assert ft.congestion_gap(radar) == 61.0 - (55.0 + 40.0) / 2
