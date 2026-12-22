"""
Tests du moteur presse par actif (press.py).

Tests purs (sans base) ; le test PostgreSQL ne tourne que si
INVESTO_TEST_PG_URL pointe vers une base jetable (tables creees/supprimees).
"""

import os
from datetime import datetime, timedelta

import pytest

from Flask.modules.investo_meter import press


def _texts(terms):
    return [(t['text'], t['kind']) for t in terms]


class TestBuildTerms:
    def test_company_suffix_removed_and_symbol_kept(self):
        terms = press.build_terms('INTC', 'Intel Corporation')
        assert _texts(terms) == [('Intel', 'brand'), ('INTC', 'symbol')]

    def test_short_symbols_are_not_searched(self):
        # F (Ford), V (Visa) : un symbole d'une lettre remontait presque tous les articles
        assert [t['kind'] for t in press.build_terms('F', 'Ford Motor Company')] == ['name', 'brand']
        assert _texts(press.build_terms('V', 'Visa Inc.')) == [('Visa', 'brand')]
        assert press.build_terms('F', None) == []

    def test_exchange_suffix_stripped(self):
        assert press.ticker_symbol_base('MC.PA') == 'MC'
        assert press.ticker_symbol_base('BTC-USD') == 'BTC'
        assert press.ticker_symbol_base('CL=F') == 'CL'

    def test_curated_keywords_added(self):
        terms = press.build_terms('BZ=F', 'Brent Crude Oil', ['brent', 'crude oil'])
        assert ('crude oil', 'keyword') in _texts(terms)


class TestScoreArticle:
    def test_intel_not_intelligence(self):
        terms = press.build_terms('INTC', 'Intel Corporation')
        assert press.score_article('Artificial intelligence boom', 'intelligence', terms)[0] == 0
        assert press.score_article('Intel posts record earnings', '', terms)[0] >= press.SCORE_THRESHOLD

    def test_single_body_mention_is_not_enough(self):
        terms = press.build_terms('INTC', 'Intel Corporation')
        assert press.score_article('Chipmakers rally', 'Intel was cited once.', terms)[0] < press.SCORE_THRESHOLD
        assert press.score_article('Chipmakers rally', 'Intel shares rose. Intel CEO said.',
                                   terms)[0] >= press.SCORE_THRESHOLD

    def test_ko_not_korea(self):
        terms = press.build_terms('KO', 'The Coca-Cola Company')
        assert press.score_article('KOREA tensions rise', 'South KOREA', terms)[0] == 0
        assert press.score_article('Coca-Cola raises prices', '', terms)[0] >= press.SCORE_THRESHOLD

    def test_brand_is_case_sensitive(self):
        terms = press.build_terms('AAPL', 'Apple Inc.')
        assert press.score_article('Best apple pie recipe', 'apple harvest', terms)[0] == 0
        assert press.score_article('Apple unveils iPhone', '', terms)[0] >= press.SCORE_THRESHOLD

    def test_common_word_symbol_needs_cashtag(self):
        terms = press.build_terms('NOW', 'ServiceNow, Inc.')
        assert press.score_article('BREAKING NOW: markets fall', '', terms)[0] == 0
        assert press.score_article('Buy $NOW before earnings', '', terms)[0] >= press.SCORE_THRESHOLD


class TestWordMatch:
    def test_word_boundaries(self):
        assert not press.word_match('Gaza strip', 'gaz')
        assert press.word_match('le gaz russe', 'gaz')
        assert not press.word_match('the senator said', 'nato')
        assert press.word_match('AT&T earnings', 'AT&T')

    def test_pg_pattern(self):
        assert press.pg_word_pattern('Coca-Cola') == r'\mCoca\-Cola\M'
        assert press.pg_word_pattern('AT&T') == r'\mAT&T\M'


class TestSentimentBreakdown:
    def test_same_articles_as_list(self):
        now = datetime(2026, 9, 28)
        arts = [
            {'pub_date': (now - timedelta(days=2)).isoformat(), 'score': 0.5, 'source': 'a.com'},
            {'pub_date': (now - timedelta(days=5)).isoformat(), 'score': -0.5, 'source': 'b.com'},
            {'pub_date': (now - timedelta(days=200)).isoformat(), 'score': 0.9, 'source': 'c.com'},
        ]
        s = press.sentiment_breakdown(arts, [], now=now)
        assert s['articles_count'] == 2 and s['window_days'] == 30
        assert s['positive'] == 50.0 and s['negative'] == 50.0

    def test_falls_back_to_history(self):
        now = datetime(2026, 9, 28)
        arts = [{'pub_date': (now - timedelta(days=200)).isoformat(), 'score': 0.9, 'source': 'c.com'}]
        s = press.sentiment_breakdown(arts, [], now=now)
        assert s['window_days'] is None and s['articles_count'] == 1

    def test_no_data(self):
        assert press.sentiment_breakdown([], []) is None


class TestUnscoredArticlesAndPosts:
    """Constat du 5 octobre 2026 : 17,5 % des articles des 30 derniers jours étaient `deferred` (jamais analysés, score 0,0, type neutre).
    Ils gonflaient la part « neutre + » de la barre. Ils sont désormais écartés des parts et rapportés à part."""

    NOW = datetime(2026, 9, 28)

    def _art(self, days, score, scored=True, source='a.com'):
        return {'pub_date': (self.NOW - timedelta(days=days)).isoformat(), 'score': score if scored else None,
                'scored': scored, 'source': source}

    def test_unscored_articles_are_in_no_share_and_are_counted_apart(self):
        arts = [self._art(1, 0.5), self._art(2, -0.5), self._art(3, 0.0, scored=False), self._art(4, 0.0, scored=False)]
        s = press.sentiment_breakdown(arts, [], now=self.NOW)
        assert s['positive'] == 50.0 and s['negative'] == 50.0 and s['neutral_positive'] == 0.0
        assert s['articles_count'] == 2 and s['unscored_count'] == 2

    def test_before_the_fix_they_would_have_filled_the_neutral_share(self):
        """Même articles sans le marquage : la part « neutre + » absorberait les non analysés (comportement corrigé)."""
        arts = [dict(self._art(1, 0.5)), dict(self._art(2, -0.5)), {'pub_date': self.NOW.isoformat(), 'score': 0.0, 'source': 'x'},
                {'pub_date': self.NOW.isoformat(), 'score': 0.0, 'source': 'y'}]
        assert press.sentiment_breakdown(arts, [], now=self.NOW)['neutral_positive'] == 50.0

    def test_unscored_social_posts_are_not_counted_as_sentiment(self):
        posts = [{'score': 0.4, 'source': 'mastodon', 'scored': True}, {'score': 0.0, 'source': 'bluesky', 'scored': False},
                 {'score': 0.0, 'source': 'telegram', 'scored': False}]
        s = press.sentiment_breakdown([], posts, now=self.NOW)
        assert s['social_count'] == 1 and s['unscored_count'] == 2 and s['positive'] == 100.0 and s['sources_count'] == 1

    def test_only_unscored_data_gives_zero_shares_not_nothing(self):
        s = press.sentiment_breakdown([self._art(1, 0.0, scored=False)], [], now=self.NOW)
        assert s is not None and s['unscored_count'] == 1 and s['articles_count'] == 0
        assert all(s[k] == 0.0 for k in ('positive', 'neutral_positive', 'neutral_negative', 'negative'))

    def test_unscored_are_counted_over_the_same_window_as_the_bar(self):
        arts = [self._art(1, 0.5), self._art(2, 0.0, scored=False), self._art(200, 0.0, scored=False)]
        assert press.sentiment_breakdown(arts, [], now=self.NOW)['unscored_count'] == 1, 'celui de 200 jours est hors fenêtre'
        old_only = [self._art(200, 0.9), self._art(210, 0.0, scored=False)]
        s = press.sentiment_breakdown(old_only, [], now=self.NOW)
        assert s['window_days'] is None and s['unscored_count'] == 1, 'repli sur l\'historique : même fenêtre pour les non analysés'

    def test_old_shaped_rows_without_the_marker_still_work(self):
        arts = [{'pub_date': self.NOW.isoformat(), 'score': 0.5, 'source': 'a'}]
        s = press.sentiment_breakdown(arts, [{'score': -0.5, 'source': 's'}], now=self.NOW)
        assert s['unscored_count'] == 0 and s['articles_count'] == 1 and s['social_count'] == 1


class _FakeDb:
    def __init__(self, rows):
        self.rows = rows
        self.queries = []

    def execute_query(self, sql, params=()):
        self.queries.append(sql)
        return self.rows


def _article_row(title, model, score=0.0, kind='neutral', confidence=None, roberta=None):
    return {'id': 1, 'title': title, 'content': 'Intel shares rose.', 'link': 'https://ex.com/a', 'pub_date': datetime(2026, 9, 27),
            'feed_url': 'https://www.reuters.com/feed', 'sentiment_score': score, 'roberta_score': roberta,
            'detailed_sentiment': None, 'sentiment_type': kind, 'analysis_model': model, 'sentiment_confidence': confidence}


class TestSearchMarksUnscored:
    TERMS = press.build_terms('INTC', 'Intel Corporation')

    def test_a_deferred_article_has_no_score_and_no_sentiment_label(self):
        db = _FakeDb([_article_row('Intel posts record earnings', 'deferred')])
        art = press.search_articles(db, self.TERMS, now=datetime(2026, 9, 28))[0]
        assert art['scored'] is False and art['score'] is None and art['sentiment'] == ''

    def test_a_row_marked_deferred_but_carrying_a_score_is_considered_analysed(self):
        """Un script de ré-analyse autonome peut avoir écrit les scores sans mettre à jour `analysis_model` : on ne cache pas un vrai score."""
        now = datetime(2026, 9, 28)
        scored = _article_row('Intel posts record earnings', 'deferred', score=0.4, kind='positive')
        assert press.search_articles(_FakeDb([scored]), self.TERMS, now=now)[0]['scored'] is True
        confident = _article_row('Intel posts record earnings', 'deferred', score=0.0, confidence=0.6)
        assert press.search_articles(_FakeDb([confident]), self.TERMS, now=now)[0]['scored'] is True
        by_roberta = _article_row('Intel posts record earnings', 'deferred', score=None, roberta=-0.3)
        art = press.search_articles(_FakeDb([by_roberta]), self.TERMS, now=now)[0]
        assert art['scored'] is True and art['score'] == -0.3

    def test_the_exact_shape_of_a_never_analysed_article_is_unscored(self):
        """Forme réelle d'un article `deferred` en production (relevé du 6 octobre : 48 233 lignes) : le gestionnaire RSS écrit score 0,0,
        confiance 0,0 ET roberta_score 0,0 (non NULL) : « roberta_score non nul » ne prouve rien, une valeur non nulle oui."""
        row = _article_row('Intel posts record earnings', 'deferred', score=0.0, kind='neutral', confidence=0.0, roberta=0.0)
        art = press.search_articles(_FakeDb([row]), self.TERMS, now=datetime(2026, 9, 28))[0]
        assert art['scored'] is False and art['score'] is None

    def test_a_deferred_row_with_a_nonzero_roberta_score_but_a_zero_sentiment_score_uses_the_roberta_score(self):
        row = _article_row('Intel posts record earnings', 'deferred', score=0.0, kind='neutral', confidence=0.0, roberta=-0.3)
        art = press.search_articles(_FakeDb([row]), self.TERMS, now=datetime(2026, 9, 28))[0]
        assert art['scored'] is True and art['score'] == -0.3

    def test_an_analysed_article_keeps_its_score(self):
        db = _FakeDb([_article_row('Intel posts record earnings', 'roberta_multilingual', score=0.4, kind='positive')])
        art = press.search_articles(db, self.TERMS, now=datetime(2026, 9, 28))[0]
        assert art['scored'] is True and art['score'] == 0.4 and art['sentiment'] == 'positive'

    def test_a_row_without_analysis_model_is_considered_analysed(self):
        row = _article_row('Intel posts record earnings', None, score=0.2, kind='positive')
        art = press.search_articles(_FakeDb([row]), self.TERMS, now=datetime(2026, 9, 28))[0]
        assert art['scored'] is True and art['score'] == 0.2, 'les anciennes lignes sans modèle ne sont pas écartées'

    def test_the_candidate_query_reads_the_analysis_model(self):
        db = _FakeDb([])
        press.search_articles(db, self.TERMS, now=datetime(2026, 9, 28))
        assert all('analysis_model' in q for q in db.queries)

    def test_social_posts_at_zero_neutral_without_confidence_are_marked_unscored(self):
        def row(title, score, source, kind, conf):
            return {'title': title, 'content': title + ' shares', 'sentiment_score': score, 'source_type': source,
                    'sentiment_type': kind, 'sentiment_confidence': conf}
        rows = [row('Intel up', 0.0, 'mastodon', 'neutral', 0.0), row('Intel down', -0.6, 'bluesky', 'negative', 0.8),
                row('Intel flat', 0.0, 'telegram', None, None),
                row('Intel steady', 0.0, 'reddit', 'neutral', 0.15)]          # analysé : la boucle écrit au moins 0,15
        posts = press.search_social(_FakeDb(rows), self.TERMS, now=datetime(2026, 9, 28))
        assert [(p['source'], p['scored']) for p in posts] == [('mastodon', False), ('bluesky', True), ('telegram', False), ('reddit', True)]


PG_URL = os.environ.get('INVESTO_TEST_PG_URL')


@pytest.mark.skipif(not PG_URL, reason='INVESTO_TEST_PG_URL non defini')
def test_search_articles_postgresql():
    import psycopg2
    from Flask.database_pg import PostgresDatabaseManager

    conn = psycopg2.connect(PG_URL)
    cur = conn.cursor()
    cur.execute("DROP TABLE IF EXISTS articles; DROP TABLE IF EXISTS social_posts")
    cur.execute("""CREATE TABLE articles (id SERIAL PRIMARY KEY, title TEXT, content TEXT, link TEXT,
        pub_date TIMESTAMP, feed_url TEXT, sentiment_score REAL, roberta_score REAL,
        detailed_sentiment TEXT, sentiment_type TEXT, analysis_model TEXT, sentiment_confidence REAL)""")
    cur.execute("""CREATE TABLE social_posts (id SERIAL PRIMARY KEY, title TEXT, content TEXT,
        pub_date TIMESTAMP, sentiment_score REAL, source_type TEXT, sentiment_type TEXT, sentiment_confidence REAL)""")
    now = datetime.utcnow()
    for i, (title, content, days) in enumerate([
        ('Intel posts record earnings', 'Intel shares rose.', 2),
        ('Artificial intelligence boom', 'intelligence and chips', 1),
        ('Old Intel story', 'Intel history', 400),
    ]):
        cur.execute("INSERT INTO articles (title, content, link, pub_date, feed_url, sentiment_score) "
                    "VALUES (%s, %s, %s, %s, 'https://www.reuters.com/feed', 0.3)",
                    (title, content, 'https://ex.com/%d' % i, now - timedelta(days=days)))
    cur.execute("INSERT INTO articles (title, content, link, pub_date, feed_url, sentiment_score, sentiment_type, analysis_model) "
                "VALUES ('Intel deferred note', 'Intel shares', 'https://ex.com/d', %s, 'https://www.reuters.com/feed', 0.0, 'neutral', 'deferred')",
                (now - timedelta(hours=1),))
    cur.execute("INSERT INTO social_posts (title, content, pub_date, sentiment_score, source_type, sentiment_type, sentiment_confidence) VALUES "
                "('Intel up', 'Intel shares rose', %s, 0.0, 'mastodon', 'neutral', 0.0), ('Intel down', 'Intel shares fell', %s, -0.6, 'bluesky', 'negative', 0.8)",
                (now - timedelta(hours=2), now - timedelta(hours=3)))
    conn.commit()
    try:
        db = PostgresDatabaseManager.__new__(PostgresDatabaseManager)
        db.db_url = PG_URL
        arts = press.search_articles(db, press.build_terms('INTC', 'Intel Corporation'))
        titles = [a['title'] for a in arts]
        assert titles == ['Intel deferred note', 'Intel posts record earnings', 'Old Intel story']
        assert arts[2]['historical'] is True
        assert arts[0]['scored'] is False and arts[0]['score'] is None and arts[1]['scored'] is True
        posts = press.search_social(db, press.build_terms('INTC', 'Intel Corporation'))
        assert sorted((p['source'], p['scored']) for p in posts) == [('bluesky', True), ('mastodon', False)]
        s = press.sentiment_breakdown(arts, posts)
        assert s['unscored_count'] == 2 and s['positive'] == 50.0 and s['negative'] == 50.0 and s['neutral_positive'] == 0.0
    finally:
        cur.execute("DROP TABLE articles; DROP TABLE social_posts")
        conn.commit()
        conn.close()
