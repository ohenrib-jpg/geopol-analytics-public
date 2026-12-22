"""Lot 8 de l'audit fonctionnel (20/12/2026) : un texte vide n'est pas un sentiment « légèrement positif ».

Défaut : l'analyseur notait 0,05 (« léger biais positif pour contenu vide », type `neutral_positive`) tout texte de moins de
10 caractères, et cette valeur inventée entrait dans les séries de presse comme une mesure. Le marqueur de modèle `none`
rejoint `deferred` parmi les articles non analysés. Les tests échouent sur l'ancien code (0,05 ; `none` compté comme analysé).
"""


def test_an_empty_text_is_unscored_not_slightly_positive():
    from Flask.sentiment_analyzer import SentimentAnalyzer
    out = SentimentAnalyzer.analyze_sentiment_with_score(object.__new__(SentimentAnalyzer), '  ')
    assert out == {'score': 0.0, 'type': 'neutral', 'confidence': 0.0, 'model': 'none'}


def test_articles_marked_none_are_left_out_like_deferred_ones():
    from Flask.modules.investo_meter.press import UNSCORED_MODELS
    from Flask.services.report_corpus import is_scored
    assert 'none' in UNSCORED_MODELS
    assert is_scored({'analysis_model': 'none', 'sentiment_score': 0.0, 'roberta_score': 0.0,
                      'sentiment_confidence': 0.0}) is False
    assert is_scored({'analysis_model': 'roberta_multilingual', 'sentiment_score': 0.0}) is True
