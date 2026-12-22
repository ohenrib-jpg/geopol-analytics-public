"""
Faux signaux du détecteur d'événements : « crash », « effondrement », « élection » seuls ; code postal français
(décisions de l'auteur du 29/11/2026, addendum 124).

Constat (mesure du serveur du 29/11/2026, 14 jours, 78 049 articles hors russe) :
- choc de marché : 290 articles typés, dont 281 par le seul « crash » ou « effondrement » ; sur un échantillon de 60, 4
  parlaient d'un marché. Sur 30 jours, 15 des 18 événements « choc de marché » de l'Oracle étaient des faits divers
  (accidents de la route, d'avion, immeubles effondrés à Marseille), 10 rendus « systémiques » par « effondrement » ;
  ils se reliaient au Fear & Greed dans le graphe d'OMEGA ;
- élection : 1 705 articles typés, dont 785 par le seul mot « élection(s) » ; sur 60, 4 concours de beauté, 4 élections
  professionnelles ou administratives, 3 élections internes d'organisations internationales ;
- « Résultats des élections municipales 2026 : Port-Louis (56290) » était situé à Maurice.

Titres réels de la mesure. Tests de la logique : ils ne lisent pas les articles du serveur (commande de l'addendum 124).
La langue mesurée est passée au détecteur, ou remplacée par une doublure pour le code postal (`emitter.language`) : la
CI n'installe pas langdetect (essayé le 29/11/2026 avec langdetect 1.0.9, la version du serveur : mêmes lectures).
"""

import pytest

from Flask.lib import emitter
from Flask.lib import omega_zones as z
from Flask.lib.omega_zones import _norm
from Flask.tasks import event_detector_tasks as ed


@pytest.mark.parametrize('title', [
    'Two people killed after police chase ends in crash',
    'Chapecoense crash survivor wins promotion in final game',
    'Studying in UK becomes tougher for Indians as visa numbers crash',
    "Marseille : effondrement d'un bâtiment dans le 16e, 20 personnes évacuées, pas de blessé",
    "Dans l’est de la RDC, l’effondrement d’un pont ravive les querelles sur la manne minière",
    "De l’engouement au crash sur l’Ukraine, l’impossible décollage de la candidature de Teddy Riner",
])
def test_a_crash_or_a_collapse_alone_is_not_a_market_shock(title):
    assert ed._hits('market_shock', _norm(title)) == []


@pytest.mark.parametrize('title', [
    'US Market Crash: Dow Jones tanks 1,100 points, nears technical correction',
    'Stock Market Crash: Over ₹5 lakh crore investor wealth wiped out as Nifty falls 435 points',
    "Stock Crash: Norwegian budget carrier plunges 86% after warning finances are 'critical'",
    "Paraguay’s president resigns after Ueno Bank crash",
    'Jensen Huang Resignation Highlights: Nvidia Shares Crash 13%',
    'Crude oil prices crash: Here are the stocks witnessing a positive reaction',
    'United Fidelity Bank seized in biggest US bank failure since 2024',
])
def test_a_market_phrase_stays_a_market_shock(title):
    assert ed._hits('market_shock', _norm(title)) != []


def test_a_collapse_does_not_make_an_event_systemic():
    # « Effondrement d'un immeuble » rendait « systémique » un choc de marché de trois articles
    candidate = {'keywords': ['effondrement'], 'label': "Effondrement d'un immeuble à Marseille", 'article_count': 3,
                 'type': 'market_shock'}
    assert ed._classify_importance(candidate) == ('ponctuel', 'economique')
    war = {'keywords': ['guerre'], 'label': 'Guerre', 'article_count': 3, 'type': 'conflict_escalation'}
    assert ed._classify_importance(war)[0] == 'systemique'


@pytest.mark.parametrize('lang, title, summary', [
    ('fr', 'Leia Diard, Miss Tahiti 2026, rayonnante', "Élue lors de l'élection de Miss Tahiti, elle représentera la "
                                                       "Polynésie."),
    ('fr', 'Miss Univers 2026 : pourquoi Garance Authié est en concurrence avec six autres Françaises pour le sacre',
     "L'élection aura lieu en décembre."),
    ('fr', 'Exclu. Satine Nomary (Miss Corse 2026 pour Miss France 2027) se confie sur les critiques reçues après son '
           'élection', ''),
    ('en', 'Miss Universe pageant: the election of a new queen', ''),
    ('fr', 'Élections HLM avec Alda, les institutions au service de l’euskara… Le mag actu du 16 novembre', ''),
    ('fr', "Décision du 12 novembre 2026 portant composition du bureau de vote électronique auprès de l’Ecole nationale "
           "de l’aviation civile dans le cadre de l’élection des représentants du personnel", ''),
])
def test_a_beauty_contest_or_a_professional_election_is_not_an_election(lang, title, summary):
    assert ed._hits('election', _norm(f'{title} {summary}'), lang) == []


def _election_places(monkeypatch, lang, title, summary=''):
    monkeypatch.setattr(emitter, 'language', lambda text: lang)     # doublure : la langue mesurée du serveur
    articles = [{'id': 1, 'title': title, 'summary': summary, 'source_name': 'https://example.org/rss'}]
    return [s['location'] for s in ed._story_buckets(articles) if s['type'] == 'election']


@pytest.mark.parametrize('lang, title, summary', [
    ('en', 'Russia says OPCW executive council election not above board', ''),
    ('fr', "Francophonie: l'élection du secrétaire général reportée d'un an, Mushikiwabo reste en poste",
     'Réunis au Cambodge, les chefs d’État ont reporté le vote.'),
    ('fr', 'Maureen-Alycia Lucéa-Merlin (Miss Martinique 2026 pour Miss France 2027) comparée à Sonia Rolland',
     'Après son élection, la jeune femme se confie.'),
    # toutes les organisations internationales (addendum 125) : l'élection formait une « élection au Danemark »
    ('en', 'UN Security Council election: Denmark, Greece win seats', 'The General Assembly voted in New York.'),
    ('en', 'IMF managing director election: Germany backs French candidate', ''),
])
def test_an_internal_election_or_a_beauty_contest_makes_no_election_story(monkeypatch, lang, title, summary):
    assert _election_places(monkeypatch, lang, title, summary) == []


@pytest.mark.parametrize('lang, title, place', [
    ('en', 'Spain’s snap election — why it matters and who might win', 'Espagne'),
    ('en', 'New Zealand election leaves fate of PM Luxon in hands of ex-KPMG consultant', 'Nouvelle-Zélande'),
    ('en', 'Democrats Miss Chance to Flip Alabama Seat in Election', 'États-Unis'),   # « Miss » anglais : un verbe
    ('fr', 'Élections européennes en France : le Parlement européen renouvelé en juin', 'France'),  # vote des citoyens
    ('fr', "Miss France 2027 : la gagnante appelle à voter à l'élection présidentielle", 'France'),  # terme fort
])
def test_a_political_election_stays_an_election_story(monkeypatch, lang, title, place):
    assert _election_places(monkeypatch, lang, title) == [place]


# ── Code postal français ──

PORT_LOUIS = ("On estimait à 2 636 le nombre d'habitants de Port-Louis en 2018. La localité couvre une superficie de 1,23 "
              "kilomètre carré, ainsi, sa densité s'élevait à 2 143,1 habitants/km². Cette municipalité se p ...")
RESULTS = 'Les résultats du premier tour des élections municipales dans la commune, avec la participation et les listes.'


@pytest.mark.parametrize('title, summary, label, countries', [
    ('Résultats des élections municipales 2026 : Port-Louis (56290)', PORT_LOUIS, 'France', ['FR']),
    ('Résultats des élections municipales 2026 : Valence (26000)', RESULTS, 'France', ['FR']),
    ('Municipales : Plouhinec (56680)', RESULTS, 'France', ['FR']),           # commune absente des tables
    ('Résultats : Saint-Pierre (97410)', RESULTS, 'La Réunion', ['FR']),
    ('Résultats : Saint-Pierre (97500)', RESULTS, 'Saint-Pierre-et-Miquelon', ['FR']),
    ('Résultats : Saint-Pierre (97250)', RESULTS, 'Martinique', ['FR']),
])
def test_a_french_postcode_places_the_commune_in_france(monkeypatch, title, summary, label, countries):
    monkeypatch.setattr(emitter, 'language', lambda text: 'fr')
    loc = z.locate(title, summary)
    assert (loc, z.countries_named(loc)) == (label, countries)


def test_a_postcode_counts_only_in_french_and_only_after_a_name(monkeypatch):
    monkeypatch.setattr(emitter, 'language', lambda text: 'en')
    assert z.locate('Dow (44000): Wall Street slides as tech stocks fall', '') != 'France'
    monkeypatch.setattr(emitter, 'language', lambda text: 'fr')
    assert z.locate('Port-Louis : le parlement mauricien dissous', 'Le Premier ministre de Maurice a annoncé des '
                    'élections anticipées dans tout le pays.') == 'Maurice'
    monkeypatch.setattr(emitter, 'language', lambda text: None)    # langue incertaine : rien n'est déduit
    assert z.locate('Résultats des élections municipales 2026 : Port-Louis (56290)', PORT_LOUIS) == 'Maurice'


# ── « Midterms » : les élections de mi-mandat des États-Unis (décision de l'auteur du 29/11/2026, addendum 125) ──

@pytest.mark.parametrize('title, place', [
    # l'événement « Élections législatives en Iran » (#8479) venait de ces deux titres
    ("US strikes Iran's Qeshm Island ahead of midterm elections - Euronews.com", 'États-Unis'),
    ("US strikes Iran's Qeshm island on eve of midterm elections", 'États-Unis'),
    ('Undeterred by midterm defeat, Trump unveils new tariffs on China after elections', 'États-Unis'),
])
def test_midterms_are_the_us_election(monkeypatch, title, place):
    assert _election_places(monkeypatch, 'en', title) == [place]


@pytest.mark.parametrize('title, place', [
    ('Comelec readies for 2028 midterm elections in the Philippines', 'Philippines'),
    ("Argentina's midterm elections: Milei's party wins", 'Argentine'),
])
def test_the_midterms_of_another_country_stay_there(monkeypatch, title, place):
    assert _election_places(monkeypatch, 'en', title) == [place]


# ── Choc de marché anticipé : un précurseur, pas un choc (décision de l'auteur du 29/11/2026, addendum 126) ──

@pytest.mark.parametrize('title, phrase', [
    # relevé après le déploiement de l'addendum 124 : 4 des 19 articles typés
    ('Why this 40-year market veteran is making a lonely bet on a 40% stock-market crash — and $500 oil',
     'stock market crash'),
    ('We’re in our 50s and terrified of a market crash. Should we put $400,000 of our $1 million retirement savings '
     'into cash?', 'market crash'),
    ('49.3, ordonnances… Le gouvernement veut "repousser une crise financière", quelles sont ses options pour le budget',
     'crise financiere'),
    ('Market crash fears grow as Nasdaq slides', 'market crash'),
    ('Les investisseurs craignent un krach boursier en 2027', 'krach'),
])
def test_an_anticipated_market_shock_is_a_precursor_not_a_shock(title, phrase):
    text = _norm(title)
    assert ed._hits('market_shock', text) == []
    assert ed.anticipated_market_shocks(text) == [phrase]


@pytest.mark.parametrize('title', [
    'Investors fear more losses after stock market crash wipes out $2 trillion',    # le krach a eu lieu
    'South Korean Anchor Tears Up Live On Air While Discussing Stock Market Crash: "Don\'t Lose Hope"',
    'SoftBank shares crash 14% as Asian tech stocks fall on AI rally concerns',
    'US Market Crash: Nasdaq enters bear market - 10 things for investors to know',
])
def test_a_market_shock_that_happened_stays_a_shock(title):
    assert ed._hits('market_shock', _norm(title)) != []
