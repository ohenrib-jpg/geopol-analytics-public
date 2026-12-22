"""
Membres de la chaîne des semi-conducteurs (décisions de l'auteur du 11/11/2026, addendum 107) : une référence sourcée,
parce que la table des acteurs rattache une société à un matériau, jamais à un usage. Ces tests échouent sur l'ancien code
(module absent). Ils vérifient la référence et ses règles, pas les parts publiées par les sociétés (relues sur leurs
déclarations, addendum 107).
"""

from Flask.fluxStrategiques.materials import chain_members as cm
from Flask.fluxStrategiques.materials.actors_criticality import ACTORS_CRITICALITY


def test_the_chain_keeps_transformers_end_users_and_funds_not_miners_or_refiners():
    semi = set(cm.members('semi'))
    assert {'TSM', 'GFS', 'NVDA', 'INTC', 'ASML', 'QCOM', 'SWKS', 'AAPL', 'AMZN', 'GOOGL', 'SOXX', 'SMH'} <= semi
    upstream = {a.get('ticker_yf') for actors in ACTORS_CRITICALITY.values() for a in actors
                if a.get('role') in ('producer',) and a.get('ticker_yf')}
    assert not (semi & upstream)                                     # producteurs : la vague de leur métal
    # La règle mécanique sur la table des acteurs y faisait entrer câbles, solaire, chimie (constat du 11/11/2026)
    assert not (semi & {'NEX.PA', 'PRY.MI', 'FSLR', '601012.SS', '600438.SS', 'HON', 'SOLB.BR', 'ATI'})


def test_every_published_share_carries_its_basis_period_and_source():
    for ticker, m in cm.CHAIN_MEMBERS['semi'].items():
        if m['share'] is None:
            continue                                                 # non publiée ici : absente, ni 0 ni 1
        assert 0 < m['share'] <= 1, ticker
        assert m.get('basis') and m.get('period') and m.get('source'), ticker
        assert m.get('quality') in ('primaire', 'secondaire'), ticker


def test_a_low_share_is_published_not_excluded():
    assert cm.member('semi', 'GOOGL')['share'] < 0.25               # gardée, avec sa part (décision de l'auteur)


def test_a_series_break_is_published_for_wolfspeed():
    assert cm.series_break('semi', 'WOLF') == '2025-09-29'
    assert cm.series_break('semi', 'NVDA') is None
    assert cm.members('energie') == []
