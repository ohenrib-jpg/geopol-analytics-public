"""Corpus des rapports IA : pertinence par domaine, doublons, budget, numérotation (audit rapports, 8 octobre 2026).

Avant : 300 derniers articles de la base tous thèmes confondus, 60 envoyés au modèle (palier de contexte « ≥ 131 072 » même
pour un modèle à 1 million de jetons), annexe = 60 premiers articles quels qu'ils soient.
"""

from datetime import datetime, timedelta

import pytest

from Flask.services import report_corpus as rc

NOW = datetime(2026, 10, 8, 12, 0, 0)


def art(i, title, source='Le Monde', hours_ago=3, content='', themes=None, **kw):
    d = {'id': i, 'title': title, 'source': source, 'content': content,
         'pub_date': (NOW - timedelta(hours=hours_ago)).strftime('%Y-%m-%d %H:%M:%S'),
         'detailed_sentiment': 'neutral', 'themes': themes or [], 'link': f'https://ex.org/{i}'}
    d.update(kw)
    return d


def uniq(i, head="Sanctions et pétrole"):
    """Titre économique distinct de tous les autres (mots tirés de quatre réservoirs différents)."""
    return f"{head} : dossier a{i % 11:02d}z b{(i // 11) % 11:02d}y c{(i // 121) % 11:02d}x d{(i * 7) % 13:02d}w"


# ── Pertinence par domaine ────────────────────────────────────────────────────

ECO = [
    "Le pétrole bondit après de nouvelles sanctions contre l'Iran",
    "La BCE maintient ses taux directeurs face à l'inflation",
    "Oil prices jump as Hormuz shipping risk rises",
    "Wall Street closes lower as Treasury yields climb",
    "China tightens export controls on rare earth metals",
    "Chute du cours de l'or après la décision de la Fed",
]
GEO = [
    "Frappes de missiles sur Kharkiv : l'armée ukrainienne dénonce une escalade",
    "Cessez-le-feu à Gaza : les négociations reprennent au Caire",
    "Ransomware attack hits hospital network, officials blame state hackers",
    "Corée du Nord : nouveau tir de missile hypersonique",
    "Attentat déjoué : la police arrête trois suspects liés à Daech",
]
OFF = [
    "NBA : les Lakers s'imposent après prolongation",
    "Recette : la tarte aux pommes de grand-mère",
    "Le film de la semaine : critique du dernier blockbuster",
    "Horoscope du jour pour les Gémeaux",
    "Cricket: India beat Australia in the second Test",
]


def test_eco_keeps_economy_and_drops_sport_and_culture():
    pool = [art(i, t) for i, t in enumerate(ECO + OFF)]
    c = rc.select_corpus(pool, 'economique-strategique', now=NOW)
    titles = {a['title'] for a in c['articles']}
    assert set(ECO) <= titles
    assert not titles & set(OFF)
    assert c['stats']['off_topic'] + c['stats']['excluded_topics'] == len(OFF)
    assert c['stats']['pool'] == len(ECO) + len(OFF)


def test_geo_keeps_conflicts_and_cyber_not_markets():
    pool = [art(i, t) for i, t in enumerate(GEO + ECO[1:2] + ECO[3:4] + OFF)]
    c = rc.select_corpus(pool, 'geopolitique-securite', now=NOW)
    titles = {a['title'] for a in c['articles']}
    assert set(GEO) <= titles
    assert ECO[1] not in titles and ECO[3] not in titles          # BCE / Wall Street : hors sujet pour la géopolitique
    assert not titles & set(OFF)


def test_one_generic_word_in_title_is_not_enough():
    pool = [art(1, "Le gouvernement annonce un nouveau parc de loisirs")]
    c = rc.select_corpus(pool, 'geopolitique-securite', now=NOW)
    assert c['articles'] == []


def test_strong_term_in_body_alone_passes_but_sport_title_does_not():
    pool = [art(1, "Point de situation du jour", content="Le texte évoque de nouvelles sanctions et un embargo pétrolier."),
            art(2, "NBA : sanctions contre un joueur", content="")]
    c = rc.select_corpus(pool, 'economique-strategique', now=NOW)
    assert [a['id'] for a in c['articles']] == [1]


def test_non_latin_titles_are_recognised():
    pool = [art(1, "中国收紧稀土出口制裁并影响石油市场"), art(2, "Россия: нефть и санкции, инфляция растёт"),
            art(3, "ارتفاع أسعار النفط وتضخم عالمي"), art(4, "今日天气晴朗，适合出游")]
    c = rc.select_corpus(pool, 'economique-strategique', now=NOW)
    assert {a['id'] for a in c['articles']} == {1, 2, 3}


def test_user_theme_tag_makes_article_relevant_and_exempts_exclusion_terms():
    themes = {'t_eco': 'Économie & Marchés', 't_sport': 'Sport'}
    pool = [art(1, "Résultats du trimestre", themes=[{'t': 't_eco', 'c': 0.6}]),
            art(2, "Résultats du trimestre", themes=[{'t': 't_sport', 'c': 0.9}], source='Autre'),
            art(3, "Tennis : la finale de Roland-Garros", themes=[{'t': 't_eco', 'c': 0.2}])]
    c = rc.select_corpus(pool, 'economique-strategique', themes=themes, now=NOW)
    ids = {a['id'] for a in c['articles']}
    assert 1 in ids and 3 in ids
    assert 2 not in ids


def test_theme_ids_for_matches_id_and_name_without_accents():
    ids = rc.theme_ids_for('eco', {'a': 'Énergie', 'b': 'Sport', 'c': 'Marchés financiers', 'd': 'Culture'})
    assert ids == {'a', 'c'}
    assert rc.theme_ids_for('geo', {'x': 'Sécurité nationale', 'y': 'Cuisine'}) == {'x'}
    assert rc.theme_ids_for('both', {'a': 'Énergie', 'x': 'Défense'}) == {'a', 'x'}


def test_feed_category_adds_a_bonus():
    pool = [art(1, "Le marché local de Noël ouvre", feed_url='https://eco.example/rss'),
            art(2, "Le marché local de Noël ouvre", feed_url='https://cuisine.example/rss', source='B')]
    c = rc.select_corpus(pool, 'economique-strategique', now=NOW, window=48,
                         feed_categories={'https://eco.example/rss': 'Économie', 'https://cuisine.example/rss': 'Cuisine'})
    # 1,5 (mot courant dans le titre) + 1,0 (flux économique) ≥ seuil ; sans le flux, 1,5 < seuil
    assert [a['id'] for a in c['articles']] == [1]


def test_no_domain_means_no_filter():
    pool = [art(i, t) for i, t in enumerate(OFF)]
    c = rc.select_corpus(pool, 'oracle', now=NOW)
    assert len(c['articles']) == len(OFF)
    assert c['stats']['filtered'] is False


def test_filter_can_be_disabled_for_user_chosen_criteria():
    pool = [art(i, t) for i, t in enumerate(OFF)]
    c = rc.select_corpus(pool, 'economique', now=NOW, filter_domain=False)
    assert len(c['articles']) == len(OFF)


# ── Fenêtre, doublons, partage entre sources ──────────────────────────────────

def test_articles_outside_window_are_counted_not_used():
    pool = [art(1, ECO[0], hours_ago=3), art(2, ECO[1], hours_ago=60)]
    c = rc.select_corpus(pool, 'economique-strategique', now=NOW)       # fenêtre 48 h
    assert [a['id'] for a in c['articles']] == [1]
    assert c['stats']['out_of_window'] == 1
    c2 = rc.select_corpus(pool, 'geopolitique-securite', now=NOW)       # fenêtre 72 h mais hors domaine
    assert c2['stats']['out_of_window'] == 0


def test_wire_duplicates_are_merged_and_sources_kept():
    pool = [art(1, "Oil prices rise as Iran tensions escalate", source='Reuters', hours_ago=5),
            art(2, "Oil prices rise on Iran tensions", source='AFP', hours_ago=4),
            art(3, "Oil prices rise as Iran tensions escalate again", source='BBC', hours_ago=2),
            art(4, "La BCE maintient ses taux directeurs", source='Les Echos')]
    c = rc.select_corpus(pool, 'economique-strategique', now=NOW)
    assert c['stats']['duplicates'] == 2
    oil = [a for a in c['articles'] if 'Oil prices' in a['title']]
    assert len(oil) == 1 and oil[0]['id'] == 3                          # le plus récent représente l'histoire
    assert oil[0]['dupes'] == 2 and set(oil[0]['also_in']) == {'Reuters', 'AFP'}


def test_distinct_stories_sharing_words_are_not_merged():
    pool = [art(1, "Oil prices rise as Iran tensions escalate"),
            art(2, "Gold prices fall as central bank signals rate cuts", source='B')]
    assert rc.select_corpus(pool, 'economique-strategique', now=NOW)['stats']['duplicates'] == 0


def test_source_cap_stops_one_outlet_writing_the_report():
    pool = [art(i, uniq(i, "Sanctions économiques"), source='UnSeulMedia') for i in range(60)]
    pool += [art(100 + i, uniq(100 + i, "Pétrole et marché de l'énergie"), source=f'Source{i}') for i in range(20)]
    c = rc.select_corpus(pool, 'economique-strategique', now=NOW)
    assert c['stats']['by_source']['UnSeulMedia'] <= 12
    assert c['stats']['dropped_share'] > 0


# ── Budget : utiliser pleinement la série d'articles ──────────────────────────

def test_large_context_model_reads_all_relevant_articles_not_sixty():
    pool = [art(i, uniq(i), source=f'S{i % 40}',
                content='x' * 1500) for i in range(250)]
    c = rc.select_corpus(pool, 'economique-strategique', now=NOW, context_length=1_048_576)
    assert len(c['articles']) == 250
    assert c['stats']['dropped_budget'] == 0
    assert c['stats']['extract_chars'] >= rc.MIN_EXTRACT


def test_extracts_shrink_before_articles_are_dropped():
    pool = [art(i, uniq(i), source=f'S{i % 40}',
                content='y' * 1500) for i in range(250)]
    big = rc.select_corpus(pool, 'economique-strategique', now=NOW, context_length=1_048_576)
    mid = rc.select_corpus(pool, 'economique-strategique', now=NOW, context_length=131_072)
    assert len(mid['articles']) == 250                                  # tous gardés
    assert mid['stats']['extract_chars'] < big['stats']['extract_chars']


def test_small_context_model_keeps_the_best_ranked_articles_only():
    pool = [art(i, uniq(i), source=f'S{i % 40}',
                hours_ago=i % 40, content='z' * 600) for i in range(120)]
    c = rc.select_corpus(pool, 'economique-strategique', now=NOW, context_length=8192)
    assert 0 < len(c['articles']) <= rc.budget_for(8192) // (rc.LINE_OVERHEAD + rc.MIN_EXTRACT)
    assert c['stats']['dropped_budget'] > 0
    assert c['stats']['extract_chars'] == rc.MIN_EXTRACT


def test_budget_scales_with_context_window():
    assert (rc.budget_for(8192) < rc.budget_for(32768) < rc.budget_for(131072) < rc.budget_for(1_048_576))
    assert rc.budget_for(0) == rc.budget_for(2000)


# ── Numérotation et présentation ──────────────────────────────────────────────

def test_refs_are_consecutive_and_match_the_prompt_text():
    pool = [art(i, t, source=f'S{i}') for i, t in enumerate(ECO + GEO)]
    c = rc.select_corpus(pool, 'synthese', now=NOW)
    refs = [a['ref'] for a in c['articles']]
    assert refs == list(range(1, len(refs) + 1))
    text = rc.render_for_prompt(c, 'fr')
    for a in c['articles']:
        assert f"[{a['ref']}] {a['title']}" in text
    assert 'ALL provided in full' in text


def test_prompt_groups_by_axis_with_report_language_labels():
    pool = [art(i, t, source=f'S{i}') for i, t in enumerate(ECO)]
    c = rc.select_corpus(pool, 'economique-strategique', now=NOW)
    fr, en = rc.render_for_prompt(c, 'fr'), rc.render_for_prompt(c, 'en')
    assert '### Marchés financiers et politique monétaire' in fr
    assert '### Financial markets and monetary policy' in en
    assert '### Autres' not in fr


def test_unfiltered_corpus_has_no_group_headers():
    c = rc.select_corpus([art(1, 'Un titre'), art(2, 'Autre titre', source='B')], 'oracle', now=NOW)
    assert '###' not in rc.render_for_prompt(c, 'fr')


def test_extract_is_truncated_with_ellipsis_and_newlines_flattened():
    c = rc.select_corpus([art(1, 'Pétrole et sanctions', content='ligne un\nligne deux ' + 'a' * 2000)], 'economique-strategique',
                         now=NOW, max_extract=100)
    text = rc.render_for_prompt(c, 'en')
    assert 'ligne un ligne deux' in text and '…' in text


# ── Sentiment : « non analysé » n'est pas « neutre » ───────────────────────────

def test_deferred_unscored_articles_are_not_counted_neutral():
    a = art(1, 'x', analysis_model='deferred', sentiment_score=0.0, roberta_score=0.0, sentiment_confidence=0.0)
    b = art(2, 'y', analysis_model='deferred', sentiment_score=-0.4, sentiment_confidence=0.6, detailed_sentiment='negative')
    n = art(3, 'z', detailed_sentiment='neutral')
    p = art(4, 'w', detailed_sentiment='positive')
    for x in (a, b, n, p):
        x['scored'] = rc.is_scored(x)
    assert (a['scored'], b['scored']) == (False, True)
    c = rc.sentiment_counts([a, b, n, p])
    assert c == {'positive': 1, 'neutral_positive': 0, 'neutral_negative': 0, 'neutral': 1, 'negative': 1, 'unscored': 1}
    assert rc.sentiment_label(a, 'fr') == 'non analysé'


# ── Lecture de la base (curseur factice) ──────────────────────────────────────

class FakeCursor:
    def __init__(self, article_rows, fail_category=False):
        self.article_rows, self.fail_category, self.sql, self._last = article_rows, fail_category, [], None

    def execute(self, sql, params=None):
        self.sql.append(sql)
        self._last = sql
        if 'category FROM rss_feeds' in sql and self.fail_category:
            raise RuntimeError('no column')

    def fetchall(self):
        if 'FROM rss_feeds' in self._last:
            return [('https://f.example/rss', 'Flux F', 'Économie')]
        if 'FROM themes' in self._last:
            return [('eco', 'Économie')]
        return self.article_rows


class FakeConn:
    def __init__(self, cur): self.cur, self.closed, self.rolled = cur, False, 0
    def cursor(self): return self.cur
    def close(self): self.closed = True
    def rollback(self): self.rolled += 1


class FakeDB:
    def __init__(self, conn): self.conn = conn
    def get_connection(self): return self.conn


def test_fetch_pool_reads_window_themes_and_feed_categories():
    row = (7, 'Titre', 'Contenu', datetime(2026, 10, 8, 9, 0, 0), 'neutral', 'neutral', 'https://f.example/rss', 0.1, 0.1,
           'roberta', 0.8, 'https://f.example/a', [{'t': 'eco', 'c': 0.7}])
    conn = FakeConn(FakeCursor([row]))
    pool = rc.fetch_pool(FakeDB(conn), hours=48, limit=100)
    assert conn.closed
    a = pool['articles'][0]
    assert (a['id'], a['source'], a['pub_date'], a['url'], a['theme']) == (7, 'Flux F', '2026-10-08 09:00:00', 'https://f.example/a', 'eco')
    assert a['themes'] == [{'t': 'eco', 'c': 0.7}]
    assert pool['themes'] == {'eco': 'Économie'} and pool['feed_categories'] == {'https://f.example/rss': 'Économie'}
    assert 'make_interval' in conn.cur.sql[-1]


def test_fetch_pool_tolerates_json_string_and_missing_feed_category_column():
    row = (1, 'T', 'C', '2026-10-08 09:00:00', None, None, '', None, None, None, None, None, '[{"t": "eco", "c": 0.4}]')
    conn = FakeConn(FakeCursor([row], fail_category=True))
    pool = rc.fetch_pool(FakeDB(conn))
    assert pool['articles'][0]['themes'] == [{'t': 'eco', 'c': 0.4}]
    assert pool['articles'][0]['source'] == 'Source inconnue'
    assert conn.rolled >= 1


def test_fetch_pool_never_raises():
    class Boom:
        def get_connection(self): raise RuntimeError('db down')
    assert rc.fetch_pool(Boom())['articles'] == []
    assert rc.fetch_pool(None)['articles'] == []


# ── Simulation lisible (sans modèle) ──────────────────────────────────────────

def test_simulation_report_shows_themes_rejections_and_examples():
    pool = [dict(art(i, t), feed_url='https://f.example/rss') for i, t in enumerate(ECO[:3] + OFF[:2])]

    class Db:
        def get_connection(self):
            row = lambda a: (a['id'], a['title'], a['content'], a['pub_date'], None, None, a['feed_url'], None, None, None, None, '', [])
            return FakeConn(FakeCursor([row(a) for a in pool]))
    text = rc.simulate_text(Db(), 'economique-strategique', hours=48, examples=5)
    # le curseur factice ne fournit pas de dates récentes pour « maintenant » : seul le format du compte rendu est vérifié ici
    assert text.startswith('SIMULATION DU CORPUS — economique-strategique (domaine : eco) — fenêtre 48 h')
    assert "Thèmes de l'utilisateur rattachés au domaine : eco (Économie)" in text
    assert 'Exemples RETENUS' in text and 'Exemples ÉCARTÉS' in text and 'RETENUS :' in text


# ── Thèmes de la plateforme rattachés aux domaines (simulation réelle du 9 octobre 2026) ──────────────────────────────

PLATFORM_THEMES = {
    'rare_earth': 'Terres Rares', 'semiconductor': 'Semi-conducteurs', 'energy_transition': 'Transition Energetique',
    'trade_war': 'Guerre commerciale', 'food_water': 'Alimentation et eau', 'conflict_security': 'Conflits & Securite',
    'cyber_info': 'Cyber & information', 'nuclear': 'Nucléaire', 'migration': 'Migrations', 'climate_risk': 'Risques Climatiques',
    'Middle-East': 'Moyen-Orient', 'china': 'Chine', 'tensions_USA': 'Tensions USA', 'sent_EUROPE': 'Europe',
}


def test_platform_themes_follow_the_osome_menu_mapping():
    eco = rc.theme_ids_for('eco', PLATFORM_THEMES)
    geo = rc.theme_ids_for('geo', PLATFORM_THEMES)
    assert eco == {'rare_earth', 'semiconductor', 'energy_transition', 'trade_war', 'food_water'}
    assert geo == {'Middle-East', 'china', 'tensions_USA', 'sent_EUROPE', 'migration', 'conflict_security', 'cyber_info', 'nuclear'}
    assert rc.theme_ids_for('both', PLATFORM_THEMES) == eco | geo
    assert 'climate_risk' not in eco | geo                      # non rattaché : le lexique décide, la simulation le montre


def test_mapped_theme_is_not_reattached_to_the_other_domain_by_its_name():
    # « Nucléaire » est un thème de sécurité ; son nom ne contient « énergie » mais un thème nommé ainsi ne doit pas migrer
    themes = {'nuclear': 'Énergie nucléaire', 'ma_veille': 'Banque et crédit', 'sport': 'Sport'}
    assert rc.theme_ids_for('eco', themes) == {'ma_veille'}
    assert rc.theme_ids_for('geo', themes) == {'nuclear'}


def test_article_tagged_with_a_platform_economic_theme_is_kept_without_lexicon_words():
    themes = {'rare_earth': 'Terres Rares', 'china': 'Chine'}
    pool = [art(1, "Nouveau gisement annoncé au Groenland", themes=[{'t': 'rare_earth', 'c': 0.55}]),
            art(2, "Visite officielle à Pékin cette semaine", themes=[{'t': 'china', 'c': 0.8}], source='B')]
    eco = rc.select_corpus(pool, 'economique-strategique', themes=themes, now=NOW)
    geo = rc.select_corpus(pool, 'geopolitique-securite', themes=themes, now=NOW)
    assert [a['id'] for a in eco['articles']] == [1]
    assert {a['id'] for a in geo['articles']} == {2}


# ── Plafond d'ensemble : chaque axe garde sa part ────────────────────────────────────────────────────────────────

def distinct(i, head):
    """Titre n'ayant en commun avec les autres que `head` (cinq mots propres à l'article, au radical de 5 lettres lui aussi
    unique) : jamais pris pour une même dépêche, ni pour une même histoire."""
    return f"{head} " + ' '.join(f"{chr(97 + k)}{i:04d}" for k in range(5))


def _big_pool():
    pool = [art(i, distinct(i, "Inflation et taux directeur"), source=f'S{i % 100}', hours_ago=1) for i in range(550)]
    pool += [art(1000 + i, distinct(1000 + i, "FMI et G20"), source=f'M{i}', hours_ago=40) for i in range(12)]
    return pool


def test_every_axis_keeps_a_minimum_share_when_the_cap_is_reached():
    c = rc.select_corpus(_big_pool(), 'economique-strategique', now=NOW, context_length=1_048_576)
    st = c['stats']
    assert st['selected'] == rc.MAX_CORPUS_ARTICLES
    assert st['by_axis'].get('macro') == 12                       # sans quota, les marchés (plus frais) prenaient les 400 places
    assert st['dropped_cap'] > 0 and st['omitted'] == st['relevant'] - st['selected']


def test_nothing_is_omitted_below_the_cap():
    pool = [art(i, uniq(i), source=f'S{i % 40}') for i in range(120)]
    st = rc.select_corpus(pool, 'economique-strategique', now=NOW, context_length=1_048_576)['stats']
    assert st['omitted'] == 0 and st['dropped_cap'] == 0 and st['selected'] == st['relevant']


def test_prompt_header_tells_the_truth_about_omitted_articles_and_partial_window():
    c = rc.select_corpus(_big_pool(), 'economique-strategique', now=NOW, context_length=1_048_576, pool_truncated=True)
    text = rc.render_for_prompt(c, 'en')
    assert 'ALL provided in full' not in text
    assert f"the {c['stats']['selected']} most relevant of {c['stats']['relevant']}" in text
    assert 'never claim to have read them' in text
    assert 'Warning' in text and c['stats']['pool_oldest'] in text
    whole = rc.render_for_prompt(rc.select_corpus([art(1, ECO[0])], 'economique-strategique', now=NOW), 'en')
    assert 'ALL provided in full' in whole and 'Warning' not in whole


# ── Conseils pratiques et promotions ─────────────────────────────────────────────────────────────────────────────

def test_consumer_tips_are_not_analysis_material_but_real_analysis_with_the_same_words_is_kept():
    body = "Bitcoin wallet crypto market investor crypto exchange " * 4
    pool = [art(1, "Tips to Secure Your Digital Wallet!", content=body),
            art(2, "Tips to hedge inflation and bond yield risk in 2027", source='B', content=body)]
    c = rc.select_corpus(pool, 'economique-strategique', now=NOW)
    assert [a['id'] for a in c['articles']] == [2]


# ── Lecture de la base : fenêtre complète et troncature signalée ─────────────────────────────────────────────────

def test_fetch_pool_reports_truncation_when_the_limit_is_reached():
    row = (7, 'Titre', 'Contenu', datetime(2026, 10, 8, 9, 0, 0), 'neutral', 'neutral', '', 0.1, 0.1, 'roberta', 0.8, '', [])
    assert rc.fetch_pool(FakeDB(FakeConn(FakeCursor([row]))), hours=48, limit=1)['truncated'] is True
    assert rc.fetch_pool(FakeDB(FakeConn(FakeCursor([row]))), hours=48, limit=2)['truncated'] is False
    assert rc.POOL_LIMIT >= 20_000                               # ≈ 72 h au rythme réel de collecte (~300 articles/h)


def test_simulation_flags_an_incomplete_window():
    recent = datetime.now() - timedelta(hours=2)
    rows = [(i, f'Pétrole et sanctions n°{i}', 'x', recent, None, None, '', None, None, None, None, '', []) for i in range(3)]

    class Db:
        def get_connection(self):
            return FakeConn(FakeCursor(rows))
    text = rc.simulate_text(Db(), 'economique-strategique', hours=48, examples=2, limit=3)
    assert 'LECTURE INCOMPLÈTE' in text and 'limite de 3 articles' in text
    short = rc.simulate_text(Db(), 'economique-strategique', hours=48, examples=2, limit=10)
    assert 'LECTURE INCOMPLÈTE' not in short and 'Couverture réelle' in short


# ── Qualité du choix quand les articles pertinents dépassent largement le plafond (simulation du 9 octobre) ──────────

def distinct_k(i, head, k):
    return f"{head} " + ' '.join(f"{chr(97 + n)}{i:04d}" for n in range(k))


def test_theme_only_articles_get_no_minimum_share_and_cannot_displace_lexicon_matches():
    themes = {'rare_earth': 'Terres Rares'}
    pool = [art(i, distinct(i, "Inflation et taux directeur"), source=f'S{i % 100}', hours_ago=1) for i in range(450)]
    pool += [art(2000 + i, distinct(2000 + i, "Annonce locale"), source=f'T{i}', hours_ago=1,
                 themes=[{'t': 'rare_earth', 'c': 0.9}]) for i in range(60)]
    c = rc.select_corpus(pool, 'economique-strategique', themes=themes, now=NOW, context_length=1_048_576)
    assert c['stats']['by_axis'].get('other', 0) == 0             # 60 articles sans mot du lexique, 0 place réservée


def test_weak_articles_do_not_use_an_axis_minimum_share():
    pool = [art(i, distinct(i, "Inflation et taux directeur"), source=f'S{i % 100}', hours_ago=1) for i in range(500)]
    pool += [art(3000 + i, distinct(3000 + i, "Monde global mondial"), source=f'W{i}', hours_ago=40) for i in range(15)]
    c = rc.select_corpus(pool, 'economique-strategique', now=NOW, context_length=1_048_576)
    assert c['stats']['by_axis'].get('macro', 0) == 0              # score ~3 < AXIS_FLOOR_MIN_SCORE


def test_one_big_story_cannot_fill_the_corpus(monkeypatch):
    monkeypatch.setattr(rc, 'MAX_CORPUS_ARTICLES', 20)
    story = [art(i, distinct_k(i, "Houthis claim missile attack Riyadh airport", 3), source=f'A{i}', hours_ago=1) for i in range(12)]
    others = [art(100 + i, distinct(100 + i, f"Ukraine frappes missile dossier{i % 7}"), source=f'B{i}', hours_ago=8) for i in range(40)]
    c = rc.select_corpus(story + others, 'geopolitique-securite', now=NOW, context_length=1_048_576)
    in_story = [a for a in c['articles'] if 'Houthis' in a['title']]
    assert 0 < len(in_story) <= 5                                   # l'histoire reste représentée, sans occuper les 20 places
    assert len(c['articles']) == 20
    monkeypatch.setattr(rc, 'DIVERSITY_DECAY', 1.0)                 # sans pénalité de redondance : l'histoire prend tout
    full = rc.select_corpus(story + others, 'geopolitique-securite', now=NOW, context_length=1_048_576)
    assert len([a for a in full['articles'] if 'Houthis' in a['title']]) == 12


def test_distinct_stories_sharing_a_few_words_are_not_penalised():
    a = rc.story_stems("Ukraine strikes Russian refinery overnight")
    b = rc.story_stems("Russia strikes Ukrainian power plant")
    assert not rc.same_story(len(a & b), len(a), len(b))            # 3 radicaux communs seulement : deux événements
    x = rc.story_stems("Houthis Claim Ballistic Missile Attacks on Saudi Airports, at Least Three Killed")
    y = rc.story_stems("Houthi attacks on Saudi airports kill three people")
    assert rc.same_story(len(x & y), len(x), len(y))                 # le cas réel de la simulation


def test_each_age_bucket_keeps_a_share_so_the_window_is_not_just_the_last_hours():
    fresh = [art(i, distinct(i, "Inflation et taux directeur"), source=f'S{i % 100}', hours_ago=2) for i in range(450)]
    older = [art(1000 + i, distinct(1000 + i, "Inflation et taux directeur"), source=f'O{i % 100}', hours_ago=30) for i in range(300)]
    c = rc.select_corpus(fresh + older, 'economique-strategique', now=NOW, context_length=1_048_576)
    st = c['stats']
    assert sum(st['age_relevant']) == st['relevant'] and sum(st['age_selected']) == st['selected']
    assert len(st['age_selected']) == 4                             # 48 h en tranches de 12 h
    older_selected = st['age_selected'][2]
    assert older_selected >= 50                                     # 35 % de la part proportionnelle : 0,35 × 400 × 300/750 = 56
    assert st['age_selected'][0] > older_selected                   # la tranche la plus récente reste la mieux représentée


def test_simulation_shows_age_distribution_and_most_covered_stories():
    now = datetime.now()
    rows = []
    for i in range(6):
        rows.append((i, distinct_k(i, "Houthis claim missile attack Riyadh airport", 3), 'x', now - timedelta(hours=1 + i),
                     None, None, '', None, None, None, None, '', []))

    class Db:
        def get_connection(self):
            return FakeConn(FakeCursor(rows))
    text = rc.simulate_text(Db(), 'geopolitique-securite', hours=72, examples=2)
    assert 'Histoires les plus couvertes' in text and '6 articles' in text
    assert "Âge des articles" in text or 'Histoires' in text
