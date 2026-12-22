# Dashboard — audit, corrections et plan d'évolution visuelle

*Octobre 2026 · page https://geopolanalytics.fr/dashboard · gabarit `templates/dashboard_analyses.html`*

Ce document rend compte de trois choses : **l'audit** (ce qui était cassé, et pourquoi), **les corrections** déjà faites dans cette branche, et **le plan de refonte visuelle** proposé pour la suite. Il est écrit pour être relu et discuté : le plan (partie 5) est une proposition, pas une décision.

---

## 1. En bref

| Symptôme signalé | Cause réelle | État |
|---|---|---|
| Graphiques par thème vides, seul le « général » s'affiche | **Aucun article n'est classé par thème depuis fin avril 2026.** Un trigger de la file RAG fausse `lastrowid` (voir 2.1). S'y ajoutaient : timeline filtrée figée sur 30 j, graphique par thème sans canvas dans le HTML | **Corrigé** + rattrapage à lancer (4.1) |
| « Marchés & Finance » vide à chaque actualisation | La watchlist ne contient que deux indices chinois au format AKShare (`sh000852`, `sh000688`), que yFinance ne sait pas coter ; le panneau n'affichait rien d'autre | **Corrigé** (panier de repli + conversion de symboles). Les indices chinois n'ont pas de cours parce que le quota gratuit quotidien d'AKShare est épuisé, pas parce que la collecte est en panne (2.3) |
| Réseau OSoME : ancien rendu, statique, menu sans effet | Le serveur **ignorait le paramètre `topic`** ; rendu propre au dashboard, différent de celui du module ; fenêtre fixe de 7 j, jamais actualisée | **Corrigé** (moteur de rendu partagé, filtre par sujet, période, actualisation) |
| Présentation tronquée | Rail gauche écrasé par `flex-shrink`, panneau du bas qui recouvre le contenu, polices de 7-9 px | Rail corrigé ; **le reste relève du plan (partie 5)** |

Autres anomalies trouvées en route et corrigées : dernier jour absent de toutes les courbes, libellés de dates tronqués (« Fri, 04 Se »), données *inventées* quand la timeline est vide, articles « datés » dans le futur en tête des listes, clés de traduction affichées brutes dans l'Oracle, rubans géants dans le réseau 3D, réponse OSoME envoyée en double.

Vérification : 159 tests automatiques (PostgreSQL + SQLite) et 15 tests JavaScript (statistiques des figures de sentiment), et rendu des **vraies pages** dans Chromium, alimentées par les données de production en lecture seule. Captures dans `SNAPSHOOTS/audit-dashboard-2026-10/`.

### Captures avant / après

| Avant (site en ligne) | Après (pages locales, données de production) |
|---|---|
| ![Thème sélectionné : graphe vide, rien n'explique pourquoi](../../../SNAPSHOOTS/audit-dashboard-2026-10/avant_theme_vide.jpg) | ![Thème sélectionné : message explicite et alerte de classification en retard](../../../SNAPSHOOTS/audit-dashboard-2026-10/apres_theme_vide_explique.jpg) |
| ![Réseau OSoME du dashboard : sphères grises sans liens lisibles](../../../SNAPSHOOTS/audit-dashboard-2026-10/avant_osome.jpg) | ![Réseau OSoME du dashboard : même rendu que le module, sujet et période](../../../SNAPSHOOTS/audit-dashboard-2026-10/apres_osome.jpg) |
| ![Vue d'ensemble actuelle](../../../SNAPSHOOTS/audit-dashboard-2026-10/avant_dashboard.jpg) | ![Graphique par thème (barres 100 %) et marchés complétés](../../../SNAPSHOOTS/audit-dashboard-2026-10/apres_theme_graphique.jpg) |

**Figures d'étude du sentiment** (3.1) :

| RSS (compacte) | Social avec panneau D (Facteur Z) |
|---|---|
| ![Figure d'étude RSS](../../../SNAPSHOOTS/audit-dashboard-2026-10/apres_figure_sentiment_rss.jpg) | ![Figure d'étude social](../../../SNAPSHOOTS/audit-dashboard-2026-10/apres_figure_sentiment_social.jpg) |
| ![Fenêtre plein format, fond clair](../../../SNAPSHOOTS/audit-dashboard-2026-10/apres_figure_etude_plein_format.jpg) | ![Planche exportée en PNG](../../../SNAPSHOOTS/audit-dashboard-2026-10/apres_planche_export_png.jpg) |

*Le panneau du bas, ouvert, recouvre encore « Sentiment social » et « Vue analytique » : voir `SNAPSHOOTS/audit-dashboard-2026-10/apres_panneau_bas.jpg` et la partie 5.*

---

## 2. Audit détaillé

### 2.1 Graphiques par thème — la cause racine est dans la base

**Constat sur le site en ligne.** `/api/articles?theme=conflict_security` renvoie des articles dont le plus récent date du **23 avril 2026** (id ≈ 88 400), alors que les articles courants ont des id ≈ 2,5 millions. `/api/stats/timeline/themes` renvoie `0 point` pour tous les thèmes. Le tableau « Vue analytique » affichait donc des totaux « depuis toujours » (ex. 3 626 pour Conflits & Sécurité) à côté de KPI sur 30 jours (272 854 articles).

**Cause.** `PgCursor.lastrowid` (`Flask/database_pg.py`) était lu avec `SELECT lastval()`, c'est-à-dire *la dernière séquence utilisée dans la session*. Or `fn_rag_enqueue` (trigger `rag_trg_articles_insert`) insère dans `rag_reindex_queue` après chaque `INSERT` sur `articles` : `lastrowid` renvoyait l'id de la **file RAG**, pas celui de l'article. `RSSManager.process_article` classait alors l'article… sous un mauvais identifiant :

- soit aucun article portant cet id → l'étiquetage s'arrête en silence (`save_theme_analysis` retourne sans erreur) ;
- soit un **ancien article** portant par hasard cet id → ses étiquettes thématiques sont effacées et remplacées par celles de l'article récent, et son `global_score` est écrasé.

Le test `Flask/modules/core/tests/test_database_pg_lastrowid.py` reproduit le défaut sur l'ancien code (échec) et passe avec le correctif. Il fonctionne sur une base vide tant que les deux séquences restent alignées, d'où un bogue invisible en développement.

**Autres défauts qui masquaient le problème :**

- `/api/stats/timeline/themes` ignorait `?days=` (30 jours en dur) ;
- `#ra-theme-chart` n'existait plus dans le HTML : `raRenderThemes()` ne dessinait rien depuis la refonte du panneau ;
- en mode thème, une timeline vide faisait calculer les KPI sur 100 articles d'avril : chiffres trompeurs ;
- `ThemeAnalyzer` mettait en cache **à vie** un chargement de thèmes vide ;
- `analyze_article` renvoyait `{}` pour un article sans contenu (titre seul ignoré) ;
- les regex des mots-clés étaient recompilées pour chaque article (cache `re` limité à 512 motifs).

**Corrections** : `lastrowid` lit la séquence de la table cible ; `tag_recent_articles_themes` (Celery, toutes les heures, `:25`) classe les articles manquants par lots avec un point de reprise ; message explicite à la place d'un graphe muet + bandeau « classification à jour jusqu'au … » ; graphique par thème rétabli (bascule *Tableau / Graphique*, barres 100 % cliquables qui filtrent tout le tableau de bord) ; tableau et graphique suivent la période choisie.

### 2.2 Courbes : trois défauts d'API

| Défaut | Effet | Correctif |
|---|---|---|
| `ORDER BY date ASC LIMIT 30` sur une fenêtre de 31 jours calendaires | le **jour courant n'apparaissait jamais** | suppression du `LIMIT` |
| PostgreSQL renvoie des `date` que `jsonify` sérialise en RFC 822 | axe X illisible : « Fri, 04 Se », « Sat, 05 Se »… | dates ISO côté serveur + lecture tolérante côté client |
| `if not timeline_data:` → génération de **données factices** | des chiffres inventés pouvaient s'afficher | liste vide, jamais de données fabriquées |

### 2.3 Marchés & Finance

`/economic/api/watchlist/my` renvoie deux lignes, `sh000852` (CSI 1000) et `sh000688` (CSI STAR), déclarées `data_source: yfinance` mais saisies au format AKShare : **aucun cours**. Le panneau les affichait telles quelles (« — », « 0.00% »). En parallèle `/economic/api/markets/indices` contient 18 indices, dont 9 avec un vrai cours (S&P 500, CAC 40…) et 9 sans valeur (tous les indices AKShare).

**Précision sur AKShare (rectificatif).** Une première version de cet audit parlait d'une « panne » de la collecte AKShare. C'était une mauvaise lecture : le quota gratuit quotidien d'AKShare est consommé très vite, surtout par l'Investo-meter. Depuis, yFinance est prioritaire pour presque tous les indices (là où ils existent) et AKShare ne sert plus que pour les séries introuvables ailleurs, principalement les **futures chinois** de la page /economic. Les 9 indices sans cours dans `/economic/api/markets/indices` sont donc ceux qui dépendent d'AKShare quand le quota du jour est épuisé : `current_price: null` est le comportement attendu dans ce cas, pas un défaut à réparer. Le dashboard n'en dépend plus (panier de repli yFinance). Si l'on veut voir ces cours plus tard dans la journée, la seule vraie piste est de **réduire la consommation d'AKShare par l'Investo-meter** (mise en cache plus longue, ou source alternative pour ses séries), pas de relancer la collecte.

### 2.4 Réseau OSoME

| Constat | Détail |
|---|---|
| Menu sans effet | `build_propagation_network(topic=…)` ignorait `topic` (commentaire dans le code : « topic ignoré ») |
| Rendu « ancien » | le dashboard avait sa copie d'une ancienne version (sphères grises, liens quasi invisibles) ; le module avait sa propre « constellation » (halos, graines, flux viraux). Deux codes qui divergeaient |
| « Statique » | fenêtre figée à 7 j, aucune actualisation, caméra immobile |
| Réponse doublée | l'API renvoyait les nœuds **deux fois** (`nodes` + `graph_data.nodes`) : 1,03 Mo pour 570 nœuds |
| Rubans géants | la **viralité n'est pas bornée** (max 402 dans les données) et servait de largeur de lien : des liens de plusieurs centaines d'unités. Le module en souffrait aussi |
| Écriture inutile | chaque consultation du dashboard enregistrait un réseau en base |
| Ordre de chargement | three.js chargé *après* 3d-force-graph : les halos lumineux (Sprites) ne s'affichaient pas |
| « Centre vide » sur la capture du 4 oct. | La capture montrait 400 points minuscules éparpillés. Deux causes : (1) la réduction à 400 nœuds gardait « les plus connectés » et laissait des nœuds privés de leur voisin, devenus des points isolés ; (2) la répulsion dispersait les ~220 petites cascades sans lien entre elles, loin du centre. Corrigé : on garde des **cascades entières** (les plus grandes d'abord), rappel vers le centre (`gravity`), nœuds et liens plus visibles. Voir la nouvelle `apres_osome.jpg` |

Le réseau **se peuple bien** côté serveur (56 nœuds sur 24 h, 568 sur 7 j, 800 sur 30 j) ; c'est la fenêtre fixe et l'absence d'actualisation qui donnaient l'impression d'un graphe figé.

### 2.5 Autres anomalies

- **Oracle, « horizons temporels »** : textes construits en JS avant l'arrivée du dictionnaire de traduction → clés brutes (`analyses.oracle_horizon_1w`) pour tout nouveau visiteur. Re-rendu sur l'événement `i18n:ready`.
- **Articles datés dans le futur** : un flux avait publié un article du 25 oct. un 4 oct. ; trié par date décroissante, il occupait la première place de « Veille RSS » et du bandeau, « à l'instant », tant que sa date n'était pas atteinte. Date plafonnée à l'ingestion et articles futurs exclus de `/api/articles`.
- **Rail gauche** : les panneaux étaient écrasés (`flex-shrink`) et leur contenu tronqué (5ᵉ ligne de marchés, alertes, horizons). Le rail défile désormais.
- **Poids de la page** : 3d-force-graph (≈ 700 Ko) était chargé pour tous ; il l'est maintenant à la première ouverture de l'onglet OSoME.

### 2.6 Constats non corrigés (hors périmètre ou à décider)

- `templates/` **et** `Flask/templates/` contiennent chacun un `dashboard_analyses.html` et un `osome_dashboard.html` différents. Seul `templates/` est servi (`refactored_core.py`, `template_folder`). Les copies de `Flask/templates/` sont du code mort qui induit en erreur.
- `static/js/osome_dashboard.js` n'est chargé par aucune page ; `MARKET_SYMBOLS` (dashboard) est inutilisé ; `Flask/routes.py` redéfinit des routes déjà servies par les modules.
- Le dashboard fait **≈ 32 requêtes au chargement** et rafraîchit tout toutes les 5 min, onglet visible.
- `/api/stats` renvoie `theme_stats` en dictionnaire : l'ordre `ORDER BY article_count DESC` est perdu (Flask trie les clés). Le client retrie désormais.
- `globe3d.js` demande ses textures en `http://unpkg.com/…` (contenu mixte potentiel).
- Les 11 tests existants de `Flask/modules/social/tests` échouent (`login_manager` absent) ; avant l'ajout du `__init__.py` manquant ils n'étaient même pas collectés. Non traité.
- Aucune CI ne lance les tests des modules (`.github/workflows/tests.yml` ne cible que `tests/…`).

### 2.7 Horodatages erronés (problème récurrent)

**Cause (précisée avec toi).** `TheMacFlySolution.py` (local, ignoré par git : je ne l'ai pas lu) corrigeait les **dates futures** qui bloquaient le traitement des sentiments RoBERTa en début de développement. Un contournement a été ajouté depuis, mais la cause n'était pas traitée : de **mauvaises lectures des formulations d'horodatage** selon les sources européennes, américaines, russes et chinoises. Le code confirme, dans l'analyse des dates des sites (`SocialAggregator._parse_date`, Nitter) comme dans celle des flux RSS :

| Défaut relevé | Exemple | Effet |
|---|---|---|
| « Il y a » traduit mot à mot | le code cherchait « 3 heures **plus tôt** » (français) et « 3 Stunden **her** » (allemand) ; « il y a 3 heures » et « vor 3 Stunden » n'étaient pas reconnus. Russe, chinois, espagnol, portugais : aucun motif | retombait sur « maintenant » (date fausse, mais pas future) |
| Jour/mois toujours lu jour d'abord | « 09/11/2026 » (11 septembre pour une source américaine) lu 9 novembre | **date future** |
| Abréviation pointée | « 4 oct. 2026 » échouait | le repli français « réussissait » en renvoyant *maintenant* : les formats italiens et `dateutil` n'étaient **jamais atteints** (code mort) |
| Fuseau supposé UTC | l'heure de Pékin (UTC+8) ou de Moscou (UTC+3) écrite sans fuseau | **heure du futur** jusqu'à 8 h |
| Aucune garde avant l'écriture | `social_posts.pub_date` enregistré tel quel (`save_posts`) | la date future entrait en base et bloquait la suite |
| **Flux RSS : feedparser lit de travers** | `<pubDate>2026年10月4日 15:30</pubDate>` devient le **1er octobre** (jour 4 → 1), sans erreur ; les dates russes (« 4 октября 2026 ») et françaises en toutes lettres donnent `published_parsed = None` | date fausse silencieuse, ou repli sur *maintenant* |
| `pipeline_injector.py` (SQLite direct) | texte ISO avec décalage (`+02:00`) inséré tel quel | un `TIMESTAMP` PostgreSQL ignore le décalage : l'heure locale de la source est stockée comme UTC |

**Correction durable.** Un analyseur unique, `Flask/article_dates.py`, utilisé par tous les chemins d'ingestion :

1. `parse_date_text` lit le texte écrit par un site en **français, anglais, espagnol, italien, allemand, portugais, russe, ukrainien et chinois** : durées (« il y a 3 heures », « vor 3 Stunden », « hace 3 horas », « 3 ore fa », « 3 часа назад », « 3小时前 », « à l'instant »), « hier / вчера / 昨天 » avec heure, mois en toutes lettres (génitif russe, abréviations pointées), `2026年10月4日`, RFC 822, ISO, horodatage Unix. Jour/mois ambigus : jour d'abord par défaut (point = usage russe/allemand), **et si cette lecture tombe dans le futur alors que l'autre non, c'est l'autre qui est retenue**. Un texte illisible donne `None` : jamais de date inventée.
2. **RSS** (`resolve_pub_date`) : si feedparser ne lit pas la date, le texte brut du flux est analysé ; si les deux lectures s'écartent de plus de 30 h (ce qu'aucun fuseau n'explique), c'est le texte qui est retenu (cas `2026年10月4日 15:30` → le 4 octobre, et non le 1er).
3. **Garde unique** (`sanitize_date`) : date future (> 1 h) ou antérieure à 2000 → heure d'ingestion ; appliquée dans `rss_manager`, `rss_aggregator`, `social_aggregator` (dont `save_posts`, point de passage de tous les connecteurs sociaux), `social_aggregator_improved`, `nitter_advanced`. Les sources fautives sont journalisées (`[RSS] Dates incohérentes corrigées dans <url>`, `[SAVE] Dates incohérentes…`).
4. **Filet en base** : tâche Celery `repair_article_dates`, toutes les heures à `:40`, sur `articles` **et** `social_posts` : `pub_date = created_at` pour les lignes à date future ou absurde, quel que soit le chemin d'insertion. Idempotente ; elle journalise les sources les plus fautives.

À l'usage : `TheMacFlySolution.py` devient inutile pour les dates futures ; je suggère de le garder tant que le journal `[DATES]` n'a pas été vu vide quelques jours.

Ce qui reste hors de portée, par nature : une heure **sans fuseau** écrite par un site en heure locale (Pékin, Moscou) ne peut être convertie sans connaître le fuseau de la source. Elle est prise pour de l'UTC, puis ramenée à l'heure d'ingestion si elle tombe dans le futur ; la date reste juste, l'heure peut être décalée. Le paramètre `source_utc_offset_hours` existe pour renseigner ce fuseau source par source (à faire dans la configuration des sources si cette précision compte). `DS_Agent/pipeline_injector.py` n'utilise pas encore l'analyseur (SQLite direct) ; la tâche horaire le couvre en aval. Je n'ai pas lu les anciennes lignes déjà en base : seules les dates futures ou absurdes sont réparées, pas les dates plausibles mais fausses.

---

## 3. Ce qui a changé

| Fichier | Changement |
|---|---|
| `Flask/database_pg.py` | `lastrowid` lit la séquence `id` de la table cible (corrige la cause racine) ; `None` si l'`INSERT` est ignoré |
| `Flask/theme_analyzer.py` | pas de cache d'un chargement vide ; regex précompilées + pré-filtre ; titre seul accepté ; `tag_articles_batch()` (rattrapage groupé) ; `repair_misattributed_tags()` (réparation ciblée, avec simulation) |
| `Flask/tasks/scheduled_tasks.py`, `Flask/celery_app.py` | tâche `tag_recent_articles_themes`, planifiée à `:25` chaque heure |
| `Flask/modules/indicators/routes.py` | timelines : jour courant, dates ISO, `?days=` pour les thèmes, pas de données factices, borne haute ; `/api/stats?theme_days=` ; `theme_last_tagged` |
| `Flask/osome_topics.py` (nouveau), `Flask/osome_analyzer.py` | filtre par sujet (mots-clés des thèmes de la plateforme + liste de secours, insensible aux accents) ; `topic_counts` ; `persist` |
| `Flask/modules/social/routes_networks.py`, `Flask/routes_osome.py` | `persist`, `max_nodes`, validation de `days` ; nœuds envoyés une seule fois |
| `static/js/osome_constellation.js` (nouveau) | moteur de rendu 3D **partagé** module + dashboard ; largeur de lien bornée ; cadrage automatique ; rotation lente ; mise à jour sans repartir de zéro |
| `templates/osome_dashboard.html` | utilise le moteur partagé (−360 lignes) |
| `templates/dashboard_analyses.html` | panneau OSoME (sujet, période, légende, chiffres, actualisation 5 min) ; graphique par thème ; états vides expliqués ; marchés ; rail gauche ; Oracle i18n |
| `Flask/economic/services/watchlist_service.py` | `sh000852` → `000852.SS` pour yFinance |
| `Flask/rss_manager.py`, `Flask/modules/articles/routes.py` | dates futures plafonnées à l'ingestion et exclues des listes |
| `static/i18n/*.json`, `static/js/i18n.js`, `templates/base*.html` | 16 clés ajoutées (FR/EN/ES/RU/ZH) ; version du dictionnaire incrémentée |
| `static/js/sentiment_stats.js`, `static/js/sentiment_figure.js`, `static/css/sentiment-figure.css` (nouveaux) | figures d'étude du sentiment RSS et social (voir 3.1) ; 80 clés `analyses.sf_*` dans les 5 langues |
| `Flask/osome_analyzer.py`, `static/js/osome_constellation.js` | réduction par cascades entières ; options `gravity`, `charge`, `linkDistance`, `linkOpacity`, `linkMinWidth`, `fitPadding` (défauts inchangés pour le module) |
| `Flask/article_dates.py` (nouveau), `Flask/rss_manager.py`, `Flask/rss_aggregator.py`, `Flask/social_aggregator.py`, `Flask/social_aggregator_improved.py`, `Flask/nitter_advanced.py`, `Flask/tasks/scheduled_tasks.py`, `Flask/celery_app.py` | analyseur de dates multilingue unique, garde avant écriture, tâche horaire de réparation articles + publications sociales (voir 2.7) |
| `Flask/fluxStrategiques/indicators/stress_index.py`, `Flask/tasks/scheduled_tasks.py`, `Flask/modules/investo_meter/service.py`, `Flask/modules/economic/routes_markets.py`, `static/js/dashboard/signals_view.js` (nouveau), `static/js/dashboard/console.js` | phase 3 : indice de stress corrigé à la source (pas de score ni de 50 sans source) et consommateurs harmonisés ; cotations avec cache serveur, horodatage et appel groupé ; onglets Signaux & événements (deux colonnes, radio repliée, zone et rayon tels que publiés par le SDR) et Flux (stress composite) ; lien vers les chandeliers (voir `PROPOSITION_REFONTE_DASHBOARD_2026-10-25.md`, § 12) |
| `static/js/dashboard/console.js`, `static/js/dashboard/market_pulse.js` (nouveaux), `templates/dashboard_analyses.html`, `static/css/emma.css`, `Flask/modules/economic/routes_markets.py` | phase 2 : bandeau-pouls (OMEGA, stress, signaux, 2 meilleurs / 2 pires cours avec âge) et Console à onglets (Veille, Marchés, Signaux & événements, Flux) à la place du tiroir à colonnes ; bloc « Marchés » du rail gauche supprimé ; hauteur réelle de l'en-tête et du bandeau défilant prises en compte ; `/quote` sans variation fabriquée (voir `PROPOSITION_REFONTE_DASHBOARD_2026-10-25.md`, § 11) |
| `templates/dashboard_analyses.html`, `static/css/emma.css`, `Flask/fluxStrategiques/app_integration.py`, `Flask/modules/investo_meter/routes.py` | phase 1 : valeurs absentes affichées « n/d » (jamais 0 ni « neutre »), score de flux avec sa classe (calculé / statique), `macro-pulse` sans score à froid, colonne OMEGA du tiroir supprimée (doublon), polices du tiroir ≥ 10 px (voir `PROPOSITION_REFONTE_DASHBOARD_2026-10-25.md`, § 9) |
| `templates/dashboard_analyses.html`, `static/js/sentiment_figure.js`, `static/css/sentiment-figure.css`, `static/js/tests/browser/` (nouveau) | retour de la vue « Tableau » à la figure : grilles en `minmax(0,1fr)`, sélecteur « Figure \| Tableau » ; contrôle sur la vraie page à 1366 et 1920 px (voir `PROPOSITION_REFONTE_DASHBOARD_2026-10-25.md`, § 1) |

Tests ajoutés : `indicators` (10), `thematic` (9), `social/test_osome_topics` (29, dont 4 sur PostgreSQL), `economic/test_watchlist_symbols` (11), `articles` (97, dont 95 sur les dates : 66 formulations FR/EN/ES/IT/DE/PT/RU/UK/ZH, flux RSS réels via feedparser, réparation), `core/test_database_pg_lastrowid` (3, PostgreSQL), et 15 tests JavaScript (`node --test static/js/tests/sentiment_stats.test.js`). Ceux qui touchent à SQL sont joués sur **PostgreSQL et SQLite** (`GEOPOL_TEST_DATABASE_URL=postgresql://… pytest …`).

### 3.1 Figures d'étude du sentiment (RSS et réseaux sociaux)

Les deux petits graphiques d'évolution sentimentale du dashboard ont été remplacés par une **figure d'étude** commune (`SentimentFigure`), pensée pour servir de référence visuelle dans un travail :

| Panneau | Contenu | Pourquoi |
|---|---|---|
| **A** composition | barres divergentes centrées sur 0 : Positif + Neutre + au-dessus, Neutre − + Négatif en dessous ; parts (%) ou effectifs | échelle bleu ↔ rouge, deux intensités par bord (validée avec le validateur dataviz) ; la couleur suit la polarité |
| **B** indice | `S = P(positif) − P(négatif)` (ou biais ambiant, ou entropie de Shannon normalisée), points du jour, **moyenne glissante sur effectifs cumulés** et **intervalle de confiance à 95 %** | on compare des tendances avec leur incertitude ; la moyenne de ratios donnerait le même poids à un jour de 50 articles et à un jour de 10 000 |
| **C** volume | nombre d'éléments classés par jour | juger la représentativité de chaque jour |
| **D** (social) | Facteur Z (divergence presse / réseaux) avec ses bandes d'interprétation | même axe des jours que A–C |

Choix de rigueur : **un seul axe par panneau** (jamais de double échelle) ; jours partiels ou à faible effectif **affichés en transparence et exclus des moyennes** ; week-ends grisés ; survol et **flèches du clavier** (infobulle commune aux panneaux) ; **vue Tableau** des mêmes données ; **export CSV** avec métadonnées (titre, source, périmètre, date de génération, formules) ; **export PNG « planche »** sur fond clair (titre, légende, note de méthode, source) ; **fenêtre plein format** (fond clair/sombre) ; bouton « ? » qui détaille la méthode et les limites.

Constats faits en construisant les figures (non corrigés, à garder en tête) :

- **Échelle de polarité.** RoBERTa classe chaque élément sur une échelle ordonnée à **quatre niveaux** (Négatif < Neutre − < Neutre + < Positif) ; le neutre est volontairement scindé en deux pour mesurer la nuance (seuils dans `Flask/sentiment_analyzer.py` ; sous 0,4 de confiance, l'élément est rangé dans l'un des deux niveaux neutres d'après son score). La figure est construite sur ce principe : elle montre les niveaux **et les écarts entre eux** (panneau A, indice net S, biais entre les deux neutres), car ce sont leurs variations — pas la valeur d'un jour — qui révèlent une évolution ou un retournement d'opinion. L'infobulle donne la variation de S d'un jour à l'autre (entre jours interprétables).
- L'intervalle à 95 % mesure l'erreur d'échantillonnage, pas le biais de sélection des sources, et suppose des articles indépendants (dépêches reprises : optimiste). Les volumes sont élevés (≈ 9 000 articles/jour) : les bandes sont donc étroites.
- Les deltas affichés sous l'ancien graphique RSS étaient **tirés du sentiment social** : mauvaise source, supprimés. L'écart entre flux médiatiques (RSS) et flux « populaires » (réseaux sociaux) est le rôle du **Facteur Z** (`social_comparator_v3.py`, calculé côté serveur sur des segments de temps bornés par les événements clivants) : la figure l'affiche (panneau D) sans le recalculer.
- `/api/stats` renvoie encore un texte `categories_explanation` avec d'anciens seuils ; l'échelle du Facteur Z existe sous deux libellés (backend et dashboard) : le dashboard suit maintenant celle du backend.
- Les figures rendent visible le **trou de collecte du début de septembre** (38 articles le 10 sept. et 69 le 11, contre ≈ 9 000 par jour ; 1,7 à 3,2 k du 7 au 9). C'est attendu : le système était à l'arrêt pendant la récupération, par script autonome, de plus de 55 000 publications sociales (période où le worker se faisait tuer, lors d'une des refactorisations). Ces jours apparaissent en transparence et sont exclus des moyennes ; la note de méthode le précise.

---

## 4. À faire après le déploiement

### 4.1 Rattraper les thèmes (indispensable)

Le correctif empêche que cela se reproduise, mais l'historique manque. La tâche horaire démarre seule, 30 jours en arrière. Pour la lancer tout de suite (comme `gunicorn.conf.py` le fait pour `precompute_flux_risk`) :

```python
from Flask.celery_app import celery_app
celery_app.send_task('Flask.tasks.scheduled_tasks.tag_recent_articles_themes',
                     kwargs={'backfill_days': 45, 'reset': True})
```

Elle s'enchaîne seule par lots de 1 000 articles (≈ 12 000 articles/s en local ; 300 000 articles ≈ quelques minutes). Surveiller `[THEMES] Etiquetage thèmes : …` dans les logs. Contrôle : `/api/stats/timeline/themes?themes=conflict_security&days=30` doit renvoyer des points, et le bandeau « Classification thématique à jour jusqu'au… » disparaît.

### 4.2 Réparer les étiquettes posées sur de mauvais articles

Entre l'arrivée du trigger RAG et le correctif, des étiquettes ont été posées sur d'**anciens** articles dont l'id coïncidait avec celui de la file RAG. Diagnostic (lecture seule) :

```sql
-- étiquettes écrites après le 23/04 sur des articles publiés avant cette date
SELECT COUNT(DISTINCT ta.article_id)
FROM theme_analyses ta JOIN articles a ON a.id = ta.article_id
WHERE ta.created_at >= '2026-04-23' AND a.pub_date < '2026-04-23';
```

Ce compte est un **majorant** : il inclut aussi des articles anciens ingérés tard (flux ajouté après le 23/04) et des réétiquetages volontaires. Ne pas lancer pour autant `reanalyze_themes_batch` : elle relit **toute** la base, et laisse en place les mauvaises étiquettes d'un article auquel aucun thème ne correspond.

Réparation ciblée : la tâche `repair_misattributed_themes` ne regarde que les articles **ingérés avant** le 23/04 (`created_at`) qui portent des étiquettes **écrites depuis**. Chacun est reclassé d'après son propre texte ; l'ensemble de thèmes n'est remplacé que s'il diffère (supprimé sans remplacement si rien ne correspond). Un article déjà correct, ou ingéré après le 23/04, n'est jamais touché ; elle est idempotente. Lancer d'abord en **simulation** (`dry_run=True`, par défaut : compte sans écrire), puis `dry_run=False` (commandes en 4.4). Le `global_score` de ces articles (écrasé par le bug, recalculé seulement à l'ingestion) n'est pas réparé.

### 4.3 À vérifier

- la consommation d'AKShare par l'Investo-meter (2.3) : c'est la cause du quota épuisé ;
- l'actualisation du réseau OSoME : le premier chargement après déploiement doit afficher des chiffres par sujet (« Géopolitique 237 · Économie 39 · Sécurité 147 » sur les données d'aujourd'hui) ;
- les logs `[DATES]` après la première heure : la liste des flux qui envoient de mauvaises dates (2.7) ;
- les nouvelles figures de sentiment (dashboard, onglet Analyse RSS et bloc Sentiment social) ;
- vider le cache navigateur n'est pas nécessaire : les versions des scripts et du dictionnaire ont été incrémentées.

### 4.4 Commandes à lancer sur le serveur (prêtes à coller dans bash)

Les blocs Python et SQL de ce document ne se collent **pas** directement dans bash (`syntax error near unexpected token '('`) : on les passe à `python` (bloc `<<'EOF'`) ou à `psql`. Python de l'appli : `/var/www/geopol/.venv/bin/python3` (sinon : `ps -eo args | grep -i '[c]elery' | head -3`).

Rattrapage des thèmes (45 jours ; `'backfill_days': 180` pour tout l'historique depuis avril) :

```bash
cd /var/www/geopol
/var/www/geopol/.venv/bin/python3 - <<'EOF'
from dotenv import load_dotenv
load_dotenv('/var/www/geopol/.env')
from Flask.celery_app import celery_app
r = celery_app.send_task('Flask.tasks.scheduled_tasks.tag_recent_articles_themes',
                         kwargs={'backfill_days': 45, 'reset': True}, queue='data')
print('envoyée :', r.id)
EOF
```

Diagnostic des étiquettes mal posées (lecture seule ; `psql` lit `DATABASE_URL` dans `.env`) :

```bash
psql "$(grep -E '^DATABASE_URL=' /var/www/geopol/.env | cut -d= -f2- | tr -d "'\"")" -c "SELECT COUNT(DISTINCT ta.article_id) FILTER (WHERE a.created_at < '2026-04-23') AS ingeres_avant, COUNT(DISTINCT ta.article_id) FILTER (WHERE a.created_at >= '2026-04-23') AS ingeres_apres FROM theme_analyses ta JOIN articles a ON a.id = ta.article_id WHERE ta.created_at >= '2026-04-23' AND a.pub_date < '2026-04-23';"
```

`ingeres_apres` : articles anciens ingérés tard, légitimes. `ingeres_avant` : les suspects, traités par la tâche suivante.

Réparation ciblée : **simulation d'abord**, avec le résultat affiché (`'dry_run': False` pour écrire) :

```bash
cd /var/www/geopol
/var/www/geopol/.venv/bin/python3 - <<'EOF'
from dotenv import load_dotenv
load_dotenv('/var/www/geopol/.env')
from Flask.celery_app import celery_app
r = celery_app.send_task('Flask.tasks.scheduled_tasks.repair_misattributed_themes',
                         kwargs={'since': '2026-04-23', 'dry_run': True}, queue='data')
print('envoyée :', r.id)
print(r.get(timeout=900))      # {'candidates': n, 'wrong': n, 'fixed': 0, 'dry_run': True}
EOF
```

Contrôle : `curl -s 'http://127.0.0.1:5000/api/stats/timeline/themes?themes=conflict_security&days=30' | head -c 400` doit renvoyer des points ; journaux : `journalctl -u <service worker> -n 200 --no-pager | grep -E 'THEMES|DATES'` (nom du service : `systemctl list-units --type=service | grep -iE 'geopol|celery'`).

---

## 5. Plan d'évolution visuelle (proposition)

### 5.1 Diagnostic ergonomique

Mesuré sur la page actuelle (1920 × 1080) :

- **Tout est visible en même temps** : 3 colonnes (220 px / reste / 290 px) + 5 colonnes dans le panneau du bas, une vingtaine de blocs, ≈ 32 requêtes au chargement. Rien n'est hiérarchisé : l'œil n'a pas de point d'entrée.
- **Période, thème et sujet ne gouvernent pas les mêmes blocs.** La période et le thème n'agissent que sur le graphique principal, ses KPI et (depuis les corrections) le tableau par thème ; le sujet OSoME seulement sur le réseau ; Oracle, OMEGA, sentiment social, marchés ont chacun leur propre fenêtre. L'utilisateur croit filtrer « le dashboard » et ne filtre qu'une partie.
- **Troncatures structurelles** : `overflow:hidden` par défaut sur les panneaux, panneau du bas qui **recouvre** le contenu (« Sentiment social » et « Vue analytique » coupés quand il est ouvert), texte OMEGA coupé, colonne du bas à 5 blocs.
- **Lisibilité** : 158 déclarations de police à 7–9 px, contraste faible du gris sur noir.
- **Mobile/tablette** : sous 800 px les deux rails sont *supprimés* (`display:none`) : l'information disparaît au lieu de se réorganiser.
- **Dette technique** : 3 177 lignes de JavaScript et 444 attributs `style=` dans le gabarit. Chaque changement de mise en page touche logique et présentation.

### 5.2 Principes proposés

1. **Un contexte global** (période · thème · sujet) visible en permanence et partagé par tous les blocs.
2. **Zéro troncature** : une carte montre son contenu complet ou propose explicitement « voir plus » ; jamais de coupe silencieuse.
3. **Divulgation progressive** : synthèse d'abord (KPI + tendance), détail à la demande (tiroir latéral ou onglet).
4. **La donnée dit son état** : fraîcheur et santé de chaque source visibles (le bandeau « classification en retard » en est le premier exemple) — un graphe vide doit toujours dire pourquoi.
5. **Une seule source pour chaque rendu** (comme `osome_constellation.js` désormais) : un composant, plusieurs pages.

### 5.3 Maquette cible (écran large)

```
┌ En-tête GEOPOL (inchangé) ─────────────────────────────────────────────────────────────┐
│ CONTEXTE   Période [24 h · 7 j · 30 j · 90 j]   Thème [Tous ▾]   Sujet réseau [Tous ▾]   │
│            ● RSS à jour   ● Thèmes ⚠ jusqu'au 23/04   ● Marchés à jour   ● OSoME à jour    │
├───────────────┬─────────────────────────────────────────────────────────┬───────────────┤
│ SITUATION     │  [ Synthèse ] [ Thèmes ] [ Réseaux ] [ Marchés ]          │ SIGNAUX       │
│ Oracle        │                                                         │ OMEGA         │
│ OMEGA-score   │  Synthèse : KPI · évolution émotionnelle · distribution │ Tensions      │
│ Alertes       │  Thèmes   : barres 100 % + tendance par thème + table   │ Veille RSS    │
│ (cartes       │  Réseaux  : constellation OSoME plein cadre + panneau   │ (cartes       │
│  repliables)  │             influenceurs / cascades                     │  repliables)  │
│               │  Marchés  : indices, matières, watchlist, secteurs      │               │
├───────────────┴─────────────────────────────────────────────────────────┴───────────────┤
│ ▲ FLUX EN DIRECT  (tiroir : fermé · moitié · plein) — onglets Oracle · Marchés · RSS · Flux · OMEGA │
└──────────────────────────────────────────────────────────────────────────────────────────┘
```

Points saillants : le panneau du bas devient un **tiroir qui pousse la grille** (`grid-template-rows`) au lieu de la recouvrir ; ses 5 colonnes deviennent des **onglets** ; chaque onglet central reprend un contenu aujourd'hui dispersé (les « Marchés » regroupent le panneau de gauche, le panneau du bas et la page Économie).

### 5.4 Phasage

| Phase | Contenu | Effet visible | Risque |
|---|---|---|---|
| **0 — fait** | Corrections de la partie 3 | Graphes par thème, marchés, réseau OSoME vivants | — |
| **1 — socle** | Barre de contexte globale ; indicateur de santé des données (endpoint `/api/dashboard/health` : fraîcheur RSS, thèmes, marchés, OSoME) ; tiroir du bas non recouvrant ; polices ≥ 10 px | Une seule barre pilote tout ; plus de coupe en bas | Faible : surtout CSS/JS, un endpoint léger |
| **2 — navigation** | Zone centrale en onglets (Synthèse / Thèmes / Réseaux / Marchés) ; le clic sur une barre de thème filtre aussi le réseau | Page lisible d'un coup d'œil, découverte guidée | Moyen : déplacement de blocs, tests de régression visuelle nécessaires |
| **3 — rails & mobile** | Cartes repliables mémorisées, hauteur libre ; repli en barre d'onglets sous 800 px | Rien ne disparaît sur petit écran | Moyen |
| **4 — dette** | Extraire le JS inline en modules (`static/js/dashboard/…`) ; store de contexte ; client API ; suppression des gabarits morts (`Flask/templates/…`) | Évolutions moins coûteuses | Faible, mais volumineux ; à faire par petits pas, en parallèle des phases 2-3 |

**Critères d'acceptation** (à chaque phase) : aucune zone tronquée à 1280, 1440 et 1920 px (vérifié par captures automatisées, comme celles de `SNAPSHOOTS/audit-dashboard-2026-10/`) ; chaque graphe vide affiche sa raison ; période/thème/sujet agissent sur *tous* les blocs concernés ; poids de page et nombre de requêtes au chargement en baisse.

### 5.5 Décisions à prendre avant de lancer la phase 1

1. **Public principal** : visiteur anonyme (lecture, pédagogie) ou analyste connecté (densité, outils) ? Cela change la densité par défaut.
2. **Densité vs lisibilité** : accepter de passer les polices à ≥ 10 px (moins de blocs visibles d'un coup) ?
3. **Onglets centraux** : la proposition 5.3 te convient-elle, ou préfères-tu garder « Analyse RSS » et « Réseau OSoME » comme aujourd'hui en ajoutant seulement la barre de contexte ?
4. **Page « Marchés »** : fusionner le panneau du dashboard avec la page Économie, ou rester un aperçu qui renvoie vers elle ?
5. **Tests visuels** : accepter de versionner un petit jeu de captures de référence (≈ 1 Mo) pour détecter les régressions ?

---

## 6. Limites de la vérification

- Le **diagnostic de production** vient du site en ligne (API publiques, captures) et du code. Je n'ai pas eu accès à la base, aux logs ni à Celery : la date exacte d'arrivée du trigger RAG se déduit du 23 avril (dernier article classé), pas d'un historique de migrations (le dépôt ne contient qu'un commit initial).
- Les pages ont été rendues **localement** (vrais gabarits, vrais fichiers statiques) avec les données de production en lecture seule ; les endpoints modifiés y sont simulés d'après le code corrigé, validé par ailleurs sur PostgreSQL. Le premier chargement réel sur le serveur reste à constater.
- La tâche Celery n'a pas été exécutée sous Celery ; sa logique de lot (`tag_articles_batch`) l'a été sur PostgreSQL (3 000 articles en 0,25 s).
- Le rendu 3D se fait **dans le navigateur du visiteur** (WebGL), pas sur le serveur : l'absence de carte graphique sur le serveur (8 vCPU, 23 Go de RAM) n'a aucun effet sur lui ; le serveur n'envoie que le JSON du réseau (borné à 400 nœuds sur le dashboard). Ma vérification a été faite en rendu logiciel (SwiftShader) dans mon environnement de test, d'où la réserve : le rendu et la fluidité restent à constater sur un poste de visiteur réel, en particulier sans GPU dédié. La capture `apres_osome.jpg` du premier plan n'était pas représentative (points minuscules) : elle est remplacée par une capture du rendu corrigé, 2560 × 1440 px.
- Les **figures de sentiment** ont été vues dans Chromium sur les données de production (30 jours RSS, 8 jours social) : survol, clavier, tableau, CSV, PNG, fenêtre plein format, états vide et thème, largeur étroite. Pas testées sur Safari/Firefox. La note de méthode existe dans les 5 langues du système (FR, EN, ES, RU, ZH) ; les traductions ES/RU/ZH sont de moi et méritent une relecture par un locuteur.
- La réparation des dates a été jouée sur PostgreSQL 16 et SQLite avec des données de test ; elle n'a pas été exécutée sur la base de production.
