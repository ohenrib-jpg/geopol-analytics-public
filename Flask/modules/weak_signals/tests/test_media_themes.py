"""
Mesures de médias (MED-1 ton, MED-2 part) par thème : lecture du corpus de presse (mémoire ; PostgreSQL réel avec
ARCHIVE_TEST_DATABASE_URL, schéma propre au test) et enregistreur. Les valeurs attendues sont COMPTÉES SUR LE PAPIER à partir de
corpus posés à la main, pas calculées par le code testé.
"""

import os
import statistics
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest

from Flask.modules.weak_signals import detect, recorders, registry, runner
from Flask.modules.weak_signals.media_store import MemoryMediaStore, PgMediaStore
from Flask.modules.weak_signals.store import MemorySignalStore

NOW = datetime(2026, 10, 8, 14, 0, tzinfo=timezone.utc)               # un jeudi
TODAY = NOW.date()


def D(month, day):
    return date(2026, month, day)


# --- lecture du corpus : mêmes réponses en mémoire et sur PostgreSQL ---------------------------------------------------------

# (id, instant de publication, modèle d'analyse, classe d'origine, flux)
ARTICLES = [
    (1, datetime(2026, 10, 5, 8, 0), 'roberta_multilingual', 'positive', 'feedA'),
    (2, datetime(2026, 10, 5, 9, 0), 'roberta_multilingual', 'negative', 'feedA'),
    (3, datetime(2026, 10, 5, 10, 0), 'roberta_multilingual', 'neutral_positive', 'feedB'),
    (4, datetime(2026, 10, 5, 23, 59, 59), 'roberta_multilingual', 'negative', 'feedB'),        # dernière seconde du 5
    (5, datetime(2026, 10, 5, 11, 0), 'deferred', 'neutral', 'feedC'),                          # modèle écarté
    (6, datetime(2026, 10, 5, 12, 0), 'roberta_multilingual', 'positive', 'feedC'),             # deux thèmes
    (7, datetime(2026, 10, 6, 0, 0, 0), 'roberta_multilingual', 'negative', 'feedA'),           # première seconde du 6
    (8, datetime(2026, 10, 6, 6, 0), 'roberta_multilingual', None, 'feedA'),                    # analysé, classe absente
    (9, datetime(2026, 10, 6, 7, 0), 'traditional_enhanced', 'negative', 'feedD'),              # modèle de repli écarté
    (10, datetime(2026, 10, 7, 9, 0), 'roberta_multilingual', 'positive', 'feedA'),
    (11, datetime(2026, 10, 4, 9, 0), 'roberta_multilingual', 'positive', 'feedA'),             # avant la fenêtre
    (12, datetime(2026, 10, 8, 9, 0), 'roberta_multilingual', 'negative', 'feedB'),             # après la fenêtre
]
# (article, thème, confiance)
THEMES = [(1, 'china', 0.9), (2, 'china', 0.6), (2, 'nuclear', 0.5), (3, 'china', 0.49), (4, 'china', 0.8), (5, 'china', 0.9),
          (6, 'china', 0.7), (6, 'nuclear', 0.95), (7, 'nuclear', 0.5), (8, 'china', 0.6), (10, 'china', 0.5), (1, 'china', 0.9),
          (11, 'china', 0.9), (12, 'china', 0.9)]

EXPECTED_DAYS = [{'day': D(10, 5), 'total': 5, 'feeds': 3, 'tagged': 4},
                 {'day': D(10, 6), 'total': 2, 'feeds': 1, 'tagged': 2},
                 {'day': D(10, 7), 'total': 1, 'feeds': 1, 'tagged': 1}]
EXPECTED_THEME_DAYS = [{'day': D(10, 5), 'theme': 'china', 'n': 4, 'pos': 2, 'neg': 2, 'rated': 4},
                       {'day': D(10, 5), 'theme': 'nuclear', 'n': 2, 'pos': 1, 'neg': 1, 'rated': 2},
                       {'day': D(10, 6), 'theme': 'china', 'n': 1, 'pos': 0, 'neg': 0, 'rated': 0},
                       {'day': D(10, 6), 'theme': 'nuclear', 'n': 1, 'pos': 0, 'neg': 1, 'rated': 1},
                       {'day': D(10, 7), 'theme': 'china', 'n': 1, 'pos': 1, 'neg': 0, 'rated': 1}]


def memory_store():
    return MemoryMediaStore([{'id': i, 'pub_date': when.date(), 'analysis_model': model, 'detailed_sentiment': cls, 'feed_url': feed}
                             for i, when, model, cls, feed in ARTICLES], THEMES)


@pytest.fixture(params=['memoire'] + (['postgresql'] if os.environ.get('ARCHIVE_TEST_DATABASE_URL') else []))
def media(request):
    if request.param == 'memoire':
        yield memory_store()
        return
    import psycopg2
    url = os.environ['ARCHIVE_TEST_DATABASE_URL']
    schema = 'media_' + uuid.uuid4().hex[:8]
    setup = psycopg2.connect(url)
    cur = setup.cursor()
    cur.execute(f'CREATE SCHEMA {schema}')
    cur.execute(f'SET search_path TO {schema}')
    cur.execute('CREATE TABLE articles (id INTEGER PRIMARY KEY, pub_date TIMESTAMP, analysis_model TEXT, detailed_sentiment TEXT, feed_url TEXT)')
    cur.execute('CREATE TABLE theme_analyses (id SERIAL PRIMARY KEY, article_id INTEGER, theme_id TEXT, confidence REAL)')   # sans clé d'unicité, comme en production
    cur.executemany('INSERT INTO articles VALUES (%s, %s, %s, %s, %s)', ARTICLES)
    cur.executemany('INSERT INTO theme_analyses (article_id, theme_id, confidence) VALUES (%s, %s, %s)', THEMES)
    setup.commit()
    setup.close()

    def connect():
        conn = psycopg2.connect(url)
        conn.cursor().execute(f'SET search_path TO {schema}')
        return conn
    yield PgMediaStore(connect=connect)
    drop = psycopg2.connect(url)
    drop.cursor().execute(f'DROP SCHEMA {schema} CASCADE')
    drop.commit()
    drop.close()


def test_day_counts_keep_only_the_analysed_articles_of_the_window_and_count_each_tagged_article_once(media):
    assert media.day_counts(D(10, 5), D(10, 7)) == EXPECTED_DAYS
    assert media.day_counts(D(10, 5), D(10, 8))[-1] == {'day': D(10, 8), 'total': 1, 'feeds': 1, 'tagged': 1}       # `until` est inclus
    assert media.day_counts(D(10, 4), D(10, 4)) == [{'day': D(10, 4), 'total': 1, 'feeds': 1, 'tagged': 1}]
    assert media.day_counts(D(9, 1), D(9, 30)) == []
    # seuil de 0,9 : article 1 (0,9, doublon) et article 6 (0,95) le 5 ; personne ensuite (0,5 et 0,6) ; REAL 0,9 doit passer un seuil de 0,9
    assert [r['tagged'] for r in media.day_counts(D(10, 5), D(10, 7), min_confidence=0.9)] == [2, 0, 0]


def test_theme_days_use_the_original_classes_a_confidence_of_half_and_one_article_once_per_theme(media):
    assert media.theme_days(D(10, 5), D(10, 7)) == EXPECTED_THEME_DAYS
    assert {r['theme'] for r in media.theme_days(D(10, 5), D(10, 7), min_confidence=0.9)} == {'china', 'nuclear'}
    only_high = media.theme_days(D(10, 5), D(10, 5), min_confidence=0.9)
    assert [(r['theme'], r['n']) for r in only_high] == [('china', 1), ('nuclear', 1)]        # article 1 (0,9, doublon) et article 6 (0,95)
    assert media.theme_days(D(10, 5), D(10, 5), model='deferred') == [{'day': D(10, 5), 'theme': 'china', 'n': 1, 'pos': 0, 'neg': 0, 'rated': 0}]


def test_rows_are_plain_integers_and_dates(media):
    for row in media.theme_days(D(10, 5), D(10, 7)) + media.day_counts(D(10, 5), D(10, 7)):
        assert isinstance(row['day'], date) and all(type(v) is int for k, v in row.items() if k not in ('day', 'theme'))


# --- enregistreur --------------------------------------------------------------------------------------------------------------

CHINA = {D(10, 1): (12, 3, 6), D(10, 2): (15, 6, 3), D(10, 4): (10, 5, 5), D(10, 5): (4, 1, 3), D(10, 6): (20, 10, 0),
         D(10, 7): (11, 0, 11), D(10, 8): (14, 7, 7)}
MIGRATION = {D(10, 1): (3, 1, 1), D(10, 2): (4, 1, 2), D(10, 4): (5, 2, 2), D(10, 5): (2, 0, 1), D(10, 6): (6, 3, 0),
             D(10, 7): (4, 1, 1), D(10, 8): (5, 2, 1)}              # le 3 octobre : l'étiquetage n'a pas tourné (aucun article étiqueté)


def corpus(today=TODAY, total=100):
    """Du 28 septembre au 8 octobre : `total` articles par jour, dont ceux que les tableaux CHINA et MIGRATION étiquettent (sans autre
    classe que positif, négatif ou neutre positif), deux articles de confiance 0,3 et trois `deferred` qui ne doivent rien changer."""
    articles, themes, next_id = [], [], [1]

    def add(day, model, cls, feed):
        i = next_id[0]
        next_id[0] += 1
        articles.append({'id': i, 'pub_date': day, 'analysis_model': model, 'detailed_sentiment': cls, 'feed_url': feed})
        return i

    day = D(9, 28)
    while day <= today:
        used = 0
        for theme, table in (('china', CHINA), ('migration', MIGRATION)):
            n, pos, neg = table.get(day, (0, 0, 0))
            classes = ['positive'] * pos + ['negative'] * neg + ['neutral_positive'] * (n - pos - neg)
            for k, cls in enumerate(classes):
                themes.append((add(day, 'roberta_multilingual', cls, f'feed{k % 7}'), theme, 0.9))
                used += 1
        for _ in range(2):                                           # confiance trop faible : jamais compté dans le thème
            themes.append((add(day, 'roberta_multilingual', 'negative', 'feed8'), 'china', 0.3))
            used += 1
        for _ in range(3):                                           # `deferred` : hors du corpus mesuré
            themes.append((add(day, 'deferred', 'neutral', 'feed9'), 'china', 0.9))
        while used < total:
            add(day, 'roberta_multilingual', 'neutral_negative', 'feed0')
            used += 1
        day += timedelta(days=1)
    return MemoryMediaStore(articles, themes)


def record(store, now=NOW):
    obs, info = recorders.collect_media_themes(recorders.Context(now=now, media=store))
    return {(o.metric, o.subject, o.day): o for o in obs}, info


def test_the_daily_theme_series_are_hand_counted_with_the_gap_left_open():
    got, info = record(corpus())
    share = lambda d: got[('med.theme_share', 'theme:china', d)].value                     # noqa: E731
    assert {d: share(d) for d in (D(10, 1), D(10, 2), D(10, 4), D(10, 5), D(10, 6), D(10, 7), D(10, 8))} == {
        D(10, 1): 12.0, D(10, 2): 15.0, D(10, 4): 10.0, D(10, 5): 4.0, D(10, 6): 20.0, D(10, 7): 11.0, D(10, 8): 14.0}
    assert ('med.theme_share', 'theme:china', D(10, 3)) not in got and ('med.tone', 'theme:china', D(10, 3)) not in got       # trou, pas zéro
    assert not any(day < D(10, 1) for _, _, day in got)                                     # avant la mise en service : aucune valeur
    tone = {d: got[('med.tone', 'theme:china', d)].value for d in (D(10, 1), D(10, 2), D(10, 4), D(10, 6), D(10, 7), D(10, 8))}
    assert tone == {D(10, 1): -0.25, D(10, 2): 0.2, D(10, 4): 0.0, D(10, 6): 0.5, D(10, 7): -1.0, D(10, 8): 0.0}
    assert ('med.tone', 'theme:china', D(10, 5)) not in got                                 # 4 articles : sous le minimum de 10
    assert got[('med.tone', 'theme:china', D(10, 1))].n == 12 and got[('med.theme_share', 'theme:china', D(10, 1))].n == 100
    assert info['start'] == '2026-10-01' and info['gaps'] == ['2026-10-03'] and info['covered_days'] == 7


def test_the_three_day_theme_needs_three_covered_days_and_sums_its_window():
    got, _ = record(corpus())
    series = {d: o for (m, s, d), o in got.items() if s == 'theme:migration' and m == 'med.theme_share'}
    assert sorted(series) == [D(10, 6), D(10, 7), D(10, 8)]            # toute fenêtre qui touche le 3 octobre ou l'avant-début est absente
    assert series[D(10, 6)].value == pytest.approx(100 * 13 / 300) and series[D(10, 7)].value == pytest.approx(100 * 12 / 300)
    assert series[D(10, 8)].value == pytest.approx(100 * 15 / 300)
    assert series[D(10, 6)].quality['window_days'] == 3 and series[D(10, 6)].quality['articles'] == 13 and series[D(10, 6)].quality['total'] == 300
    tone = {d: o.value for (m, s, d), o in got.items() if s == 'theme:migration' and m == 'med.tone'}
    assert tone == {D(10, 6): pytest.approx(2 / 13), D(10, 7): pytest.approx(2 / 12), D(10, 8): pytest.approx(4 / 15)}
    assert got[('med.tone', 'theme:migration', D(10, 6))].n == 13
    assert got[('med.tone', 'theme:migration', D(10, 6))].quality['positive'] == 5 and got[('med.tone', 'theme:migration', D(10, 6))].quality['negative'] == 3


def test_only_the_current_day_is_partial_and_the_feed_count_is_the_one_of_the_day():
    got, _ = record(corpus())
    partial = sorted((s, d) for (m, s, d), o in got.items() if o.quality.get('partial'))
    assert {d for _, d in partial} == {D(10, 8)} and {s for s, _ in partial} == {'theme:china', 'theme:migration'}
    # flux distincts des articles analysés du 7 : feed0 à feed6 (les 11 articles du thème), feed8 (confiance faible) ; feed9 (`deferred`) n'y est pas
    assert got[('med.theme_share', 'theme:china', D(10, 7))].quality['feeds'] == 8


def test_themes_that_are_not_measured_are_reported_never_invented():
    store = corpus()
    # deux articles NON étiquetés du 7 octobre (jour déjà couvert) reçoivent un thème exclu et un thème inconnu : la couverture ne change pas
    fillers = [a['id'] for a in store.articles if a['pub_date'] == D(10, 7) and a['detailed_sentiment'] == 'neutral_negative'
               and a['feed_url'] == 'feed0'][:2]
    store.themes.append((fillers[0], 'rare_earth', 0.9))
    store.themes.append((fillers[1], 'inconnu', 0.9))
    got, info = record(store)
    assert not any(s in ('theme:rare-earth', 'theme:inconnu') for _, s, _ in got)
    assert info['unlisted'] == ['inconnu']                                                        # rare_earth est exclue en connaissance de cause
    assert 'cyber_info' in info['absent'] and 'china' not in info['absent'] and 'cyber_info' not in info['themes']
    assert info['themes']['china'] == {'window': 1, 'share_days': 7, 'tone_days': 6}
    assert info['themes']['migration'] == {'window': 3, 'share_days': 3, 'tone_days': 3}
    assert {s for _, s, _ in got} == {'theme:china', 'theme:migration'}


def test_without_any_covered_day_nothing_is_recorded_and_a_missing_store_is_reported():
    empty = MemoryMediaStore([{'id': 1, 'pub_date': D(10, 7), 'analysis_model': 'roberta_multilingual', 'detailed_sentiment': 'positive',
                               'feed_url': 'f'}] * 1, [])
    got, info = record(empty)
    assert got == {} and info['start'] is None and info['covered_days'] == 0
    assert recorders.collect_media_themes(recorders.Context(now=NOW)) == ([], {'absent': True})
    barely = corpus(total=100)                                  # 1 article étiqueté sur 100 = 1 % : couvert ; 0,5 % : non couvert
    assert recorders.COVERAGE_MIN_SHARE == 0.01


def test_a_day_is_covered_from_one_percent_of_tagged_articles():
    def one_day(tagged, total=200):
        articles = [{'id': i, 'pub_date': D(10, 7), 'analysis_model': 'roberta_multilingual', 'detailed_sentiment': 'positive', 'feed_url': 'f'}
                    for i in range(total)]
        return MemoryMediaStore(articles, [(i, 'china', 0.9) for i in range(tagged)])
    assert record(one_day(2))[1]['covered_days'] == 1            # 2 sur 200 = 1 %
    assert record(one_day(1))[1]['covered_days'] == 0            # 1 sur 200 = 0,5 %


def one_theme_corpus(n_articles, classes, feeds_by_day=None, days=(D(10, 7), D(10, 8)), total=100):
    """Deux jours couverts ; `n_articles` articles du thème `china` par jour, de classes `classes` (liste complétée par des None)."""
    articles, themes, nid = [], [], 1
    for day in days:
        feeds = (feeds_by_day or {}).get(day, 3)
        for k in range(total):
            cls = classes[k] if k < n_articles and k < len(classes) else None if k < n_articles else 'neutral_negative'
            articles.append({'id': nid, 'pub_date': day, 'analysis_model': 'roberta_multilingual', 'detailed_sentiment': cls,
                             'feed_url': f'feed{k % feeds}'})
            if k < n_articles:
                themes.append((nid, 'china', 0.9))
            nid += 1
    return MemoryMediaStore(articles, themes)


def test_the_tone_needs_ten_rated_articles_exactly():
    nine = record(one_theme_corpus(9, ['positive'] * 9))[0]
    ten = record(one_theme_corpus(10, ['positive'] * 10))[0]
    assert ('med.tone', 'theme:china', D(10, 8)) not in nine and ('med.theme_share', 'theme:china', D(10, 8)) in nine
    assert ten[('med.tone', 'theme:china', D(10, 8))].value == 1.0


def test_the_tone_counts_rated_articles_not_all_the_articles_of_the_theme():
    """14 articles du thème, dont 2 sans classe : la part se calcule sur les 12 classés (8 positifs, 4 négatifs) = 1/3, pas sur 14."""
    got, _ = record(one_theme_corpus(14, ['positive'] * 8 + ['negative'] * 4))
    obs = got[('med.tone', 'theme:china', D(10, 8))]
    assert obs.value == pytest.approx(4 / 12) and obs.n == 12 and obs.quality['rated'] == 12 and obs.quality['articles'] == 14
    # 10 articles du thème mais aucun classé : une part existe, pas de ton
    got, _ = record(one_theme_corpus(10, []))
    assert ('med.tone', 'theme:china', D(10, 8)) not in got and ('med.theme_share', 'theme:china', D(10, 8)) in got


def test_the_feed_count_is_the_one_of_the_last_day_of_the_window():
    """Migration sur 3 jours : le nombre de flux est celui du jour lu (le 8, 5 flux), pas celui du premier jour de la fenêtre (le 6, 2 flux)."""
    days = (D(10, 6), D(10, 7), D(10, 8))
    articles, themes, nid = [], [], 1
    for day, feeds in zip(days, (2, 3, 5)):
        for k in range(60):
            articles.append({'id': nid, 'pub_date': day, 'analysis_model': 'roberta_multilingual', 'detailed_sentiment': 'positive',
                             'feed_url': f'feed{k % feeds}'})
            if k < 4:
                themes.append((nid, 'migration', 0.9))
            nid += 1
    got, _ = record(MemoryMediaStore(articles, themes))
    assert got[('med.theme_share', 'theme:migration', D(10, 8))].quality['feeds'] == 5
    assert got[('med.theme_share', 'theme:migration', D(10, 8))].quality['articles'] == 12


def test_the_series_never_look_further_back_than_the_recent_window():
    assert recorders.MEDIA_RECENT_DAYS == 60
    store = corpus()
    seen = []
    original = store.day_counts
    store.day_counts = lambda since, until, **kw: (seen.append((since, until)), original(since, until, **kw))[1]
    record(store)
    assert seen == [(TODAY - timedelta(days=60), TODAY)]


def reference_z(values, x, floor):
    """Écart robuste calculé à la main : 0,6745 x (x - médiane) / max(MAD, plancher)."""
    med = statistics.median(values)
    mad = statistics.median(abs(v - med) for v in values)
    return 0.6744897501960817 * (x - med) / max(mad, floor)


def test_a_sudden_rise_of_a_theme_share_is_an_active_signal_with_the_hand_computed_z():
    """40 jours à 10, 12, 11, 13 ou 9 articles sur 100 (période de 5 jours), puis 30 articles trois jours de suite."""
    pattern = [10, 12, 11, 13, 9]
    table = {}
    day, k = D(8, 25), 0
    while day <= D(10, 5):
        table[day] = (pattern[k % 5], 0, 0)
        day += timedelta(days=1)
        k += 1
    for d in (D(10, 6), D(10, 7), D(10, 8)):
        table[d] = (30, 0, 0)
    original = dict(CHINA)
    CHINA.clear()
    CHINA.update(table)
    try:
        store = corpus()
    finally:
        CHINA.clear()
        CHINA.update(original)
    # le corpus de `corpus()` ne couvre que les 11 derniers jours : on le prolonge par le même mécanisme sur 50 jours
    store = _long_corpus(table)
    got, _ = record(store)
    series = {d: o.value for (m, s, d), o in got.items() if m == 'med.theme_share' and s == 'theme:china'}
    metric = registry.BY_ID['med.theme_share']
    reference = [series[D(10, 6) - timedelta(days=i)] for i in range(1, 29)]
    first = detect.read_day(series, D(10, 6), **metric.detect_kwargs())
    assert first.status == detect.OK
    assert first.z == pytest.approx(reference_z(reference, 30.0, metric.floor_abs))
    assert first.z > 3.5
    reading, cls = detect.detect(series, D(10, 8), **metric.detect_kwargs())
    assert cls.level in ('active', 'extreme') and cls.direction == 'up'


def _long_corpus(china_table, total=100):
    articles, themes, next_id = [], [], 1
    for day, (n, pos, neg) in sorted(china_table.items()):
        for k in range(total):
            cls = 'positive' if k < pos else 'negative' if k < pos + neg else 'neutral_positive'
            articles.append({'id': next_id, 'pub_date': day, 'analysis_model': 'roberta_multilingual', 'detailed_sentiment': cls, 'feed_url': 'f'})
            if k < n:
                themes.append((next_id, 'china', 0.9))
            next_id += 1
    return MemoryMediaStore(articles, themes)


def test_the_full_pass_records_the_media_series_and_the_detection_reads_them():
    store = MemorySignalStore()
    ctx = recorders.Context(now=NOW, media=corpus())
    report = runner.run(store, ctx)
    # china : 7 parts et 6 tons (le 5 octobre n'a que 4 articles) ; migration : 3 parts et 3 tons
    assert report['recorders']['media_themes']['error'] is None and report['recorders']['media_themes']['observations'] == 19
    assert store.series('med.theme_share', 'theme:china')[D(10, 6)] == 20.0
    assert {r['metric'] for r in report['series'] if r['subject'] == 'theme:china'} == {'med.theme_share', 'med.tone'}
    second = runner.run(store, ctx)
    assert second['observations']['inserted'] == 0 and second['observations']['updated'] == 0


def test_the_media_recorders_fail_alone_without_stopping_the_pass(monkeypatch):
    monkeypatch.setattr(recorders, 'collect_media_themes', lambda c: (_ for _ in ()).throw(RuntimeError('corpus illisible')))
    report = runner.run(MemorySignalStore(), recorders.Context(now=NOW, media=corpus()))
    assert report['ok'] is False and 'media_themes' in report['error'] and 'corpus illisible' in report['error']
    assert report['recorders']['measures_rhythm']['error'] is None


def test_the_registry_describes_both_measures_as_press_lineage_and_not_derived():
    for mid, unit in (('med.tone', 'tone_diff'), ('med.theme_share', 'share_pct')):
        metric = registry.BY_ID[mid]
        assert metric.panel == 'media' and metric.lineage == ('rss',) and metric.family == 'rss' and not metric.derived
        assert metric.unit_key == unit and metric.transform is None and metric.window_days == 28 and metric.min_n == 14
    assert registry.BY_ID['med.tone'].floor_abs == 0.02 and registry.BY_ID['med.theme_share'].floor_abs == 0.005
    assert set(recorders.THEME_WINDOWS) | recorders.EXCLUDED_THEMES == {
        'tensions_USA', 'china', 'conflict_security', 'Middle-East', 'climate_risk', 'nuclear', 'trade_war', 'cyber_info', 'sent_EUROPE',
        'migration', 'energy_transition', 'semiconductor', 'food_water', 'rare_earth'}                          # les 14 thèmes du relevé du 8 octobre
    assert sorted(set(recorders.THEME_WINDOWS.values())) == [1, 3] and sum(1 for w in recorders.THEME_WINDOWS.values() if w == 1) == 8
