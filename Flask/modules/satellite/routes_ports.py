"""
Vue des ports dans le panneau satellite (protocole C de `protocols/port_water_masks.md`, demande de l'auteur du
10/12/2026 ; audit satellite, S35).

Blueprint /satellite/api/ports :
- GET /satellite/api/ports                   ports suivis : emprise, état du masque d'eau du moteur, verdict du contrôle
- GET /satellite/api/ports/<code>            un port : masque, contrôle (parts, verdict), zones, mesure publiée
- GET /satellite/api/ports/<code>/zones.png  zones du moteur en couleurs, transparentes ailleurs, emprise du masque
- GET /satellite/api/ports/<code>/nisar      derniers passages NISAR sur l'emprise (catalogue public d'ASF, 6 h)

Le moteur est lu dans son cache, comme `port_engine.measure_port` le lit (`port:watermask:<code>`,
`port:watermask_check:<code>`) : aucune requête à Copernicus, aucune reconstruction. Un masque absent, d'une autre
construction ou d'une autre emprise n'est pas affiché ; la raison est dite. Le contrôle n'est montré que s'il juge le
masque en cache (même heure de construction).

Les zones sont celles de la mesure (`port_engine.berth_zones`) : bord du bassin (0 à 20 m, écarté de la mesure), postes
réels (20 à 80 m, hors de l'eau permanente), rade (au-delà de 80 m) et eau permanente. La grille du masque est régulière
en longitude et en latitude (requête de l'API Process en EPSG:4326) ; la carte la pose sur l'emprise en Mercator : sur
quelques kilomètres, l'écart est inférieur à un pixel.
"""

import io
import logging
import time
from typing import Callable, Dict, Optional

import numpy as np
from flask import Blueprint, jsonify, send_file

from . import port_engine as engine
from .port_occupancy import STRATEGIC_PORTS

logger = logging.getLogger(__name__)

# Couleurs RGBA des zones (alpha : transparence par-dessus l'image) ; 0 = hors du bassin, transparent
ZONES = (
    ('edge', 'bord du bassin (0 à 20 m), écarté de la mesure', (148, 163, 184, 140)),
    ('open', 'rade (au-delà de 80 m du bord)', (56, 189, 248, 120)),
    ('permanent', 'eau permanente (aucun navire vu)', (30, 64, 175, 150)),
    ('berth', 'postes réels (20 à 80 m du bord)', (249, 115, 22, 190)),
)
NISAR_TTL_S = 6 * 3600
NISAR_FAIL_TTL_S = 600
NISAR_PASSES = 5


def _ports() -> Dict[str, Dict]:
    return {p['code']: p for p in STRATEGIC_PORTS}


def mask_state(port: Dict, data, check) -> Dict:
    """État du masque en cache pour la vue : 'ready' (masques décodés, contrôle s'il juge ce masque), ou la raison pour
    laquelle rien n'est affiché."""
    bkey = engine._bbox_key(port['bbox'])
    if not isinstance(data, dict):
        return {'state': 'missing', 'reason': "aucun masque en cache : le moteur le construit au prochain balayage"}
    if data.get('bbox_key') != bkey:
        return {'state': 'other_bbox', 'reason': "masque d'une autre emprise : le moteur le reconstruit"}
    if data.get('version') != engine.MASK_VERSION:
        return {'state': 'outdated', 'version': data.get('version'),
                'reason': (f"masque d'une construction antérieure (version {data.get('version')}) : le moteur ne "
                           f"l'emploie plus et le reconstruit au prochain balayage")}
    if data.get('absent'):
        return {'state': 'absent', 'tried_at': data.get('built_at'), 'shortfall': data.get('shortfall'),
                'reason': engine.no_mask_reason(data.get('shortfall'))}
    masks = engine._cached_masks(data, bkey)
    if masks is None:
        return {'state': 'unreadable', 'reason': 'masque en cache illisible'}
    out = {'state': 'ready', 'built_at': data.get('built_at'), 'window_days': data.get('window_days'),
           'version': data.get('version'), 'shape': list(masks['basin'].shape), 'masks': masks}
    if isinstance(check, dict) and check.get('mask_built_at') == data.get('built_at'):
        keys = ('validated', 'reason', 'T_p', 'T_b', 'T_r', 'E_m', 'reference', 'checked_at', 'retry')
        out['check'] = {k: check.get(k) for k in keys}
    else:
        out['check'] = None
        out['check_reason'] = "contrôle absent ou portant sur un autre masque : refait au prochain balayage"
    return out


def zone_classes(masks: Dict[str, np.ndarray]) -> np.ndarray:
    """Classe de chaque pixel (indice dans ZONES, plus 1 ; 0 hors du bassin), selon les zones de la mesure."""
    basin = masks['basin']
    z = engine.berth_zones(basin, masks['permanent'])
    out = np.zeros(basin.shape, dtype=np.uint8)
    out[basin & ~z['water']] = 1                       # bord du bassin
    out[z['open'] & ~z['permanent']] = 2               # rade
    out[z['permanent']] = 3                            # eau permanente
    out[z['berth']] = 4                                # postes réels
    return out


def zone_summary(port: Dict, classes: np.ndarray) -> Dict:
    """Surface de chaque zone (hectares), d'après la taille réelle d'un pixel de la grille du masque."""
    w, s, e, n = port['bbox']
    lat = np.radians((s + n) / 2)
    px_w = (e - w) * 111320 * np.cos(lat) / classes.shape[1]
    px_h = (n - s) * 110574 / classes.shape[0]
    out = {'pixel_m': [round(float(px_w), 1), round(float(px_h), 1)]}
    for i, (name, label, _) in enumerate(ZONES, start=1):
        count = int((classes == i).sum())
        out[name] = {'label': label, 'pixels': count, 'hectares': round(count * px_w * px_h / 10_000, 1)}
    return out


def zones_png(classes: np.ndarray) -> bytes:
    from PIL import Image
    rgba = np.zeros(classes.shape + (4,), dtype=np.uint8)
    for i, (_, _, colour) in enumerate(ZONES, start=1):
        rgba[classes == i] = colour
    buf = io.BytesIO()
    Image.fromarray(rgba, 'RGBA').save(buf, format='PNG', optimize=True)
    return buf.getvalue()


def _public(port: Dict, state: Dict) -> Dict:
    out = {'code': port['code'], 'name': port['name'], 'country': port.get('country'), 'region': port.get('region'),
           'bbox': port['bbox'], 'mask': {k: v for k, v in state.items() if k != 'masks'}}
    return out


MEASURE_FIELDS = ('occupancy', 'method', 'error', 'acquired_at', 'scanned_at', 'anchorage_ships', 'variation',
                  'variation_reason', 'variation_passes', 'estimate', 'estimate_reason')


def published_measure(cached) -> Optional[Dict]:
    """Mesure publiée du port, telle que le Quant-Lab la lit (`port:occupancy:<code>`, écrite par le balayage) :
    occupation et passage radar, ou raison de l'absence ; écart à ses passages précédents ; estimation par ses passages
    connus et dernier passage du cycle, hors indice. None si aucun balayage n'est en cache."""
    if not isinstance(cached, dict):
        return None
    out = {k: cached.get(k) for k in MEASURE_FIELDS if k in cached}
    cycle = cached.get('last_cycle')
    if isinstance(cycle, dict):
        out['last_cycle'] = {k: cycle.get(k) for k in ('occupancy', 'acquired_at', 'error') if k in cycle}
    return out


def nisar_passes(port: Dict, session=None) -> Dict:
    """Derniers passages NISAR (produits GCOV) sur l'emprise, du catalogue public d'ASF (sans clé), du plus récent au
    plus ancien. Un échec le dit."""
    from . import nisar_p0
    import requests
    session = session or requests.Session()
    products = nisar_p0.asf_products(session, port['bbox'])
    passes = nisar_p0.group_passes(products)[-NISAR_PASSES:][::-1]
    return {'success': True, 'source': "catalogue public d'ASF (NISAR, GCOV)",
            'passes': [{'at': t.isoformat(), 'date': t.date().isoformat(),
                        'collections': sorted({p.get('collectionName') for p in ps if p.get('collectionName')})}
                       for t, ps in passes]}


def create_ports_blueprint(cache_get: Optional[Callable] = None, cache_set: Optional[Callable] = None,
                           nisar: Callable = nisar_passes):
    if cache_get is None or cache_set is None:
        from Flask.utils.redis_cache import redis_get, redis_set
        cache_get, cache_set = cache_get or redis_get, cache_set or redis_set
    bp = Blueprint('satellite_ports', __name__, url_prefix='/satellite/api/ports')

    def state_of(port):
        return mask_state(port, cache_get(f"port:watermask:{port['code']}"),
                          cache_get(f"port:watermask_check:{port['code']}"))

    def unknown(code):
        return jsonify({'success': False, 'error': f'port inconnu : {code}'}), 404

    @bp.route('')
    def ports():
        try:
            return jsonify({'success': True, 'ports': [_public(p, state_of(p)) for p in STRATEGIC_PORTS]})
        except Exception as e:
            logger.error('[PORTS] liste : %s', e.__class__.__name__)
            return jsonify({'success': False, 'error': f'erreur interne ({e.__class__.__name__})'}), 500

    @bp.route('/<code>')
    def port(code):
        p = _ports().get(code.upper())
        if p is None:
            return unknown(code)
        try:
            state = state_of(p)
            body = {'success': True, **_public(p, state),
                    'legend': [{'zone': name, 'label': label, 'rgba': list(colour)} for name, label, colour in ZONES]}
            if state['state'] == 'ready':
                body['zones'] = zone_summary(p, zone_classes(state['masks']))
            body['measure'] = published_measure(cache_get(f"port:occupancy:{p['code']}"))
            return jsonify(body)
        except Exception as e:
            logger.error('[PORTS] %s : %s', code, e.__class__.__name__)
            return jsonify({'success': False, 'error': f'erreur interne ({e.__class__.__name__})'}), 500

    @bp.route('/<code>/zones.png')
    def zones(code):
        p = _ports().get(code.upper())
        if p is None:
            return unknown(code)
        state = state_of(p)
        if state['state'] != 'ready':
            return jsonify({'success': False, 'error': state['reason'], 'state': state['state']}), 404
        resp = send_file(io.BytesIO(zones_png(zone_classes(state['masks']))), mimetype='image/png')
        resp.headers['Cache-Control'] = 'public, max-age=600'
        return resp

    @bp.route('/<code>/nisar')
    def nisar_route(code):
        p = _ports().get(code.upper())
        if p is None:
            return unknown(code)
        key = f"port:nisar_passes:{p['code']}"
        cached = cache_get(key)
        if isinstance(cached, dict) and cached.get('fetched_at', 0) > time.time() - NISAR_TTL_S:
            return jsonify(cached), (200 if cached.get('success') else 502)
        try:
            body = dict(nisar(p), fetched_at=time.time())
            cache_set(key, body, NISAR_TTL_S)
            return jsonify(body)
        except Exception as e:
            body = {'success': False, 'error': f"catalogue d'ASF injoignable ({e.__class__.__name__})", 'passes': []}
            cache_set(key, dict(body, fetched_at=time.time() - NISAR_TTL_S + NISAR_FAIL_TTL_S), NISAR_FAIL_TTL_S)
            return jsonify(body), 502

    return bp
