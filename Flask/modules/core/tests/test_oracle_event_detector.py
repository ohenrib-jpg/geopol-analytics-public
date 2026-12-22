"""
Oracle — détecteur d'événements honnête (audit OMEGA, addendum 19 ; relevés du serveur du 22 et du 23/10/2026).

Constats : « war » trouvé dans *software* et « trade war » compté comme une guerre (l'histoire « conflit en Chine » :
2 articles de tension sur 13) ; « strike » dans *airstrike* (des frappes classées mouvement social) ; lieu = premier nom
d'une liste sans la France (60 articles sur les émeutes françaises, 3 retenus, tous « Global ») ; « Mali » dans
*Somalia* ; le modèle de langage traduisait le lieu sans voir aucun titre ; un nouvel événement par jour pour la même
histoire ; 28 072 liens article-événement en double (fenêtre de 2 h relue toutes les 45 min) ; une guerre suivie
depuis 139 jours close même si elle recevait encore des articles.

Articles, base SQLite et Redis sont des doublures : elles prouvent la logique, pas le contenu de la base du serveur
(commande de contrôle dans la PR).
"""

from datetime import datetime, timedelta

import pytest

from Flask.oracle import oracle_db
from Flask.tasks import event_detector_tasks as det


def _art(i, title, summary=''):
    return {'id': i, 'title': title, 'summary': summary, 'source_name': 'test'}


def _candidates(*titles):
    return {(c['type'], c['location']) for c in det._match_articles([_art(i, t) for i, t in enumerate(titles)])}


# ── Mots entiers et faux amis ────────────────────────────────────────────────────────────────────────────────────────

def test_a_word_inside_another_word_is_not_a_keyword():
    found = _candidates('How China advances a more just global governance system: a software award')
    assert not any(t == 'conflict_escalation' for t, _ in found)        # avant : « war » dans software et award


def test_a_trade_war_is_economic_pressure_not_a_war():
    found = _candidates('China and the US escalate their trade war')
    assert ('sanctions_pressure', 'Chine') in found
    assert not any(t == 'conflict_escalation' for t, _ in found)        # avant : conflit en Chine


def test_an_airstrike_is_not_a_labour_strike():
    found = _candidates('Russian airstrike hits Kharkiv')
    assert ('conflict_escalation', 'Kharkiv') in found
    assert not any(t == 'social_unrest' for t, _ in found)              # avant : mouvement social


# Titres réels du relevé du 23/10/2026 (histoires nées du détecteur corrigé, relues par l'auteur)
@pytest.mark.parametrize('title', [
    'France : un homme tire dans la rue à Trappes, un mort et quatre blessés',                      # fait divers
    'Suspect arrested after 1 killed and several wounded in a shooting in Paris suburb',             # fait divers
    'Les données de 587 000 Français piratées : une cyberattaque frappe à nouveau la Fédération française',
    "Op-Ed: EA didn't close BioWare, it slowly killed a legendary studio",                          # métaphore
])
def test_a_crime_a_hack_or_a_metaphor_is_not_a_conflict(title):
    assert not any(t == 'conflict_escalation' for t, _ in _candidates(title))   # avant : conflit en France…


def test_a_weak_word_with_an_armed_actor_is_a_conflict():
    found = _candidates('Israeli soldiers killed two Palestinian militants in the West Bank')
    assert ('conflict_escalation', 'West Bank') in found
    assert any(t == 'conflict_escalation' for t, _ in _candidates('Filipino killed in Saudi drone attack'))


def test_the_validation_prompt_defines_what_a_conflict_is_not(monkeypatch):
    from Flask.services import llm_routes
    seen = {}

    def fake(origin, prompt, **kwargs):
        seen['prompt'] = prompt
        return '[{"type": "conflict_escalation", "location": "Philippines", "valid": false}]', 'test'

    monkeypatch.setenv('GEMINI_API_KEY', 'test')
    monkeypatch.setattr(llm_routes, 'gemini_generate', fake)
    candidates = det._match_articles([_art(1, 'Filipino killed in Saudi drone attack')])
    assert det._validate_with_llm(candidates, {}) == []                 # rejeté, jamais relocalisé
    assert 'fait divers' in seen['prompt'] and 'cyberattaque' in seen['prompt']
    assert 'ne corrige jamais le lieu' in seen['prompt']               # avant : « artefact sans signification » seul


# ── Le lieu de l'action ──────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize('title, place', [
    ('Curfew imposed in certain areas of Paris every night until Monday morning', 'France'),   # avant : Global
    ("France's Macron bans protests after a weekend of riots", 'France'),                     # avant : Global
    ('Somalia: al-Shabaab militants killed twelve in Mogadishu', 'Somalie'),                     # avant : Mali
    ('Protests turn violent in Nigeria', 'Nigéria'),                                           # avant : Niger
    ('Chinese missile strike reported in the South China Sea as China shadows a US ship', 'South China Sea'),   # avant : China
])
def test_an_event_is_placed_where_it_happens(title, place):
    assert {loc for _, loc in _candidates(title)} == {place}


def test_the_language_model_reads_the_titles_and_keeps_the_place(monkeypatch):
    from Flask.services import llm_routes
    seen = {}

    def fake(origin, prompt, **kwargs):
        seen['prompt'] = prompt
        return ('[{"type": "social_unrest", "location": "Paris, FR", "label": "Émeutes en France", '
                '"confidence": 0.8, "valid": true}]', 'test')

    monkeypatch.setenv('GEMINI_API_KEY', 'test')
    monkeypatch.setattr(llm_routes, 'gemini_generate', fake)
    candidates = det._match_articles([_art(1, 'Riots in Paris: curfew extended until Monday')])
    out = det._validate_with_llm(candidates, {})
    assert 'Riots in Paris' in seen['prompt']                           # avant : aucun titre, une validation à l'aveugle
    assert out[0]['location'] == 'France' and out[0]['label'] == 'Émeutes en France'   # avant : lieu réécrit


# ── Une histoire, un événement ; un article, un lien ─────────────────────────────────────────────────────────────────

@pytest.fixture
def oracle(monkeypatch, tmp_path):
    monkeypatch.setattr(oracle_db, 'DB_PATH', str(tmp_path / 'oracle.db'))
    oracle_db.init_db()
    return oracle_db


def _age(db, event_id, created_days, updated_hours):
    now = datetime.now()
    conn = db.get_connection()
    conn.execute('UPDATE events SET created_at = ?, updated_at = ? WHERE id = ?',
                 ((now - timedelta(days=created_days)).isoformat(), (now - timedelta(hours=updated_hours)).isoformat(),
                  event_id))
    conn.commit()
    conn.close()


def test_a_story_that_keeps_receiving_articles_stays_one_event(oracle):
    first, _ = oracle.upsert_event('conflict_escalation', 'Ukraine', 'Guerre', 0.8, [], 'systemique',
                                   continuity_hours=72)
    _age(oracle, first, created_days=2, updated_hours=30)              # créée avant-hier, nourrie hier
    again, created = oracle.upsert_event('conflict_escalation', 'Ukraine', 'Guerre', 0.7, [], 'systemique',
                                         continuity_hours=72)
    assert again == first and not created                              # avant : un nouvel événement (fenêtre 6 h)


def test_an_article_is_linked_once(oracle):
    eid, _ = oracle.upsert_event('social_unrest', 'France', 'Émeutes', 0.7, [], 'structurel', continuity_hours=72)
    for _ in range(3):
        oracle.add_event_signal(eid, 'rss', '2896344', unique=True)
    conn = oracle.get_connection()
    assert conn.execute('SELECT COUNT(*) FROM event_signals WHERE event_id = ?', (eid,)).fetchone()[0] == 1
    conn.close()


def _validator(monkeypatch, accept=True, fail=False, short=False):
    """Doublure du modèle : une réponse par candidat du lot (ou une de moins avec `short`), ou une panne."""
    from Flask.services import llm_routes
    calls = []

    def fake(origin, prompt, **kwargs):
        calls.append(prompt)
        if fail:
            raise llm_routes.LLMRouteError('tous en quota')
        n = prompt.count('"article_count"') - (1 if short else 0)
        return '[' + ', '.join(['{"valid": %s, "label": "Libellé", "confidence": 0.7}' % ('true' if accept else 'false')]
                               * n) + ']', 'test'

    monkeypatch.setenv('GEMINI_API_KEY', 'test')
    monkeypatch.setattr(llm_routes, 'gemini_generate', fake)
    return calls


def test_each_article_is_read_once_by_the_detector(oracle, monkeypatch):
    import Flask.utils.redis_cache as rcache
    store, calls = {}, []
    monkeypatch.setattr(rcache, 'redis_get', lambda key: store.get(key))
    monkeypatch.setattr(rcache, 'redis_set', lambda key, value, **kw: store.__setitem__(key, value))
    _validator(monkeypatch)
    articles = [dict(_art(101, 'Riots in Paris as curfew is extended'), source_name='https://www.lemonde.fr/rss'),
                dict(_art(102, 'Protests spread in Marseille'), source_name='https://www.france24.com/fr/rss')]

    def fetch(after_id=None, hours=2, limit=2000):
        calls.append(after_id)
        return [a for a in articles if a['id'] > (after_id or 0)]

    monkeypatch.setattr(det, '_fetch_recent_articles', fetch)
    det.detect_events.run()
    det.detect_events.run()                                             # même fenêtre : rien de nouveau
    assert calls == [None, 102]                                         # avant : la fenêtre de 2 h relue à chaque cycle
    conn = oracle.get_connection()
    rows = conn.execute("""SELECT e.location, COUNT(es.id) FROM events e JOIN event_signals es ON es.event_id = e.id
                           GROUP BY e.id""").fetchall()
    conn.close()
    assert [tuple(r) for r in rows] == [('France', 2)]                  # un événement, deux articles, aucun doublon


def test_a_story_that_still_receives_articles_is_not_closed(oracle):
    eid, _ = oracle.upsert_event('conflict_escalation', 'Iran', 'Iran', 0.75, [], 'systemique', continuity_hours=72)
    _age(oracle, eid, created_days=200, updated_hours=1)               # née il y a 200 jours, nourrie il y a 1 h
    det.maintain_strategic_events.run()
    conn = oracle.get_connection()
    status = conn.execute('SELECT status FROM events WHERE id = ?', (eid,)).fetchone()[0]
    conn.close()
    assert status == 'active'                                          # avant : close à 139 jours, active ou non


# ── Rien n'entre sans validation (relevé du 23/10/2026, 22:45 : 10 candidats sur 10 passés sans modèle) ──────────────

def test_without_a_validator_nothing_enters_and_the_articles_wait(oracle, monkeypatch):
    import Flask.utils.redis_cache as rcache
    store = {}
    monkeypatch.setattr(rcache, 'redis_get', lambda key: store.get(key))
    monkeypatch.setattr(rcache, 'redis_set', lambda key, value, **kw: store.__setitem__(key, value))
    articles = [dict(_art(200, 'Riots in Lyon as curfew is extended'), source_name='https://www.lemonde.fr/rss'),
                dict(_art(201, 'Curfew in Lyon after riots'), source_name='https://www.france24.com/fr/rss')]
    monkeypatch.setattr(det, '_fetch_recent_articles',
                        lambda after_id=None, hours=2, limit=2000: [a for a in articles if a['id'] > (after_id or 0)])
    _validator(monkeypatch, fail=True)
    out = det.detect_events.run()
    conn = oracle.get_connection()
    assert conn.execute('SELECT COUNT(*) FROM events').fetchone()[0] == 0     # avant : enregistré sans validation
    assert out['success'] is False and out['reason'] == 'validation indisponible'
    assert det.CURSOR_KEY not in store                                        # les articles seront relus
    _validator(monkeypatch)                                                   # le modèle répond de nouveau
    det.detect_events.run()
    assert [tuple(r) for r in conn.execute('SELECT location FROM events')] == [('France',)]
    assert store[det.CURSOR_KEY] == 201
    conn.close()


def test_candidates_are_validated_in_batches_and_an_incomplete_answer_is_no_answer(monkeypatch):
    titles = [f'Riots in {city} as curfew is extended' for city in
              ('Paris', 'Rome', 'Madrid', 'Berlin', 'Warsaw', 'Moscow', 'Tokyo', 'London', 'Kyiv', 'Ankara',
               'Cairo', 'Seoul')]
    pauses = []
    monkeypatch.setattr(det.time, 'sleep', pauses.append)
    candidates = det._match_articles([_art(i, t) for i, t in enumerate(titles)])
    calls = _validator(monkeypatch)
    # lots de 10 + 2, une pause entre les deux (budget de Gemma ; addendum 78)
    assert len(det._validate_with_llm(candidates, {})) == 12 and len(calls) == 2 and pauses == [det.BATCH_PAUSE_SECONDS]
    _validator(monkeypatch, short=True)
    # avant : une réponse tronquée (une de moins) faisait disparaître un candidat en silence
    assert det._validate_with_llm(det._match_articles([_art(i, t) for i, t in enumerate(titles)]), {}) is None


@pytest.mark.parametrize('title', [
    'The permitting deal collides with Trump’s war on offshore wind',                        # guerre figurée
    'France, Britain stage first joint nuclear air strike simulation amid Russia tensions',  # exercice
])
def test_a_figurative_war_or_an_exercise_is_not_a_conflict(title):
    assert not any(t == 'conflict_escalation' for t, _ in _candidates(title))   # avant : conflit


def test_the_war_on_terror_is_still_a_conflict():
    assert any(t == 'conflict_escalation' for t, _ in _candidates('Pakistan widens its war on terror in Waziristan'))
