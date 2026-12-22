"""
O0 — vérité des sorties d'OMEGA (audit OMEGA du 22/10/2026, plan révisé validé le même jour).

Constats sur l'export réel du 22/10/2026 00:30 UTC : une baisse de 1,1 % du volume RSS (−43 articles sur 3 897) était
classée « critique » par un seuil absolu de 5 articles, et ce seul signal portait le niveau OMEGA à HIGH alors que la
direction globale disait DE-ESCALATING ; omega:latest publiait « STABLE » d'office pendant la reconstruction du graphe ;
le comptage conflict_events n'avait aucun point sur 7 jours (requête cassée sous PostgreSQL). Ces tests échouaient sur
l'ancien code. Les séries, la fausse mémoire et le faux Redis sont des doublures : ils prouvent la logique, pas les
données du serveur (commandes de contrôle dans la PR).
"""

from datetime import datetime, timedelta

import pytest

import Flask.utils.redis_cache as rcache
from Flask.lib import omega_engine
from Flask.lib.omega_memory import omega_memory

T0 = datetime(2026, 10, 15, 0, 0)


def _series(values, step_min=15, start=T0):
    return [{'t': (start + timedelta(minutes=step_min * i)).isoformat(), 'v': float(v)} for i, v in enumerate(values)]


def _noisy(base, amplitude, n=600):
    """Série déterministe qui oscille de ± amplitude autour de base (motif répété)."""
    pattern = [0, 1, -1, 2, -2, 1, 0, -1, 3, -3]
    return [base + amplitude * pattern[i % len(pattern)] for i in range(n)]


@pytest.fixture
def memory(monkeypatch):
    store = {}
    monkeypatch.setattr(omega_memory, 'get_timeseries_multi',
                        lambda keys, hours=24: {k: store.get(k, []) for k in keys})
    monkeypatch.setattr(rcache, 'redis_get', lambda key: None)            # aucun régime, aucun seuil adaptatif
    monkeypatch.setattr(omega_engine, '_get_correlation_context', lambda: {})
    return store


def _compute(current, previous, gap_min=30):
    now = T0 + timedelta(days=7)
    current = {**current, '_collected_at': now.isoformat()}
    previous = {**previous, '_collected_at': (now - timedelta(minutes=gap_min)).isoformat()}
    return omega_engine.OmegaEngine().compute(current, previous)


def _entry(result, key):
    return next(c for c in result.changes if c.key == key)


# ── Gravité des comptages : rang de la variation parmi ses propres variations ────────────────────────────────────────

def test_a_press_volume_drop_within_its_usual_variation_is_not_critical(memory):
    memory['news_count'] = _series(_noisy(3900, 30))                      # le volume bouge de ±30 à ±90 par pas
    news = _entry(_compute({'news_count': 3854}, {'news_count': 3897}), 'news_count')
    assert news.severity == 'stable'                                      # avant : critical (43 > 3 × 5)
    assert news.basis == 'rang_empirique' and news.exceedance > omega_engine.COUNT_TAIL_MODERATE


def test_a_count_without_history_is_unknown_not_judged_by_a_fallback_threshold(memory):
    news = _entry(_compute({'news_count': 3854}, {'news_count': 3897}), 'news_count')
    assert news.severity == 'unknown' and news.basis == 'absent' and news.exceedance is None   # avant : critical
    assert not news.is_significant()


def test_a_jump_far_beyond_its_usual_variation_is_critical(memory):
    memory['conflict_events'] = _series(_noisy(120, 2))
    conflicts = _entry(_compute({'conflict_events': 180}, {'conflict_events': 120}), 'conflict_events')
    assert conflicts.severity == 'critical' and conflicts.exceedance == 0     # au-delà de tout ce que 7 jours ont vu


def _steps(n=600):
    """Compteur qui avance par marches, comme les victimes sur 48 h glissantes : de petits mouvements à chaque pas
    (écart robuste d'environ 1,5, celui mesuré sur le serveur), puis un saut de 6 à 15 quand des articles entrent ou
    sortent de la fenêtre (un pas sur sept)."""
    values, v = [], 100
    jumps = [12, -9, 15, -14, 6, -11, 9, -15, 13, -6]
    small = [0, 1, -1, 2, -1, 1, 0, -2]
    for i in range(n):
        v += jumps[(i // 7) % len(jumps)] if i % 7 == 0 else small[i % len(small)]
        values.append(v)
    return values


def test_a_count_moving_by_steps_is_judged_by_its_rank_not_by_a_scale_of_immobility(memory):
    # Le rejeu des 7 jours sur le serveur (22/10/2026) : avec un z sur l'écart robuste (MAD), « critique » tombait dans
    # 40 % des balayages pour les victimes, car l'écart robuste mesurait l'immobilité entre deux marches
    memory['conflict_fatalities'] = _series(_steps())
    fatalities = _entry(_compute({'conflict_fatalities': 86}, {'conflict_fatalities': 100}), 'conflict_fatalities')
    assert fatalities.severity != 'critical'                             # un saut de 14 est courant ici
    ref = omega_engine.change_reference(omega_engine.lagged_changes(memory['conflict_fatalities'], 1800))
    severities = [omega_engine.count_change_severity(d, ref)[0]
                  for d in omega_engine.lagged_changes(memory['conflict_fatalities'], 1800)]
    assert severities.count('critical') / len(severities) <= 0.01          # avant : z > 5 sur l'écart robuste
    assert sum(s != 'stable' for s in severities) / len(severities) <= 0.2


def test_the_reference_variations_use_the_compared_time_gap_and_skip_holes():
    points = _series([0, 1, 2, 3, 4, 5])                                  # +1 par quart d'heure
    assert omega_engine.lagged_changes(points, 1800) == [2, 2, 2, 2]     # écart de 30 min : +2
    holed = points[:2] + _series([50, 51], start=T0 + timedelta(hours=5))
    assert omega_engine.lagged_changes(holed, 1800) == []                 # un trou ne fabrique pas de variation


def test_a_count_constant_for_a_week_flags_a_move_as_unprecedented_but_only_moderate(memory):
    memory['sdr_online'] = _series([4] * 600)
    sdr = _entry(_compute({'sdr_online': 9}, {'sdr_online': 4}), 'sdr_online')
    assert sdr.severity == 'moderate' and sdr.basis == 'sans_precedent'


def test_a_metric_without_value_is_published_as_unavailable(memory):
    result = _compute({'news_count': 3854, '_unavailable': {'sdr_online': 'instance/sdr.db absent'}},
                      {'news_count': 3897}).to_dict()
    assert 'conflict_events' in result['unavailable_metrics']             # avant : silence
    assert result['unavailable_reasons']['sdr_online'] == 'instance/sdr.db absent'
    assert result['gap_s'] == 1800 and result['compared_to']


# ── Direction et niveau cohérents ────────────────────────────────────────────────────────────────────────────────────

def _change(key, severity, pct, polarity):
    return omega_engine.OmegaEntry(key=key, label=key, previous=100.0, current=100.0 + pct, pct_change=pct,
                                   abs_change=pct, severity=severity, metric_type='count', polarity=polarity)


def test_neutral_counts_no_longer_vote_on_the_global_direction():
    changes = [_change('news_count', 'critical', -1.1, 'neutral'), _change('social_posts', 'high', -1.6, 'neutral')]
    assert omega_engine.OmegaEngine._global_direction(changes) == 'STABLE'     # avant : DE-ESCALATING


def test_only_changes_toward_risk_found_the_level(memory):
    changes = [_change('news_count', 'critical', -1.1, 'neutral'),        # le cas du 22/10/2026
               _change('social_posts', 'high', -1.6, 'neutral'),
               _change('conflict_events', 'critical', -30.0, 'risk')]     # une désescalade critique
    assert omega_engine.escalation_counts(changes) == (0, 0)
    assert omega_engine.compute_risk_level(*omega_engine.escalation_counts(changes), 'STABLE') == 'STABLE'
    # avant : le balayage passait critical_count = 2 → HIGH
    assert omega_engine.compute_risk_level(2, 1, 'STABLE') == 'HIGH'
    rising = [_change('conflict_events', 'critical', 50.0, 'risk')]
    assert omega_engine.escalation_counts([c.to_dict() for c in rising]) == (1, 0)


# ── Le niveau publié est le niveau final, absent s'il manque ─────────────────────────────────────────────────────────

class _Redis:
    def __init__(self, data=None):
        self.data = data or {}

    def get(self, key):
        return self.data.get(key)


@pytest.mark.parametrize('stored, expected', [('HIGH', 'HIGH'), (b'ELEVATED', 'ELEVATED'), (None, None),
                                              ('pending', None)])
def test_the_final_level_is_read_from_its_key_and_absent_when_missing(stored, expected):
    assert omega_engine.final_risk_level(_Redis({'omega:risk_level:last': stored})) == expected


def test_the_investo_meter_applies_no_omega_modulation_and_says_absent_without_a_final_level():
    from Flask.modules.investo_meter.service import InvestoMeterService
    svc = object.__new__(InvestoMeterService)
    svc._redis = _Redis({'omega:latest': '{"risk_level": null, "risk_level_status": "pending"}'})
    assert svc._get_omega_factor() == (1.0, None)                         # avant : (1.0, 'STABLE')
    svc._redis = _Redis({'omega:risk_level:last': 'HIGH', 'omega:latest': '{"risk_level": "STABLE"}'})
    assert svc._get_omega_factor() == (1.08, 'HIGH')                      # avant : (1.0, 'STABLE'), le provisoire


# ── Requêtes PostgreSQL : les littéraux ne deviennent plus des paramètres ─────────────────────────────────────────────

def _psycopg2_format(query, params):
    """Le formatage de psycopg2 suit celui de Python : %s consomme un paramètre, %% donne %."""
    return query % tuple(repr(p) for p in params)


def test_like_patterns_starting_with_s_stay_literals_under_postgresql():
    from Flask.database_pg import PgCursor
    q = PgCursor._translate("SELECT COUNT(*) FROM articles WHERE pub_date > ? "
                            "AND (title LIKE '%strike%' OR title LIKE '%soldier%')")
    assert _psycopg2_format(q, ('2026-10-20',)) == (                      # avant : TypeError, trop de %s
        "SELECT COUNT(*) FROM articles WHERE pub_date > '2026-10-20' "
        "AND (title LIKE '%strike%' OR title LIKE '%soldier%')")


def test_native_placeholders_question_marks_in_literals_and_upserts_still_translate():
    from Flask.database_pg import PgCursor
    assert PgCursor._translate("SELECT %s, '?', ?") == "SELECT %s, '?', %s"
    assert PgCursor._translate("INSERT OR IGNORE INTO t VALUES (?, 'it''s %s')") == \
        "INSERT INTO t VALUES (%s, 'it''s %%s') ON CONFLICT DO NOTHING"
    assert PgCursor._translate("SELECT 1 WHERE x LIKE '%' || ? || '%'") == "SELECT 1 WHERE x LIKE '%%' || %s || '%%'"


def test_the_omega_conflict_count_is_collected_under_postgresql(monkeypatch):
    from Flask.database_pg import PgCursor
    from Flask.lib.omega_collector import OmegaCollector

    class _Conn:
        def execute(self, query, params=()):
            _psycopg2_format(PgCursor._translate(query), params)          # échoue comme psycopg2 si mal traduit
            return self

        def fetchone(self):
            return (42,)

        def close(self):
            pass

    class _Ctx:
        class db_manager:
            @staticmethod
            def get_connection():
                return _Conn()

    collector = OmegaCollector()
    monkeypatch.setattr(collector, '_get_ctx', lambda: _Ctx())
    assert collector._collect_conflicts() == {'conflict_events': 42}      # avant : {} (échec muet)


# ── Collecteurs muets : la raison est publiée ─────────────────────────────────────────────────────────────────────────

def test_a_collector_without_its_component_publishes_why(monkeypatch, tmp_path):
    from Flask.lib.omega_collector import OmegaCollector

    class _Ctx:
        _instance_path = str(tmp_path)          # pas de sdr.db

    collector = OmegaCollector()
    monkeypatch.setattr(collector, '_get_ctx', lambda: _Ctx())
    monkeypatch.setattr(rcache, 'redis_conn', lambda: None)
    assert collector._collect_monitoring() == {} and collector._collect_sdr() == {}
    assert collector._why['sources_ok'] == 'Redis inaccessible'                              # avant : silence
    assert collector._why['sdr_online'].endswith('sdr.db absent')


def _now_iso(minutes_ago=0):
    return (datetime.utcnow() - timedelta(minutes=minutes_ago)).isoformat()


def test_air_traffic_is_read_from_the_opensky_snapshot_and_refused_when_stale(monkeypatch):
    # Sur le serveur (22/10/2026) : « CacheManager.get() missing 1 required positional argument », aucun point en 7 jours
    from Flask.lib.omega_collector import OmegaCollector
    snap = {'features': [{}, {}, {}], 'timestamp': _now_iso(5)}
    monkeypatch.setattr(rcache, 'redis_get', lambda key: snap if key == 'opensky:europe' else None)
    collector = OmegaCollector()
    assert collector._collect_air_traffic() == {'air_total': 3}
    snap['timestamp'] = _now_iso(120)                                     # cache de résilience, pas une mesure
    assert collector._collect_air_traffic() == {} and 'périmé' in collector._why['air_total']


def test_sdr_receivers_are_counted_in_websdr_servers_while_their_statuses_are_fresh(monkeypatch, tmp_path):
    # Sur le serveur : « no such table: receivers »
    import sqlite3
    from Flask.lib.omega_collector import OmegaCollector
    db = sqlite3.connect(tmp_path / 'sdr.db')
    db.execute("CREATE TABLE websdr_servers (id INTEGER PRIMARY KEY, status TEXT, last_seen TIMESTAMP)")
    db.executemany("INSERT INTO websdr_servers (status, last_seen) VALUES (?, ?)",
                   [('online', _now_iso(30)), ('online', _now_iso(40)), ('offline', _now_iso(30))])
    db.commit()

    class _Ctx:
        _instance_path = str(tmp_path)

    collector = OmegaCollector()
    monkeypatch.setattr(collector, '_get_ctx', lambda: _Ctx())
    assert collector._collect_sdr() == {'sdr_online': 2}
    db.execute("UPDATE websdr_servers SET last_seen = ?", (_now_iso(60 * 30),))
    db.commit()
    assert collector._collect_sdr() == {} and 'non rafraîchis' in collector._why['sdr_online']


def test_weak_signals_are_the_active_events_of_the_weak_signals_module(monkeypatch):
    # Sur le serveur : « relation "weak_indicators" does not exist »
    from Flask.lib.omega_collector import OmegaCollector
    from Flask.modules.weak_signals import store
    monkeypatch.setattr(store.PgSignalStore, 'events', lambda self, since=None: [
        {'level': 'active'}, {'level': 'extreme'}, {'level': 'watch'}])
    assert OmegaCollector()._collect_weak_signals() == {'weak_signals': 2}


def test_sanctions_are_the_new_tightening_measures_of_the_last_seven_days(monkeypatch):
    # Sur le serveur (22/10/2026) : « relation "sanctions" does not exist » ; les mesures d'État sont dans relation_events
    from datetime import date
    from Flask.lib.omega_collector import OmegaCollector
    from Flask.modules.relations import store as rstore
    from Flask.modules.relations.model import RelationEvent
    mem = rstore.MemoryStore()
    today = date.today()
    mem.insert_many([
        RelationEvent('ofac_actions', 'a1', 'sanction', 'designation', 'US', today, 't', target='RU', stance='tighten'),
        RelationEvent('ofac_actions', 'a1', 'sanction', 'designation', 'US', today, 't', target='IR', stance='tighten'),
        RelationEvent('uk_sanctions', 'b1', 'sanction', 'designation', 'GB', today - timedelta(days=3), 't',
                      stance='tighten'),
        RelationEvent('uk_sanctions', 'b2', 'sanction', 'delisting', 'GB', today, 't', stance='ease'),
        RelationEvent('eu_map', 'c1', 'sanction', 'regime', 'EU', today - timedelta(days=20), 't', stance='tighten'),
        RelationEvent('fr', 'd1', 'trade', 'tariff', 'US', today, 't', stance='tighten'),
    ])
    monkeypatch.setattr(rstore, 'PgStore', lambda: mem)
    collector = OmegaCollector()
    # un acte qui vise deux pays compte une fois ; levée, acte de plus de 7 jours et autre couche exclus
    assert collector._collect_sanctions() == {'sanctions_entries': 2}
    for row in mem.rows:
        row['observed_at'] = _now_iso(60 * 48)                           # collecte en panne depuis 48 h
    assert collector._collect_sanctions() == {} and 'non collectées' in collector._why['sanctions_entries']


def test_healthy_sources_are_the_fresh_keys_of_the_common_catalogue(monkeypatch):
    # Sur le serveur : « api_monitor absent » ; get_healthy_count n'existe nulle part
    from Flask.lib import data_catalog
    from Flask.lib.omega_collector import OmegaCollector
    import Flask.utils.redis_cache as rc_mod

    def fake_read_many(rc, keys, now=None):
        out = {}
        for i, key in enumerate(keys):
            if i % 3 == 0:
                out[key] = data_catalog.CacheEnvelope(key, value={'x': 1}, present=True, age_s=10, stale=False)
            elif i % 3 == 1:
                out[key] = data_catalog.CacheEnvelope(key, value={'x': 1}, present=True, age_s=10 ** 6, stale=True)
            else:
                out[key] = data_catalog.absent(key)
        return out

    monkeypatch.setattr(rc_mod, 'redis_conn', lambda: object())
    monkeypatch.setattr(data_catalog, 'read_many', fake_read_many)
    collector = OmegaCollector()
    out = collector._collect_monitoring()
    health = collector._sources_health
    declared = len([k for k in data_catalog.SOURCES if '{' not in k])
    assert health['declared'] == declared
    assert out == {'sources_ok': health['measured']} and health['measured'] == (declared + 2) // 3
    assert len(health['carried']) + len(health['absent']) == declared - health['measured']
