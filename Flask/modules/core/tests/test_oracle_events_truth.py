"""
Oracle — lecture honnête de la couche d'événements (relevé du serveur du 26/10/2026, `/oracle/events`).

Constats, tous sur des données récupérées, pas sur la méthode (formule du boost politique et confiances par niveau inchangées) :
  - `get_events_summary` comparait `created_at` (heure locale, forme `2026-10-26T01:00:00`) à `datetime('now', '-24 hours')`
    (UTC, forme `2026-10-26 01:00:00`) : en comparaison de texte, `T` > espace, donc tout événement du jour de la borne est
    « dans les 24 h », et l'écart UTC/local décale encore la fenêtre (2 h en été, 1 h en hiver) ;
  - `get_strategic_events` ne gardait que les `3 × limit` premiers par confiance BRUTE avant de calculer la persistance : une
    anomalie radio ancienne à 0,88 écartait un événement frais à 0,3, alors que le classement final se fait par persistance
    (19 événements radio sur 20 dans la liste du 26/10) ;
  - `upsert_event` ne mettait pas le libellé à jour : « SEP : 40 % (J+1) » ou « Kp=3 » restait celui de la création ;
  - `confidence or 0.5` : une confiance de 0.0 devenait 0.5.

Base SQLite temporaire : ces tests prouvent la logique, pas le contenu de la base du serveur.
"""
from datetime import datetime, timedelta

import pytest

from Flask.oracle import oracle_db


@pytest.fixture
def db(monkeypatch, tmp_path):
    monkeypatch.setattr(oracle_db, 'DB_PATH', str(tmp_path / 'oracle.db'))
    oracle_db.init_db()
    return oracle_db


def _set_created(db, event_id, **ago):
    t = (datetime.now() - timedelta(**ago)).isoformat()
    conn = db.get_connection()
    conn.execute('UPDATE events SET created_at = ?, updated_at = ? WHERE id = ?', (t, t, event_id))
    conn.commit()
    conn.close()


# ── Fenêtre de 24 h du résumé ───────────────────────────────────────────────

def test_the_summary_counts_exactly_the_last_24_hours(db):
    inside, _ = db.upsert_event('radio_surge_utility', 'Europe', 'dedans', 0.6, [])
    outside, _ = db.upsert_event('radio_surge_utility', 'Asie', 'dehors', 0.9, [])
    _set_created(db, inside, hours=23)
    _set_created(db, outside, hours=25, minutes=30)            # avant : comptée (comparaison texte, `T` > espace)
    s = db.get_events_summary()
    assert s['total_active'] == 1
    assert s['avg_confidence'] == 0.6 and s['max_confidence'] == 0.6
    assert [e['label'] for e in s['top_events']] == ['dedans']


def test_an_empty_window_is_zero_events_and_the_boost_inputs_say_so(db):
    s = db.get_events_summary()
    assert s['total_active'] == 0 and s['top_events'] == []


# ── Libellé des événements de capteurs ──────────────────────────────────────

def test_a_sensor_event_label_follows_its_latest_reading_when_asked(db):
    first, created = db.upsert_event('sep_proton_alert', 'Global', 'Alerte SEP : 10 % (J+1)', 0.5, [])
    again, created2 = db.upsert_event('sep_proton_alert', 'Global', 'Alerte SEP : 40 % (J+1)', 0.7, [], refresh_label=True)
    assert created and not created2 and first == again
    conn = db.get_connection()
    row = conn.execute('SELECT label, confidence FROM events WHERE id = ?', (first,)).fetchone()
    conn.close()
    assert row['label'] == 'Alerte SEP : 40 % (J+1)'            # avant : « 10 % », celui de la création
    assert row['confidence'] == 0.7                              # la règle du maximum est inchangée


def test_a_story_label_is_kept_by_default(db):
    first, _ = db.upsert_event('conflict_escalation', 'Ukraine', 'Guerre en Ukraine', 0.8, [], 'systemique', continuity_hours=72)
    db.upsert_event('conflict_escalation', 'Ukraine', 'Titre du jour', 0.6, [], 'systemique', continuity_hours=72)
    conn = db.get_connection()
    row = conn.execute('SELECT label, confidence FROM events WHERE id = ?', (first,)).fetchone()
    conn.close()
    assert row['label'] == 'Guerre en Ukraine' and row['confidence'] == 0.8


# ── Classement par persistance ──────────────────────────────────────────────

def test_a_fresh_event_is_not_dropped_by_old_events_with_a_higher_raw_confidence(db):
    for i in range(30):                                          # 30 anciennes anomalies à 0,9 : persistance 0,056 (≥ 0,05)
        eid, _ = db.upsert_event('radio_surge_utility', f'Zone {i}', f'ancienne {i}', 0.9, [])
        _set_created(db, eid, days=8)
    fresh, _ = db.upsert_event('conflict_escalation', 'Kharkiv', 'frais', 0.3, [], 'ponctuel')
    top = db.get_strategic_events(limit=5)
    assert top[0]['label'] == 'frais'                            # avant : écarté, seuls les 15 premiers par confiance brute passaient
    assert top[0]['persistence_score'] > top[1]['persistence_score']


def test_a_confidence_of_zero_is_zero_not_one_half(db):
    eid, _ = db.upsert_event('radio_surge_utility', 'Europe', 'nulle', 0.0, [])
    top = db.get_strategic_events(limit=5, min_persistence=0.0)
    assert [e['persistence_score'] for e in top if e['id'] == eid] == [0.0]      # avant : 0.5 × décroissance
