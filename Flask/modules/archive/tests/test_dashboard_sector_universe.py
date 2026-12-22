"""
Les onglets sectoriels de la Console du tableau de bord (`SECTOR_TICKERS` de `static/js/dashboard/console.js`) tracent une
mini-courbe lue dans l'archive de prix quotidiens : un symbole hors de `UNIVERSE` y affiche « n/d ». Contrat : chaque symbole de ces
onglets (ETF, indice, taux, contrat à terme, action) est archivé ; en ajouter un aux onglets sans l'archiver fait échouer ce test.

Débit vers le fournisseur : le passage espace ses appels (`PAUSE_S`) pour ne pas dépasser `MAX_CALLS_PER_MINUTE`.
"""
import pathlib
import re
from datetime import datetime, timezone

from Flask.modules.archive import prices
from Flask.modules.archive.prices import BY_SYMBOL, MAX_CALLS_PER_MINUTE, PAUSE_S, UNIVERSE

CONSOLE = pathlib.Path(__file__).resolve().parents[4] / 'static' / 'js' / 'dashboard' / 'console.js'


def sector_tickers():
    text = CONSOLE.read_text(encoding='utf-8')
    block = re.search(r'const SECTOR_TICKERS = \{(.*?)\};', text, re.S).group(1)
    return set(re.findall(r"'([A-Za-z0-9^.=\-]+)'", ''.join(re.findall(r'\[(.*?)\]', block, re.S))))


def test_every_symbol_of_the_sector_tabs_is_archived():
    missing = {s for s in sector_tickers() if s not in BY_SYMBOL}
    assert missing == set(), f"symboles des onglets sectoriels absents de l'archive de prix : {sorted(missing)}"


def test_the_universe_has_no_duplicate_symbol():
    symbols = [a.symbol for a in UNIVERSE]
    assert len(symbols) == len(set(symbols))


def test_the_pass_never_exceeds_the_call_rate_ceiling():
    """Avant : 0,4 s entre deux actifs, soit jusqu'à 150 appels par minute."""
    assert 60.0 / PAUSE_S <= MAX_CALLS_PER_MINUTE


def test_the_pass_sleeps_between_two_assets_and_not_before_the_first():
    from Flask.modules.archive.store import MemoryArchiveStore
    sleeps, calls = [], []
    report = prices.run(MemoryArchiveStore(), fetch=lambda symbol, start: calls.append(symbol) or [],
                        universe=[a for a in UNIVERSE if a.symbol in ('XOM', 'AAPL', 'MSFT')], sleep=sleeps.append,
                        now=datetime(2026, 10, 26, 12, 0, tzinfo=timezone.utc))
    assert len(calls) == 3 and sleeps == [PAUSE_S, PAUSE_S]
    assert report['counts']['no_data'] == 3
