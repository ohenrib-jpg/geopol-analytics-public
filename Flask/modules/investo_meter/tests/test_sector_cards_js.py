"""
Cartes « secteurs » de l'Investo-Meter (`renderSectorCards`) : un secteur sans indice de tension affiche « — » (addendum 132).

Avant : pour un secteur hors heatmap (finance, immobilier, télécoms, consommation, industrie, tech), la carte fabriquait
un indice 50 + 5 × variation moyenne des actifs sur 7 jours, borné à [0, 100], et l'affichait sous le nom « tension
moy. » ; sans actif, elle affichait 0. Un secteur de la heatmap sans aucun pays renseigné affichait aussi 0.

Le code testé est celui du script (la fonction et ses aides sont extraites de `static/js/investo_meter.js` et exécutées
par node) ; les données sont des doublures : le test prouve le rendu, pas l'affichage réel dans un navigateur.
"""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
SCRIPT = ROOT / 'static' / 'js' / 'investo_meter.js'
FUNCTIONS = ('renderSectorCards', 'riskColor', 'escH', 'tagHTML', 'cssAlpha', 'deltaHTML', 'sparkSVG', 't')


def _function(js: str, name: str) -> str:
    """Source d'une fonction de premier niveau du script : de sa déclaration à la première accolade fermante en colonne 0."""
    start = js.index(f'\nfunction {name}(') + 1
    end = js.index('\n}\n', start) + 2
    return js[start:end]


def _cards(sectors, heatmap, assets, enriched=False):
    js = SCRIPT.read_text(encoding='utf-8')
    heat = dict(heatmap, _enriched=enriched)
    program = '\n'.join([
        "var window = {}; var document = {};",
        f"var INV_SECTORS = {json.dumps(sectors)};",
        "var INV_COUNTRIES = [{code: 'FR'}, {code: 'DE'}, {code: 'US'}];",
        f"var INV_HEATMAP = {json.dumps(heat)};",
        f"var INV_ASSETS = {json.dumps(assets)};",
        "var INV_WEAK_SIGNALS = [];",
        f"var state = {{filters: {{sectors: {json.dumps([s['id'] for s in sectors])}}}}};",
        *(_function(js, f) for f in FUNCTIONS),
        "var html = renderSectorCards();",
        "var out = []; var re = /font-size:22px[^>]*>([^<]*)<\\/span><span[^>]*>([^<]*)<\\/span>/g, m;",
        "while ((m = re.exec(html))) out.push([m[1], m[2]]);",
        "console.log(JSON.stringify(out));",
    ])
    done = subprocess.run(['node', '-'], input=program, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


FINANCE = {'id': 'finance', 'label': 'Finance', 'short': 'FIN', 'color': '#f59e0b', 'heatmap': False}
ENERGY = {'id': 'energy', 'label': 'Énergie', 'short': 'ENRG', 'color': '#fa0'}

node = pytest.mark.skipif(not shutil.which('node'), reason='node absent')


@node
def test_a_sector_outside_the_heatmap_has_no_tension_index():
    # deux actifs de la finance à +4 % et +8 % sur 7 jours : l'ancien script affichait 80 (50 + 5 × 6) « tension moy. »
    assets = [{'ticker': 'XLF', 'sector': 'finance', 'chg7d': 4.0}, {'ticker': 'JPM', 'sector': 'finance', 'chg7d': 8.0}]
    assert _cards([FINANCE], {}, assets) == [['—', 'non mesuré']]


@node
def test_a_sector_without_any_measured_country_shows_a_dash_not_zero():
    assert _cards([ENERGY], {'FR': {}, 'DE': {}}, []) == [['—', 'non mesuré']]                # l'ancien script : « 0 »


@node
def test_a_measured_sector_averages_its_countries_and_says_its_values_are_structural():
    # (40 + 60) / 2 = 50 ; le pays sans valeur ne compte pas
    assert _cards([ENERGY], {'FR': {'energy': 40}, 'DE': {'energy': 60}, 'US': {}}, []) == [['50', 'tension moy. ⚠']]
    assert _cards([ENERGY], {'FR': {'energy': 40}, 'DE': {'energy': 60}}, [], enriched=True) == [['50', 'tension moy.']]


def test_the_card_no_longer_derives_an_index_from_asset_changes():
    js = SCRIPT.read_text(encoding='utf-8')
    cards = _function(js, 'renderSectorCards')
    assert not re.search(r'50\s*\+\s*avgChg', cards) and 'chg7d' not in cards
