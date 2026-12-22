"""
ICR des États-Unis : les sous-indices de l'IPC sont demandés à FRED sous des identifiants que FRED publie.

Constat sur le serveur (17/10/2026) : la composante « logement » de l'ICR américain était toujours absente (6/7
composantes), parce que FRED ne connaît pas `CUSR0000SAH` (nom du BLS) ; FRED publie cette série sous `CPIHOSSL`.
Le logement pèse 40 % de l'IPC agrégé : son absence déformait aussi l'IPC officiel recalculé.

Données : réponses réelles de FRED (fredgraph.csv) du 17/10/2026 ; `null` = page d'erreur, série inconnue.
"""

import json
from pathlib import Path

from Flask.modules.economic.connectors.fred import FREDConnector

FIXTURE = json.loads((Path(__file__).parent / 'fixtures' / 'fred_us_cpi_components_2025-09_2026-09.json')
                     .read_text(encoding='utf-8'))['series']


def test_every_requested_cpi_component_is_published_by_fred():
    requested = FREDConnector.SERIES_GROUPS['cpi_components']
    unknown = [sid for sid in requested if not (FIXTURE.get(sid) or {})]
    assert unknown == []


def test_the_icr_reads_the_series_that_are_downloaded_and_covers_housing():
    from Flask.modules.economic.connectors.fred import US_CPI_COMPONENTS
    assert list(US_CPI_COMPONENTS) == FREDConnector.SERIES_GROUPS['cpi_components']
    assert set(US_CPI_COMPONENTS.values()) == {'housing', 'food', 'energy', 'transport', 'health', 'digital', 'misc'}
    housing = FIXTURE[next(sid for sid, comp in US_CPI_COMPONENTS.items() if comp == 'housing')]
    assert housing['2026-09-01'] is not None and housing['2025-09-01'] is not None   # glissement annuel calculable
    assert housing['2025-10-01'] is None            # octobre 2025 non publié : absence réelle, non comblée
