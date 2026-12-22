"""
ThemeAnalyzer (Flask/theme_analyzer.py) : étiquetage thématique des articles.

Régressions couvertes :
- un chargement de thèmes vide était mis en cache à vie : plus aucun article
  n'était classé jusqu'au redémarrage du processus ;
- le rattrapage par lots (`tag_articles_batch`) doit être idempotent et ne
  classer que les articles d'id supérieur au point de reprise ;
- la version optimisée (regex précompilées + pré-filtre) doit donner
  exactement les mêmes scores que l'algorithme d'origine.
"""

import re
from datetime import datetime

import pytest

from Flask.database import DatabaseManager
from Flask.theme_analyzer import ThemeAnalyzer


THEMES = (('nuclear', 'Nucleaire'), ('trade', 'Commerce'))


def _set_themes_present(db, present):
    """Retire ou remet les thèmes (simule une base sans thèmes au démarrage)."""
    conn = db.get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM themes")
    if present:
        for tid, name in THEMES:
            cur.execute("INSERT INTO themes (id, name, color, active) VALUES (?, ?, ?, 1)", (tid, name, '#fff'))
    conn.commit()
    conn.close()


@pytest.fixture
def db(tmp_path):
    manager = DatabaseManager(str(tmp_path / 'themes.db'))
    conn = manager.get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM themes")
    cur.execute("DELETE FROM theme_analyses")
    # absente du schéma SQLite de base (créée par les migrations en production)
    cur.execute("""CREATE TABLE IF NOT EXISTS theme_keywords_weighted (
        id INTEGER PRIMARY KEY AUTOINCREMENT, theme_id TEXT NOT NULL, keyword TEXT NOT NULL,
        weight REAL DEFAULT 1.0, category TEXT DEFAULT 'primary')""")
    for tid, name in THEMES:
        cur.execute("INSERT INTO themes (id, name, color, active) VALUES (?, ?, ?, 1)", (tid, name, '#fff'))
    for tid, word, weight in (('nuclear', 'uranium', 2.0), ('nuclear', 'enrichment', 1.5), ('nuclear', 'iaea', 1.5),
                              ('trade', 'tariff', 2.0), ('trade', 'export ban', 1.5)):
        cur.execute("INSERT INTO theme_keywords_weighted (theme_id, keyword, weight, category) VALUES (?, ?, ?, 'primary')",
                    (tid, word, weight))
    conn.commit()
    conn.close()
    return manager


def _add_article(db, title, content=''):
    conn = db.get_connection()
    cur = conn.cursor()
    cur.execute("INSERT INTO articles (title, content, link, pub_date) VALUES (?, ?, ?, ?)",
                (title, content, 'http://x/' + title, datetime.now().strftime('%Y-%m-%d %H:%M:%S')))
    article_id = cur.lastrowid
    conn.commit()
    conn.close()
    return article_id


def _tags(db):
    conn = db.get_connection()
    rows = conn.cursor().execute("SELECT article_id, theme_id FROM theme_analyses").fetchall()
    conn.close()
    out = {}
    for article_id, theme_id in rows:
        out.setdefault(article_id, set()).add(theme_id)
    return out


def _reference_scores(analyzer, text, title=''):
    """Algorithme d'origine (re.findall sans précompilation ni pré-filtre)."""
    full_text = f"{title} {text}".lower()
    results = {}
    for theme_id, info in analyzer._get_themes_with_keywords().items():
        weighted, matches = 0.0, 0
        for kw in info['keywords']:
            n = len(re.findall(r'\b' + re.escape(kw['word'].lower()) + r'\b', full_text))
            if n:
                matches += 1
                weighted += min(n * 0.3, 1.0) * kw.get('weight', 1.0)
        if weighted > 0:
            conf = min(min(weighted / 2.0, 1.0) * 0.6 + min(matches / 3.0, 1.0) * 0.4, 1.0)
            results[theme_id] = round(conf, 4)
    return results


@pytest.mark.parametrize('title,text', [
    ('Iran uranium enrichment talks', 'The IAEA reported uranium stocks. Uranium again, enrichment too.'),
    ('New tariff on steel', 'An export ban and a tariff were announced; tariffs rise.'),
    ('Weather', 'Sunny with a chance of rain'),
    ('Mixed', 'uranium tariff export ban'),
    ('Substring only', 'uraniumite and tariffs are not whole words'),
])
def test_optimised_scores_match_original_algorithm(db, title, text):
    analyzer = ThemeAnalyzer(db)
    assert analyzer.analyze_article(text, title) == _reference_scores(analyzer, text, title)


def test_empty_theme_load_is_not_cached(db):
    """Base sans thèmes au premier appel : l'analyseur doit réessayer ensuite."""
    _set_themes_present(db, False)
    analyzer = ThemeAnalyzer(db)
    assert analyzer.analyze_article('uranium enrichment IAEA') == {}

    _set_themes_present(db, True)
    assert 'nuclear' in analyzer.analyze_article('uranium enrichment IAEA')


def test_tag_articles_batch_tags_only_newer_articles_and_is_idempotent(db):
    old = _add_article(db, 'uranium enrichment IAEA')           # avant le point de reprise
    watermark = old
    nuclear = _add_article(db, 'IAEA uranium enrichment inspection')
    trade = _add_article(db, 'tariff and export ban on chips', 'tariff')
    none = _add_article(db, 'Local football results')

    analyzer = ThemeAnalyzer(db)
    result = analyzer.tag_articles_batch(after_id=watermark, batch_size=100)

    assert result['scanned'] == 3 and result['tagged'] == 2 and result['last_id'] == none
    tags = _tags(db)
    assert tags[nuclear] == {'nuclear'} and tags[trade] == {'trade'}
    assert old not in tags and none not in tags

    again = analyzer.tag_articles_batch(after_id=watermark, batch_size=100)
    assert again['scanned'] == 3 and again['tagged'] == 0
    assert sum(len(v) for v in _tags(db).values()) == 2, "aucun doublon à la ré-exécution"


def test_tag_articles_batch_pages_with_the_returned_watermark(db):
    ids = [_add_article(db, f'uranium enrichment IAEA #{i}') for i in range(5)]
    analyzer = ThemeAnalyzer(db)
    first = analyzer.tag_articles_batch(after_id=0, batch_size=2)
    second = analyzer.tag_articles_batch(after_id=first['last_id'], batch_size=2)
    third = analyzer.tag_articles_batch(after_id=second['last_id'], batch_size=2)
    last = analyzer.tag_articles_batch(after_id=third['last_id'], batch_size=2)
    assert [first['scanned'], second['scanned'], third['scanned'], last['scanned']] == [2, 2, 1, 0]
    assert set(_tags(db)) == set(ids)


def test_tag_articles_batch_without_themes_reports_error(db):
    _set_themes_present(db, False)
    _add_article(db, 'uranium')
    result = ThemeAnalyzer(db).tag_articles_batch(after_id=0)
    assert result['error'] == 'no_themes' and result['scanned'] == 0


# ── Réparation des étiquettes posées sur de mauvais articles (bug lastrowid) ──

SINCE = '2026-04-23'


def _article_at(db, title, content, created_at):
    conn = db.get_connection()
    cur = conn.cursor()
    cur.execute("INSERT INTO articles (title, content, link, pub_date, created_at) VALUES (?, ?, ?, ?, ?)",
                (title, content, 'http://x/%s/%s' % (title, created_at), created_at, created_at))
    article_id = cur.lastrowid
    conn.commit()
    conn.close()
    return article_id


def _tag_at(db, article_id, theme_id, created_at):
    conn = db.get_connection()
    conn.cursor().execute("INSERT INTO theme_analyses (article_id, theme_id, confidence, created_at) VALUES (?, ?, 0.8, ?)",
                          (article_id, theme_id, created_at))
    conn.commit()
    conn.close()


@pytest.fixture
def damaged(db):
    """Cas : mauvaise étiquette, étiquette sans objet, étiquette correcte, article ingéré après la date."""
    wrong = _article_at(db, 'IAEA uranium enrichment', 'uranium', '2026-03-01 10:00:00')
    _tag_at(db, wrong, 'trade', '2026-05-10 08:00:00')              # thèmes d'un autre article, posés par le bug
    nothing = _article_at(db, 'Local football results', '', '2026-03-02 10:00:00')
    _tag_at(db, nothing, 'nuclear', '2026-06-01 08:00:00')          # aucun thème ne lui correspond
    fine = _article_at(db, 'tariff and export ban', 'tariff', '2026-03-03 10:00:00')
    _tag_at(db, fine, 'trade', '2026-05-12 08:00:00')               # réétiqueté légitimement : déjà correct
    late = _article_at(db, 'Local football results', 'nothing here', '2026-06-15 10:00:00')
    _tag_at(db, late, 'nuclear', '2026-06-15 10:05:00')             # ingéré après la date : hors périmètre
    return {'wrong': wrong, 'nothing': nothing, 'fine': fine, 'late': late}


def test_repair_misattributed_replaces_wrong_removes_orphans_and_spares_the_rest(db, damaged):
    result = ThemeAnalyzer(db).repair_misattributed_tags(SINCE, dry_run=False)

    assert result == {'candidates': 3, 'wrong': 2, 'fixed': 2, 'dry_run': False}
    tags = _tags(db)
    assert tags[damaged['wrong']] == {'nuclear'}                    # remplacée d'après son propre texte
    assert damaged['nothing'] not in tags                           # supprimée : rien ne correspond
    assert tags[damaged['fine']] == {'trade'}                       # déjà correcte
    assert tags[damaged['late']] == {'nuclear'}                     # ingérée après la date : non touchée


def test_repair_misattributed_dry_run_writes_nothing(db, damaged):
    before = _tags(db)
    result = ThemeAnalyzer(db).repair_misattributed_tags(SINCE)     # dry_run par défaut
    assert result == {'candidates': 3, 'wrong': 2, 'fixed': 0, 'dry_run': True}
    assert _tags(db) == before


def test_repair_misattributed_is_idempotent(db, damaged):
    analyzer = ThemeAnalyzer(db)
    analyzer.repair_misattributed_tags(SINCE, dry_run=False)
    again = analyzer.repair_misattributed_tags(SINCE, dry_run=False)
    assert again['wrong'] == 0 and again['fixed'] == 0


def test_repair_misattributed_works_in_chunks(db, damaged):
    result = ThemeAnalyzer(db).repair_misattributed_tags(SINCE, dry_run=False, chunk=1)
    assert result['wrong'] == 2 and result['fixed'] == 2
