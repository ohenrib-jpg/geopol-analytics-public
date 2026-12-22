"""
Tache Celery — Oil Refining Crack Spread 3-2-1
Calcule la marge de raffinage a partir des series FRED/EIA.

Formule Crack 3-2-1 :
  crack = (2 * gasoline_gal + 1 * heating_oil_gal) * 42 / 3 - crude_bbl
  (42 gallons par baril, ratio 3-2-1 : 3 barils brut → 2 essence + 1 distillat)

Sources FRED :
  - DCOILWTICO  : WTI Cushing spot ($/bbl, daily)
  - DCOILBRENTEU : Brent Europe spot ($/bbl, daily)
  - DGASNYH     : NY Harbor conventional gasoline regular ($/gal, daily)
  - DHOILNYH    : NY Harbor No.2 heating oil ($/gal, daily, proxy distillat)
"""

import json
import logging
from datetime import datetime, timedelta
from functools import wraps
from Flask.celery_app import celery_app
from Flask.utils.redis_cache import redis_set, redis_get, redis_conn

logger = logging.getLogger(__name__)


def _task_dedup(lock_ttl=300):
    """Skip si une instance identique est deja en cours."""
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            lock_key = f"celery:lock:{fn.__name__}"
            _redis = None
            acquired = True
            try:
                _redis = redis_conn()
                if _redis:
                    acquired = _redis.set(lock_key, '1', nx=True, ex=lock_ttl)
                    if not acquired:
                        return {'success': True, 'skipped': True}
            except Exception:
                acquired = True
            try:
                return fn(*args, **kwargs)
            finally:
                if _redis and acquired:
                    try:
                        _redis.delete(lock_key)
                    except Exception:
                        pass
        return wrapper
    return decorator


# Series FRED requises
FRED_SERIES = {
    'wti': 'DCOILWTICO',
    'brent': 'DCOILBRENTEU',
    'gasoline': 'DGASNYH',
    'heating_oil': 'DHOILNYH',
}


def _fetch_fred_series(fred, series_id, limit=120):
    """Fetch une serie FRED, retourne liste de {date, value}."""
    try:
        result = fred.get_series(series_id, limit=limit)
        if result and result.get('observations'):
            return [
                {'date': o['date'], 'value': o['value']}
                for o in result['observations']
                if o.get('value') is not None
            ]
    except Exception as e:
        logger.warning("[REFINING] FRED %s: %s", series_id, e)
    return []


def _compute_crack_321(gasoline_gal, heating_oil_gal, crude_bbl):
    """Calcule le crack spread 3-2-1 en $/baril.
    (2*essence + 1*fioul) * 42 / 3 - brut"""
    if gasoline_gal is None or heating_oil_gal is None or crude_bbl is None:
        return None
    return (2 * gasoline_gal + 1 * heating_oil_gal) * 42 / 3 - crude_bbl


def _align_series(series_dict):
    """Aligne les series par date. Retourne liste de dicts {date, wti, brent, gasoline, heating_oil}."""
    # Collecter toutes les dates presentes dans toutes les series
    by_date = {}
    for key, series in series_dict.items():
        for point in series:
            d = point['date']
            if d not in by_date:
                by_date[d] = {}
            by_date[d][key] = point['value']

    # Ne garder que les dates avec au moins brut + essence + fioul
    aligned = []
    for d in sorted(by_date.keys()):
        row = by_date[d]
        if 'gasoline' in row and 'heating_oil' in row and ('wti' in row or 'brent' in row):
            aligned.append({'date': d, **row})
    return aligned


def _interpret_crack(crack_val):
    """Interprete la marge de raffinage."""
    if crack_val is None:
        return 'N/A', '#64748b', ''
    if crack_val >= 35:
        return 'MARGE EXCEPTIONNELLE', '#22c55e', 'Marges de crise — tensions supply ou demande forte'
    elif crack_val >= 25:
        return 'MARGE ELEVEE', '#4ade80', 'Capacites sous pression ou demande saisonniere'
    elif crack_val >= 15:
        return 'MARGE NORMALE', '#4aa3ff', 'Equilibre offre/demande produits raffines'
    elif crack_val >= 8:
        return 'MARGE COMPRESSEE', '#eab308', 'Surcapacite ou demande faible'
    else:
        return 'MARGE CRITIQUE', '#ef4444', 'Risque de fermeture de raffineries'


@celery_app.task(name='geopol.refining.compute_crack_spread',
                 soft_time_limit=240, time_limit=300)
@_task_dedup(lock_ttl=180)
def compute_crack_spread():
    """Calcule le crack spread 3-2-1 WTI et Brent, stocke dans Redis."""
    try:
        from Flask.modules.economic.connectors.fred import FREDConnector
        import os

        api_key = os.getenv('FRED_API_KEY') or os.getenv('FRED_API_KEY_INVESTO')
        if not api_key:
            logger.error("[REFINING] Pas de FRED_API_KEY")
            return {'success': False, 'error': 'no FRED key'}

        fred = FREDConnector({'api_key': api_key})

        # 1. Fetch toutes les series
        raw = {}
        for key, sid in FRED_SERIES.items():
            data = _fetch_fred_series(fred, sid, limit=120)
            raw[key] = data
            logger.info("[REFINING] %s (%s): %d points", key, sid, len(data))

        if not raw.get('gasoline') or not raw.get('heating_oil'):
            logger.error("[REFINING] Series produits manquantes")
            return {'success': False, 'error': 'missing product series'}

        # 2. Aligner par date
        aligned = _align_series(raw)
        if not aligned:
            logger.error("[REFINING] Aucune date alignee")
            return {'success': False, 'error': 'no aligned dates'}

        logger.info("[REFINING] %d dates alignees", len(aligned))

        # 3. Calculer crack spreads
        for row in aligned:
            row['crack_wti'] = _compute_crack_321(
                row.get('gasoline'), row.get('heating_oil'), row.get('wti')
            )
            row['crack_brent'] = _compute_crack_321(
                row.get('gasoline'), row.get('heating_oil'), row.get('brent')
            )
            # Composantes en $/bbl pour comparaison
            if row.get('gasoline') is not None:
                row['gasoline_bbl'] = round(row['gasoline'] * 42, 2)
            if row.get('heating_oil') is not None:
                row['heating_oil_bbl'] = round(row['heating_oil'] * 42, 2)

        latest = aligned[-1]
        crack_wti = latest.get('crack_wti')
        crack_brent = latest.get('crack_brent')

        level_wti, color_wti, note_wti = _interpret_crack(crack_wti)
        level_brent, color_brent, note_brent = _interpret_crack(crack_brent)

        # 4. Stats historiques pour contexte : 90 jours calendaires avant le dernier point
        # (les 120 observations FRED couvrent ~6 mois de séances)
        try:
            _cutoff = (datetime.strptime(latest['date'], '%Y-%m-%d') - timedelta(days=90)).strftime('%Y-%m-%d')
        except (KeyError, ValueError):
            _cutoff = ''
        window = [r for r in aligned if r.get('date', '') >= _cutoff]
        cracks_wti = [r['crack_wti'] for r in window if r.get('crack_wti') is not None]
        cracks_brent = [r['crack_brent'] for r in window if r.get('crack_brent') is not None]

        stats = {}
        if cracks_wti:
            stats['wti'] = {
                'current': round(crack_wti, 2) if crack_wti is not None else None,
                'avg_90d': round(sum(cracks_wti) / len(cracks_wti), 2),
                'min_90d': round(min(cracks_wti), 2),
                'max_90d': round(max(cracks_wti), 2),
            }
        if cracks_brent:
            stats['brent'] = {
                'current': round(crack_brent, 2) if crack_brent is not None else None,
                'avg_90d': round(sum(cracks_brent) / len(cracks_brent), 2),
                'min_90d': round(min(cracks_brent), 2),
                'max_90d': round(max(cracks_brent), 2),
            }

        # 5. Composantes detaillees du dernier point
        components = {
            'wti_price': {'value': latest.get('wti'), 'unit': '$/bbl', 'label': 'WTI Cushing'},
            'brent_price': {'value': latest.get('brent'), 'unit': '$/bbl', 'label': 'Brent Europe'},
            'gasoline_price': {
                'value': latest.get('gasoline'),
                'value_bbl': latest.get('gasoline_bbl'),
                'unit': '$/gal ($/bbl)',
                'label': 'Essence NY Harbor',
            },
            'heating_oil_price': {
                'value': latest.get('heating_oil'),
                'value_bbl': latest.get('heating_oil_bbl'),
                'unit': '$/gal ($/bbl)',
                'label': 'Fioul domestique n°2',
            },
        }

        # 6. Construire l'overview
        overview = {
            'crack_wti': round(crack_wti, 2) if crack_wti is not None else None,
            'crack_brent': round(crack_brent, 2) if crack_brent is not None else None,
            'level_wti': level_wti,
            'level_brent': level_brent,
            'color_wti': color_wti,
            'color_brent': color_brent,
            'note_wti': note_wti,
            'note_brent': note_brent,
            'components': components,
            'stats': stats,
            'date': latest.get('date'),
            'computed_at': datetime.utcnow().isoformat() + 'Z',
            'data_points': len(aligned),
        }

        _redis = redis_conn()
        if _redis:
            _redis.setex('oil:refining:overview',
                         10800,  # 3h
                         json.dumps(overview))

            # Historique pour chart (dernier 90 jours)
            history = []
            for row in aligned[-90:]:
                history.append({
                    'date': row['date'],
                    'wti': round(row['wti'], 2) if row.get('wti') else None,
                    'brent': round(row['brent'], 2) if row.get('brent') else None,
                    'gasoline_bbl': row.get('gasoline_bbl'),
                    'heating_oil_bbl': row.get('heating_oil_bbl'),
                    'crack_wti': round(row['crack_wti'], 2) if row.get('crack_wti') is not None else None,
                    'crack_brent': round(row['crack_brent'], 2) if row.get('crack_brent') is not None else None,
                })
            _redis.setex('oil:refining:history',
                         10800,
                         json.dumps(history))

            logger.info("[REFINING] Cache OK — WTI crack=%.2f, Brent crack=%.2f, %d points",
                        crack_wti or 0, crack_brent or 0, len(history))

        return {
            'success': True,
            'crack_wti': overview['crack_wti'],
            'crack_brent': overview['crack_brent'],
            'data_points': len(aligned),
        }

    except Exception as e:
        logger.error("[REFINING] compute_crack_spread: %s", e, exc_info=True)
        return {'success': False, 'error': str(e)}


# ============================================================================
# TACHE 2 — Scrape liste raffineries + matching RSS
# ============================================================================

@celery_app.task(name='geopol.refining.scrape_refineries',
                 soft_time_limit=540, time_limit=600)
@_task_dedup(lock_ttl=300)
def scrape_refineries_task():
    """Scrape la liste mondiale des raffineries et cherche des evenements RSS."""
    try:
        from Flask.modules.economic.connectors.refinery_scraper import (
            scrape_refineries, get_refineries_geojson, get_summary_by_region
        )

        refineries = scrape_refineries(timeout=30)
        if not refineries:
            return {'success': False, 'error': 'scraping failed'}

        summary = get_summary_by_region(refineries)
        geojson = get_refineries_geojson(refineries)

        # Matching RSS : chercher les noms de raffineries dans les articles recents
        events = _match_refinery_rss(refineries)

        _redis = redis_conn()
        if _redis:
            _redis.setex('oil:refineries:list',
                         604800,  # 7 jours
                         json.dumps(refineries))
            _redis.setex('oil:refineries:geojson',
                         604800,
                         json.dumps(geojson))
            _redis.setex('oil:refineries:summary',
                         604800,
                         json.dumps(summary))
            _redis.setex('oil:refineries:events',
                         10800,  # 3h
                         json.dumps(events))

        logger.info("[REFINERY] Scrape OK: %d refineries, %d geoloc, %d events RSS",
                    len(refineries),
                    len(geojson.get('features', [])),
                    len(events))

        return {
            'success': True,
            'refineries': len(refineries),
            'geolocated': len(geojson.get('features', [])),
            'events': len(events),
            'regions': len(summary),
        }

    except Exception as e:
        logger.error("[REFINERY] scrape_refineries: %s", e, exc_info=True)
        return {'success': False, 'error': str(e)}


def _match_refinery_rss(refineries):
    """Cherche les noms de raffineries dans les articles RSS recents.
    Retourne les evenements pouvant impacter la production."""
    import re

    events = []

    # Construire un index de noms pour la recherche
    # Noms normalises -> info raffinerie
    name_index = {}
    for ref in refineries:
        # Nom complet
        name = ref['name'].lower()
        name_index[name] = ref
        # Nom sans "refinery"
        short = re.sub(r'\s*(refinery|refining)\s*', '', name, flags=re.IGNORECASE).strip()
        if len(short) > 4:
            name_index[short] = ref

    # Ajouter les principaux operateurs
    operators = set()
    for ref in refineries:
        op = ref.get('operator', '').strip()
        if op and len(op) > 3:
            operators.add(op.lower())

    _redis = redis_conn()
    if not _redis:
        return events

    # Lire les articles RSS recents (derniere heure/jour)
    articles = []
    try:
        import psycopg2
        import os
        db_url = os.getenv('DATABASE_URL')
        if db_url:
            conn = psycopg2.connect(db_url)
            cur = conn.cursor()
            cur.execute("""
                SELECT title, link, source, published_at, summary
                FROM articles
                WHERE published_at > NOW() - INTERVAL '3 days'
                ORDER BY published_at DESC
                LIMIT 500
            """)
            for row in cur.fetchall():
                articles.append({
                    'title': row[0] or '',
                    'link': row[1] or '',
                    'source': row[2] or '',
                    'date': str(row[3]) if row[3] else '',
                    'summary': row[4] or '',
                })
            cur.close()
            conn.close()
    except Exception as e:
        logger.debug("[REFINERY] DB articles: %s", e)

    # Fallback: lire depuis Redis si pas de DB
    if not articles:
        try:
            raw = _redis.get('rss:latest_articles')
            if raw:
                articles = json.loads(raw)
                if isinstance(articles, dict):
                    articles = articles.get('articles', [])
        except Exception:
            pass

    # Mots-cles d'impact sur la production
    IMPACT_KEYWORDS = [
        'shutdown', 'outage', 'fire', 'explosion', 'strike', 'maintenance',
        'turnaround', 'closure', 'restart', 'capacity', 'production cut',
        'disruption', 'damage', 'flood', 'hurricane', 'sanction',
        'embargo', 'attack', 'drone', 'missile', 'sabotage',
        'incendie', 'fermeture', 'arret', 'greve', 'maintenance',
        'panne', 'explosion', 'inondation', 'ouragan',
    ]

    for article in articles:
        text = (article.get('title', '') + ' ' + article.get('summary', '')).lower()

        # Chercher des noms de raffineries
        matched_refs = []
        for name, ref in name_index.items():
            if name in text:
                matched_refs.append(ref)

        if not matched_refs:
            continue

        # Verifier si l'article contient des mots-cles d'impact
        has_impact = any(kw in text for kw in IMPACT_KEYWORDS)

        for ref in matched_refs:
            events.append({
                'refinery': ref['name'],
                'operator': ref.get('operator', ''),
                'country': ref.get('country', ''),
                'region': ref.get('region', ''),
                'capacity_bpd': ref.get('capacity_bpd'),
                'article_title': article.get('title', ''),
                'article_link': article.get('link', ''),
                'article_source': article.get('source', ''),
                'article_date': article.get('date', ''),
                'has_impact': has_impact,
                'lat': ref.get('lat'),
                'lon': ref.get('lon'),
            })

    # Dedup par (refinery, article_link)
    seen = set()
    unique_events = []
    for ev in events:
        key = (ev['refinery'], ev.get('article_link', ''))
        if key not in seen:
            seen.add(key)
            unique_events.append(ev)

    # Trier par impact puis date
    unique_events.sort(key=lambda e: (not e.get('has_impact', False), e.get('article_date', '')),
                       reverse=True)

    return unique_events[:50]
