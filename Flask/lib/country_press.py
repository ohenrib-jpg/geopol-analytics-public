"""
Presse des pays : volume d'articles par pays, rattachés par leur contenu, et flambées de ce volume (lot 1 de la décision
de l'auteur du 27/10/2026).

Constat sur le serveur le 27/10/2026 : l'élection brésilienne a fait 72 articles le dimanche et 269 le lundi, contre 32
à 39 d'ordinaire, et la presse propre de PBR (les articles qui nomment Petrobras) est restée vide pendant quatre jours :
les articles parlaient de Lula et de Bolsonaro, pas de Petrobras. Petrobras a ouvert à −17 % le lundi.

Règles :
- **un article est rattaché à un pays par son contenu, jamais par le média qui le publie** (un même groupe de presse a
  des éditions pour plusieurs pays) : les pays nommés dans son titre (pays, ville, lieu, gentilé, par la table des
  zones d'OMEGA), sinon le lieu de l'action de son résumé ;
- chaque article est compté une fois, à l'heure et au jour de son entrée dans la base (`created_at`, UTC), par le
  détecteur d'événements qui lit déjà chaque nouvel article une seule fois (curseur) ;
- une heure ou un jour est « compté » quand le détecteur y a lu au moins un article (`_articles`) : un pays absent
  d'un seau compté a reçu zéro article (vraie mesure) ; un seau non compté reste inconnu ;
- **flambée** : au moins `MIN_ARTICLES` articles dans les 24 dernières heures, et une part du pays dans les articles
  lus au moins `RATIO` fois sa part médiane propre sur les `BASELINE_DAYS` jours précédents (au moins `MIN_DAYS` jours
  comptés). La part, pas le nombre : le volume total varie de 1 à 6 d'un jour à l'autre ;
- une flambée ne donne **aucun sens** : elle accélère d'un cran la couche des actifs exposés au pays, dans les deux
  moteurs du Trade-Bot de la même façon.

Une fenêtre de 24 h incomplète (détecteur arrêté, mise en service) est publiée avec son nombre d'heures comptées ; en
deçà de `MIN_HOURS` heures, elle ne décide rien (flambée inconnue).
"""

import logging
from datetime import datetime, timedelta, timezone
from statistics import median
from typing import Dict, Iterable, List, Optional

logger = logging.getLogger(__name__)

HOUR_KEY = 'press:country:h:{}'          # AAAAMMJJHH (UTC)
DAY_KEY = 'press:country:d:{}'           # AAAAMMJJ (UTC)
HOUR_TTL = 3 * 86400
DAY_TTL = 40 * 86400
COUNTED = '_articles'                    # articles lus dans le seau, rattachés ou non : marque le seau comme compté

WINDOW_H = 24
MIN_HOURS = 12                           # en deçà, la fenêtre ne décide rien
BASELINE_DAYS = 28
MIN_DAYS = 14
RATIO = 3.0
MIN_ARTICLES = 20


# ── Rattachement d'un article ─────────────────────────────────────────────────────────────────────────────────────────

def countries_in(title: str, summary: str = '', names: Optional[Dict[str, str]] = None,
                 source: Optional[str] = None) -> List[str]:
    """Pays dont parle un article : tous ceux que nomme son titre (pays, ville, lieu infranational, gentilé), sinon le
    lieu de l'action de son résumé (`omega_zones.locate`). Un détroit, une mer ou une région ne désignent aucun pays ;
    un homonyme (Georgia, Tripoli...) selon le contexte de l'article, puis, s'il le laisse ambigu, selon le pays et la
    langue mesurée de l'émetteur `source` quand ils concordent. Le média ne rattache jamais un article à un pays."""
    from Flask.lib import omega_zones as oz
    context = f"{title or ''} {summary or ''}"
    found: List[str] = []
    for canon, priority in oz.place_matches(title or '', context, names, source):
        if priority <= 1:                                  # lieu, ville, pays, gentilé ; pas une région entière
            found += oz.countries_named(canon, names)
    if not found and summary:
        found = oz.countries_named(oz.locate('', summary, names, source), names)
    return list(dict.fromkeys(found))


# ── Comptage (détecteur d'événements) ─────────────────────────────────────────────────────────────────────────────────

def _utc(dt) -> Optional[datetime]:
    if not isinstance(dt, datetime):
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def tally(articles: Iterable[dict], names: Optional[Dict[str, str]] = None) -> Dict[tuple, Dict[str, int]]:
    """{('h', AAAAMMJJHH) | ('d', AAAAMMJJ): {pays: articles, '_articles': articles lus}}. Un article sans date d'entrée
    n'est pas compté (aucune heure inventée)."""
    out: Dict[tuple, Dict[str, int]] = {}
    for art in articles:
        at = _utc(art.get('created_at'))
        if at is None:
            continue
        ccs = countries_in(art.get('title') or '', art.get('summary') or '', names, art.get('source_name'))
        for bucket in (('h', at.strftime('%Y%m%d%H')), ('d', at.strftime('%Y%m%d'))):
            counts = out.setdefault(bucket, {})
            counts[COUNTED] = counts.get(COUNTED, 0) + 1
            for cc in ccs:
                counts[cc] = counts.get(cc, 0) + 1
    return out


def count(rc, articles: Iterable[dict], names: Optional[Dict[str, str]] = None) -> dict:
    """Ajoute les articles aux seaux horaires et quotidiens. À n'appeler qu'une fois par article : le détecteur l'appelle
    après avoir avancé son curseur."""
    buckets = tally(articles, names)
    if not buckets:
        return {'success': True, 'buckets': 0, 'articles': 0}
    try:
        pipe = rc.pipeline()
        for (kind, stamp), counts in buckets.items():
            key = (HOUR_KEY if kind == 'h' else DAY_KEY).format(stamp)
            for field, n in counts.items():
                pipe.hincrby(key, field, n)
            pipe.expire(key, HOUR_TTL if kind == 'h' else DAY_TTL)
        pipe.execute()
    except Exception as e:
        logger.warning('[COUNTRY_PRESS] comptage non enregistré : %s', e)
        return {'success': False, 'reason': str(e)}
    read = sum(c[COUNTED] for (kind, _), c in buckets.items() if kind == 'd')
    return {'success': True, 'buckets': len(buckets), 'articles': read}


# ── Lecture (scan du Trade-Bot, commune aux deux moteurs) ─────────────────────────────────────────────────────────────

def _decode(x):
    return x.decode() if isinstance(x, bytes) else x


def _int_map(raw) -> Optional[Dict[str, int]]:
    """Seau lu, ou None s'il n'a pas été compté."""
    m = {}
    for k, v in (raw or {}).items():
        try:
            m[_decode(k)] = int(_decode(v))
        except (TypeError, ValueError):
            continue
    return m if COUNTED in m else None


def assess(hours: List[Optional[Dict[str, int]]], days: List[Optional[Dict[str, int]]], country: str) -> Optional[dict]:
    """Lecture d'un pays à partir des seaux des 24 dernières heures et des jours précédents (None : non comptés).

    La flambée se mesure sur la **part** du pays dans les articles lus, pas sur leur nombre : le volume total varie de 1
    à 6 d'un jour à l'autre (3 266 à 19 002 articles sur les 28 jours rattrapés le 28/10/2026), et un afflux général
    ferait sinon flamber tous les pays à la fois."""
    counted_h = [h for h in hours if h is not None]
    if not counted_h:
        return None
    articles = sum(h.get(country, 0) for h in counted_h)   # pays absent d'un seau compté : zéro article, vraie mesure
    read = sum(h[COUNTED] for h in counted_h)
    share = articles / read if read else None
    counted_d = [d for d in days if d is not None and d[COUNTED] > 0]
    enough = len(counted_d) >= MIN_DAYS
    baseline = median(d.get(country, 0) for d in counted_d) if enough else None
    base_share = median(d.get(country, 0) / d[COUNTED] for d in counted_d) if enough else None
    ratio = round(share / base_share, 2) if share is not None and base_share else None
    if base_share is None or len(counted_h) < MIN_HOURS:
        surge = None                    # médiane propre pas encore mesurée, ou fenêtre trop courte : inconnu, pas « non »
    else:
        surge = articles >= MIN_ARTICLES and (base_share == 0 or share >= RATIO * base_share)
    return {'articles_24h': articles, 'read_24h': read, 'share': round(share, 5) if share is not None else None,
            'hours_counted': len(counted_h), 'window_complete': len(counted_h) == WINDOW_H,
            'baseline_daily': baseline, 'baseline_share': round(base_share, 5) if base_share is not None else None,
            'days_counted': len(counted_d), 'ratio': ratio, 'surge': surge}


def reading(rc, countries: Iterable[str], now: Optional[datetime] = None) -> dict:
    """{'status': 'measured' | 'absent', 'reason', 'at', 'countries': {pays: lecture | None}}."""
    now = _utc(now) or datetime.now(timezone.utc)
    countries = sorted({str(c).upper() for c in countries if c})
    out = {'status': 'absent', 'reason': None, 'at': now.isoformat(), 'countries': {}}
    if rc is None:
        out['reason'] = 'redis indisponible'
        return out
    hour_keys = [HOUR_KEY.format((now - timedelta(hours=k)).strftime('%Y%m%d%H')) for k in range(WINDOW_H)]
    today = now.date()
    day_keys = [DAY_KEY.format((today - timedelta(days=k)).strftime('%Y%m%d')) for k in range(1, BASELINE_DAYS + 1)]
    try:
        pipe = rc.pipeline()
        for key in hour_keys + day_keys:
            pipe.hgetall(key)
        raw = pipe.execute()
    except Exception as e:
        out['reason'] = f'lecture impossible : {e}'
        return out
    hours = [_int_map(r) for r in raw[:WINDOW_H]]
    days = [_int_map(r) for r in raw[WINDOW_H:]]
    if not any(h is not None for h in hours):
        out['reason'] = 'aucune heure comptée dans les 24 dernières heures (détecteur arrêté ou non déployé)'
        return out
    out['status'] = 'measured'
    out['countries'] = {cc: assess(hours, days, cc) for cc in countries}
    return out


def surges_for(read: dict, exposure: Iterable[str]) -> List[dict]:
    """Flambées des pays d'exposition d'un actif, dans l'ordre de son exposition."""
    if not isinstance(read, dict) or read.get('status') != 'measured':
        return []
    out = []
    for cc in exposure or []:
        r = (read.get('countries') or {}).get(str(cc).upper())
        if r and r.get('surge'):
            out.append({'country': str(cc).upper(), 'articles': r['articles_24h'], 'baseline': r['baseline_daily'],
                        'ratio': r['ratio']})
    return out


# ── Rattrapage des jours passés ───────────────────────────────────────────────────────────────────────────────────────

def backfill(rc, days: int = BASELINE_DAYS, now: Optional[datetime] = None, fetch=None) -> dict:
    """Compte les jours passés (avant aujourd'hui, UTC) que le détecteur n'a pas comptés, depuis la table des articles.
    Un jour déjà compté n'est jamais réécrit. `fetch(jour)` rend les articles entrés ce jour-là (doublure en test)."""
    now = _utc(now) or datetime.now(timezone.utc)
    fetch = fetch or _fetch_day
    done, skipped = [], []
    for k in range(1, days + 1):
        day = now.date() - timedelta(days=k)
        key = DAY_KEY.format(day.strftime('%Y%m%d'))
        if _int_map(rc.hgetall(key)) is not None:
            skipped.append(day.isoformat())
            continue
        arts = fetch(day)
        if arts is None:
            return {'success': False, 'reason': f'articles du {day.isoformat()} illisibles', 'done': done,
                    'skipped': skipped}
        counts = tally(arts).get(('d', day.strftime('%Y%m%d')))
        if not counts:
            continue                                       # aucun article ce jour-là : jour non compté, pas zéro
        rc.hset(key, mapping=counts)
        rc.expire(key, DAY_TTL)
        done.append({'day': day.isoformat(), 'articles': counts[COUNTED]})
    return {'success': True, 'done': done, 'skipped': skipped}


def _fetch_day(day) -> Optional[list]:
    import os
    db_url = os.environ.get('DATABASE_URL', '')
    if not db_url:
        try:
            from dotenv import load_dotenv
            load_dotenv()
            db_url = os.environ.get('DATABASE_URL', '')
        except ImportError:
            pass
    if 'postgresql' not in db_url:
        return None
    try:
        import psycopg2
        import psycopg2.extras
        conn = psycopg2.connect(db_url, connect_timeout=5)
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute("""
                SELECT title, LEFT(content, 600) AS summary, feed_url AS source_name, created_at
                FROM articles
                WHERE created_at >= %s AND created_at < %s AND title IS NOT NULL
            """, (day.isoformat(), (day + timedelta(days=1)).isoformat()))
            rows = cur.fetchall()
        conn.close()
        return list(rows)
    except Exception as e:
        logger.warning('[COUNTRY_PRESS] articles du %s : %s', day, e)
        return None


def main(argv=None) -> int:
    import argparse
    import json
    parser = argparse.ArgumentParser(description='Presse des pays : rattrapage et lecture')
    parser.add_argument('--backfill', type=int, metavar='JOURS', help='compter les jours passés non comptés')
    parser.add_argument('--show', nargs='*', metavar='PAYS', help='lecture des pays donnés (codes ISO)')
    args = parser.parse_args(argv)
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    from Flask.utils.redis_cache import redis_conn
    rc = redis_conn()
    if rc is None:
        print('Redis indisponible')
        return 1
    if args.backfill:
        print(json.dumps(backfill(rc, args.backfill), ensure_ascii=False, indent=1))
    if args.show is not None:
        print(json.dumps(reading(rc, args.show or ['BR', 'FR', 'US']), ensure_ascii=False, indent=1))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
