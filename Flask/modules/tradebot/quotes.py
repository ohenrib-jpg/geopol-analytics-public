"""
Fraicheur des cours du Trade-Bot (A04, audit du 14 octobre 2026 ; plan T2 du 15 octobre 2026).

Constats :
- le cache yFinance date ses entrees a l'heure locale du serveur (datetime.now(), sans fuseau) et la memoire des
  derniers cours en UTC ; les deux etaient comparees chacune a sa propre horloge, a une heure pres aux changements
  d'heure, et le catalogue des sources lisait l'heure locale comme de l'UTC ;
- un cours servait tant que sa lecture etait recente, meme si sa seance etait ancienne (flux bloque sur un symbole) ;
- faute de cours, le marquage d'une position gardait l'ancien et la courbe de valeur restait plate : une panne passait
  pour de la stabilite.

Regles :
- tout horodatage est ramene en UTC ; un horodatage sans fuseau est l'heure locale du serveur (cache_manager),
  convertie par astimezone, juste aux changements d'heure ;
- la fraicheur d'un cours se juge a sa seance (as_of, date de la derniere seance publiee par yFinance) : il est perime
  si plus d'une seance ouvree manque entre elle et aujourd'hui (un jour ferie ou l'avant-ouverture sont toleres) ;
  pour un marche continu (crypto), plus d'un jour calendaire ;
- sans seance connue, a l'age de la lecture : plus de 26 h un jour de semaine, 74 h du samedi au lundi (le cours du
  vendredi reste le cours courant pendant le week-end) ; 26 h toujours pour un marche continu ;
- un cours perime ne sert ni a ouvrir, ni a fermer, ni a evaluer ; une position dont le cours est perime garde son
  dernier marquage, signale comme tel ; au-dela de la moitie des positions perimees, la valeur du carnet n'est ni
  recalculee ni portee sur la courbe.
"""

from datetime import date, datetime, timedelta, timezone
from typing import Optional

MISSING_SESSIONS_MAX = 1
QUIET_WEEKDAY_S = 26 * 3600
QUIET_WEEKEND_S = 74 * 3600
STALE_SHARE_MAX = 0.5
CONTINUOUS_CLASSES = frozenset({'crypto'})


def to_utc(value) -> Optional[datetime]:
    """Horodatage (datetime ou ISO) en UTC ; sans fuseau, c'est l'heure locale du serveur. None si illisible."""
    if isinstance(value, datetime):
        dt = value
    else:
        try:
            dt = datetime.fromisoformat(str(value).strip().replace('Z', '+00:00'))
        except (TypeError, ValueError):
            return None
    if dt.tzinfo is None:
        dt = dt.astimezone()
    return dt.astimezone(timezone.utc)


def age_s(value, now: datetime) -> Optional[int]:
    """Age en secondes d'un horodatage (jamais negatif), None si illisible."""
    dt, ref = to_utc(value), to_utc(now)
    if dt is None or ref is None:
        return None
    return max(0, int((ref - dt).total_seconds()))


def _as_date(value) -> Optional[date]:
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def as_date(value) -> Optional[date]:
    """Date de séance d'un cours (« 2026-11-27 » ou un horodatage ISO), ou None."""
    return _as_date(value)


def missing_sessions(as_of, today: date, continuous: bool = False) -> Optional[int]:
    """Seances attendues entre la seance du cours et aujourd'hui (exclues toutes deux) : jours ouvres, ou jours
    calendaires pour un marche continu. None sans seance lisible."""
    d = _as_date(as_of)
    if d is None:
        return None
    gap = (today - d).days
    if gap <= 1:
        return 0
    if continuous or gap > 60:
        return gap - 1
    return sum(1 for k in range(1, gap) if (d + timedelta(days=k)).weekday() < 5)


def quiet_allowance_s(now: datetime, continuous: bool = False) -> int:
    """Age maximal d'une lecture sans seance connue : le cours du vendredi vaut jusqu'au lundi."""
    if continuous:
        return QUIET_WEEKDAY_S
    return QUIET_WEEKEND_S if to_utc(now).weekday() in (5, 6, 0) else QUIET_WEEKDAY_S


def freshness(as_of, read_at, now: datetime, continuous: bool = False) -> dict:
    """{'stale', 'missing_sessions', 'age_s'} d'un cours de seance as_of lu a read_at."""
    now = to_utc(now)
    age = age_s(read_at, now) if read_at else None
    missing = missing_sessions(as_of, now.date(), continuous)
    if missing is not None:
        stale = missing > MISSING_SESSIONS_MAX
    elif age is not None:
        stale = age > quiet_allowance_s(now, continuous)
    else:
        stale = True
    return {'stale': stale, 'missing_sessions': missing, 'age_s': age}


def is_continuous(asset_class: Optional[str], ticker: str = '') -> bool:
    """Marche cote tous les jours (crypto)."""
    return asset_class in CONTINUOUS_CLASSES or str(ticker).upper().endswith('-USD')


def mark_summary(total: int, stale_assets, now: datetime) -> dict:
    """Etat d'un marquage : part des positions au cours perime, et si la valeur du carnet est exclue de la courbe."""
    stale_assets = sorted(stale_assets)
    share = len(stale_assets) / total if total else 0.0
    return {'positions': total, 'stale': stale_assets, 'stale_share': round(share, 4),
            'excluded': share > STALE_SHARE_MAX, 'at': to_utc(now).isoformat()}
