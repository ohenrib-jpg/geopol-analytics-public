"""Pipeline OSoME : suivi d'avancement de l'analyse, rattrapage et transparence.

Pourquoi ce module. L'analyse de propagation suivait son avancement par la *date de publication*
du dernier post analysé (`WHERE pub_date > suivi`). Un post inséré après coup avec une date de
publication plus ancienne n'était donc **jamais** analysé : les 55 000 posts récupérés par script
après la panne de septembre (aucune cascade du 4 au 9) en sont l'exemple, mais tout post en retard
d'une source intermittente subissait le même sort. Ici :

  * le suivi porte sur la date d'**insertion** (`created_at`, avec l'id pour départager les posts
    insérés dans la même transaction) : tout nouveau post est analysé, quelle que soit sa date de
    publication ;
  * il est enregistré **en base** (table `osome_pipeline_state`), consultable en SQL, et avancé
    tous les 100 posts : un arrêt brutal du worker ne rejoue plus le même lot ;
  * un rattrapage par dates (`backfill`) analyse une période donnée, avec une simulation d'abord ;
  * `pipeline_status` et `daily_coverage` donnent à la page l'état réel (collecte, analyse, retard,
    jours sans analyse, limites du système), sans valeur écrite en dur.

Convention : toutes les dates sont en UTC sans fuseau (voir `article_dates.py`). Le SQL utilise les
placeholders `?` du dépôt (PostgreSQL et SQLite).
"""

import json
import logging
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

STATE_TABLE = 'osome_pipeline_state'
CURSOR_KEY = 'analysis_cursor'
LAST_ANALYSIS_KEY = 'last_analysis'
LAST_FETCH_KEY = 'last_fetch'
BACKFILLS_KEY = 'backfills'

SAVE_EVERY = 100                  # le curseur est enregistré tous les N posts analysés
BOOTSTRAP_MAX_BACKLOG_DAYS = 7    # au premier passage, on ne remonte pas au-delà
# Seuils d'alerte de l'état du pipeline
COLLECTION_STALE_HOURS = 6        # la collecte tourne toutes les 4 h
ANALYSIS_STALE_HOURS = 8
BACKLOG_WARN_POSTS = 5000
GAP_MIN_POSTS = 500               # un jour avec au moins N posts et aucune propagation est signalé

_state_table_ready = False


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def to_dt(value: Any) -> Optional[datetime]:
    """datetime depuis une valeur de base (datetime ou texte ISO), sinon None."""
    if value is None or value == '':
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=None) if value.tzinfo else value
    try:
        dt = datetime.fromisoformat(str(value).replace('Z', '+00:00').replace(' ', 'T', 1))
        return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt
    except ValueError:
        return None


def iso(value: Any) -> Optional[str]:
    dt = to_dt(value)
    return dt.isoformat() if dt else None


# ── État persistant (table clé/valeur JSON) ──────────────────────────────────

def ensure_state_table(db_manager) -> None:
    global _state_table_ready
    if _state_table_ready:
        return
    conn = db_manager.get_connection()
    try:
        conn.cursor().execute(
            f"CREATE TABLE IF NOT EXISTS {STATE_TABLE} "
            "(key TEXT PRIMARY KEY, value TEXT, updated_at TIMESTAMP)")
        conn.commit()
        _state_table_ready = True
    finally:
        conn.close()


def get_state(db_manager, key: str, default: Any = None) -> Any:
    try:
        ensure_state_table(db_manager)
        conn = db_manager.get_connection()
        try:
            cur = conn.cursor()
            cur.execute(f"SELECT value FROM {STATE_TABLE} WHERE key = ?", (key,))
            row = cur.fetchone()
        finally:
            conn.close()
        return json.loads(row[0]) if row and row[0] else default
    except Exception as e:
        logger.warning("[OSOME-PIPELINE] lecture de l'état '%s' : %s", key, e)
        return default


def set_state(db_manager, key: str, value: Any) -> None:
    ensure_state_table(db_manager)
    conn = db_manager.get_connection()
    try:
        conn.cursor().execute(
            f"INSERT INTO {STATE_TABLE} (key, value, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = EXCLUDED.updated_at",
            (key, json.dumps(value, default=str), utc_now()))
        conn.commit()
    finally:
        conn.close()


def record_fetch(db_manager, fetched: int, saved: int, trigger: str = 'beat') -> None:
    """Appelé par la tâche de collecte après l'enregistrement des posts."""
    try:
        set_state(db_manager, LAST_FETCH_KEY, {
            'finished_at': utc_now().isoformat(), 'fetched': int(fetched), 'saved': int(saved), 'trigger': trigger})
    except Exception as e:
        logger.warning("[OSOME-PIPELINE] état de collecte non enregistré : %s", e)


@contextmanager
def exclusive_run(redis_client, name: str, ttl: int = 2700):
    """Verrou Redis : une seule analyse (ou un seul rattrapage) à la fois, sinon deux passages
    traiteraient les mêmes posts et se disputeraient le curseur. Rend True si le verrou est pris.
    Sans Redis, on laisse passer (le verrou est un confort, pas une condition de justesse : une
    propagation déjà enregistrée n'est jamais dupliquée)."""
    if redis_client is None:
        yield True
        return
    token = uuid.uuid4().hex
    try:
        got = bool(redis_client.set(name, token, nx=True, ex=int(ttl)))
    except Exception as e:
        logger.warning("[OSOME-PIPELINE] verrou '%s' indisponible : %s", name, e)
        yield True
        return
    try:
        yield got
    finally:
        if got:
            try:
                held = redis_client.get(name)
                if held in (token, token.encode()):
                    redis_client.delete(name)
            except Exception:
                pass


# ── Curseur d'analyse ────────────────────────────────────────────────────────

def bootstrap_cursor(db_manager, legacy_watermark: Optional[datetime] = None,
                     now: Optional[datetime] = None) -> Dict[str, Any]:
    """Curseur de départ, calculé une seule fois (puis consigné dans l'état avec son origine).

    Avec l'ancien suivi (date de publication du dernier post analysé), on reprend à l'insertion
    du premier post publié après lui : le retard éventuel est rattrapé ; au plus
    `BOOTSTRAP_MAX_BACKLOG_DAYS` jours en arrière. Sans ancien suivi : les dernières 24 h.
    """
    now = now or utc_now()
    floor = now - timedelta(days=BOOTSTRAP_MAX_BACKLOG_DAYS)
    origin = 'sans_ancien_suivi'
    start = now - timedelta(hours=24)
    if legacy_watermark is not None:
        conn = db_manager.get_connection()
        try:
            cur = conn.cursor()
            cur.execute("SELECT MIN(created_at) FROM social_posts WHERE pub_date > ?", (legacy_watermark,))
            first = to_dt(cur.fetchone()[0])
        finally:
            conn.close()
        origin = 'ancien_suivi_%s' % legacy_watermark.isoformat()
        # Aucun post plus récent que l'ancien suivi : rien n'est en attente (marge de 10 min pour les
        # transactions encore ouvertes)
        start = max(first, floor) if first else now - timedelta(minutes=10)
    return {'created_at': start.isoformat(), 'id': '', 'bootstrap': origin, 'bootstrapped_at': now.isoformat()}


def get_cursor(db_manager, legacy_watermark: Optional[datetime] = None) -> Dict[str, Any]:
    cursor = get_state(db_manager, CURSOR_KEY)
    if cursor and cursor.get('created_at') is not None:
        return cursor
    cursor = bootstrap_cursor(db_manager, legacy_watermark)
    set_state(db_manager, CURSOR_KEY, cursor)
    logger.warning("[OSOME-PIPELINE] Curseur d'analyse initialisé : %s", cursor)
    return cursor


_POST_COLUMNS = ("id, title, content, pub_date, source, source_type, author, "
                 "sentiment_score, engagement, created_at")


def _post_from_row(row) -> Dict[str, Any]:
    return {'id': row[0], 'title': row[1], 'content': row[2], 'pub_date': row[3], 'source': row[4],
            'source_type': row[5], 'author': row[6], 'sentiment_score': row[7], 'engagement': row[8],
            'created_at': row[9]}


# `created_at` est l'heure de DÉBUT de la transaction d'insertion (NOW() de PostgreSQL). Un lot de posts enregistré par
# une transaction longue peut donc valider après qu'une analyse a dépassé sa date : le curseur l'aurait sauté pour
# toujours. Une insertion n'est analysée qu'une fois plus vieille que ce délai (audit OSoME, C20).
SETTLE_SECONDS = 120


def fetch_pending_batch(db_manager, cursor: Dict[str, Any], limit: int) -> List[Dict[str, Any]]:
    """Posts insérés après le curseur (et depuis plus de SETTLE_SECONDS), dans l'ordre d'insertion."""
    conn = db_manager.get_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            f"SELECT {_POST_COLUMNS} FROM social_posts "
            "WHERE (created_at, id) > (?, ?) AND created_at <= ? ORDER BY created_at, id LIMIT ?",
            (to_dt(cursor['created_at']), cursor.get('id') or '', utc_now() - timedelta(seconds=SETTLE_SECONDS), int(limit)))
        return [_post_from_row(r) for r in cur.fetchall()]
    finally:
        conn.close()


def count_pending(db_manager, cursor: Dict[str, Any]) -> int:
    conn = db_manager.get_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM social_posts WHERE (created_at, id) > (?, ?)",
                    (to_dt(cursor['created_at']), cursor.get('id') or ''))
        return int(cur.fetchone()[0])
    finally:
        conn.close()


def _is_time_limit(exc: BaseException) -> bool:
    """Les limites de temps de Celery ne doivent jamais être avalées par un `except Exception`."""
    return type(exc).__name__ in ('SoftTimeLimitExceeded', 'TimeLimitExceeded')


def invalidate_network_cache(saved: int) -> None:
    """Fin d'analyse : si des propagations ont été enregistrées, les réponses du réseau en cache sont périmées (osome_cache.py)."""
    if not saved:
        return
    try:
        try:
            from Flask import osome_cache
        except ImportError:
            import osome_cache
        osome_cache.bump_version()
    except Exception as e:
        logger.debug("[OSOME-PIPELINE] cache du réseau non invalidé : %s", e)


def _open_index(detector):
    """Index de candidats du détecteur (mode 'window'), ou None : mode 'recent', détecteur sans index, ou échec."""
    make = getattr(detector, 'new_candidate_index', None)
    if make is None:
        return None
    try:
        return make()
    except Exception as e:
        logger.warning("[OSOME-PIPELINE] index de candidats indisponible, méthode d'origine utilisée : %s", e)
        return None


def _prepare_index(index, posts):
    """Prépare l'index pour un lot. En cas d'échec, le lot est analysé par la méthode d'origine (None)."""
    if index is None:
        return None
    try:
        index.prepare(posts)
        return index
    except Exception as e:
        if _is_time_limit(e):
            raise
        logger.warning("[OSOME-PIPELINE] index de candidats non préparé, lot analysé par la méthode d'origine : %s", e)
        return None


def _analyze_post(detector, post: Dict[str, Any], rss_themes, stats: Dict[str, Any], save: bool = True,
                  index=None) -> bool:
    """Analyse un post. Renvoie True si une propagation est détectée."""
    try:
        kwargs = {'rss_themes': rss_themes}
        if index is not None:
            kwargs['index'] = index
        prop = detector.detect_propagation_chain(post, **kwargs)
        if prop:
            stats['detected'] += 1
            if save and detector.save_propagation(prop):
                stats['saved'] += 1
            return True
    except Exception as e:                      # une erreur sur un post n'arrête pas le lot
        if _is_time_limit(e):
            raise
        stats['errors'] += 1
        logger.warning("[OSOME-PIPELINE] post %s : %s", post.get('id'), e)
    return False


def run_incremental(detector, db_manager, batch_size: int = 500, max_seconds: float = 1500,
                    max_posts: Optional[int] = None, trigger: str = 'beat',
                    legacy_watermark: Optional[datetime] = None) -> Dict[str, Any]:
    """Analyse les posts insérés depuis le dernier passage, par lots, jusqu'au bout ou jusqu'à
    épuisement du budget de temps. Le curseur est enregistré en base tous les `SAVE_EVERY` posts."""
    started = utc_now()
    t0 = time.monotonic()
    stats = {'posts': 0, 'detected': 0, 'saved': 0, 'errors': 0}
    cursor = get_cursor(db_manager, legacy_watermark)
    rss_themes = detector._load_rss_themes() if hasattr(detector, '_load_rss_themes') else {}
    caught_up = out_of_time = False
    index = _open_index(detector)

    while True:
        if max_posts is not None and stats['posts'] >= max_posts:
            break
        batch = fetch_pending_batch(db_manager, cursor, batch_size)
        if not batch:
            caught_up = True
            break
        if index is None:
            for post in batch:
                if time.monotonic() - t0 > max_seconds:
                    out_of_time = True
                    break
                _analyze_post(detector, post, rss_themes, stats)
                stats['posts'] += 1
                cursor = dict(cursor, created_at=iso(post['created_at']), id=post['id'])
                if stats['posts'] % SAVE_EVERY == 0:
                    set_state(db_manager, CURSOR_KEY, cursor)
            set_state(db_manager, CURSOR_KEY, cursor)
        else:
            # Tranches de INDEX_CHUNK posts (ordre d'insertion, celui du curseur), chacune analysée par date de publication
            # croissante : l'index glisse avec la fenêtre au lieu de couvrir l'étendue du lot. Le curseur n'avance qu'à la
            # fin d'une tranche ; une tranche interrompue est reprise au passage suivant (l'enregistrement d'une propagation
            # est idempotent).
            for k in range(0, len(batch), INDEX_CHUNK):
                chunk = batch[k:k + INDEX_CHUNK]
                ordered = sorted(chunk, key=lambda p: (to_dt(p.get('pub_date')) or utc_now(), p['id']))
                chunk_index = None
                for n, post in enumerate(ordered):
                    if time.monotonic() - t0 > max_seconds:
                        out_of_time = True
                        break
                    if n % INDEX_GROUP == 0:
                        chunk_index = _prepare_index(index, ordered[n:n + INDEX_GROUP])
                    _analyze_post(detector, post, rss_themes, stats, index=chunk_index)
                    stats['posts'] += 1
                if out_of_time:
                    break
                cursor = dict(cursor, created_at=iso(chunk[-1]['created_at']), id=chunk[-1]['id'])
                set_state(db_manager, CURSOR_KEY, cursor)
        if out_of_time:
            break

    backlog = count_pending(db_manager, cursor)
    summary = {
        'started_at': started.isoformat(), 'finished_at': utc_now().isoformat(),
        'seconds': round(time.monotonic() - t0, 1), 'trigger': trigger,
        'status': 'ok' if caught_up else 'partiel', 'caught_up': caught_up and backlog == 0,
        'posts': stats['posts'], 'detected': stats['detected'], 'saved': stats['saved'],
        'errors': stats['errors'], 'backlog': backlog,
        'candidate_mode': 'window' if index is not None else 'recent',
    }
    if index is not None:
        summary['index'] = index.summary()
    set_state(db_manager, LAST_ANALYSIS_KEY, summary)
    invalidate_network_cache(stats['saved'])
    logger.info("[OSOME-PIPELINE] Analyse : %s", summary)
    return summary


# ── Rattrapage par dates de publication ──────────────────────────────────────

# Un post déjà enregistré comme nœud d'une cascade n'est pas ré-analysé : la propagation est identifiée par
# (origine, nœud), donc une nouvelle analyse qui retiendrait une autre origine ajouterait une 2e ligne
# pour le même post (deux parents) au lieu de remplacer la première.
NOT_YET_A_NODE = "NOT EXISTS (SELECT 1 FROM social_propagation sp WHERE sp.node_post_id = social_posts.id)"

INDEX_GROUP = 25                # posts préparés ensemble dans l'index (rattrapage, simulation, analyse incrémentale)
INDEX_CHUNK = 100               # analyse incrémentale avec index : posts par tranche (le curseur n'avance qu'après une tranche entière)


def _backfill_key(since: datetime, until: datetime) -> str:
    return 'backfill:%s:%s' % (since.strftime('%Y%m%d'), until.strftime('%Y%m%d'))


def backfill(detector, db_manager, since: datetime, until: datetime, dry_run: bool = True,
             batch_size: int = 500, max_seconds: float = 1500, sample: int = 30) -> Dict[str, Any]:
    """Analyse les posts **publiés** entre `since` (inclus) et `until` (exclu), quels que soient leur
    date d'insertion et le curseur : rattrape les périodes sautées (posts rejoués après une panne).

    `dry_run=True` (défaut) n'écrit rien : compte les posts, ceux déjà présents dans des cascades,
    et estime la durée et le nombre de propagations d'après un échantillon réellement analysé (sans
    enregistrer). Sinon l'analyse reprend là où elle s'est arrêtée (curseur propre à la période) ;
    `done` indique si la période est entièrement traitée (sinon relancer, ou la tâche se relance seule).
    Les posts déjà enregistrés comme nœuds d'une cascade sont ignorés (voir NOT_YET_A_NODE) : relancer la
    même période, ou une période qui chevauche une analyse antérieure, n'ajoute ni ne modifie de lien existant.
    """
    if not since < until:
        raise ValueError("'since' doit précéder 'until'")
    conn = db_manager.get_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM social_posts WHERE pub_date >= ? AND pub_date < ?", (since, until))
        total = int(cur.fetchone()[0])
        cur.execute("SELECT COUNT(*) FROM social_posts WHERE pub_date >= ? AND pub_date < ? AND " + NOT_YET_A_NODE, (since, until))
        to_analyze = int(cur.fetchone()[0])
        cur.execute("SELECT COUNT(DISTINCT node_post_id) FROM social_propagation "
                    "WHERE node_timestamp >= ? AND node_timestamp < ?", (since, until))
        already = int(cur.fetchone()[0])
    finally:
        conn.close()

    result = {'since': since.isoformat(), 'until': until.isoformat(), 'dry_run': bool(dry_run),
              'posts_in_period': total, 'posts_to_analyze': to_analyze, 'nodes_already_in_period': already}
    rss_themes = detector._load_rss_themes() if hasattr(detector, '_load_rss_themes') else {}

    if dry_run:
        conn = db_manager.get_connection()
        try:
            cur = conn.cursor()
            cur.execute(f"SELECT {_POST_COLUMNS} FROM social_posts WHERE pub_date >= ? AND pub_date < ? AND "
                        + NOT_YET_A_NODE + " ORDER BY RANDOM() LIMIT ?", (since, until, int(sample)))
            posts = [_post_from_row(r) for r in cur.fetchall()]
        finally:
            conn.close()
        stats = {'detected': 0, 'saved': 0, 'errors': 0}
        t0 = time.monotonic()
        index = _open_index(detector)
        if index is not None:
            posts.sort(key=lambda p: (to_dt(p['pub_date']) or utc_now(), p['id']))     # l'index avance avec la date : charge bornée
        for n, post in enumerate(posts):
            if index is not None and n % INDEX_GROUP == 0:
                batch_index = _prepare_index(index, posts[n:n + INDEX_GROUP])
            _analyze_post(detector, post, rss_themes, stats, save=False, index=batch_index if index is not None else None)
        per_post = (time.monotonic() - t0) / len(posts) if posts else 0.0
        result.update({
            'sample_size': len(posts), 'sample_detected': stats['detected'], 'sample_errors': stats['errors'],
            'seconds_per_post': round(per_post, 4),
            'estimated_minutes': round(per_post * to_analyze / 60, 1),
            'estimated_propagations': int(round(stats['detected'] / len(posts) * to_analyze)) if posts else 0,
            'done': False,
        })
        return result

    key = _backfill_key(since, until)
    cursor = get_state(db_manager, key) or {'pub_date': since.isoformat(), 'id': ''}
    started = utc_now()
    t0 = time.monotonic()
    stats = {'posts': 0, 'detected': 0, 'saved': 0, 'errors': 0}
    done = False
    index = _open_index(detector)
    while True:
        conn = db_manager.get_connection()
        try:
            cur = conn.cursor()
            cur.execute(f"SELECT {_POST_COLUMNS} FROM social_posts "
                        "WHERE pub_date >= ? AND pub_date < ? AND (pub_date, id) > (?, ?) AND " + NOT_YET_A_NODE +
                        " ORDER BY pub_date, id LIMIT ?",
                        (since, until, to_dt(cursor['pub_date']), cursor['id'], int(batch_size)))
            batch = [_post_from_row(r) for r in cur.fetchall()]
        finally:
            conn.close()
        if not batch:
            done = True
            break
        out_of_time = False
        batch_index = _prepare_index(index, batch)
        for post in batch:
            if time.monotonic() - t0 > max_seconds:
                out_of_time = True
                break
            _analyze_post(detector, post, rss_themes, stats, index=batch_index)
            stats['posts'] += 1
            cursor = {'pub_date': iso(post['pub_date']), 'id': post['id']}
            if stats['posts'] % SAVE_EVERY == 0:
                set_state(db_manager, key, cursor)
        set_state(db_manager, key, cursor)
        if out_of_time:
            break

    result.update({'posts': stats['posts'], 'detected': stats['detected'], 'saved': stats['saved'],
                   'errors': stats['errors'], 'done': done, 'seconds': round(time.monotonic() - t0, 1)})
    invalidate_network_cache(stats['saved'])
    history = get_state(db_manager, BACKFILLS_KEY, []) or []
    history.append({'since': result['since'], 'until': result['until'], 'started_at': started.isoformat(),
                    'finished_at': utc_now().isoformat(), 'posts': stats['posts'], 'saved': stats['saved'],
                    'errors': stats['errors'], 'done': done})
    set_state(db_manager, BACKFILLS_KEY, history[-10:])
    logger.info("[OSOME-PIPELINE] Rattrapage %s → %s : %s", since, until, result)
    return result


# ── Comparaison des deux modes de recherche de candidats (simulation, lecture seule) ──────────────────────────

SIMILARITY_BANDS = (0.35, 0.50, 0.70)        # < 0,35 : à peine au-dessus du seuil entre plateformes (0,30) ; ≥ 0,70 : quasi-copie


def _quantile(values, q):
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[min(len(ordered) - 1, int(q * len(ordered)))], 1)


def _mode_report(rows, seconds):
    """rows : une entrée par post {'matches': n, 'sim': score de la meilleure origine ou None, 'age_h': âge de cette origine}."""
    matched = [r for r in rows if r['matches']]
    ages = [r['age_h'] for r in matched if r['age_h'] is not None]
    bands = [0] * (len(SIMILARITY_BANDS) + 1)
    for r in matched:
        bands[sum(1 for edge in SIMILARITY_BANDS if r['sim'] >= edge)] += 1
    return {'posts_with_origin': len(matched), 'matches_total': sum(r['matches'] for r in rows),
            'seconds_per_post': round(seconds / len(rows), 4) if rows else 0.0,
            'origin_age_hours': {'median': _quantile(ages, 0.5), 'p90': _quantile(ages, 0.9), 'max': round(max(ages), 1) if ages else None},
            'origin_older_than_3h': sum(1 for a in ages if a > 3),
            'similarity_bands': dict(zip(['<0.35', '0.35-0.50', '0.50-0.70', '>=0.70'], bands))}


# Variantes de score évaluées par la simulation (audit OSoME, A7) : chacune écarte une source de faux rapprochements mesurée en production
SCORING_VARIANTS = (
    ('entity_word', {'ENTITY_MATCH': 'word'}),
    ('min_lexical_0.10', {'MIN_LEXICAL_OVERLAP': 0.10}),
    ('entity_word_and_min_lexical_0.10', {'ENTITY_MATCH': 'word', 'MIN_LEXICAL_OVERLAP': 0.10}),
    # deux posts sans aucun mot commun mais aux entités identiques font exactement 0,30 (poids des entités) : un seuil à 0,31 les écarte tous
    ('threshold_cross_0.31', {'THRESHOLD_CROSS_PLATFORM': 0.31}),
    ('threshold_cross_0.35', {'THRESHOLD_CROSS_PLATFORM': 0.35}),
    ('threshold_cross_0.40', {'THRESHOLD_CROSS_PLATFORM': 0.40}),
    ('threshold_cross_0.50', {'THRESHOLD_CROSS_PLATFORM': 0.50}),     # valeur annoncée par le déploiement du 31 août (filtre à 3 niveaux)
)


def compare_candidate_modes(detector, db_manager, since: datetime, until: datetime, sample: int = 200,
                            variants: bool = True) -> Dict[str, Any]:
    """Simulation (n'écrit rien) : un même échantillon de posts publiés entre `since` et `until` est analysé par la méthode
    d'origine (les `MAX_CANDIDATES` posts antérieurs les plus récents) puis par l'index (toute la fenêtre temporelle).
    Dit ce que le changement de mode ferait : combien de posts trouvent une origine, à quelle distance dans le temps,
    avec quelle similarité, combien de temps cela coûte, et si la meilleure origine change.

    `variants=True` rejoue aussi la recherche sur toute la fenêtre avec sept variantes du score (entités en mots entiers,
    exigence de mots communs, les deux, seuil entre plateformes à 0,31, 0,35, 0,40 et 0,50) : `lost_origin_vs_window` compte les posts qui perdraient leur origine (liens qui n'existaient que par des entités partagées
    ou des fragments de mots), `gained_origin_vs_window` ceux qui en gagneraient une (le score d'entités peut monter)."""
    if not since < until:
        raise ValueError("'since' doit précéder 'until'")
    try:
        from Flask.candidate_index import CandidateIndex, SqlLoader
    except ImportError:
        from candidate_index import CandidateIndex, SqlLoader
    conn = db_manager.get_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM social_posts WHERE pub_date >= ? AND pub_date < ?", (since, until))
        total = int(cur.fetchone()[0])
        cur.execute(f"SELECT {_POST_COLUMNS} FROM social_posts WHERE pub_date >= ? AND pub_date < ? ORDER BY RANDOM() LIMIT ?",
                    (since, until, int(sample)))
        posts = [_post_from_row(r) for r in cur.fetchall()]
    finally:
        conn.close()
    posts.sort(key=lambda p: (to_dt(p['pub_date']) or utc_now(), p['id']))

    def digest(post, similar):
        if not similar:
            return {'matches': 0, 'origin': None, 'sim': None, 'age_h': None}
        best, sim = similar[0]
        a, b = to_dt(post['pub_date']), to_dt(best['pub_date'])
        return {'matches': len(similar), 'origin': best['id'], 'sim': sim,
                'age_h': (a - b).total_seconds() / 3600 if a and b else None}

    legacy_rows, t0 = [], time.monotonic()
    for post in posts:
        legacy_rows.append(digest(post, detector.find_similar_posts(post)))        # méthode d'origine (sans index)
    legacy_seconds = time.monotonic() - t0

    index = CandidateIndex(detector, SqlLoader(db_manager))
    window_rows, peak, t0 = [], 0, time.monotonic()
    for n, post in enumerate(posts):
        if n % INDEX_GROUP == 0:
            index.prepare(posts[n:n + INDEX_GROUP])
            peak = max(peak, len(index))
        window_rows.append(digest(post, detector.find_similar_posts(post, index=index)))
    window_seconds = time.monotonic() - t0

    both = [(l, w) for l, w in zip(legacy_rows, window_rows) if l['matches'] and w['matches']]
    variant_reports = {}
    if variants:
        import copy
        for name, overrides in SCORING_VARIANTS:
            alt = copy.copy(detector)                       # même base, mêmes seuils ; seul le réglage évalué change
            for attr, value in overrides.items():
                setattr(alt, attr, value)
            alt_index = CandidateIndex(alt, SqlLoader(db_manager))
            alt_rows, t0 = [], time.monotonic()
            for n, post in enumerate(posts):
                if n % INDEX_GROUP == 0:
                    alt_index.prepare(posts[n:n + INDEX_GROUP])
                alt_rows.append(digest(post, alt.find_similar_posts(post, index=alt_index)))
            report = _mode_report(alt_rows, time.monotonic() - t0)
            report['settings'] = overrides
            report['lost_origin_vs_window'] = sum(1 for w, r in zip(window_rows, alt_rows) if w['matches'] and not r['matches'])
            # le score peut aussi monter : retirer un fragment parasite des deux ensembles d'entités en augmente la part commune
            report['gained_origin_vs_window'] = sum(1 for w, r in zip(window_rows, alt_rows) if r['matches'] and not w['matches'])
            variant_reports[name] = report
    result = {
        'since': since.isoformat(), 'until': until.isoformat(), 'dry_run': True, 'posts_in_period': total,
        'sample_size': len(posts), 'max_candidates': getattr(detector, 'MAX_CANDIDATES', None),
        'legacy': _mode_report(legacy_rows, legacy_seconds), 'window': _mode_report(window_rows, window_seconds),
        'same_best_origin': sum(1 for l, w in both if l['origin'] == w['origin']),
        'different_best_origin': sum(1 for l, w in both if l['origin'] != w['origin']),
        'found_only_by_window': sum(1 for l, w in zip(legacy_rows, window_rows) if w['matches'] and not l['matches']),
        'found_only_by_legacy': sum(1 for l, w in zip(legacy_rows, window_rows) if l['matches'] and not w['matches']),
        'index_peak_posts': peak, 'index_feature_seconds': round(index.stats['feature_seconds'], 1),
        'scoring_variants': variant_reports,
    }
    logger.info("[OSOME-PIPELINE] Comparaison des modes de candidats %s → %s : %s", since, until, result)
    return result


# ── Couverture quotidienne : posts collectés, nœuds en propagation ───────────

def daily_coverage(db_manager, days: int = 45, now: Optional[datetime] = None) -> Dict[str, Any]:
    """Par jour de publication : posts collectés, nœuds en propagation, liens, taux de détection.
    Un jour avec beaucoup de posts et aucune propagation est signalé (analyse sautée ou rien détecté :
    la page ne tranche pas, elle le dit)."""
    now = now or utc_now()
    since = (now - timedelta(days=days)).replace(hour=0, minute=0, second=0, microsecond=0)
    conn = db_manager.get_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT DATE(pub_date), COUNT(*) FROM social_posts WHERE pub_date >= ? GROUP BY DATE(pub_date)", (since,))
        posts = {str(r[0])[:10]: int(r[1]) for r in cur.fetchall()}
        cur.execute("SELECT DATE(node_timestamp), COUNT(DISTINCT node_post_id), COUNT(*) "
                    "FROM social_propagation WHERE node_timestamp >= ? GROUP BY DATE(node_timestamp)", (since,))
        props = {str(r[0])[:10]: (int(r[1]), int(r[2])) for r in cur.fetchall()}
    finally:
        conn.close()

    today = now.strftime('%Y-%m-%d')
    rows = []
    for offset in range(days, -1, -1):
        day = (now - timedelta(days=offset)).strftime('%Y-%m-%d')
        n_posts = posts.get(day, 0)
        nodes, links = props.get(day, (0, 0))
        flag = None
        if day == today:
            flag = 'partiel'
        elif n_posts >= GAP_MIN_POSTS and nodes == 0:
            flag = 'sans_propagation'
        rows.append({'date': day, 'posts': n_posts, 'nodes': nodes, 'links': links,
                     'rate_pct': round(100.0 * nodes / n_posts, 2) if n_posts else None, 'flag': flag})
    gaps = [r['date'] for r in rows if r['flag'] == 'sans_propagation']
    return {'days': rows, 'gap_days': gaps, 'period_days': days}


# ── Calendrier réel (lu dans la configuration de Celery beat) ────────────────

_TASK_LABELS = {
    'Flask.tasks.scheduled_tasks.fetch_social_auto': 'fetch',
    'Flask.tasks.scheduled_tasks.analyze_propagation': 'analysis',
    'Flask.tasks.scheduled_tasks.build_osome_cache': 'watchdog',
}


def _fmt_set(values) -> List[int]:
    return sorted(int(v) for v in values)


def _next_local_run(sched, tz, now_utc: datetime) -> Optional[datetime]:
    """Prochain passage (UTC naïf) d'un calendrier `minute`/`heure` exprimé en heure locale `tz`, comme le fait Celery beat
    (fuseau `Europe/Paris` de l'application). Un `crontab` non rattaché à l'application évalue ses heures en UTC : le prochain
    passage affiché par `remaining_estimate` était décalé de l'écart avec Paris (2 h en été)."""
    minutes, hours = _fmt_set(sched.minute), _fmt_set(sched.hour)
    now_local = now_utc.replace(tzinfo=timezone.utc).astimezone(tz)
    for day in range(0, 3):
        base = (now_local + timedelta(days=day)).date()
        for h in hours:
            for m in minutes:
                candidate = datetime(base.year, base.month, base.day, h, m, tzinfo=tz)
                if candidate > now_local:
                    return candidate.astimezone(timezone.utc).replace(tzinfo=None)
    return None


def beat_schedule_info(beat_schedule: Dict[str, Any], tz_name: str = 'Europe/Paris',
                       now: Optional[datetime] = None) -> Dict[str, Any]:
    """Cadence réellement configurée (heures locales de Paris, comme Celery beat) et prochain passage."""
    out: Dict[str, Any] = {}
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = timezone.utc
    now = now or utc_now()
    for entry in (beat_schedule or {}).values():
        label = _TASK_LABELS.get(entry.get('task'))
        sched = entry.get('schedule')
        if not label or sched is None:
            continue
        try:
            minutes, hours = _fmt_set(sched.minute), _fmt_set(sched.hour)
            times = ['%02d:%02d' % (h, m) for h in hours for m in minutes]
            if len(hours) == 24:
                text = 'toutes les heures, à la minute %s' % ', '.join('%02d' % m for m in minutes)
            else:
                text = 'à %s (heure de Paris), soit %d fois par jour' % (', '.join(times), len(times))
            nxt = None
            try:
                moment = _next_local_run(sched, tz, now)
                nxt = moment.isoformat() if moment else None
            except Exception:
                pass
            out[label] = {'times_local': times, 'runs_per_day': len(times), 'text': text, 'next_run_utc': nxt,
                          'timezone': tz_name, 'queue': (entry.get('options') or {}).get('queue')}
        except Exception as e:
            out[label] = {'text': 'calendrier illisible (%s)' % e}
    return out


# ── Limites connues du système (valeurs réelles, lues dans le code) ──────────

def known_limits(detector=None, display_max_nodes: Optional[int] = None,
                 posts_per_hour: Optional[float] = None) -> List[Dict[str, Any]]:
    """Paramètres et limites qui bornent ce que le graphe peut montrer. Les valeurs viennent du code
    (une seule source de vérité) : la page ne peut donc pas afficher autre chose que la réalité."""
    d = detector
    if d is None:                       # processus web sans détecteur instancié : les constantes sont sur la classe
        try:
            try:
                from Flask.propagation_detector import PropagationDetector as d
            except ImportError:
                from propagation_detector import PropagationDetector as d
        except Exception as e:
            logger.warning("[OSOME-PIPELINE] seuils du détecteur illisibles : %s", e)
    limits = [
        {'key': 'single_parent', 'value': 1,
         'text': "Chaque post n'a qu'une seule origine : le plus similaire des posts antérieurs. Le réseau est donc une forêt de cascades (liens < nœuds), jamais un graphe maillé."},
        {'key': 'lexical_similarity',
         'value': [round(100 * getattr(detector, 'SIMILARITY_WORD_WEIGHT', 0.7)), round(100 * getattr(detector, 'SIMILARITY_ENTITY_WEIGHT', 0.3))],
         'text': "La similarité est lexicale (mots communs et entités nommées), pas sémantique : un même récit dans deux langues différentes n'est presque jamais relié."},
    ]
    if d is not None:
        limits += [
            {'key': 'threshold_cross', 'value': getattr(d, 'THRESHOLD_CROSS_PLATFORM', None),
             'text': "Seuil de similarité entre plateformes différentes."},
            {'key': 'threshold_intra', 'value': getattr(d, 'THRESHOLD_INTRA_DIFFERENT', None),
             'text': "Seuil de similarité au sein d'une même plateforme (les fils de discussion d'une même vidéo sont exclus)."},
            {'key': 'time_windows_h', 'value': getattr(d, 'TIME_WINDOW_BY_SOURCE', None),
             'text': "Fenêtre de recherche d'une origine, en heures, par type de source (72 h pour les autres)."},
        ]
        if getattr(d, 'ENTITY_MATCH', 'substring') == 'word':
            limits.insert(-1, {'key': 'entity_word', 'value': None,
                               'text': "Les entités géopolitiques sont cherchées en mots entiers (les sigles UN, EU et UE seulement en majuscules)."})
        else:
            limits.insert(-1, {'key': 'entity_substring', 'value': None,
                               'text': "Les entités géopolitiques (pays, acteurs, sigles) sont cherchées comme sous-chaînes : « un », « eu » ou « ue » sont trouvés dans « jeune », « neutral » ou « queue », ce qui peut rapprocher à tort des posts sans rapport."})
        if getattr(d, 'MIN_LEXICAL_OVERLAP', 0):
            limits.insert(-1, {'key': 'min_lexical', 'value': round(100 * d.MIN_LEXICAL_OVERLAP),
                               'text': "Une paire de posts n'est retenue que si au moins {0} % de leurs mots sont communs."})
        if getattr(d, 'CANDIDATE_MODE', 'recent') == 'window':
            # Mode 'window' : toute la fenêtre est comparée ; il n'y a plus de plafond de candidats
            limits.insert(-1, {'key': 'candidate_window', 'value': None,
                               'text': "Chaque post est comparé à tous les posts antérieurs de sa fenêtre temporelle (comparaison en mémoire)."})
        else:
            limits.insert(-1, {'key': 'max_candidates', 'value': getattr(d, 'MAX_CANDIDATES', None),
                               'text': "Nombre maximal de posts antérieurs comparés à chaque post (autres plateformes d'abord, les plus récents d'abord)."})
    # Conséquence mesurée du plafond de candidats : de combien d'heures remonte réellement la recherche
    # au rythme d'insertion des dernières 24 h (le calcul est celui de la page, pas une estimation figée)
    cap = getattr(d, 'MAX_CANDIDATES', None) if (d is not None and getattr(d, 'CANDIDATE_MODE', 'recent') != 'window') else None
    if cap and posts_per_hour:
        for item in limits:
            if item['key'] == 'max_candidates':
                item['extra'] = {'posts_per_hour': round(posts_per_hour), 'hours_back': round(cap / posts_per_hour, 1)}
    if display_max_nodes:
        limits.append({'key': 'display_max_nodes', 'value': display_max_nodes,
                       'text': "Nombre maximal de nœuds envoyés au graphe 3D ; les cascades les plus grandes sont gardées entières. Les compteurs indiquent « affichés / total »."})
    limits.append({'key': 'analysis_after_collection', 'value': None,
                   'text': "L'analyse suit la collecte : un post collecté n'apparaît dans le graphe qu'après le prochain passage d'analyse."})
    return limits


# ── État complet pour la page ────────────────────────────────────────────────

def pipeline_status(db_manager, beat_schedule: Optional[Dict[str, Any]] = None, detector=None,
                    display_max_nodes: Optional[int] = None, now: Optional[datetime] = None) -> Dict[str, Any]:
    """Tout ce que la page affiche sur la santé du pipeline : collecte, analyse, retard, alertes, limites."""
    now = now or utc_now()
    status: Dict[str, Any] = {'generated_at': now.isoformat()}
    alerts: List[Dict[str, str]] = []

    conn = db_manager.get_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT MAX(created_at), MAX(pub_date) FROM social_posts")
        last_created, last_pub = (to_dt(v) for v in cur.fetchone())
        cur.execute("SELECT COUNT(*) FROM social_posts WHERE created_at >= ?", (now - timedelta(hours=24),))
        posts_24h = int(cur.fetchone()[0])
        cur.execute("SELECT COUNT(*) FROM social_posts WHERE created_at IS NULL")
        null_created = int(cur.fetchone()[0])
    finally:
        conn.close()

    last_fetch = get_state(db_manager, LAST_FETCH_KEY)
    status['collection'] = {
        'last_post_inserted_at': iso(last_created), 'last_post_published_at': iso(last_pub),
        'age_hours': round((now - last_created).total_seconds() / 3600, 1) if last_created else None,
        'posts_inserted_24h': posts_24h, 'last_fetch': last_fetch,
    }
    if last_created and (now - last_created) > timedelta(hours=COLLECTION_STALE_HOURS):
        hours = round((now - last_created).total_seconds() / 3600)
        alerts.append({'level': 'warning', 'code': 'collection_stale', 'params': {'hours': hours},
                       'text': "Aucun post inséré depuis %d h." % hours})
    if null_created:
        alerts.append({'level': 'warning', 'code': 'null_created_at', 'params': {'n': null_created},
                       'text': "%d posts sans date d'insertion : ils ne peuvent pas être analysés." % null_created})

    cursor = get_state(db_manager, CURSOR_KEY)
    last_analysis = get_state(db_manager, LAST_ANALYSIS_KEY)
    backlog = None
    if cursor and cursor.get('created_at'):
        try:
            backlog = count_pending(db_manager, cursor)
        except Exception as e:
            logger.warning("[OSOME-PIPELINE] retard : %s", e)
    status['analysis'] = {'cursor': cursor, 'last': last_analysis, 'backlog_posts': backlog,
                          'backfills': get_state(db_manager, BACKFILLS_KEY, [])}
    if not cursor:
        alerts.append({'level': 'info', 'code': 'cursor_pending', 'params': {},
                       'text': "Suivi d'analyse pas encore initialisé : il le sera au prochain passage."})
    if last_analysis and last_analysis.get('finished_at'):
        age = now - to_dt(last_analysis['finished_at'])
        if age > timedelta(hours=ANALYSIS_STALE_HOURS):
            hours = round(age.total_seconds() / 3600)
            alerts.append({'level': 'warning', 'code': 'analysis_stale', 'params': {'hours': hours},
                           'text': "Dernière analyse terminée il y a %d h." % hours})
    if backlog and backlog > BACKLOG_WARN_POSTS:
        alerts.append({'level': 'warning', 'code': 'backlog_large', 'params': {'n': backlog},
                       'text': "%d posts en attente d'analyse." % backlog})

    coverage = daily_coverage(db_manager, days=45, now=now)
    status['gap_days'] = coverage['gap_days']
    status['daily'] = coverage['days']
    status['gap_min_posts'] = GAP_MIN_POSTS
    if coverage['gap_days']:
        shown = ', '.join(coverage['gap_days'][:6]) + (' …' if len(coverage['gap_days']) > 6 else '')
        alerts.append({'level': 'warning', 'code': 'gap_days',
                       'params': {'n': len(coverage['gap_days']), 'min_posts': GAP_MIN_POSTS, 'days': shown},
                       'text': "%d jour(s) avec au moins %d posts mais aucune propagation : %s."
                               % (len(coverage['gap_days']), GAP_MIN_POSTS, shown)})
    complete = [r for r in coverage['days'] if r['flag'] is None and r['posts']]
    recent, earlier = complete[-7:], complete[:-7][-14:]
    if len(recent) >= 5 and len(earlier) >= 7:
        rate = lambda rows: 100.0 * sum(r['nodes'] for r in rows) / max(1, sum(r['posts'] for r in rows))
        r_recent, r_earlier = rate(recent), rate(earlier)
        status['detection_rate'] = {'recent_pct': round(r_recent, 2), 'earlier_pct': round(r_earlier, 2)}
        if r_earlier > 0 and r_recent < 0.6 * r_earlier:
            alerts.append({'level': 'info', 'code': 'detection_decline',
                           'params': {'recent': round(r_recent, 2), 'earlier': round(r_earlier, 2)},
                           'text': "Part des posts reliés à une cascade en baisse : %.2f %% sur 7 jours contre %.2f %% auparavant (cause non établie)." % (r_recent, r_earlier)})

    status['schedule'] = beat_schedule_info(beat_schedule) if beat_schedule else {}
    status['limits'] = known_limits(detector, display_max_nodes, posts_per_hour=posts_24h / 24.0 if posts_24h else None)
    status['alerts'] = alerts
    return status
