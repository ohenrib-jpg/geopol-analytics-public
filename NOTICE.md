# NOTICE — composants et données de tiers

Le code de GEOPOL Analytics est publié sous la licence « code visible, droits réservés » du fichier
[LICENSE](LICENSE). Ce dépôt contient aussi des composants et des extraits de données qui ne sont pas de son auteur :
ils restent soumis aux conditions de leurs auteurs et producteurs, que la licence du projet ne remplace pas.

*English summary: the project's own code is source-available with all rights reserved (see LICENSE). The third-party
components and data excerpts listed below keep their own licences and terms.*

## Composants embarqués

| Composant | Emplacement | Licence | Texte |
|---|---|---|---|
| IBM Plex Mono (police), © 2017 IBM Corp. | `static/fonts/`, `docs/assets/fonts/` | SIL Open Font License 1.1 | `OFL-IBM-Plex-Mono.txt` |
| Space Grotesk (police), © 2020 The Space Grotesk Project Authors | `static/fonts/`, `docs/assets/fonts/` | SIL Open Font License 1.1 | `OFL-Space-Grotesk.txt` |
| protomaps-leaflet (cartographie), © 2021-2024 Protomaps LLC | `static/js/lib/protomaps-leaflet.js` | BSD 3-Clause | `static/js/lib/protomaps-leaflet.LICENSE` |

Les autres bibliothèques de l'interface (Leaflet, Chart.js, three.js, globe.gl, 3d-force-graph, Lightweight Charts,
Font Awesome, Bootstrap, GSAP, SheetJS, marked, jsPDF, d3-sankey, Tailwind) sont chargées depuis leur CDN au moment de
l'affichage : elles ne sont pas redistribuées ici. Les dépendances Python sont listées dans `requirements.txt` et
s'installent depuis PyPI.

## Extraits de données de tiers

Ces fichiers servent de références ou de relevés réels pour les tests ; la plupart portent dans leur nom la date de
leur relevé.

| Fichiers | Producteur | Conditions |
|---|---|---|
| `tools/wikidata_*.csv` | Wikidata | CC0 1.0 |
| `tools/cldr_ru_territories_49.0.0.csv` | Unicode CLDR 49 | Unicode License v3 |
| `Flask/modules/archive/tests/fixtures/owid_political_regime_*.csv` | Our World in Data (d'après V-Dem) | CC BY 4.0, source à citer |
| `Flask/modules/economic/tests/fixtures/bls_*`, `fred_us_cpi_components_*`, `Flask/modules/economic/data/bls_ce_quintiles.json` | U.S. Bureau of Labor Statistics (en partie par FRED, Federal Reserve Bank of St. Louis) | domaine public (œuvre du gouvernement fédéral américain) |
| `Flask/modules/relations/tests/fixtures/ofac_recent_actions_page.html` | U.S. Department of the Treasury (OFAC) | domaine public (œuvre du gouvernement fédéral américain) |
| `Flask/modules/relations/tests/fixtures/federal_register_sample.json` | U.S. Federal Register | domaine public (œuvre du gouvernement fédéral américain) |
| `Flask/modules/economic/tests/fixtures/eurostat_*`, `Flask/modules/economic/data/eurostat_household_budget.json` | Eurostat | réutilisation autorisée avec mention de la source |
| `Flask/modules/relations/tests/fixtures/gdelt_*`, `Flask/fluxStrategiques/tests/fixtures/gdelt_*` | The GDELT Project | conditions du producteur, source à citer |
| `Flask/modules/relations/tests/fixtures/eu_sanctions_map_sample.json` | Union européenne (EU Sanctions Map) | conditions du producteur |
| `Flask/modules/economic/tests/fixtures/cellar_*.xhtml.gz`, `access2markets_news_*.html` | Union européenne (EUR-Lex, Access2Markets) | réutilisation autorisée avec mention de la source |
| `Flask/modules/relations/tests/fixtures/uk_sanctions_sample.xml` | gouvernement du Royaume-Uni (liste des sanctions) | conditions du producteur |
| `Flask/modules/relations/tests/fixtures/canada_sema_sample.xml` | gouvernement du Canada (sanctions, SEMA) | conditions du producteur |
| `Flask/modules/relations/tests/fixtures/un_*.pdf`, `un_texts.json.gz` | Organisation des Nations unies (documents du Conseil de sécurité) | conditions du producteur |
| `Flask/modules/game_theory/tests/fixtures/advisories_*.json` | ministères des Affaires étrangères (FR, DE, CA, US, UK, NL) | conditions de chaque ministère |
| `static/js/tests/fixtures/firms_*.json` | NASA FIRMS | conditions du producteur, source à citer |
| `Flask/fluxStrategiques/materials/gics_reference_us.json` | classement sectoriel GICS® tel que publié par l'émetteur du fonds | GICS® est une marque de MSCI et S&P |

Les sources que le système interroge en fonctionnement sont décrites, une à une, dans la méthodologie publique
([docs/methodology.html](docs/methodology.html), section *Multi-Source Collection*).

## Fichiers retirés du dépôt public

Ces fichiers existent dans le dépôt de développement mais ne sont pas redistribués :

| Fichier | Raison |
|---|---|
| Positions de fonds du 05/11/2026 : iShares (IVV, ISF, EXS1, 3115), SPDR (SPY, DIA), VanEck (REMX) | fichiers d'émetteurs, conditions d'utilisation de leurs sites |
| Fiche mensuelle Hang Seng Indexes du 30/09/2026 | document d'émetteur, conditions d'utilisation de son site |
| `static/academy/theme.mp3`, `static/academy/bg-loop.mp4` | provenance non documentée dans le dépôt |
| `DS_Agent/memory.json` | inventaire de fichiers d'un poste de travail, régénéré par `DS_Agent/scanner.py` |

Les tests qui lisent un de ces fichiers sont **sautés avec un message explicite** quand le fichier manque
(`pytest -rs` les liste) ; ils ne sont ni affaiblis ni réécrits.

## Identifiants

Le dépôt ne contient aucune clé ni aucun identifiant : le système les lit dans des variables d'environnement
(fichier `.env` du serveur, non publié).
