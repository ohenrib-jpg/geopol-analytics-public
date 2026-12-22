"""Changements d'avis aux voyageurs -> événements de relation (couche travel, nature advisory)."""

import copy
import json
import os
from datetime import date

import Flask.modules.game_theory.travel_advisory_connector as tac
from Flask.modules.relations import advisory_events as ae
from Flask.modules.relations.model import KINDS, LAYERS, STANCES
from Flask.modules.relations.store import MemoryStore

ADV_FIXTURES = os.path.join(os.path.dirname(__file__), '..', '..', 'game_theory', 'tests', 'fixtures')


def snap(day, ok, **countries):
    """Instantané au format de `compact_snapshot` : pays -> {émetteur: (niveau, consigne partielle)}."""
    return {'date': day, 'ok': sorted(ok), 'c': {iso: {i: [lvl, part] for i, (lvl, part) in rows.items()}
                                                 for iso, rows in countries.items()}}


def by_key(events):
    return {(e.actor, e.target): e for e in events}


def test_escalation_becomes_a_tighten_event_dated_at_the_second_snapshot():
    events = ae.events_from_snapshots([snap('2026-10-06', ['CA', 'US']), snap('2026-10-07', ['CA', 'US'], US={'CA': (2, 0)})])
    assert len(events) == 1
    e = events[0]
    assert (e.source, e.layer, e.kind, e.actor, e.target) == ('travel_advisory', 'travel', 'advisory', 'CA', 'US')
    assert (e.stance, e.severity, e.event_date) == ('tighten', 2, date(2026, 10, 7))
    assert e.title == 'Avis aux voyageurs CA sur US : niveau 1 → 2'
    assert e.payload == {'issuer': 'CA', 'country': 'US', 'from': 1, 'to': 2, 'partial_from': False, 'partial_to': False,
                         'change': 'escalation', 'baseline_date': '2026-10-06'}
    assert 'de 1 à 2' in e.summary and '2026-10-06' in e.summary


def test_lifting_a_level_three_is_a_strong_ease_event():
    e = ae.events_from_snapshots([snap('2026-10-06', ['US'], RU={'US': (3, 0)}), snap('2026-10-07', ['US'])])[0]
    assert (e.stance, e.severity, e.actor, e.target) == ('ease', 3, 'US', 'RU')


def test_regional_changes_are_weaker_events():
    old = snap('2026-10-06', ['US'], MX={'US': (2, 0)}, FR={'US': (1, 1)})
    new = snap('2026-10-07', ['US'], MX={'US': (2, 1)}, FR={'US': (1, 0)})
    events = by_key(ae.events_from_snapshots([old, new]))
    assert (events[('US', 'MX')].stance, events[('US', 'MX')].severity) == ('tighten', 2)
    assert (events[('US', 'FR')].stance, events[('US', 'FR')].severity) == ('ease', 1)
    assert 'consigne partielle relevée' in events[('US', 'MX')].title
    assert 'régions' in events[('US', 'MX')].summary


def test_an_issuer_that_did_not_answer_both_days_produces_nothing():
    old = snap('2026-10-06', ['US'], RU={'US': (3, 0)})
    new = snap('2026-10-07', ['US', 'NL'], RU={'US': (3, 0), 'NL': (4, 0)})
    assert ae.events_from_snapshots([old, new]) == []


def test_gaps_longer_than_five_days_and_same_day_snapshots_are_not_compared():
    a, b = snap('2026-10-01', ['US'], RU={'US': (2, 0)}), snap('2026-10-07', ['US'], RU={'US': (4, 0)})
    assert ae.events_from_snapshots([a, b]) == []                       # 6 jours : date du changement inconnue
    assert len(ae.events_from_snapshots([a, snap('2026-10-06', ['US'], RU={'US': (4, 0)})])) == 1   # 5 jours : accepté
    same = snap('2026-10-07', ['US'], RU={'US': (4, 0)})
    assert ae.events_from_snapshots([same, copy.deepcopy(same)]) == []
    assert ae.events_from_snapshots([{'date': 'pas une date', 'ok': ['US'], 'c': {}}, a]) == []
    assert ae.events_from_snapshots([]) == [] and ae.events_from_snapshots([a]) == []


def test_history_order_does_not_matter_and_garbage_entries_are_ignored():
    d1, d2, d3 = (snap('2026-10-05', ['US']), snap('2026-10-06', ['US'], RU={'US': (3, 0)}),
                  snap('2026-10-07', ['US'], RU={'US': (4, 0)}))
    events = ae.events_from_snapshots([d3, None, 'x', {}, d1, d2])
    assert [(e.event_date.isoformat(), e.payload['from'], e.payload['to']) for e in events] == [
        ('2026-10-06', 1, 3), ('2026-10-07', 3, 4)]


def test_france_no_longer_listing_a_country_in_red_is_an_ease_event_with_no_new_level():
    old = snap('2026-10-06', ['FR', 'US'], IR={'FR': (4, 0)})
    new = snap('2026-10-07', ['FR', 'US'])
    events = ae.events_from_snapshots([old, new])
    assert len(events) == 1
    e = events[0]
    assert (e.actor, e.target, e.kind, e.stance, e.severity, e.event_date) == ('FR', 'IR', 'advisory', 'ease', 4, date(2026, 10, 7))
    assert e.title == "Avis aux voyageurs FR sur IR : n'est plus formellement déconseillé"
    assert e.payload['change'] == 'lapsed' and e.payload['from'] == 4 and e.payload['to'] is None
    assert "n'est pas lisible" in e.summary                                    # le niveau actuel n'est pas inventé
    assert e.source_id.startswith('FR:IR:2026-10-07:4>None:')


def test_a_chinese_reminder_leaving_its_window_makes_no_event_but_a_new_one_does():
    expired = ae.events_from_snapshots([snap('2026-10-06', ['CN', 'US'], ML={'CN': (3, 0)}), snap('2026-10-07', ['CN', 'US'])])
    assert expired == []                                  # un rappel qui sort de sa fenêtre n'assouplit rien
    raised = ae.events_from_snapshots([snap('2026-10-06', ['CN', 'US']), snap('2026-10-07', ['CN', 'US'], ML={'CN': (4, 0)})])
    assert [(e.actor, e.target, e.stance, e.severity) for e in raised] == [('CN', 'ML', 'tighten', 4)]


def test_an_issuer_added_by_a_later_release_does_not_create_a_wave_of_events():
    old = snap('2026-10-06', ['US'], RU={'US': (3, 0)})
    new = snap('2026-10-07', ['US', 'JP', 'NZ'], RU={'US': (3, 0), 'JP': (4, 0), 'NZ': (3, 0)})
    assert ae.events_from_snapshots([old, new]) == []


def test_every_event_is_valid_for_the_model_and_has_a_distinct_key():
    old = snap('2026-10-06', ['US', 'CA'], RU={'US': (3, 0)}, MX={'US': (2, 0)}, FR={'US': (1, 1)})
    new = snap('2026-10-07', ['US', 'CA'], RU={'US': (4, 0)}, MX={'US': (1, 0)}, FR={'US': (1, 0)}, EG={'CA': (3, 0)})
    events = ae.events_from_snapshots([old, new])
    assert len(events) == 4 and len({e.key() for e in events}) == 4
    for e in events:
        assert e.layer in LAYERS and e.kind in KINDS and e.stance in STANCES and 1 <= e.severity <= 4
        assert len(e.actor) == 2 and len(e.target) == 2


def test_record_is_idempotent_and_replaying_the_whole_history_adds_nothing():
    history = [snap('2026-10-06', ['CA']), snap('2026-10-07', ['CA'], US={'CA': (2, 0)}),
               snap('2026-10-08', ['CA'], US={'CA': (3, 0)})]
    store = MemoryStore()
    first = ae.record(store=store, history=history)
    assert first == {'success': True, 'snapshots': 3, 'events': 2, 'new': 2}
    assert ae.record(store=store, history=history) == {'success': True, 'snapshots': 3, 'events': 2, 'new': 0}
    later = history + [snap('2026-10-09', ['CA'], US={'CA': (3, 0)})]
    assert ae.record(store=store, history=later)['new'] == 0              # rien n'a changé le dernier jour
    rows = store.query(actor='CA', target='US')
    assert [r['payload']['to'] for r in rows] == [3, 2]                    # plus récent d'abord


def test_record_never_raises_when_the_database_is_down():
    class Down(MemoryStore):
        def insert_many(self, events):
            raise RuntimeError('connexion refusée')
    out = ae.record(store=Down(), history=[snap('2026-10-06', ['US']), snap('2026-10-07', ['US'], RU={'US': (3, 0)})])
    assert out['success'] is False and 'connexion refusée' in out['error']


def test_real_advisory_fixtures_then_canada_raising_its_level_on_the_united_states():
    """Instantané construit sur les extraits réels du 7 octobre 2026 (lot 6a) ; seul changement : l'avis du Canada sur les
    États-Unis passe de 1 à 2, le scénario décrit par l'utilisateur (contrôlé, pas observé)."""
    def load(name):
        with open(os.path.join(ADV_FIXTURES, f'advisories_{name}.json'), encoding='utf-8') as fh:
            return json.load(fh)
    issuers = {'US': tac.parse_us(load('us'))[0], 'CA': tac.parse_ca(load('ca'))[0], 'GB': tac.parse_uk(load('uk'))[0]}
    agg = tac.aggregate(issuers, '2026-10-07T06:15:00')
    day1 = tac.compact_snapshot(agg, ['US', 'CA', 'GB'], '2026-10-07')
    changed = copy.deepcopy(agg)
    changed['US']['issuers']['CA'] = {'level': 2, 'partial': False}
    day2 = tac.compact_snapshot(changed, ['US', 'CA', 'GB'], '2026-10-08')
    events = ae.events_from_snapshots([day1, day2])
    assert len(day1['c']) > 30, 'le jeu réel contient des dizaines de pays notables'
    assert len(events) == 1
    e = events[0]
    assert (e.actor, e.target, e.stance, e.severity, e.event_date) == ('CA', 'US', 'tighten', 2, date(2026, 10, 8))
