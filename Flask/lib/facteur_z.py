"""
Lecteur unique du Facteur Z sectoriel de l'Investo-Meter (S3b, I-1, 15 octobre 2026).

Le Facteur Z (dissonance entre le sentiment des réseaux sociaux et celui de la presse, par secteur, écart de sentiments mis à l'échelle et non écart-type :
z = (social − presse) / 20, sentiments sur 0-100 ; z < 0 : réseaux MOINS positifs que la presse) était lu par cinq modules, chacun avec son propre décodage : le Trade-Bot (score média,
score de sentiment, dossier, inertie), le dossier de décision, le contexte du LLM et la théorie des jeux, laquelle lisait
en plus une clé que personne n'écrit (`facteur_z:latest`). Ils lisent désormais tous ici.

Un secteur sans article ou sans publication n'a pas de z (None) : il n'est pas mesuré, ce n'est pas un z nul.
Lu à travers le catalogue commun, le Facteur Z dit aussi son âge : au-delà de sa fraîcheur attendue (3 h, Beat 2 h),
le contrat Investo-Meter → Trade-Bot retire la contribution qui en dépend au lieu de la servir comme fraîche.
"""

from datetime import datetime, timedelta, timezone
from typing import Dict, Iterable, Optional

from Flask.lib import data_catalog as catalog

FZ_KEY = 'investo:facteur_z'
FZ_HISTORY_KEY = 'investo:facteur_z:history'

# Secteurs du Facteur Z (Investo-Meter, SECTOR_KEYWORDS)
SECTORS = ('energy', 'metals', 'rare', 'semi', 'agri', 'defense', 'tech', 'health')


def _float(v) -> Optional[float]:
    try:
        return None if v is None or isinstance(v, bool) else float(v)
    except (TypeError, ValueError):
        return None


def sectors(raw) -> Dict[str, dict]:
    """{secteur: {'z', 'rss', 'social', 'rss_n', 'social_n', 'diverge', 'interp'}} pour les secteurs mesurés (z connu)."""
    raw = catalog.safe_json(raw)
    if isinstance(raw, dict):                       # forme enveloppée {'sectors': [...]} acceptée
        raw = raw.get('sectors') or raw.get('facteur_z')
    out = {}
    for e in raw if isinstance(raw, list) else []:
        if not isinstance(e, dict) or not e.get('id'):
            continue
        z = _float(e.get('z'))
        if z is None:
            continue
        out[e['id']] = {'z': z, 'rss': e.get('rss'), 'social': e.get('social'), 'rss_n': e.get('rssVol', 0),
                        'social_n': e.get('socVol', 0), 'diverge': bool(e.get('diverge')), 'interp': e.get('interp', '')}
    return out


def _parse_ts(ts) -> Optional[datetime]:
    if not isinstance(ts, str):
        return None
    try:
        dt = datetime.fromisoformat(ts.replace('Z', '+00:00'))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def dz_24h(current: Dict[str, dict], history, now: datetime) -> Dict[str, Optional[float]]:
    """Variation du z de chaque secteur sur 24 h, depuis l'entrée d'historique la plus proche de now − 24 h
    (à 6 h près) ; None sans point de comparaison."""
    history = catalog.safe_json(history)
    out = {sid: None for sid in current}
    if not isinstance(history, list) or not current:
        return out
    target, best = now - timedelta(hours=24), None
    for e in history:
        if not isinstance(e, dict) or not isinstance(e.get('sectors'), dict):
            continue
        ts = _parse_ts(e.get('ts'))
        if ts is None:
            continue
        gap = abs((ts - target).total_seconds())
        if gap <= 6 * 3600 and (best is None or gap < best[0]):
            best = (gap, e['sectors'])
    if best:
        for sid, info in current.items():
            old = _float(best[1].get(sid))
            if old is not None:
                out[sid] = round(info['z'] - old, 3)
    return out


def read(rc, now: Optional[datetime] = None, with_history: bool = True) -> dict:
    """Lecture contractuelle : {'status', 'age_s', 'sectors': {secteur: {..., 'dz_24h'}}}.

    status : measured, carried (plus vieux que sa fraîcheur) ou absent. Le lecteur décide quoi faire d'une valeur
    reportée ; le Trade-Bot retire alors la contribution (contrat I-1)."""
    now = now or datetime.now(timezone.utc)
    try:
        env = catalog.read(rc, FZ_KEY, now.timestamp())
    except Exception:
        env = catalog.absent(FZ_KEY)
    current = sectors(env.value) if env.present else {}
    if with_history and current:
        try:
            hist = catalog.safe_json(rc.get(FZ_HISTORY_KEY))
        except Exception:
            hist = None
        for sid, dz in dz_24h(current, hist, now).items():
            current[sid]['dz_24h'] = dz
    status = env.status if current else catalog.ABSENT
    return {'status': status, 'age_s': round(env.age_s) if env.age_s is not None else None, 'sectors': current}


def fresh_sectors(rc, now: Optional[datetime] = None, with_history: bool = True) -> Dict[str, dict]:
    """Secteurs mesurés d'un Facteur Z frais ; {} s'il est absent ou périmé (la contribution est retirée)."""
    r = read(rc, now, with_history)
    return r['sectors'] if r['status'] == catalog.MEASURED else {}


def max_abs_z(readings: Dict[str, dict], wanted: Iterable[str]) -> Optional[float]:
    zs = [abs(readings[s]['z']) for s in wanted if s in readings]
    return round(max(zs), 3) if zs else None


def mean_abs_z(readings: Dict[str, dict], wanted: Optional[Iterable[str]] = None) -> Optional[float]:
    keys = list(wanted) if wanted is not None else list(readings)
    zs = [abs(readings[s]['z']) for s in keys if s in readings]
    return sum(zs) / len(zs) if zs else None
