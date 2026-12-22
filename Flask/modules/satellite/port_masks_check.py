"""
Contrôle des masques d'eau des 19 ports contre ESA WorldCover 2021 (protocole `protocols/port_water_masks.md`, partie
A), à lancer sur le serveur, à la main. Lit les masques du moteur comme le moteur les lit (Redis, puis le second niveau
SQLite, en lecture seule), WorldCover sur le Planetary Computer (public, sans clé), le moteur du site par son chemin et
la liste des ports dans le lecteur de P0 (`/tmp/nisar_p0.py`, empreinte vérifiée). N'écrit que son rapport. Aucune
occupation n'est lue, aucune requête n'est faite à Copernicus.

Se lance depuis le paquet de transfert (`/tmp/nisar_s31/`, à côté de `Flask/modules/satellite/port_masks.py` et
`nisar_check.py`) :
    cd /var/www/geopol && .venv/bin/python3 /tmp/nisar_s31/port_masks_check.py [CODES]
"""

import json
import os
import sys
from datetime import datetime, timezone

REPORT_PATH = '/tmp/port_masks_check.json'


def run(ports, cache_get, wc_for_port, out_path=REPORT_PATH, provenance=None):
    """`ports` : {code: bbox} ; `cache_get(key)` → (valeur, provenance) ; `wc_for_port(bbox)` → fonction de la forme
    du masque vers ses classes WorldCover."""
    from Flask.modules.satellite import port_masks as pm
    report = {'generated_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
              'protocol': 'Flask/modules/satellite/protocols/port_water_masks.md, A',
              'rule': {'T_p': pm.MAX_T_BERTH, 'T_b': pm.MAX_T_BASIN, 'T_r': pm.MAX_T_OPEN, 'E_m': pm.MAX_E_MISSED},
              'provenance': provenance or {}, 'ports': {}}
    for code, bbox in ports.items():
        raw, where = cache_get(f'port:watermask:{code}')
        try:
            out = pm.check_port({'code': code, 'bbox': bbox}, raw, wc_for_port(bbox))
        except Exception as e:                      # un port en échec le dit, les autres sont contrôlés
            out = {'port': code, 'error': f'{e.__class__.__name__}: {str(e)[:120]}'}
        out['cache'] = where
        report['ports'][code] = out
    with open(out_path, 'w', encoding='utf-8') as fh:
        json.dump(report, fh, ensure_ascii=False, indent=1)
    return report


def _pct(v):
    return '  —  ' if v is None else f'{v * 100:4.0f} %'


def summary(report):
    r = report['rule']
    lines = [f"Contrôle des masques d'eau du {report['generated_at']} (WorldCover 2021) ; règle A : postes T_p ≤ "
             f"{r['T_p']:.0%}, bassin T_b ≤ {r['T_b']:.0%}, rade T_r ≤ {r['T_r']:.0%}, eau manquée E_m ≤ "
             f"{r['E_m']:.0%}"]
    for key, value in (report.get('provenance') or {}).items():
        lines.append(f'  {key} : {value}')
    lines.append('port   construit   source   T_p    T_b    T_r    E_m    verdict | exploratoire (≥ 25 %, nettoyé) '
                 'T_p T_b T_r')
    ok = 0
    for code, p in report['ports'].items():
        cache = p.get('cache') or {}
        src = f"{cache.get('source') or '—'}"
        if p.get('error'):
            lines.append(f"{code:6} {'':11} {src:8} ÉCHEC : {p['error']} {cache.get('tier2') or ''}".rstrip())
            continue
        c, v, x = p['current'], p['verdict'], p['exploratory_legacy_25_cleaned']
        ok += bool(v['validated'])
        state = 'validé' if v['validated'] else f"NON VALIDÉ ({v['reason']})"
        lines.append(f"{code:6} {str(p.get('built_at') or '')[:10]:11} {src:8} {_pct(c['T_p'])} {_pct(c['T_b'])} "
                     f"{_pct(c['T_r'])} {_pct(c['E_m'])} {state} | {_pct(x['T_p'])} {_pct(x['T_b'])} "
                     f"{_pct(x['T_r'])}")
    lines.append(f'{ok} masque(s) validé(s) sur {len(report["ports"])}')
    return '\n'.join(lines)


def main(argv):
    root = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, root)
    from Flask.modules.satellite import nisar_check as nc
    if nc.sha256_of(nc.P0_PATH) != nc.P0_SHA256:
        sys.exit(f'{nc.P0_PATH} : empreinte inattendue (attendue {nc.P0_SHA256[:12]}…)')
    engine = nc._load('Flask.modules.satellite.port_engine', nc.ENGINE_PATH)
    missing = [n for n in ('decode_mask', '_cached_masks', '_bbox_key', 'berth_zones') if not hasattr(engine, n)]
    if missing:
        sys.exit(f'moteur du site sans {missing} : contrôle impossible avec cette version')
    p0 = nc._load('Flask.modules.satellite.nisar_p0', nc.P0_PATH)
    from Flask.modules.satellite import port_masks as pm
    if not os.path.abspath(pm.__file__).startswith(root):
        sys.exit(f'port_masks chargé hors du paquet de transfert : {pm.__file__}')
    import redis
    import requests
    rc = redis.Redis(host='localhost', port=6379, db=0, decode_responses=True, socket_timeout=5)
    cache_get = nc.tiered_get(rc.get, nc.TIER2_PATH)              # lecture seule, comme le moteur
    session = requests.Session()
    template = pm.worldcover_template(session)
    get_tile = nc.tile_getter(session)
    codes = argv[1].split(',') if len(argv) > 1 else list(p0.PORTS)
    ports = {c: p0.PORTS[c] for c in codes if c in p0.PORTS}
    provenance = {'moteur du site': f'{nc.ENGINE_PATH} (sha256 {nc.sha256_of(nc.ENGINE_PATH)[:12]})',
                  'port_masks': f'sha256 {nc.sha256_of(pm.__file__)[:12]}'}
    report = run(ports, cache_get, lambda bbox: (lambda shape: pm.sample_worldcover(get_tile, template, bbox, shape)),
                 provenance=provenance)
    print(summary(report))
    print(f'Rapport complet : {REPORT_PATH}')


if __name__ == '__main__':
    main(sys.argv)
