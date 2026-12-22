# Flask/tasks/sdr_tasks.py
"""
Tâches Celery — Radio Sensing Passif Distribué / Ionospheric Channel Sounding
==============================================================================
Dernière mise à jour : 2026-09-03 (Phase 6 — Calibration adaptative)

Phase 6 — Calibration adaptative (4 axes) :
  6A  EMA adaptative : lissage exponentiel des facteurs de correction,
      alpha Kp-adaptatif (0.40 calme → 0.10 perturbé).
      Redis: sdr:calibration:ema (TTL 4h)
  6A+ Kp hysteresis : mode HOLD (Kp>=4, gel calibration),
      RECOVERY (Kp<4, alpha ultra-prudent), NORMAL (Kp<3.5).
      Redis: sdr:calibration:kp_mode (TTL 2h)
  6B  Poches SNR dynamiques : en période perturbée, identifie les
      2-3 fréquences avec le meilleur SNR médian × stabilité.
      Remplace les bandes fixes quand Kp >= 3.5.
  6C  Corrélation spatiale : vote inter-régions (americas/europe/asia).
      Anomalie mono-région = artefact probable → confidence × 0.5.
      Anomalie multi-régions = confirmée → confidence × 1.1.

═══════════════════════════════════════════════════════════════════
PARADIGME : RADAR IONOSPHÉRIQUE OPPORTUNISTE SANS ÉMISSION
═══════════════════════════════════════════════════════════════════

Au lieu d'émettre pour sonder l'ionosphère, on exploite des signaux
de référence stables existants (émetteurs d'heure, balises HF) dont
la position est connue avec précision. Le réseau de récepteurs KiwiSDR
distribués observe passivement ces signaux, permettant de mesurer
l'état du canal ionosphérique sur des trajets réels.

  signal_reçu = émission_connue × canal_ionosphérique(H)
  → mesure de H → skip distance réelle → triangulation calibrée


═══════════════════════════════════════════════════════════════════
ARCHITECTURE EN COUCHES (état 2026-05-01)
═══════════════════════════════════════════════════════════════════

COUCHE 1 — VÉRITÉ TERRAIN IONOSPHÉRIQUE (Space Weather)
  fetch_space_weather  [queue: celery, */15 min, offset :03/:18/:33/:48]
  Redis: sdr:space_weather:latest  TTL 20 min

  Sources par priorité décroissante :
  ① NOAA SWPC (global, JSON REST, sans auth)
     • Kp index (perturbation géomagnétique) — seuil 5 = disturbed
     • F10.7 cm flux solaire — proxy activité ionosphérique
     • X-ray flux GOES — détection éruptions (classe C/M/X)
     • Échelles G/S/R (1-5) — standardisées NOAA
     • SEP protons >10 MeV J+1/J+2/J+3 (solar_probabilities.json) ← Phase 5F
  ①b GFZ Potsdam (public, ASCII, sans auth)                       ← Phase 5F
     • Hp60 index (résolution 1h vs 3h pour Kp) — granularité ×3
     • ap60 equivalent amplitude — seuils identiques à Kp
  ①c ISWA/CCMC (public, data tree)                                ← Phase 5F
     • SEPForecast BIRA-IASB — prévisions particules solaires énergétiques
  ② TechTIDE EIS / réseau DIAS (Europe, sans auth, CC BY) ← Phase 5E-2
     • foF2 autoscalée horaire depuis ionosondes réelles
     • 9 stations : Athens, Juliusruh, Chilton, Dourbes, Ebre,
                    Pruhonice, Rome, Sopron, TromsoD
     • Couverture -10°W→40°E, 34°N→80°N, modèle SIRMUP+CCIR
     • API : techtide-srv-pub.space.noa.gr:8443/api/ (SSL non-CA)
     • Flow : /products/eis/list/ → pubid → /data/fof2ncascii/{pubid}
  ③ GIRO/DIDBase UML (global, ~13 ionosondes, ASCII)
     • foF2 mesurée par 13 ionosondes réparties mondialement
     • Lacunes fréquentes hors heures pleines — fallback vers ④
  ④ Formule empirique F10.7 (fallback universel, tout point lat/lon)
     • base = 2.0 + 0.018 × F10.7
     • + facteur latitude (anomalie d'Appleton) + facteur diurne (cos)
     • Précision ±1.5 MHz en conditions calmes

  État ionosphérique : normal / disturbed (Kp≥5) / blackout (R≥3, X1+)
  Priorité foF2 par station KiwiSDR : EIS (<800 km) > GIRO (<1000 km) > empirique

COUCHE 2 — CALIBRATION PASSIVE WWV/CHU/RWM/BPM (Channel Sounding)
  channel_calibration_scan  [queue: celery, */30 min, offset :05]
  Redis: sdr:channel:calibration  TTL 90 min

  Signaux de référence (position émetteur connue au mètre) :
    ── Signaux horaires HF (haute puissance, 24h/24) ──
    WWV   Fort Collins CO  (40.677°N, 105.040°W)  2.5/5/10/15/20 MHz  10 kW
    WWVH  Kauai HI         (21.994°N, 159.769°W)  2.5/5/10/15 MHz     2.5 kW
    CHU   Ottawa CA        (45.298°N,  75.753°W)  3.33/7.85/14.67 MHz 10 kW
    RWM   Moscou RU        (55.729°N,  37.630°E)  4.996/9.996/14.996  10 kW
    BPM   Xi'an CN         (34.440°N, 109.526°E)  2.5/5/10 MHz        10 kW
    LOL   Buenos Aires AR  (34.617°S,  58.367°W)  5/10/15 MHz          2 kW
    BSF   Zhongli TW       (24.905°N, 121.165°E)  5/10/15 MHz          2 kW
    HLA   Daejeon KR       (36.384°N, 127.374°E)  5 MHz                2 kW
    YVTO  Caracas VE       (10.503°N,  66.914°W)  5 MHz                1 kW
    UVB-76 Pskov RU        (60.000°N,  29.620°E)  4.625 MHz           10 kW
    ── Balises NCDXF/IARU (100 W, rotation 3 min, 14-28 MHz) ──
    LU4AA Buenos Aires AR · VK6RBP Perth AU · JA2IGY Japon JP
    ZL6B  N-Zélande NZ · 4X6TU Tel Aviv IL · CS3B Madère PT
    OA4B  Lima PE

  Méthode :
    skip_réel = haversine(station_KiwiSDR, émetteur)  ← vérité terrain
    skip_estimé = _estimate_skip_km(freq, zone_solaire, lat)  ← modèle
    correction_factor = skip_réel / skip_estimé
    → agrégé par bande (LF/MW/HF-Low/HF-Mid/HF-High) pondéré par qualité signal

  Modèle calibré (_estimate_skip_km_calibrated) :
    Priorité : station-spécifique > par bande > théorique
    Impact : confidence_km × 0.85 si ≥50% stations calibrées

COUCHE 3 — SCAN FFT SPECTRAL (Détection anomalies)
  fft_spectrum_scan  [queue: celery, */10 min]
  Redis: sdr:fft:latest  TTL 12 min

  Pipeline :
    scan_parallel_sync() → max_power_db par fréquence par station
    → zone solaire (jour/nuit/crépuscule) via position + heure UTC
    → skip distance calibrée (Couche 2) ou estimée
    → anomalie si power > mean + N×std (seuils: minor/moderate/major)
    → triangulation sphérique si ≥2 stations / même fréquence
    → EVENT Oracle avec lat/lon + région nommée + confidence_km

  Physique HF :
    Réflexion couche F2 (~300 km altitude)
    MUF = foF2 × sec(θ)  [Martyn/Davies] → fréquence max utilisable
    Skip = 2h/tan(θ),  θ = f(fréquence, zone, lat)
    Jour (F1+F2) : skip 800-2500 km
    Nuit (F2 seule) : skip 1200-3500 km
    n_hops : trajets multi-bonds (distance > 4000 km)

COUCHE 4 — AGRÉGATION JOURNALIÈRE
  fft_daily_summary  [queue: celery, 23h50 UTC]
  → injection RAG pour mémoire long terme


═══════════════════════════════════════════════════════════════════
PROCHAINES ÉTAPES (Phase 5D, 5A, 5B)
═══════════════════════════════════════════════════════════════════

  5E-3/5E-4/5E-5 : ✅ OPÉRATIONNELS (2026-05-01)
               flag disturbed (Kp≥5) dans calibration + ionospheric_state dans sdr:fft:latest
               + badge ION.COND dans le dashboard SDR
  5A-2/5A-3 : freq_min/max par station + SNR noise_floor (p10) — prérequis MUF
  5D       : MUF passive — sweep WWV 2.5→20 MHz, détection seuil coupure SNR<10dB
             → MUF mesurée par trajet géographique vs MUF théorique (Davies/Martyn)
  5B       : TDOA — si stations GPS-disciplinées disponibles (±25-50 km vs ±100-300)
"""

import json
import logging
import math
import os
import sqlite3
import statistics
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from Flask.tasks.task_utils import _task_dedup
from Flask.utils.redis_cache import redis_set, redis_get, redis_conn

logger = logging.getLogger(__name__)

EARTH_R_KM = 6371.0

# ──────────────────────────────────────────────────────────────────────────────
# Redis singleton (évite de recréer une connexion à chaque appel)
# ──────────────────────────────────────────────────────────────────────────────

def _get_redis():
    """Alias vers redis_conn() du module partagé (rétro-compatibilité locale)."""
    return redis_conn()

# ──────────────────────────────────────────────────────────────────────────────
# Seuils anomalie
# ──────────────────────────────────────────────────────────────────────────────

# Estimation par seuils, pas une probabilité calibrée (aucun événement vérifié ne la cale) : valeur du niveau atteint par le
# rapport au nombre habituel de signaux ou par l'écart de puissance, puis × 1,1 si plusieurs régions de stations confirment
# (plafond 0,95) ou × 0,5 si une seule région le voit (_spatial_correlation_filter). Publiée comme telle (méthodologie) et
# portée par la dernière lecture de l'événement (S1 de l'audit en ligne, décision de l'auteur du 21/12/2026).
_ANOMALY_LEVELS = [
    (3.0, 12.0, 'major',    0.80),
    (2.0,  9.0, 'moderate', 0.65),
    (1.5,  6.0, 'minor',    0.50),
]

_CATEGORY_TO_EVENT_TYPE = {
    'marine':    'radio_surge_maritime',
    'aviation':  'radio_surge_aviation',
    'military':  'radio_surge_military',
    'utility':   'radio_surge_utility',
    'amateur':   'radio_surge_amateur',
    'broadcast': 'radio_surge_broadcast',
}

_CATEGORY_LABELS = {
    'marine':    'Maritime', 'aviation':  'Aviation',
    'military':  'Militaire HF', 'utility': 'Utilitaire',
    'amateur':   'Amateur',  'broadcast': 'Broadcast',
}

_LEVEL_FR = {'major': 'majeure', 'moderate': 'modérée', 'minor': 'mineure'}


# ──────────────────────────────────────────────────────────────────────────────
# Géodésie & propagation ionosphérique
# ──────────────────────────────────────────────────────────────────────────────

def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distance orthodromique entre deux points (km)."""
    lat1, lon1, lat2, lon2 = map(math.radians, [lat1, lon1, lat2, lon2])
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = math.sin(dlat/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin(dlon/2)**2
    return 2 * EARTH_R_KM * math.asin(math.sqrt(min(1.0, a)))


def _solar_elevation(lat_deg: float, lon_deg: float, utc_dt: datetime) -> float:
    """Élévation solaire en degrés (modèle simplifié, erreur ±2°)."""
    doy  = utc_dt.timetuple().tm_yday
    decl = math.radians(23.45 * math.sin(math.radians(360/365 * (doy - 81))))
    solar_hour = utc_dt.hour + utc_dt.minute/60 + lon_deg/15
    hour_angle = math.radians((solar_hour - 12) * 15)
    lat_r = math.radians(lat_deg)
    sin_e = (math.sin(lat_r)*math.sin(decl)
             + math.cos(lat_r)*math.cos(decl)*math.cos(hour_angle))
    return math.degrees(math.asin(max(-1.0, min(1.0, sin_e))))


def _solar_zone(lat_deg: float, lon_deg: float, utc_dt: datetime) -> str:
    """Zone solaire : 'day' | 'twilight' | 'night'."""
    e = _solar_elevation(lat_deg, lon_deg, utc_dt)
    if e > 6.0:   return 'day'
    if e > -6.0:  return 'twilight'
    return 'night'


def _estimate_skip_km(freq_khz: float, zone: str, lat_deg: float,
                      fof2_mhz: float = 0.0) -> float:
    """
    Distance de saut HF estimée (skip distance) en km.

    Si foF2 réelle est fournie (> 0), on utilise la formule physique :
      MUF = foF2 × sec(θ)  →  sec(θ) = freq / foF2
      → θ = arccos(foF2 / freq)  (angle d'incidence sur la couche F2)
      → élévation ε via géométrie sphérique simplifiée (plan tangent)
      → skip = 2h / tan(ε)

    Sinon, fallback vers l'angle empirique (comportement pré-Phase 4).
    """
    freq_mhz = max(1.0, min(30.0, freq_khz / 1000.0))
    h_km     = {'day': 300.0, 'twilight': 280.0, 'night': 250.0}.get(zone, 275.0)

    if fof2_mhz > 0 and freq_mhz <= fof2_mhz * 3.5:
        # ── Modèle physique Davies/Martyn ──────────────────────────────
        # sec(θ) = freq / foF2 → angle d'incidence θ sur la couche F2
        # Si freq < foF2, le signal est réfléchi à forte élévation
        # → skip court (minimum ~200 km). Si freq ≈ MUF → skip maximal.
        # Si freq > MUF (~foF2 × 3.0-3.5), le signal pénètre → pas de propa.
        sec_theta = max(1.05, freq_mhz / fof2_mhz)  # min 1.05 → skip minimum ~190 km
        # Distance au sol (géométrie plan tangent, 1 hop) :
        # d = 2h × sqrt(sec²θ - 1)  (relation géométrique exacte pour Terre plate)
        skip_km = 2.0 * h_km * math.sqrt(sec_theta ** 2 - 1.0)
        # Correction sphéricité Terre pour grands skip (> 1500 km)
        if skip_km > 1500.0:
            skip_km *= 1.0 + (skip_km - 1500.0) / 20000.0
    else:
        # ── Fallback empirique (pas de foF2 disponible) ────────────────
        elev_deg = max(5.0, min(45.0, 30.0 * math.sqrt(10.0 / freq_mhz)))
        skip_km  = 2.0 * h_km / math.tan(math.radians(elev_deg))

    # Correction latitudinale (anomalie équatoriale d'Appleton)
    skip_km *= 1.0 + 0.15 * abs(lat_deg) / 90.0
    return round(skip_km, 0)


# ──────────────────────────────────────────────────────────────────────────────
# Calibration ionosphérique — Channel sounding passif (Phase 4)
# ──────────────────────────────────────────────────────────────────────────────

_REDIS_CALIB_KEY = 'sdr:channel:calibration'
_REDIS_CALIB_TTL = 5400  # 90 min

# ── Phase 6A — EMA adaptative + Kp hysteresis ────────────────────────────────
_REDIS_EMA_KEY     = 'sdr:calibration:ema'
_REDIS_EMA_TTL     = 14400  # 4h — survit à 2 cycles de calibration manqués
_REDIS_KP_MODE_KEY = 'sdr:calibration:kp_mode'
_REDIS_KP_MODE_TTL = 7200   # 2h


def _ema_alpha_for_kp(kp: float) -> float:
    """Alpha EMA adaptatif selon l'activité géomagnétique.

    Kp < 3.5 → alpha=0.40 (réactif, données récentes pèsent lourd)
    Kp 3.5-5 → interpolation linéaire 0.40 → 0.10
    Kp > 5   → alpha=0.10 (lissage fort, ignorer pics parasites)
    """
    if kp < 3.5:
        return 0.40
    if kp > 5.0:
        return 0.10
    # Interpolation linéaire [3.5, 5.0] → [0.40, 0.10]
    return round(0.40 - 0.20 * (kp - 3.5) / 1.5, 3)


def _get_ema_state() -> Dict:
    """Lit l'état EMA persisté dans Redis. Retourne {} si absent."""
    try:
        data = redis_get(_REDIS_EMA_KEY)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _update_ema(ema_state: Dict, new_bands: Dict, new_per_station: Dict,
                kp: float) -> Dict:
    """Met à jour l'état EMA avec les nouvelles mesures.

    Structure EMA :
    {
        'bands': {band: {'factor': float, 'quality': float}},
        'per_station': {station: {band: {'factor': float, 'quality': float}}},
        'last_kp': float,
        'last_alpha': float,
        'updated_at': str,
        'n_updates': int,
    }

    Formule : EMA_new = alpha × valeur_courante + (1 - alpha) × EMA_ancien
    """
    alpha = _ema_alpha_for_kp(kp)

    # Initialisation si premier passage
    if not ema_state or 'bands' not in ema_state:
        ema_state = {
            'bands': {},
            'per_station': {},
            'n_updates': 0,
        }

    # ── Bandes ────────────────────────────────────────────────────────────
    ema_bands = ema_state.get('bands', {})
    for band, bdata in new_bands.items():
        new_f = bdata.get('factor')
        new_q = bdata.get('quality', 0)
        if new_f is None or new_q < 0.2:
            continue
        if band in ema_bands and ema_bands[band].get('factor'):
            old_f = ema_bands[band]['factor']
            old_q = ema_bands[band].get('quality', 0)
            ema_bands[band] = {
                'factor':  round(alpha * new_f + (1 - alpha) * old_f, 4),
                'quality': round(alpha * new_q + (1 - alpha) * old_q, 3),
                'n':       bdata.get('n', 0),
            }
        else:
            # Premier passage pour cette bande — adopter directement
            ema_bands[band] = {
                'factor':  round(new_f, 4),
                'quality': round(new_q, 3),
                'n':       bdata.get('n', 0),
            }

    # ── Per-station ───────────────────────────────────────────────────────
    ema_stations = ema_state.get('per_station', {})
    for station, band_map in new_per_station.items():
        if station not in ema_stations:
            ema_stations[station] = {}
        for band, sdata in band_map.items():
            new_f = sdata.get('factor')
            new_q = sdata.get('quality', 0)
            if new_f is None or new_q < 0.2:
                continue
            if band in ema_stations[station] and ema_stations[station][band].get('factor'):
                old_f = ema_stations[station][band]['factor']
                old_q = ema_stations[station][band].get('quality', 0)
                ema_stations[station][band] = {
                    'factor':  round(alpha * new_f + (1 - alpha) * old_f, 4),
                    'quality': round(alpha * new_q + (1 - alpha) * old_q, 3),
                }
            else:
                ema_stations[station][band] = {
                    'factor':  round(new_f, 4),
                    'quality': round(new_q, 3),
                }

    return {
        'bands':       ema_bands,
        'per_station': ema_stations,
        'last_kp':     round(kp, 1),
        'last_alpha':  alpha,
        'updated_at':  datetime.utcnow().isoformat() + 'Z',
        'n_updates':   ema_state.get('n_updates', 0) + 1,
    }


# ── Phase 6B — Agrégation dynamique par poches de SNR ────────────────────

def _find_snr_pockets(muf_measures: Dict, kp: float,
                      n_best: int = 3) -> List[Dict]:
    """Identifie les 2-3 bandes de fréquence où le SNR est le plus stable.

    En conditions normales (Kp < 3.5) : retourne les bandes standard.
    En conditions perturbées (Kp >= 3.5) : analyse les mesures SNR par couple
    (station, émetteur) et sélectionne les n_best fréquences avec le SNR médian
    le plus élevé sur le réseau global.

    muf_measures: Dict[(station_name, ref_name), List[(freq_khz, snr_db)]]

    Retourne: [{'freq_khz': float, 'median_snr': float, 'n_stations': int,
                'band': str, 'stability': float}]
    """
    if kp < 3.5 or not muf_measures:
        return []  # en conditions calmes, les bandes fixes suffisent

    # Agréger SNR par fréquence sur toutes les paires (station, émetteur)
    freq_snr_map: Dict[float, List[float]] = {}
    for (stn, ref), measures in muf_measures.items():
        for freq_khz, snr_db in measures:
            if snr_db is not None and snr_db > 0:
                freq_snr_map.setdefault(freq_khz, []).append(snr_db)

    if not freq_snr_map:
        return []

    # Pour chaque fréquence : SNR médian + stabilité (1/écart-type)
    pockets = []
    for freq_khz, snrs in freq_snr_map.items():
        if len(snrs) < 2:
            continue  # besoin d'au moins 2 stations
        snrs_sorted = sorted(snrs)
        median_snr = snrs_sorted[len(snrs_sorted) // 2]
        # Stabilité = inverse de l'écart-type (haute stabilité = peu de variation)
        mean_snr = sum(snrs) / len(snrs)
        variance = sum((s - mean_snr) ** 2 for s in snrs) / len(snrs)
        std_dev = math.sqrt(variance) if variance > 0 else 0.01
        stability = round(1.0 / (1.0 + std_dev), 3)  # 0→1, 1 = parfaitement stable

        pockets.append({
            'freq_khz':   freq_khz,
            'median_snr': round(median_snr, 1),
            'n_stations': len(snrs),
            'band':       _freq_to_band(freq_khz),
            'stability':  stability,
        })

    # Trier par score combiné : SNR médian × stabilité × log(n_stations)
    for p in pockets:
        p['score'] = round(p['median_snr'] * p['stability']
                          * math.log2(max(2, p['n_stations'])), 2)

    pockets.sort(key=lambda p: p['score'], reverse=True)
    return pockets[:n_best]


# ── Phase 6C — Corrélation spatiale inter-stations ───────────────────────

def _station_region(lat: float, lon: float) -> str:
    """Classifie une station dans une région géographique large."""
    if lon < -30:
        return 'americas'
    elif lon < 60:
        return 'europe_africa'
    else:
        return 'asia_pacific'


def _spatial_correlation_filter(anomalies: List[Dict],
                                 min_regions: int = 2) -> List[Dict]:
    """Filtre les anomalies par corrélation spatiale inter-régions.

    Principe : une anomalie vue par des stations d'une seule région
    est probablement un artefact de propagation locale (scintillation,
    absorption régionale). Une anomalie vue par >=2 régions distinctes
    est plus probablement un signal réel.

    Pour chaque anomalie :
      - Compte le nombre de régions distinctes parmi les stations
      - Si < min_regions en période perturbée : downgrade confidence × 0.5
      - Si >= min_regions : boost confidence × 1.1
      - Ajoute 'spatial_regions' et 'spatial_confirmed' au dict

    Ne supprime PAS les anomalies — les downgrade seulement.
    En conditions normales (quand il n'y a pas de scintillation),
    le filtre est plus permissif (min_regions=1 suffit).
    """
    for anom in anomalies:
        # Régions des stations qui voient l'anomalie (leur propre lecture franchit un seuil), pas de toutes les stations
        # lues : sinon la « confirmation » ne mesure que la géographie du tirage des stations
        readings = anom.get('confirming_readings', anom.get('readings', []))
        regions = set()
        for rd in readings:
            lat = rd.get('lat')
            lon = rd.get('lon')
            if lat is not None and lon is not None:
                regions.add(_station_region(lat, lon))

        anom['spatial_regions'] = list(regions)
        anom['spatial_n_regions'] = len(regions)

        if len(regions) >= min_regions:
            # Confirmé par corrélation spatiale — léger boost
            anom['spatial_confirmed'] = True
            anom['confidence'] = min(0.95, round(anom.get('confidence', 0.5) * 1.1, 3))
        else:
            # Une seule région — possible artefact local
            anom['spatial_confirmed'] = False
            anom['confidence'] = round(anom.get('confidence', 0.5) * 0.5, 3)
            # Downgrade aussi le level si confidence tombe trop bas
            if anom['confidence'] < 0.35 and anom.get('level') == 'major':
                anom['level'] = 'moderate'
            elif anom['confidence'] < 0.25 and anom.get('level') == 'moderate':
                anom['level'] = 'minor'

    return anomalies


def _get_kp_mode() -> Dict:
    """Lit le mode Kp hysteresis depuis Redis.

    Retourne {'mode': 'normal'|'hold'|'recovery', 'since': ISO, 'kp_at_trigger': float}
    """
    try:
        data = redis_get(_REDIS_KP_MODE_KEY)
        return data if isinstance(data, dict) else {'mode': 'normal'}
    except Exception:
        return {'mode': 'normal'}


def _update_kp_mode(kp: float, hp60: float = None, prev_mode: Dict = None,
                    bz_gsm: float = None, bz_avg_30min: float = None) -> Dict:
    """Logique hysteresis Kp pour la calibration.

    NORMAL → HOLD   : Kp (ou Hp60) franchit 4.0 à la hausse
    HOLD → RECOVERY : Kp (ou Hp60) redescend sous 4.0 (commence à se calmer)
    RECOVERY → NORMAL : Kp < 3.5 ET Bz moyen 30min > 0 (nord = découplage)
    HOLD reste HOLD tant que Kp >= 4.0

    Phase 6D : le Bz (composante nord-sud du champ magnétique interplanétaire)
    conditionne la transition RECOVERY → NORMAL :
      - Bz < 0 (sud) = couplage magnétosphérique actif = ne PAS recalibrer
      - Bz > 0 (nord) = découplage = conditions stables = OK pour recalibrer
      - Bz absent (API down) = fallback sur Kp seul (comme avant)

    En mode HOLD : calibration figée, on ne recalcule PAS les facteurs EMA.
    En mode RECOVERY : on recalibre mais avec alpha très bas (0.10) = ultra-prudent.
    """
    geo_val = hp60 if hp60 is not None else kp
    if prev_mode is None:
        prev_mode = {'mode': 'normal'}

    current_mode = prev_mode.get('mode', 'normal')
    now_iso = datetime.utcnow().isoformat() + 'Z'

    if current_mode == 'normal':
        if geo_val >= 4.0:
            return {'mode': 'hold', 'since': now_iso, 'kp_at_trigger': round(geo_val, 1),
                    'bz_at_trigger': round(bz_gsm, 1) if bz_gsm is not None else None}
        return prev_mode  # reste normal

    elif current_mode == 'hold':
        if geo_val < 4.0:
            # Kp redescend — passer en recovery
            return {'mode': 'recovery', 'since': now_iso,
                    'kp_at_trigger': prev_mode.get('kp_at_trigger', geo_val),
                    'kp_at_recovery': round(geo_val, 1),
                    'bz_at_recovery': round(bz_gsm, 1) if bz_gsm is not None else None}
        return prev_mode  # reste hold

    elif current_mode == 'recovery':
        if geo_val >= 4.0:
            # Rechute — retour en hold
            return {'mode': 'hold', 'since': now_iso, 'kp_at_trigger': round(geo_val, 1),
                    'bz_at_trigger': round(bz_gsm, 1) if bz_gsm is not None else None}
        if geo_val < 3.5:
            # Kp stable — vérifier Bz avant de déclarer normal
            # Bz moyen 30min doit être positif (nord) = découplage confirmé
            bz_check = bz_avg_30min if bz_avg_30min is not None else bz_gsm
            if bz_check is not None and bz_check < 0:
                # Bz toujours sud malgré Kp bas — rester en recovery
                logger.info('[SW] Kp mode RECOVERY maintenu — Kp=%.1f OK mais Bz=%.1f (sud)',
                            geo_val, bz_check)
                return prev_mode
            # Bz nord (ou absent = fallback) — retour normal
            return {'mode': 'normal', 'since': now_iso,
                    'bz_at_clear': round(bz_check, 1) if bz_check is not None else None}
        return prev_mode  # reste recovery

    return {'mode': 'normal'}


def _signal_quality(power_db: float, tx_power_kw: float = 10.0) -> float:
    """Qualité 0-1 d'un signal, normalisée par puissance TX.

    Les seuils sont calibrés pour un émetteur de référence à 10 kW.
    Pour un beacon NCDXF (0.1 kW = 100 W), on compense les 20 dB
    de différence de puissance d'émission : un signal reçu à -100 dBm
    depuis un 100 W a la même valeur de calibration qu'un -80 dBm
    depuis un 10 kW.

    Formule : power_norm = power_db + 10*log10(10.0 / tx_power_kw)
    """
    if power_db is None or power_db < -130:
        return 0.0
    # Normaliser par rapport à 10 kW de référence
    if tx_power_kw and tx_power_kw > 0 and tx_power_kw != 10.0:
        compensation_db = 10.0 * math.log10(10.0 / tx_power_kw)
        power_db = power_db + compensation_db
    if power_db < -120:
        return 0.0
    if power_db > -60:
        return 1.0
    # Interpolation linéaire : -120 → 0.0, -60 → 1.0
    return round((power_db + 120.0) / 60.0, 3)


def _freq_to_band(freq_khz: float) -> str:
    """Retourne l'identifiant de bande pour une fréquence donnée."""
    if freq_khz < 500:    return 'LF'
    if freq_khz < 1700:   return 'MW'
    if freq_khz < 7000:   return 'HF-Low'
    if freq_khz < 14000:  return 'HF-Mid'
    return 'HF-High'


# Max single-hop distance par bande (km) — déterminé par la hauteur de la
# couche de réflexion et la géométrie sphérique (incidence rasante).
# HF-Low : couche E (~110 km) + F1 mixte → max ~2500 km
# HF-Mid : couche F2 (~300 km) → max ~3500 km
# HF-High : couche F2 haute (~350 km) → max ~4000 km
_MAX_1HOP_KM_BAND = {
    'LF': 2000.0, 'MW': 2000.0,
    'HF-Low': 2500.0, 'HF-Mid': 3500.0, 'HF-High': 4000.0,
}


def _max_1hop_km(freq_khz: float) -> float:
    """Retourne le max single-hop en km pour la bande de la fréquence."""
    return _MAX_1HOP_KM_BAND.get(_freq_to_band(freq_khz), 3500.0)


def _get_calibration_from_redis() -> Dict:
    """Lit le snapshot de calibration depuis Redis+tier2, retourne {} si absent/erreur."""
    try:
        data = redis_get(_REDIS_CALIB_KEY)
        return data if data else {}
    except Exception:
        return {}


def _estimate_skip_km_calibrated(
    freq_khz: float,
    zone: str,
    lat_deg: float,
    station_name: Optional[str] = None,
    fof2_mhz: float = 0.0,
) -> Tuple[float, str]:
    """
    Retourne (skip_km, method).
    Priorité : EMA station > EMA bande > brut station > brut bande > estimé.
    Phase 6A : l'EMA lissée est préférée aux facteurs bruts (plus stable).
    """
    base_skip = _estimate_skip_km(freq_khz, zone, lat_deg, fof2_mhz=fof2_mhz)
    band = _freq_to_band(freq_khz)

    # Phase 6A : EMA lissée en priorité (plus stable que les mesures brutes)
    ema = _get_ema_state()
    if ema and ema.get('bands'):
        # 1. EMA station-spécifique
        if station_name and station_name in ema.get('per_station', {}):
            st_bands = ema['per_station'][station_name]
            if band in st_bands:
                entry = st_bands[band]
                if entry.get('quality', 0) > 0.3:
                    return round(base_skip * entry['factor'], 1), 'ema_station'
        # 2. EMA par bande
        if band in ema['bands']:
            b = ema['bands'][band]
            if b.get('quality', 0) > 0.3:
                return round(base_skip * b['factor'], 1), 'ema_band'

    # Fallback : facteurs bruts du scan courant (comportement pré-Phase 6A)
    cal = _get_calibration_from_redis()
    if not cal:
        return base_skip, 'estimated'

    # 3. Calibration brute station-spécifique
    if station_name and station_name in cal.get('per_station', {}):
        st_bands = cal['per_station'][station_name]
        if band in st_bands:
            entry = st_bands[band]
            if entry.get('quality', 0) > 0.4:
                return round(base_skip * entry['factor'], 1), 'calibrated_station'

    # 4. Calibration brute par bande
    if band in cal.get('bands', {}):
        b = cal['bands'][band]
        if b.get('quality', 0) > 0.4 and b.get('n', 0) >= 2:
            return round(base_skip * b['factor'], 1), 'calibrated_band'

    return base_skip, 'estimated'


# ──────────────────────────────────────────────────────────────────────────────
# Triangulation sphérique — intersection de cercles géodésiques
# ──────────────────────────────────────────────────────────────────────────────

def _ecef(lat_deg: float, lon_deg: float) -> Tuple[float, float, float]:
    """Coordonnées ECEF (vecteur unitaire) depuis lat/lon."""
    lat = math.radians(lat_deg)
    lon = math.radians(lon_deg)
    return (math.cos(lat)*math.cos(lon),
            math.cos(lat)*math.sin(lon),
            math.sin(lat))


def _ecef_to_latlon(x: float, y: float, z: float) -> Tuple[float, float]:
    n = math.sqrt(x*x + y*y + z*z)
    if n < 1e-12:
        return 0.0, 0.0
    return (math.degrees(math.asin(max(-1.0, min(1.0, z/n)))),
            math.degrees(math.atan2(y, x)))


def _dot(a: tuple, b: tuple) -> float:
    return a[0]*b[0] + a[1]*b[1] + a[2]*b[2]


def _cross(a: tuple, b: tuple) -> Tuple[float, float, float]:
    return (a[1]*b[2] - a[2]*b[1],
            a[2]*b[0] - a[0]*b[2],
            a[0]*b[1] - a[1]*b[0])


def _scale(v: tuple, s: float) -> Tuple[float, float, float]:
    return (v[0]*s, v[1]*s, v[2]*s)


def _add(a: tuple, b: tuple) -> Tuple[float, float, float]:
    return (a[0]+b[0], a[1]+b[1], a[2]+b[2])


def _norm_len(v: tuple) -> float:
    return math.sqrt(v[0]*v[0] + v[1]*v[1] + v[2]*v[2])


def _circle_intersection_spherical(
    lat1: float, lon1: float, r1_km: float,
    lat2: float, lon2: float, r2_km: float,
) -> List[Tuple[float, float]]:
    """
    Calcule les point(s) d'intersection de deux cercles géodésiques sur la sphère.

    Chaque cercle est défini par son centre (lat/lon) et son rayon (km = arc).
    Méthode : algèbre vectorielle ECEF — exact sur sphère, sans approximation plane.

    Retourne 0, 1 ou 2 points (lat, lon).
    """
    R  = EARTH_R_KM
    a1 = r1_km / R   # rayon angulaire en radians
    a2 = r2_km / R

    n1 = _ecef(lat1, lon1)
    n2 = _ecef(lat2, lon2)

    cos_d = max(-1.0, min(1.0, _dot(n1, n2)))
    d     = math.acos(cos_d)      # distance angulaire entre centres

    cos_a1, cos_a2 = math.cos(a1), math.cos(a2)
    sin_d = math.sin(d)

    # Vérifier faisabilité
    if sin_d < 1e-10:
        return []                 # Mêmes centres
    if d > a1 + a2 + 1e-9:
        return []                 # Trop éloignés
    if d < abs(a1 - a2) - 1e-9:
        return []                 # L'un contient l'autre

    # Résoudre : I = x·n1 + y·n2 + z·(n1×n2)
    # dot(I, n1) = cos(a1) → x + y·cos_d = cos_a1
    # dot(I, n2) = cos(a2) → x·cos_d + y = cos_a2
    sin_d_sq = sin_d * sin_d
    x = (cos_a1 - cos_a2 * cos_d) / sin_d_sq
    y = (cos_a2 - cos_a1 * cos_d) / sin_d_sq

    n12     = _cross(n1, n2)
    n12_len = _norm_len(n12)
    if n12_len < 1e-10:
        return []

    base    = _add(_scale(n1, x), _scale(n2, y))
    base_sq = _dot(base, base)
    z_sq    = max(0.0, 1.0 - base_sq)
    z_val   = math.sqrt(z_sq)

    n12u = _scale(n12, 1.0 / n12_len)

    results = []
    for sign in [1.0, -1.0]:
        pt = _add(base, _scale(n12u, sign * z_val))
        results.append(_ecef_to_latlon(*pt))

    # Cas tangent : déduplique
    if (len(results) == 2
            and _haversine_km(results[0][0], results[0][1],
                              results[1][0], results[1][1]) < 10.0):
        results = [results[0]]

    return results


def _latlon_to_region(lat: float, lon: float) -> str:
    """
    Nomme approximativement une région à partir de lat/lon.
    Lookup par boîtes englobantes, du plus spécifique au plus général.
    """
    boxes = [
        # Régions spécifiques d'abord (petites boxes avant grandes)
        ((0,   25,  25,  55),  'Mer Rouge / Corne Afrique'),
        ((0,   30,  40,  80),  'Mer d\'Arabie / Golfe Persique'),
        ((15,  45,  25,  75),  'Proche-Orient'),
        ((0,   25, 100, 145),  'Asie du Sud-Est'),
        # Mers & zones maritimes
        ((65,  85, -30,  40),  'Arctique'),
        ((30,  65, -45,  10),  'Atlantique Nord'),
        ((-60, 30, -70, 20),   'Atlantique Sud'),
        ((-60, 0,  20,  80),   'Océan Indien'),
        ((0,   65,  80, 180),  'Pacifique Nord'),
        ((-60, 0,  80, 180),   'Pacifique Sud'),
        # Continents / régions (plus grandes boxes en dernier)
        ((35,  72, -25,  45),  'Europe'),
        ((15,  72, -170,-50),  'Amérique du Nord'),
        ((-60, 15, -90, -30),  'Amérique du Sud'),
        ((-40, 40, -20,  55),  'Afrique'),
        ((10,  50,  40,  80),  'Asie centrale / Moyen-Orient'),
        ((0,   55,  60, 145),  'Asie'),
        ((-50,-10, 100, 180),  'Australasie'),
    ]
    for (lat_min, lat_max, lon_min, lon_max), name in boxes:
        if lat_min <= lat <= lat_max and lon_min <= lon <= lon_max:
            return name
    return 'Global'


def _spherical_centroid(pts: List[Tuple[float, float]]) -> Tuple[float, float]:
    """Centroïde sphérique exact : moyenne des vecteurs ECEF puis normalisation."""
    cx = cy = cz = 0.0
    for lat, lon in pts:
        ex, ey, ez = _ecef(lat, lon)
        cx += ex; cy += ey; cz += ez
    n = len(pts)
    return _ecef_to_latlon(cx/n, cy/n, cz/n)


def _apply_cross_zone_constraint(
    candidate_pts: List[Tuple[float, float]],
    cross_zone_stations: List[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """
    Phase 3 — Désambiguïse les points candidats grâce aux stations en zone
    solaire opposée.

    Principe physique :
      La triangulation intra-zone donne typiquement 2 candidats symétriques
      (les deux intersections du cercle géodésique). Une station en zone
      opposée a reçu le même signal via une couche ionosphérique différente
      (F2 affaiblie la nuit, F2+F1 le jour) → skip distance calculé avec SES
      propres paramètres → cercle indépendant → sélectionne le candidat
      le plus proche de ce cercle.

    Score par candidat = moyenne de |dist(candidat, station_C) − skip_km_C|
      sur toutes les stations cross-zone valides.
    Le candidat avec le score minimum est retenu SI l'écart avec le second
    dépasse le seuil discriminant (150 km par défaut).

    Retourne None si insuffisamment discriminant.
    """
    valid_cross = [s for s in cross_zone_stations
                   if s.get('lat') is not None and s.get('skip_km')]
    if not valid_cross or not candidate_pts:
        return None

    scores = []
    for lat, lon in candidate_pts:
        residuals = [
            abs(_haversine_km(lat, lon, s['lat'], s['lon']) - s['skip_km'])
            for s in valid_cross
        ]
        scores.append((sum(residuals) / len(residuals), lat, lon))

    scores.sort(key=lambda s: s[0])
    best_score, best_lat, best_lon = scores[0]

    # Seuil de discrimination : si les deux candidats sont trop proches en score
    # → la contrainte cross-zone ne permet pas de trancher
    score_delta = scores[1][0] - scores[0][0] if len(scores) >= 2 else float('inf')
    if score_delta < 150.0:   # km
        logger.debug(
            '[FFT_TRIANG] Cross-zone peu discriminant (delta=%.0f km < 150 km seuil)',
            score_delta,
        )
        return None

    logger.info(
        '[FFT_TRIANG] Cross-zone sélectionne (%.1f°N, %.1f°E) — '
        'résidu moyen %.0f km, delta %.0f km sur %d station(s)',
        best_lat, best_lon, best_score, score_delta, len(valid_cross),
    )
    return {
        'point':         (best_lat, best_lon),
        'mean_residual': best_score,
        'score_delta':   score_delta,
        'n_stations':    len(valid_cross),
    }


# ──────────────────────────────────────────────────────────────────────────────
# Phase 5B — GPS Power Multilateration (TDOA proxy)
# ──────────────────────────────────────────────────────────────────────────────

_HMF2_KM = 300.0   # Altitude couche F2 typique (km)
_HOP_LOSS_DB = 7.0  # Perte ionosphérique par hop F2 (dB)


def _slant_distance_km(ground_km: float) -> float:
    """Distance oblique (slant) pour un hop F2 : √(d² + (2×hmF2)²)."""
    return math.sqrt(ground_km ** 2 + (2 * _HMF2_KM) ** 2)


def _expected_power_loss_db(ground_km: float, freq_mhz: float) -> float:
    """
    Perte de propagation attendue (dB) pour une distance au sol donnée.
    Modèle simplifié : FSL(slant) + pertes ionosphériques par hop.
    """
    if ground_km <= 0:
        return 0.0
    max_hop = _max_1hop_km(freq_mhz * 1000.0)
    n_hops = max(1, math.ceil(ground_km / max_hop))
    d_per_hop = ground_km / n_hops
    d_slant = _slant_distance_km(d_per_hop)
    # Free space path loss (dB) pour un hop
    fsl = 20.0 * math.log10(max(d_slant, 1.0)) + 20.0 * math.log10(max(freq_mhz, 0.1)) + 32.44
    # Total : FSL × n_hops + perte iono × (n_hops - 1) pour les rebonds
    total = fsl + (n_hops - 1) * _HOP_LOSS_DB
    return total


def _tdoa_power_multilateration(
    gps_readings: List[Dict[str, Any]],
    freq_khz: float,
) -> Optional[Dict[str, Any]]:
    """
    Phase 5B : Multilatération par gradient de puissance — 3+ stations GPS KiwiSDR.

    Principe : la différence de SNR entre stations reflète la différence de distance
    à l'émetteur. On résout la position qui minimise l'erreur entre les distances
    relatives déduites du ΔdB et les distances géodésiques aux stations.

    Returns: {lat, lon, confidence_km, n_gps, power_spread_db} ou None
    """
    if len(gps_readings) < 3:
        return None

    freq_mhz = freq_khz / 1000.0

    # Station de référence = SNR le plus fort (plus proche de l'émetteur)
    ref = max(gps_readings, key=lambda r: r.get('snr_db', 0.0))
    ref_snr = ref.get('snr_db', 0.0)

    # Calcul ΔdB par rapport à la référence
    deltas = []
    for r in gps_readings:
        delta_db = ref_snr - r.get('snr_db', 0.0)
        deltas.append(delta_db)

    power_spread_db = max(deltas) - min(deltas)

    # Si le spread est trop faible (< 3 dB), pas assez discriminant
    if power_spread_db < 3.0:
        logger.debug('[TDOA] power_spread=%.1f dB < 3 — trop faible pour multilatérer', power_spread_db)
        return None

    # ── Grille de recherche ──────────────────────────────────────────────────
    # Centrer la recherche autour de la station de référence (plus proche de l'émetteur)
    ref_lat = ref['lat']
    ref_lon = ref['lon']
    ref_skip = ref.get('skip_km', 1500.0) or 1500.0

    # Rayon de recherche = skip de la ref (l'émetteur est à ~skip_km de la ref)
    # Résolution adaptative : 1° (≈111 km) en phase grossière, 0.25° en phase fine
    best_lat, best_lon = ref_lat, ref_lon
    best_cost = float('inf')

    for phase, step in enumerate([1.0, 0.25]):
        search_radius_deg = ref_skip / 111.0 if phase == 0 else 3.0
        lat_range = _frange(best_lat - search_radius_deg, best_lat + search_radius_deg, step)
        lon_range = _frange(best_lon - search_radius_deg * 1.5, best_lon + search_radius_deg * 1.5, step)

        phase_best_cost = float('inf')
        phase_best_lat, phase_best_lon = best_lat, best_lon

        for c_lat in lat_range:
            if c_lat < -85 or c_lat > 85:
                continue
            for c_lon in lon_range:
                # Calculer le coût pour ce candidat
                cost = 0.0
                for i, r in enumerate(gps_readings):
                    # Distance sol candidat → station
                    d_ground = _haversine_km(c_lat, c_lon, r['lat'], r['lon'])
                    # Ajouter le skip de la station (émetteur → iono → station)
                    # Le signal fait : emitter → ionosphere → station
                    # La distance pertinente est emitter→station via ionosphère
                    # ≈ distance au sol entre émetteur et station (pour 1 hop)

                    # Perte attendue pour cette distance
                    expected_loss = _expected_power_loss_db(d_ground, freq_mhz)

                    # Perte attendue pour la station de référence
                    d_ref = _haversine_km(c_lat, c_lon, ref_lat, ref_lon)
                    ref_loss = _expected_power_loss_db(d_ref, freq_mhz)

                    # ΔdB théorique entre cette station et la référence
                    theoretical_delta = expected_loss - ref_loss

                    # Erreur : ΔdB mesuré vs ΔdB théorique
                    measured_delta = deltas[i]
                    err = (measured_delta - theoretical_delta) ** 2

                    # Pondération par SNR (stations avec meilleur SNR = plus fiables)
                    weight = max(r.get('snr_db', 1.0), 1.0) / ref_snr
                    cost += err * weight

                if cost < phase_best_cost:
                    phase_best_cost = cost
                    phase_best_lat = c_lat
                    phase_best_lon = c_lon

        best_lat = phase_best_lat
        best_lon = phase_best_lon
        best_cost = phase_best_cost

    # ── Confidence : résidu moyen converti en km ─────────────────────────────
    n_gps = len(gps_readings)
    rms_residual_db = math.sqrt(best_cost / n_gps) if n_gps > 0 else 999.0

    # Conversion résidu dB → km approximatif (20 dB ≈ facteur 10 en distance)
    # Confidence = résidu exprimé en km via le gradient local
    # Heuristique : 1 dB d'erreur ≈ 5% d'erreur de distance
    confidence_km = max(25.0, min(200.0, rms_residual_db * 30.0))

    # Vérification : le point trouvé doit être à distance raisonnable de toutes les stations
    distances_to_stations = [_haversine_km(best_lat, best_lon, r['lat'], r['lon'])
                             for r in gps_readings]
    if min(distances_to_stations) > 8000:
        # Point trop loin de toutes les stations → résultat aberrant
        return None

    region = _latlon_to_region(best_lat, best_lon)

    logger.info('[TDOA] GPS multilatération: (%.2f, %.2f) %s ±%.0f km — %d stations, spread=%.1f dB, rms=%.2f dB',
                best_lat, best_lon, region, confidence_km, n_gps, power_spread_db, rms_residual_db)

    return {
        'lat':             round(best_lat, 2),
        'lon':             round(best_lon, 2),
        'region':          region,
        'confidence_km':   round(confidence_km, 0),
        'n_gps':           n_gps,
        'power_spread_db': round(power_spread_db, 1),
        'rms_residual_db': round(rms_residual_db, 2),
    }


def _frange(start: float, stop: float, step: float) -> List[float]:
    """Génère une liste de floats de start à stop (inclus) par pas step."""
    result = []
    val = start
    while val <= stop + step * 0.01:
        result.append(val)
        val += step
    return result


def _triangulate_from_stations(
    station_readings: List[Dict[str, Any]],
    freq_khz: float,
) -> Optional[Dict[str, Any]]:
    """
    Estime la zone d'origine d'un signal HF par triangulation sphérique.

    Phase 2 : triangulation intra-zone (mêmes conditions ionosphériques).
    Phase 3 : contrainte cross-zone (zone solaire opposée) pour désambiguïser.

    Retourne None si < 2 stations géolocalisées dans la zone dominante.
    """
    geo_readings = [r for r in station_readings
                    if r.get('lat') is not None and r.get('skip_km')]
    if len(geo_readings) < 2:
        return None

    # ── Groupement par zone solaire ───────────────────────────────────────────
    zone_groups: Dict[str, List] = {}
    for r in geo_readings:
        zone_groups.setdefault(r.get('zone', 'unknown'), []).append(r)

    dominant_zone = max(
        zone_groups,
        key=lambda z: (len(zone_groups[z]), {'day': 3, 'twilight': 2, 'night': 1}.get(z, 0))
    )
    same_zone   = zone_groups[dominant_zone]
    other_zones = [r for z, rs in zone_groups.items()
                   if z != dominant_zone for r in rs]

    if len(same_zone) < 2:
        return None

    # ── Phase 2 : intersections intra-zone ───────────────────────────────────
    intersection_pts: List[Tuple[float, float]] = []
    n_pairs = 0

    for i in range(len(same_zone)):
        for j in range(i + 1, len(same_zone)):
            r1, r2 = same_zone[i], same_zone[j]
            pts = _circle_intersection_spherical(
                r1['lat'], r1['lon'], r1['skip_km'],
                r2['lat'], r2['lon'], r2['skip_km'],
            )
            if pts:
                intersection_pts.extend(pts)
                n_pairs += 1

    if not intersection_pts:
        logger.debug('[FFT_TRIANG] Aucune intersection géodésique pour %.0f kHz', freq_khz)
        return None

    # ── Phase 3 : contrainte cross-zone ──────────────────────────────────────
    method       = 'spherical_circle_intersection'
    cross_result = None
    cross_info   = {'stations': len(other_zones), 'improvement': False}

    if other_zones and len(intersection_pts) >= 2:
        cross_result = _apply_cross_zone_constraint(intersection_pts, other_zones)

    if cross_result:
        # Point désambiguïsé par cross-zone → meilleure précision
        centroid_lat, centroid_lon = cross_result['point']
        # Rayon de confiance = demi-distance entre candidats + résidu cross-zone
        geo_ambiguity = (
            _haversine_km(
                intersection_pts[0][0], intersection_pts[0][1],
                intersection_pts[-1][0], intersection_pts[-1][1],
            ) / 2.0 if len(intersection_pts) > 1 else 500.0
        )
        conf_radius_km = round((geo_ambiguity + cross_result['mean_residual']) / 2.0, 0)
        method    = 'spherical_cross_zone_constrained'
        cross_info = {
            'stations':         len(other_zones),
            'improvement':      True,
            'mean_residual_km': round(cross_result['mean_residual'], 0),
            'score_delta_km':   round(cross_result['score_delta'], 0),
        }
    else:
        # Centroïde classique des intersections intra-zone
        centroid_lat, centroid_lon = _spherical_centroid(intersection_pts)
        conf_radius_km = round(
            max(_haversine_km(centroid_lat, centroid_lon, lat, lon)
                for lat, lon in intersection_pts),
            0,
        )

    region = _latlon_to_region(centroid_lat, centroid_lon)

    # ── Phase 5B : GPS Power Multilateration (raffinement) ───────────────────
    tdoa_info = {'active': False}
    gps_readings = [r for r in station_readings
                    if r.get('gps_disciplined') and r.get('lat') is not None
                    and r.get('snr_db', 0) > 6.0]

    if len(gps_readings) >= 3:
        tdoa_result = _tdoa_power_multilateration(gps_readings, freq_khz)
        if tdoa_result:
            tdoa_info = {
                'active':          True,
                'n_gps':           tdoa_result['n_gps'],
                'power_spread_db': tdoa_result['power_spread_db'],
                'rms_residual_db': tdoa_result['rms_residual_db'],
            }
            # Vérifier compatibilité : TDOA vs skip-distance (< 500 km d'écart)
            tdoa_dist = _haversine_km(
                tdoa_result['lat'], tdoa_result['lon'],
                centroid_lat, centroid_lon
            )
            if tdoa_dist < 500.0:
                # TDOA compatible → utiliser comme résultat principal (meilleure précision)
                centroid_lat = tdoa_result['lat']
                centroid_lon = tdoa_result['lon']
                region = tdoa_result['region']
                conf_radius_km = tdoa_result['confidence_km']
                method = 'gps_power_multilateration'
                tdoa_info['used'] = True
                tdoa_info['skip_tdoa_delta_km'] = round(tdoa_dist, 0)
                logger.info('[FFT_TRIANG] TDOA accepté — Δ skip/TDOA = %.0f km', tdoa_dist)
            else:
                # TDOA trop éloigné du skip-distance → fallback (multi-hop complexe probable)
                tdoa_info['used'] = False
                tdoa_info['skip_tdoa_delta_km'] = round(tdoa_dist, 0)
                logger.info('[FFT_TRIANG] TDOA rejeté — Δ skip/TDOA = %.0f km > 500', tdoa_dist)

    result = {
        'lat':             round(centroid_lat, 2),
        'lon':             round(centroid_lon, 2),
        'region':          region,
        'confidence_km':   conf_radius_km,
        'n_stations':      len(same_zone),
        'n_pairs':         n_pairs,
        'n_intersections': len(intersection_pts),
        'dominant_zone':   dominant_zone,
        'cross_zone':      cross_info,
        'tdoa':            tdoa_info,
        'method':          method,
    }
    return result


# ──────────────────────────────────────────────────────────────────────────────
# DB helpers
# ──────────────────────────────────────────────────────────────────────────────

def _get_sdr_db_path() -> str:
    root = Path(__file__).parent.parent.parent
    p    = root / 'instance' / 'sdr.db'
    if not p.exists():
        p = root / 'instance' / 'geopol.db'
    return str(p)


def _get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(_get_sdr_db_path(), timeout=30)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=15000")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


def _init_daily_table() -> None:
    try:
        conn = _get_conn()
        try:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS sdr_fft_daily (
                    id               INTEGER PRIMARY KEY AUTOINCREMENT,
                    scan_date        TEXT NOT NULL,
                    frequency_khz    REAL NOT NULL,
                    freq_name        TEXT,
                    freq_category    TEXT,
                    total_signals    INTEGER DEFAULT 0,
                    scan_count       INTEGER DEFAULT 0,
                    anomaly_count    INTEGER DEFAULT 0,
                    max_anomaly_lvl  TEXT,
                    first_anomaly_ts TEXT,
                    last_anomaly_ts  TEXT,
                    max_ratio        REAL DEFAULT 0.0,
                    max_power_delta  REAL DEFAULT 0.0,
                    station_ids      TEXT DEFAULT '[]',
                    -- Triangulation du jour (meilleure estimation)
                    best_lat         REAL,
                    best_lon         REAL,
                    best_region      TEXT,
                    best_conf_km     REAL,
                    UNIQUE(scan_date, frequency_khz)
                )
            """)
            conn.commit()
        finally:
            conn.close()
    except Exception as e:
        logger.warning('[FFT_TASK] _init_daily_table: %s', e)


def _max_opt(a, b):
    """Maximum des valeurs présentes ; None si aucune."""
    vals = [v for v in (a, b) if v is not None]
    return max(vals) if vals else None


def _upsert_daily(today: str, freq_khz: float, freq_name: str, freq_category: str,
                  signal_count: Optional[int], is_anomaly: bool, anomaly_level: Optional[str],
                  count_ratio: Optional[float], power_delta: Optional[float], station_name: str,
                  triangulation: Optional[Dict] = None) -> None:
    conn = None
    try:
        conn  = _get_conn()
        now   = datetime.utcnow().isoformat()
        conn.execute("""
            INSERT OR IGNORE INTO sdr_fft_daily
            (scan_date, frequency_khz, freq_name, freq_category,
             total_signals, scan_count, station_ids)
            VALUES (?, ?, ?, ?, 0, 0, '[]')
        """, (today, freq_khz, freq_name, freq_category))
        cur = conn.execute("""
            SELECT total_signals, scan_count, anomaly_count, max_anomaly_lvl,
                   first_anomaly_ts, max_ratio, max_power_delta, station_ids,
                   best_conf_km
            FROM sdr_fft_daily WHERE scan_date=? AND frequency_khz=?
        """, (today, freq_khz))
        row = cur.fetchone()
        if not row:
            return

        (total_s, scan_c, anom_c, max_lvl, first_ts,
         max_r, max_d, st_json, best_conf) = row

        total_s = (total_s or 0) + (signal_count or 0)   # somme des signaux comptés ; une fréquence non lue n'ajoute rien
        scan_c  = (scan_c or 0) + 1

        _ord = {'minor': 1, 'moderate': 2, 'major': 3}
        if is_anomaly and anomaly_level:
            anom_c  = (anom_c or 0) + 1
            first_ts = first_ts or now
            if _ord.get(anomaly_level, 0) > _ord.get(max_lvl, 0):
                max_lvl = anomaly_level
            max_r = _max_opt(max_r, count_ratio)
            max_d = _max_opt(max_d, power_delta)

        try:
            stations = set(json.loads(st_json or '[]'))
        except Exception:
            stations = set()
        if station_name and station_name != 'unknown':
            stations.add(station_name)

        # Triangulation : ne mettre à jour que si meilleure confiance (rayon plus petit)
        new_lat = new_lon = new_region = new_conf = None
        if triangulation:
            t_conf = triangulation.get('confidence_km', 9999)
            if best_conf is None or t_conf < (best_conf or 9999):
                new_lat    = triangulation['lat']
                new_lon    = triangulation['lon']
                new_region = triangulation['region']
                new_conf   = t_conf

        conn.execute("""
            UPDATE sdr_fft_daily SET
                total_signals   = ?,
                scan_count      = ?,
                anomaly_count   = ?,
                max_anomaly_lvl = ?,
                first_anomaly_ts = COALESCE(?, first_anomaly_ts),
                last_anomaly_ts  = CASE WHEN ? THEN ? ELSE last_anomaly_ts END,
                max_ratio        = ?,
                max_power_delta  = ?,
                station_ids      = ?,
                best_lat  = COALESCE(?, best_lat),
                best_lon  = COALESCE(?, best_lon),
                best_region = COALESCE(?, best_region),
                best_conf_km = COALESCE(?, best_conf_km)
            WHERE scan_date=? AND frequency_khz=?
        """, (
            total_s, scan_c, anom_c, max_lvl,
            first_ts,
            1 if is_anomaly else 0, now,
            max_r,
            max_d,
            json.dumps(sorted(stations)),
            new_lat, new_lon, new_region, new_conf,
            today, freq_khz,
        ))
        conn.commit()
    except Exception as e:
        logger.warning('[FFT_TASK] _upsert_daily: %s', e)
    finally:
        if conn:
            conn.close()


# ──────────────────────────────────────────────────────────────────────────────
# Signaux de référence — données sources (Phase 4)
# ──────────────────────────────────────────────────────────────────────────────

_REFERENCE_SIGNALS_SEED = [
    {
        'name': 'WWV',
        'lat': 40.677, 'lon': -105.040,
        'frequencies': [2500.0, 5000.0, 10000.0, 15000.0, 20000.0],
        'tx_power_kw': 10.0, 'country': 'US',
        'notes': 'NIST Fort Collins CO — signaux horaires 24h/24',
    },
    {
        'name': 'WWVH',
        'lat': 21.994, 'lon': -159.769,
        'frequencies': [2500.0, 5000.0, 10000.0, 15000.0],
        'tx_power_kw': 2.5, 'country': 'US',
        'notes': 'NIST Kauai HI — Pacifique',
    },
    {
        'name': 'CHU',
        'lat': 45.298, 'lon': -75.753,
        'frequencies': [3330.0, 7850.0, 14670.0],
        'tx_power_kw': 10.0, 'country': 'CA',
        'notes': 'NRC Ottawa — signaux horaires Canada',
    },
    {
        'name': 'RWM',
        'lat': 55.729, 'lon': 37.630,
        'frequencies': [4996.0, 9996.0, 14996.0],
        'tx_power_kw': 10.0, 'country': 'RU',
        'notes': 'VNIIFTRI Moscou — étalon de fréquence',
    },
    {
        'name': 'BPM',
        'lat': 34.440, 'lon': 109.526,
        'frequencies': [2500.0, 5000.0, 10000.0],
        'tx_power_kw': 10.0, 'country': 'CN',
        'notes': "NTSC Xi'an — signaux horaires Chine",
    },
    {
        'name': 'UVB-76',
        'lat': 60.000, 'lon': 29.620,
        'frequencies': [4625.0],
        'tx_power_kw': 10.0, 'country': 'RU',
        'notes': 'Buzzer Pskov — référence relative inter-stations',
    },
    # ── Hémisphère Sud + Asie-Pacifique (Phase 4 extension) ──────
    {
        'name': 'LOL',
        'lat': -34.617, 'lon': -58.367,
        'frequencies': [5000.0, 10000.0, 15000.0],
        'tx_power_kw': 2.0, 'country': 'AR',
        'notes': 'Observatorio Naval Buenos Aires — signaux horaires Argentine',
    },
    {
        'name': 'BSF',
        'lat': 24.905, 'lon': 121.165,
        'frequencies': [5000.0, 10000.0, 15000.0],
        'tx_power_kw': 2.0, 'country': 'TW',
        'notes': 'TL Zhongli — signaux horaires Taïwan',
    },
    {
        'name': 'HLA',
        'lat': 36.384, 'lon': 127.374,
        'frequencies': [5000.0],
        'tx_power_kw': 2.0, 'country': 'KR',
        'notes': 'KRISS Daejeon — étalon de fréquence Corée du Sud',
    },
    {
        'name': 'YVTO',
        'lat': 10.503, 'lon': -66.914,
        'frequencies': [5000.0],
        'tx_power_kw': 1.0, 'country': 'VE',
        'notes': 'Observatorio Cagigal Caracas — signaux horaires Venezuela',
    },
    # ── Balises NCDXF/IARU (réseau mondial 18 balises, rotation 3 min) ──
    # Émettent en séquence de 10s chacune → détectables ~33% du temps
    # Puissance faible (100 W) mais positions très précises
    {
        'name': 'NCDXF-LU4AA',
        'lat': -34.615, 'lon': -58.427,
        'frequencies': [14100.0, 18110.0, 21150.0, 24930.0, 28200.0],
        'tx_power_kw': 0.1, 'country': 'AR',
        'notes': 'Balise NCDXF Buenos Aires — rotation 3 min (seq #12)',
    },
    {
        'name': 'NCDXF-VK6RBP',
        'lat': -31.950, 'lon': 115.860,
        'frequencies': [14100.0, 18110.0, 21150.0, 24930.0, 28200.0],
        'tx_power_kw': 0.1, 'country': 'AU',
        'notes': 'Balise NCDXF Perth — rotation 3 min (seq #6)',
    },
    {
        'name': 'NCDXF-JA2IGY',
        'lat': 34.811, 'lon': 137.181,
        'frequencies': [14100.0, 18110.0, 21150.0, 24930.0, 28200.0],
        'tx_power_kw': 0.1, 'country': 'JP',
        'notes': 'Balise NCDXF Japon — rotation 3 min (seq #7)',
    },
    {
        'name': 'NCDXF-ZL6B',
        'lat': -41.276, 'lon': 174.779,
        'frequencies': [14100.0, 18110.0, 21150.0, 24930.0, 28200.0],
        'tx_power_kw': 0.1, 'country': 'NZ',
        'notes': 'Balise NCDXF Nouvelle-Zélande — rotation 3 min (seq #5)',
    },
    {
        'name': 'NCDXF-4X6TU',
        'lat': 32.058, 'lon': 34.781,
        'frequencies': [14100.0, 18110.0, 21150.0, 24930.0, 28200.0],
        'tx_power_kw': 0.1, 'country': 'IL',
        'notes': 'Balise NCDXF Tel Aviv — rotation 3 min (seq #9)',
    },
    {
        'name': 'NCDXF-CS3B',
        'lat': 32.637, 'lon': -16.900,
        'frequencies': [14100.0, 18110.0, 21150.0, 24930.0, 28200.0],
        'tx_power_kw': 0.1, 'country': 'PT',
        'notes': 'Balise NCDXF Madère — rotation 3 min (seq #11), couverture Atlantique/Afrique',
    },
    {
        'name': 'NCDXF-OA4B',
        'lat': -12.045, 'lon': -77.030,
        'frequencies': [14100.0, 18110.0, 21150.0, 24930.0, 28200.0],
        'tx_power_kw': 0.1, 'country': 'PE',
        'notes': 'Balise NCDXF Lima — rotation 3 min (seq #13)',
    },
]


def _init_channel_tables() -> None:
    """Crée sdr_reference_signals et sdr_channel_calibration (idempotent)."""
    db_path = _get_sdr_db_path()
    conn = None
    try:
        conn = _get_conn()
        conn.execute("""
            CREATE TABLE IF NOT EXISTS sdr_reference_signals (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                name        TEXT NOT NULL UNIQUE,
                lat         REAL NOT NULL,
                lon         REAL NOT NULL,
                frequencies TEXT NOT NULL,
                tx_power_kw REAL,
                country     TEXT,
                notes       TEXT,
                is_active   BOOLEAN DEFAULT 1
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS sdr_channel_calibration (
                id                INTEGER PRIMARY KEY AUTOINCREMENT,
                station_name      TEXT NOT NULL,
                ref_signal        TEXT NOT NULL,
                freq_khz          REAL NOT NULL,
                measured_at       TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                measured_power_db REAL,
                station_lat       REAL,
                station_lon       REAL,
                actual_skip_km    REAL,
                estimated_skip_km REAL,
                correction_factor REAL,
                zone              TEXT,
                quality           REAL DEFAULT 0.5,
                UNIQUE(station_name, ref_signal, freq_khz)
            )
        """)
        conn.commit()
        # Seeder les références
        for ref in _REFERENCE_SIGNALS_SEED:
            conn.execute("""
                INSERT OR IGNORE INTO sdr_reference_signals
                (name, lat, lon, frequencies, tx_power_kw, country, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (ref['name'], ref['lat'], ref['lon'],
                  json.dumps(ref['frequencies']),
                  ref.get('tx_power_kw'), ref.get('country'), ref.get('notes')))
        conn.commit()
        # Migration : ajouter n_hops si absent (idempotent)
        try:
            conn.execute("ALTER TABLE sdr_channel_calibration ADD COLUMN n_hops INTEGER DEFAULT 1")
            conn.commit()
        except Exception:
            pass  # colonne déjà présente
        logger.info('[FFT_CAL] Tables canal OK — %s', db_path)
    except Exception as e:
        logger.error('[FFT_CAL] _init_channel_tables ERREUR (path=%s): %s', db_path, e)
    finally:
        if conn:
            conn.close()


def _get_reference_signals() -> List[Dict]:
    """Retourne les signaux de référence actifs depuis sdr_reference_signals."""
    conn = None
    try:
        conn = _get_conn()
        c    = conn.cursor()
        c.execute("""
            SELECT name, lat, lon, frequencies, tx_power_kw, country
            FROM sdr_reference_signals WHERE is_active=1
        """)
        rows = c.fetchall()
        result = []
        for name, lat, lon, freqs_json, tx_kw, country in rows:
            try:
                freqs = json.loads(freqs_json)
            except Exception:
                continue
            result.append({'name': name, 'lat': lat, 'lon': lon,
                           'frequencies': freqs, 'tx_power_kw': tx_kw, 'country': country})
        return result
    except Exception as e:
        logger.warning('[FFT_CAL] _get_reference_signals: %s', e)
        return []
    finally:
        if conn:
            conn.close()


def _aggregate_band_corrections(calibration_rows: List[Dict]) -> Dict:
    """
    Agrège les facteurs de correction par bande, pondérés par qualité × décroissance temporelle.

    Chaque row contient 'weight' = quality × temporal_decay (calculé en amont).
    Si 'weight' absent, fallback sur 'quality' brut (rétro-compatible).

    Retourne {'bands': {band: {factor, quality, n}}, 'per_station': {...}}.
    """
    band_data: Dict[str, List] = {}
    station_data: Dict[str, Dict[str, List]] = {}

    for row in calibration_rows:
        factor  = row.get('correction_factor')
        quality = row.get('quality', 0.0)
        weight  = row.get('weight', quality)  # fallback quality si pas de weight
        if factor is None or quality < 0.1:
            continue
        if not (0.5 <= factor <= 2.0):  # sanity check resserré
            continue
        band    = _freq_to_band(row['freq_khz'])
        station = row['station_name']
        band_data.setdefault(band, []).append((factor, weight))
        station_data.setdefault(station, {}).setdefault(band, []).append((factor, weight))

    def _wavg(pairs):
        total_w = sum(w for _, w in pairs)
        if total_w < 0.01:
            return None, 0.0
        f = sum(v * w for v, w in pairs) / total_w
        q = total_w / len(pairs)
        return round(f, 4), round(q, 3)

    bands_out = {}
    for band, pairs in band_data.items():
        if len(pairs) < 2:
            continue
        f, q = _wavg(pairs)
        if f:
            bands_out[band] = {'factor': f, 'quality': q, 'n': len(pairs)}

    per_station_out = {}
    for station, band_map in station_data.items():
        per_station_out[station] = {}
        for band, pairs in band_map.items():
            f, q = _wavg(pairs)
            if f and q > 0.3:
                per_station_out[station][band] = {'factor': f, 'quality': q}

    return {'bands': bands_out, 'per_station': per_station_out}


# Référence d'une fréquence : chaque station contre son propre passé (audit du 21/12/2026, T2). Avant : la moyenne des
# 10 dernières lignes de la fréquence, toutes stations confondues, c'est-à-dire d'autres stations que celles du scan
# (tirage aléatoire de 17), sur des récepteurs dont les échelles de puissance diffèrent de 20 dB ; mesuré sur 24 h,
# 4 anomalies sur 5 venaient du changement de stations.
_BASELINE_PER_STATION   = 10   # dernières lectures de la même station sur la même fréquence, dans la même zone solaire
_BASELINE_MIN_READINGS  = 3    # en dessous, la station n'a pas de référence
_BASELINE_MAX_AGE_DAYS  = 7    # fenêtre : le crépuscule ne dure qu'une heure environ, deux fois par jour
_MIN_REF_STATIONS       = 2    # stations avec référence nécessaires pour décider d'une anomalie


def _get_db_baseline(freq_khz_list: List[float], stations: Optional[List[Dict[str, Any]]] = None,
                     utc_now: Optional[datetime] = None) -> Dict[float, Dict[str, Dict[str, Any]]]:
    """Référence par fréquence et par station : {freq: {station: {avg_signal_count, avg_power_db, n, zone}}}.

    La propagation HF change du jour à la nuit : la référence d'une station ne compte que ses lectures prises dans la
    même zone solaire qu'elle est maintenant (jour, crépuscule, nuit : `_solar_zone`, à la position de la station et
    à l'heure de chaque lecture). Moyennes des `_BASELINE_PER_STATION` dernières lectures réelles de cette zone, sur
    au plus `_BASELINE_MAX_AGE_DAYS` jours ; une station qui en a moins de `_BASELINE_MIN_READINGS`, ou sans position
    connue, n'a pas de référence. Une puissance jamais mesurée reste None (jamais −80 dB)."""
    baseline: Dict[float, Dict[str, Dict[str, Any]]] = {}
    if not freq_khz_list or not stations:
        return baseline
    utc_now = utc_now or datetime.utcnow()
    geo = {s['name']: (s['lat'], s['lon']) for s in stations
           if s.get('name') and s.get('lat') is not None and s.get('lon') is not None}
    if not geo:
        return baseline
    zone_now = {name: _solar_zone(lat, lon, utc_now) for name, (lat, lon) in geo.items()}
    conn = None
    try:
        conn = _get_conn()
        c    = conn.cursor()
        for f in freq_khz_list:
            c.execute("""
                SELECT source, scan_time, signal_count, avg_power_db FROM sdr_fft_activity
                WHERE frequency_khz=? AND data_state='real' AND source IS NOT NULL
                  AND scan_time > datetime('now', ?)
                ORDER BY scan_time DESC, id DESC
            """, (f, f'-{_BASELINE_MAX_AGE_DAYS} days'))
            per_station: Dict[str, List[Tuple[Any, Any]]] = {}
            for source, scan_time, count, power in c.fetchall():
                if source not in geo:
                    continue
                lst = per_station.setdefault(source, [])
                if len(lst) >= _BASELINE_PER_STATION:
                    continue
                try:
                    t = datetime.fromisoformat(str(scan_time).replace('Z', ''))
                except ValueError:
                    continue
                lat, lon = geo[source]
                if _solar_zone(lat, lon, t) != zone_now[source]:
                    continue
                lst.append((count, power))
            refs = {}
            for station, vals in per_station.items():
                counts = [v[0] for v in vals if v[0] is not None]
                powers = [v[1] for v in vals if v[1] is not None]
                if len(counts) < _BASELINE_MIN_READINGS:
                    continue
                refs[station] = {
                    'avg_signal_count': sum(counts) / len(counts),
                    'avg_power_db':     (sum(powers) / len(powers)) if powers else None,
                    'n':                len(counts),
                    'zone':             zone_now[station],
                }
            if refs:
                baseline[f] = refs
    except Exception as e:
        logger.warning('[FFT_TASK] baseline: %s', e)
    finally:
        if conn:
            conn.close()
    return baseline


def _anomaly_level(count_ratio: Optional[float], power_delta: Optional[float]):
    """(niveau, valeur) selon les seuils `_ANOMALY_LEVELS` ; une grandeur absente ne franchit aucun seuil."""
    for min_r, min_d, lvl, conf in _ANOMALY_LEVELS:
        if (count_ratio is not None and count_ratio >= min_r) or (power_delta is not None and power_delta >= min_d):
            return lvl, conf
    return None, None


def _detect_radio_anomalies(per_freq: Dict[float, List[Dict]], baseline: Dict[float, Dict[str, Dict]],
                            freq_meta: Dict[float, Dict]) -> List[Dict]:
    """Anomalies radio d'un scan : chaque station est comparée à sa propre référence (même station, même fréquence).

    - rapport de comptage de la station : comptage / moyenne de sa référence ; indéfini (None) quand sa référence n'a
      aucun signal ;
    - écart de puissance de la station : puissance − puissance moyenne de sa référence (même récepteur, même échelle) ;
    - la fréquence prend les médianes de ces grandeurs sur ses stations qui ont une référence, au moins
      `_MIN_REF_STATIONS` ; en dessous, pas d'anomalie (une indication absente vaut mieux qu'une fausse) ;
    - `confirming_readings` : les stations dont la propre lecture franchit un seuil (corrélation spatiale)."""
    anomalies = []
    for freq_khz, readings in per_freq.items():
        refs = baseline.get(freq_khz) or {}
        ratios, deltas, base_counts, confirming = [], [], [], []
        n_ref = 0
        for rd in readings:
            ref = refs.get(rd.get('name'))
            if not ref:
                continue
            n_ref += 1
            base_counts.append(ref['avg_signal_count'])
            count = _finite_or_none(rd.get('signal_count'))
            r = (count / ref['avg_signal_count']) if (count is not None and ref['avg_signal_count'] > 0) else None
            power = _finite_or_none(rd.get('avg_power_db'))
            d = (power - ref['avg_power_db']) if (power is not None and ref.get('avg_power_db') is not None) else None
            if r is not None:
                ratios.append(r)
            if d is not None:
                deltas.append(d)
            if _anomaly_level(r, d)[0] is not None:
                confirming.append(rd)
        if n_ref < _MIN_REF_STATIONS:
            continue
        count_ratio = statistics.median(ratios) if ratios else None
        power_delta = statistics.median(deltas) if deltas else None
        level, confidence = _anomaly_level(count_ratio, power_delta)
        if level is None:
            continue

        agg = _aggregate_readings(readings)
        triangulation = _triangulate_from_stations(readings, freq_khz)
        if triangulation:
            logger.info(
                '[FFT_TASK] Triangulation %.0f kHz : %s (±%d km, %d stations, %d paires)',
                freq_khz, triangulation['region'], triangulation['confidence_km'],
                triangulation['n_stations'], triangulation['n_pairs'],
            )
        meta = freq_meta.get(freq_khz, {})
        anomalies.append({
            'freq_khz':      freq_khz,
            'name':          meta.get('name', f'{freq_khz} kHz'),
            'category':      meta.get('category', 'utility'),
            'level':         level,
            'confidence':    confidence,
            'signal_count':  agg.get('signal_count'),
            'base_count':    round(statistics.median(base_counts), 1),
            'count_ratio':   round(count_ratio, 2) if count_ratio is not None else None,
            'power_delta':   round(power_delta, 1) if power_delta is not None else None,
            'avg_power_db':  round(agg['avg_power_db'], 1) if agg.get('avg_power_db') is not None else None,
            'n_stations':    agg.get('n_stations', len(readings)),
            'n_ref_stations': n_ref,
            'reference':     'station',
            'station':       agg.get('station'),
            'readings':      readings,
            'confirming_readings': confirming,
            'triangulation': triangulation,
        })
    return anomalies


_ACTIVITY_INDEX_READY = False


def _init_activity_indexes() -> None:
    """Index de `sdr_fft_activity` (une fois par processus) : la table, sans index, était relue en entier pour chaque
    fréquence à chaque scan (référence par station) et à chaque passage de l'archive. La purge des lignes déjà archivées
    est faite par l'archive (`Flask/modules/archive/sources.py`, `purge_sdr_fft_activity`)."""
    global _ACTIVITY_INDEX_READY
    if _ACTIVITY_INDEX_READY:
        return
    conn = None
    try:
        conn = _get_conn()
        conn.execute('CREATE INDEX IF NOT EXISTS idx_sdr_fft_activity_freq_time '
                     'ON sdr_fft_activity (frequency_khz, scan_time)')
        conn.execute('CREATE INDEX IF NOT EXISTS idx_sdr_fft_activity_time ON sdr_fft_activity (scan_time)')
        conn.commit()
        _ACTIVITY_INDEX_READY = True
    except Exception as e:
        logger.warning('[FFT_TASK] index de sdr_fft_activity : %s', e)
    finally:
        if conn:
            conn.close()


def _get_stations_with_geo() -> List[Dict[str, Any]]:
    """
    Retourne les stations KiwiSDR/OpenWebRX online avec leur géolocalisation.
    Exclut websdr_classic (pas de FFT WebSocket).
    """
    conn = None
    try:
        conn = _get_conn()
        c    = conn.cursor()
        c.execute("""
            SELECT id, name, url,
                   COALESCE(server_type, 'unknown') as server_type,
                   latitude, longitude, COALESCE(country, '') as country,
                   COALESCE(freq_min_khz, 0) as freq_min_khz,
                   COALESCE(freq_max_khz, 30000) as freq_max_khz
            FROM websdr_servers
            WHERE status='online'
              AND COALESCE(server_type,'unknown') != 'websdr_classic'
            ORDER BY CASE WHEN response_time IS NULL THEN 9999
                          ELSE response_time END ASC
        """)
        rows = c.fetchall()
        stations = []
        for sid, name, url, stype, lat, lon, country, fmin, fmax in rows:
            s = {'id': sid, 'name': name, 'url': url, 'server_type': stype,
                 'freq_min_khz': fmin or 0, 'freq_max_khz': fmax or 30000}
            if lat is not None and lon is not None:
                try:
                    s['lat']     = float(lat)
                    s['lon']     = float(lon)
                    s['country'] = country
                except (TypeError, ValueError):
                    pass
            stations.append(s)
        return stations
    except Exception as e:
        logger.error('[FFT_TASK] get_stations_with_geo: %s', e)
        return []
    finally:
        if conn:
            conn.close()


def _save_fft_result_to_db(freq_khz: float, data: Dict[str, Any],
                            station_name: str) -> None:
    """Persiste un résultat FFT réel dans sdr_fft_activity."""
    try:
        conn = _get_conn()
        try:
            conn.execute("""
                INSERT INTO sdr_fft_activity
                (frequency_khz, signal_count, avg_power_db, max_power_db,
                 activity_level, source, data_state, notes, snr_db, noise_floor_db)
                VALUES (?, ?, ?, ?, ?, ?, 'real', ?, ?, ?)
            """, (
                freq_khz,
                data.get('signal_count', 0),
                data.get('avg_power_db'),
                data.get('max_power_db'),
                data.get('activity_level', 'unknown'),
                station_name,
                f"station:{station_name}",
                data.get('snr_db'),
                data.get('noise_floor_db'),
            ))
            conn.commit()
        finally:
            conn.close()
    except Exception as e:
        logger.debug('[FFT_TASK] save_fft_result: %s', e)


# ──────────────────────────────────────────────────────────────────────────────
# Scan multi-station (brut, sans fusion)
# ──────────────────────────────────────────────────────────────────────────────

def _scan_all_stations_raw(
    stations: List[Dict[str, Any]],
    freq_khz_list: List[float],
    utc_now: datetime,
) -> Dict[float, List[Dict[str, Any]]]:
    """
    Appelle scan_parallel_sync() directement pour obtenir les résultats
    bruts PAR STATION (pas fusionnés).

    Retourne :
      {freq_khz: [{name, lat, lon, zone, skip_km, signal_count, avg_power_db, ...}]}
    """
    try:
        from Flask.sdr.services.real_scanner import scan_parallel_sync
    except ImportError:
        try:
            from sdr.services.real_scanner import scan_parallel_sync
        except ImportError:
            logger.error('[FFT_TASK] real_scanner non disponible')
            return {}

    if not stations or not freq_khz_list:
        return {}

    # Log de l'état de calibration avant le scan
    cal_check = _get_calibration_from_redis()
    if cal_check and cal_check.get('bands'):
        logger.debug('[FFT_TASK] Calibration ionosphérique active — bandes: %s',
                     list(cal_check['bands'].keys()))
    # Phase 6A/6B : log EMA + SNR pockets + Kp mode
    if cal_check:
        kp_mode = cal_check.get('kp_mode', 'normal')
        ema_n = cal_check.get('ema_n_updates', 0)
        snr_pockets = cal_check.get('snr_pockets', [])
        if kp_mode != 'normal' or snr_pockets:
            logger.info('[FFT_TASK] Phase 6 — Kp mode=%s, EMA updates=%d, SNR pockets=%d',
                        kp_mode, ema_n, len(snr_pockets))
            for p in snr_pockets:
                logger.debug('[FFT_TASK] SNR pocket: %.0f kHz (%s) SNR=%.1f stab=%.2f',
                             p.get('freq_khz', 0), p.get('band', '?'),
                             p.get('median_snr', 0), p.get('stability', 0))

    station_results = scan_parallel_sync(
        stations=stations,
        frequencies_khz=freq_khz_list,
        max_concurrent=4,
        timeout_total=60.0,
    )

    # Construire dict {freq_khz: [readings par station]}
    per_freq: Dict[float, List[Dict]] = {}

    # foF2 par station KiwiSDR (Phase 5E — EIS > GIRO > empirique)
    _sw_fft = _get_space_weather_from_redis()
    _fof2_map_fft = _sw_fft.get('fof2_stations', {})

    for station_result in station_results:
        sname   = station_result.get('station', 'unknown')
        freqs   = station_result.get('frequencies', {})
        stype   = station_result.get('server_type', 'unknown')
        scan_ts = station_result.get('scan_ts')

        # Retrouver la géolocalisation de cette station
        station_meta = next(
            (s for s in stations if s.get('name') == sname), {}
        )
        s_lat = station_meta.get('lat')
        s_lon = station_meta.get('lon')

        zone    = _solar_zone(s_lat, s_lon, utc_now) if s_lat is not None else 'unknown'
        _fof2_stn = _fof2_map_fft.get(sname, {})
        _fof2_val = _fof2_stn.get('fof2_mhz', 0.0) if _fof2_stn else 0.0

        for freq_khz, metrics in freqs.items():
            if s_lat is not None:
                skip_km, skip_method = _estimate_skip_km_calibrated(
                    freq_khz, zone, s_lat, sname, fof2_mhz=_fof2_val)
            else:
                skip_km, skip_method = None, 'estimated'
            reading = {
                'name':          sname,
                'lat':           s_lat,
                'lon':           s_lon,
                'country':       station_meta.get('country', ''),
                'zone':          zone,
                'skip_km':       skip_km,
                'skip_method':   skip_method,
                # Grandeur non mesurée : None (jamais 0 signal, −80 dB ou SNR 0)
                'signal_count':  metrics.get('signal_count'),
                'avg_power_db':  metrics.get('avg_power_db'),
                'max_power_db':  metrics.get('max_power_db'),
                'snr_db':        metrics.get('snr_db'),
                'activity_level': metrics.get('activity_level', 'unknown'),
                'server_type':   stype,
                'gps_disciplined': stype == 'kiwisdr',
                'scan_ts':       scan_ts,
            }
            per_freq.setdefault(freq_khz, []).append(reading)

            # Sauvegarder en DB pour historique baseline
            _save_fft_result_to_db(freq_khz, metrics, sname)

    return per_freq


def _aggregate_readings(readings: List[Dict]) -> Dict[str, Any]:
    """
    Agrège les lectures de plusieurs stations pour une fréquence.
    Utilise la médiane pour signal_count (robuste aux outliers).
    Affichage et cumul seulement : la détection compare chaque station à sa propre référence
    (`_detect_radio_anomalies`), jamais ces médianes entre stations. Une grandeur sans lecture reste None.
    """
    if not readings:
        return {}
    counts = sorted(r['signal_count'] for r in readings if r.get('signal_count') is not None)
    powers = sorted(r['avg_power_db'] for r in readings if r.get('avg_power_db') is not None)
    return {
        'signal_count': counts[len(counts) // 2] if counts else None,
        'avg_power_db': powers[len(powers) // 2] if powers else None,
        'n_stations':   len(readings),
        'station':      readings[0]['name'],   # station principale (1ère)
    }


# ──────────────────────────────────────────────────────────────────────────────
# RAG
# ──────────────────────────────────────────────────────────────────────────────

def _build_daily_summary_text(today: str) -> str:
    conn = None
    try:
        conn = _get_conn()
        c    = conn.cursor()
        c.execute("""
            SELECT frequency_khz, freq_name, freq_category,
                   total_signals, scan_count, anomaly_count,
                   max_anomaly_lvl, first_anomaly_ts, last_anomaly_ts,
                   max_ratio, max_power_delta, station_ids,
                   best_lat, best_lon, best_region, best_conf_km
            FROM sdr_fft_daily WHERE scan_date=?
            ORDER BY anomaly_count DESC, total_signals DESC
        """, (today,))
        rows = c.fetchall()
    except Exception as e:
        logger.warning('[FFT_DAILY] lecture sdr_fft_daily: %s', e)
        return ''
    finally:
        if conn:
            conn.close()

    if not rows:
        return f'[SDR FFT DAILY {today}] Aucune donnée collectée.'

    lines = [
        f'[SDR FFT DAILY SUMMARY — {today}]',
        f'Fréquences actives : {len(rows)}, 1 scan toutes les 10 min (UTC)',
        '',
        'ACTIVITÉ PAR FRÉQUENCE:',
    ]
    anom_lines = []
    for row in rows:
        (freq_khz, fname, fcat, total_s, scan_c, anom_c,
         max_lvl, first_ts, last_ts, max_r, max_d, st_json,
         b_lat, b_lon, b_region, b_conf) = row

        scan_c  = scan_c  or 0
        total_s = total_s or 0
        anom_c  = anom_c  or 0
        avg_s   = round(total_s / scan_c, 1) if scan_c > 0 else 0
        cat_lbl = _CATEGORY_LABELS.get(fcat, fcat or '?')

        line = (f"- {fname or f'{freq_khz} kHz'} ({cat_lbl}, {freq_khz} kHz): "
                f"{total_s} émissions/jour, moy {avg_s}/scan ({scan_c} scans réels)")

        if anom_c > 0:
            lvl_fr = _LEVEL_FR.get(max_lvl, max_lvl or '?')
            line += f" — {anom_c} anomalie(s) {lvl_fr}, pic ×{_fmt(max_r)}"
            if b_region:
                line += f", zone estimée : {b_region}"
                if b_lat and b_lon:
                    line += f" ({b_lat:.1f}°N, {b_lon:.1f}°E, ±{b_conf:.0f} km)"
            if first_ts:
                line += f", 1ère à {first_ts[:16]} UTC"
            anom_lines.append(f"  ANOMALIE {fcat}: {fname} — {lvl_fr} ×{_fmt(max_r)}"
                               + (f" → {b_region}" if b_region else ''))

        try:
            sts = json.loads(st_json or '[]')
            if sts:
                line += f", stations: {', '.join(sts)}"
        except Exception:
            pass
        lines.append(line)

    if anom_lines:
        lines += ['', 'ANOMALIES DU JOUR:'] + anom_lines

    lines += [
        '',
        ('NOTE: Localisation estimée via triangulation sphérique HF (cercles de saut '
         'ionosphérique, Phase 2) avec contrainte cross-zone solaire (Phase 3). '
         'Calibration canal passif WWV/CHU/RWM/BPM (Phase 4). '
         'Modèle simplifié — pour précision optimale: IRI-2016 + VOACAP.'),
    ]
    return '\n'.join(lines)


def _inject_into_rag(today: str, text: str) -> bool:
    """Stocke le résumé FFT dans Redis pour récupération par _extract_redis_intelligence()."""
    if not text:
        return False
    try:
        from Flask.utils.redis_cache import redis_set
        redis_set('sdr:fft:daily_summary', {
            'date': today,
            'summary': text,
            'source': 'sdr_fft',
        }, 86400)  # TTL 24h
        logger.info('[FFT_DAILY] Résumé SDR→Redis: sdr_fft_daily_%s', today)
        return True
    except Exception as e:
        logger.warning('[FFT_DAILY] Redis échoué (%s) — résumé logué', e)
        logger.info('[FFT_DAILY]\n%s', text)
        return False


# ──────────────────────────────────────────────────────────────────────────────
# Tâches Celery
# ──────────────────────────────────────────────────────────────────────────────

try:
    from Flask.celery_app import celery_app
except ImportError:
    from celery_app import celery_app


def _publish_radio_events(anomalies) -> int:
    """Publie les anomalies radio comme événements de l'Oracle (un par catégorie et zone) ; rend le nombre publié.
    L'événement porte le libellé, le niveau (signals) et la valeur du dernier relevé (S1 de l'audit en ligne, décision
    de l'auteur du 21/12/2026)."""
    try:
        from Flask.oracle.oracle_db import init_db, upsert_event, add_event_signal
    except ImportError:
        from oracle.oracle_db import init_db, upsert_event, add_event_signal

    init_db()
    n_events = 0

    for anomaly in anomalies:
        cat       = anomaly['category']
        t         = anomaly['triangulation']
        cat_label = _CATEGORY_LABELS.get(cat, cat.title())
        level_fr  = _LEVEL_FR.get(anomaly['level'], anomaly['level'])

        # Localisation Oracle : région triangulée ou 'Global'
        oracle_location = t['region'] if t else 'Global'

        ratio_txt = 'n.d.' if anomaly.get('count_ratio') is None else anomaly['count_ratio']
        label = (
            f"Anomalie radio {cat_label} — {anomaly['name']} "
            f"(×{ratio_txt} baseline, {level_fr}"
            + (f", zone: {t['region']}" if t else '') + ')'
        )

        signals_meta = [
            f"freq:{anomaly['freq_khz']}kHz",
            f"signal_count:{_fmt(anomaly.get('signal_count'), 'd')}",
            f"ratio:{ratio_txt}",
            f"power_delta:{_fmt(anomaly.get('power_delta'))}dB",
            f"n_stations:{anomaly['n_stations']}",
            f"n_ref_stations:{anomaly.get('n_ref_stations', '?')}",
            "reference:station",
            f"level:{anomaly['level']}",
        ]
        if t:
            signals_meta += [
                f"triang_lat:{t['lat']}",
                f"triang_lon:{t['lon']}",
                f"triang_conf_km:{t['confidence_km']}",
                f"triang_stations:{t['n_stations']}",
                f"triang_zone:{t['dominant_zone']}",
                f"triang_method:{t['method']}",
            ]
        else:
            signals_meta.append(f"station:{anomaly['station']}")

        try:
            event_id, created = upsert_event(
                event_type=_CATEGORY_TO_EVENT_TYPE.get(cat, 'radio_surge_utility'),
                location=oracle_location,
                label=label,
                confidence=anomaly['confidence'],
                signals=signals_meta,
                refresh_label=True,      # le libellé porte la dernière lecture du capteur
                latest_confidence=True,  # la valeur aussi (S1, décision de l'auteur du 21/12/2026)
            )
            add_event_signal(event_id, source_type='sdr_fft',
                             reference_id=f"{anomaly['freq_khz']}kHz")
            if t:
                add_event_signal(event_id, source_type='sdr_triangulation',
                                 reference_id=(
                                     f"lat={t['lat']},lon={t['lon']},"
                                     f"conf={t['confidence_km']}km,"
                                     f"zone={t['dominant_zone']}"
                                 )[:200])
            n_events += 1
            logger.info('[FFT_TASK] EVENT %s: %s (loc=%s, conf=%.2f)',
                        'CRÉÉ' if created else 'MAJ',
                        label[:80], oracle_location, anomaly['confidence'])
        except Exception as e:
            logger.warning('[FFT_TASK] upsert_event: %s', e)
    return n_events


@celery_app.task(
    name='Flask.tasks.sdr_tasks.fft_spectrum_scan',
    bind=True,
    time_limit=660,
    soft_time_limit=600,
    queue='celery',
    max_retries=0,
)
@_task_dedup(lock_ttl=300)
def fft_spectrum_scan(self):
    """
    Cycle de scan FFT spectral (*/10 min) :
      1. Stations online avec géolocalisation
      2. Scan parallèle multi-station via scan_parallel_sync (résultats bruts)
      3. Zone solaire + skip HF par station
      4. Agrégation médiane par fréquence
      5. Comparaison baseline → anomalies
      6. Triangulation sphérique si ≥2 stations géolocalisées
      7. Accumulation journalière sdr_fft_daily
      8. EVENT Oracle avec localisation estimée
      9. Snapshot Redis sdr:fft:latest (TTL 15 min)
    """
    start = datetime.utcnow()
    today = start.strftime('%Y-%m-%d')
    logger.info('[FFT_TASK] Démarrage scan — %s UTC', start.isoformat())

    _init_daily_table()
    _init_channel_tables()
    _init_activity_indexes()

    # ── 1. Fréquences configurées ─────────────────────────────────────────────
    try:
        from Flask.sdr.services.fft_activity_service import FFTActivityService
    except ImportError:
        from sdr.services.fft_activity_service import FFTActivityService

    fft_svc    = FFTActivityService()
    freq_list  = fft_svc.get_frequency_list()
    if not freq_list:
        logger.info('[FFT_TASK] Aucune fréquence active')
        return {'success': True, 'scanned': 0, 'anomalies': 0}

    freq_meta     = {f['khz']: f for f in freq_list}
    freq_khz_list = [f['khz'] for f in freq_list]
    FORBIDDEN     = {121500.0}  # fréquences interdites (détresse aviation)
    # Exclure les fréquences de référence (gérées par channel_calibration_scan)
    freq_khz_list = [f for f in freq_khz_list
                     if f not in FORBIDDEN
                     and freq_meta[f].get('category') != 'time_reference']

    # ── 2. Stations avec géolocalisation ──────────────────────────────────────
    stations = _get_stations_with_geo()
    if not stations:
        logger.warning('[FFT_TASK] Aucune station online')
        return {'success': True, 'scanned': 0, 'anomalies': 0}

    geo_count = sum(1 for s in stations if s.get('lat') is not None)
    logger.info('[FFT_TASK] %d stations online (%d géolocalisées)', len(stations), geo_count)

    # Selection aleatoire de 17 stations parmi les online.
    # Pourquoi aleatoire : ne pas scanner toujours les memes operateurs
    # (courtoisie, eviter les bans, repartir la charge).
    # 17 = assez pour triangulation (>=2 geo), prime pour eviter les patterns.
    # Chaque station scannee ~22% des cycles = ~1 fois / 45 min au lieu de 10.
    MAX_SCAN_STATIONS = 17
    if len(stations) > MAX_SCAN_STATIONS:
        import random
        total_available = len(stations)
        stations = random.sample(stations, MAX_SCAN_STATIONS)
        logger.info('[FFT_TASK] %d stations selectionnees aleatoirement sur %d',
                     MAX_SCAN_STATIONS, total_available)

    # ── 3. Baseline ───────────────────────────────────────────────────────────
    baseline = _get_db_baseline(freq_khz_list, stations, start)   # même zone solaire que chaque station maintenant
    logger.info('[FFT_TASK] Baseline: %d/%d fréqs', len(baseline), len(freq_khz_list))

    # ── 4. Scan multi-station ─────────────────────────────────────────────────
    per_freq = _scan_all_stations_raw(stations, freq_khz_list, start)

    real_count = len(per_freq)
    logger.info('[FFT_TASK] %d fréquences avec données réelles', real_count)

    # ── 5. Snapshot Redis+tier2 ──────────────────────────────────────────────
    try:
        # État de calibration ionosphérique
        cal = _get_calibration_from_redis()
        cal_status = {}
        if cal:
            bands = cal.get('bands', {})
            per_station = cal.get('per_station', {})
            # Émetteurs détectés = ref_signals uniques dans les clés per_station
            detected_refs = set()
            for stn_bands in per_station.values():
                for band_data in stn_bands.values():
                    detected_refs.update(band_data.get('refs', []))
            # Détail par bande (factor, quality, n)
            bands_detail = {}
            for bname in ['HF-Low', 'HF-Mid', 'HF-High', 'LF', 'MW']:
                bd = bands.get(bname)
                if bd:
                    bands_detail[bname] = {
                        'factor':  bd.get('factor'),
                        'quality': bd.get('quality'),
                        'n':       bd.get('n', 0),
                    }
            # foF2 dominante (source la plus fréquente parmi les stations)
            fof2_source = 'N/A'
            sw_fof2 = _get_space_weather_from_redis()
            fof2_map = sw_fof2.get('fof2_stations', {})
            if fof2_map:
                sources = [v.get('source', '') for v in fof2_map.values() if v]
                if sources:
                    from collections import Counter
                    fof2_source = Counter(sources).most_common(1)[0][0]
            n_fof2_eis = sum(1 for v in fof2_map.values()
                            if v and v.get('source') == 'techtide_eis')
            n_fof2_giro = sum(1 for v in fof2_map.values()
                             if v and v.get('source') == 'giro')
            n_fof2_emp = sum(1 for v in fof2_map.values()
                            if v and v.get('source') == 'empirical_f107')

            cal_status = {
                'active':              True,
                'last_run':            cal.get('timestamp', ''),
                'stations_calibrated': cal.get('stations_calibrated', 0),
                'correction_hf_low':   bands.get('HF-Low',  {}).get('factor'),
                'correction_hf_mid':   bands.get('HF-Mid',  {}).get('factor'),
                'correction_hf_high':  bands.get('HF-High', {}).get('factor'),
                'bands_detail':        bands_detail,
                'n_ref_signals':       len(detected_refs) if detected_refs else None,
                'ionospheric_condition': cal.get('ionospheric_condition', 'unknown'),
                'kp_at_calibration':   cal.get('kp_at_calibration'),
                'fof2_source':         fof2_source,
                'fof2_coverage': {
                    'eis':       n_fof2_eis,
                    'giro':      n_fof2_giro,
                    'empirical': n_fof2_emp,
                },
                'per_station_count':   len(per_station),
            }
        else:
            cal_status = {'active': False}

        # Comptage méthodes de calibration dans ce scan
        n_cal_station = sum(
            1 for readings in per_freq.values()
            for rd in readings if rd.get('skip_method') == 'calibrated_station'
        )
        n_cal_band = sum(
            1 for readings in per_freq.values()
            for rd in readings if rd.get('skip_method') == 'calibrated_band'
        )
        # Phase 6A : comptage méthodes EMA
        n_ema_station = sum(
            1 for readings in per_freq.values()
            for rd in readings if rd.get('skip_method') == 'ema_station'
        )
        n_ema_band = sum(
            1 for readings in per_freq.values()
            for rd in readings if rd.get('skip_method') == 'ema_band'
        )

        # ── 5E-4 : état ionosphérique dans le snapshot FFT ───────────────────
        sw_snap = _get_space_weather_from_redis()
        ion_snap = {
            'state':      sw_snap.get('ionospheric_state', 'unknown'),
            'kp':         sw_snap.get('kp', None),
            'xray_class': sw_snap.get('xray_class', None),
            'f107':       sw_snap.get('f107', None),
        }

        redis_set('sdr:fft:latest', {
            'timestamp':          start.isoformat() + 'Z',
            'real_count':         real_count,
            'ionospheric_state':  ion_snap,
            'channel_calibration': cal_status,
            'skip_methods': {
                'ema_station':        n_ema_station,
                'ema_band':           n_ema_band,
                'calibrated_station': n_cal_station,
                'calibrated_band':    n_cal_band,
                'estimated':          sum(len(v) for v in per_freq.values()) - n_cal_station - n_cal_band - n_ema_station - n_ema_band,
            },
            # Phase 6A/6B — état EMA + Kp mode
            'phase6': {
                'kp_mode':       cal.get('kp_mode', 'unknown') if cal else 'no_cal',
                'ema_alpha':     cal.get('ema_alpha') if cal else None,
                'ema_n_updates': cal.get('ema_n_updates', 0) if cal else 0,
                'snr_pockets':   cal.get('snr_pockets', []) if cal else [],
            },
            'data': {
                str(freq): (lambda agg: {
                    'n_stations':    len(readings),
                    'signal_count':  agg.get('signal_count'),
                    'avg_power_db':  agg.get('avg_power_db'),
                    'stations':      [rd['name'] for rd in readings],
                })(_aggregate_readings(readings))
                for freq, readings in per_freq.items()
            },
        }, 1800)
    except Exception as e:
        logger.debug('[FFT_TASK] Redis: %s', e)

    if real_count == 0:
        elapsed = round((datetime.utcnow() - start).total_seconds(), 1)
        logger.info('[FFT_TASK] Aucune station joignable (%.1fs)', elapsed)
        return {'success': True, 'scanned': 0, 'anomalies': 0, 'elapsed': elapsed}

    # ── 6. Détection anomalies + triangulation ────────────────────────────────
    # Chaque station contre sa propre référence (T2 de l'audit du 21/12/2026)
    anomalies = _detect_radio_anomalies(per_freq, baseline, freq_meta)

    # ── 6b. Phase 6C — Corrélation spatiale inter-stations ──────────────────
    if anomalies:
        sw_corr = _get_space_weather_from_redis()
        geo_corr, geo_src = _geo_index(sw_corr)
        # En période perturbée (indice >= 3.5) : exiger 2 régions pour confirmer
        # En période calme mesurée : 1 région suffit (pas de scintillation à filtrer)
        # Indice absent : l'exigence stricte (avant : Kp absent lu 0, donc toujours 1 région)
        min_reg = 2 if (geo_corr is None or geo_corr >= 3.5) else 1
        anomalies = _spatial_correlation_filter(anomalies, min_regions=min_reg)
        for a in anomalies:
            a['spatial_rule'] = (f"{geo_src}={geo_corr:.1f}" if geo_corr is not None
                                 else 'indice géomagnétique absent : exigence stricte')
        n_confirmed = sum(1 for a in anomalies if a.get('spatial_confirmed'))
        logger.info('[FFT_TASK] Phase 6C — %d anomalies, %d confirmées spatialement (%s=%s, min_reg=%d)',
                    len(anomalies), n_confirmed, geo_src or 'indice', _fmt(geo_corr), min_reg)

    # ── 7. Accumulation journalière ───────────────────────────────────────────
    anom_freqs = {a['freq_khz'] for a in anomalies}
    for freq_khz, readings in per_freq.items():
        agg      = _aggregate_readings(readings)
        is_anom  = freq_khz in anom_freqs
        anom_obj = next((a for a in anomalies if a['freq_khz'] == freq_khz), None)
        meta     = freq_meta.get(freq_khz, {})
        _upsert_daily(
            today=today, freq_khz=freq_khz,
            freq_name=meta.get('name', f'{freq_khz} kHz'),
            freq_category=meta.get('category', 'utility'),
            signal_count=agg.get('signal_count'),
            is_anomaly=is_anom,
            anomaly_level=anom_obj['level'] if anom_obj else None,
            count_ratio=anom_obj['count_ratio'] if anom_obj else None,
            power_delta=anom_obj['power_delta'] if anom_obj else None,
            station_name=readings[0]['name'] if readings else 'unknown',
            triangulation=anom_obj['triangulation'] if anom_obj else None,
        )

    if not anomalies:
        elapsed = round((datetime.utcnow() - start).total_seconds(), 1)
        logger.info('[FFT_TASK] Aucune anomalie — cycle nominal (%.1fs)', elapsed)
        return {'success': True, 'scanned': real_count, 'anomalies': 0, 'elapsed': elapsed}

    logger.info('[FFT_TASK] %d anomalie(s) détectée(s):', len(anomalies))
    for a in anomalies:
        t = a['triangulation']
        loc_str = (f" → {t['region']} ({t['lat']}°N,{t['lon']}°E ±{t['confidence_km']:.0f}km)"
                   if t else ' → localisation non triangulée')
        logger.info('[FFT_TASK]   [%s] %s — ×%s référence (%s dB), %d stations dont %d avec référence%s',
                    a['level'].upper(), a['name'], _fmt(a['count_ratio'], '.2f'), _fmt(a['power_delta']),
                    a['n_stations'], a.get('n_ref_stations', 0), loc_str)

    # ── 8. Événements Oracle ──────────────────────────────────────────────────
    n_events = _publish_radio_events(anomalies)

    # ── 9. Snapshot Redis+tier2 anomalies + triangulation (TTL 700s) ─────────
    # Permet aux routes de servir les résultats sans calcul live.
    try:
        _anomalies_payload = []
        for a in anomalies:
            t = a.get('triangulation')
            _anomalies_payload.append({
                'freq_khz':    a['freq_khz'],
                'name':        a['name'],
                'category':    a['category'],
                'level':       a['level'],
                'confidence':  a['confidence'],
                'count_ratio': a['count_ratio'],
                'power_delta': a['power_delta'],
                'n_stations':  a['n_stations'],
                'n_ref_stations': a.get('n_ref_stations'),
                'reference':   a.get('reference'),
                'spatial_rule': a.get('spatial_rule'),
                'station':     a['station'],
                'triangulation': {
                    'lat':            t['lat'],
                    'lon':            t['lon'],
                    'region':         t['region'],
                    'confidence_km':  t['confidence_km'],
                    'n_stations':     t['n_stations'],
                    'n_pairs':        t['n_pairs'],
                    'method':         t.get('method', 'spherical_circle_intersection'),
                    'tdoa':           t.get('tdoa', {}),
                } if t else None,
                # Phase 6C — corrélation spatiale
                'spatial_confirmed': a.get('spatial_confirmed'),
                'spatial_n_regions': a.get('spatial_n_regions', 0),
                'spatial_regions':   a.get('spatial_regions', []),
            })
        redis_set('sdr:fft:anomalies', {
            'timestamp': start.isoformat(),
            'scanned':   real_count,
            'anomalies': _anomalies_payload,
        }, 700)
        # S3b-bis : mémoire glissante par zone maritime (14 jours) des anomalies militaires, marines et aviation
        # triangulées — corroboration de la posture navale attestée par la presse (théorie des jeux)
        try:
            from Flask.lib import sea_zones
            memory = sea_zones.update_activity(redis_get('sdr:zones:activity'), _anomalies_payload, start.date())
            memory['computed_at'] = start.isoformat()
            redis_set('sdr:zones:activity', memory, sea_zones.ACTIVITY_TTL)       # = sea_zones.KEY_ACTIVITY
        except Exception as _ze:
            logger.debug('[FFT_TASK] mémoire des zones : %s', _ze)
        logger.info('[FFT_TASK] Redis sdr:fft:anomalies → %d anomalie(s)', len(_anomalies_payload))
    except Exception as _e:
        logger.debug('[FFT_TASK] Redis anomalies: %s', _e)

    elapsed = round((datetime.utcnow() - start).total_seconds(), 1)
    logger.info('[FFT_TASK] Terminé %.1fs — %d fréqs réelles, %d anomalies, %d events',
                elapsed, real_count, len(anomalies), n_events)

    # ── 10. Monitoring stats pour graphe tendance disponibilité ────────────
    try:
        fft_svc._save_monitoring_stats(elapsed)
    except Exception as _ms:
        logger.debug('[FFT_TASK] monitoring stats: %s', _ms)

    return {
        'success':   True,
        'elapsed':   elapsed,
        'scanned':   real_count,
        'anomalies': len(anomalies),
        'events':    n_events,
    }


@celery_app.task(
    name='Flask.tasks.sdr_tasks.fft_daily_summary',
    bind=True,
    time_limit=60,
    soft_time_limit=45,
    queue='celery',
    max_retries=0,
)
def fft_daily_summary(self):
    """Résumé journalier FFT → injection RAG (23h50 UTC)."""
    today = datetime.utcnow().strftime('%Y-%m-%d')
    logger.info('[FFT_DAILY] Génération résumé — %s', today)

    text = _build_daily_summary_text(today)
    if not text:
        logger.warning('[FFT_DAILY] Aucune donnée')
        return {'success': True, 'injected': False}

    injected = _inject_into_rag(today, text)
    logger.info('[FFT_DAILY] %d chars, RAG=%s', len(text), 'OK' if injected else 'FALLBACK')
    return {'success': True, 'date': today, 'chars': len(text), 'injected': injected}


# ──────────────────────────────────────────────────────────────────────────────
# Phase 4 — Calibration ionosphérique passive (channel sounding opportuniste)
# ──────────────────────────────────────────────────────────────────────────────

@celery_app.task(
    name='Flask.tasks.sdr_tasks.channel_calibration_scan',
    bind=True,
    time_limit=180,
    soft_time_limit=160,
    queue='celery',
    max_retries=0,
)
@_task_dedup(lock_ttl=180)
def channel_calibration_scan(self):
    """
    Radar ionosphérique opportuniste — Phase 4 (*/30 min, offset :05).

    Sonde les signaux de temps connus (WWV, WWVH, CHU, RWM, BPM, UVB-76)
    pour mesurer le canal de propagation réel F2 et calibrer _estimate_skip_km().

    Principe : signal_reçu = émission × canal(H)
    → puissance mesurée + position émetteur connue → skip réel (haversine)
    → facteur de correction = skip_réel / skip_estimé
    → stocké Redis sdr:channel:calibration (TTL 90 min)
    → utilisé par _estimate_skip_km_calibrated() dans la triangulation
    """
    start = datetime.utcnow()
    logger.info('[FFT_CAL] Démarrage calibration ionosphérique — %s UTC', start.isoformat())

    _init_channel_tables()

    # ── 1. Stations géolocalisées ─────────────────────────────────────────────
    stations = _get_stations_with_geo()
    geo_stations = [s for s in stations if s.get('lat') is not None]
    logger.info('[FFT_CAL] Stations DB: %d total, %d géolocalisées', len(stations), len(geo_stations))
    if len(geo_stations) < 2:
        logger.info('[FFT_CAL] <2 stations géolocalisées — calibration ignorée')
        return {'success': True, 'calibrated': 0, 'skipped': 'insufficient_geo'}

    # Limiter aux 25 meilleures stations (triées par response_time ASC)
    # 67 stations × concurrent=4 dépasse le soft_time_limit=160s → SIGKILL
    MAX_CAL_STATIONS = 25
    if len(geo_stations) > MAX_CAL_STATIONS:
        geo_stations = geo_stations[:MAX_CAL_STATIONS]
        logger.info('[FFT_CAL] Limité à %d stations (top response_time)', MAX_CAL_STATIONS)

    # ── 2. Signaux de référence ───────────────────────────────────────────────
    ref_signals = _get_reference_signals()
    if not ref_signals:
        logger.warning('[FFT_CAL] Aucun signal de référence en DB')
        return {'success': False, 'error': 'no_ref_signals'}

    try:
        from Flask.sdr.services.real_scanner import scan_parallel_sync
    except ImportError:
        try:
            from sdr.services.real_scanner import scan_parallel_sync
        except ImportError:
            logger.error('[FFT_CAL] real_scanner non disponible')
            return {'success': False, 'error': 'no_scanner'}

    n_calibrated    = 0
    calibration_rows: List[Dict] = []
    # 5D-1 : collecteur MUF — mesures SNR par couple (station, émetteur)
    # Clé = (station_name, ref_name), Val = [(freq_khz, snr_db), ...]
    _muf_measures: Dict[Tuple[str, str], List[Tuple[float, float]]] = {}

    # ── 3. Scan combiné (1 seul appel pour toutes les références) ────────────
    # Construire freq → liste de refs (plusieurs refs peuvent partager une freq)
    freq_to_refs: Dict[float, List[Dict]] = {}
    all_ref_freqs: List[float] = []
    for ref in ref_signals:
        for f in ref['frequencies']:
            if f <= 30000.0:
                freq_to_refs.setdefault(f, []).append(ref)
                if f not in all_ref_freqs:
                    all_ref_freqs.append(f)

    if not all_ref_freqs:
        logger.warning('[FFT_CAL] Aucune fréquence valide dans les signaux de référence')
        return {'success': False, 'error': 'no_ref_freqs'}

    # Un seul appel scan — timeout adapté au nombre de stations
    # max_concurrent=4 : compromis entre vitesse et anti-ban KiwiSDR
    # timeout = 55s de base + 1s par station au-delà de 20
    _n_extra = max(0, len(geo_stations) - 20)
    _timeout = min(55.0 + _n_extra, 120.0)  # plafonné à 120s (< 180s soft)
    logger.info('[FFT_CAL] Scan combiné — %d fréquences sur %d stations (timeout=%.0fs, concurrent=4)',
                len(all_ref_freqs), len(geo_stations), _timeout)
    try:
        raw_results = scan_parallel_sync(
            stations=geo_stations,
            frequencies_khz=all_ref_freqs,
            max_concurrent=4,   # 4 parallèles — compromis vitesse/anti-ban
            timeout_total=_timeout,
        )
    except Exception as e:
        logger.error('[FFT_CAL] scan_parallel_sync: %s', e)
        return {'success': False, 'error': str(e)}

    logger.info('[FFT_CAL] Scan terminé — %d stations répondantes', len(raw_results))

    # Récupérer foF2 par station KiwiSDR depuis space weather Redis (Phase 5E)
    _sw_data = _get_space_weather_from_redis()
    _station_fof2_map = _sw_data.get('fof2_stations', {})

    for station_result in raw_results:
        sname = station_result.get('station', 'unknown')
        freqs = station_result.get('frequencies', {})

        station_meta = next((s for s in geo_stations if s.get('name') == sname), {})
        s_lat = station_meta.get('lat')
        s_lon = station_meta.get('lon')
        if s_lat is None or s_lon is None:
            continue

        zone = _solar_zone(s_lat, s_lon, start)

        # foF2 réelle pour cette station (EIS > GIRO > empirique)
        _fof2_info = _station_fof2_map.get(sname, {})
        _fof2_mhz  = _fof2_info.get('fof2_mhz', 0.0) if _fof2_info else 0.0

        for freq_key, metrics in freqs.items():
            try:
                freq_khz = float(freq_key)
            except (ValueError, TypeError):
                continue

            refs_for_freq = freq_to_refs.get(freq_khz, [])
            if not refs_for_freq:
                continue

            # Si plusieurs refs partagent cette fréquence → choisir la plus proche
            ref = min(refs_for_freq,
                      key=lambda r: _haversine_km(s_lat, s_lon, r['lat'], r['lon']))
            ref_name = ref['name']
            ref_lat  = ref['lat']
            ref_lon  = ref['lon']

            power_db       = metrics.get('max_power_db', -100.0)
            snr_db         = metrics.get('snr_db', 0.0)
            tx_kw          = ref.get('tx_power_kw', 10.0)
            quality        = _signal_quality(power_db, tx_power_kw=tx_kw)
            actual_skip_km = _haversine_km(s_lat, s_lon, ref_lat, ref_lon)
            estimated_km   = _estimate_skip_km(freq_khz, zone, s_lat,
                                               fof2_mhz=_fof2_mhz)

            # 5D-1 : collecter SNR par couple (station, émetteur) pour MUF
            _muf_measures.setdefault((sname, ref_name), []).append(
                (freq_khz, snr_db)
            )

            if estimated_km < 10.0:
                continue  # éviter division par zéro

            # ── 5A-1 : détection multi-hop (par bande) ────────────────────
            # Le max single-hop dépend de la couche de réflexion (E/F2).
            max_1hop = _max_1hop_km(freq_khz)
            n_hops = max(1, math.ceil(actual_skip_km / max_1hop))
            effective_skip_km = actual_skip_km / n_hops  # distance réelle par saut

            correction = round(effective_skip_km / estimated_km, 4)
            ref_label  = f"{ref_name}_{int(freq_khz)}"

            conn = None
            try:
                conn = _get_conn()
                conn.execute("""
                    INSERT OR REPLACE INTO sdr_channel_calibration
                    (station_name, ref_signal, freq_khz, measured_at,
                     measured_power_db, station_lat, station_lon,
                     actual_skip_km, estimated_skip_km, correction_factor,
                     zone, quality, n_hops)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    sname, ref_label, freq_khz, start.isoformat(),
                    power_db, s_lat, s_lon,
                    round(actual_skip_km, 1),
                    round(estimated_km, 1),
                    correction, zone, quality, n_hops,
                ))
                conn.commit()
                n_calibrated += 1
                calibration_rows.append({
                    'station_name':      sname,
                    'freq_khz':          freq_khz,
                    'correction_factor': correction,
                    'quality':           quality,
                    'n_hops':            n_hops,
                })
            except Exception as e:
                logger.debug('[FFT_CAL] DB insert: %s', e)
            finally:
                if conn:
                    conn.close()

    # ── 3bis. Phase 5D-1 : MUF observée par trajet station→émetteur ─────────
    _MUF_SNR_THRESHOLD = 10.0  # dB — signal considéré "reçu" si SNR ≥ 10 dB
    muf_by_path: Dict[str, Dict] = {}  # clé = "station→emetteur"

    for (stn, ref_name_key), measures in _muf_measures.items():
        if len(measures) < 2:
            continue  # besoin d'au moins 2 fréquences pour un seuil significatif
        # Trier par fréquence décroissante
        measures.sort(key=lambda x: x[0], reverse=True)
        muf_khz = None
        highest_heard = None
        for freq_khz, snr in measures:
            if snr >= _MUF_SNR_THRESHOLD:
                highest_heard = freq_khz
                break
        if highest_heard is not None:
            muf_khz = highest_heard
        else:
            # Aucune fréquence au-dessus du seuil — MUF en dessous de la plus basse
            muf_khz = measures[-1][0]  # borne basse = plus basse fréquence testée

        # Stocker la station→ref avec lat/lon pour 5D-2
        station_meta = next((s for s in geo_stations if s.get('name') == stn), {})
        ref_meta = next((r for r in ref_signals if r['name'] == ref_name_key), {})
        path_key = f"{stn}→{ref_name_key}"
        muf_by_path[path_key] = {
            'station': stn,
            'emitter': ref_name_key,
            'muf_khz': round(muf_khz, 1),
            'n_freqs_tested': len(measures),
            'n_above_threshold': sum(1 for _, s in measures if s >= _MUF_SNR_THRESHOLD),
            'snr_profile': {str(int(f)): round(s, 1) for f, s in measures},
            'distance_km': round(_haversine_km(
                station_meta.get('lat', 0), station_meta.get('lon', 0),
                ref_meta.get('lat', 0), ref_meta.get('lon', 0)
            ), 0) if station_meta and ref_meta else None,
        }

    # ── 3ter. Phase 5D-3 : MUF théorique Davies/Martyn vs observée ─────────
    # MUF_théo = foF2 × sec(θ)   avec sec(θ) = √(1 + (d/(2h))²)
    # h = altitude F2 ~300 km, d = distance au sol (1 hop)
    _F2_ALT_KM = 300.0
    sw_data = _get_space_weather_from_redis()
    station_fof2_map = sw_data.get('fof2_stations', {})

    for path_key, pdata in muf_by_path.items():
        stn_name = pdata['station']
        fof2_info = station_fof2_map.get(stn_name)
        d_km = pdata.get('distance_km')

        if fof2_info and d_km and d_km > 0:
            fof2_mhz = fof2_info.get('fof2_mhz', 0)
            if fof2_mhz > 0:
                # sec(θ) pour le trajet (1 hop ou ajusté multi-hop)
                # MUF path: on utilise le mid-HF comme approximation pour
                # le max 1-hop (on ne connaît pas la fréquence ici)
                muf_max_hop = 3500.0
                n_hops = max(1, math.ceil(d_km / muf_max_hop))
                d_per_hop = d_km / n_hops
                sec_theta = math.sqrt(1.0 + (d_per_hop / (2.0 * _F2_ALT_KM)) ** 2)
                muf_theo_mhz = fof2_mhz * sec_theta

                # Ajustement géomagnétique (MUF diminue ~5% par point Hp60/Kp > 3)
                # Phase 5F : Hp60 (résolution 1h) prioritaire sur Kp (3h)
                # Indice absent : pas d'ajustement, et l'absence est publiée (`geo_index` None), jamais un Kp 0
                kp_now = _finite_or_none(sw_data.get('kp'))
                geo_index, _geo_src = _geo_index(sw_data)
                pdata['geo_index'] = geo_index
                if geo_index is not None and geo_index > 3.0:
                    kp_factor = 1.0 - 0.05 * (geo_index - 3.0)
                    muf_theo_mhz *= max(0.5, kp_factor)

                muf_theo_khz = round(muf_theo_mhz * 1000, 1)
                muf_obs_khz = pdata['muf_khz']
                ratio = round(muf_obs_khz / muf_theo_khz, 3) if muf_theo_khz > 0 else None

                pdata['muf_theoretical_khz'] = muf_theo_khz
                pdata['fof2_mhz'] = round(fof2_mhz, 2)
                pdata['fof2_source'] = fof2_info.get('source', 'unknown')
                pdata['sec_theta'] = round(sec_theta, 3)
                pdata['n_hops'] = n_hops
                pdata['kp'] = kp_now
                pdata['muf_ratio'] = ratio  # >1 = propagation meilleure que prévu

    if muf_by_path:
        with_theo = [v for v in muf_by_path.values() if 'muf_theoretical_khz' in v]
        logger.info('[FFT_CAL] MUF 5D — %d trajets (%d avec MUF théorique), '
                     'MUF obs min=%.0f max=%.0f kHz',
                     len(muf_by_path), len(with_theo),
                     min(v['muf_khz'] for v in muf_by_path.values()),
                     max(v['muf_khz'] for v in muf_by_path.values()))
        if with_theo:
            ratios = [v['muf_ratio'] for v in with_theo if v.get('muf_ratio')]
            if ratios:
                logger.info('[FFT_CAL] MUF ratio obs/théo — min=%.2f avg=%.2f max=%.2f',
                            min(ratios), sum(ratios)/len(ratios), max(ratios))

    # ── 4. Agrégation + publication Redis ─────────────────────────────────────
    kp_mode_str = 'normal'  # default si all_rows vide
    ema_state = {}
    # Compléter avec les mesures DB récentes (< 3h) pour robustesse
    # si peu de stations ont répondu à ce scan.
    # Pondération temporelle : mesure récente pèse plus qu'une ancienne.
    # weight = quality × temporal_decay,  decay = exp(-age_minutes / 90)
    #   → mesure 0 min : decay = 1.0
    #   → mesure 30 min : decay ≈ 0.72
    #   → mesure 90 min : decay ≈ 0.37
    #   → mesure 180 min : decay ≈ 0.14
    _DECAY_HALFLIFE_MIN = 90.0  # demi-vie temporelle en minutes

    # Les mesures du scan courant ont decay = 1.0
    # Pénalité multi-hop : poids ÷ n_hops² (mesures multi-hop moins fiables)
    for row in calibration_rows:
        n_h = row.get('n_hops', 1)
        row['weight'] = row.get('quality', 0.0) / (n_h * n_h)

    agg = {'bands': {}, 'per_station': {}}
    all_rows = list(calibration_rows)
    current_stations = {r['station_name'] for r in calibration_rows}
    conn_cal = None
    try:
        from datetime import timedelta
        cutoff = (start - timedelta(hours=3)).isoformat()
        conn_cal = _get_conn()
        c = conn_cal.cursor()
        c.execute("""
            SELECT station_name, freq_khz, correction_factor, quality,
                   measured_at, n_hops
            FROM sdr_channel_calibration
            WHERE measured_at > ? AND quality >= 0.1
        """, (cutoff,))
        for row in c.fetchall():
            # Ne pas dupliquer les mesures du scan courant
            if row[0] not in current_stations:
                # Calcul du poids temporel + pénalité multi-hop
                age_min = 180.0  # fallback max
                try:
                    meas_dt = datetime.fromisoformat(row[4])
                    age_min = max(0.0, (start - meas_dt).total_seconds() / 60.0)
                except Exception:
                    pass
                temporal_decay = math.exp(-age_min / _DECAY_HALFLIFE_MIN)
                n_h = row[5] if row[5] else 1
                w = row[3] * temporal_decay / (n_h * n_h)
                all_rows.append({
                    'station_name': row[0],
                    'freq_khz': row[1],
                    'correction_factor': row[2],
                    'quality': row[3],
                    'weight': round(w, 4),
                })
    except Exception as e:
        logger.debug('[FFT_CAL] DB enrichment: %s', e)
    finally:
        if conn_cal:
            conn_cal.close()

    if all_rows:
        agg = _aggregate_band_corrections(all_rows)
        # ── 5E-3 : état ionosphérique au moment de la calibration ────────────
        # Phase 5F : Hp60 (1h) prioritaire sur Kp (3h) pour la détection
        sw = _get_space_weather_from_redis()
        kp_now  = _finite_or_none(sw.get('kp'))
        hp60_now = _finite_or_none(sw.get('hp60'))
        # Indice géomagnétique mesuré (Hp60, sinon Kp). Sans indice, l'état est inconnu et la calibration ne décide
        # rien : mode Kp inchangé, EMA figée (avant : Kp absent lu 0, donc « calme » et alpha maximal)
        geo_val, _geo_src = _geo_index(sw)
        if geo_val is None:
            ion_cond = 'unknown'
        else:
            ion_cond = 'disturbed' if geo_val >= 5.0 else 'normal'

        # ── Phase 6A : Kp hysteresis — décider si on met à jour l'EMA ────────
        # Phase 6D : Bz depuis DSCOVR pour conditionner RECOVERY → NORMAL
        _bz_gsm = sw.get('bz_gsm')
        _bz_avg = sw.get('bz_avg_30min')
        prev_kp_mode = _get_kp_mode()
        if geo_val is None:
            new_kp_mode = prev_kp_mode
        else:
            new_kp_mode = _update_kp_mode(geo_val, hp60=hp60_now, prev_mode=prev_kp_mode,
                                           bz_gsm=_bz_gsm, bz_avg_30min=_bz_avg)
        kp_mode_str = new_kp_mode.get('mode', 'normal')

        # Persister le mode Kp
        try:
            redis_set(_REDIS_KP_MODE_KEY, new_kp_mode, _REDIS_KP_MODE_TTL)
        except Exception:
            pass

        if kp_mode_str != prev_kp_mode.get('mode', 'normal'):
            logger.info('[FFT_CAL] Kp mode transition: %s → %s (Kp=%s Hp60=%s)',
                        prev_kp_mode.get('mode', 'normal'), kp_mode_str,
                        _fmt(kp_now), _fmt(hp60_now))

        # ── Phase 6A : EMA adaptative ────────────────────────────────────────
        ema_state = _get_ema_state()
        ema_updated = False

        if geo_val is None:
            logger.info('[FFT_CAL] Aucun indice géomagnétique mesuré (Kp, Hp60) — EMA figée, calibration ignorée')
        elif kp_mode_str == 'hold':
            # Mode HOLD : calibration figée — on ne touche PAS à l'EMA
            logger.info('[FFT_CAL] Mode HOLD (indice=%.1f) — EMA figée, calibration ignorée',
                        geo_val)
        elif kp_mode_str == 'recovery':
            # Mode RECOVERY : on recalibre mais avec alpha ultra-bas (0.05)
            # pour ne pas polluer l'EMA avec des données post-tempête instables
            ema_state_recovery = dict(ema_state)
            # Forcer un Kp fictif très élevé pour obtenir alpha minimal
            ema_state = _update_ema(ema_state_recovery, agg['bands'],
                                     agg['per_station'], kp=7.0)  # → alpha=0.10
            ema_updated = True
            logger.info('[FFT_CAL] Mode RECOVERY — EMA mise à jour avec alpha=0.10 (prudent)')
        else:
            # Mode NORMAL : EMA standard avec alpha adaptatif à l'indice mesuré (Hp60, sinon Kp)
            ema_state = _update_ema(ema_state, agg['bands'],
                                     agg['per_station'], kp=geo_val)
            ema_updated = True
            alpha = _ema_alpha_for_kp(geo_val)
            logger.info('[FFT_CAL] Mode NORMAL — EMA mise à jour (alpha=%.2f, %s=%.1f, n=%d)',
                        alpha, _geo_src, geo_val, ema_state.get('n_updates', 0))

        # Persister l'état EMA dans Redis
        if ema_updated and ema_state:
            try:
                redis_set(_REDIS_EMA_KEY, ema_state, _REDIS_EMA_TTL)
            except Exception as e:
                logger.warning('[FFT_CAL] EMA Redis persist: %s', e)

        payload = {
            'timestamp':              start.isoformat() + 'Z',
            'stations_calibrated':    len({r['station_name'] for r in calibration_rows}),
            'bands':                  agg['bands'],
            'per_station':            agg['per_station'],
            'ionospheric_condition':  ion_cond,
            'kp_at_calibration':      kp_now,
            # 5D-1/5D-2 : MUF observée par trajet géographique
            'muf_paths':              muf_by_path if muf_by_path else {},
            # Phase 6A — EMA + Kp hysteresis
            'kp_mode':                kp_mode_str,
            'ema_alpha':              ema_state.get('last_alpha') if ema_state else None,
            'ema_n_updates':          ema_state.get('n_updates') if ema_state else 0,
            'ema_bands':              ema_state.get('bands', {}) if ema_state else {},
            # Phase 6B — poches SNR dynamiques (perturbé seulement)
            'snr_pockets':            _find_snr_pockets(_muf_measures, kp_now),
        }
        try:
            redis_set(_REDIS_CALIB_KEY, payload, _REDIS_CALIB_TTL)
            logger.info(
                '[FFT_CAL] Calibration publiée — %d mesures, %d stations, bandes: %s, mode=%s',
                n_calibrated,
                payload['stations_calibrated'],
                list(agg['bands'].keys()),
                kp_mode_str,
            )
        except Exception as e:
            logger.warning('[FFT_CAL] Redis publish: %s', e)
    else:
        logger.info('[FFT_CAL] Aucune mesure de calibration collectée — références non reçues')

    elapsed = round((datetime.utcnow() - start).total_seconds(), 1)
    return {
        'success':           True,
        'elapsed':           elapsed,
        'n_measures':        n_calibrated,
        'ref_signals':       len(ref_signals),
        'bands_calibrated':  list(agg['bands'].keys()),
        'kp_mode':           kp_mode_str if all_rows else 'no_data',
        'ema_n_updates':     ema_state.get('n_updates', 0) if all_rows and ema_state else 0,
    }


# ──────────────────────────────────────────────────────────────────────────────
# Phase 5E — Space Weather (NOAA SWPC + GIRO ionosondes + empirique F10.7)
# Phase 5F — ESA SWE 3.16.0 upgrades (GFZ Hp60, ROSIE F10.7, NOAA SEP)
# ──────────────────────────────────────────────────────────────────────────────

_REDIS_SW_KEY = 'sdr:space_weather:latest'
_REDIS_SW_TTL = 1200   # 20 min

# ── Phase 5G — Radiation Monitor Satellites (ESA SWE HAPI) ───────────────
# (hapi_dataset_id, name, orbit, lon_deg, alt_km, instrument, coverage)
# Params HAPI : NGRM BT → feio_1..7 (electron) + fpdo_1..N (proton)
#               ICARE   → position puis flux après coords magnétiques
#               GK2A    → e1..eN (energy channels)
_RADIATION_SATELLITES = [
    # ── NGRM GEO (Bow-Tie: integral electron + differential proton) ──
    ('spase://SSA/NumericalData/D3S/d3s_mtgi1_ngrm_science_ep_l1_bt_v1',
     'MTG-I1', 'GEO', 0.0, 35786, 'NGRM', 'Europe-Africa'),
    ('spase://SSA/NumericalData/D3S/d3s_mtgs1_ngrm_science_ep_l1_bt_v1',
     'MTG-S1', 'GEO', 0.0, 35786, 'NGRM', 'Europe-Africa'),
    ('spase://SSA/NumericalData/D3S/d3s_edrsc_ngrm_spid204030252_science_ep_l1_bt_v3',
     'EDRS-C', 'GEO', 142.5, 35786, 'NGRM', 'Asia-Pacific'),
    # ── NGRM LEO (mobile, 66° inclination, 1336 km) ──
    ('spase://SSA/NumericalData/D3S/d3s_sentinel6mf_ngrm_science_ep_l1_bt_v1',
     'S6-MF', 'LEO', None, 1336, 'NGRM', 'Global-66deg'),
    ('spase://SSA/NumericalData/D3S/d3s_sentinel6b_ngrm_science_ep_l1_bt_v1',
     'S6-B', 'LEO', None, 1336, 'NGRM', 'Global-66deg'),
    # ── ICARE-NG² GEO (CNES/ONERA, HotBird Eutelsat) ──
    ('spase://SSA/NumericalData/D3S/d3s_hotbird13f_icareng_flux_ep_l1_bt_v1',
     'HotBird-13F', 'GEO', 13.0, 35786, 'ICARE', 'Europe'),
    ('spase://SSA/NumericalData/D3S/d3s_hotbird13g_icareng_flux_ep_l1_bt_v1',
     'HotBird-13G', 'GEO', 13.0, 35786, 'ICARE', 'Europe'),
    # ── GK2A/KSEM GEO (Korea Meteorological Administration, ~128°E) ──
    ('spase://SSA/NumericalData/GEO-KOMPSAT-2A/kma_gk2a_ksem_pd_p_l1',
     'GK2A-Proton', 'GEO', 128.2, 35786, 'KSEM', 'Asia-Pacific'),
    ('spase://SSA/NumericalData/GEO-KOMPSAT-2A/kma_gk2a_ksem_pd_e_l1',
     'GK2A-Electron', 'GEO', 128.2, 35786, 'KSEM', 'Asia-Pacific'),
]

_REDIS_RAD_KEY = 'sdr:radiation:latest'
_REDIS_RAD_TTL = 2400  # 40 min (cycle = 30 min)

# Réseau GIRO/DIDBase — 13 stations couvrant tous les continents
# (ursi_code, lat, lon, région)
_GIRO_STATIONS = [
    ('AT138',  38.0,   23.5, 'Europe-S'),    # Athènes
    ('DB049',  50.1,    4.6, 'Europe-W'),    # Dourbes BE
    ('EA036',  54.6,   13.4, 'Europe-C'),    # Juliusruh DE
    ('SO148',  67.4,   26.6, 'Europe-N'),    # Sodankylä FI
    ('EA228',  55.5,   37.3, 'Russia-W'),    # Moscou RU
    ('OK426',  40.0, -105.3, 'NAmerica-C'), # Boulder CO US
    ('PQ052',  18.5,  -67.1, 'Carib'),       # Puerto Rico US
    ('JR055', -11.9,  -76.8, 'SAmerica'),   # Jicamarca PE
    ('VT139',  28.6,   77.2, 'Asia-S'),      # New Delhi IN
    ('XX065', -33.9,  151.2, 'Australia'),  # Sydney AU
    ('ZL065', -43.6,  172.7, 'NZ'),          # Christchurch NZ
    ('TA003', -17.6, -149.6, 'Pacific'),    # Tahiti PF
    ('WP937',  19.3,  166.6, 'Pacific-W'),  # Wake Island US
]


def _xray_class(flux: float) -> str:
    """Convertit un flux X-ray (W/m²) en classe solaire (A/B/C/M/X)."""
    if flux >= 1e-4:  return f'X{flux / 1e-4:.1f}'
    if flux >= 1e-5:  return f'M{flux / 1e-5:.1f}'
    if flux >= 1e-6:  return f'C{flux / 1e-6:.1f}'
    if flux >= 1e-7:  return f'B{flux / 1e-7:.1f}'
    return f'A{flux / 1e-8:.1f}'


def _ionospheric_state(kp: float, xray_flux: float, scale_R: int,
                       hp60: float = None, sep_10mev: int = 0,
                       dst: float = None, goes_sep_active: bool = False) -> str:
    """État ionosphérique global : normal / disturbed / blackout.

    Phase 5F : utilise Hp60 (résolution 1h) quand disponible, avec
    fallback sur Kp (3h). Intègre aussi le risque SEP (protons).
    Phase 6F : Dst (tempête géomagnétique) + GOES protons (SEP confirmé).
      Dst < -200 nT → blackout (tempête extrême)
      Dst < -100 nT → disturbed (tempête majeure)
      GOES protons ≥10 pfu → SEP confirmé (pas juste probabilité)
    """
    # Seules les grandeurs mesurées comptent : une valeur absente ne vaut ni « calme » ni « tempête ». Sans aucune
    # mesure, l'état est inconnu (avant : Kp, flux X, R et SEP absents lus 0, donc « normal »).
    kp, xray_flux, dst, hp60 = (_finite_or_none(v) for v in (kp, xray_flux, dst, hp60))
    scale_R, sep_10mev = _int_or_none(scale_R), _int_or_none(sep_10mev)

    def _ge(v, threshold):
        return v is not None and v >= threshold

    # Blackout : R3+ ou X1+ ou SEP très probable (≥60%) ou Dst extrême
    if _ge(scale_R, 3) or _ge(xray_flux, 1e-4) or _ge(sep_10mev, 60):
        return 'blackout'
    if dst is not None and dst < -200:
        return 'blackout'

    # Perturbé : Hp60≥5 ou Kp≥5 ou M-flare ou SEP probable ou Dst majeur ou GOES SEP
    geo = hp60 if hp60 is not None else kp
    dst_disturbed = (dst is not None and dst < -100)
    if _ge(geo, 5.0) or _ge(scale_R, 1) or _ge(xray_flux, 1e-5) or _ge(sep_10mev, 30):
        return 'disturbed'
    if dst_disturbed or goes_sep_active:
        return 'disturbed'

    if all(v is None for v in (geo, xray_flux, scale_R, sep_10mev, dst)):
        return 'unknown'
    return 'normal'


def _finite_or_none(v) -> Optional[float]:
    """Nombre fini, ou None (texte, None, NaN, infini)."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _int_or_none(v) -> Optional[int]:
    """Entier publié (accepte « 0 », 2.0), ou None : une valeur absente n'est jamais 0."""
    f = _finite_or_none(v)
    return int(f) if f is not None else None


def _latest_row(rows, date_key: str, value_key: Optional[str] = None) -> Optional[Dict]:
    """Ligne la plus récente d'un produit NOAA, par sa date, quel que soit l'ordre du fichier ; avec `value_key`,
    seulement parmi les lignes où cette valeur est un nombre."""
    best = None
    for r in rows or []:
        if not isinstance(r, dict) or not r.get(date_key):
            continue
        if value_key is not None and _finite_or_none(r.get(value_key)) is None:
            continue
        if best is None or str(r[date_key]) > str(best[date_key]):
            best = r
    return best


def _kp_from_noaa_rows(rows) -> Dict:
    """Kp du produit NOAA `planetary_k_index_1m.json` : dernière valeur et maximum sur les 3 h qui la précèdent.

    La valeur numérique est `estimated_kp` (à défaut `kp_index`) ; le champ `kp` est un texte (« 1M ») qui ne se
    convertit pas. Rend {} quand aucune ligne ne porte de Kp : le Kp est alors absent, jamais 0."""
    pts = []
    for r in rows or []:
        if not isinstance(r, dict) or not r.get('time_tag'):
            continue
        v = _finite_or_none(r.get('estimated_kp'))
        if v is None:
            v = _finite_or_none(r.get('kp_index'))
        if v is None:
            continue
        try:
            t = datetime.fromisoformat(str(r['time_tag']).replace('Z', ''))
        except ValueError:
            continue
        pts.append((t, v))
    if not pts:
        return {}
    pts.sort()
    t_last, kp_last = pts[-1]
    window = [v for t, v in pts if (t_last - t).total_seconds() <= 3 * 3600]
    return {'kp': round(kp_last, 2), 'kp_max_3h': round(max(window), 2), 'kp_time': t_last.isoformat()}


def _geo_index(sw: Dict) -> Tuple[Optional[float], Optional[str]]:
    """Indice géomagnétique mesuré : Hp60 (GFZ, 1 h) d'abord, puis Kp (NOAA) ; (None, None) quand aucun n'est publié.
    Un indice absent n'est jamais lu comme un temps calme."""
    sw = sw or {}
    hp60 = _finite_or_none(sw.get('hp60'))
    if hp60 is not None:
        return hp60, 'hp60'
    kp = _finite_or_none(sw.get('kp'))
    if kp is not None:
        return kp, 'kp'
    return None, None


def _fmt(v, spec: str = '.1f') -> str:
    """Valeur pour un journal : « ? » quand elle est absente."""
    return '?' if v is None else format(v, spec)


def _fetch_noaa_swpc() -> Dict:
    """
    Kp (1 min), F10.7, X-ray flux, échelles G/S/R depuis NOAA SWPC (JSON REST public).
    Retourne {} partiel si certains endpoints échouent.
    """
    import urllib.request
    result: Dict = {}

    # Kp index — dernière mesure + max sur 3 h. Le champ `kp` du produit NOAA est un texte (« 1M », « 0P ») : sa
    # conversion échouait et le Kp publié valait toujours 0 (audit du 21/12/2026, T2). La valeur numérique est
    # `estimated_kp` (à défaut `kp_index`, entier). Lignes triées par date, fenêtre de 3 h comptée sur les dates.
    try:
        url = 'https://services.swpc.noaa.gov/json/planetary_k_index_1m.json'
        with urllib.request.urlopen(url, timeout=8) as resp:
            data = json.loads(resp.read())
        result.update(_kp_from_noaa_rows(data))
    except Exception as e:
        logger.debug('[SW] Kp: %s', e)

    # F10.7 cm flux. Le fichier est trié du plus récent au plus ancien : on prend la ligne la plus récente par date
    # (avant : `data[-1]`, la plus ancienne, 41 jours d'âge au 21/12/2026), avec sa date. Pas de valeur par défaut.
    try:
        url = 'https://services.swpc.noaa.gov/json/f107_cm_flux.json'
        with urllib.request.urlopen(url, timeout=8) as resp:
            data = json.loads(resp.read())
        row = _latest_row(data, 'time_tag', 'flux')
        if row is not None:
            result['f107'] = float(row['flux'])
            result['f107_time'] = row.get('time_tag')
    except Exception as e:
        logger.debug('[SW] F10.7: %s', e)

    # X-ray flux GOES (max sur les 15 dernières minutes de la bande 0,1-0,8 nm, celle qui définit la classe)
    try:
        url = 'https://services.swpc.noaa.gov/json/goes/primary/xrays-1-day.json'
        with urllib.request.urlopen(url, timeout=8) as resp:
            data = json.loads(resp.read())
        band = [d for d in data if d.get('energy', '0.1-0.8nm') == '0.1-0.8nm'
                and _finite_or_none(d.get('flux')) is not None]
        band.sort(key=lambda d: str(d.get('time_tag') or ''))
        recent = [float(d['flux']) for d in band[-15:]]
        if recent:
            xflux = max(recent)
            result['xray_flux']  = xflux
            result['xray_class'] = _xray_class(xflux)
            result['xray_time']  = band[-1].get('time_tag')
    except Exception as e:
        logger.debug('[SW] Xray: %s', e)

    # Échelles NOAA (G=géomagnétique, S=proton, R=radio) : une échelle non publiée reste absente (jamais 0)
    try:
        url = 'https://services.swpc.noaa.gov/products/noaa-scales.json'
        with urllib.request.urlopen(url, timeout=8) as resp:
            data = json.loads(resp.read())
        today = data.get('0', {})
        for key in ('G', 'S', 'R'):
            v = _int_or_none((today.get(key) or {}).get('Scale'))
            if v is not None:
                result['scale_' + key] = v
    except Exception as e:
        logger.debug('[SW] Scales: %s', e)

    # Phase 5F — Probabilités SEP (protons >10 MeV) J+1/J+2/J+3. Fichier trié du plus récent au plus ancien : on prend
    # la prévision la plus récente par date (avant : `data[-1]`, la plus ancienne, 29 jours d'âge au 21/12/2026).
    try:
        url = 'https://services.swpc.noaa.gov/json/solar_probabilities.json'
        with urllib.request.urlopen(url, timeout=8) as resp:
            data = json.loads(resp.read())
        latest = _latest_row(data, 'date')
        if latest is not None:
            result['sep_date'] = latest.get('date')
            for out, key in (('sep_10mev_1day', '10mev_protons_1_day'), ('sep_10mev_2day', '10mev_protons_2_day'),
                             ('sep_10mev_3day', '10mev_protons_3_day'), ('m_class_1day', 'm_class_1_day'),
                             ('x_class_1day', 'x_class_1_day')):
                v = _int_or_none(latest.get(key))
                if v is not None:
                    result[out] = v
            if latest.get('polar_cap_absorption'):
                result['polar_cap_absorption'] = latest['polar_cap_absorption']
            logger.debug('[SW] SEP probs (%s): 10MeV=%s/%s/%s%% M=%s%% X=%s%%', result['sep_date'],
                         result.get('sep_10mev_1day'), result.get('sep_10mev_2day'),
                         result.get('sep_10mev_3day'), result.get('m_class_1day'),
                         result.get('x_class_1day'))
    except Exception as e:
        logger.debug('[SW] SEP probabilities: %s', e)

    # ── Phase 6F — Dst (Disturbance Storm Time) ─────────────────────────────
    # Dst < -50 nT = perturbé, < -100 nT = tempête majeure, < -200 nT = extrême
    # Plus réactif que Kp pour les tempêtes subites (SSC visible immédiatement)
    try:
        url = 'https://services.swpc.noaa.gov/json/geospace/geospace_dst_1_hour.json'
        with urllib.request.urlopen(url, timeout=8) as resp:
            data = json.loads(resp.read())
        # Dernières 30 entrées (1 min resolution, ~30 min)
        valid = [d for d in data[-30:] if d.get('dst') is not None]
        if valid:
            dst_vals = [float(d['dst']) for d in valid]
            result['dst'] = round(dst_vals[-1], 1)
            result['dst_min_1h'] = round(min(float(d['dst']) for d in data[-60:]
                                             if d.get('dst') is not None), 1)
            logger.debug('[SW] Dst=%.1f nT (min 1h=%.1f)', result['dst'], result['dst_min_1h'])
    except Exception as e:
        logger.debug('[SW] Dst: %s', e)

    # ── Phase 6F — Boulder K index (K régional Amérique du Nord) ─────────────
    # Backup/complément du Kp planétaire, sensible aux perturbations locales
    try:
        url = 'https://services.swpc.noaa.gov/json/boulder_k_index_1m.json'
        with urllib.request.urlopen(url, timeout=8) as resp:
            data = json.loads(resp.read())
        k_vals = [float(d['k_index']) for d in data[-20:] if d.get('k_index') is not None]
        if k_vals:
            result['k_boulder'] = round(k_vals[-1], 1)
            result['k_boulder_max_3h'] = round(max(k_vals), 1)
            logger.debug('[SW] Boulder K=%.1f (max 3h=%.1f)',
                         result['k_boulder'], result['k_boulder_max_3h'])
    except Exception as e:
        logger.debug('[SW] Boulder K: %s', e)

    # ── Phase 6F — GOES flux protons intégraux > 10 MeV (confirmation SEP) ──
    # Mesure directe vs probabilités — seuil NOAA S1 = 10 pfu
    try:
        url = 'https://services.swpc.noaa.gov/json/goes/primary/integral-protons-1-day.json'
        with urllib.request.urlopen(url, timeout=8) as resp:
            data = json.loads(resp.read())
        # Chercher le canal >=10 MeV (exact match, exclut >=100 MeV)
        p10_vals = []
        for d in data[-60:]:
            energy = d.get('energy', '')
            flux = d.get('flux')
            if flux is not None and energy == '>=10 MeV':
                p10_vals.append(float(flux))
        if p10_vals:
            result['goes_proton_10mev'] = round(max(p10_vals), 2)
            # S1 threshold = 10 pfu
            result['goes_sep_active'] = max(p10_vals) >= 10.0
            logger.debug('[SW] GOES protons >10MeV = %.2f pfu (S1=%s)',
                         result['goes_proton_10mev'],
                         'OUI' if result['goes_sep_active'] else 'non')
    except Exception as e:
        logger.debug('[SW] GOES protons: %s', e)

    return result


# ── Phase 6D — DSCOVR RTSW vent solaire temps réel (Bz, vitesse, densité) ────

def _fetch_dscovr_rtsw() -> Dict:
    """
    Phase 6D — Vent solaire temps réel depuis DSCOVR/ACE/IMAP (NOAA SWPC RTSW).

    Endpoints JSON publics, 1-min resolution, sans auth :
      - rtsw_mag_1m.json  → Bz GSM (composante nord-sud du champ magnétique)
      - rtsw_wind_1m.json → vitesse protons, densité, température

    Bz < 0 (sud) = couplage magnétosphère = perturbation.
    Bz > 0 (nord) = calme = condition de recovery.

    Retourne {bz_gsm, bt, solar_wind_speed, solar_wind_density, solar_wind_temp,
              bz_avg_30min, bz_min_1h, source}.
    """
    import urllib.request

    result: Dict = {}

    # ── Magnétique (Bz, Bt) ──────────────────────────────────────────────
    try:
        url = 'https://services.swpc.noaa.gov/json/rtsw/rtsw_mag_1m.json'
        with urllib.request.urlopen(url, timeout=10) as resp:
            data = json.loads(resp.read())

        # Filtrer : seulement les entrées actives avec données valides
        valid = [d for d in data[-60:] if d.get('bz_gsm') is not None]
        if valid:
            latest = valid[-1]
            result['bz_gsm'] = round(float(latest['bz_gsm']), 2)
            result['bt']     = round(float(latest.get('bt', 0)), 2)
            result['mag_source'] = latest.get('source', 'unknown')

            # Bz moyen 30 min (stabilité du couplage)
            bz_30 = [float(d['bz_gsm']) for d in valid[-30:] if d.get('bz_gsm') is not None]
            if bz_30:
                result['bz_avg_30min'] = round(sum(bz_30) / len(bz_30), 2)
                result['bz_min_1h']    = round(min(float(d['bz_gsm']) for d in valid[-60:]
                                                   if d.get('bz_gsm') is not None), 2)
            logger.debug('[SW] DSCOVR mag — Bz=%.1f Bt=%.1f avg30=%.1f src=%s',
                         result['bz_gsm'], result['bt'],
                         result.get('bz_avg_30min', 0), result['mag_source'])
    except Exception as e:
        logger.debug('[SW] DSCOVR mag: %s', e)

    # ── Plasma (vitesse, densité, température) ───────────────────────────
    try:
        url = 'https://services.swpc.noaa.gov/json/rtsw/rtsw_wind_1m.json'
        with urllib.request.urlopen(url, timeout=10) as resp:
            data = json.loads(resp.read())

        valid = [d for d in data[-30:] if d.get('proton_speed') is not None]
        if valid:
            latest = valid[-1]
            result['solar_wind_speed']   = round(float(latest['proton_speed']), 1)
            result['solar_wind_density'] = round(float(latest.get('proton_density', 0)), 2)
            result['solar_wind_temp']    = round(float(latest.get('proton_temperature', 0)), 0)
            result['plasma_source']      = latest.get('source', 'unknown')

            # Vitesse moyenne 30 min
            speeds = [float(d['proton_speed']) for d in valid if d.get('proton_speed')]
            if speeds:
                result['wind_speed_avg_30min'] = round(sum(speeds) / len(speeds), 1)
            logger.debug('[SW] DSCOVR plasma — v=%.0f km/s n=%.1f/cc T=%.0fK src=%s',
                         result['solar_wind_speed'], result['solar_wind_density'],
                         result['solar_wind_temp'], result['plasma_source'])
    except Exception as e:
        logger.debug('[SW] DSCOVR plasma: %s', e)

    return result


# ── Phase 6E — SIDC EISN (sunspot number quotidien, SSN) ─────────────────────

def _fetch_sidc_ssn() -> Dict:
    """
    Phase 6E — Sunspot Number quotidien depuis SIDC/SILSO (Bruxelles).

    Source : https://www.sidc.be/SILSO/DATA/EISN/EISN_current.csv
    Format CSV : année, mois, jour, date_décimale, SSN_estimé, écart_type, n_stations, ...

    Le SSN améliore la formule foF2 empirique : SSN corrèle mieux avec
    l'ionisation F2 que le F10.7 seul (surtout en descente de cycle solaire).

    Retourne {ssn, ssn_std, ssn_n_stations, ssn_date}.
    """
    import urllib.request

    try:
        url = 'https://www.sidc.be/SILSO/DATA/EISN/EISN_current.csv'
        with urllib.request.urlopen(url, timeout=10) as resp:
            raw = resp.read().decode('utf-8', errors='replace')

        lines = [l.strip() for l in raw.strip().split('\n') if l.strip()]
        if not lines:
            return {}

        # Prendre la dernière ligne (jour le plus récent)
        last = lines[-1]
        parts = [p.strip() for p in last.split(',')]
        if len(parts) < 6:
            return {}

        year  = int(parts[0])
        month = int(parts[1])
        day   = int(parts[2])
        ssn   = float(parts[4])
        std   = float(parts[5])
        n_sta = int(parts[6]) if len(parts) > 6 else 0

        if ssn < 0:
            return {}  # -1 = donnée manquante

        result = {
            'ssn':            round(ssn, 1),
            'ssn_std':        round(std, 1),
            'ssn_n_stations': n_sta,
            'ssn_date':       f'{year:04d}-{month:02d}-{day:02d}',
        }
        logger.debug('[SW] SIDC SSN=%d (std=%.1f, %d stations, %s)',
                     ssn, std, n_sta, result['ssn_date'])
        return result
    except Exception as e:
        logger.debug('[SW] SIDC SSN: %s', e)
        return {}


def _fetch_gfz_hp60() -> Dict:
    """
    Phase 5F — Indices Hp60/ap60 depuis GFZ Potsdam (30 derniers jours).
    Résolution 60 min vs 3h pour Kp → meilleure granularité perturbations.
    Source : https://kp.gfz.de (fichier ASCII public, sans auth).
    """
    import urllib.request

    url = 'https://kp.gfz.de/fileadmin/files_for_gfz_cms/Hp60_ap60_nowcast.txt'
    try:
        with urllib.request.urlopen(url, timeout=12) as resp:
            raw = resp.read().decode('utf-8', errors='replace')

        lines = [l for l in raw.strip().split('\n') if l and not l.startswith('#')]
        if not lines:
            return {}

        # Parser les dernières 24h (24 lignes)
        recent_hp = []
        latest_hp = None
        latest_ap = None

        for line in lines[-24:]:
            parts = line.split()
            if len(parts) < 8:
                continue
            try:
                # Format GFZ 10 colonnes: YYYY MM DD HH.H HH.HH JD1 JD2 Hp60 ap60 Flag
                hp_col = 7 if len(parts) >= 10 else 6
                ap_col = hp_col + 1
                hp_val = float(parts[hp_col])  # colonne Hp60
                ap_val = int(parts[ap_col])    # colonne ap60
                if hp_val < 0:
                    continue  # -1.000 = missing
                hour = float(parts[3])
                recent_hp.append({
                    'date': f'{parts[0]}-{parts[1]}-{parts[2]}',
                    'hour': hour,
                    'hp60': round(hp_val, 2),
                    'ap60': ap_val,
                })
                latest_hp = round(hp_val, 2)
                latest_ap = ap_val
            except (ValueError, IndexError):
                continue

        if latest_hp is None:
            return {}

        # Hp60 max sur les dernières 3h (équivalent Kp_max_3h mais résolution 1h)
        hp_vals = [r['hp60'] for r in recent_hp[-3:]]
        hp_max_3h = round(max(hp_vals), 2) if hp_vals else latest_hp

        return {
            'hp60':       latest_hp,
            'ap60':       latest_ap,
            'hp60_max_3h': hp_max_3h,
            'hp60_history_24h': recent_hp,
            'n_points':   len(recent_hp),
        }

    except Exception as e:
        logger.debug('[SW] GFZ Hp60: %s', e)
        return {}


def _fetch_sep_scoreboard() -> Dict:
    """
    Phase 5F — SEPForecast (BIRA-IASB) via ISWA data tree.
    Prévisions particules solaires énergétiques >10 MeV et >60 MeV.
    """
    import urllib.request

    base = 'https://iswa.ccmc.gsfc.nasa.gov/iswa_data_tree/model/heliosphere/sep_scoreboard/SEPForecast/'
    try:
        with urllib.request.urlopen(base, timeout=10) as resp:
            html = resp.read().decode('utf-8', errors='replace')

        # Trouver le fichier le plus récent (listing Apache)
        import re
        files = re.findall(r'href="([^"]+\.(?:json|txt|csv))"', html, re.IGNORECASE)
        if not files:
            logger.debug('[SW] SEPForecast: aucun fichier trouvé dans ISWA')
            return {}

        # Trier par nom (chronologique si format date)
        files.sort()
        latest_file = files[-1]

        with urllib.request.urlopen(base + latest_file, timeout=10) as resp:
            content = resp.read().decode('utf-8', errors='replace')

        # Tenter parsing JSON
        try:
            data = json.loads(content)
            return {
                'source': 'iswa_sepforecast',
                'file': latest_file,
                'data': data,
            }
        except json.JSONDecodeError:
            # Fichier texte — extraire les infos clés
            return {
                'source': 'iswa_sepforecast',
                'file': latest_file,
                'raw_preview': content[:500],
            }

    except Exception as e:
        logger.debug('[SW] SEPForecast ISWA: %s', e)
        return {}


def _dispatch_sep_oracle_event(sep_probs: Dict, sw: Dict):
    """
    Crée un événement Oracle si la probabilité SEP >10 MeV dépasse 30%.
    Les SEP causent des perturbations ionosphériques majeures (PCA),
    affectent les communications HF polaires et les satellites.
    """
    # Probabilité absente : absente (n.d. dans le libellé), jamais 0 (audit en ligne, 21/12/2026)
    def _num(v):
        return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None
    prob_1d = _num(sep_probs.get('sep_10mev_1day'))
    prob_2d = _num(sep_probs.get('sep_10mev_2day'))
    known = [p for p in (prob_1d, prob_2d) if p is not None]
    if not known or max(known) < 30:
        return
    max_prob = max(known)

    try:
        from Flask.oracle.oracle_db import init_db, upsert_event, add_event_signal
    except ImportError:
        from oracle.oracle_db import init_db, upsert_event, add_event_signal

    init_db()

    if max_prob >= 60:
        confidence = 0.7
    else:
        confidence = 0.5

    pca = sep_probs.get('polar_cap_absorption') or 'n.d.'
    m_class = _num(sep_probs.get('m_class_1day'))
    x_class = _num(sep_probs.get('x_class_1day'))

    def _pct(v):
        return 'n.d.' if v is None else f"{v:g}%"

    label = (
        f"Alerte SEP — protons >10 MeV: {_pct(prob_1d)} (J+1), {_pct(prob_2d)} (J+2) "
        f"PCA={pca} M-flare={_pct(m_class)} X-flare={_pct(x_class)}"
    )

    signals_meta = [
        f"sep_10mev_1d:{prob_1d}",
        f"sep_10mev_2d:{prob_2d}",
        f"pca:{pca}",
        f"m_class_prob:{m_class}",
        f"x_class_prob:{x_class}",
    ]

    try:
        event_id, created = upsert_event(
            event_type='sep_proton_alert',
            location='Global',
            label=label[:200],
            confidence=confidence,
            signals=signals_meta,
            importance_level='structurel',
            domain='securite',
            refresh_label=True,      # le libellé porte la dernière lecture du capteur
            latest_confidence=True,  # la valeur aussi (décision de l'auteur du 21/12/2026, comme S1)
        )
        add_event_signal(event_id, source_type='noaa_sep_forecast',
                         reference_id=f"sep10mev={prob_1d}%,pca={pca}")
        logger.info('[SW] SEP EVENT Oracle %s: %s (conf=%.2f)',
                    'CRÉÉ' if created else 'MAJ', label[:80], confidence)
    except Exception as e:
        logger.debug('[SW] SEP Oracle event: %s', e)


def _get_esa_swe_token() -> str:
    """
    OAuth2 client_credentials → Bearer token ESA SWE (TTL 300s).
    Réutilisé par ROSIE (Phase 5F) et Radiation Monitors (Phase 5G).
    Env : ESA_SWE_CLIENT_ID + ESA_SWE_CLIENT_SECRET.
    """
    import urllib.request
    import urllib.parse

    client_id = os.environ.get('ESA_SWE_CLIENT_ID', '')
    client_secret = os.environ.get('ESA_SWE_CLIENT_SECRET', '')
    if not client_id or not client_secret:
        logger.debug('[ESA] ESA_SWE_CLIENT_ID/SECRET absents — skip')
        return ''

    token_url = 'https://sso.s2p.esa.int/realms/swe/protocol/openid-connect/token'
    token_data = urllib.parse.urlencode({
        'client_id': client_id,
        'client_secret': client_secret,
        'grant_type': 'client_credentials',
        'scope': 'swe_hapiserver',
    }).encode('utf-8')

    try:
        req = urllib.request.Request(token_url, data=token_data, method='POST')
        req.add_header('Content-Type', 'application/x-www-form-urlencoded')
        with urllib.request.urlopen(req, timeout=10) as resp:
            token_json = json.loads(resp.read())
        access_token = token_json.get('access_token', '')
        if not access_token:
            logger.warning('[ESA] Token vide dans la réponse SSO')
        return access_token
    except Exception as e:
        logger.debug('[ESA] OAuth token error: %s', e)
        return ''


def _fetch_rosie_f107() -> Dict:
    """
    Phase 5F — ROSIE F10.7/F30 via ROSIE HAPI (Bialków, Pologne).
    Endpoint : rosie-hapi.itti.com.pl (serveur dédié, PAS swe.ssa.esa.int/hapi).
    NOTE : le token SWE HAPI peut ne pas être accepté par le serveur ROSIE
    (domaine d'auth distinct). En cas d'échec, le fallback NOAA F10.7 s'applique.
    """
    import urllib.request

    access_token = _get_esa_swe_token()
    if not access_token:
        return {}

    # ── 2. Requête F10.7 horaire (dernières 6h) ───────────────────────────
    from datetime import timedelta
    now = datetime.utcnow()
    time_min = (now - timedelta(hours=6)).strftime('%Y-%m-%dT%H:%M:%SZ')
    time_max = now.strftime('%Y-%m-%dT%H:%M:%SZ')

    result = {}

    # F10.7 horaire
    try:
        hapi_url = (
            f'https://rosie-hapi.itti.com.pl/hapi/data'
            f'?dataset=avg_f10_7_1h_flux'
            f'&start={time_min}&stop={time_max}&format=json'
        )
        req = urllib.request.Request(hapi_url)
        req.add_header('Authorization', f'Bearer {access_token}')
        with urllib.request.urlopen(req, timeout=15) as resp:
            hapi_data = json.loads(resp.read())

        data_rows = hapi_data.get('data', [])
        if data_rows:
            # Chaque row = [timestamp, value_sfu]
            values = []
            for row in data_rows:
                if len(row) >= 2 and row[1] is not None:
                    try:
                        v = float(row[1])
                        if 30 < v < 500:  # sanity check SFU
                            values.append(v)
                    except (ValueError, TypeError):
                        pass

            if values:
                result['rosie_f107'] = round(values[-1], 1)
                result['rosie_f107_avg_6h'] = round(sum(values) / len(values), 1)
                result['rosie_f107_max_6h'] = round(max(values), 1)
                result['rosie_f107_n_points'] = len(values)
                logger.info('[SW] ROSIE F10.7: %.1f SFU (avg6h=%.1f, %d pts)',
                            result['rosie_f107'], result['rosie_f107_avg_6h'],
                            len(values))
    except Exception as e:
        logger.debug('[SW] ROSIE F10.7: %s', e)

    # F30 horaire (même token)
    try:
        hapi_url = (
            f'https://rosie-hapi.itti.com.pl/hapi/data'
            f'?dataset=avg_f30_1h_flux'
            f'&start={time_min}&stop={time_max}&format=json'
        )
        req = urllib.request.Request(hapi_url)
        req.add_header('Authorization', f'Bearer {access_token}')
        with urllib.request.urlopen(req, timeout=15) as resp:
            hapi_data = json.loads(resp.read())

        data_rows = hapi_data.get('data', [])
        if data_rows:
            values = []
            for row in data_rows:
                if len(row) >= 2 and row[1] is not None:
                    try:
                        v = float(row[1])
                        if 10 < v < 300:
                            values.append(v)
                    except (ValueError, TypeError):
                        pass

            if values:
                result['rosie_f30'] = round(values[-1], 1)
                result['rosie_f30_avg_6h'] = round(sum(values) / len(values), 1)
                logger.info('[SW] ROSIE F30: %.1f SFU (avg6h=%.1f)',
                            result['rosie_f30'], result['rosie_f30_avg_6h'])
    except Exception as e:
        logger.debug('[SW] ROSIE F30: %s', e)

    result['rosie_source'] = 'esa_swe_hapi'
    result['rosie_observatory'] = 'Bialków, Poland (51.47°N, 16.66°E)'
    return result


def _fetch_giro_fof2(geo_stations: List[Dict]) -> Dict[str, Dict]:
    """
    Interroge GIRO/DIDBase (UML) pour les ionosondes les plus proches
    de nos stations KiwiSDR.

    Retourne {ursi_code: {fof2_mhz, lat, lon, region, source, n_vals}}.
    Seules les ionosondes effectivement nécessaires sont interrogées.
    """
    import urllib.request
    from datetime import timedelta

    now_utc = datetime.utcnow()
    from_str = (now_utc - timedelta(hours=2)).strftime('%Y-%m-%d+%H:%M:%S')
    to_str   = now_utc.strftime('%Y-%m-%d+%H:%M:%S')

    # Déterminer les codes GIRO uniques à interroger
    needed: Dict[str, tuple] = {}
    for st in geo_stations:
        s_lat, s_lon = st.get('lat'), st.get('lon')
        if s_lat is None:
            continue
        best_code, best_dist = None, 99999.0
        for ursi, g_lat, g_lon, region in _GIRO_STATIONS:
            d = _haversine_km(s_lat, s_lon, g_lat, g_lon)
            if d < best_dist:
                best_dist, best_code = d, ursi
        if best_code and best_code not in needed:
            needed[best_code] = next(g for g in _GIRO_STATIONS if g[0] == best_code)

    result: Dict[str, Dict] = {}
    for ursi, giro_info in needed.items():
        try:
            url = (f'https://lgdc.uml.edu/common/DIDBGetValues'
                   f'?ursiCode={ursi}&charName=foF2'
                   f'&fromDate={from_str}&toDate={to_str}')
            with urllib.request.urlopen(url, timeout=10) as resp:
                text = resp.read().decode('utf-8', errors='replace')

            # Format ASCII : chaque ligne contient date heure valeur
            fof2_vals = []
            for line in text.splitlines():
                parts = line.strip().split()
                if len(parts) >= 3:
                    try:
                        val = float(parts[-1])
                        if 1.0 <= val <= 20.0:   # sanity foF2
                            fof2_vals.append(val)
                    except ValueError:
                        pass

            if fof2_vals:
                fof2 = round(fof2_vals[-1], 2)
                result[ursi] = {
                    'fof2_mhz': fof2,
                    'lat':      giro_info[1],
                    'lon':      giro_info[2],
                    'region':   giro_info[3],
                    'source':   'giro',
                    'n_vals':   len(fof2_vals),
                }
                logger.debug('[SW] GIRO %s (%s) foF2=%.2f MHz (%d pts)',
                             ursi, giro_info[3], fof2, len(fof2_vals))
        except Exception as e:
            logger.debug('[SW] GIRO %s: %s', ursi, e)

    return result


def _fof2_empirical(f107: float, lat_deg: float, lon_deg: float,
                    utc_dt: datetime, ssn: float = None) -> float:
    """
    Estimation foF2 depuis F10.7 + SSN (formule empirique CCIR améliorée).
    Précision ±1.5 MHz en conditions calmes, ±1.0 MHz avec SSN.
    Utilisé comme fallback quand aucune ionosonde GIRO n'est proche.

    Phase 6E : si SSN (SIDC) est disponible, on utilise un modèle bi-variable
    qui corrèle mieux avec l'ionisation F2 en descente de cycle solaire :
      foF2 ≈ f(F10.7, SSN, lat, heure_solaire)
    Le SSN capture la topologie magnétique (nombre de régions actives)
    tandis que F10.7 capture le flux EUV total.
    """
    f107 = max(70.0, min(300.0, f107))

    if ssn is not None and ssn >= 0:
        # ── Modèle bi-variable F10.7 + SSN (Phase 6E) ────────────────────
        # Régression empirique calibrée sur données CCIR :
        # foF2_base ≈ 1.2 + 0.013 × F10.7 + 0.012 × SSN
        # Plus robuste en descente de cycle (F10.7 baisse avant SSN)
        ssn = max(0.0, min(300.0, ssn))
        base = 1.2 + 0.013 * f107 + 0.012 * ssn
    else:
        # ── Modèle F10.7 seul (comportement pré-Phase 6E) ────────────────
        base = 2.0 + 0.018 * f107

    # Facteur latitude (pic équatorial — anomalie d'Appleton)
    lat_factor = 2.5 * math.exp(-abs(lat_deg) / 30.0)

    # Facteur diurne (heure solaire locale, pic ~13h)
    solar_hour = (utc_dt.hour + utc_dt.minute / 60.0 + lon_deg / 15.0) % 24
    diurnal = 1.5 * math.cos(math.pi * (solar_hour - 13.0) / 12.0)
    diurnal = max(-1.0, diurnal)

    return round(max(1.0, min(15.0, base + lat_factor + diurnal)), 2)


# Coordonnées des stations DIAS (réseau EIS/TechTIDE)
_DIAS_STATION_COORDS: Dict[str, Tuple[float, float]] = {
    'Athens':    (37.97,  23.72),
    'Juliusruh': (54.63,  13.37),
    'Chilton':   (51.60,  -1.30),
    'Dourbes':   (50.10,   4.60),
    'Ebre':      (40.82,   0.49),
    'Ebro':      (40.82,   0.49),
    'Rome':      (41.87,  12.50),
    'Sopron':    (47.63,  16.72),
    'TromsoD':   (69.66,  18.94),
    'Tromso':    (69.66,  18.94),
    'Pruhonice': (49.98,  14.57),
    'Roquetes':  (40.82,   0.49),
    'Jesenice':  (46.45,  14.07),
    'Lannion':   (48.75,  -3.47),
    'Moskovsk':  (55.73,  37.63),
}


def _fetch_techtide_eis() -> Dict[str, Dict]:
    """
    Phase 5E-2 — Récupère les foF2 mesurées par le réseau DIAS (EIS/TechTIDE).

    Endpoint NOA Athènes : techtide-srv-pub.space.noa.gr:8443/api/
    Accessible sans auth (auth:false dans swagger).
    Couverture : Europe -10W→40E, 34N→80N, horaire, CC BY.

    Retourne {station_name: {fof2_mhz, lat, lon, source, timestamp}}.
    Vide si aucune donnée disponible (fallback silencieux vers GIRO/empirique).
    """
    import ssl
    import urllib.request
    from datetime import timedelta, timezone

    TECHTIDE = 'https://techtide-srv-pub.space.noa.gr:8443/api'
    now_utc = datetime.now(timezone.utc)
    # Fenêtre : 3h en arrière pour capturer la dernière carte horaire
    date_from = (now_utc - timedelta(hours=3)).strftime('%Y-%m-%dT%H:00:00')
    date_to   = now_utc.strftime('%Y-%m-%dT%H:00:00')

    # TechTIDE utilise un certificat auto-signé (CA non reconnue) — skip vérification
    ssl_ctx = ssl.create_default_context()
    ssl_ctx.check_hostname = False
    ssl_ctx.verify_mode = ssl.CERT_NONE

    try:
        # Étape 1 : liste des items disponibles
        list_url = (f'{TECHTIDE}/products/eis/list/'
                    f'?date_from={date_from}&date_to={date_to}')
        with urllib.request.urlopen(list_url, timeout=12, context=ssl_ctx) as resp:
            items = json.loads(resp.read().decode('utf-8'))

        if not items:
            logger.debug('[SW] TechTIDE EIS: aucun item dans la fenêtre %s→%s',
                         date_from, date_to)
            return {}

        # Étape 2 : pubid le plus récent avec method=fof2ncascii
        fof2_items = [i for i in items if i.get('method') == 'fof2ncascii']
        if not fof2_items:
            return {}
        latest = sorted(fof2_items, key=lambda x: x.get('pstart', ''), reverse=True)[0]
        pubid    = latest['pubid']
        pstart   = latest.get('pstart', '')

        # Étape 3 : contenu ASCII de la carte
        data_url = f'{TECHTIDE}/products/eis/data/fof2ncascii/{pubid}'
        req = urllib.request.Request(data_url,
                                     headers={'Accept': 'text/plain, plain/text, */*'})
        with urllib.request.urlopen(req, timeout=12, context=ssl_ctx) as resp:
            text = resp.read().decode('utf-8', errors='replace')

        # Étape 4 : parsing des stations observées
        # Format : "Middle latitude stations: Athens Juliusruh ..."
        #          "Observed foF2 values (MHz): 2.940 5.200 ..."
        result: Dict[str, Dict] = {}
        lines = text.splitlines()
        i = 0
        while i < len(lines):
            line = lines[i]
            if 'latitude stations:' in line and i + 1 < len(lines):
                stations = line.split(':', 1)[1].strip().split()
                next_line = lines[i + 1]
                if 'Observed foF2' in next_line:
                    try:
                        vals = [float(v) for v in next_line.split(':', 1)[1].strip().split()]
                        for name, val in zip(stations, vals):
                            if 1.0 <= val <= 20.0 and name in _DIAS_STATION_COORDS:
                                lat, lon = _DIAS_STATION_COORDS[name]
                                result[name] = {
                                    'fof2_mhz':  round(val, 3),
                                    'lat':       lat,
                                    'lon':       lon,
                                    'source':    'techtide_eis',
                                    'timestamp': pstart,
                                }
                    except (ValueError, IndexError):
                        pass
                i += 2
                continue
            i += 1

        logger.info('[SW] TechTIDE EIS %s — %d stations: %s',
                    pstart,
                    len(result),
                    ', '.join(f'{k}={v["fof2_mhz"]}' for k, v in result.items()))
        return result

    except Exception as e:
        logger.warning('[SW] TechTIDE EIS échec: %s', e)
        return {}


def _dispatch_iono_oracle_event(iono_state: str, kp: float, f107: float, sw: Dict):
    """
    Crée un événement Oracle lors d'une transition ionosphérique (disturbed/blackout).
    Permet la corrélation avec les événements géopolitiques (brouillage HF, coupures comms).
    """
    try:
        from Flask.oracle.oracle_db import init_db, upsert_event, add_event_signal
    except ImportError:
        from oracle.oracle_db import init_db, upsert_event, add_event_signal

    init_db()

    event_type = 'ionospheric_blackout' if iono_state == 'blackout' else 'ionospheric_disturbance'
    xray_class = sw.get('xray_class') or '?'
    # Échelle NOAA absente : « ? », jamais G0/S0/R0 (une échelle 0 est une mesure : aucune tempête)
    scale_G, scale_S, scale_R = (sw.get(k) if isinstance(sw.get(k), (int, float)) else None
                                 for k in ('scale_G', 'scale_S', 'scale_R'))

    def _sc(v):
        return '?' if v is None else f"{v:g}"

    # Indice géomagnétique mesuré : Hp60 d'abord, puis le Kp reçu (le même que pour décider de l'état)
    kp = _finite_or_none(kp)
    geo, geo_src = _geo_index({'hp60': sw.get('hp60'), 'kp': kp})

    # Estimation par seuils (méthodologie § 1.8) : blackout 0,70 + 0,08 par niveau R publié ; perturbation selon
    # l'indice géomagnétique. Sans indice mesuré, la perturbation n'a pas de valeur : pas d'événement (avant : Kp
    # absent lu 0, valeur 0)
    if iono_state == 'blackout':
        confidence = min(0.95, 0.70 + (scale_R * 0.08 if scale_R is not None else 0.0))
    elif geo is None:
        logger.info('[SW] Perturbation ionosphérique sans indice géomagnétique mesuré : pas d\'événement')
        return
    else:
        confidence = max(0.0, min(0.80, 0.40 + (geo - 4) * 0.10))

    label = (
        f"Perturbation ionosphérique ({iono_state}) — "
        f"Kp={_fmt(kp)}" + (f" Hp60={_fmt(geo, '.2f')}" if geo_src == 'hp60' else '')
        + f" X-ray={xray_class} G{_sc(scale_G)}/S{_sc(scale_S)}/R{_sc(scale_R)}"
    )

    signals_meta = [
        f"kp:{_fmt(kp)}",
        f"geo_index:{geo_src or '?'}={_fmt(geo, '.2f')}",
        f"f107:{_fmt(_finite_or_none(f107))}",
        f"xray_class:{xray_class}",
        f"scale_G:{_sc(scale_G)}",
        f"scale_S:{_sc(scale_S)}",
        f"scale_R:{_sc(scale_R)}",
        f"state:{iono_state}",
    ]

    try:
        event_id, created = upsert_event(
            event_type=event_type,
            location='Global',
            label=label,
            confidence=round(confidence, 3),
            signals=signals_meta,
            refresh_label=True,      # le libellé porte la dernière lecture du capteur
            latest_confidence=True,  # la valeur aussi (décision de l'auteur du 21/12/2026, comme S1)
        )
        add_event_signal(event_id, source_type='sdr_space_weather',
                         reference_id=f"kp={_fmt(kp)},xray={xray_class},state={iono_state}")
        logger.info('[SW] EVENT Oracle %s: %s (conf=%.3f)',
                    'CRÉÉ' if created else 'MAJ', label[:80], confidence)
    except Exception as e:
        logger.warning('[SW] upsert_event iono: %s', e)


def _get_space_weather_from_redis() -> Dict:
    """Lit le dernier snapshot space weather depuis Redis+tier2."""
    try:
        data = redis_get(_REDIS_SW_KEY)
        return data if data else {}
    except Exception:
        return {}


@celery_app.task(
    name='Flask.tasks.sdr_tasks.fetch_space_weather',
    bind=True,
    time_limit=60,
    soft_time_limit=50,
    queue='celery',
    max_retries=0,
)
@_task_dedup(lock_ttl=60)
def fetch_space_weather(self):
    """
    Phase 5E — Ingestion météo spatiale (*/15 min).

    Sources (par priorité) :
      1. NOAA SWPC → Kp, F10.7, X-ray, échelles G/S/R (globales, gratuites)
      2. GIRO/DIDBase (UML) → foF2 mesurée par ionosondes (~13 stations mondiales)
      3. Formule empirique F10.7 → foF2 → fallback universel tout point lat/lon

    Publie : Redis sdr:space_weather:latest (TTL 20 min)
    Structure :
      {timestamp, kp, kp_max_3h, f107, xray_class, xray_flux,
       scale_G, scale_S, scale_R, ionospheric_state,
       fof2_giro: {ursi: {...}},
       fof2_stations: {station_name: {fof2_mhz, source, ...}},
       n_giro_stations, n_stations_total}
    """
    start = datetime.utcnow()
    logger.info('[SW] Démarrage fetch space weather — %s UTC', start.isoformat())

    # ── 1. NOAA SWPC ──────────────────────────────────────────────────────────
    sw     = _fetch_noaa_swpc()
    # Valeurs absentes : None, jamais une valeur « calme » par défaut (avant : Kp 0, F10.7 120, flux X 1e-8, R0, SEP 0 %)
    kp     = sw.get('kp')
    f107   = sw.get('f107')
    xflux  = sw.get('xray_flux')
    scale_R = sw.get('scale_R')
    sep_10mev = sw.get('sep_10mev_1day')

    # ── 1b. GFZ Hp60 (résolution 1h vs 3h pour Kp) ──────────────────────────
    hp60_data = _fetch_gfz_hp60()
    hp60 = hp60_data.get('hp60')
    if hp60 is not None:
        logger.info('[SW] GFZ Hp60=%.2f ap60=%s max_3h=%.2f (%d pts)',
                    hp60, hp60_data.get('ap60', '?'),
                    hp60_data.get('hp60_max_3h', hp60),
                    hp60_data.get('n_points', 0))

    # ── 1c. ROSIE F10.7/F30 HAPI (ESA SWE — si credentials dispo) ──────────
    rosie_data = _fetch_rosie_f107()
    rosie_f107 = rosie_data.get('rosie_f107')
    if rosie_f107 is not None:
        # ROSIE F10.7 est plus frais (horaire) — on l'utilise en priorité
        # pour la formule empirique foF2 si disponible
        f107 = rosie_f107
        logger.info('[SW] ROSIE F10.7=%.1f SFU (priorité sur NOAA %s)',
                    rosie_f107, _fmt(sw.get('f107')))

    # ── 1d. Phase 6D — DSCOVR RTSW vent solaire (Bz, vitesse, densité) ──────
    dscovr_data = _fetch_dscovr_rtsw()
    bz_gsm = dscovr_data.get('bz_gsm')
    solar_wind_speed = dscovr_data.get('solar_wind_speed')
    if bz_gsm is not None:
        logger.info('[SW] DSCOVR — Bz=%.1f nT (avg30=%.1f min1h=%.1f) v=%.0f km/s n=%.1f/cc',
                    bz_gsm, dscovr_data.get('bz_avg_30min', 0),
                    dscovr_data.get('bz_min_1h', 0),
                    solar_wind_speed or 0, dscovr_data.get('solar_wind_density', 0))

    # ── 1e. Phase 6E — SIDC EISN sunspot number quotidien ────────────────────
    sidc_data = _fetch_sidc_ssn()
    ssn = sidc_data.get('ssn')
    if ssn is not None:
        logger.info('[SW] SIDC SSN=%d (std=%.1f, %d stations, %s)',
                    ssn, sidc_data.get('ssn_std', 0),
                    sidc_data.get('ssn_n_stations', 0),
                    sidc_data.get('ssn_date', '?'))

    iono_state = _ionospheric_state(kp, xflux, scale_R, hp60=hp60, sep_10mev=sep_10mev,
                                    dst=sw.get('dst'), goes_sep_active=sw.get('goes_sep_active'))
    logger.info('[SW] NOAA SWPC — Kp=%s Hp60=%s F10.7=%s%s X=%s SEP=%s%% Dst=%s état=%s',
                _fmt(kp), _fmt(hp60, '.2f'),
                _fmt(f107), ' (ROSIE)' if rosie_f107 else '',
                sw.get('xray_class') or '?', _fmt(sep_10mev, 'd'),
                f"{sw.get('dst'):.0f}" if sw.get('dst') is not None else '?',
                iono_state)

    # ── 2. GIRO/DIDBase (foF2 mesurée par ionosondes) ────────────────────────
    stations     = _get_stations_with_geo()
    geo_stations = [s for s in stations if s.get('lat') is not None]

    giro_fof2: Dict[str, Dict] = {}
    if geo_stations:
        giro_fof2 = _fetch_giro_fof2(geo_stations)
        logger.info('[SW] GIRO — %d ionosondes interrogées, %d avec données',
                    len({g[0] for g in _GIRO_STATIONS}), len(giro_fof2))

    # ── 2b. TechTIDE EIS (foF2 réseau DIAS Europe — haute qualité) ───────────
    eis_fof2 = _fetch_techtide_eis()
    if eis_fof2:
        # Intégrer les stations EIS dans giro_fof2 (clé = nom station DIAS)
        # Priorité EIS sur GIRO pour l'Europe (autoscale temps réel vs DIDBase)
        for sta_name, eis_data in eis_fof2.items():
            giro_fof2[f'EIS_{sta_name}'] = {
                'fof2_mhz': eis_data['fof2_mhz'],
                'lat':      eis_data['lat'],
                'lon':      eis_data['lon'],
                'region':   'Europe-EIS',
                'source':   'techtide_eis',
                'n_vals':   1,
            }
        logger.info('[SW] TechTIDE EIS — %d stations ajoutées', len(eis_fof2))

    # ── 3. foF2 par station KiwiSDR (EIS > GIRO > empirique) ────────────────
    station_fof2: Dict[str, Dict] = {}
    for st in geo_stations:
        s_lat  = st.get('lat')
        s_lon  = st.get('lon')
        s_name = st.get('name', 'unknown')

        # Priorité 1 : EIS (réseau DIAS — Europe)
        best_eis, best_eis_dist = None, 99999.0
        for dia_name, (d_lat, d_lon) in _DIAS_STATION_COORDS.items():
            if dia_name not in eis_fof2:
                continue
            d = _haversine_km(s_lat, s_lon, d_lat, d_lon)
            if d < best_eis_dist:
                best_eis_dist, best_eis = d, dia_name

        if best_eis and best_eis_dist < 800.0:
            ed = eis_fof2[best_eis]
            station_fof2[s_name] = {
                'fof2_mhz':  ed['fof2_mhz'],
                'source':    'techtide_eis',
                'eis_sta':   best_eis,
                'eis_km':    round(best_eis_dist, 0),
            }
            continue

        # Priorité 2 : GIRO/DIDBase (global)
        best_ursi, best_dist = None, 99999.0
        for ursi, g_lat, g_lon, _ in _GIRO_STATIONS:
            d = _haversine_km(s_lat, s_lon, g_lat, g_lon)
            if d < best_dist:
                best_dist, best_ursi = d, ursi

        if best_ursi and best_ursi in giro_fof2 and best_dist < 1000.0:
            gd = giro_fof2[best_ursi]
            station_fof2[s_name] = {
                'fof2_mhz':  gd['fof2_mhz'],
                'source':    'giro',
                'giro_ursi': best_ursi,
                'giro_km':   round(best_dist, 0),
            }
        elif f107 is not None:
            # Priorité 3 : formule empirique F10.7 (fallback universel) ; sans F10.7 mesuré, pas de foF2 pour cette
            # station (le saut se calcule alors sans foF2, comme sans ionosonde)
            fof2_est = _fof2_empirical(f107, s_lat, s_lon, start, ssn=ssn)
            station_fof2[s_name] = {
                'fof2_mhz': fof2_est,
                'source':   'empirical_f107',
                'f107':     f107,
            }

    n_giro    = sum(1 for v in station_fof2.values() if v['source'] == 'giro')
    n_eis     = sum(1 for v in station_fof2.values() if v['source'] == 'techtide_eis')
    n_empiric = len(station_fof2) - n_giro - n_eis
    logger.info('[SW] foF2 stations — %d GIRO, %d EIS, %d empirique',
                n_giro, n_eis, n_empiric)

    # ── 3b. SEPForecast ISWA (BIRA-IASB — prévisions détaillées) ────────────
    sep_forecast = {}
    try:
        sep_forecast = _fetch_sep_scoreboard()
        if sep_forecast:
            logger.info('[SW] SEPForecast ISWA — fichier=%s',
                        sep_forecast.get('file', '?'))
    except Exception as e:
        logger.debug('[SW] SEPForecast: %s', e)

    # ── 4. Publication Redis ──────────────────────────────────────────────────
    payload = {
        'timestamp':         start.isoformat() + 'Z',
        'kp':                kp,
        'kp_max_3h':         sw.get('kp_max_3h'),
        'kp_time':           sw.get('kp_time'),
        'f107':              f107,
        'f107_time':         sw.get('f107_time'),
        'xray_class':        sw.get('xray_class'),
        'xray_flux':         xflux,
        'xray_time':         sw.get('xray_time'),
        'scale_G':           sw.get('scale_G'),
        'scale_S':           sw.get('scale_S'),
        'scale_R':           scale_R,
        'ionospheric_state': iono_state,
        'fof2_giro':         giro_fof2,
        'fof2_eis':          eis_fof2,
        'fof2_stations':     station_fof2,
        'n_giro_stations':   len([k for k in giro_fof2 if not k.startswith('EIS_')]),
        'n_eis_stations':    len(eis_fof2),
        'n_stations_total':  len(geo_stations),
        # Phase 5F — nouvelles données
        'hp60':              hp60,
        'ap60':              hp60_data.get('ap60'),
        'hp60_max_3h':       hp60_data.get('hp60_max_3h'),
        'hp60_history_24h':  hp60_data.get('hp60_history_24h', []),
        'sep_10mev_1day':    sw.get('sep_10mev_1day'),
        'sep_10mev_2day':    sw.get('sep_10mev_2day'),
        'sep_10mev_3day':    sw.get('sep_10mev_3day'),
        'sep_date':          sw.get('sep_date'),
        'polar_cap_absorption': sw.get('polar_cap_absorption'),
        'm_class_1day':      sw.get('m_class_1day'),
        'x_class_1day':      sw.get('x_class_1day'),
        'sep_forecast':      sep_forecast if sep_forecast else None,
        # ROSIE (ESA SWE HAPI — si credentials configurés)
        'rosie_f107':        rosie_data.get('rosie_f107'),
        'rosie_f107_avg_6h': rosie_data.get('rosie_f107_avg_6h'),
        'rosie_f30':         rosie_data.get('rosie_f30'),
        'rosie_source':      rosie_data.get('rosie_source'),
        'f107_source':       'rosie' if rosie_f107 else 'noaa_swpc',
        # Phase 6D — DSCOVR RTSW (vent solaire temps réel)
        'bz_gsm':                bz_gsm,
        'bt':                    dscovr_data.get('bt'),
        'bz_avg_30min':          dscovr_data.get('bz_avg_30min'),
        'bz_min_1h':             dscovr_data.get('bz_min_1h'),
        'solar_wind_speed':      solar_wind_speed,
        'solar_wind_density':    dscovr_data.get('solar_wind_density'),
        'solar_wind_temp':       dscovr_data.get('solar_wind_temp'),
        'wind_speed_avg_30min':  dscovr_data.get('wind_speed_avg_30min'),
        'dscovr_mag_source':     dscovr_data.get('mag_source'),
        'dscovr_plasma_source':  dscovr_data.get('plasma_source'),
        # Phase 6E — SIDC sunspot number
        'ssn':                   ssn,
        'ssn_std':               sidc_data.get('ssn_std'),
        'ssn_n_stations':        sidc_data.get('ssn_n_stations'),
        'ssn_date':              sidc_data.get('ssn_date'),
        # Phase 6F — Dst, Boulder K, GOES integral protons
        'dst':                   sw.get('dst'),
        'dst_min_1h':            sw.get('dst_min_1h'),
        'k_boulder':             sw.get('k_boulder'),
        'k_boulder_max_3h':      sw.get('k_boulder_max_3h'),
        'goes_proton_10mev':     sw.get('goes_proton_10mev'),
        'goes_sep_active':       sw.get('goes_sep_active'),   # absent : None, jamais « pas de SEP »
    }

    # ── 4b. Détection transition ionosphérique → Oracle Event ─────────────────
    prev_state = 'normal'
    try:
        prev_data = redis_get(_REDIS_SW_KEY)
        if prev_data:
            prev_state = prev_data.get('ionospheric_state', 'normal')
    except Exception:
        pass

    try:
        redis_set(_REDIS_SW_KEY, payload, _REDIS_SW_TTL)
        logger.info('[SW] Publié %s — état=%s Kp=%s Hp60=%s F10.7=%s SEP=%s%% GIRO=%d EIS=%d emp=%d',
                    _REDIS_SW_KEY, iono_state, _fmt(kp), _fmt(hp60, '.2f'),
                    _fmt(f107), _fmt(sep_10mev, 'd'), n_giro, n_eis, n_empiric)
    except Exception as e:
        logger.warning('[SW] Redis publish: %s', e)

    # ── 5. Événement Oracle si transition vers disturbed/blackout ──────────────
    if iono_state in ('disturbed', 'blackout') and iono_state != prev_state:
        _dispatch_iono_oracle_event(iono_state, kp, f107, payload)

    # ── 5b. Événement Oracle SEP si probabilité élevée ────────────────────────
    if sep_10mev is not None and sep_10mev >= 30:
        _dispatch_sep_oracle_event(sw, sw)

    elapsed = round((datetime.utcnow() - start).total_seconds(), 1)
    return {
        'success':           True,
        'elapsed':           elapsed,
        'ionospheric_state': iono_state,
        'kp':                kp,
        'hp60':              hp60,
        'f107':              f107,
        'xray_class':        sw.get('xray_class', '?'),
        'sep_10mev_1day':    sep_10mev,
        'n_giro_stations':   len([k for k in giro_fof2 if not k.startswith('EIS_')]),
        'n_eis_stations':    len(eis_fof2),
        'n_stations_total':  len(geo_stations),
    }


# ──────────────────────────────────────────────────────────────────────────────
# Phase 5G — Space Radiation Monitoring (NGRM + ICARE-NG² + GK2A/KSEM)
# Discrimination solaire (global) vs anomalie localisée (nucléaire potentiel)
# ──────────────────────────────────────────────────────────────────────────────

def _classify_radiation_anomaly(electron_flux: float, proton_flux: float) -> str:
    """
    Classifie le niveau d'anomalie radiation pour un satellite.
    Seuils préliminaires — seront remplacés par mean+3σ (Phase 5G-4).
    """
    if proton_flux > 1e4 or electron_flux > 1e7:
        return 'extreme'
    if proton_flux > 1e3 or electron_flux > 2e6:
        return 'spike'
    if proton_flux > 1e2 or electron_flux > 5e5:
        return 'elevated'
    return 'nominal'


def _discriminate_radiation_event(sat_results: Dict) -> Dict:
    """
    Discrimination : événement solaire (global) vs anomalie localisée.
    Clé stratégique : un événement solaire affecte TOUS les GEO simultanément,
    un événement nucléaire n'affecte que les satellites avec ligne de vue.
    """
    _ANOMALY_LEVELS = {'nominal': 0, 'elevated': 1, 'spike': 2, 'extreme': 3}

    geo_spiking = []
    leo_spiking = []

    for name, data in sat_results.items():
        level = _ANOMALY_LEVELS.get(data.get('anomaly', 'nominal'), 0)
        if level < 2:
            continue
        if data.get('orbit') == 'GEO':
            geo_spiking.append((name, data.get('lon'), data.get('coverage', '')))
        else:
            leo_spiking.append((name, data))

    n_geo_spike = len(geo_spiking)
    n_leo_spike = len(leo_spiking)

    if n_geo_spike == 0 and n_leo_spike == 0:
        return {'discrimination': None, 'region': None, 'confidence': 0.0}

    # ── Événement solaire : ≥4 GEO affectés simultanément ──
    if n_geo_spike >= 4:
        return {
            'discrimination': 'solar',
            'region': 'Global',
            'confidence': 0.8,
            'n_geo_spike': n_geo_spike,
            'n_leo_spike': n_leo_spike,
        }

    # ── Anomalie localisée : 1-2 GEO (pas tous) ──
    if 1 <= n_geo_spike <= 3:
        spike_lons = [lon for _, lon, _ in geo_spiking if lon is not None]
        coverages = [cov for _, _, cov in geo_spiking]

        if all(l is not None and l <= 20 for l in spike_lons):
            region = 'Europe'
        elif all(l is not None and l >= 120 for l in spike_lons):
            region = 'Asia-Pacific'
        else:
            region = 'Unknown'

        return {
            'discrimination': 'localized',
            'region': region,
            'confidence': 0.5,
            'n_geo_spike': n_geo_spike,
            'affected_sats': [n for n, _, _ in geo_spiking],
            'coverages': coverages,
        }

    # ── LEO spike seul (pas de GEO) : probable passage SAA ──
    if n_leo_spike > 0 and n_geo_spike == 0:
        return {
            'discrimination': 'leo_passage',
            'region': 'SAA-probable',
            'confidence': 0.3,
            'n_leo_spike': n_leo_spike,
        }

    return {'discrimination': None, 'region': None, 'confidence': 0.0}


def _dispatch_radiation_oracle_event(discrimination: Dict, sat_results: Dict):
    """Crée un événement Oracle si anomalie radiation détectée."""
    disc_type = discrimination.get('discrimination')
    if not disc_type or disc_type == 'leo_passage':
        return

    try:
        from Flask.oracle.oracle_db import init_db, upsert_event, add_event_signal
    except ImportError:
        from oracle.oracle_db import init_db, upsert_event, add_event_signal

    init_db()

    region = discrimination.get('region') or 'Unknown'
    # Valeur fixée par type de discrimination (_discriminate_radiation_event : solaire 0,8, localisée 0,5) : une
    # estimation (méthodologie § 1.8). Absente : pas d'événement, jamais 0,5 par défaut (audit en ligne, 21/12/2026)
    confidence = discrimination.get('confidence')
    if not isinstance(confidence, (int, float)) or isinstance(confidence, bool):
        return
    affected = discrimination.get('affected_sats', [])
    n_geo = discrimination.get('n_geo_spike', 0)

    if disc_type == 'solar':
        event_type = 'radiation_solar_event'
        importance = 'structurel'
        label = (
            f"Événement radiation solaire — {n_geo} satellites GEO en alerte, "
            f"flux protons/électrons élevés sur l'ensemble de la magnétosphère"
        )
    else:  # localized
        event_type = 'radiation_localized_anomaly'
        importance = 'systemique'
        label = (
            f"Anomalie radiation localisée ({region}) — "
            f"{', '.join(affected)} en alerte, pas de flare solaire concurrent"
        )

    signals_meta = [
        f"discrimination:{disc_type}",
        f"region:{region}",
        f"n_geo_spike:{n_geo}",
    ]
    for name, data in sat_results.items():
        if data.get('anomaly') in ('spike', 'extreme'):
            e, p = data.get('electron_flux'), data.get('proton_flux')
            signals_meta.append(
                f"{name}:e={'n.d.' if not isinstance(e, (int, float)) else f'{e:.0f}'},"
                f"p={'n.d.' if not isinstance(p, (int, float)) else f'{p:.0f}'}"
            )

    try:
        event_id, created = upsert_event(
            event_type=event_type,
            location=region,
            label=label[:200],
            confidence=round(confidence, 3),
            signals=signals_meta,
            importance_level=importance,
            domain='securite',
            refresh_label=True,      # le libellé porte la dernière lecture du capteur
            latest_confidence=True,  # la valeur aussi (décision de l'auteur du 21/12/2026, comme S1)
        )
        add_event_signal(event_id, source_type='esa_swe_radiation',
                         reference_id=f"disc={disc_type},region={region}")
        logger.info('[RAD] Oracle %s: %s (conf=%.2f)',
                    'CRÉÉ' if created else 'MAJ', label[:80], confidence)
    except Exception as e:
        logger.debug('[RAD] Oracle event: %s', e)


def _fetch_radiation_monitors() -> Dict:
    """
    Phase 5G — Collecte des flux de particules depuis 9 satellites ESA.
    NGRM (5) + ICARE-NG² (2) + GK2A/KSEM (2) via ESA SWE HAPI.
    Un seul token OAuth2 pour toutes les requêtes.
    """
    import urllib.request
    import urllib.parse

    access_token = _get_esa_swe_token()
    if not access_token:
        return {}

    from datetime import timedelta
    now = datetime.utcnow()
    t_min = (now - timedelta(hours=2)).strftime('%Y-%m-%dT%H:%M:%SZ')
    t_max = now.strftime('%Y-%m-%dT%H:%M:%SZ')

    sat_results = {}

    for ds_id, name, orbit, lon, alt, instrument, coverage in _RADIATION_SATELLITES:
        try:
            hapi_url = (
                f'https://swe.ssa.esa.int/hapi/data'
                f'?dataset={urllib.parse.quote(ds_id, safe="")}'
                f'&start={t_min}&stop={t_max}&format=json'
            )
            req = urllib.request.Request(hapi_url)
            req.add_header('Authorization', f'Bearer {access_token}')
            with urllib.request.urlopen(req, timeout=15) as resp:
                hapi_data = json.loads(resp.read())

            rows = hapi_data.get('data', [])
            if not rows:
                sat_results[name] = {
                    'status': 'no_data', 'orbit': orbit, 'lon': lon,
                    'instrument': instrument, 'coverage': coverage,
                    'electron_flux': 0, 'proton_flux': 0, 'anomaly': 'nominal',
                }
                continue

            # ── Extraction flux selon l'instrument ──
            # NGRM BT : row = [utc, feio_1, feio_2, ..., fpdo_1, fpdo_2, ...]
            #   feio (electron integral) start at index 1
            #   fpdo (proton differential) after the feio block
            # ICARE : row = [utc, pos_x, pos_y, pos_z, accum, l, l_star, b_calc, ...]
            #   flux parameters start after magnetic coords
            # GK2A : row = [utc, e1, e2, e3, ...] (energy channels)

            electron_vals = []
            proton_vals = []

            for row in rows:
                if len(row) < 3:
                    continue
                try:
                    if instrument == 'NGRM':
                        # feio_1 at index 1 (first electron channel)
                        e_val = float(row[1]) if row[1] is not None else 0
                        # fpdo_1 : after feio channels — NGRM BT has 7-10 feio
                        # then fpdo starts. For MTG-I1: 31 params → ~10 feio + ~10 fpdo + ephemeris
                        # Safest: look for first non-electron param. Use index 11 as estimate.
                        p_idx = min(11, len(row) - 1)
                        p_val = float(row[p_idx]) if row[p_idx] is not None else 0
                    elif instrument == 'ICARE':
                        # Skip position + magnetic coords (7 cols), flux starts at ~index 8
                        e_val = float(row[8]) if len(row) > 8 and row[8] is not None else 0
                        p_val = float(row[9]) if len(row) > 9 and row[9] is not None else 0
                    elif instrument == 'KSEM':
                        # e1 at index 1 (first energy channel)
                        e_val = float(row[1]) if row[1] is not None else 0
                        p_val = float(row[2]) if len(row) > 2 and row[2] is not None else 0
                    else:
                        e_val = float(row[1]) if row[1] is not None else 0
                        p_val = 0

                    if e_val >= 0:
                        electron_vals.append(e_val)
                    if p_val >= 0:
                        proton_vals.append(p_val)
                except (ValueError, TypeError, IndexError):
                    pass

            e_latest = electron_vals[-1] if electron_vals else 0
            p_latest = proton_vals[-1] if proton_vals else 0
            e_avg = sum(electron_vals) / len(electron_vals) if electron_vals else 0
            p_avg = sum(proton_vals) / len(proton_vals) if proton_vals else 0

            anomaly = _classify_radiation_anomaly(e_latest, p_latest)

            sat_results[name] = {
                'electron_flux': round(e_latest, 1),
                'proton_flux': round(p_latest, 1),
                'electron_avg_2h': round(e_avg, 1),
                'proton_avg_2h': round(p_avg, 1),
                'electron_max_2h': round(max(electron_vals), 1) if electron_vals else 0,
                'proton_max_2h': round(max(proton_vals), 1) if proton_vals else 0,
                'anomaly': anomaly,
                'orbit': orbit,
                'lon': lon,
                'instrument': instrument,
                'coverage': coverage,
                'n_points': len(rows),
                'status': 'ok',
            }

            if anomaly != 'nominal':
                logger.info('[RAD] %s %s: e=%.0f p=%.0f → %s',
                            name, orbit, e_latest, p_latest, anomaly)

        except Exception as e:
            sat_results[name] = {
                'status': 'error', 'error': str(e)[:100],
                'orbit': orbit, 'lon': lon,
                'instrument': instrument, 'coverage': coverage,
                'electron_flux': 0, 'proton_flux': 0, 'anomaly': 'nominal',
            }
            logger.debug('[RAD] %s: %s', name, e)

    # ── Résumé global ──
    n_ok = sum(1 for s in sat_results.values() if s.get('status') == 'ok')
    n_anomaly = sum(1 for s in sat_results.values()
                    if s.get('anomaly') in ('spike', 'extreme'))

    # Statut global (pire cas parmi les GEO)
    _LEVEL_ORDER = {'nominal': 0, 'elevated': 1, 'spike': 2, 'extreme': 3}
    _LEVEL_NAMES = {0: 'nominal', 1: 'elevated', 2: 'alert', 3: 'alert'}
    worst_e = max(_LEVEL_ORDER.get(s.get('anomaly', 'nominal'), 0)
                  for s in sat_results.values()) if sat_results else 0

    # Discrimination
    discrimination = _discriminate_radiation_event(sat_results)

    # Oracle event si anomalie significative
    if discrimination.get('discrimination'):
        _dispatch_radiation_oracle_event(discrimination, sat_results)

    result = {
        'timestamp': now.strftime('%Y-%m-%dT%H:%M:%SZ'),
        'satellites': sat_results,
        'summary': {
            'n_ok': n_ok,
            'n_error': len(sat_results) - n_ok,
            'n_anomaly': n_anomaly,
            'global_proton_status': _LEVEL_NAMES.get(worst_e, 'nominal'),
            'global_electron_status': _LEVEL_NAMES.get(worst_e, 'nominal'),
            'discrimination': discrimination.get('discrimination'),
            'region': discrimination.get('region'),
        },
        'source': 'esa_swe_hapi',
    }

    logger.info('[RAD] Phase 5G: %d/%d sats OK, %d anomalies, disc=%s',
                n_ok, len(sat_results), n_anomaly,
                discrimination.get('discrimination', 'none'))

    return result


@celery_app.task(
    name='Flask.tasks.sdr_tasks.fetch_radiation_monitors',
    bind=True,
    time_limit=180,
    soft_time_limit=150,
    queue='data',
    max_retries=0,
)
@_task_dedup(lock_ttl=120)
def fetch_radiation_monitors(self):
    """Phase 5G — NGRM + ICARE-NG² + GK2A radiation flux (*/30 min)."""
    start = datetime.utcnow()
    result = _fetch_radiation_monitors()

    if not result:
        return {'success': False, 'reason': 'no_credentials_or_token'}

    # Stocker dans Redis
    try:
        import redis as _redis_mod
        r = _redis_mod.from_url(os.environ.get('REDIS_URL', 'redis://localhost:6379/0'),
                                socket_timeout=2, decode_responses=True)
        r.setex(_REDIS_RAD_KEY, _REDIS_RAD_TTL, json.dumps(result, default=str))
    except Exception as e:
        logger.debug('[RAD] Redis write: %s', e)

    elapsed = round((datetime.utcnow() - start).total_seconds(), 1)
    summary = result.get('summary', {})
    return {
        'success': True,
        'elapsed': elapsed,
        'n_ok': summary.get('n_ok', 0),
        'n_anomaly': summary.get('n_anomaly', 0),
        'discrimination': summary.get('discrimination'),
    }


# ──────────────────────────────────────────────────────────────────────────────
# Tâche quotidienne : recheck des stations marquées stale
# ──────────────────────────────────────────────────────────────────────────────

@celery_app.task(
    name='Flask.tasks.sdr_tasks.sdr_daily_station_recheck',
    bind=True,
    time_limit=600,
    soft_time_limit=540,
    queue='celery',
    max_retries=0,
)
def sdr_daily_station_recheck(self):
    """
    Recheck quotidien des stations marquees 'stale'.
    Tente un ping HTTP simple — si OK, remet status='online'.
    Sinon, laisse en stale (sera re-tentee demain).
    """
    import requests
    start = datetime.utcnow()
    logger.info('[SDR_RECHECK] Demarrage recheck stations stale')

    conn = None
    restored = 0
    still_stale = 0
    try:
        conn = _get_conn()
        c = conn.cursor()
        c.execute("SELECT id, name, url FROM websdr_servers WHERE status='stale'")
        stale_stations = c.fetchall()
        logger.info('[SDR_RECHECK] %d stations stale a re-tester', len(stale_stations))

        for sid, name, url in stale_stations:
            try:
                resp = requests.head(url, timeout=10, allow_redirects=True)
                if resp.status_code < 500:
                    conn.execute(
                        "UPDATE websdr_servers SET status='online' WHERE id=?",
                        (sid,)
                    )
                    conn.commit()
                    # Supprimer la quarantaine Redis
                    try:
                        from Flask.utils.redis_cache import redis_conn
                        r = redis_conn()
                        if r:
                            r.delete(f"sdr:quarantine:{url}")
                    except Exception:
                        pass
                    restored += 1
                    logger.info('[SDR_RECHECK] %s restauree online', name)
                else:
                    still_stale += 1
            except Exception:
                still_stale += 1

    except Exception as e:
        logger.error('[SDR_RECHECK] erreur: %s', e)
    finally:
        if conn:
            conn.close()

    elapsed = round((datetime.utcnow() - start).total_seconds(), 1)
    logger.info('[SDR_RECHECK] Termine en %.1fs — %d restaurees, %d toujours stale',
                elapsed, restored, still_stale)
    return {
        'success': True,
        'elapsed': elapsed,
        'restored': restored,
        'still_stale': still_stale,
    }
