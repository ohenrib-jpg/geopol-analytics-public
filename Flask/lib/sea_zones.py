"""
Zones maritimes de la posture navale (S3b-bis, 15 octobre 2026) et mémoire de l'activité radio par zone.

La présence d'un porte-avions américain ou un renforcement naval est attesté par la presse (détecteur d'événements du
pont RSS) et corroboré par le SDR : des anomalies radio des catégories militaire, marine ou aviation, triangulées dans la
zone décrite par les articles, plusieurs jours sur sept. Le SDR seul ne prouve rien (propagation, artefacts) ; sa
persistance, associée à d'autres signaux faibles (occupation des ports de la zone), indique une perturbation possible.

Le scan FFT (toutes les 10 minutes) ne gardait que son dernier relevé (sdr:fft:anomalies, 12 minutes) : la mémoire
glissante par zone (sdr:zones:activity) est écrite à chaque scan et garde 14 jours.
"""

from datetime import date, timedelta
from typing import Dict, Iterable, List, Optional

KEY_ACTIVITY = 'sdr:zones:activity'
ACTIVITY_TTL = 15 * 86400
KEEP_DAYS = 14
WINDOW_DAYS = 7
SDR_CATEGORIES = ('military', 'marine', 'aviation')
MAX_CONFIDENCE_KM = 1500          # au-delà, la triangulation HF ne situe pas l'émission dans une zone de cette taille
SDR_PERSISTENCE_DAYS = 3          # jours d'activité sur 7 pour corroborer (validé le 15/10/2026)
PRESS_MIN_ARTICLES = 2            # articles sur 7 jours pour attester (validé le 15/10/2026)

# (lat_min, lat_max, lon_min, lon_max)
ZONES = {
    'gulf': {'label': "Golfe Persique, golfe d'Oman et mer d'Arabie", 'bbox': (12.0, 31.0, 47.0, 66.0)},
    'red_sea': {'label': "Mer Rouge et golfe d'Aden", 'bbox': (10.0, 30.0, 32.0, 51.0)},
    'west_pacific': {'label': 'Mer de Chine, détroit de Taïwan, mer des Philippines', 'bbox': (5.0, 35.0, 105.0, 135.0)},
}


def zones_of(lat: float, lon: float) -> List[str]:
    """Zones qui contiennent le point (elles peuvent se recouvrir : golfe d'Aden)."""
    out = []
    for zid, z in ZONES.items():
        la0, la1, lo0, lo1 = z['bbox']
        if la0 <= lat <= la1 and lo0 <= lon <= lo1:
            out.append(zid)
    return out


def update_activity(memory: Optional[dict], anomalies: Iterable[dict], today: date) -> dict:
    """Ajoute à la mémoire {zone: {jour ISO: {catégorie: n}}} les anomalies triangulées du scan, et ne garde que
    KEEP_DAYS jours. Une anomalie sans triangulation, trop imprécise ou d'une autre catégorie n'est pas comptée."""
    memory = {z: dict(d) for z, d in (memory or {}).items() if isinstance(d, dict)}
    day = today.isoformat()
    for a in anomalies or []:
        if not isinstance(a, dict) or a.get('category') not in SDR_CATEGORIES:
            continue
        t = a.get('triangulation')
        if not isinstance(t, dict):
            continue
        try:
            lat, lon, conf = float(t['lat']), float(t['lon']), float(t.get('confidence_km') or 0)
        except (KeyError, TypeError, ValueError):
            continue
        if conf <= 0 or conf > MAX_CONFIDENCE_KM:
            continue
        for zid in zones_of(lat, lon):
            slot = memory.setdefault(zid, {}).setdefault(day, {})
            slot[a['category']] = int(slot.get(a['category'], 0)) + 1
    cutoff = (today - timedelta(days=KEEP_DAYS - 1)).isoformat()
    return {z: {d: c for d, c in days.items() if d >= cutoff} for z, days in memory.items()}


def activity_days(memory: Optional[dict], zone: str, today: date, window: int = WINDOW_DAYS) -> int:
    """Nombre de jours, sur les `window` derniers, où une anomalie militaire, marine ou aviation a été triangulée
    dans la zone."""
    days = (memory or {}).get(zone) or {}
    cutoff = (today - timedelta(days=window - 1)).isoformat()
    return sum(1 for d, cats in days.items() if d >= cutoff and isinstance(cats, dict) and sum(cats.values()) > 0)


def naval_reading(press: Optional[dict], memory: Optional[dict], zone: str, today: date) -> Dict:
    """Lecture d'une zone : {'attested', 'press_articles', 'sdr_days', 'corroborated'}.

    press : thème du détecteur de presse ({'articles', ...}) ou None sans corpus ; memory : mémoire SDR ou None.
    'attested' vaut None sans presse (rien n'est mesuré) ; le SDR ne fait que corroborer."""
    sdr_days = activity_days(memory, zone, today) if memory is not None else None
    if not isinstance(press, dict):
        return {'attested': None, 'press_articles': None, 'sdr_days': sdr_days, 'corroborated': False}
    articles = int(press.get('articles') or 0)
    attested = articles >= PRESS_MIN_ARTICLES
    return {'attested': attested, 'press_articles': articles, 'sdr_days': sdr_days,
            'corroborated': bool(attested and sdr_days is not None and sdr_days >= SDR_PERSISTENCE_DAYS)}
