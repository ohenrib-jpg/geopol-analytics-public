"""
Balayage Delta : les signaux faibles sont ceux du module weak_signals (événements actifs et extrêmes d'hier et
d'aujourd'hui, table `signal_events`), comme pour OMEGA (addendum 130).

Constat : `delta_collector._collect_weak_signals` lisait la table `weak_indicators`, obsolète (premier développement du
module, mis en dormance, décision de l'auteur du 30/11/2026), et avalait l'erreur ; la même lecture avait été corrigée pour
OMEGA (O0-bis, 22/10/2026), pas pour Delta. Doublure : le stockage des événements (MemorySignalStore, ou `events` remplacé) ;
le contenu réel de `signal_events` se lit avec `commande_jour_incomplet_130.sh`.
"""

from datetime import date, timedelta

from Flask.lib.delta_collector import DeltaCollector
from Flask.modules.weak_signals import store
from Flask.modules.weak_signals.store import Event, MemorySignalStore

TODAY = date(2026, 11, 30)


def _event(day, level, subject):
    return Event('med.sector_share', subject, day, level, 'down', -4.0, 0.0, 0.0, 0.0, {}, 2, 3, {})


def test_delta_counts_the_active_and_extreme_events_of_the_weak_signals_module(monkeypatch):
    monkeypatch.setattr(store.PgSignalStore, 'events', lambda self, since=None: [
        {'level': 'active'}, {'level': 'extreme'}, {'level': 'watch'}])
    assert DeltaCollector()._collect_weak_signals() == {'weak_signals': 2}     # l'ancien code, sans contexte : {}


def test_an_unreadable_events_table_gives_no_value_not_zero(monkeypatch):
    def broken(self, since=None):
        raise RuntimeError('relation "signal_events" does not exist')
    monkeypatch.setattr(store.PgSignalStore, 'events', broken)
    assert DeltaCollector()._collect_weak_signals() == {}


def test_only_yesterday_and_today_count():
    mem = MemorySignalStore()
    mem.upsert_events([_event(TODAY, 'active', 'sector:energy'), _event(TODAY - timedelta(days=1), 'extreme', 'sector:tech'),
                       _event(TODAY - timedelta(days=2), 'active', 'sector:metals'), _event(TODAY, 'watch', 'sector:agri')])
    assert store.recent_strong_events(mem, today=TODAY) == 2
