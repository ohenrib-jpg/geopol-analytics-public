"""
Flask/modules/weak_signals/media_store.py
Lecture, en SEULE LECTURE, du corpus de presse pour les mesures de médias (MED-1, MED-2) : `articles` et `theme_analyses`
(PostgreSQL), et `MemoryMediaStore`, de même interface, pour les tests.

Ce qui est compté (décisions du 9 octobre, 26.8) :
- seuls les articles analysés par `roberta_multilingual` : `deferred` (sentiment « neutral » posé par défaut), le modèle de repli et
  les articles sans analyse tireraient le ton vers zéro ;
- le ton lu est celui d'ORIGINE : `detailed_sentiment` (quatre classes), que l'harmonisation par grappes d'articles ne modifie pas
  (elle réécrit `sentiment_score` et `sentiment_type`) ;
- un thème compte pour un article si sa confiance est d'au moins 0,5 ; un article qui porte plusieurs thèmes compte une fois par thème ;
- le jour d'un article est celui de sa date de publication (UTC).
"""

import logging
import os
from collections import defaultdict
from datetime import date, timedelta
from typing import Dict, Iterable, List, Optional

logger = logging.getLogger(__name__)

MODEL = 'roberta_multilingual'
MIN_CONFIDENCE = 0.5
POSITIVE = 'positive'
NEGATIVE = 'negative'
RATED_CLASSES = ('positive', 'negative', 'neutral_positive', 'neutral_negative')      # les quatre classes de l'analyse d'origine


class PgMediaStore:
    """PostgreSQL. `connect` est injectable (tests sur une base réelle) ; par défaut DATABASE_URL.

    `theme_analyses.confidence` est un REAL (4 octets) : un seuil écrit en décimal (0,9) est comparé en double précision et refuserait la
    valeur 0,9 elle-même (0,8999999762 < 0,9). Le seuil est donc ramené au même type (`::real`)."""

    def __init__(self, connect=None):
        self._connect = connect or self._default_connect

    @staticmethod
    def _default_connect():
        url = os.environ.get('DATABASE_URL', '')
        if not url:
            raise RuntimeError('DATABASE_URL absent : le corpus de presse est inaccessible')
        import psycopg2
        return psycopg2.connect(url)

    def _rows(self, sql: str, params: list) -> list:
        conn = self._connect()
        try:
            cur = conn.cursor()
            cur.execute(sql, params)
            return cur.fetchall()
        finally:
            conn.close()

    def day_counts(self, since: date, until: date, model: str = MODEL, min_confidence: float = MIN_CONFIDENCE) -> List[dict]:
        """Par jour de publication de `since` à `until` (inclus) : articles analysés par `model` (`total`), flux distincts qui les ont
        fournis (`feeds`), et articles qui portent au moins un thème de confiance suffisante (`tagged`)."""
        end = until + timedelta(days=1)
        totals = self._rows(
            "SELECT pub_date::date AS day, count(*) AS total, count(DISTINCT feed_url) AS feeds FROM articles "
            "WHERE analysis_model = %s AND pub_date >= %s AND pub_date < %s GROUP BY 1 ORDER BY 1", [model, since, end])
        tagged = dict(self._rows(
            "SELECT a.pub_date::date AS day, count(DISTINCT ta.article_id) AS tagged FROM theme_analyses ta "
            "JOIN articles a ON a.id = ta.article_id WHERE ta.confidence >= %s::real AND a.analysis_model = %s "
            "AND a.pub_date >= %s AND a.pub_date < %s GROUP BY 1", [min_confidence, model, since, end]))
        return [{'day': d, 'total': int(t), 'feeds': int(f), 'tagged': int(tagged.get(d, 0))} for d, t, f in totals]

    def theme_days(self, since: date, until: date, model: str = MODEL, min_confidence: float = MIN_CONFIDENCE) -> List[dict]:
        """Par jour et par thème : articles (`n`), positifs, négatifs, et articles portant une des quatre classes (`rated`)."""
        end = until + timedelta(days=1)
        rows = self._rows(
            "SELECT a.pub_date::date AS day, ta.theme_id, count(DISTINCT a.id) AS n, "
            "count(DISTINCT a.id) FILTER (WHERE a.detailed_sentiment = %s) AS pos, "
            "count(DISTINCT a.id) FILTER (WHERE a.detailed_sentiment = %s) AS neg, "
            "count(DISTINCT a.id) FILTER (WHERE a.detailed_sentiment = ANY(%s)) AS rated "
            "FROM theme_analyses ta JOIN articles a ON a.id = ta.article_id "
            "WHERE ta.confidence >= %s::real AND a.analysis_model = %s AND a.pub_date >= %s AND a.pub_date < %s "
            "GROUP BY 1, 2 ORDER BY 1, 2", [POSITIVE, NEGATIVE, list(RATED_CLASSES), min_confidence, model, since, end])
        return [{'day': d, 'theme': t, 'n': int(n), 'pos': int(p), 'neg': int(g), 'rated': int(r)} for d, t, n, p, g, r in rows]

    def keyword_days(self, since: date, until: date, keywords: Dict[str, List[str]], model: str = MODEL) -> List[dict]:
        """Par jour et par groupe de mots-clés (un secteur) : articles analysés par `model` dont le TITRE porte un des mots, en
        mots entiers (`press.pg_keywords_pattern`, PostgreSQL ~*). Un groupe sans mot n'est pas lu."""
        from Flask.modules.investo_meter import press
        end = until + timedelta(days=1)
        out = []
        for group, words in keywords.items():
            pattern = press.pg_keywords_pattern(words)
            if not pattern:
                continue
            rows = self._rows(
                "SELECT pub_date::date AS day, count(*) AS n FROM articles WHERE analysis_model = %s AND pub_date >= %s "
                "AND pub_date < %s AND title ~* %s GROUP BY 1 ORDER BY 1", [model, since, end, pattern])
            out += [{'day': d, 'group': group, 'n': int(n)} for d, n in rows]
        return out


class MemoryMediaStore:
    """Même interface, en mémoire : `articles` = dicts (`id`, `pub_date` en date, `analysis_model`, `detailed_sentiment`, `feed_url`),
    `themes` = (article_id, theme_id, confidence)."""

    def __init__(self, articles: Iterable[dict] = (), themes: Iterable[tuple] = ()):
        self.articles = list(articles)
        self.themes = list(themes)

    def _kept(self, since: date, until: date, model: str) -> Dict[int, dict]:
        return {a['id']: a for a in self.articles if a.get('analysis_model') == model and since <= a['pub_date'] <= until}

    def day_counts(self, since: date, until: date, model: str = MODEL, min_confidence: float = MIN_CONFIDENCE) -> List[dict]:
        kept = self._kept(since, until, model)
        total: Dict[date, int] = defaultdict(int)
        feeds: Dict[date, set] = defaultdict(set)
        for a in kept.values():
            total[a['pub_date']] += 1
            feeds[a['pub_date']].add(a.get('feed_url'))
        tagged: Dict[date, set] = defaultdict(set)
        for article_id, _theme, confidence in self.themes:
            if confidence >= min_confidence and article_id in kept:
                tagged[kept[article_id]['pub_date']].add(article_id)
        return [{'day': d, 'total': total[d], 'feeds': len(feeds[d]), 'tagged': len(tagged.get(d, ()))} for d in sorted(total)]

    def theme_days(self, since: date, until: date, model: str = MODEL, min_confidence: float = MIN_CONFIDENCE) -> List[dict]:
        kept = self._kept(since, until, model)
        groups: Dict[tuple, set] = defaultdict(set)
        for article_id, theme, confidence in self.themes:
            if confidence >= min_confidence and article_id in kept:
                groups[(kept[article_id]['pub_date'], theme)].add(article_id)
        out = []
        for (d, theme), ids in sorted(groups.items()):
            classes = [kept[i].get('detailed_sentiment') for i in ids]
            out.append({'day': d, 'theme': theme, 'n': len(ids), 'pos': classes.count(POSITIVE), 'neg': classes.count(NEGATIVE),
                        'rated': sum(1 for c in classes if c in RATED_CLASSES)})
        return out

    def keyword_days(self, since: date, until: date, keywords: Dict[str, List[str]], model: str = MODEL) -> List[dict]:
        """Même réponse que PostgreSQL : mots entiers dans le titre (`press.compile_keywords`), insensible à la casse."""
        from Flask.modules.investo_meter import press
        kept = self._kept(since, until, model)
        out = []
        for group, words in keywords.items():
            pattern = press.compile_keywords(words)
            if pattern is None:
                continue
            per_day: Dict[date, int] = defaultdict(int)
            for a in kept.values():
                if pattern.search(a.get('title') or ''):
                    per_day[a['pub_date']] += 1
            out += [{'day': d, 'group': group, 'n': n} for d, n in sorted(per_day.items())]
        return out
