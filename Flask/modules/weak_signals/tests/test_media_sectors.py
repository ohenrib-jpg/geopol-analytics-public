"""
Part des secteurs de l'Investo-Meter dans la presse (`med.sector_share`, décision de l'auteur du 29/11/2026, addendum 128) :
le panneau « Signaux faibles · par secteur » de l'Investo-Meter est fondé sur le module des signaux faibles.

Corpus posé à la main ; les parts attendues sont COMPTÉES SUR LE PAPIER, pas calculées par le code testé. Lecture en
mémoire (`MemoryMediaStore`, même réponse que PostgreSQL : mots entiers dans le titre) ; la lecture PostgreSQL réelle n'est
pas exercée ici (commande de l'addendum 128 sur le serveur).
"""

from datetime import date, datetime, timezone

from Flask.modules.weak_signals import recorders
from Flask.modules.weak_signals.media_store import MemoryMediaStore

NOW = datetime(2026, 11, 29, 14, 0, tzinfo=timezone.utc)


def D(day):
    return date(2026, 11, day)


# (id, jour, modèle, titre)
ARTICLES = [
    (1, D(26), 'roberta_multilingual', 'Oil prices jump after OPEC cut'),            # énergie
    (2, D(26), 'roberta_multilingual', 'Gaza ceasefire talks resume'),               # « gaz » n'est pas dans « Gaza »
    (3, D(26), 'roberta_multilingual', 'Nvidia chips shortage worsens'),             # semi
    (4, D(26), 'roberta_multilingual', 'Elections in Spain'),
    (5, D(27), 'roberta_multilingual', 'Le prix du gaz flambe'),                     # énergie
    (6, D(27), 'roberta_multilingual', 'Football: OM wins'),
    (7, D(27), 'deferred', 'Oil tanker seized'),                                     # modèle écarté
    (8, D(28), 'roberta_multilingual', 'Senator speaks'),
    (9, D(28), 'roberta_multilingual', 'TSMC opens a new foundry'),                  # semi
    (10, D(29), 'roberta_multilingual', 'Energy ministers meet in Vienna'),          # énergie
]


def _ctx(windows, monkeypatch):
    monkeypatch.setattr(recorders, 'SECTOR_WINDOWS', windows)
    media = MemoryMediaStore([{'id': i, 'pub_date': d, 'analysis_model': m, 'detailed_sentiment': None, 'feed_url': 'f',
                               'title': t} for i, d, m, t in ARTICLES])
    return recorders.Context(now=NOW, media=media)


def _shares(obs, subject):
    return {o.day: round(o.value, 4) for o in obs if o.metric == 'med.sector_share' and o.subject == subject}


def test_the_share_of_a_sector_is_counted_on_whole_words_of_the_title(monkeypatch):
    obs, info = recorders.collect_media_sectors(_ctx({'energy': 1, 'semi': 3}, monkeypatch))
    # jours couverts : 26 (4 articles analysés), 27 (2), 28 (2), 29 (1)
    assert _shares(obs, 'sector:energy') == {D(26): 25.0, D(27): 50.0, D(28): 0.0, D(29): 100.0}
    # fenêtre de 3 jours : le 28 (26-28 : 2 articles sur 8), le 29 (27-29 : 1 sur 5) ; avant le 28, la fenêtre sort du corpus
    assert _shares(obs, 'sector:semi') == {D(28): 25.0, D(29): 20.0}
    assert 'metals' in info['unlisted'] and info['sectors']['semi'] == {'window': 3, 'share_days': 2}


def test_an_unlisted_sector_is_not_measured(monkeypatch):
    obs, info = recorders.collect_media_sectors(_ctx({}, monkeypatch))
    assert obs == [] and set(info['unlisted']) >= {'energy', 'semi', 'tech', 'health'}


def test_a_day_without_analysed_articles_is_a_gap_not_a_zero(monkeypatch):
    ctx = _ctx({'energy': 1}, monkeypatch)
    ctx.media.articles = [a for a in ctx.media.articles if a['pub_date'] != D(27)]     # aucun article le 27
    obs, _info = recorders.collect_media_sectors(ctx)
    assert D(27) not in _shares(obs, 'sector:energy')


def test_every_sector_of_the_investo_meter_has_a_window_fixed_on_the_survey():
    # relevé du 29/11/2026 (addendum 128) : un secteur ajouté à la table sans relevé serait signalé, jamais mesuré en silence
    from Flask.modules.investo_meter.press import SECTOR_KEYWORDS
    assert set(recorders.SECTOR_WINDOWS) == set(SECTOR_KEYWORDS)
    assert recorders.SECTOR_WINDOWS['rare'] == 3 and recorders.SECTOR_WINDOWS['energy'] == 1
