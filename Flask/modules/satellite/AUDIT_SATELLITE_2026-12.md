# Audit et feuille de route du module Satellite — 07/12/2026

Demande de l'auteur (07/12/2026) : auditer et analyser le module « satellite », corriger les deux défauts vus sur le site
(fonds CartoDB encore proposés ; zoom de départ des couches), chercher les autres défauts, puis proposer corrections et
améliorations. La **feuille de route** (§ 8), rédigée après la validation du plan par l'auteur (07/12/2026), est la
référence du chantier. Le § 7 répond à la demande ajoutée lors de cette validation : les substituts des données
thermiques.

Ce document s'en tient aux constats, aux propositions et à leur planification. Il ne change aucun code.

---

## 0. Méthode

- **Code lu** : `Flask/modules/satellite/` (catalogue, services GIBS et FIRMS, routes, proxy WMS, jeton Copernicus),
  `static/js/satellite.js`, `templates/satellite_panel.html`, et les points où le reste du système consomme le module
  (`Flask/lib/omega_collector.py`, `Flask/tasks/scheduled_tasks.py`, `Flask/services/chart_generator.py`,
  `static/js/satellite_intelligence.js` pour /map).
- **Essai sur le site en production**, le 07/12/2026 entre 22:05 et 22:15 UTC : navigateur sans tête (Chromium),
  page `https://geopolanalytics.fr/satellite/` (même `satellite.js?v=7` que le dépôt). Chacune des 35 couches servies
  par `/satellite/api/layers` a été sélectionnée deux fois, depuis le zoom 2 puis depuis le zoom 12 (centre Paris) ;
  relevé du zoom final, des requêtes de tuiles et de leurs statuts, des erreurs de la console, captures d'écran.
- **Capacités officielles NASA GIBS** (`WMTSCapabilities.xml`, EPSG:3857, lues le 07/12/2026 vers 22:10 UTC) : chaque
  produit du catalogue comparé à sa déclaration (jeu de tuiles, format, période des dates).
- **API FIRMS du site** (`/satellite/api/firms/active`, `/grid`, `/health`) par source, et **série OMEGA**
  `thermal_total` sur 7 jours (`/api/omega/timeseries`).
- **Recherches** : fin de Terra et de Suomi NPP, quotas Copernicus, millésimes EOX (sources en fin de document).

**Effet de bord de l'essai, à connaître** : la sélection des 5 couches Copernicus, deux fois chacune, a consommé les
**10 appels horaires du quota global** Copernicus du site (affiché « 0/10 » à 22:06 UTC). Pendant l'heure qui a suivi,
aucun visiteur n'a pu charger une couche Copernicus. C'est aussi la démonstration du défaut C3 ci-dessous.

---

## 1. Synthèse

| # | Gravité | Constat | Règle touchée |
|---|---|---|---|
| **B3** | **Critique** | `thermal_total` d'OMEGA vaut **0,0 sur les 520 relevés des 7 derniers jours** : le collecteur lit FIRMS sur Suomi NPP, qui ne livre plus rien depuis le 02/11/2026. Un zéro fabriqué entre dans la dimension « environnement » d'OMEGA | Vérité 3, 4, 8 |
| **B2** | **Critique** | FIRMS : 2 des 3 couches lisent Suomi NPP et affichent « Aucun feu actif dans cette zone » ; la grille des feux de /map est vide depuis le 02/11 et /map retombe sur une couche GIBS qui ne peut rien afficher | Vérité 4, 6, 8 |
| **B1** | Élevée | Terra a cessé ses observations le 01/12/2026 : **6 couches MODIS Terra** (dont la couleur naturelle, couche « observation » de référence) sont vides, avec un message de succès et une date affichée | Vérité 2, 6 |
| **C1** | Élevée | `/satellite/api/advanced/token` remet le **jeton OAuth Copernicus du serveur** à tout visiteur anonyme ; le jeton circule dans l'URL des tuiles | Sécurité |
| **C2** | Élevée | Tout utilisateur inscrit peut **remplacer ou couper les identifiants Copernicus du serveur** pour tous ; le bouton « Couches Copernicus » appelle la coupure quand le mode est actif | Sécurité |
| **A1** | Moyenne (signalé) | Fonds CartoDB toujours au catalogue, malgré le commentaire qui les dit retirés ; leurs tuiles sont de toute façon bloquées par la CSP du module (fond vide) | Vérité 6 |
| **A2** | Moyenne (signalé) | La sélection d'une couche ne la démarre pas à son zoom exploitable le plus large ; au-delà du zoom natif, une couche GIBS disparaît ou bride la carte, selon le fond actif | — |
| B4–B10 | Moyenne | Glace de mer (série arrêtée le 01/09/2025), ESA WorldCover (source injoignable, 500 sur chaque tuile), indicateurs de santé factices, dates affichées ≠ dates servies, NDVI tiré de la « fraction de vert », badge LIVE | Vérité 2, 5, 6, 7 |
| C3–C5 | Moyenne | Quota Copernicus compté en jetons et non en tuiles ; limite de 100 requêtes/min qui s'applique aux tuiles du proxy ; CSP qui bloque Chart.js et GSAP | — |
| D1–D8 | Faible | Ergonomie et dette : pas d'étiquettes au-dessus de l'imagerie, FIRMS figé à l'emprise du chargement, choisir un fond retire la couche active, code mort, i18n | — |

---

## 2. Les deux défauts signalés

### A1 — Fonds CartoDB encore proposés

- **Cause** : `services/layer_catalog.py`, lignes 228-252, déclare toujours `cartodb_positron` et `cartodb_dark_matter`.
  Le commentaire des lignes 201-202 (« les fonds CartoDB ont été retirés pour cette raison ») décrit une intention qui
  n'a pas été menée au bout : le fond local a été ajouté, CartoDB n'a pas été retiré. La méthodologie publique (§ 1.12)
  affirme aussi que la plateforme ne dépend plus de CartoDB.
- **Mesure** : sur le site, CartoDB apparaît en 2ᵉ et 3ᵉ position de la liste (groupe « CARTODB »). Sa sélection
  produit **15 à 20 erreurs CSP par vue** : la politique de sécurité du module (`routes.py`, `add_security_headers`)
  n'autorise pas `basemaps.cartocdn.com`. Le fond devient vide, avec le message « Fond de carte chargé ».
- **Ce que le fond local sait déjà faire** : la bibliothèque `protomaps-leaflet` servie par le site connaît les
  variantes `light`, `dark`, `white`, `grayscale` et `black`. Positron et Dark Matter ont donc leurs équivalents locaux
  (`light` et `dark`), sans service extérieur.

### A2 — Zoom de départ des couches

- **Cause** : `satellite.js`, `loadLayerOnMap` (lignes 605-613) ne touche au zoom que si le zoom courant est **inférieur**
  à `min_zoom`. La carte ne dézoome jamais vers le niveau exploitable le plus large. Le bandeau prévu pour cela
  (`showZoomBanner`, `zoomToMinLevel`, `_pendingMinZoom`) n'est jamais armé : code mort.
- **Mesure sur le site** (zoom de départ → zoom final) :

| Couche | min déclaré | depuis z2 | depuis z12 | Attendu |
|---|---|---|---|---|
| GIBS (toutes) | 3 | 3 | **9, 8, 7 ou 6** (bridée au max de la couche) | 3 |
| Google, ESRI, s2cloudless | 5 | 5 | **12** | 5 |
| Copernicus Sentinel-2 | 10 | 10 | **12** | 10 |
| FIRMS, GEBCO, WorldCover | aucun | 2 | 12 | à définir |

  Depuis le zoom par défaut (5), une couche GIBS reste à 5 au lieu de démarrer à 3.
- **Second défaut, au-delà du zoom natif** : les couches tuilées reçoivent `maxZoom` = leur niveau natif (9 pour MODIS).
  Pour Leaflet, c'est le niveau **au-delà duquel la couche n'est plus affichée**. Deux comportements accidentels selon le
  fond :
  - avec le fond local (qui ne déclare pas de `maxZoom`), la carte prend le maximum des couches : elle est **bridée** au
    zoom 9, le bouton « + » se grise ;
  - avec un fond qui déclare 19 (OSM, ESRI Topo), on peut zoomer, et la couche GIBS **disparaît** sans message.

  GIBS répond d'ailleurs 400 à toute tuile au-delà du dernier niveau de son jeu de tuiles (essai : niveau 10 d'un jeu
  `Level9`). La bonne option Leaflet est `maxNativeZoom` (tuiles agrandies au-delà du natif), avec un avertissement
  honnête : au-delà du natif, l'image est agrandie, elle ne gagne aucun détail.
- **Défaut lié** : `loadFIRMSLayer` lit l'emprise de la carte juste après un `setZoom` animé, avant la fin de
  l'animation : la requête FIRMS porte sur l'emprise **d'avant** le zoom.

---

## 3. Autres constats

### B. Sources arrêtées et fausses indications

**B1 — Terra (MODIS) arrêté le 01/12/2026.** La NASA a mis fin aux observations de Terra le 1ᵉʳ décembre 2026 (orbite
en dérive, satellite conçu pour six ans) ; l'archive reste lisible. Dans les capacités GIBS, les produits Terra
s'arrêtent au 02/12/2026. Le panneau demande « hier » : GIBS répond 404 (page HTML), que Chromium bloque (ORB). Couches
vides : `gibs_modis_truecolor`, `gibs_modis_falsecolor_721`, `gibs_modis_landtemp`, `gibs_modis_snow`,
`gibs_modis_aerosol`, `gibs_modis_water_vapor`. Le panneau affiche pourtant « MODIS Terra True Color — 2026-12-06 » en
message de succès. `gibs_modis_truecolor` est la première couche recommandée pour les cas « général » et « conflit ».
Aqua (l'autre MODIS) doit s'arrêter fin 2026 ou en 2027 : le même défaut le guette.

**B2 — Suomi NPP arrêté le 02/11/2026 (13:00 UTC).** FIRMS a cessé de produire les détections Suomi NPP et recommande
NOAA-20 et NOAA-21. Mesures sur le site le 07/12 (monde entier, 1 jour) :

| Source FIRMS | Détections | Dernière date |
|---|---|---|
| `VIIRS_SNPP_NRT` (source par défaut du module) | **0** | — |
| `VIIRS_NOAA20_NRT` | 39 006 | 2026-12-07 |
| `VIIRS_NOAA21_NRT` | 35 075 | 2026-12-07 |
| `MODIS_NRT` (Aqua seul désormais) | 5 744 | 2026-12-07 |

- `nasa_firms_viirs` et `nasa_firms_viirs_5d` lisent Suomi NPP : « **Aucun feu actif dans cette zone** », quelle que soit
  la zone. C'est l'indication fausse que proscrit la règle 8.
- La source par défaut est `VIIRS_SNPP_NRT` dans `firms_service.py`, `routes_firms.py`, `firms_grid.py`, `satellite.js`
  et la tâche `fetch_firms_snapshot` (`scheduled_tasks.py`, ligne 710).
- La grille de /map (`map:firms:grid`) est vide : `status: error, reason: empty`. La tâche le dit honnêtement, mais /map
  retombe alors sur `MODIS_Terra_Thermal_Anomalies_Day` (`satellite_intelligence.js`, ligne 110) : un produit servi en
  **tuiles vectorielles** (Leaflet ne peut pas les afficher en image), demandé avec un jeu de tuiles faux (`Level8` au
  lieu de `Level7`), et issu de Terra, arrêté. Le statut affiche « tuiles NASA GIBS affichées » alors que rien ne
  s'affiche.
- La couche GIBS `gibs_viirs_dnb` (lumières nocturnes quotidiennes, `VIIRS_SNPP_DayNightBand`) s'arrête au 02/11.

**B3 — OMEGA reçoit un zéro fabriqué.** `omega_collector._collect_thermal` appelle FIRMS sans source, donc Suomi NPP.
`ctx.firms_service` n'existe pas (le service est rangé dans `ctx.satellite_module`) : le collecteur passe par l'appel
HTTP interne, qui répond « succès, 0 détection ». Relevé du 07/12 à 22:15 UTC : **520 points sur 7 jours, tous à 0,0**.
`thermal_total` est une métrique de risque d'OMEGA (`omega_engine.py`, dimension « environnement », seuil 500). Deux
défauts de plus :
- l'emprise `-30,30,50,70` (Europe, Afrique du Nord, Moyen-Orient) **présuppose une aire d'étude**, contraire à la règle
  « Le logiciel ne présuppose aucune aire d'étude » ;
- un échec de l'appel ne laisse aucune trace : la métrique manque sans raison publiée (`_absent` n'est pas utilisé).

Corriger la source **change une entrée d'OMEGA pendant la période fantôme** : la décision revient à l'auteur, elle se
date et se consigne dans l'archive des observations, et touche les deux moteurs de la même façon (REGLES_DU_PROJET.md, Compte
rendu). La question de la période depuis le 02/11 (valeurs à marquer absentes dans l'historique ?) est aussi à trancher.

**B4 — Glace de mer.** `AMSRU2_Sea_Ice_Concentration_12km` s'arrête au 01/09/2025 dans GIBS. La couche est vide pour
toute date récente.

**B5 — Rapports IA.** `chart_generator.generate_satellite_block` demande la bande jour/nuit de Suomi NPP
(`VIIRS_SNPP_DayNightBand_At_Sensor_Radiance`, arrêtée le 02/11) et, en repli, MODIS Terra 7-2-1 (arrêté le 01/12).
Les figures « observation satellite » des rapports ont donc perdu ces deux images. *Non vérifié sur un rapport réel* :
le contrôle d'image vide de `fetch_gibs_snapshot` les écarte probablement sans le dire.

**B6 — Indicateurs de santé factices.** La ligne « NASA GIBS (18) · NASA FIRMS (✓) · Copernicus (5) » compte des
couches déclarées, pas des sources qui répondent : le ✓ de FIRMS s'affiche dès qu'une couche NASA existe
(`satellite.js`, ligne 373). Il était vert pendant que FIRMS renvoyait zéro.

**B7 — Dates.**
- La date affichée est la date **demandée**, pas la date **servie** : le serveur ramène silencieusement les NDVI 16 jours
  à leur latence, et le libellé ne change pas.
- Les bornes du sélecteur sont fixes pour tous les produits (08/05/2012 → aujourd'hui), quelle que soit la période
  réelle d'un produit (NOAA-21 depuis 2023, Black Marble 2012-2016, Terra jusqu'au 02/12/2026).
- Les couches Copernicus n'affichent **aucune date d'acquisition** : la mosaïque servie peut mêler plusieurs dates et des
  nuages (capture sur Paris), sans que l'utilisateur le sache.

**B8 — Indices « NDVI ».** `indices_service._decode_gibs_ndvi_tile` tire le NDVI de la **part du vert** dans la couleur
d'un pixel (heuristique), ou d'un index de palette supposé linéaire, sans vérification. La valeur est présentée comme
NDVI, sans intervalle. Le panneau n'est plus accessible dans l'interface, mais l'API (`/satellite/api/indices/*`) l'est.

**B9 — Badge LIVE.** FIRMS « temps quasi réel » a quelques heures de latence ; « LIVE / Temps réel » surestime. Afficher
plutôt l'heure d'acquisition de la détection la plus récente.

**B10 — ESA WorldCover.** La source (`services.terrascope.be`) ne répond plus, ni au serveur (« Remote end closed
connection ») ni depuis l'environnement d'essai. Chaque tuile du proxy renvoie **500** (12 à 20 par vue), et le message
« Couche chargée (proxy) » s'affiche. Le 500 transmet aussi le texte brut de l'exception.

### C. Sécurité et partage des ressources Copernicus

**C1 — Jeton exposé.** `/satellite/api/advanced/token` (« accessible à tous », sans connexion) renvoie le jeton OAuth du
compte Copernicus du serveur, que le navigateur colle dans l'URL de chaque tuile (`access_token=`, visible dans les
journaux et l'onglet réseau). Pendant sa durée de vie, ce jeton permet d'appeler directement les API Sentinel Hub du
compte, sans aucun quota du site. L'offre gratuite d'un compte général est d'environ 10 000 unités de traitement par mois.

**C2 — Identifiants modifiables par tout inscrit.** `/advanced/enable` et `/advanced/disable` ne demandent que
`require_registered`. Un inscrit peut donc substituer ses identifiants à ceux du serveur, ou couper Copernicus pour tout le
monde. L'état est propre à chaque processus (2 workers gunicorn) : les deux workers peuvent diverger. Le bouton
« Couches Copernicus » appelle `deactivateAdvancedMode` quand le mode est actif : un inscrit qui clique coupe Copernicus.

**C3 — Quota mal compté.** Le quota global compte les **jetons** (10 par heure, tous visiteurs confondus), pas les
tuiles ni les unités de traitement. Un visiteur qui clique sur 10 couches bloque tout le monde pendant une heure (ce
qu'a fait l'essai), alors qu'un seul jeton permet des tuiles sans limite pendant sa durée de vie.

**C4 — Proxy WMS.** La limite générale de 100 requêtes par minute et par IP (`apply_rate_limit`) s'applique aussi aux
tuiles du proxy : un déplacement de carte normal la dépasse (une vue = 12 à 20 tuiles). L'en-tête de cache des tuiles
(`public, max-age=3600`) est écrasé par `no-store` (`add_security_headers`), donc aucune tuile n'est mise en cache.

**C5 — CSP du module.** La politique du module bloque, à chaque chargement, GSAP (cdnjs) et **Chart.js** (jsDelivr),
chargés par le gabarit commun : deux erreurs dans la console, et les histogrammes d'indices ne peuvent pas s'afficher.

### D. Ergonomie et dette

- **D1** : l'imagerie recouvre le fond local, donc ses noms de lieux et ses frontières. Sur une vue VIIRS au zoom 9, rien
  ne dit où l'on est.
- **D2** : FIRMS charge les points de l'emprise du moment, sans les recharger au déplacement. Au zoom monde, il en dessine
  jusqu'à 39 000 en SVG. /map a déjà le rendu canvas, la grille serveur et la légende commune (`firms_style.js`).
- **D3** : choisir un fond de carte **retire la couche active** (`loadLayerOnMap` supprime la couche avant de tester si
  c'est un fond), contrairement au commentaire du code.
- **D4** : code mort ou en double. Bandeau de zoom jamais armé ; dossier `Flask/Satellite/` hérité (dont 5 copies
  `satellite_routes.py.backup*`), dont seul `satellite_sources.py` sert encore ; sous-paquet `monitoring/` importé mais non
  branché ; couches Copernicus définies deux fois (catalogue et `routes.py`) ; `_get_all_layers` modifie les
  dictionnaires du catalogue à travers une copie superficielle.
- **D5** : noms et descriptions des couches en français seulement, interface en anglais à côté.
- **D6** : le mode comparaison est un fondu d'opacité entre deux dates GIBS, sans rideau, et limité à GIBS.
- **D7** : aucun permalien : une vue (couche, date, lieu, zoom) ne se partage pas et un rapport ou une alerte ne peut pas
  y renvoyer.
- **D8** : aucun test du service GIBS, du catalogue ni du comportement de zoom ; les seuls tests du module portent sur la
  grille FIRMS et Open-WX.

---

## 4. Propositions

Chaque lot est indépendant, avec sa priorité et l'effort estimé (S : une session, M : deux ou trois, L : davantage).
Les tests suivent les règles du projet : un test de correction échoue d'abord sur l'ancien code.

### Lot 0 — Vérité des données (urgent, décisions de l'auteur requises)

| Id | Proposition | Effort |
|---|---|---|
| 0.1 | **FIRMS sur NOAA-20 et NOAA-21** partout (service, routes, grille, panneau), fusion des deux passages ; une source qui renvoie 0 détection au monde entier sur 24 h est traitée comme **en échec** (`success: False`, raison), et non comme « aucun feu » | S |
| 0.2 | **OMEGA `thermal_total`**, en deux temps. **(a)** Tout de suite : la source arrêtée donne `_absent` avec sa raison (« FIRMS Suomi NPP arrêté le 02/11/2026 »), et une source qui renvoie zéro sur son emprise est en échec ; le faux zéro cesse d'entrer dans OMEGA, sans changer de source. **(b)** Ensuite, une **nouvelle série** : source NOAA-20/21 (ou Sentinel-3, 0.9), **emprise mondiale** ou tirée de la configuration, plus de zone codée en dur ; le seuil de 500 se refixe sur la nouvelle échelle, avant tout résultat. *Chaque temps : décision de l'auteur, datée, consignée dans l'archive des observations, appliquée aux deux moteurs.* À trancher aussi : marquer absents les points du 02/11 au déploiement | S |
| 0.3 | **/map** : retirer le repli sur `MODIS_Terra_Thermal_Anomalies_Day` ; grille vide → message « feux indisponibles (raison) », pas de couche de remplacement qui ne montre rien | S |
| 0.4 | **Disponibilité réelle des produits GIBS** : le serveur lit les capacités GIBS une fois par jour (cache Redis) et en tire, par produit, le jeu de tuiles, le format et la **période des dates**. Le panneau borne le sélecteur à cette période, demande la dernière date disponible et affiche la **date servie**. Un produit dont la dernière date dépasse son délai normal est marqué « série arrêtée le … » et retiré des recommandations ; une couche dont les tuiles échouent l'affiche (« aucune donnée pour cette date ») au lieu d'un succès | M |
| 0.5 | **Remplacer les couches mortes**, après essai sur cas réels : MODIS Terra couleur naturelle → VIIRS NOAA-21 ; Terra 7-2-1 → VIIRS NOAA-21 M11-I2-I1 (fausses couleurs infrarouge, feux et brûlis) ; bande jour/nuit SNPP → NOAA-20 (quotidien, niveau 7) ; glace de mer AMSR2 → produit en cours s'il en existe un, sinon retrait ; **carte thermique** : température de brillance VIIRS bande I5 de NOAA-20 et NOAA-21 (jour et nuit, 375 m, niveau 9 ; essayée le 07/12, § 7.3), et pour le géostationnaire GOES « Fire Temperature » (Amériques), Himawari infrarouge (Asie-Pacifique), MTG « Fire Temperature RGB » (Europe-Afrique, EUMETView) ; Terra NDVI, neige, température de surface, aérosols, vapeur d'eau → équivalents Aqua/VIIRS encore produits, ou couche archivée « jusqu'au 02/12/2026 ». Même remplacement dans les figures des rapports (B5) | M |
| 0.6 | **Santé des sources** mesurée (B6) : FIRMS par satellite (dernière détection), GIBS (fraîcheur des capacités), Copernicus (dernier appel réussi), au lieu de compter les couches | S |
| 0.7 | **ESA WorldCover** : vérifier la source depuis le serveur ; si elle est morte, la couche passe « non disponible » (règle 6) jusqu'à une source de remplacement | S |
| 0.8 | **Indices** : retirer l'heuristique de la « fraction de vert » (B8). La lecture quantitative revient au lot 3 (tables de couleurs officielles, valeurs en intervalles) | S |
| 0.9 | **Source thermique européenne, indépendante de la NASA** (§ 7.3) : feux actifs Sentinel-3A/B SLSTR (puissance radiative et son erreur, mondial, WFS EUMETView sans clé), en couche du panneau et en **série distincte** (jamais additionnée à FIRMS) ; contrôle croisé des deux sources dans la santé des sources (0.6). MTG FRP (toutes les 10 min, disque Europe-Afrique) en couche de suivi, avec son statut « démonstration ». *Licences EUMETSAT et LSA SAF à lire avant intégration* | M |

### Lot 1 — Les deux défauts signalés

| Id | Proposition | Effort |
|---|---|---|
| 1.1 | **Retirer CartoDB** du catalogue ; ajouter « GEOPOL — fond local clair » (`light`) à côté du fond sombre (`dark`), tous deux tirés du fichier PMTiles du serveur. *Question* : retirer aussi « OpenStreetMap Standard », doublon externe du fond local ? (OpenTopoMap reste : le relief n'est pas dans le fichier local) | S |
| 1.2 | **Plage de zoom exploitable par couche** : `zoom_min` (niveau le plus large exploitable), `zoom_natif` (niveau le plus fin réellement servi : jeu de tuiles GIBS, 14 pour Sentinel-2 à 10 m, etc.), et un maximum d'affichage commun à la carte. Proposition de valeurs en annexe A, à valider | S |
| 1.3 | **La sélection démarre la couche à `zoom_min`**, toujours, en gardant le centre ; la lecture de l'emprise (FIRMS, Copernicus) attend la fin du zoom | S |
| 1.4 | **Au-delà du natif** : `maxNativeZoom` (la couche reste visible, agrandie) et bandeau « au-delà de la résolution native (zoom N) : image agrandie, sans détail supplémentaire ». Carte avec un `maxZoom` explicite, quel que soit le fond. En dessous de `zoom_min`, bandeau « couche peu lisible à cette échelle » ; pour Copernicus, aucune tuile demandée sous `zoom_min` (unités de traitement) | S |
| 1.5 | Badge de carte « zoom 3–9 » (plage) au lieu de « zoom 3+ » ; corriger D3 (choisir un fond ne retire plus la couche active) | S |
| 1.6 | Tests Node (dans la lignée de `static/js/tests/`) : sélection depuis un zoom trop fort et trop faible, fond + couche, aucune entrée CartoDB ; tests Python du catalogue (plages cohérentes avec les jeux de tuiles déclarés) | S |

### Lot 2 — Sécurité et quota Copernicus

| Id | Proposition | Effort |
|---|---|---|
| 2.1 | **Proxy serveur des tuiles Copernicus** : le jeton ne quitte plus le serveur ; `/advanced/token` disparaît. Les tuiles sont mises en cache (disque ou Redis, clé couche + date + tuile) : une tuile déjà vue ne coûte plus rien | M |
| 2.2 | **Quota en tuiles réellement demandées à Copernicus** (après cache), par utilisateur connecté (`login_quota`, déjà utilisé ailleurs) et global mensuel, rapporté aux unités de traitement du compte ; le compteur affiché devient « tuiles restantes ce mois / cette heure » | M |
| 2.3 | `/advanced/enable` et `/disable` : **superadmin seulement**, ou suppression pure (identifiants lus dans l'environnement uniquement) ; le bouton « Couches Copernicus » ne coupe plus rien | S |
| 2.4 | Limite de débit propre aux routes de tuiles (le plafond de 100/min ne s'y applique plus) ; cache navigateur des tuiles rétabli ; plus de texte d'exception dans les réponses ; CSP du module alignée sur les scripts du gabarit commun (C5) | S |

### Lot 3 — Améliorations du module

| Id | Proposition | Intérêt | Effort |
|---|---|---|---|
| 3.1 | **Copernicus daté** : choix de la date ou de la période, plafond de couverture nuageuse (`MAXCC`), **date d'acquisition affichée** (API Catalogue de CDSE) | Une image sans date n'est pas une mesure (règle 2) | M |
| 3.2 | **Rideau de comparaison** (glisser une séparation entre deux couches ou deux dates), pour toute paire : GIBS date A / date B, Sentinel-2 date A / date B, millésimes s2cloudless | Lecture de changements, cœur de l'usage OSINT | M |
| 3.3 | **Millésimes Sentinel-2 cloudless 2018 à 2025** (EOX, 10 m, sans nuages, vérifiés le 07/12) : mosaïque annuelle choisie par année | Changements pluriannuels à 10 m (constructions, destructions, bases), sans quota. *Licence EOX : gratuite pour un usage non commercial, avec attribution ; à confirmer selon le statut du site* | S |
| 3.4 | **Étiquettes et frontières au-dessus de l'imagerie**, tirées du fichier PMTiles local (règles d'étiquettes seules de `protomaps-leaflet`, dans un calque supérieur) | Se repérer sur l'imagerie, sans dépendance extérieure | S |
| 3.5 | **Nouvelles couches GIBS sans clé** (présentes dans les capacités du 07/12, à essayer avant intégration) : inondations MODIS/VIIRS 1 à 3 jours ; perturbations de végétation OPERA DIST-ALERT (30 m, alertes) ; eau de surface OPERA DSWx ; HLS Landsat/Sentinel-2 harmonisé (30 m, niveau 12) ; précipitations IMERG ; SO₂ (OMI/OMPS) ; CO (AIRS) ; densité de population GPW 2020. Premier essai : les tuiles HLS testées sur Paris sont vides, couverture et dates à établir | Comble le trou entre 250 m (VIIRS) et 10 m (Copernicus, sous quota) ; inondations et perturbations sont des événements, pas des fonds | M |
| 3.6 | **FIRMS au niveau de /map** : rendu canvas, légende commune (`firms_style.js`), grille serveur aux petits zooms et points aux grands, rechargement au déplacement, heure d'acquisition dans la bulle | Réutilise l'existant ; supprime les 39 000 marqueurs SVG | S |
| 3.7 | **Permaliens** (couche, date, centre, zoom dans l'URL) | Partager une vue ; y renvoyer depuis un rapport, une alerte ou /map | S |
| 3.8 | **Lecture quantitative des couches GIBS par leurs tables de couleurs officielles** (fichiers de colormap publiés par GIBS) : une couleur donne un intervalle de valeurs, publié comme tel (règle 7). Remplace l'heuristique de B8 pour NDVI, température de surface de la mer, aérosols, inondations | Des valeurs vraies, bornées, pour le panneau, les rapports et d'éventuels indicateurs | M |
| 3.9 | Traduction des noms et descriptions de couches (fr/en) | Interface cohérente | S |

### Lot 4 — Exploitation du module dans le système

| Id | Proposition | Effort |
|---|---|---|
| 4.1 | **Depuis /map** : sur un événement (conflit, port, feu, inondation), « voir en imagerie » ouvre le panneau satellite sur le lieu, avec la couche utile (bande jour/nuit pour une coupure de courant, M11-I2-I1 et FIRMS pour un feu, inondations pour une crue) et la date de l'événement — via les permaliens (3.7) | S |
| 4.2 | **Rapports IA** : figures satellite sur les produits vivants (0.5), chacune avec sa date d'acquisition ; un produit indisponible est dit indisponible dans la figure | S |
| 4.3 | **Indicateur exploratoire « lumières nocturnes »** : variation de la radiance de la bande jour/nuit (NOAA-20/21) sur les zones issues de la configuration (thèmes, pas de liste codée en dur), pour repérer coupures de courant et effondrements d'activité. *Protocole fixé avant tout calcul*, comme pour les autres études du projet ; nuages et Lune traités comme de l'ignorance ; aucune entrée dans OMEGA ni dans le Trade-Bot avant validation par l'auteur | L |
| 4.4 | **Méthodologie publique** (`templates/methodology.html`) : réécrire la section de collecte concernée (sources FIRMS, imagerie) et ajouter les lignes du Journal des méthodes (§ 08) pour 0.1, 0.2 et 0.5 ; corriger § 1.12 (CartoDB) une fois 1.1 fait | S |

### Lot 5 — Nettoyage

| Id | Proposition | Effort |
|---|---|---|
| 5.1 | Supprimer les copies `.backup*` et ce qui ne sert plus dans `Flask/Satellite/` (après vérification des imports : seul `satellite_sources.py` est encore appelé, depuis `routes.py`) | S |
| 5.2 | Une seule définition des couches Copernicus (le catalogue) ; plus de modification du catalogue à travers une copie superficielle | S |
| 5.3 | Sous-paquet `monitoring/` : le brancher ou le retirer ; retirer le bandeau de zoom mort une fois 1.4 en place | S |

---

## 5. Décisions demandées à l'auteur

Reprises au § 8.4 sous les numéros Q1 à Q10.

1. **Lot 0.2 (OMEGA)** : (a) rendre `thermal_total` absent avant le 15/12, pour arrêter le faux zéro ? (b) Pour la
   nouvelle série : source (FIRMS NOAA-20/21, Sentinel-3 SLSTR, ou les deux en séries distinctes), emprise mondiale ou
   tirée de la configuration ? Historique depuis le 02/11 : marquer ces points absents, ou les laisser en les
   signalant dans l'archive ?
2. **Zoom (1.3)** : la sélection ramène **toujours** au niveau le plus large exploitable, même si l'utilisateur était
   plus près (règle annoncée) ? L'autre possibilité : ne ramener dans la plage que si l'on en est sorti.
3. **Valeurs de zoom** de l'annexe A.
4. **Fonds externes (1.1)** : retirer seulement CartoDB, ou aussi OpenStreetMap Standard ?
5. **Copernicus (lot 2)** : le garder ouvert aux visiteurs anonymes (avec un quota en tuiles), ou le réserver aux
   comptes connectés ? Supprimer la saisie d'identifiants dans l'interface ?
6. **Licence EOX (3.3)** : le site est-il un usage non commercial au sens d'EOX ?
7. **Indicateur lumières nocturnes (4.3)** : l'ouvrir comme étude, avec son protocole ?
8. **Ordre des lots** : proposition 0 → 1 → 2 → 3.6, 3.4, 3.7 → le reste.
9. **Sources thermiques (0.9, § 7.3)** : intégrer Sentinel-3 SLSTR et MTG (EUMETView) ? Licences lues le 08/12
   (§ 7.5) : libres, avec attribution. VIIRS Nightfire écarté (licence payante hors universités).
10. **Ports (§ 7.4)** : fenêtre radar d'un cycle de Sentinel-1 (13 jours), avec l'âge au-delà duquel une mesure reste
    absente fixé avant tout résultat (entrée du Trade-Bot par la tension du fret : bascule données) ; source AIS
    complémentaire (Global Fishing Watch) à essayer ; essai NISAR.

---

## 6. Ce qui n'a pas été vérifié

- Le contenu réel des figures satellite des rapports IA depuis le 02/11 (B5) : déduit du code et des capacités GIBS.
- La source ESA WorldCover depuis un autre réseau que le serveur et l'environnement d'essai.
- Les nouvelles couches du lot 3.5 au-delà d'une tuile chacune (HLS vide sur la tuile testée). *Essayées le 09/12 par
  S21 (§ 29.4) : HLS vide sur Paris faute d'acquisition ces jours-là, pleine en Rondônia.*
- Les quotas exacts du compte Copernicus du site (l'offre générale publique est d'environ 10 000 unités par mois ; le
  tableau de bord du compte fait foi).
- Le comportement des tâches Celery (`fetch_firms_snapshot`, collecteur OMEGA) dans les journaux du serveur : constaté
  seulement par leurs sorties publiques (grille vide, série à zéro).
- `port_occupancy` et `port_engine` (rangés dans le module, utilisés par l'économie) : lus seulement pour établir
  qu'ils n'emploient aucune donnée thermique, et leurs sorties publiques relevées le 07/12 (§ 7.1). Leur méthode n'est
  pas auditée ici.
- Une clause propre au WFS d'EUMETView (aucune trouvée ; la politique de données générale s'applique, § 7.5) ; la tenue
  de ce WFS sur plusieurs jours (relevés du 07/12 et du 08/12 seulement) ; Landsat L2 (température de surface) sur CDSE ;
  les conditions de Global Fishing Watch.

Commandes pour contrôler les vraies valeurs sur le serveur :

```bash
curl -s "https://geopolanalytics.fr/api/omega/timeseries?metric=thermal_total&hours=168" | python3 -c "import sys,json; p=json.load(sys.stdin)['points']; print(len(p), sorted({x['v'] for x in p}))"
curl -s "https://geopolanalytics.fr/satellite/api/firms/grid" | python3 -c "import sys,json; print(json.load(sys.stdin)['metadata'])"
for s in VIIRS_SNPP_NRT VIIRS_NOAA20_NRT VIIRS_NOAA21_NRT; do curl -s "https://geopolanalytics.fr/satellite/api/firms/active?bbox=-180,-90,180,90&days=1&source=$s" | python3 -c "import sys,json; print('$s', json.load(sys.stdin).get('count'))"; done
```

---

## 7. Complément du 07/12/2026 au soir : substituts des données thermiques

**Demande de l'auteur** (07/12/2026) : « on doit trouver des substituts aux cartes thermiques. Elles sont capitales pour
le sous-module du quant-lab traitant l'occupation des ports, et en conséquence pour OMEGA. »

### 7.1 L'occupation des ports ne dépend d'aucune donnée thermique

- **Code** : `port_engine.py` (méthode publiée « postes réels », addendum 67) mesure les navires au **radar
  Sentinel-1** (sigma0 VV, filtre de Lee, seuil d'Otsu borné) ; l'**optique Sentinel-2** (proche infrarouge B08, 10 m)
  est mesurée à part, en validation. Le masque d'eau vient de Sentinel-2 (classe SCL et indice MNDWI). Aucun produit
  FIRMS, MODIS, VIIRS ni Landsat thermique. Le « SWIR » de l'ancien `port_occupancy.py` est de l'infrarouge **réfléchi**
  (lumière du soleil), pas une mesure de chaleur, et cette méthode n'est plus celle qui est publiée.
- **Mesure sur le site** (`/economic/api/macro/quant/ports/overview`, lu le 07/12/2026 vers 23:10 UTC ; balayage
  horodaté 21:39, heure du serveur) : 15 ports sur 19 ont une occupation radar (`method: sar`), avec des acquisitions
  Sentinel-1 du 30/11 (Santos) au 07/12. L'arrêt de Terra et de Suomi NPP ne les touche pas.
- **Le vrai manque est radar et optique** : Shanghai, Ningbo-Zhoushan, Singapour et Durban n'ont **aucune acquisition
  Sentinel-1 ni Sentinel-2 exploitable sur 7 jours** (`no_acquisition` pour les deux sources). C'est une limite du plan
  d'acquisition de Sentinel-1 et de la couverture nuageuse, pas des sources thermiques. Cause précisée le 08/12 (§ 7.4) :
  la fenêtre de 7 jours du moteur est plus courte que le cycle de 12 jours de Sentinel-1 sur ces ports.
- **L'AIS est déjà joint aux ports** : `scan_port_occupancy` ajoute les comptes AIS (`ais:port:{CODE}`) à 12 ports sur 19,
  dont Singapour (65 navires à quai ou au mouillage) et Durban (21), en validation croisée. Shanghai, Ningbo, les ports du
  Golfe, Djibouti, Busan et Kaohsiung n'en ont pas.
- Les sorties des ports alimentent les signaux faibles (`log.port_berth_occupancy`), l'archive, les instantanés des
  rapports et la tension du fret ; aucune n'est thermique.

### 7.2 Où le thermique compte vraiment

- **OMEGA, `thermal_total`** (dimension « environnement ») : à zéro depuis l'arrêt de Suomi NPP (B3).
- **Feux** : couches FIRMS du panneau, grille des feux de /map.
- **Imagerie thermique** du panneau (température de surface, anomalies) et figures des rapports.

### 7.3 Substituts essayés le 07/12/2026 (entre 22:30 et 23:10 UTC)

| Source | Producteur | Accès | Couverture et cadence | Essai | Usage proposé |
|---|---|---|---|---|---|
| FIRMS VIIRS **NOAA-20** et **NOAA-21** (375 m) | NASA | API FIRMS, clé déjà configurée | Mondiale, 2 passages par jour et par satellite | 39 006 et 35 075 détections sur 24 h | Remplacement direct de Suomi NPP (FIRMS le recommande) |
| FIRMS MODIS (Aqua seul) | NASA | idem | Mondiale ; Aqua doit s'arrêter fin 2026 ou en 2027 | 5 744 sur 24 h | Contrôle seulement, série condamnée |
| **Sentinel-3A et 3B SLSTR, FRP** (≈ 1 km) | Copernicus, EUMETSAT | **WFS EUMETView**, sans clé, GeoJSON | Mondiale, polaire | **2 819 + 3 230 détections sur 24 h**, de −155° à 179° de longitude ; chaque point porte la puissance radiative, **son erreur**, la confiance et l'heure | **Source européenne indépendante** de la NASA : contrôle croisé et repli publié à part |
| **MTG FCI, FRP** (≈ 1 km, géostationnaire) | EUMETSAT, LSA SAF | WFS EUMETView, sans clé | Europe, Afrique, Moyen-Orient, Atlantique, est de l'Amérique du Sud ; **toutes les 10 min** | Plus de 20 000 détections en 8 h (plafond de la requête atteint) | Suivi rapide sur l'aire du disque ; statut « démonstration » à la LSA SAF |
| MSG SEVIRI, feux actifs (0° et océan Indien) | EUMETSAT | WMS EUMETView | Disques MSG, toutes les 15 min | Image servie | Complément visuel (océan Indien : Moyen-Orient, Inde) |
| **VIIRS NOAA-20/21, bande I5, température de brillance jour et nuit** (375 m, niveau 9) | NASA GIBS | WMTS sans clé | Mondiale, quotidienne | Tuiles servies (jour et nuit, 06/12) | **Carte thermique** du panneau, à la place des produits Terra |
| GOES-Est et Ouest, « Fire Temperature » ; Himawari, infrarouge 10,4 µm | NASA GIBS | WMTS sans clé | Amériques ; Asie-Pacifique ; toutes les 10 min | Tuiles servies | Thermique géostationnaire hors du disque MTG |
| MTG « Fire Temperature RGB », infrarouge 10,5 µm | EUMETSAT | WMS EUMETView | Disque MTG, 10 min | Image servie | Même usage, Europe-Afrique |
| CWFIS (points chauds) | Ressources naturelles Canada | WFS sans clé | **Amérique du Nord seulement** ; relaie MODIS, VIIRS et SLSTR | 260 points sur 24 h, agences CA et US | Non retenu : ni mondial, ni indépendant |
| CAMS GFAS (puissance radiative journalière) | Copernicus, ECMWF | ADS | Produit quotidien arrêté le 03/12/2025 ; la v1.4.2 demande un compte ECMWF et un ticket | Non essayé | Non retenu |
| VIIRS Nightfire V4 (torchères, sources de chaleur industrielles) | Colorado School of Mines (EOG) | Compte gratuit, licence à lire | Mondiale, nocturne, NOAA-20/21 | Non essayé | Piste « énergie » : torchères, raffineries, terminaux GNL |
| Landsat 8-9 (thermique 100 m), Sentinel-3 SLSTR (thermique 1 km) | USGS / ESA via Sentinel Hub | Compte CDSE du site (unités de traitement) | Revisite de 8 à 16 jours (Landsat) | Non essayé ; Landsat L1 confirmé sur CDSE, L2 à vérifier | Thermique d'un site précis (terminal, raffinerie), à la demande |

Règles qui s'appliquent à ces substituts :
- **Pas de mélange de séries** : deux capteurs ne comptent pas les mêmes points (résolution, heure de passage,
  algorithme). Un changement de source ouvre une **nouvelle série**, datée ; deux sources ne s'additionnent pas.
- **Zéro mondial = échec** : une source qui ne renvoie aucune détection sur le monde entier en 24 h est en panne.
- **L'erreur de puissance publiée par EUMETSAT** (`FRPerr`) se publie avec la valeur (règle 7).
- Les conditions d'usage d'EUMETSAT, de la LSA SAF et de Copernicus permettent l'intégration, avec attribution (lues le
  08/12, § 7.5).

### 7.4 Le manque radar des ports (Asie, Durban)

Défauts vus en chemin, hors du module satellite (à reprendre dans le chantier du Quant-Lab, non corrigés ici) :
`scan_port_occupancy` lit l'AIS avec `.get('total', 0)`, `.get('moored', 0)` et `.get('at_anchor', 0)` (règle 3) ;
`ais_ships_moored` additionne navires à quai **et au mouillage** sous un nom qui ne dit que « à quai » (règle 5) ; pour
un port « proxy », l'occupation AIS se calcule avec `capacity_teu` remplacé par 5 000 quand il manque et un plancher de
3 postes (règle 3). Aucun port n'était en `proxy` le 07/12. *Corrigés par S6 (§ 14), avec les décisions de l'auteur
du 08/12 au soir sur l'AIS et les ports « proxy ».*


**Relevé du 08/12/2026 (catalogue public de Copernicus, sans compte)** : produits Sentinel-1 IW GRD sur l'emprise de
mesure de chaque port, depuis le 10/11.

| Port | Passages radar depuis le 10/11 | Rythme | Prochain passage attendu (cycle de 12 jours) |
|---|---|---|---|
| Shanghai (Yangshan) | 14/11 et 26/11, 09:54 UTC (Sentinel-1D) | 1 tous les 12 jours | 08/12 vers 09:54 UTC |
| Ningbo-Zhoushan | 14/11 et 26/11, 09:54 UTC (Sentinel-1D) | 1 tous les 12 jours | 08/12 vers 09:54 UTC |
| Singapour | 14/11, 15/11, 26/11, 27/11 (Sentinel-1D) | 2 tous les 12 jours | 08/12 et 09/12 |
| Durban | 14/11, 17/11, 26/11, 29/11 (Sentinel-1C et 1D) | 2 tous les 12 jours (« 4 » écrit d'abord, corrigé le 08/12, § 11.2) | 08/12, puis 11/12 |
| Hambourg (témoin) | 17 passages, dont 4/12, 5/12, 6/12, 7/12 | presque quotidien | — |

**Cause du manque** : la fenêtre de mesure du moteur (`MEASURE_DAYS = 7`) est plus courte que le cycle de 12 jours de
Sentinel-1. Ces quatre ports ont une image radar à chaque cycle ; le moteur ne la voit qu'une semaine sur deux, ou
moins. Durban : dernier passage le 29/11 à 16:36, balayage le 07/12 à 21:39 : hors fenêtre de quelques heures.

| Piste | Ce qu'elle apporte | Limite | Essai |
|---|---|---|---|
| **Fenêtre de 13 jours** pour la recherche radar (un cycle complet de Sentinel-1) | Une mesure à chaque cycle pour les 4 ports, sans source nouvelle ni coût ; inchangé pour les ports vus chaque jour (`mostRecent`) | Valeur jusqu'à 12 jours d'âge, **datée** (`acquired_at`) ; les consommateurs doivent lire cet âge : `freight_tension` compare aujourd'hui Durban à Djibouti et au Pirée sans le regarder. Entrée du Trade-Bot par la tension du fret : **bascule données** | Catalogue lu le 08/12 (tableau ci-dessus) ; à essayer avec le moteur sur les 4 ports |
| **AIS** | Navires déclarés au port, en continu ; seule mesure de Singapour et de Durban aujourd'hui | Les emprises de Shanghai et de Ningbo **existent déjà** dans `aisstream.py` : c'est la source (réseau de récepteurs côtiers d'AISStream) qui ne reçoit rien de ces ports, ni de Busan, Kaohsiung, Jebel Ali, Khalifa et Djibouti. Mesure d'une autre nature, publiée à part, jamais fusionnée au radar | Comptes présents pour 12 ports le 07/12 |
| **Global Fishing Watch** (API gratuite sur inscription) | Présence AIS de tous les types de navires, AIS satellitaire compris ; détections de navires sur Sentinel-1 | Délai d'environ 3 à 5 jours ; les détections radar ont les mêmes trous que Sentinel-1 ; conditions d'usage à lire | Non essayé |
| **NISAR** (bande L, NASA-ISRO) | Radar gratuit depuis le 20/07/2026 (ASF, compte Earthdata gratuit) ; couche GIBS `NISAR_L2_Geocoded_Polarimetric_Covariance` (niveau 13) | Revisite de 12 jours ; produit orienté terres, couverture des bassins portuaires à établir | Une tuile GIBS vide (hors trace) ; à essayer sur les 4 ports |
| EUMETSAT | — | Résolution de 300 m (Sentinel-3 OLCI) à 1 km (SLSTR, MTG) : un navire n'y est pas visible | Écarté |

### 7.5 Vérifications du 08/12/2026 : couches VIIRS, compte EUMETSAT, licences

**Couches VIIRS du panneau**, essayées sur des tuiles réelles du 07/12 (zoom 3, trois tuiles Europe, Afrique, Asie) :

| Couche | Produit GIBS | Résultat | Nature |
|---|---|---|---|
| VIIRS couleur naturelle | `VIIRS_NOAA20_CorrectedReflectance_TrueColor` | servie | lumière visible |
| VIIRS fausses couleurs | `VIIRS_NOAA20_CorrectedReflectance_BandsM3-I3-M11` | servie | infrarouge **réfléchi** (1,6 et 2,25 µm) : lumière du soleil, pas de la chaleur ; seuls les feux très intenses y apparaissent |
| VIIRS jour/nuit | `VIIRS_SNPP_DayNightBand` | **404**, période close le 02/11/2026 | — |
| (absente du catalogue) | `VIIRS_NOAA20_DayNightBand` | servie, jusqu'au 07/12 | remplaçant de la précédente |
| (absentes du catalogue) | `VIIRS_NOAA20/21_Brightness_Temp_BandI5_Day` et `_Night` | les quatre servies | **infrarouge thermique** (11,45 µm, 375 m) : la vraie carte thermique |
| (absente du catalogue) | `MODIS_Aqua_Brightness_Temp_Band31_Day` | servie | thermique 1 km ; Aqua en fin de vie |
| MODIS Terra couleur naturelle | `MODIS_Terra_CorrectedReflectance_TrueColor` | **404**, période close le 02/12/2026 | — |

Aucune de ces couches ne demande de compte. Les couches VIIRS qui fonctionnent dans le panneau ne sont pas thermiques.

**Compte EUMETSAT** (créé par l'auteur le 08/12/2026, accès aux données de niveau 1) : les feux actifs (Sentinel-3,
MTG) et les images du WMS EUMETView se lisent **sans clé**. Une paire de clés de l'API (« consumer key » et « consumer
secret », page `api.eumetsat.int/api-key`) ne sert qu'au Data Store : fichiers d'origine (NetCDF) des produits, dont
les feux de Sentinel-3 et les images de MTG. Utile en secours si le WFS d'EUMETView, service de visualisation sans
engagement de service, se révèle instable ; pas nécessaire aux phases 0 et 1.

**Licences** (lues le 08/12/2026) :
- **Politique de données d'EUMETSAT** (version du 25/11/2025, art. 5, 6 et 20) : tous les produits des SAF, dont la
  puissance des feux de MTG (LSA SAF), sont des produits « Core » : libres et sans restriction, redistribution comprise,
  avec l'attribution « [Contains modified] EUMETSAT [data/product] [année] ». Les produits dérivés de SEVIRI et FCI
  sont « Core » aussi. Seules les données numériques de niveau 1 de moins d'une heure sont « Recommended »
  (redistribution des valeurs d'origine interdite) : le site n'en publierait que des images.
- La LSA SAF publie ses produits sous **CC BY 4.0**, avec l'attribution de sa page d'usage.
- Les feux de **Sentinel-3** relèvent de la politique de données Copernicus (libre et ouverte, attribution « Contains
  modified Copernicus Sentinel data [année] »).
- **VIIRS Nightfire** (EOG) : compte gratuit, mais les fichiers complets demandent une licence : gratuite pour les
  universitaires, payante pour les usages commerciaux, par abonnement pour les associations. Un compte non licencié
  n'a qu'un fichier simplifié. Non retenu.

Sources de ce complément : [politique de données d'EUMETSAT, 2026](https://www-cdn.eumetsat.int/files/2026-01/45173%20-%20Data_Policy.pdf),
[LSA SAF, licence](https://lsa-saf.eumetsat.int/en/a/), [clés de l'API EUMETSAT](https://visusat.readthedocs.io/en/latest/installation/credentials.html),
[licences de VIIRS Nightfire](https://payneinstitute.mines.edu/viirs-nightfire-licensing/),
[Global Fishing Watch, API 4Wings](https://globalfishingwatch.org/our-apis/documentation/docs/v3/4wings),
[catalogue de Copernicus (OData)](https://documentation.dataspace.copernicus.eu/APIs/OData.html),
[FIRMS, fin de Suomi NPP](https://www.earthdata.nasa.gov/news/blog/transitioning-from-suomi-npp-viirs-omps-what-firms-users-need-know),
[EUMETSAT, FRP Sentinel-3](https://www.eumetsat.int/S3-NRT-FRP), [LSA SAF, FRP de MTG](https://lsa-saf.eumetsat.int/en/news/news/release-of-mtg-fire-radiative-power-product-as-demonstration/),
[FIRMS, données géostationnaires](https://www.earthdata.nasa.gov/news/blog/geostationary-active-fire-detection-data-firms),
[CWFIS, services de données](https://cwfis.cfs.nrcan.gc.ca/downloads/docs/en/how-tos/how-to-access-cwfis-data-services.pdf),
[CAMS GFAS](https://ads.atmosphere.copernicus.eu/datasets/cams-global-fire-emissions-gfas),
[VIIRS Nightfire V4](https://payneinstitute.mines.edu/viirs-nightfire-version-4-0-now-operational-across-suomi-npp-noaa-20-and-noaa-21-satellites/),
[Landsat 8-9 sur CDSE](https://documentation.dataspace.copernicus.eu/APIs/SentinelHub/Data/Landsat8-9.html),
[NISAR, données publiques](https://asf.alaska.edu/notices/nisar-l-band-data-now-publicly-available/).

---

## 8. Feuille de route

Référence pour la conduite du chantier ouvert par cet audit. Elle dit **quoi faire, dans quel ordre, à quelles
conditions, et comment le contrôler**. Le détail des constats, des preuves et des propositions reste dans les sections
1 à 7 (constats A, B, C, D ; propositions des lots 0 à 5 ; § 7 : substituts des données thermiques et manque radar des
ports).

- **Règles du projet** : `REGLES_DU_PROJET.md`. Elles l'emportent sur ce document.
- **Validation** : plan accepté par l'auteur le 07/12/2026 (« Je suis d'accord avec ton plan »), avec une demande
  ajoutée : trouver des substituts aux données thermiques (traitée au § 7 et dans la phase 0 ci-dessous).
- **Branche** : `dev/adoring-clarke-l0zw4g`. Une seule PR, globale, à la fin des travaux (décision du 08/12/2026).
- **Partage des rôles** : l'auteur vérifie, fusionne, déploie et lance les commandes serveur ; le développement se fait sans accès
  au serveur.
- **Mise à jour** : à chaque étape. Une case cochée ne s'efface pas ; la ligne passe au journal (§ 8.7) avec sa date.

---

### 8.1 Contraintes

1. **Le serveur expire le 15/12/2026.** Avant : seulement des PR courtes, déployables et contrôlables sur le site, qui
   ne concurrencent pas les contrôles déjà prévus au calendrier de `ETAT_AVANCEMENT.md` (A5, A9, plan de veille,
   workers et beats). Après : code et tests hors serveur ; les sources extérieures (NASA, EUMETSAT, EOX) restent
   joignables depuis l'environnement de travail, le site non. Contrôles sur le site à la réactivation.
2. **Période fantôme du Trade-Bot.** Tout changement d'une entrée d'OMEGA (`thermal_total`) est une **bascule
   données** : décision de l'auteur, datée, consignée dans l'archive des observations, appliquée aux deux moteurs de la
   même façon.
3. **Quota Copernicus.** Aucun essai des couches Copernicus sur le site pendant le développement : l'essai du 07/12 a vidé le quota
   horaire global (§ 0). Les routes Copernicus se testent avec des doublures ; les vraies valeurs se contrôlent
   par l'auteur.
4. **Tests honnêtes.** Chaque correction a un test qui échoue d'abord sur l'ancien code (sortie montrée dans la PR). Les
   doublures prouvent la logique, pas les données : chaque PR donne la commande serveur qui contrôle les vraies valeurs.
5. **Méthodologie publique.** Chaque changement de méthode (sources FIRMS, `thermal_total`, couches remplacées, source
   européenne, fonds) réécrit la section de collecte concernée et ajoute sa ligne au Journal des méthodes
   (§ 08 de `templates/methodology.html`).

---

### 8.2 Calendrier

| Période | Phase | Contenu | Condition |
|---|---|---|---|
| 08 au 14/12 | **0 — Arrêter les fausses valeurs** | PR S1 (vérité thermique) puis PR S2 (fonds et zooms) ; PR S4 (fenêtre radar des ports) ; PR S3 facultative (identifiants Copernicus) | Q1a et Q10 tranchées le 08/12 |
| avant le 15/12 | Contrôles de la phase 0 | Commandes du § 8.6 après chaque déploiement | — |
| **15/12** | **Expiration du serveur** | Dernier relevé de `thermal_total` et de la grille des feux, consigné au journal | — |
| dès le 08/12, puis hors serveur jusqu'à la réactivation | **1 — Hors serveur** | Lots 0 (reste), 2, 3.6, 3.4, 3.7 ; protocole de la nouvelle série thermique (0.2 b) ; textes de la méthodologie. Avancée tant que le site est en ligne, pour y vérifier et essayer (décision du 08/12) | Q1b selon les lots |
| à la réactivation | **2 — Mise en service** | Déploiement des PR de la phase 1 dans l'ordre du § 8.3 ; contrôles sur le site ; départ daté de la nouvelle série thermique | Q1b ; bascule consignée |
| ensuite | **3 — Améliorations** | Lot 3 (reste), lot 4, lot 5, ports (§ 7.4) | Q6, Q7, Q10 |

---

### 8.3 Phases et tâches

Effort : S = une session, M = deux ou trois. Chaque tâche renvoie à l'identifiant de l'audit.

#### Phase 0 — avant le 15/12

**PR S1 — Vérité thermique** (S). But : plus aucun zéro fabriqué dans OMEGA, sur /map ni dans le panneau.

- [x] **0.2 a** — `Flask/lib/omega_collector.py`, `_collect_thermal` : une source arrêtée ou un zéro sur son emprise
  donne `_absent('thermal_total', raison)` ; plus de lecture par HTTP local d'une route qui renvoie un succès vide.
  *Bascule données : décision Q1a, datée, consignée dans l'archive des observations, les deux moteurs.*
  Test : sur l'ancien code, une réponse FIRMS vide produit `thermal_total = 0` (échec du test) ; sur le nouveau, la
  valeur est absente avec sa raison.
- [x] **0.1** — FIRMS sur NOAA-20 et NOAA-21 : `services/firms_service.py` (source par défaut), `routes_firms.py`,
  `firms_grid.py`, `tasks/scheduled_tasks.py` (`fetch_firms_snapshot`), `layer_catalog.py` (`nasa_firms_viirs`,
  `nasa_firms_viirs_5d`), `static/js/satellite.js` (source par défaut). Les deux passages fusionnés et dédoublonnés ;
  chaque détection garde son satellite. **Zéro détection sur le monde entier en 24 h = échec** (`success: False`,
  raison), jamais « aucun feu ».
  Tests : `tests/test_firms_grid.py` étendu ; une réponse vide mondiale est un échec ; aucune référence à
  `VIIRS_SNPP_NRT` hors d'un commentaire daté.
- [x] **0.3** — `static/js/satellite_intelligence.js` : retrait du repli `MODIS_Terra_Thermal_Anomalies_Day` ; grille
  vide → « feux indisponibles (raison) ». Test Node dans `static/js/tests/`.
- [x] **Méthodologie** : section de collecte FIRMS réécrite ; lignes du Journal des méthodes pour 0.1 et 0.2 a.
  La page n'avait pas de section FIRMS : elle est écrite (carte « Fire and Thermal Anomalies » du § 1.3, ligne
  « Environment » du § 3.1) ; trois lignes au Journal (0.1, 0.2 a avec Q1a, 0.3).
- [x] **Q1a** — script de marquage `Flask/lib/omega_thermal_marking.py`, à lancer par l'auteur après le déploiement
  (§ 9.4). Compte rendu de S1 : § 9.

Note : 0.2 a ne change **pas** de source pour OMEGA. Il arrête le faux zéro. La nouvelle série (0.2 b) a sa propre
échelle et son propre seuil ; elle se prépare en phase 1 et démarre à la réactivation.

**PR S2 — Les deux défauts signalés** (S à M). But : le panneau fait ce que l'auteur attend.

- [x] **1.1** — Retrait des fonds CartoDB de `layer_catalog.py` ; ajout du fond local clair (`flavor: light`) à côté du
  fond sombre, tous deux tirés de `/static/data/basemap.pmtiles`. OpenStreetMap Standard : selon Q4 (par défaut,
  conservé). Conservés aussi : OpenTopoMap et ESRI World Topo.
- [x] **1.2** — Plage par couche : `zoom_min`, `zoom_natif` (valeurs de l'annexe A) ; `maxZoom` explicite de
  la carte (18). Champs nommés `min_zoom` et `native_zoom`, dans la langue des autres champs du catalogue ; plus aucun
  `max_zoom` par couche (une seule limite fine, le natif) ; GIBS : natif = niveau du jeu de tuiles. Écarts à l'annexe A :
  § 10.2.
- [x] **1.3** — La sélection démarre **toujours** la couche à `zoom_min`, centre conservé (Q2, tranchée par la demande
  de l'auteur : « la sélection d'une couche la démarre à son niveau de zoom exploitable le plus large ») ; FIRMS et
  Copernicus lisent l'emprise après la fin du zoom (`zoomend`). De deux sélections rapprochées, seule la dernière reste
  sur la carte.
- [x] **1.4** — `maxNativeZoom` et bandeau « au-delà de la résolution native » ; sous `zoom_min`, bandeau ; aucune tuile
  Copernicus demandée sous `zoom_min`. Même règle sur /map (lumières nocturnes, imagerie du jour) : § 10.2, F7.
- [x] **1.5** — Badge « zoom 3–9 » ; choisir un fond ne retire plus la couche active (constat D3).
- [x] **1.6** — Tests Node (sélection depuis le zoom 2 et le zoom 12, fond puis couche, aucune entrée CartoDB) ; tests
  Python du catalogue (plages cohérentes avec les jeux de tuiles déclarés). Chacun vu en échec sur l'ancien code
  (§ 10.3).
- [x] **Méthodologie** : § 1.12 (fonds) corrigé ; ligne au Journal des méthodes. Compte rendu de S2 : § 10.

**PR S4 — Ports : une fenêtre d'un cycle radar** (S à M, avant le 15/12, Q10 option A).

- [x] `port_engine.py` : la recherche Sentinel-1 sur 7 jours reste la première, inchangée. Seulement si elle ne trouve
  rien (`no_acquisition`), une seconde recherche sur 13 jours (un cycle de 12 jours de Sentinel-1, § 7.4) ; le résultat
  porte `window_days: 13` et son `acquired_at`. Pourquoi pas une fenêtre de 13 jours d'emblée : la mosaïque
  `mostRecent` complète, pixel par pixel, une trace partielle avec des images plus anciennes ; une fenêtre plus longue
  changerait donc des valeurs aujourd'hui mesurées. Sentinel-2 (validation) garde sa fenêtre. Écart : le résultat de
  13 jours n'est pas la valeur du port ; il est publié à part, dans `last_cycle`, gardé en cache pour la journée
  (§ 11.1).
- [ ] ~~Consommateurs : `freight_tension` (congestion Cap / Suez, écarts par zone) et les signaux faibles lisent l'âge ;
  au-delà d'un âge fixé avant tout résultat, la valeur est absente pour eux. Test : une valeur de 12 jours n'entre pas
  dans la congestion si le seuil est plus court (échec sur l'ancien code, qui ignore l'âge).~~ Sans objet (08/12) :
  aucun consommateur ne lit `last_cycle`, et `occupancy` reste la valeur de la fenêtre de 7 jours (§ 11.1).
- [x] Option A (Q10) : les entrées du Trade-Bot ne changent pas, pas de bascule. Obtenu par construction, sans fenêtre
  recomptée depuis `scanned_at` chez chaque consommateur (§ 11.1). Test : sur les mêmes ports, tension du fret
  (congestion comprise) et indice portuaire identiques avec et sans `last_cycle`. Méthodologie : § 1.9 (ports) et
  Journal des méthodes.
- [x] Affichage : Quant-Lab, « LSI · Ports », sous la ligne des ports sans passage radar sur 7 jours : « ↺ Dernier
  passage du cycle radar, hors indice », avec la valeur, la date du passage et son âge au balayage, ou la raison de
  l'absence. Compte rendu de S4 : § 11.
- Contrôle : `/economic/api/macro/quant/ports/overview` le lendemain du déploiement (§ 8.6). Un port sans passage sur
  7 jours garde `occupancy` absente avec `no_acquisition`, et porte `last_cycle` : sa valeur et sa date, ou
  `no_acquisition` si le cycle aussi a manqué, ou la raison de l'échec.

**PR S3 — Identifiants Copernicus** (S, facultative avant le 15/12).

- [x] **2.3** — `/advanced/enable` et `/advanced/disable` réservés au superadmin (ou supprimés, selon Q5) ; le bouton
  « Couches Copernicus » ne coupe plus rien. Le jeton reste exposé (C1) jusqu'à 2.1, en phase 1. Fait : réservés au
  superadmin (401 sans connexion, 403 pour un inscrit) ; la suppression reste à Q5. Compte rendu de S3 : § 12.

#### Phase 1 — du 15/12 à la réactivation (hors serveur)

Ordre de travail, chaque ligne étant une PR prête, fusionnable par l'auteur, déployée à la réactivation :

1. [x] **0.4** — Capacités GIBS lues une fois par jour (cache Redis) : période des dates, jeu de tuiles et format par
   produit ; date servie affichée ; « série arrêtée le … » pour un produit hors délai ; échec de tuiles dit tel quel. M.
   *En partie fait par S5 (§ 13)* : date servie lue sur GIBS et affichée, date sans image dite, série en retard ou
   arrêtée signalée. *Reste fait par S12 (§ 20)* : début de chaque série lu dans son domaine temporel (DescribeDomains)
   une fois par jour, partagé entre les workers ; sélecteurs de dates bornés ; borne inventée de 2012 retirée.
2. [x] **0.5** — Remplacement des couches mortes, chaque remplacement essayé sur des tuiles réelles avant intégration :
   VIIRS NOAA-21 (couleur naturelle, M11-I2-I1), bande jour/nuit NOAA-20, **carte thermique VIIRS bande I5**
   (NOAA-20/21, jour et nuit), GOES « Fire Temperature », Himawari infrarouge ; glace de mer et produits Terra selon
   B1 et B4. Mêmes remplacements dans `Flask/services/chart_generator.py` (B5). M. *Fait par S5 (§ 13), avec le
   retrait d'OpenStreetMap (Q4) et la définition unique des couches Copernicus.*
3. [x] **0.9** — Source thermique européenne : Sentinel-3A/B SLSTR FRP (WFS EUMETView), couche et série distincte ; MTG
   FRP en couche de suivi, statut « démonstration » affiché ; attributions EUMETSAT et Copernicus (§ 7.5). Sans clé.
   *Condition : Q9.* M. *Couches faites par S8 (§ 16). Restent la série distincte, qui relève de 0.2 b (Q1b), et le
   contrôle croisé FIRMS / SLSTR, qui relève de 0.6 (la santé de chaque couche EUMETView est déjà servie).*
4. [x] **0.6** — Santé des sources mesurée : FIRMS par satellite, SLSTR, GIBS, Copernicus (dernier appel réussi),
   contrôle croisé FIRMS / SLSTR. S. *Santé faite par S9 (§ 17), contrôle croisé par S10 (§ 18).*
5. [x] **0.7** et **0.8** — WorldCover (essai de la source, sinon « non disponible ») ; retrait de l'heuristique NDVI. S.
   *Fait par S11 (§ 19) : WorldCover sur le Microsoft Planetary Computer, adresse vérifiée par une tuile témoin ;
   indices « non disponible ».*
6. [x] **0.2 b** — **Protocole de la nouvelle série thermique**, écrit et daté avant tout calcul : source (Q1b), emprise
   (mondiale ou tirée de la configuration), dédoublonnage, échelle et seuil, traitement des absences, comparaison
   FIRMS / SLSTR. Code prêt, bascule à la réactivation. S. *Fait par S28 (§ 36) : protocole
   `protocols/omega_thermal_series.md` (commité seul, avant le code), série `thermal_world_24h` lue dans la grille
   mondiale de la carte ; le « seuil de 500 à refixer » n'est lu par aucun calcul depuis O0 (§ 36.2, 1).*
7. [x] **2.1, 2.2, 2.4** — Proxy serveur des tuiles Copernicus avec cache ; `/advanced/token` retiré ; quota en tuiles
   réelles par utilisateur et global ; limite de débit propre aux tuiles ; plus de texte d'exception ; CSP alignée.
   *Condition : Q5.* M. *Fait par S13 (§ 21) ; parts du quota à confirmer (Q13).*
8. [x] **3.6** — FIRMS au niveau de /map (canvas, `firms_style.js`, grille aux petits zooms, rechargement au
   déplacement). Dépend de 0.1. S. *Fait par S14 (§ 22) : la couche de 24 h démarre au zoom 3 sur la grille.*
9. [x] **3.4** — Étiquettes et frontières au-dessus de l'imagerie, depuis le PMTiles local. S. *Fait par S15 (§ 23) :
   règles propres au calque, lisibles sur l'imagerie, plutôt que celles du style sombre.*
10. [x] **3.7** — Permaliens (couche, date, centre, zoom). S. *Fait par S16 (§ 24) : lien lu et vérifié à
    l'ouverture, bouton qui copie celui de la vue ; l'adresse ne suit pas la vue (Q15).*
11. [x] **4.4** — Méthodologie : sections et lignes du Journal pour 0.4, 0.5, 0.9, 0.2 b, lot 2, prêtes au déploiement. S.
    *Fait au fil des séances : chaque séance a réécrit sa section et ajouté sa ligne du Journal (S1 à S16). Reste
    0.2 b, avec son protocole (Q1b). Relu le 09/12 : un renvoi « §7.4 » de la ligne de S6 désignait le § 7.4 de
    l'audit, et se lisait comme une section 7.4 de la page, qui n'existe pas ; corrigé.*
12. [x] **Ports : AIS et ports « proxy »** (décisions de l'auteur du 08/12 au soir) — comptes AIS par port, à quai, au
    mouillage et en route à part, absents avec leur raison ; total sur les seuls ports comptés, qui le dit, représentatif
    à partir des deux tiers ; port sans mesure estimé par ses propres passages, port mesuré avec son écart ; « proxy »
    de Khalifa retiré. *Fait par S6 (§ 14).*
13. [x] **Q11, DS_Agent** — critères sans mesure inconnus dans l'analyse croisée, aucun total mondial attribué à un
    sujet, brief qui dit ce que l'analyse a pu évaluer ; valeur SDR précédente non fabriquée. *Fait par S7 (§ 15).*

#### Phase 2 — à la réactivation

- [ ] Déployer dans l'ordre de la phase 1 ; après chaque déploiement, commandes du § 8.6.
- [ ] **Bascule de la nouvelle série thermique** (0.2 b) : date et heure consignées dans l'archive des observations,
  les deux moteurs ensemble ; premiers relevés comparés FIRMS / SLSTR. Ligne prête au § 36.3, commandes au § 8.6.
- [ ] Zooms de l'annexe A revus sur le site (couche par couche, une seule sélection par couche Copernicus, quota
  surveillé).
- [ ] Consommation Copernicus mesurée sur une semaine après 2.1 (tableau de bord du compte).

#### Phase 3 — ensuite

- [x] **3.1** Copernicus daté — S22 (§ 30) : période et plafond de nuages sur chaque tuile, tuile sans période
  refusée ; dates d'acquisition de la vue lues sur le catalogue STAC public de CDSE ; un jour au choix ; liens.
- [x] **3.2** Rideau de comparaison — S23 (§ 31) : deux dates GIBS, deux périodes Copernicus, deux millésimes
  Sentinel-2 cloudless, de part et d'autre d'un rideau ; chaque côté dit sa date ; couche active retirée le temps de
  la comparaison.
- [x] **3.3** Millésimes s2cloudless — S20 (§ 28) : dix millésimes, 2016 à 2025, année dite, licence et attribution
  par millésime, `year` dans les liens.
- [x] **3.5** Nouvelles couches GIBS — S21 (§ 29) : sept couches essayées puis ajoutées (inondations VIIRS sur trois
  jours, OPERA DIST-ALERT, HLS Sentinel-2 et Landsat, IMERG, SO₂ OMPS NOAA-20, GPW 2020) ; écartées, avec leur raison :
  CO (AIRS, sur Aqua en fin de mission), inondations MODIS (Terra arrêté), eau de surface OPERA DSWx (recoupe les
  inondations).
- [x] **3.8** Lecture des couches GIBS par leurs tables de couleurs officielles — S24 (§ 32) : 17 couches dont les
  tuiles gardent exactement les couleurs de leur table ; valeur d'un point au clic, en intervalle ou en classe. Les
  rapports et des indicateurs éventuels n'en lisent pas encore (à décider, Q18).
- [x] **3.9** Traduction des couches — S25 (§ 33) : noms et descriptions des 49 couches en anglais, espagnol, chinois
  et russe, servis seulement s'ils rendent le français actuel (empreinte) ; mêmes nombres vérifiés par un test. Reste :
  les textes propres au panneau (messages, badges, barres), en français (§ 33.2).
- [x] **3.10** Textes propres au panneau dans les langues du site — S26 (§ 34) : 238 textes, cinq langues, français
  du code gardé comme source par un test.
- [x] **4.1** « Voir en imagerie » depuis /map — S18 (§ 26) : cellules de feux, VIIRS M11-I2-I1 du jour de la dernière
  acquisition ; pas de lien sur les conflits (lieux souvent au centre du pays) ni sur les autres couches (§ 26.2).
- [x] **4.2** Figures des rapports IA datées, produit indisponible dit tel quel — S19 (§ 27) : légendes datées
  (journée UTC de GIBS), produit absent nommé avec sa raison, lieu sans image gardé avec un avis ; Sentinel-2 SWIR,
  jamais affiché, retiré (Q17).
- [ ] **4.3** Indicateur exploratoire « lumières nocturnes » : protocole fixé avant tout calcul ; aucune entrée dans
  OMEGA ni dans le Trade-Bot avant validation. *Condition : Q7.* L. *Protocole écrit par S27 (§ 35,
  `protocols/night_lights.md`), aucune radiance lue ; ses choix attendent l'auteur (Q19) ; rien n'est calculé avant.*
- [x] **Lot 5** Nettoyage — S17 (§ 25) : `Flask/Satellite/` et ses copies `.backup*`, `monitoring/`, code mort de
  l'interface (outil d'indices, `deactivateAdvancedMode`), spécification OpenAPI jamais servie ; `/api/cache/clear`
  vide enfin les détections YOLO ; clé EOS retirée des réponses publiques (constat en chemin). 5.2 et 5.3 étaient
  déjà fermés par S5 et S2. Laissés, avec leur raison : I6 (profils de /map enregistrés) ; affichage des couches EOS
  (Q16).
- [ ] **Ports** (§ 7.4, avec le chantier du Quant-Lab) : essai de Global Fishing Watch (AIS satellitaire) là où
  AISStream ne reçoit rien (Shanghai, Ningbo, Busan, Kaohsiung, Golfe, Djibouti) ; essai NISAR ; défauts relevés dans
  `scan_port_occupancy` (replis `.get(…, 0)`, `ais_ships_moored` qui compte aussi le mouillage, capacité par défaut des
  ports « proxy »), corrigés par S6 (§ 14). *Condition : Q10.* *NISAR essayé par S29 (§ 37) : 1,8 à 3,8 passages tous
  les 12 jours sur chacun des 19 ports, couche d'affichage ajoutée au panneau ; une mesure demanderait le jeton
  Earthdata et une lecture des fichiers HDF5 (Q20). Global Fishing Watch : conditions et API lues, essai en attente d'un
  compte (Q20).*
- [ ] **Masques d'eau des ports** (Q24, § 37.10, `protocols/port_water_masks.md`) : contrôle des 19 masques contre
  WorldCover (règle A, fixée avant calcul) ; construction proposée du bassin (B), à valider par l'auteur avant la
  reconstruction automatique du 14/12 ; décision sur la publication des ports non validés (bascule données).
  *Lancés par l'auteur le 10/12 : contrôle (A) et protocole (B) ; S32, § 37.11. Q24 tranchée le 10/12 ; moteur
  modifié par S33 (§ 37.13) : à déployer, puis contrôle du § 8.6 ; reste à lire sur les images la cause des refus.*
- [ ] **Vue des ports dans le panneau** (demande de l'auteur du 10/12, protocole C) : pour chaque port, les images
  (Sentinel-2 cloudless, Copernicus fausses couleurs infrarouge datées, NISAR de GIBS au dernier passage, WorldCover)
  et, en transparence par-dessus, le bassin, les postes réels, la rade et l'eau permanente du moteur, lus dans son
  cache, avec légende, dates et verdict du contrôle A ; rideau de comparaison. Après A et B. *Écrite par S35
  (§ 37.17), pour une PR suivante, à déployer après la #255.*
- [ ] **Indicateur exploratoire d'encombrement des terre-pleins** (demande de l'auteur du 10/12, § 37.12) : cube
  multi-capteurs par port (Sentinel-2 à 10-20 m pour discriminer, radar Sentinel-1 et NISAR pour la géométrie et le
  métal, statistiques dans le temps) ; aires de stockage délimitées (WorldCover, cartes portuaires) ; part couverte de
  piles suivie dans le temps (une surface, pas un nombre de conteneurs). Conversion en EVP seulement en intervalle,
  d'après les engins de chaque terminal (hauteur de gerbage : aucune règle ISO d'exploitation ; portiques sur pneus 5
  pleins ou 6 vides, cavaliers 3 ou 4, portiques automatisés jusqu'à 8 ou 9) ; validation contre les trafics mensuels
  publiés par les ports. Protocole écrit avant tout calcul ; classe « estimée » ; aucune entrée dans OMEGA ni dans le
  Trade-Bot avant validation et décision de l'auteur. Hyperspectral (EnMAP, PRISMA à 30 m, EMIT vers 60 m) écarté pour
  le suivi courant : trop grossier, acquisitions sur demande. *Condition : masques d'eau validés (Q24) et vue des
  ports.*
- [ ] ~~Piste « énergie » : VIIRS Nightfire~~ : écartée le 08/12 (licence payante hors universités, § 7.5).

---

### 8.4 Décisions de l'auteur

Numérotées Q, pour ne pas les confondre avec les constats D ; elles reprennent les questions du § 5.

| # | Question | Bloque | État |
|---|---|---|---|
| Q1a | Rendre `thermal_total` absent avant le 15/12 (arrêt du faux zéro, sans changer de source) ; marquer absents les points du 02/11 au déploiement, ou les laisser en les signalant dans l'archive ? | S1 (partie OMEGA) | **tranchée le 08/12/2026** : oui ; les points de la série OMEGA depuis l'arrêt de Suomi NPP (02/11/2026) sont marqués absents. L'archive des observations n'est pas réécrite (elle garde ce que les moteurs ont vu) : elle reçoit une note datée. Script écrit le 08/12 (§ 9.4) : les zéros écrits depuis 13:00 UTC le 02/11 (heure de l'arrêt selon FIRMS) ; les zéros antérieurs restent, comptés |
| Q1b | Nouvelle série thermique : FIRMS NOAA-20/21, Sentinel-3 SLSTR, ou les deux en séries distinctes ; emprise mondiale ou tirée de la configuration | 0.2 b, phase 2 | **tranchée le 09/12/2026 : « les deux, emprise mondiale, départ à aujourd'hui »**, lu comme les deux satellites NOAA-20 et NOAA-21 additionnés, réponse aux trois choix posés juste avant (satellites, emprise, départ) ; Sentinel-3 SLSTR reste comparaison, publiée à côté de la valeur (§ 36.2, 6). Lecture confirmée par l'auteur le même jour ; il écarte aussi une série SLSTR distincte dans OMEGA, même en simple observation : la comparaison reste celle publiée avec la série FIRMS (protocole, T7). La source avait été identifiée le même jour par l'auteur : la page LANCE « Transitioning from Suomi NPP to NOAA-20 & NOAA-21 » (flux VJ1 et VJ2 au lieu de VNP ; page refusée à la lecture automatique, 403 : contenu connu par les extraits du moteur de recherche). Protocole et code : S28 (§ 36) |
| Q2 | La sélection ramène toujours au zoom le plus large exploitable | 1.3 | **tranchée** par la demande du 07/12 |
| Q3 | Valeurs de zoom de l'annexe A | 1.2 | retenues comme point de départ (plan validé) ; revues sur le site en phase 2 |
| Q4 | Retirer aussi OpenStreetMap Standard ? | 1.1 | **tranchée le 08/12/2026 : oui**, retiré (PR S5) |
| Q5 | Copernicus ouvert aux anonymes (quota en tuiles) ou réservé aux comptes ; supprimer la saisie d'identifiants ? | 2.1 à 2.3 | **tranchée le 08/12/2026 : ouvert aux anonymes**, avec le quota en tuiles réellement demandées (2.1, 2.2). La suppression de la saisie d'identifiants n'est pas tranchée à part : elle reste réservée au superadmin (S3) |
| Q6 | Le site est-il un usage non commercial au sens d'EOX ? | 3.3 | **tranchée le 08/12/2026 : oui**. Le site est non commercial, à but expérimental et pédagogique ; le Trade-Bot ne constitue pas un conseil en investissement (avertissement visible dans l'interface) |
| Q7 | Ouvrir l'étude « lumières nocturnes » avec son protocole ? | 4.3 | **tranchée le 08/12/2026 : oui**, protocole fixé avant tout calcul ; aucune entrée dans OMEGA ni dans le Trade-Bot avant validation |
| Q8 | Ordre des lots | tout | **tranchée** : 0 → 1 → 2 → 3.6, 3.4, 3.7 → le reste (plan validé le 07/12) |
| Q9 | Intégrer EUMETView (Sentinel-3, MTG) ; licences lues le 08/12 : libres avec attribution | 0.9 | **tranchée le 08/12/2026 : oui**, intégration d'EUMETView. Compte EUMETSAT créé par l'auteur le 08/12 ; Nightfire écarté. Couches intégrées par S8 (§ 16) |
| Q10 | Ports : fenêtre radar de 13 jours et âge maximal d'une mesure pour les consommateurs (bascule données) ; essais Global Fishing Watch et NISAR | S4, phase 3 | **tranchée le 08/12/2026 : option A**. La tension du fret garde un âge maximal de 7 jours, compté depuis l'heure du balayage : son entrée ne change pas, pas de bascule. Seul l'affichage des ports gagne les valeurs datées jusqu'à 12 jours. Essais Global Fishing Watch et NISAR approuvés |
| Q11 | DS_Agent (`cross_analyzer.py`) : l'indicateur thermique n'a aucun producteur réel, et `.get('thermal_total', 0)` rend « activité thermique faible » toujours vraie dans les insights `media_overweight` (de même `conflict_events_change` et `death_stats['day']` à 0 quand ils manquent). Ces insights entrent dans `omega:ds_agent_report`, lu par le Trade-Bot (`ds_agent_brief`). Rendre ces critères inconnus quand la donnée manque (pas d'insight) ? | hors S1 ; bascule données | **tranchée le 08/12/2026 : oui** : critères inconnus quand la donnée manque, pas d'insight. Bascule données, datée et consignée dans l'archive des observations, les deux moteurs (PR S7). *S7 écrite (§ 15) : le brief n'atteint pas le Trade-Bot (la route réécrit la clé sans `brief_fr`) ; l'énoncé « lu par le Trade-Bot » était inexact. Entrées inchangées, pas de bascule ; question Q12* |
| Q13 | Parts du quota Copernicus (S13, § 21) : le site prend par défaut tout le quota mensuel officiel du compte (10 000 requêtes), que partagent l'acquisition d'images des rapports et le balayage radar des ports, non comptés par le site (précision de S19 : l'image Sentinel-2 des rapports n'a jamais été demandée, faute de jeton lu, et S19 la retire ; reste le balayage des ports, § 27.2, 1) ; un visiteur a 120 tuiles de 512 px par heure (une vue de 12 à 20 tuiles : 6 à 10 vues), la même chose connecté ou non. Réserver une part aux autres usages (`COPERNICUS_TILES_PER_MONTH`, par exemple 8 000) ; garder 120 par heure (`COPERNICUS_TILES_PER_HOUR_PER_VISITOR`) ; donner plus aux comptes connectés ? | réglage du serveur | **tranchée le 11/12/2026** : priorité aux traitements du logiciel (balayage des ports), le reliquat aux tuiles du panneau, restriction plus forte pour les visiteurs non inscrits (elle n'existait pas). Valeurs validées le même jour (60 / 120) ; fait (§ 37.22) |
| Q14 | Un identifiant d'instance Copernicus par défaut est écrit dans `layer_catalog.py` (versionné), utilisé quand `COPERNICUS_WMS_INSTANCE_ID` manque au `.env` (§ 21.2). Il ne sort plus par l'API (S13), mais il reste dans le code. Vérifier que le `.env` du serveur porte la variable, puis retirer la valeur par défaut (sans variable, Copernicus « non configuré ») ? | aucune | **tranchée le 11/12/2026** (recommandation, § 37.20) : retirer la valeur par défaut du code ; variable présente dans le `.env` du serveur (relevé de l'auteur). Fait (§ 37.23) |
| Q15 | Permaliens (S16, § 24) : l'adresse de la page ne suit pas la vue ; le lien de la vue se copie par un bouton. Une adresse qui suit la carte (comme les sites de cartes) changerait l'historique à chaque déplacement ; GA4, à sa configuration par défaut (« changements de page selon l'historique du navigateur »), peut alors compter une page vue par déplacement. Garder le bouton seul ; ou faire suivre l'adresse après avoir désactivé ce réglage dans la propriété GA4 (non vu d'ici) ? | aucune | **tranchée le 11/12/2026** (recommandation, § 37.20) : le bouton seul ; l'adresse ne suit pas la vue |
| Q16 | Couches EOS (S17, § 25.2, 1 et 2) : avec `EOS_API_KEY` sur le serveur, cinq couches EOS sont listées mais ne s'affichent jamais (leur `requires_auth` les envoie sur le chemin Copernicus). Les ouvrir par le proxy du serveur les ouvrirait à tous les visiteurs sur le compte EOS, sans quota tenu par le site (seule la limite de 600 requêtes d'image par minute et par adresse). Les retirer, les garder cachées, ou les ouvrir avec un quota comme Copernicus (Q5) ? D'abord : la clé est-elle sur le serveur (commande du § 8.6) ? | Couches EOS du panneau | **tranchée le 11/12/2026** (recommandation, § 37.20) : les cinq couches ne sont plus listées tant qu'elles ne sont pas branchées ; le connecteur reste. Fait (§ 37.22) |
| Q17 | Image Sentinel-2 dans les rapports (S19, § 27.2, 1) : la figure annonçait une image Sentinel-2 SWIR qui ne s'est jamais affichée (jeton jamais trouvé) ; S19 la retire. La brancher demanderait au compte Copernicus une image de 1 024 px par lieu (trois lieux par rapport au plus), sur le quota de Q13 ; et pour la publier, il faudrait sa date d'acquisition, que le WMS ne donne pas (3.1, par le catalogue). La brancher avec 3.1, ou laisser les rapports sur VIIRS ? | aucune (3.1 si oui) | **tranchée le 11/12/2026** (recommandation, § 37.20) : les rapports restent sur VIIRS |
| Q18 | Lire les couches GIBS (tables officielles, S24) ailleurs que dans le panneau : intervalles cités par les rapports IA aux lieux de leurs figures ; indicateurs (NDVI d'une zone, eau, température), qui demanderaient un protocole fixé avant tout calcul et n'entreraient dans OMEGA qu'après validation | phase 3 | **tranchée le 11/12/2026** (recommandation, § 37.20) : reportée ; rien hors du panneau avant un protocole écrit et validé |
| Q19 | Valider les choix du protocole des lumières nocturnes (`protocols/night_lights.md`, N9 : frontières, nuages, drapeau 2, Lune, seuils, sources du registre des coupures, critères de réussite, NOAA-21) ; puis créer le jeton Earthdata (LAADS) sur le serveur | 4.3 | **tranchée le 11/12/2026** (recommandation, § 37.20) : choix de N9 validés tels que proposés, sous réserve du guide de la collection 2.0 à lire avant tout calcul |
| Q20 | Ports (S29, § 37) : **(a)** Global Fishing Watch : créer un compte et un jeton (gratuit à l'inscription, licence CC BY-NC 4.0, usage non commercial ; inscription réservée à une organisation « qui soutient l'usage durable des ressources océaniques », que GFW peut refuser ; mention « Powered by Global Fishing Watch » ; jeton jamais dans une page publique, donc sur le serveur seulement) ; **(b)** NISAR : mesurer l'occupation sur ses fichiers (jeton Earthdata de Q19, lecture partielle des fichiers HDF5 de 1,2 Go, bibliothèque `h5py` absente des dépendances, méthode du radar en bande C à revalider en bande L par un protocole), ou s'en tenir à l'affichage | Ports, phase 3 | **tranchée le 09/12/2026** : (a) compte Global Fishing Watch créé et jeton obtenu par l'auteur ; (b) « la solution la plus précise » : mesure sur les fichiers NISAR, protocole d'abord. Jeton Earthdata obtenu le même jour (il sert aussi Q19). Les deux jetons sont inscrits par l'auteur dans le `.env` du serveur, sous `GFW_API_TOKEN` et `EARTHDATA_TOKEN` ; ils n'entrent jamais dans le dépôt |
| Q21 | Valider les choix du protocole de la mesure des ports sur NISAR (`protocols/nisar_ports.md`, P10 : polarisation, filtre du chatoiement, ports témoins et référence de l'étalonnage, taille d'un navire, bande des postes à 20 m, fenêtre d'appariement avec Sentinel-1, critères de réussite, produits admis) ; choisir où se fait l'étape P0 (lecture d'un fichier réel avec le jeton Earthdata) : depuis l'environnement de développement (jeton saisi par l'auteur dans un formulaire sécurisé, jamais visible) ou sur le serveur (`h5py` à installer) | Ports, phase 3 | **tranchée le 09/12/2026** : choix C1 à C8 validés ; P0 sur le serveur, avec `h5py` installé (script `nisar_p0.py`, S30, § 37.6) |
| Q22 | Protocole NISAR des ports : C3 (étalonnage du 01/07 au 30/09/2026) et C8 (produits validés seulement) ne tiennent pas ensemble, les produits validés des ports témoins ne commençant que les 21-22/10 (§ 37.6). Option A, recommandée : étalonnage sur les passages validés des ports témoins du 21/10 au 15/11/2026, validation sur les passages postérieurs et sur les autres ports. Option B : admettre les produits provisoires pour l'étalonnage seul (maturités mêlées). À trancher avant toute lecture de rétrodiffusion | Ports, phase 3 | **tranchée le 09/12/2026 : option A**, avant toute lecture de rétrodiffusion ; protocole réécrit (P6, P7, C3) pendant que P0 tourne sur le serveur |
| Q24 | Masques d'eau du moteur Sentinel-1 faux à Singapour et en partie à Shanghai (§ 37.10) : terminal à conteneurs classé en eau, « postes réels » sur la ville et les terre-pleins, quais du sud-ouest de Yangshan classés eau permanente. (a) Relever les 19 ports (lecture seule, comparaison à une référence indépendante) ; (b) d'ici là, que publie la mesure Sentinel-1 pour les ports touchés : rien (« masque non validé », bascule données, deux moteurs, archive des observations) ou la valeur actuelle avec un avertissement ; (c) corriger la construction du bassin (seuil, nombre de vues claires, référence indépendante) avant la reconstruction du 14/12 | Ports, phase 3 | **tranchée le 10/12/2026** : (a) contrôle des 19 masques contre WorldCover (règle fixée avant calcul) : 1 validé (§ 37.12) ; (b) « masque non validé » : pas de valeur, la raison publiée (bascule données, § 37.14) ; (c) construction B avec le proche infrarouge, 120 jours, bassin à 10 % des vues et au moins deux fois (20 % d'abord proposé, écarté par l'auteur : il exclut les postes occupés plus de 80 % du temps). Codé par S33 (§ 37.13) ; vue des ports dans le panneau ajoutée au plan |
| Q25 | Ports : les occupations publiées du 02/11 au déploiement de S33 l'ont été sous des masques d'eau faux (§ 37.12 : 18 sur 19 non validés, 12 à 93 % des postes sur la terre). Elles restent dans l'historique sous leur méthode (`postes_reels`), que la nouvelle méthode ne lit pas. Les marquer en plus dans l'historique (`port:occupancy:history`) et dans l'archive des séries (comme les zéros thermiques de Q1a, l'archive des observations recevant une note datée), ou les laisser telles quelles ? | Ports, phase 3 ; bascule données | **tranchée le 10/12/2026 : oui, comme Q1a** (« oui, marque-les comme pour Q1a stp »). Les valeurs des 18 ports au masque non validé, et tout indice qu'elles ont nourri, sont marquées absentes dans l'historique, son archive et les observations des signaux faibles ; celles de Jebel Ali, dont le masque a passé le contrôle, restent ; l'archive des observations n'est pas réécrite. Script `Flask/lib/port_mask_marking.py` (§ 37.16), à lancer après le déploiement de S33 et un premier balayage |
| Q26 | Ports dans l'indice de stress logistique (LSI) : l'auteur, le 11/12/2026, en fait une composante de premier ordre (« le module de logistique doit permettre de voir les concentrations de transits de marchandises sur les axes maritimes par variation des tonnages et occupation des zones containers »). Le LSI n'a aujourd'hui aucune composante portuaire ; l'en-tête du balayage des ports dit pourtant qu'il « alimente la phase 5 du LSI ». Le LSI entre dans l'Oracle (domaine approvisionnement, 0,20), que lisent les deux moteurs ; il n'est plus dans la conviction du moteur v2 depuis la v2.5 (observation seule) : bascule données. À fixer avant tout calcul : la grandeur (écart d'occupation de chaque port à ses passages précédents, pondéré par la capacité, ou niveau), l'échelle 0-100, le poids, la couverture minimale (ports, régions), le double compte dans l'Oracle (composantes « ports », « LSI » et « fret » du même domaine) ; plus tard, l'encombrement des terre-pleins (indicateur exploratoire) et les axes maritimes | Ports, logistique ; bascule données | **tranchée le 11/12/2026** (« oui pour les deux, corrige le test et lance le LSI » ; « c'est bien de traiter Oracle, ses résultats n'auraient aucun sens avec un triple comptage ») : composante `ports_congestion` du LSI, écart absolu moyen pondéré par la capacité, 0 à la normale, 25 points = 100, 6 ports dans 2 régions au moins, poids 0,15 (les autres ×0,85) ; composante « ports » de l'Oracle hors composite dès que le LSI compte les ports. Protocole commité avant le code (`economic/protocols/lsi_ports.md`) ; S37, § 37.19 |
| Q23 | Référence de l'étalonnage NISAR (P6) : telle que fixée (emprise + 2 km, tous types, à quai, confiance 3-4), elle compte de 119 à 384 navires à Rotterdam et Anvers, bien plus que les postes mesurés, et baisse vers les passages récents (visites en cours invisibles). À resserrer sur les comptes du second passage de P0 : emprise sans marge, cargos seulement, escales longues à part ; et fixer l'âge minimal d'un passage pour que ses visites soient finies | Ports, phase 3 | **tranchée le 09/12/2026 : étalonnage prospectif** (« oui, étalonnage prospectif, écris le code de la mesure ») : à partir du déploiement, sur l'occupation Sentinel-1 datée (S6), l'AIS en contrôle (S30), seuil fixé à la vingtième paire ; Q22 remplacée ; protocole réécrit (P6, P7, C3) et code de la mesure écrit (S31, § 37.9). Avant la décision : second passage de P0 fait (§ 37.8) : la référence GFW est écartée (escales de service, presque aucun cargo dans les emprises) ; options A (Sentinel-1 du moteur), B (AISStream, prospectif), A puis B ; essai de faisabilité de A : méthode des postes réels seulement depuis le 02/11, 21 paires au plus jusqu'au 30/11, heure du passage Sentinel-1 incertaine dans les relevés du code en service ; nouvelle proposition : étalonnage prospectif après le déploiement, sur Sentinel-1 daté (S6) et l'AIS (S30), environ un mois pour 20 paires |
| Q12 | Le brief DS_Agent n'arrive pas au Trade-Bot : `/api/omega/ds-agent-report` réécrit `omega:ds_agent_report` sans `brief_fr`, que lit le cadre de décision ; le dossier publie `available: True` avec un brief vide (§ 15.2). Réparer le canal, comme publier `available: False` tant que le brief manque, change l'entrée du seul moteur LLM (l'algorithme ne lit pas le brief), alors qu'une bascule touche les deux moteurs de la même façon. Réparer (bascule datée, et quelle entrée pour l'algorithme), publier l'absence, ou laisser en l'état jusqu'à la fin de la période fantôme ? | bascule données | **tranchée le 11/12/2026 : réparer**. Fait : la route garde `brief_fr`, l'absence se dit, l'arbitre du v2 lit le même brief ; bascule à dater au déploiement (§ 37.21) |

Décisions et précisions du 08/12/2026 au soir, données par l'auteur avec celles du tableau :

- **Déploiement** : une seule PR, globale, à la fin de ces travaux. Les lots de la phase 1 n'attendent pas l'expiration
  du serveur : ils avancent tant que le site est en ligne, pour les vérifier et les essayer dessus.
- **Ports, AIS** (pour la PR S6) : les comptes AIS manquants ne se déduisent pas du total, sinon le résultat est
  biaisé ; un total tiré des seuls comptes qui fonctionnent le signale, sans compter les autres comme zéro. Une valeur
  n'est exploitable que sur un échantillon conséquent : l'architecture va dans ce sens, il s'agit de renforcer la
  structure.
- **Ports « proxy »** (pour la PR S6) : leurs transits s'estiment par la moyenne de leurs passages connus sur les
  périodes les plus récentes disponibles, pour donner une estimation de variation quand de nouvelles données arrivent ;
  but : estimer les variations des flux logistiques.
- **Clé FIRMS** : l'auteur en demande une nouvelle (constat E3, § 9.2) et l'inscrit lui-même dans le `.env` du serveur.
- **Jetons Global Fishing Watch et Earthdata** (09/12/2026, Q20) : obtenus par l'auteur, inscrits par lui dans le `.env`
  du serveur (`GFW_API_TOKEN`, `EARTHDATA_TOKEN`). Un jeton Earthdata expire 60 jours après sa création : le code dit son
  refus (HTTP 401) comme un échec, jamais comme une absence de données. Inscrits et essayés par l'auteur le 09/12/2026
  vers 19:36 (heure du serveur) : une requête de visites au port à Global Fishing Watch et la lecture d'un fichier de
  contrôle NISAR répondent HTTP 200. Constat : le `.env` est lisible par tous les comptes du serveur (`-rw-r--r--`,
  root) ; à restreindre une fois connu l'utilisateur qui exécute le site et les workers.

---

### 8.5 Points de contrôle (critères de fin)

| Étape | Fini quand | Preuve |
|---|---|---|
| S1 | Plus aucun `thermal_total` à 0 fabriqué : la valeur est absente avec sa raison, ou mesurée sur une source vivante ; /map ne montre plus de couche de remplacement vide ; la grille dit son échec ou ses feux | Série OMEGA sur 24 h, `firms/grid`, comptes par satellite (§ 8.6) |
| S2 | Aucune entrée CartoDB ; chaque couche démarre à son `zoom_min` (`min_zoom` dans le code) depuis le zoom 2 et le zoom 12 ; au-delà du natif, la couche reste visible avec son bandeau | Tests Node et Python ; essai du navigateur sans tête rejoué **hors Copernicus** |
| S4 | Un port sans passage radar sur 7 jours garde sa valeur absente et montre le dernier passage du cycle, daté, hors indice ; entrées de la tension du fret, de l'indice portuaire et de l'Oracle inchangées | Tests Python et Node ; commande du § 8.6 le lendemain du déploiement |
| S3 | Un inscrit qui n'est pas superadmin ne peut ni couper Copernicus ni remplacer les identifiants du serveur ; le bouton « Couches Copernicus » n'appelle plus `/advanced/disable` | Tests Python et Node ; commandes du § 8.6 |
| S5 | Aucune couche GIBS d'un satellite arrêté ou d'une série que GIBS ne sert plus ; la date affichée est celle de l'image servie ; une date sans image ne laisse aucune couche à l'écran et le dit ; aucune image vide dans les rapports ; plus d'OpenStreetMap | Tests Python et Node ; commandes du § 8.6 |
| S6 | Aucun compte AIS à zéro pour un port sans position reçue : absent, avec sa raison ; le total AIS dit ses ports et sa représentativité ; aucun port estimé par un autre ; estimation et écart publiés à part ; entrées de l'indice, de la tension du fret et de l'Oracle inchangées | Tests Python et Node ; commande du § 8.6 |
| S7 | Aucun insight DS_Agent sur un critère sans mesure ; aucun total mondial attribué à un sujet ; un brief dont l'analyse croisée n'a rien pu évaluer le dit | Tests Python ; commande du § 8.6 après un cycle DS_Agent |
| S8 | Points chauds Sentinel-3 et MTG dans le panneau, à part de FIRMS ; fenêtre comptée sur l'heure d'observation ; satellite en échec nommé ; valeur non publiée absente ; emprise hors du disque MTG refusée ; statut « démonstration » et attributions affichés | Tests Python et Node ; commandes du § 8.6 |
| S9 | La ligne d'état du panneau dit la santé mesurée de chaque source, avec sa raison et l'heure de la mesure ; FIRMS en échec n'y est jamais « ✓ » ; un satellite FIRMS en échec n'a pas de compte ; la dernière acquisition FIRMS porte sur toutes les détections ; le jeton Copernicus ne sort pas du serveur | Tests Python et Node ; commande du § 8.6 |
| S10 | Chaque grille FIRMS porte le contrôle croisé avec SLSTR (deux parts, comptes, fenêtres, méthode), sans seuil de verdict ; une source en échec le rend absent avec sa raison, une source incomplète le rend partiel ; un échec d'EUMETView ne touche pas la grille | Tests Python et Node ; commande du § 8.6 |
| S11 | WorldCover n'est affichée qu'avec une adresse dont la tuile témoin tient dans la légende officielle ; en échec, « non disponible » avec la raison et rien à l'écran ; aucune tuile demandée sous le zoom 6 ; le proxy WMS ne rend jamais le texte d'une exception ; toute route d'indice répond « non disponible » avec sa raison, aucune valeur tirée d'une couleur | Tests Python et Node ; commandes du § 8.6 |
| S12 | Les sélecteurs de dates d'une couche GIBS datée vont du début de sa série, lu sur GIBS, à sa dernière image servie ; une borne non lue reste vide avec sa raison ; une date d'avant la série est refusée avec son début ; aucune date bien formée n'est remplacée en silence | Tests Python et Node ; commande du § 8.6 |
| S13 | Aucun jeton ni adresse d'instance Copernicus ne sort du serveur (`/advanced/token` : 404 ; `/api/layers` sans `/ogc/wms/`) ; les tuiles passent par le serveur, gardées 24 h ; le quota compte les tuiles demandées à Copernicus (visiteur par heure, site par jour et par mois) et dit son refus ; sans Redis, aucune tuile demandée à Copernicus ; images des tuiles mises en cache par le navigateur, hors de la limite de 100 par minute ; GSAP et Chart.js permis | Tests Python et Node ; commandes du § 8.6 |
| S29 | La couche NISAR s'affiche aux zooms 6 à 13 avec la date de l'image servie ; une date sans image n'affiche rien et le dit, avec la dernière date servie ; nom et description dans les cinq langues ; aucune valeur lue | Tests Python ; essai dans un navigateur (§ 37.4) ; commande du § 8.6 |
| S28 | `thermal_world_24h` a une valeur, avec sa provenance (heure de la grille, compte de chaque satellite, comparaison SLSTR), dans les 30 min qui suivent le déploiement et un passage de la grille ; une grille absente, vieille de plus de 40 min, partielle ou calculée autrement donne une valeur absente avec sa raison, jamais 0 ni la somme d'un satellite ; `thermal_total` n'est plus écrit | Tests Python ; commandes du § 8.6 ; ligne de bascule datée (§ 36.3) |
| S26 | Dans chaque langue du site, messages, badges, barres, fenêtres de lecture et de feux, santé des sources, liens et comparaison sont dans la langue choisie, avec ses dates et ses décimales ; le compteur de tuiles Copernicus aussi ; en français, rien ne change | Tests Python et Node ; essai du navigateur (§ 34.4) ; vue du § 8.6 |
| S25 | Dans chaque langue du site, les cartes des couches, la liste de la couche active, le libellé de la comparaison et la recherche disent le nom et la description traduits ; changer de langue les redit sans perdre la sélection ; un français modifié sans sa traduction est affiché en français | Tests Python et Node ; essai du navigateur (§ 33.4) ; vue du § 8.6 |
| S24 | Un clic sur l'une des 17 couches lisibles donne l'intervalle (ou la classe) de la table officielle, avec la date de l'image, la taille du pixel et le nom de la table ; un pixel transparent ne donne aucune valeur et dit ce qu'il peut être ; une couche sans table exacte ne se lit pas | Tests Python et Node ; essai du navigateur (§ 32.4) ; commande du § 8.6 |
| S23 | Le mode comparaison montre deux images de la même couche de part et d'autre d'un rideau que l'on fait glisser, chacune avec sa date ; la couche active n'est pas dessous ; un côté sans image : pas de comparaison, raison dite ; à la sortie, la couche active revient | Tests Node ; essai du navigateur (§ 31.4) ; vue du § 8.6 |
| S22 | Une tuile Copernicus sans période est refusée (400, raison) ; avec période, l'image est celle de la période, et la barre dit la période, le plafond et les acquisitions de la vue (heure, satellite, nuages) ; un clic n'affiche qu'un jour ; le lien rouvre la période | Tests Python et Node ; essai du navigateur (§ 30.4) ; commandes du § 8.6 |
| S21 | Les sept couches de 3.5 s'affichent avec la date de l'image servie ; GPW dit « estimation pour 2020 », jamais 2899 ; l'attribution de chaque couche GIBS est celle de son fournisseur (HLS Sentinel-2 : données Copernicus modifiées) ; les descriptions disent ce qu'une zone vide ou une tache ne prouve pas | Tests Python et Node ; essai du navigateur (§ 29.4) ; commandes du § 8.6 |
| S20 | La mosaïque Sentinel-2 cloudless dit son année ; la barre offre les millésimes 2016 à 2025 (2025 par défaut) ; l'attribution suit le millésime, avec sa licence ; `year=…` ouvre un millésime, une année absente est ignorée et dite | Tests Python et Node ; essai du navigateur (§ 28.4) ; commandes du § 8.6 |
| S19 | Chaque image satellite d'un rapport porte sa date ; un produit sans image y est nommé avec sa raison ; un lieu sans image garde un avis sans numéro ; aucune mention de Sentinel-2 ; coordonnées avec leur hémisphère | Tests Python ; essai sur GIBS (§ 27.4) ; commande du § 8.6 |
| S18 | La fenêtre d'une cellule de feux de /map porte « Voir en imagerie (VIIRS du …) », qui ouvre le panneau sur VIIRS M11-I2-I1 du jour de sa dernière acquisition, au zoom 9, sur ses détections ; aucun lien sans date lisible, aucun sur les conflits | Tests Node ; essai du navigateur (§ 26.4) ; commandes du § 8.6 |
| S17 | Aucun fichier de `Flask/Satellite/` ni de `monitoring/` sur le serveur ; `/api/cache/clear` refuse le visiteur (401) ; aucune adresse `api-connect.eos.com` dans `/api/layers` ; le panneau se charge sans erreur de script, sans outil d'indices | Tests Python ; essai du navigateur (§ 25.4) ; commandes du § 8.6 |
| S16 | Un lien `?layer=…&date=…&lat=…&lon=…&z=…` ouvre la vue qu'il décrit, la couche au zoom du lien (aucun zoom intermédiaire) ; une valeur invalide est ignorée et dite, rien n'est mis à sa place ; le bouton copie le lien de la vue, qui la rouvre ; l'adresse n'est pas réécrite pendant la navigation | Tests Node ; essai du navigateur (§ 24.4) ; commandes du § 8.6 |
| S15 | Sur une couche d'imagerie ou thématique, noms et frontières du PMTiles local au-dessus des tuiles et sous les points, lisibles sur désert, nuages et forêt ; aucun sur une couche de points ; case qui les masque, choix retenu ; rien d'autre de l'archive dessiné | Tests Node ; essai du navigateur (§ 23.4) ; commandes du § 8.6 |
| S14 | La couche FIRMS de 24 h démarre au zoom 3 sur la grille du serveur (aucun appel à FIRMS) et passe aux détections au zoom 7 ; les détections sont rechargées quand la vue sort de l'emprise lue ; couleur et taille de la table commune à /map, puissance non publiée en gris ; aucune substitution en cas d'échec ; curseur d'opacité sans erreur sur les points | Tests Python et Node ; commandes du § 8.6 |
| S33 | Chaque port publie soit une occupation sous un masque validé (`mask_check.validated`), soit `mask_not_validated` avec ses parts et sa raison, soit `no_water_mask` avec sa raison ; aucun `engine_unavailable` sauf requête en échec ; méthode `postes_reels_controles` dans l'indice, l'Oracle et la tension du fret ; aucune requête de mesure pour un port sans masque validé | Tests Python et Node ; commandes du § 8.6 ; ligne de bascule datée (§ 37.14) |
| Phase 1 | Chaque PR a son test vu en échec sur l'ancien code, ses essais sur sources réelles consignés (ce qui marche, ce qui ne marche pas) et sa ligne de méthodologie | Sorties dans les PR |
| Phase 2 | Bascule thermique consignée ; contrôles du § 8.6 passés ; consommation Copernicus mesurée | Archive des observations, sorties des commandes |

---

### 8.6 Commandes de contrôle (lecture seule)

Après le déploiement de S33 et le premier balayage des ports (6 h 30, 14 h 30 ou 22 h 30) : méthode, valeur ou raison
de chaque port, verdict du contrôle de son masque.

```bash
curl -s "https://geopolanalytics.fr/economic/api/macro/quant/ports/overview" | python3 -c "import sys,json; d=json.load(sys.stdin); a=d['activity_index']; print('méthode', a.get('method'), '| indice', a.get('global_index'), a.get('ports_in_index')); [print(c, p.get('occupancy'), p.get('error'), p.get('mask_window_days'), (p.get('mask_check') or {}).get('validated'), (p.get('mask_check') or {}).get('reason') or p.get('reason')) for c,p in sorted(d['ports'].items())]"
```

Attendu : `méthode postes_reels_controles` ; pour chaque port, une occupation avec `120 True`, ou `None
mask_not_validated 120 False` et la raison du contrôle (parts au-delà des seuils, ou « contrôle impossible »), ou `None
no_water_mask` et sa raison. Un port absent de la liste a dépassé le budget du balayage : il est mesuré au suivant.
Sur le serveur, les verdicts gardés et la date du masque que chacun juge :

```bash
for k in $(redis-cli --scan --pattern 'port:watermask_check:*' | sort); do redis-cli get "$k" | python3 -c "import sys,json; d=json.load(sys.stdin); print('$k'.split(':')[-1], d.get('validated'), d.get('T_p'), d.get('T_b'), d.get('T_r'), d.get('E_m'), d.get('reason'), d.get('mask_built_at'))"; done
```

Coût Copernicus de la reconstruction (non mesuré, § 37.15) : relever le compteur d'unités de traitement du tableau de
bord Copernicus avant le déploiement et après le premier balayage.

Q25, après le déploiement de S33 et un premier balayage du nouveau moteur (le dernier relevé de l'historique porte
`postes_reels_controles`), hors des balayages (de :25 à :50 à 06 h, 14 h et 22 h, heure de Paris) : simulation (n'écrit
rien), puis écriture ; le rapport de l'écriture donne le dossier de la copie et l'heure à reporter dans la ligne de
bascule (§ 37.14).

```bash
cd /var/www/geopol && set -a && . ./.env && set +a && .venv/bin/python3 -m Flask.lib.port_mask_marking
```

```bash
cd /var/www/geopol && set -a && . ./.env && set +a && .venv/bin/python3 -m Flask.lib.port_mask_marking --commit
```

Attendu dans la simulation : `latest_method` à `postes_reels_controles` ; `live.targets` égal au nombre de relevés
`postes_reels`, de `live.first` (02/11 ou 03/11) à `live.last` ; `kept_values` ne contient que `AEJEA` ;
`archive.targets_outside_live` à 0 ; `observations.to_delete` et les sujets concernés ; `events_untouched` (détections
gardées). Après l'écriture : `after` tout à 0. En cas de besoin : `... -m Flask.lib.port_mask_marking --restore
<dossier> --commit`.

Après le déploiement de S35 (vue des ports) et un premier balayage du moteur S33 : état du masque et verdict de chaque
port, tels que la vue les lit.

```bash
curl -s "https://geopolanalytics.fr/satellite/api/ports" | python3 -c "import sys,json; d=json.load(sys.stdin); [print(p['code'], p['mask']['state'], p['mask'].get('built_at'), (p['mask'].get('check') or {}).get('validated'), (p['mask'].get('check') or {}).get('reason') or p['mask'].get('reason') or p['mask'].get('check_reason')) for p in d['ports']]"
```

Attendu : `ready` et un verdict pour chaque port dont le masque est construit, ou `absent` et la raison ; aucun
`outdated` après le premier balayage.

Après le déploiement de S37 : composante des ports du LSI (absente avec sa raison tant que six ports dans deux régions
n'ont pas d'écart à leurs passages précédents), et statut de la composante « ports » de l'Oracle.

```bash
redis-cli get economic:logistics_stress:signals | python3 -c "import sys,json; d=json.load(sys.stdin); p=d.get('ports') or {}; print('LSI', d.get('score'), '| ports', d['components'].get('ports_congestion'), p.get('n'), p.get('regions'), p.get('mean_abs_deviation'), p.get('reason'))"
```

```bash
redis-cli get economic:logistics_stress:history | python3 -c "import sys,json; h=json.load(sys.stdin); print([(x.get('date'), (x.get('components') or {}).get('ports_congestion')) for x in h[-10:]])"
```

La première date où `ports_congestion` n'est plus `None` est celle de la bascule (§ 37.19). Dans un navigateur : `/satellite/`, « Vue d'un port », un port validé et un port
non validé, sur Sentinel-2 cloudless et sur NISAR.

Après le déploiement de S1, puis à la réactivation :

```bash
curl -s "https://geopolanalytics.fr/api/omega/timeseries?metric=thermal_total&hours=24" | python3 -c "import sys,json; p=json.load(sys.stdin)['points']; print(len(p), sorted({str(x.get('v')) for x in p}))"
```

```bash
curl -s "https://geopolanalytics.fr/satellite/api/firms/grid" | python3 -c "import sys,json; print(json.load(sys.stdin)['metadata'])"
```

```bash
for s in VIIRS_SNPP_NRT VIIRS_NOAA20_NRT VIIRS_NOAA21_NRT MODIS_NRT; do curl -s "https://geopolanalytics.fr/satellite/api/firms/active?bbox=-180,-90,180,90&days=1&source=$s" | python3 -c "import sys,json; d=json.load(sys.stdin); print('$s', d.get('success'), d.get('count'), d.get('error'))"; done
```

Après S1, la route ne sert que des sources nommées (une source inconnue : HTTP 400, avant toute requête) ; Suomi NPP
y répond `True 0` (une zone sans détection n'est pas un échec ; seule la grille mondiale tient zéro pour un échec).
Sources par défaut (NOAA-20 et NOAA-21), fenêtre et état de chaque satellite :

```bash
curl -s "https://geopolanalytics.fr/satellite/api/firms/active?bbox=-180,-90,180,90&days=1" | python3 -c "import sys,json; d=json.load(sys.stdin); m=d['metadata']; print(d['success'], d['count'], m['window_start'], m['window_end'], m['duplicates_removed'], {k:(v['success'], v['count'], v['error']) for k,v in m['sources'].items()})"
```

```bash
curl -s "https://geopolanalytics.fr/satellite/api/firms/grid" | python3 -c "import sys,json; d=json.load(sys.stdin); m=d.get('metadata') or {}; print(d.get('success'), d.get('error'), m.get('status'), m.get('reason'), m.get('by_satellite'), m.get('window'), m.get('refresh_error'))"
```

Forme réelle d'une réponse FIRMS sans détection (non vérifiée, § 9.3) : en-tête seul attendu ; un corps vide serait lu
comme un échec. Sur le serveur (la clé n'est pas affichée) :

```bash
cd /var/www/geopol && set -a && . ./.env && set +a && curl -s "https://firms.modaps.eosdis.nasa.gov/api/area/csv/$NASA_FIRMS_MAP_KEY/VIIRS_NOAA20_NRT/-150,-10,-149,-9/1" | head -3 | cut -c1-160
```

Q1a, après le déploiement de S1 et le redémarrage des workers : simulation (n'écrit rien), puis écriture.

```bash
cd /var/www/geopol && set -a && . ./.env && set +a && .venv/bin/python3 -m Flask.lib.omega_thermal_marking
```

```bash
cd /var/www/geopol && set -a && . ./.env && set +a && .venv/bin/python3 -m Flask.lib.omega_thermal_marking --commit
```

Après le déploiement de S2 :

```bash
curl -s "https://geopolanalytics.fr/satellite/api/layers" | python3 -c "import sys,json; d=json.load(sys.stdin); L=d['layers']; print(len(L), d['pagination']['total'], 'cartodb:', [k for k,l in L.items() if 'cartodb' in k or 'cartocdn' in str(l.get('url_template'))], 'max_zoom:', [k for k,l in L.items() if 'max_zoom' in l]); [print(k, l.get('min_zoom'), l.get('native_zoom')) for k,l in L.items()]"
```

Attendu : `34 34 cartodb: [] max_zoom: []`, puis chaque couche avec son départ et son natif (`None` pour le natif des
deux fonds locaux et des trois couches FIRMS). 35 couches avant S2 : deux CartoDB retirées, le fond clair ajouté. Un
autre nombre : une couche Copernicus ajoutée hors catalogue par la fusion de `routes.py` (lot 5), à regarder.

Les pages servent les nouvelles versions des scripts (sinon, le navigateur garde l'ancien code) :

```bash
curl -s https://geopolanalytics.fr/satellite/ | grep -o 'satellite.js?v=[0-9]*'; curl -s https://geopolanalytics.fr/map | grep -o 'satellite_intelligence.js?v=[0-9a-z]*'
```

Attendu : `satellite.js?v=9` et `satellite_intelligence.js?v=20261208b`. L'archive du fond local, dont la méthodologie
(§ 1.12) donne la taille (128 GB) et les niveaux (0 à 15) repris du texte précédent, sans nouvelle mesure ; sur le
serveur (lecture seule ; les octets 100 et 101 de l'en-tête PMTiles v3 sont les niveaux minimal et maximal) :

```bash
f=/var/www/geopol/static/data/basemap.pmtiles; ls -lhL "$f" && python3 -c "import sys; b=open(sys.argv[1],'rb').read(127); print(b[:7], 'version', b[7], 'zoom', b[100], '-', b[101])" "$f"
```

Si le fichier n'est pas à cet endroit, nginx le sert d'ailleurs : `grep -rn basemap /etc/nginx/` donne le chemin.

La source européenne (phase 1) se contrôle hors du site :

```bash
curl -s "https://view.eumetsat.int/geoserver/wfs?service=WFS&version=2.0.0&request=GetFeature&typeNames=copernicus:sentinel3b_slstr_level2_frp&outputFormat=application/json&count=20000&CQL_FILTER=time%20AFTER%20$(date -u -d '-24 hours' +%Y-%m-%dT%H:%M:%SZ)" | python3 -c "import sys,json; print(len(json.load(sys.stdin)['features']))"
```

Après le déploiement de S4, le lendemain (balayages à 06:30, 14:30 et 22:30 UTC) :

```bash
curl -s "https://geopolanalytics.fr/economic/api/macro/quant/ports/overview" | python3 -c "import sys,json; d=json.load(sys.stdin); a=d['activity_index']; print('indice', a.get('global_index'), a.get('ports_in_index')); [print(c, p.get('occupancy'), p.get('acquired_at'), p.get('error'), '| cycle', (p.get('last_cycle') or {}).get('occupancy'), (p.get('last_cycle') or {}).get('acquired_at'), (p.get('last_cycle') or {}).get('error')) for c,p in sorted(d['ports'].items())]"
```

Attendu : `last_cycle` seulement sur les ports à `no_acquisition` (Shanghai, Ningbo, Singapour ou Durban les semaines
sans passage, d'après le § 7.4 ; un autre port peut s'y ajouter), le plus souvent avec un passage de 7 à 13 jours avant
le balayage ; pour eux, `occupancy` reste `None` et l'indice ne les compte pas. Un `last_cycle` sur un port qui a une
valeur sur 7 jours, ou un port à `no_acquisition` sans `last_cycle`, est un défaut.

Après le déploiement de S3 (lecture seule ; aucun essai de coupure sur le site : sur l'ancien code, un clic d'un inscrit
coupait Copernicus pour tous) :

```bash
grep -n -B1 "def api_advanced_enable\|def api_advanced_disable" /var/www/geopol/Flask/modules/satellite/routes.py; curl -s https://geopolanalytics.fr/satellite/ | grep -o 'satellite.js?v=[0-9]*'; curl -s https://geopolanalytics.fr/satellite/api/advanced/status
```

Attendu : `@superadmin_required` au-dessus des deux fonctions, `satellite.js?v=10`, et `"enabled": true` si les
identifiants du serveur sont dans le `.env`. La validation des requêtes du panneau (`schemas.py`) demande `jsonschema`,
déclaré dans `requirements.txt` ; sans lui, `/advanced/enable` répond 500, même au superadmin (§ 12.2) :

```bash
cd /var/www/geopol && .venv/bin/python3 -c "import jsonschema; print('jsonschema présent')"
```

Si le service tourne sur un autre environnement que `.venv`, la même commande avec son `python3`.

Après le déploiement de S5 (lecture seule ; chaque appel fait au plus une requête légère à GIBS, puis 10 minutes de
cache par worker) :

```bash
for l in gibs_viirs_n21_truecolor gibs_aqua_ndvi gibs_goes_east_firetemp gibs_viirs_nightlights gibs_viirs_n21_i5_night; do curl -s "https://geopolanalytics.fr/satellite/api/layer-url/$l" | python3 -c "import sys,json; d=json.load(sys.stdin); print('$l', d.get('success'), d.get('date'), d.get('time'), d.get('served_check'), d.get('stale_series'), d.get('error'))"; done
```

Attendu : `True` partout ; VIIRS NOAA-21 et I5 datés de la veille ou du jour, `verified`, `stale_series` faux ; NDVI
Aqua daté du dernier composite (09/11/2026 le 08/12, ou un suivant) ; GOES avec une heure UTC de moins de 3 heures ;
Black Marble `2016-01-01`. Un `unverified` dit que le serveur n'a pas joint GIBS (raison dans `unverified_reason`).

```bash
curl -s -o /dev/null -w "%{http_code}\n" "https://geopolanalytics.fr/satellite/api/layer-url/gibs_viirs_n21_truecolor?date=2022-06-01"; curl -s "https://geopolanalytics.fr/satellite/api/layer-url/gibs_viirs_n21_truecolor?date=2022-06-01" | python3 -m json.tool
```

Attendu : `404`, `error_code` `no_data_for_date` et un message « Aucune image GIBS pour le 01/06/2022 (dernière date
servie : … ») : NOAA-21 n'observe que depuis la fin de 2022. Puis, sur le panneau : la couche « VIIRS NOAA-21 True
Color » au 01/06/2022 ne laisse aucune image affichée et le dit ; `satellite.js?v=11` dans la page.

Après le déploiement de S6 et un balayage des ports (lecture seule) :

```bash
curl -s https://geopolanalytics.fr/economic/api/macro/quant/ports/overview | python3 -c "import sys,json; d=json.load(sys.stdin); print(json.dumps(d.get('ais_summary'), ensure_ascii=False)); [print(c, (p.get('ais') or {}).get('status'), (p.get('ais') or {}).get('reason'), p.get('estimate'), p.get('estimate_reason'), p.get('variation'), p.get('variation_reason')) for c,p in (d.get('ports') or {}).items()]"
```

Attendu : `ais_summary` avec ses ports comptés et manquants (raison `no_positions` pour les ports sans réception), ses
parts et `representative` ; `estimate` et `variation` à `None` avec `too_few_passes` les premiers jours (§ 14.2) ;
`quant-lab.js?v=20261208b` dans la page du Quant-Lab.

Après le déploiement de S7 et un cycle DS_Agent (lecture seule) :

```bash
curl -s https://geopolanalytics.fr/api/omega/situation | python3 -c "import sys,json; r=(json.load(sys.stdin).get('ds_agent_report') or {}); print(sorted(r)); print(str(r.get('report'))[:600])"
```

Attendu : un brief qui dit l'analyse croisée « non évaluée » ou « aucune corrélation parmi les critères évaluables »,
avec les indicateurs manquants (§ 15.4).

Après le déploiement de S8 (lecture seule) :

```bash
curl -s https://geopolanalytics.fr/satellite/api/eumetview/health | python3 -m json.tool
```

```bash
curl -s "https://geopolanalytics.fr/satellite/api/eumetview/frp?product=slstr&bbox=10,-20,40,10" | python3 -c "import sys,json; d=json.load(sys.stdin); m=d.get('metadata') or {}; print(d.get('success'), d.get('count'), m.get('window_start'), m.get('attribution')); [print(k, v.get('success'), v.get('count'), v.get('latest_observation'), v.get('error')) for k,v in (m.get('satellites') or {}).items()]"
```

```bash
curl -s "https://geopolanalytics.fr/satellite/api/eumetview/frp?product=mtg&bbox=150,-10,170,10" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('success'), (d.get('metadata') or {}).get('outside_disk'), d.get('error'))"
```

Attendu : trois couches en succès dans la santé, avec l'âge de leur dernière observation (de l'ordre de 1 h 30 à 3 h 30
pour SLSTR, 20 min pour MTG, relevés du 08/12) ; pour l'Afrique centrale, S3A et S3B en succès avec leur nombre (1 505
détections en 24 h le 08/12) ; pour le Pacifique, `False True` et la raison « hors du disque ». Une erreur réseau dans
la santé dirait que le serveur n'atteint pas `view.eumetsat.int` (non vérifié, § 16.4). `satellite.js?v=12` dans la page
du panneau.

Après le déploiement de S9 :

```bash
curl -s https://geopolanalytics.fr/satellite/api/sources/health | python3 -m json.tool
```

Attendu : quatre sources, chacune avec `state` et, hors `ok`, sa raison. Pour FIRMS, un satellite par entrée (NOAA-20,
NOAA-21), avec son compte et sa dernière acquisition, ou `success: false` sans compte ; tant que la nouvelle clé n'est
pas inscrite, `failed` avec « clé NASA FIRMS absente du serveur » ou l'échec du dernier calcul. Pour Copernicus, `ok`
avec l'âge du jeton, ou la raison ; aucun champ `token`. La première réponse peut prendre quelques secondes (sondes
EUMETView et GIBS), les suivantes sortent du cache de 5 min. `satellite.js?v=13` dans la page du panneau.

Après le déploiement de S10, une fois la clé FIRMS inscrite et une grille recalculée (30 min au plus) :

```bash
curl -s https://geopolanalytics.fr/satellite/api/sources/health | python3 -c "import sys,json; print(json.dumps(json.load(sys.stdin)['sources']['firms'].get('cross_check'), ensure_ascii=False, indent=1))"
```

Attendu : `success: true`, les deux parts avec leurs comptes et leurs fenêtres (le 08/12 vers 21 h UTC : 93,5 % et
65,0 %, § 18.2) ; sinon la raison (« grille calculée avant le contrôle croisé », SLSTR en échec, `EUMETView :
<exception>` si le worker Celery n'atteint pas `view.eumetsat.int`). Le journal du worker donne la même mesure à chaque
grille : `grep "contrôle croisé" ` sur le journal de Celery. `satellite.js?v=14` dans la page du panneau.

Après le déploiement de S11 :

```bash
curl -s https://geopolanalytics.fr/satellite/api/layer-url/esa_worldcover | python3 -m json.tool
```

Attendu : `success: true`, `type: "xyz"`, une adresse `https://planetarycomputer.microsoft.com/api/data/v1/mosaic/…`,
`min_zoom` et `source_min_zoom` à 6, `vintage` 2021 ; sinon **503** et « non disponible : raison » (par exemple
« source injoignable » si le serveur n'atteint pas `planetarycomputer.microsoft.com`). La première réponse prend une à
deux secondes, les suivantes sortent du cache de 6 h.

```bash
curl -s -o /dev/null -w "%{http_code}\n" -X POST -H "Content-Type: application/json" -d '{"layer_id":"gibs_viirs_n20_ndvi","bounds":"2,48,3,49","zoom":8}' https://geopolanalytics.fr/satellite/api/indices/ndvi
```

Attendu : `503`, jamais `200` (la route ne demande pas de connexion). `/satellite/api/sources/health` donne
cinq sources, dont `worldcover`. `satellite.js?v=15` dans la page du panneau ; dans un navigateur, au zoom 6 ou plus,
la couche WorldCover affiche « carte de 2021, source vérifiée ».

Après le déploiement de S12 :

```bash
curl -s "https://geopolanalytics.fr/satellite/api/layer-url/gibs_viirs_n21_truecolor?date=2022-06-01" | python3 -m json.tool
```

Attendu : 404, `no_data_for_date`, « Aucune image GIBS pour le 01/06/2022 : la série commence le 10/02/2023 »,
`first_date` à `2023-02-10` ; si GIBS n'a pas répondu, `first_date` vide et `first_date_reason` donné. La clé
`sat:gibs:domain:VIIRS_NOAA21_CorrectedReflectance_TrueColor:GoogleMapsCompatible_Level9` est alors dans Redis, avec
`read_at` (`redis-cli get` sur le serveur). `satellite.js?v=16` dans la page du panneau ; dans un navigateur, le
sélecteur de dates d'une couche NOAA-21 ne propose rien avant le 10/02/2023.

Après le déploiement de S13 (les trois premières commandes ne coûtent rien au quota) :

```bash
curl -s -o /dev/null -w "%{http_code}\n" https://geopolanalytics.fr/satellite/api/advanced/token
```

```bash
curl -s "https://geopolanalytics.fr/satellite/api/layers?limit=200" | grep -c "ogc/wms"
```

```bash
curl -s https://geopolanalytics.fr/satellite/api/advanced/quota | python3 -m json.tool
```

Attendu : `404`, puis `0`, puis `visitor`, `day` et `month` (utilisées, limite, restantes ; part du jour = reste du
mois divisé par les jours restants) ; **503** et « non disponible : compteur de quota (Redis) injoignable » si Redis ne
répond pas. La commande suivante demande **une** tuile à Copernicus (une requête du quota du compte, une seule fois :
la tuile est ensuite gardée 24 h) ; zoom 10 de la carte, au-dessus de Paris :

```bash
for i in 1 2; do curl -s -o /dev/null -D - "https://geopolanalytics.fr/satellite/api/copernicus/tile/copernicus_s2_truecolor/9/259/176?from=$(date -u -d '-30 days' +%F)&to=$(date -u +%F)&maxcc=30" | grep -iE "^HTTP|^content-type|^cache-control|^x-tile-cache"; done
```

Une tuile sans période est refusée depuis S22 (`400`, `invalid_period`) : la commande porte la période des 30 derniers
jours (relevé de l'auteur du 11/12/2026 : la version sans période rendait `400`, § 37.23).

Attendu : `200`, `image/png`, `public, max-age=3600`, `X-Tile-Cache: miss` puis `hit`. Un refus est un JSON avec sa
raison (`curl -s` sans `-o` pour la lire) : « Copernicus a répondu 401 » signalerait que le service WMS de l'instance
refuse le jeton en en-tête, la forme que le catalogue (vérification au démarrage) et le balayage des ports emploient
déjà. Au démarrage, les journaux de gunicorn doivent porter « Copernicus: OAuth2 + WMS GetMap réussi ». Ensuite :

```bash
curl -s https://geopolanalytics.fr/satellite/api/sources/health | python3 -c "import sys,json; print(json.load(sys.stdin)['sources']['copernicus'])"
```

Attendu : `last_tile` avec `success: True` et son âge. Sur le serveur, dans le dossier du dépôt,
`ls cache/copernicus_tiles/copernicus_s2_truecolor/9/259/` montre `176.png` : sinon, le dossier n'est pas accessible en
écriture à l'utilisateur de gunicorn, et chaque vue coûte des tuiles (message « Cache de tuiles non écrit » dans les
journaux). `satellite.js?v=17` dans la page du panneau ; dans un navigateur, la console n'affiche plus de refus de GSAP
ni de Chart.js, et le badge Copernicus donne « n/120 tuiles/h · site aujourd'hui n/m ».

Après le déploiement de S14 :

```bash
curl -s "https://geopolanalytics.fr/satellite/api/layers?limit=200" | python3 -c "import sys,json; l=json.load(sys.stdin)['layers']['nasa_firms_viirs']; print(l['min_zoom'], l.get('firms_grid'), l.get('firms_points_min_zoom'))"
```

Attendu : `3 True 7`. Dans la page du panneau (code source), `js/firms_style.js` avant `js/satellite.js?v=18`. Dans un
navigateur, « NASA FIRMS VIIRS Active Fires » : zoom 3, cellules de la grille et légende en bas à gauche, message
« … cellules de 0,5° (… détections, dont … de confiance faible écartées) » ; au zoom 7, détections une à une (onglet
Réseau : `/firms/active?bbox=…`) ; un déplacement au-delà de la vue élargie fait une nouvelle demande, un petit
déplacement aucune ; le curseur d'opacité change les points sans erreur dans la console.

Après le déploiement de S15 : dans la page du panneau (code source), `js/satellite.js?v=19` et la case `labelsToggle`.
Dans un navigateur, « VIIRS Corrected Reflectance True Color » puis un zoom 7 sur le delta du Nil : noms des villes
(Alexandria, Cairo…) et frontière Égypte–Israël au-dessus de l'imagerie ; la case « Noms et frontières sur l'imagerie »
décochée, ils disparaissent, et le restent après un rechargement de la page ; une couche FIRMS : aucun calque de noms
en double (les noms sont ceux du fond).

Après le déploiement de S16 : `js/satellite.js?v=20` dans la page du panneau. Dans un navigateur,
`https://geopolanalytics.fr/satellite/?layer=gibs_viirs_truecolor&date=2026-12-01&lat=30.6&lon=31.2&z=7` : VIIRS du
1er décembre sur le delta du Nil au zoom 7 (onglet Réseau : `/layer-url/gibs_viirs_truecolor?date=2026-12-01`) ; un
déplacement, puis « Copier le lien de la vue » : le lien collé dans un nouvel onglet rouvre la vue déplacée ;
`…/satellite/?layer=couche_disparue&lat=95&lon=2&z=7` : vue par défaut et message « Lien : … ».

Avant comme après le déploiement de S17, sur le serveur : la clé EOS est-elle dans le `.env` ? La commande compte la
ligne, sans montrer la valeur (§ 25.2, 1) :

```bash
grep -c '^EOS_API_KEY=.' /var/www/geopol/.env
```

`0` : pas de clé, rien n'a fui. `1` : la clé a été livrée par `/api/layers` ; la renouveler chez EOS une fois S17
déployée, puis remplacer la ligne du `.env`.

Après le déploiement de S17 :

```bash
ls -d /var/www/geopol/Flask/Satellite /var/www/geopol/Flask/modules/satellite/monitoring 2>&1 | cut -c1-120; curl -s https://geopolanalytics.fr/satellite/ | grep -o 'satellite.js?v=[0-9]*'; curl -s -o /dev/null -w "%{http_code}\n" -X POST https://geopolanalytics.fr/satellite/api/cache/clear; curl -s "https://geopolanalytics.fr/satellite/api/layers?limit=200" | grep -c "api-connect.eos.com"
```

Attendu : deux « No such file or directory » (un dossier qui reste, avec seulement des `__pycache__`, se supprime à la
main), `satellite.js?v=21`, `401`, `0`. Dans un navigateur, le panneau sans panneau « Indices Marché » et la console
sans erreur de `satellite.js`.

Après le déploiement de S18 : `satellite_intelligence.js?v=20261209b` dans la page de /map. Dans un navigateur, /map,
« Feux actifs » cochés, une cellule ouverte : lien « Voir en imagerie (VIIRS du AAAA-MM-JJ) », à la date de sa
dernière acquisition ; suivi, il ouvre dans un nouvel onglet le panneau sur VIIRS NOAA-21 fausses couleurs de ce jour,
au zoom 9 sur la cellule (onglet Réseau : `/layer-url/gibs_viirs_n21_m11i2i1?date=…`). Une image du jour pas encore
servie par GIBS donne le message habituel du panneau (« aucune image… »).

```bash
curl -s https://geopolanalytics.fr/map | grep -o 'satellite_intelligence.js?v=[0-9a-z]*'
```

Après le déploiement de S19, une figure d'Ormuz pour le 08/12, construite par le code du serveur (trois requêtes à GIBS,
aucune à Copernicus) :

```bash
cd /var/www/geopol && .venv/bin/python3 -c "import re, Flask.services.chart_generator as cg; h = cg.generate_satellite_block('hormuz', date='2026-12-08'); print(re.findall(r'<figcaption>(.*?)</figcaption>', h)); print(re.search(r'gp-fig-note\">(.*?)</p>', h).group(1))"
```

Attendu (relevé du 09/12) : deux légendes datées du 2026-12-08, et une note qui finit par « Indisponible : VIIRS —
lumières nocturnes (aucune image sur cette zone ce jour-là) ». GIBS peut compléter un jour plus tard : trois légendes
et aucune absence sont alors justes aussi. Dans le prochain rapport géopolitique qui cite un lieu de la table, chaque
image porte sa date.

Après le déploiement de S20 :

```bash
curl -s https://geopolanalytics.fr/satellite/ | grep -o 'satellite.js?v=[0-9]*\|id="vintageControlBar"'; curl -s "https://geopolanalytics.fr/satellite/api/layers?limit=200" | python3 -c "import json,sys; l=json.load(sys.stdin)['layers']['s2cloudless']; print(l['name'], l['vintage'], [v['year'] for v in l['vintages']])"
```

Attendu : `satellite.js?v=22`, `id="vintageControlBar"`, puis « Sentinel-2 cloudless (EOX), mosaïque annuelle 2025 »
et les années de 2025 à 2016. Dans un navigateur :
`/satellite/?layer=s2cloudless&year=2019&lat=11.10&lon=35.15&z=11`, barre « Millésime 2019 » ; choisir 2024 : la
retenue du barrage apparaît, l'attribution dit « EOxCloudless 2024 ».

Après le déploiement de S30, une heure après le redémarrage du worker AIS : relevés gardés dans l'historique et heure
du dernier.

```bash
redis-cli ZCARD ais:port_counts:history && redis-cli ZRANGE ais:port_counts:history -1 -1 | cut -c1-120
```

Attendu : environ 6 relevés par heure, et un dernier relevé (`timestamp`) de moins de 10 minutes ; `0` et rien
d'autre si AISStream ne reçoit rien.

Après le déploiement de S29 (lit GIBS, aucun quota) :

```bash
for d in 2026-12-03 2026-12-05; do curl -s "https://geopolanalytics.fr/satellite/api/layer-url/gibs_nisar_gcov?date=$d" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('success'), d.get('date'), d.get('error'), d.get('latest_date'), d.get('served_check'))"; done
```

Attendu : `True 2026-12-03 None …` puis `False None no_data_for_date …` (pas d'image le 05/12). Dans un navigateur :
`/satellite/?layer=gibs_nisar_gcov&date=2026-12-03&lat=30.630&lon=122.070&z=12` montre le terminal de Yangshan et son
mouillage.

Après le déploiement de S28 et un passage de la grille FIRMS (30 min au plus ; clé FIRMS inscrite) : dernière valeur
de la série, sa provenance et, si elle manque, sa raison ; puis les derniers points.

```bash
curl -s "https://geopolanalytics.fr/api/omega/history" | python3 -c "import sys,json; s=json.load(sys.stdin)['runs'][-1]['snapshot']; print(s.get('_collected_at'), s.get('thermal_world_24h'), s.get('_unavailable',{}).get('thermal_world_24h')); print(json.dumps(s.get('_thermal'), ensure_ascii=False, indent=1))"
```

```bash
curl -s "https://geopolanalytics.fr/api/omega/timeseries?metric=thermal_world_24h&hours=24" | python3 -c "import sys,json; p=json.load(sys.stdin)['points']; print(len(p), [x.get('v') for x in p[-8:]])"
```

Attendu : une valeur de l'ordre de 90 000 (92 212 détections retenues sur les 24 h finissant le 09/12 à 17:12 UTC,
essai de S28 sur les fichiers publics, § 36.4), `by_satellite` avec NOAA-20 et NOAA-21, un âge de grille de moins de
40 min, `cross_check_slstr` avec ses deux parts ; ou `None` et la raison. Le premier relevé date le départ effectif de
la série, à reporter dans la ligne de bascule (§ 36.3). `thermal_total` n'a plus de nouveau point :

```bash
curl -s "https://geopolanalytics.fr/api/omega/timeseries?metric=thermal_total&hours=2" | python3 -c "import sys,json; print(len(json.load(sys.stdin)['points']))"
```

Après le déploiement de S26, dans un navigateur : choisir l'anglais (drapeau), ouvrir
`/satellite/?layer=gibs_viirs_n21_i5_night&date=2026-12-07&lat=30.05&lon=31.25&z=9&days=12` : messages « 49 layers
available », « … — image of 07/12/2026 … », « Link: period "12" invalid … », badges « Thematic » et la plage de zoom en
anglais ; un clic au Caire : « 280.3 to 281 K (7.15 to 7.85 °C) ».

Après le déploiement de S25 :

```bash
curl -s "https://geopolanalytics.fr/satellite/api/layers?limit=200" | python3 -c "import json,sys; l=json.load(sys.stdin)['layers']; print(sum(1 for v in l.values() if v.get('i18n')), 'couches traduites sur', len(l)); print(l['gibs_hls_s30']['i18n']['en']['name'])"; sudo journalctl -u geopol --since today | grep -c "Traductions périmées"
```

Attendu : « 49 couches traduites sur 49 », « HLS Sentinel-2 natural colour (30 m) », et `0` (aucune traduction
périmée). Le nom du service systemd est à adapter. Dans un navigateur, choisir une autre langue par le drapeau : les
cartes des couches changent de langue.

Après le déploiement de S24 (lit GIBS, aucun quota) :

```bash
for q in "gibs_ghrsst_sst&lat=36&lon=15" "gibs_viirs_n20_ndvi&lat=31.6&lon=31" "gibs_viirs_n20_dnb&lat=30&lon=31"; do curl -s "https://geopolanalytics.fr/satellite/api/gibs/value?layer=$q" | python3 -c "import json,sys; d=json.load(sys.stdin); print(d.get('state') or d.get('error_code'), d.get('reading', {}).get('label'), d.get('date'), d.get('pixel_m'))"; done
```

Attendu : `value` et un intervalle de degrés Celsius au large de la Sicile ; `transparent` pour le NDVI en mer ;
`not_readable` pour la bande jour/nuit. Dans un navigateur, un clic sur la carte d'une couche lisible ouvre la valeur
du point.

Après le déploiement de S23, dans un navigateur : `/satellite/?layer=s2cloudless&lat=11.10&lon=35.15&z=11`, « Mode
Comparaison », millésimes 2019 et 2024, « Mettre à jour » : la retenue du barrage de la Renaissance est vide à gauche
(« A — mosaïque 2019 ») et pleine à droite (« B — mosaïque 2024 ») ; la poignée fait glisser le rideau ; la barre du
millésime revient à la sortie.

Après le déploiement de S22 (aucun des deux appels ne coûte de tuile Copernicus : le premier est refusé avant, le second lit le catalogue public) :

```bash
curl -s -o /dev/null -w "sans période : %{http_code}\n" https://geopolanalytics.fr/satellite/api/copernicus/tile/copernicus_s2_truecolor/9/336/215; curl -s "https://geopolanalytics.fr/satellite/api/copernicus/acquisitions?bbox=55.9,26.6,56.6,27.3&from=$(date -u -d '-29 days' +%F)&to=$(date -u +%F)&maxcc=10" | python3 -c "import json,sys; d=json.load(sys.stdin); print(d.get('success'), d.get('products'), [(a['datetime'], a['platform']) for a in d.get('acquisitions', [])][:5], d.get('error'))"
```

Attendu : `sans période : 400` (503 si Copernicus n'est pas configuré sur le serveur), puis `True`, un nombre de produits et les passages de Sentinel-2 au-dessus de Bandar
Abbas, du plus récent au plus ancien. Dans un navigateur, en mode avancé :
`/satellite/?layer=copernicus_s2_truecolor&maxcc=10&lat=27.15&lon=56.25&z=10` montre la barre « Jusqu'au … Période
30 j … Nuages ≤ 10 % » et les dates ; un clic sur une date n'affiche que ce jour, et le lien de la vue porte
`date=…&days=1&maxcc=10`.

Après le déploiement de S21 :

```bash
for l in gibs_viirs_flood_3day gibs_opera_dist_alert gibs_hls_s30 gibs_hls_l30 gibs_imerg_precipitation gibs_omps_n20_so2_pbl gibs_gpw_population_2020; do curl -s "https://geopolanalytics.fr/satellite/api/layer-url/$l" | python3 -c "import json,sys; d=json.load(sys.stdin); print('$l', d.get('success'), d.get('date'), d.get('served_check'), d.get('latest_date'), d.get('vintage_label'), d.get('error'))"; done
```

Attendu : `True` et une date de moins de six jours pour les six couches datées (`verified`) ; pour GPW, `True None
verified None estimation pour 2020 …`. Dans un navigateur :
`/satellite/?layer=gibs_hls_s30&date=2026-12-07&lat=-10.00&lon=-63.00&z=8` montre une fauchée en Rondônia, et
l'attribution « … contient des données Copernicus Sentinel modifiées ». Une date plus récente se lit dans le premier
résultat ; une zone vide à une date est une zone non acquise ce jour-là.

---

### 8.7 Journal

| Date | Étape | Référence |
|---|---|---|
| 07/12/2026 | Audit du module (constats, propositions, annexe des zooms) | `408dbee` |
| 07/12/2026 | Plan validé par l'auteur, avec la demande de substituts thermiques | — |
| 07/12/2026 | Complément de l'audit (§ 7) : substituts thermiques essayés, ports sans données thermiques, manque radar et AIS ; feuille de route | `7d6f3e8` |
| 08/12/2026 | Décisions de l'auteur : Q1a oui, points OMEGA depuis le 02/11 marqués absents ; Q10 option A. Clés EUMETSAT récupérées par l'auteur, inscrites par lui dans le `.env` du serveur | `ddcb9ce` |
| 08/12/2026 | Compte EUMETSAT créé par l'auteur. Vérifications (§ 7.4, 7.5) : cycle radar de 12 jours contre une fenêtre de 7 ; emprises AIS chinoises déjà présentes, source muette ; couches VIIRS (aucune thermique au catalogue, I5 servies sans compte) ; licences EUMETSAT, LSA SAF, Copernicus, Nightfire ; PR S4 ajoutée | `6802b97` |
| 08/12/2026 | PR S1 (vérité thermique) écrite : 0.1, 0.2 a, 0.3, script Q1a, méthodologie ; constats en chemin, dont une fuite possible de la clé FIRMS (§ 9) | `7b35bf3` |
| 08/12/2026 | PR S2 (fonds et zooms) écrite : 1.1 à 1.6, méthodologie ; écarts à l'annexe A et constats en chemin (§ 10) | `336ead2` |
| 08/12/2026 | PR S4 (ports) écrite : dernier passage du cycle radar publié à part (`last_cycle`), affiché au Quant-Lab, méthodologie ; option A obtenue par construction ; constats en chemin (§ 11) | `796fbd8` |
| 08/12/2026 | PR S3 (identifiants Copernicus) écrite : `/advanced/enable` et `/advanced/disable` réservés au superadmin, bouton sans coupure ; `jsonschema` ajouté aux dépendances de la CI ; constats en chemin (§ 12) | `7257a15` |
| 08/12/2026 | Décisions de l'auteur du soir : Q4, Q5, Q6, Q7, Q9 et Q11 tranchées ; PR globale à la fin des travaux ; phase 1 avancée tant que le site est en ligne ; précisions sur l'AIS et les ports « proxy » (§ 8.4) | `00e4636` |
| 08/12/2026 | S5 (couches) écrite : 0.5 et B5, partie de 0.4, Q4 ; couches GIBS vivantes essayées sur tuiles réelles, date servie lue et affichée, images vides écartées des rapports ; constats en chemin (§ 13) | `0f76214` |
| 08/12/2026 | S6 (ports) écrite : comptes AIS par port sans zéro fabriqué, total qui dit ses ports et sa représentativité, estimation et écart par les passages du port lui-même, « proxy » de Khalifa retiré ; constats en chemin (§ 14) | `c1ed9a7` |
| 08/12/2026 | S7 (Q11, DS_Agent) écrite : critères sans mesure inconnus, totaux mondiaux jamais attribués à un sujet, brief qui dit ce que l'analyse croisée a pu évaluer, valeur SDR non fabriquée ; le brief n'atteint pas le Trade-Bot (Q12) ; constats en chemin (§ 15) | `1d2ffdf` |
| 08/12/2026 | Suite Python complète sur l'arbre S5 + S6 + S7 : 4 917 réussis, 1 échec préexistant (horloge du Trade-Bot) | `8766fac` |
| 08/12/2026 | S8 (0.9, EUMETView) écrite : points chauds Sentinel-3 SLSTR et MTG dans le panneau, sans clé, à part de FIRMS ; heure d'observation vérifiée par l'angle solaire ; santé par couche ; constats en chemin (§ 16) | `9e29cec` |
| 08/12/2026 | S9 (0.6) écrite : santé mesurée des sources du panneau (FIRMS par satellite, EUMETView, GIBS, Copernicus), dernière acquisition FIRMS sur toutes les détections, trace du renouvellement du jeton Copernicus ; constats en chemin (§ 17) | `a4c8789` |
| 08/12/2026 | S10 (fin de 0.6) écrite : contrôle croisé FIRMS / Sentinel-3 SLSTR à chaque grille, sans seuil de verdict, montré avec la santé de FIRMS ; essai sur données réelles ; constats en chemin (§ 18) | `50cba85` |
| 08/12/2026 | Suite Python complète sur l'arbre de S8 : 4 945 réussis, 1 échec préexistant (horloge du Trade-Bot) (§ 16.4) | `afc9eba` |
| 08/12/2026 | S11 (0.7, 0.8) écrite : ESA WorldCover sur le Microsoft Planetary Computer, adresse vérifiée par une tuile témoin, plancher du zoom 6 ; proxy WMS sans texte d'exception ; indices « non disponible » ; constats en chemin (§ 19) | `64dd437` |
| 08/12/2026 | S12 (reste de 0.4) écrite : début de chaque série GIBS lu dans son domaine temporel une fois par jour, partagé entre les workers ; sélecteurs de dates bornés ; borne inventée de 2012 retirée ; constats en chemin (§ 20) | `8f91750` |
| 08/12/2026 | S13 (2.1, 2.2, 2.4) écrite : tuiles Copernicus servies par le serveur, jeton et adresse d'instance gardés, cache disque de 24 h, quota en tuiles demandées (visiteur, jour, mois), limite de débit et cache navigateur des tuiles, CSP alignée ; questions Q13 et Q14 ; constats en chemin (§ 21) | `0d476ea` |
| 09/12/2026 | S14 (3.6) écrite : feux FIRMS du panneau sur la grille du serveur aux petits zooms (départ au zoom 3), détections rechargées au déplacement, table de puissances commune à /map et à EUMETView, légende ; curseur d'opacité réparé sur les points ; constats en chemin (§ 22) | `68db784` |
| 09/12/2026 | S14, suite : essai dans un navigateur sur la page réelle avec les fichiers publics FIRMS ; plafond de la grille dit sur /map et dans le panneau (§ 22.2, 4) | `ef33060` |
| 09/12/2026 | Suite Python complète sur l'arbre de S13 : 5 054 réussis, 1 échec préexistant (horloge du Trade-Bot) (§ 21.4) | `6391094` |
| 09/12/2026 | S15 (3.4) écrite : noms et frontières du PMTiles local au-dessus de l'imagerie, règles lisibles sur l'imagerie, case qui les masque ; essai dans un navigateur sur la page réelle ; constats en chemin (§ 23) | `cf3eab5` |
| 09/12/2026 | S16 (3.7) écrite : permaliens lus et vérifiés à l'ouverture, couche au zoom du lien, bouton qui copie le lien de la vue ; adresse non réécrite pendant la navigation (Q15) ; essai dans un navigateur sur la page réelle ; constats en chemin (§ 24) | `8c645c4` |
| 09/12/2026 | S17 (lot 5) écrite : `Flask/Satellite/`, `monitoring/`, code mort de l'interface et spécification OpenAPI retirés ; `/api/cache/clear` vide les détections YOLO et le dit ; clé EOS retirée des réponses publiques (constat en chemin, Q16) ; carte du système régénérée (§ 25) | `c8b5a5a`, carte `558798c` |
| 09/12/2026 | S18 (4.1) écrite : « Voir en imagerie » sur les cellules de feux de /map (VIIRS M11-I2-I1 du jour de la dernière acquisition, zoom 9) ; pas de lien sur les conflits, lieux souvent au centre du pays ; essai dans un navigateur sur les pages réelles (§ 26) | `2069333` |
| 09/12/2026 | S19 (4.2) écrite : figures satellite des rapports datées, produit sans image nommé avec sa raison, lieu sans image gardé avec un avis ; Sentinel-2 SWIR, jamais affiché (jeton jamais trouvé), retiré (Q17) ; essai sur GIBS (§ 27) | `f44129d` |
| 09/12/2026 | Suite Python complète sur l'arbre de S17 : 5 064 réussis, 1 échec préexistant (horloge du Trade-Bot) (§ 25.4) | `455c8b9` |
| 09/12/2026 | S20 (3.3) écrite : millésimes Sentinel-2 cloudless 2016 à 2025, année dite, licence et attribution par millésime, `year` dans les liens ; essai dans un navigateur sur la page réelle (§ 28) | `455c8b9` |
| 09/12/2026 | S21 (3.5) écrite : sept couches GIBS essayées puis ajoutées ; GPW daté de son millésime, jamais du temps fictif 2899 ; attribution du fournisseur sur chaque couche GIBS (constat en chemin) ; essai dans un navigateur sur la page réelle (§ 29) | `d3159ba` |
| 09/12/2026 | S22 (3.1) écrite : tuiles Copernicus datées (période, plafond de nuages, plus récente au-dessus), tuile sans période refusée ; dates d'acquisition de la vue lues sur le catalogue STAC public ; essai dans un navigateur sur la page réelle, tuiles doublures (§ 30) | `1c910e6` |
| 09/12/2026 | S23 (3.2) écrite : rideau de comparaison (deux dates GIBS, deux périodes Copernicus, deux millésimes), chaque côté daté, couche active retirée le temps de la comparaison ; essai dans un navigateur sur la page réelle (§ 31) | `7b85b9a` |
| 09/12/2026 | S24 (3.8) écrite : lecture des couches GIBS par leurs tables de couleurs officielles, 17 couches essayées (100 % des pixels opaques dans la table), valeur d'un point au clic en intervalle ; Q18 ouverte (rapports, indicateurs) ; essai dans un navigateur sur la page réelle (§ 32) | `83d5fa9` |
| 09/12/2026 | S25 (3.9) écrite : noms et descriptions des 49 couches en quatre langues, servis seulement s'ils rendent le français actuel ; version des dictionnaires du site relevée (constat en chemin) ; essai dans un navigateur sur la page réelle (§ 33) | `4ee01d6` |
| 09/12/2026 | S26 (3.10) écrite : textes propres au panneau dans les cinq langues (238 clés), français du code gardé comme source par un test ; appel de traduction du gabarit réparé (constat en chemin) ; essai dans un navigateur sur la page réelle (§ 34) | `c9ce052` |
| 09/12/2026 | S27 (4.3) : protocole des lumières nocturnes écrit avant tout calcul (`protocols/night_lights.md`), aucune radiance lue ; Q19 posée (§ 35) | `4c917fe` |
| 09/12/2026 | Q1b tranchée par l'auteur (NOAA-20 et NOAA-21, emprise mondiale, départ le 09/12) ; S28 (0.2 b) : protocole de la série thermique commité seul avant le code, puis la série `thermal_world_24h` lue dans la grille mondiale de la carte ; ligne de bascule prête (§ 36) ; suite complète : 5 154 réussis, l'échec du catalogue corrigé, l'échec préexistant de l'horloge du Trade-Bot (§ 36.4) | `ab01147`, `0a1c6b3` |
| 09/12/2026 | S29 (piste « Ports », Q10) : essai NISAR sur les 19 ports (catalogue public d'ASF, GIBS), couche d'affichage NISAR ajoutée au panneau ; conditions et API de Global Fishing Watch lues ; Q20 posée (§ 37) | `e843dc2` |
| 09/12/2026 | Q20 tranchée (compte Global Fishing Watch, mesure sur NISAR) ; jetons GFW et Earthdata inscrits par l'auteur sur le serveur, essayés (HTTP 200) ; protocole de la mesure des ports sur NISAR proposé avant toute lecture de valeur ; Q21 posée (§ 37.5) | `0899a96`, `78707b1`, `5153fbc` |
| 09/12/2026 | Q21 tranchée (C1 à C8 validés, P0 sur le serveur) ; S30 : historique des comptes AIS des ports (10 min, 30 jours), script de l'étape P0, `h5py` aux dépendances ; produits NISAR validés seulement depuis fin octobre, Q22 posée (§ 37.6) | `c766e8c` |
| 09/12/2026 | Q22 tranchée (option A) ; P0 sur le serveur : structure de quatre produits GCOV relevée, règle de validité d'un pixel fixée (protocole P2, P4), C2 précisé par l'auteur (médiane du nombre de vues) ; visites au port de Global Fishing Watch écartées comme référence ; faisabilité de l'étalonnage sur Sentinel-1 essayée ; Q23 posée (§ 37.7, § 37.8) | `0b730d9`, `a989ee8`, `4d3a1bd`, `4bd42f2`, `fb88522`, `5a3b012`, `fd4b52c` |
| 09/12/2026 | Q23 tranchée (étalonnage prospectif) ; S31 : code de la mesure d'un passage NISAR (P4), conversion UTM inverse, occupation gardée pour chaque seuil de la grille, absente tant que le seuil n'est pas fixé ; protocole P6, P7 et C3 réécrits (§ 37.9) | `5534711`, `93ff137` |
| 10/12/2026 | Essai technique NISAR sur le serveur (cinq passages) : lecture validée contre GIBS ; masques d'eau du moteur relevés : bien placés, mal remplis à Singapour et en partie à Shanghai, zones de la mesure Sentinel-1 en service touchées ; Q24 posée (§ 37.9, § 37.10) | `93ff137` à `a095681`, S31 ter |
| 10/12/2026 | S32 : protocole des masques d'eau commité avant tout calcul ; contrôle des 19 masques en service contre WorldCover sur le serveur : 1 validé ; essai exploratoire sur le Planetary Computer : le proche infrarouge en valide 14 ; vue des ports et indicateur d'encombrement des terre-pleins ajoutés au plan (§ 37.11, § 37.12) | `e7e2cb4`, `70f2529`, `aaa82ed` |
| 10/12/2026 | Q24 tranchée (masque non validé ; B avec le proche infrarouge, 120 jours, 10 %) ; S33 : moteur des ports modifié, contrôle avant usage, port sans masque dit tel quel ; essai de la construction écrite sur données réelles : 14 validés sur 19 ; ligne de bascule prête ; Q25 posée (§ 37.13 à 37.15) | `4fbc893` |
| 10/12/2026 | Q25 tranchée (marquer comme Q1a) ; S34 : script de marquage des occupations publiées sous les masques non validés (historique, archive, signaux faibles ; Jebel Ali gardé), simulation, copie et restauration ; ligne de bascule complétée (§ 37.16) | `7c3cdec` |
| 10/12/2026 | S35 : vue des ports dans le panneau (protocole C) écrite pour une PR suivante ; essai dans un navigateur sur la page réelle, masques de l'essai, tuiles et catalogue d'ASF réels ; constat sur l'étang de polder de Shanghai (§ 37.17) | S35 |
| 11/12/2026 | Q26 tranchée ; S37 : protocole des ports dans le LSI commité avant le code, composante `ports_congestion` (0,15), composante « ports » de l'Oracle hors composite dès que le LSI compte les ports (§ 37.19) | `efb1eba`, S37 |
| 11/12/2026 | S36 : chaque port de l'onglet Logistique du Quant-Lab ouvre sa vue ; l'encart dit la mesure publiée ; heure des balayages corrigée (Paris, pas UTC) ; Q26 posée (ports dans le LSI) (§ 37.18) | S36 |
| 10/12/2026 | PR globale ouverte, avancée par l'auteur pour vérifier le déploiement sur le site avant l'arrêt du serveur le 15/12 ; vue des ports dans le panneau reportée à une PR suivante | ohenrib-jpg/geopol-analytics#255 |
| 11/12/2026 | CI de la PR : 5 281 tests réussis, 1 échec, le test de l'horloge du Trade-Bot, qui échoue aussi sur `main` ; corrigé dans le test à la demande de l'auteur (horloge de `risk_manager` fixée à l'heure du scénario) | ohenrib-jpg/geopol-analytics#255 |
| 11/12/2026 | PR globale fusionnée et déployée ; S35 à S37 rebasés sur `main` pour la PR suivante ; tests Node bloquants dans la CI ; cinq dépendances déclarées ; décisions de l'auteur : Q13 (principe, valeurs proposées), Q14 à Q19 (recommandations écrites le même jour), validation de l'occupation contre l'AIS, étalonnage NISAR à repenser ; Q12 à préciser ; décompte des tests de S36 corrigé (6 en Node, pas 5) (§ 37.20) | PR suivante |
| 11/12/2026 | Q12 tranchée et faite : le brief DS_Agent atteint les deux moteurs (route qui découpe le brief, absence dite, même brief dans l'extrait de l'arbitre v2) ; bascule à dater au déploiement (§ 37.21) | PR suivante |
| 11/12/2026 | Q16 faite (couches EOS non listées) ; Q13 faite : requêtes du moteur des ports comptées, réserve du moteur pour le reste du mois, tuiles au reliquat, 60 tuiles par heure sans compte et 120 avec (§ 37.22) | PR suivante |
| 11/12/2026 | Contrôles du déploiement de la PR globale relevés par l'auteur ; Q14 faite (instance Copernicus sans valeur par défaut) ; versions des dépendances figées ; commande de tuile du § 8.6 corrigée (période) (§ 37.23) | PR suivante |
| 11/12/2026 | PR #256 déployée et contrôlée ; marquages Q1a et Q25 écrits ; verdicts des masques du serveur (14 validés, 2 refusés, 3 sans masque) ; bascules S1, S28, S33 et Q12 datées (§ 37.24) | — |
| 11/12/2026 | S38 : un port sans masque d'eau dit sa cause et les valeurs mesurées (part de l'emprise inconnue, vues claires, taille du bassin) ; aucune règle changée (§ 37.25) | PR suivante |

---

## 9. Compte rendu de S1 — 08/12/2026

### 9.1 Ce qui change

| Tâche | Fichiers | Effet |
|---|---|---|
| 0.1 | `services/firms_service.py` (réécrit), `routes_firms.py`, `firms_grid.py`, `tasks/scheduled_tasks.py`, `services/layer_catalog.py`, `static/js/satellite.js` | NOAA-20 et NOAA-21 par défaut, fusionnés, chaque détection garde son satellite ; fenêtre glissante qui finit à l'heure de la requête (24 h ; 120 h pour la couche 5 jours), découpée en requêtes d'au plus 5 jours ; chaque source dit son échec (`success: False`, raison) ; zéro détection sur le monde en 24 h = échec de la grille ; doublons exacts retirés et comptés ; clé masquée dans tout message ; Suomi NPP et MODIS seulement quand une couche les nomme. `/active` : 400 sur une emprise invalide ou une source inconnue (avant toute requête), 503 sans clé, 502 en échec. `/grid` : `success: False` sans clé (`no_map_key`, rien n'est mis en file), en préparation (`warming`) ou en échec (raison, détail, heure) |
| 0.2 a | `Flask/lib/omega_collector.py` | plus d'appel HTTP local ; le service FIRMS du module satellite, ou le sien si le module n'est pas chargé dans ce processus ; source et emprise épinglées (Suomi NPP, `-30,30,50,70`) ; absent avec sa raison : échec de la source, aucune détection en 24 h glissantes (source muette), aucune acquisition du jour UTC encore traitée (latence). Le compte reste celui du jour UTC en cours tant que la source vit : l'échelle de la série ne change pas |
| 0.3 | `static/js/satellite_intelligence.js`, `static/js/geopol_map.js`, `static/i18n/*.json` | plus de repli MODIS Terra ; grille absente, vide ou en échec → « Feux indisponibles (raison) », en 2D et en 3D ; l'état dit les satellites, la fenêtre et l'heure de la grille, et une grille partielle ou périmée le dit |
| Q1a | `Flask/lib/omega_thermal_marking.py` (nouveau) | marquage des zéros écrits depuis l'arrêt (§ 9.4) |
| Méthodologie | `templates/methodology.html` | § 1.3 (carte « Fire and Thermal Anomalies »), § 3.1 (ligne Environment), Journal des méthodes (trois lignes) |
| Caches | `templates/base.html`, `templates/base_emma.html`, `templates/geopol_data_map.html`, `templates/satellite_panel.html`, `static/js/i18n.js` | versions des scripts modifiés et des dictionnaires changées : sans cela, un navigateur garde l'ancien code (et le repli Terra) et les anciennes clés |

### 9.2 Constats faits en chemin

- **E1 — Les jours de FIRMS sont des jours civils UTC.** Sans `DATE`, `.../1` rend le jour UTC en cours et `.../n` y
  ajoute les n − 1 jours précédents ; avec `DATE=D`, les jours D à D + n − 1 (documentation de l'API). Juste après minuit
  UTC, le jour en cours est presque vide : relevé à 00:51 UTC le 08/12 sur l'emprise d'OMEGA, 0 détection datée du 08/12
  contre 429 du 07/12. Dans l'ancien code, les couches « 24 h » montraient donc le jour UTC en cours ; la grille de /map
  (`days=1`) se vidait après minuit UTC ; `thermal_total` était le compte du jour UTC en cours, une dent de scie remise à
  zéro à minuit dont les zéros d'après minuit étaient de la latence, pas des mesures. À reprendre dans le protocole de
  0.2 b : 24 h glissantes ou jours complets, jamais le jour en cours.
- **E2 — Limites de l'API.** Fenêtre de 1 à 5 jours (« Invalid day range. Expects [1..5]. ») et clé refusée
  (« Invalid MAP_KEY. ») : réponses HTTP 400 en texte, dont l'ancien code faisait un succès vide. 5 000 transactions par
  10 minutes et par clé : la grille (deux requêtes toutes les 30 minutes) et OMEGA (une toutes les 15 minutes) en
  consomment peu.
- **E3 — Fuite possible de la clé FIRMS (sécurité).** L'ancien `get_active_fires` mettait le texte de l'exception
  (`str(e)`) dans `metadata.error`, et `/satellite/api/firms/active` le renvoyait avec `success: True`. Le message d'une
  erreur HTTP de `requests` contient l'URL, et l'URL contient `NASA_FIRMS_MAP_KEY` : un visiteur pouvait lire la clé en
  demandant une fenêtre que la route acceptait et que FIRMS refuse (`days` de 6 à 10). Le même texte allait dans les
  journaux du serveur. Reproduit avec la doublure seulement, **pas essayé sur le site**. Corrigé : tout message passe au
  masque (clé remplacée par `[clé]`), et une fenêtre longue est découpée en requêtes que FIRMS accepte.
  **Recommandation : après le déploiement, demander une nouvelle clé FIRMS (gratuite), la mettre à la place de
  l'ancienne dans `.env`, redémarrer les services** : l'ancienne a pu être lue, et elle peut figurer dans les journaux.
- **E4 — Doublons.** Aucun doublon exact dans les fichiers publics réels de NOAA-20 et de NOAA-21 (06 et 07/12) : le
  dédoublonnage est une garde ; sa clé contient le satellite, deux passages ne sont jamais fondus en un.
- **E5 — Un test Node échouait avant S1.** `auth_links.test.js` (« le dictionnaire est invalidé… ») : la version
  `20261201a` (commit `798b9ff`) n'est pas un nombre. Les nouvelles clés de S1 obligent à changer la version du
  dictionnaire ; elle passe à `20261208` dans `i18n.js` et les deux gabarits, et le test passe.
- **E6 — DS_Agent.** Dans `DS_Agent/cross_analyzer.py`, l'indicateur thermique (`geopolitical.thermal_anomalies`) n'a
  aucun producteur réel : seules les données de démonstration de `emergent_detector.py` et de `cross_analyzer.py` le
  remplissent. `.get('thermal_total', 0)` rend donc « activité thermique faible » toujours vraie dans les insights
  `media_overweight`, comme `conflict_events_change` et `death_stats['day']` à 0 quand ils manquent. Ces insights entrent
  dans `omega:ds_agent_report`, que lit le Trade-Bot (`ds_agent_brief`). Défaut antérieur à S1, que S1 ne change pas ; le
  corriger change une entrée du Trade-Bot : question Q11.
- **E7 — Le collecteur d'OMEGA cherchait `ctx.firms_service`, qui n'existe pas** (le service est rangé dans
  `ctx.satellite_module`) : il passait par HTTP. Il prend maintenant celui du module satellite quand le module est chargé
  dans son processus, sinon le sien. La clé doit alors être dans l'environnement du worker qui exécute `omega_sweep` ;
  sinon la valeur est absente avec cette raison.

### 9.3 Preuves et ce qui n'a pas été vérifié

Tests écrits d'abord, lancés sur l'ancien code (`ddcb9ce`, copie de travail séparée), puis sur le nouveau :

| Fichier | Tests | Ancien code | Nouveau code |
|---|---|---|---|
| `Flask/modules/core/tests/test_omega_thermal_truth.py` | 10 | 10 échecs | 10 passent |
| `Flask/modules/satellite/tests/test_firms_service.py` | 32 | 30 échecs | 32 passent |
| `Flask/modules/satellite/tests/test_firms_grid.py` | 38 | 10 échecs (imports rendus tolérants dans la copie de l'ancien code seulement, pour voir les comportements plutôt qu'une erreur d'import) | 38 passent |
| `static/js/tests/satellite_fires.test.js` | 9 | 8 échecs | 9 passent |
| `Flask/modules/core/tests/test_omega_thermal_marking.py` | 9 | outil nouveau, sans ancienne version ; 5 défauts injectés sur 6 sont détectés, le sixième est sans effet (une ligne déjà marquée porte `v: null` et n'est jamais reprise comme zéro) | 9 passent |

Suites complètes, sur le nouveau code : Node 218 sur 218 (`node --test static/js/tests/*.test.js`) ; Python 4 843
réussis, 67 sautés, aucun échec (`pytest Flask/modules Flask/archiviste_v4/tests Flask/economic/tests
Flask/fluxStrategiques/tests Flask/init/tests Flask/lib/alerts/tests`, 34 minutes). Le test de la carte du système signale,
sans échouer, que `Flask/lib/system_map.json` retarde sur le code dès le commit de base (`ddcb9ce` : 3 clés Redis, 1
table, 27 tables de référence, 2 tâches) ; S1 y ajoute une table de référence (`SATELLITE_CODES` de `firms_service.py`).
Carte non régénérée ici : la régénération embarquerait les écarts d'autres branches.

Les doublures (fausse API FIRMS qui reproduit la sémantique relevée : jours civils UTC, 1 à 5 jours, erreurs 400 en
texte ; faux Redis ; fausse connexion PostgreSQL) prouvent la logique, pas les vraies valeurs : commandes du § 8.6.

Non vérifié :
- le comportement sur le site (S1 n'est pas déployé) ;
- la forme `DATE=` de l'API, utilisée par la couche 5 jours pour ses jours anciens : documentation et doublure seulement ;
- la forme réelle d'une réponse FIRMS sans détection : en-tête seul attendu ; un corps vide serait lu comme un échec
  (commande au § 8.6) ;
- le SQL du script Q1a sur un vrai PostgreSQL : la base jetable que je voulais démarrer dans l'environnement de travail
  a été refusée par le contrôle automatique de la session. La simulation sur le serveur exécute la lecture ; l'écriture
  se fait dans une transaction annulée à la première erreur, avant que la série vivante soit touchée ;
- le profil du worker qui exécute `omega_sweep`, et la présence de la clé dans son environnement (E7) ;
- la fuite de clé (E3) sur le site.

### 9.4 Q1a : le marquage, sur le serveur, après le déploiement

Après le déploiement de S1 et le redémarrage des workers : simulation, puis écriture (commandes du § 8.6). Le script :
- refuse d'écrire si un zéro a été écrit dans les 30 dernières minutes (l'ancien collecteur tourne encore) ;
- copie d'abord toute `omega.db` et les lignes d'archive qu'il change, dans un dossier `omega_q1a_<instant>` à côté
  d'`omega.db` (le rapport en donne le chemin) ;
- supprime de `omega_timeseries` les zéros de `thermal_total` écrits depuis le 02/11 à 13:00 UTC, et marque dans
  `series_archive` les mêmes points (`v: null`, raison, `written_value: 0.0`, instant du marquage, décision) ;
- garde les zéros antérieurs à l'arrêt (latence du jour UTC ou lecture en échec, indiscernables) et les compte à part,
  dont ceux des trois premières heures du jour UTC, pour une décision à venir ;
- ne touche ni `omega_runs`, ni les archives JSON froides d'OMEGA, ni `tradebot_v2_observations` ;
- relit après écriture : une ligne remise à zéro par un archivage concurrent (01:25, 07:25, 13:25, 19:25, heure de
  Paris) est comptée ; relancer le script la marque ;
- remet tout en place avec `--restore <dossier> --commit`.

L'heure de l'arrêt est celle de FIRMS (13:00 UTC le 02/11). Les zéros du 02/11 avant 13:00 UTC sont de la latence de la
nuit, de même nature que ceux des jours précédents : ils restent avec eux, hors décision.

### 9.5 Bascule données, à dater au déploiement

Ligne prête pour le tableau « Dates de bascule des entrées du Trade-Bot » de l'audit des données, à compléter avec la
version et l'heure relevées dans `/var/backups/geopol-deploy/*/meta.json` :

| Lot | Version | Déployée (CET) | UTC | Entrées du Trade-Bot modifiées | Moteurs |
|---|---|---|---|---|---|
| S1 vérité thermique | `150cbf8` | 11/12/2026 02:07:42 | 11/12/2026 01:07:42 | OMEGA : `thermal_total` absent avec sa raison au lieu de 0,0 ; dimension « environnement » sans lecture tant qu'une nouvelle série n'est pas en service ; zéros écrits depuis le 02/11 13:00 UTC marqués absents dans la série et l'archive (décision Q1a de l'auteur, 08/12/2026) ; l'archive des observations n'est pas réécrite | v1 et v2 |

Marquage Q1a écrit le 11/12/2026 à 15:33:45 UTC (sauvegarde `instance/omega_q1a_20261211T153345Z`, § 37.24).

---

## 10. Compte rendu de S2 — 08/12/2026

### 10.1 Ce qui change

| Tâche | Fichiers | Effet |
|---|---|---|
| 1.1 | `services/layer_catalog.py` | fonds CartoDB retirés ; fond local en deux styles, sombre (par défaut) et clair, tirés du même fichier `/static/data/basemap.pmtiles` ; OpenStreetMap Standard, OpenTopoMap et ESRI World Topo conservés (Q4) |
| 1.2 | `services/layer_catalog.py`, `connectors/eos_connector.py`, `routes.py` (`/api/layer-url`), `docs/openapi_spec.py` | chaque couche porte `min_zoom` (départ) et `native_zoom` (dernier niveau servi par la source ; `None` pour le fond local, vectoriel, et pour FIRMS, en points) ; plus de `max_zoom` par couche ; GIBS : natif = niveau du jeu de tuiles (`GoogleMapsCompatible_LevelN`), repris sans repli par l'index des produits ; couches rendues à la demande : natif tiré de la résolution (le niveau dont le pixel en est le plus proche) ; `/api/layer-url` rend la plage sans valeur inventée (ni 18 ni 19 par défaut) et garde, pour GIBS seulement, `max_zoom`, lu par /map |
| 1.3 | `static/js/satellite.js` | la carte a son maximum propre (18) ; la sélection d'une couche ramène toujours la carte à `min_zoom`, centre conservé, même pendant un zoom de l'utilisateur (F11), et attend la fin du zoom avant de lire l'emprise (FIRMS, Copernicus) ; une sélection plus récente, ou un changement de date, annule la demande précédente (jeton, F12) |
| 1.4 | `static/js/satellite.js`, `static/js/satellite_intelligence.js`, `templates/satellite_panel.html` | tuiles agrandies au-delà du natif (`maxNativeZoom`), couche visible jusqu'au 18 ; bandeau au-delà du natif et sous le départ, dont le bouton ramène dans la plage (l'ancien bandeau, jamais armé, est remplacé) ; Copernicus : aucune tuile sous 10 (`minZoom`) ; /map : même règle pour les lumières nocturnes et l'imagerie du jour |
| 1.5 | `static/js/satellite.js` | badge « zoom 3–9 » (« zoom 5+ » sans natif ; plage arrêtée au maximum de la carte : Google « zoom 5–18 ») ; aucun badge pour un fond ; un fond ne retire plus la couche active et ne change pas le zoom (D3) ; le menu « Couche active » ne liste que les couches |
| Méthodologie | `templates/methodology.html` | § 1.12 réécrite (« Basemaps and Imagery Layers ») ; ligne du 2026-12-08 au Journal des méthodes |
| Caches | `templates/satellite_panel.html` (`satellite.js`, `v=9`), `templates/geopol_data_map.html` (`satellite_intelligence.js`, `20261208b`) | sans cela, un navigateur garde l'ancien code |

### 10.2 Écarts à l'annexe A et constats faits en chemin

- **F1 — FIRMS démarre au zoom 5, pas au 3.** NOAA-20 et NOAA-21 ont rendu 39 006 et 35 075 détections sur le monde en
  24 h (relevé du 07/12) ; la couche 5 jours en porte environ cinq fois plus. Au zoom 3, le panneau dessinerait ces
  dizaines de milliers de points un à un, en SVG (`circleMarker`, sans canvas). La grille aux petits zooms et le canvas
  sont le lot 3.6 ; le départ pourra descendre à 3 avec eux.
- **F2 — WorldCover**, absente de l'annexe : plage 5 / 14 (10 m), et sa résolution déclarée.
- **F3 — Copernicus, indice d'humidité** : bandes B8A et B11, à 20 m. Natif 13, comme le SWIR ; la résolution déclarée
  était 10 m, corrigée.
- **F4 — Google et ESRI** : natifs 20 et 19 gardés (annexe) ; l'affichage s'arrête au maximum de la carte (18), et le
  badge le dit.
- **F5 — Fonds** : natif de chaque source (OpenStreetMap 19, ESRI World Topo 18, OpenTopoMap 17) ; au-delà, tuiles
  agrandies au lieu de disparaître. Le fond local n'a pas de natif : ses tuiles vectorielles sont redessinées par la
  bibliothèque au-delà du dernier niveau du fichier.
- **F6 — Couches EOS** (`eos_connector.py`, hors annexe) : Sentinel-2 10 / 14 (10 m), Landsat 8 / 12 (30 m).
- **F7 — /map avait le même défaut que le panneau** : les lumières nocturnes et l'imagerie du jour recevaient leur
  niveau natif comme limite d'affichage (8 ou 9, et ces valeurs inventées quand la réponse n'en donnait pas) : la couche
  disparaissait au-delà. Corrigé dans `satellite_intelligence.js` (1.4 étendu).
- **F8 — Barre des dates et de comparaison** : elle restait affichée pour FIRMS, qui n'a pas de date au choix ; masquée.
- **F9 — Laissés pour plus tard** : les définitions Copernicus en double dans `routes.py` (seul `wms_url` en est repris
  par la fusion : leurs plages ne sont pas servies) et la fusion qui modifie le dictionnaire du catalogue (copie
  superficielle) : lot 5. Les couches GIBS mortes (produits MODIS Terra, bande jour/nuit de Suomi NPP) restent au
  catalogue avec leur plage : lot 0.5. `services/gibs_service.py` garde ses replis (jeu de tuiles
  `GoogleMapsCompatible_Level9`, niveau 9) pour une couche qui ne déclare pas les siens : aucune couche du catalogue
  n'est dans ce cas (test du natif GIBS) ; la lecture des capacités (0.4) les remplace.
- **F10 — Couches servies** : 34 (35 avant S2).
- **F11 — Défaut de ma première version de S2, trouvé à la relecture** : Leaflet ignore un zoom demandé pendant un zoom
  animé (`_tryAnimatedZoom`), et la fin de ce zoom-là résolvait l'attente. Une couche choisie pendant un coup de molette
  ou un double clic démarrait donc au niveau de la molette, pas à son départ (13 au lieu de 3 dans le test). Corrigé :
  une seconde demande, une seule, sauf si une sélection plus récente a pris la main. La doublure de carte reproduit ce
  comportement de Leaflet ; les autres tests passent avec elle.
- **F12 — Course au changement de date (défaut antérieur à S2)** : `setDate` relançait la couche GIBS sans jeton. Deux
  dates choisies coup sur coup : si la réponse de la première arrivait après celle de la seconde, la carte montrait la
  première sous l'étiquette de la seconde ; une date puis une autre couche : la réponse de la date remplaçait la couche
  choisie ensuite. Un changement de date est maintenant une demande comme une sélection : toute réponse plus ancienne est
  écartée.

### 10.3 Preuves et ce qui n'a pas été vérifié

Tests écrits d'abord, lancés sur l'ancien code (`7b35bf3`, copie de travail séparée), puis sur le nouveau :

| Fichier | Tests | Ancien code | Nouveau code |
|---|---|---|---|
| `Flask/modules/satellite/tests/test_layer_catalog_zoom.py` | 9 | 9 échecs | 9 passent |
| `static/js/tests/satellite_zoom.test.js` | 13 | 13 échecs (les tests de F11 et F12 échouent aussi sur la première version de S2) | 13 passent |
| `static/js/tests/map_imagery_zoom.test.js` | 3 | 3 échecs | 3 passent |

Chaque échec sur l'ancien code est le défaut visé, pas une erreur de chargement : carte sans maximum propre
(`undefined` au lieu de 18) ; depuis le zoom 12, la carte reste à 12 au lieu de revenir à 3 (GIBS) ou à 10
(Copernicus) ; pendant un zoom de l'utilisateur, la carte reste au niveau de ce zoom ; couche GIBS retirée par le
choix d'un fond ; OpenTopoMap sans tuiles au-delà de 17 ; emprise FIRMS lue avant la fin du zoom ; bandeau jamais
affiché ; badge « zoom 3+ » au lieu de « zoom 3–9 » ; deux couches sur la carte après deux sélections rapprochées ;
réponse d'une date plus ancienne affichée par-dessus la dernière ; /map arrêté au niveau 8 ou 9 ; catalogue avec
CartoDB et sans `min_zoom`.

Suites complètes, sur le nouveau code : Node 234 sur 234 (`node --test static/js/tests/*.test.js`) ; Python 4 861
réussis, 67 sautés, aucun échec (même commande qu'au § 9.3, 33 minutes). La carte du système retarde toujours sur le
code (§ 9.3) ; S2 n'y ajoute rien.

Les doublures (Leaflet simulé, dont le zoom animé ne s'applique qu'à la fin de l'animation comme dans Leaflet ; requêtes
simulées ; cache et contexte simulés côté Python) prouvent la logique, pas le rendu : commandes du § 8.6.

Non vérifié :
- le comportement sur le site et dans un vrai navigateur : S2 n'est pas déployé, et l'essai du navigateur sans tête
  prévu au § 8.5 n'est pas rejoué (le site sert encore l'ancien code ; `basemap.pmtiles` n'est que sur le serveur) ;
- le rendu du style clair avec ce fichier : la bibliothèque servie par le site connaît `light` (constat A1), le rendu
  n'a pas été vu ;
- la taille (128 GB) et les niveaux (0 à 15) de l'archive, repris dans la méthodologie du texte précédent. La commande
  du § 8.6 lit les niveaux dans l'en-tête ; elle n'a été essayée sur aucun vrai fichier PMTiles : la position des
  octets vient de la spécification et du code source de la bibliothèque de référence (`pmtiles`, lu, pas exécuté :
  l'exécution du paquet téléchargé a été refusée par le contrôle automatique de la session) ;
- les plages de l'annexe A sur le site, couche par couche (phase 2) ; aucune couche Copernicus essayée (quota) ; l'arrêt
  des tuiles Copernicus sous 10 est vérifié avec la doublure (option `minZoom` de Leaflet), pas sur le site.

---

## 11. Compte rendu de S4 — 08/12/2026

### 11.1 Ce qui change

| Fichier | Changement |
|---|---|
| `Flask/modules/satellite/port_engine.py` | `CYCLE_DAYS = 13` ; `measure_s1` reçoit sa fenêtre (7 jours par défaut, inchangé) ; nouvelle fonction `last_cycle` : sans passage sur 7 jours (`no_acquisition`), même mesure sur 13 jours, publiée dans `last_cycle` (valeur, `acquired_at`, `window_days`, `measured_at`, ou l'erreur), gardée en cache 20 h quand elle a une valeur (`port:engine:cycle:{code}`) ; le reste de `measure_port` ne change pas |
| `static/economic/quant-lab.js` | « LSI · Ports » : sous la ligne « Sans mesure radar sur 7 jours », la ligne « ↺ Dernier passage du cycle radar, hors indice » : « Durban 72.4% le 29/11/2026 (8 j avant le balayage) », « Durban : aucun passage radar sur 13 jours » ou « Durban : dernier passage du cycle non mesuré (requête en échec) » ; noms des ports échappés sur ces deux lignes |
| `templates/economic/quant_lab.html` | Version du script (`?v=20261208`) : sinon, le navigateur garde l'ancien code |
| `templates/methodology.html` | § 1.9, carte « Radar for the value » : un paragraphe et une ligne du schéma ; ligne « Port occupancy » au Journal des méthodes |
| Tests | `Flask/modules/economic/tests/test_port_radar_cycle.py` (6), `static/js/tests/quantlab_ports_cycle.test.js` (3) |

**Un champ à part, plutôt que l'âge lu par chaque consommateur (écart au plan du § 8.3)**. La valeur publiée
(`occupancy`) est lue par la tension du fret (congestion Cap / Suez, écarts par zone), par l'indice d'activité
portuaire et, à travers lui ou l'historique des ports, par l'Oracle (composante « ports »), les signaux faibles et
l'archive. L'option A demande que leurs entrées ne changent pas. Une valeur de 13 jours mise dans `occupancy`, puis
écartée par son âge chez chacun, aurait laissé ce résultat à la discipline de chaque consommateur, présent et futur ;
dans un champ qu'aucun ne lit, il est acquis par construction, et un test le garde. Les compteurs de l'indice
(`ports_no_radar`, `ports_no_image`) restent ceux de la fenêtre de 7 jours. L'instantané envoyé aux rapports IA
(`services/data_snapshot.py`) recueille `port:occupancy:all` mais n'en écrit aucun champ de port dans le texte : rien
n'y change.

**Coût** : la fenêtre de 7 jours est interrogée comme avant, à chaque balayage. Le cycle ajoute, pour chaque port sans
passage sur 7 jours, une requête Sentinel-1 à l'API Process (deux si la double polarisation manque) : une fois par jour
quand elle trouve une valeur, à chaque balayage sinon (une absence ou un échec n'est pas gardé en cache). D'après le
relevé du § 7.4, quatre ports au plus sont dans ce cas. Unités de traitement Copernicus consommées : non mesurées.

### 11.2 Constats faits en chemin

- **G1 — Rythme de Durban (erreur de l'audit)** : le § 7.4 donnait « 4 tous les 12 jours » ; ses propres dates
  (14/11, 17/11, 26/11, 29/11) font deux passages par cycle. Corrigé au § 7.4 ; la méthodologie et le code disent
  « un ou deux passages par cycle ».
- **G2 — Un échec dit comme une absence (défaut de la première version de S4, vu avant le commit)** : l'affichage
  disait « aucun passage radar sur 13 jours » pour toute mesure absente du cycle, même quand la requête avait échoué ou
  que le passage existait sans vue suffisante du bassin (règles 4 et 8). Corrigé : seule `no_acquisition` donne
  « aucun passage » ; les autres cas disent « non mesuré », avec leur raison et la date du passage quand il existe ; une
  valeur sans date de passage le dit (« date du passage inconnue »). Le troisième test Node vise ce défaut : il échoue
  sur la première version. Côté moteur, un test vérifie qu'un échec de la requête du cycle est dit (`request_failed`)
  et n'est pas gardé.
- **G3 — Noms des ports insérés sans échappement** (défaut antérieur, sans risque immédiat : les noms viennent de la
  liste des ports du serveur, pas d'une saisie) : la ligne « Sans mesure radar sur 7 jours » les plaçait tels quels dans
  le HTML. Échappés sur cette ligne et sur la nouvelle ; les autres lignes du panneau n'ont pas été revues.
- Rappel, non corrigé (hors S4, § 7.4) : replis `.get(…, 0)` de l'AIS dans `scan_port_occupancy`,
  `ais_ships_moored` qui compte aussi le mouillage, capacité par défaut des ports « proxy ».

### 11.3 Preuves et ce qui n'a pas été vérifié

Tests écrits d'abord, lancés sur l'ancien code (`7b35bf3`, copie de travail séparée ; S2 n'a changé ni `port_engine.py`
ni `quant-lab.js`), puis sur le nouveau :

| Fichier | Tests | Ancien code | Nouveau code |
|---|---|---|---|
| `Flask/modules/economic/tests/test_port_radar_cycle.py` | 6 | 4 échecs ; les 2 gardes passent | 6 passent |
| `static/js/tests/quantlab_ports_cycle.test.js` | 3 | 3 échecs (le troisième échoue aussi sur la première version de S4 : G2) | 3 passent |

Chaque échec sur l'ancien code est le défaut visé : aucun `last_cycle` (`KeyError`), aucune recherche sur 13 jours
(0 requête au lieu d'une), aucune ligne du dernier passage à l'écran. Les deux gardes passent sur l'ancien code, comme
prévu : un passage sur 7 jours suffit, sans recherche sur 13 jours ; tension du fret et indice portuaire identiques avec
et sans `last_cycle`. Elles protègent l'option A contre une évolution future.

Suites complètes, sur le nouveau code : Node 237 sur 237 ; Python 4 867 réussis, 67 sautés, aucun échec (même commande
qu'au § 9.3, 34 minutes). Les tests des lecteurs des données portuaires (tension du fret, Oracle, signaux faibles,
Trade-Bot, théorie des jeux : 31 fichiers, 504 réussis, 7 sautés) passent aussi, lancés à part. S4 ajoute à la carte du
système une clé Redis (`port:engine:cycle:*`) ; carte non régénérée (§ 9.3).

Les doublures (fausse API Process qui sert un seul passage radar d'un âge donné ; cache en mémoire ; document réduit à
l'élément du panneau) prouvent la logique, pas les données : commande du § 8.6.

Non vérifié :
- l'API réelle : qu'une recherche sur 13 jours trouve le dernier passage de Durban, de Singapour, de Shanghai et de
  Ningbo, et ce qu'elle consomme en unités de traitement (aucun appel Copernicus : quota partagé) ;
- l'affichage sur le site : S4 n'est pas déployé ;
- la durée du balayage avec les requêtes du cycle (budget de 720 s ; au plus huit requêtes de plus par balayage, deux
  par port, non mesuré).

---

## 12. Compte rendu de S3 — 08/12/2026

### 12.1 Ce qui change

| Fichier | Changement |
|---|---|
| `Flask/modules/satellite/routes.py` | `/advanced/enable` et `/advanced/disable` : `@superadmin_required` (401 sans connexion, 403 sans droits de superadmin) au lieu de `@require_registered` ; import devenu inutile retiré |
| `Flask/modules/satellite/docs/openapi_spec.py` | Les deux routes : « réservé au superadmin », réponses 401 et 403 |
| `static/js/satellite.js` | Mode avancé actif, le bouton « Couches Copernicus » n'appelle plus `/advanced/disable` : il dit « Copernicus actif : 4 couches Copernicus dans la liste des couches », le nombre servi par `/advanced/status`, ou « Copernicus actif » sans nombre quand le serveur n'en donne pas |
| `templates/satellite_panel.html` | Version du script (`v=10`) |
| `requirements-ci.txt` | `jsonschema>=4.0.0`, comme `requirements.txt` (§ 12.2, H1) |
| Tests | `Flask/modules/satellite/tests/test_advanced_credentials.py` (4), `static/js/tests/satellite_advanced.test.js` (3) |

Q5 (Copernicus ouvert aux anonymes ou réservé aux comptes, suppression de la saisie d'identifiants) reste ouverte :
S3 prend l'option réversible. Le jeton reste exposé (C1) et le quota compte les jetons (C3) jusqu'à 2.1 et 2.2, en
phase 1. Méthodologie : aucun changement, aucune méthode de mesure n'est touchée.

### 12.2 Constats faits en chemin

- **H1 — `jsonschema` absent de la CI (et de l'environnement de test de la session)** : la validation des requêtes du
  panneau (`schemas.py`, `validate_json`) l'importe à chaque appel ; il est déclaré dans `requirements.txt`, pas dans
  `requirements-ci.txt`. Sans lui, `/advanced/enable` (comme toute route validée du panneau) répond 500, même au
  superadmin : le test de garde du superadmin l'a montré dans l'environnement de la session, avant l'installation de
  `jsonschema` dans une copie de cet environnement. Ajouté à `requirements-ci.txt`. Sa présence sur le serveur n'est
  pas vérifiée : commande au § 8.6.
- **H2 — Copie morte des routes ouvertes** : `Flask/Satellite/satellite_routes.py` garde les deux routes avec
  `@require_registered`. Elle n'est chargée par rien (seul `Flask/refactored_satellite.py` l'importe, et rien n'importe
  ce fichier). Laissée au lot 5 (nettoyage).
- **H3 — État propre à chaque processus (seconde moitié de C2, inchangée)** : le mode avancé vit dans la mémoire de
  chaque worker gunicorn ; une activation ou une coupure par le superadmin ne vaut que pour le worker qui la reçoit.
  À reprendre avec 2.1 (identifiants lus dans l'environnement seulement, selon Q5).
- **H4 — `deactivateAdvancedMode`** reste dans `satellite.js`, sans appel de l'interface ; une coupure demandée par un
  inscrit depuis la console reçoit 403. Retrait au lot 5.

### 12.3 Preuves et ce qui n'a pas été vérifié

Tests écrits d'abord, lancés sur l'ancien code (`7b35bf3`, copie de travail séparée ; S2 n'a changé ni ces routes ni
ce bouton), puis sur le nouveau :

| Fichier | Tests | Ancien code | Nouveau code |
|---|---|---|---|
| `Flask/modules/satellite/tests/test_advanced_credentials.py` | 4 | 2 échecs (l'inscrit reçoit 200 et change l'état du serveur) ; les 2 gardes passent (visiteur refusé, superadmin servi) | 4 passent |
| `static/js/tests/satellite_advanced.test.js` | 3 | 2 échecs (le clic envoie `POST /advanced/disable`) ; la garde passe (Copernicus non configuré) | 3 passent |

Suites complètes, sur S2 et S3 (copie de travail séparée, avant que S4 soit posé dessous ; S3 et S4 n'ont aucun
fichier commun hors de l'audit) : Node 237 sur 237 ; Python 4 865 réussis, 67 sautés, aucun échec (même commande qu'au
§ 9.3, 34 minutes), dans une copie de l'environnement de test où `jsonschema` est installé (H1). Sur l'arbre final (S2,
S4 puis S3) : Node 240 sur 240 ; tests du panneau satellite, des ports, de la tension du fret et de la carte du système :
149 réussis. S3 n'ajoute rien à la carte du système.

Suite Python complète sur l'arbre final (`7257a15`), lancée le 08/12 entre 18:50 et 19:23 UTC : 4 870 réussis,
67 sautés, **1 échec**, hors du module satellite et préexistant :
`Flask/modules/tradebot/tests/test_position_prices.py::test_the_v1_engine_does_not_stop_out_on_yesterday_close_once_the_market_is_open`.
Il échoue de même sur le commit de départ de la branche (`2df2bb6`, aucun commit de ce chantier ne touche au
Trade-Bot) et passait encore dans la suite de S4, plus tôt le même jour. Cause : `RiskManager.check_horizon_expiry`
(`Flask/modules/tradebot/risk_manager.py`) lit l'horloge réelle, alors que le test ne fige que celle de
`tradebot_tasks` ; la position du test, ouverte le 01/12/2026 à 14:43 UTC avec un horizon de 7 jours, est « expirée »
depuis le 08/12 à 14:43 UTC. Défaut du test (horloge non figée), pas du moteur : non corrigé ici, signalé à l'auteur.

Les doublures (application Flask réduite au blueprint, utilisateurs simulés, identifiants fictifs ; document réduit aux
éléments du bouton) prouvent le contrôle d'accès et la logique du bouton, pas le site : commandes du § 8.6.

Non vérifié : le comportement sur le site (S3 n'est pas déployé ; aucun essai de coupure ni d'identifiants sur le site,
volontairement) ; la présence de `jsonschema` sur le serveur.

---

## 13. Compte rendu de S5 — 08/12/2026

Décisions appliquées : « on enlève les couches mortes, les doublons » et Q4 (OpenStreetMap retiré), du 08/12 au soir ;
tâche 0.5 et constat B5 de la feuille de route, et la partie de 0.4 qui en dépend (date servie).

### 13.1 Ce qui change

| Fichier | Changement |
|---|---|
| `services/layer_catalog.py` | 22 couches GIBS servies (15 avant, dont 9 mortes), toutes de produits vivants essayés sur tuiles réelles (§ 13.3) : VIIRS NOAA-21 et NOAA-20 couleur naturelle, M11-I2-I1 (NOAA-21) et M3-I3-M11 (NOAA-20) ; **bande I5 de NOAA-20 et NOAA-21, jour et nuit** (carte thermique, niveau 9) ; GOES-Est et GOES-Ouest « Fire Temperature » et Himawari infrarouge (géostationnaires, une image toutes les 10 minutes) ; bande jour/nuit NOAA-20 ; Black Marble, dite « mosaïque annuelle » ; NDVI 8 jours NOAA-20 et 16 jours Aqua ; neige, température de surface et aérosols NOAA-20 ; vapeur d'eau Aqua ; SST et glace de mer GHRSST MUR. Retirés : 7 produits MODIS Terra (dernière image le 02/12/2026), bande jour/nuit de Suomi NPP (02/11/2026), glace de mer AMSR2 (01/09/2025), les deux couches d'anomalies thermiques en tuiles vectorielles (déjà désactivées) et OpenStreetMap Standard (Q4). `gibs_viirs_ndvi`, qui montrait les fausses couleurs M3-I3-M11 sous le nom NDVI, devient `gibs_viirs_falsecolor`. Plus de « latence » supposée par couche (`gibs_latency_days`) : un âge maximal observé (`gibs_max_age_days`, `gibs_max_age_hours`) sert seulement à signaler une série en retard. `copernicus_wms_base()` : adresse WMS de l'instance, lue en un seul endroit |
| `services/gibs_service.py` | La date de l'image servie est lue sur GIBS (en-tête `layer-time-actual` d'une tuile 0/0/0, requête `HEAD`, 4 s au plus, 10 minutes de cache par worker) : dernière date servie (`default`), date servie pour un jour demandé (un composite répond la date du composite qui couvre le jour). Jour postérieur à la dernière image : la dernière, avec la date demandée ; jour sans image : échec `no_data_for_date` avec la dernière date servie ; produit qui ne sert plus rien : échec `no_data` ; GIBS injoignable : adresse à la date demandée, `served_check` = `unverified` et sa raison ; série plus vieille que son âge maximal : `stale_series`. Géostationnaires : l'heure UTC de la dernière image (une date seule y donne l'image de 00:00 UTC) ; Black Marble : adresse sans date |
| `routes.py`, `routes_gibs.py` | `layer-url` renvoie la date servie et l'état de la vérification ; une date sans image répond 404 avec la raison, au lieu d'une adresse de tuiles vides. Recommandations par usage refaites sur les couches vivantes (elles proposaient des couches Terra et deux couches désactivées). Couches Copernicus : une seule définition, celle du catalogue (constat D4 ; la seconde, dans `routes.py`, n'avait pas de plage de zoom) ; le déverrouillage se fait sur une copie, le catalogue partagé garde son verrou |
| `services/indices_service.py`, `schemas.py`, `tests/load_test.py` | Identifiants retirés remplacés. Le NDVI NOAA-20 n'entre pas dans le décodeur de NDVI pré-calculé tant que sa palette n'est pas comparée à celle que le décodeur suppose (0.8) : sans elle, le calcul échoue au lieu de deviner |
| `Flask/services/chart_generator.py`, `report_labels.py` | Figures satellite des rapports (B5) : bande jour/nuit NOAA-20 et fausses couleurs M11-I2-I1 NOAA-21 au lieu de Suomi NPP et Terra ; une image que GIBS renvoie vide (PNG transparent, JPEG noir) est écartée au lieu d'être publiée |
| `static/js/satellite.js` | Message et libellé de date : date de l'image servie, date demandée si elle diffère, heure UTC des géostationnaires, année de la mosaïque, « date servie non vérifiée », « série en retard ou arrêtée » ; une date sans image retire la couche affichée et le dit ; comparaison : dates servies des deux côtés, ou l'échec |
| `static/js/satellite_intelligence.js`, `templates/geopol_data_map.html`, `static/i18n/*.json` | /map : imagerie du jour VIIRS NOAA-21 au lieu de MODIS Terra, datée de l'image servie ; lumières nocturnes dites « archive annuelle », info-bulle « mosaïque de 2016, pas l'état actuel » ; échec dit avec sa raison (5 langues) |
| `templates/methodology.html` | § 1.12 réécrit (carte « NASA GIBS products, and the date of the image shown »), ligne du Journal des méthodes |
| Tests | `tests/test_gibs_live_products.py` (19), `Flask/modules/ia/tests/test_report_satellite_figures.py` (4), `static/js/tests/satellite_gibs_served.test.js` (8) ; `tests/test_layer_catalog_zoom.py` mis au nouveau contenu du catalogue (22 couches GIBS, 40 servies, OpenTopoMap au lieu d'OpenStreetMap) |

Trade-Bot et OMEGA : aucune entrée touchée (ni série, ni score) ; pas de bascule à dater.

### 13.2 Constats faits en chemin

- **B5 était pire que décrit** : le service WMS de GIBS répond 200 pour un produit arrêté, avec une image vide (PNG
  transparent de 2 367 octets, JPEG entièrement noir de 3 740 octets, essais du 08/12). `fetch_gibs_snapshot` ne
  regardait que le statut : les rapports publiaient ces images comme figures satellite. Elles sont désormais écartées.
- **I1 — Une date seule sur un produit géostationnaire donne l'image de 00:00 UTC**, pas la dernière : demander
  « 2026-12-08 » à GOES-Est servait l'image de minuit (en-tête `layer-time-actual: 2026-12-08T00:00:00Z`). D'où l'heure
  lue sur GIBS (`default`) pour ces produits.
- **I2 — GIBS dit la date qu'il sert** : chaque tuile porte `layer-time-actual` (exposé aux navigateurs par CORS) ; un
  composite se recale sur sa période (NDVI Aqua demandé au 09/10/2026, servi au 08/10/2026) ; un jour sans image répond
  404. Une requête `HEAD` sur la tuile 0/0/0 suffit (environ 0,2 s depuis la session) : pas besoin de lire les
  capacités pour la date.
- **I3 — Black Marble n'a que deux millésimes, 2012 et 2016** ; la couche affichait la date de la veille, comme si la
  mosaïque était du jour.
- **I4 — Une couche nommée NDVI montrait des fausses couleurs** (`gibs_viirs_ndvi` = M3-I3-M11) : étiquette fausse
  (règle 5), renommée.
- **I5 — Recommandations par usage** : « feux » proposait deux couches désactivées et une couche Terra ; « général »
  OpenStreetMap ; toutes refaites.
- **I6 — Identifiants de /map** : les éléments `status-modis` et `toggle-modis` gardent leur nom (l'interface dit
  VIIRS NOAA-21) ; renommage au lot 5, avec `Flask/Satellite/` (copie morte, qui cite encore `osm_standard`).
- **I7 — Cache par worker** : chaque worker gunicorn garde son cache de dates (10 minutes, 512 entrées) ; au pire, une
  requête légère à GIBS par produit, date et worker toutes les 10 minutes. La lecture partagée (Redis) reste à 0.4.
- **Préexistant, hors module** : le test du Trade-Bot qui lit l'horloge réelle (§ 12.3) échoue toujours ; non corrigé
  ici.

### 13.3 Preuves et ce qui n'a pas été vérifié

Essais sur sources réelles, le 08/12/2026 au soir (UTC), depuis la session : capacités WMTS de GIBS (dernière date de
chaque produit : Terra 02/12/2026, bande jour/nuit SNPP 02/11/2026, AMSR2 01/09/2025, NDVI Aqua 09/11/2026) ; tuiles de
zoom 3 de chaque produit ajouté, toutes non vides (regardées sur une planche) ; images WMS des figures des
rapports, anciennes (vides) et nouvelles (pleines) ; en-têtes `layer-time-actual` et réponses 404 ; plage de
`DescribeDomains` de GOES (une image toutes les 10 minutes, avec des trous).

Tests écrits d'abord, lancés sur l'ancien code (`00e4636`, copie de travail séparée), puis sur le nouveau :

| Fichier | Tests | Ancien code | Nouveau code |
|---|---|---|---|
| `tests/test_gibs_live_products.py` et `ia/tests/test_report_satellite_figures.py` | 23 | 22 échecs ; la garde passe (une vraie image reste une figure) | 23 passent |
| `static/js/tests/satellite_gibs_served.test.js` | 8 | 8 échecs (le panneau annonçait « … - 2026-11-09 » sans dire ce que c'est, laissait la couche précédente sous une date sans image ; /map demandait `gibs_modis_truecolor`) | 8 passent |

`tests/test_layer_catalog_zoom.py` change d'attendus parce que le contenu du catalogue change (la règle des plages,
elle, ne change pas) : ce n'est pas une preuve de correction. Tests du module satellite et des figures : 108 réussis ;
Node : 248 sur 248 ; flake8 de la CI : propre. Suite Python complète sur l'arbre de S5 : interrompue à 86 % par la
limite de durée d'une tâche de fond de la session, aucun échec jusque-là ; elle est relancée en entier sur l'arbre qui
réunit S5, S6 et S7 (résultat au § 15.4).

Les doublures (fausse session HTTP qui répond comme GIBS, réponses de `layer-url` aux formes de la route, carte réduite)
prouvent la logique, pas ce que GIBS sert demain : commandes du § 8.6.

Non vérifié : le comportement sur le site (S5 n'est pas déployé) ; un rapport complet généré avec les nouvelles figures
(seules les images WMS et le bloc HTML ont été essayés) ; la tenue de GIBS dans la durée (un produit vivant le 08/12
peut s'arrêter : la couche le dira, `stale_series` ou `no_data`) ; le décodage du NDVI NOAA-20 (0.8).

---

## 14. Compte rendu de S6 — 08/12/2026

Décisions de l'auteur du 08/12/2026 au soir (§ 8.4) : un compte AIS manquant ne se déduit pas d'un total et ne vaut pas
zéro ; un total tiré des seuls comptes qui fonctionnent le dit, et n'est exploitable que sur un échantillon conséquent ;
les ports « proxy » s'estiment par la moyenne de leurs propres passages connus les plus récents, pour lire la variation
quand une nouvelle mesure arrive.

### 14.1 Ce qui change

| Fichier | Effet |
|---|---|
| `Flask/modules/satellite/port_occupancy.py` | `apply_proxy_ports` retiré, avec la configuration « proxy » de Khalifa (occupation de Jebel Ali multipliée par un facteur de taille ; avec des navires AIS, occupation tirée d'un nombre de postes supposé : capacité de 5 000 EVP par défaut, plancher de 3 postes). Nouveau : `apply_recent_estimates` (port sans mesure : `estimate`, moyenne de ses 4 passages radar connus les plus récents, de moins de 90 jours, avec bornes basse et haute, nombre et dates ; port mesuré : `variation`, écart de sa mesure à la moyenne de ses passages précédents ; moins de 3 passages : `None` avec la raison et le nombre) ; un passage est une acquisition datée, comptée une fois même si l'historique quotidien la répète ; `ais_by_port` (compte de chaque port lu dans `ais:port_counts` : à quai, au mouillage, en route, chacun à part ; absent avec sa raison : relevé absent, relevé de plus de 30 minutes, port sans zone AIS, aucune position reçue) ; `ais_summary` (total sur les seuls ports comptés, liste des ports sans compte et leur raison, part des ports et de la capacité sourcée couverte, `partial`, `representative` à partir des deux tiers des ports et de la capacité) |
| `Flask/tasks/scheduled_tasks.py` (`scan_port_occupancy`) | Applique estimations et écarts, puis l'AIS de chaque port (`ais`) et le résumé (`ais_summary` dans `port:occupancy:all`). L'historique quotidien garde les passages datés (`passes`) ; `ports` (valeurs radar mesurées), `global_index` et l'indice restent tels quels. Plus de `ais_ships_moored` (navires à quai **et** au mouillage sous un nom qui ne disait que « à quai ») |
| `static/economic/quant-lab.js`, `templates/economic/quant_lab.html` | Tableau des ports : colonne AIS (à quai / au mouillage, détail au survol, « — » avec la raison) ; écart « Δ » à côté d'une mesure ; ligne des ports estimés (« estimation hors indice ») ; ligne du total AIS (ports comptés sur ports suivis, part de la capacité, « total partiel, non représentatif ») ; une valeur `proxy` ou `ais_calibrated` d'un relevé antérieur n'entre jamais dans le tableau |
| `templates/methodology.html` | § 1.9 : carte de l'indice (ni estimation ni compte AIS n'y entre), carte « A port's own passes: estimate and variation », carte AIS réécrite ; ligne du Journal des méthodes |
| `Flask/modules/economic/tests/test_port_ais_estimates.py`, `static/js/tests/quantlab_ports_ais.test.js` | 10 tests Python, dont 1 garde ; 6 tests Node |
| `Flask/modules/economic/tests/test_port_occupancy.py` | `test_khalifa_proxy_is_only_a_fallback` remplacé par `test_khalifa_sans_analogie_avec_jebel_ali` : l'ancien vérifiait `apply_proxy_ports`, retiré par la décision de l'auteur ; le nouveau échoue sur l'ancien code (`apply_proxy_ports` existe) et passe sur le nouveau |

### 14.2 Constats faits en chemin

- **L'historique répète un passage chaque jour.** Relevé du site (`/economic/api/macro/quant/ports/history`, 08/12) :
  Khalifa à 47,1 du 26/11 au 01/12, le même passage radar tant que la fenêtre de 7 jours le garde. Une moyenne sur les
  jours de l'historique compterait ce passage six fois : l'estimation compte les passages par date d'acquisition, d'où
  le champ `passes` ajouté à chaque relevé. **Les relevés antérieurs au déploiement n'en portent pas** : estimations
  et écarts partent vides et se remplissent au rythme des passages (3 passages au moins, soit quelques jours pour un
  port vu chaque jour, environ 24 jours pour un port vu une fois par cycle de 12 jours). Je n'ai pas reconstitué les
  passages anciens à partir des valeurs répétées : deux passages successifs de même valeur s'y confondraient.
- **AIS relevé le 08/12** (`/economic/api/macro/quant/ports/overview`, balayage de 13:42 UTC) : 12 ports comptés sur
  19, soit 47,5 % de la capacité sourcée (48 % à l'affichage) ; sans position reçue : Jebel Ali, Khalifa, Ningbo,
  Shanghai, Djibouti, Busan, Kaohsiung. Le total AIS de ce jour est donc **partiel et non représentatif** au sens de la
  décision (deux tiers des ports et de la capacité) : le Quant-Lab le dit.
- Le seuil des deux tiers est un choix de construction (S6), pas une valeur de l'auteur : il est nommé
  (`AIS_MIN_SHARE`), publié dans `ais_summary.min_share` et décrit dans la méthodologie ; à revoir si l'auteur en
  décide autrement.
- Khalifa n'avait plus de valeur « proxy » le 07/12 (§ 7.4) ; la configuration restait en place et se serait
  appliquée au premier balayage sans passage radar sur Khalifa avec Jebel Ali mesuré.

### 14.3 Entrées du Trade-Bot : pas de bascule

L'indice d'activité, la tension du fret et l'Oracle lisent la valeur publiée de la méthode radar (`method == 'sar'`) et
`global_index` ; l'historique garde `ports` (radar mesuré seulement). Ni l'estimation, ni l'écart, ni l'AIS n'y
entrent ; la valeur « proxy » de Khalifa n'y entrait pas non plus (méthode `proxy`). Les tests de garde le vérifient :
l'historique et l'indice sont identiques avant et après. Pas de bascule.

### 14.4 Preuves et ce qui n'a pas été vérifié

Tests écrits d'abord, lancés sur l'ancien code (l'arbre de S5), puis sur le nouveau :

| Fichier | Tests | Ancien code | Nouveau code |
|---|---|---|---|
| `economic/tests/test_port_ais_estimates.py` | 10 | 9 échecs, chacun sur le défaut visé (`ais_ships_moored` présent, aucune clé `ais` ni `ais_summary`, Khalifa à 80,0 par analogie avec Jebel Ali, aucune `variation`, aucun `passes` dans l'historique) ; la garde passe (historique et indice inchangés) | 10 passent |
| `static/js/tests/quantlab_ports_ais.test.js` | 6 | 6 échecs | 6 passent |
| `economic/tests/test_port_occupancy.py` (test de Khalifa remplacé) | 1 | échoue | passe |

Sur l'arbre qui réunit S5, S6 et S7 : modules touchés ou lecteurs des fichiers changés (`economic`, `satellite`, `ia`,
`geopolitical`, `weak_signals`, `osome`, `relations`, `rss`, `Flask/economic/tests`) 2 005 réussis et 34 sautés ; trois
fichiers du Trade-Bot qui lisent les tâches planifiées, 18 réussis ; Node : 254 sur 254 ; flake8 de la CI : propre.
Suite Python complète : § 15.4.

Doublures : Redis en mémoire, moteur de mesure remplacé par des valeurs fixes, relevé AIS à la forme de `ais_publish`.
Elles prouvent la logique, pas les comptes réels. Contrôle sur le serveur, après le déploiement et un balayage des
ports (lecture seule) :

```bash
curl -s https://geopolanalytics.fr/economic/api/macro/quant/ports/overview | python3 -c "import sys,json; d=json.load(sys.stdin); print(json.dumps(d.get('ais_summary'), ensure_ascii=False)); [print(c, (p.get('ais') or {}).get('status'), (p.get('ais') or {}).get('reason'), p.get('estimate'), p.get('estimate_reason'), p.get('variation'), p.get('variation_reason')) for c,p in (d.get('ports') or {}).items()]"
```

Attendu : `ais_summary` avec `ports_counted`, `ports_missing` (raison `no_positions` pour les ports sans réception),
`coverage_ports`, `coverage_teu`, `partial`, `representative` ; chaque port avec `ais` (`counted` ou `absent` et sa
raison) ; `estimate` et `variation` à `None` avec `too_few_passes` les premiers jours (normal, 14.2).

Non vérifié :
- le comportement sur le site (S6 n'est pas déployé) ;
- le délai réel avant les premières estimations, qui dépend des passages de Sentinel-1 sur chaque port.

---

## 15. Compte rendu de S7 — 08/12/2026

Décision Q11 de l'auteur (08/12/2026) : un critère sans mesure est inconnu, pas d'insight. S7 l'applique à l'analyse
croisée de DS_Agent (`cross_analyzer.py`), puis à ce qui en découle : le brief et le détecteur émergent.

### 15.1 Ce qui change

| Fichier | Effet |
|---|---|
| `DS_Agent/cross_analyzer.py` | Chaque critère lit une mesure ou rien (`_measure` : clé absente, `None`, booléen, texte ou NaN ne sont pas des mesures) ; ET et OU à trois valeurs (vrai, faux, inconnu) : un insight n'est émis que si ses critères mesurés l'établissent. Les chiffres géopolitiques du snapshot, mondiaux, entrent sous un nom `_global` et ne servent qu'aux critères « faible » (un total mondial borne la part d'un sujet, il ne la désigne pas) ; aucun sujet ne reçoit le décompte mondial des conflits. La corroboration ne compte que le prix de la matière du sujet et les alertes de flux qui nomment le sujet. `last_coverage` : pour chaque détecteur, les sujets évalués, les sujets non évaluables et les indicateurs manquants. Description de la suraccentuation : les valeurs mesurées, au lieu de « décès True » |
| `DS_Agent/daemon_analyzer.py` | `_cross_state` : le brief dit ce que l'analyse croisée a pu évaluer. « Analyse croisée non évaluée : indicateurs absents (…) » quand aucun critère n'avait de mesure ; « Aucune corrélation détectée parmi les critères évaluables », suivi des indicateurs manquants, quand certains l'étaient ; « non exécutée » ou « en échec (raison) » sinon. Le brief de secours ajoute « Analyse croisée non évaluée » dans ces cas |
| `DS_Agent/emergent_detector.py` | La valeur SDR précédente absente n'est plus fabriquée (90 % de la valeur courante, soit +11 % à chaque cycle) ; la combinaison SDR + thermique + zone sans couverture n'est évaluée que sur des valeurs mesurées |
| `templates/methodology.html` | § 5.2 : carte « Cross-analysis: measured, false or unknown » ; ligne du Journal des méthodes |
| `Flask/modules/ia/tests/test_ds_agent_cross_truth.py` | 14 tests, dont 3 gardes ; placés sous `Flask/modules` pour que la CI les exécute (les tests de `DS_Agent/` n'y sont pas) |

### 15.2 Constats faits en chemin

- **Le brief DS_Agent n'atteint pas le Trade-Bot.** Le démon écrit dans Redis `omega:ds_agent_report` un objet qui porte
  `brief_fr`, puis l'envoie à `/api/omega/ds-agent-report`, dont la route **réécrit la même clé** avec
  `{report, source, timestamp, received_at}` seulement. `decision_framework._build_causal_intelligence` lit
  `brief_fr` : il reçoit une chaîne vide, publiée `available: True` (règle 5). Relevé sur le site le 08/12/2026 à
  19:54 UTC (`/api/omega/situation`) : la clé ne porte que `received_at`, `report`, `source` et `timestamp`. Le moteur
  algorithmique ne lit pas ce brief ; le moteur LLM le reçoit vide, dans le dossier. **Corriger ce canal ajoute une
  entrée au moteur LLM seul** : décision de l'auteur (question Q12 ci-dessous), non corrigé ici. L'énoncé de Q11
  (« lu par le Trade-Bot ») était donc inexact : je l'avais écrit sans avoir suivi la clé jusqu'au bout.
- **Les quatre détecteurs n'ont, aujourd'hui, presque rien à évaluer.** Le snapshot réel ne porte ni `local_conflicts`,
  ni `change_24h`, ni `thermal_anomalies` ; `_detect_divergence` lit une liste `indices` que l'extraction ne lui
  transmet pas ; la corroboration lit `commodities`, jamais transmis. Et la recherche RAG d'un cycle rend au plus
  3 extraits par domaine, 4 domaines dans `daemon_config.json` : 12 extraits, moins que les 15 qu'exige la
  suraccentuation sur un seul sujet. Le brief en ligne du 08/12 à 19:54 UTC dit « Aucune corrélation croisée » :
  c'était l'état d'une analyse qui ne pouvait rien trouver. Désormais le brief le dit.
- **L'ancien défaut de Q11 était latent** : avec 12 extraits au plus dans le démon, et 9 par `agent.py
  --cross-analysis` (3 domaines par défaut dans `rag_bridge.search_rag_domains`), la suraccentuation (15 articles sur
  un sujet) ne pouvait pas se déclarer, tant que la recherche RAG rend au plus `max_results` extraits par domaine. Les
  autres défauts (décompte mondial attribué au sujet, matières étrangères au sujet) étaient latents eux aussi : leurs
  clés n'existent pas dans le snapshot réel. S7 corrige donc des défauts qui ne se manifestaient pas, et le brief, qui,
  lui, disait faux.
- `emergent_detector._detect_combination_patterns` lit aussi `thermal_anomalies`, absent du snapshot : la combinaison ne
  se déclarait pas, malgré la hausse SDR fabriquée. Corrigé quand même : la valeur fabriquée aurait suffi le jour où la
  clé thermique existerait. Le reste du détecteur émergent n'est pas revu ici (prix des matières lus avec
  `.get('change_percent', 0)`, sans faux positif possible au seuil de 20 %).
- La méthodologie (§ 5.2) annonce un cycle de 10 minutes ; la tâche Celery `ds-agent-cycle` est planifiée toutes les
  3 heures (`celery_app.py` : minute 0, heure `*/3`), et la docstring de `ds_agent_tasks.py` dit 30 minutes. Non corrigé
  ici, hors de la méthode changée.

### 15.3 Entrées du Trade-Bot : pas de bascule

S7 change le texte du brief DS_Agent, pas ce que reçoivent les moteurs : `brief_fr` arrive vide au cadre de décision
(15.2), et aucun autre consommateur du Trade-Bot ne lit les insights. Le brief est aussi indexé dans le domaine RAG
`intelligence` ; aucun module du Trade-Bot ne lit ce domaine : la seule recherche RAG du Trade-Bot, celle de l'arbitre
v2 (`arbiter_v2.search_precedents`), interroge `economic`, `conflict` et `rss` (lecture du code, 08/12). Pas de
ligne de bascule, donc. Si l'auteur répare le canal (Q12), la bascule se date à ce moment-là, pour le seul moteur qui lit
le brief ou pour les deux : c'est l'objet de la question.

### 15.4 Preuves et ce qui n'a pas été vérifié

Tests : `Flask/modules/ia/tests/test_ds_agent_cross_truth.py`, 14 tests. Sur l'ancien code : **11 échouent**, chacun
sur le défaut visé (insight émis sans mesure, « décès True », attribut `last_coverage` absent, « Mali » déclaré
sous-couvert sur la foi de totaux mondiaux, corroboration par trois matières étrangères au sujet, « Aucune corrélation
détectée » dans le prompt, brief de secours muet, alerte « SDR online +11.1 % ») ; les **3 gardes passent** (corroboration
mesurée, insight trouvé cité, combinaison SDR mesurée). Sur le nouveau code : 14 passent. Tests existants du brief
(`ia/tests/test_llm_routes.py`, `test_ollama_cloud.py`) : passent. Suites des modules touchés et Node : § 14.4 ; flake8 de
la CI : propre. Suite Python complète sur l'arbre qui réunit S5, S6 et S7 (mêmes répertoires que la CI, 33 min 39 s) : **4 917
réussis, 67 sautés, 1 échec**, le test du Trade-Bot qui lit l'horloge réelle (§ 12.3,
`test_position_prices.py::test_the_v1_engine_does_not_stop_out_on_yesterday_close_once_the_market_is_open`) ; aucun
des trois lots ne touche ce code. Elle vaut aussi pour S5, dont la suite avait été arrêtée à 86 % (§ 13.3).

Doublures : le snapshot reprend la forme des réponses d'`IndicatorsClient.get_geopolitical()` ; elles prouvent la
logique, pas les données du serveur. Contrôle sur le serveur, après déploiement et un cycle DS_Agent (lecture seule) :

```bash
curl -s https://geopolanalytics.fr/api/omega/situation | python3 -c "import sys,json; r=(json.load(sys.stdin).get('ds_agent_report') or {}); print(sorted(r)); print(str(r.get('report'))[:600])"
```

Attendu : un brief qui dit l'analyse croisée « non évaluée » ou « aucune corrélation parmi les critères évaluables »,
avec les indicateurs manquants, au lieu de « aucune corrélation ». Les journaux du worker `llm` donnent le bilan :

```bash
systemctl list-units --type=service | grep -iE 'geopol|celery'
```

puis, avec le nom du service qui sert la file `llm` :

```bash
sudo journalctl -u <service du worker llm> --since "-4h" | grep -E "\[Daemon\]   Cross|Cross analysis error" | tail -5
```

Non vérifié :
- le comportement sur le site (S7 n'est pas déployé) ;
- le nombre d'extraits réellement rendus par `/api/rag/search` (lu dans le code : `max_results` = 3 par domaine) ;
- le contenu de `flux.alerts` dans le snapshot réel : la corroboration le lit tel quel ;
- `agent.py --cross-analysis` (outil en ligne de commande) n'est pas essayé ; il appelle le même `analyze`.

Question à l'auteur : Q12 (§ 8.4).

---

## 16. Compte rendu de S8 (0.9, EUMETView) — 08/12/2026

Décision Q9 de l'auteur (§ 8.4) : intégrer EUMETView. S8 ajoute au panneau satellite les points chauds de Sentinel-3A
et 3B (SLSTR) et de MTG (FCI), lus sans clé sur le WFS d'EUMETView et servis à part de FIRMS. Aucune entrée d'OMEGA ni
du Trade-Bot ne change.

### 16.1 Ce qui change

- **Service** `services/eumetview_frp_service.py`. Il lit les trois couches WFS : `copernicus:sentinel3a_slstr_level2_frp`,
  `copernicus:sentinel3b_slstr_level2_frp` et `mtg_fd:frp`. Chaque détection garde son satellite, son heure
  d'observation, sa puissance radiative (MW) et l'incertitude publiée, la confiance publiée, le canal (SLSTR) et les
  températures de brillance. Une valeur non publiée vaut None, jamais 0. Chaque satellite a son statut : succès,
  nombre, raison, dernière observation, plafond atteint. Un résultat partiel est dit (`partial`). Une emprise
  entièrement hors du disque de MTG est refusée sans requête. Le cache de 5 min ne garde que les succès complets.
  Fenêtres : 24 h pour SLSTR (48 h au plus) et 1 h pour MTG (3 h au plus).
- **Routes** `routes_eumetview.py`, enregistrées par `init_satellite` :
  - `/satellite/api/eumetview/frp?product=slstr|mtg&bbox=…&hours=…`, de même forme que `/firms/active` ;
  - `/satellite/api/eumetview/health`, qui donne la dernière observation servie dans le monde par couche, avec son âge.
- **Catalogue** (type `eumetview_frp`, attributions Copernicus et EUMETSAT) :
  - `eumetview_slstr_frp` : départ au zoom 3, points dessinés sur un canevas ;
  - `eumetview_mtg_frp` : départ au zoom 5, statut `demonstration`.
- **Panneau** (`satellite.js`, `v=12`), chargeur `loadEUMETViewFRPLayer` :
  - points colorés par classe de puissance, gris quand la puissance n'est pas publiée ;
  - fenêtre d'information : puissance ± incertitude, heure UTC, confiance publiée, canal, « feu, torchère ou volcan » ;
  - attribution servie, avec l'année ;
  - messages : un échec dit sa raison, un satellite en échec est nommé ; le plafond atteint et le statut
    « démonstration » sont dits ; une emprise hors du disque donne un avertissement, pas une erreur ; zéro détection ne
    dit jamais « aucun feu ».
- **Méthodologie** : une carte « Hotspots from European Satellites (Sentinel-3, MTG) » au § 1.3, la phrase sur les
  couches qui passent par le serveur et une ligne du Journal.
- **Pas fait ici** :
  - la série distincte, qui relève de 0.2 b et attend Q1b ;
  - le contrôle croisé FIRMS / SLSTR, qui relève de 0.6 ;
  - la couche sur `/map`, qui relève de 3.6.

### 16.2 Constats faits en chemin (essais sur le WFS réel, 08/12/2026)

1. **L'heure d'observation est `Datetime`, pas `time`**. Vérification par l'angle zénithal solaire, recalculé pour chaque
   détection et comparé au `SZA` publié. Écart moyen avec `Datetime` : 0,06 à 0,10°. Avec `time` : 0,6 à 11,4°.
   - `time` précède `Datetime` de 98 à 102 min, soit une orbite, pour 6 149 détections sur 7 606 (S3A 2 120 sur
     2 939, S3B 4 029 sur 4 667) ; pour les autres, il la suit de 5 min au plus.
   - Conséquence d'un filtre sur `time` seul : la fenêtre aurait perdu les observations de la dernière orbite, et compté
     des observations antérieures.
   - Le service demande `time` élargi de 110 min, puis compte sur `Datetime`.
2. **Ordre des axes du BBOX** :
   - sans `'EPSG:4326'`, l'emprise est lue en latitude, longitude : demandée en longitude 10 à 40° et latitude −20 à
     10°, elle est revenue en longitude 6,4 à 7,7° et latitude 10,0 à 11,8° ;
   - avec `'EPSG:4326'`, la lecture est correcte (longitude 22,7 à 28,1°, latitude −4,2 à 9,7°). Le service le donne
     toujours.
3. **Tri** : `sortBy=time D` est honoré. `sortBy=Datetime D` est accepté sans erreur mais rend le même ordre.
   - **Défaut introduit puis corrigé avant le commit** : la première version de la santé prenait la première
     détection du dernier granule, et annonçait S3A à 16:51 au lieu de 17:30.
   - La santé lit maintenant les granules des 110 minutes (15 pour MTG) qui précèdent le dernier, et garde
     l'observation la plus récente. Le test vu en échec sur la première version est dans la suite.
4. **Confiance SLSTR** : elle vaut 0 pour 147 détections (S3A) et 373 (S3B), sans lien avec le jour, la nuit ou le
   canal. Le WFS n'en documente pas le sens. Elle est publiée telle quelle, jamais interprétée, et ne sert pas à la
   couleur : les points sont colorés par la puissance.
5. **Producteur de la couche MTG** : les capacités du WFS ne le nomment pas. La mention « LSA SAF, démonstration »
   reprend le § 7.5. Elle reste à confirmer.
6. **Nature des points** : la description d'EUMETSAT précise qu'un point chaud SLSTR peut être un feu, une torchère de
   gaz ou un volcan. Le panneau dit donc « point chaud », pas « feu ».
7. **Délais et volumes mesurés** (santé à 20:55 UTC) :
   - âge de la dernière observation servie : S3A 206 min, S3B 88 min, MTG 18 min ;
   - SLSTR : 7 297 détections dans le monde en 24 h (S3A 2 537, S3B 4 760) ; 1 505 en Afrique centrale (10 à 40° E,
     20° S à 10° N) ;
   - MTG, de nuit : 92 détections en une heure sur 10 à 40° E et 15° S à 5° N ; 7 525 en une heure sur le disque
     entier.
8. **Tests existants mis à jour** : deux tests du catalogue (`test_layer_catalog_zoom.py`) énumèrent toutes les
   couches servies et leurs plages. Les deux nouvelles couches y sont ajoutées (42 couches) ; aucune assertion n'est
   relâchée.

### 16.3 Entrées du Trade-Bot : pas de bascule

Aucune. Ces détections n'alimentent ni OMEGA ni le Trade-Bot. Seule la série de 0.2 b le fera, après la décision Q1b,
datée et appliquée aux deux moteurs.

### 16.4 Preuves et ce qui n'a pas été vérifié

**Tests**
- `tests/test_eumetview_frp.py` (28 tests) : sur l'ancien code (`8766fac`), erreur de collecte, le module est absent ;
  sur le nouveau code, 28 passent.
- `static/js/tests/satellite_eumetview.test.js` (9 tests) : sur l'ancien code, 9 échouent (aucune requête, aucun
  message) ; sur le nouveau, 9 passent.
- Suite du module satellite : 132 réussis. Tests Node : 263 réussis. flake8 de la CI : propre.
- Démarrage du module : `init_satellite`, sur une application Flask de test, enregistre les deux routes.
- Suite Python complète sur l'arbre de S8 (`9e29cec`, 34 min) : **4 945 réussis, 67 sautés, 1 échec**. L'échec est
  le test du Trade-Bot qui lit l'horloge réelle (§ 12.3,
  `test_position_prices.py::test_the_v1_engine_does_not_stop_out_on_yesterday_close_once_the_market_is_open`), même
  cause, hors module ; aucun autre échec.

**Essais sur la source réelle** : le service a été lancé contre le WFS réel ; ses sorties sont au § 16.2. Doublures :
la fausse API reproduit le comportement mesuré ; elle prouve la logique, pas les données. Contrôle sur le site après
déploiement : commandes du § 8.6.

**Non vérifié**
- l'affichage dans un navigateur (canevas Leaflet, attribution, fenêtres d'information) : le site ne sert pas encore
  ce code ;
- l'accès sortant du serveur à `view.eumetsat.int` : la commande de santé du § 8.6 le dira ;
- la tenue du WFS d'EUMETView en charge : c'est un service de visualisation sans engagement de service (§ 7.5). Le
  cache de 5 min et les départs aux zooms 3 et 5 limitent les appels ;
- le producteur de la couche MTG (point 5) et le sens d'une confiance SLSTR à 0 (point 4).

---

## 17. Compte rendu de S9 (0.6, santé des sources) — 08/12/2026

Défaut B6 (§ 2) : la ligne « NASA GIBS (18) · NASA FIRMS (✓) · Copernicus (5) » comptait des couches déclarées, et le ✓
de FIRMS restait vert pendant que FIRMS ne renvoyait rien. S9 remplace ces comptes par la santé mesurée de chaque source.
Aucune entrée d'OMEGA ni du Trade-Bot ne change.

### 17.1 Ce qui change

- **Diagnostics** `source_health.py`, testés sans Flask, Redis ni réseau. États : `ok`, `partial`, `failed` (avec sa
  raison), `unknown` (rien de mesuré, avec sa raison), `not_configured`. Les âges sont publiés tels quels : aucun seuil
  inventé n'en fait un état ; seul compte le délai habituel de chaque produit GIBS, relevé à son intégration (S5).
  - **FIRMS** : lu dans la grille mondiale (`map:firms:grid`, recalculée toutes les 30 min), sans appel à FIRMS (la
    clé a un quota). Pour chaque satellite : succès, compte sur 24 h (absent si le satellite est en échec, jamais 0),
    raison, dernière acquisition et son âge. L'échec du dernier calcul (`map:firms:status`) est dit, même quand une
    grille plus ancienne est conservée : l'état devient `partial`, avec l'âge de la grille. Une grille calculée avant
    cette mesure le dit (« grille calculée avant la mesure par satellite ») au lieu d'une date fausse.
  - **EUMETView** : la santé par couche de S8 (Sentinel-3A, 3B, MTG), une couche muette nommée.
  - **GIBS** : pour chaque couche GIBS du catalogue, la date servie est lue sur GIBS (sondes en parallèle, cache du
    service). Sont comptées et nommées : les séries en retard ou arrêtées, les couches sans image, les images non
    vérifiées.
  - **Copernicus** : jeton du serveur valide ou non, avec son âge et le temps qui lui reste ; issue du dernier
    renouvellement. Le jeton ne sort jamais du serveur. Les tuiles, demandées par le navigateur, ne sont pas mesurées :
    la réponse le dit.
- **Route** `routes_sources_health.py` : `/satellite/api/sources/health`, cache de 5 min ; EUMETView et GIBS sondés en
  même temps.
- **Grille FIRMS** (`firms_grid.py`) : `latest_by_satellite` ajouté ; `acq_latest` calculé sur toutes les cellules,
  avant le plafond d'affichage (constat 2).
- **Jeton Copernicus** (`yolo_tasks.py`) : chaque renouvellement laisse une trace (`sat:cdse:status`, 24 h) : succès,
  ou raison sans secret (`credentials_missing`, nom de l'exception et code HTTP, par exemple `HTTPError 401`).
- **Santé EUMETView** (`eumetview_frp_service.py`) : les trois couches sont interrogées en parallèle (constat 5).
- **Panneau** (`satellite.js`, `v=13`) : `loadSourceHealth` lit la route. Chaque source montre un point coloré,
  « libellé : état » et, au survol, son détail (satellites, âges, raison, heure de la mesure). Une santé illisible
  affiche « Santé des sources non disponible (raison) », sans aucune source présentée comme saine.
- **Méthodologie** : carte « Health of the sources, as measured » au § 1.12 et une ligne du Journal.
- **Pas fait ici** : le contrôle croisé FIRMS / SLSTR (lot suivant). Méthode prévue : dans la tâche FIRMS, part des
  détections SLSTR des 24 h tombant dans une cellule FIRMS de 0,5° (toutes les cellules, avant le plafond), et
  réciproquement. Elle sera publiée avec ses comptes et sa méthode, sans seuil de verdict.

### 17.2 Constats faits en chemin

1. **Le site répond « succès » sans aucun feu.** `/satellite/api/firms/grid` (ancien code, 08/12 vers 20:30 UTC) rend
   `success: true`, `count: 0`, et dans ses métadonnées `status: error`, `reason: empty`. La ligne d'état de l'ancien
   panneau affichait FIRMS ✓ au même moment. S1, non déployé, traite la grille ; S9, la ligne d'état.
2. **Dernière acquisition FIRMS datée trop tôt.** `acq_latest` était calculé après le plafond de cellules, qui garde
   les cellules de plus forte puissance totale. La cellule la plus récente, souvent petite, pouvait en être écartée, et
   la grille se datait alors de plusieurs heures trop tôt. Le test le montre sur l'ancien code : `'2026-12-08 01:30'` au
   lieu de `'2026-12-08 13:42'`. La valeur entre dans le journal de la tâche et dans les métadonnées lues par le globe
   (`globe3d.js`, qui la garde sans l'afficher).
3. **Le renouvellement du jeton Copernicus ne laissait aucune trace d'échec.** Un refus (identifiants révoqués, 401)
   laissait seulement expirer le jeton. On ne pouvait pas distinguer un échec d'un jeton pas encore demandé. La trace
   `sat:cdse:status` le permet.
4. **Tuiles Copernicus non mesurables par le serveur.** Le navigateur les demande directement à Sentinel Hub avec le
   jeton. Le serveur ne voit donc ni leurs refus ni le quota consommé. La santé le dit au lieu de le supposer. Le proxy
   des tuiles (2.1) le rendra mesurable.
5. **Durée de la première mesure** (essai du 08/12, sources réelles, depuis le conteneur de travail) :
   - EUMETView : 9,2 s en série, 4,5 s en parallèle ; la couche MTG du disque entier prend 3,9 s à elle seule
     (2 829 détections) ;
   - GIBS : 2,8 s pour 22 couches, en parallèle ;
   - les lectures Redis ajoutent 4,3 s chacune dans le conteneur, où Redis n'existe pas : c'est le délai de connexion,
     pas le site.
   La route passait 22 à 27 s dans le conteneur, dont environ 17 s d'attente de Redis. Le délai de gunicorn est de
   180 s.
6. **Mesure sur les sources réelles** (même essai) : EUMETView `ok`, avec S3A à 218 min, S3B à 100 min et MTG à
   21 min ; GIBS `ok`, avec 22 couches vérifiées, aucune en retard, aucune sans image ; FIRMS `failed` (« clé NASA
   FIRMS absente du serveur ») ; Copernicus `not_configured`. Les deux derniers états sont ceux du conteneur, sans clé
   ni identifiants.

### 17.3 Entrées du Trade-Bot : pas de bascule

Aucune. La santé des sources est un affichage et une route de contrôle ; `acq_latest` n'entre dans aucun calcul.

### 17.4 Preuves et ce qui n'a pas été vérifié

**Tests**, vus en échec sur l'ancien code (`9e29cec`), puis passants :
- `tests/test_source_health.py` (20 tests). Sur l'ancien code, les 20 échouent :
  - `test_the_latest_acquisition_counts_the_cells_beyond_the_display_cap` sur le défaut réel
    (`'2026-12-08 01:30' == '2026-12-08 13:42'`) ;
  - `test_the_grid_keeps_the_latest_acquisition_of_each_satellite` sur `KeyError: 'latest_by_satellite'` ;
  - les trois tests du jeton Copernicus faute de trace du renouvellement ;
  - les 15 autres parce que le module `source_health` et la route sont absents.

  Sur le nouveau code, les 20 passent.
- `static/js/tests/satellite_source_health.test.js` (4 tests) : sur l'ancien code, 4 échouent (la ligne compte des
  couches et montre FIRMS ✓) ; sur le nouveau, 4 passent.
- Module satellite : 152 réussis ; avec les tests voisins (ports, figures des rapports, DS_Agent) : 214. Tests Node :
  267 réussis. flake8 de la CI : propre.

**Doublures** : grille, trace d'échec, jeton, service GIBS et service EUMETView sont simulés dans les tests ; ils
prouvent la logique, pas les données. L'essai du constat 6 a utilisé EUMETView et GIBS réels. Contrôle sur le site
après déploiement : commande du § 8.6.

**Non vérifié** :
- l'affichage dans un navigateur (couleurs, infobulles) : le site ne sert pas encore ce code ;
- le contenu réel de `map:firms:grid`, `map:firms:status`, `sat:cdse:token` et `sat:cdse:status` sur le serveur :
  la commande du § 8.6 le montrera ;
- la durée de la première mesure sur le serveur, où Redis répond : de l'ordre de 5 s attendus d'après le constat 5,
  non mesurés là-bas.

---

## 18. Compte rendu de S10 (0.6, contrôle croisé FIRMS / SLSTR) — 08/12/2026

FIRMS (VIIRS de NOAA-20 et NOAA-21) et SLSTR (Sentinel-3A et 3B) étaient servis côte à côte sans jamais être comparés.
Une source qui perd un satellite ou dérive ne se voyait que dans son propre compte. S10 compare les deux sources à chaque
grille FIRMS. Aucune entrée d'OMEGA ni du Trade-Bot ne change.

### 18.1 Ce qui change

- **Calcul** `cross_check.py`, sans Flask, Redis ni réseau. Il opère sur les 24 dernières heures de chaque source, dans
  les cellules de 0,5° de la grille, toutes cellules comptées (avant le plafond d'affichage). Il compte :
  - la part des détections SLSTR situées dans une cellule où FIRMS a au moins une détection retenue ;
  - la part des détections FIRMS retenues situées dans une cellule où SLSTR a au moins une détection ;
  - les cellules vues par les deux sources, par FIRMS seul, par SLSTR seul.

  Les détections FIRMS sont celles que la grille retient : la confiance faible en est écartée. Toutes les détections
  SLSTR comptent, leur confiance n'étant pas documentée (§ 16.2). Seule compte la même cellule, sans ses voisines, et
  la méthode le dit. Aucun seuil ne juge les parts.

  Une source en échec ou sans détection rend le contrôle absent, avec sa raison : aucune part, jamais 0. Un satellite
  en échec ou un plafond atteint le rend partiel, et la raison est donnée.
- **Grille** (`firms_grid.py`) :
  - `build_world_grid(service, slstr_service=…)` lit SLSTR sur le monde et 24 h ; zéro détection sur le monde y est
    un échec ;
  - le résultat va dans `metadata.cross_check` ;
  - un échec d'EUMETView laisse la grille intacte et le dit ;
  - `detection_position` et `cell_key` sont partagées par la grille et le contrôle.
- **Tâche** `fetch_firms_snapshot` : elle passe le service EUMETView et écrit la mesure dans son journal.
- **Santé des sources** : le contrôle est recopié tel quel dans l'entrée FIRMS. Il ne change pas l'état de FIRMS. Une
  grille plus ancienne le dit (« grille calculée avant le contrôle croisé »).
- **Panneau** (`satellite.js`, `v=14`) : le détail de FIRMS donne les deux parts, avec leurs comptes, et le caractère
  partiel ; un contrôle absent affiche « non disponible (raison) » et aucun pourcentage.
- **Méthodologie** :
  - carte « FIRMS and Sentinel-3 Compared » au § 1.3, avec la mesure du 08/12 ;
  - mention dans la carte de santé du § 1.12 ;
  - une ligne du Journal.

### 18.2 Constats faits en chemin (essai sur données réelles, 08/12/2026 vers 21:14 UTC)

1. **Les fichiers publics « Global_24h » de FIRMS couvrent plus de 24 h.** À 21:14 UTC le 08/12 :
   - NOAA-20 : 91 047 détections, du 07/12 00:00 au 08/12 17:53 ;
   - NOAA-21 : 89 334 détections, du 07/12 00:32 au 08/12 18:36.

   Le système lit l'API sur 24 h glissantes (S1) et n'est pas concerné. L'essai a filtré les fichiers sur la fenêtre de
   SLSTR : 105 421 détections, dont 12 414 de confiance faible écartées, soit 93 007 retenues (NOAA-20 47 044, NOAA-21
   45 963).
2. **Mesure** (même fenêtre de 24 h, 07/12 21:14 → 08/12 21:14 UTC) :
   - SLSTR : 7 556 détections (S3A 2 796, S3B 4 760) dans 1 750 cellules ;
   - FIRMS : 93 007 détections retenues dans 5 850 cellules ;
   - **93,5 %** des détections SLSTR (7 068) tombent dans une cellule FIRMS ;
   - **65,0 %** des détections FIRMS retenues (60 422) tombent dans une cellule SLSTR ;
   - cellules : 1 461 vues par les deux sources, 4 389 par FIRMS seul, 289 par SLSTR seul.

   Ces parts ne sont pas interprétées : la série dira ce qui est habituel. L'asymétrie est attendue (pixel de 375 m
   contre 1 km, passages à 01:30 et 13:30 contre 10:00 et 22:00, heure locale). Les 289 cellules vues par SLSTR seul
   (488 détections) n'ont pas été examinées une à une : torchères, latitudes élevées ou heures de passage, rien n'est
   établi.
3. **Durée** : la lecture de SLSTR sur le monde (deux couches, en série) a pris 11 et 19 s dans les deux essais. Elle
   s'ajoute à la tâche FIRMS, dont la limite est de 300 s (souple : 240 s).
4. **Test existant mis à jour** : `test_firms_grid.py` vérifiait l'appel `build_world_grid(service)` dans la tâche. Il
   vérifie maintenant l'appel avec le service SLSTR, `build_world_grid(service, slstr_service=EUMETViewFRPService())`.
   L'assertion est plus stricte, pas relâchée.

### 18.3 Entrées du Trade-Bot : pas de bascule

Aucune. Le contrôle est publié et affiché ; il n'entre dans aucun score.

### 18.4 Preuves et ce qui n'a pas été vérifié

**Tests** vus en échec sur l'ancien code (`a4c8789`), puis passants :
- `tests/test_cross_check.py` : 12 tests, qui échouent tous sur l'ancien code (module, champ des métadonnées, appel de
  la tâche et champ de la santé absents) et passent sur le nouveau ;
- `static/js/tests/satellite_source_health.test.js` : 2 tests ajoutés, qui échouent sur l'ancien code et passent sur
  le nouveau, avec les 4 de S9 ;
- module satellite et tests voisins : 226 réussis ; tests Node : 269 réussis ; flake8 de la CI : propre ; tests de la
  page de méthodologie (`investo_meter`) : 39 réussis.

**Essai sur données réelles** : le calcul de `cross_check.py` a été lancé sur SLSTR en direct (EUMETView) et sur les
fichiers publics de FIRMS, filtrés sur la même fenêtre (constats 1 et 2). Les doublures des tests prouvent la logique,
pas les données. Contrôle sur le site : commande du § 8.6.

**Non vérifié** :
- le passage par l'API FIRMS (pas de clé ici) : l'essai a lu les fichiers publics, qui servent les mêmes détections ;
- l'accès du worker Celery à `view.eumetsat.int` ;
- la durée de la tâche sur le serveur ;
- l'affichage dans un navigateur.

---

## 19. Compte rendu de S11 (0.7 WorldCover, 0.8 indices) — 08/12/2026

Deux façades du panneau : ESA WorldCover lisait une source morte et se disait « chargée » (B10) ; l'API des indices
tirait des NDVI de la couleur des tuiles (B8). La première couche revient sur une source vérifiée, la seconde dit
« non disponible ». Aucune entrée d'OMEGA ni du Trade-Bot ne change : aucune ne lisait l'une ou l'autre.

### 19.1 Ce qui change

- **WorldCover, source** (`services/worldcover_service.py`) : la carte de 2021 (version 2.0.0, CC BY 4.0) vient du
  Microsoft Planetary Computer. Le serveur enregistre la mosaïque filtrée sur cette version, puis demande une tuile
  témoin sur terre (région parisienne, zoom 9). Il ne donne l'adresse des tuiles que si cette tuile répond 200, est
  opaque et tient à 99 % au moins dans les couleurs de la légende officielle. Résultat gardé 6 h, échec gardé 10 min.
  Chaque échec dit sa raison (enregistrement refusé, identifiant illisible, tuile refusée, vide ou hors légende,
  source injoignable).
- **WorldCover, couche** (`layer_catalog.py`, `routes.py`) : type `pc_mosaic`, plage 6 / 14, plancher de la source à
  6 (`source_min_zoom`), millésime 2021 dans la fiche et l'attribution. `/api/layer-url/esa_worldcover` rend l'adresse
  vérifiée (type `xyz`), ou **503** `source_unavailable` avec « non disponible : raison ». Le navigateur lit les tuiles
  directement : le serveur (2 workers de 4 fils) ne les relaie pas. La CSP autorise
  `planetarycomputer.microsoft.com` dans `img-src` et ne nomme plus Terrascope.
- **Panneau** (`satellite.js`, `v=15`) : la couche n'est ajoutée qu'avec une adresse vérifiée (« carte de 2021,
  source vérifiée ») ; en échec, rien n'est ajouté et l'avertissement donne la raison. Aucune tuile n'est demandée sous
  le zoom 6, et le bandeau dit « la source ne sert aucune tuile sous le zoom 6 » au lieu de « peu lisible ».
- **Santé des sources** : WorldCover y entre, avec le résultat de la tuile témoin et le millésime de la carte.
- **Proxy WMS** : il reste pour les couches EOS (`connectors/eos_connector.py`). Une erreur n'en sort plus qu'avec le
  type de l'exception (502), jamais son texte.
- **Indices** (`services/indices_service.py`, routes `/api/indices/*`) : NDVI, NDWI, NDMI, statistiques, comparaison
  et rapport répondent **503** `not_available`, avec la raison : le serveur ne lit que des tuiles rendues en couleurs,
  sans bande proche infrarouge ni valeur physique, et aucune valeur n'est tirée d'une couleur. `/indices/available`
  dit qu'aucun indice n'est disponible, et pourquoi. La lecture des couches GIBS par leurs tables de couleurs
  officielles, en intervalles, reste au lot 3 (3.8). Les erreurs internes de ces routes ne donnent plus que le type de
  l'exception.
- **Méthodologie** : carte « Layers fetched from their providers » réécrite (WorldCover lu par le navigateur après le
  contrôle du serveur, millésime, plancher du zoom 6 ; aucun indice calculé) ; WorldCover dans la carte de santé ; deux
  lignes du Journal.

### 19.2 Constats faits en chemin

1. **Terrascope reste muet** : le 07/12, puis le 08/12 à 21:33 UTC (connexion fermée sans réponse). L'ancienne couche
   n'avait donc rien affiché depuis au moins deux jours, sous le message « Couche chargée (proxy) ».
2. **Essai du Planetary Computer** (08/12/2026, 21:32 UTC, depuis l'environnement d'essai) :
   - adresse vérifiée en 1,3 s (1,9 s au premier essai) ;
   - tuile témoin (9/259/176) et tuile au zoom 14 : 200, 65 536 pixels opaques, 100 % aux couleurs de la légende ;
   - zoom 5 : **400** (« below the minimum zoom level 6 ») : d'où le plancher de 6, au lieu du 5 de S2 (§ 10, F2) ;
   - lors du premier essai, les classes « bâti » ressortaient sur Paris, et une zone sans carte était transparente,
     jamais une couleur de classe.
3. **L'identifiant de mosaïque porte un horodatage** égal à l'heure d'enregistrement plus 24 h (mesuré : + 24,0 h). Une
   expiration à 24 h est probable, non vérifiée : le serveur renouvelle l'adresse toutes les 6 h.
4. **Le proxy WMS renvoyait le texte brut de l'exception**, adresse et paramètres compris (essai sur l'ancien code :
   `{"error": "https://source.example/wms?key=SECRET-PARAM : …"}`). Une clé passée dans l'adresse d'une couche serait
   sortie par là.
5. **L'API des indices était une façade entière** :
   - une tuile entièrement verte donnait un NDVI de 0,92 (« fraction de vert ») ;
   - des statistiques de couleurs étaient publiées comme des mesures, avec des étiquettes de « qualité » ;
   - la comparaison et le rapport appelaient des méthodes absentes (`compare_indices`, `generate_report`) et
     répondaient 500 ;
   - `/indices/available` déclarait les indices disponibles.
6. **L'outil d'indices de l'interface est inaccessible** : son panneau (`#indicesStatus`, titré « Indices Marché »)
   est caché, rien ne l'affiche, et son bouton appelle `satellitePanel.drawIndicesOnMap()`, qui n'existe pas. Le code
   JS qui l'accompagne (tracé de zone, histogramme, rapport) est mort. Retrait au lot 5, avec
   `services/indices_service_enhanced.py` (jamais importé) et la spécification `docs/openapi_spec.py` (jamais servie,
   elle décrit encore ces routes comme fonctionnelles).
7. **Tests existants mis à jour** :
   - `test_layer_catalog_zoom.py` attend 6 / 14 pour WorldCover, et compte `pc_mosaic` parmi les couches rendues à la
     demande ; les 6 couches restent vérifiées ;
   - `test_source_health.py` : la route reçoit une fausse source WorldCover et attend cinq sources.

### 19.3 Entrées du Trade-Bot : pas de bascule

Aucune. Ni WorldCover ni les indices n'entrent dans un score, d'OMEGA ou du Trade-Bot (recherche des appels dans le
dépôt : seuls le module satellite et son interface morte les appellent).

### 19.4 Preuves et ce qui n'a pas été vérifié

**Tests** vus en échec sur l'ancien code (`50cba85`), puis passants :
- `tests/test_worldcover.py` : 15 tests. Sur l'ancien code, ils échouent tous : service absent, couche de type `wms`,
  adresse du proxy rendue avec 200 au lieu de l'adresse vérifiée ou du 503, proxy qui rend 500 avec le texte de
  l'exception, santé sans WorldCover ;
- `tests/test_indices_not_available.py` : 8 tests. Sur l'ancien code, une tuile verte y donne un NDVI, les routes
  répondent 200 ou 500, et la liste se dit disponible ;
- `static/js/tests/satellite_worldcover.test.js` : 4 tests. Sur l'ancien code, ils échouent tous : couche WMS par le
  proxy, « chargée » sur une source en échec, bandeau « peu lisible », santé sans WorldCover ;
- module satellite : 187 réussis ; tests Node : 273 réussis ; flake8 de la CI : propre ; tests de la page de
  méthodologie (`investo_meter`) : 39 réussis.
- la commande du § 8.6 sur les indices, rejouée localement sans connexion : 503 et la raison.

**Essai sur données réelles** : constats 1 à 3. Les doublures des tests prouvent la logique, pas la source ; contrôle
sur le site : commande du § 8.6.

**Non vérifié** :
- l'accès du serveur de production au Planetary Computer ;
- la durée de vie réelle de l'identifiant de mosaïque ;
- l'affichage dans un navigateur, et l'effet de la CSP sur les tuiles ;
- les couches EOS, qui restent sur le proxy (aucune clé EOS ici).

---

## 20. Compte rendu de S12 (reste de 0.4, bornes des dates GIBS) — 08/12/2026

S5 avait fait le cœur de 0.4 : la date servie est lue sur GIBS et dite. Restaient les bornes du sélecteur de dates par
produit, et une lecture quotidienne partagée entre les workers. Aucune entrée d'OMEGA ni du Trade-Bot ne change.

### 20.1 Ce qui change

- **Début de chaque série** (`gibs_service.py`) : lu dans le domaine temporel que GIBS publie pour le produit
  (`DescribeDomains`, `…/1.0.0/{produit}/default/{jeu de tuiles}/all/all.xml`). Seul le début est pris ; la dernière
  date reste celle de l'image servie, lue par la HEAD de S5. Lecture faite une fois par jour et par produit, gardée
  dans Redis (`sat:gibs:domain:{produit}:{jeu}`, 24 h), donc partagée entre les workers. Elle est datée : une lecture
  de plus de 24 h, que le repli SQLite du cache peut encore servir, est relue. Un échec n'est pas gardé et donne sa
  raison (`first_date_reason`).
- **Date d'avant la série** : refusée avec le début de la série (« Aucune image GIBS pour le 01/06/2022 : la série
  commence le 10/02/2023 »), sans requête de tuile à GIBS.
- **Validation des dates** : la borne basse inventée du 08/05/2012, dite « début des archives MODIS de GIBS », est
  retirée, comme la borne haute « aujourd'hui ». Une date bien formée est gardée ; les bornes viennent de GIBS.
- **Routes** : `/api/layer-url/<couche>` et `/api/gibs/wmts-url/<produit>` portent `first_date` et
  `first_date_reason`. Le 500 de la seconde ne rend plus que le type de l'exception.
- **Panneau** (`satellite.js`, `v=16`) : chaque réponse d'une couche datée borne le sélecteur de dates et ceux de la
  comparaison (`min` : début de la série, `max` : dernière image servie). Une borne non lue reste vide, et l'info-bulle
  dit la période ou ce qui manque. `changeDate` et `setDateToday`, jamais appelées, sont retirées ; la première portait
  la borne du 08/05/2012.
- **Méthodologie** : carte des produits GIBS (§ 1.12) complétée ; une ligne du Journal.

### 20.2 Constats faits en chemin (essais du 08/12/2026, 21:35 à 21:45 UTC)

1. **`DescribeDomains`** répond en 0,2 à 0,4 s, en 400 à 1 000 octets (les capacités WMTS en font 6,4 Mo). Un produit
   inconnu répond 404 avec un rapport d'exception (« Invalid Layer »).
2. **Début des séries** des 18 couches datées du catalogue, lus par le service :
   - Aqua (couleurs naturelles, vapeur d'eau) : 03/07/2002 ; NDVI Aqua de 16 jours : 04/07/2002 ;
   - GHRSST (température de surface de la mer, glace de mer) : 01/06/2002 ;
   - VIIRS NOAA-20 : 05/01/2018 (couleurs, fausses couleurs, aérosols, bande jour/nuit, I5 jour et nuit, température de
     surface, neige) ; NDVI NOAA-20 de 8 jours : 22/09/2025 ;
   - VIIRS NOAA-21 : 10/02/2023 (couleurs, M11-I2-I1, I5 jour et nuit).

   Chaque série a des jours manquants (NOAA-20 : 4 coupures ; NOAA-21 : 8) : ils restent dits par la tuile (404, S5).
   Durée, depuis la session : 0,8 à 1,7 s par couche à froid (deux HEAD et la lecture du domaine), 24 s pour les 18 ;
   rien au second passage.
3. **Défaut de l'ancienne validation** : une date antérieure au 08/05/2012 était écartée et remplacée par la veille. Or
   Aqua et GHRSST sont servis depuis 2002 : demander le NDVI Aqua au 15/06/2005 affichait l'image de la veille.
   L'étiquette du panneau montrait la date servie, mais rien ne disait que la demande avait été écartée.
4. **GIBS sert le lendemain UTC** : à 21:40 UTC le 08/12, la dernière image servie (`default`) était du 09/12 pour
   l'Aqua en couleurs naturelles, la neige NOAA-20 et trois couches NOAA-21 (journée partielle). L'ancienne borne haute
   « aujourd'hui » écartait donc une date servie. La fin du domaine portait aussi le 09/12.
5. **Cache local** : sans Redis (environnement d'essai), chaque lecture du cache partagé tente une connexion (2 s au
   plus) avant le repli SQLite ; en production, Redis répond. Le cache des HEAD de S5 reste propre à chaque worker
   (10 min) : une HEAD de 0,2 s par produit, date et worker, coût mesuré au § 13.2 (I7).
6. **Tests** : les tests existants de `test_gibs_live_products.py` passent sans changement. Leur fausse session n'a pas
   de `get` : le début y est « non lu », avec sa raison, et rien d'autre ne change.

### 20.3 Entrées du Trade-Bot : pas de bascule

Aucune. Les dates des couches GIBS n'entrent dans aucun score.

### 20.4 Preuves et ce qui n'a pas été vérifié

**Tests** vus en échec sur l'ancien code (`afc9eba`), puis passants :
- `tests/test_gibs_first_date.py` : 13 tests. Sur l'ancien code : erreur d'import, puis, la fonction écartée, 13
  échecs de fond (champ `first_date` absent, message sans le début de la série, cache inconnu, date de 2005 ou du
  lendemain UTC remplacée par la veille, texte de l'exception rendu par la route GIBS) ;
- `static/js/tests/satellite_gibs_bounds.test.js` : 4 tests, dont 3 échouent sur l'ancien code (aucune borne). Le
  quatrième, qui vérifie qu'une couche sans date ne touche pas aux bornes, est un garde-fou : il passait déjà ;
- module satellite : 200 réussis ; tests Node : 277 réussis ; flake8 de la CI : propre ; tests de la page de
  méthodologie (`investo_meter`) : 39 réussis.

**Essai sur données réelles** : constats 1, 2 et 4, sur GIBS en direct. Les doublures des tests reprennent des réponses
réelles relevées le soir même ; elles prouvent la logique, pas ce que GIBS servira. Contrôle sur le site : § 8.6.

**Non vérifié** :
- la lecture du cache partagé sur le serveur (Redis de production) ;
- le comportement des sélecteurs de dates dans un navigateur (bornes `min` et `max`, info-bulle).

---

## 21. Compte rendu de S13 (2.1, 2.2, 2.4, tuiles Copernicus servies par le serveur) — 08/12/2026

Décision Q5 du 08/12 : Copernicus ouvert aux anonymes, avec un quota en tuiles réellement demandées. S13 ferme C1
(jeton exposé), C3 (quota en jetons), C4 (limite et cache des tuiles) et C5 (CSP). Aucune entrée d'OMEGA ni du
Trade-Bot ne change.

### 21.1 Ce qui change

- **Tuiles servies par le serveur** (`services/copernicus_tiles.py`, route
  `/satellite/api/copernicus/tile/<couche>/<z>/<x>/<y>`) : le serveur demande la tuile au service WMS de son
  instance, avec son jeton dans l'en-tête `Authorization`, la forme qu'emploient déjà la vérification du catalogue au
  démarrage et le balayage des ports. Le jeton ne sort jamais du serveur. Tuiles de 512 px, un niveau plus haut
  (`zoomOffset` −1) : même netteté qu'en 256 px, quatre fois moins de requêtes. L'emprise est calculée par le serveur
  depuis z/x/y : aucune taille ni emprise libre. Seuls les niveaux de la couche sont servis (z 9 à 13 pour une couche
  10–14 ; z 9 à 12 pour SWIR et l'humidité).
- **Cache disque de 24 h** (`cache/copernicus_tiles/`, hors du dépôt et des sauvegardes, qui ne prennent que les
  `*.db`) : une tuile déjà vue ne coûte plus rien. Taille plafonnée (`COPERNICUS_TILE_CACHE_MB`, 512 Mo par défaut) :
  les tuiles expirées puis les plus anciennes sont retirées toutes les 50 écritures.
- **Quota en tuiles demandées à Copernicus, après le cache** (Redis) : 120 par heure et par visiteur (compte
  connecté, sinon adresse IP ; pas de limite pour le superadmin) ; pour le site, 10 000 par mois par défaut, le quota
  officiel de requêtes d'un compte général (relevé le 08/12/2026), et une part du jour égale au reste du mois divisé
  par les jours restants, aujourd'hui compris. Une tuile est comptée avant l'appel, puis le compte est vérifié : deux
  demandes simultanées n'obtiennent pas toutes deux la dernière place. Un refus dit sa raison et l'attente (429,
  `Retry-After`). **Sans Redis, aucune tuile n'est demandée à Copernicus** (503, avec la raison) ; le cache reste
  servi. Avant, sans Redis, tout passait.
- **Au plus deux appels à Copernicus en cours par worker** : au-delà, refus immédiat (503, `Retry-After: 1`) plutôt
  qu'un fil de gunicorn bloqué (2 workers de 4 fils).
- **Jeton du serveur** (`TokenProvider`) : en mémoire, sinon dans Redis (`sat:cdse:token`, renouvelé par Celery), sinon
  un seul appel au service d'identité, sans les nouveaux essais et les attentes de l'ancien
  `_get_copernicus_token_with_retry`, qui tenaient un fil de gunicorn plusieurs secondes. Après un échec, la raison
  est redite pendant une minute sans nouvel appel.
- **Routes** : `/api/advanced/token` retirée. `/api/advanced/quota` donne les tuiles utilisées, la limite et le reste
  pour le visiteur, le jour et le mois, ou « non disponible » avec la raison (avant : « 10 restants » sans compteur).
  `/api/layer-url/<couche Copernicus>` donne l'adresse de la route des tuiles, ou 503 « Copernicus non configuré sur
  le serveur ». L'adresse de l'instance ne figure plus dans le catalogue ni dans `/api/layers`.
- **Limite et cache des images** (C4) : les tuiles Copernicus et le proxy WMS ont leur propre limite, 600 par minute et
  par IP (`rate_limit.hit`), au lieu des 100 de la limite générale ; une image servie garde son
  `Cache-Control: public, max-age=3600`. Un refus ou une erreur reste `no-store`.
- **CSP** (C5) : `script-src` permet `cdnjs.cloudflare.com` (GSAP) et `cdn.jsdelivr.net` (Chart.js), chargés par le
  gabarit commun. `img-src` et `connect-src` ne nomment plus les hôtes de Copernicus et de Sentinel Hub, que le
  navigateur ne contacte plus.
- **Aucun texte d'exception dans une réponse** (2.4) : le texte d'une exception de `requests` contient l'adresse
  demandée, et celle de l'API FIRMS porte la clé dans son chemin. Les erreurs 500 des routes du module (acquisition
  d'images et YOLO dans `routes.py`, santé de FIRMS, produits GIBS, les quatre routes CelesTrak, santé et prévisions
  météo, stress hydrique) ne donnent plus que le type de l'exception (« erreur interne (RuntimeError) ») ; le journal
  garde le détail, sauf pour FIRMS, dont le journal ne garde aussi que le type. La recherche Sentinel-2 ne répond 400
  qu'à une `bbox` illisible : une `ValueError` du service (adresse invalide, réponse illisible) répondait 400 avec son
  texte. Le blueprint `monitoring/routes.py`, qui renvoie encore `str(e)`, n'est enregistré nulle part (lot 5).
- **Santé des sources** : Copernicus dit la dernière tuile demandée par le serveur (`sat:cdse:tiles:last`, 24 h :
  servie, ou la raison de l'échec, avec son âge) ; un jeton valide dont la dernière tuile a échoué est `partial`.
- **Panneau** (`satellite.js`, `v=17`) : la couche est une couche de tuiles du serveur. Une tuile refusée est
  redemandée deux fois (1 s puis 2 s), sauf si elle a quitté la carte. Ensuite, la réponse du serveur est lue, une fois
  toutes les 15 s au plus, et sa raison est dite. Un quota atteint ouvre le bandeau, avec l'attente, et coupe les
  nouveaux essais jusqu'à la fin de l'attente. Le badge du gabarit donne « n/120 tuiles/h · site aujourd'hui n/m »
  (superadmin : jour et mois) ; un compteur illisible le dit. Le bandeau est écrit par `textContent` (avant :
  `innerHTML` avec le message du serveur). Traductions des cinq langues mises à jour.
- **Méthodologie** : § 1.12 réécrit (carte des couches, santé, plancher du zoom 10) ; une ligne du Journal.

### 21.2 Constats faits en chemin

1. **Identifiant d'instance écrit dans le code** : `layer_catalog.py` porte une valeur par défaut de
   `COPERNICUS_WMS_INSTANCE_ID`, versionnée. L'essai de l'ancien code l'a montrée : sans la variable, `/api/layers` la
   servait. Elle ne sort plus par l'API ; la retirer du code demande de vérifier le `.env` du serveur (Q14). Elle n'est
   pas recopiée ici.
2. **Fuite par la branche WMS publique** (lecture de l'ancien code, non essayée) : quand les identifiants étaient valides
   au démarrage, les couches Copernicus du catalogue portaient l'adresse de l'instance, et `/api/layer-url` la rendait
   par sa branche « WMS publique » même mode avancé coupé. Fermé avec l'adresse retirée du catalogue.
3. **H3 inchangé** (§ 12.2) : le mode avancé vit dans chaque worker. De plus, le jeton partagé dans Redis vient des
   identifiants du `.env` (Celery) : des identifiants saisis par le superadmin via `/advanced/enable` ne servent que
   faute de jeton partagé. À reprendre avec la suite de Q5 (identifiants lus dans l'environnement seulement).
4. **Proxy WMS sans couche** : depuis S11, aucune couche du catalogue n'a `use_proxy` ; `/api/proxy/wms/<couche>`
   répond 404 à tout. Gardé, avec la limite des tuiles (C4) ; retrait au lot 5.
5. **Coût d'une tuile** : une tuile de 512 px sur trois bandes au plus vaut une requête et au plus une unité de
   traitement (documentation des quotas, 08/12/2026). C'est donc la limite des requêtes qui pèse. La documentation du
   service WMS ne dit pas si son jeton passe par l'en-tête : la forme vient du code déjà en service (§ 21.1). Le poids
   d'une tuile sur disque n'est pas mesuré, puisque aucune tuile n'a été demandée.
6. **Adresse des tuiles sans extension** : la configuration nginx du serveur n'est pas dans le dépôt. Une règle
   courante (`location ~* \.(png|jpg…)$`, comme dans `docs/production_guide.md`) l'emporte sur les préfixes
   `location /` et `location /satellite/api/`, et traiterait une adresse en `.png` comme un fichier statique, sans que
   Flask la voie. L'adresse n'a donc pas d'extension ;
   le type vient de l'en-tête (`image/png`, avec `nosniff`).
7. **Documentation interne** : `docs/openapi_spec.py` décrit la route des tuiles à la place de celle du jeton ; son
   schéma `AdvancedTokenResponse` ne sert plus (lot 5). `tests/load_test.py` vise `/advanced/disable` au lieu de la
   route retirée.

### 21.3 Entrées du Trade-Bot : pas de bascule

Aucune. Les tuiles Copernicus du panneau n'entrent dans aucun score. Le balayage des ports et l'acquisition d'images
des rapports gardent leur propre appel ; ils partagent le quota du compte (Q13).

### 21.4 Preuves et ce qui n'a pas été vérifié

**Tests**, vus en échec sur l'ancien code (`8f91750`), puis passants. Pour l'essai, le nouveau service a été copié dans
la copie de l'ancien code, et la fabrique des routes acceptait l'argument `copernicus_tiles` sans s'en servir :
- `tests/test_copernicus_tiles.py` : 30 tests. Sur l'ancien code, 8 tests de routes échouent sur le fond :
  `/advanced/token` répond 200 et donne le jeton ; `layer-url` rend l'adresse WMS (pas de `tile_size`) ; la route des
  tuiles n'existe pas (404 au lieu de 200, 429 ou 503) ; le quota répond 200 sans Redis ; la CSP n'a ni cdnjs ni
  jsDelivr. Les 21 tests du service n'ont pas d'équivalent ancien (code nouveau) ; celui de la couche inconnue (404)
  est un garde-fou qui passait déjà ;
- `tests/test_source_health.py` : 1 test changé (« aucune tuile » au lieu de « non mesurées ») et 2 ajoutés (dernière
  tuile servie ; dernière tuile en échec : `partial`), les 3 en échec sur l'ancien code ;
- `tests/test_gibs_live_products.py` : le test de S5 qui exigeait l'adresse de l'instance dans `/api/layers` exige
  désormais son absence. L'exigence est inversée par décision (2.1), pas affaiblie ; nom, plage de zoom et catalogue
  intact sont toujours vérifiés. En échec sur l'ancien code (l'adresse y est) ;
- `static/js/tests/satellite_copernicus_tiles.test.js` : 5 tests, tous en échec sur l'ancien code (jeton demandé,
  aucune couche sans jeton, ni nouvel essai ni raison) ;
- `static/js/tests/satellite_zoom.test.js` : le test Copernicus de S2 garde ses exigences de zoom (minZoom 10,
  maxNativeZoom 14, maxZoom 18) sur la couche de tuiles ; ses doublures ne servent plus de jeton. En échec sur l'ancien
  code ;
- `static/js/tests/satellite_source_health.test.js` : 1 test changé (dernière tuile), en échec sur l'ancien code ;
- `tests/test_no_exception_text.py` : 9 tests (santé de FIRMS, produits GIBS, quatre routes CelesTrak, deux routes
  d'acquisition d'images, `ValueError` du service de recherche Sentinel-2). Les services sont des doublures qui lèvent
  une exception portant une fausse clé dans une adresse. Les 9 échouent sur l'ancien code sur l'assertion de fuite :
  la fausse clé est dans la réponse, et l'erreur du service de recherche répondait 400 ;
- badge et bandeau du gabarit : essayés par un script jetable (fonctions extraites de `satellite_panel.html`, réponses
  aux formes de `/advanced/quota`) : « 113/120 tuiles/h · site aujourd'hui 213/333 » ; superadmin « site aujourd'hui
  0/333 · 7667/10000 ce mois » en rouge ; compteur illisible « Copernicus : non disponible : compteur de quota (Redis)
  injoignable ». Défaut que j'avais introduit, trouvé par cet essai et corrigé : sous un compteur illisible,
  l'info-bulle gardait les comptes de la lecture précédente ;
- module satellite : 241 réussis ; tests Node : 282 réussis ; flake8 de la CI : propre ; tests de la page de
  méthodologie (`investo_meter`) : 39 réussis ;
- suite Python complète sur l'arbre de S13 (`0d476ea`, mêmes répertoires que la CI, 33 min) : **5 054 réussis,
  67 sautés, 1 échec**. L'échec est le test du Trade-Bot qui lit l'horloge réelle (§ 12.3,
  `test_position_prices.py::test_the_v1_engine_does_not_stop_out_on_yesterday_close_once_the_market_is_open`), même
  cause, hors module ; aucun autre échec. S14 et S15 n'ont changé aucun fichier Python servi hors du catalogue des
  couches et de son test, passés avec le module satellite.

**Non vérifié** :
- **aucune tuile n'a été demandée à Copernicus** (quota du compte) : la réponse réelle du service WMS de l'instance à
  cette requête (en-tête, EPSG:3857, 512 px) reste à voir sur le serveur. Commande du § 8.6, qui coûte une tuile ;
- le compteur dans le Redis de production, l'écriture du cache disque par l'utilisateur de gunicorn, la limite de 600
  par minute ;
- l'affichage dans un navigateur : tuiles, nouveaux essais, badge, bandeau, console sans refus de GSAP ni de Chart.js ;
- les parts du quota (Q13) : elles sont des réglages, pas des mesures de la consommation réelle (phase 2).

---

## 22. Compte rendu de S14 (3.6, feux FIRMS du panneau au niveau de /map) — 09/12/2026

S14 ferme D2 (points jamais rechargés, dessinés un à un en SVG) et F1 (départ au zoom 5 faute de grille). Aucune entrée
d'OMEGA ni du Trade-Bot ne change : c'est l'affichage du panneau.

### 22.1 Ce qui change

- **Couche VIIRS de 24 h** (`nasa_firms_viirs`) : départ au zoom 3 sur la grille du monde que le serveur calcule toutes
  les 30 min (`/firms/grid` : NOAA-20 et NOAA-21, 24 h glissantes, cellules de 0,5°), la même que /map et le globe,
  sans appel à FIRMS. À partir du zoom 7 (`firms_points_min_zoom`), les détections une à une. Le catalogue ne déclare
  la grille (`firms_grid`) que sur cette couche : un test vérifie que sa source et sa fenêtre sont celles que la tâche du
  serveur demande à FIRMS.
- **Détections une à une** (couche de 24 h dès le zoom 7 ; couches de cinq jours et MODIS dès leur départ au zoom 5,
  inchangé) : emprise de la vue élargie de la moitié de sa largeur et de sa hauteur de chaque côté, bornée au monde,
  rechargée quand la vue en sort ou quand le zoom fait passer de la grille aux points. Une rafale de déplacements ne
  fait qu'une demande (300 ms) ; la fin du zoom de départ, que Leaflet signale aussi par `moveend`, n'en refait pas une
  seconde (défaut de mon premier jet, vu à la relecture et couvert par un test). Une réponse dépassée (autre sélection,
  autre emprise) n'est pas affichée.
- **Rendu et légende** : canevas ; couleur et taille selon la puissance radiative, table commune à /map et au globe
  (`firms_style.js`, que la page du panneau charge avant `satellite.js`). Une cellule porte sa puissance totale, un
  point la sienne. Les points chauds EUMETView prennent la même table ; ils avaient la leur, aux mêmes seuils mais
  d'autres couleurs. Une puissance non publiée donne une pastille grise, hors de toute classe, et « non publiée » dans
  la bulle (jamais « < 10 MW »). Légende sur la carte, avec une couche FIRMS ou EUMETView : classes, « non publiée », et
  ce que porte une pastille (cellule ou détection).
- **Messages** : grille servie → cellules, détections, confiance faible écartée (la grille l'écarte ; les points la
  gardent, avec leur confiance), satellites, heure du calcul, zoom des détections une à une ; grille en cours de calcul →
  quatre nouveaux essais à 45 s, puis « toujours en cours » ; échec → « Feux FIRMS indisponibles : raison », et rien à la
  place : ni les points d'une autre emprise, ni la grille d'une autre échelle, ni des détections demandées à FIRMS
  faute de grille. Les rechargements au déplacement sont silencieux, sauf échec ou satellite en échec.
- **Bulle** : heure d'acquisition en UTC (pour une cellule, la dernière), satellite, confiance, puissance.
- **Curseur d'opacité** appliqué aux couches de points (§ 22.2, 1).
- **Méthodologie** : § 1.3, paragraphe du panneau ; une ligne du Journal. `satellite.js?v=18`.

### 22.2 Constats faits en chemin

1. **Curseur d'opacité en erreur sur une couche de points** : il appelait `setOpacity`, que les couches GeoJSON de
   Leaflet n'ont pas (elles ont `setStyle`). Sur FIRMS ou EUMETView, il levait « setOpacity is not a function » et ne
   changeait rien. Corrigé ; l'opacité choisie vaut aussi pour les points rechargés. **Reste** : choisir une autre
   couche ne remet pas le curseur à 100 % alors que la nouvelle couche s'affiche opaque (seul « retirer la couche » le
   remet).
2. **Emprise au-delà de ±180°** : l'ancien panneau envoyait l'emprise brute de Leaflet (jusqu'à 197,5° de longitude au
   zoom 5 près du 180e méridien) ; le serveur la ramenait déjà au monde (`routes_firms._bbox`) : pas de défaut visible.
   Le panneau la borne lui-même, pour que ce qu'il retient comme chargé soit ce qui a été servi. Une vue à cheval sur le
   180e méridien ne montre les feux que d'un côté, avant comme maintenant (Fidji, Kamtchatka, Alaska).
3. **Puissance d'une détection non publiée comptée 0 dans la grille** (`firms_grid.aggregate_detections`) : la
   détection compte dans la cellule mais n'ajoute rien à sa puissance totale. Une cellule dont aucune détection n'a de
   puissance publiée afficherait 0 MW et la plus petite classe, sur /map, le globe et le panneau. La puissance totale
   ne sert qu'à l'affichage (aucun score ne la lit). Mesuré sur les fichiers publics FIRMS du 08/12/2026 (NOAA-20 et
   NOAA-21, 24 h) : aucune des 180 381 détections n'est sans puissance publiée. À reprendre avec la grille si cela
   change (compte des détections à puissance publiée, total absent s'il est nul).
4. **Grille plafonnée annoncée comme entière** (trouvé par l'essai du navigateur, § 22.4) : la grille garde les 6 000
   cellules les plus puissantes (`firms_grid.MAX_CELLS`) et le dit dans ses métadonnées (`cells_total`,
   `cells_shown`) ; sur les fichiers publics du 08/12/2026, 7 916 cellules, 6 000 servies. /map et le panneau
   annonçaient « 6000 cellules (180381 détections…) » sans le dire. Les deux le disent désormais (« les 6000 cellules
   les plus puissantes sur 7916 : les autres ne sont pas dessinées »), traduit dans les cinq langues pour /map.

### 22.3 Entrées du Trade-Bot : pas de bascule

Aucune : la grille, l'API FIRMS et leurs lecteurs côté serveur ne changent pas.

### 22.4 Preuves et ce qui n'a pas été vérifié

**Tests**, vus en échec sur l'ancien code (`0d476ea`), puis passants :
- `static/js/tests/satellite_firms_panel.test.js` : 15 tests. Sur l'ancien code, 14 échouent sur le fond : la couche
  de 24 h demande `/firms/active` sur un quart du monde au lieu de la grille ; aucune demande après un déplacement ou
  un zoom ; couleur selon la confiance (`#ff8800` pour une puissance de 3,1 MW, au lieu de la classe « < 10 MW ») ; pas
  de message sur la grille ; points d'avant gardés après un échec ; emprise envoyée jusqu'à 197,5° (sans défaut visible,
  § 22.2, 2) ; curseur d'opacité en erreur ; page sans `firms_style.js`. Un garde-fou passait déjà (autre couche
  choisie : plus de demande à FIRMS au déplacement), puisque l'ancien code ne rechargeait jamais ;
- `tests/test_layer_catalog_zoom.py` : la couche de 24 h attendue en (3, None) au lieu de (5, None), comme le prévoyait
  F1 (« le départ pourra descendre à 3 avec eux ») ; 1 test ajouté (grille sur la seule couche de même source et même
  fenêtre que la tâche du serveur). Les 2 en échec sur l'ancien code ;
- `static/js/tests/satellite_zoom.test.js` : la fixture de la couche de 24 h suit le catalogue ; les deux tests de S2
  qui lisaient l'emprise des détections et la réponse lente de FIRMS portent sur la couche de cinq jours (détections dès
  son départ), mêmes exigences ; l'emprise attendue est la vue élargie, toujours celle du zoom de départ ;
- `static/js/tests/satellite_eumetview.test.js` : le banc charge `firms_style.js` comme la page ; le test d'une valeur
  non publiée vérifie en plus que le gris n'est dans aucune classe et que 250 MW est dans « ≥ 200 MW » ;
- plafond de la grille (§ 22.2, 4) : 1 test du panneau, 2 tests de /map (`satellite_fires.test.js` : message, clé dans
  les cinq langues), les 3 en échec sur le commit précédent (`68db784`) ;
- tests Node : 300 réussis ; module satellite : 242 réussis ; tests de la page de méthodologie (`investo_meter`) :
  39 réussis ; flake8 de la CI : propre.

**Essai dans un navigateur** (Chromium sans affichage, 09/12/2026), sur la page réelle du panneau
(`https://geopolanalytics.fr/satellite/`, fond PMTiles réel). Le site n'a encore aucune des séances déployée : le
navigateur local y remplaçait `satellite.js` par celui de S14 (précédé de `firms_style.js`) et complétait le catalogue
reçu des champs de S14 ; rien n'a été changé sur le serveur.
- Avec les réponses du site : sa grille répond par un succès à 0 cellule, sans métadonnées, et ses détections de 24 h
  comme de cinq jours sont à 0 sur l'Afrique centrale en pleine saison des feux. Le catalogue du site lit encore Suomi
  NPP, arrêté le 02/11 : c'est le défaut que S1 corrige, non déployé. Logique de S14 vérifiée dans le vrai Leaflet :
  grille sous le zoom 7 ; points au zoom 7 sur la vue élargie ; aucun appel pour un déplacement de 150 px, un appel pour
  1 600 px ; retour à la grille au zoom 5 ; couche de cinq jours en `days=5` ; curseur d'opacité sans erreur.
- Avec les fichiers publics FIRMS du 08/12/2026 (NOAA-20 et NOAA-21, 180 381 détections), grille calculée par le code
  du serveur (`aggregate_detections`) et servie au navigateur à la place de celle du site : 6 000 cellules dessinées au
  zoom 3 sur un canevas, aux couleurs et tailles de la table commune, légende lisible ; au zoom 7 au-dessus de la
  cellule la plus dense (Australie-Occidentale, 1 341 détections), 4 715 détections de la vue élargie ; l'ouverture
  d'une bulle déplace la carte (centrage de Leaflet) et recharge les détections (13 496), comme attendu. Le plafond de
  la grille non dit (§ 22.2, 4) a été trouvé par cet essai.

**Non vérifié** :
- la grille et les détections servies par le serveur de S1 et S14 une fois déployés (l'essai a servi les fichiers
  publics au navigateur) ; le temps de réponse de FIRMS pour une vue élargie au zoom 7 ;
- la fluidité sur un ordinateur modeste ou un téléphone (6 000 cellules, plus de 10 000 détections au zoom 7 dans une
  zone dense) : l'essai tournait sur une machine de calcul.

## 23. Compte rendu de S15 (3.4, noms et frontières au-dessus de l'imagerie) — 09/12/2026

S15 ferme D1 : l'imagerie recouvrait le fond local, donc ses noms de lieux et ses frontières, et une vue VIIRS au
zoom 9 ne disait plus où l'on était. Aucune entrée d'OMEGA ni du Trade-Bot ne change : c'est l'affichage du panneau.

### 23.1 Ce qui change

- **Calque des noms et frontières** (`satellite.js`, `_labelsLayer`) : tiré du même fichier que le fond
  (`/static/data/basemap.pmtiles`, rien de plus à télécharger), sans fond ni surface, dans son propre volet (niveau
  350 : au-dessus des tuiles d'imagerie, 200, et du fond, 100 ; sous les points et les bulles, 400 et plus), qui ne
  prend pas les clics. Il ne dessine que des noms (pays, régions, villes, mers et océans, routes dès le zoom 12, petites
  routes dès le 16) et des traits de frontières (pays : trait clair de 1,2 px doublé d'un trait sombre de 3 px ;
  régions : trait clair fin). Une frontière dont l'archive ne donne pas le niveau (`kind_detail`) n'est pas dessinée,
  comme sur le fond.
- **Règles** (`_imageryLabelRules`) : celles de `protomaps-leaflet` (`labelRules` et `paintRules` de la version servie :
  mêmes couches de données, mêmes filtres, mêmes seuils de zoom, mêmes noms `name:en` que le fond), écrites avec ses
  classes publiques, mais chaque nom en texte clair cerné d'un liseré sombre de 3 px. La règle des grandes routes, en
  double dans la bibliothèque, n'y est qu'une fois.
- **Quand** : avec une couche d'imagerie ou thématique (GIBS, mosaïques, WMS, WorldCover, Copernicus). Pas avec une
  couche de points (FIRMS, EUMETView) : elle est dessinée sur le fond, dont les noms restent visibles. Retiré avec
  « Effacer la couche », et quand une date GIBS n'a pas d'image (la couche disparaît ; le fond montre ses propres
  noms) ; remis quand une date servie revient. Changer de fond le garde.
- **Case « Noms et frontières sur l'imagerie »** dans les contrôles, cochée par défaut ; le choix est retenu dans le
  navigateur (`satelliteLabels`), et la case le montre dès le chargement. Libellé traduit dans les cinq langues.
- **Méthodologie** : § 1.12, carte « Names and borders over imagery » ; une ligne du Journal. `satellite.js?v=19`.

### 23.2 Constats faits en chemin

1. **Le style sombre est illisible sur l'imagerie** (défaut de mon premier jet, trouvé par l'essai du navigateur,
   § 23.4) : le premier jet reprenait les règles d'étiquettes du style sombre. Relevé sur la bibliothèque servie : texte
   gris foncé (#3d3d3d à #7a7a7a), fait pour un fond #34373d, et aucun liseré pour les eaux, les pays et les villes au
   zoom 9 et plus (largeur 0). Sur le delta du Nil, les noms se lisaient grâce au désert clair ; sur Paris, au zoom 11,
   sur la mosaïque Sentinel-2, ils se perdaient. D'où les règles propres au calque (§ 23.1).
2. **Langue des noms** : le calque, comme le fond local (sur /map et dans le panneau), donne les noms anglais (`name:en`,
   défaut de `protomaps-leaflet`), quelle que soit la langue choisie sur le site. Cohérent entre fond et calque ;
   suivre la langue du site serait un changement des deux, à décider.
3. **Opacité de l'imagerie abaissée** : sous une imagerie semi-transparente, le fond transparaît avec ses noms, aux
   mêmes places que ceux du calque (même archive, mêmes règles de placement). Vu à l'essai (VIIRS à 40 % sur le delta
   du Nil) : les noms du calque couvrent ceux du fond, sans doublon visible ; les frontières des provinces ressortent
   davantage, l'imagerie étant assombrie par le fond.

### 23.3 Entrées du Trade-Bot : pas de bascule

Aucune : rien ne change côté serveur.

### 23.4 Preuves et ce qui n'a pas été vérifié

**Tests**, vus en échec sur l'ancien code (`ef33060`), puis passants :
- `static/js/tests/satellite_labels.test.js` : 9 tests. Sur l'ancien code, les 9 échouent : aucun calque au-dessus de
  l'imagerie, pas de case (`toggleLabels` absent). Ils vérifient : le volet (entre les tuiles et les points, sans
  clics) ; aucun fond ni surface, des traits de frontières seulement ; un liseré sur chaque nom et les noms du fond ;
  les objets nommés et leurs seuils (pays, régions, villes avant et après le zoom 9, océans par leur point et non leur
  surface, routes aux zooms 12 et 16, frontière sans niveau non dessinée) ; d'autres couches raster, un seul calque ;
  aucun calque sur FIRMS ; « Effacer » et le choix du fond ; la case et le choix retenu, dès le chargement ; la date
  GIBS sans image. La doublure de `protomaps-leaflet` retient les options de ses classes : elle prouve la logique, pas
  le rendu ;
- `static/js/tests/satellite_zoom.test.js` : le test « un seul fond à la fois » (D3) compte les calques PMTiles du volet
  du fond ; le calque des noms, du même fichier mais dans son propre volet, n'en est pas un. Même exigence ;
- tests Node : 309 réussis ; tests de la page de méthodologie (`investo_meter`) : 39 réussis. Aucun fichier Python
  changé.

**Essai dans un navigateur** (Chromium sans affichage, 09/12/2026), sur la page réelle du panneau
(`https://geopolanalytics.fr/satellite/`), avec la vraie `protomaps-leaflet` et le vrai fichier PMTiles ; le navigateur
local y remplaçait `satellite.js` par celui de S15 ; rien n'a été changé sur le serveur. VIIRS du 08/12/2026 au zoom 3,
puis au zoom 7 sur le delta du Nil et sur la Tunisie ; mosaïque Sentinel-2 au zoom 11 sur Paris : noms et frontières
lisibles sur le désert, les nuages, la mer et la ville (69 réponses PMTiles, 70 tuiles d'imagerie, aucun échec) ; volet
au niveau 350, sans clics ; sur FIRMS et après « Effacer », aucun calque. La case, insérée dans la page du site depuis
le gabarit de S15 (le site n'a pas encore ce gabarit) : décochée, le calque part et `satelliteLabels` vaut `false` ;
recochée, il revient.

**Non vérifié** :
- le gabarit de S15 servi par le serveur (la case a été insérée dans la page du site) et les traductions affichées
  (la page du site n'a pas la clé `sat.labels_overlay`) ;
- les couches Copernicus et WorldCover avec le calque (aucune tuile Copernicus demandée, quota) ;
- le coût du second rendu vectoriel sur un ordinateur modeste ou un téléphone ;
- l'opacité abaissée sur d'autres régions et sur le fond clair (vue : VIIRS à 40 % sur le fond sombre, § 23.2, 3).

## 24. Compte rendu de S16 (3.7, permaliens) — 09/12/2026

S16 ferme D7 : une vue (couche, date, lieu, zoom) ne se partageait pas, et ni un rapport, ni une alerte, ni /map ne
pouvaient y renvoyer. C'est la condition de 4.1 (« voir en imagerie » depuis /map). Aucune entrée d'OMEGA ni du
Trade-Bot ne change.

### 24.1 Ce qui change

- **Lien d'une vue** : `/satellite/?layer=<couche>&date=<AAAA-MM-JJ>&lat=<lat>&lon=<lon>&z=<zoom>`. Le serveur ou /map
  peuvent le construire ; la page le lit à l'ouverture (`_readPermalink`, `_applyPermalink`). La carte s'ouvre sur le
  lieu et le zoom du lien ; la couche est choisie à la date du lien (couches GIBS datées seulement) et garde le zoom du
  lien au lieu de partir de son zoom minimal : aucun zoom intermédiaire, donc, pour Copernicus, aucune tuile demandée
  au zoom 10 avant le zoom du lien. Hors de la plage de la couche, le bandeau de zoom le dit, comme ailleurs.
- **Valeurs vérifiées** : couche absente du catalogue (par exemple une couche retirée par S5), fond de carte donné
  comme couche, date impossible ou mal écrite, date sur une couche sans date, position ou zoom hors bornes ou
  incomplets (les trois ensemble) : chacune est ignorée, un message « Lien : … » dit lesquelles et pourquoi, et rien
  n'est mis à leur place (vue par défaut, date du jour précédent). Une date hors de la série d'une couche est refusée
  par le serveur, avec le message habituel (« aucune image… »), sans autre date à sa place.
- **Bouton « Copier le lien de la vue »** dans les contrôles : couche, date de la couche datée, centre à 5 décimales
  (environ 1 m), zoom ; les autres paramètres de l'adresse (une provenance, par exemple) sont gardés ; une longitude
  après un tour du monde est ramenée entre −180 et 180. Presse-papiers refusé : le lien est montré, à copier à la main.
  Libellé en cinq langues.
- **L'adresse ne suit pas la vue** : elle garde le lien ouvert, et n'est pas réécrite pendant la navigation
  (§ 24.2, 1 ; Q15). Le fond, le mode comparaison et la zone de détection ne font pas partie du lien.
- **Méthodologie** : § 1.12, carte « Links to a view » ; une ligne du Journal. `satellite.js?v=20`.

### 24.2 Constats faits en chemin

1. **Mesure d'audience et adresse qui suit la carte** : le site charge GA4 après consentement, à sa configuration par
   défaut (`cookie_consent.js`). D'après la documentation de Google (« Measure single-page applications »,
   developers.google.com/analytics/devguides/collection/ga4/single-page-applications), la mesure améliorée envoie par
   défaut une page vue à chaque changement d'historique (`pushState`, `replaceState`), sauf si l'option « Page changes
   based on browser history events » est désactivée dans la propriété. Une adresse réécrite à chaque déplacement
   compterait donc une page vue par déplacement, chez les visiteurs consentants. Je ne peux pas voir le réglage de la
   propriété, et l'essayer enverrait des visites dans ses statistiques. D'où l'adresse fixe et le bouton ; la suite est
   une décision (Q15).
2. **Noms sans forme anglaise** (calque de S15 et fond) : un lieu dont l'archive n'a pas de `name:en` prend son nom
   local (vu à l'essai : un nom en arabe au sud-ouest de la Tunisie). C'est la règle de la bibliothèque, sur le fond
   comme sur le calque.
3. **Champ de date du navigateur** : il affiche la date au format de la langue du navigateur (« 12/01/2026 » dans un
   navigateur en anglais pour le 1er décembre), à côté de l'étiquette « 1 décembre 2026 » du panneau. Préexistant ; le
   lien, lui, porte toujours AAAA-MM-JJ.

### 24.3 Entrées du Trade-Bot : pas de bascule

Aucune : rien ne change côté serveur.

### 24.4 Preuves et ce qui n'a pas été vérifié

**Tests**, vus en échec sur l'ancien code (`6391094`), puis passants :
- `static/js/tests/satellite_permalink.test.js` : 8 tests. Sur l'ancien code, 6 échouent : le lien n'est pas lu (vue
  par défaut, aucune couche), aucun message pour un lien invalide, pas de lien de la vue ni de bouton de copie. Deux
  garde-fous passaient déjà : sans lien, rien ne change ; l'adresse n'est jamais réécrite pendant la navigation
  (l'ancien code ne touchait pas à l'historique). Ils couvrent : ouverture (couche, date demandée à GIBS, lieu, zoom) ;
  zoom du lien gardé sans zoom intermédiaire ; valeurs invalides ignorées et dites (couche disparue, 30 février,
  latitude 95, zoom manquant, date sur une couche sans date, fond donné comme couche) ; lien de la vue (5 décimales,
  longitude ramenée, autres paramètres gardés, date seulement pour une couche datée, couche retirée par « Effacer ») ;
  aller-retour ; copie et repli ;
- tests Node : 317 réussis ; tests de la page de méthodologie (`investo_meter`) : 39 réussis. Aucun fichier Python
  changé.

**Essai dans un navigateur** (Chromium sans affichage, 09/12/2026), sur la page réelle du panneau, `satellite.js` de
S16 servi par le navigateur local à la place de celui du site ; mesure d'audience bloquée et bannière refusée ; rien
n'a été changé sur le serveur :
- `?layer=gibs_viirs_truecolor&date=2026-12-01&lat=30.6&lon=31.2&z=7` : VIIRS du 1er décembre sur le delta du Nil au
  zoom 7, une seule demande `layer-url/gibs_viirs_truecolor?date=2026-12-01` ;
- déplacement sur Tunis au zoom 8, puis copie : `…?layer=gibs_viirs_truecolor&date=2026-12-01&lat=36.80000&lon=10.20000&z=8`
  au presse-papiers, adresse inchangée, aucun appel à l'historique ; ce lien rouvert : même couche, même date, Tunis au
  zoom 8 ;
- `?layer=couche_disparue&date=2026-02-30&lat=95&lon=2&z=7` : vue par défaut, aucune couche, message « Lien : position
  ou zoom invalides … ; date « 2026-02-30 » invalide … ; couche « couche_disparue » absente du catalogue, ignorée » ;
- `?layer=s2cloudless&lat=48.86&lon=2.35&z=11` : mosaïque Sentinel-2 sur Paris au zoom 11.

**Non vérifié** :
- un lien vers une couche Copernicus (aucune tuile demandée, quota) ou vers une couche du mode avancé quand il est
  coupé ;
- le gabarit de S16 servi par le serveur (le bouton n'est pas dans la page du site ; la copie a été appelée par le
  script) ;
- le réglage GA4 de la propriété (§ 24.2, 1).

## 25. Compte rendu de S17 (lot 5, nettoyage) — 09/12/2026

S17 retire le code mort ou trompeur relevé par D4 et renvoyé au lot 5 par les sessions précédentes (H2, H4 au § 12.2 ;
§ 19.2, 6 ; § 21.2, 7). Deux routes du panneau dépendaient encore de l'ancien paquet `Flask/Satellite/` : elles s'en
passent. Un défaut de sécurité trouvé en chemin est corrigé (clé EOS, § 25.2, 1). Aucune entrée d'OMEGA ni du
Trade-Bot ne change.

### 25.1 Ce qui change

- **Retirés, jamais chargés par l'application** (recherche des imports, imports dynamiques compris ; seuls la carte du
  système et cet audit les nommaient) :
  - `Flask/Satellite/` : 56 fichiers suivis, dont les quatre copies `satellite_routes.py.backup*` ;
  - `Flask/refactored_satellite.py`, seul importateur de `Flask/Satellite/satellite_routes.py`, importé par rien ;
  - le sous-paquet `monitoring/` (compteurs Prometheus, tableau Grafana, profileur, blueprint jamais enregistré qui
    renvoyait encore `str(e)`). Le brancher n'aurait exposé que des compteurs que rien n'alimente ;
  - `connectors/open_meteo_backup.py` et `services/indices_service_enhanced.py`, jamais importés ;
  - `docs/openapi_spec.py`, jamais servie. Elle décrivait des routes de monitoring qui n'existent pas, les indices
    comme fonctionnels, et la route du jeton retirée par S13 ;
  - les imports inutilisés du monitoring dans `routes.py` et `services/yolo_service.py`.
- **`routes.py` sans l'ancien paquet** :
  - la liste des couches vient du catalogue seul. Le repli `SatelliteSources` n'était qu'une enveloppe du même
    catalogue ;
  - `/api/layer-url/<id>?bbox=…` d'une couche WMS. `_wms_getmap_url` reprend la formule de
    `SatelliteSources._generate_wms_url` : l'adresse est identique pour les six couches WMS du catalogue, toutes en
    1.3.0 (latitude d'abord, `CRS`). Avant 1.3.0, la fonction écrit `SRS`, longitude d'abord, comme le veut WMS 1.1.1 ;
    l'ancien code écrivait `CRS` pour toutes les versions. Une couche sans nom de couche WMS rend son adresse de base au
    lieu d'une erreur 500. Le panneau n'envoie jamais `bbox` : seule l'API sert ce cas ;
  - `/api/cache/clear` (superadmin). Avant, la route recréait un objet `SatelliteSources` et répondait « Cache vide,
    sources rechargées » sans rien vider. Elle vide la source `yolo_detection` du gestionnaire de cache (détections
    gardées en cache), dit combien de fichiers elle a effacés sur disque, et garde les compteurs de débit
    (`rate_limit`), dont l'effacement lèverait les limites. Les entrées en mémoire, et dans Redis s'il est joint, sont
    effacées sans être comptées. Limite dite : `CacheManager.clear_source` (partagé, non modifié) rend 0 aussi quand
    il échoue, après avoir consigné l'erreur ; la route ne peut pas distinguer les deux cas.
- **Clé EOS hors des réponses publiques** (§ 25.2, 1). `_public_layer` retire `wms_url` des couches servies par le
  proxy dans `/api/layers`, `/api/layers/<id>` et `/api/recommend`. Le proxy garde l'adresse côté serveur. Son
  journal ne porte plus que le type d'une exception : le texte d'une erreur de `requests` contient l'adresse, donc la
  clé.
- **Interface** :
  - l'outil d'indices, inaccessible, est retiré (§ 19.2, 6) : panneau caché `#indicesStatus`, dont le bouton appelait
    une méthode absente ; environ 500 lignes de JS (tracé de zone, histogramme, rapport) ; son style ; deux clés de
    traduction dans les cinq langues. Les routes `/indices/*` du serveur restent : elles répondent « non disponible »
    (S11) ;
  - `deactivateAdvancedMode`, sans appel de l'interface, est retiré (H4) ;
  - `satellite.js?v=21`.
- **Documents et essais** :
  - `tests/load_test.py` : l'essai de charge des routes de monitoring est retiré ;
  - `docs/production_guide.md` : les passages Prometheus et Grafana sont retirés (un point de collecte qui n'a jamais
    existé) ; le conseil d'authentification est mis à jour (routes superadmin, 401 et 403).
- **Carte du système** régénérée (`python -m Flask.lib.system_map --write`, analyse statique, hors ligne), dans un
  commit séparé. Elle rattrape aussi le retard accumulé par d'autres modules depuis sa dernière génération (OMEGA,
  notamment). En cas de conflit à la fusion, la commande la refait.
- **Méthodologie** : aucune méthode publiée ne change, donc aucune ligne au Journal.

### 25.2 Constats faits en chemin

1. **Clé EOS livrée aux visiteurs** (lecture du code, essai avec une clé fictive). Avec `EOS_API_KEY` sur le serveur,
   `__init__.py` ajoute au catalogue les cinq couches du connecteur EOS. Leur `wms_url` contient la clé
   (`https://api-connect.eos.com/api/gis/wms/<clé>`), et `/api/layers`, route publique, la renvoyait à tout visiteur.
   Je n'ai pas cherché la fuite sur le site : l'essai aurait lu la clé. La présence de la clé sur le serveur n'est pas
   connue : la commande du § 8.6 répond 0 ou 1, sans montrer la valeur. Si elle répond 1, la clé est exposée depuis
   que les couches EOS sont au catalogue (au moins la fusion du 06/11/2026, première trace dans l'historique du dépôt).
   Elle est alors à renouveler chez EOS une fois S17 déployée.
2. **Couches EOS jamais affichées**. Leur `requires_auth: True` les envoie sur le chemin Copernicus, dans le panneau
   (`loadAdvancedLayer`) comme dans `/api/layer-url`. Le visiteur reçoit « mode avancé requis », ou une adresse de
   tuiles Copernicus que la route des tuiles refuse (404 : elle n'accepte que les identifiants `copernicus_` ; aucun
   quota consommé). Le proxy n'est atteint que par un appel direct. L'ouvrir depuis le panneau ouvrirait le compte EOS
   de l'auteur à tous les visiteurs, avec pour seul frein la limite de 600 requêtes d'image par minute et par adresse.
   C'est une décision (Q16). Le service EOS lui-même n'a pas été essayé (pas de clé).
3. **Proxy WMS** : il n'est pas mort, contrairement à ce que disait le § 21.2, 4. Il sert les couches EOS quand la clé
   est présente, donc il reste.
4. **I6 laissé** (§ 13.2). Les profils de couches de /map, enregistrés par compte côté serveur, utilisent la clé
   logique `modis`. Renommer cette clé demanderait de migrer les profils enregistrés, et les identifiants
   `toggle-modis` et `status-modis` ne sont pas montrés au visiteur (l'étiquette dit VIIRS NOAA-21).
5. **5.2 et 5.3 déjà fermés**. Les couches Copernicus n'ont qu'une définition, le catalogue, et leur déverrouillage se
   fait sur une copie (S5). Le bandeau de zoom, jamais armé lors de l'audit, a été rebâti et armé par 1.4 (S2) : il
   n'y a plus rien à retirer.
6. **Défauts préexistants laissés** (hors du lot) : imports inutilisés dans `routes.py` (`session`, et
   `LAYER_URL_SCHEMA` : le `POST` de `/api/layer-url` n'est pas validé par son schéma) ; variables affectées et
   inutilisées (`cached_time` dans `routes.py`, `downloaded` dans `yolo_service.py`).
7. **Site en service** (essai du § 25.4). La politique de sécurité du site bloque GSAP et Chart.js sur la page du
   panneau ; c'est corrigé dans le code par C5 (S13), pas encore déployé. `/satellite/api/sources/health` répond 404
   (S9, pas encore déployé). Les deux sont attendus jusqu'au déploiement.

### 25.3 Entrées du Trade-Bot : pas de bascule

Aucune. Le vidage du cache YOLO ne se fait qu'à la demande du superadmin, ne change aucune valeur et force un nouveau
calcul. Les couches EOS ne nourrissent aucun moteur.

### 25.4 Preuves et ce qui n'a pas été vérifié

**Tests** : `Flask/modules/satellite/tests/test_cache_clear_and_wms.py`, 9 tests.
- Sur l'ancien code (`691bf2e`), 4 échouent :
  - les détections YOLO restent en cache après le vidage ;
  - `CRS` est écrit pour une couche WMS 1.1.1 ;
  - la clé EOS fictive est dans la liste des couches ;
  - elle est aussi dans le détail d'une couche EOS.
- 5 garde-fous passent sur l'ancien code comme sur le nouveau :
  - les compteurs de débit sont gardés ;
  - le vidage reste réservé au superadmin (401, 403) ;
  - l'adresse GetMap d'une couche 1.3.0 du catalogue est identique, lettre pour lettre ;
  - les recommandations ne livrent pas la clé (aucune couche EOS n'y figure) ;
  - le proxy garde la clé côté serveur.
- Doublures : le vrai `CacheManager`, dans un dossier temporaire et sans Redis ; une clé EOS fictive ; un catalogue
  réduit pour le cas 1.1.1 ; utilisateurs simulés par un en-tête. Elles prouvent la logique, pas l'état du serveur :
  commandes du § 8.6.
- Autres contrôles : tests du module satellite, 251 réussis ; tests Node, 317 réussis ; flake8 de la CI, 0.
- Suite Python complète sur l'arbre de S17 (mêmes répertoires que la CI, 33 min) : **5 064 réussis, 67 sautés,
  1 échec**. L'échec est préexistant : le test du Trade-Bot qui lit l'horloge réelle (§ 12.3), non corrigé ici. La suite
  a été lancée sur l'arbre de S17 ; S18 et S19 ont été écrits pendant qu'elle tournait, sur des fichiers que la
  collecte avait déjà lus (tests vérifiés à part, § 26.4 et § 27.4). Constat en chemin : des tests de
  `game_theory/tests/test_provenance.py` tentent de joindre un Redis absent, et attendent 77 s chacun (nouvelles
  tentatives du client Redis), d'où la durée ; ils réussissent.

**Essai dans un navigateur** (Chromium sans affichage, 09/12/2026). Page réelle du panneau, avec le `satellite.js` de
S17 servi par le navigateur local à la place de celui du site ; mesure d'audience bloquée, bannière refusée ; rien n'a
été changé sur le serveur. Résultat :
- aucune erreur de script ;
- les méthodes retirées sont absentes ;
- 35 couches sont listées ;
- VIIRS s'affiche (image du 08/12/2026).

**Non vérifié** :
- la présence de `EOS_API_KEY` sur le serveur, et donc la fuite réelle (§ 25.2, 1) ; le service EOS ;
- la branche Redis de `clear_source` (essai sans Redis) ; le vidage sur le serveur ;
- la carte du système, relue pour sa partie satellite seulement.

## 26. Compte rendu de S18 (4.1, « voir en imagerie » depuis /map) — 09/12/2026

S18 relie les événements de /map au panneau satellite par les permaliens de S16. Elle le fait là où les données
établissent le lieu et la date, c'est-à-dire sur les cellules de feux actifs, et nulle part ailleurs (§ 26.2, 1). Aucune
entrée d'OMEGA ni du Trade-Bot ne change.

### 26.1 Ce qui change

- **Fenêtre d'une cellule de feux de /map** : lien « Voir en imagerie (VIIRS du AAAA-MM-JJ) », qui ouvre le panneau
  dans un nouvel onglet, /map restant ouverte avec ses couches. Ce qu'il ouvre :
  - la couche VIIRS NOAA-21 en fausses couleurs (M11-I2-I1), où les surfaces brûlées ressortent en brun-rouge ;
  - au jour de la dernière acquisition de la cellule (date UTC de FIRMS, jour UTC de GIBS) ;
  - centré sur le barycentre des détections de la cellule, pondéré par leur puissance et calculé par le serveur ;
  - au zoom 9, niveau natif de la couche, où la cellule de 0,5° tient à l'écran.
- L'infobulle du lien le décrit en entier ; libellé et infobulle en cinq langues.
- Sans position ou sans date lisible (absente, impossible, autre format), pas de lien : rien n'est mis à leur place (ni
  date du jour, ni centre de la cellule).
- `satellite_intelligence.js?v=20261209b`.
- **Méthodologie** : § 1.12, carte « Links to a view » complétée (lien des feux de /map, absence de lien sur les
  conflits et sa raison) ; une ligne du Journal.

### 26.2 Constats faits en chemin

1. **Les autres couches de /map n'ont pas de lien** :
   - **conflits** : les points de `/api/signals/conflicts/geojson` sont souvent des centroïdes de pays
     (`COUNTRY_COORDS`, décalés de 0,2° pour GDELT), sans champ de précision. L'imagerie y montrerait un lieu que les
     données n'établissent pas (règle 8 de REGLES_DU_PROJET.md). Les conflits locaux (lieu tiré des articles) ont la même
     limite ;
   - **séismes** : l'épicentre est précis, mais l'imagerie à 375 m ne montre pas les dégâts ;
   - **navires, avions** : positions de l'instant, et imagerie trop grossière ;
   - **crues, coupures de courant** : /map n'a pas de couche de ces événements (les couches d'inondation sont
     au 3.5).
   Un lien s'ajoutera à un événement le jour où sa source dira la précision de son lieu.
2. **Une seule couche par lien** : l'item 4.1 demandait « M11-I2-I1 et FIRMS » pour un feu ; le panneau n'affiche
   qu'une couche à la fois, et les permaliens n'en portent qu'une. Le lien ouvre l'imagerie ; FIRMS se choisit ensuite
   dans le panneau.
3. **Détection de nuit** : la dernière acquisition d'une cellule peut être nocturne. L'image du même jour UTC est celle
   du passage de jour, quelques heures avant ou après ; le panneau dit la date servie.
4. **Coupure de la date** : la première version du libellé (« Voir en imagerie : VIIRS fausses couleurs du … ») coupait
   la date à son tiret dans la fenêtre de /map (vu à l'essai). Libellé raccourci, date insécable, description en
   infobulle.

### 26.3 Entrées du Trade-Bot : pas de bascule

Aucune : un lien de navigation, rien ne change côté serveur.

### 26.4 Preuves et ce qui n'a pas été vérifié

**Tests** : `static/js/tests/map_fire_imagery_link.test.js`, 4 tests.
- Sur l'ancien code (`558798c`), 2 échouent :
  - la fenêtre d'une cellule datée n'a pas de lien ;
  - le panneau ne peut donc lire aucun lien.
- Les tests vérifient :
  - l'adresse exacte (couche, date, 5 décimales, zoom 9), l'onglet nouveau, le libellé et l'infobulle ;
  - la lecture du lien par `SatellitePanel._readPermalink`, sans rien écarter.
- 2 garde-fous passent sur l'ancien code comme sur le nouveau :
  - la couche est au catalogue, datée, de natif 9 ;
  - pas de lien sans date lisible ou sans position.
- Tests Node : 321 réussis. Tests de la page de méthodologie (`investo_meter`) : 39 réussis. Aucun fichier Python
  changé.

**Essai dans un navigateur** (Chromium sans affichage, 09/12/2026). Pages réelles /map et /satellite/ du site, avec les
scripts et traductions de S18 servis par le navigateur local ; mesure d'audience bloquée, bannière refusée ; rien n'a été
changé sur le serveur. Deux réponses du serveur sont des doublures, parce que le site n'a encore ni S1 ni S5 :
- `/satellite/api/firms/grid` : grille calculée en S14 par le code du serveur sur les fichiers publics FIRMS NOAA-20/21
  du 08/12/2026 ;
- `/api/layers` et `/api/layer-url/gibs_viirs_n21_m11i2i1?date=2026-12-08` : réponses du code de la branche exécuté
  localement, qui a vérifié auprès de GIBS que l'image du 08/12 est servie (`served_check: verified`).

Résultat :
- sur /map, la cellule la plus puissante (Territoire du Nord australien, 537 détections, 15 386 MW, dernière
  acquisition le 08/12/2026 à 16:52 UTC) porte le lien
  `/satellite/?layer=gibs_viirs_n21_m11i2i1&date=2026-12-08&lat=-20.66450&lon=136.37990&z=9` ;
- ouvert, le panneau montre VIIRS NOAA-21 M11-I2-I1 du 8 décembre au zoom 9 sur ce point, avec des surfaces brûlées en
  brun-rouge et des foyers rouges près de Canteen Creek. Une seule demande `layer-url`, et aucun message d'erreur.

**Non vérifié** : le parcours sur le site déployé (catalogue de S5, grille de S1) ; le globe 3D de /map (pas de
fenêtre de cellule) ; les quatre autres langues à l'écran (clés vérifiées par `map_i18n.test.js`).

---

## 27. Compte rendu de S19 (4.2, figures satellite des rapports datées) — 09/12/2026

S19 fait dire aux figures « observation satellite » des rapports IA la date de chaque image, et l'absence de chaque
produit qui n'en a pas. Avant, une image manquante était écartée sans rien dire, et un lieu sans aucune image
disparaissait du rapport. Aucune entrée d'OMEGA ni du Trade-Bot ne change.

### 27.1 Ce qui change

- **`Flask/services/chart_generator.py`** :
  - `gibs_snapshot` rend l'image et, à défaut, la raison de son absence :
    - image vide de GIBS (aucune image du produit sur l'emprise ce jour-là) ;
    - exception WMS, code HTTP, réponse trop courte pour être une image, image illisible ;
    - GIBS injoignable, sans texte d'exception publié.
  - `fetch_gibs_snapshot` garde son contrat (l'image ou `None`).
  - `generate_satellite_block` :
    - la légende de chaque image porte sa date ;
    - la note dit ce que la date désigne (« images de la journée UTC du … (NASA GIBS) ») ;
    - un produit sans image est nommé dans la note avec sa raison (« Indisponible : VIIRS — lumières nocturnes
      (aucune image sur cette zone ce jour-là) ») ;
    - sans aucune image, le lieu garde un avis sans numéro de figure, qui dit pourquoi ;
    - les coordonnées portent leur hémisphère (« 36.14°N, 5.35°O » au lieu de « 36.14°N, -5.35°E »).
  - Retirés :
    - `fetch_copernicus_swir_snapshot`, qui ne trouvait jamais de jeton (§ 27.2, 1) ;
    - avec lui, la copie de l'identifiant d'instance Copernicus par défaut que gardait ce fichier, et `import os`.
- **`Flask/services/report_labels.py`** : libellés français et anglais des dates, des raisons et des hémisphères ;
  `sat_swir` retiré.
- **Méthodologie** : § 1.12, carte « NASA GIBS products, and the date of the image shown » : phrase des rapports
  réécrite (produits, jour, absence nommée) ; une ligne du Journal.
- **Q13** précisée ; **Q17** ajoutée (§ 8.4).
- **Carte du système** régénérée (`python -m Flask.lib.system_map --write`) :
  - `sat:cdse:token` n'est plus lu par `chart_generator.py` ;
  - les numéros de ligne de `routes.py` sont recalés : la carte de `558798c` précédait une dernière retouche de S17.

### 27.2 Constats faits en chemin

1. **L'image Sentinel-2 SWIR des rapports ne s'est jamais affichée.** Deux défauts indépendants :
   - le client Redis était lu dans `current_app.config['REDIS_CLIENT']`, que rien n'écrit dans le code ;
   - le jeton était lu sous `access_token`, alors que `refresh_cdse_token` (Celery) et `copernicus_tiles` l'écrivent
     sous `token`.

   La figure tombait donc toujours sur VIIRS M11-I2-I1, alors que sa description annonçait Sentinel-2. Le chemin est
   retiré plutôt que réparé, pour deux raisons :
   - le réparer ferait consommer aux rapports le quota Copernicus (Q13) ;
   - une image Sentinel-2 n'est publiable qu'avec sa date d'acquisition, que le WMS ne donne pas (3.1).

   La décision revient à l'auteur (Q17). Conséquence pour Q13 : « l'acquisition d'images des rapports » n'a jamais
   rien demandé à Copernicus ; après S19, les rapports n'y demandent rien.
2. **Le WMS de GIBS ne date pas ses images, mais ne se replie pas sur un autre jour.** Relevés du 09/12/2026 :
   - aucune réponse WMS ne porte l'en-tête `layer-time-actual` (les tuiles WMTS l'ont) ;
   - Ormuz, bande jour/nuit de NOAA-20 : image le 06/12 (110 721 octets) et le 07/12 (90 470 octets, différente),
     image vide le 08/12 (2 367 octets), image vide sans `TIME` ;
   - le 12/12 (futur) : image vide pour les trois produits ;
   - le 09/12 (jour en cours) : image vide pour les deux fausses couleurs, pas encore passées sur le Golfe.

   Une image servie est donc celle du jour demandé : la légende le dit sans requête de plus.
3. **Trou entre deux fauchées.** Le 08/12, la bande jour/nuit de NOAA-20 n'a rien sur le Golfe (vu sur l'image
   mondiale du jour). Le cas revient régulièrement. Il était écarté sans un mot ; il est désormais dit. Aucune image
   d'un autre jour n'est cherchée à sa place. Un repli sur la veille, daté, se ferait sans fausse indication, mais il
   change le contenu des rapports : non fait sans demande.
4. **Deux produits jour/nuit, pas un doublon** :
   - le panneau sert `VIIRS_NOAA20_DayNightBand` (contraste quasi constant : nuages éclairés par la lune, WMTS
     niveau 7) ;
   - les rapports demandent `VIIRS_NOAA20_DayNightBand_At_Sensor_Radiance` (radiance : lumières des villes, WMTS
     niveau 8).

   Les deux sont vivants (dernière image du 09/12 et du 08/12 au moment de l'essai). La radiance répond mieux au
   libellé « lumières nocturnes ».
5. **Une autre copie de l'identifiant d'instance Copernicus** reste dans `Flask/modules/satellite/port_occupancy.py`
   (même valeur par défaut que le catalogue, vérifiée sans l'afficher). Q14 vaut aussi pour elle.
6. **Préexistant, laissé** : les emprises des trois images diffèrent (facteurs 1,2 ; 0,5 ; 0,7), ce qui rend la
   comparaison des images moins directe ; aucune n'est fausse.

### 27.3 Entrées du Trade-Bot : pas de bascule

Aucune : les figures sont du HTML des rapports, qu'aucun moteur ne lit. Les chaînes causales envoyées à OMEGA viennent
du texte, pas des figures.

### 27.4 Preuves et ce qui n'a pas été vérifié

**Tests** : `Flask/modules/ia/tests/test_report_satellite_dated.py`, 5 tests. Sur l'ancien code (`2069333`), les 5
échouent :
- la note ne nomme pas le produit absent ;
- les légendes ne portent pas de date ;
- le lieu sans image disparaît (`''`) ;
- GIBS injoignable : rien n'est dit ;
- Gibraltar s'écrit « -5.35°E ».

Dans `test_report_satellite_figures.py` (S5), la doublure suit la fonction renommée (`gibs_snapshot` au lieu de
`fetch_gibs_snapshot`) et celle de Sentinel-2 disparaît ; ses assertions sont inchangées. Les doublures prouvent la
logique, pas ce que GIBS sert.

Résultats :
- tests des rapports (`Flask/modules/ia/tests`) : 392 réussis, 12 sautés ;
- tests de la page de méthodologie : 39 réussis ;
- flake8 de la CI : 0.

**Essai sur GIBS** (09/12/2026). Le code de la branche, exécuté dans la session, a demandé les vraies images :

| Lieu, jour, langue | Images | Note |
|---|---|---|
| Ormuz, 08/12, fr | 2, légendes datées du 2026-12-08 | « Indisponible : VIIRS — lumières nocturnes (aucune image sur cette zone ce jour-là) » |
| Ormuz, 07/12, fr | 3, datées du 2026-12-07 | aucune absence |
| Gibraltar, 08/12, en | 3, datées du 2026-12-08 | « Coordinates: 36.14°N, 5.35°W » |

La figure d'Ormuz du 08/12, rendue avec la feuille de style des rapports, montre les deux images, leurs légendes
datées et la note.

**Non vérifié** :
- un rapport complet produit sur le serveur (modèle de langue, placement de la figure dans le texte) ;
- l'export PDF d'un avis sans image ;
- la règle « pas de repli sur un autre jour » pour d'autres produits que les trois des figures.

---

## 28. Compte rendu de S20 (3.3, millésimes Sentinel-2 cloudless) — 09/12/2026

Le panneau montrait la mosaïque Sentinel-2 cloudless de 2023 sous le nom « Sentinel-2 Cloudless Mosaic », sans son
année, comme si c'était l'état actuel, et sous une attribution sans sa licence. S20 offre les dix millésimes d'EOX, de
2016 à 2025, dit l'année montrée, et suit la licence de chacun. Q6 (usage non commercial, tranchée le 08/12) le permet.
Aucune entrée d'OMEGA ni du Trade-Bot ne change.

### 28.1 Ce qui change

- **`services/layer_catalog.py`** :
  - `s2cloudless_vintages()` décrit chaque millésime : année, années des données, licence et son adresse, adresse des
    tuiles chez EOX, attribution dans la formule d'EOX (« EOxCloudless 2024 by EOX IT Services GmbH (contains modified
    Copernicus Sentinel data 2024) », avec la licence et ses liens) ;
  - la couche `s2cloudless` (même identifiant : les liens existants restent bons) porte ses millésimes (`vintages`) et
    le millésime par défaut (`vintage`, 2025, le plus récent). `url_template` et `attribution` sont ceux de ce
    millésime ;
  - nom : « Sentinel-2 cloudless (EOX), mosaïque annuelle » ; description : « l'image d'une année, pas l'état
    actuel ».
- **`static/js/satellite.js`** (`v=22`) :
  - une barre « Millésime » (liste des années, de la plus récente à la plus ancienne) s'affiche avec la mosaïque, et
    seulement avec elle ;
  - à côté, « mosaïque 2018 (données 2017 et 2018) » : l'année montrée, et les années des données quand elles
    diffèrent. La licence est dans l'infobulle (« usage non commercial » pour 2018 à 2025) et dans l'attribution ;
  - changer d'année remplace les tuiles sans changer la vue ni l'opacité choisie ; l'attribution suit le millésime ;
  - permaliens (S16) : `year=2019` ouvre ce millésime ; le bouton « lien de la vue » l'écrit pour la mosaïque, jamais
    pour une autre couche. Une année absente (`2012`) ou mal écrite est ignorée et dite, le millésime par défaut reste ;
    une année sur une couche sans millésimes est ignorée et dite ;
  - la carte de la couche, dans la liste, porte le badge « 2016–2025 ».
- **`templates/satellite_panel.html`** : barre du millésime et son style ; `satellite.js?v=22`.
- **`static/i18n/*.json`** : `sat.vintage` (« Millésime », 5 langues).
- **Méthodologie** : § 1.12, carte « Layers fetched from their providers » : paragraphe des millésimes ; une ligne du
  Journal.

### 28.2 Constats faits en chemin

1. **Millésime 2018** : EOX le décrit comme contenant des données de 2017 et de 2018. La barre le dit (« données 2017
   et 2018 »).
2. **Deux licences** : 2016 et 2017 sous CC BY 4.0 (libres, avec attribution), 2018 à 2025 sous CC BY-NC-SA 4.0. La
   mosaïque de 2023, seule servie jusqu'ici, était déjà sous la licence non commerciale ; l'attribution du panneau ne la
   citait pas.
3. **Barre sous les contrôles** : la première version de la barre portait aussi la licence ; vue à l'essai, la fin
   passait sous le panneau des contrôles. La licence est passée dans l'infobulle (elle reste dans l'attribution).
4. **Test d'API** : le limiteur de débit du module exige un gestionnaire de cache ; sans lui, toute route répond 500.
   En production, il existe toujours. Le test lui en donne un vrai, dans un dossier temporaire (comme ceux de S17).
5. **Préexistant, laissé** : une couche XYZ nouvellement choisie s'affiche opaque même si le curseur d'opacité était
   baissé ; seul le changement d'année garde l'opacité choisie.

### 28.3 Entrées du Trade-Bot : pas de bascule

Aucune : couche d'affichage, qu'aucun moteur ne lit.

### 28.4 Preuves et ce qui n'a pas été vérifié

**Essais de la source** (09/12/2026), dans les capacités WMTS d'EOX : millésimes 2016 (`s2cloudless`) et 2017 à 2025,
avec titre, licence et années des données de chacun. Une tuile du zoom 10 sur Paris, pour chacun des dix millésimes :
servie (16 à 27 ko), différente des neuf autres. Quatre d'entre elles regardées : la Seine, Paris et Orly.

**Tests** :
- `Flask/modules/satellite/tests/test_s2cloudless_vintages.py`, 5 tests (catalogue réel, et `/satellite/api/layers`) ;
- `static/js/tests/satellite_vintages.test.js`, 4 tests (doublures des permaliens de S16) ;
- sur l'ancien code (`f44129d`), les 9 échouent : pas de millésimes, nom sans année, pas de barre, pas d'année dans
  le lien ;
- tests Node : 325 réussis ; module satellite, rapports et méthodologie : 687 réussis ; flake8 de la CI : 0.

**Essai dans un navigateur** (Chromium sans affichage, 09/12/2026). Page réelle du panneau, servie par le site, dans
laquelle le navigateur local insère la barre du millésime ; `satellite.js` et traductions de la branche ; catalogue
produit par le code de la branche exécuté localement (le site n'a ni S5 ni S20). Tuiles demandées à EOX ; mesure
d'audience bloquée, bannière refusée ; rien n'a été changé sur le serveur.

Le lien `?layer=s2cloudless&year=2019&lat=11.10&lon=35.15&z=11` (barrage de la Renaissance, Éthiopie) :
- ouvre la mosaïque 2019 au zoom 11 : 25 tuiles `s2cloudless-2019`, toutes servies ;
- montre la barre « Millésime 2019 » et l'attribution « EOxCloudless 2019 … CC BY-NC-SA 4.0 » ;
- aucun message ni erreur de script.

Le choix de 2024 dans la barre remplace les tuiles (25 tuiles `s2cloudless-2024`), garde le zoom 11, et le lien de la
vue devient `year=2024`. La retenue, absente en 2019, est pleine en 2024.

**Non vérifié** :
- le parcours sur le site déployé (barre servie par le gabarit, catalogue de S20) ;
- les quatre autres langues à l'écran ;
- les tuiles au-delà du zoom 15 (le niveau natif reste celui de l'annexe A).

---

## 29. Compte rendu de S21 (3.5, nouvelles couches GIBS) — 09/12/2026

La feuille de route proposait huit familles de couches GIBS sans clé, « à essayer avant intégration ». Chacune a été
essayée sur des tuiles réelles ; sept couches entrent au catalogue, trois candidats sont écartés avec leur raison. Ces
couches comblent deux manques du panneau : aucun événement (inondations, perturbations de la végétation), et rien entre
les 250 à 375 m de VIIRS et MODIS et les 10 m de Copernicus, sous quota. Ce sont des images à regarder : aucune valeur
du système n'en est tirée. Aucune entrée d'OMEGA ni du Trade-Bot ne change.

### 29.1 Ce qui change

- **`services/layer_catalog.py`** : sept couches GIBS (29 en tout, 49 couches servies) :
  - `gibs_viirs_flood_3day` : inondations VIIRS NOAA-20 et NOAA-21, fenêtre de trois jours (Level9, zoom 3) ;
  - `gibs_opera_dist_alert` : perturbations de la végétation OPERA DIST-ALERT, 30 m (Level12, zoom 5) ;
  - `gibs_hls_s30`, `gibs_hls_l30` : couleurs naturelles HLS Sentinel-2 et Landsat 8 et 9, 30 m (Level12, zoom 6) ;
  - `gibs_imerg_precipitation` : précipitations IMERG quotidiennes (Level6, zoom 2) ;
  - `gibs_omps_n20_so2_pbl` : SO₂ de la couche limite, OMPS NOAA-20 (Level6, zoom 2) ;
  - `gibs_gpw_population_2020` : densité de population GPWv4, estimation pour 2020 (Level7, zoom 2, sans date), avec
    son millésime (`vintage_label`).
  Les descriptions viennent de celles de la NASA (Worldview, dépôt public `nasa-gibs/worldview`) et des tables de
  couleurs officielles de GIBS. Elles disent ce qu'une image ne prouve pas : une tache d'inondation peut être une ombre
  de nuage (la NASA conseille la comparaison avec les fausses couleurs M11-I2-I1 de la même période) ; à 30 m, une date
  ne montre que les fauchées du jour, une zone vide n'a pas été observée ; une perturbation n'a pas de cause attribuée ;
  GPW est une estimation pour 2020, non un comptage. Délai habituel : 3 jours (inondations, IMERG, SO₂), 6 jours pour
  les produits à 30 m (servis 2 à 4 jours après le passage, selon la NASA).
- **`services/gibs_service.py`** : une mosaïque qui porte un millésime (`vintage_label`) n'a pas de date d'image ; un
  temps servi postérieur à l'an prochain (2899-12-31, temps fictif des couches intemporelles de GIBS) n'est jamais
  donné pour date (`date` et `latest_date` restent `None`). `routes.py` et `routes_gibs.py` transmettent
  `vintage_label`.
- **`static/js/satellite.js`** (`v=23`) :
  - message d'une mosaïque : son millésime (« estimation pour 2020 … »), sinon l'année de la mosaïque, sinon
    « mosaïque non datée par GIBS », jamais « mosaïque de null » ni « de 2899 » ;
  - attribution d'une couche GIBS, et des deux couches du mode comparaison : celle du catalogue, celle de GIBS à
    défaut (constat 29.2.4).
- **Méthodologie** : § 1.12, carte des produits GIBS : paragraphe des nouvelles couches ; une ligne du Journal.
- **Tests** : la liste des plages de l'annexe A (`test_layer_catalog_zoom.py`) compte les sept couches (29 couches GIBS,
  49 servies) : le contenu change, pas la règle.

### 29.2 Constats faits en chemin

1. **Temps fictif de GIBS** : GPW est servie au temps `2899-12-31`. Sans garde, le panneau aurait affiché « mosaïque de
   2899 ». Black Marble, servie au 01/01/2016, garde l'année de sa mosaïque.
2. **Couverture du jour à 30 m** : HLS Sentinel-2 était vide sur Paris les 02, 05 et 07/12 (aucune acquisition) et
   pleine en Rondônia le 07/12 ; HLS Landsat vide en Rondônia le 07/12, pleine le 06/12 ; OPERA vide dans l'est de
   l'Ukraine le 07/12, pleine les 03 et 05/12. Le premier essai de l'audit (« HLS vide sur Paris ») tenait à l'absence
   d'acquisition, pas au produit. La sonde du serveur (tuile 0/0/0) dit qu'une date est servie quelque part, pas sur la
   vue : d'où la description.
3. **« Pas de perturbation » est opaque** : la classe est servie en noir presque pur ; une zone observée sans
   perturbation se distingue d'une zone non acquise (fond visible). La description le dit (vu à l'essai, § 29.4).
4. **Attribution unique** : le panneau attribuait toute couche GIBS à « NASA EOSDIS GIBS », sans le fournisseur du
   produit ni, pour HLS Sentinel-2, la mention des données Copernicus. Corrigé pour toutes les couches GIBS.
5. **Inondations en décembre** : le 07/12 (produit d'un jour), les trois tuiles du monde au zoom 3 qui portaient le
   plus de pixels « inondation » couvraient 41 à 66° N (de 45 à 90° E, de 0 à 45° E, de 135 à 90° O) ; la vue du 08/12 sur la
   Sibérie occidentale est surtout grise (données insuffisantes). Ces taches ne sont pas vérifiées : la NASA cite les
   ombres de nuages et de relief et les roches volcaniques sombres comme sources de fausses inondations. Une raison de
   plus pour qu'aucune valeur n'en soit tirée.
6. **Écartés** : CO (AIRS L2, sur Aqua en fin de mission ; MOPITT, dernière image au 01/02/2025) ; inondations MODIS
   (deux couleurs seulement sur les tuiles essayées, contre quatre pour VIIRS ; MODIS Terra arrêté le 01/12/2026) ; eau de surface
   OPERA DSWx (recoupe les inondations, couverture du jour comme HLS). SO₂ d'OMI (Aura) servi, mais OMPS sur NOAA-20
   retenu, satellite en service.

### 29.3 Entrées du Trade-Bot : pas de bascule

Aucune : couches d'affichage, qu'aucun moteur ne lit.

### 29.4 Preuves et ce qui n'a pas été vérifié

**Essais de la source** (09/12/2026, 11:30 à 12:00 UTC) : capacités WMTS EPSG:3857 de GIBS ; requête HEAD de la tuile
0/0/0 de chaque produit (`layer-time-actual`) ; tuiles aux lieux cités au § 29.2, comptées en pixels non transparents et
en couleurs ; tables de couleurs officielles (`MODIS_Flood`, `OPERA_Vegetation_Disturbance_Status`,
`GPM_Precipitation_Rate`, `OMPS_SO2_Planetary_Boundary_Layer`, `GPW_Population_Density_2020`) ; descriptions de
Worldview. Dernières images servies : inondations et SO₂ au 09/12 (journée partielle), IMERG au 08/12, HLS et OPERA au
07/12, DSWx au 06/12.

**Tests** :
- `Flask/modules/satellite/tests/test_gibs_new_products.py`, 6 tests (catalogue réel ; service avec une fausse session
  HTTP aux réponses relevées) ;
- `static/js/tests/satellite_gibs_vintage_label.test.js`, 3 tests (message d'une mosaïque, attribution) ;
- sur l'ancien code (`455c8b9`), les 9 échouent (pour Black Marble, seulement faute du champ `vintage_label`) ;
- tests Node : 328 réussis ; module satellite, rapports et méthodologie : 693 réussis ; flake8 de la CI : 0.

**Essai dans un navigateur** (Chromium sans affichage, 09/12/2026). Page réelle du panneau, servie par le site ;
`satellite.js` et traductions de la branche ; catalogue et réponses de `/api/layer-url` produits par le code de la
branche exécuté localement, avec ses vérifications réelles sur GIBS (le site n'a ni S5 ni S21) ; tuiles demandées à
GIBS ; mesure d'audience bloquée, bannière refusée ; rien n'a été changé sur le serveur. Cinq liens :
- HLS Sentinel-2, Rondônia, 07/12, zooms 8 et 11 : « image du 07/12/2026 », une fauchée nuageuse sur le bas de la vue,
  le reste vide ; attribution « © NASA GIBS / HLS ; contient des données Copernicus Sentinel modifiées » ; 20 et 25
  tuiles servies ;
- inondations, Sibérie occidentale, 08/12, zoom 5 : « image du 08/12/2026 », surtout gris (données insuffisantes),
  quelques taches rouges entre Tobolsk et Tomsk, non vérifiées ; 20 tuiles ;
- GPW, Europe, zoom 4 : « estimation pour 2020 (GPWv4, révision 2015 des totaux de l'ONU) » ; 25 tuiles ;
- OPERA DIST, est de l'Ukraine, 05/12, zoom 8 : « image du 05/12/2026 », zone acquise en noir semée d'alertes, l'ouest
  de la vue non acquis ; 20 tuiles ;
- aucune erreur de script.

**Non vérifié** :
- le parcours sur le site déployé ;
- IMERG et SO₂ dans le navigateur (vérifiés par la route locale et des tuiles : servis, datés) ;
- la justesse des détections d'inondation et des alertes OPERA sur le terrain ;
- les quatre autres langues : les noms et descriptions des couches restent en français (3.9).

---

## 30. Compte rendu de S22 (3.1, images Copernicus datées) — 09/12/2026

Les tuiles Sentinel-2 du panneau étaient demandées à Copernicus sans `TIME` ni `MAXCC`. La documentation des paramètres
WMS de CDSE (relue le 09/12/2026) est claire : sans `TIME`, « la dernière image valide » est rendue. L'image n'avait
donc pas de date connue, et pouvait être ancienne, ou faite de plusieurs dates, sous le plafond de nuages de la
configuration de l'instance, que le panneau ignorait. Règle 2 de la vérité des données : une image sans date n'est pas
une mesure. S22 date chaque image et dit ses acquisitions. Aucune entrée d'OMEGA ni du Trade-Bot ne change.

### 30.1 Ce qui change

- **`services/copernicus_tiles.py`** :
  - `parse_period` lit la période (`from`, `to`, jours inclus) et le plafond de nuages (`maxcc`, 0 à 100). Une valeur
    absente ou invalide est refusée avec sa raison, rien n'est mis à sa place. La fin ne peut pas dépasser aujourd'hui
    (UTC) ; la période fait 366 jours au plus ;
  - `get_tile` refuse une tuile sans période (400), sans appel ni quota ;
  - avec une période, Copernicus reçoit `TIME`, `MAXCC` et `PRIORITY=mostRecent` (la plus récente au-dessus) ;
  - le cache porte la période : une autre période est une autre image.
- **`services/s2_acquisitions.py`** (nouveau) : acquisitions Sentinel-2 L2A qui recoupent une emprise (5° de côté au
  plus), dans la période, sous le plafond, lues sur le catalogue STAC public de CDSE :
  - sans jeton et hors du quota des tuiles ;
  - par passage (heure à la seconde, satellite), avec les produits de la vue (tuiles MGRS) et leur couverture
    nuageuse, du plus récent au plus ancien ;
  - plus de 100 produits : la liste est dite tronquée (les plus récents) ;
  - lecture gardée une heure ; échec dit avec sa raison, jamais une liste vide à sa place.
- **`routes.py`** :
  - la route des tuiles exige la période (400 `invalid_period` sinon) ;
  - `/satellite/api/copernicus/acquisitions` (nouvelle) ;
  - `/api/layer-url/copernicus_*` dit que la période est requise.
- **`static/js/satellite.js`** (`v=24`) :
  - une barre « Jusqu'au … Période … Nuages ≤ … » s'affiche avec une couche Copernicus : 30 jours jusqu'à aujourd'hui
    et 30 % par défaut ; 1, 7, 90 ou 365 jours ; 10, 50 ou 100 % ;
  - sous la barre, les acquisitions de la vue : « En chaque point, la plus récente qui le couvre parmi : 06/12/2026
    07:02 UTC S2C (7 %) … ». L'infobulle donne les nuages de chaque produit. Un clic n'affiche que ce jour
    (« Acquisition : … ») ;
  - les dates sont relues quand la vue sort de l'emprise lue (vue agrandie d'un quart de chaque côté), ou que la
    période change ;
  - aucune acquisition : « l'image est vide ; élargir la période ou le plafond » ; catalogue en échec : « l'image
    n'est pas datée » ; vue trop large : « rapprocher la vue » ;
  - message de chargement : la période et le plafond, « moyenne de chaque produit, pas de la vue » ;
  - une tuile redemandée garde sa période (l'ancien code coupait l'adresse au `?`, le serveur l'aurait refusée) ;
  - liens (S16) : `date` (fin de la période), `days` et `maxcc` ; une valeur hors des choix est ignorée et dite.
- **`templates/satellite_panel.html`** : barre de la période et son style, à gauche de la carte, jamais sous le
  panneau des contrôles (constat 30.2.3) ; `satellite.js?v=24`.
- **`static/i18n/*.json`** : `sat.period_to`, `sat.period_days`, `sat.maxcc` (5 langues).
- **Méthodologie** : § 1.12, paragraphe des images Copernicus datées ; une ligne du Journal.
- **Tests existants adaptés** : `test_copernicus_tiles.py` et `satellite_copernicus_tiles.test.js` passent une période
  (une tuile sans période est désormais refusée) ; les deux fixtures de ce fichier sont partagées avec le nouveau.

### 30.2 Constats faits en chemin

1. **`MAXCC` porte sur le produit** : la documentation le dit (« moyenne du produit, pas exacte pour la vue ») ; une
   image peut être plus nuageuse que le plafond. Le panneau le dit à chaque chargement.
2. **Emprise des dates** : au zoom 10, départ des couches Copernicus, une vue fait 1,4° (1 024 px) à 2,6° (1 920 px)
   de large. La première limite (2°) aurait empêché de lire les dates au zoom de départ ; elle est de 5°.
3. **Barre sous les contrôles** : centrée comme celle des millésimes, la barre passait sous le panneau des contrôles
   et coupait les dernières dates (vu à l'essai). Elle est ancrée à gauche, avec une largeur bornée.
4. **Filtre du catalogue** : le STAC de CDSE refuse `cql2-text` (« Input should be 'cql-json' or 'cql2-json' ») ;
   `cql2-json` est employé.
5. **Préexistant, laissé** : `port_occupancy.py` demande déjà `TIME` et `MAXCC`, mais ne lit pas la date de l'image
   qu'il compte (Q14 couvre déjà ce fichier) ; les anciennes tuiles du cache (sans période dans leur clé) ne sont plus
   lues et partent avec l'expiration de 24 h.

### 30.3 Entrées du Trade-Bot : pas de bascule

Aucune : couche d'affichage, qu'aucun moteur ne lit.

### 30.4 Preuves et ce qui n'a pas été vérifié

**Essais de la source** (09/12/2026), sans jeton, sur le catalogue STAC public de CDSE (aucune tuile Copernicus
demandée, quota du compte) :
- Paris, 0,2° de côté, du 10/11 au 08/12 : 17 produits, de 3,5 à 100 % de nuages ;
- même vue, nuages ≤ 30 % depuis le 01/10 : 4 produits ;
- Paris, 3,9° de côté, 30 jours : 27 produits et 10 passages sous 30 % ; sans plafond, 100 produits, liste tronquée ;
- détroit d'Ormuz, 1° de côté, ≤ 10 % : 18 produits, 6 passages ;
- Kharkiv, le seul 05/12 : aucun produit ;
- réponses en 0,9 à 1,5 s.

Documentation relue : paramètres WMS (`TIME`), paramètres additionnels (`MAXCC`, `PRIORITY`), API Catalogue, page des
quotas.

**Tests** :
- `Flask/modules/satellite/tests/test_copernicus_period.py`, 25 tests (période ; tuiles ; acquisitions sur les
  réponses réelles du catalogue, dont un passage sur deux tuiles MGRS ; routes) ;
- `static/js/tests/satellite_copernicus_period.test.js`, 8 tests ;
- sur l'ancien code (`11947c5`), les 8 tests Node échouent ; le fichier Python ne s'y charge pas (`parse_period` et
  `s2_acquisitions` n'existent pas), et la route y servait une tuile sans période ;
- tests Node : 336 réussis ; module satellite, rapports et méthodologie : 718 réussis ; flake8 de la CI : 0.

**Essai dans un navigateur** (Chromium sans affichage, 09/12/2026). Page réelle du panneau, servie par le site, dans
laquelle le navigateur local insère la barre de la période. Dates d'acquisition produites par le code de la branche,
exécuté localement, sur le catalogue STAC réel. Tuiles Copernicus remplacées par une image doublure (quota du compte,
identifiants sur le serveur seulement), dont l'adresse demandée est consignée. Mesure d'audience bloquée, bannière
refusée ; rien n'a été changé sur le serveur.

Le lien `?layer=copernicus_s2_truecolor&maxcc=10&lat=27.15&lon=56.25&z=10` (Bandar Abbas) :
- barre « 09/12/2026, 30 j, 10 % » ;
- 8 tuiles demandées avec `from=2026-11-10&to=2026-12-09&maxcc=10` ;
- message « période du 10/11/2026 au 09/12/2026, nuages ≤ 10 % (moyenne de chaque produit, pas de la vue) » ;
- 14 passages lus, de « 06/12/2026 07:02 UTC S2C (7 %) » à « 25/11/2026 06:42 UTC S2B (0 %) », « et 8 autres ».

Un clic sur « 05/12/2026 06:53 UTC S2A (0–6 %) » :
- 8 nouvelles tuiles, avec `from=2026-12-05&to=2026-12-05` ;
- la barre passe à « 05/12/2026, 1 j » et dit « Acquisition : 05/12/2026 06:53 UTC S2A (0–6 %) » ;
- le lien de la vue devient `date=2026-12-05&days=1` ;
- aucune erreur de script.

**Non vérifié** :
- une vraie tuile Copernicus avec `TIME`, `MAXCC` et `PRIORITY` (quota du compte ; identifiants sur le serveur) :
  première commande du § 8.6 après le déploiement, puis une vue dans le panneau ;
- que les acquisitions montrées par Sentinel Hub soient exactement celles du catalogue STAC (même archive, mais
  index distincts ; le plafond de Sentinel Hub peut lire une autre mesure de nuages que `eo:cloud_cover` du L2A) ;
- les couches de l'instance qui liraient le niveau L1C (mêmes passages, nuages possiblement différents) : la
  configuration de l'instance est dans le compte, non lue ici.

---

## 31. Compte rendu de S23 (3.2, rideau de comparaison) — 09/12/2026

Le mode comparaison superposait deux images GIBS en transparence (« Fusion »), à 50 % chacune, au-dessus de la couche
active restée sur la carte : trois images mêlées, sans que l'on sache laquelle on voyait. Il ne valait que pour les
couches GIBS datées. S23 le remplace par un rideau : deux images de la même couche, de part et d'autre d'une ligne que
l'on fait glisser, chacune avec sa date. Aucune entrée d'OMEGA ni du Trade-Bot ne change.

### 31.1 Ce qui change

- **`static/js/satellite.js`** (`v=25`) :
  - `_compareKind` : ce que l'on peut comparer. Deux dates d'une couche GIBS datée, deux périodes d'une couche
    Copernicus (même durée et même plafond de nuages que la période affichée, S22), deux millésimes de Sentinel-2
    cloudless (S20). Toute autre couche : refus dit ;
  - valeurs proposées : GIBS, la date affichée et 30 jours avant ; Copernicus, la fin de la période affichée et une
    période plus tôt ; millésimes, le plus ancien et celui affiché ;
  - chaque côté porte une étiquette sur la carte : « A — image du 07/11/2026 (demandée : 08/11/2026) » (date servie
    par GIBS, lue par le serveur), « A — image du 13/11/2026, nuages ≤ 10 % », « A — mosaïque 2019 » ;
  - un côté sans image, ou une date invalide : pas de comparaison, la raison est dite, la couche active reste ;
  - découpage : chaque image est coupée à la verticale du rideau (A à gauche, B à droite), en coordonnées de calque,
    recalculées à chaque déplacement de la carte. Le rideau suit le curseur de la barre, ou sa poignée sur la carte
    (la carte ne glisse pas pendant ce temps) ;
  - la couche active sort de la carte pendant la comparaison et revient à la sortie. Changer la date, la période ou le
    millésime affiché, ou changer de couche, retire le rideau. La barre du millésime, qui parle de la couche retirée,
    se masque le temps de la comparaison ;
  - Copernicus : les tuiles des deux images sont comptées dans le quota, et le message le dit ; une tuile refusée y est
    redemandée puis expliquée comme celles de la couche (S13).
- **`templates/satellite_panel.html`** :
  - contrôles de la comparaison : dates A et B, ou millésimes A et B selon la couche ; « Rideau (A à gauche, B à
    droite) » au lieu de « Fusion » ;
  - la barre passe en bas de la carte (les barres de la date, du millésime et de la période occupent le haut) ;
  - style du rideau, de sa poignée et des étiquettes ; `satellite.js?v=25`.
- **`static/i18n/*.json`** : `sat.compare_year_a`, `sat.compare_year_b`, `sat.compare_curtain` (5 langues).
- **Méthodologie** : § 1.12, paragraphe de la comparaison ; une ligne du Journal.

### 31.2 Constats faits en chemin

1. **La couche active sous la fusion** : l'ancienne comparaison laissait la couche active à 100 % sous les deux images
   à 50 % ; ce que l'on voyait n'était ni A ni B.
2. **Comparaison relancée sans le dire** : l'ancien code relançait la comparaison à chaque sélection d'une couche GIBS
   en mode comparaison, avec les dates A et B restées dans la barre, et laissait les deux images en place quand la date
   de la couche active changeait. Le rideau se retire désormais dans les deux cas, et l'on relance soi-même.
3. **Pas de bibliothèque de rideau dans le projet** (recherche faite) : le découpage est écrit à la main, sur le même
   principe que l'extension `leaflet-side-by-side` (propriété `clip` du conteneur de chaque couche).
4. **Barre du millésime** : vue à l'essai, elle disait « 2025 » pendant une comparaison 2019 / 2024 ; masquée pendant
   la comparaison.

### 31.3 Entrées du Trade-Bot : pas de bascule

Aucune : affichage, qu'aucun moteur ne lit.

### 31.4 Preuves et ce qui n'a pas été vérifié

**Tests** : `static/js/tests/satellite_compare_curtain.test.js`, 7 tests :
- GIBS, deux dates et leur découpage, la couche active retirée ;
- le rideau suit le curseur, la poignée et la carte ;
- Copernicus, deux périodes ;
- millésimes, et retour de leur barre ;
- un côté sans image ;
- la sortie et un changement de date ;
- une couche sans comparaison.

Sur l'ancien code (`3bfe131`), les 7 échouent. Tests Node : 343 réussis ; aucun code Python changé (suites du module
satellite, des rapports et de la méthodologie : 718 réussis) ; flake8 de la CI : 0.

**Essai dans un navigateur** (Chromium sans affichage, 09/12/2026). Page réelle du panneau, servie par le site, dont le
style et les contrôles de la comparaison sont remplacés par ceux du gabarit de la branche ; `satellite.js` et
traductions de la branche. Catalogue et réponses de `/api/layer-url` produits par le code de la branche, exécuté
localement, avec ses vérifications réelles sur GIBS ; tuiles réelles de GIBS et d'EOX. Mesure d'audience bloquée,
bannière refusée ; rien n'a été changé sur le serveur.

1. **Barrage de la Renaissance** (zoom 11), millésimes 2019 et 2024 :
   - deux images de 25 tuiles chacune, servies ;
   - étiquettes « A — mosaïque 2019 » et « B — mosaïque 2024 » ;
   - la retenue est vide à gauche, pleine à droite ;
   - la poignée tirée à la souris met le rideau à 29 % ;
   - à la sortie, la couche active revient et le rideau disparaît.
2. **VIIRS NOAA-21, delta du Nil** (zoom 6), 08/11 et 08/12/2026 :
   - étiquettes « A — image du 08/11/2026 » et « B — image du 08/12/2026 » ;
   - 20 tuiles de chaque date, servies.

Aucune erreur de script.

**Non vérifié** :
- la comparaison Copernicus avec de vraies tuiles (quota du compte ; identifiants sur le serveur). Les adresses des
  deux périodes sont vérifiées par les tests ;
- les écrans tactiles (la poignée suit les événements de pointeur, qui couvrent le toucher, sans essai sur un
  appareil) ;
- les quatre autres langues à l'écran.

---

## 32. Compte rendu de S24 (3.8, lecture des couches GIBS par leurs tables de couleurs) — 09/12/2026

Aucune valeur des couches GIBS ne se lisait ; l'heuristique de « fraction de vert » avait été retirée par S11 (0.8),
faute de fondement. GIBS publie, pour chaque produit coloré, la table officielle qui associe une couleur à un intervalle
de valeurs (ou à une classe). S24 lit une couche en un point par cette table, et rend l'intervalle tel quel (règle 7).
Aucune valeur lue n'entre dans un calcul : aucune entrée d'OMEGA ni du Trade-Bot ne change.

### 32.1 Ce qui change

- **`services/gibs_colormap.py`** (nouveau) :
  - lit la table officielle (`colormaps/v1.3/<table>.xml`), une fois par jour : intervalles `[a,b)`, `(a,b]`, `[a]`,
    `±INF`, unité, texte de la légende ; classes des tables de classification ; entrées transparentes ;
  - une couleur partagée par des intervalles contigus donne leur réunion ; par des valeurs non contiguës, elle n'est
    pas lue ;
  - un point : pixel de l'image servie (date vérifiée par S5), au niveau natif de la couche, dans la tuile de 256 px ;
    tuiles gardées 10 minutes ;
  - réponse : l'intervalle ou la classe, la date de l'image, la taille du pixel au sol, le nom et l'adresse de la
    table. Un pixel transparent ne donne aucune valeur, avec la liste de ce qu'il peut être (pas de donnée, ou valeurs
    que la table ne colore pas). Une couleur absente de la table, ou un pixel semi-transparent : aucune valeur, jamais
    la couleur « la plus proche ».
- **`services/layer_catalog.py`** :
  - `gibs_colormap` sur les 17 couches dont les tuiles ont été essayées (§ 32.4), et sur elles seules ;
  - le commentaire des couches thermiques I5 dit qu'aucune valeur n'en entre dans un calcul, et qu'une valeur cliquée
    s'affiche en intervalle.
- **`routes.py`** : `/satellite/api/gibs/value?layer=…&lat=…&lon=…&date=…`. Couche sans table : 422 ; point invalide :
  400 ; image absente : 404 ; source en échec : 503 ; toujours avec la raison.
- **`static/js/satellite.js`** (`v=26`) :
  - un clic sur la carte d'une couche lisible ouvre la valeur du point, par exemple « 280,3 à 281 K (7,15 à 7,85 °C) /
    image du 07/12/2026 · pixel d'environ 265 m · table officielle GIBS VIIRS_Brightness_Temp_BandI5 » ;
  - les classes connues sont dites en français, les autres avec « (libellé NASA) » ;
  - pas de lecture pendant une comparaison ni pendant le tracé d'une zone ;
  - le message de chargement d'une couche lisible le dit (« clic sur la carte : valeur du point, en intervalle »).
- **Méthodologie** : § 1.12, paragraphe de la lecture des couches ; une ligne du Journal.

### 32.2 Constats faits en chemin

1. **Encodage des tables** : GIBS sert les tables sans jeu de caractères dans l'en-tête ; lues comme texte, les unités
   sortaient en « Â°C ». Elles sont lues en octets, et l'encodage déclaré dans le XML (UTF-8) fait foi.
2. **Couleurs partagées** : dans la table du SO₂ d'OMPS, six couleurs valent chacune deux intervalles voisins (par
   exemple 3,7500 à 3,7625 et 3,7625 à 3,7750 DU). Leur réunion est rendue, sans texte de légende, qui ne valait que
   pour le premier intervalle.
3. **Pluie et neige** (IMERG) : deux tables dans le même fichier, sans couleur commune ; la quantité lue (pluie ou
   neige) est donc connue.
4. **Exclues** : la bande jour/nuit de VIIRS (91 % des pixels dans sa table au niveau natif) et l'infrarouge de
   Himawari (image RVBA, 74 à 92 %). Black Marble et les composites de feux de GOES n'ont pas de table.
5. **Transparents** : pour le NDVI, l'eau, la neige et les nuages (NDVI sous 0,0001) sont transparents, comme
   l'absence de donnée ; la réponse ne les distingue pas, et le dit. Pour IMERG, « pas de donnée » ou « négligeable »
   (moins de 0,1 mm/h).

### 32.3 Entrées du Trade-Bot : pas de bascule

Aucune : la valeur lue s'affiche. L'usage par les rapports ou par des indicateurs est posé en Q18.

### 32.4 Preuves et ce qui n'a pas été vérifié

**Essais de la source** (09/12/2026), sur les tuiles réelles de GIBS (un lieu par produit, niveau natif et niveaux
inférieurs) :
- part des pixels opaques dont la couleur est exactement une entrée de la table : 100 % pour les 17 produits retenus
  (NDVI NOAA-20 et Aqua, SST et glace de mer GHRSST, LST, aérosols, neige, vapeur d'eau, brillance I5 des deux
  satellites de jour et de nuit, inondations, OPERA DIST, IMERG, SO₂, GPW), tous en PNG à palette ;
- 91 et 98 % pour la bande jour/nuit, 74 et 92 % pour Himawari : non retenus.

Lectures réelles par le code de la branche :
- NDVI du delta du Nil : 0,5626 à 0,5701 ;
- température de surface de la mer au large de la Sicile : 18,90 à 19,05 °C ;
- brillance I5 de nuit au Caire, le 07/12 : 280,3 à 281,0 K ;
- température de surface du sol dans le désert occidental : 305,6 à 306,2 K ;
- aérosols : 0,155 à 0,16 ;
- GPW à Paris : « ≥ 1000 » hab./km² ;
- OPERA dans l'est de l'Ukraine : « No Disturbance » ;
- inondations en Sibérie occidentale : « Insufficient Data » ;
- NDVI en mer : transparent ;
- bande jour/nuit : refusée (`not_readable`).

**Tests** :
- `Flask/modules/satellite/tests/test_gibs_colormap.py`, 23 tests (intervalles, tables, couleurs partagées, pixel et
  taille, lecture, catalogue, route), sur des extraits mot pour mot des tables officielles ;
- `static/js/tests/satellite_gibs_value.test.js`, 6 tests ;
- sur l'ancien code (`4ef2bca`), le fichier Python ne se charge pas (module absent), et 5 des 6 tests Node échouent.
  Le sixième (une couche sans table ne demande rien) y passe, puisque rien n'était lu ;
- tests Node : 349 réussis ; module satellite, rapports et méthodologie : 741 réussis ; flake8 de la CI : 0.

**Essai dans un navigateur** (Chromium sans affichage, 09/12/2026). Page réelle du panneau, servie par le site, avec
le style, les contrôles, `satellite.js` et les traductions de la branche. Catalogue, `/api/layer-url` et
`/api/gibs/value` produits par le code de la branche, exécuté localement, sur GIBS réel ; tuiles réelles. Mesure
d'audience bloquée, bannière refusée ; rien n'a été changé sur le serveur.

Un clic sur la carte a donné :
- I5 de nuit au Caire : « 280,3 à 281 K (7,15 à 7,85 °C) / image du 07/12/2026 · pixel d'environ 265 m · table
  officielle GIBS VIIRS_Brightness_Temp_BandI5 » ;
- SST au large de la Sicile : « 18,9 à 19,05 °C » ;
- NDVI dans le delta : « 0,6101 à 0,6201 » (le point cliqué n'est pas exactement celui de la lecture précédente) ;
- NDVI en mer : « Aucune valeur lisible : pas de donnée, ou -0,2 à -0,0999, ou -0,0999 à 0,0001 (indiscernables :
  la table ne les colore pas) » ;
- OPERA en Ukraine : « observé, sans perturbation » ;
- bande jour/nuit : aucune fenêtre.

Aucune erreur de script.

**Non vérifié** :
- toutes les entrées de chaque table : un lieu et deux niveaux par produit ;
- qu'une table ne change pas sans que la date de l'image change (la table est relue chaque jour ; une image ancienne
  lue avec une table révisée depuis n'est pas détectée) ;
- les quatre autres langues : les textes de la fenêtre sont en français.

---

## 33. Compte rendu de S25 (3.9, traduction des couches) — 09/12/2026

Le site parle cinq langues ; les 49 couches du panneau n'avaient que leur nom et leur description en français. S25 les
traduit en anglais, espagnol, chinois et russe. Ces descriptions portent des réserves (« une zone vide n'a pas été
acquise », « les ombres de nuages peuvent passer pour de l'eau », « une estimation pour 2020 ») ; une traduction qui les
perdrait ou en changerait un nombre dirait autre chose que la source. Aucune entrée d'OMEGA ni du Trade-Bot ne change.

### 33.1 Ce qui change

- **`Flask/modules/satellite/layer_i18n.json`** (nouveau) :
  - pour chaque couche, le nom et la description en quatre langues (27 700 caractères), traduits phrase par phrase,
    sans rien ajouter ;
  - l'empreinte (SHA-1, 12 caractères) du français qu'elle rend.
- **`services/layer_catalog.py`** :
  - `_attach_translations` joint à chaque couche ses traductions (`i18n`), seulement si l'empreinte est celle du
    français actuel. Sinon : aucune traduction servie, le panneau garde le français, et le journal du serveur nomme les
    couches dont la traduction est périmée ;
  - fichier absent ou illisible : tout en français, sans erreur ;
  - une couche ajoutée plus tard (couches EOS avec une clé, par exemple) garde son français.
- **`static/js/satellite.js`** (`v=27`) :
  - les cartes des couches, la liste de la couche active, le libellé de la comparaison et la recherche prennent le
    texte de la langue du site (`window.i18n.currentLang()`), à défaut le français ;
  - à l'événement `i18n:ready` (dictionnaire chargé, ou langue changée par le drapeau), cartes et liste sont redites, la
    couche active et le fond choisis restent sélectionnés ;
  - la recherche trouve le texte affiché et celui du catalogue : une recherche en français trouve toujours ;
  - les messages du panneau restent en français et y nomment la couche en français.
- **`static/js/i18n.js`**, **`templates/base.html`**, **`templates/base_emma.html`** : version des dictionnaires
  relevée à `20261209` (constat 33.2.2).
- **Méthodologie** : § 1.12, paragraphe des langues ; une ligne du Journal.

### 33.2 Constats faits en chemin

1. **Textes du panneau en français** : vus à l'essai en chinois, les badges des cartes (« Fond de carte »,
   « Thematique », « Avance »), le bloc Copernicus, la santé des sources, les barres de la date et de la période, les
   messages et les fenêtres de lecture sont écrits en français dans `satellite.js` ou le gabarit, hors des
   dictionnaires du site. Ce n'était pas l'objet de 3.9 (les couches) ; c'est à faire (« 3.10 », proposé ici).
2. **Version des dictionnaires** : `i18n.js` demandait `/static/i18n/<langue>.json?v=20261208`, version fixée par S1.
   Les clés ajoutées depuis (millésime, période, rideau, S20 à S25) auraient pu rester absentes d'un dictionnaire déjà
   en cache HTTP du navigateur. Version relevée.
3. **Nombres d'une langue à l'autre** : le test qui compare les nombres de chaque traduction à ceux du français a
   trouvé une seule différence, voulue : « 12,5 millions » s'écrit en chinois « 1250 万 » (万 vaut dix mille).
   L'équivalence est déclarée dans le test.
4. **Fond par défaut non marqué** (préexistant, laissé) : au chargement, la carte du fond par défaut n'est pas marquée
   comme choisie ; seul un fond choisi l'est.

### 33.3 Entrées du Trade-Bot : pas de bascule

Aucune : textes d'affichage.

### 33.4 Preuves et ce qui n'a pas été vérifié

**Tests** :
- `Flask/modules/satellite/tests/test_layer_i18n.py`, 4 tests (chaque couche a ses quatre traductions, du français
  actuel ; mêmes nombres dans chaque langue ; traduction périmée non servie ; fichier absent) ;
- `static/js/tests/satellite_layer_i18n.test.js`, 5 tests ;
- sur l'ancien code (`b85cdb1`), les 4 tests Python échouent (même avec le fichier de traductions présent), et 4 des
  5 tests Node. Le cinquième (sans traduction servie : le français) y passe, puisque tout y était en français ;
- tests Node : 354 réussis ; module satellite, rapports et méthodologie : 745 réussis ; flake8 de la CI : 0.

**Essai dans un navigateur** (Chromium sans affichage, 09/12/2026). Page réelle du panneau, servie par le site, avec
le style, les contrôles, `satellite.js`, `i18n.js` et les dictionnaires de la branche. Catalogue produit par le code de
la branche, exécuté localement. Langue choisie comme le visiteur la choisit (choix gardé du moteur de langue du site).
Mesure d'audience bloquée ; rien n'a été changé sur le serveur.
- **En anglais** : « HLS Sentinel-2 natural colour (30 m) », « VIIRS Floods (3-day window) », « GEOPOL — local dark
  basemap », avec leurs descriptions ; même nom dans la liste de la couche active, couche sélectionnée.
- **En chinois** : « HLS Sentinel-2 自然色（30 米） », « VIIRS 洪水（3 天窗口） », « GEOPOL — 本地深色底图 ».
- **Passage au russe** par le moteur de langue du site : cartes et liste redites (« HLS Sentinel-2 естественные цвета
  (30 м) »), sélection gardée.

Aucune erreur de script.

**Non vérifié** :
- la qualité des traductions par un locuteur de chaque langue : elles ont été relues à l'écriture, et le test des
  nombres garde les valeurs, pas le sens ;
- l'affichage de l'imagerie HLS dans cet essai : la page du site ne connaît pas encore la couche ; l'essai portait sur
  les textes.

---

## 34. Compte rendu de S26 (3.10, textes propres au panneau) — 09/12/2026

S25 avait traduit les couches ; les textes du panneau lui-même restaient en français. C'était le cas de :
- 48 messages ;
- les badges, les barres de la date, du millésime et de la période ;
- les fenêtres de lecture d'un point, des feux et des points chauds ;
- la santé des sources, les liens, la comparaison et la détection par zone.
S26 les fait suivre la langue du site. Aucune entrée d'OMEGA ni du Trade-Bot ne change.

### 34.1 Ce qui change

- **`static/js/satellite.js`** (`v=28`) :
  - `satT('clé', 'texte français', {valeurs})`. Le français reste écrit dans le code, comme source et comme repli. Les
    autres langues sont dans les dictionnaires du site, sous `sat_ui.<clé>`, avec `{valeur}` pour ce qui est inséré ;
  - 286 appels, 238 clés, convertis en dix lots, avec les tests existants relancés après chacun ;
  - dates longues et nombres à la manière de la langue : « 7 December 2026 », « 2026年12月7日 » ; virgule
    décimale en français, espagnol et russe, point en anglais et en chinois ;
  - les noms de couches insérés dans les messages sont ceux de la langue (S25) ;
  - les problèmes d'un lien sont redits quand ils sont montrés : lus au tout début, avant le dictionnaire, ils restaient
    en français (vu à l'essai) ;
  - `escapeHtml` n'emploie plus le DOM, et échappe les mêmes caractères que le navigateur (`&`, `<`, `>`). Il servait
    désormais dans des fonctions appelées avant la page, et dans les doublures des tests.
- **`templates/satellite_panel.html`** :
  - le titre et la mention « non publiée » de la légende des feux ont leur clé ;
  - le script du compteur de tuiles Copernicus, du bandeau de quota et du bouton Copernicus demande ses traductions
    au moteur du site (constat 34.2.1) ;
  - l'infobulle du compteur est traduite ;
  - `satellite.js?v=28`.
- **`static/i18n/*.json`** : section `sat_ui` de 238 textes dans les cinq langues. Le français de `fr.json` est la
  référence de ce que les traductions rendent.
- **Méthodologie** : § 1.12, paragraphe des langues complété ; une ligne du Journal.

### 34.2 Constats faits en chemin

1. **Traductions jamais appelées** : le script du gabarit demandait ses textes à `window.I18N`, alors que le moteur de
   langue du site s'expose sous `window.i18n`. Les clés existaient dans les cinq langues (compteur de tuiles, bandeau
   de quota, bouton Copernicus), mais le français s'affichait toujours. Réparé ici. **`templates/ia_analysis.html` a le
   même défaut** : non réparé, hors du module satellite (à reprendre avec son module).
2. **Français corrigé en chemin** (textes affichés) :
   - « Avance » devient « Avancé », « Thematique » « Thématique », « chargee » « chargée » ;
   - « Intelligence », anglicisme, devient « Renseignement » ;
   - « Mode avance active avec succes » devient « Mode avancé activé », « Couche supprimee » « Couche retirée » ;
   - le message « Non disponible (pip install ultralytics) », une commande de serveur montrée aux visiteurs, devient
     « Non disponible (module de détection absent du serveur) » ;
   - la couverture nuageuse d'une infobulle passe à la virgule décimale (« 3,52 % ») : un test de S22 qui attendait
     « 3.52 % » a été mis à jour.
3. **Ce qui reste en français, et pourquoi** :
   - les raisons envoyées par le serveur (« période absente… », « Aucune image GIBS pour le… ») : écrites par le
     serveur, en français ;
   - les traces de la console ;
   - les libellés NASA inconnus, qui portent la mention « (libellé NASA) » ;
   - les noms propres et les attributions.
4. **Pluriels** : le russe et le chinois n'ont pas la règle du français. Les messages comptés y sont écrits sous une
   forme qui ne dépend pas du nombre (« обнаружений: {n} »).

### 34.3 Entrées du Trade-Bot : pas de bascule

Aucune : textes d'affichage.

### 34.4 Preuves et ce qui n'a pas été vérifié

**Tests** :
- `Flask/modules/satellite/tests/test_panel_i18n.py`, 3 tests (lancés par la CI) :
  - le français de chaque appel est celui de `fr.json` ;
  - chaque clé est dans les cinq langues, aucune orpheline ;
  - mêmes valeurs insérées et mêmes nombres dans chaque langue ;
  - le script du gabarit est lu aussi ;
- `static/js/tests/satellite_panel_i18n.test.js`, 4 tests sur les vrais dictionnaires :
  - anglais, chinois, russe ;
  - repli français ;
  - lecture d'un point en anglais ;
  - classes et santé des sources en chinois ;
- sur l'ancien code (`3ef3f5c`), les 3 tests Python et les 4 tests Node échouent ;
- tests Node : 358 réussis, dont tous les tests antérieurs en français, inchangés sauf celui de la virgule décimale ;
  module satellite, rapports et méthodologie : 748 réussis ; flake8 de la CI : 0.

**Essai dans un navigateur** (Chromium sans affichage, 09/12/2026). Page réelle du panneau, servie par le site, avec le
style, les contrôles, `satellite.js`, `i18n.js` et les dictionnaires de la branche. Catalogue, `/api/layer-url` et
`/api/gibs/value` produits par le code de la branche, exécuté localement, sur GIBS réel. Mesure d'audience bloquée ;
rien n'a été changé sur le serveur.

Lien utilisé : `?layer=gibs_viirs_n21_i5_night&date=2026-12-07&…&days=12`, puis un clic au Caire.

En anglais :
- messages : « 49 layers available », « VIIRS NOAA-21 Thermal I5 (Night) — image of 07/12/2026 — click on the map:
  value of the point, as an interval », « Link: period "12" invalid (1, 7, 30, 90, 365 days), ignored » ;
- badges « Thematic », plage de zoom en anglais ;
- fenêtre du clic : « 280.3 to 281 K (7.15 to 7.85 °C) / image of 07/12/2026 · pixel of about 265 m · official GIBS
  table … » ;
- date « 7 December 2026 ».

En chinois :
- les mêmes, en chinois (« 49 个图层可用 », « 链接：时段“12”无效（1, 7, 30, 90, 365 天），已忽略 », « 280.3 至 281 K ») ;
- date « 2026年12月7日 », badges « 专题 », bloc Copernicus « Copernicus 已启用 ».

Aucune erreur de script.

**Non vérifié** :
- la relecture des traductions par un locuteur de chaque langue ; le test garde les valeurs et les nombres, pas le
  sens ;
- l'espagnol et le russe à l'écran (dictionnaires vérifiés par les tests) ;
- la détection par zone (YOLO) à l'écran : textes convertis, fonction non lancée dans l'essai.

---

## 35. Compte rendu de S27 (4.3, protocole des lumières nocturnes) — 09/12/2026

Q7 (08/12) ouvre l'étude « lumières nocturnes », protocole fixé avant tout calcul. S27 écrit ce protocole :
`Flask/modules/satellite/protocols/night_lights.md`, sur le modèle des protocoles des autres études du projet
(`Flask/modules/archive/protocols/`). **Aucune valeur de radiance n'a été lue ni calculée.** Aucun code, aucune donnée :
le protocole attend la validation de ses choix par l'auteur (Q19). Aucune entrée d'OMEGA ni du Trade-Bot ne change ;
la méthodologie publique n'est pas modifiée, rien n'étant en service.

### 35.1 Ce que fixe le protocole

- **Question** : une baisse de radiance nocturne des surfaces éclairées d'une zone, au-delà de sa variabilité
  ordinaire, coïncide-t-elle avec les coupures de courant documentées, et à quel taux de fausses alertes ?
- **Données** : NASA Black Marble VJ146A2 (NOAA-20, quotidien, 500 m, depuis le 19/01/2018, corrigé de l'atmosphère et
  du clair de lune), et VJ246A2 (NOAA-21) en série distincte ; la couche « comblée », qui met une valeur ancienne à la
  place d'une absence, n'est jamais lue.
- **Zones** : pays configurés de l'indice de conflit et des théâtres d'OMEGA, sans liste propre à l'étude ;
  surfaces éclairées tirées de l'année précédente.
- **Ignorance** : nuages, neige, Lune et absences élargissent l'intervalle, jamais remplacés par une valeur. Le rapport
  à l'année précédente est un intervalle dont la largeur est la part non observée ; une zone-nuit vue à moins de 50 %
  est « non lisible ».
- **Signal** : la borne haute de l'intervalle sous le 5e centile de l'année précédente.
- **Validation** : registre des coupures documentées, fermé avant tout calcul pour 2019 à aujourd'hui, puis tenu au fil
  de l'eau ; taux de détection et de fausses alertes publiés avec leurs intervalles.
- **Usage** : au mieux un affichage exploratoire dans le panneau ; toute entrée dans OMEGA serait une autre décision,
  avec son propre protocole.

### 35.2 Constats faits en chemin

1. **Suomi NPP arrêté** (02/11/2026) : les produits Black Marble historiques (VNP46) n'avancent plus ; les produits
   NOAA-20 (VJ146) et NOAA-21 (VJ246, dont une version en temps quasi réel publiée en septembre 2026) prennent la suite.
2. **Délai du produit standard** : le catalogue d'Earth Engine arrête VJ146A2 au 03/11/2026, cinq semaines avant le
   09/12. Le délai de LAADS reste à relever, sans lire de radiance, avant toute collecte (N2).
3. **Drapeau « aberrant »** : la NASA classe en qualité médiocre (2) les valeurs aberrantes ; une coupure peut y tomber.
   Le protocole garde ce drapeau et publie sa part (choix C3 à valider).
4. **Guide de la collection 2.0** : son téléchargement a été refusé (403) le 09/12 ; le guide 1.3, lu, décrit les mêmes
   couches et drapeaux. À lire avant la validation.
5. **Accès** : LAADS demande un compte Earthdata et un jeton, à créer par l'auteur et à garder sur le serveur (comme la
   clé FIRMS).

### 35.3 Entrées du Trade-Bot : pas de bascule

Aucune.

### 35.4 Ce qui n'a pas été vérifié

- Le délai réel de publication de VJ146A2 et VJ246A2 sur LAADS, et l'existence des tuiles de chaque zone.
- Le guide de la collection 2.0 (téléchargement refusé).
- Le volume des tuiles à lire par nuit pour l'ensemble des zones configurées.

---

## 36. Compte rendu de S28 (0.2 b, nouvelle série thermique d'OMEGA) — 09/12/2026

Q1b est tranchée le 09/12 : « les deux, emprise mondiale, départ à aujourd'hui ». S28 écrit le protocole de la série
et le commite seul, avant toute ligne de code (`ab01147`), puis écrit le code. **Aucune valeur de la série n'a été lue
ni calculée** : le serveur exécute encore l'ancien code, et sa grille des feux lit Suomi NPP tant que la PR globale
n'est pas déployée.

### 36.1 Ce qui change

- **Protocole** (`Flask/modules/satellite/protocols/omega_thermal_series.md`, T1 à T9) :
  - mesure : détections de confiance nominale ou élevée de NOAA-20 et NOAA-21, additionnées, sur la Terre entière ;
  - fenêtre : 24 heures glissantes, telles que FIRMS les a traitées à l'heure de la grille ;
  - lecture dans la grille de la carte, sous une définition épinglée ;
  - absences avec leur raison ;
  - comparaison SLSTR publiée, jamais additionnée ;
  - pas de seuil fixe ;
  - départ le 09/12/2026, sans reconstitution ;
  - tout changement de définition ouvre une autre série.
- **`Flask/lib/omega_collector.py`**, collecteur de la série :
  - `_collect_thermal` lit `map:firms:grid`, sans appel à FIRMS ;
  - il vérifie la définition : sources, fenêtre de 24 h, emprise mondiale, confiances retenues ;
  - il vérifie l'âge de la grille (40 min au plus), puis l'état des deux satellites et leurs comptes ;
  - la valeur est la somme des deux satellites ;
  - la provenance part dans l'instantané (`_thermal`) : heure et âge de la grille, fenêtre, compte et dernière
    acquisition de chaque satellite, confiance faible écartée, comparaison SLSTR, départ et protocole ;
  - le service FIRMS propre au collecteur et les constantes de Suomi NPP sont retirés.
- **`Flask/modules/satellite/firms_grid.py`** : la grille dit son emprise (`bbox`) et les confiances qu'elle retient
  (`kept_confidence`), que la série vérifie.
- **`Flask/lib/data_catalog.py`** : `map:firms:grid` est déclarée au catalogue commun, qui doit connaître toute clé lue
  par OMEGA (test statique). Elle compte donc parmi les sources saines d'OMEGA (36.2, 9).
- **Clé `thermal_world_24h`**, libellée « Détections thermiques (monde, 24 h) », à la place de `thermal_total` :
  - dans `Flask/lib/omega_engine.py` : la liste des métriques, les clés de risque, le domaine « environnement », les
    mots de l'Archiviste (anglais et français) et les clés de confirmation ;
  - dans `Flask/lib/intelligence_engine.py` : le domaine « environnement » des rapports ;
  - dans `Flask/modules/core/omega_routes.py` : les courbes par défaut du tableau.
- **Méthodologie** (`templates/methodology.html`) :
  - paragraphe d'OMEGA de la carte « Fire and Thermal Anomalies » réécrit (§ 1.3) ;
  - ligne « Environment » du § 3.1 ;
  - carte de la comparaison FIRMS / SLSTR ;
  - une ligne au Journal des méthodes (§ 08).
- **`night_lights.md`** : le renvoi à Q1b est corrigé (36.2, 5).

### 36.2 Constats faits en chemin

1. **Le « seuil de 500 à refixer » n'est lu par aucun calcul.**
   - Depuis O0 (22/10/2026), OMEGA juge la variation d'un comptage par son rang parmi ses propres variations. Le seuil
     absolu ne compte que par son rapport au seuil adaptatif III-4. La proposition 0.2 et la tâche 0.2 b reposaient
     sur une prémisse antérieure à O0.
   - La nouvelle clé n'est pas inscrite dans `Flask/config/omega_thresholds.json`, et ce fichier n'est pas modifié :
     la route `POST /api/omega/thresholds` le réécrit sur le serveur, et un changement dans le dépôt pourrait entrer en
     conflit, au déploiement, avec un réglage fait sur le site.
   - Conséquence : le rapport III-4 de la nouvelle clé vaut 1, comme pour les métriques P5, alors que l'ancienne clé
     était modulée. L'écart est dit dans le protocole (T8).
2. **Défaut de ma propre rédaction, corrigé avant tout calcul.**
   - La première version du protocole (`ab01147`, T8) affirmait qu'un balayage sur deux relit la même grille, avec une
     variation nulle.
   - Or OMEGA compare chaque balayage à un instantané qui n'est pas toujours celui d'avant. O0 le sait et publie l'écart
     réellement comparé (`gap_s`).
   - Le paragraphe est corrigé dans le commit de S28. Aucune valeur n'avait été calculée.
3. **`Flask/lib/delta_engine.py`** (moteur « delta », plus ancien, servi par `delta_routes.py`) liste encore
   `thermal_total` avec 500.
   - Son collecteur ne lit aucune donnée thermique : la ligne y est toujours absente.
   - Non modifié : hors d'OMEGA, et ce moteur n'est pas une entrée du Trade-Bot. Elle partira avec lui si l'auteur le
     juge mort.
4. **`DS_Agent/omega_tuner.py`** garde une entrée `thermal_total` (500, bornes 100 à 2 000).
   - Il écrit `instance/omega_thresholds.json`, qu'OMEGA ne lit pas : OMEGA lit `Flask/config/omega_thresholds.json`.
   - Non modifié.
5. **`protocols/night_lights.md`** annonçait pour la série thermique « le même principe » de séries séparées par
   satellite. La décision additionne les deux.
   - La phrase est corrigée, avec la raison propre aux radiances : une moyenne de deux instruments mêlerait leurs
     écarts d'étalonnage.
   - Ce protocole n'est pas encore validé (Q19).
6. **Lecture de « les deux »**, confirmée par l'auteur le 09/12.
   - La réponse suit, dans l'ordre, les trois choix posés juste avant : un seul satellite ou les deux, l'emprise, la
     date.
   - La ligne Q1b offrait aussi « FIRMS et SLSTR en séries distinctes ». S28 retient NOAA-20 + NOAA-21, et SLSTR reste
     une comparaison publiée.
   - Une série SLSTR dans OMEGA serait une autre clé, avec son protocole et sa propre bascule. Proposée en simple
     observation (enregistrée, jamais jugée, sans bascule), elle est écartée par l'auteur le 09/12 : les deux sources
     n'ont ni la même résolution, ni la même fauchée, ni les mêmes heures de passage, et leurs niveaux ne se comparent
     pas.
7. **Départ le 09/12** : aucune valeur ne peut être relevée avant le déploiement, et aucune n'est reconstituée (T9).
   - Si la PR est déployée avant l'expiration du serveur (15/12), la série aura quelques jours de relevés, puis un trou
     jusqu'à la réactivation.
   - Le trou est une absence : la variation qui l'enjambe est de gravité inconnue.
8. **Corrélations et analogies** enregistrées sous `thermal_total` : elles ne passent pas à la nouvelle clé, et c'est
   voulu, puisque c'est une autre série. Elles se reconstruiront sur son histoire.
9. **Catalogue commun et `sources_ok`** : la suite complète a relevé que le collecteur lisait deux clés absentes du
   catalogue (`test_data_catalog`).
   - `map:firms:grid` y est déclarée. OMEGA compte comme « sources saines » toutes les clés fraîches du catalogue : à
     la bascule, `sources_ok` gagne une source, saine dès qu'une grille existe. C'est une entrée du Trade-Bot ; elle est
     dans la ligne de bascule (36.3).
   - `map:firms:status`, la trace d'échec de la tâche, n'existe qu'en cas d'échec : déclarée, elle aurait compté une
     panne comme une source saine. Le collecteur ne la lit plus ; la raison d'absence renvoie à la route de la grille,
     qui la publie.
   - Le protocole (T6) est corrigé en conséquence. Cette correction et celle du constat 2 y sont consignées, datées ;
     aucune ne change une valeur.

### 36.3 Entrées du Trade-Bot : bascule, à dater au déploiement

Les deux moteurs lisent OMEGA (niveau, direction, confirmations) : la série les touche de la même façon. Ligne prête
pour le tableau « Dates de bascule des entrées du Trade-Bot » de l'audit des données, à compléter avec la version et
l'heure relevées dans `/var/backups/geopol-deploy/*/meta.json`, et avec l'heure du premier relevé de la série (§ 8.6) :

| Lot | Version | Déployée (CET) | UTC | Entrées du Trade-Bot modifiées | Moteurs |
|---|---|---|---|---|---|
| S28 série thermique mondiale | `150cbf8` | 11/12/2026 02:07:42 | 11/12/2026 01:07:42 | OMEGA : `thermal_world_24h` (NOAA-20 + NOAA-21, monde, 24 h glissantes, lue dans la grille de la carte) entre dans le domaine « environnement », les clés de risque et de confirmation, à la place de `thermal_total` (absent depuis S1) ; série datée du 09/12/2026 (décision Q1b de l'auteur, protocole `omega_thermal_series.md` du même jour) ; gravité inconnue pendant les 48 premières variations ; aucune valeur reconstituée. `sources_ok` : `map:firms:grid` entre au catalogue commun, une source déclarée de plus, comptée saine quand la grille existe | v1 et v2 |

Si S1 et S28 partent ensemble (PR globale), les deux lignes ont la même heure. Elles restent deux lignes, pour deux
décisions : Q1a le 08/12, Q1b le 09/12.

### 36.4 Preuves et ce qui n'a pas été vérifié

- **Tests vus en échec sur l'ancien code** : écrits avant le code, ils ont été lancés sur l'arbre de `ab01147`
  (protocole seul, code inchangé) : 31 échecs, 3 réussites.
  - Les 3 réussites : le garde-fou de cohérence des listes d'OMEGA (il passe aussi sur l'ancien code, il est là pour
    qu'une clé renommée d'un seul côté ne disparaisse pas en silence) et deux tests de `test_omega_risk_sign.py` que S28
    ne touche pas.
  - Le test de la grille absente a été modifié après ce passage (36.2, 9) et n'a pas été relancé sur l'ancien code ;
    celui-ci ne lit aucune grille et ne publie pas la clé `thermal_world_24h`.

  ```bash
  python -m pytest -q -p no:cacheprovider Flask/modules/core/tests/test_omega_thermal_truth.py Flask/modules/satellite/tests/test_firms_grid.py::test_the_world_grid_states_its_extent_and_the_confidences_it_keeps Flask/modules/core/tests/test_omega_risk_sign.py
  ```
- **Nouveau code** :
  - `test_omega_thermal_truth.py` (28 tests), `test_firms_grid.py` et `test_omega_risk_sign.py` : 71 réussis ;
  - avec le catalogue et les tests de la méthodologie : 166 réussis.
- **Suite CI complète**, lancée avant la correction du catalogue : 5 154 réussis, 67 sautés, 2 échecs.
  - `test_data_catalog` : OMEGA lisait des clés non déclarées, corrigé (36.2, 9).
  - L'échec préexistant de l'horloge du Trade-Bot
    (`test_the_v1_engine_does_not_stop_out_on_yesterday_close_once_the_market_is_open`), non touché.
- **Après la correction**, les suites qui touchent au catalogue (théorie des jeux, contrat du Trade-Bot, Quant-Lab,
  archive), au cœur d'OMEGA et au satellite : 1 927 réussis, 9 sautés. La suite complète (33 min) n'a pas été relancée.
- **Lint et Node** : flake8 de la CI, 0 ; tests Node, 358 réussis (aucun script modifié).
- **Essai sur données réelles**, le 09/12/2026 à 17:12 UTC (script hors du dépôt ; données téléchargées dans leur propre dossier, lues avec `python -I`).
  Chaîne réelle : fichiers publics FIRMS de NOAA-20 et NOAA-21, vrai analyseur du service, fenêtre de 24 h glissantes,
  vrai constructeur de la grille avec le vrai contrôle croisé SLSTR d'EUMETView (sans clé), nouveau collecteur par un
  faux Redis. Résultats :
  - 50 269 et 52 557 détections dans la fenêtre, 10 614 de confiance faible écartées ;
  - **`thermal_world_24h` = 92 212** (NOAA-20 45 374, NOAA-21 46 838), 5 872 cellules ;
  - dernières acquisitions à 14:07 et 14:44 UTC : un déficit de fin de fenêtre de 2,5 à 3 h, comme le prévoit T3 ;
  - comparaison SLSTR : 94,4 % des 10 767 détections SLSTR dans une cellule FIRMS, 71,1 % des détections FIRMS dans une
    cellule SLSTR.

  Cet essai a eu lieu après le commit du protocole. Aucune règle n'en dépend : la série n'a pas de seuil.
- **Non vérifié** :
  - la grille du serveur, lue par l'API FIRMS avec la clé (l'essai a lu les fichiers publics, qui servent les mêmes
    détections selon S10, § 18.4) ;
  - la durée réelle de la tâche de la grille sur le serveur, donc la marge de 40 minutes ;
  - le rythme réel des balayages d'OMEGA, donc la durée du démarrage (48 variations) ;
  - l'affichage du nouveau libellé dans le tableau d'OMEGA : aucun script ne nomme la clé, et rien n'a été vu dans un
    navigateur ;
  - l'effet sur le niveau d'OMEGA et sur le Trade-Bot : la série n'a pas d'histoire, aucun rejeu n'est possible.

---

## 37. Compte rendu de S29 (piste « Ports » : NISAR, Global Fishing Watch) — 09/12/2026

Q10 (08/12) approuve les essais de Global Fishing Watch et de NISAR pour les ports que le radar de Sentinel-1 voit mal
(Shanghai, Ningbo, Singapour, Durban) et ceux où AISStream ne reçoit rien. S29 fait l'essai de NISAR sans compte et en
tire une couche d'affichage. Il lit les conditions et l'API de Global Fishing Watch, dont l'essai attend un compte.
Aucune entrée d'OMEGA ni du Trade-Bot ne change.

### 37.1 Essai de NISAR (09/12/2026, vers 18:15 UTC)

Catalogue public d'ASF (produits GCOV, niveau 2 géocodé), sans compte, sur l'emprise de mesure de chaque port du moteur,
du 01/07 au 09/12/2026. Les produits qui commencent à moins de 10 minutes d'intervalle forment un même passage (cadres
voisins).

| Port | Passages tous les 12 jours | Écart médian (j) | Plus long écart (j) | Dernier passage (UTC) | Délai médian de mise à disposition (j) |
|---|---|---|---|---|---|
| Shanghai (Yangshan) | 1,9 | 3,6 | 20,4 | 03/12 10:36 | 2,3 |
| Ningbo-Zhoushan | 1,9 | 3,6 | 20,4 | 03/12 10:36 | 2,3 |
| Singapour | 1,9 | 2,5 | 21,5 | 02/12 11:26 | 2,4 |
| Durban | 2,7 | 3,5 | 19,0 | 02/12 03:49 | 3,4 |
| Busan | 2,7 | 5,0 | 19,0 | 07/12 20:37 | 2,1 |
| Kaohsiung | 1,9 | 1,6 | 22,4 | 03/12 10:38 | 2,6 |
| Jebel Ali | 2,8 | 3,4 | 19,0 | 04/12 14:55 | 2,4 |
| Khalifa | 2,8 | 3,4 | 19,0 | 04/12 14:55 | 2,5 |
| Djibouti | 3,8 | 3,5 | 16,5 | 04/12 02:37 | 2,6 |
| Rotterdam | 3,5 | 3,4 | 15,4 | 04/12 04:29 | 3,2 |
| Anvers | 3,5 | 3,4 | 15,4 | 04/12 04:28 | 2,9 |
| Hambourg | 3,6 | 3,4 | 17,0 | 07/12 04:04 | 2,7 |
| Le Pirée | 2,7 | 5,0 | 18,4 | 03/12 17:13 | 2,5 |
| Tanger Med | 3,6 | 5,0 | 18,4 | 07/12 05:38 | 2,9 |
| Los Angeles/Long Beach | 1,8 | 6,0 | 22,6 | 01/12 13:07 | 5,5 |
| Houston | 2,8 | 3,6 | 17,0 | 03/12 11:43 | 3,0 |
| Santos | 1,9 | 3,5 | 20,5 | 30/11 21:15 | 3,4 |
| Colón | 1,9 | 6,0 | 21,5 | 04/12 10:56 | 2,0 |
| Haïfa | 2,9 | 3,6 | 15,6 | 29/11 02:51 | 3,2 |

Lecture :
- **Plus de passages radar pour les ports mal vus.** Sentinel-1 passe une fois tous les 12 jours à Shanghai et Ningbo,
  deux fois à Singapour et Durban (§ 7.4). NISAR y ajoute 1,9 à 2,7 passages, sur d'autres traces et à d'autres heures
  (Shanghai : 21:10 et 10:36 UTC).
- **Interruptions** : le plus long écart, de 15 à 23 jours selon le port, tombe sur l'interruption de l'été (domaine de
  GIBS : aucune image du 28/07 au 09/08/2026).
- **Délai** : les produits sont publiés 2 à 3 jours après le passage (médiane), 5,5 jours à Los Angeles.
- **Fichiers** : un produit GCOV pèse 1,2 Go (HDF5). Son téléchargement demande un compte Earthdata (redirection 302
  sans compte).
- **Affichage** : GIBS sert la composition en fausses couleurs de la NASA (couche
  `NISAR_L2_Geocoded_Polarimetric_Covariance`, jeu Level13, rééchantillonnée à 15,5 m ; domaine du 27/09/2025 au
  07/12/2026, avec des trous). Relevés :
  - tuiles pleines au zoom 12 sur Yangshan le 03/12, sur Singapour et Durban le 02/12, aux dates des passages du
    catalogue ;
  - tuiles vides (270 octets) les autres jours ;
  - une date hors du domaine répond 404 (05/12 et 08/12).

### 37.2 Ce qui change

- **Couche `gibs_nisar_gcov`** dans le panneau (`layer_catalog.py`) :
  - « NISAR Radar bande L (fausses couleurs, 15 m) », zooms 6 à 13, datée ;
  - description tirée de celle de la NASA (Worldview), avec ce qu'une image ne prouve pas ;
  - attribution NASA GIBS / NISAR (NASA-ISRO ; JPL, ASF DAAC) ;
  - aucune table de couleurs : le clic ne donne aucune valeur.
- **Traductions** en anglais, espagnol, chinois et russe (`layer_i18n.json`), avec l'empreinte du français.
- **Tests** : `tests/test_gibs_nisar.py` (4) ; le catalogue passe à 30 couches GIBS et 50 couches
  (`test_layer_catalog_zoom.py`).
- **Méthodologie** : un paragraphe au § 1.12 et une ligne au Journal des méthodes.

### 37.3 Constats faits en chemin

1. **Mesurer sur NISAR n'est pas un simple ajout de source** (Q20, b) :
   - le moteur des ports mesure sur le radar de Sentinel-1 (bande C, rétrodiffusion VV) par l'API Process de
     Copernicus, qui renvoie quelques centaines de pixels ;
   - NISAR ne passe par aucun service équivalent : il faudrait lire une partie de chaque fichier HDF5 de 1,2 Go avec le
     jeton Earthdata (le même que pour les lumières nocturnes, Q19), et `h5py` n'est pas dans les dépendances ;
   - la bande L (HH, HV) ne répond pas comme la bande C : le seuil et le contraste des navires (6 dB) seraient à
     revalider par un protocole, avant toute valeur.
2. **Global Fishing Watch** (pages lues le 09/12 : licence et limites, API des événements, exemples de visites au port,
   avertissements sur les données) :
   - jeton gratuit à l'inscription, licence CC BY-NC 4.0, usage non commercial seulement ;
   - inscription réservée à une organisation « qui soutient l'usage durable des ressources océaniques », que GFW peut
     refuser ;
   - mention « Powered by Global Fishing Watch » obligatoire ; jeton jamais dans une page publique ;
   - 50 000 requêtes par jour ;
   - les visites au port (`public-global-port-visits-events`) se filtrent par polygone, par date et par type de navire,
     avec un niveau de confiance de 2 à 4 ;
   - la documentation prévient que la réception de l'AIS par satellite baisse près des côtes, à cause de l'encombrement
     des signaux. GFW comble donc mal, en partie, le manque d'AISStream dans les ports chargés : seul un essai le dira ;
   - le délai de publication des visites n'est pas indiqué dans les pages lues.
3. **Navires sur l'image de NISAR** : à Yangshan le 03/12, des rangées de points brillants se détachent sur l'eau du
   mouillage. C'est une lecture à l'œil de l'image, non une mesure.

### 37.4 Preuves et ce qui n'a pas été vérifié

- **Tests vus en échec sur l'ancien code** : les 4 tests de `test_gibs_nisar.py` échouent sur l'arbre de `c28b06d` (la
  couche n'existe pas), puis passent. Tests du module satellite : 322 réussis.
- **Essai dans un navigateur, sur la page réelle du panneau** :
  - code de la branche servi par le navigateur, API produite localement par le code de la branche, tuiles demandées à
    GIBS ;
  - Yangshan le 03/12 et Singapour le 02/12 : couche au zoom 12, date et attribution dites, 25 tuiles GIBS en 200 ;
  - le 05/12 : aucune tuile, message « Aucune image GIBS pour le 05/12/2026 (dernière date servie : 07/12/2026) » ;
  - en anglais : nom et description traduits.
- **Non vérifié** :
  - la couverture des bassins par NISAR au-delà des tuiles regardées (Yangshan, Singapour, Durban) ;
  - une mesure sur ses fichiers (aucun compte Earthdata) ;
  - Global Fishing Watch (aucun compte) ;
  - le délai de publication des tuiles GIBS de NISAR par rapport au catalogue d'ASF.

### 37.5 Suite : protocole de la mesure sur NISAR (Q20, b)

Q20 est tranchée le 09/12 : « la solution la plus précise ». Le protocole de la mesure est écrit avant toute lecture
de valeur (`protocols/nisar_ports.md`, `5153fbc`). Il prévoit :
- une étape P0 : structure d'un fichier réel et comptes de référence, sans aucune occupation calculée ;
- la mesure d'un passage sur les masques du moteur, reprojetés sur la grille de NISAR ;
- un seuil étalonné sur trois ports témoins (Rotterdam, Anvers, Hambourg), avec les visites au port « à quai » de Global
  Fishing Watch comme référence, puis figé ;
- une validation sur d'autres passages, face à Sentinel-1 et à l'AIS, avec des critères de réussite fixés d'avance ;
- une série distincte, hors des indices et du Trade-Bot.

Constat en chemin : les comptes AIS d'AISStream ne restent que 15 à 30 minutes dans Redis, et l'historique des ports
ne les garde qu'aux heures de balayage. Ils ne peuvent pas servir de référence à l'heure d'un passage passé ; Global
Fishing Watch, si. Q21 pose les choix à valider.

### 37.6 S30 : historique AIS, script de l'étape P0 — 09/12/2026

Décisions de l'auteur du 09/12 : régler la conservation de l'AIS pour retrouver l'état des postes à l'heure d'un
passage ; C1 à C8 validés (Q21) ; P0 lancé sur le serveur, avec `h5py` installé.

Ce qui change :
- **Historique des comptes AIS des ports** (`port_occupancy.ais_history_append`, `ais_at` ; appel dans `ais_publish`) :
  - allonger la durée de vie de `ais:port_counts` n'aurait rien gardé, la clé étant réécrite chaque minute ;
  - un relevé par tranche de 10 minutes, le dernier de la tranche, est gardé 30 jours (`ais:port_counts:history`),
    sans les noms des navires ;
  - `ais_at` relit le relevé le plus proche d'une heure donnée, à 15 minutes près, avec les règles de `ais_by_port` :
    un port sans position reçue reste absent, jamais 0 ; sans relevé assez proche, tout est absent
    (`no_snapshot_near`) ;
  - l'historique ne commence qu'au déploiement : il sert à la validation des passages à venir, pas à l'étalonnage d'une
    période passée ;
  - aucune entrée d'OMEGA ni du Trade-Bot ne le lit : pas de bascule.
- **Script de l'étape P0** (`Flask/modules/satellite/nisar_p0.py`), autonome, lancé à la main sur le serveur :
  - le catalogue d'ASF pour les 19 ports, par collection (validés, provisoires, urgence) ;
  - la structure d'un produit validé pour Shanghai, Singapour, Durban et Rotterdam : couches, découpage, remplissage,
    projection, espacement, fenêtre du port, octets lus. Lecture partielle avec le jeton Earthdata, par blocs de 4 Mo ;
    une réponse complète à une requête partielle est refusée, pour ne jamais télécharger le fichier de 1,2 Go ;
  - sur la fenêtre : la part de remplissage de HHHH et HVHV (aucune valeur), les codes du masque, le nombre de vues ;
  - les visites au port de Global Fishing Watch à l'heure de chaque passage validé des trois ports témoins ;
  - ni jeton ni adresse signée dans le rapport ou la sortie.
- **Dépendance** : `h5py==3.11.0` dans `requirements.txt` et `requirements-ci.txt` (essayée avec `numpy` 1.26.2).
- **Protocole** : décisions et constats datés, historique AIS en P6 et P7.

Constats en chemin :
1. **Produits validés tardifs.** Au catalogue d'ASF, sur les 19 ports, 293 produits GCOV sont validés, 561 provisoires
   et 12 d'urgence. Les validés ne commencent qu'entre le 21 et le 26/10/2026 (dès le 09/07 à Los Angeles). Depuis
   leur début, le rythme est comparable : de 8 passages validés (Shanghai, Singapour, en 40 jours) à 16 (Hambourg, en
   47 jours).
2. **Correction du § 37.1.** Les passages qui y sont comptés incluent tous les produits : provisoires, validés et
   d'urgence. Pour la mesure, seuls les validés comptent (C8). La couche d'affichage montre la composition de GIBS, qui
   ne dit pas la maturité du produit sous-jacent.
3. **C3 et C8 incompatibles** : aucun produit validé des ports témoins dans la période d'étalonnage. Q22 posée,
   option A recommandée.

Preuves et ce qui n'a pas été vérifié :
- **Tests** :
  - `tests/test_ais_history.py` (9) : 8 échouent sur l'ancien code (`e9f9a83`) ; le neuvième est un garde-fou, un
    connecteur sans position n'écrivant déjà rien ;
  - `tests/test_nisar_p0.py` (11), nouveau fichier : lecture partielle, jeton jamais envoyé à l'adresse signée, refus
    du téléchargement complet, nouvelle adresse après une signature expirée, fenêtre du port, aucune valeur de
    rétrodiffusion, aucun secret dans le rapport. Le fichier HDF5 est fabriqué : la structure réelle est ce que P0
    relève ;
  - les tests existants d'`ais_publish` et des comptes AIS des ports passent.
- **Non vérifié** : le script sur un vrai fichier (aucun jeton ici) ; le volume réel de l'historique AIS dans Redis
  (estimé à quelques Mo pour 30 jours).
- **`pyproj` absent du serveur** (relevé de l'auteur le 09/12/2026, première commande ci-dessous : `ModuleNotFoundError`).
  `geopandas`, qui l'apporte, figure dans `requirements.txt` mais n'est donc pas installé dans l'environnement du site.
  Le script ne dépend plus de `pyproj` : la conversion en UTM y est écrite (série de Snyder, USGS 1987), à 0,5 mm au
  plus de `pyproj` 3.7.2 sur les 19 emprises et aux bords de zone, essayée dans l'environnement de travail ; quatre
  valeurs de référence sont gardées par un test.

Commandes pour le serveur (P0), dans l'ordre ; aucune ne modifie le site en service :

```bash
cd /var/www/geopol && .venv/bin/python3 -c "import sys, numpy, requests; print(sys.version.split()[0], numpy.__version__, requests.__version__)"
```

```bash
cd /var/www/geopol && .venv/bin/python3 -m pip install "h5py==3.11.0"
```

Le dossier du site n'est pas un dépôt git (relevé de l'auteur le 09/12/2026 : `fatal: not a git repository`). Le
script de `e177c6c` lui est transmis compressé et encodé en base64, à coller en une commande qui l'écrit dans
`/tmp/nisar_p0.py` ; son empreinte SHA-256 est
`9243c3b64edc2bdbe948c393b52eec873497cda3bd9980042845dfc7f97233ee` (504 lignes).

```bash
cd /var/www/geopol && set -a && . ./.env && set +a && .venv/bin/python3 /tmp/nisar_p0.py /tmp/nisar_p0.json
```

### 37.7 P0, premier passage sur le serveur — 09/12/2026, 22:03 UTC

Script de `e177c6c` (empreinte vérifiée par l'auteur), lancé par l'auteur avec les jetons du serveur. Aucune
occupation calculée, aucune valeur de rétrodiffusion rapportée. Environnement du site : Python 3.12.3, `numpy` 2.4.4,
`requests` 2.32.5 (`requirements.txt` épingle `numpy` 1.26.2 : le serveur ne suit pas les versions épinglées).

**Catalogue d'ASF** (19 ports) : confirme le § 37.6. Les produits validés commencent entre le 21 et le 26/10 (Los
Angeles : dès le 09/07). Les produits provisoires vont du début de juillet au 13-21/10. Des produits d'urgence
existent à Busan, Los Angeles et Colón.

**Structure d'un produit validé**, lecture partielle avec le jeton Earthdata :

| Port | EPSG | Pixel | Fenêtre (lignes × colonnes) | Lus | Requêtes | Remplissage HH | Masque | Vues (min / médiane / max) |
|---|---|---|---|---|---|---|---|---|
| Shanghai | 32651 | 20 m | 329 × 501 | 37,7 Mo | 10 | 0 | 1 partout | 0,15 / 9,2 / 19,4 |
| Singapour | 32648 | 10 m | 372 × 652 | 58,7 Mo | 15 | 0 | 1 partout | 0,06 / 4,6 / 9,2 |
| Durban | 32736 | 10 m | 322 × 334 | 54,5 Mo | 14 | 0 | 1 partout | 1,7 / 5,2 / 8,5 |
| Rotterdam | 32631 | 20 m | 162 × 193 | 54,5 Mo | 14 | 0 | 1 partout | 5,0 / 9,1 / 13,9 |

Lecture :
- **La lecture partielle fonctionne** : de 38 à 59 Mo lus pour un fichier de 1,2 Go. Le volume tient aux blocs de
  4 Mo et aux métadonnées ; le découpage des couches (dans le rapport complet) dira si des blocs plus petits le
  réduisent.
- **Deux espacements selon les ports** : 20 m (Shanghai, Rotterdam) et 10 m (Singapour, Durban), selon la bande
  passante du mode d'acquisition. C4 et C5 prévoient les deux.
- **Nombre de vues fractionnaire**, médiane de 4,6 à 9,2, minimum sous 1. La règle de C2 (« aucun filtre si le nombre
  de vues dépasse 4 sur l'emprise ») ne dit pas sur quelle statistique : le minimum ferait toujours filtrer, la médiane
  jamais, sur ces quatre ports. **Précisé par l'auteur le 09/12** : la médiane sur les postes réels valides (protocole,
  P4 et C2).
- **Masque à 1 sur toutes les fenêtres** : sa signification se lit dans ses attributs (rapport complet).

**Global Fishing Watch** : les trois requêtes ont été refusées par le script, à tort. L'API répond HTTP 201 à une
recherche par POST, et le script n'acceptait que 200 (défaut de ma rédaction, non vu par les doublures, qui
répondaient 200). Corrigé (201 accepté, la doublure répond désormais 201, le test échoue sur la version précédente) ;
la correction tient en une ligne, appliquée sur le serveur par `sed`. Empreinte de la version corrigée :
`833aca2521eb754a894ad8fc4ae6f94fc2509f70277fa7ef77d35266ddf78a1b`.

**Détail des couches** (rapport complet, relu par l'auteur le 09/12) : le même jeu de couches dans les quatre produits.

| Couche | Type | Découpage | Ce qu'elle dit (description du fichier) |
|---|---|---|---|
| `HHHH`, `HVHV` | float32 | 512 × 512, gzip | covariance HH-HH et HV-HV (gamma-0, sans unité) |
| `mask` | uint8 | 512 × 512, gzip | numéro de la sous-fauchée des échantillons valides ; un échantillon n'est valide qu'à une condition, coupée à 200 caractères par le script |
| `inputDataExceptionMask` | uint16 | 512 × 512, gzip | OU binaire des codes d'anomalie des données d'entrée par pixel (0 : aucune anomalie) |
| `numberOfLooks` | float32 | 512 × 512, gzip | nombre de pixels radar moyennés pour la covariance (fractionnaire) |
| `rtcGammaToSigmaFactor` | float32 | 512 × 512, gzip | facteur de gamma-0 vers sigma-0 |
| `xCoordinates`, `yCoordinates` | float64 | — | coordonnées de la projection, en mètres |
| `xCoordinateSpacing`, `yCoordinateSpacing`, `projection`, `numberOfSubSwaths` | scalaires | — | espacement, code EPSG (et attributs), nombre de sous-fauchées |

Constats :
- **Couche non prévue par le protocole** : `inputDataExceptionMask`. P2 et P4 sont corrigés (P0 le prévoit), sur les
  attributs complets relus par l'auteur le 09/12 (produit de Rotterdam) :
  - `mask` : 1 à `numberOfSubSwaths` pour un échantillon valide, 0 pour un échantillon partiellement focalisé, 255 hors
    de l'acquisition ;
  - `inputDataExceptionMask` : codes d'anomalie dans les bits inférieurs à 256 (2 : glissement d'échantillons), bits
    de validité allumés quand la polarisation est entièrement focalisée (256 : HH, 512 : HV), 65535 pour le
    remplissage. Défaut de ma première lecture (« code 0 ») : elle aurait écarté tous les pixels valides, dont les bits
    256 et 512 sont allumés ;
  - `HHHH`, `HVHV`, `numberOfLooks` : `NaN` pour une valeur absente.
  La lecture des attributs seuls a demandé 16,8 Mo.

**Global Fishing Watch, après correction** (relancé par l'auteur le 09/12 à 22:15 UTC, partie GFW seule) : navires
« à quai », confiance 3 ou 4, dont la visite couvre l'heure de chaque passage validé, emprise élargie de 2 km, tous
types :

| Port | Visites | Navires à quai aux passages, du 21-22/10 au 04-07/12 |
|---|---|---|
| Rotterdam | 4 122 | 220, 219, 200, 195, 199, 191, 177, 176, 166, 163, 164, 150, 141, 148, 119 |
| Anvers | 4 285 | 384, 364, 356, 371, 379, 374, 364, 365, 360, 354, 320, 323, 338, 308, 235 |
| Hambourg | 175 | 48, 48, 47, 46, 46, 46, 44, 45, 45, 45, 38, 35, 34, 30, 25, 0 |

Lecture :
- **Trop de navires pour les terminaux mesurés** : la marge de 2 km et tous les types de navires (barges, remorqueurs,
  navires de service) débordent largement les postes des emprises. Telle quelle, la référence ne compare pas la même
  chose que les composantes de la mesure.
- **Baisse régulière vers les passages récents** : une visite n'existe chez GFW qu'une fois finie. Un navire encore à
  quai est invisible, d'autant plus souvent que le passage est récent (Hambourg le 07/12 : 0). Les escales longues
  manquent aussi aux passages anciens.
- **Référence à resserrer avant tout étalonnage** (Q23) : le script relève maintenant, pour chaque passage, les navires
  à quai dans l'emprise même du port, les seuls cargos, et parmi eux les escales de plus de 14 jours (`4bd42f2`). Le choix de la référence revient à l'auteur sur ces comptes, avant toute lecture de rétrodiffusion.
- **Taille des fichiers** : 1,18 et 1,56 Go à 20 m (Shanghai, Rotterdam), 5,0 et 5,9 Go à 10 m (Singapour, Durban), et
  non 1,2 Go partout (§ 37.1, corrigé ici). La lecture de 38 à 59 Mo par port a pris 17 à 23 secondes.
- **Blocs de 512 × 512** compressés : une fenêtre de port touche un à quatre blocs par couche. Des lectures de 1 Mo au
  lieu de 4 réduiraient sans doute le volume ; à essayer sur la mesure.

### 37.8 P0, second passage de Global Fishing Watch — 09/12/2026, 22:39 UTC

Script de `4bd42f2` (empreinte vérifiée), partie GFW seule. Pour chaque passage validé des ports témoins, navires
« à quai », confiance 3 ou 4 :

| Port | Visites (dont cargos) | Emprise + 2 km | Emprise | Cargos, emprise | Escales de plus de 14 j, emprise |
|---|---|---|---|---|---|
| Rotterdam | 4 122 (1 866) | 119 à 220 | 15 à 27 | 1 à 3 | 14 à 26 |
| Anvers | 4 285 (1 687) | 235 à 384 | 15 à 25 | 0 à 3 | 10 à 22 |
| Hambourg | 175 (2) | 0 à 48 | 0 à 20 | 0 | 0 à 20 |

Lecture :
- Dans l'emprise même des terminaux, presque toutes les visites « à quai » durent plus de 14 jours : ce sont des
  navires qui ne quittent pas le port (remorqueurs, navires de service), pas les porte-conteneurs qui se succèdent aux
  postes. Les cargos y sont presque absents (0 à 3), Hambourg n'en compte que 2 en six semaines.
- Avec la marge de 2 km, le compte est celui du port entier, barges comprises.
- La baisse vers les passages récents tient aux visites en cours, invisibles tant qu'elles ne sont pas finies.

**Conclusion** : les visites au port de Global Fishing Watch ne donnent pas les navires présents aux postes d'un
terminal à l'heure d'un passage. Elles ne peuvent pas servir de référence à l'étalonnage (Q23, options ci-dessous).
Constat à partager avec le chantier du Quant-Lab : le même biais toucherait toute lecture de l'occupation par ces
visites.

Référence de remplacement, à décider (Q23) :
- **A, recommandée** : l'occupation mesurée par le moteur sur Sentinel-1, mêmes postes, même méthode. C'est la série
  que NISAR doit compléter, et l'étude demande justement si NISAR mesure la même chose (P1). Le serveur garde 90 jours
  de relevés quotidiens par port (`port:occupancy:history`). Le code en service n'y date pas le passage radar, mais le
  moteur prend le plus récent avant le balayage, et le catalogue public de Copernicus (hors quota) donne l'heure des
  passages : les paires NISAR / Sentinel-1 à moins de 12 heures (C6) se reconstituent sans lire de rétrodiffusion.
  Limite : l'occupation de Sentinel-1 n'est pas une vérité (écarts de ± 30 points avec l'optique, essai du 02/11) ;
  l'étude dira alors « NISAR reproduit Sentinel-1 », pas « NISAR mesure juste ».
- **B** : les navires amarrés d'AISStream (`moored`), historique de S30, à l'heure du passage. Indépendant du radar,
  mais l'historique ne commence qu'au déploiement : étalonnage repoussé de plusieurs semaines après la réactivation.
- **A puis B** : étalonnage sur A maintenant, B comme contrôle indépendant dès que l'historique AIS le permet.

**Essai de faisabilité de A** (09/12, relevés du serveur lus par l'auteur, catalogues seulement, aucune rétrodiffusion) :
- **Changement de méthode le 02/11** : les relevés du serveur n'ont une méthode qu'à partir du 02/11
  (`postes_reels`) ; avant, l'ancienne méthode, d'un autre niveau (Anvers 21,6 → 42,1, Hambourg 28,8 → 44,3 au
  changement). Seuls les relevés du 02/11 et après se comparent à la méthode que reproduit NISAR.
- **Paires à moins de 12 heures** (passages validés de NISAR, passages Sentinel-1 du catalogue STAC de Copernicus) :

  | Période | Rotterdam | Anvers | Hambourg | Total |
  |---|---|---|---|---|
  | 02/11 au 15/11 | 4 sur 5 | 4 sur 5 | 2 sur 5 | 10 |
  | 02/11 au 30/11 | 8 sur 10 | 8 sur 10 | 5 sur 10 | 21 |

- **Relevés non datés et en retard** : le code en service ne date pas le passage radar d'un relevé, et le moteur garde
  une mesure 20 heures. Un passage n'apparaît donc pas toujours le jour même : le 04/11, le passage de 05:57 UTC ne
  change pas la valeur de Rotterdam (34,0 du 02 au 04/11). L'heure du passage Sentinel-1 d'une paire est incertaine
  d'un passage, soit de 12 à 36 heures.
- **Après le déploiement**, S6 date chaque passage radar dans l'historique et S30 garde l'AIS : chaque passage NISAR
  aura sa paire Sentinel-1 datée et son compte AIS. Au rythme observé (environ 22 paires à moins de 12 heures par mois
  sur les trois ports témoins), 20 paires prennent environ un mois.

### 37.9 S31 : code de la mesure d'un passage NISAR — 09/12/2026

Q23 tranchée par l'auteur : étalonnage prospectif. Le protocole est réécrit avant toute lecture de rétrodiffusion :
P6 (paires NISAR / Sentinel-1 daté à moins de 12 heures sur les trois ports témoins, à partir du déploiement ; AIS
amarré en contrôle, qui ne choisit pas le seuil ; seuil de la grille dont l'écart absolu médian aux paires est le plus
faible, à égalité le plus élevé, fixé à la vingtième paire), P7 (validation sur les passages postérieurs, aux 19 ports),
C3 et la ligne datée de la décision.

**Ce qui change** :

| Fichier | Effet |
|---|---|
| `utm.py` (nouveau) | Conversion UTM ↔ longitude, latitude (WGS 84, formules de Snyder), vectorisée, sans `pyproj` (absent du serveur) ; zone lue dans le code EPSG du produit, rien hors UTM |
| `nisar_occupancy.py` (nouveau) | Mesure d'un passage (P4) : lecture partielle sur l'emprise et 200 m de marge (lecteur de `nisar_p0`) ; pixels valides selon les conventions relevées en P0 ; masques d'eau du moteur lus dans son cache (`port:watermask:<code>`, aucune requête à Copernicus) et reprojetés au plus proche voisin ; postes réels à 20-80 m du bord à l'espacement du produit (C5) ; filtre selon la médiane des vues (C2) ; référence = médiane de HH (dB) sur l'eau permanente (50 pixels au moins) ; pour chaque seuil de 3 à 12 dB par 0,5 dB, composantes d'au moins 800 m² (C4) et occupation par la fonction du moteur. `occupancy` reste absente (`awaiting_calibration`) tant que le seuil n'est pas fixé |
| `protocols/nisar_ports.md` | P6, P7, C3 réécrits (Q23) ; P4, étape 2 : règle de vue du moteur (50 % de l'eau analysée observée et au moins un poste réel), vérifiée une fois pour tous les seuils |

Absences et leurs raisons : produit non validé (`not_validated_product`, C8), jeton absent, masque du moteur absent ou
d'une autre emprise, projection hors UTM, port hors de la trace (y compris un port à plus de 9° du méridien central de
la zone du produit, où la projection n'a plus de sens), lecture refusée (`read_failed`, HTTP dit), vue insuffisante,
référence de l'eau insuffisante. Aucun jeton ni adresse signée dans le résultat.

**Ce qui n'est pas encore écrit** : l'appariement et l'étalonnage (paires NISAR / Sentinel-1 daté, contrôle AIS, choix
du seuil à la vingtième paire) ; la tâche planifiée qui découvre les passages validés sur le catalogue d'ASF, les mesure
et les garde ; la section de la méthodologie publique et sa ligne du Journal des méthodes, à écrire quand la mesure
tournera en service. La série n'entre dans aucun indice (P5, P8).

**Preuves** :
- `tests/test_nisar_occupancy.py` : 28 tests passent (conversion UTM, reprojection, bande des postes, validité d'un
  pixel, scène fabriquée à chaque seuil, filtre, absences, cache du moteur, passage complet sur un fichier HDF5 fabriqué
  et lu par plages, jeton refusé). Fichiers nouveaux : aucun ancien code auquel les confronter ; la règle de vue du
  moteur a été ajoutée après un premier jet, et son test échoue sur ce premier jet (1 échec, 27 réussites), puis passe.
- Conversion UTM confrontée à `pyproj` 3.7.2 (environnement de travail) sur les emprises des 19 ports : écart maximal
  0,53 mm à l'aller, 0,14 mm au retour.
- Suite du module satellite : 373 tests passent ; `flake8` de la CI : 0.

**Non vérifié** :
- Aucune exécution sur un vrai fichier NISAR : les scènes sont fabriquées, elles prouvent la logique, pas la mesure.
  Supposé et non vérifié : `xCoordinates` et `yCoordinates` donnent le centre des pixels (si c'est leur bord, décalage
  d'un demi-pixel, 10 m à 20 m d'espacement, sous la taille d'un poste).
- La reprojection au plus proche voisin d'un masque d'environ 10 m sur une grille de 20 m n'a pas été comparée à une
  autre méthode.
- Le filtre de Lee du moteur est appliqué au dB à l'espacement de NISAR sans réglage propre à la bande L.

**Essai technique sur le serveur** (demandé par l'auteur le 09/12/2026). La mesure tourne en entier sur de vrais
fichiers, mais le rapport ne garde aucune occupation ni aucun compte de navires (aucun n'est lu avant l'étalonnage,
P6) : lecture (octets, requêtes, fenêtre), part des pixels valides, zones, vues et filtre, référence de l'eau, et
**recalage** des masques du moteur sur l'image (moyenne de HH sur le bassin déplacé de -3 à +3 pixels dans chaque sens :
l'eau est sombre, la terre claire, un masque bien posé donne la moyenne la plus basse sans déplacement). Ce recalage
répond sur un vrai fichier à la supposition non vérifiée du centre des pixels et à la reprojection.
- Code : `nisar_occupancy.read_pass` (lecture séparée de la mesure, `measure_pass` inchangé), `technical_check`,
  `water_contrast_by_shift` ; `nisar_check.py` (lanceur pour le serveur) ; `reference_px` publié avec la référence.
- Ports : Shanghai (pixels de 20 m) et Singapour (10 m) par défaut, le produit validé le plus récent ; les ports
  témoins sont refusés (`witness_port_reserved_for_calibration`).
- Lit le moteur du site par son chemin (celui qui a construit les masques ; mêmes fonctions que la branche, S4 n'y
  touche pas) et le lecteur de P0 (`/tmp/nisar_p0.py`, empreinte de `4bd42f2` vérifiée) ; lit Redis sans y écrire ;
  n'écrit que `/tmp/nisar_check.json`.
- Tests : `test_nisar_check.py` (4) et trois tests de plus dans `test_nisar_occupancy.py` (recalage retrouvé sur un
  masque décalé, aucune occupation dans le résultat, masque du moteur décalé de 40 m vu comme deux pixels de 20 m).
- Essai à blanc du paquet dans l'environnement de travail (09/12, 23:14 UTC ; moteur de la branche, Redis simulé, sans
  jeton) : vrai catalogue d'ASF interrogé, produit validé le plus récent choisi (Shanghai du 03/12, Singapour du 02/12),
  Rotterdam refusé, arrêt sur `earthdata_token_missing` avant toute lecture.

Transmission : paquet `nisar_s31.tgz` (lanceur, `utm.py`, `nisar_occupancy.py` et trois `__init__.py` vides), compressé
de façon reproductible et encodé en base64, fichiers de `93ff137` ; empreinte SHA-256 du paquet
`a1ddf6aa46eb98f7a759364c17ba6016c9ac05c1b0a0ea6e8b52105b6f20542f` (10 288 octets). Commandes, dans l'ordre (aucune ne modifie le site en service) :

```bash
redis-cli --scan --pattern 'port:watermask:*'
```

```bash
sha256sum /tmp/nisar_p0.py /tmp/nisar_s31.tgz && mkdir -p /tmp/nisar_s31 && tar xzf /tmp/nisar_s31.tgz -C /tmp/nisar_s31
```

```bash
cd /var/www/geopol && set -a && . ./.env && set +a && .venv/bin/python3 /tmp/nisar_s31/nisar_check.py
```

Attendu, par port : `état : awaiting_calibration ; 19 seuils mesurés, aucun lu`, un masque du moteur présent à la
bonne emprise, une part de pixels valides et d'eau observée, une médiane des vues, une référence de l'eau en dB et un
meilleur déplacement de `[0, 0]` ou d'un pixel. Un masque absent du cache donne `engine_water_mask_missing` : choisir
alors des ports de la première commande (`nisar_check.py SGSIN,ZADUR`, par exemple).

**Premier passage sur le serveur** (09/12/2026, 23:34 UTC ; empreintes du paquet et de P0 vérifiées par l'auteur ;
moteur du site `3323a25cf838`) : produits validés les plus récents trouvés (Shanghai, 03/12, D 61/73 ; Singapour, 02/12,
D 47/88), puis `engine_water_mask_missing` aux deux ports, avant toute lecture du fichier. Cause : le lanceur ne lisait
que Redis, alors que le moteur lit son cache par `redis_cache.redis_get`, qui passe au second niveau SQLite
(`Flask/instance/redis_tier2.db`) quand Redis n'a plus la clé, et l'y accepte jusqu'à trois fois sa durée de vie.
Défaut de l'essai, corrigé : le lanceur lit comme le moteur (Redis, puis le second niveau ouvert en lecture seule, même
règle d'âge) et dit d'où vient le masque et son âge (`tiered_get`, deux tests, qui échouent sur le lanceur précédent avec
trois autres adaptés : 5 échecs, puis 6 réussites). Essai à blanc avec un second niveau fabriqué : le masque de
Singapour, vieux de 29 jours, est trouvé. Seul `nisar_check.py` change ; il est transmis seul (empreinte
`597fb0d85861044e33e76d7ea2da48913b901d1eca8faae962fa3910b74ffa0a`).

Constat à confirmer par le second passage : avec cette règle, un masque d'eau du moteur, mis en cache pour 14 jours
(`MASK_TTL_S`), reste lu jusqu'à 42 jours et n'est reconstruit qu'au-delà. La docstring du moteur dit « mis en cache 14
jours ». Rien n'est changé dans le moteur (il nourrit l'indice portuaire) ; à trancher par l'auteur si le second
passage le confirme.

**Second passage sur le serveur** (09/12/2026, 23:39 UTC ; lanceur `597fb0d8…`, moteur du site `3323a25cf838`). Second
niveau du cache relevé avant (lecture seule) : un masque d'eau pour chacun des 19 ports, tous vieux de 37,1 jours
(36,8 à Santos).

| | Shanghai | Singapour |
|---|---|---|
| Produit | 03/12, 10:36 UTC, descendant 61/73 | 02/12, 11:26 UTC, descendant 47/88 |
| Masque du moteur | second niveau, construit le 02/11, 37,1 j, bonne emprise | idem |
| Projection, pixels | EPSG 32651, 20 m | EPSG 32648, 10 m |
| Fenêtre lue | 329 × 501 pixels, 33,6 Mo en 9 requêtes, 15,2 s | 372 × 652, 58,7 Mo en 15 requêtes, 23,0 s |
| Pixels valides | 100 % de la fenêtre, des postes réels et de l'eau | idem |
| Vues (médiane, postes) | 9,24 → aucun filtre | 4,55 → aucun filtre |
| Référence de l'eau | -12,89 dB (102 527 pixels) | -11,03 dB (61 204 pixels) |
| Recalage (premier indicateur) | [3, -3], 0,10 dB de gain | [3, -3], 0,16 dB de gain |

Lecture :
- La mesure tourne de bout en bout sur de vrais fichiers, aux deux espacements ; les volumes et durées sont ceux de P0.
  Les 19 seuils sont mesurés, aucun n'est lu.
- **Durée de vie des masques confirmée** : construits le 02/11, toujours lus le 09/12 depuis le second niveau ; ils
  seront reconstruits après 42 jours, vers le 14/12 au soir, pour les 19 ports à la fois (unités de traitement
  Copernicus), la veille de l'expiration du serveur.
- Singapour (4,55 vues) est proche du seuil de C2 (4) : le choix du filtre pourra changer d'un passage à l'autre au même
  port. Constat, rien n'est changé.
- Références de l'eau de -11 à -13 dB : plus hautes que l'eau calme en bande L ; ce sont des valeurs gamma0 (correction
  du terrain), et la mer peut être agitée. Non vérifié ; sans effet sur la détection, relative à la référence (P4).
- **Premier indicateur de recalage défectueux** (défaut introduit par moi) : le même déplacement aux deux ports, au coin
  de la grille, pour un gain de 0,1 dB. Une moyenne sur tout le bassin préfère un masque poussé vers le large dès que
  l'eau est plus claire près des quais qu'au large ; un test le montre (scène bien calée, eau plus claire au quai :
  l'ancien indicateur rend [3, 0]). Remplacé par le contraste terre / eau le long de la côte seulement (bandes de 2
  pixels de part et d'autre, bord de l'emprise du masque exclu), cherché à ±6 pixels, grille entière publiée ; tests :
  masque décalé de 40 m retrouvé dans chaque sens, bord d'emprise ignoré. Le recalage reste à mesurer : troisième
  passage, avec `nisar_check.py` et `nisar_occupancy.py` transmis ensemble (paquet
  `6821cec55a5ac19cf31095fb155807d49f6d26a4d2a609000ffd8f437f14d566`).

**Troisième passage** (09/12/2026, 23:48 UTC ; lecture et mesure identiques au second passage) : contraste terre / eau
le long de la côte de 1,44 dB à Shanghai et 0,50 dB à Singapour sans déplacement, profils plats, meilleurs déplacements
[4, -6] (au bord de la grille) et [2, -2] pour des gains de 0,4 à 0,8 dB. Rien n'y montre un masque bien posé ni un
décalage précis.

**Contrôle indépendant des produits** (environnement de travail, 10/12, sans serveur ni jeton) : tuiles publiques de la
couche NISAR de GIBS (02/12 à Singapour, 03/12 à Shanghai) et de la mosaïque Sentinel-2 d'EOX (2025), même grille de
tuiles au zoom 13 (16 à 19 m) ; la côte de Sentinel-2 superposée à l'image NISAR tombe sur les quais, jetées et îles à un
ou deux pixels près, aux deux ports (vu à l'œil sur les superpositions ; les indicateurs chiffrés de cet essai, eau par
seuil d'Otsu sur des images rendues en couleurs, discriminent mal et ne servent pas de preuve). Les produits NISAR ne sont
donc pas décalés de plus de quelques dizaines de mètres : la cause est dans le contrôle ou dans les masques.

**Cause probable, dans le contrôle** : le bassin du moteur compte comme eau tout pixel vu en eau dans 5 % des vues
claires de Sentinel-2 ; en ville, des ombres ou des toits sombres classés en eau de temps en temps y sèment de petites
taches. Leurs bords, terre des deux côtés, entrent dans les bandes de la côte. Indice dans les chiffres du serveur : la
bande de terre est 27 % (Shanghai) et 36 % (Singapour) plus grande que la bande d'eau, ce que donnent de petites taches.
Une scène fabriquée (côte bien posée, ville texturée, 150 taches d'un pixel) reproduit le défaut : contraste dilué
(10,95 dB au lieu de plus de 12). Correction : le contrôle suit les seules grandes étendues d'eau (`main_water` : taches
de moins de 0,5 % de la fenêtre retirées, terre enclavée aussi petite comblée), cherche à ±10 pixels, et publie ce qu'il a
écarté et l'écart médian de toute la terre à toute l'eau (le plafond du contraste). La mesure, elle, garde le bassin du
moteur tel quel. Quatrième passage à faire, avec le paquet
`03fc8ecadac1af871982f9533979ecf471552f5c774cdb35a6153791a615ebc2`. Si le contraste reste faible et sans pic, la cause
est ailleurs (lecture de la fenêtre, reprojection ou masques eux-mêmes) et la mesure n'est pas utilisable en l'état.

**Quatrième passage** (10/12/2026, 00:20 UTC ; `nisar_occupancy` `08c5bc9d…`) : les petites taches sont confirmées
(544 morceaux de bassin à Shanghai, 1 gardé, 1 886 pixels retirés ; 510 à Singapour, 3 gardés, 5 245 pixels retirés).
Écart médian de toute la terre à toute l'eau : 9,27 dB à Shanghai, 4,18 dB à Singapour, donc le masque sépare bien terre
et eau dans l'ensemble. Le contraste le long de la côte reste pourtant de 0,45 et 0,51 dB sans déplacement, sans pic à
±10 pixels (meilleurs [4, -6] et [3, -3], gains de 0,4 à 0,7 dB). Conclusion : le contraste de la côte sur l'image radar
ne tranche pas. Explication possible, non vérifiée : au bord d'un quai, l'écho du mur et des navires rend l'eau claire,
et le terre-plein lisse rend la terre sombre.

**Contrôles décisifs, préparés pour le cinquième passage** (`tile_checks`), sur la grille des tuiles publiques au zoom
13 (16 à 19 m) :
- A. le passage tel que le script le lit (HH en dB, filtre médian 3 × 3), posé sur la grille par la conversion UTM du
  script, contre le même produit publié par GIBS (rouge = polarisation directe) : corrélation pour chaque déplacement à
  ±10 pixels. Éprouve la lecture de la fenêtre et la conversion. Précision d'un pixel de tuile (un pixel NISAR de 20 m
  en couvre près de deux) ;
- B. le bassin du moteur, posé sur la grille par ses longitudes et latitudes, contre la mosaïque Sentinel-2 d'EOX 2025
  (sombre = eau) : éprouve la place des masques, sans échos de quai.
Tests : décalages connus retrouvés sur des tuiles fabriquées (A à un pixel près, B exactement), tuile illisible sans
effet sur le reste de l'essai ; téléchargement et assemblage essayés sur les vraies tuiles de GIBS et d'EOX (3 à 4 s par
port), et sur la vraie image d'EOX un masque décalé de deux pixels est retrouvé. Paquet
`0fa2abe7635861dd94bcdc5543f7ae89c3422ceb785f9eb1736a0f4f748c1ef4`. Lecture prévue : A et B à zéro (± 1 pixel), le
calage tient et seul l'indicateur de côte était en cause ; A décalé, l'erreur est dans le script ; B décalé, dans la
place des masques du moteur (et donc aussi dans la mesure Sentinel-1 en service).

**Cinquième passage** (10/12/2026, 00:33 UTC ; `nisar_occupancy` `ef9530fb…`) :

| | Shanghai | Singapour |
|---|---|---|
| A. NISAR lu par le script contre GIBS | [0, 0], corrélation 0,857, pic net | [0, 0], corrélation 0,719, pic net |
| B. masque du moteur contre Sentinel-2 (EOX) | [10, 10] au bord, 0,193 → 0,249, profils plats | [4, -8], 0,066 → 0,105, profils plats |

- **A tranche** : la lecture de la fenêtre et la conversion UTM du script posent chaque pixel où GIBS pose le même
  produit, à un pixel de tuile près (16 à 19 m), aux deux ports et aux deux espacements (profils en pointe, symétriques).
  Le doute sur le centre des pixels (§ 37.9, non vérifié) est levé à cette précision.
- **B ne tranche pas** : corrélations faibles et sans pic. L'indicateur optique (pixels sombres = eau) est mauvais sur
  ces deux ports : eau turbide et claire à Yangshan, végétation aussi sombre que l'eau à Singapour (déjà vu sur les
  superpositions de GIBS). La place des masques du moteur n'est donc ni confirmée ni infirmée.
- Reste à vérifier, avant tout usage de la mesure : la place des masques du moteur. Les quatre indicateurs tirés de
  l'image radar ou optique penchent le plus souvent vers le sud (et vers l'ouest à Singapour), sans pic : indice faible,
  qui peut venir des indicateurs eux-mêmes. Suite prévue : relever les masques du cache (lecture seule) et les comparer,
  dans l'environnement de travail, à l'image NISAR de GIBS et à la mosaïque d'EOX, à pleine résolution et à l'œil.

### 37.10 Masques d'eau du moteur : bien placés, mal remplis — 10/12/2026

Relevé par l'auteur (lecture seule du second niveau du cache, empreinte du fichier vérifiée de part et d'autre :
`6a45f4d0…`) : bassin et eau permanente de Shanghai et de Singapour, construits le 02/11/2026 vers 21:50 UTC, clés
d'emprise conformes. Décodés dans l'environnement de travail, posés sur la grille des tuiles du zoom 13 (GIBS NISAR des
02 et 03/12, EOX Sentinel-2 2025), regardés à l'œil ; zones du moteur recalculées par `port_engine.berth_zones`.

- **Place** : les rivages du bassin tombent sur ceux de l'optique aux deux ports. Les masques ne sont pas décalés.
- **Contenu, Singapour** : le grand terminal à conteneurs du bas de l'emprise (terre-plein quadrillé sur l'optique,
  clair sur le radar NISAR) est entièrement dans le bassin, sauf un ovale ; des taches de bassin couvrent la ville, une
  colline boisée et une partie du terminal de droite. Bassin : 44,6 % de l'emprise.
- **Contenu, Shanghai (Yangshan)** : rivage juste ; taches de bassin dans le terre-plein et sur les toits ronds des
  réservoirs ; parcelles de remblai du nord-est dans le bassin (peut-être en eau une partie du temps). La bande des
  quais du sud-ouest, où accostent les porte-conteneurs, est classée eau permanente, donc hors des postes réels.
- **Effet sur les zones du moteur** (part des pixels de chaque zone sur du radar clair, seuil d'Otsu de la luminance
  NISAR de GIBS, filtre médian 5 × 5) :

  | | Postes réels | Rade | Eau permanente |
  |---|---|---|---|
  | Singapour | 85 % | 34 % | 30 % |
  | Shanghai | 40 % | 9 % | 10 % |

  À Singapour, les « postes réels » sont pour l'essentiel sur la ville et les terre-pleins, et le terminal à conteneurs,
  rangé dans l'eau loin de tout bord, est en rade : ses conteneurs peuvent y être comptés comme navires au mouillage.
- **Cause probable** (non vérifiée) : le bassin compte comme eau tout pixel vu en eau dans 5 % des vues claires
  (`EVER_WATER_FREQ`) ; avec peu de vues claires (saison des pluies, minimum de 3), une seule fausse détection d'eau
  (ombre, toit ou terre-plein sombre, classe SCL ou MNDWI) suffit. Le contrôle de la côte sur le radar (§ 37.9) en
  portait la trace sans pouvoir la nommer.

Ce que cela touche : la mesure Sentinel-1 en service (méthode des postes réels, depuis le 02/11) utilise ces masques ;
ses occupations publiées pour ces deux ports sont au moins suspectes, et la mesure NISAR, qui reprend les mêmes masques,
ne peut pas être étalonnée dessus. Rien n'est changé : la décision revient à l'auteur (Q24). Les masques seront
reconstruits par la même méthode vers le 14/12 au soir (§ 37.9).

Non vérifié : les 17 autres ports ; la cause exacte ; l'effet chiffré sur les occupations publiées (aucune n'a été lue) ;
« radar clair » n'est pas « terre » (un navire à quai est clair aussi), d'où le regard sur les images, qui seul montre où
tombent les zones.

### 37.11 S32 : contrôle des masques d'eau contre WorldCover — 10/12/2026

L'auteur lance les points 1 et 2 de Q24 et demande d'ajouter au plan la vue des ports dans le panneau (images, couches
et zones en transparence). Il propose aussi d'autres couches optiques (infrarouge, « moisture ») pour discriminer l'eau,
les navires et les conteneurs à terre. Réponse consignée : l'infrarouge est la bonne physique (l'eau absorbe le proche
et le moyen infrarouge), mais le moteur l'emploie déjà (MNDWI, B03 et B11) ; l'indice « moisture » (B8A, B11) mesure
l'eau des sols et de la végétation, pas l'eau libre ; aucune bande ne sépare un navire d'une pile de conteneurs, que
seuls le lieu (sur l'eau ou à terre) et le temps distinguent ; le défaut est dans la règle de décision du bassin.

**Protocole** `protocols/port_water_masks.md` (commit `e7e2cb4`, poussé avant tout calcul avec WorldCover) :
- A. contrôle contre ESA WorldCover 2021 (10 m, Planetary Computer, la source du panneau), au centre de chaque pixel
  du masque ; parts de terre dans les postes (T_p ≤ 25 %), le bassin (T_b ≤ 10 %), la rade (T_r ≤ 5 %), eau manquée
  (E_m ≤ 15 %) ;
- B. construction proposée : 120 jours, 8 vues claires au moins, eau dans 20 % des vues et au moins 2 fois, petites
  taches retirées sans combler la terre, contrôle A sur chaque masque reconstruit ; à valider par l'auteur ;
- C. vue des ports dans le panneau, au plan.

**Code** : `port_masks.py` (lecture des couleurs de la légende, échantillonnage sur la grille du moteur, parts, règle,
calcul exploratoire sur le masque `legacy` à 25 % nettoyé) ; `port_masks_check.py` (lanceur pour le serveur, les 19
ports, lecture seule, mêmes chargements que `nisar_check.py`). Tests : `test_port_masks.py` (12), tuiles fabriquées
aux couleurs de la légende ; module nouveau, sans ancien code à confronter.

**Premiers résultats, sur les deux masques déjà relevés** (environnement de travail, WorldCover réel, 26 tuiles) :

| | T_p (postes sur terre) | T_b | T_r | E_m | Verdict | Bassin nettoyé (exploratoire) T_p / T_b |
|---|---|---|---|---|---|---|
| Shanghai | 71 % | 13 % | 6 % | 0,5 % | non validé | 69 % / 11 % |
| Singapour | 88 % | 42 % | 28 % | 1,2 % | non validé | 87 % / 38 % |

Le défaut est un excès d'eau (E_m faible partout), surtout de grandes surfaces (le nettoyage des petites taches change
peu). Réserve : à Shanghai, une part de T_b et de T_r vient des parcelles de remblai du nord-est, peut-être en eau
depuis 2021 (WorldCover date de 2021).

Essai à blanc du lanceur dans la disposition du serveur (paquet `4a5cf487…`, faux second niveau contenant les deux
masques relevés, vrai WorldCover) : mêmes chiffres, port sans masque dit (`engine_water_mask_missing`). Commande pour
les 19 ports donnée à l'auteur.

### 37.12 Contrôle des 19 masques en service : 1 validé sur 19 ; le proche infrarouge corrige — 10/12/2026

**Contrôle A sur le serveur** (10/12/2026, 18:01 UTC ; empreintes du paquet vérifiées par l'auteur ; moteur du site
`3323a25cf838` ; masques du second niveau, construits les 02 et 03/11) :

| Port | T_p | T_b | T_r | E_m | Verdict | Exploratoire (≥ 25 %, nettoyé) T_p / T_b / T_r |
|---|---|---|---|---|---|---|
| CNSHA | 71 % | 13 % | 6 % | 0 % | non validé | 48 / 7 / 3 |
| SGSIN | 88 % | 42 % | 28 % | 1 % | non validé | 63 / 27 / 22 |
| CNNGB | 67 % | 8 % | 0 % | 3 % | non validé | 46 / 2 / 0 |
| KRPUS | 93 % | 54 % | 47 % | 0 % | non validé | 95 / 53 / 33 |
| TWKHH | 84 % | 62 % | 31 % | 4 % | non validé | 9 / 5 / 0 |
| NLRTM | 72 % | 34 % | 7 % | 18 % | non validé | 64 / 15 / 6 |
| BEANR | 69 % | 20 % | 4 % | 9 % | non validé | 60 / 12 / 4 |
| DEHAM | 43 % | 27 % | 6 % | 8 % | non validé | 41 / 18 / 6 |
| GRPIR | 44 % | 11 % | 4 % | 3 % | non validé | 44 / 6 / 4 |
| MAPTM | 59 % | 30 % | 15 % | 1 % | non validé | 54 / 21 / 14 |
| USLAX | 53 % | 13 % | 1 % | 2 % | non validé | 51 / 7 / 1 |
| USHOU | 49 % | 8 % | 0 % | 4 % | non validé | 8 / 2 / 0 |
| BRSSZ | 12 % | 18 % | 0 % | 3 % | non validé | 10 / 3 / 0 |
| PACLN | 32 % | 8 % | 4 % | 11 % | non validé | 29 / 6 / 2 |
| AEJEA | 16 % | 7 % | 0 % | 2 % | **validé** | 2 / 2 / 0 |
| AEKHL | 46 % | 6 % | 4 % | 1 % | non validé | 54 / 5 / 4 |
| ZADUR | 64 % | 16 % | 3 % | 2 % | non validé | 62 / 12 / 1 |
| DJJIB | 38 % | 12 % | 7 % | 0 % | non validé | 16 / 9 / 6 |
| ILHFA | 73 % | 19 % | 8 % | 2 % | non validé | 73 / 11 / 6 |

Part des « postes réels » sur la terre de WorldCover : 12 à 93 %, médiane 59 %. Le défaut touche donc presque toute
la mesure Sentinel-1 des ports en service depuis le 02/11, pas deux ports. Un seuil de fréquence plus strict (colonne
exploratoire, masque à 25 %) ne suffit pas : médiane 48 %, 5 ports sous 25 %.

**Correction de ce que j'avais dit à l'auteur** (réponse du 10/12, § 37.11) : « le défaut n'est pas l'indice mais la
règle de décision ». C'était faux pour l'essentiel : l'essai ci-dessous montre que la règle de fréquence seule ne
corrige presque rien, et que le proche infrarouge, que l'auteur proposait, corrige presque tout. Le MNDWI (vert contre
infrarouge moyen) prend pour de l'eau des surfaces bâties (conteneurs peints, toits), défaut connu de cet indice ;
l'eau, même turbide, est plus sombre en proche infrarouge qu'en vert, ce que ces surfaces ne sont pas.

**Essai exploratoire des règles** (`port_masks_explore.py`, scènes Sentinel-2 L2A du Planetary Computer, sans clé ni
quota Copernicus, du 04/07 au 02/11/2026, soit les 120 jours qui précèdent la construction des masques en service ;
règle A contre WorldCover ; part des postes sur terre T_p / part du bassin T_b / part de la rade T_r / eau manquée E_m) :

| Port | Vues claires (médiane) | Règle du moteur refaite | B (fréquence seule) | B + proche infrarouge |
|---|---|---|---|---|
| CNSHA | 28 | 77 / 12 / 6 / 0, non | 54 / 8 / 3 / 2, non | 4 / 1 / 0 / 8, **validé** |
| SGSIN | 13 | 84 / 40 / 27 / 2, non | 75 / 28 / 24 / 4, non | 21 / 11 / 0 / 6, non (T_b) |
| CNNGB | 12 | 52 / 8 / 0 / 1, non | 30 / 2 / 0 / 2, non | 3 / 0 / 0 / 3, **validé** |
| KRPUS | 18 | 95 / 54 / 49 / 0, non | 95 / 53 / 40 / 1, non | 14 / 3 / 0 / 11, **validé** |
| TWKHH | 28 | 67 / 53 / 4 / 6, non | 10 / 6 / 0 / 17, non | 1 / 2 / 0 / 18, non (E_m) |
| NLRTM | 16 | 66 / 43 / 6 / 3, non | 44 / 16 / 5 / 5, non | 1 / 1 / 0 / 8, **validé** |
| BEANR | 7 | 63 / 20 / 4 / 4, non | 59 / 5 / 0 / 34, non | 2 / 0 / 0 / 34, non (E_m) |
| DEHAM | 20 | 43 / 26 / 6 / 8, non | 48 / 18 / 5 / 15, non | 2 / 2 / 0 / 19, non (E_m) |
| GRPIR | 51 | 28 / 10 / 4 / 2, non | 30 / 6 / 4 / 4, non | 0 / 0 / 0 / 5, **validé** |
| MAPTM | 41 | 73 / 26 / 16 / 1, non | 54 / 22 / 14 / 2, non | 5 / 3 / 0 / 10, **validé** |
| USLAX | 24 | 35 / 12 / 1 / 3, non | 32 / 7 / 1 / 4, non | 2 / 1 / 0 / 6, **validé** |
| USHOU | 67 | 19 / 7 / 0 / 4, validé | 12 / 2 / 0 / 5, validé | 7 / 1 / 0 / 7, **validé** |
| BRSSZ | 10 | 11 / 17 / 0 / 4, non | 8 / 2 / 0 / 6, validé | 0 / 0 / 0 / 8, **validé** |
| PACLN | 14 | 31 / 10 / 4 / 2, non | 30 / 7 / 2 / 3, non | 1 / 1 / 0 / 5, **validé** |
| AEJEA | 85 | 10 / 8 / 1 / 1, validé | 1 / 2 / 1 / 2, validé | 0 / 0 / 0 / 7, **validé** |
| AEKHL | 111 | 37 / 6 / 4 / 1, non | 46 / 6 / 4 / 1, non | 0 / 0 / 0 / 26, non (E_m) |
| ZADUR | 32 | 72 / 21 / 5 / 1, non | 66 / 13 / 4 / 2, non | 1 / 1 / 0 / 4, **validé** |
| DJJIB | 31 | 29 / 10 / 8 / 0, non | 13 / 9 / 7 / 1, non | 2 / 1 / 0 / 3, **validé** |
| ILHFA | 29 | 74 / 17 / 7 / 2, non | 78 / 11 / 5 / 4, non | 0 / 0 / 0 / 6, **validé** |

- **B + proche infrarouge : 14 masques validés sur 19** (le moteur en service : 1). Les postes ne sont plus sur la
  terre (T_p de 0 à 21 %, 7 % au plus sauf Busan et Singapour) et la rade ne l'est plus nulle part (T_r = 0).
- Les cinq refus restants sont de l'autre sens : de l'eau manquée (Anvers 34 %, Khalifa 26 %, Hambourg 19 %,
  Kaohsiung 18 %) ou un bassin un peu trop large (Singapour, T_b 11 %). Causes à nommer sur les images (protocole A),
  hypothèses : trop peu de vues claires à Anvers (médiane 7, le minimum de B est 8 ; l'alternative de 180 jours est
  au protocole) ; remblais postérieurs à 2021 à Khalifa et Kaohsiung (WorldCover dépassé) ; Hambourg à voir.
- La règle du moteur refaite ici ne reproduit pas exactement les masques en service (fenêtre de 60 jours au lieu de
  120 en général, traitement du Planetary Computer et non de Copernicus ; Houston 19 % ici contre 49 % au serveur),
  mais elle en reproduit le défaut aux 17 autres ports.
- Exploratoire : rien n'est publié, rien n'entre dans le moteur. Aucune autre règle n'a été essayée après lecture de
  ces chiffres.

**Ce qui reste à décider (Q24)** : (b) la publication, d'ici le déploiement de masques validés, des occupations
Sentinel-1 des 18 ports non validés ; (c) l'adoption de B avec le proche infrarouge dans le moteur (requête avec la
bande B08, règle A sur chaque masque reconstruit, port sans valeur s'il échoue) et la fenêtre (120 ou 180 jours). Une
reconstruction automatique par l'ancienne méthode aura lieu vers le 14/12 si rien n'est déployé avant.

### 37.13 S33 : bassin B avec le proche infrarouge, contrôle A avant tout usage — 10/12/2026

**Décisions de l'auteur (Q24, 10/12/2026)** : « 1) masque non validé ; 2) oui, B + infrarouge, 120 jours ». J'avais
proposé un bassin à 20 % des vues ; en l'écrivant, j'ai relevé qu'il exclut de nouveau les postes occupés plus de 80 %
du temps, défaut corrigé par l'addendum 67. Comparaison présentée à l'auteur, faite **après** lecture des chiffres de
l'essai (§ 37.12) et dite comme telle : 5 % valide 13 masques sur 19, 10 % (au moins deux fois) 14, 20 % 14, et 20 %
retire 16 à 42 % de la surface des postes des ports validés par rapport à 5 %. Réponse de l'auteur : « ok, on passe à
10 %, c'est préférable ». Le seuil de 10 % n'est donc pas une règle fixée avant calcul ; le protocole le dit
(`protocols/port_water_masks.md`, B et décisions).

**Ce qui change**

- **Construction du bassin** (`port_engine.py`, version 3 des masques) : une vue claire est en eau si Sentinel-2 la
  classe eau (SCL 6) ou si son MNDWI dépasse 0,1, **et** si elle est plus sombre en proche infrarouge (B08) qu'en vert
  (B03) ; une seule fenêtre de 120 jours (le repli de 60 à 120 jours disparaît) ; un pixel vu clair moins de 8 fois est
  inconnu ; plus de 20 % de l'emprise inconnue : pas de masque ; bassin = eau dans au moins 10 % des vues et au moins
  deux fois ; taches d'eau de moins de 0,5 % de l'emprise retirées, terre enclavée jamais comblée ; eau permanente =
  bassin en eau au moins 95 % du temps. L'ancienne bande (eau ≥ 25 %), publiée à côté pour comparaison, se calcule
  désormais sur la même fréquence, donc avec le proche infrarouge : elle ne reproduit plus l'ancienne mesure à
  l'identique.
- **Contrôle A avant usage** (`check_water_mask`, `port_masks.fetch_worldcover_classes`) : chaque masque construit est
  comparé à WorldCover 2021 (tuiles du Planetary Computer au zoom 14, règle A du protocole) ; le verdict est gardé
  (`port:watermask_check:<code>`) avec l'heure de construction du masque qu'il juge, refait à chaque reconstruction, et
  au balayage suivant quand WorldCover n'a pas répondu (un contrôle impossible ne valide pas). Une tuile hors de
  l'emprise de WorldCover (HTTP 404 « No assets found », réponse réelle en pleine mer, essayée le 10/12) laisse ses
  pixels inconnus, comme au contrôle du serveur ; aucune tuile lue = contrôle impossible.
- **Masque non validé** : `occupancy` absente, `error: mask_not_validated`, parts et raison publiées (`mask_check`) ;
  aucune requête Sentinel-1 ni Sentinel-2 pour ce port.
- **Pas de masque** (trop peu de vues claires, ou bassin trop petit) : `error: no_water_mask` avec sa raison, au lieu de
  `None`, que le balayage publiait « moteur indisponible » (étiquette fausse) ; l'absence est gardée un jour, pour ne
  pas redemander 120 jours d'images Sentinel-2 à chacun des trois balayages quotidiens.
- **Méthode renommée** `postes_reels_controles` : l'indice d'activité, les variations et estimations par passages
  connus, la composante « ports » de l'Oracle (échauffement de 24 relevés), la composante « congestion » et les indices
  par zone de la tension du fret (10 jours d'historique), et les signaux faibles (nouvelle série
  `log.port_berths_checked` ; `log.port_berth_occupancy` s'arrête) repartent de zéro : rien n'y mélange les relevés
  faits sous les masques faux avec les nouveaux.
- **NISAR** (`nisar_occupancy.engine_masks`, `nisar_check`) : ne lit que des masques validés, dont le contrôle porte
  sur la construction en cache.
- **Quant-Lab** : lignes « Masque d'eau non validé, sans valeur : … (raison) » et « Sans masque d'eau, sans valeur :
  … (raison) », à part de « Sans mesure radar sur 7 jours » ; ces ports n'ont ni estimation ni dernier passage du cycle.
- **Méthodologie** : § 1.9 (120 jours), carte « Real berths » réécrite, carte « Water mask check », schéma du flux,
  ligne du Journal des méthodes.

**Essai sur données réelles** (10/12/2026, après le code) : la construction et le contrôle **tels qu'écrits dans le
moteur** (`masks_from_frequency`, `mask_metrics`, `verdict`) appliqués aux fréquences Sentinel-2 de l'essai
exploratoire (Planetary Computer, 04/07 au 02/11/2026) :

| Port | T_p | T_b | T_r | E_m | Verdict |
|---|---|---|---|---|---|
| CNSHA | 6 % | 1 % | 0 % | 7 % | validé |
| SGSIN | 51 % | 19 % | 0 % | 5 % | non (T_p, T_b) |
| CNNGB | 4 % | 1 % | 0 % | 2 % | validé |
| KRPUS | 28 % | 10 % | 0 % | 8 % | non (T_p) |
| TWKHH | 3 % | 5 % | 0 % | 14 % | validé |
| NLRTM | 3 % | 4 % | 0 % | 6 % | validé |
| BEANR | – | – | – | – | pas de masque (51 % de l'emprise vue moins de 8 fois) |
| DEHAM | 5 % | 3 % | 0 % | 17 % | non (E_m) |
| GRPIR | 1 % | 1 % | 0 % | 4 % | validé |
| MAPTM | 10 % | 4 % | 0 % | 9 % | validé |
| USLAX | 3 % | 1 % | 0 % | 6 % | validé |
| USHOU | 8 % | 2 % | 0 % | 7 % | validé |
| BRSSZ | 0 % | 0 % | 0 % | 8 % | validé |
| PACLN | 2 % | 1 % | 0 % | 4 % | validé |
| AEJEA | 1 % | 1 % | 0 % | 6 % | validé |
| AEKHL | 8 % | 2 % | 0 % | 24 % | non (E_m) |
| ZADUR | 3 % | 2 % | 0 % | 2 % | validé |
| DJJIB | 5 % | 1 % | 0 % | 2 % | validé |
| ILHFA | 1 % | 1 % | 0 % | 5 % | validé |

**14 validés sur 19**, comme annoncé à l'auteur pour 10 %. Singapour est nettement moins bon qu'à 20 % (T_p 51 % contre
21 %) : à 10 %, le bassin y déborde sur les terre-pleins. Les causes des cinq refus restent à lire sur les images
(vue des ports, protocole C) ; les hypothèses du § 37.12 (nuages d'automne à Anvers, remblais postérieurs à 2021) ne
sont pas établies, et la méthodologie ne les donne plus comme causes. Lecture de WorldCover par la fonction du moteur
sur les 19 emprises réelles : 19 lues, aucune tuile absente, 3 à 29 s par port (environ 4 minutes en tout, depuis ce
conteneur).

**Constats faits en chemin**

- Ma première rédaction de la carte « Water mask check » donnait les refus de la règle à 20 % (Kaohsiung refusé,
  Busan validé) et présentait des hypothèses comme des causes ; corrigée avant tout envoi.
- Ma première version de `fetch_worldcover_classes` tenait une tuile absente pour une erreur : un port touchant la
  pleine mer n'aurait jamais été contrôlé, donc jamais mesuré. Trouvé en relisant, essayé sur le Planetary Computer,
  corrigé (test vu en échec d'abord).
- Le moteur rendait `None` sans masque, publié « moteur indisponible », et redemandait le masque à chaque balayage :
  défaut ancien, rendu fréquent par la règle des 8 vues (Anvers). Corrigé (test vu en échec d'abord).
- Le second niveau du cache (SQLite) garde une valeur jusqu'à trois fois sa durée : un masque vit en pratique jusqu'à
  42 jours, une absence de masque jusqu'à 3 jours. Constat, non changé.
- Commentaires restés sur « postes réels, addendum 67 » comme méthode en cours (tension du fret, indice d'activité,
  Oracle, balayage) : mis à jour.
- La fixture de `test_freight_tension.py` écrivait le nom de la méthode en dur ; elle lit maintenant `METHOD`.
- La carte « Real berths » de la méthodologie cite une mesure du 2 novembre (92 % de la bande de bord de Houston et
  91 % de celle de Ningbo sont des rives sans poste) faite sous les masques que le contrôle n'a pas validés. Laissée en
  place, datée ; à refaire sous les masques contrôlés avant de la garder.

### 37.14 Entrées du Trade-Bot : bascule, à dater au déploiement

Les ports entrent dans le Trade-Bot par l'Oracle, dont la composante « ports » (domaine approvisionnement) entre dans
la sortie que lisent le cadre de décision (`oracle:adjusted`, à défaut `oracle:latest` : v1) et les entrées de la v2
(`v2_inputs`), et par la tension du fret, archivée en observation avec les lectures du balayage (aucune conviction ne
la lit). Chemins lus dans le code, non suivis en marche. Le changement est en amont des deux moteurs : il les touche
de la même façon. Ligne prête pour le tableau « Dates de
bascule des entrées du Trade-Bot » de l'audit des données, à compléter avec la version et l'heure relevées dans
`/var/backups/geopol-deploy/*/meta.json` :

| Lot | Version | Déployée (CET) | UTC | Entrées du Trade-Bot modifiées | Moteurs |
|---|---|---|---|---|---|
| S33 masques d'eau contrôlés | `150cbf8` | 11/12/2026 02:07:42 | 11/12/2026 01:07:42 | Ports : méthode `postes_reels_controles` (bassin avec le proche infrarouge sur 120 jours, contrôle contre WorldCover 2021 avant usage, décision Q24 de l'auteur du 10/12/2026) ; un port au masque non validé ou sans masque est absent avec sa raison. Oracle : composante « ports » en échauffement (24 relevés), puis indice des seuls ports validés. Tension du fret : composante « congestion » et indices de zone en attente de 10 jours d'historique de la nouvelle méthode (couverture 0,75 au plus d'ici là). Occupations publiées depuis le 02/11/2026 20:44 UTC sous les masques non validés (18 ports sur 19 ; Jebel Ali gardé) marquées absentes dans `port:occupancy:history`, `series_archive` et les observations des signaux faibles (décision Q25 de l'auteur, 10/12/2026) ; l'archive des observations n'est pas réécrite | v1 et v2 |

Les occupations publiées depuis le 02/11 sous les masques faux restent dans l'historique avec leur méthode
(`postes_reels`) ; la nouvelle méthode ne les lit pas. L'auteur a décidé de les marquer, comme les zéros thermiques de
Q1a (Q25, § 37.16) : la ligne de bascule le dit, avec l'heure du marquage à relever dans son rapport. Marquage Q25
écrit le 11/12/2026 à 15:34:01 UTC (sauvegarde `Flask/instance/ports_q25_20261211T153401Z`, § 37.24).

### 37.15 Preuves et ce qui n'a pas été vérifié

- **Tests vus en échec d'abord**, fichiers actuels exécutés contre le code de base `aaa82ed` :
  `test_port_masks_checked.py`, 21 cas : 18 échouent, 3 passent (eau turbide gardée, vues nuageuses écartées, poste
  occupé 9 fois sur 10 gardé dans le bassin : comportements conservés, vérifiés pour qu'ils le restent) ;
  `test_port_masks.py`, les 3 nouveaux cas échouent (la lecture de WorldCover par le moteur n'existait pas ; sur ma
  première version de S33, seul le cas de la tuile absente échouait) ; `quantlab_ports_mask.test.js`, 3 cas sur 3
  échouent. Tous passent sur le code final.
- **Tests existants adaptés** (sujet inchangé : chacun fournit maintenant un contrôle de masque validé, que la mesure
  exige) : `test_port_engine.py`, `test_port_radar_cycle.py`, `test_port_berths.py`, `test_nisar_check.py`,
  `test_nisar_occupancy.py`, `test_freight_tension.py` (nom de méthode). `test_port_engine.py` : l'assertion « sans
  masque, `None` » devient « sans masque, `no_water_mask` », comportement voulu. `test_port_berths.py` : le test de la
  fenêtre allongée par temps nuageux devient celui de la fenêtre unique de 120 jours.
- Suites (économie, satellite, signaux faibles, cœur et Oracle, Trade-Bot, archive, géopolitique), arbre final :
  3 065 réussis, 35 sautés, 1 échec, celui de l'horloge du Trade-Bot (`test_position_prices.py::test_the_v1_engine_does_not_stop_out_on_yesterday_close_once_the_market_is_open`),
  relancé sur `aaa82ed` : il y échoue de même. Cause : sa position s'ouvre le 01/12 sur la couche « medium »
  (horizon de 7 jours), et `RiskManager.check_horizon_expiry` lit `datetime.now()` ; depuis le 08/12, la position est
  clôturée pour horizon dépassé. Corrigé le 11/12 à la demande de l'auteur, dans le test seulement : l'horloge de
  `risk_manager` y est fixée à l'heure du scénario (453 tests du Trade-Bot réussis) ; Node : 361 tests, 361 réussis ; contrôle `flake8` de la CI : 0.
- **Doublures** : images Copernicus et WorldCover fabriquées ; elles prouvent la règle et son application, pas les
  masques réels. Contrôle réel après déploiement : § 8.6.
- **Non vérifié** :
  - aucune requête réelle à Copernicus avec le nouvel evalscript (bande B08 ajoutée, 120 jours d'emblée) : réponse et
    coût en unités de traitement non mesurés ; les 19 masques seront reconstruits au premier balayage qui suit le
    déploiement (version 3), puis tous les 14 jours au moins ;
  - les fréquences de l'essai viennent du Planetary Computer, pas de Copernicus : même produit L2A de l'ESA, mais
    traitement et décalage radiométrique éventuellement différents ; le nombre de masques validés au serveur peut
    différer de 14 ;
  - durée du premier balayage : 19 constructions de masque et 19 lectures de WorldCover (environ 4 minutes depuis
    ce conteneur) dans un budget de 720 s ; les ports au-delà du budget passent au balayage suivant (`skipped`) ;
  - lecture de WorldCover depuis le serveur par le code du moteur : le contrôle S32 l'a lue depuis le serveur le
    10/12 (même adresse, même mosaïque), pas par cette fonction ;
  - causes des cinq refus, à lire sur les images.

### 37.16 Q25 : marquage des occupations publiées sous les masques non validés — 10/12/2026

**Décision de l'auteur** (10/12/2026) : « Q25 : oui, marque-les comme pour Q1a stp ».

**Ce qui est marqué.** Les relevés de méthode `postes_reels`, du premier balayage de la PR #187 (02/11/2026, 20:44 UTC,
audit des données, ligne de bascule) au déploiement de S33. Les masques en service sur toute la période ont été
construits les 02 et 03/11 (contrôle du serveur, § 37.12 : aucune reconstruction entre-temps, le second niveau du cache
les gardant jusqu'à 42 jours) ; le contrôle du 10/12 les a jugés : Jebel Ali validé, les 18 autres non. Dans chaque
relevé :
- les occupations et passages des 18 ports sont retirés ; ceux de Jebel Ali restent ;
- l'indice global et chaque indice régional deviennent absents, sauf si tous les ports qui les ont nourris (mesurés au
  radar et de capacité sourcée) sont validés, c'est-à-dire un jour où seul Jebel Ali aurait nourri l'indice ou la région
  « mena » (Haïfa n'y entre pas, capacité non sourcée) ;
- l'indice de l'ancienne bande devient absent (ses masques viennent de la même fréquence d'eau fautive) ;
- la méthode, la date et le nombre de ports mesurés restent ; la marque (`marked_absent`) dit la raison, la décision,
  le contrôle, l'instant du marquage, les ports gardés, et garde lisibles les valeurs retirées.

**Où.** Comme pour Q1a, la série et sa copie à long terme, plus la copie qu'en font les signaux faibles :
- `port:occupancy:history` (Redis et son miroir SQLite `redis_tier2.db`) ;
- `series_archive` (source `redis`, clé `port:occupancy:history`) : marquée dans la même opération, car l'archiveur
  recopie Redis dans l'archive à chaque passage (un relevé non marqué dans Redis effacerait la marque de l'archive, et
  un relevé marqué dans Redis la recopie à l'identique) ;
- `signal_observations` (mesure `log.port_berth_occupancy`) : valeur NOT NULL, les lignes devenues absentes sont
  supprimées après copie ; les signaux faibles relisent l'archive marquée sans les recréer (une valeur absente y est
  sautée).

**Jamais touchés** : les indices tirés de ces valeurs et qui gardent leur propre histoire (historique de la tension du
fret, statistiques de la composante « ports » de l'Oracle), les détections des signaux faibles (`signal_events`, comptées
dans le rapport), les valeurs courantes (`port:occupancy:*`, remplacées au premier balayage de S33) et
`tradebot_v2_observations`.

**Garde-fous du script** (`Flask/lib/port_mask_marking.py`) :
- refus tant que le dernier relevé de l'historique porte encore `postes_reels` (S33 non déployé, ou pas encore de
  balayage du nouveau moteur) ;
- refus pendant un balayage des ports (06:30, 14:30, 22:30, heure de Paris : de :25 à :50) ou quand son verrou
  `celery:lock:scan_port_occupancy` est posé ; le script prend ce verrou le temps de l'écriture (quelques secondes) ;
- Redis n'est réécrit que s'il n'a pas changé depuis la lecture (WATCH) ; sinon rien n'est écrit, PostgreSQL compris
  (transaction ouverte avant, annulée) ;
- copie d'abord l'historique entier, les lignes d'archive et les observations qu'il change, dans
  `Flask/instance/ports_q25_<instant>` (le rapport en donne le chemin) ; `--restore <dossier> --commit` remet tout ;
- relecture après écriture ; idempotent (un relevé déjà marqué n'est pas réécrit).

**Preuves.** `test_port_mask_marking.py`, 15 tests : marque d'un relevé (port validé gardé, indices nourris par lui seul
gardés), simulation sans écriture, écriture des quatre copies, archive égale aux relevés vivants marqués, second passage
sans écriture, copie et restauration exactes, refus (avant S33, pendant un balayage, verrou posé, historique réécrit
pendant l'écriture, Redis ou PostgreSQL absents). Outil nouveau : pas d'ancienne version sur laquelle les tests
échoueraient d'abord ; ils ont été éprouvés en cassant le script de quatre façons (aucun port validé, Redis non réécrit,
garde des balayages retirée, observations gardées) : 5, 4, 3 et 3 échecs. Doublures (faux Redis, fausse PostgreSQL, vrai
miroir SQLite) : la logique, pas le SQL sur un vrai PostgreSQL ni les données du serveur.

**Non vérifié** : les comptes réels (nombre de relevés, de valeurs, de lignes d'archive et d'observations) ; la
simulation sur le serveur les donne avant toute écriture (§ 8.6). Les requêtes SQL n'ont tourné sur aucun PostgreSQL.

### 37.17 S35 : vue des ports dans le panneau (protocole C) — 10/12/2026

Demande de l'auteur du 10/12 (protocole C de `protocols/port_water_masks.md`). Écrite après l'ouverture de la PR
globale (ohenrib-jpg/geopol-analytics#255), dans une copie de travail à part, pour une PR suivante : la vue lit les
masques que construit S33.

**Ce qui change**

- `routes_ports.py` (`/satellite/api/ports`) :
  - la liste des ports suivis, avec l'état du masque du moteur et le verdict de son contrôle ;
  - le détail d'un port : construction et fenêtre du masque, contrôle (quatre parts, verdict, raison), surface de
    chaque zone en hectares ;
  - `zones.png` : les zones de la mesure en couleurs, transparentes ailleurs, sur la grille du masque ;
  - `nisar` : les derniers passages NISAR sur l'emprise, lus au catalogue public d'ASF par les fonctions de
    `nisar_p0` (`asf_products`, `group_passes`) ; gardés 6 h ; un échec est dit (502) et gardé 10 min.
- Lecture seule du cache du moteur, avec les mêmes clés que `measure_port` : aucune requête à Copernicus, aucune
  reconstruction. Un masque absent, d'une ancienne construction ou d'une autre emprise n'est pas dessiné, et la raison
  est dite. Un contrôle n'est montré que s'il juge le masque en cache.
- Les zones sont celles de la mesure (`berth_zones`) : bord du bassin (0 à 20 m, écarté), postes réels (20 à 80 m,
  hors de l'eau permanente), rade (au-delà de 80 m), eau permanente.
- Panneau :
  - choix « Vue d'un port » dans les contrôles ;
  - encart du port : masque, contrôle, parts, légende et surfaces, zones affichables et opacité ;
  - quatre images : Sentinel-2 cloudless, Copernicus infrarouge (daté, compté dans le quota), NISAR à la date du
    dernier passage, WorldCover 2021 ;
  - changer d'image garde la vue du port, comme un permalien, au lieu de repartir du zoom minimal ;
  - le port est cadré à gauche des contrôles et de l'encart ;
  - textes dans les cinq langues (23 clés du panneau et 2 du gabarit).
- Méthodologie : § 1.12 et une ligne au Journal. Constat corrigé en chemin : la documentation de `berth_zones` parlait
  encore de 60 jours.

**Essai sur données réelles** (10/12/2026, vers 23:50 UTC) :
- Matériau : masques construits par la fonction du moteur à partir des fréquences Sentinel-2 de l'essai du § 37.12
  (Planetary Computer), pour Shanghai, Singapour et Rotterdam, avec leur contrôle réel contre WorldCover ; absence de
  masque pour Anvers.
- Montage : page réelle du site dans un navigateur, avec le gabarit et le script de la branche. Les routes sont servies
  par le code de la branche exécuté localement ; les tuiles (EOX, GIBS) et le catalogue d'ASF sont réels.

Résultats :
- les zones tombent sur l'emprise et suivent la côte de la mosaïque (Shanghai, Singapour, Rotterdam) ;
- Singapour, non validé (T_p 51 %) : le terre-plein à conteneurs de l'ouest de l'emprise est couvert de postes
  réels, ce qui rend visible la part refusée par le contrôle ;
- Shanghai, NISAR : image du dernier passage au catalogue d'ASF (03/12/2026, 10:36 UTC), servie par GIBS ; la vue et les
  zones restent, sans zoom intermédiaire ;
- Rotterdam : textes en anglais ; Anvers : rien n'est dessiné, la raison est dite ;
- aucune erreur de page.

Dans cet essai, WorldCover répond « non disponible » : son service n'était pas branché sur le serveur local ; la vue
n'y est pour rien. Les captures restent dans le dossier de travail ; aucune n'est versée au dépôt.

**Constats faits en chemin**

- **Shanghai.** Un étang de polder, au nord-est de l'emprise, à l'intérieur d'une digue, entre dans le bassin, et ses
  berges comptent comme postes réels. WorldCover le classe aussi en eau : le contrôle A ne peut donc pas l'écarter. Si
  rien n'y accoste, ce sont des postes toujours vides, qui abaissent l'occupation mesurée. À examiner sur les images
  après le déploiement ; aucune règle n'a été changée.
- **Singapour.** L'image montre le terre-plein à conteneurs dans le bassin, malgré le proche infrarouge. Pourquoi des
  vues y sont comptées en eau reste à établir ; ce n'est pas mesuré pixel par pixel.
- **Cadrage.** Dans la première version, l'encart et les contrôles cachaient une partie du port ; corrigé par le
  cadrage.

**Preuves**

- `test_ports_view.py` : 11 tests. Les routes n'existent pas sur l'ancien code, où chaque test échoue.
- `satellite_ports_view.test.js` : 9 tests ; les 9 échouent contre le script du panneau de la #255.
- Tests Node : 370 sur 370. Test des textes du panneau (`test_panel_i18n.py`) : réussi.
- Doublures : cache en mémoire au format du moteur, catalogue d'ASF simulé. Elles prouvent la logique ; l'essai
  ci-dessus montre l'affichage sur des données réelles.

**Non vérifié**

- les masques réels du serveur : ils seront construits au premier balayage de S33 ;
- le bouton Copernicus, qui demande le mode avancé ;
- la lecture du catalogue d'ASF depuis le serveur à la demande (S29 et S30 l'ont lu depuis le serveur, par script) ;
- l'affichage sur un petit écran ;
- un port n'entre pas dans les permaliens.

### 37.18 S36 : le Quant-Lab ouvre la vue de ses ports, la vue dit la mesure publiée — 11/12/2026

Constat de l'auteur, le 11/12 : les ports du logiciel vivent dans le Quant-Lab, à l'onglet Logistique, et rien n'y
menait à la vue de S35. Ses points 1 et 2 :

- **Du Quant-Lab vers la vue** : chaque port de l'onglet Logistique ouvre sa vue sur Sentinel-2 cloudless, dans un
  autre onglet (`/satellite/?port=CNSHA&layer=s2cloudless`) :
  - les ports mesurés, depuis le tableau ;
  - les ports au masque non validé, sans masque ou sans passage radar, depuis leur ligne.

  Un lien vers le panneau peut nommer un port ; un code invalide est ignoré, et c'est dit. L'image demandée garde la
  vue du port, et le lien de la vue garde le port.
- **De la vue vers le Quant-Lab** : l'encart commence par la mesure publiée, lue au même cache que le Quant-Lab
  (`port:occupancy:<code>`) :
  - l'occupation du dernier passage radar, avec son heure, et l'écart aux passages précédents du port ;
  - ou la raison de l'absence. L'estimation et le dernier passage du cycle sont donnés hors indice, et ne le sont pas
    quand le masque est en cause, comme au Quant-Lab ;
  - l'heure du balayage.
- **Constat corrigé en chemin** : le Quant-Lab annonçait les balayages à « 06:30, 14:30 et 22:30 UTC ». Le
  planificateur les lance à l'heure de Paris (`timezone='Europe/Paris'` ; essai de Celery 5.7 : le prochain 06:30 tombe
  à 05:30 UTC). L'étiquette dit maintenant « heure de Paris ».

**Preuves.**
- Sur le code de S35 (`fa6d8b4`), les nouveaux tests échouent : 2 en Python (`test_ports_view.py`) et 6 en Node (le
  lien, l'heure, le lien `?port=`, le code invalide, la mesure dans l'encart, la raison d'une absence de valeur).
- Le test « un code inattendu ne donne aucun lien » y passe, puisqu'il n'y avait aucun lien ; il reste comme
  garde-fou contre l'injection.
- Deux tests de S33 adaptés : ils acceptent le lien entre le nom du port et la raison ; leur objet ne change pas.

### 37.19 S37 : les ports dans l'indice de stress logistique, l'Oracle sans double compte — 11/12/2026

Décision de l'auteur (Q26), le 11/12 : l'occupation des ports est une composante de premier ordre du LSI. À l'origine,
le module de logistique doit montrer les concentrations de transits sur les axes maritimes, par la variation des
tonnages et l'occupation des zones à conteneurs. L'auteur demande aussi de « traiter » l'Oracle : avec les ports dans le
LSI, son domaine « approvisionnement » les aurait comptés trois fois (composantes « ports » et « LSI », et congestion
de la tension du fret).

**Protocole d'abord** : `Flask/modules/economic/protocols/lsi_ports.md`, commité seul (`efb1eba`) avant tout code. À
cette date, aucune occupation de la méthode en cours n'existait. Deux corrections de ma part avant tout calcul :
- l'échelle : j'avais proposé à l'auteur « 50 = la normale » ; les composantes du LSI mettent la normale à 0 (fluide)
  et comptent l'écart dans les deux sens, comme le BDI et les passages aux détroits. Avec 50, un port à son régime
  habituel serait sorti « perturbé » ;
- le Trade-Bot : j'avais écrit à l'auteur que le LSI est une entrée de conviction du moteur v2. Il n'y est plus depuis
  la v2.5 (03/11, `STRUCTURAL_LEVELS_IN_CONVICTION = False`, observation seule). Il atteint les deux moteurs par
  l'Oracle. La correction est notée et datée dans le protocole.

**Ce qui change**
- `logistics_stress_index.py` : composante `ports_congestion`, qui suit le protocole (§ 1 à 6) :
  - pour chaque port mesuré au radar par la méthode en cours, avec une capacité sourcée : l'écart de son occupation à
    la moyenne de ses passages précédents (`variation.points`) ;
  - D = moyenne des écarts absolus, pondérée par la capacité ; score = min(100, 4·D) ;
  - absente sous 6 ports ou 2 régions, avec la raison ;
  - signaux `PORT_CONGESTION` et `PORT_SLACK` au-delà de 15 points ;
  - poids 0,15, les neuf autres ×0,85 ; détail publié (`ports` : ports retenus, régions, D).
- `precompute_logistics_stress` lit `port:occupancy:all`, comme le Quant-Lab.
- Oracle (`components.collect`) : dès que le LSI publie une valeur pour ses ports, la composante « ports » prend le
  statut `in_lsi` et sort du composite ; son histoire continue de s'apprendre. La congestion de la tension du fret (écart
  entre les routes du Cap et de Suez) reste : grandeur relative, recouvrement partiel, signalé.
- Quant-Lab : libellé « Occupation des ports » dans les composantes du LSI.
- Méthodologie : carte « Ports in the logistics stress index » (§ 1.9), règle de l'Oracle (§ 5.1), ligne au Journal.

**Ce qui ne bouge pas tant que la composante est absente** : le LSI est la moyenne pondérée des composantes présentes,
et les neuf autres gardent leurs proportions. Il reste donc identique (vérifié par un test contre les neuf anciens
poids). Seule la confiance affichée se lit sur dix composantes (une composante mesurée : 10 % au lieu de 11 %). Un test
existant fixait 11 % ; il dit maintenant 10 %, avec la raison.

**Preuves** : `test_lsi_ports.py`, 11 tests ; les 11 échouent sur le commit du protocole (`efb1eba`), avant le code.
Doublures : un balayage des ports à la forme de `port:occupancy:all`, le catalogue en mémoire de l'Oracle.

**Non vérifié** :
- la composante sur des données réelles : aucune occupation de la méthode en cours n'existe avant le déploiement de
  S33. Il faut au moins trois passages par port, puis six ports dans deux régions, soit une à deux semaines ;
- le bruit de la mesure radar entre deux passages, qui donne un plancher au score ; il sera relevé après vingt jours
  (protocole, § 3) ;
- l'effet sur l'Oracle et sur les deux moteurs, à dater à la première valeur.

**Bascule données, à dater à la première valeur de la composante** (historique du LSI) :

| Lot | Version | Déployée (CET) | UTC | Entrées du Trade-Bot modifiées | Moteurs |
|---|---|---|---|---|---|
| S37 ports dans le LSI | à relever | à relever (première valeur de `ports_congestion`) | à relever | LSI : composante `ports_congestion` (0,15, les autres ×0,85 ; décision Q26 de l'auteur du 11/12/2026). Oracle : composante « ports » hors du composite « approvisionnement » dès que le LSI compte les ports. Le LSI reste hors de la conviction du moteur v2 (observation) ; il atteint les deux moteurs par l'Oracle | v1 et v2 |

### 37.20 Après la fusion de la PR globale : décisions de l'auteur et suites — 11/12/2026

**Fusion et déploiement** : la PR globale (ohenrib-jpg/geopol-analytics#255) est fusionnée le 11/12/2026 à 01:06 UTC
(`150cbf8`) et déployée par l'auteur dans la nuit (dossier `Flask` du serveur daté du 11/12, 02:07, heure du serveur).
Les bascules restent à dater à leurs premières valeurs (§ 36.3, § 37.14, § 37.19).

**Ports refusés par le contrôle A** (Singapour, Busan, Anvers, Hambourg, Khalifa) : pour l'auteur, la cause tient à
leur exposition ou à leur contraste naturel ; « quasi certain pour Khalifa, où les quais blancs se fondent avec le
sable sur de petits bassins ». Non vérifié : à lire sur les images avec la vue des ports, sur les masques construits par
le serveur. Tout changement de la construction des masques passe par sa décision.

**Étang de polder de Shanghai** (§ 37.17) : pour l'auteur, il ne perturbe pas le compte final ; « l'important est
cette justesse ». Ce qui est su : l'étang est dans le bassin du masque ; sa part des postes n'a pas été mesurée ; la
connexité de l'eau ne l'isole pas (CNSHA : une seule composante, aucun poste hors de la composante principale). Un biais
constant s'annule dans les écarts (variation d'un port, composante du LSI) ; il baisse le niveau d'occupation publié si
l'étang porte des postes jamais occupés. Laissé en l'état.

**Validation de l'occupation contre l'AIS** : retenue comme suite (« oui, bien vu »). Les masques sont validés (où l'on
mesure), l'occupation ne l'est pas (ce qu'on mesure). La comparaison mettra, port par port, les comptes de l'historique
AIS (S30) à l'heure de chaque passage radar en regard de l'occupation mesurée. L'AIS n'est pas une vérité de terrain :
des navires coupent leur balise. On attend donc un estimatif assez précis pour juger des variations, pas une égalité des
comptes. Protocole à écrire avant tout calcul, critères d'accord fixés d'avance ; données : des passages de la méthode
en cours (S33), donc après la réactivation du serveur.

**Bruit de la mesure radar entre deux passages** (protocole du LSI, § 3) : le relevé à vingt jours tombe après l'arrêt
du serveur ; il se fera à sa réactivation, sur les nouveaux passages.

**Étalonnage NISAR** : à repenser (accord de l'auteur). Constats : aucune tâche planifiée ne lance la mesure ; deux des
trois ports témoins (Anvers, Hambourg) sont parmi les ports refusés par le contrôle A ; l'arrêt du serveur rend
irréaliste le calendrier prospectif (P6, P7, Q23). Pistes : témoins choisis parmi les ports validés ; tâche planifiée ;
étalonnage sur des passages passés, qui rouvrirait Q23. Rien ne change au protocole avant la décision de l'auteur.

**Q13, quota Copernicus** (« priorité aux traitements logiciels, reliquat pour les recherches UI, plus de restriction
pour les utilisateurs non inscrits ») : la restriction des non inscrits n'existait pas ; un visiteur a la même limite,
connecté ou non (120 tuiles de 512 px par heure). Proposition, validée par l'auteur le même jour, faite au § 37.22 :
1. le balayage des ports compte ses requêtes dans le même compteur mensuel que les tuiles du panneau ;
2. les tuiles s'arrêtent quand ce compteur atteint le quota du compte moins la réserve des traitements pour le reste du
   mois (consommation d'un balayage, mesurée au compteur Copernicus avant et après un balayage, fois les balayages
   restants) ;
3. 60 tuiles par heure pour un visiteur non inscrit (3 à 5 vues), 120 pour un compte inscrit (inchangé).

**Q14 à Q19** : l'auteur les tranche « par les recommandations » de l'analyse, qui n'étaient pas encore écrites au moment de
son accord. Elles le sont ici, le 11/12/2026 ; l'auteur peut en reprendre une avant son application.
- **Q14** : retirer du code l'identifiant d'instance par défaut, après que l'auteur a vérifié que le `.env` du serveur
  porte `COPERNICUS_WMS_INSTANCE_ID` (compte de lignes, sans afficher la valeur), sans quoi Copernicus deviendrait « non
  configuré ». Le dépôt est privé (vérifié le 11/12/2026) ; la valeur reste dans son historique. La rendre inutilisable
  demanderait une nouvelle configuration dans le tableau de bord Sentinel Hub (facultatif).
- **Q15** : le bouton seul ; l'adresse ne suit pas la vue. Rien à changer.
- **Q16** : ne plus lister les cinq couches EOS tant qu'elles ne sont pas branchées (règle 6 : une façade non branchée
  n'est pas montrée comme utilisable) ; le connecteur reste. Les ouvrir demanderait un quota tenu par le site, comme
  pour Copernicus.
- **Q17** : les rapports restent sur VIIRS : date connue, aucun quota Copernicus.
- **Q18** : reportée ; aucune lecture des couches GIBS hors du panneau avant un protocole écrit et validé.
- **Q19** : choix de N9 validés tels que proposés : C1 Natural Earth 1:10 m (référence déjà employée par le système, au
  1:110 m), millésime daté au téléchargement ; C2 « Confident Clear » seul ; C3 drapeau 2 gardé ; C4 seuil de 50 % et
  Lune levée ; C5 à C7 tels qu'écrits (agences de presse : AFP, Reuters, AP, agences nationales) ; C8 NOAA-21 lu à
  part. Réserve : le guide de la collection 2.0 (tableaux 9 et 10) reste à lire avant tout calcul ; s'il change la
  définition des drapeaux, C2 à C4 se rouvrent. Le jeton Earthdata existe (Q20). Calcul après la réactivation.

**Q12** : la réponse de l'auteur (« oui, il tourne un peu en rond sur les données énergie ») était à préciser ; précisée
le même jour (« répare le canal »), faite au § 37.21.

**Dépendances** : `requirements.txt` ne déclarait pas cinq paquets importés par le code maintenu (`psycopg2`, `Pillow`,
`cryptography`, `cloudscraper`, `itsdangerous`) ; ils sont déclarés sans version figée. Les paquets optionnels (repli
ou échec déclaré) sont listés en commentaire. L'auteur met à jour le fichier du serveur.

**CI** : les 377 tests Node de l'interface sont bloquants (job `node`) ; `static/**` et `templates/**` déclenchent la
CI.

**Corrections de ce compte rendu** :
- le § 37.18 comptait 5 tests Node en échec sur le code de S35 ; ils sont 6 (le sixième : « sans valeur, l'encart dit
  pourquoi »). Revu le 11/12/2026 sur le commit d'origine et sur le commit rebasé : 6 en Node, 2 en Python ;
- les commits de S35 à S37 ont été rebasés sur `main` après la fusion (`425c57a` → `fa6d8b4`, `e0040be` → `729dc66`,
  `83539de` → `efb1eba`, `eb61d1e` → `091f875`) ; les 11 tests du LSI échouent aussi sur `efb1eba` (revu).


### 37.21 Q12 : le brief DS_Agent atteint les deux moteurs — 11/12/2026

**Décision** : l'auteur, le 11/12/2026 : « oui, répare le canal du brief DS_Agent, s'il te plaît, il ne parle que du
crack spread du pétrole à l'heure actuelle ».

**Constat revu sur le site** (11/12/2026, 13:13 UTC, routes publiques en lecture) : `omega:ds_agent_report` ne porte que
`received_at`, `report`, `source` (`DS_Agent`) et `timestamp` ; `report` est le brief brut, « [FR] … [EN] … ». La route
HTTP a réécrit la clé après le démon : le défaut du § 15.2 est toujours là.

**Ce qui change** :
- `/api/omega/ds-agent-report` découpe le brief reçu comme le démon (`Flask/lib/ds_agent_brief.py`, même règle que
  `DaemonAnalyzer._parse_bilingual_brief`, comparée sur sept cas) et garde `brief_fr`, `brief_en` et le texte reçu ;
- cadre de décision (moteur v1) : `ds_agent_brief` est disponible avec `brief_fr` (500 caractères au plus), ou absent
  avec sa raison : pas de rapport de moins de 2 h, ou rapport sans brief (la ligne d'état du repli de
  `ds_agent_tasks`). Il était publié `available: True` avec une chaîne vide, ou omis ;
- arbitre du moteur v2 : son extrait du dossier porte le même objet `ds_agent_brief`, placé juste après l'Oracle, avant
  les sections longues, pour rester sous la coupe des 9 000 caractères ;
- `/api/omega/ds-agent-brief?lang=en` rend la moitié anglaise (il rendait le texte bilingue brut) ;
- méthodologie : § 5.2, carte « Brief Generation » réécrite (canal, lecteurs, absence). Ses moteurs de langage sont
  corrigés d'après le code : la carte disait « Gemini 2.0 Flash », la chaîne est Gemma 4, Gemini 3.1 flash-lite,
  OpenRouter, Ollama Cloud, puis le modèle local. Ligne au Journal.

**Les deux moteurs** : le moteur v1 lit le brief dans son dossier (méta-analyste, dossier complet) ; le moteur v2 ne le
lisait nulle part. L'arbitre du v2 lit désormais le même objet, dans son extrait du dossier. Ce qui reste différent :
l'arbitre n'est consulté que lorsque les couches du v2 se contredisent franchement (strate B), et sa version compacte
(modèle local) ne reçoit aucun extrait du dossier. Le brief n'entre dans aucune couche chiffrée : ni la partie
algorithmique du v1 (`algo_decider`), ni les couches du v2 ne le lisent.

**Le crack spread** : le brief n'en parle pas. Les quatre briefs lus le 11/12 (de 12:07 à 13:10 UTC) parlent des
marchés, de l'énergie et du sentiment, sans crack spread. Ce que l'auteur relève vient donc, selon toute
vraisemblance, du reste du dossier du moteur LLM ; le brief y ajoute au plus 500 caractères de situation générale, et
ne suffira pas à lui seul à varier les décisions. Ce que le moteur retient du dossier se lit dans ses décisions :
chantier du Trade-Bot.

**Constats faits en chemin** (non corrigés) :
- les briefs de 12:39 et de 12:49 UTC affirment une « baisse massive » puis « significative » du nombre de victimes de
  conflits ; à 13:13, la variation d'OMEGA de `conflict_fatalities` est nulle (4 359 → 4 359). Baisse réelle ou
  effet de la collecte : non établi. Le brief la donne comme un fait ;
- le brief de 12:07 UTC annonce une « chute brutale » des indices américains, avant l'ouverture de New York ; non
  vérifié ;
- quatre briefs en une heure, déclenchés après les collectes RSS (`maybe_trigger_ds_agent`), quand la méthodologie
  annonce un cycle de 10 minutes et que la tâche planifiée tourne toutes les 3 heures (déjà relevé au § 15.2).

**Preuves** : `Flask/modules/tradebot/tests/test_ds_agent_brief_channel.py`, 14 tests (7 pour le canal, 7 cas du
découpage). Sur le code d'avant, les 7 tests du canal échouent : `KeyError: 'brief_fr'` après le passage du démon puis
de la route (le défaut relevé en ligne), `available: True` sans brief, aucun brief dans l'extrait du v2, texte bilingue
servi en anglais. Doublures : un faux Redis partagé par le démon et la route, la route appelée par le client de test de
Flask ; elles prouvent la logique du canal, pas le contenu des briefs. Suites du Trade-Bot, du cœur et de DS_Agent :
1 687 réussis, 9 sautés.

**Non vérifié** : le canal en marche sur le serveur ; l'effet sur les décisions des deux moteurs. Après déploiement, la
clé doit porter `brief_fr` et `brief_en` :

```bash
redis-cli get omega:ds_agent_report | python3 -c "import sys,json; d=json.load(sys.stdin); print(sorted(d)); print(d.get('brief_fr','')[:300])"
```

**Bascule données, à dater au déploiement** (ligne pour le tableau « Dates de bascule des entrées du Trade-Bot » de
l'audit des données, version et heure à relever dans `/var/backups/geopol-deploy/*/meta.json`) :

| Lot | Version | Déployée (CET) | UTC | Entrées du Trade-Bot modifiées | Moteurs |
|---|---|---|---|---|---|
| Q12 brief DS_Agent | `5ed161e` | 11/12/2026 16:16:32 (premier brief complet : 16:27:17) | 11/12/2026 15:16:32 (premier brief complet : 15:27:17) | v1 : `causal_intelligence.ds_agent_brief` porte le brief français de DS_Agent (500 caractères au plus) au lieu d'une chaîne vide, ou se dit absent avec sa raison. v2 : l'extrait du dossier lu par l'arbitre (strate B) porte le même objet. Décision Q12 de l'auteur du 11/12/2026 | v1 et v2 |


### 37.22 Q16 et Q13 : couches EOS retirées de la liste, quota Copernicus partagé — 11/12/2026

**Q16** (recommandation acceptée par l'auteur) : avec `EOS_API_KEY`, l'initialisation du module ajoutait au catalogue
les cinq couches EOS, qui ne s'affichent jamais (§ 25.2, 2). Elles ne sont plus listées ; le connecteur reste, pour le
jour où elles seront branchées avec un quota tenu par le site. Les tests de la clé hors des réponses publiques (S17)
restent comme garde-fous : leur catalogue ajoute lui-même ces couches. Preuve : `test_eos_layers_not_listed.py`
(initialisation réelle du module, clé factice) ; 2 des 3 tests échouent sur le code d'avant (les cinq couches listées),
le troisième vérifie que le connecteur reste. La méthodologie ne parle pas des couches EOS : rien à y changer.

**Q13** (décision de l'auteur, valeurs validées le 11/12/2026 : « C'est valide ») :
- le moteur des ports compte chacune de ses requêtes à l'API Process dans le mois (`count_engine_request`, appelé par
  `port_engine.process`), y compris celles qui échouent : une requête envoyée compte au quota du compte. Un compteur
  injoignable n'arrête jamais le moteur (la requête n'est alors pas comptée, et c'est écrit au journal) ;
- chaque balayage note son coût (requêtes du mois après le balayage moins avant) ; les neuf derniers sont gardés ;
- réserve du moteur : le plus fort de ces coûts (un balayage qui reconstruit un masque coûte plus), fois les balayages
  restants du mois (06:30, 14:30, 22:30 à Paris ; un test vérifie que c'est le calendrier de Celery) ;
- tuiles du panneau : le quota du mois (`COPERNICUS_REQUESTS_PER_MONTH`, 10 000 par défaut) moins les requêtes du
  moteur et sa réserve, et au plus `COPERNICUS_TILES_PER_MONTH` si ce plafond est réglé sur le serveur. Tant
  qu'aucun balayage n'est mesuré, la réserve est inconnue : l'état du quota le dit, et seules les requêtes du moteur
  déjà faites sont retirées ;
- 60 tuiles par heure pour un visiteur non inscrit (`COPERNICUS_TILES_PER_HOUR_ANONYMOUS`), 120 pour un compte
  (`COPERNICUS_TILES_PER_HOUR_PER_ACCOUNT`, ou l'ancienne `COPERNICUS_TILES_PER_HOUR_PER_VISITOR`) ;
- `/satellite/api/advanced/quota` publie la part du moteur (`engine` : requêtes du mois, coût d'un balayage, balayages
  restants, réserve) ;
- méthodologie : § 1.12, paragraphe du quota réécrit ; ligne au Journal.

Non compté : l'aperçu des emprises des ports (`/economic/api/macro/quant/ports/<code>/preview`, superadmin), qui
demande une image WMS à Copernicus.

**Preuves** : `test_copernicus_quota_share.py`, 12 tests ; les 12 échouent sur le code d'avant (fonctions absentes,
120 tuiles pour un visiteur non inscrit, tuiles permises jusqu'au quota entier). L'un d'eux fait tourner la vraie tâche
de balayage, avec un moteur factice qui compte deux requêtes par port. Cinq tests anciens de `test_copernicus_tiles.py`
fixaient 120 tuiles par heure pour une adresse IP : leurs valeurs suivent la règle nouvelle (60), sans rien changer à ce
qu'ils vérifient (part du jour, refus dit avec l'attente, course entre deux demandes, route du quota). Suite du module
satellite, des ports du LSI et de l'AIS des ports : 473 réussis.

**Non vérifié** : le coût réel d'un balayage (il se lira dans `engine.scan_cost` après le premier balayage qui suit le
déploiement, et se compare au compteur du tableau de bord Copernicus) ; la consommation réelle des tuiles. Le compteur
du moteur part de zéro au déploiement : les requêtes du moteur faites plus tôt dans le mois ne sont pas comptées, et la
part des tuiles de décembre en est surestimée d'autant.

```bash
curl -s https://geopolanalytics.fr/satellite/api/advanced/quota | python3 -m json.tool
```

**Entrées du Trade-Bot** : aucune. Le quota ne change ni les mesures du moteur des ports ni les tuiles servies tant que
le quota n'est pas atteint.


### 37.23 Contrôles du déploiement de la PR globale et Q14 — 11/12/2026

Relevés de l'auteur sur le serveur, le 11/12/2026 vers 13:20 UTC (commandes du § 8.6), environ douze heures après le
déploiement :

- **FIRMS (S1)** : grille mondiale sur NOAA-20 (28 399 détections) et NOAA-21 (25 057), fenêtre de 24 h, sans erreur
  de rafraîchissement ; Suomi NPP demandé seul répond `True 0`, comme prévu (une zone sans détection n'est pas un
  échec) ; sources par défaut : 58 415 détections, 1 doublon retiré. Une zone sans détection rend l'en-tête seul : le
  point laissé non vérifié au § 9.3 l'est maintenant.
- **`thermal_total` (Q1a)** : les 38 points des dernières 24 h valent 0,0 ; la simulation du marquage dit que le
  dernier zéro a été écrit à 01:00:11 UTC, avant le déploiement, et que le collecteur n'en écrit plus. À marquer : 479
  zéros dans la base vive, 2 802 dans l'archive. L'archive porte aussi 40 valeurs non nulles après l'arrêt du
  02/11 : le marquage n'y touche pas ; leur origine n'est pas établie. **Le marquage n'est pas encore écrit**
  (simulation seulement).
- **Couches** : 50 couches, ni CartoDB ni `max_zoom` ; aucune couche EOS listée, alors que le code déployé les liste
  quand la clé est présente : `EOS_API_KEY` n'est donc pas sur le serveur (réponse indirecte à la question préalable
  de Q16). Aucune adresse `ogc/wms` dans la liste ; `/api/advanced/token` : 404.
- **GIBS** : cinq couches vérifiées ; une date avant le début de la série rend 404 avec la date de début (10/02/2023).
- **EUMETView** : Sentinel-3A et 3B opérationnels, MTG en démonstration ; une emprise hors du disque de MTG est dite
  telle quelle. Santé des sources : tout `ok`, contrôle croisé FIRMS / SLSTR calculé.
- **Quota Copernicus** : 33 tuiles demandées ce mois-ci ; part du jour 476 (10 000 sur 21 jours restants) ; 120 tuiles
  par heure pour un visiteur (règle d'avant Q13). La commande de tuile du § 8.6 rendait `400` : elle demandait une tuile
  sans période, refusée depuis S22. La commande est corrigée.
- **Ports (S33)** : indice 44,9 sur 13 ports ; 14 ports ont une occupation. Singapour et Khalifa : `mask_not_validated` ;
  Anvers, Santos et Rotterdam : `no_water_mask` (la raison n'est pas dans la sortie de la commande employée). Busan et
  Hambourg, refusés sur les masques construits pour le contrôle du § 37.12, ont une valeur : leurs masques construits
  par le serveur ont donc passé le contrôle. Rotterdam et Santos, validés sur ces mêmes masques d'essai, n'en ont pas.
  Les verdicts et leurs raisons se lisent avec la boucle `port:watermask_check:*` et la commande d'ensemble de S33
  (§ 8.6), pas encore lancées. Variation : `too_few_passes` partout, attendu (trois passages par port).
- **AIS** : 12 ports comptés sur 19, 63 % des ports, 47,5 % des EVP, partiel ; 7 ports sans positions (Asie, golfe).
- **DS_Agent** : la clé ne porte pas `brief_fr` (défaut de Q12, corrigé dans la PR suivante, § 37.21).
- **Dépendances** : `psycopg2-binary` 2.9.11, `Pillow` 12.3.0, `cryptography` 46.0.5, `cloudscraper` 1.2.71,
  `itsdangerous` 2.2.0 : ces versions sont figées dans `requirements.txt`.

**Reste à faire sur le serveur** : écrire le marquage Q1a (`--commit`) ; simulation puis écriture du marquage Q25, hors
des balayages ; verdicts des masques ; dater les lignes de bascule (S1, S28, S33 et Q25) d'après
`/var/backups/geopol-deploy/*/meta.json`.

**Q14** : la variable est dans le `.env` du serveur (`grep -c` : 1, relevé de l'auteur). L'identifiant d'instance
écrit dans `layer_catalog.py` et `port_occupancy.py` est retiré : sans la variable, Copernicus n'est pas configuré, le
test de connexion échoue en le disant, une tuile est refusée avec la raison avant tout appel et sans rien compter, et
l'aperçu d'un port ne demande rien. La valeur reste dans l'historique du dépôt (six commits) ; le dépôt est privé.
Preuve : `test_copernicus_instance_required.py`, 5 tests ; 4 échouent sur le code d'avant (le cinquième vérifie
l'adresse quand la variable est réglée), dont un garde-fou qui refuse tout identifiant de cette forme écrit à côté du
nom de la variable. Deux tests anciens vérifiaient que l'adresse de l'instance ne sort pas vers le navigateur en la
comparant à la valeur écrite dans le code : leur catalogue reçoit maintenant une instance factice par la variable,
comme sur le serveur, et la vérification garde son objet. Suite du module satellite : 467 réussis. La CI de la PR a
relevé un troisième test dans le même cas, `economic/tests/test_port_occupancy.py` (paramètres WMS d'une image de port),
que je n'avais pas relancé après Q14 : seule la suite satellite l'avait été. Corrigé de la même façon (instance factice
par la variable) ; suite du module économique : 538 réussis.


### 37.24 Déploiement de la PR #256, marquages Q1a et Q25, verdicts des masques — 11/12/2026

Relevés de l'auteur sur le serveur, le 11/12/2026 entre 16:20 et 16:40 (heure de Paris), et lecture des routes publiques.

**Déploiements** (`/var/backups/geopol-deploy/*/meta.json`, heure du serveur, CET) :
- PR globale (ohenrib-jpg/geopol-analytics#255), version `150cbf8`, déployée le 11/12/2026 à 02:07:42 (01:07:42 UTC) :
  date des bascules S1, S28 et S33 (§ 9.5, § 36.3, § 37.14) ;
- PR suivante (ohenrib-jpg/geopol-analytics#256), version `5ed161e`, déployée le 11/12/2026 à 16:16:32 (15:16:32 UTC) :
  bascule Q12 (§ 37.21). Le brief écrit à 15:16:48 UTC avait encore l'ancienne forme (services pas encore redémarrés) ;
  le premier brief complet (`brief_fr`, `brief_en`) date de 15:27:17 UTC, lu sur la route publique.

**Contrôles de la PR #256** :
- `satellite.js?v=29` servi ; console du navigateur sans erreur à l'ouverture du panneau (relevé de l'auteur) ;
- vue des ports et liens depuis l'onglet Logistique du Quant-Lab : vérifiés à l'écran par l'auteur ;
- quota : la part du moteur est publiée (0 requête, 61 balayages restants, réserve inconnue avant le premier balayage
  mesuré) ; un visiteur non inscrit a 60 tuiles par heure ;
- brief DS_Agent : la clé porte `brief_fr` et `brief_en` depuis 15:27:17 UTC. La commande de l'auteur avait lu la clé
  juste avant, sous sa forme ancienne.

**Marquage Q1a** (écrit à 15:33:45 UTC, sauvegarde `instance/omega_q1a_20261211T153345Z`) : 472 zéros supprimés de la
base vive, 2 802 marqués dans l'archive ; après : aucun zéro depuis l'arrêt. La simulation de la nuit en comptait 479
dans la base vive : entre les deux, les points les plus anciens sont sortis de sa fenêtre glissante (premier zéro du
04/12 à 13:34, puis à 15:30 UTC). Les 40 valeurs non nulles de l'archive après l'arrêt restent, d'origine non établie.

**Marquage Q25** (écrit à 15:34:01 UTC, sauvegarde `Flask/instance/ports_q25_20261211T153401Z`) : 39 relevés marqués
dans l'historique vif et 39 dans l'archive (du 02/11 au 10/12), 234 observations des signaux faibles supprimées
(`log.port_berth_occupancy`, six sujets) ; les 39 valeurs de Jebel Ali gardées ; 23 événements non touchés ; le dernier
relevé porte déjà la méthode `postes_reels_controles`. Les deux scripts sauvegardent dans deux dossiers `instance`
différents (`instance/` pour OMEGA, `Flask/instance/` pour les ports), chacun celui de ses données.

**Verdicts du contrôle A sur les masques construits par le serveur** (11/12, 05:33 à 05:38 UTC, premier balayage du
moteur) :
- validés, 14 : Jebel Ali, Ningbo, Shanghai, Hambourg, Djibouti, Le Pirée, Haïfa, Busan, Tanger Med, Colón, Kaohsiung,
  Houston, Los Angeles, Durban ;
- refusés, 2 : Singapour (`T_p` 45,7 % > 25 %, `T_b` 18,2 % > 10 % : terre-pleins comptés en postes, comme au § 37.10)
  et Khalifa (`E_m` 25,3 % > 15 %) ;
- sans masque, 3 : Rotterdam, Anvers, Santos.

Même nombre de validés que sur les masques d'essai du § 37.12, mais pas les mêmes ports : Busan et Hambourg passent,
Rotterdam et Santos n'ont pas de masque. Trois ports sont près d'une limite : Kaohsiung (`E_m` 14,4 % pour 15 %),
Busan (`T_p` 14,5 %), Tanger Med (`T_p` 14,2 %).

**Khalifa** : l'hypothèse de l'auteur (« les quais blancs se fondent avec le sable sur de petits bassins ») porte sur des
quais comptés comme eau. La mesure dit autre chose : presque aucune terre dans les postes ni dans le bassin (`T_p`
0,1 %, `T_b` 0,2 %), mais un quart de l'eau vue par WorldCover hors du masque (`E_m`). Le masque manque de l'eau, ce qui
s'accorde avec de petits bassins perdus : taches trop petites retirées, ou eau claire et peu profonde qui ne passe pas
le critère « plus sombre en proche infrarouge qu'en vert ». Non vérifié sur les images.

**Ports sans masque** : la raison publiée réunit deux causes (« moins de 8 vues claires sur plus de 20 % de l'emprise
en 120 jours, ou bassin trop petit ») ; le moteur ne garde ni laquelle, ni les valeurs mesurées (part de pixels
inconnus, taille du bassin). Pour Rotterdam et Anvers, les nuages de l'automne sont la cause probable, non établie.
Proposition : garder ces deux valeurs et la cause dans la réponse du moteur (diagnostic seul, aucune règle changée),
avant toute décision sur la construction des masques.

**Haïfa** : mesuré (53,3) mais hors de l'indice pondéré, comme prévu depuis le 02/11 : sa capacité n'est pas sourcée.

**Bascules** : les lignes S1, S28, S33 (§ 9.5, § 36.3, § 37.14) et Q12 (§ 37.21) sont datées ; les heures des
marquages Q1a et Q25 sont ci-dessus. Elles sont prêtes pour le tableau « Dates de bascule des entrées du Trade-Bot » de
l'audit des données, qui n'est pas modifié ici. Reste à dater : S37, à la première valeur de `ports_congestion`.


### 37.25 S38 : diagnostic des ports sans masque d'eau — 11/12/2026

Demande de l'auteur du 11/12/2026, après les verdicts du § 37.24 : savoir pourquoi Rotterdam, Anvers et Santos n'ont pas
de masque avant de décider quoi que ce soit sur sa construction.

**Ce qui change** : le moteur refuse un masque pour deux causes, plus de 20 % de l'emprise vue moins de 8 fois sans
nuages en 120 jours, ou un bassin de moins de 100 pixels. Sa raison les réunissait et ne gardait aucune valeur. Il garde
désormais la cause et les valeurs mesurées (`mask_shortfall` : part de l'emprise inconnue, médiane des vues claires par
pixel, taille du bassin, seuils), dans sa réponse, dans le cache d'absence (gardé un jour) et dans la vue des ports. La
raison publiée les dit, sous la forme « moins de 8 vues claires sur N % de l'emprise en 120 jours (20 % au plus ;
médiane : M vues claires par pixel) » ou « bassin trop petit : P pixels d'eau (100 au moins) ». Une absence mise en cache avant ce
changement le dit (« cause non relevée »). Aucune règle ne change : les mêmes images donnent les mêmes masques et les
mêmes absences ; aucune entrée du Trade-Bot ne change. La méthodologie (§ 1.9) nomme les deux causes ; elle ne citait
que la première.

**Preuves** : `test_port_mask_shortfall.py`, 6 tests ; les 6 échouent sur le code d'avant (fonction absente, raison à
deux causes, aucune valeur gardée). Un test ancien vérifiait que `fetch_water_masks` rend `None` sans masque ; il rend
maintenant la cause et les valeurs, et le test vérifie la cause (`clear_views`, toute l'emprise inconnue).

**Non vérifié** : les valeurs réelles des trois ports. Leurs absences en cache datent du balayage du 11/12 à 05:33 UTC,
sans diagnostic ; le premier essai après le déploiement (le lendemain au plus tard, l'absence étant gardée un jour) dira
la cause :

```bash
curl -s "https://geopolanalytics.fr/economic/api/macro/quant/ports/overview" | python3 -c "import sys,json; [print(c, p.get('reason'), p.get('mask_shortfall')) for c,p in sorted(json.load(sys.stdin)['ports'].items()) if p.get('error') == 'no_water_mask']"
```

---

## Annexe A — Plages de zoom proposées (à valider)

`zoom_min` : niveau le plus large exploitable, où la sélection démarre. `natif` : dernier niveau servi par la source
(jeu de tuiles GIBS déclaré dans les capacités) ; au-delà, image agrandie avec bandeau.

| Couche | Résolution | min actuel | **min proposé** | max actuel | **natif proposé** |
|---|---|---|---|---|---|
| VIIRS / MODIS Aqua couleur naturelle, fausses couleurs | 250–375 m | 3 | 3 | 9 | 9 |
| NDVI 16 jours | 250 m | 3 | 3 | 9 | 9 |
| Neige, température de surface | 0,5–1 km | 3 | 3 | 7–8 | 7–8 |
| Bande jour/nuit (NOAA-20) | 750 m | 3 | 3 | 7 | 7 |
| Black Marble (2012, 2016) | 500 m | 3 | 2 | 8 | 8 |
| SST MUR, aérosols, vapeur d'eau, glace de mer | 1–12 km | 3 | 2 | 6–7 | 6–7 |
| Inondations VIIRS, 3 jours (S21) | jeu Level9 | — | 4 → **3** | — | 9 |
| OPERA DIST-ALERT (S21) | 30 m | — | 8 → **5** | — | 12 |
| HLS Sentinel-2, HLS Landsat (S21) | 30 m | — | 8 → **6** | — | 12 |
| IMERG, SO₂ OMPS, GPW 2020 (S21) | 1–25 km | — | **2** | — | 6–7 |
| FIRMS | points | aucun | 3 (grille en dessous de 6) | — | — |
| GEBCO | ~450 m | aucun | 2 | aucun (18 par défaut) | 8 |
| s2cloudless (millésimes) | 10 m | 5 | 5 | 15 | 15 |
| Google, ESRI imagerie | < 1 m | 5 | 5 | 20 / 19 | 20 / 19 |
| Copernicus Sentinel-2 (10 m ; SWIR 20 m) | 10–20 m | 10 | 10 | 18 | **14** (13 pour SWIR) |
| Fonds de carte | — | 0 | 0 | 17–19 | inchangé |

Le maximum d'affichage de la carte devient 18 pour toutes les couches.

Appliquées par S2 le 08/12/2026, avec les écarts du § 10.2 (FIRMS au zoom 5, WorldCover, indice d'humidité Copernicus,
fonds, couches EOS). S5 ajoute les couches de remplacement (§ 13.1) avec la même règle : bande I5 au
niveau 9, GOES au niveau 7 et Himawari au niveau 6 (départ au zoom 2), NDVI NOAA-20 au niveau 8, glace de mer GHRSST
au niveau 7. S8 ajoute les points chauds EUMETView : SLSTR au zoom 3 (points sur un canevas), MTG au zoom 5
(§ 16.1). S21 ajoute les couches de 3.5 (§ 29.2, écarts aux propositions) : inondations au zoom 3 comme les autres
couches VIIRS, alertes OPERA au zoom 5 et imagerie HLS au zoom 6, essayées ; IMERG, SO₂ et GPW au zoom 2. Les valeurs
servies sont celles de `services/layer_catalog.py`, contrôlées par `tests/test_layer_catalog_zoom.py`.

---

## Sources

- NASA, fin des observations de Terra le 01/12/2026 : [terra.nasa.gov](https://terra.nasa.gov/2026),
  [The Watchers](https://watchers.news/epicenter/nasa-terra-satellite-end-science-observations-december-1-2026/)
- NASA Earthdata, fin de Suomi NPP dans FIRMS le 02/11/2026 et remplacement par NOAA-20 et NOAA-21 :
  [Transitioning from Suomi NPP VIIRS & OMPS](https://www.earthdata.nasa.gov/news/blog/transitioning-from-suomi-npp-viirs-omps-what-firms-users-need-know),
  [FIRMS, What's new](https://firms.modaps.eosdis.nasa.gov/content/notifications/firms/news.html)
- NASA Earthdata, LANCE : passage des flux Suomi NPP (VNP) aux flux NOAA-20 (VJ1) et NOAA-21 (VJ2), page identifiée
  par l'auteur le 09/12/2026 (Q1b) :
  [Transitioning from Suomi NPP to NOAA-20 & NOAA-21: What LANCE Users Need to Know](https://www.earthdata.nasa.gov/news/blog/transitioning-from-suomi-npp-noaa-20-noaa-21-what-lance-users-need-know),
  [VIIRS Data Transition Resources](https://www.earthdata.nasa.gov/data/instruments/viirs/transition-resources)
- Copernicus Data Space, quotas Sentinel Hub : [documentation CDSE](https://documentation.dataspace.copernicus.eu/Quotas.html),
  [unités de traitement](https://documentation.dataspace.copernicus.eu/APIs/SentinelHub/Overview/ProcessingUnit.html)
- EOX, Sentinel-2 cloudless et conditions d'usage : [eox.at](https://eox.at/2025/03/sentinel-2-cloudless-2024/),
  [cloudless.eox.at](https://cloudless.eox.at/documentation/usage)
- NASA, lumières nocturnes et coupures de courant : [Earthdata, nighttime lights](https://www.earthdata.nasa.gov/topics/human-dimensions/nighttime-lights),
  [Black Marble](https://viirsland.gsfc.nasa.gov/Products/NASA/BlackMarble.html)
- Capacités NASA GIBS : `https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/1.0.0/WMTSCapabilities.xml` (lues le
  07/12/2026)
