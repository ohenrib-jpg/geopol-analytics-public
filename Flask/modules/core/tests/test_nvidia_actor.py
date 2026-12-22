"""
Nvidia dans la table des acteurs (décision de l'auteur du 08/11/2026, addendum 98) : utilisatrice finale du silicium et
de l'hafnium, par les puces que ses fonderies gravent hors des États-Unis (10-K de l'exercice clos le 25/01/2026), sans
pays de production établi. Avant : absente de la table, 6,9 % du S&P 500 (fichier d'IVV du 05/11/2026) sans sens.

Le graphe est une doublure : il prouve la logique, pas les directions réelles (contrôle sur le serveur : la direction
de NVDA et son explication dans omega:directions).
"""

from pathlib import Path

import pytest
# Dépôt public : les fichiers d'émetteurs ne sont pas redistribuables et ne sont pas fournis (voir NOTICE.md)
import pytest as _pytest
if not (__import__('pathlib').Path(__file__).parent / 'fixtures' / 'ishares_ivv_holdings_2026-11-05.csv').exists():
    _pytest.skip("fichier d'émetteur (iShares) non redistribuable, absent du dépôt public", allow_module_level=True)


from Flask.fluxStrategiques.materials.actors_criticality import ACTORS_CRITICALITY
from Flask.lib import fund_holdings as F
from Flask.lib import omega_directions as D

IVV = F.parse_ishares((Path(__file__).parent / 'fixtures' / 'ishares_ivv_holdings_2026-11-05.csv').read_bytes())
NVDA = {'NVDA': {'class': 'strategic_stock', 'tickers': ['NVDA']}}


def _graph():
    nodes = [{'id': 'evt_cut', 'type': 'event', 'label': 'Route coupée', 'delta': 0.9},
             {'id': 'flux_SILICON_EU27', 'type': 'logistics', 'label': 'SILICON (EU27)', 'delta': 0.9},
             {'id': 'appro_US_flux_SILICON_EU27', 'type': 'logistics', 'label': 'SILICON, approvisionnement US',
              'delta': 0.9}]
    links = [{'source': 'evt_cut', 'target': 'flux_SILICON_EU27', 'type': 'event_logistics', 'weight': 0.8},
             {'source': 'evt_cut', 'target': 'appro_US_flux_SILICON_EU27', 'type': 'event_logistics', 'weight': 0.8}]
    return {'nodes': nodes, 'links': links}


def test_nvidia_reads_silicon_as_a_cost_through_the_world_price_only():
    out = D.compute_directions(_graph(), NVDA)['assets']['NVDA']
    paths = [e['path'] for e in out['intelligence']['explanation']]
    assert any(p.startswith('Coût SILICON (end_user)') for p in paths) and out['score'] < 0
    # Ses fonderies sont hors des États-Unis : l'approvisionnement américain ne la touche pas (avant : rien du tout)
    assert not any('US)' in p or 'approvisionnement US' in p for p in paths)


def test_nvidia_carries_its_weight_in_the_sp500_and_leaves_the_sector_width():
    bk = F.basket(IVV)
    nvda = next(h['weight'] for h in IVV['holdings'] if h['ticker'] == 'NVDA') / 100
    signed = {(m, r): w for m, r, _c, w in bk['positions'] if w == pytest.approx(nvda)}
    assert ('SILICON', 'end_user') in signed and ('HAFNIUM', 'end_user') in signed
    # Nvidia sort de la largeur du silicium : largeur + sociétés inscrites pour le silicium = poids de ses secteurs
    from Flask.fluxStrategiques.materials.chain_sectors_gics import material_gics
    sectors = material_gics('SILICON')
    total = sum(h['weight'] for h in IVV['holdings'] if h['sector'] in sectors) / 100
    silicon = [w for m, _r, _c, w in bk['positions'] if m == 'SILICON']
    assert any(w == pytest.approx(nvda) for w in silicon)
    assert bk['sector_width']['SILICON'] + sum(silicon) == pytest.approx(total, abs=1e-4)


def test_foundries_transform_silicon():
    foundries = [a['role'] for a in ACTORS_CRITICALITY['SILICON'] if a.get('ticker_yf') in ('TSM', 'GFS')]
    assert foundries == ['transformer', 'transformer']                 # TSMC, GlobalFoundries
