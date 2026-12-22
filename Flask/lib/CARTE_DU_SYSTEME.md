# Carte du système

Générée par `python -m Flask.lib.system_map --write` (analyse statique du code) : ne pas modifier à la main. Recherche : `python -m Flask.lib.system_map --find "mots"`. Limites et méthode : docstring de `Flask/lib/system_map.py`. L'état réel des clés sur le serveur : `--server`.

- Routes HTTP : 1450
- Clés Redis : 531 (dont 147 motifs construits ; 27 lues sans écrivain dans le dépôt)
- Tables SQL : 146
- Tables de référence statiques : 384
- Connecteurs et clients : 115
- Tâches Celery : 239 ; planifiées : 218

## 1. Tables de référence statiques

| Nom | Entrées | Fichier | Module |
|---|---|---|---|
| `IMF_RELEVANT_CATEGORIES` | 13 | `Flask/archiviste_v4/clients/imf_elibrary_client.py:39` | Client IMF eLibrary pour l'Archiviste — catalogue Excel 27k+ publications. |
| `IMF_SEED_KEYWORDS` | 34 | `Flask/archiviste_v4/clients/imf_elibrary_client.py:76` | Client IMF eLibrary pour l'Archiviste — catalogue Excel 27k+ publications. |
| `JEL_CRISIS_CODES` | 30 | `Flask/archiviste_v4/clients/imf_elibrary_client.py:56` | Client IMF eLibrary pour l'Archiviste — catalogue Excel 27k+ publications. |
| `ASSET_CLASS_PATTERNS` | 5 | `Flask/archiviste_v4/core/document_ingester.py:78` | Phase I-1 : Ingestion des documents SOURCES/ dans l'Archiviste. |
| `BOYER_MECHANISM_PATTERNS` | 5 | `Flask/archiviste_v4/core/document_ingester.py:40` | Phase I-1 : Ingestion des documents SOURCES/ dans l'Archiviste. |
| `CRISIS_TYPE_PATTERNS` | 6 | `Flask/archiviste_v4/core/document_ingester.py:62` | Phase I-1 : Ingestion des documents SOURCES/ dans l'Archiviste. |
| `KEYWORD_LEXICON` | 5 | `Flask/archiviste_v4/core/document_ingester.py:16` | Phase I-1 : Ingestion des documents SOURCES/ dans l'Archiviste. |
| `PROVENANCE_FIELDS` | 5 | `Flask/archiviste_v4/core/document_ingester.py:428` | Phase I-1 : Ingestion des documents SOURCES/ dans l'Archiviste. |
| `SOURCE_DOCUMENT_MAP` | 10 | `Flask/archiviste_v4/core/document_ingester.py:94` | Phase I-1 : Ingestion des documents SOURCES/ dans l'Archiviste. |
| `ENGLISH_SOURCES` | 5 | `Flask/archiviste_v4/core/translation_utils.py:145` | Utilitaires de traduction pour les mots-clés |
| `FRENCH_TO_ENGLISH_KEYWORDS` | 107 | `Flask/archiviste_v4/core/translation_utils.py:8` | Utilitaires de traduction pour les mots-clés |
| `CYCLES` | 19 | `Flask/archiviste_v4/periods.py:42` | Périodes de l'Archiviste : les cycles séculaires de Peter Turchin. |
| `LEGACY_PERIODS` | 8 | `Flask/archiviste_v4/periods.py:98` | Périodes de l'Archiviste : les cycles séculaires de Peter Turchin. |
| `_PHASE_LABELS` | 6 | `Flask/archiviste_v4/periods.py:27` | Périodes de l'Archiviste : les cycles séculaires de Peter Turchin. |
| `_DAY_WORDS` | 29 | `Flask/article_dates.py:117` | Horodatage des articles et des publications : une seule règle pour la date de publication. |
| `_DELTA_DAYS` | 7 | `Flask/article_dates.py:149` | Horodatage des articles et des publications : une seule règle pour la date de publication. |
| `_NOW_WORDS` | 21 | `Flask/article_dates.py:111` | Horodatage des articles et des publications : une seule règle pour la date de publication. |
| `_ONE_WORDS` | 12 | `Flask/article_dates.py:135` | Horodatage des articles et des publications : une seule règle pour la date de publication. |
| `_TEXT_FIELDS` | 6 | `Flask/article_dates.py:46` | Horodatage des articles et des publications : une seule règle pour la date de publication. |
| `_TZ_ABBREVIATIONS` | 19 | `Flask/article_dates.py:151` | Horodatage des articles et des publications : une seule règle pour la date de publication. |
| `_UNIT_WORDS` | 7 | `Flask/article_dates.py:124` | Horodatage des articles et des publications : une seule règle pour la date de publication. |
| `_ZH_UNITS` | 14 | `Flask/article_dates.py:145` | Horodatage des articles et des publications : une seule règle pour la date de publication. |
| `LEGACY_SYMBOLS` | 5 | `Flask/economic/alert_pipeline.py:53` | Chaîne des alertes économiques : catalogue des indicateurs « alertables », lecture de leur valeur, évaluation |
| `OFFERED_CONDITIONS` | 5 | `Flask/economic/alert_pipeline.py:95` | Chaîne des alertes économiques : catalogue des indicateurs « alertables », lecture de leur valeur, évaluation |
| `TYPE_LABELS` | 5 | `Flask/economic/alert_pipeline.py:86` | Chaîne des alertes économiques : catalogue des indicateurs « alertables », lecture de leur valeur, évaluation |
| `_MARKET` | 36 | `Flask/economic/alert_pipeline.py:29` | Chaîne des alertes économiques : catalogue des indicateurs « alertables », lecture de leur valeur, évaluation |
| `_QUANT` | 15 | `Flask/economic/alert_pipeline.py:60` | Chaîne des alertes économiques : catalogue des indicateurs « alertables », lecture de leur valeur, évaluation |
| `AVAILABLE_FRANCE_INDICATORS` | 12 | `Flask/economic/services/france_service.py:17` | Service pour les indicateurs economiques de la France |
| `PRIORITY_MATERIALS` | 12 | `Flask/fluxStrategiques/alerts_generator.py:29` | FluxStrategiques - Generateur d'alertes automatique |
| `THRESHOLDS` | 7 | `Flask/fluxStrategiques/alerts_generator.py:36` | FluxStrategiques - Generateur d'alertes automatique |
| `GEOPOLITICAL_TENSION_MAP` | 6 | `Flask/fluxStrategiques/indicators/geopolitical_risk.py:433` | Geopolitical Risk Indicator - Risque géopolitique pays producteurs |
| `_ISO2_TO_COUNTRY_NAME` | 44 | `Flask/fluxStrategiques/indicators/geopolitical_risk.py:27` | Geopolitical Risk Indicator - Risque géopolitique pays producteurs |
| `VOLATILITY_LEVEL_MAP` | 5 | `Flask/fluxStrategiques/indicators/price_volatility.py:415` | Price Volatility Indicator - Volatilité des prix et risque financier |
| `COUNTRY_TO_MATERIALS` | 23 | `Flask/fluxStrategiques/intelligence_crossover.py:27` | FluxStrategiques — Intelligence croisee (Phase 3) |
| `ACTORS_CRITICALITY` | 28 | `Flask/fluxStrategiques/materials/actors_criticality.py:19` | ACTORS_CRITICALITY — Industrial actors per strategic material. |
| `CHAIN_SECTOR_GICS` | 55 | `Flask/fluxStrategiques/materials/chain_sectors_gics.py:23` | Secteurs des chaînes de dépendance (`DEPENDENCY_CHAINS`, champ `sectors`) → secteurs GICS des fichiers de positions des |
| `GERMAN_SECTORS` | 11 | `Flask/fluxStrategiques/materials/chain_sectors_gics.py:54` | Secteurs des chaînes de dépendance (`DEPENDENCY_CHAINS`, champ `sectors`) → secteurs GICS des fichiers de positions des |
| `HSICS_SECTORS` | 12 | `Flask/fluxStrategiques/materials/chain_sectors_gics.py:64` | Secteurs des chaînes de dépendance (`DEPENDENCY_CHAINS`, champ `sectors`) → secteurs GICS des fichiers de positions des |
| `DEPENDENCY_CHAINS` | 28 | `Flask/fluxStrategiques/materials/dependency_chains.py:23` | Dependency chains model for strategic materials. |
| `REGION_DESCRIPTIONS` | 5 | `Flask/fluxStrategiques/materials/region_scores.py:19` | Scores régionaux différenciés pour les matériaux stratégiques. |
| `REGION_SCORES` | 14 | `Flask/fluxStrategiques/materials/region_scores.py:31` | Scores régionaux différenciés pour les matériaux stratégiques. |
| `MAGNITUDE_SCALE` | 7 | `Flask/geopol_data/earthquake_integration.py:47` | Intégration USGS Earthquake pour la couche sismique sur la carte |
| `MAGNITUDE_SIZE_SCALE` | 6 | `Flask/geopol_data/earthquake_integration.py:58` | Intégration USGS Earthquake pour la couche sismique sur la carte |
| `_NUCLEAR_KEYWORDS` | 12 | `Flask/lib/alerts/alert_evaluator.py:25` | Alert Evaluator — EMMA Intelligence Platform |
| `ENGAGEMENTS` | 13 | `Flask/lib/blocs.py:182` | Blocs transnationaux et appartenances datées (décision de l'auteur du 29/10/2026). |
| `SEED_BLOCS` | 20 | `Flask/lib/blocs.py:82` | Blocs transnationaux et appartenances datées (décision de l'auteur du 29/10/2026). |
| `DEAD_KEYS` | 7 | `Flask/lib/data_catalog.py:207` | Catalogue commun des sources Redis (S3b, 15 octobre 2026). |
| `SOURCES` | 86 | `Flask/lib/data_catalog.py:63` | Catalogue commun des sources Redis (S3b, 15 octobre 2026). |
| `_TS_FIELDS` | 8 | `Flask/lib/data_catalog.py:292` | Catalogue commun des sources Redis (S3b, 15 octobre 2026). |
| `HOSTING_HOSTS` | 7 | `Flask/lib/emitter.py:39` | Émetteur d'un article : pays de son domaine et langue mesurée de son texte (décision de l'auteur du 28/10/2026). |
| `VANITY_TLDS` | 18 | `Flask/lib/emitter.py:34` | Émetteur d'un article : pays de son domaine et langue mesurée de son texte (décision de l'auteur du 28/10/2026). |
| `SECTORS` | 8 | `Flask/lib/facteur_z.py:23` | Lecteur unique du Facteur Z sectoriel de l'Investo-Meter (S3b, I-1, 15 octobre 2026). |
| `COLUMNS` | 10 | `Flask/lib/feed_countries.py:41` | Pays déclaré des flux RSS : état, liste proposée à valider, application de la liste validée (décision de l'auteur du |
| `FUNDS` | 6 | `Flask/lib/fund_holdings.py:32` | Composition réelle des fonds (décision de l'auteur du 07/11/2026, addendum 95) : un fonds de matériaux est un panier |
| `_EXCHANGES` | 13 | `Flask/lib/fund_holdings.py:62` | Composition réelle des fonds (décision de l'auteur du 07/11/2026, addendum 95) : un fonds de matériaux est un panier |
| `_ISHARES_PLACES` | 7 | `Flask/lib/fund_holdings.py:124` | Composition réelle des fonds (décision de l'auteur du 07/11/2026, addendum 95) : un fonds de matériaux est un panier |
| `_MONTHS` | 16 | `Flask/lib/fund_holdings.py:121` | Composition réelle des fonds (décision de l'auteur du 07/11/2026, addendum 95) : un fonds de matériaux est un panier |
| `ALIASES` | 462 | `Flask/lib/omega_aliases.py:30` | OMEGA Aliases — Dictionnaire sémantique centralisé |
| `_ASSET_CROPS` | 8 | `Flask/lib/omega_directions.py:134` | Appreciations directionnelles OMEGA — le sens que le moteur d'intelligence donne a |
| `_ASSET_MATERIALS` | 6 | `Flask/lib/omega_directions.py:156` | Appreciations directionnelles OMEGA — le sens que le moteur d'intelligence donne a |
| `_BREADTH_INDEX` | 7 | `Flask/lib/omega_directions.py:517` | Appreciations directionnelles OMEGA — le sens que le moteur d'intelligence donne a |
| `_CEILING_ZONES` | 5 | `Flask/lib/omega_directions.py:500` | Appreciations directionnelles OMEGA — le sens que le moteur d'intelligence donne a |
| `_CONCENTRATION_FRAGILITY` | 6 | `Flask/lib/omega_directions.py:515` | Appreciations directionnelles OMEGA — le sens que le moteur d'intelligence donne a |
| `_EQUITY_CLASSES` | 6 | `Flask/lib/omega_directions.py:141` | Appreciations directionnelles OMEGA — le sens que le moteur d'intelligence donne a |
| `_EU27` | 27 | `Flask/lib/omega_directions.py:178` | Appreciations directionnelles OMEGA — le sens que le moteur d'intelligence donne a |
| `_EU_COUNTRIES` | 46 | `Flask/lib/omega_directions.py:501` | Appreciations directionnelles OMEGA — le sens que le moteur d'intelligence donne a |
| `_FERTILIZER_PRODUCERS` | 6 | `Flask/lib/omega_directions.py:136` | Appreciations directionnelles OMEGA — le sens que le moteur d'intelligence donne a |
| `_PRODUCER_COUNTRY` | 6 | `Flask/lib/omega_directions.py:139` | Appreciations directionnelles OMEGA — le sens que le moteur d'intelligence donne a |
| `_REFUGE_FLIGHT` | 6 | `Flask/lib/omega_directions.py:399` | Appreciations directionnelles OMEGA — le sens que le moteur d'intelligence donne a |
| `_SAFE_HAVEN_POLARITY` | 5 | `Flask/lib/omega_directions.py:143` | Appreciations directionnelles OMEGA — le sens que le moteur d'intelligence donne a |
| `_STRUCTURAL_SIGNS` | 14 | `Flask/lib/omega_directions.py:89` | Appreciations directionnelles OMEGA — le sens que le moteur d'intelligence donne a |
| `COUNT_METRICS` | 19 | `Flask/lib/omega_engine.py:49` | Omega Engine — GEOPOL / EMMA Intelligence Platform |
| `DETECTOR_TO_OMEGA_REGIME` | 5 | `Flask/lib/omega_engine.py:283` | Omega Engine — GEOPOL / EMMA Intelligence Platform |
| `DOMAIN_METRICS` | 7 | `Flask/lib/omega_engine.py:88` | Omega Engine — GEOPOL / EMMA Intelligence Platform |
| `NUMERIC_METRICS` | 13 | `Flask/lib/omega_engine.py:30` | Omega Engine — GEOPOL / EMMA Intelligence Platform |
| `RISK_KEYS` | 13 | `Flask/lib/omega_engine.py:79` | Omega Engine — GEOPOL / EMMA Intelligence Platform |
| `_METRIC_ANALOGUE_TERMS_FR` | 19 | `Flask/lib/omega_engine.py:823` | Omega Engine — GEOPOL / EMMA Intelligence Platform |
| `_METRIC_TO_ARCHIVISTE` | 19 | `Flask/lib/omega_engine.py:795` | Omega Engine — GEOPOL / EMMA Intelligence Platform |
| `_RISK_CONFIRMATION_KEYS` | 9 | `Flask/lib/omega_engine.py:1456` | Omega Engine — GEOPOL / EMMA Intelligence Platform |
| `EXPORT_MATERIAL_NAMES` | 23 | `Flask/lib/omega_graph.py:1109` | Toile OMEGA — Graph Builder |
| `GEO_EVENT_TYPES` | 7 | `Flask/lib/omega_graph.py:451` | Toile OMEGA — Graph Builder |
| `NODE_TYPES` | 8 | `Flask/lib/omega_graph.py:26` | Toile OMEGA — Graph Builder |
| `_ANCHOR_NODES` | 5 | `Flask/lib/omega_graph.py:78` | Toile OMEGA — Graph Builder |
| `_EVENT_BLURBS` | 8 | `Flask/lib/omega_graph.py:38` | Toile OMEGA — Graph Builder |
| `_METRIC_DOMAINS` | 27 | `Flask/lib/omega_graph.py:63` | Toile OMEGA — Graph Builder |
| `_METRIC_LABELS` | 18 | `Flask/lib/omega_graph.py:53` | Toile OMEGA — Graph Builder |
| `_NODE_SOURCES` | 21 | `Flask/lib/omega_graph.py:1254` | Toile OMEGA — Graph Builder |
| `_SECTOR_LABELS_FR` | 12 | `Flask/lib/omega_graph.py:1352` | Toile OMEGA — Graph Builder |
| `_SERIES_ANCHORS` | 12 | `Flask/lib/omega_graph.py:1404` | Toile OMEGA — Graph Builder |
| `_SERIES_NODE_TYPES` | 5 | `Flask/lib/omega_graph.py:1403` | Toile OMEGA — Graph Builder |
| `_TERM_EQUIVALENTS` | 75 | `Flask/lib/omega_graph.py:149` | Toile OMEGA — Graph Builder |
| `AMBIGUOUS` | 14 | `Flask/lib/omega_zones.py:363` | Zones du graphe OMEGA (O2, audit OMEGA du 22/10/2026) : où se produit un événement, quels détroits sa zone borde, et |
| `CHOKEPOINT_ZONES` | 5 | `Flask/lib/omega_zones.py:56` | Zones du graphe OMEGA (O2, audit OMEGA du 22/10/2026) : où se produit un événement, quels détroits sa zone borde, et |
| `CITY_COUNTRIES` | 82 | `Flask/lib/omega_zones.py:308` | Zones du graphe OMEGA (O2, audit OMEGA du 22/10/2026) : où se produit un événement, quels détroits sa zone borde, et |
| `COMPOUNDS` | 44 | `Flask/lib/omega_zones.py:390` | Zones du graphe OMEGA (O2, audit OMEGA du 22/10/2026) : où se produit un événement, quels détroits sa zone borde, et |
| `DEMONYMS` | 85 | `Flask/lib/omega_zones.py:323` | Zones du graphe OMEGA (O2, audit OMEGA du 22/10/2026) : où se produit un événement, quels détroits sa zone borde, et |
| `EMITTER_LANGUAGES` | 6 | `Flask/lib/omega_zones.py:387` | Zones du graphe OMEGA (O2, audit OMEGA du 22/10/2026) : où se produit un événement, quels détroits sa zone borde, et |
| `EXTRA_NAMES` | 86 | `Flask/lib/omega_zones.py:67` | Zones du graphe OMEGA (O2, audit OMEGA du 22/10/2026) : où se produit un événement, quels détroits sa zone borde, et |
| `LANGUAGE_NEXT` | 9 | `Flask/lib/omega_zones.py:416` | Zones du graphe OMEGA (O2, audit OMEGA du 22/10/2026) : où se produit un événement, quels détroits sa zone borde, et |
| `PLACE_COUNTRIES` | 51 | `Flask/lib/omega_zones.py:281` | Zones du graphe OMEGA (O2, audit OMEGA du 22/10/2026) : où se produit un événement, quels détroits sa zone borde, et |
| `THEATRES` | 15 | `Flask/lib/omega_zones.py:24` | Zones du graphe OMEGA (O2, audit OMEGA du 22/10/2026) : où se produit un événement, quels détroits sa zone borde, et |
| `US_STATES` | 60 | `Flask/lib/omega_zones.py:354` | Zones du graphe OMEGA (O2, audit OMEGA du 22/10/2026) : où se produit un événement, quels détroits sa zone borde, et |
| `WORLD_VARIANTS` | 17 | `Flask/lib/omega_zones.py:108` | Zones du graphe OMEGA (O2, audit OMEGA du 22/10/2026) : où se produit un événement, quels détroits sa zone borde, et |
| `_GLOBAL_NAMES` | 5 | `Flask/lib/omega_zones.py:64` | Zones du graphe OMEGA (O2, audit OMEGA du 22/10/2026) : où se produit un événement, quels détroits sa zone borde, et |
| `_OVERSEAS_POSTCODES` | 12 | `Flask/lib/omega_zones.py:494` | Zones du graphe OMEGA (O2, audit OMEGA du 22/10/2026) : où se produit un événement, quels détroits sa zone borde, et |
| `UNTOUCHED` | 5 | `Flask/lib/port_mask_marking.py:74` | Décision Q25 de l'auteur (10/12/2026) : les occupations des ports publiées sous les masques d'eau que le contrôle contre |
| `CONNECTOR_BUDGETS` | 8 | `Flask/lib/quota_tracker.py:36` | QuotaBudgetTracker — EMMA Intelligence Platform |
| `_TTL_SCALE` | 5 | `Flask/lib/quota_tracker.py:50` | QuotaBudgetTracker — EMMA Intelligence Platform |
| `ARMED_NOUNS` | 22 | `Flask/lib/russian.py:75` | Un titre russe décline ses noms : « удары по Киеву », « войне на Украине », « российские войска ». Les noms de pays, de |
| `ATTACK_NOUNS` | 7 | `Flask/lib/russian.py:69` | Un titre russe décline ses noms : « удары по Киеву », « войне на Украине », « российские войска ». Les noms de pays, de |
| `ATTACK_VERBS` | 7 | `Flask/lib/russian.py:70` | Un titre russe décline ses noms : « удары по Киеву », « войне на Украине », « российские войска ». Les noms de pays, de |
| `_OPENING_QUOTES` | 5 | `Flask/lib/russian.py:117` | Un titre russe décline ses noms : « удары по Киеву », « войне на Украине », « российские войска ». Les noms de pays, de |
| `RU_AMBIGUOUS` | 18 | `Flask/lib/russian_places.py:8970` | Lieux russes en formes de base (addendum 115) : clé -> (genre, pays ou lieu canonique, priorité, minuscule |
| `RU_ISO` | 7646 | `Flask/lib/russian_places.py:8991` | Lieux russes en formes de base (addendum 115) : clé -> (genre, pays ou lieu canonique, priorité, minuscule |
| `RU_PLACES` | 8944 | `Flask/lib/russian_places.py:10` | Lieux russes en formes de base (addendum 115) : clé -> (genre, pays ou lieu canonique, priorité, minuscule |
| `RU_SHARED` | 6 | `Flask/lib/russian_places.py:8958` | Lieux russes en formes de base (addendum 115) : clé -> (genre, pays ou lieu canonique, priorité, minuscule |
| `MARKERS` | 20 | `Flask/lib/sovereignty.py:122` | Territoires et souveraineté (décisions de l'auteur du 29/11/2026, addendum 122). |
| `TERRITORIES` | 51 | `Flask/lib/sovereignty.py:30` | Territoires et souveraineté (décisions de l'auteur du 29/11/2026, addendum 122). |
| `_MARKER_ALIASES` | 22 | `Flask/lib/sovereignty.py:198` | Territoires et souveraineté (décisions de l'auteur du 29/11/2026, addendum 122). |
| `MODULES_VITRINE` | 17 | `Flask/module_registry.py:17` | Registre des modules vitrine de GEOPOL Analytics. |
| `CLOSES` | 16 | `Flask/modules/archive/conflict_channels_study.py:46` | Le poids conflit → marchés d'OMEGA (0,75), mesuré par canaux (audit, addendum 111). |
| `COUNTRY_FX` | 9 | `Flask/modules/archive/conflict_channels_study.py:67` | Le poids conflit → marchés d'OMEGA (0,75), mesuré par canaux (audit, addendum 111). |
| `GLOBAL_CHANNELS` | 8 | `Flask/modules/archive/conflict_channels_study.py:56` | Le poids conflit → marchés d'OMEGA (0,75), mesuré par canaux (audit, addendum 111). |
| `WARS` | 16 | `Flask/modules/archive/conflict_channels_study.py:82` | Le poids conflit → marchés d'OMEGA (0,75), mesuré par canaux (audit, addendum 111). |
| `EVENTS` | 22 | `Flask/modules/archive/event_study.py:45` | Étude d'événements : la défense américaine face aux crises politiques américaines (audit, addendum 85). |
| `PRESS_TYPES` | 8 | `Flask/modules/archive/global_stories_effect.py:29` | Effet passé des histoires « Global » (audit, addendum 110 : « l'effet passé n'est pas mesuré »). Lecture seule. |
| `EVENTS` | 188 | `Flask/modules/archive/multibloc_events.py:42` | Événements de l'étude multi-blocs, recopiés du protocole fixé le 11/11/2026 (addendum 103, |
| `COUNTRY_TZ` | 16 | `Flask/modules/archive/multibloc_study.py:63` | Étude d'événements multi-blocs : crises politiques intérieures, défiance, crises interétatiques (audit, addendum 103). |
| `HDX_NAMES` | 8 | `Flask/modules/archive/multibloc_study.py:444` | Étude d'événements multi-blocs : crises politiques intérieures, défiance, crises interétatiques (audit, addendum 103). |
| `MARKETS` | 14 | `Flask/modules/archive/multibloc_study.py:46` | Étude d'événements multi-blocs : crises politiques intérieures, défiance, crises interétatiques (audit, addendum 103). |
| `FIELDS` | 6 | `Flask/modules/archive/prices.py:49` | Enregistreur de prix quotidiens : cours journaliers (ouverture, plus haut, plus bas, clôture, clôture ajustée, volume) des actifs |
| `_FAMILY_BY_CLASS` | 12 | `Flask/modules/archive/prices.py:160` | Enregistreur de prix quotidiens : cours journaliers (ouverture, plus haut, plus bas, clôture, clôture ajustée, volume) des actifs |
| `_FREIGHT_BASKETS` | 15 | `Flask/modules/archive/prices.py:63` | Enregistreur de prix quotidiens : cours journaliers (ouverture, plus haut, plus bas, clôture, clôture ajustée, volume) des actifs |
| `REDIS_SERIES` | 18 | `Flask/modules/archive/sources.py:38` | Registre déclaratif des séries volatiles à archiver. L'archiveur lit ces sources telles qu'elles sont ; aucun producteur n'est |
| `TS_FIELDS` | 5 | `Flask/modules/archive/sources.py:28` | Registre déclaratif des séries volatiles à archiver. L'archiveur lit ces sources telles qu'elles sont ; aucun producteur n'est |
| `REGISTER_FIELDS` | 10 | `Flask/modules/archive/war_channels_prospective.py:71` | Grandes guerres et canaux mondiaux : test prospectif (protocole `archive/protocols/war_channels_prospective.md`, fixé le |
| `INFRASTRUCTURE` | 67 | `Flask/modules/archive/war_review.py:28` | Revue mensuelle du test prospectif des grandes guerres (`protocols/war_channels_prospective.md`, W2e) : les histoires de |
| `OPENING` | 34 | `Flask/modules/archive/war_review.py:48` | Revue mensuelle du test prospectif des grandes guerres (`protocols/war_channels_prospective.md`, W2e) : les histoires de |
| `STRAITS` | 16 | `Flask/modules/archive/war_review.py:41` | Revue mensuelle du test prospectif des grandes guerres (`protocols/war_channels_prospective.md`, W2e) : les histoires de |
| `MAP_LAYER_KEYS` | 17 | `Flask/modules/auth/map_profiles_service.py:28` | Profils de carte personnalisés d'un compte : un profil = un nom + l'ensemble des couches cochées. |
| `BRICS_MEMBERS` | 9 | `Flask/modules/economic/agri_flows.py:61` | Flux d'engrais par bloc (canal d'intrants d'OMEGA, PR B ; décisions de l'auteur du 24/10/2026). |
| `EU27_MEMBERS` | 27 | `Flask/modules/economic/agri_flows.py:55` | Flux d'engrais par bloc (canal d'intrants d'OMEGA, PR B ; décisions de l'auteur du 24/10/2026). |
| `US_FTA_PARTNERS` | 20 | `Flask/modules/economic/agri_flows.py:59` | Flux d'engrais par bloc (canal d'intrants d'OMEGA, PR B ; décisions de l'auteur du 24/10/2026). |
| `CROP_COUNTRIES` | 20 | `Flask/modules/economic/agri_inputs.py:60` | Intrants agricoles : engrais, gaz, carburants (canal d'intrants d'OMEGA, décision de l'auteur du 24/10/2026). |
| `IPAMPA_SERIES` | 5 | `Flask/modules/economic/agri_inputs.py:47` | Intrants agricoles : engrais, gaz, carburants (canal d'intrants d'OMEGA, décision de l'auteur du 24/10/2026). |
| `PINK_SHEET_COLUMNS` | 10 | `Flask/modules/economic/agri_inputs.py:39` | Intrants agricoles : engrais, gaz, carburants (canal d'intrants d'OMEGA, décision de l'auteur du 24/10/2026). |
| `PASSAGE_DIRECTIONS` | 12 | `Flask/modules/economic/ais_transit.py:51` | Volumes de transit AIS aux passages stratégiques (alimente le LSI, l'inertie |
| `YIELD_CEILINGS` | 5 | `Flask/modules/economic/bond_equity_divergence.py:31` | BondEquityDivergenceInterpreter — Detection de divergence obligations/actions. |
| `TEC_SERIES` | 9 | `Flask/modules/economic/connectors/bdf_webstat.py:22` | Connecteur Banque de France Webstat — API Opendatasoft. |
| `_BIS_COUNTRY` | 14 | `Flask/modules/economic/connectors/bis_connector.py:20` | BRI (BIS) Connector — Banque des Reglements Internationaux |
| `FUEL_TYPES` | 6 | `Flask/modules/economic/connectors/carburants_gouv.py:17` | Carburants Gouv Connector — Prix des carburants en France |
| `_ISO2_TO_ISO3` | 67 | `Flask/modules/economic/connectors/imf_connector.py:25` | FMI (IMF) Connector — Indicateurs macro-economiques internationaux |
| `_MONTH_ORDER` | 12 | `Flask/modules/economic/connectors/imf_connector.py:97` | FMI (IMF) Connector — Indicateurs macro-economiques internationaux |
| `G7RU_CODES` | 8 | `Flask/modules/economic/connectors/owid_energy.py:21` | OWID Energy Connector — Our World in Data |
| `ISO3_TO_ISO2` | 47 | `Flask/modules/economic/connectors/owid_energy.py:24` | OWID Energy Connector — Our World in Data |
| `PROFILE_FIELDS` | 44 | `Flask/modules/economic/connectors/owid_energy.py:40` | OWID Energy Connector — Our World in Data |
| `COUNTRIES` | 28 | `Flask/modules/economic/eu_acts.py:57` | Actes de l'UE lus par Cellar (Office des publications de l'Union européenne). |
| `_MONTHS` | 12 | `Flask/modules/economic/eu_acts.py:37` | Actes de l'UE lus par Cellar (Office des publications de l'Union européenne). |
| `CN_PRODUCTS` | 5 | `Flask/modules/economic/eu_measures.py:37` | Mesures datées tirées des actes de l'UE (canal d'intrants d'OMEGA), validées par exception. |
| `COMPONENT_SUBINDICES` | 7 | `Flask/modules/economic/household_budget.py:48` | Budget des ménages par niveau de revenu et par type de ménage (décisions de l'auteur du projet, 17/10/2026). |
| `CONSTRAINED` | 10 | `Flask/modules/economic/household_budget.py:59` | Budget des ménages par niveau de revenu et par type de ménage (décisions de l'auteur du projet, 17/10/2026). |
| `PROFILE_HOUSEHOLD` | 5 | `Flask/modules/economic/household_budget.py:45` | Budget des ménages par niveau de revenu et par type de ménage (décisions de l'auteur du projet, 17/10/2026). |
| `PROFILE_POSTS` | 7 | `Flask/modules/economic/household_budget.py:35` | Budget des ménages par niveau de revenu et par type de ménage (décisions de l'auteur du projet, 17/10/2026). |
| `QUINTILES` | 5 | `Flask/modules/economic/household_budget.py:30` | Budget des ménages par niveau de revenu et par type de ménage (décisions de l'auteur du projet, 17/10/2026). |
| `QUINTILE_LABELS` | 5 | `Flask/modules/economic/household_budget.py:31` | Budget des ménages par niveau de revenu et par type de ménage (décisions de l'auteur du projet, 17/10/2026). |
| `UNCOVERED_POSTS` | 5 | `Flask/modules/economic/household_budget.py:44` | Budget des ménages par niveau de revenu et par type de ménage (décisions de l'auteur du projet, 17/10/2026). |
| `US_CONSTRAINED` | 10 | `Flask/modules/economic/household_budget.py:265` | Budget des ménages par niveau de revenu et par type de ménage (décisions de l'auteur du projet, 17/10/2026). |
| `US_PRICE_SERIES` | 17 | `Flask/modules/economic/household_budget.py:285` | Budget des ménages par niveau de revenu et par type de ménage (décisions de l'auteur du projet, 17/10/2026). |
| `EU_MEMBERS` | 6 | `Flask/modules/economic/import_growth.py:31` | Croissance annuelle des importations de l'Union européenne par matière (signal « volumes COMTRADE » du dossier |
| `MATERIALS` | 11 | `Flask/modules/economic/import_growth.py:26` | Croissance annuelle des importations de l'Union européenne par matière (signal « volumes COMTRADE » du dossier |
| `CHOKEPOINTS` | 5 | `Flask/modules/economic/logistics_stress_index.py:74` | LogisticsStressIndex (LSI) -- Indicateur composite de stress logistique mondial. |
| `FX_TICKERS` | 5 | `Flask/modules/economic/logistics_stress_index.py:90` | LogisticsStressIndex (LSI) -- Indicateur composite de stress logistique mondial. |
| `LSI_LEVELS` | 5 | `Flask/modules/economic/logistics_stress_index.py:43` | LogisticsStressIndex (LSI) -- Indicateur composite de stress logistique mondial. |
| `TRADE_CORRIDORS` | 7 | `Flask/modules/economic/logistics_stress_index.py:56` | LogisticsStressIndex (LSI) -- Indicateur composite de stress logistique mondial. |
| `_ME_ORIGIN` | 8 | `Flask/modules/economic/logistics_stress_index.py:55` | LogisticsStressIndex (LSI) -- Indicateur composite de stress logistique mondial. |
| `COMPONENT_LABELS` | 7 | `Flask/modules/economic/real_cost_index.py:257` | Indice du Coût Réel (ICR) — Real Cost Index |
| `HOUSEHOLD_PROFILES` | 5 | `Flask/modules/economic/real_cost_index.py:198` | Indice du Coût Réel (ICR) — Real Cost Index |
| `EVENT_MARKERS` | 6 | `Flask/modules/economic/rss_logistics_bridge.py:182` | RSS Logistics Bridge — Pont RSS → LSI (Logistics Stress Index) |
| `PASSAGE_MARKERS` | 9 | `Flask/modules/economic/rss_logistics_bridge.py:116` | RSS Logistics Bridge — Pont RSS → LSI (Logistics Stress Index) |
| `PRODUCER_COUNTRIES` | 6 | `Flask/modules/economic/rss_logistics_bridge.py:310` | RSS Logistics Bridge — Pont RSS → LSI (Logistics Stress Index) |
| `REFINER_COUNTRIES` | 5 | `Flask/modules/economic/rss_logistics_bridge.py:344` | RSS Logistics Bridge — Pont RSS → LSI (Logistics Stress Index) |
| `PRIORITY_COUNTRIES` | 10 | `Flask/modules/economic/trade_alerts.py:30` | Alertes commerciales calibrées (audit du 14/10/2026, A06 ; décision du 15/10/2026 : « Activer, seuils calibrés »). |
| `ORIGINS` | 5 | `Flask/modules/economic/trade_measures_watch.py:48` | Veille des mesures commerciales de l'UE (Access2Markets, Commission européenne). |
| `_MONTHS` | 12 | `Flask/modules/economic/trade_measures_watch.py:32` | Veille des mesures commerciales de l'UE (Access2Markets, Commission européenne). |
| `DEFAULT_CONDITIONALS` | 6 | `Flask/modules/game_theory/actors.py:183` | Geopolitical Alliance Graph |
| `NUCLEAR_STATES` | 9 | `Flask/modules/game_theory/actors.py:163` | Geopolitical Alliance Graph |
| `ORGANIZATIONS` | 6 | `Flask/modules/game_theory/actors.py:141` | Geopolitical Alliance Graph |
| `STATIC_ALLIANCES` | 48 | `Flask/modules/game_theory/actors.py:71` | Geopolitical Alliance Graph |
| `NZ_LEVELS` | 5 | `Flask/modules/game_theory/advisory_ext.py:36` | Normalisation des avis aux voyageurs de quatre émetteurs ajoutés au lot 6b-3, hors du groupe des cinq du lot 6a : |
| `ISO3_TO_ISO2` | 253 | `Flask/modules/game_theory/advisory_geo.py:261` | Tables de correspondance des pays pour les avis aux voyageurs. |
| `UK_SLUG_TO_ISO2` | 226 | `Flask/modules/game_theory/advisory_geo.py:143` | Tables de correspondance des pays pour les avis aux voyageurs. |
| `US_NAME_TO_ISO2` | 216 | `Flask/modules/game_theory/advisory_geo.py:30` | Tables de correspondance des pays pour les avis aux voyageurs. |
| `FR_NAME_TO_ISO2` | 202 | `Flask/modules/game_theory/advisory_geo_ext.py:50` | Rattachement des pays pour les émetteurs d'avis aux voyageurs du lot 6b-3 : Japon (code numérique du ministère), France |
| `JP_CODE_TO_ISO2` | 205 | `Flask/modules/game_theory/advisory_geo_ext.py:19` | Rattachement des pays pour les émetteurs d'avis aux voyageurs du lot 6b-3 : Japon (code numérique du ministère), France |
| `ZH_NAME_TO_ISO2` | 209 | `Flask/modules/game_theory/advisory_geo_ext.py:107` | Rattachement des pays pour les émetteurs d'avis aux voyageurs du lot 6b-3 : Japon (code numérique du ministère), France |
| `TERMS_FR` | 22 | `Flask/modules/game_theory/conflicts.py:107` | Conflits armés pour la théorie des jeux : belligérants, guerres extérieures et engagements d'alliance (décisions de |
| `UCDP_STATES` | 166 | `Flask/modules/game_theory/conflicts.py:53` | Conflits armés pour la théorie des jeux : belligérants, guerres extérieures et engagements d'alliance (décisions de |
| `SCENARIO_FZ_SECTORS` | 5 | `Flask/modules/game_theory/data_bridge.py:40` | Data Bridge — connects game theory scenarios to live infrastructure. |
| `US_ACTOR_MARKERS` | 5 | `Flask/modules/game_theory/data_bridge.py:71` | Data Bridge — connects game theory scenarios to live infrastructure. |
| `_PASSAGE_ALIASES` | 5 | `Flask/modules/game_theory/data_bridge.py:34` | Data Bridge — connects game theory scenarios to live infrastructure. |
| `DECOUPLING_THRESHOLDS` | 6 | `Flask/modules/game_theory/economic_coupling.py:76` | Economic Coupling Index for Game Theory |
| `SAFE_HAVENS` | 5 | `Flask/modules/game_theory/economic_coupling.py:115` | Economic Coupling Index for Game Theory |
| `SECTOR_ESCALATION` | 7 | `Flask/modules/game_theory/economic_coupling.py:37` | Economic Coupling Index for Game Theory |
| `_LATEX_SPECIAL` | 10 | `Flask/modules/game_theory/export.py:115` | Export d'un résultat de théorie des jeux pour la réplication et la publication (lot 3 de l'audit, 12/12/2026). |
| `PRESETS` | 7 | `Flask/modules/game_theory/sandbox.py:26` | Bac à sable de théorie des jeux (lot 3 de l'audit du module, 12/12/2026). |
| `CORE_ISSUERS` | 5 | `Flask/modules/game_theory/travel_advisory_connector.py:50` | Avis aux voyageurs officiels : collecte, normalisation, consensus, instantané quotidien et changements. |
| `COVERAGE` | 9 | `Flask/modules/game_theory/travel_advisory_connector.py:55` | Avis aux voyageurs officiels : collecte, normalisation, consensus, instantané quotidien et changements. |
| `MIN_COUNTRIES` | 9 | `Flask/modules/game_theory/travel_advisory_connector.py:59` | Avis aux voyageurs officiels : collecte, normalisation, consensus, instantané quotidien et changements. |
| `COW_TO_ISO2` | 176 | `Flask/modules/game_theory/un_votes_connector.py:70` | UN General Assembly Voting Concordance Connector |
| `FALLBACK_CONCORDANCE` | 67 | `Flask/modules/game_theory/un_votes_connector.py:32` | UN General Assembly Voting Concordance Connector |
| `STRATEGIC_PASSAGES` | 12 | `Flask/modules/geopolitical/connectors/aisstream.py:38` | AISStreamConnector — Trafic maritime temps réel via AISStream.io |
| `STRATEGIC_PORT_BBOXES` | 19 | `Flask/modules/geopolitical/connectors/aisstream.py:75` | AISStreamConnector — Trafic maritime temps réel via AISStream.io |
| `_SHIP_CATEGORIES` | 12 | `Flask/modules/geopolitical/connectors/aisstream.py:123` | AISStreamConnector — Trafic maritime temps réel via AISStream.io |
| `_WHO_GEO` | 93 | `Flask/modules/geopolitical/connectors/who.py:33` | WHO Connector — EMMA Intelligence Platform |
| `MAGNITUDE_SCALE` | 7 | `Flask/modules/geopolitical/earthquake_integration.py:37` | Intégration USGS Earthquake pour la couche sismique sur la carte |
| `MAGNITUDE_SIZE_SCALE` | 6 | `Flask/modules/geopolitical/earthquake_integration.py:48` | Intégration USGS Earthquake pour la couche sismique sur la carte |
| `COUNTRY_COORDS` | 183 | `Flask/modules/geopolitical/geo_coding.py:31` | Module de géocodage centralisé pour GEOPOL Analytics. |
| `KEEP_PROPS` | 5 | `Flask/modules/geopolitical/lightning_thinning.py:20` | Réduction des frappes de foudre servies à /map (audit /map, A7 / C13). |
| `CONFLICT_COLORS` | 7 | `Flask/modules/geopolitical/signals_routes.py:75` | Routes Signaux Cartographiques — GeoJSON pour couches carte strategique |
| `_ACLED_HDX_TO_ISO2` | 20 | `Flask/modules/geopolitical/signals_routes.py:39` | Routes Signaux Cartographiques — GeoJSON pour couches carte strategique |
| `_ACLED_PRIORITY` | 12 | `Flask/modules/geopolitical/signals_routes.py:48` | Routes Signaux Cartographiques — GeoJSON pour couches carte strategique |
| `DOMAINS` | 6 | `Flask/modules/ia/reports_routes.py:19` | Archive des rapports IA : pages /rapports (liste) et /rapport/<id> (document, impression) + API /api/ia/reports. |
| `ACLED_ISO3` | 76 | `Flask/modules/investo_meter/conflict_index.py:79` | Indice de conflit par pays (0-100) — composante « conflits » du risque pays (10 %) |
| `ACLED_NAMES` | 76 | `Flask/modules/investo_meter/conflict_index.py:58` | Indice de conflit par pays (0-100) — composante « conflits » du risque pays (10 %) |
| `GW_TO_ISO2` | 73 | `Flask/modules/investo_meter/conflict_index.py:106` | Indice de conflit par pays (0-100) — composante « conflits » du risque pays (10 %) |
| `HOTSPOT_CODES` | 14 | `Flask/modules/investo_meter/conflict_index.py:103` | Indice de conflit par pays (0-100) — composante « conflits » du risque pays (10 %) |
| `COMMON_WORD_SYMBOLS` | 51 | `Flask/modules/investo_meter/press.py:162` | Recherche presse par actif — moteur unique Investo-meter. |
| `GENERIC_FIRST_WORDS` | 43 | `Flask/modules/investo_meter/press.py:39` | Recherche presse par actif — moteur unique Investo-meter. |
| `SECTOR_KEYWORDS` | 8 | `Flask/modules/investo_meter/press.py:131` | Recherche presse par actif — moteur unique Investo-meter. |
| `EXTRACTORS` | 63 | `Flask/modules/maslow/interpreters.py:443` | Normalisation des sources brutes → scores 0-100 (100 = meilleur pour la population). |
| `OUTCOME_FIELDS` | 5 | `Flask/modules/pattern_engine/analogues.py:36` | Méthode des analogues sur l'espace de marché (P1, phase 2, décisions du 17/10/2026) : pour une situation, les séances |
| `OUTCOME_SYMBOLS` | 5 | `Flask/modules/pattern_engine/market_features.py:20` | Lectures de marché du moteur de motifs v2 dans l'archive des prix (`series_archive`, source prices:yfinance). |
| `FEATURES` | 22 | `Flask/modules/pattern_engine/market_space.py:50` | Espace de marché du moteur de motifs (P1, phase 2, décisions du 17/10/2026) : la situation de chaque séance depuis |
| `OUTCOME_SYMBOLS` | 5 | `Flask/modules/pattern_engine/market_space.py:44` | Espace de marché du moteur de motifs (P1, phase 2, décisions du 17/10/2026) : la situation de chaque séance depuis |
| `_TREND_SYMBOL` | 6 | `Flask/modules/pattern_engine/market_space.py:356` | Espace de marché du moteur de motifs (P1, phase 2, décisions du 17/10/2026) : la situation de chaque séance depuis |
| `_COLUMNS` | 35 | `Flask/modules/pattern_engine/snapshot_recorder.py:205` | Collecte l'etat complet du systeme (13 signaux Quant + marches + Oracle) |
| `_DIRECT` | 13 | `Flask/modules/pattern_engine/snapshot_recorder.py:74` | Collecte l'etat complet du systeme (13 signaux Quant + marches + Oracle) |
| `COOPERATION_CODES` | 5 | `Flask/modules/relations/bilateral_shift.py:67` | Détecteur de bascule bilatérale : un couple de pays dont les échanges (fichiers GDELT, agrégats journaliers) s'écartent |
| `LABELS` | 5 | `Flask/modules/relations/bilateral_shift.py:79` | Détecteur de bascule bilatérale : un couple de pays dont les échanges (fichiers GDELT, agrégats journaliers) s'écartent |
| `RUPTURE_CODES` | 5 | `Flask/modules/relations/bilateral_shift.py:68` | Détecteur de bascule bilatérale : un couple de pays dont les échanges (fichiers GDELT, agrégats journaliers) s'écartent |
| `FIELDS` | 12 | `Flask/modules/relations/collectors/federal_register.py:23` | États-Unis : actes publiés au Federal Register (API ouverte, sans clé) qui touchent le commerce, les sanctions ou |
| `_ADJECTIVES` | 51 | `Flask/modules/relations/countries.py:42` | Reconnaître des pays (et le groupe « EU ») dans un texte libre anglais : titres du Federal Register, noms de régimes de |
| `_EXTRA_NAMES` | 32 | `Flask/modules/relations/countries.py:31` | Reconnaître des pays (et le groupe « EU ») dans un texte libre anglais : titres du Federal Register, noms de régimes de |
| `COVERAGE_COLUMNS` | 10 | `Flask/modules/relations/daily_store.py:61` | Agrégats journaliers GDELT par couple dirigé de pays : tables PostgreSQL `relation_daily` (une ligne par jour, acteur, |
| `DAILY_COLUMNS` | 12 | `Flask/modules/relations/daily_store.py:59` | Agrégats journaliers GDELT par couple dirigé de pays : tables PostgreSQL `relation_daily` (une ligne par jour, acteur, |
| `KINDS` | 18 | `Flask/modules/relations/model.py:25` | Événement de relation entre États : un acte daté (mesure commerciale, sanction, restriction d'entrée, embargo…) |
| `LAYERS` | 5 | `Flask/modules/relations/model.py:22` | Événement de relation entre États : un acte daté (mesure commerciale, sanction, restriction d'entrée, embargo…) |
| `COLLECTORS` | 5 | `Flask/modules/relations/runner.py:23` | Relevé des mesures d'État : appelle chaque collecteur, enregistre les événements nouveaux, et rend un état par source |
| `CAMEO_OVERRIDES` | 8 | `Flask/modules/relations/scope.py:40` | Périmètre de la lecture GDELT (relations bilatérales) : les pays-clés suivis, et la traduction des codes de pays de |
| `KEY_COUNTRIES_BY_REASON` | 7 | `Flask/modules/relations/scope.py:26` | Périmètre de la lecture GDELT (relations bilatérales) : les pays-clés suivis, et la traduction des codes de pays de |
| `TRACKED_BASE_CODES` | 14 | `Flask/modules/relations/scope.py:58` | Périmètre de la lecture GDELT (relations bilatérales) : les pays-clés suivis, et la traduction des codes de pays de |
| `COLUMNS` | 15 | `Flask/modules/relations/store.py:46` | Stockage des événements de relation : table PostgreSQL `relation_events` (charge utile en JSONB, relue telle quelle pour |
| `_FLAG_LABELS` | 7 | `Flask/modules/relations/un_events.py:24` | Décisions du Conseil de sécurité -> événements de relation (acteur « UN », cible = le pays visé ou « * »). |
| `MEMBERS` | 193 | `Flask/modules/relations/un_names.py:14` | Noms des États membres de l'ONU (193) et observateurs tels que les documents officiels les écrivent (listes de vote du |
| `VARIANTS` | 25 | `Flask/modules/relations/un_names.py:55` | Noms des États membres de l'ONU (193) et observateurs tels que les documents officiels les écrivent (listes de vote du |
| `MISSIONS` | 22 | `Flask/modules/relations/un_parse.py:28` | Lecture des documents officiels du Conseil de sécurité de l'ONU (texte déjà extrait des PDF, aucun réseau) : |
| `P5` | 5 | `Flask/modules/relations/un_parse.py:23` | Lecture des documents officiels du Conseil de sécurité de l'ONU (texte déjà extrait des PDF, aucun réseau) : |
| `_NOISE` | 5 | `Flask/modules/relations/un_parse.py:168` | Lecture des documents officiels du Conseil de sécurité de l'ONU (texte déjà extrait des PDF, aucun réseau) : |
| `ENGINE_NAMES` | 7 | `Flask/modules/satellite/nisar_check.py:36` | Essai technique de la mesure NISAR des ports (S31 ; protocole `protocols/nisar_ports.md`, P4) sur de vrais fichiers : à |
| `TECHNICAL_FIELDS` | 9 | `Flask/modules/satellite/nisar_occupancy.py:253` | Occupation des postes à quai mesurée sur un passage du radar NISAR (bande L), selon le protocole |
| `PORTS` | 19 | `Flask/modules/satellite/nisar_p0.py:46` | Étape P0 du protocole `protocols/nisar_ports.md` (mesure des ports sur le radar NISAR) : à lancer sur le serveur, à la |
| `S2_CLOUD_CLASSES` | 6 | `Flask/modules/satellite/port_engine.py:93` | Moteur d'occupation portuaire par l'API Process de Copernicus (CDSE Sentinel Hub). |
| `WC_COLOURS` | 11 | `Flask/modules/satellite/port_masks.py:26` | Contrôle des masques d'eau du moteur des ports contre ESA WorldCover 2021 (protocole `protocols/port_water_masks.md`, |
| `WC_LAND` | 8 | `Flask/modules/satellite/port_masks.py:32` | Contrôle des masques d'eau du moteur des ports contre ESA WorldCover 2021 (protocole `protocols/port_water_masks.md`, |
| `MEASURE_FIELDS` | 11 | `Flask/modules/satellite/routes_ports.py:121` | Vue des ports dans le panneau satellite (protocole C de `protocols/port_water_masks.md`, demande de l'auteur du |
| `OFFICIAL_QUOTA` | 6 | `Flask/modules/satellite/services/copernicus_tiles.py:61` | Tuiles Copernicus (Sentinel-2) servies par le serveur (audit satellite de décembre 2026, 2.1, 2.2 et 2.4 ; décision Q5 |
| `SATELLITE_CODES` | 5 | `Flask/modules/satellite/services/firms_service.py:51` | Service NASA FIRMS (Fire Information for Resource Management System) : détections de feux actifs. |
| `_S2CLOUDLESS` | 10 | `Flask/modules/satellite/services/layer_catalog.py:40` | Catalogue Centralisé des Couches Satellite |
| `LEGEND` | 11 | `Flask/modules/satellite/services/worldcover_service.py:53` | ESA WorldCover 2021 servie par le Microsoft Planetary Computer (audit satellite de décembre 2026, 0.7 ; défaut B10). |
| `ALGO_DECISION_THRESHOLDS` | 7 | `Flask/modules/tradebot/algo_decider.py:29` | Trade-Bot P0 — Algo Decider |
| `LAYERS` | 5 | `Flask/modules/tradebot/arbiter_v2.py:38` | Trade-Bot — arbitrage LLM du moteur v2 (arbitrage du 2026-10-01, choix 1, 2, 7, 9). |
| `CAPACITY_REASONS` | 8 | `Flask/modules/tradebot/blocked_orders.py:26` | Ordres refusés faute de place, réexaminés quand une place se libère (O3, décision de l'auteur du 11/11/2026). |
| `SCENARIO_ASSET_IMPACT` | 5 | `Flask/modules/tradebot/decision_framework.py:34` | Trade-Bot P0 — Decision Framework |
| `GEO_EXPOSURE_SIGN_BY_CLASS` | 10 | `Flask/modules/tradebot/engine_v2.py:178` | Trade-Bot — moteur directionnel v2 (arbitrage du 2026-10-01, PR 2). |
| `INFLATION_SIGN_BY_CLASS` | 7 | `Flask/modules/tradebot/engine_v2.py:188` | Trade-Bot — moteur directionnel v2 (arbitrage du 2026-10-01, PR 2). |
| `NEWS_CLASSES` | 5 | `Flask/modules/tradebot/engine_v2.py:214` | Trade-Bot — moteur directionnel v2 (arbitrage du 2026-10-01, PR 2). |
| `OMEGA_STATUS_LABELS` | 5 | `Flask/modules/tradebot/engine_v2.py:111` | Trade-Bot — moteur directionnel v2 (arbitrage du 2026-10-01, PR 2). |
| `REAL_RATES_SIGN_BY_ASSET` | 8 | `Flask/modules/tradebot/engine_v2.py:197` | Trade-Bot — moteur directionnel v2 (arbitrage du 2026-10-01, PR 2). |
| `RISK_OFF_BETA_BY_ASSET` | 15 | `Flask/modules/tradebot/engine_v2.py:166` | Trade-Bot — moteur directionnel v2 (arbitrage du 2026-10-01, PR 2). |
| `RISK_OFF_BETA_BY_CLASS` | 10 | `Flask/modules/tradebot/engine_v2.py:160` | Trade-Bot — moteur directionnel v2 (arbitrage du 2026-10-01, PR 2). |
| `SCENARIO_ASSET_DIRECTION` | 5 | `Flask/modules/tradebot/engine_v2.py:128` | Trade-Bot — moteur directionnel v2 (arbitrage du 2026-10-01, PR 2). |
| `STRESS_SIGNALS` | 6 | `Flask/modules/tradebot/engine_v2.py:222` | Trade-Bot — moteur directionnel v2 (arbitrage du 2026-10-01, PR 2). |
| `V2_THRESHOLDS` | 9 | `Flask/modules/tradebot/engine_v2.py:81` | Trade-Bot — moteur directionnel v2 (arbitrage du 2026-10-01, PR 2). |
| `FZ_SECTOR` | 9 | `Flask/modules/tradebot/inertia.py:69` | Trade-Bot v2.2 — inertie MESURÉE de chaque actif (PR A1, 10 octobre 2026). |
| `HORIZONS` | 8 | `Flask/modules/tradebot/inertia.py:47` | Trade-Bot v2.2 — inertie MESURÉE de chaque actif (PR A1, 10 octobre 2026). |
| `EXCHANGES` | 14 | `Flask/modules/tradebot/market_hours.py:33` | Trade-Bot — séances des marchés et exécution des ordres décidés marché fermé (décision de l'auteur du 27 octobre 2026). |
| `INDICES` | 16 | `Flask/modules/tradebot/market_hours.py:62` | Trade-Bot — séances des marchés et exécution des ordres décidés marché fermé (décision de l'auteur du 27 octobre 2026). |
| `SUFFIXES` | 25 | `Flask/modules/tradebot/market_hours.py:54` | Trade-Bot — séances des marchés et exécution des ordres décidés marché fermé (décision de l'auteur du 27 octobre 2026). |
| `WEEKDAYS` | 5 | `Flask/modules/tradebot/market_hours.py:30` | Trade-Bot — séances des marchés et exécution des ordres décidés marché fermé (décision de l'auteur du 27 octobre 2026). |
| `DOMAINS` | 10 | `Flask/modules/tradebot/omega_bulletin.py:47` | Bulletin d'OMEGA : les appréciations directionnelles du moteur d'intelligence notées par les marchés (S2, 14 octobre 2026). |
| `CLASSES` | 5 | `Flask/modules/tradebot/omega_jumps_study.py:37` | Trade-Bot — étude des sauts des notes d'OMEGA (protocole du moteur unique, U3, étape 1). |
| `CONTRIBUTION_FAMILY` | 11 | `Flask/modules/tradebot/organisation.py:72` | Trade-Bot v2.2 — le système financier mondial vu comme une organisation (Mintzberg, école de la contingence), PR A1. |
| `DIVISIONAL_CLASSES` | 6 | `Flask/modules/tradebot/organisation.py:91` | Trade-Bot v2.2 — le système financier mondial vu comme une organisation (Mintzberg, école de la contingence), PR A1. |
| `FACTOR_SYMBOLS` | 5 | `Flask/modules/tradebot/organisation.py:85` | Trade-Bot v2.2 — le système financier mondial vu comme une organisation (Mintzberg, école de la contingence), PR A1. |
| `FAMILIES` | 7 | `Flask/modules/tradebot/organisation.py:53` | Trade-Bot v2.2 — le système financier mondial vu comme une organisation (Mintzberg, école de la contingence), PR A1. |
| `GROUP_SYMBOLS` | 11 | `Flask/modules/tradebot/organisation.py:84` | Trade-Bot v2.2 — le système financier mondial vu comme une organisation (Mintzberg, école de la contingence), PR A1. |
| `NEWS_CLASSES` | 5 | `Flask/modules/tradebot/organisation.py:92` | Trade-Bot v2.2 — le système financier mondial vu comme une organisation (Mintzberg, école de la contingence), PR A1. |
| `SECTOR_ETF` | 13 | `Flask/modules/tradebot/organisation.py:87` | Trade-Bot v2.2 — le système financier mondial vu comme une organisation (Mintzberg, école de la contingence), PR A1. |
| `BUDGET_CONFIGS` | 7 | `Flask/modules/tradebot/quota_governor.py:130` | Trade-Bot P0 — Gouverneur de quotas API (Redis Atomique). |
| `GEO_CARRY_MAX_S` | 11 | `Flask/modules/tradebot/signal_aggregator.py:198` | Trade-Bot P0 — Signal Aggregator (Flux 1) |
| `_ICR_TENSION_POINTS` | 6 | `Flask/modules/tradebot/signal_aggregator.py:60` | Trade-Bot P0 — Signal Aggregator (Flux 1) |
| `_ARCHIVISTE_ASSET_CLASS` | 9 | `Flask/modules/tradebot/tradebot_tools.py:32` | Trade-Bot P0 — Outils d'intelligence (Phase IV) |
| `OMEGA_KINDS` | 8 | `Flask/modules/tradebot/v2_inputs.py:232` | Trade-Bot — lecture des donnees du moteur v2 a chaque scan. |
| `ARCHIVE_SERIES` | 11 | `Flask/modules/weak_signals/recorders.py:127` | Enregistreurs : chacun lit une source du système et rend des observations quotidiennes `(mesure, sujet, jour, valeur, n)`. |
| `SECTOR_WINDOWS` | 8 | `Flask/modules/weak_signals/recorders.py:431` | Enregistreurs : chacun lit une source du système et rend des observations quotidiennes `(mesure, sujet, jour, valeur, n)`. |
| `THEME_WINDOWS` | 13 | `Flask/modules/weak_signals/recorders.py:336` | Enregistreurs : chacun lit une source du système et rend des observations quotidiennes `(mesure, sujet, jour, valeur, n)`. |
| `LIMITS_FR` | 29 | `Flask/modules/weak_signals/registry.py:51` | Registre des mesures et des sujets. Une mesure = un identifiant, un panneau, une lignée de données (pour la règle d'indépendance |
| `METRICS` | 23 | `Flask/modules/weak_signals/registry.py:140` | Registre des mesures et des sujets. Une mesure = un identifiant, un panneau, une lignée de données (pour la règle d'indépendance |
| `PANELS` | 6 | `Flask/modules/weak_signals/registry.py:18` | Registre des mesures et des sujets. Une mesure = un identifiant, un panneau, une lignée de données (pour la règle d'indépendance |
| `SUBJECT_TYPES` | 9 | `Flask/modules/weak_signals/registry.py:17` | Registre des mesures et des sujets. Une mesure = un identifiant, un panneau, une lignée de données (pour la règle d'indépendance |
| `UNITS_FR` | 10 | `Flask/modules/weak_signals/registry.py:42` | Registre des mesures et des sujets. Une mesure = un identifiant, un panneau, une lignée de données (pour la règle d'indépendance |
| `SCHEMA` | 6 | `Flask/modules/weak_signals/store.py:26` | Tables PostgreSQL des signaux faibles et `MemorySignalStore`, de même interface, pour les tests. |
| `COMPONENTS` | 22 | `Flask/oracle/components.py:176` | Composantes de l'Oracle : sources du système, échelle propre, poids (décisions de l'auteur du 01/11/2026). |
| `DOMAINS` | 5 | `Flask/oracle/components.py:40` | Composantes de l'Oracle : sources du système, échelle propre, poids (décisions de l'auteur du 01/11/2026). |
| `_BASE_UNCERTAINTY` | 5 | `Flask/oracle/fusion_engine.py:32` | P2 — Moteur de Fusion Dempster-Shafer |
| `SCENARIOS` | 5 | `Flask/oracle/game_theory_bridge.py:29` | Pont Théorie des jeux → Oracle : lit les résumés des scénarios par le catalogue commun et les ramène sur 0-1. |
| `_RISK_MAP` | 5 | `Flask/oracle/game_theory_bridge.py:21` | Pont Théorie des jeux → Oracle : lit les résumés des scénarios par le catalogue commun et les ramène sur 0-1. |
| `FEATURES` | 9 | `Flask/oracle/lora_trainer.py:79` | P5 — Calibration statistique progressive (Oracle LoRA-inspired) |
| `DEFAULT_WEIGHTS` | 5 | `Flask/oracle/oracle_db.py:33` | Base de données Oracle — SQLite en WAL mode. |
| `_DDL` | 12 | `Flask/oracle/oracle_db.py:71` | Base de données Oracle — SQLite en WAL mode. |
| `_SIGNALS_COLUMNS` | 24 | `Flask/oracle/oracle_db.py:66` | Base de données Oracle — SQLite en WAL mode. |
| `SCORING_VARIANTS` | 7 | `Flask/osome_pipeline.py:521` | Pipeline OSoME : suivi d'avancement de l'analyse, rattrapage et transparence. |
| `_ALIASES` | 11 | `Flask/osome_topics.py:26` | Sujets du réseau OSoME (menu « Général / Géopolitique / Économie / Sécurité » |
| `PRICE_LABELS` | 6 | `Flask/rag_notes.py:24` | Notes du RAG tirées des données calculées du système (domaines `mesures`, `actes`, `documentation`). |
| `TABLE_DOMAIN_MAP` | 8 | `Flask/rag_queue.py:55` | ================== |
| `CHALLENGE_MARKERS` | 9 | `Flask/rss_health.py:53` | Santé des flux RSS : état par flux, quarantaine, passage en inactif, candidats à la suppression. |
| `_COLUMNS` | 12 | `Flask/rss_health.py:423` | Santé des flux RSS : état par flux, quarantaine, passage en inactif, candidats à la suppression. |
| `_DNS_HINTS` | 6 | `Flask/rss_health.py:140` | Santé des flux RSS : état par flux, quarantaine, passage en inactif, candidats à la suppression. |
| `_FEED_SUFFIXES` | 8 | `Flask/rss_health.py:264` | Santé des flux RSS : état par flux, quarantaine, passage en inactif, candidats à la suppression. |
| `_TRENDS_GEO_MAP` | 125 | `Flask/security_governance/__init__.py:1738` | Module Sécurité & Gouvernance - VERSION ENRICHIE |
| `_TRENDS_ISO2_MAP` | 45 | `Flask/security_governance/__init__.py:1794` | Module Sécurité & Gouvernance - VERSION ENRICHIE |
| `APT_TAG_MAPPING` | 24 | `Flask/security_governance/abuse_ch_connector.py:32` | Connecteur abuse.ch — Threat Intelligence (MalwareBazaar + ThreatFox + URLhaus) |
| `EVENT_TYPE_LABELS` | 7 | `Flask/security_governance/gdacs_connector.py:29` | Connecteur GDACS - Global Disaster Alert Coordination System |
| `ICC_SITUATIONS` | 18 | `Flask/security_governance/icc_connector.py:52` | Connecteur CPI/ICC (Cour Penale Internationale / International Criminal Court) |
| `ICC_WARRANTS` | 37 | `Flask/security_governance/icc_connector.py:75` | Connecteur CPI/ICC (Cour Penale Internationale / International Criminal Court) |
| `WARRANT_STATUS` | 10 | `Flask/security_governance/icc_connector.py:36` | Connecteur CPI/ICC (Cour Penale Internationale / International Criminal Court) |
| `AVAILABLE_CHARTS` | 11 | `Flask/services/chart_generator.py:30` | Chart Generator Service for GEOPOL Analytics. |
| `_PLACES` | 28 | `Flask/services/chart_generator.py:509` | Chart Generator Service for GEOPOL Analytics. |
| `_FG_PROMPT_NAMES` | 5 | `Flask/services/data_snapshot.py:274` | Data Snapshot — collecte les données live Redis pour enrichir les rapports IA. |
| `ORIGIN_USAGE` | 6 | `Flask/services/llm_routes.py:63` | Aiguillage des appels Gemini par usage (chantier LLM, lot 1, 10 octobre 2026). |
| `RETRYABLE_STATUS` | 7 | `Flask/services/llm_routes.py:87` | Aiguillage des appels Gemini par usage (chantier LLM, lot 1, 10 octobre 2026). |
| `KNOWN_DAILY_LIMITS` | 5 | `Flask/services/llm_usage.py:146` | Compteur des appels LLM DISTANTS, par jour (UTC), fournisseur, modèle, origine et issue (décision du 9 octobre 2026). |
| `OUTCOMES` | 7 | `Flask/services/llm_usage.py:27` | Compteur des appels LLM DISTANTS, par jour (UTC), fournisseur, modèle, origine et issue (décision du 9 octobre 2026). |
| `PROBE_CANDIDATES` | 7 | `Flask/services/ollama_cloud.py:30` | Ollama Cloud : dernier recours distant des rapports (RemoteLLMService) et des briefs DS_Agent (chantier LLM, lot 4, 15 octobre 2026). |
| `JSON_COLUMNS` | 6 | `Flask/services/report_archive.py:76` | Archive permanente des rapports IA : table PostgreSQL `ia_reports` + mise à disposition de l'Archiviste. |
| `LIST_COLUMNS` | 14 | `Flask/services/report_archive.py:74` | Archive permanente des rapports IA : table PostgreSQL `ia_reports` + mise à disposition de l'Archiviste. |
| `PAYLOAD_COLUMNS` | 19 | `Flask/services/report_archive.py:112` | Archive permanente des rapports IA : table PostgreSQL `ia_reports` + mise à disposition de l'Archiviste. |
| `STRESS_COLORS` | 5 | `Flask/services/report_blocks.py:25` | Blocs de données des rapports (chiffres clés, jauges, tableaux de marché) : HTML sans couleur en dur pour un fond sombre, |
| `TONE` | 5 | `Flask/services/report_blocks.py:24` | Blocs de données des rapports (chiffres clés, jauges, tableaux de marché) : HTML sans couleur en dur pour un fond sombre, |
| `_COMMON_CAPS` | 113 | `Flask/services/report_citations.py:44` | Contrôle automatique des citations d'un rapport (décision du 9 octobre 2026) : chaque phrase qui cite des articles est comparée au |
| `_STOP` | 53 | `Flask/services/report_citations.py:56` | Contrôle automatique des citations d'un rapport (décision du 9 octobre 2026) : chaque phrase qui cite des articles est comparée au |
| `DOMAIN_OF_REPORT` | 6 | `Flask/services/report_corpus.py:233` | Corpus d'articles des rapports IA : sélection par DOMAINE, dédoublonnage, budget de contexte. |
| `EXCLUDE_TERMS` | 42 | `Flask/services/report_corpus.py:224` | Corpus d'articles des rapports IA : sélection par DOMAINE, dédoublonnage, budget de contexte. |
| `_STOP` | 25 | `Flask/services/report_corpus.py:379` | Corpus d'articles des rapports IA : sélection par DOMAINE, dédoublonnage, budget de contexte. |
| `MONTHS_EN` | 12 | `Flask/services/report_document.py:34` | Assemblage du rapport : couverture, chiffres clés, points clés, sommaire, sections (figures, chaînes causales, scénarios), |
| `MONTHS_FR` | 12 | `Flask/services/report_document.py:33` | Assemblage du rapport : couverture, chiffres clés, points clés, sommaire, sections (figures, chaînes causales, scénarios), |
| `COMMODITY_NAMES` | 25 | `Flask/services/report_labels.py:408` | Libellés fixes des rapports IA, en français et en anglais (audit rapports A3 : un rapport « (EN) » portait des étiquettes |
| `Z_SECTORS` | 8 | `Flask/services/report_labels.py:421` | Libellés fixes des rapports IA, en français et en anglais (audit rapports A3 : un rapport « (EN) » portait des étiquettes |
| `_EN` | 262 | `Flask/services/report_labels.py:219` | Libellés fixes des rapports IA, en français et en anglais (audit rapports A3 : un rapport « (EN) » portait des étiquettes |
| `_FR` | 262 | `Flask/services/report_labels.py:13` | Libellés fixes des rapports IA, en français et en anglais (audit rapports A3 : un rapport « (EN) » portait des étiquettes |
| `COMPACT` | 6 | `Flask/services/report_layout.py:40` | Mise en page du corps du rapport : placement des figures dans le texte, scénarios en cartes, chaînes causales en composants. |
| `FAMILY` | 6 | `Flask/services/report_layout.py:38` | Mise en page du corps du rapport : placement des figures dans le texte, scénarios en cartes, chaînes causales en composants. |
| `_DATE_HEADERS` | 6 | `Flask/services/report_markdown.py:101` | Markdown (sortie du modèle) → HTML des rapports : titres, paragraphes, listes imbriquées, tableaux, citations, code. |
| `DERIVED_SECTIONS` | 14 | `Flask/services/report_resources.py:35` | Ressources EFFECTIVEMENT mobilisées par un rapport (lot 1 du 15 octobre 2026, point 4). |
| `SOURCE_SECTIONS` | 11 | `Flask/services/report_resources.py:32` | Ressources EFFECTIVEMENT mobilisées par un rapport (lot 1 du 15 octobre 2026, point 4). |
| `REGISTRY` | 9 | `Flask/services/report_sources.py:30` | Nature des sources citées par un rapport (décision du 9 octobre 2026, après lecture du premier rapport réel : Reddit et un |
| `TYPE_LABELS` | 9 | `Flask/services/report_sources.py:106` | Nature des sources citées par un rapport (décision du 9 octobre 2026, après lecture du premier rapport réel : Reddit et un |
| `CONFIDENCE_WORDS` | 16 | `Flask/services/report_text.py:173` | Texte brut du modèle → matière propre du rapport : nettoyage, chaînes causales, citations, sections. |
| `CORROBORATION_CAP` | 5 | `Flask/services/report_text.py:317` | Texte brut du modèle → matière propre du rapport : nettoyage, chaînes causales, citations, sections. |
| `DATA_LABELS` | 12 | `Flask/services/report_text.py:134` | Texte brut du modèle → matière propre du rapport : nettoyage, chaînes causales, citations, sections. |
| `INTERNAL_LABELS` | 33 | `Flask/services/report_text.py:32` | Texte brut du modèle → matière propre du rapport : nettoyage, chaînes causales, citations, sections. |
| `RELATION_WORDS` | 28 | `Flask/services/report_text.py:183` | Texte brut du modèle → matière propre du rapport : nettoyage, chaînes causales, citations, sections. |
| `TOKENS` | 13 | `Flask/services/report_theme.py:16` | Feuille de style unique des rapports IA : un document « papier » (fond blanc, texte sombre) aux couleurs de GEOPOL. |
| `FULL_ORDER` | 13 | `Flask/tasks/rag_tasks.py:23` | Tâches Celery — RAG (réindexation FAISS BGE-M3) |
| `_INCREMENTAL_DOMAINS` | 11 | `Flask/tasks/rag_tasks.py:19` | Tâches Celery — RAG (réindexation FAISS BGE-M3) |
| `_CATEGORY_LABELS` | 6 | `Flask/tasks/sdr_tasks.py:184` | Tâches Celery — Radio Sensing Passif Distribué / Ionospheric Channel Sounding |
| `_CATEGORY_TO_EVENT_TYPE` | 6 | `Flask/tasks/sdr_tasks.py:175` | Tâches Celery — Radio Sensing Passif Distribué / Ionospheric Channel Sounding |
| `_DIAS_STATION_COORDS` | 15 | `Flask/tasks/sdr_tasks.py:3667` | Tâches Celery — Radio Sensing Passif Distribué / Ionospheric Channel Sounding |
| `_GIRO_STATIONS` | 13 | `Flask/tasks/sdr_tasks.py:2938` | Tâches Celery — Radio Sensing Passif Distribué / Ionospheric Channel Sounding |
| `_MAX_1HOP_KM_BAND` | 5 | `Flask/tasks/sdr_tasks.py:617` | Tâches Celery — Radio Sensing Passif Distribué / Ionospheric Channel Sounding |
| `_RADIATION_SATELLITES` | 9 | `Flask/tasks/sdr_tasks.py:2908` | Tâches Celery — Radio Sensing Passif Distribué / Ionospheric Channel Sounding |
| `_REFERENCE_SIGNALS_SEED` | 17 | `Flask/tasks/sdr_tasks.py:1362` | Tâches Celery — Radio Sensing Passif Distribué / Ionospheric Channel Sounding |
| `SEC_COUNTRY_MAP` | 74 | `Flask/tasks/sec_13f_tasks.py:65` | SEC 13F ingestion task — parse TSV files and populate Redis indexes. |
| `US_STATES` | 56 | `Flask/tasks/sec_13f_tasks.py:55` | SEC 13F ingestion task — parse TSV files and populate Redis indexes. |

## 2. Clés Redis

Écrivains, lecteurs et usages neutres (une aide au nom ni de lecture ni d'écriture) trouvés par l'analyse de l'arbre syntaxique ; « via » : écrite par un motif qui la couvre.

### Clés lues sans écrivain dans le dépôt

Lues par le code, écrites nulle part (ni directement, ni par un motif) : clé morte (une façade qui reçoit toujours « rien »), écrite par un autre service, ou forme d'écriture que l'analyse ne lit pas. À vérifier sur le serveur avec `--server`.

- `ais:passages:density` : lue dans `Flask/tasks/scheduled_tasks.py`
- `akshare_hist:*` : lue dans `Flask/fluxStrategiques/data_collector.py`
- `article:published_time` : lue dans `Flask/archiviste_v4/clients/google_custom_search.py`
- `comtrade_batch:*:*` : lue dans `Flask/fluxStrategiques/data_collector.py`
- `economic:snapshot` : lue dans `Flask/tasks/oracle_tasks.py`
- `geo:*` : lue dans `Flask/modules/tradebot/replay_v2.py`, `Flask/modules/tradebot/v2_inputs.py`
- `grid:code` : lue dans `Flask/modules/satellite/services/s2_acquisitions.py`
- `gt:*` : lue dans `Flask/modules/tradebot/replay_v2.py`, `Flask/modules/tradebot/v2_inputs.py`
- `ia:reports:latest_meta` : lue dans `Flask/tasks/editorial_tasks.py`
- `lock:ia_report:*:*` : lue dans `Flask/tasks/ia_tasks.py`
- `map:maritime:passages` : lue dans `Flask/tasks/scheduled_tasks.py`
- `market:tickers:latest` : lue dans `Flask/modules/game_theory/economic_coupling.py`
- `news:*` : lue dans `Flask/modules/tradebot/v2_inputs.py`, `Flask/modules/tradebot/v2_inputs.py`
- `osome:watermark:last_analyzed` : lue dans `Flask/propagation_detector.py`
- `prices:yfinance` : lue dans `Flask/modules/archive/prices.py`
- `quote:*` : lue dans `Flask/modules/economic/routes_markets.py`
- `rss:feeds:count` : lue dans `Flask/modules/core/routes.py`, `Flask/tasks/snapshot_tasks.py`
- `rss:latest_articles` : lue dans `Flask/tasks/refining_tasks.py`
- `sat:cdse:tiles:last` : lue dans `Flask/modules/satellite/routes_sources_health.py`
- `satellite:*` : lue dans `Flask/services/chart_generator.py`
- `sec:death:stats` : lue dans `Flask/celery_app.py`
- `spark:*:*` : lue dans `Flask/modules/economic/routes_markets.py`
- `tradebot:quota:*` : lue dans `Flask/modules/tradebot/quota_governor.py`
- `wb_prod:*:*` : lue dans `Flask/fluxStrategiques/data_collector.py`
- `wb_prod_batch:*:*` : lue dans `Flask/fluxStrategiques/data_collector.py`
- `wb_wgi:*:all` : lue dans `Flask/fluxStrategiques/data_collector.py`
- `yf:*:*:*` : lue dans `Flask/fluxStrategiques/data_collector.py`

### `ais:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `ais:geojson` | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/geopolitical/traffic_routes.py` |  |  |
| `ais:health` | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/geopolitical/traffic_routes.py` |  |  |
| `ais:passage_stats` | `Flask/tasks/scheduled_tasks.py` | `Flask/tasks/scheduled_tasks.py` |  |  |
| `ais:passages:density` | — | `Flask/tasks/scheduled_tasks.py` |  |  |
| `ais:port:*` (partiel) | `Flask/tasks/scheduled_tasks.py` | — |  |  |
| `ais:port_counts` | `Flask/tasks/scheduled_tasks.py` | `Flask/tasks/scheduled_tasks.py` |  |  |
| `ais:port_counts:history` | `Flask/modules/satellite/port_occupancy.py` | `Flask/modules/satellite/port_occupancy.py` | `Flask/modules/satellite/port_occupancy.py` |  |
| `ais:ship_types` | `Flask/tasks/scheduled_tasks.py` | `Flask/tasks/scheduled_tasks.py` |  |  |

### `akshare:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `akshare:a_spot:index` | `Flask/modules/economic/connectors/akshare.py` | `Flask/modules/economic/connectors/akshare.py` |  | 86400 |

### `akshare_hist:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `akshare_hist:*` (partiel) | — | — | `Flask/fluxStrategiques/data_collector.py` |  |

### `archive:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `archive:status` | `Flask/modules/archive/runner.py` | — |  |  |

### `archiviste:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `archiviste:tq:*` (partiel) | `Flask/archiviste_v4/routes/api_routes.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/archiviste_v4/routes/api_routes.py`, `Flask/tasks/scheduled_tasks.py`, `Flask/utils/temporal_helper.py` |  |  |

### `article:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `article:published_time` | — | `Flask/archiviste_v4/clients/google_custom_search.py` |  |  |

### `av:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `av:*` (partiel) | `Flask/fluxStrategiques/indicators/alpha_vantage_connector.py` | `Flask/fluxStrategiques/indicators/alpha_vantage_connector.py` |  | self.cache_ttl |
| `av:quota:count` | `Flask/fluxStrategiques/indicators/alpha_vantage_connector.py` | `Flask/fluxStrategiques/indicators/alpha_vantage_connector.py` |  | 90000 |
| `av:quota:date` | `Flask/fluxStrategiques/indicators/alpha_vantage_connector.py` | `Flask/fluxStrategiques/indicators/alpha_vantage_connector.py` |  | 90000 |

### `bis:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `bis:*` (partiel) | `Flask/modules/economic/connectors/bis_connector.py` | `Flask/modules/economic/connectors/bis_connector.py` |  | ttl |

### `bls:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `bls:cpi:us:levels:v1` | `Flask/tasks/scheduled_tasks.py` | `Flask/tasks/scheduled_tasks.py` |  |  |

### `celery:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `celery:lock:*` (partiel) | `Flask/tasks/editorial_tasks.py`, `Flask/tasks/energy_tasks.py`, `Flask/tasks/environmental_tasks.py`, `Flask/tasks/maslow_tasks.py`, `Flask/tasks/refining_tasks.py`, `Flask/tasks/scheduled_tasks.py`, `Flask/tasks/task_utils.py` | — |  | lock_ttl |
| `celery:lock:scan_port_occupancy` | `Flask/lib/port_mask_marking.py` | `Flask/lib/port_mask_marking.py` |  | LOCK_TTL |
| `celery:prewarm:lock` | `Flask/celery_app.py` | — |  | 300 |

### `comtrade:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `comtrade:*:*:*` (partiel) | via `comtrade:bilateral:*:*` | — | `Flask/fluxStrategiques/data_collector.py` |  |
| `comtrade:bilateral:*:*` (partiel) | `Flask/tasks/bilateral_trade_tasks.py` | `Flask/modules/game_theory/economic_coupling.py` |  | bt.REDIS_TTL |
| `comtrade:cache:*` (partiel) | `Flask/modules/economic/connectors/comtrade.py` | `Flask/modules/economic/connectors/comtrade.py` |  | int(ttl) |
| `comtrade:circuit:blocked` | `Flask/modules/economic/connectors/comtrade.py` | `Flask/modules/economic/connectors/comtrade.py` |  | seconds |
| `comtrade:last_batch_ts` | `Flask/tasks/scheduled_tasks.py` | `Flask/tasks/scheduled_tasks.py` |  | 7200 |
| `comtrade:last_ok:*:*` (partiel) | `Flask/modules/economic/connectors/comtrade.py` | `Flask/modules/economic/connectors/comtrade.py` |  | 172800 |
| `comtrade:neg:*:*:*` (partiel) | `Flask/modules/economic/connectors/comtrade.py` | `Flask/modules/economic/connectors/comtrade.py` |  | 86400 |

### `comtrade_batch:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `comtrade_batch:*:*` (partiel) | — | — | `Flask/fluxStrategiques/data_collector.py` |  |

### `country_all:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `country_all:*` (partiel) | `Flask/modules/economic/connectors/bis_connector.py` | `Flask/modules/economic/connectors/bis_connector.py` |  | 3600 * 24 |

### `country_macro:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `country_macro:*` (partiel) | `Flask/modules/economic/connectors/imf_connector.py` | `Flask/modules/economic/connectors/imf_connector.py` |  | 3600 * 12 |

### `economic:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `economic:agri_inputs:bloc_flows` | `Flask/tasks/agri_flows_tasks.py` | `Flask/lib/omega_graph.py`, `Flask/tasks/agri_flows_tasks.py` | `Flask/rag_indexer.py` | af.REDIS_TTL |
| `economic:agri_inputs:signals` | `Flask/tasks/agri_inputs_tasks.py` | `Flask/lib/omega_graph.py`, `Flask/tasks/agri_inputs_tasks.py`, `Flask/tasks/eu_measures_tasks.py` | `Flask/rag_indexer.py` | ai.REDIS_TTL |
| `economic:bis:credit_gap` | `Flask/modules/economic/routes_macro.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_macro.py`, `Flask/services/data_snapshot.py` |  |  |
| `economic:bis:credit_total` | `Flask/modules/economic/routes_macro.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_macro.py`, `Flask/services/data_snapshot.py` |  |  |
| `economic:bis:property_prices` | `Flask/modules/economic/routes_macro.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_macro.py`, `Flask/services/data_snapshot.py` |  |  |
| `economic:bis:reer` | `Flask/modules/economic/routes_macro.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_macro.py`, `Flask/services/data_snapshot.py` |  |  |
| `economic:boj:bop` | `Flask/tasks/scheduled_tasks.py` | — |  |  |
| `economic:boj:money_stock` | `Flask/tasks/scheduled_tasks.py` | — |  |  |
| `economic:boj:ppi` | `Flask/tasks/scheduled_tasks.py` | — |  |  |
| `economic:boj:snapshot` | `Flask/tasks/scheduled_tasks.py` | `Flask/economic/services/international_service.py`, `Flask/lib/omega_graph.py`, `Flask/tasks/scheduled_tasks.py` |  |  |
| `economic:boj:tankan` | `Flask/tasks/scheduled_tasks.py` | — |  |  |
| `economic:bond_equity_divergence:history` | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_macro.py`, `Flask/tasks/scheduled_tasks.py` |  |  |
| `economic:bond_equity_divergence:signals` | `Flask/modules/economic/routes_macro.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/lib/omega_directions.py`, `Flask/modules/investo_meter/service.py` |  |  |
| `economic:bonds:signals` | `Flask/modules/economic/routes_macro.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/lib/omega_directions.py`, `Flask/lib/omega_graph.py`, `Flask/modules/economic/routes_macro.py`, `Flask/tasks/scheduled_tasks.py` |  |  |
| `economic:breadth:history` | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_macro.py`, `Flask/tasks/scheduled_tasks.py` |  |  |
| `economic:breadth:signals` | `Flask/modules/economic/routes_macro.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/lib/omega_directions.py`, `Flask/lib/omega_graph.py` |  |  |
| `economic:carry_trade:history` | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_macro.py`, `Flask/tasks/scheduled_tasks.py` |  |  |
| `economic:carry_trade:last_rates` | `Flask/tasks/scheduled_tasks.py` | `Flask/tasks/scheduled_tasks.py` |  |  |
| `economic:carry_trade:signals` | `Flask/modules/economic/routes_macro.py`, `Flask/services/data_snapshot.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/lib/omega_graph.py`, `Flask/modules/investo_meter/service.py`, `Flask/services/data_snapshot.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/services/data_snapshot.py` |  |
| `economic:cascade_index:history` | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_macro.py`, `Flask/tasks/scheduled_tasks.py` |  |  |
| `economic:cascade_index:signals` | `Flask/modules/economic/routes_macro.py`, `Flask/services/data_snapshot.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/lib/omega_directions.py`, `Flask/lib/omega_graph.py`, `Flask/modules/investo_meter/service.py`, `Flask/services/data_snapshot.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/services/data_snapshot.py` |  |
| `economic:commodities:latest` | `Flask/tasks/pattern_tasks.py` | — |  | _DAILY_TTL |
| `economic:comtrade:import_growth:*` (partiel) | `Flask/modules/economic/import_growth.py` | `Flask/modules/tradebot/decision_framework.py` |  | GROWTH_TTL_S |
| `economic:concentration:components:*` (partiel) | `Flask/modules/economic/concentration_interpreter.py` | `Flask/modules/economic/concentration_interpreter.py` |  | 86400 * 7 |
| `economic:concentration:history` | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_macro.py`, `Flask/tasks/scheduled_tasks.py` |  |  |
| `economic:concentration:signals` | `Flask/modules/economic/routes_macro.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/lib/omega_directions.py`, `Flask/lib/omega_graph.py`, `Flask/modules/economic/bond_equity_divergence.py`, `Flask/tasks/scheduled_tasks.py` |  |  |
| `economic:correlations:history` | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_macro.py`, `Flask/tasks/scheduled_tasks.py` |  |  |
| `economic:correlations:signals` | `Flask/modules/economic/routes_macro.py`, `Flask/services/data_snapshot.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/lib/omega_graph.py`, `Flask/modules/economic/bond_equity_divergence.py`, `Flask/modules/investo_meter/service.py`, `Flask/services/data_snapshot.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/services/data_snapshot.py` |  |
| `economic:crypto:BTC` | `Flask/tasks/pattern_tasks.py` | — |  | _DAILY_TTL |
| `economic:crypto:global` | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_crypto.py` |  |  |
| `economic:crypto:latest` | `Flask/tasks/pattern_tasks.py` | — |  | _DAILY_TTL |
| `economic:crypto:prices` | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_crypto.py` |  |  |
| `economic:eu_acts:index` | `Flask/tasks/trade_measures_tasks.py` | `Flask/tasks/eu_measures_tasks.py`, `Flask/tasks/trade_measures_tasks.py` | `Flask/rag_indexer.py` | ea.REDIS_TTL |
| `economic:eu_measures:active` | `Flask/tasks/eu_measures_tasks.py` | `Flask/lib/omega_graph.py`, `Flask/modules/economic/routes_eu_measures.py` | `Flask/rag_indexer.py` | em.REDIS_TTL |
| `economic:fear_greed:latest` | `Flask/tasks/scheduled_tasks.py` | `Flask/fluxStrategiques/indicators/stress_index.py`, `Flask/lib/omega_resonance.py`, `Flask/modules/economic/routes_international.py`, `Flask/modules/investo_meter/service.py`, `Flask/services/data_snapshot.py`, `Flask/tasks/snapshot_tasks.py` |  |  |
| `economic:gold_rate_corr:30d` | `Flask/tasks/pattern_tasks.py` | — |  | 86400 |
| `economic:history:*` (partiel) | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_macro.py`, `Flask/tasks/scheduled_tasks.py` |  |  |
| `economic:icr:*:effort:quintiles` (partiel) | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_macro.py` |  |  |
| `economic:icr:*:history` (partiel) | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_macro.py`, `Flask/tasks/scheduled_tasks.py` |  |  |
| `economic:icr:*:price_history` (partiel) | `Flask/tasks/scheduled_tasks.py` | `Flask/tasks/scheduled_tasks.py` |  |  |
| `economic:icr:*:profiles:*` (partiel) | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_macro.py` |  |  |
| `economic:icr:*:signals` (partiel) | `Flask/modules/economic/routes_macro.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_macro.py` |  |  |
| `economic:icr:FR:effort:quintiles` | via `economic:icr:*:effort:quintiles` | `Flask/modules/investo_meter/service.py` |  |  |
| `economic:icr:FR:signals` | via `economic:icr:*:signals` | `Flask/modules/investo_meter/service.py` |  |  |
| `economic:icr:OECD:signals` | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_macro.py` |  |  |
| `economic:imf:ifs_snapshot` | `Flask/tasks/scheduled_tasks.py` | — |  |  |
| `economic:imf:weo_snapshot` | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_macro.py`, `Flask/services/data_snapshot.py` |  |  |
| `economic:logistics_stress:history` | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_macro.py`, `Flask/tasks/scheduled_tasks.py` |  |  |
| `economic:logistics_stress:signals` | `Flask/modules/economic/routes_macro.py`, `Flask/services/data_snapshot.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/lib/omega_graph.py`, `Flask/modules/game_theory/data_bridge.py`, `Flask/modules/investo_meter/service.py`, `Flask/oracle/components.py`, `Flask/services/data_snapshot.py` | `Flask/services/data_snapshot.py` |  |
| `economic:market_fear_greed:latest` | `Flask/modules/economic/routes_macro.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/lib/omega_graph.py`, `Flask/lib/omega_resonance.py`, `Flask/modules/economic/routes_international.py`, `Flask/modules/economic/routes_macro.py`, `Flask/modules/investo_meter/service.py`, `Flask/services/data_snapshot.py`, `Flask/tasks/editorial_tasks.py`, `Flask/tasks/scheduled_tasks.py`, `Flask/tasks/snapshot_tasks.py` |  |  |
| `economic:market_regime:history` | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_macro.py`, `Flask/tasks/scheduled_tasks.py` |  |  |
| `economic:market_regime:signals` | `Flask/modules/economic/routes_macro.py`, `Flask/services/data_snapshot.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/lib/omega_directions.py`, `Flask/lib/omega_engine.py`, `Flask/lib/omega_graph.py`, `Flask/modules/investo_meter/service.py`, `Flask/modules/tradebot/algo_decider.py`, `Flask/services/data_snapshot.py` | `Flask/services/data_snapshot.py` |  |
| `economic:markets:us` | `Flask/tasks/pattern_tasks.py` | — |  | _DAILY_TTL |
| `economic:movers:all` | `Flask/modules/economic/routes_macro.py`, `Flask/tasks/scheduled_tasks.py` | — |  |  |
| `economic:nasdaq:per_forward` | `Flask/tasks/pattern_tasks.py` | — |  | 86400 |
| `economic:refuge_flow:history` | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_macro.py`, `Flask/tasks/scheduled_tasks.py` |  |  |
| `economic:refuge_flow:signals` | `Flask/modules/economic/routes_macro.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/lib/omega_directions.py`, `Flask/lib/omega_graph.py` |  |  |
| `economic:sector_rotation:score` | `Flask/tasks/pattern_tasks.py` | — |  | 86400 |
| `economic:snapshot` | — | `Flask/tasks/oracle_tasks.py` |  |  |
| `economic:ticker_band` | `Flask/modules/economic/routes_macro.py`, `Flask/tasks/scheduled_tasks.py` | — |  |  |
| `economic:ticker_expo_coverage` | `Flask/modules/economic/services/ticker_registry.py` | — |  | 7 * 86400 |
| `economic:ticker_meta:*` (partiel) | `Flask/modules/tradebot/watchlist_manager.py`, `Flask/tasks/ticker_tasks.py` | `Flask/modules/investo_meter/service.py`, `Flask/modules/tradebot/context_builder.py`, `Flask/tasks/ticker_tasks.py` |  |  |
| `economic:trade_alerts:latest` | `Flask/modules/economic/trade_alerts.py` | `Flask/modules/economic/trade_alerts.py` |  | SNAPSHOT_TTL_S |
| `economic:trade_measures:watch` | `Flask/tasks/trade_measures_tasks.py` | `Flask/tasks/trade_measures_tasks.py` | `Flask/rag_indexer.py` | tw.REDIS_TTL |
| `economic:watched_tickers` | `Flask/modules/economic/services/ticker_registry.py`, `Flask/modules/investo_meter/service.py` | `Flask/modules/economic/routes_tickers.py`, `Flask/modules/economic/services/ticker_registry.py`, `Flask/modules/investo_meter/service.py`, `Flask/modules/tradebot/routes.py`, `Flask/modules/tradebot/watchlist_manager.py`, `Flask/tasks/ticker_tasks.py` |  |  |
| `economic:yahoo_search:q:*` (partiel) | `Flask/modules/economic/services/yahoo_search.py` | `Flask/modules/economic/services/yahoo_search.py` |  | QUERY_TTL |
| `economic:yahoo_search:ticker:*` (partiel) | `Flask/modules/economic/services/yahoo_search.py` | `Flask/modules/economic/services/yahoo_search.py` |  | TICKER_TTL |

### `energy:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `energy:esi:all` | `Flask/tasks/energy_tasks.py` | `Flask/lib/omega_graph.py`, `Flask/modules/economic/routes_energy.py`, `Flask/modules/game_theory/data_bridge.py`, `Flask/modules/investo_meter/service.py`, `Flask/security_governance/analytics_dashboard.py`, `Flask/services/data_snapshot.py`, `Flask/tasks/scheduled_tasks.py` |  |  |
| `energy:esi:history` | `Flask/tasks/energy_tasks.py` | `Flask/modules/economic/routes_energy.py`, `Flask/tasks/energy_tasks.py` |  |  |
| `energy:eurostat:_meta` | `Flask/tasks/energy_tasks.py` | `Flask/modules/economic/routes_energy.py` |  |  |
| `energy:eurostat:balance` | `Flask/tasks/energy_tasks.py` | `Flask/modules/economic/routes_energy.py` |  |  |
| `energy:eurostat:eu_mix` | `Flask/tasks/energy_tasks.py` | `Flask/modules/economic/routes_energy.py` |  |  |
| `energy:odre:_meta` | `Flask/tasks/energy_tasks.py` | `Flask/modules/economic/routes_energy.py` |  |  |
| `energy:odre:balance` | `Flask/tasks/energy_tasks.py` | `Flask/modules/economic/routes_energy.py` |  |  |
| `energy:odre:biomethane` | `Flask/tasks/energy_tasks.py` | `Flask/modules/economic/routes_energy.py` |  |  |
| `energy:odre:carbon_trend` | `Flask/tasks/energy_tasks.py` | `Flask/modules/economic/routes_energy.py`, `Flask/services/data_snapshot.py`, `Flask/tasks/energy_tasks.py` |  |  |
| `energy:odre:forecast` | `Flask/tasks/energy_tasks.py` | `Flask/modules/economic/routes_energy.py` |  |  |
| `energy:odre:gas_storage` | `Flask/tasks/energy_tasks.py` | `Flask/modules/economic/routes_energy.py` |  |  |
| `energy:odre:latest` | `Flask/tasks/energy_tasks.py` | `Flask/modules/economic/routes_energy.py` |  |  |
| `energy:odre:mix` | `Flask/tasks/energy_tasks.py` | `Flask/modules/economic/routes_energy.py`, `Flask/services/data_snapshot.py` |  |  |
| `energy:odre:regional` | `Flask/tasks/energy_tasks.py` | `Flask/modules/economic/routes_energy.py` |  |  |
| `energy:owid:*` (partiel) | `Flask/tasks/energy_tasks.py` | `Flask/archiviste_v4/clients/energy_history_client.py`, `Flask/modules/economic/routes_energy.py` |  |  |
| `energy:owid:_index` | `Flask/tasks/energy_tasks.py` | `Flask/archiviste_v4/clients/energy_history_client.py` |  |  |
| `energy:owid:g7ru` | `Flask/tasks/energy_tasks.py` | `Flask/modules/economic/routes_energy.py`, `Flask/services/data_snapshot.py`, `Flask/tasks/energy_tasks.py` |  |  |
| `energy:owid:g7ru_full` | `Flask/tasks/energy_tasks.py` | `Flask/tasks/energy_tasks.py` |  |  |

### `env:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `env:airquality:summary` | `Flask/tasks/environmental_tasks.py` | `Flask/modules/satellite/environmental_routes.py`, `Flask/tasks/environmental_tasks.py` |  |  |
| `env:ocean:status` | `Flask/tasks/environmental_tasks.py` | `Flask/modules/satellite/environmental_routes.py` |  |  |
| `env:ocean:summary` | `Flask/tasks/environmental_tasks.py` | `Flask/modules/satellite/environmental_routes.py`, `Flask/tasks/environmental_tasks.py` |  |  |
| `env:snow:summary` | `Flask/tasks/environmental_tasks.py` | `Flask/modules/satellite/environmental_routes.py`, `Flask/tasks/environmental_tasks.py` |  |  |
| `env:water:summary` | `Flask/tasks/environmental_tasks.py` | `Flask/modules/satellite/environmental_routes.py`, `Flask/tasks/environmental_tasks.py` |  |  |
| `env:water_stress:global` | `Flask/modules/satellite/environmental_routes.py` | `Flask/modules/satellite/environmental_routes.py` |  | 86400 |

### `eurostat:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `eurostat:*:*:*` (partiel) | via `eurostat:hicp:*:annual:v4` | — | `Flask/fluxStrategiques/data_collector.py` |  |
| `eurostat:eu_dashboard` | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_eurostat.py`, `Flask/modules/economic/routes_macro.py`, `Flask/modules/investo_meter/service.py`, `Flask/tasks/scheduled_tasks.py` |  |  |
| `eurostat:hicp:*:annual:v4` (partiel) | `Flask/tasks/scheduled_tasks.py` | `Flask/tasks/scheduled_tasks.py` |  |  |
| `eurostat:hicp:*:levels:v1` (partiel) | `Flask/tasks/scheduled_tasks.py` | `Flask/tasks/scheduled_tasks.py` |  |  |

### `event_detector:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `event_detector:last_article_id` | `Flask/tasks/event_detector_tasks.py` | `Flask/tasks/event_detector_tasks.py` |  | 7 * 86400 |
| `event_detector:pending` | `Flask/tasks/event_detector_tasks.py` | `Flask/tasks/event_detector_tasks.py` |  | 2 * CORROBORATION_HOURS * 3600 |

### `flux:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `flux:alerts:last_run` | `Flask/tasks/scheduled_tasks.py` | `Flask/fluxStrategiques/app_integration.py` |  |  |
| `flux:carry:ak:closing_indices` | `Flask/tasks/scheduled_tasks.py` | — |  |  |
| `flux:carry:ak:futures:*` (partiel) | `Flask/tasks/scheduled_tasks.py` | — |  |  |
| `flux:gdelt:alerts:*` (partiel) | `Flask/fluxStrategiques/app_integration.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/fluxStrategiques/app_integration.py` |  |  |
| `flux:gdelt:news:*` (partiel) | `Flask/fluxStrategiques/app_integration.py` | `Flask/fluxStrategiques/app_integration.py` |  |  |
| `flux:gdelt:risk:*` (partiel) | `Flask/fluxStrategiques/app_integration.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/fluxStrategiques/alerts_generator.py`, `Flask/fluxStrategiques/analytics/risk_aggregator.py`, `Flask/fluxStrategiques/app_integration.py`, `Flask/modules/tradebot/decision_framework.py`, `Flask/tasks/maslow_tasks.py`, `Flask/tasks/scheduled_tasks.py` |  |  |
| `flux:hhi:latest` | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/tradebot/decision_framework.py` |  |  |
| `flux:hhi_temporal:*` (partiel) | `Flask/tasks/scheduled_tasks.py` | `Flask/fluxStrategiques/app_integration.py`, `Flask/modules/game_theory/data_bridge.py`, `Flask/modules/tradebot/decision_framework.py`, `Flask/tasks/scheduled_tasks.py` |  |  |
| `flux:indices:global` | `Flask/tasks/scheduled_tasks.py` | — |  |  |
| `flux:indices:strategic` | `Flask/tasks/scheduled_tasks.py` | — |  |  |
| `flux:indices:strategic:*` (partiel) | `Flask/tasks/scheduled_tasks.py` | — |  |  |
| `flux:macro:fred:bankrate` | `Flask/modules/economic/routes_macro.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_macro.py` |  |  |
| `flux:macro:fred:breakeven` | `Flask/modules/economic/routes_macro.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/modules/tradebot/decision_framework.py` |  |  |
| `flux:macro:fred:carry_rates` | `Flask/tasks/scheduled_tasks.py` | `Flask/tasks/scheduled_tasks.py` |  |  |
| `flux:macro:fred:commodities` | `Flask/tasks/scheduled_tasks.py` | `Flask/fluxStrategiques/app_integration.py` |  |  |
| `flux:macro:fred:consumer` | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_macro.py` |  |  |
| `flux:macro:fred:cpi_components` | `Flask/tasks/scheduled_tasks.py` | `Flask/tasks/scheduled_tasks.py` |  |  |
| `flux:macro:fred:credit` | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_macro.py` |  |  |
| `flux:macro:fred:energy` | `Flask/tasks/scheduled_tasks.py` | `Flask/tasks/energy_tasks.py`, `Flask/tasks/scheduled_tasks.py` |  |  |
| `flux:macro:fred:fed_policy` | `Flask/modules/economic/routes_macro.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/modules/tradebot/decision_framework.py` |  |  |
| `flux:macro:fred:group:*` (partiel) | `Flask/fluxStrategiques/app_integration.py` | `Flask/fluxStrategiques/app_integration.py` |  |  |
| `flux:macro:fred:harpex` | `Flask/tasks/pattern_tasks.py` | — |  | 86400 |
| `flux:macro:fred:housing` | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_macro.py` |  |  |
| `flux:macro:fred:labor_debt` | `Flask/modules/economic/routes_macro.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_macro.py` |  |  |
| `flux:macro:fred:manufacturing` | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_macro.py` |  |  |
| `flux:macro:fred:real_rates` | `Flask/modules/economic/routes_macro.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/modules/tradebot/decision_framework.py`, `Flask/modules/tradebot/v2_inputs.py` |  |  |
| `flux:macro:fred:risk` | `Flask/tasks/scheduled_tasks.py` | `Flask/fluxStrategiques/app_integration.py`, `Flask/fluxStrategiques/indicators/stress_index.py`, `Flask/lib/omega_resonance.py`, `Flask/modules/economic/routes_macro.py`, `Flask/modules/game_theory/economic_coupling.py`, `Flask/services/data_snapshot.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/lib/omega_resonance.py` |  |
| `flux:macro:fred:series:*` (partiel) | `Flask/fluxStrategiques/app_integration.py` | `Flask/fluxStrategiques/app_integration.py` |  |  |
| `flux:macro:fred:snapshot` | `Flask/tasks/scheduled_tasks.py` | `Flask/fluxStrategiques/app_integration.py`, `Flask/modules/economic/routes_macro.py`, `Flask/tasks/scheduled_tasks.py` |  |  |
| `flux:macro:fred:sovereign_bonds` | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_macro.py`, `Flask/tasks/scheduled_tasks.py` |  |  |
| `flux:macro:fred:tic` | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_macro.py`, `Flask/modules/game_theory/economic_coupling.py` |  |  |
| `flux:macro:fred:trade` | `Flask/modules/economic/routes_macro.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/fluxStrategiques/app_integration.py`, `Flask/modules/economic/routes_macro.py` |  |  |
| `flux:macro:fred:treasury_curve` | `Flask/modules/economic/routes_macro.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_macro.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/lib/omega_resonance.py` |  |
| `flux:macro:gdelt:risk` | `Flask/tasks/maslow_tasks.py` | `Flask/fluxStrategiques/indicators/stress_index.py` |  | 50400 |
| `flux:prices:ak:futures:*` (partiel) | `Flask/fluxStrategiques/app_integration.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/fluxStrategiques/app_integration.py`, `Flask/tasks/scheduled_tasks.py` |  |  |
| `flux:prices:ak:futures:all` | `Flask/tasks/scheduled_tasks.py` | `Flask/fluxStrategiques/app_integration.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/fluxStrategiques/data_collector.py` |  |
| `flux:prices:ak:index:*` (partiel) | `Flask/fluxStrategiques/app_integration.py` | `Flask/fluxStrategiques/app_integration.py` |  |  |
| `flux:prices:ak:main_indices` | `Flask/tasks/scheduled_tasks.py` | `Flask/fluxStrategiques/app_integration.py`, `Flask/modules/tradebot/pending_orders.py`, `Flask/tasks/scheduled_tasks.py`, `Flask/tasks/tradebot_tasks.py` | `Flask/fluxStrategiques/data_collector.py` |  |
| `flux:prices:ak:material:*` (partiel) | `Flask/fluxStrategiques/app_integration.py` | `Flask/fluxStrategiques/app_integration.py` |  |  |
| `flux:prices:ak:stock:*` (partiel) | `Flask/fluxStrategiques/app_integration.py` | `Flask/fluxStrategiques/app_integration.py` |  |  |
| `flux:prices:ak:summary` | `Flask/tasks/scheduled_tasks.py` | `Flask/fluxStrategiques/app_integration.py` |  |  |
| `flux:prices:av:*` (partiel) | `Flask/fluxStrategiques/app_integration.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/fluxStrategiques/app_integration.py`, `Flask/tasks/scheduled_tasks.py` |  |  |
| `flux:prices:av:etf:*` (partiel) | `Flask/tasks/scheduled_tasks.py` | — |  |  |
| `flux:prices:av:forex:*_*` (partiel) | `Flask/fluxStrategiques/app_integration.py` | `Flask/fluxStrategiques/app_integration.py` |  |  |
| `flux:prices:yf:*` (partiel) | `Flask/fluxStrategiques/app_integration.py` | `Flask/fluxStrategiques/app_integration.py`, `Flask/lib/omega_resonance.py` |  |  |
| `flux:prices:yf:all_indices` | `Flask/tasks/scheduled_tasks.py` | `Flask/fluxStrategiques/app_integration.py`, `Flask/services/data_snapshot.py`, `Flask/tasks/scheduled_tasks.py` |  |  |
| `flux:prices:yf:all_materials` | `Flask/tasks/scheduled_tasks.py` | `Flask/fluxStrategiques/app_integration.py`, `Flask/lib/omega_resonance.py`, `Flask/services/data_snapshot.py`, `Flask/tasks/scheduled_tasks.py` |  |  |
| `flux:prices:yf:commodity:*` (partiel) | `Flask/fluxStrategiques/app_integration.py` | `Flask/fluxStrategiques/app_integration.py`, `Flask/lib/omega_resonance.py`, `Flask/tasks/scheduled_tasks.py` |  |  |
| `flux:prices:yf:hist:*:*` (partiel) | `Flask/fluxStrategiques/app_integration.py` | `Flask/fluxStrategiques/app_integration.py` |  |  |
| `flux:prices:yf:index:*` (partiel) | `Flask/fluxStrategiques/app_integration.py` | `Flask/fluxStrategiques/app_integration.py` |  |  |
| `flux:prices:yf:sox` | `Flask/tasks/pattern_tasks.py` | — |  | 7200 |
| `flux:prices:yf:stock:*` (partiel) | `Flask/fluxStrategiques/app_integration.py` | `Flask/fluxStrategiques/app_integration.py` |  |  |
| `flux:risk:*` (partiel) | via `flux:risk:*:*` | `Flask/lib/omega_graph.py`, `Flask/lib/omega_resonance.py`, `Flask/modules/investo_meter/service.py`, `Flask/services/data_snapshot.py` |  |  |
| `flux:risk:*:*` (partiel) | `Flask/fluxStrategiques/app_integration.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/fluxStrategiques/app_integration.py`, `Flask/modules/tradebot/decision_framework.py`, `Flask/tasks/scheduled_tasks.py` |  |  |
| `flux:risk:*:EU27` (partiel) | via `flux:risk:*:*` | `Flask/fluxStrategiques/alerts_generator.py`, `Flask/modules/economic/routes_macro.py`, `Flask/modules/investo_meter/service.py` | `Flask/archiviste_v4/routes/api_routes.py` |  |
| `flux:trade:comtrade:*` (partiel) | `Flask/tasks/scheduled_tasks.py` | `Flask/fluxStrategiques/app_integration.py`, `Flask/modules/economic/routes_macro.py` |  |  |
| `flux:trade:comtrade:NEODYMIUM` | via `flux:trade:comtrade:*` | `Flask/fluxStrategiques/app_integration.py` |  |  |

### `fred:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `fred:*:latest` (partiel) | `Flask/tasks/pattern_tasks.py` | — |  | 86400 |

### `funds:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `funds:holdings:*` (partiel) | `Flask/tasks/scheduled_tasks.py` | `Flask/lib/omega_directions.py`, `Flask/tasks/scheduled_tasks.py` |  |  |

### `futures:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `futures:curve:*` (partiel) | `Flask/tasks/pattern_tasks.py` | `Flask/modules/tradebot/decision_framework.py` |  | 86400 |

### `game_theory:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `game_theory:*:latest` (partiel) | `Flask/modules/economic/routes_macro.py`, `Flask/modules/game_theory/custom_scenarios.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_macro.py`, `Flask/modules/tradebot/decision_framework.py`, `Flask/oracle/game_theory_bridge.py`, `Flask/oracle/routes.py`, `Flask/tasks/scheduled_tasks.py` |  |  |
| `game_theory:*:llm_context` (partiel) | `Flask/tasks/scheduled_tasks.py` | — |  |  |
| `game_theory:aggregate:ignorance` | `Flask/tasks/scheduled_tasks.py` | `Flask/oracle/fusion_engine.py` |  |  |
| `game_theory:aggregate:metrics` | `Flask/tasks/scheduled_tasks.py` | `Flask/oracle/routes.py` |  |  |
| `game_theory:all:llm_context` | `Flask/tasks/scheduled_tasks.py` | — |  |  |
| `game_theory:conflicts:latest` | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_macro.py` |  |  |
| `game_theory:kashmir:latest` | `Flask/services/data_snapshot.py` | `Flask/modules/investo_meter/service.py`, `Flask/services/data_snapshot.py` | `Flask/services/data_snapshot.py` |  |
| `game_theory:ormuz:latest` | `Flask/services/data_snapshot.py` | `Flask/modules/investo_meter/service.py`, `Flask/services/data_snapshot.py` | `Flask/services/data_snapshot.py` |  |
| `game_theory:red_sea:latest` | `Flask/services/data_snapshot.py` | `Flask/modules/investo_meter/service.py`, `Flask/services/data_snapshot.py` | `Flask/services/data_snapshot.py` |  |
| `game_theory:taiwan:latest` | `Flask/services/data_snapshot.py` | `Flask/modules/game_theory/data_bridge.py`, `Flask/modules/investo_meter/service.py`, `Flask/services/data_snapshot.py` | `Flask/services/data_snapshot.py` |  |

### `gdelt:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `gdelt:tone:strategic_access` | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/tradebot/decision_framework.py` |  |  |

### `geo:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `geo:*` (partiel) | — | — | `Flask/modules/tradebot/replay_v2.py`, `Flask/modules/tradebot/v2_inputs.py` |  |

### `geo_narrative:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `geo_narrative:last_computed` | `Flask/geo_narrative_analyzer.py` | — |  | 86400 |
| `geo_narrative:patterns:*:*` (partiel) | `Flask/geo_narrative_analyzer.py` | `Flask/geo_narrative_analyzer.py`, `Flask/modules/geopolitical/routes.py` |  | 14400 |
| `geo_narrative:patterns:7:2` | via `geo_narrative:patterns:*:*` | `Flask/celery_app.py`, `Flask/lib/omega_graph.py` |  |  |

### `grid:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `grid:code` | — | `Flask/modules/satellite/services/s2_acquisitions.py` |  |  |

### `gt:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `gt:*` (partiel) | — | — | `Flask/modules/tradebot/replay_v2.py`, `Flask/modules/tradebot/v2_inputs.py` |  |

### `ia:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `ia:report_inputs:*` (partiel) | `Flask/tasks/ia_tasks.py` | `Flask/tasks/ia_tasks.py` |  | INPUTS_TTL |
| `ia:reports:latest_meta` | — | `Flask/tasks/editorial_tasks.py` |  |  |

### `ifs:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `ifs:*:*` (partiel) | `Flask/modules/economic/connectors/imf_connector.py` | `Flask/modules/economic/connectors/imf_connector.py` |  | 7200 |

### `imf:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `imf:*` (partiel) | `Flask/modules/economic/connectors/imf_connector.py` | `Flask/modules/economic/connectors/imf_connector.py` |  | ttl |
| `imf:_dataflow_list` | `Flask/modules/economic/connectors/imf_connector.py` | `Flask/modules/economic/connectors/imf_connector.py` |  | self._DATAFLOW_CACHE_TTL |
| `imf:dataflow_resolved:*` (partiel) | `Flask/modules/economic/connectors/imf_connector.py` | `Flask/modules/economic/connectors/imf_connector.py` |  | self._DATAFLOW_CACHE_TTL |

### `investo:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `investo:alerts` | `Flask/modules/investo_meter/service.py`, `Flask/tasks/investo_tasks.py` | `Flask/modules/investo_meter/routes.py`, `Flask/modules/investo_meter/service.py` |  | 10800, 1800 |
| `investo:alerts:meta` | `Flask/tasks/investo_tasks.py` | `Flask/modules/investo_meter/routes.py`, `Flask/modules/investo_meter/service.py` |  | 10800 |
| `investo:asset:*` (partiel) | `Flask/modules/investo_meter/service.py` | `Flask/modules/investo_meter/service.py` |  | 1800 if known else 120 |
| `investo:assets:all` | `Flask/modules/investo_meter/service.py` | `Flask/modules/investo_meter/routes.py`, `Flask/modules/investo_meter/service.py` |  | 10800 |
| `investo:causalgraph:*` (partiel) | `Flask/modules/investo_meter/service.py` | `Flask/modules/investo_meter/service.py` |  | 300 if sc.get('provisional') else 1800 |
| `investo:conflict_index` | `Flask/tasks/investo_tasks.py` | `Flask/celery_app.py`, `Flask/lib/omega_graph.py`, `Flask/tasks/investo_tasks.py` |  | ci.REDIS_TTL |
| `investo:countries` | `Flask/modules/investo_meter/service.py` | `Flask/celery_app.py`, `Flask/modules/investo_meter/routes.py`, `Flask/modules/investo_meter/service.py` |  | 10800 |
| `investo:country:*` (partiel) | `Flask/modules/investo_meter/service.py` | `Flask/modules/investo_meter/service.py` |  | 3600 |
| `investo:emerging_signals` | `Flask/modules/investo_meter/service.py` | `Flask/modules/investo_meter/routes.py`, `Flask/modules/investo_meter/service.py` |  | 9000 |
| `investo:eurostat_manuf` | `Flask/modules/investo_meter/service.py` | `Flask/modules/investo_meter/service.py` |  | 21600 |
| `investo:facteur_z` | `Flask/modules/investo_meter/service.py` | `Flask/lib/omega_graph.py`, `Flask/lib/omega_resonance.py`, `Flask/modules/game_theory/data_bridge.py`, `Flask/modules/investo_meter/routes.py`, `Flask/modules/investo_meter/service.py`, `Flask/modules/weak_signals/recorders.py`, `Flask/rag_indexer.py`, `Flask/services/data_snapshot.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/lib/facteur_z.py` | 10800 |
| `investo:facteur_z:history` | `Flask/tasks/investo_tasks.py` | `Flask/lib/facteur_z.py`, `Flask/modules/game_theory/data_bridge.py`, `Flask/tasks/investo_tasks.py`, `Flask/tasks/scheduled_tasks.py` |  | 86400 * 5 |
| `investo:fdi:*` (partiel) | `Flask/modules/investo_meter/service.py` | `Flask/modules/investo_meter/service.py` |  | 86400 |
| `investo:fx:eur` | `Flask/modules/investo_meter/service.py` | `Flask/modules/investo_meter/routes.py`, `Flask/modules/investo_meter/service.py` |  | 6 * 3600 |
| `investo:heatmap` | `Flask/modules/investo_meter/service.py` | `Flask/modules/investo_meter/routes.py`, `Flask/modules/investo_meter/service.py` |  | 7200 |
| `investo:heatmap:prev` | `Flask/modules/investo_meter/service.py` | `Flask/modules/investo_meter/service.py` |  | 14400 |
| `investo:history:*` (partiel) | `Flask/modules/investo_meter/service.py`, `Flask/tasks/investo_tasks.py` | `Flask/lib/omega_resonance.py`, `Flask/modules/investo_meter/service.py` |  | 7200, HISTORY_TTL |
| `investo:insight:daily` | `Flask/modules/investo_meter/service.py` | `Flask/modules/investo_meter/routes.py`, `Flask/modules/investo_meter/service.py`, `Flask/modules/tradebot/decision_framework.py`, `Flask/rag_indexer.py` |  | 28800 |
| `investo:macro_pulse` | `Flask/modules/investo_meter/service.py` | `Flask/modules/investo_meter/routes.py`, `Flask/modules/investo_meter/service.py` |  | 9000 |
| `investo:portfolio:*` (partiel) | `Flask/modules/investo_meter/service.py` | `Flask/modules/investo_meter/service.py` |  | 900 |
| `investo:press:*` (partiel) | `Flask/modules/investo_meter/service.py` | `Flask/modules/investo_meter/service.py` |  | 300, ttl |
| `investo:reports:history` | `Flask/modules/investo_meter/service.py` | `Flask/modules/investo_meter/service.py`, `Flask/modules/tradebot/decision_framework.py`, `Flask/tasks/snapshot_tasks.py` | `Flask/modules/investo_meter/service.py` | 86400 * 7 |
| `investo:risk_history` | `Flask/modules/investo_meter/service.py` | `Flask/modules/investo_meter/routes.py`, `Flask/modules/investo_meter/service.py` |  | 7200 |
| `investo:risk_snapshots` | `Flask/modules/investo_meter/service.py` | `Flask/modules/investo_meter/routes.py`, `Flask/modules/investo_meter/service.py` |  | 86400 * 200 |
| `investo:sector:*` (partiel) | `Flask/modules/investo_meter/service.py` | `Flask/modules/investo_meter/service.py` |  | 3600 |
| `investo:sector_sentiment` | `Flask/modules/investo_meter/service.py` | `Flask/modules/investo_meter/routes.py`, `Flask/modules/investo_meter/service.py` |  | 9000 |
| `investo:stamps` | `Flask/modules/investo_meter/service.py` | `Flask/lib/data_catalog.py` |  |  |
| `investo:supplychain:*` (partiel) | `Flask/modules/investo_meter/service.py` | `Flask/modules/investo_meter/service.py` |  | 300 if result['provisional'] else 3600 |
| `investo:touch:*` (partiel) | `Flask/modules/investo_meter/service.py` | — |  | 3600 |
| `investo:user:*:*` (partiel) | via `investo:user:*:portfolio` | `Flask/modules/auth/account_service.py` |  |  |
| `investo:user:*:portfolio` (partiel) | `Flask/modules/investo_meter/service.py` | `Flask/modules/investo_meter/service.py` |  | 86400 * 90 |
| `investo:user:*:settings` (partiel) | `Flask/modules/investo_meter/service.py` | `Flask/modules/investo_meter/service.py` |  | 86400 * 90 |
| `investo:user:*:watchlist` (partiel) | `Flask/modules/investo_meter/service.py` | `Flask/modules/investo_meter/service.py` |  | 86400 * 90 |
| `investo:weak_signals` | `Flask/modules/investo_meter/service.py` | `Flask/modules/investo_meter/routes.py`, `Flask/modules/investo_meter/service.py` |  | 10800 |
| `investo:wikidata:*` (partiel) | `Flask/modules/investo_meter/service.py` | `Flask/modules/investo_meter/service.py`, `Flask/tasks/investo_tasks.py` |  | 300, 3600, 86400 |

### `lightning:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `lightning:geojson` | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/geopolitical/lightning_routes.py`, `Flask/tasks/scheduled_tasks.py` |  |  |
| `lightning:health` | `Flask/tasks/scheduled_tasks.py` | — |  |  |
| `lightning:last_snapshot_ts` | `Flask/tasks/scheduled_tasks.py` | `Flask/tasks/scheduled_tasks.py` |  |  |

### `llm:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `llm:rpm:*` (partiel) | `Flask/services/llm_routes.py` | `Flask/services/llm_routes.py` | `Flask/services/llm_routes.py` |  |
| `llm:usage:*` (partiel) | `Flask/services/llm_usage.py` | `Flask/services/llm_usage.py` |  |  |

### `lock:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `lock:ia_report:*:*` (partiel) | — | — | `Flask/tasks/ia_tasks.py` | 600 |
| `lock:politico_scan` | `Flask/modules/politico_meter/routes.py` | — |  | 300 |
| `lock:translate:*:*` (partiel) | `Flask/tasks/translation_tasks.py` | — |  | 300 |

### `logistics:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `logistics:freight_tension:history` | `Flask/tasks/scheduled_tasks.py` | `Flask/tasks/scheduled_tasks.py` |  |  |
| `logistics:freight_tension:latest` | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/game_theory/data_bridge.py`, `Flask/modules/investo_meter/service.py` |  |  |

### `lsi:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `lsi:inertia:projections` | `Flask/services/data_snapshot.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_macro.py`, `Flask/services/data_snapshot.py` | `Flask/services/data_snapshot.py` |  |
| `lsi:rss:signals` | `Flask/services/data_snapshot.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_macro.py`, `Flask/modules/game_theory/data_bridge.py`, `Flask/services/data_snapshot.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/services/data_snapshot.py` |  |
| `lsi:transit:history` | `Flask/tasks/scheduled_tasks.py` | `Flask/tasks/scheduled_tasks.py` |  |  |
| `lsi:transit:volumes` | `Flask/services/data_snapshot.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_macro.py`, `Flask/modules/game_theory/data_bridge.py`, `Flask/services/data_snapshot.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/services/data_snapshot.py` |  |

### `map:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `map:ais:queued` | `Flask/modules/geopolitical/traffic_routes.py` | — |  | 120 |
| `map:clouds:grid` | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/satellite/weather_routes.py` |  |  |
| `map:conflicts:geojson` | `Flask/tasks/scheduled_tasks.py` | `Flask/celery_app.py`, `Flask/modules/game_theory/data_bridge.py`, `Flask/modules/geopolitical/signals_routes.py`, `Flask/modules/investo_meter/service.py`, `Flask/tasks/scheduled_tasks.py` |  |  |
| `map:earthquakes:geojson` | `Flask/tasks/scheduled_tasks.py` | `Flask/celery_app.py`, `Flask/modules/geopolitical/earthquake_routes.py` |  |  |
| `map:earthquakes:queued` | `Flask/modules/geopolitical/earthquake_routes.py` | — |  | 120 |
| `map:firms:grid` | `Flask/tasks/scheduled_tasks.py` | `Flask/lib/omega_collector.py`, `Flask/modules/satellite/routes_firms.py`, `Flask/modules/satellite/routes_sources_health.py`, `Flask/tasks/scheduled_tasks.py` |  |  |
| `map:firms:queued` | `Flask/modules/satellite/routes_firms.py` | — |  | 120 |
| `map:firms:status` | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/satellite/routes_firms.py`, `Flask/modules/satellite/routes_sources_health.py` |  |  |
| `map:maritime:passages` | — | `Flask/tasks/scheduled_tasks.py` |  |  |
| `map:market_anomalies:geojson` | `Flask/tasks/scheduled_tasks.py` | `Flask/fluxStrategiques/indicators/stress_index.py`, `Flask/modules/geopolitical/signals_routes.py`, `Flask/tasks/scheduled_tasks.py` |  |  |
| `map:market_anomalies:queued` | `Flask/modules/geopolitical/signals_routes.py` | — |  | 120 |
| `map:opensky:queued` | `Flask/modules/geopolitical/traffic_routes.py` | — |  | 120 |
| `map:rss_geo:geojson:*:*` (partiel) | `Flask/modules/geopolitical/signals_routes.py` | `Flask/modules/geopolitical/signals_routes.py` |  |  |
| `map:safecast:geojson` | `Flask/modules/geopolitical/signals_routes.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/modules/geopolitical/signals_routes.py` |  |  |
| `map:weather:stations` | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/satellite/weather_routes.py` |  |  |
| `map:who:geojson` | `Flask/modules/geopolitical/signals_routes.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/modules/geopolitical/signals_routes.py` |  |  |
| `map:wind:grid` | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/satellite/weather_routes.py` |  |  |

### `market:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `market:tickers:latest` | — | `Flask/modules/game_theory/economic_coupling.py` |  |  |

### `markets:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `markets:us:latest` | `Flask/tasks/pattern_tasks.py` | — |  | _DAILY_TTL |

### `maslow:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `maslow:*:history` (partiel) | `Flask/tasks/maslow_tasks.py` | `Flask/modules/maslow/routes.py`, `Flask/modules/tradebot/decision_framework.py`, `Flask/tasks/maslow_tasks.py` |  |  |
| `maslow:*:level_*` (partiel) | `Flask/tasks/maslow_tasks.py` | `Flask/modules/maslow/routes.py` |  | _REDIS_TTL |
| `maslow:*:pyramid` (partiel) | `Flask/tasks/maslow_tasks.py` | `Flask/modules/maslow/routes.py`, `Flask/modules/tradebot/decision_framework.py` |  | _REDIS_TTL |
| `maslow:*:warming_lock` (partiel) | `Flask/modules/maslow/routes.py` | — |  | 300 |
| `maslow:fr:dares` | `Flask/tasks/maslow_tasks.py` | — |  | 604800 |
| `maslow:fr:dvf` | `Flask/tasks/maslow_tasks.py` | — |  | 604800 |
| `maslow:fr:etat_civil` | `Flask/tasks/maslow_tasks.py` | — |  | 2592000 |
| `maslow:fr:pyramid` | via `maslow:*:pyramid` | `Flask/services/data_snapshot.py` |  |  |
| `maslow:fr:rss_social` | `Flask/tasks/maslow_tasks.py` | — |  | 86400 |
| `maslow:fr:social_sentiment` | `Flask/tasks/maslow_tasks.py` | — |  | 14400 |
| `maslow:us:social_sentiment` | `Flask/tasks/maslow_tasks.py` | — |  | 14400 |

### `mecanisme:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `mecanisme:cascade` | `Flask/lib/omega_directions.py` | — |  |  |
| `mecanisme:orientation` | `Flask/lib/omega_directions.py` | — |  |  |
| `mecanisme:taux` | `Flask/lib/omega_directions.py` | — |  |  |

### `news:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `news:*` (partiel) | — | `Flask/modules/tradebot/v2_inputs.py` | `Flask/modules/tradebot/v2_inputs.py` |  |

### `oil:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `oil:refineries:events` | `Flask/tasks/refining_tasks.py` | `Flask/modules/economic/routes_refining.py` |  | 10800 |
| `oil:refineries:geojson` | `Flask/tasks/refining_tasks.py` | `Flask/modules/economic/routes_refining.py` |  | 604800 |
| `oil:refineries:list` | `Flask/tasks/refining_tasks.py` | `Flask/modules/economic/routes_refining.py` |  | 604800 |
| `oil:refineries:summary` | `Flask/tasks/refining_tasks.py` | `Flask/modules/economic/routes_refining.py` |  | 604800 |
| `oil:refining:history` | `Flask/tasks/refining_tasks.py` | `Flask/modules/economic/routes_refining.py` |  | 10800 |
| `oil:refining:overview` | `Flask/tasks/refining_tasks.py` | `Flask/modules/economic/routes_refining.py`, `Flask/tasks/editorial_tasks.py` |  | 10800 |

### `omega:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `omega:*` (partiel) | `Flask/tasks/event_detector_tasks.py` | — |  |  |
| `omega:adaptive_thresholds` | `Flask/lib/omega_engine.py` | `Flask/lib/omega_engine.py`, `Flask/modules/core/omega_routes.py` |  |  |
| `omega:alert_accuracy` | `Flask/lib/omega_engine.py` | `Flask/lib/omega_engine.py`, `Flask/modules/core/omega_routes.py` |  |  |
| `omega:correlation_stability:*` (partiel) | `Flask/lib/omega_resonance.py` | — |  |  |
| `omega:country_signal:history` | `Flask/lib/omega_country_signal.py` | `Flask/lib/omega_country_signal.py` |  |  |
| `omega:country_signal:today` | `Flask/lib/omega_country_signal.py` | `Flask/lib/omega_country_signal.py` |  |  |
| `omega:directions` | `Flask/lib/omega_directions.py` | `Flask/modules/tradebot/concentration.py`, `Flask/modules/tradebot/decision_framework.py`, `Flask/modules/tradebot/v2_inputs.py`, `Flask/tasks/tradebot_tasks.py` | `Flask/rag_indexer.py` |  |
| `omega:ds_agent_report` | `Flask/modules/core/omega_routes.py`, `Flask/tasks/ds_agent_tasks.py` | `Flask/lib/omega_graph.py`, `Flask/modules/core/omega_routes.py`, `Flask/modules/tradebot/decision_framework.py`, `Flask/rag_indexer.py`, `Flask/tasks/ds_agent_tasks.py`, `Flask/tasks/editorial_tasks.py`, `Flask/tasks/snapshot_tasks.py` |  | 7200 |
| `omega:escalation_log` | `Flask/lib/omega_engine.py` | `Flask/lib/omega_engine.py` |  |  |
| `omega:latest` | `Flask/tasks/scheduled_tasks.py` | `Flask/lib/intelligence_engine.py`, `Flask/lib/omega_directions.py`, `Flask/lib/omega_engine.py`, `Flask/lib/omega_graph.py`, `Flask/modules/investo_meter/service.py`, `Flask/modules/tradebot/decision_framework.py`, `Flask/tasks/event_detector_tasks.py`, `Flask/tasks/oracle_tasks.py` |  | 1800 |
| `omega:network_graph` | `Flask/modules/core/omega_routes.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/archiviste_v4/routes/api_routes.py`, `Flask/modules/core/omega_routes.py`, `Flask/modules/tradebot/decision_framework.py`, `Flask/modules/weak_signals/recorders.py` |  |  |
| `omega:node_history` | `Flask/lib/omega_resonance_scorer.py` | `Flask/lib/omega_resonance_scorer.py` |  |  |
| `omega:non_resonances` | `Flask/lib/omega_graph.py` | `Flask/lib/omega_graph.py` |  |  |
| `omega:report_causal_chains` | `Flask/services/report_generator.py` | `Flask/lib/omega_graph.py`, `Flask/modules/tradebot/decision_framework.py`, `Flask/services/report_text.py` |  | 21600 |
| `omega:resonance:correlations` | `Flask/lib/omega_resonance.py` | `Flask/lib/omega_engine.py`, `Flask/lib/omega_graph.py`, `Flask/lib/omega_resonance.py`, `Flask/lib/omega_resonance_scorer.py`, `Flask/modules/core/omega_routes.py`, `Flask/modules/tradebot/tradebot_tools.py` |  |  |
| `omega:resonance:score` | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/core/omega_routes.py`, `Flask/tasks/editorial_tasks.py`, `Flask/tasks/snapshot_tasks.py` |  | 1800 |
| `omega:resonance:series:*` (partiel) | `Flask/lib/omega_resonance.py` | `Flask/lib/omega_resonance.py` |  |  |
| `omega:risk_level:last` | `Flask/tasks/scheduled_tasks.py` | `Flask/lib/omega_engine.py`, `Flask/tasks/scheduled_tasks.py` |  | 3600 |
| `omega:signal:*` (partiel) | via `omega:*` | `Flask/modules/satellite/environmental_routes.py`, `Flask/rag_indexer.py` |  |  |
| `omega:signal:air_quality` | `Flask/tasks/environmental_tasks.py` | — |  |  |
| `omega:signal:energy_france_co2` | `Flask/tasks/energy_tasks.py` | `Flask/rag_indexer.py` |  |  |
| `omega:signal:gas_storage_france` | `Flask/tasks/energy_tasks.py` | `Flask/rag_indexer.py` |  |  |
| `omega:signal:ocean_state` | `Flask/tasks/environmental_tasks.py` | — |  |  |
| `omega:signal:snowpack_anomaly` | `Flask/tasks/environmental_tasks.py` | — |  |  |
| `omega:signal:water_stress` | `Flask/tasks/environmental_tasks.py` | — |  |  |
| `omega:situation:latest` | `Flask/modules/core/omega_routes.py` | `Flask/tasks/editorial_tasks.py`, `Flask/tasks/snapshot_tasks.py` |  | 600 |
| `omega:social_fragility:latest` | `Flask/tasks/scheduled_tasks.py` | `Flask/lib/omega_directions.py` |  |  |

### `openmeteo:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `openmeteo:backoff` | `Flask/tasks/scheduled_tasks.py` | `Flask/tasks/scheduled_tasks.py` |  | 3600 |

### `opensky:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `opensky:*` (partiel) | `Flask/tasks/scheduled_tasks.py` | — |  |  |
| `opensky:europe` | via `opensky:*` | `Flask/lib/omega_collector.py` |  |  |
| `opensky:world` | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/geopolitical/traffic_routes.py` |  |  |

### `oracle:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `oracle:adjusted` | `Flask/tasks/oracle_tasks.py` | `Flask/lib/omega_graph.py`, `Flask/modules/tradebot/decision_framework.py`, `Flask/modules/tradebot/tradebot_tools.py`, `Flask/modules/tradebot/v2_inputs.py`, `Flask/oracle/routes.py` |  |  |
| `oracle:component_stats` | `Flask/oracle/components.py` | `Flask/oracle/components.py` |  |  |
| `oracle:confidence_threshold` | `Flask/tasks/oracle_tasks.py` | `Flask/oracle/scenario_generator.py` | `Flask/tasks/oracle_tasks.py` |  |
| `oracle:domain_precision` | `Flask/tasks/oracle_tasks.py` | `Flask/modules/tradebot/oracle_precision.py`, `Flask/modules/tradebot/tradebot_tools.py` |  |  |
| `oracle:latest` | `Flask/tasks/oracle_tasks.py` | `Flask/lib/omega_graph.py`, `Flask/modules/tradebot/decision_framework.py`, `Flask/modules/tradebot/tradebot_tools.py`, `Flask/modules/tradebot/v2_inputs.py`, `Flask/oracle/routes.py`, `Flask/tasks/oracle_tasks.py` |  |  |
| `oracle:source_weights` | `Flask/tasks/oracle_tasks.py` | `Flask/modules/tradebot/decision_framework.py`, `Flask/modules/tradebot/tradebot_tools.py`, `Flask/oracle/fusion_engine.py`, `Flask/oracle/oracle_db.py`, `Flask/oracle/routes.py`, `Flask/tasks/oracle_tasks.py` |  |  |
| `oracle:tradebot_decisions` | `Flask/tasks/tradebot_tasks.py` | — |  |  |

### `osome:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `osome:dashboard:latest` | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/tradebot/decision_framework.py` |  |  |
| `osome:network:version` | `Flask/osome_cache.py` | `Flask/osome_cache.py` |  |  |
| `osome:pipeline:status` | `Flask/modules/osome/routes.py` | `Flask/modules/osome/routes.py` |  |  |
| `osome:propagation:latest` | `Flask/tasks/scheduled_tasks.py` | — |  |  |
| `osome:stats` | `Flask/modules/osome/routes.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/modules/osome/routes.py` |  |  |
| `osome:watermark:last_analyzed` | — | `Flask/propagation_detector.py` |  |  |

### `partners:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `partners:*:*:*:**` (partiel) | `Flask/modules/economic/connectors/comtrade.py` | `Flask/modules/economic/connectors/comtrade.py` |  | self.SERIES_TTL_S |

### `pattern:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `pattern:analogues:evaluation` | `Flask/modules/pattern_engine/analogues_runner.py` | `Flask/modules/pattern_engine/analogues_runner.py`, `Flask/modules/pattern_engine/routes.py` |  |  |
| `pattern:analogues:latest` | `Flask/modules/pattern_engine/analogues_runner.py` | `Flask/modules/pattern_engine/routes.py` |  |  |
| `pattern:concordance:latest` | `Flask/modules/pattern_engine/concordance.py` | `Flask/modules/investo_meter/service.py`, `Flask/modules/pattern_engine/routes.py`, `Flask/remote_context_builder.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/oracle/scenario_generator.py`, `Flask/services/report_generator.py`, `Flask/tasks/ds_agent_tasks.py` | 1800 |
| `pattern:snapshot:*` (partiel) | `Flask/modules/pattern_engine/snapshot_recorder.py` | — |  | 604800 |
| `pattern:snapshot:latest` | `Flask/modules/pattern_engine/snapshot_recorder.py` | — |  | 3600 |
| `pattern:snapshot:lock` | `Flask/tasks/pattern_tasks.py` | `Flask/tasks/pattern_tasks.py` |  | SNAPSHOT_COOLDOWN |
| `pattern:stats` | `Flask/modules/pattern_engine/concordance.py` | `Flask/modules/pattern_engine/routes.py` |  | 86400 |
| `pattern:validated_chains:recent` | `Flask/tasks/pattern_tasks.py` | — |  | 43200 |

### `pm:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `pm:daily_summary` | `Flask/tasks/politico_tasks.py` | `Flask/modules/tradebot/decision_framework.py` |  | 43200 |

### `politico:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `politico:net_opinion:latest` | `Flask/tasks/politico_tasks.py` | `Flask/modules/tradebot/decision_framework.py` |  | 43200 |
| `politico:scores:latest` | `Flask/tasks/politico_tasks.py` | — |  | 43200 |

### `port:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `port:engine:*` (partiel) | `Flask/modules/satellite/port_engine.py` | `Flask/modules/satellite/port_engine.py` |  |  |
| `port:engine:cycle:*` (partiel) | `Flask/modules/satellite/port_engine.py` | `Flask/modules/satellite/port_engine.py` |  |  |
| `port:nisar_passes:*` (partiel) | `Flask/modules/satellite/routes_ports.py` | `Flask/modules/satellite/routes_ports.py` |  |  |
| `port:occupancy:*` (partiel) | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_macro.py`, `Flask/modules/satellite/routes_ports.py` |  |  |
| `port:occupancy:all` | `Flask/services/data_snapshot.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/modules/economic/routes_macro.py`, `Flask/services/data_snapshot.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/services/data_snapshot.py` |  |
| `port:occupancy:history` | `Flask/lib/port_mask_marking.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/lib/port_mask_marking.py`, `Flask/modules/economic/routes_macro.py`, `Flask/tasks/scheduled_tasks.py` | `Flask/lib/port_mask_marking.py` | HISTORY_TTL |
| `port:watermask:*` (partiel) | `Flask/modules/satellite/port_engine.py` | `Flask/modules/satellite/nisar_check.py`, `Flask/modules/satellite/nisar_occupancy.py`, `Flask/modules/satellite/port_engine.py`, `Flask/modules/satellite/port_masks_check.py`, `Flask/modules/satellite/routes_ports.py` |  |  |
| `port:watermask_check:*` (partiel) | `Flask/modules/satellite/port_engine.py` | `Flask/modules/satellite/nisar_check.py`, `Flask/modules/satellite/nisar_occupancy.py`, `Flask/modules/satellite/port_engine.py`, `Flask/modules/satellite/routes_ports.py` |  |  |

### `press:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `press:country:d:*` (partiel) | `Flask/lib/country_press.py` | `Flask/lib/country_press.py` |  |  |
| `press:country:last_article_id` | `Flask/tasks/event_detector_tasks.py` | `Flask/tasks/event_detector_tasks.py` |  | 7 * 86400 |

### `prices:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `prices:status` | `Flask/modules/archive/prices.py` | — |  |  |
| `prices:yfinance` | — | — | `Flask/modules/archive/prices.py` |  |

### `quote:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `quote:*` (partiel) | — | `Flask/modules/economic/routes_markets.py` |  |  |

### `rag:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `rag:*` (partiel) | `Flask/services/report_text.py` | — |  |  |
| `rag:incremental:domain_idx` | `Flask/tasks/rag_tasks.py` | `Flask/tasks/rag_tasks.py` |  |  |
| `rag:index:doc_count` | `Flask/tasks/rag_tasks.py` | `Flask/modules/core/routes.py`, `Flask/tasks/snapshot_tasks.py` |  | ttl |

### `ratelimit:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `ratelimit:*:*` (partiel) | `Flask/utils/rate_limit.py` | `Flask/utils/rate_limit.py` |  |  |

### `relations:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `relations:candidates:latest` | `Flask/modules/relations/shift_runner.py` | `Flask/modules/relations/routes.py` |  |  |
| `relations:gdelt:status` | `Flask/modules/relations/gdelt_runner.py` | `Flask/modules/relations/routes.py` |  |  |
| `relations:status` | `Flask/modules/relations/runner.py` | `Flask/modules/relations/routes.py` |  |  |
| `relations:summary:latest` | `Flask/modules/game_theory/data_bridge.py`, `Flask/modules/relations/shift_runner.py` | `Flask/modules/game_theory/data_bridge.py`, `Flask/modules/relations/routes.py` |  |  |
| `relations:un:state` | `Flask/modules/relations/un_runner.py` | `Flask/modules/relations/un_runner.py` |  |  |
| `relations:un:status` | `Flask/modules/relations/un_runner.py` | `Flask/modules/relations/routes.py` |  |  |

### `rss:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `rss:feeds:count` | — | `Flask/modules/core/routes.py`, `Flask/tasks/snapshot_tasks.py` |  |  |
| `rss:latest_articles` | — | `Flask/tasks/refining_tasks.py` |  |  |

### `sat:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `sat:cdse:engine:m:*` (partiel) | `Flask/modules/satellite/services/copernicus_tiles.py` | `Flask/modules/satellite/services/copernicus_tiles.py` |  |  |
| `sat:cdse:engine:scans` | `Flask/modules/satellite/services/copernicus_tiles.py` | `Flask/modules/satellite/services/copernicus_tiles.py` |  | 40 * 86400 |
| `sat:cdse:status` | `Flask/tasks/yolo_tasks.py` | `Flask/modules/satellite/routes_sources_health.py` |  | 86400 |
| `sat:cdse:tiles:last` | — | `Flask/modules/satellite/routes_sources_health.py` |  |  |
| `sat:cdse:token` | `Flask/modules/satellite/services/copernicus_tiles.py`, `Flask/tasks/yolo_tasks.py` | `Flask/modules/economic/routes_macro.py`, `Flask/modules/satellite/routes_sources_health.py`, `Flask/modules/satellite/services/copernicus_tiles.py`, `Flask/tasks/scheduled_tasks.py` |  | int(expires_in), ttl |
| `sat:gibs:domain:*:*` (partiel) | `Flask/modules/satellite/services/gibs_service.py` | `Flask/modules/satellite/services/gibs_service.py` |  |  |

### `satellite:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `satellite:*` (partiel) | — | — | `Flask/services/chart_generator.py` |  |

### `sdr:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `sdr:calibration:ema` | `Flask/tasks/sdr_tasks.py` | `Flask/tasks/sdr_tasks.py` |  |  |
| `sdr:calibration:kp_mode` | `Flask/tasks/sdr_tasks.py` | `Flask/tasks/sdr_tasks.py` |  |  |
| `sdr:channel:calibration` | `Flask/tasks/sdr_tasks.py` | `Flask/sdr/routes_sdr_api.py`, `Flask/tasks/sdr_tasks.py` |  |  |
| `sdr:fft:anomalies` | `Flask/tasks/sdr_tasks.py` | `Flask/sdr/routes_sdr_api.py`, `Flask/sdr/services/dashboard_manager.py` |  |  |
| `sdr:fft:daily_summary` | `Flask/tasks/sdr_tasks.py` | — |  |  |
| `sdr:fft:latest` | `Flask/tasks/sdr_tasks.py` | `Flask/celery_app.py`, `Flask/sdr/routes_sdr_api.py`, `Flask/sdr/routes_sdr_dashboard.py` |  |  |
| `sdr:quarantine:*` (partiel) | `Flask/sdr/services/real_scanner.py`, `Flask/tasks/sdr_tasks.py` | `Flask/sdr/services/real_scanner.py` |  | 600, int(backoff_minutes * 60) |
| `sdr:radiation:latest` | `Flask/tasks/sdr_tasks.py` | — |  | _REDIS_RAD_TTL |
| `sdr:space_weather:latest` | `Flask/tasks/sdr_tasks.py` | `Flask/modules/tradebot/decision_framework.py`, `Flask/sdr/routes_sdr_api.py`, `Flask/tasks/sdr_tasks.py` |  |  |
| `sdr:zones:activity` | `Flask/tasks/sdr_tasks.py` | `Flask/modules/game_theory/data_bridge.py`, `Flask/tasks/scheduled_tasks.py`, `Flask/tasks/sdr_tasks.py` |  |  |

### `sec:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `sec:13f:cusip:*` (partiel) | `Flask/tasks/sec_13f_tasks.py` | `Flask/modules/investo_meter/service.py` |  | ttl |
| `sec:13f:meta` | `Flask/tasks/sec_13f_tasks.py` | — |  | ttl |
| `sec:13f:mgr:*` (partiel) | `Flask/tasks/sec_13f_tasks.py` | — |  | ttl |
| `sec:abuse_ch:overview` | `Flask/tasks/security_tasks.py` | `Flask/rag_indexer.py`, `Flask/security_governance/__init__.py` |  |  |
| `sec:acled:recent` | `Flask/tasks/security_tasks.py` | `Flask/modules/game_theory/data_bridge.py`, `Flask/modules/geopolitical/signals_routes.py`, `Flask/security_governance/__init__.py` |  |  |
| `sec:acled:summary` | `Flask/tasks/security_tasks.py` | `Flask/modules/tradebot/decision_framework.py`, `Flask/security_governance/__init__.py` |  |  |
| `sec:corruption:summary` | `Flask/security_governance/__init__.py`, `Flask/tasks/security_tasks.py` | `Flask/rag_indexer.py`, `Flask/security_governance/__init__.py` |  |  |
| `sec:crime:summary` | `Flask/tasks/security_tasks.py` | — |  |  |
| `sec:cyber:rss` | `Flask/tasks/security_tasks.py` | `Flask/celery_app.py`, `Flask/security_governance/__init__.py` |  |  |
| `sec:death:cal_*` (partiel) | via `sec:death:cal_month` | `Flask/modules/geopolitical/signals_routes.py` |  |  |
| `sec:death:cal_month` | `Flask/tasks/security_tasks.py` | — |  |  |
| `sec:death:cal_week` | `Flask/tasks/security_tasks.py` | — |  |  |
| `sec:death:day1` | `Flask/tasks/security_tasks.py` | — |  |  |
| `sec:death:days30` | `Flask/tasks/security_tasks.py` | — |  |  |
| `sec:death:days7` | `Flask/tasks/security_tasks.py` | `Flask/modules/tradebot/decision_framework.py`, `Flask/tasks/editorial_tasks.py`, `Flask/tasks/snapshot_tasks.py` |  |  |
| `sec:death:stats` | — | `Flask/celery_app.py` |  |  |
| `sec:gdacs:overview` | `Flask/tasks/security_tasks.py` | `Flask/rag_indexer.py`, `Flask/security_governance/__init__.py` |  |  |
| `sec:gdelt:recent_news:*_*` (partiel) | `Flask/security_governance/__init__.py` | `Flask/security_governance/__init__.py` |  |  |
| `sec:gdelt:recent_news:48_30` | `Flask/tasks/scheduled_tasks.py`, `Flask/tasks/security_tasks.py` | `Flask/modules/geopolitical/signals_routes.py`, `Flask/tasks/scheduled_tasks.py`, `Flask/tasks/security_tasks.py` |  |  |
| `sec:gtrends:*` (partiel) | `Flask/security_governance/__init__.py` | `Flask/security_governance/__init__.py` |  |  |
| `sec:icc:country_flags` | `Flask/tasks/security_tasks.py` | — |  |  |
| `sec:icc:overview` | `Flask/tasks/security_tasks.py` | `Flask/rag_indexer.py`, `Flask/security_governance/__init__.py` |  |  |
| `sec:interpol:summary` | `Flask/tasks/security_tasks.py` | — |  |  |
| `sec:local_conflicts:*_*` (partiel) | via `sec:local_conflicts:14_1` | `Flask/modules/geopolitical/signals_routes.py` |  |  |
| `sec:local_conflicts:*_1` (partiel) | via `sec:local_conflicts:14_1` | `Flask/modules/geopolitical/signals_routes.py` |  |  |
| `sec:local_conflicts:14_1` | `Flask/tasks/security_tasks.py` | — |  |  |
| `sec:local_conflicts:7_1` | `Flask/tasks/security_tasks.py` | `Flask/celery_app.py`, `Flask/modules/game_theory/data_bridge.py`, `Flask/modules/geopolitical/signals_routes.py`, `Flask/modules/investo_meter/service.py` |  |  |
| `sec:local_conflicts:queued:*_*` (partiel) | `Flask/modules/geopolitical/signals_routes.py` | — |  | 120 |
| `sec:ocha:data` | `Flask/tasks/security_tasks.py` | `Flask/security_governance/__init__.py` |  |  |
| `sec:otx:data` | `Flask/tasks/security_tasks.py` | `Flask/security_governance/__init__.py` |  |  |
| `sec:sanctions:summary` | `Flask/security_governance/__init__.py`, `Flask/tasks/security_tasks.py` | `Flask/modules/tradebot/decision_framework.py`, `Flask/rag_indexer.py`, `Flask/security_governance/__init__.py` |  |  |
| `sec:threats:apt` | `Flask/security_governance/__init__.py`, `Flask/tasks/security_tasks.py` | `Flask/archiviste_v4/routes/api_routes.py`, `Flask/security_governance/__init__.py` |  |  |
| `sec:threats:cve` | `Flask/tasks/security_tasks.py` | `Flask/archiviste_v4/routes/api_routes.py`, `Flask/celery_app.py`, `Flask/security_governance/__init__.py` |  |  |
| `sec:widget_data` | `Flask/tasks/security_tasks.py` | `Flask/archiviste_v4/routes/api_routes.py`, `Flask/celery_app.py`, `Flask/security_governance/__init__.py` |  |  |

### `series:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `series:*:*:*:*` (partiel) | `Flask/modules/economic/connectors/comtrade.py` | `Flask/modules/economic/connectors/comtrade.py` |  | self.SERIES_TTL_S |

### `snapshot:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `snapshot:homepage` | `Flask/tasks/snapshot_tasks.py` | `Flask/modules/misc_routes/__init__.py` |  | 600 |

### `social:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `social:facteur_z:latest` | `Flask/tasks/snapshot_tasks.py`, `Flask/tasks/social_tasks.py` | `Flask/services/data_snapshot.py`, `Flask/tasks/editorial_tasks.py`, `Flask/tasks/snapshot_tasks.py` |  | 600 |
| `social:fetch:last_run` | `Flask/tasks/social_tasks.py` | — |  |  |

### `spark:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `spark:*:*` (partiel) | — | `Flask/modules/economic/routes_markets.py` |  |  |

### `station:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `station:*` (partiel) | `Flask/tasks/sdr_tasks.py` | — |  |  |

### `strategic:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `strategic:deps:bottlenecks` | `Flask/economic/routes/api_strategic_metals.py` | — |  |  |
| `strategic:deps:geo` | `Flask/economic/routes/api_strategic_metals.py` | — |  |  |
| `strategic:deps:history` | `Flask/economic/routes/api_strategic_metals.py` | — |  |  |
| `strategic:deps:prices` | `Flask/economic/routes/api_strategic_metals.py` | — |  |  |
| `strategic:deps:ranking` | `Flask/economic/routes/api_strategic_metals.py` | `Flask/celery_app.py` |  |  |
| `strategic:deps:sankey` | `Flask/economic/routes/api_strategic_metals.py` | — |  |  |

### `stress:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `stress:index` | `Flask/tasks/scheduled_tasks.py` | `Flask/fluxStrategiques/app_integration.py`, `Flask/modules/investo_meter/service.py` |  |  |

### `system:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `system:stats:cache` | `Flask/modules/core/routes.py`, `Flask/tasks/snapshot_tasks.py` | `Flask/modules/core/routes.py`, `Flask/tasks/snapshot_tasks.py` |  | 300 |

### `ta:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `ta:summary` | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/tradebot/profiles.py`, `Flask/remote_context_builder.py` |  |  |

### `telegram:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `telegram:muted_until` | `Flask/lib/alerts/telegram_bot.py` | `Flask/lib/alerts/telegram_bot.py` |  | int(hours * 3600) |
| `telegram:poller` | `Flask/lib/alerts/telegram_bot.py` | `Flask/lib/alerts/telegram_bot.py` |  | POLLER_TTL_S |

### `themes:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `themes:tag_watermark` | `Flask/tasks/scheduled_tasks.py` | `Flask/tasks/scheduled_tasks.py` |  |  |

### `ticker:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `ticker:profile:*` (partiel) | `Flask/modules/economic/routes_tickers.py` | `Flask/modules/economic/routes_tickers.py`, `Flask/modules/investo_meter/service.py`, `Flask/modules/tradebot/signal_aggregator.py`, `Flask/tasks/ticker_tasks.py` |  | 3600 |

### `tier3:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `tier3:timeseries:*:price` (partiel) | `Flask/tasks/pattern_tasks.py` | `Flask/modules/tradebot/decision_framework.py` |  | 86400 |

### `trade_alerts:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `trade_alerts:latest` | `Flask/modules/economic/trade_alerts.py` | `Flask/modules/economic/trade_alerts.py` |  |  |

### `tradebot:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `tradebot:audit:dlq` | `Flask/modules/tradebot/audit.py` | `Flask/modules/tradebot/audit.py` | `Flask/modules/tradebot/audit.py` |  |
| `tradebot:blocked:*` (partiel) | `Flask/modules/tradebot/blocked_orders.py` | `Flask/modules/tradebot/blocked_orders.py` |  |  |
| `tradebot:cache:schema_violations` | `Flask/modules/tradebot/cache_contract.py` | `Flask/modules/tradebot/cache_contract.py` |  |  |
| `tradebot:calibration:confidence` | `Flask/tasks/tradebot_tasks.py` | `Flask/modules/tradebot/routes.py` |  | 86400 |
| `tradebot:context:*` (partiel) | `Flask/tasks/tradebot_tasks.py` | — |  | 3600 |
| `tradebot:decision:*` (partiel) | `Flask/tasks/tradebot_tasks.py` | `Flask/modules/tradebot/routes.py` |  | 3600 |
| `tradebot:decision_cache:*` (partiel) | `Flask/modules/tradebot/decision_cache.py` | `Flask/modules/tradebot/decision_cache.py` |  | ttl |
| `tradebot:decision_cache:v2:*` (partiel) | `Flask/modules/tradebot/decision_cache.py` | `Flask/modules/tradebot/decision_cache.py` |  | int(ttl) |
| `tradebot:decision_history` | `Flask/tasks/tradebot_tasks.py` | `Flask/modules/tradebot/algo_decider.py`, `Flask/modules/tradebot/routes.py` |  |  |
| `tradebot:geo:last_inputs` | `Flask/modules/tradebot/signal_aggregator.py` | — |  |  |
| `tradebot:inertia:base` | `Flask/modules/tradebot/inertia_runner.py` | `Flask/modules/tradebot/inertia_runner.py`, `Flask/modules/tradebot/omega_bulletin_runner.py`, `Flask/modules/tradebot/relative_ranking_study.py`, `Flask/modules/tradebot/threshold_study.py` |  | BASE_TTL |
| `tradebot:inertia:latest` | `Flask/modules/tradebot/inertia_runner.py` | `Flask/modules/tradebot/inertia_runner.py` |  | LATEST_TTL |
| `tradebot:inertia:pin_log` | `Flask/modules/tradebot/inertia_runner.py` | `Flask/modules/tradebot/inertia_runner.py` |  |  |
| `tradebot:inertia:pins` | `Flask/modules/tradebot/inertia_runner.py` | `Flask/modules/tradebot/inertia_runner.py` |  |  |
| `tradebot:inertia:state` | `Flask/modules/tradebot/inertia_runner.py` | `Flask/modules/tradebot/inertia_runner.py` |  |  |
| `tradebot:last_decided` | `Flask/modules/tradebot/signal_aggregator.py` | — |  |  |
| `tradebot:last_price:*` (partiel) | `Flask/tasks/tradebot_tasks.py` | `Flask/tasks/tradebot_tasks.py` |  | LAST_PRICE_MAX_AGE_S |
| `tradebot:last_scan` | `Flask/tasks/tradebot_tasks.py` | `Flask/modules/tradebot/routes.py`, `Flask/tasks/tradebot_tasks.py` |  | 3600 |
| `tradebot:last_scan_result` | `Flask/modules/tradebot/routes.py` | `Flask/modules/tradebot/routes.py` |  | 60 |
| `tradebot:llm_budget` | `Flask/modules/tradebot/quota_governor.py` | `Flask/modules/tradebot/quota_governor.py` |  | 86400 |
| `tradebot:market_wave` | `Flask/modules/tradebot/market_wave.py` | — |  | REDIS_TTL |
| `tradebot:market_wave:history` | `Flask/modules/tradebot/market_wave.py` | `Flask/modules/tradebot/market_wave.py` |  |  |
| `tradebot:omega:bulletin` | `Flask/modules/tradebot/omega_bulletin_runner.py` | — |  | TTL |
| `tradebot:organisation:flows` | `Flask/modules/tradebot/inertia_runner.py` | `Flask/modules/tradebot/routes.py` |  | BASE_TTL |
| `tradebot:portfolio:*:equity_history` (partiel) | `Flask/modules/tradebot/portfolio_manager.py`, `Flask/tasks/tradebot_sector_tasks.py` | `Flask/tasks/tradebot_tasks.py` |  |  |
| `tradebot:portfolio:*:mark_status` (partiel) | `Flask/modules/tradebot/portfolio_manager.py` | — |  | 6 * 3600 |
| `tradebot:portfolio:equity_history` | `Flask/modules/tradebot/portfolio_manager.py`, `Flask/tasks/tradebot_sector_tasks.py` | `Flask/modules/tradebot/routes.py`, `Flask/tasks/tradebot_tasks.py` |  |  |
| `tradebot:portfolio:state` | `Flask/tasks/tradebot_tasks.py` | — |  | 1800 |
| `tradebot:press_tone:stats` | `Flask/modules/tradebot/signal_aggregator.py` | `Flask/modules/tradebot/signal_aggregator.py` |  |  |
| `tradebot:profile` | `Flask/modules/tradebot/profiles.py` | `Flask/modules/tradebot/profiles.py` |  |  |
| `tradebot:quota:*` (partiel) | — | `Flask/modules/tradebot/quota_governor.py` |  |  |
| `tradebot:scan_history` | `Flask/tasks/tradebot_tasks.py` | `Flask/modules/tradebot/routes.py`, `Flask/modules/tradebot/watchlist_manager.py` |  |  |
| `tradebot:sectors:lock` | `Flask/tasks/tradebot_sector_tasks.py` | — |  | LOCK_TTL |
| `tradebot:tension_last:*` (partiel) | `Flask/modules/tradebot/signal_aggregator.py` | — |  | 86400 |
| `tradebot:tension_stats:*` (partiel) | `Flask/modules/tradebot/signal_aggregator.py` | — |  | _STATS_TTL |
| `tradebot:v2:convictions` | `Flask/modules/tradebot/v2_inputs.py` | `Flask/modules/tradebot/v2_inputs.py` |  |  |
| `tradebot:v2:eval:*` (partiel) | `Flask/modules/tradebot/v2_inputs.py` | `Flask/modules/tradebot/v2_inputs.py` |  | V2_EVAL_TTL |
| `tradebot:v2:last_quote` | `Flask/modules/tradebot/v2_inputs.py` | `Flask/modules/tradebot/v2_inputs.py` |  |  |
| `tradebot:v2:last_review` | `Flask/modules/tradebot/v2_inputs.py` | — |  |  |
| `tradebot:v2:llm_calls:*` (partiel) | `Flask/tasks/tradebot_v2_tasks.py` | — |  |  |
| `tradebot:v2:smooth` | `Flask/modules/tradebot/v2_inputs.py` | — |  |  |
| `tradebot:v2:stats` | `Flask/modules/tradebot/v2_inputs.py` | `Flask/modules/tradebot/v2_inputs.py` |  |  |
| `tradebot:watchlist_log` | `Flask/modules/tradebot/watchlist_manager.py` | `Flask/modules/tradebot/watchlist_manager.py` |  |  |
| `tradebot:watchlist_ops_today` | `Flask/modules/tradebot/watchlist_manager.py` | `Flask/modules/tradebot/watchlist_manager.py` |  | 86400 |

### `travel:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `travel:advisories:changes` | `Flask/modules/game_theory/travel_advisory_connector.py` | — |  |  |
| `travel:advisories:issuers` | `Flask/modules/game_theory/travel_advisory_connector.py` | `Flask/modules/game_theory/travel_advisory_connector.py` |  |  |
| `travel:advisories:latest` | `Flask/modules/game_theory/travel_advisory_connector.py` | `Flask/lib/omega_collector.py`, `Flask/modules/core/routes.py`, `Flask/modules/game_theory/data_bridge.py`, `Flask/modules/investo_meter/service.py`, `Flask/tasks/snapshot_tasks.py` |  |  |
| `travel:advisories:status` | `Flask/modules/game_theory/travel_advisory_connector.py` | — |  |  |

### `ts:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `ts:carry_trade` | `Flask/tasks/scheduled_tasks.py` | — |  | 86400 |
| `ts:cascade_index` | `Flask/tasks/scheduled_tasks.py` | — |  | 86400 |
| `ts:correlations` | `Flask/tasks/scheduled_tasks.py` | — |  | 86400 |
| `ts:ds_agent_brief` | `Flask/tasks/ds_agent_tasks.py` | — |  | 86400 |
| `ts:facteur_z` | `Flask/tasks/social_tasks.py` | — |  | 86400 |
| `ts:fng_crypto` | `Flask/tasks/scheduled_tasks.py` | — |  | 86400 |
| `ts:fng_market` | `Flask/tasks/scheduled_tasks.py` | `Flask/modules/investo_meter/service.py` |  | 86400 |
| `ts:investo_facteur_z` | `Flask/tasks/investo_tasks.py` | — |  | 86400 |
| `ts:market_regime` | `Flask/tasks/scheduled_tasks.py` | — |  | 86400 |
| `ts:omega_alert_accuracy` | `Flask/tasks/scheduled_tasks.py` | — |  | 604800 |
| `ts:omega_resonance` | `Flask/tasks/scheduled_tasks.py` | — |  | 86400 |
| `ts:omega_risk` | `Flask/tasks/scheduled_tasks.py` | — |  | 86400 |
| `ts:osome_dashboard` | `Flask/tasks/scheduled_tasks.py` | — |  | 86400 |
| `ts:politico_net_opinion` | `Flask/tasks/politico_tasks.py` | — |  | 86400 |
| `ts:politico_scores` | `Flask/tasks/politico_tasks.py` | — |  | 86400 |
| `ts:stress_index` | `Flask/tasks/scheduled_tasks.py` | — |  | 86400 |

### `un_votes:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `un_votes:agreement_scores` | `Flask/modules/game_theory/un_votes_connector.py` | `Flask/modules/game_theory/un_votes_connector.py` |  |  |

### `wb_prod:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `wb_prod:*:*` (partiel) | — | — | `Flask/fluxStrategiques/data_collector.py` |  |

### `wb_prod_batch:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `wb_prod_batch:*:*` (partiel) | — | — | `Flask/fluxStrategiques/data_collector.py` |  |

### `wb_wgi:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `wb_wgi:*:all` (partiel) | — | — | `Flask/fluxStrategiques/data_collector.py` |  |

### `weak_signals:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `weak_signals:signals` | `Flask/modules/weak_signals/runner.py` | `Flask/modules/weak_signals/routes.py` |  |  |
| `weak_signals:status` | `Flask/modules/weak_signals/runner.py` | `Flask/modules/investo_meter/service.py`, `Flask/modules/weak_signals/routes.py` |  |  |

### `weo:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `weo:*` (partiel) | `Flask/modules/economic/connectors/imf_connector.py` | `Flask/modules/economic/connectors/imf_connector.py` |  | 3600 * 24, 7200 |

### `wgi:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `wgi:scores:*` (partiel) | `Flask/fluxStrategiques/data_collector.py` | `Flask/modules/investo_meter/service.py` | `Flask/fluxStrategiques/data_collector.py` | self._WGI_CACHE_TTL |

### `yf:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `yf:*:*:*` (partiel) | — | — | `Flask/fluxStrategiques/data_collector.py` |  |

### `yfinance:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `yfinance:*` (partiel) | `Flask/fluxStrategiques/data_collector.py` | — |  |  |
| `yfinance:last_bar:*` (partiel) | `Flask/modules/economic/services/yf_last_bar.py` | `Flask/modules/economic/services/yf_last_bar.py` |  | TTL_S |

### `yolo:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `yolo:quota:d:*` (partiel) | `Flask/tasks/yolo_tasks.py` | `Flask/tasks/yolo_tasks.py` |  |  |

### `youtube:`

| Clé | Écrivains | Lecteurs | Usages | TTL |
|---|---|---|---|---|
| `youtube:quota:used:*` (partiel) | `Flask/social_aggregator.py`, `Flask/youtube_api_connector.py` | `Flask/social_aggregator.py`, `Flask/youtube_api_connector.py` |  |  |
| `youtube:quota_exhausted` | `Flask/youtube_api_connector.py` | `Flask/social_aggregator.py`, `Flask/youtube_api_connector.py` |  | ttl_seconds |

## 3. Tables SQL

| Table | Créée dans | Colonnes ajoutées | Utilisée dans |
|---|---|---|---|
| `alerted_signals` | `Flask/lib/delta_memory.py`, `Flask/lib/omega_memory.py` |  | 2 fichier(s) |
| `api_cache` | `Flask/eurostat/cache.py` |  | 1 fichier(s) |
| `api_keys` | `Flask/api_keys_manager.py`, `Flask/database_pg.py` |  | 1 fichier(s) |
| `archived_articles` | `Flask/archiviste_v4/core/database.py` |  | 2 fichier(s) |
| `article_associations` | `Flask/archiviste_v4/core/database.py` |  | 1 fichier(s) |
| `article_corroborations` | `Flask/create_database.py`, `Flask/database_migrations.py`, `Flask/database_pg.py`, `Flask/fix_all.py`, `Flask/init/migrations_catalog.py` |  | 6 fichier(s) |
| `article_entities` | `Flask/database_pg.py`, `Flask/entity_database_manager.py` |  | 2 fichier(s) |
| `articles` | `Flask/create_database.py`, `Flask/database.py`, `Flask/database_migration_fix.py`, `Flask/database_pg.py` | COLUMN (Flask/database_migration_fix.py); COLUMN (Flask/database_migration_sentiment.py); COLUMN (Flask/database_migrations.py); COLUMN (Flask/fix_all.py); COLUMN (Flask/fix_database.py); COLUMN (Flask/fix_roberta_immediate.py); COLUMN (Flask/init/migrations_catalog.py); COLUMN (Flask/reset_migrations.py); COLUMN (Flask/simple-migration.py); analysis_model (Flask/fix_migration_immediate.py); analysis_model (Flask/migration_sentiment_scores.py); confidence (Flask/migration_sentiment_scores.py); detailed_sentiment (Flask/migration_sentiment_scores.py); roberta_label (Flask/fix_migration_immediate.py); roberta_score (Flask/fix_migration_immediate.py); roberta_score (Flask/migration_sentiment_scores.py); sentiment_confidence (Flask/fix_migration_immediate.py); sentiment_score (Flask/migration_sentiment_scores.py) | 67 fichier(s) |
| `bloc_members` | `Flask/lib/blocs.py` |  | 1 fichier(s) |
| `blocs` | `Flask/lib/blocs.py` |  | 1 fichier(s) |
| `causal_chains` | `Flask/archiviste_v4/core/database.py` | expires_at (Flask/archiviste_v4/core/database.py) | 2 fichier(s) |
| `causal_outcomes` | `Flask/modules/pattern_engine/migrations.py` | base_date (Flask/modules/pattern_engine/migrations.py); engine_version (Flask/modules/pattern_engine/migrations.py); outcome_date (Flask/modules/pattern_engine/migrations.py); source (Flask/modules/pattern_engine/migrations.py) | 3 fichier(s) |
| `causal_snapshots` | `Flask/modules/pattern_engine/migrations.py` | IF (Flask/modules/pattern_engine/migrations.py); bdi_change_5d (Flask/modules/pattern_engine/migrations.py); btc_trend_gap (Flask/modules/pattern_engine/migrations.py); coverage (Flask/modules/pattern_engine/migrations.py); engine_version (Flask/modules/pattern_engine/migrations.py); gold_trend_gap (Flask/modules/pattern_engine/migrations.py); provenance (Flask/modules/pattern_engine/migrations.py); requalified_vector (Flask/modules/pattern_engine/migrations.py); sox_trend_gap (Flask/modules/pattern_engine/migrations.py) | 7 fichier(s) |
| `comtrade_cache` | `Flask/modules/economic/connectors/comtrade.py` |  | 1 fichier(s) |
| `delta_runs` | `Flask/lib/delta_memory.py` |  | 1 fichier(s) |
| `demographic_data` | `Flask/database_pg.py`, `Flask/demographic/services/demographic_service.py`, `Flask/demographic_module.py`, `Flask/modules/demographic/services.py` |  | 10 fichier(s) |
| `document_content` | `Flask/archiviste_v4/core/database.py` |  | 7 fichier(s) |
| `document_provenance` | `Flask/archiviste_v4/core/database.py` |  | 2 fichier(s) |
| `economic_activity_logs` | `Flask/database_pg.py` |  | 1 fichier(s) |
| `economic_alert_history` | `Flask/database_pg.py` |  | 0 fichier(s) |
| `economic_alerts` | `Flask/database_pg.py`, `Flask/economic/services/alert_service.py` | COLUMN (Flask/economic/services/alert_service.py) | 1 fichier(s) |
| `economic_cache` | `Flask/database_pg.py` |  | 2 fichier(s) |
| `economic_cache_metrics` | `Flask/database_pg.py`, `Flask/economic/utils/cache_manager.py` |  | 2 fichier(s) |
| `economic_cache_metrics_daily` | `Flask/database_pg.py`, `Flask/economic/utils/cache_manager.py`, `Flask/init/migrations_catalog.py` |  | 1 fichier(s) |
| `economic_crypto_watchlist` | `Flask/database_pg.py` |  | 0 fichier(s) |
| `economic_indicators` | `Flask/database_pg.py`, `Flask/init/migrations_catalog.py` |  | 0 fichier(s) |
| `economic_rag_snapshots` | `Flask/database_pg.py` |  | 0 fichier(s) |
| `economic_watchlist` | `Flask/database_pg.py` |  | 1 fichier(s) |
| `editorial_notes` | `Flask/tasks/editorial_tasks.py` |  | 3 fichier(s) |
| `entity_relations` | `Flask/database_pg.py`, `Flask/entity_database_manager.py` |  | 1 fichier(s) |
| `entity_temporal_stats` | `Flask/database_pg.py`, `Flask/entity_database_manager.py` |  | 1 fichier(s) |
| `event_signals` | `Flask/oracle/oracle_db.py` |  | 3 fichier(s) |
| `events` | `Flask/oracle/oracle_db.py` | article_count (Flask/oracle/oracle_db.py); domain (Flask/oracle/oracle_db.py); half_life_days (Flask/oracle/oracle_db.py); importance_level (Flask/oracle/oracle_db.py) | 6 fichier(s) |
| `feed_blocs` | `Flask/lib/blocs.py` |  | 2 fichier(s) |
| `fft_activity_daily` | `Flask/geopol_data/fft_activity_service.py` |  | 1 fichier(s) |
| `fft_activity_hourly` | `Flask/geopol_data/fft_activity_service.py` |  | 1 fichier(s) |
| `financial_alerts` | `Flask/real_financial_service.py` |  | 1 fichier(s) |
| `financial_anomalies` | `Flask/financial_watcher.py` |  | 1 fichier(s) |
| `financial_data` | `Flask/real_financial_service.py` |  | 1 fichier(s) |
| `flux_strategiques_alerts` | `Flask/database_pg.py`, `Flask/fluxStrategiques/alerts_integration.py` |  | 3 fichier(s) |
| `forecast_history` | `Flask/oracle/oracle_db.py` |  | 3 fichier(s) |
| `forecast_outcome` | `Flask/oracle/oracle_db.py` |  | 4 fichier(s) |
| `gdelt_cache` | `Flask/database_pg.py`, `Flask/modules/economic/connectors/gdelt.py` |  | 1 fichier(s) |
| `geopolitical_entities` | `Flask/database_pg.py`, `Flask/entity_database_manager.py` |  | 3 fichier(s) |
| `global_settings` | `Flask/database_pg.py`, `Flask/modules/core/settings_service.py` |  | 1 fichier(s) |
| `ia_config` | `Flask/services/ia_config_manager.py` |  | 1 fichier(s) |
| `ia_reports` | `Flask/services/report_archive.py` | query (Flask/services/report_archive.py) | 1 fichier(s) |
| `if` | `Flask/modules/archive/store.py`, `Flask/modules/relations/__init__.py`, `Flask/osome_pipeline.py`, `Flask/rss_health.py`, `Flask/task_counter.py` |  | 0 fichier(s) |
| `indicator_timeseries` | `Flask/utils/redis_cache.py` |  | 2 fichier(s) |
| `kiwisdr_frequency_activity` | `Flask/sdr/migrations_catalog.py`, `Flask/sdr/sdr_database.py` |  | 0 fichier(s) |
| `kiwisdr_monitored_frequencies` | `Flask/sdr/migrations_catalog.py`, `Flask/sdr/sdr_database.py` |  | 0 fichier(s) |
| `kiwisdr_server_snapshots` | `Flask/sdr/migrations_catalog.py`, `Flask/sdr/sdr_database.py` |  | 0 fichier(s) |
| `kiwisdr_servers` | `Flask/sdr/migrations_catalog.py`, `Flask/sdr/sdr_database.py` |  | 0 fichier(s) |
| `kv` | `Flask/utils/redis_cache.py` |  | 2 fichier(s) |
| `learning_feedback` | `Flask/continuous_learning.py`, `Flask/database_pg.py`, `Flask/generate_feedbacks.py` |  | 3 fichier(s) |
| `mailing_subscriptions` | `Flask/database_pg.py`, `Flask/modules/auth/models.py` |  | 2 fichier(s) |
| `maritime_snapshots` | `Flask/geopol_data/overlays/maritime_snapshot_manager.py` |  | 1 fichier(s) |
| `market_analogue_evaluations` | `Flask/modules/pattern_engine/analogues_runner.py` |  | 1 fichier(s) |
| `market_situations` | `Flask/modules/pattern_engine/analogues_runner.py` |  | 1 fichier(s) |
| `maslow_legislative_events` | `Flask/modules/maslow/migrations.py` |  | 0 fichier(s) |
| `maslow_snapshots` | `Flask/modules/maslow/migrations.py` |  | 1 fichier(s) |
| `migrations` | `Flask/create_database.py`, `Flask/database_migrations.py`, `Flask/database_pg.py`, `Flask/init/database.py`, `Flask/init/database_migrations.py` |  | 2 fichier(s) |
| `ne` | `Flask/task_counter.py` |  | 0 fichier(s) |
| `omega_digests` | `Flask/lib/omega_digest.py` |  | 1 fichier(s) |
| `omega_node_births` | `Flask/modules/weak_signals/store.py` |  | 1 fichier(s) |
| `omega_runs` | `Flask/lib/omega_memory.py` |  | 1 fichier(s) |
| `omega_timeseries` | `Flask/lib/omega_memory.py` |  | 3 fichier(s) |
| `osome_networks` | `Flask/database.py`, `Flask/database_pg.py`, `Flask/database_social_enhancement.py` |  | 4 fichier(s) |
| `pattern_templates` | `Flask/modules/pattern_engine/migrations.py` | coverage (Flask/modules/pattern_engine/migrations.py); engine_version (Flask/modules/pattern_engine/migrations.py) | 3 fichier(s) |
| `pm_countries` | `Flask/modules/politico_meter/service.py` |  | 1 fichier(s) |
| `pm_daily_aggregates` | `Flask/modules/politico_meter/service.py` | COLUMN (Flask/modules/politico_meter/service.py) | 3 fichier(s) |
| `pm_personalities` | `Flask/modules/politico_meter/service.py` |  | 5 fichier(s) |
| `pm_personality_mentions` | `Flask/modules/politico_meter/service.py` |  | 1 fichier(s) |
| `precomputed_scores` | `Flask/database_pg.py` |  | 1 fichier(s) |
| `quota_usage` | `Flask/lib/quota_tracker.py` |  | 1 fichier(s) |
| `rag_reindex_queue` | `Flask/database_pg.py`, `Flask/rag_queue.py` |  | 2 fichier(s) |
| `relation_daily` | `Flask/modules/relations/daily_store.py` |  | 1 fichier(s) |
| `relation_daily_coverage` | `Flask/modules/relations/daily_store.py` | scope (Flask/modules/relations/daily_store.py) | 1 fichier(s) |
| `relation_events` | `Flask/modules/relations/store.py` |  | 1 fichier(s) |
| `research_memories` | `Flask/archiviste_v4/core/database.py` |  | 2 fichier(s) |
| `rss_feeds` | `Flask/database.py`, `Flask/database_pg.py` | country (Flask/modules/politico_meter/service.py) | 11 fichier(s) |
| `rss_sources` | `Flask/database_pg.py` |  | 2 fichier(s) |
| `sdr_channel_calibration` | `Flask/tasks/sdr_tasks.py` | n_hops (Flask/tasks/sdr_tasks.py) | 1 fichier(s) |
| `sdr_configured_frequencies` | `Flask/sdr/services/fft_activity_service.py`, `Flask/sdr/services/spectrum_analyzer.py` |  | 4 fichier(s) |
| `sdr_configured_servers` | `Flask/geopol_data/fft_activity_service.py`, `Flask/sdr/services/spectrum_analyzer.py` |  | 1 fichier(s) |
| `sdr_daily_activity` | `Flask/sdr/migrations_catalog.py`, `Flask/sdr/sdr_database.py` |  | 2 fichier(s) |
| `sdr_detected_signals` | `Flask/sdr/services/spectrum_analyzer_real.py` |  | 1 fichier(s) |
| `sdr_emissions` | `Flask/sdr/migrations_catalog.py`, `Flask/sdr/sdr_database.py` |  | 1 fichier(s) |
| `sdr_fft_activity` | `Flask/sdr/services/fft_activity_service.py` | COLUMN (Flask/sdr/services/fft_activity_service.py); data_state (Flask/sdr/services/fft_activity_service.py); source (Flask/sdr/services/fft_activity_service.py) | 4 fichier(s) |
| `sdr_fft_daily` | `Flask/tasks/sdr_tasks.py` |  | 3 fichier(s) |
| `sdr_health_baselines` | `Flask/geopol_data/health_model.py` |  | 1 fichier(s) |
| `sdr_monitoring_stats` | `Flask/sdr/services/fft_activity_service.py` |  | 2 fichier(s) |
| `sdr_network_health` | `Flask/geopol_data/fft_activity_service.py` |  | 1 fichier(s) |
| `sdr_real_spectrum` | `Flask/sdr/services/spectrum_analyzer_real.py` |  | 1 fichier(s) |
| `sdr_reference_signals` | `Flask/tasks/sdr_tasks.py` |  | 1 fichier(s) |
| `sdr_spectrum_analysis` | `Flask/sdr/migrations_catalog.py`, `Flask/sdr/sdr_database.py`, `Flask/sdr/services/spectrum_analyzer.py` |  | 1 fichier(s) |
| `sdr_stream_activity` | `Flask/sdr/migrations_catalog.py`, `Flask/sdr/sdr_database.py` |  | 0 fichier(s) |
| `sdr_streams` | `Flask/sdr/migrations_catalog.py`, `Flask/sdr/sdr_database.py` |  | 3 fichier(s) |
| `search_history` | `Flask/archiviste_v4/core/database.py` |  | 1 fichier(s) |
| `sentiment_comparisons` | `Flask/create_social_tables.py`, `Flask/social_comparator.py`, `Flask/social_database_migrations.py` |  | 2 fichier(s) |
| `sentiment_comparisons_v2` | `Flask/social_comparator_v2.py` |  | 1 fichier(s) |
| `sentiment_corrections_log` | `Flask/learning_routes.py` |  | 2 fichier(s) |
| `series_archive` | `Flask/modules/archive/store.py` |  | 3 fichier(s) |
| `signal_events` | `Flask/modules/weak_signals/store.py` |  | 2 fichier(s) |
| `signal_observations` | `Flask/modules/weak_signals/store.py` |  | 2 fichier(s) |
| `signals_history` | `Flask/oracle/oracle_db.py` |  | 3 fichier(s) |
| `snapshot_data` | `Flask/geopol_data/overlays/maritime_snapshot_manager.py` |  | 1 fichier(s) |
| `social_comparison_v3` | `Flask/social_comparator_v3.py` |  | 3 fichier(s) |
| `social_posts` | `Flask/create_social_tables.py`, `Flask/database_pg.py`, `Flask/social_aggregator.py`, `Flask/social_database_migrations.py` |  | 23 fichier(s) |
| `social_posts_by_country` | `Flask/create_social_tables.py`, `Flask/social_aggregator_improved.py`, `Flask/social_database_migrations.py` |  | 2 fichier(s) |
| `social_propagation` | `Flask/database.py`, `Flask/database_pg.py`, `Flask/database_social_enhancement.py`, `Flask/init/migrations_catalog.py` | COLUMN (Flask/database_migrations.py); COLUMN (Flask/init/migrations_catalog.py) | 9 fichier(s) |
| `social_rss_comparisons` | `Flask/database_social_enhancement.py` |  | 0 fichier(s) |
| `social_sources` | `Flask/database_social_enhancement.py` |  | 1 fichier(s) |
| `stock_alerts` | `Flask/migration_stocks_portfolio.py` |  | 0 fichier(s) |
| `stock_monitoring` | `Flask/social_database_migrations.py` |  | 1 fichier(s) |
| `submarine_cables_cache` | `Flask/modules/geopolitical/submarine_cables_routes.py` |  | 1 fichier(s) |
| `system_counters` | `Flask/task_counter.py` |  | 1 fichier(s) |
| `thematic_enrichment` | `Flask/archiviste_v4/core/database.py` |  | 1 fichier(s) |
| `theme_analyses` | `Flask/create_database.py`, `Flask/database.py`, `Flask/database_migration_fix.py`, `Flask/database_pg.py` |  | 16 fichier(s) |
| `theme_context` | `Flask/database_pg.py`, `Flask/theme_manager_advanced.py` |  | 1 fichier(s) |
| `theme_keywords_weighted` | `Flask/database_pg.py`, `Flask/theme_manager_advanced.py` |  | 4 fichier(s) |
| `theme_learning_stats` | `Flask/database_pg.py`, `Flask/theme_manager_advanced.py` |  | 1 fichier(s) |
| `theme_synonyms` | `Flask/database_pg.py`, `Flask/theme_manager_advanced.py` |  | 1 fichier(s) |
| `themes` | `Flask/create_database.py`, `Flask/database.py`, `Flask/database_migration_fix.py`, `Flask/database_pg.py`, `Flask/fluxStrategiques/init_themes.py` | numeric_id (Flask/debug_themes_check.py) | 20 fichier(s) |
| `tradebot_audit_log` | `Flask/modules/tradebot/__init__.py` |  | 4 fichier(s) |
| `tradebot_causal_reliability` | `Flask/modules/tradebot/__init__.py` |  | 2 fichier(s) |
| `tradebot_decision_episodes` | `Flask/modules/tradebot/__init__.py` |  | 2 fichier(s) |
| `tradebot_pending_orders` | `Flask/modules/tradebot/pending_orders.py` |  | 1 fichier(s) |
| `tradebot_portfolio` | `Flask/modules/tradebot/__init__.py` |  | 3 fichier(s) |
| `tradebot_recommendations` | `Flask/modules/tradebot/__init__.py` |  | 6 fichier(s) |
| `tradebot_sector_book` | `Flask/modules/tradebot/__init__.py` |  | 1 fichier(s) |
| `tradebot_trades` | `Flask/modules/tradebot/__init__.py` |  | 4 fichier(s) |
| `tradebot_v2_observations` | `Flask/modules/tradebot/__init__.py` |  | 3 fichier(s) |
| `training_runs` | `Flask/oracle/lora_trainer.py` |  | 1 fichier(s) |
| `travel_advisories` | `Flask/travel_advisor.py`, `Flask/travel_advisories_manager.py` |  | 3 fichier(s) |
| `travel_advisory_changes` | `Flask/travel_advisories_manager.py` |  | 1 fichier(s) |
| `triggered_economic_alerts` | `Flask/database_pg.py`, `Flask/economic/services/alert_service.py` |  | 1 fichier(s) |
| `user_alerts` | `Flask/database_pg.py`, `Flask/modules/auth/models.py` | last_triggered (Flask/modules/auth/alerts_service.py); notified (Flask/modules/auth/alerts_service.py) | 1 fichier(s) |
| `user_map_profiles` | `Flask/modules/auth/models.py` |  | 1 fichier(s) |
| `user_stock_monitors` | `Flask/stock_routes.py` |  | 2 fichier(s) |
| `user_stock_portfolios` | `Flask/migration_stocks_portfolio.py` |  | 1 fichier(s) |
| `users` | `Flask/database_pg.py`, `Flask/modules/auth/models.py` | auth_epoch (Flask/modules/auth/models.py); email_verified (Flask/modules/auth/models.py); email_verified_at (Flask/modules/auth/models.py); is_superadmin (Flask/modules/auth/models.py) | 3 fichier(s) |
| `validated_chains` | `Flask/modules/pattern_engine/migrations.py` | engine_version (Flask/modules/pattern_engine/migrations.py) | 5 fichier(s) |
| `weak_indicators_monitoring` | `Flask/sdr/migrations_catalog.py`, `Flask/sdr/sdr_database.py` |  | 1 fichier(s) |
| `weak_indicators_patterns` | `Flask/sdr/migrations_catalog.py`, `Flask/sdr/sdr_database.py` |  | 0 fichier(s) |
| `websdr_servers` | `Flask/sdr/sdr_database.py` | COLUMN (Flask/sdr/services/fft_activity_service.py); auto_geocoded (Flask/sdr/routes_sdr_compat.py); server_type (Flask/sdr/services/fft_activity_service.py) | 8 fichier(s) |

## 4. Connecteurs et clients externes

| Fichier | Hôtes | Variables d'environnement | Module |
|---|---|---|---|
| `Flask/archiviste_v4/clients/__init__.py` |  |  | Archive clients for multiple sources |
| `Flask/archiviste_v4/clients/base_client.py` |  |  | Classe abstraite pour tous les clients d'archives |
| `Flask/archiviste_v4/clients/chronicling_america.py` | chroniclingamerica.loc.gov |  | Client pour Chronicling America (Library of Congress) |
| `Flask/archiviste_v4/clients/dbpedia_events.py` | dbpedia.org |  | Client pour DBpedia — Événements historiques depuis Wikipedia |
| `Flask/archiviste_v4/clients/energy_history_client.py` | ourworldindata.org |  | Client Archiviste pour l'historique énergétique OWID. |
| `Flask/archiviste_v4/clients/europeana_newspapers.py` | api.europeana.eu, www.europeana.eu | EUROPEANA_API_KEY | Client pour Europeana Newspapers |
| `Flask/archiviste_v4/clients/gdelt_events.py` | api.gdeltproject.org |  | Client pour GDELT (Global Database of Events, Language, and Tone) |
| `Flask/archiviste_v4/clients/google_custom_search.py` | www.googleapis.com | GOOGLE_CUSTOM_SEARCH_API_KEY, GOOGLE_CUSTOM_SEARCH_CX | Client pour Google Custom Search API (solution officielle Google) |
| `Flask/archiviste_v4/clients/herodote_client.py` | www.herodote.net |  | Client Herodote.net pour l'Archiviste — 484 dossiers macro-historiques. |
| `Flask/archiviste_v4/clients/imf_elibrary_client.py` | www.elibrary.imf.org | GEOPOL_DATA_DIR | Client IMF eLibrary pour l'Archiviste — catalogue Excel 27k+ publications. |
| `Flask/archiviste_v4/clients/nber_client.py` | www.nber.org |  | Client pour NBER (National Bureau of Economic Research) |
| `Flask/archiviste_v4/clients/persee_client.py` | oai.persee.fr, purl.org, www.openarchives.org, www.persee.fr |  | Client Persee.fr pour l'Archiviste -- 400k+ articles academiques francais. |
| `Flask/archiviste_v4/clients/wayback_machine.py` | archive.org, web.archive.org |  | Client pour Internet Archive (Wayback Machine + Advanced Search) |
| `Flask/archiviste_v4/clients/wikidata_events.py` | query.wikidata.org, www.wikidata.org |  | Client pour Wikidata SPARQL — Événements historiques structurés |
| `Flask/enhanced_indicators_connector.py` |  |  | Connecteur unifié et amélioré pour le dashboard économique |
| `Flask/eurostat/api_client.py` |  |  |  |
| `Flask/eurostat/hybrid_connector.py` | ec.europa.eu |  |  |
| `Flask/eurostat_connector.py` |  |  | Point d'entrée de compatibilité - redirige vers le nouveau module eurostat |
| `Flask/fluxStrategiques/indicators/alpha_vantage_connector.py` | www.alphavantage.co | ALPHA_VANTAGE_API_KEY | Alpha Vantage Connector pour FluxStrategiques |
| `Flask/fluxStrategiques/indicators/fred_connector.py` | api.stlouisfed.org | FRED_API_KEY | FRED Connector pour FluxStrategiques |
| `Flask/fourchan_connector.py` | a.4cdn.org, boards.4chan.org, github.com |  | Connecteur 4chan — boards /pol/ et /fr/ (API JSON publique, sans clé) |
| `Flask/geopol_data/connectors/__init__.py` |  |  | Connecteurs de données |
| `Flask/geopol_data/sdr_monitoring/openwebrx_connector.py` |  |  | Connecteur OpenWebRX pour monitoring SDR |
| `Flask/geopol_data/sdr_monitoring/receiverbook_connector.py` | receiverbook.com |  | Connecteur ReceiverBook pour monitoring SDR |
| `Flask/invidious_connector.py` | docs.invidious.io, github.com, inv.nadeko.net, inv.riverside.rocks, invidious.kavin.rocks |  | Connecteur Invidious pour YouTube |
| `Flask/llama_client.py` |  | DISABLE_LOCAL_LLM | Client Python pour Qwen3.5-9B-UD-Q2_K_XL.gguf |
| `Flask/modules/core/shared/connectors/__init__.py` |  |  |  |
| `Flask/modules/core/shared/connectors/base.py` |  |  |  |
| `Flask/modules/core/shared/connectors/cache_adapter.py` |  |  | Adaptateur de Cache Unifié |
| `Flask/modules/core/shared/connectors/cache_manager.py` |  |  |  |
| `Flask/modules/core/shared/connectors/rate_limiter.py` |  |  |  |
| `Flask/modules/economic/connectors/__init__.py` |  |  |  |
| `Flask/modules/economic/connectors/akshare.py` | akshare.akfamily.xyz, finance.sina.com.cn, hq.sinajs.cn | HTTPS_PROXY, HTTP_PROXY | Connecteur AKShare pour les marchés asiatiques (Chine, Hong Kong) |
| `Flask/modules/economic/connectors/alpha_vantage.py` | www.alphavantage.co | ALPHA_VANTAGE_API_KEY | Alpha Vantage Connector pour FluxStrategiques |
| `Flask/modules/economic/connectors/bdf_webstat.py` | webstat.banque-france.fr | BDF_APIKEY | Connecteur Banque de France Webstat — API Opendatasoft. |
| `Flask/modules/economic/connectors/bis_connector.py` | stats.bis.org |  | BRI (BIS) Connector — Banque des Reglements Internationaux |
| `Flask/modules/economic/connectors/bls.py` | api.bls.gov, download.bls.gov | BLS_API_KEY, BLS_CONTACT_EMAIL | Connecteur du Bureau of Labor Statistics (États-Unis), décision de l'auteur du projet du 17/10/2026. |
| `Flask/modules/economic/connectors/boj.py` | www.boj.or.jp, www.stat-search.boj.or.jp |  | BOJ Connector — Bank of Japan Time-Series Data Search API |
| `Flask/modules/economic/connectors/carburants_gouv.py` | data.economie.gouv.fr |  | Carburants Gouv Connector — Prix des carburants en France |
| `Flask/modules/economic/connectors/coincap.py` | api.coincap.io, coincap.io |  | CoinCap Connector pour données cryptomonnaies |
| `Flask/modules/economic/connectors/coingecko.py` | api.coingecko.com, www.coingecko.com | COINGECKO_API_KEY | CoinGecko Connector pour données cryptomonnaies |
| `Flask/modules/economic/connectors/coinmarketcap.py` | coinmarketcap.com, pro-api.coinmarketcap.com | CMC_API_KEY | CoinMarketCap Connector |
| `Flask/modules/economic/connectors/comtrade.py` | comtradeapi.un.org | COMTRADE_API_KEY, COMTRADE_SECONDARY_KEY | Connecteur pour UN Comtrade API |
| `Flask/modules/economic/connectors/fao.py` | www.fao.org |  | FAO Food Price Index Connector |
| `Flask/modules/economic/connectors/fred.py` | api.stlouisfed.org | FRED_API_KEY | FRED Connector pour FluxStrategiques |
| `Flask/modules/economic/connectors/gdelt.py` | api.gdeltproject.org |  | GDELT Structured Connector - Articles via Doc API |
| `Flask/modules/economic/connectors/imf_connector.py` | api.imf.org |  | FMI (IMF) Connector — Indicateurs macro-economiques internationaux |
| `Flask/modules/economic/connectors/insee_news.py` | www.capital.fr, www.francetvinfo.fr, www.lemonde.fr, www.lepoint.fr |  | Connecteur INSEE via presse économique. |
| `Flask/modules/economic/connectors/market_orchestrator.py` |  |  | MarketDataOrchestrator — Point d'entrée unique pour les données de marché. |
| `Flask/modules/economic/connectors/odre_energy.py` | odre.opendatasoft.com |  | Connecteur ODRE (Open Data Reseaux Energie) — eco2mix national. |
| `Flask/modules/economic/connectors/open_prices.py` | prices.openfoodfacts.org |  | Open Prices Connector — API Open Food Facts |
| `Flask/modules/economic/connectors/owid_energy.py` | github.com, owid-public.owid.io |  | OWID Energy Connector — Our World in Data |
| `Flask/modules/economic/connectors/refinery_scraper.py` | abarrelfull.wikidot.com |  | Scraper de raffineries mondiales — abarrelfull.wikidot.com |
| `Flask/modules/economic/connectors/stockdata.py` | api.stockdata.org, www.stockdata.org | STOCKDATA_API_TOKEN | StockData.org Connector |
| `Flask/modules/economic/connectors/yfinance.py` | query1.finance.yahoo.com |  | YFinance Connector pour données financières en temps réel |
| `Flask/modules/game_theory/travel_advisory_connector.py` | cadataapi.state.gov, cs.mfa.gov.cn, data.international.gc.ca, geopolanalytics.fr, opendata.nederlandwereldwijd.nl |  | Avis aux voyageurs officiels : collecte, normalisation, consensus, instantané quotidien et changements. |
| `Flask/modules/game_theory/un_votes_connector.py` | dataverse.harvard.edu |  | UN General Assembly Voting Concordance Connector |
| `Flask/modules/geopolitical/connectors/__init__.py` |  |  |  |
| `Flask/modules/geopolitical/connectors/aisstream.py` |  | AISSTREAM_API_KEY | AISStreamConnector — Trafic maritime temps réel via AISStream.io |
| `Flask/modules/geopolitical/connectors/blitzortung.py` |  |  | Connecteur Blitzortung — Données foudre temps réel via WebSocket |
| `Flask/modules/geopolitical/connectors/earthquake_usgs.py` | earthquake.usgs.gov |  | Connecteur pour l'API USGS Earthquake |
| `Flask/modules/geopolitical/connectors/earthquake_usgs_backup.py` | earthquake.usgs.gov |  | Connecteur pour l'API USGS Earthquake |
| `Flask/modules/geopolitical/connectors/safecast.py` | api.safecast.org |  | Safecast Connector — EMMA Intelligence Platform |
| `Flask/modules/geopolitical/connectors/who.py` | www.who.int |  | WHO Connector — EMMA Intelligence Platform |
| `Flask/modules/geopolitical/connectors/world_bank.py` | api.worldbank.org, datahelpdesk.worldbank.org |  | Connecteur pour l'API World Bank |
| `Flask/modules/maslow/connectors/__init__.py` |  |  |  |
| `Flask/modules/maslow/connectors/dares_connector.py` | data.dares.travail-emploi.gouv.fr |  | Connecteur DARES Open Data (API OpenDataSoft v2.1) — chomage France Travail. |
| `Flask/modules/maslow/connectors/dvf_cerema.py` | apidf-preprod.cerema.fr |  | Connecteur DVF Cerema — accessibilite immobiliere. |
| `Flask/modules/maslow/connectors/insee_melodi.py` | api.insee.fr |  | Connecteur INSEE Melodi (SDMX JSON) — etat civil (nuptialite, natalite). |
| `Flask/modules/satellite/connectors/__init__.py` |  |  |  |
| `Flask/modules/satellite/connectors/celestrak.py` | celestrak.org |  | CelesTrak Connector — EMMA Intelligence Platform |
| `Flask/modules/satellite/connectors/eos_connector.py` | api-connect.eos.com, eos.com | EOS_API_KEY | Connector EOS LandViewer — Couches satellite via WMS EOS. |
| `Flask/modules/satellite/connectors/noaa_gfs_connector.py` | nomads.ncep.noaa.gov |  | NOAA GFS Connector — Télécharge les données vent depuis NOAA GRIB Filter |
| `Flask/modules/satellite/connectors/open_meteo.py` | api.open-meteo.com, archive-api.open-meteo.com, open-meteo.com |  | OpenMeteo Connector - Connexion à l'API OpenMeteo |
| `Flask/modules/satellite/connectors/open_wx.py` |  |  | Connecteur Open-WX-API — donnees environnementales (eau, air, ocean, neige). |
| `Flask/modules/satellite/connectors/owm_connector.py` | api.openweathermap.org | OWM_API_KEY | OpenWeatherMap Connector — Données météo stations via OWM free tier. |
| `Flask/modules/security_governance/connectors/__init__.py` |  |  | Security Governance Connectors Module |
| `Flask/modules/security_governance/connectors/acled.py` | acleddata.com | ACLED_EMAIL, ACLED_PASSWORD | ACLED Connector |
| `Flask/modules/security_governance/connectors/conflicts_template.py` |  |  | ConflictsConnector |
| `Flask/modules/security_governance/connectors/corruption_template.py` |  |  |  |
| `Flask/modules/security_governance/connectors/hdx_template.py` |  |  |  |
| `Flask/modules/security_governance/connectors/sanctions_template.py` |  |  |  |
| `Flask/modules/security_governance/connectors/threats_template.py` |  |  |  |
| `Flask/oecd_connector.py` | data.oecd.org, sdmx.oecd.org |  | Connecteur OECD pour données socio-démographiques |
| `Flask/remote_llm_client.py` |  |  | Client pour interagir avec les API de LLM distants (OpenAI, Anthropic, etc.) |
| `Flask/sdr/services/websdr_client.py` | remoteradio.changeip.org, sdrpt.dynip.sapo.pt, thomas0177.ddns.net |  | WebSDR Client - Connexion WebSocket aux serveurs OpenWebRX |
| `Flask/security/connectors/acled_connector.py` |  |  | ACLED Connector |
| `Flask/security/connectors/base_connector.py` |  |  | Base Security Connector |
| `Flask/security/connectors/conflicts_connector.py` |  |  | Conflicts Connector |
| `Flask/security/connectors/corruption_connector.py` |  |  | Corruption Connector |
| `Flask/security/connectors/hdx_connector.py` |  |  | HDX Connector |
| `Flask/security/connectors/sanctions_connector.py` |  |  | Sanctions Connector |
| `Flask/security/connectors/threats_connector.py` |  |  | Threats Connector |
| `Flask/security_governance/abuse_ch_connector.py` | abuse.ch, auth.abuse.ch, geopolanalytics.fr, mb-api.abuse.ch, threatfox-api.abuse.ch | ABUSECH_API_KEY | Connecteur abuse.ch — Threat Intelligence (MalwareBazaar + ThreatFox + URLhaus) |
| `Flask/security_governance/acled_archive_connector.py` | acleddata.com, api.acleddata.com |  | DEPRECATED 2026-09-11 — Ne plus utiliser. |
| `Flask/security_governance/acled_connector.py` | acleddata.com, api.acleddata.com, apidocs.acleddata.com, developer.acleddata.com | ACLED_API_KEY, ACLED_EMAIL, ACLED_PASSWORD | Connecteur ACLED (Armed Conflict Location & Event Data) |
| `Flask/security_governance/acled_hapi_connector.py` | hapi.humdata.org |  | ACLED par HDX HAPI (Humanitarian API) : séries mensuelles par pays, sans téléchargement de fichier (audit, addendum 79). |
| `Flask/security_governance/acled_hdx_connector.py` | data.humdata.org |  | Connecteur ACLED via HDX (Humanitarian Data Exchange) |
| `Flask/security_governance/alienvault_otx_connector.py` | github.com, otx.alienvault.com | ALIENVAULT_OTX_API_KEY | Connecteur AlienVault OTX (Open Threat Exchange) |
| `Flask/security_governance/cve_nvd_connector.py` | github.com, services.nvd.nist.gov |  | Connecteur CVE/NVD (National Vulnerability Database) |
| `Flask/security_governance/dg_tresor_connector.py` | gels-avoirs.dgtresor.gouv.fr |  | Connecteur DG Trésor — Gels d'avoirs et sanctions françaises |
| `Flask/security_governance/douanes_edi_connector.py` |  |  | Connecteur Sanctions Françaises (anciennement Douanes EDI) |
| `Flask/security_governance/eu_sanctions_connector.py` | github.com, webgate.ec.europa.eu, www.sanctionsmap.eu |  | Connecteur EU Sanctions - Récupère les sanctions de l'Union Européenne |
| `Flask/security_governance/french_sanctions_connector.py` |  |  | Connecteur Sanctions Françaises - Source principale |
| `Flask/security_governance/gdacs_connector.py` | geopolanalytics.fr, purl.org, www.gdacs.org, www.georss.org, www.w3.org |  | Connecteur GDACS - Global Disaster Alert Coordination System |
| `Flask/security_governance/hdx_primary_connector.py` |  |  | Connecteur principal UN OCHA HDX (Humanitarian Data Exchange) |
| `Flask/security_governance/icc_connector.py` | en.wikipedia.org, geopolanalytics.fr |  | Connecteur CPI/ICC (Cour Penale Internationale / International Criminal Court) |
| `Flask/security_governance/ocha_hdx_connector.py` | data.humdata.org, github.com |  | Connecteur UN OCHA / HDX (Humanitarian Data Exchange) |
| `Flask/security_governance/ofac_sdn_connector.py` | github.com, sanctionslistservice.ofac.treas.gov |  | Connecteur OFAC Consolidated (Specially Designated Nationals + listes sectorielles) |
| `Flask/security_governance/opensanctions_connector.py` | api.opensanctions.org, data.opensanctions.org, www.opensanctions.org | OPENSANCTIONS_API_KEY | Connecteur OpenSanctions - API de recherche et matching d'entités sanctionnées |
| `Flask/security_governance/transparency_cpi_connector.py` | github.com, raw.githubusercontent.com, www.transparency.org |  | Connecteur Transparency International CPI (Corruption Perceptions Index) |
| `Flask/security_governance/ucdp_connector.py` | github.com, ucdp.uu.se, ucdpapi.pcr.uu.se, ucdpapi.uu.se | UCDP_ACCESS_TOKEN | Connecteur UCDP (Uppsala Conflict Data Program) - Données de conflits armés |
| `Flask/security_governance/un_sanctions_connector.py` | scsanctions.un.org |  | Connecteur ONU — Liste consolidée des sanctions du Conseil de Sécurité |
| `Flask/security_governance/worldbank_corruption_connector.py` | api.worldbank.org, github.com |  | Connecteur World Bank - Control of Corruption |
| `Flask/youtube_api_connector.py` | developers.google.com, www.youtube.com | REDIS_URL, YOUTUBE_API_KEY | Connecteur YouTube Data API v3 |

## 5. Tâches planifiées (beat)

| Entrée | Tâche | Planification | File |
|---|---|---|---|
| `aggregate-chokepoint-transit` | `Flask.tasks.scheduled_tasks.aggregate_chokepoint_transit` | `{"minute": "*/30"}` | data |
| `agri-flows` | `geopol.economic.agri_flows` | `{"hour": 5, "minute": 41, "day_of_week": "1"}` | data |
| `agri-inputs` | `geopol.economic.agri_inputs` | `{"hour": 5, "minute": 23}` | data |
| `ais-snapshot` | `Flask.tasks.scheduled_tasks.ais_snapshot` | `{"minute": "*/10"}` | stream |
| `akshare-carry-trade` | `Flask.tasks.scheduled_tasks.precompute_akshare_carry_trade` | `{"minute": 0, "hour": 22}` | data |
| `akshare-market-closed` | `Flask.tasks.scheduled_tasks.precompute_flux_akshare` | `{"minute": 20, "hour": "0,11,13,15,17,19,21,23"}` | data |
| `akshare-market-open` | `Flask.tasks.scheduled_tasks.precompute_akshare_strategic` | `{"minute": "0,30", "hour": "1-9"}` | data |
| `akshare-strategic-indices` | `Flask.tasks.scheduled_tasks.precompute_akshare_strategic_indices` | `{"minute": 45, "hour": "2,8,14"}` | data |
| `analyze-propagation` | `Flask.tasks.scheduled_tasks.analyze_propagation` | `{"hour": "1,7,13,19", "minute": 30}` | data |
| `archive-daily-prices` | `geopol.archive.record_daily_prices` | `{"hour": 0, "minute": 50}` | slow |
| `archive-daily-prices-full` | `geopol.archive.record_daily_prices` | `{"hour": 3, "minute": 20, "day_of_week": "sunday"}` | slow |
| `archive-volatile-series` | `geopol.archive.archive_volatile_series` | `{"hour": "1,7,13,19", "minute": 25}` | data |
| `archiviste-contexts-precompute` | `Flask.tasks.scheduled_tasks.precompute_archiviste_contexts` | `{"hour": "*/6", "minute": 45}` | data |
| `archiviste-ensure-seeded` | `Flask.tasks.scheduled_tasks.archiviste_ensure_seeded` | `{"hour": 5, "minute": 10, "day_of_week": "sunday"}` | data |
| `archiviste-ingest-local-sources` | `Flask.tasks.scheduled_tasks.archiviste_ingest_local_sources` | `{"hour": 4, "minute": 30, "day_of_month": "1"}` | data |
| `batch-yfinance` | `Flask.tasks.scheduled_tasks.batch_refresh_yfinance` | `{"minute": 0}` | data |
| `boj-snapshot` | `Flask.tasks.scheduled_tasks.boj_snapshot` | `{"hour": "3,9,15", "minute": 10}` | data |
| `cache-per-forward` | `Flask.tasks.pattern_tasks.cache_per_forward` | `{"hour": 7, "minute": 10}` | data |
| `channel-calibration` | `Flask.tasks.sdr_tasks.channel_calibration_scan` | `{"minute": "5,35"}` | data |
| `check-alerts` | `geopol.auth.check_alerts` | `{"minute": "*/30"}` |  |
| `check-causal-outcomes` | `Flask.tasks.pattern_tasks.check_causal_outcomes` | `{"hour": "*/6", "minute": 45}` | data |
| `check-economic-price-alerts` | `geopol.auth.check_economic_price_alerts` | `{"minute": "*/30"}` | data |
| `check-sdr-servers` | `Flask.tasks.scheduled_tasks.check_sdr_servers` | `{"hour": "6,14,22", "minute": 0}` | data |
| `classify-unclassified-tickers` | `Flask.tasks.ticker_tasks.classify_unclassified_tickers` | `{"hour": 5, "minute": 47}` | data |
| `cleanup-cache` | `Flask.tasks.scheduled_tasks.cleanup_old_cache` | `{"day_of_week": "sun", "hour": 2, "minute": 0}` | data |
| `compute-esi` | `geopol.energy.compute_esi` | `{"hour": 6, "minute": 0}` | celery |
| `compute-facteur-z` | `geopol.social.compute_facteur_z` | `{"hour": "0,6,12,18", "minute": 15}` | data |
| `compute-freight-tension` | `Flask.tasks.scheduled_tasks.compute_freight_tension` | `{"hour": "6,10,14,18,22", "minute": 50}` | data |
| `compute-game-theory-ormuz` | `Flask.tasks.scheduled_tasks.compute_game_theory` | `{"hour": "3,9,15,21", "minute": 30}` |  |
| `compute-gold-rate-correlation` | `Flask.tasks.pattern_tasks.compute_gold_rate_correlation` | `{"hour": 7, "minute": 20}` | data |
| `compute-market-fear-greed` | `Flask.tasks.scheduled_tasks.compute_market_fear_greed` | `{"hour": "6,8,10,12,14,16,18,20,22,0", "minute": 15}` | data |
| `compute-sector-rotation` | `Flask.tasks.pattern_tasks.compute_sector_rotation` | `{"hour": 7, "minute": 30}` | data |
| `daily-report` | `geopol.auth.daily_report` | `{"hour": 8, "minute": 30}` | data |
| `ds-agent-cycle` | `Flask.tasks.ds_agent_tasks.ds_agent_cycle` | `{"minute": 0, "hour": "*/3"}` | llm |
| `editorial-fetch-emails` | `Flask.tasks.editorial_tasks.fetch_editorial_emails` | `{"minute": "*/5"}` |  |
| `editorial-generate-note` | `geopol.editorial.generate_note` | `{"hour": "6,12,18", "minute": 33}` | llm |
| `env-airquality-fetch` | `geopol.env.fetch_airquality` | `{"minute": 23}` | data |
| `env-ocean-fetch` | `geopol.env.fetch_ocean` | `{"minute": "13,43"}` | data |
| `env-omega-signals` | `geopol.env.compute_signals` | `{"minute": 53}` | data |
| `env-snow-fetch` | `geopol.env.fetch_snow` | `{"hour": "4,10,16,22", "minute": 17}` | data |
| `env-water-fetch` | `geopol.env.fetch_water` | `{"minute": "7,22,37,52"}` | data |
| `eu-measures-refresh` | `geopol.economic.eu_measures_refresh` | `{"minute": 27}` | data |
| `evaluate-market-analogues` | `Flask.tasks.pattern_tasks.refresh_market_analogues` | `{"hour": 5, "minute": 10, "day_of_week": "sunday"}` | slow |
| `evaluate-omega-hit-rate` | `Flask.tasks.scheduled_tasks.evaluate_omega_hit_rate_task` | `{"hour": 6, "minute": 0}` | data |
| `event-detector` | `Flask.tasks.event_detector_tasks.detect_events` | `{"minute": "*/45"}` | data |
| `fetch-bdi-proxy` | `Flask.tasks.pattern_tasks.fetch_bdi_proxy` | `{"hour": 7, "minute": 0}` | data |
| `fetch-eurostat-energy` | `geopol.energy.fetch_eurostat_energy` | `{"hour": 5, "minute": 30, "day_of_week": "1"}` | celery |
| `fetch-fear-greed` | `Flask.tasks.scheduled_tasks.fetch_fear_greed_index` | `{"hour": "6,12,18,0", "minute": 5}` |  |
| `fetch-odre-extended` | `geopol.energy.fetch_odre_extended` | `{"hour": "*/6", "minute": 43}` | data |
| `fetch-odre-national` | `geopol.energy.fetch_odre_national` | `{"hour": "*/2", "minute": 10}` | celery |
| `fetch-owid-energy` | `geopol.energy.fetch_owid` | `{"day_of_week": "monday", "hour": 4, "minute": 0}` | celery |
| `fetch-rss` | `Flask.tasks.scheduled_tasks.fetch_rss_auto` | `{"hour": "*/2", "minute": 0}` |  |
| `fetch-social` | `Flask.tasks.scheduled_tasks.fetch_social_auto` | `{"hour": "*/4", "minute": 5}` | data |
| `fetch-sox-index` | `Flask.tasks.pattern_tasks.fetch_sox_index` | `{"minute": "15"}` | data |
| `fft-daily-summary` | `Flask.tasks.sdr_tasks.fft_daily_summary` | `{"hour": 23, "minute": 50}` | data |
| `fft-spectrum-scan` | `Flask.tasks.sdr_tasks.fft_spectrum_scan` | `{"minute": "*/10"}` | data |
| `flux-alerts` | `Flask.tasks.scheduled_tasks.generate_flux_alerts` | `{"hour": "8,20", "minute": 15}` | data |
| `flux-gdelt-signals` | `Flask.tasks.scheduled_tasks.precompute_flux_gdelt_signals` | `{"hour": "8,20", "minute": 0}` | data |
| `flux-hhi-temporal` | `Flask.tasks.scheduled_tasks.precompute_hhi_temporal` | `{"hour": "*/8", "minute": 17}` | data |
| `flux-macro-precompute` | `Flask.tasks.scheduled_tasks.precompute_flux_macro` | `{"minute": 0, "hour": "*/6"}` | data |
| `flux-prices-precompute` | `Flask.tasks.scheduled_tasks.precompute_flux_prices` | `{"minute": 15, "hour": "*/2"}` | data |
| `flux-risk-precompute` | `Flask.tasks.scheduled_tasks.precompute_flux_risk` | `{"minute": 0}` | data |
| `flux-trade-precompute` | `Flask.tasks.scheduled_tasks.precompute_flux_trade` | `{"minute": 0, "hour": 7}` | data |
| `gt-bilateral-trade` | `geopol.game_theory.bilateral_trade` | `{"hour": 5, "minute": 53, "day_of_week": "1"}` | data |
| `health-check` | `Flask.tasks.scheduled_tasks.health_check` | `{"hour": "*/6", "minute": 0}` | data |
| `herodote-enrich-and-ingest` | `Flask.tasks.scheduled_tasks.herodote_enrich_and_ingest` | `{"hour": 2, "minute": 0, "day_of_week": "wednesday"}` | data |
| `hf-dataset-ingest` | `geopol.hf.ingest_datasets` | `{"day_of_week": "tue,fri", "hour": 3, "minute": 17}` | data |
| `homepage-snapshot` | `tasks.snapshot.build_homepage` | `{"minute": "*/3"}` |  |
| `ia-report-eco-strategique` | `tasks.ia.generate_report` | `{"hour": "7,11,15,19", "minute": 30}` | llm |
| `ia-report-eco-strategique-fr` | `tasks.ia.generate_report` | `{"hour": "8,12,16,20", "minute": 0}` | llm |
| `ia-report-geo-securite` | `tasks.ia.generate_report` | `{"hour": "6,18", "minute": 0}` | llm |
| `ia-report-geo-securite-fr` | `tasks.ia.generate_report` | `{"hour": "6,18", "minute": 30}` | llm |
| `imf-elibrary-enrich` | `Flask.tasks.scheduled_tasks.imf_elibrary_enrich` | `{"hour": 4, "minute": 0, "day_of_week": "sunday"}` | data |
| `investo-conflict-index` | `geopol.investo.precompute_conflict_index` | `{"minute": 50, "hour": 4}` | data |
| `investo-daily-report` | `geopol.investo.generate_daily_report` | `{"minute": 30, "hour": 7}` | llm |
| `investo-precompute-board` | `geopol.investo.precompute_board` | `{"minute": 20, "hour": "*/1"}` | data |
| `investo-precompute-facteur-z` | `geopol.investo.precompute_facteur_z` | `{"minute": 35, "hour": "*/2"}` | data |
| `investo-precompute-history` | `geopol.investo.precompute_history` | `{"minute": 17, "hour": "7,11,15,19"}` | data |
| `investo-precompute-insight` | `geopol.investo.precompute_insight` | `{"minute": 37, "hour": "1,7,13,19"}` | llm |
| `investo-precompute-macro-pulse` | `geopol.investo.precompute_macro_pulse` | `{"minute": 30, "hour": "*/2"}` | data |
| `investo-precompute-macro-sources` | `geopol.investo.precompute_macro_sources` | `{"minute": 10, "hour": "6,18"}` | data |
| `investo-precompute-sector-intel` | `geopol.investo.precompute_sector_intel` | `{"minute": 40, "hour": "*/2"}` | data |
| `investo-prehydrate-caches` | `geopol.investo.prehydrate_caches` | `{"minute": 43, "hour": "5,17"}` | data |
| `investo-snapshot-risk-daily` | `geopol.investo.snapshot_risk_daily` | `{"minute": 0, "hour": 6}` | data |
| `learning-check` | `Flask.tasks.learning_tasks.trigger_continuous_learning` | `{"minute": "*/30"}` | slow |
| `lightning-snapshot` | `Flask.tasks.scheduled_tasks.lightning_snapshot` | `{"minute": "*/10"}` | stream |
| `map-conflicts` | `Flask.tasks.scheduled_tasks.fetch_conflicts_snapshot` | `{"minute": "0", "hour": "*/1"}` | data |
| `map-earthquakes` | `Flask.tasks.scheduled_tasks.fetch_earthquakes_snapshot` | `{"minute": "*/30"}` |  |
| `map-firms` | `Flask.tasks.scheduled_tasks.fetch_firms_snapshot` | `{"minute": "*/30"}` | data |
| `map-market-anomalies` | `Flask.tasks.scheduled_tasks.fetch_market_anomalies_snapshot` | `{"hour": "*/2", "minute": 45}` | data |
| `map-safecast` | `Flask.tasks.scheduled_tasks.fetch_safecast_snapshot` | `{"hour": "*/1", "minute": 55}` |  |
| `map-weather-stations` | `Flask.tasks.scheduled_tasks.fetch_weather_stations_snapshot` | `{"minute": "15,45"}` |  |
| `map-who` | `Flask.tasks.scheduled_tasks.fetch_who_snapshot` | `{"hour": "*/2", "minute": 50}` |  |
| `map-wind-grid` | `Flask.tasks.scheduled_tasks.fetch_wind_grid_snapshot` | `{"hour": "*/6", "minute": 15}` |  |
| `maslow-compute-pyramid-cn` | `geopol.maslow.compute_pyramid` | `{"hour": 7, "minute": 33}` | data |
| `maslow-compute-pyramid-de` | `geopol.maslow.compute_pyramid` | `{"hour": 7, "minute": 17}` | data |
| `maslow-compute-pyramid-fr` | `geopol.maslow.compute_pyramid` | `{"hour": 6, "minute": 30}` | data |
| `maslow-compute-pyramid-jp` | `geopol.maslow.compute_pyramid` | `{"hour": 7, "minute": 0}` | data |
| `maslow-compute-pyramid-us` | `geopol.maslow.compute_pyramid` | `{"hour": 6, "minute": 45}` | data |
| `maslow-dares-chomage` | `geopol.maslow.fetch_dares_chomage` | `{"hour": 5, "minute": 30, "day_of_week": 1}` | data |
| `maslow-dvf-affordability` | `geopol.maslow.fetch_dvf_affordability` | `{"hour": 5, "minute": 0, "day_of_week": 1}` | data |
| `maslow-gdelt-macro-bridge` | `geopol.maslow.compute_gdelt_macro_bridge` | `{"hour": "8,20", "minute": 30}` | data |
| `maslow-melodi-etat-civil` | `geopol.maslow.fetch_melodi_etat_civil` | `{"hour": 5, "minute": 40, "day_of_week": 1}` | data |
| `maslow-rss-cohesion-bridge` | `geopol.maslow.compute_rss_cohesion_bridge` | `{"hour": 6, "minute": 0}` | data |
| `maslow-social-bridge` | `geopol.maslow.compute_social_bridge` | `{"hour": "5,11,17,23", "minute": 45}` | data |
| `maslow-social-bridge-us` | `geopol.maslow.compute_social_bridge_us` | `{"hour": "5,11,17,23", "minute": 50}` | data |
| `narrative-patterns-precompute` | `Flask.tasks.scheduled_tasks.precompute_narrative_patterns` | `{"hour": "*/4", "minute": 30}` | slow |
| `nber-enrich-and-ingest` | `Flask.tasks.scheduled_tasks.nber_enrich_and_ingest` | `{"hour": 3, "minute": 30}` | data |
| `omega-sweep` | `Flask.tasks.scheduled_tasks.omega_sweep` | `{"minute": "*/15"}` |  |
| `opensky-snapshot` | `Flask.tasks.scheduled_tasks.opensky_snapshot` | `{"minute": "*/10"}` | stream |
| `oracle-lora-calibrate` | `tasks.oracle.lora_calibrate` | `{"day_of_week": "*/3", "hour": 2, "minute": 5}` | data |
| `oracle-pipeline` | `tasks.oracle.run_pipeline` | `{"hour": "*/2", "minute": 45}` | llm |
| `oracle-validate` | `tasks.oracle.validate_forecasts` | `{"hour": "*/6", "minute": 50}` | data |
| `osome-dashboard-cache` | `Flask.tasks.scheduled_tasks.build_osome_cache` | `{"hour": "*/2", "minute": 50}` | data |
| `persee-enrich-and-ingest` | `Flask.tasks.scheduled_tasks.persee_enrich_and_ingest` | `{"hour": 1, "minute": 0, "day_of_week": "friday"}` | data |
| `politico-aggregate-daily` | `geopol.politico.aggregate_daily` | `{"minute": 45, "hour": "*/4"}` | data |
| `politico-scan-mentions` | `geopol.politico.scan_mentions` | `{"minute": 15, "hour": "*/2"}` | data |
| `politico-snapshot-redis` | `geopol.politico.snapshot_to_redis` | `{"minute": 0, "hour": "*/3"}` | data |
| `politico-social-CN` | `geopol.politico.social_country` | `{"minute": 30, "hour": "14"}` | data |
| `politico-social-EU` | `geopol.politico.social_country` | `{"minute": 30, "hour": "18"}` | data |
| `politico-social-FR` | `geopol.politico.social_country` | `{"minute": 30, "hour": "1"}` | data |
| `politico-social-RU` | `geopol.politico.social_country` | `{"minute": 30, "hour": "10"}` | data |
| `politico-social-US` | `geopol.politico.social_country` | `{"minute": 30, "hour": "6"}` | data |
| `precompute-bond-signals` | `Flask.tasks.scheduled_tasks.precompute_bond_signals` | `{"hour": "4,9,12,18", "minute": 50}` | data |
| `precompute-breadth` | `Flask.tasks.scheduled_tasks.precompute_breadth` | `{"hour": "7,11,15,19,23", "minute": 40}` | data |
| `precompute-carry-trade` | `Flask.tasks.scheduled_tasks.precompute_carry_trade` | `{"hour": "4,8,12,16,20", "minute": 55}` | data |
| `precompute-cascade-index` | `Flask.tasks.scheduled_tasks.precompute_cascade_index` | `{"hour": "5,9,13,17,21", "minute": 10}` | data |
| `precompute-concentration` | `Flask.tasks.scheduled_tasks.precompute_concentration` | `{"hour": "2,14", "minute": 15}` | data |
| `precompute-correlations` | `Flask.tasks.scheduled_tasks.precompute_correlations` | `{"hour": "6,10,14,18,22", "minute": 25}` | data |
| `precompute-crypto-prices` | `Flask.tasks.scheduled_tasks.precompute_crypto_prices` | `{"hour": "4,9,12,18", "minute": 45}` | data |
| `precompute-fred-bankrate` | `Flask.tasks.scheduled_tasks.precompute_fred_bankrate` | `{"hour": 8, "minute": 30}` | data |
| `precompute-fred-real-rates` | `Flask.tasks.scheduled_tasks.precompute_fred_real_rates` | `{"hour": 9, "minute": 30}` | data |
| `precompute-fred-sovereign-bonds` | `Flask.tasks.scheduled_tasks.precompute_fred_sovereign_bonds` | `{"hour": "4,12", "minute": 17}` | data |
| `precompute-fred-us-macro` | `Flask.tasks.scheduled_tasks.precompute_fred_us_macro` | `{"hour": 9, "minute": 0}` | data |
| `precompute-imf-bis` | `Flask.tasks.scheduled_tasks.precompute_imf_bis` | `{"hour": 4, "minute": 0}` | data |
| `precompute-logistics-stress` | `Flask.tasks.scheduled_tasks.precompute_logistics_stress` | `{"hour": "7,11,15,19,23", "minute": 20}` | data |
| `precompute-market-movers` | `Flask.tasks.scheduled_tasks.precompute_market_movers` | `{"hour": "4,9,11,18", "minute": 42}` | data |
| `precompute-market-regime` | `Flask.tasks.scheduled_tasks.precompute_market_regime` | `{"hour": "6,10,14,18,22", "minute": 35}` | data |
| `precompute-price-history` | `Flask.tasks.scheduled_tasks.precompute_price_history` | `{"hour": 5, "minute": 0}` | data |
| `precompute-real-cost-index` | `Flask.tasks.scheduled_tasks.precompute_real_cost_index` | `{"hour": "8,20", "minute": 30}` | data |
| `precompute-refuge-flow` | `Flask.tasks.scheduled_tasks.precompute_refuge_flow` | `{"hour": "7,11,15,19,23", "minute": 45}` | data |
| `precompute-rss-logistics` | `Flask.tasks.scheduled_tasks.precompute_rss_logistics` | `{"hour": "6,10,14,18,22", "minute": 45}` | data |
| `precompute-technical-analysis` | `Flask.tasks.scheduled_tasks.precompute_technical_analysis` | `{"hour": "1,7,13,19", "minute": 40}` | data |
| `precompute-ticker-band` | `Flask.tasks.scheduled_tasks.precompute_ticker_band` | `{"hour": "4,9,11,18", "minute": 40}` | data |
| `promote-omega-correlations` | `Flask.tasks.scheduled_tasks.promote_omega_correlations` | `{"hour": 6, "minute": 30}` | data |
| `radiation-monitors` | `Flask.tasks.sdr_tasks.fetch_radiation_monitors` | `{"minute": "10,40"}` | data |
| `rag-reindex-full` | `geopol.rag.reindex_full` | `{"day_of_week": "sun", "hour": 4, "minute": 0}` | slow |
| `rag-reindex-incremental` | `geopol.rag.reindex_incremental` | `{"hour": "*/2", "minute": 43}` | slow |
| `rebuild-pattern-templates` | `Flask.tasks.pattern_tasks.rebuild_pattern_templates` | `{"hour": 3, "minute": 30}` | data |
| `recalibrate-omega-thresholds` | `Flask.tasks.scheduled_tasks.recalibrate_omega_thresholds_task` | `{"hour": 6, "minute": 15}` | data |
| `refining-crack-spread` | `geopol.refining.compute_crack_spread` | `{"hour": "*/3", "minute": 47}` | data |
| `refining-scrape-refineries` | `geopol.refining.scrape_refineries` | `{"day_of_week": "1", "hour": 5, "minute": 13}` | data |
| `refresh-fred-credit` | `Flask.tasks.pattern_tasks.refresh_fred_credit` | `{"hour": 7, "minute": 50}` | data |
| `refresh-fund-holdings` | `Flask.tasks.scheduled_tasks.refresh_fund_holdings` | `{"hour": 14, "minute": 41}` | slow |
| `refresh-futures-curve` | `Flask.tasks.pattern_tasks.refresh_futures_curve` | `{"hour": 7, "minute": 40}` | data |
| `refresh-game-theory-conflicts` | `Flask.tasks.scheduled_tasks.refresh_game_theory_conflicts` | `{"hour": 4, "minute": 47}` | slow |
| `refresh-market-analogues` | `Flask.tasks.pattern_tasks.refresh_market_analogues` | `{"hour": 2, "minute": 10}` | slow |
| `refresh-price-timeseries` | `Flask.tasks.pattern_tasks.refresh_price_timeseries` | `{"hour": 7, "minute": 35}` | data |
| `refresh-sec-catalogue` | `Flask.tasks.ticker_tasks.refresh_sec_catalogue` | `{"hour": 5, "minute": 23}` | data |
| `refresh-snapshot-commodities` | `Flask.tasks.pattern_tasks.refresh_snapshot_commodities` | `{"hour": 7, "minute": 47}` | data |
| `refresh-snapshot-crypto` | `Flask.tasks.pattern_tasks.refresh_snapshot_crypto` | `{"hour": 7, "minute": 46}` | data |
| `refresh-snapshot-markets` | `Flask.tasks.pattern_tasks.refresh_snapshot_markets` | `{"hour": 7, "minute": 45}` | data |
| `refresh-social-fragility` | `Flask.tasks.scheduled_tasks.refresh_social_fragility` | `{"hour": 5, "minute": 23}` | slow |
| `refresh-travel-advisories` | `Flask.tasks.scheduled_tasks.refresh_travel_advisories` | `{"hour": 6, "minute": 15}` | celery |
| `refresh-un-votes` | `Flask.tasks.scheduled_tasks.refresh_un_votes` | `{"hour": 5, "minute": 0, "day_of_week": "0"}` | celery |
| `refresh-watched-tickers` | `Flask.tasks.ticker_tasks.refresh_watched_tickers` | `{"hour": "7,8,9,10,11,12,13,14,15,16,17,18,19,20,21", "minute": 53}` | data |
| `relations-gdelt-hourly` | `geopol.relations.collect_gdelt` | `{"minute": 25}` | data |
| `relations-state-measures` | `geopol.relations.collect_state_measures` | `{"hour": "6,18", "minute": 40}` | data |
| `relations-un-security-council` | `geopol.relations.collect_un_security_council` | `{"hour": "7,19", "minute": 50}` | data |
| `repair-article-dates` | `Flask.tasks.scheduled_tasks.repair_article_dates` | `{"minute": 40}` | data |
| `resonance-compute` | `Flask.tasks.scheduled_tasks.resonance_compute` | `{"hour": "5,11,17,23", "minute": 15}` | data |
| `rss-feed-housekeeping` | `Flask.tasks.scheduled_tasks.rss_feed_housekeeping` | `{"hour": 4, "minute": 35}` | data |
| `sat-cdse-token-refresh` | `Flask.tasks.yolo_tasks.refresh_cdse_token` | `{"minute": "*/25"}` | data |
| `scan-port-occupancy` | `Flask.tasks.scheduled_tasks.scan_port_occupancy` | `{"hour": "6,14,22", "minute": 30}` | data |
| `sdr-daily-station-recheck` | `Flask.tasks.sdr_tasks.sdr_daily_station_recheck` | `{"hour": 4, "minute": 30}` | celery |
| `sdr-space-weather` | `Flask.tasks.sdr_tasks.fetch_space_weather` | `{"minute": "3,18,33,48"}` | data |
| `sec-abuse-ch` | `tasks.security.refresh_abuse_ch` | `{"hour": 5, "minute": 43}` | data |
| `sec-acled-data` | `tasks.security.refresh_acled_data` | `{"hour": "*/2", "minute": 25}` | data |
| `sec-apt-threats` | `tasks.security.refresh_apt_threats` | `{"hour": "*/4", "minute": 30}` | data |
| `sec-corruption` | `tasks.security.refresh_corruption` | `{"hour": "*/12", "minute": 20}` | data |
| `sec-crime-interpol` | `tasks.security.refresh_crime_interpol` | `{"hour": "*/12", "minute": 15}` | data |
| `sec-cve-threats` | `tasks.security.refresh_cve_threats` | `{"hour": "*/4", "minute": 15}` | data |
| `sec-cyber-rss` | `tasks.security.scan_cyber_rss` | `{"hour": 3, "minute": 30}` | data |
| `sec-death-stats` | `tasks.security.refresh_death_stats` | `{"minute": "*/15"}` | data |
| `sec-gdacs` | `tasks.security.refresh_gdacs` | `{"minute": 37}` | data |
| `sec-gdelt-news` | `tasks.security.refresh_gdelt_recent_news` | `{"minute": "*/30"}` | data |
| `sec-icc-data` | `tasks.security.refresh_icc_data` | `{"day_of_week": "monday", "hour": 6, "minute": 17}` | data |
| `sec-local-conflicts` | `tasks.security.refresh_local_conflicts` | `{"minute": "*/30"}` | data |
| `sec-ocha-data` | `tasks.security.refresh_ocha_data` | `{"hour": "*/6", "minute": 20}` | data |
| `sec-opensanctions-bulk-monthly` | `tasks.security.download_opensanctions_bulk` | `{"day_of_month": "1", "hour": 4, "minute": 30}` | data |
| `sec-otx-data` | `tasks.security.refresh_otx_data` | `{"hour": "*/6", "minute": 30}` | data |
| `sec-sanctions` | `tasks.security.refresh_sanctions` | `{"hour": "*/4", "minute": 10}` | data |
| `sec-widget-data` | `tasks.security.refresh_widget_data` | `{"minute": "*/20"}` | data |
| `strategic-deps-precompute` | `Flask.tasks.strategic_deps_tasks.precompute_vulnerability_scores` | `{"hour": "*/2", "minute": 50}` | data |
| `strategic-deps-prices` | `Flask.tasks.strategic_deps_tasks.precompute_price_enrichment` | `{"hour": "9,12,16,20", "minute": 5}` | data |
| `strategic-deps-snapshot-daily` | `Flask.tasks.strategic_deps_tasks.snapshot_vulnerability_scores` | `{"hour": 6, "minute": 15}` | data |
| `strategic-events-maintenance` | `Flask.tasks.event_detector_tasks.maintain_strategic_events` | `{"hour": "3", "minute": "30"}` | data |
| `stress-index` | `Flask.tasks.scheduled_tasks.compute_stress_index` | `{"hour": "*/6", "minute": 45}` | data |
| `tag-recent-themes` | `Flask.tasks.scheduled_tasks.tag_recent_articles_themes` | `{"minute": 25}` | data |
| `trade-alerts-compute` | `Flask.tasks.scheduled_tasks.compute_trade_alerts` | `{"minute": 30, "hour": 7}` | data |
| `trade-measures-watch` | `geopol.economic.trade_measures_watch` | `{"hour": 6, "minute": 13}` | data |
| `tradebot-calibrate-confidence` | `geopol.tradebot.calibrate_confidence` | `{"hour": 5, "minute": 17}` | tradebot |
| `tradebot-compute-inertia` | `geopol.tradebot.compute_inertia` | `{"hour": 1, "minute": 40}` | slow |
| `tradebot-daily-snapshot` | `geopol.tradebot.daily_snapshot` | `{"hour": 23, "minute": 55}` | tradebot |
| `tradebot-mark-to-market` | `geopol.tradebot.mark_to_market` | `{"minute": "13,43"}` | tradebot |
| `tradebot-market-wave` | `geopol.tradebot.market_wave` | `{"hour": 2, "minute": 35}` | slow |
| `tradebot-omega-bulletin` | `geopol.tradebot.omega_bulletin` | `{"hour": 4, "minute": 20, "day_of_week": 0}` | slow |
| `tradebot-periodic-scan` | `geopol.tradebot.periodic_scan` | `{"minute": "*/30"}` | tradebot |
| `tradebot-validate-outcomes` | `geopol.tradebot.validate_outcomes` | `{"hour": "*/3", "minute": 37}` | tradebot |
| `update-agricultural` | `Flask.tasks.scheduled_tasks.update_agricultural_data` | `{"hour": "15,21", "minute": 30}` | data |
| `update-asian-markets` | `Flask.tasks.scheduled_tasks.update_asian_markets_data` | `{"hour": "3,7,10", "minute": 35}` | data |
| `update-chinese-futures` | `Flask.tasks.scheduled_tasks.update_chinese_futures` | `{"hour": "1,5,9", "minute": 35}` | data |
| `update-commodities` | `Flask.tasks.scheduled_tasks.update_commodities_cache` | `{"hour": "4,9,11", "minute": 15}` | data |
| `update-eurostat` | `Flask.tasks.scheduled_tasks.update_eurostat_data` | `{"hour": 19, "minute": 30}` | data |
| `update-gdelt-conflicts` | `Flask.tasks.scheduled_tasks.update_gdelt_conflicts` | `{"minute": "*/30"}` | data |
| `update-insee` | `Flask.tasks.scheduled_tasks.update_insee_data` | `{"hour": 19, "minute": 0}` | data |
| `update-markets` | `Flask.tasks.scheduled_tasks.update_markets_data` | `{"hour": 18, "minute": 45}` | data |
| `weak-signals-record` | `geopol.weak_signals.record_and_detect` | `{"minute": 40}` | data |

## 6. Routes HTTP

### `Flask/archiviste_v4/routes`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/` | `index` | `Flask/archiviste_v4/routes/api_routes.py:70` |
| GET | `/` | `index` | `Flask/archiviste_v4/routes/frontend_routes.py:35` |
| POST | `/archive-search` | `archive_search` | `Flask/archiviste_v4/routes/api_routes.py:1182` |
| GET | `/cache-stats` | `cache_stats` | `Flask/archiviste_v4/routes/api_routes.py:271` |
| POST | `/cache/cleanup` | `cleanup_cache` | `Flask/archiviste_v4/routes/api_routes.py:298` |
| POST | `/cache/clear` | `clear_cache` | `Flask/archiviste_v4/routes/api_routes.py:284` |
| GET | `/causal-chains` | `list_causal_chains` | `Flask/archiviste_v4/routes/api_routes.py:1412` |
| POST | `/causal-chains/validate` | `validate_chain` | `Flask/archiviste_v4/routes/api_routes.py:1453` |
| POST | `/compare` | `compare` | `Flask/archiviste_v4/routes/api_routes.py:380` |
| GET | `/compare` | `compare` | `Flask/archiviste_v4/routes/frontend_routes.py:18` |
| GET | `/docs` | `api_docs` | `Flask/archiviste_v4/routes/api_routes.py:83` |
| GET | `/document-stats` | `document_stats` | `Flask/archiviste_v4/routes/api_routes.py:1575` |
| GET | `/enrichment-suggestions/<theme_id>/<period_key>` | `enrichment_suggestions` | `Flask/archiviste_v4/routes/api_routes.py:220` |
| GET | `/health` | `health` | `Flask/archiviste_v4/routes/api_routes.py:510` |
| GET | `/health` | `frontend_health` | `Flask/archiviste_v4/routes/frontend_routes.py:61` |
| POST | `/ingest-sources` | `ingest_sources` | `Flask/archiviste_v4/routes/api_routes.py:1506` |
| GET | `/memory-stats` | `memory_stats` | `Flask/archiviste_v4/routes/api_routes.py:245` |
| GET | `/metrics` | `get_archiviste_metrics_json` | `Flask/archiviste_v4/routes/api_routes.py:539` |
| GET | `/metrics/health` | `get_archiviste_health` | `Flask/archiviste_v4/routes/api_routes.py:580` |
| GET | `/metrics/prometheus` | `get_prometheus_metrics` | `Flask/archiviste_v4/routes/api_routes.py:559` |
| POST | `/metrics/reset` | `reset_archiviste_metrics` | `Flask/archiviste_v4/routes/api_routes.py:620` |
| GET | `/metrics/sources` | `get_source_metrics` | `Flask/archiviste_v4/routes/api_routes.py:599` |
| GET | `/omega-context` | `omega_context` | `Flask/archiviste_v4/routes/api_routes.py:1296` |
| GET | `/periods` | `get_periods` | `Flask/archiviste_v4/routes/api_routes.py:207` |
| POST | `/resilient-analysis` | `resilient_analysis` | `Flask/archiviste_v4/routes/api_routes.py:131` |
| POST | `/search-documents` | `search_documents` | `Flask/archiviste_v4/routes/api_routes.py:1356` |
| GET | `/search-history` | `search_history` | `Flask/archiviste_v4/routes/api_routes.py:1340` |
| POST | `/seed-chains` | `seed_chains` | `Flask/archiviste_v4/routes/api_routes.py:1552` |
| GET | `/sources/status` | `sources_status` | `Flask/archiviste_v4/routes/api_routes.py:312` |
| POST | `/temporal-query` | `temporal_query` | `Flask/archiviste_v4/routes/api_routes.py:644` |
| GET | `/themes` | `get_themes` | `Flask/archiviste_v4/routes/api_routes.py:325` |

### `Flask/assistant_routes.py`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| POST | `/chat` | `assistant_chat` | `Flask/assistant_routes.py:11` |
| POST | `/local-search` | `local_search` | `Flask/assistant_routes.py:147` |
| GET | `/status` | `assistant_status` | `Flask/assistant_routes.py:79` |
| GET | `/test` | `test_assistant` | `Flask/assistant_routes.py:119` |

### `Flask/demographic/routes`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/` | `demographic_dashboard` | `Flask/demographic/routes/pages.py:12` |
| GET | `/analysis` | `analysis_dashboard` | `Flask/demographic/routes/pages.py:47` |
| POST | `/collect` | `collect_data` | `Flask/demographic/routes/api_data.py:133` |
| GET | `/comparison` | `get_indicator_comparison` | `Flask/demographic/routes/api_analysis.py:20` |
| GET | `/correlations` | `get_correlations` | `Flask/demographic/routes/api_analysis.py:107` |
| GET | `/countries` | `get_countries` | `Flask/demographic/routes/api_data.py:58` |
| GET | `/country/<country_code>` | `get_country_data` | `Flask/demographic/routes/api_data.py:102` |
| GET | `/ecb/<flow_ref>` | `collect_ecb` | `Flask/demographic/routes/api_sources.py:133` |
| GET | `/ecb/flows` | `list_ecb_flows` | `Flask/demographic/routes/api_sources.py:163` |
| GET | `/eurostat/<dataset>` | `collect_eurostat` | `Flask/demographic/routes/api_sources.py:30` |
| GET | `/eurostat/datasets` | `list_eurostat_datasets` | `Flask/demographic/routes/api_sources.py:58` |
| GET | `/indicators` | `get_indicators` | `Flask/demographic/routes/api_data.py:80` |
| GET | `/oecd/<country>` | `collect_oecd` | `Flask/demographic/routes/api_sources.py:185` |
| GET | `/oecd/countries` | `list_oecd_countries` | `Flask/demographic/routes/api_sources.py:211` |
| GET | `/sources` | `sources_dashboard` | `Flask/demographic/routes/pages.py:84` |
| GET | `/stats` | `get_analysis_stats` | `Flask/demographic/routes/api_analysis.py:89` |
| GET | `/stats` | `get_stats` | `Flask/demographic/routes/api_data.py:31` |
| GET | `/test` | `api_test` | `Flask/demographic/routes/api_data.py:21` |
| GET | `/trends` | `get_trends` | `Flask/demographic/routes/api_analysis.py:60` |
| GET | `/worldbank/<indicator>` | `collect_worldbank` | `Flask/demographic/routes/api_sources.py:80` |
| GET | `/worldbank/indicators` | `list_worldbank_indicators` | `Flask/demographic/routes/api_sources.py:111` |

### `Flask/dev_cli`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/` | `dev_cli_page` | `Flask/dev_cli/routes.py:35` |
| GET | `/endpoint/<connector_name>` | `get_endpoint` | `Flask/dev_cli/routes.py:249` |
| POST | `/endpoint/test` | `test_endpoint` | `Flask/dev_cli/routes.py:203` |
| POST | `/endpoint/update` | `update_endpoint` | `Flask/dev_cli/routes.py:221` |
| GET | `/endpoints` | `list_endpoints` | `Flask/dev_cli/routes.py:181` |
| POST | `/model` | `set_model` | `Flask/dev_cli/routes.py:360` |
| GET | `/models` | `list_models` | `Flask/dev_cli/routes.py:337` |
| GET | `/poll/<task_id>` | `poll_result` | `Flask/dev_cli/routes.py:266` |
| GET | `/result/<task_id>` | `get_result` | `Flask/dev_cli/routes.py:105` |
| GET | `/results` | `list_results` | `Flask/dev_cli/routes.py:137` |
| POST | `/start` | `start_agent` | `Flask/dev_cli/routes.py:48` |
| GET | `/status` | `agent_status` | `Flask/dev_cli/routes.py:41` |
| POST | `/stop` | `stop_agent` | `Flask/dev_cli/routes.py:56` |
| POST | `/task` | `submit_task` | `Flask/dev_cli/routes.py:64` |

### `Flask/economic/routes`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/` | `dashboard` | `Flask/economic/routes/pages.py:12` |
| GET | `/alerts` | `alerts` | `Flask/economic/routes/pages.py:82` |
| GET | `/api/economic/strategic-metals/<metal_id>` | `get_metal_detail` | `Flask/economic/routes/api_strategic_metals.py:587` |
| GET | `/api/economic/strategic-metals/actors/<material_code>` | `get_actors_route` | `Flask/economic/routes/api_strategic_metals.py:489` |
| GET | `/api/economic/strategic-metals/actors/companies` | `get_actors_companies` | `Flask/economic/routes/api_strategic_metals.py:536` |
| GET | `/api/economic/strategic-metals/actors/tickers` | `get_actors_tickers` | `Flask/economic/routes/api_strategic_metals.py:516` |
| GET | `/api/economic/strategic-metals/applications` | `get_applications_matrix` | `Flask/economic/routes/api_strategic_metals.py:694` |
| GET | `/api/economic/strategic-metals/bottlenecks` | `get_bottlenecks` | `Flask/economic/routes/api_strategic_metals.py:206` |
| GET | `/api/economic/strategic-metals/by-criticite/<niveau>` | `get_metals_by_criticite` | `Flask/economic/routes/api_strategic_metals.py:631` |
| GET | `/api/economic/strategic-metals/byproducts` | `get_byproducts_route` | `Flask/economic/routes/api_strategic_metals.py:246` |
| GET | `/api/economic/strategic-metals/dependency-chains` | `get_dependency_chains` | `Flask/economic/routes/api_strategic_metals.py:73` |
| GET | `/api/economic/strategic-metals/dependency-chains/<material_code>` | `get_dependency_chain_detail` | `Flask/economic/routes/api_strategic_metals.py:112` |
| GET | `/api/economic/strategic-metals/geo-concentration` | `get_geo_concentration` | `Flask/economic/routes/api_strategic_metals.py:331` |
| GET | `/api/economic/strategic-metals/geopolitics` | `get_geopolitical_risks` | `Flask/economic/routes/api_strategic_metals.py:742` |
| GET | `/api/economic/strategic-metals/matrix` | `get_full_matrix` | `Flask/economic/routes/api_strategic_metals.py:556` |
| GET | `/api/economic/strategic-metals/prices` | `get_material_prices` | `Flask/economic/routes/api_strategic_metals.py:475` |
| GET | `/api/economic/strategic-metals/sankey` | `get_sankey_data` | `Flask/economic/routes/api_strategic_metals.py:135` |
| GET | `/api/economic/strategic-metals/scenarios` | `get_scenarios` | `Flask/economic/routes/api_strategic_metals.py:798` |
| GET | `/api/economic/strategic-metals/sectors` | `get_sectors_route` | `Flask/economic/routes/api_strategic_metals.py:273` |
| GET | `/api/economic/strategic-metals/summary` | `get_summary` | `Flask/economic/routes/api_strategic_metals.py:830` |
| GET | `/api/economic/strategic-metals/vulnerability-history` | `get_vulnerability_history` | `Flask/economic/routes/api_strategic_metals.py:428` |
| GET | `/api/economic/strategic-metals/vulnerability-ranking` | `get_vulnerability_ranking` | `Flask/economic/routes/api_strategic_metals.py:297` |
| GET | `/cache` | `cache_monitor` | `Flask/economic/routes/pages.py:103` |
| POST | `/cache/cleanup` | `cleanup_old_cache` | `Flask/economic/routes/api_cache.py:401` |
| GET | `/cache/health` | `cache_health` | `Flask/economic/routes/api_cache.py:158` |
| DELETE | `/cache/invalidate` | `invalidate_cache_key` | `Flask/economic/routes/api_cache.py:204` |
| DELETE | `/cache/invalidate/pattern` | `invalidate_cache_pattern` | `Flask/economic/routes/api_cache.py:254` |
| DELETE | `/cache/invalidate/source/<source>` | `invalidate_cache_source` | `Flask/economic/routes/api_cache.py:313` |
| DELETE | `/cache/invalidate/type/<data_type>` | `invalidate_cache_type` | `Flask/economic/routes/api_cache.py:357` |
| GET | `/cache/metrics` | `get_cache_metrics` | `Flask/economic/routes/api_cache.py:30` |
| GET | `/cache/stats` | `get_cache_stats` | `Flask/economic/routes/api_cache.py:111` |
| GET | `/commodities` | `get_all_commodities` | `Flask/economic/routes/api_commodities.py:20` |
| GET | `/commodities` | `commodities` | `Flask/economic/routes/pages.py:52` |
| GET | `/commodities/agricultural` | `get_agricultural_commodities` | `Flask/economic/routes/api_commodities.py:104` |
| GET | `/commodities/energy` | `get_energy_commodities` | `Flask/economic/routes/api_commodities.py:80` |
| GET | `/commodities/futures` | `get_chinese_futures` | `Flask/economic/routes/api_commodities.py:129` |
| GET | `/commodities/precious-metals` | `get_precious_metals` | `Flask/economic/routes/api_commodities.py:56` |
| GET | `/crypto` | `get_all_cryptos` | `Flask/economic/routes/api_crypto.py:49` |
| GET | `/crypto` | `crypto` | `Flask/economic/routes/pages.py:62` |
| GET | `/crypto/<crypto_id>` | `get_crypto_data` | `Flask/economic/routes/api_crypto.py:22` |
| GET | `/crypto/available` | `get_available_cryptos` | `Flask/economic/routes/api_crypto.py:163` |
| GET | `/crypto/historical/<crypto_id>` | `get_crypto_historical_data` | `Flask/economic/routes/api_crypto.py:78` |
| GET | `/crypto/market-overview` | `get_crypto_market_overview` | `Flask/economic/routes/api_crypto.py:107` |
| GET | `/crypto/news` | `get_crypto_news` | `Flask/economic/routes/api_crypto.py:134` |
| GET | `/crypto/validate-limit` | `validate_crypto_limit` | `Flask/economic/routes/api_crypto.py:192` |
| GET | `/dashboard` | `get_market_dashboard` | `Flask/economic/routes/api_markets.py:63` |
| GET | `/debug/cache` | `debug_cache` | `Flask/economic/routes/api_indicators.py:456` |
| GET | `/debug/eurostat-test` | `debug_eurostat_test` | `Flask/economic/routes/api_indicators.py:528` |
| GET | `/france` | `france` | `Flask/economic/routes/pages.py:22` |
| GET | `/france/available-indicators` | `get_available_indicators` | `Flask/economic/routes/api_indicators.py:186` |
| GET | `/france/cac40/current` | `get_cac40_current` | `Flask/economic/routes/api_indicators.py:339` |
| GET | `/france/cac40/historical` | `get_cac40_historical` | `Flask/economic/routes/api_indicators.py:296` |
| POST | `/france/clear-cache` | `clear_france_cache` | `Flask/economic/routes/api_indicators.py:375` |
| GET | `/france/indicator/<indicator_id>` | `get_indicator_by_id` | `Flask/economic/routes/api_indicators.py:215` |
| POST | `/france/refresh-all` | `refresh_all_france` | `Flask/economic/routes/api_indicators.py:425` |
| GET/POST | `/france/selected-indicators` | `get_selected_indicators` | `Flask/economic/routes/api_indicators.py:251` |
| GET | `/health` | `health_check` | `Flask/economic/routes/api_indicators.py:103` |
| GET | `/indicators/france` | `get_france_indicators` | `Flask/economic/routes/api_indicators.py:21` |
| GET | `/indicators/international` | `get_international_indicators` | `Flask/economic/routes/api_indicators.py:52` |
| GET | `/indicators/summary` | `get_indicators_summary` | `Flask/economic/routes/api_indicators.py:73` |
| GET | `/international` | `international` | `Flask/economic/routes/pages.py:32` |
| GET | `/international/all` | `get_all_indicators` | `Flask/economic/routes/api_international.py:278` |
| GET | `/international/available-indicators` | `get_available_indicators` | `Flask/economic/routes/api_international.py:22` |
| GET | `/international/categories` | `get_categories` | `Flask/economic/routes/api_international.py:51` |
| GET | `/international/category/<category_name>` | `get_indicators_by_category` | `Flask/economic/routes/api_international.py:79` |
| POST | `/international/clear-cache` | `clear_international_cache` | `Flask/economic/routes/api_international.py:313` |
| GET | `/international/dashboard-summary` | `get_dashboard_summary` | `Flask/economic/routes/api_international.py:205` |
| GET | `/international/historical/<indicator_id>` | `get_historical_data` | `Flask/economic/routes/api_international.py:235` |
| GET | `/international/indicator/<indicator_id>` | `get_indicator_by_id` | `Flask/economic/routes/api_international.py:124` |
| POST | `/international/refresh-all` | `refresh_all_international` | `Flask/economic/routes/api_international.py:364` |
| GET/POST | `/international/selected-indicators` | `get_selected_indicators` | `Flask/economic/routes/api_international.py:160` |
| GET | `/markets` | `markets` | `Flask/economic/routes/pages.py:42` |
| GET | `/markets/all-with-asia` | `get_all_indices_with_asia` | `Flask/economic/routes/api_markets.py:309` |
| GET | `/markets/asian` | `get_asian_indices` | `Flask/economic/routes/api_markets.py:272` |
| GET | `/markets/china` | `get_china_market` | `Flask/economic/routes/api_markets.py:293` |
| GET | `/markets/indices` | `get_all_indices` | `Flask/economic/routes/api_markets.py:201` |
| GET | `/markets/indices/<region>` | `get_indices_by_region` | `Flask/economic/routes/api_markets.py:235` |
| GET | `/markets/summary` | `get_market_summary` | `Flask/economic/routes/api_markets.py:256` |
| GET | `/stats` | `get_stats` | `Flask/economic/routes/api_indicators.py:154` |
| GET | `/strategic-metals` | `strategic_metals_visualization` | `Flask/economic/routes/pages_strategic_metals.py:14` |
| GET | `/strategic-metals/<metal_id>` | `metal_detail` | `Flask/economic/routes/pages_strategic_metals.py:30` |
| GET | `/trade-alerts` | `trade_alerts` | `Flask/economic/routes/pages.py:92` |
| GET | `/watchlist` | `get_watchlist` | `Flask/economic/routes/api_watchlist.py:20` |
| POST | `/watchlist` | `add_to_watchlist` | `Flask/economic/routes/api_watchlist.py:58` |
| GET | `/watchlist` | `watchlist` | `Flask/economic/routes/pages.py:72` |
| DELETE | `/watchlist/<int:item_id>` | `remove_from_watchlist` | `Flask/economic/routes/api_watchlist.py:104` |
| PUT | `/watchlist/order` | `update_watchlist_order` | `Flask/economic/routes/api_watchlist.py:123` |
| GET | `/watchlist/stats` | `get_watchlist_stats` | `Flask/economic/routes/api_watchlist.py:150` |

### `Flask/economic_indicators_routes.py`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/api/economic/brics` | `get_brics` | `Flask/economic_indicators_routes.py:172` |
| GET | `/api/economic/commodities` | `get_commodities` | `Flask/economic_indicators_routes.py:96` |
| GET | `/api/economic/currencies` | `get_currencies` | `Flask/economic_indicators_routes.py:111` |
| GET | `/api/economic/dashboard` | `get_economic_dashboard` | `Flask/economic_indicators_routes.py:276` |
| POST | `/api/economic/financial/fetch` | `fetch_financial` | `Flask/economic_indicators_routes.py:40` |
| GET | `/api/economic/financial/latest` | `get_latest_financial` | `Flask/economic_indicators_routes.py:63` |
| GET | `/api/economic/indices` | `get_major_indices` | `Flask/economic_indicators_routes.py:80` |
| POST | `/api/economic/sanctions/fetch` | `fetch_sanctions` | `Flask/economic_indicators_routes.py:191` |
| GET | `/api/economic/sanctions/summary` | `get_sanctions_summary` | `Flask/economic_indicators_routes.py:209` |
| GET | `/api/economic/timeseries/<indicator_key>` | `get_timeseries` | `Flask/economic_indicators_routes.py:228` |
| POST | `/api/economic/timeseries/save` | `save_timeseries` | `Flask/economic_indicators_routes.py:249` |
| GET | `/api/economic/worldbank/country/<country_code>` | `get_wb_by_country` | `Flask/economic_indicators_routes.py:154` |
| POST | `/api/economic/worldbank/fetch` | `fetch_worldbank` | `Flask/economic_indicators_routes.py:130` |
| GET | `/indicators` | `indicators_page` | `Flask/economic_indicators_routes.py:27` |

### `Flask/entity_routes.py`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| POST | `/api/entities/analyze-article/<int:article_id>` | `analyze_article_entities` | `Flask/entity_routes.py:51` |
| GET | `/api/entities/article/<int:article_id>` | `get_article_entities` | `Flask/entity_routes.py:226` |
| POST | `/api/entities/batch-analyze` | `batch_analyze_articles` | `Flask/entity_routes.py:96` |
| GET | `/api/entities/categories` | `get_entity_categories` | `Flask/entity_routes.py:266` |
| POST | `/api/entities/extract` | `extract_entities` | `Flask/entity_routes.py:19` |
| GET | `/api/entities/network` | `get_entity_network` | `Flask/entity_routes.py:184` |
| GET | `/api/entities/search` | `search_entities` | `Flask/entity_routes.py:204` |
| GET | `/api/entities/statistics/<entity_text>` | `get_entity_stats` | `Flask/entity_routes.py:166` |
| GET | `/api/entities/top` | `get_top_entities` | `Flask/entity_routes.py:146` |
| GET | `/templates/geo_map_visualization.html` | `serve_geo_map` | `Flask/entity_routes.py:42` |

### `Flask/export_routes.py`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| POST | `/api/export/backup` | `create_backup` | `Flask/export_routes.py:81` |
| POST | `/api/export/daily` | `export_daily` | `Flask/export_routes.py:35` |
| POST | `/api/export/weekly` | `export_weekly` | `Flask/export_routes.py:58` |

### `Flask/fluxStrategiques`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/` | `dashboard` | `Flask/fluxStrategiques/app_integration.py:818` |
| GET | `/alerts` | `alerts` | `Flask/fluxStrategiques/app_integration.py:828` |
| GET | `/api/akshare/futures` | `api_akshare_futures` | `Flask/fluxStrategiques/app_integration.py:2180` |
| GET | `/api/akshare/futures/<commodity>` | `api_akshare_future_detail` | `Flask/fluxStrategiques/app_integration.py:2191` |
| GET | `/api/akshare/index/<index_code>` | `api_akshare_index` | `Flask/fluxStrategiques/app_integration.py:2074` |
| GET | `/api/akshare/main-indices` | `api_akshare_main_indices` | `Flask/fluxStrategiques/app_integration.py:2128` |
| GET | `/api/akshare/material/<material_code>` | `api_akshare_material` | `Flask/fluxStrategiques/app_integration.py:2139` |
| GET | `/api/akshare/stock/<stock_code>` | `api_akshare_stock` | `Flask/fluxStrategiques/app_integration.py:2096` |
| GET | `/api/akshare/summary` | `api_akshare_summary` | `Flask/fluxStrategiques/app_integration.py:2117` |
| GET | `/api/alerts` | `api_flux_alerts` | `Flask/fluxStrategiques/app_integration.py:2397` |
| POST | `/api/alerts` | `api_publish_alert` | `Flask/fluxStrategiques/app_integration.py:2462` |
| POST | `/api/alerts/<int:alert_id>/acknowledge` | `api_acknowledge_alert` | `Flask/fluxStrategiques/app_integration.py:2492` |
| GET | `/api/alerts/count` | `api_flux_alerts_count` | `Flask/fluxStrategiques/app_integration.py:2424` |
| POST | `/api/alerts/generate` | `api_trigger_alert_generation` | `Flask/fluxStrategiques/app_integration.py:2449` |
| GET | `/api/alerts/status` | `api_flux_alerts_status` | `Flask/fluxStrategiques/app_integration.py:2439` |
| GET | `/api/alpha-vantage/commodity/<commodity_code>` | `api_av_commodity` | `Flask/fluxStrategiques/app_integration.py:1880` |
| GET | `/api/alpha-vantage/etf/<symbol>` | `api_av_etf` | `Flask/fluxStrategiques/app_integration.py:1903` |
| GET | `/api/alpha-vantage/forex/<from_currency>/<to_currency>` | `api_av_forex` | `Flask/fluxStrategiques/app_integration.py:1944` |
| GET | `/api/alpha-vantage/material/<material_code>` | `api_av_material` | `Flask/fluxStrategiques/app_integration.py:1924` |
| GET | `/api/analyze/<material_code>` | `api_analyze_material` | `Flask/fluxStrategiques/app_integration.py:1008` |
| GET | `/api/cache/freshness` | `api_cache_freshness` | `Flask/fluxStrategiques/app_integration.py:1293` |
| GET | `/api/cache/stats` | `api_cache_stats` | `Flask/fluxStrategiques/app_integration.py:1284` |
| GET/POST | `/api/compare` | `api_compare_materials` | `Flask/fluxStrategiques/app_integration.py:1333` |
| GET | `/api/comtrade/<material_code>` | `api_comtrade_data` | `Flask/fluxStrategiques/app_integration.py:2043` |
| GET | `/api/comtrade/test` | `api_comtrade_test` | `Flask/fluxStrategiques/app_integration.py:2054` |
| GET | `/api/dashboard` | `api_dashboard_data` | `Flask/fluxStrategiques/app_integration.py:1060` |
| GET | `/api/dashboard/cached` | `api_dashboard_cached` | `Flask/fluxStrategiques/app_integration.py:1160` |
| GET | `/api/dashboard/tier/<tier>` | `api_dashboard_tier` | `Flask/fluxStrategiques/app_integration.py:1207` |
| GET | `/api/fred/commodities` | `api_fred_commodities` | `Flask/fluxStrategiques/app_integration.py:2015` |
| GET | `/api/fred/group/<group_name>` | `api_fred_group` | `Flask/fluxStrategiques/app_integration.py:1987` |
| GET | `/api/fred/risk` | `api_fred_risk` | `Flask/fluxStrategiques/app_integration.py:2023` |
| GET | `/api/fred/series/<series_id>` | `api_fred_series` | `Flask/fluxStrategiques/app_integration.py:1967` |
| GET | `/api/fred/snapshot` | `api_fred_snapshot` | `Flask/fluxStrategiques/app_integration.py:2007` |
| GET | `/api/fred/trade` | `api_fred_trade` | `Flask/fluxStrategiques/app_integration.py:2031` |
| GET | `/api/gdelt/<material_code>` | `api_gdelt_data` | `Flask/fluxStrategiques/app_integration.py:1580` |
| GET | `/api/gdelt/alerts` | `api_gdelt_alerts_global` | `Flask/fluxStrategiques/app_integration.py:1676` |
| GET | `/api/gdelt/alerts/<material_code>` | `api_gdelt_alerts` | `Flask/fluxStrategiques/app_integration.py:1784` |
| GET | `/api/gdelt/risk/<material_code>` | `api_gdelt_risk` | `Flask/fluxStrategiques/app_integration.py:1640` |
| GET | `/api/health` | `api_health` | `Flask/fluxStrategiques/app_integration.py:852` |
| GET | `/api/indicators/hhi/<material_code>` | `api_hhi` | `Flask/fluxStrategiques/app_integration.py:1430` |
| GET | `/api/indicators/hhi/temporal/<material_code>` | `api_hhi_temporal` | `Flask/fluxStrategiques/app_integration.py:1494` |
| GET | `/api/materials` | `api_materials` | `Flask/fluxStrategiques/app_integration.py:877` |
| GET | `/api/materials/<material_code>` | `api_material_detail` | `Flask/fluxStrategiques/app_integration.py:917` |
| GET | `/api/materials/<material_code>/risk` | `api_material_risk` | `Flask/fluxStrategiques/app_integration.py:939` |
| GET | `/api/metrics` | `api_metrics` | `Flask/fluxStrategiques/app_integration.py:862` |
| GET | `/api/metrics/json` | `api_metrics_json` | `Flask/fluxStrategiques/app_integration.py:871` |
| GET | `/api/monitoring/errors` | `api_monitoring_errors` | `Flask/fluxStrategiques/app_integration.py:1322` |
| GET | `/api/monitoring/metrics` | `api_monitoring_metrics` | `Flask/fluxStrategiques/app_integration.py:1302` |
| GET | `/api/narrative-boosts` | `api_narrative_boosts` | `Flask/fluxStrategiques/app_integration.py:1618` |
| GET | `/api/rare-earths/critical` | `api_critical_rare_earths` | `Flask/fluxStrategiques/app_integration.py:1514` |
| GET | `/api/semiconductors/export-restricted` | `api_restricted_semiconductors` | `Flask/fluxStrategiques/app_integration.py:1535` |
| GET | `/api/semiconductors/taiwan-risk` | `api_taiwan_risk` | `Flask/fluxStrategiques/app_integration.py:1553` |
| GET | `/api/stress-index` | `api_stress_index` | `Flask/fluxStrategiques/app_integration.py:1477` |
| GET | `/api/supply-risk/dashboard` | `api_supply_risk_dashboard` | `Flask/fluxStrategiques/app_integration.py:2324` |
| GET | `/api/supply-risk/metal/<metal_id>` | `api_supply_risk_metal` | `Flask/fluxStrategiques/app_integration.py:2352` |
| GET | `/api/yfinance/all-indices` | `api_yfinance_all_indices` | `Flask/fluxStrategiques/app_integration.py:2273` |
| GET | `/api/yfinance/all-materials` | `api_yfinance_all_materials` | `Flask/fluxStrategiques/app_integration.py:2281` |
| GET | `/api/yfinance/commodity/<symbol>` | `api_yfinance_commodity` | `Flask/fluxStrategiques/app_integration.py:2235` |
| GET | `/api/yfinance/historical/<symbol>` | `api_yfinance_historical` | `Flask/fluxStrategiques/app_integration.py:2289` |
| GET | `/api/yfinance/index/<symbol>` | `api_yfinance_index` | `Flask/fluxStrategiques/app_integration.py:2216` |
| GET | `/api/yfinance/stock/<symbol>` | `api_yfinance_stock` | `Flask/fluxStrategiques/app_integration.py:2254` |
| GET | `/compare` | `comparison` | `Flask/fluxStrategiques/app_integration.py:833` |
| GET | `/comparison` | `comparison` | `Flask/fluxStrategiques/app_integration.py:834` |
| GET | `/dashboard` | `get_dashboard` | `Flask/fluxStrategiques/api_monitoring_routes.py:11` |
| GET | `/health` | `get_all_health` | `Flask/fluxStrategiques/api_monitoring_routes.py:33` |
| GET | `/health/<api_name>` | `get_api_health` | `Flask/fluxStrategiques/api_monitoring_routes.py:22` |
| GET | `/map` | `map_view` | `Flask/fluxStrategiques/app_integration.py:839` |
| GET | `/material` | `material_detail` | `Flask/fluxStrategiques/app_integration.py:822` |
| GET | `/material/<material_code>` | `material_detail` | `Flask/fluxStrategiques/app_integration.py:823` |
| GET | `/metrics` | `prometheus_metrics` | `Flask/fluxStrategiques/app_integration.py:1311` |
| POST | `/reset` | `reset_stats` | `Flask/fluxStrategiques/api_monitoring_routes.py:44` |
| GET | `/supply-risk` | `supply_risk_dashboard_page` | `Flask/fluxStrategiques/app_integration.py:844` |

### `Flask/fluxStrategiques/optimized`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/` | `dashboard` | `Flask/fluxStrategiques/optimized/monitoring/dashboard.py:41` |
| GET | `/` | `redirect_to_monitoring` | `Flask/fluxStrategiques/optimized/monitoring/dashboard.py:755` |
| GET | `/api/cache/stats` | `api_cache_stats` | `Flask/fluxStrategiques/optimized/monitoring/dashboard.py:133` |
| GET | `/api/errors` | `api_errors` | `Flask/fluxStrategiques/optimized/monitoring/dashboard.py:75` |
| GET | `/api/health` | `api_health` | `Flask/fluxStrategiques/optimized/monitoring/dashboard.py:84` |
| GET | `/api/metrics` | `api_metrics` | `Flask/fluxStrategiques/optimized/monitoring/dashboard.py:47` |
| POST | `/api/reset` | `api_reset` | `Flask/fluxStrategiques/optimized/monitoring/dashboard.py:124` |

### `Flask/geocoding_proxy.py`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/nominatim` | `nominatim_proxy_route` | `Flask/geocoding_proxy.py:24` |
| GET | `/reverse` | `reverse_geocoding_route` | `Flask/geocoding_proxy.py:28` |

### `Flask/geopol_data`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/<string:name>` | `get_profile` | `Flask/geopol_data/config_routes.py:61` |
| PUT | `/<string:name>` | `update_profile` | `Flask/geopol_data/config_routes.py:173` |
| DELETE | `/<string:name>` | `delete_profile` | `Flask/geopol_data/config_routes.py:254` |
| GET | `/air-traffic/geojson` | `get_air_traffic_geojson` | `Flask/geopol_data/routes.py:210` |
| GET | `/air-traffic/geojson` | `get_air_traffic_geojson` | `Flask/geopol_data/routes.py:839` |
| POST | `/cache/clear` | `clear_cache` | `Flask/geopol_data/earthquake_routes.py:210` |
| POST | `/cache/clear` | `clear_cache` | `Flask/geopol_data/open_meteo_routes.py:256` |
| POST | `/cache/clear` | `clear_cache` | `Flask/geopol_data/routes.py:819` |
| GET | `/cache/stats` | `get_cache_stats` | `Flask/geopol_data/routes.py:806` |
| GET | `/config` | `get_config` | `Flask/geopol_data/earthquake_routes.py:29` |
| POST | `/config` | `update_config` | `Flask/geopol_data/earthquake_routes.py:46` |
| GET | `/conflicts/geojson` | `get_conflicts_geojson` | `Flask/geopol_data/routes.py:355` |
| GET | `/conflicts/geojson` | `get_conflicts_geojson` | `Flask/geopol_data/routes.py:1041` |
| GET | `/control-panel` | `get_control_panel` | `Flask/geopol_data/open_meteo_routes.py:237` |
| POST | `/countries` | `get_multiple_countries_weather` | `Flask/geopol_data/open_meteo_routes.py:72` |
| GET | `/countries` | `get_multiple_countries` | `Flask/geopol_data/routes.py:133` |
| GET | `/countries` | `get_multiple_countries` | `Flask/geopol_data/routes.py:591` |
| GET | `/country/<country_code>` | `get_country_weather` | `Flask/geopol_data/open_meteo_routes.py:47` |
| GET | `/country/<country_code>` | `get_country_data` | `Flask/geopol_data/routes.py:114` |
| GET | `/country/<country_code>` | `get_country_data` | `Flask/geopol_data/routes.py:565` |
| GET | `/data` | `get_earthquakes_data` | `Flask/geopol_data/earthquake_routes.py:78` |
| POST | `/from-state` | `create_profile_from_state` | `Flask/geopol_data/config_routes.py:296` |
| GET | `/geojson` | `get_earthquakes_geojson` | `Flask/geopol_data/earthquake_routes.py:100` |
| GET | `/geopolitical-entities` | `get_geopolitical_entities` | `Flask/geopol_data/routes.py:376` |
| GET | `/geopolitical-entities` | `get_geopolitical_entities` | `Flask/geopol_data/routes.py:1074` |
| GET | `/health` | `get_health` | `Flask/geopol_data/earthquake_routes.py:16` |
| GET | `/health` | `get_health` | `Flask/geopol_data/open_meteo_routes.py:34` |
| GET | `/health` | `health_check` | `Flask/geopol_data/routes.py:163` |
| GET | `/health` | `health_degraded` | `Flask/geopol_data/routes.py:550` |
| GET | `/health` | `health_check` | `Flask/geopol_data/routes.py:637` |
| GET | `/layer/<layer_id>` | `get_layer_data` | `Flask/geopol_data/open_meteo_routes.py:120` |
| POST | `/layer/<layer_id>/opacity` | `set_layer_opacity` | `Flask/geopol_data/open_meteo_routes.py:202` |
| POST | `/layer/<layer_id>/toggle` | `toggle_layer` | `Flask/geopol_data/open_meteo_routes.py:173` |
| GET | `/layers` | `get_all_layers` | `Flask/geopol_data/open_meteo_routes.py:100` |
| GET | `/map` | `geopol_map_page` | `Flask/geopol_data/routes.py:720` |
| GET | `/maritime-snapshots` | `list_maritime_snapshots` | `Flask/geopol_data/routes.py:252` |
| POST | `/maritime-snapshots` | `create_maritime_snapshot` | `Flask/geopol_data/routes.py:288` |
| GET | `/maritime-snapshots` | `list_maritime_snapshots` | `Flask/geopol_data/routes.py:891` |
| POST | `/maritime-snapshots` | `create_maritime_snapshot` | `Flask/geopol_data/routes.py:942` |
| GET | `/maritime-snapshots/<int:snapshot_id>` | `get_maritime_snapshot` | `Flask/geopol_data/routes.py:269` |
| DELETE | `/maritime-snapshots/<int:snapshot_id>` | `delete_maritime_snapshot` | `Flask/geopol_data/routes.py:320` |
| GET | `/maritime-snapshots/<int:snapshot_id>` | `get_maritime_snapshot` | `Flask/geopol_data/routes.py:914` |
| DELETE | `/maritime-snapshots/<int:snapshot_id>` | `delete_maritime_snapshot` | `Flask/geopol_data/routes.py:991` |
| GET | `/maritime-snapshots/stats` | `get_maritime_snapshots_stats` | `Flask/geopol_data/routes.py:339` |
| GET | `/maritime-snapshots/stats` | `get_maritime_snapshots_stats` | `Flask/geopol_data/routes.py:1019` |
| GET | `/maritime-traffic/geojson` | `get_maritime_traffic_geojson` | `Flask/geopol_data/routes.py:228` |
| GET | `/maritime-traffic/geojson` | `get_maritime_traffic_geojson` | `Flask/geopol_data/routes.py:856` |
| POST | `/opacity` | `set_opacity` | `Flask/geopol_data/earthquake_routes.py:182` |
| GET | `/osome-dashboard` | `osome_dashboard_page` | `Flask/geopol_data/routes.py:774` |
| GET | `/osome-test` | `osome_test_page` | `Flask/geopol_data/routes.py:765` |
| POST | `/preload` | `preload_countries` | `Flask/geopol_data/open_meteo_routes.py:275` |
| GET | `/sdr-receivers` | `get_sdr_receivers` | `Flask/geopol_data/routes.py:174` |
| GET | `/sdr-receivers` | `get_sdr_receivers` | `Flask/geopol_data/routes.py:647` |
| GET | `/statistics` | `get_statistics` | `Flask/geopol_data/earthquake_routes.py:141` |
| GET | `/status` | `get_service_status` | `Flask/geopol_data/routes.py:156` |
| GET | `/status` | `get_service_status` | `Flask/geopol_data/routes.py:624` |
| POST | `/toggle` | `toggle_layer` | `Flask/geopol_data/earthquake_routes.py:160` |
| POST | `/validate` | `validate_profile` | `Flask/geopol_data/config_routes.py:390` |
| GET | `/weather/test` | `test_weather` | `Flask/geopol_data/routes.py:1246` |

### `Flask/governance_routes.py`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/` | `governance_index` | `Flask/governance_routes.py:16` |
| GET | `/api/data` | `governance_data` | `Flask/governance_routes.py:26` |
| GET | `/api/health` | `governance_health` | `Flask/governance_routes.py:49` |
| GET | `/api/status` | `governance_status` | `Flask/governance_routes.py:33` |
| GET | `/api/test` | `governance_test` | `Flask/governance_routes.py:40` |

### `Flask/governance_service.py`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/` | `governance_index` | `Flask/governance_service.py:43` |
| GET | `/api/data` | `governance_data` | `Flask/governance_service.py:51` |
| GET | `/api/test` | `governance_test` | `Flask/governance_service.py:57` |

### `Flask/init`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/static/data/<path:filename>` | `serve_geojson` | `Flask/init/core.py:185` |

### `Flask/init.py`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/` | `home` | `Flask/init.py:23` |
| GET | `/api/collect/demo` | `collect_demo` | `Flask/init.py:114` |
| GET | `/api/countries` | `countries` | `Flask/init.py:84` |
| GET | `/api/country/<country_code>` | `country_data` | `Flask/init.py:95` |
| GET | `/api/stats` | `stats` | `Flask/init.py:73` |
| GET | `/api/test` | `test` | `Flask/init.py:64` |

### `Flask/learning_routes.py`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| POST | `/feedback` | `submit_feedback` | `Flask/learning_routes.py:74` |
| GET | `/feedback/stats` | `get_feedback_stats` | `Flask/learning_routes.py:131` |
| GET | `/model/status` | `get_model_status` | `Flask/learning_routes.py:177` |
| POST | `/test-prediction` | `test_prediction` | `Flask/learning_routes.py:210` |
| POST | `/trigger-learning` | `trigger_learning` | `Flask/learning_routes.py:233` |

### `Flask/modules/academy`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/` | `lobby` | `Flask/modules/academy/routes.py:41` |
| GET | `/<category_id>` | `category` | `Flask/modules/academy/routes.py:47` |
| GET | `/<category_id>/<course_id>` | `course` | `Flask/modules/academy/routes.py:60` |

### `Flask/modules/alerts`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/` | `alerts_dashboard` | `Flask/modules/alerts/routes.py:15` |
| GET | `/` | `archiviste_index` | `Flask/modules/alerts/routes.py:26` |
| GET | `/api/articles` | `get_articles` | `Flask/modules/alerts/routes.py:32` |
| GET | `/api/search` | `search_articles` | `Flask/modules/alerts/routes.py:52` |

### `Flask/modules/api_monitoring`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/dashboard` | `get_dashboard` | `Flask/modules/api_monitoring/routes.py:21` |
| GET | `/health` | `get_all_health` | `Flask/modules/api_monitoring/routes.py:43` |
| GET | `/health/<api_name>` | `get_api_health` | `Flask/modules/api_monitoring/routes.py:32` |
| POST | `/reset` | `reset_stats` | `Flask/modules/api_monitoring/routes.py:54` |
| GET | `/sources` | `get_sources` | `Flask/modules/api_monitoring/routes.py:66` |

### `Flask/modules/articles`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| POST | `/advanced/full-analysis/<int:article_id>` | `full_analysis_single_article` | `Flask/modules/articles/routes_batch.py:542` |
| GET | `/articles` | `get_articles` | `Flask/modules/articles/routes.py:32` |
| POST | `/articles/cache/clear` | `clear_articles_cache` | `Flask/modules/articles/routes.py:343` |
| GET | `/articles/export` | `export_articles` | `Flask/modules/articles/routes.py:234` |
| GET | `/articles/filter` | `filter_articles` | `Flask/modules/articles/routes.py:116` |
| POST | `/batch/analyze-coherent` | `batch_analyze_coherent` | `Flask/modules/articles/routes_batch.py:35` |
| POST | `/batch/analyze-specific` | `batch_analyze_specific_articles` | `Flask/modules/articles/routes_batch.py:101` |
| GET | `/batch/cluster-report` | `get_cluster_report` | `Flask/modules/articles/routes_batch.py:74` |
| GET | `/batch/compare-before-after/<int:article_id>` | `compare_sentiment_changes` | `Flask/modules/articles/routes_batch.py:178` |
| GET | `/batch/statistics` | `get_batch_statistics` | `Flask/modules/articles/routes_batch.py:239` |
| POST | `/bayesian/batch-analyze` | `batch_analyze_bayesian` | `Flask/modules/articles/routes_batch.py:464` |
| POST | `/corroboration/batch-process` | `batch_process_corroboration` | `Flask/modules/articles/routes_batch.py:323` |
| GET | `/corroboration/stats/<int:article_id>` | `get_corroboration_stats` | `Flask/modules/articles/routes_batch.py:402` |

### `Flask/modules/auth`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| DELETE | `/<int:alert_id>` | `delete_alert` | `Flask/modules/auth/alerts_routes.py:72` |
| PATCH | `/<int:alert_id>/toggle` | `toggle_alert` | `Flask/modules/auth/alerts_routes.py:81` |
| DELETE | `/<int:profile_id>` | `delete_profile` | `Flask/modules/auth/map_profiles_routes.py:39` |
| DELETE | `/account` | `delete_account` | `Flask/modules/auth/routes.py:211` |
| GET | `/api/protege` | `ma_route` | `Flask/modules/auth/decorators.py:16` |
| POST | `/confirm-email` | `confirm_email` | `Flask/modules/auth/routes.py:167` |
| POST | `/email` | `change_email` | `Flask/modules/auth/routes.py:240` |
| GET | `/export` | `export_data` | `Flask/modules/auth/routes.py:199` |
| POST | `/forgot-password` | `forgot_password` | `Flask/modules/auth/routes.py:150` |
| POST | `/login` | `login` | `Flask/modules/auth/routes.py:98` |
| POST | `/logout` | `logout` | `Flask/modules/auth/routes.py:131` |
| POST | `/logout-all` | `logout_all` | `Flask/modules/auth/routes.py:250` |
| GET | `/mail-prefs` | `get_mail_prefs` | `Flask/modules/auth/alerts_routes.py:93` |
| PATCH | `/mail-prefs` | `update_mail_prefs` | `Flask/modules/auth/alerts_routes.py:100` |
| GET | `/me` | `me` | `Flask/modules/auth/routes.py:140` |
| POST | `/password` | `change_password` | `Flask/modules/auth/routes.py:178` |
| POST | `/register` | `register` | `Flask/modules/auth/routes.py:73` |
| POST | `/reset-password` | `reset_password` | `Flask/modules/auth/routes.py:161` |
| GET | `/types` | `list_types` | `Flask/modules/auth/alerts_routes.py:43` |
| POST | `/verify/resend` | `resend_verification` | `Flask/modules/auth/routes.py:230` |

### `Flask/modules/cartographie`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/` | `cartographie_page` | `Flask/modules/cartographie/routes.py:27` |
| GET | `/api/coordinates` | `api_coordinates` | `Flask/modules/cartographie/routes.py:188` |
| GET | `/api/health` | `api_health` | `Flask/modules/cartographie/routes.py:73` |
| GET | `/api/layers` | `api_layers` | `Flask/modules/cartographie/routes.py:134` |
| GET | `/api/patterns-enriched` | `api_patterns_enriched` | `Flask/modules/cartographie/routes.py:78` |
| GET | `/health` | `cartographie_health` | `Flask/modules/cartographie/routes.py:37` |

### `Flask/modules/core`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/<string:name>` | `get_profile` | `Flask/modules/core/config_routes.py:66` |
| PUT | `/<string:name>` | `update_profile` | `Flask/modules/core/config_routes.py:179` |
| DELETE | `/<string:name>` | `delete_profile` | `Flask/modules/core/config_routes.py:261` |
| GET | `/accuracy` | `get_accuracy` | `Flask/modules/core/omega_routes.py:737` |
| GET | `/api/system-stats` | `system_stats` | `Flask/modules/core/routes.py:117` |
| GET | `/core/health` | `health_check` | `Flask/modules/core/routes.py:81` |
| GET | `/current` | `get_current` | `Flask/modules/core/delta_routes.py:41` |
| GET | `/current` | `get_current` | `Flask/modules/core/omega_routes.py:257` |
| GET | `/debug/static` | `debug_static_files` | `Flask/modules/core/routes.py:40` |
| GET | `/digest` | `get_digest` | `Flask/modules/core/omega_routes.py:366` |
| GET | `/ds-agent-brief` | `get_ds_agent_brief` | `Flask/modules/core/omega_routes.py:618` |
| POST | `/ds-agent-report` | `receive_ds_agent_report` | `Flask/modules/core/omega_routes.py:572` |
| GET | `/ds-agent-reports` | `get_ds_agent_reports` | `Flask/modules/core/omega_routes.py:646` |
| POST | `/from-state` | `create_profile_from_state` | `Flask/modules/core/config_routes.py:304` |
| GET | `/history` | `get_history` | `Flask/modules/core/delta_routes.py:55` |
| GET | `/history` | `get_history` | `Flask/modules/core/omega_routes.py:271` |
| GET | `/learning-metrics` | `get_learning_metrics` | `Flask/modules/core/omega_routes.py:465` |
| GET | `/learning-stats` | `get_learning_stats` | `Flask/modules/core/omega_routes.py:523` |
| GET | `/metrics` | `get_metrics_def` | `Flask/modules/core/delta_routes.py:66` |
| GET | `/metrics` | `get_metrics_def` | `Flask/modules/core/omega_routes.py:282` |
| GET | `/network` | `get_network` | `Flask/modules/core/omega_routes.py:661` |
| GET | `/resonance` | `get_resonance` | `Flask/modules/core/omega_routes.py:716` |
| GET | `/situation` | `get_situation` | `Flask/modules/core/omega_routes.py:142` |
| GET | `/stats` | `get_stats` | `Flask/modules/core/delta_routes.py:76` |
| GET | `/stats` | `get_stats` | `Flask/modules/core/omega_routes.py:298` |
| GET | `/stream` | `dashboard_stream` | `Flask/modules/core/delta_routes.py:113` |
| GET | `/stream` | `omega_stream` | `Flask/modules/core/omega_routes.py:562` |
| POST | `/sweep` | `trigger_sweep` | `Flask/modules/core/delta_routes.py:86` |
| POST | `/sweep` | `trigger_sweep` | `Flask/modules/core/omega_routes.py:349` |
| POST | `/thresholds` | `update_thresholds` | `Flask/modules/core/delta_routes.py:102` |
| GET | `/thresholds` | `get_thresholds` | `Flask/modules/core/omega_routes.py:391` |
| POST | `/thresholds` | `update_thresholds` | `Flask/modules/core/omega_routes.py:423` |
| GET | `/timeseries` | `get_timeseries` | `Flask/modules/core/omega_routes.py:308` |
| POST | `/validate` | `validate_profile` | `Flask/modules/core/config_routes.py:399` |

### `Flask/modules/demographic`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/` | `demographic_fallback` | `Flask/modules/demographic/__init__.py:58` |
| GET | `/` | `demographic_dashboard` | `Flask/modules/demographic/routes.py:36` |
| GET | `/api/category/<category>` | `get_category_data` | `Flask/modules/demographic/routes.py:550` |
| POST | `/api/collect` | `collect_data` | `Flask/modules/demographic/routes.py:169` |
| GET | `/api/collect/bootstrap` | `collect_bootstrap` | `Flask/modules/demographic/routes.py:536` |
| GET | `/api/collect/demo` | `collect_quick` | `Flask/modules/demographic/routes.py:299` |
| GET | `/api/collect/ecb/<flow_ref>` | `collect_ecb` | `Flask/modules/demographic/routes.py:271` |
| GET | `/api/collect/eurostat/<dataset>` | `collect_eurostat` | `Flask/modules/demographic/routes.py:218` |
| GET | `/api/collect/quick` | `collect_quick` | `Flask/modules/demographic/routes.py:307` |
| GET | `/api/collect/strategic` | `collect_strategic` | `Flask/modules/demographic/routes.py:525` |
| GET | `/api/collect/worldbank/<indicator>` | `collect_worldbank` | `Flask/modules/demographic/routes.py:243` |
| GET | `/api/countries` | `get_countries` | `Flask/modules/demographic/routes.py:129` |
| GET | `/api/country/<country_code>` | `get_country_data` | `Flask/modules/demographic/routes.py:322` |
| GET | `/api/debug` | `debug_info` | `Flask/modules/demographic/routes.py:85` |
| GET | `/api/global-indicators` | `get_global_indicators` | `Flask/modules/demographic/routes.py:593` |
| GET | `/api/indicator/<indicator_id>/comparison` | `get_indicator_comparison` | `Flask/modules/demographic/routes.py:352` |
| GET | `/api/indicators` | `get_indicators` | `Flask/modules/demographic/routes.py:149` |
| GET | `/api/rankings/<indicator_id>` | `get_rankings` | `Flask/modules/demographic/routes.py:502` |
| GET | `/api/sample-data` | `test_connectors` | `Flask/modules/demographic/routes.py:386` |
| GET | `/api/stats` | `get_stats` | `Flask/modules/demographic/routes.py:96` |
| GET | `/api/test` | `demographic_fallback_test` | `Flask/modules/demographic/__init__.py:66` |
| GET | `/api/test` | `api_test` | `Flask/modules/demographic/routes.py:75` |
| GET | `/api/test-connectors` | `test_connectors` | `Flask/modules/demographic/routes.py:394` |
| GET | `/api/world-map/<indicator_id>` | `get_world_map` | `Flask/modules/demographic/routes.py:478` |

### `Flask/modules/diagnostics`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/api-monitor` | `api_monitor_status` | `Flask/modules/diagnostics/routes.py:189` |
| GET | `/data-sources` | `get_data_sources` | `Flask/modules/diagnostics/routes.py:560` |
| GET | `/debug/routes` | `debug_routes` | `Flask/modules/diagnostics/routes.py:604` |
| GET | `/geo-health` | `geo_health_status` | `Flask/modules/diagnostics/routes.py:317` |
| GET | `/health` | `global_health` | `Flask/modules/diagnostics/routes.py:55` |
| GET | `/health` | `health` | `Flask/modules/diagnostics/routes.py:497` |
| GET | `/modules` | `modules_status` | `Flask/modules/diagnostics/routes.py:152` |
| GET | `/satellite-health` | `satellite_health_status` | `Flask/modules/diagnostics/routes.py:285` |
| GET | `/sdr-health` | `sdr_health_status` | `Flask/modules/diagnostics/routes.py:243` |
| POST | `/shutdown` | `shutdown` | `Flask/modules/diagnostics/system.py:185` |
| GET | `/stats` | `system_stats` | `Flask/modules/diagnostics/system.py:240` |
| GET | `/summary` | `diagnostics_summary` | `Flask/modules/diagnostics/routes.py:417` |
| GET | `/system-stats` | `system_stats` | `Flask/modules/diagnostics/routes.py:350` |
| GET | `/test-auth` | `test_auth` | `Flask/modules/diagnostics/system.py:308` |

### `Flask/modules/economic`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/` | `dashboard` | `Flask/modules/economic/routes.py:14` |
| GET | `/` | `get_all_commodities` | `Flask/modules/economic/routes_commodities.py:14` |
| GET | `/` | `get_list` | `Flask/modules/economic/routes_crypto.py:148` |
| GET | `/` | `flux_status` | `Flask/modules/economic/routes_flux.py:46` |
| GET | `/` | `get_watchlist` | `Flask/modules/economic/routes_watchlist.py:15` |
| POST | `/` | `add_to_watchlist` | `Flask/modules/economic/routes_watchlist.py:46` |
| GET | `/<int:alert_id>` | `get_alert` | `Flask/modules/economic/routes_alerts.py:135` |
| PUT | `/<int:alert_id>` | `update_alert` | `Flask/modules/economic/routes_alerts.py:174` |
| DELETE | `/<int:alert_id>` | `delete_alert` | `Flask/modules/economic/routes_alerts.py:208` |
| POST | `/<int:alert_id>/toggle` | `toggle_alert` | `Flask/modules/economic/routes_alerts.py:223` |
| DELETE | `/<int:item_id>` | `remove_from_watchlist` | `Flask/modules/economic/routes_watchlist.py:83` |
| POST | `/<measure_id>/decision` | `decision` | `Flask/modules/economic/routes_eu_measures.py:43` |
| POST | `/add` | `add_to_watchlist_named` | `Flask/modules/economic/routes_watchlist.py:156` |
| GET | `/agricultural` | `get_agricultural_commodities` | `Flask/modules/economic/routes_commodities.py:80` |
| GET | `/alerts` | `alerts` | `Flask/modules/economic/routes.py:84` |
| GET | `/alerts` | `get_trade_alerts` | `Flask/modules/economic/routes_trade.py:100` |
| GET | `/alerts/by-country/<country_code>` | `get_country_trade_alerts` | `Flask/modules/economic/routes_trade.py:241` |
| GET | `/alerts/history` | `get_trade_alerts_history` | `Flask/modules/economic/routes_trade.py:194` |
| GET | `/alerts/stats` | `get_trade_alerts_stats` | `Flask/modules/economic/routes_trade.py:290` |
| GET | `/all` | `get_all_france_indicators` | `Flask/modules/economic/routes_france.py:127` |
| GET | `/all` | `get_all_indicators` | `Flask/modules/economic/routes_international.py:177` |
| GET | `/all-countries` | `get_all_countries_trade` | `Flask/modules/economic/routes_trade.py:81` |
| GET | `/all-with-asia` | `get_all_indices_with_asia` | `Flask/modules/economic/routes_markets.py:169` |
| GET | `/asian` | `get_asian_indices` | `Flask/modules/economic/routes_markets.py:129` |
| GET | `/available` | `get_available` | `Flask/modules/economic/routes_crypto.py:190` |
| GET | `/available` | `get_available_indices` | `Flask/modules/economic/routes_markets.py:341` |
| GET | `/available` | `get_available_for_watchlist` | `Flask/modules/economic/routes_watchlist.py:267` |
| GET | `/available-countries` | `get_available_countries` | `Flask/modules/economic/routes_trade.py:147` |
| GET | `/available-indicators` | `get_available_indicators` | `Flask/modules/economic/routes_france.py:36` |
| GET | `/available-indicators` | `get_available_indicators` | `Flask/modules/economic/routes_international.py:25` |
| GET | `/available-products` | `get_available_products` | `Flask/modules/economic/routes_trade.py:166` |
| GET | `/bis/credit-gap` | `bis_credit_gap` | `Flask/modules/economic/routes_macro.py:78` |
| GET | `/bis/credit-total` | `bis_credit_total` | `Flask/modules/economic/routes_macro.py:90` |
| GET | `/bis/property-prices` | `bis_property_prices` | `Flask/modules/economic/routes_macro.py:86` |
| GET | `/bis/reer` | `bis_reer` | `Flask/modules/economic/routes_macro.py:82` |
| GET | `/bonds/signals` | `bond_signals` | `Flask/modules/economic/routes_macro.py:95` |
| GET | `/bonds/sovereign` | `sovereign_bonds` | `Flask/modules/economic/routes_macro.py:99` |
| GET | `/brics` | `get_brics` | `Flask/modules/economic/routes_indicators.py:173` |
| GET | `/cac40/historical` | `get_cac40_historical` | `Flask/modules/economic/routes_france.py:102` |
| GET | `/cache` | `cache_monitor` | `Flask/modules/economic/routes.py:105` |
| GET | `/categories` | `get_categories` | `Flask/modules/economic/routes_international.py:42` |
| GET | `/category/<category_name>` | `get_indicators_by_category` | `Flask/modules/economic/routes_international.py:55` |
| GET | `/chart/<crypto_id>` | `get_chart` | `Flask/modules/economic/routes_crypto.py:117` |
| GET | `/china` | `get_china_market` | `Flask/modules/economic/routes_markets.py:150` |
| GET | `/classify` | `classify_preview` | `Flask/modules/economic/routes_tickers.py:256` |
| POST | `/cleanup` | `cleanup_old_cache` | `Flask/modules/economic/routes_cache.py:110` |
| POST | `/clear-cache` | `clear_france_cache` | `Flask/modules/economic/routes_france.py:146` |
| POST | `/clear-cache` | `clear_international_cache` | `Flask/modules/economic/routes_international.py:198` |
| GET | `/cmc/global` | `cmc_global_metrics` | `Flask/modules/economic/routes_crypto.py:202` |
| GET | `/cmc/quotes` | `cmc_quotes` | `Flask/modules/economic/routes_crypto.py:233` |
| GET | `/cmc/sentiment` | `cmc_sentiment` | `Flask/modules/economic/routes_crypto.py:250` |
| GET | `/cmc/top` | `cmc_top_listings` | `Flask/modules/economic/routes_crypto.py:217` |
| GET | `/commodities` | `commodities` | `Flask/modules/economic/routes.py:54` |
| GET | `/commodities` | `get_commodities` | `Flask/modules/economic/routes_indicators.py:86` |
| GET | `/compare` | `compare_countries` | `Flask/modules/economic/routes_eurostat.py:72` |
| GET | `/composite-pulse` | `composite_pulse` | `Flask/modules/economic/routes_macro.py:164` |
| GET | `/config` | `get_stock_config` | `Flask/modules/economic/routes_stocks.py:32` |
| GET | `/country/<code>` | `country_detail` | `Flask/modules/economic/routes.py:134` |
| GET | `/country/<code>/summary` | `country_summary` | `Flask/modules/economic/routes_macro.py:192` |
| GET | `/country/<country_code>` | `get_country_trade_balance` | `Flask/modules/economic/routes_trade.py:15` |
| GET | `/country/<iso>` | `energy_country` | `Flask/modules/economic/routes_energy.py:37` |
| GET | `/crypto` | `crypto` | `Flask/modules/economic/routes.py:64` |
| GET | `/currencies` | `get_currencies` | `Flask/modules/economic/routes_indicators.py:106` |
| GET | `/current` | `get_current_stock_data` | `Flask/modules/economic/routes_stocks.py:82` |
| GET | `/dashboard` | `eu_dashboard` | `Flask/modules/economic/routes_eurostat.py:29` |
| GET | `/dashboard` | `get_economic_dashboard` | `Flask/modules/economic/routes_indicators.py:239` |
| GET | `/dashboard` | `get_market_dashboard` | `Flask/modules/economic/routes_markets.py:214` |
| GET | `/dashboard-summary` | `get_dashboard_summary` | `Flask/modules/economic/routes_international.py:137` |
| GET | `/energy` | `get_energy_commodities` | `Flask/modules/economic/routes_commodities.py:60` |
| GET | `/esi` | `esi_scores` | `Flask/modules/economic/routes_energy.py:97` |
| GET | `/esi/history` | `esi_history` | `Flask/modules/economic/routes_energy.py:108` |
| GET | `/eurostat/balance` | `eurostat_energy_balance` | `Flask/modules/economic/routes_energy.py:222` |
| GET | `/eurostat/mix` | `eurostat_eu_mix` | `Flask/modules/economic/routes_energy.py:238` |
| GET | `/exposure-coverage` | `exposure_coverage_route` | `Flask/modules/economic/routes_tickers.py:240` |
| GET | `/fear-greed` | `get_fear_greed` | `Flask/modules/economic/routes_international.py:255` |
| POST | `/financial/fetch` | `fetch_financial` | `Flask/modules/economic/routes_indicators.py:20` |
| GET | `/financial/latest` | `get_latest_financial` | `Flask/modules/economic/routes_indicators.py:44` |
| GET | `/fixed-indicators` | `get_fixed_indicators` | `Flask/modules/economic/routes_portfolio.py:32` |
| GET | `/flows` | `get_trade_flows` | `Flask/modules/economic/routes_trade.py:34` |
| GET | `/france` | `france` | `Flask/modules/economic/routes.py:24` |
| GET | `/fred/bankrate` | `fred_bankrate` | `Flask/modules/economic/routes_macro.py:52` |
| GET | `/fred/breakeven` | `fred_breakeven` | `Flask/modules/economic/routes_macro.py:147` |
| GET | `/fred/fed-policy` | `fred_fed_policy` | `Flask/modules/economic/routes_macro.py:151` |
| GET | `/fred/labor-debt` | `fred_labor_debt` | `Flask/modules/economic/routes_macro.py:56` |
| GET | `/fred/real-rates` | `fred_real_rates` | `Flask/modules/economic/routes_macro.py:143` |
| GET | `/fred/trade` | `fred_trade` | `Flask/modules/economic/routes_macro.py:259` |
| GET | `/fred/treasury-curve` | `fred_treasury_curve` | `Flask/modules/economic/routes_macro.py:60` |
| GET | `/futures` | `get_chinese_futures` | `Flask/modules/economic/routes_commodities.py:207` |
| GET | `/futures/<commodity>` | `get_chinese_future` | `Flask/modules/economic/routes_commodities.py:230` |
| GET | `/futures/categories` | `get_futures_categories` | `Flask/modules/economic/routes_commodities.py:247` |
| GET | `/health` | `cache_health` | `Flask/modules/economic/routes_cache.py:37` |
| GET | `/health` | `health` | `Flask/modules/economic/routes_eurostat.py:99` |
| GET | `/health` | `get_connector_health` | `Flask/modules/economic/routes_markets.py:198` |
| GET | `/health` | `health_check` | `Flask/modules/economic/routes_portfolio.py:358` |
| GET | `/historical` | `get_historical_data` | `Flask/modules/economic/routes_watchlist.py:212` |
| GET | `/historical/<country_code>` | `get_historical_trade_data` | `Flask/modules/economic/routes_trade.py:128` |
| GET | `/historical/<crypto_id>` | `get_historical` | `Flask/modules/economic/routes_crypto.py:163` |
| GET | `/historical/<indicator_id>` | `get_historical_data` | `Flask/modules/economic/routes_international.py:152` |
| GET | `/history` | `oil_refining_history` | `Flask/modules/economic/routes_refining.py:31` |
| GET | `/history/<path:symbol>` | `market_history` | `Flask/modules/economic/routes_markets.py:607` |
| GET | `/history/<symbol>` | `get_commodity_history` | `Flask/modules/economic/routes_commodities.py:121` |
| GET | `/history/<ticker>` | `price_history` | `Flask/modules/economic/routes_macro.py:156` |
| GET | `/imf/weo` | `imf_weo` | `Flask/modules/economic/routes_macro.py:65` |
| GET | `/indicator/<indicator_id>` | `get_indicator` | `Flask/modules/economic/routes_eurostat.py:58` |
| GET | `/indicator/<indicator_id>` | `get_indicator_by_id` | `Flask/modules/economic/routes_france.py:84` |
| GET | `/indicator/<indicator_id>` | `get_indicator_by_id` | `Flask/modules/economic/routes_international.py:84` |
| GET | `/indicators` | `list_indicators` | `Flask/modules/economic/routes_alerts.py:81` |
| GET | `/indicators/france` | `get_france_indicators` | `Flask/modules/economic/routes_indicators.py:262` |
| GET | `/indices` | `get_major_indices` | `Flask/modules/economic/routes_indicators.py:65` |
| GET | `/indices` | `get_all_indices` | `Flask/modules/economic/routes_markets.py:58` |
| GET | `/indices/<region>` | `get_indices_by_region` | `Flask/modules/economic/routes_markets.py:89` |
| GET | `/international` | `international` | `Flask/modules/economic/routes.py:34` |
| DELETE | `/invalidate` | `invalidate_cache_key` | `Flask/modules/economic/routes_cache.py:48` |
| DELETE | `/invalidate/pattern` | `invalidate_cache_pattern` | `Flask/modules/economic/routes_cache.py:69` |
| DELETE | `/invalidate/source/<source>` | `invalidate_cache_source` | `Flask/modules/economic/routes_cache.py:86` |
| DELETE | `/invalidate/type/<data_type>` | `invalidate_cache_type` | `Flask/modules/economic/routes_cache.py:98` |
| GET | `/market-fear-greed` | `market_fear_greed` | `Flask/modules/economic/routes_macro.py:187` |
| GET | `/market-overview` | `get_market_overview` | `Flask/modules/economic/routes_crypto.py:89` |
| GET | `/markets` | `markets` | `Flask/modules/economic/routes.py:44` |
| GET | `/markets/chart/<path:symbol>` | `market_chart` | `Flask/modules/economic/routes.py:171` |
| GET | `/metrics` | `get_cache_metrics` | `Flask/modules/economic/routes_cache.py:15` |
| GET | `/mix/<iso>` | `energy_mix` | `Flask/modules/economic/routes_energy.py:68` |
| GET | `/movers` | `market_movers` | `Flask/modules/economic/routes_macro.py:47` |
| GET | `/my` | `get_my_watchlist` | `Flask/modules/economic/routes_watchlist.py:136` |
| GET | `/odre/biomethane` | `odre_biomethane` | `Flask/modules/economic/routes_energy.py:349` |
| GET | `/odre/carbon` | `odre_carbon` | `Flask/modules/economic/routes_energy.py:208` |
| GET | `/odre/gas-storage` | `odre_gas_storage` | `Flask/modules/economic/routes_energy.py:319` |
| GET | `/odre/latest` | `odre_latest` | `Flask/modules/economic/routes_energy.py:187` |
| GET | `/odre/mix` | `odre_mix` | `Flask/modules/economic/routes_energy.py:198` |
| GET | `/odre/regional` | `odre_regional` | `Flask/modules/economic/routes_energy.py:334` |
| PUT | `/order` | `update_watchlist_order` | `Flask/modules/economic/routes_watchlist.py:99` |
| GET | `/overview` | `energy_overview` | `Flask/modules/economic/routes_energy.py:22` |
| GET | `/overview` | `oil_refining_overview` | `Flask/modules/economic/routes_refining.py:21` |
| GET | `/portfolios/sectors` | `get_sectors` | `Flask/modules/economic/routes_portfolio.py:89` |
| POST | `/portfolios/sectors` | `create_sector` | `Flask/modules/economic/routes_portfolio.py:129` |
| PUT | `/portfolios/sectors/<int:sector_id>` | `update_sector` | `Flask/modules/economic/routes_portfolio.py:191` |
| DELETE | `/portfolios/sectors/<int:sector_id>` | `delete_sector` | `Flask/modules/economic/routes_portfolio.py:234` |
| GET | `/precious-metals` | `get_precious_metals` | `Flask/modules/economic/routes_commodities.py:40` |
| GET | `/price/<ticker>` | `ticker_price` | `Flask/modules/economic/routes_tickers.py:212` |
| GET | `/prices` | `get_prices` | `Flask/modules/economic/routes_crypto.py:43` |
| GET | `/product/<product_category>` | `get_product_trade` | `Flask/modules/economic/routes_trade.py:58` |
| GET | `/profile/<ticker>` | `ticker_profile` | `Flask/modules/economic/routes_tickers.py:333` |
| GET | `/quant` | `quant_lab` | `Flask/modules/economic/routes.py:152` |
| GET | `/quant/bed/history` | `bed_history` | `Flask/modules/economic/routes_macro.py:622` |
| GET | `/quant/bed/overview` | `bed_overview` | `Flask/modules/economic/routes_macro.py:618` |
| GET | `/quant/breadth/history` | `breadth_history` | `Flask/modules/economic/routes_macro.py:634` |
| GET | `/quant/breadth/overview` | `breadth_overview` | `Flask/modules/economic/routes_macro.py:630` |
| GET | `/quant/carry-trade/history` | `carry_trade_history` | `Flask/modules/economic/routes_macro.py:352` |
| GET | `/quant/carry-trade/overview` | `carry_trade_overview` | `Flask/modules/economic/routes_macro.py:348` |
| GET | `/quant/cascade/history` | `cascade_index_history` | `Flask/modules/economic/routes_macro.py:364` |
| GET | `/quant/cascade/overview` | `cascade_index_overview` | `Flask/modules/economic/routes_macro.py:360` |
| GET | `/quant/concentration/history` | `concentration_history` | `Flask/modules/economic/routes_macro.py:658` |
| GET | `/quant/concentration/overview` | `concentration_overview` | `Flask/modules/economic/routes_macro.py:654` |
| GET | `/quant/correlations/history` | `correlations_history` | `Flask/modules/economic/routes_macro.py:376` |
| GET | `/quant/correlations/overview` | `correlations_overview` | `Flask/modules/economic/routes_macro.py:372` |
| GET | `/quant/energy/eurostat-overview` | `quant_eurostat_overview` | `Flask/modules/economic/routes_energy.py:248` |
| GET | `/quant/energy/history` | `quant_energy_history` | `Flask/modules/economic/routes_energy.py:175` |
| GET | `/quant/energy/odre-france` | `quant_odre_france` | `Flask/modules/economic/routes_energy.py:364` |
| GET | `/quant/energy/odre-overview` | `quant_odre_overview` | `Flask/modules/economic/routes_energy.py:288` |
| GET | `/quant/energy/overview` | `quant_energy_overview` | `Flask/modules/economic/routes_energy.py:122` |
| GET | `/quant/game-theory` | `game_theory_overview` | `Flask/modules/economic/routes_macro.py:677` |
| GET | `/quant/game-theory/alliances` | `game_theory_alliances` | `Flask/modules/economic/routes_macro.py:783` |
| GET | `/quant/game-theory/conditionals` | `game_theory_conditionals` | `Flask/modules/economic/routes_macro.py:840` |
| POST | `/quant/game-theory/conditionals` | `game_theory_conditionals_create` | `Flask/modules/economic/routes_macro.py:853` |
| PUT | `/quant/game-theory/conditionals/<rule_id>` | `game_theory_conditionals_update` | `Flask/modules/economic/routes_macro.py:882` |
| DELETE | `/quant/game-theory/conditionals/<rule_id>` | `game_theory_conditionals_delete` | `Flask/modules/economic/routes_macro.py:903` |
| GET | `/quant/game-theory/conflicts` | `game_theory_conflicts` | `Flask/modules/economic/routes_macro.py:773` |
| GET | `/quant/game-theory/coupling` | `game_theory_coupling` | `Flask/modules/economic/routes_macro.py:816` |
| GET | `/quant/game-theory/custom-scenarios` | `game_theory_custom_scenarios_list` | `Flask/modules/economic/routes_macro.py:917` |
| POST | `/quant/game-theory/custom-scenarios` | `game_theory_custom_scenarios_create` | `Flask/modules/economic/routes_macro.py:927` |
| DELETE | `/quant/game-theory/custom-scenarios/<scenario_id>` | `game_theory_custom_scenarios_delete` | `Flask/modules/economic/routes_macro.py:946` |
| GET | `/quant/game-theory/export` | `game_theory_export` | `Flask/modules/economic/routes_macro.py:749` |
| POST | `/quant/game-theory/sandbox` | `game_theory_sandbox` | `Flask/modules/economic/routes_macro.py:730` |
| GET | `/quant/game-theory/sandbox/presets` | `game_theory_sandbox_presets` | `Flask/modules/economic/routes_macro.py:724` |
| GET | `/quant/game-theory/scenarios` | `game_theory_scenarios` | `Flask/modules/economic/routes_macro.py:701` |
| GET | `/quant/icr/comparison` | `icr_comparison` | `Flask/modules/economic/routes_macro.py:525` |
| GET | `/quant/icr/countries` | `icr_countries` | `Flask/modules/economic/routes_macro.py:509` |
| GET | `/quant/icr/effort` | `icr_effort` | `Flask/modules/economic/routes_macro.py:591` |
| GET | `/quant/icr/history` | `icr_history` | `Flask/modules/economic/routes_macro.py:501` |
| GET | `/quant/icr/overview` | `icr_overview` | `Flask/modules/economic/routes_macro.py:496` |
| GET | `/quant/icr/profiles` | `icr_profiles` | `Flask/modules/economic/routes_macro.py:555` |
| GET | `/quant/logistics/history` | `logistics_stress_history` | `Flask/modules/economic/routes_macro.py:400` |
| GET | `/quant/logistics/inertia` | `logistics_inertia` | `Flask/modules/economic/routes_macro.py:414` |
| GET | `/quant/logistics/overview` | `logistics_stress_overview` | `Flask/modules/economic/routes_macro.py:396` |
| GET | `/quant/logistics/rss` | `logistics_rss_signals` | `Flask/modules/economic/routes_macro.py:421` |
| GET | `/quant/logistics/transit` | `logistics_transit_volumes` | `Flask/modules/economic/routes_macro.py:407` |
| GET | `/quant/ports/<code>` | `port_occupancy_detail` | `Flask/modules/economic/routes_macro.py:488` |
| GET | `/quant/ports/<code>/preview` | `port_bbox_preview` | `Flask/modules/economic/routes_macro.py:471` |
| GET | `/quant/ports/history` | `port_occupancy_history` | `Flask/modules/economic/routes_macro.py:437` |
| GET | `/quant/ports/overview` | `port_occupancy_overview` | `Flask/modules/economic/routes_macro.py:430` |
| GET | `/quant/ports/preview` | `port_bbox_preview_sheet` | `Flask/modules/economic/routes_macro.py:444` |
| GET | `/quant/refuge-flow/history` | `refuge_flow_history` | `Flask/modules/economic/routes_macro.py:646` |
| GET | `/quant/refuge-flow/overview` | `refuge_flow_overview` | `Flask/modules/economic/routes_macro.py:642` |
| GET | `/quant/regime/history` | `market_regime_history` | `Flask/modules/economic/routes_macro.py:388` |
| GET | `/quant/regime/overview` | `market_regime_overview` | `Flask/modules/economic/routes_macro.py:384` |
| GET | `/quote/<path:symbol>` | `get_ticker_quote` | `Flask/modules/economic/routes_markets.py:541` |
| GET | `/quote/<symbol>` | `get_quote` | `Flask/modules/economic/routes_portfolio.py:262` |
| GET | `/quotes` | `get_quotes_batch` | `Flask/modules/economic/routes_markets.py:590` |
| POST | `/quotes/multiple` | `get_multiple_quotes` | `Flask/modules/economic/routes_portfolio.py:293` |
| POST | `/reclassify` | `reclassify_ticker` | `Flask/modules/economic/routes_tickers.py:283` |
| GET | `/refineries` | `oil_refineries` | `Flask/modules/economic/routes_refining.py:40` |
| GET | `/refineries/events` | `oil_refinery_events` | `Flask/modules/economic/routes_refining.py:64` |
| GET | `/refineries/geojson` | `oil_refineries_geojson` | `Flask/modules/economic/routes_refining.py:56` |
| POST | `/refresh-all` | `refresh_all_international` | `Flask/modules/economic/routes_international.py:235` |
| POST | `/register` | `register_ticker` | `Flask/modules/economic/routes_tickers.py:77` |
| DELETE | `/remove/<symbol>` | `remove_by_symbol` | `Flask/modules/economic/routes_watchlist.py:190` |
| GET | `/search` | `search_tickers` | `Flask/modules/economic/routes_markets.py:373` |
| GET | `/search` | `search_tickers` | `Flask/modules/economic/routes_tickers.py:40` |
| GET | `/selected-indicators` | `get_selected_indicators` | `Flask/modules/economic/routes_france.py:53` |
| GET/POST | `/selected-indicators` | `get_selected_indicators` | `Flask/modules/economic/routes_international.py:102` |
| GET | `/sparklines` | `get_sparklines` | `Flask/modules/economic/routes_markets.py:557` |
| GET | `/stats` | `get_stats` | `Flask/modules/economic/routes_alerts.py:92` |
| GET | `/stats` | `get_cache_stats` | `Flask/modules/economic/routes_cache.py:26` |
| GET | `/stats` | `get_watchlist_stats` | `Flask/modules/economic/routes_watchlist.py:119` |
| GET | `/stockdata/eod` | `stockdata_eod` | `Flask/modules/economic/routes_markets.py:797` |
| GET | `/stockdata/news` | `stockdata_news` | `Flask/modules/economic/routes_markets.py:815` |
| GET | `/stockdata/quotes` | `stockdata_quotes` | `Flask/modules/economic/routes_markets.py:780` |
| GET | `/stockdata/search` | `stockdata_search` | `Flask/modules/economic/routes_markets.py:833` |
| GET | `/strategic-metals` | `strategic_metals_visualization` | `Flask/modules/economic/routes.py:116` |
| GET | `/strategic-metals/<metal_id>` | `metal_detail` | `Flask/modules/economic/routes.py:125` |
| GET | `/structural` | `structural` | `Flask/modules/economic/routes.py:143` |
| GET | `/structural/overview` | `structural_overview` | `Flask/modules/economic/routes_macro.py:264` |
| GET | `/summary` | `get_market_summary` | `Flask/modules/economic/routes_markets.py:110` |
| GET | `/technical/<path:symbol>` | `market_technical` | `Flask/modules/economic/routes_markets.py:716` |
| GET | `/ticker-band` | `ticker_band` | `Flask/modules/economic/routes_macro.py:42` |
| GET | `/tickers` | `tickers_explorer` | `Flask/modules/economic/routes.py:161` |
| GET | `/timeseries/<indicator_key>` | `get_timeseries` | `Flask/modules/economic/routes_indicators.py:191` |
| POST | `/timeseries/save` | `save_timeseries` | `Flask/modules/economic/routes_indicators.py:212` |
| GET | `/trade-alerts` | `trade_alerts` | `Flask/modules/economic/routes.py:94` |
| GET | `/triggered` | `get_triggered` | `Flask/modules/economic/routes_alerts.py:239` |
| DELETE | `/unregister` | `unregister_ticker` | `Flask/modules/economic/routes_tickers.py:177` |
| GET/POST | `/user-stocks` | `manage_user_stocks` | `Flask/modules/economic/routes_stocks.py:198` |
| DELETE | `/user-stocks/<symbol>` | `remove_user_stock` | `Flask/modules/economic/routes_stocks.py:266` |
| GET | `/watched` | `watched_tickers` | `Flask/modules/economic/routes_tickers.py:195` |
| GET | `/watchlist` | `watchlist` | `Flask/modules/economic/routes.py:74` |
| GET | `/worldbank/country/<country_code>` | `get_wb_by_country` | `Flask/modules/economic/routes_indicators.py:155` |
| POST | `/worldbank/fetch` | `fetch_worldbank` | `Flask/modules/economic/routes_indicators.py:130` |

### `Flask/modules/geopolitical`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/air-traffic/geojson` | `get_air_traffic` | `Flask/modules/geopolitical/traffic_routes.py:135` |
| POST | `/air-traffic/refresh` | `refresh_air_traffic` | `Flask/modules/geopolitical/traffic_routes.py:171` |
| POST | `/analyze` | `analyze_narrative` | `Flask/modules/geopolitical/routes.py:23` |
| POST | `/analyze` | `integrated_analysis` | `Flask/modules/geopolitical/routes.py:69` |
| GET | `/api/geopol/submarine-cables/geojson` | `cables_geojson` | `Flask/modules/geopolitical/submarine_cables_routes.py:127` |
| GET | `/api/geopol/submarine-cables/landing-points/geojson` | `landing_points_geojson` | `Flask/modules/geopolitical/submarine_cables_routes.py:141` |
| POST | `/cache/clear` | `clear_cache` | `Flask/modules/geopolitical/earthquake_routes.py:242` |
| POST | `/cache/clear` | `clear_cache` | `Flask/modules/geopolitical/lightning_routes.py:343` |
| GET | `/config` | `get_config` | `Flask/modules/geopolitical/earthquake_routes.py:34` |
| POST | `/config` | `update_config` | `Flask/modules/geopolitical/earthquake_routes.py:51` |
| GET | `/config` | `get_config` | `Flask/modules/geopolitical/lightning_routes.py:101` |
| POST | `/config` | `update_config` | `Flask/modules/geopolitical/lightning_routes.py:115` |
| GET | `/conflicts/geojson` | `get_conflicts_geojson` | `Flask/modules/geopolitical/signals_routes.py:119` |
| GET | `/country-coords` | `country_coords` | `Flask/modules/geopolitical/routes.py:637` |
| GET | `/country/<country_code>` | `get_country_snapshot` | `Flask/modules/geopolitical/worldbank_routes.py:86` |
| GET | `/data` | `get_earthquakes_data` | `Flask/modules/geopolitical/earthquake_routes.py:84` |
| GET | `/data` | `get_strikes_data` | `Flask/modules/geopolitical/lightning_routes.py:147` |
| GET | `/death-stats` | `get_death_stats` | `Flask/modules/geopolitical/signals_routes.py:486` |
| GET | `/diagnostic` | `geo_diagnostic` | `Flask/modules/geopolitical/routes.py:450` |
| POST | `/extract` | `extract_entities` | `Flask/modules/geopolitical/routes.py:47` |
| GET | `/geocoding-stats` | `geocoding_stats` | `Flask/modules/geopolitical/routes.py:641` |
| GET | `/geojson` | `get_earthquakes_geojson` | `Flask/modules/geopolitical/earthquake_routes.py:103` |
| GET | `/geojson` | `get_strikes_geojson` | `Flask/modules/geopolitical/lightning_routes.py:165` |
| GET | `/geojson` | `narratives_geojson` | `Flask/modules/geopolitical/routes.py:105` |
| GET | `/geopolitical-entities` | `get_geopolitical_entities` | `Flask/modules/geopolitical/routes.py:557` |
| GET | `/health` | `get_health` | `Flask/modules/geopolitical/earthquake_routes.py:21` |
| GET | `/health` | `get_health` | `Flask/modules/geopolitical/lightning_routes.py:91` |
| GET | `/health` | `narratives_health` | `Flask/modules/geopolitical/routes.py:207` |
| GET | `/health` | `geo_health` | `Flask/modules/geopolitical/routes.py:476` |
| GET | `/health` | `signals_health` | `Flask/modules/geopolitical/signals_routes.py:555` |
| GET | `/influence-map` | `narratives_influence_map` | `Flask/modules/geopolitical/routes.py:216` |
| GET | `/local-conflicts/geojson` | `get_local_conflicts_geojson` | `Flask/modules/geopolitical/signals_routes.py:438` |
| GET | `/map-view` | `narratives_map_view` | `Flask/modules/geopolitical/routes.py:280` |
| GET | `/maritime-traffic/geojson` | `get_maritime_traffic` | `Flask/modules/geopolitical/traffic_routes.py:204` |
| GET | `/maritime-traffic/health` | `maritime_health` | `Flask/modules/geopolitical/traffic_routes.py:239` |
| GET | `/market-anomalies/geojson` | `get_market_anomalies_geojson` | `Flask/modules/geopolitical/signals_routes.py:403` |
| POST | `/opacity` | `set_opacity` | `Flask/modules/geopolitical/earthquake_routes.py:214` |
| POST | `/opacity` | `set_opacity` | `Flask/modules/geopolitical/lightning_routes.py:321` |
| GET | `/profiles` | `list_profiles` | `Flask/modules/geopolitical/routes.py:724` |
| POST | `/profiles` | `save_profile` | `Flask/modules/geopolitical/routes.py:743` |
| GET | `/profiles/<name>` | `get_profile` | `Flask/modules/geopolitical/routes.py:734` |
| DELETE | `/profiles/<name>` | `delete_profile` | `Flask/modules/geopolitical/routes.py:782` |
| POST | `/profiles/from-state` | `create_from_state` | `Flask/modules/geopolitical/routes.py:759` |
| GET | `/profiles/validate` | `validate_profile` | `Flask/modules/geopolitical/routes.py:794` |
| GET | `/radiation/geojson` | `get_radiation_geojson` | `Flask/modules/geopolitical/signals_routes.py:672` |
| POST | `/refresh` | `trigger_refresh` | `Flask/modules/geopolitical/lightning_routes.py:271` |
| GET | `/rss-geo/geojson` | `get_rss_geo_geojson` | `Flask/modules/geopolitical/signals_routes.py:252` |
| GET | `/statistics` | `get_statistics` | `Flask/modules/geopolitical/earthquake_routes.py:173` |
| GET | `/statistics` | `get_statistics` | `Flask/modules/geopolitical/lightning_routes.py:288` |
| GET | `/status` | `geopol_status` | `Flask/modules/geopolitical/worldbank_routes.py:181` |
| POST | `/toggle` | `toggle_layer` | `Flask/modules/geopolitical/earthquake_routes.py:192` |
| POST | `/toggle` | `toggle_layer` | `Flask/modules/geopolitical/lightning_routes.py:302` |
| GET | `/who/geojson` | `get_who_alerts_geojson` | `Flask/modules/geopolitical/signals_routes.py:635` |

### `Flask/modules/ia`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/analyzed-articles` | `get_analyzed_articles` | `Flask/modules/ia/routes.py:1301` |
| GET | `/api/ia/report/<int:report_id>` | `api_get_report` | `Flask/modules/ia/reports_routes.py:104` |
| GET | `/api/ia/reports` | `api_list_reports` | `Flask/modules/ia/reports_routes.py:87` |
| GET | `/available-charts` | `get_available_charts` | `Flask/modules/ia/routes.py:605` |
| POST | `/config/ia/cache/clear` | `config_ia_cache_clear` | `Flask/modules/ia/routes.py:2086` |
| GET | `/config/ia/cache/status` | `config_ia_cache_status` | `Flask/modules/ia/routes.py:2078` |
| GET | `/config/ia/performance/stats` | `config_ia_performance_stats` | `Flask/modules/ia/routes.py:2055` |
| POST | `/config/ia/preferences` | `config_ia_preferences` | `Flask/modules/ia/routes.py:1960` |
| GET | `/config/ia/providers` | `config_ia_providers` | `Flask/modules/ia/routes.py:1861` |
| POST | `/config/ia/providers/config` | `config_ia_provider_config` | `Flask/modules/ia/routes.py:1975` |
| POST | `/config/ia/providers/test` | `config_ia_provider_test` | `Flask/modules/ia/routes.py:2023` |
| POST | `/config/ia/reset` | `config_ia_reset` | `Flask/modules/ia/routes.py:2044` |
| GET | `/config/ia/security/status` | `config_ia_security_status` | `Flask/modules/ia/routes.py:2071` |
| GET | `/config/ia/usage/stats` | `config_ia_usage_stats` | `Flask/modules/ia/routes.py:2063` |
| GET | `/free-models` | `get_free_models_dynamic` | `Flask/modules/ia/routes.py:594` |
| POST | `/generate-deep-analysis` | `generate_deep_analysis` | `Flask/modules/ia/routes.py:625` |
| POST | `/generate-ia-report` | `generate_ia_report` | `Flask/modules/ia/routes.py:158` |
| POST | `/ia/analyze` | `ia_analyze` | `Flask/modules/ia/routes.py:282` |
| GET | `/ia/last-report/<report_type>` | `get_last_report` | `Flask/modules/ia/routes.py:508` |
| GET | `/ia/last-reports` | `get_last_reports` | `Flask/modules/ia/routes.py:465` |
| GET | `/ia/task/<task_id>` | `ia_task_status` | `Flask/modules/ia/routes.py:429` |
| POST | `/providers/config` | `save_provider_config` | `Flask/modules/ia/routes.py:1127` |
| GET | `/providers/discover-models` | `discover_provider_models` | `Flask/modules/ia/routes.py:1202` |
| GET | `/providers/free-models` | `get_provider_models` | `Flask/modules/ia/routes.py:1234` |
| GET | `/providers/models` | `get_provider_models` | `Flask/modules/ia/routes.py:1233` |
| GET | `/providers/status` | `get_providers_status` | `Flask/modules/ia/routes.py:989` |
| POST | `/providers/test` | `test_provider` | `Flask/modules/ia/routes.py:1061` |
| GET | `/rag/benchmark` | `rag_benchmark` | `Flask/modules/ia/routes.py:1742` |
| POST | `/rag/generate` | `rag_generate` | `Flask/modules/ia/routes.py:1404` |
| GET | `/rag/health` | `rag_health` | `Flask/modules/ia/routes.py:1541` |
| POST | `/rag/index/<domain>` | `rag_index_domain` | `Flask/modules/ia/routes.py:1571` |
| POST | `/rag/index/<domain>/incremental` | `rag_index_incremental` | `Flask/modules/ia/routes.py:1673` |
| GET | `/rag/index/status` | `rag_index_status` | `Flask/modules/ia/routes.py:1642` |
| GET | `/rag/metrics` | `rag_metrics_prometheus` | `Flask/modules/ia/routes.py:1773` |
| GET | `/rag/metrics/json` | `rag_metrics_json` | `Flask/modules/ia/routes.py:1802` |
| GET | `/rag/router/test` | `rag_router_test` | `Flask/modules/ia/routes.py:763` |
| POST | `/rag/search` | `rag_search` | `Flask/modules/ia/routes.py:803` |
| GET | `/rag/status` | `rag_status` | `Flask/modules/ia/routes.py:738` |
| GET | `/rapport/<int:report_id>` | `report_page` | `Flask/modules/ia/reports_routes.py:43` |
| GET | `/rapport/<int:report_id>.pdf` | `report_pdf` | `Flask/modules/ia/reports_routes.py:63` |
| GET | `/rapports` | `reports_page` | `Flask/modules/ia/reports_routes.py:38` |

### `Flask/modules/ia_config`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/cache/status` | `get_cache_status` | `Flask/modules/ia_config/routes.py:588` |
| GET | `/enrichment/config` | `get_enrichment_config` | `Flask/modules/ia_config/routes.py:314` |
| GET | `/export` | `export_config` | `Flask/modules/ia_config/routes.py:447` |
| GET | `/performance/stats` | `get_performance_stats` | `Flask/modules/ia_config/routes.py:354` |
| GET | `/preferences` | `get_preferences` | `Flask/modules/ia_config/routes.py:251` |
| POST | `/preferences` | `save_preferences` | `Flask/modules/ia_config/routes.py:278` |
| GET | `/providers` | `get_providers` | `Flask/modules/ia_config/routes.py:38` |
| GET | `/providers/<provider_name>` | `get_provider` | `Flask/modules/ia_config/routes.py:109` |
| POST | `/providers/config` | `save_provider_config` | `Flask/modules/ia_config/routes.py:206` |
| POST | `/providers/test` | `test_provider` | `Flask/modules/ia_config/routes.py:158` |
| POST | `/reset` | `reset_to_defaults` | `Flask/modules/ia_config/routes.py:414` |
| GET | `/security/status` | `get_security_status` | `Flask/modules/ia_config/routes.py:558` |
| POST | `/test/all` | `test_all_providers` | `Flask/modules/ia_config/routes.py:513` |
| GET | `/usage/stats` | `get_usage_stats` | `Flask/modules/ia_config/routes.py:384` |

### `Flask/modules/indicators`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/stats` | `get_stats` | `Flask/modules/indicators/routes.py:67` |
| GET | `/stats/timeline` | `get_timeline_stats` | `Flask/modules/indicators/routes.py:297` |
| GET | `/stats/timeline/themes` | `get_timeline_by_themes` | `Flask/modules/indicators/routes.py:346` |

### `Flask/modules/investo_meter`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/` | `index` | `Flask/modules/investo_meter/routes.py:44` |
| GET | `/api/alerts` | `api_alerts` | `Flask/modules/investo_meter/routes.py:133` |
| GET | `/api/alerts-center` | `api_alerts_center` | `Flask/modules/investo_meter/routes.py:392` |
| GET | `/api/asset/<path:ticker>` | `api_asset_detail` | `Flask/modules/investo_meter/routes.py:234` |
| GET | `/api/assets` | `api_assets` | `Flask/modules/investo_meter/routes.py:104` |
| GET | `/api/causal-graph/<path:ticker>` | `api_causal_graph` | `Flask/modules/investo_meter/routes.py:259` |
| GET | `/api/countries` | `api_countries` | `Flask/modules/investo_meter/routes.py:53` |
| GET | `/api/country/<code>` | `api_country_detail` | `Flask/modules/investo_meter/routes.py:196` |
| GET | `/api/emerging-signals` | `api_emerging_signals` | `Flask/modules/investo_meter/routes.py:319` |
| GET | `/api/facteur-z` | `api_facteur_z` | `Flask/modules/investo_meter/routes.py:283` |
| GET | `/api/fx` | `api_fx` | `Flask/modules/investo_meter/routes.py:121` |
| GET | `/api/heatmap` | `api_heatmap` | `Flask/modules/investo_meter/routes.py:89` |
| GET | `/api/insight` | `api_insight` | `Flask/modules/investo_meter/routes.py:163` |
| GET | `/api/macro-pulse` | `api_macro_pulse` | `Flask/modules/investo_meter/routes.py:296` |
| GET | `/api/portfolio` | `api_portfolio` | `Flask/modules/investo_meter/routes.py:270` |
| POST | `/api/report/generate` | `api_generate_report` | `Flask/modules/investo_meter/routes.py:330` |
| GET | `/api/reports` | `api_reports_history` | `Flask/modules/investo_meter/routes.py:360` |
| GET | `/api/reports/<report_id>` | `api_report_content` | `Flask/modules/investo_meter/routes.py:368` |
| GET | `/api/risk-formula` | `api_risk_formula` | `Flask/modules/investo_meter/routes.py:65` |
| GET | `/api/risk-history` | `api_risk_history` | `Flask/modules/investo_meter/routes.py:221` |
| GET | `/api/sector-sentiment` | `api_sector_sentiment` | `Flask/modules/investo_meter/routes.py:308` |
| GET | `/api/sector/<sector_id>` | `api_sector_detail` | `Flask/modules/investo_meter/routes.py:209` |
| GET | `/api/sectors` | `api_sectors` | `Flask/modules/investo_meter/routes.py:84` |
| GET | `/api/supply-chain/<path:ticker>` | `api_supply_chain` | `Flask/modules/investo_meter/routes.py:248` |
| PUT | `/api/user/portfolio` | `api_save_portfolio` | `Flask/modules/investo_meter/routes.py:429` |
| GET | `/api/user/prefs` | `api_user_prefs` | `Flask/modules/investo_meter/routes.py:408` |
| PUT | `/api/user/settings` | `api_save_settings` | `Flask/modules/investo_meter/routes.py:440` |
| PUT | `/api/user/watchlist` | `api_save_watchlist` | `Flask/modules/investo_meter/routes.py:418` |
| GET | `/api/weak-signals` | `api_weak_signals` | `Flask/modules/investo_meter/routes.py:185` |

### `Flask/modules/main`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/` | `index` | `Flask/modules/main/routes.py:28` |
| GET | `/about` | `about` | `Flask/modules/main/routes.py:49` |
| GET | `/account` | `account` | `Flask/modules/main/routes.py:54` |
| GET | `/api/editorial/latest` | `api_editorial_latest` | `Flask/modules/main/routes.py:88` |
| GET | `/cartographie` | `geopolitical_map` | `Flask/modules/main/routes.py:254` |
| GET | `/cartographie/` | `geopolitical_map` | `Flask/modules/main/routes.py:255` |
| GET | `/confirm-email` | `confirm_email_page` | `Flask/modules/main/routes.py:75` |
| GET | `/dashboard` | `dashboard` | `Flask/modules/main/routes.py:146` |
| GET | `/ia-analysis` | `ia_analysis` | `Flask/modules/main/routes.py:159` |
| GET | `/map` | `geopolitical_map` | `Flask/modules/main/routes.py:252` |
| GET | `/map/` | `geopolitical_map` | `Flask/modules/main/routes.py:253` |
| GET | `/methodology` | `methodology` | `Flask/modules/main/routes.py:41` |
| GET | `/osome` | `osome_dashboard` | `Flask/modules/main/routes.py:238` |
| GET | `/osome/` | `osome_dashboard` | `Flask/modules/main/routes.py:239` |
| GET | `/privacy` | `privacy` | `Flask/modules/main/routes.py:80` |
| GET | `/reset-password` | `reset_password_page` | `Flask/modules/main/routes.py:70` |
| GET | `/satellite` | `satellite_dashboard` | `Flask/modules/main/routes.py:213` |
| GET | `/satellite/` | `satellite_dashboard` | `Flask/modules/main/routes.py:214` |
| GET | `/security-governance` | `security_governance` | `Flask/modules/main/routes.py:199` |
| GET | `/security-governance/` | `security_governance` | `Flask/modules/main/routes.py:200` |
| GET | `/settings` | `settings_page` | `Flask/modules/main/routes.py:227` |
| GET | `/settings/` | `settings_page` | `Flask/modules/main/routes.py:228` |
| GET | `/shutdown-complete` | `shutdown_complete` | `Flask/modules/main/routes.py:268` |
| GET | `/social` | `social_dashboard` | `Flask/modules/main/routes.py:185` |
| GET | `/social/` | `social_dashboard` | `Flask/modules/main/routes.py:186` |
| GET | `/weak-indicators` | `serve_weak_indicators_page` | `Flask/modules/main/routes.py:172` |
| GET | `/weak-indicators/` | `serve_weak_indicators_page` | `Flask/modules/main/routes.py:173` |

### `Flask/modules/maslow`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/cascade` | `cascade` | `Flask/modules/maslow/routes.py:118` |
| GET | `/gap` | `scissor_gap` | `Flask/modules/maslow/routes.py:87` |
| GET | `/history` | `history` | `Flask/modules/maslow/routes.py:103` |
| GET | `/level/<int:level>` | `level_detail` | `Flask/modules/maslow/routes.py:72` |
| GET | `/pyramid` | `pyramid` | `Flask/modules/maslow/routes.py:58` |

### `Flask/modules/misc_routes`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| POST | `/api/cache/invalidate` | `invalidate_global_cache` | `Flask/modules/misc_routes/__init__.py:304` |
| GET | `/api/monitoring/sources` | `get_monitoring_sources` | `Flask/modules/misc_routes/__init__.py:331` |
| POST | `/api/reanalyze-articles` | `reanalyze_articles` | `Flask/modules/misc_routes/__init__.py:128` |
| GET | `/api/snapshot/homepage` | `snapshot_homepage` | `Flask/modules/misc_routes/__init__.py:90` |
| GET | `/api/system/hardware-stats` | `get_system_stats` | `Flask/modules/misc_routes/__init__.py:188` |
| GET | `/config` | `get_config` | `Flask/modules/misc_routes/__init__.py:117` |
| POST | `/contact` | `contact` | `Flask/modules/misc_routes/__init__.py:347` |
| GET | `/debug/static-files` | `debug_static_files` | `Flask/modules/misc_routes/__init__.py:48` |
| GET | `/system/stats` | `system_stats` | `Flask/modules/misc_routes/__init__.py:70` |

### `Flask/modules/osome`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| POST | `/analyze` | `analyze_propagation` | `Flask/modules/osome/routes.py:59` |
| POST | `/backfill` | `backfill` | `Flask/modules/osome/routes.py:806` |
| GET | `/cascade-patterns` | `get_cascade_patterns` | `Flask/modules/osome/routes.py:532` |
| GET | `/collection-status/<job_id>` | `get_collection_status` | `Flask/modules/osome/routes_social.py:149` |
| POST | `/compare` | `compare_rss_vs_social` | `Flask/modules/osome/routes_social.py:205` |
| GET | `/comparison-history` | `get_comparison_history` | `Flask/modules/osome/routes_social.py:303` |
| GET | `/cross-platform` | `get_cross_platform_flows` | `Flask/modules/osome/routes.py:603` |
| GET | `/emotions` | `get_emotion_themes` | `Flask/modules/osome/routes_social.py:667` |
| POST | `/fetch` | `fetch_social_posts` | `Flask/modules/osome/routes_social.py:409` |
| POST | `/fetch-posts` | `fetch_social_posts_compat` | `Flask/modules/osome/routes_social.py:48` |
| GET | `/health` | `health_check` | `Flask/modules/osome/routes.py:989` |
| GET | `/influencers` | `get_influencers` | `Flask/modules/osome/routes.py:422` |
| POST | `/instances/add` | `add_custom_instance` | `Flask/modules/osome/routes_social.py:750` |
| POST | `/instances/remove` | `remove_instance` | `Flask/modules/osome/routes_social.py:789` |
| POST | `/instances/reset` | `reset_instance_blacklist` | `Flask/modules/osome/routes_social.py:724` |
| GET | `/instances/status` | `get_instance_status` | `Flask/modules/osome/routes_social.py:698` |
| GET | `/metrics` | `get_network_metrics` | `Flask/modules/osome/routes.py:479` |
| POST | `/network` | `create_network` | `Flask/modules/osome/routes.py:150` |
| GET | `/network/<network_id>` | `get_network` | `Flask/modules/osome/routes.py:286` |
| GET | `/networks` | `list_networks` | `Flask/modules/osome/routes.py:351` |
| GET | `/pipeline/status` | `pipeline_status` | `Flask/modules/osome/routes.py:759` |
| GET | `/posts` | `get_social_posts` | `Flask/modules/osome/routes_social.py:589` |
| GET | `/propagation/<post_id>` | `get_propagation_chain` | `Flask/modules/osome/routes.py:84` |
| POST | `/reanalyze-all-neutral` | `reanalyze_all_neutral` | `Flask/modules/osome/routes_social.py:537` |
| POST | `/reanalyze-sentiment` | `reanalyze_sentiment` | `Flask/modules/osome/routes_social.py:464` |
| POST | `/scheduler/config` | `update_scheduler_config` | `Flask/modules/osome/routes.py:945` |
| POST | `/scheduler/start` | `start_scheduler` | `Flask/modules/osome/routes.py:904` |
| GET | `/scheduler/status` | `get_scheduler_status` | `Flask/modules/osome/routes.py:890` |
| POST | `/scheduler/stop` | `stop_scheduler` | `Flask/modules/osome/routes.py:925` |
| POST | `/scheduler/trigger-analysis` | `trigger_analysis_now` | `Flask/modules/osome/routes.py:863` |
| POST | `/scheduler/trigger-fetch` | `trigger_fetch_now` | `Flask/modules/osome/routes.py:850` |
| POST | `/scheduler/trigger-full` | `trigger_full_update` | `Flask/modules/osome/routes.py:876` |
| GET | `/sources` | `get_social_sources` | `Flask/modules/osome/routes_social.py:383` |
| GET | `/statistics` | `get_social_statistics` | `Flask/modules/osome/routes_social.py:182` |
| GET | `/stats` | `get_osome_stats` | `Flask/modules/osome/routes.py:681` |
| GET | `/tasks/<task_id>` | `task_state` | `Flask/modules/osome/routes.py:785` |
| GET | `/top-themes` | `get_top_emotion_themes` | `Flask/modules/osome/routes_social.py:159` |

### `Flask/modules/pattern_engine`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/analogues` | `get_analogues` | `Flask/modules/pattern_engine/routes.py:35` |
| GET | `/analogues/evaluation` | `get_analogues_evaluation` | `Flask/modules/pattern_engine/routes.py:44` |
| GET | `/chains` | `get_chains` | `Flask/modules/pattern_engine/routes.py:52` |
| GET | `/concordance` | `get_concordance` | `Flask/modules/pattern_engine/routes.py:27` |
| GET | `/snapshots` | `get_snapshots` | `Flask/modules/pattern_engine/routes.py:140` |
| GET | `/stats` | `get_stats` | `Flask/modules/pattern_engine/routes.py:115` |
| GET | `/templates` | `get_templates` | `Flask/modules/pattern_engine/routes.py:88` |

### `Flask/modules/politico_meter`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/` | `index` | `Flask/modules/politico_meter/routes.py:23` |
| POST | `/api/aggregate` | `api_aggregate` | `Flask/modules/politico_meter/routes.py:177` |
| POST | `/api/backfill-source-country` | `api_backfill_source_country` | `Flask/modules/politico_meter/routes.py:166` |
| GET | `/api/countries` | `api_countries` | `Flask/modules/politico_meter/routes.py:43` |
| POST | `/api/country` | `api_add_country` | `Flask/modules/politico_meter/routes.py:245` |
| DELETE | `/api/country/<code>` | `api_delete_country` | `Flask/modules/politico_meter/routes.py:295` |
| GET | `/api/feeds` | `api_feeds` | `Flask/modules/politico_meter/routes.py:267` |
| POST | `/api/feeds/bulk` | `api_feeds_bulk` | `Flask/modules/politico_meter/routes.py:278` |
| GET | `/api/personalities` | `api_personalities` | `Flask/modules/politico_meter/routes.py:52` |
| POST | `/api/personality` | `api_add_personality` | `Flask/modules/politico_meter/routes.py:194` |
| PUT | `/api/personality/<int:pid>` | `api_update_personality` | `Flask/modules/politico_meter/routes.py:217` |
| DELETE | `/api/personality/<int:pid>` | `api_delete_personality` | `Flask/modules/politico_meter/routes.py:230` |
| GET | `/api/personality/<int:pid>/articles` | `api_personality_articles` | `Flask/modules/politico_meter/routes.py:64` |
| GET | `/api/personality/<int:pid>/sparkline` | `api_sparkline` | `Flask/modules/politico_meter/routes.py:78` |
| POST | `/api/recalc-scope` | `api_recalc_scope` | `Flask/modules/politico_meter/routes.py:151` |
| POST | `/api/scan` | `api_scan` | `Flask/modules/politico_meter/routes.py:104` |
| POST | `/api/scrape-wikipedia` | `api_scrape_wikipedia` | `Flask/modules/politico_meter/routes.py:131` |
| GET | `/api/stats` | `api_stats` | `Flask/modules/politico_meter/routes.py:89` |
| GET | `/config` | `config_page` | `Flask/modules/politico_meter/routes.py:32` |

### `Flask/modules/relations`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/api/daily` | `api_daily` | `Flask/modules/relations/routes.py:89` |
| GET | `/api/events` | `api_events` | `Flask/modules/relations/routes.py:65` |
| GET | `/api/pairs` | `api_pairs` | `Flask/modules/relations/routes.py:78` |
| GET | `/api/status` | `api_status` | `Flask/modules/relations/routes.py:132` |
| GET | `/api/summary` | `api_summary` | `Flask/modules/relations/routes.py:119` |

### `Flask/modules/rss`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/sources` | `get_sources` | `Flask/modules/rss/routes.py:28` |
| GET | `/test-feed` | `test_feed` | `Flask/modules/rss/routes.py:54` |
| POST | `/update-feeds` | `legacy_update_feeds` | `Flask/modules/rss/routes.py:85` |

### `Flask/modules/satellite`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/` | `satellite_page` | `Flask/modules/satellite/routes.py:330` |
| GET | `/<code>` | `port` | `Flask/modules/satellite/routes_ports.py:174` |
| GET | `/<code>/nisar` | `nisar_route` | `Flask/modules/satellite/routes_ports.py:203` |
| GET | `/<code>/zones.png` | `zones` | `Flask/modules/satellite/routes_ports.py:191` |
| GET | `/active` | `active_fires` | `Flask/modules/satellite/routes_firms.py:61` |
| POST | `/api/advanced/disable` | `api_advanced_disable` | `Flask/modules/satellite/routes.py:859` |
| POST | `/api/advanced/enable` | `api_advanced_enable` | `Flask/modules/satellite/routes.py:826` |
| GET | `/api/advanced/quota` | `api_advanced_quota` | `Flask/modules/satellite/routes.py:799` |
| GET | `/api/advanced/status` | `api_advanced_status` | `Flask/modules/satellite/routes.py:814` |
| POST | `/api/cache/clear` | `api_cache_clear` | `Flask/modules/satellite/routes.py:984` |
| GET | `/api/cache/performance` | `api_cache_performance` | `Flask/modules/satellite/routes.py:1024` |
| GET | `/api/cache/stats` | `api_cache_stats` | `Flask/modules/satellite/routes.py:1011` |
| GET | `/api/copernicus/acquisitions` | `api_copernicus_acquisitions` | `Flask/modules/satellite/routes.py:782` |
| GET | `/api/copernicus/tile/<layer_id>/<int:z>/<int:x>/<int:y>` | `api_copernicus_tile` | `Flask/modules/satellite/routes.py:725` |
| GET | `/api/environmental/airquality` | `env_airquality` | `Flask/modules/satellite/environmental_routes.py:90` |
| GET | `/api/environmental/health` | `env_health` | `Flask/modules/satellite/environmental_routes.py:25` |
| GET | `/api/environmental/ocean` | `env_ocean` | `Flask/modules/satellite/environmental_routes.py:110` |
| GET | `/api/environmental/overview` | `env_overview` | `Flask/modules/satellite/environmental_routes.py:154` |
| GET | `/api/environmental/snow` | `env_snow` | `Flask/modules/satellite/environmental_routes.py:134` |
| GET | `/api/environmental/water` | `env_water` | `Flask/modules/satellite/environmental_routes.py:70` |
| GET | `/api/environmental/water-stress/country/<iso>` | `water_stress_country` | `Flask/modules/satellite/environmental_routes.py:221` |
| GET | `/api/environmental/water-stress/global` | `water_stress_global` | `Flask/modules/satellite/environmental_routes.py:196` |
| GET | `/api/gibs/value` | `api_gibs_value` | `Flask/modules/satellite/routes.py:755` |
| GET | `/api/health` | `api_health` | `Flask/modules/satellite/routes.py:949` |
| GET | `/api/indices/available` | `api_indices_available` | `Flask/modules/satellite/routes.py:1789` |
| POST | `/api/indices/compare` | `api_indices_compare` | `Flask/modules/satellite/routes.py:1548` |
| POST | `/api/indices/ndmi` | `api_indices_ndmi` | `Flask/modules/satellite/routes.py:1729` |
| POST | `/api/indices/ndvi` | `api_indices_ndvi` | `Flask/modules/satellite/routes.py:1609` |
| POST | `/api/indices/ndwi` | `api_indices_ndwi` | `Flask/modules/satellite/routes.py:1669` |
| POST | `/api/indices/report` | `api_indices_report` | `Flask/modules/satellite/routes.py:1478` |
| POST | `/api/indices/statistics` | `api_indices_statistics` | `Flask/modules/satellite/routes.py:1418` |
| GET/POST | `/api/layer-url/<layer_id>` | `api_layer_url` | `Flask/modules/satellite/routes.py:446` |
| GET | `/api/layers` | `api_layers` | `Flask/modules/satellite/routes.py:339` |
| GET | `/api/layers/<layer_id>` | `api_layer_detail` | `Flask/modules/satellite/routes.py:426` |
| GET | `/api/proxy/wms/<layer_id>` | `api_proxy_wms` | `Flask/modules/satellite/routes.py:880` |
| GET/POST | `/api/recommend` | `api_recommend` | `Flask/modules/satellite/routes.py:634` |
| GET | `/api/use-cases` | `api_use_cases` | `Flask/modules/satellite/routes.py:402` |
| POST | `/api/yolo/_detect_legacy` | `api_yolo_detect_legacy` | `Flask/modules/satellite/routes.py:1151` |
| POST | `/api/yolo/compare` | `api_yolo_compare` | `Flask/modules/satellite/routes.py:1357` |
| POST | `/api/yolo/detect` | `api_yolo_detect` | `Flask/modules/satellite/routes.py:1049` |
| POST | `/api/yolo/detect-sentinel2` | `api_yolo_detect_sentinel2` | `Flask/modules/satellite/routes.py:1866` |
| GET | `/api/yolo/history` | `api_yolo_history` | `Flask/modules/satellite/routes.py:1302` |
| GET | `/api/yolo/quota` | `api_yolo_quota` | `Flask/modules/satellite/routes.py:1916` |
| GET | `/api/yolo/search-sentinel2` | `api_yolo_search_sentinel2` | `Flask/modules/satellite/routes.py:1941` |
| GET | `/api/yolo/sources-status` | `api_yolo_sources_status` | `Flask/modules/satellite/routes.py:1922` |
| GET | `/cloud-grid` | `get_cloud_grid` | `Flask/modules/satellite/weather_routes.py:519` |
| GET | `/comparison` | `weather_comparison` | `Flask/modules/satellite/open_meteo_routes.py:150` |
| GET | `/current` | `current` | `Flask/modules/satellite/meteo_integration.py:156` |
| GET | `/extended-forecast` | `extended_forecast` | `Flask/modules/satellite/open_meteo_routes.py:27` |
| GET | `/forecast` | `forecast` | `Flask/modules/satellite/meteo_integration.py:138` |
| GET | `/frp` | `frp` | `Flask/modules/satellite/routes_eumetview.py:26` |
| GET | `/grid` | `fire_grid` | `Flask/modules/satellite/routes_firms.py:102` |
| GET | `/health` | `health` | `Flask/modules/satellite/meteo_integration.py:127` |
| GET | `/health` | `health_compat` | `Flask/modules/satellite/routes.py:1854` |
| GET | `/health` | `health` | `Flask/modules/satellite/routes_celestrak.py:69` |
| GET | `/health` | `health` | `Flask/modules/satellite/routes_eumetview.py:55` |
| GET | `/health` | `health` | `Flask/modules/satellite/routes_firms.py:153` |
| GET | `/health` | `health` | `Flask/modules/satellite/routes_sources_health.py:72` |
| GET | `/health` | `weather_health` | `Flask/modules/satellite/weather_routes.py:423` |
| GET | `/historical` | `historical` | `Flask/modules/satellite/meteo_integration.py:174` |
| GET | `/iss` | `get_iss` | `Flask/modules/satellite/routes_celestrak.py:45` |
| GET | `/layer/<layer_id>` | `get_layer` | `Flask/modules/satellite/weather_routes.py:370` |
| GET | `/layers` | `layers_compat` | `Flask/modules/satellite/routes.py:1858` |
| GET | `/layers` | `get_layers` | `Flask/modules/satellite/weather_routes.py:307` |
| GET | `/layers/config` | `get_layers_config` | `Flask/modules/satellite/weather_routes.py:297` |
| GET | `/positions` | `get_positions` | `Flask/modules/satellite/routes_celestrak.py:21` |
| GET | `/products` | `products` | `Flask/modules/satellite/routes_gibs.py:65` |
| GET | `/starlink` | `get_starlink` | `Flask/modules/satellite/routes_celestrak.py:56` |
| GET | `/stations` | `get_weather_stations` | `Flask/modules/satellite/weather_routes.py:440` |
| GET | `/weather-alerts` | `weather_alerts` | `Flask/modules/satellite/open_meteo_routes.py:80` |
| GET | `/wind-grid` | `get_wind_grid` | `Flask/modules/satellite/weather_routes.py:501` |
| GET | `/wmts-url/<product_id>` | `wmts_url` | `Flask/modules/satellite/routes_gibs.py:24` |

### `Flask/modules/sdr`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/` | `sdr_fallback` | `Flask/modules/sdr/__init__.py:95` |
| GET | `/api/test` | `sdr_fallback_test` | `Flask/modules/sdr/__init__.py:103` |

### `Flask/modules/thematic`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| POST | `/analyze` | `analyze_text` | `Flask/modules/thematic/__init__.py:79` |
| GET | `/health` | `health_check` | `Flask/modules/thematic/__init__.py:136` |
| POST | `/reanalyze-articles` | `reanalyze_articles` | `Flask/modules/thematic/__init__.py:146` |
| POST | `/reanalyze-articles` | `reanalyze_articles` | `Flask/modules/thematic/routes.py:228` |
| POST | `/report` | `generate_report` | `Flask/modules/thematic/__init__.py:110` |
| POST | `/sentiment` | `analyze_sentiment` | `Flask/modules/thematic/__init__.py:95` |
| GET | `/themes` | `get_themes` | `Flask/modules/thematic/routes.py:33` |
| POST | `/themes` | `create_theme` | `Flask/modules/thematic/routes.py:65` |
| PUT | `/themes/<theme_id>` | `update_theme` | `Flask/modules/thematic/routes.py:100` |
| DELETE | `/themes/<theme_id>` | `delete_theme` | `Flask/modules/thematic/routes.py:132` |
| GET | `/themes/<theme_id>/articles` | `get_theme_articles` | `Flask/modules/thematic/routes.py:173` |
| GET | `/themes/<theme_id>/details` | `get_theme_details` | `Flask/modules/thematic/routes_advanced.py:64` |
| GET | `/themes/<theme_id>/export` | `export_theme_configuration` | `Flask/modules/thematic/routes_advanced.py:179` |
| PUT | `/themes/<theme_id>/keywords/<keyword>/weight` | `update_keyword_weight` | `Flask/modules/thematic/routes_advanced.py:101` |
| GET | `/themes/<theme_id>/statistics` | `get_theme_statistics_advanced` | `Flask/modules/thematic/routes_advanced.py:84` |
| GET | `/themes/<theme_id>/suggest-keywords` | `suggest_theme_keywords` | `Flask/modules/thematic/routes_advanced.py:161` |
| POST | `/themes/<theme_id>/synonyms` | `add_theme_synonym` | `Flask/modules/thematic/routes_advanced.py:130` |
| POST | `/themes/advanced` | `create_advanced_theme` | `Flask/modules/thematic/routes_advanced.py:38` |
| POST | `/themes/import` | `import_theme_configuration` | `Flask/modules/thematic/routes_advanced.py:205` |
| GET | `/trends` | `get_trends` | `Flask/modules/thematic/__init__.py:126` |

### `Flask/modules/tradebot`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/` | `dashboard` | `Flask/modules/tradebot/routes.py:79` |
| POST | `/api/analyze/<asset_id>` | `api_analyze` | `Flask/modules/tradebot/routes.py:530` |
| GET | `/api/assets` | `api_assets` | `Flask/modules/tradebot/routes.py:816` |
| GET | `/api/context/<asset_id>` | `api_context` | `Flask/modules/tradebot/routes.py:487` |
| GET | `/api/decisions` | `api_decisions` | `Flask/modules/tradebot/routes.py:758` |
| GET | `/api/episodes` | `list_episodes` | `Flask/modules/tradebot/routes.py:835` |
| GET | `/api/equity-curve` | `api_equity_curve` | `Flask/modules/tradebot/routes.py:1099` |
| GET | `/api/export/audit.csv` | `export_audit_csv` | `Flask/modules/tradebot/routes.py:981` |
| GET | `/api/export/decisions.csv` | `export_decisions_csv` | `Flask/modules/tradebot/routes.py:926` |
| GET | `/api/history` | `api_history` | `Flask/modules/tradebot/routes.py:655` |
| GET | `/api/inertia` | `api_inertia` | `Flask/modules/tradebot/routes.py:109` |
| POST | `/api/inertia/pin` | `api_inertia_pin` | `Flask/modules/tradebot/routes.py:154` |
| GET | `/api/intelligence/health` | `api_intelligence_health` | `Flask/modules/tradebot/routes.py:1167` |
| GET | `/api/metrics` | `api_metrics` | `Flask/modules/tradebot/routes.py:97` |
| GET | `/api/omega/bulletin` | `api_omega_bulletin` | `Flask/modules/tradebot/routes.py:137` |
| GET | `/api/organisation/flows` | `api_organisation_flows` | `Flask/modules/tradebot/routes.py:123` |
| GET | `/api/portfolio` | `api_portfolio` | `Flask/modules/tradebot/routes.py:1033` |
| GET | `/api/profile` | `api_profile` | `Flask/modules/tradebot/routes.py:178` |
| POST | `/api/profile` | `api_profile_set` | `Flask/modules/tradebot/routes.py:195` |
| GET | `/api/public-performance` | `api_public_performance` | `Flask/modules/tradebot/routes.py:1116` |
| GET | `/api/public/equity-curve` | `api_public_equity_curve` | `Flask/modules/tradebot/routes.py:1150` |
| GET | `/api/public/stats` | `api_public_stats` | `Flask/modules/tradebot/routes.py:383` |
| GET | `/api/registry/candidates` | `api_registry_candidates` | `Flask/modules/tradebot/routes.py:221` |
| POST | `/api/registry/candidates/<action>` | `api_registry_candidate_action` | `Flask/modules/tradebot/routes.py:233` |
| GET | `/api/scan` | `api_scan` | `Flask/modules/tradebot/routes.py:461` |
| GET | `/api/scan-history` | `api_scan_history` | `Flask/modules/tradebot/routes.py:733` |
| GET | `/api/status` | `api_status` | `Flask/modules/tradebot/routes.py:618` |
| GET | `/api/trades` | `api_trades` | `Flask/modules/tradebot/routes.py:1078` |
| GET | `/api/v2/status` | `api_v2_status` | `Flask/modules/tradebot/routes.py:262` |
| GET | `/performances` | `public_performances` | `Flask/modules/tradebot/routes.py:85` |

### `Flask/modules/weak_signals`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/api/dated-events` | `api_dated_events` | `Flask/modules/weak_signals/routes.py:130` |
| GET | `/api/metrics` | `api_metrics` | `Flask/modules/weak_signals/routes.py:101` |
| GET | `/api/series` | `api_series` | `Flask/modules/weak_signals/routes.py:106` |
| GET | `/api/signals` | `api_signals` | `Flask/modules/weak_signals/routes.py:83` |
| GET | `/api/status` | `api_status` | `Flask/modules/weak_signals/routes.py:74` |

### `Flask/oracle`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/calibration` | `oracle_calibration_status` | `Flask/oracle/routes.py:213` |
| POST | `/calibration/train` | `oracle_calibration_train` | `Flask/oracle/routes.py:239` |
| GET | `/dashboard` | `oracle_dashboard` | `Flask/oracle/routes.py:18` |
| GET | `/epistemic` | `oracle_epistemic` | `Flask/oracle/routes.py:253` |
| GET | `/events` | `oracle_events` | `Flask/oracle/routes.py:193` |
| GET | `/game-theory/overlay` | `oracle_game_theory_overlay` | `Flask/oracle/routes.py:282` |
| GET | `/history` | `oracle_history` | `Flask/oracle/routes.py:76` |
| GET | `/latest` | `oracle_latest` | `Flask/oracle/routes.py:32` |
| GET | `/lora-export` | `oracle_lora_export` | `Flask/oracle/routes.py:323` |
| GET | `/outcomes` | `oracle_outcomes` | `Flask/oracle/routes.py:111` |
| POST | `/refresh` | `oracle_refresh` | `Flask/oracle/routes.py:93` |
| POST | `/validate` | `oracle_validate` | `Flask/oracle/routes.py:158` |
| GET | `/weights` | `oracle_weights` | `Flask/oracle/routes.py:130` |

### `Flask/refactored_demographic.py`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/` | `demographic_fallback` | `Flask/refactored_demographic.py:29` |
| GET | `/api/test` | `demographic_fallback_test` | `Flask/refactored_demographic.py:37` |
| GET | `/demo-country/<code>` | `demo_country` | `Flask/refactored_demographic.py:71` |
| GET | `/demo-dashboard` | `demo_dashboard` | `Flask/refactored_demographic.py:81` |
| GET | `/demo-stats` | `demo_stats` | `Flask/refactored_demographic.py:62` |
| GET | `/demographic-dashboard` | `demographic_dashboard` | `Flask/refactored_demographic.py:52` |

### `Flask/refactored_geopolitical.py`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/api/geo/diagnostic` | `geo_diagnostic` | `Flask/refactored_geopolitical.py:77` |
| GET | `/api/geo/health` | `geo_health` | `Flask/refactored_geopolitical.py:103` |
| GET | `/api/geo/test-leaflet` | `test_leaflet` | `Flask/refactored_geopolitical.py:117` |
| GET | `/geopolitical-dashboard` | `geopolitical_dashboard` | `Flask/refactored_geopolitical.py:181` |

### `Flask/report_routes.py`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/api/reports/ai-choices` | `get_ai_choices_route` | `Flask/report_routes.py:94` |
| POST | `/api/reports/generate-stream` | `generate_report_stream_route` | `Flask/report_routes.py:57` |

### `Flask/routes`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/` | `index` | `Flask/routes/archiviste_v4_react_routes.py:24` |
| GET | `/api/compatibility` | `check_compatibility` | `Flask/routes/archiviste_v4_react_routes.py:112` |
| GET | `/api/config` | `get_frontend_config` | `Flask/routes/archiviste_v4_react_routes.py:56` |
| GET | `/api/dev/config` | `dev_config` | `Flask/routes/archiviste_v4_react_routes.py:159` |
| GET | `/api/fallback` | `fallback_classic` | `Flask/routes/archiviste_v4_react_routes.py:137` |
| GET | `/api/health` | `health_check` | `Flask/routes/archiviste_v4_react_routes.py:37` |
| GET | `/api/metrics` | `get_archiviste_metrics` | `Flask/routes/archiviste_v4_react_routes.py:180` |
| GET | `/api/metrics/dashboard` | `get_metrics_dashboard` | `Flask/routes/archiviste_v4_react_routes.py:282` |
| GET | `/api/metrics/health` | `get_archiviste_health` | `Flask/routes/archiviste_v4_react_routes.py:221` |
| GET | `/api/metrics/prometheus` | `get_prometheus_metrics` | `Flask/routes/archiviste_v4_react_routes.py:200` |
| POST | `/api/metrics/reset` | `reset_archiviste_metrics` | `Flask/routes/archiviste_v4_react_routes.py:261` |
| GET | `/api/metrics/sources` | `get_source_metrics` | `Flask/routes/archiviste_v4_react_routes.py:240` |
| GET | `/api/stats` | `get_frontend_stats` | `Flask/routes/archiviste_v4_react_routes.py:80` |
| GET | `/dev` | `dev_mode` | `Flask/routes/archiviste_v4_react_routes.py:148` |

### `Flask/routes.py`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/` | `index` | `Flask/routes.py:68` |
| POST | `/api/advanced/full-analysis/<int:article_id>` | `full_analysis_single_article` | `Flask/routes.py:1976` |
| GET | `/api/articles` | `get_articles` | `Flask/routes.py:163` |
| GET | `/api/articles/export` | `export_articles` | `Flask/routes.py:603` |
| GET | `/api/articles/filter` | `filter_articles` | `Flask/routes.py:504` |
| POST | `/api/batch/analyze-coherent` | `batch_analyze_coherent` | `Flask/routes.py:1476` |
| POST | `/api/batch/analyze-specific` | `batch_analyze_specific_articles` | `Flask/routes.py:1533` |
| GET | `/api/batch/cluster-report` | `get_cluster_report` | `Flask/routes.py:1512` |
| GET | `/api/batch/compare-before-after/<int:article_id>` | `compare_sentiment_changes` | `Flask/routes.py:1604` |
| GET | `/api/batch/statistics` | `get_batch_statistics` | `Flask/routes.py:1666` |
| POST | `/api/bayesian/batch-analyze` | `batch_analyze_bayesian` | `Flask/routes.py:1902` |
| POST | `/api/corroboration/batch-process` | `batch_process_corroboration` | `Flask/routes.py:1767` |
| GET | `/api/corroboration/stats/<int:article_id>` | `get_corroboration_stats` | `Flask/routes.py:1842` |
| GET | `/api/debug/routes` | `debug_routes` | `Flask/routes.py:2086` |
| POST | `/api/generate-deep-analysis` | `generate_deep_analysis` | `Flask/routes.py:975` |
| POST | `/api/generate-ia-report` | `generate_ia_report` | `Flask/routes.py:875` |
| POST | `/api/generate-pdf` | `generate_pdf_report` | `Flask/routes.py:1117` |
| POST | `/api/reanalyze-articles` | `reanalyze_articles` | `Flask/routes.py:1426` |
| GET | `/api/sources` | `get_sources` | `Flask/routes.py:481` |
| GET | `/api/stats` | `get_stats` | `Flask/routes.py:228` |
| GET | `/api/stats/timeline` | `get_timeline_stats` | `Flask/routes.py:345` |
| GET | `/api/test-feed` | `test_feed` | `Flask/routes.py:447` |
| GET | `/api/themes` | `get_themes` | `Flask/routes.py:89` |
| POST | `/api/themes` | `create_theme` | `Flask/routes.py:99` |
| PUT | `/api/themes/<theme_id>` | `update_theme` | `Flask/routes.py:124` |
| DELETE | `/api/themes/<theme_id>` | `delete_theme` | `Flask/routes.py:147` |
| GET | `/api/themes/<theme_id>/articles` | `get_theme_articles` | `Flask/routes.py:470` |
| GET | `/api/themes/<theme_id>/details` | `get_theme_details` | `Flask/routes.py:1310` |
| GET | `/api/themes/<theme_id>/export` | `export_theme_configuration` | `Flask/routes.py:1393` |
| PUT | `/api/themes/<theme_id>/keywords/<keyword>/weight` | `update_keyword_weight` | `Flask/routes.py:1334` |
| GET | `/api/themes/<theme_id>/statistics` | `get_theme_statistics_advanced` | `Flask/routes.py:1324` |
| GET | `/api/themes/<theme_id>/suggest-keywords` | `suggest_theme_keywords` | `Flask/routes.py:1381` |
| POST | `/api/themes/<theme_id>/synonyms` | `add_theme_synonym` | `Flask/routes.py:1357` |
| POST | `/api/themes/advanced` | `create_advanced_theme` | `Flask/routes.py:1291` |
| POST | `/api/themes/import` | `import_theme_configuration` | `Flask/routes.py:1410` |
| POST | `/api/update-feeds` | `legacy_update_feeds` | `Flask/routes.py:425` |
| GET | `/dashboard` | `dashboard` | `Flask/routes.py:73` |
| GET | `/ia-analysis` | `ia_analysis` | `Flask/routes.py:83` |
| GET | `/omega/network` | `omega_network` | `Flask/routes.py:78` |
| GET | `/shutdown-complete` | `shutdown_complete` | `Flask/routes.py:2104` |
| GET | `/weak-indicators/` | `serve_weak_indicators_page` | `Flask/routes.py:2099` |

### `Flask/routes_advanced.py`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| POST | `/api/advanced/full-analysis/<int:article_id>` | `full_advanced_analysis` | `Flask/routes_advanced.py:444` |
| GET | `/api/analyzed-articles` | `get_analyzed_articles` | `Flask/routes_advanced.py:500` |
| POST | `/api/bayesian/batch-analyze` | `batch_analyze_bayesian` | `Flask/routes_advanced.py:23` |
| POST | `/api/corroboration/analyze-coherence` | `analyze_coherence` | `Flask/routes_advanced.py:82` |
| POST | `/api/corroboration/batch-process` | `batch_process_corroborations` | `Flask/routes_advanced.py:286` |
| POST | `/api/corroboration/find` | `find_corroborations` | `Flask/routes_advanced.py:56` |
| GET | `/api/corroboration/find/<int:article_id>` | `find_article_corroborations` | `Flask/routes_advanced.py:188` |
| GET | `/api/corroboration/stats` | `get_corroboration_stats` | `Flask/routes_advanced.py:134` |
| GET | `/api/corroboration/stats/<int:article_id>` | `get_article_corroboration_stats` | `Flask/routes_advanced.py:389` |
| POST | `/api/generate-ia-report` | `generate_ia_report` | `Flask/routes_advanced.py:605` |
| POST | `/api/generate-pdf` | `generate_pdf_report` | `Flask/routes_advanced.py:594` |

### `Flask/routes_api_keys.py`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/api/api-keys` | `list_api_keys` | `Flask/routes_api_keys.py:72` |
| GET | `/api/api-keys/<service>` | `get_api_key_status` | `Flask/routes_api_keys.py:91` |
| POST | `/api/api-keys/<service>` | `save_api_key` | `Flask/routes_api_keys.py:125` |
| DELETE | `/api/api-keys/<service>` | `delete_api_key` | `Flask/routes_api_keys.py:163` |
| POST | `/api/api-keys/<service>/test` | `test_api_key` | `Flask/routes_api_keys.py:214` |
| POST | `/api/api-keys/<service>/toggle` | `toggle_api_key` | `Flask/routes_api_keys.py:186` |
| GET | `/api/api-keys/health` | `health_check` | `Flask/routes_api_keys.py:229` |
| GET | `/api/api-keys/services` | `get_supported_services` | `Flask/routes_api_keys.py:55` |

### `Flask/routes_feeds.py`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| PUT | `/<int:feed_id>` | `update_feed` | `Flask/routes_feeds.py:218` |
| DELETE | `/<int:feed_id>` | `delete_feed` | `Flask/routes_feeds.py:291` |
| POST | `/<int:feed_id>/replace-url` | `replace_feed_url` | `Flask/routes_feeds.py:406` |
| POST | `/<int:feed_id>/suggest` | `suggest_feed_url` | `Flask/routes_feeds.py:383` |
| GET | `/blocs` | `list_blocs` | `Flask/routes_feeds.py:109` |
| POST | `/bulk` | `add_bulk_feeds` | `Flask/routes_feeds.py:469` |
| GET | `/configured` | `get_configured_feeds` | `Flask/routes_feeds.py:532` |
| GET | `/export.csv` | `export_feeds_csv` | `Flask/routes_feeds.py:124` |
| GET | `/health` | `feeds_health` | `Flask/routes_feeds.py:328` |
| POST | `/health/purge` | `purge_dead_feeds` | `Flask/routes_feeds.py:344` |
| POST | `/reset` | `reset_feeds` | `Flask/routes_feeds.py:437` |
| GET | `/sources` | `get_sources` | `Flask/routes_feeds.py:692` |
| POST | `/test-feed` | `test_feed` | `Flask/routes_feeds.py:628` |
| POST | `/update-feeds` | `update_feeds` | `Flask/routes_feeds.py:572` |

### `Flask/routes_geo_entity_integrated.py`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/comprehensive-analysis` | `get_comprehensive_analysis` | `Flask/routes_geo_entity_integrated.py:73` |
| GET | `/entity-relations` | `get_entity_relations` | `Flask/routes_geo_entity_integrated.py:199` |
| GET | `/entity/timeline` | `get_entity_timeline` | `Flask/routes_geo_entity_integrated.py:154` |
| GET | `/health` | `health_check` | `Flask/routes_geo_entity_integrated.py:405` |
| GET | `/patterns-enriched` | `get_enriched_patterns` | `Flask/routes_geo_entity_integrated.py:37` |
| GET | `/patterns/by-entity` | `find_patterns_by_entity` | `Flask/routes_geo_entity_integrated.py:107` |
| GET/POST | `/report` | `generate_report` | `Flask/routes_geo_entity_integrated.py:233` |
| GET | `/stats/entities` | `get_entity_statistics` | `Flask/routes_geo_entity_integrated.py:364` |
| GET | `/stats/patterns` | `get_pattern_statistics` | `Flask/routes_geo_entity_integrated.py:295` |

### `Flask/routes_geo_narrative.py`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/geojson` | `get_geojson` | `Flask/routes_geo_narrative.py:371` |
| GET | `/health` | `health` | `Flask/routes_geo_narrative.py:497` |
| GET | `/influence-map` | `get_influence_map` | `Flask/routes_geo_narrative.py:50` |
| GET | `/map-view` | `map_view` | `Flask/routes_geo_narrative.py:112` |
| GET | `/patterns` | `get_patterns` | `Flask/routes_geo_narrative.py:10` |

### `Flask/routes_indicators.py`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/` | `indicators_main` | `Flask/routes_indicators.py:23` |
| GET | `/api/chart` | `get_chart_data` | `Flask/routes_indicators.py:317` |
| GET | `/api/dashboard` | `get_dashboard_data` | `Flask/routes_indicators.py:75` |
| GET | `/api/eurostat/<dataset_code>` | `get_eurostat_data` | `Flask/routes_indicators.py:208` |
| GET | `/api/indices` | `get_all_indices` | `Flask/routes_indicators.py:40` |
| POST | `/api/quotes` | `get_multiple_quotes` | `Flask/routes_indicators.py:256` |
| GET/POST | `/api/selected-indices` | `manage_selected_indices` | `Flask/routes_indicators.py:227` |
| GET/POST | `/api/settings` | `indicator_settings` | `Flask/routes_indicators.py:193` |
| GET | `/api/test-indicator/<indicator_id>` | `test_indicator` | `Flask/routes_indicators.py:241` |
| GET | `/dashboard` | `indicators_dashboard` | `Flask/routes_indicators.py:18` |
| GET | `/international` | `indicators_international` | `Flask/routes_indicators.py:30` |

### `Flask/routes_indicators_france.py`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/` | `france_indicators_page` | `Flask/routes_indicators_france.py:38` |
| GET | `/api/chart` | `get_chart_data` | `Flask/routes_indicators_france.py:134` |
| GET | `/api/dashboard` | `get_france_dashboard` | `Flask/routes_indicators_france.py:182` |
| GET | `/api/eurostat` | `get_eurostat_data` | `Flask/routes_indicators_france.py:44` |
| GET | `/api/historical/<symbol>` | `get_historical_data` | `Flask/routes_indicators_france.py:118` |
| GET | `/api/insee` | `get_insee_data` | `Flask/routes_indicators_france.py:70` |
| GET | `/api/markets` | `get_french_markets` | `Flask/routes_indicators_france.py:93` |
| POST | `/api/refresh` | `force_refresh` | `Flask/routes_indicators_france.py:288` |

### `Flask/routes_learning_integrated.py`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| POST | `/api/learning/collect-feedback` | `collect_user_feedback` | `Flask/routes_learning_integrated.py:13` |
| GET | `/api/learning/predict/<int:article_id>` | `predict_with_continuous_model` | `Flask/routes_learning_integrated.py:55` |

### `Flask/routes_markets_dashboard.py`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/comparison` | `get_markets_comparison` | `Flask/routes_markets_dashboard.py:31` |
| GET | `/instruments` | `get_custom_instruments` | `Flask/routes_markets_dashboard.py:159` |
| POST | `/instruments` | `add_custom_instrument` | `Flask/routes_markets_dashboard.py:215` |
| DELETE | `/instruments/<int:instrument_id>` | `delete_custom_instrument` | `Flask/routes_markets_dashboard.py:266` |
| GET | `/preferences` | `get_user_preferences` | `Flask/routes_markets_dashboard.py:90` |
| PUT | `/preferences` | `update_user_preferences` | `Flask/routes_markets_dashboard.py:105` |
| POST | `/rag-export` | `trigger_rag_export` | `Flask/routes_markets_dashboard.py:301` |
| GET | `/rag-latest` | `get_latest_rag_export` | `Flask/routes_markets_dashboard.py:335` |

### `Flask/sdr`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/` | `sdr_index` | `Flask/sdr/routes_sdr_dashboard.py:604` |
| GET | `/` | `realtime_dashboard` | `Flask/sdr/routes_sdr_realtime.py:36` |
| GET | `/activity/current` | `get_current_activity` | `Flask/sdr/routes_sdr_api.py:157` |
| GET | `/activity/daily-counts` | `get_daily_counts` | `Flask/sdr/routes_sdr_api.py:384` |
| GET | `/activity/heatmap` | `get_activity_heatmap` | `Flask/sdr/routes_sdr_dashboard.py:330` |
| GET | `/activity/history` | `get_activity_history` | `Flask/sdr/routes_sdr_api.py:350` |
| POST | `/activity/report-fft` | `report_fft_from_browser` | `Flask/sdr/routes_sdr_api.py:411` |
| POST | `/activity/scan` | `trigger_scan` | `Flask/sdr/routes_sdr_api.py:223` |
| GET | `/alerts` | `get_recent_alerts` | `Flask/sdr/routes_sdr_dashboard.py:187` |
| GET | `/calibration/status` | `calibration_status` | `Flask/sdr/routes_sdr_api.py:276` |
| POST | `/calibration/trigger` | `trigger_calibration` | `Flask/sdr/routes_sdr_api.py:257` |
| GET | `/charts/anomaly-timeline` | `get_anomaly_timeline` | `Flask/sdr/routes_sdr_dashboard.py:299` |
| GET | `/charts/availability-trend` | `get_availability_trend` | `Flask/sdr/routes_sdr_dashboard.py:268` |
| GET | `/charts/status-distribution` | `get_status_distribution` | `Flask/sdr/routes_sdr_dashboard.py:243` |
| GET | `/charts/zone-distribution` | `get_zone_distribution` | `Flask/sdr/routes_sdr_dashboard.py:218` |
| GET | `/copernicus/test` | `test_copernicus` | `Flask/sdr/routes_sdr_api.py:585` |
| GET | `/dashboard` | `dashboard_page` | `Flask/sdr/routes_sdr_dashboard.py:599` |
| GET | `/events/history` | `get_sdr_events_history` | `Flask/sdr/routes_sdr_api.py:865` |
| GET | `/fft/anomalies` | `get_fft_anomalies` | `Flask/sdr/routes_sdr_api.py:777` |
| GET | `/fft/latest` | `get_fft_latest` | `Flask/sdr/routes_sdr_api.py:704` |
| GET | `/frequencies` | `get_frequencies` | `Flask/sdr/routes_sdr_dashboard.py:393` |
| POST | `/frequencies` | `add_frequency` | `Flask/sdr/routes_sdr_dashboard.py:428` |
| DELETE/GET/PUT | `/frequencies/<int:frequency_id>` | `manage_frequency` | `Flask/sdr/routes_sdr_dashboard.py:517` |
| GET | `/frequencies/categories` | `get_frequency_categories` | `Flask/sdr/routes_sdr_dashboard.py:473` |
| POST | `/frequencies/toggle/<int:frequency_id>` | `toggle_frequency` | `Flask/sdr/routes_sdr_dashboard.py:490` |
| GET | `/geojson` | `get_sdr_geojson` | `Flask/sdr/routes_sdr_api.py:112` |
| GET | `/geojson` | `sdr_network_geojson` | `Flask/sdr/routes_sdr_compat.py:549` |
| GET | `/global` | `get_global_metrics` | `Flask/sdr/routes_sdr_dashboard.py:104` |
| GET | `/global` | `global_map_page` | `Flask/sdr/routes_sdr_dashboard.py:610` |
| GET | `/global/stats` | `global_stats_page` | `Flask/sdr/routes_sdr_dashboard.py:615` |
| GET | `/health` | `health_check` | `Flask/sdr/routes_sdr_api.py:43` |
| POST | `/layers/search` | `search_layers` | `Flask/sdr/routes_sdr_api.py:546` |
| GET | `/monitoring/advanced` | `get_advanced_monitoring` | `Flask/sdr/routes_sdr_api.py:605` |
| POST | `/monitoring/start` | `start_monitoring` | `Flask/sdr/routes_sdr_api.py:503` |
| POST | `/monitoring/start` | `start_monitoring` | `Flask/sdr/routes_sdr_realtime.py:288` |
| GET | `/monitoring/status` | `get_monitoring_status` | `Flask/sdr/routes_sdr_api.py:484` |
| POST | `/monitoring/stop` | `stop_monitoring` | `Flask/sdr/routes_sdr_api.py:527` |
| POST | `/monitoring/stop` | `stop_monitoring` | `Flask/sdr/routes_sdr_realtime.py:324` |
| GET | `/muf/latest` | `get_muf_latest` | `Flask/sdr/routes_sdr_api.py:733` |
| GET | `/network/health` | `get_network_health` | `Flask/sdr/routes_sdr_api.py:202` |
| GET | `/realtime/servers` | `realtime_servers` | `Flask/sdr/routes_sdr_api.py:679` |
| POST | `/realtime/spectrum` | `realtime_spectrum` | `Flask/sdr/routes_sdr_api.py:625` |
| GET | `/sdr/global` | `sdr_global_map` | `Flask/sdr/app_factory_sdr_section.py:98` |
| GET | `/sdr/global/stats` | `sdr_global_stats` | `Flask/sdr/app_factory_sdr_section.py:104` |
| DELETE | `/servers/<int:server_id>` | `delete_custom_server` | `Flask/sdr/routes_sdr_compat.py:403` |
| GET | `/servers/available` | `get_available_servers` | `Flask/sdr/routes_sdr_realtime.py:231` |
| GET | `/servers/check` | `get_servers_check` | `Flask/sdr/routes_sdr_compat.py:174` |
| POST | `/servers/check` | `scan_servers` | `Flask/sdr/routes_sdr_compat.py:184` |
| POST | `/servers/custom` | `add_custom_server` | `Flask/sdr/routes_sdr_compat.py:242` |
| DELETE | `/servers/custom/<int:server_id>` | `delete_custom_server` | `Flask/sdr/routes_sdr_compat.py:404` |
| GET | `/servers/geojson` | `get_servers_geojson` | `Flask/sdr/routes_sdr_compat.py:165` |
| POST | `/servers/refresh` | `refresh_servers` | `Flask/sdr/routes_sdr_compat.py:353` |
| GET | `/servers/stats` | `get_servers_stats` | `Flask/sdr/routes_sdr_compat.py:483` |
| GET | `/space-weather` | `get_space_weather` | `Flask/sdr/routes_sdr_api.py:813` |
| GET | `/spectrum` | `spectrum_page` | `Flask/sdr/routes_sdr_realtime.py:66` |
| GET | `/spectrum/<int:frequency>` | `get_spectrum_data` | `Flask/sdr/routes_sdr_realtime.py:182` |
| GET | `/stations` | `get_stations` | `Flask/sdr/routes_sdr_api.py:70` |
| GET | `/stations/<int:station_id>` | `get_station_detail` | `Flask/sdr/routes_sdr_api.py:90` |
| GET | `/summary` | `get_dashboard_summary` | `Flask/sdr/routes_sdr_dashboard.py:49` |
| GET | `/test-connection/<int:frequency>` | `test_connection` | `Flask/sdr/routes_sdr_realtime.py:261` |
| POST | `/test/connection` | `test_connection` | `Flask/sdr/routes_sdr_compat.py:434` |
| GET | `/timeline` | `get_timeline` | `Flask/sdr/routes_sdr_dashboard.py:153` |
| GET | `/websocket` | `websocket_handler` | `Flask/sdr/routes_sdr_realtime.py:78` |
| GET | `/zones` | `get_zone_metrics` | `Flask/sdr/routes_sdr_dashboard.py:128` |

### `Flask/security`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/api/conflicts` | `get_conflicts` | `Flask/security/routes_conflicts.py:23` |
| GET | `/api/conflicts/health` | `conflicts_health` | `Flask/security/routes_conflicts.py:68` |
| GET | `/api/conflicts/regions` | `get_conflict_regions` | `Flask/security/routes_conflicts.py:47` |
| GET | `/api/corruption` | `get_corruption_data` | `Flask/security/routes_corruption.py:23` |
| GET | `/api/corruption/health` | `corruption_health` | `Flask/security/routes_corruption.py:71` |
| GET | `/api/corruption/indicators` | `get_corruption_indicators` | `Flask/security/routes_corruption.py:47` |
| GET | `/api/sanctions` | `get_sanctions` | `Flask/security/routes_sanctions.py:23` |
| GET | `/api/sanctions/<sanction_id>` | `get_sanction_details` | `Flask/security/routes_sanctions.py:71` |
| GET | `/api/sanctions/health` | `sanctions_health` | `Flask/security/routes_sanctions.py:92` |
| GET | `/api/sanctions/search` | `search_sanctions` | `Flask/security/routes_sanctions.py:47` |
| POST | `/api/security/cache/clear` | `clear_cache` | `Flask/security/routes_api.py:143` |
| GET | `/api/security/health` | `security_health` | `Flask/security/routes_api.py:24` |
| GET | `/api/security/info` | `security_info` | `Flask/security/routes_api.py:86` |
| GET | `/api/threats` | `get_threats` | `Flask/security/routes_threats.py:23` |
| GET | `/api/threats/categories` | `get_threat_categories` | `Flask/security/routes_threats.py:47` |
| GET | `/api/threats/health` | `threats_health` | `Flask/security/routes_threats.py:68` |
| GET | `/conflict-events` | `hdx_conflict_events` | `Flask/security/hdx_routes.py:99` |
| GET | `/health` | `hdx_health` | `Flask/security/hdx_routes.py:53` |
| GET | `/summary` | `hdx_summary` | `Flask/security/hdx_routes.py:78` |

### `Flask/security_governance`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/` | `dashboard` | `Flask/security_governance/__init__.py:570` |
| GET | `/api/acled/conflicts` | `get_acled_conflicts` | `Flask/security_governance/__init__.py:2408` |
| GET | `/api/acled/countries` | `get_acled_countries` | `Flask/security_governance/__init__.py:2919` |
| GET | `/api/acled/country/<country_code>` | `get_acled_country` | `Flask/security_governance/__init__.py:2342` |
| GET | `/api/acled/hdx-summary` | `get_acled_hdx_summary` | `Flask/security_governance/__init__.py:2741` |
| GET | `/api/acled/hotspots` | `get_acled_hotspots` | `Flask/security_governance/__init__.py:3042` |
| GET | `/api/acled/protests` | `get_acled_protests` | `Flask/security_governance/__init__.py:2532` |
| GET | `/api/acled/recent` | `get_acled_recent` | `Flask/security_governance/__init__.py:2265` |
| GET | `/api/acled/recent-news` | `get_acled_recent_news` | `Flask/security_governance/__init__.py:2767` |
| GET | `/api/acled/summary` | `get_acled_summary` | `Flask/security_governance/__init__.py:2645` |
| GET | `/api/acled/terrorism` | `get_acled_terrorism` | `Flask/security_governance/__init__.py:2471` |
| GET | `/api/acled/violence-civilians` | `get_acled_violence` | `Flask/security_governance/__init__.py:2590` |
| GET | `/api/analytics/country-profile/<country_code>` | `get_analytics_country_profile` | `Flask/security_governance/__init__.py:4045` |
| GET | `/api/analytics/export` | `get_analytics_export` | `Flask/security_governance/__init__.py:4121` |
| GET | `/api/analytics/health` | `get_analytics_health` | `Flask/security_governance/__init__.py:4154` |
| GET | `/api/analytics/overview` | `get_analytics_overview` | `Flask/security_governance/__init__.py:3965` |
| GET | `/api/analytics/report` | `get_analytics_report` | `Flask/security_governance/__init__.py:4098` |
| GET | `/api/analytics/top-risks` | `get_analytics_top_risks` | `Flask/security_governance/__init__.py:4062` |
| GET | `/api/analytics/trends` | `get_analytics_trends` | `Flask/security_governance/__init__.py:4080` |
| GET | `/api/asn/lookup` | `asn_lookup` | `Flask/security_governance/__init__.py:1683` |
| POST | `/api/cache/cleanup` | `cleanup_cache` | `Flask/security_governance/__init__.py:4274` |
| GET | `/api/cache/health` | `get_cache_health` | `Flask/security_governance/__init__.py:4198` |
| GET | `/api/cache/hit-rate` | `get_cache_hit_rate` | `Flask/security_governance/__init__.py:4232` |
| GET | `/api/cache/report` | `get_cache_report` | `Flask/security_governance/__init__.py:4250` |
| GET | `/api/cache/source/<source_name>` | `get_cache_source_details` | `Flask/security_governance/__init__.py:4215` |
| GET | `/api/cache/stats` | `get_cache_statistics` | `Flask/security_governance/__init__.py:4181` |
| GET | `/api/circuit-breakers` | `circuit_breakers` | `Flask/security_governance/__init__.py:613` |
| GET | `/api/complete-dashboard` | `get_complete_dashboard` | `Flask/security_governance/__init__.py:3767` |
| GET | `/api/conflicts/entity-network` | `conflicts_entity_network` | `Flask/security_governance/__init__.py:4668` |
| GET | `/api/conflicts/rss-analysis` | `conflicts_rss_analysis` | `Flask/security_governance/__init__.py:4498` |
| GET | `/api/conflicts/sources-breakdown` | `conflicts_sources_breakdown` | `Flask/security_governance/__init__.py:4530` |
| GET | `/api/conflicts/temporal-trends` | `conflicts_temporal_trends` | `Flask/security_governance/__init__.py:4600` |
| GET | `/api/corruption` | `get_corruption` | `Flask/security_governance/__init__.py:1250` |
| GET | `/api/corruption/cases` | `get_major_cases` | `Flask/security_governance/__init__.py:1408` |
| GET | `/api/corruption/cpi` | `get_cpi_indices` | `Flask/security_governance/__init__.py:1380` |
| GET | `/api/corruption/laundering` | `get_money_laundering` | `Flask/security_governance/__init__.py:1436` |
| GET | `/api/dashboard-data` | `get_dashboard_data` | `Flask/security_governance/__init__.py:1984` |
| GET | `/api/google-trends` | `google_trends_lookup` | `Flask/security_governance/__init__.py:1828` |
| GET | `/api/health` | `health` | `Flask/security_governance/__init__.py:582` |
| GET | `/api/incidents/cyber` | `get_cyber_incidents` | `Flask/security_governance/__init__.py:3172` |
| GET | `/api/incidents/maps` | `get_incident_maps` | `Flask/security_governance/__init__.py:3271` |
| GET | `/api/incidents/political-tensions` | `get_political_tensions_data` | `Flask/security_governance/__init__.py:3199` |
| GET | `/api/incidents/recent` | `get_recent_incidents` | `Flask/security_governance/__init__.py:3119` |
| GET | `/api/incidents/security-summary` | `get_security_summary_data` | `Flask/security_governance/__init__.py:3218` |
| GET | `/api/incidents/terrorism` | `get_terrorism_incidents` | `Flask/security_governance/__init__.py:3153` |
| GET | `/api/ocha/conflicts` | `get_ocha_conflicts` | `Flask/security_governance/__init__.py:2084` |
| GET | `/api/ocha/country/<country>` | `get_ocha_country` | `Flask/security_governance/__init__.py:2138` |
| GET | `/api/ocha/crisis` | `get_ocha_crisis` | `Flask/security_governance/__init__.py:2022` |
| GET | `/api/ocha/displacement` | `get_ocha_displacement` | `Flask/security_governance/__init__.py:2102` |
| GET | `/api/ocha/humanitarian-access` | `get_ocha_humanitarian` | `Flask/security_governance/__init__.py:2120` |
| GET | `/api/ocha/summary` | `get_ocha_summary` | `Flask/security_governance/__init__.py:2156` |
| GET | `/api/opensanctions/catalog` | `opensanctions_catalog` | `Flask/security_governance/__init__.py:3693` |
| GET | `/api/opensanctions/crime` | `opensanctions_crime` | `Flask/security_governance/__init__.py:3621` |
| GET | `/api/opensanctions/entity/<entity_id>` | `opensanctions_entity` | `Flask/security_governance/__init__.py:3658` |
| POST | `/api/opensanctions/match` | `opensanctions_match` | `Flask/security_governance/__init__.py:3500` |
| GET | `/api/opensanctions/peps/<country_code>` | `opensanctions_peps_country` | `Flask/security_governance/__init__.py:3585` |
| GET | `/api/opensanctions/sanctions/<country_code>` | `opensanctions_sanctions_country` | `Flask/security_governance/__init__.py:3549` |
| GET | `/api/opensanctions/search` | `opensanctions_search` | `Flask/security_governance/__init__.py:3453` |
| GET | `/api/opensanctions/summary` | `opensanctions_summary` | `Flask/security_governance/__init__.py:3728` |
| GET | `/api/otx/check-ioc` | `check_otx_ioc` | `Flask/security_governance/__init__.py:3383` |
| GET | `/api/otx/indicator/<indicator_type>/<path:indicator>` | `get_otx_indicator_details` | `Flask/security_governance/__init__.py:3410` |
| GET | `/api/otx/pulses` | `get_otx_pulses` | `Flask/security_governance/__init__.py:3290` |
| GET | `/api/otx/search` | `search_otx_pulses` | `Flask/security_governance/__init__.py:3315` |
| GET | `/api/otx/summary` | `get_otx_summary` | `Flask/security_governance/__init__.py:3360` |
| GET | `/api/otx/threats` | `get_otx_threats` | `Flask/security_governance/__init__.py:3335` |
| GET | `/api/otx/verify-key` | `verify_otx_api_key` | `Flask/security_governance/__init__.py:3431` |
| GET | `/api/reports/download/<filename>` | `download_report` | `Flask/security_governance/__init__.py:4421` |
| GET | `/api/reports/generate` | `generate_report` | `Flask/security_governance/__init__.py:4296` |
| GET | `/api/reports/list` | `list_reports` | `Flask/security_governance/__init__.py:4462` |
| GET | `/api/sanctions` | `get_sanctions` | `Flask/security_governance/__init__.py:747` |
| GET | `/api/sanctions/consolidated` | `get_consolidated_sanctions` | `Flask/security_governance/__init__.py:1107` |
| GET | `/api/sanctions/dg-tresor` | `get_dg_tresor_sanctions` | `Flask/security_governance/__init__.py:1075` |
| GET | `/api/sanctions/douanes-map` | `get_douanes_map` | `Flask/security_governance/__init__.py:766` |
| GET | `/api/sanctions/eu-direct` | `get_eu_sanctions_direct` | `Flask/security_governance/__init__.py:1059` |
| GET | `/api/sanctions/ofac` | `get_ofac_data` | `Flask/security_governance/__init__.py:795` |
| GET | `/api/sanctions/ofac-direct` | `get_ofac_sanctions_direct` | `Flask/security_governance/__init__.py:1091` |
| GET | `/api/sanctions/search` | `search_sanctions` | `Flask/security_governance/__init__.py:1155` |
| GET | `/api/sanctions/un` | `get_un_sanctions` | `Flask/security_governance/__init__.py:1043` |
| GET | `/api/stats` | `get_global_stats` | `Flask/security_governance/__init__.py:1952` |
| GET | `/api/threats` | `get_threats` | `Flask/security_governance/__init__.py:1474` |
| GET | `/api/threats/abuse-ch` | `get_abuse_ch_overview` | `Flask/security_governance/__init__.py:1623` |
| GET | `/api/threats/apt` | `get_apt_threats` | `Flask/security_governance/__init__.py:1497` |
| GET | `/api/threats/cve` | `get_cve_vulnerabilities` | `Flask/security_governance/__init__.py:1543` |
| GET | `/api/threats/cyber-rss` | `get_cyber_rss_threats` | `Flask/security_governance/__init__.py:1600` |
| GET | `/api/threats/gdacs` | `get_gdacs_overview` | `Flask/security_governance/__init__.py:1663` |
| GET | `/api/threats/icc` | `get_icc_overview` | `Flask/security_governance/__init__.py:1643` |
| GET | `/api/threats/iocs` | `get_iocs` | `Flask/security_governance/__init__.py:1564` |
| GET | `/api/widget-data` | `get_widget_data` | `Flask/security_governance/__init__.py:639` |
| GET | `/circuit-breakers` | `circuit_breakers_dashboard` | `Flask/security_governance/__init__.py:576` |
| GET | `/compare/acled` | `compare_with_acled` | `Flask/security_governance/hdx_routes.py:270` |
| GET | `/conflict-events` | `get_conflict_events` | `Flask/security_governance/hdx_routes.py:92` |
| GET | `/country/<country_name>` | `get_country_data` | `Flask/security_governance/hdx_routes.py:243` |
| GET | `/crisis-indicators` | `get_crisis_indicators` | `Flask/security_governance/hdx_routes.py:117` |
| GET | `/daily-briefing` | `get_daily_briefing` | `Flask/security_governance/hdx_routes.py:196` |
| GET | `/datasets/search` | `search_datasets` | `Flask/security_governance/hdx_routes.py:218` |
| GET | `/diagnostic` | `diagnostic` | `Flask/security_governance/hdx_routes.py:303` |
| GET | `/health` | `health_check` | `Flask/security_governance/hdx_routes.py:44` |
| GET | `/humanitarian-access` | `get_humanitarian_access` | `Flask/security_governance/hdx_routes.py:170` |
| GET | `/priority-regions` | `get_priority_regions` | `Flask/security_governance/hdx_routes.py:148` |
| GET | `/summary` | `get_summary` | `Flask/security_governance/hdx_routes.py:66` |

### `Flask/security_routes.py`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/` | `security_index` | `Flask/security_routes.py:16` |
| GET | `/api/data` | `security_data` | `Flask/security_routes.py:26` |
| GET | `/api/health` | `security_health` | `Flask/security_routes.py:49` |
| GET | `/api/status` | `security_status` | `Flask/security_routes.py:33` |
| GET | `/api/test` | `security_test` | `Flask/security_routes.py:40` |

### `Flask/security_service.py`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/` | `security_index` | `Flask/security_service.py:43` |
| GET | `/api/data` | `security_data` | `Flask/security_service.py:51` |
| GET | `/api/test` | `security_test` | `Flask/security_service.py:57` |

### `Flask/settings_routes.py`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/api/settings` | `get_settings` | `Flask/settings_routes.py:29` |
| POST | `/api/settings` | `save_settings` | `Flask/settings_routes.py:57` |
| GET | `/api/settings/email/status` | `get_email_status` | `Flask/settings_routes.py:173` |
| GET | `/api/settings/ml` | `get_ml_config` | `Flask/settings_routes.py:195` |
| POST | `/api/settings/test-email` | `test_email_config` | `Flask/settings_routes.py:118` |

### `Flask/stock_routes.py`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/config` | `get_stock_config` | `Flask/stock_routes.py:81` |
| GET | `/current` | `get_current_stock_data` | `Flask/stock_routes.py:133` |
| GET/POST | `/user-stocks` | `manage_user_stocks` | `Flask/stock_routes.py:250` |
| DELETE | `/user-stocks/<symbol>` | `remove_user_stock` | `Flask/stock_routes.py:315` |

### `Flask/thematic_routes.py`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/` | `thematic_index` | `Flask/thematic_routes.py:16` |
| GET | `/api/data` | `thematic_data` | `Flask/thematic_routes.py:26` |
| GET | `/api/health` | `thematic_health` | `Flask/thematic_routes.py:49` |
| GET | `/api/status` | `thematic_status` | `Flask/thematic_routes.py:33` |
| GET | `/api/test` | `thematic_test` | `Flask/thematic_routes.py:40` |

### `Flask/thematic_service.py`

| Méthodes | Route | Fonction | Fichier |
|---|---|---|---|
| GET | `/` | `thematic_index` | `Flask/thematic_service.py:42` |
| GET | `/api/data` | `thematic_data` | `Flask/thematic_service.py:50` |
| GET | `/api/test` | `thematic_test` | `Flask/thematic_service.py:56` |

## 7. Tâches Celery

| Nom | Fichier | Rôle |
|---|---|---|
| `Flask.tasks.ds_agent_tasks.ds_agent_cycle` | `Flask/tasks/ds_agent_tasks.py:116` | Exécute un cycle complet du pipeline DS_Agent : |
| `Flask.tasks.editorial_tasks.fetch_editorial_emails` | `Flask/tasks/editorial_tasks.py:190` | Vérifie la boîte IMAP pour de nouveaux articles éditoriaux. |
| `Flask.tasks.event_detector_tasks.detect_events` | `Flask/tasks/event_detector_tasks.py:1185` | Cycle de détection d'événements géopolitiques : |
| `Flask.tasks.event_detector_tasks.maintain_strategic_events` | `Flask/tasks/event_detector_tasks.py:1343` | Maintenance quotidienne des événements stratégiques : |
| `Flask.tasks.learning_tasks.trigger_continuous_learning` | `Flask/tasks/learning_tasks.py:44` | Vérifie le nombre de feedbacks non traités et déclenche l'apprentissage PyTorch |
| `Flask.tasks.pattern_tasks.cache_per_forward` | `Flask/tasks/pattern_tasks.py:466` | 1x/jour — récupère le PER et PER Forward du NASDAQ via yFinance. |
| `Flask.tasks.pattern_tasks.check_causal_outcomes` | `Flask/tasks/pattern_tasks.py:206` | Beat /6h : verifie les outcomes pour les snapshots pending |
| `Flask.tasks.pattern_tasks.compute_gold_rate_correlation` | `Flask/tasks/pattern_tasks.py:512` | 1x/jour — calcule la corrélation rolling 30j entre l'or et le 10Y yield. |
| `Flask.tasks.pattern_tasks.compute_pattern_concordance` | `Flask/tasks/pattern_tasks.py:336` | Calcule la concordance entre la situation courante et les templates. |
| `Flask.tasks.pattern_tasks.compute_sector_rotation` | `Flask/tasks/pattern_tasks.py:580` | 1x/jour — mesure la rotation tech→defensives (XLK vs XLP/XLV). |
| `Flask.tasks.pattern_tasks.fetch_bdi_proxy` | `Flask/tasks/pattern_tasks.py:428` | 1x/jour — récupère un proxy du Baltic Dry Index via ETF BDRY (yFinance). |
| `Flask.tasks.pattern_tasks.fetch_sox_index` | `Flask/tasks/pattern_tasks.py:386` | 1x/heure — récupère le SOX (Philadelphia Semiconductor Index) via yFinance. |
| `Flask.tasks.pattern_tasks.rebuild_pattern_templates` | `Flask/tasks/pattern_tasks.py:303` | Beat /24h : reconstruit les templates a partir des validated_chains. |
| `Flask.tasks.pattern_tasks.record_causal_snapshot` | `Flask/tasks/pattern_tasks.py:129` | Evalue les triggers et enregistre un snapshot si conditions remplies. |
| `Flask.tasks.pattern_tasks.refresh_fred_credit` | `Flask/tasks/pattern_tasks.py:922` | 1x/jour — FRED TOTBKCR + M2SL → fred:*:latest pour credit_expansion. |
| `Flask.tasks.pattern_tasks.refresh_futures_curve` | `Flask/tasks/pattern_tasks.py:714` | 1x/jour — spread contango/backwardation pour commodites futures. |
| `Flask.tasks.pattern_tasks.refresh_market_analogues` | `Flask/tasks/pattern_tasks.py:281` | P1 phase 2 : bibliothèque des séances depuis 1998 (espace de marché, archive des prix), analogues de la situation |
| `Flask.tasks.pattern_tasks.refresh_price_timeseries` | `Flask/tasks/pattern_tasks.py:643` | 1x/jour — historique 6 mois prix pour les actifs super-cycle. |
| `Flask.tasks.pattern_tasks.refresh_snapshot_commodities` | `Flask/tasks/pattern_tasks.py:882` | 1x/jour — Gold/Silver/Oil → economic:commodities:latest pour snapshot_recorder. |
| `Flask.tasks.pattern_tasks.refresh_snapshot_crypto` | `Flask/tasks/pattern_tasks.py:841` | 1x/jour — BTC/ETH → economic:crypto:latest pour snapshot_recorder. |
| `Flask.tasks.pattern_tasks.refresh_snapshot_markets` | `Flask/tasks/pattern_tasks.py:795` | 1x/jour — SPY/DJI/NDX → economic:markets:us pour snapshot_recorder. |
| `Flask.tasks.scheduled_tasks.aggregate_chokepoint_transit` | `Flask/tasks/scheduled_tasks.py:6244` | Volumes de transit (navires en route, MMSI uniques) par passage stratégique. |
| `Flask.tasks.scheduled_tasks.ais_snapshot` | `Flask/tasks/scheduled_tasks.py:3555` | Garde le WebSocket AIS ouvert dans un seul processus du worker (AISStream gratuit : une connexion par clé), toutes |
| `Flask.tasks.scheduled_tasks.analyze_propagation` | `Flask/tasks/scheduled_tasks.py:1487` | Analyse de propagation OSoME (4x/jour, et à la demande depuis la page : trigger='manual'). |
| `Flask.tasks.scheduled_tasks.archiviste_ensure_seeded` | `Flask/tasks/scheduled_tasks.py:4618` | Verifie et seed les chaines causales Boyer si la table est vide. |
| `Flask.tasks.scheduled_tasks.archiviste_ingest_local_sources` | `Flask/tasks/scheduled_tasks.py:4658` | Ingere les PDFs du dossier SOURCES/ dans la base documentaire Archiviste. |
| `Flask.tasks.scheduled_tasks.backfill_propagation` | `Flask/tasks/scheduled_tasks.py:1523` | Rattrapage : analyse les posts PUBLIÉS entre `since` (inclus) et `until` (exclu), au format |
| `Flask.tasks.scheduled_tasks.batch_refresh_yfinance` | `Flask/tasks/scheduled_tasks.py:92` | Batch yFinance — recupere TOUS les symboles en 1 requete HTTP. |
| `Flask.tasks.scheduled_tasks.boj_snapshot` | `Flask/tasks/scheduled_tasks.py:7795` | Collecte le snapshot BOJ complet et stocke dans Redis. |
| `Flask.tasks.scheduled_tasks.build_osome_cache` | `Flask/tasks/scheduled_tasks.py:1406` | Reconstruit le cache Redis OSoME dashboard (toutes les 2h). |
| `Flask.tasks.scheduled_tasks.check_sdr_servers` | `Flask/tasks/scheduled_tasks.py:3442` | Vérification serveurs WebSDR (toutes les 30 min) |
| `Flask.tasks.scheduled_tasks.cleanup_old_cache` | `Flask/tasks/scheduled_tasks.py:4049` | Nettoyage cache hebdomadaire (dimanche 2h) |
| `Flask.tasks.scheduled_tasks.compare_candidate_modes` | `Flask/tasks/scheduled_tasks.py:1565` | Simulation (n'écrit rien) : compare la recherche d'origine sur les 500 posts les plus récents (méthode d'origine) et |
| `Flask.tasks.scheduled_tasks.compute_freight_tension` | `Flask/tasks/scheduled_tasks.py:6698` | Indice maison de tension du fret conteneurs, ses canaux d'observation (assureurs, distributeurs de carburant) |
| `Flask.tasks.scheduled_tasks.compute_game_theory` | `Flask/tasks/scheduled_tasks.py:7171` | Calcule l'analyse game theory pour tous les scenarios. |
| `Flask.tasks.scheduled_tasks.compute_market_fear_greed` | `Flask/tasks/scheduled_tasks.py:273` | Fear & Greed composite marché (actions) — calculé depuis les données déjà en cache Redis. |
| `Flask.tasks.scheduled_tasks.compute_stress_index` | `Flask/tasks/scheduled_tasks.py:2915` | Calcule le Stress Index composite (4×/jour). Lit Redis, écrit Redis. |
| `Flask.tasks.scheduled_tasks.compute_trade_alerts` | `Flask/tasks/scheduled_tasks.py:2780` | Alertes commerciales calibrées et croissance des importations de l'UE (audit du 14/10/2026, A06). |
| `Flask.tasks.scheduled_tasks.evaluate_omega_hit_rate_task` | `Flask/tasks/scheduled_tasks.py:1944` | Evalue le hit rate des alertes ESCALATING (1x/jour 6h00). |
| `Flask.tasks.scheduled_tasks.fetch_cloud_cover_grid` | `Flask/tasks/scheduled_tasks.py:862` | Pré-calcule grille couverture nuageuse mondiale → Redis map:clouds:grid (TTL 1h, ~12KB) |
| `Flask.tasks.scheduled_tasks.fetch_conflicts_snapshot` | `Flask/tasks/scheduled_tasks.py:491` | Met à jour UNIQUEMENT la couche ACLED dans map:conflicts:geojson. |
| `Flask.tasks.scheduled_tasks.fetch_earthquakes_snapshot` | `Flask/tasks/scheduled_tasks.py:585` | Pré-calcule séismes USGS → Redis map:earthquakes:geojson (TTL 30 min) |
| `Flask.tasks.scheduled_tasks.fetch_fear_greed_index` | `Flask/tasks/scheduled_tasks.py:212` | Fear & Greed Index (alternative.me) — sentiment marché crypto. |
| `Flask.tasks.scheduled_tasks.fetch_firms_snapshot` | `Flask/tasks/scheduled_tasks.py:692` | Feux actifs NASA FIRMS (VIIRS NOAA-20 et NOAA-21, 24 dernières heures glissantes) agrégés en grille de 0,5° |
| `Flask.tasks.scheduled_tasks.fetch_market_anomalies_snapshot` | `Flask/tasks/scheduled_tasks.py:619` | Pré-calcule anomalies de prix matières premières → Redis map:market_anomalies:geojson (TTL 2h) |
| `Flask.tasks.scheduled_tasks.fetch_rss_auto` | `Flask/tasks/scheduled_tasks.py:1117` | Collecte automatique flux RSS (toutes les 2h) |
| `Flask.tasks.scheduled_tasks.fetch_safecast_snapshot` | `Flask/tasks/scheduled_tasks.py:776` | Pré-calcule mesures radiologiques Safecast → Redis map:safecast:geojson (TTL 1h) |
| `Flask.tasks.scheduled_tasks.fetch_social_auto` | `Flask/tasks/scheduled_tasks.py:1398` | Collecte automatique réseaux sociaux (toutes les 2h) — délègue à social_tasks |
| `Flask.tasks.scheduled_tasks.fetch_weather_stations_snapshot` | `Flask/tasks/scheduled_tasks.py:904` | Pré-calcule météo capitales → Redis map:weather:stations (TTL 35min) |
| `Flask.tasks.scheduled_tasks.fetch_who_snapshot` | `Flask/tasks/scheduled_tasks.py:757` | Pré-calcule alertes OMS/WHO → Redis map:who:geojson (TTL 2h) |
| `Flask.tasks.scheduled_tasks.fetch_wind_grid_snapshot` | `Flask/tasks/scheduled_tasks.py:795` | Pré-calcule grille vent mondiale U/V → Redis map:wind:grid |
| `Flask.tasks.scheduled_tasks.generate_flux_alerts` | `Flask/tasks/scheduled_tasks.py:2035` | Génération alertes Flux Stratégiques (2x/jour 8h15+20h15, après GDELT signals) |
| `Flask.tasks.scheduled_tasks.health_check` | `Flask/tasks/scheduled_tasks.py:3394` | Vérification santé système (toutes les 6h) |
| `Flask.tasks.scheduled_tasks.herodote_enrich_and_ingest` | `Flask/tasks/scheduled_tasks.py:4349` | Enrichissement Herodote.net : scrape dossiers → articles → ingestion. |
| `Flask.tasks.scheduled_tasks.imf_elibrary_enrich` | `Flask/tasks/scheduled_tasks.py:4256` | Enrichissement IMF eLibrary : MAJ catalogue Excel → score → download PDFs → ingestion. |
| `Flask.tasks.scheduled_tasks.lightning_snapshot` | `Flask/tasks/scheduled_tasks.py:3700` | Garde le WebSocket Blitzortung ouvert dans un seul processus du worker, toutes les 10 min. Comme pour l'AIS |
| `Flask.tasks.scheduled_tasks.nber_enrich_and_ingest` | `Flask/tasks/scheduled_tasks.py:4167` | Enrichissement continu NBER : recherche → download PDF → ingestion. |
| `Flask.tasks.scheduled_tasks.omega_archiviste_deep_search` | `Flask/tasks/scheduled_tasks.py:1967` | III-3 externe : Recherche de précédents historiques via 7 APIs Archiviste. |
| `Flask.tasks.scheduled_tasks.omega_sweep` | `Flask/tasks/scheduled_tasks.py:1682` | Omega Engine sweep (toutes les 15 min) |
| `Flask.tasks.scheduled_tasks.opensky_snapshot` | `Flask/tasks/scheduled_tasks.py:3956` | Snapshote le trafic aérien OpenSky dans Redis (toutes les 10 min). |
| `Flask.tasks.scheduled_tasks.persee_enrich_and_ingest` | `Flask/tasks/scheduled_tasks.py:4491` | Enrichissement Persee.fr : OAI-PMH -> scrape texte -> ingestion. |
| `Flask.tasks.scheduled_tasks.precompute_akshare_carry_trade` | `Flask/tasks/scheduled_tasks.py:3051` | Pré-calcule les données inter-bourse pour analyse carry trade (Quant_Lab). |
| `Flask.tasks.scheduled_tasks.precompute_akshare_strategic` | `Flask/tasks/scheduled_tasks.py:2995` | Pré-calcule terres rares + matériaux stratégiques via AKShare futures. |
| `Flask.tasks.scheduled_tasks.precompute_akshare_strategic_indices` | `Flask/tasks/scheduled_tasks.py:3102` | Pré-calcule les indices stratégiques (3 tiers) pour RAG/OMEGA/Investo. |
| `Flask.tasks.scheduled_tasks.precompute_archiviste_contexts` | `Flask/tasks/scheduled_tasks.py:4705` | Pré-calcule les contextes temporels pour les sujets les plus actifs. |
| `Flask.tasks.scheduled_tasks.precompute_bond_signals` | `Flask/tasks/scheduled_tasks.py:4983` | Collecte rendements obligataires (yFinance + FRED) et génère les signaux. |
| `Flask.tasks.scheduled_tasks.precompute_breadth` | `Flask/tasks/scheduled_tasks.py:6743` | Collecte indices cap-weighted vs equal-weight et genere signaux breadth. |
| `Flask.tasks.scheduled_tasks.precompute_carry_trade` | `Flask/tasks/scheduled_tasks.py:5302` | Collecte differentiels de taux, forex, indices et genere signaux carry trade. |
| `Flask.tasks.scheduled_tasks.precompute_cascade_index` | `Flask/tasks/scheduled_tasks.py:5571` | Collecte ETF, spreads, correlations et genere le Crisis Cascade Index. |
| `Flask.tasks.scheduled_tasks.precompute_concentration` | `Flask/tasks/scheduled_tasks.py:6975` | Slickcharts scrape (S&P 500/Nasdaq 100), calcule HHI/dominance, stocke Redis. |
| `Flask.tasks.scheduled_tasks.precompute_correlations` | `Flask/tasks/scheduled_tasks.py:5866` | Calcule matrice de correlations rolling 21j, regime, anomalies, agro. |
| `Flask.tasks.scheduled_tasks.precompute_crypto_prices` | `Flask/tasks/scheduled_tasks.py:4900` | Récupère prix crypto via CoinGecko et stocke dans Redis. |
| `Flask.tasks.scheduled_tasks.precompute_flux_akshare` | `Flask/tasks/scheduled_tasks.py:2951` | Pré-calcule AKShare (summary, main-indices, futures:all). |
| `Flask.tasks.scheduled_tasks.precompute_flux_gdelt_signals` | `Flask/tasks/scheduled_tasks.py:3321` | Pré-calcul des signaux GDELT par matériau stratégique (2×/jour : 8h et 20h). |
| `Flask.tasks.scheduled_tasks.precompute_flux_macro` | `Flask/tasks/scheduled_tasks.py:2226` | Pré-calcule les 4 endpoints FRED agrégés (snapshot, risk, trade, commodities). |
| `Flask.tasks.scheduled_tasks.precompute_flux_prices` | `Flask/tasks/scheduled_tasks.py:2112` | Pré-calcule les prix YFinance (all-indices, all-materials) et Alpha Vantage |
| `Flask.tasks.scheduled_tasks.precompute_flux_risk` | `Flask/tasks/scheduled_tasks.py:3209` | Pré-calcul des scores de risque pour tous les matériaux stratégiques. |
| `Flask.tasks.scheduled_tasks.precompute_flux_trade` | `Flask/tasks/scheduled_tasks.py:2708` | Pré-calcule les données COMTRADE pour les 6 matériaux prioritaires. |
| `Flask.tasks.scheduled_tasks.precompute_fred_bankrate` | `Flask/tasks/scheduled_tasks.py:2419` | Pré-calcule les séries FRED Bankrate Monitor + coûts travail + dette. |
| `Flask.tasks.scheduled_tasks.precompute_fred_real_rates` | `Flask/tasks/scheduled_tasks.py:2518` | Pre-calcule taux reels TIPS, breakeven inflation et politique FED (bilan, reverse repo, SOFR, term premium). |
| `Flask.tasks.scheduled_tasks.precompute_fred_sovereign_bonds` | `Flask/tasks/scheduled_tasks.py:2560` | Collecte rendements souverains G7 + taux carry via FRED. |
| `Flask.tasks.scheduled_tasks.precompute_fred_us_macro` | `Flask/tasks/scheduled_tasks.py:2471` | Pré-calcule les séries FRED US macro : CPI components, consumer, manufacturing, credit, TIC, housing, energy. |
| `Flask.tasks.scheduled_tasks.precompute_hhi_temporal` | `Flask/tasks/scheduled_tasks.py:2814` | Pré-calcule l'évolution HHI 2018→2023 pour les matériaux prioritaires. |
| `Flask.tasks.scheduled_tasks.precompute_imf_bis` | `Flask/tasks/scheduled_tasks.py:2596` | Pré-calcule WEO+IFS (IMF) + credit gap/REER/immobilier/credit (BIS). |
| `Flask.tasks.scheduled_tasks.precompute_logistics_stress` | `Flask/tasks/scheduled_tasks.py:6465` | Calcule le Logistics Stress Index — primes maritime proxy, FX corridors, |
| `Flask.tasks.scheduled_tasks.precompute_market_movers` | `Flask/tasks/scheduled_tasks.py:2362` | Trie les indices/commodités en cache par variation et volume → gainers/losers/active. |
| `Flask.tasks.scheduled_tasks.precompute_market_regime` | `Flask/tasks/scheduled_tasks.py:6172` | Synthetise CPI/CCI/Correlations/VIX/F&G en un regime de marche unifie. |
| `Flask.tasks.scheduled_tasks.precompute_narrative_patterns` | `Flask/tasks/scheduled_tasks.py:4125` | Pré-calcul des patterns narratifs transnationaux. |
| `Flask.tasks.scheduled_tasks.precompute_price_history` | `Flask/tasks/scheduled_tasks.py:5229` | Stocke 30 jours d'historique de prix pour les principaux tickers (graphiques). |
| `Flask.tasks.scheduled_tasks.precompute_real_cost_index` | `Flask/tasks/scheduled_tasks.py:7351` | Calcule l'Indice du Coût Réel — inflation réelle vs officielle. |
| `Flask.tasks.scheduled_tasks.precompute_refuge_flow` | `Flask/tasks/scheduled_tasks.py:6844` | Collecte refuges (USD, Or, CHF) vs equity et genere signaux flight-to-safety. |
| `Flask.tasks.scheduled_tasks.precompute_rss_logistics` | `Flask/tasks/scheduled_tasks.py:6660` | Scanne les articles RSS récents pour détecter les signaux de perturbation |
| `Flask.tasks.scheduled_tasks.precompute_technical_analysis` | `Flask/tasks/scheduled_tasks.py:7733` | Analyse technique de tous les actifs du registre du Trade-Bot, calculée sur l'archive des prix → Redis ta:summary. |
| `Flask.tasks.scheduled_tasks.precompute_ticker_band` | `Flask/tasks/scheduled_tasks.py:2279` | Assemble le bandeau ticker à partir des données d'indices déjà en cache. |
| `Flask.tasks.scheduled_tasks.promote_omega_correlations` | `Flask/tasks/scheduled_tasks.py:7772` | Promeut les correlations OMEGA stables en chaines causales Archiviste. |
| `Flask.tasks.scheduled_tasks.reanalyze_themes_batch` | `Flask/tasks/scheduled_tasks.py:4067` | Ré-analyse thématique de tous les articles par batches auto-chaînés. |
| `Flask.tasks.scheduled_tasks.recalibrate_omega_thresholds_task` | `Flask/tasks/scheduled_tasks.py:1998` | III-4 : Recalibre les seuils OMEGA à partir du hit rate (1x/jour après hit rate). |
| `Flask.tasks.scheduled_tasks.refresh_fund_holdings` | `Flask/tasks/scheduled_tasks.py:7063` | Positions réelles des fonds de matériaux (addendum 95) et des ETF qui répliquent cinq indices (addendum 97) : |
| `Flask.tasks.scheduled_tasks.refresh_game_theory_conflicts` | `Flask/tasks/scheduled_tasks.py:7119` | Conflits UCDP de la théorie des jeux (addendum 89) : belligérants (ACD annuel, événements « candidate » de l'année), |
| `Flask.tasks.scheduled_tasks.refresh_social_fragility` | `Flask/tasks/scheduled_tasks.py:7103` | Fragilité sociale (addenda 93 et 94) : état du jour de la France, de l'Allemagne et des États-Unis (séries |
| `Flask.tasks.scheduled_tasks.refresh_travel_advisories` | `Flask/tasks/scheduled_tasks.py:7309` | Relevé quotidien des avis aux voyageurs officiels (US, CA, GB, DE, NL, puis JP, NZ, CN, FR au lot 6b-3) : agrégat par |
| `Flask.tasks.scheduled_tasks.refresh_un_votes` | `Flask/tasks/scheduled_tasks.py:7271` | Rafraîchit les scores de concordance UNGA et met à jour le graphe d'alliances. |
| `Flask.tasks.scheduled_tasks.repair_article_dates` | `Flask/tasks/scheduled_tasks.py:1363` | Filet de sécurité des horodatages : remet à la date d'ingestion les articles ET les |
| `Flask.tasks.scheduled_tasks.repair_misattributed_themes` | `Flask/tasks/scheduled_tasks.py:1340` | Remet d'équerre les étiquettes de thèmes posées sur de mauvais articles par le bug |
| `Flask.tasks.scheduled_tasks.resonance_compute` | `Flask/tasks/scheduled_tasks.py:4865` | Snapshot séries temporelles + calcul corrélations RESONATES_WITH. |
| `Flask.tasks.scheduled_tasks.rss_feed_housekeeping` | `Flask/tasks/scheduled_tasks.py:1162` | Entretien quotidien des flux RSS (voir Flask/rss_health.py) : date du dernier article par flux, sonde |
| `Flask.tasks.scheduled_tasks.rss_feed_probe` | `Flask/tasks/scheduled_tasks.py:1197` | Sonde tous les flux actifs en parallèle et dit lesquels échouent, et pourquoi. **Lecture seule par défaut** |
| `Flask.tasks.scheduled_tasks.scan_port_occupancy` | `Flask/tasks/scheduled_tasks.py:6310` | Scan quotidien des ports stratégiques via Sentinel-2 CDSE. |
| `Flask.tasks.scheduled_tasks.tag_recent_articles_themes` | `Flask/tasks/scheduled_tasks.py:1246` | Classe par thèmes les articles arrivés depuis le dernier passage (toutes les heures). |
| `Flask.tasks.scheduled_tasks.update_agricultural_data` | `Flask/tasks/scheduled_tasks.py:437` | Actualisation commodités agricoles (yFinance + Alpha Vantage fallback) — cache DB |
| `Flask.tasks.scheduled_tasks.update_asian_markets_data` | `Flask/tasks/scheduled_tasks.py:166` | Actualisation indices asiatiques — écrit dans la DB cache partagée |
| `Flask.tasks.scheduled_tasks.update_chinese_futures` | `Flask/tasks/scheduled_tasks.py:460` | Actualisation futures chinois (AkShare SHFE/DCE/CZCE) — cache DB |
| `Flask.tasks.scheduled_tasks.update_commodities_cache` | `Flask/tasks/scheduled_tasks.py:190` | Actualisation commodités — écrit dans la DB cache partagée |
| `Flask.tasks.scheduled_tasks.update_eurostat_data` | `Flask/tasks/scheduled_tasks.py:1082` | Actualisation données Eurostat EU dashboard (19h30) — 5 indicateurs × 8 pays |
| `Flask.tasks.scheduled_tasks.update_gdelt_conflicts` | `Flask/tasks/scheduled_tasks.py:3744` | Tâche GDELT conflits UNIFIÉE (*/30 min) — 1 seul appel API, 3 caches alimentés : |
| `Flask.tasks.scheduled_tasks.update_insee_data` | `Flask/tasks/scheduled_tasks.py:1064` | Actualisation données INSEE (19h00) |
| `Flask.tasks.scheduled_tasks.update_markets_data` | `Flask/tasks/scheduled_tasks.py:142` | Actualisation marchés financiers — écrit dans la DB cache partagée (gunicorn) |
| `Flask.tasks.sdr_tasks.channel_calibration_scan` | `Flask/tasks/sdr_tasks.py:2450` | Radar ionosphérique opportuniste — Phase 4 (*/30 min, offset :05). |
| `Flask.tasks.sdr_tasks.fetch_radiation_monitors` | `Flask/tasks/sdr_tasks.py:4443` | Phase 5G — NGRM + ICARE-NG² + GK2A radiation flux (*/30 min). |
| `Flask.tasks.sdr_tasks.fetch_space_weather` | `Flask/tasks/sdr_tasks.py:3854` | Phase 5E — Ingestion météo spatiale (*/15 min). |
| `Flask.tasks.sdr_tasks.fft_daily_summary` | `Flask/tasks/sdr_tasks.py:2422` | Résumé journalier FFT → injection RAG (23h50 UTC). |
| `Flask.tasks.sdr_tasks.fft_spectrum_scan` | `Flask/tasks/sdr_tasks.py:1980` | Cycle de scan FFT spectral (*/10 min) : |
| `Flask.tasks.sdr_tasks.sdr_daily_station_recheck` | `Flask/tasks/sdr_tasks.py:4483` | Recheck quotidien des stations marquees 'stale'. |
| `Flask.tasks.strategic_deps_tasks.precompute_price_enrichment` | `Flask/tasks/strategic_deps_tasks.py:224` | Fetch prix temps reel via yfinance pour les 21 materiaux (ETF proxies). |
| `Flask.tasks.strategic_deps_tasks.precompute_vulnerability_scores` | `Flask/tasks/strategic_deps_tasks.py:52` | Pre-calcule les scores de vulnerabilite pour les 21 materiaux |
| `Flask.tasks.strategic_deps_tasks.snapshot_vulnerability_scores` | `Flask/tasks/strategic_deps_tasks.py:183` | Journal des révisions des scores de vulnérabilité. |
| `Flask.tasks.ticker_tasks.bootstrap_ticker_history` | `Flask/tasks/ticker_tasks.py:16` | Bootstrap un ticker : 1 an d'historique OHLC en PG + prix courant en Redis. |
| `Flask.tasks.ticker_tasks.classify_unclassified_tickers` | `Flask/tasks/ticker_tasks.py:148` | Classe (yFinance .info) les tickers du registre sans secteur, ou en 'other' |
| `Flask.tasks.ticker_tasks.refresh_sec_catalogue` | `Flask/tasks/ticker_tasks.py:419` | Met à jour le catalogue des tickers de la SEC (recherche de l'Investo-Meter et de l'Explorateur) : un ticker |
| `Flask.tasks.ticker_tasks.refresh_watched_tickers` | `Flask/tasks/ticker_tasks.py:314` | Rafraichit les prix des tickers actifs du registre (hors batch yFinance). |
| `Flask.tasks.yolo_tasks.refresh_cdse_token` | `Flask/tasks/yolo_tasks.py:55` | Renouvelle le token OAuth2 CDSE Copernicus et le stocke dans Redis. |
| `Flask.tasks.yolo_tasks.yolo_compare` | `Flask/tasks/yolo_tasks.py:317` | Compare deux détections temporelles pour une zone. |
| `Flask.tasks.yolo_tasks.yolo_detect` | `Flask/tasks/yolo_tasks.py:191` | Détection YOLO sur tuiles XYZ — exécutée dans le worker Celery. |
| `Flask.tasks.yolo_tasks.yolo_detect_sentinel2` | `Flask/tasks/yolo_tasks.py:267` | Détection YOLO sur image Sentinel-2 réelle (Copernicus CDSE). |
| `geopol.archive.archive_volatile_series` | `Flask/tasks/archive_tasks.py:16` | Copie vers PostgreSQL (`series_archive`) les séries qui expirent : historiques Redis (90 points, 7 jours de durée de |
| `geopol.archive.record_daily_prices` | `Flask/tasks/archive_tasks.py:37` | Séances quotidiennes (ouverture, haut, bas, clôture, clôture ajustée, volume) de l'univers déclaré, inscrites dans |
| `geopol.auth.check_alerts` | `Flask/tasks/auth_tasks.py:68` | Vérifie et dispatche les alertes utilisateur. |
| `geopol.auth.check_economic_price_alerts` | `Flask/tasks/auth_tasks.py:137` | Évalue les alertes économiques (table economic_alerts) sur les valeurs pré-calculées dans Redis |
| `geopol.auth.daily_report` | `Flask/tasks/auth_tasks.py:21` | Envoie aux abonnés (`sub_weekly`) le rapport « Économique et stratégique » du tableau de bord. |
| `geopol.economic.agri_flows` | `Flask/tasks/agri_flows_tasks.py:26` | Environ huit appels COMTRADE (lots de 20 pays, chaque pays lu une fois), sous le gouverneur de quotas et en |
| `geopol.economic.agri_inputs` | `Flask/tasks/agri_inputs_tasks.py:16` | Pink Sheet de la Banque mondiale, IPAMPA de l'INSEE, prix agridata de l'UE, dépendance et intensité en engrais |
| `geopol.economic.eu_act_read` | `Flask/tasks/trade_measures_tasks.py:93` | Lecture à la demande d'un acte (« 2026/1455 ») : extraction, dépôt et index. |
| `geopol.economic.eu_measures_refresh` | `Flask/tasks/eu_measures_tasks.py:104` | Recalcule les statuts (48 heures de relecture), les poids et les rendez-vous ; publie la clé. |
| `geopol.economic.trade_measures_watch` | `Flask/tasks/trade_measures_tasks.py:104` | Deux pages d'actualités ; un échec garde la liste précédente, datée, et le dit. |
| `geopol.editorial.generate_note` | `Flask/tasks/editorial_tasks.py:434` | Génère une Note de la Rédaction automatique : chaîne « light » de llm_routes (Gemma 4, puis 3.1-flash-lite plafonné, |
| `geopol.energy.compute_esi` | `Flask/tasks/energy_tasks.py:172` | Calcule l'ESI pour les pays G7+Russie depuis les donnees OWID en cache. |
| `geopol.energy.fetch_eurostat_energy` | `Flask/tasks/energy_tasks.py:412` | Recupere la balance energetique UE depuis Eurostat nrg_bal_c. |
| `geopol.energy.fetch_odre_extended` | `Flask/tasks/energy_tasks.py:607` | Recupere les datasets ODRE complementaires (gaz, regional, biomethane). |
| `geopol.energy.fetch_odre_national` | `Flask/tasks/energy_tasks.py:292` | Telecharge les 48 dernieres heures d'eco2mix national. |
| `geopol.energy.fetch_owid` | `Flask/tasks/energy_tasks.py:63` | Telecharge le CSV OWID Energy, parse et stocke dans Redis. |
| `geopol.env.compute_signals` | `Flask/tasks/environmental_tasks.py:228` | Analyse les summaries et genere des signaux OMEGA. |
| `geopol.env.fetch_airquality` | `Flask/tasks/environmental_tasks.py:99` | Recupere les donnees qualite de l'air. |
| `geopol.env.fetch_ocean` | `Flask/tasks/environmental_tasks.py:141` | Recupere les donnees oceaniques (bouees NDBC). |
| `geopol.env.fetch_snow` | `Flask/tasks/environmental_tasks.py:188` | Recupere les donnees manteau neigeux (SNOTEL). |
| `geopol.env.fetch_water` | `Flask/tasks/environmental_tasks.py:57` | Recupere les donnees hydrologiques et stocke dans Redis. |
| `geopol.game_theory.bilateral_trade` | `Flask/tasks/bilateral_trade_tasks.py:27` | Deux appels COMTRADE par paire (totaux sur dix ans, puis chapitres des secteurs sur deux ans), sous le |
| `geopol.hf.ingest_datasets` | `Flask/tasks/hf_dataset_tasks.py:79` | Ingere les datasets HuggingFace dans document_content. |
| `geopol.investo.generate_daily_report` | `Flask/tasks/investo_tasks.py:319` | Pre-genere un briefing global quotidien (FR) pour l'historique. |
| `geopol.investo.precompute_board` | `Flask/tasks/investo_tasks.py:38` | Pre-calcule toutes les donnees du Board et les met en cache Redis. |
| `geopol.investo.precompute_conflict_index` | `Flask/tasks/investo_tasks.py:502` | Indice de conflit par pays (ACLED, UCDP/PRIO, Banque mondiale WGI), 1x/jour avant |
| `geopol.investo.precompute_facteur_z` | `Flask/tasks/investo_tasks.py:103` | Pre-calcule le Facteur Z (dissonance RSS/Social par secteur). |
| `geopol.investo.precompute_history` | `Flask/tasks/investo_tasks.py:227` | Pre-calcule l'historique de prix 3 mois pour chaque actif. |
| `geopol.investo.precompute_insight` | `Flask/tasks/investo_tasks.py:290` | Pre-genere l'insight IA quotidien via LLM (cache Redis 6h). |
| `geopol.investo.precompute_macro_pulse` | `Flask/tasks/investo_tasks.py:156` | Pre-calcule les indicateurs Macro Pulse (FRED + yFinance + Fear&Greed). |
| `geopol.investo.precompute_macro_sources` | `Flask/tasks/investo_tasks.py:341` | Pre-cache FMI WEO + BIS pour Investo-Meter. |
| `geopol.investo.precompute_sector_intel` | `Flask/tasks/investo_tasks.py:205` | Pre-calcule le sentiment sectoriel + signaux emergents. |
| `geopol.investo.precompute_sectors` | `Flask/tasks/investo_tasks.py:176` | Pre-calcule les fiches secteur (tous les secteurs de SECTORS). |
| `geopol.investo.prehydrate_caches` | `Flask/tasks/investo_tasks.py:400` | Pre-hydrate les caches lents pour ameliorer la reactivite UI. |
| `geopol.investo.snapshot_risk_daily` | `Flask/tasks/investo_tasks.py:484` | Stocke un snapshot quotidien du risk index moyen. |
| `geopol.maslow.compute_gdelt_macro_bridge` | `Flask/tasks/maslow_tasks.py:391` | Bridge GDELT macro : publie `flux:macro:gdelt:risk` (ton moyen, ton par pays, score de risque moyen des matériaux). |
| `geopol.maslow.compute_pyramid` | `Flask/tasks/maslow_tasks.py:128` | Tache quotidienne : calcule les 5 niveaux Maslow + ciseau + cascade. |
| `geopol.maslow.compute_rss_cohesion_bridge` | `Flask/tasks/maslow_tasks.py:452` | Bridge cohesion RSS : ratio keywords solidarite vs conflit dans social_posts. |
| `geopol.maslow.compute_social_bridge` | `Flask/tasks/maslow_tasks.py:285` | Bridge sentiment social : agrege sentiment_score depuis social_posts (SQLite). |
| `geopol.maslow.compute_social_bridge_us` | `Flask/tasks/maslow_tasks.py:337` | Bridge sentiment social US : agrege sentiment depuis Reddit, Bluesky, Gab, YouTube. |
| `geopol.maslow.fetch_dares_chomage` | `Flask/tasks/maslow_tasks.py:534` | Fetch chomage national cat. ABC depuis DARES Open Data. |
| `geopol.maslow.fetch_dvf_affordability` | `Flask/tasks/maslow_tasks.py:591` | Fetch accessibilite immobiliere depuis DVF Cerema (graceful si 403). |
| `geopol.maslow.fetch_melodi_etat_civil` | `Flask/tasks/maslow_tasks.py:561` | Fetch nuptialite + natalite depuis INSEE Melodi (fallback valeurs 2023). |
| `geopol.politico.aggregate_daily` | `Flask/tasks/politico_tasks.py:58` | Recalcule les agregats quotidiens (30j) + composite scores. |
| `geopol.politico.recalc_scope` | `Flask/tasks/politico_tasks.py:95` | Recalcule le scope NAT/INT des mentions existantes + re-agregation. |
| `geopol.politico.retroanalyze` | `Flask/tasks/politico_tasks.py:115` | Retro-analyse complete (tous les articles, sans filtre date). A lancer manuellement. |
| `geopol.politico.scan_mentions` | `Flask/tasks/politico_tasks.py:38` | Scan incrementiel des articles + posts sociaux (depuis 48h). |
| `geopol.politico.scrape_wikipedia` | `Flask/tasks/politico_tasks.py:75` | Scrape Wikipedia pour toutes les personnalites (photos + resumes). A lancer manuellement. |
| `geopol.politico.snapshot_to_redis` | `Flask/tasks/politico_tasks.py:136` | Pousse un résumé PM (top personnalités par pays, 7j) dans Redis pour le RAG. |
| `geopol.politico.social_all_countries` | `Flask/tasks/politico_tasks.py:296` | Lance la collecte PM séquentielle pour tous les pays. |
| `geopol.politico.social_country` | `Flask/tasks/politico_tasks.py:274` | Collecte sociale exhaustive pour toutes les personnalités d'un pays. |
| `geopol.rag.dedupe_indexes` | `Flask/tasks/rag_tasks.py:210` | Retire une fois pour toutes les morceaux identiques des index existants, sans revectoriser. |
| `geopol.rag.reindex_domains` | `Flask/tasks/rag_tasks.py:57` | Réindexe un ou plusieurs domaines FAISS. |
| `geopol.rag.reindex_full` | `Flask/tasks/rag_tasks.py:172` | Tâche Beat (dimanche 4h) : reconstruction complète, un domaine par tâche, petits domaines d'abord (FULL_ORDER). |
| `geopol.rag.reindex_incremental` | `Flask/tasks/rag_tasks.py:95` | Tâche Beat (*/30 min) : réindexation incrémentale — 1 domaine par cycle en rotation. |
| `geopol.rag.reindex_one_domain` | `Flask/tasks/rag_tasks.py:188` | Reconstruction complète d'un domaine. Une erreur est dite et rendue, sans arrêter la chaîne. |
| `geopol.refining.compute_crack_spread` | `Flask/tasks/refining_tasks.py:125` | Calcule le crack spread 3-2-1 WTI et Brent, stocke dans Redis. |
| `geopol.refining.scrape_refineries` | `Flask/tasks/refining_tasks.py:283` | Scrape la liste mondiale des raffineries et cherche des evenements RSS. |
| `geopol.relations.collect_gdelt` | `Flask/tasks/relations_tasks.py:36` | Relations bilatérales : lit les fichiers d'événements ouverts de GDELT (15 minutes), recalcule le jour courant et |
| `geopol.relations.collect_state_measures` | `Flask/tasks/relations_tasks.py:16` | Relève les mesures d'État (Federal Register, OFAC, carte des sanctions UE, listes UK et Canada). |
| `geopol.relations.collect_un_security_council` | `Flask/tasks/relations_tasks.py:93` | Conseil de sécurité de l'ONU : lit les résolutions (`S/RES/<n>(<année>)`) puis les comptes rendus de séance |
| `geopol.relations.gdelt_backfill` | `Flask/tasks/relations_tasks.py:73` | Rattrapage accéléré de GDELT (jours manquants de la fenêtre, 25 minutes au plus par exécution). Se relance |
| `geopol.sec_13f_ingest` | `Flask/tasks/sec_13f_tasks.py:114` | Parse 13F TSV files from disk and populate Redis indexes. |
| `geopol.social.analyze_sentiment_batch` | `Flask/tasks/social_tasks.py:72` | Ré-analyse en batch les posts dont le sentiment est 'neutral' avec score=0.0. |
| `geopol.social.compute_facteur_z` | `Flask/tasks/social_tasks.py:450` | Calcule le Facteur Z (divergence RSS vs social) sur les dernières 24h. |
| `geopol.social.fetch_and_analyze` | `Flask/tasks/social_tasks.py:373` | Phase 1 : Collecte les posts sociaux récents et les sauvegarde (tous en neutral), **source par source** dès |
| `geopol.social.reanalyze_articles_sentiment` | `Flask/tasks/social_tasks.py:273` | Ré-analyse le sentiment des articles RSS stockés avec neutral/0.0 (model=deferred). |
| `geopol.social.reanalyze_neutral_loop` | `Flask/tasks/social_tasks.py:146` | Tâche auto-chaînée : traite les posts neutral/0.0 en boucle par batches. |
| `geopol.tradebot.build_trigger_context` | `Flask/tasks/tradebot_tasks.py:430` | Pipeline autonome complet pour un actif declencheur : |
| `geopol.tradebot.calibrate_confidence` | `Flask/tasks/tradebot_tasks.py:1506` | Calcule le win rate par bracket de confiance. |
| `geopol.tradebot.compute_inertia` | `Flask/tasks/tradebot_v2_tasks.py:364` | v2.2 A1 : inertie mesurée de chaque actif suivi, couplage aux niveaux de l'organisation (Mintzberg) et sens des flux |
| `geopol.tradebot.daily_snapshot` | `Flask/tasks/tradebot_tasks.py:1412` | Consolidation quotidienne : resume les scans + decisions du jour |
| `geopol.tradebot.mark_to_market` | `Flask/tasks/tradebot_tasks.py:1254` | Phase E : re-evalue toutes les positions ouvertes toutes les 30min. |
| `geopol.tradebot.market_wave` | `Flask/tasks/tradebot_v2_tasks.py:385` | Vague de marché (S&P 500 et ACWI, moyenne de 200 séances, market_wave.py), publiée en observation |
| `geopol.tradebot.omega_bulletin` | `Flask/tasks/tradebot_v2_tasks.py:407` | S2 : bulletin d'OMEGA. Chaque appreciation directionnelle archivee est notee a l'horizon de l'actif (protocole fixe |
| `geopol.tradebot.periodic_scan` | `Flask/tasks/tradebot_tasks.py:278` | Scan periodique des signaux Trade-Bot. |
| `geopol.tradebot.record_recommendation` | `Flask/tasks/tradebot_tasks.py:686` | Enregistre une recommandation LLM dans PostgreSQL. |
| `geopol.tradebot.sector_step` | `Flask/tasks/tradebot_sector_tasks.py:191` |  |
| `geopol.tradebot.v2_decide` | `Flask/tasks/tradebot_v2_tasks.py:313` |  |
| `geopol.tradebot.v2_manage_positions` | `Flask/tasks/tradebot_v2_tasks.py:349` |  |
| `geopol.tradebot.validate_outcomes` | `Flask/tasks/tradebot_tasks.py:1015` | Phase V-1 : evalue les decisions Trade-Bot arrivees a leur horizon. |
| `geopol.weak_signals.record_and_detect` | `Flask/tasks/weak_signals_tasks.py:16` | Enregistre les observations du jour (archive longue durée, Facteur Z, secteurs Investo, nœuds OMEGA) puis lit chaque série |
| `tasks.ia.generate_report` | `Flask/tasks/ia_tasks.py:243` | Génère un rapport IA de manière asynchrone. |
| `tasks.ia.translate_report` | `Flask/tasks/translation_tasks.py:147` | Traduit le dernier rapport d'un domaine vers la langue cible. |
| `tasks.oracle.lora_calibrate` | `Flask/tasks/lora_tasks.py:26` | P5 — Lance l'entraînement du modèle de calibration Oracle. |
| `tasks.oracle.run_pipeline` | `Flask/tasks/oracle_tasks.py:50` | Pipeline complet Oracle Prospective. |
| `tasks.oracle.validate_forecasts` | `Flask/tasks/oracle_tasks.py:279` | P4 — Valide les prévisions dont l'horizon est échu. |
| `tasks.security.download_opensanctions_bulk` | `Flask/tasks/security_tasks.py:263` | Telecharge les datasets bulk OpenSanctions sur disque (mensuel). |
| `tasks.security.refresh_abuse_ch` | `Flask/tasks/security_tasks.py:1231` | Pre-calcule la vue consolidee abuse.ch (malware + IOCs + URLs). |
| `tasks.security.refresh_acled_data` | `Flask/tasks/security_tasks.py:850` | Pré-calcule les données ACLED/UCDP (recent + summary) → Redis cross-workers. |
| `tasks.security.refresh_apt_threats` | `Flask/tasks/security_tasks.py:409` | Pré-calcule les données APT — base MITRE ATT&CK enrichie OTX pulses + RSS. |
| `tasks.security.refresh_corruption` | `Flask/tasks/security_tasks.py:285` | Pré-calcule les données de corruption CPI/World Bank |
| `tasks.security.refresh_crime_interpol` | `Flask/tasks/security_tasks.py:224` | Pré-calcule les données Crime organisé + Interpol Red Notices (bulk OpenSanctions) |
| `tasks.security.refresh_cve_threats` | `Flask/tasks/security_tasks.py:650` | Pré-calcule les vulnérabilités CVE (CISA KEV + NVD) → Redis cross-workers. |
| `tasks.security.refresh_death_stats` | `Flask/tasks/security_tasks.py:545` | Pré-calcule les compteurs de décès (jour, semaine calendaire, mois calendaire) |
| `tasks.security.refresh_gdacs` | `Flask/tasks/security_tasks.py:1303` | Pre-calcule la vue GDACS (catastrophes naturelles mondiales). |
| `tasks.security.refresh_gdelt_recent_news` | `Flask/tasks/security_tasks.py:1000` | Rafraîchit la partie RSS de sec:gdelt:recent_news:48_30. |
| `tasks.security.refresh_icc_data` | `Flask/tasks/security_tasks.py:1265` | Pre-calcule la vue ICC/CPI (situations, mandats, fugitifs). |
| `tasks.security.refresh_local_conflicts` | `Flask/tasks/security_tasks.py:595` | Pré-calcule les conflits locaux (SpaCy NER RSS) → Redis cross-workers. |
| `tasks.security.refresh_ocha_data` | `Flask/tasks/security_tasks.py:772` | Pré-calcule toutes les sections OCHA/HDX → Redis sec:ocha:data (consolidated). |
| `tasks.security.refresh_otx_data` | `Flask/tasks/security_tasks.py:937` | Pré-calcule les données OTX AlienVault → Redis sec:otx:data (consolidated). |
| `tasks.security.refresh_sanctions` | `Flask/tasks/security_tasks.py:198` | Pré-calcule les données de sanctions OFAC/UE/ONU/DG Trésor |
| `tasks.security.refresh_widget_data` | `Flask/tasks/security_tasks.py:73` | Pré-calcule les données widget du dashboard Sécurité |
| `tasks.security.scan_cyber_rss` | `Flask/tasks/security_tasks.py:1083` | Scanne les articles RSS pour l'intelligence cyber (CVE, APT, malware). |
| `tasks.snapshot.build_homepage` | `Flask/tasks/snapshot_tasks.py:379` | Agrège TOUTES les données de la homepage en un seul JSON Redis. |
