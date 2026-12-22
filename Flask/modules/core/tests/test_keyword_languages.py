"""
Langue des mots-clés du détecteur d'événements (décision de l'auteur du 15/11/2026, addendum 113) : un mot ne compte que
dans un article de sa langue mesurée ; langue incertaine, tout compte comme avant.

Constat (échantillon du serveur, 20 000 articles sur 14 jours) : les « conflits » allemands venaient tous de « war »
(« était »), l'italien « guerre » (« guerres ») était figuré. Les titres marqués « réel » viennent de cet échantillon ;
les phrases allemandes sont construites (le « war » des exemples réels était dans le corps, non relevé). La langue est
une doublure (`emitter.language` remplacé) : la CI n'installe pas langdetect, et le test prouve la règle, pas la
détection ; la détection réelle se contrôle sur le serveur par le journal « mots-clés d'une autre langue ».
Les tests marqués « avant » échouent sur l'ancien code.
"""

import pytest

from Flask.lib import emitter
from Flask.lib.omega_zones import _norm
from Flask.tasks import event_detector_tasks as ed


def _buckets(monkeypatch, lang, title, summary=''):
    monkeypatch.setattr(emitter, 'language', lambda text: lang)
    return {(s['type'], s['location']) for s in ed._story_buckets([{'id': 1, 'title': title, 'summary': summary,
                                                                      'source_name': None}])}


def test_the_german_was_is_not_a_war(monkeypatch):
    title = 'Das war ein schwerer Tag für die Börse in Berlin'                 # construit
    assert _buckets(monkeypatch, 'de', title) == set()                         # avant : conflit en Allemagne
    assert ed._hits('conflict_escalation', _norm(title)) == ['war']            # sans langue : l'ancienne lecture


def test_the_italian_plural_guerre_is_not_the_french_war():
    title = 'Le guerre sono entrate nei consigli di amministrazione'           # réel (it)
    assert ed._hits('conflict_escalation', _norm(title), 'it') == []
    assert ed._hits('conflict_escalation', _norm('La guerre reprend'), 'fr') == ['guerre']


def test_a_word_added_for_its_language_still_counts_there(monkeypatch):
    title = 'Nach der Parlamentswahl in Israel: Der Anfang vom Ende?'          # réel (de)
    assert ('election', 'Israël') in _buckets(monkeypatch, 'de', title)
    assert ed._hits('election', _norm('Segunda vuelta en Perú'), 'es') == ['segunda vuelta']
    assert ed._hits('election', _norm('Segunda vuelta en Perú'), 'fr') == []


@pytest.mark.parametrize('lang', [None, 'en'])
def test_an_uncertain_or_english_article_reads_as_before(monkeypatch, lang):
    title = 'Saudi Arabia says debris from intercepted missiles falls in Mecca region - Reuters'   # réel (incertaine)
    summary = 'Houthi drones and missiles were intercepted, the ministry said.'                 # résumé construit
    assert ('conflict_escalation', 'Arabie Saoudite') in _buckets(monkeypatch, lang, title, summary)


def test_english_words_in_a_hindi_title_no_longer_count_until_hindi_has_its_own_words(monkeypatch):
    """Le coût de la règle, accepté (règle 8) : l'attaque houthie, vraie, n'est plus vue dans ce titre hindi."""
    title = ('Saudi Arabia Houthi Attack: सऊदी अरब पर हूतियों का फिर बड़ा हमला, तेल ठिकानों को बनाया निशाना; '
             'UN ने भी उठाया बड़ा कदम')                                           # réel (hi)
    assert _buckets(monkeypatch, 'hi', title) == set()
    assert ('conflict_escalation', 'Arabie Saoudite') in _buckets(monkeypatch, None, title)


def test_every_listed_word_is_in_the_lists_of_the_detector():
    # Formes comparées (`_kw_key` : les mots russes à leur forme de base, addendum 115), listes des types, des termes
    # faibles et des acteurs armés
    lists = list(ed._EVENT_PATTERNS.values()) + [ed._CONFLICT_WEAK, ed._ARMED_ACTORS]
    words = {ed._kw_key(w) for ws in lists for w in ws}
    assert set(ed._KEYWORD_LANGS) <= words                                     # aucune langue pour un mot absent
