"""
Fraîcheur du catalogue alignée sur la cadence d'écriture de chaque source (décision de l'auteur du 01/11/2026 ; audit,
addendum 60).

Relevé du 01/11/2026 : 18 clés étaient attendues plus souvent que leur tâche ne les écrit (régime de marché attendu
toutes les heures, écrit toutes les 4 h et 8 h la nuit ; ESI et pyramides de Maslow attendus toutes les 6 h, écrits une
fois par jour). Une valeur à jour était déclarée « reportée » : le dossier du LLM du v1 déclarait l'interpréteur indisponible,
et les composantes de l'Oracle n'en apprenaient rien.

Le test lit le vrai calendrier Celery ; il ne dit rien de la durée réelle des tâches sur le serveur (marge d'1 h).
"""

import pytest

from Flask.lib import data_catalog as catalog

# clé du catalogue → entrée du calendrier qui l'écrit
WRITERS = {
    'economic:carry_trade:signals': 'precompute-carry-trade',
    'economic:cascade_index:signals': 'precompute-cascade-index',
    'economic:bonds:signals': 'precompute-bond-signals',
    'economic:bond_equity_divergence:signals': 'precompute-bond-signals',
    'economic:correlations:signals': 'precompute-correlations',
    'economic:breadth:signals': 'precompute-breadth',
    'economic:concentration:signals': 'precompute-concentration',
    'economic:refuge_flow:signals': 'precompute-refuge-flow',
    'economic:market_regime:signals': 'precompute-market-regime',
    'economic:fear_greed:latest': 'fetch-fear-greed',
    'economic:icr:{country}:signals': 'precompute-real-cost-index',
    'economic:logistics_stress:signals': 'precompute-logistics-stress',
    'economic:sector_rotation:score': 'compute-sector-rotation',
    'energy:esi:all': 'compute-esi',
    'maslow:{country}:pyramid': 'maslow-compute-pyramid-fr',
    'flux:macro:fred:real_rates': 'precompute-fred-real-rates',
    'futures:curve:{symbol}': 'refresh-futures-curve',
    'flux:macro:fred:harpex': 'fetch-bdi-proxy',
    'ta:summary': 'precompute-technical-analysis',
    'logistics:freight_tension:latest': 'compute-freight-tension',
    'game_theory:{scenario}:latest': 'compute-game-theory-ormuz',
    # clés lues par les Notes de la Rédaction (`Flask/lib/editorial_context.py`)
    'game_theory:all:llm_context': 'compute-game-theory-ormuz',
    'oil:refining:overview': 'refining-crack-spread',
    'social:facteur_z:latest': 'compute-facteur-z',
    'sec:gdacs:overview': 'sec-gdacs',
}


def _max_gap_s(cron) -> int:
    """Plus grand écart entre deux passages d'une crontab sur une semaine (minutes de la semaine, circulaire)."""
    fires = sorted(d * 1440 + h * 60 + m for d in cron.day_of_week for h in cron.hour for m in cron.minute)
    gaps = [b - a for a, b in zip(fires, fires[1:])] + [fires[0] + 7 * 1440 - fires[-1]]
    return max(gaps) * 60


@pytest.fixture(scope='module')
def beat():
    from Flask.celery_app import celery_app
    return celery_app.conf.beat_schedule


@pytest.mark.parametrize('key, entry', sorted(WRITERS.items()))
def test_a_value_is_fresh_until_its_writer_runs_again(beat, key, entry):
    gap = _max_gap_s(beat[entry]['schedule'])
    assert catalog.SOURCES[key].max_age_s >= gap, (key, gap / 3600)
