"""
Conversion longitude, latitude (WGS 84) ↔ UTM (WGS 84), sur des tableaux numpy, sans bibliothèque de projection.

`pyproj` n'est pas installé sur le serveur (relevé du 09/12/2026, audit satellite § 37.6). Les produits radar NISAR sont
en UTM entre 60° S et 60° N (guide d'ASF) ; les masques d'eau du moteur des ports sont sur une grille en longitude et
latitude. Séries de la projection de Mercator transverse : Snyder, « Map Projections — A Working Manual », USGS
Professional Paper 1395 (1987), p. 61 (directe) et p. 63-64 (inverse). Écart à pyproj : moins d'un millimètre sur les
emprises des ports (tests).
"""

import numpy as np

WGS84_A, WGS84_F, UTM_K0 = 6378137.0, 1 / 298.257223563, 0.9996
_E2 = WGS84_F * (2 - WGS84_F)
_EP2 = _E2 / (1 - _E2)


def utm_zone_of(epsg):
    """(zone, hémisphère sud) d'un code EPSG UTM WGS 84 (32601-32660, 32701-32760), sinon None."""
    if 32601 <= epsg <= 32660:
        return epsg - 32600, False
    if 32701 <= epsg <= 32760:
        return epsg - 32700, True
    return None


def _central_meridian(zone):
    return np.radians((zone - 1) * 6 - 180 + 3)


def to_utm(lon, lat, zone, south):
    """Longitude, latitude (degrés) → x, y (mètres) ; scalaires ou tableaux."""
    lon, lat = np.asarray(lon, dtype=float), np.asarray(lat, dtype=float)
    e2, e4, e6, ep2 = _E2, _E2 ** 2, _E2 ** 3, _EP2
    phi, lam = np.radians(lat), np.radians(lon)
    n = WGS84_A / np.sqrt(1 - e2 * np.sin(phi) ** 2)
    t = np.tan(phi) ** 2
    c = ep2 * np.cos(phi) ** 2
    a = np.cos(phi) * (lam - _central_meridian(zone))
    m = WGS84_A * ((1 - e2 / 4 - 3 * e4 / 64 - 5 * e6 / 256) * phi
                   - (3 * e2 / 8 + 3 * e4 / 32 + 45 * e6 / 1024) * np.sin(2 * phi)
                   + (15 * e4 / 256 + 45 * e6 / 1024) * np.sin(4 * phi)
                   - (35 * e6 / 3072) * np.sin(6 * phi))
    x = UTM_K0 * n * (a + (1 - t + c) * a ** 3 / 6 + (5 - 18 * t + t * t + 72 * c - 58 * ep2) * a ** 5 / 120) + 500000.0
    y = UTM_K0 * (m + n * np.tan(phi) * (a * a / 2 + (5 - t + 9 * c + 4 * c * c) * a ** 4 / 24
                                         + (61 - 58 * t + t * t + 600 * c - 330 * ep2) * a ** 6 / 720))
    return x, (y + 10000000.0 if south else y)


def from_utm(x, y, zone, south):
    """x, y (mètres) → longitude, latitude (degrés) ; scalaires ou tableaux."""
    x, y = np.asarray(x, dtype=float) - 500000.0, np.asarray(y, dtype=float)
    if south:
        y = y - 10000000.0
    e2, e4, e6, ep2 = _E2, _E2 ** 2, _E2 ** 3, _EP2
    m = y / UTM_K0
    mu = m / (WGS84_A * (1 - e2 / 4 - 3 * e4 / 64 - 5 * e6 / 256))
    e1 = (1 - np.sqrt(1 - e2)) / (1 + np.sqrt(1 - e2))
    phi1 = (mu + (3 * e1 / 2 - 27 * e1 ** 3 / 32) * np.sin(2 * mu)
            + (21 * e1 ** 2 / 16 - 55 * e1 ** 4 / 32) * np.sin(4 * mu)
            + (151 * e1 ** 3 / 96) * np.sin(6 * mu)
            + (1097 * e1 ** 4 / 512) * np.sin(8 * mu))
    s1, c1_, t1_ = np.sin(phi1), np.cos(phi1), np.tan(phi1)
    c1 = ep2 * c1_ ** 2
    t1 = t1_ ** 2
    n1 = WGS84_A / np.sqrt(1 - e2 * s1 ** 2)
    r1 = WGS84_A * (1 - e2) / (1 - e2 * s1 ** 2) ** 1.5
    d = x / (n1 * UTM_K0)
    lat = phi1 - (n1 * t1_ / r1) * (d * d / 2 - (5 + 3 * t1 + 10 * c1 - 4 * c1 * c1 - 9 * ep2) * d ** 4 / 24
                                    + (61 + 90 * t1 + 298 * c1 + 45 * t1 * t1 - 252 * ep2 - 3 * c1 * c1) * d ** 6 / 720)
    series = (d - (1 + 2 * t1 + c1) * d ** 3 / 6
              + (5 - 2 * c1 + 28 * t1 - 3 * c1 * c1 + 8 * ep2 + 24 * t1 * t1) * d ** 5 / 120)
    lon = _central_meridian(zone) + series / c1_
    return np.degrees(lon), np.degrees(lat)
