"""
Étape P0 du protocole `protocols/nisar_ports.md` (mesure des ports sur le radar NISAR) : à lancer sur le serveur, à la
main, une fois. Aucune occupation n'est calculée, aucune valeur de rétrodiffusion n'est rapportée.

Ce que le script relève :
1. Catalogue public d'ASF, pour les 19 ports du moteur : passages des produits GCOV validés, provisoires et d'urgence,
   avec leurs premières et dernières dates (le choix C8 n'admet que les validés).
2. Un produit GCOV validé par port d'essai (le plus récent), lu en partie avec le jeton Earthdata : chemins, formes,
   types, découpage en blocs, valeurs de remplissage et attributs des couches ; projection et espacement ; fenêtre de
   l'emprise du port ; octets et requêtes nécessaires pour l'extraire. Sur cette fenêtre : la part des pixels de
   remplissage de HHHH et HVHV (aucune valeur), les codes du masque et leur nombre, le nombre de vues (C2).
3. Global Fishing Watch, pour les trois ports témoins : les visites au port qui couvrent l'heure de chaque passage
   validé, « à quai » ou non, par niveau de confiance (des comptes de navires).

Usage (serveur, jetons dans le `.env`, jamais affichés) :
    cd /var/www/geopol && set -a && . ./.env && set +a && .venv/bin/python3 /tmp/nisar_p0.py /tmp/nisar_p0.json
Une partie seulement (« structure » ou « gfw ») : ajouter son nom en second argument.

Dépendances : requests, numpy, h5py (à installer) ; la conversion en UTM est écrite ici (pyproj n'est pas sur le
serveur). Le rapport ne contient ni jeton,
ni adresse signée : les adresses de lecture que renvoie la NASA portent une signature temporaire, elles ne sont pas
écrites.
"""

import io
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone

ASF_SEARCH = 'https://api.daac.asf.alaska.edu/services/search/param'
GFW_EVENTS = 'https://gateway.api.globalfishingwatch.org/v3/events'
GFW_DATASET = 'public-global-port-visits-events:latest'
VALIDATED = 'NISAR_L2_GCOV_V1'
SEARCH_START = '2026-07-01T00:00:00Z'
PASS_GAP_S = 600                 # produits d'un même passage (cadres voisins) : moins de 10 minutes d'écart
WINDOW_MARGIN_M = 200            # protocole, P4
BLOCK = 4 * 1024 * 1024          # lecture par blocs de 4 Mo
GFW_MARGIN_DEG = 0.02            # environ 2 km autour de l'emprise : les mouillages de GFW sont des points
GFW_PAGE = 100
GFW_MAX_PAGES = 200
LONG_STAY_HOURS = 14 * 24        # escale longue : invisible à GFW tant qu'elle n'est pas finie

# Copié de port_occupancy.STRATEGIC_PORTS (branche du 09/12/2026) ; un test vérifie qu'ils ne divergent pas.
PORTS = {
    'CNSHA': [122.02, 30.60, 122.12, 30.655], 'SGSIN': [103.78, 1.255, 103.835, 1.285],
    'CNNGB': [121.90, 29.90, 122.00, 29.96], 'KRPUS': [128.79, 35.06, 128.835, 35.085],
    'TWKHH': [120.28, 22.59, 120.32, 22.63], 'NLRTM': [4.01, 51.94, 4.06, 51.965],
    'BEANR': [4.27, 51.30, 4.33, 51.34], 'DEHAM': [9.93, 53.51, 9.98, 53.535],
    'GRPIR': [23.565, 37.94, 23.615, 37.965], 'MAPTM': [-5.52, 35.875, -5.485, 35.895],
    'USLAX': [-118.27, 33.735, -118.22, 33.765], 'USHOU': [-95.01, 29.67, -94.975, 29.695],
    'BRSSZ': [-46.34, -23.965, -46.305, -23.94], 'PACLN': [-79.91, 9.355, -79.88, 9.38],
    'AEJEA': [55.03, 24.98, 55.08, 25.02], 'AEKHL': [54.64, 24.80, 54.67, 24.835],
    'ZADUR': [31.02, -29.89, 31.05, -29.865], 'DJJIB': [43.06, 11.58, 43.10, 11.61],
    'ILHFA': [34.98, 32.80, 35.06, 32.84],
}
STRUCTURE_PORTS = ('CNSHA', 'SGSIN', 'ZADUR', 'NLRTM')        # protocole, P0
WITNESS_PORTS = ('NLRTM', 'BEANR', 'DEHAM')                   # protocole, P6 (C3)


def parse_time(s):
    return datetime.fromisoformat(str(s).replace('Z', '+00:00')).astimezone(timezone.utc)


# ── Catalogue d'ASF ─────────────────────────────────────────────────────────────────────────────────────────────────

def bbox_polygon(b):
    w, s, e, n = b
    return f'POLYGON(({w} {s},{e} {s},{e} {n},{w} {n},{w} {s}))'


def asf_products(session, bbox, start=SEARCH_START):
    r = session.get(ASF_SEARCH, params={'dataset': 'NISAR', 'processingLevel': 'GCOV',
                                        'intersectsWith': bbox_polygon(bbox), 'start': start,
                                        'output': 'geojson', 'maxResults': 2000}, timeout=90)
    r.raise_for_status()
    return [f['properties'] for f in r.json().get('features', []) if (f.get('properties') or {}).get('startTime')]


def group_passes(products):
    """Produits → passages (début du premier produit, liste des produits), du plus ancien au plus récent."""
    passes = []
    for p in sorted(products, key=lambda x: x['startTime']):
        t = parse_time(p['startTime'])
        if passes and (t - passes[-1][0]).total_seconds() <= PASS_GAP_S:
            passes[-1][1].append(p)
        else:
            passes.append((t, [p]))
    return passes


def catalogue_summary(products):
    out = {}
    for coll in sorted({p.get('collectionName') for p in products}):
        passes = group_passes([p for p in products if p.get('collectionName') == coll])
        out[coll] = {'passes': len(passes), 'first': passes[0][0].isoformat() if passes else None,
                     'last': passes[-1][0].isoformat() if passes else None}
    return out


# ── Lecture partielle d'un fichier distant ──────────────────────────────────────────────────────────────────────────

class RangeFile(io.RawIOBase):
    """Fichier distant lu par requêtes partielles (en-tête Range), par blocs gardés en mémoire.

    La première requête porte le jeton (adresse Earthdata) et suit la redirection vers l'adresse de lecture signée ; les
    suivantes vont à cette adresse sans le jeton (une adresse signée refuse un second moyen d'authentification). Une
    signature expirée (HTTP 403) fait demander une nouvelle adresse, une fois."""

    def __init__(self, url, token, session, block=BLOCK):
        super().__init__()
        self.url, self.token, self.session, self.block = url, token, session, block
        self.pos, self.size, self.final, self.cache = 0, None, None, {}
        self.bytes_read = self.requests = 0
        self._resolve()

    def _resolve(self):
        r = self.session.get(self.url, headers={'Authorization': f'Bearer {self.token}', 'Range': 'bytes=0-0'},
                             allow_redirects=True, timeout=60, stream=True)
        self.requests += 1
        r.close()                                   # un seul octet demandé : le corps n'est pas lu
        if r.status_code != 206:                    # 200 = lecture partielle refusée : 1,2 Go ne sont pas téléchargés
            raise IOError(f'lecture partielle refusée : HTTP {r.status_code}')
        self.final = r.url
        total = (r.headers.get('Content-Range') or '').rsplit('/', 1)[-1]
        if not total.isdigit():
            raise IOError('taille du fichier inconnue (pas de Content-Range)')
        self.size = int(total)

    def _block(self, i):
        if i in self.cache:
            return self.cache[i]
        lo, hi = i * self.block, min((i + 1) * self.block, self.size) - 1
        headers = {'Range': f'bytes={lo}-{hi}'}
        if self.final == self.url:                 # pas de redirection : le jeton reste nécessaire
            headers['Authorization'] = f'Bearer {self.token}'
        for attempt in (0, 1):
            r = self.session.get(self.final, headers=headers, timeout=120, stream=True)
            self.requests += 1
            if r.status_code == 403 and attempt == 0:
                r.close()
                self._resolve()
                continue
            if r.status_code != 206:
                r.close()
                raise IOError(f'lecture partielle refusée : HTTP {r.status_code}')
            break
        self.bytes_read += len(r.content)
        self.cache[i] = r.content
        return r.content

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, offset, whence=io.SEEK_SET):
        base = {io.SEEK_SET: 0, io.SEEK_CUR: self.pos, io.SEEK_END: self.size}[whence]
        self.pos = max(0, base + offset)
        return self.pos

    def readinto(self, buf):
        n = min(len(buf), max(0, self.size - self.pos))
        got = 0
        while got < n:
            i, off = divmod(self.pos + got, self.block)
            chunk = self._block(i)[off:off + n - got]
            buf[got:got + len(chunk)] = chunk
            got += len(chunk)
        self.pos += got
        return got


# ── Structure d'un produit GCOV ─────────────────────────────────────────────────────────────────────────────────────

def _attrs(obj, limit=200):
    out = {}
    for k, v in obj.attrs.items():
        if hasattr(v, 'decode'):
            v = v.decode('utf-8', 'replace')
        if hasattr(v, 'tolist'):
            v = v.tolist()
        s = v if isinstance(v, (int, float)) else str(v)[:limit]
        out[k] = s
    return out


def find_frequency_a(h5):
    """Chemin du groupe des couches de la fréquence A (`/science/<bande>/GCOV/grids/frequencyA`), ou None."""
    science = h5.get('science')
    if science is None:
        return None
    for band in science:
        path = f'/science/{band}/GCOV/grids/frequencyA'
        if path in h5:
            return path
    return None


def describe_group(group):
    out = {}
    for name, obj in group.items():
        if hasattr(obj, 'shape'):
            out[name] = {'shape': list(obj.shape), 'dtype': str(obj.dtype), 'chunks': list(obj.chunks or []) or None,
                         'compression': obj.compression, 'fillvalue': _json_scalar(obj.fillvalue),
                         'attrs': _attrs(obj)}
        else:
            out[name] = {'group': sorted(obj.keys())}
    return out


def _json_scalar(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v)
    return None if f != f else f            # NaN → null


def find_coordinates(group):
    """Noms des jeux de coordonnées x et y du groupe (les premiers qui finissent par « coordinates »)."""
    names = {n.lower(): n for n in group.keys()}
    x = next((names[n] for n in names if n.startswith('x') and n.endswith('coordinates')), None)
    y = next((names[n] for n in names if n.startswith('y') and n.endswith('coordinates')), None)
    return x, y


def find_epsg(group):
    proj = group.get('projection')
    if proj is None:
        return None
    for key in ('epsg_code', 'epsg', 'EPSG'):
        if key in proj.attrs:
            return int(proj.attrs[key])
    try:
        v = int(proj[()])
        return v if v > 1000 else None
    except (TypeError, ValueError):
        return None


def index_window(coords, lo, hi):
    """Indices [i0, i1) des coordonnées entre lo et hi (coordonnées croissantes ou décroissantes) ; None si vide."""
    import numpy as np
    c = np.asarray(coords)
    if c.size == 0:
        return None
    lo, hi = min(lo, hi), max(lo, hi)
    inside = np.nonzero((c >= lo) & (c <= hi))[0]
    if inside.size == 0:
        return None
    return int(inside[0]), int(inside[-1]) + 1


def port_window(xc, yc, bbox, to_xy, margin=WINDOW_MARGIN_M):
    """Fenêtre (lignes, colonnes) de l'emprise d'un port, avec sa marge, sur la grille du produit ; None hors trace."""
    w, s, e, n = bbox
    xs, ys = zip(*(to_xy(lon, lat) for lon, lat in ((w, s), (w, n), (e, s), (e, n))))
    cols = index_window(xc, min(xs) - margin, max(xs) + margin)
    rows = index_window(yc, min(ys) - margin, max(ys) + margin)
    if cols is None or rows is None:
        return None
    return {'rows': list(rows), 'cols': list(cols)}


def subset_report(group, win):
    """Sur la fenêtre : part de remplissage des couches de rétrodiffusion (aucune valeur), codes du masque, vues."""
    import numpy as np
    r0, r1 = win['rows']
    c0, c1 = win['cols']
    out = {}
    for name in ('HHHH', 'HVHV'):
        if name in group:
            a = group[name][r0:r1, c0:c1]
            fill = group[name].fillvalue
            bad = ~np.isfinite(a) if a.dtype.kind == 'f' else np.zeros(a.shape, bool)
            if fill is not None and np.isfinite(fill):
                bad |= a == fill
            out[name] = {'shape': list(a.shape), 'fill_share': round(float(bad.mean()), 4)}
    if 'mask' in group:
        m = group['mask'][r0:r1, c0:c1]
        codes, n = np.unique(m, return_counts=True)
        out['mask_codes'] = {str(_json_scalar(c)): int(k) for c, k in zip(codes, n)}
    if 'numberOfLooks' in group:
        lk = group['numberOfLooks'][r0:r1, c0:c1].astype(float)
        lk = lk[np.isfinite(lk)]
        out['number_of_looks'] = ({'min': float(lk.min()), 'median': float(np.median(lk)), 'max': float(lk.max())}
                                  if lk.size else None)
    return out


def inspect_product(product, bbox, token, session, to_xy_factory):
    """Structure du produit et fenêtre du port ; toute erreur est rapportée avec sa nature, jamais l'adresse signée."""
    import h5py
    out = {'product': product.get('sceneName'), 'collection': product.get('collectionName'),
           'start': product.get('startTime'), 'track': f"{product.get('flightDirection')} "
                                                       f"{product.get('pathNumber')}/{product.get('frameNumber')}"}
    t0 = time.time()
    try:
        f = RangeFile(product['url'], token, session)
        out['file_bytes'] = f.size
        with h5py.File(f, 'r') as h5:
            path = find_frequency_a(h5)
            out['frequencyA'] = path
            if path is None:
                out['error'] = 'groupe frequencyA introuvable'
                out['top_level'] = sorted(h5.keys())
                return out
            g = h5[path]
            out['layers'] = describe_group(g)
            xname, yname = find_coordinates(g)
            epsg = find_epsg(g)
            out.update({'x_name': xname, 'y_name': yname, 'epsg': epsg})
            if not (xname and yname and epsg):
                out['error'] = 'coordonnées ou projection introuvables'
                return out
            xc, yc = g[xname][()], g[yname][()]
            out['spacing_m'] = [float(abs(xc[1] - xc[0])), float(abs(yc[1] - yc[0]))]
            win = port_window(xc, yc, bbox, to_xy_factory(epsg))
            out['window'] = win
            out['bytes_before_subset'] = f.bytes_read
            if win is None:
                out['error'] = 'emprise du port hors de la trace'
                return out
            out['subset'] = subset_report(g, win)
            out['bytes_read'], out['requests'] = f.bytes_read, f.requests
    except Exception as e:                  # rapportée, jamais tue ; le message ne contient pas l'adresse signée
        out['error'] = f'{e.__class__.__name__} : {str(e)[:160]}'
    out['seconds'] = round(time.time() - t0, 1)
    return out


# Longitude, latitude (WGS 84) → UTM (WGS 84), sans bibliothèque : pyproj n'est pas installé sur le serveur (relevé du
# 09/12/2026). Série de la projection de Mercator transverse (Snyder, « Map Projections — A Working Manual », USGS
# Professional Paper 1395, 1987, p. 61) ; écart à pyproj inférieur au millimètre sur les emprises des 19 ports (test).
# Les produits NISAR sont en UTM entre 60° S et 60° N (guide d'ASF) ; une autre projection est refusée, avec sa raison.
WGS84_A, WGS84_F, UTM_K0 = 6378137.0, 1 / 298.257223563, 0.9996


def utm_zone_of(epsg):
    """(zone, hémisphère sud) d'un code EPSG UTM WGS 84 (32601-32660, 32701-32760), sinon None."""
    if 32601 <= epsg <= 32660:
        return epsg - 32600, False
    if 32701 <= epsg <= 32760:
        return epsg - 32700, True
    return None


def lonlat_to_utm(lon, lat, zone, south):
    import math
    e2 = WGS84_F * (2 - WGS84_F)
    ep2 = e2 / (1 - e2)
    phi, lam = math.radians(lat), math.radians(lon)
    lam0 = math.radians((zone - 1) * 6 - 180 + 3)
    n = WGS84_A / math.sqrt(1 - e2 * math.sin(phi) ** 2)
    t = math.tan(phi) ** 2
    c = ep2 * math.cos(phi) ** 2
    a = math.cos(phi) * (lam - lam0)
    e4, e6 = e2 * e2, e2 ** 3
    m = WGS84_A * ((1 - e2 / 4 - 3 * e4 / 64 - 5 * e6 / 256) * phi
                   - (3 * e2 / 8 + 3 * e4 / 32 + 45 * e6 / 1024) * math.sin(2 * phi)
                   + (15 * e4 / 256 + 45 * e6 / 1024) * math.sin(4 * phi)
                   - (35 * e6 / 3072) * math.sin(6 * phi))
    x = UTM_K0 * n * (a + (1 - t + c) * a ** 3 / 6 + (5 - 18 * t + t * t + 72 * c - 58 * ep2) * a ** 5 / 120) + 500000.0
    y = UTM_K0 * (m + n * math.tan(phi) * (a * a / 2 + (5 - t + 9 * c + 4 * c * c) * a ** 4 / 24
                                           + (61 - 58 * t + t * t + 600 * c - 330 * ep2) * a ** 6 / 720))
    return x, (y + 10000000.0 if south else y)


def utm_factory(epsg):
    zone = utm_zone_of(epsg)
    if zone is None:
        raise ValueError(f'projection EPSG:{epsg} non prise en charge (UTM WGS 84 seulement)')
    return lambda lon, lat: lonlat_to_utm(lon, lat, *zone)


# ── Global Fishing Watch ────────────────────────────────────────────────────────────────────────────────────────────

def gfw_port_visits(session, token, bbox, start, end, vessel_types=None):
    """Visites au port dont la position tombe dans l'emprise élargie, toutes confiances, éventuellement d'un type de
    navire (`vessel_types`, filtre de l'API) ; (visites, tronqué)."""
    w, s, e, n = bbox
    m = GFW_MARGIN_DEG
    geometry = {'type': 'Polygon', 'coordinates': [[[w - m, s - m], [e + m, s - m], [e + m, n + m], [w - m, n + m],
                                                    [w - m, s - m]]]}
    body = {'datasets': [GFW_DATASET], 'startDate': start, 'endDate': end, 'geometry': geometry}
    if vessel_types:
        body['vesselTypes'] = list(vessel_types)
    events, offset = [], 0
    for _ in range(GFW_MAX_PAGES):
        r = session.post(GFW_EVENTS, params={'offset': offset, 'limit': GFW_PAGE}, json=body,
                         headers={'Authorization': f'Bearer {token}'}, timeout=90)
        if r.status_code not in (200, 201):
            raise IOError(f'Global Fishing Watch : HTTP {r.status_code}')
        page = r.json()
        events += page.get('entries') or []
        offset = page.get('nextOffset')
        if not offset:
            return events, False
    return events, True


def visit_counts_at(events, when, bbox=None):
    """Visites qui couvrent l'instant `when` : toutes, confiance 3 ou 4, et parmi elles « à quai ». Avec `bbox` : celles
    dont un mouillage « à quai » est dans l'emprise même du port (sans marge), et parmi elles les escales longues."""
    def covers(ev):
        try:
            return parse_time(ev['start']) <= when < parse_time(ev['end'])
        except (KeyError, ValueError, TypeError):
            return False

    def conf(ev):
        try:
            return int((ev.get('port_visit') or {}).get('confidence'))
        except (TypeError, ValueError):
            return None

    def at_dock(ev):
        pv = ev.get('port_visit') or {}
        return any((pv.get(k) or {}).get('atDock') is True
                   for k in ('startAnchorage', 'intermediateAnchorage', 'endAnchorage'))

    def at_dock_inside(ev):
        w, s, e, n = bbox
        pv = ev.get('port_visit') or {}
        for k in ('startAnchorage', 'intermediateAnchorage', 'endAnchorage'):
            a = pv.get(k) or {}
            try:
                if a.get('atDock') is True and w <= float(a['lon']) <= e and s <= float(a['lat']) <= n:
                    return True
            except (KeyError, TypeError, ValueError):
                continue
        return False

    def long_stay(ev):
        try:
            return float((ev.get('port_visit') or {}).get('durationHrs')) > LONG_STAY_HOURS
        except (TypeError, ValueError):
            return False

    live = [ev for ev in events if covers(ev)]
    sure = [ev for ev in live if (conf(ev) or 0) >= 3]
    out = {'all': len(live), 'confidence_3_4': len(sure), 'at_dock_3_4': sum(1 for ev in sure if at_dock(ev))}
    if bbox is not None:
        inside = [ev for ev in sure if at_dock_inside(ev)]
        out.update({'at_dock_3_4_in_bbox': len(inside), 'long_stays_in_bbox': sum(1 for ev in inside if long_stay(ev))})
    return out


# ── Rapport ─────────────────────────────────────────────────────────────────────────────────────────────────────────

def run(out_path, session=None, env=None, to_xy_factory=utm_factory, sections=('structure', 'gfw')):
    import requests
    session = session or requests.Session()
    env = os.environ if env is None else env
    report = {'generated_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
              'protocol': 'Flask/modules/satellite/protocols/nisar_ports.md, P0', 'catalogue': {}, 'structure': {},
              'gfw': {}, 'errors': []}
    products = {}
    for code, bbox in PORTS.items():
        try:
            products[code] = asf_products(session, bbox)
            report['catalogue'][code] = catalogue_summary(products[code])
        except Exception as e:
            report['errors'].append(f'catalogue {code} : {e.__class__.__name__}')
    token = env.get('EARTHDATA_TOKEN')
    for code in (STRUCTURE_PORTS if 'structure' in sections else ()):
        validated = [p for p in products.get(code, []) if p.get('collectionName') == VALIDATED]
        if not token:
            report['structure'][code] = {'error': "EARTHDATA_TOKEN absent de l'environnement"}
        elif not validated:
            report['structure'][code] = {'error': 'aucun produit validé au catalogue'}
        else:
            latest = max(validated, key=lambda p: p['startTime'])
            report['structure'][code] = inspect_product(latest, PORTS[code], token, session, to_xy_factory)
    gfw = env.get('GFW_API_TOKEN')
    for code in (WITNESS_PORTS if 'gfw' in sections else ()):
        passes = group_passes([p for p in products.get(code, []) if p.get('collectionName') == VALIDATED])
        if not gfw:
            report['gfw'][code] = {'error': "GFW_API_TOKEN absent de l'environnement"}
            continue
        if not passes:
            report['gfw'][code] = {'error': 'aucun passage validé'}
            continue
        start = (passes[0][0] - timedelta(days=2)).date().isoformat()
        end = (passes[-1][0] + timedelta(days=2)).date().isoformat()
        try:
            events, truncated = gfw_port_visits(session, gfw, PORTS[code], start, end)
            cargo, cargo_truncated = gfw_port_visits(session, gfw, PORTS[code], start, end, vessel_types=['CARGO'])
        except Exception as e:
            report['gfw'][code] = {'error': f'{e.__class__.__name__} : {str(e)[:120]}'}
            continue
        rows = []
        for t, _ in passes:
            row = {'at': t.isoformat(), **visit_counts_at(events, t, PORTS[code])}
            row['cargo_at_dock_3_4_in_bbox'] = visit_counts_at(cargo, t, PORTS[code])['at_dock_3_4_in_bbox']
            rows.append(row)
        report['gfw'][code] = {'visits': len(events), 'truncated': truncated, 'visits_cargo': len(cargo),
                               'truncated_cargo': cargo_truncated, 'passes': rows}
    with open(out_path, 'w', encoding='utf-8') as fh:
        json.dump(report, fh, ensure_ascii=False, indent=1)
    return report


def summary(report):
    lines = [f"Rapport P0 du {report['generated_at']}"]
    for code, cat in report['catalogue'].items():
        parts = [f"{k} {v['passes']} ({(v['first'] or '')[:10]} → {(v['last'] or '')[:10]})" for k, v in cat.items()]
        lines.append(f"  {code} : " + ' ; '.join(parts))
    for code, s in report['structure'].items():
        if s.get('error'):
            lines.append(f"  structure {code} : ERREUR {s['error']}")
        else:
            sub = s.get('subset') or {}
            fill = (sub.get('HHHH') or {}).get('fill_share')
            lines.append(f"  structure {code} : EPSG {s.get('epsg')}, pixels {s.get('spacing_m')}, "
                         f"fenêtre {s.get('window')}, {s.get('bytes_read')} octets en {s.get('requests')} requêtes, "
                         f"remplissage HH {fill}, masque {sub.get('mask_codes')}, vues {sub.get('number_of_looks')}")
    for code, g in report['gfw'].items():
        if g.get('error'):
            lines.append(f"  GFW {code} : ERREUR {g['error']}")
        else:
            cut = ' (tronqué)' if g['truncated'] or g.get('truncated_cargo') else ''
            lines.append(f"  GFW {code} : {g['visits']} visites, dont {g.get('visits_cargo')} de cargos{cut}")
            for key, label in (('at_dock_3_4', 'à quai, emprise + 2 km'), ('at_dock_3_4_in_bbox', 'à quai, emprise'),
                               ('cargo_at_dock_3_4_in_bbox', 'cargos à quai, emprise'),
                               ('long_stays_in_bbox', 'dont escales de plus de 14 j')):
                lines.append(f"    {label} : {[p.get(key) for p in g['passes']]}")
    lines += [f"  erreur : {e}" for e in report['errors']]
    return '\n'.join(lines)


if __name__ == '__main__':
    path = sys.argv[1] if len(sys.argv) > 1 else '/tmp/nisar_p0.json'
    chosen = tuple(sys.argv[2].split(',')) if len(sys.argv) > 2 else ('structure', 'gfw')
    print(summary(run(path, sections=chosen)))
    print(f'Rapport complet : {path}')
