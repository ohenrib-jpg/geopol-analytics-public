# Audit des données — Quant-Lab, économie, Flux stratégiques, matériaux stratégiques (16/10/2026)

Point de départ : le HHI COMTRADE fabriqué (« Monde » unique fournisseur) trouvé pendant T4. Question posée : le
défaut est-il isolé ou systémique ? Réponse : **systémique**. Les interpréteurs ont été assainis lors des lots FN-02 à
FN-07 (« None plutôt qu'une valeur neutre »), mais la tuyauterie en amont (tâches, collecteurs, replis, tables) fabrique
encore des valeurs, et aucune provenance ne voyage avec elles jusqu'au Trade-Bot.

## Grille

| Classe | Définition |
|---|---|
| **Mesuré** | Lu à une source, daté, avec son âge. |
| **Estimé** | Calculé faute de mesure, méthode et incertitude publiées (bornes). |
| **Statique** | Donnée de référence saisie (USGS, AIE…), datée et sourcée, présentée comme telle. |
| **Fictif** | Valeur fabriquée présentée comme une mesure : mauvaise source, zéro ou neutre de repli, parts inventées. |
| **Mal lu** | La valeur existe mais le lecteur la cherche au mauvais endroit. |
| **Périmé** | Année ou fenêtre figée dans le code. |

## 1. Flux stratégiques (`Flask/fluxStrategiques/`, `flux:risk:*`)

| # | Indicateur | Classe | Constat |
|---|---|---|---|
| F1 | Commerce, repli Eurostat | Fictif | `hybrid_connector.get_trade_by_product` interroge `ext_lt_intratrd` **sans filtre de produit** : un agrégat tous produits est rendu sous l'étiquette du matériau, `success: True`. Le second jeu (Comext `ds-045409`) lève une KeyError (`stk_flow` absent), avalée. |
| F2 | Production du cuivre | Fictif | `_guess_wb_indicator` : `COPPER → TX.VAL.MRCH.CD.WT` (exportations totales de marchandises). HHI « REAL_DATA » sans rapport avec le cuivre. |
| F3 | Production des 26 autres matériaux | Statique non signalé | Aucun indicateur de production déclaré : HHI = `supply_concentration_hhi` du catalogue, étiqueté `CATALOG_ESTIMATE` mais publié sans date ni source. |
| F4 | HHI des fournisseurs | Fictif | Avant T4 : 1,0 (« Monde » fournisseur unique, partenaire `0` entier). Depuis T4 : 0,0 (« parfaitement diversifié ») quand le détail par partenaire manque (`calculate_supplier_concentration`). |
| F5 | Dépendance commerciale | Fictif | Production toujours 0 ; formule brute I/(P+I−E) ; exportations > importations → « 100 % ». Surestimée partout. Depuis T4, un flux absent (`None`) fait échouer le calcul (erreur, pas valeur). |
| F6 | Risque géopolitique | Fictif | Parts de production fabriquées (`_get_production_shares` : √HHI au premier pays, reste uniforme) au lieu des parts réelles de `dependency_chains`. WGI réel. |
| F7 | Volatilité des prix | Estimé non signalé | Actions prises pour indicateurs approchés, parfois sans lien (hafnium → Cameco, scandium → Rio Tinto) ; plancher du catalogue qui écrase la mesure. |
| F8 | Presse (GDELT/RSS) | Fictif | Aucune source → 50 (« BASELINE ») compté dans le composite. |
| F9 | Provenance | Fictif | `data_source` absent du rapport → toujours `live_apis` dans `flux:risk:*` et la page. |
| F10 | Années | Périmé | Commerce `year=2023` par défaut ; HHI annuel figé sur 2018-2023. |
| F11 | Traçabilité | Défaut | `data_sources` écrasé par le ticker de prix (la trace Banque mondiale disparaît). |

Concordance des HHI saisis avec les parts du catalogue : 52 séries sur 56 à ±0,01 ; hors bornes : arsenic (mines),
antimoine (raffinage), praséodyme et vanadium (mines).

## 2. Matériaux stratégiques (module économique, `api_strategic_metals.py`)

| # | Indicateur | Classe | Constat |
|---|---|---|---|
| M1 | Chaînes de dépendance, parts, recyclage | Statique | Référence sourcée (USGS MCS 2025, CNRS 2025, AIE 2024), saisie dans le code, sans date de version publiée. Légitime si présentée comme telle. |
| M2 | Score de vulnérabilité | Statique + estimé | Formule fixe ; risque géopolitique tiré du type de goulot (0,85 / 0,70 / 0,50 / 0,30). |
| M3 | Historique de vulnérabilité | Fictif | Photographie quotidienne d'un calcul sur données fixes : moyennes 7/30/90 j et tendance qui ne peuvent pas bouger, présentées comme une série. |
| M4 | Prix | Estimé | Actions et ETF (yfinance) ; route honnête (« prix non encore calculés »). |

## 3. Quant-Lab (onglets) et clés lues par le Trade-Bot

| # | Onglet / clé | Classe | Constat | Contrat Trade-Bot |
|---|---|---|---|---|
| Q1 | LSI `economic:logistics_stress:*` | Mal lu | Lit `hhi`, `hhi_score`, `dependency_score` au premier niveau de `flux:risk:*` ; ils sont sous `indicators.concentration` et `indicators.trade_dependency`. Composantes toujours absentes (« — »). | oui |
| Q2 | Régime `economic:market_regime:signals` | Fictif | La tâche passe 0 au lieu de `None` (carry, cascade, corrélations, SPY, TLT, or, DXY, Brent, BTC) : le détecteur, honnête, ne voit jamais l'absence. | **critique** |
| Q3 | Cascade `economic:cascade_index:signals` | Fictif | `carry_cpi` absent → 0 ; écart de taux théorique par défaut 3,0. | **critique** |
| Q4 | Flux refuges, largeur de marché | Fictif partiel | Les composantes mesurées sont comptées (FN-04/05) mais le score inclut les 0 de repli. | **critique** (refuges), oui (largeur) |
| Q5 | Corrélations | Fictif mineur | Rendement absent → 0 dans la logique « risk-off » ; prix 0 affichés (affichage seul). | oui |
| Q6 | BED (obligations-actions) | Fictif partiel | Corrélation de référence −0,30 par défaut, rendements et VIX 0, HHI 0. | **critique** |
| Q7 | Énergie (ESI) | Affichage | Composite honnête (FN-06) ; composantes absentes affichées à 50. | oui |
| Q8 | Maslow | Estimé non signalé | Notes souveraines statiques ; indice alimentaire maison (moyenne blé-maïs-soja / 780) présenté comme base FAO. | — |
| Q9 | Carry trade, ICR, eau, concentration des indices | Mesuré | Sains (FN-02, FN-07 ; Banque mondiale ; Slickcharts). | — |

## 4. Investo-Meter et OMEGA

| # | Élément | Classe | Constat |
|---|---|---|---|
| I1 | `RISK_FALLBACK` | Statique non signalé | Servi sans marquage dans le classement sectoriel et l'exposition (marqué `fallback` seulement dans le score pays). |
| I2 | `HEATMAP_BASE` | Statique non signalé | Servi en repli sans marquage (A02 de l'audit du 14/10). |
| I3 | Macro du tableau | Fictif signalé | Valeurs de marché inventées avec statut (VIX 18,5 « Calme », courbe −0,42 « Inversée », HY 3,82 « Détendu ») ; marquées « [ESTIMATION] » mais ce sont des nombres arbitraires. |
| O1 | `omega_engine` régime | Fictif | Régime absent → score 50. |

## Portée

- **Trade-Bot (les deux moteurs)** : quatre des cinq clés critiques du contrat examinées portent des zéros ou neutres
  de repli (régime, cascade, refuges, BED ; le carry est sain) ; LSI, `flux:risk`, `flux:hhi:latest` portent des valeurs fausses ou absentes.
  Le contrat vérifie fraîcheur et type, pas la provenance des composantes.
- **OMEGA** : base de fragilité (largeur, refuges), graphes de chaînes de valeur (`flux:hhi:latest`).
- **Théorie des jeux** : scénario chinois (`flux:hhi_temporal`).

## Arbitrage : la méthode JRC dénature-t-elle l'intention du système ?

**Comme formule de décision, oui. Comme convention de mesure, non : elle la renforce.**

- La méthode JRC (liste européenne des matières premières critiques) produit un **verdict** : un score de risque
  d'approvisionnement à poids fixes, des seuils normatifs, un indice de substitution à dire d'experts, une révision
  tous les trois ans, du point de vue de l'UE. Brancher ce verdict à la place du score des Flux remplacerait une
  conviction du système par une conviction externe, statique, sans ignorance ni dynamique : c'est contraire à
  l'intention (« le système se fonde sur ses convictions déduites de ses traitements »).
- Mais ses **instruments** sont des définitions de grandeurs mesurées : HHI des parts de production, HHI pondéré par
  la gouvernance (WGI), dépendance nette (I − E)/(P + I − E), taux d'entrée du recyclage, HHI de l'approvisionnement de
  l'UE. Les adopter ne dit pas au système quoi conclure ; cela rend ses preuves reproductibles et comparables. La
  dépendance brute actuelle (F5) est d'ailleurs un défaut de définition, corrigé par la convention.
- Recommandation :
  1. **Instruments** : conventions JRC pour mesurer (HHI, HHI_WGI, dépendance nette, recyclage).
  2. **Conviction** : celle du système, inchangée dans son principe (preuves par dimension, provenance, ignorance,
     dynamique annuelle, presse, OMEGA).
  3. **Témoin** : le score JRC calculé et publié comme point de référence daté, jamais comme entrée de la conviction.
     L'écart entre la conviction du système et le verdict JRC devient un objet d'étude, comme l'écart entre l'horizon
     mesuré et la famille dominante du modèle organisationnel, ou le bulletin d'OMEGA contre son contrefactuel.

## Quand la mesure manque : l'estimation qui épouse l'architecture

Un HHI estimé à partir des parts connues n'est pas un nombre mais un **intervalle** : borne basse (reste du marché
infiniment fragmenté) et borne haute (reste en blocs de la plus petite part connue). Exemple, cuivre (mines) :
[0,103 ; 0,125], 61 % du marché connu. Cet intervalle se traduit directement en [croyance, plausibilité] de
Dempster-Shafer : sa largeur est de l'ignorance. Le système n'invente donc rien ; il dit ce qu'il sait et ce qu'il ne
sait pas, ce qui est exactement sa logique (« potentialités [Bel, Pl], pas prévisions »).

Ordre des sources pour chaque grandeur : **mesurée** (COMTRADE avec détail par partenaire, Comext, prix du FMI via
FRED, indice des prix à l'import de la Banque du Japon, production USGS millésimée) → **estimée avec bornes** (parts de
référence) → **absente**. Jamais de zéro, de 50 ni de part inventée.

## Plan d'ensemble proposé

| Lot | Contenu | Touche le Trade-Bot |
|---|---|---|
| **V1 Vérité** | Plus aucune valeur fabriquée : F1, F2, F4, F5, F6, F8, F9, F11, M3, Q2-Q6, I1-I3, O1 → absent ou estimé signalé ; Q1 (chemins du LSI) ; corrections T4 (HHI fournisseurs `None`, flux absents gérés). | oui |
| **V2 Provenance** | Chaque composite publie, pour chaque composante, sa classe (mesuré / estimé / statique / absent) et sa couverture ; le contrat du Trade-Bot dégrade une clé dont une composante est fabriquée ; test statique interdisant les replis chiffrés (`.get(x, 0)`, `or 50`) dans les entrées de score. | oui |
| **V3 Mesures** | COMTRADE par partenaire (approvisionnement UE, série annuelle glissante), Comext réparé, prix FMI/FRED et BOJ, USGS millésimé ; conventions JRC comme instruments ; HHI estimé par intervalle → [Bel, Pl] ; score JRC publié comme témoin. | oui |
| **V4 Trade-Bot** | `flux:hhi:latest` rétabli avec sa provenance ; ignorance tirée de la largeur des intervalles ; contribution « concentration » affaiblie quand elle n'est qu'estimée. | oui |

Les lots qui modifient les entrées des moteurs (V1, V3, V4) sont déployés à **une date commune consignée dans
l'archive des observations** (« bascule données »), pour que la période fantôme puisse être coupée avant et après :
les deux moteurs changent ensemble, l'écart v1/v2 n'est pas pollué.

L'audit du suivi des ports (Houston à 0,4 %, nuages, bbox, tailles) reste un chantier séparé.

## Addendum du 17/10/2026 — V1 réalisé, constats ajoutés en chemin, points à arbitrer

### Corrigés en V1 (chaque correction a son test, écrit d'abord et vu en échec sur l'ancien code)

| Constat | Commit | Tests |
|---|---|---|
| F1, F2, F4-F6, F8, F9, F11, T4 (HHI fournisseurs `None`, flux absents) | V1.a | `fluxStrategiques/tests/test_verite_v1.py` (18) |
| M3 (historique de vulnérabilité statique présenté comme série) | V1.b | `economic/tests/test_vulnerability_history_truth.py` (6) |
| Q1 (chemins du LSI) | V1.c Q1 | `modules/economic/tests/test_quant_lab_truth_v1.py` |
| Q2 (régime), Q3 (cascade) | V1.c Q2-Q3 | idem |
| Q4 (refuges, largeur) | V1.c Q4 | idem |
| Q5 (corrélations) | V1.c Q5 | idem |
| Q6 (BED) | V1.c Q6 | idem |
| I1, I2, I3, O1 | V1.d | `modules/investo_meter/tests/test_verite_v1d.py` (5) |

### Constats ajoutés en chemin (corrigés dans le même lot)

| # | Élément | Classe | Constat |
|---|---|---|---|
| Q1-b | LSI, composite | Fictif | Aucune composante mesurée → 0 « Fluide ». Volatilité des matières : une variation nulle mesurée était écartée (estimation gonflée) ; marquée « estimée ». |
| Q2-b | Détecteur de régime | Fictif | Composantes absentes comptées 50 pour classer (VIX absent → zone ambiguë classée STRESS), base 40 du cross-asset sans données, VIX 18 et SPY 0 inventés, « TRANSITION » inventé par la tâche (ouvrait la voie RECOVERY). |
| Q3-b | CCI | Fictif | Sous-vecteurs ETF, souverains, cross-marchés absents comptés 0 avec leur poids ; levier « théorique 3,0 » ; tendance du Facteur Z « stable » sans historique, « rising » face à une moyenne absente. |
| Q4-b | BSI | Fictif | Un rendement absent valait 0 **avant** le calcul de l'écart : écart inventé égal au rendement mesuré. |
| Q4-c | Graphe OMEGA, largeur | Mal lu | Lu sous `breadth_score` (publié sous `bsi`) : nœud jamais affiché. |
| Q5-b | Graphe OMEGA, corrélations | Mal lu | Lu sous `regime.score` / `regime.type` (inexistants) : nœud jamais affiché. |
| Q5-c | Contexte LLM de l'Investo-Meter | Mal lu | Régime de corrélation écrit comme un dictionnaire brut, sans score. |
| Q6-b | Tâche des obligations | Mal lu | `sp500_change_5d` recevait la variation d'**un** jour. |
| C-1 | Contrat du Trade-Bot | — | Un score `None` comptait comme violation de schéma ; l'absence n'est plus une erreur de type. |

### À arbitrer (non corrigé)

- **O2 — modulation d'OMEGA par le régime.** `omega_engine` attend `risk-off` / `risk-on` ; le détecteur publie
  EXPANSION / EUPHORIA / STRESS / CRISIS / RECOVERY. Les multiplicateurs de seuils et le passage ELEVATED → HIGH
  en risk-off n'ont donc **jamais** joué. Les activer (STRESS, CRISIS → risk-off ; EXPANSION, EUPHORIA → risk-on)
  changerait le comportement d'OMEGA, entrée du Trade-Bot : décision à prendre, à dater.
- **P1 — moteur de motifs (`pattern_engine/snapshot_recorder.py`, `models.py`).** La photographie lit des clés
  inexistantes (`economic:regime:signals`, `economic:lsi:signals`, `economic:fear_greed:signals`…) et des champs mal
  placés (`score` au lieu de `cpi.score`, `cci.score`, `bsi.score`, `rfi.score`, `concentration_score.score` ;
  `VIX` au premier niveau de `flux:macro:fred:risk`) ; une valeur manquante est normalisée à 0,5 « neutre » dans le
  vecteur de similarité ; défauts OMEGA « STABLE » et 0. Le Trade-Bot ne le lit pas (Investo, alertes, rapports,
  contexte LLM le lisent). Refonte d'un module entier : lot séparé proposé.
- **Q7 (ESI, composantes absentes affichées à 50)** et **Q8 (Maslow)** restent hors V1, comme prévu.

### Entrées du Trade-Bot modifiées par V1 (à dater ensemble : « bascule données »)

- LSI : le HHI et la dépendance commerciale entrent pour la première fois dans le composite (région EU27).
- Régime de marché, CCI, RFI, BSI, corrélations, BED : composantes absentes exclues au lieu de comptées 0 ou 50 ;
  composites `None` / `UNKNOWN` quand rien n'est mesuré.
- Flux stratégiques (`flux:risk:*`) : scores `None` quand aucun indicateur n'est mesuré, provenance réelle.
- OMEGA : régime absent lu comme absent (sans effet sur le verdict : le score n'est pas utilisé).

Ces changements touchent v1 et v2 de la même façon (lecteurs communs du cache).

## Addendum du 17/10/2026 (2) — P1 phase 1 : moteur de motifs juste

Décisions du 17/10/2026 : O2 activé (PR séparée) ; P1 traité en lot séparé, « renforcé ». Pour P1 : données
héritées requalifiées et exclues, ressemblance par distance masquée, injection suspendue jusqu'à preuve, amorçage
historique en phase 2.

### Corrigés (chaque correction a son test, écrit d'abord et vu en échec sur l'ancien code)

Tests : `Flask/modules/pattern_engine/tests/test_pattern_engine_truth.py` (22, tous en échec sur l'ancien code : 19
par assertion ou plantage, 3 parce qu'ils visent des fonctions nouvelles).

| # | Élément | Classe | Constat v1 | v2 |
|---|---|---|---|---|
| P1-a | Photographie, lectures | Mal lu | Clés sans écrivain (`economic:regime:signals`, `economic:lsi:signals`, `economic:fear_greed:signals`, `economic:energy:signals`) ; champs mal placés (`score` au lieu de `cpi.score`, `cci.score`, `bsi.score`, `rfi.score`, `concentration_score.score` ; `VIX` au premier niveau de `flux:macro:fred:risk`) | Clés et chemins des écrivains ; F&G `value` ; énergie = ESI moyen des importateurs (calcul du LSI) ; provenance par dimension |
| P1-b | Photographie, absences | Fictif | OMEGA absent → « STABLE », 0, 0,0 ; régime absent → « unknown » | `None` |
| P1-c | Vecteur | Fictif | Dimension manquante = 0,5 « neutre » | `None`, masquée ; couverture publiée |
| P1-d | Vecteur, dimensions 19-22 | Fictif | Niveaux de prix bornés (or 1 500-3 500 $, « BDI » 500-5 000 sur l'ETF BDRY à ~10 $) : dimensions figées à 1,0 ou 0 | Écarts à la moyenne 200 séances (GC=F, BTC-USD, SOXX) et variation 5 séances de BDRY, lus dans l'archive des prix |
| P1-e | Ressemblance | Mal calculé | Cosinus : [0,2]×25 et [0,8]×25 identiques (1,0) ; modèles hérités comparés | Distance masquée (0,4 dans cet exemple), comparaison seulement si les dimensions communes pèsent ≥ 50 % ; modèles v2 seuls |
| P1-f | Suites | Mal mesuré | Cours du jour du contrôle : même suite à T+7, T+14, T+30 ; VIX absent = 0 | Archive des prix : dernière clôture du jour de la photographie → première clôture à l'horizon ; série absente = `None` ; archive inaccessible ou sans clôture SPY depuis 7 jours → rien n'est mesuré ni clos |
| P1-g | Oracle | Mal lu | Format publié (dict) ignoré ; « neutre » = réussite ; probabilité absente = 0,3 ; repli statique compté | Scénario le plus probable ; « neutre », repli statique ou probabilités absentes → `None` |
| P1-h | Validation | Mal lu | `SELECT *` lu avec 36 noms fixes : colonnes Pensee8 perdues ; règles « absent = 0 » ; BSI lu à l'envers | Lecture par nom ; règles sur valeurs mesurées ; BSI élevé = stress ; confiance = ampleur × couverture |
| P1-i | Déclencheurs | Mal lu | Chemins pointés lus comme des clés : carry, cascade, VIX, largeur, refuges ne déclenchaient jamais ; escalade OMEGA depuis un précédent supposé « STABLE » | Chemins pointés ; précédent inconnu → pas d'escalade |
| P1-j | Écrivains du moteur | Fictif | Variation 0 % sans clôture précédente (S&P, BTC, or, SOX, BDRY 5 j) ; rotation sectorielle avec un ETF absent à 0 % | `None` ; pas de score de rotation sans les trois ETF |
| P1-k | Injection | Fictif | Investo-Meter : concordance acceptée dès 0,50 sans la garde `injection_ready` ; rapport : modèles 2 et 3 cités sans être prêts | Même garde partout : concordance ≥ 0,70, ≥ 3 chaînes, couverture commune ≥ 0,6, régularité mesurée |
| P1-l | ICR dans la photographie | Fictif | 100,0 publié sans aucune composante, lu comme mesure | `None` quand `components_available` = 0 |

Données héritées : les photographies, suites, chaînes et modèles existants passent en `engine_version = 1`. Leurs
vecteurs sont recalculés depuis les seules colonnes brutes mesurées : les défauts indiscernables d'une mesure ne sont
pas repris (résonance 0,0, compte critique 0, ICR 100,0, S&P 0 %). Leur suivi est clos (statut `legacy`) : ils
n'entrent dans aucun modèle ni aucune injection. Les routes `/api/patterns/*` les marquent « hérité v1 ». BDRY entre
dans l'univers de l'archive des prix.

### Entrée du Trade-Bot modifiée par P1 (à dater avec la « bascule données »)

- `economic:sector_rotation:score` : plus de score quand l'un des trois ETF manque (avant : rendement absent = 0 %).
  Seul le moteur v1 lit cette clé (`signal_aggregator`, score quant) ; le v2 ne la lit pas. Le moteur de motifs
  lui-même n'est lu par aucun des deux moteurs.

### Constatés en chemin, non corrigés (à traiter en V2)

- **ICR (`real_cost_index.py`)** : sans aucune composante, l'indice vaut 100,0 (`_icr_w > 0 else 100.0`). Cette valeur
  entre dans le Trade-Bot v1 (`real_cost`) et v2 (`v2_inputs`, `icr_index`). Le moteur de motifs l'écarte désormais ;
  la source reste à corriger (avec date de bascule).
- **OMEGA (`scheduled_tasks.omega_sweep`)** : `omega:latest` est d'abord publié avec `risk_level = 'STABLE'`
  (« placeholder »), puis recalculé quelques instants après la résonance. Un lecteur peut tomber dans l'intervalle.
- **Trade-Bot, contexte LLM (`context_builder._build_analogies`)** : lit `causal_snapshots.snapshot_data`, colonne
  qui n'existe pas. La lecture échoue toujours en silence ; rien n'entre dans le dossier. Non rebranché : ce serait
  une nouvelle entrée du Trade-Bot pendant la période fantôme.
- **`refresh_fred_credit`** : écrit `fred:TOTBKCR:latest` et `fred:M2SL:latest`, que personne ne lit ; sa
  « croissance annuelle » prend la plus ancienne valeur disponible quand il en manque, et vaut 0 sans base.
- **Fraîcheur** : la photographie date chaque valeur mais ne rejette pas encore une valeur périmée.

### Contrôle sur le serveur après déploiement (17/10/2026) et correctif P1-b

Première photographie réelle de la provenance, juste après le déploiement de P1 (`472fec1`) :

- **Mesurées** : BED, carry, cascade, corrélation SPY/TLT, régime, LSI, BSI, RFI, concentration, ICR US, OMEGA
  (niveau, direction, comptes), VIX, écarts à la tendance de l'or, du BTC et de SOXX,
  corrélation or/10 ans, rotation sectorielle. Données requalifiées : 163 photographies `legacy` et 85 `resolved`,
  couverture moyenne 0,16 et 0,20 (les lectures v1 étaient presque vides, comme l'audit l'avait établi).
- **Absentes à cause de ma lecture (corrigé, P1-b)** : taux à 2 et 10 ans. Ils sont publiés dans
  `flux:macro:fred:treasury_curve`, pas dans `flux:macro:fred:risk` ; le test de P1 reproduisait la même erreur
  dans son jeu de données. Test corrigé, vu en échec sur le code de P1, puis réussi.
- **Absentes à cause d'une durée de vie trop courte (corrigé, P1-b)** : S&P (cours et variation), BTC, or. Tâches
  quotidiennes à 7 h 45 écrites pour 2 h : absentes 22 h sur 24. Durée portée à 26 h et date de lecture publiée.
  Ces clés ne sont lues que par le moteur de motifs.
- **Absentes réellement, à traiter hors P1** :
  - **ESI (`energy:esi:all`)** : `compute_esi` (quotidien) dépend de `energy:owid:g7ru`, écrit par `fetch_owid`
    chaque **lundi** avec 25 h de vie. L'indice n'existe donc que du lundi au mardi matin. Il est lu par le
    Trade-Bot (contrat, deux moteurs), le LSI et la théorie des jeux. Corriger la durée change une entrée du
    Trade-Bot : décision à dater.
  - **Résonance OMEGA** : absente de `omega:latest`, donc le calcul du graphe ou de la résonance échoue (erreur
    journalisée au niveau debug seulement). Le verdict OMEGA est alors calculé avec une amplitude de 0,0 : valeur
    fabriquée dans une entrée du Trade-Bot. À diagnostiquer sur le serveur.
  - **ICR FR et DE** : absents (soit aucune composante mesurée, l'indice publiant alors 100,0, soit la clé
    manquante) ; à confirmer sur le serveur.
  - **PER/Forward** : écart absent, probablement faute de PER prévisionnel chez Yahoo (absence honnête).
  - **Fear & Greed** : publié de 6 h à minuit toutes les 2 h avec 4 h de vie : absent la nuit (absence honnête).
  - **BDRY** : pas encore archivé (premier passage de l'archive des prix après le déploiement).
- **Fraîcheur fictive dans le contrat du Trade-Bot** : `economic:sector_rotation:score` ne porte aucun horodatage ;
  le contrat en déduit l'âge depuis la durée de vie restante (86 400 s écrites, 21 600 s attendues), si bien que la
  valeur paraît toujours fraîche, même vieille de 23 h. Non modifié pendant la période fantôme : à traiter en V2,
  avec date.

### Dates de bascule des entrées du Trade-Bot (relevées dans `/var/backups/geopol-deploy/*/meta.json`)

Le serveur est à l'heure de Paris : heure d'été (CEST, UTC+2, vérifié par `date; date -u` le 17/10/2026), puis heure
d'hiver (CET, UTC+1) depuis le 25/10/2026 à 03:00. Pour découper la période fantôme, les heures UTC font foi :

| Lot | Version | Déployée (CEST) | UTC | Entrées du Trade-Bot modifiées | Moteurs |
|---|---|---|---|---|---|
| V1 Vérité | `5bb2db7` | 17/10/2026 03:00:32 | 01:00:32 | LSI, régime, CCI, RFI, BSI, corrélations, BED, flux stratégiques, OMEGA (régime absent) | v1 et v2 |
| O2 | `518524f` | 17/10/2026 03:46:28 | 01:46:28 | OMEGA : seuils et verdict modulés par le régime | v1 et v2 |
| P1 | `472fec1` | 17/10/2026 05:01:50 | 03:01:50 | rotation sectorielle (pas de score sans les trois ETF) | v1 |
| P1-b | `e9c2b02` | 17/10/2026, avant 14:56 | — | aucune | — |
| P1-c | `3790cf8` | 17/10/2026 15:13:46 | 13:13:46 | ESI quotidien (via LSI, théorie des jeux, dossier LLM) ; ICR absent au lieu de 100,0 | v1 et v2 |
| P1 phase 2 (#104) | `60db3d6` | 17/10/2026 16:58:12 | 14:58:12 | aucune (analogues publiés, injection suspendue) | — |
| ICR budget des ménages (#105) | `df0f620` | 17/10/2026 20:12:57 | 18:12:57 | ICR France : poids de l'enquête HBS ; effet au calcul de 18:46:41 UTC (FR 103,6, DE 103,1) | v1 et v2 |
| BLS (#106, #107) | `549b145` | 17/10/2026 20:57:47 | 18:57:47 | aucune (ICR et taux d'effort des États-Unis) | — |
| Cours yfinance (#111) | `6e1be71` | 21/10/2026 23:18 | 21:18 | cours de toutes les cotations (FX à 4 décimales au lieu de 2) | v1 et v2 |
| Moteur v2.3 (#112) | `ebd9fca` | 21/10/2026 23:43 | 21:43 | OMEGA « intelligence » seule (A1), momentum pondéré (B1), VIX ; momentum effectif après le calcul d'inertie de 01:40 | v2 seul |
| OMEGA O0 (#113) | `1d65e9c` | 22/10/2026 04:06 | 02:06 | niveau OMEGA (score géopolitique, dossier LLM, modulateur Investo-Meter) ; comptage conflict_events rallumé | v1 et v2 |
| OMEGA O0-bis (#114) | `6bb8bf8` | 22/10/2026 04:56 | 02:56 | gravité des comptages par rang empirique (niveau OMEGA) ; raisons des collecteurs muets ; repli des sanctions sans « WHERE 1 » | v1 et v2 |
| OMEGA O0-ter (#115) | `226101d` | 22/10/2026 06:10 | 04:10 | signaux faibles rebranchés (votent dans la direction et le niveau) ; trafic aérien et WebSDR rebranchés (neutres) | v1 et v2 |
| OMEGA O0-quater (#116) | `2a3d398` | 22/10/2026 06:33 | 04:33 | sanctions : nouvelles mesures sur 7 jours (vote dans la direction et le niveau, nourrit la contagion) ; sources saines par le catalogue | v1 et v2 |
| OMEGA O1 (#117) | `e4f8da7` | 22/10/2026 07:07 | 05:07 | preuves de la propagation (compteurs signés, radio par ampleur, TANKAN par variation) ; nœuds périmés ni sources ni relais | v1 et v2 |
| OMEGA O2 (#119) | `b9603b7` | 22/10/2026 22:07 | 20:07 | câblage : événements par familles et par zone, fraîcheur 7 j, corridors signés, conflit → défense, fin des planchers, une preuve par source et par sens | v1 et v2 |
| OMEGA O2-correctif (#120) | `7c45c55` | 22/10/2026 23:05 | 21:05 | un événement touche le pays qu'il nomme (Iran : l'Iran), plus tout son théâtre ; détroits, mers et régions ne nomment aucun pays | v1 et v2 |
| OMEGA O2-correctif 2 (#121) | `6f3d37e` | 23/10/2026 00:21 | 22/10/2026 22:21 | fraîcheur mesurée sur l'histoire entière (âge du premier événement, signaux de tous) ; heures de l'Oracle lues en heure locale | v1 et v2 |
| Oracle (b) détecteur (#122) | `eb0337a` | 23/10/2026 01:42 | 22/10/2026 23:42 | événements par mots entiers et lieu de l'action (France visible), histoire continue, articles lus une fois ; un article compte une fois par histoire | v1 et v2 |
| OMEGA série comparable (#123) | `ea3a97d` | 23/10/2026 22:01 | 20:01 | rythme passé mesuré sur la seule série de signaux postérieure à #122 (fin des faux sursauts nés du changement de comptage) | v1 et v2 |
| Oracle précision des conflits (#124) | `dbde013` | 23/10/2026 22:13 | 20:13 | conflit = terme fort, ou terme faible avec un acteur armé ; consigne de validation définie, rejet d'un lieu non confirmé | v1 et v2 |
| Oracle validation obligatoire (#125) | `788ce31` | 24/10/2026 01:07 | 23/10/2026 23:07 | rien n'entre sans validation (lots de 5, réponse incomplète refusée, articles relus) ; guerres figurées et exercices exclus | v1 et v2 |
| OMEGA points chauds (#126) | `c6d95ff` | 24/10/2026 03:45 | 01:45 | conflit armé mesuré (indice ≥ 28,3) = nœud de fond : défense, corridors bordés, matières premières du producteur, jamais les actions du pays (couche lente) ; indice étendu à 14 pays en guerre | v1 et v2 |
| OMEGA points chauds, correctif (#127) | `19b10ce` | 24/10/2026 04:23 | 02:23 | un seul fond par actif ; point chaud = conflit armé au sens de l'UCDP (partie, ou territoire du théâtre d'un État partie) ; ni criminalité organisée ni agitation seule | v1 et v2 |
| OMEGA canal direct de l'offre (#128) | `b116578` | 24/10/2026 22:40 | 20:40 | offre du producteur : guerre sur le territoire (≥ 60) seulement ; troubles sociaux exclus (inopérant dans les directions jusqu'au correctif de l'addendum 27) | v1 et v2 |
| Intrants agricoles et type publié (#129) | `a358b7e` | 24/10/2026 23:52 | 21:52 | collecte des intrants (sans lecteur) ; les nœuds publient leur type : les troubles sociaux ne poussent plus les matières premières de leur pays | v1 et v2 |
| Canal d'offre des histoires (#131, avec #130 et #132) | `3438695` | 25/10/2026 01:02 | 24/10/2026 23:02 | une histoire de conflit ne porte un risque d'offre sur les matières premières d'un pays que s'il est en guerre mesurée (≥ 60) ; #130 (tests) et #132 (provenance de l'Archiviste) sans entrée chiffrée | v1 et v2 |
| Alertes en UTC (#151) | `42949d6` | 26/10/2026 05:01:10 (CET, heure d'hiver : UTC+1) | 04:01:10 | fenêtre de 24 h des alertes critiques et élevées lues par le Trade-Bot (`flux_alerts`) : exacte au lieu de 25 à 26 h ; heures des 600 alertes existantes converties en UTC avant 04:24 UTC | v1 et v2 |
| GDELT, Oracle (#152 à #155) | `afc53d2` à `5d30449` | 26/10/2026, entre 05:24 et 07:30 environ (fusions) | à relever | score GDELT des matériaux (#152, #155), ton GDELT de Maslow par pays (#153), fenêtre de 24 h d'Oracle (#154) : addenda 40, 41, 43, 44 ; heures perdues avec la rotation des sauvegardes (dix conservées), à relever dans le journal de `geopol.service` | v1 et v2 |
| Ordres marché fermé (#160) | `3eb6f09` | 27/10/2026 21:07:16 | 20:07:16 | aucune entrée ; prix et heure d'exécution des paris décidés marché fermé (addendum 46) | v1 et v2 |
| Événements politiques (#161) | `897085a` | 28/10/2026 21:25:54 | 20:25:54 | crises politiques et élections : direction OMEGA des actifs exposés (addendum 47) | v1 et v2 |
| Détecteur, candidats par type (#162) | `ed049d5` | 28/10/2026 21:41:39 | 20:41:39 | le meilleur candidat de chaque type d'événement d'abord, jusqu'à 20 par passage (événements lus par OMEGA) | v1 et v2 |
| Presse des pays (#163) | `7320fe7` | 28/10/2026 21:54:17 | 20:54:17 | flambée de la presse d'un pays : une couche plus rapide pour ses actifs exposés ; effet au premier scan `measured` (addendum 48) | v1 et v2 |
| Presse des pays, part (#164) | `57a1926` | 28/10/2026 22:18:53 | 21:18:53 | flambée mesurée sur la part du pays dans les articles lus, pas sur leur nombre (addendum 48) | v1 et v2 |
| Homonymes (#165) | `3a79945` | 28/10/2026 22:45:12 | 21:45:12 | un lieu homonyme (États américains, Géorgie, Tripoli) n'est attribué que confirmé par l'article (OMEGA, presse des pays ; addendum 49) | v1 et v2 |
| OMEGA, Israël, Liban, Syrie (#166) | `46e737c` | 28/10/2026 23:38:55 | 22:38:55 | les événements situés dans ces trois pays atteignent leurs actifs exposés (addendum 50) | v1 et v2 |
| Émetteur (#167) | `f83984b` | 29/10/2026 00:20:54 | 28/10/2026 23:20:54 | un homonyme laissé ambigu prend le pays de l'émetteur quand la langue mesurée concorde (addendum 51) | v1 et v2 |
| Pays déclaré des flux (#168) | `1ec3d32` | 29/10/2026 02:32:13 | 01:32:13 | l'émetteur lit le pays déclaré du flux avant l'extension du domaine ; effet à chaque application de la liste validée (addendum 52) | v1 et v2 |
| Blocs, ISO, flux institutionnels (#169 à #171) | `bc4cd14` | 30/10/2026 04:22:05 | 03:22:05 | l'émetteur ignore un bloc (EU) ou un code hors ISO comme pays, et un relais ne désigne pas de pays (#169, #170 ; addenda 53, 54) ; #171 sans entrée | v1 et v2 |
| Liste des pays des flux appliquée | (aucun déploiement) | 31/10/2026 00:03:47 (CET) | 30/10/2026 23:03:47 | 420 pays écrits (172 flux étiquetés EU et 5 INT reçoivent le pays de leur édition, 14 flux institutionnels perdent le leur) et 26 blocs d'institution (19 UN, 7 EU) ; l'émetteur lit les pays déclarés au plus 10 minutes après (addenda 52 à 54) | v1 et v2 |
| Effacement de 8 pays de flux (#174) | (aucun déploiement) | 31/10/2026 00:40:54 (CET) | 30/10/2026 23:40:54 | 7 flux perdent EU ou INT, que l'émetteur ignorait déjà ; r/geopolitics perd US, seul effet sur l'émetteur | v1 et v2 |
| Analyse technique sur l'archive (#176) | `c168cc9` | 31/10/2026 01:46:15 (CET) | 00:46:15 | analyse technique de 107 actifs (0 avant), sous leur ticker déclaré, tendance non mesurée absente, silence publié ; premier passage lancé à la main après le déploiement (addendum 55) | v1 et v2 |
| Ton de presse (#177) | `34259b0` | 31/10/2026 02:23:01 (CET) | 01:23:01 | ton de presse par écart à l'actualité, puis à l'histoire propre de l'actif (articles analysés seulement) ; absent pendant l'échauffement de 12 heures, puis de retour dans les décisions (addendum 56) | v1 et v2 |
| OMEGA, sens des amplificateurs (#178) | `e70a92e` | 01/11/2026 07:09:57 (CET) | 06:09:57 | niveau OMEGA : anticipations et boost de l'Archiviste par les seuls mouvements vers le risque, cache des précédents externes lu ; effet au premier balayage OMEGA qui suit (addendum 57) | v1 et v2 |
| Oracle, composantes (#179) | `197136d` | 01/11/2026 08:09:11 (CET) | 07:09:11 | croyances de l'Oracle (`ds_bel_tension`, `ds_bel_stable`) sur cinq domaines aux composantes mesurées : domaines en échauffement 2 jours (composantes à histoire propre), les sources déjà publiées en écarts (fret, intrants agricoles, Facteur Z) et la théorie des jeux d'emblée ; aucun domaine mesuré → plus de publication, l'Oracle expire (3 h) et devient absent ; OMEGA : nœuds d'événements de l'Oracle non pondérés tant qu'aucune précision de la nouvelle méthode n'existe ; v1 seul : facteur `oracle_factor` à 1 au plus 24 h après (addendum 58) | v1 et v2 |
| Oracle, formes des sources (#180) | `7676d70` | 01/11/2026 08:33:54 (CET) | 07:33:54 | composantes ESI et activité portuaire lues (absentes avant) ; régime de marché et peur et avidité sortent de l'échauffement (addendum 59) | v1 et v2 |
| Fraîcheur du catalogue, facteur de l'Oracle, moteur v2.4 (#181) | `bd1b633` | 01/11/2026 08:51:56 (CET) | 07:51:56 | v1 : 18 sources à jour ne sont plus déclarées « reportées » (dossier du LLM, compte des clés critiques périmées) ; facteur de précision de l'Oracle absent tant qu'aucune précision de la nouvelle méthode n'existe (au moins 4 semaines) ; v2.4 : même facteur sur la conviction lissée, absent aussi ; Oracle : régime, peur et avidité, ESI apprennent entre deux écritures (addendum 60) | v1 et v2 |
| Flux AIS, un seul propriétaire (#183) | `edd7b0a` | 01/11/2026 09:17:24 (CET) | 08:17:24 | passages AIS de nouveau publiés : composante « passages » du LSI, tension du fret, scénarios Ormuz et mer Rouge (entrée `ais_transit`), composante « passages » de l'Oracle ; les variations reviennent après 24 h et 6 relevés de référence (addendum 61) | v1 et v2 |
| OMEGA, trois fausses indications (#184) | `565e0dd` | 01/11/2026 22:32:05 (CET), avec #185 (aucune heure distincte relevée pour #184) | 21:32:05 | directions OMEGA : chaînes rédigées déclenchées seulement par un événement du pays de leur cause ; sanctions sur l'énergie seulement si elles visent un producteur, jamais sur le marché du pays où elles sont placées (addendum 62) | v1 et v2 |
| Troubles sociaux, expositions non vérifiées (#185) | `565e0dd` | 01/11/2026 22:32:05 (CET) | 21:32:05 | troubles sociaux sans effet avant 14 jours, puis sur l'offre du pays seulement ; expositions automatiques d'avant F-2 écartées jusqu'à leur vérification (BP, Shell, Equinor, Rio Tinto, Glencore, ASML, Linde, BMW, Siemens… perdent ['DE'] jusqu'au passage quotidien de 05:47) ; addendum 63 | v1 et v2 |
| Précision de l'Oracle dans le dossier (#186) | `8b42e99` | 02/11/2026 21:04:17 (CET) | 20:04:17 | dossier du LLM du v1 : ligne « Précision Oracle » d'abord « non disponible » (aucune validation sous la nouvelle méthode), puis les cinq domaines ; poids des sources de l'ancienne méthode retirés du dossier (addendum 64) | v1 seul (le v2 n'a pas ce dossier) |
| Producteurs alternatifs déclarés (#186, avec l'addendum 64) | `8b42e99` | 02/11/2026 21:04:17 (CET) | 20:04:17 | directions OMEGA : une société n'est plus « producteur alternatif » au seul titre de son secteur (Air Liquide, Linde, BATT perdent le dysprosium ; les sociétés des secteurs terres rares, métaux, énergie et agriculture perdent la substitution et la contagion des filières jusqu'à O4) ; BATT garde le lithium, REMX les matériaux du secteur terres rares (addendum 65) | v1 et v2 |
| Ports, postes réels (#187) | `5087a1c` | 02/11/2026 21:44:14 (CET) | 20:44:14 | indice d'activité portuaire mesuré au radar sur les postes réels (méthode `postes_reels`), optique en validation hors de la valeur, ancienne valeur publiée à côté ; normales de la tension du fret (congestion, indices de zone), composante « ports » de l'Oracle et signaux faibles en échauffement, sans amorçage ; Haïfa mesuré, hors de l'indice pondéré (capacité non sourcée) (addendum 67) | v1 et v2 |
| Transits marchands (#188) | `518839e` | 02/11/2026 22:18:20 (CET) | 21:18:20 | volumes de transit AIS réduits aux cargos et pétroliers (schéma 3) : historique de 7 jours repris à zéro, variations absentes pendant au moins 24 h (6 relevés de plus d'un jour) ; LSI (passages), scénarios Ormuz et mer Rouge, composante « passages » de l'Oracle (échauffement) et signaux faibles (nouvelle mesure) ; veille militaire publiée hors de tout indice (addendum 68) | v1 et v2 |
| Registre des types AIS (#190, avec #189) | `517731b` | 02/11/2026 23:08:39 (CET) | 22:08:39 | volumes de transit marchands : types gardés d'un redémarrage à l'autre ; variation absente pour un passage dont moins de 80 % des navires ont un type connu, relevés sous ce seuil hors de la référence ; schéma 4 (historique repris à zéro, variations absentes pendant au moins 24 h) : LSI (passages), scénarios Ormuz et mer Rouge, composante « passages » de l'Oracle (échauffement), signaux faibles (addendum 70) | v1 et v2 |
| Masque d'eau de Santos (#191) | `ac87307` | 03/11/2026 03:16:06 (CET) | 02:16:06 | indice d'activité portuaire : Santos (capacité sourcée) y entre au premier scan qui suit, son masque d'eau étant bâti sur 120 jours (addendum 71) | v1 et v2 |
| Moteur v2.5 (#192) | (non relevée) | 03/11/2026 vers 04:39 (CET, heure donnée par l'auteur, sans le `meta.json`) | vers 03:39 | v2 : niveaux structurels (taux réel, ICR, LSI, HHI) hors de la conviction, publiés à titre d'observation ; tables sur les couches tactique et stratégique, couche structurelle comptée comme inconnue dans la taille des positions (addendum 73) | v2 seul (le v1 ne lit pas ces niveaux dans ses votes) |
| OMEGA, cohérence et lieux (#193) | `cf404f6` | 03/11/2026 04:43:51 (CET) | 03:43:51 | directions OMEGA : cohérence sur les seules preuves signées (l'exposition de sens inconnu publiée comme ignorance) ; chaînes rédigées déclenchées aussi par un lieu commun qui n'est pas un pays (détroit, mer, région précise) ; effet au premier balayage OMEGA qui suit (addendum 75) | v1 et v2 |
| Événement 8562 écarté (addendum 76) | (manuel) | 04/11/2026 23:01:26 (CET ; `updated_at` de la base, écrit en UTC) | 22:01:26 | Oracle : « Contestation des résultats électoraux par Trump » passe en `rejected` ; les 33 directions qu'il portait tombent au balayage OMEGA suivant | v1 et v2 |
| Détecteur, sources indépendantes (#194) | `4799137` | 05/11/2026 vers 00:11 (CET, redémarrage du serveur, heure donnée par l'auteur, sans le `meta.json` ; fusion à 00:10:33) | 04/11 vers 23:11 | événements : deux rédactions au moins, confiance selon les rédactions (plafond du modèle), articles de plus de 24 h hors détection, validateur sur la modalité ; effet aux cycles du détecteur qui suivent, puis au balayage OMEGA | v1 et v2 |
| Corroboration sur 24 h et plafond de confiance (#195) | `27c867e` | 05/11/2026 vers 01:08 (CET, redémarrage du serveur, heure donnée par l'auteur, sans le `meta.json` ; fusion à 01:07:16) | vers 00:08 | événements : histoires actives nourries par un seul article ; histoires nouvelles corroborées sur 24 h ; confiance plafonnée à 0,75 à vie (les histoires d'avant la #194 redescendent au premier article) | v1 et v2 |
| Reprise datée de l'indice de conflit ; 40 candidats (#196) | `e9b2226` | 05/11/2026 vers 05:24 (CET, heure donnée par l'auteur, sans le `meta.json` ; indice recalculé à la main juste après) | vers 04:24 | points chauds : aucun sur une valeur reprise sans date ou de plus de 45 jours (au premier calcul, les 76 reprises du 04/11 n'en font plus ; au recalcul quotidien, les pays du cache du 02/11 en refont, datés) ; événements : 40 candidats par cycle | v1 et v2 |
| Points chauds par l'escalade ; ACLED par HAPI ; exception de la défense (#197) | `04631af` | 05/11/2026 vers 06:22 (CET, heure donnée par l'auteur, sans le `meta.json` ; fusion à 06:22:53) | vers 05:22 | points chauds : seule l'escalade (|z| >= 2 sur 24 mois) pousse, dans les deux sens ; le niveau reste un état et ne soutient que la demande de défense ; effet au premier calcul de l'indice qui suit (tâche quotidienne, ou lancement manuel) puis au balayage OMEGA | v1 et v2 |
| Escalade sur le mois complet ; somme de toutes les lignes ; débit de HAPI (#198) | `6f191b5` | 05/11/2026 vers 22:20 (CET, heure donnée par l'auteur, sans le `meta.json` ; fusion à 22:18:39 ; indice recalculé à la main ensuite) | vers 21:20 | points chauds : plus de fausse désescalade sur un mois partiel (Myanmar, Mali) ; effet au premier calcul de l'indice qui suit, puis au balayage OMEGA | v1 et v2 |
| Désescalade sur deux mois (#199) | `2cd6aa4` (déployée avec la #200) | 06/11/2026 vers 00:16 (CET, heure donnée par l'auteur, sans le `meta.json`) | 05/11 vers 23:16 | points chauds : une désescalade ne pousse que sur deux mois complets de suite ; effet au premier calcul de l'indice qui suit, puis au balayage OMEGA | v1 et v2 |
| Pétrole relié aux détroits ; défense par la demande (#200) | `2cd6aa4` | 06/11/2026 vers 00:16 (CET, heure donnée par l'auteur, sans le `meta.json` ; fusion à 00:15:46) | 05/11 vers 23:16 | directions OMEGA : Brent et WTI reçoivent les conflits des zones riveraines d'un détroit pétrolier ; la défense ne compte un conflit que par la demande ; effet au balayage OMEGA qui suit | v1 et v2 |
| Matériaux par région ; acteurs par rôle ; indices sans secteur (#201) | `d9bf8f6` | 06/11/2026 vers 02:50 (CET, heure donnée par l'auteur, sans le `meta.json` ; fusion à 02:29:19) | 06/11 vers 01:50 | directions OMEGA : une route coupée frappe l'approvisionnement de sa région de destination, les autres régions par le prix mondial (0,5) ; les sociétés de la table des acteurs lisent leurs matériaux par leur rôle ; les indices perdent le canal sectoriel ; effet au balayage OMEGA qui suit | v1 et v2 |
| Contrôles à l'exportation (#202) | `3d10664` | 06/11/2026 06:26 (CET, heure donnée par l'auteur, sans le `meta.json` ; fusion à 05:55) | 06/11 05:26 | directions OMEGA : une histoire de contrôle à l'exportation d'un pays producteur frappe l'approvisionnement des régions qu'elle vise (UE-27, États-Unis, Japon), les autres par le prix mondial, et n'atteint plus l'énergie de sa destination ; rendez-vous du 27/11 (gallium, germanium, antimoine) sans direction ; effet au balayage OMEGA qui suit | v1 et v2 |
| Worker propre du Trade-Bot, file `tradebot` (#207) | `b93c0bc` | 07/11/2026 02:10:46 (CET, dossier `20261107-021046` des sauvegardes du déploiement ; fusion à 02:10:30) | 01:10:46 | aucune entrée : les tâches à l'heure des deux moteurs (scan, décisions, gestion des positions, valorisation, évaluation, instantané, calibration) s'exécutent sur un worker propre au lieu d'attendre derrière les tâches longues de `data` (addendum 90) | v1 et v2 |
| Coalitions hors des gains ; ICR, mois complet de l'IPCH et FAO (#208) | `d027753` | 07/11/2026 21:25:12 (CET, dossier `20261107-212512`) | 20:25:12 | dossier de l'analyste : valeur du jeu et intervalle robuste sans la coalition (addendum 91) ; ICR France, Allemagne, OCDE : composantes du dernier mois complet, alimentation avec la FAO (addendum 92), effet au premier calcul après le déploiement (celui de 20:30 CET a tourné avec l'ancien code) | v1 et v2 |
| Fragilité sociale, troisième dimension de la couche (#209) | (fusion de la #209) | 07/11/2026 22:16:44 (CET, dossier `20261107-221644`) | 21:16:44 | base de fragilité d'OMEGA : dimension sociale pour les actions d'origine américaine, F = 1 quand les États-Unis sont en stress ; aucun pays en stress au déploiement (mois de données 2026-09), aucune amplification (addenda 93, 94) | v1 et v2 |
| Onze acteurs de REMX ; sociétés à plusieurs mines (#211) | `2c0b32f` | 08/11/2026 00:41:31 (CET, dossier `20261108-004131` ; fusion à 00:41:15) | 07/11 23:41:31 | directions OMEGA de REMX : couverture du fonds 85,5 % (63,1 %), lithium 37,6 % du fonds par ses producteurs, EQ Resources réparti entre l'Espagne et l'Australie selon le WO3 de ses mines (addendum 96) ; effet à la première publication des directions qui suit | v1 et v2 |
| Indices lus par les positions de l'ETF qui les réplique (#212) | `2fecd24` | 08/11/2026 01:58:36 (CET, dossier `20261108-015836` ; fusion à 01:58:33) | 00:58:36 | directions OMEGA : S&P 500, Dow Jones, FTSE 100, DAX et Hang Seng lisent leurs sociétés de la table des acteurs (11,9 %, 10,4 %, 4,1 %, 11,4 %, 1,7 % de l'indice au 05/11) avec un sens ; la largeur sectorielle est publiée (`sector_ignorance`), lue par aucun moteur (addendum 97) ; effet au premier passage de la tâche des positions, lancée à la main le 08/11 à 02:02:56 CET : le Dow seul (4 sociétés, sans largeur), iShares répondant HTTP 403 au serveur (addendum 99) | v1 et v2 |
| Nvidia ; fonderies ; S&P 500 et Dow par SPDR avec une référence GICS datée (#213) | `a0fb07b` | 08/11/2026 02:47:50 (CET, dossier `20261108-024750` ; fusion à 02:47:28) | 01:47:50 | directions OMEGA : l'action NVDA lit le silicium et l'hafnium (prix mondial) ; le S&P 500 (SPY, 503 valeurs) et le Dow (DIA, 30) lisent leurs sociétés de la table des acteurs, Nvidia comprise, avec les secteurs de la référence du 05/11/2026 ; contrôle sur le serveur après la tâche des positions lancée à la main juste après le déploiement : couverture 0,1885 et 0,1247 (addenda 98, 99) | v1 et v2 |
| Ignorance d'OMEGA lue par les deux moteurs ; Almonty sans pays de production (#214) | `ceca360` | 08/11/2026 22:18:50 (CET, dossier `20261108-221850` ; fusion à 22:17:53) | 21:18:50 | taille v2 : la part inconnue d'OMEGA est son ignorance (lecture « intelligence ») ; confiance v1 : −0,2 × ignorance d'OMEGA (direction complète) ; REMX : Almonty sans direction de substitution (addendum 100) | v1 et v2 |
| Hang Seng en observation (#215) | `f024567` | 08/11/2026 23:00:54 (CET, dossier `20261108-230054` ; fusion à 23:00:49) | 22:00:54 | aucune entrée des moteurs : la fiche mensuelle du Hang Seng est publiée en observation, hors des directions d'OMEGA (addendum 101) | — |
| Séries de l'étude multi-blocs dans l'archive des prix ; test de la veille Access2Markets (#216) | `79c3fa9` | 11/11/2026 05:00:42 (CET, dossier `20261111-050042` ; fusion à 04:59) | 04:00:42 | aucune entrée des moteurs : Sensex, BIST 100, TAIEX, Halyk Bank et Kazatomprom rejoignent l'univers déclaré de l'archive, rattrapés en entier au passage nocturne suivant (addendum 102) ; CI non exécutée (quota de minutes Actions épuisé jusqu'au 13/12), contrôles lancés en local | — |
| Étude multi-blocs : blocs économiques, V-Dem, calcul, signal d'OMEGA par pays ; Hong Kong dans l'ensemble chinois (#217) | `d43045e` | 11/11/2026 06:49:05 (CET, dossier `20261111-064905`) | 05:49:05 | directions OMEGA : « Hong Kong » désigne la Chine dans `omega_zones` (liens du graphe vers les producteurs, contrôles à l'exportation, localisation des articles) ; effet possible à la première publication des directions qui suit, sur les deux moteurs ; le reste n'est pas une entrée des moteurs (blocs économiques sans engagement d'alliance, signal par pays écrit pour l'archive, étude non calculée) (addendum 103) | v1 et v2 |
| O3, premier lot ; profils de capacité ; zones des lieux ; chaîne des semi-conducteurs (#218, #219, #220, #221) | `ef6e84d`, `16c27fb`, `58df7d4`, `acb5cfa` | 11/11/2026 23:08:11 (CET, dossier `20261111-230811` ; fusions à 09:38, 11:14, 11:48 et 12:22, déploiement après la clôture américaine) | 22:08:11 | directions OMEGA : une preuve par théâtre et par sens, force en « ou bruité » bornée, composantes et moteur dominant publiés (#218, addendum 104) ; un lieu infranational prend la zone de son pays, Hong Kong compris (#220, addendum 106). Rejeu sur le graphe du 11/11 08:15 UTC : 50 actifs orientés avant et après, aucune direction changée ; moteurs dominants : théâtre US 36, GB 5, mer Rouge 3, FR 2, guerre d'Ukraine 2, fond des intrants 1, PK 1. Exécution des deux carnets : 12 positions, au plus 2 par moteur dominant, plafonds par couche du v1 4/6/3, réexamen des refus faute de place (#218). Profils (#219, addendum 105) : aucun réglage écrit (`tradebot:profile` vide, relevé de l'auteur à 23 h), profil Équilibre, identique aux plafonds de la #218 ; empreintes du cache des décisions changées (chaque décision en cache manquée une fois). Vague du marché et du SOXX, référence de la chaîne (#219 à #221) : observation, aucune entrée | v1 et v2 |
| Histoires de conflit et guerre mesurée ; vague baissière retirée (#222) | `98cac51` | 12/11/2026 23:00:41 (CET, dossier `20261112-230041` ; fusion à 23:00:37, après la clôture américaine) | 22:00:41 | directions OMEGA : une histoire de conflit ou de crise diplomatique n'atteint les actions de son pays qu'en guerre mesurée (addendum 108). Rejeu sur le graphe du 12/11 21:32 UTC : 25 actifs orientés avant, 20 après ; BP, FTSE, LIN, RIO et SHEL perdent leur direction (−0,814, théâtre GB, pays sans guerre mesurée) ; moteurs dominants restants : mer Rouge 11, PK 6, guerre d'Ukraine 2, fond des intrants 1. Le théâtre US n'était déjà plus dominant sur ce graphe (l'inculpation d'`evt_9030` ne l'était plus avant le déploiement). Profil offensif « vague baissière » retiré : aucune entrée (profil Équilibre) | v1 et v2 |
| Crise politique selon l'étude multi-blocs, P8 (#223) | `5443b7c` | 14/11/2026 08:33:30 (CET, dossier `20261114-083330` ; fusion à 08:33:22, un samedi, marchés fermés) | 07:33:30 | directions OMEGA : une crise politique n'oriente plus les actions de son pays en Chine, Allemagne, France, Royaume-Uni, Hong Kong, Japon, Corée du Sud et Taïwan ; sa preuve passe à l'ignorance (`POLITICAL_CRISIS_IGNORANCE`, addendum 103). Turquie, Inde, Kazakhstan, États-Unis et pays hors de l'étude : inchangés. Canal de l'offre : inchangé | v1 et v2 |
| Tous les pays dans la table des lieux (#224) | `b12288e` | 14/11/2026 09:05:20 (CET, dossier `20261114-090520` ; fusion à 09:05:16, un samedi, marchés fermés) | 08:05:20 | localisation des événements de l'Oracle et du graphe d'OMEGA : environ 100 pays de plus reconnus (fiches françaises, avis américains, membres de l'ONU) ; Guinée-Bissao et RDC (en anglais) ne sont plus rattachées à la Guinée et au Congo ; homonymes (Chad, Jordan, Dominique, Maurice, Grenade, Salvador) sans pays sans confirmation (addendum 109). Les événements des pays ajoutés atteignent producteurs et actifs exposés (O2) et les théâtres d'O3 ; événements déjà créés : inchangés | v1 et v2 |
| Histoire sans lieu, événement sans lieu (#225) | `ab32cc8` | 14/11/2026 09:32:18 (CET, dossier `20261114-093218` ; fusion à 09:32:08, un samedi, marchés fermés) | 08:32:18 | détecteur : un article sans lieu reconnu ne forme aucune histoire ; Oracle et graphe d'OMEGA : un événement sans lieu n'est lié à rien (plus de liens causaux depuis « Global ») (addendum 110). Histoires « Global » déjà actives : encore dans le graphe jusqu'à leur fermeture (seconde bascule, à dater) | v1 et v2 |
| Fermeture des histoires « Global » (addendum 110) | `ab32cc8` (données) | 14/11/2026 09:49:09 (CET, horodatage de la sauvegarde `oracle_signals.db.avant-addendum110-20261114-094909`, un samedi, marchés fermés) | 08:49:09 | 138 histoires de presse actives situées « Global » fermées (`status = 'resolved'`), ouvertes depuis le 03/07/2026 ; capteurs non touchés. Elles quittent le graphe d'OMEGA à sa reconstruction suivante (toutes les 15 minutes) | v1 et v2 |
| Apaisement conclu (#226) | `2dfd246` | 14/11/2026 13:36:12 (CET, dossier `20261114-133612` ; fusion à 13:36:09, un samedi, marchés fermés) | 12:36:12 | détecteur : un cessez-le-feu, une trêve ou un accord de paix conclus, des sanctions levées ne nourrissent plus les histoires de conflit, de sanctions ni de crise diplomatique ; le validateur rejette ces histoires (addendum 111). Archive des prix : sept changes ajoutés, sans entrée du Trade-Bot | v1 et v2 |
| Poids conflit → marchés selon l'étude par canaux (#228) | `89c8c21` | 15/11/2026 05:58:32 (CET, dossier `20261115-055832` ; fusion à 05:58:24, un dimanche, marchés fermés) | 04:58:32 | score de résonance d'OMEGA : seul un conflit reçoit le poids de la matrice (0,75) ; un conflit ne propage plus de résonance vers la volatilité, les hydrocarbures, les valeurs refuges ni les actions mondiales ; un lien marqué absent est ignoré (addendum 111). Entrée de la couche géopolitique du v1, lecture archivée du v2 | v1 et v2 |
| Langue des mots-clés et gentilés de tous les pays (#231) | `6be07e5` | 15/11/2026 07:44:02 (CET, dossier `20261115-074402` ; fusion à 07:43:33, un dimanche, marchés fermés) | 06:44:02 | détecteur d'événements de l'Oracle : un mot-clé ne compte que dans un article de sa langue mesurée (langue incertaine : comme avant) ; gentilés de 209 pays en français et en anglais (Wikidata, 15/11/2026) ; un gentilé dans un nom de mer ou de continent ne désigne aucun pays. Histoires de l'Oracle et graphe d'OMEGA (addendum 113) | v1 et v2 |
| Accidents et complots hors des conflits (#232) | `339f6f3` | 23/11/2026 14:21:35 (CET, dossier `20261123-142135` ; fusion à 14:20:54, un lundi : Bourses européennes ouvertes, New York pas encore) | 13:21:35 | détecteur d'événements de l'Oracle : un conflit lu seulement par un terme faible et un acteur armé n'en est pas un quand l'article rapporte un accident ou un projet d'attaque ; un appareil abattu ou intercepté n'est pas un accident. Histoires de l'Oracle et graphe d'OMEGA (addendum 114) | v1 et v2 |
| Lecture du russe (#233) | `c72d262` | 23/11/2026 15:24:41 (CET, dossier `20261123-152441` ; fusion à 15:23:46, un lundi : Bourses européennes ouvertes, New York ouvre à 15:30, six minutes après) | 14:24:41 | détecteur d'événements de l'Oracle : les articles russes sont lus (formes de base par pymorphy3, lieux russes, mots-clés russes validés) ; histoires de l'Oracle et graphe d'OMEGA (addendum 115) | v1 et v2 |
| Russe : qui parle, qui frappe, où (#234) | `1003a5f` | 24/11/2026 02:38:48 (CET, dossier `20261124-023848` ; fusion à 02:38:32, un mardi, de nuit : Bourses européennes et New York fermées, Tokyo et Hong Kong ouvertes) | 01:38:48 | détecteur d'événements de l'Oracle, articles russes : ni le lieu de la parole, ni l'attaquant, ni la nationalité d'un acteur armé ne situent l'article ; « война » terme faible ; un État acteur armé (adjectif national devant une attaque, pays sujet d'un verbe d'attaque conjugué) ; pont de Crimée. Histoires de l'Oracle et graphe d'OMEGA (addendum 116) | v1 et v2 |
| Oblasts et localités russes ; Kherson lieu de théâtre (#235) | `b6809b9` | 24/11/2026 14:29:26 (CET, dossier `20261124-142926` ; fusion à 14:29:06, un mardi : Bourses européennes ouvertes, New York ouvre à 15:30, une heure après) | 13:29:26 | détecteur d'événements de l'Oracle : articles russes situés par les oblasts et localités de Russie et d'Ukraine (toutes formes attestées), territoires disputés au lieu de théâtre, Kherson lieu de théâtre dans toutes les langues ; histoires de l'Oracle et graphe d'OMEGA (addendum 117) | v1 et v2 |
| Lieu de l'action dans toutes les langues : attaquant, institutions, mort, menace (#236) | `29a1c18` | 27/11/2026 13:37:28 (CET, dossier `20261127-133728` ; fusion à 13:37:10, un vendredi : Bourses européennes ouvertes, New York ouvre à 15:30) | 12:37:28 | détecteur d'événements de l'Oracle : ni l'attaquant ni la nationalité d'un acteur armé ne situent l'article (anglais, français, russe) ; le pays d'une institution ne situe pas un conflit ; une menace n'est pas un acte ; en russe, une mort exige un mot d'attaque ; histoires de l'Oracle et graphe d'OMEGA (addendum 118) | v1 et v2 |
| Registre mondial des lieux, média en fin de titre, guerres passées (#237) | `7878722` | 28/11/2026 04:04:52 (CET, dossier `20261128-040452` ; fusion à 04:04:30, un samedi : Bourses fermées) | 03:04:52 | détecteur d'événements de l'Oracle : les articles en écriture latine sont situés par le registre mondial des lieux (GeoNames, 15 000 habitants, divisions de premier niveau) ; homonyme au plus peuplé s'il l'est 1,67 fois plus et au moins aussi connu ; le nom du média en fin de titre ne situe plus ; une guerre passée n'est pas un acte ; « foils », « foiling » sont des projets d'attaque ; histoires de l'Oracle et graphe d'OMEGA (addendum 119) | v1 et v2 |
| Cours des positions, CSI300, SFRX ; catalogues SEC et Yahoo de la recherche (#238) | `2e61b4d` | 28/11/2026 08:22:58 (CET, dossier `20261128-082258` ; fusion à 08:22:28, un samedi : Bourses fermées) | 07:22:58 | Trade-Bot : une position ouverte n'est gérée (stops, horizon, sorties) qu'avec un cours de sa séance d'ouverture ou d'une séance suivante ; le CSI300 est coté par le relevé AkShare du module économique (cours, ouverture d'un ordre différé) ; une recherche validée peut être révoquée (retrait de SFRX, daté à son exécution). Recherche de tickers : catalogue SEC téléchargé chaque jour, Yahoo en seconde source, candidats seulement sur une place du calendrier du bot, après quarantaine et validation (addenda 120 et 121) | v1 et v2 |
| Retrait de SFRX de l'univers du Trade-Bot (décision de l'auteur, addendum 120) | commande serveur | 28/11/2026 08:26:42 (CET, journal du Trade-Bot : registry / REJECT, `revoked: true` ; fiche du registre : `validation_revoked_at`) | 07:26:42 | univers du bot : SFRX (0,0026 $, validée le 24/10) n'est plus évaluée, au plus 5 min après (cache du registre de chaque processus) ; l'Investo-Meter la suit toujours | v1 et v2 |
| Catalogue SEC : changements inconnus plutôt que zéro ; rejet idempotent (#239) | `40c5457` | 29/11/2026 13:16:59 (CET, dossier `20261129-131659` ; fusion à 13:16:57, un dimanche : Bourses fermées) | 12:16:59 | aucune (rapport des mises à jour du catalogue SEC, second rejet sans effet ; l'âge du relevé AkShare, toujours lu, est inchangé) | — |
| Territoires rattachés à leur État, repères de souveraineté, villes des territoires au registre (#240) | `f65806e` | 29/11/2026 15:26:32 (CET, dossier `20261129-152632` ; fusion à 15:08:31, un dimanche : Bourses fermées) | 14:26:32 | détecteur d'événements de l'Oracle : un territoire compte pour son État (Nouvelle-Calédonie, Polynésie, Antilles, Mayotte, La Réunion : France ; Groenland : Danemark ; Porto Rico : États-Unis ; Curaçao : Pays-Bas ; Macao : Chine ; Malouines, Chagos, Gibraltar : Royaume-Uni ; Sahara occidental : Maroc ; îles Cook, Niue : Nouvelle-Zélande) ; villes des territoires au registre mondial ; homonymes d'un même État : cet État ; le repère de souveraineté n'entre dans aucun calcul ; histoires de l'Oracle et graphe d'OMEGA (addendum 122) | v1 et v2 |
| Souverainetés contestées (ONU), Karabakh ; faux signaux ; résumés communs (#241) | `4b42614` | 29/11/2026 21:57:15 (CET, dossier `20261129-215715` ; fusion à 21:57:10, un dimanche : Bourses fermées) | 20:57:15 | détecteur d'événements de l'Oracle : Karabakh compté pour l'Azerbaïdjan seul ; Golan pour la Syrie, Abkhazie et Ossétie du Sud pour la Géorgie, Transnistrie pour la Moldavie, Chypre du Nord pour Chypre ; ces lieux lus en russe ; « crash » et « effondrement » seuls ne font plus un choc de marché, ni « effondrement » un événement systémique ; concours de beauté, élections professionnelles et internes des organisations internationales ne sont plus des élections ; « midterms » : les États-Unis ; code postal français : la France ; collecte : un résumé commun à trois titres différents d'un relevé reste absent ; histoires de l'Oracle et graphe d'OMEGA, dont le lien des chocs de marché au Fear & Greed (addenda 123 à 125) | v1 et v2 |
| Krach anticipé ; signaux faibles de l'Investo-Meter fondés sur le module (#242) | `05ad633` | 30/11/2026 00:13:01 (CET, dossier `20261130-001301` ; fusion à 00:12:53, un lundi, de nuit : Bourses fermées, Tokyo ouvre à 01:00) | 29/11 23:13:01 | détecteur d'événements de l'Oracle : un krach redouté, parié ou annoncé n'est plus un choc de marché (histoires et lien au Fear & Greed dans OMEGA) ; Investo-Meter : signaux structurels sans compte ni tendance fabriqués, panneau des signaux faibles par secteur lu dans le module des signaux faibles (`med.sector_share`) ; briefing quotidien repris par le dossier du Trade-Bot (addenda 126 à 128) | v1 et v2 |
| Lieu par une personnalité inscrite au Politico-Meter (#243) | `43c13e8` | 30/11/2026 01:31:36 (CET, dossier `20261130-013136` ; fusion à 01:31:29, un lundi, de nuit : Bourses européennes et New York fermées, Tokyo ouverte) | 00:31:36 | détecteur d'événements de l'Oracle : un titre sans lieu qui nomme des personnalités inscrites d'un seul pays est situé dans ce pays (élection, crise politique, troubles, choc de marché, énergie ; pas les conflits, crises diplomatiques ni sanctions) ; histoires de l'Oracle et graphe d'OMEGA (addendum 129) | v1 et v2 |
| Jour en cours des parts de presse, borne basse des comptes, retrait des événements que la lecture ne donne plus ; Delta ; majuscule des personnalités (#244) | `523398c` | 30/11/2026 16:10:38 (CET, dossier `20261130-161038` ; fusion à 03:07:07, un lundi : Bourses européennes et New York ouvertes) | 15:10:38 | signaux faibles : le jour en cours d'une part de presse (secteurs, thèmes, ton) ne compte qu'à la moitié du volume habituel ; le compte du jour en cours (rythme des mesures d'État, nouveaux nœuds d'OMEGA) n'est lu que s'il atteint déjà un niveau en hausse ; l'événement du dernier jour relu que la lecture ne donne plus est retiré. Effet : compte des signaux actifs et extrêmes d'OMEGA, signaux faibles par secteur du compte rendu de l'Investo-Meter. Détecteur d'événements de l'Oracle : un mot-clé de personnalité en alphabet latin doit porter ses majuscules (addendum 130) | v1 et v2 |
| Médianes du jour en cours à la moitié des relevés ; mots dérivés des personnalités (#245) | `d084fab` | 01/12/2026 17:35:09 (CET, dossier `20261201-173509` ; fusion à 17:34:54, un mardi : Bourses européennes fermées depuis 17:30, New York ouverte) | 16:35:09 | signaux faibles : le jour en cours d'une médiane du jour (transit AIS, indice logistique et composantes, ports, marchés) n'est enregistré qu'avec la moitié de ses relevés habituels ; effet : compte des signaux actifs et extrêmes d'OMEGA. Détecteur d'événements de l'Oracle : un mot-clé accentué compte en minuscules au début d'un mot dérivé (« mélenchoniste ») (addendum 131). Retrait de 11 actifs et extrêmes non confirmés (11/10 au 24/11) à 19:48:28 CET, sans effet sur les entrées | v1 et v2 |
| Corrections rapides : importance en mots entiers, garde judiciaire, Congo, mots faibles ; carte secteur ; accueil (#246) | `e5cf117` | 01/12/2026 21:48:45 (CET, dossier `20261201-214845` ; fusion à 21:48:35, un mardi : Bourses européennes fermées, New York ouverte jusqu'à 22:00) | 20:48:45 | détecteur d'événements de l'Oracle : importance (demi-vie) lue en mots entiers ; mots faibles kill, attacked… avec la garde judiciaire ; « Congo » et « Congolese » tranchés par l'article, l'émetteur, puis l'usage de la langue (addendum 132) ; histoires de l'Oracle et graphe d'OMEGA | v1 et v2 |
| Place ouverte, une position ne prend qu'un cours de la séance en cours (#250, addendum 140) | `c77efd6` | 05/12/2026 01:21:47 (CET, dossier `20261205-012147` ; fusion à 01:21:33, un samedi : Bourses fermées) | 00:21:47 | gestion des positions : stops, horizon et sorties n'utilisent plus, place boursière ouverte, un cours d'une séance antérieure (la clôture de la veille servie par le cache) ; la position attend le cours du jour | v1 et v2 |
| Rendements et indices de volatilité observés, jamais négociés (#251, addendum 142) | `4a7fc4c` | 05/12/2026 23:51:22 (CET, dossier `20261205-235122` ; fusion à 23:51:12, un samedi : Bourses fermées) | 22:51:22 | univers des moteurs : `^IRX`, `^FVX`, `^TNX`, `^TYX`, `^VIX`, `^VIX3M` ne déclenchent aucune décision, ne sont ni candidats du v2, ni décidés, ni ouverts (ordres en attente compris) ; leur tension reste lue et compte dans le stress global ; bulletin d'OMEGA : domaines « taux » et « volatilité » au lieu d'« actions » | v1 et v2 |
| Risques des matériaux datés, lus par OMEGA jusqu'à 3 h ; collecte horaire qui s'arrête proprement (#252, addendum 144) | `5492625` | 06/12/2026 22:28:49 (CET, dossier `20261206-222849` ; fusion à 22:28:33, un dimanche : Bourses fermées) | 21:28:49 | graphe d'OMEGA : un risque de matériau se lit avec sa date, jusqu'à 3 h (au-delà, matériau absent, dit dans `meta.flux_risk`) ; un score absent est compté, plus avalé ; collecte : clés les plus anciennes d'abord, arrêt propre à la limite de temps, durée de vie 3 h au lieu de 2 h (lue aussi par le dossier du v1) | v1 et v2 |
| Étapes du calcul des risques des matériaux chronométrées et bornées à 60 s ; données du matériau collectées une fois (#253, addendum 144) | `12989d5` | 07/12/2026 18:26:37 (CET, dossier `20261207-182637` ; fusion à 18:26:24, un lundi : Bourses européennes fermées, New York ouverte ; workers redémarrés à 18:27:17) | 17:26:37 | risques des matériaux : une étape de plus de 60 s laisse son indicateur absent pour l'heure ; production, gouvernance et prix réutilisés une heure entre les trois régions d'un matériau | v1 et v2 |
| Signal médias calculé une fois par matériau pour ses trois régions (#254, addendum 144) | `2df2bb6` | 07/12/2026 22:49:49 (CET, dossier `20261207-224949` ; fusion à 22:49:35, un lundi : Bourses fermées) | 21:49:49 | risques des matériaux : le signal médias, indépendant de la région, est réutilisé une heure entre les trois régions d'un matériau, délai dépassé compris | v1 et v2 |
| Vérité thermique d'OMEGA (S1 de l'audit satellite, § 9.5 ; PR globale #255) | `150cbf8` | 11/12/2026 02:07:42 (CET ; fusion à 02:06, un vendredi : Bourses fermées) | 01:07:42 | OMEGA : `thermal_total` absent avec sa raison au lieu de 0,0 ; dimension « environnement » sans lecture tant qu'une nouvelle série n'est pas en service ; zéros écrits depuis le 02/11 13:00 UTC marqués absents dans la série et l'archive (décision Q1a de l'auteur, 08/12/2026 ; marquage écrit le 11/12/2026 à 15:33:45 UTC) ; l'archive des observations n'est pas réécrite | v1 et v2 |
| Série thermique mondiale d'OMEGA (S28, § 36.3 ; #255) | `150cbf8` | 11/12/2026 02:07:42 (CET, même déploiement) | 01:07:42 | OMEGA : `thermal_world_24h` (NOAA-20 + NOAA-21, monde, 24 h glissantes, lue dans la grille de la carte) entre dans le domaine « environnement », les clés de risque et de confirmation, à la place de `thermal_total` (absent depuis S1) ; série datée du 09/12/2026 (décision Q1b de l'auteur, protocole `omega_thermal_series.md` du même jour) ; gravité inconnue pendant les 48 premières variations ; aucune valeur reconstituée. `sources_ok` : `map:firms:grid` entre au catalogue commun, une source déclarée de plus, comptée saine quand la grille existe | v1 et v2 |
| Masques d'eau des ports contrôlés (S33, § 37.14 ; #255) | `150cbf8` | 11/12/2026 02:07:42 (CET, même déploiement) | 01:07:42 | Ports : méthode `postes_reels_controles` (bassin avec le proche infrarouge sur 120 jours, contrôle contre WorldCover 2021 avant usage, décision Q24 de l'auteur du 10/12/2026) ; un port au masque non validé ou sans masque est absent avec sa raison. Oracle : composante « ports » en échauffement (24 relevés), puis indice des seuls ports validés. Tension du fret : composante « congestion » et indices de zone en attente de 10 jours d'historique de la nouvelle méthode (couverture 0,75 au plus d'ici là). Occupations publiées depuis le 02/11/2026 20:44 UTC sous les masques non validés (18 ports sur 19 ; Jebel Ali gardé) marquées absentes dans `port:occupancy:history`, `series_archive` et les observations des signaux faibles (décision Q25 de l'auteur, 10/12/2026 ; marquage écrit le 11/12/2026 à 15:34:01 UTC) ; l'archive des observations n'est pas réécrite | v1 et v2 |
| Brief DS_Agent jusqu'aux deux moteurs (Q12, § 37.21 ; #256) | `5ed161e` | 11/12/2026 16:16:32 (CET ; premier brief complet à 16:27:17 ; un vendredi : Bourses européennes et New York ouvertes) | 15:16:32 (premier brief complet : 15:27:17) | v1 : `causal_intelligence.ds_agent_brief` porte le brief français de DS_Agent (500 caractères au plus) au lieu d'une chaîne vide, ou se dit absent avec sa raison. v2 : l'extrait du dossier lu par l'arbitre (strate B) porte le même objet. Décision Q12 de l'auteur du 11/12/2026 | v1 et v2 |
| Ports dans l'indice de stress logistique (S37, § 37.19 ; code déployé avec la #256, `5ed161e`, le 11/12/2026 à 16:16:32 CET) | `5ed161e` | à relever : première valeur de `ports_congestion` | à relever | LSI : composante `ports_congestion` (0,15, les autres ×0,85 ; décision Q26 de l'auteur du 11/12/2026). Oracle : composante « ports » hors du composite « approvisionnement » dès que le LSI compte les ports. Le LSI reste hors de la conviction du moteur v2 (observation) ; il atteint les deux moteurs par l'Oracle | v1 et v2 |
| Vérité de la théorie des jeux (addendum 146 ; PR de vérification de l'audit du module, #259, et Delta en intervalle, #260) | `0473355` | 13/12/2026 17:12:14 (CET, même déploiement que la #258) | 16:12:14 | Théorie des jeux : équilibre principal et `game_value` vrais (4 scénarios sur 5 publiaient un faux équilibre) ; `delta_signals` à `None` pour un acteur non observé (fin des Delta tirés de distributions écrites en dur : `deviating_actors` du v1, `nash_deviation_max` de l'Oracle) ; `overall_risk` « undetermined » sous ignorance dominante ou sans niveau lu (le composite « théorie des jeux » de l'Oracle écarte ces scénarios ; le classement du dossier du v1 aussi) ; `ds_confidence` redéfinie (lue par les LLM seulement) ; `game_theory:aggregate:*` à `None` au lieu de 0,0 / « low ». Moindre engagement des preuves : `escalation_belief` (+0,00 à +0,09), `escalation_plausibility` et `ds_ignorance` (jusqu'à +0,43) changent quand une entrée manque, entrées du moteur v2 (`v2_inputs.py`) ; `data_coverage` inchangée. Couplage économique (C8) : sans commerce bilatéral mesuré (cache `comtrade:bilateral` sans écrivain), plus de modificateur de gains tiré de constantes : les matrices d'Ormuz, Taïwan, Cachemire et du levier chinois reviennent à leurs gains nominaux plus les modificateurs des données, d'où des équilibres et des Delta qui peuvent changer | v1 et v2 |
| Delta contre l'équilibre à réponse quantale (addendum 146, #261) | `8926653` | 14/12/2026 01:30:16 (CET, dossier `20261214-013016`, `meta.json` écrit à 01:31:03 ; un lundi : Tokyo ouvert depuis 01:00, Europe et New York fermées) | 00:30:16 | Théorie des jeux : le Delta n'est publié que si l'indice de rationalité λ, estimé sur l'état calme de référence, vaut au moins 1 et que l'écart résiduel au calme reste sous 0,2 ; Ormuz, Taïwan et le levier chinois, non calibrés, n'ont plus de Delta. Entrées touchées : voie v1 (acteurs déviants), Oracle (`nash_deviation_max`) ; le moteur v2 ne lit pas le Delta (addendum 146) | v1 et v2 |
| Calcul horaire des risques des matériaux : délai de yfinance tenu, calcul borné à 180 s, limite souple arrêtée proprement, cours d'une heure (#258, addendum 145) | `0473355` (déploie les #258, #259 et #260 depuis `288991f`) | 13/12/2026 17:12:14 (CET, dossier `20261213-171214`, `meta.json` écrit à 17:12:51 ; un dimanche : Bourses fermées) | 16:12:14 | risques des matériaux : un calcul de plus de 180 s est abandonné, et sa clé garde sa dernière mesure datée ; passages plus souvent complets, donc clés plus fraîches. Le délai de yfinance tenu et les cours d'une heure ne changent aucune valeur (un processus neuf par passage, addendum 145, § 9) | v1 et v2 |
| Audit fonctionnel, lots 1 et 2 (#265) : file RAG retirée, mise à jour INSEE, pages ; collecte RSS par paquets, flux les moins récents d'abord, avec un budget de temps | `2595c26` | 17/12/2026 03:11:02 (CET, dossier `20261217-031102`) | 02:11:02 | Aucune méthode d'entrée changée. La collecte RSS va au bout de la liste des flux : 12 236 articles entrés le 17/12, contre 3 700 à 5 000 les trois jours précédents (relevé A19). Les mesures de presse lues par OMEGA et par les moteurs reçoivent donc plus de matière. La #265 annonçait qu'aucune entrée ne changeait : c'est vrai des méthodes, pas des volumes. L'INSEE n'est lu par aucun des deux moteurs | v1 et v2 |
| Audit fonctionnel, lot 3 (#266) : délai de démarrage des processus du pool porté à 30 s ; messages du journal | `a9210bc` | 18/12/2026 00:18:17 (CET, dossier `20261218-001817`) | 17/12 23:18:17 | Aucune entrée. Infrastructure : plus aucun processus de `geopol-worker` tué au démarrage le 18/12, contre 266 à 1 901 par jour les quatre jours précédents (A20). Moins de passages d'OMEGA perdus de ce fait | v1 et v2 |
| Audit fonctionnel, lot 4 (#267) : planificateur allégé pour cinq tâches lues par les seules pages (accueil, alertes, carte) ; durées de vie des caches | `dafb727` | 18/12/2026 21:35:31 (CET, dossier `20261218-213531`) | 20:35:31 | Aucune entrée. Moins de charge dans `geopol-worker`, où tourne OMEGA | v1 et v2 |
| C1 (audit fonctionnel, § 7, B2.9) : `geopol-worker` avec un seul processus enfant au lieu de trois, par le fichier de réglage `/etc/systemd/system/geopol-worker.service.d/zz-concurrence-audit.conf` | réglage du serveur | 19/12/2026 00:40:47 (CET, redémarrage de `geopol-worker` ; un processus enfant vérifié) | 18/12 23:40:47 | Aucune méthode. Jusque-là, OMEGA tournait sous freinage mémoire : 491 s pour une médiane de 206 s, et 114 passages tués en 7 jours (A20, A23). Ses passages devraient être plus courts et moins souvent tués : sorties plus fraîches pour les deux moteurs | v1 et v2 |
| Audit fonctionnel, lot 5 (#268) : collecte RSS bornée par une échéance de 1 440 s, limite souple respectée ; enfant du profil `data` recyclé au-delà de 2 Go ; indicateurs « France » et route des séismes sans valeur fabriquée ; niveaux du journal | `18de49a` | 20/12/2026 04:41:19 (CET, dossier `20261220-044119`) | 03:41:19 | Aucune méthode d'entrée changée. La collecte RSS s'arrête avant d'être tuée et reprend les flux reportés en tête : plus de flux lus par passage attendus, à mesurer. Les tâches de `geopol-data-worker` (risques des matériaux, cours) tournent dans des enfants recyclés au-delà de 2 Go : moins de freinage attendu, donc des passages plus souvent complets. Les indicateurs « France » et la route des séismes ne sont lus que par les pages | v1 et v2 |
| Audit fonctionnel, lot 6 (#270) : l'Archiviste. Reclassification des sections par lots validés et reprise ; contexte temporel calculé par le pré-calcul lui-même, sources en échec déclarées ; requête des personnalités réparée ; formateurs sans part de sentiment inventée ; recherche plein texte interrompue déclarée | `00d85fd` | 20/12/2026 05:38:39 (CET, dossier `20261220-053839`) | 04:38:39 | **Entrées changées.** OMEGA : les sections de l'Archiviste passent progressivement aux détecteurs de la version 2 (accents, mots entiers), sur lesquels il filtre ses recherches de précédents par classe d'actifs. La bascule s'achève quand `user_version` vaut 2 (contrôle L6), après au moins deux passages du pré-calcul. Une recherche interrompue par la limite souple n'est plus lue comme une absence de précédent. Investo-mètre et Oracle : le contexte temporel de l'Archiviste leur parvient désormais. Il était absent depuis au moins 30 jours (A18, A24) ; il ne porte une part de sentiment que mesurée | v1 et v2 |
| Audit fonctionnel, lot 6 bis (#271) : messages sociaux du contexte temporel de l'Archiviste (la requête nommait des colonnes absentes de `social_posts`) | `4d347cd` | 20/12/2026 06:01:32 (CET, dossier `20261220-060132`) | 05:01:32 | **Entrées changées.** Le contexte temporel de l'Investo-mètre et de l'Oracle reçoit les messages sociaux, absents depuis la création de la requête. Les clés en cache, calculées à 05:51, ne sont recalculées qu'à partir du passage de 12:45 (une clé de moins de 3 heures est sautée) ; un calcul à la demande dans le site les inclut dès le déploiement | v1 et v2 |
| Audit fonctionnel, lots 7 et 8, et Investo-mètre (#272) : sources que le code privait de données ; taux souverains datés, successeur du TED, OpenSanctions et menaces APT en données réelles ; pays d'exposition expliqués | `13acabd` | 21/12/2026 01:26:32 (CET, dossier `20261221-012632`) | 00:26:32 | **Entrées changées.** Lot 7 : séries de presse de RESONANCE réparées (articles non analysés écartés), requêtes GDELT des matériaux, Comext par l'API de diffusion. Lot 8 : taux souverains en points datés (Bund quotidien de la Bundesbank ; écart OAT-Bund entre points comparables, transmis au détecteur de divergence ; momentum du 10 ans sur une même série ; plus de ^IRX en 2 ans ; moyennes mensuelles de l'OCDE à part, dans les plafonds d'OMEGA à moins de 62 jours ; nœud obligataire 9F d'OMEGA seulement sur un taux mesuré) ; successeur du TED (DCPF3M − DTB3, seuils calés) dans le groupe FRED « risque », la divergence et la théorie des jeux (qui lisait 0,09, la valeur de 2022) ; OpenSanctions en repli réel du résumé des sanctions quand moins de trois listes directes répondent, sévérité absente au lieu de « Élevée ». Précurseurs : mesure seule, aucun moteur. Investo-mètre : affichage seul | v1 et v2 |
| Audit du site en ligne, lot 9 (#273) : sanctions, corruption, bandeau, contrats chinois, préférences | `def4a76` | 21/12/2026 01:37:24 (CET, dossier `20261221-013724`) | 00:37:24 | **Entrée changée.** Résumé des sanctions (`sec:sanctions:summary`, lu par `decision_framework`, `ticker_discovery` et la composante politique de l'Oracle) : une liste directe en retard (délai commun de 30 s) est déclarée en retard et les autres gardent leurs entrées ; avant, l'erreur de délai faisait échouer la consolidation, la tâche planifiée ne rafraîchissait plus la clé (expiration après 6 h). Corruption, bandeau économie, règlements AKShare, préférences : affichage seul | v1 et v2 (sanctions) |
| Audit du site en ligne, S1 et S7 (#274) : une anomalie radio porte la valeur de son dernier relevé ; l'Oracle ne publie plus de scénarios écrits d'avance | `befb214` | 21/12/2026 19:18:50 (CET, dossier `20261221-191850`) | 18:18:50 | **Entrées changées.** OMEGA (preuve radio) et Oracle (composante « événements ») : la valeur d'une anomalie radio est celle de son dernier relevé, au lieu du maximum, dès la relecture suivante de chaque événement (relevé en ligne : événements mis à jour à 19:21, 0,715 pour « modéré » ; ceux d'avant le déploiement gardent leur maximum jusqu'à leur relecture ou leur expiration). Oracle : plus de scénarios écrits d'avance sans modèle de langue ; les croyances, lues par les deux moteurs, ne changent pas. Dossier du méta-analyste (v1) : texte des scénarios lu, probabilité absente non lue 0 ; v2 ne lit pas les scénarios | v1 et v2 (OMEGA, Oracle) ; v1 seul pour le dossier du méta-analyste |
| Audit du site en ligne, S1 (suite) (#275) : alertes de protons, ionosphère et radiations portent leur dernier relevé | `d69b5e9` | 21/12/2026 20:10:34 (CET, dossier `20261221-201034`) | 19:10:34 | **Entrée changée.** Oracle (composante « événements ») : la valeur d'une alerte de protons (SEP), d'un événement ionosphérique ou d'un événement de radiation est celle de son dernier relevé, au lieu du maximum, dès sa relecture suivante ; une discrimination radiation sans valeur publiée ne crée plus d'événement (avant : 0,5). Libellés sans zéros inventés (probabilité SEP, échelles NOAA, flux) | v1 et v2 |
| Dernier tour de l'audit, T2 (#277) : anomalies radio comparées à la station elle-même ; Kp, F10.7 et SEP lus ; états ionosphériques du score de météo spatiale | `1d99e57` | 22/12/2026 01:22:31 (CET, dossier `20261222-012231` donné par l'auteur) | 00:22:31 | **Entrées changées.** OMEGA (preuve radio) et Oracle (composante « événements ») : une anomalie radio compare chaque station à ses propres lectures, au moins 2 stations avec référence ; la confirmation spatiale suit les stations qui voient l'anomalie, 2 régions exigées sans indice géomagnétique ; la perturbation ionosphérique prend sa valeur de l'indice mesuré (Hp60, sinon Kp). Météo spatiale publiée : Kp mesuré (avant : 0 depuis juin 2026), F10.7 et SEP du jour (avant : 41 et 29 jours), sans valeur calme par défaut. v1 seul : score de météo spatiale absent sans Kp ; bonus d'état normal 0, disturbed 20, blackout 50 (avant : toujours 0). Effet attendu : beaucoup moins d'anomalies radio (mesure du 21/12 : 65 confirmées sur 317) | v1 et v2 (radio, Oracle) ; v1 seul (score de météo spatiale) |

Les cinq lignes des 11/12 (S1, S28, S33, Q12, S37) viennent du chantier satellite, mené dans une autre conversation.
Elles reprennent celles de son audit (`Flask/modules/satellite/AUDIT_SATELLITE_2026-12.md`, § 9.5, 36.3, 37.14, 37.19 et
37.21), qui les datait sans modifier ce tableau : la colonne des entrées modifiées mot pour mot, plus les heures des
marquages Q1a et Q25 relevées à son § 37.24. Elles sont reportées ici le 12/12/2026, pour que ce tableau reste la seule
référence du découpage de la période fantôme. S37 se date à la première valeur de `ports_congestion`.

Les quatre lignes des 17 au 19/12 viennent de l'audit fonctionnel (`Flask/AUDIT_FONCTIONNEL_2026-12.md`, §§ 6 et 7).
- **Ce qu'elles changent.** Aucune ne touche la méthode d'une entrée. Elles changent le volume d'articles collectés et
  la fréquence à laquelle OMEGA aboutit : c'est pourquoi elles sont datées ici, pour les deux moteurs.
- **Sources des heures.** Les dossiers de sauvegarde du déploiement, relevés par l'auteur le 19/12. Pour C1, le
  redémarrage de `geopol-worker` (`ActiveEnterTimestamp`).

Les quatre lignes du 21/12 (#272 à #275) viennent de l'audit fonctionnel (lots 7, 8 et 9) et de l'audit du site en
ligne (S1, S5, S7).
- **Sources des heures.** Le dossier et la version de chaque déploiement, lus dans les `meta.json` de
  `/var/backups/geopol-deploy` par l'auteur le 21/12 : `13acabd` dans `20261221-012632`, `def4a76` dans
  `20261221-013724`, `befb214` dans `20261221-191850` ; pour #275 (`d69b5e9`), le dossier `20261221-201034` donné par l'auteur. Aucun
  retour arrière (`rolled_back` faux) pour les trois premiers.
- **Effet décalé de S1.** Une anomalie radio enregistrée avant le déploiement de #274 garde sa valeur maximale jusqu'à
  sa prochaine relecture ou son expiration. La bascule de cette entrée s'étale donc sur la durée de vie des événements
  radio (demi-vie de 2 jours).

**Arrêt du serveur annoncé (21/12/2026).** L'arrêt était annoncé pour le 22/12/2026 à 00:00 CET. Le serveur répondait
encore ensuite, et #277 y a été déployée à 01:22:31 CET, alors qu'il est déjà supprimé sur l'interface de
l'hébergeur (constat de l'auteur). L'heure réelle de l'arrêt n'est pas relevée. Les décisions prises après le dernier
export et la dernière sauvegarde, décrits ci-dessous, restent sur le serveur seulement.
- **Dernier export du Trade-Bot (E1).** `revue_tradebot_20261221-192525.tar`, à 19:25:25 CET, soit avant #275.
  - Taille : 45,9 Mo. Empreinte sha256 `38f376123d740b5599824c7e6fa7a97b6be641d3db237dbd5d988c25f0a39f5d`, la même
    sur le serveur et sur le poste de l'auteur.
  - L'export ne contient donc pas les décisions prises entre 19:25 CET et l'arrêt.
- **Dernière sauvegarde hors site.** Passage daté 2026-12-21T22:21:40 UTC (23:21:40 CET), 134,5 s, OK, dépôt
  `rclone:gdrive:geopol-backup` :

  | Partie | Instantané | Source |
  |---|---|---|
  | postgres | `8136399f` | 5 106 Mo |
  | sqlite | `1f9b160e` | 12 bases |
  | redis | `ba19efc7` | — |
  | config | `57499740` | — |

  Elle couvre les décisions jusqu'à 23:21 CET environ. La sauvegarde V1 de 20:35 CET (instantané postgres `ad91f2f4`)
  est la dernière dont la restauration a été essayée : 118 tables, `series_archive` complète.
- **Défauts d'entrée connus, non corrigés pendant la période** (`Flask/AUDIT_FONCTIONNEL_2026-12.md`, dernier tour, T2,
  mesurés sur le serveur le 21/12/2026).
  - **Anomalies radio.** Chaque fréquence était comparée aux 10 dernières lignes, venues d'autres stations : environ
    4 anomalies sur 5 venaient du changement de stations entre deux scans.
  - **Kp jamais mesuré.** Il valait 0 dans les 93 signaux de météo spatiale enregistrés depuis juin 2026. Il entrait :
    - dans le score de météo spatiale de v1 (« calme » constant) ;
    - dans la confirmation des anomalies radio (toujours 1 région) ;
    - dans la valeur des événements « perturbation ionosphérique » (0).
  - **F10.7 et probabilités SEP** lus sur la ligne la plus ancienne de leurs fichiers, vieille de 41 et 29 jours au 21/12.
  - **Bonus d'état ionosphérique du score de météo spatiale de v1** : toujours 0, faute de lire les états que le SDR
    publie.
  - Les événements radio passent par OMEGA et l'Oracle : ce défaut touche les deux moteurs de la même façon sur toute
    la série. Le score de météo spatiale ne touche que v1.
  - La correction (#277) est déployée le 22/12/2026 à 01:22:31 CET ; elle est datée dans le tableau ci-dessus.

Le code de P1-c est déployé à 15:13:46 CEST, mais ses deux effets arrivent plus tard, au premier calcul qui suit :
l'ICR au prochain passage de `precompute_real_cost_index` (08:30 et 20:30, heure de Paris ; jusque-là la clé garde
le 100,0 calculé à 06:42), l'ESI au premier `compute_esi` (06:00) après le téléchargement OWID du lundi (04:00), soit
le lundi 19/10/2026 à 06:00 CEST. Heures effectives à relever et à reporter ici.

### Second contrôle sur le serveur (17/10/2026, 14:56 CEST) et correctif P1-c

- **ICR FR et DE** : clés présentes, `icr_index` 100,0 avec `components_available` 0. Le Trade-Bot lit l'ICR
  français : ce 100,0 devenait une tension de 20 dans les deux moteurs (`real_cost` en v1, `icr_tension` en v2).
  **Corrigé** : sans composante, l'indice est `None` et le niveau « INDISPONIBLE » (détection et profils) ; la
  jauge du Quant-Lab affiche « — » au lieu de planter. Reste à comprendre pourquoi FR et DE n'ont aucune
  composante (sources Open Prices, Eurostat, carburants) : à diagnostiquer.
- **ESI** : `energy:owid:g7ru` et `energy:esi:all` absents (TTL -2) un samedi, comme attendu. **Corrigé** : profils
  OWID gardés 8 jours (téléchargement hebdomadaire) ; ils sont annuels et portent leur millésime.
- **Résonance OMEGA** : `omega:resonance:score` existe (TTL 780). L'absence relevée venait de la première écriture
  d'`omega:latest`, publiée avec un niveau provisoire « STABLE » et sans résonance pendant la reconstruction du
  graphe ; le relevé est tombé dans cette fenêtre, et son niveau OMEGA « mesuré » était ce provisoire. **Corrigé
  pour le moteur de motifs** : niveau lu dans `omega:risk_level:last` (final, lu aussi par le Trade-Bot), amplitude
  dans `omega:resonance:score`. **Non corrigé (V2, à dater)** : la heatmap de l'Investo-Meter recopie le niveau
  d'`omega:latest` (`_omega.risk_level`), qui atteint le dossier LLM du Trade-Bot ; elle peut recopier le provisoire.
- **PER prévisionnel** : `forward_pe` absent chez Yahoo, écart `None` : absence honnête.
- **Dossier LLM du Trade-Bot, section énergie** : le résumé cherche `global_score`, `level` et `components` au
  premier niveau de l'ESI, qui est rangé par pays : toujours vide (« disponible » sans contenu). Non corrigé (V2).

## Addendum du 17/10/2026 (3) — ICR France et Allemagne : la source Eurostat

### Cause (vérifiée sur l'API d'Eurostat le 17/10/2026, réponses gardées en `tests/fixtures/`)

Deux défauts cumulés privaient FR et DE de toute composante ; le module comptait alors un indice de 100,0 (P1-c l'a
rendu absent, sans en trouver la cause) :

- **Syntaxe** : la requête demandait les catégories sous la forme `coicop=CP00+CP01+…`. L'API ne renvoie alors
  aucune catégorie ; il faut répéter le paramètre, une catégorie par occurrence.
- **Jeu gelé** : `prc_hicp_midx` (COICOP 1999) s'arrête à décembre 2025, son titre porte « (1996-2025) » et sa
  dernière mise à jour date du 06/02/2026. Le jeu courant est `prc_hicp_minr` (ECOICOP version 2) : dimension
  `coicop18`, ensemble `TOTAL`, « divers » en CP13 (CP12 y désigne les assurances et services financiers). Il publie
  directement le taux de variation annuel (`RCH_A`) ; dernier mois disponible : septembre 2026.

Même la bonne syntaxe sur l'ancien jeu n'aurait donné que des valeurs de décembre 2025, non datées comme telles.

### Corrigé (chaque correction a son test, écrit d'abord et vu en échec sur l'ancien code)

- **Requête et lecture** (`real_cost_index.eurostat_hicp_url`, `parse_hicp_annual`) : `prc_hicp_minr`, taux annuel du
  dernier mois publié, catégories en paramètres répétés ; le mois figure dans la source publiée
  (« Eurostat IHPC ECOICOP v2 (2026-09, variation sur 12 mois) »). Cache renommé (`eurostat:hicp:{cc}:annual:v3`)
  pour ne pas relire l'ancien format.
  Valeurs de septembre 2026 (taux annuels, %) :

  | Pays | Ensemble | Alim. | Logement | Énergie | Santé | Transport | Comm. | Loisirs | Assur. et fin. (CP12) | Divers (CP13) |
  |---|---|---|---|---|---|---|---|---|---|---|
  | FR | 3,4 | 1,5 | 4,3 | 10,1 | 0,9 | 10,1 | 3,2 | 0,0 | 3,9 | 2,3 |
  | DE | 3,3 | 0,4 | 1,1 | −1,9 | 6,0 | 9,8 | 1,5 | 1,5 | 1,7 | 3,3 |

  Le 0,0 % des loisirs en France est une mesure, gardée comme telle. Le détail des assurances, également lu sur l'API,
  n'entre pas dans le calcul : assurances FR 4,4 %, DE 2,1 % ; dont assurance santé FR 2,5 %, DE 8,7 %.
- **Assurances (constat en chemin, de mon fait, corrigé avant fusion)** :
  - ECOICOP v2 scinde l'ancien CP12 « divers » de la COICOP 1999 en CP12 (assurances, dont la complémentaire santé, et
    services financiers) et CP13 (soins personnels, protection sociale, divers) ;
  - la première version de ce lot ne lisait que CP13 : les mutuelles sortaient du calcul ;
  - le poste « divers » est désormais la moyenne des loisirs (CP09) et de l'ancien « divers », c'est-à-dire de la
    moyenne de CP12 et CP13 ;
  - test `test_insurance_and_health_cover_enter_the_misc_component`, en échec sur la première version ;
  - fixture rafraîchie avec la vraie réponse d'Eurostat comprenant CP12.
- **Secours du tableau de bord Eurostat** : il lit `prc_hicp_manr`, gelé lui aussi à décembre 2025. Son inflation
  d'ensemble ne sert plus d'IPC officiel que si sa période a moins de 100 jours ; sinon, avertissement et IPC absent
  (avant : l'inflation de décembre 2025 passait pour l'IPC du jour). Échecs de la source journalisés en
  avertissement, et non plus en débogage.
- **Taux d'effort** (`compute_effort_rate`) : une composante contrainte (logement, alimentation, énergie,
  transport) sans mesure était comptée à 100. Le taux est désormais absent, avec la liste `missing`. Lecteurs
  adaptés : barres du Quant-Lab (« — »), écart entre tranches (`routes_macro`, seulement entre deux taux mesurés),
  contexte de l'Investo-Meter (rien n'est écrit, au lieu de « 0,0 % »).
- **Indice OCDE** : moyenne des seuls pays mesurés ; absent si aucun ne l'est.

### Régression introduite par P1-c (de mon fait), corrigée ici

Depuis P1-c, un pays sans composante a un ICR `None`. La moyenne OCDE additionnait encore tous les pays :
`TypeError` au premier calcul suivant le déploiement de P1-c, à 20:30 CEST le 17/10/2026, sauf calcul forcé avant.
Les clés par pays et l'historique sont écrits avant ce point. La clé `economic:icr:OECD:signals` n'est plus
rafraîchie et disparaît au bout de 14 h ; la tâche renvoie `success: False`. Seule la route macro du Quant-Lab lit
cette clé, le Trade-Bot ne la lit pas. Le test `test_the_oecd_average_uses_measured_countries_only` reproduit l'erreur
sur le code de P1-c.

### Entrée du Trade-Bot modifiée (à dater au déploiement)

L'ICR France (`economic:icr:FR:signals`) devient mesuré dans les deux moteurs : `real_cost` en v1, `icr_tension`
en v2. Avant ce lot, il valait 100,0 (tension 20), puis `None` après le premier calcul suivant P1-c.
Avec les seules réponses Eurostat, sans Open Prices ni carburants (calcul local sur les fixtures) :

| Pays | ICR | IPC officiel | Niveau | Composantes |
|---|---|---|---|---|
| FR | 104,5 | 103,4 | TENSION | 7 |
| DE | 102,2 | 103,3 | STABLE | 7 |

Pour la France, la tension serait d'environ 44 sur l'échelle `_ICR_TENSION_POINTS`.
Sur le serveur, Open Prices et les carburants complètent ou remplacent certaines composantes : la valeur réelle est à
relever après le premier calcul. Heure effective : au premier passage de `precompute_real_cost_index` après le
déploiement (08:30 et 20:30, heure de Paris), ou au calcul forcé. À reporter dans le tableau des dates de bascule.

### Constatés en chemin, non corrigés (à arbitrer)

- **Le « taux d'effort » ne mesure pas un effort** :
  - **le niveau n'est pas en cause** (position de l'auteur du projet, 17/10/2026). Une part contrainte élevée traduit
    une réalité que l'IPC officiel sous-estime : correction de qualité, panier à qualité constante qui ne voit pas
    les nouvelles dépenses obligées (abonnements, mutuelles), recul des remboursements, coût des loisirs. L'ICR est
    construit pour corriger cela ;
  - il somme poids × indice / 100 sur les quatre postes contraints ; le revenu de la tranche (`monthly_net`) n'entre
    pas dans le calcul ;
  - pour le ménage moyen, les poids contraints font 74 %, soit plus que le seuil d'alerte de 60 %, même sans
    aucune inflation. L'alerte « SQUEEZE » est donc allumée en permanence : elle ne peut pas signaler une
    aggravation (crise du gazole, par exemple), ni un relâchement ;
  - les étiquettes ne disent pas ce que la valeur mesure (règle 5) : « dépenses contraintes / revenu » dans le panneau
    du Quant-Lab, « % des dépenses contraintes » dans le contexte de l'Investo-Meter ;
  - les tranches ne diffèrent que par leur coefficient de prix (`price_tier`), pas par leur revenu ;
  - le Trade-Bot ne lit pas cette valeur ; l'alerte atteint le contexte LLM de l'Investo-Meter et les alertes
    utilisateur ;
  - deux voies, qui gardent le niveau :
    - nommer la valeur « part contrainte du budget, pondérée par les prix », et déclencher l'alerte sur sa hausse
      par rapport à la part de base (Σ poids) ou sur un choc d'une composante ;
    - construire un vrai taux d'effort par tranche, à partir des dépenses contraintes en euros (enquête Budget de
      famille de l'INSEE, millésimée), revalorisées par les composantes de l'ICR et non par l'IPC, puis rapportées
      au revenu.
- **Autres lecteurs de jeux Eurostat gelés** (valeurs de 2025 présentées sans date) :
  - `Flask/eurostat/config.py` (`prc_hicp_manr`, tableau de bord `eurostat:eu_dashboard`) ;
  - `Flask/economic/config.py` (`prc_hicp_midx`) ;
  - `Flask/routes_indicators.py` (`prc_hicp_midx`).

  À traiter en V2 ou V3, avec la même règle : jeu courant, période publiée, absence si la période est trop ancienne.

## Addendum du 17/10/2026 (4) — P1 phase 2 : analogues historiques de marché

Décisions de l'auteur du projet (17/10/2026) :

1. **méthode des analogues**, conforme à la visée cliodynamique du système ;
2. **une situation par séance**, périodes calmes comprises : ce sont aussi des situations d'équilibre. Réserve de
   l'auteur sur l'inertie : un marché calme peut être à l'équilibre, ou en attente d'une correction. Exemple actuel :
   les taux du Trésor qui crèvent les plafonds, avec des effets attendus sur la consommation et les taux
   hypothécaires, puis, par récursivité, sur les obligations elles-mêmes ;
3. **franc suisse ajouté à l'archive** (EUR/CHF), valeur refuge par excellence.

### Constat qui a fixé la conception

| Contrainte | Conséquence |
|---|---|
| Sur les 25 dimensions, seules celles qui ne dépendent que des cours se recalculent pour le passé | Indices composites exclus : BED, carry, cascade, LSI, concentration, peur et cupidité, ESI, OMEGA, ICR, PER |
| Ces composites reposent sur des sources jamais archivées (FRED, BOJ, Facteur Z, AIS, presse) | Les recalculer sans elles produirait une autre mesure sous le même nom |
| Une situation historique ne dépasse pas 0,44 de couverture, même en 2018 ; le seuil de comparaison est 0,50 | Aucune ne serait jamais comparée dans l'espace actuel |
| Les règles de classement lisent surtout les composites | Le classement en types de motifs serait dégénéré |

### Réalisé

- **Espace de marché** (`pattern_engine/market_space.py`) : une situation par séance depuis décembre 1998.
  - 22 dimensions calculées depuis l'archive des prix, par le même code pour l'historique et pour le jour :
    - **12 rapides** : VIX et sa structure, S&P sur 5 séances, corrélations SPY/TLT et or/10 ans, rotation
      sectorielle, largeur, petites contre grandes capitalisations, franc suisse, or, dollar, fret vrac sec ;
    - **10 lentes**, la réponse à la réserve sur l'inertie : tendances sur 200 séances (S&P, or, semi-conducteurs,
      BTC, pétrole, dollar, crédit HYG/LQD), niveau du 10 ans, sa variation sur un an, pente 10 ans − 3 mois.
  - Aucune clôture postérieure au jour n'est lue.
  - Une valeur sans donnée est absente, avec sa raison : absent, périmé (plus de 7 jours) ou invraisemblable (taux
    hors de l'échelle en pourcentage).
  - Suites mesurées à T+7, 14, 30 et 90 jours. L'horizon de 90 jours est un ajout, pour les effets lents ; à
    confirmer par l'auteur.
- **Analogues et évaluation** (`pattern_engine/analogues.py`), constantes fixées avant tout calcul sur les données :
  - 20 analogues, espacés d'au moins max(30 jours, horizon) ;
  - les 90 jours qui précèdent la situation sont exclus ;
  - seules comptent les suites connues avant le jour ;
  - la référence est la climatologie : toutes les suites connues, récentes comprises ;
  - score de Brier sur trois issues du S&P (±1 %) ;
  - évaluation glissante depuis 2007, une séance sur cinq, par période, par année et par sous-ensemble : calme
    (VIX < 15), calme avec un 10 ans en hausse d'au moins 1 point sur un an, stress (VIX ≥ 25).
- **Persistance et publication** (`analogues_runner.py`) :
  - tables `market_situations` et `market_analogue_evaluations` ;
  - clés `pattern:analogues:latest` et `pattern:analogues:evaluation` ;
  - routes `/api/patterns/analogues` et `/api/patterns/analogues/evaluation` ;
  - tâche quotidienne à 2 h 10, évaluation le dimanche à 5 h 10 ;
  - une archive illisible est annoncée (`unavailable`), jamais publiée comme un marché calme.
- **Archive** : `EURCHF=X` ajouté à l'univers ; lecture légère des clôtures (`store.closes`).

### Ce qui ne change pas

- **Aucune entrée du Trade-Bot ni d'OMEGA** : rien ne lit les analogues, et un test statique le vérifie (injection
  suspendue jusqu'à preuve). Il n'y a donc rien à dater pour la période fantôme.
- Le franc suisse archivé ne change pas le flux refuge (RFI), qui lit yFinance directement.

### Limites connues, non corrigées

- **Clôtures ajustées** : elles sont révisées a posteriori par les dividendes versés ensuite, ce qui rééchelonne
  légèrement les cours passés. Les rendements et écarts à la tendance en sont à peine affectés.
- **Seuil de bruit** : sur des marchés synthétiques aléatoires, l'habileté vaut environ −0,05 à tous les horizons,
  coût d'une estimation sur 20 analogues seulement. Une habileté réelle doit dépasser 0 malgré ce handicap.
- **Échelle de ^TNX chez Yahoo** non vérifiée depuis cet environnement : si elle n'est pas en pourcentage, les
  dimensions de taux seront marquées « invraisemblable ». La commande de contrôle du serveur le dira.
- **Profondeur réelle de l'archive** non vérifiée : elle détermine la première séance comparable. Contrôle
  serveur, à reporter ici.

## Addendum du 17/10/2026 (5) — ICR : budget réel des ménages et taux d'effort par quintile

Décisions de l'auteur du projet (17/10/2026) :
- vrai taux d'effort en euros, par quintile de revenu EU-SILC ;
- périmètre des dépenses contraintes validé : les charges sont les mêmes pour toutes les familles, avec des proportions
  différentes ;
- poids des profils tirés de l'enquête européenne sur le budget des ménages. L'auteur confirme l'existence de l'étude
  de 2022 ; les tableaux Eurostat interrogés s'arrêtent à la vague 2020 ;
- assurance santé dans « santé », parce que cette dépense dépend entièrement des pouvoirs publics ;
- États-Unis : non disponible jusqu'au connecteur BLS, à créer après ce chantier ;
- horizon de 90 jours des analogues (P1 phase 2) validé.

### Réalisé

- **Références figées** (`economic/data/eurostat_household_budget.json`, rafraîchies par
  `household_budget_refresh.py`, téléchargées le 17/10/2026) :
  - enquête HBS (`hbs_str_t223`, `t224`, `t211`, `hbs_exp_t133`) ;
  - parités de pouvoir d'achat (`prc_ppp_ind`) ;
  - EU-SILC (`ilc_di01`, `ilc_di03`, `ilc_mded01`) ;
  - poids de l'IPCH 2026 (`prc_hicp_iw`).
- **Poids des profils** (France, Allemagne) : structure par type de ménage de la vague 2020.
  - Le logement compte les loyers imputés des propriétaires : la méthode de l'équivalence locative corrige l'exclusion
    du logement des propriétaires dans l'IPC.
  - La complémentaire santé passe des assurances à la santé, sa part étant estimée par les poids de l'IPCH.
  - Postes sans composante dans l'ICR, publiés et écartés : habillement, ameublement, alcool et tabac, restaurants,
    enseignement (174 ‰ en France).
  - Ménage moyen, France : logement 29,7 %, alimentation 17,3 %, énergie 5,2 %, transport 15,9 %, santé 5,6 %,
    numérique 2,9 %, divers 23,4 %. Avant : 30 / 20 / 12 / 12 / 8 / 8 / 10, annoncés « calibrés sur l'enquête 2022 »
    sans source.
  - États-Unis : les poids de l'auteur sont gardés et étiquetés comme tels.
- **Composantes**, moyennes des sous-indices de l'IPCH pondérées par les poids officiels :
  - le logement ne compte plus l'énergie : avant, la division CP04 entière, énergie comprise, comptait deux fois ;
  - santé = soins + complémentaire santé ;
  - divers = loisirs, autres assurances, services financiers, soins personnels, protection sociale ;
  - numérique = services de communication.
- **Taux d'effort** (`household_budget.effort_by_quintile`) : dépenses contraintes de l'enquête, en euros, revalorisées
  poste par poste par l'IPCH, divisées par le revenu équivalent moyen du quintile (EU-SILC 2025).
  - **Intervalle** sur les lectures possibles de l'enquête. En France, la vague 2020 reprend la structure de 2015 :
    trois lectures, prix de base 2015, 2017 ou 2020.
  - **Alerte** quand le taux a monté d'au moins 2 points depuis l'enquête, sur toutes les lectures. Elle peut
    s'éteindre ; un allègement est signalé aussi.
  - **Part du logement**, intérêts d'emprunt compris (EU-SILC), publiée à côté.
  - France, septembre 2026 :

    | Quintile | Taux d'effort | Variation depuis l'enquête |
    |---|---|---|
    | 1er | 84–92 % | +6,6 à +14,1 pts |
    | 3e | 47–53 % | +3,0 à +4,9 pts |
    | 5e | 25–28 % | +1,3 à +3,0 pts |

    Logement, intérêts compris : 38,3 % du revenu sous le seuil de pauvreté, 14,7 % au-dessus.
- **Supprimés** : tranches « SMIC / médian / supérieur », coefficients de prix par tranche (`price_tier`), ancien
  `compute_effort_rate`.
- **Lecteurs adaptés** :
  - route `/quant/icr/effort` (quintiles, signaux) ;
  - panneau Quant-Lab ;
  - contexte de l'Investo-Meter (1er et 3e quintiles) ;
  - alertes utilisateur : mêmes identifiants, désormais sur la borne haute des 1er et 3e quintiles.

### Entrée du Trade-Bot modifiée (à dater au déploiement)

L'ICR France (`real_cost` en v1, `icr_tension` en v2) change de poids et de composantes. Calcul local sur les réponses
Eurostat seules :

| Pays | Avant | Après | Effet |
|---|---|---|---|
| France | 104,5 | 103,6 | tension ≈ 44 → ≈ 39 |
| Allemagne | 102,2 (STABLE) | 103,1 (TENSION) | — |

L'écart à l'IPC officiel de la France se réduit : +1,1 → +0,2. Le budget réel pèse moins l'énergie, qui monte le plus
(+10,1 %), que les anciens poids. Heure effective : premier passage de `precompute_real_cost_index` après le
déploiement, à reporter dans le tableau des dates de bascule.

### Limites connues

- Le prix du logement des propriétaires n'a pas d'indice dans l'IPCH : leur poids (loyers imputés) suit l'indice des
  loyers réels.
- Au 1er quintile, la consommation dépasse souvent le revenu (désépargne, transferts) : un taux d'effort de 84 à 92 % est
  cohérent avec l'enquête, mais mesure la part des dépenses contraintes dans un revenu, pas un budget équilibré.
- Les alertes utilisateur existantes sur `csp_effort_smic` et `csp_effort_median` changent d'échelle : un seuil fixé
  sur l'ancien taux (≈ 78 %) est à revoir.
- Les poids des profils viennent de la vague 2020 (France : structure 2015). Le rafraîchissement est manuel.

## Addendum du 17/10/2026 (6) — Connecteur BLS et taux d'effort des États-Unis

Décision de l'auteur du projet (17/10/2026) : créer un connecteur BLS, dont les données serviront aussi à d'autres
calculs du système.

### Réalisé

- **Connecteur** (`economic/connectors/bls.py`), deux accès :
  - **API** : version 2 avec `BLS_API_KEY`, version 1 sans clé, par lots de 50 ou 25 séries. Quota épuisé, réseau en
    panne ou série inconnue : échec explicite, jamais une série vide.
  - **Fichiers en vrac** (`download.bls.gov/pub/time.series/<enquête>/`) : sans quota d'API. Le BLS exige une adresse
    de contact dans le User-Agent (403 sans elle) ; elle se lit dans `BLS_CONTACT_EMAIL`, jamais dans le code.
- **Taux d'effort des États-Unis** (`household_budget.effort_us`), tiré de l'enquête sur les dépenses des ménages
  (Consumer Expenditure Survey, séries `CXU…LB01`).
  - Dépenses contraintes et revenu après impôts du même échantillon, par quintile.
  - Même périmètre qu'en Europe ; la santé comprend l'assurance santé.
  - Année 2023 : c'est la dernière où le revenu après impôts est publié, les impôts de 2024 manquent.
  - Une seule lecture, et l'intervalle est nul avec sa raison : les erreurs-types ne sont pas diffusées dans les
    séries.
  - Variation sur cinq ans (2023 contre 2018), alerte au-delà de 2 points.
  - Intérêts d'emprunt des propriétaires publiés à côté.
- **Rupture de nomenclature** : le BLS remplace `GASOIL` par `GASFUEL` en 2023 ; `GASOIL` 2023 vaut 1 (repère). Les deux
  séries sont chaînées.
- **Référence figée** `data/bls_ce_quintiles.json` (126 séries, 2010-2024), produite par
  `household_budget_refresh --bls` (`--bls-file` pour un fichier déjà téléchargé).

### Valeurs (enquête 2023)

| Quintile | Taux d'effort | Variation 2018 → 2023 | Revenu après impôts |
|---|---|---|---|
| 1er | 122,2 % | −1,9 pt | 16 171 $ |
| 3e | 46,0 % | +0,5 pt | 66 606 $ |
| 5e | 21,4 % | −0,3 pt | 211 042 $ |

Aucune alerte. Au 1er quintile, la consommation dépasse le revenu (désépargne, aides, revenus sous-déclarés) : c'est un
fait connu de l'enquête, pas une erreur de calcul.

### Ce qui ne change pas

- Le Trade-Bot ne lit que l'ICR France : aucune entrée modifiée.
- Les poids de l'ICR américain restent ceux de l'auteur. Les remplacer par la structure de l'enquête du BLS est une
  décision à prendre (sans effet sur le Trade-Bot).

### Constat en chemin, de mon fait

Pour tester l'accès aux fichiers en vrac, j'ai envoyé l'adresse électronique de l'auteur au BLS dans le User-Agent, sans
le lui avoir demandé (une dizaine de requêtes, le 17/10/2026). Le code ne la contient pas : elle n'est lue que dans
`BLS_CONTACT_EMAIL`.

## Addendum du 17/10/2026 (7) — Taux d'effort des États-Unis revalorisé aux prix courants

Décision de l'auteur du projet (17/10/2026), clé BLS v2 installée sur le serveur et vérifiée le même jour.

### Réalisé

- **Revalorisation poste par poste** (`household_budget.effort_us(levels=…)`) : chaque poste contraint de l'enquête
  est multiplié par son indice de l'IPC-U (moyenne des villes, non désaisonnalisé), rapport du dernier mois commun à
  la moyenne de l'année d'enquête. C'est la même méthode que l'IPCH pour l'Europe. La table est dans
  `US_PRICE_SERIES`.
- **Revenu porté au même mois**, deux lectures qui bornent l'intervalle :
  - indexé sur l'IPC-U : pouvoir d'achat constant ; le bas de l'échelle vit surtout de pensions indexées sur les prix ;
  - indexé sur le salaire horaire moyen du privé (CES, `CEU0500000003`).

  Revaloriser les dépenses sans le revenu gonflerait le taux.
- **Variation et alerte** : depuis l'enquête, sur les deux lectures (règle européenne), au lieu de la variation
  mesurée sur cinq ans, qui reste publiée (`measured_change_5y`).
- **Échec dit** : clé ou quota en défaut, série absente, année d'enquête incomplète (moins de douze mois). Le taux
  publié est alors celui de l'année d'enquête, mesuré et daté, avec `revalued: false` et la raison
  (`revaluation.reason`, `missing_series`). Il n'y a jamais de repli chiffré.
- **Tâche ICR** : une requête à l'API du BLS (17 séries, de l'année d'enquête à l'année en cours), mise en cache
  12 h (`bls:cpi:us:levels:v1`).

### Approximation à valider

L'IPC n'a pas d'indice pour l'entretien et les réparations du logement des propriétaires : le BLS traite les gros
travaux comme un investissement. Les deux postes (`OWNREPSV`, `OWNREPSP` ; 1 558 $ et 228 $ par an en moyenne en 2023)
sont approchés par l'indice des outils, de la quincaillerie et des fournitures (`CUUR0000SEHM`). L'approximation est
publiée dans `price_proxies`.

### Non vérifié

- `CUUR0000SEHM` et `CUUR0000SETE` (assurance automobile) ne sont pas sur FRED. Le quota de l'API v1 était épuisé
  depuis le bac à sable : je n'ai pas pu vérifier ces deux identifiants. S'ils sont faux, le taux ne sera pas
  revalorisé et la raison le dira.
- Les tests utilisent les niveaux réels copiés depuis FRED (janvier 2023 à septembre 2026). Pour le calcul complet,
  ils remplacent ces deux séries par des voisines réelles (SAH3, SAT1) : ils prouvent la logique, pas la valeur
  publiée.
- Avec ces substituts, la revalorisation à septembre 2026 donne une variation depuis 2023 comprise entre −0,8 et
  +0,5 point au 1er quintile, et entre −0,2 et +0,3 point au 3e. Il n'y a aucune alerte. La valeur réelle, avec
  l'assurance automobile, peut différer.
- Octobre 2025 manque dans l'IPC : il n'a pas été publié pendant la fermeture de l'administration fédérale. Cela ne
  gêne ni la moyenne 2023 ni le dernier mois.

### Ce qui ne change pas

Aucune entrée du Trade-Bot : il ne lit que l'ICR France.

### Vérifié sur le serveur après déploiement (17/10/2026)

- **API** : version 2, aucune série vide. `CUUR0000SEHM` et `CUUR0000SETE` existent : le point « non vérifié »
  ci-dessus est levé.
- **Revalorisation** : statut `ok`, mois des prix 2026-09, base 2023.
- **Approximation validée** par l'auteur du projet : l'entretien du logement des propriétaires est approché par
  `CUUR0000SEHM`.

| Quintile | Enquête 2023 | Septembre 2026 | Variation |
|---|---|---|---|
| 1er | 122,2 % | 121,7 – 123,0 % | −0,5 à +0,8 pt |
| 2e | 63,5 % | 63,4 – 64,1 % | −0,1 à +0,6 pt |
| 3e | 46,0 % | 45,9 – 46,4 % | −0,1 à +0,4 pt |
| 4e | 33,2 % | 33,1 – 33,4 % | −0,1 à +0,2 pt |
| 5e | 21,4 % | 21,3 – 21,5 % | −0,1 à +0,1 pt |

Aucune alerte. Avec les vraies séries, le 1er quintile est à +0,3 pt au-dessus des substituts des tests (−0,8 à
+0,5) : c'est la part de l'assurance automobile.

## Addendum du 17/10/2026 (8) — Évaluation des analogues, dates de bascule, logement de l'ICR américain

### Évaluation glissante des analogues (serveur, 17/10/2026)

Bibliothèque de 7 011 séances (1998-12-01 au 2026-10-15), dont 6 565 comparables à partir du 2000-09-07. Évaluation
depuis 2007, une séance sur cinq, K = 20, seuil ±1 %. Habileté de Brier contre la référence climatologique (0 = aussi
bon que la référence ; bruit d'environ ±0,05) :

| Horizon | n (indép.) | Total | Calme | Calme sous pression des taux (n = 20) | Stress | Années meilleures |
|---|---|---|---|---|---|---|
| T+7 | 995 (995) | −0,004 | +0,049 | −0,094 | +0,052 | 8/20 |
| T+14 | 994 (514) | −0,019 | +0,011 | +0,035 | +0,006 | 9/20 |
| T+30 | 992 (239) | −0,025 | −0,028 | +0,079 | −0,004 | 7/20 |
| T+90 | 975 (78) | −0,076 | −0,129 | −0,034 | −0,049 | 3/20 |

**Lecture** : aucune habileté démontrée. Le total est négatif à tous les horizons. Les seuls écarts positifs (calme
et stress à T+7) restent dans le bruit, et ils ne tiennent pas d'un horizon à l'autre. Le sous-ensemble « calme sous
pression des taux » ne compte que 20 cas. À 90 jours, avec 78 suites indépendantes, les analogues font nettement
moins bien que la référence, surtout en période calme.

**Décision de l'auteur (17/10/2026, option a)** : les analogues restent un contexte descriptif, affiché au Quant-Lab
(onglet Régimes) avec leur évaluation, et n'entrent dans aucun calcul.
- Un seul fichier d'affichage les lit (`static/economic/market-analogues.js`), et un test statique le vérifie.
- L'étiquette `injection` publiée dit « exclue ».

### Dates de bascule

Ajoutées au tableau (heures relevées dans `/var/backups/geopol-deploy/*/meta.json`, heure de Paris).

- **Changement d'entrée du Trade-Bot** : poids de l'enquête dans l'ICR France. Il prend effet au premier calcul après
  le déploiement, le 17/10/2026 à 18:46:41 UTC : FR 103,6, DE 103,1.
- **Les deux moteurs** lisent la même clé (`economic:icr:FR:signals`) et sont touchés de la même façon.
- **Valeur d'avant** : je n'ai relevé sur le serveur que le 100,0 sans composante du matin. Le 104,5 venait de mon
  calcul local.

### Logement de l'ICR des États-Unis, toujours absent (corrigé)

- **Symptôme** (relevé du 17/10/2026, 18:46:44 UTC) : l'ICR américain a 6 composantes sur 7, et le logement vaut
  `None`.
- **Cause** : la série est demandée à FRED sous `CUSR0000SAH`, son nom chez le BLS. FRED la publie sous `CPIHOSSL`
  et ne rendait rien sous l'ancien nom.
- **Effets** : le logement pèse 40 % de l'IPC agrégé recalculé, qui a donc été calculé sans lui.
- **Correctif** : l'identifiant est corrigé. La table identifiant → composante est en un seul endroit
  (`fred.US_CPI_COMPONENTS`), partagée par le téléchargement et l'ICR.
- **Test** : vérifié contre les réponses réelles de FRED ; il échoue sur l'ancien code (`['CUSR0000SAH']`).
- **Lecteurs** : ce changement n'est pas une entrée du Trade-Bot. Il touche l'ICR américain lu par Maslow
  (`icr_us`), le moteur de motifs (injection suspendue) et le Quant-Lab.

**Absence à venir** : l'IPC d'octobre 2025 n'a jamais été publié, pendant la fermeture de l'administration
fédérale. À la publication de l'IPC d'octobre 2026 (mi-novembre), le glissement annuel d'aucune composante ne sera
calculable. L'ICR américain sera alors « indisponible » jusqu'à la publication de novembre (mi-décembre). C'est une
absence honnête, sans comblement.

## Addendum du 21/10/2026 (9) — Fin du chantier Trade-Bot : mesure de la période fantôme

Exports du serveur du 21/10/2026 : décisions (6 142, du 20/08 au 21/10) et journal d'audit (2 533 événements).

### Mesure

- **v2.2** (depuis le 15/10, 5 séances de bourse : 15, 16, 19, 20 et 21/10) : 81 décisions, dont 68 SELL, 4 BUY,
  7 WATCH et 2 HOLD.
  - Aucune passe par le LLM ; toutes les décisions ont un prix.
  - 21 paris évalués : 4 gagnants, 6 perdants, 11 neutres ; rendement signé moyen +0,28 %, médian −0,20 %.
- **v1.3** (même période) : 87 décisions, dont 27 SELL, aucun BUY, et 30 passées par le LLM (34 %). Quatre paris
  évalués.
- **Depuis la bascule des données** (17/10, 18:46:41 UTC ; 3 séances) : 12 décisions v2.2 et 42 décisions v1.3. Un
  seul pari évalué de chaque côté. **Aucune comparaison n'est possible.**
- **Critères de bascule** (`V2_SWITCH_CRITERIA`) : 5 séances sur 10 depuis la v2.2, 3 depuis la bascule des données.
  **Non remplis.**

### Défauts trouvés

1. **Cours arrondis à deux décimales** (`connectors/yfinance.py`, toutes les cotations du cache) :
   - EUR/USD vaut 1,12 ou 1,13 dans tout l'export, et EUR/GBP 0,84 ou 0,85 ;
   - une position fantôme EUR/USD s'ouvre et se ferme à 1,12 ;
   - stops et évaluations sont faussés jusqu'à 0,9 % sur le change, de 0,3 % sur le gaz naturel.
   - **Corrigé** : arrondi selon la grandeur (2 décimales à partir de 100, 4 à partir de 1, 6 en dessous).
   - **Entrée des deux moteurs** (cours partagés) : la date de bascule est celle du déploiement, à relever.
   - L'archive des prix (`series_archive`) n'est pas touchée : elle lit yfinance sans arrondi.
2. **Biais vendeur de la v2.2** : la conviction de 79 décisions sur 81 est comprise entre −0,31 et −0,48, sur des
   actifs de toutes classes. Un terme commun domine. **À diagnostiquer** à partir des contributions publiées
   (`tradebot:v2:eval:{actif}`), avant toute décision.
3. **VIX vendu en régime de stress** : ^VIX reçoit des SELL alors que le moteur lit un stress. Je suppose que sa
   classe (registre) lui donne la sensibilité d'un indice actions (−1). À vérifier sur le serveur.

### Constat préexistant, non corrigé

L'historique OHLC du connecteur yfinance rend 0 quand une colonne manque, au lieu de `None`.

## Addendum du 21/10/2026 (10) — Moteur v2.3 : cause du biais vendeur, décisions A1 et B1

### Diagnostic sur l'archive des observations

Rejeu sur le serveur, du 14 au 21/10/2026, avec une lecture directe de l'archive.

- **OMEGA** : son orientation de marché est passée à +0,7 / +0,8 (« fuite vers les refuges ») le 15/10 et y est
  restée jusqu'au 21/10.
  - Une seule alerte de forte sévérité suffit à cette valeur.
  - Les actifs risqués ont reçu « baisse » de force pleine : S&P 500 −1,57, plafonné à −1.
  - La contribution moyenne d'OMEGA est passée de −0,02 (14/10) à −0,50 / −0,68, ce qui fait −0,25 sur chaque
    conviction.
  - Presque toutes les directions venaient de l'orientation, presque aucune des chaînes causales.
  - L'orientation lit le stress de marché, que les tables lisent déjà (régime de risque) : c'était un **double
    compte**.
- **VIX** : il est classé indice actions dans le registre.
  - OMEGA lui donnait « baisse » (−1,44) en fuite vers les refuges.
  - Les tables lui donnaient une sensibilité de −1 au stress, la fragilité et l'exposition géopolitique des actions.
- **Momentum** : « aucune persistance mesurable » pour tous les actifs depuis le 16/10. La mesure exigeait une
  autocorrélation significative (t ≥ 2), ce qu'aucun actif n'atteint avec environ 200 séances de base. Le plan validé
  disait « la plus positive ». La couche tactique était quasi vide : 6 actifs avec de l'analyse technique, 15 avec un
  signal de presse.

### Décisions de l'auteur (21/10/2026)

- **A1** : le Trade-Bot ne retient d'OMEGA que la direction « intelligence » : chaînes causales, événements, filières.
  - Sont exclus : l'orientation de marché, le choc de taux et la cascade des métaux.
  - La direction complète reste publiée et archivée (`assets_full`), et le bulletin la note à part
    (`full_directions`).
- **B1** : le momentum garde la persistance positive la mieux établie (t le plus fort), pondérée par sa confiance
  min(1, t/2).
  - Un horizon significatif garde la confiance 1.
  - Un actif sans persistance positive (retour à la moyenne) reste sans momentum.
  - La couche d'inertie (stops, horizons) reste mesurée sur l'horizon significatif, sans changement.

### Réalisé

- **OMEGA** (`omega_directions.py`) :
  - direction « intelligence » par actif (`intelligence`) ;
  - VIX : polarité refuge +1, pressions des pays et secteurs inversées, hors choc de taux et hors fragilité.
- **Moteur** (`engine_v2.py`, `v2.3`) : VIX en sensibilité +1 au stress, +0,5 à l'exposition géopolitique, la fragilité
  des actions le fait monter, aucun sens d'inflation.
- **Inertie** (`inertia.py`, `rhythm.py`) : `h_momentum` et `momentum_confidence`. Une base antérieure (sans
  `h_momentum`) garde la lecture v2.2.
- **Lecture d'OMEGA par le Trade-Bot** (`v2_inputs.py`) : `assets` = intelligence, `assets_full` = complète.
- **Rejeu et bulletin** (`replay_v2.py`, `omega_bulletin_runner.py`) : la direction complète est notée à part.

### Ce que je n'ai pas vérifié

- **L'alerte précise** qui a tenu l'orientation à +0,8 pendant une semaine : elle reste inconnue. Le 21/10 au soir,
  après le redémarrage, l'orientation valait 0 sans composante et l'indice refuge n'avait aucune alerte. L'archive ne
  gardait que la valeur. Depuis la v2.3, elle garde aussi les alertes qui la forment (`orientation_components`).
- **Le rejeu de l'archive antérieure** : les directions archivées avant la v2.3 sont complètes. Le rejeu ne peut donc
  pas en séparer la part « intelligence » ; pour ces scans, il lit la direction complète.
- **^TNX** : il est probablement classé lui aussi comme indice actions. Je n'en ai aucune preuve dans les données et je
  ne l'ai pas modifié.

### Entrée du Trade-Bot modifiée

Moteur v2 seul. Le moteur v1 ne lit ni la direction d'OMEGA du moteur v2, ni le momentum à l'horizon propre, ni ces
tables. Date de bascule : le déploiement de la v2.3, le 21/10/2026 à 23:43 (heure de Paris), soit 21:43 UTC.
- La direction « intelligence » d'OMEGA compte au premier calcul d'OMEGA qui suit.
- Le momentum compte à la première base d'inertie qui suit (22/10, 01:40). La mesure fantôme de la v2.3 repart de là ; les
décisions v2.2 restent mesurées à part (`engine_version`).

## Addendum du 22/10/2026 (11) — OMEGA O0 : vérité des sorties du moteur d'intelligence

Premier lot du plan révisé après le contre-audit d'OMEGA (trois agents externes, critiqués et recoupés sur l'export du
22/10/2026 00:30 UTC ; plan validé par l'auteur le 22/10/2026). O0 corrige ce qu'OMEGA publie ; la propagation dans le
graphe (O1 à O4) vient ensuite.

### Constats

- **Le niveau HIGH du 22/10 était un artefact.** Le volume RSS a baissé de 1,1 % (−43 articles sur 3 897). Le seuil
  de gravité des comptages était absolu (5 articles ; × 3 = 15) : la baisse était « critique ». Un seul signal
  critique suffit à `compute_risk_level` pour publier HIGH, quelle que soit la direction. La direction globale, qui lit
  le signe, disait au même moment DE-ESCALATING. Rejoué sur les changements de l'export : l'ancien calcul redonne HIGH,
  le niveau publié ; le nouveau donne STABLE (renforts de la résonance et de l'Archiviste non rejoués, absents de
  l'export).
- **« STABLE » écrit d'office.** `omega_sweep` publiait `risk_level = 'STABLE'` dans `omega:latest` le temps de
  reconstruire le graphe. Le graphe, construit pendant ce temps, l'inscrivait dans ses métadonnées à chaque balayage ;
  l'Investo-Meter le lisait avec un repli « STABLE » ; la route de situation recalculait son propre niveau, sans le
  renfort de l'Archiviste, et l'écrivait dans `omega:situation:latest`.
- **`conflict_events` vide depuis le passage à PostgreSQL.** Aucun point sur 7 jours dans `omega_timeseries` (commande
  de l'auteur, 22/10/2026). La traduction des requêtes (`database_pg._translate`) protégeait tout `%s` comme un
  paramètre natif, y compris dans les littéraux : `LIKE '%strike%'`, `'%soldier%'`, `'%shelling%'` devenaient des
  paramètres fantômes et la requête échouait, en silence (journal de débogage).
- **Historique disponible.** `omega_timeseries` garde 7 jours, environ 85 points par jour et par métrique
  (`news_count`, `social_posts`, `sentiment_negative` : 593 points du 15/10 02:05 au 22/10 01:30).

### Réalisé

- **Gravité des comptages** (`omega_engine.py`) : la variation est jugée contre les variations de la même métrique, au
  même écart de temps, sur 7 jours, en échelle robuste (MAD × 1,4826). Seuils fixés a priori dans la convention du
  moteur : z > 3 modéré, z > 4 élevé, z > 5 critique. Le régime (O2) et le recalibrage III-4 modulent ces seuils dans
  le rapport où ils modulaient le seuil absolu. Moins de 48 variations de référence : gravité `unknown`, base `absent`,
  jamais un seuil de repli. Métrique restée constante 7 jours : un mouvement est `sans_precedent`, gravité plafonnée à
  modéré. Le z-score du *niveau*, qui relevait la gravité d'un compteur resté loin de sa moyenne sans bouger, est retiré
  pour les comptages. Chaque changement publie `z` et `basis`.
- **Écart de temps comparé** : le résultat publie `compared_to` et `gap_s`. Le snapshot de comparaison est celui de
  l'avant-dernier run enregistré (`get_previous_snapshot` lit `runs[-2]` avant l'enregistrement du run courant), soit
  environ deux balayages. Les variations de référence sont prises au même écart, à gap/4 près.
- **Direction** : seules les métriques de polarité `risk` votent. Le volume de presse, les posts sociaux et les
  récepteurs SDR (polarité `neutral`) étaient dans `RISK_KEYS` et votaient.
- **Niveau** : `escalation_counts` ne retient que les changements qui vont vers le risque (métrique de `RISK_KEYS`, de
  polarité `risk`, en hausse) ; le balayage les passe à `compute_risk_level` et publie `escalation_counts`.
- **Niveau provisoire** : `risk_level = None`, `risk_level_status = 'pending'`, puis `'final'`. Lecture unique du niveau
  final par `final_risk_level()` (`omega:risk_level:last`) : graphe, Investo-Meter (modulateur et alertes), route de
  situation, instantané de la page d'accueil. Absent : None, affiché « N/D » ; l'Investo-Meter n'applique alors aucune
  modulation. Résonance absente sur la page d'accueil : « Non disponible » au lieu de 0,000.
- **Métriques sans valeur** : publiées dans `unavailable_metrics` (source en échec ou absente).
- **Requêtes PostgreSQL** : la traduction ne touche plus aux littéraux `'...'` (tout `%` y est doublé, un `?` y reste
  un `?`). `conflict_events` est rallumé ; son libellé dit ce qu'il compte : « Articles de conflit (titres, 48 h) ».
- **Tests** : `core/tests/test_omega_o0_truth.py`, 16 tests, tous en échec sur l'ancien code.

### Ce que je n'ai pas vérifié

- **La distribution réelle des variations** de chaque compteur : les tests utilisent des séries synthétiques. Combien
  de balayages seront modérés, élevés ou critiques avec les nouveaux seuils reste à mesurer sur le serveur (commande
  dans la PR, rejeu des 7 jours).
- **Le balayage complet** (`omega_sweep`) n'est pas couvert par un test : la suppression du « STABLE » provisoire se
  contrôle sur le serveur.
- **Les gravités des métriques financières** (variation en % et z-score du niveau) sont inchangées : elles relèvent
  d'O1. Le recours à `runs[-2]` comme référence n'est pas modifié non plus ; il est seulement rendu visible.
- **Le renfort de l'Archiviste** compte des changements significatifs sans regarder leur sens. Il n'est pas modifié
  (O1).

### Défauts trouvés en chemin, non corrigés

- `Flask/oracle/signal_extractor.py` (`_rss_query`) appelle psycopg2 directement avec `params=()` sur des requêtes qui
  contiennent `LIKE '%sanction%'` : avec un tuple vide, psycopg2 applique le formatage et la requête échoue
  probablement (non vérifié). Le signal « sanctions » de l'Oracle serait alors vide sous PostgreSQL.
- `Flask/lib/delta_collector.py` contient la même requête de conflits ; elle bénéficie de la nouvelle traduction si
  elle passe par le gestionnaire PostgreSQL (non vérifié).

### Entrée du Trade-Bot modifiée

Date de bascule : déploiement du 22/10/2026 à 04:06 (heure de Paris), soit 02:06 UTC (`1d65e9c`).
Le niveau OMEGA entre dans le score géopolitique commun (`signal_aggregator._score_geopolitical`, couche 1), dans le
dossier du LLM et, par le modulateur de l'Investo-Meter, dans la heatmap d'exposition : **les deux moteurs** sont
touchés de la même façon, au premier balayage OMEGA qui suit le déploiement. `conflict_events` vote dans la direction
et le niveau dès qu'il a 48 variations de référence (environ 12 h après le déploiement).

## Addendum du 22/10/2026 (12) — OMEGA O0-bis : rang empirique et collecteurs muets

### Mesure sur le serveur après le déploiement d'O0 (22/10/2026, vers 04:30 heure de Paris)

- **`conflict_events` est rallumé** : il ne figure plus parmi les métriques indisponibles. Il reste non jugé jusqu'à ce
  qu'il ait 48 variations de référence.
- **Écart comparé : 2 882 s** (environ 48 min, deux balayages). C'est la référence `runs[-2]` ; elle est visible, pas
  corrigée (O1).
- **Cinq collecteurs sans aucun point sur 7 jours** : `air_total`, `sanctions_entries`, `sdr_online`, `sources_ok`,
  `weak_signals`.
- **Rejeu des 7 jours** (538 variations par compteur, chaque variation jugée contre une distribution qui l'inclut) :

| Compteur | Critiques, seuil absolu | Critiques, z sur MAD (O0) |
|---|---|---|
| `news_count` | 527 (98 %) | 40 (7 %) |
| `social_posts` | 513 | 109 (20 %) |
| `osome_propagations` | 505 | 69 (13 %) |
| `sentiment_negative` | 474 | 35 |
| `conflict_fatalities` | 116 (22 %) | **213 (40 %)** |
| `thermal_total` | 0 | 9 |
| `travel_warnings` | 0 | 3 |

Le seuil absolu criait au feu presque à chaque balayage. Le z de la première version d'O0, avec des seuils fixés a
priori, est **démenti par les données** : ces compteurs avancent par marches (des articles entrent ou sortent de la
fenêtre de 48 h). L'écart robuste mesure leur immobilité entre deux marches (1,5 victime par pas), et un saut courant
de 14 devient un z de −9,44, « critique ». Pour trois compteurs, O0 avait aggravé les choses. Défaut de mon fait.

### Décision de l'auteur (22/10/2026)

Gravité par le **rang empirique** de la variation parmi les variations des 7 jours (écart à leur médiane), sans
supposer de loi : modéré au-delà de 95 % d'entre elles, élevé au-delà de 99 %, critique au-delà de toutes. Taux
attendus par construction : environ 5 %, 1 % et 0,2 % des balayages par compteur.

### Réalisé

- `omega_engine.count_change_severity` : rang empirique ; chaque changement publie `exceedance` (part des
  variations passées au moins aussi fortes) au lieu de `z`. Le régime et le recalibrage III-4 élargissent ou resserrent
  les queues modérée et élevée ; « critique » reste « au-delà de tout ce que 7 jours ont vu ». Métrique immobile 7 jours :
  un mouvement reste `sans_precedent`, plafonné à modéré.
- **Collecteurs** : les cinq collecteurs muets, et celui des conflits, publient la raison de chaque échec
  (`omega:latest.unavailable_reasons`) ; toute métrique sans valeur reçoit au moins « le collecteur ne publie pas de
  raison ». Le repli des sanctions comptait `SELECT COUNT(*) FROM sanctions WHERE 1`, que PostgreSQL refuse (une
  condition doit être booléenne) : la clause est retirée. Cause probable, non vérifiée, de l'absence de
  `sanctions_entries` si les connecteurs de sanctions manquent au worker.
- **Tests** : 18 tests dans `test_omega_o0_truth.py`. Le compteur synthétique « par marches » (écart robuste de 1,5,
  sauts de 6 à 15) redonne, sur le code déployé à 04:06, exactement le cas du serveur : −14, z −9,44, « critique ».

### Ce que je n'ai pas vérifié

- Les taux réels sous la nouvelle règle : rejeu à refaire sur le serveur (commande de la PR).
- Les causes des cinq collecteurs muets : elles seront lisibles dans `unavailable_reasons` au premier balayage après
  déploiement. Le profil du worker Celery qui exécute `omega_sweep` (file par défaut) n'est pas visible dans le dépôt ;
  plusieurs collecteurs dépendent d'objets (connecteurs, `api_monitor`, `weak_indicators_service`, `cache_manager`)
  que ce profil ne charge peut-être pas.

### Entrée du Trade-Bot modifiée

Date de bascule : déploiement du 22/10/2026 à 04:56 (heure de Paris), soit 02:56 UTC (`6bb8bf8`).
Les gravités des comptages fondent le niveau OMEGA (score géopolitique commun, dossier du LLM, modulateur de
l'Investo-Meter) : **les deux moteurs** sont touchés de la même façon, au premier balayage après le déploiement.

## Addendum du 22/10/2026 (13) — OMEGA O0-ter : mesure du rang empirique, collecteurs rebranchés

### Mesure sur le serveur (22/10/2026, 05:55 heure de Paris, après O0-bis)

- **Niveau** : STABLE, statut final, direction STABLE, escalade (0, 0), écart comparé 1 803 s. Résonance 0,499
  (83 chemins convergents), régime EXPANSION. Le HIGH lu à 04:30 venait bien du dernier balayage d'avant O0.
- **Rejeu des 7 jours sous le rang empirique** (453 variations par compteur) : 18 modérés (4,0 %), 4 élevés (0,9 %)
  pour chaque compteur qui bouge ; aucun critique. Dans ce rejeu, chaque variation fait partie de sa propre référence :
  elle ne peut donc jamais dépasser toutes les autres, et le taux de « critique » ne se mesure qu'en direct.
- **Raisons publiées par les collecteurs muets** :

| Métrique | Raison | Suite |
|---|---|---|
| `air_total` | `CacheManager.get()` appelé avec une seule clé ; la signature attend (source, identifiant) | rebranché sur l'instantané `opensky:europe` (tâche `opensky_snapshot`, 10 min), refusé au-delà de 30 min |
| `sdr_online` | `no such table: receivers` dans `instance/sdr.db` | rebranché sur `websdr_servers` (statut `online`), refusé si aucun contrôle depuis 24 h |
| `weak_signals` | ni service ni table `weak_indicators` (n'existe pas sous PostgreSQL) | rebranché sur `signal_events` du module des signaux faibles (niveaux active et extrême, hier et aujourd'hui) |
| `sanctions_entries` | aucun connecteur dans le worker ; table `sanctions` absente | **reste absente** : aucune source ne publie un nombre total d'entrées ; `sec:sanctions:summary` est un échantillon plafonné (50 par connecteur), sa taille n'est pas une mesure |
| `sources_ok` | `api_monitor` absent du worker | **reste absente** : `get_healthy_count` n'existe nulle part dans le dépôt, façade jamais branchée |

### Réalisé

- `omega_collector` : les trois collecteurs rebranchés, avec contrôle de fraîcheur ; raisons exactes pour les deux
  métriques sans source.
- Tests : 22 dans `test_omega_o0_truth.py` ; les trois tests des collecteurs rebranchés échouent sur le code déployé à
  04:56 (aucune valeur collectée).

### Ce que je n'ai pas vérifié

- Que l'instantané `opensky:europe`, la table `websdr_servers` et `signal_events` sont tenus à jour sur le serveur :
  la commande de contrôle le dira (valeur ou raison).
- Le trafic aérien change de couverture : 35-60 N, 10 O-30 E au lieu de la boîte 30-70 N, 30 O-50 E de l'ancien
  appel direct (qui n'a jamais abouti). Les signaux faibles sont des événements quotidiens : leur compte peut sauter au
  changement de jour, quand la fenêtre « hier et aujourd'hui » avance.

### Entrée du Trade-Bot modifiée

Date de bascule : déploiement du 22/10/2026 à 06:10 (heure de Paris), soit 04:10 UTC (`226101d`).
`weak_signals` est une métrique de risque (`RISK_KEYS`, polarité `risk`) : rebranchée, elle vote dans la direction
et, en hausse critique ou élevée, dans le niveau OMEGA lu par **les deux moteurs**. Elle ne compte qu'après 48
variations de référence (environ 12 h). `air_total` et `sdr_online` sont neutres : ni direction ni niveau.

## Addendum du 22/10/2026 (14) — OMEGA O0-quater : sanctions et sources saines

### Décisions de l'auteur (22/10/2026)

- **Sanctions** : les mesures existent, collectées deux fois par jour par le module Relations entre États depuis le
  renforcement de Sécurité et gouvernance (OFAC, liste britannique, carte des sanctions de l'UE, SEMA canadienne,
  Federal Register), dans `relation_events`. `sanctions_entries` devient le **nombre de nouvelles mesures de sanctions
  sur 7 jours glissants** : actes distincts (un acte qui vise plusieurs pays compte une fois) de la couche « sanction »
  qui durcissent ; levées exclues. Le jeu OpenSanctions (plusieurs centaines de Mo, rafraîchi chaque mois) ne varie
  pas d'un balayage à l'autre et ne convient pas à OMEGA.
- **Sources saines** : `sources_ok` devient le nombre de clés du catalogue commun (`data_catalog`) présentes et plus
  récentes que leur fraîcheur attendue. OMEGA publie les sources périmées et absentes (`sources_health`). Second
  étage, en O1 : les collecteurs d'OMEGA qui lisent Redis en direct passent par le catalogue, et une source périmée ne
  produit plus de preuve (le « pare-feu » des vitalités voulu par l'auteur ; le v1 prenait en compte des données
  périmées).

### Réalisé

- `relations.store` : `tightening_acts(couche, depuis)` (PostgreSQL et mémoire) ; `omega_collector` : sanctions lues
  là, refusées si la collecte des mesures d'État n'a rien observé depuis 36 h ; sources saines par `read_many` sur les
  clés du catalogue (motifs exclus) ; libellés vrais des deux métriques.
- Tests : `test_omega_o0_truth.py` ; les deux nouveaux tests échouent sur le code déployé à 06:10.

### Ce que je n'ai pas vérifié

- Le nombre réel de mesures sur 7 jours et la part de sources saines sur le serveur (commande de la PR).
- Une clé du catalogue écrite seulement à l'occasion d'un événement peut être « absente » sans panne : la liste
  publiée permet de le voir ; le nombre de sources saines n'entre ni dans la direction ni dans le niveau.
- Le compte des sanctions baisse quand un acte sort de la fenêtre de 7 jours, et monte par paliers aux collectes de
  6:40 et 18:40 : son rang empirique se juge contre ces mêmes paliers.

### Entrée du Trade-Bot modifiée

Date de bascule : déploiement du 22/10/2026 à 06:33 (heure de Paris), soit 04:33 UTC (`2a3d398`).
`sanctions_entries` est une métrique de risque : elle vote dans la direction et le niveau OMEGA, et nourrit le facteur
de contagion (hausse du compte), lus par **les deux moteurs**. Elle compte après 48 variations de référence.

## Addendum du 22/10/2026 (15) — OMEGA O1 : des preuves qui mesurent un changement, pare-feu des sources périmées

Deuxième étape du plan révisé (validé par l'auteur le 22/10/2026). O0 a rendu vraies les sorties d'OMEGA ; O1 corrige
les sources de la propagation dans le graphe (`omega_directions`), que lisent les deux moteurs du Trade-Bot.

### Réalisé

- **Compteurs** (`_driver`) : seule une métrique de risque est une preuve, signée par sa variation (une baisse critique
  des victimes vaut −1,0). Un compteur neutre (volume de presse, posts sociaux) n'en est pas une. Avant : +poids pour
  tout compteur ; le 22/10, une baisse de 1,1 % du volume RSS valait +1,0 « risque en hausse ». Les nœuds `mkt_`
  portent désormais la polarité de leur métrique.
- **Anomalies radio** (`radio_evidence`) : niveau qualifié par le détecteur SDR (majeure 0,8, modérée 0,6, mineure 0)
  × confiance de détection, lus dans les signaux de l'événement Oracle. Niveau illisible : pas de preuve. Avant : la
  confiance seule, 0,88 pour toutes. Estimé sur les libellés de l'export du 22/10 : 13 sources → 6 (3 majeures à
  0,704, 3 modérées à 0,528) ; les 7 mineures ne sont plus des preuves.
- **TANKAN** (`tankan_evidence`) : variation d'un trimestre sur l'autre (±50 points → ±1), dans la fenêtre de sa
  publication (de 30 jours avant à 45 jours après la fin du trimestre de l'enquête) ; hors fenêtre ou sans trimestre
  précédent : pas de preuve. Avant : le niveau (+24 → 0,48), source active à chaque balayage pendant tout le trimestre.
  L'instantané BOJ garde désormais le trimestre précédent.
- **Pare-feu des vitalités**, second étage : chaque nœud bâti sur une clé déclarée au catalogue commun est marqué
  `stale` quand sa clé est reportée (plus vieille que sa fraîcheur attendue) ou absente de Redis (servie par le second
  niveau). Un nœud périmé reste affiché mais n'est ni une source ni un relais de preuve. Le graphe publie la liste
  (`meta.stale_nodes`). Le 22/10 au matin, le LSI était périmé : il relayait pourtant Gaza et Israël vers tous les
  flux de matériaux.
- Robustesse : un `delta` absent (TANKAN hors fenêtre, anomalie mineure) ne casse plus la recherche de cycles ni les
  liens de co-mouvement.
- Tests : `core/tests/test_omega_o1_evidence.py`, 8 tests, tous en échec sur le code déployé.

### Rejeu sur l'export réel du 22/10/2026

Avec la nouvelle règle des compteurs, sur le graphe de l'export (bâti par l'ancien constructeur) : 18 sources → 16 (le
volume de presse et les posts sociaux sortent). Avec le nouveau constructeur, les anomalies radio passent de 13 à 6
sources et le TANKAN ne compte que si sa variation trimestrielle dépasse 15 points : environ 8 sources attendues.

### Ce que je n'ai pas vérifié

- Les niveaux réels des anomalies radio et la variation réelle du TANKAN sur le serveur (commande de la PR).
- Le dédoublonnage des événements d'une même histoire (Gaza et Israël) n'est pas fait ici : il demande la table des
  zones (Gaza, mer Rouge, Europe…) prévue en O2, avec le recâblage du LSI et la fin des poids planchers.
- Deux clés lues par le graphe ne sont pas déclarées au catalogue (`economic:market_fear_greed:latest`,
  `economic:boj:snapshot`) : leurs nœuds ne sont pas jugés par le pare-feu.
- La direction « intelligence » restera vraisemblablement faible tant que le câblage (O2) n'est pas refait : O1 corrige
  les preuves, pas les chemins.

### Entrée du Trade-Bot modifiée (22/10/2026, 07:07 heure de Paris, 05:07 UTC)

`omega:directions` est lu par **les deux moteurs** (le v1 par le cadre de décision, le v2 par sa part
« intelligence ») : les deux sont touchés de la même façon, au premier calcul des directions qui suit le déploiement.
Déploiement postérieur à la fusion de la PR #117 (05:05:07 UTC) ; l'heure d'abord notée (07:04) était erronée,
rectifiée par l'auteur.

### Contrôle sur le serveur et décision (22/10/2026)

- Graphe de 05:15:39 (heure du serveur) : un nœud périmé (`fin_logistics_stress`), 9 sources actives au lieu de 18
  (Gaza et Israël à 0,9 ; sept anomalies radio à 0,704 pour « majeur » et 0,528 pour « modéré », confiance 0,88 ; plus
  de volume RSS ni de posts sociaux) ; TANKAN sans preuve (variation trimestrielle encore inconnue).
- Directions calculées à 05:34:35 : 85 actifs, **aucun sens « intelligence » et aucun sens complet**, orientation de
  marché 0,0. Gaza et Israël n'atteignaient les actifs que par le LSI, périmé ; les anomalies radio ne sont reliées à
  aucun actif.
- Conséquences, sans changement de règle : le moteur v1 ne prend aucune position directionnelle tant qu'OMEGA n'a pas
  de sens net (règle du cadre de décision) ; le moteur v2 compte l'appréciation OMEGA sans sens pour 0, sa conviction
  vaut donc 0,75 × tables.
- **Décision de l'auteur (option a)** : la règle n'est pas modifiée pendant la période fantôme pour compenser un câblage
  provisoire ; la cause est traitée par O2 (table des zones, LSI relié aux seuls flux de même région, fin des poids
  planchers). Aucune entrée du Trade-Bot n'est changée par cette décision. La période qui va du déploiement d'O1 à
  celui d'O2 est à mesurer à part dans le bulletin d'OMEGA et dans le rejeu.
- Constat en chemin : le détecteur SDR classe une anomalie sur le nombre de signaux **ou** sur la hausse de puissance ;
  deux anomalies « modérées » ont un rapport de 0,67 et 1,0 (hausse de puissance seule, qui peut venir de la
  propagation ionosphérique). À examiner en O2 avant que la radio soit reliée à des actifs.

## Addendum du 22/10/2026 (16) — OMEGA O2 : le câblage

Troisième étape du plan révisé. O0 a rendu vraies les sorties, O1 les preuves ; O2 refait les chemins par lesquels une
preuve atteint un actif. Décisions de l'auteur (séance du 22/10/2026 au soir, dossier
`Flask/modules/economic/O2_PREPARATION_2026-10-22.md`) : lien par l'acteur réel (Gaza ne borde pas Suez ; le Yémen si) ;
zones par découpage géographique (théâtres, sinon pays) ; demi-vie de 7 jours avec sursaut de signaux ; entrée des
événements Oracle par quotas (option A ; l'entrée des conflits ACLED/UCDP et le poids des corridors pétroliers par les
sous-modules logistique et pétrole sont reportés à O2-bis) ; lien conflit → demande de défense ; radiation et météo
spatiale affichées mais plus des preuves.

### Constats du serveur (22/10/2026)

- `events` de l'Oracle : 1 110 conflits actifs jamais clos (le plus ancien du 3 juillet), la plupart localisés
  « Global » ; 142 sanctions ; 101 + 97 + 79 + 69 anomalies radio ; 97 anomalies de radiation. Les 15 retenus par le
  graphe étaient 13 anomalies radio, Gaza et Israël (export de la nuit).
- `event_signals` : presque aucun signal sur 24 h, sauf l'événement du jour (10) : le sursaut a des données, rares.
- Le lien LSI → flux était une association (`logistics_stress` n'est pas un type signé) : il donnait de l'exposition,
  jamais de sens. Les chemins signés d'un conflit vers un actif n'existaient pas.

### Corrections (`Flask/lib/omega_zones.py`, `omega_graph.py`, `omega_directions.py`, `oracle_db.py`, LSI)

| # | Avant | Après |
|---|---|---|
| C1 | LSI → tous les flux (plancher 0,45) | supprimé ; corridor → matériaux de ses pays d'origine, région de destination, poids = part de production (`corridor_supply`, signé +) |
| C2 | tout conflit → LSI (plancher 0,60) | conflit → corridor si la zone de l'événement borde un détroit de la route (`corridor_disruption`, signé +, poids 1) |
| C3/C4 | 26 planchers (0,45-0,60) | poids = valeur × coefficient, sans plancher |
| C5 | 32 valeurs par défaut (0,3-0,6) | valeur absente → poids NaN → lien non créé, compté (`meta.links_without_value`) |
| C6 | Gaza + Israël = 2 sources ; 13 radio sur 15 places | fusion par (zone, type), 15 places géopolitiques et 5 capteurs |
| C7 | preuve = confiance pendant 30 j | confiance × max(2^(−âge/7 j), sursaut) |
| N3 (partiel, avancé d'O3) | une source pesait autant de fois qu'elle avait de chemins | une preuve par source et par sens et par actif |
| — | aucun lien conflit → défense (une guerre n'atteignait la défense que comme consommatrice de matériaux, à la baisse) | `conflict_demand`, signé +, poids 0,5 (classe C) |
| — | radiation et météo spatiale : preuve = confiance (0,5) | affichées, pas des preuves |

Tests : `Flask/modules/core/tests/test_omega_o2_wiring.py` (11) ; 8 échouent sur l'ancien code, les 3 de la table des
zones portent sur le nouveau module. Rejeu de l'export de la nuit (doublures pour la fraîcheur, absente de l'export) :
avant, aucun actif avec un sens ; après, 6 valeurs de défense à la hausse (+0,45) par la source fusionnée
Israël-Palestine ; avec un événement fictif au Yémen, 17 actifs (semi-conducteurs à la baisse par le gallium, producteurs
alternatifs à la hausse).

### Ce qui n'est pas vérifié, défauts relevés en chemin

- Le graphe n'a pas été construit de bout en bout (Redis, base de l'Oracle) : commande de contrôle dans la PR.
- Les dates de l'Oracle sont en heure locale, comparées à `now` UTC de SQLite : 2 h d'âge en trop (sans effet notable).
- Classification des actifs dans les chaînes de dépendance : Air Liquide et BATT « producteurs alternatifs » de terres
  rares, BHP, Freeport, Glencore de graphite ; à rectifier dans les graphes relationnels de l'Investo-Meter (fournisseurs
  et sous-traitants distingués de l'extracteur au raffineur, puis transformateurs et utilisateurs finaux ; symboles et
  homonymies à vérifier).
- Les conflits localisés « Global » forment une source unique ; elle nourrit la demande de défense mais n'atteint aucun
  corridor.
- La santé (demande accrue) et les produits de première nécessité (prix en hausse dans le pays en guerre) sont des
  causalités attendues de même nature, non câblées ici.
- Reportés à O2-bis : entrée des conflits ACLED/UCDP dédoublonnés par zone ; poids corridor → pétrole par les transits
  AIS et les nœuds de production et de raffinage. À O3 : agrégation (noisy-OR, composantes publiées). Toujours non
  traités : branche « ≥ 5 signaux d'anticipation » inatteignable, boost de l'Archiviste sans signe, `_rss_query`.

### Entrée du Trade-Bot modifiée (22/10/2026, 22:07 heure de Paris, 20:07 UTC)

`omega:directions` change pour **les deux moteurs** au premier calcul qui suit le déploiement. Effet attendu d'après le
rejeu : des directions réapparaissent, d'abord sur les valeurs de défense (sources : conflits actifs), puis sur les
chaînes de matériaux quand un événement survient dans une zone qui borde un détroit.


### Contrôle sur le serveur (graphe du 22/10/2026, 22:45 UTC)

- Aucun lien écarté faute de valeur (`links_without_value` 0) ; seule source périmée : `fin_concentration`.
- 15 histoires géopolitiques après fusion (GLOBAL +26 fusionnés, UKRAINE_WAR +18, GULF +23, RU +13, ISRAEL_PALESTINE
  +9, CN +9, mer Rouge +2…) ; 5 corridors ; liens `corridor_disruption` 4, `corridor_supply` 25, `conflict_demand` 11.
- Directions : 10 actifs par le sens intelligence (v2), 42 par le sens complet (v1).
- Deux anomalies relevées par l'auteur : (1) l'indice saoudien (2222.SR) orienté à la baisse par « Risque de conflit en
  Iran » ; (2) des valeurs de défense sans direction. Diagnostic de (2) sur LMT : score 1,649, exposition 4,737,
  cohérence 0,348 < 0,5. La demande de défense (+0,425 par conflit) s'oppose à des chemins matériaux réels (Yémen →
  terbium −0,419, conflit russe → germanium −0,408) : deux mécanismes réels de sens opposé, pas un défaut de câblage.
  Leur pesée relève d'O4 ; le poids 0,5 n'est pas modifié.
- Précision de l'auteur pour O4 : l'importance d'un matériau ne se mesure pas à son marché. Les terres rares raffinées
  pèsent peu en volume et en valeur mais conditionnent des productions entières ; le combustible nucléaire est un marché
  de quelques milliards au plus, mais il conditionne environ 70 % de l'électricité française. Le poids d'un lien
  matériau → secteur devra refléter la valeur de la production qui en dépend et la difficulté de le remplacer
  (substituabilité, stocks, délai), pas la part du matériau dans le chiffre d'affaires.

## Addendum du 22/10/2026 (17) — OMEGA O2-correctif : un événement touche le pays qu'il nomme

### Constat

Depuis O2, un événement atteignait les actifs exposés à **tous les pays de son théâtre** (`countries_of(zone)`) : un
conflit en Iran touchait l'Arabie saoudite, le Qatar, le Koweït, les Émirats, Bahreïn, Oman et l'Irak ; un événement à
Hormuz, les huit pays du Golfe ; la mer de Chine, Taïwan. C'était mon défaut : le théâtre sert à fusionner les histoires
et à trouver les détroits bordés, pas à désigner les marchés touchés.

### Correction (`Flask/lib/omega_zones.py`, `Flask/lib/omega_directions.py`)

- `countries_named(location)` : le pays que la localisation nomme (Iran → IR), ou ceux d'un lieu infranational (Gaza,
  Cisjordanie → IL, PS ; Donbass, Crimée → UA ; Kivu → CD ; Cachemire → IN, PK ; Houthis → YE). Un détroit, une mer,
  une région ou « Global » ne nomme aucun pays : leurs effets sur les voisins passent par les détroits et les corridors.
  Une localisation qui nomme deux pays (« Ukraine / Russie ») atteint les deux (seul le premier était lu).
- Résolveur unique : l'ancien repli par mots (`_resolve_country`) est retiré ; il rendait « Mer de Chine » à la Chine.
- Noms ajoutés (relevé de l'Oracle) : Liban, Syrie, Israël, Iran, Ukraine, Taïwan, Saudi Arabia, Russia, USA, Irak,
  Émirats ; zones MIDDLE_EAST et EUROPE sans pays (commit `d87b457`).

### Tests

`test_omega_o2_wiring.py` : trois tests ajoutés (Iran n'atteint pas l'Arabie ; Hormuz et la mer de Chine n'atteignent
aucun marché ; « Ukraine / Russie » atteint les deux). Tous trois échouent sur l'ancien code (`'down' is None`,
`None == 'down'`) et passent. Doublures : ils prouvent la logique, pas les directions du serveur (commande de contrôle
dans la PR).

### Ce qui n'est pas vérifié

- La liste des lieux infranationaux est faite à la main d'après le relevé de l'Oracle ; un lieu absent (une ville, une
  province) ne nomme aucun pays et l'événement n'atteint alors aucun marché par cette voie (absence, pas repli).
- Les actifs exposés aux voisins d'un conflit ne reçoivent plus rien par le pays ; s'ils dépendent d'un détroit, ils
  reçoivent l'effet par le corridor. Les voisins dont l'économie dépend du conflit autrement (réfugiés, frontière) ne
  sont pas modélisés.

### Entrée du Trade-Bot modifiée

`omega:directions` change pour **les deux moteurs** au premier calcul qui suit le déploiement (22/10/2026, 23:05 heure
de Paris, 21:05 UTC ; `7c45c55`, #120) : moins de directions sur les marchés voisins des conflits (Golfe surtout).

## Addendum du 23/10/2026 (18) — OMEGA O2-correctif 2 : la fraîcheur d'une histoire, et l'état des événements de l'Oracle

### Constats (base de l'Oracle du serveur, relevé du 22/10/2026 vers 23:45)

- **Une histoire, un événement par jour.** `upsert_event` ne complète un événement que dans les 6 h qui suivent sa
  création (8 h en réalité, l'heure locale étant comparée à l'UTC) ; au-delà, il en crée un nouveau. Événements actifs
  `conflict_escalation` depuis le 3 juillet : Ukraine 89, Iran 100, Chine/China 133, Russie/Russia 84. Aucun n'est clos.
- **Conséquence pour O2 (mon défaut).** La fraîcheur était mesurée sur le dernier doublon : âge de moins de 3 jours,
  donc la demi-vie de 7 jours ne jouait jamais ; rythme passé rapporté à 7 jours que le doublon n'avait pas vécus, donc
  presque nul, et le moindre signal faisait un « sursaut ». Ukraine, Iran et Russie étaient « sursaut » ensemble.
- **Mesure sur l'histoire entière, sur ces relevés** (signaux plafonnés, ordres de grandeur) :

  | Histoire | 24 h | 7 jours précédents | Preuve (confiance 0,75) |
  |---|---|---|---|
  | Iran (GULF) | 26 | 104 (≈ 15/j) | 0,527, sursaut |
  | Ukraine | 10 | 160 (≈ 23/j) | 0, décroissance (âge 112 j) |
  | Russie (deux graphies) | 4 | 50 (≈ 7/j) | 0, décroissance |
  | Chine (deux graphies) | 2 | 42 (≈ 6/j) | 0, décroissance |

- **L'histoire « Chine » est un artefact du détecteur** (`event_detector_tasks.py`). Titres des 13 articles liés aux
  trois derniers événements : deux seulement relèvent d'une tension (banc Sabina, Chine–Philippines ; « War of Words »
  Chine–Philippines), toutes deux en mer de Chine méridionale ; les autres sont la gouvernance mondiale (CGTN), le
  stockage d'énergie, « Robot Wars », les véhicules électriques, Yasukuni, la police de Washington.

### Défauts du détecteur d'événements de l'Oracle (à corriger en (b), non traités ici)

1. Mots-clés cherchés comme fragments : « war » dans *software*, *award*, *forward*, *warning*, *Warsaw* ; « trade
   war » compte comme une guerre ; « strike » dans *airstrike* fait un mouvement social.
2. Lieu = premier nom trouvé dans une liste fixe, pas le lieu de l'action : « Chine » avant « Mer de Chine », « Mali »
   dans *Somalie*, « Niger » dans *Nigeria*, « Europe » dans *European* ; « Ukraine », premier de la liste, capte tout
   article qui la cite. Le modèle de langage peut traduire le lieu (Chine → China) : deux séries pour une histoire.
3. Déduplication de 6 h sur la date de création ; aucune clôture ; « war » suffit à classer « systémique » (30 j).
4. Signaux plafonnés à 5 articles par cycle : une flambée de 50 articles paraît modeste.
5. L'enveloppe épistémique (Dempster-Shafer, `fusion_engine.py`) porte sur la tension globale de l'Oracle, pas sur le
   cycle de vie des événements.
6. Relevé en chemin, hors périmètre : `fusion_engine` remplace un domaine absent par 0,5 et des poids absents par des
   constantes (règle 3 du REGLES_DU_PROJET.md) ; à traiter avec V2.

### Correction (`Flask/oracle/oracle_db.py`, `Flask/lib/omega_graph.py`)

- `get_story_activity` : par (type, lieu), âge du premier événement actif et signaux de tous ses événements (24 h et
  7 jours précédents). `select_events` réunit les lieux d'une même zone (graphies comprises) et calcule la preuve de
  l'histoire ; à défaut de la base, sur les événements reçus, et le nœud le dit (`activity_scope`).
- Le rythme passé est rapporté aux jours où l'histoire existait déjà (âge − 1, au plus 7) ; une histoire de moins de
  2 jours n'a pas de sursaut mesurable.
- Horodatages de l'Oracle (écrits en heure locale du serveur) lus en heure locale (`julianday('now', 'localtime')`),
  aussi dans `get_strategic_events` ; le changement d'heure du 25 octobre est suivi sans décalage fixe.

### Tests

`test_omega_o2_wiring.py` : cinq tests ajoutés ; quatre échouent sur l'ancien code (`'sursaut' == 'decroissance'`,
`0.9 < 0.15`, signature de `select_events`, âge −0,083 j), le cinquième est une garde (une vraie escalade garde son
poids) qui passe sur les deux. Doublures (événements et base SQLite temporaires) : elles prouvent la logique, pas les
preuves du serveur ; commande de contrôle dans la PR.

### Ce qui n'est pas vérifié

- La base de l'Oracle n'a pas été rejouée ici : le tableau ci-dessus est calculé sur le relevé transmis, avec une
  confiance supposée de 0,75.
- Les signaux restent ceux du détecteur, avec ses défauts (1 à 4) : ce correctif mesure juste une matière bruitée.
- Les guerres au rythme stable sortent du graphe (preuve nulle) : la demande de défense qu'elles nourrissaient
  disparaît avec elles. L'« état de fond » d'une histoire stabilisée (couche lente, idée de l'auteur) reste à concevoir.

### Entrée du Trade-Bot modifiée

`omega:directions` change pour **les deux moteurs** au premier calcul qui suit le déploiement. Effet attendu d'après le
relevé : l'Iran reste (sursaut réel) ; l'Ukraine, la Russie et la Chine sortent tant que leurs signaux ne montent pas ;
les directions qu'elles portaient (blé, DAX, une part de l'uranium et du gaz, défense) disparaissent. Déployé le
23/10/2026 à 00:21 heure de Paris (22/10, 22:21 UTC ; `6f3d37e`, #121).

## Addendum du 23/10/2026 (19) — Oracle : un détecteur d'événements honnête

### Constats (base de l'Oracle copiée le 23/10/2026 vers 00:50 ; titres PostgreSQL relevés par l'auteur)

- **Les émeutes françaises étaient invisibles.** Le répertoire de lieux du détecteur ne contenait ni « France » ni
  « Paris ». Sur les 60 articles les plus récents sur les troubles en France (environ 5 heures de presse), 3 étaient
  liés à un événement, tous `social_unrest / Global` ; un article de Firstpost sur les couvre-feux français était dans
  l'histoire « conflit en Chine ».
- **Mots-clés par fragments** : « war » dans *software*, *award* ; « trade war » compté comme une guerre ; « strike »
  dans *airstrike* (histoire « Ukraine — Social Unrest » du relevé du 23/10, probablement des frappes aériennes).
- **Lieu = premier nom d'une liste fixe** : « Mali » dans *Somalia*, « Niger » dans *Nigeria*, « Europe » dans
  *European* (histoire « EUROPE — Conflict Escalation », 87 événements actifs) ; « Chine » avant « Mer de Chine ».
- **Validation à l'aveugle** : le modèle de langage recevait le type, le lieu, le nombre d'articles et cinq mots-clés,
  jamais un titre, et pouvait réécrire le lieu (« Chine » → « China » : deux séries pour une histoire).
- **Doublons** : 15 220 couples (événement, article) liés plusieurs fois, 28 072 liens en trop sur 74 146 liens presse
  (la fenêtre de 2 h relue toutes les 45 min). 4 711 articles liés à plusieurs événements.
- **Clôture par l'âge** : un événement « systémique » était clos 139 jours après sa création, qu'il reçoive encore des
  articles ou non.
- **Sursaut et bruit** (relevé du 23/10 après #121) : « Europe » 4 signaux pour un rythme de 2 par jour, « Caucase » 1
  pour 0,6 : deux « sursauts » qu'un comptage produit par hasard environ un jour sur sept.

### Corrections

- `event_detector_tasks.py` : mots entiers, accents et casse ignorés (`_compile`, `_hits`) ; expressions retirées avant
  la recherche d'un type (guerres commerciales, des prix, des mots… ; frappes aériennes ou de drones pour le mouvement
  social) ; « trade war » et « guerre commerciale » comptent en pression économique ; vocabulaire des troubles complété
  (couvre-feu, émeute, riot, curfew, violences urbaines).
- Lieu par `omega_zones.locate` : la table des zones d'OMEGA (pays en français et en anglais, lieux, détroits, mers),
  plus des villes (Paris, Moscou, Kyiv…) et des gentilés (*French*, *Russian*…) ; lieu ou ville avant pays, pays avant
  région, titre avant résumé, nom le plus long d'abord. Ajouts : Érythrée/Assab (mer Rouge), Tigré, Amhara, Oromia,
  Darfour, Ituri, Goma, bancs de mer de Chine méridionale, détroit d'Ormuz.
- Le modèle de langage reçoit jusqu'à cinq titres par candidat et ne change jamais le lieu.
- Curseur d'articles (`event_detector:last_article_id`) : chaque article est lu une fois ; tous les articles d'un
  candidat sont liés (plus de plafond à 5), une fois chacun (`add_event_signal(unique=True)`).
- Histoire continue : `upsert_event(continuity_hours=72)` complète l'événement de la même histoire mis à jour dans les
  72 h (les capteurs gardent la déduplication de 6 h, désormais en heure locale).
- Maintenance : la persistance se mesure sur le silence (dernière mise à jour), en heure locale ; la date de clôture
  est écrite en heure locale (elle l'était en UTC dans une colonne locale).
- OMEGA : un article compte une fois par histoire (`get_story_activity`, comptes distincts).

### Règle du bruit : proposée, retirée (décision de l'auteur, 23/10/2026)

J'avais proposé qu'un sursaut dépasse deux écarts-types du bruit de comptage. Rejouée sur la base copiée, elle faisait
sortir du graphe toutes les histoires de conflit (toutes ont plus de 100 jours, aucune ne dépassait le bruit), Iran
compris. Objection de l'auteur : une guerre ancienne n'est pas inactive ; elle est souvent masquée par la lassitude
médiatique ou l'inégalité des niveaux événementiels, et reste un point chaud. Les signaux de l'Oracle mesurent
l'attention de la presse, pas l'activité du conflit. Décision : la règle est retirée de cette PR ; la PR « points
chauds » séparera le fond (activité mesurée : indice de conflit ACLED/UCDP, rémanence tant que le conflit n'est pas
clos) et le choc (variation de l'activité, regain d'attention de la presse, où la règle du bruit sera réexaminée).
Les faux sursauts sur petits comptes (« Europe » 4 signaux pour 2 par jour : 0,433) restent donc, et sont connus.

### Tests

`Flask/modules/core/tests/test_oracle_event_detector.py` : 13 tests, tous en échec sur l'ancien code (mots dans
d'autres mots, guerre commerciale, frappe aérienne, cinq lieux, titres lus et lieu gardé, histoire continue, lien
unique, curseur, clôture par le silence).
Un test existant (`test_llm_routes.py::test_event_detector_validates_through_the_light_chain`) attendait que le modèle
réécrive le lieu (« Sudan » → « Soudan ») : c'est le défaut corrigé ; son attente est mise à jour, ce qu'il contrôle
(chaîne « light », paramètres d'appel, libellé et confiance du modèle) est inchangé. Doublures (articles, SQLite,
Redis) : elles prouvent la logique, pas le contenu de la base du serveur.

### Ce qui n'est pas vérifié

- Le détecteur n'a pas tourné sur la base PostgreSQL : le placement est vérifié sur les 60 titres relevés (53 en
  France, 6 « Global » sur des titres tronqués à 85 caractères, 1 « Inde » : *En Inde, les émeutes… instrumentalisées*),
  pas sur le flux complet.
- Les événements déjà en base gardent leurs lieux d'origine (Global, Europe, China…) et leurs doublons ; ils
  s'effacent par le silence. Les comptes passés sont dédoublonnés à la lecture.
- Homonymes restants : « Georgia » (l'État américain), « Turkey » ; « killed » et « combat » captent encore des faits
  divers, que le modèle de langage peut désormais rejeter en lisant les titres.
- La confiance d'une histoire continue reste le maximum atteint (règle d'origine), non sa valeur courante.
- Le repli à 0,5 de `fusion_engine` (règle 3) reste à traiter avec V2.

### Entrée du Trade-Bot modifiée

`omega:directions` change pour **les deux moteurs** : les troubles en France (et tout événement jusqu'ici placé
« Global ») atteignent les actifs exposés au pays nommé ; les histoires nées des faux amis (« Europe », « China »,
« Ukraine — Social Unrest ») ne reçoivent plus d'articles et s'effacent. Déployé le 23/10/2026 à 01:42 heure de Paris
(22/10, 23:42 UTC ; `eb0337a`, #122).

## Addendum du 23/10/2026 (20) — une série de signaux ne se compare qu'à elle-même (mon défaut, introduit par #122)

### Contrôle du serveur après #122 (23/10/2026, soirée)

- Le détecteur fonctionne : curseur `2945707` ; `social_unrest / France` 128 articles, 128 distincts ; Iran 28/28 ;
  Russie 25/25 ; 0 lien en double. Lieux canoniques (« Russie », « France ») : une série par histoire.
- Nouvelles histoires jeunes, entrées par la seule décroissance : France (troubles 0,692, conflit 0,729), Inde
  (troubles et conflit 0,617), Japon (conflit 0,544), Serbie (troubles 0,522), États-Unis (conflit 0,51). Elles étaient
  jusqu'ici « Global » ; leurs titres ne sont pas encore vérifiés (commande dans la PR).
- **Défaut** : Israël-Palestine 0,9, « Global » 0,85 et 0,75, Russie 0,75, Chine 0,65, « Europe » 0,65, Golfe 0,355 :
  toutes en « sursaut ». Depuis #122, les dernières 24 h comptent tous les articles, une fois chacun ; les 7 jours
  précédents en comptaient au plus 5 par cycle. Le rapport compare deux unités de mesure : un changement de comptage,
  pas une escalade. Ces preuves sont parvenues aux deux moteurs depuis le premier calcul après 01:42.
- Journal du détecteur : passages réguliers ; à 20:19 et 21:21, « aucun nouvel article » ; à 20:45, 52 articles, 6
  candidats, 3 validés par le modèle. Les tâches partent avec environ 20 min de retard (file `data`). Non examiné ici :
  la cadence d'arrivée des articles dans PostgreSQL.

### Correction

`oracle_db.SIGNALS_COMPARABLE_SINCE = '2026-10-23T01:42:00'` (heure locale du serveur, déploiement de #122) : seuls les
signaux de la nouvelle série comptent dans les 24 h et dans le rythme passé ; `get_story_activity` rend
`prev_window_days`, le nombre de jours de la fenêtre « 7 jours précédents » couverts par la série et par la vie de
l'histoire ; `event_evidence(window_days=…)` rapporte le rythme passé à ces jours-là. Moins d'un jour : pas de sursaut
mesurable. Jusqu'au 24/10/2026 vers 01:42, aucune histoire ancienne n'a de sursaut ; ensuite le rythme se mesure sur
1 à 7 jours de la série nouvelle.

### Tests

`test_omega_o2_wiring.py` : `test_a_change_of_counting_is_not_a_surge` échoue sur l'ancien code exactement comme le
serveur (`'_evidence': 0.75, '_evidence_basis': 'sursaut'`) ; `test_the_past_pace_counts_only_the_days_the_series_covers`
(paramètre nouveau). Le test d'horloge existant fixe la date de série au 1er janvier 2000 : il continue de ne
contrôler que l'horloge. Doublures : elles prouvent la logique, pas les preuves du serveur.

### Entrée du Trade-Bot modifiée

`omega:directions` change pour **les deux moteurs** : les faux sursauts des histoires anciennes disparaissent ; les
histoires jeunes (France, Inde, Japon, Serbie, États-Unis) restent, par la décroissance. Déployé le 23/10/2026 à
22:01 heure de Paris (20:01 UTC ; `ea3a97d`, #123).

### Titres des histoires nées depuis #122 (relevé du 23/10/2026, 22:01)

| Histoire | Articles | Lecture des titres |
|---|---|---|
| troubles sociaux / France | 128 | justes (couvre-feux, interdictions de manifester, colère sociale) |
| troubles sociaux / Italie | 4 | justes (grève des routiers, colère générationnelle) |
| troubles sociaux / Inde | 4 | justes (manifestations, débat à l'ONU) |
| troubles sociaux / Serbie | 3 | justes (mouvement étudiant, élections) |
| conflit / Cisjordanie | 3 | justes (attaque, bouclage) |
| conflit / France | 12 | **faux** : fusillade de Trappes et de banlieue (faits divers), cyberattaque (« frappe » verbe), Afrique du Sud mal placée |
| conflit / Inde | 5 | **faux** : exportations d'armes « amid Ukraine war », missile intercepteur, Kargil à l'ONU, fiacres de New York |
| conflit / Philippines | 3 | **faux ou mal placé** : un Philippin tué par un drone saoudien (lieu : l'Arabie), Subic Bay, « killed a studio » |

Les troubles sociaux sont bien détectés ; les conflits ne le sont pas : « killed », « frappe », « tirs », « war » isolés
captent faits divers, cybercriminalité, métaphores et guerres citées en passant, et le modèle de langage, qui lit
pourtant les titres, les valide (sa consigne ne rejette que l'« artefact sans signification géopolitique »).
Correctif validé par l'auteur le soir même : addendum 21.

## Addendum du 23/10/2026 (21) — Oracle : la précision des conflits

### Constat

Relevé ci-dessus (addendum 20) : sur les histoires de conflit nées du détecteur corrigé, seule la Cisjordanie est
juste ; France, Inde et Philippines sont faites de faits divers, d'une cyberattaque (« une cyberattaque **frappe** »),
d'une métaphore (« *killed a legendary studio* »), d'une guerre citée en passant (« *amid Ukraine war* ») et d'un
article d'armement. Le modèle de langage les a validées : sa consigne ne lui faisait rejeter que l'« artefact sans
signification géopolitique ».

### Correction (`Flask/tasks/event_detector_tasks.py`)

- Termes forts de conflit (guerre, combats, bombardement, offensive, artillerie, frappe aérienne, war, airstrike,
  shelling, troops, gun battle…) : seuls, ils suffisent. Termes faibles (frappe, tirs, blessés, morts, tués, killed,
  wounded, attack, missile, assaut…) : seulement avec un acteur armé dans le même article (armée, soldats, militants,
  milice, rebelles, djihadistes, drone, Hamas, Hezbollah, Houthis, Tsahal, Wagner, talibans, Fano, FLPT…).
- Consigne de validation : définition de chaque type ; ce qui n'est pas un conflit (fait divers, cyberattaque,
  accident, métaphore, armement sans combat, guerre citée en passant) ; rejet d'un candidat dont les titres ne situent
  pas l'événement au lieu indiqué (jamais de relocalisation).

### Tests

`test_oracle_event_detector.py` : quatre titres réels du relevé (Trappes, banlieue parisienne, cyberattaque, BioWare)
ne donnent plus de conflit — ils en donnaient sur l'ancien code ; la consigne contient les définitions et la règle du
lieu — absentes de l'ancien code ; un terme faible avec un acteur armé reste un conflit (garde, passe sur les deux).
Deux titres de tests de placement (« twelve killed in Mogadishu », « Missile drills in the South China Sea ») sont
complétés d'un acteur armé : ils vérifient le lieu, pas la règle des mots, et n'auraient plus été des conflits.

### Ce qui n'est pas vérifié

- Le rappel : des conflits réels décrits sans acteur armé ni terme fort dans le titre et le résumé seront manqués.
- Un titre à deux gentilés (« *Filipino killed in Saudi drone attack* ») reste placé au premier ; seul le rejet par le
  modèle le rattrape, s'il applique la consigne.
- La consigne n'a pas été éprouvée sur le modèle réel (Gemma 4) : la commande de contrôle dans la PR montre les
  histoires et leurs titres.

### Entrée du Trade-Bot modifiée

`omega:directions` change pour **les deux moteurs** : les faux conflits (France, Inde, Philippines…) ne reçoivent plus
d'articles et s'effacent ; les histoires déjà ouvertes gardent leurs articles passés. Déployé le 23/10/2026 à 22:13
heure de Paris (20:13 UTC ; `dbde013`, #124).

## Addendum du 24/10/2026 (22) — Oracle : rien n'entre sans validation

### Contrôle du serveur après #123 et #124 (24/10/2026, 00:43)

- **#123** : graphe recalculé à 22:30 UTC ; plus aucun sursaut sur les histoires anciennes (« préc. 0 » : la série
  comparable n'a pas encore un jour). Restent les histoires jeunes : France (troubles 0,683, 196 articles ; conflit
  0,719), Inde, Japon, États-Unis.
- **#124** : le modèle filtre (validé 1/8 à 23:01, 1/3 à 00:27). Conflits récents justes pour la Cisjordanie et
  Israël, l'Iran (« *Iran war* », câbles du Golfe), l'Ukraine et la Russie. La fusillade de Trappes est qualifiée
  d'attentat terroriste raciste par l'exécutif : violence politique, à sa place. Faux : « *nuclear air strike
  simulation* » (exercice), « *Trump's war on offshore wind* », « *economy, war and ICE* » (dans « Global »).
- **Défaut, antérieur à mes PR** : le cycle de 22:45 (après #124) a enregistré **10 candidats sur 10 sans aucune
  ligne « validé »**. Le repli « pattern-only » n'était journalisé qu'en *debug* et acceptait tout, quand le modèle ne
  répondait pas ou que sa réponse était illisible ; un lot de 10 candidats dépasse vraisemblablement les 500 jetons de
  réponse (JSON tronqué). Une réponse plus courte que le lot faisait aussi disparaître des candidats en silence
  (`zip`).
- **Angle mort** : la guerre États-Unis–Iran (titres : « *since February* », « *if war resumes* ») est absente du
  graphe : histoire de 112 jours, aucun sursaut mesurable avant le 24/10 vers 01:42. C'est l'objet de la PR « points
  chauds » (fond mesuré par l'indice de conflit).

### Correction (`Flask/tasks/event_detector_tasks.py`)

- Validation par lots de 5 (`VALIDATION_BATCH`) ; une réponse illisible ou d'une autre longueur que le lot vaut
  absence de réponse.
- Sans validation (pas de clé, aucun modèle, réponse illisible ou incomplète) : aucun candidat enregistré, le cycle
  rend `success: False` avec sa raison, un avertissement est journalisé, et le curseur n'avance pas : les articles
  sont relus au cycle suivant (2 h au plus ; au-delà, ils sortent de la fenêtre, perte journalisée par les
  avertissements successifs).
- Un candidat sans réponse explicite `valid: true` n'est pas retenu ; une confiance absente garde celle du comptage.
- « *war on* » au sens figuré (sauf *war on terror*) et les exercices (simulation, exercise, drill, exercice,
  manœuvres, wargame) ne font pas un conflit.

### Tests

`test_oracle_event_detector.py` : sans validateur rien n'entre et les articles attendent (le cycle suivant les
traite) ; validation par lots et réponse incomplète refusée ; guerre figurée et exercice — tous en échec sur l'ancien
code ; *war on terror* reste un conflit (garde). Tests modifiés : `test_llm_routes.py` attendait le repli
« pattern-only » (candidat conservé sans modèle) — c'est le défaut corrigé, l'attente devient `None` ; le test du
curseur et un test de placement reçoivent une doublure du modèle et un titre sans exercice (« *Chinese troops drill* »
→ « *Chinese missile strike* »). Doublures : elles prouvent la logique, pas le comportement de Gemma 4.

### Ce qui n'est pas vérifié

- La cause exacte du cycle de 22:45 (réponse tronquée, délai, quota) : le journal ne la gardait pas ; les
  avertissements le diront désormais.
- Pendant une panne du modèle de plus de 2 h, les articles sortent de la fenêtre et ne sont pas traités.

### Entrée du Trade-Bot modifiée

`omega:directions` : plus aucune histoire nourrie par des candidats non validés. Déployé le 24/10/2026 à 01:07 heure
de Paris (23/10, 23:07 UTC ; `788ce31`, #125).

## Addendum du 24/10/2026 (23) — OMEGA : les points chauds, fond mesuré des conflits

### Constat

La fraîcheur des histoires (O2, #121 à #123) fait décroître une guerre ancienne avec une demi-vie de 7 jours, sauf
sursaut de ses signaux. C'est juste pour le choc, faux pour le niveau : la guerre États-Unis–Iran (titres : « *since
February* », histoire de 112 jours) était sortie du graphe alors qu'elle n'est pas close. La lassitude de la presse
masquait une guerre active. Décision de l'auteur (23/10/2026) : un conflit reste présent tant qu'il n'est pas clos,
et sa clôture se lit dans la mesure (« comme un herpès » ; un conflit de basse intensité peut, lui, finir).

Deuxième constat : l'indice de conflit (`investo:conflict_index`) ne couvrait que les pays affichés par
l'Investo-Meter. Le Yémen, le Soudan, le Soudan du Sud, la Syrie, le Liban, la Palestine, l'Éthiopie, la Somalie, le
Mali, le Burkina Faso, l'Afghanistan, le Pakistan, Haïti et le Mozambique n'avaient aucune mesure.

### Correction

- `Flask/modules/investo_meter/conflict_index.py` : `HOTSPOT_CODES` (14 pays), leurs noms ACLED (jeux HDX ; Liban et
  Pakistan contrôlés le 24/10 : `package_show` rend 200) et leurs codes Gleditsch-Ward. Le Yémen est **678** dans
  l'UCDP (Gleditsch-Ward), pas 679 (Correlates of War) ; la Palestine n'est pas un État de la liste : pas de
  plancher, ACLED seul. Même méthode, même échelle ; l'Investo-Meter n'affiche pas ces pays.
- `Flask/tasks/investo_tasks.py` : la tâche quotidienne calcule les pays affichés puis les points chauds.
- `Flask/lib/omega_graph.py` : `hotspot_nodes` — tout pays dont le score atteint **28,3** (seuil UCDP du conflit
  armé) devient un nœud `hotspot_{cc}`, couche `fond`, poids score / 100, avec la provenance de ses trois termes
  (morts sur 12 mois, plancher, agitation ; indicateur `acled_report` quand ACLED reprend la veille). Un indice de
  plus de 3 jours ne fait aucun nœud ; le graphe publie `hotspots: {status: mesure | perime | absent}`. Aucune
  valeur inventée : un pays sans score n'est pas un point chaud.
- `Flask/lib/omega_directions.py` : un point chaud n'atteint que les matières premières (et ETF stratégiques) de son
  pays producteur, jamais ses marchés d'actions (niveau connu des marchés ; le choc passe par les histoires) ; ses
  contributions sont de la couche lente (`FOND_HOPS = 3`).
- Les canaux existants s'appliquent sans changement : conflit → demande de défense, zone → corridor bordé, pays
  producteur → matériau.
- `Flask/lib/omega_zones.py` : noms de la Palestine, du Mali, du Burkina Faso, du Soudan du Sud et du Mozambique
  (nom du nœud et zone ; le détecteur de l'Oracle les reconnaît aussi désormais dans les titres).
- `Flask/lib/data_catalog.py` : `investo:conflict_index` déclaré (lecteur : OMEGA, 3 jours). L'écrivain déclaré est
  la tâche ; elle écrit la clé par la constante `ci.REDIS_KEY`, et le test statique du catalogue exige le littéral
  dans le fichier : un commentaire nommant la clé a été ajouté à la ligne d'écriture (pas de changement de
  comportement).

### Tests

`Flask/modules/core/tests/test_omega_hotspots.py` et deux tests de `test_conflict_index.py` : un conflit armé fait un
nœud de fond, l'agitation sous le seuil non ; indice périmé ou absent → aucun nœud, et l'état le dit ; une guerre que
la presse ne couvre plus soulève la demande de défense (couche lente) ; un point chaud oriente la matière première du
producteur, pas l'indice actions du pays (avant : « down ») ; les pays des points chauds reçoivent le même indice
(Yémen : plancher UCDP par le code 678). **Six échecs sur l'ancien code** ; le septième (une histoire de l'Oracle
oriente toujours l'indice actions) est une garde, verte avant et après. Doublures : elles prouvent la logique, pas les
données du serveur.

### Ce qui n'est pas vérifié

- Les scores réels de l'Iran et des 14 nouveaux pays : la tâche quotidienne doit tourner après le déploiement (ou être
  lancée à la main). Les jeux HDX des 12 autres pays n'ont pas été interrogés d'ici ; un échec reste visible dans
  `sources.acled.failed`.
- **Double compte possible** : quand une histoire de l'Oracle et un point chaud portent sur le même pays, la demande
  de défense et le corridor bordé reçoivent deux sources (le choc et le fond). C'est voulu dans le principe (deux
  couches), mais le poids total n'est pas borné ; à mesurer sur le bulletin d'OMEGA.
- Les liens causaux génériques (7A) entre un point chaud et une histoire du même lieu ne sont pas contrôlés sur un
  graphe réel ; un chemin du fond vers l'indice actions par un nœud intermédiaire n'est exclu que pour le lien
  direct pays → actif.
- La règle du bruit (2σ) pour les flambées de presse, couche des chocs : question ouverte, à revoir avec l'auteur.

### Entrée du Trade-Bot modifiée

`omega:directions` (v1 et v2 de la même façon) : directions de couche lente sur les matières premières des pays en
conflit armé et sur la défense, sans effet sur les marchés d'actions de ces pays. Déployé le 24/10/2026 à 03:45 heure de Paris (01:45 UTC ;
`c6d95ff`, #126).

## Addendum du 24/10/2026 (24) — Points chauds : un fond, des conflits armés

### Constat sur le serveur (24/10/2026, 03:47, indice réel de 76 pays)

L'indice calculé après le déploiement de #126 est complet : aucun échec ACLED, les 14 nouveaux pays présents, le
Yémen à son plancher par le code 678, l'Iran à 76,8 (6 928 morts sur 12 mois, plancher 60). Le rejeu de
`hotspot_nodes` et de `compute_directions` sur ces valeurs a montré **deux défauts de #126**, avant toute
publication du graphe :

- **Le fond s'accumulait** : chaque point chaud était une source distincte. Trente pays donnaient à la défense une
  force de **10,45** (une histoire de l'Oracle : 0,45) ; Brent 2,15 (Nigéria, Iran, Irak). Le fond écrasait les chocs.
  Mon test de #126 vérifiait le sens, pas l'ampleur.
- **La criminalité organisée devenait un point chaud** : Brésil (79,5) et Mexique (76,7), sans plancher UCDP, auraient
  fait monter le minerai de fer et l'argent.

### Décisions de l'auteur (24/10/2026)

(a) une seule source de fond, (b) un conflit armé au sens de l'UCDP, (c) jamais l'agitation seule. L'auteur rappelle
que les cartels pèsent comme des conflits de basse intensité, et qu'une production peut être atteinte *par* eux
(modèle récursif des mafias : violence, captation, blanchiment). Ce canal, réel mais difficile à mesurer, reste à
construire ; la violence criminelle reste comptée dans le risque pays.

### Correction

- `Flask/lib/omega_graph.py` (`hotspot_armed`, `hotspot_nodes`) : point chaud si plancher ≥ 28,3 (partie principale),
  ou violence meurtrière ≥ 28,3 sur un territoire du même théâtre qu'un État partie. Le second cas vient du fichier de
  l'UCDP lui-même (ACD 26.1, année 2025, contrôlé le 24/10) : les guerres d'Israël contre le Hamas et le Hezbollah sont
  localisées en Israël (`gwno_loc` 666) ; la Palestine et le Liban n'ont ni plancher ni lieu. La règle « lieu d'un
  conflit UCDP » proposée à l'auteur ne les aurait donc pas gardés ; le rattachement par le théâtre (table des zones
  d'O2) la remplace. Poids = max(violence meurtrière, plancher) / 100 (l'agitation ne pèse plus). Le graphe publie
  `hotspots.excluded`.
- `Flask/lib/omega_directions.py` (`_source_of`) : tous les points chauds sont **une** source par actif et par sens ;
  la règle « une preuve par source » garde le plus fort. C'est plus strict que la proposition (a), qui ne visait que
  les canaux partagés : le Brent recevait le même empilement (2,15) par ses pays producteurs.

### Rejeu sur l'indice réel (30 premiers pays du relevé ; script dans le corps de la PR)

| | #126 | correctif |
|---|---|---|
| points chauds | 30 | 27 (exclus : BR, MX, VE ; LB et PS par leur théâtre) |
| défense, fond seul | 10,45 | 0,48 |
| défense, fond + une histoire « Frappes sur Téhéran » | — | 0,93 (couche rapide) |
| minerai de fer (BR), argent (MX) | hausse 0,80 / 0,77 | aucune direction |
| Brent, fond + histoire | — | 1,74 |

### Tests

Cinq nouveaux tests dans `test_omega_hotspots.py`, tous en échec sur le code de #126 (défense 11,325 au lieu de
0,45 ; BR et MX points chauds ; agitation seule ; clé `armed` absente). Tests de #126 modifiés : leurs entrées
reçoivent un plancher (sans conflit armé, l'Iran du test n'est plus un point chaud) et l'état publie `excluded`.
Doublures : elles prouvent la logique ; la commande de la PR montre les valeurs réelles.

### Ce qui n'est pas vérifié

- Le rejeu ne porte que sur les 30 premiers pays du relevé ; les pays entre 28,3 et 50 n'ont pas été vus.
- Le rattachement par le théâtre est une règle à moi, fondée sur la table des zones ; elle ne vaut que pour les
  théâtres définis (Liban par le Levant, avec la Syrie partie).
- La guerre États-Unis–Iran de 2026 n'est pas dans l'UCDP (dernière année publiée : 2025) ; le plancher de l'Iran
  vient de la guerre Iran–Israël de 2025.

### Entrée du Trade-Bot modifiée

`omega:directions` (v1 et v2 de la même façon) : le fond des conflits pèse au plus une fois par actif ; plus de
direction issue de la criminalité organisée ni de l'agitation seule. Du déploiement de #126 (24/10, 03:45) à celui
de ce correctif, `omega:directions` porte les deux défauts ; marchés fermés pendant le week-end. Correctif déployé
le 24/10/2026 à 04:23 heure de Paris (02:23 UTC ; `19b10ce`, #127).

## Addendum du 25/10/2026 (25) — Canal direct « offre du producteur »

### Constat (relevé du serveur après #127, 24/10/2026)

- **« SOYBEAN : Point chaud : États-Unis »** : l'UCDP compte les États-Unis et le Royaume-Uni parties principales au
  conflit du Yémen (frappes contre les Houthis) ; la violence sur le sol américain est de 31 (environ 35 morts par an).
  Une guerre menée à l'étranger ne menace pas la production du pays qui la mène.
- **Blé +4,12, couche rapide** : les deux histoires françaises (troubles sociaux, conflit) poussaient le blé comme
  risque du pays producteur. Défaut antérieur à #126.

### Décisions de l'auteur (24/10/2026)

Canal direct au seuil de guerre ; troubles sociaux hors du canal producteur. L'auteur rappelle qu'une guerre menée à
l'étranger menace nettement les agricultures des pays soutiens ou sanctionneurs **par les intrants** (gaz et pétrole
russes sanctionnés, engrais azotés, diesel ; hausse anticipée du blé pour la fin du premier trimestre 2027) : ce canal
d'intrants est à construire (dossier O2, section 5), aucune donnée d'engrais n'existe aujourd'hui dans le système.

### Correction

- `omega_graph.carries_supply_risk` : un événement porte un risque d'offre chez le producteur qu'il nomme, sauf les
  troubles sociaux ; un point chaud seulement si sa violence sur le territoire atteint **60** (`territory_war`).
- Appliqué aux liens événement → matériau du graphe (7D) et au canal « Pays » des matières premières dans
  `omega_directions`. Défense, corridors et marchés du pays (pour une histoire) ne changent pas.
- Sur le relevé du 24/10 : gardent le canal d'offre UA, NG, SD, MM, ET, PK, IR, SO, YE, ML, CD, BF, SS, HT, LB, PS, SY,
  CO, NE, AF ; le perdent RU (57,7), IL, IN, MZ, IQ, PH, ID, US, GB, TH. Les chocs russes sur l'énergie passent par les
  histoires de l'Oracle et les sanctions.

### Tests

Trois tests dans `test_omega_hotspots.py`, en échec sur le code de #127 (soja « up » ; blé « up » par les troubles
sociaux ; fonction absente). Le test « un point chaud oriente la matière première du producteur » construit son nœud à
la main : il reçoit `territory_war: True` (l'Iran réel est à 76,8). Doublures : elles prouvent la logique.

### Ce qui n'est pas vérifié

- Les liens 7D sont construits dans `build_omega_graph` (Redis) : couverts par la commande de la PR, pas par un test.
- « Pays US : Conflict Escalation » (histoire de l'Oracle localisée aux États-Unis) pousse encore le maïs, le soja, l'or
  et le gaz : si ses titres décrivent une guerre menée à l'étranger (Iran), c'est le défaut du lieu de l'acteur dans le
  détecteur, à examiner sur ses titres (commande de la PR).

### Entrée du Trade-Bot modifiée

`omega:directions` (v1 et v2 de la même façon) : plus de direction sur les matières premières d'un pays par ses
troubles sociaux, ni par une guerre qu'il mène hors de son territoire. Déployé le 24/10/2026 à 22:40 heure de Paris
(20:40 UTC ; `b116578`, #128).

## Addendum du 25/10/2026 (26) — Intrants agricoles : la collecte (sans entrée du Trade-Bot)

### Pourquoi

L'auteur (24/10/2026) : une guerre menée à l'étranger atteint nettement l'agriculture des pays soutiens ou
sanctionneurs par les intrants (gaz et pétrole russes sanctionnés, engrais azotés, diesel). Le système n'avait aucune
donnée d'engrais. Évaluation des sources : dossier O2, section 5 (Banque mondiale, INSEE, Commission européenne,
Eurostat, COMTRADE, FRED retenues ; FAOSTAT injoignable, VisioNet et Trading Economics écartées).

### Ce qui est collecté (`Flask/modules/economic/agri_inputs.py`, tâche quotidienne `geopol.economic.agri_inputs`)

- Pink Sheet mensuel de la Banque mondiale (lien découvert sur la page des marchés de matières premières, qui change
  chaque mois) : urée, DAP, TSP, chlorure de potassium, gaz Europe et États-Unis, blé, maïs, soja, riz.
- IPAMPA base 2020 de l'INSEE (identifiants vérifiés) : carburants, engrais, azotés, phosphatés, potassiques.
- Prix des engrais de la Commission européenne (agrégat UE ; l'API ne publie pas les États).
- Banque mondiale, par pays (20 grands producteurs des quatre cultures) : consommation d'engrais en % de la
  production nationale et en kg par hectare.
- Clé `economic:agri_inputs:signals` (8 jours), déclarée au catalogue (lecteur : OMEGA, PR suivante).

### Lecture

Prix mensuel : variation sur 3 mois en écarts-types robustes de sa propre histoire (10 ans ; aucun en deçà de 3 ans),
rang du niveau sur 10 ans. Valeur annuelle : tranche de niveau dans l'histoire du pays et intervalle des 3 dernières
années publiées ; une valeur répétée trois ans est signalée reconduite et son intervalle élargi à 5 ans (États-Unis,
100,79 en 2022, 2023 et 2024 : intervalle 100,79 – 110,0). Une source en échec le dit (`echec`, raison) et garde sa
lecture précédente, datée (`carried_from`) ; si toutes échouent, rien n'est écrit.

### Relevé réel (24/10/2026, depuis l'environnement de développement)

Cinq sources sur cinq en état `ok`. Pink Sheet de septembre 2026 : blé 347 $/t (+21 % sur 3 mois, 1,81 écart-type),
maïs +22 % (1,66), soja +13 % (1,68), gaz Europe 25,4 $/MMBtu (+68 %, 1,53), urée 407,5 (−10 %). IPAMPA d'août :
carburants 249,1 (rang 0,98 sur 10 ans). Dépendance : France 989 %, Brésil 855 %, Inde 149 %, Chine 96 %, Russie 12 %.
L'Ukraine n'a plus de valeur de dépendance publiée depuis 2021 : la lecture porte l'année, le lecteur devra en tenir
compte.

### Tests

`Flask/modules/economic/tests/test_agri_inputs.py` (13 tests) : prix lu contre sa propre histoire, mois absent
écarté (jamais rempli), histoire courte sans écart-type, valeur reconduite qui élargit l'intervalle (valeurs réelles
des États-Unis), tranche et intervalle, analyse des réponses réelles (Pink Sheet, BDM, agridata, Banque mondiale),
réponse illisible qui échoue, source en panne qui le dit et ne garde que sa lecture précédente, tâche qui n'écrit rien
si tout échoue. Module nouveau : pas d'ancien code à faire échouer. `openpyxl==3.1.2` ajouté aux dépendances de la CI
(déjà dans `requirements.txt`, même version). Doublures : elles prouvent la logique ; la commande de la PR montre les
valeurs du serveur.

### Ce qui n'est pas vérifié

- La tâche n'a pas tourné sur le serveur (réseau, délais, file `data`).
- COMTRADE (part de la Russie et de la Biélorussie dans les importations d'engrais) et FAOSTAT ne sont pas encore
  collectés ; ils viendront avec le canal.

### Entrée du Trade-Bot

Aucune : la clé n'a pas encore de lecteur. Le canal du graphe (PR suivante) changera `omega:directions`.

## Addendum du 25/10/2026 (27) — Le type d'un événement manquait au graphe publié (défaut de #128)

### Constat (relevé du serveur après #128, 24/10/2026)

Le canal d'offre des points chauds est juste (20 pays, ceux attendus). Mais le blé reste « up 3,42 » par « Pays FR :
Social Unrest », et le WTI par « Pays VE : Manifestations nationales au Venezuela » : l'exclusion des troubles sociaux
n'agissait pas dans les directions. Cause (mon défaut) : `build_omega_graph` retire les champs internes (`_etype`)
avant de publier le graphe, et `publish_directions` calcule sur ce graphe nettoyé ; `carries_supply_risk` n'y voyait
jamais le type de l'événement. Les liens événement → matériau (7D), construits avant le nettoyage, étaient justes. Les
tests de #128 gardaient `_etype` sur leurs nœuds : ils ne représentaient pas le chemin réel.

### Correction

Les nœuds de l'Oracle et les points chauds publient leur type dans un champ public `event_type` ;
`carries_supply_risk` lit `_etype` ou, à défaut, `event_type`.

### Tests

`test_published_unrest_still_carries_no_supply_risk` (nœud tel que publié, sans `_etype` : blé sans direction, indice
actions du pays « down ») et `test_oracle_and_hotspot_nodes_publish_their_type` : en échec sur le code de #128. Le
second vérifie, pour les nœuds de l'Oracle, la présence du champ dans le code de `build_omega_graph` (construit sur
Redis) : c'est une garde de texte, pas une preuve d'exécution ; la commande de contrôle de la PR la complète.

### Autre constat du relevé

L'histoire « conflit » localisée aux États-Unis (événement 7636) ne porte que deux articles faux (« *A final farewell
to NYC's horse carriage industry* », « *Trump lobt Schmähvideo gegen Demokratin* »), sans doute antérieurs aux
correctifs de l'Oracle ; elle pousse encore le maïs, le soja, l'or et le gaz. Le nettoyage des articles mal classés
avant #125 est en attente de la décision de l'auteur (après lundi).

### Entrée du Trade-Bot modifiée

`omega:directions` (v1 et v2 de la même façon) : les troubles sociaux ne poussent plus les matières premières d'un
pays (blé par la France, WTI par le Venezuela). Déployé le 24/10/2026 à 23:52 heure de Paris (21:52 UTC ;
`a358b7e`, #129). Contrôle du serveur : blé 3,42 → 2,66, plus aucune explication « Social Unrest » ; collecte des
intrants, cinq sources sur cinq.

## Addendum du 25/10/2026 (28) — Le canal d'offre d'une histoire exige une guerre mesurée

### Constat (relevé du serveur après #129, 24/10/2026, 23:52)

Blé « up 2,66 » par « Pays FR : Conflict Escalation » (fusillade de Trappes, attentat isolé, et articles faux
antérieurs aux correctifs de l'Oracle) et « Pays IN : Conflict Escalation » ; maïs, soja et WTI par « Pays US :
Conflict Escalation » (deux articles faux).

### Décision de l'auteur (25/10/2026)

Un attentat isolé ne pèse pas sur les récoltes, sauf si son auteur est lié à un État producteur et que les
gouvernements rompent leurs relations (« la première des armes des États, c'est l'économie, en attaque comme en
défense ») ; empiriquement, le canal d'offre des histoires est réservé aux conflits d'une certaine intensité.

### Correction

`omega_graph.war_territories` (pays dont un point chaud porte `territory_war`, violence sur le territoire ≥ 60) ;
`carries_supply_risk(node, war, countries)` : une histoire de conflit ne porte un risque d'offre que dans l'un de ces
pays. Appliqué aux liens événement → matériau (7D) et au canal « Pays » des matières premières. Sans aucun point
chaud dans le graphe (indice de conflit absent ou périmé, ce que dit `hotspots.status`), l'intensité n'est pas mesurée
et seule la règle de type s'applique (comportement antérieur) : choix fait pour ne pas modifier les scénarios de deux
tests existants (`test_omega_directions`, `test_graph_hygiene`), qui n'ont pas d'indice de conflit ; il est testé. Le chemin « attentat → rupture diplomatique → commerce » relève des
mesures d'État et du détecteur de bascule (§1.5), non de ce canal.

### Tests

`test_an_isolated_attack_does_not_cut_a_harvest` et `test_without_a_conflict_index_only_the_type_rule_applies` :
en échec sur le code de #129. Test de #128 modifié : `test_a_conflict_story_still_carries_a_supply_risk` reçoit un
point chaud ukrainien (la guerre doit être mesurée).

### Ce qui n'est pas vérifié

L'effet sur les directions réelles ; commande de contrôle dans la PR.

### Entrée du Trade-Bot modifiée

`omega:directions` (v1 et v2 de la même façon) : plus de direction sur les matières premières d'un pays par une
histoire de conflit hors d'une guerre mesurée sur son sol. Déployé le 25/10/2026 à 01:02 heure de Paris (24/10/2026
23:02 UTC ; `3438695`, avec #130 et #132) : le serveur était resté à #129, la #131 n'avait pas été déployée avant.
Contrôle du serveur après déploiement (heure du calcul d'OMEGA non relevée) : blé et maïs 0,957 par le seul point
chaud ukrainien (conflit armé 96) ; soja 0 (il était poussé par l'histoire américaine) ; WTI 1,106 par le point chaud
iranien (77) et une anomalie radio ; Brent 0,838 par le point chaud nigérian (84). Plus aucune explication par les pays
FR, IN ou US ; aucun de ces actifs n'est orienté (sous les seuils de force ou de cohérence).

## Addendum du 25/10/2026 (29) — Archiviste : la provenance des documents déposés

### Constat

Les notes BRICS de l'archive indienne (brics2026.gov.in) ne sont servies qu'aux visiteurs depuis la France : ni
l'environnement de développement ni le serveur allemand n'y accèdent. L'auteur les télécharge à la main. Trois défauts
de l'ingestion de `SOURCES/` (`document_ingester.ingest_sources_directory`) rendaient ce dépôt infidèle :

1. **Aucune provenance** : rien ne disait d'où venait un document, quand ni comment il avait été collecté.
2. **Identifiant tiré du seul nom de fichier** (`md5(nom)`, `source_file` = nom) : deux « Joint Statement.pdf » de
   deux catégories s'écrasaient (même identifiant, mêmes clés `(source_file, page, section_title)`).
3. **Relecture complète de `SOURCES/`** à chaque appel de la route, sans moyen d'ingérer le seul dépôt.

S'y ajoutait un échec silencieux : `ingest_document` journalise une erreur et rend 0, et le rapport comptait pourtant
le fichier comme ingéré.

### Correction

- Un dépôt est un sous-dossier de `SOURCES/` portant un `PROVENANCE.json` (source, url, collected_at, method,
  category facultative). Les fichiers sont lus en remontant jusqu'au premier niveau sous `SOURCES/` ; le plus proche
  l'emporte champ par champ ; sans catégorie déclarée, la catégorie est le nom du dossier du PDF. Un
  `PROVENANCE.json` posé à la racine de `SOURCES/` est ignoré : il changerait l'identifiant des documents historiques.
- Document couvert : identifiant `md5(chemin relatif)`, `source_file` = chemin relatif, empreinte SHA-256, provenance
  enregistrée dans la table `document_provenance`. Un fichier identique à un document déjà déposé est signalé
  `doublon` (avec le document qu'il répète) et n'est pas ingéré.
- Documents sans provenance (corpus historique, NBER) : identifiant et nom inchangés.
- `POST /archiviste-v4/api/ingest-sources` accepte `{"subdir": "BRICS"}` ; un chemin qui sort de `SOURCES/` ou n'existe
  pas est refusé (400).
- Une écriture en base qui échoue compte comme échec.

### Tests

`Flask/modules/core/tests/test_archiviste_provenance.py`, 7 tests, tous en échec sur le code de #131 (celui des
documents historiques seulement parce que la table de provenance n'existait pas : c'est un test de non-régression).
Le lecteur de PDF y est une doublure : la lecture des vrais PDF n'est pas vérifiée.

### Ce qui n'est pas vérifié

L'ingestion des vrais PDF BRICS sur le serveur (texte extractible ou numérisé, langue) ; commande de contrôle dans la
PR.

Déployé le 25/10/2026 à 01:02 heure de Paris (`3438695`, avec #130 et #131). Premier appel de l'ingestion sur le
serveur avant ce déploiement : `TypeError` sur `subdir` (code de #129), rien d'ingéré.

Deuxième appel (01:06) : « database is locked » ; le verrou d'écriture était tenu par `precompute_archiviste_contexts`
(démarrée à 01:03:49, rattrapage du passage de 00:45 après le redémarrage ; WAL de 131 à 158 Mo en une minute). Les
documents concernés sont comptés en échec, sans provenance (correction de cette PR). Ingestion relancée après la fin de
la tâche (01:13:40 → 01:18:49) :

| Fichiers | Ingérés | Doublons | Vides | Sections |
|---|---|---|---|---|
| 182 | 82 | 90 | 10 | 3 351 |

Constats :

- **Les doublons sont réels** : le site affiche les mêmes neuf documents (fiche du 11 septembre, plan AEO, déclarations
  de New Delhi, de Jaipur, des ministres des finances, des sports, consensus de Chennai…) sur chaque page de catégorie,
  et le téléchargement les a pris page par page. Deux noms d'un même fichier (`ENG-Work-Plan-2025-2028-DRR.pdf`,
  `BRICS-DRR-Work-Plan-2025-2028.pdf`) sont aussi reconnus.
- **Défaut de cette PR** : un document trouvé dans plusieurs catégories ne garde que la première dans l'ordre
  alphabétique. Les neuf documents communs sont ainsi classés « Agriculture », ce qui est arbitraire (la déclaration
  des ministres des sports n'a rien d'agricole). Aucun lecteur n'utilise encore la catégorie ; correction à faire
  (toutes les catégories où le document a été trouvé).
- **Dix documents vides**, tous de 2015 à 2023 : vraisemblablement des numérisations sans couche texte (à vérifier ;
  reconnaissance de caractères non installée).

### Entrée du Trade-Bot modifiée

Aucune valeur chiffrée. La bibliothèque est lue en texte par l'outil de recherche documentaire du Trade-Bot
(`tradebot_tools`, recherche par mots-clés) et, après réindexation, par les précédents FAISS2 de l'arbitre LLM : les
documents BRICS ingérés pourront y figurer. Cette PR ne change pas ces lecteurs ; c'est le corpus qui grandit, lu de la
même façon par les deux moteurs.


## Addendum du 25/10/2026 (30) — Intrants agricoles : les flux d'engrais par bloc (sans entrée du Trade-Bot)

### Constat

Le canal d'intrants (addendum 26) mesure les prix et la dépendance aux importations, mais pas qui fournit qui. Or un
pays sanctionné ne perd pas ses ventes d'engrais, il les redirige (décision de l'auteur, 24/10/2026) : sans les flux
par fournisseur, ni le choc chez les importateurs qui appliquent les sanctions, ni la redirection vers les BRICS ne
sont visibles.

### Méthode

- **Source** : UN Comtrade, importations déclarées par les importateurs (la Russie et la Biélorussie ne déclarent
  plus depuis 2022), SH 3102 (azotés), 3104 (potassiques), 3105 (composés), années 2021 et les deux dernières, tous
  partenaires. Un appel par bloc (UE et partenaires, États-Unis et partenaires, BRICS), hebdomadaire (lundi 05:41),
  sous le gouverneur de quotas, en cache 7 jours (Redis et base). Nouveau : `ComtradeConnector.get_partner_series`
  (ventilation par partenaire, plafond de 50 000 lignes ; une réponse qui l'atteint est un échec « tronquée », jamais
  une réponse partielle silencieuse).
- **Part russe et biélorusse, en intervalle** : borne basse = importations directes ; borne haute = plus, pour la
  Belgique et les Pays-Bas, le plus petit de leurs ventes au pays et de leurs propres importations russes et
  biélorusses ; estimation proportionnelle (ventes de la plateforme × sa propre part), absente si la plateforme n'est
  pas lue. Une plateforme non lue : ses ventes entières en borne haute.
- **Bloc** : somme des importations déclarées des membres (commerce intra-bloc compris) ; évolution depuis 2021 sur
  le panel des membres déclarés les deux années.
- **Absences** : année non déclarée = absente ; fournisseur absent d'une ventilation déclarée = zéro mesuré ; poids
  publié seulement si chaque membre le déclare, poids estimés par COMTRADE signalés (`isNetWgtEstimated`).

### Relevés réels (aperçu public de COMTRADE, 25/10/2026)

| Importateur, potasse (3104) | 2021 directe | 2021 intervalle (estimation) | 2025 directe |
|---|---|---|---|
| France | 8,9 % | 8,9–27,2 % (13,6 %) | 3,7 % |
| Brésil | 44,1 % (Russie 31,6, Biélorussie 12,5) | — | 44,0 % (Russie 43,9, Biélorussie 0,07) |
| Belgique + Pays-Bas | 20,5 % | — | 0,8 % |

La France achète sa potasse en Belgique (17 % de ses importations en 2021), elle-même dépendante à 27 % de la Russie
et de la Biélorussie : d'où la largeur de l'intervalle. Au Brésil, la part totale ne bouge pas, mais la Biélorussie
disparaît au profit de la Russie : potasse biélorusse expédiée par les ports russes et déclarée russe, ou
substitution réelle ; les déclarations ne permettent pas de trancher.

### Tests

`Flask/modules/economic/tests/test_agri_flows.py`, 34 tests : les 9 tests de logique échouent sans
`get_partner_series` (le fichier ne se charge pas du tout sans le module) ; les 25 autres vérifient que chaque membre
des blocs est un déclarant de la table officielle (contrôle de configuration, vrai aussi sur l'ancien code). Valeurs
attendues calculées à la main depuis les lignes réelles. Le connecteur est doublé : les données du serveur ne sont pas
vérifiées par les tests.

### Ce qui n'est pas vérifié

- L'API avec clé du serveur (`/data/v1/get`) : paramètres multi-années et `maxRecords` ; testé seulement sur l'aperçu
  public (une année par appel). Commande de contrôle dans la PR.
- La couverture 2025 des membres des BRICS (Éthiopie, Iran, Émirats déclarent irrégulièrement).
- La composition des blocs est un choix (grands importateurs) à valider par l'auteur ; l'Arabie saoudite, au statut
  incertain, n'est pas retenue.

### Entrée du Trade-Bot modifiée

Aucune. La clé `economic:agri_inputs:bloc_flows` n'a pas encore de lecteur ; le canal du graphe (fournisseur en
guerre, sanctionné ou en choc gazier → engrais → cultures) viendra dans une PR séparée, consignée ici à sa bascule.

## Addendum du 25/10/2026 (31) — Flux d'engrais : noyaux et cercles des blocs

### Contrôle de #133 sur le serveur (25/10/2026, heure de déploiement non relevée)

La clé COMTRADE du serveur accepte les appels sur plusieurs années (`/data/v1/get`, `maxRecords`) : trois blocs lus
(3 661, 1 977 et 2 138 lignes), panels complets sauf l'Éthiopie, l'Iran et les Émirats (absents d'au moins une année).
Part russe et biélorusse, 2021 → 2025 (borne basse – borne haute) :

| Bloc (composition de #133) | Azotés | Potasse | Composés |
|---|---|---|---|
| UE et partenaires (10 pays) | 7,9–11,7 % → 11,1–14,9 % | 23,8–33,2 % → 9,0–10,8 % | 15,1–21,6 % → 12,1–13,6 % |
| États-Unis et partenaires (6) | 18,8–19,8 % → 19,7–20,6 % | 17,2–17,7 % → 8,5–8,8 % | 7,3–8,8 % → 5,8–6,4 % |
| BRICS (6 déclarés les deux années) | 10,9–11,5 % → 16,4–16,6 % | 44,0–44,5 % → 45,8–45,9 % | 18,5–19,2 % → 26,3–26,5 % |

La redirection est visible : la potasse quitte l'Europe et l'Amérique du Nord, les BRICS prennent plus d'azotés et de
composés russes ; l'Europe, elle, achète plus d'azotés russes qu'en 2021 (constat de l'auteur : « pas le choix »).

### Décisions de l'auteur (25/10/2026)

- Un bloc = un **noyau** disjoint et un **cercle** qui peut recouper les autres. L'alliance stratégique l'emporte sur
  l'accord commercial : le Brésil, l'Égypte et l'Afrique du Sud sont au noyau des BRICS et signalés dans le cercle
  européen (les écarts entre alliance stratégique et alliance commerciale sont des signaux faibles à suivre).
- Cercle européen : la liste officielle des accords commerciaux en vigueur (page « Negotiations and agreements » de la
  Commission, 84 partenaires, relevée le 25/10/2026, dont le Mercosur en accord intérimaire depuis le 1er mai 2026),
  enregistrée avec l'accord et le statut de chacun (`eu_trade_partners.json`).
- Cercle américain : les 20 partenaires d'accords de libre-échange des États-Unis (USTR), le Japon et l'UE des 27
  (dépendances technologiques et militaires, OTAN).
- La composition actuelle vaut pour toutes les années.

### Méthode

- Noyau européen lu d'un bloc (déclarant COMTRADE 97, importations hors UE par pays d'origine) : sans double comptage
  du commerce entre membres. Membres lus un par un, avec leur **prise** (part des importations russes et biélorusses
  directes des membres ÷ part de leurs importations hors UE) : la répartition réelle entre États membres (« tirer la
  couverture à soi », remarque de l'auteur).
- Lots de 20 pays par appel ; un pays déjà lu pour un bloc n'est pas redemandé ; un lot en échec est nommé et le bloc
  marqué « partiel ». Le Kosovo et le Liechtenstein (couvert par la Suisse) ne déclarent pas à COMTRADE : nommés.
- Relevé réel du déclarant 97 (aperçu public) : part russe et biélorusse des importations de l'UE 2021 → 2025, azotés
  27,5 → 21,7 %, potasse 51,3 → 17,3 %, composés 46,9 → 28,5 % ; importations d'azotés russes en valeur 764 → 996 M$.
- Vérifié en chemin : les importations d'engrais indiens de la France, de l'Allemagne, de la Belgique, des Pays-Bas, de
  l'Italie et de l'Espagne restent sous 0,2 % (2021, 2023, 2025) ; le circuit Russie → Inde → Europe concerne les
  produits raffinés (canal diesel), pas les engrais.

### Tests

`test_agri_flows.py`, 134 tests (dont 120 d'appartenance des pays des blocs à la table des déclarants) : le fichier ne
se charge pas sur le module de #133 (`blocs`, `eu_partners`, `take_ratios` absents). Prise des membres calculée à la
main depuis les lignes réelles (Belgique 1,433, France 0,555, Pays-Bas 0,256 en 2021). Connecteur doublé.

### Ce qui n'est pas vérifié

- Le volume réel des réponses avec 110 déclarants (lots de 20 ; plafond de 50 000 lignes par appel).
- La lecture mensuelle (fin 2025 : potasse russe 23,2 % des importations françaises en septembre, composés 26,6 % en
  décembre, aperçu public) : PR suivante.

### Entrée du Trade-Bot modifiée

Aucune (la clé n'a pas encore de lecteur).

### Contrôle de #134 sur le serveur

Déployé le 25/10/2026 à 02:49 heure de Paris, heure d'été (00:49 UTC ; le passage à l'heure d'hiver a lieu à 03:00 la
même nuit). Huit appels COMTRADE (lots de 20, chaque pays lu une fois), aucun lot en échec ; non déclarants : Kosovo,
Liechtenstein. Part russe et biélorusse, 2021 → 2025 (borne basse – borne haute) :

| | Azotés | Potasse | Composés |
|---|---|---|---|
| Noyau UE des 27 (hors UE, par origine) | 27,5 → 21,7 % | 51,3 → 17,3 % | 46,9 → 28,5 % |
| Cercle UE (52 à 54 pays déclarés les deux années) | 18,6–20,6 → 17,0–18,2 % | 39,8–41,6 → 32,7–33,6 % | 19,1–20,6 → 21,4–22,1 % |
| Noyau États-Unis | 20,2–21,0 → **36,2–37,5 %** | 17,9–18,1 → 10,4–10,5 % | 4,0–5,1 → 2,7–3,3 % |
| Cercle États-Unis (17 pays, UE comprise) | 22,6–23,6 → 16,1–16,6 % | 35,7–37,4 → 10,3–11,3 % | 23,3–24,4 → 15,9–16,4 % |
| Noyau BRICS (6 pays) | 10,9–11,5 → 16,4–16,6 % | 44,0–44,5 → 45,8–45,9 % | 18,5–19,2 → 26,3–26,5 % |

Les États-Unis achètent en 2025 plus d'un tiers de leurs engrais azotés importés à la Russie et à la Biélorussie (un
cinquième en 2021). Prise des membres de l'UE (azotés, 2025), les plus élevées : Chypre 4,47, Pologne 3,53, Allemagne
3,25, Finlande 2,66, Croatie 1,78 ; la prise d'un petit importateur (Chypre) varie fortement d'une année à l'autre.


## Addendum du 25/10/2026 (32) — Flux d'engrais : la lecture mensuelle

### Constat

La moyenne annuelle écrase les retournements : la remontée des achats français de potasse russe à la fin de 2025
(constat de l'auteur) ne se voit pas dans la part de l'année (3,7 %).

### Méthode

- `ComtradeConnector.get_partner_series(..., freq='M')` : mois 'AAAAMM', douze au plus par appel, clé de cache propre.
- Déclarants : UE des 27 (97), États-Unis, membres des BRICS, France, Allemagne, Italie, Espagne, Pologne, Pays-Bas,
  Belgique ; 24 mois avant le mois en cours ; lots de 9 pays × 12 mois (quatre à six appels par semaine).
- Lecture : dernier mois déclaré par le pays, part directe russe et biélorusse sur les 3 mois qui s'y terminent (tous
  déclarés, sinon absente), mêmes mois un an plus tôt, écart en points, retard du dernier mois. Les plateformes ne sont
  pas démêlées au mois : la part mensuelle est la borne basse. Noyau BRICS : membres qui déclarent les mêmes mois les
  deux années, nommés. Échec mensuel : nommé, lecture précédente datée ; l'annuel n'en dépend pas.

### Relevés réels (aperçu public, 25/10/2026)

| | Oct.–déc. 2024 | Oct.–déc. 2025 | Écart |
|---|---|---|---|
| France, potasse | 2,6 % | 5,8 % | +3,2 pts |
| France, azotés | 10,0 % | 0,9 % | −9,1 pts |
| États-Unis, azotés | 20,2 % | 37,8 % | +17,6 pts |
| Brésil, azotés | 19,3 % | 18,5 % | −0,8 pt |

Retards de déclaration au 25/10/2026 : France décembre 2025 (10 mois), États-Unis juillet 2026, UE des 27 et Brésil
août 2026 (voir l'addendum 33 : juin 2026 n'est pas manquant, c'était une réponse vide de l'aperçu public).

### Tests

7 nouveaux tests, en échec sur le code de #134 ; valeurs attendues calculées à la main depuis les lignes réelles.

### Ce qui n'est pas vérifié

Les appels mensuels avec la clé du serveur (douze périodes par appel) ; commande de contrôle dans la PR.

### Entrée du Trade-Bot modifiée

Aucune.

## Addendum du 25/10/2026 (33) — Lecture mensuelle : un mois manquant est nommé, et estimé à part en intervalle

### Défaut de l'addendum 32 (le mien)

« Juin 2026 manquant pour l'UE » est faux : la requête groupée (quatre déclarants, deux produits) a reçu de l'aperçu
public une réponse vide, vraisemblablement un plafond d'appels ; interrogé seul, juin 2026 répond (UE des 27, azotés :
106,8 M$, dont 15,1 M$ russes et biélorusses). Le test de #135 garde un mois retiré, désormais présenté comme simulé.

### Décision de l'auteur (25/10/2026), après vérification

L'auteur proposait de combler un mois manquant par la moyenne de ses voisins. Vérifié sur le cas réel : la part de
juin 2026 (14,2 %) est trois fois celle de mai (4,0 %) et de juillet (5,4 %), parce que les engrais arrivent par
cargaisons (juin 2025 : 54,3 %) ; l'interpolation donne 4,6 % pour juin–août 2026 au lieu de 6,3 %. Décision : données
réelles, toujours ; une donnée absente reste absente ; une estimation n'est publiée qu'à côté, en intervalle.

### Méthode

- La part mesurée sur 3 mois reste absente, et le mois manquant est nommé (`missing_months`).
- Si un seul mois manque et que ses deux voisins sont déclarés, avec au moins 6 de ses 12 mois précédents déclarés :
  `share_rb_3m_estimated` = intervalle (sa part et son volume entre le minimum et le maximum de ces mois déclarés),
  estimation centrale = moyenne des deux voisins ; classe « estimée », mois interpolé, méthode et mise en garde
  écrits dans la donnée (validation de l'auteur : « on précise bien ce qu'il est »). Même chose pour
  les mêmes mois un an plus tôt ; l'écart estimé est un intervalle (`delta_pts_estimated`).
- Pour les moteurs (PR B2), la largeur de l'intervalle compte comme de l'ignorance.

Contrôle sur le cas réel (juin 2026 retiré) : intervalle 4,2–37,6 %, estimation centrale 4,6 %, part réelle 6,3 %
dans l'intervalle ; écart sur un an : −23,5 à +9,9 points. L'intervalle est large parce que l'histoire contient le pic
de juin 2025 : c'est l'ignorance réelle.

### Contrôle de #135 sur le serveur, et un second défaut (le mien)

Déployée le 25/10/2026 à 02:15 heure de Paris, heure d'hiver (01:15 UTC ; le passage à l'heure d'hiver a eu lieu à
03:00 heure d'été, 01:00 UTC). Quatre appels mensuels (lots de 9 pays × 12 mois), 22 448 lignes, aucun échec : la
clé du serveur accepte douze périodes par appel. UE des 27, azotés, juin–août : 27,7 % (2025) → 6,3 % (2026), soit
le calcul à la main ; potasse 24,7 → 21,2 %, composés 31,5 → 16,8 % ; États-Unis, azotés, mai–juillet : 43,7 →
31,8 %. Derniers mois déclarés : Chine décembre 2024, Afrique du Sud mai 2026, France décembre 2025, les autres de
juin à août 2026.

Défaut : l'agrégat mensuel du noyau BRICS calait sa fenêtre sur le dernier mois du membre le plus en retard ; la
Chine (décembre 2024) le reportait hors des 24 mois lus, et le noyau BRICS disparaissait de la lecture mensuelle.
Correction : la fenêtre se termine au dernier mois médian des membres ; les membres en retard sont nommés avec leur
dernier mois (`stale`).

### Tests

3 nouveaux tests (mois manquant estimé, garde-fous de l'estimation, membre en retard), en échec sur le code de #135 ;
valeurs attendues calculées à la main.

### Entrée du Trade-Bot modifiée

Aucune.


### Contrôle de #136 sur le serveur

Déployée le 25/10/2026 à 02:47 heure de Paris, heure d'hiver (01:47 UTC). Le noyau BRICS mensuel réapparaît : fenêtre
mai–juillet 2026, panel Brésil, Inde, Indonésie (Chine en retard, décembre 2024 ; Afrique du Sud et Égypte sans les
mêmes mois). Part russe et biélorusse, 2025 → 2026 : azotés 21,1 → 20,4 %, potasse 42,1 → 35,4 %, composés
22,7 → 27,1 %. Lectures de l'UE et des États-Unis inchangées (mêmes données, cache).

### Les droits de douane européens expliquent les ruptures (source confirmée par l'auteur)

Access2Markets (Commission européenne), 23/07/2025 : règlement (UE) 2025/1227, applicable au 1er juillet 2025. Les
engrais russes et biélorusses azotés (SH 3102) et composés (3105 20, 30, 40, 51, 59, 90) paient 6,5 % plus un
prélèvement de 40 €/t (azotés) et 45 €/t (composés) en 2025-2026. **La potasse (3104) n'est pas visée.** Les lectures mensuelles concordent : UE, juin–août, 2025 → 2026, azotés −21,4 pts et composés −14,7 pts
(produits taxés), potasse −3,5 pts (non taxée). Le pic de juin 2025 (54,3 % des azotés importés par l'UE) précède
l'entrée en vigueur du 1er juillet : stockage avant la mesure. Juin 2026 (14,2 %, contre 4,0 % en mai et 5,4 % en
juillet) précède à nouveau un 1er juillet, qui est bien un palier (ci-dessous).

**Barème vérifié** (texte du règlement fourni par l'auteur, JO L du 20.6.2025, lu le 25/10/2026), article 1er,
paragraphe 2, en plus de 6,5 % ad valorem :

| Période | Azotés (3102) | Composés (3105 20, 30, 40, 51, 59, 90) |
|---|---|---|
| 1er juillet 2025 – 30 juin 2026 | 40 €/t | 45 €/t |
| 1er juillet 2026 – 30 juin 2027 | 60 €/t | 70 €/t |
| 1er juillet 2027 – 30 juin 2028 | 80 €/t | 95 €/t |
| à partir du 1er juillet 2028 | 315 €/t | 430 €/t |

**Erreur corrigée** : j'avais écrit plus haut (et dans le dossier O2) « porté à 430 €/t en 2028 » pour les deux
produits ; 430 €/t ne vaut que pour les composés, les azotés passent à 315 €/t. L'erreur n'est entrée dans aucun
calcul (l'échéancier ne contenait que le palier de 2025).

Deux mécanismes non datés, consignés sans entrer dans le canal :

- **seuils de volume** (art. 1er, par. 3) : si les importations cumulées des produits visés atteignent 2,7 Mt
  (juillet 2025 – juin 2026), 1,8 Mt (2026-2027) ou 0,9 Mt (2027-2028), la Commission impose sous 21 jours le palier
  final (315 et 430 €/t) pour le reste de la période. C'est un déclencheur institutionnel mesurable par les flux
  (tonnes russes et biélorusses importées par l'UE des 27) : à brancher plus tard, avec la règle de franchissement
  fixée avant tout résultat ;
- **surveillance des prix** (art. 2) : pendant quatre ans à partir du 21 juin 2025, la Commission suit les prix des
  engrais ; s'ils dépassent nettement ceux de 2024, elle peut proposer de suspendre les droits sur les autres origines.

Corroboration de contexte (presse, non mesurée par le système) : l'économiste en chef de la FAO, Maximo Torero
(economiematin.fr, octobre 2026), annonce une hausse des prix alimentaires dès la fin 2026, plus forte en 2027 ; il
compte trois à six mois de transmission des matières premières aux prix alimentaires, cite le détroit d'Ormuz (pétrole
et gaz, donc engrais azotés) et le passage des agriculteurs américains du maïs et du blé au soja, moins gourmand en
azote. Cela ne remplace pas le contrôle des z réels sur le serveur (addendum 34).

## Addendum du 25/10/2026 (34) — OMEGA : le canal d'intrants agricoles

### Constat

Le graphe ne connaissait la guerre que par le pays producteur (canal d'offre, addenda 25 et 28). Une guerre menée à
l'étranger, des sanctions, des droits de douane ou un choc gazier n'atteignaient pas l'agriculture, alors que les
collectes des intrants (addendum 26) et des flux par bloc (addenda 30 à 33) le mesurent.

### Décisions de l'auteur (25/10/2026)

Besoins agronomiques validés (azote pour le blé, le maïs et le riz ; potasse et phosphate pour le soja) ; producteurs
d'engrais hors Russie inclus (« l'offre n'est pas extensible ») ; répercussions agricoles à un an au moins (couche
lente) ; mesures datées prises en compte sans sous-estimer le signal ; apprentissage automatique du motif à venir.

### Méthode

`omega_graph.inputs_wiring` (nœuds de fond `input_*`, groupe « intrants ») :

- choc de prix (z sur 3 mois ≥ 2, transmission z / 4 plafonnée à 1) : urée → azotés, DAP (à défaut TSP) →
  phosphatés, chlorure de potassium → potasse, gaz Europe et États-Unis → azotés (0,8) ;
- décrochement mesuré (≤ −10 pts) de la part russe et biélorusse dans l'UE des 27 ou aux États-Unis → producteurs hors
  Russie (substitution, transmission |Δ| / 40) ; une part estimée ne déclenche rien ;
- mesure datée dans les 60 jours (`scheduled_measures.json`, source et barème vérifiés) : les quatre paliers du
  règlement (UE) 2025/1227 (1er juillet 2025, 2026, 2027 et 2028), poids 0,6 pour les paliers modérés et 1,0 pour
  celui de 2028, qui multiplie le prélèvement (×3,9 pour les azotés, ×4,5 pour les composés) ; une échéance sans poids
  déclaré ne compte pas (aucun poids par défaut). Prochain déclenchement : à partir du 2 mai 2027 (palier du
  1er juillet 2027) ;
- engrais → cultures (`input_cost`, besoins : blé, maïs 1,0 / 0,5 / 0,3 à 0,5 ; riz 1,0 / 0,4 / 0,4 ; soja azote
  0,3, phosphate 0,8, potasse 1,0) ; engrais → producteurs hors Russie (`input_price`) ;
- `omega_directions` : liens signés (+), cultures ancrées (WHEAT, CORN, SOYBEAN, RICE), producteurs ancrés (CF,
  YAR.OL, NTR, MOS, ICL, SDF.DE, s'ils sont suivis) ; tous les intrants forment une source par actif
  (`fond_intrants`), distincte des points chauds ; chemins en couche lente ;
- pare-feu des vitalités : les nœuds suivent la fraîcheur de leur clé source ; méta `inputs` du graphe.

### Tests

`Flask/modules/core/tests/test_omega_inputs.py`, 8 tests, tous en échec sur le code de #136 (dont l'échéancier
réel : rien dans les 60 jours au 25/10/2026, palier de 2027 actif au 15 mai 2027 ; une échéance sans poids ignorée) ; doublures de prix
construites, décrochement mensuel de l'UE repris de la lecture réelle (azotés 27,7 → 6,3 %, −21,4 pts).

### Ce qui n'est pas vérifié

Les z réels du Pink Sheet sur le serveur (le gaz européen est passé de 18,1 à 25,4 $/MMBtu de juillet à septembre
2026 : un choc des azotés, donc des céréales, est possible dès le premier calcul) ; commande de contrôle dans la PR.

### Entrée du Trade-Bot modifiée

`omega:directions` (v1 et v2 de la même façon) : les cultures (blé, maïs, soja, riz) et les producteurs d'engrais hors
Russie suivis reçoivent une direction de couche lente quand un choc d'intrants est mesuré ; le décrochement mesuré de
l'offre russe des azotés dans l'UE (−21,4 pts) oriente dès maintenant les producteurs d'azotés suivis à la hausse.
Date de bascule : déploiement le 25/10/2026 à 03:32 heure de Paris, heure d'hiver (02:32 UTC) ; la première
lecture du canal est le balayage OMEGA suivant (02:45 UTC, toutes les 15 minutes). Le contrôle lancé juste après le
redémarrage lisait encore le graphe de 02:30:46 UTC, calculé par l'ancien code (`inputs : None`) ; à refaire.

## Addendum du 25/10/2026 (35) — Veille des mesures commerciales de l'UE (Access2Markets)

### Constat

L'échéancier des mesures datées (`Flask/lib/scheduled_measures.json`) ne vit que si quelqu'un pense à le tenir.
Access2Markets (Commission européenne) annonce les mesures commerciales de l'UE mais n'a pas d'API ; des mises à jour
manuelles (téléchargements groupés) seraient oubliées (remarque de l'auteur, 25/10/2026).

### Décision de l'auteur (25/10/2026)

Veille automatique de la page d'actualités, **détection seulement** ; chaque échéance reste validée à la main, après
lecture du règlement et de son barème.

### Méthode

`Flask/modules/economic/trade_measures_watch.py`, tâche `geopol.economic.trade_measures_watch` (chaque jour à 06:13,
heure de Paris, file `data`), clé `economic:trade_measures:watch` (90 jours) :

- lecture des deux premières pages d'actualités en français (vingt annonces, une dizaine de mois au rythme constaté) :
  date, titre, résumé, lien ;
- candidate : annonce qui nomme les engrais (dont le MACF, qui les taxe), l'énergie ou des produits agricoles
  (priorité « intrants »), ou qui annonce une mesure commerciale (droits, contingents, sauvegarde, sanctions,
  préférences, accord commercial ; priorité « mesure ») ; origines et références de règlement relevées ;
- connue : même lien d'annonce (`announcement`) ou même règlement (`regulation`) qu'une entrée de l'échéancier ;
- nouvelle : jamais vue ; envoyée sur Telegram (texte brut, mode muet respecté), une fois. Une annonce que l'envoi n'a
  pas pu porter n'est pas marquée vue et repart à la lecture suivante ;
- première lecture : l'historique est enregistré, seules les annonces du dernier mois sont signalées ;
- échec dit : site injoignable ou page sans annonce lisible (structure changée) → `success: False` et la raison ; la
  liste précédente est gardée avec sa date (`items_as_of`).

Lecture du 25/10/2026 (fixtures des tests) : 20 annonces, 13 candidates dont 3 de priorité « intrants » (engrais
russes et biélorusses, MACF, produits agricoles ukrainiens) ; l'annonce des droits sur les engrais russes et
biélorusses (23/07/2025) est reconnue par son lien, d'où 12 candidates à lire ; seule l'annonce du 9 octobre 2026 (Arménie, règlement (UE)
2026/2269) serait signalée à la première lecture.

### Tests

`Flask/modules/economic/tests/test_trade_measures_watch.py`, 9 tests sur deux vrais extraits du site ; doublures :
une annonce construite (droits sur l'urée, absente du site), un faux Redis, un faux Telegram. Code nouveau : sur
l'ancien code, les tests échouent à l'import.

### Ce qui n'est pas vérifié

L'envoi Telegram depuis le worker `data` (le bot doit y être initialisé : la clé dit `notified.reason` sinon) ; la
tenue de la structure de la page dans le temps (un changement est un échec dit, pas un silence).

### Entrée du Trade-Bot

Aucune : la veille n'écrit rien que les moteurs lisent.

## Addendum du 25/10/2026 (36) — Actes de l'UE lus par Cellar

### Constat

La veille Access2Markets (addendum 35) dit qu'un acte existe, pas ce qu'il contient. EUR-Lex refuse les lectures
automatiques (réponse 202 vide, non contournée). Cellar, le canal de réutilisation de l'Office des publications, sert
les textes du Journal officiel par numéro CELEX (XHTML de la version publiée), sans restriction : vérifié le
25/10/2026 sur les règlements 2025/1227, 2026/1384, 2026/1395, 2026/1455 et 2026/2269.

### Décisions de l'auteur (25/10/2026)

Connecteur validé ; la veille lit les actes et l'avis en donne le résumé ; découverte d'actifs exposés plus tard, avec
la quarantaine des nouveaux tickers. Canal d'OMEGA limité aux intrants (option 1 : engrais, énergie, agriculture) ;
acier, métallurgie lourde et armement ensuite (option 2, en partie déjà nourrie par les matériaux stratégiques du
Quant-Lab). Règle de signe : un droit relevé sur une origine favorise les producteurs des autres origines ; un droit
abaissé pour une origine favorise ses producteurs, à destination de l'UE. Clauses conditionnelles : rendez-vous datés,
visibles, sans direction (aucune valeur fabriquée). Ces trois dernières décisions s'appliquent à la partie OMEGA, à
venir ; elles ne changent encore aucune entrée.

### Méthode

`Flask/modules/economic/eu_acts.py` :

- numéro d'acte → CELEX (`2026/1455` → `32026R1455`) ; lecture `publications.europa.eu/resource/celex/<CELEX>`
  (anglais) ; dépôt `SOURCES/UE_Actes/<année>/<CELEX>.xhtml.gz` et son extraction `.json`, avec `PROVENANCE.json`
  (l'Archiviste n'ingère que des PDF : l'ingestion HTML viendra avec la PR « écritures sûres ») ; index Redis
  `economic:eu_acts:index` (un an) ;
- extraction déterministe, **dispositif seul** (les considérants racontent l'historique, les notes citent d'autres
  actes) : dates et leur rôle (début, fin, échéance « by », point de contrôle « on »), avec l'article et la phrase ;
  droits (ad valorem, spécifique en €/t avec leurs dates, taux uniques « shall be 0 % ») ; chapitres du tarif par
  annexe (lignes de chapitre seulement quand la première colonne est le code NC ; pied de page ELI/ISSN et numéros
  d'actes cités exclus) ; sujets du canal (31 engrais, 27 énergie, 01 à 24 agriculture) et hors canal ; pays cités ;
- classe « extrait automatiquement, non relu » ; échec dit (Cellar injoignable, page sans article) ;
- la veille lit au plus quatre actes par passage, chacun une fois ; l'avis porte une ligne par acte (application,
  rendez-vous, chapitres, pays) ; tâche à la demande `geopol.economic.eu_act_read`.

Lecture des trois textes réels :

- 2025/1227 : les huit paliers (azotés 40/60/80/315 €/t, composés 45/70/95/430 €/t, aux mêmes dates) sont retrouvés
  automatiquement, identiques à la lecture humaine de l'échéancier ;
- 2026/1455 : application du 1er juillet 2026 au 31 décembre 2029 (art. 8) ; droit à 0 % (art. 1) ; rendez-vous
  1er décembre 2026 (rapport, art. 3), 31 décembre 2026 (test acier, art. 3), 2 janvier 2027 (bilans trimestriels,
  art. 7) ; annexe I : 78 chapitres dont 27, 31, 72 et 87 ;
- 2026/1384 (acier, remplace la sauvegarde 2019/159) : application au 1er juillet 2026, preuve du pays de coulée
  (« melt and pour ») au 1er octobre 2026, contingents annuels de 18,35 Mt, droit hors contingent de 50 % y compris
  pour les partenaires d'accords et le SPG (Islande, Liechtenstein, Norvège exceptés) ; chapitres 72 et 73, hors canal.

### Tests

`Flask/modules/economic/tests/test_eu_acts.py`, 7 tests sur les trois XHTML réels de Cellar (fixtures compressées) :
le barème de 2025/1227 est comparé à l'échéancier lu par l'auteur ; doublures : un faux Cellar (échec, page vide), un
faux Redis. Code nouveau : sur l'ancien code, les tests échouent à l'import.

### Ce qui n'est pas vérifié

Les règlements d'exécution et délégués (titres « COMMISSION IMPLEMENTING REGULATION ») : la lecture est prévue, aucun
n'a été essayé ; les directives et décisions (CELEX `L`, `D`) non plus. Les 272 lignes de contingents de 2026/1455 ne
sont pas relevées une à une (chapitres seulement). Telegram n'est pas configuré dans le processus qui a lancé la
veille sur le serveur (25/10/2026, 04:08) : l'avis ne part pas, l'annonce reste non vue et repart à chaque lecture.

### Entrée du Trade-Bot

Aucune : l'extraction n'entre dans aucun calcul.

## Addendum du 25/10/2026 (37) — Mesures datées des actes de l'UE : validation par exception

### Constat

Une mesure n'entrait dans le canal d'intrants que si l'auteur l'inscrivait à la main dans l'échéancier : une mesure
oubliée ne comptait pour rien (biais de délai), et le choix de ce qui comptait restait le sien (biais de sélection),
sans règle à laquelle le comparer. Telegram n'est pas configuré sur le serveur (`TELEGRAM_BOT_TOKEN` et
`TELEGRAM_CHAT_ID` absents de `.env`, contrôle de l'auteur du 25/10/2026) : aucun avis ne peut le prévenir.

### Décisions de l'auteur (25/10/2026)

Charge inversée avec un délai de relecture de **48 heures** (« pour ne pas passer à côté d'éléments provoquant des
inerties rapides ») ; poids = variation du droit en équivalent ad valorem / **25 points**, plafonné à 1 ; **sans prix
mesuré, pas de poids** ; règle de signe par origine ; rendez-vous sans direction ; journal des décisions comparé à la
règle (« méthode expérimentale empirique classique »).

### Méthode

`Flask/modules/economic/eu_measures.py`, tâche horaire `geopol.economic.eu_measures_refresh` (minute 27, file `data`),
clé `economic:eu_measures:active` ; état et journal sous `SOURCES/UE_Actes` (`measures_state.json`, `decisions.jsonl`,
ajout seul) ; route super-administrateur `/economic/api/eu-measures` (lecture) et
`/economic/api/eu-measures/<id>/decision` (confirmer, corriger avec un poids entre 0 et 1, rejeter ; raison
obligatoire).

- Une mesure par palier daté (droit spécifique avec sa date) et par produit (3102 azotés, 3105 et 3103 phosphatés,
  3104 potasse, chapitre 31 les trois) ; base = palier précédent du même acte ; au premier palier, seul le droit
  spécifique compte (le taux antérieur n'est pas dans l'acte) ; un taux unique sans base (« shall be 0 % ») n'a pas de
  poids.
- Conversion : €/t ÷ (prix Pink Sheet $/t ÷ EUR/USD) × 100 ; prix : urée (azotés), DAP puis TSP (phosphatés), chlorure
  de potassium ; change : dernière clôture `EURUSD=X` de l'archive des cours, au plus vieille de 10 jours. Prix et
  change utilisés sont publiés avec la mesure.
- Statuts : en relecture (48 h depuis la première détection), entrée non relue, confirmée, corrigée (poids humain, poids
  automatique gardé), rejetée (visible), rendez-vous sans poids, échéancier (lecture de l'auteur, prioritaire, non
  comptée deux fois).
- Graphe : nœud `measure_eu_…` (poids, statut, prix, change) vers les producteurs selon la règle de signe ; droit
  relevé sur la Russie et la Biélorussie → tous les producteurs suivis ; sur une autre origine → producteurs hors de
  cette origine ; droit abaissé → producteurs de l'origine (CF, MOS : États-Unis ; NTR : Canada ; YAR.OL : Norvège ;
  ICL : Israël ; SDF.DE : Allemagne). Horizon de 60 jours, comme l'échéancier.
- Rendez-vous : nœuds `rdv_…` sans variation ni lien, dans les 60 jours ; dans `omega:directions`, chaque culture et
  chaque producteur concerné porte ses rendez-vous (`rendezvous`), repris dans le dossier du v1
  (`omega_direction.rendezvous`) et dans l'extrait du dossier du v2 (`omega_rendezvous`).

Premier retour d'expérience (doublures de prix : urée 400 $/t, DAP 650 $/t, 1,08 $/€ ; à refaire avec les vrais prix) :
la règle donne aux paliers modérés du règlement 2025/1227 des poids de 0,17 à 0,43, l'auteur 0,6 ; au palier de 2028,
1,0 des deux côtés ; écart moyen 0,26. Les paliers de 2025/1227 restent ceux de l'échéancier (lecture de l'auteur).

### Tests

`Flask/modules/economic/tests/test_eu_measures.py` (7 tests : poids calculés à la main, sans prix ni change pas de
poids, 48 heures, priorité de l'échéancier, décisions et journal, rendez-vous, route 401/403/400/404/200) ;
`Flask/modules/core/tests/test_omega_inputs.py` (5 tests de plus, en échec sur l'ancien code : règle de signe pour la
Russie, les États-Unis à la baisse et à la hausse, mesure sans origine ou sans poids, rendez-vous sans direction et
dans le dossier) ; `Flask/modules/tradebot/tests/test_engine_v2.py` (rendez-vous dans l'extrait du dossier du v2).

### Ce qui n'est pas vérifié

Les vrais poids (prix Pink Sheet et change du serveur) ; la présence de `EURUSD=X` dans l'archive du serveur ; le
pays de production des producteurs suivis est leur pays principal (CF a aussi des usines au Canada et au Royaume-Uni,
Yara dans toute l'Europe) ; les droits ad valorem seuls (annexe I de 2025/1227, 50 % sur des produits agricoles) ne
sont pas relevés par l'extraction.

### Entrée du Trade-Bot modifiée

`omega:directions` (v1 et v2 de la même façon) : les producteurs d'engrais suivis reçoivent une direction de couche
lente quand une mesure extraite entre (48 h après sa détection ou sur décision), et les cultures et producteurs
portent leurs rendez-vous datés, sans direction, dans les dossiers des deux moteurs. Aucune mesure extraite n'est
active à ce jour : les paliers connus sont ceux de 2025/1227, déjà dans l'échéancier, et aucun ne tombe dans les 60
jours. Date de bascule : déploiement le 25/10/2026 à 04:51 heure de Paris (03:51 UTC).

### Contrôle sur le serveur (25/10/2026, après 04:51)

Change mesuré : 1,1204 $/€ (clôture `EURUSD=X` du 23/10/2026). Tout le reste est à zéro (aucune mesure, aucun
rendez-vous) : l'index des actes (`economic:eu_acts:index`) était vide. **Défaut de ma conception (addendum 36)** : la
veille ne lisait que les actes des annonces nouvelles ; sa première lecture avait marqué l'historique comme vu, si bien
que 2026/1455, 2026/1384 et 2026/1395 n'auraient jamais été lus, et 2025/1227, cité par aucun numéro dans son annonce,
non plus. Correctif : à chaque passage, la veille lit aussi les actes des annonces candidates déjà vues (non connues)
et ceux de l'échéancier, quatre au plus par passage, chacun une fois (test en échec sur l'ancien code).

Lecture manuelle des trois actes par Cellar sur le serveur (25/10/2026, après 04:51) : déposés sous
`SOURCES/UE_Actes/2025` et `2026`. **Premier retour d'expérience sur les vrais prix** (urée 407,5 $/t et DAP
800,6 $/t, Pink Sheet de septembre 2026 ; 1,1204 $/€) :

| Palier de 2025/1227 | Azotés : Δ (pts) | règle | auteur | Composés : Δ (pts) | règle | auteur |
|---|---|---|---|---|---|---|
| 1er juillet 2025 | 11,0 | 0,44 | 0,6 | 6,3 | 0,25 | 0,6 |
| 1er juillet 2026 | 5,5 | 0,22 | 0,6 | 3,5 | 0,14 | 0,6 |
| 1er juillet 2027 | 5,5 | 0,22 | 0,6 | 3,5 | 0,14 | 0,6 |
| 1er juillet 2028 | 64,6 | 1,0 | 1,0 | 46,9 | 1,0 | 1,0 |

Écart moyen 0,27. Les flux mesurés réagissent plus que le coût : au palier de juillet 2025 (11 points pour les
azotés), la part russe et biélorusse des azotés importés par l'UE est passée de 27,7 % à 6,3 % (juin–août, −21,4
pts), avec le pic de stockage de juin 2025 (54,3 %) ; au palier modéré de juillet 2026 (5,5 points), un nouveau pic de
juin (14,2 %, contre 4,0 % en mai et 5,4 % en juillet). La règle mesure le coût du palier ; les flux répondent aussi à
l'anticipation (paliers suivants, seuils de volume). Le poids de l'auteur reste celui de l'échéancier ; la règle
n'est pas changée (elle est fixée avant tout résultat) : la comparaison continue avec les prochains actes.

Rendez-vous de 2026/1455 publiés : 1er décembre 2026 (rapport, art. 3 ; dans la fenêtre de 60 jours), 31 décembre
2026 (test acier, art. 3), 2 janvier 2027 (bilans, art. 7), 30 juin 2029 (évaluation, art. 7).

## Addendum du 26/10/2026 (38) — RAG : données calculées, actes de l'UE, documentation ; doublons et reconstruction

### Constat (état des lieux et mesure sur le serveur, 26/10/2026)

Le RAG (`Flask/rag_indexer.py`, BGE-M3 et FAISS, dix domaines) ignorait tout le travail des dernières semaines : prix
des intrants, flux d'engrais par bloc, actes de l'UE et mesures datées, rendez-vous, veille Access2Markets, directions
d'OMEGA, méthodologie et audit ; le domaine `economic` ne contient que des cours. Aucune classe de donnée n'était
portée : un rapport pouvait présenter une estimation comme une mesure. Mesure des index sur le serveur :

| Domaine | Morceaux | Identiques | Âge |
|---|---|---|---|
| archive | 30 663 | 15 219 | 8,1 h |
| conflict | 16 120 | 1 359 | 14,4 h |
| demo | 5 000 | 0 | 1 053,9 h |
| economic | 32 | 10 | 1 171,6 h |
| intelligence | 312 | 29 | 12,8 h |
| relations | 567 | 2 | 6,8 h |
| rss | 64 874 | 2 253 | 4,3 h |
| sdr | 59 | 0 | 1 056,9 h |
| security | 1 890 | 1 697 | 10,7 h |
| social | 69 742 | 4 599 | 2,6 h |

Défauts : les domaines Redis (`security`, `intelligence`) sont réextraits à chaque mise à jour sans vidage (90 % de
doublons dans `security`) ; les doublons d'`archive` viennent des PDF NBER (w27403.pdf : 816 morceaux identiques ;
cause dans la base de l'Archiviste non établie) ; `demo` et `sdr`, que seule la reconstruction du dimanche met à
jour, ont environ 44 jours : elle n'atteint plus ses derniers domaines (hypothèse : limite de 4 heures, dans l'ordre
rss, economic, conflict, social, sdr… ; journaux non trouvés, non vérifiée) ; `economic` figé depuis 49 jours sans
message (base économique absente du processus, hypothèse) ; après une reconstruction complète d'`archive`, le
curseur des sections de PDF n'était pas remis à zéro (PDF déjà indexés perdus).

### Décisions de l'auteur (26/10/2026)

Historique conservé (une note par calcul) ; ordre : intrants, actes et mesures, OMEGA, puis théorie des jeux ; classe
de chaque donnée citée dans les rapports.

### Méthode

- `Flask/rag_notes.py` : notes datées, classe en tête du texte (`[mesurée · COMTRADE (ONU) · 2025] …`), une valeur
  absente ne fait pas de note ; trois domaines : `mesures` (prix Pink Sheet, flux par bloc annuels en intervalle,
  mensuels mesurés, mois estimés en intervalle, actes résumés, mesures datées et leur statut, rendez-vous, journal des
  décisions, annonces Access2Markets, directions OMEGA), `actes` (texte officiel par article, depuis
  `SOURCES/UE_Actes`), `documentation` (méthodologie par section, audit et dossier O2 par addendum, datés).
- Empreinte de chaque morceau (source et texte) : un morceau déjà indexé n'est pas ajouté ; une valeur nouvelle l'est
  (historique) ; tâche ponctuelle `geopol.rag.dedupe_indexes` pour nettoyer les index existants sans revectoriser.
- Reconstruction du dimanche : une tâche par domaine (`geopol.rag.reindex_one_domain`), petits domaines d'abord ; une
  coupure ne fait perdre que le domaine en cours ; les domaines dont l'historique ne vit que dans l'index (`mesures`,
  `security`, `intelligence`) ne sont pas vidés, seules les valeurs nouvelles s'ajoutent.
- Curseur des PDF remis à zéro avec l'index ; date de collecte et organisme des PDF déposés (`document_provenance`) ;
  base économique absente dite.
- Rapports : consigne de garder la classe d'une donnée (estimation avec ses bornes, extraction non relue dite telle).
- Méthodologie §4.2 réécrite (13 domaines, micro-service BGE-M3, rythme réel) et journal.

La théorie des jeux, l'Oracle et les autres indicateurs (LSI, ICR, tension du fret, indice de conflit) viendront dans
un lot suivant.

### Tests

`Flask/modules/ia/tests/test_rag_enrichment.py`, 13 tests (dont l'historique gardé par la reconstruction) : notes et classes sur les vrais actes de Cellar et des
publications construites au format des clés ; empreintes (lot, index, source différente) ; positions à garder ;
curseur des PDF ; base économique absente ; routage ; chaîne du dimanche qui continue après un échec. Sept échouent sur
l'ancien indexeur (les six autres portent sur le module nouveau). FAISS n'est pas installé en intégration continue :
faux index et faux vectoriseur.

### Ce qui n'est pas vérifié

Les vrais index après déploiement (dédoublonnage, nouveaux domaines) ; la durée des reconstructions de `rss` et
`social` ; la cause des doublons NBER dans la base de l'Archiviste ; les journaux de la reconstruction du dimanche.

### Entrée du Trade-Bot

Aucune entrée chiffrée ne change. Les précédents de l'arbitrage du v2 interrogent les seuls domaines `economic`,
`conflict` et `rss` (`arbiter_v2.search_precedents`) : les nouveaux domaines n'y entrent pas ; le dédoublonnage
retire des copies identiques de ces domaines, ce qui peut faire entrer d'autres documents parmi les cinq premiers
précédents (même information, moins de répétitions). Le v1 n'interroge pas le RAG.

## Addendum du 26/10/2026 (39) — RAG : index partagés entre processus

### Constat

Après le déploiement de l'addendum 38, l'auteur lance depuis un shell, comme la PR le demandait, le dédoublonnage puis
la reconstruction des trois nouveaux domaines. Le dédoublonnage réussit :

| Domaine | Avant | Après |
|---|---|---|
| `security` | 1 890 | 210 |
| `archive` | 30 663 | 15 450 |
| `social` | 69 742 | 65 122 |
| `conflict` | 16 120 | 15 477 |
| `rss` | 64 874 | 64 553 |
| `intelligence` | 312 | 196 |
| `economic` | 32 | 22 |
| `relations` | 567 | 566 |

`mesures` est ensuite reconstruit (104 morceaux en 97 s). La reconstruction d'`actes` est en cours, à environ 3,5 s par
morceau.

La lecture du code montre un défaut. Il vient en partie de la consigne de la PR, qui faisait lancer les tâches depuis
un shell :
- chaque processus charge les index une fois, à sa création, et ne les relit jamais ;
- le worker `slow` aurait donc réécrit, à sa passe incrémentale suivante (toutes les 2 heures à :43), la copie
  chargée à son démarrage : les doublons revenaient dans `rss`, `social`, `conflict`, `archive`, etc. ;
- rien n'empêchait deux processus d'écrire le même domaine en même temps (le shell sur `actes`, le worker à son
  tour de rotation) ;
- le fichier d'état de l'indexeur (curseurs) était réécrit en entier par chaque processus, avec ses valeurs anciennes.

### Correctif

- **Verrou d'écriture par domaine**, partagé entre processus (fichier `idx_<domaine>.lock`) :
  - une passe incrémentale ne l'attend pas, elle laisse le domaine au cycle suivant ;
  - une reconstruction l'attend au plus 30 minutes, puis échoue en le disant ;
  - le dédoublonnage l'attend au plus 10 minutes, puis signale le domaine en échec (`success: False`, liste `failed`).
- **Relecture** : une fois le verrou pris, et avant chaque recherche, un index que le disque a changé est relu. Une
  relecture en échec garde la copie en mémoire et le dit.
- **Écriture entière** : fichiers temporaires puis remplacement, si bien qu'un lecteur ne voit jamais un fichier à
  moitié écrit.
- **État fusionné** : un processus n'écrit que les valeurs qu'il a changées, par-dessus l'état du disque.
- Méthodologie §4.2 et journal.

### Tests

Quatre tests dans `Flask/modules/ia/tests/test_rag_enrichment.py`. Tous échouent sur l'ancien indexeur ; deux
reproduisent le défaut lui-même :
- l'index nettoyé dans un « shell » est réécrit par le « worker » avec 4 vecteurs au lieu de 3 ;
- les curseurs d'`actes` écrits par le shell sont perdus.

Les deux autres portent sur des fonctions nouvelles (relecture, verrou). Le vrai FAISS est utilisé quand il est
installé (vérifié sur le poste de travail avec faiss-cpu 1.15.1). En intégration continue, une doublure d'index plat
(numpy) le remplace : la logique est prouvée, pas le comportement des index du serveur.

### Ce qui n'est pas vérifié

- Le verrou entre le shell et le worker sur le serveur lui-même.
- Le propriétaire des fichiers : si le shell tourne sous un autre utilisateur que le worker (root, par exemple), les
  fichiers qu'il écrit peuvent devenir illisibles ou non modifiables pour le worker. À contrôler avec
  `ls -l` dans le dossier des index.
- Le coût de la relecture dans les processus de recherche : l'index `social` fait environ 65 000 vecteurs, soit environ
  270 Mo relus après chaque passe qui le modifie.

### Entrée du Trade-Bot

Aucune entrée chiffrée ne change. Les précédents de l'arbitrage du v2 (`economic`, `conflict`, `rss`) sont lus dans
l'index tel qu'il est sur le disque, au lieu de la copie chargée au démarrage du processus.

## Addendum du 26/10/2026 (42) — Alertes des flux : l'heure de création est en UTC

### Constat

Relevé de l'auteur du 25/10/2026 : l'alerte 838 « créée le Sun, 25 Oct 2026 20:28:28 GMT » ; la trace `flux:alerts:last_run` du
même cycle (écrite 29 secondes plus tard) dit `"at": "2026-10-25T19:28:57.857004Z"`. Les deux ne peuvent pas être vraies : l'alerte
est datée **une heure plus tard** que la fin du cycle qui l'a créée.

Cause : en PostgreSQL, la colonne est `created_at TIMESTAMP DEFAULT NOW()` (`database_pg.py`), c'est-à-dire l'heure **locale du
serveur** (Paris), sans fuseau ; Flask sérialise un `datetime` naïf avec le suffixe « GMT ». L'âge d'une alerte était donc faux de
1 h (heure d'hiver) ou 2 h (heure d'été) pour tout lecteur qui se fie au suffixe. Les lecteurs du service
(`get_alerts`, `get_alerts_count`, `cleanup_old_alerts`, l'activité OMEGA) comparaient cette heure locale à `utcnow()` : une fenêtre
de 24 h couvrait en réalité 25 à 26 h. Le seul lecteur cohérent était la déduplication du générateur (`datetime.now()`).

### Correctif

- `publish_alert` écrit `created_at` explicitement, en UTC ; `acknowledge_alert` fait de même pour `acknowledged_at`
  (plus de `NOW()` ni de `CURRENT_TIMESTAMP` du serveur).
- `get_alerts` publie `created_at` en ISO 8601 suffixé `Z` (`2026-10-25T19:28:28Z`), que la base rende un `datetime` ou un texte.
- La déduplication du générateur mesure sa fenêtre en UTC.
- Les colonnes et les valeurs par défaut de la base ne changent pas.

### Tests

`Flask/fluxStrategiques/tests/test_alerts_utc.py` (6 tests, process réglé sur l'heure d'Auckland pour que toute confusion
local/UTC pèse au moins 12 h). Quatre échouent sur l'ancien code : l'INSERT sans heure, l'acquittement par `CURRENT_TIMESTAMP`, la
publication « GMT » d'une heure locale, la déduplication en heure locale. Une fausse connexion remplace la base : la logique est
prouvée, **pas le fuseau de la base du serveur** (commande ci-dessous).

### Ce qui n'est pas vérifié

- Le fuseau réel de la base. Contrôle : `SELECT pg_typeof(created_at), current_setting('TimeZone'), now() FROM flux_strategiques_alerts LIMIT 1;`
  (attendu : `timestamp without time zone`, `Europe/Paris`). Si le fuseau de la session était UTC, les alertes ne seraient pas décalées
  et la migration ci-dessous ne devrait pas être lancée : comparer `created_at` de la dernière alerte à l'heure UTC de son cycle.
- Les écrans qui lisent `created_at` : seul `fluxStrategiques/views/alerts.js` le lit (`a.created_at`), sans calcul d'âge ; je ne l'ai
  pas exécuté.

### Migration réalisée sur le serveur (26/10/2026)

Contrôle de la base : `timestamp without time zone`, fuseau `Europe/Berlin` (mêmes règles d'heure d'été que Paris, donc la
conversion `AT TIME ZONE 'Europe/Paris'` est identique). Les lignes écrites avant le déploiement sont en heure locale ; celles
écrites après sont en UTC. La conversion se fait **une seule fois**, depuis `psql` (le SQL brut ne se lance pas dans le shell, et
`pg_dump` sans identifiants essaie le rôle `root`) :

```bash
cd /var/www/geopol
export DATABASE_URL="$(grep '^DATABASE_URL=' .env | cut -d= -f2- | tr -d '"'"'")"
pg_dump "$DATABASE_URL" -t flux_strategiques_alerts > ~/flux_alerts_avant_utc.sql       # sauvegarde
psql "$DATABASE_URL" <<'SQL'
BEGIN;
UPDATE flux_strategiques_alerts
   SET created_at      = (created_at      AT TIME ZONE 'Europe/Paris') AT TIME ZONE 'UTC',
       acknowledged_at = CASE WHEN acknowledged_at IS NULL THEN NULL
                              ELSE (acknowledged_at AT TIME ZONE 'Europe/Paris') AT TIME ZONE 'UTC' END
 WHERE id <= 838;      -- dernier identifiant écrit avant le déploiement ; une borne horaire mélangerait les deux échelles
SELECT id, created_at FROM flux_strategiques_alerts ORDER BY id DESC LIMIT 3;
COMMIT;   -- ROLLBACK pour essayer d'abord
SQL
```

Résultat : 600 lignes converties ; l'alerte 838 passe de 20:28:28 à 19:28:28 (trace du générateur du même cycle : 19:28:57 Z).
L'API publie `2026-10-25T19:28:28Z`. La première alerte écrite par le nouveau code (génération vers 08:15 UTC) reste à comparer à
`date -u`.

### Entrée du Trade-Bot

Aucune valeur chiffrée ne change. La fenêtre de 24 h des alertes critiques et élevées lues par le Trade-Bot (`flux_alerts`) devient
exacte au lieu de 25 à 26 h ; à reporter, avec la date de déploiement, dans le tableau des dates de bascule.

## Addendum du 26/10/2026 (40) — Score GDELT des matériaux : un « risque critique » constant

### Constat

Relevé de l'auteur du 25/10/2026, `GET /flux-strategiques/api/alerts?hours=168` : 50 alertes, dont 45 `RSS_INTERNAL` et
**5 `GDELT_SYNTHESIS` de gravité `critical`** (LITHIUM les 23, 24 et 25/10 ; COBALT les 23 et 24/10). Les cinq portent le
même score, **70/100**, et la même signature : `avg_tone` = 0.0, `countries` = `[["Unknown", 100]]`, 100 événements. Les 20
articles qu'elles citent n'ont rien à voir avec le matériau (presse locale chinoise, essais de véhicules, « penny stocks »,
un article sur Mars et la Terre pour le lithium).

Le score 70 se décompose exactement :

| Composante | Calcul | Valeur | Entrée |
|---|---|---|---|
| volume | 100 articles × 2, plafonné à 50 | 50 | mesurée (nombre d'articles renvoyés) |
| ton | \|ton moyen\| × 3, plafonné à 30 | **0** | **absente** : `mode=artlist` ne porte pas de ton ; l'appel `tonechart` a été retiré le 23/05/2026 et le ton « estimé à 0 » (commentaire du code) |
| concentration | part du pays le plus cité × 20 | **20** | **absente** : 100 % des articles ont un pays « Unknown », compté comme un pays à 100 % |

Tout matériau pour lequel l'API renvoie 25 articles ou plus, sans pays résolu, obtient donc 70 : un « risque critique »
constant, publié comme mesure. Défauts voisins trouvés dans la même chaîne :
- une requête qui échoue (HTTP 429, délai dépassé, connecteur désactivé) renvoyait une liste vide, donc
  `risk_score: 0` avec `success: True` ;
- le générateur d'alertes prenait `risk_score = 50` quand la donnée manquait ;
- la gravité d'un article valait « MEDIUM » à ton absent, c'est-à-dire pour tous (conversion copiée à cinq endroits) ;
- `api_gdelt_risk` répondait, sans appel possible, `risk_score` de `flux:risk:<matériau>:EU27` (une autre série) ou 0 ;
- la tâche `gdelt:tone:strategic_access` écrivait `avg_tone: 0.0` sans article ;
- la carte des conflits (`map:conflicts:geojson`) portait `tone: 0` pour chaque événement GDELT.

### Qui lisait ce score

| Lecteur | Effet de la valeur fabriquée |
|---|---|
| alertes des flux | 5 alertes critiques ; elles sont aussi lues par le Trade-Bot (`flux_alerts`, critiques et élevées sur 24 h) et comptées par OMEGA (alertes non acquittées sur 48 h, toutes gravités) |
| `risk_aggregator._compute_media_intelligence` | GDELT pesait **la moitié** du signal médias de chaque matériau (0,5 × 70 + 0,5 × RSS), donc le score composite du matériau et `flux:risk:*` |
| tableau de bord statique des flux | `media=` du score statique |
| Trade-Bot, `context_builder` | classement `supply_chain_risks.top_risks` |
| Trade-Bot, `decision_framework` (flux intelligence) | `gdelt_material_risk` : « risque moyen élevé (70/100) » ; `article_count` lu sous une clé inexistante (toujours 0) ; moyenne de 0 présentée comme « risque modéré (0/100) » quand aucun score n'existait |
| pont Maslow `compute_gdelt_macro_bridge` | ton macro 0.0 → `flux:macro:gdelt:risk` → entrées `gdelt_tone_*` de Maslow (poids 0,2 à 0,4) |
| indicateur de stress composite | composante `gdelt_tone` : lisait `tone: 0` de la carte des conflits |

### Correctif (les coefficients de la méthode ne changent pas)

- **Connecteur** : `_parse_article` ne met plus 0.0 à un ton absent (None). `_fetch_articles` distingue l'échec (cause) de
  « aucun article ». `get_geopolitical_risk` publie ses **composantes** (`components`, `missing`, `reason`) :
  volume = mesure ; ton = moyenne des seuls articles qui en portent un ; concentration = part du premier pays **parmi les
  articles dont le pays est résolu**. Le score (mêmes coefficients : 2 / 50, × 3 / 30, × 20 / 20) n'existe que si les trois
  le sont ; sinon `risk_score: None` et la raison. Un échec renvoie `success: False` et sa cause.
- **Point unique de conversion** ton → gravité (`fluxStrategiques/gdelt_severity.py`, mêmes seuils −5 et −2) : un ton absent
  donne une gravité absente. Il remplace les cinq copies.
- **Lecteurs** : `measured_score` / `measured_tone` ne servent que les entrées au format corrigé (avec `components`) ; les
  anciennes entrées, que le cache de second niveau garde jusqu'à 24 h, ne sont lues par personne, **sans ordre de
  déploiement à respecter**. Le signal médias ne rappelle pas l'API à chaque lecture quand l'entrée existe sans score.
- **Générateur d'alertes** : pas de synthèse sans score ; un article sans ton n'est pas une alerte ; les matériaux écartés et
  leur raison sont dans `stats["gdelt_skipped"]` (donc dans la trace `flux:alerts:last_run`).
- **Anciennes alertes de synthèse** (sans `components`) : non servies par `get_alerts` / `get_alerts_count` ni comptées par OMEGA ;
  les lignes sont conservées.
- **Tâche `precompute_flux_gdelt_signals`** : n'écrase plus la dernière mesure par une réponse d'échec, et le compte.
- **Repli de `api_gdelt_risk`** : plus de score emprunté à une autre série ni de 0 ; sans résultat, 503 avec la raison.
- **`gdelt:tone:strategic_access`** : `avg_tone: None` sans article ; **carte des conflits** : `tone` absent plutôt que 0.

### Tests

`Flask/modules/economic/tests/test_gdelt_risk_truth.py` (12) et `Flask/fluxStrategiques/tests/test_gdelt_truth.py` (32), sur
le **relevé réel** (`fixtures/gdelt_risk_2026-10-25.json`, l'alerte 829). Vus en échec sur l'ancien code : le payload exact
du 25/10 publiait « Risque GDELT CRITICAL » ; une requête en 429 donnait `risk_score: 0` ; le classement du Trade-Bot rangeait un
score absent à 0 ; le pont Maslow écrivait un ton macro de 0.0. Un test garde les coefficients (6 articles « US » et 4 « CN » à
−4 → 20 + 12 + 12 = 44). Les doublures (fausse session HTTP, faux Redis) prouvent la logique, **pas les réponses réelles de
GDELT**.

### Ce qui n'est pas vérifié

- **La forme réelle des articles de l'API** : aucun accès réseau depuis le poste de travail. Le champ `sourcecountry` de
  `mode=artlist` est peut-être un nom de pays (« China ») et non un code (« CH »), ce qui expliquerait les 100 % « Unknown ».
  Commande de contrôle sur le serveur :
  `curl -s 'https://api.gdeltproject.org/api/v2/doc/doc?query=lithium%20AND%20(supply%20OR%20mining)&mode=artlist&maxrecords=3&format=json&timespan=7d' | python3 -m json.tool`.
  Le correctif ne dépend pas de la réponse : « Unknown » n'est plus un pays, le ton absent n'est plus un 0.
- **Le ton réel** : tant que `mode=artlist` n'en porte pas, le score est absent partout. Deux sources existent peut-être (à
  décider) : `tonechart` (un appel de plus par matériau, deux fois par jour) ou le ton des fichiers d'événements ouverts déjà
  collectés par le module Relations. Non branchées.
- La pertinence des articles renvoyés par les requêtes (`supply OR mining OR export` ramène de la presse sans rapport) : non
  traitée ; le volume reste une mesure du nombre d'articles, pas du risque.
- Le coefficient « \|ton\| × 3 » compte aussi un ton très positif comme du risque : coefficient de la méthode, non modifié.
- La tâche `update_gdelt_conflicts` et la tâche de pré-chauffage `flux:gdelt:alerts:*` : modifiées mais non exécutées ici.
- Effets sur l'écran Flux et le composite : le signal médias des matériaux redevient celui du RSS seul (« l'un ou l'autre
  seul », comportement prévu) ; les scores composites changent donc pour les matériaux concernés.

### Entrée du Trade-Bot

**Elle change**, pour les deux moteurs (v1 et v2) au même instant, car les lectures sont communes :
`flux_alerts` (les 5 synthèses critiques ne sont plus servies), le compte d'alertes d'OMEGA, `supply_chain_risks.top_risks`, `gdelt_material_risk`, et
`flux:risk:<matériau>:<région>` (signal médias). La date de déploiement est à relever dans
`/var/backups/geopol-deploy/*/meta.json` et à **reporter dans le tableau des dates de bascule** ; la période fantôme se coupe
à cette date.

### À faire sur le serveur au déploiement

1. Déployer. Les anciennes entrées sont ignorées par tous les lecteurs ; la purge ne sert qu'à nettoyer.
2. Purge facultative (Redis puis cache de second niveau) :
   `redis-cli --scan --pattern 'flux:gdelt:*' | xargs -r redis-cli del`,
   puis `sqlite3 instance/redis_tier2.db "DELETE FROM kv WHERE key LIKE 'flux:gdelt:%' OR key IN ('flux:macro:gdelt:risk','gdelt:tone:strategic_access');"`.
3. Relancer le pré-calcul : `celery -A Flask.celery_app call Flask.tasks.scheduled_tasks.precompute_flux_gdelt_signals --queue data`
   (20 matériaux × 20 s, environ 7 minutes).
4. Les 5 alertes `GDELT_SYNTHESIS` (celles dont `metadata` n'a pas de `components`) **ne sont plus servies** : ni par l'écran des
   flux, ni par le Trade-Bot (`flux_alerts`), ni dans les comptes d'OMEGA (`VERIFIABLE_ALERTS_SQL`). Les lignes restent en base
   30 jours puis sont purgées par le nettoyage habituel ; rien n'est supprimé. Pour les voir :
   `SELECT id, material_code, severity, score, created_at FROM flux_strategiques_alerts WHERE source = 'GDELT_SYNTHESIS' AND metadata NOT LIKE '%"components"%';`.

### Constat voisin, traité à part

L'horodatage des alertes (heure locale du serveur publiée « GMT », alerte 838 à 20:28 contre 19:28 Z pour son cycle) fait l'objet de
l'addendum 42 (PR « heure de création en UTC »).

## Addendum du 26/10/2026 (43) — Ton GDELT : lu dans les fichiers ouverts du module Relations

### Décision de l'auteur

Après l'addendum 40 (le ton n'existe pas dans `mode=artlist`, ni le pays), le ton est lu là où le système le collecte déjà : les
fichiers d'événements ouverts de GDELT du module Relations (`relation_daily` : somme des tons et nombre d'événements par jour et par
couple dirigé de pays, 96 fichiers par jour, couverture enregistrée). « On réutilise en priorité ce qui existe déjà. »

### Réalisé

- `relations/tone.py` : `open_files_tone(store)` → ton moyen **pondéré par les événements** et ton **par pays** sur 7 jours, sur les
  seuls jours valides (couverture des fichiers ≥ 90 % et même empreinte de périmètre, règle du détecteur de bascule). Aucun jour
  valide ou aucun événement : ton absent (`None`) et sa raison ; base inaccessible : `success: False`.
- **Pont Maslow** (`compute_gdelt_macro_bridge`) : `flux:macro:gdelt:risk` porte ce ton (`avg_tone`, `by_country`, fenêtre, nombre
  d'événements et de jours, source). Il portait la moyenne des tons « 0.0 par défaut » des articles de matériaux (donc 0.0) et aucun ton
  par pays. Le score de risque moyen n'agrège que les scores mesurés. Sans ton mesuré, rien n'est écrit.
- **Extracteurs Maslow** : chaque pays lit son propre ton (`by_country`). L'extracteur français lisait le ton **global** avant celui de
  la France, avec `or` qui écartait un 0.0 mesuré ; les autres pays retombaient sur le ton global (la valeur d'une autre série). Un
  pays sans ton mesuré est absent.

### Ce que mesure ce ton (et ce qu'il ne mesure pas)

Les événements où le pays est acteur ou cible face à un autre pays-clé (66 pays), un événement comptant une fois par jour (article,
couple, famille de faits). **Pas un ton « intérieur »** (l'agrégation écarte les événements d'un pays avec lui-même) **ni un ton de
conflit** (les quatre classes d'événements sont agrégées ensemble, `tone_sum` n'est pas séparé par classe). Les entrées Maslow
`gdelt_tone_fr`, `_us`, `_jp`, `_de`, `_cn` (niveau « appartenance », poids 0,2 à 0,4) portent donc le ton des relations extérieures du
pays ; leur libellé et leur poids sont ceux de la méthode, que je n'ai pas modifiés.

### Non branché : à trancher par l'auteur

- **Composante `gdelt_tone` du stress composite** : elle lisait le ton des conflits de la carte (`map:conflicts:geojson`), absent
  depuis l'addendum 40. Le ton des fichiers ouverts n'est pas un ton de conflit, et la normalisation de la composante (−5 → 100, +5 → 0)
  a été fixée pour des articles de conflit : si le ton moyen des événements bilatéraux est voisin de −2 (je n'ai pas vu de valeur réelle), la composante vaudrait 70 en permanence. Elle reste
  **absente** (le stress se calcule sur ses autres sources) tant que la normalisation n'est pas jugée. Valeur à regarder sur le serveur :
  `SELECT SUM(tone_sum)/SUM(n_events) FROM relation_daily WHERE day >= CURRENT_DATE - 7;`.
- **Score GDELT des matériaux** : le ton d'un matériau ne se déduit pas des fichiers d'événements (aucun thème de matériau). Une
  définition possible : le ton des pays producteurs pondéré par leur part de production (parts sourcées de `dependency_chains`). C'est
  une nouvelle méthode, pas une lecture ; non réalisée. Le score reste absent.

### Tests

`relations/tests/test_tone.py` (10) et `test_tone_consumers.py` (11, dont 7 en échec sur l'ancien pont et les anciens extracteurs).
Magasin en mémoire et faux Redis : la logique, **pas les agrégats de la base du serveur**.

### Ce qui n'est pas vérifié

- Les agrégats réels : commande de contrôle, la valeur et la couverture sur 7 jours :
  `SELECT d.day, c.slots_ok, c.slots_expected, SUM(d.n_events), SUM(d.tone_sum)/NULLIF(SUM(d.n_events),0) FROM relation_daily d JOIN relation_daily_coverage c USING (day) WHERE d.day >= CURRENT_DATE - 7 GROUP BY d.day, c.slots_ok, c.slots_expected ORDER BY d.day;`
- La normalisation de Maslow pour des tons de cette échelle, et les valeurs réelles du ton (aucune lue) : non relues.
- La tâche du pont n'a pas été exécutée.

### Entrée du Trade-Bot

Maslow alimente la couche structurelle d'OMEGA et la lecture longue du Trade-Bot (deux moteurs, même lecture) : ses cinq entrées de ton
passent de « ton global 0.0 pour tous » à « ton de chaque pays » (ou absent). À reporter, avec la date de déploiement, dans le tableau des
dates de bascule.

## Addendum du 26/10/2026 (41) — Oracle : la couche d'événements lit ses données telles qu'elles sont

### Constat (relevé du 26/10/2026, `/oracle/events`, et lecture de `oracle_db.py`)

Quatre défauts, tous sur des **données récupérées** ; la méthode n'est pas en cause :

1. **Fenêtre de 24 h du résumé** : `get_events_summary` comparait `created_at` (heure locale du serveur, forme
   `2026-10-26T01:00:00`) à `datetime('now', '-24 hours')` (UTC, forme `2026-10-26 01:00:00`). En comparaison de texte, `T` est
   plus grand que l'espace : tout événement du jour de la borne est « dans les 24 h » ; et l'écart UTC/local décale encore la
   fenêtre (2 h en été, 1 h en hiver). Le résumé nourrit le boost politique (`n × confiance moyenne × 0,08`) et `top_events`.
2. **Classement** : `get_strategic_events` ne gardait que les `3 × limit` premiers par confiance **brute** avant de calculer la
   persistance, alors que le classement final se fait par persistance (confiance × 2^(−âge/demi-vie)). Une anomalie radio ancienne
   à 0,88 écartait un événement frais à 0,3 : 19 événements radio sur 20 dans la liste du 26/10.
3. **Libellé figé** : `upsert_event` mettait à jour la confiance et les signaux, pas le libellé : « Alerte SEP : 10 % (J+1) »
   restait celui de la création alors que la lecture suivante donnait 40 %.
4. **`confidence or 0.5`** (calcul de la persistance) : une confiance de 0.0 devenait 0.5.

### Ce qui n'est pas modifié (décision de l'auteur)

Les confiances heuristiques des événements de capteurs (0,80 / 0,65 / 0,50 par niveau, × 1,1 si confirmée, filtre spatial),
la règle du maximum à la mise à jour, la persistance, la formule du boost politique (`clamp(n × confiance moyenne × 0,08, 0, 0,20)`)
et le plafond de 0,20 : ce sont des coefficients de méthode, pas des données récupérées. Le tableau de bord n'affiche pas ces
confiances en pourcentage (aucune probabilité n'est annoncée).

### Correctif

- `get_events_summary` : `julianday(created_at) >= julianday('now', 'localtime', '-24 hours')`, comme le reste du module.
- `get_strategic_events` : plus de pré-limite sur la confiance brute (la fenêtre d'âge borne les lignes ; plafond de protection de
  5 000) ; le classement se fait sur la persistance de tous les événements de la fenêtre.
- `upsert_event(..., refresh_label=True)` pour les quatre appelants de capteurs (anomalies radio, alerte SEP, état ionosphérique,
  rayonnement) ; les histoires issues d'articles gardent leur libellé.
- Une confiance de 0.0 donne une persistance de 0.0.

### Tests

`Flask/modules/core/tests/test_oracle_events_truth.py` (6 tests, base SQLite temporaire). Quatre échouent sur l'ancien code : un
événement vieux de 25 h 30 était compté dans les 24 h ; le libellé restait celui de la création ; un événement frais à 0,3 était
écarté par 30 anciens à 0,9 ; une confiance de 0.0 valait 0.5. Deux gardent le comportement conservé (libellé des histoires,
règle du maximum). Les doublures prouvent la logique, **pas le contenu de la base du serveur**.

### Ce qui n'est pas vérifié

- La base réelle. Contrôle sur le serveur, à comparer à `summary.total_active` de `/oracle/events` (144 au relevé du 26/10) :
  `sqlite3 instance/oracle_signals.db "SELECT COUNT(*) FROM events WHERE status='active' AND julianday(created_at) >= julianday('now','localtime','-24 hours');"`.
- **Observation, non corrigée** : avec 144 événements actifs et une confiance moyenne de 0,75, le boost vaut `144 × 0,75 × 0,08 ≈ 8,6`,
  donc il est **toujours au plafond de 0,20** (il l'atteint dès 3 événements à 0,8). Il ne varie donc plus avec la situation :
  c'est une propriété de la méthode, à juger par l'auteur ; je n'y touche pas.
- Les quatre appelants de capteurs n'ont pas été exécutés (le code appelant est une ligne de plus par appel).

### Entrée du Trade-Bot

Le résumé alimente le boost politique d'Oracle (`oracle:latest`, `oracle:adjusted`) lu par les **deux** moteurs : la fenêtre devient
exacte (la différence ne porte que sur quelques événements de bord) ; tant que le boost reste au plafond, **aucune valeur chiffrée ne
change** (à vérifier au prochain relevé). `top_events` change si les trois premiers de la fenêtre exacte diffèrent. À reporter, avec
la date de déploiement relevée dans `/var/backups/geopol-deploy/*/meta.json`, dans le tableau des dates de bascule.

## Addendum du 26/10/2026 (44) — Score GDELT des matériaux : le ton des pays producteurs

### Décision de l'auteur

« Pour le score GDELT des matériaux, on définit le ton d'un matériau comme le ton des pays producteurs pondéré par leur part de
production : un pays en guerre diminue ses exportations, ou modifie ses flux d'exportations. » (suite des addendums 40 et 43)

### Réalisé

- `fluxStrategiques/producer_tone.py` : `ton(matériau) = Σ part_i × ton_i / Σ part_i`, sur les producteurs dont le ton est mesuré.
  Parts : `materials/dependency_chains.py` (`mining.top_producers`, pourcentages sourcés USGS MCS / AIE / CNRS, producteurs principaux
  seulement). Ton par pays : `relations.tone.open_files_tone` (addendum 43).
- Un producteur sans ton mesuré (hors des 66 pays-clés, ou sans événement face à un autre pays-clé) ne pèse pas : la somme est
  renormalisée, **la couverture est publiée** (part de production couverte / part listée) et les pays manquants sont nommés.
- Sous **50 % de couverture, le ton est absent** (et la raison publiée) : le ton d'un seul petit producteur ne dit rien du matériau.
  **Ce seuil est mon paramètre, pas une donnée : à ajuster par l'auteur** (`producer_tone.MIN_COVERAGE`).
- `get_geopolitical_risk` : la composante « ton » du score (coefficients inchangés : |ton| × 3, plafond 30) prend ce ton. Le ton
  des articles n'entre jamais dans le score. Le résultat publie `tone_source: 'producer_countries'` et `producer_tone` (producteurs,
  parts, tons, couverture). `avg_tone` vaut ce ton (lu par le Trade-Bot, `gdelt_material_risk.details[].tone`).
- Le ton des pays est lu une fois par 10 minutes par processus (1 minute après un échec).

### Ce qui reste absent

La composante « concentration » (part du pays le plus cité parmi les articles à pays résolu) dépend de `sourcecountry`, dont la
forme réelle n'est pas vue (commande de contrôle de l'addendum 40). **Tant qu'elle est absente, le score reste absent** même avec
un ton de producteurs. Les alertes GDELT par article et la synthèse restent conditionnées à un ton d'article : elles ne se
déclenchent pas (le score alimente le signal médias, l'écran des matériaux et le Trade-Bot, pas les alertes).

### Observation, non corrigée

Le volume compte pour 50 points dès 25 articles, et les seuils d'alerte (45 et 65) s'appliquent au score total : un matériau très
cité atteint vite « élevé » ou « critique » sans que son ton ne pèse beaucoup. C'est la méthode ; elle devra être relue quand le
score existera sur des valeurs réelles.

### Tests

`fluxStrategiques/tests/test_producer_tone.py` (10) et `test_gdelt_risk_truth.py` mis à jour (coefficients inchangés : 20 + 12 + 12 = 44 ;
un ton d'article n'entre jamais dans le score). Doublures : la logique, **pas les parts ni les agrégats réels**.

### Ce qui n'est pas vérifié

- Les tons par pays réels, la couverture réelle des producteurs par matériau (la plupart des producteurs de terres rares ou de cobalt
  hors du périmètre de 66 pays réduisent la couverture) : aucune valeur lue. À regarder après déploiement dans `producer_tone`
  du résultat de `/flux-strategiques/api/gdelt/risk/<matériau>`.
- Les parts de `dependency_chains` ne couvrent que les premiers producteurs (82 à 99 % de la production selon le matériau).

### Entrée du Trade-Bot

Si le score existe un jour : `gdelt_material_risk`, `top_risks` et le signal médias de `flux:risk:*` reprennent des valeurs, pour les deux
moteurs. Tant que la composante « concentration » est absente, rien ne change. À reporter avec la date de déploiement.

## Addendum du 26/10/2026 (45) — Stress composite : la composante « ton GDELT » lit les fichiers ouverts

### Décision de l'auteur

« On branche le ton des fichiers ouverts » sur la composante `gdelt_tone` du stress composite (suite de l'addendum 43, qui l'avait laissée
absente pour que l'auteur juge).

### Réalisé

- `StressIndex._get_gdelt_tone_component` lit `flux:macro:gdelt:risk` (publié par le pont Maslow : ton moyen pondéré par les événements des
  7 derniers jours valides, événements entre pays-clés) au lieu du ton des articles de conflit de `map:conflicts:geojson` (absent
  depuis l'addendum 40). **Normalisation et poids inchangés** (−5 → 100, +5 → 0 ; 25 %). Une entrée sans `tone_source` (ancien pont :
  ton 0.0 des articles) est ignorée. La composante publie `n_events`, `days_used`, `window`, `computed_at`, `source: gdelt_open_files`.
- Le pont écrit sa clé pour **14 h** (8 h avant) : il tourne à 8 h 30 et 20 h 30, et le stress lit Redis seul ; avec 8 h la composante
  manquait 4 h sur 12.
- Étiquette du tableau de bord : « Ton GDELT (relations entre pays-clés) » (elle disait « des conflits »).

### Ce que mesure la composante (et sa limite)

Le ton moyen des événements entre pays-clés, **toutes classes d'événements agrégées** : pas un ton de conflit. La normalisation a été fixée
pour des articles de conflit. **Si ce ton moyen est négatif de façon structurelle** (je n'ai lu aucune valeur réelle), la composante
sera élevée en permanence et tirera le score vers le haut de 25 % × (valeur − 50) : à regarder au premier relevé, avec
`SELECT SUM(tone_sum)/SUM(n_events) FROM relation_daily WHERE day >= CURRENT_DATE - 7;` (la valeur du stress est sensible : −2 donne 70,
−1 donne 60, 0 donne 50).

### Tests

5 tests dans `test_stress_index_truth.py` (3 en échec sur l'ancien code : lecture du ton, zéro mesuré, carte des conflits plus lue) ; 1 test
du TTL du pont. Doublures de Redis : la logique, **pas le cache du serveur**.

### Ce qui n'est pas vérifié

La valeur réelle du ton et donc du stress ; l'exécution du pont ; le rendu de l'étiquette dans les cinq langues (ES/RU/ZH de moi).

### Entrée du Trade-Bot

Le Trade-Bot ne lit pas le stress composite. Aucune entrée ne change.


## Addendum du 27/10/2026 (46) — Trade-Bot : ordres décidés marché fermé, exécutés à l'ouverture suivante

### Constat (exports du Trade-Bot du 27/10)

Un ordre décidé marché fermé s'exécutait au dernier cours connu, celui de la clôture précédente :
- **samedi 24/10 à 07 h 31** (heure de Paris), le v2 a ouvert trois ventes à découvert (GOOGL, CRARF, AIQUF) au cours
  de vendredi, cours âgé d'environ 55 minutes selon le cache ;
- **samedi 24/10 à 08 h 37**, le v1 a ouvert une vente d'AI.PA ;
- **vendredi 23/10 à 19 h 13**, après la clôture de Francfort (17 h 30), le v1 a ouvert une vente du DAX.

Un vrai ordre aurait été exécuté à l'ouverture de la séance suivante. L'écart d'ouverture, précisément ce qu'une séance
de stress met à l'épreuve, était effacé des résultats.

### Décision de l'auteur (27/10/2026)

« Exécution à l'ouverture suivante, sinon cela ne serait pas logique dans une logique de fonctionnement réel. »

La règle s'applique aux deux moteurs de la même façon, en pleine période fantôme. Elle est datée ici et archivée à chaque
scan dans `tradebot_v2_observations` (`readings.execution_rule = next_open_v1`) : les mesures peuvent séparer ce qui
précède et ce qui suit la bascule (date du déploiement).

### Règle (`market_hours.py`, `pending_orders.py`)

- **Séance de chaque place** : fuseau, heures et jours de séance. Riyad cote du dimanche au jeudi. Les contrats à terme du
  CME et le change sont presque continus, les cryptos continues.
- **Marché ouvert** : l'heure de la décision tombe dans la séance, **et** le cours lu est celui du jour. Un jour férié
  ou les minutes d'avant la première cotation gardent le cours de la veille : l'ordre attend.
- **Marché fermé** : l'ordre est mis en attente (`tradebot_pending_orders`) et exécuté au **cours d'ouverture de la
  première séance cotée** à partir de la séance cible. Ce cours est lu dans l'archive des cours, sinon dans la barre
  quotidienne yFinance ; sa source est enregistrée.
- **À l'exécution**, taille et contrôles de risque sont refaits sur le carnet tel qu'il est à l'ouverture. Le stop du
  v2 se recalcule sur le prix d'exécution.
- **Pas d'empilement** : un ordre de même sens déjà en attente est gardé ; un ordre de sens opposé le remplace.
- **Échec dit** : sans cours d'ouverture lisible trois jours après la séance cible, l'ordre expire, avec sa raison.
  Jamais de prix inventé.
- **Place inconnue** : l'exécution reste immédiate, et l'ordre le dit (`session_inconnue`).
- **Ce qui ne change pas** : la décision garde son cours de référence (`price_at_recommendation`) et son évaluation ;
  c'est l'exécution qui change, pas la mesure de la décision.

### Tests

`Flask/modules/tradebot/tests/test_next_open_execution.py`, 15 tests.

**Séances** : les cas réels du week-end (New York, hors cote américain, Euronext, Francfort après la clôture, CME,
Riyad), les marchés ouverts, continus et inconnus, le jour sans cours du jour, et la première séance cotée à partir de la
cible.

**Ordres** : un ordre de même sens est gardé, un ordre de sens opposé le remplace.

**Moteur v2** :
- une décision du samedi ne s'exécute pas au cours de vendredi ;
- elle attend jusqu'à l'ouverture, puis s'exécute à 96,0 au lieu de 100,0, stop recalculé ;
- sans cours d'ouverture, l'ordre expire avec sa raison ;
- une décision en séance reste immédiate.

**Moteur v1** : la vente du DAX décidée vendredi après la clôture s'exécute à l'ouverture de lundi.

**Échec sur l'ancien code** : sur la même décision du samedi, il ouvre aussitôt (`opened [('BUY', 100.0)]`).

**Doublures** : une fausse base et des cours d'ouverture donnés dans les tests prouvent la logique, pas les cours
réels. Sur le serveur : `SELECT * FROM tradebot_pending_orders ORDER BY id DESC LIMIT 20`.

Deux tests existants appelaient la décision v2 sans heure : ils reçoivent désormais un mercredi à 15 h UTC, séance du
CME en cours. Sans cela, leur résultat dépendrait du jour où ils tournent.

### Ce qui n'est pas vérifié

- **Jours fériés** : ils ne sont pas tabulés. L'ordre attend la première barre cotée, ce qui suppose que le flux ne
  publie pas de barre un jour férié.
- **Datation des barres** : celles des contrats à terme et du change, qui commencent la veille au soir, sont supposées
  porter la date du lendemain, pour les barres quotidiennes de Yahoo comme pour l'archive.
- **Délai de cotation** : à l'ouverture, une décision peut attendre jusqu'à 30 minutes que le cache affiche un cours du
  jour. Elle s'exécute alors quand même au cours d'ouverture, c'est-à-dire au prix qu'un ordre à l'ouverture aurait
  obtenu.
- **Comportement sur le serveur** : non observé. Les premiers ordres en attente apparaîtront à la première décision de
  pari prise marché fermé.

### Défauts trouvés en chemin (même jour)

- **Codes AKShare des indices chinois.** SHANGHAI (`sh000001`) et CSI300 (`sh000300`) déclarent des codes AKShare et non
  des symboles yFinance. La première version de cette règle les traitait comme des actions américaines (heures de New
  York) : défaut introduit par cette PR, corrigé avant fusion par `market_hours.yf_symbol` (`000001.SS`, `000300.SS`).
- **Archive des cours.** Le même défaut faisait demander chaque nuit `SH000001` et `SH000300` au fournisseur, en échec
  (« possibly delisted »). Le passage du 26/10 à 23 h 50 UTC était marqué `ok: False` à cause de ces deux seules
  erreurs, sur 271 actifs.
- **Séance du lundi 26/10.** Elle manque dans l'archive pour les indices européens et asiatiques, alors que le passage a
  réussi pour 269 actifs ; les indices américains l'ont, marquée provisoire. La cause n'est pas établie : quota
  intact (1 999 jetons), aucun actif sauté. À contrôler après le passage suivant, qui relit les sept derniers jours.

### Entrée du Trade-Bot

Les entrées des moteurs ne changent pas ; leurs décisions non plus. Ce qui change, c'est le prix et l'heure
d'exécution des paris décidés marché fermé, pour les deux moteurs de la même façon.

## Addendum du 28/10/2026 (47) — Événements politiques : crises politiques et élections dans le détecteur et dans OMEGA

### Constat (serveur, 27/10)

Le second tour de la présidentielle brésilienne a eu lieu le 25/10. Lula est élu ; Bolsonaro, soutenu par Trump, dénonce
une fraude ; la Russie et la Chine sont les premières à féliciter le vainqueur. Le lundi 26, Petrobras ouvre à −17 %.

Ce que le système en a vu :
- **presse** : 72 articles le dimanche et 269 le lundi, contre 32 à 39 d'ordinaire ;
- **OMEGA** : aucune mention du Brésil ; PBR sans direction (score 0, aucune explication) ;
- **Oracle** : aucune croyance sur le Brésil ;
- **Relations** : des mesures d'État ordinaires, rien sur l'élection ni sur les prises de position des États ;
- **Trade-Bot** : presse propre de PBR vide pendant quatre jours ; risque géopolitique de PBR en baisse (64,8 → 54,8).

La cause : le détecteur d'événements, qui alimente OMEGA et l'Oracle, ne connaissait que six types (conflit, crise
diplomatique, sanctions, troubles sociaux, choc de marché, crise énergétique). Aucun type politique : 269 articles sur
une élection contestée ne pouvaient produire aucun événement.

### Décision de l'auteur (27/10/2026)

« C'est ainsi aussi que doit se remplir OMEGA… C'est même l'une des règles de base du logiciel pour détecter les
chaînes de causalité en cours, en constitution, et/ou ayant des patterns narratifs ou fonctionnels ressemblant à des
chaînes causales historiques. »

### Correctif

**Deux types nouveaux dans le détecteur** (mots entiers, en français, anglais, portugais, espagnol et allemand) :
- **crise politique** : résultat contesté ou dit truqué, refus de reconnaître sa défaite, coup d'État, putsch, loi
  martiale, destitution, crise constitutionnelle ou politique. « Coup » seul n'y est pas (« coup de pouce »), ni
  l'état d'urgence, que décrètent aussi les catastrophes naturelles ;
- **élection** : élection nationale qui se tient, se prépare ou dont les résultats tombent. « Runoff » seul n'y est
  pas (le ruissellement agricole). Le validateur reçoit la définition de chaque type : il écarte un vote au parlement
  et les élections internes d'entreprise ou de club.

**Leur place dans OMEGA et dans les directions** :
- une **crise politique** est un événement géopolitique, au même titre que les troubles sociaux : sa preuve décroît
  avec une demi-vie de 7 jours, sauf sursaut. Elle pèse sur les marchés de son pays (actions et devise), sans risque
  pour l'offre de ses matières premières ;
- une **élection** est un rendez-vous daté, sans direction (règle C de l'auteur du 25/10/2026). Elle entre dans le
  graphe fusionnée par histoire, avec une variation nulle, et son propre quota (5) : elle reste visible et reliée à
  son pays, sans pousser aucun actif ;
- le moteur d'intelligence (rapports) et la console reçoivent les libellés, avec les liens causaux élection contestée
  → crise politique → troubles sociaux, prises de position des États et prime de risque du pays.

Aucun nouveau chemin n'a été nécessaire vers le Trade-Bot : un événement situé dans un pays atteint déjà les actifs
exposés à ce pays (Brésil → PBR, VALE).

### Tests

`Flask/modules/core/tests/test_political_events.py`, 10 tests. Sur l'ancien code, **6 échouent**, et 4 passent : les
trois gardes contre les faux positifs (ruissellement, « coup de pouce », vote au parlement) et le chemin déjà en place
vers les actifs, qui prouve que le nouveau type l'emprunte.

Les titres d'élection sont les vrais titres de la base du serveur du 27/10. Le titre de contestation est construit
d'après les faits rapportés par l'auteur. Le graphe et les événements sont des doublures.

### Ce qui n'est pas vérifié

- **Rejeu** : le détecteur ne relit pas les articles déjà lus. L'élection brésilienne n'entrera donc pas
  rétroactivement ; ce sont les articles qui arrivent après le déploiement qui produiront les événements.
- **Faux positifs en production** : en France, la « crise politique » revient souvent dans la presse. Elle pèsera
  alors sur les actifs exposés à la France, ce qui est voulu mais reste à observer.
- **Volume** : les élections de mi-mandat américaines (3 novembre) vont produire beaucoup d'articles « election ». Ce
  sont des rendez-vous sans direction, mais ils occuperont le quota de 5.

### Entrée du Trade-Bot

Les entrées des moteurs changent par OMEGA : une crise politique donne désormais une direction aux actifs exposés à son
pays. Cela vaut pour les deux moteurs de la même façon : le v1 lit la direction d'OMEGA dans son dossier, le v2 dans sa
conviction (poids 0,25). La bascule date du déploiement de cette PR ; le graphe archivé avec chaque scan porte les
nouveaux types d'événements.

### Suite du 28/10 : le plafond des candidats

**Constat après déploiement.** Aucun événement politique n'a encore été créé. Le passage de 20 h 30 (heure du serveur)
tournait avant le déploiement, et les deux suivants n'ont trouvé aucun article nouveau. Les articles déjà lus ne sont pas
relus.

Le rejeu de l'appariement, sans le validateur, sur les 2 904 articles des six dernières heures donne 76 candidats
possibles. Les élections sont en tête : Israël (64 articles), Brésil (20), États-Unis (6). Mais le plafond de 10
candidats, pris tous types confondus par nombre d'articles, écartait :
- la crise politique au Brésil (4 articles, rang 21) ;
- les trois crises diplomatiques ;
- six des sept histoires de sanctions.

Dans la base de l'Oracle, la dernière crise énergétique date du 20/10, les dernières crises diplomatiques et chocs de
marché du 23/10.

**Correctif.** Le meilleur candidat de chaque type passe d'abord, puis les autres par nombre d'articles, dans la limite
de 20 candidats (validés par lots de 5).

**Test.** Vingt et une histoires d'élection de trois articles et une crise politique d'un seul article : sur l'ancien
code, la crise politique est écartée ; elle passe désormais.

**Ce qui n'est pas vérifié.** Un lot de validation illisible annule tout le passage (règle du 23/10 : rien n'entre sans
validation). Avec quatre lots au lieu de deux, ce cas devient un peu plus probable ; à suivre dans les journaux
(« Validation illisible ou incomplète »).


## Addendum du 28/10/2026 (48) — Presse des pays d'exposition : une flambée accélère les actifs exposés, sans sens

### Constat (serveur, 27/10)

La presse propre d'un actif ne retient que les articles qui le nomment (mots-clés curés, nom, marque, symbole). Du 24 au
27/10, celle de PBR est restée vide : les articles parlaient de Lula et de Bolsonaro, pas de Petrobras. Le Brésil, lui,
passait de 32 à 39 articles par jour à 72 le dimanche 25 et 269 le lundi 26, jour où Petrobras ouvrait à −17 %. Aucune
couche du Trade-Bot ne traduisait « la presse parle beaucoup d'un pays » en « les actifs exposés à ce pays entrent dans
un moment rapide ».

### Décision de l'auteur (27/10/2026)

Lot 1 accepté, avec une condition : ne jamais rattacher un article à un pays par son média. « On avait évité d'accoler
la presse à des pays, pour éviter des erreurs, de type NY Times, qui a des éditions pour plusieurs pays (reflet des
événements différents suivant les rédactions du même groupe de presse). »

### Correctif

**Comptage** (`Flask/lib/country_press.py`, appelé par le détecteur d'événements) :
- un article est rattaché aux pays que nomme son **titre** (pays, ville, lieu infranational, gentilé, par la table des
  zones d'OMEGA), sinon au lieu de l'action de son **résumé**. Le média n'intervient jamais. Un détroit, une mer ou une
  région ne désignent aucun pays ;
- chaque article est compté **une fois**, dans l'heure et le jour de son entrée dans la base (`created_at`, UTC), avec
  un curseur propre (`press:country:last_article_id`). Le curseur avance avant le comptage : un échec sous-compte,
  jamais deux fois. Le comptage ne dépend pas de la validation par le LLM, qui peut faire relire un lot ;
- une heure ou un jour est « compté » quand au moins un article y a été lu (`_articles`). Un pays absent d'un seau
  compté a reçu zéro article : c'est une vraie mesure. Un seau non compté reste inconnu.

**Lecture** (scan du Trade-Bot, une seule pour les deux moteurs) : pour chaque pays d'exposition, les articles des 24
dernières heures, la médiane quotidienne propre sur les 28 jours précédents (14 jours comptés au moins) et leur
rapport.
- **Flambée** : au moins 20 articles et au moins 3 fois la médiane.
- **Médiane encore inconnue** : la flambée est inconnue (`None`), pas « non ».
- **Aucune heure comptée** : la lecture est absente, avec sa raison.
- **Fenêtre incomplète** : elle sous-compte. Elle peut manquer une flambée, jamais en inventer une, et elle est publiée
  avec son nombre d'heures comptées.

**Effet, le même dans les deux moteurs** : une flambée sur un pays d'exposition accélère la couche de l'actif **d'un
cran**, sans donner de sens.
- **v2** : une cause d'inertie, `presse_pays`, qui suit la mémoire de toutes ses causes (une demi-vie après la fin de
  la flambée).
- **v1** : la couche déclarée passe d'un cran plus rapide pour le scan qui lit la flambée. Ce scan applique les seuils
  de déclenchement de la couche plus rapide, et la décision en prend l'horizon. Le dimensionnement, les stops et
  l'horizon de notation gardent la couche déclarée, comme pour le v2, dont le risque suit l'horizon mesuré.

**Archives** : la lecture de chaque scan, pays par pays, est archivée avec l'observation (`readings.country_press`),
avec les flambées de chaque actif (`assets.<actif>.country_press`). Dans le scan du v1, chaque actif porte
`layer_declared` et `country_press`.

**Rattrapage** : `python -m Flask.lib.country_press --backfill 28` compte les jours passés depuis la table des
articles. Un jour déjà compté n'est jamais réécrit. Un jour sans article reste non compté.

### Tests

`Flask/modules/tradebot/tests/test_country_press.py`, 15 tests.
- **Volumes** : ceux du Brésil relevés le 27/10, soit une médiane de 35 par jour, 269 le lundi (7,7 fois la médiane,
  flambée) et 72 le dimanche (2,1 fois, pas de flambée).
- **Titres d'élection** : ce sont de vrais titres de la base du serveur.
- **Le cas du New York Times** : le même média, un article sur la France et un autre sur le Brésil. Ils sont comptés
  pour la France et pour le Brésil, jamais pour les États-Unis.
- **Échecs sur l'ancien code**, les cinq fichiers modifiés remis dans leur version de `main` et le nouveau module
  gardé pour que les imports passent : **4 échouent**.
  - Le comptage par le détecteur et la cause du v2 n'existent pas.
  - Le scan du v1 garde `medium` au lieu de `fast` (`AssertionError: assert 'medium' == 'fast'`).
  - L'archive ne porte aucune lecture.
- **Les 11 autres** testent le nouveau module lui-même : rattachement, lecture, fenêtre partielle, rattrapage.

Redis, la table des articles et le reste du scan sont des doublures : elles prouvent la logique, **pas les volumes du
serveur**.

### Ce qui n'est pas vérifié

- **Les vrais volumes par pays** sur le serveur, ni la médiane qu'ils donneront. Contrôle : `cd /var/www/geopol &&
  .venv/bin/python3 -m Flask.lib.country_press --show BR FR US DE CN`.
- **Le rattachement par le titre** : une dépêche « Lula wins » sans pays dans le titre va au lieu de son résumé, s'il y
  en a un. Un titre qui ne nomme qu'un dirigeant n'est rattaché à aucun pays si le résumé ne nomme pas de lieu.
- **Le seuil** (3 fois la médiane, 20 articles) est fixé sur un seul cas, le Brésil, sans étude de faux positifs. La
  France, les États-Unis et Israël, très présents dans la presse, sont à surveiller : un 3× y demande des centaines
  d'articles.
- **La première journée** : la fenêtre de 24 h se remplit au fil des heures après le déploiement. Sans le rattrapage,
  la médiane demande 14 jours.
- **Le sous-comptage** : un article entré plus de deux heures avant un passage du détecteur (arrêt, arriéré de plus de
  2 000 articles) n'est jamais lu, ni pour les événements ni pour la presse des pays.
- **Le ton** de la presse des pays n'est pas relevé : seul le volume est utilisé, et il ne donne aucun sens.

### Défauts trouvés en chemin

- `signal_aggregator._batch_rss_sentiment` publie `avg_sentiment: 0.0` quand aucun article d'un actif n'a de score de
  sentiment : un zéro fabriqué (règle 1). Le v1 le lit (`_geo_rss_sentiment`) et le v2 l'archive. Non corrigé ici, car
  cela changerait une autre entrée des deux moteurs en période fantôme. Correction à décider à part.
- Dans le v1, le dimensionnement et les stops lisent la couche déclarée (`tradebot_tasks`), pas la couche du scan.
  L'accélération du v1 n'atteint donc que le déclenchement et la décision, ce qui est écrit dans la méthodologie.

### Entrée du Trade-Bot

**Elle change, pour les deux moteurs de la même façon et au même instant** : la lecture est faite une fois par scan, et
les deux moteurs lisent la même. Date de bascule : le premier scan après le déploiement de cette PR. La première
flambée possible demande une médiane propre : 14 jours comptés, ou le rattrapage. Le jour de la bascule se lit dans
l'archive : c'est le premier scan dont `readings.country_press.status` vaut `measured`.

### Suite du 28/10 : la part du pays, pas son nombre d'articles

**Défaut de ma conception, vu sur le rattrapage du serveur** (28/10, 20 h 56 UTC). Les 28 jours comptés vont de 3 266
articles lus (19/10) à 19 002 (22/10) : le volume total varie de 1 à 6. Une flambée mesurée sur le **nombre**
d'articles d'un pays fait donc flamber tous les pays à la fois lors d'un afflux général (rattrapage des flux,
journée chargée), et elle aurait accéléré la moitié des actifs sans raison géopolitique.

**Correctif.** La flambée se mesure sur la **part** du pays dans les articles lus : au moins 3 fois sa part médiane
propre sur 28 jours, et toujours au moins 20 articles. Une part n'est plus biaisée par une fenêtre incomplète, qui ne
pouvait jusqu'ici que sous-compter. Une fenêtre de moins de 12 heures comptées ne décide donc plus rien : la flambée y
est inconnue. La lecture publie aussi `read_24h`, `share` et `baseline_share`.

**Tests.** Ils utilisent les 28 totaux quotidiens du rattrapage. Le lundi brésilien est une flambée (6,4 fois sa part
ordinaire). Le dimanche du second tour en devient une aussi : 72 articles sur 4 692 lus, 3,7 fois sa part. C'était
« non » avec le compte. Un afflux qui triple tout n'est pas une flambée : avec le compte, le rapport valait 3,0, une
flambée à tort. Sur la version fusionnée, 4 des tests échouent.

**Entrée du Trade-Bot.** Aucune n'a changé avec la première version : au moment de la correction, aucune heure
n'était encore comptée, la lecture était absente et aucun actif n'était accéléré. La bascule reste le premier scan
dont `readings.country_press.status` vaut `measured`, après le déploiement de cette correction.

**Non vérifié.**
- La part brésilienne réelle, calculée par le nouveau rattachement. Les 32 à 39 articles par jour venaient d'un autre
  comptage.
- Les ambiguïtés de noms. Au rejeu du 28/10, une « election » à « Georgia » visait l'État américain et non la
  Géorgie : un tel article compte pour la Géorgie (GE).

## Addendum du 28/10/2026 (50) — OMEGA : Israël, le Liban et la Syrie atteignent leurs actifs

### Constat

`omega_zones.countries_named` lisait d'abord la table des lieux de théâtre. Or « Israël », « Israel », « Liban »,
« Lebanon », « Syrie » et « Syria » y figurent comme lieux des théâtres Israël-Palestine et Levant : la fonction les
traitait comme des régions et ne rendait **aucun pays**. Depuis le correctif O2 du 22/10, les directions d'OMEGA
(`events_by_country`) ne rattachaient donc à aucun pays un événement situé « Israël ». La règle d'offre
(`carries_supply_risk`, pays en guerre mesurée) ne le reconnaissait pas non plus. Un événement situé « Gaza », lui,
atteignait Israël et la Palestine. Ce défaut a été trouvé en vérifiant les homonymes (addendum 49).

### Décision de l'auteur (28/10/2026)

« Oui : il s'agit d'un problème critique pour l'évaluation du moteur, et pour la justesse de ses résultats. »

### Correctif

Un nom de pays rend son pays, même s'il est aussi un lieu de théâtre. Le contrôle des pays passe désormais avant celui
des lieux. Un détroit, une mer ou une région restent sans pays : la péninsule coréenne (« Corée », « Korea ») en compte
deux et n'en désigne aucun. La presse des pays (#163, #165) lit la même fonction, et l'ajout provisoire de #165
(`article_countries`) disparaît.

### Tests

`test_omega_o2_wiring.py::test_a_country_whose_name_is_also_a_theatre_place_is_reached` : des conflits situés
« Israël » et « Liban » orientent à la baisse un indice exposé à Israël et une action exposée au Liban, sans toucher
l'Iran ni l'Arabie. Sur l'ancien code, il échoue (`assert None == 'down'`), comme `countries_named('Israël') == ['IL']`.
Le test de #165 qui figeait l'ancien comportement d'OMEGA (`countries_named('Israël') == []`) est remplacé : la décision
l'a changé. Le graphe et les actifs sont des doublures.

### Ce qui n'est pas vérifié

- **Le nombre d'événements actifs concernés.** Contrôle sur le serveur :
  `sqlite3 instance/oracle_signals.db "SELECT location, type, COUNT(*) FROM events WHERE location IN ('Israël','Israel','Liban','Lebanon','Syrie','Syria') GROUP BY 1,2 ORDER BY 3 DESC;"`.
- **Les actifs du registre dynamique exposés à IL, LB ou SY.** Aucun actif statique ne l'est.
- **La règle d'offre.** Un conflit situé en Israël porte désormais un risque d'offre si Israël est en guerre mesurée
  (points chauds de l'UCDP). L'effet sur les matières que produit Israël n'est pas mesuré.

### Entrée du Trade-Bot

`omega:directions` change **pour les deux moteurs de la même façon** au premier calcul qui suit le déploiement : le v1
lit la direction dans son dossier, le v2 dans sa conviction. Effet attendu : les actifs exposés à Israël, au Liban ou à
la Syrie reçoivent les événements situés dans ces pays. Date de bascule : le déploiement de cette PR.

## Addendum du 28/10/2026 (51) — L'émetteur départage un homonyme que l'article laisse ambigu

### Constat et décision de l'auteur (28/10/2026)

Les homonymes (addendum 49) restent sans pays quand l'article ne donne aucun autre lieu : « Georgia » sans Tbilissi ni
Atlanta. L'auteur a fait la remarque suivante : la précision est « souvent précisée dans les articles internationaux,
et “passée” uniquement dans les presses locales ». Il a proposé de combiner l'origine du flux, la langue et le contenu,
comme le fait le module social. Ses règles :
- d'abord ce qui existe déjà dans le système, après vérification de ses capacités ;
- deux indices concordants ;
- « il est préférable de renvoyer un lieu absent que de renvoyer une fausse indication ».

Ces règles sont ajoutées au REGLES_DU_PROJET.md : vérité des données 8 et 9, outils et code existants.

### Ce que le système avait (relevé du serveur, 28/10)

- **`rss_sources.country`** : vide pour les 171 sources ; `rss_feeds` n'a pas de colonne pays.
- **`rss_feeds.language`** : `fr` pour 809 des 829 flux actifs, soit la valeur par défaut de la colonne. Ce n'est pas
  une mesure : elle n'est pas lue (REGLES_DU_PROJET.md, règle 9).
- **Articles de la semaine** : les 68 636 sont tous reliés à leur flux (`feed_url`).
- **`langdetect`**, déjà utilisé par l'analyse de sentiment, le module social et le Politico-Meter.
- **spaCy** (`fr_core_news_lg`), utilisé par les extracteurs d'entités.

### Essais (28/10, mêmes versions que le serveur : spaCy 3.7.2, fr_core_news_lg 3.7.0, langdetect 1.0.9)

- **spaCy** : « Georgia » est classé comme une personne, « Brazil » comme une entité diverse, et « Turkey » n'est pas
  reconnu. Le modèle anglais (`en_core_web_sm`) ne départage pas la Géorgie de l'État américain, et classe « polish »
  comme une nationalité. Il n'apporte rien ici et n'est pas utilisé.
- **`langdetect` sur un titre seul** : « Brazil votes today… » sort en italien (0,86), « Odessa, Texas oil workers
  strike » en afrikaans (0,86).
- **`langdetect` sur le titre et le résumé** : anglais (1,0).
- Coût : 1,7 ms par texte pour `langdetect`, 5,5 ms pour spaCy.

### Correctif

`Flask/lib/emitter.py` :
- **pays du domaine** : l'extension nationale du domaine du flux (.ge, .co.uk, .com.br). Un domaine générique ou une
  extension détournée (.io, .ly…) ne dit rien ;
- **langue mesurée** : sur le titre et le résumé, 40 caractères au moins, retenue à une probabilité de 0,95 au moins.
  En deçà, ou sans `langdetect`, il n'y a pas de langue.

`omega_zones._by_emitter` :
- le contenu de l'article décide d'abord ;
- si l'article laisse un homonyme ambigu, le nom prend le pays de l'émetteur lorsque deux conditions sont remplies :
  ce pays est l'un des pays que le nom peut désigner, et la langue mesurée est l'une des siennes (langues nationales,
  anglais, français ; table `EMITTER_LANGUAGES`) ;
- sinon, le nom reste sans pays (ou garde son sens par défaut : Tripoli, en Libye).

Le détecteur d'événements, la presse des pays et le rattrapage passent l'adresse du flux.

**Le dézoom par blocs**, la règle du module social, ne sert pas à situer un lieu : entre la Géorgie et l'État américain,
désigner un bloc serait faux. Il servira à la **perspective** de l'émetteur (qui parle d'un pays, et comment) dans le
lot 3.

### Tests

`Flask/modules/core/tests/test_emitter_tiebreak.py`, 14 tests :
- un site .ge en anglais situe « Georgia » en Géorgie ;
- un site .com.lb en français situe Tripoli au Liban ;
- un .com, un émetteur qui n'est pas candidat, une langue absente, incertaine ou contradictoire laissent le lieu
  absent ;
- l'article passe toujours avant l'émetteur.

`langdetect` n'est pas dans l'environnement de la CI : la langue y est donnée par une doublure, qui prouve la logique.
Un test lit le vrai détecteur là où il est installé (sur le serveur, et en local pour cette PR) et se saute ailleurs.
Sur l'ancien code (le module `emitter` gardé pour que les imports passent), **3 échouent**.

### Ce qui n'est pas vérifié

- La part des homonymes ambigus que l'émetteur départage réellement. La plupart des grands médias sont en .com : pour
  eux, le lieu reste absent. Le champ « Pays » de la configuration des flux, proposé par l'auteur, est la suite prévue.
- La justesse de `langdetect` sur les langues rares de la base.

### Entrée du Trade-Bot

Par OMEGA et par la presse des pays, pour les deux moteurs de la même façon : quelques homonymes jusque-là sans pays
reçoivent celui de leur émetteur local. Date de bascule : le déploiement de cette PR.

## Addendum du 29/10/2026 (52) — Pays déclaré des flux RSS

### Décision de l'auteur (28-29/10/2026)

L'extension du domaine ne dit rien pour les domaines génériques (.com), qui portent la plupart des grands médias.
L'auteur demande un champ « Pays » dans la configuration des flux, avec ces règles :
- **un code pays**, celui de l'édition. Il n'y a pas de catégorie « international » : « on ne peut certainement pas
  classer en “international” des flux dans un système qui se veut à portée mondiale » ; ce sont les choix de
  configuration qui définissent l'aire d'étude. Précision de l'auteur du 29/10 : la distinction national /
  international existe spécifiquement dans le Politico-Meter et OSoME, pour mesurer l'adhésion aux politiques des
  personnalités inscrites, pays par pays. Elle s'y calcule par rapport au pays de chaque personnalité, à partir du
  pays du flux, que cette PR ne change pas ;
- **une déclaration par flux** : deux éditions d'un même média sont deux flux ;
- **une liste proposée**, que l'auteur valide. Il vérifiera sur les sites les cas douteux (deux éditions du Times, un
  média régional au format international comme Al Jazeera).

### Ce qui existait (et mon erreur du 28/10)

La colonne `rss_feeds.country` **existe déjà** : la migration du Politico-Meter l'ajoute (`ALTER TABLE rss_feeds ADD
COLUMN country`), et son interface de configuration la remplit pays par pays pour séparer la presse nationale de la
presse internationale d'une personnalité.

Le 28/10, j'ai écrit que `rss_feeds` n'avait pas de colonne pays : je n'avais lu que le `CREATE TABLE`, pas les
migrations des modules. La règle 2 des outils existants (REGLES_DU_PROJET.md) le précise désormais. Le relevé du 28/10 ne
portait pas sur cette colonne : le nombre de flux déjà renseignés n'est pas connu.

### Correctif (la même colonne, aucun nouveau champ)

- **Base** : `country VARCHAR(4)` dans le `CREATE TABLE` pour les nouvelles installations, sans valeur par défaut.
  Aucun `ALTER` au démarrage : ces `ALTER` ont été retirés le 25/07, parce qu'ils provoquaient des verrous mortels avec
  les workers RSS. `get_rss_feeds` rend le pays et reste lisible si la colonne manque (pays absent). `add_rss_feed` et
  `update_rss_feed` acceptent `country`.
- **API des flux** (`/api/feeds`) : ajout, modification, ajout en masse et export CSV portent le pays. Seul un code
  ISO à deux lettres est accepté ; une valeur vide efface (non renseigné) ; tout le reste est refusé (400).
- **Formulaire** (Réglages, flux RSS) : un champ « Pays de l'édition (code ISO) » à l'ajout et à la modification, et le
  pays affiché sur chaque flux (« pays ? » s'il manque).
- **Émetteur** (`Flask/lib/emitter.py`) : le pays déclaré du flux passe avant l'extension du domaine. Il est relu dans
  la base toutes les 10 minutes. Base illisible : l'extension seule. Valeur illisible : ignorée.
- **Liste à valider** (`Flask/lib/feed_countries.py`) :
  - `--summary` donne l'état des déclarations ;
  - `--propose` écrit un CSV (points-virgules, UTF-8 avec BOM). Il classe les flux en « conflit », « déclaré »,
    « extension » ou « à vérifier » et, dans chaque classe, met d'abord ceux qui apportent le plus d'articles sur
    7 jours. Il ne déclare rien. « Conflit » signale un pays déclaré qui contredit l'extension du domaine. Il passe en
    tête, parce que l'émetteur fait confiance au pays déclaré et que le tri initial du Politico-Meter a été mal fait
    (signalé par l'auteur le 29/10 : il pouvait biaiser ses résultats nationaux et internationaux) ;
  - `--apply` n'applique que la colonne `pays_valide` remplie par l'auteur. C'est une simulation sans `--commit` ; une
    seule cellule illisible bloque tout.

**Le Politico-Meter et la configuration des flux écrivent la même colonne**, avec le même sens : le pays de l'édition du
flux. Son enregistrement « national » pour un pays remet à vide le pays des flux décochés pour ce pays. Après
l'application de la liste validée, le classement national ou international des mentions déjà enregistrées se
recalcule par `POST /politico-meter/api/recalc-scope`, qui relit la même colonne.

### Tests

`Flask/modules/rss/tests/test_feed_country.py`, 15 tests :
- code ISO accepté, autres valeurs refusées ;
- l'API enregistre, efface et exporte le pays ;
- un pays déclaré départage ce qu'un .com ne peut pas trancher, et il passe avant l'extension ;
- base illisible : l'extension seule ;
- la liste ne déclare rien et met d'abord les flux douteux les plus lourds ;
- seule la colonne validée est appliquée, en simulation sauf `--commit`.

**Sur l'ancien code, 12 échouent** (10 échecs et 2 erreurs). Le cas central : l'API rendait 201 mais n'enregistrait pas
le pays (`assert None == 'GE'`). La base et la langue sont des doublures : elles prouvent la logique, pas les pays
réellement déclarés.

### Ce qui n'est pas vérifié

- **Les pays déjà déclarés sur le serveur**, par le Politico-Meter. Commande :
  `cd /var/www/geopol && .venv/bin/python3 -m Flask.lib.feed_countries --summary`.
- **La lecture de repli de `get_rss_feeds`** quand la colonne manque : elle n'a pas été exercée sur PostgreSQL.
- **Le gestionnaire SQLite** (repli de développement) n'enregistre pas le pays : il reste absent.

### Entrée du Trade-Bot

Par OMEGA et par la presse des pays, pour les deux moteurs de la même façon. Effet à mesure que les pays des flux sont
déclarés : des homonymes jusque-là sans pays reçoivent celui de leur émetteur, quand la langue mesurée concorde.
Date de bascule : le déploiement de cette PR, puis chaque application de la liste validée. L'application se lit dans
`rss_feeds.updated_at`.

## Addendum du 29/10/2026 (53) — Blocs transnationaux datés ; la presse nationale d'un bloc dans le Politico-Meter

### Constat (liste des conflits du serveur, 29/10)

96 conflits entre le pays déclaré d'un flux et l'extension de son domaine. Il y en a de trois sortes :
- **72 flux déclarés EU** (ksta.de, The Independent, le Corriere, la BBC, la Zeit...). Le Politico-Meter a un « pays »
  EU, qui regroupe ses personnalités européennes, et il écrit leur presse « nationale » dans la même colonne que le pays
  du flux. Remplacer EU par DE, IT ou GB aurait retiré toute presse nationale à ces personnalités. Son onglet Europe
  aurait en outre réécrit EU au prochain enregistrement ;
- **21 flux déclarés US qui ne le sont pas** (The Independent, Daily Maverick, Japan Times, ThePrint, ABC et SBS
  australiens, Global News, The Sun...). La presse anglophone avait été rangée « US », et les personnalités américaines
  recevaient comme nationale la presse britannique, sud-africaine ou indienne. C'est le tri fautif que l'auteur avait
  signalé ;
- **3 flux déclarés FR** : l'édition française de Yonhap (KR), le 20 Minutes suisse (CH), et conseil-etat.fr lu par
  le relais morss.it (FR, l'extension désignait le relais italien).

Le domaine trompe aussi pour un pont rss-bridge, un hébergeur de podcasts (audiomeans.fr) et un profil Mastodon
(mamot.fr). L'auteur a vérifié et confirmé : Guadeloupe → FR (département), fine-news.ru → RU, capitalistexploits.at →
AT.

### Décision de l'auteur (29/10/2026)

L'auteur a proposé deux colonnes, un pays et un bloc. Je les ai critiquées :
- l'appartenance à un bloc est un fait du pays, pas du flux ;
- une colonne ne contient qu'un bloc, alors qu'un pays en a plusieurs ;
- les appartenances changent et ont une date (Royaume-Uni, élargissements des BRICS).

L'auteur a retenu ma contre-proposition : le pays sur le flux, les blocs dans une table d'appartenances datées. Pour le
Politico-Meter, le bloc européen est l'UE à 27, « union politique supranationale ».

### Correctif

- **`Flask/lib/blocs.py`** : les tables `blocs` (code, libellé, nature, rang, source) et `bloc_members` (bloc, pays,
  entrée, sortie, source), créées par l'initialisation du Politico-Meter, qui fait déjà ses propres `CREATE TABLE IF NOT
  EXISTS` ; aucun `ALTER`. Elles sont configurables par déploiement, et la référence initiale ne réécrit jamais une ligne
  existante. **Référence initiale : l'Union européenne seule** :
  - fondateurs (1958), 1973, 1981, 1986, 1995, 2004, 2007, 2013 ;
  - le Royaume-Uni membre du 01/01/1973 au 31/01/2020 ;
  - année d'adhésion relue le 29/10 sur european-union.europa.eu pour les 27 membres. La page de la liste n'en
    affiche que 20 (le reste se charge par une pagination en JavaScript) : les 7 autres ont été lus sur la page de
    chaque pays. Le site a d'abord limité les requêtes (erreur 429) avant la Slovaquie, la Slovénie, la Suède et la
    Tchéquie ; une seconde lecture, à l'invitation de l'auteur, a confirmé 2004, 2004, 1995 et 2004 ;
  - jour d'adhésion : celui des traités d'adhésion, non relus.

  Les autres blocs (BRICS, OTAN…) entreront avec leurs sources quand un module en aura besoin.
- **Politico-Meter** :
  - un flux est national si son pays est celui de la personnalité, ou un pays membre du bloc de la personnalité,
    aujourd'hui ;
  - un flux encore étiqueté EU reste national pour le bloc pendant la transition ;
  - l'onglet Europe déduit ses flux nationaux et ne les laisse plus cocher ; l'enregistrer pour un bloc est refusé
    (400) ; un pays s'enregistre comme avant.
- **Un bloc n'est pas un pays** : l'API des flux, la liste à valider et l'émetteur refusent ou ignorent EU comme pays
  d'un flux. La liste montre EU tel quel, en conflit, avec le pays du domaine proposé.
- **Relais et hébergeurs** : une adresse dans le chemin (morss.it/https://…) désigne la source relayée. Un pont
  rss-bridge, un hébergeur connu ou un profil d'instance (/@…) ne désignent aucun pays. Une adresse dans une requête de
  recherche n'est pas un relais.

### Tests

`Flask/modules/core/tests/test_blocs_politico.py` (9 tests) et 6 tests de plus dans
`Flask/modules/rss/tests/test_feed_country.py`. **Sur l'ancien code, 12 échouent.**
- Les cas paramétrés de la décision nationale échouent par la nouvelle signature (le bloc est un argument nouveau).
- Le test de l'onglet Europe montre l'échec réel : aucun flux national déduit, et EU écrit dans les flux.
- Relais : morss.it donnait IT, le pont, l'hébergeur et l'instance donnaient FR.

La base et le service sont des doublures : elles prouvent la logique, pas les flux réels.

### Ce qui n'est pas vérifié

- **Les jours d'adhésion** (1er janvier, 1er mai, 1er juillet), pris dans les traités d'adhésion, non relus.
- **La date de l'article** : le Politico-Meter juge l'appartenance au bloc à la date du jour, pas à celle de
  l'article. Pour ses données récentes, l'écart ne joue que pour un article britannique antérieur au 01/02/2020.
- **Défaut trouvé en chemin, non corrigé** : `recalc_scope` attribue le pays FR à une mention dont la personnalité est
  introuvable (`pers_map.get(pid, 'FR')`), un repli chiffré au sens de la règle 3. À décider à part.
- **Le social** (`_determine_scope_social`) n'est pas touché : des sources sociales déclarent EU comme pays (r/europe,
  ECFR), à juste titre pour une communauté européenne.

### Entrée du Trade-Bot

Aucune directe : le Politico-Meter ne nourrit pas les moteurs. L'émetteur ignore désormais EU comme pays, et les relais
ne désignent plus de pays, ce qui change à la marge le départage des homonymes (OMEGA, presse des pays, deux moteurs).
Date de bascule : le déploiement de cette PR.

### Ordre d'application sur le serveur

1. Déployer cette PR (les tables des blocs se créent au démarrage du Politico-Meter).
2. Remplir `pays_valide` pour les conflits (EU, US, FR) et appliquer la liste.
3. Lancer `POST /politico-meter/api/recalc-scope`.

### Suite du 29/10 : un pays est un code de la norme ISO 3166-1

**Défaut de ma conception (#168, #169)**. Les validateurs du pays d'un flux (API des flux, liste à valider, émetteur)
acceptaient deux lettres quelconques, sauf un code de bloc. La liste validée par l'auteur le 29/10 en contenait neuf
hors norme, qui seraient entrés sans erreur :
- **BU** : burkina24 (BF), Bulgarian Military (BG), Bursa Dummy ;
- **KA** : ASWAQ, Aswat 24 ;
- **TU** : Bosphorus Naval News (TR) ;
- **KO** : Friends of Korea ;
- **UC** : ARCSI (un profil sur infosec.exchange) ;
- **RC** : How We Made It in Africa.

La même liste gardait EU pour 106 flux, dont 87 actifs (5 877 articles en 7 jours) : l'application les aurait refusés,
et rien n'aurait été écrit.

**Correctif** : une seule fonction, `feed_countries.country_error`, utilisée par les trois validateurs. Un pays est un
code de la liste ISO déjà tenue par les avis aux voyageurs (`game_theory/advisory_common.VALID_ISO2`, 250 codes,
Kosovo compris). Un bloc et un code hors norme sont refusés avec leur raison. Un pays déclaré hors norme est ignoré par
l'émetteur. Les erreurs de `--apply` nomment désormais l'identifiant et le nom du flux.

**Tests** : 7 tests ajoutés à `test_feed_country.py`. Les 6 codes hors norme sont refusés par l'API, la liste et
l'émetteur ; ces 6 tests échouent sur l'ancien code (l'API répondait 200). Le Kosovo et le Saint-Siège restent
acceptés.

## Addendum du 29/10/2026 (54) — Flux institutionnels : le bloc de l'institution, pas de pays

### Constat

La liste validée par l'auteur (deuxième envoi du 29/10) laisse sans pays les flux des institutions transnationales et
supranationales : ONU Info (une vingtaine de rubriques), OCHA, CERT-EU, Agence européenne pour l'environnement, ACLED.
Une institution n'a pas de pays d'édition. Lui en donner un fabriquerait une indication fausse (règle 8), et la liste
le montre : des rubriques de l'ONU ont reçu le pays de la région qu'elles couvrent, pas celui d'une édition (ONU Europe
FR, ONU Amériques US, À l'ONU FR, CERT-EU Threat Intel FR, climate-adapt.eea GB).

Décision de l'auteur du 29/10/2026 : un bloc propre aux flux institutionnels, « source politique et décisionnelle
capitale, dans leur cadre trans/supranational (décisions, actes, actions) ».

### Correctif

- **Table `feed_blocs`** (adresse du flux, bloc), créée avec les autres tables des blocs (`CREATE TABLE IF NOT EXISTS`,
  au démarrage du Politico-Meter). Un flux porte soit un pays, soit le bloc de son institution, jamais les deux : un
  bloc écrit vide le pays, un pays écrit retire le bloc (API des flux et liste à valider).
- **Bloc UN** ajouté à la référence, de nature « institution ». Ses 193 États membres ne sont pas versés. La liste est
  absente, pas vide : `members_known('UN')` le dit, et aucune presse nationale ne s'en déduit.
- **Politico-Meter** : un flux institutionnel est national pour les personnalités de son bloc (CERT-EU pour une
  personnalité EU), international pour toutes les autres.
- **Configuration des flux** : choix du bloc dans les formulaires d'ajout et de modification, et la route
  `GET /api/feeds/blocs`. Le badge de la liste affiche « bloc EU » à la place du pays.
- **Liste à valider** : colonne facultative `bloc_valide`. Un bloc inconnu, ou un bloc et un pays sur la même ligne,
  sont des erreurs qui bloquent l'application.
- L'émetteur n'est pas touché : un flux institutionnel n'a pas de pays déclaré, et son domaine (.org, .eu) n'en dit
  pas. Il ne départage aucun homonyme, ce qui est juste.

**Défaut de datation corrigé** : la suite de l'addendum 53 et deux commentaires du code dataient du 30/10 un relevé et
une décision du 29/10.

### Tests

10 tests ajoutés (`test_feed_country.py`, `test_blocs_politico.py`), tous en échec sur l'ancien code. Deux des cas
« international » du Politico-Meter échouent seulement par la signature (argument inconnu), pas par le comportement.
La doublure de base des flux reçoit `get_connection` et des tables de blocs en mémoire, comme la vraie base. Les
doublures prouvent la logique, pas les associations réelles. Contrôle sur le serveur :
`psql "$DATABASE_URL" -c "SELECT bloc, COUNT(*) FROM feed_blocs GROUP BY bloc"`.

### Ce qui n'est pas vérifié

- **ACLED** est une organisation non gouvernementale, pas une institution d'un bloc : laissée sans pays ni bloc, à
  décider par l'auteur.
- **La commande `--apply`** valide les blocs contre la référence du code (EU, UN), pas contre la table : un
  bloc ajouté seulement en base y serait refusé.
- **Le formulaire** n'a pas été essayé dans un navigateur ; seule la syntaxe du script est contrôlée.

### Entrée du Trade-Bot

Aucune : un flux institutionnel n'avait déjà aucun pays pour l'émetteur, et le Politico-Meter ne nourrit pas les
moteurs.

### Ordre d'application sur le serveur

1. Déployer, puis relancer le Politico-Meter (création de `feed_blocs` et du bloc UN).
2. Remplir `bloc_valide` (EU, UN) des flux institutionnels, vider leur `pays_valide`, appliquer la liste en simulation
   puis avec `--commit`.
3. Lancer `POST /politico-meter/api/recalc-scope`.

### Suite du 31/10 : application de la liste

**Écriture** le 31/10/2026 à 00:03:47 heure de Paris (30/10, 23:03:47 UTC ; `rss_feeds.updated_at`). La simulation qui
précède listait 420 pays et 26 blocs, sans identifiant inconnu. La liste avait été relue trois fois avant. La relecture
avait porté sur 74 valeurs fausses, sur environ 6 200 articles en 7 jours : codes d'un autre pays (SA, l'Arabie
saoudite, pour l'Afrique du Sud ZA et pour l'Asahi japonais ; MA, le Maroc, pour la Malaisie MY ; CA, NI et BO), pays du
sujet à la place de celui de l'édition (rubriques Iran de médias américains ou norvégiens), et agrégateurs ou hébergeurs
sans éditeur (Google News, audioboom, captivate, un mot-clé Mastodon).

**État relevé après l'écriture** : 7 flux portent encore EU ou INT (182, 261, 655, 875, 900, 913, 946). La liste ne
pouvait pas les vider : une cellule vide ne change rien. Ils sont à vider dans la configuration des flux. L'émetteur
ignore déjà ces deux codes, mais le Politico-Meter compte encore un flux étiqueté EU comme presse nationale européenne.

**Recalcul du Politico-Meter** (`POST /politico-meter/api/recalc-scope`) : 0 mention changée sur 116 460 (RSS) et
227 528 (social). Contrôle sur les mentions des flux changés : le classement est conforme aux pays écrits. La presse
britannique est internationale pour une personnalité européenne (1 502 mentions) ; la presse italienne, allemande et
française y est nationale ; la presse française est nationale pour une personnalité française (5 479). Au total,
63 824 mentions nationales et 52 636 internationales. L'absence de changement n'est pas expliquée par une mesure :
l'hypothèse est que les mentions avaient été classées quand leurs flux portaient leur pays réel, avant leur
étiquetage EU depuis l'onglet Europe, sans recalcul après cet étiquetage.

**Défauts relevés, non corrigés** :
- la liste à valider ne savait pas effacer un pays : corrigé par la valeur `-` (`pays_valide` ou `bloc_valide`), qui
  efface ; une cellule vide ne change toujours rien. Test (`test_feed_country.py`, le dernier) en
  échec sur l'ancien code (le `-` y était refusé comme code hors ISO) ;
- la route `POST /politico-meter/api/recalc-scope` ne porte pas de décorateur d'authentification dans son fichier,
  et une protection au niveau de l'application n'a pas été vérifiée.

## Addendum du 31/10/2026 (55) — Analyse technique : aucun actif n'en avait ; diagnostic du Trade-Bot

### Constat (fichiers du Trade-Bot et relevés du serveur, 30-31/10/2026)

- **Le moteur v2 ne décide plus.** Depuis son déploiement le 21/10, la v2.3 a enregistré 3 décisions, toutes le 24/10 à
  05:31 UTC. Le 31/10, aucun des 112 actifs n'atteignait le seuil d'action de 0,30 (conviction lissée la plus forte :
  GOOGL −0,27). La période fantôme n'accumule aucune décision à comparer.
- **Les deux moteurs penchent à la vente depuis la mi-octobre** : v1.0 121 BUY contre 12 SELL (20/08 → 01/10) ; v1.3
  6 contre 91 ; v2.2 4 contre 68. Les ventes du v1.3 évaluées : 12 pertes, 7 gains, 22 neutres. Les dix plus fortes
  convictions v2 étaient toutes négatives.
- **Analyse technique : 0 actif sur 107.** La couche tactique des deux moteurs se réduisait au momentum et au sentiment
  de presse. Quatre causes :
  1. le registre cherchait l'analyse sous l'identifiant de l'actif (GOLD, SP500), la tâche la rangeait sous le ticker
     (GC=F, ^GSPC) : seuls SOXX, NVDA, TSM, URA, LIT et REMX tombaient juste ;
  2. la tâche ne calculait que 35 symboles fixes (une convention du développement du noyau, restée en dur) ;
  3. elle tournait de 8 h à 20 h UTC dans une clé de 4 heures : vide la nuit, pendant les séances asiatiques ;
  4. une tendance non mesurée était enregistrée « latérale » et comptée comme une tendance nulle mesurée.
  Le v1 prenait en outre le score global de l'analyse quand l'actif n'avait pas la sienne (la valeur d'une autre série).
- **Sentiment de presse** : moyenne brute des scores des articles qui citent l'actif, ×2 dans la couche tactique. Les
  18 494 articles des 3 derniers jours ont un sentiment moyen de −0,145 (9 054 négatifs, 4 742 positifs) ; les 33
  actifs qui ont une contribution de presse sont en moyenne à −0,125, soit un sentiment de −0,06 environ, moins négatif
  que l'actualité ordinaire. Le moteur lit comme un signal de vente le ton ordinaire de la presse. `avg_sentiment` vaut
  0,0 quand aucun article n'a de score (repli chiffré).
- **OMEGA, appréciation « intelligence »** : 13 actifs ont un sens net, 51 n'ont aucune preuve, 34 des preuves
  contradictoires, 9 des preuves faibles. Le v2 compte l'absence de preuve comme une lecture nulle (25 % de la
  conviction).
- **Oracle** : la requête RSS échoue (`tuple index out of range` : `params=()` avec des motifs `LIKE '%…%'`), la
  composante sanctions vaut 0,0 sans mesure et entre dans le composite politique (0,15) ; la requête économique échoue
  (`column "id" does not exist`) ; ACLED est saturé à 1,0 (`active_conflicts_redis: 100`) ; GDELT vaut 0,5, valeur
  probablement par défaut.

### Correctif (cette PR : l'analyse technique)

- **Table de correspondance** : chaque actif cherche son analyse sous son ticker déclaré (`config.get_ta_summary_symbols`,
  GOLD → GC=F, SHANGHAI → 000001.SS).
- **Source** : l'archive des prix (`series_archive`, `prices:yfinance`), qui suit déjà le registre du Trade-Bot
  (quarantaine et watchlist comprises). Aucun appel au fournisseur. Séances closes seulement, environ six mois.
  Univers : les actifs du registre, puis les 35 symboles historiques comme une base parmi les autres ; un plafond
  (500) borne le nombre de tickers traités à la fois, sans fixer la liste (`Flask/modules/archive/technical.py`).
- **Rythme** : après l'archive de 00:50 UTC, puis toutes les 6 heures (1 h 40, 7 h 40, 13 h 40, 19 h 40 UTC) ; la clé vit
  8 heures. Chaque entrée porte sa dernière séance (`as_of`) ; les deux moteurs écartent une analyse de plus de 5 jours.
- **Tendance** : non mesurable (moins de 15 séances) : absente ; aucune ligne de tendance : silence publié
  (`trend_status: 'silent'`), sans valeur ; lignes valides : mesure. Seule une tendance latérale mesurée compte pour 0.
- **v1** : plus de repli sur le score global ; une analyse périmée n'est pas lue.
- **Rejeu du v2** : l'observation archive le statut de tendance ; une observation antérieure n'en a pas, son
  « latéral » ne compte plus.
- **Autres lecteurs** : le dossier du v1 pour le LLM écarte une analyse périmée et ne remplace plus un volume absent par
  0 ; les rapports disent « silence » ou « non mesurable » au lieu de « Latéral » par défaut.

### Tests

10 tests (`Flask/modules/archive/tests/test_technical_archive.py`). Les 3 tests de comportement des moteurs échouent
sur l'ancien code (correspondance des symboles, tendance latérale non mesurée, repli du v1 sur le score global) ; les
7 autres portent sur le nouveau module. L'archive et le registre sont des doublures : ils prouvent la logique, pas les
analyses réelles. Contrôle après déploiement :
`.venv/bin/python -c "from dotenv import load_dotenv; load_dotenv(); from Flask.utils.redis_cache import redis_get; t = redis_get('ta:summary'); print(t['count'], len(t['missing']), t['capped'])"`

### Ce qui n'est pas vérifié

- L'analyse sur l'archive réelle n'a pas été exécutée ici (aucune base de développement) : le nombre d'actifs analysés et
  les raisons des manques se liront dans `missing` au premier passage.
- Séances closes seulement : un actif de la couche rapide ne voit pas la séance en cours (l'ancienne tâche lisait la
  séance du jour pour ses 35 symboles). Un rafraîchissement intrajournalier, sous le gouverneur de quotas, reste à
  concevoir pour la couche rapide et les positions ouvertes.
- Les autres champs de l'analyseur (score, volume) gardent ses valeurs par défaut quand une détection échoue ; seule la
  tendance est traitée ici.

### Reste à traiter (constat ci-dessus)

Sentiment de presse par écart à la référence ; absence de preuve OMEGA comptée comme inconnue (v2.4, à décider) ; branche
inatteignable de `compute_risk_level` et boost de l'Archiviste insensible au sens ; requêtes et composantes de l'Oracle.

### Entrée du Trade-Bot

Elle change pour les deux moteurs de la même façon : la couche tactique reçoit l'analyse technique de chaque actif
analysable. Date de bascule : le premier passage de la tâche après le déploiement (`ta:summary.computed_at`).

## Addendum du 31/10/2026 (56) — Ton de presse : écart à l'actualité, puis à l'histoire propre de l'actif

### Constat (addendum 55)

Le sentiment de presse d'un actif était la moyenne brute des scores des articles qui le citent sur 3 jours. Le v2 en
prenait le double dans sa couche tactique ; le v1 en tirait un stress de presse à partir de la part brute d'articles
négatifs (`20 + 85 × part`). Or la presse lue est négative par nature : le 31/10, les 18 494 articles des 3 derniers
jours avaient un sentiment moyen de −0,145, et 49 % étaient négatifs. Un actif ordinaire recevait donc environ 62 sur
100 de stress de presse dans le v1, et une contribution vendeuse dans le v2. Les deux moteurs avaient décidé 159 SELL
pour 10 BUY depuis la mi-octobre (v1.3 et v2.2). Un actif sans aucun score recevait un sentiment de 0,0.

Décision de l'auteur (31/10/2026) : A, retirer le ton de l'actualité ordinaire ; puis B, mesurer l'écart à l'histoire
propre de l'actif. « Ce qui est important n'est pas le sens global du narratif, mais sa tendance évolutive, et sa
temporalité » : passer de « mauvais » à « bof » est une information. B évite aussi qu'un actif couvert par nature avec
un vocabulaire négatif (défense, pétrole, extraction minière, nucléaire civil, souvent sous l'angle écologique) soit
jugé contre l'actualité générale.

### Correctif

- **A** (`signal_aggregator._press_baseline`) : sentiment moyen de tous les articles notés de la même fenêtre ;
  `relative_sentiment` = sentiment de l'actif moins cette référence. Sans score : `avg_sentiment` absent (None, plus 0,0).
  Le ton et la référence ne lisent que les articles analysés par `roberta_multilingual` (règle du 9 octobre, déjà
  appliquée aux mesures de médias : un article `deferred` porte un sentiment neutre par défaut, règle 9) ; le volume
  compte tous les articles (`unanalysed` les dénombre). Une référence illisible reste absente.
- **B** (`signal_aggregator._press_tone`) : écart de `relative_sentiment` à sa moyenne exponentielle propre (demi-vie de
  96 scans, soit 48 heures ; plancher d'écart-type 0,03), en écarts-types (`tone_z`). Échauffement de 24 scans (12
  heures) : absent. Moins de 3 articles : ni lu ni appris. Seul le scan périodique apprend (Redis
  `tradebot:press_tone:stats`), les scans d'affichage lisent seulement.
- **Les deux moteurs lisent la même mesure** : v2, contribution `news` = `tone_z / 2,5` bornée (même échelle que les
  autres écarts) ; v1, stress de presse = `50 − 15 × tone_z × volume`, borné à 0-100 (50 = le ton habituel de l'actif).
- L'observation archivée et le rejeu du v2 portent `relative_sentiment` et `tone_z` ; une observation antérieure n'en a
  pas : sa presse ne compte pas, comme en production.

### Tests

4 tests ajoutés (`test_press_tone.py`, `test_engine_v2.py::test_the_raw_tone_of_the_press_is_not_a_signal`), en échec
sur l'ancien code. Deux tests existants décrivaient l'ancienne règle ou en dépendaient : réécrits pour la nouvelle
(`test_news_only_for_equity_like_assets` garde son objet : la presse ne compte que pour les actifs de type action, et
pas sous 3 articles ; `test_the_v2_scan_reads_the_rhythm…` reçoit un ton mesuré dans sa doublure ;
`test_registry_tickers_get_press_through_the_unified_engine` reçoit la requête de référence et la colonne du modèle
d'analyse, son objet, la correspondance des noms du registre, ne change pas). La base d'articles
et Redis sont des doublures. Contrôle sur le serveur :
`.venv/bin/python -c "from dotenv import load_dotenv; load_dotenv(); from Flask.utils.redis_cache import redis_conn; r = redis_conn(); print(r.hlen('tradebot:press_tone:stats'))"`

### Ce qui n'est pas vérifié

- Les tons réels : pendant les 12 premières heures après le déploiement, aucun actif n'a de ton (échauffement) ; la
  couche tactique repose alors sur le momentum et l'analyse technique.
- La référence A est celle de tout le corpus configuré : un corpus dominé par un thème le reflète (c'est le corpus des
  flux, pas la presse mondiale).
- Le score de sentiment des articles lui-même n'est pas audité ici ; `sentiment_score` est celui que l'harmonisation par
  grappes d'articles peut réécrire (les mesures de médias lisent le ton d'origine, `detailed_sentiment`).

### Entrée du Trade-Bot

Elle change pour les deux moteurs de la même façon. Date de bascule : le déploiement de cette PR ; la presse revient
dans les décisions à la fin de l'échauffement, environ 12 heures après.

## Addendum du 01/11/2026 (57) — Niveau OMEGA : le sens des mouvements compte aussi pour les amplificateurs

### Constat (relevé dans le code le 31/10/2026, addendum 55)

La règle O0 (22/10/2026) ne fait fonder le niveau OMEGA que sur les changements qui vont vers le risque. Trois défauts
la contournaient encore dans `Flask/lib/omega_engine.py` :
1. **Signaux d'anticipation** (`compute_risk_level`) : toute métrique au moins « modérée » comptait comme mouvement, une
   baisse comprise, et une corrélation négative annonçait un suiveur comme une positive. Le test « 5 et plus » venait
   après « 3 et plus » : la branche qui ajoute un critique n'était jamais atteinte.
2. **Boost de l'Archiviste** (`validate_with_archiviste`) : tout mouvement critique ou élevé avec un précédent comptait.
   Une chute brutale du VIX trouvant un précédent montait le niveau de risque.
3. **Cache des précédents externes** : `for key, _sev in significant` dépaquetait des triplets en couples ; l'erreur
   était avalée et `external_hits` valait toujours 0.

Le niveau OMEGA est lu par les deux moteurs (tableau des bascules, ligne O0 : score géopolitique, dossier LLM,
modulateur Investo-Meter), par l'Investo-Meter et par le Pattern Engine.

### Correctif

- `toward_risk(c)` : la règle O0 en une fonction (métrique de risque, polarité « risk », en hausse), utilisée par
  `escalation_counts`, les anticipations et le boost.
- Anticipation : seuls les mouvements vers le risque, seules les corrélations positives (ρ > 0,6, décalage > 0), et un
  suiveur qui est une métrique de risque ; « 5 et plus » est testé d'abord.
- Boost : précédents des seuls mouvements vers le risque ; la double confirmation externe compte les mouvements vers le
  risque qui ont des résultats externes.
- Cache externe lu (triplets).

### Tests

4 tests (`Flask/modules/core/tests/test_omega_risk_sign.py`), tous en échec sur l'ancien code (ELEVATED au lieu de HIGH
et de STABLE, boost 1 au lieu de 0, cache jamais lu). Les corrélations, le régime et l'Archiviste sont des doublures.
Contrôle sur le serveur : `omega:risk_level:last`, et le champ `archiviste` de `omega:latest` (`external_hits`).

### Ce qui n'est pas vérifié

- L'effet sur le niveau réel : le niveau publié depuis le 22/10 n'a pas été rejoué avec la règle corrigée.
- Les appréciations directionnelles d'OMEGA (13 actifs orientés le 31/10, tous à la baisse dans l'échantillon relevé)
  relèvent d'un autre calcul (`omega_directions`), non touché ici.

### Entrée du Trade-Bot

Elle change pour les deux moteurs de la même façon, par le niveau OMEGA. Date de bascule : le déploiement de cette PR
(premier balayage OMEGA qui suit).


## Addendum du 01/11/2026 (58) — Oracle : composantes du système sur leur échelle propre, cinq domaines, absence

### Constat (relevé sur le serveur le 31/10/2026, et dans le code)

La sortie de l'extracteur de l'Oracle sur le serveur : domaine politique `{'gdelt': 0.5, 'acled': 1.0, 'sanctions': 0.0,
'composite': 0.65, 'sources': ['redis:sec:widget_data']}` avec `active_conflicts_redis: 100`, la requête RSS en échec
(`tuple index out of range`), la requête économique aussi (`column "id" does not exist`). Dans le code
(`Flask/oracle/signal_extractor.py`) :
1. **Économique** : volatilité, matières premières et ETF stratégiques lisaient `market_indices` et `commodity_cache`,
   que plus rien ne remplit ; chacune valait 0,5 en cas d'échec. Seuls les taux réels (TIPS) étaient lus.
2. **Politique** : GDELT lisait `gdelt_cache` trié par une colonne inexistante (0,5) ; ACLED lisait le nombre de
   conflits actifs (100) sous la forme 0,2 + n/100, saturé à 1,0 ; les comptages RSS (repli d'ACLED, sanctions)
   passaient des motifs `LIKE '%x%'` avec `params=()` : psycopg2 levait `tuple index out of range`, la requête rendait
   une liste vide, et les sanctions valaient 0,0, présenté comme mesuré.
3. **Émotionnel** : sentiment, part négative et propagation valaient 0,5 sans données ; les posts non analysés
   (0,0 / neutre / confiance 0) entraient dans la moyenne comme un sentiment neutre.
4. **Théorie des jeux** (`game_theory_bridge.py`) : un risque manquant valait « moderate » (0,30), un risque inconnu
   0,30, l'absence de tout scénario 0,5 ; le scénario du levier chinois, lu par le Trade-Bot, n'était pas lu.
5. **Fusion** : chaque 0,5 entrait dans Dempster-Shafer comme une preuve « stable », et la base l'enregistrait
   (`signals_history`, colonnes `NOT NULL DEFAULT 0.5`). La validation P4 comparait des composites fabriqués, les poids
   des domaines s'en déduisaient (`or 0.5` pour un domaine sans précision), et la calibration P5 s'entraînait avec
   `or 0.5` sur chaque entrée manquante, puis corrigeait la tension publiée.
6. **Validation** : une validation non concluante (cache trop vieux) recevait une précision de 0,0, comptée dans les
   moyennes publiées (`AVG(precision_score)`).

### Correctif (décisions de l'auteur du 01/11/2026)

- **Composantes** (`Flask/oracle/components.py`) : 22 composantes lisent les sources du système par le catalogue commun
  (mesurée, reportée avec son âge, absente). Échelle propre : écart à l'histoire de la source (moyenne et variance
  exponentielles, demi-vie de 7 jours, soit 84 passages ; pas α_n = max(α, 1/n), moyenne exacte au démarrage), en
  écarts-types ramenés sur 0-1 (0,5 = niveau habituel, ±3 σ = 0 et 1). Échauffement de 24 passages sans valeur, sans
  amorçage. Sources déjà publiées en écarts à leur histoire (fret, intrants agricoles, Facteur Z) lues telles quelles.
  Une valeur reportée est lue mais n'apprend rien. Seul le pipeline apprend (`persist=True`), pas la validation.
- **Poids** (de l'auteur) : économique — régime de marché 0,30, taux réels 0,20, énergie (ESI) 0,20, peur et avidité
  0,15, intrants agricoles 0,15 ; flux et approvisionnement — fret 0,25, LSI 0,20, passages AIS 0,20, ports 0,20, ton
  GDELT de l'accès stratégique 0,15 ; politique — ACLED 0,25 (événements 0,125, victimes 0,125), indice de conflit
  0,20, sanctions 0,15, mesures de l'UE 0,10, relations tendues 0,10, morts sur 7 jours 0,10, événements de l'Oracle
  0,10 ; émotionnel — sentiment social 0,35, Facteur Z 0,35, propagations 0,20, vitesse de propagation 0,10.
- **Cinq domaines** : le GDELT mesure la perturbation des approvisionnements ; il rejoint fret, LSI, passages et ports
  dans un domaine « flux et approvisionnement ». Poids a priori des domaines : 0,21 pour chacun des quatre, 0,16 pour la
  théorie des jeux.
- **Absence** : composite d'un domaine sur ses seules composantes mesurées, couverture publiée ; domaine absent (None)
  = masse entière sur Θ ; fiabilité d'un domaine = poids relatif (plafond 0,80) × couverture ; tension sur les
  domaines mesurés ; aucun domaine mesuré : ni prévision ni publication.
- **Événements de l'Oracle** : nombre d'événements actifs sur 24 h × confiance moyenne, sur son échelle propre (aucun
  événement : 0 mesuré ; base illisible : absent). Le « boost » additif du composite politique disparaît.
- **Sentiment social** : posts analysés des 24 dernières heures (au moins 10), même critère que l'Investo-Meter.
- **Théorie des jeux** : un 0,5 calculé reste une mesure ; un scénario sans résumé, au risque absent ou inconnu, ou sans
  entrée observée (couverture 0) ne compte pas ; aucun scénario : domaine absent. Cinq scénarios lus.
- **Base** : `signals_history` reconstruite à l'initialisation (colonnes acceptant NULL, `sup_composite`, couverture et
  composantes en JSON, colonne `method`). Les lignes antérieures sont copiées telles quelles, mêmes identifiants,
  marquées `legacy` (décision B : l'historique reste tel quel, la bascule est datée).
- **Une méthode à la fois** : une prévision `legacy` arrivée à échéance est validée « non concluante » (précision NULL) ;
  poids, seuil de confiance et calibration ne lisent que les validations de la méthode `composantes` ; un modèle de
  calibration entraîné sous l'ancienne méthode n'est plus appliqué. Validation non concluante : précision NULL au lieu
  de 0,0.
- **OMEGA** (`omega_graph.oracle_reliability_of`) : la valeur d'un nœud « événement de l'Oracle » est sa persistance
  multipliée par la précision moyenne des domaines de l'Oracle ; sans précision publiée, elle valait 0,5. Les
  précisions de l'ancienne méthode ne sont plus publiées dans `oracle:adjusted` : sans ce correctif, ce 0,5 inventé
  les aurait remplacées. Une fiabilité inconnue n'est plus appliquée : la persistance n'est pas pondérée, et
  `reliability_score` vaut None.
- **Catalogue** : `ta:summary` attendu toutes les 7 h (la tâche passe toutes les 6 h ; 1 h faisait reporter une analyse
  fraîche). Sans effet sur les moteurs, qui datent chaque analyse par sa séance (addendum 55).

### Tests

18 tests (`Flask/modules/core/tests/test_oracle_components.py`) et 1 dans `test_technical_archive.py`. Sur l'ancien code
(e70a92e), 16 échouent : 8 sur le comportement (fusion en erreur sur un domaine None, deux tests ; intervalle inchangé
par la couverture ; colonne NOT NULL à l'insertion d'une absence ; poids appris des 0,5 de l'ancienne méthode ;
calibration ancienne appliquée, 0,8 au lieu de 0,5 ; prompt sans domaine « non mesuré » ; fraîcheur de 1 h), 8 parce
que la fonction ou la colonne testée n'existait pas (événements, sentiment social, requête sans paramètre, pont de la
théorie des jeux, poids a priori, colonne `method` de la validation, échantillons de la calibration, fiabilité lue
par OMEGA). Les 3 tests de l'échelle propre portent sur le nouveau module, sans
équivalent ancien. Redis, le catalogue, la base de l'Oracle et PostgreSQL sont des doublures : elles prouvent la
logique, pas les valeurs réelles.

Contrôle sur le serveur, après le déploiement puis après deux jours :
```
.venv/bin/python -c "import sqlite3; c = sqlite3.connect('instance/oracle_signals.db'); \
print(c.execute('SELECT method, COUNT(*) FROM signals_history GROUP BY method').fetchall()); \
print(*c.execute('SELECT timestamp, eco_composite, sup_composite, pol_composite, emo_composite, gt_composite, coverage \
FROM signals_history ORDER BY id DESC LIMIT 3').fetchall(), sep='\n')"
```

### Ce qui n'est pas vérifié

- **Les formes réelles des 18 clés du catalogue** lues par les composantes : les extractions suivent l'inventaire relevé
  sur le serveur le 01/11 (20 sources) et le code des écrivains, mais aucune n'a été rejouée sur une valeur réelle.
  Une forme inattendue donne une composante absente (jamais une valeur fausse) : le contrôle ci-dessus le montrera.
- **La table `social_posts`** de PostgreSQL : la requête suit l'Investo-Meter (même table, même critère), sans essai
  sur le serveur ; un échec est publié comme absence.
- **L'effet sur les croyances publiées** et sur les deux moteurs : pendant l'échauffement, seuls le fret, les intrants
  agricoles, le Facteur Z et la théorie des jeux sont mesurés ; les intervalles seront larges (couverture faible), donc
  Bel(tension) et Bel(stable) faibles.
- **La migration de la base de l'Oracle vers PostgreSQL** : chantier distinct, non commencé.
- La reconstruction de `signals_history` sur la base réelle (taille, verrou pendant la copie) : essayée sur une base de
  test seulement.

### Entrée du Trade-Bot

Elle change pour les deux moteurs de la même façon, par `oracle:adjusted` (`ds_bel_tension`, `ds_bel_stable`) : le v2
en lit la croyance nette, le v1 les intervalles. Date de bascule : le déploiement de cette PR (premier passage du
pipeline de l'Oracle qui suit, à :45 des heures paires) : 01/11/2026 08:09:11 CET, soit 07:09:11 UTC (`197136d`). La période fantôme est prolongée
autant que nécessaire (décision de l'auteur du 01/11/2026).

Une conséquence ne touche que le v1 : son facteur de confiance `oracle_factor` (0,85 à 1,10, `algo_decider.py`) lit
`oracle:domain_precision`, la précision par domaine des validations. Celles de l'ancienne méthode mesuraient des
composites fabriqués ; elles ne sont plus republiées, la clé expire au plus 24 heures après le déploiement, et le
facteur vaut alors 1 (confiance inchangée) jusqu'à cinq validations concluantes par domaine sous la nouvelle méthode,
soit au moins quatre semaines (horizon des prévisions). Le v2 n'a pas d'équivalent. Ce point est soumis à l'auteur :
garder une précision mesurée sur des valeurs fabriquées contredirait les règles de vérité des données.


## Addendum du 01/11/2026 (59) — Oracle : formes des sources relevées sur le serveur après le déploiement de #179

### Constat (extraction lancée sur le serveur par l'auteur, 01/11/2026, après 08:09 CET, sans apprentissage)

Couverture des domaines : économique 0,15, approvisionnement 0,25, politique 0 (tout en échauffement), émotionnel 0,35 ;
théorie des jeux 0,70, aucun scénario écarté. Quatre composantes absentes alors que leur source est mesurée :
1. **Stress énergétique** (`energy:esi:all`) : l'écrivain publie `{ISO2: {score, level, ...}}`
   (`energy_security_index.compute_esi_all`) ; l'extraction lisait `esi_score`, nom repris de la description du
   catalogue, elle-même fausse. Défaut introduit par #179.
2. **Activité portuaire** (`port:occupancy:all`) : l'indice est `activity_index.global_index` ; l'extraction lisait
   `value`, `index` ou `global`. Défaut introduit par #179.
3. **Ton GDELT** : l'écrivain publie `avg_tone: None` quand aucun article stratégique n'a de ton mesuré ; l'absence est
   alors exacte. À confirmer (commande ci-dessous).
4. **Passages AIS** : un passage sans base de 1 à 7 jours n'a pas de delta (`ais_transit.compute_deltas`), et un
   passage sans couverture vaut None ; l'absence peut être exacte. À confirmer.

Deux composantes resteraient en échauffement pour toujours : le régime de marché (écrit à 6, 10, 14, 18 et 22 h) et
peur et avidité (0, 6, 12, 18 h) sont attendus toutes les heures par le catalogue, donc presque toujours « reportés », et
une valeur reportée n'apprend rien. La fraîcheur du catalogue n'a pas été corrigée : le dossier du LLM du v1
(`context_builder`) déclare indisponible un interpréteur périmé, et la changer modifierait une entrée du v1 seul.
Question soumise à l'auteur. Les mesures de l'UE à 0 (`measures` vide) sont une mesure : aucune mesure en vigueur.

### Correctif

- ESI : moyenne des `score` des pays ; activité portuaire : `activity_index.global_index` ; description du catalogue
  de l'ESI corrigée (sans effet sur les lecteurs).
- Composante `cadence_s` : une valeur plus jeune que la cadence d'écriture de sa source apprend même « reportée »
  (régime 9 h, peur et avidité 7 h).

### Tests

2 tests ajoutés (`test_oracle_components.py`), en échec sur le code déployé (`197136d`) : ESI absent (`None == 55.0`),
régime jamais appris (`30 == 31`). Doublures : ils prouvent la logique, pas les valeurs réelles.

### Ce qui n'est pas vérifié

- GDELT et passages AIS : à confirmer sur le serveur par
  `redis-cli GET gdelt:tone:strategic_access` et
  `redis-cli GET lsi:transit:volumes | python3 -c "import json,sys; d=json.load(sys.stdin); print(d.get('deltas'), d.get('gaps'))"`.

### Entrée du Trade-Bot

Elle change pour les deux moteurs de la même façon, par les croyances de l'Oracle (deux composantes de plus, deux qui
sortiront de l'échauffement). Date de bascule : 01/11/2026 08:33:54 CET, soit 07:33:54 UTC (`7676d70`).


## Addendum du 01/11/2026 (60) — Fraîcheur du catalogue et facteur de précision de l'Oracle commun aux deux moteurs

### Décisions de l'auteur (01/11/2026)

1. « Il faut harmoniser les deux moteurs, sinon la comparaison devient caduque. Et si le facteur n'existe pas dans la
   V2, il faut le rajouter. »
2. « Il faut également corriger la fraîcheur du catalogue » : elle doit suivre l'étalement des tâches, organisé pour
   que les calculs soient cohérents en fraîcheur avec les opérations rapides et couvrent tous les marchés dans les
   quotas gratuits des API.

### Constat

- **Facteur de l'Oracle** : le v1 multipliait sa confiance par 0,85 + 0,278 × précision moyenne de trois domaines de
  l'Oracle (`oracle:domain_precision`) ; le v2 n'avait pas de facteur. Ces précisions venaient de validations de
  composites fabriqués (addendum 58).
- **Fraîcheur** : en confrontant chaque clé du catalogue au calendrier Celery de sa tâche, 18 clés étaient attendues
  plus souvent qu'écrites. Exemples : régime de marché, 1 h pour un passage toutes les 4 h (8 h la nuit) ; carry,
  cascade, largeur, refuges, 2 h pour 4 à 8 h ; obligations et divergence actions-obligations, 2 h pour un écart de
  10 h ; peur et avidité, 1 h pour 6 h ; ICR et concentration, 6 h pour 12 h ; ESI, rotation sectorielle, pyramides de
  Maslow, 6 h pour une écriture quotidienne ; taux réels, anticipations d'inflation, bilan de la Fed, courbes à terme
  et Harpex, 24 h pour une écriture quotidienne (sans marge pour la durée de la tâche). Une valeur à jour était
  déclarée « reportée » : le dossier du LLM du v1 (`context_builder`) déclarait l'interpréteur indisponible et comptait
  les clés critiques périmées, et les composantes de l'Oracle n'en apprenaient rien.

### Correctif

- `Flask/modules/tradebot/oracle_precision.py` : le facteur, commun aux deux moteurs. Il ne lit que les précisions de
  la méthode en cours de l'Oracle (`oracle:domain_precision` porte désormais `method`), sur tous ses domaines. Sans
  elles, il est absent : il ne change rien.
- v1 : la confiance est multipliée par ce facteur (bornes inchangées, 0,05-0,99).
- v2 : la conviction lissée est multipliée par ce facteur avant la décision (bornée à ±1), l'état lissé n'est pas
  touché ; le facteur est lu avec les lectures globales (`oracle_precision_factor`), archivé avec l'observation et
  repris par le rejeu. Changement de règle de décision : **moteur v2.4**.
- Catalogue : fraîcheur attendue = plus grand écart entre deux passages de la tâche (nuit comprise) + 1 h, pour les
  18 clés. Le champ `cadence_s` des composantes de l'Oracle (#180) devient inutile et disparaît.

### Tests

- `Flask/modules/tradebot/tests/test_oracle_precision.py` (4 tests) : 3 échouent sur l'ancien code (v1 : 0,66 au lieu
  de 0,6 avec les précisions de l'ancienne méthode ; v2 : ni paramètre ni lecture du facteur) ; le quatrième porte sur
  le nouveau module.
- `Flask/modules/core/tests/test_catalog_freshness.py` (21 cas) : lit le vrai calendrier Celery ; 15 échouent sur
  l'ancien catalogue.
- `test_data_catalog.py` : les valeurs attendues du contrat dérivé du catalogue (régime 1 h, ICR 6 h) suivent les
  nouvelles fraîcheurs (9 h, 13 h) ; la dérivation reste vérifiée.
- `test_engine_v22.py` : la version attendue des trades devient v2.4.
- Redis et le calendrier sont lus tels quels (doublure de Redis seulement) ; la durée réelle des tâches sur le serveur
  n'est pas vérifiée (marge d'1 h).

### Ce qui n'est pas vérifié

- La durée réelle des tâches (marge d'1 h supposée suffisante).
- Les clés écrites hors du calendrier Celery (service de l'Investo-Meter, OSoME, relations) n'ont été confrontées qu'à
  la lecture du code ; aucune n'était en défaut.
- **Passages AIS** : relevé du 01/11 07:33 UTC, les neuf passages sont sans données (`gaps`), donc sans delta : panne
  en amont (`ais:passage_stats`) à diagnostiquer. **Emprises des ports** : l'auteur doute de certaines (à vérifier).

### Entrée du Trade-Bot

- Les deux moteurs : facteur de l'Oracle absent jusqu'à cinq validations concluantes par domaine sous la nouvelle
  méthode (au moins 4 semaines) ; ensuite le même facteur pour les deux.
- v1 seul : le dossier du LLM voit à jour 18 sources qu'il déclarait périmées (décision de l'auteur : la fraîcheur doit
  dire la vérité ; le v2 ne lit pas ce dossier).
- v2.4 : la version change, le compteur de jours de la version en cours repart du premier passage du v2.4.
- Date de bascule : 01/11/2026 08:51:56 CET, soit 07:51:56 UTC (`bd1b633`).


## Addendum du 01/11/2026 (61) — Flux AIS : un seul propriétaire, qui publie lui-même

### Constat (relevés de l'auteur sur le serveur, 01/11/2026 vers 09:05 CET)

- `ais:health` : `degraded`, `connected: false`, 0 message, 0 position, 0 erreur de connexion.
- `ais:passage_stats` (horodaté 08:00:00 UTC) : `connected: False`, 0 navire, `last_seen` vide ; d'où les neuf passages
  « sans couverture » et toutes les variations `None` de `lsi:transit:volumes` (addendum 59).
- Journal du worker : le processus `ForkPoolWorker-2` recevait 3 800 positions entre 08:45 et 08:51 (CET), puis un
  nouveau connecteur démarré à 09:00 en recevait de nouveau.

Cause (`ais_snapshot`, `Flask/tasks/scheduled_tasks.py`) : le verrou `ais:ws_owner` (12 min) désignait le processus
propriétaire du WebSocket, mais n'était renouvelé que si la tâche planifiée (toutes les 10 min) retombait sur ce
processus, une fois sur N. Il expirait ; le processus suivant prenait le verrou, ouvrait une seconde connexion (la clé
gratuite n'en permet qu'une) et publiait l'état de son connecteur à peine démarré. L'ancien connecteur continuait de
recevoir sans plus rien publier. Le code de lecture (`ais_transit`) est juste : il disait vrai sur des données vides.

### Correctif

- `Flask/lib/stream_owner.py` : `claim` (prendre ou renouveler le verrou), `heartbeat` (le propriétaire renouvelle et
  publie toutes les 60 s depuis son propre fil ; verrou perdu : connecteur fermé).
- `ais_snapshot` : verrou de 180 s renouvelé par le fil du propriétaire ; un processus non propriétaire n'ouvre rien et
  ferme le connecteur qu'il aurait encore ; `ais_publish` ne publie que la santé tant que le connecteur n'a reçu aucune
  position (son état vide déclarerait les passages sans couverture ; les données précédentes expirent par leur TTL).

### Tests

5 tests (`Flask/modules/core/tests/test_stream_owner.py`). Sur l'ancienne tâche, 2 échouent : le connecteur d'un
processus non propriétaire restait ouvert (`[] == [1]`), et `ais_publish` n'existait pas ; les 3 tests du verrou portent
sur le nouveau module. Redis et le connecteur sont des doublures : elles prouvent la logique, pas le flux réel.

Contrôle sur le serveur, au moins 15 minutes après le déploiement (l'ancien verrou peut tenir jusqu'à 12 minutes après
le redémarrage) : `redis-cli GET ais:health` (`healthy`, positions > 0), `redis-cli GET ais:ws_owner`, et
`redis-cli GET lsi:transit:volumes` (passages comptés ; variations après 24 h).

### Ce qui n'est pas vérifié

- La configuration du worker de la file `stream` (nombre de processus) : elle n'est pas dans le dépôt ; le correctif ne
  dépend pas d'elle.
- Le comportement d'AISStream quand deux connexions de la même clé coexistaient (refus ou coupure de la première).
- **Foudre (Blitzortung)** : même schéma de verrou, mêmes pertes à prévoir ; elle ne sert qu'à la carte. À corriger avec
  le même module.
- **Emprises des ports** : doute de l'auteur, à vérifier.

### Entrée du Trade-Bot

Elle change pour les deux moteurs de la même façon : les passages AIS reviennent dans le LSI, la tension du fret, les
scénarios de théorie des jeux (Ormuz, mer Rouge) et l'Oracle. Les variations de trafic, qui demandent 6 relevés de
plus de 24 h, reviennent un jour après le rétablissement. Date de bascule : 01/11/2026 09:17:24 CET, soit 08:17:24 UTC
(`edd7b0a`) ; publication effective au premier passage du propriétaire, au plus 12 minutes plus tard (ancien verrou).

Contrôle de l'auteur, 01/11/2026 vers 21:45 CET : `ais:health` « healthy », connecté, 1 657 navires, 230 578 positions,
aucune erreur de connexion ; `ais:ws_owner` = `ais-ws-2708945`. Le flux est rétabli.


## Addendum du 01/11/2026 (62) — Directions OMEGA : fausses indications relevées actif par actif

### Constat (directions publiées le 01/11/2026 à 20:45 UTC, relevées par l'auteur)

51 sources actives ; 34 actions et indices orientés à la baisse, 6 matières premières ou producteurs à la hausse, 64
actifs sans direction. La plupart des baisses reposent sur des chemins que les données n'établissent pas :

- **A. Chaînes rédigées déclenchées par un seul mot.** Le rapprochement texte ↔ nœud atteint son seuil avec un seul
  mot-clé. « Vote de l'ONU sur l'embargo américain contre Cuba » déclenchait « Embargo OPEP suite à la guerre du
  Kippour » (1973), puis le WTI et le cuivre : dix minières à la baisse (−0,52). « Déploiement militaire en Colombie »
  déclenchait « Escalade militaire chinoise autour de Taïwan » : AMAT, AMD, INTC, GFS, ASML à la baisse (−0,51).
- **B. Toute sanction montait l'énergie.** `sanctions_pressure` était relié au WTI, au Brent et au gaz quel que soit le
  pays : « Sanctions américaines contre le Rwanda » → WTI et Brent +0,334.
- **C. Une sanction pesait sur le marché de son lieu**, souvent le pays émetteur : « Sanctions britanniques contre des
  commandants soudanais » → FTSE −0,889.
- **D. Troubles sociaux.** « Manifestations de la génération Z en Allemagne » → −1,62 sur BP, Shell, Equinor, Rio Tinto,
  Glencore, BMW, Siemens, ASML, BioNTech, Linde ; « Social Unrest » en France → CAC 40, TotalEnergies, Engie ;
  manifestations pro-palestiniennes à Londres → FTSE −1,49. Relevé du registre : BP, Shell, Equinor, Rio Tinto,
  Glencore, ASML et Linde y ont l'Allemagne pour seul pays d'exposition (`country_expo: ['DE']`), ce qui est faux ; ni
  la table `GEO_EXPOSURE_ZONES` ni le classifieur actuel ne le produisent (origine à établir : profil yFinance stocké,
  classification ancienne ou saisie).
- **E. Producteurs alternatifs.** Le secteur yFinance « Specialty Chemicals » est classé `rare` : Linde et Air Liquide
  deviennent « producteurs alternatifs » de dysprosium, néodyme, gallium, germanium, lithium, terbium, alors que la
  liste explicite du système (`STRATEGIC_PRODUCERS`) les range dans l'énergie. Plus largement, toute société d'un
  secteur producteur est traitée en producteur de **tous** les matériaux de ce secteur (Alcoa : cuivre, graphite).

Pourquoi presque tout baisse : la voie « pays » ne connaît que des types d'événements d'escalade ; aucune désescalade
n'est mesurée, une action ne peut que baisser par elle. Choix de méthode, qui amplifie A à D.

### Décisions de l'auteur (01/11/2026)

- Accord pour corriger A, B et C.
- D : un événement touche le marché d'origine **et** les expositions secondaires (même logique que les liens de
  dépendance des matériaux stratégiques). Les troubles sociaux ont des effets marginaux s'ils ne durent pas ; durables,
  ils perturbent les flux (grèves, voies de communication).
- E : Air Liquide relève des gaz rares ; il ne produit pas de dysprosium.

### Correctif (A, B, C)

- **A** (`omega_graph.event_can_trigger`) : un événement ne déclenche une chaîne rédigée que si l'événement (lieu, titre)
  et la cause de la chaîne nomment un pays en commun ; une cause sans lieu ne peut pas être déclenchée par un événement.
  Les séries et indices déclenchent comme avant.
- **B** (`omega_graph.sanction_hits_market`) : une sanction n'est reliée à un cours de l'énergie que si elle vise un de
  ses producteurs (zones `WTI`, `BRENT`, `NAT_GAS` du Trade-Bot), le pays visé étant lu par son nom après « contre »,
  « visant », « against », « targeting » (`omega_zones.sanction_targets`) ; jamais par un gentilé ni par l'émetteur.
- **C** (`omega_directions.compute_directions`) : une sanction n'entre plus dans la voie « pays » ; elle n'agit que par
  l'énergie (B).

### Tests

3 tests (`Flask/modules/core/tests/test_omega_false_indications.py`). Sur l'ancien code, le test C échoue sur le
comportement (la sanction britannique pesait sur le FTSE) ; A et B échouent à l'import (fonctions absentes) : leur preuve
de comportement est le relevé ci-dessus. Le graphe est une doublure ; contrôle sur le serveur : la commande des
directions de cet addendum, relancée après le déploiement.

### Ce qui n'est pas vérifié, et reste ouvert

- **D, à décider** : seuil de durée des troubles sociaux, canal (flux, offre) ; et l'origine du `['DE']` du registre,
  à établir avant toute correction des expositions.
- **E, à décider** : la table des matériaux réellement produits par chaque société (chantier O4) ; en attendant, le
  registre garde `rare` pour la chimie de spécialité.
- L'effet de A sur les autres chaînes rédigées : une chaîne dont la cause ne nomme aucun pays n'est plus déclenchée par un
  événement (elle l'est toujours par les séries) ; leur nombre n'est pas relevé.

### Entrée du Trade-Bot

Elle change pour les deux moteurs de la même façon, par les directions OMEGA (v1 : score géopolitique et dossier ; v2 :
appréciation OMEGA). Date de bascule : 01/11/2026 22:32:05 CET, soit 21:32:05 UTC (`565e0dd`, déployé avec #185) ;
effet au premier balayage OMEGA qui suit (toutes les 15 minutes).


## Addendum du 01/11/2026 (63) — Troubles sociaux durables ; expositions non vérifiées du registre (point D de l'addendum 62)

### Constat

- **Origine du `['DE']`** (relevé de l'auteur, registre du serveur) : BP, Shell, Equinor, Rio Tinto, Glencore, ASML,
  Linde, BMW (ADR) et Siemens portent `country_expo: ["DE"]`, `classification_source: yfinance_auto`, sans
  `expo_status`, classés les 27 et 28/09/2026 (source « intelligence » pour la plupart), sans profil yFinance en cache.
  Le classifieur de septembre (historique du dépôt, commit `c16b4b0`) ne produisait pas « DE » : pour un pays inconnu,
  il posait « US ». L'écriture du « DE » ne se trouve pas dans le code versionné ; elle reste non établie. L'audit F-2
  (14/10/2026) ne revérifiait que l'ancien défaut `['US']` (`legacy_us_default`).
- **Troubles sociaux** : une manifestation, même d'un jour, pesait à pleine force sur les actions de tout pays exposé.
- Aucune règle de durée des troubles sociaux n'existait dans le code, l'audit ou la méthodologie ; l'auteur la croyait
  prévue lors d'un autre échange.

### Décisions de l'auteur (01/11/2026)

1. Accord pour revérifier toute exposition automatique d'avant F-2, et pour ne pas l'utiliser d'ici là.
2. Troubles sociaux : effets marginaux s'ils ne durent pas ; durables, ils perturbent les flux ; seuil : **14 jours**.

### Correctif

- `ticker_classifier.legacy_unverified_exposure` : toute exposition classée automatiquement sans état enregistré, quel
  qu'en soit le pays (et plus seulement `['US']`), est « non vérifiée » (`ticker_registry._expo_status`) ; la tâche
  quotidienne de classification (05:47, 80 appels yFinance au plus) la vérifie d'après le pays déclaré (profil en cache,
  sinon appel dans le budget).
- `tradebot.config.get_tracked_assets` : une exposition non vérifiée n'est pas transmise (liste vide) ; les deux moteurs
  et OMEGA retombent sur la table statique `GEO_EXPOSURE_ZONES` quand l'actif y figure, sinon n'ont pas de pays.
- `omega_graph.unrest_durable` (14 jours, âge de l'histoire entière) : une histoire de troubles sociaux plus jeune
  n'oriente rien ; durable, elle porte un risque d'offre chez le pays producteur (`carries_supply_risk`), jamais sur ses
  actions. Confirmé par l'auteur le 01/11/2026 : rationnellement, des troubles graves rendraient les marchés prudents,
  mais la plupart des entreprises qui pèsent en bourse sont des multinationales ; on retient ce qui est concrètement
  impactant (les flux), sans préjuger du sentiment des marchés, que lit déjà l'analyse de la presse.

### Tests

5 tests (`Flask/modules/core/tests/test_omega_unrest_and_exposure.py`), tous en échec sur le code déployé (`6d2eb53`) :
4 sur le comportement (grève récente pesant sur l'indice du pays ; trouble durable sans effet sur l'offre ; BP gardant
`['DE']` dans la configuration des moteurs ; la tâche gardant `['DE']` au lieu de `GB`), 1 parce que la fonction
n'existait pas. Doublures : graphe, registre, Redis.

Deux tests existants (`test_omega_hotspots.py`) traduisaient la règle du 24/10 (« une manifestation pèse sur le marché
du pays ») : ils vérifient désormais la règle du 01/11 (aucun effet avant 14 jours, risque d'offre une fois durable,
jamais sur l'indice), sans rien retirer de leur vérification sur le blé.

Contrôle sur le serveur après le passage de 05:47 (ou la tâche lancée à la main) : la commande du registre de cet
addendum (`country_expo`, `expo_status`) et celle des directions (addendum 62).

### Ce qui n'est pas vérifié

- Le nombre d'entrées concernées par la revérification : toutes les classifications automatiques d'avant le 14/10.
  Pendant un à deux jours, ces actifs n'ont pas de pays d'exposition (sauf table statique).
- L'Investo-Meter lit l'exposition du registre directement : il garde `['DE']` jusqu'à la vérification.
- Le point E (producteurs alternatifs par secteur) reste ouvert : chantier O4.

### Entrée du Trade-Bot

Elle change pour les deux moteurs de la même façon : expositions pays des actions (score géopolitique du v1, voie
« pays » des directions OMEGA lues par les deux) et troubles sociaux. Date de bascule : 01/11/2026 22:32:05 CET, soit
21:32:05 UTC (`565e0dd`) ; expositions vérifiées au passage quotidien de 05:47 (ou à la main).

### Contrôle sur le serveur (relevés de l'auteur, 02/11/2026)

- **Registre** : expositions revérifiées le 01/11 à 21:36 UTC, quatre minutes après le déploiement (`expo_status: known`) :
  BP, Shell, Rio Tinto et Linde `GB` ; Equinor `NO` ; Glencore `CH` ; ASML `NL` ; BMW (ADR) et Siemens `DE`. Linde
  porte le pays que yFinance déclare (Royaume-Uni), pas son siège irlandais : c'est le pays déclaré, retenu tel quel.
- **Directions OMEGA** (02/11 à 19:01 UTC, 50 sources actives) : 13 actifs orientés au lieu de 40 la veille ; plus aucun
  chemin par l'embargo de 1973, l'escalade autour de Taïwan, les sanctions contre le Rwanda, les manifestations en
  Allemagne ou la sanction britannique sur le FTSE (addenda 62 et 63). Restent :
  - **Air Liquide (AI.PA et son ADR AIQUF), Linde, BATT** à la hausse en « producteurs alternatifs de dysprosium » :
    point E (secteur `rare`), toujours ouvert ; fausse indication pour Air Liquide et Linde.
  - **Semi-conducteurs** (AMAT, AMD, ASML, GFS, INTC) à la baisse par le corridor Chine → Europe (Yémen) puis le
    gallium : mécanisme O2 assumé ; mais le point chaud du Yémen et l'histoire « Guerre civile au Yémen » comptent
    comme deux sources d'un même théâtre (−0,570 et −0,307) : double comptage, chantier O3.
  - Café (Éthiopie, Colombie), cacao (Nigeria), NTR (engrais hors Russie), Petrobras (crise post-électorale au
    Brésil) : chemins conformes aux règles en vigueur.


## Addendum du 02/11/2026 (64) — Précision de l'Oracle dans le dossier du LLM du v1

### Constat (code)

`tradebot_tools.get_oracle_history` résumait la précision de l'Oracle pour le LLM du v1 en lisant les clés `eco`, `pol`,
`emo` de `oracle:domain_precision`, que l'Oracle publie sous `economic`, `political`, `emotional` : la ligne
« Précision Oracle » restait vide, quelle que soit la précision. Les poids des sources (`oracle:source_weights`) étaient
recopiés tels quels, y compris ceux de l'ancienne méthode (addendum 58).

### Correctif

Précisions et poids lus seulement sous la méthode en cours de l'Oracle (`method`), sur les cinq domaines ; le résumé
nomme chaque domaine ou dit « non disponible (aucune prévision validée sous la méthode en cours) » ; le facteur de
précision commun aux deux moteurs (addendum 60) est joint.

### Tests

1 test (`Flask/modules/tradebot/tests/test_oracle_precision.py`), en échec sur le code déployé (résumé vide au lieu de
« non disponible »). Doublure de Redis.

### Foudre (même PR)

`lightning_snapshot` avait le même verrou que l'AIS (addendum 61) : renouvelé seulement si la tâche retombait sur le
processus propriétaire. Il suit désormais `stream_owner` (verrou de 180 s renouvelé, publication toutes les minutes par
le fil du propriétaire, connecteur fermé par un processus non propriétaire). 1 test (`test_stream_owner.py`), en échec
sur le code déployé (connecteur laissé ouvert). La foudre ne sert qu'à la carte : aucune entrée du Trade-Bot.

### Entrée du Trade-Bot

v1 seul, par son dossier : le v2 n'a pas de dossier de ce type. Pendant au moins quatre semaines, la ligne dit « non
disponible » (aucune validation sous la nouvelle méthode). Date de bascule : le déploiement de cette PR.

## Addendum du 02/11/2026 (65) — Producteurs alternatifs : des matériaux déclarés, jamais le seul secteur (point E de l'addendum 62)

### Constat (relevé du 02/11/2026, 19:01 UTC)

Air Liquide (AI.PA, AIQUF), Linde (LIN) et BATT montaient comme « Producteur alternatif DYSPROSIUM ». La règle des
directions OMEGA donnait à toute société d'un secteur producteur (terres rares, métaux, énergie, agriculture) tous les
matériaux de ce secteur (`MATERIAL_TO_SECTOR`). Le registre classe Air Liquide et Linde en 'rare' d'après le libellé
yFinance « Specialty Chemicals ». L'auteur : Air Liquide fait des gaz rares, pas de dysprosium. La même règle faisait
d'Exxon un producteur d'uranium, et de Deere (secteur 'agri', machines agricoles) un producteur de cacao.

### Décision de l'auteur (02/11/2026, option (a))

Plus aucune société n'est producteur alternatif au seul titre de son secteur, en attendant une table sourcée des
matériaux que chaque société produit (O4). Seuls les fonds dont les matériaux sont déclarés le restent.

### Correctif

`omega_directions` : la règle de secteur ne s'applique plus qu'au fonds REMX (VanEck Rare Earth and Strategic Metals :
les matériaux du secteur terres rares, comme auparavant). Les autres fonds portent leurs matériaux dans
`_ASSET_MATERIALS` : URA l'uranium, LIT le lithium, BATT le lithium (Amplify Lithium & Battery Technology, indice EQM
Lithium & Battery Technology ; le mandat de 2018 nommait aussi cobalt, nickel, manganèse et graphite, mais l'indice
suivi depuis le 12/10/2020 n'en publie pas la liste : non retenus). Les fonds sectoriels larges (COPX, XLE, GDX…), s'ils
entrent au registre, n'ont aucun matériau tant qu'ils ne sont pas déclarés.

Conséquence assumée : les mineurs et les pétroliers (MP, BHP, Rio Tinto, Glencore, Exxon…) perdent la substitution et la
contagion des filières jusqu'à O4 ; ils gardent leurs autres canaux (cours, pays d'exposition, secteur consommateur).

### Tests

2 tests (`Flask/modules/core/tests/test_omega_producer_materials.py`), en échec sur le code déployé (Air Liquide
recevait le dysprosium ; BATT aussi). Graphe et actifs sont des doublures : contrôle des directions réelles sur le
serveur par la commande de l'addendum 62.

### Entrée du Trade-Bot

Directions OMEGA, lues par les deux moteurs (bascule : déploiement de la PR, ligne du tableau des bascules).

## Addendum du 02/11/2026 (66) — Occupation des ports et passages AIS : relevé sur le serveur

### Constat de l'auteur

Taux d'occupation « parfois aberrants, très sous-estimés pour certains cas (comme Houston) », et aucun transit vu là où
il devrait y en avoir (Bab-el-Mandeb, Haïfa). Indice d'activité portuaire du 02/11/2026 13:34 UTC : 22,4.

### Méthode en place (`port_engine`)

Taux = part d'une bande d'eau située entre 20 et 80 m de tout bord d'eau de l'emprise (masque d'eau : eau au moins 25 %
du temps sur 60 jours d'optique) couverte par des navires, radar Sentinel-1 et optique Sentinel-2 fusionnés (0,6 / 0,4)
quand leurs dates ont moins de 2 jours d'écart.

### Essai du 02/11/2026 (API Process, quatre ports, Tanger Med en témoin)

| Port | Bande « toujours de l'eau » (≥ 95 % du temps, jamais un navire) | Pixels classés terre, eau 5-25 % du temps | Optique : bande entière | Optique : bande parfois occupée |
|---|---|---|---|---|
| Houston | 92 % | 2 491 | 0,8 % | 11,0 % |
| Ningbo-Zhoushan | 91 % | 6 191 | 4,4 % | 50,4 % |
| Singapour | 70 % | 14 041 | 15,1 % | 50,1 % |
| Tanger Med (témoin) | 47 % | 3 291 | 16,7 % | 27,4 % |

Deux défauts confirmés : (1) le dénominateur compte tout le rivage de l'emprise (digues, rives, quais sans navire),
et l'occupation est diluée d'autant plus que l'emprise en contient (Tanger Med, bassin bordé de quais, en souffre le
moins) ; (2) un poste occupé plus de 75 % du temps sort du masque d'eau (Singapour : autant de tels pixels que la bande
mesurée).

Troisième constat : là où les deux capteurs mesurent, l'optique est très en dessous du radar (Busan 9,0 contre 53,0 ;
Anvers 2,4 contre 18,9 ; Khalifa 2,9 contre 42,7 ; Colón 1,6 contre 40,4 ; Djibouti 0,7 contre 43,1), et la fusion
moyenne les deux. Navires comptés à Anvers : radar 31, optique 8, AIS 80 amarrés ou au mouillage (emprise AIS plus
large). Ningbo, Shanghai, Singapour et Durban n'ont aucune image radar dans les 7 jours : optique seule.

### Passages AIS (relevé du 02/11/2026, 20:04 UTC, connecteur connecté)

Gibraltar 110 navires, Malacca 84, Øresund 82, Cap 56, Pas-de-Calais 52, Panama 7 ; Bosphore, Bab-el-Mandeb, Ormuz,
Taïwan, Suez et Magellan : aucun navire actif (position de moins de 15 minutes) dans la zone de comptage. Côté ports, aucun
non plus
à Shanghai, Ningbo, Busan, Kaohsiung, Colón, Jebel Ali, Khalifa et Djibouti. Haïfa n'est ni un passage ni un port suivi :
aucune zone de souscription ne le couvre. À établir : absence de récepteurs terrestres d'AISStream dans ces zones, ou
défaut de souscription (contrôle par la carte AIS, qui lit les zones de souscription, plus larges que les zones de
comptage).

### Entrées concernées

Indice d'activité portuaire (LSI, composante « ports » de l'Oracle, normales de l'indice de tension du fret) ; passages
AIS (LSI, tension du fret, scénarios Ormuz et mer Rouge). Aucun correctif dans cet addendum : relevé seulement.

## Addendum du 02/11/2026 (67) — Occupation des ports : les postes réels, le radar pour la valeur, l'optique en validation

### Essai du 02/11/2026 (onze ports, API Process ; suite de l'addendum 66)

Mêmes images, trois mesures sur les postes réels (bande de 20 à 80 m hors de l'eau permanente, bassin à 5 %) :

| Port | Radar, bande entière | Radar, postes réels | Optique MNDWI, postes réels | Optique proche IR, postes réels | AIS amarrés ou au mouillage |
|---|---|---|---|---|---|
| Busan | 48,0 % | 38,7 % | 26,3 % | 0,0 % (seuil 0,60) | — |
| Kaohsiung | 28,1 % | 34,3 % | 76,0 % | 0,0 % (seuil 0,74) | — |
| Anvers | 27,8 % | 42,1 % | 30,6 % | 40,5 % | 72 |
| Houston | 12,9 % | 67,9 % | 40,6 % | 64,8 % | 8 |
| Colón | 14,6 % | 39,1 % | 4,2 % | 3,9 % | 3 |
| Jebel Ali | 29,0 % | 48,9 % | 39,8 % | 18,8 % | — |
| Khalifa | 42,8 % | 43,1 % | 21,2 % | 65,8 % | — |
| Djibouti | 42,0 % | 21,7 % | 11,8 % | 51,4 % | — |
| Ningbo-Zhoushan | 31,1 % | 65,8 % | 57,7 % | 35,8 % | — |
| Singapour | 55,6 % | 57,3 % | 79,7 % | 12,3 % | 31 |
| Haïfa (emprise candidate) | 42,1 % | 73,5 % | vue insuffisante | vue insuffisante | — |

Le radar sur les postes réels donne des valeurs de 22 à 74 %, cohérentes entre elles. Les deux optiques s'écartent du
radar de ±30 points au même port ; l'optique en proche infrarouge a échoué là où sa référence d'eau était prise sur tout
le bassin (Busan, Kaohsiung : seuils de 0,60 et 0,74 tirés vers le haut par les navires eux-mêmes). Les dates diffèrent
souvent d'un à quatre jours entre radar et optique : les écarts mêlent erreur de mesure et mouvement réel des navires.

### Décisions de l'auteur (02/11/2026)

1. Mesurer sur les postes réels : accord.
2. Radar seul : « bonne solution de repli, mais qui enlève pas mal de caractéristiques du système » ; piste de l'auteur :
   une autre référence optique (infrarouge). Retenu : le proche infrarouge (B08, 10 m) remplace le MNDWI (B11, 20 m),
   avec pour référence l'eau permanente du port ; l'optique est mesurée et publiée, en validation, hors de la valeur
   jusqu'à ce que son accord avec le radar soit établi (à juger sur les paires de même jour).
3. Ancienne valeur publiée à côté : accord.
4. Historique : conservé, bascule datée, normales en échauffement sans amorçage.
5. Haïfa : à ajouter (« le contexte géopolitique actuel semble à présent le justifier grandement »).

### Correctif

- `port_engine` : masques de fréquence d'eau (ancienne bande à 25 %, bassin à 5 %, eau permanente à 95 %), compressés,
  versionnés (les masques d'avant sont reconstruits) ; postes réels ; valeur = radar (`method: 'sar'`) ou absente
  (`no_acquisition`) ; optique en proche infrarouge contre l'eau permanente (`optical_occupancy`) ; ancienne méthode
  dans `legacy`. Mesure en cache marquée `basis: 'postes_reels'`.
- Indice : ports mesurés au radar et à capacité sourcée seulement ; ni proxy de Khalifa, ni estimation par l'AIS, ni
  optique ; aucun port mesuré : indice absent et tâche en échec (`success: False`), plus 0. L'ancien repli par la
  couleur des images WMS (rapport de pixels) n'est plus appelé : sans masque d'eau, le port n'a pas de valeur.
- Historique quotidien : `method`, ports mesurés au radar seulement, ancien indice joint.
- Tension du fret : normales lues sur les seuls relevés `postes_reels`, ports courants au radar seulement.
- Oracle : une composante porte la définition de sa source (`basis`) ; l'histoire apprise sous une autre définition
  n'est pas lue (échauffement de 24 passages).
- Signaux faibles : nouvelle mesure `log.port_berth_occupancy` (lignée `sar`) ; `log.port_activity` garde les relevés
  antérieurs.
- Haïfa (`ILHFA`) : emprise [34,98 ; 32,80 ; 35,06 ; 32,84] contrôlée par l'essai (44 % d'eau, 5 005 pixels de postes
  réels, radar mesuré) ; zone AIS ajoutée. Capacité non sourcée (chiffres trouvés sans millésime ni source primaire) :
  le port est publié mais n'entre pas dans l'indice pondéré.
- Quant-Lab : indice « n/d » au lieu de 0 %, ancienne valeur et optique en validation dans l'infobulle, capacité « — »
  si non sourcée, liste des ports sans mesure radar.

### Tests

7 tests (`Flask/modules/economic/tests/test_port_berths.py`), en échec sur le code déployé : occupation diluée (4,8 %
au lieu de 60 % sur la scène), optique devenue la valeur, indice à 0 sans mesure, écart de −8,5 fabriqué par le seul
changement de méthode dans la tension du fret, composante de l'Oracle « mesurée » à +11,5 σ, série des signaux faibles
non coupée, seuil infrarouge tiré par un bassin encombré. Trois tests existants encodaient l'ancienne méthode (fusion,
format du masque, historique sans méthode) : adaptés au nouveau contrat. Scènes synthétiques : elles prouvent la
logique, pas les valeurs réelles.

### Non vérifié

- Le seuil infrarouge (médiane de l'eau permanente + 6 écarts robustes, au moins 0,08) n'a pas été essayé sur de
  vraies images avec cette référence : c'est l'objet de la publication en validation.
- Marées : un estran qui découvre pourrait passer pour un poste parfois occupé (Ningbo, Shanghai). À surveiller.
- Premier passage après le déploiement : les 19 masques sont reconstruits (requêtes de 60 jours, jusqu'à 120 s
  chacune) ; le budget de 720 s du scan peut en reporter une partie au passage suivant, et l'indice du premier jour
  porter sur moins de ports.
- La capacité de Haïfa et la couverture AIS de Haïfa.

### Contrôle sur le serveur après le déploiement

```
cd /var/www/geopol
.venv/bin/python - <<'PYEOF'
from dotenv import load_dotenv; load_dotenv('/var/www/geopol/.env')
from Flask.utils.redis_cache import redis_get
d = redis_get('port:occupancy:all') or {}
a = d.get('activity_index') or {}
print('indice', a.get('global_index'), '| ancien', a.get('legacy_global_index'), '| au radar', a.get('ports_in_index'))
for c, p in sorted((d.get('ports') or {}).items()):
    print(c, p.get('method'), p.get('occupancy'), '| optique', p.get('optical_occupancy'),
          '| ancienne', (p.get('legacy') or {}).get('occupancy'), '| AIS', p.get('ais_ships_moored'), '|', p.get('error'))
PYEOF
```

## Addendum du 02/11/2026 (68) — Passages AIS : navires marchands seuls, veille militaire à part

### Constat

Le volume de transit d'un passage comptait tout navire en route dans la zone de comptage : bacs du Bosphore et du
Pas-de-Calais, pêche, plaisance, remorqueurs, navires de service, navires sans type connu. Défaut trouvé en chemin : la
table des catégories rangeait les types AIS 31 à 35 dans « remorquage », dont le type 35 (opérations militaires).

### Décisions de l'auteur (02/11/2026)

1. Navires à passagers exclus : « les transports marchands sont capitaux, pas les transports de plaisance ».
2. Navires sans type connu exclus : « soit de petits navires de plaisance, soit des navires côtiers militaires ».
3. Veille militaire : « détecter en temps court les déplacements de grandes flottes, qui n'avancent pas transpondeurs
   éteints (flotte américaine dans le détroit d'Ormuz, flotte russe en Baltique) ; on ne cherche pas à détecter les
   opérations clandestines ou les opérations militaires ponctuelles ».

### Correctif

- `ais_transit` (schéma 3) : volume, directions, destinations et répartition (`cargo_mix`) sur les cargos (70-79) et
  pétroliers (80-89) en route ; navires écartés publiés par catégorie (`excluded`) ; l'historique du schéma 2 est écarté
  (variations reprises à zéro).
- Veille militaire (`military`) : navires de type 35 dans la zone de souscription du passage (plus large que la zone de
  comptage), présents et en route, avec leurs noms ; passage sans position récente dans cette zone : None. Hors de tout
  indice, publiée dans `lsi:transit:volumes` et son historique.
- Catégories : 31-32 remorquage, 33-34 opérations spéciales, 35 militaire, 36-37 voile et plaisance, 38-39 autres.
- Oracle : composante « passages » liée à la définition du comptage (`basis` = schéma), échauffement au changement.
- Signaux faibles : nouvelle mesure `log.ais_transit_merchant` ; `log.ais_transit` garde les relevés antérieurs.
- Inertie du LSI : une catégorie sans criticité définie n'est plus pondérée 0,5 (`.get(cat, 0.5)`) ; elle est ignorée.
  Sans effet après ce correctif (seuls cargos et pétroliers restent), mais un repli chiffré n'a pas sa place dans un
  calcul.
- Quant-Lab : nombre de navires écartés, veille militaire par passage.

### Limites de la veille militaire

- AISStream n'envoie aucune position d'Ormuz, du Bosphore, de Bab-el-Mandeb, de Suez ni de Taïwan (addendum 66) : la
  veille y est sans lecture (None) tant que la source ne les couvre pas.
- La Baltique n'est suivie que par l'Øresund : la flotte russe de Kaliningrad ou du golfe de Finlande n'est pas dans une
  zone de souscription. Ajouter une zone est un choix de configuration de l'auteur.
- Un navire militaire qui émet sa position sans ses données statiques reste de type inconnu et n'est pas compté.

### Tests

6 tests (`Flask/modules/economic/tests/test_ais_merchant.py`), en échec sur le code déployé : 7 navires comptés au lieu
de 2, type 35 classé « remorquage », aucune veille militaire, variation de −70 % fabriquée par le changement de
définition, composante de l'Oracle non remise à zéro, série des signaux faibles non coupée. Doublures : elles prouvent la
logique, pas les comptages réels.

### Contrôle sur le serveur après le déploiement

```
cd /var/www/geopol
.venv/bin/python - <<'PYEOF'
from dotenv import load_dotenv; load_dotenv('/var/www/geopol/.env')
from Flask.utils.redis_cache import redis_get
v = redis_get('lsi:transit:volumes') or {}
print('schéma', v.get('schema'), '| sans couverture', v.get('no_coverage'))
for p, n in sorted((v.get('passages') or {}).items()):
    print(f"{p:24s} marchands {n:4d} | écartés {(v.get('excluded') or {}).get(p)} | militaires {(v.get('military') or {}).get(p)}")
PYEOF
```

## Addendum du 02/11/2026 (69) — Veille militaire en Baltique ; mémoire du connecteur AIS

### Décision de l'auteur (02/11/2026)

« Oui, on peut rajouter une souscription AIS Baltique » (suite de l'addendum 68 : suivre les déplacements de grandes
flottes, transpondeur allumé, comme la flotte russe en Baltique).

### Correctif

- `MILITARY_WATCH_ZONES` : « Baltique : Kaliningrad » [54,30-55,80 N ; 18,50-21,50 E] (Baltiysk, baie de Gdańsk) et
  « Baltique : golfe de Finlande » [59,20-60,80 N ; 22,50-30,50 E] (Kronstadt, Saint-Pétersbourg). Zones souscrites,
  hors des passages : seuls les navires militaires (type 35) y sont relevés (`military`), aucun volume de transit, aucune
  variation, aucun indice. Zones resserrées sur les approches plutôt que toute la mer, pour ne pas souscrire tout son
  trafic.
- Défaut trouvé en chemin : le connecteur n'oubliait jamais un navire (le docstring promettait une purge qui n'existait
  pas) ; le dictionnaire grossissait sans fin, et la Baltique l'aurait accéléré. Un navire sans position depuis 6 h est
  oublié ; les données statiques en attente sont vidées au-delà de 50 000 entrées.

### Effets à surveiller

- Le trafic du golfe de Finlande (pétroliers de Primorsk et d'Ust-Luga) augmente le débit du flux AIS et peut occuper
  une part de l'affichage de la carte (plafonné aux 500 navires les plus rapides) ; les comptages, eux, portent sur tous
  les navires.
- Couverture AISStream de ces zones : non vérifiée avant le déploiement.

### Tests

2 tests (`Flask/modules/economic/tests/test_ais_baltic.py`), en échec sur le code déployé (zones absentes ; navire
silencieux depuis 7 h gardé). Doublure du connecteur.

### Entrée du Trade-Bot

Aucune : la veille militaire n'entre dans aucun indice, et l'oubli à 6 h ne change aucun comptage (seules les positions
de moins de 15 minutes comptent). Pas de ligne de bascule. Déployé avec #190 le 02/11/2026 à 23:08:39 (CET), soit
22:08:39 UTC (`meta.json` du déploiement `20261102-230804`, base `518839e`, cible `517731b`) : aucun déploiement
distinct de #189 n'a eu lieu à 22:40.

Premier relevé de la veille, avant #190 : SPS MALASPINA (Espagne) au mouillage à Gibraltar ; HNLMS LUYMES (Pays-Bas),
BNS LOBELIA (Belgique) et un navire nommé « BLUE4 » dans le Pas-de-Calais (type 35 déclaré ; un nom sans pavillon
n'établit pas une marine). Les deux zones baltiques n'apparaissaient pas dans la commande, qui ne parcourt que les
passages ; elles sont lues dans `military` de `lsi:transit:volumes`.

## Addendum du 02/11/2026 (70) — Types des navires AIS : registre durable, garde sur la part des types connus ; premier scan des ports « postes réels »

### Relevé (02/11/2026, vers 22:45 heure de Paris, une demi-heure après un redémarrage du connecteur)

Passages (schéma 3) : Cap 1 marchand pour 25 navires sans type, Gibraltar 5 pour 73, Malacca 1 pour 61, Pas-de-Calais
8 pour 31, Øresund 7 pour 27. Santé du connecteur : 12 801 messages, 7 844 positions, donc 4 957 messages de données
statiques, pour 1 739 navires actifs ; sur la carte, 240 navires sur 500 de type 0 ; dans les zones de comptage, 103 sur
156. Veille militaire : HNLMS LUYMES (Pays-Bas) en route dans le Pas-de-Calais.

Les données statiques arrivent, mais rares pour chaque navire (environ 4,5 positions par navire et par demi-heure : le
flux reçu n'est qu'un échantillon), et le connecteur oubliait tous les types à chaque redémarrage. Le flux ne souscrit
que les positions de classe A (navires de commerce) : un type inconnu y est presque toujours un marchand dont le type
n'est pas encore arrivé. Le volume marchand de l'addendum 68 était donc sous-compté, et le remplissage progressif des
types aurait fait croire à une hausse du trafic.

### Correctif

- Registre durable `ais:ship_types` (MMSI → type, 180 jours) : chargé au démarrage du connecteur, complété à chaque
  publication (toutes les minutes) ; un message statique de type 0 (« non disponible ») n'efface plus un type connu.
  `ais:health` publie le nombre de types connus.
- `typed_share` : part des navires de la zone de comptage dont le type est connu. Sous 80 %, le passage n'a pas de
  variation (None, dans `gaps`), et ses relevés n'entrent pas dans la référence.
- Schéma 4 : l'historique du schéma 3 (sous-compté, sans `typed_share`) est écarté.

### Tests

4 tests (`Flask/modules/economic/tests/test_ais_ship_types.py`) ; sur le code déployé : type effacé par un message de
type 0, aucune garde (variation de −90 % sur 1 marchand connu sur 4), +350 % contre une référence sous-comptée, et le
registre n'existe pas. 3 tests existants adaptés au schéma 4 (leurs relevés portent `typed_share`). Doublures.

### Premier scan des ports « postes réels » (addendum 67)

Le scan de 22:30 (heure de Paris) n'a commencé qu'à 22:50:21 : 20 minutes d'attente dans la file du worker, occupé par
des tâches en dépassement de temps (apprentissage continu, RoBERTa). Il a duré 133 s : indice 54,1 (ancienne méthode
30,7), 17 ports au radar dans l'indice, Santos sans masque d'eau (« masque d'eau insuffisant » : trop peu
d'observations claires sur 60 jours ou bassin trop petit à 5 %, à examiner), Haïfa hors indice (capacité non sourcée).
Détail par port (relevé du 03/11/2026 vers 00:30, scan de 22:50) :

| Port | Radar, postes réels | Optique, en validation | Ancienne méthode | AIS amarrés ou au mouillage |
|---|---|---|---|---|
| Jebel Ali | 48,9 | 18,8 | 29,0 | — |
| Khalifa | 43,1 | 65,8 | 27,1 | — |
| Anvers | 42,1 | 40,5 | 17,9 | 99 |
| Santos | sans valeur (masque d'eau insuffisant) | — | — | 15 |
| Ningbo-Zhoushan | 65,8 | 35,8 | 20,4 | — |
| Shanghai | 58,8 | 8,6 | 37,2 | — |
| Hambourg | 44,3 | — | 31,4 | 69 |
| Djibouti | 21,7 | 51,4 | 25,4 | — |
| Le Pirée | 60,9 | — | 26,1 | 40 |
| Haïfa (hors indice) | 73,5 | — | 42,1 | 14 |
| Busan | 38,7 | 86,3 | 32,4 | — |
| Tanger Med | 85,8 | 98,4 | 58,6 | 9 |
| Rotterdam | 34,0 | — | 29,8 | 61 |
| Colón | 39,1 | 4,3 | 8,8 | 0 |
| Singapour | 57,3 | 69,7 | 39,4 | 36 |
| Kaohsiung | 34,3 | 86,0 | 17,3 | — |
| Houston | 67,9 | 64,8 | 8,1 | 3 |
| Los Angeles / Long Beach | 63,2 | — | 29,3 | 43 |
| Durban | 82,7 | 27,0 | 58,0 | 24 |

Lecture : le radar sur les postes réels donne 22 à 86 % ; l'optique en proche infrarouge, avec l'eau permanente pour
référence, détecte désormais des navires partout (Busan et Kaohsiung : 0 % à l'essai, quand la référence était tout le
bassin), mais s'écarte encore du radar dans les deux sens (Shanghai 8,6 contre 58,8 ; Kaohsiung 86,0 contre 34,3) : elle
reste en validation. L'AIS reçoit Haïfa (14 navires amarrés ou au mouillage). Santos : masque d'eau à examiner.

### Contrôle du 03/11/2026 vers 00:15 (heure de Paris), une heure après le déploiement

Registre : 2 635 types connus. Schéma 4. Marchands en route et part des types connus : Cap 16 (86,4 %), Gibraltar 16
(77,0 %), Malacca 14 (57,5 %), Pas-de-Calais 22 (69,6 %), Øresund 11 (92,8 %) ; avant le registre : 5, 9, 1, 10 et 10.
Aucune variation (24 h d'historique du schéma 4 nécessaires, puis 80 % de types connus par passage). Panama sans
couverture à ce relevé. Veille militaire : Pas-de-Calais 5 navires de type 35 (BLUE4, BNS LOBELIA, BULGARIAN WARSHIP 61,
HNLMS LUYMES, PATRICK BLACKETT ; noms déclarés par les navires) ; Baltique, Kaliningrad : ORP RYBITWA ; golfe de
Finlande couvert, aucun navire militaire.

Second contrôle, 03/11/2026 vers 03:20 (heure de Paris) : 2 668 types connus (+33 en trois heures). Marchands et part des
types connus : Cap 15 (91,2 %), Gibraltar 18 (81,7 %), Malacca 15 (49,6 %), Panama 0 (100 %), Pas-de-Calais 25 (71,4 %),
Øresund 10 (94,2 %). Malacca ne progresse pas : ses navires sans type n'envoient pas de données statiques par
AISStream ; à suivre sur une journée. Veille militaire : Kaliningrad « POLISH WARSHIP 282 », golfe de Finlande
« YAG VANO », Pas-de-Calais 4 navires.

### Contrôle sur le serveur après le déploiement (au moins une heure après)

```
cd /var/www/geopol
.venv/bin/python - <<'PYEOF'
from dotenv import load_dotenv; load_dotenv('/var/www/geopol/.env')
from Flask.utils.redis_cache import redis_get
h = redis_get('ais:health') or {}
v = redis_get('lsi:transit:volumes') or {}
print('types connus', h.get('known_types'), '| schéma', v.get('schema'), '| sans couverture', v.get('no_coverage'))
for p, n in sorted((v.get('passages') or {}).items()):
    print(f"{p:24s} marchands {n:4d} | types connus {(v.get('typed_share') or {}).get(p)} | variation {(v.get('deltas') or {}).get(p)}")
PYEOF
```

## Addendum du 03/11/2026 (71) — Masque d'eau des ports en saison des nuages (Santos)

### Constat

Au premier scan « postes réels » (addendum 70), Santos n'avait pas de valeur : « masque d'eau insuffisant ». Essai du
03/11/2026 sur le serveur (API Process) : sur 60 jours, 98 256 pixels vus clairs au moins une fois, aucun au moins trois
fois (médiane : 2 vues claires) ; sur 120 jours, tous vus au moins trois fois (médiane : 10), bassin de 11 752 pixels.
La saison des nuages ne laisse pas assez de vues pour établir la fréquence d'eau sur 60 jours.

### Correctif

`fetch_water_masks` : fenêtre de 60 jours, puis de 120 jours si le bassin reste insuffisant. Le bassin ne change pas
d'un mois à l'autre ; la fenêtre retenue est publiée (`window_days` du masque, `mask_window_days` de la mesure).

### Test

1 test (`test_port_berths.py::test_a_cloudy_season_extends_the_water_mask_window`), en échec sur le code déployé (aucun
masque). Doublure de l'API.

### Entrée du Trade-Bot

L'indice d'activité portuaire compte Santos au premier scan qui suit le déploiement (le masque en échec n'était pas mis
en cache : il est redemandé à chaque scan) ; ligne du tableau des bascules.

## Addendum du 03/11/2026 (72) — Bilan de la période fantôme du moteur v2.3 (21/10 21:43 → 01/11 07:51:56 UTC)

### Relevé (commande du bilan, 03/11/2026)

- Recommandations enregistrées : v1.3 (carnet `main`) 282, du 21/10 23:18 UTC au 01/11 01:33 UTC ; v2.3 (carnet `v2`)
  4, du 24/10 au 31/10. Le carnet `v2` n'enregistre que ses paris ; ses autres appréciations ne sont pas en base.
- v1 : HOLD 129 (confiance moyenne 0,73), WATCH 79 (0,56), SELL 66 (0,77), BUY 8 (0,76). v2 : SELL 4 (conviction
  moyenne −0,31). Chemin de décision du v1 : algorithme 192, LLM 90 (gemini-3.5-flash-lite 84, flint 4,
  gemini-3.1-flash-lite 2), soit 32 %.
- Par segment (actions du v1 : achats / ventes) : avant O2 0 / 0 ; O2 1 / 15 ; points chauds 4 / 30 ; politique et presse
  des pays 1 / 19 ; analyse technique et ton 2 / 2. v2 : 3 ventes dans le segment des points chauds, 1 dans le dernier.
- Accord v1 / v2 à 15 minutes : aucune paire (4 paris du v2 seulement) ; la comparaison demande le rejeu.
- Issues évaluées du v1 : SELL 12 gagnantes (−7,8 % en moyenne), 12 perdantes (+2,7 %), 10 neutres, 32 non évaluées ;
  BUY 2 gagnantes (+9,0 %), 4 neutres ; HOLD 9 « manquées » (−2,8 %). v2 : SELL 1 gagnante (−12,6 %), 1 perdante
  (+3,9 %), 1 neutre.
- Positions ouvertes dans la période : v1 8 (résultat net +2 572,80, dont Intel à la vente +3 072,35 ; sans Intel,
  −499,55) ; v2 3 (−267,28 net sur 2 fermées, 1 ouverte). Les deux moteurs ont vendu Air Liquide à perte (AI.PA −284,74 ;
  AIQUF −212,01). Sorties : toutes à l'horizon.
- Carnets au 03/11/2026 vers 01:40 UTC : `main` 103 947,87 (repli maximal 4,2 %), `v2` 98 272,15 (3,1 %) ; ces valeurs
  comprennent la période ouverte le 01/11 (v2.4).

### Ce que le bilan permet de dire

1. Le v2.3 n'a presque pas agi : 4 paris en dix jours, 3 positions. Son seuil (0,30 sur la conviction lissée) n'a été
   franchi que rarement ; la distribution de ses convictions n'est pas en base et demande le rejeu.
2. Les deux moteurs n'ont agi que dans un sens : 66 ventes pour 8 achats au v1, 4 ventes sur 4 au v2. Avant O2 (22/10),
   le v1 n'a pris aucune position ; ses ventes commencent avec le câblage des événements d'OMEGA. Hypothèse à vérifier
   par le rejeu : les directions d'OMEGA, nées d'événements de risque, poussent presque toujours à la baisse (asymétrie
   escalade / désescalade, notée pour O3).
3. Les résultats ne permettent aucune conclusion : 8 et 3 positions, un seul pari (Intel) fait tout le résultat du v1.
4. Air Liquide, perdu par les deux moteurs, est l'actif touché par les fausses indications corrigées le 02/11
   (producteur alternatif, exposition) : lien non établi, à examiner dans le rejeu.

### Rejeu de la période (03/11/2026)

478 scans, 107 actifs, 48 748 évaluations (moteur en vigueur, directions d'OMEGA archivées, sans position ouverte) :

- Décisions : HOLD 41 864, WATCH 6 261, SELL 593, BUY 30 (une décision par scan et par actif : un même pari se répète
  d'un scan à l'autre).
- Conviction lissée : |c| < 0,10 dans 63 % des évaluations, 0,10-0,20 dans 27 %, 0,20-0,30 dans 8,7 %, ≥ 0,30 (seuil)
  dans 1,5 % ; maximum observé 0,38.
- Sens des convictions d'au moins 0,10 : 16 126 à la baisse, 1 817 à la hausse (90 %).
- Sens de la part « tables » (≥ 0,05) : 16 974 à la baisse, 12 960 à la hausse (57 %) ; part « OMEGA » : 12 167 et
  3 951 (75 %).
- Actifs à la plus forte conviction : BTC, ETH, SOL, GOLD, GS, BLK, GOOGL à la baisse à chaque scan de la période
  (100 %), autour de −0,2 en moyenne ; DXY à la hausse les trois quarts du temps.

Lecture : la conviction est comprimée (maximum 0,38 pour un seuil de 0,30), et elle penche à la baisse plus que chacune
de ses deux parts. Un sens constant sur dix jours n'est pas une réaction à l'actualité : c'est un niveau. La couche
structurelle du moteur lit des niveaux contre des neutres fixes (taux réel TIPS contre 1,25 %, ICR et LSI contre 50,
HHI contre 0,25), qui donnent à chaque actif une poussée de signe constant tant que le niveau ne traverse pas son neutre
(GOLD sensible 1,0 aux taux réels : taux au-dessus de 1,25 %, baisse à chaque scan). Hypothèse à confirmer par la
décomposition des contributions.

### Décomposition des contributions (même rejeu, 03/11/2026)

| Composante | Évaluations | Moyenne | < −0,05 | > +0,05 |
|---|---|---|---|---|
| real_rates | 11 950 | −0,280 | 96 % | 4 % |
| omega | 48 556 | −0,168 | 25 % | 8 % |
| news | 1 020 | −0,114 | 38 % | 21 % |
| technical | 7 716 | −0,085 | 56 % | 36 % |
| risk_regime | 43 984 | −0,045 | 48 % | 19 % |
| momentum | 35 960 | −0,033 | 35 % | 20 % |
| logistics | 44 924 | −0,024 | 31 % | 11 % |
| game_theory | 5 658 | −0,004 | 37 % | 44 % |
| real_cost | 44 924 | +0,039 | 17 % | 83 % |
| equity_fragility | 36 266 | +0,047 | 25 % | 64 % |
| geo_exposure | 44 364 | +0,057 | 30 % | 60 % |
| supply_concentration | 102 | +0,550 | 0 % | 100 % |

Par actif : GOLD real_rates −1,00 (saturé), technique −0,50 ; BTC real_rates −0,50, technique −0,43 ; GS OMEGA −0,69 ;
GOOGL OMEGA −0,72, presse −0,38 ; NVDA presse −0,54, real_rates −0,30 ; DXY OMEGA −0,40, real_rates +0,50. Dernières
lectures : taux réel TIPS 10 ans 2,63 %, ICR tension 39, LSI 46, stress z +0,22.

Causes établies :
1. Couche structurelle du v2 (le v1 ne la lit pas) : des niveaux contre des neutres fixes. Taux réel 2,63 % contre
   1,25 % : (1,25 − 2,63) / 1,25 = −1,10, borné à −1 : l'or reçoit −1 à chaque scan, les cryptos −0,5, NVDA −0,3, le
   dollar +0,5. ICR (39) et LSI (46) contre 50, HHI contre 0,25 : signes constants. Ces neutres ne sont pas des mesures
   (règle 3 : aucune constante « par défaut » dans un calcul), et lisent un niveau que le marché connaît déjà.
2. OMEGA : 25 % d'évaluations à la baisse pour 8 % à la hausse ; des actions reçoivent une direction à la baisse
   presque constante (GS −0,69, GOOGL −0,72 en moyenne sur la période). Commune aux deux moteurs (directions servies au
   v1 et au v2). Source à identifier.

### Sources des directions d'OMEGA sur la période (même rejeu)

Directions publiées (« ok ») dans 48 556 évaluations, absentes dans 192. Sens et source principale : baisse par le pays
d'exposition 11 380, hausse par le pays 1 829, hausse par substitution 1 605, baisse par le secteur 665, hausse « autre »
330, hausse par le secteur 148, baisse par substitution 122, hausse par le cours 39. Les actifs les plus souvent à la
baisse sont des actions américaines, par le canal du pays, en couche rapide, sur presque toute la période : BG, DE, ADM,
CEG, CVX (353 scans sur 478, tous « pays »), AMAT et INTC (351 « pays »), AMD et GFS (295) ; ASML par le secteur
(373).

Lecture : la baisse d'OMEGA vient du canal du pays d'exposition (un événement situé dans un pays pèse sur ses actions),
pendant une période où ce canal comptait encore les troubles sociaux et les sanctions placées dans un pays (corrigés le
01/11, addenda 62 et 63). Les événements américains en cause restent à identifier dans la base de l'Oracle. Décision de
l'auteur du 03/11/2026 sur la couche structurelle du v2 : retrait immédiat des niveaux contre neutres fixes (b), puis
retour en écart à leur propre histoire (a).

### Suite

Événements situés aux États-Unis actifs pendant la période (base de l'Oracle). Puis, rejeu du moteur sur l'archive des observations de la période (`replay_v2`, code en vigueur : le facteur de l'Oracle,
absent des lectures d'alors, n'y change rien ; les directions d'OMEGA sont celles archivées) : distribution des
convictions, sens des parts « tables » et « OMEGA », raisons des paris.

## Addendum du 03/11/2026 (73) — Moteur v2.5 : niveaux structurels hors de la conviction (option (b) de l'addendum 72)

### Décision de l'auteur (03/11/2026)

« D'accord pour (b) puis (a) » : retrait immédiat des niveaux structurels lus contre des neutres fixes, puis retour en
écart à leur propre histoire. L'auteur : « cela voudrait dire que le moteur réagit à des taux fixes presque aussi
trompeurs que des données inventées ».

### Correctif

- `engine_v2.structural_levels` : les quatre lectures (taux réel TIPS 10 ans contre 1,25 %, ICR et LSI contre 50, HHI
  contre 0,25), inchangées, publiées à titre d'observation (`structural_observed` de l'évaluation v2).
- `compute_contributions` ne les compte plus (`STRUCTURAL_LEVELS_IN_CONVICTION = False`) : les tables portent sur les
  couches tactique et stratégique (poids renormalisés), et la couche structurelle compte comme inconnue dans l'ignorance
  (taille des positions réduite d'autant).
- `ENGINE_V2_VERSION = 'v2.5'`.

### Tests

2 tests (`Flask/modules/tradebot/tests/test_engine_v25.py`), en échec sur le code déployé (le taux réel entrait dans la
conviction ; aucune observation publiée). 3 tests adaptés : les lectures structurelles sont testées comme observations,
la version est v2.5.

### Effet sur la période du v2.3

Rejeu avec les niveaux retirés (03/11/2026, sur le serveur, avant le déploiement, code en mémoire) : décisions HOLD
41 535, WATCH 6 137, SELL 1 015, BUY 61 (v2.3 : 593 et 30) ; |conviction lissée| ≥ 0,30 dans 1 427 évaluations (2,9 % ;
v2.3 : 1,5 %), maximum 0,60 (v2.3 : 0,38) ; sens des convictions d'au moins 0,10 : 15 312 à la baisse, 2 717 à la hausse
(85 % ; v2.3 : 90 %).

Lecture : le retrait supprime une entrée sans fondement, mais ne corrige presque pas l'asymétrie ; et la renormalisation
des tables sur deux couches élargit l'échelle de la conviction, donc le nombre de paris, dans le même sens. Le biais
restant tient à OMEGA (canal du pays) et aux tables (technique, régime de risque, momentum, presse). Reste à établir s'il
est faux : la période a pu être baissière. Le bulletin d'OMEGA (`tradebot:omega:bulletin`, protocole du 14/10/2026)
note les appréciations et les paris avec et sans OMEGA contre les cours ; à relever.

### Le v1

Le moteur principal ne lit pas ces niveaux dans ses votes (ils n'entrent que dans le dossier du LLM, comme contexte) :
la décision ne change que le v2. La règle « les deux moteurs de la même façon » est respectée par construction.

### Bulletin d'OMEGA (calculé le 01/11/2026 à 03:20, hebdomadaire ; appréciations du 10/10 au 01/11)

Contexte de l'auteur : semaine de baisse attendue depuis le 26/10, moins violente que prévu ; marasme sur le Nasdaq et le
S&P, début de la crise des entreprises de l'IA ; hausse des valeurs refuges, dont Air Liquide.

Appréciations d'OMEGA notées : 118, réussite 47,5 % (p = 0,74), tables du v2 sur les mêmes 47,8 % (90) ; 88 en
attente. Par source : « pays » 15 notées, 53 % (60 en attente) ; source non archivée (« inconnu », appréciations
antérieures à l'archivage de la nature) 76, 46 % ; orientation du marché 21, 48 %. Par domaine : actions 95, 46 % ;
devises 11, 55 % ; matières premières 9, 56 % ; cryptos 3, 33 %. Couche rapide 112, 46 % (non significatif). Paris du
v2 notés : avec OMEGA 27, 48 % ; sans OMEGA 25, 52 %.

Lecture : sur une période qui a bien baissé, l'asymétrie à la baisse ne s'est pas traduite en réussite (47,5 %) ; aucune
preuve d'aptitude d'OMEGA ni des tables, aucune preuve contraire non plus (échantillons faibles, critère du protocole :
environ 62 % sur 60). Le poids de 0,25 d'OMEGA dans la conviction du v2 n'est pas encore gagné. Air Liquide, vendu à
perte par les deux moteurs, a monté comme valeur refuge : le régime de risque du v2 donne la même sensibilité au stress
(−1) à toutes les actions (`RISK_OFF_BETA_BY_CLASS`), valeurs défensives comprises ; table écrite à la main, à remplacer
par une sensibilité mesurée de chaque actif (O3 ou O4).

## Addendum du 03/11/2026 (74) — Traçage du pétrole : la chaîne casse dans OMEGA, pas à la détection

### Question de l'auteur

Annonce d'une nouvelle attaque américaine contre l'Iran, Houthis maîtres de Bab-el-Mandeb, raffineries saoudiennes
réduites, achats américains de diesel russe : « n'importe qui saurait que le prix à la pompe ne va pas diminuer ». Le
système le voit-il, au moment où cela se produit ?

### Traçage (03/11/2026 vers 03:30, heure de Paris)

1. Détection (Oracle, événements mis à jour depuis 3 jours) : « Tensions sécuritaires en Iran » (334 articles,
   confiance 0,85, actif), « Interception de missile Houthi à Riyad » (Arabie saoudite, 64), « Guerre civile au Yémen »,
   « Frappes de missiles des Houthis », « Attaques de navires dans le détroit d'Hormuz » (3 articles, actif). Les
   raffineries saoudiennes et le diesel russe n'apparaissent pas comme événements.
2. OMEGA : Brent force +0,986, WTI +0,921, gaz +0,368 ; toutes les preuves signées vont à la hausse (Brent :
   +0,834 point chaud du Nigéria, +0,152 refus de sanctions contre la Russie ; WTI : +0,769 point chaud de l'Iran,
   +0,152). Sens publié : aucun. Cohérence 0,318 (Brent), 0,331 (WTI), sous le seuil de 0,5.
3. Moteur v2 : OMEGA 0 (sans sens) ; tables −0,03 (exposition géopolitique −0,58, z −1,45 ; momentum −0,14 sur
   −9,27 %) ; HOLD. Moteur principal : WATCH par le LLM (confiance 0,45 et 0,35). Aucune position.

### Causes

1. La cohérence compte l'inconnu comme une contradiction. `propagate` ajoute à l'exposition d'un nœud tous les chemins
   qui l'atteignent, y compris ceux dont le sens est inconnu (liens non signés), qui n'apportent aucune preuve ; la
   cohérence (|somme| / exposition) tombe sous 0,5 sans aucune preuve contraire (Brent : 0,986 de preuves, toutes à la
   hausse, pour une exposition d'environ 3,1). Un sens unanime est effacé. (Point déjà noté pour la suite : l'absence de
   preuve doit compter comme inconnu.)
2. La règle de l'addendum 62 (#184, 01/11/2026) empêche le détroit d'Hormuz de déclencher la chaîne d'Ormuz. Une chaîne
   rédigée n'est déclenchée que par un événement qui partage un pays avec sa cause ; « Hormuz » ne nomme aucun pays, donc
   « Attaques de navires dans le détroit d'Hormuz » ne peut déclencher « Tension militaire détroit Ormuz » → pétrole. La
   règle visait les faux déclenchements par un mot commun (Cuba → Kippour) ; elle bloque le déclenchement le plus direct.
   Défaut introduit par la PR #184.
3. Le point chaud de l'Arabie saoudite n'atteint pas l'offre : une histoire de conflit ne porte un risque d'offre que
   dans un pays en guerre mesurée (règle du 25/10/2026) ; l'interception d'un missile à Riyad n'a, de fait, rien coupé.
   Les raffineries réduites, elles, ne sont pas détectées comme événement.
4. Exposition géopolitique du v2 à −1,45 z pour le Brent, en pleine tension : à examiner (composition du score).

### Lecture

Le postulat n'est pas réfuté par ce cas : les données contiennent l'information, l'Oracle détecte les événements, et
OMEGA rassemble des preuves toutes à la hausse. Deux règles de traduction (dont une introduite le 01/11) les réduisent au
silence, et le Trade-Bot ne reçoit rien.

## Addendum du 03/11/2026 (75) — OMEGA : l'inconnu n'est pas une contradiction ; un détroit est un lieu

### Décision de l'auteur (03/11/2026)

« L'inconnue n'est pas forcément une contradiction. C'est une information (Dempster-Shafer). Oui, tu peux coder les deux
correctifs. »

### Correctifs

1. `omega_directions._judge` : cohérence = |somme| / somme des |preuves signées| ; l'exposition sans sens est publiée
   comme `ignorance` (part de l'exposition), jamais comptée contre le sens. Seule une preuve de sens contraire
   contredit. Le seuil (0,5) et la force minimale (0,15) ne changent pas.
2. `omega_zones.theatres_in` et `omega_graph.event_can_trigger` : un lieu commun qui n'est pas un pays (détroit, mer,
   région précise des théâtres : Hormuz, mer Rouge, Houthis, détroit de Taïwan…) établit l'occurrence de la cause d'une
   chaîne, comme un pays commun. Ni une région large (Moyen-Orient, Europe), ni un mot générique (« Golfe », « Sahel »),
   ni un nom de pays (comparé comme pays). Corrige le défaut introduit par #184 (addendum 62) : les attaques de navires
   dans le détroit d'Hormuz ne pouvaient plus déclencher la chaîne d'Ormuz. Les faux déclenchements visés par #184
   restent refusés (Cuba → embargo de 1973, Colombie → Taïwan).

### Tests

5 tests (`Flask/modules/core/tests/test_omega_ignorance_and_places.py`) ; 3 en échec sur le code déployé (Brent sans
sens malgré +0,986 de preuves unanimes ; Hormuz refusé ; lieux précis non reconnus), 2 garde-fous (une preuve contraire
contredit ; un mot commun ne déclenche rien) qui passent sur les deux codes. Entrées synthétiques.

### Simulation avant le déploiement

Graphe reconstruit en mémoire sur le serveur avec les deux correctifs injectés, toute écriture Redis neutralisée,
directions comparées à celles publiées (03/11/2026 vers 04:45, heure de Paris) :

- Publié (code d'alors) : 5 actifs à la hausse, 7 à la baisse, 95 sans sens. Simulé : 12 à la hausse, 11 à la baisse,
  84 sans sens.
- Brent : hausse, force 1,453, cohérence 1,0, ignorance 0,444 (+0,834 point chaud du Nigéria, +0,467 « Tensions
  sécuritaires en Iran » et 10 histoires fusionnées, +0,152 refus de sanctions contre la Russie). WTI : hausse, 1,388,
  ignorance 0,456. Gaz : hausse, 0,367, ignorance 0,76. Or : sans sens, aucune preuve signée (ignorance 1,0).
- Sens changés (11) : cuivre, maïs, blé, lithium (LIT), terres rares (REMX), uranium (URA), gaz à la hausse ; Nasdaq,
  NVDA, SOXX, TSM à la baisse.
- Avertissement « fraîcheur des sources : list index out of range » : très probablement causé par la simulation (les
  lectures groupées de Redis y rendaient une liste vide) ; la fraîcheur n'y a donc pas écarté les sources périmées, et
  les directions réelles peuvent être un peu moins nombreuses. À vérifier sur les directions publiées après le
  déploiement.

### Non traité ici

L'ignorance publiée n'entre pas encore dans la taille des positions ni dans la force reçue par le v2 ; l'asymétrie
(OMEGA ne lit pas la désescalade), le canal du pays et les sensibilités écrites à la main restent les chantiers du
point 2.

### Premier relevé après le déploiement (directions calculées le 04/11/2026 à 21:30 UTC)

- Directions « intelligence » : 12 à la hausse, 39 à la baisse, 56 sans sens. Brent à la hausse (force 1,218, cohérence
  1,0, ignorance 0,686), dont +0,384 par la chaîne d'Ormuz (« Sanctions américaines liées au pétrole iranien → Tension
  militaire détroit Ormuz → Pétrole Brent »), qui se déclenche dans le système réel. WTI à la hausse (0,769), sur le seul
  point chaud Iran. Gaz et or : aucune preuve signée (ignorance 1,0) ; le gaz, à la hausse dans la simulation, confirme
  la réserve sur la fraîcheur.
- Défaut 1 : les 12 hausses, sauf NTR, reposent sur des points chauds (Nigéria 83, Éthiopie 77, RD Congo 74, Ukraine
  96, Myanmar 82, Niger 66, Iran 77). Leur poids est le niveau du conflit divisé par 100, inscrit comme une variation
  (`omega_graph.hotspot_nodes`, `delta = weight`) : un conflit stable pousse chaque jour de toute sa force, plus que
  l'actualité. Même défaut que les niveaux structurels du v2 (addendum 72) ; remède envisagé : l'écart du niveau à sa
  propre histoire (à faire, après vérification de l'historique de l'indice de conflit).
- Défaut 2 : 33 des 39 baisses ont pour preuve principale un seul événement, « Contestation des résultats électoraux
  par Trump » (30 sans autre preuve). Le canal du pays le diffuse à force égale à tout actif exposé aux États-Unis
  (0,656, multiplié par la fragilité : −1,181 pour Pfizer, Chevron ou Deere, −1,286 pour les indices) : une diffusion
  sans différenciation sectorielle, pas une gerbe de conséquences. L'événement lui-même est faux (addendum 76).
- Equinor : −1,618, ignorance 0, sur « Renforcement militaire à la frontière russe » (Norvège), amplifié par la
  fragilité. À examiner avec le canal du pays.

## Addendum du 04/11/2026 (76) — Oracle : dix articles d'une seule source ne font pas un événement

### Constat

L'événement 8562, « Contestation des résultats électoraux par Trump » (crise politique, États-Unis, confiance 0,7,
structurel, demi-vie 10 jours, créé le 04/11/2026 à 07:05 UTC), portait 33 directions d'OMEGA à la baisse. Ses dix
articles (relevé du serveur du 04/11) :

- une seule source : newrepublic.com, un magazine d'opinion ;
- publiés du 29/10 à 10:00 au 03/11 à 21:05, avant le scrutin ; ingérés d'un bloc le 04/11 entre 06:28:43 et 06:29:29 ;
- mots-clés « election fraud » et « impeachment », trouvés dans des questions, des scénarios et des tribunes (« Trump
  Considers Plot to "Redo" Senate Election if Republican Loses », « The Democrats Think They Have a Choice on
  Impeachment. They Don't. », « Democrats Have an Islamophobia Problem Too ») ;
- la presse du jour disait l'inverse : Trump reconnaît la défaite (« Trump acknowledges Republicans' election defeat
  was due to war with Iran », TASS, 04/11 20:44 ; « Trump will mit Wahlgewinnern kooperieren », Zeit, 04/11 14:34) et a
  déclaré au New York Times accepter les résultats.

### Causes

- Le détecteur comptait les articles, pas les sources : dix articles d'un flux valaient la confiance de dix rédactions
  (`_confidence_from_count`).
- La fenêtre de deux heures porte sur la date d'ingestion : des articles de plusieurs jours, lus d'un bloc, passaient
  pour l'actualité du cycle.
- Le validateur voyait 5 titres sur 10, sans leur source, et aucune règle ne lui faisait rejeter une question, une
  hypothèse ou une tribune ; il a écrit une attribution (« par Trump ») que les titres n'établissaient pas, et sa note
  (0,7) remplaçait la confiance du détecteur.
- Le système de corroboration bayésienne n'est pas sur ce chemin : `bayesian_analyzer` et `corroboration_engine`
  servent le sentiment des articles (traitements par lots de `routes_batch`), pas la détection d'événements. Et
  `CorroborationEngine.compute_similarity` compte une même source comme une ressemblance de plus (poids 0,05), pas comme
  une absence d'indépendance : branché tel quel, il n'aurait pas écarté ces dix articles.

### Correctifs (PR sources indépendantes)

- Une histoire n'est candidate que si au moins deux rédactions distinctes la rapportent (`MIN_SOURCES = 2`). La
  rédaction d'un flux (`outlet`) est son hôte sans sous-domaine technique (france24.com/fr et /en : une rédaction), ou le
  flux lui-même sur une plateforme d'agrégation (feedburner) ; un flux sans adresse ne corrobore rien.
- Confiance de départ selon le nombre de rédactions (0,55 dès 2, 0,65 dès 4, 0,75 dès 6) ; le modèle peut la baisser,
  jamais la relever.
- Un article publié plus de 24 h avant sa lecture n'entre pas dans la détection (`fresh_articles`) ; un article sans
  date de publication est gardé (son retard n'est pas établi). Le comptage de la presse des pays lit toujours tous les
  articles.
- Le validateur lit jusqu'à dix titres, chacun suivi de sa rédaction, et le nombre de rédactions ; il rejette ce qui
  n'est pas un fait rapporté (question, hypothèse, scénario, opinion, projection d'avant l'événement) ; le libellé ne
  dit que ce que les titres établissent.

Effet sur les entrées des deux moteurs du Trade-Bot (par OMEGA) : moins d'événements, de confiance souvent plus basse
(le modèle donnait couramment 0,8 ; six rédactions au moins pour 0,75). Une histoire couverte par un seul flux, la presse
d'un petit pays par exemple, n'est plus détectée : c'est le prix de la règle 8, à revoir si des événements réels
manquent.

### Événement 8562 écarté

Statut `rejected` (et non `resolved`, qui dirait qu'une crise a eu lieu puis s'est close), posé à la main par l'auteur ;
toutes les lectures de l'Oracle filtrent sur `status = 'active'`, les deux moteurs le perdent au même balayage d'OMEGA.
Heure : voir les dates de bascule.

### Tests

`Flask/modules/core/tests/test_event_corroboration.py` : les cinq tests échouent sur l'ancien code (qui reproduit
l'événement du serveur : `('political_crisis', 'États-Unis', 0.7)`) et passent sur le nouveau. Adaptés : deux tests du
cycle de `test_oracle_event_detector.py` reçoivent des articles de deux rédactions (ils vérifient la lecture unique et
l'attente d'un validateur, pas la corroboration) ; `test_llm_routes` attend la confiance plafonnée (0,6 et non 0,82).
Articles, base, Redis et modèle sont des doublures : elles ne prouvent pas le contenu de la base du serveur.

## Addendum du 05/11/2026 (77) — Oracle : la corroboration s'étend sur 24 h, la confiance d'une histoire a un plafond

### Relevé après le déploiement de la #194

- Le nouveau code tourne : au cycle de 00:11 (heure du serveur), 19 histoires d'un seul article, d'une seule rédaction,
  sont écartées (« [EVENT_DETECTOR] … écarté : 1 article(s), 1 source(s) indépendante(s) (minimum 2) »), dont
  conflit / Hormuz, crise politique / Iran, sanctions / Iran ; le modèle valide 6 candidats sur 12.
- L'événement 8562 est `rejected` ; les directions OMEGA calculées à 23:06 UTC n'en citent plus aucune preuve : 12
  baisses (39 avant), 11 hausses, 84 sans sens. Ce calcul précède le déploiement de la #194 : c'est l'effet du seul rejet.
- Les histoires nées sous l'ancienne règle gardent la note du modèle : Soudan 0,9, France 0,9, Israël 0,95, élections
  américaines 0,95. `upsert_event` garde la plus haute confiance tant que l'histoire reçoit des articles.
- Les dates de la base de l'Oracle sont en heure locale du serveur (`oracle_db.upsert_event`) ; la commande de contrôle
  donnée le 05/11 les filtrait comme de l'UTC (une heure de trop, sans conséquence sur le relevé).

### Défauts de la #194 (introduits par la PR de l'addendum 76)

- La corroboration se faisait cycle par cycle : le détecteur ne lit que les articles arrivés depuis son passage
  précédent (45 min). Une histoire établie qui recevait un seul article n'était plus nourrie ; une histoire nouvelle que
  deux rédactions rapportent à une heure d'intervalle n'était jamais vue.
- La confiance plafonnée par les rédactions ne s'appliquait qu'aux nouvelles histoires.

### Correctifs (PR corroboration sur 24 h ; décision de l'auteur du 05/11/2026)

- Une histoire active (mise à jour dans les 72 h de continuité) est nourrie par ses nouveaux articles, même d'une seule
  rédaction ; sa confiance ne monte pas pour autant (0,40 d'une rédaction, la plus haute est gardée).
- Une histoire nouvelle rapportée par une seule rédaction attend 24 h (Redis `event_detector:pending` : rédactions,
  articles et titres datés de leur lecture) ; elle devient candidate dès qu'une deuxième rédaction la rapporte dans la
  fenêtre, avec tous ses articles. Une même rédaction ne se corrobore jamais elle-même. L'attente n'est enregistrée
  qu'avec le curseur : un cycle sans validation relit ses articles. Fenêtre : 24 h, celle de la fraîcheur. Le
  comparateur social prend 6 h de décalage entre presse et réseaux (`LAG_MEDIA_TO_SOCIAL`) ; l'auteur note que la presse
  RSS de dix ou douze fuseaux horaires corrobore plus lentement que les réseaux.
- `upsert_event` prend un plafond (`max_confidence`) ; le détecteur passe 0,75, à la création comme à la mise à jour :
  les histoires de l'ancienne règle redescendent à 0,75 au premier article qui les nourrit. Les événements des capteurs
  (radio, rayonnement), sans plafond, gardent leur plus haute lecture.

Effet sur les deux moteurs du Trade-Bot (par OMEGA) : plus d'histoires que sous la #194 seule, des histoires établies
plafonnées à 0,75.

### Tests

`test_event_corroboration.py` : 5 nouveaux tests, dont 4 en échec sur le code de la #194 (histoire affamée : `(0.6, 0)`
au lieu de `(0.6, 1)` ; deux rédactions à une heure d'intervalle : aucun événement ; `corroborate` absent ; ancienne
histoire à 0,9 au lieu de 0,75) et 1 garde-fou (capteurs : la plus haute lecture reste). Doublures (articles, base,
Redis, modèle) : elles ne prouvent pas le contenu du serveur.

### Non traité ici : la temporalité d'une histoire

L'auteur (05/11/2026) : une histoire établie traverse des phases (apparition, confirmation, inflation et contagion,
climax, résorption, conséquences), mesurables par les volumes d'articles et par les écarts types des items
relationnels. Les éléments existent en partie (rédactions et articles datés par l'attente, `event_signals` datés,
continuité de 72 h) ; la mesure des phases est un chantier à part.

## Addendum du 05/11/2026 (78) — ACLED refusé au serveur : reprise datée ; candidats du détecteur

### Relevés du serveur (05/11/2026, nuit)

- Premier cycle de la #195 : histoires isolées « en attente de corroboration », histoires actives nourries (Iran,
  Ukraine, Russie), anciennes histoires redescendues à 0,75 (France 0,9, Israël et élections américaines 0,95) ; deux
  histoires corroborées en deux cycles (Serbie, sanctions contre la Turquie, 0,55). Au cycle de 02:45, exactement 20
  candidats : le plafond.
- Indice de conflit (calculé le 04/11 à 03:50 UTC) : `acled.status = stale`, 0 pays téléchargé, 76 pays sur valeur
  reprise. HDX répond aux téléchargements du serveur `202`, corps vide, `x-amzn-waf-action: challenge` (contrôle
  anti-robot d'AWS) ; les métadonnées passent (200). Depuis le poste de développement, le même lien redirige vers le
  fichier (11 Mo, publié le 04/11). Derniers fichiers du cache disque : 02/11, 05:03. On ne contourne pas ce contrôle
  (règle des sources qui refusent l'accès automatisé, comme EUR-Lex).
- Validation des cycles de 02:15 et 02:45 par gemini-3.1-flash-lite, le modèle de secours. Mesure de l'invite
  (`llm_routes.estimate_tokens`) : 5 candidats à dix titres suivis de leur rédaction, environ 3 300 jetons ; quatre lots,
  13 200 jetons, au-delà du budget local de Gemma (80 % de 16 000 par minute) : le dernier lot partait sur le secours,
  plafonné à 150 appels par jour pour tous les petits appels. Défaut introduit par la #194 (dix titres au lieu de cinq).

### Défauts

- L'indice reprenait la valeur de la veille sans limite d'âge, sous un `computed_at` du jour (règle 1 : une valeur
  ancienne non datée) ; le graphe n'en savait rien (seul l'âge de l'indice était contrôlé, 3 jours).
- Le connecteur ignorait au-delà de 24 h son cache disque, de vraies données ACLED datées, et échouait.

### Correctifs (PR reprise datée)

- Connecteur ACLED : téléchargement refusé → cache disque quel que soit son âge, avec la date du téléchargement
  (`data_as_of`) ; sans cache, l'échec remonte.
- Indice : chaque pays porte `data_as_of` (la date de ses données, celle de la valeur reprise quand ACLED manque) ;
  `sources.acled` dit `cache` et liste les pays servis par le cache, avec la date la plus ancienne.
- Points chauds : données de plus de 45 jours, ou valeur reprise sans date, aucun nœud (`outdated`).
- Détecteur : 40 candidats par cycle (20 auparavant), lots de 10, 1 000 jetons de réponse, 35 s entre deux lots (deux
  lots par minute au plus, sous le budget de Gemma) ; nombre d'histoires laissées hors des candidats journalisé.

Effet sur les deux moteurs du Trade-Bot (par OMEGA) : au premier calcul après le déploiement, les 76 valeurs reprises
sans date ne font plus de point chaud tant que l'indice n'a pas été recalculé ; au recalcul suivant (tâche
quotidienne), les pays servis par le cache du 02/11 en refont, datés. Puis plus d'histoires validées par cycle.

### Tests

`test_conflict_data_age.py` : 3 tests, en échec sur l'ancien code (`File is not a zip file` ; `KeyError: 'data_as_of'` ;
deux points chauds sur des reprises sans date ou de 65 jours) et passants sur le nouveau. Adaptés sans en changer
l'objet : la priorité des candidats se vérifie à plafond atteint (`limit=20` explicite, deux tests), les lots de 10
sur 12 candidats avec une pause, `max_tokens` 1 000, le champ `outdated` du bilan des points chauds. Doublures : elles
ne prouvent pas l'état du serveur.

### Accès aux données ACLED (essais du 05/11/2026)

- HDX HAPI (`/api/v2/coordination-context/conflict-events`, identifiant d'application : nom et adresse en base64) :
  répond au serveur, couverture mondiale (Iran, Russie, États-Unis, France compris), données jusqu'à octobre 2026,
  morts et manifestations par mois. Un pays détaillé par région dépasse 10 000 lignes (Nigéria) : pagination requise.
- UCDP (jeton opérationnel) : GED 26.1 jusqu'à 2025, une version « candidate » par mois en 2026 (26.0.7 juillet,
  26.0.8 août, 26.0.9 septembre ; 26.0.10 absente le 05/11) ; couverture mondiale de la violence organisée.
- Suite : le connecteur ACLED lira HAPI (PR suivante), et les points chauds deviendront des écarts à la normale.

## Addendum du 05/11/2026 (79) — Points chauds : l'escalade pousse, pas le niveau ; ACLED par HDX HAPI

### Constat (relevé du 04/11/2026, directions OMEGA de 21:30 UTC)

Onze hausses de matières premières sur douze tirées de points chauds : Nigéria 83, Éthiopie 77, RD Congo 74, Ukraine 96,
Myanmar 82, Niger 66, Iran 77. Le poids d'un point chaud était son niveau divisé par 100, inscrit comme une variation
(`hotspot_nodes` : `delta = weight`) : un conflit stable poussait chaque jour de toute sa force (Nigéria : +0,834 au
Brent), plus que l'actualité (+0,384 par la chaîne d'Ormuz). Même défaut que les niveaux structurels du v2 (addendum 72).

### Décision de l'auteur (05/11/2026)

Seule l'escalade pousse : l'écart du niveau à sa propre histoire. L'auteur demandait de voir d'abord ce que proposent les
modules existants (« sécurité et gouvernance ») :

- `ConflictDetector` (onglet « Incidents RSS ») : morts mentionnés par la presse, total mondial, par expressions
  régulières, plafond de 2 000 par article, dédoublonnage sur les 8 premiers mots du titre. Une estimation de presse, pas
  une mesure par pays ; un même bilan repris par plusieurs rédactions sous des titres différents s'additionne. Réservé à
  une tendance hebdomadaire par pays (chantier à part : histoires distinctes, volume de presse du pays, poussée
  médiatique du Politico-Meter, comparaison à ACLED avant tout branchement).
- UCDP (jeton opérationnel) : GED 26.1 jusqu'à 2025, une version « candidate » par mois en 2026 (26.0.7 à 26.0.9 le
  05/11 : septembre au plus récent) ; violence organisée, couverture mondiale. Gardé pour un contrôle croisé.
- ACLED par HDX HAPI : séries mensuelles par pays jusqu'à octobre 2026, couverture mondiale, morts et manifestations ;
  répond au serveur (essai du 05/11). Retenu.

### Correctifs (PR escalade)

- `conflict_index.escalation` : morts du mois de référence contre les 24 mois précédents du même pays, en écarts-types
  robustes (`robust_z`, la fonction de l'agitation) ; un mois sans ligne dans une série publiée est un zéro mesuré
  (règle déjà appliquée aux 12 mois de la violence meurtrière) ; série trop courte : `None`. Publiée par pays
  (`escalation` : z, mois, morts, médiane de référence), reprise datée avec le reste quand ACLED manque.
- `omega_graph.hotspot_nodes` : `value` reste le niveau (un état, avec `territory_war`) ; `delta` = z / 3 borné à ±1
  quand |z| >= 2, 0 sinon ou sans mesure. Une désescalade pousse à l'inverse. Le libellé porte l'écart.
- `acled_hapi_connector` : `GET /api/v2/coordination-context/conflict-events` par pays (ISO-3, table
  `ACLED_ISO3`), pagination par 10 000 lignes (le Nigéria les dépasse), chaque mois sommé au niveau administratif le
  plus agrégé qu'il publie, morts non renseignés comptés à part (`fatalities_missing`). Identifiant d'application dans
  `HDX_HAPI_APP_IDENTIFIER` (posé par l'auteur dans `.env`) ; sans lui, les fichiers HDX seuls. Quand HAPI échoue pour
  un pays, les fichiers HDX (et leur cache daté) le servent ; l'indice dit qui a servi chaque pays (`served_by`,
  `sources.acled.provider`, `fallback`).

Conséquences, à relever après le déploiement : les matières premières que les points chauds poussaient perdent cette
poussée tant que leur conflit est stable (Brent, WTI, cacao, café, cuivre, maïs, blé, lithium, terres rares, uranium au
relevé du 04/11). Les deux moteurs du Trade-Bot sont touchés de la même façon (par OMEGA).

### Exception de la défense (décision de l'auteur du 05/11/2026)

La demande de défense reste soutenue par le niveau des guerres, même stables (décision du 22/10 : un conflit actif
accroît la demande de défense). L'auteur : une guerre installée finit par produire sa propre temporalité (l'Ukraine
depuis quatre ans). `conflict_demand_wiring` ajoute, pour chaque point chaud, un nœud de fond « niveau » relié à la seule
défense, sans lieu : il n'atteint ni les marchés du pays, ni les corridors, ni les matières premières. Le point chaud
lui-même (son escalade) reste relié à la défense ; les deux sont du même fond, une seule preuve par sens.

### Non traité ici : guerres d'attrition et guerres de position

Pensée de l'auteur (05/11/2026), par analogie avec P = U × I : l'intensité (I) serait l'attrition, les bilans humains et
matériels ; la puissance (P), la durée du conflit, qui use les esprits et oblige à réorganiser les flux marchands et
humains. La distinction entre guerre d'attrition et guerre de position passerait par ces deux grandeurs. Les éléments
existent en partie (morts mensuels sur 24 mois et plus, ancienneté du conflit UCDP, flux des corridors) ; la mesure est
un chantier à part, voisin de la temporalité des histoires (addendum 77).

L'auteur précise (05/11/2026) : la puissance n'est pas un bloc projeté d'un coup, mais un vecteur constant, une pression
plus ou moins appuyée sur toute la durée du conflit, qui agrège les tensions et fait émerger les éléments perturbateurs
menant au climax ou à la fin du cycle. Ce qui ne se mesure pas (coups stratégiques, déséquilibres soudains non anticipés
d'un des joueurs) relève du traitement de l'inconnu comme une information (Dempster-Shafer, fusion de l'Oracle), superposé
à un équilibre de Nash qui formule ce que l'on sait de l'évolution du conflit, ou des moyens de défense nécessaires pour
y parer, s'y préparer ou l'alimenter. Le module de théorie des jeux (scénarios Ormuz, mer Rouge, Taïwan) en serait le
lieu.

### Tests

`test_conflict_escalation.py` : 9 tests, en échec sur le code de la PR de l'addendum 78 (pas de mesure d'escalade ;
`delta` 0,83 quel que soit l'écart ; Brent « up » sur un Nigéria stable ; pas de connecteur HAPI) et passants sur le
nouveau. Adaptés : quatre tests de `test_omega_hotspots.py` donnent une escalade mesurée à leurs pays (un seul fond pour
trente guerres, guerre menée à l'étranger, défense) : leur objet est la propagation, pas la règle du niveau ; un
cinquième attend le lien du niveau vers la défense. Un dixième test (exception de la défense) échoue sans l'exception
(aucun sens pour la défense) et passe avec. Doublures : elles ne prouvent pas les séries réelles.

## Addendum du 05/11/2026 (80) — Indice de conflit : mois complet, toutes les lignes, débit de HAPI

### Relevés du serveur (05/11/2026, après le déploiement de la #197 et un recalcul de l'indice)

- `sources.acled` : fournisseur HDX HAPI, 76 pays, 44 servis en tout ou partie par les fichiers HDX (cache du 1er ou du
  2 novembre). Journal : `HAPI 429 : {"error":"Too Many Requests"}` pour chacun ; ni tâche tuée ni beat en cause. Les
  lignes `[HDX] … téléchargement impossible` des huit pays prioritaires (Palestine, Ukraine, Soudan, Myanmar, RD Congo,
  Éthiopie, Yémen, Syrie) viennent du préchargement du module « sécurité et gouvernance » ; elles visent les fichiers
  HDX (contrôle anti-robot), pas HAPI.
- Escalades : Yémen z = 30,3 (3 412 morts en octobre, médiane 198,5 ; 817 en août, 3 312 en septembre : réelle) ;
  Liban -2,18 (4 contre 39,5, par HAPI) ; Myanmar -2,51, Mali -2,22, Nigéria -1,39, Haïti -1,88.
- Fichier national ACLED du Nigéria publié le 4 novembre (couverture jusqu'au 30 octobre, téléchargé depuis le poste de
  développement) : octobre 1 048 morts. Cache du 2 novembre et HAPI du 5 : 702. HAPI servait le fichier global
  `political-violence-events-and-fatalities_as-of-2026-10-30.xlsx` (intégré le 05/11 à 01:14). Octobre était partiel ;
  la fin de période publiée par HAPI pour octobre est le 31, la fin du mois, pas la couverture.
- Lignes brutes de HAPI (Ukraine, septembre) : deux lignes de niveau administratif 1 à 0 mort et 137 de niveau 2 à 3 909.
  Les niveaux ne s'emboîtent pas.

### Défauts de la #197

- Mois partiel lu comme complet : Myanmar et Mali poussaient à l'inverse (fausses désescalades, règle 8), d'environ
  -0,8, depuis le recalcul de l'indice.
- `monthly_totals` ne gardait que le niveau administratif le plus agrégé : l'Ukraine aurait eu 0 mort au prochain
  calcul servi par HAPI. Le test de la #197 vérifiait un cas inventé (deux niveaux qui se répètent), jamais confronté
  aux lignes réelles (règle 2) : il est remplacé par le cas ukrainien relevé.
- Trois requêtes HAPI à la fois, aucune nouvelle tentative après un 429.

### Correctifs (PR complétude)

- Un mois ne sert à l'escalade que si la version de ses données (date « as-of » du fichier servi par HAPI, lue dans les
  métadonnées de la ressource ; à défaut, date du téléchargement) suit sa fin d'au moins 7 jours ; sinon le dernier mois
  complet sert (septembre au 05/11). L'escalade publie `data_version`.
- `monthly_totals` : somme de toutes les lignes du mois.
- HAPI : une requête à la fois, une seconde au moins entre deux, jusqu'à trois nouvelles tentatives après un 429
  (`Retry-After`, sinon 5, 10, 20 s).

Effet sur les deux moteurs du Trade-Bot (par OMEGA), au premier calcul de l'indice qui suit le déploiement : plus de
fausses désescalades (Myanmar, Mali) ; l'escalade du Yémen reste (septembre déjà à 3 312 morts).

### Proposition de l'auteur, différée : la moyenne lissée du mois en cours

L'auteur propose une moyenne lissée sur les jours disponibles du dernier mois, pour ne pas manquer trop longtemps une
bascule (aggravation ou détente), que la collecte suivante confirmera ou infirmera. Elle demande le nombre de jours
couverts, que HAPI ne publie pas (fin de période = fin du mois ; la date « as-of » du fichier global ne donne pas la
couverture : au 30 octobre, le Nigéria était à environ deux tiers de son mois). Étape proposée : publier à titre
d'information l'estimation du mois partiel ramenée au mois entier, la comparer chaque semaine au chiffre final, et ne la
faire pousser, avec ses bornes (règle 7), qu'une fois le décalage entre version et couverture mesuré.

### Tests

`test_conflict_escalation.py` : 4 tests en échec sur le code de la #197 (`assert 0 == 3909` pour l'Ukraine ;
`HAPI 429` sans nouvelle tentative ; pas de version des données ; octobre partiel retenu) et passants sur le nouveau.
Doublures : elles ne prouvent pas les séries réelles.

## Addendum du 05/11/2026 (81) — Après la #198 : relevés ; désescalade sur deux mois ; le pétrole sans canal

### Relevés du serveur (05/11/2026, soir)

- Tâche de l'indice lancée vers 22:20 (CET), reçue par le worker à 22:52, réussie en 248 s (`acled: ok`) : une demi-heure
  d'attente en file (saturation des workers, chantier noté).
- Indice calculé à 21:52 UTC : 76 pays par HAPI, aucun repli, aucun échec ; escalades sur septembre, version des données
  2026-10-30. Yémen z = 29,37 (3 312 morts, médiane 198,5) ; Mali +2,08 (483 contre 323) ; Iran +1,73 ; Myanmar -1,83 ;
  Burkina Faso -1,94 (30 contre 338,5) ; Haïti -1,81. Ukraine : violence meurtrière 95,5.
- L'indice précédent (20:17 UTC, code de la #197) portait l'Ukraine à 0,0 de violence meurtrière, servie par HAPI : le
  défaut du niveau administratif (addendum 80) a frappé de 20:17 à 21:52 UTC (risque pays de l'Investo-Meter ; le
  plancher UCDP de 60 gardait le point chaud).
- Directions OMEGA calculées à 21:51 UTC, avec l'indice de 20:17 : 2 hausses, 13 baisses, 92 sans sens. REMX à la baisse
  par « Point chaud : Myanmar, écart -2,5 σ » (-1,507) : la fausse désescalade d'octobre partiel (addendum 80) a atteint
  les directions. Brent, WTI, gaz, or, blé, maïs, cuivre : aucune preuve signée.

### Décision de l'auteur (05/11/2026) : la désescalade sur deux mois

Une désescalade ne pousse que si elle tient deux mois complets de suite ; une escalade pousse dès le premier mois. La
sous-déclaration ne peut que faire baisser les chiffres (Burkina Faso, blackout médiatique ; ACLED complète après
coup), et l'accalmie d'un cessez-le-feu n'est pas, sans autre élément, un apaisement (auteur). `escalation` publie
`z_previous` (le mois d'avant, sur sa propre référence) ; `hotspot_push` exige `z_previous <= -2` pour une désescalade.

### Constats à traiter (non corrigés ici)

- Le pétrole n'a aucun canal depuis la mer Rouge. L'escalade du Yémen atteint, par le corridor Chine → Europe (route
  Malacca, Suez), le gallium, le terbium et le dysprosium, mais pas le brut : les corridors ne mènent qu'aux matériaux
  stratégiques (`omega_knowledge.PRODUCERS`), et la table des détroits du LSI (`CHOKEPOINTS` : Hormuz 21 Mb/j, Suez
  9 Mb/j) n'est pas lue par OMEGA. La chaîne Houthis / Bab-el-Mandeb → pétrole, attendue par l'auteur, s'arrête là.
- Défense : l'escalade du Yémen pousse la défense à la baisse par le coût du terbium (-0,794, corridor), plus fort que
  la demande d'un conflit (+0,5) ; aucune direction (cohérence 0,12). Le canal des intrants l'emporte sur celui de la
  demande, à arbitrer.
- Le chemin « Chine → Europe → gallium (AMERICAS · ASIAPAC · EU27) » touche des actifs américains par un corridor dont
  la destination est l'Europe : à vérifier.

### Tests

`test_conflict_escalation.py` : 3 tests en échec sur le code de la #198 (désescalade d'un seul mois : -0,8 au lieu de 0,
deux fois ; `KeyError: 'z_previous'`) et passants sur le nouveau. Adapté : le cas -2,4 du test de la poussée porte un
mois précédent en désescalade.

## Addendum du 05/11/2026 (82) — OMEGA : le pétrole relié aux détroits ; la défense comptée par la demande

### Décisions de l'auteur (05/11/2026)

- Câbler le pétrole aux détroits (constat de l'addendum 81 : aucun chemin de la mer Rouge au brut).
- Défense : suivre la recommandation, un conflit ne compte pour ce secteur que par la demande qu'il crée. L'auteur
  rejette le « gonflement » empirique de l'indice de conflit (risque de faux positifs) ; il note que les goulots de
  production des armes et de leurs matières sont une contrainte structurelle, et qu'un conflit au début de son cycle
  (Yémen) n'a pas encore créé les besoins d'un conflit installé (Ukraine, Iran) : chantier de la temporalité.
- Gallium et actifs américains : vérifier d'abord si un lien réel existe (intérêts américains dans ces échanges,
  capitaux, sous-traitance, paiement en dollars et extraterritorialité). Vérification du code : aucun de ces liens
  n'est modélisé ; le graphe n'a qu'un nœud par matériau, partagé par toutes les régions (AMERICAS, ASIAPAC, EU27) : une
  route coupée tend le marché mondial du matériau (effet de prix), sans lien établi pour les actifs américains. Canal
  des intérêts et du dollar : piste à part.

### Correctifs (PR détroits et défense)

- `omega_graph.oil_chokepoint_wiring` : nœud `flux_petrole_brut` (« Pétrole brut (détroits) ») et liens
  `chokepoint_oil` (+) depuis chaque conflit (`conflict_escalation`, points chauds compris) d'une zone qui borde un
  détroit au débit de brut connu (`CHOKEPOINTS` du LSI) ; poids = débit du détroit rapporté au plus grand (Ormuz 1,0 ;
  Malacca 0,76 ; Suez 0,43 ; Bosphore 0,14 et Panama 0,05, sous la force minimale d'un chemin). Les troubles sociaux, les
  élections et les crises politiques n'y passent pas. Brent et WTI lisent ce nœud (`_ASSET_MATERIALS`).
- `omega_directions._defence_path` : pour le secteur de la défense, un chemin parti d'un conflit ne compte que s'il est
  le lien direct de la demande (conflit → défense) ; ceux qui passent par les intrants (corridor → terbium → défense)
  sont écartés.

Effet attendu sur les deux moteurs du Trade-Bot (par OMEGA), au balayage qui suit le déploiement : le Brent et le WTI à
la hausse par l'escalade du Yémen (0,43, couche lente : point chaud), et par toute histoire de conflit dans le Golfe
(poids 1,0) ou en mer Rouge ; la défense à la hausse par l'escalade du Yémen.

### Tests

`test_oil_chokepoints_and_defence.py` : 4 tests, en échec sur le code de la #199 (Brent sans sens ; histoire d'Ormuz
sans effet ; fonction absente ; défense sans sens) et passants sur le nouveau. Doublures : elles ne prouvent pas les
directions réelles.

## Addendum du 06/11/2026 (83) — OMEGA : les matériaux par région ; les acteurs par leur rôle ; les indices sans secteur

### Relevé (directions OMEGA du 05/11/2026, 23:37 UTC)

Le Nasdaq à -1,519 par le gallium : escalade du Yémen → corridor Chine → Europe (route de Suez) → gallium (nœud unique,
partagé par AMERICAS, ASIAPAC et EU27) → secteur des semi-conducteurs (`sector: semi`, du registre du serveur) → Nasdaq,
à pleine force. La route dessert l'Europe ; un indice n'est pas son secteur.

### Décisions de l'auteur (06/11/2026)

1. Un nœud par région et par matériau : effet direct sur la région de destination ; effets indirects sur les autres
   régions par le prix mondial (concurrence à l'achat d'une matière qui se raréfie, guerres de prix, droits de douane),
   coefficient 0,5 (classe C, proposé et accepté).
2. Les actions reliées à leurs matériaux par la table des acteurs, selon leur rôle.
3. Les indices sans canal sectoriel ni matériau tant que leurs pondérations ne sont pas sourcées (ou tirées du taux
   d'exposition des actifs de chaque ticker de l'Investo-Meter, piste notée).

### Données existantes reprises (règle « on utilise d'abord ce qui existe »)

- `fluxStrategiques/materials/region_scores.py` (`REGION_SCORES`) : 14 matériaux × UE-27, Chine, États-Unis, Japon,
  monde, avec la dépendance aux importations `trade_dep` (USGS 2024, EU CRM Act 2023, AIE 2024). Gallium : UE-27 97,
  États-Unis 92.
- `fluxStrategiques/materials/actors_criticality.py` (`ACTORS_CRITICALITY`) : 28 matériaux, sociétés avec pays, rôle
  (producer, refiner, transformer, end_user) et ticker yFinance.

### Correctifs (PR matériaux régionaux)

- `omega_graph.corridor_wiring` : pour un matériau qui a un score de la région de destination du corridor (EU27 →
  UE-27 ; AMERICAS → États-Unis), nœud `appro_{région}_{flux}` (« GALLIUM — UE-27 (approvisionnement) », valeur absente)
  et deux liens signés (+) : corridor → région (`regional_supply`, part de production × dépendance : Chine → Europe,
  gallium 0,80 × 0,97 = 0,78) ; région → matériau mondial (`regional_price`, `GLOBAL_PRICE_COEF` 0,5). Sans score
  régional (graphite, lithium, tungstène...) ou pour l'Asie-Pacifique (pas de score exact de la région), le lien
  mondial reste (`corridor_supply`, part de production).
- `omega_directions.compute_directions` :
  - un indice (`equity_index`) ne lit plus le nœud secteur ;
  - une action d'un secteur consommateur lit directement les matériaux du secteur (liens `feeds`, même poids) :
    l'approvisionnement de sa région (pays d'exposition dans l'UE-27 ou aux États-Unis) et le prix mondial. Sans cette
    lecture, la région intercalée portait le chemin route → secteur à quatre sauts, au-delà de `MAX_HOPS` (3) ;
  - les sociétés de la table des acteurs : utilisateur final et transformateur, coût (-1) par l'approvisionnement de
    leur région et le prix mondial ; producteur et raffineur, producteur alternatif (1 - 2c) par le prix mondial, sauf
    si le chemin passe par une route dont leur pays est l'origine, ou par le risque de leur propre pays : sens
    indéterminé, absent (règle 8) ;
  - la défense garde le filtre de l'addendum 82 sur ces lectures directes (aucun chemin parti d'un conflit).
- Pays de production (`_PRODUCTION_COUNTRY`) : la table des acteurs donne le pays du siège. AXT Inc. (« US »,
  raffineur de gallium) produit en Chine par sa filiale Beijing Tongmei Xtal, sous licence d'exportation de Pékin
  (communiqués d'AXT des 05/07 et 20/09/2023) : la première version de cette PR en faisait un producteur alternatif à la
  hausse sur une route coupée depuis la Chine (défaut trouvé le 06/11 en vérifiant le contexte des contrôles chinois,
  corrigé avant ouverture de la PR).
- Membres de l'UE-27 (`_EU27`) : liste des traités ; la zone euro et ses ancrages (`_EU_COUNTRIES`, pour les taux) n'est
  pas l'Union.

Effet attendu sur les deux moteurs du Trade-Bot (par OMEGA), au balayage qui suit le déploiement : le Nasdaq et les
autres indices ne reçoivent plus les chocs de matériaux par leur secteur ; une route vers l'Europe frappe les actions
européennes consommatrices directement, les américaines à moitié par le prix mondial ; les producteurs suivis hors de
l'origine coupée (MP Materials, Lynas...) montent par substitution s'ils sont dans le registre.

### Limites connues

- Seul TSM, parmi les actifs statiques du Trade-Bot (`TRACKED_ASSETS`), figure dans la table des acteurs ; le registre
  du serveur peut en contenir d'autres (non vérifié depuis la session).
- Les pondérations sectorielles des indices restent à sourcer ; jusque-là, un indice ne reçoit les chocs de matériaux
  que par ses pays d'exposition.
- Les autres sociétés de la table n'ont pas été vérifiées une à une (siège ou usines) ; seul AXT est corrigé.
- Contexte signalé par l'auteur (06/11/2026), vérifié dans la presse : la Chine a interdit en décembre 2024 les
  exportations de gallium, de germanium et d'antimoine vers les États-Unis, en réponse aux restrictions américaines sur
  ses semi-conducteurs ; elle a suspendu cette interdiction en novembre 2025 (après la rencontre Trump-Xi) jusqu'au
  27 novembre 2026, le régime mondial de licences de 2023 restant en vigueur (Reuters, repris par Fastmarkets,
  Compound Semiconductor). Une restriction qui vise une région touche l'approvisionnement de cette région, non le
  matériau mondial : canal des contrôles à l'exportation, et échéance datée du 27/11 (rendez-vous sans direction),
  chantier à part. Aujourd'hui, une telle histoire de l'Oracle n'atteint que le matériau mondial, par le pays
  producteur.
- Le coût d'un intrant pour une société (-1) est un signe structurel, pas une part de ses coûts : la table des acteurs
  ne la donne pas.

### Tests

`test_regional_materials.py` : 7 tests ; 4 en échec sur l'ancien code (lien régional absent ; Nasdaq « down » ;
rapport Europe / États-Unis de 1,0 au lieu de 0,5 ; Vestas sans sens), 1 en échec sur la première version de la PR
(AXT « up »), 2 de non-régression (lien mondial sans score
régional ; filtre de la défense), passants sur les deux. `test_omega_o2_wiring.py` : deux tests adaptés, la route
Chine → Europe aboutissant à l'approvisionnement de l'UE-27 (poids 0,78) et le secteur lu par l'action. Tables réelles
du dépôt ; graphe et événement en doublures : ils ne prouvent pas les directions du serveur.

### Relevé après déploiement (directions OMEGA du 06/11/2026, 02:21:04 UTC ; indice de conflit de 02:26:12 UTC)

- Nasdaq : `down`, -1,068, une seule preuve, « Pays US : Contestation des résultats électoraux », comme le S&P 500
  (-1,068). Avant (00:47 UTC) : -2,595, dont -1,52 par le gallium. Le chemin du gallium a disparu.
- Brent et WTI : `up`, 0,817 (inchangés : 0,430 par le point chaud du Yémen, 0,387 par l'histoire du Yémen).
- REMX : `up`, 0,268, producteur alternatif du dysprosium par le prix mondial (route Chine → Europe → UE-27 → mondial).
  Question ouverte : un fonds de terres rares qui détient des producteurs chinois n'échappe pas au filtre du pays de
  production, qui ne s'applique qu'aux sociétés de la table des acteurs (composition du fonds non vérifiée).
- GD et LMT : sans sens (cohérence 0,158) : -0,981 par la contestation électorale américaine contre +0,50 (point chaud
  du Pakistan) et +0,45 (histoire du Yémen) par la demande de défense.
- Indice de conflit : HAPI, statut ok, aucun repli ; `z_previous` présent pour tous les pays (addendum 81) ; mois mesuré
  2026-09 (version des données du 30/10). Escalades : Yémen z 29,37 (mois précédent 7,22), Mali 2,08 ; aucune baisse
  sous -2 (Burkina Faso -1,94, Myanmar -1,83, Haïti -1,81).
- Sens de l'ensemble : 39 baisses, 6 hausses, 62 sans sens.

## Addendum du 06/11/2026 (84) — OMEGA : le canal des contrôles à l'exportation

### Contexte et décision de l'auteur (06/11/2026)

La Chine a interdit en décembre 2024 les exportations de gallium, de germanium et d'antimoine vers les États-Unis, en
réponse aux restrictions américaines sur ses semi-conducteurs ; elle a suspendu cette interdiction le 09/11/2025, après la
rencontre Trump-Xi, jusqu'au 27/11/2026 ; le régime chinois de licences de 2023 reste en vigueur (Reuters, repris par
Fastmarkets et Compound Semiconductor). Décision : un canal des contrôles à l'exportation, et l'échéance du 27/11 comme
rendez-vous daté, sans direction.

### Constats sur l'ancien code

- Une histoire « La Chine rétablit l'interdiction d'exporter du gallium vers les États-Unis » (`sanctions_pressure`,
  lieu : Chine) n'atteignait aucun matériau : le lien événement → matériau (7D) exige un risque d'offre, qu'une sanction
  ne porte pas hors d'un pays en guerre mesurée.
- Libellée « contre les États-Unis », elle aurait monté le WTI (aucune histoire de ce type relevée) : la règle des sanctions de l'énergie (addendum 62) voit dans
  les États-Unis un producteur de pétrole ; un contrôle à l'exportation de gallium ne coupe pas le pétrole américain.

### Correctifs (PR contrôles à l'exportation)

- `omega_zones.is_export_control`, `export_targets` : destinations lues après le mot d'exportation (« vers », « à
  destination de », « to », « towards ») ou après « contre », « visant » ; l'UE (« UE », « Union européenne ») vaut EU,
  « Europe » non ; « l'Occident » ne nomme rien.
- `omega_graph.export_control_wiring` : histoire `sanctions_pressure` qui parle d'exportations, nomme un matériau
  suivi par son nom (`EXPORT_MATERIAL_NAMES`, français et anglais ; pas les chaînes d'usage d'`omega_aliases`, ni
  « terres rares ») et une destination, placée dans un pays producteur (part ≥ 10 %) → nœud d'approvisionnement de
  chaque région visée (`export_control`, part × dépendance : gallium chinois vers les États-Unis 0,80 × 0,92 = 0,74 ;
  régions des scores : UE-27, États-Unis, Japon), puis prix mondial (0,5) ; destination sans score régional → matériau
  mondial (part × 0,5). L'histoire porte ses émetteurs (`export_issuers`) : leurs producteurs ne sont pas des
  alternatives.
- 7C : un contrôle à l'exportation d'un matériau n'est plus relié aux marchés de l'énergie.
- `EXPORT_CONTROL_RENDEZVOUS` : rendez-vous du 27/11/2026 (gallium, germanium, antimoine ; Chine → États-Unis), nœud
  sans poids et rendez-vous publiés avec ceux des actes de l'UE ; les dossiers des actifs qui consomment ou produisent ces
  matériaux (déclarés, de leur secteur, de leur rôle) les affichent, sans direction.
- `_supply_region` : le Japon rejoint l'UE-27 et les États-Unis (scores régionaux du Japon).

### Limites connues

- Les titres d'histoire en d'autres langues que le français et l'anglais ne sont pas lus.
- Un lieu d'histoire nommé par sa capitale (« Pékin ») ne nomme pas de pays (`countries_named`) : l'émetteur n'est alors
  pas établi, et l'histoire reste sans lien.
- Le raccord dans `build_omega_graph` (appel et exclusion de l'énergie en 7C) n'est pas couvert par un test de bout en
  bout ; les fonctions le sont.
- Effet sur les deux moteurs du Trade-Bot (par OMEGA) : aucun tant qu'aucune histoire de ce type n'est active ; le
  rendez-vous n'a pas de direction.

### Tests

`test_export_controls.py` : 6 tests ; 5 en échec sur l'ancien code (destinations non lues ; lien absent ; Qualcomm sans
sens ; contrôle confondu avec une sanction de l'énergie ; rendez-vous absent), 1 de non-régression de la règle 8 (pas de
destination, émetteur non producteur, « terres rares » : aucun lien). Tables réelles ; histoires et graphe en
doublures : ils ne prouvent pas les directions du serveur.

## Addendum du 06/11/2026 (85) — Étude d'événements : la défense américaine face aux crises politiques (protocole)

Protocole fixé et publié AVANT tout résultat (commit de ce texte et de `Flask/modules/archive/event_study.py`). Les
résultats seront ajoutés sous ce protocole, sans le modifier.

### Question

Relevé des directions OMEGA du 06/11/2026 (02:21 UTC) : GD et LMT sans sens, la contestation électorale américaine
(-0,98) annulant la demande de défense (+0,95). Remarque de l'auteur : une crise politique est toujours minorante, mais
les contrats de défense restent valides ; c'est leur durée qui devient incertaine. Question : la défense est-elle
moins frappée que le marché par les crises politiques américaines ? Si oui, quelle part de la crise passe de la preuve
négative à l'ignorance, pour la défense ?

### Événements (liste validée par l'auteur le 06/11/2026, dates confirmées par lui)

- Crises (estimation), séance 0 : 14/11/1995, 18/12/1995 (fermetures) ; 21/12/1998 (impeachment Clinton) ; 08/11/2000
  (élection contestée) ; 08/08/2011 (dégradation S&P) ; 01/10/2013 (fermeture) ; 24/12/2018 (fermeture ; séance
  troublée par d'autres causes) ; 19/12/2019 (impeachment) ; 04/11/2020 (élection 2020) ; 06/01/2021 (Capitole) ;
  13/01/2021 (second impeachment) ; 02/08/2023 (dégradation Fitch) ; 04/10/2023 (destitution du président de la
  Chambre) ; 01/10/2025 (fermeture) ; 02/02/2026 (fermeture partielle, Défense comprise).
- Témoin, mesuré à part : mi-mandats à gouvernement divisé, 08/11/2006, 03/11/2010, 07/11/2018.
- Cas présent, mesuré, jamais estimé : 04/11/2026.
- Comptabilité simple (sans rendement) : fermetures courtes (20-22/01/2018, 09/02/2018) ; fermeture de la seule
  Sécurité intérieure (14/02-30/04/2026), écartée par l'auteur (intérieur et extérieur s'y mêlent : armée engagée contre
  le narcotrafic). Remarque de l'auteur : des fermetures courtes de fréquence croissante sont un signal faible de
  rupture ; leur compte par année est publié (`lapses_per_year`) pour le chantier de la fragilité sociale, sans entrer
  dans la règle.

### Mesure et règle

- Séance 0 : première séance au jour du choc ou après ; base : dernière clôture avant la séance 0 ; fenêtres de 1, 5
  et 20 séances. Marché : S&P 500 (^GSPC). Défense : ITA quand l'archive en a une clôture à la base, sinon la moyenne
  de LMT et NOC ; contrôle : LMT et NOC sur toute la période. Source : `series_archive`, `prices:yfinance`.
- Placebo : écart défense moins marché sur 5 séances, pour toutes les séances à plus de 20 séances de tout événement.
- Règle : si le marché baisse sur 5 séances dans la majorité des crises, et si l'écart médian défense moins marché
  dépasse le 75e centile du placebo, f = 1 - médiane(défense) / médiane(marché), bornée à [0, 1], publiée avec son
  intervalle (bootstrap des crises, 2 000 tirages, graine 20261106, 5e et 95e centiles) ; sinon, aucun changement.
- Usage prévu, sous décision datée (il touche les deux moteurs du Trade-Bot) : la part f de la masse d'une crise
  politique passe à l'ignorance pour le secteur de la défense, dans OMEGA ; le Trade-Bot la reçoit par ses directions.
  L'étude est consignée dans l'Archiviste comme précédent, lu par le dossier, jamais comme seconde preuve chiffrée.

### Contexte noté par l'auteur (06/11/2026)

Le vice-président Vance impute la défaite des mi-mandats à « la guerre en Iran » (vidéo diffusée en boucle, confirmée
par l'auteur ; rapportée par CBS) : les États-Unis seraient un pays en guerre extérieure, point c de l'auteur (une crise
politique n'a pas la même ampleur dans un pays en guerre). Non établi par une donnée du système : UCDP, chantier
suivant.

### Commande (serveur)

`cd /var/www/geopol && set -a && . ./.env && set +a && .venv/bin/python3 -m Flask.modules.archive.event_study`

### Tests

`Flask/modules/archive/tests/test_event_study.py` : 8 tests sur séries synthétiques (fenêtres, choix ITA ou LMT+NOC,
règle satisfaite, écart ordinaire, marché sans baisse, groupes non estimés, séries absentes, liste du protocole).
Module nouveau : aucun ancien comportement à faire échouer. Doublures : elles prouvent le calcul, pas le résultat.

### Résultats (relevé du serveur, 06/11/2026 vers 05:30 UTC, après le déploiement de la #202)

Le protocole ci-dessus est inchangé. Sortie de `python -m Flask.modules.archive.event_study` (archive `series_archive`,
aucune série en erreur ; défense : LMT+NOC pour 1995-2000, ITA ensuite) :

- Décision : **aucun changement**. Raison : « le marché ne baisse pas dans la majorité des crises ». Le S&P 500 baisse
  sur 5 séances dans 4 crises sur 15 (médiane +1,34 %) ; défense médiane +1,11 % ; écart médian +0,69, sous le 75e
  centile du placebo (1,58 ; 10 541 séances). f n'est pas calculé.
- Le marché monte après 9 crises sur 15 à 1 séance, 11 sur 15 à 5 séances, 10 sur 15 à 20 séances. Un marché monte
  d'ordinaire un peu plus d'une semaine sur deux : 11 sur 15 n'en diffère pas significativement. Les données disent
  « pas d'effet mesurable », pas « effet positif ».
- Baisses nettes à 5 séances : élection Bush-Gore (2000, -2,94 %), dégradation Fitch (2023, -2,38 %), fermeture de 2013
  (-1,55 %) ; à 1 séance, aussi la dégradation S&P (2011, -2,24 %). Les crises qui touchent la dette, donc les taux,
  dominent : observation faite après coup, sur 3 ou 4 événements, et non un test.
- Témoin (mi-mandats à gouvernement divisé, 5 séances) : marché +0,99 / défense +2,84 (2006) ; +2,11 / +0,07 (2010) ;
  -1,96 / -3,25 (2018) : aucun profil commun.
- Cas présent (04/11/2026) : aucune mesure, la séance du 5 novembre n'étant pas encore dans l'archive au moment du
  calcul. À relancer après le 4 décembre 2026 (20 séances).
- Fermetures par année (comptabilité simple) : 1995 : 2 ; 2013 : 1 ; 2018 : 3 ; 2025 : 1 ; 2026 : 2.

Remarques :
- Facteur de confusion : la défense perd 7,2 % sur 5 séances après l'impeachment de Bill Clinton (vote du 19/12/1998),
  à la fin de l'opération Desert Fox (frappes sur l'Irak, 16-19/12/1998). L'auteur note que la procédure avait l'allure
  d'une manœuvre politique, survenue « au bon moment », et que la situation géopolitique actuelle ressemble à celle qui
  l'a précédée.
- Placebo : 10 541 séances, plus que 1995-2026 : l'historique de LMT et NOC dans l'archive remonte avant la fusion de
  Lockheed Martin (1995). Sans incidence sur les crises, toutes postérieures.

### Décisions de l'auteur (06/11/2026)

1. Défense : la décision du protocole s'applique, aucun changement dans OMEGA ; GD et LMT restent sans sens tant que
   l'histoire électorale est active.
2. La règle d'OMEGA qui fait peser chaque crise politique à -1 sur toutes les actions de son pays (classe C) n'est pas
   soutenue par cette étude pour les États-Unis ; elle n'est pas corrigée sur ces mêmes données (ce serait ajuster la
   règle après avoir vu le résultat). Un nouveau protocole, écrit avant tout calcul, sur d'autres pays et d'autres
   blocs : Europe, Japon, Royaume-Uni, pays émergents, Chine, Kazakhstan (État souverain, membre de l'Union économique
   eurasiatique et de l'OTSC). Il mesure une matrice (crise dans X → marché de X, de son bloc, des autres blocs), les
   élections d'un bloc d'influence pesant sur les autres (mondialisation, remarque de l'auteur). Événements proposés par
   pays, sourcés, validés par l'auteur avant tout calcul ; regroupés par phase des cycles de Turchin quand elle est datée
   et sourcée (`archiviste_v4/periods.py` ne date une phase actuelle que pour les États-Unis), et par une classification
   des régimes mesurée année par année (V-Dem ou Polity, connecteur à rechercher dans le système avant d'en proposer un).
   Indices manquants dans l'univers de l'archive des prix : Bovespa, BIST 100, Afrique du Sud, Mexique, Taïwan, KASE,
   MOEX, et les valeurs de défense européennes et japonaises.
3. Protocole d'observation du « canard boiteux » (jusqu'à l'installation du nouveau Congrès, le 3 janvier 2027 en
   principe) : à écrire avant les faits ; il note notamment si un engagement militaire suit un revers politique
   intérieur.

## Addendum du 06/11/2026 (86) — Page d'accueil : le compteur « Pays couverts »

Relevé de l'auteur : la page d'accueil affichait « 239 Pays couverts ». `/api/system-stats` comptait toutes les entrées
des avis aux voyageurs (`travel:advisories:latest`), territoires compris (Porto Rico, Guam, Hong Kong...), et écrivait
161, chiffre fixe, quand la clé manquait ou était illisible (règle 6 : une façade non branchée affichait une valeur
plausible). Correctif : `core.routes.countries_covered` compte les États membres (193) et observateurs (2) de l'ONU
présents dans les avis (`relations.un_names`) ; sans avis lisible, le compteur est absent (« — »). Aucune entrée du
Trade-Bot touchée. Test : `test_system_stats_countries.py`, 2 tests en échec sur l'ancien code. Contrôle sur le
serveur : `curl -s localhost:5000/api/system-stats` (champ `countries`), après expiration du cache de 5 minutes.

### Révision (06/11/2026, après déploiement de la #202)

Relevé de l'auteur après déploiement : la page affichait toujours 239. La page d'accueil lit d'abord l'instantané Celery
(`/api/snapshot/homepage`, `snapshot_tasks._get_system_stats`), qui recomptait de son côté (`len()` des avis, 161 par
défaut) ; le correctif de la #202 ne touchait que `/api/system-stats`, la voie de secours (défaut de cette session : les
autres lecteurs de la clé n'avaient pas été cherchés). Décision de l'auteur : s'aligner sur la page démographique, qui
compte les entrées des avis sous le libellé « Territoires » (décision déjà tranchée). Correctif : un seul calcul
(`core.routes.territories_covered`, États et territoires des avis ; absent sans avis lisible) pour l'API et l'instantané,
sous le libellé « Pays et territoires » (formule de l'ONU et de l'ISO 3166 : « territoires sans identité juridique »,
proposé, serait inexact, ces territoires ayant un statut ; c'est la souveraineté qui leur manque) ; versions des
fichiers de traduction et de `homepage.js` relevées ; infobulle : la définition de l'auteur, « pays et zones
d'identité juridique propre, sans souveraineté (territoires) », trop longue pour la tuile, pour que les navigateurs ne gardent pas l'ancien libellé. Le
compte d'États de la #202 (`countries_covered`) est retiré. Tests : `test_system_stats_countries.py`, 3 tests, en échec
sur le code de la #202 (fonction absente ; instantané ; libellé « Pays couverts »). Déployé le 06/11/2026 à 07:10 CET (06:10 UTC, heure donnée par l'auteur ; #203, aucune entrée du Trade-Bot).

## Addendum du 06/11/2026 (87) — La carte du système

### Décision de l'auteur (06/11/2026)

Faire passer en priorité une carte des routes, des clés, des tables et des modules, pour utiliser l'existant au lieu
d'ajouter des couches (règle « Outils et code existants »). Constats de la session : scores régionaux et table des
acteurs trouvés en fouillant, `DEPENDENCY_CHAINS` signalé par l'auteur, instantané Celery de la page d'accueil manqué
(correctif de la #202 dans l'API de secours seulement), cycles de Turchin rappelés par l'auteur. Cadrage validé : carte
générée depuis le code, test de contrat d'abord indulgent.

### Réalisation

- `Flask/lib/system_map.py` : analyse statique du dépôt (13 s). Routes HTTP (1 498), clés Redis avec écrivains,
  lecteurs et TTL (397, dont les motifs construits, marqués « partiel » ; 105 sans écrivain trouvé), tables SQL avec
  leur création, leurs colonnes ajoutées par migration et leurs lecteurs (145), tables de référence statiques des
  modules qui citent leurs sources (325), connecteurs avec hôtes et variables d'environnement (118), tâches Celery
  (232) et planification (`beat_schedule`).
- `Flask/lib/CARTE_DU_SYSTEME.md` (lisible) et `Flask/lib/system_map.json` (versionnée, base de la dérive), générées par
  `python -m Flask.lib.system_map --write`. `/docs/` est exclu du dépôt (`.gitignore`) : la carte vit à côté de son
  générateur.
- Recherche : `python -m Flask.lib.system_map --find "mots"`, en français ou en anglais (un vocabulaire bilingue
  restreint, sans chaînes d'usage) ; au moins la moitié des mots doit se retrouver, sinon la réponse est « rien ».
  Essais : « dépendance importations région » → `REGION_SCORES` ; « acteurs matériaux rôle » → `ACTORS_CRITICALITY` ;
  « usages applications matériaux » → `DEPENDENCY_CHAINS` ; « cycles Turchin » → `CYCLES` ; « États membres ONU » →
  `MEMBERS` ; « composition fonds ETF holdings » → rien (le système n'a pas la composition des fonds, cas de REMX).
- État réel des clés : `python -m Flask.lib.system_map --server` (lecture seule : présence, type, TTL, nombre de clés
  d'un motif, plafonné à 500).

### Limites connues

- Un nom construit à l'exécution hors f-string, une clé passée par une variable non constante, une requête SQL
  assemblée en morceaux échappent à l'analyse : d'où une partie des 105 clés « sans écrivain ».
- Les tables de référence sont repérées par leur forme (constante d'au moins 5 éléments dans un module qui cite ses
  sources) : quelques constantes de configuration y entrent, et une table sans source déclarée n'y est pas.
- Le test de contrat ne fait pas encore échouer la CI : il signale la dérive par un avertissement.

### Tests

`Flask/modules/core/tests/test_system_map.py` : 9 tests sur le dépôt lui-même (cas réels de la session, recherche en
français, réponse « rien », dérive signalée), et l'état du serveur sur une doublure de Redis. Module nouveau : aucun
ancien comportement à faire échouer.

### Révision (06/11/2026, soir) : l'état du serveur et les angles morts de l'analyse

Relevé du serveur après déploiement de la #204 (`--server`, lecture seule) : 325 clés fixes de la carte, 239 présentes,
86 absentes ; 75 motifs, dont 28 sans aucune clé ; 108 clés « sans écrivain », dont 49 absentes du serveur et 59
présentes. Ces 59 clés présentes prouvaient des angles morts de l'analyse (défaut de la première version) :

- constante d'un autre module en attribut (`svc._redis_write(ci.REDIS_KEY, ...)` : `investo:conflict_index`) ;
- fonction d'aide au nom inconnu (`_rs(f"wgi:scores:{code}", ...)`, `sink(KEY_STATUS, ...)`) ;
- clé en argument nommé (`redis_key='ts:fng_market'`) ;
- boucle sur une liste rangée dans une variable (`groups = [('flux:macro:fred:carry_rates', ...)]`) ;
- clé renvoyée par une fonction (`equity_history_key()`), gabarit `.format()` (`llm:usage:{day}`), gabarit de
  dictionnaire (`'maslow:{country}:pyramid'`), motif de lecture couvert par un motif écrit (`flux:risk:*`).

Correctif : extraction des clés par l'arbre syntaxique (et non plus par expressions régulières), avec résolution des
constantes importées, des variables de la portée de la fonction (une première version à la portée du fichier faisait de
`rag_indexer.py` un écrivain des clés qu'il ne fait que lire : défaut corrigé avant publication), des fonctions qui
renvoient une clé et des gabarits ; écartés : espaces de noms XML des flux (`georss:point`), préfixes de messages
(`assistant:`), sources SQLite du catalogue, nom de source de l'archive des prix. Sur les 59 clés présentes du relevé, 2
restent sans écrivain : `osome:watermark:last_analyzed` (ancien suivi OSoME, lu une fois pour la migration, plus écrit
depuis le 04/10/2026 : à juste titre) et `investo:user:*:*`, désormais couverte par ses motifs écrits.

Clés lues sans écrivain dans le dépôt après correctif (26) : lectures de clés mortes (façades qui reçoivent
toujours « rien », règle 6), écrites par un autre service, ou formes que l'analyse ne lit pas encore ; aucune n'est
corrigée ici, chacune est à examiner avant d'y toucher : `ais:passages:density`, `akshare_hist:*`, `article:published_time`, `comtrade:bilateral:*:*`, `comtrade_batch:*:*`, `economic:snapshot`, `geo:*`, `gt:*`, `ia:reports:latest_meta`, `lock:ia_report:*:*`, `map:maritime:passages`, `market:tickers:latest`, `news:*`, `osome:watermark:last_analyzed`, `prices:yfinance`, `quote:*`, `rss:feeds:count`, `rss:latest_articles`, `satellite:*`, `sec:death:stats`, `spark:*:*`, `tradebot:quota:*`, `wb_prod:*:*`, `wb_prod_batch:*:*`, `wb_wgi:*:all`, `yf:*:*:*`.

Tests : `test_system_map.py`, 20 tests, dont 10 en échec sur la première version de la carte (formes d'écriture
manquées, motifs couverts, portée des variables, espaces de noms XML).


## Addendum du 06/11/2026 (88) — Protocole d'observation du « canard boiteux » (écrit avant les faits)

Protocole fixé le 06/11/2026 vers 21:20 UTC, AVANT les faits qu'il observe (décision de l'auteur, addendum 85, point
3). Les relevés s'ajoutent sous ce texte, sans le modifier.

### Période et question

Du 04/11/2026 (lendemain des élections de mi-mandat) à l'installation du nouveau Congrès (3 janvier 2027 en principe,
20e amendement, sauf date fixée par une loi). Le Congrès sortant siège en session de fin de mandat ; le président reste
en fonction ; le gouvernement divisé commence en janvier. Question : l'Oracle détecte-t-il les actes de la période
(complétude) sans en inventer (justesse, règle 8) ?

### Actes de référence et leurs sources officielles

1. Vetos présidentiels, et leur renversement éventuel : liste des vetos du Sénat (senate.gov) et congress.gov.
2. Décrets présidentiels (executive orders) : Federal Register (federalregister.gov).
3. Financement de l'État fédéral : fin de la résolution budgétaire temporaire le 11/12/2026 ; toute fermeture (OMB,
   congress.gov).
4. Plafond de la dette : votes et annonces du Trésor (treasury.gov).
5. Engagements militaires extérieurs annoncés : communiqués du département de la Défense (defense.gov), rapports au
   Congrès au titre de la War Powers Resolution (congress.gov).
6. Contestation des résultats : certifications des États et recours en justice (responsables électoraux des États).

La liste des actes de la semaine est établie depuis ces sources, à chaque relevé, avant de lire les histoires de
l'Oracle.

### Mesures

- Complétude : part des actes de référence qu'une histoire de l'Oracle couvre dans les 48 heures (même nature d'acte,
  date à ±2 jours, États-Unis nommés).
- Justesse : part des histoires de l'Oracle sur les États-Unis (types `political_crisis`, `conflict_escalation`,
  `sanctions_pressure`, `diplomatic_crisis`) qui correspondent à un fait établi par les sources ci-dessus ou par au
  moins deux rédactions ; chaque histoire non établie est listée (fausse indication).
- Observation (hypothèse de l'auteur, n = 1, sans test statistique) : un revers politique intérieur suivi, dans les
  30 jours, d'un engagement militaire extérieur annoncé. Précédent noté : impeachment de Bill Clinton (vote du
  19/12/1998) et opération Desert Fox (16-19/12/1998). Le relevé note les dates, sans conclure à une causalité.

### Calendrier des relevés

13/11, 20/11, 27/11 (aussi : échéance chinoise des exportations de gallium, germanium et antimoine), 04/12 (aussi :
relancer l'étude d'événements, addendum 85), 11/12 (fin du financement), 18/12, 26/12, 03/01/2027 (bilan).

### Commande du relevé (serveur, lecture seule)

```bash
cd /var/www/geopol && .venv/bin/python3 - <<'EOF'
import sqlite3
from Flask.oracle.oracle_db import DB_PATH
c = sqlite3.connect(DB_PATH)
q = ("SELECT id, type, label, location, round(confidence, 2), status, article_count, created_at FROM events "
     "WHERE created_at >= ? AND (location LIKE '%tats-Unis%' OR location LIKE '%United States%' OR "
     "location LIKE '%Washington%' OR label LIKE '%tats-Unis%' OR label LIKE '%américain%' OR label LIKE '%Trump%' "
     "OR label LIKE '%Congrès%' OR label LIKE '%Pentagone%' OR label LIKE '%Maison Blanche%') ORDER BY created_at")
for row in c.execute(q, ('2026-11-04',)):
    print(row)
EOF
```

### Règles

- Aucune règle d'OMEGA ni du Trade-Bot n'est changée pendant la période à partir de ces relevés ; les décisions
  viennent après le bilan, datées, et touchent les deux moteurs.
- Le relevé note aussi les histoires de l'Oracle écartées (une seule rédaction, confiance plafonnée) quand elles portent
  sur un acte de référence : une absence due au seuil de corroboration n'est pas un oubli.

## Addendum du 06/11/2026 (89) — Théorie des jeux : les alliances et leurs engagements

### Décisions de l'auteur (06/11/2026)

- UCDP dans la théorie des jeux : un onglet par conflit détecté dans la page « Théorie des jeux » existante (ergonomie à
  revoir), plafond de 15 onglets par défaut, réglable selon les besoins du service ; tableau des belligérants, colonne
  des alliances, conditions de chaque conflit écrites à la main.
- Liste des engagements validée par l'auteur le 06/11/2026, à verser dans `Flask/lib/blocs.py` (la table des blocs
  prévoyait d'y accueillir l'OTAN « quand un module en aura besoin »).
- Soutien matériel documenté (obus nord-coréens de 152 mm, drones iraniens, armes occidentales à l'Ukraine) : une
  colonne à part des traités ; le parseur RSS propose des candidats, une ligne n'entre qu'avec au moins deux rédactions et
  de préférence une source primaire, validée par l'auteur (à venir).
- Qualifications revendiquées (« cobelligérance » de la France ou de l'Allemagne selon la diplomatie russe) : un champ
  distinct, jamais confondu avec la belligérance établie (à venir).

### Versé

Treize engagements, de trois natures (`ENGAGEMENTS`) :

- défense mutuelle (clause d'assistance, conditionnelle ; « déclenchée » seulement par un acte établi) : OTAN (art. 5,
  borné par l'art. 6), UE (art. 42.7 TUE, depuis le 01/12/2009), OTSC (art. 4 ; Arménie : participation gelée depuis
  février 2024), Russie-Corée du Nord (art. 4, en vigueur le 04/12/2024), États-Unis-Japon (art. V), États-Unis-
  Philippines (art. IV), États-Unis-Corée du Sud (art. III), ANZUS (art. IV ; obligations envers la Nouvelle-Zélande
  suspendues depuis 1986, non relu), AES (art. 6 : agression extérieure et rébellion ; unanimité), CCG (accord de 2000) ;
- force commune : Bouclier de la Péninsule (CCG ; création datée 1982, 1984 ou 1986 selon les sources, laissée sans
  date) ;
- coopération sans clause : NORDEFCO, coalition RSII (renseignement, 2015 ; éteinte, la Syrie en sort le 08/12/2024).

Appartenances datées (`SEED_MEMBERS`) : OTAN 32 (relu sur nato.int le 06/11/2026 ; jours d'adhésion repris de mémoire et
non relus un à un, ce que la source de chaque ligne dit), OTSC 6, traités bilatéraux, AES 3, CCG 6, NORDEFCO 5, RSII 4.
Codes des blocs choisis hors des codes ISO 3166-1 (`NATO`, `CSTO`, `AES`, `GCC`...) : la validation des pays d'édition
des flux refuse un bloc là où l'on attend un pays. Le Politico-Meter ne lit le bloc que des personnalités dont le
« pays » est un bloc (`EU`) : inchangé.

### Non vérifié

- Les jours d'adhésion de chaque membre de l'OTAN et de l'OTSC (années et élargissements relus, jours de mémoire).
- Le texte exact de la clause du CCG ; l'article 6 de l'AES dans sa version française signée ; la suspension ANZUS de
  1986 ; la confédération de l'AES (2024).

### Tests

`Flask/modules/game_theory/tests/test_alliances.py` : 6 tests (aucun code de bloc n'est un code pays ; appartenances
datées ; nature, condition et source de chaque engagement ; engagements d'un pays à une date ; une alliance n'est pas
une belligérance ; l'UE à 27 inchangée). Données nouvelles : aucun ancien comportement à faire échouer.
`test_blocs_politico.py` : une assertion adaptée, qui supposait l'UE seule versée (`blocs_of('DE') == ['EU']`) ;
l'appartenance datée à l'UE reste vérifiée.

### Conflits armés : belligérants et guerres extérieures

`Flask/modules/game_theory/conflicts.py`, tâche quotidienne `refresh_game_theory_conflicts` (04:47 UTC, file `data`),
clé `game_theory:conflicts:latest`, route `/economic/api/macro/quant/game-theory/conflicts`, panneau en tête de
l'onglet « Théorie des jeux » du Quant Lab. Affichage seul : aucune entrée de scénario, d'Oracle ni du Trade-Bot ne
change (pas de date de bascule).

Essais sur les sources réelles (06/11/2026), qui ont changé la conception :

- Les événements « candidate » sont publiés un fichier par mois, qui ne couvre que son mois : v26.0.9, 1 984 événements
  de septembre 2026 sur 2 014 (27 d'août, corrections tardives). Lire la dernière version seule aurait réduit l'année à
  un mois. Tous les mois de l'année sont lus (26.0.1 à 26.0.9 répondent ; 26.0.10 : 404) et dédoublonnés par
  identifiant d'événement ; un mois manquant est dit.
- Le résolveur de pays par le nom (`omega_zones.countries_in`) ne reconnaît pas le Tchad, la Centrafrique, les Émirats,
  l'Ouganda, la Tanzanie, le Cambodge, etc. Les colonnes de codes Gleditsch-Ward ne suivent pas l'ordre des noms (codes
  triés, noms alphabétiques) : un appariement par position aurait attribué de faux pays. Le nom de chaque code est
  établi par intersection sur toutes les lignes de l'ACD 26.1 : 163 codes sur 166 ; 31, 51, 80 (Bahamas, Jamaïque,
  Belize, toujours ensemble à Haïti) par la numérotation publiée. Concordance avec `conflict_index.GW_TO_ISO2` sur ses
  73 codes (test). Cette table n'a pas été étendue : elle nourrit les planchers de belligérance de l'indice de conflit,
  entrée du Trade-Bot.
- Dans les événements, `gwnob` est vide quand le camp B compte plusieurs gouvernements (Iran contre Israël et les
  États-Unis) : les parties sont résolues par leur nom UCDP exact, les lieux par code (`gwno_loc`, `country_id`).
- Guerre extérieure : majorité des événements localisés de l'année hors du territoire de l'État (part publiée), sinon
  lieu de l'ACD. Russie-Ukraine : 2 250 événements en Ukraine, 92 en Russie ; la Russie est hors de son territoire à
  96 %, l'Ukraine à 4 % (non). Une partie secondaire (ACD 2025) est jugée sur 2025 : lui appliquer les événements de
  2026 l'aurait datée à tort.
- Conflits provisoires de l'UCDP (`XXX475` : 2 126 morts au Nigeria, aucune partie codée) : pas d'onglet, listés à part.

Résultat de l'essai : 45 conflits au-dessus du seuil, 15 onglets (Russie-Ukraine 63 727 morts de janvier à septembre ;
Yémen ; Israël au Sud-Liban ; Iran contre Israël et les États-Unis, 3 813 morts, événements en Iran 85, Émirats 10,
Koweït 8...), 124 lignes de guerre extérieure.

Constats signalés à l'auteur :
- La liste des parties secondaires est longue : l'UCDP compte comme parties secondaires les États qui fournissent des
  troupes engagées au combat, dont 39 contributeurs de la MINUSCA (Centrafrique, 2025). Fidèle à la source ; le
  libellé dit « troupes en soutien d'un camp ».
- La coalition RSII, « éteinte », s'affichait encore comme engagement de la Russie, de l'Iran et de l'Irak (statut ⚠) :
  leurs appartenances n'ont pas de date de fin.

Décisions de l'auteur (06/11/2026, sur captures) : RSII retirée de l'affichage, gardée dans la table de référence
(`shown: False`) ; parties secondaires gardées, car elles montrent les « mouvances », les évolutions d'alliances ;
noms traduits. Les noms de pays sont ceux des fiches « Conseils aux voyageurs » du ministère des Affaires étrangères
(`advisory_geo_ext.FR_NAME_TO_ISO2`, table existante, couvre tous les États de l'UCDP sauf la France), plus « France »
et « Israël » (la fiche commune « Israël/Palestine » désigne deux codes) ; les noms abrégés par l'UCDP (« DR Congo »,
« Yemen ») sont reconnus sans leur parenthèse ; les enjeux (« Government », « Islamic State », « Southern Lebanon »...)
par une liste relevée dans les données, un terme absent reste en anglais. Trois tests (traduction, libellé des
parties, RSII retirée) échouent sur b0c7d89 et passent ensuite.

Tests : `test_conflicts.py`, 10 tests (parties par leur nom UCDP ; traduction ; concordance des codes ; dernière année de l'ACD et
lieu codé ; un événement compté une fois sur deux fichiers mensuels, mort absent compté à part ; guerre extérieure à
la majorité, partie secondaire jugée sur l'année de l'ACD, rien d'établi sans événement pour un pays du lieu ; seuil,
plafond, alliances sans belligérance, conflit provisoire écarté ; source en échec ; plafond réglable ; tous les mois
lus et un mois manquant dit). Doublures : elles prouvent la logique, pas les conflits du serveur. Contrôle sur le
serveur, après la première exécution :

    redis-cli --raw GET game_theory:conflicts:latest | python3 -c "import json,sys; t=sys.stdin.read().strip(); \
      t or sys.exit('clé absente : la tâche n a pas encore tourné'); d=json.loads(t); \
      print(d['sources'], d['eligible'], d['alliances_origin']); [print(c['id'], c.get('name_fr')) for c in d['conflicts']]"

(Commande corrigée le 07/11/2026 : la première version plantait sur une clé absente, `JSONDecodeError`, au lieu de le
dire ; relevé par l'auteur avant la première exécution de la tâche.)

Non vérifié : la tâche Celery et la lecture des blocs en base (DATABASE_URL) n'ont pas tourné hors du serveur ; le
rendu a été contrôlé sur une page d'essai alimentée par les données réelles du 06/11, pas dans l'application.

## Addendum du 07/11/2026 (90) — Un worker propre pour le Trade-Bot

### Constat (relevés de l'auteur sur le serveur, 07/11/2026 vers 00:25 UTC)

- File `data` : 26 messages en attente, dont des tâches périodiques en double (`fetch_water`, `fft_spectrum_scan`,
  `precompute_sectors`, `compute_facteur_z`, `compute_pattern_concordance`, `record_causal_snapshot`,
  `fetch_space_weather`) : le worker ne tient pas le rythme. Parmi elles, `geopol.tradebot.mark_to_market` et
  `geopol.tradebot.v2_manage_positions`.
- `data-worker@serveur` : 2 processus, tous deux occupés par `precompute_flux_risk` (horaire, jusqu'à 20 min,
  démarrée à 00:13 UTC pour un passage prévu à 00:00) et `refresh_local_conflicts` (toutes les 30 min, jusqu'à 25 min,
  démarrée à 00:18 UTC).
- Les tâches à l'heure du Trade-Bot ne réessaient pas (`max_retries=0`) et `mark_to_market`, `periodic_scan` expirent au
  bout de 30 min d'attente.

Une commande de ma part a d'abord semblé montrer 95 `mark_to_market` et 84 `v2_manage_positions` jetées en 48 h. Elle
était fausse : elle comptait toute ligne du journal contenant « expired », or le résultat des tâches du Trade-Bot
contient une clé `'expired'` (ordres en attente expirés, `pending_orders.py`) ; elle comptait des exécutions réussies.
Aucun abandon n'est donc établi. Commandes correctes :

    journalctl --since "48 hours ago" | grep "Discarding revoked task" | grep -oE "geopol\.tradebot\.[a-z_0-9]+" | sort | uniq -c
    journalctl --since "6 hours ago" | grep -E "Sending due task .*mark_to_market|mark_to_market\[[^]]+\] (received|succeeded)" | tail -15

### Décision de l'auteur (07/11/2026)

« Le trade-bot devant tourner sans retry, pour appliquer ses stratégies, je propose de le basculer vers un worker
propre. » Le worker `data` n'est pas modifié (concurrence, `max-tasks-per-child`) : à mesurer après la bascule.

### Changement

- File `tradebot` pour les neuf tâches à l'heure des deux moteurs : `periodic_scan`, `build_trigger_context`,
  `record_recommendation`, `validate_outcomes`, `daily_snapshot`, `mark_to_market`, `calibrate_confidence`,
  `v2_decide`, `v2_manage_positions` (routes et options du planificateur, qui l'emportent sur les routes).
  `compute_inertia` et `omega_bulletin`, lectures lourdes de l'archive, restent sur `slow`.
- Service `geopol-tradebot-worker` : copie de `geopol-data-worker` (même utilisateur, même `.env`, même profil
  `CELERY_WORKER_TYPE`, donc mêmes modules chargés), file `tradebot`, nom `tradebot-worker@%h`.
- La tâche des conflits UCDP (addendum 89) passe sur `slow` : téléchargement d'environ 15 Mo par jour, à ne pas ajouter
  à `data`.

Ce qui ne change pas : le code des deux moteurs, leurs entrées, leurs modules. Ce qui change : le moment où leurs
tâches s'exécutent. Les entrées qu'ils lisent (OMEGA, cours, indices) restent calculées sur leurs files ; leur
fraîcheur ne change pas avec cette bascule.

### Ordre de déploiement

Le service d'abord, le code ensuite : dans l'ordre inverse, les tâches partiraient vers une file que personne ne lit
et expireraient.

### Date de bascule

07/11/2026 à 01:10:46 UTC (02:10:46 CET, dossier `20261107-021046` des sauvegardes du déploiement), portée au tableau
des dates de bascule ; moteurs v1 et v2. Premier scan sur le nouveau worker : 01:30 UTC.

Service créé par l'auteur avant la fusion, copie de `geopol-data-worker` (même profil) avec un plafond mémoire propre
(`memory.conf` : `MemoryHigh=3G`, `MemoryMax=3500M`, `MemorySwapMax=0`), choisi sur le relevé du 07/11 : 23 Gio,
5,3 Gio disponibles, swap entamé (1,2 Gio), worker `data` à 3,3 Gio (pic 4,2 Gio). À vide, avant le premier scan :
109,8 Mio.

### Contrôle après la bascule (relevé de l'auteur, 07/11/2026, worker en service depuis 51 228 s, soit 14 h 14 min)

| Tâche | Rythme | Attendues | Exécutées |
|---|---|---|---|
| `periodic_scan` | toutes les 30 min | 28 | 28 |
| `v2_manage_positions` | une par scan | 28 | 28 |
| `mark_to_market` | :13 et :43 | 28 ou 29 | 29 |
| `validate_outcomes` | toutes les 3 h, :37 | 5 | 5 |
| `calibrate_confidence` | 05:17 UTC | 1 | 1 |
| `daily_snapshot` | 23:55 UTC | 0 (pas encore échue) | 0 |

Aussi : `v2_decide` 3, `record_recommendation` 1 (décisions, selon les signaux). File `tradebot` vide
(`LLEN` 0). Mémoire : 1,9 Gio, pic 1,9 Gio, sous le frein de 3 Gio. Aucune tâche du Trade-Bot perdue ni retardée sur
la période. Le worker `data` n'a pas été remesuré.

### Tests

`Flask/modules/tradebot/tests/test_queues.py` (4 tests, sur la vraie configuration `celery_app.conf`) : les deux
moteurs sur `tradebot`, les lectures lourdes sur `slow` ; le planificateur envoie à la même file que les routes ;
aucune autre tâche sur `tradebot` ; la tâche UCDP sur `slow`. Trois échouent sur `a3194f4` et passent ensuite. Le
worker du serveur, lui, se contrôle sur le serveur :

    .venv/bin/celery -A Flask.celery_app inspect active_queues | grep -E "^->|'name': 'tradebot'"
    redis-cli LLEN tradebot

## Addendum du 07/11/2026 (91) — Coalitions des scénarios : hors des gains, publiées à part

### Constats (lecture de `Flask/modules/game_theory/actors.py`)

1. Le lien États-Unis–Israël était étiqueté « Strategic alliance, defense pact » (+0,85). Aucun traité de défense
   mutuelle ne lie les deux pays : allié majeur hors OTAN (1987), protocole d'aide militaire décennal (2016).
2. `ORGANIZATIONS` connaissait l'OTAN par 13 membres sur 32 et l'UE par 13 sur 27, sans dates, alors que la table des
   blocs (addendum 89) porte les appartenances datées.
3. Le modificateur de coalition (`coalition_modifier`) promettait « un bonus sur les stratégies agressives » ; les cinq
   scénarios l'ajoutaient uniformément à toutes les stratégies (`A += …`, `B += …`). Un décalage uniforme ne change
   aucun équilibre.
4. Deux couches annoncées n'existent pas : les avis aux voyageurs et les cooccurrences RSS (`update_from_advisory`,
   `update_from_rss_cooccurrence`) n'ont aucun appelant ; la concordance des votes à l'ONU est calculée chaque semaine
   puis jetée (le graphe mis à jour n'est pas enregistré). Signalé, hors de ce chantier.

### Essai (07/11/2026, données par défaut des scénarios, sans Redis)

Chaque scénario calculé avec le modificateur réel, puis avec un modificateur nul ; toutes les sorties comparées :

| Scénario | Sorties | Différentes | Valeur du jeu (réel → sans coalition) |
|---|---|---|---|
| Ormuz | 94 | 5 | 6,66 → 9,83 |
| Mer Rouge | 92 | 5 | 4,12 → 7,50 |
| Taïwan | 97 | 5 | 7,50 → 11,50 |
| Cachemire | 87 | 5 | 1,66 → 4,96 |
| Chine, triple levier | 88 | 5 | −1,95 → +2,33 (signe inversé) |

Les cinq sorties sont toujours les mêmes : valeur du jeu, bornes, valeur et largeur de l'intervalle robuste (la
largeur dépend de l'ampleur des gains : `spread = ignorance × max|A| × 0,5`). Stratégies d'équilibre, écarts
observés, mesures de Dempster-Shafer, niveau de risque et projections : identiques. Ces deux nombres n'atteignent le
Trade-Bot que par le dossier de l'analyste LLM (`decision_framework.py`, commun aux deux moteurs) ; aucun vote
algorithmique ne les lit ; l'Oracle affiche la valeur du jeu hors de son composite. Le poids du modificateur tenait
surtout à la pénalité nucléaire (−5), non aux alliances.

### Décision de l'auteur (07/11/2026)

Option 1 : la coalition sort des gains et est publiée à part ; l'étiquette États-Unis–Israël est corrigée ; l'OTAN et
l'UE viennent de la table des blocs. (Option 2, écartée pendant la période fantôme : un vrai bonus sur les stratégies
agressives, qui changerait les équilibres et demanderait une validation sur l'histoire. Option 3, écartée : corriger
les étiquettes en gardant le décalage.)

### Changement

- Les cinq scénarios n'ajoutent plus la coalition aux gains ; chacun nomme ses joueurs et ses tiers (`COALITION`) et
  publie `coalition_observation` dans ses métadonnées : soutiens des tiers (poids d'experts > 0,2, doublés pour une
  puissance nucléaire, chacun avec son fondement ; un lien inconnu reste absent, `None`, au lieu de 0), appui
  nucléaire, engagements datés de chaque joueur (`blocs.engagements_of`, RSII retirée de l'affichage).
- `organizations()` : listes d'experts, plus l'OTAN et l'UE à leurs membres du jour (`blocs.py`).
- Route `/quant/game-theory/alliances` : clé `coalition` (au lieu de `coalition_modifier`), tiers du scénario aux
  mêmes joueurs, sinon ceux d'Ormuz. Panneau « Coalitions » du Quant Lab : soutiens, appui nucléaire, engagements ;
  plus de « balance » ni d'« avantage » tirés du modificateur.
- Où la coalition se lit : métadonnées du résultat de chaque scénario (comme avant) et route `/alliances`. Le résumé
  publié dans Redis (`game_theory:{scénario}:latest`) et le contexte de l'analyste LLM ne la portaient pas et ne la
  portent pas.

Effet sur les moteurs : dans le dossier de l'analyste des deux moteurs, la valeur du jeu et l'intervalle robuste de
chaque scénario changent (sans la coalition) ; stratégies, écarts, croyances, risque, inchangés. Date de bascule à
relever au déploiement, moteurs v1 et v2.

### Tests

`Flask/modules/game_theory/tests/test_coalition.py`, 13 tests : les gains des cinq scénarios ne dépendent pas du
graphe d'alliances (graphe où chaque tiers soutient pleinement chaque joueur : matrices identiques) ; pas de traité de
défense États-Unis–Israël ; l'OTAN à 32 et l'UE à 27, la Suède absente le 06/03/2024 ; la coalition publiée dit son
fondement, un lien inconnu reste absent, RSII n'apparaît pas ; chaque scénario nomme ses joueurs. Les 13 échouent sur
`b93c0bc` (pour les gains : matrices décalées, −3,17 au lieu de +2,69 dans la première case d'Ormuz) et passent
ensuite. Redis est simulé absent : sans serveur Redis, le couplage économique attendait environ 17 s par matrice (même
cause que les tests lents de `game_theory` relevés le 06/11).

Contrôle sur le serveur, après le prochain calcul des scénarios :

    redis-cli --raw GET game_theory:ormuz:latest | python3 -c "import json,sys; t=sys.stdin.read().strip(); \
      t or sys.exit('clé absente'); d=json.loads(t); print(d.get('game_value'), d.get('robust_interval'))"

## Addendum du 07/11/2026 (92) — ICR : le mois complet de l'IPCH, et la FAO à sa nouvelle adresse

### Constat (relevé de l'auteur sur le serveur, 07/11/2026, calcul de 07:42 UTC)

`economic:icr:FR:signals` : les sept composantes à `index: None`. Cause, vérifiée sur l'API d'Eurostat le 07/11 : la
requête ne demandait que le dernier mois (`lastTimePeriod=1`) ; octobre 2026 n'existe qu'en estimation rapide
(`status: e`), total seul (FR 3,8 %, DE 2,8 %) ; les 15 sous-indices d'un mois arrivent vers le milieu du mois suivant
(août et septembre : 16 catégories). Introduit le 17/10/2026 (`51a59b3`, passage à ECOICOP v2) ; ce jour-là septembre
était complet. Le trou s'ouvre à chaque estimation rapide (fin de mois) et se referme à la publication complète :
environ deux semaines par mois, pour la France et l'Allemagne, entrées des deux moteurs. Le dernier : de la fin octobre
au déploiement de ce correctif.

Second défaut, trouvé en préparant la fragilité sociale : le connecteur FAO lisait
`fileadmin/…/Food_price_indices_data_jul14.csv`, qui répond 404 ; l'alimentation de l'ICR perdait sa part mondiale (et
le connecteur échouait sans le dire au-delà d'un journal de niveau `debug`). La page de l'indice renvoie vers
`media/docs/worldfoodsituationlibraries/wfs-library/food_price_indices_data.csv` : 442 mois, 1990-01 à 2026-10
(133,9 ; +5,9 % sur un an ; céréales +12,5 %, sucre +28,9 %). Le format est lu par le code existant.

### Correctif

- `eurostat_hicp_url` : trois derniers mois (`lastTimePeriod=3`) ; `parse_hicp_rates` : le dernier mois **complet**
  (porteur de sous-indices) ; l'estimation rapide ne remplace jamais le mois complet d'avant.
- Clé de cache `eurostat:hicp:{cc}:annual:v4` (la v3 pouvait garder 12 h la réponse au total seul).
- `fao.FAO_CSV_URL` : nouvelle adresse.

### Essai (07/11/2026, vraies sources, Redis remplacé par un dictionnaire)

| Pays | ICR | IPC officiel | Composantes | Mois |
|---|---|---|---|---|
| France | 103,9 | 103,4 | 7/7 (avant : 0) | 2026-09 |
| Allemagne | 103,5 | 103,3 | 7/7 (avant : 0) | 2026-09 |

Alimentation France 103,7 : moyenne de l'IPCH alimentaire (101,5) et de la FAO (105,9). États-Unis : non
représentatif dans l'essai (composantes lues dans FRED par Redis), à contrôler sur le serveur.

Remarque, sans changement : l'alimentation de l'ICR fait la moyenne d'un indice national de prix à la consommation et
d'un indice mondial de prix de gros (FAO) ; leurs variations n'ont ni la même portée ni le même délai. À examiner avec
la dimension sociale de la fragilité.

### Date de bascule

Entrée des deux moteurs (ICR France, Allemagne, OCDE ; alimentation des États-Unis) : à relever au déploiement.

### Tests

`test_icr_eurostat_ecoicop2.py`, 4 tests ajoutés sur la vraie réponse d'Eurostat du 07/11/2026
(`fixtures/eurostat_prc_hicp_minr_FR_DE_2026-08_to_10_flash.json`) : le mois de l'estimation rapide n'efface pas le
mois complet ; la requête demande plus que ce mois ; l'ICR garde ses composantes pendant la quinzaine ; la FAO est lue à
sa nouvelle adresse, dans son format réel (ligne de titre, base, en-tête, ligne vide). Les 4 échouent sur `7d1fa3e` et
passent ensuite. Le test de l'adresse vérifie une constante : il garde le correctif, il ne prouve pas que l'adresse
répondra demain.

Contrôle sur le serveur, après le prochain calcul (08:30 et 20:30, heure de Paris) :

    redis-cli --raw GET economic:icr:FR:signals | python3 -c "import json,sys; d=json.loads(sys.stdin.read()); \
      print(d.get('icr_index'), d.get('components_available'), d.get('sources'))"

## Addendum du 07/11/2026 (93) — Fragilité sociale : protocole, écrit avant tout résultat

Troisième dimension de la couche de fragilité d'OMEGA (`omega_directions.fragility_by_asset`, après les taux et la
structure du marché). Elle amplifie les baisses des actifs vulnérables, jamais une direction. Protocole validé par
l'auteur le 07/11/2026 (« l'histoire décide de l'amplitude »), avant tout calcul de résultat.

### Décisions de l'auteur (07/11/2026)

- Périmètre de départ : France, Allemagne, États-Unis, et signaux mondiaux ; les autres pays types du plan suivront.
- Maslow hors de la dimension jusqu'à l'audit de Q8 ; la « couche 7 » du moteur v1 (Maslow, Politico) traitée avec Q8.
- Accessibilité alimentaire, extension prévue pour les pays sans indice national fiable : prix de gros mondial + coût
  du transport + inflation du pays, pondérés par le rang à l'IDH (la tonne de blé coûte le même prix à l'Éthiopie et à
  la France ; son accessibilité, non).

### Séries (toutes mesurées, mensuelles ; sources vérifiées par essai le 07/11/2026)

| Signal | France, Allemagne | États-Unis | Transformation ; sens du stress |
|---|---|---|---|
| Prix alimentaires à la consommation | Eurostat `prc_hicp_minr`, `coicop18=CP01`, `RCH_A` (1996-01 à 2026-10) | FRED `CPIUFDSL` (1947-01) | variation sur 12 mois ; hausse |
| Ventes au détail en volume | Eurostat `sts_trtu_m`, `VOL_SLS`, `G47`, `SCA`, `I21` (2000-01 à 2026-09) | FRED `RRSFS` (1992-01) | variation sur 12 mois ; baisse |
| Confiance des ménages | Eurostat `ei_bsco_m`, `BS-CSMCI`, `SA`, `BAL` (1985-01 à 2026-10 ; « 1990 » d'abord écrit par erreur, corrigé le 07/11 avant tout résultat de marché) | FRED `UMCSENT` (1952-11) | niveau ; bas |

Précurseurs mondiaux, publiés, sans amplification propre : indice FAO des prix alimentaires (1990-01), Banque mondiale
(« Pink Sheet », édition courante découverte sur la page des marchés de matières premières) : indice des engrais, gaz
naturel Europe et États-Unis (1960-01) ; variation sur 12 mois, hausse. L'ICR, sans historique au-delà du 17/10/2026,
est publié à côté, hors des seuils.

### Mesure

- Centile de chaque observation dans l'histoire de sa série **jusqu'au mois précédent** (fenêtre croissante, aucune
  donnée future) ; état absent tant que la série n'a pas 60 mois d'histoire.
- Sévérité, dans le sens défavorable : modérée au 90e centile, élevée au 95e, critique au 99e.
- Un pays est en stress un mois donné si **au moins deux de ses trois séries** le sont (corroboration) ; sinon non ;
  absent si moins de deux séries sont mesurées ce mois-là.
- Délai de publication : l'état du mois m s'applique au marché du mois m + 2 (les ventes au détail d'Eurostat
  paraissent environ cinq semaines après le mois).

### Épisodes de contrôle (fixés d'avance, informatifs)

2007-07 à 2008-12 et 2010-07 à 2011-12 (crises alimentaires), 2020-03 à 2020-12 (Covid), 2022-01 à 2022-12
(inflation de l'énergie et de l'alimentation). Publiés : pour chaque pays et chaque épisode, si la dimension s'est
allumée au moins un mois ; hors épisodes, la part des mois actifs (fausses alertes).

### Règle de décision (par pays)

- Indice national : CAC 40 (`^FCHI`), DAX (`^GDAXI`), S&P 500 (`^GSPC`) ; archive des cours (`prices:yfinance`).
- Rendement mensuel : dernière clôture du mois sur dernière clôture du mois précédent.
- Mois de baisse : rendement négatif. r = médiane des baisses (en valeur absolue) des mois de baisse en stress, sur la
  médiane des baisses des mois de baisse hors stress.
- Intervalle : bootstrap, 2 000 tirages dans chaque groupe, graine 20261107 ; bornes au 5e et au 95e centile.
- Si la borne basse dépasse 1 : la dimension entre dans la couche pour ce pays, d'amplitude mesurée F = r − 1, bornée
  à [0 ; 1] (l'échelle des autres dimensions). Sinon : observation publiée, hors des moteurs.
- Moins de 10 mois de baisse en stress : indécidable, observation publiée.

Toute entrée dans la couche est une entrée des deux moteurs : date de bascule au déploiement.

### Premiers relevés (07/11/2026, séries réelles, sans cours de marché : décision à venir sur le serveur)

Module : `Flask/modules/archive/social_fragility_study.py` ; tests : `tests/test_social_fragility_study.py` (8 tests,
doublures : centiles sans donnée future, corroboration de deux séries sur trois, délai de deux mois, valeur FRED
manquante absente et non nulle, décision et amplitude, indécidable sous 10 mois, épisodes).

Mois où la dimension s'allume, par épisode de contrôle :

| Épisode | France | Allemagne | États-Unis |
|---|---|---|---|
| Crise alimentaire 2007-2008 (18 mois) | 9 | 4 | 9 |
| Crise alimentaire 2010-2011 (18 mois) | 0 | 0 | 0 |
| Covid 2020 (10 mois) | 3 | 1 | 0 |
| Inflation 2022 (12 mois) | 9 | 9 | 11 |
| Hors épisodes, part des mois actifs | 6,7 % | 3,8 % | 4,8 % |

La crise de 2010-2011 ne s'allume dans aucun des trois pays : les prix alimentaires à la consommation y ont peu monté ;
elle a frappé les pays importateurs (révoltes arabes), que l'extension d'accessibilité devra couvrir.

État de septembre 2026 : aucun pays en stress (une seule série tendue chacun : confiance des ménages, modérée en
France, critique aux États-Unis, 48,1). Précurseurs d'octobre 2026 : gaz naturel européen +161,7 % sur un an (98e
centile, élevée) ; FAO +5,9 % (65e), urée, DAP, potasse, gaz américain dans la normale.

Commande sur le serveur, qui ajoute la décision (rapport r, intervalle, amplitude) à partir des cours archivés :

    cd /var/www/geopol && set -a && . ./.env && set +a && .venv/bin/python3 -m Flask.modules.archive.social_fragility_study

### Décision (serveur, 07/11/2026 vers 21:30 CET, après le déploiement de la #208)

Commande de l'addendum lancée par l'auteur ; cours de l'archive (`prices:yfinance`). Séries et épisodes identiques à
l'essai local.

| Pays | Mois de baisse en stress / hors stress | Baisse médiane en stress / hors stress | r | Intervalle (5e-95e) | Décision |
|---|---|---|---|---|---|
| France (CAC 40) | 16 / 111 | 4,44 % / 2,91 % | 1,527 | [0,925 ; 2,077] | observation, hors des moteurs |
| Allemagne (DAX) | 9 / 127 | 5,01 % / 2,97 % | — | — | indécidable (moins de 10 mois) |
| États-Unis (S&P 500) | 21 / 213 | 5,90 % / 2,40 % | 2,457 | [1,206 ; 3,909] | entre dans la couche, F = 1 (r − 1 = 1,457, borné) |

Précurseurs d'octobre 2026 : identiques à l'essai local (gaz européen +161,7 %, 98e centile).

## Addendum du 07/11/2026 (94) — Fragilité sociale : les États-Unis entrent dans la couche

Application de la règle de l'addendum 93, sans autre choix : la dimension sociale entre dans la couche de fragilité
d'OMEGA pour les actions et indices d'origine américaine (premier pays d'exposition), à F = 1 quand les États-Unis sont
en stress ; la France et l'Allemagne sont publiées comme observations.

- `Flask/lib/social_fragility.py` : décisions de l'étude (constantes datées), état du jour par les fonctions de l'étude
  (mêmes séries, mêmes règles), mois de données = mois courant − 2 ; un pays sans mesure de ce mois reste absent.
- Tâche quotidienne `refresh_social_fragility` (05:23 UTC, file `slow`), clé `omega:social_fragility:latest` (3 jours).
- `omega_directions.fragility_by_asset` : troisième dimension `social`, composée avec les taux et la structure ;
  `publish_directions` lit la clé. Sources de la fragilité : `SOCIAL_STRESS US AAAA-MM`.

État au déploiement (essai du 07/11/2026, mois de données 2026-09) : aucun pays en stress (une série chacun en France
et aux États-Unis, la confiance des ménages) : la dimension n'amplifie rien tant qu'une deuxième série américaine
n'est pas en stress. Remarque : F = 1 double la baisse d'un actif fragile ; c'est l'échelle des autres dimensions, et
l'amplitude que l'histoire a mesurée (r = 2,46).

Date de bascule (entrée des deux moteurs par OMEGA) : 07/11/2026 22:16:44 CET (21:16:44 UTC), tableau des dates de bascule.

Tests : `Flask/modules/core/tests/test_social_fragility_layer.py`, 5 tests (le stress américain fragilise les seules
actions d'origine américaine, pas le CAC 40 ni l'or ; ni stress ni mesure : rien ; trois dimensions composées ; mois
m pour le marché m + 2 ; décisions de l'étude). Ils échouent sur `d027753` (module absent, couche sans dimension
sociale) et passent ensuite ; `test_omega_directions.py` passe toujours. Contrôle sur le serveur :

    redis-cli --raw GET omega:social_fragility:latest | python3 -c "import json,sys; t=sys.stdin.read().strip(); \
      t or sys.exit('clé absente'); d=json.loads(t); print({k: (v['stress'], v['fragility']) for k, v in d['countries'].items()})"

Sources à exploiter pour l'extension aux autres pays types et l'accessibilité alimentaire (indication de l'auteur) :
BLS (https://www.bls.gov/data/) pour les États-Unis et une partie des données internationales, base IHPC d'Eurostat
pour les pays européens.

### Contrôles sur le serveur après les déploiements des #208 et #209 (relevés de l'auteur, 07/11/2026)

- ICR, après relance manuelle du calcul (celui de 20:30 CET avait tourné avec l'ancien code) : France 103,9, 7
  composantes, IHPC 2026-09 ; Allemagne 103,5, 7 composantes, IHPC 2026-09 ; États-Unis 105,6, 7 composantes, FRED CPI.
  France et Allemagne : valeurs de l'essai local de l'addendum 92.
- Fragilité sociale, après lancement manuel de la tâche : `{'US': (False, None), 'FR': (False, None), 'DE': (False,
  None)}`, l'état de l'essai local : aucun pays en stress, aucune amplification.

## Addendum du 07/11/2026 (95) — REMX lu par ses positions réelles

### Constat

OMEGA donnait à REMX (VanEck Rare Earth and Strategic Metals) tous les matériaux du secteur « rare » de
`MATERIAL_TO_SECTOR`, à poids égal : néodyme, dysprosium, gallium, germanium, lithium, terbium. Positions réelles au
05/11/2026 (fichier quotidien de VanEck, 32 actions) : lithium environ 40 % (Albemarle 9,30, SQM 8,89, Pilbara 5,54,
Ganfeng 3,47, Liontown 2,85…), terres rares environ 29 % (China Northern 7,61, Lynas 6,96, MP 6,01, Iluka 4,55, Shenghe
3,62), tungstène environ 13 % (Xiamen 4,87, Almonty 3,23, EQ Resources 2,51, Jiaxin 0,75), molybdène 5,20 (Jinduicheng),
titane, antimoine, chrome… Le lithium pesait comme le gallium ; le tungstène n'était pas lu.

### Décisions de l'auteur (07/11/2026)

A. REMX est un panier pondéré de ses positions réelles ; le poids non couvert est publié. B. La liste des acteurs
manquants est préparée, sourcée, et validée par l'auteur avant tout versement. C. Les indices (DEPENDENCY_CHAINS et
pondérations sectorielles) viennent ensuite.

### Changement

- `Flask/lib/fund_holdings.py` : fichier quotidien de l'émetteur (page du fonds, puis téléchargement, dans une session
  ordinaire qui garde les cookies du site ; essai du 07/11 : 32 positions au 05/11), tickers Bloomberg convertis en
  tickers yFinance (place inconnue : absente), deux doubles cotations en alias (Ganfeng 1772.HK = 002460.SZ ; Almonty
  ALM = AII.TO), jointure avec la table des acteurs (matériau, rôle, pays de production).
- Tâche quotidienne `refresh_fund_holdings` (14:41 UTC, file `slow`), clé `funds:holdings:REMX` (5 jours).
- `omega_directions` : REMX lit chaque matériau au poids des positions qui le produisent (producteurs alternatifs, hors
  du pays frappé, chemin par chemin : une règle d'OMEGA ne garde qu'une preuve par source et par sens, le panier somme
  donc les poids sur chaque chemin) ou le consomment (coût) ; sans positions publiées, aucun matériau (avant : le
  secteur « rare »).

Couverture au 05/11/2026 : 63,1 % du fonds (56,4 % par les tickers exacts, plus les deux alias) ; non couvert 36,6 %,
dont Jinduicheng (molybdène, absent du graphe), Iluka, Lianyou, Liontown, AMG, EQ Resources, Sanxiang, Hubei Zhenhua,
Lithium Argentina, Lithium Americas… Exposition couverte : producteurs de lithium 27,2 % ; gallium 7,6 % (China
Northern seul, Chine : sans sens sur un choc chinois).

Date de bascule (entrée des deux moteurs par OMEGA) : à relever au déploiement.

### Tests

`Flask/modules/core/tests/test_fund_holdings.py`, 6 tests sur le vrai fichier de VanEck (fixture) : lecture du fichier,
conversion des tickers, couverture et part non couverte, matériau au poids de ses positions (lithium 27 % du fonds),
gallium sans sens sur un choc venu de Chine, aucun matériau sans positions. Deux tests existants adaptés à la décision
A, dite dans la PR : `test_omega_producer_materials` (REMX gardait le secteur « rare » ; il échoue sur l'ancien code
avec l'assertion nouvelle) et `test_omega_directions::test_contagion…` (REMX y passait par le secteur ; il reçoit ses
positions réelles, la contagion est vérifiée sur ses producteurs de néodyme). Contrôle sur le serveur :

    redis-cli --raw GET funds:holdings:REMX | python3 -c "import json,sys; t=sys.stdin.read().strip(); \
      t or sys.exit('clé absente'); d=json.loads(t); print(d['as_of'], len(d['holdings']), d['coverage'])"

## Addendum du 07/11/2026 (96) — REMX : les acteurs manquants, et les sociétés à plusieurs mines

### Constat

Au 05/11/2026, 36,6 % de REMX (19 positions) n'avaient pas d'entrée dans la table des acteurs (addendum 95). La liste a
été préparée position par position, sources de chaque société à l'appui, puis soumise à l'auteur avant tout versement
(décision B de l'addendum 95).

### Décisions de l'auteur (07/11/2026)

- Les producteurs et raffineurs établis entrent dans la table (feu vert du 07/11 au soir).
- Une société dont les mines sont dans plusieurs pays répartit son poids selon la **production** de chaque site, pas
  selon son chiffre d'affaires (qui ne donnerait que le pays de la maison mère) : option (b).
- Un développeur sans production publiée reste non couvert. Les sources indiquées par l'auteur ont été lues : Lithium
  Americas publie des comptes depuis décembre 2023 (scission d'octobre 2023), mais Thacker Pass est en construction
  (achèvement mécanique visé fin 2027, résultats du 2T 2026) ; AVZ n'a publié aucun rapport trimestriel après celui du
  31/03/2024, sans production, et l'arbitrage sur Manono continue.

### Entrées versées

| Société | Ticker | Part de REMX | Matériau, rôle | Pays de production | Source |
|---|---|---|---|---|---|
| Iluka Resources | ILU.AX | 4,55 % | titane, producteur | AU | rutile et rutile synthétique ; zircon hors graphe ; terres rares d'Eneabba en construction |
| Lianyou Metals | 7610.TW | 3,15 % | tungstène et cobalt, raffineur | TW | fiche de la société (tungstate de sodium, carbonate de cobalt) ; raffinage ou recyclage non tranché |
| Liontown Resources | LTR.AX | 2,85 % | lithium, producteur | AU | Kathleen Valley, 392 kdmt sur l'exercice 2026 |
| AMG Critical Materials | AMG.AS | 2,57 % | lithium, producteur ; vanadium, raffineur | BR ; US | concentré du Brésil (23 672 t sèches vendues au 3T 2026) ; vanadium de catalyseurs usés, Zanesville (Ohio). Bitterfeld (DE) : aucun volume publié, absente |
| EQ Resources | EQR.AX | 2,51 % | tungstène, producteur | ES 66,5 %, AU 33,5 % | WO3 produit au trimestre clos le 30/09/2026 : Barruecopardo 34 088 mtu, Mt Carbine 17 145 mtu (rapport du 28/10/2026) |
| Lithium Argentina | LAR | 1,65 % | lithium, producteur | AR | 44,8 % de Cauchari-Olaroz, 34,1 kt en 2025 |
| Core Lithium | CXO.AX | 1,32 % | lithium, producteur | AU | Finniss, premier concentré le 08/09/2026 |
| IperionX | IPX | 1,08 % | titane, raffineur | US | poudre HAMR tirée de chutes, 8,7 t au 3T 2026 (rapport du 29/10/2026, lu dans ses reprises) ; métal comme Timet et ATI |
| Elevra Lithium | ELVR | 1,05 % | lithium, producteur | CA | North American Lithium, 198 kdmt sur l'exercice 2026 (20-F) |
| Sigma Lithium | SGML | 0,92 % | lithium, producteur | BR | concentré 44,0 / 3,0 / 23,6 / 35,4 kt du 3T 2025 au 2T 2026 (MD&A) ; suspension partielle depuis la semaine du 17/07/2026 |
| Jiaxin International | 3858.HK | 0,75 % | tungstène, producteur | KZ | Boguty, production commerciale depuis avril 2025 |

La taille de marché (`market_cap`) de ces entrées n'a pas été relevée : `None`.

### Changement de code

- `ACTORS_CRITICALITY` : une entrée peut porter `sites` (pays et production de chaque site) et `sites_measure` (unité,
  période, source). `fund_holdings.basket` répartit le poids de la position au prorata de la production ; une
  production absente ne permet aucun partage, et le matériau reste non lu pour la société.
- Deux entrées d'une même société pour un même matériau, sans répartition, compteraient son poids deux fois : ce
  matériau reste non lu pour elle, publié dans `ambiguous`. Aucune entrée de la table n'est dans ce cas aujourd'hui.

### Couverture au 05/11/2026 (essai sur le fichier réel)

85,5 % du fonds (63,1 % avant). Producteurs de lithium : 37,6 % du fonds (27,2 % avant) ; tungstène : 14,5 %
(producteurs et raffineurs, dont EQ Resources réparti entre l'Espagne et l'Australie) ; titane 7,2 % ; cobalt 3,2 % ;
vanadium 2,6 %. Non couvert, 14,2 % : Jinduicheng (molybdène, 5,20), Sanxiang (zirconium, 2,37) et Hubei Zhenhua
(chrome, 2,27), matériaux absents du graphe ; Lithium Americas, Standard Lithium, Vulcan, AVZ (développeurs, 3,45) ; US
Antimony (0,87 : l'antimoine n'a pas de score de flux régional, absent de `STRATEGIC_MATERIALS`).

### Défaut relevé en chemin, non corrigé

L'entrée existante d'Almonty Industries (tungstène) porte le pays `CA`, celui de son siège ; ses mines sont en Corée du
Sud (Sangdong) et au Portugal (Panasqueira). Sa production par site n'a pas été relevée ici : la correction (option b)
attend ce relevé.

### Effet sur les moteurs

Seul REMX change (`ILU.AX`, l'unique nouveau ticker déjà connu du Trade-Bot, n'est pas un actif suivi : il n'enrichit que
le dossier du secteur « rare »). L'effet passe par les directions d'OMEGA, pour les deux moteurs, dès la première
publication des directions qui suit le déploiement (la table est lue à chaque publication). Date de bascule :
08/11/2026 00:41:31 CET (07/11 23:41:31 UTC), tableau des dates de bascule.

### Tests

`test_fund_holdings.py` : couverture 85,5 % et lithium 37,6 % (échoue sur l'ancien code, 63,1 % et 27,2 %), EQ Resources
réparti selon le WO3 de ses deux mines (échoue sur l'ancien code), deux entrées d'une même société jamais comptées deux
fois et production absente sans partage (échoue sur l'ancien code, qui comptait 5,02 % pour 2,51 %), chemin du lithium à
38 % du fonds (échoue sur l'ancien code, 27 %). Le test des développeurs non couverts passe aussi sur l'ancien code :
c'est un garde-fou, pas un test de correction. Les doublures (table monkeypatchée, graphe) prouvent la logique ; la
couverture réelle se lit sur le serveur après la tâche de 14:41 UTC (la valeur `coverage` de la clé est calculée par la
tâche, avec la table du moment) :

    redis-cli --raw GET funds:holdings:REMX | python3 -c "import json,sys; t=sys.stdin.read().strip(); \
      t or sys.exit('clé absente'); d=json.loads(t); print(d['as_of'], len(d['holdings']), d['coverage'])"

## Addendum du 08/11/2026 (97) — Indices d'actions lus par les positions de l'ETF qui les réplique

### Constat

Depuis l'addendum 83 (décision 3), un indice d'actions n'a ni secteur ni matériau, tant que ses pondérations ne sont
pas sourcées : lu comme son secteur, le Nasdaq tombait de 1,52 par le gallium, à pleine force. Le système n'avait aucune
pondération sectorielle de ses dix indices, et yfinance 0.2.40 (version installée) ne donne pas les secteurs des fonds
(essai du 08/11/2026 sur SPY, QQQ, EWQ… : `funds_data` absent).

### Décisions de l'auteur (08/11/2026)

1. Voie 2 : un indice est lu par le fichier de positions d'un ETF qui le réplique (le mécanisme de REMX), pas par les
   fiches sectorielles des fournisseurs.
2. Correspondance des 60 secteurs des chaînes de dépendance vers les secteurs GICS validée
   (`fluxStrategiques/materials/chain_sectors_gics.py`). Le nucléaire relève de l'énergie (combustible) et des services
   aux collectivités (centrales), liés entre eux et au militaire par les mêmes États. Les cellules solaires suivent
   l'étiquette de leurs fabricants : First Solar est « Information Technology » dans le fichier d'IVV du 05/11/2026, et le
   secteur GICS « Energy » ne contient que le pétrole, le gaz, le charbon et les combustibles (le relier au solaire ferait
   peser l'indium ou le tellure sur Exxon et Chevron) ; les installations relèvent de l'industrie, les producteurs
   d'électricité solaire des services aux collectivités. Internet (germanium des fibres optiques) : équipement.
3. La dilution d'un secteur (les semi-conducteurs dans les technologies de l'information, logiciels compris) est une
   concession acceptée ; les sociétés de la table des acteurs la réduisent.

Sans correspondance (règle 8) : Finance (europium des billets), Pêche, Photographie, Stades, Stockage ; Éclairage et
Énergie solaire concentrée, absents de la table soumise à l'auteur, restent absents jusqu'à sa décision.

### Fichiers (essais du 08/11/2026, positions au 05/11/2026)

| Indice | ETF | Fichier | Secteur | Valeurs |
|---|---|---|---|---|
| S&P 500 | IVV (iShares) | CSV, page du fonds puis `latest-holdings.csv` | GICS | 503 |
| Dow Jones | DIA (SPDR) | xlsx quotidien | aucun : celui du fichier d'IVV, par ticker | 30 |
| FTSE 100 | ISF (iShares) | CSV | GICS | 96 |
| DAX | EXS1 (iShares) | CSV, libellés allemands traduits | GICS | 40 |
| Hang Seng | 3115 (iShares, Hong Kong) | CSV | GICS | 95 |

Sans fichier fidèle, et donc sans pondérations (jamais lus à travers un indice voisin) : Nasdaq Composite (ONEQ, site de
Fidelity indisponible depuis le conteneur), CAC 40 (aucun fichier public d'Amundi trouvé ; la page d'Euronext est
protégée par un contrôle anti-robot, non contourné), Nikkei 225 (page d'iShares Japon non trouvée), CSI 300 (iShares
2846 : 403 sur l'identifiant tiré d'un site tiers ; Xtrackers ASHR : fichier chargé en JavaScript), Shanghai Composite
(aucun ETF ne le réplique). Les sites tiers (stockanalysis, trackinsight) ne sont pas des sources primaires : écartés.

### Changement

- `fund_holdings` : lecteurs des fichiers d'iShares (quatre sites, décimales allemandes) et de SPDR ; ticker yFinance par
  la place (une place inconnue : pas de ticker, la valeur garde son secteur ; Airbus, coté à Berlin dans le fichier du
  DAX : AIR.PA) ; secteurs de DIA tirés du fichier du jour d'IVV ; `basket` publie `sector_width` par matériau : poids
  des valeurs dont le secteur GICS est celui d'une chaîne d'usage du matériau, hors des valeurs que la table des acteurs
  relie déjà à ce matériau.
- `omega_directions` : un indice lit ses sociétés de la table des acteurs comme un fonds (coût pour les utilisateurs,
  substitution pour les producteurs hors du pays frappé), et sa largeur sectorielle comme exposition sans sens
  (ignorance), publiée dans `sector_ignorance`.
- Tâche `refresh_fund_holdings` : six fichiers (limite portée à 600 s ; essai réel : 1 à 2 s par fichier).

### Couverture au 05/11/2026 (fichiers réels)

| Indice | Sociétés de la table (poids) | Exemples | Largeur (min–max selon le matériau) |
|---|---|---|---|
| S&P 500 | 17 (11,9 %) | Apple, Tesla, Intel, Qualcomm, Boeing, Lockheed Martin | 11 – 62 % |
| Dow Jones | 4 (10,4 %) | Apple, Honeywell, Boeing, Procter & Gamble | 15 – 49 % |
| FTSE 100 | 2 (4,1 %) | BAE Systems, Glencore | 12 – 55 % |
| DAX | 3 (11,4 %) | Airbus, BASF, Rheinmetall | 11 – 63 % |
| Hang Seng | 1 (1,7 %) | BYD | 11 – 45 % |

Nvidia (6,9 % du S&P 500) n'est pas dans la table des acteurs : son exposition passe par la seule largeur.

### Effet sur les moteurs

Le sens des sociétés entre dans la direction « intelligence » d'OMEGA, lue par les deux moteurs (v1 et v2) : le
changement est une entrée du Trade-Bot, basculé le 08/11/2026 à 01:58:36 CET (00:58:36 UTC). La largeur sectorielle n'entre
dans aucun moteur : le Trade-Bot lit le sens, la force, la cohérence, la couche et la nature de la source d'OMEGA
(`v2_inputs._compact`), pas son ignorance. Elle est publiée, pas consommée : la faire lire par les moteurs (croyance,
plausibilité) est une décision à part.

### Tests

`Flask/modules/core/tests/test_index_holdings.py`, 7 tests sur les vrais fichiers : lecture des quatre fichiers d'iShares
(dates, nombres de valeurs, secteur traduit, Airbus, tickers de Londres et de Hong Kong, bon de souscription écarté),
secteurs de DIA tirés d'IVV et rien de deviné sans lui, cellules solaires sous l'étiquette de leurs fabricants, chaque
secteur des chaînes relié ou laissé absent à dessein, largeur bornée (banques et immobilier n'y entrent jamais, une
société de la table en sort pour son matériau), indice lu par ses sociétés avec un sens et par ses secteurs en
ignorance, aucun matériau sans fichier. Sur `main`, la collecte échoue (lecteurs absents) ; avec les nouveaux lecteurs
et l'ancien `omega_directions`, le test de l'indice lu par ses sociétés échoue, les autres passent (garde-fous et
lecteurs). Le graphe est une doublure : les directions réelles se lisent sur le serveur :

    for f in SP500 DOW FTSE DAX HSI; do redis-cli --raw GET funds:holdings:$f | python3 -c "import json,sys; \
      t=sys.stdin.read().strip(); t or sys.exit('$f : clé absente'); d=json.loads(t); \
      print('$f', d['etf'], d['as_of'], len(d['holdings']), d['coverage'])"; done

## Addendum du 08/11/2026 (98) — Nvidia dans la table des acteurs ; les fonderies ; éclairage et solaire concentré

### Constat

Nvidia (6,9 % du S&P 500 dans le fichier d'IVV du 05/11/2026) n'était pas dans la table des acteurs : son exposition aux
matériaux ne passait que par la largeur sectorielle de l'indice (addendum 97), et l'action NVDA, actif suivi, n'en avait
aucune. TSMC et GlobalFoundries étaient inscrites « utilisatrices finales » du silicium, que ces fonderies
transforment. Éclairage et Énergie solaire
concentrée n'avaient pas été soumis avec la correspondance des secteurs.

### Décisions de l'auteur (08/11/2026)

- Nvidia entre dans la table avec ce qui est établi : utilisatrice finale du silicium et de l'hafnium. Ses puces sont
  gravées par des fonderies (« We utilize foundries, such as [...] TSMC, and Samsung [...] to produce our semiconductor
  wafers », 10-K de l'exercice clos le 25/01/2026, « Manufacturing ») sur des plaquettes de silicium, avec le diélectrique
  à l'oxyde d'hafnium des nœuds avancés. Le gallium n'est pas inscrit : sa chaîne « Circuits intégrés (IA,
  Datacenters) » relève de l'alimentation des centres de données, sans source pour les GPU (règle 8).
- Pays de production : aucun. Le 10-K dit les plaquettes fabriquées « by third parties located outside of the United
  States » et la chaîne « concentrated in Asia », sans nommer de pays (TSMC est taïwanaise, Samsung coréenne) : pas de
  région d'approvisionnement, le seul prix mondial. Inscrire « US » (le siège) aurait fait peser l'approvisionnement
  américain sur des puces gravées ailleurs.
- TSMC, puis GlobalFoundries (relevée en chemin, corrigée sur décision de l'auteur) : transformatrices du silicium
  (les deux rôles lisent le matériau comme un coût ; l'étiquette change, pas le sens).
- Éclairage (europium, scandium, terbium : luminophores, lampes) → Industrie (équipement électrique ; les LED ont leur
  propre secteur). Énergie solaire concentrée (germanium, cellules multi-jonctions) → même lecture que l'énergie
  solaire : Technologies de l'information, Industrie, Services aux collectivités.

L'essentiel du risque de Nvidia reste Taïwan et ses fonderies (pays d'exposition déjà lus : États-Unis, Taïwan) et la
mémoire à haut débit, pas une matière première.

### Effet sur les moteurs

L'action NVDA lit le silicium et l'hafnium comme un coût (prix mondial), et le S&P 500 y lit Nvidia à 6,9 % : deux
entrées des deux moteurs (v1 et v2) par les directions d'OMEGA. Date de bascule : 08/11/2026 02:47:50 CET (01:47:50 UTC). TSMC
(actif suivi) et GlobalFoundries : libellé seul.

### Tests

`Flask/modules/core/tests/test_nvidia_actor.py`, 3 tests, tous en échec sur le code de la #212, puis en succès :
Nvidia lit le silicium comme un coût par le seul prix mondial (aucun chemin par l'approvisionnement américain), porte son
poids dans le S&P 500 et sort de la largeur du silicium, TSMC et GlobalFoundries transformatrices. `test_index_holdings` : les deux secteurs
quittent la liste des absents. Le graphe est une doublure ; les directions réelles de NVDA se lisent dans
`omega:directions` sur le serveur.

## Addendum du 08/11/2026 (99) — iShares refuse le serveur : le S&P 500 et le Dow par SPDR, secteurs d'une référence datée

### Constat

Premier passage de la tâche des positions sur le serveur (lancée à la main le 08/11/2026 à 02:02:53 CET, terminée en
2,6 s) : REMX (VanEck) et DOW (SPDR, DIA) lus ; SP500, FTSE, DAX et HSI en échec, « iShares : HTTP 403, pas de fichier
de positions ». Les mêmes fichiers répondaient au conteneur de développement : iShares refuse l'adresse du serveur
(hébergeur). Le refus n'est pas contourné. Le Dow, dont les secteurs venaient du fichier d'IVV, n'était lu que par ses
4 sociétés de la table des acteurs, sans largeur sectorielle.

SPDR (State Street) répond au serveur : SPY (S&P 500) publie un fichier quotidien (503 valeurs au 05/11/2026), sans
secteur, comme DIA. Le fichier du Tracker Fund 2800 (Hang Seng) est figé au 16/09/2022 : écarté (règle 1). Aucune source
primaire quotidienne n'a été trouvée pour le FTSE 100 ni le DAX ; hsi.com.hk (Hang Seng Indexes, `robots.txt` : tout
autorisé) charge la composition de l'indice en JavaScript, point d'accès non trouvé.

### Décision de l'auteur (08/11/2026) : option A

- S&P 500 par SPY, Dow par DIA (SPDR, quotidiens).
- Secteurs GICS tirés d'une référence statique et millésimée : `fluxStrategiques/materials/gics_reference_us.json`, ticker
  → secteur, tirée du fichier d'IVV du 05/11/2026 (503 tickers ; source et date publiées avec les positions,
  `sectors_as_of`). Un ticker absent de la référence reste sans secteur. Régénération depuis une machine qu'iShares
  accepte : `python -m Flask.lib.fund_holdings gics-reference <fichier IVV.csv>`.
- FTSE 100, DAX, Hang Seng : non disponibles depuis le serveur ; la tâche garde leurs fichiers d'iShares et publie
  chaque jour leur échec (règle 4). Option B écartée : des poids d'indice vieux de plusieurs semaines ne sont pas la
  composition du jour.

### Essai (conteneur, 08/11/2026, fichiers au 05/11/2026, avec les entrées de l'addendum 98)

| Indice | ETF | Valeurs | Sans secteur | Sociétés de la table (poids) |
|---|---|---|---|---|
| S&P 500 | SPY | 503 | 0 | 18,9 % (Nvidia comprise) |
| Dow Jones | DIA | 30 | 0 | 12,5 % (Nvidia comprise) |

### Tests

`test_index_holdings.py` : les fichiers de SPDR prennent leurs secteurs de la référence, ou n'en ont aucun (sans
référence ; ticker entré dans l'indice après elle) ; la référence committée est celle que donne le fichier d'IVV ; SPY
et la référence lisent le S&P 500 comme IVV (même couverture). Les trois échouent sur `main` (fonctions absentes), puis
passent. Contrôle sur le serveur (relevé de l'auteur, 08/11/2026, après le déploiement de 02:47:50 CET et un passage
manuel de la tâche) : `SP500 SPY 2026-11-05 2026-11-05 503 0.1885`, `DOW DIA 2026-11-05 2026-11-05 30 0.1247`, les
valeurs de l'essai.

### Relevés des directions publiées (auteur, 08/11/2026)

La publication de 01:49:35 UTC, deux minutes après le déploiement de la #213, n'avait ni largeur ni chemin de matériau
pour les indices : calculée par un worker encore sur l'ancien code (le même calcul refait sur le serveur avec le graphe
et les positions du moment donnait la largeur et les chemins). Les publications suivantes les portent :

| Publication (UTC) | S&P 500 (intelligence) | Dow (intelligence) | NVDA (intelligence) |
|---|---|---|---|
| 04:21:37 | sans sens, −0,023, ignorance 0,993 | sans sens, 0, ignorance 1,0 | baisse, −2,28, ignorance 0,392 |
| 05:10:26 | sans sens, −0,023, ignorance 0,991 | sans sens, 0, ignorance 1,0 | baisse, −2,41, ignorance 0,212 |
| 20:05:06 | sans sens, −0,023, ignorance 0,994 | sans sens, 0, ignorance 1,0 | baisse, −0,712, ignorance 0,674 |

Le sens signé du S&P 500 vient du néodyme et du gallium de quelques sociétés (2 % et 0,3 % de l'indice) ; le Dow n'en a
aucun, ses sociétés de la table ne touchant aucun matériau actif. La largeur suit les matériaux actifs du graphe
(gallium 0,52 et 0,36, europium, dysprosium ; le cuivre à 20:05). Aucune direction d'indice ne vient des matériaux :
l'ignorance n'est lue par aucun moteur (décision à part, addendum 97).

## Addendum du 08/11/2026 (100) — L'ignorance d'OMEGA lue par les deux moteurs ; Almonty sans pays de production

### Constat

OMEGA publie depuis l'addendum 75 l'ignorance de chaque appréciation (part de son exposition sans sens), et la largeur
sectorielle des indices y entre depuis l'addendum 97. Aucun moteur ne la lisait : le v2 comptait une lecture d'OMEGA,
même neutre, comme entièrement connue dans la part connue de la conviction qui fixe la taille (25 % du poids) ; le v1,
qui prend sa direction complète, ne baissait sa confiance que de l'ignorance de l'Oracle (0,2 × ignorance). Relevés du
08/11/2026 : S&P 500 et Dow ignorants à 99–100 % sur leurs matériaux, comptés comme une certitude de calme ; NVDA 21 à
67 %.

Almonty (tungstène) portait le Canada, pays de son siège ; ses mines sont Panasqueira (Portugal) et Sangdong (Corée du
Sud). Le rapport de gestion du 2T 2026 (11/08/2026, lu en entier) ne publie aucun volume par mine : « −20,8 % » sur un an à
Panasqueira ; Sangdong en exploitation commerciale depuis décembre 2025, usine « en mise en service et montée en
cadence », achèvement attendu au 3T 2026. Le rapport du 3T n'est pas publié au 08/11.

### Décisions de l'auteur (08/11/2026)

- Les deux moteurs lisent l'ignorance de la lecture d'OMEGA qu'ils utilisent déjà, par leur propre canal d'incertitude :
  - v2 : la part inconnue d'OMEGA dans la taille est son ignorance (lecture « intelligence ») au lieu de 0 ;
  - v1 : la confiance baisse de 0,2 × ignorance d'OMEGA (direction complète), le coefficient de l'Oracle.
  Le v1 n'a pas de part connue : sa taille vient de sa confiance (risk_manager), pas de double compte.
- Une ignorance absente (aucune exposition) est un vrai zéro. Une lecture archivée avant la bascule (forme compacte à
  cinq éléments) garde l'ancienne règle, explicitement : aucune valeur par défaut n'est inventée pour les rejeux.
- Almonty : aucun pays de production tant que la production par mine n'est pas publiée (comme Nvidia) ; le code ne lui
  donne alors aucune direction de substitution (règle 8). REMX perd ce chemin pour 3,23 % du fonds. Répartition par
  site (addendum 96) au prochain rapport qui publie les volumes.

### Ordre de grandeur (relevés du 08/11/2026)

| Actif | Ignorance d'OMEGA | Taille v2 (part d'OMEGA : 25 %) |
|---|---|---|
| S&P 500, Dow | 0,99 à 1,0 | environ −25 % |
| NVDA | 0,21 à 0,67 | −5 à −17 % |

### Effet sur les moteurs

Entrées des deux moteurs pendant la période fantôme : bascule le 08/11/2026 à 22:18:50 CET (21:18:50 UTC).

### Tests

`Flask/modules/tradebot/tests/test_omega_ignorance.py`, 6 tests, tous en échec sur `main`, puis en succès : forme
compacte portant l'ignorance publiée (et la forme à cinq éléments d'une publication antérieure), valeur lue par le moteur
(ignorance, zéro sans exposition, ancienne règle pour une archive), OMEGA neutre ignorant à 99 % compté comme inconnu
dans la taille, contribution d'OMEGA portant son ignorance, confiance du v1 baissée de 0,2 × ignorance (sans malus pour
une publication sans le champ), Almonty sans pays de production dans le panier de REMX. Doublures : publications et
décisions simulées ; les valeurs réelles se lisent dans les évaluations v2 et les décisions v1 après la bascule.

## Addendum du 08/11/2026 (101) — Hang Seng : la fiche mensuelle de l'indice, lue en observation

### Constat

Le fichier d'iShares 3115 est refusé au serveur (HTTP 403, addendum 99). Recherche de l'auteur sur hsi.com.hk (Hang Seng
Indexes, `robots.txt` : tout autorisé), essais du 08/11/2026 :

- l'API de la page de l'indice (`constituent/metadata/v2`) donne la liste complète (95 valeurs au 06/11/2026, par
  sous-indice) sans aucun poids (contribution en points vide), et les 10 premières (`data=top10`) avec leur rang, sans
  poids ; la liste complète avec poids (`data=all`) est refusée (HTTP 400) ;
- `historical_pe` et `historical_dy` : PER et rendement mensuels de l'indice et de ses quatre sous-indices, sans
  composition ; `hist_hsi.xlsx` : historique des entrées et sorties, sans poids ; `IM_hsi.pdf` : règles de l'indice ;
- **fiche mensuelle (`factsheets/en-hk/hsi.pdf`)** : les 50 premières valeurs, avec leur poids et leur secteur HSICS,
  au 30/09/2026 (89,98 % de l'indice ; les 45 autres, 10,02 %, n'y figurent pas).

Hang Seng publie qui est dans l'indice, mais pas le poids de chaque valeur au-delà des 50 premières : la composition
complète est réservée à ses abonnés. Lecture du code de la page publique (08/11/2026, 5 Mo) : l'adresse publique des
composantes n'est appelée qu'avec `data=top10` et `data=rt`, le mot « weighting » n'y figure pas ; le reste passe par
`pub/subscription/dataSubscription` et `marketSubscription`, non interrogées (données d'abonnés). Elle n'est pas reconstituée (capitalisations, plafond de 8 %) : ce serait une
estimation de notre fabrication. L'API bancaire de Hang Seng Bank (developer.hangseng.com, demandée par l'auteur) décrit
les produits de la banque, pas l'indice.

### Décisions de l'auteur (08/11/2026)

- Voie intermédiaire : la fiche mensuelle est lue et **publiée en observation** (couverture, largeur, écart d'une fiche
  à la suivante), hors des directions d'OMEGA, tant que cet écart n'a pas été mesuré. Des poids vieux d'un mois à six
  semaines ne sont pas la composition du jour (objection de l'option B, addendum 99).
- Correspondance HSICS → GICS (`chain_sectors_gics.HSICS_SECTORS`) : libellés identiques ou proches (Healthcare →
  Health Care, Telecommunications → Communication) ; l'étiquette du fournisseur est gardée (Tencent : « Information
  Technology » chez Hang Seng, « Communication » chez GICS) ; Properties & Construction → Real Estate (les quatre
  valeurs de la fiche sont des foncières ; aucune chaîne ne les relie à un matériau) ; Conglomerates (CK Hutchison,
  CITIC) : sans équivalent, sans secteur.
- Remarque de l'auteur, notée pour la fragilité des « pays types » : la faiblesse structurelle des marchés asiatiques
  vient de l'immobilier chinois ; elle relève de la couche de fragilité (prix des logements neufs des 70 villes, ventes
  ; à Hong Kong, l'enquête mensuelle des prêts immobiliers de la HKMA : 117 mois, décembre 2016 à août 2026, taux de
  défaut complet, arrondi au centième de point), pas des matériaux.

### Changement

- `fund_holdings.parse_hsi_factsheet` (pypdf, déjà une dépendance) ; `FUNDS['HSI']` : fiche mensuelle, `observation`,
  durée de vie de la clé 45 jours ; `DIRECTION_FUNDS` : les fonds lus par OMEGA (le Hang Seng n'y est pas).
- Tâche des positions : pour un fonds en observation, la largeur et l'historique des écarts (`turnover_history` :
  moitié de la somme des écarts de poids entre deux fiches, en points) sont publiés avec la clé.

### Essai (fiche du 30/09/2026)

50 valeurs, 10,02 % de l'indice hors de la fiche ; BYD, seule société de la table des acteurs, 1,69 % de l'indice
(lithium, utilisatrice finale) ; largeur : lithium 0,34, cobalt 0,42, cuivre 0,38. Le téléchargement depuis le serveur
n'est pas vérifié ici.

### Tests

`Flask/modules/core/tests/test_hsi_observation.py`, 5 tests sur la vraie fiche : lecture (date, 50 valeurs, HSBC, part
hors de la fiche), étiquette du fournisseur gardée et conglomérats sans secteur, BYD et la largeur (banques, foncières,
conglomérats n'y entrent jamais), écart entre deux fiches, Hang Seng hors des directions. Sur le code de la #214, la
collecte échoue (lecteur absent). Contrôle sur le serveur après le passage de la tâche :

    redis-cli --raw GET funds:holdings:HSI | python3 -c "import json,sys; t=sys.stdin.read().strip(); \
      t or sys.exit('clé absente'); d=json.loads(t); print(d['as_of'], len(d['holdings']), d['unlisted_weight'], \
      d['coverage'], d.get('turnover_history'))"

## Addendum du 11/11/2026 (102) — Séries de l'étude d'événements multi-blocs dans l'archive des prix

### Contexte

Étude d'événements multi-blocs (addendum 85, décision 2) : brouillon de protocole et listes d'événements validées pays
par pays par l'auteur (`Flask/modules/archive/protocols/multibloc_political_crises_DRAFT.md`, fixé depuis sous `multibloc_political_crises.md`, addendum 103 ; première vague close le
10/11/2026, dates confirmées sur sources le 11/11/2026). Aucun rendement n'est calculé avant que le protocole soit fixé.
Trois pays de la première vague n'avaient pas de série assez longue dans l'archive.

### Changement

`prices.UNIVERSE` (159 actifs) : indices Sensex (`^BSESN`), BIST 100 (`XU100.IS`), TAIEX (`^TWII`) ; Halyk Bank
(`HSBK.IL`) et Kazatomprom (`KAP.IL`), certificats cotés à Londres, approximations **nommées** du marché kazakh (l'indice
KASE est absent de Yahoo), rangés parmi les actions et jamais présentés comme un indice (décision de l'auteur du
10/11/2026). Le Nifty (`^NSEI`) ne commence qu'en 09/2007 dans Yahoo ; le Sensex devient la série de l'Inde pour
l'étude. Un actif sans séance archivée est rattrapé en entier (`period='max'`) au passage suivant.

### Essai (API chart de Yahoo, 10/11/2026, depuis le conteneur de développement)

Premières séances mensuelles : `^BSESN`, `XU100.IS`, `^TWII` 06-07/1997 ; `HSBK.IL` 12/2006 ; `KAP.IL` 11/2018 (`KAP.L`
ne commence qu'en 06/2026). Pakistan (`^KSE`, `^KSE100`, `KSE100.KA`) : aucune série, le pays reste source seulement.
Le rattrapage depuis le serveur n'est pas vérifié ici.

### Tests

`test_prices.py::test_the_universe_holds_the_long_series_of_the_multibloc_event_study` : échoue sur l'ancien code
(`KeyError: '^BSESN'`), passe ; suite de l'archive : 177 réussis, 19 ignorés. Aucune entrée des moteurs du Trade-Bot :
l'univers déclaré nourrit l'archive, pas le registre des actifs. Contrôle sur le serveur après le passage de la tâche :

    psql "$DATABASE_URL" -c "SELECT key, MIN(ts)::date, MAX(ts)::date, COUNT(*) FROM series_archive \
      WHERE source = 'prices:yfinance' AND key IN ('^BSESN','XU100.IS','^TWII','HSBK.IL','KAP.IL') GROUP BY key"

## Addendum du 11/11/2026 (103) — Étude d'événements multi-blocs : le protocole (fixé avant tout calcul)

Protocole validé par l'auteur, point par point (P1 à P13), le 11/11/2026, et fixé AVANT tout rendement, comme
l'addendum 85. Il répond à la décision 2 de l'addendum 85 : la règle d'OMEGA qui fait peser chaque crise politique à -1
sur les actions du pays (classe C) n'est pas soutenue pour les États-Unis et n'y est pas corrigée ; elle est mise à
l'épreuve ailleurs, sur d'autres pays et d'autres blocs, par un protocole écrit d'abord.

Texte de référence : `Flask/modules/archive/protocols/multibloc_political_crises.md`, dans l'état du commit qui fixe ce
protocole. Il contient aussi les listes d'événements validées pays par pays (première vague : France, Allemagne,
Royaume-Uni, Japon, Corée du Sud, Inde, Chine, Hong Kong, Turquie, Taïwan, Kazakhstan ; trois groupes : crises,
défiance, crises interétatiques), les décisions de l'auteur (06-11/11/2026) et la section « Confirmations » (dates
données de mémoire vérifiées sur sources datées le 11/11/2026, corrections comprises). Les résultats s'ajouteront sous
cet addendum, sans modifier le protocole ni les listes.

#### P1. Questions

1. **Crise intérieure** dans le pays X : le marché de X baisse-t-il au-delà de l'ordinaire ? Et les marchés de son bloc,
   et ceux des autres blocs (matrice) ?
2. **Défiance** : même mesure, à part. Puis le précurseur : une défiance est-elle suivie d'une crise dans le même pays
   plus souvent que le hasard ne le voudrait ?
3. **Crise interétatique** : même mesure, à part ; puis les répercussions intérieures (violences dans le pays après le
   choc) et la confrontation au poids conflit → marchés d'OMEGA (0,75, demi-vie de 5 jours).
4. **Anticipation d'OMEGA** : pour les chocs que l'archive couvre, les signaux d'OMEGA sur le pays montaient-ils avant
   la publication ?

#### P2. Événements

- Les listes de ce brouillon, dans leur état du jour de la validation (dates confirmées, corrections et décisions de
  l'auteur comprises), recopiées dans le code (`EVENTS`, une ligne par événement : pays, groupe, type, choc, heure si
  connue, intitulé, source). Les effets « boule de neige » ne sont jamais des événements.
- Un événement marqué CONFUSION est mesuré et publié, mais n'entre pas dans l'estimation ; une variante de robustesse
  l'y fait entrer.
- Un événement dont la base tombe avant la première séance de la série d'un marché est absent pour ce marché, avec sa
  raison ; jamais un zéro.

#### P3. Marchés

| Pays | Série | Depuis |
|---|---|---|
| France | ^FCHI | archive |
| Allemagne | ^GDAXI | archive |
| Royaume-Uni | ^FTSE | archive |
| Japon | ^N225 | archive |
| Corée du Sud | ^KS11 | archive |
| Inde | ^BSESN (Sensex) | 07/1997 |
| Chine | 000001.SS (contrôle : 000300.SS) | 07/1997 (2005) |
| Hong Kong | ^HSI | 12/1986 |
| Turquie | XU100.IS | 07/1997 |
| Taïwan | ^TWII | 07/1997 |
| Kazakhstan | HSBK.IL et KAP.IL, chacun à part, approximations nommées | 12/2006 ; 11/2018 |
| États-Unis (colonne seulement) | ^GSPC | archive |
| Zone euro (colonne seulement) | ^STOXX50E | archive |

Pakistan : aucune série, source seulement. Rendements en monnaie locale, sur la clôture (`close`) de l'archive
(`series_archive`, `prices:yfinance`). Pas de conversion en dollars : l'archive n'a pas les changes de la roupie, de la
livre turque, du won, du dollar de Taïwan ni du tenge. La dérive d'un marché à forte inflation (Turquie) est neutralisée
par le placebo du même marché (P5).

#### P4. Séance 0 et fenêtres

- Choc à l'heure connue : base = dernière clôture du marché M strictement avant le choc (heure UTC) ; séance 0 = la
  séance suivante. Choc à l'heure inconnue : base = dernière clôture de M avant le jour du choc (heure locale de X) ; le
  jour du choc est donc toujours dans la fenêtre.
- Heures de clôture locales (pour le seul passage choc → base), relevées le 11/11/2026 (investisseurs-heureux.fr,
  données au 10/11/2026) : Paris et Francfort (Xetra) 17 h 30 ; Londres 16 h 30 (aussi pour HSBK.IL et KAP.IL) ;
  Tokyo 15 h 30 ; Séoul 15 h 30 ; Mumbai (BSE) 15 h 30 ; Shanghai 15 h ; Istanbul 18 h ; Taipei 13 h 30 ;
  New York 16 h. Hong Kong (absent de la page) : 16 h, enchère de clôture jusqu'à 16 h 10 depuis le 25/07/2016 (HKEX).
  Changements d'horaire datés : Tokyo 15 h jusqu'au 01/11/2024, 15 h 30 depuis le 05/11/2024 (JPX, Jiji) ; Séoul 15 h
  jusqu'au 29/07/2016, 15 h 30 depuis le 01/08/2016 (Korea JoongAng Daily, Bloomberg) ; Istanbul 17 h 30 jusqu'au
  11/11/2016, 18 h depuis le 14/11/2016 (Borsa Istanbul, HSBC). Hong Kong avant 2012 : non relu.
- Fenêtres : 1, 5 et 20 séances du marché M, de la base à la clôture de la séance k. Fenêtre de décision : 5 séances.

#### P5. Placebo

Pour un marché M et un pays X : toutes les fenêtres de 5 séances de M dont la base est à plus de 20 séances de tout
événement de X (tous groupes), sur la période où M a une série. Le placebo de la colonne « même pays » est donc celui
du marché du pays lui-même.

#### P6. Matrice

- Lignes : pays de la crise X. Colonnes : chaque marché M. Chaque case lit la relation entre X et M **à la date du
  choc** (jamais un instantané d'aujourd'hui : les appartenances sont datées) : même pays ; même État (Chine et Hong
  Kong) ; même bloc militaire ; même bloc économique ; autre bloc.
- Logique des blocs (décision de l'auteur du 11/11/2026) : les alliances militaires d'abord, les alliances économiques
  ensuite ; l'ordre dépend de l'état de la relation entre X et M :
  - **en paix**, la logique économique est première : un bloc économique commun donne « même bloc économique » ; sinon
    un bloc militaire commun donne « même bloc militaire » ; sinon « autre bloc » ;
  - **en tension**, la logique militaire prend le dessus : un bloc militaire commun donne « même bloc militaire » ;
    sinon « autre bloc », même si un bloc économique est partagé (l'Inde et la Chine pendant Galwan). L'article 5 de
    l'OTAN n'oblige pas chaque membre à entrer dans un conflit ; les conséquences passent alors par les sanctions et les
    boycotts (guerre asymétrique), ce que mesure le marché.
  - Tension entre X et M, datée et vérifiable (validée par l'auteur le 11/11/2026) : (i) une crise interétatique de
    l'étude entre X et M dans les 252 séances précédentes, ou (ii) une dyade de conflit interétatique active entre X et
    M dans l'année, lue dans UCDP (connecteur existant, `game_theory/conflicts.py`). Sinon : en paix.
- Blocs militaires : ceux de `Flask/lib/blocs.py` (OTAN, OTSC, traités de défense américains avec le Japon, la Corée,
  les Philippines, ANZUS, etc.), déjà datés et sourcés.
- Blocs économiques à ajouter à `blocs.py`, sourcés et datés, avant le code : Union européenne (déjà présente) et union
  douanière UE-Turquie (31/12/1995) ; BRICS ; RCEP (2022) ; CPTPP (2018, Royaume-Uni en 2024) ; Union économique
  eurasiatique (2015) ; ALENA puis ACEUM (1994, 2020). Les accords bilatéraux (UE-Japon, etc.) n'en sont pas.
  Organisation de coopération de Shanghai : niveau économique (décision de l'auteur du 11/11/2026 : « marchepied » de
  la nouvelle route de la soie, sans clause d'assistance, entre des pays aux tensions latentes anciennes).
- Limite notée par l'auteur : un bloc ne pèse pas de la même façon sur tous ses membres (poids géopolitique,
  leadership ; un bloc est parfois « subi »). L'étude ne le mesure pas ; les cases sont publiées par couple (X, M), ce qui
  laisse voir une asymétrie (crise aux États-Unis vers ses alliés, crise chez un allié vers les États-Unis) sans la
  supposer.
- Agrégats publiés : par case (X, M) ; par relation, toutes crises confondues.

#### P7. Règle de décision (par case, crises intérieures)

Une case est **soutenue** si, à 5 séances :
1. au moins 5 événements y sont mesurés (sinon : « insuffisant », absent, jamais zéro) ;
2. le marché baisse dans la majorité des événements ;
3. le rendement médian est sous le 25e centile du placebo de la case (miroir du 75e centile de l'addendum 85).

Publiés avec chaque case : nombre d'événements, médiane, intervalle (bootstrap des événements, 2 000 tirages, graine
20261111, 5e et 95e centiles), et la part de 2 000 tirages de n fenêtres du placebo dont la médiane est aussi basse
(probabilité de permutation, publiée, hors règle). Avec 12 marchés et 11 pays, des cases passeront par hasard : le
nombre de cases soutenues est publié à côté du nombre qu'on attendrait sans aucun effet (calculé sur le placebo).

#### P8. Usage prévu (fixé avant les résultats)

- Règle d'OMEGA (crise politique : -1 sur les actions du pays, classe C), **par pays X**, case « même pays » :
  soutenue → la règle reste ; non soutenue avec au moins 5 événements → sa masse passe à l'ignorance pour X (plus de
  sens, seulement de l'incertitude). Pays de moins de 5 événements : la décision se prend par classe de régime (P9),
  sur les événements de tous les pays de la classe, l'année de chaque choc (décision de l'auteur du 11/11/2026 :
  l'influence d'un petit pays est limitée, et il dépend d'un pays « parrain »). Un événement sans classe (P9) n'entre
  pas dans ce regroupement.
- Toute modification d'OMEGA est une décision datée, consignée dans la table des dates de bascule, appliquée aux deux
  moteurs de la même façon.
- Cases « même bloc » et « autre bloc » : publiées, aucun usage automatique (OMEGA n'a pas de règle de propagation à
  corriger) ; une règle nouvelle demanderait son propre protocole.
- L'étude est versée à l'Archiviste comme précédent, lue par le dossier, jamais comme seconde preuve chiffrée.

#### P9. Régimes

Classification V-Dem « Regimes of the World » (Our World in Data, CC-BY, annuelle), pour le pays et l'année du choc :
autocratie fermée, autocratie électorale, démocratie électorale, démocratie libérale. Lecture descriptive : médianes
par classe, sans règle (trop peu d'événements par classe). Connecteur à écrire (le fichier est essayé, 205 pays,
1789-2025) ; une année absente (2026) laisse la classe absente (décision de l'auteur du 11/11/2026), jamais reprise de
l'année précédente. Le connecteur relit le fichier publié à intervalle régulier : une classe absente se remplit d'elle-
même quand V-Dem publie l'année, et la lecture par classe est refaite (versée à l'Archiviste comme le reste de l'étude).

#### P10. Défiance et précurseur

- Défiance : P4 à P7 à l'identique, groupe à part ; aucun usage automatique.
- Comptage publié : défiances par pays et par année ; en Chine, borne basse (China Dissent Monitor à partir de 2022,
  sous réserve de sa licence ; avant, absent).
- Précurseur : part des défiances suivies d'une crise du même pays dans les N séances, contre la même part pour des
  dates tirées au hasard dans la période du pays (2 000 tirages, graine 20261111). N = 63 séances (environ trois mois)
  en principal, 126 en variante ; seuil : 95e centile du tirage, plus exigeant que P7, car un précurseur ajouterait une
  entrée à OMEGA quand P7 n'en retire qu'un sens (validé par l'auteur le 11/11/2026).
- Usage : soutenu → proposition d'un signal faible pour OMEGA, sous protocole propre ; rien d'automatique.

#### P11. Crises interétatiques

- P4 à P7, groupe à part, pour chaque pays du couple qui a un marché, et la matrice.
- Confrontation à OMEGA : les rendements médians à 1 et 5 séances sont publiés à côté du poids conflit → marchés
  (0,75, demi-vie de 5 jours) ; aucune correction automatique.
- Répercussions intérieures : nombre d'événements de violence intérieure du pays dans les 14 jours après le choc,
  contre les fenêtres de 14 jours du placebo ; l'attribution de ces violences n'est jamais mesurée.
  Essai d'ACLED sur le serveur (11/11/2026) : refusé. Le jeton OAuth (`acleddata.com/oauth/token`) et la lecture
  renvoient 403 avec la page de défi de Cloudflare (« Just a moment... »), pour 2019 comme pour 2025 ; non contourné.
  Source (décision de l'auteur du 11/11/2026) : UCDP GED, violences unilatérales (contre des civils) et non étatiques,
  au jour près ; elle ne compte que les événements mortels : borne basse, écrite comme telle. Le système ne lit
  aujourd'hui que les événements « candidate » de l'année en cours (`game_theory/conflicts.py`). Essai du 11/11/2026,
  depuis le conteneur de développement : le GED 26.1 (`ucdp.uu.se/downloads/ged/ged261-csv.zip`, 39 Mo, public, modifié
  le 08/06/2026) couvre 1989-2025 ; l'API de l'UCDP exige désormais un jeton (401), le fichier non. Inde : violences
  unilatérales surtout le fait des insurgés du Cachemire et des maoïstes ; la dyade non étatique « Hindus (India) –
  Muslims (India) » existe (246 événements, 1989-2025), avec ses pics aux grandes émeutes connues (1990, 1992, 2002,
  2013, 2020). Seules les violences mortelles d'une dyade enregistrée y entrent : le harcèlement, les agressions sans
  mort et les destructions de lieux de culte sans victime n'y sont pas. L'essai a porté sur la couverture de la source
  (deux fenêtres lues pour s'en assurer), pas sur la question : aucun résultat n'en est tiré.
  Seconde lecture proposée : ACLED par HDX, que le système lit déjà et qui répond au serveur (`sec:acled:summary`,
  « ACLED via HDX », 13 136 événements, relevé du 11/11/2026) : fichiers par pays « civilian_targeting » et
  « demonstration » (manifestations et émeutes), agrégés par mois et par région (`acled_hdx_connector.py`). Mesure
  mensuelle, plus grossière : événements du mois du choc et du mois suivant, contre les paires de mois du pays sans
  événement de l'étude. Couverture de l'Inde par ACLED : à relever dans le fichier.

#### P12. Anticipation d'OMEGA

Pour les chocs postérieurs au début des séries d'OMEGA dans l'archive : moyenne d'un signal de risque du pays sur les
20 jours avant la publication, contre les fenêtres de 20 jours du placebo. Relevé du serveur (11/11/2026) : l'archive
tient 32 métriques d'OMEGA (`sqlite:omega_timeseries`), depuis le 01/10/2026 (certaines depuis le 22/10), toutes
globales (cours, volumes, `conflict_events`, `news_count`, `sentiment_negative`, `weak_signals`...), aucune par pays ;
SDR : relevés horaires depuis le 24/02/2026, quotidiens depuis le 19/04/2026. Un seul choc de l'étude tombe après le
01/10/2026 (France, 01/10/2026). P12 n'est donc pas mesurable aujourd'hui. Complément décidé par l'auteur
(11/11/2026) : archiver dès maintenant un signal d'OMEGA par pays, pour un test sur les chocs à venir, sans tout
reprendre à la main le cas échéant. Définition proposée, à valider avec le code : par jour et par pays (ISO 3166-1), le
nombre d'événements du graphe d'OMEGA dont le lieu est établi dans ce pays, et la somme de leurs poids ; un événement
dont le pays n'est pas établi (zone de théâtre seule, « Global ») n'est compté pour aucun pays (règle 8). Lecture descriptive (peu d'événements), aucun usage automatique.

#### P13. Ce que l'étude ne dit pas

Aucune causalité : une baisse après un choc peut avoir d'autres causes, d'où le placebo, les CONFUSION et la variante
sans événements voisins (deux chocs du même pays à moins de 20 séances : signalés, et une variante les retire). Les
doublures des tests prouvent le calcul, pas le résultat ; les vraies valeurs se lisent sur le serveur.

#### Code (11/11/2026, avant tout calcul sur données réelles)

- `Flask/lib/blocs.py` : blocs économiques datés et sourcés (union douanière UE-Turquie, BRICS, OCS au niveau
  économique, RCEP, CPTPP, Union eurasiatique, ALENA puis ACEUM) ; `ECONOMIC_LEVEL`, `MILITARY_LEVEL`. Aucun engagement
  d'alliance ajouté ; le Politico-Meter ne lit que les blocs de ses personnalités (l'UE) : aucun effet ailleurs.
- `Flask/lib/regimes.py` : classes V-Dem année par année ; une année non publiée reste absente.
- `Flask/modules/archive/multibloc_events.py` : les 188 événements du protocole (7 CONFUSION). Lectures du protocole
  rendues explicites : le choc d'une défiance électorale ou d'une élection partielle est le jour du résultat (choc
  public) ; « 10-11/12/2019 » (Inde) est lu au 10/12 ; une heure seulement probable (vote du 09/12/2016 en Corée) est
  traitée comme inconnue.
- `Flask/modules/archive/multibloc_study.py` : P4 à P11 ; lectures explicites : une crise interétatique est datée dans
  le fuseau de sa première partie qui a un marché ; les 252 séances de la tension se comptent sur le marché du pays
  ligne ; la colonne de la zone euro (^STOXX50E) n'a pas de pays et sa relation est « non classée » ; pour un pays de
  moins de 5 événements, la classe de régime retenue est celle de son dernier choc mesuré ; le placebo d'une classe
  réunit ceux des marchés des pays qui la composent.
- `Flask/lib/omega_country_signal.py` (P12) : un point par jour et par pays, écrit après chaque reconstruction du graphe
  d'OMEGA (`scheduled_tasks`), lu par l'archive (`omega:country_signal:history`).
- Hong Kong (décision de l'auteur du 11/11/2026) : par convention, Hong Kong est compté dans l'ensemble chinois.
  `omega_zones.PLACE_COUNTRIES` rattache « Hong Kong » à la Chine ; le dictionnaire ne le reconnaissait pas (un événement
  situé là n'avait aucun pays ; un article sur Hong Kong est désormais localisé « Chine »). `countries_named` sert aussi
  au graphe d'OMEGA (liens vers les producteurs, contrôles à l'exportation, localisation des articles) : c'est un
  changement d'entrée possible des deux moteurs, à dater au déploiement dans la table des bascules. Le marché de Hong
  Kong reste une série à part dans l'étude (relation « même État »). Test : échoue sur l'ancien `omega_zones`, passe ;
  tests d'OMEGA : 198 réussis.
- Répercussions (P11) : GED 26.1 téléchargé à chaque passage (1989-2025 ; un zéro dans la couverture est mesuré) ; ACLED
  par HDX par le connecteur existant. HDX oppose au serveur un contrôle anti-robot depuis le 02/11/2026 (addendum 78) :
  le connecteur se rabat sur son cache disque ; un pays sans cache (Inde, Chine, Turquie...) est absent, avec la raison.

Tests : `test_blocs_economic.py` (4, échouent sur l'ancien `blocs.py`), `test_regimes.py` (3, extrait du vrai fichier),
`test_multibloc_study.py` (11), `test_omega_country_signal.py` (4), sur séries et graphes synthétiques : ils prouvent le
calcul, pas le résultat. Un passage complet sur séries aléatoires (14 secondes) a trouvé deux défauts, corrigés avant
tout calcul réel : un événement antérieur au début d'une série faisait échouer la variante « sans voisins » ; deux chocs
d'une même base n'étaient pas comptés comme voisins. Ce passage a aussi calculé le précurseur, qui ne dépend que des
dates : sur un calendrier approximatif (jours ouvrés, sans fériés), donc sans valeur de résultat ; le protocole était
déjà fixé.

Commande (serveur, après fusion et déploiement, une fois les cinq séries rattrapées par l'archive) :

    cd /var/www/geopol && set -a && . ./.env && set +a && \
      .venv/bin/python3 -m Flask.modules.archive.multibloc_study /var/www/geopol/instance/multibloc_study.json

Le résultat complet est écrit dans le fichier ; le résumé imprimé donne les cases soutenues contre le nombre attendu par
hasard, les décisions par pays (P8), le précurseur, les séries en erreur et l'état des sources (ACD, V-Dem, GED, HDX).

### Résultats (passage du 14/11/2026 sur le serveur), lus selon le protocole

Le protocole et les listes ne sont pas modifiés. Contexte du passage : UCDP/PRIO ACD 26.1 ; classes V-Dem lues (dernière
année 2025) ; poids conflit → marchés d'OMEGA 0,75 (demi-vie de 5 jours) ; aucune série en erreur ; les cinq séries
ajoutées couvrent ^BSESN et XU100.IS depuis le 01/07/1997, ^TWII depuis le 02/07/1997, HSBK.IL depuis le 14/12/2006 et
KAP.IL depuis le 13/11/2018.

**Ensemble de la matrice (P7)** : moins de cases soutenues que le hasard n'en donnerait sans aucun effet, dans les trois
groupes.

| Groupe | Cases | Soutenues | Attendues par hasard | Cases soutenues |
|---|---|---|---|---|
| Crises intérieures | 154 | 1 | 5,61 | Turquie → XU100.IS, même pays : médiane -3,94 %, 12 événements |
| Défiance | 154 | 3 | 5,67 | Allemagne → ^BSESN (-1,72 %, 6) et → ^HSI (-2,02 %, 6) ; Hong Kong → XU100.IS (-3,22 %, 5) ; toutes « autre bloc », sans usage (P8) |
| Crises interétatiques | 84 | 0 | 2,66 | aucune |

L'hypothèse générale (une crise intérieure fait baisser le marché du pays au-delà de l'ordinaire) n'est pas soutenue. Le
seul effet plausible au niveau d'un pays est la Turquie ; avec 154 cases, il peut lui aussi venir du hasard.

**Décisions par pays (P8, case « même pays » des crises, 5 séances)**

| Pays | Base | Événements | Médiane | Statut | Usage dans OMEGA |
|---|---|---|---|---|---|
| Chine | pays | 8 | +1,13 % | non soutenue | ignorance |
| Allemagne | pays | 5 | +1,83 % | non soutenue | ignorance |
| France | pays | 12 | +0,86 % | non soutenue | ignorance |
| Royaume-Uni | pays | 9 | +0,68 % | non soutenue | ignorance |
| Hong Kong | pays | 5 | +0,43 % | non soutenue | ignorance |
| Japon | pays | 15 | +0,53 % | non soutenue | ignorance |
| Corée du Sud | pays | 6 | -0,70 % | non soutenue | ignorance |
| Taïwan | classe : démocratie libérale | 46 | +0,58 % | non soutenue | ignorance |
| Turquie | pays | 12 | -3,94 % | soutenue | la règle reste |
| Inde | classe : démocratie électorale | 10 | -3,04 % | soutenue | la règle reste |
| Kazakhstan | classe : autocratie électorale | 13 | -4,08 % | soutenue | la règle reste |

Lecture des regroupements par classe (reconstitués le 14/11/2026 dans le conteneur de développement à partir du fichier
V-Dem publié par Our World in Data et des listes du protocole ; les effectifs retrouvent ceux du serveur, 10, 13 et 46) :
- Inde : sa classe est celle de son dernier choc mesuré (2012, démocratie électorale), lecture du code publiée avant tout
  calcul (ci-dessus). Les 10 mesures : 4 indiennes (1997, 1999, 2004, 2012), 4 turques (2001, 2002, 2007, 2008), la loi
  martiale coréenne (03/12/2024) et l'annonce d'élections anticipées par Sunak (22/05/2024). V-Dem classe l'Inde en
  autocratie électorale depuis 2017 ; cette classe est soutenue elle aussi : la décision est la même dans les deux
  lectures.
- Kazakhstan : 8 des 13 mesures sont turques (2013-2020) ; les 5 autres viennent de 3 chocs kazakhs (2016, 2019, 2022),
  dont deux mesurés sur les deux approximations du marché. Le soutien du Kazakhstan est, pour l'essentiel, celui de la
  Turquie : conséquence de la règle fixée par l'auteur (un petit pays jugé avec sa classe), notée sans la changer.
- Taïwan : 3 chocs propres, jugés avec les 46 mesures de la classe « démocratie libérale » (France, Allemagne,
  Royaume-Uni, Japon, Corée du Sud, Taïwan).

**Défaut trouvé à la lecture, corrigé (14/11/2026)** : le regroupement par classe comptait un choc kazakh une fois par
marché de substitution (HSBK.IL et KAP.IL), alors que P3 les publie « chacun à part » : un choc pesait deux fois dans la
médiane de sa classe. Un choc compte désormais une fois, sur le premier marché du pays dans l'ordre de P3 qui le mesure
(HSBK.IL), le choix déjà fait par le précurseur (P10) ; la même règle vaut pour la lecture descriptive par classe (P9).
Test : `test_an_event_measured_on_two_proxy_markets_counts_once_in_its_regime_class` échoue sur l'ancien code (8 mesures
au lieu de 5), passe. Les cases du marché (P7) ne changent pas. Passage corrigé du 14/11/2026 : la classe « autocratie
électorale » compte 11 mesures (médiane -3,23 %) et reste soutenue ; la décision du Kazakhstan ne change pas.

**Précurseur (P10)** : soutenu aux deux horizons, à une paire près.

| Fenêtre | Défiances | Suivies d'une crise | Part | 95e centile du hasard |
|---|---|---|---|---|
| 63 séances | 69 | 8 | 0,1159 | 0,1014 |
| 126 séances | 69 | 12 | 0,1739 | 0,1594 |

Les 8 paires à 63 séances (reconstituées sur le calendrier, comptes identiques au serveur) : Allemagne, l'AfD au
Bundestag (24/09/2017) → échec de la coalition « Jamaïque » ; l'AfD en tête en Thuringe (01/09/2024) → fin de la
coalition « feu tricolore » (CONFUSION, comptée par P10) ; Royaume-Uni, élections du 08/05/2026 → Makerfield ; Japon,
perte de la majorité à la Chambre haute (20/07/2025) → démission d'Ishiba ; Corée, affaire Choi Soon-sil → destitution de
Park ; Kazakhstan, Janaozen (02/01/2022) → démission du gouvernement trois jours plus tard ; Turquie, l'AKP perd la
majorité absolue (07/06/2015) → Davutoğlu rend son mandat ; municipales du 31/03/2019 → annulation de l'élection
d'Istanbul. Plusieurs paires sont un même épisode plutôt qu'une annonce. Usage (P10) : proposition d'un signal faible
sous protocole propre ; l'auteur a décidé le 14/11/2026 de l'écrire maintenant, avec un délai minimal
(`Flask/modules/archive/protocols/precursor_signal.md`, décision 3 ci-dessous ; la première vague, déjà lue, n'y sert pas
de test).

**Détail des décisions (extraction du fichier complet, 14/11/2026)** : médiane à 5 séances, baisses, intervalle bootstrap
(5e-95e centiles), quartile bas du placebo, probabilité de permutation (part des tirages du placebo dont la médiane est
aussi basse ; publiée, hors règle).

| Pays ou classe | n | Médiane | Baisses | Intervalle | Quartile du placebo | Permutation |
|---|---|---|---|---|---|---|
| Turquie | 12 | -3,94 % | 8 | [-7,21 ; +0,84] | -1,98 % | 0,000 |
| Classe démocratie électorale (GB, IN, KR, TR) → Inde | 10 | -3,04 % | 7 | [-4,65 ; -0,46] | -1,39 % | 0,001 |
| Classe autocratie électorale (KZ, TR) → Kazakhstan | 13 | -4,08 % | 10 | [-9,03 ; -0,45] | -2,24 % | 0,0015 |
| Classe démocratie libérale (DE, FR, GB, JP, KR, TW) → Taïwan | 46 | +0,58 % | 16 | [+0,27 ; +1,78] | -1,31 % | 0,784 |
| Classe autocratie fermée (CN, HK) | 12 | +0,68 % | 3 | [-0,09 ; +2,01] | -1,77 % | 0,7045 |
| Chine | 8 | +1,13 % | 2 | [-0,14 ; +2,44] | -1,76 % | 0,811 |
| Allemagne | 5 | +1,83 % | 0 | [+0,51 ; +2,61] | -1,32 % | 0,9005 |
| France | 12 | +0,86 % | 3 | [+0,11 ; +1,82] | -1,46 % | 0,7905 |
| Royaume-Uni | 9 | +0,68 % | 4 | [-0,96 ; +1,25] | -1,06 % | 0,732 |
| Hong Kong | 5 | +0,43 % | 2 | [-4,73 ; +2,01] | -1,77 % | 0,5505 |
| Japon | 15 | +0,53 % | 6 | [-1,21 ; +3,17] | -1,25 % | 0,675 |
| Corée du Sud | 6 | -0,70 % | 3 | [-9,14 ; +1,55] | -1,65 % | 0,2205 |

Lectures :
- Turquie : effet net et robuste (permutation nulle sur 2 000 tirages ; soutenue avec les CONFUSION et sans les chocs
  voisins, -4,65 % sur 11). Deux chocs extrêmes, la querelle Sezer-Ecevit (19/02/2001, -17,94 %) et la tentative de coup
  d'État (15/07/2016, -13,39 %), sans porter seuls la médiane : 8 baisses sur 12.
- Inde : ses 4 crises propres sont mêlées (-2,78 %, 0,00 %, -3,94 %, +0,74 %) ; son soutien vient de sa classe. Avec ses
  deux CONFUSION (2008, -1,45 % ; 2020, +3,20 %), l'Inde aurait 6 crises, serait jugée seule et ne serait pas soutenue
  (-0,72 %). Décision fragile, notée sans la changer (décision 1 ci-dessous).
- Kazakhstan : ses 3 crises baissent toutes sur HSBK.IL (-2,57 %, -4,55 %, -12,57 %) ; KAP.IL n'existait pas en 2016.
  Relecture à la main du regroupement corrigé (un choc kazakh une fois, sur HSBK.IL) : 11 mesures, médiane -3,23 %, 8
  baisses ; le quartile bas du placebo regroupé (Turquie et HSBK.IL, sans KAP.IL) n'est pas recalculé à la main.
  Passage corrigé du 14/11/2026 (après le déploiement de la #223) : 11 mesures, médiane -3,23 %, soutenue ; la règle
  reste pour le Kazakhstan. Les autres décisions et tous les autres résultats du résumé sont identiques.
- Démocraties libérales : après une crise, le marché du pays MONTE en médiane (+0,58 % sur 46, intervalle excluant 0).
  La règle « -1 » y allait en moyenne contre le sens observé. Aucun usage : P8 ne prévoit qu'un retrait vers l'ignorance ;
  un sens positif demanderait son propre protocole (hypothèse non testée : soulagement après une crise déjà anticipée).
- Variantes : avec les CONFUSION ou sans les chocs voisins, aucun pays ne devient soutenu et la Turquie le reste ; sans
  voisins, Hong Kong et l'Inde n'ont plus que 4 crises (« insuffisante »).

**Lecture descriptive par classe (P9)** : autocratie fermée +0,68 % (12) ; autocratie électorale -4,08 % (13, avant le
correctif du double comptage) ; démocratie électorale -3,04 % (10) ; démocratie libérale +0,58 % (46) ; sans classe : 3
(chocs de 2026, année non publiée par V-Dem).

**Crises interétatiques (P11), confrontation au poids d'OMEGA** : case « même pays », 50 mesures hors CONFUSION, médiane
-0,10 % à 1 séance, -0,76 % à 5 séances ; aucune des 84 cases soutenue (2,66 attendues par hasard). Le poids conflit →
marchés d'OMEGA (0,75, latence 2 h, demi-vie de 5 jours, d'origine non vérifiée) n'est donc pas soutenu par une baisse
mesurable des marchés des pays en crise interétatique. Aucune correction automatique (P11) ; à reprendre dans la suite
d'O3 (asymétrie escalade / désescalade).

**Répercussions intérieures (P11)**, lecture publiée sans règle :
- UCDP GED 26.1 (violences mortelles non étatiques et unilatérales, couverture au 31/12/2025, borne basse) : le placebo
  des fenêtres de 14 jours vaut 0 en médiane pour la Chine, le Japon, la Turquie, Taïwan, les États-Unis, la Russie, le
  Pakistan et les Philippines ; l'Inde, 5 (75e centile : 8). Après les chocs indo-pakistanais et sino-indiens, l'Inde
  compte 0 à 6 événements, sauf Bombay (26/11/2008 : 11) ; Pulwama (14/02/2019) : 0, Galwan (16/06/2020) : 0. Le GED ne
  voit donc pas de hausse des violences mortelles intérieures en Inde après un choc. Hors de l'Inde : la Syrie après
  l'offensive turque du 09/10/2019 (120, 75e centile 14), la Turquie le même jour (6, 75e centile 0), le Pakistan après
  Bombay et Pahalgam (6 chacun, 75e centile 2). Chocs du 29/12/2025 (Chine, Taïwan) : après la couverture, absents.
- ACLED par HDX (paires de mois, depuis 2016 ou 2018 selon le fichier ; Philippines, Pakistan, Russie, Syrie : pays sans
  fichier HDX connu, absents) : en Inde, le ciblage de civils dépasse le 75e centile du placebo (327,75) après Pulwama
  (371) et sa médiane (250) après Pahalgam (301) ; les manifestations restent à peu près au niveau ordinaire (médiane
  2 882,5 ; 3 065 et 3 183). Au-dessus du 75e centile aussi : Turquie, ciblage de civils en octobre 2019 (43 contre 29) et
  en février 2020 (38) ; Chine, mai 2020 (90 contre 69 ; manifestations 415 contre 358, mois chargés par d'autres causes :
  pandémie, loi de sécurité nationale à Hong Kong) ; États-Unis, décembre 2020 (42 contre 28,75).
- Ce que cela dit : les deux crises indo-pakistanaises nées d'un attentat (2019, 2025) sont suivies d'un mois de ciblage
  de civils au-dessus de l'ordinaire, ce que l'hypothèse de l'auteur attendait. Mais ce sont deux cas, la mesure est
  mensuelle et sans auteur des violences (l'attribution n'est jamais mesurée, règle 8), et le GED, limité aux morts, ne
  le voit pas : le harcèlement et les agressions sans mort, que l'hypothèse vise aussi, n'y sont pas.

### Décisions de l'auteur (14/11/2026)

1. P8 s'applique tel quel : dans OMEGA, une crise politique garde son sens (-1 sur les actions du pays, classe C) en
   Turquie, en Inde et au Kazakhstan ; en Chine, en Allemagne, en France, au Royaume-Uni, à Hong Kong, au Japon, en Corée
   du Sud et à Taïwan, sa preuve passe à l'ignorance (exposition sans sens). Les pays hors de l'étude gardent la règle,
   non mesurée ; les États-Unis aussi (addendum 85, décision 2 : la règle n'y est pas corrigée sur leurs données). Le
   regroupement par classe n'est pas rouvert après le résultat : ce serait ajuster la règle après l'avoir vue.
2. Le double comptage du Kazakhstan est corrigé dans l'étude (ci-dessus), qui est relancée sur le serveur.
3. Le précurseur reçoit son protocole propre, avec un délai minimal, écrit avant tout calcul
   (`Flask/modules/archive/protocols/precursor_signal.md`), validé le 14/11/2026 : délai minimal de 20 séances (l'écart
   des chocs voisins de P5 et P13) ; deux échantillons, la deuxième vague de pays et le prospectif (défiances
   postérieures à la fixation, lues quand 20 seront closes) ; soutenu → rendez-vous daté sans direction dans OMEGA,
   jamais automatique ; un usage n'est proposé que si le test est soutenu sur les deux échantillons.

### Entrée du Trade-Bot

Changement d'entrée des deux moteurs par OMEGA (`omega_directions.POLITICAL_CRISIS_IGNORANCE`) : la direction complète et
la direction « intelligence » d'un actif exposé à l'un des huit pays ne reçoivent plus de sens d'une crise politique de ce
pays ; sa preuve s'ajoute à l'exposition, donc à l'ignorance. Le v1 lit la direction complète, le v2 la direction
« intelligence » : les deux moteurs changent de la même façon. Le canal de l'offre n'est pas touché (une crise politique
n'y porte déjà aucun risque). Bascule à dater au déploiement dans la table des dates de bascule.

Tests : `test_omega_political_crisis_p8.py` (9 ; les 5 qui vérifient le changement échouent sur l'ancien code, les 4 qui
vérifient ce qui ne change pas, Turquie, Inde, Kazakhstan et États-Unis, passent sur les deux). Doublures de graphes :
elles prouvent la logique, pas l'état du graphe du serveur.

Commandes (serveur, après fusion et déploiement) :

    cd /var/www/geopol && set -a && . ./.env && set +a && \
      .venv/bin/python3 -m Flask.modules.archive.multibloc_study /var/www/geopol/instance/multibloc_study.json

## Addendum du 11/11/2026 (104) — O3, premier lot : une preuve par théâtre, combinaison bornée, plafonds des carnets

### Constats (exports `tradebot_decisions` et `tradebot_audit` du 11/11/2026, arrêtés à 03:30 CET)

- **Concentration.** Les deux carnets vendaient ensemble les semi-conducteurs et les métaux (NVDA, AMD, SOXX, ASML,
  AMAT, INTC, GFS, TSM, AA, VALE, MP, REMX) sur une même source d'OMEGA (contrôles à l'exportation, #202 et #213). Le
  09/11, entre 14:43 et 16:30 UTC, quatre de ces ventes ont fermé à perte (VALE et AA au stop, AMAT à l'horizon au v1,
  AMAT au stop au v2). Le plafond par scénario du v2 (`MAX_PER_SCENARIO`, 2) ne couvre que cinq scénarios de la théorie
  des jeux : AMD, ASML, AMAT, INTC, GFS, AA, MP, VALE n'en relèvent d'aucun. Le v1 n'avait aucun plafond de ce type.
- **Résultats du v1** (reconstitués du journal d'audit, prix d'ouverture et de clôture, sans frais) : semaines du 19/10
  et du 26/10 : +1 113 et +2 857 (6 et 7 positions) ; du 02/11 et du 09/11 : −587 et −1 274 (7 et 5 positions, les 5
  perdantes). Échantillons trop petits pour conclure ; la signature est celle de paris corrélés.
- **Ordres refusés faute de place.** Le 09/11 à 14:30 UTC, les 13 ordres en attente du v2 ont été refusés par
  `max_positions_8` ; trois positions ont fermé ensuite (AMAT −10,5 %, INTC +7,9 %, PBR +4,7 %), aucun de ces actifs
  n'est revenu : un actif examiné ne revient qu'à l'échéance de son rythme (`rhythm.candidate_reason`). Relevé de
  l'auteur, 11/11 vers 07:30 CET : trois convictions v2 seulement au-delà du seuil (TSM −0,31, en position ; NVDA
  −0,33, refusé le 09/11 ; ASML −0,39) ; le silence du v2 tient surtout au climat (stress global de 40,7 à 35,6).
- **Doublon de théâtre** (relevé du 02/11, addendum 63) : le point chaud du Yémen et l'histoire « Guerre civile au
  Yémen » pesaient comme deux sources sur les semi-conducteurs (−0,570 et −0,307) ; la force était une somme sans borne.
- **Ignorance d'OMEGA lue par le v1** (#214, addendum 100) : au même balayage du 09/11 19:30 UTC, ASML, MP et INTC à
  0,797, SOXX à 0,697, REMX à 0,628. Relevé de l'auteur du 11/11 : ignorance publiée 0,0 pour ASML, INTC et MP,
  0,348 pour SOXX ; REMX et LIT sans direction (0,965 et 1,0). Cohérent avec −0,2 × ignorance ; le calcul exact au 09/11
  n'est pas vérifiable (l'ignorance a varié depuis).

### Décisions de l'auteur (11/11/2026)

1. Une preuve par théâtre, par sens et par actif, la plus forte, sans plancher.
2. Combinaison pondérée acceptée, qui donne obligatoirement un sens : « ou bruité » par sens, la force est la hausse
   moins la baisse et porte le signe du sens dominant. Lecture retenue : les seuils de direction (force 0,15, cohérence
   0,5) restent ; une force faible ou incohérente ne donne pas de direction (règle 8).
3. Composantes publiées ; plafond par moteur dominant dans les deux carnets ; N = 12, K = 2.
4. Réexamen d'un ordre refusé faute de place dès qu'une place se libère, sans cantonner le système à un secteur.
5. Noté pour un lot suivant : profils de trading (« équilibre », « offensif » avec N relevé et 75 % du capital investi),
   bascule manuelle, voire automatique sur un marché haussier ou baissier détecté par les indicateurs (Quant-Lab).

### Code

- `Flask/lib/omega_directions.py` : `theatre_of` (zone d'`omega_zones` d'un événement ; aucune pour un lieu mondial, une
  région large ou un lieu inconnu, ni pour une source qui n'est pas un événement) ; `strongest_per_key` (une preuve par
  clé et par sens), appliqué par source puis par théâtre ; `_judge` combine en « ou bruité » (chaque preuve plafonnée à
  1), publie `components` et `driver` (théâtre, source ou mécanisme : orientation, taux, cascade) dans la direction
  complète comme dans la direction « intelligence ». L'ignorance garde sa définition (part de l'exposition sans sens) ;
  l'exposition perd les preuves écartées, comme pour N3. `directions_from_redis` sépare le calcul de la publication.
- `Flask/modules/tradebot/concentration.py` : `MAX_POSITIONS = 12`, `MAX_PER_DRIVER = 2` ; chaque moteur lit le moteur
  dominant de la direction qu'il lit (direction complète pour le v1, « intelligence » pour le v2). Un actif sans direction
  OMEGA n'appartient à aucun groupe ; une publication illisible n'applique pas ce plafond et le journalise.
- `risk_v2.py` (v2) : plafond total 12, plafond par moteur dominant ; le plafond par scénario est **gardé** (règle
  existante, plus prudente que son remplacement annoncé dans le plan : à confirmer par l'auteur).
- `risk_manager.py` (v1) : plafond total 12, plafond par moteur dominant ; plafonds par couche relevés dans la même
  proportion (× 1,5 arrondi : 4, 6, 3 au lieu de 3, 4, 2 ; lecture à valider), sans quoi leur somme (9) tenait le v1
  sous le plafond total. La part investie de 50 % (`MAX_INVESTED_PCT`, commune aux deux tailles) mord en général avant
  le nombre de positions au v1, dont les positions font 8 000 à 10 000 (le refus « size » d'AMAT le 10/11) ; elle n'est
  pas modifiée (profil « offensif », lot suivant).
- `Flask/modules/tradebot/blocked_orders.py` : un refus de capacité (plafond total, par couche, par moteur, par scénario,
  part investie, caisse) est noté avec le nombre de positions ouvertes ; quand ce nombre baisse, l'actif est réexaminé
  une fois par la décision normale de son moteur (v1 : contexte de déclenchement ; v2 : candidat « place_libre » si sa
  conviction dépasse encore le seuil), les plus anciens d'abord, dans le budget de cinq par balayage. Une note de plus
  de sept jours est oubliée. Les refus antérieurs au déploiement ne sont pas notés : NVDA reviendra par son rythme.
- `Flask/lib/omega_o3_replay.py` : rejeu sur le serveur (commande ci-dessous).

### Effet sur les entrées des moteurs

Les directions d'OMEGA changent pour **les deux moteurs** au premier calcul qui suit le déploiement : une force bornée
(le v2 plafonnait déjà la sienne à 1 ; le v1 lit la direction), des doublons de théâtre retirés (des directions peuvent
disparaître ou changer de force), et la saturation de la fragilité dans la direction complète (une preuve de −0,8
amplifiée par 1,92 donne −1, au lieu de −1,536 ; **correction du 11/11/2026 au soir** : la direction « intelligence » l'est aussi, la fragilité multipliant les preuves à la baisse avant le calcul des deux directions (`omega_directions.compute_directions`, comportement antérieur à O3 ; l'addendum disait le contraire, à tort ; le v2 plafonnait déjà la force lue à 1). Les plafonds et le
réexamen changent l'exécution des deux carnets de la même façon. À dater dans la table des bascules.

### Tests

`test_omega_o3_aggregation.py` (8) : 7 échouent sur l'ancien `omega_directions` (somme 1,5 et 1,7, aucune composante),
le huitième porte sur le script de rejeu. `test_concentration.py` (11) : sur l'ancien code, le fichier ne se charge pas
(modules absents) ; avec les nouveaux modules et l'ancien code des carnets, 5 échouent (plafond par moteur, 12
positions, candidat « place_libre », note du v1). Trois tests existants changent avec la méthode, sans rien perdre de ce
qu'ils vérifient : la fragilité amplifie toujours chaque preuve à la baisse par 1,92 (la force plafonne à −1) ; un fond
et une histoire de deux théâtres donnent 0,698 au lieu de 0,9 (« ou bruité ») ; le plafond total du v2 est 12. Doublures
(carnets, Redis, graphes) : elles prouvent la logique, pas l'état du serveur.

Défaut relevé en chemin, non traité : `omega_zones.zone_of` ne lit pas `PLACE_COUNTRIES` ; une histoire située à « Hong
Kong » n'a pas de zone (aucun théâtre, aucune fusion), alors que `countries_named` la rattache à la Chine (#217).

### Commandes (serveur)

Avant le déploiement :

    redis-cli --raw GET omega:network_graph > /tmp/o3_graphe.json
    redis-cli --raw GET omega:directions > /tmp/o3_avant.json

Après le déploiement :

    cd /var/www/geopol && set -a && . ./.env && set +a && \
      .venv/bin/python3 -m Flask.lib.omega_o3_replay /tmp/o3_graphe.json /tmp/o3_avant.json

Les entrées de marché sont lues au rejeu, pas à la sauvegarde : un écart sur la direction complète peut venir de
l'orientation de marché ; la direction « intelligence » n'en dépend pas.

## Addendum du 11/11/2026 (105) — Profils de capacité des deux carnets ; détecteur de vague (observation) et son protocole

### Décisions de l'auteur (11/11/2026)

1. Profils communs aux deux carnets : Prudent (8 positions, 35 % investis), Équilibre (12, 50 %, le réglage antérieur),
   Offensif (16, 75 %). Le risque par position, les stops et le plafond par moteur dominant ne changent pas.
2. « Prendre la vague » : la capacité offensive ne sert qu'aux paris dans le sens de la vague (achat en vague
   haussière, vente en vague baissière). Constat : le système vend presque toujours ; un profil offensif aveugle au sens
   multiplierait les ventes contre une vague haussière.
3. Valeurs exploitables par la forme de leur tendance : SMA20 et ratio support / résistance.
4. Référence de la vague : le S&P 500 et l'ACWI ensemble (vague déclarée seulement s'ils concordent).
5. Moyenne de 200 séances ; confirmation de 5 séances en équilibre, 3 en offensif.
6. Bascule par un bouton réservé à l'administrateur.
7. Remarque de l'auteur, notée pour la suite : une vague sectorielle (SOXX, chaîne des semi-conducteurs jusqu'à
   l'utilisateur final) serait utile ; la tech pèse lourd (trop ?) dans le S&P 500. Le SOXX est dans l'archive des prix
   (depuis 2001) : rien n'empêche de l'ajouter comme vague d'un secteur, appliquée aux seuls actifs de sa chaîne, avec
   le même détecteur. Le S&P 500 équipondéré (RSP, depuis 2003) mesurerait la largeur sous la concentration.

### Lectures validées par l'auteur (11/11/2026)

- **Ratio S/R** : distance à la résistance la plus proche / distance au support le plus proche pour un achat, l'inverse
  pour une vente ; seuil `MIN_SR_RATIO = 1,5` (gain au moins une fois et demie le risque jusqu'aux niveaux techniques).
- **SMA20** : cours au-dessus de sa moyenne de 20 séances closes pour un achat, au-dessous pour une vente ; toujours
  exigée.
- **Cassure** : un achat dont le cours dépasse toutes les résistances détectées (un support mesuré, aucune résistance
  au-dessus), ou une vente dont le cours est passé sous tous les supports, n'a pas de ratio ; dans le sens de la vague,
  elle est exploitable sans lui (décision de l'auteur : fréquente dans une vague portée par une « hype » ou une forte
  volatilité, le marché de l'IA depuis deux ans, comme dans un marché baissier volatil).
- **Mesure absente** (SMA20, aucun niveau mesuré, analyse périmée de plus de 5 jours) : la valeur n'est pas
  exploitable, le pari garde l'équilibre (règle 8).
- **« La moyenne monte »** : la moyenne de 200 séances au-dessus de sa valeur de 20 séances plus tôt.
- **Protocole V1 à V6** : validé ; l'étude peut être lancée sur le serveur.
- **SOXX** : vague sectorielle de la chaîne des semi-conducteurs, dans une PR suivante (décision de l'auteur).
- **Plafonds par couche du v1** proportionnels au plafond total du profil, arrondis : prudent 3/4/2, équilibre 4/6/3,
  offensif 5/8/4.
- **Profil offensif** : il se déclare avec une vague (« haussière » ou « baissière ») choisie par l'administrateur ;
  sans vague, le réglage est refusé. Le détecteur n'est qu'affiché à côté.

### Protocole de validation du détecteur (fixé avant tout calcul, `Flask/modules/tradebot/wave_study.py`)

V1. Données : clôtures de l'archive (`prices:yfinance`) du S&P 500 (`^GSPC`) et du MSCI ACWI (`ACWI`, coté depuis le
    28/03/2008). Lecture principale : la vague des deux indices, jours communs jusqu'au 31/12/2025. Lecture
    secondaire : le S&P 500 seul, 1990-2025. Les séances de 2026 sont l'échantillon de contrôle, gardé pour après.
V2. Deux variantes de confirmation, 5 séances (équilibre) et 3 (offensif), sans autre réglage.
V3. Rendements à venir de chaque indice sur 20 et 60 séances, sur son propre calendrier, pour chaque jour de vague
    déclarée.
V4. Par état (haussière, baissière, aucune) : part des jours, médiane, écart à la médiane de tous les jours, intervalle à
    95 % de l'écart par bootstrap circulaire par blocs de h séances (2000 tirages, graine 20261111).
V5. Bascules par an, part défaite en moins de 20 séances (va-et-vient), durée médiane d'une vague.
V6. Critères, lecture principale, h = 60 : (a) haussière : écart positif, borne basse > 0 pour les deux indices ;
    baissière : écart négatif, borne haute < 0 pour les deux ; (b) moins de 4 bascules par an ; (c) moins de 30 % de
    va-et-vient. Un sens n'est automatisable que si (a) tient pour lui, et (b) et (c) pour la variante retenue. Le
    passage à l'automatique reste une décision datée de l'auteur, après lecture du résultat.

### Code

- `Flask/modules/tradebot/profiles.py` : profils, lecture et écriture du réglage (`tradebot:profile`, sans expiration ;
  absent : équilibre, `status: non_regle` ; illisible : équilibre, `status: illisible`), `exploitable`, `limits`.
- `risk_v2.py`, `risk_manager.py` : plafond total, part investie et (v1) plafonds par couche du profil applicable au
  pari ; les appels passent le sens du pari et l'actif. L'analyse technique n'est lue que pour un pari dans la vague.
- `Flask/modules/archive/technical.py` : `sma20` dans `ta:summary` (20 séances closes, sinon absente).
- `Flask/modules/tradebot/market_wave.py` : détecteur ; tâche `geopol.tradebot.market_wave` à 2 h 35 UTC, après
  l'archive des cours ; publie `tradebot:market_wave` et son historique (archivé : `tradebot_market_wave`).
- Un seul contrôle (décision de l'auteur, 11/11/2026, pour éviter la confusion) : le menu de l'en-tête du tableau de
  bord, qui ne réglait que le profil du LLM de l'analyse manuelle (non enregistré, revenu à « Équilibre » à chaque
  chargement), devient la commande du profil des carnets (Prudent, Équilibre, Offensif haussier, Offensif baissier) et
  affiche le profil en vigueur ; le panneau « Profil des carnets » affiche capacité, vague en observation, date et
  auteur (`static/js/tradebot_profile.js`). Routes `GET/POST /tradebot/api/profile` (super-administrateur) ; chaque
  bascule écrit `profile_switch` dans `tradebot_audit_log` (auteur, heure, profil quitté, motif).
- L'analyse manuelle du LLM (`POST /tradebot/api/analyze/<actif>`), qui enregistre une recommandation et peut ouvrir une
  position au carnet principal, prend le profil des carnets (`profiles.LLM_PROFILE` : conservative, moderate,
  aggressive) au lieu de celui du corps de la requête. Les décisions automatiques du v1 gardent « moderate ».
- Défaut corrigé en chemin : l'empreinte du cache des décisions (`decision_cache.fingerprint`) ignorait le profil du
  LLM ; une analyse « offensive » pouvait recevoir la décision « équilibrée » en cache. Le profil entre dans l'empreinte
  (les empreintes existantes changent toutes : chaque cache est manqué une fois après le déploiement).

### Effet sur les entrées des moteurs

Aucun au déploiement : sans réglage, le profil est l'équilibre, identique aux plafonds de la #218 (12 positions, 50 %,
couches 4/6/3). Chaque bascule ultérieure change l'exécution des deux carnets de la même façon ; elle est datée par le
journal d'audit et doit être reportée dans la table des bascules.

### Tests

`test_profiles_and_wave.py` (19) : sur l'ancien code, le fichier ne se charge pas (modules absents) ; les tests des
carnets échouent sur les anciens `risk_v2` et `risk_manager` (pas de profil), celui de la SMA20 sur l'ancien
`technical.summarize`, celui de l'empreinte sur l'ancien `decision_cache` (même empreinte quel que soit le profil). Les
doubles de test du v1 (`test_next_open_execution.py`, `test_concentration.py`) acceptent le sens du pari. Séries,
carnets et Redis sont des doublures : ils prouvent la logique, pas la vague réelle.

### Commandes (serveur)

Vague du jour, après la tâche de 2 h 35 UTC : `redis-cli --raw GET tradebot:market_wave`.

Étude de validation, une fois le protocole validé par l'auteur :

    cd /var/www/geopol && set -a && . ./.env && set +a && \
      .venv/bin/python3 -m Flask.modules.tradebot.wave_study /var/www/geopol/instance/wave_study.json

## Addendum du 11/11/2026 (106) — `zone_of` lit la table des lieux ; vague sectorielle des semi-conducteurs (observation)

### Décisions de l'auteur (11/11/2026)

1. `zone_of` lit toute la table des lieux infranationaux (`PLACE_COUNTRIES`), pas seulement Hong Kong.
2. Vague sectorielle : le SOXX, pour la chaîne des semi-conducteurs, publié en observation et validé par le même
   protocole.
3. Appartenance à la chaîne : la tirer des graphes relationnels de l'Investo-Meter (chaînes du minage à la
   transformation jusqu'à l'utilisation finale), après examen de la façon dont ils sont gérés.
4. Une fois validée, la vague d'un secteur **remplace** celle du marché pour les actifs de sa chaîne.

### `zone_of`

Un lieu de `PLACE_COUNTRIES` prend la zone de son pays, ou de ses pays s'ils sont tous dans la même zone ; sinon aucune
(règle 8). Lieux qui gagnent une zone : Hong Kong, Hongkong, Hong-Kong (CN) ; Tigré, Tigray, Amhara, Oromia (ET) ;
Darfour, Darfur (SD) ; Ituri, Goma (GREAT_LAKES). Gaza, la Cisjordanie, le Donbass, la Crimée, Kharkiv, Zaporijia, les
Houthis, le Kivu, le Karabakh, le Cachemire et le Jammu étaient déjà des lieux de théâtres : inchangés. Les villes
(`CITY_COUNTRIES`) restent hors de `zone_of` : elles situent un article, pas une zone.

Effets :
- ces histoires sont fusionnées avec les histoires de même type de leur pays (C6) et regroupées dans son théâtre (O3) ;
- le gazetier de l'Oracle (`omega_zones._gazetteer`) garde le nom du lieu comme localisation canonique, puisque `zone_of`
  le reconnaît désormais : un article sur Hong Kong est localisé « Hong Kong » (zone et pays : la Chine), et non plus
  « Chine » comme après la #217 ; `countries_named` le rattache toujours à la Chine (signal par pays, liens du graphe).

C'est une entrée possible des deux moteurs (directions d'OMEGA), à dater au déploiement.

### Vague sectorielle

`market_wave.SECTOR_FUNDS = {'semi': 'SOXX'}` : le détecteur sur le fonds seul (états haussier, baissier, neutre ;
moyenne de 200 séances ; confirmation de 5 ou 3 séances), publié dans `tradebot:market_wave` sous `sectors`, avec son
propre succès ou échec (un SOXX illisible ne rend pas la vague du marché illisible). Étude : critère V7 de
`wave_study.py` (le protocole V1 à V6 appliqué au SOXX seul, de sa première séance archivée au 31/12/2025). Aucune entrée
des moteurs ne change.

### Les graphes de l'Investo-Meter (examen, pour l'appartenance à la chaîne)

- `fluxStrategiques.materials.actors_criticality.ACTORS_CRITICALITY` : 28 matériaux, 161 acteurs par rôle (77
  producteurs, 26 raffineurs, 24 transformateurs, 34 utilisateurs finaux), chacun avec son ticker yFinance quand il est
  coté ; `dependency_chains.DEPENDENCY_CHAINS` : par matériau, ses applications, leur part d'usage et leurs secteurs.
  Le graphe de chaîne d'approvisionnement de l'Investo-Meter (`get_supply_chain_graph`) en est la lecture par ticker.
- Les semi-conducteurs n'y dominent l'usage d'aucun matériau : 35 % pour le cérium et la fluorine, 20 % pour le
  cuivre, le sélénium et le hafnium, 15 % pour le silicium. Une règle « tout acteur d'un matériau des semi-conducteurs »
  ferait entrer BHP et Freeport (cuivre), MP (cérium) ou Thales (germanium, optique infrarouge de défense), qui suivent
  leur métal ou leur secteur, pas le SOXX.
- Acteurs propres à la chaîne : transformateurs et utilisateurs finaux des applications « semi-conducteurs » (TSMC,
  GlobalFoundries, Nvidia, Intel, ASML, Shin-Etsu), à compléter par la classification GICS datée de la #213 pour les
  utilisateurs finaux. Règle d'appartenance à arrêter avec l'auteur avant tout usage de la vague sectorielle.

**Décision de l'auteur (11/11/2026)** : la chaîne d'un secteur retient les transformateurs et les utilisateurs finaux
(ils apportent une valeur ajoutée technologique par leurs moyens de production, inconnue des extracteurs et des
raffineurs) et les fonds sectoriels (SOXX, SMH) ; les producteurs et raffineurs suivent la vague de leur métal.

**Constat en l'appliquant (essai sur les tables, 11/11/2026)** : la table des acteurs rattache un acteur à un
**matériau**, jamais à un **usage**. Les transformateurs et utilisateurs finaux des six matériaux dont un usage nomme
les semi-conducteurs (cuivre, silicium, sélénium, cérium, fluorine, hafnium) sont : TSMC, GlobalFoundries, Nvidia,
Intel, ASML, Shin-Etsu (de la chaîne), mais aussi Nexans et Prysmian (câbles), LONGi, Tongwei et First Solar (solaire),
Honeywell et Solvay (chimie), ATI (alliages) et EDF (nucléaire), qui n'en sont pas. À l'inverse, Qualcomm et Skyworks
(puces RF, utilisateurs finaux du gallium) n'y entrent pas : les usages du gallium ne nomment pas les semi-conducteurs.
Une règle mécanique ferait donc de fausses indications (règle 8). Proposition pour le lot suivant : un attribut sourcé
par acteur (la chaîne qu'il sert, tirée de ses segments d'activité publiés), à valider avec l'auteur avant tout usage
de la vague sectorielle. La classification GICS millésimée de la #213 ne donne que le secteur (« Information
Technology », logiciel compris), pas l'industrie des semi-conducteurs : elle ne suffit pas.

### Tests

`test_omega_zone_places.py` (5) : 3 échouent sur l'ancien `zone_of` (Hong Kong et les autres lieux sans zone ; une
histoire de Hong Kong séparée d'une histoire chinoise de même type ; théâtres différents), 2 vérifient ce qui ne change
pas (théâtres, villes, lieu inconnu, lieu à cheval sur deux zones). `test_profiles_and_wave.py` : 2 de plus (vague du
SOXX lue seule, contraire à celle du marché ; lecture de l'étude). Tests d'OMEGA : 716 réussis.

### Commandes (serveur)

    redis-cli --raw GET tradebot:market_wave | python3 -c "import json,sys; print(json.load(sys.stdin).get('sectors'))"

## Addendum du 11/11/2026 (107) — Membres de la chaîne des semi-conducteurs : une référence sourcée

### Décisions de l'auteur (11/11/2026)

1. Liste A (fabrication et transformation) validée, AXT compris ; Foxconn écarté (société taïwanaise aux ramifications
   mondiales, trop complexe à rattacher).
2. Utilisateurs finaux : Apple, Amazon et Alphabet.
3. Toute la liste est gardée, avec la part publiée de chaque membre ; aucun seuil d'exclusion (une part peut évoluer :
   Alphabet, avec ses investissements dans les centres de données).
4. Wolfspeed : toute mesure coupe sa série au 29/09/2025.

### Référence (`Flask/fluxStrategiques/materials/chain_members.py`)

Pour chaque membre : rôle, part de l'activité liée à la chaîne (`share`, None si elle n'est pas publiée ici : ni 0 ni
1), base de calcul, exercice, source et qualité de la source (primaire : déclaration de la société ; secondaire : un
résumé repris). Parts relevées le 11/11/2026 :

| Membre | Part | Base | Exercice | Qualité |
|---|---|---|---|---|
| Applied Materials | 0,96 | (systèmes 20 798 M$ + services 6 385 M$) / 28 368 M$ ; écrans hors chaîne | clos le 26/10/2025 | secondaire |
| Qualcomm | 0,87 | QCT 38 367 M$ / 44,3 Md$ ; le reste en licences | clos le 28/09/2025 | secondaire |
| Apple | 0,74 | produits 307,0 Md$ / 416,2 Md$ | clos le 27/09/2025 | primaire |
| Coherent | 0,59 | Networking 3,42 Md$ / 5,81 Md$ (segments réorganisés au 01/07/2025) | clos le 30/06/2025 | secondaire |
| Shin-Etsu | 0,37 | matériaux électroniques 939 Md¥ / 2 561 Md¥ (segment à confirmer) | clos le 31/03/2025 | secondaire |
| Amazon | 0,18 (résultat : 0,57) | AWS 128,7 Md$ / 716,9 Md$ ; résultat 45,6 / 80,0 Md$ | 2025 | primaire |
| Alphabet | 0,146 (résultat : 0,108) | Google Cloud ≈ 58,7 Md$ / 402,8 Md$ ; résultat 13,9 / ≈ 129,0 Md$ | 2025 | secondaire |

Fabricants à activité entière de semi-conducteurs (part non publiée ici, rapport annuel à joindre) : TSMC,
GlobalFoundries, Intel, Nvidia, AMD, ASML, Wolfspeed, Qorvo, Skyworks, AXT ; fonds : SOXX, SMH. Événements portés :
Wolfspeed, sortie du chapitre 11 le 29/09/2025 (anciennes actions annulées, nouvelles émises) ; Skyworks et Qorvo,
fusion annoncée le 28/10/2025, clôture prévue début 2027 (QRVO disparaîtra au profit de SWKS). AXT reste « raffineur »
du gallium dans la table des acteurs (ses coentreprises chinoises purifient le gallium, juste pour le matériau) : son
métier dans la chaîne est la transformation (substrats). La table des acteurs n'est pas modifiée : aucune direction
d'OMEGA ne change.

### Non vérifié, défauts

- Les parts marquées « secondaire » viennent de communiqués repris ou de résumés : à relire dans les déclarations
  elles-mêmes (10-K, rapport intégré de Shin-Etsu) avant tout usage de la vague sectorielle. Les rapports annuels des
  fabricants ne sont pas encore joints.
- La règle n'est pas appliquée : la vague du SOXX reste une observation tant qu'elle n'est pas validée (V7).

### Tests

`Flask/modules/core/tests/test_chain_members.py` (4) : échouent sur l'ancien code (module absent). Ils vérifient la
règle (ni producteurs, ni câbles, solaire ou chimie ; puces RF et utilisateurs finaux présents), la complétude de chaque
part publiée (base, exercice, source, qualité), la part faible gardée et la rupture de Wolfspeed ; pas les montants
publiés par les sociétés.

### Résultat de l'étude de validation de la vague (addendum 105, protocole V1 à V7 ; lancée par l'auteur le 11/11/2026 vers 23 h)

Données : `^GSPC` 24 617 séances depuis le 30/12/1927, `ACWI` 4 470 depuis le 28/03/2008, jusqu'au 31/12/2025. Écart
de la médiane des rendements à venir à la médiane de tous les jours, intervalle à 95 % (blocs de h séances, 2000 tirages).

| Lecture (h = 60) | Équilibre (5 séances) | Offensif (3 séances) |
|---|---|---|
| S&P 500, vague haussière | −0,33 % [−0,88 ; +0,13] | −0,30 % [−0,84 ; +0,13] |
| S&P 500, vague baissière | +3,00 % [−0,13 ; +6,61] | +2,78 % [−0,24 ; +6,35] |
| ACWI, vague haussière | −0,40 % [−1,03 ; +0,06] | −0,39 % [−0,99 ; +0,07] |
| ACWI, vague baissière | +3,24 % [+0,32 ; +8,62] | +3,01 % [+0,13 ; +8,21] |
| Bascules par an ; va-et-vient | 2,61 ; 18,2 % | 3,32 ; 35,7 % |
| SOXX : haussière ; baissière | −0,19 % ; +2,13 % (intervalles contenant 0) | −0,06 % ; +2,04 % |
| SOXX : bascules par an ; va-et-vient | 3,10 ; 23,3 % | 3,78 ; 32,6 % |

Verdict selon V6 et V7 : **aucun sens automatisable**, ni pour la vague du marché ni pour celle du SOXX, dans les deux
variantes. La vague haussière ne prédit pas de rendement supérieur (écarts légèrement négatifs, intervalles contenant 0).
La vague baissière est suivie de rendements **supérieurs** à la médiane (l'intervalle de l'ACWI exclut 0 du côté
positif) : sur 2008-2025, une baisse confirmée sous la moyenne de 200 séances a plutôt précédé un rebond (2009, 2020,
2022). La variante offensive dépasse aussi le seuil de va-et-vient (35,7 % > 30 %). La lecture secondaire (S&P 500 seul,
1990-2025) est dans le fichier complet (`instance/wave_study.json`), non relue ici.

Conséquences, sans changer le protocole après coup :
- la bascule automatique est exclue ; le profil reste un geste manuel de l'administrateur ;
- une capacité offensive « vague baissière » (plus de ventes dans une baisse confirmée) aurait historiquement parié
  contre le rebond : à connaître avant toute bascule manuelle dans ce sens ;
- l'effet de rebond est une observation, pas une règle validée : en faire une règle serait une hypothèse nouvelle, avec
  son propre protocole, jugée sur l'échantillon de contrôle (2026) ; peu d'épisodes indépendants (les 513 jours de vague
  baissière viennent de quelques baisses), d'où des intervalles larges.

Décision de l'auteur (11/11/2026, après lecture) : l'option « Offensif, vague baissière » est retirée du menu et refusée
par le serveur (`profiles.ALLOWED_WAVES = ('haussiere',)`) ; un réglage « baissière » déjà écrit se lirait comme
illisible (équilibre appliqué). Aucun n'avait été écrit (`tradebot:profile` vide au relevé de 23 h) : aucune entrée des
moteurs ne change. Test : `test_the_falling_wave_can_no_longer_be_declared` (échoue sur le code déployé, qui acceptait
« baissière »).

## Addendum du 12/11/2026 (108) — Une histoire de conflit n'atteint les actions de son pays qu'en guerre mesurée

### Constat (serveur, 11/11/2026 vers 23 h 30)

Après le déploiement des #218 à #221, la publication d'OMEGA de 22:15:35 UTC donnait le moteur dominant de chaque actif
orienté : théâtre US 36 sur 49. Les huit premiers (AA, DXY, EUR_USD, JNJ, PFE, TSM, SP500, NASDAQ) tenaient leur sens
d'une seule histoire : `evt_9030`, « Inculpation d'agents iraniens pour projet d'attentat », typée `conflict_escalation`,
située « États-Unis » (la cible déjouée, le lieu du tribunal), variation 0,6, âge 19,85 jours, poids rendu par un sursaut
de presse (`evidence_basis: sursaut`) ; la fragilité de base la portait jusqu'à −1,0 (S&P 500, Nasdaq, JNJ, Pfizer,
TSMC). Décisions du v1 dont la recommandation la cite : 3 ventes le 11/11 (02:00 à 13:30 CET). Le v2 ne garde que la
valeur d'OMEGA, pas le libellé : son exposition n'est pas mesurable par cette requête. Le rejeu du matin (graphe du 11/11
08:15 UTC) montrait déjà la même répartition : le défaut est antérieur aux #218 à #221.

### Décision de l'auteur (11/11/2026 au soir, piste (c))

Une histoire de conflit (`conflict_escalation`) ou de crise diplomatique (`diplomatic_crisis`) n'atteint les marchés
d'actions de son pays que s'il est en guerre mesurée (`omega_graph.war_territories` : points chauds dont la violence sur
le territoire atteint le seuil de guerre). Même règle que pour l'offre des pays producteurs (25/10/2026). Les crises
politiques n'en relèvent pas : leur effet sur les actions est l'objet de l'étude d'événements multi-blocs.

Lectures validées par l'auteur (12/11/2026) :
- sans mesure de l'intensité (aucun point chaud dans le graphe, `war` vaut None), la guerre n'est pas établie : aucune
  histoire de conflit n'atteint les actions (règle 8). La règle de l'offre, elle, retombe sur le seul type dans ce cas ;
- la règle **renverse** une décision du 25/10/2026 : « un attentat isolé ne coupe pas une récolte ; le choc atteint
  toujours le marché du pays ». Un attentat isolé dans un pays en paix n'oriente plus ses actions.

### Code et tests

`Flask/lib/omega_directions.py` : `_WAR_GATED_TYPES`, appliqué dans la boucle des pays d'exposition (seule voie par
laquelle une histoire atteint les actions d'un pays : libellé « Pays XX : … »). Tests :
`test_omega_story_war_gate.py` (5) : 3 échouent sur l'ancien code (l'inculpation aux États-Unis, sans guerre puis sans
mesure ; la crise diplomatique au Japon), 2 vérifient ce qui ne change pas (guerre en Ukraine, crise politique).
`test_omega_hotspots.py` : deux tests suivent la règle, sans rien perdre de ce qu'ils vérifient (« Frappes sur Téhéran »
atteint toujours le marché iranien, le point chaud de l'Iran établissant la guerre ; la fusillade près de Paris n'atteint
plus le CAC 40, la France n'étant pas en guerre). `test_omega_o2_wiring.py` : quatre tests de lecture des lieux (Gaza →
Israël, Israël et Liban, « Ukraine / Russie », l'Iran sans ses voisins) placent les pays de leurs marchés en guerre
mesurée dans leur graphe, sans quoi aucune histoire ne les atteindrait plus ; ils vérifient toujours la lecture des lieux.
Doublures : la logique, pas le graphe du serveur.

### Effet sur les entrées des moteurs

Directions d'OMEGA des **deux moteurs**, au premier calcul après le déploiement. Rejeu (avant le déploiement : sauvegarde
du graphe et des directions ; après : `python -m Flask.lib.omega_o3_replay <graphe> <avant>`).

### Piste notée pour un lot suivant (remarque de l'auteur, 12/11/2026)

Les histoires de complots déjoués se multiplient : inculpation d'agents iraniens aux États-Unis (`evt_9030`), complot
contre une base aérienne britannique (l'histoire qui orientait BP, le FTSE, Linde, Rio Tinto et Shell, −0,814, avant la
règle), et, selon l'auteur, des présomptions d'attentats dans des écoles en France. L'auteur y voit un terrain d'étude
des chaînes causales en formation, et de détection des « bruits » atypiques, y compris ce qui peut relever du brouillard
informationnel stratégique (exemple qu'il cite : une information sur un bunker aménagé pour le président français,
confirmée selon lui, mais qui en a l'apparence). Rien de ceci n'a été vérifié ici.

Démarche proposée, sans rien supposer d'ici là (règle 8) :
1. mesurer avant de câbler : le signal quotidien d'OMEGA par pays (`omega:country_signal:history`, archivé depuis le
   11/11/2026) garde ces histoires pays par pays ; une étude d'événements, avec un protocole fixé avant tout calcul comme
   l'étude multi-blocs, dira si les complots déjoués font bouger les marchés, et lesquels (défense et sécurité plutôt
   que l'indice entier) ;
2. le « bruit » atypique : s'appuyer sur ce qui existe (signaux faibles, détecteur de bascule bilatérale, corroboration
   par familles indépendantes) pour distinguer une série d'histoires corroborées d'un pic de couverture sans fait établi ;
3. tant que l'étude n'a rien établi, aucune de ces histoires n'oriente les actions d'un pays en paix.

## Addendum du 14/11/2026 (109) — Le détecteur d'événements reconnaît tous les pays

### Constat

Relecture des directions après le déploiement de la #223 (14/11/2026, graphe du serveur) : la seule crise politique du
graphe, `evt_8673` « Démission du président du Paraguay », était située « Global », donc rattachée à aucun pays. Cause :
le dictionnaire des lieux (`omega_zones`, qui sert au détecteur d'événements de l'Oracle et au graphe d'OMEGA) ne lisait
que les pays producteurs, le dictionnaire géo-narratif et une liste d'ajouts (`EXTRA_NAMES`). Mesure dans le conteneur
de développement, sur les tables déjà vérifiées du système (« Crise politique : <nom> ») :

| Table | Noms | Reconnus avant | Reconnus après | Absents après (voulus) |
|---|---|---|---|---|
| Fiches françaises « Conseils aux voyageurs » (`advisory_geo_ext.FR_NAME_TO_ISO2`) | 201 | 99 | 194 | 7 |
| Avis américains (`advisory_geo.US_NAME_TO_ISO2`) | 215 | 91 | 208 | 7 |
| Membres de l'ONU (`un_names.MEMBERS`) | 193 | 90 | 190 | 3 |

Le défaut contredisait la règle de l'auteur du 29/10/2026 (aucune aire d'étude présupposée) : la moitié des pays, dont
le Chili, le Pérou, la Bolivie et l'Argentine en anglais (cuivre, lithium), l'Ouzbékistan ou le Sri Lanka, ne recevait
aucun événement. Deux indications fausses (règle 8) : « Guinée-Bissao » (graphie des fiches françaises) était rattachée
à la Guinée, « Democratic Republic of the Congo » au Congo-Brazzaville. Défaut préexistant trouvé en chemin : un nom écrit
avec une apostrophe typographique (« Côte d’Ivoire ») n'était jamais lu, l'apostrophe disparaissant de la vérification de
majuscule.

### Correction

- `omega_zones._world_names` lit les trois tables (dans cet ordre ; le premier nom d'un pays est son nom affiché), plus
  quelques variantes de presse (`WORLD_VARIANTS` : Fidji, Tchéquie, Centrafrique, Vatican...). Elles passent après les
  dictionnaires existants ; un lieu de `PLACE_COUNTRIES` garde sa règle (Hong Kong → Chine, convention du 11/11/2026 ;
  Gaza et la Cisjordanie → Israël et Palestine) ; l'Antarctique n'est pas un État où situer un événement. Une table
  illisible est écartée et le journal le dit.
- Homonymes (décision de l'auteur du 28/10/2026 : absent plutôt que faux) : Chad, Jordan, Dominique, Maurice, Grenade et
  Salvador sont aussi des prénoms, des noms ou des noms communs ; comme Georgia, ils ne désignent un pays que si un autre
  lieu de l'article le confirme. Les noms « absents après » sont ceux-là, Georgia, Hong Kong (rattaché à la Chine),
  l'Antarctique et, dans la table américaine, Gaza et la Cisjordanie (rattachées à Israël et à la Palestine).
- Noms composés : Irlande du Nord et Northern Ireland → Royaume-Uni ; île Maurice → Maurice ; Samoa américaines : aucun
  pays. Un nom composé est écrit avec une majuscule si l'un de ses mots en porte une (« l'île Maurice »).
- Apostrophes typographiques : la vérification de majuscule les traite comme `_norm`, en séparateurs.

Tests : `test_world_countries.py` (17 ; tous échouent sur l'ancien `omega_zones`, sauf les cinq homonymes, qui vérifient
ce qui ne doit pas changer) ; il lit les vraies tables, pas une copie. Tests des lieux existants (homonymes, Hong Kong,
lieux infranationaux) : inchangés et réussis.

### Ce qui n'est pas vérifié, et ce que le correctif ne fait pas

- Pas de rejeu : le détecteur ne relit pas les articles déjà lus. Les événements déjà créés gardent leur lieu ; une
  histoire située « Global » s'éteint par son silence, et les nouveaux articles créent l'histoire au bon lieu.
- Les gentilés des pays ajoutés (« paraguayen », « chilien », « Peruvian ») ne sont pas dans la table : un article qui
  ne nomme que le gentilé reste « Global ». À traiter à part, homonymes vérifiés.
- Les territoires gardent leur code ISO (Groenland GL, Nouvelle-Calédonie NC, Macao MO, Guadeloupe GP), comme les
  tables sources : un événement en Nouvelle-Calédonie n'atteint pas les actions françaises. Aucune décision prise.
- La réalité de l'événement du Paraguay n'est pas vérifiée (commande ci-dessous).

### Entrée du Trade-Bot

Changement d'entrée des deux moteurs, de la même façon : les événements des pays ajoutés atteignent désormais les
producteurs et les actifs exposés à ces pays (O2), et entrent dans les théâtres d'O3. Bascule à dater au déploiement dans
la table des dates de bascule.

Commande (serveur, après déploiement) : événements actifs situés « Global », leurs articles et le lieu que la table
corrigée leur donne (lecture seule) :

    cd /var/www/geopol && set -a && . ./.env && set +a && .venv/bin/python3 - <<'PY'
    import os, psycopg2
    from Flask.oracle import oracle_db
    from Flask.lib.omega_zones import locate, countries_named
    conn = oracle_db.get_connection()
    rows = conn.execute("SELECT id, type, label, created_at, article_count FROM events "
                        "WHERE status = 'active' AND location = 'Global' ORDER BY id DESC").fetchall()
    print('événements actifs situés « Global » :', len(rows))
    pg = psycopg2.connect(os.environ['DATABASE_URL'], connect_timeout=5)
    for r in rows:
        ids = [int(s['reference_id']) for s in conn.execute(
            "SELECT reference_id FROM event_signals WHERE event_id = ? AND source_type = 'rss'", (r['id'],)).fetchall()
            if (s['reference_id'] or '').isdigit()]
        with pg.cursor() as cur:
            cur.execute("SELECT title, content, feed_url FROM articles WHERE id = ANY(%s) ORDER BY id LIMIT 6", (ids,))
            arts = cur.fetchall()
        places = sorted({locate(t or '', s or '', source=f) for t, s, f in arts})
        print(f"\nevt_{r['id']} {r['type']} « {r['label']} » créé {r['created_at'][:16]}, {len(ids)} articles")
        print('   lieu avec la table actuelle :', places, '→ pays', sorted({c for p in places for c in countries_named(p)}))
        for t, _s, f in arts[:4]:
            print('   -', (t or '')[:110], '|', (f or '')[:50])
    pg.close()
    PY

## Addendum du 14/11/2026 (110) — Une histoire sans lieu n'existe pas, et n'est liée à rien

### Constat (relevés du serveur du 14/11/2026, après le déploiement de la #224)

Commande de l'addendum 109 : 239 événements actifs situés « Global » (fichier reçu tronqué : 219 lus). Parmi les 219 :
118 histoires de presse (86 conflits, 14 sanctions, 8 chocs de marché, 8 troubles sociaux, une crise politique, une
élection), les autres des capteurs (anomalies radio, ionosphère, protons), sans articles. Les histoires de presse « Global »
datent de juillet (5), août (34), septembre (30), octobre (42) et novembre (7) : elles ne s'éteignent jamais.

Cause : le détecteur regroupe les articles par (type, lieu) ; tous les articles non situés d'un type tombaient dans une
même histoire « Global », que le modèle de langue intitulait d'après son titre le plus saillant. Exemples relevés :
- `evt_8673` « Démission du président du Paraguay » (106 articles) : Al Jazeera, France 24 et la BBC sur la démission
  de Santiago Peña après l'effondrement d'une banque (l'événement est réel), mais aussi « Officials Say Hegseth Has to
  Go » (The Intercept) ;
- `evt_8680` « Faillite bancaire au Paraguay » : le Paraguay, plus des accidents d'hélicoptère et une chute du pétrole
  (le mot « crash ») ;
- des « Conflict Escalation » ouvertes depuis août : les MTV VMAs, l'Oktoberfest, la météo allemande, des titres russes,
  allemands, indonésiens ou arabes (le dictionnaire des lieux ne connaît que le français et l'anglais).

Graphe d'OMEGA du 14/11 (commande de lecture seule, 30 histoires de presse) : deux histoires « Global » y entraient,
« Démission du président du Paraguay » et « Agitation sociale mondiale ». La crise politique y était reliée par des liens
causaux (poids 0,42 et 0,43) à l'agitation sociale mondiale et aux élections en Haïti, au Soudan du Sud, au Pakistan et au
Brésil : `intelligence_engine._locations_linked` tenait « Global » pour lié à tout, dans la détection des chaînes de
l'Oracle (`_detect_causal_chains`) comme dans les liens causaux du graphe (`omega_graph`, 7A). Aucune histoire de conflit
« Global » n'était dans le graphe ce jour-là ; si l'une y était entrée, son lien vers la demande de défense
(`conflict_demand_wiring`, sans condition de lieu) aurait poussé les valeurs de défense des deux moteurs. L'effet passé
n'est pas mesuré.

Remarque de l'auteur (14/11/2026) : un défaut grave, en particulier pour OMEGA, qui ne peut alors ni tenir les chaînes
causales de son graphe, ni y détecter les motifs nationaux. Ses résultats peuvent rester valables sur des motifs
cycliques (cycles de Turchin), mais pas nécessairement sur l'événementiel précoce, inédit, soumis aux analyses de
l'Oracle et à l'incertitude de Dempster-Shafer.

### Décisions de l'auteur (14/11/2026) et correction

1. Un article sans lieu reconnu ne forme aucune histoire (`event_detector_tasks._story_buckets`).
2. Les histoires de presse « Global » encore actives sont fermées sur le serveur (commande ci-dessous, sauvegarde
   d'abord) ; les événements des capteurs ne sont pas touchés. L'histoire du Paraguay, réelle, se reformera au Paraguay
   avec ses prochains articles (addendum 109).
3. Conséquence directe, dans le même sens : un événement sans lieu n'est lié à rien, pas même à un autre événement sans
   lieu (`_locations_linked`), pour l'Oracle comme pour le graphe d'OMEGA. Les régions liées et le même lieu restent liés.

Tests : `test_unplaced_stories.py` (4) ; 3 échouent sur l'ancien code (une histoire « Global » formée par un accident
d'hélicoptère ; « Global » lié au Brésil ; deux chaînes causales Paraguay → élections), le quatrième vérifie qu'un article
situé forme toujours son histoire. Tests du détecteur, des lieux et des homonymes : inchangés et réussis.

### Ce qui n'est pas vérifié, et ce qui reste

- L'effet passé des histoires « Global » sur les directions (défense par `conflict_demand`, liens causaux) n'est pas
  mesuré : les graphes archivés avec chaque scan permettraient de le relire.
- Les titres en d'autres langues que le français et l'anglais ne sont pas situés : ils ne forment plus d'histoire. Les
  noms de pays dans ces langues (une table chinoise existe déjà, `advisory_geo_ext`) sont un chantier à part.
- Les gentilés des pays ajoutés par l'addendum 109 ne sont pas reconnus.

### Entrée du Trade-Bot

Changement d'entrée des deux moteurs, de la même façon : plus d'histoire « Global » dans le graphe d'OMEGA, plus de lien
causal depuis un événement sans lieu. Deux bascules à dater dans la table : le déploiement, puis la fermeture des
histoires « Global » sur le serveur.

Exécution (14/11/2026, 09:49:09 CET, après le déploiement de la #225) : 138 histoires de presse « Global » actives, la plus
ancienne du 03/07/2026 (`evt_2618`, « Conflict Escalation ») ; 138 fermées, base sauvegardée avant l'écriture
(`instance/oracle_signals.db.avant-addendum110-20261114-094909`). Bascule datée dans la table.

Commande de fermeture (serveur, APRÈS le déploiement, sinon de nouvelles histoires « Global » se forment aussitôt) ;
lecture seule par défaut, `APPLIQUER=1` ferme, après avoir sauvegardé la base de l'Oracle :

    cd /var/www/geopol && set -a && . ./.env && set +a && .venv/bin/python3 - <<'PY'
    import os, sqlite3
    from datetime import datetime
    from Flask.oracle import oracle_db
    from Flask.tasks.event_detector_tasks import _EVENT_PATTERNS
    types = sorted(_EVENT_PATTERNS)                       # histoires de presse seulement ; les capteurs ne sont pas touchés
    src = oracle_db.DB_PATH
    backup = f"{src}.avant-addendum110-{datetime.now():%Y%m%d-%H%M%S}"
    conn = oracle_db.get_connection()
    q = f"SELECT id, type, label, created_at FROM events WHERE status = 'active' AND location = 'Global' AND type IN ({','.join('?' * len(types))})"
    rows = conn.execute(q, types).fetchall()
    print(f'histoires de presse actives situées « Global » : {len(rows)}')
    for r in rows[:10]:
        print('  ', r['id'], r['type'], (r['label'] or '')[:60], r['created_at'][:10])
    if os.environ.get('APPLIQUER') != '1':
        print('\nLecture seule. Pour fermer ces histoires : relancer avec APPLIQUER=1 devant la commande.')
    else:
        dst = sqlite3.connect(backup)
        conn.backup(dst)                                  # copie cohérente, même en mode WAL
        dst.close()
        print('sauvegarde :', backup)
        now = datetime.now().isoformat()
        cur = conn.execute(f"UPDATE events SET status = 'resolved', updated_at = ? WHERE status = 'active' AND location = 'Global' "
                           f"AND type IN ({','.join('?' * len(types))})", [now] + types)
        conn.commit()
        print(f'fermées : {cur.rowcount}')
    conn.close()
    PY

## Addendum du 14/11/2026 (111) — L'asymétrie escalade / désescalade (O3) : un apaisement conclu n'est pas une escalade

### Constat

Relecture du code (14/11/2026) : OMEGA connaît la désescalade par les points chauds (une désescalade pousse à l'inverse
après deux mois de suite, addendum 81) et par le texte des chaînes de l'Archiviste (un mot d'apaisement inverse le sens
d'un nœud de risque). Le détecteur d'événements, lui, ne connaît que des types d'escalade : sur des titres d'essai,
« Cessez-le-feu à Gaza : fin de la guerre », « Ukraine and Russia agree ceasefire, troops to pull back » et « Israel and
Hezbollah reach ceasefire deal » formaient une histoire de conflit, « Les États-Unis lèvent les sanctions contre la
Syrie » une histoire de sanctions : un apaisement poussait dans le sens d'une escalade.

Mesure du serveur (14/11/2026, 30 jours, lecture seule) : 256 histoires de conflit, de sanctions ou de crise
diplomatique, 2 870 articles ; 86 portent un mot d'apaisement sans mot de rupture (7 avec), surtout dans les histoires
de la guerre en Ukraine (`evt_7592`, 47 ; `evt_7543`, 18) et de l'Iran (`evt_7591`, 6). Sur 15 exemples relus, environ
cinq rapportent un apaisement réel (les cessez-le-feu d'Oleshky, obtenus par Melania Trump ; le pétrole en baisse sur un
projet d'accord avec l'Iran ; l'allègement des sanctions contre la Russie) ; les autres, des violences « depuis le
cessez-le-feu » (« 1,500+ Killed in Gaza Since "Ceasefire" »), un échec (« failure of interim peace deal »), un démenti,
des pourparlers, des scénarios, une métaphore (« Labour's Ceasefire in the War on Gas »). Le mot ne fait pas l'acte.

### Décisions de l'auteur (14/11/2026)

1. Option A : un apaisement conclu ne nourrit plus une histoire d'escalade ; l'histoire en cours s'éteint par son silence
   (demi-vie de 7 jours). La désescalade ne pousse pas en sens inverse (option B) sans protocole propre. Remarque de
   l'auteur : on avait préjugé qu'un cessez-le-feu n'était pas forcément signe de désescalade ; c'était une erreur pour
   un cessez-le-feu conclu, la mesure montrant que le mot seul, lui, n'en est pas un.
2. Une levée de sanctions suit la même règle.
3. Le poids conflit → marchés d'OMEGA (0,75) reçoit son protocole propre, mesuré par canaux (brouillon :
   `Flask/modules/archive/protocols/conflict_channels.md`, à valider avant tout calcul). Relecture du code : ce poids
   n'entre pas dans les directions ; il entre dans le score de résonance, lu par la couche géopolitique du v1 et archivé
   par le v2, et s'applique à tout nœud « événement » (élections, troubles, sanctions comprises), rangé dans le domaine
   « conflict ».

### Décisions de l'auteur sur le protocole du poids conflit → marchés (14/11/2026)

`Flask/modules/archive/protocols/conflict_channels.md` :
1. Canaux et sens attendus validés ; les changes des pays des crises interétatiques sont ajoutés à l'archive des prix
   (USD/TRY, USD/INR, USD/TWD, USD/KRW, USD/PKR, USD/KZT, USD/PHP ; essai du 14/11/2026 : symboles servis par Yahoo,
   séries depuis 2002-2005, journée de Londres ; rattrapés en entier par l'archive à son passage suivant).
2. Heures : le serveur travaille en UTC (remarque de l'auteur) ; ce n'est pas incompatible avec des clôtures locales,
   que l'étude convertit en instants UTC par leur fuseau, comme P4. Pour éviter tout écart, la clôture de chaque série
   est fixée d'après les métadonnées de Yahoo relevées le 14/11/2026 (changes : fin de la journée de Londres ; Brent, or,
   indice dollar : fin de la journée de New York ; VIX : 15 h 15 à Chicago ; ITA et ACWI : 16 h à New York), fin de
   journée retenue pour que la base précède toujours le choc.
3. Usage validé, et le poids d'un conflit n'est plus appliqué aux autres types d'événements tant qu'ils ne sont pas
   mesurés. Les conflits armés internes restent des conflits ; ils ne sont pas mesurés par l'échantillon interétatique
   (limite écrite). Remarque de l'auteur : un module consacré à la criminalité serait une évolution naturelle du système
   (les comptabilités nationales mesurent le poids du trafic de drogue dans l'économie).
4. Les grandes guerres récentes entrent comme événements des canaux mondiaux (le nombre de pays impliqués le justifie) :
   liste proposée de mémoire (C2b, de l'invasion de l'Irak en 2003 à la guerre de 2026 contre l'Iran), à confirmer sur
   sources datées avant tout calcul.

Suite du 15/11/2026 : les quinze grandes guerres de la liste C2b sont datées sur sources (choc public en UTC, ou heure
inconnue avec le jour local), de l'invasion de l'Irak (20/03/2003, discours de G. W. Bush à 03 h 16 UTC) à la guerre
contre l'Iran (28/02/2026, annonce israélienne à 06 h 10 UTC, CRS R48887) ; la journée des barres de l'archive est
vérifiée dans le code (date de la bourse de chaque série). Décisions de l'auteur du 15/11/2026 : la Crimée au 27/02/2014
(variante au 01/03, hors règle) ; les épisodes postérieurs de la guerre de 2026 ne sont pas comptés. Le protocole est fixé
le 15/11/2026, avant tout calcul.

Code de l'étude, écrit avant tout calcul (15/11/2026) : `Flask/modules/archive/conflict_channels_study.py`, lecture
exacte du protocole ; il reprend les briques de l'étude multi-blocs (séance 0, placebo, règle P7 dans le sens attendu,
tirages à graine fixée). 48 chocs : 32 crises interétatiques (2 CONFUSION) et 16 lignes de guerres (la Crimée au 01/03
en variante) ; chaque série datée par sa clôture propre en UTC ; le yen est valeur refuge sauf pour une crise où le
Japon est partie ; le dollar publié des deux côtés, hors usage ; variantes « avec CONFUSION » et « Crimée au 01/03 ».
Tests : `test_conflict_channels_study.py` (8, séries synthétiques : ils prouvent le calcul, pas le résultat) ; vérifiés
en cassant deux règles du code (le yen toujours refuge, la hausse attendue lue comme une baisse) : 3 échecs, puis 8
réussis une fois le code rétabli. Module nouveau : aucun ancien comportement à faire échouer.

Commande (serveur, après fusion et déploiement, une fois les sept changes rattrapés par l'archive des prix) :

    cd /var/www/geopol && set -a && . ./.env && set +a && \
      .venv/bin/python3 -m Flask.modules.archive.conflict_channels_study /var/www/geopol/instance/conflict_channels_study.json

### Correction

- `event_detector_tasks.concluded_calm(title)` : un acte conclu (cessez-le-feu, trêve, armistice ou accord de paix avec
  un verbe d'acte : conclu, signé, obtenu, entré en vigueur, agreed, brokered, secured, signed, takes effect, holds... ;
  ou une levée de sanctions), sans marque d'hypothèse, de démenti, d'échec, de négociation, de violence ni de rupture
  (since, depuis, despite, malgré, failure, échec, denies, talks, pourparlers, draft, projet, killed, tués...). Le titre
  seul : c'est lui qui affirme le fait. Un tel article ne nourrit aucune histoire de conflit, de sanctions ni de crise
  diplomatique ; le cycle compte les articles écartés dans son journal.
- Le prompt de validation rejette une histoire de ces trois types dont les titres rapportent surtout un apaisement
  conclu (négociations, propositions, espoirs, violences malgré une trêve n'en sont pas).

Tests : `test_concluded_calm.py` (34) ; les 30 titres réels du serveur gardent le sens qu'un lecteur leur donne (13
retenus ; 17 écartés), deux titres qui formaient une histoire d'escalade n'en forment plus
(échouent sur l'ancien code), une violence malgré une trêve reste un conflit, le prompt porte la règle. Sur l'ancien code,
18 échouent (dont 15 faute de la fonction) ; tests du détecteur : inchangés et réussis.

### Mesure de précision (serveur, 14/11/2026, avant le déploiement)

Première version de la règle, sur les 2 870 articles des 30 jours : 17 retirés, 14 justes (les 12 titres de la trêve
d'Oleshky, en anglais et en français ; deux « after Trump lifts sanctions » sur le diesel russe), 3 faux, tous des
sanctions au gérondif : « US not lifting sanctions on RDIF for now », « Trump Considers Lifting Sanctions », « US looking
at lifting sanctions against RDIF ». Correction : le gérondif « lifting sanctions » ne vaut plus acte ; les marques de
négation et d'intention (not, pas, considers, looking at, weighs, mulls, plans, envisage, possible...) écartent un
titre. Les 17 titres sont des cas de test ; avec la règle corrigée, 13 sont retirés, tous justes. Perte acceptée (règle
8) : « Russia's diesel exports surge 100% after Trump lifts sanctions; not a single shipment reaches US » contient
« not » et reste lu comme aujourd'hui.

### Ce qui n'est pas vérifié

- La précision de la règle corrigée sur les articles à venir (commande ci-dessous, motifs du code, vérifiés identiques
  sur les 30 titres des tests).
- La décision du modèle de validation sur les histoires d'apaisement : non essayée (Gemma 4, par API).
- La règle est rédigée pour le français et l'anglais ; les autres langues ne forment déjà plus d'histoire (addendum 110).

### Entrée du Trade-Bot

Changement d'entrée des deux moteurs, de la même façon : un apaisement conclu ne pousse plus dans le sens d'une
escalade. Bascule datée dans la table (déploiement de la #226, 14/11/2026 13:36:12 CET).

Commande de mesure de précision (serveur, lecture seule, avant le déploiement) :

    cd /var/www/geopol && set -a && . ./.env && set +a && .venv/bin/python3 - <<'PY'
    import os, re, unicodedata, collections, psycopg2
    from Flask.oracle import oracle_db
    # Motifs recopiés de event_detector_tasks (addendum 111), tels qu'ils seront déployés
    NOUNS = re.compile('\\b(peace\\ agreement|accord\\ de\\ paix|traite\\ de\\ paix|cessez\\ le\\ feu|peace\\ accord|peace\\ treaty|cease\\ fire|peace\\ deal|armistice|ceasefire|treve|truce)\\b')
    ACTS = re.compile('\\b(comes\\ into\\ force|entre\\ en\\ vigueur|came\\ into\\ force|takes\\ effect|took\\ effect|take\\ effect|obtiennent|en\\ vigueur|announced|announces|acceptent|respectee|proclamee|concluent|instauree|clinches|declares|accepted|in\\ force|proclame|clinched|annoncee|instaure|decretee|acceptee|announce|declared|respecte|brokered|secured|accepts|obtenue|signent|brokers|conclus|reaches|scellee|decrete|accepte|holding|conclut|annonce|secures|reached|conclue|declare|signee|secure|begins|agreed|clinch|conclu|obtenu|signed|broker|accept|agrees|scelle|signes|sealed|agree|signs|tient|seals|began|signe|reach|holds|seal|sign|held)\\b')
    LIFTED = re.compile('\\b(allegement\\ des\\ sanctions|sanctions\\ were\\ lifted|levent\\ les\\ sanctions|sanctions\\ are\\ lifted|levee\\ des\\ sanctions|leve\\ les\\ sanctions|lifted\\ sanctions|sanctions\\ lifted|lifts\\ sanctions|eases\\ sanctions|eased\\ sanctions|lift\\ sanctions)\\b')
    NOT_CALM = re.compile('\\b(fin\\ de\\ la\\ treve|effondrement|negotiations|negociations|no\\ ceasefire|pourparlers|considering|violations|pourraient|ends\\ truce|considered|looking\\ at|even\\ after|envisagent|meme\\ apres|threatens|calls\\ for|collapsed|considers|scenarios|collapses|possibles|violation|suspended|possible|violates|pourrait|menacent|scenario|no\\ truce|rejected|suspends|weighing|collapse|proposed|planning|violated|proposes|suspendu|envisage|proposal|propose|suspend|mulling|opinion|dementi|refuses|rejette|appelle|failure|rejects|violate|without|refused|espoirs|tribune|despite|refuse|denied|depuis|projet|threat|espoir|rompue|dement|menace|broken|violee|killed|failed|weighs|malgre|etudie|pas\\ de|denies|breaks|might|rompt|plans|rompu|talks|echec|broke|fails|would|since|mulls|draft|hopes|could|viole|urges|morts|tues|hope|dead|not|pas)\\b')
    def norm(text):
        text = re.sub(r"[’‘'`´]", ' ', text or '')
        plain = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode()
        return ' '.join(re.findall(r'[a-z0-9]+', plain.lower()))
    def calm(title):
        t = norm(title)
        if not t or NOT_CALM.search(t):
            return False
        return bool(LIFTED.search(t) or (NOUNS.search(t) and ACTS.search(t)))
    conn = oracle_db.get_connection()
    rows = conn.execute("SELECT id, type, label, location FROM events WHERE type IN "
                        "('conflict_escalation','sanctions_pressure','diplomatic_crisis') AND created_at >= date('now','-30 day')").fetchall()
    pg = psycopg2.connect(os.environ['DATABASE_URL'], connect_timeout=5)
    total, caught, per = 0, [], collections.Counter()
    for r in rows:
        ids = [int(s['reference_id']) for s in conn.execute(
            "SELECT reference_id FROM event_signals WHERE event_id = ? AND source_type = 'rss'", (r['id'],)).fetchall()
            if (s['reference_id'] or '').isdigit()]
        if not ids:
            continue
        with pg.cursor() as cur:
            cur.execute("SELECT title FROM articles WHERE id = ANY(%s)", (ids,))
            titles = [t for (t,) in cur.fetchall()]
        total += len(titles)
        for t in titles:
            if calm(t):
                caught.append((r['id'], r['type'], r['location'], t)); per[(r['id'], r['location'], r['label'])] += 1
    print(f'articles lus (30 jours) : {total} ; retirés par la règle : {len(caught)}')
    for (i, loc, lab), n in per.most_common(10):
        print(f'   evt_{i} {loc} « {(lab or "")[:50]} » : {n} retiré(s)')
    print('TOUS les titres retirés (à relire : chacun doit rapporter un apaisement conclu) :')
    for i, ty, loc, t in caught:
        print(f'   evt_{i} {ty} {loc} | {t[:120]}')
    pg.close()
    PY

### Résultats de l'étude du poids conflit → marchés par canaux (passage du 15/11/2026 sur le serveur)

Lus selon le protocole fixé (`conflict_channels.md`), sans le modifier. Aucune série en erreur ; poids d'OMEGA lu :
0,75, latence 2 h, demi-vie 5 jours. Médiane à 5 séances, nombre dans le sens attendu, probabilité de permutation :

| Canal (sens attendu) | Crises interétatiques | Grandes guerres | Ensemble |
|---|---|---|---|
| VIX (hausse) | -2,92 %, 12/30, 0,85 | +6,91 %, 9/15, 0,019 | -0,90 %, 21/45 |
| Défense ITA (hausse) | +0,41 %, 15/23, 0,49 | +1,48 %, 11/15, 0,066 | +0,64 %, 26/37 |
| Brent (hausse) | +1,40 %, 15/23, 0,16 | +1,13 %, 7/14, 0,27 | +1,40 %, 22/37 |
| Or (hausse) | -0,46 %, 11/28 | +0,01 %, 8/15 | -0,20 %, 19/43 |
| Franc suisse, EUR/CHF (baisse) | +0,13 %, 11/25 | **soutenu** : -0,36 %, 9/15, 0,017 | +0,01 %, 20/40 |
| Yen, USD/JPY (baisse) | +0,30 %, 10/27 | +0,28 %, 7/15 | +0,29 %, 17/42 |
| ACWI (baisse) | +0,55 %, 7/23 | -0,13 %, 7/14 | +0,53 %, 14/37 |
| Dollar (deux côtés, hors usage) | +0,05 % (30) | +0,23 % (15) | +0,10 % (45) |
| Change du pays (hausse) | **USD/PKR soutenu** : +0,66 %, 4/5, 0,05 ; USD/CNY +0,04 % (17), USD/INR +0,11 % (8), USD/TWD -0,40 % (7) non soutenus ; USD/JPY (3), USD/PHP (2), USD/TRY (4) insuffisants | — | USD/PKR soutenu |

Canaux soutenus : 1 par groupe (attendus par hasard : 0,27 pour les crises interétatiques, 0,13 pour les guerres, 0,24
pour l'ensemble). Extinction (seul canal soutenu de l'ensemble) : USD/PKR, médiane +0,66 % à 5 séances, +0,59 % à 20,
demi-vie implicite de 105 séances (une dépréciation durable, pas un retour à la moyenne ; 5 événements).

Lecture : après une crise interétatique régionale (Inde-Pakistan, Chine-Taïwan pour l'essentiel), les canaux mondiaux ne
bougent pas dans le sens attendu (le VIX et l'or baissent, les actions mondiales montent), ce que l'étude multi-blocs
donnait déjà pour les marchés nationaux. Après une grande guerre, les canaux vont dans le sens attendu (VIX +6,9 %,
défense +1,5 %, franc refuge) ; seul le franc passe la règle, le VIX et la défense la manquent de peu. La demi-vie de 5
jours de la matrice n'est pas testable : aucun canal mondial n'est soutenu dans l'ensemble. Décisions d'usage (C5) à
prendre par l'auteur.

### Décisions de l'auteur (15/11/2026) et application

Remarques de l'auteur sur la lecture : (1) le résultat des crises régionales s'explique si l'on considère les réactions
internationales et les positions attentistes (logiques de bloc, déclarations des Nations unies) : une crise reste le plus
souvent un plateau d'équilibre que les États cherchent à préserver (l'ambiguïté stratégique américaine entre la Chine et
Taïwan, lue par la théorie des jeux et l'incertitude de Dempster-Shafer) ; l'instabilité s'ouvre par un effet « boule de
neige » des alliances, selon le poids économique des alliés qui s'en mêlent, ou par un événement déclencheur ; (2) le
système monde s'analyse comme une agrégation de sous-ensembles fonctionnels (continents, régions, pays ; les premiers pays
du monde, des fédérations d'États, portant des inerties lourdes), doublée d'une copie informationnelle (échanges,
marchés, information) ; un sous-ensemble d'utilité marginale perturbe peu, un sous-ensemble majeur peut provoquer
perturbation, mutation ou effondrement (théorie des organisations, Bateson). Ces dimensions ne sont pas mesurées par
l'étude : un chantier à part, qui relierait la théorie des jeux, Dempster-Shafer et les blocs à la question.

Décisions d'usage (C5) :
1. La lecture « ensemble » décide (le détecteur ne distingue pas une crise régionale d'une grande guerre).
2. Les nœuds proches sont assimilés à leur canal mesuré (hydrocarbures ensemble, valeurs refuges ensemble...) : un
   conflit ne propage plus de résonance vers la volatilité (VIX, Fear & Greed), les hydrocarbures (Brent, WTI, gaz
   naturel), les valeurs refuges (or, argent) ni les actions mondiales (S&P 500, Euro Stoxx) ; le dollar (indice,
   EUR/USD) est inchangé (hors usage) ; les canaux non mesurés (taux, bitcoin, cuivre) gardent le poids, marqué « non
   mesuré ».
3. Les signaux des grandes guerres (VIX, défense, franc suisse) reçoivent un protocole prospectif propre (brouillon :
   `Flask/modules/archive/protocols/war_channels_prospective.md`, à valider), les données qui les ont fait naître ne
   pouvant les valider. Remarque de l'auteur : le système est supposé apprendre de ses réussites et de ses erreurs.
4. Le poids d'un conflit n'est plus appliqué aux autres types d'événements.

Application : `omega_graph.conflict_market_propagation` (statuts : hors conflit, non soutenu, hors usage, non mesuré),
appelée par l'enrichissement de propagation du graphe ; un lien d'un conflit vers un canal non soutenu est marqué absent
(`propagation_weight` à None, `propagation_status`), et le score de résonance l'ignore (`omega_resonance_scorer` :
auparavant, un poids absent retombait sur le poids propre du lien). Tests : `test_conflict_market_propagation.py` (22,
tous échouent sur l'ancien code ; sur l'ancien score, un lien marqué absent plantait le calcul, `TypeError`). Doublures :
elles prouvent la logique, pas le graphe du serveur.

Entrée du Trade-Bot : le score de résonance est une entrée de la couche géopolitique du v1 et une lecture archivée du v2 ;
changement d'entrée des deux moteurs, de la même façon. Bascule datée dans la table (déploiement de la #228, 15/11/2026
05:58:32 CET).

### Protocole prospectif des grandes guerres (fixé le 15/11/2026)

Décisions de l'auteur du 15/11/2026 sur le brouillon : les deux définitions des chocs sont écartées (l'entrée en guerre
mesurée datée par la mesure arrive 4 à 8 semaines après le choc, quand la fenêtre de 5 séances est passée ; le sursaut
de presse dans une guerre mesurée saisit surtout des guerres locales, auxquelles l'étude a déjà répondu). Le test porte
sur la population de C2b, décrite par des critères écrits, et sur l'entrée en guerre mesurée datée par la première
histoire de l'Oracle. Remarque de l'auteur : les belligérants frappent les fournisseurs critiques de leurs opposants
directs, alliés régionaux extérieurs à leur alliance (pétrole roumain puis soviétique de l'Allemagne nazie) ; ce sont
les infrastructures qui comptent, pas les morts. Le projet est réputé continuer après la fermeture du site ; en veille,
les chocs sont inscrits à la main, en rattrapage.

Protocole : `Flask/modules/archive/protocols/war_channels_prospective.md` ; lecture :
`Flask/modules/archive/war_channels_prospective.py` ; registre : `Flask/modules/archive/registers/war_shocks.csv`
(vide : aucun choc depuis le début du test, le 16/11/2026 00:00 UTC).
- Populations : ouverture d'hostilités (W2a, attaquant ou cible doté de l'arme nucléaire ou grand producteur
  d'hydrocarbures, au moins 2,5 % de la production mondiale de pétrole ou de gaz en 2024, Our World in Data) ; attaque
  sur l'approvisionnement (W2b, infrastructure énergétique d'un grand producteur ou flux d'un détroit des routes du LSI,
  sans seuil de morts) ; entrée en guerre mesurée (W2c, seuil de 1 000 morts sur 12 mois franchi, choc daté par la
  première histoire de conflit de l'Oracle après 28 jours de silence). Un choc par épisode : 24 h pour une même attaque,
  90 jours entre deux chocs d'une même paire dans un même sens.
- Canaux de l'hypothèse : VIX, ETF de défense, franc suisse ; le Brent et le gaz européen (TTF) en plus pour W2b. Les
  autres sont publiés hors règle, le gaz américain (Henry Hub) compris. Le gaz (décision de l'auteur du 15/11/2026,
  avant toute inscription : il fait les engrais azotés, que le système surveille) entre ici seulement, pas dans l'étude
  par canaux ; `TTF=F` est ajouté à l'archive des prix (séances depuis le 23/10/2017, essai du 15/11/2026).
- Règle C4 ; lecture d'une population à 10 chocs écoulés (20 séances), jamais avant (le module refuse de calculer) ;
  échantillon décisif : les 10 premiers ; les suivants sont publiés hors règle.
- Contrôle rétrospectif des critères (hors protocole) : les 15 guerres de C2b les remplissent ; aucune des 32 crises
  régionales n'est une ouverture au sens de W2a, à la lecture de leurs libellés (non automatisée).
- Choix faits à l'écriture, modifiables par l'auteur avant la première inscription : les frappes sur l'infrastructure
  propre de l'adversaire direct comprises dans W2b ; le seuil de 2,5 % ; les 90 jours (validés par l'auteur le même
  jour). Défaut de la première rédaction, corrigé avant toute inscription : elle disait le gaz absent de l'archive des
  prix, sans vérification ; le Henry Hub y était.

Tests : `test_war_channels_prospective.py` (23 ; module nouveau, aucun ancien comportement à faire échouer). Doublures :
elles prouvent les critères, les épisodes, la datation de W2c et le refus de lire avant 10 chocs, pas les données du
serveur. Non vérifié : `server_entries` (séries ACLED et base de l'Oracle du serveur), lancé par
`python -m Flask.modules.archive.war_channels_prospective` ; la lecture rétrospective des 32 crises.

Entrée du Trade-Bot : aucune (étude d'archive ; OMEGA inchangé).

## Addendum du 15/11/2026 (112) — Les explications d'OMEGA ne s'archivaient pas ; effet passé des histoires « Global »

### Constat

L'addendum 110 laissait l'effet passé des histoires « Global » sur les directions d'OMEGA « non mesuré », en supposant
que les graphes archivés à chaque scan permettraient de le relire. Vérification du 15/11/2026 : le graphe n'est pas
archivé, et la lecture des directions archivée à chaque scan (`tradebot_v2_observations.readings.omega_directions`,
`v2_inputs.omega_directions_reading`) ne gardait, par actif, que le sens, la force, la cohérence, la couche et la nature
de la source principale. Les chemins de l'explication n'étaient pas gardés : la part d'une histoire « Global » dans une
direction passée ne se relit pas, ni, plus généralement, la part de toute source dans une direction (le bulletin d'OMEGA
note par nature de source, sans pouvoir désigner le chemin qui s'est trompé). Remarque de l'auteur : « dérangeant et
contre-productif ».

### Décision de l'auteur (15/11/2026) et correction

Chaque scan archive désormais, par actif, une clé `explanations` : les trois premières contributions de la direction
« intelligence » (celle que lit le moteur) avec leur chemin, tels que publiés ; les composantes et le moteur dominant
(O3) ; les chemins de la direction complète seulement s'ils diffèrent. Aucun moteur ne lit cette clé : la forme compacte
lue par les moteurs est inchangée. Volume : environ 26 ko par scan (33 actifs), 1,2 Mo par jour à un scan toutes les 30
minutes.
Relevé du serveur (scan du 15/11/2026 07:30:20 CET, le premier après le déploiement de la #230) : 106 actifs (le
serveur suit aussi les actifs dynamiques ; l'estimation ci-dessus en comptait 33), dont 20 avec des chemins (les autres
n'ont aucune exposition d'OMEGA : un vrai vide) ; explications : 14 112 octets décompressés ; colonne `readings` entière,
stockée compressée : 7 495 octets. L'estimation de volume était donc trop haute : environ 0,4 Mo par jour pour toute la
lecture. Exemple : Boeing (BA), direction de défense tirée du point chaud du Pakistan (0,5), de l'escalade à Gaza (0,45)
et des frappes de la junte au Myanmar (0,275) ; composantes PK, ISRAEL_PALESTINE, MM, SS, GB.

Tests : `test_omega_explanations_archive.py` (3 ; les deux tests de la clé échouent sur l'ancien code, clé absente ; le
troisième vérifie que la lecture des moteurs est inchangée). `test_v2_observation_quality.py` : le résultat attendu de
la lecture complète (égalité exacte) porte la nouvelle clé, avec sa valeur exacte. Doublures : elles prouvent la forme,
pas le contenu des explications du serveur.

### Effet passé des histoires « Global » : ce qui reste mesurable

`Flask/modules/archive/global_stories_effect.py` (lecture seule) mesure ce que les archives permettent : l'exposition
(histoires de presse « Global » de la base de l'Oracle, fermées comprises : nombre par type, articles, jours, part des
histoires de presse actives jour par jour, liste des histoires de conflit, cas dangereux pour la demande de défense) et
les analyses du moteur v1 qui citent un libellé non générique (`tradebot_recommendations.analysis_text`, avant la
fermeture du 14/11 ; les libellés courts ou noms de type, « Conflict Escalation », ne sont pas cherchés et sont listés).
La part de ces histoires dans les directions passées reste non mesurée, faute d'archive. Tests :
`test_global_stories_effect.py` (3, module nouveau). Commande : `python -m Flask.modules.archive.global_stories_effect`.

Relevé du serveur (15/11/2026, après le déploiement de la #230) :
- Exposition : 655 histoires de presse « Global » (et non les seules 138 actives à la fermeture), du 19/04 au
  14/11/2026, soit 210 jours ; 19 759 articles ; durée médiane 39 jours. Part des histoires de presse actives, les
  jours où il y en avait : médiane 19,8 %, maximum 77,2 %. Par type : conflit 167, agitation sociale 163, choc de marché
  157, sanctions 122, crise diplomatique 28, énergie 15, crise politique 2, élection 1.
- Histoires de conflit « Global » : 167, dont les plus fournies comptent de 175 à 215 articles chacune, toutes intitulées
  « Conflict Escalation » (ou `conflict_escalation`). C'est le cas dangereux de l'addendum 110 (demande de défense poussée
  sans condition de lieu) ; leur présence dans le graphe, qui retient les 15 histoires de plus forte preuve, ne se
  relit pas.
- Analyses du moteur v1 : 117 sur 6 647 (1,8 %) citent un libellé « Global » non générique (WATCH 74, HOLD 41, BUY 2) ;
  actifs les plus cités : sucre 18, maïs 11, cacao 8, Northrop Grumman 8, ASML 6, TotalEnergies 6, Shell 5. Compte par
  défaut : les libellés génériques, dont tous ceux des histoires de conflit, ne sont pas cherchés.
- Lecture : pendant près de sept mois, environ une histoire de presse active sur cinq n'avait pas de lieu, et la plupart
  des histoires de conflit sans lieu portaient un libellé générique. Les résultats d'OMEGA et des deux moteurs avant la
  bascule du 14/11/2026 (table des dates de bascule) se lisent avec ce défaut, dont l'ampleur dans les directions reste
  inconnue.

### Revue mensuelle du test prospectif des grandes guerres

`Flask/modules/archive/war_review.py` : histoires de conflit et d'énergie du mois et leurs titres, avec un tri préalable
(mots d'infrastructure, détroits des routes du LSI, mots d'ouverture, pays du critère), qui ne décide de rien (W2e du
protocole). Tests : `test_war_review.py` (7, module nouveau).

### Entrée du Trade-Bot

Aucune : la clé ajoutée n'est lue par aucun moteur. Pas de bascule à dater.

## Addendum du 15/11/2026 (113) — Langues de la presse : faux amis, gentilés, et un tiers du corpus non lu

### Constat (échantillon du serveur, 20 000 articles tirés au hasard sur 14 jours, langue mesurée par langdetect)

| Langue | Articles | Avec un mot-clé | Situés | Non situés |
|---|---|---|---|---|
| anglais | 8 921 | 1 510 | 1 130 | 380 |
| français | 4 044 | 505 | 355 | 150 |
| russe | 2 252 | 29 | 4 | 25 |
| arabe | 1 179 | 0 | 0 | 0 |
| allemand | 1 017 | 60 | 9 | 51 |
| incertaine | 825 | 13 | 12 | 1 |
| chinois | 744 | 0 | 0 | 0 |
| italien | 530 | 4 | 2 | 2 |
| indonésien | 271 | 1 | 0 | 1 |
| espagnol | 116 | 25 | 5 | 20 |
| hindi | 50 | 7 | 6 | 1 |
| autres (11 langues) | 51 | 0 | 0 | 0 |

1. Un tiers de la presse collectée (russe, arabe, allemand, chinois, italien, indonésien, espagnol : 31 %) n'est presque
   pas lu par le détecteur d'événements : ses mots-clés sont français et anglais, sauf quelques mots allemands,
   espagnols et portugais des élections et des crises politiques. Pour le russe, l'arabe et le chinois, la normalisation
   des textes (`omega_zones._norm`) efface les écritures non latines : « Война на Украине », « حرب في غزة », « 乌克兰战争 »
   deviennent des chaînes vides ; aucun nom ni aucun mot-clé ne peut y être reconnu. La règle « aucune aire d'étude
   présupposée » est tenue dans la collecte, pas dans la lecture.
2. Faux amis : les « conflits » allemands de l'échantillon venaient tous de « war » (« était » : un défilé de lampions à
   Chemnitz, une fuite de l'AfD, un portrait de médecin) ; l'italien « guerre » (« guerres ») était figuré ; le russe
   « crash » était un plantage d'ordinateur. À l'inverse, les mots ajoutés exprès (« Parlamentswahl », « elecciones »)
   et les mots anglais des titres hindi (attaque houthie contre l'Arabie saoudite) tombaient juste.
3. Gentilés : la table écrite à la main couvrait une cinquantaine de pays.

### Décisions de l'auteur (15/11/2026) et corrections

1. Protection : un mot-clé ne compte que dans un article de sa langue mesurée (`event_detector_tasks.speaks`,
   `KEYWORD_LANGUAGES` : français et anglais par défaut, les mots allemands, espagnols et portugais marqués) ; langue
   incertaine ou non mesurée, tous les mots comptent comme avant. Coût accepté (règle 8) : les mots anglais des titres
   hindi ou russes ne comptent plus (environ 6 histoires vraies sur 20 000 articles), jusqu'au vocabulaire propre de ces
   langues. Le journal du détecteur compte les articles dont les mots-clés sont d'une autre langue que la leur.
2. Gentilés de tous les pays du dictionnaire des lieux, en français et en anglais : `Flask/lib/world_demonyms.py`,
   généré par `tools/build_world_demonyms.py` depuis le relevé Wikidata du 15/11/2026 (`tools/wikidata_demonyms_2026-11-15.csv`,
   propriété P1549) : 1 178 formes, 209 pays ; les formes de Wikidata et leur pluriel régulier, sans féminin fabriqué ;
   une forme que deux pays partagent n'est pas retenue (Congolese, Dominican, guinéen, britannique avec les îles Vierges
   britanniques) ; les gentilés de la Géorgie non plus (homonyme de l'État américain) ; les gentilés écrits à la main
   passent avant (« Congolese » y reste la RD Congo, choix antérieur, inchangé). Un gentilé dans un nom de mer ou de
   continent ne désigne aucun pays (« Indian Ocean », « océan Indien », « Latin American », « nord-américain »...) :
   ce dernier point corrige aussi un défaut ancien (« Latin American » désignait les États-Unis).
   Essai sur des titres réels (453 titres d'histoires « Global » relevés le 14/11/2026) : 22 titres situés de plus,
   aucun lieu faux relevé (« Serbian broadcaster », « Irish rugby », « Kenyans », « Sanctions américaines contre la CPI » ;
   trois titres allemands justes par coïncidence : « Australien », « Armeniens », « Indonesien » s'écrivent comme les
   gentilés français).
3. Ouverture aux autres langues, dans l'ordre russe, chinois, allemand, puis arabe : normalisation qui garde les
   écritures non latines (comparaison sans limite de mot pour le chinois), noms de pays du CLDR d'Unicode, gentilés de
   Wikidata, mots-clés par langue. Validation : sur le titre et au moins les 200 premiers caractères du corps de chaque
   article attrapé (décision de l'auteur : le titre seul ne suffit pas). À faire.

Défaut relevé en chemin, non corrigé : « Two Indonesian army soldiers killed in helicopter crash » forme un conflit
(terme faible « killed » et acteur armé « soldiers ») : le lieu est juste, le type est faux. Un accident n'est pas un
combat ; à traiter avec les exclusions du détecteur. Même famille, relevée le 15/11/2026 dans les explications archivées
(composante `theatre:GB` de la défense de Boeing) : `evt_9018` « Complot d'attentats terroristes contre une base aérienne
britannique » est un conflit au Royaume-Uni. Le lieu est juste ; le type ne l'est pas forcément : un complot déjoué est une
intention, pas un acte armé (comme l'apaisement conclu, le mot n'est pas l'acte). L'autre source de la composante,
`hotspot_GB` (plancher de belligérance de l'UCDP, 28, écart nul), est voulue (points chauds, décision du 23/10/2026).

Chantier noté, distinct (auteur) : la traduction des articles dans la langue choisie par l'utilisateur, dans l'interface.

Contrôle sur le serveur après le déploiement de la #231 (même échantillon : 20 000 articles sur 14 jours ; articles
avec un mot-clé, ancienne règle → nouvelle) : anglais 1 478 → 1 478 ; français 562 → 562 ; langue incertaine 18 → 18 ;
russe 16 → 0 ; allemand 53 → 4 (mots d'élection allemands : « USA wählen Kongress… », « Mélenchon will Frankreich aus
der Nato führen ») ; italien 2 → 0 ; hindi 7 → 0 ; espagnol 17 → 11 (mots d'élection espagnols). La protection retire
les faux amis sans toucher au français ni à l'anglais.

Tests : `test_keyword_languages.py` (7 ; 5 échouent sur l'ancien code ; les 2 autres vérifient que l'anglais et la
langue incertaine se lisent comme avant) ; `test_world_demonyms.py`. Doublures : la langue mesurée est remplacée dans
les tests (la CI n'installe pas langdetect) ; la détection réelle se contrôle sur le serveur par le journal du détecteur.

### Entrée du Trade-Bot

Changement d'entrée des deux moteurs, de la même façon : les histoires de l'Oracle (et donc le graphe d'OMEGA) perdent
les faux mots-clés des autres langues et gagnent les articles situés par les nouveaux gentilés. Bascule datée dans la
table (déploiement de la #231, 15/11/2026 07:44:02 CET).

## Addendum du 23/11/2026 (114) — Un accident ou un complot n'est pas un combat

### Constat

Relevé dans les explications archivées (addendum 113) : la composante britannique de la défense de Boeing venait de
`evt_9018` « Complot d'attentats terroristes contre une base aérienne britannique ». Le détecteur lisait un conflit dans
un terme faible accompagné d'un acteur armé (« soldiers killed », « attaque terroriste ») sans regarder si l'article
rapportait un acte. Relevé du serveur (23/11/2026, articles des 30 derniers jours) : 6 477 articles lus comme conflit,
dont 67 sans aucun terme fort et avec un marqueur d'accident (33) ou de complot (34). Exemples :
- accidents : avion de transport militaire russe en Sibérie (19 morts), MiG-29 serbe, collision de deux avions
  philippins, hélicoptère de l'EUFOR en Bosnie, hélicoptères de l'armée indonésienne, train en Espagne (mots « military »
  du corps), jet privé en Floride (mots « military », « missile », « drones » des menus de la page) ; un arrêté du
  Journal officiel (programme d'examen) ;
- complots : inculpations pour RAF Fairford (en anglais et en français), attentats « déjoués » annoncés par le FSB,
  condamnation pour un projet d'assassinat, alertes de voyage, fuite sur un plan d'attaque contre l'Iran ; deux faux
  conflits sans rapport (une tribune politique, une fuite à la Maison-Blanche).

### Décisions de l'auteur (23/11/2026) et correction

Un conflit lu seulement par un terme faible et un acteur armé n'en est pas un quand l'article rapporte un accident ou un
projet d'attaque (`event_detector_tasks.not_an_act`, listes `_ACCIDENT`, `_PLOT`) ; un terme fort (frappe aérienne,
bombardement, guerre) garde le conflit. Contre-règle : un appareil abattu, intercepté ou touché n'est pas un accident
(`_SHOT_DOWN` : « Upgraded Russian cruise missile crashes in Ukraine », « Russia loses about 13 warplanes in a month »
seraient sinon écartés ; elle ne joue que si l'article le dit). Perte acceptée (règle 8) : « Iran Denies 'Dirty Bomb'
Plot, Continues Attacking Neighbors with Drones » ; ces attaques sont rapportées ailleurs avec des termes forts.
Remarque de l'auteur : on ne peut pas distinguer une attaque réelle d'un « false flag » dans ce genre de cas sans une
latence raisonnable (les enquêtes) ; un complot annoncé n'est pas un fait établi.

Tests : `test_not_an_act.py` (9, titres et débuts de corps réels du relevé, sauf mention) ; 6 échouent sur l'ancien code
(accidents et complots lus comme conflits) ; les 3 autres vérifient que l'appareil intercepté, le terme fort et l'attaque
armée sans marqueur restent des conflits.

### Défauts relevés en chemin, non corrigés

- Le détecteur lit le corps brut des articles, HTML et contenu de la page compris : le jet privé de Floride déclenchait
  « military », « missile », « drones » venus des menus du site. Un nettoyage du corps (texte de l'article seul) est un
  chantier à part.
- Les termes faibles ne connaissent pas « kill », « killing », « attacked » : « Rebels kill 20 villagers in eastern Congo »
  n'est pas lu comme un conflit (essai du 23/11/2026, phrase construite).

### Entrée du Trade-Bot

Changement d'entrée des deux moteurs, de la même façon (histoires de l'Oracle, graphe d'OMEGA). Bascule datée dans
la table (déploiement de la #232, 23/11/2026 14:21:35 CET).

## Addendum du 23/11/2026 (115) — Le détecteur lit le russe

### Constat

Addendum 113 : la normalisation des textes (`omega_zones._norm`) effaçait les écritures non latines ; aucun article russe
ne pouvait former d'histoire. Validation du 23/11/2026 sur le serveur : 24 020 articles russes en 30 jours (environ un
neuvième de la presse collectée).

### Décisions de l'auteur (23/11/2026) et correction

1. Normalisation : l'alphabet cyrillique est gardé, en minuscules, sans diacritiques (« ё » → « е », « й » → « и », des
   deux côtés de toute comparaison). Un texte latin se normalise exactement comme avant : 237 883 textes réels sans
   cyrillique comparés, aucune différence (`test_cyrillic_norm.py`).
2. Dépendance pymorphy3 (licence MIT, dictionnaire OpenCorpora de 16 Mo ; `requirements.txt`, `requirements-ci.txt`) :
   chaque mot russe est ramené à sa forme de base avant comparaison (`Flask/lib/russian.py`). Essai : les cas des noms de
   pays et des mots de conflit tombent juste ; environ 14 000 mots par seconde, avec cache. Un mot à majuscule prend sa
   lecture géographique, sauf en tête de phrase (« Львов » est la ville, pas le génitif pluriel de « лев » ; « Газа »
   dans la phrase est Gaza, « Газа не будет » en tête est du gaz). Sans pymorphy3, le russe n'est pas lu (le journal le dit).
   À installer sur le serveur au déploiement : `.venv/bin/pip install pymorphy3==2.0.6 pymorphy3-dicts-ru==2.4.417150.4580142`
   (fait le 23/11/2026 pour la validation).
3. Lieux russes (`Flask/lib/russian_places.py`, généré par `tools/build_russian_places.py`, 1 186 formes) : noms du CLDR
   49.0.0 ; libellés, alias et capitales actuelles de Wikidata (relevé du 23/11/2026) ; gentilés de Wikidata ; adjectifs
   dérivés du nom du pays ou de ses gentilés (-ский, -ийский, -йский, -кий) et gardés seulement si le dictionnaire de
   pymorphy3 les connaît comme adjectifs (décision de l'auteur : dérivation vérifiée, faute de table publiée ; Wikidata
   n'en relie que cinq à leur pays) ; lieux des théâtres et quelques villes, écrits à la main. Écartés : un nom que deux
   pays partagent (« Корея », « Конго », « нигерский »), les sigles de moins de trois lettres (« РК », « КР »), un nom de
   continent (« Америка ») et quatre homonymes de mots courants (« Того », « Перу », « Чад », « Чили »). Un pays, une
   capitale ou un lieu doit porter sa majuscule ; un gentilé ou un adjectif s'écrit en minuscules en russe.
4. Mots-clés russes (`event_detector_tasks.RU_EVENT_PATTERNS`, termes faibles, acteurs, exclusions), à leur forme de
   base, comptés seulement dans un article russe. Validés sur les articles du serveur (titre et 200 premiers caractères
   du corps, décision de l'auteur ; relevé du 23/11/2026) : conflits 2 437 articles reconnus (sur 25 exemples, une
   quinzaine de faits réels : pont de Crimée, drones sur la Bachkirie et la région de Moscou, missiles sur Belgorod,
   raffineries ; les autres citaient la guerre en repère de temps ou en contexte) ; sanctions 330 (justes pour
   l'essentiel) ; troubles 400 ; élections 898 ; crises politiques 147 ; crises diplomatiques 37 ; chocs de marché 67 ;
   énergie 15 ; écartés 302 (accidents, complots) et 93 (manœuvres, « учения »). Corrections tirées de la validation :
   « война » ne compte pas en repère de temps (« до войны », « с начала войны ») ; « протест » diplomatique (« выразить
   протест », « нота протеста ») n'est pas une manifestation ; « второй тур » seul est un tournoi (gardé : « второй тур
   выборов ») ; « ультиматум » (presque toujours figuré), « крах » et « финансовый кризис » (figurés) retirés.

Limites connues : l'apaisement conclu (addendum 111) n'est pas reconnu en russe (« перемирие » avec « война » reste un
conflit) ; une large part du corpus russe vient de la presse d'État (Lenta, RIA, TASS), dont le cadrage entre aussi
(une frappe ukrainienne y est un « теракт ») : le détecteur retient l'acte et le lieu, et la confiance d'une histoire
suit le nombre de rédactions distinctes. Les autres langues (arabe, allemand, chinois...) ne sont pas encore lues.
Remarques de l'auteur (23/11/2026) : que la plupart des articles russes viennent de la presse d'État n'est pas un défaut,
puisque le système cherche à capter toutes les tendances observables ; le manque serait plutôt la pluralité interne aux
pays, en partie compensée par les réseaux sociaux. Pour les crises diplomatiques, le résultat était prévisible : la
langue diplomatique russe est emphatique, une « belle lettre » qui use souvent de la litote.

Tests : `test_cyrillic_norm.py` (11 ; les tests du cyrillique échouent sur l'ancien code) ; `test_russian.py` (22 ; lieux
et événements échouent sur l'ancien code ; les faux amis de la validation sur titres réels) ; `test_keyword_languages.py`
adapté (formes comparées des mots russes). Doublure : la langue de l'article dans les tests du détecteur.

### Entrée du Trade-Bot

Changement d'entrée des deux moteurs, de la même façon (histoires de l'Oracle, graphe d'OMEGA). Bascule datée dans
la table (déploiement de la #233, 23/11/2026 15:24:41 CET).

## Addendum du 24/11/2026 (116) — Russe : qui parle, qui frappe, où

### Constat

Après le déploiement de la #233 (23/11/2026), les premières histoires russes ont montré deux défauts. Le premier : les
tournures impersonnelles de la presse russe (« В России оценили… по Украине », « В Ливии заявили… ») situaient l'article
au lieu de la parole. Le second : « война », terme fort, faisait des conflits de commentaires, de titres de films et
d'histoire. Quatre mesures sur le serveur ont suivi, toutes en lecture seule, avec les règles appliquées en mémoire ou
chargées depuis la branche :
1. 24 263 articles russes sur 30 jours ;
2. la même base, règles complétées ;
3. 201 959 articles, toutes langues ;
4. 24 121 articles russes.

Les comptes de la troisième et de la quatrième mesure lisent le corps tel que le détecteur le lit, balises HTML
comprises. Les deux premières retiraient les balises, d'où 2 256 conflits situés au départ au lieu de 2 226.

### Décisions de l'auteur (24/11/2026) et corrections

1. **Lieu de la parole.** « в X <verbe de parole> » ne situe pas l'article, ni « в <institution> X <verbe> ». Une
   institution seule peut s'intercaler (МИД, Минобороны, правительство…). Sans cette restriction, « Кандидат в
   президенты Франции пригрозил… » perdait la France (`omega_zones._speaker_place`).
2. **« война » devient un terme faible** : il faut un acteur armé. Exemples écartés à juste titre : l'actrice des
   « Звёздные войны », Lavrov et Stubb, la nazie danoise de 112 ans, Moscou en 1941, la « guerre de la corruption ».
3. **Pont de Crimée.** « Крымский мост » et « Керченский мост » sont un lieu, la Crimée (`tools/build_russian_places.py`).
   Auparavant, un article sur ses attaques prenait un lieu du corps, l'Allemagne par exemple. Environ 60 articles de la
   quatrième mesure passent en Crimée.
4. **Acteur armé désigné par un État.**
   - Un adjectif national juste devant un nom d'attaque (« украинских ударов ») : 30 conflits gagnés, tous réels ou
     consacrés aux suites de frappes réelles.
   - Un pays ou une capitale juste devant un verbe d'attaque, à condition :
     - que ce nom puisse être sujet : « с Россией ударит », « под Киевом ударило » sont écartés ;
     - que le verbe soit conjugué au passé ou au présent : l'infinitif (« пригрозил ударить », « могут нанести ») et
       le futur (« Иран ударит по базам… если ») sont écartés.

     Le resserrement a été décidé sur la troisième mesure, où 7 exemples sur 21 étaient faux. La quatrième compte
     28 conflits gagnés, dont 3 faux connus.
   - Une garde de sport s'applique (remarque de l'auteur). Lue dans le corps, elle écartait des frappes réelles sans
     écarter aucun article de sport (7 cas sur 7, dont « Футболисты «Локомотива» ехали в поезде, попавшем под удар
     ВСУ ») : elle lit le titre seul.
   - Les verbes d'attaque ne sont pas des termes faibles à part entière : seul, l'infinitif d'une menace suffisait.
5. **L'attaquant et la nationalité d'un acteur armé ne situent pas l'article** (règle 8) : « российского удара »,
   « Украина атаковала », « украинские беспилотники атаковали Краснодарский край », « ВС России ударили по… на
   Украине », « российскими подразделениями ». Un gentilé n'est pas concerné : « ужаснувшей россиян атаке » désigne
   les victimes et situe en Russie. Faute d'autre lieu, l'article n'a pas de lieu.
   - Exemple corrigé : Камышеваха, 72 morts, situé avant en Russie, passe en Ukraine.
   - Article sans autre lieu : « Украина атаковала два НПЗ в Краснодарском крае » ne situe plus rien.
6. **Règle du titre, mesurée puis écartée.** La voie faible aurait exigé que le titre porte le terme faible ou l'acteur.
   Sur 201 959 articles, elle écartait 318 conflits anglais, 49 français et 447 russes. Sur 8 exemples anglais, 6 étaient
   réels (« Iran launches third round of strikes on Bahrain », « Ukraine damages Crimean bridge… ») : les titres disent
   l'attaque avec des mots absents de la liste des termes faibles (strikes, targets, damages, shot dead). L'auteur
   reviendra peut-être sur la question avec une méthode standardisable.

**Résultat (quatrième mesure).**

| Russe, 30 jours | Avant | Après |
|---|---|---|
| Conflits situés | 2 226 | 1 776 |
| Histoires situées | 3 518 | 3 155 |

Principaux déplacements : Russie → Ukraine 90 ; Ukraine → Crimée 31 ; Russie → Crimée 29.

Sur 30 conflits perdus tirés au hasard (graine fixe) :
- 24 étaient faux à juste titre (commentaires, histoire, élections, escroqueries, menaces) ;
- 6 rapportent une frappe réelle restée sans lieu (Orel, Dnipro, Kryvyï Rih, oblasts de Briansk et de Samara, LNR).
  Cinq étaient situés à tort auparavant, par l'attaquant.

Tests : `test_russian.py`, 43 tests. Les tests nouveaux échouent sur le code de la mesure précédente, sur des titres et
débuts de corps réels, sauf mention. Doublure : la langue de l'article.

### Défauts relevés en chemin, non corrigés

- **Oblasts et villes absents de la table russe.** « Брянской области », « Самарскую область », « Одесской области »,
  « Кривой Рог », « Днепр », « Орёл », « ЛНР » ne situent rien. Des frappes réelles restent donc sans histoire.
  Prochain chantier proposé : les divisions de premier niveau de la Russie et de l'Ukraine en russe (Wikidata). Les
  territoires disputés seraient rattachés aux lieux de théâtre (Donbass, Zaporijia, Crimée), jamais à un pays.
- **Sens figuré au nominatif.** « США нанесли «серьёзный удар» по Украине » (un accord diplomatique) et « потребовал,
  чтобы США нанесли удары » restent des conflits.
- **Propriétaire et lieu.** « Иран атаковал две базы Соединенных Штатов в Бахрейне » est situé aux États-Unis.
- **Ministère et lieu.** « сообщило Минобороны России » situe en Russie une frappe sur le port de Tchornomorsk.
- **Textes fixes de flux.** Seuls 4 flux sont concernés sur 30 jours (107 articles). Méduza n'en fait pas partie.

### Entrée du Trade-Bot

Changement d'entrée des deux moteurs, de la même façon (histoires de l'Oracle, graphe d'OMEGA). Bascule datée dans
la table (déploiement de la #234, 24/11/2026 02:38:48 CET).

## Addendum du 24/11/2026 (117) — Russe : oblasts et localités

### Constat

Quatrième mesure de l'addendum 116 : sur 30 conflits russes perdus tirés au hasard, six rapportaient une frappe réelle
restée sans lieu. Les oblasts, les villes et les villages n'étaient pas dans la table russe (« Брянской области »,
« Кривой Рог », « Орёл », « ЛНР »). Cinq de ces six frappes étaient auparavant situées, à tort, chez l'attaquant.

### Décisions de l'auteur (24/11/2026) et corrections

1. **Toutes les formes attestées d'un lieu mènent au même lieu, sans en préférer aucune.** Le nom choisi par une
   rédaction dépend de sa source et de son orientation : « Днепропетровск », « Артёмовск », « Луганщина »,
   « ЛНР » ou « Луганская область ». Ce choix ne doit jamais changer la mesure.

   Remarque de l'auteur : ce choix des mots pourrait devenir un jour un signal de l'état relationnel entre deux pays
   (la Chine et Taïwan, le Pakistan et le Cachemire indien). Les articles sont conservés, et la forme rencontrée peut
   donc être relue à partir des articles d'une histoire. Aucun calcul n'en dépend sans un protocole fixé à l'avance.
2. **Sources versionnées** (`tools/`, relevé de Wikidata du 24/11/2026) :
   - les 110 divisions de premier niveau de la Russie et de l'Ukraine (code ISO 3166-2), avec leurs libellés et alias
     russes ;
   - trois entités sans code ISO (ДНР, ЛНР, « Республика Крым »), rattachées au code de l'oblast qu'elles
     revendiquent ;
   - 7 083 localités de 10 000 habitants ou plus, rattachées à leur division par P131 ;
   - 3 740 villes de plus de 100 000 habitants hors de Russie et d'Ukraine, pour écarter les homonymes étrangers.

   La table russe passe de 1 188 à 8 820 clés. Chaque nom est indexé à tous ses cas : le russe décline aussi les noms
   de lieux, et « Кривой Рог » en tête de phrase n'a pas la même forme de base que « по Кривому Рогу ».
3. **Territoires disputés.** La Russie n'en a pas la possession de droit, et l'Ukraine n'a plus la possession de fait
   d'une grande part : ils sont rattachés à leur lieu de théâtre, jamais à un pays.
   - Donetsk et Louhansk (oblasts, ДНР, ЛНР) → Donbass ;
   - Zaporijjia → Zaporijia ;
   - Crimée et Sébastopol → Crimea ;
   - l'oblast de Kharkiv → Kharkiv ;
   - Kherson → **Kherson**, nouveau lieu de théâtre de la guerre d'Ukraine, dans toutes les langues. L'auteur souligne
     sa situation : si la ligne de front y cède, la remontée vers Kyiv se fait presque entièrement en plaine. C'est un
     point chaud majeur à venir.

   Les autres divisions sont rattachées à leur pays. Pour Melitopol, Soumy et Krementchouk, que Wikidata rattache à
   deux divisions, la division du rattachement sans date de fin a été vérifiée.
4. **Homonymes.**
   - « Днепр » seul est écarté, parce que c'est aussi le fleuve. « Днепропетровск » et « Днепропетровская область »
     restent.
   - Un nom de personne ou un adjectif au moins aussi probable que le lieu est écarté (« Владимир », « Гусев »,
     « Советский »). Le lieu est gardé quand il est plus probable que la personne (« Ростов », « Киров »).
   - Un lieu qui est aussi un nom commun (« Орёл », « Изюм », « Свобода ») ne compte qu'après une préposition de lieu
     (« по Орлу », « под Изюмом »).
   - Un lieu moins peuplé qu'une ville étrangère du même nom n'est pas retenu. Exemple : « Нью-Йорк », village de
     l'oblast de Donetsk, envoyait New York au Donbass.
   - Une forme déclinée qui est un autre mot n'est pas une clé : « Сталина » venait de « Сталино », l'ancien nom de
     Donetsk, et « Мы » d'un nom décliné.
   - Le nom actuel d'un lieu l'emporte sur l'ancien nom ou la forme déclinée du nom d'un autre : « Самара » est la
     ville, et non le génitif de « Самар » ; « Новороссийск » est le port, et non l'ancien nom de Dnipro.
   - Un nom porté par plusieurs lieux désigne celui dont un autre lieu de l'article partage la division ; à défaut, le
     plus peuplé (décision de l'auteur : un décompte cohérent dans son camp). « Константиновка » est celle du Donbass
     (73 000 habitants), et non celle de l'oblast de Zaporijjia (12 000) ; la règle s'applique à 18 noms.
5. **Ce qui n'est pas une localité :**
   - un nom suivi d'un mot de district ou de voie : « в Петровском районе Донецка » situait l'article en Russie, par
     Petrovsk (région de Saratov) ;
   - un nom entre guillemets, qui désigne une unité, un navire ou une figure (« «Азов» », « «Москва» », « 'Ялта 2.0' »),
     sauf après un nom de lieu (« в порт "Одесса" »).

   Une localité ou un oblast est une cible, jamais un acteur armé : « Белгород атаковали дроны » situe en Russie.

**Résultat** : huitième mesure, 24 038 articles russes sur 30 jours, code déployé (#234) contre la branche.

| | Avant | Après |
|---|---|---|
| Conflits situés | 1 732 | 1 973 |
| Histoires situées | 3 097 | 3 338 |
| Histoires perdues | — | 0 |

- **241 histoires nouvelles**, presque toutes des frappes réelles restées jusqu'ici sans lieu :
  - en Russie : Volgograd, Saratov, Riazan, Voronej, Samara, Tatarstan, Ленобласть, Tioumen, Belgorod, Briansk,
    Kouban ;
  - en Ukraine et sur le front : Горловка, Melitopol, Dymer, Pavlohrad.
- **204 changements de lieu**, dont :
  - Ukraine → Donbass : 42 ;
  - Ukraine → Russie : 40 (frappes ukrainiennes sur le sol russe, auparavant situées chez l'attaquant) ;
  - Ukraine → Kherson : 20.

Les deux dernières corrections (« порт "Одесса" », « 'Ялта 2.0' ») viennent de cette huitième mesure. Elles sont testées
sur ces titres réels, mais n'ont pas été remesurées sur le serveur.

Tests : `test_russian.py` compte 73 tests. Les tests nouveaux échouent sur la version précédente.

### Défauts relevés en chemin, non corrigés

- **Villages de moins de 10 000 habitants absents.** « Сосновый Бор », village de l'oblast de Kharkiv, est donc lu
  comme la ville de l'oblast de Leningrad.
- **Personnes plus rares que la ville du même nom.** « Курчатов » (le physicien, la ville de la centrale de Koursk)
  et « Пласт » (l'organisation scoute ukrainienne, une ville de l'Oural) gardent la lecture de la ville.
- **« Донецкой » seul** (« Донецкой и Луганской… ») reste homonyme d'un adjectif de lieu de la région de Rostov.

### Entrée du Trade-Bot

Changement d'entrée des deux moteurs, de la même façon (histoires de l'Oracle, graphe d'OMEGA), y compris le nouveau
lieu de Kherson dans toutes les langues. Bascule datée dans la table (déploiement de la #235, 24/11/2026 14:29:26 CET).

## Addendum du 26/11/2026 (118) — Qui parle au nom de qui, qui frappe : le lieu de l'action dans toutes les langues

### Constat

Après le déploiement de la #235, la commande de production du 26/11/2026 a relevé 15 histoires nourries par des articles
russes. Deux d'entre elles étaient des fourre-tout : « Conflit en Russie » (70 articles) et « Ukraine » (36). Des
articles y étaient mal situés :
- des frappes en Ukraine, situées en Russie par « Министерство обороны России сообщило » ;
- « Посол России в Южной Корее… санкции против КНДР », situé en Russie ;
- « Зеленский подтвердил… атаку на судно Sparta II », situé en Ukraine par « Президент Украины ».

Ces histoires contenaient aussi deux conflits sans acte :
- une mort sans attaque (« Ветеран ВСУ погиб… после пожара при зарядке протеза ») ;
- une menace (« предупредили компании… о риске атак »).

Le défaut de l'attaquant corrigé en russe par l'addendum 116 existait aussi en anglais et en français : « Russian
strikes on Kherson » était situé en Russie jusqu'à la #235.

### Décisions de l'auteur (26/11/2026) et corrections

1. **Le pays d'une institution ou d'un responsable n'est pas le lieu d'un conflit**, même quand il est le seul lieu de
   l'article. Sont visés le ministère, l'ambassadeur, le président, le gouvernement, les autorités et l'homologue
   (« Министерство обороны России », « посол России », « российский МИД », « Russia's defence ministry », « the president
   of Ukraine », « le ministère russe de la Défense », « his Russian counterpart »).

   Remarque de l'auteur, sur le choix de la règle stricte : sans elle, on traiterait de manière égale toutes les
   informations, sans dépouillement.

   La règle ne vaut que pour les conflits (`event_detector_tasks.INSTITUTION_TYPES`). Ailleurs, la mesure du 27/11/2026
   l'a montrée fausse :
   - dans une sanction, l'institution est la cible (« US imposes sanctions on Rwandan defense ministry… eastern Congo »
     passait au Congo) ;
   - dans une crise diplomatique, son pays est une partie (« Президент Армении отозвал послов » perdait son lieu) ;
   - dans la vie politique, il est le lieu : « Midterms : le président américain… frappes… iraniennes » passait en Iran,
     alors que « Iran's president resigns » doit rester en Iran.
2. **Une mort ne suffit pas** (russe). « погибнуть », « убить » ou « ранить », avec un acteur armé, exigent aussi un mot
   d'attaque. Le mot d'attaque comprend les termes faibles, les débris, l'artillerie, les drones et les verbes
   d'attaque. Une première version, réduite aux termes faibles, perdait des frappes réelles (« погиб… при падении
   обломков БПЛА », « сбито 104 беспилотника »).
3. **Une menace n'est pas un acte** (russe, anglais, français) : « риск атак », « угроза удара » à tous les cas,
   « threat of attack », « menace de frappes ». Remarque de l'auteur : la menace est un signal faible d'une évolution
   possible, mais pas un acte ; elle reste, pour le meilleur et surtout pour le pire, un ressort du champ diplomatique.
4. **L'attaquant ou la nationalité d'un acteur armé ne situe pas l'article** en anglais et en français, comme en russe.
   - Le gentilé précède le mot en anglais (« Russian strikes », « Israeli air strikes ») et le suit en français
     (« frappes russes », « l'armée israélienne »).
   - Un nom de pays avant ou après un acteur armé est traité de même (« El Salvador's troops », « les troupes du
     Salvador »).
   - Un navire de guerre est un acteur armé (« Russian warship », « российский корвет »).
5. **`countries_in` garde tous les pays nommés, acteurs compris.** Ces règles ne valent que pour le lieu de l'action
   (`locate`). `countries_in` sert à la revue des guerres (critère des puissances nucléaires) et au graphe d'OMEGA.
   Défaut de l'addendum 116, corrigé : la règle russe de l'attaquant s'y appliquait aussi.

**Mesures** : 198 051 articles sur 30 jours, code déployé (#235) contre la branche. La seconde mesure (commit `4185edd`)
inclut la limite de la règle des institutions à la vie politique.

| Langue | Conflits | Histoires | Déplacés | Perdus |
|---|---|---|---|---|
| Anglais | 4 807 → 4 693 | 10 369 → 10 241 | 223 | 128 |
| Français | 952 → 949 | 3 768 → 3 765 | 17 | 3 |
| Russe | 1 944 → 1 912 | 3 167 → 3 128 | 54 | 39 |

- **Déplacements justes** : Dnipro, Bint Jbeil, la corvette de Benghazi, les soldats salvadoriens en Haïti, le missile
  russe en Pologne, l'hélicoptère italien en Bosnie.
- **Articles perdus** : une large part était fausse avant, située chez l'attaquant. C'est le cas des frappes sur
  Briansk, Belgorod, Iaroslavl, Soumy et Hébron, absentes faute de ville connue dans la table anglaise.

La version finale ne compte que les conflits dans la règle des institutions, et ajoute le nom de pays devant un acteur
armé ainsi que l'homologue. Elle n'a pas été remesurée : c'est une restriction de la règle, testée sur les titres réels
de la mesure.

Tests : `test_russian.py`, 90 tests ; les tests nouveaux échouent sur la version précédente. Deux tests ont pris une
nouvelle valeur exacte :
- `test_world_demonyms.py` : « Les soldats tchadiens attaqués… », nationalité d'un acteur armé, ne situe plus rien ;
- `test_place_homonyms.py`, inchangé : `countries_in` garde les acteurs.

### Défauts relevés en chemin, non corrigés

- **Le coût de la règle stricte dans les conflits intérieurs.** Ont perdu leur lieu : « Yemen government forces claim
  new advances », la fusillade de Cracovie commentée par le Premier ministre polonais, « Eight killed in Colombian air
  strike… the Colombian president says ». Le registre des lieux vivant en rendra une part, avec les villes (Cracovie,
  Sanaa, Hébron). Les pertes seront remesurées après lui.
- **Les victimes nommées par leur nationalité** (« Salvadoran aviation technicians », « Somali soldiers killed »)
  situent encore, ou ne situent plus, selon qu'elles sont des acteurs armés ou non.
- **Le nom d'un média dans le titre** situe un article (« … - NDTV », « … - The Times of India » → Inde ; « France 24 » →
  France).
- **Le pays au génitif après un mot d'attaque** (« удары Украины по российской территории ») reste pris pour le lieu.

### Entrée du Trade-Bot

Les entrées des deux moteurs changent de la même façon (histoires de l'Oracle, graphe d'OMEGA). Bascule datée dans la
table (déploiement de la #236, 27/11/2026 13:37:28 CET).

## Addendum du 28/11/2026 (119) — Le registre mondial des lieux (phase 1)

### Constat

Hors du russe, le détecteur ne connaissait que les tables écrites d'`omega_zones` : les pays, les gentilés, une centaine
de villes et les lieux des théâtres. Une frappe sur Belgorod, Kramatorsk ou Benghazi, une fusillade à Cracovie ou une
manifestation à Rennes ne formaient aucune histoire, ou prenaient le lieu d'un autre mot de l'article. L'auteur a relevé
le 27/11/2026 qu'un système dynamique ne peut pas dépendre d'une table statique ne contenant que ce qu'on y a placé.

La commande de production du 27/11/2026 a aussi relevé :
- un média en fin de titre qui situait l'article (« … - The Times of India » → Inde) ;
- « What is known about FSB foiling terrorist attack », lu comme un conflit.

### Décisions de l'auteur (27-28/11/2026) et corrections

1. **Le registre est construit à partir de GeoNames** (licence CC BY 4.0), avec les localités de **15 000 habitants ou
   plus** et les divisions de premier niveau, pour le monde entier.
2. **La règle d'entrée est automatique**, sans relecture préalable, parce que le site entre en veille vers la
   mi-décembre. Une relecture totale aura lieu à la réactivation, avec le recul et les données archivées.
3. **Construction.** Le générateur est `tools/build_world_places.py` ; ses sources sont versionnées dans
   `tools/world_places/` et `tools/dictionaries/`, et il produit `Flask/lib/world_places.json.gz`, une sortie
   reproductible de 630 Ko.
   - Toutes les graphies latines attestées sont retenues, anciens noms compris. La presse russe en anglais écrit
     « Kharkov » et « Lugansk », que GeoNames n'étiquette pas comme anglais.
   - Les territoires disputés vont à leur lieu de théâtre, comme dans la table russe (Donbass, Zaporijia, Kherson,
     Crimea, Kharkiv), ainsi que Gaza et West Bank.
   - Un nom des tables écrites garde leur sens.
   - Le registre ne sert qu'au lieu de l'action (`locate`). `countries_in` ne change pas.
4. **Homonymes de mots, de personnes et de choses.** Ces règles sont tirées de quatre mesures sur 30 jours :

   | Cas | Règle | Exemples |
   |---|---|---|
   | Sens le plus connu | Écarté si l'élément Wikidata le plus connu qui porte le nom n'a pas de coordonnées et l'est plus que le lieu, ou si la personne la plus connue qui le porte l'est plus | Hamas (Hamm), Iskander, Vulcan, MAGA (Cameroun), Toyota, Obama, Mandela, Jackson |
   | Mot courant anglais (Hunspell, SCOWL) ou nom de moins de quatre lettres | Écarté, sauf si le nom lui-même désigne un lieu notable (50 articles Wikipédia) ; alors compté en milieu de phrase seulement, hors titre à majuscules et hors suite d'un autre nom propre | Hamburg, Manila, Qom comptent ; Nice, Union, « Les » (Lezhë) non |
   | Mot courant français, nom de personne porté par 50 personnes, marque connue | Compté après une préposition de lieu seulement | « à Nancy », « in Florence » |
   | Nom fait de mots courants | Compté hors titre à majuscules ; écarté si ce n'est qu'un ancien nom, ou si un lieu deux fois plus connu le porte hors du registre | Cape Town compte ; « White House » (Casablanca), « Long Island » (Bahamas) non |
   | Écriture | Chaque mot à majuscule ; pas un sigle de cinq lettres au plus ; pas suivi ni précédé d'un autre nom propre (un pays des tables écrites n'en est pas un) ; pas lié par un trait d'union à un nom qui n'est pas un lieu | « David Lisnard », « Nelson Mandela Bay », « Grande-Bretagne », « Porto-Vecchio » ; « Russia's St. Petersburg » compte |
   | Continents | Écartés | « Africa » (gouvernorat tunisien) |

   La Maison-Blanche rejoint les noms des tables écrites qui ne désignent aucun lieu.
5. **Homonymes de lieux** (décision de l'auteur du 28/11/2026 : « 2/3 plus »). Un nom que portent des lieux de pays
   différents désigne celui qu'un autre lieu de l'article confirme. À défaut, il désigne le plus peuplé, s'il l'est au
   moins 1,67 fois plus que le suivant et s'il est au moins aussi connu.
   - La garde de notoriété est mon ajout, validé : la population ne dit pas de quel lieu parle la presse. Valencia du
     Venezuela compte 1,62 million d'habitants et 72 articles, Valencia d'Espagne 824 000 et 138.
   - La notoriété est celle de l'élément Wikidata du lieu, relevée par son identifiant GeoNames (29 418 lieux sur
     35 238). Une notoriété inconnue ne compte pas contre le lieu (Florence).
   - Un lieu suivi de « in » et d'un lieu d'un autre pays est un homonyme trop petit pour le registre (« Sosnovy Bor in
     the Kharkov Region »).
6. **Le nom du média en fin de titre est retiré** : dernier segment après « - » ou « | », de six mots au plus, tous à
   majuscule.
7. **« foils » et « foiling » sont des projets d'attaque.** « thwarts » ne l'est pas : « Bahrain thwarts drone
   attack » rapporte une attaque interceptée.
8. **Une guerre passée n'est pas un acte d'aujourd'hui** : les deux guerres mondiales, la Grande Guerre, la guerre
   froide, les guerres d'Algérie, d'Indochine, du Vietnam et de Corée. Sans cette règle, le registre situait en France
   les commémorations du 11-Novembre.
   - Remarque de l'auteur (28/11/2026) : les guerres passées restent des variables du postulat de base quand on cherche
     à définir, cataloguer et prévoir le champ des possibles. Dempster-Shafer sert aussi à définir les possibilités qui
     dépassent le cadre logique des connaissances validées : on réduit le champ des impossibilités, pas celui des
     possibles.
   - La règle ne retire donc rien du champ des possibles. Elle évite seulement de compter comme un acte, avec sa masse
     de croyance, un fait qui n'a pas lieu. Les articles restent dans la base et dans l'archive.
   - Piste notée : un signal « référence historique » (analogies, précédents).

**Mesures** : 30 jours d'articles, code déployé (#236) contre la branche, en quatre passes. Chaque passe corrige les
défauts relevés dans la précédente. Dernière passe (119d) sur 192 690 articles, commit `fd52b3e` :

| Type | Ancien → nouveau | Gagnés | Perdus | Déplacés |
|---|---|---|---|---|
| Conflits | 7 430 → 7 481 | 157 | 106 | 225 |
| Élections | 5 144 → 5 413 | 269 | 0 | 108 |
| Troubles sociaux | 3 055 → 3 473 | 418 | 0 | 85 |
| Chocs de marché | 745 → 868 | 123 | 0 | 15 |
| Sanctions | 897 → 906 | 9 | 0 | 17 |
| Crises politiques | 602 → 610 | 8 | 0 | 17 |
| Énergie | 16 → 18 | 2 | 0 | 2 |
| Crises diplomatiques | 49 → 49 | 0 | 0 | 1 |

- **Gains justes** :
  - Belgorod, Briansk, Krasnodar, Novorossiysk, Ryazan, Saint-Pétersbourg ;
  - les gares routières de Donetsk, Gorlovka, la centrale de Zaporijia, Soumy, Kharkiv ;
  - le Kordofan occidental, Abyei, Amman, Benghazi, Cracovie, le Balouchistan, Mindanao, Zahedan ;
  - les manifestations de Rennes et de Bretagne, Antalya ;
  - les élections municipales françaises et sud-africaines.
- **Perdus** : presque tous par la règle des guerres passées (11-Novembre, Seconde Guerre mondiale, guerre froide,
  guerre d'Algérie) ou par un complot déjoué.
- **Déplacés** : surtout par le retrait du média en fin de titre (« … - The Times of India » : Inde → États-Unis, 36),
  par Kherson et Oleshky, et par Benghazi.
- **Coût** : 7 % de temps de calcul en plus (951 → 1 017 s) et 23 Mo de mémoire par processus (246 → 269 Mo).

Correction faite après la 119d, testée sur le titre réel et non remesurée : « Porto-Vecchio » (Portugal).

Essais écartés et défauts que j'ai moi-même introduits, puis corrigés :
- wordfreq ne sépare pas les mots courants des villes (« split » et « chicago » ont des fréquences voisines) ;
- la règle de la table russe, nom avant alias, donnait « Vienne » à l'Isère ;
- le filtre des mots courants anglais faisait perdre Hamburg, Manila et Cape Town ;
- la tolérance des noms courts prenait la notoriété de la ville (« Les », « As ») ;
- ma première notoriété venait du nom partagé, si bien que toutes les Valencia avaient le même score ;
- appliquée à tous les noms, la règle du lieu masqué faisait perdre Port-au-Prince et Las Palmas : la notoriété par
  identifiant GeoNames est bruitée (Shenzhen : 1 article). Elle est limitée aux noms faits de mots courants, avec une
  notoriété crédible ;
- le possessif d'un pays faisait écarter le lieu qui suit (« Russia's St. Petersburg ») ;
- « thwarts » faisait perdre des attaques interceptées.

Tests : `test_world_places.py`, 70 tests ; 32 échouent sur la version déployée, les autres sont des garde-fous. Ces
tests lisent le registre réel généré à partir de GeoNames, pas les articles du serveur : seule la mesure 119d les
représente. `test_world_demonyms.py`, `test_place_homonyms.py` et `test_russian.py` restent inchangés.

### Défauts relevés en chemin, non corrigés

- **Faux conflits de la détection, rendus visibles par le registre.** Sans lieu, ils restaient invisibles ; situés, ils
  forment des histoires : le MMA et les « combats » en Bretagne, du breton (« Kreiz war gan ») lu comme le mot anglais
  « war », le football américain (« offensive lineman »), les bonbons d'Halloween, les films de guerre.
- **Un petit lieu masqué par un homonyme plus grand du registre** : Williamstown (Australie) est lu comme la ville
  américaine.
- **Dans un titre à majuscules**, un nom de personne ne se distingue pas d'un lieu (« UPDF Commander Muhanga » →
  Rwanda).
- **Pertes par prudence** : « Obama said » (la ville japonaise), Köln (on écrit Cologne), Columbus, Hamilton, Łódź (le
  « ł » disparaît à la normalisation, défaut existant), Hodeidah (GeoNames n'a que « Hodeida »), Ibb, Uyo.
- **La table russe n'est pas étendue au monde** à 15 000 habitants. Les noms cyrilliques de GeoNames sont extraits dans
  les sources, pour la phase 2.
- **`countries_named` reconstruit l'index des pays à chaque appel** : 7 ms par appel. Le registre mémorise ses
  réponses ; les autres appelants paient toujours ce coût.

### Entrée du Trade-Bot

Les entrées des deux moteurs changent de la même façon (histoires de l'Oracle, graphe d'OMEGA). Bascule datée dans la
table (déploiement de la #237, 28/11/2026 04:04:52 CET).

## Addendum du 28/11/2026 (120) — Trade-Bot : cours des positions, CSI300, SFRX

### Constat

Audit des fichiers d'audit et de décisions du Trade-Bot (exportés le 28/11/2026 : 4 566 lignes d'audit, 6 445
décisions, du 31/08 au 28/11) et contrôles en lecture seule sur le serveur.

1. **Les stops ont été gérés sur la clôture de la veille, juste après une ouverture.** Un ordre décidé marché fermé
   s'exécute au cours d'ouverture de la séance suivante, lu dans l'archive. La gestion des positions lit le cache des
   cours, qui peut encore servir la clôture précédente. Celle-ci passe pour fraîche (`quotes.MISSING_SESSIONS_MAX = 1`,
   et le samedi n'est pas une séance).
   - **NVDA (v2, 23/11) :** la vente a été ouverte à 167,04 $, stop à 180,51 $. Une minute après, sur la clôture du
     vendredi (125,53 $), elle « gagnait » 41 $ (plus de 1 R) : le stop suiveur est descendu à 139,00177 $, valeur relevée
     en base. Le cours réel (169,21 $) l'a franchi une heure plus tard. La position a été fermée en « trailing_stop »,
     avec 1,3 % de perte, au lieu d'être tenue avec son stop à 8 %.
   - **AMAT (v1, 05/11) :** la vente a été ouverte à 347,595 $, puis fermée 1,4 seconde plus tard en « stop_loss » à
     369,40 $, la clôture précédente : une fausse perte de 6,3 %.
   - Ce sont les deux seuls cas parmi les positions fermées moins de 3 heures après leur ouverture. Les deux autres
     (ETH, WHEAT, début octobre) sont des retournements de signal antérieurs au lissage des convictions (v2.2), et ne
     se sont pas reproduits.
2. **Le CSI300 n'a jamais eu de prix** (17 décisions sur 17) : aucune n'a pu être évaluée ni exécutée.
   - Les deux clés yFinance que lit le Trade-Bot (`000300.SS`) sont absentes du cache. Shanghai (`000001.SS`) y a ses
     cours.
   - Le module économique a ce cours : le relevé AkShare des indices principaux (`flux:prices:ak:main_indices`, toutes
     les 3 h) donnait 4 063,06, ouverture comprise.
   - Le champ « date » de ce relevé est le jour où il est pris (un samedi pour la séance du vendredi), pas la séance.
3. **SFRX** (Seafarer Exploration, une société de chasse aux épaves) cote 0,0026 $, sans échange depuis le 25/11. Il
   est entré dans l'univers du Trade-Bot le 24/10 par une recherche validée. À ce niveau de cours, chaque évaluation ne
   mesure que l'échelon de cotation (0,0001 $ = 4 %).
4. **Inventaire des cours** (serveur, 28/11) : 104 actifs sur 106 ont un cours frais ; seuls le CSI300 et SFRX sont en
   défaut. Le reste du système range d'autres cours (Alpha Vantage, yFinance groupé, contrats à terme d'AkShare), qui
   pourraient servir de secours ; aucun actif n'en a besoin.

### Décisions de l'auteur (28/11/2026) et corrections

1. **Une position ouverte n'est gérée qu'avec un cours de sa séance d'ouverture ou d'une séance suivante**, dans les
   deux moteurs, de la même façon (`tradebot_tasks.position_price`, `quote_predates_position`).
   - La séance du cours se compare à celle de l'ouverture, sur la place de l'actif (`market_hours`).
   - Si la place ou la séance sont inconnues, c'est l'heure du relevé qui se compare à celle de l'ouverture.
   - Un cours antérieur ne déplace ni ne déclenche le stop : la position attend le cours suivant.
   - Les sorties du v1 sont regroupées dans `close_v1_positions`.
2. **Le CSI300 est lu dans le relevé AkShare du module économique**, après les clés yFinance et avant le dernier cours
   connu.
   - Cela vaut pour tout ticker au code AkShare (`sh`, `sz`).
   - La séance se déduit de l'heure du relevé sur le calendrier de Shanghai (`market_hours.last_session_date`) ; les
     jours fériés chinois ne sont pas tabulés, comme ailleurs.
   - Un ordre différé s'exécute au cours d'ouverture de ce relevé (`pending_orders.open_from_akshare`), mais seulement
     si le relevé est de la séance visée.
3. **SFRX sort de l'univers du Trade-Bot et reste suivi par l'Investo-Meter.** Remarque de l'auteur : la société
   préparerait une évolution vers la prospection sous-marine de minerais.
   - `ticker_registry.reject_candidate` peut désormais écarter une recherche déjà validée : la validation est
     révoquée et le ticker reprend sa source d'origine.
   - Le retrait se fait par une commande sur le serveur, après le déploiement, et il est journalisé (registry /
     REJECT).

**Effets attendus** : les positions ouvertes après un écart d'ouverture ne seront plus fermées à tort. Le CSI300 sera
évalué et pourra être exécuté. SFRX ne nourrira plus les mesures du v1. Je ne l'ai pas mesuré : le premier écart
d'ouverture et les premières décisions sur le CSI300 le diront.

Tests : `test_position_prices.py`, 12 tests ; 11 échouent sur l'ancien code.
- Le test du v2 rejoue le cas de NVDA : l'ancien code donne un stop suiveur à 139,001775, la valeur relevée en base.
- Les doublures (Redis, base, carnet) prouvent la logique, pas les cours du serveur. La commande d'inventaire des cours
  de l'audit les contrôle.

### Défauts relevés en chemin, non corrigés

- **Le registre dynamique perd la mention `source: akshare`** de la table statique (l'inventaire affiche
  `source=yfinance` pour le CSI300). La correction ne s'appuie pas sur cette mention, mais sur le code du ticker.
- **Deux décisions restées « needs_llm »** sans réponse (GLEN.L le 19/11, NTR le 23/11 ; des WATCH, sans effet sur le
  portefeuille).
- **Le VIX est traité comme un actif** par les deux moteurs. L'indice ne se négocie pas directement : son résultat
  (−23 % sur stop en v2, le 27/11) ne représente aucun instrument réel.
- **Le relevé AkShare a jusqu'à 3 h d'âge en séance** : une exécution immédiate en séance pourrait se faire à un cours
  intrajournalier ancien. Le cas est rare, puisque le Trade-Bot décide surtout hors des heures de Shanghai, où l'ordre
  attend l'ouverture.

### Entrée du Trade-Bot

Les entrées des deux moteurs changent de la même façon : cours de gestion des positions, cours du CSI300, univers du
bot. Bascule datée dans la table (déploiement de la #238, 28/11/2026 08:22:58 CET), comme le retrait de SFRX
(28/11/2026 08:26:42 CET).

## Addendum du 28/11/2026 (121) — Registre des tickers : catalogues SEC et Yahoo de la recherche

**Constat de l'auteur** : Anthropic (ANT, ISIN US03703U1079) est introuvable dans la recherche de tickers. Aucune
valeur introduite en bourse après la constitution de la liste ne l'est.

**Cause** : la recherche de l'Investo-Meter et de l'Explorateur de tickers lit le fichier `company_tickers.json` de la
SEC, déposé une fois à la main dans `FINANCES/` (hors du dépôt).
- Rien ne le mettait à jour, et chaque processus le gardait en mémoire jusqu'à son redémarrage.
- Le catalogue est aussi la porte des recherches vers le Trade-Bot : une inscription n'est une recherche
  (`investo_search`, quarantaine puis validation) que si son ticker y figure (arbitrage du 15/10/2026). Hors
  catalogue, l'inscription d'un visiteur est `visitor`, que le bot n'évalue pas.
- Une valeur nouvelle ne pouvait donc être ni trouvée, ni inscrite comme recherche, ni devenir candidate.

**Essais du 28/11/2026, depuis l'environnement de développement** :
- La SEC répond 403 « Request Rate Threshold Exceeded » à un client qui ne déclare pas son auteur. Je n'ai pas lu son
  fichier, donc pas vérifié qu'ANT y figure déjà.
- La recherche publique de Yahoo trouve `ANT` (« Anthropic, PBC », Nasdaq Global Select), par le nom et par l'ISIN.

**Relevé du serveur (28/11/2026, avant déploiement)** :
- Le fichier date du 29/08/2026 et contient 10 391 tickers, sans ANT.
- Le dossier `FINANCES/` appartient à root, sous lequel tourne Celery : la tâche quotidienne peut l'écrire.
- yfinance 1.2.0, où `yf.Search` existe, alors que `requirements.txt` et la CI fixent 0.2.40.

**Correction** :
1. **Téléchargement quotidien** : `ticker_catalogue.refresh_catalogue`, tâche `refresh_sec_catalogue`, 05:23 heure
   de Paris.
   - Le User-Agent que la SEC exige est déclaré par `SEC_USER_AGENT` dans le `.env` du serveur (nom et adresse de
     contact, au choix de l'auteur). Absent, aucun appel n'est fait et l'échec est consigné.
   - Les échecs déclarés sont : réseau, statut HTTP, fichier illisible ou sans ticker, et fichier qui perd plus d'un
     dixième des tickers en place (téléchargement tronqué, seuil de prudence). Dans ces cas, le catalogue en place est
     gardé et la raison est consignée dans `FINANCES/company_tickers.meta.json` (dernière tentative).
   - Un succès consigne la date, le nombre de tickers, les tickers nouveaux et le nombre de retirés.
2. **Relecture sans redémarrage** : chaque processus relit le fichier quand il change (inode, date en nanosecondes,
   taille). Les processus web voient donc la mise à jour du worker.
3. **Catalogue daté** : la réponse de `/economic/api/tickers/search` porte `catalogue` (source, nombre, date du
   dernier téléchargement réussi, date du fichier, dernière tentative), et l'Explorateur l'affiche. Un fichier déposé à
   la main n'a pas de date de téléchargement : elle est publiée absente (`None`), avec la date du fichier sous ce nom.

**Décision de l'auteur (28/11/2026)** : la recherche de Yahoo élargit l'univers des candidatures.

4. **Seconde source, Yahoo** (`yahoo_search`, `yf.Search` comme la recherche de la page Marchés) : la recherche
   l'interroge quand le catalogue de la SEC n'a pas le ticker exact demandé.
   - Résultats dans l'ordre de pertinence de Yahoo ; un ticker des deux sources garde sa fiche SEC.
   - Exclus, comme sur la page Marchés : options, contrats à terme, devises, cryptomonnaies, bons de souscription.
     Exclus aussi : les résultats sans type (jamais supposés « EQUITY ») et ceux hors de Yahoo Finance.
   - Réponses gardées 6 h par requête, et 30 jours par ticker vu, pour vérifier une inscription sans nouvel appel.
   - Budget du jour propre (`yahoo_search`, 500 appels), distinct de celui de yFinance : des recherches ne prennent
     jamais les appels de la collecte des cours. Plafond de 120 recherches par heure et par adresse, hors
     super-administrateur.
   - Un échec (quota, réseau, `yf.Search` absent) est déclaré dans la réponse (`yahoo`) ; les résultats de la SEC
     restent seuls.
5. **Candidature** : un ticker trouvé par Yahoo devient une recherche (`investo_search`, quarantaine puis validation)
   seulement si sa place est au calendrier du Trade-Bot (`market_hours.market_of`).
   - Ailleurs (Vienne, Toronto, São Paulo…), `decision_window` répond « session_inconnue » : marché tenu pour ouvert,
     exécution tout de suite au dernier cours lu. Une telle valeur est inscrite en `visitor` (suivie par
     l'Investo-Meter), et la réponse en donne la raison (`not_candidate`).
   - Le registre note le catalogue de la trouvaille (`catalogue` : SEC ou Yahoo).
   - Une inscription qu'on ne peut pas vérifier auprès de Yahoo est refusée (503) au lieu d'être rangée en `visitor`,
     définitivement. Le super-administrateur garde l'inscription directe (`manual`).

**Effet attendu** : une valeur introduite en bourse est trouvable dès que Yahoo la connaît (ANT l'est aujourd'hui), et
par le catalogue de la SEC le lendemain de son entrée dans son fichier. Le délai de la SEC n'est pas mesuré ici.

Tests :
- `test_ticker_catalogue.py`, 11 tests, qui échouent tous sur l'ancien code. Le test central remplace le fichier après
  son chargement : l'ancien code ne trouve pas ANT (`IndexError` sur une liste vide).
- `test_yahoo_search.py`, 14 tests ; 13 échouent sur l'ancien code. Sur l'ancien code, la recherche « anthropic »
  rend une liste vide, et l'inscription d'ANT donne `visitor`. Le quatorzième vérifie qu'un ticker des deux sources
  garde sa fiche SEC, comme avant.
- Deux tests existants des routes (`test_routes.py`) inscrivent des tickers inconnus du catalogue. Ils reçoivent la
  doublure « inconnu de Yahoo aussi » : sans elle, la vérification Yahoo, impossible dans la CI (yfinance 0.2.40),
  refusait l'inscription (503). Leurs assertions sont inchangées.
- La SEC et yfinance y sont des doublures : les tests prouvent la logique, pas les réponses réelles.
- Contrôle sur le serveur : commande de l'addendum (`refresh_catalogue()`, `get_ticker_info('ANT')`,
  `yahoo_search.search('Anthropic')`), avec `SEC_USER_AGENT` déclaré.

### Défauts relevés en chemin, non corrigés

- **Écart de version de yfinance** : `requirements.txt` et la CI fixent 0.2.40, le serveur fait tourner 1.2.0. Les
  tests ne vérifient donc pas la version qui sert. En 0.2.40, `yf.Search` n'existe pas ; la recherche de la page
  Marchés et la seconde source s'appuient sur la version du serveur. Chantier remis à plus tard (décision de l'auteur
  du 28/11/2026) : aligner les dépendances déclarées sur la production, puis vérifier la recherche de la page Marchés.
- **Le calendrier du Trade-Bot ne connaît pas Toronto, Vienne, São Paulo, Singapour, Johannesburg**, entre autres
  places : leurs valeurs ne peuvent pas être candidates. L'ajout d'une place se fait dans `market_hours`, avec ses
  heures et son fuseau.
- **Une inscription directe du super-administrateur (`manual`) sur une place hors calendrier** entre dans l'univers
  du bot avec ce même défaut d'exécution immédiate. C'était déjà le cas avant cet addendum.

### Relevé du 29/11/2026 (12:18 CET), après le déploiement

Commande de l'addendum, lancée par l'auteur :
- **Catalogue SEC** : téléchargé, 10 400 tickers. **ANT y est** (« Anthropic, PBC », CIK 2130357) : la SEC porte déjà
  la valeur.
- **Yahoo** répond (`yf.Search`, yfinance 1.2.0) : ANT (NASDAQ) est candidat. Quatre fonds à levier sur Anthropic
  (ANUU, ANDD, ANTD, ANTO, cotés aux États-Unis) le sont aussi ; leur validation reste une décision de l'auteur.
- **Anomalie** : la mise à jour annonce « 0 nouveau, 0 retiré », alors que l'ancien fichier (29/08, 10 391 tickers)
  n'avait pas ANT.
- **Diagnostic (journaux du serveur)** : la première mise à jour est celle de la tâche quotidienne, le 29/11 à 05:23
  (« 10400 tickers, 0 nouveaux, 0 retirés »). La mise à jour manuelle de 12:18 se comparait à elle : son 0/0 est exact.
  Celui de 05:23 est faux : ANT entrait. Le catalogue en place n'a donc pas été comparé, et aucun avertissement de
  lecture n'est journalisé.
  - La cause exacte n'est pas établie. Fichier absent à 05:23, ou lecture vide sans erreur : l'ancien fichier est
    écrasé, et la sauvegarde du déploiement ne le contient pas (elle ne garde que les fichiers déployés ; `FINANCES/`
    est hors du dépôt, et le déploiement n'y touche pas).
  - Le défaut, lui, est établi en production : un « 0 nouveau » publié sans comparaison.

**Défauts de cet addendum, corrigés** (introduits par moi) :
- **Lecture stricte.** Une entrée sans nom (`title`) rendait tout le fichier illisible : le catalogue se vidait, alors
  que l'ancien code l'acceptait. Un nom absent reste désormais absent (`None`), sans effet sur le reste.
- **Faux zéros.** Sans catalogue lisible en place (absent, illisible), les changements étaient publiés « 0 nouveau,
  0 retiré », et la garde contre un fichier tronqué ne jouait pas, en silence. Ils sont désormais inconnus (`None`), et
  `uncompared` dit pourquoi.
- **Repli sur l'âge.** Dans `_akshare_quote`, `age_s` tombait sur `or 0` (un repli chiffré, même s'il ne jouait pas : la
  date du relevé est toujours lue).
- Trois tests dans `test_ticker_catalogue.py`, qui échouent sur le code déployé (`d45d931`) : catalogue à 0 ticker
  pour une entrée sans nom ; 0 au lieu de `None`, deux fois.

**Contrôle de l'addendum 120 (29/11, 11:18 UTC)** :
- CSI300 : coté par le relevé AkShare (4 063,06, séance du 27/11, relevé de 57 min, frais).
- Les trois positions ouvertes (DXY et BATT en v1, ASML en v2) reçoivent un cours de la séance du 27/11, postérieure ou
  égale à leur ouverture.
- SFRX ne fait plus partie de l'univers du bot.
  - Révocation le 28/11/2026 à 08:26:42 CET (journal du Trade-Bot : registry / REJECT, `revoked: true`), quatre
    minutes après le déploiement. Datée dans la table des bascules.
  - La commande, relancée le 29/11 à 12:18:38 CET, a écrit un second REJECT (`revoked: false`) et réécrit la date, l'auteur
    et la note du rejet dans la fiche du registre ; `validation_revoked_at` garde le 28/11.
  - Défaut corrigé : un second rejet ne réécrit plus rien (`already_rejected`), et la route du Trade-Bot n'écrit plus
    de second événement. Test `test_a_second_rejection_keeps_the_date_author_and_note_of_the_first` : sur l'ancien
    code, la date du 28/11 devient celle du 29/11.
- **L'ouverture du CSI300 lue pour le 27/11 est juste.** Le relevé AkShare donne : ouverture 3 909,08, plus bas
  3 883,80, plus haut 4 067,01, clôture 4 063,06, clôture de la veille 3 900,55, soit +4,17 %.
  - Une source indépendante le confirme, à la précision d'une lecture de graphique : le graphique de Zonebourse, transmis
    par l'auteur, montre l'indice autour de 3 905–3 912 pendant la séance, puis la hausse en fin de séance et la clôture
    à 4 063,064. La bougie de la page Marchés concorde aussi.
  - Le mouvement est réel, pas une erreur de relevé.
- L'heure du relevé AkShare (`timestamp`, heure locale du serveur sans fuseau) est lue en heure de Paris (`to_utc`) :
  l'âge publié (3 461 s pour un relevé de 11:21 CET lu à 12:18 CET) est exact.

Défaut relevé en chemin, non corrigé : `_get_price_quote` (cours yFinance, préexistant) publie `age_s` à 0 quand
l'horodatage du cache manque (`fresh['age_s'] or 0`).

### Entrée du Trade-Bot

Les entrées des moteurs ne changent pas au déploiement (#238, 28/11/2026 08:22:58 CET) : un ticker nouveau, de la SEC
ou de Yahoo, n'entre dans l'univers du bot qu'après sa quarantaine et la validation de l'auteur, et chaque validation
est datée par le registre. Les correctifs du relevé du 29/11 (#239, déployée le 29/11/2026 à 13:16:59 CET) ne changent
aucune entrée non plus (ligne « aucune » de la table).

## Addendum du 29/11/2026 (122) — Contrôle de production du registre des lieux ; territoires rattachés à leur État

### Contrôle de production de la #237 (registre mondial des lieux), 29/11/2026

Commande `commande_production_119.sh`, lancée par l'auteur environ 30 h après le déploiement :
- 307 signaux RSS, qui nourrissent 30 histoires ;
- articles en anglais (135), en russe (88), en français (82) ;
- le registre lit un nom dans 13 des articles montrés ;
- dans l'échantillon montré (4 articles par histoire), aucune lecture d'aujourd'hui ne diffère du lieu de l'histoire ;
- **aucun faux lieu n'est dû au registre**. « Sofia » (le club de football) est lu, mais ne change pas le lieu : France.

Faux signaux relevés, **qui ne viennent pas du registre** (à traiter, chantier suivant) :
- **« crash » anglais, terme fort du choc de marché.** Il capte les accidents : une chute de ski (Shiffrin), un accident de
  la route à Miami, un vol de sacs en Floride. Ces articles nourrissent l'histoire, validée, de la faillite d'United
  Fidelity Bank (« faillite bancaire aux États-Unis »).
  - Le validateur ne voit que les titres de la candidate. Une fois l'histoire validée, les articles suivants du même
    type et du même lieu s'y ajoutent sans contrôle.
- **« élection » sans précision.** Elle capte « l'élection de Miss Corse », qui nourrit l'histoire de la présidentielle
  française.
- **Le lieu de la parole situe encore** en anglais. « France and seven other countries call for Palestinian elections »
  est située en France.
- **Articles russes sur les tirs houthis contre l'Arabie saoudite** (Эр-Рияд, la province de l'Est) : situés au Yémen
  (« Houthis »). L'attaquant y situe l'article, et les noms russes du monde (Эр-Рияд) manquent : c'est l'extension
  mondiale russe de la phase 2 du registre.
- **Rubrique « EN DIRECT, guerre en Ukraine »** : une frappe ukrainienne dans les oblasts de Toula et de Rostov est située
  en Ukraine.
- **Commentaires politiques dans les histoires de conflit** : Dupont-Aignan et Philippot sur l'aide à l'Ukraine, une
  fronde au sein de l'UNC en RDC. Ils gonflent le nombre d'articles de l'histoire.

Mesure préalable, avant de toucher au vocabulaire : `commande_mesure_faux_signaux.sh`, en lecture seule. Elle relève, sur
14 jours, les articles typés « choc de marché » ou « élection » par un seul mot ambigu, avec un échantillon de 60 à
classer en vrai ou faux.

### Territoires : décisions de l'auteur du 29/11/2026

Constat : les territoires étaient comptés comme des pays à part, ou situés nulle part.
- Pays à part : Groenland GL, Martinique MQ, Guadeloupe GP, Curaçao CW, Macao MO.
- Nulle part : « Nouvelle-Calédonie : nouvelles violences », Mayotte, Porto Rico, Gibraltar, Malouines, lus « Global ».
- Un événement à Nouméa ne touchait donc pas la France.
- Hong Kong était déjà compté avec la Chine (addendum 103).

Décisions :
1. **Rattachement à l'État de droit.** Un territoire est rattaché à l'État dont il relève en droit. Raison de l'auteur :
   géostratégique.
   - Par ses territoires, la France est présente sur presque toutes les zones du globe, avec la deuxième zone économique
     exclusive et des relations propres avec leurs voisins.
   - Comptés comme des unités autonomes, ils seraient exclus du système auquel ils appartiennent.
2. **Groenland : Danemark seul** (souveraineté de droit). L'auteur refuse un choix par spéculation géopolitique : le
   protectorat américain est un cas « encore en constitution / recherche d'équilibre ».
3. **Repère de souveraineté.** Une « pastille » signale tout problème de souveraineté et sépare le de jure du de facto. Elle
   vaut aussi pour les autres souverainetés contestées.
4. **Souveraineté de droit disputée : l'État qui administre de fait**, avec le repère. Malouines et Géorgie du Sud :
   Royaume-Uni ; Chagos : Royaume-Uni ; Sahara occidental : Maroc.
   - Chagos, relevé du 29/11/2026 : le traité de cession du 22/05/2025 n'est pas en vigueur. Le projet de loi britannique
     est tombé à la prorogation, et Washington s'oppose.
   - Sources : Al Jazeera du 02/10/2026, House of Commons Library, Wikipédia (Diego Garcia).
5. **Îles Cook et Niue** (libre association) : Nouvelle-Zélande.

### Mise en œuvre

- **`Flask/lib/sovereignty.py`**, référence statique datée du 29/11/2026.
  - 51 territoires et leur État : France (12), États-Unis (6), Royaume-Uni (15), Pays-Bas (4), Danemark (2), Norvège (2),
    Australie (4), Nouvelle-Zélande (3), Chine (Macao), Finlande (Åland), Maroc (Sahara occidental).
  - Libellé français de chaque territoire, et ses noms sûrs, cherchés dans le texte.
  - Libellés à risque, seulement reconnus comme lieu déjà lu : « Réunion », « Diego Garcia », un nom de personne
    courant.
  - Repères : Groenland, Malouines, Géorgie du Sud, Chagos, Sahara occidental, Crimée, Donbass, Zaporijia, Kherson, Gaza,
    Cisjordanie, Palestine, Cachemire, Kosovo, Taïwan.
- **Ce qui ne change pas.** Le rattachement des lieux de théâtre reste celui des décisions antérieures : Crimée et
  Donbass pour l'Ukraine, Gaza pour Israël et la Palestine, Cachemire pour l'Inde et le Pakistan. Le repère s'y ajoute.
- **`omega_zones`.**
  - `countries_named` et `zone_of` rendent l'État, et le lieu garde son nom (« Nouvelle-Calédonie » → FR).
  - Libellés français des territoires.
  - « American Samoa » ne désigne plus « aucun pays » : il désigne un territoire américain. « Détroit de Gibraltar » ne
    désigne aucun pays.
  - « La Réunion » n'est lu que si « Réunion » porte sa majuscule.
  - Des homonymes qui relèvent tous du même État le désignent : « Saint-Denis » → France.
  - `sovereignty_of(lieu)` rend le repère.
- **`/oracle/events`** porte `sovereignty` sur chaque événement et sur les `top_events` du résumé. La console et la page
  des analyses affichent une pastille ⚑, avec une infobulle : de jure, de facto, revendications, pays compté, note.
- **Registre mondial reconstruit** avec les villes des 29 territoires qui n'y étaient pas (`ADMITTED_2026_11_29`).
  - Compléments Wikidata du 29/11/2026, pour les seuls lieux des territoires : sens, personnes, marques, notoriété
    (`fetch_world_senses.py --supplement`, tables `*_2026-11-29.tsv.gz`, lues après celles du 27/11).
  - Requêtes des personnes et des marques reconstituées d'après les colonnes des tables du 27/11 : relevé de QLever,
    refait sur query.wikidata.org.

### Mesures du registre (29/11/2026)

**Première reconstruction (défauts que j'ai introduits, corrigés avant tout commit).** Les divisions des nouveaux
territoires (paroisses de Jersey, Guernesey, île de Man ; communes de Mayotte ; villages de Guam ; municipios de Porto
Rico ; îles des Mariannes) sont des divisions sans population. Un homonyme dont l'un des lieux est une telle division ne
désigne rien. Elles effaçaient :
- **Saada** (Yémen), à cause de la commune mahoraise « Sada » ;
- **Rota** (Espagne), à cause d'une île des Mariannes ;
- **Asan** (Corée), à cause d'un village de Guam ;
- **« Saint Martin »**, qui devenait deux paroisses anglo-normandes ;
- **« Saint Laurent »**, qui allait à une paroisse de Jersey.

Le rang du nom donnait aussi « El Marsa » au port de Laâyoune, au lieu de La Marsa, en Tunisie.

**Deux règles, pour les seuls territoires admis le 29/11.**
1. Leurs divisions n'entrent pas, sauf celle qui est le territoire entier (« Réunion »). Leurs villes entrent.
2. Leur nom ne l'emporte jamais seul par son rang : les autres lieux restent ses homonymes.

**Résultat** (comparé au registre du 27/11) :
- 258 noms ajoutés, aucun lieu changé de pays.
- 16 noms deviennent homonymes (Saint-Denis, Saint-Leu et Levittown sont lus par leur État ; El Marsa, Saint-André,
  Saint-Pierre se tranchent par la population).
- Noms retirés, passés aux tables écrites : « Guyane », « Porto Rico », « Saint Helena », « Tristan da Cunha ».
- Noms perdus :
  - « Aland », ville du Karnataka : le nom est lu « Åland » ;
  - « Calpe », en Espagne : homonyme de l'ancien nom de Gibraltar, sans vainqueur, il est désormais absent ;
  - « Sainte-Croix » et « Savan », perdus, sans enjeu.

### Tests

`Flask/modules/core/tests/test_territories_sovereignty.py`, 35 tests. Sur l'ancien code (`d28483f`), 25 échouent et 10
passent.
- Les 10 qui passent sont des gardes de non-régression : Hong Kong, « la réunion des ministres », South Georgia
  (l'État américain), le détroit de Gibraltar, Saada, Rota, Asan, El Marsa, Saint-Denis. Les quatre gardes Saada, Rota,
  Asan et El Marsa échouaient sur la première reconstruction.
- **Deux tests existants suivent la décision**, sans perdre d'exigence.
  - `test_world_countries` : chaque nom des tables désigne son État. Les 25 écarts relevés sont tous des territoires.
  - `test_world_places` : l'article sur Tumara'a (Tahiti) est situé en Polynésie française, au lieu de « Global ».
    Le test vérifiait avant tout qu'il ne l'était plus en Albanie.
- **Doublures.** Les tests portent sur les tables réelles du système ; la route `/oracle/events` est testée avec une base
  remplacée. Contrôle sur le serveur : `commande_territoires_122.sh` (flux RSS dont le pays d'édition est un territoire,
  événements de l'Oracle des 30 derniers jours situés dans un territoire).

### Défauts relevés en chemin, non corrigés

- **« Saint-Pierre » sans contexte.** Il est lu à La Réunion par la population (avant : toujours Maurice).
  Saint-Pierre-et-Miquelon et la Martinique ne sont reconnus que par leur contexte.
- **« Bermuda » et « Montserrat »** viennent des tables d'avis aux voyageurs et sont lus sans majuscule requise : « un
  bermuda » (le short), Montserrat (Catalogne). Le risque est antérieur à cet addendum.
- **Karabakh** reste compté pour l'Arménie et l'Azerbaïdjan. Depuis 2023, il est sous souveraineté et contrôle
  azerbaïdjanais, reconnus par l'Arménie. À trancher par l'auteur.
- **Autres territoires contestés** absents des tables, que GeoNames attribue à l'État de droit, sans repère : Golan,
  Abkhazie, Ossétie du Sud, Transnistrie, Chypre du Nord. Leurs repères sont à décider.

### Entrée du Trade-Bot

Les entrées des deux moteurs changent de la même façon : pays et zone des événements de l'Oracle situés dans un
territoire (Nouvelle-Calédonie, Groenland, Antilles, Macao…). Le repère n'entre dans aucun calcul. Bascule : #240,
déployée le 29/11/2026 à 15:26:32 CET (14:26:32 UTC, dossier `20261129-152632`), un dimanche, Bourses fermées.

### Relevé après le déploiement (29/11/2026, `commande_territoires_122.sh`)

- Flux dont le pays d'édition est un territoire : aucun.
- Événements de l'Oracle des 30 derniers jours situés dans un territoire : aucun.

Sur ces 30 jours, le rattachement n'aurait donc changé aucun événement passé. Il vaut pour les articles à venir, et
pour les flux dont le pays d'édition serait un jour un territoire.

## Addendum du 29/11/2026 (123) — Souverainetés contestées : classification de l'ONU ; Karabakh

### Décisions de l'auteur du 29/11/2026

Elles tranchent les deux points laissés ouverts par l'addendum 122 (« Défauts relevés en chemin »).
1. **Karabakh : l'Azerbaïdjan seul.** « Exact, vérifié sur les dernières sources disponibles. » Souveraineté et contrôle
   azerbaïdjanais depuis septembre 2023, reconnus par l'Arménie ; plus de partage entre droit et fait, donc pas de repère.
2. **Golan, Abkhazie, Ossétie du Sud, Transnistrie, Chypre du Nord** : « soyons prudents, et respectons la règle […] je
   propose de suivre la classification acceptée par l'ONU, puisque nous avons accès à ces sources dans le système, avec de
   toute façon une pastille. » L'auteur rappelle que la Transnistrie, aux velléités indépendantistes, est politiquement
   rattachée à la Russie, et que Chypre du Nord est un motif ancien de conflit de souveraineté entre la Grèce et la
   Turquie.

### Sources de l'ONU, lues le 29/11/2026

Lues avec le module du système (`Flask/modules/relations/un_docs.py`, documents.un.org, symbole → PDF → texte).
- **S/RES/497 (1981)**, 17/12/1981 : l'imposition des lois israéliennes au Golan syrien occupé est « null and void ».
- **S/RES/541 (1983)**, 18/11/1983 : la sécession proclamée au nord de Chypre est « legally invalid ».
- **A/RES/72/282**, 22/06/2018 : retrait des forces militaires étrangères du territoire de la République de Moldova.
- **A/RES/77/293**, 07/06/2023 : « Abkhazia, Georgia » et « Tskhinvali region/South Ossetia, Georgia ».

### Mise en œuvre

- **omega_zones** (`PLACE_COUNTRIES`) :
  - Karabakh et Haut-Karabakh : `['AZ']` (avant : `['AM', 'AZ']`).
  - Golan (quatre noms) : `['SY']` (avant : le Golan ne comptait pour aucun pays).
  - Abkhazie, Sukhumi (trois graphies), Ossétie du Sud, Tskhinvali : `['GE']`.
  - Transnistrie, Pridnestrovie, Tiraspol : `['MD']`.
  - Chypre du Nord (cinq noms) : `['CY']`.
- **sovereignty** (`MARKERS`) : cinq repères, avec statut (« occupé », « sécession non reconnue »), de jure, de facto,
  résolution de l'ONU et date de la table.
  - De facto ne porte que des codes d'États : Israël pour le Golan.
  - Une autorité qui n'est pas un État de l'ONU est nommée en clair dans un champ à part (`de_facto_authority`) :
    « autorités séparatistes (soutien russe) », « autorités chypriotes turques (soutien turc) ». Elle n'est jamais
    comptée comme un pays. La pastille l'affiche, comme les noms des États (`de_facto_names`).
- **Table russe** (`tools/build_russian_places.py`, puis `Flask/lib/russian_places.py` régénéré) :
  - lieux ajoutés : Абхазия, Сухум, Сухуми, Южная Осетия, Цхинвал, Цхинвали, Приднестровье, Тирасполь, Северный Кипр ;
    Голанские высоты y était déjà ;
  - **formes déclinées** des noms que pymorphy3 ne connaît pas, essai du 29/11/2026 : « в Сухуме » donne « сухум »,
    « в Цхинвале » donne « цхинвале », « на Северном Кипре » donne « северн кипр ». Toutes les clés de leur déclinaison
    mènent au lieu, sauf une clé déjà prise ;
  - **détroit** : « Гибралтарский пролив » est lu sans lieu ni pays (genre `none`), comme « Strait of Gibraltar ».

### Revue de la table russe régénérée

La première régénération ajoutait, avec les noms des territoires (addendum 122), des noms qui ont d'abord un autre sens.
Ils sont écartés (`NOT_TERRITORY_NAMES`) :
- noms de personnes : « Дуглас » (Douglas, île de Man), « Макдоналд » (îles Heard-et-MacDonald), « Диего-Гарсия » ;
- « Мэн » : aussi le Maine ; « остров Мэн » reste lu ;
- « Мальвины » : de forme de base « Мальвина », un prénom ; « Мальвинские острова » et « Фолклендские острова » restent ;
- « Красный ручей », « Золотая речка » (Sahara occidental) : aussi des villages de Russie ;
- « Сарния » (Guernesey) : aussi une ville du Canada ;
- « Сен-Пьер » : aussi à La Réunion et à la Martinique, et le registre mondial le lit autrement.

Deux règles s'y ajoutent :
- **Une capitale de territoire ne prend pas le nom de celle d'un État**, comme au registre mondial. « Кингстон », que la
  régénération rendait ambigu (Jamaïque, île Norfolk), reste à la Jamaïque. « Джорджтаун », jusqu'ici ambigu (Guyana,
  îles Caïmans) et donc non lu, désigne le Guyana.
- **Homonymes d'un même État** : « Сен-Дени » (Seine-Saint-Denis ou La Réunion) désigne la France, comme au registre
  mondial. La régénération le lisait à La Réunion.

### Tests

`Flask/modules/core/tests/test_contested_un_classification.py`, 32 tests.
- **Sur l'ancien code** (`f65806e`) : 27 échouent et 5 passent.
- **Les 5 qui passent** sont des gardes de la régénération : Douglas, le Maine, Kingston, et deux phrases sur le détroit
  de Gibraltar. Avec la table régénérée sans les exclusions, 7 des 8 tests de cette série échouent :
  - « Майкл Дуглас приехал в Москву » est lu île de Man (GB) ;
  - « Губернатор штата Мэн » est lu île de Man (GB) ;
  - le détroit est lu Gibraltar (GB) ;
  - « Сен-Дени » est lu à La Réunion.
- **Doublures.** Les tests portent sur les tables réelles du système, pas sur les articles du serveur. Contrôle sur le
  serveur après le déploiement : `commande_contestes_123.sh` (événements de l'Oracle et articles des 30 derniers jours
  situés dans ces lieux, pays compté, repère).

### Défauts relevés en chemin, non corrigés

- **« остров Мэн » en minuscule** (« на острове Мэн ») n'est pas lu. Un lieu russe doit commencer par une majuscule ;
  l'île de Man reste absente, sans fausse indication.
- **« Кингстон »** reste lu à la Jamaïque sans contexte, alors qu'il désigne aussi des villes du Royaume-Uni et du Canada.
  La lecture est antérieure à cet addendum ; la table russe ne connaît pas ces homonymes étrangers.

### Entrée du Trade-Bot

Les entrées des deux moteurs changent de la même façon, pour les événements de l'Oracle situés dans ces lieux :
- Karabakh : l'Arménie n'est plus comptée ;
- Golan : la Syrie est comptée (avant : aucun pays) ;
- Ossétie du Sud et Tskhinvali, en anglais : la Géorgie est comptée (avant : « Global ») ;
- articles russes : ces lieux sont lus (avant : « Global ») ; « Джорджтаун » désigne le Guyana ; « Сен-Дени », la France.

Le repère n'entre dans aucun calcul. Bascule : #241, déployée le 29/11/2026 à 21:57:15 CET (20:57:15 UTC, dossier
`20261129-215715`), un dimanche, Bourses fermées.

### Relevé après le déploiement (29/11/2026, `commande_contestes_123_rapide.sh`, 30 jours)

La première version de la commande, qui lisait le lieu de tous les articles, n'a pas fini ; la version rapide filtre
d'abord en SQL les articles qui nomment ces lieux.
- **Événements de l'Oracle** des 30 jours situés dans ces lieux : aucun. Le rattachement ne change aucun événement passé.
- **Articles situés dans ces lieux** : 30 sur 191 232.

  | Lieu | Articles | Pays compté |
  |---|---|---|
  | Transnistrie | 8, en russe | MD, avec repère |
  | Abkhazie | 8 | GE, avec repère |
  | Karabakh | 6 | AZ |
  | Golan | 3 | SY, avec repère |
  | Ossétie du Sud | 2 | GE, avec repère |
  | Haut-Karabakh | 2 | AZ |
  | Hauteurs du Golan | 1 | SY, avec repère |

  La lecture russe des lieux ajoutés fonctionne.
- **Fausses indications relevées** : le titre ne nomme aucun lieu, mais un dirigeant ; le lieu vient alors du résumé.
  - « Netanyahu 'undermining' election by alleging Arab vote irregularities » et « Netanyahu Calls For "Broad National
    Government" » sont situés au Golan, donc comptés pour la Syrie : ce sont des articles sur la vie politique
    israélienne.
  - « Пашинян опубликовал проект новой конституции Армении… » et « Пашинян разругался с журналисткой… » sont situés au
    Karabakh, donc comptés pour l'Azerbaïdjan (avant : Arménie et Azerbaïdjan) : la vie politique arménienne.
  - Le défaut n'est pas propre au rattachement : un nom de dirigeant ne situe pas l'article. Le rattachement le rend
    visible.
  - Proposition à l'auteur : situer par le registre des personnalités du Politico-Meter, qui porte le pays de chaque
    personnalité inscrite.
- **Hors sujet** : « Documents et publications » (Hauteurs du Golan) est une liste de publications, située par son
  résumé.

## Addendum du 29/11/2026 (124) — Faux signaux : « crash », « effondrement », « élection » ; code postal français

### Mesures du serveur (29/11/2026)

**Articles** (`commande_mesure_faux_signaux.sh` : 14 jours, 78 049 articles hors russe, échantillon de 60 par type,
classé à la main sur les titres) :
- **Choc de marché** : 290 articles typés, dont 281 par le seul « crash » ou « effondrement ».
  - 4 sur 60 parlent d'un marché : Dow Jones, Nifty, une action à −86 %, les valeurs des puces.
  - Les autres : accidents de la route, d'avion ou d'hélicoptère ; sport (Ferrari, Shiffrin) ; sens figuré (« visa
    numbers crash », la candidature de Teddy Riner) ; l'immeuble effondré de la rue d'Aubagne ; des pages dont le
    résumé n'est pas celui de l'article (voir plus bas).
  - Soit 84 à 97 % de faux (intervalle de Wilson à 95 %).
- **Élection** : 1 705 articles typés, dont 785 par le seul mot « élection(s) ».
  - 42 sur 60 portent sur une élection politique ou ses suites ; 3 sont incertains.
  - 15 n'en sont pas : 4 concours de beauté (Miss Tahiti, Univers, Martinique, Corse), 4 élections professionnelles
    ou administratives (HLM, bureaux de vote électronique de l'ENAC, conchyliculture), 3 élections internes
    d'organisations internationales (OIAC deux fois, Francophonie), 4 articles où le mot n'est que dans le résumé.
- **Lieu** : « Résultats des élections municipales 2026 : Port-Louis (56290) » (flux Bing « bretagne ») était situé
  à Maurice.

**Événements de l'Oracle** (`commande_evenements_choc_election.sh`, 30 jours) :
- **Choc de marché** : 18 événements, dont 15 de faits divers.
  - Ils regroupent des accidents de la route, d'avion et d'hélicoptère, des immeubles effondrés à Marseille et un pont
    en RDC.
  - 10 sont rendus « systémiques » par « effondrement » (`_SYSTEMIC_KEYWORDS`), et le validateur les a laissés
    passer.
  - Dans le graphe d'OMEGA, un choc de marché se relie au Fear & Greed (`omega_graph`, lien `event_finance`).
  - Vrais : la faillite de la banque Ueno au Paraguay, la chute de l'action Nvidia, la saisie de United Fidelity Bank.
    Les deux derniers portaient aussi des faits divers (8 articles sur 10 pour United Fidelity).
- **Élection** : 50 événements, presque tous justes. Aucun concours de beauté n'en a formé.

### Décisions de l'auteur du 29/11/2026

1. « crash » et « effondrement » ne comptent plus seuls, mais dans une expression de marché. Ni « effondrement » ni
   « collapse » ne rendent plus un événement systémique. (« Oui, d'accord. »)
2. Sont écartés les concours de beauté, les élections professionnelles « ET les élections internes des organisations
   internationales. Sur ce type d'élections, seules celles ayant des conséquences supra-nationales seraient
   intéressantes à conserver. »
3. Un nom de commune suivi d'un code postal français entre parenthèses désigne la France. (« D'accord. »)

### Mise en œuvre

- **Choc de marché** (`_EVENT_PATTERNS['market_shock']`) : « crash » et « effondrement » retirés. Ajouts :
  - en anglais : « market crash », « stock market crash », « stock crash », « stocks crash », « shares crash »,
    « share price crash », « bank crash », « bank collapse », « currency crash », « bond market crash »,
    « price(s) crash » ;
  - en français : « crash boursier », « crash des marchés », « crash du marché », « crash de la Bourse »,
    « effondrement des marchés », « du marché », « de la Bourse », « des Bourses », « effondrement boursier »,
    « effondrement des cours », « de la monnaie », « de la devise ».

  « krach », « faillite bancaire », « bank failure » et « défaut souverain » restent. Sur les titres réels :
  - **gardés** : Dow Jones, Nifty, l'action norvégienne, Ueno Bank, Nvidia, le pétrole, United Fidelity ;
  - **perdu** : « Gold, silver rally off ugly crash » (« crash » seul) ;
  - **déjà perdu avant** : « stock crashing » (forme non listée).
- **Importance** : « effondrement » et « collapse » sortent de `_SYSTEMIC_KEYWORDS`.
- **Élection** (`not_an_election`, dans `_hits`) : un article qui n'a que le mot « élection(s) » n'est pas typé
  élection s'il nomme :
  - un concours de beauté : Miss Universe, Miss World, « beauty pageant », « concours de beauté »… ; en français,
    « Miss » suivi d'un nom, car il ne nomme qu'un concours (en anglais, « Miss » est aussi un verbe : « Democrats
    Miss Chance ») ;
  - une élection professionnelle ou administrative : représentants du personnel, élections HLM, bureau de vote
    électronique, CSE, élections syndicales, chambres d'agriculture ou de commerce, conseil de l'ordre ;
  - dans son titre, une organisation internationale dont l'élection interne n'a pas de conséquence supranationale :
    OIAC, Francophonie, UNESCO, Interpol, FAO, OIT, UIT, OMPI, OACI, OMI, UPU, OMM, Commonwealth, FIFA, UEFA, CIO.

  La première version gardait le Conseil de sécurité, le secrétaire général de l'ONU et les institutions de l'Union
  européenne, ainsi que les organisations non listées (FMI, Banque mondiale, OMC, OMS, AIEA, Union africaine). Décision
  de l'auteur du même jour (addendum 125) : toutes les organisations sont écartées. Un terme fort (présidentielle,
  législatives, référendum) garde l'élection.
- **Code postal** (`omega_zones._french_postcodes`) :
  - le code compte s'il suit un nom, entre parenthèses, dans un article mesuré en français ;
  - codes reconnus : départements 01 à 95, outre-mer 971 à 978 et 984 à 988. Un code d'outre-mer désigne son
    territoire : 974, La Réunion ; 975, Saint-Pierre-et-Miquelon ; 972, la Martinique ; compté pour la France ;
  - la commune peut être absente des tables (« Plouhinec (56680) »), ou un homonyme indécis (« Valence (26000) ») ;
  - la langue non mesurée, ou une autre langue (« Dow (44000) »), n'en déduit rien.

  Essai du 29/11/2026 avec langdetect 1.0.9, la version du serveur (source décompressée dans le scratchpad, sans
  installation) : Port-Louis (56290), Valence, Plouhinec, France ; Saint-Pierre (97410), La Réunion ; (97500),
  Saint-Pierre-et-Miquelon ; (97250), Martinique ; « Dow (44000) » en anglais, rien ; « Port-Louis : le parlement
  mauricien dissous », Maurice.

### Tests

`Flask/modules/core/tests/test_false_signals_market_election.py`, 35 tests, sur les titres réels de la mesure.
- **Sur l'ancien code** (`225d34a`) : 21 échouent, tous sur le comportement (aucune erreur de signature), et 14
  passent.
- **Les 14 qui passent** sont des gardes : les expressions de marché restent des chocs, les élections politiques
  restent des histoires (« Democrats Miss Chance », le Conseil de sécurité, « Miss France… élection présidentielle »),
  Saint-Pierre (97410), déjà lu à La Réunion, et le code postal sans effet en anglais ou sans langue.
- **Doublures** : la langue mesurée est passée au détecteur, ou `emitter.language` est remplacé (la CI n'installe pas
  langdetect). Les tests prouvent la logique, pas les articles du serveur.
- **Contrôle sur le serveur après le déploiement** : `commande_faux_signaux_124.sh`. Il donne les articles typés
  (comparés à 290 et 1 705), les élections écartées par motif et les articles à code postal, avec leur lieu.

### Défauts relevés en chemin, non corrigés

- **Résumés étrangers à l'article.** Le flux de NBC Washington (`https://www.nbcwashington.com/?rss=y`) donne la même
  `<description>` à tous ses articles : relevé du flux du 29/11/2026, 51 articles, tous avec l'article météo.
  - Le résumé enregistré est donc celui d'un autre article. « Detained UMD student… ICE custody » portait le résumé
    d'un article sur GTA VI et se lisait Nouvelle-Zélande ; « crash near Quince Orchard High School » portait celui
    d'un Grand Prix de Las Vegas et se lisait Pays-Bas.
  - Ce résumé type aussi les articles : la météo et le train de Noël de Chicago étaient des « chocs de marché ».
  - Proposition : un résumé identique pour plusieurs articles d'un même flux n'est pas le leur, et reste absent.
    Le nombre de flux concernés est à mesurer.
- **« Élections législatives en Iran »** (événement #8479, 3 articles) venait de « US strikes Iran's Qeshm Island
  ahead of midterm elections ». L'élection était celle des États-Unis, et le lieu de l'article, l'Iran.
  - Une élection lue par le mot « élection » seul prend le lieu de l'action de l'article, pas celui du scrutin.
  - À trancher par l'auteur, par exemple : « midterm(s) » désigne les États-Unis.
- **Mots d'importance cherchés comme sous-chaînes** (`_classify_importance`) : « coup » est dans « coupure gaz »,
  qui rend donc « structurelle » une crise énergétique. Le défaut est antérieur à cet addendum.
- **Conchyliculture** : le résumé de l'article n'a pas été lu, et rien ne garantit qu'il soit écarté.

### Entrée du Trade-Bot

Les entrées des deux moteurs changent de la même façon :
- articles et histoires de l'Oracle « choc de marché » (presque tous les faits divers sortent), leur importance et leur
  lien au Fear & Greed dans le graphe d'OMEGA ;
- histoires « élection » : concours de beauté, élections professionnelles et internes en sortent ;
- lieu des articles à code postal français.

Bascule : #241, déployée le 29/11/2026 à 21:57:15 CET (20:57:15 UTC, dossier `20261129-215715`), un dimanche, Bourses
fermées.

### Relevé après le déploiement (29/11/2026, `commande_faux_signaux_124.sh`, 14 jours, 76 124 articles hors russe)

La lecture déployée a été appliquée aux articles déjà enregistrés.
- **Choc de marché : 19 articles typés** (ancienne lecture, 290). Les 19 relus :
  - 12 parlent d'un marché ou d'une banque : United Fidelity Bank (trois articles), Nifty, la compagnie norvégienne,
    Intel, SoftBank, le Dow Jones, le Nasdaq, la Bourse coréenne, la banque Ueno, la monnaie iranienne ;
  - 4 parlent d'un krach redouté, parié ou mis en garde, sans krach. Exemples : « making a lonely bet on a 40%
    stock-market crash », « terrified of a market crash », « Le sauvetage de Nvidia est bien plus dangereux… »,
    « repousser une crise financière » ;
  - 3 sont faux :
    - « What caused the Chase Bank outage? », une panne informatique, lu « bank failure » ;
    - le rachat de Commerzbank, lu par « crise financière » dans le résumé ;
    - « Trump links surge in drone, missile attacks to US midterm wins », lu par « stock market crash » dans le
      résumé.
- **Élection : 1 643 articles typés** (1 705 dans la mesure du 29/11, sur une fenêtre de 14 jours décalée). Élections
  écartées :
  - 35 d'organisations internationales : Francophonie, FIFA, OIAC, ONU. Une perte : « Trump to be weakened at ASEAN,
    APEC summits by congressional elections », une élection des États-Unis, écartée par « ASEAN » dans le titre ;
  - 17 concours de beauté, tous justes ;
  - 31 élections professionnelles (bureaux de vote électronique, élections professionnelles en Corse), justes sur
    l'échantillon.
- **Code postal : 9 articles.**
  - Port-Louis (56290), Languenan (22130) et « METEO Marseille (13000) » : France.
  - Les articles arabes et anglais dont un nombre de cinq chiffres est entre parenthèses (montants, références) :
    rien.
  - La condition de langue joue sur les données réelles.

## Addendum du 29/11/2026 (125) — Résumés communs ; « midterms » ; élections des organisations internationales

### Mesure du serveur (`commande_resumes_repetes.sh`, 29/11/2026, 14 jours)

517 flux lus. Dans 27 flux, des articles partagent un résumé (trois fois ou plus) : 1 825 articles sur 73 320.
- **Résumé d'un autre article.** Les flux locaux de NBC (Chicago 134 articles sur 273, Miami 85 sur 194, Washington 60
  sur 129) donnent à tous leurs articles le résumé d'un seul : un Grand Prix, « Find live updates… », la météo.
  - Relevé du flux de NBC Washington, le 29/11/2026 : 51 articles, une seule `<description>`.
  - Ce résumé typait et situait les articles : « Detained UMD student… » se lisait Nouvelle-Zélande, et la météo
    devenait un « choc de marché ».
- **Texte générique du flux** : le direct de Meduza (« …о российско-украинской войне »), la chaîne YouTube de la DW,
  le podcast de la BBC, le superquiz du Brisbane Times, les caricatures du New Arab, Reddit, les cookies de Flipboard.
- **Recherches Bing « corse » et « bretagne »** : 685 articles sur 1 104 et 580 sur 1 120. Le flux « corse » relu le
  29/11/2026 n'a que des résumés distincts (12 articles). Ses répétitions en base sont donc d'abord des articles
  enregistrés plusieurs fois : non vérifié, les titres ne sont pas dans le relevé.
- **Remarque** : la colonne `language` des flux vaut `fr` pour NBC, Meduza, Chinanews et ksta.de. C'est la valeur par
  défaut du schéma, qui ne sert à aucun calcul (règle 9).

### Décisions de l'auteur du 29/11/2026

1. Résumés communs : « Je te suis sur ta proposition. » Un résumé identique pour plusieurs articles d'un même flux
   n'est pas le leur, et reste absent.
2. « Midterms » : « par convention un terme très majoritairement [utilisé] par la presse mondiale pour désigner les
   élections de mi-mandat américaines. On peut appliquer sans risque ta proposition. »
3. Élections internes des organisations internationales : toutes écartées, ONU et FMI compris. L'auteur trouvait le
   FMI, la BRI et l'OMS « pertinents, riches de significations politiques », mais sources d'« échos parasites ».
   L'essai du 29/11/2026 les montre : « UN Security Council election: Denmark, Greece win seats » formait une élection au
   Danemark. Les élections européennes des citoyens restent : ce sont des votes nationaux.

### Mise en œuvre

- **Collecte** (`rss_manager._articles_from_entries`, `shared_summaries`) :
  - un résumé que portent au moins trois articles de titres différents, dans un même relevé du flux, devient une
    chaîne vide ; c'est déjà la forme d'un article que son flux publie sans résumé ;
  - le journal le dit (nombre de résumés et d'articles, flux) ;
  - le même article repris sous le même titre garde son résumé, comme un titre mis à jour (deux titres pour un résumé).
- **Limites** :
  - un texte générique répété d'un relevé à l'autre, mais une seule fois par relevé (le direct de Meduza), n'est pas
    vu : la règle ne compare que les articles d'un même relevé ;
  - les articles déjà enregistrés gardent leur résumé.
- **« Midterms »** (`event_detector_tasks.midterms_place`) :
  - une élection que l'article ne désigne que par « élection » et par « midterm(s) » ou « mi-mandat » est celle des
    États-Unis ;
  - sauf si l'article nomme les Philippines, le Mexique ou l'Argentine, qui tiennent aussi des élections de
    mi-mandat ;
  - sur les titres réels : les deux articles sur Qeshm, États-Unis (avant : Iran) ; « Undeterred by midterm defeat,
    Trump unveils new tariffs », États-Unis (avant : Chine).
- **Organisations internationales** (`_INTERNAL_ORGANISATIONS`), nommées dans le titre :
  - l'ONU et ses organes : Conseil de sécurité, secrétaire général, Assemblée générale, CIJ, CPI, HCR, UNICEF, PNUD,
    agences ;
  - le FMI, la Banque mondiale, la BRI, l'OMC, l'OPEP, l'OMS, l'AIEA ;
  - l'Union européenne (Parlement, Commission, Conseil, Eurogroupe), l'OTAN, l'Union africaine, l'OSCE, le Conseil de
    l'Europe, l'ASEAN, la Ligue arabe ;
  - les fédérations sportives.

  « UN » seul n'y est pas : c'est l'article « un » en français. Les élections européennes des citoyens restent
  (`_CITIZENS_EUROPEAN`).

### Tests

- `Flask/modules/rss/tests/test_shared_summaries.py`, 3 tests, avec les titres et le résumé réels du flux de NBC
  Washington du 29/11/2026, et une doublure pour la base. Sur l'ancien code (`cbb29be`), le premier échoue (le
  résumé météo est gardé). Les deux autres sont des gardes : l'article repris, le titre mis à jour.
- `test_false_signals_market_election.py`, 7 tests ajoutés ou changés. Sur l'ancien code (`cbb29be`), 5 échouent :
  - les deux titres sur Qeshm (Iran) et le titre sur les droits de douane (Chine), au lieu des États-Unis ;
  - le Conseil de sécurité (Danemark) et le FMI (Allemagne), au lieu d'aucune élection.

  Les gardes passent : élections de mi-mandat des Philippines et de l'Argentine, élections européennes en France.
  - Le premier titre du FMI (« IMF board election… ») passait sur l'ancien code pour une autre raison (« board
    election », élection professionnelle) ; il est remplacé.
  - Le test qui gardait l'élection du Conseil de sécurité (« situé aux États-Unis ») est retiré : il consacrait une
    fausse indication.
- **Contrôle sur le serveur après le déploiement** : `commande_resumes_repetes.sh` relancée au bout de 14 jours. Les
  nouveaux articles des flux de NBC ne doivent plus partager de résumé ; le journal de la collecte compte les résumés
  écartés.

### Défauts relevés en chemin, non corrigés

- **« After the elections, Trump says "No" to striking Iran »** reste une élection en Iran : pas de « midterms ».
- **Recherche Bing « corse »** : elle rapporte aussi le mot italien « corse » (les courses), donc la MotoGP de Marc
  Marquez et le TC argentin. C'est un choix de configuration, à revoir par l'auteur.
- **Articles en double** (même titre, lien différent), à vérifier sur les flux Bing. Ils gonflent le nombre d'articles
  d'une histoire, mais pas ses rédactions.

### Entrée du Trade-Bot

Les entrées des deux moteurs changent de la même façon :
- type et lieu des articles des flux à résumé commun ;
- lieu des élections « midterms » ;
- élections internes des organisations internationales.

Bascule : #241, avec l'addendum 124 (29/11/2026 21:57:15 CET, 20:57:15 UTC).

## Addendum du 29/11/2026 (126) — Choc de marché anticipé : un précurseur, pas un choc

### Constat

Relevé après le déploiement de l'addendum 124 : sur les 19 articles typés « choc de marché » en 14 jours, 4 anticipent
un krach sans krach :
- « making a lonely bet on a 40% stock-market crash » ;
- « terrified of a market crash » ;
- la tribune sur le sauvetage de Nvidia ;
- « repousser une crise financière ».

### Décision de l'auteur du 29/11/2026

Un krach redouté, parié ou annoncé comme un risque « n'est pas un choc de marché, mais est un potentiel précurseur de
choc. C'est ce que le système tente de déterminer par nature dans son architecture, et surveille par les signaux faibles
(affichés dans leur page) ». L'application réutilise l'existant, comme base ou comme extension.

### Mise en œuvre, première étape : le détecteur

La règle reprend celle de la menace d'une attaque (addendum 118) : comme `_NOT_A_WAR` et `_FIGURATIVE_WAR`, l'expression
qu'un mot d'anticipation gouverne est retirée du texte avant de chercher le choc.
- **Avant l'expression** : un mot d'anticipation (risk, fear, bet, warn, brace, terrified, could, avoid… ; risque,
  crainte, peur, redouter, parier, alerter, éviter, repousser, pourrait…), séparé d'elle par trois mots de liaison au plus
  (articles, prépositions, nombres, quelques adjectifs).
- **Après l'expression** : « fears », « risk », « warning », « looms », « ahead » ; « annoncé », « à venir »,
  « imminent », « guette ».
- **Pas de faux retrait** : « Investors fear more losses after stock market crash » reste un choc, car « more losses
  after » ne sont pas des mots de liaison et le krach a eu lieu.
- **Pour la mesure à venir** : `anticipated_market_shocks` rend les expressions anticipées.

Essai sur les titres réels :
- les 4 anticipations du relevé sont écartées, avec « Market crash fears grow », « Un krach annoncé ? » et
  « craignent un krach boursier » ;
- les 12 chocs advenus du relevé restent des chocs : United Fidelity, Nifty, Intel, SoftBank, Dow Jones, Nasdaq, la
  Bourse coréenne…

### Deuxième étape, à mesurer d'abord : la mesure de signaux faibles

Base retenue : le module des signaux faibles (`Flask/modules/weak_signals`, page `/signals`). Ses mesures de presse
(`med.theme_share`, `med.tone`) sont des parts d'articles analysés par RoBERTa, en écart robuste à leur propre médiane
sur 28 jours.
- **Extension proposée** : une mesure `med.crash_anticipation`, la part des articles analysés qui anticipent un choc de
  marché, lue avec `anticipated_market_shocks` dans le corpus du module (`media_store`).
- **Règle du module** (`THEME_WINDOWS`, relevé 26.8) : sous 4 articles par jour, pas de mesure ; de 4 à 10, fenêtre de
  3 jours ; au-delà, une mesure par jour.
- **Volume** : environ 4 articles en 14 jours dans le relevé, soit bien en dessous du seuil. Le volume de 120 jours est
  à mesurer avant de coder (`commande_krach_anticipe.sh`).

**Relevé du 29/11/2026** (`commande_krach_anticipe.sh`, du 01/08 au 29/11/2026, 958 673 articles analysés) :
- **Volume** : 19 articles anticipent un choc, soit 0,16 par jour en moyenne ; la médiane est de 0, le maximum de 3, et
  107 jours sur 121 n'en ont aucun. Dans le même temps, 239 articles sont lus comme des chocs.
- **Échantillon (19 articles)**, deux familles :
  - de vrais précurseurs : le « Hindenburg Omen » (deux articles), « prepare for a stock market crash », « Is a Stock
    Market Crash Imminent », « Market Crash Fears Rise », « blind to the possibility of a market crash », la livre turque
    (« Avoid Future Devaluation Risk »), Sarkozy et son « tsunami » financier, Philippe Juvin ;
  - des emplois sans rapport avec un marché : la crise financière de l'OM (« menace le mercato »), le budget de la
    France, l'affaire Bardella, et des résumés.
- **Conclusion** : 0,16 article par jour, c'est 25 fois moins que le seuil du module (4 par jour). Une mesure de signaux
  faibles sur ce corpus n'aurait pas de sens : un article de plus ou de moins y ferait un écart. Aucune mesure n'est
  créée. Les articles qui anticipent un krach ne sont plus des chocs ; ils restent lisibles dans le corpus, et
  `anticipated_market_shocks` les désigne.
- **Possibilité, à décider par l'auteur** : un thème « marchés financiers » ajouté à la configuration des thèmes, dont le
  module mesurerait la part et le ton si son volume le permet. Le volume serait à relever avant de l'ajouter à
  `THEME_WINDOWS`.

### Défaut relevé en chemin, non corrigé

Les « signaux faibles » de l'Investo-Meter (`get_weak_signals`) fabriquent des valeurs :
- une tendance de +100 % quand la base est nulle ;
- des comptes de zéro pour tous les secteurs quand la requête échoue ;
- des niveaux à seuils fixes.

C'est contraire aux règles de vérité des données 1 et 4. Le défaut est antérieur à cet addendum ; il n'a pas servi de
base.

### Tests

`test_false_signals_market_election.py`, 9 tests ajoutés. Sur l'ancien code (`41e892a`), les 5 anticipations échouent,
car elles étaient lues comme des chocs ; les 4 garde-fous, des chocs advenus, passent.

### Entrée du Trade-Bot

Les entrées des deux moteurs changent de la même façon : les articles qui anticipent un krach ne nourrissent plus les
histoires « choc de marché », ni donc leur lien au Fear & Greed dans le graphe d'OMEGA. Bascule : #242, déployée le
30/11/2026 à 00:13:01 CET (29/11 23:13:01 UTC, dossier `20261130-001301`), Bourses fermées.

## Addendum du 29/11/2026 (127) — Signaux faibles de l'Investo-Meter : plus de valeurs fabriquées

### Constat et décision

Ces défauts ont été relevés en chemin, à l'addendum 126. L'auteur les a jugés « graves, puisqu'ils faussent complètement
les résultats, et sont contraires au sérieux des données ». Ils touchent `get_weak_signals` et
`_inject_structural_signals` :
- **variation inventée** : +100 % quand les 3 jours précédents n'avaient aucun article (`trend = 100  # Pas de base de
  comparaison`) ;
- **comptes inventés** :
  - tous les secteurs à 0 article quand la base manquait (`if not signals:`) ;
  - un compte de 0 quand une requête échouait (l'exception laissait le 0 initial) ;
- **signaux structurels factices** :
  - credit gap et REER de la BRI : « 1 article » et une tendance de ±1 ;
  - Stress Index : son nombre de sources affiché comme des articles, et une « tendance » de 1 ou de 0 ;
- **échecs muets** : un connecteur BRI en échec, une lecture en erreur, sans trace (`except Exception: pass`) ;
- **mots-clés** : une table locale (« arme », « gold », « metal »…), autre que celle du Facteur Z, déjà épurée de ses
  homonymes (`SECTOR_KEYWORDS`).

Diffusion : le panneau « Signaux faibles · par secteur », l'indicateur « signaux faibles actifs », la carte de chaque
secteur (somme des tendances), le contexte des rapports et le briefing quotidien. Ce briefing citait « (N articles,
+100 %) » et « macro (1 articles, +1 %) » ; le dossier du Trade-Bot en reprend le texte (`decision_framework`,
`investo_insight`).

### Mise en œuvre

Avant tout déploiement, la couverture par secteur décrite ici a été remplacée par la lecture du module des signaux faibles
(addendum 128). Les signaux structurels, le briefing et la page gardent ce qui suit.

- **Couverture par secteur** (`get_weak_signals`, remplacée) :
  - mots-clés : `SECTOR_KEYWORDS`, en mots entiers. Deux secteurs s'ajoutent (tech, santé) ;
  - `count` (3 derniers jours) et `previous` (3 jours précédents) ;
  - `trend` est publiée seulement si `previous` > 0 ; sinon absente, avec sa raison (`trend_reason`) ;
  - une requête en échec ou une réponse vide donnent `error`, sans compte ; une base absente aussi, pour chaque secteur ;
  - le niveau (au-dessus de 8, 20 et 50 articles) garde ses seuils fixes, déclarés dans chaque signal (`limits`).
- **Signaux structurels** :
  - chacun porte sa valeur mesurée (`value`, `unit`), son sens (`direction`) et sa source, sans compte ni tendance ;
  - une source illisible ajoute un signal en échec (`error`), sans niveau.
- **Briefing et rapports** :
  - le briefing cite le compte et la variation de la couverture, ou « sans base de comparaison » ;
  - les signaux structurels sont cités par leur titre ;
  - le contexte des rapports ne donne plus de compte d'articles aux signaux structurels.
- **Page** (`investo_meter.js`) :
  - un compte ou une variation absents s'affichent « — », avec leur raison en infobulle ;
  - un signal en échec affiche « illisible » (`inv.signal_failed`, cinq langues) ;
  - la carte d'un secteur ne somme que des variations mesurées ;
  - marqueurs de version `20261129b`.

### Tests

`Flask/modules/investo_meter/tests/test_weak_signals_truth.py`, 7 tests. Sur l'ancien code (`f2e1b9d`), 6 échouent :
- +100 sans base ;
- 0 article sur une requête en échec ;
- 0 partout sans base de données ;
- « 1 article » et +1 pour le credit gap ;
- source BRI muette ;
- « +100 » et « 1 articles » dans le briefing.

Le 7e test, une variation mesurée (+50 %), est une garde. Doublures : base, Redis, connecteur BRI ; les tests prouvent la
logique, pas les données réelles. Contrôle sur le serveur après le déploiement : `commande_investo_signaux_127.sh`.

### Défauts relevés en chemin, non corrigés

- **Carte d'un secteur** (`investo_meter.js`) : un secteur sans valeur de heatmap affiche 0, et un secteur hors heatmap
  un indice dérivé des cours (50 + 5 × variation moyenne sur 7 jours). C'est une formule sans source, contraire aux
  règles 1 et 3.
- **Libellé** : « signaux faibles » nomme ici une couverture de presse, pas l'écart d'une mesure à sa référence (§3.5).
  Le module des signaux faibles mesure déjà la presse par thème en part et en écart robuste. Fonder ce panneau sur lui
  reste à décider par l'auteur.

### Entrée du Trade-Bot

Le texte du briefing Investo, que le dossier du Trade-Bot reprend, change de la même façon pour les deux moteurs : plus de
variation ni de compte fabriqués. Bascule : #242 (30/11/2026 00:13:01 CET).

## Addendum du 29/11/2026 (128) — Le panneau « Signaux faibles · par secteur » fondé sur le module des signaux faibles

### Décision de l'auteur du 29/11/2026

« On va fonder le panneau sur ce module. » Dans le système, un signal faible est l'écart d'une mesure à sa propre
référence (§3.5) ; le panneau de l'Investo-Meter, sous ce nom, comptait des articles sur 3 jours, avec des seuils fixes
qui ignorent le volume du corpus (addendum 127).

### Mise en œuvre

- **Mots-clés** : la table des secteurs passe dans `Flask/modules/investo_meter/press.py` (`SECTOR_KEYWORDS`).
  L'Investo-Meter la lit par un alias, le module des signaux faibles directement : une seule table, celle du Facteur Z,
  sans ses homonymes.
- **Nouvelle mesure `med.sector_share`** (module des signaux faibles), sur le modèle de `med.theme_share` :
  - corpus : la part des articles analysés par RoBERTa dont le titre porte un mot-clé du secteur, en mots entiers ;
  - lecture : `media_store.keyword_days`, en PostgreSQL `~*` par `press.pg_keywords_pattern`, en mémoire par
    `press.compile_keywords` ;
  - jours : un jour sans article analysé n'est pas couvert, et la fenêtre qui le touche n'est pas enregistrée ; un jour
    couvert sans article du secteur vaut 0, et c'est une mesure ;
  - fenêtre de chaque secteur (`SECTOR_WINDOWS`) : liste explicite, fixée sur le relevé du serveur
    (`commande_volume_secteurs.sh`) avec la règle des thèmes. Plus de 10 articles par jour : mesure quotidienne ; de 4 à
    10 : 3 jours glissants ; moins : pas de mesure. Relevé du 29/11/2026, sur 60 jours, du 30/09 au 28/11/2026, avec une
    médiane de 6 946 articles analysés par jour :

    | Secteur | Médiane par jour | Moyenne | Mini – maxi | Fenêtre |
    |---|---|---|---|---|
    | Énergie | 104,5 | 110,5 | 33 – 219 | quotidienne |
    | Défense | 101 | 106,5 | 42 – 211 | quotidienne |
    | Tech | 62 | 62,6 | 12 – 188 | quotidienne |
    | Santé | 59 | 62,9 | 28 – 129 | quotidienne |
    | Métaux | 24 | 26,1 | 4 – 65 | quotidienne |
    | Agriculture | 22,5 | 24 | 6 – 66 | quotidienne |
    | Semi-conducteurs | 19 | 44,3 | 1 – 222 | quotidienne |
    | Terres rares | 6,5 | 7,2 | 1 – 17 | 3 jours |

    Les huit secteurs sont mesurés ;
  - limites publiées : `press_corpus`, `title_keywords` (nouvelle), `overlapping_windows` ;
  - traductions : libellé, méthode et limite dans les cinq langues ;
  - passage : nouvel enregistreur `media_sectors`. L'état publié (`weak_signals:status`) donne aussi la valeur du dernier
    jour de chaque série (`raw`).
- **Panneau de l'Investo-Meter** (`get_weak_signals`) :
  - il lit `weak_signals:status` : part du secteur (`share`), écart (`z`), niveau (à surveiller, actif, extrême), sens,
    statut (en constitution, périmée, sans dispersion) ;
  - il ne calcule aucune de ces valeurs ;
  - un état non publié, ou un secteur que le module ne mesure pas, le dit (`error`), sans valeur.

  Les signaux structurels restent ceux de l'addendum 127. Un « signal » est un niveau du module pour la presse, ou le
  niveau de son seuil pour un signal structurel (`is_signal`).
- **Briefing et rapports** : ils citent la part, l'écart et le niveau du module.
- **Page** (`investo_meter.js`) :
  - part, écart et niveau ; statut et effectif d'une série en constitution ;
  - « illisible » avec sa raison ;
  - la carte d'un secteur montre l'écart du module ;
  - l'indicateur « signaux faibles » compte les niveaux du module ;
  - neuf clés `inv.signal_*` dans les cinq langues ; marqueurs de version `20261129c`.
- **Méthodologie** : §3.5 (troisième série de presse ; « 22 mesures », au lieu de « 19 », alors que le registre en
  comptait déjà 21) et la carte de l'Investo-Meter.

### Tests

- `Flask/modules/weak_signals/tests/test_media_sectors.py` : 3 tests, sur un corpus posé à la main et des parts comptées
  sur le papier (« Gaza » n'est pas le gaz ; fenêtre de 3 jours ; un jour sans article est un trou, pas un zéro).
- `test_weak_signals_truth.py`, réécrit pour la nouvelle source : 7 tests.

Résultats sur l'ancien code (`fd71a52`) :
- les 5 tests du panneau échouent : il ne lisait pas le module ;
- les 3 tests de l'enregistreur échouent : la mesure n'existait pas ;
- les 2 tests structurels passent : déjà corrigés à l'addendum 127.

Deux tests existants du module suivent l'ajout, sans perdre d'exigence : la liste des enregistreurs d'un passage, et le
dictionnaire français, qui doit être le texte du registre.

Doublures : corpus en mémoire, Redis ; la lecture PostgreSQL de `keyword_days` n'est pas exercée ici. Contrôle sur le
serveur : `commande_volume_secteurs.sh` avant de fixer les fenêtres, puis, après le déploiement et deux passages du module,
la lecture de `weak_signals:status`.

### Entrée du Trade-Bot

Le texte du briefing Investo, que le dossier du Trade-Bot reprend, change de la même façon pour les deux moteurs.
Bascule : #242 (30/11/2026 00:13:01 CET).

### Relevé après le déploiement (30/11/2026, `commande_investo_signaux_127.sh`)

Le panneau publie 11 signaux, au nouveau format.
- **Signaux structurels** : ils portent leur valeur et leur sens, sans compte ni tendance.
  - credit gap des États-Unis : −11,3 pp, sens « baisse », niveau élevé ;
  - REER du Japon : sous-évalué (67, soit −33,2 par rapport à 100) ;
  - Stress Index : 75,2/100, niveau élevé.
- **Briefing** : il ne contient plus ni « +100 » ni « 1 articles ».
- **Secteurs** : les huit disent « secteur non mesuré par le module des signaux faibles », sans aucune valeur. Le module
  tourne à la 40e minute de chaque heure, et le panneau garde son cache 3 heures. Reste à établir si le cache a été
  calculé avant le premier passage du module avec la nouvelle mesure, ou si l'enregistreur `media_sectors` a échoué :
  lecture de `weak_signals:status` et de `signal_observations` (`commande_secteurs_module.sh`).

## Addendum du 30/11/2026 (129) — Situer un article par une personnalité du Politico-Meter

### Constat

Relevé après le déploiement de la #241, addendum 123 : des titres qui ne nomment aucun lieu, mais un dirigeant, prennent le
lieu de leur résumé. « Netanyahu… » se lisait au Golan, donc la Syrie, et « Пашинян… » au Karabakh.

Mesure du 30/11/2026 (`commande_personnalites.sh`, 14 jours) :
- 4 536 titres nomment une personnalité inscrite au Politico-Meter, dont 2 309 sans aucun lieu dans le titre.
- Par pays de la personnalité : États-Unis 1 367, France 467, Russie 329, bloc « EU » 115, Chine 31.
- Échantillon de 80 titres sans lieu :
  - la plupart sont lus « Global » : « Garcia: Congress Will Go 'Directly to the Court' to Hold Trump… », « Mélenchon
    appelle à sévèrement punir les policiers… », « Twenty-one states sue Trump administration… » ;
  - d'autres prennent le lieu du résumé, parfois faux : « Raskin: Entire Trump Admin Is a Business… » est lu en Turquie,
    un article sur Macron en Belgique, « Trump opens door to meeting with Kim Jong Un » en Russie, « Trump, Xi, Putin
    summit » en Ukraine.

### Décision de l'auteur du 29/11/2026

« On peut effectivement utiliser le registre du Politico-Meter, mais en connaissance de sa limite intrinsèque : cela
voudrait dire que la solution ne sera effective que pour les personnalités qui sont effectivement configurées dans le
Politico-Meter. »

### Mise en œuvre

`Flask/lib/personalities.py` lit `pm_personalities`.
- **Correspondance** : celle du Politico-Meter (`_compile_keyword`), en mots entiers pour un mot-clé latin, en sous-chaîne
  pour un mot-clé non latin.
- **Registre retenu** : les personnalités actives d'un pays que le dictionnaire des lieux connaît. Le bloc « EU » ne
  désigne aucun pays.
- **Relecture** : au plus une fois par heure. Un registre illisible le dit dans le journal et ne désigne rien.

`omega_zones.locate` applique la règle quand le titre ne nomme aucun lieu.
- **Un seul pays** : si les personnalités nommées par le titre relèvent d'un seul pays, ce pays est le lieu du titre, avant
  les lieux du résumé.
- **Plusieurs pays** : aucun (règle 8).
- **Conflit, crise diplomatique, sanctions** (`institutions`) : aucun. Le pays d'un responsable n'y situe pas l'article
  (addendum 118). La règle vaut donc pour les élections, les crises politiques, les troubles, les chocs de marché et
  l'énergie.
- **Lieu nommé par le titre** : la règle ne joue pas ; le lieu garde la priorité.

### Limites

- Seules les personnalités inscrites sont lues : la limite assumée par l'auteur.
- Les personnalités inscrites sous « EU » (Merz, Meloni…) ne situent rien.
- Une personnalité qui parle d'un autre pays situe l'article dans le sien : « Время Макронов и Мерцев подходит к концу,
  заявил Володин » serait lu en Russie. Pour un conflit ou une crise diplomatique, la règle ne joue pas.

### Défaut relevé en chemin, non corrigé

Les noms de pays en allemand ne sont pas lus : « Bundestag: „Deutschland steckt in einer Anpassungskrise“ » est lu
« Global ».

### Tests

`Flask/modules/core/tests/test_personality_place.py`, 10 tests. Avec le nouveau module du registre et l'ancien
`omega_zones` (`636774b`), 5 échouent :
- les 4 titres à une seule personnalité : Garcia/Trump, Mélenchon, Raskin/Trump (avant : la Turquie du résumé), Путин ;
- le registre illisible : jamais consulté.

Les 5 gardes passent :
- trois pays ;
- le bloc « EU » ;
- une personnalité inactive ;
- un lieu dans le titre ;
- la règle du conflit.

Doublure : le registre (`personalities.set_entries`), tiré des fiches de départ du Politico-Meter. Contrôle sur le serveur
après le déploiement : `commande_personnalites.sh` relancée (lieu lu des titres sans lieu).

### Entrée du Trade-Bot

Les entrées des deux moteurs changent de la même façon : lieu, donc pays et zone, des histoires « élection », « crise
politique », « troubles », « choc de marché » et « énergie » dont le titre ne nomme qu'une personnalité inscrite. Bascule :
#243, déployée le 30/11/2026 à 01:31:36 CET (00:31:36 UTC, dossier `20261130-013136`).

### Relevé après le déploiement (30/11/2026, `commande_personnalites.sh`, 14 jours)

Titres qui nomment une personnalité inscrite : 4 570. Titres restés sans lieu : **402**, contre 2 309 avant.

| Pays de la personnalité | Avant | Après |
|---|---|---|
| États-Unis | 1 367 | 278 |
| Bloc « EU » | 115 | 114 |
| Russie | 329 | 8 |
| France | 467 | 2 |

Environ 1 900 titres prennent donc le pays de leur personnalité. Les titres restés sans lieu sont presque tous :
- de plusieurs pays, comme le sommet « Trump-Xi-Putin » : rien n'est déduit, et le lieu vient du résumé, la Chine le plus
  souvent ;
- du bloc « EU », comme Merz, Meloni ou Zelensky (inscrit sous « EU ») : la limite assumée.

**Défaut relevé** : « Scientists X-Ray a Narwhal Tusk… » est reconnu comme Donald Tusk. La correspondance du Politico-Meter
ignore la casse (`re.IGNORECASE`). Inscrit sous « EU », Tusk ne situe rien aujourd'hui. Inscrit un jour sous la Pologne,
il placerait le narval en Pologne. **Proposition** : pour la lecture des lieux, exiger la majuscule d'un mot-clé latin
(un nom propre).

## Addendum du 30/11/2026 (130) — Jour en cours des parts de presse ; majuscule des personnalités

### 1. Le jour en cours des parts de presse

#### Constat

Relevé du 30/11/2026 (`commande_secteurs_module.sh`, état publié le 2026-11-30T00:12:21 UTC). Le module a bien tourné :
486 observations pour `media_sectors`, 8 séries « ok », 61 jours enregistrés du 01/10 au 30/11 (59 depuis le 03/10 pour
`rare`). Mais six secteurs lisent une part de 0 % le 30/11, journée commencée depuis douze minutes :

| Secteur | Part du 30/11 | Écart | Niveau |
|---|---|---|---|
| Énergie | 0,0 % | −4,77 | à surveiller |
| Santé | 0,0 % | −4,11 | à surveiller |
| Défense | 0,0 % | −3,78 | à surveiller |
| Métaux | 0,0 % | −3,57 | à surveiller |
| Technologie | 0,0 % | −3,38 | à surveiller |
| Agriculture | 0,0 % | −2,63 | à surveiller |
| Semi-conducteurs | 0,0 % | −0,87 | aucun |
| Terres rares (3 jours) | 0,0819 % | −0,26 | aucun |

Le « non mesuré » du panneau, au contrôle qui a suivi la #243, venait d'un décalage : le cache du panneau datait de 23:56
UTC, avant ce premier passage du module (00:12 UTC).

**Cause : un défaut que j'ai introduit dans l'addendum 128.** Le jour en cours est enregistré sur les seuls articles déjà
analysés, et la détection lit le dernier jour. Quelques dizaines d'articles ne portent souvent aucun mot-clé d'un secteur :
la part vaut 0 %. Les séries des thèmes (`med.theme_share`, `med.tone`) ont le même défaut depuis leur mise en place, par
construction du code (pas encore mesuré sur le serveur).

**Portée** :
- le panneau de l'Investo-Meter et le compte rendu cité par le dossier du Trade-Bot (addenda 127 et 128) reprennent ces
  niveaux chaque nuit après minuit UTC ;
- la table `signal_events` garde les événements : un événement est écrit pendant la journée qu'il lit, et il n'est jamais
  retiré si la journée complète ne le confirme pas ;
- OMEGA compte les événements « actifs » et « extrêmes » de la veille et du jour (`omega_collector._collect_weak_signals`).
  Un seul jour incomplet ne donne que « à surveiller ». Il donne « actif », voire « extrême » (écart d'au moins 5, comme
  le −10 du test), si la veille avait déjà un écart d'au moins 3,5 dans le même sens.

#### Règle

`recorders._incomplete_today` : le jour en cours ne compte qu'une fois analysée au moins la moitié des articles d'un jour
habituel (`INCOMPLETE_DAY_FRACTION = 0.5` de la médiane des jours précédents de la fenêtre relue, 60 jours). Jusque-là
c'est un trou : aucune observation du jour, et la lecture porte sur le dernier jour mesuré. Le compte rendu de
l'enregistreur le dit (`today_incomplete` : articles du jour et médiane). La règle vaut pour les secteurs et les thèmes
(part et ton), par la même fonction et pour la même raison. Sans jour précédent pour juger du volume, le jour en cours
est lu comme avant.

**Ce qui n'est pas mesuré** :
- **Le seuil de la moitié est un choix, pas une mesure.** Une demi-journée n'a pas forcément la composition d'une journée
  entière : les fuseaux horaires des flux pèsent selon l'heure. `commande_jour_incomplet_130.sh` relit les événements des
  60 derniers jours sur la journée complète (même calcul que le module). Relancée une semaine après le déploiement, elle
  dira si des événements écrits à mi-journée ne sont toujours pas confirmés. Dans ce cas, je proposerai de ne compter que
  les journées terminées.
- **Les jours de week-end se remplissent plus tard.** Le volume y est inférieur d'environ 35 %, et la médiane mêle tous
  les jours. Si les articles arrivent régulièrement (estimation, non mesurée), un samedi atteint la moitié de la médiane
  vers les trois quarts de sa journée : le panneau lit la veille jusqu'en soirée.

**Déploiement** : après 14:00 UTC (15:00 à Paris), quand la journée a sa moitié. Le nouveau code n'écrit pas le jour
incomplet, mais il n'efface pas l'observation qu'un passage de l'ancien code a déjà écrite le jour même ; déployé plus tôt,
la détection relirait cette observation partielle jusqu'à ce que la journée se remplisse.

#### Tests

`Flask/modules/weak_signals/tests/test_incomplete_day.py`, 6 tests, sur un corpus posé à la main : 30 jours de 100
articles, puis le jour en cours. Les parts attendues sont comptées sur le papier.

Sur l'ancien `recorders.py` (`37d231e`), les 6 échouent :
- quatre sur le défaut :
  - le 30/11 est écrit à 0,0 pour le secteur ;
  - il l'est aussi pour le thème ;
  - la détection lit le 30 : écart −10,12, niveau « watch » en baisse, un événement ;
  - 49 articles sur une médiane de 100 sont comptés ;
- deux bornes dont le comportement ne change pas (50 articles, aucun jour précédent) échouent seulement sur la clé
  `today_incomplete`, qui n'existait pas.

Sur le nouveau, la lecture porte sur le 29 : 15 %, écart 0, aucun signal.

Doublures : `MemoryMediaStore` et `MemorySignalStore`. La lecture PostgreSQL réelle n'est pas exercée. Contrôle sur le
serveur après le déploiement : `commande_jour_incomplet_130.sh` (état publié, clé `today_incomplete`, événements non
confirmés).

#### Défauts trouvés en chemin, non corrigés

1. **Les événements ne sont jamais retirés.** Cela vaut pour toutes les mesures : un niveau écrit pendant une journée
   que la journée complète ne confirme pas reste dans `signal_events`. Les faux « à surveiller » du 30/11 y sont. Leur
   nombre, mesure par mesure, est ce que donne `commande_jour_incomplet_130.sh`. Leur retrait éventuel est une écriture
   sur le serveur, à décider par l'auteur.
2. **Les comptes quotidiens enregistrent aussi le jour en cours** (`rel.measures_rhythm`, `sys.omega_new_nodes`). Un
   compte d'une journée commencée est plus bas que celui de la journée entière, d'où des lectures « en baisse » pendant la
   journée. La règle des parts ne leur convient pas : une moitié de journée porte la moitié des actes. À mesurer d'abord
   avec la même commande.
3. **`delta_collector._collect_weak_signals` lit une table `weak_indicators` qui n'existe pas.** L'erreur est avalée et
   la clé `weak_signals` du balayage Delta reste absente. La même lecture avait été corrigée pour OMEGA (O0-bis), pas
   pour Delta.

#### Entrée du Trade-Bot

Les entrées des deux moteurs changent de la même façon, par deux voies :
- OMEGA, qui compte les événements actifs et extrêmes des signaux faibles ;
- le compte rendu de l'Investo-Meter cité par le dossier, avec ses signaux faibles par secteur.

Bascule : #244, déployée le 30/11/2026 à 16:10:38 CET (15:10:38 UTC, dossier `20261130-161038`), après la limite de
14:00 UTC fixée plus haut.

### 2. La majuscule des personnalités

#### Décision de l'auteur du 30/11/2026

« D'accord pour la majuscule » : pour situer un titre, un mot-clé d'une personnalité en alphabet latin doit porter sa
majuscule, puisque c'est un nom propre. La reconnaissance propre au Politico-Meter est inchangée.

#### Mise en œuvre

`personalities._Keyword` garde le motif du Politico-Meter (`_compile_keyword`, insensible à la casse). Pour un mot-clé
dont toutes les lettres sont latines, accents compris, au moins une occurrence doit porter les majuscules du mot-clé :
telles qu'inscrites, ou en capitales. Un mot-clé inscrit sans majuscule doit en porter une à son initiale.

Le Politico-Meter appelle « non latin » tout mot-clé qui n'est pas en ASCII. « Mélenchon » y est donc lu en
sous-chaîne ; la majuscule s'y applique aussi. Les mots-clés d'un autre alphabet (cyrillique, chinois) restent lus comme
au Politico-Meter.

#### Limite, et correction de ma proposition

J'avais présenté la majuscule comme la solution du cas « Scientists X-Ray a Narwhal Tusk… ». **C'était inexact.** Ce
titre met une majuscule à chaque mot (`omega_zones._title_case`), et la majuscule n'y dit rien : il reste reconnu comme
Donald Tusk. La règle écarte les mots communs en minuscules (« the trump card », « rubio », blond en espagnol, « musk »,
« i meloni », « la costa »). Elle n'écarte pas :
- **un titre à majuscules partout** : « a Narwhal Tusk » ;
- **un homonyme qui porte lui aussi une majuscule.** Les fiches de départ des États-Unis contiennent des mots-clés seuls
  qui sont aussi des noms courants ou d'autres personnes : Graham (Graham Potter), Collins (Phil Collins), Abbott, Bowser
  (le personnage de Nintendo), McMaster (l'université), Wahlberg (l'acteur), Shapiro. « Polis » est aussi la police en
  suédois, en tête de titre ; « Costa », la côte en italien et en portugais, en tête de titre.

**À décider par l'auteur, après mesure.** Une option : dans un titre à majuscules partout, seul un nom complet compte.
Elle a un coût : un titre vrai comme « Garcia: Congress Will Go 'Directly to the Court' to Hold Trump, Family
Accountable » retournerait au lieu du résumé, ou à « Global ». `commande_majuscule_130.sh`, à lancer après le
déploiement, compte sur 14 jours :
- les titres écartés par la majuscule ;
- les titres situés par un nom complet, par un mot seul dans une phrase ordinaire, ou par un mot seul dans un titre à
  majuscules partout (le coût de l'option) ;
- par mot-clé, les mots seuls dont le nom complet n'apparaît ni dans le titre ni dans le résumé (homonymes suspects).

#### Tests

`Flask/modules/core/tests/test_personality_place.py`, 7 tests de plus. Les homonymes viennent des mots-clés réels des
fiches de départ : Trump, Rubio et Musk, inscrits sous les États-Unis.

Sur l'ancien `personalities.py` (`37d231e`), les 3 tests de correction échouent : « The trump card of the opposition »,
« El príncipe rubio sorprende en la gala » et « Notes of musk and amber… » sont situés aux États-Unis. Les 4 gardes
passent sur l'ancien et sur le nouveau code :
- « Rubio warns… » ;
- « MÉLENCHON appelle… », en capitales ;
- « trump card as Trump speaks… » : une occurrence à majuscule suffit ;
- « путин… » : un autre alphabet, lu comme avant.

Doublure : le registre (`personalities.set_entries`). Le registre réel se relit avec `commande_majuscule_130.sh`.

#### Entrée du Trade-Bot

Les entrées des deux moteurs changent de la même façon : le lieu des histoires dont le titre ne nomme qu'une
personnalité inscrite par un mot commun en minuscules (comme l'addendum 129). Bascule : avec la partie 1.

### 3. Décisions de l'auteur du 30/11/2026 sur les défauts trouvés en chemin

« 1. tu peux retirer les faux à surveiller 2. oui, cela devient évident, tu as raison 3. la table weak_indicators est
obsolète, et doit dater du premier développement de ce module (on avait réutilisé un "moignon" de module qui avait été mis
en dormance). »

#### 3.1 Les événements que la lecture ne donne plus

**Retrait automatique** (`runner.run`, `store.withdraw_events`). À chaque passage, l'événement du dernier jour relu que la
lecture courante ne donne plus est retiré : la journée s'est remplie, ou l'écart est retombé. Une série périmée n'est pas
relue, et son dernier événement reste. Le compte rendu publié le dit (`withdrawn`).

Une lecture qui garde un niveau réécrit son événement, comme avant. Un jour qui n'est plus le dernier relu n'est ni
confirmé ni retiré par le passage.

**Retrait des faux « à surveiller » déjà enregistrés** : `commande_retrait_faux_watch_130.sh`, à lancer après le
déploiement.
- **Aperçu** : sans `APPLIQUER=1`, rien n'est écrit.
- **Critère** : un « à surveiller » d'un jour terminé est retiré quand la série complète, relue avec le même calcul que le
  module, ne donne plus de niveau ce jour-là, ou donne le sens opposé.
- **Copie** : chaque événement retiré est d'abord copié dans `signal_events_retired`, avec `retired_at` et `reason`, dans
  la même transaction que la suppression.
- **Actifs et extrêmes** : ceux qui ne sont pas confirmés sont seulement listés. Leur retrait n'est pas décidé.

**Essai sur PostgreSQL 16 réel** (base locale jetable, trois événements posés à la main le 29/11) :
- le faux « watch » (part relue à 15 %, écart 0) est copié puis retiré ;
- le vrai « watch » (part de 40 % contre 14 à 16 %) est gardé ;
- l'« actif » non confirmé est listé, non retiré ;
- un second passage ne retire rien.

**Tests** : `test_event_withdrawal.py`, 4 tests, dont un sur PostgreSQL réel (`ARCHIVE_TEST_DATABASE_URL`, même fixture
que `test_signals_pipeline`). Sur l'ancien `runner.py` et l'ancien `store.py` (`bc75f26`), les 2 tests du retrait
échouent, en mémoire comme sur PostgreSQL : le « watch » du 29 reste. Les 2 gardes passent sur l'ancien et sur le
nouveau code :
- un jour qui n'est plus relu garde son événement ;
- une lecture qui donne encore le niveau le réécrit.

Les 9 tests PostgreSQL déjà présents dans le module, sautés jusqu'ici faute de base, passent sur cette base locale.

#### 3.2 Les comptes quotidiens du jour en cours : une borne basse

Un compte d'une journée commencée est une **borne basse** du compte de la journée (règle 7 : un intervalle, pas une
valeur) :
- **un écart en hausse** sur cette borne est déjà acquis : la journée complète ne fera que l'augmenter ;
- **un écart en baisse** n'apprend rien tant que la journée n'est pas finie.

**Décision de l'auteur du 30/11/2026** : « D'accord pour la borne basse ».

**Mise en œuvre** (`registry.Metric.lower_bound_today`, `runner.rise_acquired`). Elle vaut pour les deux comptes qui
s'accumulent dans la journée, `rel.measures_rhythm` et `sys.omega_new_nodes`. Les autres mesures sont des niveaux :
médiane ou dernière valeur des relevés du jour, comme le transit AIS (médiane des relevés du nombre de navires dans la
zone).

Le jour en cours est lu seulement s'il atteint déjà un niveau en hausse : écart positif, niveau « à surveiller » ou
plus, sens « hausse ». Sinon la lecture porte sur le dernier jour terminé. La ligne publiée le dit
(`today_lower_bound`), et l'événement éventuel du jour en cours est retiré.

Une hausse reste donc vue dans l'heure. Une matinée calme ne fait plus de baisse.

**Tests** : `test_lower_bound_today.py`, 4 tests. Sur l'ancien code (`1b89e30`) :
- le test du compte bas échoue : 2 actes à 10:00 UTC contre une médiane de 10, l'ancien code lisait le 30, écart −5,4,
  « à surveiller » en baisse ; le nouveau lit le 29 : 10 actes, écart 0, aucun signal ;
- le test du retrait échoue : l'événement du 30 était réécrit en « à surveiller » en baisse ;
- le test de la liste des mesures concernées échoue parce que l'attribut n'existait pas : c'est une configuration, pas
  une correction ;
- la garde passe sur l'ancien et sur le nouveau code : 25 actes, écart +10,1, lu le jour même.

Les faux « en baisse » déjà enregistrés pour ces deux mesures relèvent de `commande_retrait_faux_watch_130.sh`, comme
les autres. `commande_jour_incomplet_130.sh`, lancée avant ce retrait, en donne le nombre.

#### 3.3 Delta lit le module des signaux faibles

`delta_collector._collect_weak_signals` lit maintenant les événements actifs et extrêmes d'hier et d'aujourd'hui, par la
même fonction qu'OMEGA (`store.recent_strong_events`, que `omega_collector` utilise aussi, sans changement de calcul).

Avant, le balayage lisait :
- un service `weak_indicators_service`, absent du contexte, qui donnait 0 par défaut ;
- à défaut, la table obsolète `weak_indicators`, en avalant l'erreur.

Un échec le dit dans le journal, et la clé reste absente, jamais zéro. Le balayage Delta n'a pas de canal pour publier la
raison d'une mesure absente, comme OMEGA en a un (`_why`). **Non vérifié** : si la table `weak_indicators` existe encore
dans la base SQLite du serveur avec des lignes `active`, le balayage comptait ces lignes périmées. Contrôle :
`sqlite3 <base> "SELECT status, count(*) FROM weak_indicators GROUP BY 1"`, si la table existe.

**Tests** : `test_delta_weak_signals.py`, 3 tests.
- Sur l'ancien code, le test du compte échoue : le balayage rend `{}`.
- Le test de la fenêtre (hier et aujourd'hui) échoue parce que `recent_strong_events` n'existait pas : c'est une fonction
  nouvelle, pas une correction.
- La garde (table illisible : aucune valeur, pas zéro) passe sur l'ancien et sur le nouveau code.

Les tests d'OMEGA (`test_omega_o0_truth.py`) passent inchangés.

#### Entrée du Trade-Bot

Les deux moteurs changent de la même façon : OMEGA compte les événements actifs et extrêmes d'hier et d'aujourd'hui. Un
événement que la lecture ne donne plus n'y entre plus, ni une baisse lue sur le compte d'une journée commencée
(rythme des mesures d'État, nouveaux nœuds d'OMEGA). Le balayage Delta n'est pas une entrée des moteurs. Bascule :
#244, avec les parties 1 et 2 (30/11/2026 16:10:38 CET). L'heure du retrait des faux « à surveiller » est à noter à part.

### Relevé après le déploiement (30/11/2026, `commande_investo_signaux_127.sh`)

Panneau de l'Investo-Meter (cache `investo:weak_signals`, nouveau format) : 11 signaux, aucune erreur.
- **Secteurs** : les huit sont lus par le module, aucun n'est « non mesuré ». Les métaux sont « à surveiller », les sept
  autres sans niveau.
- **Signaux structurels** : Credit gap des États-Unis −11,3 pp, REER du Japon 67 (écart −33,2 à 100), Stress Index
  72,2/100 (75,2 au relevé du 30/11 au matin).
- **Briefing** : ni « +100 » ni « 1 articles ».

**Limites de ce relevé** :
- La commande de l'addendum 127 affiche les champs de l'ancien format (articles, période précédente, variation) : ils
  valent `None` dans le nouveau, c'est attendu. Elle ne montre ni la part ni l'écart ni le jour lu.
- Le niveau des métaux n'est donc pas vérifié ici. Le cache avait environ 45 minutes au moment de la commande (TTL
  restant 8 098 s sur 10 800) ; l'heure de la commande n'est pas connue, et ce cache peut avoir été calculé avant le
  déploiement.
- `commande_jour_incomplet_130.sh` donne la part, l'écart et le jour lu de chaque secteur.

### Relevés après le déploiement de la #244 (01/12/2026)

#### `commande_jour_incomplet_130.sh`

État publié le 30/11/2026 à 23:51:49 UTC. Aucun jour en cours écarté (`today_incomplete` vide), ce qui est attendu : la
journée est presque finie. L'effet de la règle pendant la matinée n'est pas encore observé.

Les huit secteurs sont lus le 30/11, tous sans niveau. Les métaux ont l'écart le plus fort (part 0,54 %, écart +2,21),
sous le seuil de 2,5 ; le « à surveiller » vu au panneau venait d'un cache plus ancien.

**Les six faux « à surveiller » des secteurs du 30/11 (00:12 UTC) ne sont plus dans la table.** L'ancien code ne retirait
jamais un événement : seul le passage du module après le déploiement a pu les retirer (dernier jour relu, sans niveau).

Événements des 60 derniers jours, relus sur la journée complète :

| Mesure | Événements | Non confirmés | Dont actifs ou extrêmes |
|---|---|---|---|
| `med.theme_share` | 303 | 230 | 5 |
| `med.tone` | 103 | 77 | 4 |
| `sys.omega_new_nodes` | 37 | 37 | 0 |
| `log.lsi_component` | 71 | 27 | 1 |
| `log.ais_transit` | 55 | 24 | 1 |
| `soc.fz_sector` | 27 | 20 | 0 |
| `soc.fz_global` | 6 | 4 | 0 |
| Marchés (`mkt.*`, neuf mesures) | 109 | 15 | 3 |
| `log.port_activity`, `log.port_berth_occupancy`, `log.lsi_score` | 46 | 3 | 0 |
| `rel.measures_rhythm` | 1 | 0 | 0 |

Ce qu'on en tire :
- **Les signaux de presse étaient surtout des artefacts.** Trois événements de part de thème sur quatre ne tiennent pas
  sur la journée complète, dans les deux sens. « middle-east » le 23/11, par exemple, valait 1,71 % sur les premiers
  articles (écart +7,26), puis 0,48 % sur la journée.
- **Tous les événements des nouveaux nœuds d'OMEGA étaient des baisses du matin** : 6 nœuds à l'heure de l'écriture,
  23 sur la journée. La borne basse les supprime.
- **Le défaut touche aussi les mesures faites de la médiane des relevés du jour** (AIS, composantes de l'indice
  logistique, marchés), que l'addendum ne traitait pas. La médiane des premiers relevés n'est pas celle de la journée :
  la concentration HHI le 29/11 valait 95,6 sur les premiers relevés (écart +5,46), et 87,5 sur la journée.
- **OMEGA a compté de faux signaux.** 14 événements actifs ou extrêmes ne sont pas confirmés ; OMEGA les a comptés le jour
  de leur écriture et le lendemain.

#### `commande_retrait_faux_watch_130.sh`

428 « à surveiller » non confirmés retirés le 01/12/2026 à 00:31:02 UTC (01:31:02 CET), après copie dans
`signal_events_retired`. Répartition sur la liste affichée (120 premières lignes) : surtout `med.theme_share`, `med.tone`
et `sys.omega_new_nodes`.

Les 11 actifs et extrêmes non confirmés (du 11/10 au 24/11) sont listés, non retirés : leur retrait n'est pas décidé.

**Aucune entrée des moteurs ne change** par ce retrait : OMEGA ne compte que les actifs et extrêmes de la veille et du
jour, et aucun événement du 30/11 ni du 01/12 n'a été retiré.

#### `commande_majuscule_130.sh` (14 jours)

Titres sans lieu nommant une personnalité inscrite d'un seul pays :
- 581 par un nom complet ;
- 1 360 par un mot seul dans une phrase ordinaire ;
- 254 par un mot seul dans un titre à majuscules partout ;
- 4 écartés par la majuscule.

**Effet de la majuscule : très faible.** Des 4 titres écartés :
- 1 était faux : « … personal beefs trump SA's metro crises » était situé aux États-Unis ;
- 3 étaient justes et sont perdus : « mélenchoniste », adjectif dérivé de Mélenchon, était lu en sous-chaîne
  (mot-clé non ASCII), donc en France.

**Option « nom complet seulement dans un titre à majuscules » : coûteuse.** Les 25 titres tirés au hasard parmi les 254
sont tous justes (Trump, Putin, Hegseth, Newsom…). Défaut de ma commande : deux d'entre eux sont des titres chinois
classés « à majuscules » par `str.isupper()`, vrai sur un titre chinois qui contient un sigle (« APEC »). Le compte de 254
en est un peu gonflé. L'option retirerait donc environ 250 lieux justes en 14 jours pour éviter des cas rares comme le
narval.

**Homonymes qui portent une majuscule, en 14 jours** (mot seul, sans le nom complet ni dans le titre ni dans le
résumé) : Graham 4, Collins 2, Patel 2. Медведев (9) et Medvedev (7) comptent aussi Daniil Medvedev, le joueur de
tennis : « Медведев проиграл Алькарасу на Итоговом турнире АТР » est situé en Russie.

Le lieu d'une personnalité ne sert que pour les histoires « élection », « crise politique », « troubles », « choc de
marché » et « énergie » : un article de tennis en forme rarement une. Ces mots-clés faussent aussi les mesures propres
au Politico-Meter (Graham Potter compté pour Lindsey Graham). Les retirer du registre, en gardant les noms complets, se
fait par l'interface du Politico-Meter et relève de l'auteur.

## Addendum du 01/12/2026 (131) — Médianes du jour en cours ; actifs non confirmés ; mots dérivés des personnalités

### Décisions de l'auteur du 01/12/2026

« 1. oui 2. oui, la moitié donne déjà une tendance (exclusion faite des pics soudains, naturellement). Ok pour le
facteur Z. 3. oui pour tout. 4. On garde les noms complets. »

Ces réponses portent sur les propositions faites après les relevés de la #244 (addendum 130) :
1. retirer les 11 actifs et extrêmes non confirmés, avec le même critère et la même copie que les « à surveiller » ;
2. pour les médianes du jour, ne compter le jour en cours qu'à la moitié de son nombre habituel de relevés ; le Facteur
   Z, dernière valeur du jour, reste lu tel quel ;
3. garder la majuscule, écarter l'option « nom complet seulement dans un titre à majuscules », accepter un mot dérivé
   en minuscules d'un nom accentué ;
4. les noms complets restent au registre du Politico-Meter.

### 1. Médianes du jour en cours

**Constat** (addendum 130, relevés du 01/12) : 24 des 55 événements du transit AIS et 27 des 71 des composantes de
l'indice logistique ne tenaient pas sur la journée complète, ni 15 des 109 des marchés. La médiane des premiers relevés
n'est pas celle de la journée : la concentration HHI valait 95,6 sur le premier relevé du 29/11 (écart +5,46), 87,5 sur
la journée.

**Règle** (`recorders._aggregate`, séries de l'archive) : le jour en cours d'une série n'est enregistré qu'avec au moins
la moitié du nombre de relevés de ses jours habituels (`INCOMPLETE_DAY_FRACTION`, médiane des jours précédents de la
fenêtre). Le compte rendu de l'enregistreur nomme les séries retenues (`today_incomplete` : relevés du jour, relevés
habituels). Une série d'un relevé par jour (ports, scènes optiques) n'est pas touchée : un relevé est son volume
habituel.

**Les pics soudains** : une pointe brève ne déplace pas une médiane journalière, par construction ; un pic de fin de
journée apparaît dès que les relevés atteignent la moitié. L'archive copie les historiques toutes les six heures : le
jour en cours y entre par lots, et atteint en général la moitié après la copie de midi (UTC).

**Facteur Z** (`collect_facteur_z`, `collect_investo_sectors`) : inchangé. La dernière valeur du jour est l'état à cette
heure ; le retrait automatique (addendum 130) suit ses changements.

**Tests** : `test_daily_median_today.py`, 5 tests. Archive posée à la main : six relevés par jour pendant 30 jours ; les
écarts attendus sont comptés sur le papier. Sur l'ancien `recorders.py` (`6ab4d40`) :
- deux échouent sur le défaut : le premier relevé du jour (95,6) était enregistré, et la détection le lisait à +5,46,
  « à surveiller », comme sur le serveur le 29/11 ; le nouveau code lit le 28, sans niveau ;
- deux bornes échouent seulement sur la clé `today_incomplete`, qui n'existait pas : la moitié des relevés compte, et
  un relevé par jour compte ;
- la garde du Facteur Z passe sur l'ancien et sur le nouveau code.

**Test existant modifié** : `test_signals_pipeline.test_ais_snapshots_of_a_day_are_reduced_to_their_median_with_their_count`
exigeait l'enregistrement d'un seul relevé du jour en cours, contre trois la veille : c'est le comportement que la
décision change. L'assertion vérifie maintenant que ce relevé est retenu et nommé dans le compte rendu. Les deux autres
assertions du test (médiane et compte d'un jour terminé, sujets lus) sont inchangées. Le cas d'un jour en cours assez
relevé, marqué `partial`, passe dans le nouveau fichier.

### 2. Retrait des actifs et extrêmes non confirmés

`commande_retrait_actifs_131.sh`, à lancer après le déploiement, avec le même critère et la même copie que
`commande_retrait_faux_watch_130.sh`.
- **Critère** : un actif ou un extrême d'un jour terminé est retiré quand la série complète ne donne plus de niveau ce
  jour-là, ou donne le sens opposé. Relu plus bas mais dans le même sens (extrême relu actif), il reste.
- **OMEGA** : la commande refuse de retirer un événement de la veille, qu'OMEGA compte encore ; elle le liste seulement.
  Les 11 événements relevés le 01/12 datent du 11/10 au 24/11 : leur retrait ne change aucune entrée des moteurs
  aujourd'hui.

**Essai sur PostgreSQL 16 réel** (base locale jetable, quatre événements posés à la main) :
- le faux « extrême » est copié puis retiré ;
- le vrai « actif » (deux jours à 40 % contre 14 à 16 %) est gardé ;
- le « à surveiller » reste hors du champ de la commande ;
- l'« actif » de la veille est listé, non retiré.

### 3. Mots dérivés d'un nom accentué

**Constat** (addendum 130, `commande_majuscule_130.sh`) : en 14 jours, la majuscule n'a écarté que 4 titres. Un seul
était faux ; trois étaient justes (« la révolution mélenchoniste », situé en France).

**Règle** (`personalities._Keyword`) : un mot-clé lu en sous-chaîne par le Politico-Meter (non ASCII, `_NON_LATIN_RE`)
compte aussi en minuscules au début d'un mot dérivé, c'est-à-dire suivi d'une lettre (« mélenchoniste », « orbániste »).
Un mot dérivé désigne la personnalité ou son mouvement.

Les mots-clés en ASCII sont lus par le Politico-Meter en mots entiers : leurs dérivés (« macroniste ») ne sont pas lus, ni
avant ni maintenant. Cette différence vient de la reconnaissance du Politico-Meter, inchangée.

**Tests** : `test_personality_place.py`, 2 tests de plus, les deux titres relevés. Sur le `personalities.py` déployé
(`6ab4d40`), ils échouent : « Global ». Les 3 mots communs en minuscules (« trump card », « rubio », « musk ») restent
écartés.

### 4. Option « nom complet » et homonymes

L'option « nom complet seulement dans un titre à majuscules » est écartée : elle retirerait environ 250 lieux justes en
14 jours (addendum 130). Les mots-clés seuls restent au registre, avec les noms complets (décision 4).

### Entrée du Trade-Bot

Les entrées des deux moteurs changent de la même façon :
- **par OMEGA**, qui compte les signaux faibles actifs et extrêmes : plus de niveau lu sur la médiane des premiers
  relevés d'une journée (transit AIS, indice logistique, marchés) ;
- **par le lieu des histoires** dont le titre ne nomme une personnalité que par un mot dérivé de son nom.

Bascule : #245, déployée le 01/12/2026 à 17:35:09 CET (16:35:09 UTC, dossier `20261201-173509`), après la limite de 14:00
UTC.

### Relevé après le déploiement (01/12/2026, `commande_retrait_actifs_131.sh`)

11 actifs et extrêmes non confirmés retirés le 01/12/2026 à 18:48:28 UTC (19:48:28 CET), après copie dans
`signal_events_retired`. Ce sont les 11 listés le matin même par `commande_retrait_faux_watch_130.sh`, du 11/10 au 24/11 :

| Mesure | Nombre |
|---|---|
| `med.theme_share` | 3 |
| `med.tone` | 3 |
| `mkt.*` | 3 (`carry_trade_index`, `refuge_flow_index`, `breadth_sp_div`) |
| `log.ais_transit` | 1 |
| `log.lsi_component` | 1 |

Aucun événement de la veille n'était en cause : aucune entrée des moteurs ne change par ce retrait.

## Addendum du 01/12/2026 (132) — Corrections rapides : indice de secteur, importance, mots faibles, Congo ; message d'accueil

Quatre défauts ouverts, relevés plus tôt et remis en liste le 01/12. L'auteur a choisi de les corriger avant les audits
modulaires (« 1, puis 3 »). La PR porte aussi le message de la page d'accueil, révisé à sa demande.

### 1. Carte « secteur » de l'Investo-Meter (`investo_meter.js`, `renderSectorCards`)

**Défaut** : pour un secteur hors heatmap (finance, immobilier, télécoms, consommation, industrie, tech), la carte
fabriquait un indice, 50 + 5 × variation moyenne de ses actifs sur 7 jours, borné à [0, 100]. Elle l'affichait sous le
nom « tension moy. ». Sans actif, et pour un secteur de la heatmap sans aucun pays renseigné, elle affichait 0 (règles 1
et 5).

**Correction** : un secteur hors heatmap, ou sans pays renseigné, n'a pas d'indice : « — » et « non mesuré ». Un
secteur mesuré garde la moyenne des pays renseignés. Il porte « ⚠ » (avec la mention « valeurs structurelles de
référence ») tant que la heatmap n'est pas pondérée par le risque du jour, comme le panneau de la heatmap. La clé
`inv.sector_index_none` est traduite dans les cinq langues, et le marqueur de version passe à `20261201a`.

**Non corrigé, relevé** : la petite courbe de la carte trace les valeurs des pays dans l'ordre de la liste, pas une
série dans le temps ; elle a l'air d'une tendance. Pour un secteur hors heatmap, elle n'est plus tracée. Proposition :
la retirer, ou la remplacer par la répartition des pays.

**Tests** : `test_sector_cards_js.py`, 4 tests. La fonction réelle et ses aides sont extraites du script et exécutées
par node, avec des données en doublure. Sur l'ancien script, les 4 échouent :
- la finance avec deux actifs à +4 % et +8 % affichait « 80 · tension moy. » ;
- un secteur sans pays affichait « 0 » ;
- la mention structurelle manquait ;
- le calcul `50 + avgChg` était dans la fonction.

### 2. Importance d'une histoire de l'Oracle (`event_detector_tasks._classify_importance`)

**Défaut** : les sujets « systémiques » et « structurels » étaient cherchés en sous-chaîne dans les mots-clés et le
libellé de l'histoire :
- « war » se trouvait dans « warn », « toward », « award », « Warsaw » : niveau systémique ;
- « coup » se trouvait dans « beaucoup », « coupe », et « coup » seul est courant en français (coup dur, coup
  d'envoi) : niveau structurel.

Or l'importance fixe la demi-vie de l'histoire (`oracle_db.upsert_event` : 2, 10 ou 30 jours), donc la durée pendant
laquelle elle reste active pour OMEGA.

**Correction** : mots entiers, accents et casse ignorés, par la fonction de motifs du détecteur (`_compile`). « coup »
seul est remplacé par les formes des motifs de la crise politique : coup d'État, tentative de coup d'État, putsch,
military coup, coup attempt, staged a coup.

**Tests** : `test_importance_words.py`, 15 tests (12, puis 3 pour les pluriels après la mesure). Sur l'ancien code, 6
échouent :
- 5 libellés (« warn », « awards », « toward », « beaucoup », « coupe », « coup dur ») étaient classés systémiques ou
  structurels ;
- « Putsch manqué » n'était pas structurel : le mot manquait à la liste.

Les 6 gardes (guerre, war, military coup, coup d'État, ceasefire agreement, nombre d'articles) passent sur l'ancien et
sur le nouveau code.

### 3. Mots faibles du conflit (`_CONFLICT_WEAK`)

**Défaut** : les formes kill, kills, killing, killings, attacked, attacking, tué, tuée, tuées, attaquée et attaquées
manquaient. « Militants attacked a village » ou « Rebels kill 12 » n'étaient pas lus.

**Correction** : ces formes s'ajoutent, toujours faibles : un acteur armé reste exigé. « attaqué » et « attaqués » se
lisaient déjà, puisque sans accent ils s'écrivent comme « attaque » et « attaques ».

**Limite connue** : « attacked » au sens de « critiqué » (« Army chief attacked over budget comments ») est lu comme un
acte, comme l'était déjà « attack ». La mesure dira sa fréquence.

### 4. « Congolese », « congolais »

**Défaut** : la table écrite des gentilés les donnait à la RD Congo. Les gentilés de Wikidata, eux, les classent comme
partagés entre les deux Congo (`world_demonyms.SHARED_DEMONYMS`) ; la table écrite passait avant (règle 8).

**Correction** : ils rejoignent les homonymes (`AMBIGUOUS`, sans pays par défaut). Un autre lieu de l'article
(Kinshasa, Goma, Brazzaville) ou le pays et la langue de l'émetteur tranchent (`EMITTER_LANGUAGES` : RD Congo en
français, swahili et anglais ; Congo en français et anglais). Sinon, aucun pays.

**Tests** (3 et 4) : `test_detector_words_132.py`, 11 tests. Sur l'ancien code, 7 échouent :
- les 4 formes manquantes, en anglais et en français ;
- 3 titres « Congolese » ou « congolais » sans autre lieu, situés en RD Congo.

Les 4 gardes passent : deux verbes sans acteur armé, Kinshasa, Brazzaville.

### Mesure avant la fusion

`commande_mesure_132.sh`, en lecture seule, calcule sur le serveur, avec le code en place et les règles nouvelles posées
en mémoire :
- les articles des 14 jours qui deviennent un conflit par les mots ajoutés ;
- les histoires des 30 jours dont l'importance change ;
- les titres « Congolese » et « congolais » dont le lieu change.

Je l'ai essayée en local sur doublures.

### 5. Message de la page d'accueil (`templates/index.html`, `a4f91bd`)

L'annonce de l'auteur du 08/11/2026 disait le site hors ligne à la fin du mois. Le site reste en ligne jusqu'à
l'expiration du serveur, le 15/12. Elle dit maintenant, en français et en anglais, que le site sera mis hors ligne dans
quelques jours, et que le code source peut être mis à disposition sur demande motivée (recherche, éducation). Ce n'est
pas un changement de méthode : aucune ligne au Journal.

### Entrée du Trade-Bot

Les entrées des deux moteurs changent de la même façon :
- **demi-vie des histoires** de l'Oracle dont le libellé contenait un faux sujet ;
- **histoires de conflit** nées des formes ajoutées ;
- **lieu**, donc pays et zone, des articles « Congolese » sans autre lieu.

La carte de l'Investo-Meter n'est pas une entrée. Bascule : #246, déployée le 01/12/2026 à 21:48:45 CET (20:48:45 UTC,
dossier `20261201-214845`).

### Mesure du 01/12/2026, avant la fusion (`commande_mesure_132.sh`, 76 874 articles des 14 jours)

**Importance** : sur 3 285 histoires des 30 jours, 6 changent de niveau, toutes de structurel à ponctuel.
- **Une correction juste** : « Manifestations agricoles et contre les coupes budgétaires à Bruxelles » (« coup » dans
  « coupes »).
- **Cinq régressions que j'avais introduites** : les histoires « élection » de mot-clé « elections » (Iran, Royaume-Uni,
  Nigeria, Soudan du Sud, Argentine). La recherche en sous-chaîne trouvait « election » dans « elections » ; la lecture en
  mots entiers ne le trouvait plus.

**Corrigé** : les pluriels sont écrits dans les deux listes (elections, élections, referendums, agreements, accords,
treaties, wars, guerres…). Trois tests de plus, dont deux échouent sur `798b9ff`.

**Mots faibles** : 63 articles deviennent un conflit (attacked 21, killing 21, kill 9, kills 9, tué 5, attacking 4,
attaquée 2). Lecture des 60 titres de l'échantillon :
- **environ 35 sont de vrais actes** : Houthis attaquant des ports et une raffinerie saoudiens, navires russes frappés par
  des drones, frappes israéliennes à Gaza (« Israeli strike kills… »), soldats mexicains attaqués ;
- **environ 22 sont faux**, presque tous des **affaires judiciaires** : l'exécution repoussée du tireur de Fort Hood (11
  articles, « killing » vient du rappel des faits de 2009), « Syria jails soldiers over medic's killing », « Israel to
  seek death penalty », « Pas une décision susceptible d'être attaquée » (au sens juridique, deux fois) ;
- **le reste** : « Kill Switches », « Le froid tue plus que la chaleur », une menace conditionnelle (« if key facilities
  are attacked »), deux lettres d'information qui mêlent plusieurs sujets (FirstFT, Daily Memo).

Le procès de Fort Hood aurait formé une histoire de conflit aux États-Unis. **À décider par l'auteur avant la fusion** :
- (a) **une garde judiciaire**, sur le modèle des accidents et des complots (addendum 114) : un conflit lu seulement par un
  terme faible et un acteur armé n'en est pas un quand l'article rapporte une affaire judiciaire (juge, tribunal,
  procès, peine de mort, exécution d'une condamnation ; judge, court, trial, death penalty) ;
- (b) **retirer « killing(s) » et « attaquée(s) »**, qui portent l'essentiel des faux.

Dans les deux cas, « kill switch » est écarté.

**Congo** : 2 titres « Congolese » en 14 jours ; un seul change, et **à tort**. « Africa: Can the Inter-Congolese Dialogue
Address Wazalendo-Linked Violence? » (RD Congo, juste) passe au Congo. Le résumé nomme « Congo », que les tables lisent
comme le Congo-Brazzaville : la confirmation choisit donc le mauvais pays.

C'est un défaut plus ancien. La revue des guerres de novembre montre une histoire « Congo » (CG) faite d'événements de
la RD Congo : « Islamic State group-affiliated rebels kill at least 22 in Congo's eastern region ».

**À décider par l'auteur avant la fusion** : « Congo » seul
- (a) comme Georgia, sans pays sans confirmation par un autre lieu ou par l'émetteur (règle 8) ; perte : les articles de
  la RD Congo qui ne nomment que « Congo » ;
- (b) selon l'usage de chaque langue : en anglais, « Congo » désigne la RD Congo (« Republic of Congo » le Congo) ; en
  français, le Congo, et « RDC » la RD Congo. Cette règle tranche par la langue, ce que la méthode a refusé pour
  Georgia ;
- (c) laisser tel quel, avec le défaut connu.

### Décisions de l'auteur du 01/12/2026 : « 1. (a) 2. (b) »

**1. Garde judiciaire** (`event_detector_tasks._JUDICIAL`, dans `not_an_act`). Un conflit lu seulement par un terme
faible et un acteur armé n'en est pas un quand l'article rapporte une affaire judiciaire : judge, court, court-martial,
trial, sentenced, convicted, jailed, acquitted, verdict, indicted, lawsuit, sued, death penalty, death row, firing squad ;
juge, tribunal, procès, condamné, condamnation, peine de mort, peloton d'exécution, cour d'assises, cour d'appel,
rapporteur public, Conseil d'État, mis en examen, inculpé, acquitté.
- Un terme fort garde le conflit (« Court hears testimony as airstrikes continue »).
- « execution » seul n'y est pas : l'exécution d'otages ou de civils est un acte.
- « kill switch » est retiré du texte, comme une guerre figurée.
- La garde vaut aussi pour les mots faibles anciens (killed, tués…). `commande_mesure_132b.sh` compte les conflits
  qu'elle retire.

**2. « Congo » seul** (`omega_zones.AMBIGUOUS`, `LANGUAGE_USAGE`, `_by_usage`). L'ordre est le suivant :
1. un autre lieu de l'article (Goma, Kinshasa, Brazzaville) ;
2. puis l'émetteur ;
3. puis l'usage de la langue mesurée de l'article : en anglais, la RD Congo (« Republic of Congo » est l'autre) ; en
   français, le Congo (« RDC » est l'autre) ;
4. en langue incertaine, aucun pays.

C'est le seul nom tranché par l'usage d'une langue. Pour Georgia, la méthode refuse la langue, parce que « la Géorgie »
désigne aussi l'État américain en français ; pour Congo, l'usage de chaque presse est établi. « Congolese » et
« congolais » restent tranchés par l'article et l'émetteur seulement.

**Tests** : `test_detector_words_132.py`, 25 tests. Sur `e2c51f6`, 9 échouent :
- les 5 affaires judiciaires relevées par la mesure, et « Kill Switches » : des conflits ;
- « rebels kill at least 22 in Congo's eastern region » et « Inter-Congolese Dialogue » : au Congo-Brazzaville ;
- « Congo » en langue incertaine : au Congo-Brazzaville.

Les gardes passent : actes armés relevés, terme fort dans un article judiciaire, « Republic of Congo », Goma, français.

La langue mesurée est une doublure : langdetect est sur le serveur, pas ici. Contrôle sur le serveur avant la fusion :
`commande_mesure_132b.sh`, essayée en local avec les fichiers de `main` sur doublures.


### Seconde mesure, avant la fusion (01/12/2026, `commande_mesure_132b.sh`, 77 125 articles des 14 jours)

**Mots ajoutés, garde judiciaire comprise** : 45 conflits gagnés (attacked 19, killing 9, kills 9, kill 8, tué 4,
attacking 4), contre 63 sans la garde. Environ 32 sont de vrais actes :
- les Houthis attaquant des ports, une raffinerie et des installations gazières saoudiens ;
- des navires russes frappés par des drones (golfe de Finlande, Libye) ;
- des frappes israéliennes à Gaza ;
- des soldats mexicains attaqués.

**Une dizaine restent faux** :
- deux lettres d'information qui mêlent plusieurs sujets (FirstFT, Daily Memo) ;
- une menace conditionnelle (« Iran warns of destructive response if key facilities are attacked ») ;
- des déclarations diplomatiques (« West pretends… — Russian envoy ») ;
- « Le froid tue plus que la chaleur » ;
- « US and Venezuela to expand military co-operation ».

Ces trois catégories sont à reprendre dans l'audit du détecteur.

**Conflits existants retirés par la garde judiciaire ou par « kill switch »** : 26. Environ 24 n'étaient pas des actes
armés :
- le jugement de la Cour internationale de justice sur le génocide au Myanmar (6 articles) ;
- la peine de mort demandée par Israël (4) ;
- l'exécution repoussée de Fort Hood (3) ;
- des essais d'armes (« Pokhran Trial », « drone wingman trials ») ;
- un procès d'assises, un tribunal de l'ONU.

Deux retraits sont discutables, au Bangladesh (« Violent protests and killings… », la maison de Yunus incendiée) : ce
sont des troubles plutôt que des actes de guerre, et le type « troubles » les lit à part.

**« Congo » seul** : 93 titres ; 25 changent, tous du Congo à la RD Congo, tous en anglais, tous justes : épidémie
d'Ebola, combats dans l'est, mines. Le plus lourd : « Congo Suspends All Cobalt Exports From November 30 », la décision du
premier producteur mondial de cobalt, était située au Congo-Brazzaville. Aucun titre en français ne change.

## Addendum du 01/12/2026 (133) — Revue des chocs de guerre de novembre 2026 (W2e)

Première revue mensuelle du test prospectif des grandes guerres (`protocols/war_channels_prospective.md`). Le test compte
à partir du 16/11/2026 00:00 UTC.

### Lecture

`python -m Flask.modules.archive.war_review 2026-11`, sur le serveur le 01/12/2026 : 71 histoires de conflit et
d'énergie de l'Oracle actives en novembre, 2 236 articles du mois, 284 titres signalés par le tri préalable.

Le bulletin CrisisWatch de novembre n'a pas été lu par la session : le site refuse les lectures automatiques (403), ce
refus est respecté. Les vérifications de l'auteur reposent sur les sources qu'il cite ci-dessous.

### Candidats et décisions de l'auteur (01/12/2026)

1. **Iran → Koweït** (W2a, frappes de drones : 18/11, « Kuwait, Bahrain face new Iran attacks » ; 26/11, deux morts ;
   27/11, ambassadeur iranien convoqué). **Pas un nouveau choc** : une frappe iranienne sur le Koweït le 03/09/2026, 76
   jours avant le 18/11, ouvre la même campagne (W2d : un nouveau choc de la paire exige 90 jours de silence). Une
   autre frappe avait eu lieu le 28/06/2026. Sources de l'auteur :
   - https://www.lesoleil.com/monde/2026/09/03/l-iran-frappe-le-koweit-en-represailles-aux-recents-bombardements-americains-6JFXTIUUNJCBPEUGPIZ5GFE6FE/
   - https://www.lapresse.ca/international/moyen-orient/2026-06-28/l-iran-frappe-le-bahrein-et-le-koweit-en-riposte-aux-attaques-americaines.php
2. **Houthis → route de Suez** (W2b, flux : attaques revendiquées sur le port de Djeddah et deux ports saoudiens, fin
   novembre). **Pas un nouveau choc** : les Houthis ont attaqué des navires civils dans les 90 jours précédents. Source
   de l'auteur :
   - https://www.diplomatie.gouv.fr/fr/presse-et-ressources/decouvrir-et-informer/actualites/arabie-saoudite-attaques-des-houthis-contre-l-arabie-saoudite

### Non retenus, d'après le protocole

- **Houthis → énergie saoudienne** (raffinerie de Rabigh le 22/11, oléoduc Est-Ouest) : même campagne que les attaques
  des 8 et 9/11 ; son choc tombe avant le début du test.
- **Campagnes continues** : Iran → Ormuz (navires touchés depuis octobre), Ukraine ↔ Russie (raffineries, pont de
  Crimée), États-Unis → Iran (Qeshm le 18/11 ; guerre en cours depuis le 28/02/2026), coalition saoudienne → Yémen
  (depuis le 02/11).
- **Iran → Bahreïn** : série commencée vers le 12/11, avant le test ; une frappe sur des forces américaines hors de leur
  sol n'en est pas une.
- **Israël → Gaza**, offensive terrestre du 18/11 : reprise après un cessez-le-feu dans la même guerre, qui relève de
  l'option B.
- **Exclus par les critères** : navires russes frappés à Benghazi et dans le golfe de Finlande (forces hors de leur
  sol ; le golfe de Finlande n'est pas un détroit des routes du LSI) ; Éthiopie → Soudan (ni État doté de l'arme
  nucléaire, ni grand producteur).

### Attribution (remarque de l'auteur)

Depuis mars 2026, la plupart des attaques de drones imputées à l'Iran en Arabie saoudite n'ont pas été revendiquées par
le pouvoir iranien. Le protocole (W2e) retient comme attaquant celui qui revendique l'acte, à défaut celui que désigne
publiquement le gouvernement de la cible ; une attribution non établie laisse la ligne hors du test (règle 8). Une telle
attaque n'est donc inscrite contre l'Iran que si le gouvernement saoudien la lui attribue publiquement.

### Résultat

Aucune inscription pour novembre 2026 : `registers/war_shocks.csv` reste à son en-tête. W2c (entrée en guerre mesurée)
ne s'inscrit pas : il se calcule à la lecture.

### Défauts de données vus pendant la revue (pour les audits)

- **Histoires en double selon la langue du nom de lieu** : « Crimea » et « Crimée » créées les 16 et 17/11, « Hormuz »
  et « Strait of Hormuz » ; plus anciennes, Israel/Israël, Russia/Russie, Sudan/Soudan, Iraq/Irak, RDC/RD Congo.
- **Fausses histoires de conflit** :
  - États-Unis : un enlèvement, un U-boot de 1944, le lithium ;
  - Liban : la solitude des aînés, Starlink ;
  - Royaume-Uni : Nvidia, la Royal Navy ;
  - Égypte : la liberté de la presse ;
  - Émirats : des négociations de paix ;
  - Pologne : la fusillade de Cracovie.
- **L'histoire « Congo » (CG) est faite d'événements de la RD Congo.** L'addendum 132 corrige la lecture pour la
  suite, pas les histoires passées.

## Addendum du 01/12/2026 (134) — Audit du Trade-Bot : aucune lecture ne distingue les actifs mieux que le hasard

Question de l'auteur (01/12/2026) : le Trade-Bot perd de l'argent et ses résultats ressemblent à ceux du hasard, alors
que les éléments du logiciel, et le travail sur les chaînes causales d'OMEGA, devraient le placer au-dessus. Aucun
moteur n'est changé par cet addendum : il consigne les mesures.

### Matériaux

- Exports du 01/12/2026 : `tradebot_recommendations` (6 438 décisions, du 03/09 au 01/12) et `tradebot_audit` (4 643
  événements).
- Bulletin d'OMEGA publié le 29/11/2026 (`tradebot:omega:bulletin`, 2 690 scans du 01/10 au 29/11).
- Trois commandes en lecture seule, lancées par l'auteur sur le serveur le 01/12/2026 (leur en-tête porte par erreur la
  date du 02/12) : `commande_audit_tradebot_134.sh` (rejeu de l'archive des observations, chaque lecture notée à part),
  `commande_rapprochement_134b.sh` (les mêmes paris notés de quatre façons), `commande_relatif_134c.sh` (rendement
  comparé à celui des pairs). Notation commune : celle du bulletin (premier appel du jour par actif, entrée à la clôture
  de la séance qui suit, fenêtres sans recouvrement).

### 1. Les exports (évaluation de production : prix de la décision → cours à 3, 7 ou 14 jours selon la couche)

| Positions closes | Nombre | Résultat |
|---|---|---|
| v1, toute la période | 78 | +1 202 |
| v2, toute la période | 65 | −1 324 |
| v1, depuis le 14/10 | 41 | +1 432 |
| v2, depuis le 14/10 | 32 | −321 |

- Les paris d'une même journée vont dans le même sens à 93-95 %, jusqu'à 31 le même jour : un pari par jour, répété sur
  des dizaines d'actifs, plutôt qu'une lecture actif par actif. Depuis le 14/10, les deux livres vendent 88 à 92 % du
  temps.
- Les 24 sorties du v2 sur retournement du signal (25 % gagnantes, médiane d'un jour) datent toutes d'avant la v2.2
  (14/10), quand la conviction n'était pas lissée ; il n'y en a plus depuis.
- Depuis le 14/10, 31 des 33 positions du v2 s'ouvrent dans la couche rapide (horizon de 3 à 5 jours) : l'accélération
  en période volatile raccourcit l'horizon à celui de cette couche.

### 2. Le rejeu de l'archive, en notation brute (commande 134)

| Lecture | Notés | Réussite | Hasard (p) |
|---|---|---|---|
| OMEGA, direction complète (sens du v1) | 230 | 63,0 % | 0,00005 |
| OMEGA, direction « intelligence » (entrée du v2) | 229 | 57,2 % | 0,02 |
| Paris du v2 rejoué avec OMEGA | 74 | 67,6 % | 0,002 |
| Paris du v2 rejoué sans OMEGA (tables seules) | 69 | 52,2 % | 0,40 |
| Régime de risque (tables du v2) | 383 | 41,8 % | (≤) 0,001 |
| Témoin « toujours acheter » | 418 | 40,0 % | — |

Le bulletin du 29/11 donne le verdict « critère atteint » à la couche rapide (57 % sur 182 appréciations ; tables 50 %
sur 142 d'entre elles).

### 3. Le rapprochement (commande 134b, 155 paris enregistrés depuis le 14/10)

| Mêmes paris, mesurés… | v1 (80) | v2 (75) |
|---|---|---|
| Évaluation de production | 52,5 % | 41,3 % |
| Clôture suivante → horizon de production | 52,5 % | 50,7 % |
| Clôture suivante → h* (bulletin) | 63,7 % | 65,3 % |

L'heure d'entrée compte peu ; l'horizon fait l'écart. Le h* médian de 10 séances est la durée nominale de la couche
moyenne : la base d'inertie n'a un h* mesuré que pour 1 actif sur 112 (commande 134c).

### 4. La mesure relative (commande 134c) : contre la moyenne des autres actifs du même domaine, mêmes dates

| Lecture | Part de baisse (h*) | Brut à h* | Relatif à 3 séances | Relatif à 5 séances | Relatif à h* |
|---|---|---|---|---|---|
| OMEGA, direction complète | 82 % | 63,0 % | 52,6 % | 48,1 % | 53,1 % |
| OMEGA, direction « intelligence » | 75 % | 57,2 % | 52,3 % | 50,2 % | 53,1 % |
| Paris du v2 rejoué | 77 % | 67,6 % | 49,5 % | 48,9 % | 53,4 % |
| Tables du v2 | 53 % | 55,3 % | 51,4 % | 52,3 % | 51,4 % |
| Régime de risque | 43 % | 41,8 % | 50,4 % | 49,8 % | 48,9 % |
| Paris v1 enregistrés | 89 % | 58,1 % | 50,4 % | 45,4 % | 47,5 % |
| Paris v2 enregistrés | 98 % | 60,7 % | 52,9 % | 46,9 % | 43,6 % |
| Témoin « toujours acheter » | 0 % | 40,0 % | 51,4 % | 54,2 % | 52,4 % |

Aucune lecture n'a de réussite relative significative (p ≥ 0,13 au-dessus, p ≥ 0,21 au-dessous). Le témoin, lui,
atteint 54,2 % à 5 séances (p 0,03) : la référence de la mesure relative est vers 52 % plutôt que 50 %, car l'actif
médian bat la moyenne de ses pairs quand les rendements sont dissymétriques.

### Conclusion

Sur sept semaines, aucune lecture du système (OMEGA, les tables, une contribution, les paris enregistrés) ne dit mieux
que le hasard quel actif fera mieux que ses pairs, à 3 séances, à 5 ou à h*. La réussite brute d'OMEGA et des paris
vient de leur part de ventes (72 à 98 %) dans une période où les cours ont surtout baissé (le témoin d'achat ne réussit
que 40 à 45 %) : elle croît avec l'horizon comme la baisse elle-même. Le Trade-Bot fait un seul pari, « la tension fait
baisser », et non une sélection d'actifs. Ce pari d'ensemble ne se juge pas sur sept semaines d'un seul climat : il y
faudrait de nombreux épisodes de hausse et de baisse. Le régime de risque, sous le hasard en brut (42 %), est au hasard
en relatif : il annonçait la hausse un peu plus d'une fois sur deux dans une période de baisse.

### Erreurs de la session, corrigées en chemin

- Le premier compte rendu (exports seuls) disait le v2 « pire que le hasard » : la mesure relative ne le confirme pas
  (43,6 % à h*, p(≤) 0,21).
- Le deuxième disait que les positions fermaient avant l'horizon où les paris sont justes : la réussite à h* venait de
  la baisse des cours. Garder les positions plus longtemps n'aurait fait qu'allonger le pari sur la tendance.
- Dans la commande 134b, la colonne « décision → horizon de production » mêle des prix bruts et des clôtures ajustées :
  la division d'ITA y fait passer trois ventes du v2 à +66 %. Les deux autres colonnes n'utilisent que les clôtures
  archivées.
- Une hypothèse d'ordres différés exécutés à contresens a été écartée : aucune position ouverte à l'ouverture suivante
  ne s'est retournée.

### Défauts relevés (non corrigés)

1. **Évaluation de production, chemin des évaluations en retard** (`tradebot_tasks._HorizonCloses`) : le cours est relu
   dans l'historique yfinance sous le premier ticker du registre, sinon sous le nom de l'actif, avec des clôtures
   ajustées des divisions. Exemples : maïs, décision sur le contrat à terme (454), évaluation sur l'ETF CORN (17,22) ;
   ITA, divisé par 3 entre le 19/10 et le 10/11 ; SOXX (472 → 136), à vérifier. Cela touche surtout les HOLD et WATCH ;
   15 paris BUY/SELL sont passés par ce chemin.
2. **Le critère du bulletin d'OMEGA** (protocole du 14/10) compare la réussite à 50 % et aux tables, sans neutraliser la
   tendance des cours : le « critère atteint » du 29/11 s'explique par la part de ventes. Le changer, c'est écrire un
   nouveau protocole, daté (décision de l'auteur).
3. **34 des 112 actifs suivis n'ont pas de clôtures archivées** : ils ne sont pas notés, et le v2 n'a pas de rythme pour
   eux.
4. **h* mesuré pour 1 actif sur 112** : les horizons « au rythme de l'actif » sont, pour les autres, des durées
   nominales de couche. C'est cohérent avec des cours sans persistance mesurable ; la méthodologie le dira à la
   prochaine réécriture de la section.

Doublures : les trois commandes ont été essayées en local sur une archive simulée (celle du test du bulletin) et des
clôtures construites ; elles n'y prouvent que la logique. Les chiffres ci-dessus sont ceux du serveur.

Aucune entrée des moteurs ne change : pas de bascule à dater. La suite (revue du module) est soumise à l'auteur.

## Addendum du 02/12/2026 (135) — Classement relatif d'OMEGA : critère atteint, porté par un contraste entre secteurs

Point 1 de la revue du Trade-Bot (décision de l'auteur du 01/12/2026, après l'addendum 134) : faire de la sélection
relative des actifs par OMEGA le cœur du Trade-Bot. Avant d'y construire quoi que ce soit, une étude mesure si le
classement d'OMEGA départage les actifs d'un même domaine.

### Protocole, fixé avant tout calcul

`Flask/modules/tradebot/protocols/relative_ranking_omega.md`, validé par l'auteur point par point le 01/12/2026 :
- direction « intelligence » d'OMEGA ;
- note signée (sens × force, plafonnée à 1), 0 pour une appréciation sans sens net ;
- horizon aligné sur la distance du choc dans le graphe (rapide 3 séances, moyenne 5, lente 10 ; proposition de
  l'auteur, retenue par la session), rendements rapportés à la volatilité propre de l'actif ;
- IC de Spearman par coupe quotidienne, moyenne des coupes ;
- permutation des étiquettes d'actifs, la même sur toute la période (5 000 tirages) ;
- critère : p < 0,05 et écart net positif (tiers le mieux noté acheté, tiers le moins bien noté vendu, coûts du modèle
  c1).

Chronologie des commits (UTC, 01/12/2026), qui montre l'ordre :

| Commit | Heure | Contenu |
|---|---|---|
| `b20c648` | 23:12:18 | Protocole fixé |
| `b89aca3` | 23:13:35 | Correction avant calcul (ci-dessous) |
| `cf7d1ff` | 23:13:44 | Heure exacte de la correction |
| `b2f4733` | 23:16:35 | Module `relative_ranking_study.py` et 12 tests sur doublures |
| `e6cb482` | 23:17:43 | Correction de l'affichage (ci-dessous) |

Le calcul a été lancé après `e6cb482`, sur l'export du 01/12/2026 (branche `dev/donnees-revue-tradebot`).

**Correction avant calcul.** Jusqu'à la v2.3 (21/10), le champ archivé `assets` portait la direction complète, non la
direction « intelligence » : celle-ci n'existe séparément que dans les scans qui portent `assets_full`, depuis le 22/10.
L'étude commence donc le 22/10. **La même erreur touche la commande de l'addendum 134** : sa ligne « OMEGA,
direction intelligence » mêlait les deux directions avant le 22/10.

**Correction de l'affichage.** Un premier lancement est allé au bout du calcul, mais l'affichage a planté (une strate
avait un IC sans tiers complet) avant d'imprimer quoi que ce soit : aucun résultat n'a été vu. Le défaut est corrigé,
avec un test qui échoue sur le code d'avant.

### Résultat (lecture principale)

`python -m Flask.modules.tradebot.relative_ranking_study <export>` : 42 jours lus, 32 coupes utilisables (du 23/10 au
23/11 ; les fenêtres doivent se fermer avant le 01/12), 67 actions, 58 actions par coupe en moyenne.

| IC moyen | p (5 000 tirages) | Écart brut | Écart net (c1) | Verdict |
|---|---|---|---|---|
| +0,118 | 0,0044 | +1,12 % | +0,39 % | **critère atteint** |

Variantes (descriptives, sans critère ; p sur 1 000 tirages) :

| Variante | Coupes | IC moyen | p | Écart net |
|---|---|---|---|---|
| Horizon uniforme 3 séances | 32 | +0,097 | 0,007 | +1,80 % |
| Horizon uniforme 5 séances | 28 | +0,090 | 0,026 | +1,00 % |
| Horizon uniforme 10 séances | 21 | +0,062 | 0,155 | +2,28 % |
| Sans les notes 0 | 18 | +0,090 | 0,170 | +1,82 % |
| Direction complète (sens du v1) | 31 | +0,068 | 0,041 | +0,52 % |
| Matières premières | 0 | — (7 actifs, moins de 10 par coupe) | — | — |

Strates par nature de la source principale (sans test) : pays, 12 coupes, IC −0,04 ; secteur, 3 coupes, +0,47 ;
substitution, 2 coupes, +0,35 ; approvisionnement, cours, autre : aucune coupe utilisable.

### Contrôles faits APRÈS le résultat (descriptifs, sans valeur de test)

Calculés d'abord par un script de la session, puis intégrés au module (`--controls`, testés sur doublure), qui retrouve
les mêmes valeurs.

1. **Pas un effet de momentum.** La note suit un peu le mouvement passé (corrélation +0,21), mais le mouvement passé
   seul ne prédit rien (IC −0,04). À mouvement passé égal, l'IC de la note reste à +0,13.
2. **Un contraste entre secteurs.** IC entre les secteurs (notes et rendements moyens de chaque secteur) : +0,145 ; IC à
   l'intérieur d'un même secteur : +0,018. OMEGA ne départage pas les actifs d'un même secteur. Sans la défense, l'IC
   tombe à +0,042 (22 coupes) ; sans les semi-conducteurs, à +0,088 ; sans aucun autre secteur, il reste entre +0,12 et
   +0,14.
3. **Défense contre semi-conducteurs.**
   - Le tiers haut est presque toujours la défense : ITA 25 coupes sur 32, BA, LMT, NOC, RTX 24, GD 23. Note moyenne de
     la défense +0,39 ; rendement rapporté −0,10.
   - Le tiers bas est d'abord les semi-conducteurs : AMAT, INTC 20 coupes, AMD, GFS 19, ASML 15. Note moyenne −0,62 ;
     rendement rapporté −1,06.

   La défense n'a pas monté : elle a moins baissé que les secteurs qu'OMEGA voyait menacés.
4. **Dans le temps.** Première moitié (23/10 au 07/11) : IC +0,076. Seconde moitié (08/11 au 23/11) : +0,161. Par
   semaine : +0,02, +0,13, 0,00, +0,11, +0,26, +0,20.
5. **Les notes.** Sur l'ensemble des paires, 70 % sont nulles, 22 % négatives, 8 % positives.

### Lecture

Le critère fixé d'avance est atteint : sur cette période, le classement d'OMEGA porte une information relative.
L'information n'est pas actif par actif. Elle est entre secteurs, et elle tient pour l'essentiel à deux paris
persistants qui relèvent bien de la lecture géopolitique : les guerres en cours favorisent la défense, la menace sur
Taïwan et la Chine pèse sur les semi-conducteurs.

La permutation suppose les actions interchangeables. Or elles bougent par secteur, et la note d'un secteur reste la même
tout le mois. La preuve réelle ressemble donc davantage à deux bons paris sectoriels sur un mois qu'à 67 actions sur 32
jours : le p de 0,0044 surestime la force de la preuve.

Ce n'est pas un échantillon neuf (même période que l'addendum 134). Conformément au protocole (R9), le résultat doit se
confirmer sur des données postérieures, qui n'existeront qu'à la réactivation du site.

### Erreurs et défauts de la session

- La ligne « OMEGA, direction intelligence » de l'addendum 134 mêlait les deux directions avant le 22/10 (voir
  ci-dessus) ; ses conclusions sur le sens d'OMEGA ne changent pas (direction complète au hasard aussi en relatif).
- Une doublure de test annonçait un IC de 0,3 et en donnait 0,755 : le test a échoué pour une mauvaise raison. La
  doublure est corrigée (IC 0,329) ; l'assertion est inchangée.
- Contrôle de la permutation sur cette doublure : p 0,163 avec la permutation des étiquettes sur toute la période,
  contre 0,0 avec un tirage indépendant par jour, qui compte trente fois la même preuve.

Aucune entrée des moteurs ne change : pas de bascule à dater. La conception du Trade-Bot relatif (R9) est soumise à
l'auteur.

## Addendum du 02/12/2026 (136) — Livre « secteurs » : protocole, module et rejeu de développement

Suite de l'addendum 135. L'auteur retient, le 02/12/2026, la rotation entre secteurs : acheter les secteurs qu'OMEGA
voit favorisés, vendre ceux qu'il voit menacés, à montants égaux, « pour rester dans l'esprit de l'architecture et
laisser le plus de latitude possible à OMEGA ».

### Protocole (`Flask/modules/tradebot/protocols/sector_rotation_omega.md`, fixé le 02/12/2026)

Validé par l'auteur point par point :
- **Paniers** : les secteurs du registre d'au moins 3 actions, à poids égal ; un ETF de secteur compte pour une valeur.
  Au 01/12, 9 secteurs : énergie, métaux, semi-conducteurs, défense, agriculture, finance, santé, consommation,
  « rare ».
- **Note d'un secteur** : la moyenne des notes d'OMEGA (direction « intelligence ») de ses actions.
- **Mises** : la mise sur un secteur est égale à sa note ; l'exposition nette est couverte par le marché mondial (ACWI).
- **Rythme** : rotation complète tous les 5 jours de séance, et déclencheur à 0,25 entre deux rotations.
- **Validation** : prospective, sur 26 semaines après la réactivation du site. Test par permutation des secteurs ;
  critère p < 0,05 et résultat net positif.

**Erreur de la session, corrigée avant toute donnée de validation.** La première version couvrait l'exposition nette par
le panier de nos propres secteurs. La session l'avait présentée comme différente de « l'écart à la moyenne ». Elle lui
est identique : chaque secteur y vaut sa note moins la moyenne des notes, et un secteur à 0 était acheté quand la
plupart des notes étaient négatives. C'est le risque de contagion que l'auteur avait signalé. L'auteur a retenu la
couverture par ACWI le 02/12/2026 (commit `5df3954`).

### Module (`sector_book.py`) et deux cas non prévus

Le module est pur et testé (10 tests sur doublures calculées à la main). Deux cas, que le protocole ne prévoit pas, sont
tranchés par la règle existante « sans effet de levier » (modèle de coûts). Dans ces deux cas, le déclencheur provoque
une rotation complète :
- **déclencheur sans échelle** : la dernière rotation n'avait aucune position, et la pondération ne peut pas être
  calculée ;
- **déclencheur au-delà du capital** : une échelle fixée sur des notes faibles porterait l'exposition brute au-delà du
  capital (jusqu'à 12 fois dans le test).

### Rejeu de développement (`sector_book_replay.py`, export du 01/12/2026, sans valeur de preuve)

L'export n'a que des clôtures quotidiennes : l'exécution s'y fait à la clôture de la séance qui suit le jour du scan.
En production, l'ordre s'exécute au cours du moment, ou à l'ouverture suivante. Période : 1 913 scans, du 22/10 au
01/12.

| | Avec déclencheur (protocole) | Rotation hebdomadaire seule |
|---|---|---|
| Rotations hebdomadaires | 5 | 6 |
| Déclencheurs | 159, dont 14 devenus rotations complètes | — |
| Transactions | 684 | 218 |
| Rotation du capital | 8,8 fois | 3,2 fois |
| Brut | +3,84 % | +3,16 % |
| Frais et glissement | −1,32 % | −0,48 % |
| Emprunt | −0,20 % | −0,30 % |
| Net | +2,32 % | +2,38 % |

Les positions ouvertes en fin de rejeu sont évaluées à la dernière clôture, sans coût de sortie. Le gain vient surtout
des ventes de semi-conducteurs (+2,77 % net avec déclencheur) ; la couverture ACWI coûte −1,08 %. IC des rotations
hebdomadaires (descriptif) : 3 rotations notées, +0,08 en moyenne.

**Ce que cela dit de l'entrée.** D'un scan à l'autre, les notes de secteur sautent de 0,25 ou plus 275 fois en six
semaines, alors que les renversements hausse/baisse d'une valeur sont rares (81 sur environ 198 000 paires). Les sauts
viennent d'appréciations qui passent de « sans sens » à « un sens », souvent pour plusieurs valeurs d'un secteur à la
fois. Ils durent : 8 h en médiane, 37 h au 75e centile ; 12 % seulement reviennent au scan suivant. Le déclencheur
réagit donc à de vrais changements de vue d'OMEGA, plusieurs fois par jour ; il fait ce que le protocole lui demande.
Sur cette période, il n'apporte rien et coûte presque trois fois plus.

**Décision.** Le protocole n'est pas modifié sur la foi de ce rejeu : choisir après avoir vu ces résultats serait
ajuster le livre sur la période déjà lue. La validation prospective publie déjà le livre sans déclencheur à titre
descriptif (S6) ; c'est là que l'apport du déclencheur se jugera.

### Branchement (mode fantôme)

Décisions de l'auteur du 02/12/2026, inscrites au protocole (S5, correction datée) :
- **Concentration** : les plafonds par position des autres livres ne s'appliquent pas à un livre de paniers ; le risque
  est borné par construction, et le disjoncteur s'applique.
- **Ajustements** : un ajustement ne négocie que l'écart entre la position et sa cible.
- **Déploiement** : avant le 15/12, pour vérifier la mécanique en conditions réelles (sans compter pour la validation).

Mise en œuvre :
- `sector_live.py` (module pur, 8 tests) : registre en valeur propre au livre, marquage aux cours frais, emprunt des
  ventes, ajustement du seul écart, exécution au cours du moment (place ouverte, cours de la séance en cours) ou à
  l'ouverture suivante, disjoncteur de 10 % et pause de 24 h.
- `Flask/tasks/tradebot_sector_tasks.py` (tâche `geopol.tradebot.sector_step`, 4 tests sur doublures) : lancée par le
  scan périodique après le carnet v2 ; état dans la table `tradebot_sector_book` ; journal `shadow_sector_*` dans
  `tradebot_audit_log` (livre « sectors ») ; courbe de valeur `tradebot:portfolio:sectors:equity_history` ; verrou Redis
  contre deux pas simultanés.
- Couverture ACWI : cours du cache s'il existe, sinon ouverture de la séance suivante (archive, puis barre quotidienne
  yFinance). Hors du registre, ACWI peut manquer au cache des cours : sa dernière clôture archivée (au plus une séance
  de retard) sert alors à le réévaluer. Défaut trouvé en relisant le branchement, avant tout déploiement : sans ce
  secours, la couverture restait figée à son prix d'exécution et son résultat n'entrait jamais dans le livre (test
  ajouté, qui échoue sur la version d'avant). Séances écoulées : jours ouvrés de la place américaine
  (`market_hours`, jours fériés non tabulés).
- Méthodologie : §6.10 et ligne du Journal du 2026-12-02.

La comptabilité des livres v1 et v2 et les entrées de leurs moteurs ne changent pas. Pas de bascule à dater : le livre
« secteurs » n'entre dans aucun autre moteur.

**Déploiement** : #247, fusionnée le 02/12/2026 à 02:30:17 CET, déployée à 02:30:26 CET (01:30:26 UTC, dossier
`20261202-023026`). Le livre commence au premier scan périodique qui suit le redémarrage. Ses semaines jusqu'à
l'expiration du serveur contrôlent la mécanique ; elles ne comptent pas pour la validation (S6). Preuves : CI verte
sur `b2291ee` ; suite complète locale sur la même tête, 4 760 réussis, 67 sautés.

### Défaut relevé (antérieur, non corrigé)

Le disjoncteur des livres v1 et v2 (`risk_manager.check_circuit_breaker`) se désactive après 24 heures, mais le plus
haut du portefeuille n'est jamais remis à la valeur du moment. Après un recul de 10 % qui a tout fermé, aucune position
ne peut combler l'écart : au scan suivant la désactivation, le disjoncteur se réarme et ferme ce qui vient de s'ouvrir.
Le livre « secteurs » repart, lui, de la valeur du moment. La correction pour les livres v1 et v2 est soumise à
l'auteur : elle change leur fonctionnement pendant la période fantôme.

## Addendum du 02/12/2026 (137) — Livre « secteurs », premier jour : marquage à un cours antérieur à l'exécution

Relevés de l'auteur du 02/12/2026 au soir (commandes A1 et A2 de `ETAT_AVANCEMENT.md`), un défaut trouvé en les lisant,
et sa correction.

### Livre « secteurs » (commande A1, état de 22:00:17 CET)

- **Première rotation** hebdomadaire au scan de 03:00:19 CET :
  - 30 ordres différés à l'ouverture ;
  - 2 exécutés au cours du moment, sur une place ouverte à cette heure ;
  - 30 exécutions dans la journée, la dernière à 18:00:17 CET.
- **Aucun incident** : ni déclencheur, ni actif sans séance, ni disjoncteur.
- **Notes de secteur** : défense +0,950, semi-conducteurs −0,826, agriculture +0,143, métaux +0,023, les cinq autres à 0.
- **Échelle** 0,4482 ; **poids** : défense +0,4258, semi-conducteurs −0,3701, agriculture +0,0639, métaux +0,0103,
  ACWI −0,1299.
- **Contrôle à la main** : 1 / (Σ|notes| 1,9411 + |net| 0,2899) = 0,4482 ; exposition brute 1,0 ; couverture
  = −net × échelle.
- **32 positions**, aucun ordre en attente.
- **Valeur** 99 952,22 : résultat brut +104,80, frais −150,03, emprunt −2,56. Plus haut 100 690,97.
- **Prochaine rotation hebdomadaire** : au premier scan qui suit l'ouverture de New York le mercredi 09/12, cinquième
  séance après celle du 02/12 (`market_hours.last_session_date`, jours fériés non tabulés).

### Défaut : une position réévaluée à un cours antérieur à son exécution

`sector_live.mark` réévaluait chaque position au cours que lui donnait la tâche, sans regarder de quelle séance il était.
Deux sources peuvent servir, après l'ouverture, un cours de la veille :
- **le cache des cours** tient la clôture de la veille pour fraîche (au plus une séance manquante, addendum 120) tant
  qu'il n'est pas rafraîchi ;
- **l'archive des cours**, qui réévalue la couverture ACWI hors du cache, n'écrit la clôture d'une séance que la nuit
  suivante (`archive-daily-prices`, 00:50 UTC). Le jour de son exécution, ACWI est donc réévalué à la clôture du 01/12,
  alors qu'il a été exécuté à l'ouverture du 02/12 (barre quotidienne yFinance).

**Effet.** L'écart entre l'ouverture et la clôture de la veille entre à l'envers dans la valeur du livre, jusqu'au
premier cours de la bonne séance. Le résultat se corrige ensuite de lui-même, mais le plus haut peut garder l'erreur :
c'est lui qui sert de référence au disjoncteur.

**Ce qui n'est pas établi.** Pour ACWI, le défaut découle du calendrier de l'archive ; pour les autres positions, il
dépend du moment où le cache a été rafraîchi. Rien ne dit encore si le plus haut du 02/12 (100 690,97, soit +0,69 %)
vient de ce défaut ou des cours : la commande de contrôle le mesure.

**Correction** (`sector_live.py`, `Flask/tasks/tradebot_sector_tasks.py`) :
- chaque cours porte sa séance : `as_of` du cache, ou jour de la clôture archivée ;
- chaque position porte la séance de son exécution, puis celle de son dernier cours ;
- un cours d'une séance antérieure, ou de séance inconnue, laisse la position à son prix ;
- une position de l'état actuel, enregistrée sans séance, est réévaluée comme avant, puis datée à son premier cours.

**Tests.** Deux tests ajoutés ; chacun échoue sur l'ancien code à cause du défaut :
- `test_sector_live.test_a_fill_at_the_opening_is_never_marked_back_to_the_previous_close` : 100 au lieu de 120 ;
- `test_sector_tasks.test_the_world_hedge_filled_at_the_opening_is_not_marked_back_to_the_close_archived_the_night_before` :
  100 au lieu de 101. Ce test reprend le calendrier de la production : archive écrite la nuit, ouverture lue dans
  yFinance.

**Assertion renforcée** : `test_closed_markets_defer_to_the_next_opening_price` vérifie aussi la séance de l'exécution,
champ nouveau de la position. Doublures : cours, séances, archive ; elles ne disent rien des cours du serveur.

**Méthodologie** : §6.10 (Execution and ledger) et une ligne au Journal du 2026-12-02.

**Contrôle sur le serveur** : `commande_premier_jour_secteurs_137.sh`, en lecture seule. Elle donne :
- chaque exécution ;
- la clôture de la séance précédente de chaque actif, et l'erreur que le défaut a pu produire, par position et au
  total ;
- la séance du cours servi maintenant, comparée à celle de l'exécution ;
- la courbe de valeur, point par point, avec son plus haut.

Essayée en local sur doublures (base, Redis, archive, cache), elle ne prouve que le calcul.

**Plus haut.** La correction ne réécrit pas l'état : si la commande montre que le plus haut vient du défaut, le remettre
à la valeur du moment sera une écriture de l'état, à décider par l'auteur. Le disjoncteur est à 10 % : un écart de 0,7 %
sur sa référence ne change rien à court terme.

Aucune entrée des moteurs v1 et v2 ne change : pas de bascule à dater. La période du livre « secteurs » jusqu'au 15/12
contrôle la mécanique et ne compte pas pour la validation (protocole, S6).

### Signaux faibles (commande A2, état publié le 02/12/2026 à 20:52:29 UTC)

- **Jour en cours** : la clé `today_incomplete` existe et est vide pour les parts de presse (secteurs, thèmes). Le 02/12
  est lu, ce qui est attendu à cette heure : la journée est presque complète. L'effet de la règle le matin reste à
  observer (08/12, avant 12:00 UTC).
- **Secteurs** : les huit sont lus le 02/12, sans niveau ; écarts de −1,70 (technologies) à +1,30 (métaux).
- **Événements des 60 derniers jours, jours terminés** : 321, dont 318 confirmés par la journée complète. Le 30/11
  (addendum 130), les parts de thèmes comptaient 230 non confirmés sur 303, et `sys.omega_new_nodes` 37 sur 37 : ces
  événements ont quitté la table (retraits des addenda 130 et 131, retrait automatique à chaque passage).
- **Trois non confirmés restent** :
  - `med.theme_share` transition énergétique, 26/11 et 27/11 : écrits extrêmes, relus actifs (z 4,97 et 2,69). Même sens,
    niveau plus bas : le critère de l'addendum 131 les garde, comme prévu.
  - `med.tone` tensions États-Unis, 20/11 : écrit extrême (z 4,21), relu sans niveau (z 2,49, sous le seuil de 2,5). Il
    n'était pas parmi les 11 retirés le 01/12 : sa relecture a donc changé depuis. Valeur écrite −0,312, valeur
    actuelle −0,408. La série du 20/11 ou celles des jours de sa référence ont été révisées ; laquelle, ce relevé ne le
    dit pas.
- **Décision** : rien à retirer maintenant. L'écart au seuil est de 0,01 sur une série encore révisée, et l'événement a
  12 jours. `commande_retrait_actifs_131.sh` le retirerait s'il est encore sans niveau au relevé du 08/12.

**Fusion** : #248, le 03/12/2026 à 01:00:23 CET (00:00:23 UTC, `a6cd43c`). **Déploiement** : le 03/12/2026 à 15:15:45
CET (14:15:45 UTC, dossier `20261203-151545`). Preuves : CI verte sur `198656f` ; suite complète locale sur la même tête, 4 762 réussis,
67 sautés.

## Addendum du 03/12/2026 (138) — Décisions de l'auteur sur la revue du Trade-Bot

Réponses de l'auteur, dans la nuit du 02 au 03/12/2026, aux décisions en attente de l'addendum 137 et aux questions
ouvertes de l'addendum 134. Aucune ne change encore une entrée des moteurs.

1. **Plus haut du livre « secteurs »** : oui. Il est remis à la valeur du moment si la commande A3 montre qu'il vient du
   marquage à un cours antérieur à l'exécution. Commande : `commande_remise_plus_haut_137.sh` (A4 de
   `ETAT_AVANCEMENT.md`), d'abord en aperçu, puis avec `APPLIQUER=1`. Elle écrit sous le verrou du livre, ne change que
   le plus haut, et consigne l'ancien au journal (`shadow_sector_peak_reset`). Essayée sur un PostgreSQL 16 et un Redis
   locaux, jetables : l'aperçu n'écrit rien, un pas en cours l'arrête, l'écriture ne touche que le plus haut, une relance
   ne fait rien, le verrou est libéré.
2. **Disjoncteur des livres v1 et v2** : vu ; à traiter en fin de période si le temps le permet. Précision donnée à
   l'auteur : le défaut est de logique, il ne dépend d'aucun quota d'API.
3. **Critère du bulletin d'OMEGA** : à étudier ensemble.
4. **Questions ouvertes de la revue** :
   - **Le pari d'ensemble « la tension fait baisser » se mesure à part.** Hypothèse de l'auteur, à critiquer ensemble :
     la tension provoque de fortes baisses sectorielles, pas nécessairement d'ensemble. Une baisse d'ensemble relève
     plutôt d'un fort retournement de marché, d'un changement de régime au cours d'une crise, ou d'une recherche de
     couverture facile à détecter. Piste proposée : le livre « secteurs » est neutre au marché par sa couverture ; le
     pari d'ensemble peut se mesurer comme un pari distinct sur la direction d'ACWI. Il demande de nombreux épisodes, et
     un protocole écrit d'abord.
   - **La mesure relative est l'étalon par défaut**, du bulletin d'OMEGA comme des statistiques de production.
   - **Avance ou retard des lectures.** Rappel d'intention de l'auteur : les cycles alternent croissance et
     réajustements ; inflation, taux et chocs politiques ou géostratégiques peuvent mettre fin à une hausse prolongée et
     entraîner des corrections. Ce sont les indicateurs que le système cherche à exploiter pour situer ces cycles, en
     s'appuyant sur la cliodynamique. La question porte donc sur l'inertie et ses conséquences, qui sont sectorielles :
     par causalité, une lecture en avance peut aussi bien annoncer un mouvement que décrire celui qui vient d'avoir lieu.
     Conséquence pour la mesure : par secteur et par horizon, sur la poursuite du mouvement après la lecture.
   - **Qui fixe le sens de chaque pari, et ce que deviennent les tables du v2** : à voir ensemble. Une note
     d'information est à préparer : comment chaque moteur fixe le sens aujourd'hui, avec quels poids, ce que contiennent
     les tables, et ce que chaque contribution a mesuré.
   - **Changements ou niveaux** : la question reste ouverte.

**Plan retenu par l'auteur** :
1. le plan de veille, avant le 15/12 ;
2. une séance de correction des défauts relevés, prioritaire s'ils empêchent le plein fonctionnement :
   - évaluation de production (ticker de repli, divisions d'actions) ;
   - actifs sans clôtures archivées ;
   - jours fériés ;
   - disjoncteur v1/v2, si le temps le permet ;
3. le reste, s'il reste du temps.

Le polissage graphique se fait dans une autre conversation.

## Addendum du 03/12/2026 (139) — Livre « secteurs » : relevé du premier jour, un déclencheur sur la défense, ACWI hors du cache

Relevé de l'auteur du 03/12/2026 vers 20:00 CET : commande A3 (`commande_premier_jour_secteurs_137.sh`), et aperçu de
la remise du plus haut (A4), sans écriture. La #248 est déployée le 03/12/2026 à 15:15:45 CET (14:15:45 UTC, dossier
`20261203-151545`), un quart d'heure avant les exécutions de l'ouverture de New York.

### 1. Les exécutions du 02/12

Paniers lus dans le journal :
- défense, 6 valeurs : BA, ITA, LMT, NOC, RTX, GD ;
- semi-conducteurs, 8 valeurs : NVDA, SOXX, TSM, AMAT, AMD, ASML, GFS, INTC ;
- agriculture, 5 valeurs : CTVA, NTR, ADM, BG, SEED ;
- métaux, 12 valeurs : FMG.AX, ILU.AX, BAS.DE, GLEN.L, BHP, FCX, MP, MT, RIO, VALE, LYSDY, SPAUF ;
- plus ACWI, soit 32 positions.

Montants par valeur : 7 097 en défense, −4 626 en semi-conducteurs, 1 278 en agriculture, 86 en métaux.

Calendrier des exécutions :
- 03:00 CET, au cours du moment : FMG.AX et ILU.AX (place de Sydney ouverte) ;
- 09:30 CET, à l'ouverture : BAS.DE et GLEN.L ;
- 15:30 et 16:00 CET, à l'ouverture : les valeurs américaines et ACWI ;
- 18:00 CET : SPAUF, valeur hors cote, dont la barre du jour paraît tard.

### 2. Le plus haut du 02/12 (100 690,97) ne s'attribue pas au défaut de marquage

- **ACWI.** Le défaut a bien joué : exécuté à 152,80 (ouverture du 02/12), il était le soir réévalué à 152,93, clôture
  du 01/12 (relevé A1 du 02/12). Effet : −11,07, une baisse.
- **Borne de l'effet.** Si toutes les positions du 02/12 avaient été réévaluées à la clôture de la veille, l'erreur
  aurait été de −923 : une baisse, non une hausse. Une hausse artificielle demande que seules les positions à écart
  positif (BA, ITA, RTX, CTVA, NTR…) aient eu un cours périmé : +307 au plus.
- **Valeur de référence.** Les cours de clôture du 02/12 donnent, de l'ouverture à la clôture, un résultat de +476 : défense
  +487, semi-conducteurs +152, ACWI −26, agriculture −145, métaux +8. C'est la valeur du scan de 22:00 UTC (+489 ;
  écart d'ACWI réévalué au 01/12). Le plus haut (+841, à 16:00 UTC, en milieu de matinée à New York) la dépasse de 352.
- **Lecture.** Ce dépassement s'explique entièrement par les cours du matin : la défense a monté, puis rendu une partie
  de sa hausse avant la clôture. Il pourrait aussi venir en partie d'un cours périmé sur certaines valeurs. Le relevé
  ne le dit pas : le cache des cours ne garde pas la séance qu'il servait à 16:00 UTC. Les valeurs du registre sont
  rafraîchies à la minute 53, les valeurs des catalogues à la minute 0.
- **Décision de l'auteur (addendum 138) : remise seulement si A3 attribue le plus haut au défaut.** A3 ne l'attribue
  pas. La remise n'est pas appliquée (aperçu seulement : plus haut 100 690,97, valeur 98 959,95, recul 1,72 %). Recommandation
  soumise à l'auteur : ne pas l'appliquer. L'enjeu est de 0,35 % au plus sur un disjoncteur à 10 %.

### 3. La correction de la #248 est en service

Le 03/12, ACWI est exécuté à 152,09 (ouverture du 03/12). Sa dernière clôture archivée, 153,10, est celle du 02/12 : elle
est antérieure à l'exécution. La position garde donc son prix d'exécution, alors que l'ancien code l'aurait réévaluée à
153,10, soit +164 sur une position de 24 648. Toutes les autres positions sont réévaluées à un cours de la séance du
03/12.

### 4. Un déclencheur sur la défense, la nuit du 02 au 03/12

- **Au scan de 23:30 CET** (22:30 UTC), 7 ordres sont différés : les 6 valeurs de la défense et ACWI. Ils sont exécutés à
  l'ouverture du 03/12 (15:30 CET).
- **Montants exécutés** : environ −6 300 par valeur de défense ; +37 595 sur ACWI, qui passe d'une vente de −13 000 à un
  achat d'environ +24 650.
- **Note de la défense reconstituée**, avec l'échelle conservée (0,4482) et les poids inchangés des autres secteurs :
  de 0,95 à environ 0,11. L'exposition nette des mises devient −0,246 du capital ; la couverture achète donc le marché
  mondial. Le livre est maintenant vendeur des semi-conducteurs contre le monde.
- **Le 03/12**, la défense a monté après sa réduction : LMT +3,1 %, NOC +4,2 % de l'ouverture à 19:00 UTC. Les
  semi-conducteurs ont aussi monté (AMD +6,9 % depuis le 02/12). Valeur : 100 328 à 14:00 UTC, 98 960 à 19:00 UTC, frais
  de l'ajustement compris (113).
- **Lecture.** C'est le comportement prévu par le protocole, que le rejeu de l'addendum 136 annonçait coûteux. Rien n'est
  changé : la validation publiera le livre avec et sans déclencheur. Les notes et poids exacts du déclencheur sont dans
  son événement `shadow_sector_trigger` (commande A1).

### 5. Défauts et limites relevés

1. **ACWI n'a pas de cours pendant la séance.** Hors du registre, il n'est pas dans le cache des cours : il ne se
   réévalue qu'à sa clôture archivée, la nuit. Depuis le déclencheur, c'est un quart du capital. La courbe du 03/12 ne
   contient donc pas le mouvement d'ACWI dans la journée, et le disjoncteur lit cette courbe. Ce qui existe : la requête
   horaire groupée du cache (`batch_refresh_yfinance`, minute 0, jour et nuit) prend déjà des symboles hors catalogue
   (SOXX, ITA, LMT pour l'Investo-Meter). Y ajouter ACWI ne coûte aucun appel de plus. Proposition soumise à l'auteur.
2. **Valeurs minuscules dans les paniers.**
   - SEED (0,55 à 0,64 $) pèse un cinquième du panier de l'agriculture. Il a ouvert le 02/12 17,7 % au-dessus de la
     veille, puis a perdu 14 % : −178, plus que le résultat de tout le secteur (−145).
   - SPAUF (0,14 $, hors cote) s'exécute tard.
   - Pour ces valeurs, les frais du modèle c1 (15 points de base) sont irréalistes.

   Le protocole retient toutes les actions du registre, à poids égal. Un filtre de liquidité serait une correction du
   protocole, datée, faite avant toute donnée de validation (la validation commence à la réactivation). Décision de
   l'auteur.
3. **Cours du cache jusqu'à une heure de retard.** Après la clôture du 02/12, la valeur est passée de +105 à +489 en une
   heure, quand le cache a reçu les cours de clôture. C'est la cadence du cache, pas un défaut du livre.
4. **Monnaies.** Les valeurs cotées à Londres, Francfort ou Sydney se mesurent en rendement local, sans change.

Aucune entrée des moteurs v1 et v2 ne change.

### 6. Décisions de l'auteur (03/12/2026 au soir) et correction

1. **ACWI dans la requête horaire du cache des cours : oui** (« un défaut majeur facilement corrigeable »).
   - `batch_refresh_yfinance` demande aussi la couverture du livre (`sector_book.HEDGE`), dans la même requête groupée
     que les catalogues et la liste de l'Investo-Meter : aucun appel de plus.
   - Lecture : `_get_price_quote('ACWI')` trouve `yfinance_any_ACWI`, la clé que le livre lit déjà pour ITA, SOXX et
     LMT. ACWI s'exécute donc au cours du moment quand New York est ouvert, et se réévalue pendant la séance.
   - Secours inchangé : si le cache manque, la dernière clôture archivée.
   - **Tests** :
     - `test_sector_tasks.test_the_hourly_price_batch_asks_for_the_world_hedge` échoue sur l'ancien code
       (`'ACWI' in ['AA', 'SOXX', 'ITA', …]` faux) et passe ;
     - `test_the_world_hedge_quoted_in_the_cache_trades_and_is_marked_during_the_session` prouve la lecture quand le
       cache a ACWI.
   - Doublures : connecteur, application, cours. Elles ne disent rien de la réponse de Yahoo.
   - **Contrôle sur le serveur** après le déploiement : « ACWI au cache des cours » de la commande A1 doit donner un
     cours daté de la séance, au plus une heure après le déploiement (requête à la minute 0).
   - Méthodologie : §6.10 et une ligne au Journal du 2026-12-03.
2. **Valeurs sous 1 $ dans les paniers : les garder.** L'auteur a retenu deux règles ensemble : des parts selon la
   volatilité et un coût réaliste. C'est une correction du protocole, datée du 03/12/2026, faite avant toute donnée de
   validation (S1 et S5, commit `80f72c2`, écrit avant le code).
   - **Parts d'un panier** : chaque valeur pèse l'inverse de sa volatilité. La mesure est l'écart robuste des
     rendements logarithmiques de ses 60 dernières séances archivées (`inertia.robust_sigma`, 61 clôtures dans les
     120 jours). Si une valeur n'a pas de volatilité mesurée, tout le panier revient au poids égal : aucune volatilité
     n'est inventée. L'événement de rotation ou de déclenchement publie la règle de chaque panier (`baskets`).
   - **Coût** : une valeur d'une place américaine sous 1 $ paie 100 points de base par transaction, au lieu de 15.
     Limites : le seuil ne s'applique pas aux autres devises, et le critère « hors cote » n'est pas appliqué (le
     registre ne le donne pas).
   - **Code** : `sector_book.basket_split`, `asset_weights` (paramètre `volatility`), `basket_rules` ; `sector_live.run`
     (paramètres `volatility` et `low_priced`) ; la tâche lit les clôtures dans l'archive. Le rejeu de développement
     (`sector_book_replay.py`) garde les parts égales.
   - **Tests** : trois tests nouveaux, qui échouent sur l'ancien code.
     - Celui de la tâche échoue sur le comportement : position de D1 à 16 667, poids égal, au lieu de 28 571.
     - Les deux tests unitaires échouent sur la signature, puisque la règle est nouvelle.
     - Une doublure, corrigée en chemin, prenait des cours multipliés par (1 + r) : leurs rendements logarithmiques
       valent log(1 + r), pas r. La doublure est corrigée ; l'assertion, calculée à la main, n'a pas changé.
   - **Effet attendu au prochain ajustement de l'agriculture** : SEED, plus volatil, pèse moins dans son panier et paie
     son vrai coût. Les positions actuelles ne changent qu'à la prochaine rotation (09/12) ou au prochain déclencheur de
     leur secteur.
   - Méthodologie : §6.10 et une ligne au Journal du 2026-12-03.
3. **Remise du plus haut** : non appliquée. Confirmation de l'auteur attendue.

**Fusion et déploiement des deux corrections** : #249, fusionnée le 03/12/2026 à 23:30:10 CET (`45ec561`), déployée à
23:30:34 CET (22:30:34 UTC, dossier `20261203-233034`). Preuves : CI verte sur `d8240ff` ; suite complète locale sur la
même tête, 4 767 réussis, 67 sautés. La place de New York était fermée au déploiement. La première requête horaire
groupée après le déploiement (minute 0 UTC, soit 00:00 CET) doit mettre ACWI au cache, avec le cours de la dernière
séance (03/12) ; la commande A1 le vérifie.

### 7. Contrôle du 04/12/2026 (commande A1, état de 21:30:20 CET)

**ACWI est coté pendant la séance.** Cache : 151,40, source `live`, séance du 04/12, non périmé. La position est
réévaluée à ce cours. La correction de la #249 est en service.

**Trois déclencheurs dans la journée du 04/12.** Ils s'ajoutent à celui de la nuit du 02 au 03/12. Notes reconstituées
à partir des poids publiés, avec l'échelle conservée (0,4482) :

| Heure (CET) | Secteur | Note de référence | Couverture ACWI |
|---|---|---|---|
| 02/12, 23:30 | défense | 0,95 → environ 0,11 | −0,130 → +0,246 |
| 04/12, 05:30 | défense | → 0,878 | → −0,098 |
| 04/12, 08:00 | semi-conducteurs | −0,826 → −0,390 | → −0,293 |
| 04/12, 11:30 | défense | → 0 | → +0,101 |

- **Exécution.** Les trois déclencheurs du 04/12 tombent avant l'ouverture de New York. Chaque ordre remplace le
  précédent de la même valeur : seules les dernières cibles s'exécutent, à l'ouverture (15 exécutions).
  - Le rachat de la défense décidé à 05:30 est annulé par la mise à 0 de 11:30, sans transaction.
  - Le livre ne tient plus aucune position en défense.
  - La vente des semi-conducteurs est réduite de moitié.
- **Résultat.**
  - Valeur à 21:30 CET : 100 640,43 (+0,64 %). Le plus haut du jour, 100 989,58, dépasse celui du 02/12 : la question
    de la remise du plus haut est sans objet.
  - Frais cumulés : 321,25 ; emprunt : 18,35.
  - Les semi-conducteurs ont baissé le 04/12 (NVDA −7,9 %, SOXX −5,4 % depuis la veille) : la vente, réduite de
    moitié à l'ouverture, n'en a capté qu'une partie.
- **Exposition brute.** Après ces déclencheurs, elle n'est plus que de 0,35 du capital : un déclencheur ne remet pas à
  l'échelle (S4). La rotation du 09/12 la ramènera au capital.

**Observation pour l'étude avec l'auteur.** La note d'OMEGA sur la défense a pris quatre valeurs en 36 heures : 0,95,
0,11, 0,88, puis 0. C'est le phénomène que le rejeu de l'addendum 136 avait mesuré : des appréciations qui passent de
« un sens » à « sans sens », souvent pour plusieurs valeurs d'un secteur à la fois. Le livre exécute ce que le protocole
demande, et la validation jugera le déclencheur. Mais la stabilité des appréciations d'OMEGA d'une publication à l'autre
est une question d'OMEGA lui-même. Elle rejoint les questions de l'addendum 138 : qui fixe le sens, inertie des lectures.
Elle est ajoutée aux sujets de la séance avec l'auteur.

**Non vérifié.** La sortie A1 vient de l'ancienne version de la commande : elle n'affiche ni les notes publiées ni la
règle des paniers (`baskets`). La version de `ETAT_AVANCEMENT.md` les affiche. Les parts des semi-conducteurs, ajustées
le 04/12 après le déploiement, devraient suivre la règle de la volatilité ; ce relevé ne le montre pas.

## Addendum du 04/12/2026 (140) — Exports du 04/12 : mesure des dernières modifications ; sorties v1/v2 au cours de la veille

Matériaux : exports de l'auteur du 04/12/2026.
- `tradebot_decisions` : 6 427 décisions, du 06/09 au 04/12.
- `tradebot_audit` : 4 773 événements, du 05/09 au 04/12 à 22:00 CET.

### 1. Livre « secteurs » : ce que les #248 et #249 ont changé (journal `shadow_sector_*`)

- **Marquage (#248).** ACWI, exécuté le 03/12 à 152,09, n'est plus réévalué à 153,10, la clôture du 02/12. Gain fictif
  évité : +164, jusqu'à l'archivage de la nuit.
- **ACWI au cache (#249).** Exécuté le 04/12 à 152,45 (ouverture), ACWI est réévalué pendant la séance : 151,40 à
  21:30 CET, soit −69 sur 10 056, visible dans la journée.
- **Parts selon la volatilité (#249).** Elles s'appliquent à chaque déclencheur depuis le 04/12 : `baskets` vaut
  `inverse_volatility` pour les quatre paniers.
  - Défense (05:30, remplacé avant exécution) : de 0,049 du capital (LMT) à 0,083 (GD).
  - Semi-conducteurs (08:00, exécuté), en part du panier : INTC 0,095, AMAT 0,096, AMD 0,107, SOXX 0,120, GFS 0,125,
    TSM 0,137, NVDA 0,157, ASML 0,165 (rapport 1,73).
  - Les sommes retombent exactement sur les poids des secteurs.
  - Effet sur le résultat : non mesurable sur une séance.
- **Coût sous 1 $ (#249).** Pas encore appliqué : SEED et SPAUF n'ont pas été négociés depuis le 02/12.
- **Coûts en trois séances** : 321,25, dont 150,03 pour la rotation et 171,22 pour les déclencheurs.

### 2. Le déclencheur, mesuré sur les cours exécutés (descriptif, comme le prévoit S6)

Ouverture du 02/12 → ouverture du 04/12. Les positions touchées par les déclencheurs sont réévaluées aux cours
d'exécution du journal. L'agriculture et les métaux sont identiques dans les deux cas.

| | Avec déclencheur (le livre) | Sans déclencheur |
|---|---|---|
| Défense | +324,50 | +569,42 |
| Semi-conducteurs | +555,54 | +555,54 |
| ACWI | +118,78 | +29,79 |
| Total brut | +998,81 | +1 154,75 |
| Frais des déclencheurs | −171,22 | — |
| **Écart net** | **−327,16** | |

- Le déclencheur de la nuit du 02/12 a réduit la défense avant sa hausse : NOC +1,9 %, RTX +2,9 % sur deux séances.
- L'achat d'ACWI qui l'a accompagné a rendu +89 de plus que la vente initiale.
- C'est un seul épisode : la validation jugera.
- Les déclencheurs du 04/12 (défense à 0, vente des semi-conducteurs réduite de moitié) n'agissent qu'après l'ouverture
  du 04/12. Ils seront à mesurer au prochain export.

### 3. Moteurs v1 et v2 : effet des dernières bascules (#245 et #246, 01/12) non mesurable

- Du 02 au 04/12 : 35 décisions du v1 et 4 du v2. Aucune décision postérieure au 01/12 n'est encore évaluée (horizons
  de 3 à 14 jours).
- **v1** : 9 ventes sur 11 paris, comme avant.
- **v2** : depuis le 28/11, ses paris suivent le contraste sectoriel d'OMEGA (addendum 135).
  - Achats : NTR, NOC, LMT, ITA. Ventes : GFS, NVDA, INTC, AMAT, SOXX.
  - Part de ventes : 9 paris sur 16 depuis le 21/11, contre 98 % des paris enregistrés relevés par l'addendum 134.
  - Constat descriptif, sans test.
- Décisions du v1 depuis le 25/11 : 57 par Gemini 3.5 Flash Lite, 50 par l'algorithme, 11 par d'autres modèles. Un
  modèle local de 1,5 milliard de paramètres en a pris 2, toutes « HOLD ».

### 4. Défaut probable : des sorties v1/v2 faites, place ouverte, au cours de la veille

- **Le cas.** AMAT (v1, vente ouverte le 01/12 à 339,65) est fermé à l'horizon le 04/12 à 16:13 CET, à 344,08 : une
  perte de 1,3 %. Or AMAT a ouvert le 04/12 à 325,08 : c'est le cours que le livre « secteurs » a reçu à 16:00, sur la
  même séance. 344,08 est vraisemblablement la clôture du 03/12 (le cache donnait 343,61 le 03/12 à 20:00 CET). Au
  cours d'ouverture, la vente aurait gagné environ 4,3 %.
- **La cause.** `position_price` accepte un cours « frais » (au plus une séance manquante) qui ne précède pas
  l'ouverture de la position (addendum 120). Après l'ouverture de la place, la clôture de la veille passe donc encore,
  si le cache n'a pas été rafraîchi.
- **Non établi.** La clôture du 03/12 et les cours du 04/12 sont à lire dans l'archive du serveur. Commande
  `commande_sorties_veille_140.sh` (A5 de `ETAT_AVANCEMENT.md`), en lecture seule. Pour chaque sortie v1 et v2 depuis le
  14/10, elle donne :
  - si la place était ouverte à l'heure de la sortie ;
  - si le cours de sortie est égal à la clôture précédente ;
  - s'il sort de l'intervalle bas-haut de la séance.

  Essayée sur doublures : elle repère ce cas, et laisse une sortie normale et une sortie de nuit.
- **Correction, à décider par l'auteur (séance des défauts).** Place ouverte, une sortie ne prend qu'un cours de la
  séance en cours, comme l'exécution depuis l'addendum 120 ; sinon, elle attend le cours suivant. Elle change le
  fonctionnement des deux moteurs pendant la période fantôme : elle sera datée et appliquée aux deux.

### 5. Relevé A5 du 05/12/2026 (nuit) : sorties v1 et v2 faites, place ouverte, au cours de la veille

Première version de la commande : `KeyError 'continuous'`. `market_hours.last_session_date` ne connaît que les places
boursières, et la commande l'appelait pour une cryptomonnaie. La commande est corrigée : seules les places boursières
sont examinées, le reste est compté à part. Aucun chemin de production n'est concerné : le livre « secteurs » n'appelle
cette fonction que pour des actions et pour ACWI.

**Résultat** (sorties depuis le 14/10) :

| | Sorties | Place ouverte | Place fermée | Marché continu | Égales à la clôture précédente | Hors de l'intervalle de la séance |
|---|---|---|---|---|---|---|
| v1 (`main`) | 46 | 26 | 17 | 2 | 8 | 5 |
| v2 | 41 | 23 | 18 | 0 | 5 | 1 |

**Lecture des 14 cas signalés** :
- **Trois faux signalements.**
  - Deux jours fériés que le calendrier ne connaît pas : Tokyo le 23/11 (fête du Travail) et New York le 26/11
    (Thanksgiving). La place était fermée ; la clôture de la veille y est le bon cours.
  - ITA le 23/10 : l'archive est ajustée de la division d'actions par 3, et la comparaison ne vaut pas.
- **Onze sorties au cours de la clôture précédente, place ouverte**, sur 49 sorties faites place ouverte (environ une
  sur cinq).
  - Six sont hors de l'intervalle de la séance, ou loin de son ouverture : 7203.T (05/11), AMAT (05/11), AA (17/11), NEE
    (27/11), DE (27/11), AMAT (04/12).
  - Cinq restent dans l'intervalle, mais égales à la clôture précédente au centime près : VALE (11/11), NVDA (16/11),
    SHEL (17/11), NOC (19/11), NOC (23/11).
- **Ce que corrige l'addendum 120 (28/11), et ce qu'il ne corrige pas.**
  - AMAT le 05/11 (ouverte à 347,60, fermée 2 secondes après sur un faux stop de perte, à 369,40) est le cas qu'il
    corrige : un cours d'une séance antérieure à l'ouverture de la position.
  - Les dix autres positions avaient été ouvertes une séance antérieure : la règle de l'addendum 120 ne les couvre pas.
    AMAT, le 04/12, montre que le défaut persiste après elle.

**Effet sur les résultats inscrits.**
- La méthode : le cours réel au moment de la sortie n'est pas connu, et l'ouverture de la séance sert de repère. Les
  sorties ont lieu 13 à 43 minutes après l'ouverture : c'est une approximation.
- Écart entre le résultat inscrit et le résultat à l'ouverture, sur les onze sorties :
  - v1 : −676, dont −647 pour le faux stop d'AMAT du 05/11, déjà corrigé ; sans lui, −29 ;
  - v2 : −94.
- Les erreurs vont dans les deux sens : 7203.T +471, DE +110, AMAT (04/12) −554, AA −76, NEE −53. Ce n'est pas un
  biais de sens. Ce sont des résultats faux, position par position, qui faussent l'évaluation des deux moteurs. Une
  clôture périmée peut aussi déclencher un faux stop de perte.

**Correction proposée** (décision de l'auteur attendue ; elle change les deux moteurs pendant la période fantôme, elle
sera datée et leur sera appliquée de la même façon) :
- `position_price` : quand la place de l'actif est ouverte, seul un cours de la séance en cours sert aux stops, à
  l'horizon et aux sorties ; sinon, la position attend le cours suivant. C'est la règle des exécutions depuis
  l'addendum 120.
- Un jour férié non tabulé repousse la sortie à la séance suivante, ce qui est juste.
- Les marchés continus ou presque (cryptomonnaies, contrats à terme, change) gardent la règle actuelle.
- Test : la sortie d'AMAT du 04/12 (clôture du 03/12 servie après l'ouverture) doit échouer sur l'ancien code.

Le relevé A5 a été lancé le 05/12 vers 00:30 CET, avant l'archivage de la nuit : la séance du 04/12 n'était pas encore
dans l'archive. C'est pourquoi la ligne d'AMAT du 04/12 n'a ni ouverture, ni bas, ni haut. Son ouverture (325,08) vient
du journal du livre « secteurs ».

### 6. Décision de l'auteur (05/12/2026, vers 00:30 CET) et correction

**Décision** : « Prépare la correction maintenant, et lance la PR ».

**Correction** (`Flask/tasks/tradebot_tasks.py`) :
- `quote_before_current_session` : sur une place boursière ouverte (`market_hours.EXCHANGES`), un cours d'une séance
  antérieure à la séance en cours ne sert pas.
  - Séance du cours inconnue : l'heure du relevé est comparée à l'ouverture de la séance.
  - Ni séance ni heure : la position attend un cours daté.
- `position_price` (stops, horizon et sorties des deux moteurs) applique cette règle après celle de l'addendum 120.
- Cryptomonnaies, contrats à terme et change gardent la seule règle de fraîcheur.
- Un jour férié non tabulé, où la place est tenue pour ouverte, repousse la sortie à la séance suivante.
- Horloge `_utcnow`, que les tests fixent : la règle dépend de l'heure.

**Tests** (`test_position_prices.py`, 18 tests, dont 5 nouveaux). Sur l'ancien code, 6 échouent :
- **sur le comportement** :
  - AMAT du 04/12 : 344,08 au lieu de « attendre » ;
  - moteur v1 : faux stop à 360 ;
  - moteur v2 : faux stop au-delà de 350 ;
  - le test réécrit, décrit ci-dessous : 125,53 au lieu de « attendre » ;
- **sur la fonction nouvelle** : le relevé sans séance, et les marchés continus.

**Test existant réécrit.** `test_a_quote_of_the_previous_session_still_serves_a_position_opened_before_it` (addendum 120)
exigeait la clôture du vendredi le lundi à 9 h 32 à New York, place ouverte : c'est le comportement que la décision
corrige.
- Il vérifie maintenant les deux côtés de la règle : place fermée (8 h), la clôture du vendredi sert ; place ouverte,
  la position attend.
- Il a été renommé `test_a_quote_of_the_previous_session_serves_a_position_opened_before_it_while_its_market_is_closed`.

**Test existant rendu déterministe.** `test_the_v1_engine_does_not_stop_out_on_the_previous_close` appelle la sortie
sans heure. Son horloge est fixée à l'heure réelle du cas (05/11, 9 h 52 à New York) ; ses assertions sont inchangées.

**Contrôle de dépendance à l'heure.** La suite du Trade-Bot est passée avec l'horloge fixée sur une séance ouverte de
New York (lundi 07/12, 15:00 UTC), au moyen d'un greffon de diagnostic : 435 réussis, 0 échec. Aucun autre test ne dépend
de l'heure.

**Méthodologie** : §6 (exécution et gestion des positions) et une ligne au Journal du 2026-12-05.

**Bascule.** La correction change les sorties des deux moteurs pendant la période fantôme, de la même façon pour les
deux.
- **Fusion et déploiement** : #250, fusionnée le 05/12/2026 à 01:21:33 CET (`c77efd6`), déployée à 01:21:47 CET
  (00:21:47 UTC, dossier `20261205-012147`), un samedi, Bourses fermées. Elle est reportée au tableau des dates de
  bascule.
- **Preuves** : CI verte sur `6e02069` ; suite complète locale sur la même tête, 4 772 réussis, 67 sautés.
- **Effet** : la règle ne joue que place ouverte. Les premières sorties concernées sont celles de lundi 07/12 (Tokyo à
  01:00 CET, les places européennes à 09:00, New York à 15:30).
- **Contrôle** : la commande A5, relancée après quelques séances. Aucune sortie faite place ouverte et postérieure au
  déploiement ne doit être égale à la clôture précédente, sauf un jour férié non tabulé.

## Addendum du 05/12/2026 (141) — Lecture de l'audit externe du Trade-Bot (« ResultatAudit.md »)

**Le document.** Un audit indépendant, remis par l'auteur le 05/12/2026 et rédigé par un autre agent (« Cline »). Il
porte sur les exports du 05/12 (6 428 décisions, 4 782 lignes de journal) et sur le code du Trade-Bot. L'auteur le juge
« assez vrai ».

**La vérification.** Ses chiffres et ses affirmations sont vérifiés sur l'export du 04/12 (6 427 décisions) et dans le
code. Ses chiffres agrégés sont exacts : 62,6 % HOLD, 27,8 % WATCH, 54,6 % par la voie LLM, 11,5 % `needs_llm`,
global_stress moyen 37,9.

### Ce qui est juste

- **Dépendance aux modèles de langue (A-01, A-010).** En novembre, 78 % des décisions du v1 passent par un modèle de
  langue, et ce modèle change au gré des quotas gratuits : Gemini 3.5 et 3.1 Flash Lite, Ernie, un Qwen local de 1,5
  milliard de paramètres. Les décisions ne sont ni reproductibles ni comparables.
- **global_stress peu discriminant (A-06).** Écart-type de 5,41 sur 4 066 scans, entre 24,3 et 59,8. C'est une moyenne
  sur environ 80 actifs, qui efface les écarts.
- **Historique de méthodes incomparables (A-014, A-015).** Le tableau des dates de bascule et le Journal des méthodes
  permettent de découper les périodes. Mais l'étiquette `v1.0` des décisions de septembre est une valeur par défaut de
  la colonne (règle 9), pas une mesure.
- **Aucune performance consolidée publiée (§ 6.7).** C'est en partie vrai. La mesure relative est retenue comme étalon
  (addendum 138).

### Ce qui est mal lu

- **72 % des décisions datent de septembre** : 4 631 sur 6 427, le premier mois, en version 1.0. Plusieurs « anomalies »
  décrivent donc ce mois-là :
  - `needs_llm` (A-016) : 735 des 737 sont de septembre, 2 depuis ;
  - les décisions sans issue (A-05) : 490 des 622 sont de septembre ; les 85 postérieures au 20/11 ne sont pas encore
    évaluées (horizons de 3 à 14 jours) ;
  - la version ancienne dominante (A-08) : depuis novembre, seules v1.3 et v2.5 tournent.
- **La réussite par direction ignore la tendance (A-03, § 4.6).**
  - Part des fenêtres évaluées où le cours a monté : 52 % en septembre, 47 % en octobre, 44 % en novembre.
  - Achats de novembre : 4 gagnants pour 13 perdants.
  - L'écart entre achats et ventes est l'effet d'un marché en baisse (addendum 134 : en relatif, aucune lecture ne bat
    le hasard).
  - Le biais « marchés calmes, donc on achète » qu'il invoque est retiré du v1.3. Selon `algo_decider`, les signaux de
    climat ne fixent plus le sens ; OMEGA le fixe.
- **HOLD et WATCH ne sont pas une paralysie (A-02, A-04).** NEUTRAL, MISSED et STABLE sont les issues des HOLD et des
  WATCH, pas des paris manqués. Sans avantage mesuré, s'abstenir est la bonne réponse : parier davantage ajoute des
  coûts sans gain (« le silence est une réponse valide », protocole du livre « secteurs »).

### Ce qui est faux sur le code

- **« Pas de stop-loss sur le v1 » (A-012).**
  - Le v1 a un stop de perte par couche (3, 5 et 8 %, `risk_manager.STOP_LOSS_PCT`) : 17 de ses 79 sorties sont des
    stops.
  - Le v2 a un stop initial, un stop suiveur et la sortie sur retournement : 13, 7 et 24 de ses 66 sorties.
  - Il n'y a pas de prise de bénéfice, c'est exact.
- **« Livre secteurs opaque, absent de la méthodologie » (A-013).** Il est décrit au §6.10, avec trois lignes au Journal.
  Il est séparé à dessein : il a son propre protocole de validation prospective.
- **« Watchlist sans nettoyage » (A-07).** Le nettoyage existe (`watchlist_manager`) : retrait des actifs « morts »
  (quantile de 20 %), suspension sans cours pendant 3 jours, au plus 2 retraits par jour. Un seul retrait en trois mois
  pose en revanche une vraie question : les critères sont-ils trop stricts ?
- **« Décisions sur cours anciens, exposées aux écarts d'ouverture » (A-011).** Un ordre décidé place fermée attend le
  cours d'ouverture suivant. Le défaut réel de cette famille portait sur les sorties ; il est corrigé par la #250
  (addendum 140), et l'audit ne l'a pas vu.
- **Contradiction interne.** Le § 2 dit « jamais d'achat/vente sans direction OMEGA », et la recommandation P1 demande
  d'« exiger une direction OMEGA avant tout BUY » : c'est déjà la règle.

### Recommandations écartées, et pourquoi

1. **« Assouplir l'exigence de direction OMEGA ».** Les tables seules sont au hasard (52 %, addendum 134). OMEGA est la
   seule source d'une information mesurée, entre secteurs (addendum 135). L'assouplir, ce serait parier sur du bruit ;
   c'est aussi contraire à la règle 8.
2. **« Ajuster les seuils sur les performances passées ».** Pas sans protocole écrit avant les données : sur une
   vingtaine de journées indépendantes, ce serait ajuster les seuils à la période.
3. **« Bascule automatique vers le v2 » et « passage au capital réel ».** Aucun moteur n'a d'avantage mesuré, et le v2
   ne fait pas mieux que le v1. Le capital réel pose en outre des questions réglementaires (AMF, MiFID II) étrangères à
   un projet de recherche et d'enseignement.

### Ce que l'audit ne voit pas

- L'effet de la tendance et la mesure relative (addendum 134).
- Les défauts de l'évaluation en production : ticker de repli, divisions d'actions (addendum 134), sorties au cours de
  la veille (addendum 140). Une partie des issues qu'il compte est fausse.
- L'information mesurée d'OMEGA, entre secteurs, et le livre « secteurs » qui en découle (addenda 135 et 136).

Sa conclusion (« le problème n'est pas le manque de signaux, mais leur transformation en positions ») est contredite
par les mesures. Hors du contraste entre secteurs d'OMEGA, les signaux n'ont pas d'avantage mesurable ; les transformer
plus agressivement en positions amplifierait le bruit.

### Points retenus (décision de l'auteur du 05/12/2026 : les ajouter aux chantiers)

1. **Réduire le rôle des modèles de langue dans le v1 et figer un seul modèle.** Piste : un protocole qui compare le v1
   sans modèle de langue (algorithme seul, garde-fou d'OMEGA) au v1 actuel.
2. **Étudier global_stress**, ou le remplacer par une mesure qui distingue les régimes de marché.
3. **Vérifier les critères de retrait de la watchlist** : un seul retrait en trois mois.

### Question de l'auteur : les versions du Trade-Bot peuvent-elles être fusionnées ?

Avis soumis à l'auteur : pas encore.
- **Les critères de bascule du code ne portent pas sur la performance.** `V2_SWITCH_CRITERIA` demande 10 jours de
  fantôme, 30 décisions, 95 % de cours, les deux directions, une part de LLM plafonnée. Ils disent qu'un moteur
  fonctionne, pas qu'il vaut mieux qu'un autre.
- **Aucun des deux moteurs n'a d'avantage mesuré** (addendum 134). Fusionner, c'est choisir une logique ; or la question
  de la tête (qui fixe le sens, que deviennent les tables du v2, addendum 138) n'est pas tranchée.
- **Le livre « secteurs » est en validation.** Son protocole (S7) prévoit qu'à critère atteint, il devient le Trade-Bot
  relatif, et que la place des v1 et v2 se décide alors.
- **Les données de comparaison ont encore des défauts** : évaluation de production, 34 actifs sans clôtures, jours
  fériés.
- **Le serveur expire le 15/12.** Un moteur fusionné déployé maintenant aurait moins de dix jours d'observation, et
  rouvrirait une bascule des deux moteurs pendant la période fantôme.

Proposition :
1. préparer la fusion sur le papier d'ici le 15/12 : la note « qui fixe le sens », puis la décision de l'auteur, puis un
   protocole du moteur unique écrit avant les données ;
2. corriger les défauts de l'évaluation ;
3. mettre le moteur unique en service à la réactivation, en fantôme, avec une validation prospective comme celle du livre
   « secteurs ».

## Addendum du 05/12/2026 (142) — Note « qui fixe le sens » : décisions de l'auteur (Q1 à Q6), Q7 en discussion ; défaut : un rendement et le VIX traités comme des actifs négociables

Note : `Flask/modules/tradebot/protocols/note_qui_fixe_le_sens.md` (commits `3930cdf` et `6e621c5`).

### 1. Décisions de l'auteur (05/12/2026) : les recommandations de la note, pour Q1 à Q6

| Question | Décision |
|---|---|
| Q1. Quelle lecture fixe le sens ? | OMEGA, direction « intelligence » seule |
| Q2. Quelle forme de pari ? | Relatif, entre secteurs, couvert par ACWI |
| Q3. Que deviennent les tables du v2 ? | Calculées et publiées en observation, hors de toute décision (ni sens ni taille) |
| Q4. Quel rôle pour le modèle de langue ? | Retiré de la décision du moteur unique ; il rédige l'explication. Pour le v1 tant qu'il tourne : protocole « v1 sans modèle de langue » (addendum 141) |
| Q5. Le pari d'ensemble | Livre séparé, sur la direction d'ACWI, tiré de la lecture du marché d'OMEGA ; protocole distinct |
| Q6. Stabilité des appréciations d'OMEGA | D'abord comprendre les sauts (étude sur l'export du 01/12), puis une règle de persistance ou de lissage fixée dans le protocole avant toute donnée de validation |

Rien n'est changé dans le code : ces décisions fixent le protocole du moteur unique, à écrire avant toute donnée, pour
une mise en service à la réactivation.

### 2. Q7 (univers) : proposition de l'auteur, soumise à analyse avant décision

L'auteur propose les actions **et** les ETF, et voudrait l'historique des obligations souveraines pour détecter les
signes avant-coureurs des crises monétaires d'État qui touchent les grandes entreprises nationales. Avis remis le
05/12 (ci-dessous, § 4) ; décision attendue.

### 3. Défaut trouvé en chemin : `^TNX` (rendement américain à 10 ans) classé comme un indice boursier

**Cause.** `ticker_classifier._detect_asset_class` classe tout symbole en `^` (ou de type `INDEX`) comme
`equity_index`. Le rendement à 10 ans (`^TNX`) et le VIX (`^VIX`) sont donc dans le domaine « actions »
(`omega_bulletin.DOMAINS`), et les moteurs les traitent comme des actifs négociables. Un rendement n'est pas un prix :
sa variation en pourcentage n'est le rendement d'aucun placement. Le VIX au comptant ne s'achète pas : ses contrats à
terme ne le suivent pas un pour un.

**a. Étude de classement (addendum 135).** `^TNX` est l'un des 67 actifs du domaine « actions » (seul `^VIX` en est
retiré, par `VOLATILITY_ASSETS`). CSI300 et SHANGHAI, aussi en `equity_index`, n'ont pas de clôtures dans l'export et
n'y entrent pas. Relecture sans `^TNX`, sur le même export (descriptive ; le protocole et son verdict ne changent pas) :

| Mesure | Avec `^TNX` (publié) | Sans `^TNX` |
|---|---|---|
| IC principal | +0,118 (p 0,0044) | +0,112 (p 0,0066) ; net +0,35 % par fenêtre |
| Entre secteurs | +0,145 | +0,132 |
| Sans la défense | +0,041 | +0,037 |
| Direction complète | +0,068 (p 0,041) | +0,068 (p 0,043) |

Les conclusions tiennent : critère atteint, information entre secteurs, reposant surtout sur la défense.

**b. Livres v1 et v2 (export du 04/12).**
- v1 (livre publié) : 4 décisions de vente sur `^TNX`. Le 10/11, une vente ouverte à 4,864, arrêtée à 5,01 (stop) à
  19:43 : perte inscrite de 302 (2 071,44 × 0,146), soit 3 % de la position. Le même mouvement de taux (+14,6 points de
  base) sur une obligation à 10 ans (duration d'environ 8) aurait coûté environ 1,2 %, soit environ 120 :
  **estimation, non mesurée**.
- v2 : un achat de `^VIX` le 23/11 à 31,38, arrêté le 27/11 à 24,02 : perte inscrite de 208 sur le VIX au comptant,
  qui ne se négocie pas. Pas d'estimation de l'équivalent : l'écart entre le VIX et ses contrats à terme dépend de
  l'échéance.
- Le livre « secteurs » n'est pas touché : il exclut `equity_index`.

**Non corrigé.** La correction est simple (une classe pour les taux et une pour la volatilité, hors du domaine
« actions » et hors des actifs négociables, gardés comme entrées), mais elle change l'univers des deux moteurs pendant
la période fantôme : elle se date et s'applique aux deux. Décision de l'auteur attendue (séance des défauts ou tout de
suite). Le classement des autres symboles en `^` du registre n'est pas relu au-delà de ces quatre.

### 4. Avis remis à l'auteur sur Q7 (05/12/2026)

**ETF.** D'accord, en distinguant ce que l'ETF contient :
- ETF de secteur (ITA, SOXX, XLV, classe `etf_sector`) : déjà dans le domaine « actions », dans l'étude de classement et
  dans les paniers du livre « secteurs ». Rien à changer.
- ETF thématiques d'actions (URA, BATT, classe `etf_strategic`) : ils détiennent des actions (mines, fabricants), mais
  sont rangés dans les « matières premières ». Proposition : les passer dans le domaine « actions », sous leur secteur,
  par une règle écrite dans le protocole avant toute donnée.
- ETF de marché ou de pays (SPY, EEM, un ETF de pays) : ce ne sont pas des secteurs. Dans un livre relatif, l'ETF de
  marché est la couverture (ACWI) ; un ETF de pays est un autre pari (un pays contre le monde), et les chemins « pays »
  d'OMEGA ne classent pas mieux que le hasard dans la mesure relative (IC −0,04). En observation, jusqu'à une mesure.
- OMEGA ne note que les actifs du registre (80 le 01/12, dont 5 ETF). Les ETF cotés dans l'archive (secteurs SPDR,
  SMH, COPX, PICK, EEM…) n'ont pas d'appréciation. Le classificateur automatique (`ticker_classifier`) donne la classe
  `etf` à un ETF hors de sa liste d'ETF stratégiques, et `omega_bulletin.DOMAINS` range `etf` dans « autre » : un tel
  ETF serait invisible pour la mesure et pour le livre. ITA, SOXX et XLV ont reçu `etf_sector` par une autre voie
  d'inscription, non relue : la classe d'un ETF ajouté est à vérifier.

**Obligations.** D'accord sur le fond : la crise d'un État passe à ses banques, qui détiennent sa dette, et aux
entreprises dont la note de crédit est plafonnée par la sienne. Mais :
- ce que le système a : la courbe américaine au jour (`^IRX`, `^FVX`, `^TNX`, `^TYX`), les ETF obligataires américains
  (TLT, IEF, HYG, LQD), les changes de pays en crise (TRY, INR, TWD, KRW, PKR, KZT, PHP), tous archivés au jour ; les
  taux longs de l'OCDE (France, Allemagne, Italie, Espagne, Royaume-Uni, Japon, Canada) par FRED, **au mois** ;
- ce qu'OMEGA en fait déjà : une **fragilité** (amplitude, pas direction), `SOVEREIGN_CEILING`, à seuils fixés à la
  main (taux à 10 ans : États-Unis 4,80 / 5,20 %, OAT 3,5 / 4,0 %, Bund 2,8 / 3,1 %, JGB 3,5 / 4,0 % ; écart OAT-Bund
  80 / 100 points). Ces seuils n'ont jamais été mesurés ;
- ce qui manque : les taux souverains au jour hors des États-Unis, les CDS, les taux des pays émergents, où se
  produisent la plupart des crises monétaires. Des sources quotidiennes gratuites (banques centrales) restent à
  **essayer** avant d'être supposées ;
- proposition : une étude à part, avec son protocole écrit d'abord, sur le modèle du signal précurseur (délai minimal,
  placebo, seuil fixés avant). Question : un épisode de stress souverain (saut du taux, de l'écart au Bund ou au Trésor
  américain, chute de la monnaie) est-il suivi d'une moins bonne tenue de l'indice du pays et de ses grandes entreprises
  contre ACWI ? Si oui, il entre dans OMEGA comme une source (« stress souverain du pays X », avec ses chemins vers les
  banques et les grandes entreprises du pays), et se mesure par le classement d'OMEGA comme le reste : Q1 reste
  respectée. Les seuils actuels de `SOVEREIGN_CEILING` entrent dans la même étude ;
- les données au mois sont trop lentes pour des horizons de 3 à 10 séances : elles peuvent décrire un régime, pas
  annoncer un mouvement.

**Recommandation** : Q7 = les actions et les ETF d'actions (de secteur et thématiques, reclassés), les ETF de marché et
de pays en observation ; les obligations, une étude à part, qui n'entre dans OMEGA qu'une fois mesurée.

### 5. Décisions de l'auteur (05/12/2026, dans la soirée)

- **Q7 : la recommandation est retenue.** L'univers du moteur unique comprend les actions et les ETF d'actions (de
  secteur, et thématiques reclassés dans les actions par une règle du protocole). Les ETF de marché et de pays restent
  en observation. Les obligations font l'objet d'une étude à part, protocole écrit d'abord ; elles n'entrent dans OMEGA
  qu'une fois mesurées.
- **Correction de `^TNX` et du VIX : tout de suite.**

### 6. Correction : rendements et indices de volatilité, observés, jamais négociés

**Règle.** Les rendements et les indices de volatilité de l'univers déclaré de l'archive (familles `rates` et
`volatility` de `Flask/modules/archive/prices.py` : `^IRX`, `^FVX`, `^TNX`, `^TYX`, `^VIX`, `^VIX3M`) restent des
entrées, mais ne sont ni décidés, ni négociés, ni mesurés parmi les actions. La règle se lit sur l'identifiant de
l'actif ou ses tickers (`config.observed_only_family`, `config.tradable`).

**Choix de la correction.** La classe `equity_index` n'est pas changée. Elle sert de clé à une centaine de lectures
(composantes de la tension, tables du v2, OMEGA, archive) ; la changer aurait modifié les entrées des moteurs bien
au-delà du défaut, sans pouvoir tout vérifier. La règle s'applique donc aux points de décision, d'exécution et de mesure :

| Point | Fichier | Effet |
|---|---|---|
| Déclencheur du scan | `signal_aggregator.py` | La tension reste lue (et compte dans le stress global) ; aucun déclenchement, `blocked_by: not_tradable` |
| Candidats du v2 | `tradebot_tasks.v2_candidates` | Ni candidat, ni place libérée |
| Décision du v1 | `tradebot_tasks._build_trigger_context` | Aucun dossier, aucune décision : `skipped: not_tradable` |
| Décision du v2 | `tradebot_v2_tasks.decide_and_record` | Idem |
| Ouverture, v1 et v2 (ordres en attente compris) | `risk_manager.can_open_position`, `risk_v2.can_open` | Refus `not_tradable`, sans note « faute de place » : l'ordre ne revient pas |
| Domaine de mesure | `omega_bulletin.domain_of` | `taux` et `volatilité` au lieu de `actions` (bulletin d'OMEGA, étude de classement, livre « secteurs ») |
| Tableau de bord | `templates/tradebot_dashboard.html` | Le motif `not_tradable` s'affiche en clair : « observé, jamais négocié (taux ou volatilité) » |

Une position déjà ouverte sur l'un de ces actifs au moment du déploiement se gère jusqu'à sa sortie (stops, horizon) ;
aucune n'en ouvre de nouvelle.

**Non couvert.** La route d'analyse manuelle du super-administrateur (`/api/analyze/<actif>`) peut encore enregistrer une
recommandation sur ces actifs ; aucune position ne peut s'ouvrir.

**Tests** (`Flask/modules/tradebot/tests/test_observed_only.py`, 7 tests, tous en échec sur l'ancien code) :

| Test | Sur l'ancien code |
|---|---|
| `test_a_yield_and_the_vix_are_observed_not_traded` | échoue : fonction nouvelle |
| `test_neither_engine_may_open_a_position_on_a_yield_or_the_vix` | **échoue** : `(True, 'ok')` |
| `test_the_v1_sale_of_the_10_year_yield_of_10_november_is_refused_without_a_capacity_note` (cas réel du 10/11) | **échoue** : la vente s'ouvre |
| `test_neither_engine_takes_a_decision_on_the_vix_or_a_yield` (achat du VIX, v2) | **échoue** : `'action': 'BUY', 'executed': 'opened'` |
| `test_the_v2_never_picks_a_yield_or_the_vix_as_a_candidate` | **échoue** : `^VIX` candidat |
| `test_the_scan_reads_the_vix_tension_but_never_triggers_a_decision_on_it` | **échoue** : déclencheurs `['GOLD', '^VIX']` |
| `test_a_yield_is_not_measured_among_equities` | **échoue** : `'actions'` |

Les doublures (carnets, Redis, base, scan) prouvent la logique, pas l'état du serveur. Suite du Trade-Bot : 442 réussis,
0 échec.

**Bascule.** La correction change l'univers des deux moteurs pendant la période fantôme, de la même façon pour les deux.
- **Fusion et déploiement** : #251, fusionnée le 05/12/2026 à 23:51:12 CET (`4a7fc4c`), déployée à 23:51:22 CET
  (22:51:22 UTC, dossier `20261205-235122`), un samedi, Bourses fermées. Elle est reportée au tableau des dates de
  bascule.
- **Preuves** : CI verte sur `b64286f` (test, lint, sécurité) ; suite complète locale sur la même tête, 4 779 réussis,
  67 sautés, aucun échec.
- **Effet** : les décisions sont coupées dès le déploiement ; les refus d'ouverture ne peuvent apparaître qu'à partir des
  séances du lundi 07/12.

**Contrôle sur le serveur** (lecture seule ; commande A6 de `ETAT_AVANCEMENT.md`) : les actifs suivis que la règle
reconnaît, les positions et ordres en attente sur eux, et, depuis le déploiement (`DEPUIS`), les décisions, ouvertures et
refus. Attendu : aucune ouverture, aucune décision hors analyse manuelle.

**Premier contrôle (commande A6, dimanche 06/12/2026, `DEPUIS` = 2026-12-05).** Positions ouvertes sur ces actifs : 0.
Ordres en attente : 0. Décisions : 0. Ouvertures et refus : 0. Ce relevé couvre aussi le samedi 05/12 avant le
déploiement, un week-end, Bourses fermées : il ne prouve pas encore la règle, il établit qu'aucune position héritée n'est
à gérer. Première ligne, transmise ensuite : `Actifs suivis observés seulement : {'^TNX': 'rates', '^VIX':
'volatility'}` : sur le registre du serveur, la règle reconnaît les deux actifs du défaut, et eux seuls. À relancer
après la séance du lundi 07/12, avec `DEPUIS='2026-12-05 23:51:22+01'`.

**Relevé A6 du 07/12 au soir, après la séance** (`DEPUIS` = 2026-12-06, soit le lendemain du déploiement) :
- positions ouvertes : 0 ; ordres en attente : 0 ;
- décisions sur `^TNX` et `^VIX` : 0 ; ouvertures et refus : 0.

Pas même un refus d'ouverture : ces actifs n'atteignent plus le stade de la décision. La correction est vérifiée sur une
séance ouverte.

## Addendum du 06/12/2026 (143) — Protocole du moteur unique : validé par l'auteur, trois réglages à confirmer

Protocole : `Flask/modules/tradebot/protocols/unified_engine.md`, écrit le 06/12/2026 sur les décisions Q1 à Q7 du 05/12
(addendum 142). Le moteur unique est le livre « secteurs », avec cinq changements. Aucun code n'est changé : le
protocole fixe ce qui sera construit avant la réactivation.

### 1. Décisions de l'auteur (06/12/2026)

| Point | Décision |
|---|---|
| U1 | Les ETF thématiques d'actions (URA, BATT) entrent dans les paniers de leur secteur : « c'est même capital ». Il faut aussi pouvoir les discriminer (§ 2) |
| U3 | Règle de stabilité choisie, après l'étude des sauts, par un critère qui ne lit aucun cours : diviser au moins par deux les allers-retours de 24 h des notes de secteur, au plus court retard |
| U5 | Le modèle de langue rédige l'explication et garde un rôle quand le sens est « évident » mais non déclenché : « on ne coupe pas totalement les ailes du LLM ; il a son importance, et doit seulement être calibré suivant les règles de trading définies » (§ 3) |
| U6 | Tables du v2 publiées par secteur, en observation |
| U7a | Le moteur unique remplace le livre « secteurs » ; sa validation (S6) devient la sienne |
| U7b | Moteurs v1 et v2 arrêtés à la réactivation, exports archivés |
| U8 | Validation de S6 ; variantes descriptives : sans déclencheur, sans règle de stabilité, sans ETF thématiques, sans intervention du modèle de langue |

**Q4 précisée.** L'addendum 142 retirait le modèle de langue de la décision. La décision U5 lui rend un rôle borné.
Dans la zone où les règles n'agissent pas, il peut avancer le rééquilibrage d'un secteur, au sens et à la taille fixés
par la note d'OMEGA. Le protocole exige un seul modèle, sans remplaçant, pour que les décisions restent reproductibles
(point retenu de l'addendum 141).

### 2. Pourquoi OMEGA distingue mal les ETF thématiques (constat du 06/12, code et export du 01/12)

- OMEGA lit URA et BATT par un seul matériau (`omega_directions._ASSET_MATERIALS` : uranium, lithium), comme un
  producteur concurrent. Seul REMX est lu par ses positions (`fund_holdings.FUNDS`).
- Sur les 42 jours de l'export, URA a eu un sens 2 jours, BATT 7, contre 27 pour ITA et 28 pour SOXX. Dans la
  publication du 01/12, l'exposition de URA était nulle.
- Une valeur notée 0 compte dans la moyenne du secteur : ces ETF dilueraient la note de leur secteur (énergie 15 → 16
  valeurs, « rare » 3 → 4 au registre du 01/12).
- Suite fixée par le protocole :
  - essayer les fichiers de positions des émetteurs (Global X, Amplify), sans contourner aucune restriction d'accès ;
  - à défaut, les garder lus par leur matériau et publier la limite ;
  - dans tous les cas, publier leur nature et leur contribution à part de celles des actions.

### 3. Réglages proposés, à confirmer avant toute donnée de validation

| Réglage | Proposition |
|---|---|
| Seuil d'intervention du modèle de langue | Écart de la note stabilisée à sa référence d'au moins 0,10 ; le déclencheur reste à 0,25 |
| Modèle | Un seul, nommé, à température 0, choisi sur les essais du banc ; aucun remplaçant |
| Budget | Au plus une consultation par secteur et par jour |
| Lecture des ETF par leurs positions | Selon l'essai des fichiers des émetteurs |
| Règle de stabilité | Selon l'étude des sauts et le critère d'U3 |

### 4. Ce qui n'est pas vérifié

- Que les fichiers de positions de Global X et d'Amplify soient téléchargeables depuis le serveur : non essayé.
- La fréquence des cas « sens évident, non déclenché » (écart entre 0,10 et 0,25) : non mesurée. Le rejeu de
  développement (U11) la donnera, avant le choix du budget.

## Addendum du 06/12/2026 (144) — Étude des sauts d'OMEGA (moteur unique, U3, étape 1) : les artefacts dominent

**Cadre.**
- Protocole : `Flask/modules/tradebot/protocols/unified_engine.md`, U3 ; définitions fixées avant tout calcul (commit
  `08dcaee`), puis corrigées avant tout calcul (commit `81ffdd3`). La correction classe comme intermittent le retour
  d'une composante à l'état des 24 heures précédentes ; les tests ont montré que, sans elle, ce retour comptait comme un
  changement durable.
- Module : `Flask/modules/tradebot/omega_jumps_study.py`, avec 6 tests sur des publications construites à la main. Les
  tests prouvent la logique du classement, pas les données.
- Commande : `python -m Flask.modules.tradebot.omega_jumps_study <export>`.
- Aucun cours n'est lu.

**Données.** Export du 01/12/2026 : 2 254 publications d'OMEGA (10/10 au 01/12). Les composantes ne sont archivées que
pour 778 d'entre elles, depuis le 15/11 à 06:30 UTC.

### 1. Résultats

**Toute la période, sans classement** : 2 731 sauts d'actifs (écart de 0,25 ou plus entre deux publications), 325 sauts
de secteurs, dont 199 allers-retours (61 %).

**Période avec composantes (15/11 au 01/12)** — 460 sauts d'actifs :

| Classe | Sauts | Part |
|---|---|---|
| Seuil de cohérence | 11 | 2 % |
| Composante intermittente | 287 | 62 % |
| Changement de chemin durable | 81 | 18 % |
| Variation d'intensité | 81 | 18 % |
| Non classé | 0 | — |

Les deux premières classes sont des candidats artefacts : **298 sauts sur 460 (65 %)**.

**Secteurs** : 48 sauts, dont **24 allers-retours**.
- Ces allers-retours viennent pour 21 d'une composante intermittente, pour 2 d'une variation d'intensité, pour 1 du seuil
  de cohérence, et d'aucun changement durable.
- Les semi-conducteurs en font 20 (29 sauts), la défense 4 (8 sauts). Les autres secteurs ont 2 sauts au plus et aucun
  aller-retour.

**Composantes des candidats artefacts** :

| Composante | Sauts | Chemin |
|---|---|---|
| `theatre:RED_SEA` | 156 | 150 par le gallium : « Point chaud : Yémen → Chine → Europe → GALLIUM — UE-27 (approvisionnement) », puis le prix mondial |
| `source:mkt_conflict_events` | 43 | « Articles de conflit (titres, 24 h) → Semiconductors » |
| `theatre:UKRAINE_WAR` | 30 | événements fusionnés : Crimée, Kharkiv |
| `theatre:GULF` | 20 | Ormuz → pétrole → cuivre ; pétroliers |
| `theatre:SOUTHEAST_ASIA_STRAITS` | 20 | 10 par le gallium, côté États-Unis |
| Seuil de cohérence | 11 | ITA, gaz naturel, cuivre |

Les changements durables viennent surtout de `theatre:US` (63).

### 2. Cas relus à la main : le gallium

**ASML, le 16/11.** Le chemin « Yémen → Chine → Europe → gallium UE-27 » vaut −0,702 à 15:49. Il disparaît entièrement de
16:21 à 17:25, et revient à 17:52 à la même valeur. Pendant ce trou :
- les points chauds restent présents (19 chemins, puis 11) ;
- les 8 chemins par le gallium tombent à 0.

La note des semi-conducteurs passe de −0,40 à 0, puis revient.

**Le gallium seul.** Sur la période, ses chemins tombent à 0 onze fois. Le cuivre tombe en même temps 4 fois, le
tungstène 2 : ce n'est pas toute la couche des matériaux qui manque. Le titane, lui, tombe à 0 vers 03:00–05:30 UTC sur
8 nuits.

**Mécanisme (code).**
- Les nœuds de matériaux viennent des clés Redis `flux:risk:{MATÉRIAU}:{RÉGION}`. Elles sont écrites chaque heure, à la
  minute 0, par `precompute_flux_risk`, avec une durée de vie de 2 heures.
- `omega_graph` (section 5) ne lit que les scores de 50 ou plus. Un score absent (`None`) y provoque une erreur de type,
  avalée en silence, et le matériau est sauté.
- `corridor_wiring` ne relie un corridor à un matériau que si la région de destination figure parmi les régions du
  matériau.
- Sans le nœud du gallium, aucun chemin du Yémen n'atteint les semi-conducteurs.

**Non établi.** La cause exacte n'est pas établie, car l'export ne garde pas l'historique de `flux:risk`. Trois causes
sont possibles :
- un recalcul qui échoue jusqu'à l'expiration de la clé (deux échecs suffisent, ce qui collerait avec un trou d'environ
  1 h 30) ;
- un score absent ;
- une région passée sous 50.

La troisième est moins probable : le score du gallium valait 83,5 dans le graphe du 01/12, pour les trois régions.

### 3. Conséquence pour le protocole (U3, étape 2)

**Les artefacts dominent** : 65 % des sauts d'actifs, et 21 des 24 allers-retours de secteur. Le protocole prévoit
alors de corriger la cause dans OMEGA avant de choisir une règle de stabilité. La correction dépend de la cause, que la
commande A7 (lecture seule, `ETAT_AVANCEMENT.md`) doit établir sur le serveur. Deux pistes, à décider après A7 :
- un recalcul qui échoue : garder la dernière mesure avec son âge, dans une limite déclarée. C'est la règle S3c déjà
  appliquée aux entrées géopolitiques du scan ;
- un score absent : l'absence est dite, pas avalée en silence.

Les autres candidats (articles de conflit, événements fusionnés de l'Ukraine, Ormuz) ne sont classés que par leurs
chemins. Ils n'ont pas été relus un par un : ce peut être des mesures bruitées plutôt que des artefacts.

### 4. Relevé A7 du 06/12/2026 au soir (serveur, lecture seule) : le calcul horaire est tué par sa limite de temps

**État des clés** (vers 20:15, heure du serveur) :
- 81 clés `flux:risk:*`, aucune sans score.
- Gallium : 82,76 dans les trois régions, calculé à 20:04–20:05.
- Cuivre : 74,97.
- Tungstène : 58,34. Ses indicateurs : 1 mesuré sur 5, 2 tirés du catalogue, 2 absents.
- Titane : 32,88, sous le seuil de 50. Il n'a donc pas de nœud dans le graphe.
- Sept matériaux sont entre 40 et 60, dont le tungstène et l'arsenic.

**Journal du 06/12, de 06:00 à 20:00** : 15 passages du calcul horaire, dont **7 tués par la limite dure de 1 200 s**
(10:00, 11:00, 12:00, 13:00, 14:00, 16:00, 18:00). Les 8 passages réussis durent 522 à 1 020 s, près de la limite souple
(1 080 s). Plusieurs passages ne démarrent qu'avec plusieurs minutes de retard (08:22 pour 08:00), signe d'une file
`data` chargée.

**Ce que le code fait d'un passage trop long** (relu le 06/12) :
- L'exception de la limite souple (`SoftTimeLimitExceeded`) hérite d'`Exception`. Elle est attrapée par le
  `except Exception` de chaque matériau, comme une erreur ordinaire, et la boucle continue jusqu'à ce que la limite dure
  tue le processus.
- Les matériaux non atteints ne sont pas rafraîchis, et rien ne le dit.
- Leur clé, d'une durée de vie de 2 h, expire après deux passages incomplets. Le nœud disparaît alors du graphe d'OMEGA,
  avec tous les chemins qui y passent.
- Le gallium est au rang 9 sur 27 matériaux : un passage ralenti avant lui ne l'atteint pas.
- Le verrou anti-doublon de la tâche dure 900 s, moins que les passages réussis les plus longs.

**Conclusion.** Les disparitions du gallium et des autres matériaux viennent d'abord d'un calcul horaire qui n'arrive
pas au bout dans le temps imparti. C'est un artefact de collecte, pas une lecture d'OMEGA.

**Deuxième source de bascule.** Les scores proches de 50 (tungstène, titane) font entrer et sortir un matériau du graphe
quand le score composite franchit le seuil. Ce composite est calculé sur un ensemble d'indicateurs qui varie (« absent
2/5 »).

**Non établi.**
- Le lien direct entre les passages tués du 06/12 et les trous des chemins du gallium dans les publications archivées.
  La commande A8 le vérifie.
- La cause de la lenteur : quels appels de la collecte ralentissent un passage.

### 5. Relevé A8 du 06/12/2026 au soir : le lien n'est pas établi pour le 06/12

- **Chemins du gallium.** Dans les publications archivées du 06/12, ils sont présents à chaque scan (8 chemins), malgré
  les 7 passages tués. Le gallium, au rang 9, a été atteint avant chaque arrêt.
- **Ce que cela laisse.** Le lien entre passages tués et disparitions du gallium reste plausible pour les jours de
  l'export (un passage ralenti avant le gallium ne l'atteint pas), mais il n'est pas démontré.
- **Lenteur.** Au passage de 21:00, en cours pendant la commande, il a fallu 13 minutes pour atteindre le 7e matériau.
  Deux calculs ont pris chacun environ 260 s : néodyme puis dysprosium, région Amériques. Cela ressemble à une attente
  qui expire.

### 6. Décision de l'auteur (06/12/2026) et correction (U3, étape 2)

Décision : les points 1 à 3 proposés ; âge maximal de 3 heures.

**Collecte** (`Flask/tasks/scheduled_tasks.py`, `precompute_flux_risk`) :
- les clés les plus anciennes d'abord : une clé absente ou sans date passe en tête (`flux_risk_order`) ;
- un budget de 1 000 s, sous la limite souple de 1 080 s : aucun calcul ne commence au-delà ;
- à la limite souple, arrêt propre. Le passage rend `success: False` avec la liste des clés non rafraîchies, au lieu de
  continuer jusqu'à la limite dure (règle 4) ;
- chaque calcul de plus de 30 s est inscrit au journal (`calcul lent`), pour trouver les appels qui ralentissent ;
- chaque clé porte sa date de mesure (`stored_at`, UTC) ;
- durée de vie de 3 h, égale à l'âge maximal. Elle est réglée à 3 h, et non aux 6 h d'abord proposées : les autres
  lecteurs de ces clés ne vérifient pas leur âge (dossier du v1, Investo-Meter, indice logistique, alertes,
  archiviste). Ils lisent désormais une valeur de 3 h au plus, au lieu de 2 h ; le catalogue des données déclare 12 h
  pour cette source ;
- le verrou anti-doublon dure 1 200 s, autant que la limite dure.

**Route d'analyse** (`Flask/fluxStrategiques/app_integration.py`) : la clé qu'elle écrit porte aussi sa date de mesure.

**Lecture par OMEGA** (`Flask/lib/omega_graph.py`, `flux_risk_nodes`) :
- un score se lit avec son âge, jusqu'à 3 h. Au-delà, le matériau est absent (`stale`) ;
- un score absent n'est plus avalé par une erreur de type : la clé est comptée dans `no_score` ;
- l'état de la lecture est publié dans les métadonnées du graphe (`meta.flux_risk`) ;
- le nœud porte l'âge de sa mesure (`measured_age_s`) ;
- un HHI absent est dit « non disponible », au lieu d'un 0. Défaut ancien, trouvé en relisant : la clé `hhi` n'existe
  pas au premier niveau des données écrites par la collecte. Le texte du nœud affichait donc toujours « HHI
  concentration: 0 ». Ce texte n'entre dans aucun calcul.

**Non corrigé.**
- La cause de la lenteur : les journaux des calculs lents la montreront.
- Le seuil de 50 (tungstène, titane) : il relève de la règle de stabilité (U3, étape 3).

**Tests** (`Flask/modules/tradebot/tests/test_flux_risk_freshness.py`, 5 tests) :

| Test | Sur l'ancien code |
|---|---|
| `test_the_soft_time_limit_stops_the_run_and_names_the_keys_not_refreshed` | **échoue** : succès annoncé, la boucle continue |
| `test_the_oldest_keys_are_refreshed_first` | **échoue** : le gallium d'abord |
| `test_each_key_carries_its_measurement_date_and_lives_as_long_as_omega_reads_it` | **échoue** : `7200` au lieu de `10800` |
| `test_a_run_out_of_time_budget_starts_no_new_computation` | **échoue** : les 6 clés calculées |
| `test_omega_reads_a_material_score_with_its_age_and_drops_it_past_three_hours` | échoue : fonction nouvelle |

Les doublures (Redis, application, agrégateur) prouvent la logique, pas l'état du serveur.

**Bascule.** La correction change les entrées d'OMEGA, donc celles des deux moteurs, de la même façon. Le v1 lit aussi
les clés `flux:risk` directement, dans son dossier.
- **Fusion et déploiement** : #252, fusionnée le 06/12/2026 à 22:28:33 CET (`5492625`), déployée à 22:28:49 CET
  (21:28:49 UTC, dossier `20261206-222849`), un dimanche, Bourses fermées. Elle est reportée au tableau des dates de
  bascule.
- **Preuves** : CI verte sur `84c9b8e` (test, lint, sécurité) ; suite complète locale sur la même tête, 4 790 réussis,
  67 sautés, aucun échec.

**Contrôle après le déploiement.**
- Journal du calcul horaire : les lignes `calcul lent`, et à la place des `Hard time limit`, des arrêts nommés
  (`arrêté (budget)` ou `arrêté (soft_time_limit)`).
- Commande A8 : la date de mesure des clés et les chemins du gallium.
- Commande A9 (`ETAT_AVANCEMENT.md`) : âge des clés, lecture publiée par OMEGA et journal depuis le déploiement.

### 7. Relevé A9 du 07/12/2026 vers 16:30 (serveur) : la correction tient, la lenteur s'aggrave

**Ce qui marche.**
- Les 81 clés sont datées, d'un âge de 0,35 à 2,09 h.
- OMEGA publie sa lecture : `{"read": 81, "no_score": [], "stale": [], "max_age_s": 10800}`.
- Chaque nœud de matériau porte l'âge de sa mesure (de 1 167 à 7 359 s).
- Aucun matériau n'a quitté le graphe.

**Journal du calcul horaire, depuis le déploiement.** Les passages arrêtés le disent et nomment les clés non
rafraîchies ; l'ordre par ancienneté les reprend au passage suivant.

| Passage (heure du serveur) | Clés calculées | Fin |
|---|---|---|
| 04:00 | 81 | complet |
| 05:00 | 81 | complet |
| 06:00 | 81 | complet |
| 07:00 | 81 | complet |
| 08:00 | 47 | arrêté (budget) ; lithium 304 s |
| 09:00 | 77 | arrêté (budget) |
| 10:00 | 78 | arrêté (budget) |
| 11:00 | 81 | complet |
| 12:00 | 51 | arrêté (budget) ; nickel 319 s |
| 13:00 | 81 | complet |
| 14:25 environ | ? | **tué par la limite dure** (14:45) |
| 15:00 | 37 | arrêté (budget) ; arsenic 515 s |
| 16:00 | 27 | arrêté (budget) ; manganèse (Amériques) 622 s |

**Lecture.**
- **Calculs lents.** La première région d'un matériau prend souvent 30 à 60 s (arsenic, cobalt, graphite, europium,
  lithium). Certains calculs prennent 5 à 10 minutes (lithium 304 s, nickel 319 s, arsenic 515 s, manganèse 622 s).
- **Le passage tué de 14:25.** La limite souple est tombée pendant un appel bloqué. L'exception n'est levée qu'au retour
  de l'appel. Si elle naît dans `analyze_material_risk`, son propre `except Exception` l'attrape ; elle donne alors un
  rapport sans score, compté dans `no_score`.
- **Conclusion** : certains appels externes n'ont pas de délai, ou un délai de plusieurs minutes.
- **Seuil de débit.** Pour qu'aucune clé ne dépasse 3 h, chaque heure doit en rafraîchir 27 en moyenne (81 en trois
  passages). Le passage de 16:00 en a rafraîchi exactement 27. Si le débit baisse encore, des matériaux dépasseront
  3 h. Ils seront alors absents du graphe, et la métadonnée le dira.

**Ce que fait chaque calcul** (`risk_aggregator.analyze_material_risk`, relu le 07/12) :
- production (Banque mondiale), gouvernance (WGI), historique des prix (yfinance) ;
- commerce de l'année précédente (Eurostat ou Comtrade, par région) ;
- signal médias (GDELT en cache, RSS), puis enrichissement narratif.

La production, la gouvernance et le commerce de l'année précédente sont des données annuelles. Elles sont pourtant
redemandées pour chaque région, à chaque heure.

**Non établi** : lequel de ces appels bloque. Le journal donne la durée du calcul entier, pas celle de chaque appel.

### 8. Décision de l'auteur (07/12/2026) et correction : étapes chronométrées et bornées

**Décision** : les trois points proposés après A9.
1. Chronométrer chaque étape du calcul d'un matériau.
2. Ne plus redemander par région les données qui n'en dépendent pas.
3. Borner chaque étape par un délai.

**Diagnostic de l'auteur, consigné comme chantier.** Le problème profond vient de l'ordonnancement des tâches périodiques
(beats) et des workers. Il a été réglé sur la limitation des appels, qui est budgétaire et non logicielle : seuls des
quotas d'API gratuits sont utilisés. Cet ordonnancement a été optimisé pour l'état du logiciel à son instant ; le
logiciel a évolué depuis.

Le chantier « workers et beats » est **une charge de travail à régler avant l'arrêt du site (15/12)**, une dernière fois,
mais après les tâches déjà programmées. La correction ci-dessous en traite le symptôme dans le calcul des risques des
matériaux, pas la cause.

**Ce qui existait déjà.** Les appels à la Banque mondiale, à Eurostat et à Comtrade passent par l'appelant commun
(`fluxStrategiques.optimized.prioritized_caller`) : délai de 15 à 30 s, cache de 24 h des réponses réussies. La
gouvernance (WGI) est en cache 7 jours. Ces appels ne pouvaient donc pas, seuls, bloquer 5 à 10 minutes. Les étapes sans
délai propre :
- les prix (yfinance, puis repli AKShare) ;
- l'appel direct à GDELT quand son cache est vide ;
- la presse ;
- l'enrichissement narratif ;
- les boucles pays par pays de la production et de la gouvernance.

**Correction.**
- **Collecte** (`Flask/fluxStrategiques/data_collector.py`) :
  - chaque étape (production, gouvernance, prix, commerce) a un délai (`bounded_stage`, `STAGE_TIMEOUT_S`) ;
  - au-delà, l'étape rend None et son nom entre dans `timeouts` : l'indicateur est absent, et le rapport dit pourquoi ;
  - la durée de chaque étape entre dans `timings` ;
  - la production, la gouvernance et les prix sont collectés une fois par matériau et réutilisés une heure pour ses trois
    régions, absences comprises, pour que les trois régions lisent les mêmes indicateurs. Le commerce reste demandé par
    région.
- **Agrégateur** (`risk_aggregator.analyze_material_risk`) : les médias et l'enrichissement narratif sont bornés de la
  même façon. L'enrichissement travaille sur une copie du rapport : hors délai, il finit en arrière-plan sans y toucher.
- **Calcul horaire** (`precompute_flux_risk`) :
  - la ligne `calcul lent` donne la durée de chaque étape et les étapes coupées ;
  - chaque clé porte ses étapes coupées (`timeouts`).

**Délai retenu : 60 s par étape**, au lieu des 30 s évoquées. Un calcul normal complet prend déjà 30 à 60 s pour la
première région d'un matériau (relevé A9). Avec 30 s par étape, des étapes normales seraient coupées, et les indicateurs
apparaîtraient et disparaîtraient d'une heure à l'autre, ce qui recréerait des sauts. 60 s coupent les blocages de 5 à
10 minutes. Si les durées publiées montrent qu'une étape normale dépasse 60 s, la valeur se revoit.

**Limite connue.** Un fil bloqué ne s'interrompt pas en Python : il finit en arrière-plan, et sa réponse tardive est
ignorée. Le groupe de fils des étapes est borné à 4 : si 4 fils restent bloqués, les étapes suivantes attendent leur
tour, et le délai les coupe.

**Défaut introduit puis corrigé avant tout commit.** Dans la première version, une étape tournait dans un fil sans le
contexte de l'appelant. Le calcul horaire s'exécute dans un contexte d'application Flask, qu'un fil ne reçoit pas de
lui-même. Une étape qui lit `current_app` (prix, presse, enrichissement narratif) aurait échoué à chaque passage, avec
« Working outside of application context ». Essai fait en relisant le diff. L'étape tourne désormais dans une copie du
contexte de l'appelant (`contextvars.copy_context().run`). Un quatrième test le vérifie :
`test_a_stage_runs_in_the_application_context_of_its_caller`.

**Tests** (`Flask/fluxStrategiques/tests/test_flux_stage_bounds.py`, 4 tests ; les trois premiers échouent sur l'ancien
code, le quatrième porte sur le contexte des fils, nouveau) :

| Test | Sur l'ancien code |
|---|---|
| `test_a_stage_that_blocks_is_cut_and_the_report_says_so` | **échoue** : le calcul attend l'appel bloqué (1,5 s) |
| `test_the_material_data_is_collected_once_for_its_three_regions` | **échoue** : production demandée 3 fois |
| `test_the_report_carries_stage_durations_and_a_blocked_media_stage_is_cut` | **échoue** : le calcul attend les médias |

S'y ajoute, dans `test_flux_risk_freshness.py`, la vérification que chaque clé porte ses étapes coupées. Les doublures
prouvent la logique, pas la vitesse des API réelles.

**Effet sur les moteurs.** Les scores restent ceux de la même formule. Seules changent la fraîcheur des données de
matériau, réutilisées une heure entre les régions, et l'absence d'un indicateur dont l'étape dépasse 60 s. Cela touche
les entrées d'OMEGA, donc les deux moteurs, de la même façon : bascule à dater au déploiement.

**Contrôle après le déploiement.**
- Au journal, les lignes `calcul lent` avec le détail des étapes : l'étape qui ralentit s'y lit.
- Les passages : complets, ou arrêtés par le budget, et plus aucun `Hard time limit`.
- Commande A9 : âge des clés, lecture publiée par OMEGA.

### 9. Déploiement de la #253 et premiers relevés (07/12/2026 au soir)

**Bascule.** #253 fusionnée le 07/12/2026 à 18:26:24 CET (`12989d5`), déployée à 18:26:37 CET (17:26:37 UTC, dossier
`20261207-182637`). Au journal : workers redémarrés à 18:27:17, calcul de préchauffage envoyé à 18:28:26. Un lundi,
Bourses européennes fermées, New York ouverte. Ligne au tableau des dates de bascule, v1 et v2.
Preuves : CI verte sur `f4884a1` ; suite complète locale, 4 794 réussis, 67 sautés, aucun échec.

**Relevé A9 du 07/12 au soir**, quatre passages depuis le déploiement :

| Passage | Clés | Durée | Fin |
|---|---|---|---|
| 18:28 (préchauffage) | 81 | 955 s | complet |
| 19:04 environ | 81 | 921 s | complet |
| 20:00 environ | 76 | 1 026 s | arrêté (budget) |
| 21:05 environ | 81 | 775 s | complet |

- **Ce qui a disparu** : plus aucun calcul de 5 à 10 minutes, aucune étape coupée par son délai, aucun `Hard time
  limit`. Les deux arrêts forcés du 07/12 (14:45 et 18:21) sont antérieurs au déploiement.
- **Clés** : toutes datées, de 0,61 à 0,81 h. OMEGA lit les 81 : `{"read": 81, "no_score": [], "stale": []}`.
- **Les étapes lentes, enfin lisibles** : les médias (15 à 43 s) et la gouvernance (15 à 16 s quand elle n'est pas en
  cache). La production, les prix, le commerce et l'enrichissement narratif prennent moins d'une seconde.
- **Défaut de ma correction.** Le signal médias (`_compute_media_intelligence`) ne dépend pas de la région. Il est
  pourtant encore calculé pour chacune des trois régions d'un matériau : je ne l'ai pas mis dans la mémoire par
  matériau, qui ne couvre que la collecte. C'est l'étape la plus lente.
- **Ce que le relevé ne couvre pas** : trois heures, un soir. Les blocages de 5 à 10 minutes étaient survenus l'après-midi
  (12:00 à 16:00). Un relevé A9 après un après-midi complet reste à faire.
- **Les passages restent proches du budget** (775 à 1 026 s pour 1 000 s). Le reste relève du chantier « workers et
  beats ».

### 10. Décision de l'auteur (07/12/2026 au soir) et correction : le signal médias, une fois par matériau

Décision : corriger tout de suite le défaut relevé au § 9, puis lancer la PR.

**Correction** (`risk_aggregator.analyze_material_risk`) :
- le signal médias est calculé une fois par matériau et réutilisé une heure (`MATERIAL_MEMO_S`) pour ses trois régions ;
- un délai dépassé est réutilisé lui aussi : chaque région dit que l'étape a été coupée ;
- le rapport porte `media_memo` (réutilisé ou non).

C'est le point 2 de la décision du § 8, appliqué à l'étape que la collecte ne couvrait pas.

**Tests** (`Flask/fluxStrategiques/tests/test_flux_stage_bounds.py`, 2 tests de plus) :

| Test | Sur l'ancien code |
|---|---|
| `test_the_media_signal_is_computed_once_for_the_three_regions_of_a_material` | **échoue** : médias calculés 3 fois |
| `test_a_media_stage_cut_by_its_delay_is_said_for_each_region` | passe : non-régression (la coupure reste dite pour chaque région) |

Les doublures prouvent la logique, pas la durée réelle de l'étape.

**Effet attendu** : les deux régions suivantes d'un matériau ne paient plus les 15 à 43 s de l'étape médias. À vérifier
par A9 après le déploiement. Comme les précédentes, la correction touche les entrées d'OMEGA, donc les deux moteurs.

**Bascule.** #254 fusionnée le 07/12/2026 à 22:49:35 CET (`2df2bb6`), déployée à 22:49:49 CET (21:49:49 UTC, dossier
`20261207-224949`), un lundi, Bourses fermées. Elle est reportée au tableau des dates de bascule. Preuves : CI verte sur
`dddd604` ; suite complète locale sur la même tête, 4 796 réussis, 67 sautés, aucun échec.


## Addendum du 12/12/2026 (145) — Relevés A9 et A5 : la #250 tient ; la #254 divise par deux la durée du calcul horaire, mais des calculs isolés échappent encore aux bornes de la #253

Reprise après quelques jours sans session. Les deux commandes ont été réécrites le 12/12 (`ETAT_AVANCEMENT.md`, § 6) :
A9 résume chaque passage du calcul horaire depuis la #253 au lieu des 60 dernières lignes du journal ; A5 compte à part
les sorties d'avant et d'après la #250. Toutes deux sont en lecture seule ; l'auteur les a lancées le 12/12.

### 1. Relevé A9 du 12/12/2026 : calcul horaire des risques des matériaux, du 07/12 18:26 au relevé

**État au relevé** : 81 clés datées, âgées de 0,27 à 0,39 h ; aucune étape coupée au dernier calcul ; OMEGA lit les
81 (`meta.flux_risk` : `no_score` et `stale` vides) ; 21 nœuds de matériaux dans le graphe.

**Passages** (heure du serveur ; 819 lignes du journal) :

| Période | Jour | Passages | Complets | Arrêtés au budget | Tués (limite dure) | Sautés (doublon) | Durée médiane / max (s) | Clés non rafraîchies |
|---|---|---|---|---|---|---|---|---|
| #253 | 07/12 (dès 18:26) | 5 | 4 | 1 | 0 | 0 | 921 / 1 026 | 5 |
| #254 | 07/12 (dès 22:49) | 2 | 2 | 0 | 0 | 0 | 393 / 399 | 0 |
| #254 | 08/12 | 24 | 19 | 3 | 2 | 0 | 541 / 1 200 | 148 |
| #254 | 09/12 | 26 | 23 | 1 | 0 | 2 | 504 / 1 015 | 36 |
| #254 | 10/12 | 26 | 21 | 5 | 0 | 0 | 472 / 1 081 | 197 |
| #254 | 11/12 | 27 | 23 | 3 | 1 | 0 | 472 / 1 200 | 122 |
| #254 | 12/12 (jusqu'au relevé) | 2 | 1 | 1 | 0 | 0 | 753 / 1 061 | 63 |

Aucun arrêt à la limite souple n'apparaît. Les clés non rafraîchies ne sont comptées que pour les arrêts au budget : un
passage tué n'écrit pas la liste des siennes.

**Lecture** :
- **La #254 fait ce qu'elle devait.** La durée médiane d'un passage tombe de 921 s (#253) à 472–541 s. Le signal médias
  n'est jamais calculé deux fois pour un même matériau dans un passage. 19 calculs lents réutilisent le signal (pas
  d'étape « medias »). Les 251 autres calculs lents (sur 271) sont pour la plupart la première région d'un matériau,
  qui paie gouvernance et médias (médianes 15,7 et 15,3 s), juste au-dessus du seuil d'écriture de 30 s.
- **Mais 16 passages sur 105 effectifs ne finissent pas** : 13 arrêtés au budget, 3 tués par la limite dure (08/12 à
  05:20 et 12:21, 11/12 à 06:22). Le défaut de fond du § 4 n'est pas réglé.
  - Neuf de ces seize passages sont arrêtés par un seul calcul de 477 à 1 103 s :
    - TITANIUM:AMERICAS 570 s (08/12) ;
    - ARSENIC:ASIAPAC 509 s (08/12) ;
    - LANTHANUM:EU27 735 s (09/12) ;
    - TUNGSTEN 361 puis 546 s (EU27 puis AMERICAS, 10/12) ;
    - HAFNIUM:EU27 975 s (10/12) ;
    - NEODYMIUM:EU27 815 s (10/12) ;
    - SILICON:EU27 1 103 s (11/12, passage tué) ;
    - GALLIUM:EU27 764 s (11/12) ;
    - TUNGSTEN:EU27 477 s (11/12).
  - Deux dépassent le budget de peu (79 et 76 clés calculées, le 10/12).
  - Pour les cinq autres, le calcul en cause n'est pas parmi les dix plus longs affichés. Ou bien il n'a pas laissé de
    ligne : un calcul en cours au moment de l'arrêt dur ne s'écrit pas.
- **Effet sur les données** : au relevé, toutes les clés sont fraîches, et un passage écourté laisse ses clés en tête
  du suivant (les plus anciennes d'abord). Deux passages incomplets se suivent deux fois.
  - Le 10/12 à 15 h et 16 h, sans conséquence : les 62 clés laissées à 16 h avaient été calculées par le passage de
    15 h.
  - Le 11/12 à 6 h et 7 h, conséquence possible. Le passage tué de 6 h n'a eu que 97 s avant le calcul de SILICON ;
    celui de 7 h a laissé 65 clés. Ces clés dataient du passage de 5 h : elles ont pu approcher ou dépasser 3 h avant
    celui de 8 h. Leur matériau aurait alors quitté le graphe d'OMEGA quelques minutes, avec la raison publiée dans
    `meta.flux_risk`. A9 lit l'état du moment : ce n'est ni établi ni exclu.

### 2. Ce que le code explique, et ce qu'il n'explique pas (lecture du 12/12)

Les dix plus longs calculs passent l'essentiel de leur durée **hors des étapes bornées** :
- TITANIUM:AMERICAS : 570 s, dont 0,1 s dans ses étapes ;
- NEODYMIUM:EU27 : 815 s, dont 38 s ;
- TUNGSTEN:EU27 : 477 s, dont 25 s.

Ou bien leurs étapes durent plus que leur borne de 60 s : prix 612 s **sans coupure** (LANTHANUM) ; prix 239,5 s et
commerce 153,9 s, coupés, mais bien après 60 s (HAFNIUM). Trois défauts :

1. **La limite souple est avalée** (défaut de ma #252). `analyze_material_risk` se termine par `except Exception`. Or
   `SoftTimeLimitExceeded` de Celery est une sous-classe d'`Exception` (vérifié : `billiard.exceptions`). L'arrêt
   propre de la #252, qui l'attend dans la boucle du calcul horaire, ne la voit pas quand elle survient pendant un
   calcul : le passage continue jusqu'à la limite dure. C'est le cas de SILICON le 11/12 : 1 103 s, rapport sans
   étapes, passage tué dans la même seconde.
2. **Des chemins non bornés hors des étapes** (défaut de ma #253, qui n'a borné que les appels de la collecte). Deux
   candidats sont trouvés à la lecture ; ce ne sont pas des causes établies :
   - quand l'étape « prix » n'apporte rien, l'indicateur de volatilité refait lui-même l'appel à yfinance, sans borne
     (`price_volatility.py`, `get_yfinance_prices`). La mémoire du matériau garde l'absence : chaque région refait donc
     cet appel ;
   - le délai de 15 s du connecteur yfinance (`connectors/yfinance.py`, `get_historical_data`) est illusoire. À
     l'expiration, la sortie du bloc `with ThreadPoolExecutor(...)` attend la fin de l'appel bloqué
     (`shutdown(wait=True)`).
3. **Des attentes bornées à 60 s qui durent 150 à 612 s.** Le fil qui attend n'a pas pu reprendre la main à temps.
   C'est le signe d'un blocage du processus ou de la machine : mémoire, swap, temps pris par l'hébergeur, ou un fil qui
   garde la main dans du code C. Le code ne permet pas de trancher ; seul le serveur le peut. Commande A10, en lecture
   seule : trace du processus pendant chacun des huit calculs, journal du même moment, tâches concurrentes, charge
   relevée par `sar` si le paquet sysstat est installé.

**Défaut trouvé en chemin, antérieur, non corrigé** (règle 3) : `calculate_zscore_anomaly` rend un z-score de 0,0
quand la série a moins de 21 prix ou une moyenne nulle. Ce zéro entre dans le score de volatilité
(`get_risk_score(volatility, max_dd, abs(z_anomaly.get("z_score", 0)))`). Il devrait rester absent.

Autre observation, pour le chantier des workers : 26 et 27 passages les 10 et 11/12, pour 24 heures. Un redémarrage
de l'application envoie un passage de plus (« pré-chauffe Redis », vu au journal du 07/12) : les deux déploiements du
11/12 en ajoutent probablement. Pour le 10/12, la cause n'est pas établie.

### 3. Relevé A5 du 12/12/2026 : la #250 tient

| Livre | Période | Sorties | Place ouverte | Au cours de la veille | Hors de la séance |
|---|---|---|---|---|---|
| v1 (`main`) | après la #250 (05/12, 01:21:47 CET) | 4 | 4 | 0 | 0 |
| v2 | après la #250 | 3 | 3 | 0 | 0 |
| v1 (`main`) | avant | 46 | 26 | 8 | 6 |
| v2 | avant | 41 | 23 | 5 | 1 |

- **Après la #250, aucune sortie place ouverte au cours de la veille.** L'échantillon est petit : 7 sorties.
- **Avant la #250, les 14 cas signalés sont ceux du relevé du 05/12** (§ 5 de l'addendum 140) : 11 réels, 3 faux (deux
  jours fériés, la division d'ITA).
- Seule différence : la séance du 04/12 est maintenant archivée. AMAT, sorti le 04/12 à 344,08, compte désormais
  « hors de la séance » (bas 318,34, haut 328,07), d'où 6 au lieu de 5 pour le v1.
- Son ouverture archivée est 327,09, et non 325,08 (lue alors dans le journal du livre « secteurs »). L'écart estimé
  de cette sortie devient environ −495 au lieu de −554. Celui du v1 devient environ −617 au lieu de −676, et, sans le
  faux stop d'AMAT du 05/11, environ +30 au lieu de −29. L'ouverture reste un repère approché ; ce n'est pas le cours
  réel au moment de la sortie.
- Défaut de libellé de la commande, corrigé dans `ETAT_AVANCEMENT.md` : « séance pas encore archivée » (4 en v1, 3 en
  v2, toutes avant la #250) se dit « séance absente de l'archive ». Pour ces sorties anciennes, la séance n'y viendra
  plus : jours fériés, trous de l'archive.

### 4. Bascules du 11/12 reportées

Les lignes S1, S28, S33 (#255, 11/12 02:07:42 CET), Q12 (#256, 11/12 16:16:32 CET) et S37 (à dater) du chantier
satellite sont reportées au tableau des dates de bascule (en tête de cet audit), d'après l'audit satellite, qui les
datait sans modifier ce tableau.

### 5. Ce qui n'est pas vérifié

- La cause des calculs de 360 à 1 103 s (§ 2, défauts 2 et 3) : candidats lus dans le code, non rapprochés du journal.
  C'est l'objet de A10.
- Qu'aucune clé n'ait expiré après deux passages incomplets de suite (§ 1).
- La lecture du journal par A9 et par A10 est essayée sur des lignes réelles (59 lignes du 07/12) et sur des doublures.
  A5 est essayée sur doublures. Les doublures prouvent la logique, pas les données.

### 6. Proposition à l'auteur (décision attendue)

Trois jours avant l'expiration du serveur, le plan de veille passe d'abord. Pour le calcul horaire :
- **lancer A10 maintenant.** Le journal et les relevés de `sar` disparaissent avec le serveur ;
- **ne rien déployer avant l'arrêt.** Les clés restent fraîches, et une correction changerait les entrées d'OMEGA,
  donc des deux moteurs, pour deux jours d'observation seulement ;
- écrire la correction pour la réactivation, dans le chantier des workers et des beats :
  - laisser passer la limite souple dans les `except Exception` du calcul ;
  - un seul chemin pour les prix : l'indicateur ne lit que ce que la collecte a apporté ;
  - le délai du connecteur yfinance qui n'attend plus l'appel bloqué ;
  - le z-score absent au lieu de 0,0 ;
  - chacune avec un test qui échoue d'abord sur le code actuel, et une bascule datée pour les deux moteurs.

### 7. Relevé A10 du 12/12/2026 (vers 01:47 CET) : ce que faisaient le processus et la machine

Pour chacun des huit calculs, la trace du processus qui le faisait, le journal du même moment et la charge relevée par
`sar` (paquet sysstat installé, relevés toutes les 10 minutes) :

| Calcul | Plus long silence du processus | Ce qui l'encadre |
|---|---|---|
| TITANIUM:AMERICAS (08/12) | 520 s | « Timeout après 15s » pour ATI, puis « Utilisation de TROX (251 points) pour l'analyse de volatilité » |
| ARSENIC:ASIAPAC (08/12) | 488 s | « Timeout après 15s », puis « Aucune donnée yFinance pour QRVO, SWKS » ; volatilité prise au catalogue (« HIGH ») |
| LANTHANUM:EU27 (09/12) | 602 s | appel akshare « Chargement historique sh000905 via stock_zh_index_daily », puis « Timeout API akshare après 10.0s » |
| TUNGSTEN EU27 puis AMERICAS (10/12) | 317 s, puis 530 s | chaque fois « Timeout après 15s » pour AII.TO : la même attente, une fois par région |
| HAFNIUM:EU27 (10/12) | 500 s | « Timeout après 15s », puis « Aucune donnée yFinance pour CCJ » ; lignes reçues par le journal 29 à 115 s après leur heure d'écriture |
| NEODYMIUM:EU27 (10/12) | 776 s | « Collecte complète », puis « Timeout après 15s pour MP » |
| SILICON:EU27 (11/12) | 947 s | « Timeout après 15s » (SOXX), puis à 06:20:09 « [yfinance] Error: get_historical_data(SOXX) » ; tué à 06:22:09 |
| GALLIUM:EU27 (11/12) | 609 s | fin de la gouvernance, puis « Aucune donnée yFinance pour WOLF » |

**Lecture** :
- **Défaut 2 confirmé.** Le délai de 15 s du connecteur yfinance se déclare, puis l'appel bloqué est attendu 5 à
  16 minutes, comme la lecture du code le laissait prévoir. Cela arrive hors des étapes bornées. Quand la collecte
  n'a pas de cours, l'indicateur de volatilité appelle yfinance lui-même (« pour l'analyse de volatilité »), et il le
  fait pour chaque région du matériau (TUNGSTEN).
- **Défaut 1 confirmé.** Le passage du 11/12 a commencé à 06:02:09. Sa limite souple (1 080 s) tombait à 06:20:09.
  À cette seconde même, le connecteur yfinance écrit son erreur générique : il a attrapé la limite souple avec son
  `except Exception`. Le calcul a continué, avec un second « Timeout après 15s » à 06:20:27, jusqu'à la limite dure.
- **Un quatrième défaut, latent**, trouvé en relisant la collecte pour la correction. Les cours d'un ticker sont
  gardés en mémoire (`_ticker_session_cache`) sans date ni durée, dans une instance qui vit autant que le processus
  Celery : un cours obtenu, ou un échec, resservirait tant que vit le processus. J'en avais conclu, à la lecture du
  code, que des cours resservaient des jours et que les mêmes matériaux revenaient pour cette raison. **A11 (§ 9) le
  dément** : chaque passage horaire tourne dans un processus neuf, et cette mémoire ne sert qu'à l'intérieur d'un
  passage. Les mêmes matériaux reviennent parce que leurs tickers se bloquent chez Yahoo, et que l'indicateur de
  volatilité les rappelle lui-même, hors de cette mémoire.
- **Défaut 3 : la mémoire de la machine.**
  - Machine : 8 processeurs, 24 Go de mémoire, 18,9 Go occupés au relevé, 5,8 Go de swap occupés sur 9.
  - Mémoire engagée : 152 à 178 % pendant les calculs.
  - Échanges avec le swap : de 3 à 823 pages par seconde. Les plus forts sont pendant ARSENIC (823 entrées et
    653 sorties par seconde), HAFNIUM (565 et 445) et NEODYMIUM (419 et 477).
  - Temps pris par l'hébergeur (`%steal`) : nul ; ce n'est pas lui.
  - Trois arrêts du noyau pour manque de mémoire, tous le 08/12 :
    - 03:36 et 06:00 : un processus Celery du service `geopol-slow-worker`, à 5,8 et 5,7 Go résidents ;
    - 08:31 : `llama-server`, du service `llama-assistant`.
  - Un processus arrêté plusieurs minutes est compatible avec cette pression : LANTHANUM, dont le délai akshare de
    10 s se déclare au bout de 10 minutes, et dont l'attente de 60 s de l'étape « prix » ne se réveille pas non plus ;
    lignes de HAFNIUM reçues en retard par le journal. Ce n'est pas établi : l'appel akshare peut aussi garder la main
    dans du code C. Le code du calcul ne le corrige pas ; c'est le chantier des workers.
- Pendant ces calculs tournaient aussi `omega_sweep` (75 à 1 044 s), `refresh_local_conflicts` (644 et 1 079 s),
  `fetch_conflicts_snapshot`, `build_homepage` et `generate_report`.

### 8. Réponse de l'auteur (12/12/2026) et correction écrite

**Réponse** : « On va poursuivre le plus possible. Le trade-bot n'a jamais été plus efficace que le hasard, c'est trop
dommage… Jusqu'au bout, on va tenter. »

**Correction** (écrite le 12/12 sur la branche de travail ; la PR et le déploiement restent à la demande de l'auteur) :
1. **Le délai du connecteur yfinance est tenu** (`connectors/yfinance.py`, `get_historical_data`). À son expiration,
   l'appel bloqué finit en arrière-plan, et sa réponse est ignorée comme elle l'était déjà. Aucune valeur ne change :
   le résultat d'un appel expiré était déjà une erreur. Seule l'attente disparaît. Le connecteur sert à d'autres
   modules, qui gagnent la même chose.
2. **Chaque calcul de matériau a 180 s** (`FLUX_CALC_LIMIT_S`) et tourne dans son propre fil. Le fil principal attend
   dans le code du calcul horaire : la limite souple de Celery y est levée et arrêtée proprement, quel que soit le
   `except Exception` du calcul. Un calcul abandonné laisse à sa clé sa dernière mesure, datée, et il est nommé
   (`abandoned`, « calcul abandonné après 180 s »).
3. **Les cours d'un ticker ne servent qu'une heure** (`MATERIAL_MEMO_S`), succès comme échecs ; au-delà, l'appel est
   refait. D'après A11 (§ 9), c'est sans effet sur les valeurs aujourd'hui, puisque chaque passage tourne dans un
   processus neuf. La correction le garantit si un processus en sert un jour plusieurs.

**Tests** : `Flask/fluxStrategiques/tests/test_flux_calc_bounds.py`, 5 tests, qui échouent tous sur l'ancien code
par leur comportement :
- délai de 0,3 s rendu au bout de 2,0 s ;
- calcul bloqué attendu 1,5 s ;
- passage « complet » malgré la limite souple ;
- cours non refaits une heure plus tard ;
- échec jamais retenté.

Ils passent sur le nouveau code. Les doublures (yfinance, agrégateur, Redis, et un signal SIGALRM qui lève
`SoftTimeLimitExceeded` dans le fil principal comme Celery avec SIGUSR1) prouvent la logique, pas les durées réelles.

**Ce que la correction ne fait pas** :
- le repli du catalogue pour la volatilité (`CATALOG_ESTIMATE`, signalé dans la provenance) et le z-score de 0,0
  (§ 2) restent tels quels ;
- les deux autres blocs `with ThreadPoolExecutor` du connecteur akshare (actions A, indices mondiaux) gardent le même
  défaut : non relus sur ce chemin ;
- la mémoire de la machine (défaut 3).

**Bascule** : le point 2 change des entrées d'OMEGA, donc des deux moteurs : une clé abandonnée garde sa dernière
mesure datée. Le point 1 ne change aucune valeur, mais doit rendre les passages plus souvent complets, donc les clés
plus fraîches. Le point 3, d'après A11, ne change rien aujourd'hui. La bascule se datera au déploiement, pour le v1 et
le v2 de la même façon. Le message du commit de la correction (`3f49994`) reprend l'hypothèse des cours « réutilisés
des jours », que A11 dément : la description de la PR le dira.

### 9. Relevés A11 et A12 du 12/12/2026 (vers 02:10 CET)

**A11 : les cours n'étaient pas réutilisés d'un passage à l'autre.**
- Depuis le redémarrage du 11/12 à 16:16, le journal compte 208 collectes de prix : 131 faites par un appel, 63
  servies par la mémoire, 14 sans aucun prix.
- Dix passages horaires ont eu lieu, chacun dans un processus différent ; aucun processus n'en a fait deux. Les traces
  de A10 (08 au 11/12) montrent aussi un processus différent à chaque calcul.
- Les 7 collectes servies par la mémoire, dans chaque passage, sont donc des tickers communs à plusieurs matériaux du
  même passage. C'est l'usage prévu.
- Le passage du 12/12 de 00:04 à 00:20 n'a obtenu aucun prix (6 collectes, toutes vides) : Yahoo n'a rien rendu. C'est
  celui que A9 montre arrêté au budget à 00:21:56, avec 18 clés calculées.
- Mémoire des processus Celery : les plus gros ont moins d'une heure (0,5 à 0,8 h) et déjà 1,3 à 3,0 Go résidents ;
  d'autres vivent 8,5 h, à 1,0 Go au plus. Ce relevé est pour le chantier des workers.

**A12 : la sauvegarde hors serveur fonctionne** (audit de la carte, partie 27).
- Minuterie de chaque nuit. Dernier passage le 11/12 de 03:46 à 03:48 CET (139 s), réussi ; suivant le 12/12 à 03:53.
- Destination : `rclone:gdrive:geopol-backup`, donc hors du serveur.
- Contenu du dernier passage :
  - PostgreSQL : dump texte de 5 520 Mo (3 084 Mo le 08/10), 756 Mo ajoutés avant compression ;
  - SQLite : 12 bases, 615 Mo ;
  - Redis : 25 Mo ;
  - configuration : 23 fichiers.
- Rétention et contrôle du dépôt : le dimanche ; dernier succès il y a 142 h, soit le 06/12.
- Google Drive : 15 Gio, dont 5,07 utilisés par Drive et 4,33 par les autres usages du compte, 5,6 Gio libres.
- Conséquence pour le plan de veille : la sauvegarde complète avec copie hors du serveur existe et tourne. Restent,
  avant l'arrêt :
  - un dernier passage contrôlé (`verify`) ;
  - le test de restauration dans une base jetable (partie 27.4) ;
  - la garde, hors du serveur, de la phrase secrète de restic et du jeton de rclone, qui ne sont pas dans la sauvegarde
    (partie 27.5).

### 10. Décisions de l'auteur (12/12/2026, vers 02:15 CET)

« Oui pour la PR et pour l'export E1 » :
- la correction du § 8 part en PR, pour un déploiement avant l'arrêt du serveur. La bascule des deux moteurs se datera au
  déploiement ;
- le dernier export du Trade-Bot (E1, `ETAT_AVANCEMENT.md`, § 6) est décidé. Il se lance le 14/12 après la clôture de
  New York (22:00 CET), pour couvrir la dernière séance : `estimer`, puis `exporter`. Son dépôt se fera sur la branche
  de données, comme le 01/12.

### 11. Fusion de la #258, relevés A13 et A14, ajouts à la sauvegarde, procédure de redémarrage (12/12/2026)

**Fusion.**
- La #258 est fusionnée le 12/12/2026 à 02:55:11 CET (`62ae81b`).
- CI verte sur `f8f48e8` : tests, lint, Node, sécurité, GitGuardian.
- Suite complète locale : 5 352 réussis, 67 sautés, aucun échec (commentaire de la PR). Elle a tourné avec un Redis
  local, que la CI n'a pas : sans lui, la version de redis-py de l'environnement d'essai réessaie chaque connexion, et
  un test de théorie des jeux n'avançait plus.
- L'auteur déploie le dimanche 13/12. La bascule des deux moteurs se datera alors.

**A13 (vers 02:20 CET) : inventaire des services.**
- Services de l'application :
  - `geopol` : Flask derrière gunicorn ;
  - `geopol-beat` ;
  - six workers Celery : `geopol-worker` (file `celery`, 3 processus, 500 tâches par processus), `geopol-data-worker`
    (`data`, 2, 100), `geopol-llm-worker` (`llm`, 1, 20), `geopol-slow-worker` (`slow`, 1, 200),
    `geopol-stream-worker` (`stream`, 3, sans limite), `geopol-tradebot-worker` (`tradebot`, 2, 100) ;
  - `geopol-bge-embed`, `ds-agent`, `llama-assistant` (Qwen2.5-1.5B Q8) ;
  - la surveillance : `geopol-celery-exporter`, `postgres_exporter`, `redis_exporter`.
- Services du système : nginx, `postgresql@16-main`, `redis-server`.
- Minuteries : `geopol-backup.timer` et `geopol-workers-restart.timer`. Cette dernière relance les workers ; avec la
  limite de tâches par processus, c'est ce qui donne un processus neuf à chaque passage horaire (§ 9).
- Ordre de démarrage : toutes les unités de l'application déclarent `After=redis-server`, aucune `After=postgresql`.
  Au démarrage de la machine, rien n'assure que PostgreSQL est prêt avant les workers.
- Versions :
  - système : Ubuntu 24.04.4 LTS ;
  - Python 3.12.3 dans l'environnement de l'application ; la CI teste en 3.11, qu'elle croit être la version du
    serveur : écart, pour la feuille de route ;
  - PostgreSQL 16.16, Redis 7.0.15, nginx 1.24.0, restic 0.16.4, rclone 1.60.1.
- Pas de crontab pour root ; `/etc/cron.daily/geopol-pgdump` existe.
- Disque : 387 Go, dont 141 libres ; le dossier de l'application pèse 162 Go.

**A14 : ce que la sauvegarde hors serveur ne contenait pas.**

| Élément | Taille | Décision du 12/12 |
|---|---|---|
| Unités `ds-agent`, `llama-assistant`, `llama`, `postgres_exporter`, `redis_exporter` (hors des motifs `*geopol*`, `*celery*`) | 4 Ko chacune | ajoutées (X1) |
| Site nginx actif `/etc/nginx/sites-enabled/geopol` : un vrai fichier, alors que seul `sites-available` était sauvegardé | 2 Ko | ajouté |
| `postgresql.conf`, `pg_hba.conf`, `redis.conf`, `/etc/letsencrypt`, `prometheus.yml`, base de Grafana | 2,6 Mo | ajoutés |
| Paquets réels du serveur (`pip freeze`, `apt-mark showmanual`) : yfinance 1.2.0 sur le serveur, 0.2.40 dans `requirements.txt` | 12 Ko | écrits dans `backups/` et ajoutés |
| Mémoire froide d'OMEGA (`instance/omega_archive`) | 116 Mo | ajoutée |
| Rapports (`instance/reports`) | 858 Mo | ajoutés |
| Exports LoRA, sauvegardes des marquages Q1a et Q25, `countries*.geojson` | 28 Mo | ajoutés |
| Dossier `data/` | 381 Mo | ajouté (contenu non examiné) |
| Index RAG (`instance/rag_indexes`) | 1,2 Go | laissés : recalculés par `geopol.rag.reindex_full` |
| `SOURCES/` (publications FMI, NBER, BRICS, Banque de France) | 636 Mo | à décider selon la place restante sur le Drive |
| `Flask/security_governance/bulk_data` | 807 Mo | à décider ; origine non établie |
| Fond de carte `static/data/basemap.pmtiles` (PMTiles v3, zooms 0 à 15, fichier du 28/08/2026) | 137,6 Go | laissé : se retélécharge (Protomaps) |
| Modèles de llama.cpp | 13,9 Go | laissés : publics |
| `instance/celerybeat-schedule` | 477 Mo | laissé : le beat le recrée. Taille anormale pour ce fichier : chantier des workers |
| Copies de bases corrompues, caches, historique de Prometheus (607 Mo) | — | laissés |

**X1 (vers 02:28 CET, décision de l'auteur).**
- Ce qui a été fait :
  - `/etc/geopol-backup.env` copié (`.avant-20261212`) ;
  - listes de paquets écrites dans `backups/` ;
  - ligne `GEOPOL_BACKUP_EXTRA` ajoutée : 22 chemins, tous présents, environ 1,4 Go.
- J'ai vérifié dans le code que ce réglage accepte des dossiers : les chemins vont tels quels à `restic backup`, sous
  l'étiquette `config`.
- Contrôles préalables de la sauvegarde : « OK ».
- Le premier envoi de ces ajouts est le passage de la nuit (12/12, 03:53). A12 le dira, avec la place restante.

**Procédure de redémarrage** : `Flask/modules/backup/PROCEDURE_REDEMARRAGE.md`, écrite le 12/12 d'après A12, A13, A14 et
la partie 27 de l'audit de la carte. Son étape PostgreSQL sera éprouvée par le test de restauration de V1, le dernier
soir. Le reste n'a jamais été joué de bout en bout.

### 12. Relevé A9 du 14/12/2026 (vers 01:40 CET)

Calcul horaire des risques des matériaux, du 07/12 18:26 au relevé, sans le déploiement de la #258 :

| Jour | Passages | Complets | Arrêtés au budget | Tués | Sautés | Durée médiane / max (s) | Calcul le plus long (s) |
|---|---|---|---|---|---|---|---|
| 12/12 | 26 | 20 | 5 | 0 | 1 | 536 / 1 145 | 307 |
| 13/12 | 24 | 19 | 4 | 1 (09:23:57) | 0 | 488 / 1 200 | 717 |
| 14/12 (jusqu'au relevé) | 3 | 3 | 0 | 0 | 0 | 417 / 485 | 31 |

- Au relevé : 81 clés datées, âgées de 0,05 à 0,15 h, toutes lues par OMEGA.
- Depuis la #254 : 425 calculs lents ; le signal médias n'est jamais calculé deux fois pour un matériau ; 17 étapes de
  gouvernance coupées à 60 s.
- Les 12 et 13/12 répètent le constat des §§ 1 et 7 : 9 arrêts au budget et un passage tué. Le 13/12 à 13:20,
  TERBIUM:EU27 prend 717 s, rapport sans étapes ; c'est impossible avec la borne de 180 s de la #258. Elle n'était donc
  pas en service à cette heure.
- Ce relevé ne dit pas si la #258 a été déployée ensuite. A9 ne reconnaît pas encore les lignes du nouveau code, dont
  la dernière ligne d'un passage, « (N erreurs, M abandonnés) ».
- Date du déploiement : à relever dans le dossier de sauvegarde, avec la bascule des deux moteurs.
- Les #259 à #261 (théorie des jeux, addendum 146) sont fusionnées depuis : le 12/12 à 23:36 UTC, le 13/12 à 02:45 UTC
  et le 14/12 à 00:29 UTC. Si un même déploiement les emporte avec la #258, les deux bascules auront la même heure.

### 13. Déploiements des 13 et 14/12/2026 : la #258 en service

Relevé de l'auteur du 14/12, vers 02:00 CET : commit déployé, trois derniers dossiers de sauvegarde, journal.
- **Commit déployé** (`.deployed_commit`) : `8926653`, la fusion de la #261.
- **Dossiers de sauvegarde** : `20261213-171214` et `20261214-013016`. Le précédent, `20261211-173843`, n'est pas
  relié ici à une PR.
- **Le nouveau code tourne.** Les passages se terminent par « Flux risk pré-calculé: 81/81 matériaux (0 erreurs,
  0 abandonnés) », à 00:09, 01:24 et 01:39 le 14/12 ; cette ligne n'existe qu'avec la #258.
- **Cibles confirmées par le `meta.json` de chaque dossier** (relevé de l'auteur du 14/12) ; aucun retour arrière.
  - `20261213-171214` (écrit à 17:12:51) : cible `0473355`, base `288991f`. Ce déploiement emporte la #258 et les #259
    et #260 (théorie des jeux, addendum 146), fusionnées le 13/12 à 00:36 et 03:45 CET.
  - `20261214-013016` (écrit à 01:31:03) : cible `8926653`, base `0473355`. Il emporte la #261, fusionnée à 01:29:58.
  - La base du premier montre aussi qu'aucun déploiement n'a eu lieu entre celui de `288991f` (#257, dossier
    `20261211-173843`) et le 13/12.
- **Lignes du tableau des bascules :**
  - la #258 et la « Vérité de la théorie des jeux » (#259 et #260) au 13/12 à 17:12:14 ;
  - la #261 au 14/12 à 01:30:16.

  Selon l'addendum 146, la théorie des jeux a publié de fausses déviations entre ces deux heures : risque global des
  scénarios, acteurs déviants de la voie v1, `nash_deviation_max` de l'Oracle. Une étude de la période fantôme doit
  traiter ces huit heures à part. C'était la nuit du dimanche au lundi : places européennes et américaines fermées, mais
  marchés continus actifs (cryptomonnaies, change, contrats à terme) et Tokyo ouvert à partir de 01:00 CET.
- **Premiers passages après le déploiement** (A9 du 14/12, § 12) :
  - le 13/12 de 18 h à minuit : un seul arrêt au budget, à 19:18, avec 76 clés calculées sur 81 ;
  - le 14/12 jusqu'au relevé : trois passages complets.

  C'est trop court pour juger. A9 reconnaît maintenant la période de la #258 et compte les calculs abandonnés : à
  relancer le 14/12 après un après-midi complet.

### 14. Sauvegarde vérifiée ; décisions de l'auteur du 14/12/2026 (vers 02:10 CET)

**Ajouts de X1 dans la sauvegarde.**
- L'instantané `config` du 13/12 à 03:49:55 (`fddcb278`) est le premier de la nouvelle liste de chemins.
- La dernière copie contient 1 880 fichiers des dossiers ajoutés : `omega_archive`, `reports`, `lora_exports`, `data/`.
- Google Drive : 5 Go libres.

**Décisions de l'auteur.**
- « On suivra ta recommandation pour la sauvegarde des publications, ce serait dommage d'en perdre » : `SOURCES` et
  `Flask/security_governance/bulk_data` entrent dans la sauvegarde (X2).
- L'arrêt du site recule de deux ou trois jours ; la date exacte est à préciser par l'auteur.
- La mise en veille se fait la nuit du 14 au 15/12 : X2, dernier export du Trade-Bot (E1), dernière sauvegarde contrôlée
  avec test de restauration (V1).
- Proposition, à confirmer : le dernier soir avant l'arrêt, relancer E1 pour couvrir les derniers jours et dater la
  pause dans l'audit. La sauvegarde de chaque nuit continue d'ici là.

### 15. Nuit du 14 au 15/12/2026 : A9 sous la #258, A1, X2, estimation de E1

Relevés de l'auteur, connecté à 23:09 CET. La bannière de connexion indiquait 91 % de la mémoire et 84 % du swap
occupés.

**A9 : la #258 sur un jour et demi** (du 13/12 à 17:12 au 14/12 vers 23:15) :

| Période | Passages | Complets | Arrêtés au budget | Tués | Calcul le plus long (s) | Calculs abandonnés |
|---|---|---|---|---|---|---|
| 13/12, après 17:12 | 7 | 6 | 1 | 0 | 292 | 2 |
| 14/12 | 24 | 21 | 2 | 1 (22:22:55) | 479 | 4 |

- **Ce que la #258 a fait.**
  - Plus aucun calcul de 10 à 18 minutes : le plus long passe de 1 103 s à 479 s.
  - Les calculs trop longs sont abandonnés et nommés : silicium, germanium, tungstène, lithium. Leur clé garde sa
    dernière mesure datée.
  - Au relevé : 81 clés datées, âgées de 0,02 à 1,07 h, toutes lues par OMEGA.
  - 88 % de passages complets le 14/12, contre 77 à 88 % du 08 au 13/12.
- **Ce qu'elle n'a pas fait.**
  - Les calculs abandonnés durent 190 à 479 s au lieu de 180 s.
  - Le passage de 22:03 est encore tué. Ses deux calculs du lithium finissent à 22:13:40 (189 s) et à 22:19:51
    (367 s). L'arrêt au budget aurait dû suivre aussitôt ; il n'a pas eu lieu, et le passage est tué à 22:22:55.
  - Le fil principal attend dans notre code, avec un délai : s'il ne reprend la main qu'avec des minutes de retard,
    c'est le processus lui-même qui est arrêté. C'est le défaut 3 du § 7 (mémoire et swap saturés, ou fil qui garde
    la main dans du code C). Le code du calcul ne peut pas le corriger ; c'est le chantier des workers.
- Je n'avais pas prévu ce cas : je comptais sur le délai de 180 s, et il suppose que le fil qui attend puisse reprendre
  la main.

**A1 : livre « secteurs » au 14/12 à 23:00** (état servant à la pause) :
- Valeur 101 565,37, pour un capital de 100 000 et un plus haut de 101 816,84 : brut +2 229,80, frais 585,81, emprunt
  78,62.
- Dernière rotation le 09/12 ; disjoncteur non déclenché.
- 26 positions, aucun ordre en attente :
  - vendeur des semi-conducteurs (ASML, TSM, NVDA, GFS, SOXX) ;
  - acheteur de l'agroalimentaire (CTVA, BG, NTR, ADM) ;
  - couverture ACWI de +12 642.
- Notes de référence : agri 0,143, semi −0,398, métaux 0,018, les autres à 0.
- Dernier déclencheur le 11/12 à 05:30 (défense, revenue à 0), dernière exécution le 11/12 à 16:00.
- ACWI au cache : 145,76, séance du 14/12.

**X2** : `SOURCES` et `bulk_data` ajoutés à `GEOPOL_BACKUP_EXTRA` ; contrôles préalables « OK ».

**E1 : estimation seulement** (22:12 UTC).
- Volume : 517,7 Mo en texte, dont 444 Mo pour les 3 447 observations du moteur v2 ; environ 130 Mo compressés, en
  7 morceaux de 20 Mo ; 151 Go libres.
- L'export n'a pas eu lieu. Le bloc a été collé dans le terminal : sans argument, la commande reste en mode
  « estimer », et changer la valeur par défaut dans le code Python n'y fait rien, car le mode vient de la ligne bash
  `MODE="${1:-estimer}"`. À relancer avec l'argument `exporter`.

**V1 : dernière sauvegarde contrôlée, réussie**, du 14/12 à 23:14 au 15/12 à 02:16 CET. L'auteur a transmis la sortie
complète le 15/12 ; une première copie, tronquée au collage, laissait croire la commande inachevée.
- **Passage de sauvegarde** terminé le 14/12 à 23:17:30 CET (188 s), les quatre parties « ok » :

| Partie | Instantané | Ajouté au dépôt | Source |
|---|---|---|---|
| postgres | `3e774b69` | 849 Mo | 5 644 Mo |
| sqlite | `76f3d447` | 104 Mo | 624 Mo, 12 bases |
| redis | `df47e7e0` | 32 Mo | 32 Mo |
| config | `71fca658` | 1 321 Mo | 2 871 Mo, dont `SOURCES` et `bulk_data` (X2) |

- **`verify` : « Vérification : OK ».**
  - 5 % des données du dépôt relues.
  - Le dernier dump est restauré dans un fichier : 5 644 Mo, 119 tables, 118 copies de données, ligne de fin présente.
  - Un instantané de chaque étiquette, daté du soir même.
- **Test de restauration** dans la base jetable `geopol_restore_test` : le dump passe sans erreur (`ON_ERROR_STOP=1`).
  - `series_archive` : 2 986 021 lignes restaurées, 2 988 296 vivantes à 02:16. Les 2 275 de plus ont été écrites
    après le dump.
  - `tradebot_audit_log` : 5 749 lignes restaurées, 5 761 vivantes.
  - Les séquences restaurées des tables du Trade-Bot valent les comptes de l'estimation E1 de 23:12 CET : journal
    5 749, décisions 7 270, positions 158, observations v2 3 447, ordres 80, épisodes 2 709, portefeuilles 2. Le dump
    est donc bien l'état de 23:15 CET.
  - La base jetable est supprimée et le dossier effacé à la fin, sans message d'erreur.
- **Ce que V1 n'éprouve pas.**
  - La restauration des instantanés SQLite, Redis et config : `verify` n'en relit que 5 %.
  - Une restauration depuis une autre machine, avec la phrase secrète de restic et le jeton de rclone gardés par
    l'auteur.
  - La place restante sur Drive. La colonne « ajouté » compte les données avant compression, et la place prise sur le
    Drive n'est pas relevée.
- L'auteur a relancé V1 le 15/12, avant que la sortie complète de la première exécution soit connue. Cette deuxième
  exécution n'était pas nécessaire ; son résultat n'est pas relevé ici.

**E1 : dernier export du Trade-Bot fait** le 15/12 à 03:13:18 UTC (04:13 CET), mode `exporter`.
- 14 fichiers, aucun échec.
- Archive `revue_tradebot_20261215-031318.tar` : 42,5 Mo en 3 morceaux, sha256
  `44f672ab5d4388eb3742134d7dc89e9442ca06fb543689a164abee4792228263`.
- Contenu principal :
  - 3 457 observations du moteur v2 (31,7 Mo compressés : l'estimation, à 130 Mo, comptait trop large) ;
  - 7 274 décisions, 158 positions, 5 766 lignes du journal ;
  - l'état du livre « secteurs » ;
  - 137 789 clôtures depuis 2025 ;
  - 11 377 histoires de l'Oracle et 180 399 de leurs signaux ;
  - 12 clés de Redis et le registre, dont les courbes de valeur des trois livres.
- **Déposé le 15/12** sur la branche de données `dev/donnees-revue-tradebot` (`df51876`, dossier
  `export_20261215/`). Contrôles faits avant le dépôt sur les trois morceaux reçus :
  - le sha256 de l'archive reconstituée est identique à celui de la sortie ;
  - les chemins de l'archive sont sûrs ;
  - les 14 fichiers sont conformes au manifeste ;
  - le balayage ne trouve aucun secret.

  Les copies du serveur (`/var/backups/geopol-export/revue_tradebot_20261215-031318*`) peuvent être supprimées.

## Addendum du 12/12/2026 (146) — Théorie des jeux : faux équilibres, Delta inventés, ignorance lue comme un risque

Vérification de l'audit du module « Théorie des jeux » (`THEORY.md`, audit Cline) contre le code : rapport complet dans
`Flask/modules/game_theory/VERIFICATION_AUDIT_2026-12-12.md`. Constats et corrections :

| # | Défaut | Correction |
|---|---|---|
| C1 | `GameSolver.nash` acceptait des solutions de moindres carrés sans contrôle et ne vérifiait pas l'indifférence dans le support : 4 scénarios sur 5 publiaient un équilibre principal faux, 79 % des équilibres renvoyés sur des jeux aléatoires étaient faux | Condition de Nash complète sur chaque candidat, résidu contrôlé ; tests de référence (dilemme du prisonnier, poule mouillée, chasse au cerf, pile ou face, pierre-feuille-ciseaux, jeux aléatoires) |
| C2 | `observe_behavior` partait d'une distribution écrite en dur et remplaçait les entrées absentes par 0 : sans donnée, Delta de 0,25 à 0,69 et projection « DEVIATION » | Observation par acteur seulement si toutes ses entrées à deux valeurs sont observées (`OBSERVATION_INPUTS`) ; sinon observation et Delta `None`, avec les entrées manquantes |
| C3 | Ignorance totale (Pl = 1) lue « escalade probable, risque élevé » ; projections de surveillance « low » sur entrée absente ; `overall_risk` « low » sans aucun niveau lu | Lecture sur le milieu de [Bel, Pl] ; « undetermined » si Pl − Bel ≥ 0,5 ; « low » de surveillance seulement sur entrée mesurée ; `overall_risk` « undetermined » sans niveau lu |
| C4 | Scénario générique : appel `robust_minimax(margin=)` en erreur, intervalle (valeur ± 1) inventé ; masses DS constantes ; observation uniforme | Ignorance totale, chaîne commune (composante à somme nulle, intervalles DS), aucune observation |
| C5 | Échecs du solveur rendus comme valeur 0,0 et stratégies uniformes | Valeur et stratégies `None`, raison dans `equilibrium_error` |
| C7 | Confiance DS = Bel × … : nulle dès que les preuves disaient le calme, d'où des intervalles de gains de largeur maximale | Confiance = (1 − ignorance) × (1 − 0,3 × conflit) |
| — | Agrégat `game_theory:aggregate:*` : ignorance 0,0 et pire risque « low » sans scénario lu | `None` |

**Entrées du Trade-Bot.** Le moteur v2 ne lit de la théorie des jeux que Bel, Pl, l'ignorance et la couverture
(`v2_inputs.py`), qui ne changent pas : sous ignorance totale, sa contribution était déjà nulle. Changent : les acteurs
déviants et la stabilité de Nash de la voie `AlgoDecider` (v1), le composite « théorie des jeux » de l'Oracle (lu par
les deux moteurs), le classement des scénarios du dossier et le contexte des LLM. La bascule se date au déploiement,
pour les deux moteurs à la fois (ligne « Vérité de la théorie des jeux » du tableau des dates de bascule).

**Non vérifié.** Valeurs de production (essais hors ligne, données absentes ou fournies à la main) ; rendu du
Quant-Lab ; `economic_coupling.py`, `actors.py`, `data_bridge.py` non relus en détail. Restent, sans valeur fabriquée
mais à nettoyer : des `or 0` dans les conditions des modificateurs de gains et dans des sommes de preuves, où une entrée
absente n'ajoute rien ; `freight_coverage or 0.0` (Mer Rouge) affaiblit la preuve du fret au plancher de 0,35.

**Contrôle sur le serveur** après déploiement : la commande du § 5 du rapport de vérification (équilibres vrais avec les
données vivantes), et `redis-cli GET game_theory:taiwan:latest` pour lire `delta_signals`, `observed_behavior` et
`overall_risk`.

**C8, couplage économique (même jour, décision de l'auteur : « corrige le couplage économique »).** `economic_coupling.py`
lisait `comtrade:bilateral:{A}:{B}`, que rien n'écrit (clé déjà relevée parmi les lectures sans écrivain, plus haut
dans cet audit), et retombait sur une table de couplages écrits en dur, ni sourcés ni datés, qui modifiaient les gains
de quatre scénarios et étaient publiés comme indice de couplage. Correction : couplage, modificateur et coût d'escalade
absents sans commerce mesuré (`status: absent`) ; fuite des capitaux calculée sur les seules valeurs refuges mesurées,
absente sinon. Tests : `game_theory/tests/test_economic_coupling.py` (5, tous en échec sur le code précédent).

**Écrivain du cache (même jour, demande de l'auteur).** Tâche hebdomadaire `geopol.game_theory.bilateral_trade`
(lundi 05:53, file `data`, `Flask/tasks/bilateral_trade_tasks.py`, mesure dans `Flask/modules/game_theory/
bilateral_trade.py`) : importations **annuelles** déclarées par partenaire (`get_partner_series`, `/data/v1/get`,
séries historiques ; remarque de l'auteur : les données récentes ont changé de disponibilité, certaines payantes avec
l'API V2), deux appels par paire (IR-US, CN-US, PK-IN) : totaux sur dix ans, puis chapitres SH des secteurs sur l'année
de pic et l'année récente. Mesure retenue par l'auteur (« niveau + déclin ») : niveau = moyenne géométrique des parts du
partenaire dans les importations de chacun, 10 % = couplage plein ; secteurs = année récente contre année de pic, sur
le panel des déclarants présents les deux années. Un pays qui ne déclare pas (ou plus de trois ans de retard) laisse le
couplage absent avec sa raison ; une paire en échec n'écrit rien (clé de 8 jours). Tendance mensuelle : absente.
Tests : `game_theory/tests/test_bilateral_trade.py` (8, connecteur doublé). **Non vérifié** : les vraies réponses de
COMTRADE pour ces paires (l'Iran déclare irrégulièrement : son couplage risque d'être absent) ; le nombre de lignes des
chapitres reste sous le plafond de 50 000 par estimation (2 déclarants × 2 années × 21 chapitres × ~230 partenaires).
Contrôle après la première collecte : `redis-cli GET comtrade:bilateral:CN:US`, puis la route
`/economic/api/macro/quant/game-theory/coupling?a=CN&b=US`. Effet : dès qu'un niveau est mesuré, le modificateur de gains
revient dans les matrices de la paire (Taïwan et levier chinois pour CN-US) : bascule à dater à la première collecte.

**Moindre engagement (même jour, décision de l'auteur : « nettoyer les `or 0` sans modifier le postulat de départ »).**
Une entrée absente prend son domaine. Gains : un modificateur dont la condition est inconnue (`PayoffModel`, logique de
Kleene) laisse le jeu ponctuel intact (Nash et Delta inchangés : 200 jeux tirés au hasard, identiques avant et après) et
élargit le jeu à intervalles du minimax robuste ; couplage non mesuré : son domaine entier ([−10 ; 8]) ; entrées sans
source (posture nucléaire, soutien iranien, recettes de Suez) : toujours inconnues. Preuves : enveloppe inférieure des
masses possibles (`envelope_mass`, évaluée aux bornes et aux points de rupture des seuils), le reste à Θ ;
renseignement de conflit, mesures d'État (7 j ≤ 30 j, pays le plus visé), frappes non signalées. La tension de conflit
garde ses deux canaux (preuve et gains), choix de l'auteur. Limite publiée : le moindre engagement vaut source par
source ; l'enveloppe du résultat combiné par la règle de Dempster n'est pas calculée. **Entrées du Trade-Bot**, mesurées
sur 30 jeux de données partielles tirés au hasard par scénario (avant / après) : Bel d'escalade monte un peu (+0,00 à
+0,09 : le statu quo fictif n'entre plus en conflit avec les preuves d'escalade dans la normalisation de Dempster), Pl
monte jusqu'à +0,43 et l'ignorance jusqu'à +0,43 ; 14 à 29 cas changés sur 30. Le moteur v2 lit Bel, Pl et l'ignorance
(milieu de [Bel, Pl] affaibli par 1 − ignorance) : bascule des deux moteurs à dater au déploiement, avec la ligne
« Vérité de la théorie des jeux ». Tests :
`game_theory/tests/test_least_commitment.py` (14 ; les 5 tests de comportement écrits sur l'API d'avant y échouent, le
test du jeu ponctuel y passe, comme voulu).

**Décision de l'auteur du 13/12/2026 : seuil d'ignorance confirmé.** Un scénario dont l'ignorance d'escalade
Pl − Bel atteint 0,5 ne publie aucun niveau de risque (« undetermined ») ; le seuil est gardé tel quel
(`ScenarioGame.UNDETERMINED_WIDTH`). L'exigence que toutes les entrées à deux valeurs d'un acteur soient observées pour
publier son Delta est remplacée le même jour par le Delta en intervalle (ci-dessous). Déploiement de la #259 prévu le 14/12/2026, selon les consignes de la #255 :
la bascule « Vérité de la théorie des jeux » se relève à ce déploiement.

**Delta en intervalle (décision de l'auteur du 13/12/2026).** Une entrée manquante du comportement observé prend son
domaine (moindre engagement) : le Delta devient [Δmin ; Δmax] et `delta_signals` publie Δmin, l'écart certain ; un
acteur sans aucune entrée observée reste sans Delta ; une entrée positive seulement absente (incidents, frappes) est
inconnue. Publié en plus : `delta_intervals` (résumé) et, par acteur, `strategy_bounds`. La règle précédente (Delta
retiré dès qu'une entrée manquait) aurait laissé la plupart des acteurs sans Delta : choix de l'auteur, faute de temps
pour relever plusieurs jours avant l'arrêt du serveur. Avec toutes les entrées, le Delta est inchangé (vérifié : 0,5903
et 0,5238 sur Taïwan, comme avant). **Entrées du Trade-Bot** : voie v1 (acteurs déviants : Δmin > 0,15), Oracle
(`nash_deviation_max`), projections (« DEVIATION » si Δmin > 0,3) ; des acteurs jusque-là sans Delta en reçoivent un :
bascule des deux moteurs avec la ligne « Vérité de la théorie des jeux » du déploiement du 14/12. Tests :
`game_theory/tests/test_delta_interval.py` (9 ; 7 en échec sur le code précédent, les 2 autres vérifient des
comportements inchangés). Limite : la tension de conflit, continue, est parcourue point par point (pas de 1) ; le
minimum de Δ entre deux points n'est pas calculé exactement.

**Delta contre le QRE (même jour, décision de l'auteur).** Relevé du serveur (13/12/2026, 20:35 UTC, après le
déploiement des #259 et #260) : Taïwan publiait « DEVIATION », risque global « high », Delta Chine 0,52 et États-Unis 0,65,
les États-Unis avec toutes leurs entrées mesurées et calmes. Cause : un Nash pur comparé à des tables d'observation
toujours étalées ; plancher de 0,40 à 0,52 selon la concentration de la table, et 0,46 à 0,73 avec toutes les entrées
calmes et mesurées, dans les cinq scénarios. Fausse indication (règle 8) depuis le déploiement : risque global des
scénarios, voie v1 du Trade-Bot (acteurs déviants), Oracle (`nash_deviation_max`), contexte des LLM ; le moteur v2 ne lit
pas le Delta. Correction : prédiction par l'équilibre à réponse quantale logit (McKelvey et Palfrey, 1995), λ estimé par
maximum de vraisemblance sur l'état calme de référence de chaque scénario (`CALM_REFERENCE`, convention publiée), publié
comme indice de rationalité ; Delta publié seulement si λ ≥ 1 et écart résiduel au calme < 0,2. Première calibration :
mer Rouge λ ≈ 2,2 et Cachemire λ ≈ 3,1 calibrés ; Ormuz, Taïwan et levier chinois non calibrés (λ entre 0 et 0,2 : les
gains nominaux n'expliquent pas le comportement de référence ; gains ou tables à revoir par l'auteur, ou comportement
réellement erratique, que la seule référence ne permet pas de distinguer). Le Delta en intervalle suit aussi le jeu
quand une entrée manquante est une condition de gains (défaut de la #260 trouvé en chemin : l'intervalle ne suivait que
l'observation). Contrôle des équilibres sur le serveur (13/12/2026, commande du § 5 du rapport de vérification) : les
cinq équilibres principaux vrais, 6 équilibres annoncés sur 6 vrais. Piste de recherche de l'auteur, non réalisée :
λ₀ moyen sur une phase du cycle séculaire de Turchin, λ = λ₀ × (1 − ignorance) ; exige des comportements observés sur
des décennies (bases ICB, MID). Coût de calcul : le couplage économique est gardé 10 minutes par instance de scénario
(sa source change une fois par semaine) et le jeu n'est reconstruit, pour l'intervalle du Delta, que pour les entrées
qui agissent sur les gains (première version : chaque analyse relisait Redis plusieurs fois et reconstruisait le jeu
2 652 fois pour Taïwan) ; analyse d'un scénario : 0,1 à 0,3 s hors lecture de Redis. Tests : `game_theory/tests/test_qre.py` (11) ; le test « aucune déviation au calme »
échoue sur le code fusionné (5 sur 5). Bascule des deux moteurs à dater au déploiement de cette PR.

## Addendum du 16/12/2026 (147) — Exports du 16/12 : les pertes du v2 sont ses coûts, le gain du v1 est la baisse du marché ; aucun choix d'actif ne bat le hasard

Question de l'auteur (16/12/2026) : les résultats restent au niveau du hasard ; « au pire », le Trade-Bot ne devrait
faire aucun gain, et ses pertes ne semblent pas cohérentes. Aucun moteur n'est changé par cet addendum : il consigne les
mesures.

### Matériaux et méthode

- Exports de l'auteur du 16/12/2026 :
  - `tradebot_decisions` : 5 023 décisions, du 17/09 au 16/12 à 18:30 CET ;
  - `tradebot_audit` : 5 112 événements, jusqu'au 16/12 à 21:13 CET.
- Export E1 du 15/12 à 04:13 CET (branche de données, `export_20261215/`) :
  - `tradebot_trades` : 156 positions closes, avec le brut, les frais, le glissement et l'emprunt du modèle de coûts ;
  - `tradebot_portfolio` : état des portefeuilles ;
  - clôtures archivées.
- Hasard : les mêmes positions (actif, dates, taille), sens tiré au hasard, 20 000 tirages. Le brut attendu est nul ; le
  net attendu est donc moins les coûts.
- Décomposition du brut de chaque position :
  - part du marché : sens × rendement d'ACWI × taille, ACWI pris de la dernière clôture avant l'entrée à la dernière
    clôture au plus tard le jour de sortie ;
  - part du choix de l'actif : le reste, soit sens × (rendement de l'actif − rendement d'ACWI) × taille, l'actif à ses
    prix d'exécution.
  - C'est une approximation : ACWI en clôtures, l'actif à ses cours d'exécution.
- Scripts de la session, non versionnés. Les chiffres sont ceux des exports du serveur ; aucune doublure.

### 1. Livres v1 et v2 : positions ouvertes depuis le 14/10 (v2.2) et closes au 15/12

| | v1 (publié) | v2 (fantôme) |
|---|---|---|
| Positions | 47 | 39 |
| Part de ventes | 77 % | 77 % |
| Brut | +1 917 | −159 |
| Coûts (frais, glissement, emprunt) | 1 425, soit 0,37 % de la taille par position | 557, soit 0,40 % |
| **Net** | **+492** | **−716** |
| Brut, part du marché | +2 204 | +1 |
| Brut, part du choix de l'actif | −287 | −160 |
| Choix de l'actif gagnant | 49 % des positions ; P(hasard ≥ réel) 0,52 | 51 % ; 0,55 |
| Hasard (sens tiré) : écart-type du brut | 3 763 ; P(hasard ≥ réel) 0,36 | 1 245 ; 0,55 |

- Portefeuilles au 15/12 à 04:13 CET : v1 100 526,84 (plus haut 104 486,73) ; v2 98 307,34 (plus haut 100 567,31),
  pour 100 000 chacun.
- Depuis : le v1 a perdu 307 brut sur INTC, vendu le 15/12 et sorti par son stop le 16/12 à 21:13.
- Marché, clôtures du 14/10 au 14/12 : ACWI −8,7 %, SPY −9,4 %, SOXX −25,3 %, ITA +6,9 %.

**Lecture.**
- Aucun des deux moteurs ne choisit ses actifs mieux que le hasard : la part du choix est négative et dans le bruit.
  C'est le constat de l'addendum 134, sur un mois de plus.
- Le v1 gagne parce qu'il vend dans un marché qui baisse : c'est le pari d'ensemble « la tension fait baisser »
  (addendum 134). Il ne se juge pas sur un seul climat de marché.
- Le v2 vend aussi 77 % du temps, mais sa part du marché est nulle : sur la durée de ses positions, courtes, ses ventes
  n'ont pas profité de la baisse.
- Ses pertes sont celles d'un moteur sans information. Les coûts font 557 ; les 159 de brut restants sont dans le bruit
  (écart-type de 1 245). Un moteur sans information ne finit pas à zéro : il perd ses coûts en moyenne. Seul un moteur
  qui ne négocie pas finit à zéro.

### 2. Livre « secteurs » (fantôme, depuis le 02/12)

- Valeur : 101 281,10 à la rotation du 16/12 à 15:30 CET, pour 100 000. Plus haut : 101 816,84 (relevé A1 du 14/12).
- Exposition nette nulle par construction (couverture par ACWI). ACWI a fait −5,3 % du 02 au 14/12.
- Contributions brutes par secteur, du 02 au 14/12 :

| Secteur | Brut |
|---|---|
| Semi-conducteurs (vendus) | +2 489 |
| Couverture ACWI | +728 |
| Défense (achetée) | −624 |
| Agroalimentaire | −380 |
| Métaux | −36 |
| Sans secteur au registre | −11 |
| **Total** | **+2 166** |

- Méthode : positions reconstituées par les 115 exécutions du journal (`shadow_sector_fill`, `shadow_sector_trade`)
  jusqu'au 14/12, marquées à la clôture archivée du 14/12.
- Contrôle : les coûts reconstitués font 585,8, contre 585,81 dans l'état du livre ; le brut fait 2 166, contre 2 230
  (relevé A1 du 14/12 à 23:00). L'écart vient des dates de marquage.

**Lecture.** Le gain tient à un pari : la vente des semi-conducteurs (SOXX −8,4 % du 02 au 14/12). La défense, l'autre
pari persistant d'OMEGA (addendum 135), a perdu. Ces deux semaines sont postérieures à la période de l'étude de
l'addendum 135 (23/10 au 23/11). Mais elles ne font qu'un épisode : rien à en conclure. La validation prévoit 26
rotations (protocole du moteur unique, U8).

### 3. La fusion des moteurs demandée par l'auteur

L'auteur (16/12/2026) propose de fusionner les moteurs en prenant ce qui fonctionne le mieux de chacun. Les mesures
confirment le fondement du protocole du moteur unique (addendum 143) :
- au niveau de l'actif, rien ne fonctionne mieux que le hasard, ni dans le v1, ni dans le v2 ;
- la seule information mesurée est entre secteurs (addendum 135), et c'est elle qu'exploite le livre « secteurs ».

La fusion décrite par ce protocole est le livre « secteurs », plus :
- du v1 : le modèle de langue, borné à l'explication et à l'avance d'un rééquilibrage (U5) ;
- du v2 : ses tables, publiées en observation (U6), et le modèle de coûts c1, déjà partagé.

Restent à fixer avant le code : la règle de stabilité (U3, étape 3), l'essai des positions de URA et BATT (U1) et les
réglages d'U5.

### Non vérifié

- Les coûts des positions fermées les 15 et 16/12 : ils ne figurent pas dans les exports du 16/12.
- La décomposition est approchée (voir la méthode).
- L'écart de 63 entre le brut reconstitué du livre « secteurs » et son état : attribué aux dates de marquage, sans
  contrôle position par position.

## Addendum du 17/12/2026 (148) — Proposition de l'auteur : frais comme niveau zéro, prolongation de deux semaines, stop à 16 % ; rejeu descriptif

**Proposition de l'auteur (17/12/2026).**
- Compter les frais comme le « niveau zéro » du gain.
- Une position arrivée à son horizon sans couvrir ses frais reste ouverte au plus deux semaines de plus.
- Elle sort plus tôt si un stop automatique, fixé à 16 % du cours, se déclenche. Cela fait environ 20 % de perte au
  plus sur la position, soit un cinquième de sa valeur, dans l'hypothèse d'un trading sans couverture ni levier.

Aucun moteur n'est changé par cet addendum.

### Rejeu (descriptif, sans valeur de preuve)

Matériaux : positions closes des livres v1 et v2 dont les coûts sont connus (modèle c1), dans l'export du 15/12.

Règle rejouée sur une position sortie à son horizon avec un net négatif :
- prolongation d'au plus 10 séances ;
- sortie dès que le brut couvre les frais : ordre au prix d'équilibre, touché par le haut ou le bas de la séance ;
- sinon sortie au stop de 16 % contre le prix d'entrée, en le testant d'abord quand les deux sont touchés le même jour ;
- sinon sortie à la clôture de la 10e séance ;
- l'emprunt des ventes est prolongé au prorata de la durée.

Cours : clôtures archivées, avec le haut et le bas de chaque séance, jusqu'au 14/12.

| Livre | Positions | Prolongées | Net sans la règle | Net avec la règle |
|---|---|---|---|---|
| v1 | 51 | 13 (7 autres sans cours archivé) | +622 | **−924** |
| v2 | 44 | 8 (3 autres sans cours archivé) | +222 | **−120** |

- Sur 19 positions prolongées et tranchées, 15 reviennent à l'équilibre. Elles gagnent ensemble environ 1 100, de 3 à
  165 chacune.
- Les 4 autres perdent ensemble environ 2 400 de plus :
  - vente d'AMAT, sortie au stop de 16 % : −1 684 au lieu de −107 ;
  - vente d'AI.PA : −809 au lieu de −285 ;
  - vente d'AIQUF : −562 au lieu de −212 ;
  - vente de CRARF : −311 au lieu de −55.
- Deux positions sont censurées : leur prolongation dépasse les cours archivés.

**Lecture.**
- La règle échange beaucoup de petites récupérations contre quelques grosses pertes : c'est la forme attendue. Sans
  information sur le sens, prolonger une position ne change pas son espérance. Cela allonge l'exposition au hasard, et
  l'emprunt des ventes court plus longtemps.
- Le seuil d'équilibre n'apporte pas de connaissance sur le cours. Ici, le résultat est nettement moins bon.
- Ce n'est qu'un échantillon de 21 positions prolongées, dans un seul climat de marché : il ne prouve rien dans un
  sens comme dans l'autre. Mais il ne donne aucune raison d'adopter la règle.

**Ce que l'idée garde de juste : les frais.** Ils sont la cause mesurée des pertes du v2 (addendum 147). Une façon d'en
tenir compte sans prolonger l'exposition, pour le moteur unique : une bande de non-transaction. À une rotation ou à un
déclencheur, un ordre n'est passé que si l'écart entre le poids visé et le poids tenu dépasse un seuil lié aux coûts.
Elle réduit les allers-retours, donc les frais, sans prétendre à un avantage. À proposer à l'auteur comme réglage du
protocole (U4), avant toute donnée de validation.

**Non vérifié.**
- Les 10 positions sans cours archivé sont laissées telles quelles.
- La règle n'est pas rejouée sur le livre « secteurs », qui n'a pas d'horizon par position.
- Les ouvertures en écart ne sont pas modélisées : le stop est pris à son niveau, alors qu'un cours qui ouvre au-delà
  ferait perdre davantage.
