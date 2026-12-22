"""
Oracle : une histoire se corrobore par des rédactions distinctes, et l'actualité du cycle est celle du jour (audit,
addendum 76).

Événement 8562 du 04/11/2026, « Contestation des résultats électoraux par Trump » (crise politique, États-Unis,
confiance 0,7, structurel, demi-vie 10 jours). Ses dix articles venaient tous de newrepublic.com, un magazine d'opinion.
Ils avaient été publiés du 29/10 au 03/11, avant le scrutin, puis ingérés en 46 secondes le 04/11 à 06:28. Ils
contenaient « election fraud » et « impeachment » : questions, scénarios, tribunes. La presse du soir disait l'inverse
(Trump reconnaît la défaite). L'événement orientait 33 actifs américains à la baisse dans OMEGA.

Les titres sont ceux du relevé du serveur, et les résumés sont abrégés. Articles, base SQLite, Redis et modèle de
langage sont des doublures : elles prouvent la logique, pas le contenu de la base du serveur (commande de contrôle dans
la PR).
"""

from datetime import datetime, timedelta

import pytest

from Flask.oracle import oracle_db
from Flask.tasks import event_detector_tasks as det

TNR = 'https://newrepublic.com/rss.xml'
NOW = datetime.utcnow()


def _art(i, title, summary='', source=TNR, hours_ago=2.0):
    return {'id': i, 'title': title, 'summary': summary, 'source_name': source,
            'pub_date': NOW - timedelta(hours=hours_ago)}


EVENT_8562 = [
    _art(3095052, 'Trump DOJ Targets Democrats in Senate Race Probe Right Before Election',
         "Trump's repeated election fraud claims about the Alaska race"),
    _art(3095059, 'Trump Loses His Mind Over Key Senate Race Hours Before Election', 'election fraud claims'),
    _art(3095078, 'Trump Considers Plot to "Redo" Senate Election if Republican Loses', 'election fraud'),
    _art(3095120, 'Transcript: Trump Rages as Leaks Show Aides Feeding Him Midterm Hopium', 'impeachment'),
    _art(3095139, 'The Democrats Think They Have a Choice on Impeachment. They Don\'t.', 'impeachment'),
    _art(3095141, 'Democrats Have an Islamophobia Problem Too', 'impeachment talk in the United States'),
]


@pytest.fixture
def cycle(monkeypatch, tmp_path):
    """Un cycle du détecteur sur des articles donnés ; le modèle valide tout avec la confiance demandée."""
    import Flask.utils.redis_cache as rcache
    from Flask.services import llm_routes
    monkeypatch.setattr(oracle_db, 'DB_PATH', str(tmp_path / 'oracle.db'))
    oracle_db.init_db()
    store, prompts = {}, []
    monkeypatch.setattr(rcache, 'redis_get', lambda key: store.get(key))
    monkeypatch.setattr(rcache, 'redis_set', lambda key, value, **kw: store.__setitem__(key, value))
    monkeypatch.setenv('GEMINI_API_KEY', 'test')

    def run(articles, llm_confidence=0.7):
        def fake(origin, prompt, **kwargs):
            prompts.append(prompt)
            n = prompt.count('"article_count"')
            return '[' + ', '.join(['{"valid": true, "label": "Libellé", "confidence": %s}' % llm_confidence] * n) \
                + ']', 'test'
        monkeypatch.setattr(llm_routes, 'gemini_generate', fake)

        def fetch(after_id=None, hours=2, limit=2000):
            return [a for a in articles if a['id'] > (after_id or 0)]
        monkeypatch.setattr(det, '_fetch_recent_articles', fetch)
        det.detect_events.run()
        conn = oracle_db.get_connection()
        rows = [tuple(r) for r in conn.execute('SELECT type, location, confidence FROM events')]
        conn.close()
        return rows

    run.prompts = prompts
    return run


def test_ten_articles_of_one_outlet_are_not_an_event(cycle):
    rows = cycle(EVENT_8562)
    assert not [r for r in rows if r[0] == 'political_crisis']          # avant : crise politique aux États-Unis, 0,7


def test_articles_published_days_before_their_reading_are_not_the_news_of_the_day(cycle):
    outlets = ['https://www.lemonde.fr/rss', 'https://www.france24.com/fr/rss', 'https://www.aljazeera.com/rss']
    late = [_art(10 + i, 'Riots in Lyon as curfew is extended', source=s, hours_ago=72) for i, s in enumerate(outlets)]
    assert cycle(late) == []                                           # avant : un événement « du jour »


def test_two_outlets_make_an_event_and_the_model_cannot_raise_its_confidence(cycle):
    two = [_art(20, 'Riots in Lyon as curfew is extended', source='https://www.lemonde.fr/rss'),
           _art(21, 'Curfew in Lyon after riots', source='https://www.france24.com/fr/rss')]
    assert cycle(two, llm_confidence=0.9) == [('social_unrest', 'France', 0.55)]   # avant : 0,9, la note du modèle


def test_an_outlet_is_a_newsroom_not_a_feed():
    from Flask.tasks.event_detector_tasks import outlet
    assert outlet('https://www.france24.com/fr/rss') == outlet('https://www.france24.com/en/rss') == 'france24.com'
    assert outlet('https://feeds.nbcnews.com/nbcnews/public/news') == outlet('https://www.nbcnews.com/rss')
    ndtv, express = 'http://feeds.feedburner.com/ndtvnews-top-stories', 'http://feeds.feedburner.com/daily-express'
    assert outlet(ndtv) != outlet(express)                             # une plateforme sert plusieurs rédactions
    assert outlet(None) is None and outlet('') is None                 # un flux inconnu ne corrobore rien


def test_the_validator_reads_every_title_with_its_source_and_rejects_what_is_not_a_fact(cycle):
    titles = [f'Riots in Lyon, day {d}: curfew is extended' for d in range(1, 9)]
    sources = ['https://www.lemonde.fr/rss', 'https://www.france24.com/fr/rss']
    cycle([_art(30 + i, t, source=sources[i % 2]) for i, t in enumerate(titles)])
    prompt = cycle.prompts[-1]
    assert 'day 8' in prompt and 'france24.com' in prompt              # avant : 5 titres sur 8, sans leur source
    assert '"sources": 2' in prompt
    assert 'une question' in prompt and "n'attribue jamais" in prompt   # avant : aucune règle sur la modalité


# ── Une histoire née sous l'ancienne règle redescend au plafond (addendum 77) ────────────────────────────────────────
# Relevé du 05/11/2026 après le déploiement : Soudan 0,9, France 0,9, Israël 0,95, élections américaines 0,95, gardées
# par le max de upsert_event tant que l'histoire reçoit des articles.

def test_an_old_story_comes_down_to_what_its_sources_establish(cycle):
    oracle_db.upsert_event('social_unrest', 'France', 'Social Unrest', 0.9, [], 'structurel', continuity_hours=72)
    two = [_art(40, 'Riots in Lyon as curfew is extended', source='https://www.lemonde.fr/rss'),
           _art(41, 'Curfew in Lyon after riots', source='https://www.france24.com/fr/rss')]
    assert cycle(two) == [('social_unrest', 'France', 0.75)]           # avant : 0,9, gardé par le max


def test_without_a_ceiling_the_highest_confidence_stays(monkeypatch, tmp_path):
    monkeypatch.setattr(oracle_db, 'DB_PATH', str(tmp_path / 'oracle.db'))
    oracle_db.init_db()
    first, _ = oracle_db.upsert_event('radio_surge_military', 'Europe', 'Radio', 0.88, [], 'ponctuel')
    again, _ = oracle_db.upsert_event('radio_surge_military', 'Europe', 'Radio', 0.5, [], 'ponctuel')
    conn = oracle_db.get_connection()
    assert again == first and conn.execute('SELECT confidence FROM events').fetchone()[0] == 0.88   # sans latest_confidence (S1)
    conn.close()


# ── Corroboration entre les cycles (addendum 77) ─────────────────────────────────────────────────────────────────────
# Premier cycle de la règle des deux rédactions (05/11/2026, 00:11) : 19 histoires d'un seul article écartées, dont
# « conflit / Hormuz » et « crise politique / Iran ».

def _links(event_type, location):
    conn = oracle_db.get_connection()
    row = conn.execute("""SELECT e.confidence, COUNT(es.id) FROM events e LEFT JOIN event_signals es
                          ON es.event_id = e.id WHERE e.type = ? AND e.location = ? GROUP BY e.id""",
                       (event_type, location)).fetchone()
    conn.close()
    return tuple(row) if row else None


def test_an_established_story_is_fed_by_a_single_article_without_gaining_confidence(cycle):
    oracle_db.upsert_event('social_unrest', 'France', 'Émeutes', 0.6, [], 'structurel', continuity_hours=72)
    cycle([_art(50, 'Riots in Lyon as curfew is extended', source='https://www.lemonde.fr/rss')])
    assert _links('social_unrest', 'France') == (0.6, 1)               # avant : article écarté, histoire affamée


def test_two_newsrooms_an_hour_apart_make_one_event_with_all_its_articles(cycle):
    first = _art(60, 'Riots in Lyon as curfew is extended', source='https://www.lemonde.fr/rss')
    second = _art(61, 'Curfew in Lyon after riots', source='https://www.france24.com/fr/rss')
    assert cycle([first]) == []                                        # une rédaction : en attente
    assert cycle([first, second]) == [('social_unrest', 'France', 0.55)]   # avant : jamais vue
    assert _links('social_unrest', 'France') == (0.55, 2)


def test_the_wait_lasts_24_hours_and_one_newsroom_never_corroborates_itself():
    from Flask.tasks.event_detector_tasks import corroborate
    t0 = datetime(2026, 11, 5, 0, 11)

    def story(i, source):
        return {'type': 'political_crisis', 'location': 'États-Unis', 'label': None, 'confidence': 0.4,
                'article_ids': [i], 'keywords': ['impeachment'], 'titles': [f'titre {i}'], 'article_count': 1,
                'sources': 1, 'outlets': [source]}

    out, waiting = corroborate([story(1, 'newrepublic.com')], None, set(), now=t0)
    assert out == []
    out, waiting = corroborate([story(2, 'newrepublic.com')], waiting, set(), now=t0 + timedelta(hours=2))
    assert out == []                                                   # la même rédaction ne se corrobore pas
    out, _ = corroborate([story(3, 'lemonde.fr')], waiting, set(), now=t0 + timedelta(hours=27))
    assert out == []                                                   # au-delà de 24 h, l'attente a expiré
    out, _ = corroborate([story(3, 'lemonde.fr')], waiting, set(), now=t0 + timedelta(hours=20))
    assert [(c['sources'], sorted(c['article_ids'])) for c in out] == [(2, [1, 2, 3])]
