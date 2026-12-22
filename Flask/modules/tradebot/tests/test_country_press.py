"""
Presse des pays d'exposition (lot 1 de la décision de l'auteur du 27/10/2026).

Les volumes sont ceux relevés sur le serveur le 27/10/2026 pour le Brésil : 32 à 39 articles par jour d'ordinaire, 72 le
dimanche 25 (second tour), 269 le lundi 26 (Petrobras ouvre à −17 %) ; les articles lus chaque jour sont les totaux du
rattrapage du 28/10. Les titres d'élection sont de vrais titres de la
base du serveur. Redis, la table des articles et le reste du scan sont des doublures : elles prouvent la logique, pas les
volumes du serveur. Sur le serveur : `python -m Flask.lib.country_press --show BR FR US`.
"""

import json
import types
from datetime import datetime, timedelta, timezone

import pytest

from Flask.lib import country_press as cp
from Flask.modules.tradebot import inertia as I
from Flask.modules.tradebot import inertia_runner as R
from Flask.modules.tradebot import signal_aggregator as sa
from Flask.modules.tradebot.tests.test_signal_hygiene import FakeRedis
from Flask.tasks import event_detector_tasks as det

MONDAY = datetime(2026, 10, 26, 20, 0, tzinfo=timezone.utc)
ORDINARY = [32, 35, 39, 33, 36, 34, 38, 32, 37, 35, 39, 33, 34, 36, 35, 38, 32, 37, 36, 34, 33, 39, 35, 36, 34, 37, 33, 35]
# Articles lus chaque jour : les 28 totaux du rattrapage du serveur (28/10/2026), du plus récent au plus ancien
READ = [8143, 10275, 4692, 7281, 9150, 19002, 5437, 7272, 3266, 5078, 5426, 13585, 9634, 9282, 8233, 9915, 11816, 3336,
        7377, 10314, 14612, 11257, 7744, 7268, 5317, 8395, 10144, 8881]

class Redis(FakeRedis):
    def hset(self, k, f=None, v=None, mapping=None):
        for field, value in (mapping or {f: v}).items():
            self.h.setdefault(k, {})[field] = value

    def set(self, k, v, ex=None):
        self.kv[k] = v

    def pipeline(self):
        rc, ops = self, []

        class Pipe:
            def __getattr__(self, name):
                return lambda *a, **k: ops.append((name, a, k))

            def execute(self):
                return [getattr(rc, name)(*a, **k) for name, a, k in ops]
        return Pipe()


def _seed(rc, now, last_24h, read_24h, days=ORDINARY, country='BR'):
    """Jours précédents comptés (part médiane propre), puis les 24 dernières heures réparties heure par heure."""
    for k, (n, read) in enumerate(zip(days, READ), start=1):
        rc.h[cp.DAY_KEY.format((now.date() - timedelta(days=k)).strftime('%Y%m%d'))] = {cp.COUNTED: read, country: n}
    for k in range(cp.WINDOW_H):
        n = last_24h // cp.WINDOW_H + (1 if k < last_24h % cp.WINDOW_H else 0)
        rc.h[cp.HOUR_KEY.format((now - timedelta(hours=k)).strftime('%Y%m%d%H'))] = {
            cp.COUNTED: read_24h // cp.WINDOW_H, country: n}


# ── Rattachement par le contenu, jamais par le média ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize('title, expected', [
    ('Bolsonaro and Lula face off in knife-edge Brazil election', ['BR']),
    ('Présidentielle au Brésil : En Amazonie, « la politique de Lula sur la déforestation a porté ses fruits »', ['BR']),
    ('Russia and China first to congratulate Lula on Brazil win', ['RU', 'CN', 'BR']),
    ('Grève à Marseille : les dockers bloquent le port', ['FR']),                   # une ville désigne son pays
    ('Tankers wait at the Strait of Hormuz', []),                                  # un détroit ne désigne aucun pays
])
def test_an_article_belongs_to_the_countries_its_title_names(title, expected):
    assert cp.countries_in(title) == expected


def test_the_outlet_never_decides_the_country():
    """Le cas posé par l'auteur : un groupe de presse a des éditions pour plusieurs pays. Un article du New York Times
    sur la France est un article sur la France ; le même média sur le Brésil, un article sur le Brésil."""
    nyt = [{'title': 'French government survives no-confidence vote', 'summary': '',
            'source_name': 'https://rss.nytimes.com/services/xml/rss/nyt/World.xml', 'created_at': MONDAY},
           {'title': 'Lula wins a fourth term', 'summary': 'Voters in Brazil returned the former president to office.',
            'source_name': 'https://rss.nytimes.com/services/xml/rss/nyt/Americas.xml', 'created_at': MONDAY}]
    counts = cp.tally(nyt)[('d', '20261026')]
    assert counts == {cp.COUNTED: 2, 'FR': 1, 'BR': 1}                              # aucun article pour les États-Unis


# ── Lecture : la flambée brésilienne du lundi 26/10 ──────────────────────────────────────────────────────────────────

def test_the_brazilian_monday_and_the_election_sunday_are_surges():
    rc = Redis()
    _seed(rc, MONDAY, 269, 10275)
    br = cp.reading(rc, ['BR'], MONDAY)['countries']['BR']
    assert br['baseline_daily'] == 35 and br['days_counted'] == 28 and br['window_complete']
    assert br['articles_24h'] == 269 and br['ratio'] == pytest.approx(6.4, abs=0.05) and br['surge'] is True
    sunday = MONDAY - timedelta(days=1)
    rc = Redis()
    _seed(rc, sunday, 72, 4692)                          # 72 articles un dimanche creux : 3,7 fois sa part ordinaire
    assert cp.reading(rc, ['BR'], sunday)['countries']['BR']['surge'] is True


def test_a_general_influx_is_not_a_surge():
    """Le volume total varie de 1 à 6 d'un jour à l'autre (3 266 à 19 002 articles). Un afflux qui triple tout triple
    aussi l'Allemagne, sans que sa part bouge : ce n'est pas une flambée. Avant : comptée comme telle (3 fois 30)."""
    rc = Redis()
    _seed(rc, MONDAY, 90, 3 * 8314, days=[30] * 28, country='DE')
    de = cp.reading(rc, ['DE'], MONDAY)['countries']['DE']
    assert de['articles_24h'] == 90 and de['ratio'] == pytest.approx(1.0, abs=0.1)
    assert de['surge'] is False                                                    # avant : True


def test_a_small_country_needs_enough_articles_and_a_country_without_baseline_is_unknown():
    rc = Redis()
    _seed(rc, MONDAY, 12, 8314, days=[2] * 28, country='MD')                      # 6 fois sa part, 12 articles
    assert cp.reading(rc, ['MD'], MONDAY)['countries']['MD']['surge'] is False
    rc = Redis()
    _seed(rc, MONDAY, 269, 10275, days=ORDINARY[:10])                             # 10 jours comptés sur 14 requis
    br = cp.reading(rc, ['BR'], MONDAY)['countries']['BR']
    assert br['baseline_share'] is None and br['surge'] is None                   # inconnu, pas « non »


def test_an_uncounted_window_is_absent_and_says_why():
    rc = Redis()
    for k, (n, read) in enumerate(zip(ORDINARY, READ), start=1):
        rc.h[cp.DAY_KEY.format((MONDAY.date() - timedelta(days=k)).strftime('%Y%m%d'))] = {cp.COUNTED: read, 'BR': n}
    read = cp.reading(rc, ['BR'], MONDAY)
    assert read['status'] == 'absent' and 'aucune heure' in read['reason'] and read['countries'] == {}
    assert cp.surges_for(read, ['BR']) == []
    assert cp.reading(None, ['BR'], MONDAY)['reason'] == 'redis indisponible'


def test_a_short_window_decides_nothing():
    rc = Redis()
    _seed(rc, MONDAY, 269, 10275)
    for k in range(12, cp.WINDOW_H):                                               # détecteur arrêté douze heures
        del rc.h[cp.HOUR_KEY.format((MONDAY - timedelta(hours=k)).strftime('%Y%m%d%H'))]
    br = cp.reading(rc, ['BR'], MONDAY)['countries']['BR']
    assert br['hours_counted'] == 12 and not br['window_complete'] and br['surge'] is True
    del rc.h[cp.HOUR_KEY.format((MONDAY - timedelta(hours=11)).strftime('%Y%m%d%H'))]
    br = cp.reading(rc, ['BR'], MONDAY)['countries']['BR']
    assert br['hours_counted'] == 11 and br['surge'] is None                       # trop court : inconnu


# ── Comptage par le détecteur : une fois par article ─────────────────────────────────────────────────────────────────

def test_the_detector_counts_each_article_once_even_when_it_rereads_them(monkeypatch):
    """Un cycle dont la validation échoue relit ses articles au cycle suivant : la presse des pays ne les recompte pas."""
    rc = Redis()
    from Flask.utils import redis_cache
    monkeypatch.setattr(redis_cache, 'redis_conn', lambda: rc)
    arts = [{'id': 10 + i, 'title': 'Brazil votes today: Lula, Bolsonaro deliver final push', 'summary': '',
             'created_at': MONDAY} for i in range(3)]
    det._count_country_press(arts)
    det._count_country_press(arts + [{'id': 13, 'title': 'Brazil election result', 'summary': '',
                                      'created_at': MONDAY}])
    assert rc.h[cp.HOUR_KEY.format('2026102620')] == {cp.COUNTED: 4, 'BR': 4}
    assert rc.h[cp.DAY_KEY.format('20261026')] == {cp.COUNTED: 4, 'BR': 4}


def test_the_backfill_never_rewrites_a_counted_day_and_keeps_an_empty_day_unknown():
    rc = Redis()
    counted = cp.DAY_KEY.format('20261025')
    rc.h[counted] = {cp.COUNTED: 300, 'BR': 72}
    fetched = []

    def fetch(day):
        fetched.append(day.isoformat())
        if day.isoformat() == '2026-10-23':
            return []
        at = datetime(day.year, day.month, day.day, 12, tzinfo=timezone.utc)
        return [{'title': 'Brazil heads to the polls', 'summary': '', 'created_at': at}] * 3
    out = cp.backfill(rc, 3, now=MONDAY, fetch=fetch)
    assert out['success'] and out['skipped'] == ['2026-10-25'] and '2026-10-25' not in fetched
    assert rc.h[counted] == {cp.COUNTED: 300, 'BR': 72}
    assert rc.h[cp.DAY_KEY.format('20261024')] == {cp.COUNTED: 3, 'BR': 3}
    assert cp.DAY_KEY.format('20261023') not in rc.h                               # aucun article : non compté
    assert not cp.backfill(Redis(), 1, now=MONDAY, fetch=lambda d: None)['success']


# ── Les deux moteurs : un cran d'accélération, aucun sens ────────────────────────────────────────────────────────────

def test_the_v2_inertia_gets_one_step_and_no_direction():
    surges = [{'country': 'BR', 'articles': 269, 'baseline': 35, 'ratio': 7.69}]
    cause = I.country_press_cause(surges)
    assert cause['cause'] == 'presse_pays' and cause['steps'] == 1 and 'BR 269 articles' in cause['detail']
    assert I.country_press_cause([]) is None and I.country_press_cause(None) is None
    rc = Redis()
    rc.kv[R.KEY_BASE] = json.dumps({'assets': {'PBR': {'layer_base': 'medium', 'layer_declared': 'medium'}}})
    out = R.scan_rhythm(rc, {'PBR': {'news_total': None, 'news_mean': None, 'omega': None, 'country_press': surges}},
                        MONDAY)
    assert out['assets']['PBR']['layer'] == 'fast' and out['assets']['PBR']['causes'][0][0] == 'presse_pays'


@pytest.fixture
def scan_env(monkeypatch):
    assets = {'PBR': {'label': 'Petrobras', 'class': 'stock', 'layer': 'medium', 'tickers': ['PBR'],
                      'country_expo': ['BR']},
              'SAP': {'label': 'SAP', 'class': 'stock', 'layer': 'medium', 'tickers': ['SAP'], 'country_expo': ['DE']}}
    monkeypatch.setattr(sa, 'get_tracked_assets', lambda: assets)
    monkeypatch.setattr(sa.SignalAggregator, '_batch_rss_sentiment', lambda self, t, rc=None: {})
    monkeypatch.setattr(sa.SignalAggregator, '_weighted_tension', lambda self, comps: (40.0, 0.5))
    from Flask.modules.tradebot import cache_contract
    monkeypatch.setattr(cache_contract, 'batch_read_contracted',
                        lambda rc, keys: {n: types.SimpleNamespace(value=None, present=False) for n in keys})
    contexts = {}

    def scan_rhythm(rc, ctx, now=None):
        contexts.update(ctx)
        return {}
    monkeypatch.setattr(R, 'scan_rhythm', scan_rhythm)
    return contexts


def test_both_engines_read_the_same_surge_from_one_scan(scan_env, monkeypatch):
    rc = Redis()
    now = datetime.now(timezone.utc)
    _seed(rc, now, 269, 10275)
    for k in range(1, 29):                                                         # l'Allemagne : ordinaire
        rc.h[cp.DAY_KEY.format((now.date() - timedelta(days=k)).strftime('%Y%m%d'))]['DE'] = 30
    out = sa.SignalAggregator().scan(rc, persist=True)
    pbr, sap = out['assets']['PBR'], out['assets']['SAP']
    # v1 : la couche déclarée accélère d'un cran (seuils et horizon de la couche rapide) ; aucun sens n'est donné
    assert pbr['layer'] == 'fast' and pbr['layer_declared'] == 'medium'           # avant : 'medium'
    assert pbr['country_press'][0]['country'] == 'BR' and pbr['thresholds']['critical'] == 65
    assert sap['layer'] == 'medium' and sap['country_press'] is None
    # v2 : la même flambée entre dans les causes d'inertie, et la lecture est archivée avec le scan
    assert scan_env['PBR']['country_press'] == pbr['country_press'] and scan_env['SAP']['country_press'] is None
    obs = out['v2_observation']
    assert obs['readings']['country_press']['countries']['BR']['surge'] is True
    assert obs['assets']['PBR']['country_press'] == pbr['country_press']


def test_without_a_reading_neither_engine_accelerates(scan_env):
    out = sa.SignalAggregator().scan(Redis(), persist=True)
    assert out['assets']['PBR']['layer'] == 'medium' and out['assets']['PBR']['country_press'] is None
    assert out['v2_observation']['readings']['country_press']['status'] == 'absent'
