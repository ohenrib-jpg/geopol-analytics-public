# Module /map — audit, relevé des corrections et feuille de route

*Octobre 2026 · page https://geopolanalytics.fr/map · gabarit `templates/geopol_data_map.html` · rendu 2D `static/js/geopol_map.js` · rendu 3D `static/js/globe3d.js` · satellite `static/js/satellite_intelligence.js` · API `Flask/modules/geopolitical/`, `Flask/modules/satellite/`, `Flask/modules/osome/`*

Ce document suit les étapes de la séance : **1. audit** (parties 0 à 3, 5, 6), **2. champs d'optimisation** et **3. feuille de route** (parties 2 à 4, décisions du 6 octobre en 4.1), **4. implémentation des lots 1 et 2** (partie 7), **5. commit, déploiement, vérification visuelle** (7.4 et 7.5), puis **6. le chantier « profils de compte et alertes »** demandé le 6 octobre au soir, avant le lot 3 (partie 8), puis **7. le lot 3** (science, performance, qualité : partie 9), enfin **8. le chantier alertes harmonisées et page de compte** : audit et plan (partie 10), lot 4a mis en œuvre (partie 11), lots 4b et 4c : la page de compte (partie 12), lots 5a et 5b : consentement aux cookies et texte d'inscription (partie 13), lot 4d : sécurité du compte (partie 14). Les parties 0 à 6 sont l'audit tel qu'il a été rendu, corrigé là où la mise en œuvre a montré qu'il se trompait (marqué **Rectificatif**) ; la partie 7 dit ce qui a été fait. Les captures sont dans `SNAPSHOOTS/audit-carte-2026-10/` (`avant_*`, `apres_*`).

**Méthode.** Lecture intégrale du gabarit (1 269 lignes), de `geopol_map.js` (2 453), `globe3d.js` (890) et `satellite_intelligence.js` (280), puis des routes et tâches Celery qui alimentent chaque couche ; recoupement avec les API publiques de production **en lecture seule** (aucune écriture) ; rejeu des vrais analyseurs `globe3d.js` sur les vraies réponses de production (Node) ; banc d'essai Chromium (vrai gabarit, vrais JS du dépôt, API relayées depuis la production) avec mesures de géométrie et captures. Chaque constat est marqué **mesuré** (observé), **code** (confirmé à la lecture) ou **hypothèse** (à vérifier sur le serveur : partie 5).

---

## 0. En bref

| Symptôme signalé | Cause | Statut |
|---|---|---|
| **Anomalies marché** : couche vide en 2D comme en 3D | **Deux défauts cumulés** dans la tâche Celery qui alimente la couche (et dans la route, en code mort). (1) Elle construit `PriceVolatilityIndicator()` **sans client yFinance**, or la branche « prix réels » exige ce client. (2) Elle lit les catalogues de matières sous de **mauvais noms** (`CRITICAL_MINERALS`, `RARE_EARTHS`, `SEMICONDUCTORS` ; les vrais sont `…_CATALOG`) avec `getattr(mod, var, {})` : jamais d'erreur, jamais un proxy boursier. **Rectificatif** : l'audit initial n'avait vu que le défaut (1) ; le défaut (2) est apparu avec les commandes pré-déploiement (72 avertissements / 4 passages = 18 par passage, alors que 27 matériaux sont au catalogue : seuls les 18 du mapping pays étaient suivis, sans ticker). Les matériaux retombent sur l'estimation par défaut, sans z-score, et sont tous ignorés : un GeoJSON **vide** est calculé puis gardé 2 h dans Redis. Ce n'est pas un chantier « non branché », c'est un **branchement incomplet** : tout le reste de la chaîne (catalogue, pays, coordonnées, route, planification, rendu 2D et 3D) est en place et correct | **Mesuré** en production (`features: []`, horodatage récent) + **code** |
| **OSoME 2D** : fonctionnement partiel | Le placement ne connaît que 4 plateformes sur les 8 présentes : **mastodon, telegram, weibo, vkontakte, thinktank (971 nœuds sur 1 545, soit 63 %) sont empilés sur Londres sous l'étiquette « Autres »**, étiquettes superposées. La coloration « viral » ne peut jamais s'appliquer (les nœuds n'ont pas de viralité), le curseur « Degré min » ne filtre rien | **Mesuré** (banc d'essai, données de production) |
| OSoME rangé dans « Env. » | Placement dans l'onglet *tab-env* (sans lien avec le sujet) ; le commutateur 3D des flux est dans le même onglet | **Code** : à déplacer dans « Géo » |
| **3D** : flux OSoME en arcs absents | La route renvoie `flows.platform_flows`, le globe lit `flows.cross_flows` (clé qui n'existe que dans le repli base de données). Et même corrigé, **71 % du volume de flux serait perdu** : `mastodon` et `thinktank` n'ont pas de coordonnées 3D ; 3 arcs sur 11 sont de longueur < 1° (plateformes colocalisées à San Francisco, invisibles) | **Mesuré** (rejeu sur la réponse de production) |
| **3D** : feux FIRMS absents | La clé API est bien configurée, la route renvoie 36 344 détections, mais dans `data` (un objet GeoJSON) alors que l'analyseur ne sait lire `data` que comme **tableau** : 0 point affiché | **Mesuré** (36 344 → 0) |
| **3D** : anomalies marché absentes | Même cause que la 2D (couche vide côté serveur) | **Mesuré** |
| **3D** (non signalé) : couches cochées en 2D absentes du globe | À la bascule, le globe n'applique pas l'état des cases cochées : « Conflits armés » et « Anomalies » cochés, globe vide | **Mesuré** (capture) |
| Boutons de réglage en bas d'écran masqués par le ticker | `.container` (position fixe) forme son propre empilement : la barre de fenêtre temporelle (z-index 1000, mais *à l'intérieur*) passe sous le ticker (z-index 200, à la racine). Les puces 6h / 24h / 7j / 30j ne dépassent que de quelques pixels | **Mesuré** (`elementFromPoint` sur les puces → `ticker-content`) |
| (non signalé) En-tête sur 2 lignes à ≤ 1440 px | Le panneau et la carte codent `44px` en dur, l'en-tête EMMA passe à **64-68 px** à 1440 / 1366 / 1280 px : le titre « COUCHES » et la barre d'état des sources sont rognés | **Mesuré** (OK à ≥ 1600 px) |
| (non signalé) Bouton « Alertes » masqué | Le bouton OMEGA Chat (`#gpa-fab`) se pose exactement dessus | **Mesuré** |
| (non signalé) Injection HTML dans les popups et le modal d'alertes | Textes de sources externes (USGS, GDELT, ACLED, RSS) et noms d'alertes insérés sans échappement ; `href` non filtrés | **Code** : voir C19, C20 |

**Captures « avant » (banc d'essai, données de production en lecture seule).**

| | |
|---|---|
| ![Bas d'écran à 1600 px : puces 6h / 24h / 7j / 30j masquées par le ticker, bouton Alertes sous le bouton OMEGA Chat](../../../SNAPSHOOTS/audit-carte-2026-10/avant_bas_ecran_timeline_masquee.jpg) | ![OSoME 2D : mastodon, telegram, weibo, vkontakte empilés sur Londres sous « Autres »](../../../SNAPSHOOTS/audit-carte-2026-10/avant_osome_2d_autres_londres.jpg) |
| ![En-tête sur deux lignes à 1440 px : titre du panneau des couches rogné](../../../SNAPSHOOTS/audit-carte-2026-10/avant_entete_deux_lignes_1440.jpg) | ![Globe 3D : Conflits armés et Anomalies marché cochés, globe vide](../../../SNAPSHOOTS/audit-carte-2026-10/avant_globe3d_couches_cochees_absentes.jpg) |

---

## 1. Audit

### 1.1 Anomalies marché (2D + 3D)

La chaîne est complète : `PriceVolatilityIndicator.analyze_material` calcule un z-score (fenêtre de 20 jours) à partir de prix yFinance, `COUNTRY_TO_MATERIALS` associe 18 matériaux à 23 pays (**Rectificatif** : la tâche suit l'union de ce mapping et des trois catalogues, soit **27 matériaux** dont 23 avec proxy boursier ; 9 n'ont aucun pays et ne peuvent donc rien produire sur la carte, 4 n'ont aucun proxy), tous ces pays ont des coordonnées dans `geo_coding.COUNTRY_COORDS`, la tâche `fetch_market_anomalies_snapshot` est planifiée toutes les 2 h (`celery_app.py`, `map-market-anomalies`), la route lit Redis, le front 2D et le globe 3D savent dessiner la réponse.

**Ce qui casse (mesuré + code).**
- **Défaut (2), découvert après la première livraison du correctif** : la tâche faisait `getattr(importlib.import_module('Flask.fluxStrategiques.materials.critical_minerals'), 'CRITICAL_MINERALS', {})` (idem `RARE_EARTHS`, `SEMICONDUCTORS`) ; les variables s'appellent `CRITICAL_MINERALS_CATALOG`, `RARE_EARTHS_CATALOG`, `SEMICONDUCTORS_CATALOG`. Le repli `{}` masquait l'erreur : `material_tickers` restait vide, `tracked` se réduisait aux 18 matériaux du mapping pays, chacun appelé avec `ticker_symbols=None`. Mesuré en production : **72 avertissements en 6 h pour 4 passages = 18 par passage**. Même avec un client yFinance, la couche serait restée vide.
- `scheduled_tasks.py:617` : `PriceVolatilityIndicator()` sans argument. Dans `price_volatility.py`, la lecture des prix n'a lieu que si `self.yf_client` existe (`elif ticker_symbols and self.yf_client:`, ligne 269) ; sinon on tombe au dernier `else` (ligne 328), qui renvoie une estimation par défaut **sans** `z_score_anomaly`. La tâche fait alors `continue` pour chacun des 18 matériaux. Le journal le dit à chaque passage, pour chacun des **27** matériaux : *« Pas de donnees prix ni volatilite catalogue pour … »* (voir partie 5).
- Tous les autres appelants du dépôt passent bien un client (`risk_aggregator.py:214`, `calculators.py:113`). Les tâches voisines de `scheduled_tasks.py` créent `YFinanceConnector()` ou lisent `app.config['yfinance_connector']` : le motif existe déjà.
- Production : `GET /api/signals/market-anomalies/geojson` renvoie `{"features":[],"metadata":{"anomalies":0,"countries_affected":0,"timestamp":"2026-10-06T14:45:41"}}` : la tâche **tourne** (horodatage du jour) et produit du vide.
- Le vide est écrit dans Redis pour 7 200 s et le panneau affiche « Anomalies : 0 · Pays : 0 » : rien ne distingue « aucune anomalie » de « aucune donnée ».
- `signals_routes.py:433-554` : 120 lignes de code mort après un `return`, qui dupliquent la tâche (et reproduisent le même défaut).

**Le fond scientifique (code).** Même réparée, la couche mérite une relecture :
- Le « prix du matériau » est celui d'**un proxy boursier** : action minière ou ETF (`MP`, `LYC.AX`, `PICK`, `FCX`, `NVDA`, `TSM`, `WOLF`, `FSLR`…). `PICK` sert à 5 matériaux, `MP` à 5, `LYC.AX` à 3, `REMX` à 3 : les signaux sont **corrélés par construction**. `get_yfinance_prices` retient « le ticker qui a le plus de points », pas le plus représentatif. `GERMANIUM` et `MANGANESE` n'ont aucun proxy et disparaissent en silence.
- Le z-score compare le prix du jour à la moyenne des 20 jours précédents, **sur les niveaux** : une action qui tend (hausse continue) est signalée en permanence ; la méthode standard travaille sur les rendements.
- Seuils incohérents : `is_anomaly` vaut `|z| > 2`, mais la tâche retient `|z| ≥ 1,2`, avec un repli « top 5 des mouvements » en orange.
- Attribution géographique : une anomalie de proxy est posée **sur chaque pays producteur** (décalage de −0,5°), ce qui se lit comme un événement dans ces pays, alors que c'est une **exposition** : le message de la carte doit le dire.

### 1.2 OSoME en 2D

Mesuré sur la réponse de production (`POST /api/osome/network`, 7 jours) : **1 545 nœuds, 941 liens** ; par plateforme : bluesky 552, mastodon 545, weibo 170, vkontakte 130, telegram 124, youtube 13, hackernews 9, thinktank 2.

- **Placement (C4).** `_OSOME_PLATFORM_POS` (`geopol_map.js:1596`) ne connaît que reddit, bluesky, hackernews, youtube, rss et `unknown`. Mastodon, weibo, vkontakte, telegram et thinktank prennent la position et l'étiquette « Autres » (Londres) : **971 nœuds sur 1 545** s'y superposent, avec cinq étiquettes « Autres (n) » l'une sur l'autre (voir capture `avant_osome_2d_autres_londres.jpg`). Les liens mastodon↔bluesky forment alors un faisceau orange unique et illisible.
- **Viralité et degré (C5).** Les nœuds renvoyés par l'analyseur n'ont **pas** de champ `virality` (il est sur les liens) : 0 nœud sur 1 545 en porte un, donc la couleur « haute viralité » ne s'applique jamais. La taille lit `out_degree || degree` alors que la route fournit `degree = entrant + sortant`.
- **Filtre de degré (C6).** `updateOSoMEDegreeFilter` relit la valeur du curseur, ne la transmet à rien et redessine : « Degré min : 3 » ne filtre pas ; `osome-filtered-info` n'est jamais rempli ; le compteur affiche tout le réseau.
- **Repli mort (C7).** `_buildNetworkFromCrossPlatform` lit `cpData.platforms`, qui n'existe pas (la route renvoie `flows`) : si le POST échoue, le repli ne produit rien.
- **Rangement (C8).** Couche et commutateur 3D des flux sont dans l'onglet *Env.* (`tab-env`), sans lien avec les séismes, la foudre ou le climat.
- **Lecture scientifique (A5).** Les positions sont **symboliques** (siège des plateformes), jamais la localisation des comptes ; rien dans l'interface ne le dit. La carte n'utilise pas non plus le niveau de confiance des liens introduit au lot 3 de l'audit OSoME (85 % des liens affichés étaient de faible confiance) alors que la page `/osome` le fait.

### 1.3 Globe 3D

- **Synchronisation à la bascule (C9, mesuré).** `_show3D()` crée le globe puis `loadAll()` : tous les `visible` restent à `false`. Les cases déjà cochées en 2D s'affichent cochées mais le globe est vide (capture `avant_globe3d_couches_cochees_absentes.jpg` : « Conflits armés » coché, 10 événements chargés, rien sur le globe).
- **FIRMS (C10, mesuré).** `GET /satellite/api/firms/active?bbox=-180,-60,180,70&days=1` : **36 344 détections, 7,7 Mo, 11 s**. Deux défauts cumulés : (1) forme de réponse (cf. partie 0) ; (2) **volume** : même corrigé, charger 36 344 points et 7,7 Mo à chaque bascule est trop lourd. Autres écarts : la luminosité VIIRS plafonne à 367 K (min 208, max 367) donc le seuil « rouge > 400 » ne s'applique jamais (2D comme 3D) ; la puissance radiative (`frp`) serait le bon critère (629 détections > 50 MW) ; l'heure d'acquisition perd son zéro initial (`'33'` pour 00:33) ; la confiance VIIRS est une lettre (`l`, `n`, `h`) : 4 200 détections « faibles ».
- **Flux OSoME (C11, mesuré).** Voir partie 0. De plus : les couleurs des arcs tournent selon l'indice du flux (pas selon la plateforme), l'étiquette de survol n'est jamais affichée (les arcs n'ont pas de gestionnaire), et les données ne sont chargées qu'une fois à l'initialisation (le commutateur ne fait que montrer/cacher). Plateformes réellement présentes dans les flux : bluesky, hackernews, mastodon, telegram, thinktank, vkontakte, youtube.
- **Météo sans commande (C12, code).** La couche `weather` du globe (42 stations) n'a aucun commutateur : `toggle-climate` est réservé à la 2D (`data-map-mode="2d"`).
- **Volumes (C13, code + hypothèse).** Foudre : **33 542 points** chargés par `loadAll`, 500 navires et 191 avions rendus en éléments HTML. Le rendu logiciel du banc ne permet pas de mesurer la fluidité : à mesurer sur une machine réelle (partie 5).
- **Incohérences 2D/3D (C14).** Le trafic aérien 3D demande `bbox=europe` alors que la 2D demande l'échantillon mondial. **Rectificatif, mesuré en production à la mise en œuvre** : les deux URL renvoient exactement la même réponse (190 appareils notables sur 12 708, source cache), le serveur ignore le paramètre : aucune différence visible, simple incohérence d'URL. La fenêtre temporelle du bas, elle, n'est bien pas transmise au globe (URL fixes `days=7`).
- **Panneau pays (C15, mesuré).** Le panneau de droite « Cliquez sur un pays » est ouvert par défaut, inutilisable en 3D (aucun clic pays), occupe 360 px (25 % à 1440 px) et recouvre la droite de la barre de fenêtre temporelle.

### 1.4 Mise en page

- **Barre de fenêtre temporelle masquée (C16, mesuré).** Boutons à 828-849 px de haut, ticker à 833-860 px : `elementFromPoint` sur la puce « 6h » **et** sur « 30j » renvoie `ticker-content` (capture `avant_bas_ecran_timeline_masquee.jpg`). Cause : `.container` est `position: fixed` (donc un contexte d'empilement) ; le z-index 1000 de la barre ne vaut qu'à l'intérieur, face au ticker (z-index 200, hors du contexte). *J'interprète « les boutons de paramétrage des couches par paquet » comme ces puces 6h / 24h / 7j / 30j, qui règlent d'un coup toutes les couches temporelles ; l'ancien bouton « Profils » est retiré du gabarit (« non implémenté »). Dis-moi si tu pensais à autre chose.*
- **En-tête (C17, mesuré).** `#emma-header` est `flex-wrap: wrap` avec `min-height: 44px` : à 1440, 1366 et 1280 px il passe à 64, 64 et 68 px (44 px à 1600 et 1920). La carte fixe `--header-height: 44px` et `top: 44px` : le titre « COUCHES » est masqué (`elementFromPoint` → l'en-tête), la barre d'état des sources (`top: 48px`) et le bouton de panneau de droite sont rognés (capture `avant_entete_deux_lignes_1440.jpg`).
- **Bouton OMEGA Chat sur « Alertes » (C18, mesuré).** Les deux sont fixés en bas à droite ; l'élément au centre du bouton « Alertes » est `gpa-fab-icon`.

### 1.5 Sécurité, robustesse, dette

- **Injection HTML dans les popups (C19, code).** Insérés tels quels : `p.place` (USGS, `geopol_map.js:1382`), `p.url` dans des `href` (1386, 2020 : le schéma `javascript:` n'est pas filtré), `p.country` (2126), `a.source` (2267), et les info-bulles `bindTooltip` (2024, 2130, 2204), que Leaflet interprète comme du HTML. Les sources sont externes (USGS, GDELT, ACLED, flux RSS). `showError` insère aussi `name` sans échappement.
- **Alertes de la carte (C20). Rectificatif, constaté à la mise en œuvre.** Ce que l'audit avait pris pour un bouton ouvert à l'écriture est en fait du **code mort masqué**. Le bouton « Alertes » de la carte appelle `openAlertsModal()` ; or `templates/base_emma.html` définit une fonction du même nom (pour sa modale « MES ALERTES », alertes par compte via `/auth/alerts`) dans un script chargé **après** celui de la carte, et c'est elle qui répond : le bouton ouvre la modale de la plateforme, jamais celle de la carte (`#alertsModal`, mesuré dans Chromium : `alerts-modal` s'affiche, `alertsModal` reste fermée). La modale de la carte était donc inaccessible, et ses routes (`/api/geopol/alerts`) n'ont plus d'interface : la création y échoue de toute façon (code : la route passe un dictionnaire à `create_alert(title, description, severity, location, source)`, la liste renvoie `title` / `alert_id` alors que le modal lisait `name` / `id`). Reste à noter côté plateforme : la modale « MES ALERTES » insérait mots-clés et zones saisis par l'utilisateur sans échappement (corrigé en 7.1).
- **États des commutateurs et sources (C21, code).** `_setToggleStatus` ne gère que `on` / `err` : les états `loading` et `warn` posés par le code n'ont aucun rendu. `_propagateTimeline` ne couvre que les patterns, OSoME et conflits : « Couverture RSS » (qui lit pourtant `globalTimelineHours`) et « Tensions locales » (curseur propre) ne suivent pas la barre du bas. `_redrawNarratives` redessine tout à chaque `moveend` alors que la géométrie ne dépend pas de la vue. La pastille `src-wind` n'existe pas.
- **Code mort et doublons (C22, code).** ~200 lignes de nuages (`_startCloudSat`, `_renderCloudCanvas`…, retirés de l'interface), alias historiques, 120 lignes derrière un `return` ; et `Flask/geopol_data/` (routes carte, alertes, séismes, profils) **non enregistré** : seuls `overlay_manager`, `constants` et `connectors/world_bank` y sont encore importés. `/map` est bien servi par `modules/main` (la route de `cartographie` et celle de `geopol_data` sont des doublons inertes).
- **Contrôles statiques (mesuré, sans défaut).** Tous les identifiants DOM référencés par le JS existent (sauf `src-wind`), tous les gestionnaires `onclick` / `onchange` du gabarit ont une fonction, les clés i18n du gabarit existent dans les 5 langues. En revanche les **popups, le panneau pays et les messages du JS sont en français en dur** (Économie, Victimes, Chargement…) : la carte n'est donc traduite qu'à moitié.
- **Accessibilité (code).** Les onglets du panneau sont des `<div onclick>` sans rôle ni clavier ; plusieurs légendes ne reposent que sur la couleur.
- **Profils de couches (C23). Rectificatif, signalé par toi : « il y a aussi un bouton de sélection automatique des couches par lot ».** La fonction existe bien (`static/js/config_manager.js` + API `/api/geopol/profiles`, blueprint de `modules/core/config_routes.py` ; celui de `geopolitical/routes.py` est un doublon mort), mais **son bouton n'existe plus dans le gabarit** (commentaire « bouton profils retiré (non implémenté) ») et elle ne s'applique plus qu'à l'ancien jeu de couches : les trois profils de production (`default`, `analyst`, `meteo`) ne parlent que de 4 couches (`geopolitical_entities`, `earthquakes`, `sdr_receivers`, `weather`) ; « analyst : toutes les couches activées » n'en active que 4 ; la météo pointait vers `toggle-meteo`, une case qui n'existe pas (`toggle-climate`). Il n'y avait donc plus de bouton ni de lots exploitables.
- **Autres constats de mise en œuvre.** `volatility_annual` (indicateur de volatilité) n'est **pas annualisée** (facteur √(252/252) = 1) : c'est l'écart-type des rendements journaliers en %, et le popup l'affichait multiplié par 100 (axe A2). `Flask/templates/geopol_data_map.html` est un doublon mort (il étend `base_fullscreen.html`, qui n'existe plus) : le gabarit servi est `templates/geopol_data_map.html` (`Flask/init/core.py`).
- **Tests.** Aucun test pour la carte. Le dépôt a pourtant une base de test Node (`static/js/tests/osome_constellation.test.js`) et pytest par module : on peut s'y greffer.

---

## 2. Relevé des corrections proposées

| # | Constat | Correctif proposé | Fichiers | Risque |
|---|---|---|---|---|
| C1 | Anomalies : indicateur sans client yFinance | Passer `app.config['yfinance_connector']` (repli `YFinanceConnector()`) ; ne **pas** écrire en Redis un résultat vide dû à l'absence de données (distinguer `ok` / `no_data`) ; un test avec faux client | `Flask/tasks/scheduled_tasks.py`, `Flask/modules/geopolitical/signals_routes.py` | Faible. À la mise en service : vider la clé Redis vide et lancer la tâche (procédure de déploiement, rédigée à la mise en œuvre) |
| C2 | « 0 anomalie » = « aucune donnée » | `metadata.status`, `materials_analyzed/failed` ; le panneau affiche « données en calcul / indisponibles / aucune anomalie » | idem + `geopol_map.js`, gabarit | Faible |
| C3 | Code mort derrière `return` | Suppression (la tâche reste la seule source) | `signals_routes.py` | Nul |
| C4 | OSoME 2D : 5 plateformes sur 8 empilées sur Londres | Table de placement complète (mastodon, telegram, weibo, vkontakte, thinktank, rss…) + **repli par plateforme inconnue** (étiquette = son vrai nom, jamais « Autres » pour une plateforme nommée) | `geopol_map.js` | Faible |
| C5 | Viralité des nœuds inexistante, degré mal lu | Viralité du nœud = max des liens entrants ; taille sur `degree` | `geopol_map.js` | Faible |
| C6 | « Degré min » sans effet | Filtre réel + compteur « n sur N » | `geopol_map.js`, gabarit | Faible |
| C7 | Repli `platforms` mort | Réécrire sur `flows.platform_flows` / `cross_flows`, ou le retirer | `geopol_map.js` | Nul |
| C8 | OSoME dans « Env. » | Déplacer couche + commutateur 3D des flux dans l'onglet « Géo » ; pastille de l'onglet à jour | gabarit, `_updateTabDots` | Nul |
| C9 | 3D : cases cochées non appliquées | À l'ouverture du globe : lire les cases, poser les `visible`, rafraîchir ; rafraîchir aussi au retour 2D | gabarit (script 2D/3D), `globe3d.js` | Faible |
| C10 | 3D FIRMS : forme de réponse, volume, luminosité | Lire `raw.data.features` ; couleur et taille par `frp` ; zéro-remplissage de l'heure ; **agrégation serveur** (grille + plafond, confiance minimale) servie depuis Redis (tâche Celery, comme les autres couches) | `globe3d.js`, `satellite_intelligence.js`, `routes_firms.py`, `firms_service.py`, tâche | Moyen (nouvelle tâche) |
| C11 | 3D flux OSoME : clé, coordonnées, arcs invisibles | Accepter `platform_flows` **et** `cross_flows` ; coordonnées pour toutes les plateformes (décisions partie 4) ; arcs colorés par plateforme d'origine, étiquette au survol ; rechargement à l'activation | `globe3d.js` | Faible |
| C12 | 3D météo sans commande | Commutateur « Météo (stations) » en mode 3D | gabarit | Nul |
| C13 | 3D volumes | Plafonner / échantillonner foudre (par âge), fusion des points (`pointsMerge`) ; HTML limité aux N plus récents | `globe3d.js` | Faible |
| C14 | 3D : bbox `europe`, fenêtre fixe | Mêmes paramètres qu'en 2D (monde, fenêtre du bas) | `globe3d.js`, `geopol_map.js` | Faible |
| C15 | Panneau pays en 3D | Masqué par défaut en 3D ; fermé au démarrage en 2D jusqu'au premier clic | gabarit, `geopol_map.js` | Nul |
| C16 | Barre de fenêtre temporelle sous le ticker | Variable `--ticker-height` (mesurée, fixée par `ticker-banner.js`) ; barre, boutons flottants, panneaux et hauteur de carte décalés d'autant | gabarit, `ticker-banner.js` | Faible |
| C17 | En-tête sur 2 lignes | `--header-height` mesuré par `ResizeObserver` sur `#emma-header` (carte, panneau, barre d'état, panneau de droite) | gabarit | Faible |
| C18 | OMEGA Chat sur « Alertes » | Empilement des boutons flottants (décalage vertical de « Alertes ») | gabarit | Nul |
| C19 | Injections popups / `href` / tooltips | `_escHtml` partout, filtre de schéma (`http`, `https`) pour les liens, `bindTooltip` en texte | `geopol_map.js` | Faible |
| C20 | Alertes de la carte | **Décision du 6 octobre : ouvertes, échappement seul.** Modale de la carte retirée (inaccessible, voir 1.5) ; échappement de la modale « MES ALERTES » de la plateforme | gabarit, `base_emma.html` | Faible |
| C21 | États et propagation | Rendre `loading` / `warn` ; propager la fenêtre à RSS et tensions locales ; supprimer le redessin inutile | `geopol_map.js`, gabarit | Faible |
| C22 | Code mort | Retirer les nuages, alias, route morte, résidus ; **ne pas** supprimer `Flask/geopol_data/` ni les doublons de blueprints sans ton accord | `geopol_map.js`, `signals_routes.py` | Faible |
| C23 | Lots de couches : le bouton « sélection automatique par usage » a disparu, les profils ne couvrent plus que 4 anciennes couches | Nouveau menu **Lots** dans l'en-tête du panneau (5 lots par usage, 2D et 3D), table unique éditable ; `toggle-meteo` → `toggle-climate` dans `config_manager.js` | `layer_batches.js` (nouveau), gabarit, `config_manager.js`, i18n | Faible |

---

## 3. Axes d'amélioration

| # | Axe | Contenu |
|---|---|---|
| A1 | **Santé des couches, visible** | Chaque couche affiche l'âge de ses données et son état réel (`ok` / `en calcul` / `vide` / `erreur`), à la place d'un point vert muet ; la barre « WB SKY METEO… » devient cliquable avec le détail |
| A2 | **Méthode des anomalies marché** | Z-score sur les **rendements** (ou sur le rendement à 20 jours comparé à la distribution d'un an), écart absolu médian pour la robustesse, un seul seuil documenté, agrégation par matériau et non par proxy, proxys listés dans le popup, vocabulaire « exposition des pays producteurs » ; les deux matériaux sans proxy signalés comme tels |
| A3 | **Une carte qui marche en 2D et en 3D à parité** | Même fenêtre temporelle, mêmes paramètres, mêmes cases ; liste des couches propres à un mode explicite (légende « 2D seule » / « 3D seule ») |
| A4 | **FIRMS, couche de référence** | Tâche Celery (30 min), grille de 0,25-0,5° avec compteur et puissance, filtre de confiance, légende par puissance (MW), date d'acquisition lisible ; même source pour la 2D et la 3D (aujourd'hui 2 chemins) |
| A5 | **Lecture scientifique d'OSoME sur carte** | Légende « placement symbolique des plateformes, pas de géolocalisation des comptes » ; filtre de confiance des liens (réutilise le seuil du lot 3 d'OSoME) ; compteur « n liens sur N » ; option d'affichage « constellation » sans métaphore géographique |
| A6 | **Mise en page robuste** | Variables de mise en page mesurées (en-tête, ticker) au lieu de constantes ; test de géométrie en Chromium à 1280, 1440, 1920 px |
| A7 | **Performance du globe** | Plafonds par couche, échantillonnage par âge/puissance, chargement différé des couches non cochées (aujourd'hui `loadAll` charge les 16 couches, dont 33 542 éclairs, dès l'ouverture) |
| A8 | **Traduction complète** | Popups, panneau pays et messages du JS passés par `i18n.js` (5 langues), comme le gabarit |
| A9 | **Accessibilité** | Onglets en `role="tablist"`, clavier, légendes avec forme en plus de la couleur, réduction des animations (`prefers-reduced-motion`) |
| A10 | **Tests** | pytest : tâche d'anomalies (faux client), forme des réponses ; Node : analyseurs `globe3d.js` sur de vraies réponses figées (FIRMS, flux OSoME, anomalies) ; script Chromium de géométrie (barre, ticker, boutons) |

---

## 4. Ordre proposé et choix à valider

**Lot 1 : réparer ce qui est cassé** (C1, C2, C3, C4, C5, C6, C7, C8, C9, C10 sans agrégation serveur, C11, C16, C17, C18). Rend vivantes les trois couches signalées, range OSoME dans « Géo », libère la barre du bas, corrige l'en-tête. Tests inclus. Risque faible.

**Lot 2 : robustesse et sécurité** (C12, C14, C15, C19, C20, C21, C22, A1 en version simple). Ferme les injections, aligne la 2D et la 3D, rend visibles les états des couches.

**Lot 3 : science, performance, qualité** (A2, A4 avec agrégation serveur, A5, A7, A8, A9, A10 complété). Plus long ; à planifier après les mesures du lot 1 sur le serveur.

Décisions à prendre avant l'implémentation :

1. **Périmètre** : lot 1 seul, lots 1 + 2, ou tout ? (Recommandation : lots 1 + 2 maintenant, le lot 3 après constat de l'effet du lot 1.)
2. **Les « boutons de paramétrage des couches par paquet »** : ce sont bien les puces 6h / 24h / 7j / 30j de la barre du bas ?
3. **Anomalies marché** : on **répare d'abord le branchement** (méthode inchangée, z-score sur les niveaux, seuil 1,2) pour que la couche vive, puis on change la méthode au lot 3 après avoir regardé les vraies valeurs ? Ou on change la méthode tout de suite ?
4. **Placement symbolique des plateformes** (2D et 3D) : une adresse par plateforme, à valider. Proposition : mastodon → Berlin (mastodon.social, association de droit allemand), telegram → Dubaï, vkontakte → Saint-Pétersbourg, weibo → Pékin, bluesky → New York, youtube → Mountain View, hackernews → San Francisco, reddit → San Francisco, thinktank → Washington (flux de think tanks), rss → Paris. Les colocalisations restantes (San Francisco) sont écartées de quelques degrés pour que les arcs restent visibles. D'accord, ou une autre logique (par exemple n'afficher que des étiquettes et pas de position) ?
5. **FIRMS** : lot 1 = lire correctement la réponse + plafonner côté navigateur ; lot 3 = agrégation serveur en tâche Celery. Ou tout de suite côté serveur (plus long, plus propre) ?
6. **Alertes de la carte** (C20) : réserver création et suppression aux comptes connectés, au superadmin, ou laisser ouvert avec échappement seul ?
7. **Panneau de droite** : fermé au démarrage jusqu'au premier clic sur un pays, et jamais affiché en 3D : d'accord ?
8. **Code mort** (C22) : retrait des ~200 lignes de nuages et de la route morte dans le lot 1 ou 2 ; et `Flask/geopol_data/` : laissé tel quel (je ne le touche pas sans accord) ?

### 4.1 Décisions du 6 octobre 2026

| Question | Décision |
|---|---|
| Périmètre | **Lots 1 + 2** maintenant ; le lot 3 après constat de l'effet du lot 1 |
| Boutons du bas | Les **puces 6h / 24h / 7j / 30j**, **et** « un bouton de sélection automatique des couches par lot suivant utilisation » (les profils : voir C23) |
| Anomalies marché | **Réparer le branchement d'abord** (méthode inchangée), revoir la méthode au lot 3 |
| Placement des plateformes | **Par blocs idéologiques / culturels dominants** : « il est difficile de géolocaliser des posts sociaux, il faut agir de façon empirique ; les sources sociales ont été choisies pour refléter naturellement les blocs de pensée dominants, quelles que soient les opinions politiques nationales : Weibo → Chine, VKontakte → Russie, Telegram → Eurasie / Moyen-Orient… » |
| Alertes de la carte | **Ouvertes, échappement seul** (« ne pas être inscrit ne tronque pas les données ; être inscrit rajoute des fonctions ») |
| Non tranché, recommandation appliquée | FIRMS : lecture correcte + plafond navigateur (agrégation serveur au lot 3) ; panneau pays fermé au départ et absent en 3D ; code mort : nuages, alias, route morte et résidus retirés, `Flask/geopol_data/` laissé tel quel |

---

## 5. À vérifier sur le serveur (hypothèses)

Chaque commande est prête à coller dans bash (voir `Flask/modules/main/AUDIT_DASHBOARD_2026-10.md`, partie 4.4, pour Python et `psql`).

**Anomalies marché : la cause se lit dans le journal** (C1). Le message est émis une fois par matériau et par passage (27 matériaux suivis, un passage toutes les 2 h) : sur 6 heures, un nombre proche de 81 confirme la cause (à lancer **avant** le déploiement du correctif) :

```bash
journalctl --since "6 hours ago" --no-pager | grep -c "Pas de donnees prix ni volatilite catalogue"
```

Le résultat de la tâche (nombre de points, nombre de matériaux) :

```bash
journalctl --since "1 day ago" --no-pager | grep -E "MAP:CELERY\] market_anomalies" | tail -5
```

La clé Redis actuelle (vide, durée de vie restante) :

```bash
redis-cli -n 0 TTL map:market_anomalies:geojson; redis-cli -n 0 GET map:market_anomalies:geojson | head -c 300
```

**FIRMS** (la clé et le mode, confirmés en production : `map_key_configured: true`, `mode: api`) :

```bash
curl -s 'http://127.0.0.1:5000/satellite/api/firms/health' | /var/www/geopol/.venv/bin/python3 -m json.tool
```

**Alertes de la carte : accès sans écriture** (C20). Supprimer une alerte qui n'existe pas ne change rien ; `401` ou `403` = protégé, `200` = ouvert :

```bash
curl -s -o /dev/null -w "%{http_code}\n" -X DELETE 'http://127.0.0.1:5000/api/geopol/alerts/999999'
```

**Fluidité du globe** (C13), sur ta machine réelle : ouvrir `/map`, bouton 3D, cocher « Foudre », observer la rotation ; relever la valeur de :

```bash
curl -s 'http://127.0.0.1:5000/api/lightning/geojson?max_age_minutes=180' | /var/www/geopol/.venv/bin/python3 -c "import json,sys; d=json.load(sys.stdin); print(len(d['geojson']['features']), 'éclairs')"
```

### 5.1 Résultats des commandes (6 octobre 2026, ~19 h, serveur de production, avant déploiement)

| Commande | Résultat | Lecture |
|---|---|---|
| Journal « Pas de donnees prix… » sur 6 h | **72** | 4 passages (13:11, 14:46, 16:45, 18:55) × **18** : la tâche ne suivait que les 18 matériaux du mapping pays, sans ticker (défaut 2) |
| Journal `market_anomalies` | `0 features, 0 matériaux anomalies` à chaque passage (10:45 → 18:55) | Cause confirmée : la tâche tourne et produit du vide |
| Clé Redis `map:market_anomalies:geojson` | TTL 6994 s ; `{"features": [], "metadata": {"anomalies": 0, …}}` sans `status` | Vide gardé 2 h, ancienne structure |
| `firms/health` | `map_key_configured: true`, `mode: api`, 1 entrée de cache (0,5 Mo) | Clé FIRMS en place |
| `DELETE /api/geopol/alerts/999999` | **200** | Route ouverte en écriture, comme prévu (code) ; aucune alerte à supprimer aujourd'hui (liste vide) |
| Éclairs `max_age_minutes=180` | **39 536** | Le globe ne les charge plus qu'à la demande ; à surveiller sur machine réelle (axe A7 : plafond par âge) |

---

## 6. Limites de l'audit

- Les mesures d'affichage viennent du rendu logiciel d'un banc d'essai (pas d'un GPU) : les positions en pixels sont exactes pour la mise en page, mais la **fluidité du globe** n'est pas mesurable (C13 reste une hypothèse).
- Le banc relaie les données de production en lecture seule ; le fond de carte local (`basemap.pmtiles`, non versionné) n'y est pas : les erreurs 404 correspondantes sont un artefact du banc, pas un défaut du site.
- Je n'ai eu accès ni au journal du serveur, ni à Redis, ni à la base : ce qui n'est pas marqué **mesuré** ou **code** reste une hypothèse (partie 5). Aucune écriture n'a été faite en production.
- L'estimation du recoupement « 71 % du volume de flux perdu » porte sur la fenêtre de 7 jours du moment de la mesure (515 propagations inter-plateformes) ; l'ordre de grandeur dépendra des jours.

---

## 7. Mise en œuvre des lots 1 et 2 (octobre 2026)

### 7.1 Ce qui est fait

**Lot 1 : réparer ce qui est cassé**

| # | Ce qui a changé | Fichiers |
|---|---|---|
| C1, C2 | La tâche passe un client yFinance (`app.config['yfinance_connector']`, repli `YFinanceConnector()`) **et lit les catalogues sous leurs vrais noms** (`load_material_tickers` : un nom faux ou une erreur d'import est journalisé, plus jamais avalé) ; le calcul est isolé dans un module pur ; il distingue `status: ok` (cours lus, éventuellement 0 anomalie), `no_data` (Yahoo injoignable) et, côté route, `warming`. Un résultat `no_data` **ne remplace pas** un bon instantané encore valide, sinon il est gardé 10 min (pas 2 h). Seuls les matériaux rattachés à un pays sont interrogés (7 requêtes Yahoo de moins par passage). Le panneau dit « en calcul » / « cours indisponibles » / « aucun proxy chargé » (`reason`) / « aucune anomalie (n matériaux analysés) » ; le popup nomme les proxys boursiers, la fenêtre de 20 j et rappelle que c'est une exposition du pays producteur, pas un événement local | `Flask/modules/geopolitical/market_anomalies.py` (nouveau), `Flask/tasks/scheduled_tasks.py`, `geopol_map.js`, gabarit |
| C3 | 122 lignes de code mort derrière le `return` de la route retirées | `signals_routes.py` |
| C4-C7 | Table de **blocs** partagée 2D / 3D (`osome_platform_blocs.js`) : 14 plateformes placées par bloc (Weibo → Pékin, VKontakte → Moscou, Telegram → Dubaï, Mastodon → Berlin, Bluesky → New York, YouTube → Los Angeles, Hacker News → San Francisco, Reddit → Chicago, think tanks → Washington, RSS → Paris…), une plateforme inconnue garde son nom et reste « non classée » en plein Atlantique. Une étiquette par bloc (nom, effectif), alternées au-dessus / en dessous quand deux blocs sont voisins. Viralité d'un nœud = celle du lien le plus viral qui l'atteint (anneau rouge dans les 10 % les plus forts, la viralité va jusqu'à ~400). Taille = degré. Arcs colorés par plateforme d'origine, épaisseur en log de la viralité. Repli mort retiré | `osome_platform_blocs.js` (nouveau), `geopol_map.js` |
| C6 | « Degré min » filtre réellement (défaut **1** : seuls 2 % des nœuds ont un degré ≥ 3) ; compteurs « n affichés (sur N nœuds · N liens) » | `geopol_map.js`, gabarit |
| C8 | OSoME (couche 2D, curseurs, légende, note) et flux 3D sont dans l'onglet **Géo** ; la pastille de l'onglet suit | gabarit, `geopol_map.js` |
| C9 | À la bascule en 3D, la visibilité de chaque couche du globe est lue sur les cases ; **seules les couches visibles sont chargées** (FIRMS = 7,7 Mo et foudre = 33 542 points ne se téléchargent plus à l'ouverture) ; une requête par couche à la fois ; les cases propres à un mode sont rétablies au retour | gabarit, `globe3d.js`, `geopol_map.js` |
| C10 | FIRMS lit `data.features` ; confiance « faible » écartée ; couleur et taille par puissance (FRP, MW) ; plafond de 8 000 feux (les plus puissants) avec « n sur N » affiché (le bloc de compteur n'apparaissait jamais) ; 2D en rendu canvas ; heure d'acquisition lisible | `globe3d.js`, `satellite_intelligence.js`, `geopol_map.js` |
| C11 | Flux 3D : lit `platform_flows` **et** `cross_flows`, tous les flux ont un arc (20 sur 20 ; 11 sur 20 auparavant, après correction de la clé), couleur de la plateforme d'origine, altitude selon la distance, sens retour plus haut, étiquette au survol, rechargement à l'activation | `globe3d.js` |
| C16-C18 | `--ticker-height` publiée par le ticker ; `--header-height` **mesurée** (en-tête sur 2 lignes à ≤ 1440 px) ; barre du bas, panneaux, hauteur de carte et barre d'état calés dessus ; « Alertes » à gauche du bouton OMEGA ; marge à droite de la barre du bas | gabarit, `ticker-banner.js` |
| C23 | Menu **Lots** dans l'en-tête du panneau : *Veille géopolitique*, *Sécurité & conflits*, *Environnement & risques naturels*, *Infrastructures & flux*, *Influence & réseaux sociaux*, *Aucune couche*. Un lot règle toutes les cases d'un coup, en 2D comme en 3D (OSoME → flux, météo → stations, feux → FIRMS 3D) ; l'imagerie lourde n'est dans aucun lot ; une modification manuelle désactive l'affichage du lot ; un lot actif est **ré-appliqué à la bascule 2D ↔ 3D** ; Échap ferme le menu. **Les lots se définissent dans une seule table** (`BATCHES`, en tête de `layer_batches.js`) | `layer_batches.js` (nouveau), gabarit, `config_manager.js`, i18n |

**Lot 2 : robustesse et sécurité**

| # | Ce qui a changé | Fichiers |
|---|---|---|
| C12 | Commutateur « Météo (stations) » pour le globe | gabarit |
| C14 | Trafic aérien 3D : même échantillon mondial que la 2D (plus de `bbox=europe`) ; la fenêtre du bas est transmise au globe (jours des couches conflits, tensions, RSS, patterns, flux) | `globe3d.js`, `geopol_map.js` |
| C15 | Panneau pays fermé au départ (un clic sur un pays l'ouvre), masqué en 3D | gabarit |
| C19 | Tous les textes de sources externes passent par `MapSafe` : échappement (guillemets compris), liens limités à `http(s)`, couleurs filtrées, HTML des popups SDR **nettoyé** (balises dangereuses, `on*`, `javascript:`, balise inconnue imbriquée) ; info-bulles échappées ; ancien `_escHtml` (sans guillemets, qui renvoyait `''` pour `0`) remplacé | `map_safe.js` (nouveau), `geopol_map.js`, `globe3d.js` |
| C20 | Décision « ouvertes, échappement seul » : modale de la carte (inaccessible) et ses fonctions homonymes retirées ; modale « MES ALERTES » de la plateforme : mots-clés, zones et libellés échappés | gabarit, `base_emma.html` |
| C21 | États `loading` (pastille qui pulse) et `warn` rendus, avec info-bulle ; la fenêtre du bas règle les curseurs de période de toutes les couches (RSS et tensions locales ne la suivaient pas) ; plus de redessin des patterns à chaque déplacement ; pastille `src-wind` inexistante remplacée | `geopol_map.js`, gabarit |
| C22 | ~240 lignes mortes retirées : nuages (satellite IR et canvas Open-Meteo), alias historiques, icône d'éclair SVG, variables inutilisées | `geopol_map.js` |

Chaînes i18n : 21 nouvelles clés `map.*` dans les 5 langues ; la version du dictionnaire (`?v=`) est relevée pour qu'elles soient servies.

### 7.2 Ce qui n'est pas fait, et pourquoi

- **Lot 3** (A2 méthode des anomalies, A4 agrégation FIRMS côté serveur, A5 filtre de confiance et affichage « constellation », A7 plafonds et fusion des points du globe, A8 traduction complète des popups et messages JS, A9 accessibilité des onglets, A10 complément de tests) : hors périmètre du lot 2. **Fait ensuite : partie 9.** C13 (foudre : 33 542 points) n'était alors plus chargée tant que la case n'était pas cochée, mais n'était pas plafonnée ; elle l'est depuis le lot 3 (9.1, A7).
- **Profils personnalisés** (sauvegarde sur le serveur, `config_manager.js`) : le menu Lots remplace les trois profils de production, qui ne couvraient que 4 anciennes couches ; la fenêtre de sauvegarde / import / export n'est pas rebranchée (elle écrirait dans un fichier partagé par tous les visiteurs). **Tranché le 6 octobre au soir : réservés aux comptes → fait, partie 8.**
- **Alertes de la carte** : les routes `/api/geopol/alerts` n'ont plus d'interface (la création y échoue : mauvaise signature). **Tranché : alertes réparées et unifiées → fait, partie 8.**
- **Doublons morts non touchés** : `Flask/geopol_data/*` (routes carte, alertes, séismes, profils), `Flask/templates/geopol_data_map.html`, `create_profiles_routes` (`geopolitical/routes.py`), `modules/cartographie/routes.py`.
- **Valeurs réelles des anomalies** : seule la production les montrera (le banc d'essai n'a pas accès à Yahoo).

### 7.3 Comportements qui changent

- **Anomalies marché** : la couche affiche enfin des valeurs. Si aucun matériau n'atteint |z| ≥ 1,2, elle montre les 5 plus forts mouvements en orange (sous le seuil, marqués comme tels) ; si Yahoo ne répond pas, un message le dit (au lieu de « 0 anomalie »). La volatilité du popup est en % journalier (elle s'affichait ×100).
- **OSoME 2D** : l'onglet change ; « Degré min » agit ; les nœuds sont rangés par bloc, plus sur Londres ; le compteur de liens affiche les liens réellement tracés (150 au plus), pas les 941 reçus.
- **3D** : les couches cochées en 2D apparaissent ; le trafic aérien est inchangé à l'écran (même réponse du serveur, URL alignée sur la 2D) ; FIRMS : 8 000 feux au plus, sans les détections de confiance faible.
- **Mini-globe du dashboard** (`dashboard_analyses.html`, même `globe3d.js`) : il charge les conflits avec `days=7&limit=300` comme la 2D (le serveur utilisait 200 par défaut) : jusqu'à 300 événements au lieu de 200. Rien d'autre n'y change (il ne charge que ses deux couches).
- **2D, feux** : mêmes règles (plafond, confiance, couleur par puissance).
- **Mise en page** : la carte est plus courte de 27 px (le ticker) ; le panneau pays démarre fermé ; « Alertes » est à gauche du bouton OMEGA.

### 7.4 Déploiement

Dans l'ordre. Chaque bloc se colle tel quel dans bash. Aucune migration, aucune variable d'environnement nouvelle.

1. Mise à jour du code :

```bash
cd /var/www/geopol && git pull
```

2. Redémarrer gunicorn **et les workers Celery** (le code de la tâche d'anomalies a changé ; noms : `systemctl list-units --type=service | grep -iE 'geopol|celery'`). Le beat n'a pas changé.

3. Calculer les anomalies tout de suite au lieu d'attendre 2 h (la clé Redis actuelle est vide, valable jusqu'à 2 h) et suivre le résultat :

```bash
curl -s 'http://127.0.0.1:5000/api/signals/market-anomalies/geojson?force_refresh=true' | head -c 200
sleep 90
journalctl --since "5 minutes ago" --no-pager | grep -E "MAP:CELERY\] market_anomalies|MARKET-ANOMALIES"
```

Attendu : `market_anomalies — N features, M matériaux en anomalie, K/18 matériaux analysés (status=ok)` (18 matériaux rattachés à des pays, dont 16 ont un proxy boursier : K vaut 16 au mieux). Avec `status=no_data`, la ligne porte `raison=` : `catalogue_vide` (aucun proxy chargé : chercher `catalogue … illisible` dans le journal) ou `cours_indisponibles` (le serveur n'atteint pas Yahoo). Avec `status=no_data`, le serveur n'atteint pas Yahoo : `journalctl --since "10 minutes ago" --no-pager | grep -i yfinance`.

4. Contrôler la réponse :

```bash
curl -s 'http://127.0.0.1:5000/api/signals/market-anomalies/geojson' | /var/www/geopol/.venv/bin/python3 -c "import json,sys; d=json.load(sys.stdin); m=d['metadata']; print(m.get('status'), len(d['features']), 'points,', m.get('materials_analyzed'), 'matériaux analysés')"
```

5. Les navigateurs rechargent seuls les scripts (versions `?v=20261006`, ticker `v=6`, dictionnaires `?v=20261006a`) ; un rechargement de la page suffit.

### 7.5 Vérification visuelle à faire sur geopolanalytics.fr/map

- **Écran de portable (≤ 1440 px)** : le titre « COUCHES » et le bouton **Lots** sont visibles ; les puces 6h / 24h / 7j / 30j sont entières, au-dessus du bandeau ; « Alertes » est à gauche du bouton hexagonal ; le panneau de droite est fermé.
- **Lots** : *Veille géopolitique* coche six couches (Alliances, Patterns, Conflits, Tensions locales, Couverture RSS, OSoME) ; *Aucune couche* les décoche toutes.
- **Géo → Réseaux OSoME** : un nuage par plateforme (Weibo en Chine, VKontakte en Russie, Telegram au Moyen-Orient, Mastodon en Europe…), légende, note « positions symboliques » ; « Degré min » 2 réduit à ~250 nœuds.
- **Signaux → Anomalies marché** : des points, la note « proxys boursiers… exposition des pays producteurs » ; un clic ouvre le popup (z-score, proxys, cours).
- **3D** : cocher « Conflits armés » en 2D puis passer en 3D : ils y sont. Satellite → « Feux actifs (FIRMS) » : « 8000 sur N » ; Géo → « Flux OSoME (arcs) » : des arcs ; Env → « Météo (stations) ».
- Console du navigateur : aucune erreur rouge (hors le fond de carte local).

### 7.6 Retour arrière

`git revert` du ou des commits de cette séance (aucun schéma modifié) ; la clé Redis `map:market_anomalies:geojson` se régénère toute seule. Le retour de la tâche d'anomalies à l'ancienne version rend la couche vide (le défaut d'origine).

### 7.7 Vérifications effectuées

- **pytest** (`Flask/modules/geopolitical/tests`) : 17 tests sur la couche des anomalies. Les 11 premiers injectaient eux-mêmes leurs proxys : **ils ne pouvaient pas voir le défaut (2)**. Les 6 suivants lisent les **vrais catalogues**, le vrai mapping pays, les vraies coordonnées et le vrai `PriceVolatilityIndicator` (seul Yahoo est simulé) : 18 matériaux suivis, 16 analysés, couche non vide ; les anciens noms de variables n'existent nulle part ; un nom faux est journalisé. Les garde-fous « la tâche passe un client » et « la tâche utilise `load_material_tickers` » **échouent sur l'ancien code**.
- **Node** (`node --test static/js/tests/*.test.js`) : 64 tests (31 existants + 33 nouveaux : analyseurs du globe sur les **vraies réponses de production** figées le 6 octobre, blocs de plateformes, chargement différé, fenêtre temporelle, utilitaires d'échappement, câblage gabarit ↔ scripts ↔ 5 dictionnaires).
- **Chromium** (vrai gabarit, vrais scripts, données de production en lecture seule) : 135 vérifications : mise en page à 1280, 1366, 1440, 1600 et 1920 px (60), OSoME 2D (19), globe 3D (13), lots (14), échappement (7), états des anomalies (10), feux 2D et fenêtre (5), popup SDR piégé (7). Elles reproduisent les défauts d'origine (« avant ») puis passent (« après »).
- **ESLint** (références indéfinies) sur les JS modifiés : aucune.
- **Attention** : la réponse « anomalies » des captures et de la vérification est produite par **le vrai code corrigé** (vrais catalogues, vrai mapping, vrai indicateur) sur des **cours simulés** (le banc n'accède pas à Yahoo) : la structure est exacte, les valeurs ne sont pas des mesures. Les captures de la première livraison avaient été produites avec une table de proxys reconstruite à part : c'est ce qui avait masqué le défaut (2). Captures : `SNAPSHOOTS/audit-carte-2026-10/apres_*.jpg`.

| Avant | Après |
|---|---|
| ![Bas d'écran : puces masquées par le ticker](../../../SNAPSHOOTS/audit-carte-2026-10/avant_bas_ecran_timeline_masquee.jpg) | ![Bas d'écran : puces entières, « Alertes » à gauche du bouton OMEGA](../../../SNAPSHOOTS/audit-carte-2026-10/apres_bas_ecran_timeline_visible.jpg) |
| ![En-tête sur deux lignes, titre rogné](../../../SNAPSHOOTS/audit-carte-2026-10/avant_entete_deux_lignes_1440.jpg) | ![Titre « Couches » et bouton Lots visibles](../../../SNAPSHOOTS/audit-carte-2026-10/apres_entete_deux_lignes_1440.jpg) |
| ![OSoME 2D : tout sur « Autres »](../../../SNAPSHOOTS/audit-carte-2026-10/avant_osome_2d_autres_londres.jpg) | ![OSoME 2D : un nuage par bloc de plateformes](../../../SNAPSHOOTS/audit-carte-2026-10/apres_osome_2d_blocs.jpg) |
| ![Globe 3D : couches cochées absentes](../../../SNAPSHOOTS/audit-carte-2026-10/avant_globe3d_couches_cochees_absentes.jpg) | ![Globe 3D : feux FIRMS, flux OSoME, météo](../../../SNAPSHOOTS/audit-carte-2026-10/apres_globe3d_feux_flux_osome_meteo.jpg) |

Autres captures « après » : `apres_menu_lots.jpg`, `apres_globe3d_couches_cochees_presentes.jpg`, `apres_anomalies_marche_2d_simulees.jpg` (cours simulés).

---

## 8. Chantier « profils de compte et alertes » (6-7 octobre 2026)

Demande du 6 octobre au soir, avant le lot 3 : *« pour les profils personnalisés, réservés aux comptes ; on va réparer les alertes — elles existent dans plusieurs modules, configurables par le module économique ou par l'interface de compte enregistré »*, puis cette remarque : *« les alertes configurables du module économique n'ont jamais déclenché, ni par affichage ni par e-mail : vérifier le pipeline, y compris l'envoi de courriel ; soit une mention précisant que cette inscription par e-mail ne vaut pas inscription au site, soit unifier : enlever la configuration par e-mail du module économique et tout reléguer aux utilisateurs enregistrés »*.

**Choix retenu : unifier** (la seconde option). Une alerte économique est désormais une **alerte de compte** ; l'e-mail se règle à **un seul endroit** (menu du compte → MES ALERTES → « Recevoir les alertes par email »), pour toutes les alertes du compte.

### 8.1 Pourquoi aucune alerte économique n'avait jamais déclenché

Le pipeline est : formulaire `/economic/alerts` → table `economic_alerts` → tâche Celery `check_economic_price_alerts` (toutes les 30 min, file `data`) → lecture des cours dans Redis → évaluation → table `triggered_economic_alerts` (affichage) → e-mail. **Six défauts cumulés**, tous confirmés **dans le code** ; le premier aussi **en production** :

| # | Défaut | Effet |
|---|---|---|
| 1 | Le formulaire acceptait une **condition vide** (champ caché : le navigateur ne le contrôle pas ; le serveur acceptait tout) | **Mesuré** : l'alerte « OR » de production (n° 7, or, seuil 4 551) a `condition: ""`. Elle ne peut rien évaluer, **jamais** |
| 2 | La tâche ne transmettait **pas le cours précédent** à l'évaluation ; et pour les indices elle lisait `previous_close` alors que le connecteur écrit `previous_price` | « Hausse % », « Baisse % », « Variation abs » (3 conditions sur 5) ne pouvaient **jamais** se déclencher |
| 3 | Le formulaire proposait **18 indicateurs, dont 10 que la tâche ne sait pas lire** (forex hors EUR, cryptos, macro : `eur_usd`, `usd_jpy`, `fed_rate`, `bitcoin`…) | Ignorés **en silence** (log `debug`) |
| 4 | **E-mail, voie 1** (`trigger_alert`) : lisait `EMAIL_FROM` / `EMAIL_SMTP_SERVER`, variables que **rien d'autre** dans le projet n'utilise (tout le reste lit `EMAIL_ADDRESS` / `EMAIL_HOST`), et envoyait à une adresse administrateur unique (`ALERT_EMAIL_TO`) | Jamais envoyé (« configuration manquante », en `warning`) |
| 5 | **E-mail, voie 2** (la tâche) : n'écrivait que si `alert.user_id` était renseigné — or aucune route ne le renseignait, **et** la route de modification le remettait à `NULL` | Jamais envoyé |
| 6 | **Affichage** : le nom de l'alerte déclenchée n'était pas renvoyé par l'API (« Alerte déclenchée » partout) et la liste insérait ce nom sans échappement ; l'onglet **Paramètres** n'avait **aucun gestionnaire** derrière « Tester email », l'adresse e-mail ou la fréquence (réglages factices) | Rien ne pouvait être configuré ni testé |

S'y ajoutait l'**absence de trace** : impossible de savoir pourquoi une alerte ne partait pas. Et un défaut voisin : `base_emma.html` redéfinissait `deleteAlert` / `toggleAlert` dans un script chargé **après** les pages : les boutons « supprimer » de `economic_dashboard_unified.js` et du tableau `/alerts` appelaient l'API des alertes de compte.

### 8.2 Décisions

| Question | Décision |
|---|---|
| Profils de carte personnalisés | **Réservés aux comptes**, stockés **par compte** (table `user_map_profiles`). Les lots intégrés restent ouverts à tous |
| Visiteur devant une fonction de compte | La fonction **reste visible** et dit pourquoi elle est fermée, avec un bouton « Se connecter » (profils, alertes) — jamais une modale vide |
| Alertes économiques | **Alertes de compte** : lire = ouvert (un visiteur voit les alertes *partagées* héritées, un compte les partagées + les siennes) ; créer / modifier / supprimer / activer = comptes, sur **leurs** alertes ; les partagées : super-admin seul |
| E-mail | **Un seul réglage**, celui du compte (`sub_alerts`), pour mots-clés, zones **et** indicateurs économiques. Le module économique n'a plus aucun réglage e-mail ; les variables `ALERT_EMAIL_TO`, `EMAIL_FROM`, `EMAIL_SMTP_*` ne sont plus lues par les alertes |
| Limite | **10 alertes économiques par compte** (en plus des 5 alertes de mots-clés / zones) |
| Catalogue d'indicateurs | **Unique** : le formulaire n'offre que ce que la tâche sait lire (servi par l'API), plus de liste codée dans la page |
| Alerte partagée n° 7 | Laissée : elle s'affiche « ⚠ condition manquante » ; le super-admin la corrige (ou la recrée dans son compte pour recevoir l'e-mail) |

### 8.3 Ce qui est fait

**Profils de carte par compte**
- `Flask/modules/auth/map_profiles_service.py`, `map_profiles_routes.py` : `GET` / `POST` / `DELETE /auth/map-profiles` (tout en `@require_registered`) ; un profil = un nom (40 car. max) + des **clés de couches logiques** (celles de `LayerBatches.LAYERS`), donc valable en 2D comme en 3D ; 10 profils par compte ; un même nom remplace ; table créée avec les autres tables de comptes (`models.py`).
- `static/js/layer_batches.js` : section **« Mes profils »** du menu Lots (liste, enregistrer la sélection, supprimer, profil actif affiché sur le bouton, retombe sur « Lots » si l'on coche à la main) ; visiteur : invitation à se connecter. Noms affichés en `textContent`. Le profil actif suit la bascule 2D ↔ 3D.
- L'API **partagée** `/api/geopol/profiles` (fichier du serveur, ouverte en écriture à tous, en **deux copies**) : écritures réservées au **super-admin** (préréglages communs), lecture publique. `config_manager.js` (orphelin) supprimé.

**Alertes économiques**
- `Flask/economic/alert_pipeline.py` (nouveau, sans Flask/Celery/SMTP) : catalogue des indicateurs (36 cours + 15 scores Quant Lab, **vérifié contre les symboles que le connecteur met en cache**), lecture Redis (`previous_price`, repli sur `change_percent`), conditions (inconnue ≠ fausse : statut `no_reference`), validation du formulaire, boucle de vérification qui **journalise un bilan complet** et la liste des alertes non évaluables.
- `AlertService` : propriétaire, visibilité (partagées / siennes), **trace de la dernière vérification** (colonnes `last_checked_at`, `last_value`, `last_status`, ajoutées au démarrage), nom de l'alerte dans les déclenchements ; la voie d'e-mail héritée est supprimée.
- Tâche Celery : s'appuie sur le pipeline ; **e-mail au compte propriétaire, et seulement s'il a coché la réception** ; `EMAIL_ADDRESS` / `EMAIL_PASSWORD` / `EMAIL_HOST` / `EMAIL_PORT` comme les alertes de compte ; l'alerte n'est marquée « notifiée » que si un message est réellement parti ; nom de l'alerte échappé dans le message ; avertissement journalisé si les variables d'e-mail manquent.
- Routes : écritures `@login_required_json` + propriété vérifiée dans la vue (l'alerte d'un autre compte « n'existe pas » : 404) ; validation (condition, indicateur du catalogue, seuil fini) ; `GET /indicators` (catalogue public) ; `?mine=1` ; flux « Déclenchées » et statistiques limités à ce que le lecteur a le droit de voir. La modification ne remet plus le propriétaire à `NULL`.
- Page `/economic/alerts` : types et indicateurs **servis par le catalogue**, condition obligatoire avec message, unité « % » selon la condition, **plus de case e-mail**, chaque carte dit **sa dernière vérification** (« Vérifiée 17:48 — valeur 4 600 : condition remplie, alerte déclenchée » ou « ⚠ indicateur illisible », « ⚠ condition invalide »), badge « Partagée », boutons selon les droits, onglet Paramètres honnête (plus de réglages factices), visiteur : invitation à se connecter.
- Modale **MES ALERTES** (`base_emma.html`) : visiteur → invitation à se connecter avec le motif ; session expirée gérée (plus de « undefined / undefined alertes actives ») ; **section « Alertes économiques »** du compte ; la préférence e-mail est dite commune ; `deleteAlert` / `toggleAlert` renommés `deleteAccountAlert` / `toggleAccountAlert` (ils masquaient ceux des pages).

**Autres systèmes d'alertes rencontrés**
- Moteur géopolitique en mémoire (`/api/geopol/alerts`, `/api/alerts/alerts`) : écritures réservées aux comptes ; le `POST /api/geopol/alerts` de l'ancienne modale de la carte (échouait à chaque appel) est retiré. Il n'est pas persistant et propre à chaque worker.
- `POST /api/alerts/create` et `POST /api/alerts-system/subscribe` : **retirés** — leur corps était « à implémenter » et ils répondaient « Alerte créée avec succès » / « Abonnement créé » sans rien enregistrer.

### 8.4 Comportements qui changent

- **Visiteur** : menu Lots → « Mes profils » annonce la réserve aux comptes ; bouton « Alertes » de la carte → fenêtre de connexion expliquant pourquoi ; `/economic/alerts` : il lit les alertes partagées et les déclenchements, ne peut plus rien créer ni supprimer (401).
- **Compte** : ses alertes économiques et ses profils lui sont propres ; ses e-mails d'alerte vont à l'adresse de son compte s'il a coché la réception.
- **L'ancienne adresse d'alerte unique** (`ALERT_EMAIL_TO`) ne reçoit plus rien (elle ne recevait déjà rien : voir 8.1, n° 4).
- L'alerte partagée n° 7 reste affichée ; tant qu'elle n'est pas corrigée, le journal la signale à chaque passage.
- `/api/geopol/profiles` : les écritures exigent le super-admin.

### 8.5 Déploiement

Dans l'ordre. Une **migration automatique** au démarrage (aucune commande à lancer) : création de `user_map_profiles` et ajout de trois colonnes à `economic_alerts`.

1. Mise à jour du code : `cd /var/www/geopol && git pull`

2. Redémarrer gunicorn **et les workers Celery** (la tâche a changé). Le beat n'a pas changé. Vérifier la migration :

```bash
journalctl --since "5 minutes ago" --no-pager | grep -E "user_map_profiles|Migration economic_alerts"
```

Attendu : `[AUTH] Tables users / mailing_subscriptions / user_alerts / user_map_profiles OK` et trois lignes `Migration economic_alerts : colonne … ajoutée` (une seule fois).

3. **Variables d'e-mail dans l'environnement du worker Celery** (pas seulement de gunicorn). Sans elles, l'affichage fonctionne mais aucun e-mail ne part (le journal le dit : « EMAIL_ADDRESS / EMAIL_PASSWORD absents »). Contrôle sans afficher le mot de passe :

```bash
grep -E '^(EMAIL_ADDRESS|EMAIL_HOST|EMAIL_PORT|EMAIL_PASSWORD)=' /var/www/geopol/.env | sed 's/=.*/=…/'
```

4. Lancer **tout de suite** la vérification au lieu d'attendre 30 minutes et lire le bilan :

```bash
cd /var/www/geopol && .venv/bin/python -c "from Flask.tasks.auth_tasks import check_economic_price_alerts as t; print(t.apply_async(queue='data').id)"
sleep 30
journalctl --since "2 minutes ago" --no-pager | grep -E "\[ALERTS\]"
```

Attendu : `Alertes économiques : N vérifiées, T déclenchées, K e-mails — bilan {…}`. Pour l'alerte n° 7 : `non évaluable : invalid`. Si un indicateur sort `no_value`, c'est que Redis ne l'a pas : `redis-cli get flux:prices:yf:all_materials | grep -o '"GC=F"' | head -1` (doit afficher `"GC=F"`).

5. Corriger l'alerte n° 7 : connecté en super-admin, `/economic/alerts` → « OR (héritée) » → *Modifier* → choisir la condition « > Supérieur à » (seuil 4 551) ; ou la **supprimer et la recréer dans votre compte** (c'est la seule façon de recevoir un e-mail) puis cocher « Recevoir les alertes par email » dans MES ALERTES.

6. Les navigateurs rechargent seuls les scripts (`layer_batches.js?v=20261007`, dictionnaires `?v=20261007`) ; un rechargement de la page suffit.

**Non vérifié ici** (à confirmer sur le serveur) : le contenu réel de la clé Redis `flux:prices:yf:all_materials` (la structure est celle que le connecteur écrit, relue dans son code) ; l'envoi SMTP réel (les tests simulent `smtplib`) ; la migration sous **PostgreSQL** (testée sous SQLite ; elle est écrite sans `IF NOT EXISTS`, avec `ROLLBACK` après le contrôle de présence d'une colonne, pour les deux moteurs).

### 8.6 Vérification visuelle à faire

- **Visiteur** (fenêtre privée) : `/map` → Lots → « Mes profils » avec « Se connecter » ; bouton « Alertes » → fenêtre de connexion avec la phrase d'explication ; `/economic/alerts` → onglet Créer : invitation à se connecter, l'alerte partagée porte le badge « Partagée » et aucun bouton.
- **Compte** : `/map` → cocher quelques couches → Lots → nom → *Enregistrer la sélection* → le bouton affiche le nom ; cocher une case à la main → il redevient « Lots » ; recharger la page : le profil est là.
- `/economic/alerts` → Créer : sans condition, le message l'exige ; une fois créée, la carte annonce « Pas encore vérifiée » puis, après le passage de la tâche, la valeur lue et le verdict.
- MES ALERTES : la section « Alertes économiques » liste les alertes du compte ; la phrase sous les cases dit que le réglage e-mail est unique.

### 8.7 Retour arrière

`git revert` des commits du chantier. Le schéma ajouté (table `user_map_profiles`, trois colonnes de `economic_alerts`) est **inoffensif** pour l'ancien code (colonnes en fin de table, lues par position jusqu'à la 14<sup>e</sup>) : rien à défaire en base. L'ancien code retrouverait les défauts de 8.1.

### 8.8 Vérifications effectuées

- **pytest** : 20 tests des profils (isolement entre comptes, limites, validation, **cohérence avec la table de couches du JavaScript**), 75 tests des alertes économiques (catalogue vérifié contre les symboles du connecteur, conditions, lecture Redis à la **forme exacte** du cache, boucle de vérification, cooldown, e-mail au compte propriétaire seulement s'il a coché la réception, visibilité par compte, **routes** : visiteur 401, compte, autre compte 404, partagée 403, limite 409) ; 16 entrées ajoutées à l'« arbitrage des routes » ; 5 tests des deux copies de l'API de profils partagés. Un test de mutation confirme que le défaut n° 2 (`previous_price`) est bien attrapé. Les 62 échecs / erreurs du reste de `Flask/` (`rss`, `demographic`, `port_engine`, …) sont **identiques sur la branche principale** : dépendances absentes de cet environnement.
- **Node** : 80 tests (64 + 16 : lots / profils, câblage gabarit ↔ scripts ↔ 5 dictionnaires, modale de compte, page économique).
- **Chromium** avec le **vrai backend** (comptes, profils et alertes sur SQLite, vrais gabarits) : 40 vérifications, de l'inscription par l'interface à la tâche de vérification simulée, **toutes passées**. Il a attrapé un défaut de ma première version : la page économique lisait l'état de connexion avant que `base_emma.html` ne le définisse (formulaire masqué pour tout le monde) — corrigé et gardé par un test.
- Captures : `apres_profils_visiteur_invitation.jpg`, `apres_alertes_visiteur_invitation.jpg`, `apres_profils_compte_enregistre.jpg`, `apres_alertes_economiques_trace.jpg`, `apres_mes_alertes_section_economique.jpg`.

| Visiteur : menu Lots | Compte : profil enregistré |
|---|---|
| ![Menu Lots d'un visiteur : « Mes profils » réservé aux comptes, bouton Se connecter](../../../SNAPSHOOTS/audit-carte-2026-10/apres_profils_visiteur_invitation.jpg) | ![Menu Lots d'un compte : profil enregistré et actif, formulaire d'enregistrement](../../../SNAPSHOOTS/audit-carte-2026-10/apres_profils_compte_enregistre.jpg) |
| **Alertes économiques : trace de vérification** | **MES ALERTES : section économique** |
| ![Cartes d'alerte avec la valeur lue et le verdict, badge Partagée, alerte invalide signalée](../../../SNAPSHOOTS/audit-carte-2026-10/apres_alertes_economiques_trace.jpg) | ![Modale MES ALERTES avec la section Alertes économiques](../../../SNAPSHOOTS/audit-carte-2026-10/apres_mes_alertes_section_economique.jpg) |

### 8.9 Ce qui reste (hors périmètre de /map) et à décider

**Inventaire des systèmes d'alertes** (constaté en lisant les routes ; seuls les trois premiers ont été audités) :

| Système | Où | Propriétaire / accès | État |
|---|---|---|---|
| Mots-clés et zones | `/auth/alerts` | compte | sain, inchangé ; e-mail = préférence du compte |
| Économiques (indicateurs) | `/economic/api/alerts` | compte (désormais) | réparé (8.1 à 8.3) |
| Moteur géopolitique | `/api/geopol/alerts`, `/api/alerts/alerts` | lecture publique, écriture compte | en mémoire, propre à chaque worker, rien ne le persiste |
| Alertes de cours (portefeuille) | `/stocks/alerts` (`routes_portfolio.py`) | création : connexion ; suppression : super-admin | **non audité** : à rattacher à l'e-mail de compte comme les économiques |
| Alertes commerciales (COMTRADE), flux stratégiques, indicateurs faibles, Investo-Meter, SDR, suivi personnalisé | modules respectifs | — | **non audités** |
| Fichiers morts, non enregistrés | `Flask/alerts_system_routes.py`, `Flask/geopol_alerts_routes.py`, `Flask/alerts_routes.py`, `Flask/geopol_data/alerts_routes.py`, `Flask/economic/routes/api_alerts.py` | — | **supprimés le 7 octobre sur accord** (9.9) |

**Section « Compte »** (« à compléter et améliorer par ailleurs ») : le crochet est en place — `mailing_subscriptions.sub_alerts` et `sub_weekly` commandent déjà tous les e-mails d'alerte et de rapport. Une vraie page de compte (au lieu d'une modale) pourrait y regrouper : ces deux préférences, la liste de **toutes** les alertes du compte (mots-clés, zones, économiques), les profils de carte, et — sur le modèle de 8.1 — le journal du dernier passage de chaque alerte.

**Lot 3** (A2, A4, A5, A7, A8, A9, A10) : **fait, partie 9.**

---

## 9. Lot 3 : science, performance, qualité (7 octobre 2026)

Suite de « Prêt pour le lot 3, on peut commencer » : les sept axes laissés de côté aux lots 1 et 2 (A2, A4, A5, A7, A8, A9, A10), dans cet ordre. Le fil conducteur est celui du reste de l'audit : **une couche ne doit ni mentir par omission ni se taire sans le dire** (un compteur « n sur N », un message d'état, une légende qui nomme ce qui est écarté), et **chaque nombre affiché doit pouvoir se justifier**.

### 9.1 Ce qui est fait

| Axe | Constat (mesuré le 6 octobre sur la production) | Ce qui a changé | Fichiers |
|---|---|---|---|
| **A2** Anomalies marché | L'ancienne règle (z-score du **niveau** du cours contre les 20 jours précédents, |z| ≥ 1,2) signale **46 % des jours** une marche aléatoire sans aucun événement : 8 matériaux sur 16 « en anomalie » dans la couche. Le niveau d'un cours dérive, il n'est pas stationnaire : le z-score du niveau mesure la tendance, pas la surprise | **z robuste du rendement du jour** (log-rendement 1 séance, médiane et MAD × 1,4826 des **250 séances précédentes**, au moins 120 observations), seuil **3,5** (Iglewicz-Hoaglin, valeur usuelle pour une statistique robuste). Un matériau prend la **médiane** du z de ses proxys boursiers : un seul proxy agité ne suffit pas. Les proxys partagés (MP pour 5 terres rares, PICK pour 6 matériaux) sont comptés une fois : la couche dit « n signaux boursiers **indépendants** ». Les matériaux sans proxy boursier (germanium et manganèse parmi les 18 rattachés à un pays) sont signalés comme tels, jamais devinés. Entre 2,5 et 3,5, un mouvement est « **notable** » (orange, contour **pointillé**, jamais compté comme anomalie). Popup : direction, rendement du jour, mouvement sur 20 séances, détail par proxy, volatilité **annualisée** | `market_anomalies.py` (réécrit), `scheduled_tasks.py`, `geopol_map.js`, gabarit |
| **A4** FIRMS | La 2D et la 3D lisaient **deux chemins différents** ; 58 493 détections brutes = 12 Mo à chaque ouverture ; 5 921 de confiance faible | Une **tâche Celery** (`fetch_firms_snapshot`, toutes les 30 min, VIIRS SNPP NRT, monde, 1 jour) agrège en **cellules de 0,5°** (barycentre pondéré par la puissance, nombre de détections, puissance totale et maximale, détections de confiance élevée, dernière acquisition) et écrit `map:firms:grid` dans Redis (valable 2 h). Nouvelle route `GET /satellite/api/firms/grid` : Redis d'abord, **jamais d'appel NASA** dans la requête ; cache froid → la tâche est mise en file (une fois, verrou de 120 s) et la réponse dit `warming`. Même grille en 2D et en 3D, quatre classes de puissance (< 10, 10-50, 50-200, ≥ 200 MW) avec **légende** (taille ET couleur), l'affichage dit « n cellules · N détections » et le nombre de détections de confiance faible écartées. `/satellite/api/firms/active` (détections brutes d'une zone, ~12 Mo pour le monde) est **inchangée** : la page satellite et le collecteur OMEGA s'en servent encore | `firms_grid.py` (nouveau), `routes_firms.py`, `scheduled_tasks.py`, `celery_app.py`, `firms_style.js` (nouveau), `satellite_intelligence.js`, `globe3d.js`, gabarit |
| **A5** OSoME | 941 liens reçus, tous avec une confiance : **439 faibles (47 %)**, 208 moyens, 294 élevés ; la carte traçait les 150 plus viraux sans en tenir compte, alors que la page `/osome` distingue trois bandes | Mêmes bandes que `/osome` (élevée ≥ 0,70, moyenne ≥ 0,50, faible), un test vérifie qu'elles restent identiques à `osome_constellation.js`. Sélecteur « Confiance minimale » (tous / ≥ 0,50 / ≥ 0,70). Les liens faibles restent visibles en « tous » mais **pâles et en pointillé** (une forme, pas seulement une couleur). Le compteur dit « n liens sur N, X masqués par la confiance insuffisante ». Lien vers `/osome` (« constellation » : lecture sans métaphore géographique, adaptée à des positions symboliques) | `osome_confidence.js` (nouveau), `geopol_map.js`, gabarit |
| **A7** Plafonds | Foudre : 36 603 éclairs, **14 Mo** (la source ne donne rien de plus vieux que 30 minutes : la densité sature) ; 33 545 objets 3D, **756 ms par image** | `/api/lightning/geojson` accepte `max_features` (500 à 50 000) et `compact=1` : **plafond par cellule de 0,1°** (les plus récents, puis les plus forts, d'abord ; tout le budget est utilisé), propriétés réduites, coordonnées à 3 décimales. Carte : 12 000 éclairs au plus, globe : 6 000 (9 000 au maximum affichés), popups construits au clic. Compteur « n sur N ». Mesure : 33 545 → **6 003** objets 3D, **202 ms** par image (rendu logiciel). Le moteur RAG reçoit toujours **tous** les éclairs. Le trafic aérien (réponse « warming » au moment de la mesure) et le trafic maritime (~200 Ko) n'ont **rien de mesurable à plafonner** : laissés tels quels | `lightning_thinning.py` (nouveau), `lightning_routes.py`, `geopol_map.js`, `globe3d.js` |
| **A8** Traduction | Gabarit traduit, mais **popups, panneau pays, info-bulles et messages d'état du JS en français en dur** | Tout passe par `MapI18n.tr(clé, repli, variables)` (`map_i18n.js`) : ~190 clés `map.*` dans les **5 langues**, nombres selon la langue, repli = le français de `fr.json` (un test les compare). Panneau pays, popups (zones, alliances, narratifs, séismes, foudre, OSoME, avions, navires, conflits, RSS, tensions locales, anomalies), états des couches, noms des couches du globe, message de console. **Un test échoue si du français en dur reste hors d'un appel de traduction** | `map_i18n.js` (nouveau), `geopol_map.js`, `globe3d.js`, `satellite_intelligence.js`, `layer_batches.js`, 5 dictionnaires |
| **A9** Accessibilité | Onglets en `<div onclick>` (ni clavier, ni rôle) ; états des couches = points de 5 px distingués **par la couleur seule** ; animations ignorant « réduire les animations » | **Onglets** : vrais `<button role="tab">`, `tablist` nommé, panneaux `tabpanel` reliés, `aria-selected`, un seul onglet dans l'ordre de tabulation, flèches / Début / Fin avec boucle, anneau de focus visible. **Points d'état** : une **forme par état** (anneau vide = inactif, disque = actif, triangle = partiel, losange = erreur, anneau pointillé = chargement) **et** un texte pour les lecteurs d'écran (`role="img"` + `aria-label`, y compris « Inactif ») ; point d'onglet : anneau / disque et texte caché « couches actives ». **Légende des anomalies** : ▲ hausse, ▼ baisse, notable en pointillé. **`prefers-reduced-motion`** : plus d'ondes sismiques, d'éclairs, de pulsations ni de clignotements ; spinner ralenti (pas supprimé : il signale un chargement) ; carte Leaflet sans zoom animé ; globe sans rotation automatique, une seule onde par anneau, arcs fixes | `map_a11y.js` (nouveau), `geopol_map.js`, `globe3d.js`, gabarit |
| **A10** Tests | Voir 9.7 | | |

**Cache des navigateurs.** Les dictionnaires et `layer_batches.js` portaient déjà `?v=20261007` depuis le déploiement précédent : leur version passe à **`20261008`** (`i18n.js`, `base_emma.html`, gabarit de la carte), sinon un navigateur qui les avait en cache n'aurait pas reçu les ~200 nouvelles clés. Les autres scripts modifiés passent de `20261006` à `20261007`.

### 9.2 Chiffres de calibration (A2)

- **Ancienne règle**, simulée sur des marches aléatoires (aucun événement) : **46 %** de fausses alertes **par jour et par série**.
- **Nouvelle règle** (z robuste, seuil 3,5, 250 séances) : **≈ 1,7 à 2,8 %** de dépassements par proxy et par jour sur des rendements à **queues épaisses** (lois de Student à 5 et 3 degrés de liberté ; simulation gardée par `test_market_anomalies.py`, qui échoue au-delà de 4 %), et moins de 2 % sur des séries calmes. Ce n'est **pas zéro** : avec 14 proxys, un dépassement isolé arrive environ un jour sur trois, d'où la médiane par matériau et la distinction anomalie / « notable ».
- **Exemple** (jeu de test) : un matériau à deux proxys dont l'un bondit de +6 % (z ≈ 4) alors que l'autre ne bouge pas n'est **pas** signalé (médiane) ; un matériau adossé à ce seul proxy l'est.
- **Cours arrondis** : le connecteur arrondit les clôtures à 2 décimales ; sur un titre à faible cours, l'arrondi pèse sur le rendement du jour (limite documentée, 9.8).

### 9.3 Comportements qui changent

- **Anomalies marché** : bien moins de matériaux signalés qu'avant (le chiffre « 8 sur 16 » n'était pas un marché agité mais la règle). La note sous la couche dit combien de matériaux et de **signaux indépendants**, ou « aucune anomalie » avec le nombre de mouvements notables. Les valeurs changent de nature : z du rendement du jour, plus du niveau.
- **Feux** : la 2D et la 3D affichent des **cellules** (jusqu'à 6 000), pas des points : l'unité est « cellule de 0,5° » (≈ 55 km). Une cellule = plusieurs détections ; le popup donne leur nombre, la puissance totale et maximale. Les détections de confiance faible sont écartées (comptées dans l'affichage). Au tout premier chargement après déploiement, la réponse peut être « en calcul » quelques secondes.
- **Foudre** : au plus 12 000 éclairs (carte) et 6 000 (globe), choisis par cellule de 0,1° : la densité n'est plus rendue point à point, un compteur « n sur N » le dit.
- **OSoME** : les liens de confiance faible sont pointillés et pâles ; le filtre peut en masquer ; le compteur le dit.
- **Langues** : la carte suit la langue de la page, en dehors des textes qui viennent des API (9.8).
- **Accessibilité** : les onglets deviennent des boutons (apparence inchangée) ; les points d'état sont plus grands (8 px) et ont une forme.

### 9.4 Déploiement

Dans l'ordre. Aucune migration, aucune variable d'environnement nouvelle (la clé `NASA_FIRMS_MAP_KEY` est déjà en place).

1. Mise à jour du code : `cd /var/www/geopol && git pull`

2. Redémarrer gunicorn, **les workers Celery ET le beat** (cette fois le **beat change** : nouvelle planification `map-firms` toutes les 30 minutes ; sans redémarrage du beat, la grille ne se rafraîchit jamais).

3. **Grille des feux** : la calculer tout de suite et contrôler.

```bash
cd /var/www/geopol && .venv/bin/python -c "from Flask.tasks.scheduled_tasks import fetch_firms_snapshot as t; print(t.apply_async(queue='data').id)"
sleep 45
journalctl --since "3 minutes ago" --no-pager | grep -E "MAP:CELERY\] firms"
redis-cli ttl map:firms:grid
curl -s 'http://127.0.0.1:5000/satellite/api/firms/grid' | /var/www/geopol/.venv/bin/python3 -c "import json,sys; d=json.load(sys.stdin); m=d['metadata']; print(m.get('status'), d.get('count'), 'cellules,', m.get('detections_total'), 'détections,', m.get('low_confidence_dropped'), 'faibles écartées')"
```

Attendu : `firms — N détections → M cellules (K de confiance faible écartées, dernière acquisition …)` (à l'échelle du 6 octobre : ~58 000 détections → ~5 600 cellules), un `ttl` proche de 7 200, la réponse sans `warming`. Si le journal dit « NASA_FIRMS_MAP_KEY absente », la carte retombe sur les tuiles GIBS (c'est dit dans l'interface).

4. **Anomalies** : la clé Redis contient encore le résultat de l'**ancienne** méthode (valable jusqu'à 2 h) : la recalculer.

```bash
cd /var/www/geopol && .venv/bin/python -c "from Flask.tasks.scheduled_tasks import fetch_market_anomalies_snapshot as t; print(t.apply_async(queue='data').id)"
sleep 90
journalctl --since "5 minutes ago" --no-pager | grep -E "MAP:CELERY\] market_anomalies"
curl -s 'http://127.0.0.1:5000/api/signals/market-anomalies/geojson' | /var/www/geopol/.venv/bin/python3 -c "import json,sys; d=json.load(sys.stdin); m=d['metadata']; print(m.get('method'), m.get('status'), m.get('anomalies'), 'anomalies,', m.get('notable_movers'), 'notables,', m.get('independent_signals'), 'signaux indépendants,', m.get('tickers_analyzed'), '/', m.get('tickers_total'), 'proxys lus')"
```

Attendu : `méthode z_robuste_rendement_1j seuil 3.5 (status=ok)`, **bien moins** que les 8 matériaux d'avant, `tickers_analyzed` = `tickers_total` (14/14 au catalogue du 6 octobre). `status=no_data` : voir 7.4, étape 3.

5. **Foudre** : contrôler que la réduction est active.

```bash
curl -s 'http://127.0.0.1:5000/api/lightning/geojson?max_age_minutes=180&max_features=6000&compact=1' | /var/www/geopol/.venv/bin/python3 -c "import json,sys; d=json.load(sys.stdin); g=d.get('geojson') or d; print(len(g['features']), 'éclairs sur', d.get('total'))"
```

Attendu : au plus 6 000 éclairs et un `total` bien supérieur (de l'ordre de 36 000 le 6 octobre).

6. Les navigateurs rechargent seuls les scripts et les dictionnaires (`?v=20261007` / `20261008`) ; un rechargement de la page suffit (au besoin Ctrl + F5).

### 9.5 Vérification visuelle à faire sur geopolanalytics.fr/map

- **Onglets au clavier** : Tab jusqu'au panneau, flèches gauche / droite changent d'onglet (anneau bleu visible), Début / Fin, puis Tab entre dans les cases du panneau.
- **Points d'état** : coche-vide à côté de chaque couche ; ils se remplissent à l'activation ; un triangle apparaît pour « aucune donnée / données partielles » ; survol = texte.
- **Signaux → Anomalies marché** : légende ▲ / ▼ / notable ; les marqueurs notables ont le contour pointillé ; le popup affiche le z du rendement du jour, la direction, le détail par proxy.
- **Satellite → Feux actifs (FIRMS)** : des disques de quatre tailles et couleurs, la légende en dessous, « n cellules · N détections » ; passer en 3D : la **même** grille.
- **Env. → Foudre** : « n sur N éclairs » ; en 3D, fluidité nettement meilleure.
- **Géo → OSoME** : sélecteur de confiance ; « ≥ 0,70 » masque les liens pâles et le compteur chiffre ce qui est masqué.
- **Langue** : passer la page en anglais ou en chinois, ouvrir un popup (pays, séisme, conflit) : tout est traduit (sauf les textes issus des API).
- **Mouvement réduit** (réglage système) : plus d'ondes ni de clignotements, le globe ne tourne plus tout seul.
- Console du navigateur : aucune erreur rouge.

### 9.6 Retour arrière

`git revert` des commits du lot (aucun schéma modifié). La clé `map:firms:grid` expire seule ; l'ancienne route `/satellite/api/firms/active`, restée en place, reprend le relais pour l'ancien JavaScript. Revenir à l'ancienne tâche d'anomalies rend la couche à l'ancienne règle (46 % de fausses alertes) : à éviter. Retirer l'entrée `map-firms` du beat est inutile (une tâche sans consommateur est inoffensive).

### 9.7 Vérifications effectuées

- **pytest** : 75 tests nouveaux ou réécrits (28 anomalies dont la **calibration ancienne règle / nouvelle règle** sur des marches aléatoires, le proxy partagé, le cas « un seul proxy agité », la chaîne avec les vrais catalogues ; 31 grille FIRMS : classes de puissance, barycentre, doublons, valeurs invalides, plafond de cellules ; 16 réduction de la foudre : plafond par cellule, ordre, budget utilisé, compactage). Sur le sous-ensemble `Flask/modules`, `Flask/economic`, `Flask/tasks`, `Flask/utils` : **999 réussis** (941 avant le lot), **30 échecs et 32 erreurs identiques à la branche principale** (dépendances absentes de cet environnement : `dotenv`, etc.), mesurés sur un arbre propre du même commit. L'« arbitrage des routes » passe : il ne liste que les routes d'action ; la nouvelle route de grille est une **lecture publique** de Redis comme les autres couches de la carte (seul son déclenchement de la tâche à cache froid est verrouillé, 120 s).
- **Node** : **115 tests** (101 + 14 d'accessibilité) : analyseurs du globe sur des réponses **réelles** figées (grille FIRMS avec 75 cellules par classe), classes de puissance, bandes de confiance identiques à `/osome`, couverture des clés de traduction dans les 5 langues, repli = français de `fr.json`, **absence de français en dur**, ordre des scripts, onglets (mini-DOM : rôles, tabindex itinérant, flèches avec boucle, Tab non détourné), **toute animation CSS neutralisée** sous `prefers-reduced-motion`, une forme par état de point.
- **Chromium** (vrai gabarit, vrais scripts, données de production relayées en lecture seule) : **106 vérifications**, toutes passées : popup des anomalies en français, anglais et chinois (14), feux 2D et 3D (9), foudre 2D et 3D et temps d'image (9), confiance OSoME (10), traduction du panneau pays et des popups (27), accessibilité au clavier, états, légendes, mouvement réduit, globe (37).
- **ESLint** (références indéfinies) : rien de nouveau (deux références entre fichiers, déjà présentes, sans effet).
- **Attention** : les valeurs d'anomalies des captures sont **simulées** (le banc n'accède pas à Yahoo) ; la méthode est celle du code livré, les nombres ne sont pas des mesures de marché. Les feux, la foudre et OSoME sont des **données réelles** de production du 6 octobre.

| A4 : feux en grille (2D) | A4 : même grille en 3D |
|---|---|
| ![Carte 2D : cellules de feux par classe de puissance et légende](../../../SNAPSHOOTS/audit-carte-2026-10/apres_lot3_feux_2d_grille.jpg) | ![Globe 3D : la même grille de feux](../../../SNAPSHOOTS/audit-carte-2026-10/apres_lot3_feux_3d_grille.jpg) |
| **A7 : foudre réduite (2D)** | **A7 : foudre réduite (3D)** |
| ![Carte 2D : éclairs plafonnés par cellule, compteur n sur N](../../../SNAPSHOOTS/audit-carte-2026-10/apres_lot3_foudre_2d_reduite.jpg) | ![Globe 3D : éclairs plafonnés](../../../SNAPSHOOTS/audit-carte-2026-10/apres_lot3_foudre_3d_reduite.jpg) |
| **A5 : tous les liens (faibles en pointillé)** | **A5 : confiance ≥ 0,70** |
| ![OSoME 2D : liens faibles pâles et pointillés](../../../SNAPSHOOTS/audit-carte-2026-10/apres_lot3_osome_liens_pointilles.jpg) | ![OSoME 2D : seuls les liens de confiance élevée, compteur des masqués](../../../SNAPSHOOTS/audit-carte-2026-10/apres_lot3_osome_confiance_elevee.jpg) |
| **A2 : popup d'une anomalie (cours simulés)** | **A9 : onglets au clavier, points d'état, légende** |
| ![Popup d'anomalie : z robuste, direction, détail par proxy](../../../SNAPSHOOTS/audit-carte-2026-10/apres_lot3_anomalie_popup_z_robuste_simulee.jpg) | ![Onglets avec anneau de focus ; légende des anomalies avec ▲ ▼ et notable en pointillé](../../../SNAPSHOOTS/audit-carte-2026-10/apres_lot3_onglets_clavier.jpg) |

Autre capture : `apres_lot3_legende_anomalies_formes.jpg`.

### 9.8 Limites connues et ce qui reste

- **Textes venus des API** : ils restent dans la langue du serveur (ex. statut d'un navire « Amarré », titres ACLED « 7187 évènements… »). Les traduire demande de changer les routes, pas la carte.
- **Anomalies** : seuil 3,5 sur le rendement d'un jour = alerte rare, **pas** prévision ; 14 proxys (ETF ou titres) pour 18 matériaux rattachés à un pays, dont 2 sans proxy (germanium, manganèse) ; proxys partagés, donc des matériaux **non indépendants** (la couche le dit) ; clôtures arrondies à 2 décimales par le connecteur ; la couche reste une **exposition des pays producteurs**, pas un événement local.
- **Feux** : une cellule de 0,5° n'est pas un foyer ; l'agrégation fait perdre la position exacte (le barycentre est pondéré par la puissance). La grille se rafraîchit toutes les 30 minutes ; elle ne remplace pas la lecture d'un foyer précis sur le site FIRMS.
- **Foudre** : le plafond par cellule rend la **densité** relative, pas le nombre exact d'éclairs d'une cellule (le compteur donne le total).
- **Trafic aérien et maritime** : pas de plafond ajouté, rien de mesurable à réduire (9.1, A7) ; à reprendre si la volumétrie change.
- **Accessibilité** : les marqueurs de la carte Leaflet dessinés en cercles (anomalies, séismes…) ne sont pas atteignables au clavier ; le panneau de couches l'est entièrement. Les légendes de formes couvrent les anomalies, les feux, OSoME et les états ; les autres couches gardent leur légende de couleur.
- **Décisions du 7 octobre** : les cinq fichiers d'alertes morts sont supprimés (9.9) ; l'audit et l'harmonisation des autres systèmes d'alertes et une vraie page de compte, à partir de l'existante, sont le chantier suivant (partie 10).

### 9.9 Après le déploiement (7 octobre) : vérification en production et correctifs

Déploiement fait par l'utilisateur (pull, redémarrage) ; vérification par Chromium **anonyme, en lecture seule** sur geopolanalytics.fr/map, puis sondes des API.

**Ce qui est vérifié en production** : les scripts sont servis avec les bonnes versions (`map_a11y.js`, `map_i18n.js`, `firms_style.js`, `osome_confidence.js`, `geopol_map.js`, `layer_batches.js?v=20261008`, `i18n.js?v=20261008`) ; les dictionnaires contiennent les nouvelles clés (261 clés `map.*`) ; onglets en boutons `role="tab"` et clavier (flèche droite : Signaux) ; 21 points d'état tous étiquetés ; légende des anomalies (▲ ▼ notable) ; **foudre : « 12000 sur 38791 »** à l'écran, et l'API réduit bien à 6 000 éclairs sur 38 791 (plafond de 1 éclair par cellule) ; OSoME : sélecteur de confiance, note sur la confiance, lien « constellation » ; aucune erreur JavaScript (seules les requêtes Google Analytics échouent, depuis le banc).

| Production, foudre « 12000 sur 38791 » | Production, OSoME avec sélecteur de confiance |
|---|---|
| ![geopolanalytics.fr/map : foudre plafonnée, compteur 12000 sur 38791](../../../SNAPSHOOTS/audit-carte-2026-10/prod_2026-10-07_foudre_12000_sur_38791.jpg) | ![geopolanalytics.fr/map : OSoME, sélecteur de confiance des liens](../../../SNAPSHOOTS/audit-carte-2026-10/prod_2026-10-07_osome_confiance.jpg) |

**Ce qui n'est pas encore en place, côté serveur** (la partie « tâches planifiées » du déploiement) :

| Constat en production | Lecture |
|---|---|
| `GET /satellite/api/firms/grid` répond **`warming`** plus de 12 minutes après le redémarrage | La tâche `fetch_firms_snapshot` ne produit pas de grille. Causes possibles, à départager avec les commandes ci-dessous : worker Celery sans la nouvelle tâche (non redémarré), file `data` encombrée (2 places, 36 tâches mesurées le 4 octobre), ou — le plus probable — **`NASA_FIRMS_MAP_KEY` absente de l'environnement du processus Celery** (la route web la voit, la tâche non : `FIRMSService` la lit dans `os.environ`) |
| `GET /api/signals/market-anomalies/geojson` sert encore l'**ancienne méthode** (`z20_niveaux`, calculée à 23:01, avant la fusion) | Normal tant que la tâche n'a pas tourné avec le nouveau code : le résultat est gardé 2 h |

**Correctif de fond (FIRMS)** : jusqu'ici une tâche qui échoue à chaque passage donnait **« en calcul » pour toujours**, sans le moindre message. La tâche laisse maintenant une trace (`map:firms:status`, 30 min : `no_map_key`, `empty` ou `exception`), la route répond `status: "error"` avec la raison, la carte 2D retombe sur les tuiles NASA GIBS et dit pourquoi (point d'état « partiel » + info-bulle), le globe affiche la raison au lieu de « aucune donnée ». Un succès efface la trace. Le journal précise « absente de l'environnement de CE processus Celery ».

**Autres correctifs, constatés sur la page en production** :
- La pastille d'« Alliances » était **verte alors que la case est décochée** (classe `on` écrite en dur dans le gabarit, ancien défaut) : avec le texte alternatif, un lecteur d'écran aurait annoncé « Actif » pour une couche éteinte. Corrigé, et un test interdit tout état écrit en dur dans le gabarit.
- Tant que l'API sert des anomalies **de l'ancien format**, la note disait « soit **?** signaux boursiers indépendants » et le popup « z robuste du jour » pour un z de niveau. La note n'affiche plus de « ? » et le popup dit « z-score du cours » quand la réponse n'a pas de fenêtre de référence.
- Deux textes en dur du chargeur FIRMS (tuiles NASA GIBS) passent par la traduction.
- Versions de cache : dictionnaires, `i18n.js`, `geopol_map.js`, `globe3d.js`, `satellite_intelligence.js` → `20261009`.

**Commandes de diagnostic à lancer sur le serveur** (aucune n'écrit quoi que ce soit) :

```bash
cd /var/www/geopol
# 1. Les workers connaissent-ils les nouvelles tâches ? (rien d'affiché = worker pas redémarré)
.venv/bin/python -c "from Flask.celery_app import celery_app as c; i=c.control.inspect(timeout=5); print({w:[t for t in ts if 'firms' in t or 'market_anomalies' in t] for w,ts in (i.registered() or {}).items()})"
# 2. Quelle file chaque worker consomme-t-il, et que fait-il maintenant ?
.venv/bin/python -c "from Flask.celery_app import celery_app as c; i=c.control.inspect(timeout=5); print(i.active_queues()); print({w:[t['name'] for t in ts] for w,ts in (i.active() or {}).items()})"
# 3. Longueur des files
redis-cli llen data; redis-cli llen celery; redis-cli llen slow
# 4. Le journal : la clé NASA manquante, une exception, ou une tâche « unregistered »
journalctl --since "40 minutes ago" --no-pager | grep -E "MAP:CELERY\] firms|NASA_FIRMS_MAP_KEY|unregistered|fetch_firms_snapshot"
# 5. La clé NASA est-elle dans l'environnement du worker (sans l'afficher) ?
for p in $(pgrep -f "celery.*worker"); do echo -n "$p : "; tr '\0' '\n' < /proc/$p/environ | grep -c '^NASA_FIRMS_MAP_KEY=.'; done
```

Si le point 5 affiche `0` : ajouter `NASA_FIRMS_MAP_KEY` à l'environnement du service Celery (même source que celle de gunicorn : `EnvironmentFile` ou `.env`), redémarrer les workers **et le beat**, puis relancer les commandes 3 et 4 de 9.4.

**Suppression des fichiers d'alertes morts** (accord du 7 octobre). Vérifié avant : aucun import ni enregistrement de blueprint, aucune référence dans les tests ni le gabarit ; les homonymes vivants (`modules/alerts/alerts_routes.py`, `modules/auth/alerts_routes.py`) ne sont pas touchés. `Flask/alerts_system_routes.py` et `Flask/geopol_alerts_routes.py` étaient deux copies identiques de 463 lignes. `Flask/economic/routes/api_alerts.py` (496 lignes) n'était référencé que par `init_economic` de `Flask/economic/__init__.py`, fonction que rien n'appelle (le câblage vivant est dans `Flask/modules/economic/`) : ses trois références sont retirées. Reste à examiner dans cette fonction morte : `AlertScheduler` (un second évaluateur d'alertes, jamais démarré) — traité dans le chantier suivant.

### 9.10 Résultats des diagnostics du serveur (7 octobre, après le déploiement de la PR n° 39)

Commandes de 9.9 lancées sur le serveur, résultats relus et recoupés.

| Point | Constat | Verdict |
|---|---|---|
| **FIRMS** | `fetch_firms_snapshot` réussit en 2 à 4 s (58 526 détections → **5 623 cellules**, 5 925 de confiance faible écartées, dernière acquisition à 22 h 18 UTC) ; le beat la relance toutes les 30 minutes (passage de 01:30 visible dans le journal) ; la route répond sans `status` (la route n'écrit `status` que pour `warming`, `error` ou `wms_only` : absent = grille prête) ; TTL Redis restant 6 454 s. Contrôle visuel du site : conforme | **En service** |
| **Clé NASA** | Présente dans l'environnement des **15 processus** Celery. **L'hypothèse de 9.9 (clé absente du worker) est réfutée** : le « warming » venait de workers pas encore redémarrés avec la nouvelle tâche | Corrigé dans l'analyse |
| **Foudre** | 6 000 éclairs servis sur 29 786 (plafond et échantillonnage par âge) | En service |
| **Celery** | Les 5 workers (`worker`, `data`, `llm`, `stream`, `slow`) connaissent les deux tâches. **Chaque file a un consommateur, y compris la file `celery`** (`worker@`) : le point ouvert en 11.7 est **fermé** (`check_alerts` a un consommateur). Files de longueur 0 ; `data` calcule `precompute_flux_risk`, `slow` réindexe le RAG : pas de congestion | Sain |
| **Anomalies de marché** | Méthode `z_robuste_rendement_1j`, `status: ok`, 16 / 18 matériaux analysés (GERMANIUM et MANGANESE n'ont pas de proxy boursier), **14 / 14 proxys lus, 0 échec**, tâche en 2 s, relancée toutes les 2 h (passage de 10:45) : **0 anomalie et 0 mouvement notable** | En service (couche vide : voir ci-dessous) |
| **Alertes économiques** | `check_economic_price_alerts` tourne toutes les 30 minutes (11:00, 11:30) : « 1 vérifiée, 0 déclenchée, 0 e-mail — bilan `{'not_met': 1}` », en 0,07 s. Le circuit de bout en bout est établi ; **l'e-mail d'une alerte déclenchée n'a pas encore été observé en production** (aucune alerte n'a atteint son seuil) | En service, e-mail non observé |

*(Mes premières commandes de contrôle cherchaient la mauvaise ligne de journal pour les anomalies et lisaient trop tôt le bilan des alertes : la première sortie n'était pas concluante, la seconde l'est.)*

**La couche « Anomalies marché » est vide, et c'est juste.** Recoupement indépendant : les 14 proxys recalculés depuis Yahoo avec les fonctions du module donnent, pour la séance du 6 octobre, un |z| maximal de **0,92** (MP Materials) par titre, loin des seuils (2,5 pour un « mouvement notable », 3,5 pour une anomalie). La carte l'explique (« Aucune anomalie : 16 matériaux analysés (14 proxys boursiers), seuil |z| ≥ 3,5 »). **Fréquence attendue**, mesurée sur les 200 dernières séances avec la même méthode : au moins un matériau au seuil 3,5 **20 jours sur 200 (10 %)** ; au moins un mouvement notable (≥ 2,5) **52 jours sur 200 (26 %)** ; |z| maximal médian par jour 1,92. Autrement dit : la couche sera vide environ neuf jours sur dix, et c'est le comportement voulu d'un détecteur d'événements rares, pas une panne. **Décision possible** : abaisser le seuil (`Z_THRESHOLD`, constante unique de `geopolitical/market_anomalies.py`) pour une couche plus souvent garnie, au prix de signaux moins rares.

Entretien du catalogue (sans effet aujourd'hui) : deux proxys du catalogue des matériaux n'ont plus de cours récents (`AII.TO`, dernier cours en juillet ; `QRVO`, en septembre) ; aucun des 18 matériaux suivis ne les utilise.

---

## 10. Chantier « alertes harmonisées et page de compte » : audit et plan (7 octobre 2026)

Décisions du 7 octobre : *« supprimer les 5 fichiers d'alertes morts (fait, 9.9) ; auditer les autres systèmes d'alertes et harmoniser si besoin ; créer une vraie page de compte, en repartant de l'existante »*. Cette partie est l'**audit** (trois lectures en parallèle, code seul, aucune écriture ; chaque constat est relevé par lecture, ceux qui dépendent de la production sont listés en 10.7) et le **plan**, à valider avant d'implémenter. Une seule correction a été faite sans attendre : une faille d'écriture anonyme (10.2).

### 10.1 Audit des systèmes d'alertes

| Système | Où | Verdict | Propriétaire | Évalué par | E-mail |
|---|---|---|---|---|---|
| Mots-clés et zones | `/auth/alerts` | **sain** | compte | tâche Celery `*/30` | propriétaire, si `sub_alerts` |
| Indicateurs économiques | `/economic/api/alerts` | **sain** (réparé, partie 8) | compte (ou partagée) | tâche Celery `*/30` | propriétaire, si `sub_alerts` |
| Cours du portefeuille | `/api/stocks/alerts` | **jamais abouti** : stockée, jamais évaluée, table non créée par le code vivant | aucun (table globale) | rien | rien |
| Commerce (COMTRADE) | `/api/trade/alerts`, page `/economic/trade-alerts` | **faux sain** : le service vivant est un bouchon qui renvoie `[]`, la page dit « toutes les balances commerciales sont normales » | aucun | rien | rien |
| Flux stratégiques | `/flux-strategiques/api/alerts` | **dégradé** : 3 sources sur 4 probablement muettes dans Celery, aucune date de dernier passage | aucun (table globale) | Celery 8 h 15 et 20 h 15 | rien |
| `AlertScheduler` | `Flask/economic/schedulers/` | **mort** (instancié seulement dans le `init_economic` mort) | — | — | « TODO » |
| Indicateurs faibles | `Flask/weak_indicators*` | **mort** ; la page `/weak-indicators/` appelle une route qui n'existe pas (« service non disponible ») | — | — | — |
| Suivi personnalisé | `Flask/custom_tracking/` | **mort** (deux implémentations, jamais branchées) ; une tâche Celery à 18 h 35 lit une table que rien ne crée | — | — | — |
| Moteur géopolitique | `/api/alerts/alerts`, `/api/geopol/alerts` | **vide** : liste en mémoire de chaque worker, aucun producteur ; la page `/alerts` lit des champs qui n'existent pas (`NaN`) et le widget du tableau de bord affiche toujours « aucune alerte active » (liste vide écrite en dur) | aucun | rien | jamais appelé |
| Investo-Meter | `/investo-meter/api/alerts` | sain **comme flux global** (dérivé de Redis), pas des alertes de compte | aucun | Celery, toutes les heures | rien |
| SDR | `/api/v1/sdr/dashboard/alerts` | sain **comme flux global** ; quand le scan cale, l'écran dit « aucune alerte active » | aucun | Celery `*/10` | rien |
| Push Telegram / Discord (Omega) | `Flask/lib/alerts/` | global ; probablement muet dans Celery ; le bot Telegram **obéit à n'importe quel chat** | un seul chat / webhook d'environnement | Celery `*/15` | — |

**Quatre « faux sains »**, le même défaut que celui des alertes économiques (8.1) : le portefeuille (liste vide au lieu d'une erreur de table absente), le commerce (« tout est normal » avec un bouchon), les flux (« aucune alerte détectée » même si la tâche n'a jamais écrit une ligne) et le SDR. Aucun n'a de date de dernier passage visible ; seules les alertes économiques portent `last_checked_at / last_value / last_status`.

**Défauts de fond relevés** (par lecture) :
- Flux stratégiques, dans la tâche Celery : le générateur est construit **sans contexte d'application**, donc sans orchestrateur de prix (les alertes de prix lèvent une `TypeError` avalée), sans connecteur GDELT (un `NameError` avalé : alias d'import erroné), avec un enrichisseur RSS qui retombe sur un SQLite local, et un service d'écriture qui peut choisir `instance/geopol.db` plutôt que la base partagée. Seule la source « RISK_COMPOSITE » est vraisemblablement fiable.
- Commerce : même en branchant le vrai service (`TradeService`), l'insertion de l'historique échouerait sous PostgreSQL (`alert_id = 0` viole la clé étrangère) et une donnée absente deviendrait « variation de 100 % » ; environ 70 appels COMTRADE par requête pour une limite de 12 par minute.
- Investo-Meter : la route publique recalcule de façon synchrone quand le cache est vide, sans limite de débit.

### 10.2 Sécurité : ce qui est corrigé, ce qui attend une décision

**Corrigé (PR de ce jour).** `POST /flux-strategiques/api/alerts` (publier) et `POST …/<id>/acknowledge` (acquitter) n'avaient **aucun contrôle d'accès** : n'importe quel visiteur anonyme pouvait écrire dans la table globale des alertes. Pire : la catégorie et le lien de la source étaient injectés **sans échappement** dans la page des alertes, donc un script posté s'exécutait chez tous les visiteurs de la page (XSS stockée). Aucune page n'appelle ces routes (la seule référence est un fichier JavaScript mort). Les deux routes sont maintenant réservées au super-admin et inscrites à l'arbitrage des routes (`test_route_protections.py`, vérifié : le test **échoue** sans le décorateur) ; la page échappe le type d'événement et n'accepte comme lien de source que `http(s)://` (3 tests Node). Les alertes déjà stockées sont rendues sans danger même si l'une contenait du code. Le fichier JavaScript des flux n'est pas versionné (`?v=`) : au besoin, Ctrl + F5.

**À décider** :

| # | Constat | Recommandation |
|---|---|---|
| S1 | SDR : **tout compte** peut ajouter ou désactiver une fréquence de la liste de surveillance **globale** (`add_frequency`, `toggle_frequency`, arbitrés `login_required_json` plus tôt) ; la modification et la suppression sont réservées au super-admin | passer l'ajout et la bascule en super-admin (une configuration partagée par tous les visiteurs n'est pas une fonction personnelle) ; **ce n'est pas fait** parce que c'était un arbitrage antérieur |
| S2 | Moteur géopolitique : tout compte peut créer, résoudre ou supprimer les alertes de **tous** (arbitré `login_required_json`) | sans objet si le moteur est retiré (10.3, lot a) |
| S3 | Bot Telegram : les commandes de n'importe quel chat sont acceptées (`/sweep` lance un calcul, `/mute 72` coupe les alertes) | n'accepter que le chat configuré (`TELEGRAM_CHAT_ID`) |
| S4 | `/api/stocks/alerts` : la liste de **toutes** les alertes (symboles, seuils) est publique ; la suppression est super-admin | retirer la route (10.3) |
| S5 | `user_loader` ne contrôle pas `is_active` : un compte désactivé garde sa session ou son cookie « se souvenir » | contrôler `is_active` dans `user_loader` (une ligne, test) |
| S6 | Aucune protection CSRF ; cookie « se souvenir » forcé, durée non configurée ; `session_protection='strong'` | à traiter avec la page de compte (changement de mot de passe) : jeton CSRF sur les actions sensibles, durée explicite |

### 10.3 Plan d'harmonisation (propositions, à valider)

**Principe** : un seul modèle d'alerte de compte (propriétaire, plafond, trace du dernier passage, e-mail au propriétaire seul si `sub_alerts`), déjà en place pour les mots-clés / zones et pour l'économique. Ce qui n'est pas une alerte de compte devient un **flux global honnête** (date du dernier calcul affichée, « en panne » distingué de « calme »), ou disparaît.

**Lot a : vérité et nettoyage** (priorité, peu de risque)
1. Rapport quotidien : trois défauts indépendants l'empêchent de partir (10.4).
2. Commerce : le bouchon répond `computed: false` et la page dit « détection non disponible », au lieu de « tout est normal ».
3. Flux stratégiques : la tâche prend son contexte d'application (`_get_app()`), alias GDELT corrigé, **trace de passage** (date, comptes par source, erreurs) affichée dans la page ; le message « aucune alerte » devient « pas de passage récent » quand la trace est ancienne.
4. SDR et Investo-Meter : renvoyer la date du dernier calcul avec le flux ; l'écran distingue « calme » de « scan en panne ».
5. S3 et S5.
6. **Suppressions sur accord** (code mort, vérifié sans appelant vivant) : `Flask/economic/schedulers/` et le bloc `AlertScheduler` de `Flask/economic/__init__.py` ; `Flask/custom_tracking/`, `routes_indicators_unified.py` (partie suivi) et la tâche `update_tracked_stocks` avec son entrée du beat ; `Flask/weak_indicators*`, `indicators_alerts.py`, `routes_indicators_enhanced.py` ; `Flask/routes_email.py`, `Flask/geopol_data/{alerts,alerts_scheduler,email_service,settings_service}.py` ; `Flask/routes_stocks_portfolio.py`, `refactored_core.py`, `refactored_economic.py`, `Flask/economic/routes/api_trade.py` ; `FluxAlertsManager.js` et `base_flux.html` ; les routes d'écriture et le planificateur du moteur géopolitique ; `/api/stocks/alerts`. La page `/alerts` (moteur) et le widget « alertes » du tableau de bord pointent alors vers MES ALERTES ou vers un flux réel (`investo:alerts`).

**Lot b : alertes de compte supplémentaires** (optionnel) : si des alertes personnelles sont voulues pour le cours d'une action, une anomalie SDR, un signal faible Investo ou une escalade, ajouter des **types** à `SUPPORTED_TYPES` (`alerts_service.py`) avec une branche `_evaluate` : propriétaire, plafond, anti-répétition, trace et e-mail viennent sans code nouveau.

### 10.4 E-mails

- **Le rapport automatique ne part jamais** (production en mode Celery) : la tâche `daily_report` (`auth_tasks.py`) (1) lit `app.config['report_generator']` alors que la clé posée est `REPORT_GENERATOR` : elle répond « non disponible » dès qu'il y a un abonné ; (2) appelle `sub.get('email')` sur des **chaînes** (`AttributeError`) ; (3) tourne peut-être dans un worker dont le profil n'inclut pas le module `ia` (à vérifier). Le fil d'exécution équivalent de `auth/__init__.py` n'est pas démarré en mode Celery. Les cases cochées « Recevoir les rapports automatiques » n'ont donc rien produit. **Corriger va envoyer, pour la première fois, un rapport (IA distante) à chaque abonné** : à valider avant. Le réglage `sub_weekly` commande un rapport **quotidien** à 7 h UTC : le libellé devient « Rapport quotidien de veille ».
- **Un seul expéditeur** : cinq fonctions refont leur propre `smtplib` (alertes de compte, alertes économiques, rapport en tâche, rapport en fil, formulaire de contact), plus trois copies mortes. Proposition : `Flask/utils/mailer.py` (`send_mail(to, subject, html)`, paramètres `EMAIL_*`, journal et erreur lisibles), utilisé par tous. Les variables `EMAIL_*` doivent être dans l'environnement du **worker Celery** (déjà signalé en 8.5).
- Les e-mails parlent de « Mon Compte → Mes Alertes », qui n'existe pas encore : le lien pointera vers la page de compte.
- Les alertes sans propriétaire (flux, commerce, SDR, Investo) restent **sans e-mail** : une détection globale n'appartient à personne ; si on veut en envoyer, un message distinct par compte `sub_alerts = 1`, réservé aux seules alertes critiques (à décider).

### 10.5 La page de compte (à partir de l'existant)

**Existant** (relevé) : aucune page ni route de compte ; un menu de l'en-tête (`base_emma.html`) avec une entrée « COMPTE GEOPOL » non cliquable, « MES ALERTES » (modale) et « DÉCONNEXION » ; la modale d'alertes porte les préférences e-mail, la création des alertes mots-clés / zones et une section économique en lecture seule ; les profils de carte ne se gèrent que dans le menu Lots. Les pages bâties sur l'ancien `base.html` (alertes, indicateurs…) n'ont ni menu ni modale de compte. Aucun changement de mot de passe, réinitialisation, suppression de compte, export de données ; la page `/privacy` promet une suppression « via l'interface » et annonce **bcrypt** (le code utilise **scrypt**), des cookies « durée de la session » (le cookie « se souvenir » est persistant), et la fenêtre de connexion affiche « Données non collectées » alors que l'adresse e-mail est stockée.

**Proposition** : `GET /account` (gabarit `account.html` sur `base_emma.html`, style « page de module » comme `/settings`) ; visiteur : invitation à se connecter (`openAuthModal`), jamais de redirection. Six sections :
1. **Profil** : adresse, date d'inscription, langue de l'interface, **changer le mot de passe** (mot de passe actuel + nouveau, limité en débit).
2. **Notifications** : les deux cases (alertes, rapport quotidien) avec leur explication ; **un seul endroit** pour l'e-mail.
3. **Mes alertes** : liste unique (mots-clés, zones, économiques) avec le **dernier passage** de chacune ; création des mots-clés / zones ; lien de création des alertes économiques. Compteur corrigé (la limite de 5 ne compte que les alertes **actives** ; le badge comptait toutes) ; réactiver une alerte revérifie la limite ; la suppression d'une alerte inexistante répond 404.
4. **Mes profils de carte** : liste et suppression.
5. **Mes données** : **export JSON** (compte, préférences, alertes, profils, alertes économiques) et **suppression du compte** (mot de passe demandé, suppression des quatre tables, des alertes économiques du compte et des clés Redis `investo:user:<id>:*`, journal d'événement).
6. **Sécurité** : déconnexion ; plus tard : sessions.

Le menu de l'en-tête : « COMPTE GEOPOL » devient un lien vers `/account` ; « MES ALERTES » reste (la carte l'appelle) et mène à la section alertes. `openAlertsModal` est conservé comme point d'entrée (tests de câblage). La modale cesse d'avoir du français en dur (une trentaine de clés `alerts.*` existent déjà et ne sont pas utilisées). Nouvelle section `account.*` dans les 5 langues. `/privacy` est mise en accord avec le code (scrypt, cookies, suppression, export) et reliée depuis le menu.

**Hors première livraison** (à décider) : réinitialisation du mot de passe par e-mail (jetons signés, expiration, limite de débit : demande le SMTP du serveur web), vérification de l'adresse e-mail, changement d'adresse, liste des sessions / « me déconnecter partout », double authentification, bandeau de consentement (Google Analytics est chargé sans consentement).

### 10.6 Ordre proposé

| Lot | Contenu | Risque |
|---|---|---|
| 4a | Vérité et nettoyage (10.3, lot a) ; rapport quotidien réparé ; expéditeur unique ; S3, S5 ; (S1 si accepté) | faible ; le rapport enverra de vrais e-mails |
| 4b | Page de compte, serveur : mot de passe, export, suppression, tests (isolement, suppression complète, CSRF, limites) — **fait, partie 12** | moyen (suppression de données) |
| 4c | Page de compte, interface : gabarit, menu, 5 langues, modale sans français en dur, `/privacy` — **fait, partie 12** | faible |
| 4d | Facultatif : réinitialisation du mot de passe, vérification d'adresse, types d'alertes supplémentaires | moyen |

### 10.7 À vérifier sur le serveur (non établi par le code)

1. `SELECT to_regclass('stock_alerts');` : la table du portefeuille existe-t-elle ?
2. `SELECT source, count(*), max(created_at) FROM flux_strategiques_alerts GROUP BY source;` : prévision de la lecture, seules `RISK_COMPOSITE` (et `MANUAL`) apparaissent.
3. Présence de `instance/geopol.db` sur la machine du worker `data`, avec une table `flux_strategiques_alerts` locale (écriture dans le mauvais fichier).
4. `USE_CELERY=1`, beat et worker `data` actifs ; lignes `[ALERTS_GEN] Cycle termine` dans le journal.
5. **Alertes injectées par un anonyme** : `SELECT id, title, source, category, created_at FROM flux_strategiques_alerts WHERE source NOT IN ('GDELT','RSS','YFINANCE','RISK_COMPOSITE') ORDER BY created_at DESC LIMIT 20;` (la route était ouverte avant la correction).
6. Abonnés au rapport : `SELECT count(*) FROM mailing_subscriptions WHERE sub_weekly = 1;`.
7. `CELERY_WORKER_TYPE` du worker de la file `celery` (profil sans `ia` ?).

---

## 11. Lot 4a : vérité des alertes, un seul expéditeur, rapport commun, nettoyage (7 octobre 2026)

Mise en œuvre des décisions du 7 octobre sur le plan de la partie 10 : *rapport commun (celui du tableau de bord « Économique et stratégique », jamais un rapport par abonné), suppression de tout le code mort d'alertes, SDR réservé au super-admin, bot Telegram et `is_active` corrigés, page de compte validée* (celle-ci : lots 4b et 4c, pas encore commencés).

### 11.1 Ce qui est fait

| Sujet | Avant | Maintenant | Fichiers |
|---|---|---|---|
| **Rapport quotidien** (`sub_weekly`) | Ne partait jamais en mode Celery (3 défauts) ; aurait appelé l'IA à chaque envoi | Envoie **le dernier rapport « Économique et stratégique » du tableau de bord**, lu **une seule fois** dans `instance/reports/latest_economique-strategique[_fr].json` (produit par les tâches `ia-report-eco-strategique[-fr]`). Version française si elle a moins de 30 h, sinon anglaise, sinon **rien** (un rapport périmé n'est jamais présenté comme celui du jour). **Une seule remise SMTP pour tous les abonnés** : le coût ne dépend pas de leur nombre. Verrou Redis « déjà envoyé aujourd'hui » (rendu si rien n'a pu partir). Les graphiques du rapport (PNG codés dans la page) deviennent des **images intégrées** à l'e-mail, les `<script>` sont retirés. Planifié à **8 h 30 UTC** (avant : 7 h), après les rapports de 7 h 30 (EN) et 8 h (FR), sur la file `data` | `auth/daily_report.py` (nouveau), `tasks/auth_tasks.py`, `celery_app.py`, `auth/__init__.py` (mode sans Celery : même fonction) |
| **Un seul expéditeur** | Cinq fonctions refaisaient leur `smtplib` | `Flask/utils/mailer.py` : paramètres `EMAIL_*` lus dans l'environnement **du processus qui envoie**, une connexion pour N messages (reconnexion si coupée), **aucun saut de ligne injectable** dans les en-têtes (le nom d'un formulaire de contact ne peut plus ajouter un `Bcc:`), erreur et journal uniques. Utilisé par : alertes de compte, alertes économiques, rapport, formulaire de contact. `check_alerts` dit maintenant dans le journal qu'il n'évalue rien quand `EMAIL_*` manquent (il répondait « succès ») | `utils/mailer.py` (nouveau), `auth/alerts_service.py`, `tasks/auth_tasks.py`, `misc_routes/__init__.py` |
| Libellé de la case | « Recevoir les rapports automatiques » | « Recevoir le rapport quotidien de veille (économique et stratégique) » (5 langues) | dictionnaires, `base_emma.html` |
| **Compte désactivé** | Gardait sa session et son cookie « se souvenir » | `user_loader` ne charge que les comptes **actifs** | `auth/__init__.py` |
| **SDR** | Tout compte pouvait ajouter / désactiver une fréquence de la liste **partagée** | Ajout et bascule réservés au **super-admin** (comme la modification et la suppression) ; la page cache ces commandes aux autres et n'affiche plus le formulaire | `sdr/routes_sdr_dashboard.py`, `templates/sdr_dashboard.html`, arbitrage des routes |
| **Bot Telegram** | Obéissait à n'importe quel chat (`/mute 72`, `/sweep`) | Seul le chat configuré (`TELEGRAM_CHAT_ID`) commande le bot | `lib/alerts/telegram_bot.py` |
| **Alertes commerciales** | « Toutes les balances sont normales » avec un bouchon qui ne calcule rien | Le bouchon répond `computed: false` ; la page dit « **détection non disponible** » (et des compteurs « — », pas des zéros) | `init/services.py`, `routes_trade.py`, `trade-alerts.js` |
| **Flux stratégiques** (générateur) | 3 sources sur 4 muettes dans le worker : alias d'import erroné (GDELT), appel de prix avec un argument que le connecteur ne connaît pas (aucune alerte de prix jamais créée), base d'écriture choisie une fois pour toute la vie du processus | Le générateur tourne **avec le contexte d'application**, alias corrigé, appel de prix adapté à l'orchestrateur **et** au connecteur brut, base partagée de l'application ; **trace de passage** `flux:alerts:last_run` (date, comptes par source, sources muettes, erreur) ; route publique `/flux-strategiques/api/alerts/status` ; la page affiche un **bandeau d'état** et ne dit « Aucune alerte détectée » que si le générateur a tourné dans les 14 dernières heures | `alerts_generator.py`, `alerts_integration.py`, `scheduled_tasks.py`, `app_integration.py`, `api.js`, `alerts.js` |
| **SDR** (flux) | Un scan en panne laissait une liste vide : « ✓ Aucune alerte active » | La route renvoie l'état du dernier scan ; la page dit « scan sans résultat récent : état inconnu » au-delà de 20 min | `dashboard_manager.py`, `routes_sdr_dashboard.py`, `sdr_dashboard.html` |
| **Investo-Meter** (flux) | Le centre d'alertes recalculait tout **dans la requête** publique quand le cache était vide ; aucune date de calcul | Lecture du cache seulement ; la tâche horaire écrit la date (`investo:alerts:meta`) ; la page affiche « Calculées le … » ou « en cours de calcul » | `investo_meter/service.py`, `routes.py`, `investo_tasks.py`, `investo_meter.js` |
| **Page `/alerts`** et widget du tableau de bord | Page du moteur géopolitique (champs inexistants, `NaN`) ; widget lisant une liste vide écrite en dur | `/alerts` ouvre **MES ALERTES** (visiteur : invitation à se connecter) ; le widget lit le fil réel d'Investo-Meter et dit « en cours de calcul » quand le cache est vide | `alerts_account.html` (nouveau), `modules/alerts/routes.py`, `dashboard_analyses.html` |

### 11.2 Code supprimé (accord du 7 octobre)

Vérifié avant : aucun import (analyse de tous les `import` du dépôt, relatifs compris : **aucun import vers un fichier supprimé**), aucune route enregistrée, aucun gabarit qui les charge, aucun test.

- **Moteur d'alertes géopolitique** : `modules/alerts/alerts_routes.py`, `alerts_scheduler.py`, `geopol_data/alerts.py` ; routes `/api/alerts/*`, `/api/alerts-system/*` (dont un « operational » écrit en dur), `/api/geopol/alerts*` ; ancienne page `alerts_dashboard.html` et `alerts-management.js`. Le module garde la page `/alerts` et la redirection de l'Archiviste.
- **Planificateur d'alertes économiques** `economic/schedulers/` et son bloc dans la fonction morte `init_economic`.
- **Suivi personnalisé** : `custom_tracking/`, `routes_indicators_unified.py`, `init_tracking_tables.py`, la tâche `update_tracked_stocks` (qui lisait une table que rien ne crée et jetait le résultat), son entrée du beat et sa copie APScheduler.
- **Indicateurs faibles (ancien code)** : `weak_indicators/`, `weak_indicators_{api,routes,routes_integration,service,services}.py`, `init_weak_indicators_db.py`, `weak_indicators_schema.sql`, `indicators_alerts.py`, `routes_indicators_enhanced.py`.
- **E-mail et copies mortes** : `routes_email.py`, `geopol_data/{alerts,alerts_scheduler,email_service,settings_service}.py` (les copies **vivantes** sont sous `modules/`), `routes_stocks_portfolio.py`, `refactored_core.py`, `refactored_economic.py`, `economic/routes/api_trade.py`.
- **Flux stratégiques** : `FluxAlertsManager.js` et les cinq gabarits `fluxStrategiques/{base,comparison,dashboard,error,material_detail}.html` (seuls `flux_strategiques.html` et `supply_risk_dashboard.html` sont rendus).
- **`/api/stocks/alerts`** (3 routes) : table inexistante dans le code vivant, aucun propriétaire ni évaluateur, liste publique des alertes de tous.

**Laissé volontairement** (hors de la liste approuvée) : `static/js/economic_dashboard_unified.js` (interface orpheline qu'aucun gabarit ne charge, avec la cloche des alertes de cours), `FluxManager.js` et le reste du JavaScript hérité des flux, `migration_stocks_portfolio.py`, la dépendance `schedule` de `requirements.txt` (n'a plus d'usage), la lecture de `ctx.weak_indicators_service` par Omega (branche morte qui compte toujours 0 signal faible), et la **page `/weak-indicators/`**, qui reste en service et affiche « SERVICE NON DISPONIBLE » (elle appelle une route qui n'existe pas) : à retirer ou à brancher sur `/investo-meter/api/weak-signals`.

### 11.3 Comportements qui changent

- **Les abonnés au rapport vont recevoir un e-mail chaque jour, pour la première fois** (aucun rapport n'est jamais parti jusqu'ici). Même rapport pour tous, en français quand il est à jour. Heure : 8 h 30 UTC (10 h 30 à Paris l'été). Rien n'est envoyé si aucun rapport de moins de 30 h n'existe (le journal le dit).
- La page `/alerts` n'est plus un tableau de bord vide : elle ouvre MES ALERTES.
- La page des flux stratégiques peut maintenant afficher un **bandeau orange** (générateur sans passage récent, source muette) là où elle disait « Aucune alerte détectée » en vert.
- Commerce : la page dit « détection non disponible » (c'est la vérité depuis toujours).
- SDR : seul le super-admin voit les commandes de la liste de surveillance.

### 11.4 Déploiement

1. `git pull`.
2. Redémarrer gunicorn, **les workers Celery et le beat** (l'heure du rapport, la tâche des flux et une entrée supprimée ont changé).
3. **Variables d'environnement du worker Celery** (pas seulement de gunicorn) : `EMAIL_ADDRESS`, `EMAIL_PASSWORD` (et `EMAIL_HOST`, `EMAIL_PORT` si ce n'est pas Gmail), `NASA_FIRMS_MAP_KEY`. Sans elles, ni e-mail ni grille de feux ; chaque tâche le dit dans le journal (`[MAIL] EMAIL_ADDRESS / EMAIL_PASSWORD absents de l'environnement de CE processus`).
4. **Voir ce que le rapport enverrait, sans rien envoyer** :

```bash
cd /var/www/geopol && .venv/bin/python - <<'PY'
from Flask.modules.auth import daily_report as dr
r = dr.pick_report()
print("rapport :", None if r is None else (r["lang"], r["generated_at"], str(r["age_hours"]) + " h"))
PY
```

   Attendu : `('fr', '2026-10-07T08:0…', '… h')`. `None` : aucun rapport de moins de 30 h (voir les tâches `ia-report-eco-strategique[-fr]` dans le journal du worker `llm`).
5. **Envoi réel** (à ne lancer qu'en connaissance de cause : **de vrais e-mails partent aux abonnés**) : soit attendre 8 h 30 UTC, soit `cd /var/www/geopol && .venv/bin/python -c "from Flask.tasks.auth_tasks import daily_report as t; print(t.apply_async(queue='data').id)"` puis `journalctl --since "2 minutes ago" --no-pager | grep -E "REPORT|MAIL|daily_report"`. Attendu : `rapport fr du … envoyé à N/N abonné(s)`. Un second lancement le même jour répond `already_sent`.
6. **Flux stratégiques** : lancer la tâche une fois et lire la trace.

```bash
cd /var/www/geopol && .venv/bin/python -c "from Flask.tasks.scheduled_tasks import generate_flux_alerts as t; print(t.apply_async(queue='data').id)"
sleep 90
journalctl --since "3 minutes ago" --no-pager | grep -E "ALERTS_GEN|Flux alertes"
curl -s http://127.0.0.1:5000/flux-strategiques/api/alerts/status | head -c 400
```

   Attendu : `stale: false`, `unavailable: []` (une source listée est une source muette dans ce worker : la raison est dans le journal).
7. Les navigateurs rechargent seuls les scripts et dictionnaires (`?v=20261010`).
8. **Si la liste de fréquences SDR doit être modifiée par un compte non administrateur**, ce n'est plus possible : le dire.

### 11.5 Vérifications effectuées

- **pytest** : sur `Flask/modules`, `Flask/economic`, `Flask/tasks`, `Flask/utils` : **1 033 réussis** (1 003 avant), **30 échecs et 32 erreurs identiques à la branche principale** (dépendances absentes de cet environnement), plus 24 tests dans les dossiers nouveaux (`Flask/lib/alerts`, `Flask/fluxStrategiques/tests`, `Flask/sdr/tests`). Nouveaux tests : expéditeur (une connexion pour 5 messages, reconnexion, panne SMTP, **injection d'en-têtes**, images intégrées), choix du rapport (français récent, anglais de repli, périmé = rien, date du fichier à défaut), mise en forme (scripts retirés, images intégrées, image corrompue retirée), envoi (**un seul appel pour 40 abonnés**, doublons écartés, verrou quotidien, verrou rendu en cas d'échec), câblage (plus de génération dans la tâche, beat à 8 h 30 après les rapports, un seul endroit pour le SMTP) ; compte désactivé ; chat Telegram non autorisé ; arbitrage des routes (SDR en super-admin, routes de cours et moteur géopolitique retirées) ; commerce honnête ; générateur des flux (les deux signatures de prix, alias GDELT, base partagée, service refait, trace de passage) ; état du scan SDR ; Investo (cache seul, date du calcul).
- **Node** : 119 tests passent.
- **Chromium** (banc, vrai gabarit, vrai backend de comptes) : page `/alerts` (visiteur : invitation ; compte : fenêtre MES ALERTES ouverte, libellé du rapport quotidien), 5 vérifications passées.
- Les « anciens » comportements sont reproduits par des tests qui **échouent sur l'ancien code** (arbitrage des routes vérifié par mutation : sans le décorateur, le test échoue).
- **Non vérifié ici** : l'envoi SMTP réel (simulé), le contenu réel de `instance/reports` (structure relue dans la tâche qui l'écrit), le comportement du générateur des flux dans le vrai worker (à lire dans la trace, 11.4 point 6).

| Page /alerts, compte | Page /alerts, visiteur |
|---|---|
| ![Page /alerts d'un compte : fenêtre MES ALERTES ouverte, case « rapport quotidien de veille »](../../../SNAPSHOOTS/audit-carte-2026-10/apres_lot4a_page_mes_alertes_compte.jpg) | ![Page /alerts d'un visiteur : invitation à se connecter](../../../SNAPSHOOTS/audit-carte-2026-10/apres_lot4a_page_mes_alertes_visiteur.jpg) |

### 11.6 Retour arrière

`git revert` des commits du lot. Aucun schéma modifié ; les clés Redis `flux:alerts:last_run`, `investo:alerts:meta`, `auth:daily_report:sent:<date>` expirent seules. Revenir en arrière rend le rapport muet (le défaut d'origine).

### 11.7 Ce qui reste

- ~~**Lots 4b et 4c** : la page de compte~~ : **faits, partie 12**.
- **Page `/weak-indicators/`** (11.2) : à retirer ou à brancher.
- **Alertes sans propriétaire** restantes, toutes devenues honnêtes ou globales : flux stratégiques, SDR, Investo-Meter (e-mail : sans objet, une détection globale n'appartient à personne).
- ~~`check_alerts` sur la file par défaut `celery` : à vérifier qu'un worker la consomme~~ : **vérifié** (9.10), `worker@` la consomme.


---

## 12. Lots 4b et 4c : la page de compte (7 octobre 2026)

Mise en œuvre de la page validée le 7 octobre (plan en 10.5) : **le titulaire gère son compte lui-même** (mot de passe, e-mails, alertes, profils de carte, export de ses données, suppression), et les textes publics (`/privacy`, fenêtre de connexion, pieds d'e-mail) disent ce que fait le code. Avant, la politique de confidentialité promettait une suppression « via l'interface » et une portabilité qui n'existaient nulle part.

### 12.1 Ce qui est fait

| Sujet | Avant | Maintenant | Fichiers |
|---|---|---|---|
| **Page `/account`** | Aucune page de compte : une modale « MES ALERTES », une entrée « COMPTE GEOPOL » non cliquable | Page publique en **8 sections** : profil, mot de passe, notifications e-mail, alertes (mots-clés, zones ; économiques en lecture), profils de carte, mes données, sécurité et confidentialité, suppression. **Visiteur** : invitation à se connecter (la fenêtre s'ouvre), jamais de redirection ; la page ne contient aucune donnée, tout passe par les API `/auth/*` protégées. Chaque section se charge **seule** : un échec est dit, avec « Réessayer », jamais présenté comme « aucune donnée ». Menu de l'en-tête : **MON COMPTE** → `/account` (MES ALERTES et DÉCONNEXION conservés) | `templates/account.html`, `static/js/account.js`, `main/routes.py`, `base_emma.html` |
| **Changer le mot de passe** | Impossible | `POST /auth/password` : mot de passe actuel exigé, nouveau de 8 à 200 caractères et **différent de l'actuel**, **10 essais par heure et par compte**. Mêmes bornes côté navigateur (un test vérifie qu'elles restent identiques) | `auth/account_service.py`, `auth/routes.py`, `auth/models.py` (`set_password`) |
| **Exporter mes données** | Impossible | `GET /auth/export` : fichier JSON `geopol-export-AAAA-MM-JJ.json` (compte, préférences d'e-mail, alertes mots-clés / zones, alertes économiques, profils de carte, préférences Investo-Meter), **jamais le hachage du mot de passe** ; 5 par heure ; si une partie n'a pas pu être lue (Redis, service économique), le fichier le dit (`warnings`) et la page aussi | `auth/account_service.py` |
| **Supprimer mon compte** | Impossible | `DELETE /auth/account` : mot de passe demandé **et** case « je comprends » cochée. Le compte et ses trois tables liées (alertes, préférences d'e-mail, profils de carte) partent dans **une seule transaction** : tout ou rien, un échec laisse le compte intact. Avant cela, au mieux : alertes économiques, clés Redis `investo:user:<id>:*` et compteurs de quotas, journal des corrections d'apprentissage ; **chaque échec est annoncé** (`warnings`), jamais passé sous silence. Le **super-admin ne peut pas** être supprimé par cette voie. Session fermée ensuite ; redirection vers l'accueil | `auth/account_service.py`, `auth/models.py` (`delete`), `economic/services/alert_service.py` |
| **Alertes de compte** (défauts relevés en 10.2) | Le badge « n / 5 » comptait **toutes** les alertes ; réactiver une alerte dépassait la limite ; supprimer une alerte inexistante répondait « ok » | Le badge compte les alertes **actives** (comme la limite) ; réactiver à 5 / 5 répond **409** avec un message ; supprimer une alerte absente répond **404** | `auth/alerts_service.py`, `auth/alerts_routes.py` |
| **Modale MES ALERTES** | Une trentaine de textes en français écrits dans le code, clés `alerts.*` inutilisées ; échec silencieux à la limite ; « ON / OFF » | Tous les textes passent par les dictionnaires (5 langues) ; message de limite à la création **et** à la réactivation ; suppression d'une alerte déjà supprimée sans erreur ; « ● ACTIVE / ○ INACTIVE » ; lien vers MON COMPTE dans le pied | `base_emma.html` |
| **`/privacy`** | **bcrypt, coût 12** (le code utilise **scrypt**) ; « aucune donnée personnelle » pour les visiteurs ; cookie « durée de la session » (le cookie « se souvenir de moi » dure **365 jours**) ; `anonymize_ip` (jamais configuré) ; « langue, thèmes suivis » (préférences qui n'existent pas côté serveur) | Alignée sur le code : scrypt, cookie de connexion de 365 jours, journaux et compteurs anti-abus (adresse IP, 24 h au plus), cookie `_ga`, langue gardée **dans le navigateur**, contenus réels du compte (y compris Investo-Meter), droits d'accès / suppression / portabilité **depuis `/account`** ; date de mise à jour : 7 octobre 2026 | `templates/privacy.html` |
| **Fenêtre de connexion** | « Accès libre · **Données non collectées** » (faux : e-mail, cookies, journaux) | « Accès libre · Compte facultatif · Politique de confidentialité » (5 langues, lien vers `/privacy`) | dictionnaires, `base_emma.html` |
| **Pieds d'e-mail** | « menu du compte → MES ALERTES » (3 e-mails) | Lien direct vers **Mon compte** (`PUBLIC_BASE_URL` + `/account`) | `utils/mailer.py` (`public_base_url`, `account_url`), `daily_report.py`, `alerts_service.py`, `auth_tasks.py` |
| **E-mail d'alerte de mots-clés** (trouvé en chemin) | Titres, liens et sources de **flux RSS tiers** et mot-clé / zone saisis par l'utilisateur insérés **sans échappement** dans le HTML ; liens `javascript:` possibles | Tout est échappé, liens limités à `http(s)` ; les conditions `change_pct` et `decrease_abs` de l'e-mail économique ont un libellé (elles affichaient le code brut) | `auth/alerts_service.py`, `tasks/auth_tasks.py` |

### 12.2 Comportements à connaître

- **La suppression est définitive et immédiate** : rien n'est mis en corbeille. La même adresse peut être réutilisée pour un nouveau compte (sans rien retrouver). Les **sauvegardes du serveur ne sont pas touchées** par cette fonction.
- ~~Changer le mot de passe ne déconnecte pas les autres appareils~~ : **corrigé au lot 4d** (partie 14) : les autres appareils sont déconnectés.
- Limites par heure et par compte : **10** changements de mot de passe, **5** exports, **5** suppressions (compteur Redis ; sans Redis la limite est désactivée, comme les autres limites du site).
- Un compte désactivé (`is_active` faux) n'a plus de session (lot 4a) et ne peut donc pas utiliser la page.
- Les alertes **économiques** restent créées et modifiées dans le module Économique ; la page de compte les affiche (statut du dernier passage, jamais « aucune alerte » sur un échec de chargement).
- La page est **entièrement traduite** (81 clés `account.*` en français, anglais, espagnol, russe, chinois) ; les noms d'alertes, de profils et les mots-clés saisis sont affichés **échappés**.

### 12.3 Déploiement

1. `git pull`.
2. Redémarrer **gunicorn** (nouvelle route `/account`, routes `/auth/password`, `/auth/export`, `/auth/account`) **et les workers Celery** (le contenu des e-mails d'alerte et leurs pieds ont changé : `check_alerts`, `check_economic_price_alerts`, `daily_report`). Le beat n'a pas changé.
3. Facultatif : `PUBLIC_BASE_URL=https://geopolanalytics.fr` dans l'environnement **du worker** (valeur par défaut identique ; seule l'adresse des liens des e-mails en dépend).
4. Les navigateurs rechargent seuls scripts et dictionnaires (`?v=20261011`).
5. **Vérification rapide** (aucune donnée modifiée) : `curl -s -o /dev/null -w "%{http_code}\n" https://geopolanalytics.fr/account` → `200` ; connecté, ouvrir `/account` : les 8 sections s'affichent, le compteur d'alertes est « n / 5 », « Télécharger mes données » donne un fichier.
6. **Essai de la suppression sur un compte jetable** (recommandé avant d'en parler aux abonnés) : créer `essai+suppression@…`, y ajouter une alerte et un profil de carte, puis supprimer le compte depuis `/account`. Contrôle en base (doit répondre `0` partout) :

```sql
SELECT (SELECT count(*) FROM users WHERE email = 'essai+suppression@…') AS users,
       (SELECT count(*) FROM user_alerts WHERE user_id NOT IN (SELECT id FROM users)) AS alertes_orphelines,
       (SELECT count(*) FROM user_map_profiles WHERE user_id NOT IN (SELECT id FROM users)) AS profils_orphelins,
       (SELECT count(*) FROM mailing_subscriptions WHERE user_id NOT IN (SELECT id FROM users)) AS abonnements_orphelins;
```

### 12.4 Vérifications effectuées

- **pytest** (`Flask/modules`, `Flask/economic`, `Flask/tasks`, `Flask/utils`) : **1 070 réussis** (1 033 avant ce chantier), **30 échecs et 32 erreurs identiques à la branche principale** (dépendances absentes de cet environnement). Nouveaux tests : `test_account.py` (24 : isolement entre comptes, hachage jamais exporté, limites de débit, suppression **tout ou rien** avec panne simulée au milieu, super-admin protégé, session non fatale, câblage), `test_alert_limits.py` (4), `test_account_page_and_emails.py` (route publique `/account`, adresse des liens, e-mails d'alerte échappés, pieds vers `/account`).
- **Node** : **146** tests passent (119 avant) : bornes du mot de passe identiques au serveur, un message par erreur de saisie, correspondance code d'erreur → texte (le texte brut de l'API n'est jamais affiché), 429 → minutes, conditions économiques du serveur toutes traduites, échappement, **chaque identifiant lu par le script existe dans la page**, **chaque clé de traduction existe dans les 5 langues avec les mêmes variables**, plus de français en dur dans la modale, `/privacy` sans bcrypt, mention de connexion sans fausse promesse.
- **Chromium** (banc : vrai gabarit, vrais JS, **vrai backend de comptes** SQLite), **64 vérifications** passées : visiteur (invitation, fenêtre de connexion, pas de redirection, aucune donnée affichée), inscription, profil, mot de passe (trop court, confirmation différente, actuel faux, succès ; **l'ancien mot de passe est ensuite refusé, le nouveau accepté**), notifications (enregistrées côté serveur, conservées au rechargement), alertes (création, **XSS neutralisé**, désactivation, compteur, **limite à 5 / 5 avec message à la création et à la réactivation**, suppression), alerte économique et profil de carte (listés, noms échappés, suppression), **export** (nom du fichier, contenu, aucun hachage), **langue** (anglais : titre, compteur généré en JS, menu), modale MES ALERTES, **mobile 375 px sans défilement horizontal**, **suppression** (bouton inactif sans mot de passe et case, mauvais mot de passe refusé, succès, redirection, session fermée, connexion impossible ensuite, **aucune ligne restante dans les 4 tables, alertes économiques effacées**), aucune erreur JavaScript.
- **Défaut trouvé et corrigé pendant la vérification** : `display: grid` de la page annulait l'attribut `hidden` : un visiteur voyait les formulaires du compte, vides, derrière la fenêtre de connexion. Un test l'empêche de revenir.

| Page de compte | Alertes et profils |
|---|---|
| ![Page Mon compte, en haut : profil, mot de passe, notifications](../../../SNAPSHOOTS/audit-carte-2026-10/lot4c_compte_haut.jpg) | ![Alertes de compte, alerte économique et profils de carte](../../../SNAPSHOOTS/audit-carte-2026-10/lot4c_compte_alertes_profils.jpg) |
| ![Limite de 5 alertes actives : message à la création](../../../SNAPSHOOTS/audit-carte-2026-10/lot4c_compte_limite.jpg) | ![Section de suppression : bouton inactif, case, mot de passe](../../../SNAPSHOOTS/audit-carte-2026-10/lot4c_compte_suppression.jpg) |
| ![Page en anglais](../../../SNAPSHOOTS/audit-carte-2026-10/lot4c_compte_en.jpg) | ![Page à 375 px](../../../SNAPSHOOTS/audit-carte-2026-10/lot4c_compte_mobile.jpg) |
| ![Visiteur : fenêtre de connexion ouverte](../../../SNAPSHOOTS/audit-carte-2026-10/lot4c_compte_visiteur.jpg) | ![Fenêtre de connexion : mention honnête et lien vers la confidentialité](../../../SNAPSHOOTS/audit-carte-2026-10/lot4c_connexion_mention.jpg) |

- **Non vérifié ici** : le comportement sur la base **PostgreSQL** de production (banc en SQLite ; la couche d'accès traduit les requêtes et les tests de transaction passent, mais l'essai du 12.3 point 6 reste à faire), l'envoi SMTP réel (simulé), la suppression des clés Redis sur le vrai Redis (simulé).

### 12.5 Retour arrière

`git revert` des commits du lot. Aucun schéma modifié. Revenir en arrière rend la page `/account`, l'export et la suppression indisponibles ; les comptes déjà supprimés ne reviennent évidemment pas.

### 12.6 À décider ou à vérifier par l'éditeur

Ces points sont dans `/privacy` ou touchent à la conformité : je n'ai pas pu les établir depuis le code, **je n'y ai pas touché** (sauf ce qui était contredit par le code, 12.1).

1. **Google Analytics est chargé sans bandeau de consentement** (`base_emma.html`, identifiant de mesure GA4). Le cookie `_ga` est un identifiant : la CNIL demande en principe un consentement préalable pour cet outil, sauf configuration d'exemption. `/privacy` décrit désormais le cookie sans promettre d'anonymat. **Décidé le 7 octobre : bandeau de consentement** (tout accepter / personnaliser / tout refuser), mis en œuvre en partie 13.
2. Affirmations de `/privacy` que le dépôt ne permet pas de contrôler : adresse de l'hébergeur, **journaux nginx/gunicorn conservés 30 jours**, TLS 1.2+, pare-feu UFW et SSH par clé, « aucun transfert hors UE » (Google Analytics et Google Fonts le contredisent peut-être), **durée de 14 mois** de Google Analytics, sauvegardes de la base (et leur durée : elles contiennent les comptes supprimés jusqu'à leur rotation).
3. « **SMTP Gmail** » : à confirmer d'après `EMAIL_HOST` du worker.
4. Changement d'**adresse e-mail** : non proposé (la page renvoie vers `contact@`).

### 12.7 Ce qui reste

- ~~Lot 4d~~ : **fait** (réinitialisation du mot de passe par e-mail, confirmation et changement d'adresse, « me déconnecter partout », partie 14) ; bandeau de consentement : partie 13. Restent : double authentification, liste des sessions appareil par appareil (14.6).
- **Page `/weak-indicators/`** (11.2) : à retirer ou à brancher sur `/investo-meter/api/weak-signals`.
- ~~Diagnostics serveur du lot 3~~ : **faits** (9.10). Restent les vérifications 10.7 (tables et abonnés), en attente de vos retours.
- **E-mail d'une alerte économique déclenchée** : jamais observé en production (9.10) ; le premier déclenchement réel le confirmera, ou une alerte d'essai à seuil facile à atteindre.

---

## 13. Lots 5a et 5b : consentement aux cookies, polices locales, texte d'inscription (7 octobre 2026)

Suite de la décision du 7 octobre (12.6, point 1) : un bandeau d'accueil classique, avec **consentement total, partiel ou refus** pour le seul cookie facultatif, celui de la mesure d'audience Google Analytics. Il s'agit de mesurer les audiences (pays, pages), pas de suivre des personnes ni de céder des contacts : le texte du bandeau et `/privacy` le disent.

### 13.1 Ce qui est fait

| Sujet | Avant | Maintenant | Fichiers |
|---|---|---|---|
| **Google Analytics** | Chargé à l'ouverture de **toute** page, sans demander (cookie `_ga` = identifiant) | **Rien ne part chez Google** (ni script, ni cookie) tant que le visiteur n'a pas accepté. Bandeau non bloquant : **Tout refuser · Personnaliser · Tout accepter**, trois boutons de même poids visuel (refuser est aussi simple qu'accepter). « Personnaliser » : cookies nécessaires (cochés, verrouillés) et mesure d'audience (**décochée par défaut**). Choix gardé **6 mois** puis redemandé. Un refus ou un retrait **efface les cookies `_ga*`** déjà déposés et coupe l'envoi dans la page en cours. Signaux Google et personnalisation publicitaire désactivés dans la configuration. **Jamais de mesure sur les pages à jeton** (`/reset-password`, `/confirm-email`, `/verify-email` : l'adresse complète, jeton compris, serait transmise à Google) | `static/js/cookie_consent.js` (nouveau), `base_emma.html`, `base.html`, `base_fullscreen.html` |
| **Changer son choix** | — | Bouton 🍪 de l'en-tête ; bouton « Modifier mes choix » dans `/privacy` ; « Gérer mes cookies » dans la page de compte ; à défaut d'en-tête (pages sans le gabarit EMMA), un petit lien fixe en bas à gauche | idem, `privacy.html`, `account.html` |
| **Polices Google** (trouvé en chemin) | IBM Plex Mono et Space Grotesk chargées depuis `fonts.googleapis.com` : **l'adresse IP de chaque visiteur partait chez Google avant tout choix** (la justice allemande l'a sanctionné) | **Polices auto-hébergées** (13 fichiers, 148 Ko, licence SIL OFL) : plus aucune requête vers Google Fonts, y compris pour la page de connexion | `static/fonts/`, `static/css/fonts.css`, 4 gabarits de base |
| **`/privacy`** | « Mesure d'audience anonymisée », Google Fonts, aucun mot sur le choix | Consentement et durée de 6 mois, liste exacte des cookies (nécessaires / mesure d'audience `_ga`, `_ga_EWX1Y69HT7`), polices hébergées chez nous, **bibliothèques tierces nommées** (unpkg, jsDelivr, cdnjs : elles reçoivent l'adresse IP au chargement) | `privacy.html` |
| **Texte d'inscription** (5b) | « Tutoriels d'utilisation en cours de rédaction · Version Pip configurable à venir » ; en anglais, espagnol, russe et chinois : « plateforme **open source** » (le dépôt est privé : faux) | Trois phrases : tous les outils sont libres et gratuits sans compte ; **ce qu'ajoute un compte** (alertes par e-mail, rapport quotidien, profils de carte) et la maîtrise des données (export, suppression depuis « Mon compte ») ; projet en développement actif. Plus de tutoriels ni de version Pip, plus de « open source » | dictionnaires (`auth.intro_text`, `intro_account`, `intro_dev`), `base_emma.html` |

### 13.2 Comportements à connaître

- **Le premier jour, la mesure d'audience va chuter** : seuls les visiteurs qui acceptent sont comptés (c'est le prix du consentement ; les sites qui passent au bandeau perdent en général une part importante de leur mesure). Les chiffres futurs ne sont pas comparables aux anciens.
- Le choix est mémorisé **dans le navigateur du visiteur** (stockage local, cookie `geopol_consent` de repli, 6 mois) : aucune trace côté serveur.
- Les cookies **nécessaires** (session, « se souvenir de moi », choix de langue, ce choix lui-même) restent actifs sans consentement (exemption CNIL).
- Le bandeau est traduit (5 langues, 15 clés `cookies.*`) et utilisable au clavier (lien de confidentialité, puis les trois boutons ; annonce vocale à l'enregistrement).

### 13.3 Déploiement

1. `git pull`, redémarrer **gunicorn** (rien à changer côté Celery ni beat).
2. Vérifier que le serveur sert bien les polices (type de fichier, 200) :

```bash
curl -sI https://geopolanalytics.fr/static/fonts/ibm-plex-mono-latin-400.woff2 | grep -iE "^HTTP|content-type"
```

   Attendu : `200` et `font/woff2`. Si nginx répond un autre type (`application/octet-stream`), ajouter `font/woff2 woff2;` à son `mime.types`.
3. Dans votre navigateur (fenêtre privée) : le bandeau apparaît, l'onglet Réseau n'affiche **aucune** requête vers `googletagmanager.com` ni `fonts.googleapis.com` avant votre choix ; après « Tout accepter », la requête `gtag/js` apparaît.
4. Les navigateurs rechargent seuls scripts, polices et dictionnaires (`?v=20261012`).

### 13.4 Vérifications effectuées

- **Node** : 164 tests passent (146 avant ce lot) : lecture du choix (valeurs forgées, version, expiration à 183 jours, horloge fantaisiste, seul « true » exact vaut accord), pages à jeton, cookies Google à effacer (hôte et domaines parents, jamais le suffixe seul), **plus aucun appel à Google dans les 4 gabarits de base**, polices locales (aucune adresse externe, tous les fichiers présents), textes complets dans les 5 langues, plus de « open source » ni de « Pip ».
- **Chromium** (banc, requêtes vers Google interceptées et **comptées**), **38 vérifications** passées : aucune requête Google ni cookie `_ga` avant le choix ; polices servies par notre serveur ; trois boutons de même style ; navigation au clavier ; refus mémorisé (aucun bandeau au rechargement, toujours aucune requête) ; accord (le script de mesure est demandé, `gtag` défini, signaux Google désactivés) ; retrait (cookies `_ga` supprimés, envoi coupé, annonce vocale) ; personnaliser (nécessaires verrouillés, mesure décochée par défaut) ; choix de plus de 6 mois redemandé ; anglais ; **page à jeton : aucune requête Google même après un accord, jeton absent de toute requête** ; mobile 375 px sans défilement horizontal ; aucune erreur JavaScript.
- **Défaut trouvé et corrigé pendant la vérification** : le panneau « Personnaliser » ne s'affichait pas (l'état était remis à zéro par le redessin).

| Bandeau | Personnaliser |
|---|---|
| ![Bandeau de consentement en bas de page, trois boutons](../../../SNAPSHOOTS/audit-carte-2026-10/lot5_bandeau_accueil.jpg) | ![Panneau Personnaliser : cookies nécessaires verrouillés, mesure d'audience décochée](../../../SNAPSHOOTS/audit-carte-2026-10/lot5_bandeau_personnaliser.jpg) |
| ![Bandeau à 375 px](../../../SNAPSHOOTS/audit-carte-2026-10/lot5_bandeau_mobile.jpg) | ![Bandeau en anglais](../../../SNAPSHOOTS/audit-carte-2026-10/lot5_bandeau_en.jpg) |
| ![Fenêtre d'inscription : nouveau texte](../../../SNAPSHOOTS/audit-carte-2026-10/lot5_inscription_fr.jpg) | |

### 13.5 Limites et points à vous de vérifier

- **Réglages du compte Google Analytics** (hors dépôt, à vérifier dans l'administration GA4) : conservation des données à **14 mois**, signaux Google désactivés, partage des données avec Google limité au strict nécessaire. `/privacy` annonce 14 mois : c'est à aligner sur le réglage réel.
- **Preuve du consentement** : elle n'est conservée que chez le visiteur ; la CNIL demande de pouvoir démontrer le consentement. Pratique courante et acceptée pour un site de cette taille ; une trace serveur (date, version du texte) peut s'ajouter si besoin.
- **Autres services tiers** qui voient l'adresse IP au chargement (sans cookie de notre fait) : unpkg.com (40 références dans les gabarits), jsDelivr (39), cdnjs (13), d3js.org, code.jquery.com, et **le générateur Tailwind en ligne** (`cdn.tailwindcss.com`, 2 pages : non prévu pour la production). Ils sont nommés dans `/privacy`. Les héberger soi-même est un chantier à part (une soixantaine de références), à décider.
- Ce qui s'est mesuré avant ce lot (sans consentement) reste chez Google : la politique de conservation de GA4 s'applique.

---

## 14. Lot 4d : sécurité du compte (7 octobre 2026)

Mot de passe oublié, confirmation et changement d'adresse e-mail, « me déconnecter partout » : ce que la partie 12 laissait au « lot 4d facultatif », décidé le 7 octobre.

### 14.1 Ce qui est fait

| Sujet | Avant | Maintenant | Fichiers |
|---|---|---|---|
| **Mot de passe oublié** | Aucun moyen : un mot de passe perdu = compte perdu | Lien « Mot de passe oublié ? » dans la fenêtre de connexion → e-mail avec un lien **valable 1 heure, utilisable une seule fois** (le lien meurt dès que le mot de passe change) → page `/reset-password`. **Réponse identique que l'adresse ait un compte ou non** (aucune fuite sur l'existence d'un compte, y compris au temps de réponse : l'envoi se fait en arrière-plan). Au plus 3 messages par heure et par adresse, 10 demandes par heure et par adresse IP. Le mot de passe est ensuite changé, **toutes les sessions sont coupées**, un avis part à l'adresse du compte | `auth/security_service.py`, `auth/tokens.py`, `auth/account_emails.py`, `auth/routes.py`, `base_emma.html`, `reset_password.html` |
| **Confirmation de l'adresse** | Aucune : on pouvait s'inscrire avec l'adresse de quelqu'un d'autre | À l'inscription, un lien (**48 h**) est envoyé ; le message « confirmation envoyée » s'affiche avant le rechargement de la page. La page de compte dit « ✓ confirmée » ou « ⚠ non confirmée » avec un bouton « Renvoyer le message » (3 par heure). **Aucune alerte ni aucun rapport n'est envoyé à une adresse non confirmée** (alertes de mots-clés et de zones, alertes économiques, rapport quotidien) : on ne peut plus faire envoyer des e-mails à un tiers en créant un compte à son nom. Réinitialiser son mot de passe par lien confirme l'adresse (le lien est arrivé dedans) ; l'adresse du super-admin est confirmée d'office | idem, `alerts_service.py`, `tasks/auth_tasks.py`, `account.html`, `confirm_email.html` |
| **Changer d'adresse** | Impossible | Page de compte : nouvelle adresse + mot de passe → lien (**24 h**) envoyé à la **nouvelle** adresse ; l'adresse du compte ne change qu'à l'ouverture du lien. La **réponse est la même si l'adresse est déjà prise** (pas de fuite), et personne n'est écrit à une adresse déjà inscrite. Après le changement, l'**ancienne adresse est prévenue** (nouvelle adresse masquée : `n***@exemple.fr`) | idem |
| **Me déconnecter partout** | Impossible ; **changer son mot de passe laissait les autres appareils connectés** (un mot de passe changé parce qu'il avait fuité ne chassait pas l'intrus) | Chaque compte a une **époque de session** : l'identifiant de session devient `<id>.<époque>`. « Me déconnecter partout » et tout changement de mot de passe (page de compte ou lien) incrémentent l'époque : **toutes les autres sessions et tous les cookies « se souvenir de moi » cessent de valoir**, l'appareil en cours reste connecté | `auth/models.py`, `auth/__init__.py` (`load_active_user`), `auth/routes.py`, `account.html` |
| **Pages à lien secret** | — | `/reset-password` et `/confirm-email` : jeton **retiré de la barre d'adresse** dès l'ouverture, jamais d'en-tête Referer (ni vers les polices ni vers les bibliothèques tierces), pas de mise en cache, pas d'indexation, **jamais de mesure d'audience même après un accord** (partie 13). La confirmation n'est **jamais automatique** : un bouton à cliquer (les logiciels de sécurité des messageries ouvrent les liens à la place du destinataire) | `main/routes.py`, `auth_links.js` |
| **Cookies de session** | Aucun attribut SameSite posé | `SameSite=Lax` et `HttpOnly` explicites (un site tiers ne peut pas déclencher d'écriture au nom du visiteur connecté) ; variable d'environnement **`COOKIE_SECURE=1`** pour les réserver aux connexions chiffrées (désactivée par défaut : ne casse pas un essai en HTTP local) | `auth/__init__.py` |
| **Quotas par compte** (trouvé en chemin) | Clés de limite construites avec l'identifiant de session | Construites avec l'identifiant du compte : un changement d'époque ne remet pas les compteurs à zéro | `auth/routes.py`, `utils/access.py` |

### 14.2 Comportements à connaître

- **Les abonnés existants cessent de recevoir leurs e-mails tant qu'ils n'ont pas confirmé leur adresse** : aucun compte créé avant ce lot ne l'a jamais fait. Pour éviter un silence inexpliqué, une **commande unique** envoie le lien de confirmation aux comptes actifs qui ont au moins un abonnement e-mail (14.3, point 5). Les comptes sans abonnement n'ont rien à faire : la page de compte leur montrera l'état de leur adresse.
- **Les sessions ouvertes avant la mise en service restent valables** (époque 0) jusqu'au premier changement de mot de passe ou « me déconnecter partout ».
- Les liens sont valables **1 h** (mot de passe), **48 h** (confirmation), **24 h** (changement d'adresse) et ne servent qu'**une seule fois** (le contenu du lien est comparé à l'état du compte au moment de l'usage : mot de passe déjà changé, adresse déjà changée = lien mort).
- Les e-mails partent **du processus gunicorn** (fil d'exécution court, comme le formulaire de contact) : `EMAIL_ADDRESS` et `EMAIL_PASSWORD` doivent être visibles **de lui** (dans le `.env` de l'application, pas seulement dans l'environnement des workers Celery). Sinon la demande « réussit » (volontairement, pour ne rien révéler) et le journal dit `[AUTH] e-mail de sécurité non envoyé`.
- Les liens sont signés avec **`FLASK_SECRET_KEY`** : elle doit être **définie dans le `.env`** (sans elle, le site en tire une au hasard à chaque démarrage : sessions et liens des e-mails ne survivent pas à un redéploiement, et la commande d'envoi unique, qui tourne dans un autre processus, ne peut pas signer de liens valables). Avec `preload_app`, les deux processus gunicorn héritent de la même clé.
- E-mails en **français ou en anglais** (la langue de l'interface est transmise par le navigateur ; les autres langues reçoivent l'anglais).
- Limites par heure : par adresse (mot de passe oublié) 3 messages ; par compte, renvoi de confirmation 3, changement d'adresse 5, « me déconnecter partout » 10 ; par IP, 10 demandes d'oubli, 20 essais de nouveau mot de passe, 30 confirmations.

### 14.3 Déploiement

1. **Contrôler le fichier `.env` de l'application** (le site en tire ses variables : `Flask/app_factory.py` le charge au démarrage, sans écraser l'environnement ; elles n'apparaissent donc **pas** dans l'environnement initial du processus gunicorn, un contrôle par `/proc/<pid>/environ` répond 0 à tort). Chaque ligne doit afficher `1` :

```bash
cd /var/www/geopol
for v in FLASK_SECRET_KEY EMAIL_ADDRESS EMAIL_PASSWORD DATABASE_URL; do echo -n "$v : "; grep -cE "^(export )?$v=." .env; done
journalctl --since "2 days ago" --no-pager | grep -c "SECRET_KEY automatically generated"     # attendu : 0
```

   Si `FLASK_SECRET_KEY` vaut `0` (ou si la dernière commande ne répond pas `0`), **le site tire une clé au hasard à chaque démarrage** : les sessions tombent à chaque redémarrage et les liens des e-mails ne survivent pas à un redéploiement. Corriger avant de continuer : `python3 -c "import secrets; print('FLASK_SECRET_KEY=' + secrets.token_hex(32))" >> .env`, puis redémarrer gunicorn **et** les workers Celery (tout le monde est déconnecté une fois ; ensuite les sessions survivent aux redémarrages). Si `EMAIL_ADDRESS` vaut `0` : l'ajouter au `.env` (même valeur que pour le worker Celery).
2. `git pull`, puis redémarrer **gunicorn et les workers Celery** (le contrôle « adresse confirmée » est dans le code des tâches d'alertes et du rapport). Le beat n'a pas changé.
3. **Migration automatique** au démarrage : trois colonnes ajoutées à `users` (`auth_epoch`, `email_verified`, `email_verified_at`), aucune donnée perdue. Contrôle (attendu : 3 lignes) :

```bash
psql "$DATABASE_URL" -c "SELECT column_name FROM information_schema.columns WHERE table_name = 'users' AND column_name IN ('auth_epoch', 'email_verified', 'email_verified_at');"
```

4. **Votre propre compte** : si `SUPERADMIN_EMAIL` est défini, il est confirmé d'office au démarrage. Pour tout autre compte : page de compte → « Renvoyer le message » → ouvrir le lien reçu.
5. **Envoyer le lien de confirmation aux abonnés existants, une fois.** D'abord la liste (n'envoie RIEN), puis l'envoi réel. La commande **refuse d'envoyer** si `FLASK_SECRET_KEY` ou `EMAIL_ADDRESS` restent introuvables, même après lecture du `.env` :

```bash
cd /var/www/geopol
.venv/bin/python -m Flask.modules.auth.verify_existing            # liste (adresses masquées), n'envoie rien
.venv/bin/python -m Flask.modules.auth.verify_existing --send     # envoie à ces comptes
```

   La commande charge le `.env` elle-même, comme le site (rien à exporter dans le shell). Avant le correctif qui l'a rendue ainsi (partie 14.8), la lancer par : `.venv/bin/python -c "from Flask import app_factory; from Flask.modules.auth.verify_existing import main; raise SystemExit(main(['--send']))"` (remplacer `['--send']` par `[]` pour la liste).

6. **Essai de bout en bout, avec votre adresse personnelle** (Gmail) : fenêtre de connexion → « Mot de passe oublié ? » → vous recevez le message → ouvrir le lien (la barre d'adresse se vide du jeton) → choisir un mot de passe → se reconnecter. Puis page de compte → « Me déconnecter partout » (un autre navigateur reste connecté jusque-là : il doit être déconnecté).

### 14.4 Vérifications effectuées

- **pytest** (`Flask/modules`, `Flask/economic`, `Flask/tasks`, `Flask/utils`) : **1 117 réussis** (1 070 avant ce lot), **30 échecs et 32 erreurs identiques à la branche principale** (dépendances absentes de cet environnement). Nouveaux tests (40 dans `test_account_security.py`, plus les arbitrages de routes et le test des e-mails économiques) : jetons (mauvaise clé, mauvais type, modifié, expiré, démesuré, absent), mot de passe oublié (**réponse identique adresse connue ou non**, compte désactivé, limite par adresse, langue de l'e-mail), réinitialisation (**une seule fois**, toutes les sessions coupées, mot de passe faible sans brûler le lien, lien mort si l'adresse ou le mot de passe ont changé entre-temps, confirmation de l'adresse), confirmation (idempotente, jamais pour une autre adresse), changement d'adresse (mot de passe exigé, **adresse prise = même réponse et aucun e-mail**, adresse prise entre la demande et le lien, anciens liens morts, ancienne adresse prévenue et masquée), **époque** (autre appareil coupé, appareil en cours conservé, **cookie « se souvenir de moi » coupé aussi**, identifiants anciens et formes illisibles), **adresses non confirmées sans e-mail** (rapport, alertes, alertes économiques), migration d'une ancienne base, commande d'envoi unique (abonnés seulement, ni confirmés ni inactifs, lien valide).
- **Node** : **181** tests passent (164 avant) : lecture du jeton dans l'adresse et retrait, bornes du mot de passe identiques au serveur, aucune confirmation automatique, jeton jamais dans une adresse de requête, ids des pages, **215 textes en 5 langues avec les mêmes variables**, durées de validité fidèles au serveur.
- **Chromium** (banc : vrai gabarit, vrais JS, **vrai backend**, e-mails lus dans un enregistreur), **51 vérifications** passées : oubli (message identique pour une adresse inconnue, aucun e-mail envoyé), page du lien (**en-têtes sans Referer / sans cache / sans index, jeton retiré de la barre, aucune requête Google même après un accord de mesure**, formulaire, mot de passe trop court, confirmation différente, succès, **les deux anciens appareils déconnectés**, ancien mot de passe refusé, lien déjà utilisé refusé), inscription (message « confirmation envoyée » avant le rechargement, e-mail parti), page de compte (non confirmée → renvoi → bouton de confirmation → « ✓ confirmée »), changement d'adresse (mot de passe faux, adresse invalide, message neutre, e-mail seulement à la nouvelle adresse, confirmation, ancienne adresse prévenue), « me déconnecter partout », mot de passe changé depuis la page (l'autre appareil tombe, celui-ci reste), anglais, mobile 375 px, aucune erreur JavaScript. Les vérifications des lots précédents sont rejouées sans régression (64 / 64 et 38 / 38).

| Mot de passe oublié | Page du lien |
|---|---|
| ![Fenêtre de connexion en mode « mot de passe oublié » avec le message neutre](../../../SNAPSHOOTS/audit-carte-2026-10/lot4d_oubli_fenetre.jpg) | ![Page de nouveau mot de passe](../../../SNAPSHOOTS/audit-carte-2026-10/lot4d_reset_page.jpg) |
| ![Après l'inscription : message de confirmation envoyée et bouton Continuer](../../../SNAPSHOOTS/audit-carte-2026-10/lot4d_inscription_message.jpg) | ![Page de compte : adresse non confirmée, texte d'explication, renvoi](../../../SNAPSHOOTS/audit-carte-2026-10/lot4d_compte_non_confirmee.jpg) |
| ![Page de confirmation : un bouton](../../../SNAPSHOOTS/audit-carte-2026-10/lot4d_confirm_page.jpg) | ![Page de compte : changement d'adresse et « Me déconnecter partout »](../../../SNAPSHOOTS/audit-carte-2026-10/lot4d_compte_securite.jpg) |

- **Défaut trouvé pendant la vérification** : le chargeur de session du banc d'essai (et lui seul : le dépôt n'en contient qu'un, celui de `auth/__init__.py`) lisait l'identifiant comme un entier ; il a été aligné sur le vrai chargeur. Aucun autre chargeur de session n'existe dans le dépôt.
- **Non vérifié ici** : l'envoi SMTP réel (enregistreur), le comportement des colonnes ajoutées sur la base **PostgreSQL** de production (banc en SQLite ; la migration suit le motif déjà éprouvé pour `is_superadmin` et annule la transaction en cas de « colonne déjà présente »), l'enchaînement multi-processus gunicorn avec une clé secrète partagée (contrôle du point 1).

### 14.5 Retour arrière

`git revert` des commits du lot. Les trois colonnes ajoutées restent en base, sans effet. Les sessions ouvertes pendant que le lot était en service portent un identifiant `<id>.<époque>` : l'ancien chargeur les refuse proprement (les personnes concernées sont déconnectées, rien ne casse). Les adresses non confirmées recevraient de nouveau les envois.

### 14.6 Limites et ce qui reste

- **L'inscription dit toujours « Email déjà utilisé »** : un visiteur peut donc tester si une adresse a un compte (40 essais par heure et par IP). C'est le compromis habituel d'un formulaire d'inscription ; la parade complète (inscription « en deux temps » par e-mail) changerait le parcours.
- **Pas de double authentification** et **pas de liste des appareils connectés** (appareil par appareil) : « me déconnecter partout » coupe tout en bloc. Le premier demande une application d'authentification et des codes de secours ; la seconde un stockage des sessions côté serveur.
- **Pas de preuve serveur du consentement aux cookies** (13.5) et **bibliothèques tierces** encore servies par unpkg, jsDelivr et cdnjs (13.5).
- **Page `/weak-indicators/`** (11.2) : auditée en partie 15 ; refonte en attente de validation des points de décision (15.7).

### 14.8 Correctif après le premier déploiement : la commande d'envoi unique lit le `.env`

À l'essai, la commande a refusé d'envoyer (« FLASK_SECRET_KEY est absente de l'environnement de ce processus ») et un contrôle de l'environnement de gunicorn répondait 0 pour les quatre variables. **Ce n'était pas une panne du site** : il tient ses variables du fichier `.env`, chargé en cours de route par `Flask/app_factory.py`, donc absentes de l'environnement initial du processus. Mes instructions de contrôle (14.3, étape 1) et le garde-fou de la commande se trompaient de source. La commande charge maintenant le `.env` comme le site avant de vérifier la clé (un `.env` n'écrase jamais l'environnement du service), et le contrôle de 14.3 lit le `.env`. Le garde-fou reste : sans clé, elle refuse d'envoyer et dit quoi faire. Test ajouté : le `.env` est lu avant le refus, et ne remplace jamais une variable déjà définie.

## 15. Signaux faibles : audit de la page `/weak-indicators/` et de ce qui l'alimente (7 octobre 2026)

Le périmètre proposé en 11.2 est validé (vue stratégique des avis aux voyageurs, couche d'exposition, corroboration, niveau par secteur calculé par écart à l'historique ; décisions ONU et institutionnelles dans un lot à part). L'utilisateur demande d'**auditer avant** et d'**en profiter pour compléter la fonction**. L'audit (15.1 à 15.8) ne modifie aucun code ; le lot 6a, réalisé ensuite, est décrit en 15.9.

Les mesures « du jour » ont été prises depuis le poste d'audit (réseau ouvert, adresse IP différente de celle du serveur) : elles disent ce que le code fait **avec le web tel qu'il est le 7 octobre**, pas ce que la production contient (voir 15.8).

### 15.1 La page aujourd'hui

- **Elle ne peut rien afficher.** Le gabarit `templates/weak_indicators.html` appelle `/api/weak-indicators/active` ; aucune route de ce nom n'existe. Le message d'erreur (« vérifiez weak_indicators_service.py ») désigne un fichier qui n'existe pas non plus.
- **Elle n'est dans aucun menu.** Seule l'IA conversationnelle d'Omega y renvoie (mots-clés « signaux », « faibles », « weak »). Un visiteur ne peut y arriver qu'en connaissant l'adresse.
- **Ses deux scripts ne sont jamais chargés** : `static/js/weak-indicators.js` (173 lignes) et `weak-indicators-unified.js` (214) attendent `/weak-indicators/api/dashboard`, route inexistante, et aucun gabarit ne les référence. `static/js/app.js` initialise un `SpectrumMonitorUI` sur ce chemin, mais n'est chargé que par `base.html`, pas par `base_emma.html` que la page étend.
- **Doublons** : `Flask/templates/` (15 gabarits, dont une copie de cette page) n'est pas servi (le dossier de gabarits est `templates/` à la racine) ; `Flask/routes.py`, marqué obsolète et jamais importé, déclare la même route.

### 15.2 Trois générations de code superposées

Le dépôt n'a conservé qu'un commit initial : on ne peut pas dater les étapes, seulement lire trois couches, ce qui explique les changements de structure et de finalité que vous mentionnez.

1. **Tableau SDR, voyage, marchés** (les deux scripts ci-dessus). Les tables SDR `weak_indicators_monitoring` et `weak_indicators_patterns` sont créées par les migrations mais **jamais écrites** (seul un comptage les lit, `sdr_database.py:352`).
2. **Liste générique de « signaux »** avec catégorie, sévérité, score, nombre de sources et panneau « Corroboration » (le gabarit actuel). Elle attend un `weak_indicators_service` et une table `weak_indicators` qui n'existent plus. Trois autres lecteurs attendent la même chose : la métrique Omega `weak_signals` (`omega_collector.py:237`), la pile « delta » (`delta_collector.py:219`) et la commande Telegram `/signals` (`telegram_bot.py:291`). **Les trois répondent 0 ou « base non disponible » en permanence.**
3. **Agrégats stratégiques réels**, apparus ailleurs et **jamais branchés sur la page** : signaux Investo-Meter (couverture médiatique par secteur, signaux macro structurels), avis aux voyageurs (graphe d'alliances de la théorie des jeux), concordance des votes de l'Assemblée générale.

### 15.3 Ce qui est réellement collecté

| Famille | Source et cadence | Stockage / historique | Lecteurs | État |
|---|---|---|---|---|
| Couverture médiatique par secteur (6 secteurs, mots-clés dans `articles`) | Investo, tâche horaire (`investo_tasks.py:69`) | Redis `investo:weak_signals`, 3 h, **aucun historique** | panneau Investo, briefing IA, vue secteur | marche ; niveau par comptage absolu (15.4, D6) |
| Macro structurel (écart de crédit BRI, REER, indice de stress) | même liste, `structural: True` | idem | idem | marche ; un seul pays remonté par type (D7) |
| Avis aux voyageurs (US, UK, FR, CA) | tâche quotidienne 6 h 15 (`scheduled_tasks.py:7011`) | Redis `travel:advisories:latest`, 25 h, **écrasé chaque jour** | Omega `travel_warnings`, Investo (5 % du risque pays), théorie des jeux | **dégradé** (D2, D3) |
| Votes de l'Assemblée générale (Voeten, annuel) | hebdomadaire, dimanche 5 h | Redis `un_votes:agreement_scores` | poids d'alliance (théorie des jeux) | marche ; repli = table de ~40 paires saisies à la main (« session 78 »), à étiqueter « estimation statique » si affichée |
| Sanctions OFAC / UE / ONU / DG Trésor | toutes les 4 h (`security_tasks.py:195`) | Redis `sec:sanctions:summary`, 6 h, **pas de comparaison entre deux collectes** | page Sécurité & Gouvernance | marche ; **la date d'inscription existe** (liste ONU : 1 010 entrées, 9 inscrites depuis 90 jours, 22 depuis un an, mesure du jour) |
| Autres : conflits (ACLED, UCDP, GDELT), alertes GDACS, anomalies marché (z robuste, partie 9), FIRMS | déjà en place | Redis | carte, Omega | utilisables comme **familles indépendantes** pour la corroboration |

Précision qui corrige mon constat de la partie 11 : **les décisions du Conseil de sécurité ne sont pas absentes** sous forme de liste de sanctions (inscriptions et dates). Ce qui manque, ce sont les **résolutions** et les **votes** du Conseil, et surtout la **détection du nouveau** (un diff entre deux collectes).

### 15.4 Défauts trouvés

| # | Gravité | Constat |
|---|---|---|
| D1 | haute | **Page morte** (15.1). |
| D2 | haute | **La collecte des avis aux voyageurs ne fonctionne plus que pour le Canada.** Mesure du jour en lançant les quatre collecteurs actuels : **États-Unis 0 pays** (la page HTML répond 403 ; l'API JSON officielle répond bien), **Royaume-Uni 0** (le balisage a changé : plus de classe `gem-c-document-list__item`, et la page n'affiche plus le niveau), **France 0** (la page n'est plus qu'un menu de sélection de pays : 4 liens), **Canada 158 pays sur 230**. Si la production se comporte de même, « le maximum des 4 émetteurs » est en réalité **un seul émetteur**. Le 403 américain peut tenir à l'adresse IP du poste d'audit ; les deux autres échecs viennent du balisage des sites, pas de l'IP. Le commentaire du code dit « US (JSON API) » alors que le code lit du HTML. |
| D3 | moyenne | **Résolution des noms de pays** : sur les 230 territoires du Canada, **71 ne sont pas reconnus** (Libéria, Lesotho, Maldives, Bahamas, Barbade, Belize, Guinée équatoriale, Cabo Verde, « Côte d'Ivoire (Ivory Coast) », « République démocratique du Congo (Kinshasa) »…) et **2 sont attribués à un autre pays** : Dominica → République dominicaine, Guinée-Bissau → Guinée (appariement par début de nom). |
| D4 | moyenne | **Aucun historique ni détection de changement** : la clé est écrasée chaque jour. « Qui a durci son avis hier » n'existe nulle part, alors que les sources le publient (Royaume-Uni : `change_history` daté ; Canada : `date-published` ; États-Unis : `Updated`). |
| D5 | moyenne | **Le « maximum » décide seul** : un émetteur à 3 ou 4 suffit à fixer le niveau du pays. Exemple réel du 7 octobre (cinq émetteurs lus correctement) : Colombie, États-Unis 3, Canada 2, Pays-Bas 2, Royaume-Uni 1, Allemagne 1 ; le maximum donne 65/100 à la composante « voyage » d'Investo, le consensus 35/100. Aucune notion d'**accord entre émetteurs**, et la direction émetteur → pays visé n'est lue par personne hors du graphe d'alliances. |
| D6 | moyenne | **Niveau Investo par comptage absolu** (plus de 8 articles en 3 jours = modéré, plus de 20 = élevé, plus de 50 = critique) : les six secteurs sont critiques ou élevés (constaté sur le serveur le 7 octobre). Un niveau permanent n'informe plus. |
| D7 | faible | `break` après le premier dépassement : **un seul** signal d'écart de crédit et **un seul** REER sont remontés, même si plusieurs pays dépassent le seuil (`service.py`, `_inject_structural_signals`). |
| D8 | faible | Les mises à jour d'arêtes du graphe d'alliances par les avis (`refresh_travel_advisories`) se font sur un `AllianceGraph()` neuf qui n'est **jamais sauvegardé** : l'indicateur « edges mises à jour » du journal ne correspond à aucun effet durable. Les scénarios lisent les avis par `data_bridge` (Redis), pas par ces arêtes. |
| D9 | faible | Métrique Omega `weak_signals` toujours 0, pile « delta » idem, Telegram `/signals` inopérante (15.2). |
| D10 | faible | **Code mort** : les deux scripts de la page ; cinq modules de voyage qu'aucun fichier n'importe (`travel_advisories_service.py`, `real_travel_advisories_service.py`, `travel_advisor.py`, `travel_advisories_manager.py` qui importe en plus un module inexistant, `real_travel_data.py`) ; `real_stock_data.py` ; le dossier `Flask/templates/`. |

### 15.5 Ce qui manque pour la finalité que vous décrivez

Votre exemple : « le pays A déconseille de se rendre dans le pays B ; conséquences possibles sur les échanges et les investissements ; une décision de l'ONU peut renforcer les autres signaux ». Pour que le logiciel le dise, il faut quatre briques ; **aucune n'existe aujourd'hui** :

1. **Une donnée d'avis fiable et datée, par émetteur et par pays** (D2, D3, D4).
2. **Le changement** : ce qui a bougé depuis hier, une semaine, un mois (D4). Un avis stable depuis des années est une information de fond ; un avis qui durcit est un signal.
3. **Le lien avec l'économie** : pour chaque pays visé, ce qu'il pèse. Il existe `COUNTRY_TO_MATERIALS` (23 pays, 18 matières, `fluxStrategiques/intelligence_crossover.py:27`) et les 7 secteurs matières d'Investo ; il n'existe **pas** de table de dépendances commerciales par pays hors matières. La page doit donc afficher une **exposition** (« ce pays pèse sur le cobalt, le cuivre… »), pas une prévision.
4. **La corroboration** : combien de familles **indépendantes** convergent sur un même pays ou secteur. Le fichier `corroboration_engine.py` n'y sert pas : c'est un comparateur de textes d'articles.

### 15.6 Conception proposée (lot 6a réalisé : 15.9 ; lots 6b et 6c à faire)

**A. Un jeu de données propre (lot 6a)**

- Remplacer les trois collecteurs HTML cassés par les **API officielles**, toutes vérifiées aujourd'hui (HTTP 200) :

  | Émetteur | Adresse | Contenu utile | Pays |
  |---|---|---|---|
  | États-Unis | `cadataapi.state.gov/api/TravelAdvisories` | « Level N » dans le titre, `Updated` ; **les codes de pays y sont du FIPS, pas de l'ISO** (voir 15.9.2) : rattachement par le nom | 219 |
  | Canada | `data.international.gc.ca/travel-voyage/index-alpha-eng.json` | `advisory-state` 0 à 3, **ISO2**, `date-published`, dernière mise à jour en clair | 230 |
  | Royaume-Uni | `gov.uk/api/content/foreign-travel-advice` + une requête par pays | `alert_status` (« éviter tout voyage / sauf essentiel », **pays entier ou partie**), `change_history` daté | 226 (23 s pour les 226 requêtes, 4 en parallèle) |
  | Allemagne (nouveau) | `auswaertiges-amt.de/opendata/travelwarning` | `warning`, `partialWarning`, **ISO2** | 200 |
  | Pays-Bas (nouveau) | `opendata.nederlandwereldwijd.nl/v2/…/traveladvice` | une fiche par pays, ISO alpha-3 ; le niveau est la couleur écrite dans le texte (vert, jaune, orange, rouge) ; 226 fiches toutes lisibles | 224 |

  La **France** n'offre plus de liste exploitable (menu de sélection de pays, une page par pays) ; décision du 7 octobre : on ne la récupère pas par ses pages. Ni Eurostat ni le portail de données européen ne publient d'avis aux voyageurs (15.9.1).
- **Échelle commune 1 à 4** comme aujourd'hui, avec un drapeau `partiel` (le Royaume-Uni, l'Allemagne, le Canada et les Pays-Bas distinguent « une partie du pays », qui ne relève pas le niveau national). Rattachement des pays : ISO alpha-2 donné par le Canada et l'Allemagne, ISO alpha-3 par les Pays-Bas, **nom du pays** pour les États-Unis (codes FIPS) et **nom de page** pour le Royaume-Uni ; tables statiques relues à la main (`advisory_geo.py`), une entrée inconnue est ignorée et comptée, jamais devinée.
- **Compatibilité** : la clé `travel:advisories:latest` garde sa forme (`risk_level`, `sources`, `details`) pour ne casser ni Omega, ni Investo, ni la théorie des jeux, et gagne `consensus_level` (deuxième niveau le plus élevé) et le nombre d'émetteurs à 3 ou plus.
- **Historique sans nouvelle table** : le dépôt a déjà `persist_indicator` / `get_indicator_history` (table PostgreSQL permanente `indicator_timeseries`). Un instantané quotidien (pays ayant au moins un avis ≥ 2, environ 100 pays, quelques dizaines de ko) suffit pour calculer les changements, sans migration.
- **Mesure du jour avec les cinq sources officielles** (échelle commune, relevé réel du 7 octobre, chiffres corrigés après la découverte des codes FIPS, 15.9.2) : **40 pays** déconseillés (niveau 3 ou plus) par au moins deux émetteurs ; **10 pays** déconseillés par tous les émetteurs qui les couvrent (Afghanistan, Biélorussie, Haïti, Iran, Mali, Niger, Russie, Soudan du Sud, Syrie, Yémen) ; **42 divergences fortes** (un émetteur à 3 ou 4, un autre à 1) : exactement la matière d'un signal faible (un émetteur durcit avant les autres) opposée à un fait établi (tous s'accordent).

**B. La page (lot 6b)** : reconstruite sur `base_emma.html`, traduite dans les 5 langues du site, lecture seule et publique comme `/investo-meter/api/weak-signals` (données publiques, mise en cache).

1. **Avis aux voyageurs, qui déconseille quoi** : tableau pays × émetteurs (pastilles de niveau), niveau de consensus, changements sur 7 et 30 jours, filtres par niveau minimum ; pays où les émetteurs divergent mis en évidence.
2. **Exposition** : pour un pays sélectionné, matières (`COUNTRY_TO_MATERIALS`), secteurs Investo concernés et son risque pays ; libellé « exposition », jamais « conséquence prévue ».
3. **Secteurs** : niveau calculé par **écart à la normale du secteur lui-même** (comptage sur 3 jours comparé aux fenêtres de 3 jours des 28 jours précédents, déjà dans la table `articles`, donc **sans stockage nouveau**), avec le comptage brut à côté.
4. **Corroboration** : « n familles sur m » par pays et par secteur, avec leur liste. Familles utilisables dès le premier lot : avis (au moins deux émetteurs durcissent), écart médiatique du secteur, macro structurel, anomalies de marché (par matière puis pays), conflits. La **définition de l'indépendance** est une limite à écrire sur la page : deux familles tirées des mêmes articles ne comptent pas pour deux.

**C. Plus tard** : décisions institutionnelles (lot à part, comme décidé) en s'appuyant sur ce qui existe déjà (dates d'inscription des listes de sanctions, diff entre deux collectes) ; résolutions du Conseil de sécurité et votes (source à choisir) ; France.

**D. Nettoyage (lot 6c)** : retrait du code mort listé en D10 (après vérification par recherche d'import, déjà faite aujourd'hui : aucun n'est importé). Commande Telegram `/signals` : la rebrancher sur les nouvelles données plutôt que la supprimer. Métrique Omega `weak_signals` et pile « delta » : **ne pas y toucher dans ce lot** (leur définition est à décider séparément).

### 15.7 Points de décision (réponses du 7 octobre)

1. **France** : **pas par ses pages** ; l'utilisateur propose de passer par Eurostat / les données européennes pour composer le groupe UE27. Constat (15.9.1) : ni Eurostat ni le portail européen n'ont de données d'avis ; le groupe UE est donc construit à partir des États membres qui publient un flux officiel lisible (Allemagne, Pays-Bas).
2. **Allemagne** : oui, en plus.
3. **Effet sur les risques existants** : consensus, avec un réglage fin pour ne pas briser l'équilibre. Mesuré en 15.9.3.
4. **Navigation** : onglet « SIGNAUX FAIBLES » dans la page SÉCU. (`/security-governance`, rapprochement sémantique) ; `/weak-indicators/` y redirigera (lot 6b).
5. **Familles de la corroboration** : les cinq (avis, écart médiatique du secteur, macro structurel, anomalies de marché, conflits).

### 15.8 À vérifier sur le serveur avant d'écrire le code

```bash
cd /var/www/geopol
.venv/bin/python - <<'PY'
from Flask.utils.redis_cache import redis_get
import collections
d = redis_get('travel:advisories:latest') or {}
c = collections.Counter(s for v in d.values() for s in v.get('sources', []))
print(len(d), 'pays ; émetteurs présents :', dict(c))
PY
journalctl -u <service Celery data/celery> --since "2 days ago" --no-pager | grep -E "Travel Advisory|ADVISORY" | tail -20
```

Résultat attendu si D2 est vrai en production : un seul émetteur (`CA`) dans le décompte, et des lignes « indisponible, retour vide » pour `US`, `UK` et `France MAE`.

**Résultat obtenu le 7 octobre** : `{'CA': 158}`, un seul émetteur sur quatre ; D2 est confirmé en production (le nombre de pays était lu « 8 » à la copie, pour 158 attendus : les chiffres de tête ont dû être coupés ; la répartition par émetteur ne laisse pas de doute).

### 15.9 Lot 6a : des avis aux voyageurs fiables, datés, avec consensus et historique (7 octobre 2026)

#### 15.9.1 L'Europe : ce qui existe et ce qui n'existe pas

La consigne était de remplacer la France par « Eurostat / les données européennes » pour composer le groupe UE27. Vérifié :

- **Eurostat** : le catalogue complet (1,9 Mo) ne contient aucun jeu d'avis aux voyageurs ; les entrées qui contiennent « travel » parlent de temps de trajet et de voyages aériens.
- **Portail de données européen** (data.europa.eu, cinq requêtes : « travel advice », « travel advisories », « travel warnings », « conseils aux voyageurs », « reisadvies ») : aucun jeu au niveau de l'Union (la protection consulaire est une compétence nationale). Il moissonne des jeux nationaux : les **Pays-Bas** (deux entrées) et, pour la France, une étude de 2023 (« Conseils aux voyageurs – étude sur de nouveaux usages ») dont les fichiers sont datés du 6 juin 2023. Je n'ai pas pu en vérifier le contenu : data.gouv.fr est inaccessible depuis le poste de travail de cette session. À tester depuis le serveur avant d'y compter.
- **Pays-Bas** : API ouverte officielle (`opendata.nederlandwereldwijd.nl`), 226 fiches, paginées par 200 ; le niveau est la couleur écrite dans le texte (« De kleurcode van het reisadvies voor Oekraïne is rood »). Sur les 226 fiches, les 226 donnent au moins une couleur (155 une seule, 46 deux, 25 trois : les consignes par région).

Le **groupe UE** est donc une **vue** construite sur les États membres qui publient un flux officiel lisible par machine (Allemagne, Pays-Bas pour commencer) : `eu: {members: {DE: 4, NL: 3}, n: 2, high: 2}` dans chaque pays. Ce n'est pas un émetteur de plus (il doublonnerait ses membres dans le consensus) et ce n'est pas une position de l'Union. D'autres États membres s'y ajoutent un par un dès qu'un flux officiel lisible existe.

#### 15.9.2 Découverte : les codes de pays américains ne sont pas de l'ISO

Pendant le prototype, les cartes d'avis de plusieurs pays contredisaient l'actualité. Cause : l'API américaine donne ses codes de pays en **FIPS 10-4** (une norme de renseignement américaine), pas en ISO 3166. Sur 214 pays, **128 ont un code différent de l'ISO**, et pire, beaucoup de ces codes sont des codes ISO valides **d'un autre pays** :

| Pays | Code américain | Ce que désigne ce code en ISO |
|---|---|---|
| Chine | CH | Suisse |
| Maroc | MO | Macao |
| Macao | MC | Monaco |
| Oman | MU | Maurice |
| Russie | RS | Serbie |
| Birmanie | BM | Bermudes |
| Israël | IS | Islande |
| Allemagne | GM | Gambie |
| Nigéria | NI | Nicaragua |
| Niger | NG | Nigéria |
| Singapour | SN | Sénégal |

C'est le « format qui varie selon les pays » que vous aviez déjà rencontré. **Mon prototype de 15.6 lisait ces codes comme de l'ISO** : l'avis américain sur la Russie était attribué à la Serbie, celui sur la Birmanie aux Bermudes. Les chiffres de 15.4 (D5) et 15.6 ont été corrigés ci-dessus. Le lot 6a rattache les avis américains **par le nom du pays**, jamais par ce code (`advisory_geo.py`) ; la même discipline vaut pour les autres : Royaume-Uni par nom de page (mon premier appariement automatique avait confondu la République démocratique du Congo avec le Congo, la Gambie avec le Gabon et la Turquie avec « TU » : les tables ont été relues une à une), Pays-Bas par ISO alpha-3, Canada et Allemagne par ISO alpha-2, avec rejet explicite des régions qui n'en sont pas (« PT-20 » Açores, « IC » Canaries).

#### 15.9.3 Réglage fin : le consensus garde l'équilibre

Chaque pays reçoit maintenant `risk_level` (maximum des émetteurs, sens inchangé), `consensus_level` (deuxième niveau le plus haut : celui qu'au moins deux émetteurs atteignent), `n_issuers`, `n_high` et le détail par émetteur. Omega et Investo lisent le **consensus** ; la théorie des jeux garde le maximum.

Mesure sur les cinq flux réels du 7 octobre, comparée à ce que la production calcule aujourd'hui avec le seul Canada :

| | Omega `travel_warnings` | Investo : pays dont la composante « voyage » change | Variation maximale d'un pays |
|---|---|---|---|
| Aujourd'hui (Canada seul) | 39 | n. a. | n. a. |
| Maximum des cinq émetteurs | 52 (+33 %) | 4 sur 51 | 1,5 point sur 100 |
| **Consensus** | **40 (+1)** | **1 sur 51** (le Canada lui-même, qui n'a plus d'avis « manquant ») | **0,5 point** |

Le consensus ne déplace donc presque rien à la mise en service : le compteur d'Omega passe de 39 à 40, et aucun pays d'Investo ne bouge de plus d'un demi-point. Le maximum aurait fait grimper le compteur d'Omega d'un tiers d'un coup, ce qui aurait été lu comme une crise.

#### 15.9.4 Ce qui a été fait

- **`travel_advisory_connector.py`** réécrit : cinq émetteurs par API officielle ; une fonction de normalisation par émetteur, sans réseau ; niveau **national** et consigne **partielle** séparés (une consigne limitée à une zone ne relève pas le niveau du pays) ; agrégat compatible avec l'ancien format ; **état par émetteur** (`travel:advisories:status` : réponse, périmé, pays non reconnus, erreur) ; un émetteur en panne ou qui renvoie moins de pays que son seuil (format changé) **garde ses derniers niveaux, marqués périmés, pendant 3 jours** puis disparaît ; si aucun émetteur ne répond, les clés existantes ne sont pas touchées.
- **`advisory_geo.py`** : tables de rattachement des pays, relues à la main (216 noms américains, 226 pages britanniques, 253 codes alpha-3).
- **Historique sans nouvelle table** : un instantané quotidien (pays ayant un niveau 2 ou plus, ou une consigne partielle) est écrit par `persist_indicator` dans la table permanente `indicator_timeseries`. À chaque relevé, les **changements sur 7 et 30 jours** (`travel:advisories:changes`) sont recalculés, émetteur par émetteur, **uniquement pour les émetteurs qui ont répondu les deux jours** : un émetteur ajouté ou revenu d'une panne ne produit pas de fausse vague de hausses. Si l'historique est trop court ou troué, la fenêtre est marquée incomplète (la page l'affichera).
- **Tâche Celery** `refresh_travel_advisories` réduite à l'appel du connecteur. Suppression de la mise à jour des arêtes du graphe d'alliances (D8) : elle s'appliquait à un graphe jamais sauvegardé.
- **Omega** (`count_advised_against`) et **Investo** (`travel_advisory_score`) lisent le consensus ; les deux retombent sur `risk_level` tant que la clé est encore dans l'ancien format.
- **Inchangés** : la clé `travel:advisories:latest` (mêmes noms de champs), la théorie des jeux (maximum), le Beat (6 h 15 chaque jour).

#### 15.9.5 Vérifications

- **68 tests nouveaux** (`Flask/modules/game_theory/tests/test_travel_advisories.py`), **hors ligne**, sur des extraits réels des cinq flux : tous les noms américains et toutes les pages britanniques reconnus ; le piège FIPS (la Chine reste la Chine) ; les couleurs néerlandaises (plusieurs couleurs : le niveau national est la plus basse, la plus haute devient le niveau régional) ; maximum contre consensus ; groupe UE ; instantané, différences, fenêtres complètes et incomplètes ; panne d'un émetteur (nouvelle tentative, niveaux périmés 3 jours, jamais plus) ; réponse tronquée tenue pour une panne ; relevé complet sur un stockage en mémoire, y compris le lendemain avec un émetteur en panne.
- **Relevé réel de bout en bout** contre les cinq API officielles : 24 secondes, 240 pays, **cinq émetteurs sur cinq**, 0 pays non reconnu hors les Açores canadiennes.
- **pytest** (`Flask/modules`, `Flask/economic`, `Flask/tasks`, `Flask/utils`) : **1 246 réussis** (1 178 sur la branche principale mesurée de la même façon), **28 échecs et 26 erreurs, la même liste de 54 tests que la branche principale** (aucun nouvel échec). Les chiffres des parties précédentes (30 échecs, 32 erreurs) étaient pris sans `bs4` installé.
- **Non vérifié ici** : le comportement sur la production (adresse IP du serveur : l'API américaine y répondra-t-elle ? l'état par émetteur le dira), l'écriture réelle dans `indicator_timeseries` sur PostgreSQL (le motif est celui des autres indicateurs ; en cas d'échec, la clé du jour reste écrite et seul l'historique manque).

#### 15.9.6 Mise en service et contrôle

`git pull`, puis **redémarrer gunicorn et les workers Celery** (le code d'Omega, d'Investo et de la tâche a changé). Le Beat n'est pas modifié. Pour ne pas attendre 6 h 15 :

```bash
cd /var/www/geopol && .venv/bin/python -c "from Flask.tasks.scheduled_tasks import refresh_travel_advisories as t; print(t.apply_async(queue='celery').id)"
journalctl --since "3 minutes ago" --no-pager | grep -E "Avis aux voyageurs|ADVISORY|Avis (US|CA|GB|DE|NL)"
.venv/bin/python - <<'PY'
from Flask.utils.redis_cache import redis_get
d = redis_get('travel:advisories:latest') or {}
s = (redis_get('travel:advisories:status') or {}).get('issuers', {})
print(len(d), 'pays')
for i, v in s.items():
    print(i, 'ok' if v['ok'] else ('PÉRIMÉ' if v['stale'] else 'EN PANNE'), v['count'], 'pays', v['error'] or '')
PY
```

Attendu : les cinq émetteurs `ok`, environ 240 pays. Un émetteur `EN PANNE` n'empêche rien : les autres alimentent la clé et l'état dit lequel manque. **Le compteur « pays » de la page d'accueil passe d'environ 158 à environ 240** : il compte les entrées de la clé, territoires compris (Anguilla, Aruba, Macao…). Il peut être limité aux États, au choix de l'utilisateur.

Les changements sur 7 et 30 jours se rempliront avec les jours : dès le deuxième relevé pour la fenêtre de 7 jours « incomplète », au bout de 7 jours pour qu'elle soit complète.

#### 15.9.7 Limites et ce qui reste

- **Lot 6b** : l'onglet « SIGNAUX FAIBLES » de la page SÉCU., l'exposition (`COUNTRY_TO_MATERIALS`, 23 pays), le niveau par secteur par écart à l'historique, la corroboration, la redirection de `/weak-indicators/`.
- **Lot 6c** : retrait du code mort (D10) ; commande Telegram `/signals`.
- **La France** reste absente des émetteurs ; seule piste : le jeu ouvert de 2023 (15.9.1), à tester depuis le serveur.
- **Les consignes partielles** (zones d'un pays) ne comptent ni dans le maximum ni dans le consensus : elles seront montrées à part sur la page. Le Royaume-Uni les déclare presque toujours sous la forme « parties du pays » ; son niveau national vaut donc 1 pour la plupart des pays qu'il déconseille en partie (Ukraine comprise).
- **Les niveaux ne sont pas strictement comparables** d'un émetteur à l'autre (le Canada a quatre échelons, l'Allemagne deux utiles, les Pays-Bas quatre couleurs) ; le consensus est un ordre de grandeur, pas une mesure.

## 16. Plan correctif : relations entre États, restrictions et biais de bloc (7 octobre 2026)

Le lot 6a (partie 15.9) a rendu la collecte des avis fiable ; l'utilisateur le juge, à raison, **insuffisant pour en faire un système de signaux faibles**. Quatre objections : (1) les cinq émetteurs sont du bloc occidental et s'accordent par construction, sans Chine, Russie ni sous-continent indien ; (2) les avis vont de pair avec les décisions de l'ONU, les interdictions et limitations de voyage ou de commerce, y compris **entre alliés** (guerre commerciale États-Unis–Canada) et **avec exceptions implicites** (uranium et titane russes non sanctionnés aux États-Unis) ; (3) des cartes interactives d'ambassades étaient envisagées comme source ; (4) un changement brutal d'alignement (accord de défense en discussion entre l'Iran, le Pakistan et l'Arabie saoudite) serait invisible faute de données. Cette partie vérifie chaque objection sur des données réelles, sonde les sources, et propose un plan. **Aucun code n'est modifié ici.**

### 16.1 Ce que montrent les données

**Objection 1 : confirmée et mesurée.** Sur les 240 pays du relevé réel du 7 octobre, part de pays où deux émetteurs donnent **exactement le même niveau** : États-Unis–Canada 82 %, Canada–Pays-Bas 77 %, Royaume-Uni–Allemagne 94 % ; à plus ou moins un niveau, de 82 % à 100 % selon les paires. Dans **188 pays sur 240**, aucun émetteur ne dépasse le niveau 2. Pour la Chine, l'Inde, le Pakistan, l'Arabie saoudite, la Turquie, le Brésil, les cinq émetteurs donnent entre 1 et 3 ; aucun ne représente un point de vue de ces pays. Le « consensus » de 15.9 mesure donc une **convergence de bloc**, pas une vérité : il garde l'équilibre des scores existants (ce pour quoi il a été choisi), mais il ne peut pas servir seul de signal faible.

**Objection 2 : confirmée par un exemple chiffré, avec une nuance.**
- Dans le flux officiel canadien du 7 octobre, **le Canada classe les États-Unis au niveau le plus bas** (état 0, « précautions de sécurité normales », dernière mise à jour du 1er octobre : un ouragan). Si le gouvernement canadien a durci son ton envers les États-Unis, **ce n'est pas dans le niveau d'avis** ; je n'ai pas retrouvé ce durcissement dans la source officielle aujourd'hui (il peut dater de 2025, être provincial ou passer par d'autres mesures : à documenter).
- La friction est en revanche **visible dans des sources structurées** : le Federal Register américain du **14 septembre 2026** contient au moins quatre documents présidentiels dont « Modifying the Scope of Products of Canada Subject to the Additional Duties Imposed To Offset… » et « Excluding Certain Canadian Products From Importation Into the United States in Response to… ». C'est exactement la couche « mesures commerciales entre alliés » qui manque.
- Les **exceptions implicites** (uranium, titane) ne sont dans aucune liste de sanctions par définition : elles se détectent en **croisant** les listes de mesures et les flux commerciaux (une marchandise visée par une rupture, mais dont les flux continuent).

**Objection 3 : les « cartes interactives » ne sont pas la bonne porte d'entrée, sauf cas particuliers.** Celle du site américain charge ses données depuis l'API JSON déjà utilisée par le lot 6a. Celle de la France est une **image** (cartes régionales en JPG) ; les fiches pays (environ 200 requêtes par jour) n'indiquent le niveau en toutes lettres que pour « formellement déconseillé » (rouge) : l'orange et le jaune ne sont pas dans un champ exploitable. Le Japon publie une page de niveaux 1 à 4 par pays et par région (`kiken_list.html`), exploitable.

**Objection 4 : détectable en principe, à construire.** Test sur GDELT (fichiers d'événements ouverts, toutes les 15 minutes, environ 100 Ko compressés chacun) : 3 jours téléchargés en 11 secondes (19,7 Mo), 56 699 événements bilatéraux, agrégés par couple de pays. Exemple, Pakistan vers Arabie saoudite, en événements pondérés par heure : 11,5 le 4 octobre (demi-journée), 22 le 5, 18 le 6, 7 le 7 (demi-journée). **Trois jours ne font pas une base** : ce test prouve la **faisabilité** (volume, lecture, codes d'événements), pas la **qualité de la détection**, qui demande 30 à 90 jours d'historique. Même jour, l'ONU (flux « paix et sécurité ») titre : « In Islamabad, Guterres calls for end to US-Iran conflict » (6 octobre) : le cadre régional que vous décrivez est visible dans les sources ouvertes.

### 16.2 Principe : passer d'une liste d'avis à un graphe de relations dirigées

Une relation est un couple **A → B** (A agit à l'égard de B) avec des couches typées, chacune datée et sourcée :

| Couche | Exemple | Sources |
|---|---|---|
| Avis aux voyageurs | A déconseille B | les cinq émetteurs de 6a, plus Japon, Chine (rappels), Nouvelle-Zélande, Australie, France (partielle) |
| Mesures commerciales | droits de douane, interdictions d'importation, contrôles à l'exportation | Federal Register (États-Unis), carte des sanctions de l'UE, événements GDELT « embargo, boycott, sanctions » |
| Sanctions et interdictions de voyage | listes de personnes et d'entités | OFAC (déjà là), UE, Royaume-Uni, Canada, ONU |
| Décisions de l'ONU | résolutions du Conseil de sécurité, votes | flux de l'ONU, bibliothèque numérique (votes), concordance de l'Assemblée générale (déjà là) |
| Événements diplomatiques | accords signés, ambassadeurs rappelés, visites, rupture de relations | GDELT (codes CAMEO), flux des ministères |
| Exposition | dépendance commerciale, transferts d'armes | Comtrade, `COUNTRY_TO_MATERIALS` (déjà là), SIPRI |

Un **détecteur de bascule** compare chaque couple et chaque couche à son historique (écart robuste sur 90 jours) et ne signale qu'avec **au moins deux familles qui convergent** (une rafale d'événements de presse seule ne suffit pas).

### 16.3 Sources sondées le 7 octobre 2026 (depuis le poste de travail de cette session)

| Source | Apport | Accès | Résultat du test | Limites |
|---|---|---|---|---|
| **Federal Register** (`federalregister.gov/api/v1`) | décrets, proclamations, droits de douane, règles du Bureau de l'industrie et de la sécurité, ordonnances de refus | libre, sans clé | JSON, 200 ; 67 documents contiennent « Canada tariffs » depuis le 1er juillet | recherche en texte intégral (bruit à filtrer par type et agence) |
| **Carte des sanctions de l'UE** (`sanctionsmap.eu/api/v1/regime`) | 55 régimes (36 UE, 11 ONU et UE, 8 ONU), mesures (gel, embargo sur les armes, interdiction d'entrée, restrictions d'importation et d'exportation), actes EUR-Lex, date de dernière modification | libre, sans clé | JSON 397 Ko, 200 | type de mesure codé par numéro : table de correspondance à établir |
| **Liste des sanctions du Royaume-Uni** (`sanctionslist.fcdo.gov.uk`) | 6 368 désignations datées, régime, indicateurs (gel, embargo) | libre | XML 22 Mo, 200 ; **37 désignations en 30 jours, 101 en 90, dernière le 2 octobre** | dates au format jj/mm/aaaa |
| **Liste du Canada** (mesures économiques spéciales) | 5 707 inscriptions avec pays et date | libre | XML 2,9 Mo, 200 ; 24 inscriptions en 90 jours, 598 sur la Russie sur un an | pays en texte bilingue |
| **GDELT 2.0** (`data.gdeltproject.org/gdeltv2`) | événements par couple de pays : accords, coopération militaire, embargos, ton | libre, sans clé, à citer | 3 jours = 19,7 Mo, 11 s | presse indexée surtout occidentale ; bruit de codage ; **codes pays des acteurs (CAMEO, proches de l'ISO alpha-3) différents des codes des lieux (FIPS)** |
| **Flux « paix et sécurité » de l'ONU** (`news.un.org`) | décisions et communiqués datés | libre | RSS, 30 éléments, 200 | texte libre : pays à extraire |
| **Liste des résolutions du Conseil de sécurité** (`main.un.org`) | numéro, date, objet | libre | 200, mais **une seule ligne lue** (S/RES/2812, 14 janvier 2026) : page à étudier | page incomplète ou dynamique |
| **Bibliothèque numérique de l'ONU** (votes, CSV) | votes par État sur chaque résolution | libre | **bloquée par un anti-robot depuis ce poste (réponse 202 vide)** | à tester depuis le serveur |
| **Comtrade (aperçu public)** | flux commerciaux bilatéraux annuels | sans clé | 200 ; Canada vers États-Unis 2024 : 434 milliards de dollars | annuel, décalage d'un an ; plafond par requête à vérifier |
| **Banque mondiale** | indicateurs macro | sans clé | 200 | pas de bilatéral |
| **FMI, direction des échanges** | commerce bilatéral mensuel | sans clé | **injoignable (000)** | abandonné |
| **Chine, rappels de sécurité** (`cs.mfa.gov.cn/aqtx/`) | « Rappels de sécurité » : « éviter de se rendre au Japon » (**26 mars 2026**, après l'intrusion d'un militaire japonais à l'ambassade de Chine à Tokyo le 24 mars, selon le texte de l'avis) et sa version du Nouvel An lunaire (26 janvier 2026), Iran, Afghanistan, frontière Tadjikistan–Afghanistan (14 septembre 2026), Eswatini, Palaos (prudence), RDC, Venezuela | libre | HTML statique, 15 par page, 200 | texte libre en chinois : niveau déduit des formules (« 暂勿前往 » ne pas se rendre pour l'instant, « 谨慎 » prudence, « 加强安全防范 » vigilance), table des pays en chinois à établir ; **la date de la liste et de l'adresse n'est pas fiable** (sept avis anciens republiés le même jour, 21 juillet 2026) : lire « 发布时间 » (heure de publication) dans chaque page |
| **Japon** (`anzen.mofa.go.jp/kiken_list.html`, flux RSS) | niveaux 1 à 4 par pays et par région ; flux des nouveautés (aujourd'hui : attaque des Houthis contre l'Arabie saoudite) | libre | HTML + RSS, 200 | texte en japonais ; table des pays à établir |
| **Nouvelle-Zélande** (`safetravel.govt.nz`) | niveaux par destination | libre | 200 (pages par destination) | une requête par pays |
| **Australie** (`smartraveller.gov.au/destinations-export`) | niveaux 1 à 4, 179 destinations (d'après la documentation) | libre | **injoignable depuis ce poste** | à tester depuis le serveur |
| **France** (fiches par pays) | « formellement déconseillé » (rouge) | libre | 200 ; niveau lisible pour le seul rouge | orange et jaune absents ; cartes en image |
| **Inde** (`mea.gov.in/travel-advisories`), **Corée** (`0404.go.kr`), **MOFCOM**, **portail juridique russe** | avis, notes, annonces | libre | Inde et MOFCOM : page dynamique, rien d'exploitable en l'état ; Corée injoignable ; portail russe joignable, non étudié | à étudier |
| **Russie, avis aux voyageurs** | néant : le ministère déclare ne **déconseiller aucun pays** (interview Interfax) | | | **l'absence d'avis n'est pas l'absence de risque** ; le signal passe par les mesures et les communiqués |
| **Global Trade Alert** | 85 000 mesures commerciales depuis 2008 | **API à forfaits** | non testée | écartée, sauf accès gratuit à vérifier |
| **SIPRI, embargos sur les armes** | embargos de l'ONU et de l'UE depuis 1998 | libre | page 200, export à vérifier | faible fréquence |

**Réponse à la question « existe-t-il une API gratuite de type open government ? »** Il n'y a pas d'API unique, mais **quatre sont de vraies API ouvertes, sans clé, vérifiées** : le Federal Register, la carte des sanctions de l'UE, les listes de sanctions du Royaume-Uni et du Canada. S'y ajoutent GDELT (fichiers) et l'aperçu de Comtrade. C'est l'ensemble qui couvre la demande, pas une seule source.

### 16.4 Corriger le biais : méthode

1. **Mesurer et afficher la couverture** : chaque indicateur dit par quels groupes d'émetteurs il est « vu ». Un pays non couvert est affiché « non couvert », jamais « niveau 1 ».
2. **Consensus par groupe, puis divergence entre groupes** (au lieu d'une moyenne unique) : « l'Occident déconseille, la Chine ne dit rien » est le signal, pas son aplatissement.
3. **Groupes non fixés à la main si possible** : issus de la concordance des votes à l'Assemblée générale (jeu déjà chargé, repli de 40 paires saisies à la main s'il manque). À défaut, **liste éditable et documentée** (OTAN, UE, BRICS+, OCS, Ligue arabe, Union africaine, ASEAN, CELAC), un pays pouvant appartenir à plusieurs.
4. **Des actes plutôt que des paroles** pour les États qui n'émettent pas d'avis (Russie, Golfe) : on compte leurs mesures, restrictions d'entrée, contre-sanctions, rappels d'ambassadeurs.
5. **Détecter l'exception** : croiser les mesures par marchandise et les flux commerciaux (uranium, titane) pour faire apparaître « flux persistants malgré rupture ».

### 16.5 Plan par lots

| Lot | Contenu | Valeur | Effort | Risque |
|---|---|---|---|---|
| **6b-1 Mesures d'État** | Federal Register (décrets, droits de douane, contrôles à l'exportation), carte des sanctions de l'UE, listes du Royaume-Uni et du Canada, OFAC (déjà là) : mesures dirigées A → B, datées, avec différence quotidienne | très haute (guerre commerciale, embargos, interdictions) | moyen | faible (API stables) |
| **6b-2 Relations bilatérales** | ingestion GDELT toutes les heures, agrégats journaliers par couple (accords, coopération militaire, embargo, ton), rattrapage de 90 jours, détecteur de bascule | haute (alliances qui bougent) | moyen à fort | moyen (bruit : corroboration obligatoire) |
| **6b-3 Émetteurs hors bloc** | Japon (niveaux), Chine (rappels datés, niveau déduit), Nouvelle-Zélande, Australie si joignable depuis le serveur, France (rouge seulement) | haute pour le biais | moyen | moyen (formats fragiles : état par source, tests sur extraits réels) |
| **6b-4 Décisions de l'ONU** | flux de l'ONU, résolutions du Conseil de sécurité, votes (bibliothèque numérique si joignable) | moyenne | moyen | moyen (accès) |
| **6b-5 Page** | onglet « SIGNAUX FAIBLES » de la page SÉCU. : matrice émetteur → cible, mesures et bascules, couverture par groupe, exposition, niveau des secteurs, corroboration | la livraison visible | fort | faible |
| **6c** | nettoyage du code mort, commande Telegram | faible | faible | faible |

Ordre conseillé : **6b-1, puis 6b-2** (elles répondent à vos objections 2 et 4), puis **6b-3**, puis **6b-4**, puis la page. La page s'enrichit lot après lot ; une première version peut sortir après 6b-1 et 6b-2.

### 16.6 Critères de réussite (quatre cas à reproduire)

1. **États-Unis et Canada** : le système liste les documents présidentiels du 14 septembre 2026, un mouvement des événements entre les deux pays, **et** le niveau 1 de l'avis canadien : la contradiction est montrée, pas gommée.
2. **Iran, Pakistan, Arabie saoudite** : un écart par rapport à l'historique sur les trois couples, avec au moins une source d'une autre famille (flux de l'ONU, flux d'un ministère), signalé « bascule possible », jamais « accord conclu ».
3. **Uranium et titane russes** : mesures de l'UE et des États-Unis face aux flux annuels de Comtrade : « flux persistants malgré rupture ».
4. **Chine vers Japon** : l'avis chinois du 26 mars 2026 apparaît dans la matrice émetteur → cible **avec sa vraie date** (celle de la page, pas celle de la liste), à côté de l'avis japonais sur la Chine.

### 16.7 Limites, à écrire sur la page

- Aucune source n'est neutre : GDELT reflète la presse indexée ; les listes de sanctions reflètent les États qui les publient ; les rappels chinois sont lus par formules, donc approximatifs.
- Un pic d'événements n'est **pas** un accord signé. Il n'existe pas de source structurée pour les accords de défense en négociation : on détecte des rafales et on corrobore, on ne conclut pas.
- Licences à respecter : GDELT (gratuit, à citer), Federal Register (domaine public), listes britannique et canadienne (licences de gouvernement ouvert), Comtrade (conditions d'usage).
- Trois sources injoignables depuis ce poste (Australie, bibliothèque de l'ONU, Corée) : à tester depuis le serveur avant d'y compter.

### 16.8 Points de décision

1. **Groupes de pays** : issus des votes de l'ONU (recommandé, avec repli sur une liste éditable) ou liste éditable seule ?
2. **Stockage** : une table PostgreSQL `relation_events` (couple, type, date, source, résumé, lien ; recommandé, car il faut interroger par couple et par période) ou l'historique JSON déjà utilisé en 6a ?
3. **Périmètre** : une soixantaine de pays-clés pour GDELT (recommandé : bruit et volume maîtrisés) ou tous les pays ?
4. **Ordre** : celui de 16.5, ou la page d'abord avec 6b-1 seul ?
5. **France** : rouge seulement (partiel), ou rien ?

## 17. Lot 6b-1 : mesures d'État (7 octobre 2026)

### 17.1 Les réponses de l'utilisateur et ce que j'en fais

| Point | Décision | Suite donnée |
|---|---|---|
| Groupes de pays | issus des votes de l'ONU | lot 6b-5 : la concordance déjà chargée (`un_votes_connector`) sert à former les groupes ; accessibilité du jeu à tester depuis le serveur |
| Stockage | table PostgreSQL ; « on n'échappera pas au JSON sérialisé pour le RAG » | **fait** : `relation_events` (charge utile en JSONB), `rag_document` (texte lisible + JSON sérialisé), nouveau domaine `relations` de l'index RAG |
| Périmètre GDELT | une soixantaine de pays-clés (G20 + émergents), **à condition de données récupérables régulièrement et stables** ; « GDELT migre ses adresses vers des API payantes » ; ACLED (clé enregistrée) en renfort ou en remplacement | voir 17.2 |
| Ordre | celui de 16.5 | suivi : 6b-1 ici, 6b-2 ensuite |
| France (« rouge seulement ou rien ») | question mal posée, laissée à mon choix | **rouge seulement**, marqué « partiel », lot 6b-3 : mieux vaut une donnée partielle étiquetée que pas de donnée |

### 17.2 GDELT : ce qui est payant et ce qui ne l'est pas (vérifié aujourd'hui)

- Les **fichiers d'événements ouverts** (`data.gdeltproject.org/gdeltv2/`, un fichier toutes les 15 minutes) répondent aujourd'hui : le dernier fichier lu datait de 16 h 30 UTC, et trois jours se téléchargent en 11 secondes. Ce qui est **payant**, c'est « GDELT Cloud » (API structurée, forfaits de 49 à 1 999 dollars par mois) : ce n'est pas ce que le plan utilise.
- L'**API de documents** (`api.gdeltproject.org`) est limitée en débit (réponse 429 à l'essai) : le plan ne s'y appuie pas.
- Le lot 6b-2 lira donc **uniquement les fichiers ouverts**, avec un **contrôle de fraîcheur** (si le dernier fichier a plus de quelques heures, l'état de la source passe en panne et la page l'affiche) : la même discipline que l'état par émetteur du lot 6a.
- **ACLED** (clés déjà enregistrées, connecteurs présents dans `security_governance`) couvre la **violence politique et les manifestations** : c'est un bon renfort de la famille « conflits », pas un remplaçant pour les **accords, visites et ruptures diplomatiques**, que ACLED n'enregistre pas. Pour ces dernières, le repli est le flux de l'ONU et les flux RSS des ministères (analyseur RSS du projet).

### 17.3 Ce qui a été construit

Module `Flask/modules/relations/` :

- **`model.py`** : `RelationEvent` (source, identifiant dans la source, famille `trade`/`sanction`/`travel`, nature, sens `tighten`/`ease`/`neutral`, acteur, cible, intensité 1 à 4, date, titre, résumé, lien, charge utile). Un texte officiel qui vise plusieurs pays donne **une ligne par pays** ; `*` = mesure générale ou thématique.
- **`countries.py`** : reconnaissance des pays dans un texte libre anglais (le plus long nom l'emporte : « Papua New Guinea », « South Sudan » ; « Georgia » l'État américain et « New Mexico » ne sont pas des pays ; adjectifs « Canadian », « Iranian »… ; le groupe « EU »).
- **`store.py`** : `PgStore` (table `relation_events`, clé d'unicité `(source, identifiant, acteur, cible)`, index par date, par couple et par famille) et `MemoryStore`, de même interface.
- **Cinq collecteurs** (`collectors/`) : Federal Register (documents présidentiels, BIS, USTR, Département d'État), actions de l'OFAC (page « Recent Actions »), carte des sanctions de l'UE, liste britannique, liste canadienne.
- **`runner.py`** : relevé complet, **état par source** (`ok`, nombre lu, écarté, nouveau, `suspect` si rien n'a été lu, durée), publié dans Redis `relations:status`. Une source en panne n'arrête pas les autres. Au premier passage, rattrapage de 180 à 365 jours ; ensuite depuis le dernier événement connu, avec recouvrement (7 ou 14 jours).
- **`routes.py`** : `GET /relations/api/events`, `/relations/api/pairs`, `/relations/api/status` (lecture seule, publique comme les autres données ouvertes ; paramètres invalides ignorés ; plafonds ; erreur générique sans détail).
- **Tâche Celery** `geopol.relations.collect_state_measures` (file `data`, **deux fois par jour, 6 h 40 et 18 h 40 UTC**), sans contexte d'application.
- **RAG** : domaine `relations` dans l'indexeur (reprise incrémentale par identifiant), dans la liste des réindexations incrémentales et dans le routeur (questions sur les sanctions, droits de douane, embargos, gels d'avoirs, guerre commerciale).

Règles de lecture, par source :

| Source | Événement | Sens et intensité |
|---|---|---|
| Federal Register | un acte par pays nommé dans le titre ou le résumé, sinon `*` ; fêtes nationales, collectes d'information, quotas courants et règles courantes d'exportation sans pays sont écartés | droits de douane nouveaux 3, modification 3, suspension ou exclusion de droits (assouplit) 2, interdiction d'importer 4, états d'urgence 2 ou 3, restriction d'entrée 3, ordonnances de refus d'exportation 3, demandes d'avis 1 |
| OFAC | un événement par pays ou programme nommé dans l'intitulé de l'action | désignations (durcit) 3, radiations et licences générales (assouplit) 2 ; alertes, questions fréquentes et mises à jour d'inscriptions écartées |
| Carte des sanctions de l'UE | un événement par régime modifié dans l'année ; le contenu de la modification n'est pas dans l'API : sens « neutre » | restrictions sur des biens ou services = embargo sectoriel 4 ; embargo sur les armes 3 ; gel d'avoirs et interdiction d'admission 3 |
| Liste britannique | un événement par régime et par jour de désignation (et non par personne) | durcit, 3 |
| Liste canadienne | un événement par pays ou régime et par jour d'inscription | durcit, 3 |

### 17.4 Résultat sur les sources réelles (relevé complet du 7 octobre, base PostgreSQL 16 locale)

| Source | Lus | Écartés | Événements |
|---|---|---|---|
| Federal Register | 349 | 251 | 109 |
| OFAC | 99 actions | 12 | 126 |
| Carte des sanctions de l'UE | 55 régimes | 20 (non modifiés dans l'année) | 35 |
| Liste britannique | 850 désignations | 0 | 42 |
| Liste canadienne | 646 inscriptions | 0 | 14 |

**326 événements** en 103 secondes (dont 98 pour l'OFAC, dont le site est lent : 5 secondes par page au rattrapage ; l'incrémental ne lit que deux pages). Un **second passage** ne crée **aucun doublon** et prend 15 secondes. Répartition : 249 sanctions, 76 mesures commerciales, 1 restriction d'entrée ; 181 durcissent, 86 sont neutres, 59 assouplissent ; acteurs : États-Unis 235, Royaume-Uni 42, UE 34, Canada 14, ONU 1.

**Le cas d'école des États-Unis vers le Canada, tel que la base le restitue** (cible `CA`, depuis avril) :

| Date | Nature | Sens | Intensité | Acte |
|---|---|---|---|---|
| 23 juillet 2026 | droits de douane | durcit | 3 (trois actes) | « Imposing Additional Duties To Offset Canadian Discrimination Against the Commerce of the United States… » |
| 24 août 2026 | droits de douane | assouplit | 2 | « Temporary Suspension of Additional Duties To Offset Canadian Discrimination… » |
| 14 septembre 2026 | interdiction d'importer | durcit | 4 (trois actes) | « Excluding Certain Canadian Products From Importation Into the United States in Response to Continued Discrimination… » |
| 14 septembre 2026 | droits de douane | neutre | 3 (deux actes) | « Modifying the Scope of Products of Canada Subject to the Additional Duties… » |
| 5 octobre 2026 | consultation | neutre | 1 | demande d'avis et audience sur le fonctionnement de l'accord Canada–États-Unis–Mexique |

La séquence (imposition, suspension, durcissement, ajustements, consultation) est celle que vous décriviez ; elle n'apparaissait nulle part dans les niveaux d'avis aux voyageurs.

### 17.5 Vérifications

- **113 tests** hors ligne (`Flask/modules/relations/tests/`), sur des **extraits réels** des cinq sources : reconnaissance des pays, classification de 21 actes réels et de 10 actes écartés, pagination et fenêtres, regroupement par régime et par jour, état par source, API, document RAG, extraction incrémentale du RAG, routeur, garde-fous XML (document avec entités ou trop gros refusé). **25 de ces tests tournent en parallèle sur une vraie base PostgreSQL** (variable `RELATIONS_TEST_DATABASE_URL`, hors CI) : cet essai a trouvé une erreur de conversion des dates, corrigée.
- **pytest** (`Flask/modules`, `Flask/economic`, `Flask/tasks`, `Flask/utils`) : **1 359 réussis** (1 246 avant ce lot), **la même liste de 54 échecs et erreurs que la branche principale**.
- **Non vérifié ici** : l'exécution de la tâche par Celery et Beat en production ; PostgreSQL de production (le motif `CREATE TABLE IF NOT EXISTS` est celui déjà utilisé pour `indicator_timeseries`) ; l'indexation RAG réelle (le service d'embeddings et FAISS sont absents de ce poste ; seule l'extraction et le formatage des documents sont testés).

### 17.6 Mise en service et contrôle

`git pull`, puis redémarrer **gunicorn**, les **workers Celery** (le worker de la file `data` exécute la tâche) et **Beat**. La table est créée au premier accès. Pour ne pas attendre 6 h 40 :

```bash
cd /var/www/geopol && .venv/bin/python -c "from Flask.tasks.relations_tasks import collect_state_measures as t; print(t.apply_async(queue='data').id)"
journalctl --since "5 minutes ago" --no-pager | grep -E "RELATIONS"
curl -s https://geopolanalytics.fr/relations/api/status | python3 -m json.tool | head -40
curl -s "https://geopolanalytics.fr/relations/api/events?actor=US&target=CA&days=120" | python3 -m json.tool | head -40
```

Attendu : les cinq sources `ok`, environ 300 événements au premier passage (le rattrapage dure environ deux minutes), aucune source `suspect`. La réindexation du RAG pour le nouveau domaine : `from Flask.tasks.rag_tasks import reindex_domains; reindex_domains.apply_async(kwargs={'domains': ['relations'], 'force': True}, queue='slow')`.

### 17.7 Limites et ce qui reste

- **Le Canada vers les États-Unis est absent** : les contre-mesures canadiennes (décrets de surtaxe) ne sont dans aucune des cinq sources. Le flux RSS de la Gazette du Canada ne liste que les numéros (un élément par parution) ; les pages de numéro sont joignables, mais leur table des textes n'est pas encore lue. Piste : pages de la partie II, et page des contre-mesures du ministère des Finances (lot 6b-1 bis).
- **L'OFAC** : le titre d'une action donne les programmes, pas les personnes ni le détail ; le détail est dans la page de l'action (le lien est conservé).
- **La carte des sanctions de l'UE** dit qu'un régime a été modifié, pas comment : sens « neutre ».
- **Les listes britannique et canadienne** ne donnent pas les radiations : seules les inscriptions apparaissent.
- La classification des actes américains repose sur leurs titres et résumés : quelques actes hors sujet peuvent passer et quelques actes pertinents peuvent être écartés ; les règles sont dans `federal_register.classify` et couvertes par des cas réels.
- Rien n'est encore montré à l'utilisateur : la page (lot 6b-5) viendra après les relations bilatérales (6b-2).


## 18. Prospective : Trade-Bot et détentions de dette souveraine (7 octobre 2026)

Note de cadrage écrite après la fusion du lot 6b-1, sur une remarque de l'utilisateur : les signaux faibles (avis aux voyageurs, mesures d'État) doivent être lisibles par le Trade-Bot, et ils se croisent avec le chantier prévu de cartographie des détentions de dette souveraine. Aucun code n'est modifié ici.

### 18.1 Trade-Bot : ce que dit le code (lu, non modifié)

- Le Trade-Bot lit Redis à travers un contrat par clé (`Flask/modules/tradebot/cache_contract.py`, `CACHE_CONTRACTS` : âge maximal, criticité, champs attendus). Une clé **non déclarée** est lue sans contrôle de fraîcheur : toute clé nouvelle doit donc recevoir son contrat avant d'être lue.
- Les avis aux voyageurs sont déjà dans Redis (`travel:advisories:*`, lot 6a). Les mesures d'État ne sont, pour l'instant, publiées que par `relations:status` (les événements sont dans PostgreSQL).
- Le moteur de décision v2 (`engine_v2.py`) est pur : il ne lit ni Redis ni PostgreSQL. Les entrées sont rassemblées par `v2_inputs.py`, en z-scores par couche, avec un minimum de couches disponibles. La composante géopolitique d'un actif (`geo_z`) vient de `components.geopolitical`. **Non lu à ce jour** : le lien actif → pays par lequel ce `geo_z` se rattache aux pays ; c'est le point de branchement à vérifier.

### 18.2 Ce que cela demande (petit, à faire avec le lot 6b-2)

1. Une clé de synthèse compacte `relations:summary:latest` (par pays et par couche : nombre de mesures de durcissement et d'assouplissement sur 7 et 30 jours ; paires en bascule), écrite par la tâche de collecte.
2. Les contrats correspondants dans `CACHE_CONTRACTS` (non critiques ; âge maximal à fixer d'après la cadence de la tâche : deux passages par jour pour les mesures, quotidien pour les avis aux voyageurs, avec la même tolérance de 3 jours que l'état par émetteur).
3. Un premier branchement **en observation seule** : les valeurs sont archivées avec les lectures brutes du scan, sans influencer les décisions, jusqu'à ce que leur comportement soit vu sur quelques semaines. Pondération ensuite, séparément (réglage fin pour ne pas déséquilibrer le moteur).
4. La couche `finance` ouverte dans le schéma de `relation_events` (voir 18.4).

### 18.3 Sources de détention de dette, sondées le 7 octobre 2026 (depuis le poste de travail de cette session)

| Source | État du sondage |
|---|---|
| Trésor américain, TIC, `slt_table5.txt` (détenteurs étrangers de titres du Trésor, par pays, mensuel) | Joignable sans clé ; **à jour de juillet 2026**, environ 35 pays |
| TIC, ancien fichier `mfh.txt` | Joignable, mais **le fichier reçu s'arrête à janvier 2023** : ne pas l'utiliser |
| TIC, `mfhhis01.csv` (historique) | Joignable (98 Ko), non examiné en détail |
| API SDMX du FMI (`api.imf.org`) | Joignable ; la liste des flux contient l'IIP ; un flux bilatéral de dette détenue par pays **non trouvé** à ce stade |
| API de la BCE (`data-api.ecb.europa.eu`) | Joignable (courbe des taux obtenue) |
| Banque de France Webstat | Connecteur déjà dans le système (`bdf_webstat.py`, séries TEC et taux directeurs) ; séries de dette détenue par les non-résidents **non vérifiées** |
| FRED | Connecteur présent (`fred.py`) ; clé nécessaire, **non testé** ici |
| Agence France Trésor | Injoignable depuis ce poste ; à tester depuis le serveur |
| BIS (statistiques bancaires territoriales) | Un essai avec une clé de requête supposée a renvoyé 404 : **pas une conclusion** |

Relevé TIC (milliards de dollars, titres du Trésor américain détenus, fin de mois) :

| Pays | Janvier 2026 | Juillet 2026 |
|---|---|---|
| Japon | 1 225,3 (pic de février : 1 239,3) | 1 103,9 |
| Royaume-Uni | 879,8 | 998,3 |
| Chine continentale | 695,3 | 618,0 |

Précautions : les chiffres sont comptés **selon le pays de dépôt**, pas selon le propriétaire final (la Belgique, le Luxembourg, les îles Caïmans et le Royaume-Uni sont aussi des places de conservation ; la Chine y est probablement sous-estimée) ; le décalage de publication est de six à sept semaines. Une vraie matrice « qui détient la dette de qui » n'est établie que pour les États-Unis ; pour la France et les autres émetteurs on aura plutôt la part détenue par les non-résidents. La carte sera donc asymétrique, et la page devra le dire.

### 18.4 Croisement avec les signaux faibles

- **Pas de nouvelle table** : un événement de couche `finance` (par exemple « la Chine réduit de 2 % en un mois sa détention de titres du Trésor américain ») entre dans `relation_events` avec le détenteur pour acteur, l'émetteur pour cible, une sévérité tirée d'un z-score, les montants dans la charge utile. API, RAG et synthèse Redis sont communs.
- **Famille de corroboration « macro structurel »** (une des cinq familles du détecteur de bascules, 16.4) : un désengagement de dette précédant ou accompagnant une friction diplomatique ou commerciale rend une bascule plus crédible.
- **Indicateur dérivé** : dépendance × friction par paire d'États (l'un détient beaucoup de la dette de l'autre pendant que les mesures se durcissent).

### 18.5 Ordre retenu

Lot 6b-2 inchangé, avec les ajouts de 18.2 ; chantier « dette » après le lot 6b-5, par TIC d'abord (un fichier mensuel), puis Banque de France, FRED et FMI selon ce qui est joignable depuis le serveur.

## 19. Lot 6b-2 : relations bilatérales (fichiers ouverts de GDELT) et détecteur de bascule (7 octobre 2026)

### 19.1 Point de départ et décisions

Contrôles de production rapportés par l'utilisateur après la fusion de la PR 45 : les avis aux voyageurs sont « opérationnels » ; `/relations/api/events?actor=US&target=CA&days=120` rend 10 événements (le texte de consultation du 5 octobre, identifiant 76, et les documents du 14 septembre en tête), observés le 7 octobre à 19 h 54 : la collecte des mesures d'État fonctionne en production. L'utilisateur valide l'ordre de 18.5 : lot 6b-2 inchangé, avec les ajouts de 18.2 ; chantier « dette » plus tard.

| Point | Décision | Réalisation |
|---|---|---|
| GDELT | fichiers ouverts seulement (17.2), avec contrôle de fraîcheur | `gdelt_events.py`, `gdelt_runner.py` |
| Périmètre | une soixantaine de pays-clés, liste éditable | 66 pays (`scope.py`) : G20, Moyen-Orient, Asie du Sud et centrale, Asie de l'Est et du Sud-Est, Europe et voisinage, Afrique, Amériques |
| Rattrapage | 90 jours | automatique (15 jours par passage horaire) et accéléré (`gdelt_backfill`) |
| Détecteur | écart à l'historique, corroboration obligatoire | `bilateral_shift.py`, `shift_runner.py` |
| Trade-Bot | clé Redis de synthèse, contrat de cache, lecture en observation seule | 18.2 : fait (19.6) |
| Couche `finance` | ouverte dans le schéma | `model.py` : couches `diplomacy` et `finance`, natures `advisory`, `bilateral_shift`, `holdings_change` |
| Avis aux voyageurs | leurs changements deviennent des événements de relation | `advisory_events.py` (19.3) |

### 19.2 GDELT : ce que les 48 premières heures réelles ont appris (193 fichiers, 236 479 lignes)

- **L'adresse de `lastupdate.txt` est en « http » et redirige (301) vers « https »** : les fichiers se lisent directement en HTTPS.
- **193 fichiers en 34 secondes** avec 8 lectures en parallèle ; les 193 répondent. Un fichier d'un quart d'heure pèse en moyenne 78 Ko compressé (15 Mo pour les 193 fichiers) ; celui de 18 h, 94 Ko compressé et 0,58 Mo décompressé.
- **Les fichiers sont datés en avance sur l'horloge du poste d'essai** : à 18 h 06 d'horloge locale, le fichier daté 18 h 15 existait déjà (le nom est peut-être l'heure de fin du quart d'heure, ou l'horloge du poste est décalée ; on n'a pas tranché). L'âge calculé peut donc être négatif : il est ramené à zéro.
- **Date d'événement trompeuse** : 1,1 % des lignes portent une date d'événement vieille de 7 ou de 30 jours (un fichier du 7 octobre 2026 contient des événements datés de 2016, repris d'archives). Elles sont écartées ; la journée d'un événement est la date d'AJOUT (celle du nom du fichier), jamais la date supposée de l'événement.
- **Codes de pays** : 55 803 lignes sur 236 479 ont deux pays ; 14 875 sont intérieures. Des codes de région (EUR, AFR, WST, NMR, SEA, SAS, WAF, ASA, PGS, MEA, LAM, CAS, SAF, CRB) occupent la place d'un pays : jamais devinés. TMP (Timor oriental, 31 lignes) n'est pas un code ISO, et PSE (3 741 lignes) désigne la Palestine ; GZA, WSB, ROM, ZAR et YUG sont des codes CAMEO documentés, non vus dans l'échantillon, ajoutés par précaution.
- **Répétitions** : dans les pays-clés, 44 % des lignes (11 887 sur 26 885) sont le même article, le même couple et la même famille de faits sous un autre identifiant d'événement : comptées une fois par jour.
- **Un jour est recalculé en entier** à chaque lecture (suppression puis insertion dans une transaction, avec un verrou par jour : le passage horaire et le rattrapage peuvent se chevaucher sans erreur de clé) : pas de compteur à incrémenter, relire ne peut rien compter deux fois ; la couverture du jour (fichiers lus sur fichiers attendus, dont ceux absents côté GDELT — HTTP 404 — et ceux en erreur) est enregistrée avec lui, et le détecteur écarte les jours couverts à moins de 90 %.
- **Empreinte du périmètre** : chaque jour porte l'empreinte (`scope_signature`) des pays suivis, de la limite de date, des codes de faits suivis et d'une version d'agrégation. Ajouter un pays ou changer une règle change l'empreinte : les jours calculés avec l'ancienne sont relus par le rattrapage (15 par passage) et **ignorés par le détecteur en attendant** ; sans cela, les couples du pays ajouté auraient eu un historique de zéros et fait de fausses rafales.

### 19.3 Ce qui a été construit

- `Flask/modules/relations/scope.py` : pays-clés, traduction des codes GDELT, codes de faits suivis (accords 057, coopération économique 061 et militaire 062, renseignement 064, intentions 031, ruptures 161, 163, 164, 166, 172…).
- `gdelt_events.py` : lecture des fichiers, filtres, dédoublonnage, agrégat journalier par couple dirigé (événements, mentions, somme de l'échelle de Goldstein, somme du ton, quatre classes, compteurs de codes). Archives refusées au-delà de 150 Mo décompressés.
- `daily_store.py` : tables `relation_daily` (jour, acteur, cible) et `relation_daily_coverage` (une ligne par jour) ; version mémoire de même interface.
- `gdelt_runner.py` : plan de lecture (aujourd'hui, hier, puis jusqu'à 15 jours manquants ou mal couverts, 3 relectures au plus), fraîcheur (« ok » jusqu'à 90 minutes, « late » jusqu'à 6 h, « stale » au-delà, qui met la source en panne), état publié dans `relations:gdelt:status`.
- `advisory_events.py` : chaque changement d'avis aux voyageurs entre deux relevés quotidiens devient un événement (couche `travel`, nature `advisory`, acteur = émetteur, cible = pays) ; l'historique entier est rejoué à chaque relevé (sans doublon) ; un trou de plus de 5 jours dans l'historique n'est pas comparé ; appelé par la tâche quotidienne de 6 h 15 sans jamais la faire échouer.
- `bilateral_shift.py` et `shift_runner.py` : le détecteur (19.5), la synthèse Redis et les candidats.
- Tâches Celery (file `data`) : `geopol.relations.collect_gdelt` (toutes les heures à :25 : lecture, puis détecteur, puis synthèse) et `geopol.relations.gdelt_backfill` (rattrapage accéléré, 25 minutes au plus par exécution, se relance seul 8 fois au plus).
- API : `/relations/api/daily` (série journalière d'un couple dirigé avec ton, Goldstein, part de coopération ; un jour mal couvert est rendu `valid: false`), `/relations/api/summary` (synthèse et candidats avec leurs dates), `/relations/api/status` (ajoute l'état de GDELT).
- RAG : le sens miroir d'une bascule n'est pas indexé (même fait) ; mots du routeur ajoutés.

### 19.4 Résultat sur les données réelles

- **Rattrapage de 90 jours** (91 jours en base, du 9 juillet au 7 octobre) : 88 jours lus en 175,6 secondes, **8 714 fichiers attendus, 8 714 lus, aucun absent, aucune erreur** ; 87 292 lignes journalières, 3 664 couples dirigés (1 888 non dirigés), 22 Mo avec les index. Un jour se lit en 2 secondes environ.
- Exemple, 6 octobre 2026 : 117 328 lignes lues, 7 458 gardées, 1 089 couples dirigés ; États-Unis → Iran : 214 événements.
- **Exemple de ce que montre la série** : États-Unis–Canada, médiane de 186 événements par jour ; creux de week-end (78 un samedi, 264 un jeudi) ; pic du 24 au 26 août (447, 686, 486 événements), au moment de la suspension du 24 août relevée en 6b-1.

### 19.5 Le détecteur : méthode, réglage, cas d'étude

Principe : voir l'en-tête de `bilateral_shift.py`. Un couple non dirigé ; quatre mesures (volume, coopération, rupture, ton) ; écart robuste (médiane et MAD) de la fenêtre de 7 jours aux 60 fenêtres glissantes précédentes, **en logarithme** ; persistance (au moins 3 des 5 derniers jours) ; seuil z ≥ 3,5 ; jours mal couverts exclus ; couples évalués seulement si leur médiane hebdomadaire atteint 14 événements (343 couples le 6 octobre).

**Réglage sur 19 jours d'essai réels** (il faut 60 fenêtres d'historique avant le jour évalué) :

| Version | Écarts GDELT par jour | Remarque |
|---|---|---|
| Fenêtre de 3 jours, écart robuste sur les comptages bruts | environ 40 (de 24 à 73) | inexploitable : creux de week-end, queue lourde, un même fait repris par vingt journaux |
| Fenêtre de 7 jours, logarithme, persistance | environ 12 (de 8 à 16) | retenue |

**Corroboration** (familles indépendantes de GDELT) : mesures d'État du couple et changements d'avis aux voyageurs dans les 21 jours, de même sens (un durcissement corrobore un durcissement ; un écart de volume, sans sens, accepte toute mesure orientée ou de gravité 3 et plus). Sur les 19 jours d'essai avec les 185 mesures réelles de la base locale : **226 écarts, 7 jours-écarts corroborés, soit 2 débuts distincts** (Cuba–États-Unis, ton, le 20 septembre, avec les désignations de l'OFAC ; États-Unis–Venezuela, volume, le 21 septembre, avec une licence générale). Seuls les écarts corroborés deviennent des événements (couche `diplomacy`, nature `bilateral_shift`, lecture « bascule possible », gravité 2 ou 3, deux lignes miroirs) ; les autres restent des candidats (`relations:candidates:latest`, 40 au plus).

**Les cas d'étude de 16.6 :**
- *États-Unis et Canada* : aucun écart GDELT du 15 septembre au 6 octobre (le conflit commercial est déjà dans l'historique de 60 jours) ; le système ne prétend pas voir une bascule. Les documents du 14 septembre se lisent dans les mesures (6b-1), la série journalière dans `/api/daily`, l'avis canadien actuel dans les avis (6a) : la contradiction se lit en croisant ces trois sorties, la page (6b-5) la montrera.
- *Iran, Pakistan, Arabie saoudite* : **aucun écart conjoint sur les trois couples**. Iran–Arabie saoudite : écart de ruptures du 16 au 18 septembre (z = 4,7), sans corroboration ; Iran–Pakistan : dégradation du ton du 14 au 16 septembre (début le 14), sans corroboration. Un accord de défense en négociation n'a pas de source structurée ; la corroboration par l'ONU (6b-4) et par un ministère (6b-3) n'existe pas encore : **ce cas ne peut pas aboutir à une « bascule possible » avant ces lots**, il reste candidat.
- *Un écart marqué non corroboré, à titre d'exemple* : Émirats arabes unis–Israël, volume : 1 161 événements sur 7 jours contre une médiane de 29 (z = 9,3), depuis le 28 septembre ; aucune mesure d'État ni changement d'avis du couple dans les 21 jours : candidat, pas événement. Le système ne dit rien de plus que « la presse indexée en parle quarante fois plus que d'habitude ».

### 19.6 Trade-Bot : observation seule

- Clé `relations:summary:latest` (écrite à chaque passage horaire, recalculée même si GDELT est en panne, avec l'état de GDELT dedans) : par pays, mesures durcissantes subies sur 7 et 30 jours (`against_7d`, `against_30d`), émises (`by_30d`), assouplissantes (`eased_30d`), bascules corroborées (`shifts_30d`), gravité maximale ; paires en bascule ; `computed_at`. Taille réelle : 1,7 Ko ; candidats : 3,2 Ko.
- **Contrat de cache** déclaré (`cache_contract.py`) : 3 heures, non critique, champ `countries` de type dictionnaire.
- La clé **n'est pas ajoutée** à `REDIS_KEYS` (elle entrerait dans le ratio de santé du scan) : `v2_inputs.relations_reading` la lit explicitement et rend `None` si elle est absente, périmée ou de schéma inattendu (jamais une valeur neutre). La lecture est **archivée avec les lectures brutes** du scan (`tradebot_v2_observations.readings -> 'relations'`) ; elle **n'alimente aucune conviction** (un test le vérifie) : la pondération sera décidée après quelques semaines d'observations.
- Reste à lire avant de pondérer : le lien actif → pays par lequel `geo_z` se rattache aux pays (non lu à ce jour).

### 19.7 Vérifications

- Tests : lecture GDELT et filtres 21 ; stockage, plan, empreinte, passage, API 34 (dont 2 qui ne tournent que sur PostgreSQL : remplacement d'un jour et écritures concurrentes) ; événements d'avis 10 ; détecteur 26 ; passage du détecteur et synthèse 13 ; tâches Celery 6 ; Trade-Bot 7 ; RAG et routeur 2. Le module Relations compte 225 tests hors base et 233 avec un vrai PostgreSQL 16 (tous réussis). Contrôle par mutation : quatre règles du détecteur (persistance, plancher absolu, éligibilité, sens de la corroboration) et le verrou par jour ont été retirés ou modifiés un à un ; chaque modification fait échouer un test (pour l'une, le test ne le faisait pas : il a été renforcé).
- Suite complète (`Flask/modules`, `Flask/economic`, `Flask/tasks`, `Flask/utils`) : **1 486 réussis ; 54 échecs et erreurs, dont la liste (identifiants de test) est identique, ligne à ligne, à celle de la branche principale** : aucun nouvel échec. Ces 54 sont préexistants (même liste sur la branche principale) ; ils n'ont pas été diagnostiqués un à un dans ce lot.
- Passage complet réel contre PostgreSQL : lecture de 2 jours puis détecteur en 11,6 secondes ; 14 écarts au 6 octobre, 0 corroboré.
- Lint (erreurs de syntaxe, imports inutiles) et bandit propres sur le code nouveau.

### 19.8 Mise en service et contrôle

`git pull`, puis redémarrer **gunicorn**, les **workers Celery** (file `data`) et **Beat**. La table est créée au premier accès. La fenêtre de 90 jours se constitue seule en 6 passages horaires ; pour ne pas attendre :

```bash
cd /var/www/geopol && .venv/bin/python -c "from Flask.tasks.relations_tasks import gdelt_backfill as t; print(t.apply_async(kwargs={'days': 90}, queue='data').id)"
journalctl --since "10 minutes ago" --no-pager | grep -E "GDELT|RELATIONS"
curl -s https://geopolanalytics.fr/relations/api/status | python3 -m json.tool | grep -A 14 '"gdelt"'
curl -s "https://geopolanalytics.fr/relations/api/daily?actor=US&target=CA&days=30" | python3 -m json.tool | head -30
curl -s https://geopolanalytics.fr/relations/api/summary | python3 -m json.tool | head -30
redis-cli get relations:summary:latest | head -c 400; echo
```

Attendu : `gdelt.ok` vrai, `freshness.level` « ok », `window.days_valid` à 90 après le rattrapage (environ 3 minutes) ; la série États-Unis → Canada compte 30 jours, `valid: true`, de l'ordre de 100 à 600 événements par jour ; la synthèse porte un `computed_at` de moins d'une heure. Les événements d'avis aux voyageurs (`/relations/api/events?layers=travel&kinds=advisory`) n'apparaissent qu'à partir du prochain relevé quotidien de 6 h 15 et seulement s'il y a eu un changement depuis la veille. Côté Trade-Bot, après le prochain scan périodique : `SELECT readings->'relations' FROM tradebot_v2_observations ORDER BY id DESC LIMIT 1;`.

### 19.9 Limites et ce qui reste

- **Non vérifié ici** : l'exécution par Celery et Beat en production ; l'écriture dans le PostgreSQL de production ; le comportement de GDELT depuis l'adresse du serveur (le poste d'essai a lu 8 714 fichiers sans une erreur) ; la lecture par le Trade-Bot d'une vraie clé Redis (testée avec un faux Redis et le lecteur de contrat réel).
- **Corroboration limitée à deux familles** (mesures d'État, avis aux voyageurs). Manquent : décisions de l'ONU (6b-4), émetteurs hors bloc (6b-3), détentions de dette (chantier dette, 18), anomalies de marché, conflits datés. Un niveau mensuel de conflit (ACLED) n'est pas un changement et ne corrobore rien ; il pourra servir de contexte.
- **Taux de corroboration bas** (2 débuts en 19 jours d'essai) : voulu, mais le réglage se jugera sur plusieurs semaines de production avec les avis aux voyageurs enregistrés (aucun changement d'avis n'était encore enregistré dans la base d'essai).
- **GDELT reflète la presse indexée** (surtout anglophone) : un écart de volume mesure l'attention des journaux, pas un acte ; un couple peu couvert (médiane hebdomadaire sous 14) n'est pas évalué. 343 couples sur 1 888 le sont.
- **Gravité maximale 3** : « bascule possible » n'est jamais une gravité 4.
- La page (6b-5) n'existe pas encore : tout est lisible par l'API et par le RAG.

## 20. Lot 6b-3 : quatre émetteurs d'avis de plus, dont un seul hors du bloc occidental (7 octobre 2026)

### 20.1 Ce qui est fait, et ce que le lot ne peut pas faire

Quatre émetteurs rejoignent les cinq du lot 6a (États-Unis, Canada, Royaume-Uni, Allemagne, Pays-Bas) : **Nouvelle-Zélande, Japon, Chine, France**. Honnêtement : **un seul est hors du bloc occidental, la Chine**. Le Japon, la Nouvelle-Zélande et la France sont des alliés de ce bloc ; ils élargissent l'échantillon mais ne le diversifient pas. La Russie ne publie pas d'avis de ce type, l'Inde n'a pas de format lisible, et l'Australie n'est joignable ni depuis le poste d'essai ni depuis le serveur (20.8). La mesure du « biais de bloc » du plan 16 progresse donc d'un cran, pas plus ; elle ne sera complète qu'avec les décisions de l'ONU (6b-4) et un émetteur de plus (la Corée du Sud, `0404.go.kr`, répondait lors des essais, à étudier).

| Émetteur | Source lue (7 octobre 2026) | Ce que la source donne | Lecture retenue |
|---|---|---|---|
| NZ | `safetravel.govt.nz/destinations` (JSON dans un attribut HTML) | niveau 1 à 4 par pays | échelle commune telle quelle ; 222 pays |
| JP | `anzen.mofa.go.jp/kiken_list.html` | quatre niveaux japonais, par pays, avec la zone visée | 1→2, 2→3, 3→4, 4→4 ; niveau **national** seulement si la mention vise le pays entier (« 全土 », « …発出地域以外の… »), sinon consigne partielle ; 205 pays, dont 75 à consigne partielle |
| CN | `cs.mfa.gov.cn/gyls/lsgz/lsyj/` (liste des rappels de sécurité) | des rappels datés, jamais « retirés » | niveau déduit de la formule du titre (暂勿前往 = 4, 避免前往 = 3, 谨慎前往 = 2) ; rappel en vigueur un an (hypothèse, documentée) ; 10 pays |
| FR | une fiche par pays, onglet « Sécurité » (`diplomatie.gouv.fr/fr/information-par-pays/<pays>/conseils-aux-voyageurs-securite`) | de la prose ; seul le rouge se lit | territoire entier rouge = 4 ; zones rouges seulement = consigne partielle ; 13 territoires entiers, 58 pays à zones rouges |

**Couverture** (nouvelle notion, `advisory_common.py`) : ce que dit l'absence d'un pays dans les données d'un émetteur. `full` (US, CA, GB, DE, NL, JP, NZ) : absent = niveau 1. `events` (CN) : absent = aucun rappel en vigueur, pas « niveau 1 ». `red_only` (FR) : absent = inconnu. Un émetteur qui n'est pas `full` ne vote dans un consensus qu'à partir du niveau 2 : la Chine n'a jamais dit « précautions normales » pour la Suisse, la France ne dit « jaune » nulle part.

### 20.2 Choix de conception qui comptent

- **Les champs historiques ne bougent pas.** `risk_level`, `consensus_level`, `n_issuers`, `sources`, `details` restent calculés sur les cinq émetteurs de base ; Omega, Investo, la théorie des jeux et les routes du cœur lisent donc exactement ce qu'ils lisaient. Les neuf émetteurs sont dans `issuers` (par pays) et dans un bloc **`extended`** (`risk_level`, `consensus_level`, `n_issuers`, `n_high`). Le **changement de base du consensus n'est pas fait** : c'est la décision de l'utilisateur, avec les chiffres de 20.4.
- **Lecture en parallèle** des neuf émetteurs : 21 secondes au total depuis le poste d'essai (la France, 191 pages lues par groupes de quatre, est la plus lente). Limites de la tâche portées à 840 s (douce) et 900 s (dure), verrou de 900 s.
- **Un émetteur qui disparaît d'un relevé n'a pas « baissé »** : un rappel chinois qui sort de la fenêtre d'un an ne produit aucun événement ; la France qui ne classe plus un pays en rouge produit l'événement `lapsed` (« n'est plus formellement déconseillé », gravité = niveau précédent, assouplissement, **niveau actuel non écrit** car illisible).
- **Pas de fausse vague à l'arrivée** : les nouveaux émetteurs ne sont comparés qu'à partir du jour où ils ont répondu deux jours de suite (règle de 6a). Conséquence : le rappel chinois du 26 mars sur le Japon (20.5) n'existe pas dans les événements de relation ; il est dans `issuers`.

### 20.3 Tables de correspondance et pièges réels (vérifiés sur les pages)

- **Japon** : 205 codes du ministère (pas des indicatifs téléphoniques) ; 226 (Hawaï, non souverain) et 298 volontairement absents. Piège : « バロチスタン州全域 » ou « …自治州全土 » est une région, pas le pays. La règle regarde le suffixe de subdivision (県州省市郡区島) et le nom du pays ; le Tadjikistan est au niveau 2 avec une zone au niveau 4, pas au niveau 4. L'entrée japonaise « Israël、Palestine » est attribuée à Israël seulement. Pakistan : niveau national 1 + zones 4, parce que le texte énumère des provinces sans écrire « pays entier ».
- **Chine** : la liste `lsyj` donne la vraie date de publication ; l'autre liste (`lsbh/aqtx`) republie en bloc d'anciens rappels sous une même date (piège évité). « 伊朗周边地区 » (les abords de l'Iran) ne vise pas l'Iran ; « 伊朗及周边地区 » vise le pays entier et ses abords ; le nom « 中国 » (les citoyens chinois) n'est jamais le pays visé.
- **France** : 202 noms de fiches ; 12 sans onglet « Sécurité » lisible (Hong Kong, Macao, Groenland, Vatican, micro-États du Pacifique…) = absents, pas une panne ; en dessous de 75 % de fiches lisibles ou de 5 territoires entiers rouges, la lecture est refusée (format probablement changé). **Deux faux positifs réels trouvés sur les 191 pages et corrigés** : le Guyana (« formellement déconseillé de se déplacer à pied une fois la nuit tombée » : consigne de conduite, pas zone rouge) et la Lituanie (« … Kaliningrad, en Russie (zone rouge) » : le rouge est russe). Auparavant déjà : la Géorgie (phrase sur la Russie) et la République centrafricaine (« … ou déconseillée sauf raison impérative »).
- **Pays absents des tables** : aucun, vérifié nom par nom sur les listes réelles (JP 205/205, FR 202/202, NZ 222 dont 1 non reconnu).

### 20.4 Étalonnage : ce que changerait la bascule du consensus sur les neuf émetteurs

Relevé réel du 7 octobre 2026 (neuf émetteurs répondent, 239 pays) ; calcul avec les vraies fonctions d'agrégation d'Omega (`count_advised_against`) et d'Investo (`TRAVEL_RISK_SCORE`) :

| Base du consensus | Pays à consensus ≥ 3 (compteur Omega) | Répartition des niveaux 1 / 2 / 3 / 4 |
|---|---|---|
| **Base actuelle (5 émetteurs)** | **40** | 105 / 94 / 18 / 22 |
| Base + Chine seule | 40 | identique (aucun pays ne change) |
| **Les neuf émetteurs** | **42** (+5 %) | 99 / 98 / 18 / 24 |
| Maximum, base actuelle (à titre de repère, plus utilisé) | 52 | 84 / 103 / 26 / 26 |
| Maximum, neuf émetteurs | 56 | 80 / 103 / 27 / 29 |

Sur les neuf émetteurs, **10 pays changent de niveau de consensus, tous à la hausse, aucun à la baisse** : Albanie, Géorgie, Kazakhstan, Ouzbékistan, Kosovo et Zambie (1→2), Guinée-Bissau et Pakistan (2→3), Tchad et Venezuela (3→4). **Investo** : 3 des 39 pays qu'il suit sont touchés (Kazakhstan et Ouzbékistan, composante de 10 à 35 ; Venezuela, de 65 à 95), soit au plus **+1,5 point** sur le risque pays (Venezuela : 30 points de composante × 5 %). **Omega** : +2 sur le compteur (40 → 42).

Lecture : la bascule serait **sans danger pour l'équilibre** (effet de l'ordre de la précision), mais **sans grand gain non plus** : l'effet vient du Japon, de la Nouvelle-Zélande et de la France (alliés), pas de la Chine, qui ne change aucun consensus. La recommandation est de **ne pas basculer maintenant**, de laisser `extended` s'accumuler quelques semaines et de décider avec la page (6b-5). **Décision de l'utilisateur (7 octobre 2026) : pas de bascule pour l'instant**, `extended` s'accumule quelques semaines, décision avec la page (6b-5). La méthodologie publique (`templates/methodology.html`, section « Multi-Source Collection », sous-section sur les avis aux voyageurs) l'indique, avec les chiffres ci-dessus ; si la base change un jour, la date y sera consignée et la série d'avant tenue pour discontinue.

### 20.5 Ce que la Chine apporte réellement : des écarts avec le consensus occidental

Rappels chinois en vigueur au 7 octobre 2026, comparés à la base occidentale :

| Pays | Chine (date du rappel) | Consensus de la base actuelle (US, CA, GB, DE, NL) |
|---|---|---|
| **Japon** | **3** (26 mars 2026) | **1** (aucun des cinq ne déconseille) |
| **Eswatini** | **4** (25 août 2026) | 2 |
| Palaos | 2 (19 août 2026) | 1 |
| Afghanistan, Iran, Mali | 4 | 4 (accord) |
| Burundi, Venezuela | 2 | 3 (la Chine est plus souple) |
| RDC | 2, zones | 4 (la Chine est plus souple) |
| Tadjikistan | 1, zones | 2 |

L'écart sur le Japon est le seul qui se lise comme un fait diplomatique (un rappel aux ressortissants chinois de ne pas aller au Japon, daté) ; il est visible dans `travel:advisories:latest['JP']['issuers']['CN']`. Les autres écarts sont des niveaux d'avis, pas des actes. **France, rouge seulement** : les 13 territoires entiers (Afghanistan, Biélorussie, Burkina Faso, Corée du Nord, Haïti, Iran, Mali, Niger, Russie, Soudan, Syrie, Ukraine, Yémen) sont aussi rouges pour la base ; la France n'ajoute donc aucun pays au niveau 4, elle confirme.

### 20.6 Vérifications

- **Tests** : 85 nouveaux hors ligne (`test_travel_advisories_ext.py`), plus 3 pour les événements d'avis sur des **extraits réels** des quatre sources (79 Ko, 94 Ko, 4 Ko et 169 Ko, ce dernier découpé en 40 fiches) : tables, pièges ci-dessus, pages tronquées ou au format changé (refus, jamais lecture vide), vote par couverture, champs historiques intacts, événements (`lapsed`, expiration chinoise, régional), relevé à neuf émetteurs avec un émetteur en panne. Les tests existants de 6a (68) passent avec neuf émetteurs ; **`-W error`** : aucune alerte.
- **Contrôle par mutation** (12 modifications du code, une à une) : vote des couverts partiels au niveau 1 ; événement sur expiration chinoise ; `lapsed` jamais produit ; filtre « autre pays » du français ; exceptions du français ignorées ; règle du suffixe japonais ; niveaux japonais décalés ; abords chinois non retranchés ; abords chinois pris pour des cibles ; fenêtre chinoise ignorée ; consigne de conduite prise pour une zone rouge ; rouge d'un voisin pris pour celui du pays. **Les douze font échouer au moins un test** ; deux ne le faisaient pas au premier passage (suffixe japonais, abords chinois) : les tests ont été renforcés avec le texte réel du Tadjikistan et un titre sans autre mention.
- **Suite complète** (`Flask/modules`, `Flask/economic`, `Flask/tasks`, `Flask/utils`) : **1 565 réussis** (dans les dossiers touchés, `Flask/modules/relations` et `game_theory/tests` : 380 réussis contre 292 sur la branche principale, soit les 88 tests de ce lot), **28 échecs et 26 erreurs, la liste de 54 identifiants identique à celle de la branche principale** : aucun nouvel échec.
- **Relevé réel de bout en bout** depuis le poste d'essai : neuf émetteurs sur neuf, 21 secondes ; flake8 et bandit propres sur le code nouveau (les alertes de `scheduled_tasks.py` préexistent).

### 20.7 Mise en service et contrôle

`git pull`, puis redémarrer **gunicorn et les workers Celery** (le code de la tâche a changé) et **Beat** (limites de la tâche). Pour ne pas attendre 6 h 15 :

```bash
cd /var/www/geopol && .venv/bin/python -c "from Flask.tasks.scheduled_tasks import refresh_travel_advisories as t; print(t.apply_async(queue='celery').id)"
journalctl --since "3 minutes ago" --no-pager | grep -E "Avis aux voyageurs|ADVISORY|Avis (US|CA|GB|DE|NL|JP|NZ|CN|FR)"
.venv/bin/python - <<'PY'
from Flask.utils.redis_cache import redis_get
d = redis_get('travel:advisories:latest') or {}
s = (redis_get('travel:advisories:status') or {}).get('issuers', {})
print(len(d), 'pays')
for i, v in s.items():
    print(i, v.get('coverage'), 'ok' if v['ok'] else ('PÉRIMÉ' if v['stale'] else 'EN PANNE'), v['count'], 'pays', v['error'] or '')
e = (d.get('JP') or {})
print('Japon :', e.get('consensus_level'), e.get('extended'), {k: v['level'] for k, v in (e.get('issuers') or {}).items()})
PY
```

Attendu : **neuf émetteurs `ok`** ; environ 240 pays ; JP ≈ 205, NZ ≈ 222, CN ≈ 10, FR ≈ 70 ; pour le Japon, `consensus_level` 1 et `issuers` contenant `CN` au niveau 3. Un émetteur en panne ne bloque rien : l'état dit lequel manque. **À surveiller** : le site de la France depuis l'adresse du serveur (191 pages en 20 secondes environ ; un blocage se verra à `FR` en panne ou périmé)  ; les quatre sources répondent 200 depuis le poste d'essai avec l'en-tête du connecteur (`GeopolAnalytics/1.0`), sans en-tête de navigateur.

### 20.8 Limites et ce qui reste

- **Australie : abandonnée (essai du 7 octobre 2026).** `smartraveller.gov.au/destinations-export` n'est joignable ni depuis le poste d'essai (expiration de délai, comme `dfat.gov.au`) ni depuis le serveur de production : sur le serveur, `curl: (92) HTTP/2 stream 1 was not closed cleanly: INTERNAL_ERROR`, puis le même échec (code 0, aucun octet) en HTTP/1.1 comme en HTTP/2 avec un en-tête de navigateur. Le site accepte la connexion et coupe la requête (probablement un pare-feu applicatif). Contourner cela serait fragile, et l'Australie, alliée du bloc occidental, n'apporterait pas de diversité de bloc (20.4) : **pas de normaliseur**. À reprendre seulement si un jeu de données ouvert officiel est trouvé.
- **France : prose, donc fragile.** Un changement de rédaction peut faire disparaître un rouge (le garde-fou refuse la lecture sous 5 territoires entiers ou 75 % de fiches lisibles, mais une dérive plus fine passerait). Les 13 territoires entiers ont été relus à la main sur les pages réelles ; les 58 pays à zones rouges ont été relus un par un pour les faux positifs, deux trouvés et corrigés. La Libye est lue « zones rouges » (le reste du pays est déconseillé avec des exceptions) et non « territoire entier » ; sans effet sur un consensus (la France ne vote qu'à partir du niveau 2).
- **Japon** : le niveau national n'existe que si la mention du pays entier est écrite ; sinon niveau 1 avec zones. Pour les zones au niveau 1 japonais (« soyez très prudent »), le niveau commun 2 est un choix (à comparer à l'échelle anglo-saxonne).
- **Chine** : le niveau est déduit d'une **formule de titre** (pas d'une échelle publiée) ; la fenêtre d'un an est une **hypothèse** (le ministère ne retire pas ses rappels). La liste ne couvre que les rappels récents : seuls 10 pays sont lus. Un émetteur à couverture `events` vote peu et rarement.
- **Événements de relation** : un rappel chinois ancien (le Japon, 26 mars) n'y figure pas ; on pourrait en créer d'après la date de la liste. À décider avec la page.
- **Prochains lots** : 6b-4 (décisions de l'ONU : UN News, résolutions du Conseil, votes), 6b-5 (onglet SIGNAUX FAIBLES de la page SÉCU., redirection de `/weak-indicators/`, groupes de pays d'après les votes de l'Assemblée), 6c (nettoyage), puis le chantier de dette.

## 21. Lot 6b-4 : décisions du Conseil de sécurité de l'ONU, résolutions et votes par État (7 octobre 2026)

### 21.1 Ce que le système lisait déjà de l'ONU (vérifié dans le code), et ce qui manquait

| Déjà là | Où | Nature |
|---|---|---|
| **UN News** (flux général) | `Flask/config/rag_config.json`, `rss_feeds` ; domaines `un.org` et `news.un.org` autorisés pour la recherche web | texte, lu par le RAG et l'Archiviste au moment d'une question |
| **Liste consolidée des sanctions du Conseil** | `security_governance/un_sanctions_connector.py` (`scsanctions.un.org`, 2,2 Mo) | personnes et entités, module SÉCU. |
| Régimes de l'ONU dans la carte des sanctions de l'UE | lot 6b-1 | événements de la couche `sanction` |
| **Concordance de vote de l'Assemblée générale** (jeu de Voeten) | `game_theory/un_votes_connector.py`, tâche hebdomadaire | scores par paire de pays |

**Ce qui manquait** : les décisions du Conseil sous forme d'événements datés, avec le pays visé et la position de chaque État. L'ONU est donc dans l'Archiviste comme texte à interroger, pas comme données que le détecteur ou la page SIGNAUX FAIBLES peuvent compter. **Vérifié sur le serveur le 7 octobre** (table `rss_feeds`) : 13 flux de l'ONU sont activés, le flux général en anglais et douze flux thématiques ou régionaux en français (développement, crimes, santé, affaires de l'ONU, Afrique, Asie-Pacifique, droits de l'homme, aide humanitaire, climat, culture, femmes, objectifs de développement durable). Le flux **« paix et sécurité »** (`https://news.un.org/feed/subscribe/fr/news/topic/peace-and-security/feed/rss.xml`) et le flux de la région Moyen-Orient ne figuraient pas dans la liste communiquée (la sortie était coupée en fin de liste : à confirmer) : ce sont les plus proches de ce lot ; à ajouter depuis la page des flux RSS si absents. **Point d'attention** : le connecteur de concordance télécharge un fichier de 142 Mo avec un délai de 60 secondes et lit `resp.text` en mémoire ; sur le serveur, la clé `un_votes:agreement_scores` est vide (7 octobre). Il retombe probablement sur ses 40 paires saisies à la main. Le jeu de Harvard a été mis à jour en juillet 2026 (positions jusqu'en 2025, fichier `IdealpointestimatesFP_2026FP.csv` de 1,4 Mo, lisible) : à reprendre pour les groupes de pays (lot 6b-5).

### 21.2 Sources sondées le 7 octobre 2026

| Source | Résultat | Retenu |
|---|---|---|
| **`documents.un.org/api/symbol/access?s=<cote>&l=en&t=pdf`** (service public de l'ONU, sans clé) | PDF pour `S/RES/2828(2026)` et `S/PV.10220` ; une cote non publiée rend une page HTML de 1 Ko | **oui** |
| `un.org`, `main.un.org`, `digitallibrary.un.org`, `press.un.org/…/meetings-coverage` | réponse « 202 » vide ou défi JavaScript (anti-robot) | non |
| `psdata.un.org` (données de paix et sécurité), tableaux `research.un.org/…/quick/meetings/<année>` | page dynamique, rien de lisible sans navigateur | non |
| GitHub `UNxml/SCresolutions` (XML non officiels des résolutions) | lisible mais sans les votes ; liste des fichiers non accessible depuis le poste d'essai | non |
| UN News, flux « paix et sécurité » (30 éléments) ; `press.un.org/en/rss.xml` (10 éléments) | lisibles, texte libre, très courts | non (déjà dans le RAG pour le premier) |
| Jeu de Voeten (Harvard Dataverse) | lisible, à jour (positions de l'Assemblée jusqu'en 2025) | pour 6b-5 |

Les numéros de résolution se suivent (2768 est la première de 2025, 2829 la dernière publiée le 7 octobre 2026) ; le compte rendu d'une séance (`S/PV.<n>`) donne, pour chaque vote, `In favour : … Against : … Abstaining : …` avec les noms des États, puis la phrase du président qui annonce les comptes et le sort du projet.

### 21.3 Ce qui est construit

- `un_docs.py` : accès par cote (une panne de transport lève une erreur, une cote non publiée est `None`), extraction du texte par **`pypdf`** (ajouté à `requirements.txt`, Python pur ; repli sur `pdftotext` s'il est installé).
- `un_parse.py` : lecture d'une **résolution** (numéro, année, séance, date, pays visés, mesures lues dans le texte) et d'un **compte rendu** (point de l'ordre du jour, États invités, votes par État, sort : adopté, rejeté faute de voix, veto).
- `un_names.py` : les 193 États membres et observateurs, tels que l'ONU les écrit (la table générale ignorait le Danemark, les États-Unis et le Royaume-Uni). Le plus long nom l'emporte (« Northern Ireland » n'est pas l'Irlande), un mot coupé par l'extraction (« Russian Federatio n ») est reconnu, un nom inconnu n'est jamais deviné.
- `un_events.py` : deux sources d'événements (acteur « UN »). `un_sc_resolutions` (daté du jour d'adoption, disponible dès la publication du texte) : couche `sanction` si le texte reconduit, pose ou lève des mesures (embargo sur les armes, gel d'avoirs, interdiction de voyager, groupe d'experts), couche `diplomacy` sinon ; sens `tighten` / `ease` / `neutral`. `un_sc_votes` (daté de la séance, **2 à 3 semaines plus tard**) : positions de chaque État ; intensité 1 unanimité, 2 abstentions, 3 une voix contre, l'abstention d'un membre permanent ou un rejet, 4 un veto. Deux natures nouvelles : `un_resolution` et `un_vote`.
- `un_runner.py` + tâche Celery `geopol.relations.collect_un_security_council` (file `data`, **Beat 7 h 50 et 19 h 50**, se relance seule jusqu'à 12 fois tant que le temps imparti est épuisé) : lecture à la suite, état dans Redis (`relations:un:state`), compte rendu dans `relations:un:status` (affiché par `/relations/api/status`, clé `un`).
- L'état est enregistré et une ligne `[UN] en cours : …` est écrite tous les 20 documents (un relevé interrompu reprend là, le premier dure une vingtaine de minutes). Premier relevé : de la résolution 2768 (15 janvier 2025) et de la séance 9826 à aujourd'hui, soit environ 460 documents.

### 21.4 Garanties (et pourquoi)

- **Aucune position fausse n'entre en base.** Les listes de noms doivent redonner exactement les comptes annoncés par le président (« 13 votes in favour, none against and 2 abstentions ») et ne contenir aucun nom inconnu ; sinon le vote est écarté et compté (`inconsistent_votes`). Sur les votes lus lors des passages réels, **les listes redonnent à chaque fois les comptes annoncés**, sauf un : la séance du 7 avril 2026, écartée parce que l'extraction du PDF avait coupé un nom (« Russian Federatio n »). C'est corrigé, et ce document est maintenant un cas de test (double veto de la Chine et de la Russie, 11 voix pour).
- **Les comptes rendus paraissent en retard et dans le désordre** (le 17 septembre était publié, pas les trois séances précédentes). Un numéro absent sous le plus haut numéro lu est un « trou », réessayé à chaque passage pendant 60 jours puis abandonné ; au-delà, le balayage s'arrête après 6 numéros absents de suite et reprend là au passage suivant.
- **Les cibles d'un vote d'adoption sont celles de sa résolution** (lues dans le texte de la décision), pas celles qu'on déduirait de la séance : le compte rendu du 27 janvier 2026 sur le Yémen ne nomme pas assez le Yémen avant le vote (la lecture de la séance ne donne aucun pays), alors que la résolution 2813 le vise sans ambiguïté. Si la résolution n'est pas encore lue, la séance est reportée. Pour un projet rejeté ou frappé d'un veto, les cibles viennent de la séance (titre du point, États invités, mentions avant le vote, hors membres du Conseil et hors attributions d'orateur). **Plus de 3 pays, ou trop de pays aux scores voisins : cible « * »** (crise régionale, thème).
- Une panne de transport arrête le relevé sans faire avancer l'état. L'état perdu est rejoué sans doublon (clé d'unicité des événements).
- Les événements de l'ONU **ne servent pas encore de corroboration au détecteur de bascule** (acteur « UN », pas un des deux États d'un couple) : observation seule, à décider avec la page.

### 21.5 Faits lus sur les documents réels (échantillon, non exhaustif)

| Date | Séance | Objet | Sort | Détail |
|---|---|---|---|---|
| 18 sept. 2025 | 10000 | Moyen-Orient, question palestinienne | **veto** | 14 pour, 1 contre (États-Unis) |
| 19 et 26 sept. 2025 | 10001, 10006 | Non-prolifération (Iran) | rejeté faute de voix | 4 pour, 9 contre, 2 abstentions |
| 31 oct. 2025 | 10031 | Colombie (résolution 2798) | adopté | 13 pour, abstentions de la Russie et des États-Unis |
| 13 nov. 2025 | 10041 | Centrafrique (2800) | adopté | 14 pour, abstention des États-Unis |
| 11 mars 2026 | 10119 | Moyen-Orient (Iran et États du Golfe) | 2817 adopté (13 pour, abstentions Chine et Russie) ; un autre projet rejeté | 4 pour, 2 contre (Lettonie, États-Unis), 9 abstentions |
| 7 avril 2026 | 10130 | Moyen-Orient (Iran et États du Golfe invités) | **double veto** | 11 pour, 2 contre (Chine, Russie), 2 abstentions (Colombie, Pakistan) |

Les projets bloqués : celui du 18 septembre 2025 (`S/2025/583`) était présenté par les dix membres élus du Conseil ; celui du 7 avril 2026 (`S/2026/273`) par Bahreïn, la Jordanie, le Koweït, le Qatar, l'Arabie saoudite et les Émirats arabes unis. Ces faits viennent du compte rendu (les deux projets de la séance du 11 mars 2026 ne sont pas attribués : le texte les présente ensemble).

Lecture : la Chine et la Russie s'abstiennent ou votent contre sur les textes du Golfe et du Proche-Orient ; **les États-Unis s'abstiennent à leur tour sur des textes de maintien de la paix (Colombie, Centrafrique)**, ce qu'on ne lisait pas dans les avis aux voyageurs. C'est un fait de vote, pas une bascule : la lecture comparée par couple viendra avec la page.

### 21.6 Limites

- **Retard de 2 à 3 semaines** pour les votes (les résolutions, elles, sont disponibles dès leur adoption). Rien de ce lot n'est du temps réel.
- Les lectures du texte (mesures, sens, intensité, pays visés) sont des **heuristiques sur du texte libre**, pas une qualification juridique : une résolution thématique peut être classée « sans mesure » ; une résolution à plusieurs pays est « * ». Les mesures lues sont listées dans l'événement (`payload.flags`) pour être contrôlées.
- **Seul le Conseil de sécurité est couvert** : pas de votes de l'Assemblée générale par résolution ni de Conseil des droits de l'homme (jeu de Voeten annuel prévu pour les groupes de pays, 6b-5). Les votes de procédure (adoption de l'ordre du jour), les amendements et les votes par alinéa ne sont pas transformés en événements.
- Dépendance nouvelle : **`pypdf`** (à installer seul : `.venv/bin/pip install "pypdf>=5.0,<7"` ; ne pas relancer `pip install -r requirements.txt`, qui échoue sur l'ancien paquet `D3==0.1.0`, sans rapport avec ce lot). Sans bibliothèque PDF ni `pdftotext`, le relevé s'arrête avec une erreur claire dans `relations:un:status`.
- **Non vérifié ici** : l'accès à `documents.un.org` depuis l'adresse du serveur de production (le poste d'essai y lit 3 secondes par document, redirection suivie ; la vérification côté serveur est en 21.8), la durée du premier relevé en production, l'écriture réelle dans PostgreSQL.

### 21.7 Vérifications

- **Tests** : 85 nouveaux (`test_un_security_council.py`) sur 15 résolutions, 14 comptes rendus (dont 15 votes avec leurs comptes annoncés) et deux PDF réels, plus 5 pour la tâche et 1 pour l'état. Cas couverts : noms, accès (PDF, non publié, panne), en-têtes de page dans les listes de vote, nom inconnu ou comptes faux (vote écarté), veto, rejet, double veto, séances à deux votes, mois et numéros coupés par l'extraction, cibles (invités, membres exclus, ambiguïté, « Northern Ireland »), classification des mesures, intensité, reprise du relevé, trous, abandon à 60 jours, report faute de résolution, panne sans avancée de l'état, rejeu sans doublon, temps épuisé. `-W error`.
- **Contrôle par mutation** : 22 modifications du code (cohérence des votes, bruit d'en-tête, veto, exclusion des membres, seuil de mention, mois coupés, pondération du début, États invités, nom le plus long, nom coupé, nom du Royaume-Uni, règle d'ambiguïté, gravité d'une abstention permanente, votes hors résolution, sens des mesures, report d'un vote, trous, abandon, balayage, date plancher, année suivante, vote incohérent écrit) : **les 22 font échouer au moins un test** ; deux ne le faisaient pas au premier passage (exclusion des membres, date plancher), les tests ont été renforcés avec les séances réelles.
- **Suite complète** (`Flask/modules`, `Flask/economic`, `Flask/tasks`, `Flask/utils`) : **1 659 réussis** (1 568 avant ce lot) ; 28 échecs et 26 erreurs, **la même liste de 54 identifiants que la branche principale** : aucun nouvel échec.
- **Passages réels de bout en bout** depuis le poste d'essai, dans une base en mémoire : 62 résolutions (2768 à 2829) et 93 séances lues, 21 votes, 0 incohérent ; puis un second passage après corrections (17 résolutions, 56 séances, 8 votes). flake8 et bandit propres sur le code nouveau.

### 21.8 Mise en service et contrôle

Le script de déploiement s'arrête quand `requirements.txt` change : installer d'abord **`pypdf` seul** sur le serveur (`cd /var/www/geopol && .venv/bin/pip install "pypdf>=5.0,<7"` ; ne pas utiliser `pip install -r requirements.txt`, qui échoue sur l'ancien paquet `D3==0.1.0`), puis lancer `.\deploy\deploy.ps1 -AllowRequirementsChange` (avec vos options habituelles). Il redémarre gunicorn, les workers Celery et **Beat** (nouvelle entrée). Lancer le premier relevé sans attendre 7 h 50 :

```bash
cd /var/www/geopol
# 1. le serveur lit-il les documents de l'ONU ? (attendu : 200, environ 160 000 octets, application/pdf ; -L suit la redirection)
curl -sSL -m 60 -o /tmp/r.pdf -w "%{http_code} %{size_download} %{content_type}\n" "https://documents.un.org/api/symbol/access?s=S/RES/2828(2026)&l=en&t=pdf"; file /tmp/r.pdf
# 2. premier relevé (environ 460 documents ; se relance seul jusqu'à 12 fois)
.venv/bin/python -c "from Flask.tasks.scheduled_tasks import refresh_travel_advisories; import Flask.tasks.relations_tasks as t; print(t.collect_un_security_council.apply_async(queue='data').id)"
journalctl --since "10 minutes ago" --no-pager | grep -E "\[UN\]"
# 3. état, après quelques minutes
curl -s https://geopolanalytics.fr/relations/api/status | python3 -c "import sys,json; d=json.load(sys.stdin); print(json.dumps(d.get('un'), indent=1, ensure_ascii=False)[:1500]); print({k:v for k,v in d['stored'].items() if k.startswith('un_')})"
# 4. les votes de l'ONU, par État (exemple : vetos et rejets)
curl -s "https://geopolanalytics.fr/relations/api/events?kinds=un_vote&min_severity=3&days=400&limit=20" | python3 -m json.tool | grep -E '"(event_date|title|severity)"' | head -30
# 5. flux de l'ONU dans les flux RSS et origine de la concordance de l'Assemblée générale
set -a && . ./.env && set +a && psql "$DATABASE_URL" -c "SELECT name, url, enabled FROM rss_feeds WHERE url ILIKE '%un.org%';"
redis-cli strlen un_votes:agreement_scores
```

Attendu : `un.ok` vrai, `resolutions.read` de l'ordre de 60 et `meetings.read` de plusieurs dizaines au premier passage (suite aux suivants), `stored.un_sc_resolutions` autour de 70 événements et `stored.un_sc_votes` autour de 40 après le rattrapage complet, `inconsistent_votes` à 0 ou très bas. Le journal affiche la ligne `[UN] ok : N résolution(s) lue(s)…` à chaque passage. Si l'étape 1 n'affiche pas 200 et un PDF, le serveur est bloqué par l'anti-robot : l'étape 3 le dira par une erreur de transport et rien n'est écrit.

### 21.9 Ce qui reste

- **6b-5** : la page (onglet SIGNAUX FAIBLES de la page SÉCU.) montrera ces votes ; groupes de pays d'après le jeu de Voeten à jour (fichier de 1,4 Mo, remplaçant le fichier de 142 Mo du connecteur actuel) ; mise à jour de la méthodologie (mesures d'État, GDELT par couple, détecteur de bascule, décisions de l'ONU, ligne GDELT « 30 min » à corriger).
- Décision à prendre avec la page : faire des décisions de l'ONU une **troisième famille de corroboration** du détecteur de bascule (aujourd'hui : mesures d'État et avis aux voyageurs).
- Reprise éventuelle du lot 6b-1 bis (contre-mesures canadiennes, Gazette du Canada) et chantier de la dette souveraine (TIC d'abord).

## 22. Lot 6b-5 : proposition pour la page SIGNAUX FAIBLES (8 octobre 2026)

**Statut : proposition à valider, aucun code écrit.** Elle repose sur sept audits en lecture seule (médias et RSS ; Facteur Z et modules voisins ; SDR et concentration par zone ; logistique ; économie et Quant-Lab ; nœuds OMEGA ; consommateurs actuels et page SÉCU.). Les constats sont marqués [V] quand ils ont été lus dans le code, [D] quand ils en sont déduits. Aucune donnée de production n'a été vérifiée (22.12).

### 22.1 En bref

- **Le besoin** : rassembler dans un tableau relationnel interactif les signaux faibles aujourd'hui dispersés (rapports, Investo-Meter, Trade-Bot, cartes, modules d'analyse), et les présenter sous une forme exploitable techniquement ou scientifiquement : une mesure, une référence, un écart chiffré, une date, un sujet, des limites, une source.
- **Ce que l'audit change à l'idée de départ** : presque aucun des indicateurs existants n'a une vraie référence statistique (seuils fixes, comptages bruts, scores sans écart-type). Afficher leurs valeurs telles quelles reviendrait à reproduire le défaut que vous voulez corriger. La proposition est donc d'abord **un socle de mesure** (archive quotidienne de chaque série, référence robuste calculée par le système lui-même), puis une page qui s'appuie dessus.
- **La page** : trois vues d'un même jeu de données (par thème, par sujet, par usage), six panneaux thématiques, une matrice sujets × familles qui sert de tableau relationnel, une **fiche de signal** rédigée en termes techniques, et une règle de corroboration par **familles de sources indépendantes**.
- **Livraison** : sept sous-lots déployables séparément (22.10). Le premier installe l'onglet, la redirection de `/weak-indicators/` et l'**archive des séries à base lente** : le temps de constitution des références court dès ce lot.
- **Ce qui est demandé** : valider ou corriger les 11 décisions de 22.11 avant tout code.

### 22.2 Ce que les audits ont établi

#### 22.2.1 « Signal faible » désigne aujourd'hui cinq choses sans lien [V]

| Où | Sens | État |
|---|---|---|
| Investo-Meter (`get_weak_signals`, `service.py:3707`) | nombre d'articles par secteur sur 3 jours contre 3 jours précédents, niveau par comptage absolu (> 8, > 20, > 50) | marche ; aucune référence statistique, aucun historique |
| Trade-Bot (`engine_v2.py:376`) | étage de décision : conviction insuffisante (`HOLD/weak_signals`) | autre sens : à ne pas confondre dans les noms de clés |
| Omega (`weak_signals`, `omega_collector.py:245`), pile « delta », Telegram `/signals` | lecture de la table `weak_indicators` | table disparue : **vaut 0 en permanence** |
| Rapports (`report_generator.py:47, 95, 168`) | section « signaux faibles » demandée au LLM | rédigée sans entrée structurée |
| `/weak-indicators/` | page | coquille vide (15.1) |

#### 22.2.2 Les indicateurs candidats, et la vraie référence qu'ils ont

| Indicateur existant | Référence statistique | Historique conservé | Verdict |
|---|---|---|---|
| Bascule bilatérale GDELT (`bilateral_shift.py`) | médiane et MAD du log du comptage, 60 fenêtres de 7 j, z ≥ 3,5, persistance 3 jours sur 5 | PostgreSQL `relation_daily` | **le modèle à suivre** |
| Anomalies de marché par matériau (`market_anomalies.py`) | z robuste (MAD) sur rendements | aucun (recalculé) | bon, sans archive |
| Facteur Z global (`social_comparator_v3.py`) | **aucune** : seuils fixes 1 / 3 / 6 / 9,5 / 12,5 ; ce n'est pas un z | PG `social_comparison_v3` | série utilisable, pas un test |
| Facteur Z sectoriel (Investo) | **diviseur fixe 20**, seuil 1,2 | 48 moyennes de \|z\| seulement | à archiver signé |
| Transit AIS par passage | moyenne des relevés de 1 à 7 j, ≥ 6 échantillons, en % ; ni écart-type ni médiane | Redis 7 j | série à archiver |
| Indice de stress logistique (LSI) | seuils fixes 25 / 45 / 65 / 85 | Redis, 90 points quotidiens | z calculable dès maintenant ; 3 composantes sur 9 mortes |
| Occupation portuaire (satellite) | aucune | global et régional seulement, 90 j | à archiver par port |
| Rupture de corrélation | \|Δρ\| > 0,40 ; la référence « 90 j » est 63 séances **qui contiennent les 21 jours courants** | Redis 90 points ; 3 paires en PG | à refaire (fenêtres disjointes, erreur-type de Fisher) |
| Régime, cascade, carry, divergence obligations/actions | seuils fixes | Redis 90 points (TTL 7 j) ; PG partiel | percentile sur l'historique persistant, marqué « dérivé » |
| Spectre radio (SDR) | moyenne des 10 derniers scans, ratios fixes | SQLite | à part : c'est de la radio, pas de la géographie |
| Feux (FIRMS) | aucune | aucune (24 h) | cliché quotidien par cellule à créer |
| Nœuds OMEGA | aucune | `first_seen` sur 7 j environ | table de naissances à créer |
| Prix (indices, métaux, énergie, crypto) | aucune | PG `ticker_history_*` : 1 an de cotations | percentile et écart en σ recalculables |

#### 22.2.3 Huit constats transversaux

1. **Un seul calcul respecte une vraie référence** (GDELT), plus un second sans archive (anomalies de marché). Tout le reste est à bâtir ou à refaire.
2. **Les historiques sont fragiles** : beaucoup tiennent dans une clé Redis à durée de vie de 7 jours ; seuls quelques indicateurs sont archivés dans `indicator_timeseries` (PostgreSQL, permanent).
3. **Les unités spatiales ne se comparent pas** : couple de pays, cellule de 0,5°, passage maritime, port, fréquence radio, thème, secteur. Il faut un référentiel de sujets commun (22.5).
4. **Les sources se recouvrent** : OMEGA, LSI, cascade, régime recombinent d'autres signaux ; le corpus RSS alimente à lui seul quatre indicateurs (ton, thèmes, presse logistique, couverture Investo) ; le Facteur Z mêle RSS et réseaux sociaux. Compter ces signaux comme des confirmations mutuelles serait une corroboration trompeuse.
5. **Le SDR du dépôt est de la radio logicielle** (spectre HF), pas une surveillance par zone : l'idée « événements concentrés sur une zone » doit s'appuyer sur GDELT, FIRMS, AIS/ports, conflits.
6. **Des lectures sont cassées** : des clés lues et jamais écrites (`facteur_z:latest`, `economic:lsi:signals`, `score`/`trend` du Facteur Z).
7. **Des données manquent sans bruit** : sans clé API (FIRMS, AIS, ACLED, Copernicus), les sources répondent « warming » ou rien. La page doit afficher « non mesuré », jamais 0.
8. **Le ton des articles est écrasé** : 17,5 % des articles sont « deferred » (score 0, jamais analysés), et le lot de cohérence harmonise `sentiment_score` à 60 % vers le consensus, ce qui efface la divergence entre sources. Un écart de ton se mesure sur le **score d'origine** et hors articles non analysés.

### 22.3 Principes

**Définition.** Un signal faible est ici *l'écart d'une mesure à sa propre référence, chiffré, daté, rattaché à un sujet, dont la valeur prédictive n'est pas établie*. Ce n'est ni une prévision ni un score de risque, et la page le dit.

1. **Pas de référence, pas de signal.** Une série sans base suffisante (moins de 14 observations) s'affiche « base en constitution (n / 28) », jamais comme un écart.
2. **Corroboration par familles indépendantes.** Deux signaux ne se confirment que si leurs lignées de sources (22.5) sont disjointes. Un indicateur dérivé (OMEGA, LSI, régime) ne compte jamais comme confirmation.
3. **Aucune valeur neutre inventée.** Source muette = « non mesuré » avec l'heure de la dernière mesure.
4. **Reproductibilité.** Chaque signal porte l'identifiant de sa méthode, ses paramètres et la version du code ; la série et sa référence sont exportables (CSV, JSON).
5. **Pas d'indice composite unique.** La force d'un paquet est le couple (nombre de familles indépendantes, plus grand écart), pas un score qui cacherait ce qu'il mélange.
6. **Observation d'abord.** Pas d'alerte, pas d'effet sur les scores d'Investo ni sur la conviction du Trade-Bot dans ce lot (comme `relations_reading`, en observation seule).

### 22.4 Le modèle commun et le protocole statistique

#### 22.4.1 L'enregistrement d'un signal

| Champ | Contenu |
|---|---|
| `id` | `metric:subject:jour` (clé d'unicité, rejouable sans doublon) |
| `metric`, `family`, `panel` | identifiant de la mesure, famille de source, panneau d'affichage |
| `subject` | `country:IR`, `pair:IR-US`, `zone:hormuz`, `material:LITHIUM`, `asset:^GSPC`, `theme:…`, `sector:…`, `system:omega` |
| `observed_at`, `window` | instant de la mesure et fenêtre (24 h, 3 j, 21 j…) |
| `value`, `unit` | valeur observée et unité (σ, %, points, navires/jour…) |
| `baseline` | méthode, fenêtre, effectif `n`, médiane, MAD (ou moyenne, écart-type), plage de dates |
| `z`, `percentile` | écart normalisé et rang empirique (avec son `n`) |
| `direction`, `level`, `persistence` | hausse / baisse ; surveiller / actif / extrême ; observations sur les 3 dernières |
| `quality` | couverture, effectif minimal atteint, jours exclus, source périmée |
| `lineage` | racines de données (`gdelt`, `rss`, `social`, `ais`, `prices`…) pour la règle d'indépendance |
| `derived` | vrai si la mesure recombine d'autres signaux (ne corrobore pas) |
| `evidence` | pièces : articles, événements, identifiants, liens internes |
| `method`, `limits` | une phrase de méthode et les limites connues (clés i18n) |

#### 22.4.2 Méthodes par type de mesure

| Type de mesure | Méthode | Référence |
|---|---|---|
| Comptages (articles, événements, navires) | log(1+x) puis z robuste = 0,6745 · (x − médiane) / MAD | 28 j glissants, jour courant exclu ; 60 j pour GDELT (méthode existante) |
| Indices bornés ou parts (ton S = P(+) − P(−), part d'un thème) | z robuste sur la série quotidienne | 28 j |
| Niveaux de marché (VIX, pente des taux, largeur de marché) | rang percentile empirique | 1 an (n ≥ 250), sinon « base en constitution » |
| Rendements | rendement 5 j divisé par l'écart-type des rendements journaliers sur 1 an | 1 an |
| Corrélations | différence des atanh(ρ) entre 21 j récents et les 63 j **précédents (disjoints)**, divisée par √(1/(n₁−3) + 1/(n₂−3)) ≈ 0,27 | paires déclarées uniquement (≈ 12) |
| Événements discrets (veto, changement d'avis, mesure d'État) | pas de z : événement daté, sévérité propre à la source | sans objet |

Garde-fous : plancher sur la MAD (`max(MAD, 5 % de |médiane|, plancher propre à la mesure)`) pour qu'une série presque constante ne fabrique pas de z géants ; effectif minimal par mesure (un passage à 12 navires par jour, comme le Bosphore, ne signale rien à 1 navire d'écart) ; jours mal couverts exclus de la référence.

#### 22.4.3 Seuils de départ et pourquoi

| Niveau | Condition |
|---|---|
| surveiller | \|z\| ≥ 2,5 sur une observation (affiché en gris) |
| actif | \|z\| ≥ 3,5 sur au moins 2 des 3 dernières observations |
| extrême | actif et \|z\| ≥ 5 |

*Arithmétique du faux positif.* Pour environ 400 séries (mesures × sujets) observées chaque jour et une loi normale, \|z\| ≥ 2,5 se produit pour 1,2 % des observations, soit **environ 5 « surveiller » par jour par pur hasard**, et \|z\| ≥ 3,5 pour 0,047 %, soit **0,2 par jour**. Les distributions réelles ont des queues plus lourdes (facteur 5 à 10 plausible : 1 à 2 par jour avant persistance). D'où la persistance exigée pour « actif » et l'affichage en gris de « surveiller ». Ces seuils sont des **valeurs de départ** : après quatre semaines de fonctionnement, la page publiera le taux de signaux observé par mesure, et les seuils seront réglés dessus (cible de départ : au plus un signal actif par jour pour l'ensemble de la page).

### 22.5 Sujets, familles et paquets

**Référentiel de sujets.** Un identifiant typé par sujet (22.4.1) et une table de relations écrite à la main et relue : zones (Ormuz, Malacca, Suez, Bab-el-Mandeb, Panama, Bosphore, détroit de Taïwan…) avec leurs pays riverains, matières produites par pays (la table d'exposition des 23 pays déjà utilisée par les anomalies de marché), passages empruntés par chaque matière.

**Familles et lignées.** Chaque mesure déclare sa lignée (racines de données). Deux signaux se corroborent si et seulement si leurs lignées sont disjointes et qu'aucun des deux n'est `derived`.

| Famille | Racines | Exemples |
|---|---|---|
| Relations GDELT | `gdelt` | bascule bilatérale, concentration des conflits |
| Avis aux voyageurs | `official_travel` | changements d'avis |
| Décisions de l'ONU | `un` | vetos, votes |
| Mesures d'État | `state_measures` | sanctions, restrictions |
| Presse | `rss` | ton, thèmes, presse logistique, couverture sectorielle |
| Réseaux sociaux | `social` | cascades OSoME ; les écarts presse/réseaux ont la lignée `rss` + `social` |
| Transit maritime | `ais` | transit par passage |
| Ports par satellite | `optical` | occupation |
| Feux, conflits | `firms`, `conflicts` | phase 2 |
| Marchés | `prices` | corrélations, rendements, courbe des taux |
| Dérivés | (aucune) | OMEGA, LSI, régime, cascade : affichés, jamais comptés |

**Paquets.** Un paquet est l'ensemble des signaux actifs rattachés à un même sujet racine, ou à un sujet directement lié (un seul saut : couples dont la racine fait partie, zones qui la contiennent, matières qu'elle produit), sur la fenêtre d'horizon de la mesure (7 j pour les séries journalières, 48 h pour l'infra-journalier). Le lien est toujours affiché (« via zone:hormuz »). Sa force est (familles indépendantes, plus grand \|z\|) ; les libellés sont **isolé** (1 famille), **corroboré** (2), **convergent** (≥ 3). Règle anti-moyeu : pour un pays très connecté (États-Unis, Chine, Russie), seuls comptent les couples où il est partie prenante, pas les autres partenaires de ces couples.

### 22.6 La page

Onglet **SIGNAUX FAIBLES** dans `/security-governance` ; `/weak-indicators/` y redirige. Chart.js 4 seulement (déjà chargé), JavaScript natif, cinq langues.

```
┌ SIGNAUX FAIBLES ────────────────────────────────────────────────────────────┐
│ 38 actifs · 7 paquets corroborés · 4 convergents · 12 séries en constitution │
│ mis à jour 14:20 UTC · base 28 j · [Méthode] [État des sources]              │
│ Vue : (Thème) (Sujet) (Usage ▾)      Fenêtre [7 j][28 j][90 j]  ☐ en constitution │
├───────────────────────────────┬─────────────────────────────────────────────┤
│ RELATIONS ET DÉCISIONS        │ MÉDIAS ET NARRATIFS                          │
│ 3 bascules bilatérales        │ 2 thèmes en bascule de ton (1 retournement)  │
│ 5 changements d'avis · 1 veto │ 1 thème émergent · 1 disparu                 │
│ ▁▂▂▃▅█ mini-courbes + bande   │ écart presse/réseaux : Z signé, 56 relevés   │
├───────────────────────────────┼─────────────────────────────────────────────┤
│ TERRAIN                       │ FLUX ET LOGISTIQUE                           │
├───────────────────────────────┼─────────────────────────────────────────────┤
│ MARCHÉS                       │ SYSTÈME (nœuds OMEGA, état des sources)      │
└───────────────────────────────┴─────────────────────────────────────────────┘
```

**Vue par thème (par défaut).** Six panneaux. Chacun : le compte des signaux par niveau, les trois plus forts avec mini-courbe (série, bande de référence médiane ± 2,5 écarts robustes, point observé), et un lien « tout voir ». Un panneau sans mesure suffisante le dit au lieu de s'effacer.

**Vue par sujet : le tableau relationnel.** Une matrice sujets × panneaux, triée par nombre de familles indépendantes ; chaque cellule porte un glyphe de **forme** (▲ hausse, ▼ baisse, ◆ rupture de signe) et d'intensité (accessible sans la couleur) et le nombre de signaux.

```
Sujet               Relat. Médias Terrain Flux Marchés Système │ familles
zone:hormuz           ·      ◆      ·     ▼     ▲       ·    │ 3 convergent
country:IR           ▲(2)    ▼      ·     ·     ·       ·    │ 2 corroboré
material:LITHIUM      ·      ·      ·     ·     ▲       ·    │ 1 isolé
```

Cliquer une ligne ouvre un tiroir : les fiches du sujet groupées par panneau, et des **pastilles de sujets voisins** (couples, zones, matières liés) qui permettent de naviguer de proche en proche : c'est la dimension relationnelle.

**Vue par usage.** Des profils déclaratifs (types de sujets, familles, force minimale, horizon, tri) : *veille* (tout), *investo* (secteurs et pays suivis par Investo-Meter), *trade-bot* (actifs, matières, passages, pays d'exposition), *logistique* (zones, ports, matières), *rapport* (les paquets corroborés et ceux apparus ou résolus dans la semaine). Les mêmes profils servent l'interface et l'interface de programmation, donc les consommateurs voient exactement ce que voit l'utilisateur.

**La fiche de signal** (valeurs d'exemple pour la forme, non mesurées) :

```
Détroit d'Ormuz : transit AIS                       niveau : actif (2 relevés sur 3)
Mesure       navires distincts par jour dans la zone de comptage (AIS)
Observé      61                      Référence   médiane 98 · MAD 9 · n = 27 · 28 j
Écart        z robuste −2,7 · percentile 3 (n = 27) · baisse
Qualité      couverture AIS partielle (trous 12 %) · effectif suffisant
Corroboration  1 famille indépendante (AIS) ; voisins : presse logistique (famille rss, score 72/100, sans base)
Limites      brouillage possible ; la moyenne mêle jour et nuit ; zone de comptage resserrée
Source       lsi:transit:volumes · tâche aggregate_chokepoint_transit · calculé 14:20 UTC
[Série et référence (CSV)]  [Méthode TRN-1]  [Voir le sujet]
```

### 22.7 Catalogue des signaux proposés

« Jour 0 » : la référence peut être recalculée tout de suite depuis des données déjà conservées ; sinon elle se constitue en n jours. La colonne « préalable » liste les défauts à lever pour que la mesure soit honnête (22.9).

| Id | Panneau | Sujet | Mesure et méthode | Lecture | Référence au jour 0 | Préalable |
|---|---|---|---|---|---|---|
| REL-1 | Relations | couple | bascule bilatérale GDELT (comptage, ton), z robuste natif | `relations:candidates:latest`, `relation_events` | oui (60 fenêtres) | — |
| REL-2 | Relations | pays | changement d'avis aux voyageurs ; force = nombre d'émetteurs concordants | `travel:advisories:changes` | événement (7 j complets) | base du consensus : 5 émetteurs de base |
| REL-3 | Relations | pays visés | vote ou veto du Conseil de sécurité (sévérité 3–4) | `relation_events` (`un_sc_votes`) | événement | rejeu des votes (en cours) |
| REL-4 | Relations | pays | rythme des nouvelles mesures d'État sur 30 j contre l'année | `relation_events` | oui pour les inscriptions datées (liste ONU) | historique ≥ 6 mois, sinon événement seul |
| MED-1 | Médias | thème (10) | bascule de ton : S = P(+) − P(−) sur 24 h contre médiane 28 j ; drapeau **retournement** (signe de l'écart à la médiane sur 28 j opposé à celui des 3 derniers jours, les deux ≥ δ) | `articles`, `theme_analyses` | oui (corpus 30 j) | score d'origine, hors « deferred » |
| MED-2 | Médias | thème | émergence : part du thème sur 3 j contre 28 j | idem | oui | idem |
| MED-3 | Médias | thème | disparition (même série, z négatif), confirmée par l'état des flux | idem + `rss_feed_health` | oui | idem |
| MED-4 | Médias | pays (35) | ton des articles citant le pays (titre et URL) | `articles` | oui | couverture partielle, affichée |
| MED-5 | Médias | secteur (6) | couverture sectorielle 3 j, z contre 28 j (remplace le niveau par comptage absolu) | `articles` | oui | — |
| SOC-1 | Médias | global | écart presse/réseaux (Facteur Z global), série **signée**, z sur 14 j (≈ 56 relevés) | `social_comparison_v3` | oui | bug « bootstrap », 5000 lignes, signe perdu |
| SOC-2 | Médias | secteur (7) | écart presse/réseaux par secteur, signé | `investo:facteur_z` | non : 28 j à archiver | diviseur fixe signalé |
| SOC-3 | Médias | FR, US, RU, CN, UE | écart RSS − réseaux du ton des personnalités (échelle 0–100) | `pm_daily_aggregates` | oui (≥ 30 j) | — |
| SOC-4 | Médias | sujet (3) | cascades média → réseaux et décalage de ton (OSoME) | `social_propagation` | depuis août | trou d'analyse sept. |
| TER-1 | Terrain | pays | concentration des événements de conflit : comptage de classe « conflit matériel » du pays et sa part dans le total des ~75 pays suivis | `relation_daily` | oui (90 j) | périmètre ~75 pays |
| TER-2 | Terrain | pays | feux par cellule de 0,5° agrégés au pays | `map:firms:grid` | non (≥ 28 j, 1 an pour la saison) | clé NASA ; phase 2 |
| TER-3 | Terrain | pays | conflits ACLED / UCDP | `map:conflicts:geojson` | non | clés ; phase 2 |
| TER-4 | Terrain | couloir | activité radio MF/HF maritime anormale vue par un panneau fixe de récepteurs régionaux (22.13.6) ; jamais « détresse » | `sdr_fft_activity` agrégé par heure | non (28 j après panneau fixe) | panneau de stations, mesure en bande étroite, référence par station et heure |
| FLX-1 | Flux | passage (12) | transit AIS journalier, z robuste, effectif minimal | `lsi:transit:volumes`, `:history` | 7 j (14 j après une semaine) | clé Ormuz/Hormuz, clé AIS |
| FLX-2 | Flux | port (18) | occupation par port | `port:occupancy:{code}` | non (28 j) | archive par port ; 4 emprises à vérifier ; Khalifa exclu |
| FLX-3 | Flux | global | indice de stress logistique et composantes **vivantes**, z sur 90 j | `economic:logistics_stress:history` | oui | composantes mortes à réparer |
| FLX-4 | Flux | passage | presse logistique, normalisée par le nombre d'articles (famille `rss`) | `lsi:rss:signals` | non | Bab-el-Mandeb jamais détecté |
| MKT-1 | Marchés | paire d'actifs | rupture de corrélation, Fisher, 21 j contre 63 j disjoints | `ticker_history_*` (écrit une seule fois au bootstrap, voir 22.13.3) puis enregistreur quotidien | jusqu'à la date du bootstrap ; ensuite enregistreur | paires déclarées ; enregistreur de prix |
| MKT-2 | Marchés | VIX | niveau et rapport VIX / VIX3M, percentile 1 an | `ticker_history_*` ou `cascade_data` | oui si l'historique couvre ces symboles [D] | à vérifier |
| MKT-3 | Marchés | taux | pente 10 ans − 2 ans, variation 10 ans sur 5 j en σ | FRED / `economic:bonds:signals` | partiel | repli ^IRX pour le 2 ans à écarter |
| MKT-4 | Marchés | S&P | largeur de marché (S&P − RSP), z sur 1 an | `economic:breadth:history` | non (archive) | — |
| MKT-5 | Marchés | actif | rendement 5 j en σ ; RSI(14) de Wilder en percentile ; drapeau **retournement** (signe de la tendance 20 j opposé à celui du rendement 5 j, \|r₅\| ≥ 2σ) | `ticker_history_*` | oui | RSI recalculé (le module existant est mort) |
| MKT-6 | Marchés | matière | anomalies de marché (z robuste natif) | `map:market_anomalies:geojson` | natif | — |
| MKT-7 | Marchés | global | percentile des indices composites (cascade, carry, divergence, régime) ; **dérivé** | `indicator_timeseries` | oui | ne corrobore pas |
| SYS-1 | Système | OMEGA | nouveaux nœuds par jour (et leurs désignations), z 28–56 j ; **dérivé** | table de naissances à créer | non (28 j) | purge à 7 j, identifiants instables (22.9) |
| SYS-2 | Système | sources | fraîcheur, articles non analysés, flux en échec, clés absentes, séries en constitution | états existants | sans objet | — (panneau d'état, pas un signal) |

Écartés : **SDR comme signal de zone par triangulation** (remplacé par TER-4 sur panneau fixe, 22.13.6) ; **indice de sécurité énergétique** (données annuelles, structurel) ; **risque matières GDELT** (ton forcé à 0, alertes toutes « MEDIUM ») ; **narratifs transnationaux** (ratio 3 j / 7 j, redondant avec MED-2).

### 22.8 Architecture et données

**Module** `Flask/modules/weak_signals/` :

| Fichier | Rôle |
|---|---|
| `model.py` | enregistrement d'un signal, niveaux, familles, validation |
| `stats.py` | z robuste, percentile, Fisher, plancher de MAD (fonctions pures, testées contre des calculs indépendants) |
| `subjects.py` | référentiel de sujets, zones, liens relus à la main |
| `store.py` | tables PostgreSQL ; base injectable pour les tests |
| `adapters/<famille>.py` | une lecture par source : `collect()` → observations quotidiennes ; `native()` → signaux déjà munis d'une référence (GDELT, anomalies, événements) |
| `detect.py` | référence, écart, niveau, persistance |
| `linker.py` | paquets, force, liens |
| `profiles.py` | profils d'usage |
| `routes.py` | blueprint `/signals/api/*`, lecture seule, « warming » si vide |

**Tables PostgreSQL** (créées comme `relation_events`, au premier usage) :
- `signal_observations(metric, subject, day, value, n, quality JSONB)`, clé (metric, subject, day) : l'archive quotidienne de chaque série, **indépendante des durées de vie Redis** ; une mesure infra-journalière (AIS) y est réduite à sa médiane du jour et à son effectif ;
- `signal_events(metric, subject, observed_day, value, baseline JSONB, z, level, evidence JSONB, detected_at, resolved_at)` : chaque détection, conservée. Cette table sert à **évaluer plus tard la valeur prédictive** (quelle part des paquets convergents est suivie d'un événement de `relation_events` ou d'un mouvement de marché), seule façon de passer de « écart notable » à « signal utile ».

Volume : de l'ordre de 10⁵ lignes par an. Rien d'inquiétant pour PostgreSQL.

**Calcul** : une tâche Celery horaire (file `data`) : chaque adapter collecte et archive ; `detect` calcule ; `linker` construit les paquets ; publication dans Redis `signals:summary:latest`, `signals:bundles:latest`, `signals:status` (par adapter : ok, périmé, en constitution, effectif). Un adapter en panne n'en bloque aucun autre et la page l'affiche. Le jour en cours est comparé mais exclu de la référence.

**Interface de programmation** : `/signals/api/status`, `summary`, `bundles?profile=`, `subject/<id>`, `series/<metric>/<subject>` (JSON ou CSV), `methods`.

**Page** : onglet dans `templates/security_governance.html` (bouton, panneau `tab-signals`, ligne de chargement dans `showTab`), `static/js/signals_tab.js` chargé à l'ouverture, clés `security.signals.*` et `signals.metrics.<id>.*` dans les 5 langues (et incrément du `?v=` de l'i18n). Le double chargement de Chart.js (4.4.0 par la base et 4.4.7 par la page) est supprimé au passage.

**Consommateurs** (observation seule) :
- *Investo-Meter* : continue de produire `investo:weak_signals` (lu par MED-5) ; reçoit en retour le profil *investo* en panneau « signaux croisés ». Aucun effet sur ses scores.
- *Trade-Bot* : nouvelle lecture `signal_bundles` à côté de `relations_reading` (nom distinct de l'étage « weak_signals »), sans effet sur la conviction.
- *Rapports* : la section « signaux faibles » reçoit les paquets du profil *rapport* comme entrée structurée au lieu d'être déduite du seul texte.
- *RAG* : option, résumé quotidien des paquets dans un domaine « signaux » (même mécanisme que le domaine « relations »).

### 22.9 Défauts à lever

**Bloquants pour un adapter** (corrigés dans le sous-lot qui en a besoin) :

| Défaut [V] | Adapter touché |
|---|---|
| `sentiment_score` écrasé par l'harmonisation à 60 % ; 17,5 % d'articles « deferred » | MED-1 à MED-4 : lire le score d'origine, exclure les non analysés |
| Facteur Z global : condition « bootstrap » absente de la validation (aucun événement validé), 5000 lignes ≈ 13 h, signe perdu par `abs()` | SOC-1 : lire la série signée telle quelle, sans lui prêter de sens statistique |
| Clé `Hormuz` / `Ormuz` : le delta d'Ormuz n'est jamais lu | FLX-1 |
| LSI : `hhi` et dépendance lus au mauvais niveau, volatilité des matières imbriquée un niveau trop bas : 3 composantes sur 9 mortes ; « BDI » = ETF BDRY | FLX-3 : n'utiliser que les composantes vivantes et le dire |
| Presse logistique : Bab-el-Mandeb jamais détecté (Suez le précède et partage ses marqueurs) | FLX-4 |
| Corrélations : la référence contient la fenêtre courante | MKT-1 : refait en fenêtres disjointes |
| OMEGA : un nœud absent plus de 7 jours puis revenu reçoit un nouveau `first_seen` ; les nœuds `media_<i>` ont des identifiants instables ; les nœuds `mkt_*` n'existent qu'aux niveaux HIGH/CRITICAL | SYS-1 : compter seulement les types à identifiant stable, par la table de naissances |

**Hors page, pour le lot 6c** : code mort (`anomaly_detector.py`, comparateurs sociaux v1 et v2, `technical_indicators.py`, table `weak_indicators` et ses trois lecteurs, tables SDR jamais écrites) ; lectures cassées (`facteur_z:latest`, `economic:lsi:signals`, `score`/`trend`) ; copie non servie `Flask/templates/` ; commande Telegram `/signals` à rebrancher sur le registre ; `ticker_discovery` qui compare le Facteur Z global (0 à 15) à un seuil conçu pour les secteurs.

### 22.10 Découpage proposé et calendrier des références

Le premier lot installe aussi les **enregistreurs** des séries à base lente, pour que leur référence se constitue pendant qu'on bâtit le reste.

| Sous-lot | Contenu | Références au jour de la livraison |
|---|---|---|
| **6b-5a** socle | module, `stats.py` (tests avec oracles indépendants et mutations), tables, onglet vide mais câblé, redirection de `/weak-indicators/`, i18n, état des sources ; **enregistreurs** : transit AIS, ports par port, largeur de marché, écart presse/réseaux sectoriel signé, naissances de nœuds OMEGA ; mise à jour de la page méthodologie (6b-1, 6b-2, ligne GDELT « 30 min », décisions de l'ONU, base de consensus) | commence à compter |
| **6b-5b** relations et médias | REL-1 à REL-4, MED-1 à MED-5, SOC-1 à SOC-4 (premiers panneaux, les plus riches en données au jour 0) | immédiates |
| **6b-5c** paquets | référentiel de sujets, familles, `linker`, matrice relationnelle, tiroir, fiche de signal, export CSV | — |
| **6b-5d** flux et terrain | FLX-1 à FLX-4, TER-1 (TER-2 et TER-3 en phase 2) | 14 à 28 jours |
| **6b-5e** marchés | MKT-1 à MKT-7 | immédiates (1 an de cotations) |
| **6b-5f** système | SYS-1 (désignations des nouveaux nœuds) et SYS-2 | 28 jours après 6b-5a |
| **6b-5g** consommateurs | profils d'usage, Investo, Trade-Bot (observation), rapports, RAG | — |

Chaque sous-lot passe par le même protocole que les précédents : extraits réels comme jeux d'essai, oracles indépendants, mutations, comparaison de la liste des échecs avec la branche principale. Pour les clés présentes seulement sur le serveur (`lsi:transit:volumes`, `economic:logistics_stress:history`, `port:occupancy:*`), je vous demanderai un petit relevé de production au moment du sous-lot concerné, afin de ne pas écrire un adapter sur une forme supposée.

### 22.11 Décisions à valider

1. **Six panneaux** (Relations et décisions, Médias et narratifs, Terrain, Flux et logistique, Marchés, Système) : convient-il, ou faut-il fusionner (par exemple Terrain dans Flux) ou séparer ?
2. **Règle d'indépendance** : les indicateurs dérivés (OMEGA, LSI, régime) ne comptent jamais comme confirmation, et deux signaux issus du même corpus RSS ne se confirment pas. Recommandé : oui.
3. **Seuils de départ** (2,5 / 3,5 avec persistance 2 sur 3 / 5 ; référence 28 j ; 14 observations minimum) avec réglage après quatre semaines sur le taux observé. Recommandé : oui.
4. **Séries en constitution** : visibles en gris avec « n / 28 », ou masquées ? Recommandé : visibles, case à cocher pour les masquer.
5. **Vocabulaire** : « écart à une référence », jamais « risque » ni « prévision » ; mention explicite que la valeur prédictive n'est pas établie. Recommandé : oui.
6. **Périmètre de la première version** : FIRMS et conflits ACLED/UCDP en phase 2 (pas d'historique, clés, saisonnalité) ; le SDR reste une observation hors des paquets de zone. Recommandé : oui.
7. **Portée par pays** : 35 pays pour les médias (mots-clés), ~75 pays-clés pour GDELT, 5 zones pour le Politico-mètre ; la couverture de chaque famille est affichée par sujet plutôt que d'élargir artificiellement. Recommandé : oui.
8. **Étendue des corrections** : seulement celles qui bloquent un adapter (22.9), le reste au lot 6c. Recommandé : oui.
9. **Consommateurs** : observation seule (Trade-Bot, Investo, rapports) dans 6b-5g ; pas d'alerte ni d'e-mail ; l'abonnement aux alertes de compte (« paquet convergent sur tel pays ») pourra venir ensuite. Recommandé : oui.
10. **Décisions de l'ONU comme troisième famille de corroboration** du détecteur de bascule bilatérale (aujourd'hui : mesures d'État et avis aux voyageurs). Recommandé : oui, mais dans 6b-5b, avec un essai chiffré sur les 90 jours de GDELT avant de l'activer.
11. **Ordre** : 5a, 5b, 5c d'abord pour avoir très tôt une page utilisable, puis 5d à 5g. Alternative : 5a puis 5e (marchés, références immédiates). Recommandé : l'ordre proposé.

### 22.12 Limites de cette proposition

- **Aucune donnée de production vérifiée** : tout vient de la lecture du code ; les clés API (FIRMS, AIS, ACLED, Copernicus) pourraient manquer sur le serveur, et plusieurs formes de clés Redis sont à confirmer par relevé.
- **À vérifier au début de chaque sous-lot [D]** : durée de conservation réelle de `articles` (≥ 28 j supposée, 272 854 articles sur 30 j mesurés par l'audit du tableau de bord) ; symboles couverts par `ticker_history_*` (VIX, VIX3M, taux) ; couverture de `social_propagation` ; existence de la colonne du score d'origine sur toutes les lignes.
- **Valeur prédictive non établie** : la page mesure des écarts, pas des causes. L'évaluation par `signal_events` (22.8) est la seule façon de la mesurer, et demandera plusieurs mois.
- **Taux de faux positifs estimé, pas mesuré** (22.4.3) : les distributions réelles peuvent s'écarter de l'hypothèse normale.
- **Les fiches de 22.6 et les glyphes de la matrice sont des maquettes de forme** ; leurs valeurs ne proviennent d'aucune mesure.

### 22.13 Amendements du 8 octobre : décisions confirmées, archive longue durée, SDR

#### 22.13.1 Décisions

Les **onze décisions de 22.11 sont confirmées** par l'utilisateur. Deux exigences s'y ajoutent : (1) faire du SDR un signal sur les fréquences de détresse maritime d'un couloir, en appui de l'AIS ; (2) inscrire les jeux de données dans une **base résiliente**, ou les y transférer à l'expiration, pour pouvoir travailler sur des chronologies très longues. L'utilisateur constate aussi, à juste titre, qu'une plateforme de veille à vocation scientifique n'avait pas de socle de mesure : le module le pose, et il est apparu à l'occasion de cet audit.

#### 22.13.2 Ce que montre l'inventaire des péremptions [V]

| Stockage | Constat |
|---|---|
| PostgreSQL | **aucune purge temporelle** (articles, publications sociales, relations, `indicator_timeseries`) ; pas de partitionnement ; **aucune sauvegarde décrite dans le dépôt** (ni `pg_dump`, ni archivage WAL, ni copie hors serveur, ni test de restauration) ; `deploy.ps1` ne sauvegarde que les fichiers de code, jamais la base |
| `indicator_timeseries` | permanent, 17 indicateurs fixes plus un `ticker_history_<symbole>` par ticker ; aucune contrainte d'unicité (doublons possibles, à dédoublonner à la lecture) |
| Redis, séries à 1 point par jour | `economic:*:history`, `port:occupancy:history`… : 90 points au plus, durée de vie de 7 jours renouvelée à chaque écriture : **un arrêt de plus de 7 jours efface tout**, et au-delà de 90 points la queue est coupée sans archive |
| Redis, séries courtes | `lsi:transit:history` (7 jours), `investo:facteur_z:history` (48 points), `omega:non_resonances` (500 points) |
| SQLite | `omega_timeseries` purgée à 7 jours ; `sdr.db` et `oracle_signals.db` sans purge mais **hors de toute sauvegarde** ; `sdr_fft_activity` : jusqu'à ~32 000 lignes par jour (~11,6 millions par an) |
| Prix | `ticker_history_<symbole>` : un an de cotations **écrit une seule fois au démarrage du suivi du ticker**, jamais prolongé ; l'historique d'un ticker s'arrête donc à la date de son bootstrap |
| Redis lui-même | aucune configuration de persistance (RDB/AOF) versionnée ; un guide propose `maxmemory-policy allkeys-lru`, qui évince des clés d'historique si elle est appliquée |
| Maslow | `maslow:{pays}:history` : durée de vie effective de 1 heure alors que le calcul est quotidien, donc historique probablement vide à chaque exécution [D, à vérifier] |

Les cinq pertes les plus graves aujourd'hui : (1) toutes les séries Redis seules (largeur de marché, flux refuge, concentration, stress logistique, divergence obligations/actions, ports, énergie, dépendances stratégiques, raffinage) ; (2) l'historique Maslow ; (3) le transit AIS au-delà de 7 jours ; (4) les trois bases SQLite hors sauvegarde ; (5) les journaux du Trade-Bot (courbe de valeur, historique des décisions), dans Redis seul.

#### 22.13.3 Principes de l'archive longue durée

1. **PostgreSQL est le seul système d'enregistrement.** Redis et SQLite sont des caches ou des tampons ; une série qui sert de référence est écrite en PostgreSQL à la collecte, ou copiée **avant expiration** par un archiveur.
2. **L'archiveur ne touche pas aux producteurs.** Un registre déclaratif de sources volatiles (clé Redis, forme des points, champ de date) est lu périodiquement ; chaque point est inscrit avec sa date d'origine, sous une clé d'unicité `(source, clé, instant)`. Rejouable sans doublon ; une source illisible n'arrête pas les autres.
3. **Table `series_archive(source, key, ts, value JSONB, archived_at)`** partitionnée par année sur `ts` : les vieilles années sont détachables, compressibles et sauvegardables séparément. Elle est distincte de `signal_observations` (observations quotidiennes et propres, servant à la détection) : l'une conserve des **données brutes à l'identique**, l'autre des **mesures normalisées**.
4. **Copie des bases SQLite** vers PostgreSQL de façon incrémentale (`omega_timeseries` avant sa purge de 7 jours ; `sdr_fft_daily` ; `sdr_fft_activity` réduite à des agrégats horaires par station et fréquence ; les tables de l'Oracle ensuite). Les fichiers SQLite d'origine restent en place.
5. **Enregistreur de prix quotidien** pour les actifs déclarés, avec un **rattrapage de la période maximale** disponible auprès du fournisseur (de l'ordre de plusieurs années, selon l'actif), ce qui répond aussi à l'étude sur longue durée. Les références de MKT-1 à MKT-5 s'appuient dessus plutôt que sur le seul `ticker_history_*`.
6. **Export froid mensuel** des mois clos en fichiers texte compressés (CSV ou JSONL), avec un manifeste de sommes de contrôle, lisibles sans l'application (R, Python, tableur). Pas de nouvelle dépendance : le format colonne (Parquet) pourra venir ensuite si besoin.
7. **Sauvegarde hors serveur** : ci-dessous.

#### 22.13.4 Ce que le dépôt ne peut pas faire seul : la sauvegarde de PostgreSQL

Aucune ligne de code ne remplace une copie hors du serveur. À mettre en place **côté serveur**, avec une décision de l'utilisateur sur la destination :

| Option | Couvre | Restauration | Remarque |
|---|---|---|---|
| A. Dump logique quotidien + fichiers SQLite + dump Redis, chiffrés (outil de sauvegarde à dédoublonnage), envoyés vers un stockage objet compatible S3 en Europe | tout, au jour près | restauration complète testable | simple, peu coûteuse ; **recommandée tout de suite** |
| B. Archivage continu des journaux de transaction (pgBackRest ou WAL-G) vers le même stockage | PostgreSQL, à la seconde près | retour à un instant donné | plus lourde ; à ajouter si la perte d'une journée n'est pas acceptable |
| C. Instantanés disque de l'hébergeur | tout le serveur | selon l'hébergeur | utile en complément, pas en remplacement (même fournisseur, même panne) |

Il faut en tout cas un **test de restauration** régulier (sur une machine jetable) : une sauvegarde jamais restaurée n'est pas une sauvegarde. Relevé de l'état actuel à faire sur le serveur (lecture seule) :

```bash
crontab -l; systemctl list-timers --no-pager | head -20; ls -la /var/backups | head
df -h / /var; free -m | head -2
cd /var/www/geopol && set -a && . ./.env && set +a
psql "$DATABASE_URL" -Atc "SELECT pg_size_pretty(pg_database_size(current_database()));"
psql "$DATABASE_URL" -Atc "SELECT relname, pg_size_pretty(pg_total_relation_size(oid)) FROM pg_class WHERE relkind='r' AND relnamespace='public'::regnamespace ORDER BY pg_total_relation_size(oid) DESC LIMIT 12;"
psql "$DATABASE_URL" -Atc "SHOW archive_mode; SHOW wal_level;"
redis-cli config get maxmemory-policy; redis-cli config get appendonly; redis-cli config get save
ls -la instance/*.db 2>/dev/null
```

#### 22.13.5 Sous-lot ajouté : 6b-5a0, avant tout le reste

Chaque jour de retard perd des points irrécupérables et retarde la constitution des références. Le premier sous-lot est donc **6b-5a0, archive longue durée** : table `series_archive` partitionnée, archiveur des séries volatiles de 22.13.2 (registre déclaratif), copie incrémentale de `omega_timeseries` et de `sdr_fft_daily`, tâche Celery planifiée toutes les 6 heures, état publié (`archive:status`), tests (idempotence, panne partielle, formes réelles des points), et la partie 23 de ce document (guide d'exploitation : sauvegardes, restauration, export froid). Les enregistreurs de prix et les copies SQLite plus lourdes (`sdr_fft_activity`, Oracle) viennent en 6b-5a.

#### 22.13.6 SDR : ce que le code permet, ce qu'il ne permet pas, et la proposition

**Le code aujourd'hui [V].** Seuls des récepteurs **distants de tiers** sont utilisés (KiwiSDR et OpenWebRX), saisis à la main : aucun récepteur local, aucun récepteur d'Ormuz, de Malacca, de Suez ni de Bab-el-Mandeb dans le code (la liste réelle est en base de production, non vérifiée ici). KiwiSDR couvre 0 à 30 MHz : **MF et HF, pas de VHF**. Seules deux fréquences maritimes sont suivies par défaut (2182 kHz voix, 8414 kHz appel sélectif numérique) ; absentes : 2187,5 kHz, le canal 16 en VHF (156,8 MHz), NAVTEX (518 et 490 kHz), 4125, 6215 et la balise 406 MHz. La mesure est une **occupation de bande** (fenêtre de ±1,5 % des cases du spectre, de l'ordre de ±440 kHz si le spectre compte 1 024 cases [D]), sans démodulation ni décodage : on ne peut pas distinguer une détresse du trafic courant, et 2182 et 2187,5 kHz tombent dans la même case. 17 stations « en ligne » sont tirées au hasard à chaque cycle de 10 minutes, et la référence est la moyenne des dix dernières lignes de la fréquence, soit à peu près le cycle précédent avec un autre sous-ensemble de stations : **ce n'est pas une référence statistique**. La triangulation donne un rayon de plusieurs centaines de kilomètres (modèle d'ionosphère inadapté à 2 MHz).

**Ce que la physique permet [connaissance générale, pas déduite du code].**

| Fréquence | Propagation | Portée utile pour un couloir |
|---|---|---|
| 2182 kHz (voix), 2187,5 kHz (appel sélectif numérique) | onde de sol maritime, quelques centaines de km | un récepteur à moins de ~300 km du couloir peut la capter ; un récepteur lointain ne le peut pas |
| 8414,5 kHz et autres bandes HF de détresse | réflexion ionosphérique, aléatoire, jour et nuit | portée de plusieurs milliers de km, mais **aucune attribution à un couloir** |
| Canal 16 VHF (156,8 MHz) | portée optique, ~40 km | **impossible** sans récepteur sur place |

**Proposition (TER-4).** Un signal honnête est « *activité radio MF/HF maritime anormale vue par n stations situées à moins de X km du couloir* », jamais « détresse dans le couloir ». Il exige :

1. **un panneau fixe de stations par couloir** (au lieu du tirage au hasard), choisi par distance au couloir et par bande ; il faut pour cela la liste des stations de la base de production (relevé à fournir : `SELECT name, type, lat, lon, status FROM websdr_servers`, ou la table équivalente) ;
2. **une mesure en bande étroite** sur 2182 et 2187,5 kHz (la fonction de zoom de KiwiSDR, ou à défaut un étiquetage clair d'« occupation de bande ») ;
3. **une référence par station, fréquence et heure du jour** (médiane et MAD sur 28 jours, par heure), seule façon d'éviter de confondre la nuit avec une anomalie ;
4. **un agrégat par couloir** : nombre de stations régionales dont l'écart dépasse le seuil au même moment, plutôt qu'une station isolée ;
5. **l'archivage horaire par station et fréquence** en PostgreSQL (22.13.3), pour pouvoir rejouer et étudier.

Deux pistes plus fortes, à décider plus tard : **décoder l'appel sélectif numérique** (2187,5 et 8414,5 kHz), dont les alertes de détresse portent l'identifiant du navire, la nature de la détresse et, si le navire l'a transmise, sa position : ce serait un événement attribuable, pas une variation de puissance, au prix d'un décodeur et d'un flux audio des récepteurs distants (étude préalable : disponibilité, légalité de la réception dans chaque pays hôte, charge) ; et une **famille d'incidents maritimes déclarés** par des centres officiels ou professionnels pour les couloirs concernés (Ormuz, mer Rouge et golfe d'Aden, Malacca), à auditer (existence d'un flux exploitable, licence, fraîcheur) : TER-5, **non vérifié**. Pour la VHF, le canal d'AIS (161,975 et 162,025 MHz) est déjà couvert par les agrégateurs d'AIS qui alimentent FLX-1.

#### 22.13.7 Découpage mis à jour

| Sous-lot | Contenu |
|---|---|
| **6b-5a0** | archive longue durée (22.13.5) ; guide d'exploitation des sauvegardes |
| 6b-5a | socle de la page ; enregistreurs (transit AIS, ports par port, largeur de marché, écart sectoriel signé, naissances de nœuds OMEGA, **prix quotidiens avec rattrapage long**, **SDR agrégé par heure**) ; page méthodologie |
| 6b-5b à 6b-5g | inchangés ; TER-4 (SDR) rejoint 6b-5d une fois le panneau de stations connu ; TER-5 (incidents maritimes) selon l'audit |

## 23. Lot 6b-5a0 : archive longue durée (8 octobre 2026)

Première pierre du socle de mesure (22.13) : les séries qui expirent sont copiées dans PostgreSQL avant de disparaître. Aucun producteur n'est modifié ; rien n'est lu ni écrit ailleurs que dans la nouvelle table.

### 23.1 Ce qui a été fait

| Élément | Détail |
|---|---|
| Table `series_archive` | `(source, key, ts)` en clé primaire, `granularity` (`day` ou `instant`), `value` en JSONB (le point du producteur, à l'identique), `first_archived_at` et `archived_at`. **Partitionnée par année** sur `ts` ; une partition est créée à la demande (verrou consultatif : deux workers ne la créent pas ensemble). |
| Écriture | idempotente : un point déjà archivé avec la même valeur n'est pas réécrit ; un point dont la valeur a changé est mis à jour (le producteur réécrit le point du jour à chaque exécution, la dernière valeur de la journée est la bonne) ; un doublon dans un lot garde le dernier. Les NaN et infinis deviennent `null`, les caractères NUL sont retirés (JSONB les refuse). |
| 16 séries Redis | `economic:{carry_trade,cascade_index,correlations,market_regime,logistics_stress,breadth,refuge_flow,concentration,bond_equity_divergence}:history`, `economic:icr:*:history` (un par pays), `port:occupancy:history`, `energy:esi:history`, `strategic:deps:history` (texte JSON dans du JSON, décodé deux fois), `oil:refining:history`, `lsi:transit:history` (relevés AIS), `investo:facteur_z:history`. Lues dans Redis lui-même, **jamais dans le miroir SQLite de `redis_get`** (une copie plus ancienne ne doit pas remplacer un point plus récent). |
| 2 tables SQLite | `omega_timeseries` (`omega.db`, purgée à 7 jours côté OMEGA) et `sdr_fft_daily` (`sdr.db`, sans purge mais sans sauvegarde). Ouvertes **en lecture seule** (le mode WAL d'un écrivain actif se lit sans le gêner), reprise incrémentale depuis le dernier point archivé, avec une marge (6 h, 48 h pour le SDR) pour ne pas perdre un point écrit tard. |
| Tâche Celery | `geopol.archive.archive_volatile_series`, file `data`, Beat à 1 h 25, 7 h 25, 13 h 25 et 19 h 25 (UTC) ; verrou de déduplication de 900 s. Les producteurs économiques tournent jusqu'à 22 h 35 : le passage de 1 h 25 enregistre la dernière valeur de la veille. |
| Compte rendu | Redis `archive:status` (3 jours) : par série, clés lues, points, nouveaux, mis à jour, inchangés, écartés (`no_ts`, `bad_ts`), clés absentes, erreurs ; totaux de l'archive par source. |

Garanties : un point **sans date lisible n'est jamais daté « maintenant »** (écarté et compté), de même qu'une date hors de 2000 à l'année prochaine ; une source ou une clé illisible n'arrête pas les autres ; Redis indisponible = passage en échec sans rien écrire ; une clé absente est listée mais n'est pas une erreur ; une date sans fuseau est lue comme UTC quel que soit le fuseau de la machine.

Exclus volontairement (raisons dans `sources.py`) : `omega:non_resonances` (état recalculé et répété à chaque balayage, pas une série), `omega:node_history` (carte, pas une série), `maslow:*:history` (durée de vie réelle de 1 heure : rien à lire), journaux du Trade-Bot (formes à relever).

### 23.2 Mise en service

1. `.\deploy\deploy.ps1 root@geopolanalytics.fr` (aucune dépendance nouvelle : `requirements.txt` n'est pas touché).
2. **Redémarrer les workers Celery et le Beat** (nouvelle tâche et nouvelle ligne de planification).
3. Premier passage et contrôle (la table et sa première partition sont créées au premier passage) :

```bash
cd /var/www/geopol && set -a && . ./.env && set +a
.venv/bin/python -c "import Flask.tasks.archive_tasks as t; print(t.archive_volatile_series.apply_async(queue='data').id)"
sleep 20; journalctl --since "2 minutes ago" --no-pager | grep "\[ARCHIVE\]"
psql "$DATABASE_URL" -c "SELECT source, count(*) AS points, count(DISTINCT key) AS series, min(ts)::date AS premier, max(ts)::date AS dernier FROM series_archive GROUP BY 1 ORDER BY 1;"
psql "$DATABASE_URL" -c "\d+ series_archive" | tail -8
redis-cli get archive:status | python3 -c "import json,sys; d=json.load(sys.stdin); print('ok' if d['ok'] else 'ERREURS', d['error']); [print(k, {x: v[x] for x in ('keys','points','inserted','absent','errors') if v.get(x)}) for k, v in d['redis'].items()]; print({k: (v['inserted'], v['absent'], v['error']) for k, v in d['sqlite'].items()})"
# relance : doit tout trouver inchangé (nouveaux : 0)
.venv/bin/python -c "import Flask.tasks.archive_tasks as t; print(t.archive_volatile_series.apply_async(queue='data').id)"; sleep 20
journalctl --since "1 minute ago" --no-pager | grep "\[ARCHIVE\]"
```

Attendu au premier passage : ligne `[ARCHIVE] ok : N point(s) nouveau(x)…` avec N de l'ordre de quelques centaines à quelques milliers (jusqu'à 90 points par série quotidienne, ~330 relevés AIS, les 7 jours d'OMEGA) ; au second passage, `0 point(s) nouveau(x)`. Une clé listée dans `absent` n'est pas une panne : la série n'a pas encore été écrite (par exemple `economic:icr:*:history` tant que le calcul de l'ICR n'a pas tourné). Une base SQLite `absent: true` veut dire que le fichier n'a pas été trouvé dans `instance/` ni `Flask/instance/` : `ls instance/*.db Flask/instance/*.db`, puis `GEOPOL_INSTANCE_DIR=<dossier>` dans `.env` si nécessaire.

### 23.3 Lire les longues chronologies

```sql
-- une série quotidienne, du plus ancien au plus récent
SELECT ts::date AS jour, value->>'score' AS score, value->>'level' AS niveau
FROM series_archive WHERE source = 'redis' AND key = 'economic:cascade_index:history' ORDER BY ts;
-- transit d'un passage, relevé par relevé
SELECT ts, (value->'passages'->>'Ormuz')::int AS navires
FROM series_archive WHERE source = 'redis' AND key = 'lsi:transit:history' ORDER BY ts;
-- export CSV pour un tableur, R ou Python
\copy (SELECT ts, value FROM series_archive WHERE key = 'economic:breadth:history' ORDER BY ts) TO 'breadth.csv' CSV HEADER
```

### 23.3 bis Premier passage en production et correctif des partitions (8 octobre 2026)

Premier passage sur le serveur : **17 943 points en 1,3 s** (1 723 dans 18 séries Redis, 14 550 points d'OMEGA sur 26 métriques, 1 670 lignes du SDR sur 14 fréquences depuis le 19 avril), aucune erreur, aucune clé absente. L'historique du SDR existe donc sur six mois ; celui d'OMEGA sur sept jours seulement, comme prévu.

Le `\d+ series_archive` du serveur a montré un défaut de la première version : la partition 2026 était bornée **en heure de Paris** (`FROM ('2026-01-01 00:00:00+01')`) parce que PostgreSQL lit un littéral de date sans fuseau dans le fuseau de la session. Conséquence, reproduite sur une base locale en session `Europe/Paris` : un point daté du 31 décembre 2026 entre 23 h et minuit UTC n'avait **aucune partition** (« no partition of relation found »). Sans effet avant la fin de l'année, mais à corriger avant. Le correctif :

- les bornes portent leur fuseau (`'2026-01-01 00:00:00+00'`) et la transaction d'écriture se déroule en UTC (`SET LOCAL TIME ZONE 'UTC'`) ;
- **réparation automatique** de la partition déjà créée : au premier passage après le déploiement, toute partition dont les bornes ne sont pas l'année UTC est détachée, ses lignes sont reversées dans la table (elles retrouvent leur partition d'année UTC, avec leurs horodatages d'archivage inchangés), puis elle est supprimée, le tout dans la transaction ; le journal affiche `[ARCHIVE] partitions refaites en bornes UTC : series_archive_y2026` ;
- **délai de verrou de 15 secondes** pour la réparation : une session de lecture restée ouverte (un `psql` oublié) bloque `DETACH PARTITION` ; sans délai, la tâche attendrait jusqu'à sa limite de temps en tenant le verrou consultatif. Avec le délai, la passe échoue vite (erreur comptée dans `archive:status`, rien n'est modifié) et la suivante répare dès que la session est fermée ;
- tests : points autour du Nouvel An dans trois fuseaux de session (UTC, Europe/Paris, Pacifique/Auckland) sans « réparation » inutile, reconstruction d'une table à l'état de la production sans perdre ni modifier une ligne (horodatages d'archivage compris), partition d'une année voisine créée au besoin, table déjà correcte laissée telle quelle, session de lecture oubliée ;
- **simulation à l'échelle de la production** (17 943 lignes dans une partition en heure de Paris, session `Europe/Paris`) : réparation et écriture en **0,1 s**, somme de contrôle de toutes les lignes identique avant et après, bornes `00:00:00+00`.

Contrôle après déploiement :

```bash
psql "$DATABASE_URL" -c "SET TIME ZONE 'UTC'; SELECT c.relname, pg_get_expr(c.relpartbound, c.oid) FROM pg_inherits i JOIN pg_class c ON c.oid = i.inhrelid WHERE i.inhparent = 'series_archive'::regclass;"
psql "$DATABASE_URL" -c "SELECT count(*) FROM series_archive;"      # inchangé (17 943 ou plus)
```

Attendu : `FOR VALUES FROM ('2026-01-01 00:00:00+00') TO ('2027-01-01 00:00:00+00')` et un nombre de lignes qui n'a pas diminué.

### 23.4 Ce que l'archive ne couvre pas encore

- **Les sauvegardes**, point unique de défaillance (22.13.4) : tant qu'il n'existe pas de copie de PostgreSQL hors du serveur, l'archive protège contre l'expiration, pas contre la perte du disque. Mesure provisoire, sans destination externe (protège contre une fausse manœuvre, pas contre la perte du serveur) :

```bash
install -d -m 700 /var/backups/geopol-db
cat >/etc/cron.daily/geopol-pgdump <<'SH'
#!/bin/sh
set -e
cd /var/www/geopol && set -a && . ./.env && set +a
pg_dump --format=custom --file="/var/backups/geopol-db/geopol-$(date +%F).dump" "$DATABASE_URL"
find /var/backups/geopol-db -name 'geopol-*.dump' -mtime +14 -delete
SH
chmod 700 /etc/cron.daily/geopol-pgdump
```

  La copie hors serveur chiffrée (option A de 22.13.4) reste à décider.
- Journaux du Trade-Bot, historique Maslow (défaut de durée de vie à confirmer), tables de l'Oracle, `sdr_fft_activity` (agrégats horaires prévus en 6b-5a), prix quotidiens avec rattrapage long (6b-5a) : à venir.
- `indicator_timeseries` n'a pas de contrainte d'unicité (doublons possibles) : à dédoublonner à la lecture.

### 23.5 Vérifications

- **89 tests** (`Flask/modules/archive/tests/test_archive.py`) : 73 sans base, **16 de plus sur un vrai PostgreSQL 16** (`ARCHIVE_TEST_DATABASE_URL`, schéma jetable) : comptes nouveaux / mis à jour / inchangés, lots de plusieurs pages, partition créée par année, **huit fils créant en même temps les mêmes douze partitions**, NaN et caractères NUL, filtre de dates. Les formes de points sont celles des producteurs (relevées dans leur code, pas extraites de la production) ; un test de contrat vérifie que chaque clé du registre est écrite par un producteur du dépôt (un producteur qui renomme sa clé fait échouer le test au lieu de rendre l'archive muette).
- **35 mutations** : verrou des partitions, mise à jour conditionnelle, doublons de lot, second décodage JSON, bornes de dates, date « maintenant » par défaut, fuseau local, normalisation des fractions de seconde pour Python 3.10, ouverture SQLite en écriture, marge de reprise, isolation des erreurs, statut d'échec de la tâche, ligne du Beat, et, pour le correctif des partitions (8 octobre), fuseau de la transaction, littéral des bornes, réparation absente, lignes non recopiées, horodatages d'archivage réinitialisés, partition d'année voisine non créée, table ancienne conservée, délai de verrou : **toutes détectées**. Huit survivaient au premier essai ; elles ont mené à des tests de plus et à l'isolement de `normalise_iso` et `open_readonly`. La première exécution sur le vrai PostgreSQL a aussi révélé qu'une table partitionnée refuse `RETURNING xmax` : remplacé par la colonne `first_archived_at`.
- **pytest** (`Flask/modules`, `Flask/economic`, `Flask/tasks`, `Flask/utils`, sans PostgreSQL) : **1 734 réussis** (1 659 avant ce lot), **28 échecs et 26 erreurs, la même liste de 54 identifiants que la branche principale** (aucun nouvel échec).
- **Essai bout en bout** : vrai Redis (parcours `SCAN`, sérialisation exacte de `redis_set`), vraie tâche Celery exécutée sur place, vrai PostgreSQL, vraies bases SQLite (celle du SDR en mode WAL). Premier passage : **1 863 points** (1 303 Redis dans 18 séries, 500 OMEGA, 60 SDR), partition `series_archive_y2026` créée ; deuxième passage : **0 nouveau** ; le point du jour réécrit par le producteur et la ligne du jour du SDR sont **mis à jour** (le dernier score est bien celui qui est archivé), la reprise SQLite repart deux jours en arrière (marge de 48 h) ; aucune erreur, aucune clé absente.
- **Non vérifié ici** : le contenu réel de la production (formes de points confirmées par le code, pas par un relevé), l'emplacement exact de `omega.db` et `sdr.db` sur le serveur (recherchés dans `instance/` et `Flask/instance/`, ou `GEOPOL_INSTANCE_DIR`), la taille de l'archive après quelques mois (estimation : quelques dizaines de milliers de points par jour au plus, dont l'essentiel pour les relevés AIS), l'effet d'une éventuelle politique d'éviction de Redis (`maxmemory-policy allkeys-lru`) sur les clés lues.

## 24. Lot 6b-5a : socle de mesure des signaux faibles et onglet SIGNAUX FAIBLES (8 octobre 2026)

Ce lot pose le **socle de mesure** dont l'audit de la partie 22 avait constaté l'absence : chaque grandeur suivie est désormais enregistrée jour par jour, comparée à sa propre référence glissante, et classée selon un protocole unique. Il livre aussi la page qui l'affiche. Il ne couvre volontairement qu'une partie des mesures (voir 24.4) : les relations bilatérales, les médias, les prix et le SDR viennent aux sous-lots suivants.

### 24.1 Ce qui est fait

- **Module `Flask/modules/weak_signals/`** : `stats.py` (z robuste, rang percentile, différence de Fisher, plancher de la MAD), `detect.py` (référence glissante, persistance, niveaux), `registry.py` (16 mesures, lignées, mises en garde, unités), `store.py` (tables `signal_observations`, `signal_events`, `omega_node_births` dans PostgreSQL), `recorders.py` (lecture des sources déjà archivées ou publiées), `runner.py` (un passage : enregistrer, détecter, publier), `view.py` + `routes.py` (API en lecture, export CSV).
- **Tâche Celery** `geopol.weak_signals.record_and_detect` (file `data`, Beat `weak-signals-record`, minute 40 de chaque heure, verrou anti-doublon). Statut publié dans Redis : `weak_signals:status` (passage, enregistreurs, couverture par mesure), `weak_signals:signals` (signaux courants). Un enregistreur en panne n'arrête ni les autres ni la détection : son erreur est comptée et affichée.
- **Onglet SIGNAUX FAIBLES** dans `/security-governance` (ancre `#signaux`), en cinq langues, avec sa légende, ses chiffres clés, la liste des signaux (carte dépliable : mesure, méthode, référence, limites), le graphique d'une série (valeur, médiane et bande de référence, Chart.js déjà chargé par la page de base) et le tableau de toutes les séries avec leur progression vers l'effectif minimal. `/weak-indicators` et `/weak-indicators/` redirigent vers cet onglet (302 pour l'instant : une redirection permanente pourra suivre quand l'adresse sera stabilisée).
- **Supprimés** : l'ancienne page `weak_indicators.html` et ses deux scripts (`weak-indicators.js`, `weak-indicators-unified.js`), qui n'affichaient plus rien de fiable (partie 22.2). Le lien du chat OMEGA pointe vers le nouvel onglet.
- **Page méthodologie** mise à jour : GDELT (fichiers ouverts de 15 minutes lus toutes les heures, et non plus « 30 minutes »), compteur de sources, collecteurs des mesures d'État et du Conseil de sécurité, et un nouveau paragraphe « Signaux faibles » (ancre `#weak-signals`) qui décrit le protocole de 24.3 dans les mêmes termes que l'onglet.

### 24.2 Corrections de la partie 22

| Point | Partie 22 | Valeur retenue | Pourquoi |
|---|---|---|---|
| Plancher relatif de la MAD (22.4.2) | 5 % de \|médiane\| | **1 %** par défaut, plus un plancher absolu propre à chaque mesure | à 5 %, une série à variation réelle de quelques pour cent ne produisait presque jamais d'écart : sur des séries simulées de bruit, le taux d'alerte « actif » tombait à 0,04 %, signe d'un détecteur aveugle |
| Taux de faux positifs (22.4.3) | « environ 1,2 % » (loi normale) | **mesurés sur du bruit, avec une référence de 28 jours** : ≈ 3 % de « surveiller » et ≈ 0,05 % d'« actif » | une référence de 28 valeurs est elle-même estimée : ses quantiles sont plus étalés que ceux d'une loi normale connue, d'où plus de dépassements du seuil bas ; la persistance exigée pour « actif » ramène le taux à environ un dixième de pour mille |

Conséquence pratique : pour N séries lues chaque jour, on attend par pur hasard environ **0,03 × N « surveiller » par jour** (soit un par jour pour une trentaine de séries) et un « actif » tous les 2 000 relevés environ, c'est-à-dire, pour N = 30, un tous les deux mois environ. Le nombre réel de séries sera connu au premier passage (24.5). Un « actif » est rare par construction : c'est sa rareté qui lui donne du sens. Les seuils (2,5 / 3,5 / 5) restent des valeurs de départ, à régler sur le taux observé après quatre semaines, comme décidé en 22.11.

### 24.3 Protocole appliqué (décisions 22.11 mises en œuvre)

- **Référence** : les 28 jours qui **précèdent** le jour lu (le jour lu et les jours futurs n'en font jamais partie), au moins 14 valeurs ; en dessous, la série est « en constitution », visible en gris avec son avancement (n / 14), jamais comme un écart.
- **Écart** : z robuste = 0,6745 · (x − médiane) / MAD, la MAD étant relevée par le plancher ci-dessus ; comptages passés en log(1 + x) ; rang percentile calculé en rang moyen (les égalités ne penchent d'aucun côté).
- **Niveaux** : *surveiller* \|z\| ≥ 2,5 sur le dernier relevé ; *actif* \|z\| ≥ 3,5 sur au moins 2 des 3 derniers relevés, **de même sens** ; *extrême* \|z\| ≥ 5 dans un relevé actif.
- **Effectif minimal** (règle des petits nombres) : pour le transit AIS, aucun écart sous une médiane de référence de 20 navires par jour : un navire de plus ou de moins ne signale rien (statut « effectif trop faible »).
- **Indépendance** : chaque mesure porte sa **lignée** (`ais`, `prices`, `rss`, `social`, `optical`…) et un drapeau « dérivée » quand elle recombine d'autres signaux (les sept indices composites de marché, le score et les composantes du LSI, les naissances de nœuds OMEGA). Une mesure dérivée, ou deux mesures de même lignée, **ne corroborent jamais** : le regroupement par paquets (6b-5c) comptera des familles distinctes, pas des signaux.
- **Vocabulaire** : « écart à une référence » ; jamais « risque » ni « prévision ». Chaque mesure affiche sa méthode et ses limites (19 mises en garde codées, traduites).
- **Honnêteté des états** : série périmée (dernier jour > 3 jours) = aucun écart calculé sur du vieux ; valeur absente, dispersion nulle, effectif trop faible : états distincts, jamais confondus avec « rien à signaler ».

### 24.4 Les 16 mesures de ce lot, et ce qu'elles ne sont pas

| Panneau | Mesure | Source (déjà archivée ou publiée) | Remarque |
|---|---|---|---|
| Flux et logistique | `log.ais_transit` | médiane quotidienne des transits AIS par détroit (archive) | comptage, log(1 + x), effectif minimal 20 |
| | `log.port_activity` | activité portuaire optique (archive) | |
| | `log.lsi_score`, `log.lsi_component` | score et composantes du LSI (archive) | **dérivées** |
| Marchés | `mkt.breadth_sp_div`, `mkt.breadth_ndx_div` | largeur de marché (archive) | prix |
| | 7 indices composites (`cascade`, `carry_trade`, `correlation_regime`, `regime_score`, `bond_equity_divergence`, `refuge_flow`, `concentration`) | archive | **dérivées** |
| Médias et narratifs | `soc.fz_global`, `soc.fz_sector` | Facteur Z (`indicator_timeseries`) et z signé par secteur Investo (Redis) | RSS et réseaux sociaux : un seul corpus |
| Système | `sys.omega_new_nodes` | naissances de nœuds du graphe OMEGA | **dérivée** ; les identifiants instables `media_*` sont exclus |

Ce lot **ne contient pas** : les relations bilatérales et les décisions de l'ONU (6b-5b), les prix quotidiens avec rattrapage long et le SDR horaire (6b-5a-bis, il faut la liste des stations), FIRMS, ACLED et UCDP (phase 2), les paquets, la matrice d'États, les fiches d'État et l'export (6b-5c). Les panneaux « Relations et décisions » et « Terrain » restent donc vides, et l'onglet l'indique (couverture affichée par famille) plutôt que de les laisser croire à un calme.

### 24.5 Mise en service

1. Déployer (`.\deploy\deploy.ps1 root@geopolanalytics.fr` ; aucune dépendance nouvelle, `requirements.txt` n'a pas changé), puis **redémarrer les workers Celery et le Beat** (nouvelle tâche, nouvelle ligne du Beat).
2. Lancer un premier passage sans attendre l'heure suivante :

```bash
cd /var/www/geopol && set -a && . ./.env && set +a
.venv/bin/python -c "from Flask.tasks.weak_signals_tasks import record_and_detect as t; print(t.apply_async(queue='data').id)"
sleep 30; journalctl --since "2 minutes ago" --no-pager | grep "\[SIGNAUX\]"
```

3. Contrôler :

```bash
psql "$DATABASE_URL" -c "SELECT metric, count(DISTINCT subject) AS sujets, count(*) AS jours, min(day), max(day) FROM signal_observations GROUP BY metric ORDER BY metric;"
redis-cli get weak_signals:status | python3 -c "import json,sys; d=json.load(sys.stdin); print('ok' if d['ok'] else 'ERREURS', d['errors']); print({k: (v['observations'], v['error']) for k, v in d['recorders'].items()}); print(d['levels'], d['seconds'], 's')"
```

   Attendu : une ligne `[SIGNAUX] … observation(s) écrite(s)`, **aucune erreur**, un enregistrement par jour d'historique déjà disponible (les séries archivées, le Facteur Z et les naissances OMEGA sont rejoués sur 120 jours), des séries « en constitution » pour celles qui n'ont pas encore 14 jours, et souvent **aucun signal** au premier passage. Puis ouvrir `https://geopolanalytics.fr/security-governance#signaux`.
4. Un passage est idempotent (clé `metric, subject, jour`) : le relancer ne crée pas de doublon, il corrige la valeur du jour si la source l'a révisée.

### 24.6 Vérifications

- **125 tests** dans `Flask/modules/weak_signals/tests/` (119 sans base) (cœur statistique, pipeline, API, interface), dont ceux qui exigent un vrai PostgreSQL 16 (`ARCHIVE_TEST_DATABASE_URL`) ; les oracles sont indépendants du code (calculs numpy, formes des points relevées dans le code des producteurs, pas dans la production) ; simulations à graine fixe pour les taux d'alerte.
- **Mutations** : le cœur statistique et le pipeline ont été attaqués par mutations ; l'API, la mise en forme, le câblage et l'interface ont subi 30 mutations (borne de la bande, unité d'origine après log, fenêtre, tri des signaux, validation des paramètres, détails d'erreur masqués, en-tête de téléchargement, NaN, redirection avec et sans barre finale, ouverture par l'ancre, chargement de Chart.js, clé de traduction des identifiants à point…). Premier essai : 6 survivantes, qui ont mené à des tests de plus (valeurs non finies, colonnes de référence du CSV, bloc exact d'ouverture par l'ancre, clé JS comparée à celle du registre). **Deux restent, équivalentes** : `if d != day or True` (condition toujours vraie, code identique) et « le niveau ignore le statut » (quand le statut n'est pas « ok », l'écart est absent, et la classification d'un dernier relevé sans écart rend déjà « aucun ») ; la protection réelle de la référence (jour courant exclu) est testée dans le cœur statistique.
- **Chromium** (harnais Playwright avec les vraies réponses de l'API sur le vrai gabarit) : les cinq langues sans clé brute, nombres et dates au format de la langue, unités traduites, légende, carte dépliable, graphique, tableau des séries, ouverture directe par `#signaux`, aucune erreur de console. Il a révélé et fait corriger : des libellés de mesure non traduits (identifiants à point lus comme des chemins par le moteur de traduction), un format de nombre anglo-saxon en français, des unités affichées brutes.
- **pytest complet** (`Flask/modules`, `Flask/economic`, `Flask/tasks`, `Flask/utils`, sans PostgreSQL) : **1 854 réussis** (1 734 avant ce lot), **28 échecs et 26 erreurs, la même liste de 54 identifiants que la branche principale** (dépendances absentes de l'environnement d'essai : aucun nouvel échec). Avec PostgreSQL, les modules `archive` et `weak_signals` : 214 réussis.
- **Non vérifié ici** : le contenu réel de la production (les mesures n'ont jamais tourné sur les vraies séries ; les formes viennent du code des producteurs), le premier remplissage sur 120 jours (durée et volume), le rendu sur de petits écrans autres que celui du harnais.

### 24.7 Limites et suite

- **Mesures dérivées** : leur écart est affiché, mais n'est jamais compté comme une corroboration (24.3).
- **Un seul corpus pour les médias** : le Facteur Z et les secteurs Investo lisent les mêmes articles ; leur accord n'est pas une confirmation.
- **Plancher absolu** : les valeurs du registre (`floor_abs`) sont des choix de départ, à revoir avec les premières semaines de données.
- **Défauts de la partie 22.9 non bloquants** : renvoyés au lot 6c comme décidé.
- **Suite** : 6b-5a-bis (prix quotidiens avec rattrapage de la période maximale ; SDR agrégé par heure, sur un panneau fixe de stations, mesure en bande étroite et référence par station et par heure, jamais « détresse dans le couloir X » seulement des anomalies MF/HF vues par des stations régionales), puis 6b-5b (relations bilatérales et médias, décisions de l'ONU comme troisième famille de corroboration du détecteur bilatéral, après essai sur 90 jours de GDELT), 6b-5c (paquets, matrice, fiche d'État, export), 6b-5d à 6b-5g.

## 25. Lot 6b-5a-bis : prix quotidiens à historique long et agrégats horaires du SDR (8 octobre 2026)

Ce sous-lot complète l'archive de la partie 23 avec les deux séries que 22.13.3 réclamait encore : les **prix quotidiens**, rattrapés sur toute la période que le fournisseur donne, et l'**agrégat horaire du SDR par station et par fréquence**. Il ne crée aucun signal : il met de la donnée durable à la disposition des signaux de marché (6b-5e) et du signal radio MF/HF (6b-5d).

### 25.1 Ce qui est fait

- **Agrégats horaires du SDR** (`sdr_fft_hourly`, dans `Flask/modules/archive/sources.py`). La table `sdr_fft_activity` reçoit un relevé par station, fréquence et passage (toutes les 10 minutes), **sans purge ni sauvegarde** : des millions de lignes par an. L'archive en garde, **par heure, station et fréquence** : nombre de relevés et de relevés réels, signaux (somme et maximum), niveau moyen, minimal et maximal en dB, rapport signal / bruit et plancher de bruit moyens, relevés actifs, anomalies. La station est la colonne `source` (le scan Celery y écrit le nom de la station). Les relevés **« périmés »** (`data_state = 'stale'` : la dernière donnée réelle rejouée telle quelle quand aucune station ne répond) et **« indisponibles »** sont **comptés** (`n`) mais **exclus de toute moyenne** : sans cela, un rejeu figerait la variance que la référence par station et par heure doit mesurer. Séries `sqlite:sdr_fft_hourly`, clé `sdr_fft_hourly:{station}:{fréquence}`, granularité `hour`, reprise alignée sur le début d'heure (une heure n'est jamais recalculée à partir d'une partie seulement de ses relevés). **Ne sont pas archivées** (elles restent dans le fichier SQLite d'origine) : les lignes simulées (`source` = « simulation », février-mars 2026) et la fréquence **121,5 MHz** (détresse aérienne, interdite à la surveillance par le SDR ; un test relit la liste du service pour que l'exclusion la contienne toujours). Les lignes de l'ancienne version (`source` = « real », station non conservée) sont rangées sous la station **« inconnue »**.
- **Enregistreur de prix quotidiens** (`Flask/modules/archive/prices.py`, tâche `geopol.archive.record_daily_prices`). **95 actifs déclarés** : 15 indices, 2 de volatilité (VIX, VIX 3 mois), 4 taux américains, 8 changes, 7 cryptomonnaies, 20 matières premières, 17 fonds cotés, 22 actions (dont les proxys boursiers des matériaux stratégiques). Source `prices:yfinance`, clé = symbole, une ligne par séance : `open`, `high`, `low`, `close`, `adj_close`, `volume`.
  - **Rattrapage de la période maximale** (`period='max'`) pour tout actif sans séance archivée ; les autres reprennent **7 jours avant leur dernière séance** ; **resynchronisation complète le dimanche** (3 h 20 UTC), parce qu'un dividende ou un fractionnement réécrit la clôture ajustée de tout le passé.
  - **Univers vérifié par test** : tout symbole que la plateforme lit déjà (catalogues du connecteur yFinance, actifs du Trade-Bot, indices de largeur de marché, proxys boursiers des 23 matériaux) doit figurer dans l'univers ; un symbole oublié fait échouer le test.
  - **Séance du jour marquée `partial`** (date UTC égale ou postérieure à aujourd'hui) puis réécrite à l'exécution suivante ; passage quotidien à **0 h 50 UTC**, donc les séances de la veille sont closes. Les lecteurs qui veulent des séances closes écartent `partial`.
  - **Cours négatifs acceptés** (pétrole WTI, 20 avril 2020 : −37,63) : on ne rejette que l'absent, le non numérique et l'infini.
  - **File `slow`** (une place, tâches de plus de 5 minutes selon la règle de `celery_app.py`), et non `data` : voir 25.5.
  - **Quota** : un jeton `yfinance` du gouverneur (2 000 par jour) **par actif interrogé** ; quota épuisé ou délai de 25 minutes atteint = arrêt propre, et le passage suivant commence par les actifs sans historique. Un actif en échec n'arrête ni les autres ni le passage. État publié dans Redis (`prices:status`, 3 jours) : par actif, le statut (`ok`, `no_data`, `error`, `skipped`), les séances lues, écrites, mises à jour, les dates extrêmes, l'erreur.
- **Archive (`store.py`, `runner.py`)** :
  - **une seule partition `series_archive_pre2000`** pour toutes les années antérieures à 2000 (sans borne basse), au lieu d'une partition par année : un indice remonte à 1927 et 70 partitions presque vides n'apporteraient rien ; les années 2000 et suivantes gardent leur partition annuelle ;
  - `latest_by_key(source)` : dernière séance archivée de chaque série, en une requête ;
  - **écriture par morceaux de 20 000 lignes** pour les tables SQLite (le premier passage du SDR horaire porte sur des centaines de milliers de lignes) ; les séries rendent leurs lignes **par date croissante**, de sorte qu'un échec au milieu laisse les lignes les plus anciennes écrites et que la reprise (dernière date archivée moins la marge) ne saute rien.
- **Beat** : `archive-daily-prices` (0 h 50 UTC) et `archive-daily-prices-full` (dimanche 3 h 20 UTC, `full=True`), file `slow`. **Limites de temps annotées explicitement** (`task_annotations`) pour les deux tâches d'archive, comme le commentaire de `celery_app.py` l'exige (le plafond global de 600 s pourrait écraser le décorateur) ; **une ligne de démarrage** (`[ARCHIVE] démarrage`, `[PRIX] démarrage`) dans le journal, pour distinguer une tâche en attente d'une tâche sautée par le verrou. Le SDR horaire n'ajoute pas d'entrée : il passe par l'archiveur existant (toutes les 6 heures).

### 25.2 Ce que ce sous-lot ne fait pas

- **Aucun signal sur les prix** : MKT-1 à MKT-5 (corrélations, VIX, taux, rendement en écarts, RSI) viennent en 6b-5e, sur cette archive.
- **Pas de prix intrajournaliers**, pas de volume en valeur, pas de dividendes ni de fractionnements en colonnes (la clôture ajustée les résume).
- **Pas les tickers ajoutés par les comptes** (`economic:watched_tickers`, jusqu'à 500) : leur historique ne se justifie pas tant qu'un signal ne s'appuie pas dessus ; l'ajout est possible plus tard par un simple élargissement de l'univers.
- **Le signal radio TER-4 n'est pas là** : il faut le panneau fixe de stations par couloir (liste des stations de la production à fournir), la mesure en bande étroite et la référence par station et par heure. Ce lot fournit seulement la matière : l'agrégat horaire par station et fréquence. La mesure reste une **occupation de bande** (fenêtre de ±1,5 % des cases du spectre), pas une détection de détresse (22.13.6).
- **La sauvegarde hors serveur** n'est toujours pas en place : l'archive protège contre l'expiration, pas contre la perte du disque (23.4).

### 25.3 Mise en service

1. `.\deploy\deploy.ps1 root@geopolanalytics.fr` (aucune dépendance nouvelle : `requirements.txt` est inchangé, `yfinance` et `pandas` y sont déjà).
2. **Redémarrer les workers Celery et le Beat** (nouvelle tâche, deux nouvelles entrées).
3. **SDR horaire** : lancer l'archiveur sans attendre l'heure suivante, puis contrôler.

```bash
cd /var/www/geopol && set -a && . ./.env && set +a
.venv/bin/python -c "import Flask.tasks.archive_tasks as t; print(t.archive_volatile_series.apply_async(queue='data').id)"
sleep 90; journalctl --since "3 minutes ago" --no-pager | grep "\[ARCHIVE\]"
psql "$DATABASE_URL" -c "SELECT count(*) AS lignes, count(DISTINCT key) AS series, min(ts)::date AS premier, max(ts)::date AS dernier FROM series_archive WHERE source = 'sqlite:sdr_fft_hourly';"
psql "$DATABASE_URL" -c "SELECT split_part(key, ':', 2) AS station, count(*) AS heures, sum((value->>'n_real')::int) AS releves_reels FROM series_archive WHERE source = 'sqlite:sdr_fft_hourly' GROUP BY 1 ORDER BY 3 DESC;"
```

   Attendu : la ligne `[ARCHIVE] ok` sans erreur (le premier passage du SDR horaire peut prendre quelques minutes), des heures depuis le début de `sdr_fft_activity`, **une station « none » ou « inconnue » possible** (relevés sans station), et surtout les **noms des stations réellement interrogées**, que j'attends pour le panneau de TER-4.
4. **Prix** : premier passage (rattrapage de l'historique complet des 95 actifs ; compter de 3 à 8 minutes si Yahoo répond) et contrôle.

```bash
.venv/bin/python -c "from Flask.tasks.archive_tasks import record_daily_prices as t; print(t.apply_async().id)"   # sans queue= : la tâche suit sa route (file slow)
sleep 120; journalctl --since "4 minutes ago" --no-pager | grep "\[PRIX\]"
redis-cli get prices:status | python3 -c "import json,sys; d=json.load(sys.stdin); print('ok' if d['ok'] else 'ERREUR', d['error'], d['counts'], d['seconds'], 's'); [print(k, v['status'], v['bars'], v['first'], v['last'], v['error']) for k, v in d['assets'].items() if v['status'] != 'ok']"
psql "$DATABASE_URL" -c "SELECT count(*) AS seances, count(DISTINCT key) AS actifs, min(ts)::date AS premiere, max(ts)::date AS derniere FROM series_archive WHERE source = 'prices:yfinance';"
psql "$DATABASE_URL" -c "SELECT key, count(*) AS seances, min(ts)::date AS premiere, max(ts)::date AS derniere FROM series_archive WHERE source = 'prices:yfinance' AND key IN ('^GSPC','^VIX','CL=F','BTC-USD','MP') GROUP BY 1 ORDER BY 1;"
psql "$DATABASE_URL" -c "SELECT tableoid::regclass AS partition, count(*) FROM series_archive GROUP BY 1 ORDER BY 1;"
```

   Attendu, à constater (je ne peux pas interroger Yahoo d'ici) : `^GSPC` depuis 1927, `CL=F` depuis 2000, `BTC-USD` depuis 2014 ; les **actifs qui ne répondent pas** apparaissent dans la liste d'erreurs avec leur message : **Yahoo limite parfois les requêtes (code 429)** ; dans ce cas le passage s'arrête proprement ou signale l'erreur, et le passage suivant (le lendemain, ou un nouveau lancement) reprend les actifs sans historique en premier. Un symbole que Yahoo ne connaît plus donne `no_data` ou `error` : il suffit de le retirer de `UNIVERSE`.
5. Le passage est **idempotent** : le relancer ne crée pas de doublon ; il met à jour ce que le fournisseur a révisé.

### 25.4 Vérifications

- **Tests** : 16 pour le SDR horaire (DDL et lignes produits par les vrais écrivains du SDR ; agrégats recalculés indépendamment avec `statistics` ; lignes périmées, indisponibles, valeurs absentes, ancienne base sans les colonnes tardives, reprise au milieu d'une heure, écriture par morceaux avec panne au troisième morceau puis reprise, PostgreSQL réel dans un fuseau de session différent de l'UTC autour du 31 décembre) ; 48 pour l'enregistreur de prix (barres, univers couvrant les catalogues lus ailleurs, ordre de travail, rattrapage puis reprise, clôture ajustée révisée, séance du jour provisoire puis close, resynchronisation, isolation des erreurs, quota refusé puis jeton revenu, délai, pauses, tâche et Beat, partition antérieure à 2000 sur PostgreSQL réel). L'adaptateur du fournisseur est vérifié avec **pandas 2.1.4 et yfinance 0.2.40, les versions épinglées** (environnement jetable) : DataFrame construit comme `history.py` construit le sien (index à minuit dans le fuseau de la place, y compris Tokyo et le changement d'heure américain), signature de `history()` contrôlée contre la version installée.
- **Mutations** : 27 sur le SDR horaire et le lanceur par morceaux (26 détectées ; **1 équivalente** : retirer `ORDER BY hour`, car SQLite rend déjà les groupes dans l'ordre du `GROUP BY`, la clause reste comme garantie), 46 sur l'enregistreur, la partition antérieure à 2000, `latest_by_key`, la tâche et le Beat : **toutes détectées** après renforcement de trois tests (lignes périmées avec valeurs numériques, quota refusé puis jeton revenu, adaptateur DataFrame exécuté avec pandas).
- **pytest complet** (`Flask/modules`, `Flask/economic`, `Flask/tasks`, `Flask/utils`, sans PostgreSQL) : **1 909 réussis** (1 854 avant ce sous-lot), **28 échecs et 26 erreurs, la même liste de 54 identifiants que la branche principale** (dépendances absentes de l'environnement d'essai). Modules `archive` et `weak_signals` avec PostgreSQL 16 : tous réussis.
- **Non vérifié** : **la réponse réelle de Yahoo** (le réseau de l'environnement d'essai reçoit un refus 429 : la forme du résultat est vérifiée contre le code de la version épinglée, pas contre une réponse), le volume réel de `sdr_fft_activity` en production, la durée du premier passage, l'existence de chacun des 95 symboles aujourd'hui (le premier passage le dira, actif par actif).

### 25.5 Constats du premier passage en production (8 octobre 2026) et correctifs

**Ce qui s'est passé.** Le premier lancement (13 h 51 heure du serveur) a tourné **avant** le redémarrage des workers (14 h 01) : la ligne du journal disait « 2 table(s) SQLite » (l'ancien code) et la tâche des prix attendait dans la file. Après le redémarrage, les workers listent bien `geopol.archive.record_daily_prices`, les verrous sont libres, mais la **file `data` contenait 25 messages, puis 27** : les tâches d'archive et de prix y attendaient derrière les autres. Au moment du relevé, les deux places du worker `data` étaient occupées par `precompute_flux_risk` et `fetch_rss_auto`.

**La file `data` est saturée de façon structurelle (constat, pas une panne de ce lot).** Le Beat y envoie **167 entrées, environ 1 900 exécutions par jour**, soit une par 45 secondes, pour **deux places** (`worker_concurrency=2`). Les 172 800 secondes de calcul disponibles par jour permettent en moyenne **91 secondes par exécution** ; au-delà, la file grossit. Le commentaire de `celery_app.py` rappelle l'incident des 1 537 tâches accumulées ; les `expires` du Beat l'empêchent de grossir sans limite, au prix d'exécutions perdues. Un fil de 21 types de tâches différents attendait au relevé (météo de l'eau, de l'air, SDR, Investo, sécurité, Trade-Bot, marché, Politico…). **Conséquence pour les signaux faibles** : leur enregistrement horaire (`weak-signals-record`, expire à 50 minutes) peut être perdu les heures de saturation. **Proposition (lot 6c, à décider)** : mesurer la durée réelle de chaque tâche de `data` (journal du worker), déplacer les plus longues vers `slow` ou `celery`, et décider de la concurrence de `data`.

**Correctifs de ce sous-lot.**
- La tâche des prix passe sur la file **`slow`** (route et deux entrées du Beat) : elle dure plusieurs minutes, ce que la règle de `celery_app.py` réserve à `slow` ; elle ne prend plus l'une des deux places de `data`. Les commandes de mise en service ne passent plus `queue='data'` (un `queue=` explicite l'emporte sur la route).
- Les limites de temps des deux tâches d'archive sont **annotées** dans `task_annotations` (le plafond global de 600 s peut écraser le décorateur ; le rattrapage des prix et le premier passage des agrégats horaires du SDR dépassent 10 minutes), avec un test qui compare l'annotation au décorateur.
- Une ligne **« démarrage »** au début des deux tâches : un journal sans cette ligne veut dire « en attente dans la file » ou « sautée par le verrou », jamais « en erreur ».

**Contenu réel du SDR (lu sur `sdr_fft_activity`, 1 631 050 lignes du 18 février au 8 octobre 2026).**

| Constat | Valeur | Conséquence |
|---|---|---|
| États des relevés | **réels 1 129 378 ; périmés 501 052 (31 %)** ; indisponibles 620 | près d'un relevé sur trois est la dernière donnée rejouée : exclue des moyennes (25.1), sans quoi la variance serait fausse |
| Source « simulation » | 35 910 lignes, 18 février - 16 mars | **données simulées dans l'historique** : jamais archivées en agrégat |
| Source « real » | 842 829 lignes, 24 février - 20 juin, 19 fréquences | mesures réelles dont la **station n'a pas été conservée** (ancienne version) : rangées sous « inconnue » |
| Source « none » | 612 lignes, 16-17 mars | cycles sans station : comptés, sans mesure |
| Stations nommées | environ **45** depuis le 19 avril ; **la liste change** (arrivées les 19-29 avril, 21 mai, 23 juin, 3-4 septembre ; départs : Tywyn le 15 juillet, Viêt-Nam le 3 août, Shangaï le 3 août, San Marino le 24 septembre…) | **il n'existe pas de panneau fixe** : les stations sont tirées par le scan. Une référence « par station et par heure » n'a de sens que sur les stations suivies sur une longue durée (Qatar, Point Reyes, Palomar, Kempton Park, Maui, Kenya, Sapporo… dont les premières lignes datent d'avril ; la régularité de leur présence reste à mesurer sur l'archive horaire) |
| Fréquences | 2182, 8414, 8890 et 8992 kHz : environ 286 000 lignes chacune ; 3250, 4331, 4770, 4940, 6487 et 11232 : environ 57 000 ; 5680, 7527, 10493, 11176 : environ 32 000 ; 14 fréquences par station récente | 2182 kHz (voix de détresse MF) est la mieux échantillonnée |
| **121 500 kHz** | **4 484 lignes** | fréquence interdite à la surveillance : exclue de l'archive horaire ; les lignes existantes viennent d'avant l'interdiction ou d'un autre chemin d'écriture, **à éclaircir** (hors de ce lot) |

**Pour TER-4** (signal radio MF/HF d'un couloir) : il faut toujours la liste des stations avec leurs coordonnées (`SELECT name, type, lat, lon, status FROM websdr_servers;`) pour choisir, par couloir, un panneau de stations **suivies sur la durée** et proches de lui. Qatar (golfe Persique), Kenya et TWR Kenya (océan Indien et golfe d'Aden), Koloni (Méditerranée orientale), Killorglin (approche atlantique), Kempton Park et Gqeberha (Afrique du Sud) sont des candidats naturels d'après leur nom ; **leur position est à vérifier dans la base, pas à déduire des noms**.

**Vérifications des correctifs.** Module `archive` : 153 tests réussis avec PostgreSQL 16 (6 sautés sans pandas ni yfinance). 14 mutations sur les exclusions du SDR, les files, les annotations et les lignes de démarrage : toutes détectées. pytest complet : **1 915 réussis** ; 28 échecs et 26 erreurs, **la même liste de 54 identifiants que la branche principale**.

## 26. Sous-lot 6b-5b : relations et médias, audit du code et plan (8 octobre 2026)

**Statut : proposition, aucun code écrit.** Elle s'appuie sur la lecture du détecteur de bascule bilatérale, de ses magasins et des événements de l'ONU, ainsi que des tables du corpus de presse. Ce qui n'a pas pu être vérifié dans le dépôt est marqué **[à relever]** : il faut un relevé de production (26.5).

### 26.1 Ce que le code fait aujourd'hui (vérifié)

**Détecteur de bascule bilatérale (REL-1), `Flask/modules/relations/bilateral_shift.py`.**
- Il travaille sur le couple **non dirigé** (les deux sens additionnés), sur quatre mesures de GDELT : volume, coopération, rupture (codes d'événements) et ton (échelle de Goldstein). Fenêtre de **7 jours**, écart robuste (médiane et MAD) **en logarithme** pour les comptages, comparé à **60 fenêtres glissantes** précédentes, seuil z ≥ 3,5, persistance sur 3 des 5 derniers jours, plancher de dispersion, volume ordinaire minimal (médiane hebdomadaire ≥ 14 événements), jours mal couverts exclus.
- Un écart GDELT **seul n'est pas un événement** : il reste « candidat » dans Redis (`relations:candidates:latest`). Il ne devient événement (`relation_events`, couche `diplomacy`, nature `bilateral_shift`) que s'il est **corroboré par une autre famille indépendante de GDELT** : aujourd'hui `measures` (mesures d'État, couches `trade` et `sanction`) et `advisories` (avis aux voyageurs, couche `travel`), dans les **21 jours** précédents, de même sens. Un événement a la sévérité 3 si deux familles au moins corroborent ou si \|z\| ≥ 6, sinon 2.
- Ce cadre statistique est **différent** de celui du socle des signaux faibles (référence de 28 jours, `detect.py`) : il a été réglé sur 90 jours réels de GDELT (une première version à 3 jours produisait une quarantaine d'écarts par jour). **Il ne faut pas le recalculer ailleurs** : REL-1 entre dans la page par ses **événements**, pas par une série.

**Décisions de l'ONU, `un_events.py`.** Événements d'acteur « UN » et de cible le pays visé (ou `*`). Résolutions : couche `sanction` si le texte pose, lève ou reconduit des mesures (embargo sur les armes, gel d'avoirs, interdiction de voyager, groupe d'experts), sinon `diplomacy` ; intensité 1 à 3. Votes (compte rendu publié 2 à 3 semaines après la séance) : intensité 1 unanimité, 2 abstentions, 3 une voix contre, l'abstention d'un membre permanent ou un rejet, 4 un veto ; la charge utile garde `in_favour`, `against`, `abstaining`, `vetoes`, `sponsors`, `p5_dissent`, `invited`. **Aucune de ces familles n'est encore dans `corroborate()`** : la docstring de `bilateral_shift.py` les annonce « à venir ».

**Corpus de presse.** `articles` (`pub_date`, `sentiment_type`, `sentiment_score`, `roberta_score`, `analysis_model`, `analyzed_at`, `harmonized`, `cluster_size`, `global_score`, `source_id`, `feed_url`), `themes`, `theme_analyses(article_id, theme_id, confidence)`. Les tâches de production lisent le gestionnaire **PostgreSQL** (`database_pg.py`) ; le dépôt contient aussi une version SQLite : **[à relever]** laquelle contient les données. Aucune suppression d'articles dans le code : le corpus est durable, donc une référence de 28 jours est calculable **dès le jour 0**.

**Déjà fait au lot 6b-5a** : SOC-1 et SOC-2 (écart presse/réseaux global et par secteur, séries signées enregistrées chaque jour). Restent SOC-3 et SOC-4.

### 26.2 Plan en trois livraisons

| Livraison | Contenu | Données lues | Référence au jour de la livraison |
|---|---|---|---|
| **6b-5b-1 Relations** | (1) **rétro-essai de la corroboration par l'ONU** sur 90 jours réels, avant tout changement du détecteur ; (2) selon ses résultats, famille `un_decisions` dans `corroborate()` ; (3) REL-1 à REL-4 dans la page : **événements lus dans `relation_events`**, sans copie ; REL-4 en série (rythme des mesures sur 30 jours contre l'année) | PostgreSQL : `relation_events`, `relation_daily` | immédiate pour REL-1 à REL-3 (événements) ; REL-4 selon l'historique des mesures **[à relever]** |
| **6b-5b-2 Médias** | MED-1 (bascule de ton par thème : S = P(+) − P(−) sur 24 h contre médiane de 28 jours, drapeau « retournement »), MED-2 (émergence : part du thème sur 3 jours contre 28), MED-3 (disparition, confirmée par l'état des flux), MED-4 (ton des articles citant un pays), MED-5 (couverture sectorielle) ; enregistreur quotidien dans `signal_observations`, rejouable sur tout l'historique du corpus | PostgreSQL : `articles`, `theme_analyses`, `rss_sources` | immédiate (corpus durable) |
| **6b-5b-3 Réseaux** | SOC-3 (écart RSS − réseaux du ton des personnalités, `pm_daily_aggregates`), SOC-4 (cascades média → réseaux, `social_propagation`, depuis août) | à relever | SOC-3 : ≥ 30 jours ; SOC-4 : depuis août |

Chaque livraison suit le même protocole : formes réelles, oracles indépendants, mutations, comparaison de la liste des échecs avec la branche principale, vérification Chromium de ce qui s'affiche, document, PR.

### 26.3 Points de conception à trancher

1. **Événements discrets dans la page.** REL-1 à REL-3 sont des **faits datés**, pas des écarts : ils n'ont ni z ni référence. Proposition : ils apparaissent dans le panneau « Relations et décisions » sous une rubrique **« événements datés »** (source, date, sévérité 1 à 4, corroboration, lien), **jamais avec un niveau « surveiller / actif / extrême »**, qui est réservé aux écarts à une référence (vocabulaire de 22.11). Ils sont **lus** dans `relation_events` par l'API des signaux, pas recopiés : une seule source de vérité.
2. **L'ONU comme troisième famille de corroboration.** Deux règles candidates, à départager par le rétro-essai, pas à l'intuition :
   - **R1 (large)** : une décision de l'ONU dont la cible est l'un des deux pays, dans les 21 jours, de même sens (ou de sévérité ≥ 3 pour un écart neutre). Risque : un pays très présent à l'ONU (Iran, Libye, Soudan, Haïti…) « corrobore » **tout** écart de tout couple qui le contient, même sans rapport avec l'autre pays.
   - **R2 (stricte)** : la décision vise l'un des deux pays **et** l'autre y a une **position active** (parrain, veto, vote contre, abstention d'un membre permanent, ou invité). Elle ne vaut que pour les votes (les résolutions ne portent pas de position par État). Risque inverse : peu de corroborations.
   Le rétro-essai compte, sur les 90 jours, les écarts corroborés avec et sans l'ONU et liste les couples **ajoutés** par chaque règle : si R1 ajoute plus d'un tiers d'événements sans paire reconnaissable, elle est écartée.
3. **Les médias.** S = P(+) − P(−) suppose que `sentiment_type` ou `detailed_sentiment` soit renseigné pour les articles retenus ; les articles « en attente d'analyse » ou analysés par un modèle de repli doivent être **exclus** (22.9) : leur proportion se lit sur le relevé 26.5. Le **ton par pays** (MED-4) repose sur le pays cité dans le titre ou l'URL : couverture partielle, **affichée par pays**.
4. **Prudence sur les références courtes.** Un thème rare (quelques articles par jour) donne un z instable : même règle d'effectif minimal que pour le transit AIS (`min_level`), en articles par jour, à fixer sur le relevé.

### 26.4 Ce que le sous-lot ne fait pas

- Pas de nouvelle collecte : tout vient de tables déjà alimentées.
- Pas de recalcul du détecteur bilatéral : ses réglages (60 fenêtres de 7 jours, z ≥ 3,5) sont conservés.
- Pas de « paquets » ni de matrice (6b-5c), pas de panneaux flux, terrain, marchés, système (6b-5d à 6b-5f).
- Pas de conclusion sur les intentions : un écart corroboré reste « **bascule possible, à confirmer** ».

### 26.5 Relevés de production demandés (lecture seule)

```bash
cd /var/www/geopol && set -a && . ./.env && set +a
psql "$DATABASE_URL" -c "SELECT layer, kind, source, count(*) AS n, min(event_date) AS premier, max(event_date) AS dernier FROM relation_events GROUP BY 1,2,3 ORDER BY n DESC;"
psql "$DATABASE_URL" -c "SELECT count(*) AS jours, count(*) FILTER (WHERE slots_expected > 0 AND slots_ok::float / slots_expected >= 0.9) AS jours_couverts, min(day), max(day) FROM relation_daily_coverage;"
psql "$DATABASE_URL" -c "SELECT count(*) AS articles, min(pub_date), max(pub_date), count(*) FILTER (WHERE analyzed_at IS NULL) AS non_analyses FROM articles;"
psql "$DATABASE_URL" -c "SELECT coalesce(analysis_model,'NULL') AS modele, coalesce(sentiment_type,'NULL') AS sentiment, count(*) FROM articles WHERE pub_date >= now() - interval '60 days' GROUP BY 1,2 ORDER BY 3 DESC LIMIT 25;"
psql "$DATABASE_URL" -c "SELECT date(pub_date) AS jour, count(*) AS articles FROM articles WHERE pub_date >= now() - interval '21 days' GROUP BY 1 ORDER BY 1 DESC;"
psql "$DATABASE_URL" -c "SELECT t.id, t.name, count(*) AS analyses, count(DISTINCT date(a.pub_date)) AS jours FROM theme_analyses ta JOIN themes t ON t.id = ta.theme_id JOIN articles a ON a.id = ta.article_id WHERE ta.confidence >= 0.5 AND a.pub_date >= now() - interval '60 days' GROUP BY 1,2 ORDER BY 3 DESC LIMIT 20;"
```

Le rétro-essai de l'ONU (livraison 6b-5b-1, premier pas) sera fourni sous forme d'un script en lecture seule à lancer sur le serveur ; ses résultats décident de la règle R1 ou R2.

### 26.6 Décisions à valider

1. Le découpage en **trois livraisons**, Relations d'abord.
2. Les **événements datés** présentés sans niveau (26.3, point 1), lus dans `relation_events`.
3. Le principe du **rétro-essai avant tout changement** de la corroboration par l'ONU, avec le critère d'écart de 26.3 (point 2).
4. Les **relevés de 26.5**, à me renvoyer avant que j'écrive les enregistreurs de médias.

### 26.7 Décisions du 8 octobre et rétro-essai de la corroboration par l'ONU (livré)

Les quatre décisions de 26.6 sont **validées** : trois livraisons (Relations d'abord), événements datés sans niveau et lus dans `relation_events`, rétro-essai avant tout changement de la corroboration par l'ONU, relevés de 26.5 à fournir.

**Ce qui est livré dans cette première étape de 6b-5b-1.**
- `Flask/modules/relations/backtest_corroboration.py` : rejoue le détecteur de bascule sur chaque jour complet de l'historique (mêmes réglages que la production : la boucle de détection est isolée dans `bilateral_shift.detect_series`, appelée aussi par `detect`) et compare **quatre variantes** de corroboration par l'ONU, R1 (large) et R2 (stricte) × lecture A (règle des autres familles) et lecture B (A + un vote de dissidence, sévérité ≥ 3, corrobore un durcissement ou un écart neutre). Il compte des **événements distincts** (couple, mesure, sens, début), avec les familles actuelles seules puis avec chaque variante, liste ce que chaque variante **ajoute** (jusqu'à 50, avec la décision de l'ONU en cause) et applique le **critère de 26.3** : R1 est écartée si plus d'un tiers de ses ajouts ne sont pas retenus par R2, c'est-à-dire si l'autre pays n'a aucun rôle dans la décision. Sous 5 ajouts, le verdict est « non concluant ».
- **« Rôle actif »** de l'autre pays, pour R2 : parrain, veto, voix contre, abstention d'un membre permanent, invité à la séance, ou **visé lui aussi par la même décision** (résolution ou vote à deux cibles). Une abstention d'un État qui n'est pas membre permanent n'en est pas un.
- **Délai de publication des votes** : un vote n'est utilisable que 14 jours après sa séance (`--lag`), comme en production (compte rendu publié 2 à 3 semaines après) ; une résolution l'est dès son adoption.
- **Lecture seule**, une seule lecture des événements en base (copie en mémoire), progression sur la sortie d'erreur. Le compte rendu indique aussi **combien de jours rejoués étaient réellement évaluables** (42 jours complets d'historique avant le premier jour évalué : 30 fenêtres de 7 jours précédant la fenêtre courante).

**Mode d'emploi (sur le serveur).**

```bash
cd /var/www/geopol && set -a && . ./.env && set +a
time nice -n 10 .venv/bin/python -m Flask.modules.relations.backtest_corroboration --days 90 --json /tmp/backtest_onu.json
```

Durée : quelques minutes (le détecteur est rejoué pour chaque jour sur tous les couples ; `nice` pour ne pas gêner les workers). Mémoire : de l'ordre de plusieurs centaines de mégaoctets. **Envoyer la sortie texte en entier** ; le fichier JSON contient aussi les listes d'ajouts complètes. Lecture : une ligne par variante (`R1-A`, `R1-B`, `R2-A`, `R2-B`) avec le nombre d'événements, les ajouts, la part des ajouts sans rôle de l'autre pays, et le verdict ; si **aucune** décision de l'ONU n'est en base, le script le dit (les votes sont à rejouer, partie 21).

**Vérifications.** 37 tests (jeu d'essai réel de 90 jours de GDELT contre le détecteur appelé directement, et couples construits où l'on sait quelle règle doit retenir quelle décision ; événements de l'ONU construits avec les fonctions de production) ; **39 mutations** sur les règles, la fenêtre, le délai de publication, les sources, le verdict et le lancement, plus 5 sur le décompte des jours évaluables : **toutes détectées** après renforcement de sept tests (sens « assouplit », résolution neutre de chapitre VII, décision postérieure, source étrangère, z le plus marqué, règle stricte jamais écartée, décisions antérieures au premier jour rejoué). La suite du module `relations` : 354 réussis avant, 356 avec les nouveaux tests.

**Suite (après les résultats du serveur).** La règle retenue entre dans `corroborate()` ; l'API des signaux lit les événements de `relation_events` ; panneau « Relations et décisions » (événements datés) ; REL-4.

**pytest complet** (`Flask/modules`, `Flask/economic`, `Flask/tasks`, `Flask/utils`, sans PostgreSQL) : **1 952 réussis** (1 915 avant) ; 28 échecs et 26 erreurs, **la même liste de 54 identifiants que la branche principale**.

**Constat sur la production après les premiers passages (8 octobre 2026).** Les prix sont en place : **95 actifs sur 95**, 664 860 séances, de décembre 1927 (S&P 500) à octobre 2026, en 48 secondes ; la partition `series_archive_pre2000` contient 125 353 lignes. Les agrégats horaires du SDR comptent 335 295 lignes (729 séries). Cette lecture contenait encore des séries `simulation` et `real` : elle a été faite **avant** les exclusions de 25.5. Remède : supprimer la source `sqlite:sdr_fft_hourly` de l'archive et relancer l'archiveur, qui la reconstruit en entier depuis le fichier SQLite (le fichier d'origine n'est jamais modifié).

### 26.8 Résultats du 8 octobre au soir : rétro-essai de l'ONU et relevés de production

**Rétro-essai de la corroboration par l'ONU** (90 jours rejoués, du 10 juillet au 7 octobre 2026 ; 92 jours complets de GDELT depuis le 9 juillet, **49 jours évaluables** à partir du 20 août).

| Mesure | Valeur |
|---|---|
| Événements distincts (couple, mesure, sens, début) détectés par le détecteur GDELT | 203 |
| Dont corroborés par les familles actuelles | **8**, tous de la famille `measures` (aucun `advisories`) |
| Décisions de l'ONU en base dans la fenêtre | 8 (cibles HT, SD, CF, YE, CD, SY, IL, `*`), **dont 0 vote** |
| R1-A, R1-B, R2-A, R2-B | **+0 événement** chacune, verdict « sans effet » |

**Verdict : non concluant, donc aucun changement de `corroborate()`.** Aucune des quatre variantes n'ajoute le moindre événement. De plus R2 (la règle stricte) ne s'applique qu'aux votes et **aucun vote n'est en base** : `relation_events` ne contient aucune ligne `un_sc_votes` (21.8 en attendait environ 40 après le rattrapage complet). La règle de corroboration par l'ONU ne peut donc pas être départagée aujourd'hui. Elle sera rejouée quand les votes seront en base ; les décisions de l'ONU restent affichées comme **événements datés** dans la page (décision validée), sans entrer dans la corroboration.

**À relever** : l'état de la collecte (`redis-cli get relations:un:status`) pour savoir pourquoi les votes manquent, puis relancer le rejeu (`DELETE FROM relation_events WHERE source='un_sc_votes'`, `redis-cli del relations:un:state`, relancer `collect_un_security_council` sur la file `data`) et refaire le rétro-essai (1 min 45).

**Autre constat à éclaircir** : le rejeu trouve 8 événements corroborés, mais `relation_events` ne contient **aucune ligne `bilateral_shift`**. La détection tourne toutes les heures dans `collect_gdelt` (`:25`) ; soit ces 8 événements précèdent la mise en service du détecteur en production, soit l'écriture échoue. Relevé : `redis-cli get relations:candidates:latest | head -c 800`.

**Relevés de la partie 26.5.**

1. **`relation_events`** : 21 groupes, **399 événements**. Les sources commencent à des dates différentes : ONU depuis janvier 2025, UE et Royaume-Uni depuis octobre 2025, Canada depuis novembre 2025, OFAC et Federal Register depuis avril 2026. La couche `travel` ne compte que **deux** événements (un avis daté d'aujourd'hui et une restriction d'entrée du Federal Register) : la famille `advisories` de la corroboration est quasiment vide.
2. **Couverture GDELT** (`relation_daily_coverage`) : 92 jours sur 92 couverts à 90 % ou plus, du 9 juillet au 8 octobre.
3. **Articles** : 1 309 347, du 24 janvier 2000 au 8 octobre 2026. **`analyzed_at` est vide pour tous** : aucun code actif ne l'écrit (seuls des scripts de migration créent la colonne). Il ne faut pas s'en servir ; le marqueur utilisable est `analysis_model`.
4. **Modèles d'analyse sur 60 jours** (600 720 articles) : `roberta_multilingual` 92,2 % (553 817) ; `deferred` (analyse différée, sentiment « neutral » par défaut) **7,8 % (46 626)** ; `traditional_enhanced` 0,03 % (162, modèle de repli) ; `none` 0,02 % (115). Les trois dernières catégories sont à **exclure** de toute mesure de ton (le sentiment « neutral » par défaut tire vers zéro).
5. **Volume** : 5 400 à 12 100 articles par jour sur 21 jours, avec un creux net le week-end (5,4 à 6,8 mille contre 8 à 12 mille en semaine, environ −35 %). Les mesures de médias doivent être des **parts et des ratios**, pas des comptes bruts, sans quoi chaque week-end ressemble à une anomalie.
6. **Thèmes** (60 jours, confiance ≥ 0,5) : 14 thèmes, mais **au plus 4 % des articles** portent un thème (25 396 analyses pour 600 720 articles).

| Thème | Analyses | Jours | Par jour |
|---|---|---|---|
| tensions_USA | 11 038 | 53 | 208 |
| china | 4 406 | 53 | 83 |
| conflict_security | 2 932 | 52 | 56 |
| Middle-East | 2 664 | 53 | 50 |
| climate_risk | 751 | 52 | 14 |
| nuclear | 722 | 52 | 14 |
| trade_war | 620 | 52 | 12 |
| cyber_info | 584 | 51 | 11 |
| sent_EUROPE | 458 | 52 | 9 |
| migration | 427 | 51 | 8 |
| energy_transition | 336 | 51 | 7 |
| semiconductor | 248 | 48 | 5 |
| food_water | 186 | 48 | 4 |
| rare_earth | 24 | 16 | 1,5 |

Huit thèmes dépassent 10 analyses par jour et supportent une mesure quotidienne ; **cinq** sont entre 4 et 9 (mesure sur 3 ou 7 jours ; « quatre » dans la première version de ce texte était une erreur de comptage, corrigée en 26.11) ; `rare_earth` est trop rare. **Sur 60 jours, le maximum est de 53 jours avec analyse de thème** : 7 jours sont sans aucune analyse de thème, un trou à localiser (relevé 7 ci-dessous).

**Propositions pour la suite, à valider** :
1. **Ne pas modifier `corroborate()`** (résultat non concluant) ; rejouer le rétro-essai quand les votes seront en base et que l'historique dépassera trois mois.
2. **Mesures de médias** (6b-5b-2) : articles retenus = `analysis_model = 'roberta_multilingual'` uniquement ; toutes les mesures en **part ou ratio** (ton S = P(+) − P(−) ; part d'un thème dans les articles analysés du jour) ; quotidiennes pour les 8 thèmes à plus de 10 analyses par jour, sur 3 jours pour les **5** suivants (correction de 26.11), `rare_earth` exclu ; effectif minimal de l'ensemble de référence fixé par ces relevés ; le trou de 7 jours est signalé comme jours à couverture insuffisante, jamais comblé.
3. **REL-4** (rythme des mesures d'État) : série quotidienne du nombre de mesures par couche (`sanction`, `trade`) sur toutes les sources, comparée aux 28 jours précédents par le socle de 24 ; l'historique commence en avril 2026 pour l'OFAC et le Federal Register, ce qui donne environ 170 jours, assez pour une référence de 28 jours mais pas pour une comparaison « sur l'année ».

**Relevés complémentaires demandés** (lecture seule) :

```bash
cd /var/www/geopol && set -a && . ./.env && set +a
psql "$DATABASE_URL" -c "SELECT date(a.pub_date) AS jour, count(DISTINCT a.id) AS articles, count(*) FILTER (WHERE ta.confidence >= 0.5) AS analyses_theme FROM articles a LEFT JOIN theme_analyses ta ON ta.article_id = a.id WHERE a.pub_date >= now() - interval '60 days' GROUP BY 1 ORDER BY 1 DESC;"
psql "$DATABASE_URL" -c "SELECT enabled, language, count(*) FROM rss_feeds GROUP BY 1,2 ORDER BY 3 DESC;"
psql "$DATABASE_URL" -c "SELECT count(DISTINCT feed_url) AS flux_actifs_7j, count(*) AS articles_7j FROM articles WHERE pub_date >= now() - interval '7 days';"
redis-cli get relations:un:status | head -c 600
redis-cli get relations:candidates:latest | head -c 800
```

### 26.9 Compléments du 9 octobre : relevés complémentaires et état des votes de l'ONU

- **Votes de l'ONU : toujours 0.** `relation_events` contient 69 `un_sc_resolutions` et aucun `un_sc_votes`. Le rejeu n'a pas eu lieu : l'état Redis `relations:un:state` était avancé (résolution 2830, séance 10224 au passage du 8 octobre à 17 h 50, qui n'a lu qu'une séance et aucun vote). Remède inchangé : `redis-cli del relations:un:state` puis relance (21.8).
- **Analyses de thèmes : pas de trou, une date de mise en service.** Sur 60 jours, `theme_analyses` est quasi vide jusqu'au 18 août (0 à 12 analyses par jour, 11 le 18) et normale à partir du **19 août 2026** (310 ce jour-là, 330 à 740 ensuite). L'historique exploitable compte donc 51 jours au 9 octobre : une référence de 28 jours est disponible depuis le **16 septembre**. Aucun jour à combler.
- **Volume d'articles.** Les jours ouvrés donnaient en moyenne **13 800 articles** du 24 août au 4 septembre ; le **10 septembre** n'en compte que 2 859 (panne de collecte) et le 11 septembre 6 969 ; depuis le 14 septembre la moyenne des jours ouvrés est de **9 900** (−28 %). La cause n'est pas établie (flux désactivés, file `data` saturée, autre). Pour les mesures de médias, un changement de niveau de ce genre pèse sur les comptes mais pas sur les parts et les ratios, ce qui confirme le choix de 26.8.
- **Flux RSS.** 882 flux activés (860 `fr`, 20 `en`, 2 `ru`), 70 désactivés ; **533 flux distincts** ont produit des articles en 7 jours (63 511 articles) : environ **350 flux activés n'ont rien produit en 7 jours** (40 %). Le champ `language` vaut `fr` par défaut dans le schéma : cette répartition ne mesure pas la langue réelle des articles, qui reste à établir avant de commenter le « ton de la presse ».
- **Conséquence pour MED-3** (disparition d'un thème, confirmée par l'état des flux) : la disparition d'un flux est banale (40 % des flux activés sont silencieux sur 7 jours) ; la confirmation doit porter sur les flux qui alimentaient le thème, pas sur l'ensemble.

### 26.10 Livraison : rythme des mesures d'État (REL-4) et panneau « Relations et décisions » (9 octobre 2026)

Les décisions du 9 octobre (« oui aux trois » de 26.8) sont appliquées : `corroborate()` **n'est pas modifié** ; REL-4 est une série quotidienne par couche, comparée aux jours précédents par le socle de 24 ; les décisions de l'ONU et les autres faits datés sont affichés **sans niveau**.

**1. REL-4, rythme des mesures d'État (`rel.measures_rhythm`).**

- **Ce qui est compté** : des **actes distincts** (source, identifiant dans la source), pas des lignes. Un texte officiel qui vise trois pays occupe trois lignes de `relation_events` et ne fait qu'un acte. Deux couches, `sanction` et `trade`, toutes sources de mesures confondues ; la diplomatie (décisions de l'ONU sans sanction, bascules) et les avis aux voyageurs ne comptent pas (une bascule est corroborée par ces mesures : les recompter ferait tourner le raisonnement en rond). Sujets : `system:measures-sanction`, `system:measures-trade`.
- **Jours ouvrés seulement** : les publications officielles n'ont pas lieu le week-end ; un acte daté d'un samedi ou d'un dimanche est compté **le lundi**. Sans cela, chaque lundi serait un pic et chaque week-end un creux dans une référence de 28 jours calendaires. Un jour ouvré sans acte vaut 0.
- **Début de la série** : le jour où **la dernière source de la couche** a produit son premier acte (la rétro-lecture est de toute façon limitée à 120 jours). Avant, le niveau est celui des seules sources déjà en place et la référence mélangerait deux niveaux. Une source qui n'a encore que des actes à venir n'est pas « en place ».
- **Mesure** : valeur brute (pas de logarithme), plancher de dispersion **d'un acte** : à 0 ou 1 acte par jour, la MAD d'un comptage tombe à 0 ou 1 par discrétisation et le moindre acte de plus donnerait un z géant. Référence : les 28 jours qui précèdent (environ 20 jours ouvrés), 14 valeurs au minimum (vocabulaire de 22.11 : surveiller, actif, extrême).
- **Valeurs écrites** : la valeur du jour en cours est marquée `partial` ; la qualité garde le décompte par source (`by_source`) et le nombre d'actes de week-end reportés (`weekend_acts`). Le passage horaire réécrit toute la fenêtre : un acte relevé en retard corrige son jour.

**Mesuré sur des comptages simulés (loi de Poisson, indépendants des données réelles).** Aux débits relevés en 26.8 (environ 1,7 acte par jour ouvré en sanctions, 0,6 en commerce : ordres de grandeur tirés de comptages de lignes, donc plutôt hauts), sur 40 000 lectures par débit : « à surveiller » **1,6 %** (sanctions) et **0,2 %** (commerce), « actif » **0,003 %** et 0 %. Sensibilité : une hausse de **+6 actes par jour pendant trois jours** est classée « actif » dans environ **60 %** des cas, **+8** dans environ **90 %**, **+2 ou moins** presque jamais. La mesure est donc **conservatrice** : elle voit les vagues (un décret de droits de douane accompagné d'une série de désignations), pas les variations ordinaires. Les vraies séries sont groupées (un seul jour peut porter dix désignations) : le taux de fausses alertes réel sera plus élevé que celui de la simulation, à relire après quatre semaines.

**2. Panneau « Relations et décisions » (événements datés).**

- `GET /signals/api/dated-events?days=60&limit=120` lit `relation_events` par le **même stockage que `/relations/api/*`** (une seule source de vérité, rien n'est recopié). Deux sélections : les sources `un_sc_resolutions` et `un_sc_votes`, et les natures `bilateral_shift` et `advisory`.
- **Un événement par acte** : les lignes d'un même texte sont regroupées (cibles listées), le **second sens** d'une bascule symétrique est écarté, un **vote** n'est listé que s'il dissone (intensité 3 ou 4 : voix contre, abstention d'un membre permanent, rejet, veto ; l'unanimité et les simples abstentions n'en sont pas), toutes les résolutions le sont.
- **Aucun niveau, aucun z, aucun percentile** (le test le vérifie champ par champ). L'intensité (1 à 4) et le sens (durcit, assouplit, sans changement net) sont ceux des collecteurs.
- Interface : tableau (jour, famille, acteur → cibles, intensité, sens, événement) et fiche au clic ou au clavier : résultat et positions d'un vote, mesures lues dans le texte d'une résolution, mesure, z, fenêtre et corroboration d'une bascule, niveaux d'un avis ; le résumé de la source et son lien officiel (**seulement en http ou https**). Les libellés composés sont traduits en cinq langues (familles, sens, mesures lues, mesures de bascule, corroboration, résultat de vote) ; le titre et le résumé de la source restent dans la langue du collecteur. Un échec de ce panneau n'efface pas le reste de l'onglet.
- **Les votes ne sont pas encore là** : `un_sc_votes` est vide tant que le rejeu n'a pas été relancé (26.9) ; le panneau montrera les résolutions d'abord, les votes ensuite, 2 à 3 semaines après leur séance.

**3. Limites connues.**

- **Source en panne** : un jour sans acte et un jour sans relevé ne se distinguent pas ; une baisse du rythme est à lire avec l'état des sources (`/relations/api/status`).
- **Ajout d'une source** : la série garde ses valeurs passées, son niveau change à partir du premier acte de la nouvelle source (28 jours de référence mêlée). Une source rare dont le premier acte est récent repousse le début d'une série **neuve**.
- **Historique court** : l'OFAC et le Federal Register ne remontent qu'à avril 2026 ; pas de comparaison « à l'année ».
- **Fuseau** : un acte porte la date de sa source, un jour ouvré est un jour UTC.

**4. Vérifications.** **Tests** (les valeurs attendues sont posées à la main et comptées sur le papier, pas calculées par le code testé) : stockage des relations (filtre par source, comptage des actes distincts), en mémoire **et sur PostgreSQL réel** ; enregistreur du rythme (semaine ordinaire, week-end reporté au lundi, début de série un dimanche, source n'ayant que des actes à venir, fenêtre de 120 jours, z du premier jour d'une hausse calculé à la main : 0,6745 × 7 = 4,72) ; événements datés (19 tests, événements construits avec `resolution_events`, `vote_events`, `to_events` et `events_from_snapshots`) ; traductions : les vocabulaires affichés (familles, sens, mesures lues, mesures de bascule, corroboration, résultats de vote) sont contrôlés contre ce que le code des producteurs peut écrire. **527 réussis** pour `weak_signals` et `relations`, dont les 57 du passage complet sur PostgreSQL réel ; **suite complète** (`Flask/modules`, `Flask/economic`, `Flask/tasks`, `Flask/utils`) : **2 197 réussis, 28 échecs et 26 erreurs, la même liste de 54 identifiants que la branche principale**.

**Mutations** : 64 mutations (jour ouvré, report du week-end, début de série, fenêtre, filtres de couche, plancher, partiel, comptage des lignes au lieu des actes, bornes de la route, regroupement, miroir, seuil des votes, tri, plafonds, message d'erreur…), **toutes détectées**. Les premières survivantes ont servi : deux filtres redondants et une conversion de date superflue ont été **retirés du code** (code mort), et quatre cas manquaient (début un dimanche, source à venir, ordre des événements d'un même jour venus des deux sélections, plafond de la route), désormais testés.

**Chromium** (page réelle, réponses de l'API fabriquées avec le vrai code) : 40 contrôles verts, dont le clavier, une seule fiche ouverte à la fois, les cinq langues (aucun code brut affiché), un titre piégé et une adresse `javascript:` non exécutés, un panneau qui échoue sans effacer le reste, le mobile à 375 px sans défilement horizontal de la page.

**5. Après le déploiement** (la tâche des signaux tourne chaque heure, le premier passage inscrit les deux séries sur 120 jours) :

```bash
cd /var/www/geopol && set -a && . ./.env && set +a
psql "$DATABASE_URL" -c "SELECT subject, count(*) AS jours, min(day), max(day), round(avg(value)::numeric, 2) AS moyenne FROM signal_observations WHERE metric = 'rel.measures_rhythm' GROUP BY 1;"
curl -s "http://127.0.0.1:8000/signals/api/dated-events?days=60" | head -c 700
```

Attendu : deux séries d'environ 85 jours ouvrés (de la mi-juin à aujourd'hui), des moyennes de l'ordre de 0,5 à 2 actes par jour ouvré, et des événements datés dont les résolutions de l'ONU. La page `/security-governance#signaux` doit montrer le panneau « Relations et décisions » et le rythme des mesures dans « Séries suivies ».

### 26.11 Livraison : mesures de médias par thème, MED-1 (ton), MED-2 (part), MED-3 (lecture) (9 octobre 2026)

Les décisions du 9 octobre (« oui aux trois » de 26.8) sont appliquées. **Correction de 26.8** : le relevé compte **cinq** thèmes entre 4 et 9 analyses par jour (`sent_EUROPE` 9, `migration` 8, `energy_transition` 7, `semiconductor` 5, `food_water` 4), pas quatre : 8 + 5 + 1 = 14 thèmes. Ce que dit la règle validée n'a pas changé (plus de 10 par jour : mesure quotidienne ; de 4 à 10 : fenêtre de 3 jours ; moins : aucune mesure).

**Ce qui est lu, et pourquoi (vérifié dans le code).**
- **Articles `roberta_multilingual` seulement.** Les `deferred` portent un sentiment « neutral » posé par défaut, le modèle de repli et les articles sans analyse tireraient le ton vers zéro.
- **Le ton d'origine, pas le ton harmonisé.** `rss_manager.save_article` écrit `detailed_sentiment` (quatre classes) et `roberta_score` à l'insertion ; l'harmonisation par grappes (`batch_sentiment_analyzer`) ne réécrit que `sentiment_score` et `sentiment_type`. La mesure lit `detailed_sentiment`. La ré-analyse des `deferred` (`social_tasks`) met à jour les mêmes colonnes d'origine.
- **Les thèmes sont posés par mots-clés pondérés** (`theme_analyzer`, insertion dès 0,15 de confiance ; on retient 0,5). Un article peut porter plusieurs thèmes ; une ligne par couple (article, thème), donc les comptages sont des **articles distincts**. Un thème n'est pas un sujet.
- **Jour = date de publication (UTC)**, jamais dans le futur.

**Deux séries par thème** (`theme:<identifiant>`), famille de sources `rss` (deux mesures de la même presse ne se confirment pas) :
- `med.theme_share`, **MED-2** : part du thème dans les articles analysés de la fenêtre, en %. Une part, pas un compte : le volume baisse le week-end (environ 35 %) et de 28 % depuis le 10 septembre, ce qui n'est pas un changement de sujet. Plancher de dispersion 0,005 point.
- `med.tone`, **MED-1** : ton S = part d'articles positifs moins part d'articles négatifs parmi les articles du thème qui portent une des quatre classes, **si la fenêtre en compte au moins 10**. Plancher 0,02.
- **Fenêtres** (liste explicite dans `THEME_WINDOWS`) : quotidienne pour `tensions_USA`, `china`, `conflict_security`, `Middle-East`, `climate_risk`, `nuclear`, `trade_war`, `cyber_info` ; **3 jours glissants** pour `sent_EUROPE`, `migration`, `energy_transition`, `semiconductor`, `food_water` ; `rare_earth` exclu. Un thème nouveau n'est jamais mesuré en silence : il est signalé (`unlisted`) dans l'état de l'enregistreur ; un thème sans aucun article étiqueté ne produit pas une série de zéros (`absent`).
- **Jours couverts** : l'étiquetage des thèmes n'a démarré que le 19 août 2026 (0,2 % des articles étiquetés avant, 3,7 % ou plus après). Un jour est **couvert** si au moins **1 %** de ses articles analysés portent un thème. Une fenêtre qui touche un jour non couvert n'est **pas enregistrée** : le trou reste un trou (le relevé 26.9 donne 51 jours exploitables au 9 octobre ; une référence de 28 jours est disponible depuis le 16 septembre).
- **MED-3 (disparition)** : c'est la lecture de **MED-2 à la baisse** (z négatif). Chaque valeur garde en qualité le nombre de **flux distincts** qui ont fourni des articles ce jour-là (`feeds`, tous thèmes confondus) : un effondrement de ce nombre désigne une cause côté sources, comme la panne du 10 septembre. La confirmation **par thème** (parmi les flux qui l'alimentaient) n'est pas faite : elle est renvoyée avec MED-4 et MED-5.
- Fenêtre relue à chaque passage : **60 jours** (les jours plus anciens restent enregistrés tels quels) ; un article ingéré en retard corrige son jour.

**Fausses alertes mesurées** (bruit d'échantillonnage pur : volume 6 200 le week-end et 10 000 en semaine, parts de 25 % de positifs et 45 % de négatifs du relevé 26.8 ; 60 séries de 110 jours par cas ; la détection est le vrai code) :

| Thème (analyses par jour, fenêtre) | Mesure | Jours sans valeur | « Surveiller » ou plus | « Actif » ou plus |
|---|---|---|---|---|
| 208, 1 jour | part | 0 % | 2,9 % | 0 % |
| 208, 1 jour | ton | 0 % | 3,6 % | 0,03 % |
| 56, 1 jour | part / ton | 0 % | 3,1 % / 4,3 % | 0,05 % / 0,03 % |
| 14, 1 jour | part / ton | 0 % / 21 % | 4,2 % / 4,3 % | 0,10 % / 0 % |
| 11, 1 jour | part / ton | 0 % / **43 %** | 3,8 % / 5,2 % | 0,10 % / 0,09 % |
| 9, 3 jours | part / ton | 0 % / 0,1 % | 4,6 % / 4,8 % | 0,36 % / 0,51 % |
| 5, 3 jours | ton | 11 % | 5,7 % | 0,75 % |
| 4, 3 jours | part / ton | 0 % / **28 %** | 3,6 % / **7,2 %** | 0,21 % / **1,4 %** |

Lecture : pour les thèmes à fort volume, le taux est celui de la méthode (3 à 4 % de « surveiller », presque jamais « actif »). Pour les thèmes à fenêtre de 3 jours, deux relevés consécutifs partagent deux jours sur trois : la persistance « actif » ne compte pas des relevés indépendants et son taux monte (0,2 à 1,4 %). **Le ton d'un thème à 11 ou 14 analyses par jour n'existe que 57 à 79 % des jours** (le minimum de 10 articles n'est pas atteint les autres jours). Monter le minimum à 15 ou 20 ne réduit pas le taux, il retire seulement des relevés. Ces taux valent pour des données sans variation réelle ; seule l'observation de quatre semaines dira le taux sur le corpus.

**Limites connues** : corpus des flux RSS configurés (40 % des flux activés silencieux sur 7 jours, volume en baisse de 28 %) ; thèmes par mots-clés ; séries commençant le 19 août ; fenêtres glissantes de 3 jours ; petits effectifs. Elles sont affichées sur chaque fiche (six codes de limite traduits en cinq langues). **Reporté** : le drapeau « retournement » de MED-1 (signe de l'écart sur 28 jours opposé à celui des trois derniers jours), qui se lit déjà sur la fiche (médiane de référence et dernières valeurs) ; MED-4 (ton par pays cité) et MED-5 (couverture par secteur), qui demandent des décisions (6b-5b-2b).

**Vérifications.** 20 tests à valeurs comptées sur le papier (corpus posé à la main : modèle, confiance, doublon, bornes d'une seconde, trou d'étiquetage, fenêtres de 3 jours, minimum de 10 articles à l'unité près, classés et non classés, z du premier jour d'une hausse calculé à la main), **en mémoire et sur PostgreSQL réel** (schéma de test, mêmes réponses). Un défaut que seul PostgreSQL pouvait montrer a été corrigé avant la livraison : `theme_analyses.confidence` est un REAL (4 octets) et un seuil écrit en décimal (0,9) refuse la valeur 0,9 elle-même ; le seuil est ramené au même type (`::real`). **42 mutations, 41 détectées** ; la survivante est équivalente (la garde `d > start` de la liste des trous : le premier jour couvert n'est jamais dans les jours non couverts). Les cinq premières survivantes ont fait ajouter des tests (minimum de 9 ou 10 articles, classés contre articles, nombre de flux de la fenêtre, seuil sur le comptage des étiquetés). **Chromium** : 44 contrôles verts (libellés et unités traduits, fiche avec les limites du corpus, des thèmes et de la fenêtre glissante, quatre séries suivies sans code brut, cinq langues). **Suite complète** (`Flask/modules`, `Flask/economic`, `Flask/tasks`, `Flask/utils`) : **2 214 réussis, 28 échecs et 26 erreurs, la même liste de 54 identifiants que la branche principale**.

**Après le déploiement** (le passage horaire inscrit les séries ; le premier lit 60 jours) :

```bash
cd /var/www/geopol && set -a && . ./.env && set +a
psql "$DATABASE_URL" -c "SELECT metric, count(DISTINCT subject) AS themes, count(*) AS valeurs, min(day), max(day) FROM signal_observations WHERE metric LIKE 'med.%' GROUP BY 1;"
redis-cli get weak_signals:status | python3 -c "import json,sys; s=json.load(sys.stdin)['recorders']['media_themes']; print({k: s[k] for k in ('observations','start','covered_days','gaps','unlisted','absent','error') if k in s})"
```

Attendu : 13 thèmes sur chaque mesure (moins ceux sans article étiqueté, listés dans `absent`), une série commençant le **19 août**, aucun `unlisted` (sinon, un thème a été ajouté : à décider), et un temps de passage du recenseur de quelques secondes (le passage affiche `seconds` dans `/signals/api/status`).

## 27. Sauvegarde hors serveur chiffrée (8 octobre 2026)

L'archive de la partie 23 protège contre l'expiration des données, pas contre la perte du serveur (23.4). Cette partie ajoute la **copie hors serveur** : chiffrée avant de quitter le serveur, dédoublonnée (les envois suivants ne portent que ce qui a changé), vérifiable. La destination n'est qu'un réglage : un dossier local pour l'essai, **Google Drive** (via rclone), un stockage objet S3 en Europe ou SFTP, sans changer une ligne de code.

### 27.1 Ce qui est livré

- **`Flask/modules/backup/offsite.py`** (commandes `run`, `check`, `init`, `verify`, `status`), lancé chaque nuit à 3 h 40 par un minuteur systemd (`Flask/modules/backup/systemd/geopol-backup.timer` et `.service`, discrets : priorité basse, entrées-sorties au repos). Il ne passe **pas** par Celery : la file `data` est saturée (25.5) et une sauvegarde ne doit dépendre d'aucune file.
- **Quatre composants**, chacun avec son étiquette dans le dépôt :
  - **PostgreSQL** (critique) : `pg_dump` en format **texte** (un dump compressé change entièrement à chaque fois et ne se dédoublonne pas ; en texte, seul le nouveau est envoyé), écrit dans un fichier temporaire privé (mode 600) puis **vérifié avant tout envoi** : code de retour, fichier non vide, **ligne de fin de `pg_dump` présente**. Un dump interrompu ne devient jamais un instantané d'apparence valide. Le mot de passe passe par des variables d'environnement, jamais en argument de commande.
  - **SQLite** (critique) : `instance/*.db` et `Flask/instance/*.db` copiés par l'**API de sauvegarde de SQLite** (copie cohérente pendant que les écrivains travaillent : copier le fichier à la main pourrait produire une base corrompue), puis `PRAGMA quick_check` sur la copie. Chemins relatifs conservés : deux `sdr.db` de dossiers différents ne s'écrasent pas. **Une base abîmée ne prive pas les autres de sauvegarde** : les copies saines sont envoyées (instantané *partiel*), la copie douteuse n'est jamais incluse, et le composant reste en échec (code de sortie 1, chaque nuit) tant que la base n'est pas réparée. Les messages « `NULL value in table.colonne` » de `quick_check` sont des **avertissements** (27.7), pas des échecs.
  - **Redis** : un RDB frais (`redis-cli --rdb`), contrôlé (signature `REDIS`). Surtout un cache : non critique.
  - **Configuration** : `.env`, unités systemd de GEOPOL et de Celery, configuration nginx, tâche cron existante. **Jamais** le fichier de la phrase secrète, ni le jeton de rclone (voir 27.5).
- **Rétention** le dimanche : `restic forget --prune` garde 7 jours, 4 semaines, 6 mois, puis `restic check` relit 2 % des données. `verify` (à lancer à la main) relit 5 %, contrôle l'âge de chaque dernier instantané (alerte au-delà de 36 h) et **restaure le dernier dump** dans un fichier temporaire pour vérifier qu'il est complet.
- **État** : `/var/lib/geopol-backup/status.json` et une copie dans Redis (`backup:status`, 3 jours) pour que la page d'état puisse afficher l'âge de la dernière sauvegarde (prévu au panneau système, 6b-5f). Code de sortie **1** : un composant critique a échoué ; **2** : un composant non critique ; **3** : un passage est déjà en cours. Le service est alors marqué en échec (`systemctl --failed`).

### 27.2 Google Drive : ce qu'il faut savoir avant de choisir

| Point | Constat | Conduite |
|---|---|---|
| **Espace** | Drive gratuit : 15 Go **partagés** avec Gmail et Photos. Le dump texte pèse plusieurs Go, mais restic le compresse et ne renvoie ensuite que les changements. La taille réelle du premier envoi est **inconnue** | l'essai local (27.3, étape 4) la mesure (`du -sh` du dépôt d'essai) ; `rclone about gdrive:` donne l'espace libre ; au besoin, offre Google One de 100 Go (quelques euros par mois) ou stockage objet |
| **Jeton qui expire** | tant que l'application OAuth du projet Google reste « en test », l'autorisation expire au bout de **7 jours** : la sauvegarde cesserait en silence | passer l'écran de consentement **en production** (27.3, étape 5) ; l'avertissement « application non vérifiée » à l'autorisation est normal pour un usage personnel |
| **Droits** | rclone peut ne voir que **les fichiers qu'il a créés** (portée `drive.file`) : il ne lit ni ne modifie le reste de votre Drive | choisir cette portée à la configuration |
| **Corbeille** | un fichier supprimé par `prune` reste 30 jours dans la corbeille et **compte dans le quota** | laisser la corbeille active (filet de sécurité contre un effacement malveillant) ; si le quota manque : `rclone cleanup gdrive:` |
| **Serveur compromis** | le serveur détient le jeton de rclone : un attaquant pourrait effacer le dépôt de Drive (la corbeille donne 30 jours pour le récupérer) | ne pas en faire l'**unique** copie à long terme ; une seconde destination (stockage objet) ou une copie périodique sur disque externe |
| **Compte Google** | un compte verrouillé ou piraté fait perdre la copie | authentification en deux étapes ; Drive pour démarrer, pas pour toujours |
| **Données personnelles** | la base contient des comptes, adresses e-mail et empreintes de mots de passe ; Google est un sous-traitant, éventuellement hors de l'Union | **chiffrement avant l'envoi** : Google ne voit que du texte chiffré ; à mentionner dans la page de confidentialité (formulation proposée au moment de la mise en service) |
| **Perte de la phrase secrète** | sans elle, **toutes** les sauvegardes sont illisibles ; la phrase n'est pas récupérable | gestionnaire de mots de passe **et** copie sur papier, tout de suite |

### 27.3 Mise en service, pas à pas

**Avant tout** : le module et les trois fichiers de réglage (`Flask/modules/backup/systemd/`) arrivent sur le serveur avec le déploiement habituel (`deploy.ps1`). Le dossier `deploy/` du dépôt, lui, n'est **jamais** envoyé (le script l'exclut) : une première version de ce guide pointait vers `deploy/server/` et l'étape 3 échouait avec « No such file or directory ». Contrôle : `ls /var/www/geopol/Flask/modules/backup/systemd` doit lister `geopol-backup.env.example`, `.service` et `.timer`.

1. **Outils** : `apt update && apt install -y restic rclone`, puis `restic version` : il faut la version **0.14 ou plus** (sinon `restic self-update`).
2. **Phrase secrète** (à copier tout de suite dans votre gestionnaire de mots de passe et sur papier) :

```bash
install -d -m 700 /root/.config/geopol-backup
openssl rand -base64 33 > /root/.config/geopol-backup/restic.pass
chmod 600 /root/.config/geopol-backup/restic.pass
cat /root/.config/geopol-backup/restic.pass
```

   **Ne collez jamais cette phrase dans une conversation, un ticket ou un message** (y compris à l'assistant) : quiconque la lit et obtient le dépôt peut déchiffrer les sauvegardes. Si elle a été affichée ou collée quelque part, il suffit de la régénérer **tant qu'aucun dépôt n'a été initialisé** (relancer les trois premières commandes) ; après l'initialisation, la changer demande `restic key passwd`.

3. **Réglages** (le fichier d'exemple documente chaque ligne ; pour l'essai, ne rien changer) :

```bash
install -m 600 /var/www/geopol/Flask/modules/backup/systemd/geopol-backup.env.example /etc/geopol-backup.env
```

4. **Essai en dépôt LOCAL**, pour valider toute la chaîne avant de toucher à Google (et mesurer la taille réelle) :

```bash
cd /var/www/geopol && set -a && . /etc/geopol-backup.env && set +a
install -d -m 700 /var/backups/geopol-restic-essai
.venv/bin/python -m Flask.modules.backup.offsite init
.venv/bin/python -m Flask.modules.backup.offsite check
time nice -n 10 .venv/bin/python -m Flask.modules.backup.offsite run --no-prune
.venv/bin/python -m Flask.modules.backup.offsite status
.venv/bin/python -m Flask.modules.backup.offsite verify
du -sh /var/backups/geopol-restic-essai
```

   Attendu : quatre composants `ok` (ou `redis` / `config` ignorés avec leur raison), `verify` : « dump restauré : … tables, … copies de données, ligne de fin présente ». **Envoyez-moi la sortie de `status`, de `verify` et le `du -sh`** : la taille décide de l'espace nécessaire sur Drive. Relancer `run` une seconde fois doit être **beaucoup plus court** et n'ajouter que quelques Mo (c'est le dédoublonnage ; s'il ajoute presque autant que la première fois, me le dire : il faudra changer de format de dump).
5. **Google Drive**.
   - Sur https://console.cloud.google.com : créer un projet (« geopol-sauvegarde »), **Bibliothèque** → activer **Google Drive API** ; **Écran de consentement OAuth** : type *Externe*, nom et adresse e-mail, puis **Publier l'application** (statut « En production ») ; **Identifiants** → *Créer des identifiants* → **ID client OAuth**, type *Application de bureau* ; noter l'ID client et le secret (gestionnaire de mots de passe).
     Points vérifiés dans la documentation de rclone et celle de Google (octobre 2026) : (1) **créer son propre ID client est obligatoire** : le client partagé de rclone « va cesser de fonctionner pendant 2026 » ; (2) tant que l'application reste en statut **Test**, « les autorisations expirent après une semaine » : **publier AVANT d'autoriser** (un jeton émis en mode Test reste de courte durée, il faut réautoriser après la publication) ; (3) la portée `drive.file` est classée **non sensible** par Google ; l'application n'étant pas vérifiée, l'écran d'autorisation affiche « Google n'a pas validé cette application » (*Paramètres avancés* → *Accéder à… (non sécurisé)*), normal pour un usage personnel ; (4) avec `drive.file`, rclone « ne peut lire que les fichiers et dossiers qu'il crée lui-même » : créer le dossier avec `rclone mkdir` (jamais par l'interface web, il serait invisible) ; (5) l'interface de la console Google change souvent (rubriques *Branding*, *Audience*, *Accès aux données*, *Clients*) : suivre les intitulés du moment, le principe reste le même.
   - Sur le serveur, `rclone config` : `n` (nouvelle destination), nom **`gdrive`**, type **`drive`**, ID client et secret, portée **`drive.file`**, identifiant de dossier racine vide, fichier de compte de service vide, configuration avancée *non*, authentification automatique par navigateur **non** : rclone affiche alors une commande `rclone authorize "drive" "…"` à lancer **sur votre ordinateur** (rclone se télécharge pour Windows : `winget install Rclone.Rclone`) ; coller en retour le jeton obtenu, répondre *non* à « Shared Drive », puis `y` et `q`. Les intitulés exacts peuvent varier selon la version : suivre les questions de rclone.
   - Contrôler : `rclone mkdir gdrive:geopol-backup && rclone about gdrive:` (espace utilisé et libre).
   - Dans `/etc/geopol-backup.env` : `RESTIC_REPOSITORY=rclone:gdrive:geopol-backup`, `RCLONE_CONFIG=/root/.config/rclone/rclone.conf`, `RESTIC_PACK_SIZE=64`, **`RCLONE_DRIVE_USE_TRASH=false`** (sinon chaque fichier supprimé par la rétention va dans la corbeille de Drive, qui compte dans le quota ; rclone envoie à la corbeille par défaut) ; puis `set -a && . /etc/geopol-backup.env && set +a` et `init`, `check`, `run --no-prune` comme à l'étape 4 (le premier envoi prend du temps : lancer plutôt `systemctl start geopol-backup.service --no-block`, qui survit à la déconnexion, après l'étape 6).
6. **Minuteur** :

```bash
cp /var/www/geopol/Flask/modules/backup/systemd/geopol-backup.service /var/www/geopol/Flask/modules/backup/systemd/geopol-backup.timer /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now geopol-backup.timer
systemctl list-timers geopol-backup.timer
```

7. **Contrôle courant** : `python -m Flask.modules.backup.offsite status` (âge de chaque dernier succès) ; `systemctl status geopol-backup.service` ; une fois par mois, `verify` **et** le test de restauration complet ci-dessous.

### 27.4 Restauration

**Test mensuel dans une base jetable** (une sauvegarde jamais restaurée n'est pas une sauvegarde) :

```bash
cd /var/www/geopol && set -a && . /etc/geopol-backup.env && set +a
install -d -m 700 /var/tmp/restauration
restic --repo "$RESTIC_REPOSITORY" --password-file "$RESTIC_PASSWORD_FILE" snapshots --tag postgres
restic --repo "$RESTIC_REPOSITORY" --password-file "$RESTIC_PASSWORD_FILE" dump --tag postgres latest /var/tmp/geopol-backup/geopol.sql > /var/tmp/restauration/geopol.sql
sudo -u postgres createdb geopol_restore_test
sudo -u postgres psql -v ON_ERROR_STOP=1 -q -d geopol_restore_test < /var/tmp/restauration/geopol.sql
sudo -u postgres psql -d geopol_restore_test -c "SELECT count(*) FROM series_archive;"
sudo -u postgres dropdb geopol_restore_test && rm -rf /var/tmp/restauration
```

(le fichier est lu par le shell de `root` : un dossier de mode 700 n'est pas lisible par l'utilisateur `postgres`.) Comparer le compte à celui de la base vivante.

**Lignes `\restrict` / `\unrestrict`.** Depuis août 2025 (PostgreSQL 13.22, 14.19, 15.14, 16.10, 17.6), `pg_dump` écrit `\restrict <jeton>` en tête du dump et `\unrestrict <jeton>` **après** la ligne de fin « PostgreSQL database dump complete » (protection contre une injection de commandes `psql` par un dump piégé). Le contrôle de la sauvegarde en tient compte (il cherche la ligne de fin dans les 4 Ko finaux, pas à une position fixe), mais la **restauration** exige un `psql` d'une version qui connaît ces deux commandes : sinon `invalid command \restrict`. Sur le serveur, `pg_dump` et `psql` viennent du même paquet (`psql --version` doit afficher le même numéro que `pg_dump --version`) ; pour restaurer ailleurs, installer un client de version égale ou supérieure.

**Sinistre** (serveur perdu) : installer PostgreSQL, Redis, Python et l'application ; réinstaller restic et rclone ; recréer le fichier de phrase secrète **depuis votre gestionnaire de mots de passe** ; refaire `rclone config` (même ID client, nouvelle autorisation) ; `restic restore latest --tag config --target /tmp/restauration-config` (`.env`, unités systemd, nginx) ; restaurer PostgreSQL comme ci-dessus dans la base de production ; `restic restore latest --tag sqlite --target /tmp/restauration-sqlite` puis copier les `.db` dans `instance/` ; Redis est un cache : sa restauration est facultative.

### 27.5 Ce que la sauvegarde ne fait pas

- **Le jeton de rclone et la phrase secrète ne sont pas dans la sauvegarde**, volontairement : sans eux on n'ouvre pas le dépôt, les y mettre ne servirait à rien et affaiblirait le chiffrement.
- **Elle ne protège pas d'un serveur compromis** autant qu'une copie hors ligne (27.2).
- **Elle ne remplace pas le test de restauration** : seuls `verify` et la restauration mensuelle disent si la copie sert.
- **La destination Google Drive n'a pas été essayée ici** (aucun accès à restic, rclone ni Google depuis l'environnement d'essai) : voir 27.6.

### 27.6 Vérifications, et ce qui n'est pas vérifié

- **76 tests** : lecture du `.env` et de l'URL de connexion (mot de passe codé, socket, port), configuration et valeurs par défaut, contrôles préalables, chaque composant (dump complet, tronqué, absent, refusé par restic, place insuffisante ; **vraies bases SQLite en mode WAL avec une transaction ouverte pendant la copie**, base corrompue, deux dossiers `instance` ; RDB valide ou non ; fichiers de configuration), rétention, passage complet, codes de sortie 0, 1, 2 et 3, état conservé après un échec, verrou, publication Redis, vérification (dump restauré complet ou tronqué, instantanés trop vieux), modes des fichiers (700 / 600), unités systemd et fichier d'exemple relus **depuis le dossier du module, avec contrôle que `deploy.ps1` les envoie bien sur le serveur** (le dossier `deploy/` est exclu de l'envoi), et le **vrai `pg_dump`** du PostgreSQL local (le fichier produit est accepté par le contrôle de la ligne de fin) ; ce vrai `pg_dump` (16.15) écrit `\unrestrict` après la ligne de fin, ce qu'une fenêtre de lecture trop courte du test avait révélé : un dump de ce format est désormais un cas de test à part (accepté entier, refusé coupé).
- **109 mutations** (lecture du `.env`, URL, masquage du dépôt, réglages, contrôles préalables, chaque contrôle de dump, de SQLite et de RDB, nettoyage des fichiers temporaires, rétention, codes de sortie, état, verrou, publication, vérification, exécution des commandes) : **toutes détectées**.
- **Non vérifié ici** : le comportement de **restic** et de **rclone** eux-mêmes (aucun accès à ces outils ni à Google depuis l'environnement d'essai). Les commandes de restic utilisées (`backup --json`, `forget --group-by host,tags --prune`, `check --read-data-subset`, `snapshots --json --latest 1 --group-by tags`, `dump --tag … latest`, `cat config`, `init`, variable `RESTIC_PACK_SIZE`) sont celles de la documentation de restic 0.14 et suivantes ; l'exécuteur factice des tests joue ce contrat, il ne le prouve pas. C'est la raison de l'**essai local de l'étape 4** : il éprouve restic sur votre serveur, avec vos données, avant tout envoi vers Google. Non vérifié non plus : la durée et le volume du premier envoi, le dédoublonnage réel du dump texte, les intitulés exacts des questions de `rclone config` et de la console Google.

### 27.7 Premier essai en production (8 octobre 2026) et ce qu'il a corrigé

Essai en dépôt **local** (`/var/backups/geopol-restic-essai`), restic 0.16.4, serveur de production :

| Mesure | Résultat |
|---|---|
| `init`, `check` (contrôles préalables) | dépôt créé, tout prêt |
| PostgreSQL | dump texte de **3 082 Mo**, envoyé en **97 s** ; **dépôt entier : 748 Mo** (compression et dédoublonnage de restic : environ 4 pour 1) |
| `verify` | dépôt relu (5 %), dump restauré : **109 tables, 108 copies de données**, ligne de fin présente (l'écart d'une unité est celui d'un parent partitionné, attendu pour `series_archive` : vérifié sur une base d'essai, un parent partitionné produit un `CREATE TABLE` sans `COPY`, alors qu'une table vide produit un `COPY` vide) |
| Redis | 32 Mo, 8 s |
| Configuration | 21 fichiers, 0,7 s |
| Passage complet (`run --no-prune`) | **1 min 51 s** |

La mesure du **dédoublonnage d'une seconde passe** est à faire (elle décide de la durée et du volume des envois quotidiens vers Drive).

**Deux défauts de ma version initiale, révélés par ce premier essai sur les vraies bases :**

1. **`oracle_signals.db` refusée à tort.** Sa migration (`oracle_db.py` : `ALTER TABLE signals_history ADD COLUMN gt_composite REAL NOT NULL DEFAULT 0.5`) laisse des lignes anciennes que `PRAGMA quick_check` de **SQLite 3.45.1** (celui d'Ubuntu 24.04) signale « `NULL value in signals_history.gt_composite` », une fois par ligne, alors que ces lignes se lisent normalement (0,5, aucune valeur `NULL`). Reproduit à l'identique : le message ne concerne que les lignes écrites **avant** l'`ALTER` et disparaît quand elles sont réécrites (`UPDATE t SET c = c`). Le contrôle ne trie plus : ces messages sont des **avertissements** (la note du composant dit combien de valeurs sont *réellement* `NULL`, mesuré avec `typeof(colonne) = 'null'` car `IS NULL` est réduit à « faux » par SQLite sur une colonne déclarée `NOT NULL`), tout autre message reste un échec. La liste de messages lue passe de 100 (valeur par défaut) à 50 000, sinon des centaines d'avertissements auraient pu masquer un vrai dommage placé après eux.
2. **Une base abîmée annulait toute la sauvegarde SQLite.** Avec `geopol.db` en erreur, **aucun** instantané « sqlite » n'avait été envoyé, y compris pour les bases saines. Corrigé : instantané partiel (27.1). Réserve connue : si une base reste abîmée longtemps, les instantanés quotidiens, puis hebdomadaires et mensuels, ne la contiennent plus et la rétention finit par éliminer la dernière copie saine ; l'échec quotidien est là pour que cela n'arrive pas.

`geopol.db` elle-même : l'erreur « `database disk image is malformed` » est **réelle** (elle vient de l'API de copie de SQLite, pas de mon contrôle). Cause et correctif : partie 28 (gestionnaire de migrations qui restaurait la base vivante par copie de fichier).

**Après correction (8 octobre, 21 h 45).** Second passage complet en **1 min 7** : PostgreSQL 51 s et **68 Mo ajoutés** pour un dump de 3 084 Mo (2 % : le format texte se dédoublonne comme prévu) ; SQLite `ok`, **12 bases** (499 Mo avant compression, premier envoi) avec l'avertissement d'`oracle_signals.db` (1 830 lignes, aucune valeur réellement NULL) ; Redis 27 Mo ; configuration 0 Mo. Dépôt : **881 Mo**, soit +133 Mo réels pour 595 Mo « ajoutés » (les volumes annoncés par restic sont avant compression, environ 4,5 pour 1). `verify` : OK (5 % du dépôt relu, dump restauré : 109 tables et 108 `COPY`, ligne de fin présente, quatre instantanés de moins de 0,1 h). **Croissance quotidienne** : à mesurer après le premier passage de nuit (03 h 51) ; avec la rétention prévue (7 jours, 4 semaines, 6 mois) le dépôt devrait rester de l'ordre de 1 à 3 Go, sous réserve de cette mesure. Destination retenue : le Google Drive personnel de l'administrateur (11 Go libres).

**Première nuit (9 octobre, minuterie de 03 h 51).** Passage complet en **37,9 s** : PostgreSQL **349 Mo ajoutés** pour environ 6 h d'écart avec le passage de la veille au soir, SQLite 82 Mo, Redis 28 Mo ; dépôt **983 Mo**, soit **+102 Mo réels** (même rapport d'environ 4,5 pour 1). Aucune restauration de base journalisée (`geopol.db` saine). Ce chiffre porte sur **6 h** et non sur 24 h : la croissance quotidienne réelle se lit **demain** (deux passages de nuit consécutifs). Bornes calculées avec la rétention 7 quotidiens, 4 hebdomadaires, 6 mensuels : si la croissance réelle est de 100 à 300 Mo par jour, le dépôt vise **environ 2,7 à 9 Go** (le dépôt de base compte 0,75 Go, puis 17 instantanés conservés), ce qui est à la limite des 11 Go libres du pire cas. Recommandation de départ : `GEOPOL_KEEP_MONTHLY=3` (au lieu de 6), à remonter une fois la croissance mesurée.

## 28. Corruption récurrente des bases SQLite : le gestionnaire de migrations (8 octobre 2026)

### 28.1 Constat

Découvert par le premier essai de sauvegarde (27.7) : `instance/geopol.db` ne s'ouvre plus (« `database disk image is malformed` », dès la lecture de l'en-tête).

| Fait | Valeur |
|---|---|
| `geopol.db` actuelle | 1 114 112 octets (272 pages), modifiée le 4 octobre 17 h 15 ; en-tête valide (`SQLite format 3`, pages de 4 096 octets, mode journal classique) mais **déclare 313 pages pour 272 présentes** |
| `geopol.db.corrupt.20260919_045605` (précédente, mise de côté le 19 septembre) | 815 104 octets (199 pages) ; en-tête valide, mode **WAL**, **déclare 532 pages pour 199 présentes**, fichier `-wal` voisin vide |
| Autres bases abîmées dans `instance/` | `rss_analyzer.db.corrupt_20260409` (349 Mo) et `rss_analyzer.db.corrupted` (29 mai) |
| Restaurations de sauvegarde journalisées (« `Backup restauré` ») | 259 à 403 **par jour**, moyenne ≈ 320, chaque jour du 25 septembre au 8 octobre (journal systemd) : une toutes les 4 à 5 minutes |
| Dossier `migration_backups` le 8 octobre | une copie de 131 072 octets (modifiée à 12 h 30) puis, à 20 h 21 et 20 h 45, des copies de 1 114 112 octets (date du 4 octobre) : le fichier vivant est **revenu d'un état récent à l'ancienne version de 1,1 Mo** |
| Disque | 167 Go libres, aucun message d'erreur d'entrée-sortie dans `dmesg` |
| Bases saines | `oracle_signals.db`, `omega.db`, `archiviste_v4.db`, `quota.db`, `users.db`, `sdr.db` : jamais abîmées à ce jour |

Les seules bases qui se sont abîmées (`rss_analyzer.db` deux fois, `geopol.db` deux fois) sont exactement celles que gère `Flask/init/database_migrations.py` (plus `sdr.db`, via `init_sdr.py`, qui n'a pas encore souffert).

### 28.2 Mécanisme (lu dans le code, confirmé par les journaux)

Ancienne version de `MigrationManager.run_migrations_for_database`, exécutée à **chaque** initialisation de l'application, donc dans chaque processus de worker :

1. `shutil.copy2(base, copie)` : **copie de fichier** de la base vivante. Elle ignore le journal WAL (les écritures récentes ne sont pas encore dans le fichier principal), et peut être prise en pleine écriture : ce n'est pas une base valide.
2. Les migrations s'exécutent.
3. Au moindre échec : `shutil.copy2(copie, base)` : la copie est **recopiée par-dessus la base vivante**, qui est ouverte et écrite par d'autres processus.

**Pourquoi des échecs permanents ?** La migration 003 de `geopol.db` (index « de performance ») créait des index sur des tables d'autres modules (`alerts`, `article_corroborations`, `sdr_*`, `travel_*`…), dont beaucoup n'existent que dans PostgreSQL. Sur un `geopol.db` neuf elle échoue à chaque fois (« `no such table: main.alerts` », reproduit), donc **chaque initialisation faisait copie, échec, restauration** : environ 320 fois par jour. Chaque restauration est une fenêtre pendant laquelle le fichier est tronqué puis réécrit pendant que d'autres processus y lisent et écrivent, avec un WAL absent de la copie : les deux fichiers abîmés ont exactement la signature « en-tête valide, pages manquantes ».

**Degré de certitude.** Établi : le mécanisme existe, tourne en permanence (journaux), est le seul code Python du dépôt qui écrase une base SQLite en place, et ne concerne que les bases qui se sont abîmées. Très probable : c'est la cause de la corruption (la signature des fichiers est celle d'une copie incomplète rendue au fichier vivant, et le dossier de copies montre un retour dans le passé). Non prouvé : l'instant exact de la première corruption, et l'interprétation de la base actuelle (mode journal classique) comme celle de septembre (WAL).

### 28.3 Correctif

**`Flask/init/database_migrations.py`** :

- **Lecture seule d'abord** : si toutes les migrations sont déjà appliquées (état stable), rien n'est copié, écrit ni verrouillé. Le fichier de la base reste identique à l'octet près (testé, y compris pour une base laissée avec un WAL par un processus arrêté : l'ouverture en lecture seule ne fusionne pas le WAL, une ouverture en écriture le ferait).
- **Copie de sécurité par l'API de sauvegarde de SQLite**, seulement quand il y a des migrations à appliquer : cohérente (WAL compris), sans bloquer les écrivains. Rotation par le **nom** (horodaté) et non par la date du fichier.
- **Chaque migration dans une transaction** (`BEGIN IMMEDIATE`) : en cas d'échec, tout est annulé (le DDL de SQLite est transactionnel).
- **Plus jamais d'écrasement de la base vivante.** Le journal donne le chemin de la copie ; `MigrationManager.restore_backup(base, copie)` écrit la copie **dans** la base par l'API de SQLite (verrouillage correct, les autres connexions voient le résultat), à la main, jamais automatiquement.
- **Verrou entre processus** (`instance/.migrations-<base>.lock`, `flock`) : deux workers ne migrent pas la même base en même temps ; la liste des migrations en attente est relue sous verrou. Si le verrou est inutilisable (plateforme sans `fcntl`, fichier inaccessible, erreur imprévue), on continue sans lui : le verrou protège d'une course, il ne doit jamais empêcher le démarrage.
- Une base illisible n'est ni copiée, ni écrite, ni restaurée : l'erreur est journalisée, les migrations retournent `False`.

**`Flask/init/migrations_catalog.py`** : la migration 003 crée chaque index **seulement si la table et la colonne existent** (liste de 15 index inchangée), au lieu d'échouer. Sur un `geopol.db` neuf, les trois migrations passent en un seul passage, puis plus rien ne se produit aux initialisations suivantes (vérifié : aucun octet écrit, aucune copie).

**Tests** (`Flask/init/tests/`), sur de vraies bases SQLite :

- état stable sans écriture ; base neuve ;
- copie de sécurité contenant des écritures encore dans le WAL (que la copie de fichier perd, démontré dans le test) ; rotation par le nom ;
- échec de migration annulé sans remplacer le fichier (même inode) ;
- **écritures d'un autre processus entre la copie et l'échec conservées**, en mode journal classique (l'ancienne version les perdait : démontré en jouant ce test contre l'ancien code) et en WAL ;
- base illisible et base tronquée comme celle de production laissées octet pour octet ; restauration manuelle ;
- deux workers simultanés (la migration ne tourne qu'une fois) ; verrou inutilisable ; garde-fou structurel (le module n'importe pas `shutil`) ;
- catalogue : 15 index sur la bonne table et la bonne colonne (oracle recopié à la main), tables ou colonnes absentes ignorées.

**Mutations** : le gestionnaire et le catalogue ont été mutés (copie de fichier au lieu de l'API, restauration automatique rétablie, lecture seule retirée, verrou neutralisé, transaction retirée, rotation par date, mauvaise table ou colonne…). Toutes sont détectées sauf trois équivalentes : le `rollback` explicite (la fermeture de la connexion annule déjà la transaction), la copie d'une base inexistante (elle échoue proprement) et le test d'existence de la table (couvert par celui de la colonne).

### 28.4 Remise en service de `geopol.db` (à faire APRÈS le déploiement de ce correctif)

Pourquoi après : avec l'ancien code, une base neuve recevrait aussitôt la boucle copie-échec-restauration.

```bash
cd /var/www/geopol/instance
mv geopol.db geopol.db.corrupt.$(date +%Y%m%d_%H%M%S)          # mise de côté, réversible (comme le 19 septembre)
cd /var/www/geopol
.venv/bin/python - <<'PYEND'
from Flask.init.database_migrations import create_migration_manager
from Flask.init.migrations_catalog import register_all_migrations
manager = create_migration_manager(instance_dir='instance')
register_all_migrations(manager)
print('geopol.db :', manager.run_migrations_for_database('geopol.db'))
PYEND
journalctl --no-pager --since "-10 min" | grep -c "Backup restauré"        # doit afficher 0 : plus aucune restauration
journalctl --no-pager --since "-10 min" | grep -i "malformed" | head -3     # doit être vide
```

Les caches qui vivent dans `geopol.db` se reconstituent ensuite d'eux-mêmes ; certains modules créent leurs tables à la demande. `geopol.db` n'a reçu aucune écriture entre le 4 octobre et sa remise en service. **Effet sur l'Oracle non établi** : en production (`DATABASE_BACKEND=postgresql`), le cache GDELT et la base économique sont écrits dans PostgreSQL, donc l'absence d'écriture dans `geopol.db` ne dit pas, à elle seule, que des lectures ont été dégradées ; le code de l'Oracle (`signal_extractor.py`) interroge d'ailleurs PostgreSQL d'abord (28.5).

### 28.5 À suivre (lot 6c)

- Supprimer les anciennes bases abîmées d'`instance/` une fois qu'on a vérifié qu'il n'y a rien à en tirer (~350 Mo), et les copies de `migration_backups`.
- `instance/celerybeat-schedule` pèse **239 Mo** (un fichier d'ordonnancement fait normalement quelques Ko) : à examiner, il peut ralentir Beat.
- Inventaire des autres accès à `geopol.db` (une trentaine de modules l'ouvrent) : certains créent la base ou ses tables à la demande ; la conserver comme cache partagé ou la supprimer là où PostgreSQL a pris le relais.
- **Constat du 9 octobre** : après la remise en service, `geopol.db` n'a pas été réécrite de la nuit (dernière modification 22 h 55), alors que le cache GDELT est écrit dans PostgreSQL en production. Elle semble donc être un **reliquat** que plusieurs modules ouvrent encore ; à vérifier par deux lectures seules : `SELECT query_days, events_count, fetched_at, now() FROM gdelt_cache;` (PostgreSQL) et la liste des tables et des effectifs de `geopol.db` neuve. Lu dans le code : `Flask/oracle/signal_extractor.py` (`_eco_query`) interroge **PostgreSQL d'abord** dès que `DATABASE_URL` désigne PostgreSQL et ne retombe sur `geopol.db` que sans cette variable (développement local) ; il retourne une liste vide, sans repli sur SQLite, si la requête PostgreSQL échoue. En production, l'Oracle ne dépend donc pas de `geopol.db` pour ces lectures (seule la présence de `DATABASE_URL` dans l'environnement du service est à confirmer). Reste à inventorier les modules qui ouvrent encore ce fichier avant de décider de le conserver ou de le retirer.
- Les scripts ponctuels `Flask/fix_all.py` et `Flask/data_exporter.py` copient aussi des bases avec `shutil.copy2` (sauvegardes, pas de restauration automatique) : à remplacer par l'API de SQLite s'ils servent encore.
