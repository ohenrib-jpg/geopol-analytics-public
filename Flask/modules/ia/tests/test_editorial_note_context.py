"""
Notes de la Rédaction automatiques (`Flask/tasks/editorial_tasks.py`, `Flask/lib/editorial_context.py`).

Constat du 15/12/2026 : les notes parlaient toutes de pétrole. L'ancien collecteur lisait, pour cinq de ses huit
sources, un champ que l'écrivain ne publie pas (Fear & Greed `score`/`label`, Facteur Z `score`, brief du DS-Agent
`text`/`brief`, morts `total`) ou une clé sans écrivain ; seul le crack spread arrivait au modèle.

Les charges utiles ci-dessous ont la forme que publient leurs écrivains (champs relevés dans le code des tâches) :
elles prouvent la logique, pas les valeurs du serveur. Pour voir ce que la note lit réellement en production :

    cd /var/www/geopol && python3 -c "from Flask.utils.redis_cache import redis_conn; \
from Flask.lib import editorial_context as e; d = e.read(redis_conn()); \
[print(k, v['salient'], *v['facts'], sep='\\n  ') for k, v in d.items()]"

    redis-cli lrange editorial:focus:history 0 9
"""

import json
import os

import pytest

from Flask.lib import data_catalog as catalog
from Flask.lib import editorial_context as ec

NOW = 1_900_000_000.0
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..'))


def _iso(age_s):
    from datetime import datetime, timezone
    return datetime.fromtimestamp(NOW - age_s, tz=timezone.utc).isoformat()


class PipeRedis:
    """GET, TTL, pipeline (MGET, TTL, HMGET) et listes : le strict nécessaire au catalogue et à la note.
    Dans un pipeline, chaque commande empile une opération rendue par `execute`."""

    def __init__(self, data=None):
        self.data = {k: (v if isinstance(v, str) else json.dumps(v)) for k, v in (data or {}).items()}
        self.lists, self.ops, self._in_pipe = {}, [], False

    def ping(self):
        return True

    def get(self, k):
        return self.data.get(k)

    def _ttl(self, k):
        return -1 if k in self.data else -2

    def ttl(self, k):
        if self._in_pipe:
            self.ops.append(lambda: self._ttl(k))
            return None
        return self._ttl(k)

    def hget(self, h, k):
        return None

    def pipeline(self, transaction=False):
        self.ops, self._in_pipe = [], True
        return self

    def mget(self, keys):
        self.ops.append(lambda: [self.data.get(k) for k in keys])

    def hmget(self, h, keys):
        self.ops.append(lambda: [None for _ in keys])

    def execute(self):
        self._in_pipe = False
        return [op() for op in self.ops]

    def lrange(self, k, a, b):
        return self.lists.get(k, [])[a:b + 1]

    def lpush(self, k, v):
        self.lists.setdefault(k, []).insert(0, v)

    def ltrim(self, k, a, b):
        self.lists[k] = self.lists.get(k, [])[a:b + 1]


# Formes publiées par les écrivains
FEAR_GREED = {'value': 18.0, 'classification': 'Extreme Fear', 'components': {}, 'fetched_at': _iso(600)}
SOCIAL_FZ = {'factor_z': 1.7, 'interpretation': 'Social networks far more alarmed than the press',
             'tension_level': 'high', 'confidence': 'medium', 'events_count': 40, 'computed_at': _iso(600)}
DS_REPORT = {'report': '...', 'brief_fr': 'Brief en français', 'brief_en': 'Semiconductor export curbs are biting.',
             'source': 'ds_agent', 'timestamp': _iso(600)}
REFINING = {'crack_wti': 24.3, 'level_wti': 'elevated', 'components': {'wti_price': {'value': 71.2, 'unit': '$/bbl'}},
            'date': '2026-12-14', 'computed_at': _iso(600)}
GDACS_RED = {'success': True, 'total_events': 12, 'stats': {},
             'red_alerts': [{'event_type_label': 'Tropical cyclone', 'country': 'Philippines',
                             'title': 'Red alert for tropical cyclone X', 'alert_level': 'Red'}],
             'orange_alerts': [], 'fetched_at': _iso(600)}
CONFLICTS = {'computed_at': _iso(3600), 'reference_month': '2026-11',
             'countries': {'CD': {'score': 71.0, 'lethal': 71.0, 'fatalities_12m': 9000, 'unrest': None,
                                  'unrest_z': None},
                           'FR': {'score': 30.0, 'lethal': 5.0, 'fatalities_12m': 3, 'unrest': 30.0, 'unrest_z': 2.6},
                           'BR': {'score': None, 'lethal': None, 'fatalities_12m': None, 'unrest': None,
                                  'unrest_z': None}}}


def _gather_with(monkeypatch, store, titles=()):
    from Flask.tasks import editorial_tasks
    rc = PipeRedis(store)
    monkeypatch.setattr('Flask.utils.redis_cache.redis_conn', lambda: rc)
    monkeypatch.setattr(editorial_tasks, '_get_pg_conn', lambda: (_ for _ in ()).throw(RuntimeError('pas de base')))
    if hasattr(editorial_tasks, '_recent_note_titles'):
        monkeypatch.setattr(editorial_tasks, '_recent_note_titles', lambda limit=3: list(titles))
    return editorial_tasks, rc


def _prompt(editorial_tasks, ctx):
    built = editorial_tasks._build_editorial_prompt(ctx)
    return built[0] if isinstance(built, tuple) else built


# ── Le défaut constaté : les sources publiées n'arrivaient pas au modèle ─────────────────────────────────────────────

def test_the_published_fields_of_each_writer_reach_the_prompt(monkeypatch):
    """Échoue sur l'ancien collecteur : Fear & Greed, Facteur Z et le brief du DS-Agent y étaient lus sous des noms
    de champs que leurs écrivains ne publient pas ; seul le crack spread passait."""
    tasks, _ = _gather_with(monkeypatch, {
        'economic:market_fear_greed:latest': FEAR_GREED,
        'social:facteur_z:latest': SOCIAL_FZ,
        'omega:ds_agent_report': DS_REPORT,
        'oil:refining:overview': REFINING,
    })
    prompt = _prompt(tasks, tasks._gather_editorial_context())
    assert 'Extreme Fear' in prompt
    assert 'Social networks far more alarmed than the press' in prompt
    assert 'Semiconductor export curbs are biting.' in prompt


def test_the_note_draws_on_domains_beyond_oil(monkeypatch):
    """Échoue sur l'ancien collecteur : catastrophes, conflits, relations n'y étaient pas lus du tout."""
    tasks, _ = _gather_with(monkeypatch, {
        'oil:refining:overview': REFINING,
        'sec:gdacs:overview': GDACS_RED,
        'investo:conflict_index': CONFLICTS,
    })
    prompt = _prompt(tasks, tasks._gather_editorial_context())
    assert 'Tropical cyclone' in prompt and 'Philippines' in prompt
    assert 'DR Congo' in prompt


# ── Rotation du sujet principal ─────────────────────────────────────────────────────────────────────────────────────

def _all_domains():
    return {d: {'facts': [f'fact about {d}'], 'salient': False} for d in ec.DOMAINS}


def test_the_main_subject_is_never_one_of_the_last_three():
    domains = _all_domains()
    assert ec.choose_focus(domains, ['energy', 'markets', 'omega']) not in ('energy', 'markets', 'omega')


def test_ten_successive_notes_cover_ten_different_subjects():
    domains, recent, chosen = _all_domains(), [], []
    for _ in range(len(ec.DOMAINS)):
        focus = ec.choose_focus(domains, recent)
        chosen.append(focus)
        recent.insert(0, focus)
    assert sorted(chosen) == sorted(ec.DOMAINS)


def test_an_alert_goes_first_unless_it_was_just_treated():
    domains = _all_domains()
    domains['disasters']['salient'] = True
    assert ec.choose_focus(domains, ['energy']) == 'disasters'
    assert ec.choose_focus(domains, ['energy', 'disasters']) != 'disasters'


def test_with_a_single_domain_it_is_chosen_even_if_recent():
    assert ec.choose_focus({'energy': {'facts': ['x'], 'salient': False}}, ['energy', 'energy']) == 'energy'


def test_the_recent_subjects_are_not_brought_back_as_secondary_context():
    domains = _all_domains()
    recent = ['energy', 'markets', 'omega']
    others = ec.secondary(domains, 'disasters', recent)
    assert len(others) == ec.MAX_SECONDARY and not set(others) & set(recent)
    prompt = ec.build_prompt(domains, 'disasters', [], recent)
    assert 'fact about energy' not in prompt and 'fact about disasters' in prompt


def test_a_published_note_records_its_subject_for_the_next_one(monkeypatch):
    from Flask.tasks import editorial_tasks
    rc = PipeRedis({})
    editorial_tasks._record_focus(rc, 'disasters')
    editorial_tasks._record_focus(rc, 'markets')
    assert rc.lrange(editorial_tasks.FOCUS_HISTORY_KEY, 0, 9) == ['markets', 'disasters']


def test_the_recent_titles_are_given_so_the_angle_is_not_repeated(monkeypatch):
    tasks, _ = _gather_with(monkeypatch, {'oil:refining:overview': REFINING},
                            titles=['Refiners are printing money while consumers pay'])
    prompt = _prompt(tasks, tasks._gather_editorial_context())
    assert 'Refiners are printing money while consumers pay' in prompt


# ── Vérité des données ──────────────────────────────────────────────────────────────────────────────────────────────

def test_without_any_value_there_is_no_note(monkeypatch):
    tasks, _ = _gather_with(monkeypatch, {})
    assert tasks._gather_editorial_context() is None


def test_an_absent_value_produces_no_line():
    envs = catalog.read_many(PipeRedis({'investo:conflict_index': CONFLICTS,
                                        'economic:market_fear_greed:latest': {'value': None, 'classification': None}}),
                             ec.KEYS, NOW)
    domains = ec.collect(envs)
    assert 'markets' not in domains                                  # valeur None publiée : pas de fait
    text = '\n'.join(domains['conflicts']['facts'])
    assert 'Brazil' not in text and 'None' not in text                # score absent : pays absent


def test_a_carried_value_says_its_age():
    old = dict(REFINING, computed_at=_iso(10 * 3600))                 # fraîcheur attendue : 4 h
    envs = catalog.read_many(PipeRedis({'oil:refining:overview': old}), ec.KEYS, NOW)
    facts = ec.collect(envs)['energy']['facts']
    assert all('[carried value, 10 h old]' in f for f in facts)


def test_a_conflict_reading_states_its_scope_and_a_protest_wave_its_baseline():
    envs = catalog.read_many(PipeRedis({'investo:conflict_index': CONFLICTS}), ec.KEYS, NOW)
    got = ec.collect(envs)['conflicts']
    text = '\n'.join(got['facts'])
    assert 'not the whole world' in text
    assert 'France: protest and riot wave' in text and 'own' in text
    assert got['salient'] is True                                     # z >= UNREST_SIGNIFICANT_Z (Investo-Meter)


def test_a_bilateral_shift_is_given_as_possible_not_as_a_fact():
    rel = {'computed_at': _iso(600), 'countries': {}, 'hot_pairs': [
        {'pair': ['US', 'CN'], 'stance': 'tighten', 'severity': 3, 'date': '2026-12-14', 'title': 'US–CN : rupture'}]}
    envs = catalog.read_many(PipeRedis({'relations:summary:latest': rel}), ec.KEYS, NOW)
    fact = ec.collect(envs)['diplomacy']['facts'][0]
    assert 'Possible bilateral shift' in fact and 'to be confirmed' in fact and 'not a signed act' in fact


def test_every_key_read_by_the_note_is_declared_in_the_catalog_or_says_why_not():
    assert sorted(k for k in ec.KEYS.values() if catalog.source_key(k) is None and k not in ec.UNDECLARED) == []
    for key, writer in ec.UNDECLARED.items():
        assert catalog.source_key(key) is None                                     # sinon l'exception est inutile
        text = open(os.path.join(ROOT, writer), encoding='utf-8').read()
        assert f"redis_set('{key}', payload, 14400)" in text                       # TTL 4 h : jamais ancienne


def test_no_key_declared_for_the_note_changes_how_omega_judges_its_nodes():
    """Une clé déclarée au catalogue rend « reporté » le nœud OMEGA qui en dépend (entrée du Trade-Bot) : aucune clé
    déclarée pour la note seule n'est la source d'un nœud OMEGA."""
    from Flask.lib import omega_graph
    note_only = {k for k, src in catalog.SOURCES.items() if src.readers == (catalog.EDITORIAL,)}
    assert note_only and not note_only & {key for _, key in omega_graph._NODE_SOURCES}


# ── Une lecture qui échoue le dit (constat du 15/12/2026 : commande de contrôle muette sous le python3 système) ─────

def test_an_unreachable_redis_is_an_explicit_failure_not_an_empty_result():
    with pytest.raises(RuntimeError, match='Redis injoignable'):
        ec.read(None)

    class Down(PipeRedis):
        def ping(self):
            raise ConnectionError('Connection refused')

    with pytest.raises(RuntimeError, match='Connection refused'):
        ec.read(Down({'oil:refining:overview': REFINING}))


def test_a_domain_that_breaks_is_logged_and_the_others_remain(monkeypatch, caplog):
    def broken(envs):
        raise KeyError('champ inattendu')

    monkeypatch.setitem(ec.BUILDERS, 'disasters', broken)
    envs = catalog.read_many(PipeRedis({'oil:refining:overview': REFINING, 'sec:gdacs:overview': GDACS_RED}),
                             ec.KEYS, NOW)
    with caplog.at_level('WARNING', logger='Flask.lib.editorial_context'):
        domains = ec.collect(envs)
    assert 'energy' in domains and 'disasters' not in domains
    assert any('disasters' in r.getMessage() and 'champ inattendu' in r.getMessage() for r in caplog.records)
