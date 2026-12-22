"""
Rétro-essai de la corroboration par l'ONU (`backtest_corroboration`).

Jeux d'essai : (1) le rattrapage RÉEL de 90 jours de GDELT (huit couples, fixture du détecteur) pour vérifier le rejeu contre le
détecteur appelé directement ; (2) des couples construits où l'on SAIT quelle règle doit retenir quelle décision de l'ONU. Les
événements de l'ONU sont construits avec les fonctions de production (`vote_events`, `resolution_events`), pas écrits à la main.
"""

import json
from datetime import date, timedelta

import pytest

from Flask.modules.relations import backtest_corroboration as bt
from Flask.modules.relations import bilateral_shift as bs
from Flask.modules.relations.model import RelationEvent
from Flask.modules.relations.store import MemoryStore
from Flask.modules.relations.tests.test_bilateral_shift import REAL_ROWS, REAL_VALID, T0, synth, weekly_noise
from Flask.modules.relations.un_events import SOURCE_VOTES, resolution_events, vote_events


def rupture_pair(pair=('FR', 'DE'), days=80):
    """Un couple dont les ruptures montent pendant les quatre derniers jours (scénario éprouvé du détecteur)."""
    base = weekly_noise(days)
    many = {len(base) - k: {'c163': 2, 'c161': 1} for k in (1, 2, 3, 4)}
    return synth(base, pair=pair, codes=lambda i: many.get(i, {}))


def cooperation_pair(pair=('FR', 'DE'), days=80):
    """Huit actes de coopération sur quatre jours : un écart qui assouplit (scénario éprouvé du détecteur)."""
    base = weekly_noise(days)
    last = len(base)
    eight = {last - 1: {'c057': 2}, last - 2: {'c057': 2}, last - 3: {'c057': 2}, last - 4: {'c062': 2}}
    return synth(base, pair=pair, codes=lambda i: eight.get(i, {}))


def volume_pair(pair=('US', 'VE'), days=80):
    base = weekly_noise(days)
    surge = [n * 5 if i >= len(base) - 8 else n for i, n in enumerate(base)]
    return synth(surge, pair=pair)


def vote(target, day, *, vetoes=(), against=(), abstaining=(), sponsors=(), invited=(), result=None, index=0, meeting=9100):
    result = result or ('vetoed' if vetoes else 'rejected' if against else 'adopted')
    parsed = {'draft': 'S/2026/1', 'object': 'draft resolution', 'result': result, 'in_favour': ['GB'], 'against': list(against),
              'abstaining': list(abstaining), 'vetoes': list(vetoes), 'sponsors': list(sponsors), 'resolution': None}
    return vote_events({'meeting': meeting + index, 'date': day, 'agenda': 'x', 'targets': [target], 'invited': list(invited)},
                       parsed, index)


def sanction_resolution(targets, day, number=2900):
    flags = {'arms_embargo': True, 'new_measures': True}
    return resolution_events({'number': number, 'year': 2026, 'date': day, 'targets': list(targets), 'flags': flags,
                              'subject_scores': {}, 'meeting': 9000})


def store_of(*groups):
    store = MemoryStore()
    for events in groups:
        store.insert_many(events)
    return store


def replay_one(rows, valid, store, lag=bt.LAG_DAYS, days=(T0,)):
    return bt.replay(rows, valid, store, list(days), lag)


def only(ledger):
    assert len(ledger) == 1, list(ledger)
    return next(iter(ledger.values()))


# --- rejeu contre le détecteur ------------------------------------------------------------------------------------------------

def test_detect_series_is_the_same_detection_as_detect():
    series = bs.build_series(REAL_ROWS)
    for back in (0, 1, 3, 6, 12):
        day = T0 - timedelta(days=back)
        assert bs.detect_series(series, REAL_VALID, day) == bs.detect(REAL_ROWS, REAL_VALID, day)


def test_the_replay_finds_exactly_the_distinct_events_the_detector_gives_day_by_day():
    days = [T0 - timedelta(days=k) for k in range(12, -1, -1)]
    oracle = {}
    for day in days:
        for s in bs.detect(REAL_ROWS, REAL_VALID, day):
            oracle.setdefault(f'{s.pair[0]}-{s.pair[1]}:{s.metric}:{s.direction}:{s.onset.isoformat()}', s)
    ledger = bt.replay(REAL_ROWS, REAL_VALID, MemoryStore(), days)
    assert set(ledger) == set(oracle) and len(oracle) >= 3
    assert any('AE-IL:volume:neutral:2026-09-28' in k for k in ledger)
    assert all(e.first_day <= e.last_day and not e.base and not e.un for e in ledger.values())


def test_a_shift_that_lasts_is_one_event_not_one_per_day():
    rows, valid = rupture_pair()
    days = [T0 - timedelta(days=k) for k in (2, 1, 0)]
    per_day = [bs.detect(rows, valid, d) for d in days]
    assert sum(len([s for s in shifts if s.metric == 'rupture']) for shifts in per_day) >= 2     # le scénario dure plusieurs jours
    ledger = bt.replay(rows, valid, MemoryStore(), days)
    ruptures = [e for e in ledger.values() if e.metric == 'rupture']
    assert len(ruptures) == 1 and ruptures[0].first_day < ruptures[0].last_day
    zs = [s.z for shifts in per_day for s in shifts if s.metric == 'rupture']
    assert len(set(round(z, 3) for z in zs)) > 1 and ruptures[0].z == max(zs, key=abs)       # le z gardé est le plus marqué observé


# --- règles -------------------------------------------------------------------------------------------------------------------

def test_a_veto_by_the_other_country_is_kept_by_the_strict_rule_and_by_the_broad_one_under_reading_b_only():
    rows, valid = rupture_pair()
    store = store_of(vote('FR', T0 - timedelta(days=20), vetoes=['DE'], sponsors=['FR']))
    entry = [e for e in replay_one(rows, valid, store).values() if e.metric == 'rupture'][0]
    assert set(entry.un) == {'R1-B', 'R2-B'}            # lecture A : un vote est « neutre », il ne corrobore pas un durcissement
    assert next(iter(entry.un['R2-B'].values()))['severity'] == 4


def test_a_dissent_that_does_not_involve_the_other_country_is_kept_by_the_broad_rule_only():
    rows, valid = rupture_pair()
    store = store_of(vote('FR', T0 - timedelta(days=20), against=['BR'], result='rejected'))
    entry = [e for e in replay_one(rows, valid, store).values() if e.metric == 'rupture'][0]
    assert set(entry.un) == {'R1-B'}


def test_every_kind_of_active_role_of_the_other_country_counts():
    rows, valid = rupture_pair()
    roles = [dict(sponsors=['DE']), dict(vetoes=['DE']), dict(against=['DE'], result='rejected'),
             dict(invited=['DE']), dict(abstaining=['DE'], result='adopted')]
    seen = []
    for index, role in enumerate(roles):
        store = store_of(vote('FR', T0 - timedelta(days=20), index=index, **dict(role, against=role.get('against', ['BR']),
                                                                                 result='rejected')))
        entry = [e for e in replay_one(rows, valid, store).values() if e.metric == 'rupture'][0]
        seen.append('R2-B' in entry.un)
    assert seen == [True] * 4 + [False]                     # une abstention d'un État qui n'est pas membre permanent n'est pas un rôle actif


def test_a_permanent_member_abstention_is_an_active_role():
    rows, valid = rupture_pair(pair=('FR', 'RU'))
    store = store_of(vote('FR', T0 - timedelta(days=20), abstaining=['RU'], against=['BR'], result='rejected'))
    entry = [e for e in replay_one(rows, valid, store).values() if e.metric == 'rupture'][0]
    assert 'R2-B' in entry.un                                # `p5_dissent` de la charge utile (RU est membre permanent)


def test_a_resolution_that_targets_both_countries_is_kept_by_the_strict_rule_under_reading_a():
    rows, valid = rupture_pair()
    store = store_of(sanction_resolution(['FR', 'DE'], T0 - timedelta(days=5)))
    entry = [e for e in replay_one(rows, valid, store).values() if e.metric == 'rupture'][0]
    assert set(entry.un) == {'R1-A', 'R1-B', 'R2-A', 'R2-B'}                # des sanctions posées durcissent : même sens


def test_a_resolution_targeting_only_one_country_is_kept_by_the_broad_rule_only():
    rows, valid = rupture_pair()
    store = store_of(sanction_resolution(['FR'], T0 - timedelta(days=5)))
    entry = [e for e in replay_one(rows, valid, store).values() if e.metric == 'rupture'][0]
    assert set(entry.un) == {'R1-A', 'R1-B'}


def test_a_lifting_resolution_does_not_corroborate_a_tightening_shift():
    rows, valid = rupture_pair()
    lift = resolution_events({'number': 2901, 'year': 2026, 'date': T0 - timedelta(days=5), 'targets': ['FR', 'DE'],
                              'flags': {'arms_embargo': True, 'lifts': True}, 'subject_scores': {}, 'meeting': 9001})
    assert {e.stance for e in lift} == {'ease'}
    entry = [e for e in replay_one(rows, valid, store_of(lift)).values() if e.metric == 'rupture'][0]
    assert entry.un == {}


def test_a_dissent_does_not_corroborate_an_easing_shift_under_any_reading():
    rows, valid = cooperation_pair()
    entry = [e for e in replay_one(rows, valid, store_of(vote('FR', T0 - timedelta(days=20), vetoes=['DE']))).values()
             if e.metric == 'cooperation'][0]
    assert entry.direction == 'ease' and entry.un == {}


def test_only_votes_carry_the_dissent_reading_a_neutral_resolution_does_not():
    rows, valid = rupture_pair()
    chapter_vii = resolution_events({'number': 2902, 'year': 2026, 'date': T0 - timedelta(days=5), 'targets': ['FR', 'DE'],
                                     'flags': {'chapter_vii': True}, 'subject_scores': {}, 'meeting': 9002})
    assert {(e.kind, e.stance, e.severity) for e in chapter_vii} == {('un_resolution', 'neutral', 3)}
    entry = [e for e in replay_one(rows, valid, store_of(chapter_vii)).values() if e.metric == 'rupture'][0]
    assert entry.un == {}


def test_a_volume_shift_accepts_a_severe_vote_under_both_readings():
    rows, valid = volume_pair()
    store = store_of(vote('US', T0 - timedelta(days=20), vetoes=['VE'], sponsors=['US']))
    entry = [e for e in replay_one(rows, valid, store).values() if e.metric == 'volume'][0]
    assert entry.direction == 'neutral' and set(entry.un) == {'R1-A', 'R1-B', 'R2-A', 'R2-B'}


def test_a_unanimous_vote_is_never_a_corroboration():
    rows, valid = volume_pair()
    store = store_of(vote('US', T0 - timedelta(days=20), sponsors=['VE'], invited=['VE']))
    entry = [e for e in replay_one(rows, valid, store).values() if e.metric == 'volume'][0]
    assert entry.un == {}                                    # sévérité 1 : ni un écart neutre ni un durcissement n'est confirmé


def test_the_publication_delay_of_votes_is_respected_but_not_that_of_resolutions():
    rows, valid = rupture_pair()
    recent = vote('FR', T0 - timedelta(days=5), vetoes=['DE'])                   # séance récente : compte rendu pas encore publié
    store = store_of(recent, sanction_resolution(['FR', 'DE'], T0 - timedelta(days=5)))
    entry = [e for e in replay_one(rows, valid, store).values() if e.metric == 'rupture'][0]
    assert {u['source_id'].split('/')[0] for rule in entry.un.values() for u in rule.values()} == {'S'}       # S/RES, pas S/PV
    assert all(not u['source_id'].startswith('S/PV') for rule in entry.un.values() for u in rule.values())
    earlier = [e for e in replay_one(rows, valid, store, lag=0).values() if e.metric == 'rupture'][0]
    assert any(u['source_id'].startswith('S/PV') for rule in earlier.un.values() for u in rule.values())


def test_decisions_outside_the_window_or_about_other_countries_are_ignored():
    rows, valid = rupture_pair()
    store = store_of(vote('FR', T0 - timedelta(days=60), vetoes=['DE']),               # trop ancien
                     vote('ES', T0 - timedelta(days=20), vetoes=['DE'], index=1),       # autre pays
                     vote('*', T0 - timedelta(days=20), vetoes=['DE'], index=2),        # sans pays visé
                     vote('FR', T0 + timedelta(days=3), vetoes=['DE'], index=3))        # postérieur à l'évaluation
    entry = [e for e in replay_one(rows, valid, store).values() if e.metric == 'rupture'][0]
    assert entry.un == {}


def test_a_resolution_dated_after_the_evaluation_day_and_events_of_other_sources_are_ignored():
    rows, valid = rupture_pair()
    future = sanction_resolution(['FR', 'DE'], T0 + timedelta(days=3))                  # pas de délai de publication pour une résolution
    impostor = RelationEvent(source='autre_source', source_id='X1', layer='diplomacy', kind='un_vote', actor='UN', target='FR',
                             event_date=T0 - timedelta(days=20), title='pas une source de l\'ONU', stance='tighten', severity=4,
                             payload={'vetoes': ['DE'], 'sponsors': ['DE']})
    entry = [e for e in replay_one(rows, valid, store_of(future, [impostor])).values() if e.metric == 'rupture'][0]
    assert entry.un == {}


def test_what_the_current_families_already_corroborate_is_not_counted_as_added():
    rows, valid = rupture_pair()
    measure = RelationEvent(source='ofac_actions', source_id='M1', layer='sanction', kind='designation', actor='FR', target='DE',
                            event_date=T0 - timedelta(days=3), title='mesure', stance='tighten', severity=2)
    store = store_of([measure], sanction_resolution(['FR', 'DE'], T0 - timedelta(days=5)))
    ledger = replay_one(rows, valid, store)
    entry = [e for e in ledger.values() if e.metric == 'rupture'][0]
    assert entry.base == {'measures'} and 'R1-A' in entry.un
    rep = bt.report(ledger, store, [T0], bt.LAG_DAYS)
    assert rep['events_current_families'] == 1 and rep['rules']['R1-A'] == dict(rep['rules']['R1-A'], events=1, added=0)


# --- compte rendu et verdicts ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize('rule,added,incidental,expected', [
    ('R1-A', 0, 0, 'sans effet'), ('R1-A', 4, 4, 'non concluant (moins de 5 ajouts)'),
    ('R1-A', 6, 2, 'admissible'), ('R1-A', 6, 3, 'écartée : plus d\'un tiers des ajouts sont sans rôle de l\'autre pays'),
    ('R1-B', 9, 3, 'admissible'), ('R1-B', 9, 4, 'écartée : plus d\'un tiers des ajouts sont sans rôle de l\'autre pays'),
    ('R2-A', 7, None, 'admissible'), ('R2-B', 0, None, 'sans effet'), ('R2-A', 9, 9, 'admissible')])
def test_verdicts_follow_the_one_third_criterion(rule, added, incidental, expected):
    assert bt.verdict(rule, added, incidental) == expected


def test_report_counts_added_events_and_the_incidental_share_per_rule():
    rows, valid = rupture_pair()
    other_rows, _ = rupture_pair(pair=('IT', 'ES'))
    store = store_of(vote('FR', T0 - timedelta(days=20), vetoes=['DE']),                              # FR-DE : rôle de DE
                     vote('IT', T0 - timedelta(days=20), against=['BR'], result='rejected', index=1))  # IT-ES : fortuit
    ledger = replay_one(rows + other_rows, valid, store)
    rep = bt.report(ledger, store, [T0], bt.LAG_DAYS)
    r1b = rep['rules']['R1-B']
    assert (r1b['added'], r1b['added_incidental'], r1b['incidental_share']) == (2, 1, 0.5)
    assert rep['rules']['R2-B']['added'] == 1 and rep['rules']['R2-B']['added_incidental'] is None
    assert rep['rules']['R1-A']['added'] == 0 and rep['un_events']['total'] == 2 and rep['un_events']['by_target'] == {'FR': 1, 'IT': 1}
    listed = rep['added']['R1-B']
    assert {a['event'].split(':')[0] for a in listed} == {'DE-FR', 'ES-IT'}
    json.dumps(rep)                                                                                   # sérialisable


def test_report_without_any_un_event_says_so():
    rows, valid = rupture_pair()
    store = MemoryStore()
    rep = bt.report(replay_one(rows, valid, store), store, [T0], bt.LAG_DAYS)
    assert any('rejouer les votes' in n for n in rep['notes'])
    assert all(r['verdict'] == 'sans effet' for r in rep['rules'].values())


def test_render_is_readable_french_and_lists_the_additions():
    rows, valid = rupture_pair()
    store = store_of(vote('FR', T0 - timedelta(days=20), vetoes=['DE']))
    text = bt.render(bt.report(replay_one(rows, valid, store), store, [T0], bt.LAG_DAYS))
    assert 'Rétro-essai de la corroboration par l\'ONU' in text and 'R2-B : 1 événements (+1)' in text
    assert 'Ajouts de R1-B' in text and 'DE-FR:rupture:tighten' in text and 'cible FR' in text


# --- lancement ------------------------------------------------------------------------------------------------------------------

class FakeDaily:
    def __init__(self, rows, valid):
        self.rows, self.valid = rows, valid

    def coverage(self, since=None):
        return [{'day': d.isoformat(), 'slots_expected': 96, 'slots_ok': 96} for d in sorted(self.valid)]

    def window(self, since, until=None, **kw):
        return [r for r in self.rows if since.isoformat() <= r['day'] <= (until or date(2999, 1, 1)).isoformat()]


def test_run_uses_only_complete_past_days_and_loads_the_events_once():
    rows, valid = rupture_pair()
    store = store_of(vote('FR', T0 - timedelta(days=20), vetoes=['DE']))
    queries = []
    real_query = store.query
    store.query = lambda **kw: queries.append(kw) or real_query(**kw)
    rep = bt.run(FakeDaily(rows, valid), store, days=90, today=T0 + timedelta(days=1))
    assert rep['period']['last'] == T0.isoformat() and rep['period']['days'] == 80
    assert len(queries) == 1 and queries[0]['limit'] >= 100000          # UNE lecture de la base ; le rejeu et le compte rendu lisent la copie
    assert rep['rules']['R2-B']['added'] == 1
    today = bt.run(FakeDaily(rows, valid), store, days=90, today=T0)                  # « aujourd'hui » est partiel : jamais rejoué
    assert today['period']['last'] == (T0 - timedelta(days=1)).isoformat()


def test_run_loads_the_decisions_that_precede_the_first_replayed_day():
    rows, valid = rupture_pair()
    store = store_of(vote('FR', T0 - timedelta(days=20), vetoes=['DE']))
    rep = bt.run(FakeDaily(rows, valid), store, days=3, today=T0 + timedelta(days=1))            # seuls les trois derniers jours sont rejoués
    assert rep['period']['days'] == 3 and rep['rules']['R2-B']['added'] == 1


def test_run_tells_how_many_replayed_days_could_actually_be_evaluated():
    rows, valid = rupture_pair()                                  # 80 jours complets se terminant à T0
    rep = bt.run(FakeDaily(rows, valid), store_of(), days=90, today=T0 + timedelta(days=1))
    first = T0 - timedelta(days=79)
    assert rep['coverage'] == {'valid_days': 80, 'first_valid': first.isoformat(),
                               'evaluable_from': (first + timedelta(days=42)).isoformat(), 'evaluable_days': 80 - 42}
    assert bt.EVALUABLE_AFTER_DAYS == 42
    assert not [n for n in rep['notes'] if 'évaluable' in n]
    short = bt.run(FakeDaily(*synth(weekly_noise(50))), store_of(), days=90, today=T0 + timedelta(days=1))
    assert short['coverage']['evaluable_days'] == 50 - 42 and any('trop mince' in n for n in short['notes'])
    assert 'jours évaluables' in bt.render(rep)


def test_the_first_evaluable_day_is_really_the_first_day_the_detector_can_conclude():
    """Contrôle indépendant de EVALUABLE_AFTER_DAYS : avant lui, le détecteur ne peut rien évaluer, à partir de lui il le peut."""
    rows, valid = synth(weekly_noise(80))
    series = bs.build_series(rows)[('DE', 'FR')]
    first = min(valid)
    before = first + timedelta(days=bt.EVALUABLE_AFTER_DAYS - 1)
    at = first + timedelta(days=bt.EVALUABLE_AFTER_DAYS)
    assert bs._eligible(series, valid, before) is False and bs._eligible(series, valid, at) is True


def test_run_without_any_complete_day_says_so():
    rep = bt.run(FakeDaily([], set()), MemoryStore(), days=90, today=T0)
    assert rep['period']['days'] == 0 and rep['notes'] == ['Aucun jour complet dans la période.']


def test_main_prints_the_report_and_writes_the_json_file(monkeypatch, capsys, tmp_path):
    rows, valid = rupture_pair()
    store = store_of(vote('FR', T0 - timedelta(days=20), vetoes=['DE']))
    monkeypatch.setattr('Flask.modules.relations.daily_store.PgDailyStore', lambda: FakeDaily(rows, valid))
    monkeypatch.setattr('Flask.modules.relations.store.PgStore', lambda: store)
    monkeypatch.setattr(bt, 'datetime', type('D', (), {'now': staticmethod(lambda tz=None: __import__('datetime').datetime(
        2026, 10, 7, 12, tzinfo=tz)), 'fromisoformat': staticmethod(__import__('datetime').datetime.fromisoformat)}))
    out = tmp_path / 'rapport.json'
    assert bt.main(['--days', '90', '--lag', '10', '--json', str(out)]) == 0
    text = capsys.readouterr().out
    assert 'R2-B' in text and str(out) in text
    saved = json.loads(out.read_text(encoding='utf-8'))
    assert saved['lag_days'] == 10 and saved['rules']['R2-B']['added'] == 1


def test_the_sources_it_reads_are_those_the_un_collector_writes():
    assert bt.SOURCE_VOTES == SOURCE_VOTES == 'un_sc_votes' and bt.SOURCE_RESOLUTIONS == 'un_sc_resolutions' and bt.UN_ACTOR == 'UN'
