"""
Agrégation des détections de feux actifs NASA FIRMS en grille — couche « Feux actifs » de /map (audit A4).

Avant : la 2D et la 3D téléchargeaient les ~36 000 détections brutes d'un jour (7,7 Mo), chacune par son propre chemin,
les triaient dans le navigateur et n'en affichaient que 8 000 : les feux les plus faibles disparaissaient sans le dire, et
deux écrans pouvaient montrer des feux différents. Désormais une tâche Celery (toutes les 30 min) agrège les détections en
cellules de 0,5° (≈ 55 km) et dépose le résultat dans Redis ; la 2D et la 3D lisent LA MÊME réponse (quelques centaines de ko).

Une cellule = un point : position (barycentre pondéré par la puissance), nombre de détections, puissance radiative totale
et maximale (FRP, en MW), détections de confiance élevée, dernière acquisition. Les détections de confiance faible (VIIRS
« l », MODIS < 30) sont écartées ET comptées dans les métadonnées. Sans dépendance à Flask, Celery ni Redis (testé seul).

Lecture : la puissance totale d'une cellule mesure l'énergie rayonnée par les feux qu'elle contient, pas leur nombre ni leur
surface ; une cellule de nombreux petits feux agricoles peut dépasser un seul grand feu de forêt.

Sources (audit satellite du 07/12/2026, 0.1) : VIIRS de NOAA-20 et NOAA-21, fusionnés, sur les 24 dernières heures
glissantes (l'API FIRMS sert des jours UTC calendaires : la grille était vide ou presque chaque nuit après minuit UTC).
Avec deux satellites, un feu vu aux deux passages compte deux détections. Une source qui ne renvoie aucune détection sur
le monde entier en 24 h est en échec (zéro n'y est pas une mesure) ; si les deux le sont, pas de grille.
"""

import math
from collections import Counter
from datetime import datetime
from typing import Iterable, Optional

from .services.firms_service import DEFAULT_SOURCES, EMPTY_REASON

CELL_DEG = 0.5            # taille de cellule (degrés)
MAX_CELLS = 6000          # plafond de sécurité : les cellules les plus puissantes d'abord (le total est conservé dans les métadonnées)
WORLD_BBOX = '-180,-90,180,90'
GRID_SOURCE = '+'.join(DEFAULT_SOURCES)
LOW, NOMINAL, HIGH = 'low', 'nominal', 'high'


def confidence_class(conf) -> str:
    """Classe de confiance d'une détection : VIIRS (l / n / h) ou MODIS (0-100). Inconnue → nominale (on n'écarte
    jamais ce qu'on ne sait pas classer)."""
    if conf is None:
        return NOMINAL
    s = str(conf).strip().lower()
    if s in ('l', 'low'):
        return LOW
    if s in ('h', 'high'):
        return HIGH
    if s in ('n', 'nominal'):
        return NOMINAL
    try:
        v = float(s)
    except ValueError:
        return NOMINAL
    return LOW if v < 30 else (HIGH if v >= 80 else NOMINAL)


def _hhmm(t) -> str:
    """Heure d'acquisition FIRMS (« 33 » = 00:33) → '0033'."""
    s = ''.join(ch for ch in str(t or '') if ch.isdigit())
    return s.zfill(4)[-4:] if s else '0000'


def detection_position(f: dict) -> Optional[tuple]:
    """(longitude, latitude) d'une détection GeoJSON, ou None si elles sont illisibles ou hors des bornes."""
    try:
        lon, lat = f['geometry']['coordinates'][:2]
        lon, lat = float(lon), float(lat)
    except (KeyError, TypeError, ValueError, IndexError):
        return None
    if not (math.isfinite(lat) and math.isfinite(lon)) or abs(lat) > 90 or abs(lon) > 180:
        return None
    return lon, lat


def cell_key(lon: float, lat: float, cell_deg: float = CELL_DEG) -> tuple:
    """Cellule de la grille qui contient le point (rangée depuis le pôle Sud, colonne depuis l'antiméridien)."""
    return math.floor((lat + 90.0) / cell_deg), math.floor((lon + 180.0) / cell_deg)


def aggregate_detections(features: Iterable[dict], cell_deg: float = CELL_DEG, max_cells: int = MAX_CELLS,
                         generated_at: Optional[datetime] = None, source: str = GRID_SOURCE, days: int = 1,
                         sources: Optional[dict] = None, window: Optional[dict] = None) -> dict:
    """GeoJSON FeatureCollection de cellules à partir des détections brutes (Point + frp/confidence/acq_date/acq_time).

    `sources` (statut de chaque source FIRMS) et `window` (début, fin, heures) sont recopiés dans les métadonnées ;
    `by_satellite` compte les détections retenues par satellite, `latest_by_satellite` donne la dernière acquisition de
    chacun (santé des sources, audit satellite 0.6). `acq_latest` porte sur toutes les cellules, pas sur les seules
    cellules affichées : la plus récente peut être une petite cellule écartée par le plafond.
    """
    cells: dict = {}
    by_satellite: Counter = Counter()
    latest_by_satellite: dict = {}
    total = dropped_low = invalid = 0
    for f in features:
        total += 1
        pos = detection_position(f)
        if pos is None:
            invalid += 1
            continue
        lon, lat = pos
        p = f.get('properties') or {}
        klass = confidence_class(p.get('confidence'))
        if klass == LOW:
            dropped_low += 1
            continue
        try:
            frp = float(p.get('frp'))
            frp = frp if math.isfinite(frp) and frp > 0 else 0.0
        except (TypeError, ValueError):
            frp = 0.0
        sat = p.get('satellite') or 'inconnu'
        by_satellite[sat] += 1
        acq = (str(p.get('acq_date') or ''), _hhmm(p.get('acq_time')))
        if acq[0]:
            latest_by_satellite[sat] = max(latest_by_satellite.get(sat, acq), acq)
        key = cell_key(lon, lat, cell_deg)
        c = cells.get(key)
        if c is None:
            c = cells[key] = {'n': 0, 'frp': 0.0, 'frp_max': 0.0, 'w': 0.0, 'lat': 0.0, 'lon': 0.0, 'high': 0, 'acq': ('', '0000')}
        w = max(frp, 0.1)                                     # une détection sans puissance pèse peu mais existe
        c['n'] += 1
        c['frp'] += frp
        c['frp_max'] = max(c['frp_max'], frp)
        c['w'] += w
        c['lat'] += lat * w
        c['lon'] += lon * w
        c['high'] += klass == HIGH
        c['acq'] = max(c['acq'], acq)

    out = []
    for c in cells.values():
        out.append({
            'type': 'Feature',
            'geometry': {'type': 'Point', 'coordinates': [round(c['lon'] / c['w'], 4), round(c['lat'] / c['w'], 4)]},
            'properties': {
                'count': c['n'], 'frp_total': round(c['frp'], 1), 'frp_max': round(c['frp_max'], 1),
                'high_confidence': c['high'], 'acq_date': c['acq'][0], 'acq_time': c['acq'][1],
            },
        })
    out.sort(key=lambda f: f['properties']['frp_total'], reverse=True)
    cells_total = len(out)
    latest = max(((f['properties']['acq_date'], f['properties']['acq_time']) for f in out), default=('', ''))
    out = out[:max_cells]
    return {
        'type': 'FeatureCollection',
        'features': out,
        'metadata': {
            'source': source, 'days': days, 'cell_deg': cell_deg,
            'kept_confidence': [NOMINAL, HIGH],          # la série thermique d'OMEGA vérifie cette règle (0.2 b, T4)
            'detections_total': total, 'detections_kept': total - dropped_low - invalid,
            'low_confidence_dropped': dropped_low, 'invalid_dropped': invalid,
            'cells_total': cells_total, 'cells_shown': len(out),
            'frp_total_mw': round(sum(f['properties']['frp_total'] for f in out), 1),
            'acq_latest': (f"{latest[0]} {latest[1][:2]}:{latest[1][2:]}" if latest[0] else None),
            'generated_at': (generated_at or datetime.utcnow()).isoformat(),
            'by_satellite': dict(by_satellite),
            'latest_by_satellite': {sat: f"{d} {t[:2]}:{t[2:]}" for sat, (d, t) in sorted(latest_by_satellite.items())},
            **({'sources': sources} if sources is not None else {}),
            **({'window': window} if window is not None else {}),
        },
    }


def build_world_grid(service, generated_at: Optional[datetime] = None, slstr_service=None) -> dict:
    """Grille mondiale des 24 dernières heures, NOAA-20 et NOAA-21 fusionnés (sans Flask, Celery ni Redis).

    Avec `slstr_service` (EUMETViewFRPService), les métadonnées portent le contrôle croisé FIRMS / Sentinel-3 SLSTR
    (`cross_check`, voir cross_check.py), calculé sur toutes les détections retenues, avant le plafond de cellules. Un
    échec d'EUMETView ne touche pas la grille : le contrôle est alors absent, avec sa raison.

    Returns:
        {'grid': FeatureCollection ou None, 'reason': None | 'empty' (toutes les sources muettes sur le monde entier)
         | 'sources' (toutes en échec, raisons dans `detail`), 'detail': texte, 'sources': statut par source}
    """
    raw = service.get_active_fires(WORLD_BBOX, days=1, source=DEFAULT_SOURCES, empty_is_failure=True)
    meta = raw.get('metadata') or {}
    statuses = meta.get('sources') or {}
    if not raw.get('success'):
        all_empty = bool(statuses) and all(st.get('error') == EMPTY_REASON for st in statuses.values())
        return {'grid': None, 'reason': 'empty' if all_empty else 'sources', 'detail': raw.get('error'),
                'sources': statuses}
    window = {k: meta.get(k) for k in ('window_start', 'window_end', 'window_hours')}
    features = raw.get('features') or []
    grid = aggregate_detections(features, generated_at=generated_at, source=GRID_SOURCE, days=1,
                                sources=statuses, window=window)
    grid['metadata']['bbox'] = WORLD_BBOX       # emprise demandée, dite : la série thermique d'OMEGA la vérifie (0.2 b)
    if slstr_service is not None:
        from .cross_check import METHOD, cross_check
        try:
            slstr = slstr_service.get_hotspots('slstr', WORLD_BBOX, hours=24, empty_is_failure=True)
            grid['metadata']['cross_check'] = cross_check(features, statuses, window, slstr)
        except Exception as e:                  # EUMETView injoignable : la grille FIRMS reste valable
            grid['metadata']['cross_check'] = {'success': False, 'error': f'EUMETView : {e.__class__.__name__}',
                                               'method': METHOD}
    return {'grid': grid, 'reason': None, 'detail': None, 'sources': statuses}
