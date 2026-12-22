"""
Essai technique de la mesure NISAR des ports (S31 ; protocole `protocols/nisar_ports.md`, P4) sur de vrais fichiers : à
lancer sur le serveur, à la main. La mesure tourne en entier, mais aucune occupation ni aucun compte de navires n'entre
dans le résultat : le protocole n'en lit aucun avant l'étalonnage (P6). Le rapport ne garde que la lecture (octets,
requêtes, fenêtre), la validité des pixels, les zones, les vues, la référence de l'eau et le recalage des masques du
moteur sur l'image.

Ports : jamais les ports témoins (Rotterdam, Anvers, Hambourg), dont les passages ne sont lus que pendant l'étalonnage.
Par défaut Shanghai (pixels de 20 m) et Singapour (10 m), le produit validé le plus récent de chacun.

Lit : le catalogue public d'ASF ; le produit, avec le jeton Earthdata (`EARTHDATA_TOKEN`, jamais affiché) ; les masques
d'eau du moteur (`port:watermask:<code>`), lus comme le moteur les lit (`Flask/utils/redis_cache.redis_get` : Redis,
puis le second niveau SQLite du site, une valeur plus vieille que trois fois sa durée de vie refusée), en lecture
seule ; le moteur du site
(`Flask/modules/satellite/port_engine.py`, celui qui a construit ces masques) ; le lecteur de P0 (`/tmp/nisar_p0.py`,
empreinte vérifiée). N'écrit que son rapport. Le rapport ne contient ni jeton, ni adresse signée.

Ce fichier se lance depuis son paquet de transfert (`/tmp/nisar_s31/`, à côté de `Flask/modules/satellite/utm.py` et
`nisar_occupancy.py`), pas depuis le site :
    cd /var/www/geopol && set -a && . ./.env && set +a && .venv/bin/python3 /tmp/nisar_s31/nisar_check.py [CODES]
"""

import hashlib
import importlib.util
import json
import os
import sqlite3
import sys
import time
from datetime import datetime, timezone

DEFAULT_CODES = ('CNSHA', 'SGSIN')
P0_PATH = '/tmp/nisar_p0.py'
P0_SHA256 = 'bb43ad84d6295d733085ea2b0ba0d2b4179a6c4c7014a5a7f27088433d97dd10'          # `4bd42f2`
ENGINE_PATH = '/var/www/geopol/Flask/modules/satellite/port_engine.py'
ENGINE_NAMES = ('decode_mask', '_cached_masks', '_bbox_key', 'MASK_VERSION', 'lee_filter', 'occupancy_metrics',
                'MIN_VALID_FRACTION')
REPORT_PATH = '/tmp/nisar_check.json'
TIER2_PATH = '/var/www/geopol/Flask/instance/redis_tier2.db'         # second niveau du cache (`redis_cache`)
TIER2_MAX_AGE_TTL = 3                                                  # règle de `redis_get`


def tiered_get(redis_get_raw, tier2_path=TIER2_PATH, now=None):
    """Lecture d'une clé comme `redis_cache.redis_get` : Redis, sinon le second niveau SQLite (ouvert en lecture
    seule), refusé au-delà de trois fois sa durée de vie. Rend (valeur, d'où elle vient)."""
    def get(key):
        try:
            value = redis_get_raw(key)
        except Exception as e:
            value = None
            redis_error = e.__class__.__name__
        else:
            redis_error = None
        if value:
            return json.loads(value), {'source': 'redis'}
        state = {'source': None, 'redis_error': redis_error} if redis_error else {'source': None}
        if not os.path.exists(tier2_path):
            return None, {**state, 'tier2': 'absent'}
        try:
            conn = sqlite3.connect(f'file:{tier2_path}?mode=ro', uri=True, timeout=10)
            try:
                row = conn.execute('SELECT value, ttl, ts FROM kv WHERE key = ?', (key,)).fetchone()
            finally:
                conn.close()
        except sqlite3.Error as e:
            return None, {**state, 'tier2': f'error: {e.__class__.__name__}'}
        if not row:
            return None, {**state, 'tier2': 'no_key'}
        age = (time.time() if now is None else now) - row[2]
        ttl = row[1] or 3600
        if age > TIER2_MAX_AGE_TTL * ttl:
            return None, {**state, 'tier2': 'expired', 'age_days': round(age / 86400, 1)}
        return json.loads(row[0]), {'source': 'sqlite', 'age_days': round(age / 86400, 1)}
    return get


def sha256_of(path):
    with open(path, 'rb') as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def choose_product(products):
    """Le produit validé le plus récent qui a une adresse ; None sinon."""
    from Flask.modules.satellite import nisar_p0 as p0
    validated = [p for p in products if p.get('collectionName') == p0.VALIDATED and p.get('url')]
    return max(validated, key=lambda p: p['startTime']) if validated else None


def mask_state(raw, bbox):
    """Ce que dit le cache du moteur pour un port, sans les masques eux-mêmes."""
    from Flask.modules.satellite import port_engine as engine
    if not isinstance(raw, dict):
        return {'present': False}
    return {'present': True, 'version': raw.get('version'), 'expected_version': engine.MASK_VERSION,
            'bbox_matches': raw.get('bbox_key') == engine._bbox_key(bbox), 'built_at': raw.get('built_at'),
            'window_days': raw.get('window_days')}


def tile_getter(session):
    """Tuiles publiques (GIBS, EOX) lues une fois chacune ; une tuile absente ou illisible vaut None."""
    import io
    import numpy as np
    from PIL import Image
    cache = {}

    def get(url):
        if url not in cache:
            try:
                r = session.get(url, timeout=60)
                cache[url] = (np.array(Image.open(io.BytesIO(r.content)).convert('RGBA'))
                              if r.status_code == 200 else None)
            except Exception:
                cache[url] = None
        return cache[url]
    return get


def check_port(code, session, env, cache_get, get_tile=None):
    from Flask.modules.satellite import nisar_occupancy as no
    from Flask.modules.satellite import nisar_p0 as p0
    if code in p0.WITNESS_PORTS:
        return {'port': code, 'error': 'witness_port_reserved_for_calibration'}
    if code not in p0.PORTS:
        return {'port': code, 'error': 'unknown_port'}
    port = {'code': code, 'bbox': p0.PORTS[code]}
    try:
        product = choose_product(p0.asf_products(session, port['bbox']))
    except Exception as e:
        return {'port': code, 'error': f'catalogue: {e.__class__.__name__}'}
    if product is None:
        return {'port': code, 'error': 'no_validated_product'}
    raw, where = cache_get(f'port:watermask:{code}')
    check, _ = cache_get(f'port:watermask_check:{code}')          # contrôle du masque (Q24) : validé ou non
    store = {f'port:watermask:{code}': raw, f'port:watermask_check:{code}': check}
    out = no.technical_check(product, port, no.engine_masks(port, store.get), env.get('EARTHDATA_TOKEN'),
                             session, get_tile=get_tile)
    out['engine_mask'] = {**mask_state(raw, port['bbox']), **where,
                          'check': {k: check.get(k) for k in ('validated', 'reason', 'mask_built_at')}
                          if isinstance(check, dict) else None}
    return out


def run(codes, session, env, cache_get, out_path=REPORT_PATH, provenance=None, get_tile=None):
    report = {'generated_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
              'protocol': 'Flask/modules/satellite/protocols/nisar_ports.md, P4 (essai technique, S31)',
              'provenance': provenance or {}, 'ports': {}}
    for code in codes:
        report['ports'][code] = check_port(code, session, env, cache_get, get_tile)
    with open(out_path, 'w', encoding='utf-8') as fh:
        json.dump(report, fh, ensure_ascii=False, indent=1)
    return report


def summary(report):
    lines = [f"Essai technique NISAR du {report['generated_at']}"]
    for key, value in (report.get('provenance') or {}).items():
        lines.append(f'  {key} : {value}')
    for code, r in report['ports'].items():
        lines.append(f"{code} : {r.get('product') or ''} {r.get('acquired_at') or ''} {r.get('track') or ''}".rstrip())
        m = r.get('engine_mask')
        if m:
            lines.append(f"  masque du moteur : {m}")
        if r.get('error') and r['error'] != 'awaiting_calibration':
            lines.append(f"  ÉCHEC : {r['error']}")
            continue
        win = r['window']
        lines.append(f"  lecture : EPSG {r['epsg']}, pixels de {r['spacing_m']:g} m, fenêtre {r['grid_px'][0]} × "
                     f"{r['grid_px'][1]}, {r['bytes_read'] / 1e6:.1f} Mo en {r['requests']} requêtes, "
                     f"{r['seconds']} s (lignes {win['rows']}, colonnes {win['cols']})")
        lines.append(f"  zones (pixels) : {r['zones_px']}")
        lines.append(f"  pixels valides : {r['valid_share']:.1%} de la fenêtre ; postes réels valides "
                     f"{r.get('valid_berth_share')} ; eau observée {r.get('observed_pct')} %")
        lines.append(f"  vues (médiane sur les postes) : {r.get('looks_median')} → filtre {r.get('speckle_filter')} ; "
                     f"référence de l'eau {r.get('water_reference_db')} dB sur {r.get('reference_px')} pixels ; "
                     f"navire : {r.get('ship_min_px')} pixels au moins")
        reg = r.get('registration') or {}
        lines.append(f"  eau gardée pour le recalage : {reg.get('main_water')} ; terre moins eau (médianes) : "
                     f"{reg.get('land_minus_water_db')} dB")
        lines.append(f"  recalage (contraste terre/eau le long de la côte, {reg.get('coast_px')} pixels de bande) : "
                     f"meilleur déplacement {reg.get('best_shift_px')} (lignes vers le sud, colonnes vers l'est), "
                     f"{reg.get('contrast_db_at_best')} dB contre {reg.get('contrast_db_at_zero')} dB sans déplacement"
                     + (f" ; {reg['error']}" if reg.get('error') else ''))
        grid, m = reg.get('grid') or {}, reg.get('max_shift_px') or 0
        if grid:
            steps = range(-m, m + 1)
            lines.append('    nord → sud (colonnes fixes) : ' + ' '.join(str(grid.get(f'{d},0')) for d in steps))
            lines.append('    ouest → est (lignes fixes) : ' + ' '.join(str(grid.get(f'0,{d}')) for d in steps))
        tc = r.get('tile_checks') or {}
        if tc.get('error'):
            lines.append(f"  contrôles sur tuiles : ÉCHEC {tc['error']}")
        for key, label in (('nisar_vs_gibs', f"A. NISAR lu ici contre GIBS (même produit, {tc.get('gibs_date')})"),
                           ('mask_vs_s2', 'B. masque du moteur contre Sentinel-2 (EOX 2025)')):
            t = tc.get(key)
            if not t:
                continue
            if t.get('error'):
                lines.append(f"  {label} : {t['error']}")
                continue
            lines.append(f"  {label} : meilleur déplacement {t['best_shift_px']} pixels de tuile (sud, est), "
                         f"corrélation {t['corr_at_zero']} sans déplacement, {t['corr_at_best']} au mieux")
            lines.append(f"    nord → sud : {' '.join(str(v) for v in t['profile_ns'])}")
            lines.append(f"    ouest → est : {' '.join(str(v) for v in t['profile_we'])}")
        lines.append(f"  coordonnées : {r.get('coordinates')}")
        lines.append(f"  état : {r.get('error')} ; {r.get('thresholds_measured')} seuils mesurés, aucun lu")
    return '\n'.join(lines)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def main(argv):
    root = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, root)
    if sha256_of(P0_PATH) != P0_SHA256:
        sys.exit(f'{P0_PATH} : empreinte inattendue (attendue {P0_SHA256[:12]}…)')
    engine = _load('Flask.modules.satellite.port_engine', ENGINE_PATH)
    missing = [n for n in ENGINE_NAMES if not hasattr(engine, n)]
    if missing:
        sys.exit(f'moteur du site sans {missing} : essai impossible avec cette version')
    _load('Flask.modules.satellite.nisar_p0', P0_PATH)
    from Flask.modules.satellite import nisar_occupancy as no
    if not os.path.abspath(no.__file__).startswith(root):
        sys.exit(f'nisar_occupancy chargé hors du paquet de transfert : {no.__file__}')
    import redis
    import requests
    rc = redis.Redis(host='localhost', port=6379, db=0, decode_responses=True, socket_timeout=5)
    cache_get = tiered_get(rc.get, TIER2_PATH)          # lecture seule, comme le moteur
    codes = tuple(argv[1].split(',')) if len(argv) > 1 else DEFAULT_CODES
    provenance = {'moteur du site': f'{ENGINE_PATH} (sha256 {sha256_of(ENGINE_PATH)[:12]})',
                  'nisar_occupancy': f'sha256 {sha256_of(no.__file__)[:12]}',
                  'utm': f"sha256 {sha256_of(os.path.join(os.path.dirname(no.__file__), 'utm.py'))[:12]}"}
    session = requests.Session()
    report = run(codes, session, os.environ, cache_get, provenance=provenance, get_tile=tile_getter(session))
    print(summary(report))
    print(f'Rapport complet : {REPORT_PATH}')


if __name__ == '__main__':
    main(sys.argv)
