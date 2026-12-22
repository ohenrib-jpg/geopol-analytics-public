"""
Diagnostic des ports sans masque d'eau (S38 de l'audit satellite, demande de l'auteur du 11/12/2026).

Le moteur refuse un masque pour deux causes : plus de 20 % de l'emprise vue moins de 8 fois sans nuages en 120 jours, ou
un bassin de moins de 100 pixels. Sa réponse les réunissait (« moins de 8 vues claires sur plus de 20 % de l'emprise en
120 jours, ou bassin trop petit ») et ne gardait aucune valeur : sur le serveur, le 11/12/2026, Rotterdam, Anvers et
Santos étaient sans masque sans qu'on sache pourquoi. Désormais la cause et les valeurs mesurées sont gardées (dans la
réponse, dans le cache d'absence et dans la vue des ports). Aucune règle ne change : les mêmes images donnent les mêmes
masques et les mêmes absences.

Doublures : une API Process factice qui rend une image de fréquence d'eau et de vues claires. Sur le serveur, après le
déploiement et le balayage suivant :
    curl -s "https://geopolanalytics.fr/economic/api/macro/quant/ports/overview" | python3 -c "import sys,json; [print(c, p.get('reason'), p.get('mask_shortfall')) for c,p in sorted(json.load(sys.stdin)['ports'].items()) if p.get('error') == 'no_water_mask']"
"""
import numpy as np

from Flask.modules.satellite import port_engine as pe

H, W = 60, 80
PORT = {'code': 'TEST', 'bbox': [54.64, 24.80, 54.67, 24.835]}


def frequency(water_cols=40):
    freq = np.zeros((H, W), np.int32)
    freq[:, water_cols:] = 100
    freq[:, water_cols:water_cols + 10] = 60
    return freq


# ── La cause et les valeurs ─────────────────────────────────────────────────────────────────────────────────────────

def test_too_few_clear_views_is_said_with_the_unknown_share():
    clear = np.full((H, W), 20)
    clear[:, :40] = 5                                   # la moitié de l'emprise vue 5 fois
    s = pe.mask_shortfall(frequency(), clear)
    assert s['cause'] == 'clear_views'
    assert s['unknown_share'] == 0.5 and s['max_unknown_share'] == pe.MASK_MAX_UNKNOWN
    assert s['min_clear_views'] == pe.MASK_MIN_CLEAR and s['clear_views_median'] == 12.5
    assert s['window_days'] == pe.MASK_DAYS


def test_a_basin_too_small_is_said_with_its_size():
    freq = np.zeros((H, W), np.int32)
    freq[:5, :10] = 100                                 # 50 pixels d'eau seulement
    s = pe.mask_shortfall(freq, np.full((H, W), 20))
    assert s['cause'] == 'basin_too_small'
    assert s['unknown_share'] == 0.0 and s['basin_px'] < s['min_basin_px'] == 100


def test_a_buildable_mask_has_no_shortfall_and_the_masks_do_not_change():
    clear = np.full((H, W), 20)
    assert pe.mask_shortfall(frequency(), clear) is None
    masks = pe.masks_from_frequency(frequency(), clear)
    assert masks is not None and masks['basin'][:, 40:].all() and not masks['basin'][:, :40].any()


# ── Dans la réponse du moteur, le cache d'absence et la vue ───────────────────────────────────────────────────────

def _process_with_views(n):
    def process(token, payload, timeout=60):
        clear = np.full((H, W), 20)
        clear[:, :n] = 3
        return np.dstack([frequency(), clear, np.zeros((H, W))]).astype(np.uint8), {}
    return process


def test_the_port_answer_gives_the_cause_and_the_measured_values(monkeypatch):
    monkeypatch.setattr(pe, 'process', _process_with_views(48))           # 60 % de l'emprise vue 3 fois
    cache = {}
    out = pe.measure_port(PORT, 't', cache.get, lambda k, v, ttl: cache.__setitem__(k, v))
    assert out['error'] == 'no_water_mask'
    assert out['mask_shortfall']['cause'] == 'clear_views' and out['mask_shortfall']['unknown_share'] == 0.6
    assert '60 % de l\'emprise' in out['reason'] and 'vues claires' in out['reason']
    assert 'ou bassin trop petit' not in out['reason']                 # avant : les deux causes à la fois
    # gardé dans le cache d'absence : le balayage suivant le redit sans redemander les images
    assert cache['port:watermask:TEST']['shortfall']['unknown_share'] == 0.6
    again = pe.measure_port(PORT, 't', cache.get, lambda *a: None)
    assert again['mask_shortfall'] == out['mask_shortfall'] and again['reason'] == out['reason']


def test_an_absence_cached_before_the_diagnostic_says_its_cause_was_not_recorded():
    bkey = pe._bbox_key(PORT['bbox'])
    old = {'absent': True, 'bbox_key': bkey, 'version': pe.MASK_VERSION, 'built_at': '2026-12-11T05:33:00'}
    out = pe.measure_port(PORT, 't', {'port:watermask:TEST': old}.get, lambda *a: None)
    assert out['error'] == 'no_water_mask' and out['mask_shortfall'] is None
    assert 'cause non relevée' in out['reason']


def test_the_port_view_gives_the_same_reason():
    from Flask.modules.satellite import routes_ports
    bkey = pe._bbox_key(PORT['bbox'])
    shortfall = pe.mask_shortfall(frequency(), np.where(np.arange(W) < 48, 3, 20) * np.ones((H, 1), int))
    data = {'absent': True, 'bbox_key': bkey, 'version': pe.MASK_VERSION, 'built_at': '2026-12-11T05:33:00',
            'shortfall': shortfall}
    state = routes_ports.mask_state(PORT, data, None)
    assert state['state'] == 'absent' and state['shortfall'] == shortfall
    assert '60 % de l\'emprise' in state['reason']
