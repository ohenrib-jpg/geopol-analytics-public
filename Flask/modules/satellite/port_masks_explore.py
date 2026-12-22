"""
Essai exploratoire des règles de construction du bassin des ports (protocole `protocols/port_water_masks.md`, B et son
amendement du 10/12/2026), hors du site : la fréquence d'eau est recalculée à la manière du moteur
(`port_engine.EVALSCRIPT_WATER_FREQ`) sur les scènes Sentinel-2 L2A du Microsoft Planetary Computer (public, sans clé,
sans quota Copernicus), puis chaque règle est confrontée à WorldCover par la règle A (`port_masks`).

Règles comparées :
- moteur : vue claire si la classe SCL n'est ni absente, ni saturée, ni ombre de nuage, ni nuage, ni cirrus ; vue « en
  eau » si SCL = eau ou MNDWI > 0,1 ; bassin si eau dans ≥ 5 % des vues claires (3 vues au moins) ;
- B : bassin si eau dans ≥ 20 % des vues et au moins 2 fois, 8 vues claires au moins, petites taches retirées ;
- B + proche infrarouge : la vue « en eau » exige en plus B03 > B08 (NDWI > 0).

Usage (environnement de travail) :
    python -m Flask.modules.satellite.port_masks_explore CODE '[w, s, e, n]' 2026-07-04 2026-11-02
"""

import io
import json
import sys
from typing import Dict

import numpy as np

from . import port_engine as engine
from . import port_masks as pm

PC = 'https://planetarycomputer.microsoft.com/api'
SCL_NOT_CLEAR = (0, 1, 3, 8, 9, 10)          # comme l'evalscript du moteur
SCL_WATER = 6
MNDWI_WATER = 0.1


def pc_items(session, bbox, start, end):
    query = {'collections': ['sentinel-2-l2a'], 'bbox': bbox, 'datetime': f'{start}/{end}', 'limit': 500}
    r = session.post(f'{PC}/stac/v1/search', json=query, timeout=60)
    r.raise_for_status()
    return [f['id'] for f in r.json().get('features', [])]


def pc_crop(session, item, bbox):
    """B03, B08, B11, SCL et masque de validité d'une scène sur l'emprise (tableau 5 × lignes × colonnes) ; None si la
    scène ne se lit pas."""
    url = (f'{PC}/data/v1/item/crop/{bbox[0]},{bbox[1]},{bbox[2]},{bbox[3]}.npy?collection=sentinel-2-l2a'
           f'&item={item}&assets=B03&assets=B08&assets=B11&assets=SCL&max_size=1000')
    r = session.get(url, timeout=120)
    if r.status_code != 200:
        return None
    return np.load(io.BytesIO(r.content), allow_pickle=False).astype(float)


def resize_nearest(a, shape):
    ri = (np.arange(shape[0]) * a.shape[0] / shape[0]).astype(int)
    ci = (np.arange(shape[1]) * a.shape[1] / shape[1]).astype(int)
    return a[np.ix_(ri, ci)]


def accumulate(scenes, shape) -> Dict[str, np.ndarray]:
    """Vues claires, vues en eau (règle du moteur) et vues en eau avec le proche infrarouge, pixel par pixel."""
    clear = np.zeros(shape, int)
    water = np.zeros(shape, int)
    water_nir = np.zeros(shape, int)
    for a in scenes:
        b3, b8, b11, scl, valid = (resize_nearest(a[i], shape) for i in range(5))
        ok = (valid > 0) & ~np.isin(scl, SCL_NOT_CLEAR)
        with np.errstate(divide='ignore', invalid='ignore'):
            mndwi = (b3 - b11) / (b3 + b11 + 1e-6)
        w = ok & ((scl == SCL_WATER) | (mndwi > MNDWI_WATER))
        clear += ok
        water += w
        water_nir += w & (b3 > b8)
    return {'clear': clear, 'water': water, 'water_nir': water_nir}


def rules(acc) -> Dict[str, tuple]:
    """(bassin, eau permanente) de chaque règle."""
    clear = acc['clear']
    out = {}
    for name, w, mn_clear, mn_freq, mn_count, clean in (
            ('moteur', acc['water'], 3, 5, 1, False),
            ('B', acc['water'], 8, 20, 2, True),
            ('B + proche infrarouge', acc['water_nir'], 8, 20, 2, True)):
        freq = 100 * w / np.maximum(clear, 1)
        basin = (clear >= mn_clear) & (freq >= mn_freq) & (w >= mn_count)
        if clean:
            basin = pm.remove_small_water(basin)
        out[name] = (basin, basin & (clear >= mn_clear) & (freq >= 95))
    return out


def explore(session, code, bbox, start, end, get_tile, template) -> Dict:
    w, h = engine.output_size(bbox)
    shape = (h, w)
    wc = pm.sample_worldcover(get_tile, template, bbox, shape)
    items = pc_items(session, bbox, start, end)
    scenes = [a for a in (pc_crop(session, it, bbox) for it in items) if a is not None]
    acc = accumulate(scenes, shape)
    out = {'port': code, 'scenes': len(items), 'read': len(scenes), 'clear_median': int(np.median(acc['clear']))}
    for name, (basin, permanent) in rules(acc).items():
        m = pm.mask_metrics(basin, permanent, wc)
        out[name] = {**{k: m[k] for k in ('T_p', 'T_b', 'T_r', 'E_m')}, 'verdict': pm.verdict(m)}
    return out


if __name__ == '__main__':
    import requests
    from PIL import Image
    s = requests.Session()
    cache = {}

    def get_tile(url):
        if url not in cache:
            r = s.get(url, timeout=60)
            cache[url] = np.array(Image.open(io.BytesIO(r.content)).convert('RGBA')) if r.status_code == 200 else None
        return cache[url]
    res = explore(s, sys.argv[1], json.loads(sys.argv[2]), sys.argv[3], sys.argv[4], get_tile,
                  pm.worldcover_template(s))
    print(json.dumps(res, ensure_ascii=False, indent=1))
