"""
Tri préalable de la revue mensuelle du test prospectif des grandes guerres (`war_review.py`). Les titres sont écrits
pour le test (doublures) : ils prouvent les règles de signalement (mots entiers, accents, détroits, pays du critère) et
la lecture de la base de l'Oracle, pas ce que contient la base du serveur, qui se lit par
`python -m Flask.modules.archive.war_review AAAA-MM`. Module nouveau : aucun ancien comportement à faire échouer.
"""

import sqlite3

from Flask.modules.archive import war_review as wr


def test_a_supply_attack_is_flagged_with_its_infrastructure_and_the_countries_of_the_criterion():
    f = wr.flags('Iranian drones hit Saudi Aramco oil facility in Abqaiq')
    assert f['infrastructure'] == ['aramco', 'oil facility'] and f['pays_du_critere'] == ['IR', 'SA']
    lng = wr.flags("Frappe contre le terminal GNL de Ras Laffan au Qatar")          # l'expression la plus longue
    assert lng == {'infrastructure': ['terminal gnl'], 'ouverture': ['frappe contre'], 'pays_du_critere': ['QA']}


def test_a_strait_is_flagged_in_french_and_english_with_the_name_of_the_register():
    assert wr.flags('Les Houthis saisissent un navire en mer Rouge')['detroit'] == ['Suez']
    assert wr.flags("Tanker seized in the Strait of Hormuz")['detroit'] == ['Hormuz']
    assert wr.flags("Incident dans le détroit d’Ormuz")['detroit'] == ['Hormuz']          # apostrophe typographique


def test_an_opening_is_flagged_and_accents_are_ignored():
    # Israël, l'attaquant, est nommé par son gentilé au pluriel (« israéliennes », table de Wikidata, addendum 113)
    assert wr.flags('Frappes israéliennes sur Téhéran') == {'ouverture': ['frappes israeliennes sur'],
                                                             'pays_du_critere': ['IL', 'IR']}
    assert wr.flags('Russia launches strikes on Kyiv') == {'ouverture': ['launches strikes'], 'pays_du_critere': ['RU']}
    assert wr.flags("L'armée déclare la guerre") == {'ouverture': ['declare la guerre']}


def test_whole_words_only_and_an_unflagged_title_has_no_flags():
    assert wr.flags('Airport security support for passport checks') == {}         # ni « port » ni « ship »
    assert wr.flags('Les combats continuent au Soudan') == {}
    assert 'pays_du_critere' not in wr.flags('Navire attaqué au large du Soudan')     # ni nucléaire ni producteur


def _db(path):
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE events (id INTEGER PRIMARY KEY, type TEXT, label TEXT, location TEXT, status TEXT, "
              "created_at TEXT, updated_at TEXT)")
    c.execute("CREATE TABLE event_signals (id INTEGER PRIMARY KEY, event_id INT, source_type TEXT, reference_id TEXT, "
              "value REAL, created_at TEXT)")
    c.executemany("INSERT INTO events (type, label, location, status, created_at, updated_at) VALUES (?,?,?,?,?,?)", [
        ('conflict_escalation', 'Combats au Soudan', 'Soudan', 'active', '2026-11-02T10:00:00', '2026-11-14T09:00:00'),
        ('conflict_escalation', 'Combats au Soudan', 'Soudan', 'resolved', '2026-10-20T10:00:00', '2026-11-01T09:00:00'),
        ('energy_crisis', 'Raffinerie touchée', 'Russie', 'active', '2026-11-10T08:00:00', '2026-11-12T09:00:00'),
        ('election', 'Élection', 'France', 'active', '2026-11-10T08:00:00', '2026-11-12T09:00:00'),
        ('conflict_escalation', 'Ancienne', 'Syrie', 'resolved', '2026-09-01T00:00:00', '2026-10-01T00:00:00')])
    c.executemany("INSERT INTO event_signals (event_id, source_type, reference_id, created_at) VALUES (?,?,?,?)", [
        (1, 'rss', '11', '2026-11-03T00:00:00'), (1, 'rss', '12', '2026-11-04T00:00:00'),
        (2, 'rss', '10', '2026-10-25T00:00:00'), (2, 'rss', '13', '2026-11-01T01:00:00'),
        (3, 'rss', '20', '2026-11-10T09:00:00'), (3, 'omega', 'x', '2026-11-10T09:00:00')])
    c.commit()
    c.close()


TITLES = {'11': ('2026-11-03', 'Les combats continuent au Soudan'), '12': ('2026-11-04', 'Les combats reprennent'),
          '13': ('2026-11-01', 'Combats à El-Fasher'), '20': ('2026-11-10', 'Drones ukrainiens sur une raffinerie russe'),
          '10': ('2026-10-25', 'Octobre : hors du mois')}


def test_the_stories_of_the_month_are_read_with_their_articles_of_the_month(tmp_path):
    path = str(tmp_path / 'oracle.db')
    _db(path)
    asked = []

    def titles_of(ids):
        asked.append(list(ids))
        return {str(i): TITLES[str(i)] for i in ids}
    stories = wr.server_stories('2026-11', db_path=path, titles_of=titles_of)
    by = {(s['type'], s['location']): s for s in stories}
    assert set(by) == {('conflict_escalation', 'Soudan'), ('energy_crisis', 'Russie')}   # ni élection ni histoire close
    sudan = by[('conflict_escalation', 'Soudan')]
    assert sudan['events'] == 2 and sudan['articles'] == 3 and sudan['countries'] == ['SD']
    assert asked == [[11, 12, 13, 20]]                                     # l'article d'octobre n'est pas du mois


def test_the_report_puts_supply_attacks_first_and_keeps_the_others_to_read(tmp_path):
    path = str(tmp_path / 'oracle.db')
    _db(path)
    stories = wr.server_stories('2026-11', db_path=path, titles_of=lambda ids: {str(i): TITLES[str(i)] for i in ids})
    lines = wr.report('2026-11', stories)
    assert 'titres signalés : 1' in lines[1]
    first = next(i for i, l in enumerate(lines) if l.startswith('== '))
    assert 'energy_crisis | Russie' in lines[first] and 'infrastructure : raffinerie' in lines[first + 2]
    assert 'pays_du_critere : RU' in lines[first + 2]
    rest = lines.index('######## Histoires sans titre signalé (à lire aussi) ########')
    assert any('Soudan' in l for l in lines[rest:])


def test_a_month_bound_crosses_the_year():
    assert wr.month_bounds('2026-12') == ('2026-12-01', '2027-01-01')
