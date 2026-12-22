"""Index de candidats en mémoire pour le détecteur de propagation (audit OSoME, C15).

Problème. `find_similar_posts` comparait chaque post aux **500 posts antérieurs les plus récents** (autres plateformes
d'abord) : à ~190 posts par heure, cela ne remonte que de 2 à 3 h, alors que la fenêtre prévue est de 48 à 168 h selon la
source. Le taux de détection dépendait donc du volume de la journée, et une reprise d'un contenu d'il y a 2 jours n'était
jamais vue. Chaque post coûtait en outre une requête SQL de 500 lignes et 500 normalisations de texte.

Solution. Les posts de la fenêtre sont chargés **une fois par lot**, avec leurs caractéristiques précalculées (ensemble de
mots et d'entités, calculés comme le fait `PropagationDetector.calculate_similarity`). Chaque post est ensuite comparé à
**tous** les posts de sa fenêtre temporelle, en mémoire : le score est exactement le score existant (même formule, mêmes
seuils, même filtre de conversation), seule la couverture change. Mesuré sur 36 000 posts dans PostgreSQL local (fenêtre de 170 h, 32 000 posts) : chargement ~4 s, ~49 ms par post,
contre ~137 ms par post avec la méthode des 500 candidats (~240 ms relevés en production) ; mémoire ~100 Mo.

L'index reste cohérent avec la base : les posts insérés pendant l'analyse sont ajoutés au lot suivant (sélection sur la date
d'insertion). Un délai de stabilisation (`SETTLE_SECONDS`) écarte les insertions trop récentes : `created_at` est l'heure de
**début** de la transaction (NOW() de PostgreSQL), donc une transaction longue peut valider après qu'une analyse a dépassé sa
date ; sans ce délai, ses posts seraient manqués pour toujours.
"""

import bisect
import logging
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

logger = logging.getLogger(__name__)

_EPOCH = datetime(1970, 1, 1)
SETTLE_SECONDS = 120            # une insertion plus récente n'est pas encore vue (transaction éventuellement en cours)
CHUNK_HOURS = 12                # chargement par tranches : pas de pic de mémoire sur une grande fenêtre
def _max_posts_from_env(default: int = 60_000) -> int:
    try:
        value = int(os.environ.get('OSOME_INDEX_MAX_POSTS', default))
        return value if 1000 <= value <= 1_000_000 else default
    except ValueError:
        return default


# Garde-fou mémoire : ~3,3 Ko par post mesuré (textes de ~35 mots distincts), donc ~200 Mo pour 60 000 posts, soit la fenêtre de
# 168 h jusqu'à 360 posts par heure. Au-delà, les plus anciens sont écartés (avertissement dans le journal).
# Réglable par OSOME_INDEX_MAX_POSTS (entre 1 000 et 1 000 000).
MAX_POSTS = _max_posts_from_env()


def _merge(intervals: Iterable[Tuple[float, float]]) -> List[Tuple[float, float]]:
    """Intervalles [début, fin[ fusionnés (chevauchants ou contigus), triés."""
    out: List[Tuple[float, float]] = []
    for a, b in sorted(intervals):
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def _missing(interval: Tuple[float, float], covered: List[Tuple[float, float]]) -> List[Tuple[float, float]]:
    """Parties de [a, b[ qui ne sont pas dans `covered` (intervalles disjoints triés)."""
    a, b = interval
    out: List[Tuple[float, float]] = []
    for ca, cb in covered:
        if cb <= a:
            continue
        if ca >= b:
            break
        if ca > a:
            out.append((a, ca))
        a = max(a, cb)
        if a >= b:
            break
    if a < b:
        out.append((a, b))
    return out


def to_ts(value) -> Optional[float]:
    """Secondes depuis l'époque, à la microseconde (datetime naïf = UTC, datetime avec fuseau, ou chaîne ISO)."""
    if value is None:
        return None
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace('Z', '+00:00'))
        except ValueError:
            return None
    if value.tzinfo is not None:
        value = value.astimezone(timezone.utc).replace(tzinfo=None)
    return (value - _EPOCH).total_seconds()


class Entry:
    """Un post de l'index : seulement ce qu'il faut pour comparer et pour désigner l'origine retenue."""
    __slots__ = ('id', 'ts', 'pub_date', 'source', 'source_type', 'author', 'sentiment', 'words', 'ents')

    def __init__(self, id, ts, pub_date, source, source_type, author, sentiment, words, ents):
        self.id, self.ts, self.pub_date = id, ts, pub_date
        self.source, self.source_type, self.author, self.sentiment = source, source_type, author, sentiment
        self.words, self.ents = words, ents


class SqlLoader:
    """Lecture des posts dans PostgreSQL. Colonnes : id, title, content, pub_date, source, source_type, author, sentiment_score."""

    COLUMNS = "id, title, content, pub_date, source, source_type, author, sentiment_score"

    def __init__(self, db_manager, settle_seconds: int = SETTLE_SECONDS):
        self.db_manager = db_manager
        self.settle_seconds = int(settle_seconds)

    def cut(self) -> datetime:
        """Date (horloge de la base, sans fuseau comme `created_at`) avant laquelle une insertion est considérée stable."""
        conn = self.db_manager.get_connection()
        try:
            cur = conn.cursor()
            cur.execute("SELECT (NOW() - (%s * INTERVAL '1 second'))::timestamp", (self.settle_seconds,))
            return cur.fetchone()[0]
        finally:
            conn.close()

    def rows(self, lo: datetime, hi: datetime, created_gt: Optional[datetime] = None,
             created_le: Optional[datetime] = None) -> List[tuple]:
        sql = "SELECT %s FROM social_posts WHERE pub_date >= %%s AND pub_date < %%s" % self.COLUMNS
        params: List[Any] = [lo, hi]
        if created_gt is not None:
            sql += " AND created_at > %s"
            params.append(created_gt)
        if created_le is not None:
            sql += " AND (created_at IS NULL OR created_at <= %s)"
            params.append(created_le)
        sql += " ORDER BY pub_date, id"
        conn = self.db_manager.get_connection()
        try:
            cur = conn.cursor()
            cur.execute(sql, tuple(params))
            return [tuple(r) for r in cur.fetchall()]
        finally:
            conn.close()


class CandidateIndex:
    """Fenêtre de posts en mémoire, triée par date de publication, avec leurs caractéristiques de similarité."""

    def __init__(self, detector, loader, max_posts: int = MAX_POSTS):
        self.detector = detector
        self.loader = loader
        self.max_posts = max_posts
        self._items: List[Entry] = []
        self._ts: List[float] = []
        self._ids = set()
        # Intervalles [début, fin[ (en secondes) déjà chargés, disjoints et triés. Ce sont les fenêtres des posts à analyser,
        # PAS leur enveloppe : un seul post à la date de publication ancienne ou aberrante (2011, 1970, 2099…) dans un lot
        # d'insertions récentes ne doit pas faire charger les années qui le séparent des autres.
        self._covered: List[Tuple[float, float]] = []
        self._loaded_until: Optional[datetime] = None            # insertions stables déjà vues (created_at)
        self.stats = {'loads': 0, 'rows': 0, 'feature_seconds': 0.0, 'refreshed': 0, 'trimmed': 0, 'fallback': 0}

    def __len__(self):
        return len(self._items)

    @property
    def coverage(self) -> Optional[Tuple[float, float]]:
        """Enveloppe (début du premier intervalle chargé, fin du dernier), ou None."""
        return (self._covered[0][0], self._covered[-1][1]) if self._covered else None

    def covers(self, post: Dict[str, Any], cutoff_date=None) -> bool:
        """Vrai si toute la fenêtre de ce post est chargée : `find` ne répond alors que sur des données complètes."""
        ts = to_ts(post.get('pub_date'))
        if ts is None:
            return True                                        # sans date, `find` ne trouve rien (comme la méthode d'origine)
        lo = (ts - self._window_hours(post.get('source_type', '') or '') * 3600) if cutoff_date is None else to_ts(cutoff_date)
        return any(a <= lo and ts <= b for a, b in self._covered)

    # ── Chargement ───────────────────────────────────────────────────────────

    def _features(self, title, content) -> Tuple[frozenset, frozenset]:
        d = self.detector
        text = f"{title} {content}"             # même construction que find_similar_posts (None devient « None », comme avant)
        words = frozenset(sys.intern(w) for w in d.normalize_text(text).split())
        return words, frozenset(d._extract_entities(text))

    def _append_rows(self, rows: Iterable[tuple]) -> int:
        t0 = time.perf_counter()
        added = 0
        for row in rows:
            pid = row[0]
            if pid in self._ids:
                continue
            ts = to_ts(row[3])
            if ts is None:
                continue
            words, ents = self._features(row[1], row[2])
            sentiment = row[7]
            self._items.append(Entry(pid, ts, row[3], sys.intern(row[4] or ''), sys.intern(row[5] or ''),
                                     row[6], float(sentiment) if sentiment is not None else None, words, ents))
            self._ids.add(pid)
            added += 1
        self.stats['rows'] += added
        self.stats['feature_seconds'] += time.perf_counter() - t0
        return added

    def _resort(self):
        self._items.sort(key=lambda e: (e.ts, e.id))
        self._ts = [e.ts for e in self._items]

    def _load(self, lo: float, hi: float, created_gt=None, created_le=None) -> int:
        """Charge [lo, hi[ par tranches de CHUNK_HOURS (pas de pic de mémoire sur une grande fenêtre)."""
        total = 0
        step = CHUNK_HOURS * 3600
        start = lo
        while start < hi:
            end = min(start + step, hi)
            total += self._append_rows(self.loader.rows(_EPOCH + timedelta(seconds=start), _EPOCH + timedelta(seconds=end),
                                                        created_gt, created_le))
            start = end
        if total:
            self._resort()
        self.stats['loads'] += 1
        return total

    def _window_hours(self, source_type: str) -> float:
        table = self.detector.TIME_WINDOW_BY_SOURCE
        return table.get(source_type, table['default'])

    def prepare(self, posts: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Prépare l'index pour un lot de posts à analyser : couvre toutes leurs fenêtres, et ajoute les insertions récentes.

        Seules les fenêtres des posts du lot sont chargées (union d'intervalles) : l'étendue qui sépare deux posts très
        éloignés dans le temps n'est jamais chargée."""
        spans = []
        for post in posts:
            ts = to_ts(post.get('pub_date'))
            if ts is not None:
                spans.append((ts - self._window_hours(post.get('source_type', '')) * 3600, ts))
        if not spans:
            return self.summary()
        needed = _merge(spans)
        cut = self.loader.cut()

        if self._covered and needed[0][0] > self._covered[0][0]:
            self._drop_before(needed[0][0])          # la fenêtre avance (lot suivant, rattrapage chronologique) : on libère
        if self._loaded_until is None:
            self._loaded_until = cut
        for interval in needed:
            for a, b in _missing(interval, self._covered):
                self._load(a, b, created_le=self._loaded_until)
        self._covered = _merge(self._covered + needed)
        # insertions devenues stables depuis le dernier passage, dans la zone déjà couverte
        if cut > self._loaded_until:
            for a, b in self._covered:
                self.stats['refreshed'] += self._load(a, b, created_gt=self._loaded_until, created_le=cut)
            self._loaded_until = cut
        self._trim()
        return self.summary()

    def _drop_before(self, lo: float):
        """Écarte les posts publiés avant `lo` (hors de toute fenêtre du lot en cours)."""
        cut_at = bisect.bisect_left(self._ts, lo)
        if cut_at > 0:
            for e in self._items[:cut_at]:
                self._ids.discard(e.id)
            del self._items[:cut_at]
            self._ts = self._ts[cut_at:]
        self._covered = [(max(a, lo), b) for a, b in self._covered if b > lo]

    def _trim(self):
        excess = len(self._items) - self.max_posts
        if excess <= 0:
            return
        dropped = self._items[:excess]
        del self._items[:excess]
        for e in dropped:
            self._ids.discard(e.id)
        self._ts = [e.ts for e in self._items]
        if self._items:
            first = self._items[0].ts
            self._covered = [(max(a, first), b) for a, b in self._covered if b > first]
        self.stats['trimmed'] += excess
        logger.warning("[OSOME-INDEX] %d posts les plus anciens écartés (plafond %d) : la fenêtre des plus vieux posts du lot "
                       "peut être incomplète", excess, self.max_posts)

    def summary(self) -> Dict[str, Any]:
        hours = sum(b - a for a, b in self._covered) / 3600
        return {'posts': len(self._items), 'coverage_hours': round(hours, 1),
                'feature_seconds': round(self.stats['feature_seconds'], 2), 'refreshed': self.stats['refreshed'],
                'trimmed': self.stats['trimmed'], 'fallback': self.stats['fallback']}

    # ── Recherche ────────────────────────────────────────────────────────────

    def find(self, post: Dict[str, Any], cutoff_date=None) -> List[Tuple[Dict[str, Any], float]]:
        """Équivalent de `find_similar_posts` sur toute la fenêtre : mêmes niveaux de seuil, même filtre de conversation,
        même tri (autres plateformes d'abord, puis similarité décroissante ; à égalité, publication la plus récente d'abord).

        Les candidats renvoyés portent id, pub_date, source, source_type, author, sentiment_score (pas de titre ni de
        contenu : seule l'origine retenue sert ensuite, et elle n'a besoin que de ces champs)."""
        d = self.detector
        post_ts = to_ts(post.get('pub_date'))
        if post_ts is None:
            return []
        if not self.covers(post, cutoff_date):
            # fenêtre non chargée (post isolé, ou plafond mémoire atteint) : une réponse partielle ferait croire à une absence de
            # reprise ; ce post est traité par la méthode d'origine
            self.stats['fallback'] += 1
            return d.find_similar_posts(post, cutoff_date)
        ptype = post.get('source_type', '') or ''
        if cutoff_date is None:
            cutoff_ts = post_ts - self._window_hours(ptype) * 3600
        else:
            cutoff_ts = to_ts(cutoff_date)
        lo = bisect.bisect_left(self._ts, cutoff_ts)
        hi = bisect.bisect_left(self._ts, post_ts)            # strictement antérieurs
        if hi <= lo:
            return []

        pw, pe = self._features(post.get('title', ''), post.get('content', ''))
        t_cross, t_intra = d.THRESHOLD_CROSS_PLATFORM, d.THRESHOLD_INTRA_DIFFERENT
        ww, ew = d.SIMILARITY_WORD_WEIGHT, d.SIMILARITY_ENTITY_WEIGHT
        thread_types = d.THREAD_FILTERED_TYPES
        min_lexical = d.MIN_LEXICAL_OVERLAP
        pid = post.get('id')
        lp = len(pw)
        pe_nonempty = bool(pe)
        items = self._items
        found: List[Tuple[Entry, float, bool]] = []

        if lp:
            for k in range(hi - 1, lo - 1, -1):               # publication la plus récente d'abord, comme l'ORDER BY d'origine
                e = items[k]
                if e.id == pid:
                    continue
                cross = e.source_type != ptype
                qw = e.words
                if not qw:
                    continue
                if not cross and ptype in thread_types and d._is_same_thread(pid, e.id, ptype, e.source_type):
                    continue
                inter = len(pw & qw)
                jaccard = inter / (lp + len(qw) - inter)
                if jaccard < min_lexical:
                    continue
                qe = e.ents
                if pe_nonempty and qe:
                    ei = len(pe & qe)
                    entity_score = ei / (len(pe) + len(qe) - ei)
                else:
                    entity_score = 0.0
                sim = round(ww * jaccard + ew * entity_score, 4)
                if sim >= (t_cross if cross else t_intra):
                    found.append((e, sim, cross))

        found.sort(key=lambda x: (0 if x[2] else 1, -x[1]))
        return [({'id': e.id, 'pub_date': e.pub_date, 'source': e.source, 'source_type': e.source_type,
                  'author': e.author, 'sentiment_score': e.sentiment, 'title': None, 'content': None}, sim)
                for e, sim, _cross in found]
