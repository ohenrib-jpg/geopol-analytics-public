"""
Enregistreurs, stockage, passage complet et tâche des signaux faibles.

Les formes de points (historiques de l'archive, Facteur Z, secteurs Investo, graphe OMEGA) sont celles que les producteurs
écrivent (relevées dans leur code), pas des extraits de production. Sans base : stockages en mémoire. Avec
ARCHIVE_TEST_DATABASE_URL (base jetable ; schéma propre au test) : le SQL réel de PgSignalStore.
"""

import json
import os
import re
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from Flask.modules.archive.store import MemoryArchiveStore, Row
from Flask.modules.relations.model import RelationEvent
from Flask.modules.relations.store import MemoryStore as RelationsStore
from Flask.modules.weak_signals import detect, recorders, registry, runner
from Flask.modules.weak_signals.store import Birth, Event, MemorySignalStore, Observation, PgSignalStore

NOW = datetime(2026, 10, 8, 6, 0, tzinfo=timezone.utc)
TODAY = NOW.date()
ROOT = Path(__file__).resolve().parents[4]


def utc(*a):
    return datetime(*a, tzinfo=timezone.utc)


class FakeRedis:
    def __init__(self, data=None):
        self.data = {k: v if isinstance(v, str) else json.dumps(v) for k, v in (data or {}).items()}

    def get(self, key):
        return self.data.get(key)


def archive_with(**series):
    """{clé Redis: [(jour ou instant, point)]} -> archive en mémoire, avec la granularité qui convient."""
    store = MemoryArchiveStore()
    rows = []
    for key, points in series.items():
        for when, point in points:
            gran = 'day' if isinstance(when, date) and not isinstance(when, datetime) else 'instant'
            ts = utc(when.year, when.month, when.day) if gran == 'day' else when
            rows.append(Row('redis', key.replace('__', ':'), ts, gran, point))
    store.upsert_many(rows)
    return store


def ctx_of(archive=None, redis=None, history=None, now=NOW, relations=None):
    return recorders.Context(now=now, archive=archive or MemoryArchiveStore(), redis=redis, indicator_history=history,
                             relations=relations)


def days(n, end=TODAY):
    return [end - timedelta(days=n - i) for i in range(n)]


# --- registre ---------------------------------------------------------------------------------------------------------------

def test_subject_identifiers_are_ascii_lowercase_and_typed():
    assert registry.subject('zone', 'Cap de Bonne-Espérance') == 'zone:cap-de-bonne-esperance'
    assert registry.subject('zone', 'Øresund') == 'zone:oresund'
    assert registry.subject('zone', 'Bab-el-Mandeb') == 'zone:bab-el-mandeb'
    assert registry.subject('system', 'lsi-bdi_anomaly') == 'system:lsi-bdi_anomaly'
    assert registry.valid_subject('country:ir') and not registry.valid_subject('Ormuz') and not registry.valid_subject('zone:')
    with pytest.raises(ValueError):
        registry.subject('planet', 'mars')
    with pytest.raises(ValueError):
        registry.subject('zone', '???')


def test_registry_is_consistent():
    ids = [m.id for m in registry.METRICS]
    assert len(ids) == len(set(ids)) == len(registry.BY_ID)
    for m in registry.METRICS:
        assert m.panel in registry.PANELS and m.transform in registry.TRANSFORMS
        assert m.min_n >= 14 and m.window_days >= 14 and m.method and m.label
        assert m.floor_abs >= 0 and m.floor_rel >= 0
        if m.derived:
            assert m.family == 'derived'
        else:
            assert m.lineage and m.family == '+'.join(m.lineage)
        assert set(m.detect_kwargs()) == {'window_days', 'min_n', 'transform', 'floor_rel', 'floor_abs', 'min_level'}


def test_every_limit_is_a_known_code_and_every_code_is_used():
    used = {code for m in registry.METRICS for code in m.limits}
    assert used <= set(registry.LIMITS_FR)
    assert set(registry.LIMITS_FR) <= used                                         # aucun texte orphelin
    for m in registry.METRICS:
        if m.derived:
            assert 'derived' in m.limits                                           # une mesure dérivée le dit toujours


def test_composite_indices_and_omega_never_corroborate():
    for mid in ('log.lsi_score', 'log.lsi_component', 'mkt.cascade_index', 'mkt.carry_trade_index', 'mkt.correlation_regime',
                'mkt.regime_score', 'mkt.bond_equity_divergence', 'mkt.refuge_flow_index', 'mkt.concentration_index',
                'sys.omega_new_nodes'):
        assert registry.BY_ID[mid].derived is True
    assert registry.BY_ID['log.ais_transit'].family == 'ais'
    assert registry.BY_ID['soc.fz_global'].lineage == ('rss', 'social')          # le Facteur Z mêle presse et réseaux


def test_every_metric_a_recorder_can_write_is_registered():
    text = (ROOT / 'Flask/modules/weak_signals/recorders.py').read_text(encoding='utf-8')
    produced = set(re.findall(r"'((?:log|mkt|soc|sys|rel|med)\.[a-z_]+)'", text))
    assert produced and produced <= set(registry.BY_ID)
    assert {m.id for m in registry.METRICS} <= produced                          # et aucune mesure déclarée sans enregistreur


# --- archive ----------------------------------------------------------------------------------------------------------------

BREADTH = {'score': 40.0, 'level': 'LOW', 'sp_div': 0.4, 'ndx_div': -0.2, 'signal_count': 1}


def test_archive_series_become_daily_observations_with_their_history():
    archive = archive_with(economic__breadth__history=[(d, dict(BREADTH, sp_div=i * 0.1)) for i, d in enumerate(days(40))])
    obs, report = recorders.collect_archive(ctx_of(archive))
    sp = [o for o in obs if o.metric == 'mkt.breadth_sp_div']
    assert len(sp) == 40 and all(o.subject == 'system:us-breadth' for o in sp)
    assert sp[0].day == days(40)[0] and sp[-1].value == pytest.approx(3.9)
    assert [o.metric for o in obs if o.subject == 'system:nasdaq-breadth'] == ['mkt.breadth_ndx_div'] * 40
    assert report['keys']['economic:breadth:history']['points'] == 80 and report['keys']['economic:breadth:history']['error'] is None
    assert recorders.collect_archive(ctx_of(archive))[0] == obs                  # relancer redonne exactement la même chose


def test_a_missing_or_non_numeric_value_is_skipped_never_recorded_as_zero():
    archive = archive_with(economic__breadth__history=[(TODAY - timedelta(days=3), dict(BREADTH, sp_div=None)),
                                                      (TODAY - timedelta(days=2), dict(BREADTH, sp_div='n/a')),
                                                      (TODAY - timedelta(days=1), dict(BREADTH, sp_div=float('nan'))),
                                                      (TODAY, dict(BREADTH, sp_div=0.7))])
    obs, report = recorders.collect_archive(ctx_of(archive))
    assert [(o.metric, o.value) for o in obs if o.metric == 'mkt.breadth_sp_div'] == [('mkt.breadth_sp_div', 0.7)]
    assert report['keys']['economic:breadth:history']['skipped'] >= 3


def test_a_boolean_is_not_a_value():
    archive = archive_with(economic__breadth__history=[(TODAY - timedelta(days=1), dict(BREADTH, sp_div=True)),
                                                      (TODAY, dict(BREADTH, sp_div=0.7))])
    obs, _ = recorders.collect_archive(ctx_of(archive))
    assert [o.value for o in obs if o.metric == 'mkt.breadth_sp_div'] == [0.7]


def test_the_day_of_an_archived_point_is_its_utc_day_whatever_the_zone_it_comes_back_in():
    """PostgreSQL rend `ts` dans le fuseau de la session (Europe/Paris sur le serveur) : le jour doit rester le jour UTC."""
    paris = timezone(timedelta(hours=2))
    late = datetime(2026, 10, 8, 0, 30, tzinfo=paris)                                  # = 7 octobre 22 h 30 UTC
    archive = MemoryArchiveStore()
    archive.upsert_many([Row('redis', 'economic:cascade_index:history', late, 'instant', {'score': 33.0})])
    obs, _ = recorders.collect_archive(ctx_of(archive))
    assert [(o.day, o.value) for o in obs] == [(date(2026, 10, 7), 33.0)]


def test_the_current_day_is_marked_partial_and_older_days_are_not():
    archive = archive_with(economic__cascade_index__history=[(TODAY - timedelta(days=1), {'score': 30.0}), (TODAY, {'score': 31.0})])
    obs, _ = recorders.collect_archive(ctx_of(archive))
    by_day = {o.day: o for o in obs}
    assert by_day[TODAY].quality.get('partial') is True and 'partial' not in by_day[TODAY - timedelta(days=1)].quality
    assert by_day[TODAY].metric == 'mkt.cascade_index' and by_day[TODAY].subject == 'system:cascade'


def test_lsi_components_and_port_regions_get_their_own_subjects():
    archive = archive_with(
        economic__logistics_stress__history=[(TODAY, {'score': 52.0, 'level': 'ELEVATED', 'confidence': 0.67,
                                                      'components': {'bdi_anomaly': 40.0, 'hhi_concentration': None, 'ais_chokepoints': 61.0}})],
        port__occupancy__history=[(TODAY, {'global_index': 55.1, 'regional': {'asia': 60.0, 'europe': 48.5}, 'ports_measured': 14})])
    obs, _ = recorders.collect_archive(ctx_of(archive))
    got = {(o.metric, o.subject): o.value for o in obs}
    assert got[('log.lsi_score', 'system:lsi')] == 52.0
    assert got[('log.lsi_component', 'system:lsi-bdi_anomaly')] == 40.0 and got[('log.lsi_component', 'system:lsi-ais_chokepoints')] == 61.0
    assert ('log.lsi_component', 'system:lsi-hhi_concentration') not in got                      # composante muette : rien
    assert got[('log.port_activity', 'system:ports-global')] == 55.1 and got[('log.port_activity', 'system:ports-asia')] == 60.0


def test_ais_snapshots_of_a_day_are_reduced_to_their_median_with_their_count():
    snap = lambda h, **p: (utc(2026, 10, 7, h), {'schema': 2, 'timestamp': utc(2026, 10, 7, h).isoformat(), 'passages': p, 'total_vessels': sum(p.values())})  # noqa: E731
    archive = archive_with(lsi__transit__history=[snap(1, Ormuz=60, **{'Bab-el-Mandeb': 20}), snap(9, Ormuz=100), snap(17, Ormuz=58, **{'Cap de Bonne-Espérance': 33}),
                                                 (utc(2026, 10, 8, 1), {'passages': {'Ormuz': 51}})])
    obs, info = recorders.collect_archive(ctx_of(archive))
    ormuz = {o.day: o for o in obs if o.subject == 'zone:ormuz'}
    assert (ormuz[date(2026, 10, 7)].value, ormuz[date(2026, 10, 7)].n) == (60.0, 3)               # médiane, pas moyenne (72,7)
    # le 8, jour en cours : un relevé contre trois la veille, moins de la moitié, n'est pas encore une mesure (décision de
    # l'auteur du 01/12/2026, addendum 131 ; ce test exigeait l'enregistrement de ce relevé). Un jour en cours assez relevé,
    # marqué « partial » : test_daily_median_today.py
    assert date(2026, 10, 8) not in ormuz
    assert info['today_incomplete']['log.ais_transit zone:ormuz'] == {'readings': 1, 'usual': 3}
    assert {o.subject for o in obs} >= {'zone:bab-el-mandeb', 'zone:cap-de-bonne-esperance'}


def test_history_older_than_the_backfill_window_is_ignored():
    archive = archive_with(economic__cascade_index__history=[(TODAY - timedelta(days=recorders.BACKFILL_DAYS + 5), {'score': 10.0}),
                                                            (TODAY - timedelta(days=5), {'score': 20.0})])
    obs, _ = recorders.collect_archive(ctx_of(archive))
    assert [o.value for o in obs] == [20.0]


def test_an_unreadable_archive_key_is_reported_and_the_others_still_read():
    class Flaky(MemoryArchiveStore):
        def rows(self, source, key, **kw):
            if key == 'economic:breadth:history':
                raise RuntimeError('connexion perdue')
            return super().rows(source, key, **kw)
    archive = Flaky()
    archive.upsert_many([Row('redis', 'economic:cascade_index:history', utc(2026, 10, 7), 'day', {'score': 30.0})])
    obs, report = recorders.collect_archive(ctx_of(archive))
    assert 'connexion perdue' in report['keys']['economic:breadth:history']['error'] and [o.metric for o in obs] == ['mkt.cascade_index']


def test_a_value_stored_as_json_text_is_read_too():
    archive = MemoryArchiveStore()
    archive.upsert_many([Row('redis', 'economic:cascade_index:history', utc(2026, 10, 7), 'day', {'score': 30.0})])
    archive.data[next(iter(archive.data))] = archive.data[next(iter(archive.data))]._replace(value=json.dumps({'score': 33.0}))
    obs, _ = recorders.collect_archive(ctx_of(archive))
    assert obs[0].value == 33.0


# --- Facteur Z --------------------------------------------------------------------------------------------------------------

def test_facteur_z_keeps_the_last_value_of_each_day_and_counts_the_readings():
    rows = [{'recorded_at': f'2026-10-0{d}T{h:02d}:15:02+00:00', 'value': {'score': float(d + h / 100), 'tension': 'x'}}
            for d in (5, 6, 7) for h in (0, 6, 12, 18)]
    rows += [{'recorded_at': 'n/a', 'value': {'score': 1.0}}, {'recorded_at': '2026-10-07T20:00:00+00:00', 'value': {'score': None}}]
    seen = {}
    obs, report = recorders.collect_facteur_z(ctx_of(history=lambda *a: seen.setdefault('args', a) and rows))
    assert [(o.day.day, o.value, o.n) for o in obs] == [(5, 5.18, 4), (6, 6.18, 4), (7, 7.18, 4)]
    assert all(o.metric == 'soc.fz_global' and o.subject == 'system:media-social-gap' for o in obs)
    assert report['skipped'] == 2 and seen['args'][0] == 'facteur_z'
    assert recorders.collect_facteur_z(ctx_of())[0] == []                          # pas de lecteur d'historique : rien


def test_facteur_z_day_is_the_utc_day_whatever_the_machine_zone(monkeypatch):
    import time
    monkeypatch.setenv('TZ', 'Asia/Tokyo')
    time.tzset()
    try:
        rows = [{'recorded_at': '2026-10-07T20:00:00+00:00', 'value': {'score': 4.0}}]      # le 8 octobre à 05 h à Tokyo
        obs, _ = recorders.collect_facteur_z(ctx_of(history=lambda *a: rows))
        assert [o.day for o in obs] == [date(2026, 10, 7)]
    finally:
        monkeypatch.undo()
        time.tzset()


# --- secteurs Investo -------------------------------------------------------------------------------------------------------

INVESTO = [{'id': 'energie', 'rss': 48.0, 'social': 55.0, 'z': 0.35, 'rssVol': 120, 'socVol': 15, 'diverge': False},
           {'id': 'tech', 'z': -1.4, 'rssVol': 80, 'socVol': 200, 'interp_key': 'fz_press_negative'},
           {'id': 'sante', 'z': None, 'rssVol': 0, 'socVol': 0},                  # repli : aucune mesure
           'intrus']


def test_investo_sector_values_are_signed_and_carry_their_volumes():
    obs, report = recorders.collect_investo_sectors(ctx_of(redis=FakeRedis({'investo:facteur_z': INVESTO})))
    assert [(o.subject, o.value, o.n) for o in obs] == [('sector:energie', 0.35, 15), ('sector:tech', -1.4, 80)]
    assert obs[0].day == TODAY and obs[0].quality['partial'] is True and obs[0].quality['rss_n'] == 120
    assert report == {'sectors': 2, 'skipped': 2, 'absent': False}


def test_investo_sector_absent_key_is_reported():
    assert recorders.collect_investo_sectors(ctx_of(redis=FakeRedis())) == ([], {'sectors': 0, 'absent': True})
    assert recorders.collect_investo_sectors(ctx_of())[1]['absent'] is True


# --- nœuds OMEGA ------------------------------------------------------------------------------------------------------------

def graph(*nodes):
    return {'nodes': [{'id': i, 'label': label, 'type': t, 'domain': d} for i, label, t, d in nodes], 'links': [], 'meta': {}}


EXISTING = (('evt_1', 'Blocage détroit', 'event', 'conflict'), ('mkt_brent', 'Brent', 'market', 'financial'),
            ('flux_oil_asia', 'Pétrole Asie', 'flow', 'strategic'))


def omega_pass(store, nodes, when):
    return recorders.collect_omega_births(ctx_of(redis=FakeRedis({'omega:network_graph': graph(*nodes)}), now=when), store)


def test_the_first_omega_pass_only_seeds_the_table():
    store = MemorySignalStore()
    obs, report = omega_pass(store, EXISTING, NOW)
    assert report['seeded'] is True and report['new'] == 3
    assert [(o.day, o.value) for o in obs] == [(TODAY, 0.0)]                      # des nœuds existants ne sont pas des naissances
    assert all(b.seed for b in store.births.values())


def test_new_nodes_are_counted_by_day_with_their_designations_and_zero_days_are_kept():
    store = MemorySignalStore()
    omega_pass(store, EXISTING, utc(2026, 10, 5, 6))
    omega_pass(store, EXISTING + (('evt_2', 'Embargo gazier', 'event', 'conflict'), ('media_4', 'Bruit médias', 'media', 'media')),
               utc(2026, 10, 5, 9))
    obs, _ = omega_pass(store, EXISTING + (('evt_2', 'Embargo gazier', 'event', 'conflict'), ('media_4', 'Bruit médias', 'media', 'media'),
                                           ('evt_3', 'Grève portuaire', 'event', 'conflict'), ('fin_x', 'Spread', 'finance', 'financial')),
                        NOW)
    by_day = {o.day: o for o in obs}
    assert [o.day for o in obs] == [date(2026, 10, d) for d in range(5, 9)]
    assert by_day[date(2026, 10, 5)].value == 1.0 and by_day[date(2026, 10, 5)].quality['labels'] == ['Embargo gazier']
    assert by_day[date(2026, 10, 5)].quality['unstable'] == 1                       # media_4 : identifiant par position
    assert by_day[date(2026, 10, 6)].value == 0.0 and by_day[date(2026, 10, 7)].value == 0.0   # jours sans naissance : zéro réel
    assert by_day[date(2026, 10, 8)].value == 2.0 and by_day[date(2026, 10, 8)].quality['types'] == {'event': 1, 'finance': 1}
    assert by_day[date(2026, 10, 8)].quality['partial'] is True


def test_only_unknown_nodes_are_sent_to_the_store():
    class Spy(MemorySignalStore):
        sent = []

        def insert_births(self, births):
            births = list(births)
            Spy.sent.append(sorted(b.node_id for b in births))
            return super().insert_births(births)
    store = Spy()
    omega_pass(store, EXISTING, utc(2026, 10, 5, 6))
    omega_pass(store, EXISTING + (('evt_2', 'Embargo', 'event', 'conflict'),), utc(2026, 10, 5, 9))
    omega_pass(store, EXISTING + (('evt_2', 'Embargo', 'event', 'conflict'),), utc(2026, 10, 5, 10))
    assert Spy.sent == [['evt_1', 'flux_oil_asia', 'mkt_brent'], ['evt_2'], []]


def test_a_node_that_disappears_and_comes_back_is_not_a_new_birth():
    store = MemorySignalStore()
    omega_pass(store, EXISTING, utc(2026, 10, 1, 6))
    omega_pass(store, EXISTING[:2], utc(2026, 10, 3, 6))                           # flux_oil_asia disparaît
    obs, _ = omega_pass(store, EXISTING, NOW)                                      # et revient plus de 7 jours après
    assert sum(o.value for o in obs) == 0.0


def test_omega_without_a_graph_records_nothing():
    assert recorders.collect_omega_births(ctx_of(redis=FakeRedis()), MemorySignalStore()) == ([], {'graph': False, 'new': 0})
    assert recorders.node_is_stable('evt_1') and not recorders.node_is_stable('media_3')


# --- rythme des mesures d'État (REL-4) -----------------------------------------------------------------------------------------
# NOW est un jeudi (2026-10-08). Les actes sont posés à la main ; les valeurs attendues sont comptées sur le papier, jour par jour.

def act(source_id, day, layer='trade', source='federal_register', targets=('CN',), kind='tariff'):
    """Un acte d'État : une ligne par cible, comme dans `relation_events`."""
    return [RelationEvent(source=source, source_id=source_id, layer=layer, kind=kind, actor='US', event_date=day,
                          title=f'acte {source_id}', target=t) for t in targets]


def relations_with(*acts):
    store = RelationsStore()
    for rows in acts:
        store.insert_many(rows)
    return store


def D(month, day):
    return date(2026, month, day)


def rhythm(store, now=NOW):
    obs_, info = recorders.collect_measure_rhythm(ctx_of(relations=store, now=now))
    return {(o.subject, o.day): o for o in obs_}, info


SCENARIO = (
    # --- trade : l'UE est en place dès le 1er septembre, le Federal Register depuis le lundi 14 septembre -> la série commence le 14
    act('EU-0', D(9, 1), source='eu_sanctions_map', kind='embargo'),
    act('FR-A', D(9, 14), targets=('CN', 'RU', 'IR')),                       # trois lignes, UN acte
    act('FR-B', D(9, 14)),                                                   # deuxième acte du lundi 14
    act('FR-C', D(9, 19)),                                                   # samedi -> lundi 21
    act('FR-D', D(9, 20)),                                                   # dimanche -> lundi 21
    act('FR-E', D(9, 21)),                                                   # lundi 21
    act('EU-1', D(9, 21), source='eu_sanctions_map', kind='embargo'),        # lundi 21, autre source
    act('FR-F', D(10, 8)),                                                   # aujourd'hui (jeudi)
    act('FR-G', D(10, 10)),                                                  # samedi à venir : pas encore
    # --- sanction : Royaume-Uni dès le 15 septembre, OFAC depuis le mercredi 30 -> la série commence le 30
    act('UK-0', D(9, 15), layer='sanction', source='uk_sanctions', kind='designation'),
    act('OF-1', D(9, 30), layer='sanction', source='ofac_actions', kind='designation', targets=('RU', 'BY')),
    act('UK-1', D(10, 2), layer='sanction', source='uk_sanctions', kind='designation'),
    act('OF-2', D(10, 4), layer='sanction', source='ofac_actions', kind='designation'),        # dimanche -> lundi 5
    act('UK-2', D(10, 5), layer='sanction', source='uk_sanctions', kind='designation'),
    # --- hors périmètre : l'ONU (diplomatie) et les avis aux voyageurs ne comptent pas
    act('UN-1', D(10, 6), layer='diplomacy', source='un_sc_resolutions', kind='un_resolution'),
    act('TR-1', D(10, 7), layer='travel', source='travel_advisory', kind='advisory'),
)


def test_business_day_moves_a_weekend_act_to_the_next_monday_and_keeps_weekdays():
    assert [recorders.business_day(D(10, d)) for d in (5, 6, 7, 8, 9)] == [D(10, 5), D(10, 6), D(10, 7), D(10, 8), D(10, 9)]
    assert recorders.business_day(D(10, 3)) == D(10, 5) and recorders.business_day(D(10, 4)) == D(10, 5)       # samedi, dimanche
    assert recorders.business_day(D(12, 26)) == D(12, 28)                                                       # change de mois
    assert recorders.business_day(date(2026, 12, 27)) == date(2026, 12, 28)


def test_sanction_series_counts_acts_per_business_day_from_the_day_the_last_source_is_in_place():
    got, info = rhythm(relations_with(*SCENARIO))
    subject = 'system:measures-sanction'
    days_ = sorted(d for s, d in got if s == subject)
    assert days_ == [D(9, 30), D(10, 1), D(10, 2), D(10, 5), D(10, 6), D(10, 7), D(10, 8)]          # pas de week-end, début le 30/9
    assert [got[(subject, d)].value for d in days_] == [1.0, 0.0, 1.0, 2.0, 0.0, 0.0, 0.0]          # OF-1 (2 lignes = 1), UK-1, OF-2 + UK-2
    assert got[(subject, D(10, 5))].quality['weekend_acts'] == 1 and got[(subject, D(10, 5))].quality['by_source'] == {'ofac_actions': 1, 'uk_sanctions': 1}
    assert got[(subject, D(9, 30))].quality['by_source'] == {'ofac_actions': 1} and got[(subject, D(10, 1))].quality['by_source'] == {}
    assert info['sanction'] == {'acts': 4, 'days': 7, 'start': '2026-09-30', 'sources': ['ofac_actions', 'uk_sanctions']}


def test_trade_series_rolls_weekend_acts_to_monday_ignores_other_layers_and_waits_for_future_days():
    got, info = rhythm(relations_with(*SCENARIO))
    subject = 'system:measures-trade'
    days_ = sorted(d for s, d in got if s == subject)
    expected_days = [D(9, 14), D(9, 15), D(9, 16), D(9, 17), D(9, 18), D(9, 21), D(9, 22), D(9, 23), D(9, 24), D(9, 25),
                     D(9, 28), D(9, 29), D(9, 30), D(10, 1), D(10, 2), D(10, 5), D(10, 6), D(10, 7), D(10, 8)]
    assert days_ == expected_days
    values = {d: got[(subject, d)].value for d in days_}
    assert values[D(9, 14)] == 2.0                                      # FR-A (3 lignes) + FR-B
    assert values[D(9, 21)] == 4.0                                      # FR-C (samedi) + FR-D (dimanche) + FR-E + EU-1
    assert values[D(10, 8)] == 1.0                                      # FR-F ; FR-G du samedi 10 n'est pas encore compté
    assert sum(values.values()) == 7.0 and all(v == 0.0 for d, v in values.items() if d not in (D(9, 14), D(9, 21), D(10, 8)))
    assert got[(subject, D(9, 21))].quality == {'source': 'relation_events', 'by_source': {'eu_sanctions_map': 1, 'federal_register': 3},
                                                'weekend_acts': 2}
    assert info['trade'] == {'acts': 7, 'days': 19, 'start': '2026-09-14', 'sources': ['eu_sanctions_map', 'federal_register']}
    assert {s for s, _ in got} == {'system:measures-trade', 'system:measures-sanction'}               # ni diplomatie ni voyage


def test_only_the_current_day_is_partial():
    got, _ = rhythm(relations_with(*SCENARIO))
    partial = sorted(d for (s, d), o in got.items() if o.quality.get('partial'))
    assert partial == [D(10, 8), D(10, 8)]                              # une par couche, le jeudi 8 seulement
    assert all(o.metric == 'rel.measures_rhythm' and o.n == 1 for o in got.values())


def test_on_a_weekend_the_series_stops_at_friday_which_is_then_final_and_weekend_acts_wait_for_monday():
    store = relations_with(*SCENARIO, act('FR-H', D(10, 9)), act('FR-I', D(10, 10)))
    saturday = datetime(2026, 10, 10, 9, 0, tzinfo=timezone.utc)
    got, _ = rhythm(store, now=saturday)
    trade = {d: o for (s, d), o in got.items() if s == 'system:measures-trade'}
    assert max(trade) == D(10, 9) and trade[D(10, 9)].value == 1.0 and 'partial' not in trade[D(10, 9)].quality     # vendredi : FR-H
    assert trade[D(10, 8)].value == 1.0 and 'partial' not in trade[D(10, 8)].quality
    monday = datetime(2026, 10, 12, 7, 0, tzinfo=timezone.utc)
    got, _ = rhythm(store, now=monday)
    trade = {d: o for (s, d), o in got.items() if s == 'system:measures-trade'}
    assert trade[D(10, 12)].value == 2.0 and trade[D(10, 12)].quality['weekend_acts'] == 2          # FR-G et FR-I, tous deux datés du samedi 10
    assert trade[D(10, 12)].quality['partial'] is True


def test_the_series_never_starts_before_the_backfill_window_and_has_one_value_per_weekday():
    store = relations_with(act('FR-0', D(1, 5)), act('EU-0', D(1, 6), source='eu_sanctions_map', kind='embargo'))
    got, info = rhythm(store)
    days_ = sorted(d for s, d in got if s == 'system:measures-trade')
    assert days_[0] == D(6, 10) and days_[-1] == D(10, 8)               # 120 jours avant le jeudi 8 octobre = le mercredi 10 juin
    assert len(days_) == 87 == sum(1 for i in range(121) if (D(6, 10) + timedelta(days=i)).weekday() < 5)
    assert info['trade']['start'] == '2026-06-10' and info['trade']['acts'] == 0


def test_the_series_starts_on_the_first_weekday_even_when_the_last_source_began_on_a_weekend():
    """La dernière source en place a produit son premier acte un dimanche : la série commence le lundi, et cet acte y est compté."""
    store = relations_with(act('EU-0', D(9, 1), source='eu_sanctions_map', kind='embargo'),
                           act('FR-S', D(9, 20)))                                # dimanche 20 septembre
    got, info = rhythm(store)
    days_ = sorted(d for s, d in got if s == 'system:measures-trade')
    assert days_[0] == D(9, 21) and info['trade']['start'] == '2026-09-21'
    assert got[('system:measures-trade', D(9, 21))].value == 1.0 and got[('system:measures-trade', D(9, 21))].quality['weekend_acts'] == 1


def test_a_source_whose_only_acts_are_still_to_come_does_not_postpone_the_start_of_the_series():
    """FR n'a qu'un acte daté d'un jour à venir : il n'est pas « en place », la série part de la source déjà présente."""
    store = relations_with(act('EU-0', D(9, 1), source='eu_sanctions_map', kind='embargo'), act('FR-G', D(10, 10)))
    got, info = rhythm(store)
    days_ = sorted(d for s, d in got if s == 'system:measures-trade')
    assert days_[0] == D(9, 1) and days_[-1] == D(10, 8) and info['trade']['sources'] == ['eu_sanctions_map']
    assert sum(o.value for (s, _), o in got.items() if s == 'system:measures-trade') == 1.0              # EU-0 seulement


def test_a_layer_without_any_act_gives_no_series_and_a_missing_store_is_reported():
    got, info = rhythm(relations_with(act('UN-1', D(10, 6), layer='diplomacy', source='un_sc_resolutions', kind='un_resolution')))
    assert got == {} and info == {'sanction': {'acts': 0, 'days': 0, 'start': None, 'sources': []},
                                  'trade': {'acts': 0, 'days': 0, 'start': None, 'sources': []}}
    assert recorders.collect_measure_rhythm(ctx_of()) == ([], {'absent': True})


class DateStore:
    """Un stockage qui rend de vrais objets `date` (et non des chaînes ISO) : la lecture doit les accepter."""
    def act_counts(self, layers, until=None):
        return [{'layer': 'trade', 'source': 'federal_register', 'day': D(10, 7), 'n': 3},
                {'layer': 'trade', 'source': 'eu_sanctions_map', 'day': D(10, 1), 'n': 1}]


def test_dates_given_as_date_objects_are_read_like_iso_strings():
    got, _ = recorders.collect_measure_rhythm(ctx_of(relations=DateStore()))
    values = {o.day: o.value for o in got}
    assert values[D(10, 7)] == 3.0 and values[D(10, 8)] == 0.0 and min(values) == D(10, 7)


def test_a_surge_of_acts_after_a_calm_period_is_an_active_signal_with_the_hand_computed_z():
    """40 jours ouvrés à 1,2,0,1,1 actes (médiane 1, MAD nulle -> plancher d'un acte) puis 8 actes trois jours de suite :
    z = 0,6745 x (8 - 1) / 1 = 4,72 le premier jour de la hausse, niveau actif, sens « up »."""
    pattern = [1, 2, 0, 1, 1]
    acts, calm, n = [], [], 0
    day = D(7, 6)                                                       # un lundi
    while day <= D(10, 1):                                              # jusqu'au jeudi 1er octobre inclus
        if day.weekday() < 5:
            k = pattern[n % 5]
            acts += [act(f'FR-{day.isoformat()}-{i}', day) for i in range(k)]
            n += 1
        day += timedelta(days=1)
    for d in (D(10, 2), D(10, 5), D(10, 6)):
        acts += [act(f'SURGE-{d.isoformat()}-{i}', d) for i in range(8)]
    store = relations_with(act('EU-0', D(7, 1), source='eu_sanctions_map', kind='embargo'), *acts)
    series = {o.day: o.value for o in recorders.collect_measure_rhythm(ctx_of(relations=store, now=utc(2026, 10, 6, 12)))[0]
              if o.subject == 'system:measures-trade'}
    metric = registry.BY_ID['rel.measures_rhythm']
    first = detect.read_day(series, D(10, 2), **metric.detect_kwargs())
    assert first.status == detect.OK and first.ref.median == 1.0 and first.ref.mad == 0.0 and first.ref.mad_effective == 1.0
    assert first.z == pytest.approx(0.6744897501960817 * 7)
    reading, cls = detect.detect(series, D(10, 6), **metric.detect_kwargs())
    assert cls.level in ('active', 'extreme') and cls.direction == 'up' and cls.persistence[0] >= 2


def test_a_quiet_series_with_ordinary_variation_gives_no_signal():
    pattern = [1, 2, 0, 1, 1]
    acts, n, day = [], 0, D(7, 6)
    while day <= D(10, 8):
        if day.weekday() < 5:
            acts += [act(f'FR-{day.isoformat()}-{i}', day) for i in range(pattern[n % 5])]
            n += 1
        day += timedelta(days=1)
    store = relations_with(act('EU-0', D(7, 1), source='eu_sanctions_map', kind='embargo'), *acts)
    obs_, _ = recorders.collect_measure_rhythm(ctx_of(relations=store))
    series = {o.day: o.value for o in obs_ if o.subject == 'system:measures-trade'}
    metric = registry.BY_ID['rel.measures_rhythm']
    for d in sorted(series)[-10:]:
        reading, cls = detect.detect(series, d, **metric.detect_kwargs())
        assert cls.level == 'none', (d, reading.z)


# --- stockage en mémoire ----------------------------------------------------------------------------------------------------

def obs(metric='mkt.cascade_index', subject='system:cascade', day=TODAY, value=1.0, n=1, **quality):
    return Observation(metric, subject, day, value, n, quality)


def test_memory_store_counts_inserted_updated_unchanged():
    store = MemorySignalStore()
    assert store.upsert_observations([obs(value=1.0), obs(day=TODAY - timedelta(days=1), value=2.0)]) == {'inserted': 2, 'updated': 0, 'unchanged': 0}
    assert store.upsert_observations([obs(value=1.0), obs(day=TODAY - timedelta(days=1), value=2.0)]) == {'inserted': 0, 'updated': 0, 'unchanged': 2}
    assert store.upsert_observations([obs(value=1.5), obs(day=TODAY + timedelta(days=1), value=3.0)]) == {'inserted': 1, 'updated': 1, 'unchanged': 0}
    assert store.upsert_observations([obs(value=1.5, partial=True)])['updated'] == 1                  # la qualité compte aussi
    assert store.series('mkt.cascade_index', 'system:cascade') == {TODAY - timedelta(days=1): 2.0, TODAY: 1.5, TODAY + timedelta(days=1): 3.0}


def test_memory_store_series_subjects_coverage_and_a_repeated_key_in_one_batch():
    store = MemorySignalStore()
    store.upsert_observations([obs(value=1.0), obs(value=9.0), obs(subject='system:carry-trade', day=TODAY - timedelta(days=4))])
    assert store.series('mkt.cascade_index', 'system:cascade')[TODAY] == 9.0                         # le dernier du lot
    assert store.subjects('mkt.cascade_index') == ['system:carry-trade', 'system:cascade']
    assert store.series('mkt.cascade_index', 'system:cascade', since=TODAY + timedelta(days=1)) == {}
    assert {(c['subject'], c['days']) for c in store.coverage()} == {('system:cascade', 1), ('system:carry-trade', 1)}
    assert store.observation('mkt.cascade_index', 'system:cascade', TODAY).value == 9.0 and store.observation('x', 'y:z', TODAY) is None


def event(day=TODAY, level='watch', z=2.7):
    return Event('mkt.cascade_index', 'system:cascade', day, level, 'up', z, 99.0, 50.0, 50.0, {'method': 'median_mad', 'n': 28}, 1, 3, {'a': 1})


def test_memory_store_events_are_rewritten_by_day_and_listed_newest_first():
    store = MemorySignalStore()
    store.upsert_events([event(), event(day=TODAY - timedelta(days=1), level='active')])
    store.upsert_events([event(level='active', z=3.9)])
    listed = store.events()
    assert [(e['day'], e['level']) for e in listed] == [(TODAY, 'active'), (TODAY - timedelta(days=1), 'active')]
    assert store.events(since=TODAY) == listed[:1]


# --- passage complet --------------------------------------------------------------------------------------------------------

def series_points(values, key_fields):
    return [(d, dict(key_fields, score=v)) for d, v in zip(days(len(values)), values)]


def test_detect_all_reports_building_ok_stale_and_low_level_series():
    store = MemorySignalStore()
    steady = [50.0 + (i % 3) for i in range(40)]
    store.upsert_observations([obs('mkt.cascade_index', 'system:cascade', d, v) for d, v in zip(days(40), steady)])
    store.upsert_observations([obs('mkt.carry_trade_index', 'system:carry-trade', d, 50.0 + i % 3) for i, d in enumerate(days(8))])   # 8 jours : en constitution
    store.upsert_observations([obs('mkt.regime_score', 'system:market-regime', d - timedelta(days=10), 50.0 + i % 3) for i, d in enumerate(days(40))])  # périmée
    store.upsert_observations([obs('log.ais_transit', 'zone:bosphore', d, 12.0 + i % 3) for i, d in enumerate(days(40))])               # effectif faible
    summary, events, series = runner.detect_all(store, TODAY)
    assert summary['mkt.cascade_index']['ok'] == 1 and summary['mkt.carry_trade_index']['building'] == 1
    assert summary['mkt.regime_score']['stale'] == 1 and summary['log.ais_transit']['low_level'] == 1
    status = {(s['metric']): s for s in series}
    assert status['mkt.carry_trade_index']['status'] == 'building' and status['mkt.carry_trade_index']['needed'] == 14
    assert status['mkt.carry_trade_index']['n'] == 7 and status['mkt.regime_score']['status'] == 'stale'
    assert events == []                                                            # rien de notable dans un bruit calme
    assert all('direction' in row for row in series) and all(row['direction'] is None for row in series)


def test_a_persistent_shift_in_a_recorded_series_becomes_an_event_with_its_reference():
    store = MemorySignalStore()
    values = [50.0 + (i % 5) * 0.5 for i in range(40)] + [75.0, 76.0, 77.0]
    store.upsert_observations([obs('mkt.cascade_index', 'system:cascade', d, v) for d, v in zip(days(len(values), TODAY + timedelta(days=1)), values)])
    summary, events, _ = runner.detect_all(store, TODAY + timedelta(days=1))
    assert len(events) == 1
    e = events[0]
    assert (e.metric, e.subject, e.direction) == ('mkt.cascade_index', 'system:cascade', 'up') and e.level in ('active', 'extreme')
    assert e.reference['n'] == 28 and e.reference['method'] == 'median_mad' and e.z > 10 and e.hits >= 2 and e.reads == 3
    assert e.quality['derived'] is True and e.quality['family'] == 'derived'          # un indice composite ne corrobore pas
    assert summary['mkt.cascade_index']['levels'] in ({'active': 1}, {'extreme': 1})
    _, _, series = runner.detect_all(store, TODAY + timedelta(days=1))
    assert [r['direction'] for r in series if r['metric'] == 'mkt.cascade_index'] == ['up']


def build_everything():
    archive = archive_with(**{
        'economic__breadth__history': [(d, dict(BREADTH, sp_div=0.1 * (i % 5))) for i, d in enumerate(days(40))],
        'economic__cascade_index__history': [(d, {'score': 30.0 + i % 4}) for i, d in enumerate(days(40))]})
    redis = FakeRedis({'investo:facteur_z': INVESTO, 'omega:network_graph': graph(*EXISTING)})
    return ctx_of(archive, redis, history=lambda *a: [])


def test_a_full_pass_records_then_detects_and_a_second_pass_changes_nothing():
    store, ctx = MemorySignalStore(), build_everything()
    first = runner.run(store, ctx)
    assert first['ok'] is True and first['error'] is None and first['errors'] == []
    assert first['observations']['inserted'] > 80 and set(first['recorders']) == {'archive', 'facteur_z', 'investo_sectors', 'omega_births', 'measures_rhythm', 'media_themes',
                                                                     'media_sectors'}
    assert first['detect']['mkt.breadth_sp_div']['ok'] == 1
    second = runner.run(store, ctx)
    assert second['observations']['inserted'] == 0 and second['observations']['updated'] == 0


def test_one_failing_recorder_never_stops_the_others_or_the_detection(monkeypatch):
    store, ctx = MemorySignalStore(), build_everything()
    monkeypatch.setattr(recorders, 'collect_facteur_z', lambda c: (_ for _ in ()).throw(RuntimeError('table absente')))
    report = runner.run(store, ctx)
    assert report['ok'] is False and 'facteur_z' in report['error'] and 'table absente' in report['error']
    assert report['recorders']['facteur_z']['error'] and report['recorders']['archive']['observations'] > 0
    assert report['detect']['mkt.breadth_sp_div']['ok'] == 1


def test_an_unreadable_archive_key_fails_the_pass_visibly_but_not_the_rest():
    class Flaky(MemoryArchiveStore):
        def rows(self, source, key, **kw):
            if key == 'economic:breadth:history':
                raise RuntimeError('lecture impossible')
            return super().rows(source, key, **kw)
    ctx = build_everything()
    archive = Flaky()
    archive.data = ctx.archive.data
    ctx.archive = archive
    report = runner.run(MemorySignalStore(), ctx)
    assert report['ok'] is False and 'economic:breadth:history' in report['errors'][0] and report['detect']['mkt.cascade_index']['ok'] == 1


def test_a_store_failure_is_reported_and_does_not_raise():
    class Broken(MemorySignalStore):
        def upsert_observations(self, observations):
            raise RuntimeError('base inaccessible')
    report = runner.run(Broken(), build_everything())
    assert report['ok'] is False and any('base inaccessible' in e for e in report['errors'])


def test_run_and_publish_posts_status_and_signals_for_three_days():
    sent = {}
    report = runner.run_and_publish(MemorySignalStore(), build_everything(), sink=lambda k, v, ttl: sent.update({k: (v, ttl)}))
    assert set(sent) == {'weak_signals:status', 'weak_signals:signals'} and all(ttl == 3 * 86400 for _, ttl in sent.values())
    assert 'events' not in sent['weak_signals:status'][0] and sent['weak_signals:signals'][0]['events'] == report['events']
    assert runner.run_and_publish(MemorySignalStore(), build_everything(), sink=lambda *a: 1 / 0)['ok'] is True        # publication KO : le compte rendu reste


# --- tâche Celery -----------------------------------------------------------------------------------------------------------

celery = pytest.importorskip('celery')


def test_task_is_routed_and_scheduled_every_hour():
    from Flask.celery_app import celery_app
    assert celery_app.conf.task_routes['geopol.weak_signals.record_and_detect'] == {'queue': 'data'}
    entry = celery_app.conf.beat_schedule['weak-signals-record']
    assert entry['task'] == 'geopol.weak_signals.record_and_detect' and entry['options']['queue'] == 'data'
    assert (entry['schedule'].minute, entry['schedule'].hour) == ({40}, set(range(24)))        # toutes les heures, à la minute 40
    import inspect
    from Flask import celery_app as module
    assert 'import Flask.tasks.weak_signals_tasks' in inspect.getsource(module)


def test_task_reports_never_raises_and_does_not_present_a_failure_as_a_success(monkeypatch):
    from Flask.tasks import weak_signals_tasks as t
    ok = {'ok': True, 'error': None, 'observations': {'inserted': 3}, 'series': [{}], 'levels': {'watch': 1}, 'seconds': 0.5}
    monkeypatch.setattr('Flask.modules.weak_signals.runner.run_and_publish', lambda: ok)
    assert t.record_and_detect.run() == {'success': True, 'error': None, 'levels': {'watch': 1}}
    monkeypatch.setattr('Flask.modules.weak_signals.runner.run_and_publish', lambda: dict(ok, ok=False, error='détection : x'))
    assert t.record_and_detect.run()['success'] is False

    def boom():
        raise RuntimeError('base inaccessible')
    monkeypatch.setattr('Flask.modules.weak_signals.runner.run_and_publish', boom)
    assert t.record_and_detect.run() == {'success': False, 'error': 'base inaccessible'}


@pytest.mark.parametrize('first', ['Flask.tasks.weak_signals_tasks', 'Flask.tasks.scheduled_tasks', 'Flask.celery_app'])
def test_task_modules_import_in_any_order(first):
    import subprocess
    import sys
    done = subprocess.run([sys.executable, '-c', f'import {first}; print("ok")'], cwd=str(ROOT), capture_output=True, text=True,
                          timeout=180, env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'))
    assert done.returncode == 0 and done.stdout.strip().endswith('ok'), done.stderr[-600:]


# --- PostgreSQL réel --------------------------------------------------------------------------------------------------------

PG_URL = os.environ.get('ARCHIVE_TEST_DATABASE_URL')
pg = pytest.mark.skipif(not PG_URL, reason='nécessite PostgreSQL (ARCHIVE_TEST_DATABASE_URL)')


@pytest.fixture
def pgstore():
    import psycopg2
    schema = 'signals_test_' + uuid.uuid4().hex[:8]
    admin = psycopg2.connect(PG_URL)
    admin.autocommit = True
    admin.cursor().execute(f'CREATE SCHEMA {schema}')

    def connect():
        conn = psycopg2.connect(PG_URL)
        conn.cursor().execute(f"SET search_path TO {schema}; SET TIME ZONE 'Europe/Paris'")
        conn.commit()
        return conn
    try:
        yield PgSignalStore(connect=connect)
    finally:
        admin.cursor().execute(f'DROP SCHEMA {schema} CASCADE')
        admin.close()


@pg
def test_pg_observations_counts_series_and_quality(pgstore):
    assert pgstore.upsert_observations([obs(value=1.0), obs(day=TODAY - timedelta(days=1), value=2.0)]) == {'inserted': 2, 'updated': 0, 'unchanged': 0}
    assert pgstore.upsert_observations([obs(value=1.0), obs(day=TODAY - timedelta(days=1), value=2.0)]) == {'inserted': 0, 'updated': 0, 'unchanged': 2}
    assert pgstore.upsert_observations([obs(value=1.5), obs(day=TODAY + timedelta(days=1), value=3.0)]) == {'inserted': 1, 'updated': 1, 'unchanged': 0}
    assert pgstore.upsert_observations([obs(value=1.5, partial=True)])['updated'] == 1
    assert pgstore.series('mkt.cascade_index', 'system:cascade') == {TODAY - timedelta(days=1): 2.0, TODAY: 1.5, TODAY + timedelta(days=1): 3.0}
    assert pgstore.observation('mkt.cascade_index', 'system:cascade', TODAY).quality == {'partial': True}
    assert pgstore.subjects('mkt.cascade_index') == ['system:cascade'] and pgstore.coverage()[0]['days'] == 3


@pg
def test_pg_repeated_key_in_a_batch_and_non_finite_quality(pgstore):
    pgstore.upsert_observations([obs(value=1.0), obs(value=9.0, bad=float('nan'), nul='x\x00y')])
    got = pgstore.observation('mkt.cascade_index', 'system:cascade', TODAY)
    assert got.value == 9.0 and got.quality == {'bad': None, 'nul': 'xy'}


@pg
def test_pg_events_rewritten_by_day_and_filtered(pgstore):
    pgstore.upsert_events([event(), event(day=TODAY - timedelta(days=2), level='active')])
    pgstore.upsert_events([event(level='extreme', z=5.4)])
    listed = pgstore.events()
    assert [(e['day'], e['level'], e['reads']) for e in listed] == [(TODAY, 'extreme', 3), (TODAY - timedelta(days=2), 'active', 3)]
    assert listed[0]['reference'] == {'method': 'median_mad', 'n': 28} and pgstore.events(since=TODAY) == listed[:1]


@pg
def test_pg_omega_births_seed_then_count_by_utc_day_in_a_paris_session(pgstore):
    ctx_seed = utc(2026, 10, 5, 22, 30)                                         # 5 octobre UTC, mais le 6 à Paris
    omega = lambda nodes, when: recorders.collect_omega_births(ctx_of(redis=FakeRedis({'omega:network_graph': graph(*nodes)}), now=when), pgstore)  # noqa: E731
    omega(EXISTING, ctx_seed)
    obs_out, _ = omega(EXISTING + (('evt_9', 'Nouveau', 'event', 'conflict'),), utc(2026, 10, 5, 23, 45))
    assert pgstore.first_birth_day() == date(2026, 10, 5) and pgstore.has_births() and len(pgstore.known_node_ids()) == 4
    assert {o.day: o.value for o in obs_out}[date(2026, 10, 5)] == 1.0
    assert [b.node_id for b in pgstore.births_by_day()[date(2026, 10, 5)]] == ['evt_9']


@pg
def test_pg_a_known_node_keeps_its_first_label_and_date(pgstore):
    first = Birth('evt_1', 'Premier libellé', 'event', 'conflict', utc(2026, 10, 5, 6), False, True)
    again = Birth('evt_1', 'Autre libellé', 'event', 'conflict', utc(2026, 10, 8, 6), False, True)
    assert pgstore.insert_births([first]) == 1 and pgstore.insert_births([again]) == 0
    born = pgstore.births_by_day()
    assert list(born) == [date(2026, 10, 5)] and born[date(2026, 10, 5)][0].label == 'Premier libellé'


@pg
def test_pg_full_pass_matches_the_memory_store(pgstore):
    memory = MemorySignalStore()
    a = runner.run(pgstore, build_everything())
    b = runner.run(memory, build_everything())
    assert a['errors'] == [] and a['observations'] == b['observations']
    assert runner.run(pgstore, build_everything())['observations']['inserted'] == 0
    for metric in ('mkt.breadth_sp_div', 'mkt.cascade_index'):
        assert pgstore.series(metric, registry_subject(metric)) == memory.series(metric, registry_subject(metric))


def registry_subject(metric):
    return {'mkt.breadth_sp_div': 'system:us-breadth', 'mkt.cascade_index': 'system:cascade'}[metric]
