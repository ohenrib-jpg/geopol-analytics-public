"""
Jour en cours des parts de presse (`med.sector_share`, `med.theme_share`, `med.tone`), addendum 130.

Constat (état publié le 30/11/2026 à 00:12 UTC, commande de l'addendum 128) : sur les quelques articles analysés du jour à
peine commencé, six secteurs valaient 0 % et leur écart (de −2,6 à −4,8) les marquait « à surveiller » ; le panneau de
l'Investo-Meter et le compte rendu cité par le dossier du Trade-Bot les auraient repris. Un jour incomplet n'est pas une
mesure basse : tant qu'il n'a pas la moitié des articles analysés d'un jour habituel (médiane des jours précédents), c'est un
trou, et la lecture porte sur le dernier jour mesuré.

Corpus posé à la main (MemoryMediaStore) ; parts attendues COMPTÉES SUR LE PAPIER. La lecture PostgreSQL réelle n'est pas
exercée ici : la commande de l'addendum 130 relit l'état publié sur le serveur.
"""

from datetime import datetime, timedelta, timezone

import pytest

from Flask.modules.weak_signals import recorders, registry, runner
from Flask.modules.weak_signals.media_store import MemoryMediaStore
from Flask.modules.weak_signals.store import MemorySignalStore

NOW = datetime(2026, 11, 30, 0, 12, tzinfo=timezone.utc)           # l'heure du relevé
TODAY = NOW.date()
PAST_DAYS = 30
PER_DAY = 100                                                      # articles analysés par jour passé
ENERGY = (14, 15, 16)                                              # articles « oil » par jour passé, en boucle : 14 à 16 %
CHINA = (20, 21, 22)                                               # articles étiquetés « china » par jour passé : 20 à 22 %


def _corpus(today_articles, today_energy=0, today_china=0):
    """30 jours passés de 100 articles, puis le jour en cours ; un article du jour porte « nuclear » pour que le jour soit
    couvert par l'étiquetage des thèmes (1 article étiqueté sur 3 : 33 %, au-dessus du seuil de 1 %)."""
    articles, themes, ident = [], [], 0
    for back in range(PAST_DAYS, 0, -1):
        day = TODAY - timedelta(days=back)
        energy, china = ENERGY[back % 3], CHINA[back % 3]
        for k in range(PER_DAY):
            ident += 1
            articles.append({'id': ident, 'pub_date': day, 'analysis_model': 'roberta_multilingual', 'feed_url': 'f',
                             'detailed_sentiment': 'positive' if k % 2 else 'negative',
                             'title': 'Oil prices move' if k < energy else 'Parliament votes'})
            if k < china:
                themes.append((ident, 'china', 0.9))
    for k in range(today_articles):
        ident += 1
        articles.append({'id': ident, 'pub_date': TODAY, 'analysis_model': 'roberta_multilingual', 'feed_url': 'f',
                         'detailed_sentiment': 'negative', 'title': 'Oil prices move' if k < today_energy else 'Parliament votes'})
        themes.append((ident, 'china' if k < today_china else 'nuclear', 0.9))
    return recorders.Context(now=NOW, media=MemoryMediaStore(articles, themes))


def _days(obs, metric, subject):
    return {o.day: round(o.value, 4) for o in obs if o.metric == metric and o.subject == subject}


@pytest.fixture(autouse=True)
def windows(monkeypatch):
    monkeypatch.setattr(recorders, 'SECTOR_WINDOWS', {'energy': 1})
    monkeypatch.setattr(recorders, 'THEME_WINDOWS', {'china': 1})


def test_a_barely_begun_day_is_not_a_zero_share_of_a_sector():
    obs, info = recorders.collect_media_sectors(_corpus(today_articles=3))
    shares = _days(obs, 'med.sector_share', 'sector:energy')
    assert TODAY not in shares                                     # l'ancien code écrivait 0,0 pour le 30
    assert max(shares) == TODAY - timedelta(days=1) and shares[TODAY - timedelta(days=1)] == 15.0   # 29/11 : ENERGY[1 % 3]
    assert info['today_incomplete'] == {'total': 3, 'usual': 100}


def test_a_barely_begun_day_is_not_a_zero_share_of_a_theme():
    obs, info = recorders.collect_media_themes(_corpus(today_articles=3))
    assert TODAY not in _days(obs, 'med.theme_share', 'theme:china')
    assert TODAY not in _days(obs, 'med.tone', 'theme:china')
    assert info['today_incomplete'] == {'total': 3, 'usual': 100}


def test_the_false_watch_of_30_november_is_not_raised():
    obs, _info = recorders.collect_media_sectors(_corpus(today_articles=3))
    store = MemorySignalStore()
    store.upsert_observations(obs)
    _summary, events, series = runner.detect_all(store, TODAY, [registry.BY_ID['med.sector_share']])
    row = next(r for r in series if r['subject'] == 'sector:energy')
    # l'ancien code lisait le 30 (0 %) : écart d'environ −10, niveau « watch » ; la lecture porte sur le 29, dans la norme
    assert row['last_day'] == '2026-11-29' and row['level'] == 'none' and row['raw'] == pytest.approx(15.0)
    assert events == []


@pytest.mark.parametrize('analysed, counted', [(49, False), (50, True)])
def test_the_day_counts_from_half_of_the_usual_volume(analysed, counted):
    obs, info = recorders.collect_media_sectors(_corpus(today_articles=analysed, today_energy=8))
    today = [o for o in obs if o.subject == 'sector:energy' and o.day == TODAY]
    if counted:
        assert info['today_incomplete'] is None
        assert [round(o.value, 4) for o in today] == [16.0] and today[0].quality['partial'] is True     # 8 sur 50
    else:
        assert info['today_incomplete'] == {'total': 49, 'usual': 100} and today == []


def test_without_a_previous_day_the_current_day_is_read_as_before():
    # rien pour juger du volume habituel : la règle ne s'applique pas, le jour en cours reste marqué « partial »
    ctx = recorders.Context(now=NOW, media=MemoryMediaStore([{'id': 1, 'pub_date': TODAY, 'analysis_model': 'roberta_multilingual',
                                                               'feed_url': 'f', 'detailed_sentiment': None,
                                                               'title': 'Oil prices move'}]))
    obs, info = recorders.collect_media_sectors(ctx)
    assert _days(obs, 'med.sector_share', 'sector:energy') == {TODAY: 100.0} and info['today_incomplete'] is None
