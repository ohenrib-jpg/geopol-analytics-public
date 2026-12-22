# Audit fonctionnel de tout le logiciel (ouvert le 16/12/2026)

Demande de l'auteur (16/12/2026), après les exports du Trade-Bot du même jour (addendum 147 de
`Flask/modules/economic/AUDIT_DONNEES_2026-10-16.md`) : un audit fonctionnel de tout le logiciel.

**Question posée à chaque fonction** : ce que le logiciel promet (page, API, méthodologie), le fait-il ? Sur quelles
données, avec quelle fraîcheur ? Et que montre-t-il quand une source manque ou échoue (règles de `REGLES_DU_PROJET.md`) ?

Ce document grandit par parties. Une partie ne dit « vérifié » que pour ce qui a été essayé ; le reste est marqué
« non vérifié ».

## 1. Méthode

L'audit a deux volets :

1. **Relevé du serveur (commande A15, avant l'arrêt du 21/12/2026).** Lecture seule. Ce qui tourne réellement :
   - tâches programmées sur 48 heures : envois, réussites, échecs, limites de temps, réussites qui annoncent un échec ;
   - fraîcheur de chaque table PostgreSQL, de chaque famille de clés Redis et de chaque base SQLite ;
   - réponse des pages publiques.

   Ce relevé est le seul regard sur le système vivant : après le 21/12, il ne pourra plus être fait.
2. **Lecture du code et essais locaux (hors serveur, après le relevé).** Un domaine à la fois, dans l'ordre des
   fonctions de la méthodologie publique :
   - collecte, analyse, corrélation, synthèse, surveillance, Trade-Bot, rétroaction ;
   - puis l'interface, les comptes et l'administration.

   Pour chaque fonction : sa promesse, son chemin dans le code, ses entrées, ses sorties, son comportement en cas d'échec
   et ses tests.

Outils de l'inventaire (scripts de session, non versionnés), sur le code de `main` à `fb56bf4` (16/12/2026) :
- l'application est construite localement (`create_app`) pour lister les routes réellement enregistrées et le planning
  de Celery ;
- les dépendances de `requirements.txt` absentes en local (`aiohttp`, `websockets`) ont été installées, pour que le
  module SDR s'enregistre comme sur le serveur ;
- pour chaque vue enregistrée, Jinja résout le fichier de gabarit réellement chargé : deux fichiers peuvent porter le
  même nom, et un seul est servi ;
- les appels des pages vers le serveur (`fetch`, `$.ajax`, `url:`, liens) sont comparés aux routes enregistrées, en ne
  gardant que les fichiers réellement servis ;
- les pages sont appelées localement par le client de test de Flask (GET, sans action).

## 2. Inventaire (16/12/2026)

| Élément | Nombre | Remarque |
|---|---|---|
| Routes enregistrées | 1 090 | Dont 939 d'API (chemin contenant `/api`), 240 en écriture (POST, PUT, PATCH, DELETE), 105 pages sans paramètre |
| Entrées du planificateur (Celery beat) | 218 | Toutes pointent vers une tâche enregistrée (239 tâches) |
| Files de ces entrées | — | `data` 168, `slow` 14, `llm` 9, `celery` 7, `tradebot` 5, `stream` 3, sans file précisée 12 |
| Gabarits HTML | 97 | 56 servis par une vue enregistrée, avec ce qu'ils étendent ou incluent ; 41 jamais servis |
| Scripts de `static/js` (hors tests et bibliothèques) | 126 | 62 chargés par un gabarit servi ; 64 jamais chargés |

**Audits déjà faits**, à relire avant de reprendre un domaine :

| Domaine | Document |
|---|---|
| Vérité des données (économie, Trade-Bot, OMEGA…), 147 addenda | `Flask/modules/economic/AUDIT_DONNEES_2026-10-16.md` |
| Carte et sauvegarde | `Flask/modules/cartographie/AUDIT_CARTE_2026-10.md` |
| Rapports d'IA | `Flask/modules/ia/AUDIT_REPORT_GENERATION_2026-10.md` |
| Tableau de bord | `Flask/modules/main/AUDIT_DASHBOARD_2026-10.md` |
| OSoME | `Flask/modules/osome/AUDIT_OSOME_2026-10.md` |
| Satellite | `Flask/modules/satellite/AUDIT_SATELLITE_2026-12.md` |
| Théorie des jeux | `Flask/modules/game_theory/VERIFICATION_AUDIT_2026-12-12.md` |
| Santé des flux RSS | `Flask/modules/rss/SANTE_FLUX_RSS_2026-10.md` |

## 3. Premiers constats (vérifiés en local le 16/12/2026)

### F1. Deux pages répondent par une erreur : leur gabarit n'existe pas

| Page | Vue | Gabarit demandé | Réponse locale |
|---|---|---|---|
| `/economic/strategic-metals/<metal>` | `economic_pages.metal_detail` | `economic/metal_detail.html` | 500, « Erreur: economic/metal_detail.html » |
| `/sdr/global/stats` | `sdr_dashboard_page.global_stats_page` | `sdr_global_stats.html` | exception `TemplateNotFound` |

Aucune page servie n'y mène par un lien : on n'y arrive qu'en tapant l'adresse. A15 vérifie leur réponse sur le
serveur.

### F2. Douze appels partent de fichiers servis vers des routes qui n'existent pas

| Appel | Depuis | Constat |
|---|---|---|
| `/api/email/status`, `/api/email/configure`, `/api/email/test` | `static/js/settings.js` (chargé par `base.html`) | Les routes existantes sont `/api/settings/email/status` et `/api/settings/test-email` : chemin erroné ; aucune route de configuration |
| `/api/learning/collect-feedback` | `static/js/continuous-learning.js` (`base.html`) | Déclarée seulement dans `Flask/routes_learning_integrated.py`, que rien n'enregistre ; la route enregistrée est `/api/learning/feedback` |
| `/api/spectrum/sources`, `/test`, `/monitor/start`, `/monitor/status`, `/monitor/stop/<id>` | `static/js/app.js` (`base.html`) | Déclarées nulle part |
| `/security-governance/api/circuit-breakers/reset` et `/reset-all` | `templates/circuit_breaker_dashboard.html`, servi à `/security-governance/circuit-breakers` | Déclarées nulle part : les boutons de remise à zéro échouent |
| Lien `/signals` (« TOUT → ») | `templates/dashboard_analyses.html` | Aucune page `/signals` : le lien mène à une erreur 404 |

À qualifier dans la partie « interface » : ces appels partent-ils au chargement d'une page, ou seulement sur une action
de l'utilisateur ? L'élément de page qui les déclenche existe-t-il dans une page servie ? Pour les panneaux du spectre,
des courriels et du retour d'apprentissage, l'appel ne part que d'une fonction d'action ; ce que l'utilisateur en voit
n'est pas vérifié.

### F3. Du code mort

- **Routes déclarées hors de l'application.** Quatre vues rendent un gabarit absent, mais elles ne sont pas
  enregistrées :
  - `demographic_analysis.html` et `demographic_sources.html` (`Flask/demographic/routes/pages.py`) ;
  - `economic_dashboard_unified.html` (`Flask/routes_indicators.py`) ;
  - `monitoring/dashboard.html` (`Flask/fluxStrategiques/optimized/monitoring/dashboard.py`).

  De même, `Flask/economic_indicators_routes.py` (sanctions) et `Flask/routes_learning_integrated.py` ne sont pas
  enregistrés.
- **Fichiers jamais servis** : 41 gabarits et 64 scripts. Ils ne font pas défaut à l'utilisateur, mais ils trompent la
  lecture du code : un même nom de gabarit existe parfois deux fois. Par exemple, `Flask/templates/security_governance.html`
  appelle des routes sans préfixe, alors que la page servie est `templates/security_governance.html`.

### F4. Autres observations

- `/flux-strategiques/metrics` (métriques Prometheus) répond 500, sans exception visible, en local. A15 le vérifie sur le
  serveur.
- La construction de l'application fait des appels réseau sortants :
  - essai de connexion à Open-Meteo ;
  - téléchargement des données HDX de Syrie.

  Un démarrage dépend donc du réseau, et chaque processus qui construit l'application les refait. Le coût n'est pas
  mesuré.

## 4. Plan

| Étape | Contenu | Quand |
|---|---|---|
| A15 | Relevé du serveur (commande dans `ETAT_AVANCEMENT.md`, § 6) | Avant le 21/12 |
| B1 | Lecture du relevé (§ 5) ; A16 pour la mémoire et Redis | Fait le 17/12 ; A16 avant le 21/12 |
| B2 à B8 | Un domaine par étape : collecte (RSS, réseaux sociaux, API), analyse (thèmes, sentiment, entités, lieux), corrélation (OMEGA, Oracle, signaux faibles), synthèse (rapports, éditorial), surveillance (alertes, sécurité, satellite, SDR), Trade-Bot (avec le moteur unique), rétroaction (apprentissage, calibration) | Après l'arrêt, hors serveur |
| B9 | Interface, comptes, administration ; qualification de F2 ; décision sur le code mort | Après l'arrêt |

**Références à relever avant l'arrêt (demande de l'auteur du 17/12/2026).**
- Les données sont dans la sauvegarde hors serveur. Le comportement du système, lui, disparaîtra avec la machine. Ce
  qui pourra être relevé d'ici le 21/12 servira de dernière référence pour la suite, menée à l'aveugle.
- Les relevés, du plus éphémère au plus durable :

| Relevé | Contenu | État |
|---|---|---|
| A18 | Journal : avertissements et erreurs des services du site sur 30 jours, masqués ; synthèse par service et par type de message | Reçu le 17/12 (passage de 01:38 UTC) ; lu au § 7 |
| A17 | Effet des lots 1 et 2 (collecte RSS, INSEE, file RAG, pages) | Reçu le 20/12 (passage de 02:57 UTC), avec le journal de la collecte sur 24 h ; lu au § 7, B2.11. Contrôle INSEE à refaire après 19:05 |
| A19 | Santé de chaque flux RSS (liste complète, adresses masquées) ; articles par jour sur 60 jours avec la couverture du sentiment et des thèmes ; articles par pays d'édition et par semaine ; messages sociaux par jour et par type de source. Pas de langue (valeur par défaut du schéma, règle 9) ; pas de santé par compte social (aucune table ne la tient) | Reçu le 17/12 (passage de 23:23 UTC) ; lu au § 8 |
| A21 | Tailles : tables et index PostgreSQL (index jamais lus, lignes mortes), bases SQLite, préfixes Redis, dossiers du disque ; origine du sentiment des articles par modèle d'analyse, et des messages sociaux (§ 8) | Prêt le 18/12 |
| A20 | Workers : durée de chaque création de l'application, tâche qui la porte, processus du pool tués au démarrage (rafales, profil horaire), limites dures par tâche, swap (historique `sar` s'il existe) ; définition des unités | Premier passage reçu le 17/12 (23:25 UTC, 7 minutes après le déploiement du lot 3) ; lu au § 7, B2.7. Second passage le 19/12 l'après-midi : la journée du 18/12 (lignes « 12-18 » par jour) sera entière sous le lot 3 |
| A22 | Mémoire de chaque worker lue dans son groupe de contrôle : freinages à MemoryHigh, contacts avec MemoryMax, arrêts du noyau, temps bloqué sur la mémoire (PSI) (§ 7, B2.7) | Reçu le 17/12 (23:54 UTC, 36 min après le déploiement du lot 3) ; lu au § 7, B2.8. À relancer l'après-midi, au moment d'A23, pour une moyenne depuis le redémarrage de 04:00 |
| A23 | Échantillons pendant 10 minutes : mémoire et freinage de chaque worker, mémoire de chaque processus et tâche qu'il exécute (§ 7, B2.8) | Reçu le 18/12 (20:45 UTC) ; lu au § 7, B2.9 |
| C1 | `geopol-worker` avec un seul processus enfant (fichier de réglage systemd à part, aperçu par défaut, réversible) (§ 7, B2.9) | Appliqué le 19/12 à 00:40:47 (heure de Paris) ; un processus enfant vérifié ; daté dans l'audit des données |
| A24 | Archiviste : bases, coût d'une recherche plein texte réelle, erreurs de recherche d'OMEGA face aux limites souples, passages du pré-calcul, âge du cache `archiviste:tq:*` (§ 9) | Reçu le 20/12 (passage de 03:54 UTC) ; lu au § 9 |
| E1 | Dernier export du Trade-Bot | Fait le 20/12 à 03:58 UTC (`revue_tradebot_20261220-035808.tar`, 45,1 Mo, empreinte vérifiée) ; déposé sur la branche de données (`export_20261220/`) |

Chaque défaut se corrige dans sa propre PR, avec un test qui échoue d'abord sur l'ancien code (`REGLES_DU_PROJET.md`). Une
correction qui change les entrées des moteurs du Trade-Bot se date dans l'audit des données.

## 5. Relevé du serveur A15 (16/12/2026, 23:16 UTC) : lecture B1

- **Code déployé** : `f76b16c` (`main` avec les #263 et #264).
- **Rapport** : 1 308 lignes, transmis par l'auteur le 17/12. Les cinq parties sont allées au bout.
- **Bilan** :
  - 218 entrées du planificateur : 148 réussies, 40 avec réussites et échecs, 10 réussies mais annonçant un échec,
    2 jamais réussies, 18 hebdomadaires ou plus rares non tombées dans les 48 h ;
  - 24 processus de worker perdus (`WorkerLostError`) en 48 h ;
  - PostgreSQL : 39 tables à jour, 39 figées depuis plus de 72 h, 38 vides, 3 sans date ;
  - Redis : 22 308 clés, 88 Mo, politique `allkeys-lru` ;
  - pages : 73 en 200, 3 en 500, les autres refusées comme prévu (401, 403, 404 des pages réservées, redirections).

### B1.1 La collecte RSS n'achève jamais un passage

`fetch-rss` (`fetch_rss_auto`, toutes les 2 heures) : 24 passages en 48 h, **24 arrêtés par la limite dure de
1 800 s**, aucune réussite. Des articles entrent pourtant : le plus récent date du passage en cours. Chaque passage
travaille donc jusqu'à être tué. Les flux traités en fin de passage risquent de n'être jamais lus. C'est la première
fonction du logiciel : tout le reste en dépend. À mesurer en B2 : date de la dernière lecture réussie de chaque flux
(`rss_feed_health`) et ordre de traitement.

### B1.2 Des tâches lourdes tuées par leurs limites, des workers perdus

| Tâche | Rythme | En 48 h |
|---|---|---|
| `homepage-snapshot` | toutes les 3 min | 960 envois, 30 arrêtés à 600 s ; médiane 36 s, max 620 s |
| `omega-sweep` | toutes les 15 min | 29 arrêtés à 1 200 s sur 192 ; médiane 174 s |
| `check-alerts` | toutes les 30 min | 28 arrêtés à 300 s sur 96 ; la base compte un seul compte et aucune alerte personnelle (`user_alerts` vide) |
| `map-weather-stations` | toutes les 30 min | 18 arrêtés à 1 200 s |
| `map-earthquakes` | toutes les 30 min | 16 arrêtés à 600 s ; médiane 2,3 s |
| `sec-local-conflicts` | toutes les 30 min | 15 arrêtés à 1 500 s ; max 1 401 s |
| `fft-spectrum-scan` | toutes les 10 min | 12 arrêtés à 660 s |
| `compute-game-theory-ormuz` | 4 fois par jour | 5 arrêtés sur 8 |
| `investo-precompute-insight` | 4 fois par jour | 5 arrêtés sur 8 |
| `map-wind-grid` | toutes les 6 h | 6 arrêtés sur 8 |
| `update-eurostat` | 1 fois par jour | 2 arrêtés sur 2 (360 s) |

Des tâches dont la médiane tient en quelques secondes atteignent leur limite (tremblements de terre : médiane 2,3 s,
16 arrêts à 600 s). Ce n'est pas le calcul qui est long : c'est la machine qui s'arrête. Le constat rejoint celui de
l'addendum 145 (§ 7 et § 15) : mémoire et swap saturés. A16 mesure la mémoire par service.

**Correction d'après A16 et A18 (17/12).** Le journal du noyau ne montre aucun arrêt pour manque de mémoire sur 7 jours
(A16). J'en avais conclu à tort que les 24 workers perdus (`WorkerLostError`) étaient ceux que Celery tue à la limite
dure. Le journal (A18, § 7) dit autre chose : chaque `WorkerLostError` porte « signal 15 (SIGTERM) » et tombe entre
04:00:00 et 04:00:01, à l'heure du redémarrage quotidien des workers (`geopol-workers-restart.timer`). Ce sont les
tâches en cours que ce redémarrage interrompt. Les arrêts à la limite dure sont d'une autre nature (`TimeLimitExceeded`).
Le blocage par manque de mémoire reste l'hypothèse la plus probable pour ces arrêts : 2,4 Go disponibles sur 24, 6,9 Go
de swap occupés, et l'activité du swap mesurée par A10 le 12/12. Ni A16 ni A18 ne le prouvent.

### B1.3 Des réussites qui annoncent un échec

La tâche réussit pour Celery, mais son retour dit l'échec. La règle 4 est tenue dans le retour, mais personne ne le lit.

| Tâche | Retour |
|---|---|
| `update-insee` (2 sur 2) | `EurostatHybridConnector.__init__() missing 2 required positional arguments` : **défaut de code**, la tâche ne peut pas réussir |
| `env-ocean-fetch` (94 sur 94) | 1 945 bouées listées, 0 fiche lue sur 17, « format des mesures à vérifier » |
| `env-snow-fetch` (8 sur 8), `env-airquality-fetch` (31 sur 48) | `empty` |
| `sec-sanctions` (12 sur 12) | « 1 (of 5) futures unfinished » |
| `opensky-snapshot` (88 sur 288) | `rate_limited` |
| `compute-sector-rotation` (1 sur 2) | rendements manquants : XLK, XLP, XLV |
| `map-wind-grid` | « Failed to load or parse browsers.json » |

### B1.4 PostgreSQL

- **`rag_reindex_queue` : 8 084 731 lignes**, soit 4,5 fois le nombre d'articles (1 793 627), et la file reçoit
  encore. Rien ne semble la vider. À établir en B2 : son consommateur, et ce qu'elle coûte en place et en sauvegarde
  (dump de 5,6 Go le 14/12).
- **Cause de `rag_reindex_queue`, établie dans le code le 17/12.**
  - Au démarrage, `Flask/database_pg.py` crée la fonction `fn_rag_enqueue` et six déclencheurs PostgreSQL (`rag_trg_*`).
    Ils ajoutent une ligne à la file à chaque insertion **et à chaque mise à jour** d'un article, d'un message social
    ou d'une donnée démographique. Chaque analyse qui met un article à jour en ajoute donc une de plus.
  - Depuis la migration vers PostgreSQL, rien ne lit cette table :
    - la réindexation est pilotée par Celery (`rag-reindex-incremental`, 24 réussites sur 24 dans A15), qui ne la lit
      pas ;
    - la file `RagQueue` (`Flask/rag_queue.py`) lit sa propre table dans `rss_analyzer.db`, qui est vide.
  - Ces écritures ne servent à rien. Elles coûtent un index tenu à jour, du journal de transactions et du volume de
    sauvegarde.
  - Ces déclencheurs ont déjà causé un défaut : `lastval()` renvoyait l'identifiant de la file au lieu de celui de
    l'article. Il est corrigé, voir le commentaire de `_last_insert_id`.
- **38 tables vides.** Ce sont des schémas morts ou des fonctions non branchées, à qualifier domaine par domaine :
  - les 7 tables `sdr_*`, alors que le SDR écrit dans `sdr.db` ;
  - `learning_feedback`, en accord avec F2 ;
  - les tables d'entités (`article_entities`, `entity_relations`, `geopolitical_entities`) ;
  - celles des thèmes (`themes`, `theme_*`) ;
  - `economic_indicators`.
- **Dates sans fuseau.** Plusieurs tables enregistrent l'heure locale sans fuseau (`articles`, `theme_analyses`,
  `rag_reindex_queue`…) : lues comme UTC, elles paraissent avoir une heure d'avance. Tout calcul d'âge doit le savoir.

### B1.5 Redis peut effacer n'importe quelle clé

La politique `allkeys-lru` permet à Redis, s'il atteint sa limite de mémoire, d'effacer n'importe quelle clé, y
compris celles qui n'expirent jamais. Sont concernés :
- l'état des livres (`tradebot:portfolio:*`, courbes de valeur) ;
- l'historique des décisions ;
- les liaisons de files de Celery (`_kombu.binding.*`) : leur perte égare des tâches.

Le risque était signalé dans l'audit de la carte (partie 27). A16 (17/12) relève la limite :
- `maxmemory` vaut 1 Go, et Redis en occupe 80 Mo (169 Mo au plus haut) ;
- aucune clé n'a été effacée (`evicted_keys` 0).

Le risque reste théorique avec une marge de 12 : à garder en tête si l'usage grandit, sans urgence.

### B1.6 SQLite

- `sdr.db` pèse 248 Mo : `sdr_fft_activity` compte 2,34 millions de lignes, `sdr_channel_calibration` 2,25 millions.
  La rétention est à vérifier.
- `redis_tier2.db` compte 3,28 millions d'entrées.
- Deux `archiviste_v4.db` : celle de `Flask/instance` est vide.

### B1.7 Pages

- F1 est confirmé sur le serveur : `/economic/strategic-metals/lithium` et `/sdr/global/stats` répondent 500.
- `/flux-strategiques/metrics` répond aussi 500. Cause établie le 17/12 : la vue appelle `get_prometheus_text()`, une méthode qu'`APIMetricsCollector` n'a pas. L'erreur est attrapée et la vue renvoie 500 ; rien ne tourne en boucle. Les deux autres pages en erreur viennent de gabarits absents.
- Toutes les autres pages publiques répondent.

### B1.8 Mémoire par service (A16, 17/12/2026)

La machine a 24 031 Mo de mémoire : 21 662 Mo sont occupés et 2 369 Mo disponibles. Le swap est occupé à 6 858 Mo sur
9 215.

| Service | Processus | RSS (Mo) | Swap (Mo) | Rôle |
|---|---|---|---|---|
| `geopol-slow-worker` | 2 | 6 108 | 529 | File `slow` : un seul processus de 6 049 Mo. C'est le RAG : index FAISS en mémoire, réindexation |
| `geopol-bge-embed` | 2 | 4 066 | 924 | Service d'embeddings BGE-M3 (`127.0.0.1:5099`). Le RAG l'appelle, sans copie locale du modèle (`rag_indexer.RagEmbedder`) |
| `geopol-data-worker` | 3 | 3 766 | 0 | File `data` (collecte, calculs, entités) |
| `geopol` (site, gunicorn) | 3 | 2 512 | **6 598** | Les processus du site : presque tout leur contenu est passé dans le swap |
| `geopol-llm-worker` | 2 | 2 397 | 247 | File `llm` |
| `geopol-tradebot-worker` | 3 | 2 061 | 0 | Les trois livres du Trade-Bot |
| `geopol-worker` | 4 | 1 999 | 564 | File `celery` |
| `llama-assistant` (modèle local) | 1 | 5 | 334 | Au repos : n'occupe pas la mémoire à ce moment |
| PostgreSQL, Redis, nginx, Grafana, Prometheus… | — | < 900 au total | — | |

**Lecture.**
- Le RAG occupe à lui seul environ 10 Go : les index du `slow-worker` et le service d'embeddings.
- Les processus du site occupent 9 Go en comptant le swap.
- Le Trade-Bot pèse 2 Go : arrêter les livres v1 et v2 en libérera une partie, sans changer l'ordre de grandeur.
- Limite de la mesure : la RSS compte deux fois les pages partagées entre un processus et ceux qu'il a créés. Les
  totaux par service sont des bornes hautes. La mémoire proportionnelle (PSS) donnerait le partage exact.

## 6. Corrections

### Lot 1 (17/12/2026) : défauts francs

Décision de l'auteur du 17/12 : lots 1 et 2 avant l'arrêt du 21/12. Chaque test échoue d'abord sur l'ancien code.

| Constat | Correction | Tests |
|---|---|---|
| B1.4 : `rag_reindex_queue`, 8,08 millions de lignes que rien ne lit | `Flask/database_pg.py` ne crée plus la table, son index, la fonction `fn_rag_enqueue` ni les six déclencheurs. Au démarrage, `_drop_rag_queue()` supprime ce qui reste, dans une transaction à part, avec une attente de verrou bornée à 5 s ; en cas d'échec, le démarrage continue et le suivant réessaie | `core/tests/test_rag_queue_removed.py` (4, base PostgreSQL réelle) ; `test_database_pg_lastrowid.py` reproduit désormais lui-même un déclencheur d'insertion, et attrape toujours l'ancien défaut de `lastval()` (vérifié en le réintroduisant) |
| B1.3 : `update-insee` en échec à chaque passage | La tâche utilise le connecteur Eurostat de l'application (`get_all_indicators`), comme `update_eurostat_data`. Elle compte les indicateurs obtenus ; aucun indicateur obtenu est un échec. Le wrapper `INSEEScraper` reçoit son connecteur ou le lit dans l'application, et échoue explicitement hors d'elle. `change_percent` absent reste `None` (il valait 0) | `economic/tests/test_insee_update.py` (6) |
| F1 et B1.7 : trois pages en 500 | Fiche d'un métal et statistiques des WebSDR : page « non disponible » (404), avec un lien vers la page qui existe (`templates/page_unavailable.html`). Métriques Prometheus : 501, avec un message qui renvoie vers les mesures en JSON. La documentation Prometheus du module est corrigée | `core/tests/test_unavailable_pages.py` (3) |
| F2 : appels vers des routes absentes | Réglages des courriels : les routes réelles, avec leurs formats (`/api/settings/email/status`, `/api/settings`, `/api/settings/test-email`). Retour d'apprentissage : `/api/learning/feedback` et ses noms de champs. Lien « TOUT → » des écarts statistiques : `/security-governance#signaux`. Remise à zéro des disjoncteurs : « non disponible », avec la raison (chaque processus a ses propres disjoncteurs) | `core/tests/test_front_routes.py` (4) |
| Constaté en corrigeant F2 | `GET /api/settings` rendait à tout visiteur l'adresse d'envoi, le serveur SMTP et les destinataires, seul le mot de passe étant masqué. Ces détails sont maintenant réservés au super-administrateur ; les autres ne reçoivent que `enabled` | `core/tests/test_settings_access.py` : un test ajouté ; le premier test est adapté, car la clé masquée n'existe plus pour ces visiteurs. Son but est inchangé : le mot de passe n'apparaît pour personne |

**Laissé tel quel.**
- Le panneau du spectre de `static/js/app.js` ne démarre que sur une adresse contenant `/weak-indicators`, qui redirige
  ailleurs : son code ne s'exécute sur aucune page servie. C'est du code mort (F3), sans effet visible.
- Le retour d'apprentissage passe une confiance de 0,5 par défaut, côté page et côté serveur
  (`data.get('confidence', 0.5)`). Elle entre dans le moteur d'apprentissage : c'est un repli chiffré (règle 3), à
  traiter dans le domaine « rétroaction » (B8).

### Lot 2 (17/12/2026) : la collecte RSS va au bout

**Constat (B1.1).** Tous les flux dus étaient d'abord téléchargés (8 en parallèle, 25 s au plus chacun), puis traités
dans le même ordre à chaque passage. Le passage était tué à 1 800 s, 24 fois sur 24 en 48 h. Son bilan n'était jamais
écrit, et les flux de la fin de la liste risquaient de n'être jamais lus.

**Correction** (`Flask/rss_manager.py`, `RSSManager.update_feeds` ; `Flask/tasks/scheduled_tasks.py`, `fetch_rss_auto`) :
- **Paquets.** Les flux sont traités par paquets de 64 : téléchargement, traitement des articles, état de santé
  consigné, puis paquet suivant. Une coupure ne perd que le paquet en cours.
- **Ordre.** Les flux interrogés le moins récemment passent d'abord, ceux qui ne l'ont jamais été en tête. D'un
  passage à l'autre, chaque flux a son tour.
- **Budget.** La tâche donne un budget de 1 100 s (`RSS_PASS_BUDGET_S`). Aucun paquet ne commence au-delà. Un dernier
  paquet tient sous la limite souple de 1 500 s : 64 flux à 25 s au plus, 8 en parallèle, soit 200 s de
  téléchargement.
- **Compte rendu.** Le passage rend les flux dus, traités et reportés, et dit s'il est complet (`complete`). Le
  journal donne, par paquet, la durée du téléchargement et celle du traitement : on saura enfin où passe le temps.

**Tests** (`rss/tests/test_rss_health.py`) : 5 ajoutés, qui échouent tous sur l'ancien code ; ordre, budget, report au
passage suivant, absence de budget, budget donné par la tâche. Le test du passage forcé compare désormais l'ensemble
des flux interrogés, et non leur ordre, qui suit l'ancienneté. Son but est inchangé : un passage forcé interroge tout.

**Non vérifié.** Le temps réel par paquet sur le serveur, et donc la part des flux traités par passage. A17 le
relève : lignes « réussi … dus, traités, reportés » de la collecte dans le journal. Si les reports restent nombreux, il
faudra savoir lequel, du téléchargement ou du traitement des articles, prend le temps ; le journal par paquet le dira.

### Lot 3 (17/12/2026) : défauts du journal sans effet sur les moteurs

Décision de l'auteur du 17/12 : A20 et le lot 3 avant l'arrêt. Le lot ne touche aucune entrée d'OMEGA ni du
Trade-Bot. Chaque test échoue d'abord sur l'ancien code.

| Constat (§ 7) | Correction | Tests |
|---|---|---|
| B2.1 : environ 640 processus du pool de `geopol-worker` tués par jour, faute de s'être déclarés prêts en 4 s | `Flask/celery_app.py` : `worker_proc_alive_timeout=30`. Un processus lent a le temps de démarrer ; un processus bloqué est tué quand même | `core/tests/test_celery_pool_timeout.py` (1). Il garde le réglage sans en prouver l'effet ; l'effet se compte dans le journal, avec A20 avant et après le déploiement |
| B2.4 : la page de comparaison de l'Archiviste rend un JSON « en développement » | Les deux copies de `archiviste_compare.html` nomment la route d'accueil avec son blueprint parent (`archiviste_v4.archiviste_v4_frontend.index`) | `core/tests/test_archiviste_compare_page.py` (1) : les vraies routes, enregistrées comme dans l'application |
| B2.4 : 369 « [SKIP] RAG Indexer v2 » alors que l'indexeur est installé | `Flask/modules/ia/__init__.py` : la ligne de journal lit `_backend` de l'encodeur et dit si le service BGE-M3 répond | `core/tests/test_ia_rag_indexer_log.py` (2) : `init_ia` réel, avec un module `rag_indexer` doublé |
| B2.4 : 89 759 « Nouvel article (ID: None) » | `Flask/rss_manager.py` (`save_article`) : quand l'insertion n'insère rien (lien enregistré entre-temps par un autre passage), le journal le dit et la fonction rend `None`, comme avant | `rss/tests/test_save_article_race.py` (2) : la course est simulée par un curseur qui cache le lien à la vérification. Vérifié aussi sur une base PostgreSQL réelle : un doublon donne `rowcount` 0 et `lastrowid` vide, d'où le « None » du serveur |
| B2.4 : 9 218 « utilisation estimations par défaut » | `fluxStrategiques/indicators/trade_dependency.py` : le message dit « Eurostat sans donnée … dépendance non mesurée », ce que fait le code | `fluxStrategiques/tests/test_trade_dependency_absent_log.py` (1) |

**Laissé tel quel.**
- La redirection de `/archiviste-v4` sans barre finale (`index_no_slash`) nomme la même route avec le nom court. Elle
  n'est jamais atteinte : sa règle et celle de l'accueil donnent la même adresse, et Werkzeug sert l'accueil. C'est du
  code mort, essayé et laissé.
- Les défauts de B2.4 qui changent des entrées d'OMEGA ou du Trade-Bot attendent le redémarrage. Les corriger
  maintenant changerait leurs entrées dans les deux derniers jours avant l'export final.
- **Avant de corriger les séries de presse d'OMEGA.** Faute d'analyseur, ou quand RoBERTa échoue,
  `RSSManager.analyze_article_sentiment` rend `neutral`, score 0,0, modèle `deferred`. L'article est enregistré avec
  ces valeurs, et `roberta_score` reçoit 0,0. C'est le cas dans `geopol-worker` : « RSSManager initialise avec
  analyseur: Aucun », 1 168 fois. La série `media_sentiment` lit `COALESCE(roberta_score, sentiment_score)`. Une fois sa
  requête réparée, elle compterait ces zéros comme des mesures (règles 1 et 3). Il faut d'abord exclure
  `analysis_model = 'deferred'`, ou écrire `NULL`.

### Lot 4 (18/12/2026) : alléger le planificateur sans toucher les moteurs

Constat : B2.7 et B2.8. Décision de l'auteur du 18/12 : régler le planificateur pour éviter les tâches tuées. Les tâches ci-dessous
tournent dans `geopol-worker`, et leurs clés Redis ne sont lues que par les pages, d'après une recherche dans le code :
aucun lecteur dans OMEGA ni dans le Trade-Bot. `omega-sweep` n'est pas touché.

| Entrée | Rythme | Proposé | Arrêts à la limite dure (7 j, A20) | Qui lit le résultat |
|---|---|---|---|---|
| `homepage-snapshot` | toutes les 3 min (480 par jour) | toutes les 10 min | 70 | la page d'accueil |
| `check-alerts` | toutes les 30 min | toutes les heures | 80 | alertes des comptes (aucune alerte personnelle au relevé A15) |
| `map-weather-stations` | 2 fois par heure | 1 fois par heure | 75 | la carte |
| `map-earthquakes` | toutes les 30 min | toutes les heures | 66 | la carte |
| `map-safecast` | toutes les heures | toutes les 2 heures | 28 | la carte |

- **Effet attendu.** Environ 420 passages de moins par jour dans `geopol-worker`, donc moins d'arrêts, moins de
  processus remplacés et moins de créations de l'application sous freinage.
- **Défaut trouvé en préparant le lot : les caches expiraient au premier passage tué.** Leur durée de vie égalait à peu
  près l'intervalle du planificateur. Il suffisait d'un seul passage manqué ou tué pour que :
  - la carte se vide (séismes : 30 min de vie pour un passage toutes les 30 min, et 66 passages tués en 7 jours,
    A20) ;
  - la page d'accueil réponde « snapshot_not_ready » (503) ;
  - les stations météo soient appelées en direct depuis le site, dont les processus sont déjà dans le swap.

  Les durées de vie valent désormais deux intervalles plus 10 minutes. Les données gardent leur date (`ts`,
  `timestamp`, `captured_at` de chaque mesure).
- **Mise en œuvre.**
  - Rythmes : `Flask/celery_app.py`. Durées de vie : `Flask/tasks/scheduled_tasks.py` (`MAP_EARTHQUAKES_TTL`,
    `MAP_WEATHER_STATIONS_TTL`, `MAP_SAFECAST_TTL`) et `Flask/tasks/snapshot_tasks.py` (`HOMEPAGE_SNAPSHOT_TTL`).
  - `expires` suit chaque nouvel intervalle.
- **Tests** (`core/tests/test_beat_lot4.py`, 11) :
  - les rythmes, les durées de vie face à un passage manqué, `expires`, et OMEGA inchangé (toutes les 15 min) ;
  - avec l'ancien planificateur, 6 échouent ; avec les anciennes durées de vie, le fichier ne se charge pas (constantes
    absentes), et les quatre anciennes valeurs violent la règle (calcul dans la PR) ;
  - ils gardent la configuration sans prouver son effet : A20 et A22 le mesurent après le déploiement.
- **Ce que le lot ne règle pas.** La cause est le manque de mémoire de la machine (B2.8). `geopol-data-worker`, le
  plus freiné, attend A23 : il faut savoir ce qui y tient la mémoire avant de toucher ses tâches.
- **Pour la remise en service, à l'aveugle.**
  - Un budget de mémoire dont les plafonds tiennent dans la mémoire physique ; le RAG (environ 10 Go avec le
    service d'embeddings) est à repenser.
  - L'application créée une fois dans le processus parent de chaque worker, avant la création des processus enfants,
    qui en héritent. Il faut alors rouvrir les connexions (base, Redis) après la création de chaque enfant.
  - Un recyclage des processus sur leur mémoire (`worker_max_memory_per_child`) plutôt que sur un nombre de tâches.
  - L'arrêt des livres v1 et v2 du Trade-Bot, prévu au moteur unique.

### Lot 5 (19 et 20/12/2026) : défauts sans effet sur les méthodes des moteurs

Décision de l'auteur du 18/12, sur une branche à part (`dev/zen-gates-lot5`). Chaque test échoue d'abord sur
l'ancien code.

| Constat | Correction | Tests |
|---|---|---|
| A18 : « Erreur WorldBank pour France: 0 », 638 fois | `/api/economic/indicators/france` lisait comme une liste le dictionnaire `{'data': [...]}` du connecteur (`KeyError: 0` à chaque appel), puis **publiait des valeurs inventées** (croissance 1,0, chômage 7,5, inflation 2,5, taux 4,0) avec `success: True`. Elle publie la valeur la plus récente non nulle de chaque série avec son année ; un indicateur absent reste absent ; rien de mesuré est un échec (502) | `economic/tests/test_france_indicators_route.py` (2) |
| Lu en préparant le lot 4 | `/api/earthquakes/data` publiait l'heure courante comme date d'un instantané qui n'en portait pas. Avec un cache vide, elle répondait `success: True`, une liste vide et un compte de 0, ce qui se lit « aucun séisme ». La date reste celle de l'instantané, ou absente ; un cache vide répond 503 avec un compte absent | `core/tests/test_earthquakes_data_route.py` (2) |
| A18 : 602 129 avertissements dans `geopol-data-worker`, presque tous des `print()` d'information | Celery range les `print()` des tâches au niveau INFO (`worker_redirect_stdouts_level`). Les messages qui annoncent [ERROR] ou [WARN] gardent ce mot dans leur texte | `core/tests/test_celery_stdout_level.py` (1, garde le réglage) |
| A18 : 40 000 « [CACHE] HIT (stale) » en avertissement dans le site | Niveau INFO : la donnée rendue porte déjà `is_fresh: False` et sa date | `economic/tests/test_cache_stale_log_level.py` (1) |
| B2.8, B2.9 : `geopol-data-worker` passe de 3,2 Go à froid à 4,6 Go et 68 % du temps bloqué en 36 minutes | Un enfant du profil `data` est remplacé après sa tâche au-delà de 2 000 000 Ko de pic de mémoire résidente (`worker_max_memory_per_child`) : deux enfants et le parent tiennent sous le plafond de 4 Go. Les autres profils ne sont pas touchés | `core/tests/test_celery_memory_per_child.py` (6 ; garde le réglage, profil par profil) |
| B2.11 : la collecte RSS reste tuée 10 fois sur 12 malgré le lot 2 ; un seul paquet traité en 1 534 à 1 674 s ; la limite souple avalée article par article | `RSSManager.update_feeds` : une échéance (`RSS_PASS_DEADLINE_S` = 1 440 s, 60 s avant la limite souple) est contrôlée avant chaque flux et chaque article, même au milieu d'un paquet. Le flux interrompu n'est pas consigné : il repasse en tête, ses articles déjà enregistrés sont reconnus comme doublons. `SoftTimeLimitExceeded` traverse l'analyse de sentiment, `save_article` (transaction annulée) et `process_article`, et arrête le passage proprement. Le résultat dit pourquoi le passage s'est arrêté (`stopped`) | `rss/tests/test_rss_health.py` : 4 ajoutés, et le test de la tâche vérifie l'échéance passée et sa place sous la limite souple ; les 5 échouent sur l'ancien code |

**Laissé tel quel.**
- **`[TQ:HELPER] Fallback failed … Working outside of application context`** (267 fois dans `geopol-llm-worker`).
  L'Investo-mètre, les rapports et l'Oracle ne reçoivent pas le contexte temporel de l'Archiviste quand son cache est
  vide. Les clés `archiviste:tq:*` ont jusqu'à 100 jours ; leur calcul (`precompute_archiviste_contexts`) atteint sa
  limite souple 122 fois en 30 jours. Le réparer changerait ce que reçoivent l'Oracle et l'Investo-mètre, lus par les
  moteurs : la correction attend le redémarrage.
- **« [ARCHIVISTE] Erreur recherche documents: user-defined function raised exception »** (130 fois). La fonction
  SQLite en cause (`geopol_fold`) a été essayée sur du texte, `None`, des octets, des entiers et des réels : aucune
  erreur. La cause probable est une limite souple de Celery qui interrompt la recherche pendant l'appel de la
  fonction ; elle n'est pas établie, et rien n'est corrigé à l'aveugle.
- **Tâches courtes tuées dans `geopol-data-worker`** (instantané des conflits, médiane 3 s, 23 fois en 7 jours ;
  balayage SDR, 19 s, 57 fois). Leurs appels réseau passent par d'autres modules ; les instrumenter est à faire après
  le redémarrage.
- **À vérifier au déploiement** : si la commande de lancement de `geopol-data-worker` porte déjà
  `--max-memory-per-child`, elle l'emporte sur le réglage du lot 5
  (`systemctl show geopol-data-worker -p ExecStart --value | grep -o 'max-memory[^ ]*'`).
- **À dater dans l'audit des données au déploiement.** Le recyclage du profil `data` ne change aucune méthode, mais
  il touche le service qui calcule plusieurs entrées des moteurs (risques des matériaux, cours) : elles pourraient
  aboutir plus souvent.

### Lot 6 (20/12/2026) : l'Archiviste (§ 9)

Décision de l'auteur du 20/12, après A24 : corriger l'Archiviste, même si les entrées du Trade-Bot changent. Le lot
change les entrées d'OMEGA (classes des sections, sur lesquelles il filtre ses précédents), de l'Investo-mètre et de
l'Oracle (contexte temporel) : il se date au déploiement dans le tableau des bascules et touche les deux moteurs de la
même façon. Chaque test échoue d'abord sur l'ancien code.

| Constat | Correction | Tests |
|---|---|---|
| R3 : la reclassification n'aboutit jamais (`user_version` 0, A24) | `reclassify_sections` traite des lots de 500 sections, dans l'ordre des identifiants. Chaque lot est validé avec la position atteinte (table `archiviste_meta`), et un appel suivant reprend après elle ; la version n'est écrite qu'à la dernière section. Avec un budget, aucun lot ne commence une fois le temps écoulé ; le pré-calcul lui donne 180 s. Plus de lecture de toute la base en mémoire | `archiviste_v4/tests/test_reclassify_batches.py` (2) : interruption au milieu d'un lot, reprise ; budget |
| R1, B1, B2 : le contexte temporel n'atteint pas ses consommateurs | Le calcul de `/temporal-query` est une fonction, `run_temporal_query`, que la route enveloppe. Le pré-calcul l'appelle directement dans son worker. Il traite d'abord les requêtes des consommateurs, ne commence plus de requête après 480 s, et ne met pas en cache un résultat vide. Il déclare ses échecs, et `success` est faux s'il n'a rien calculé. `temporal_helper` lit le cache ; seul le site, qui porte le service de l'Archiviste, calcule à la demande. Hors du site, l'absence de contexte est journalisée | `archiviste_v4/tests/test_temporal_context_lot6.py` : pré-calcul dans un worker sans le blueprint ; lecture du cache hors du site |
| A6, F1 : source en échec silencieuse | Chaque source en échec, ou non disponible (RAG absent du worker), figure dans `source_errors`, et `partial` le signale. Si toutes échouent, `success` est faux (502). La limite souple de Celery traverse les sources | mêmes fichiers : sources déclarées ; toutes en échec ; limite souple |
| Défaut trouvé : la requête des personnalités du pré-calcul | Elle importait un nom absent de `Flask.database_pg`. La base vient désormais de `app.config`. Derrière l'import, la requête elle-même (`DISTINCT` avec tri sur une expression hors de la liste) était refusée par PostgreSQL (essai sur PostgreSQL 16). Elle lit maintenant le dernier agrégat de chaque personnalité ; sans score mesuré, la personnalité passe en fin de liste, au lieu de recevoir un score de 0 | pré-calcul : l'échec est rendu (`pm_error`) ; requête essayée à part sur PostgreSQL |
| Défaut trouvé : les formateurs du contexte | `format_for_investo` et `format_for_oracle` lisaient par `.get` un `sentiment_stats` à `None`, d'où une exception avalée et aucun contexte. Avec des statistiques vides, ils publiaient une part tirée d'un total par défaut (« 0 % neg »). La part n'est publiée que mesurée | formateurs sans sentiment, puis avec |
| R2 : recherche plein texte interrompue, lue comme vide | `geopol_fold` passe par une enveloppe qui note l'exception réelle. `search_documents`, `search_documents_text` et `search_causal_chains` laissent remonter la limite souple, même masquée par SQLite, et journalisent le type réel des autres erreurs | limite souple levée dans `geopol_fold` pendant le balayage |
| A5 : étiquette de santé | `service: archiviste_v4`, version déclarée par le paquet (`archiviste_v4.__version__`, 5.0.0), au lieu de `archiviste_v5` / 5.1.0 | santé |

**Méthodologie publique.** Le § 4.1 décrit le contexte temporel et la reclassification tels qu'ils fonctionnent ;
le Journal des méthodes (§ 08) date le changement au 20/12/2026.

**Non vérifié.**
- **La durée réelle d'une requête temporelle sur le serveur.** Elle balaie 30 jours d'articles et de messages sociaux.
  Si elle dépasse une dizaine de secondes, toutes les requêtes ne tiendront pas avant 480 s : les dernières sont
  reportées, et le journal les compte.
- **Le nombre de passages nécessaires à la reclassification.** Environ 4 ms par section en local, soit 327 s pour
  81 111 sections hors freinage ; avec 180 s par passage, au moins deux passages, sans doute davantage sous freinage.
  `user_version` à 2 datera la fin de la bascule des classes.
- **Ce que les contextes changent dans les décisions** de l'Investo-mètre, de l'Oracle et du Trade-Bot : à observer.

**Contrôle L6** (20/12/2026, 05:53, heure de Paris ; lot 6 déployé à 05:38:39, pré-calcul lancé à la main à 05:43:19).
- **Pré-calcul.**
  - Reclassement : 180 s, 21 000 sections (26 %), reprise après l'identifiant 188 879.
  - Requêtes : 31 calculées en 300 s environ, soit 10 s chacune ; 1 reportée (la cinquième zone).
  - Total : 481 s, sous la limite souple de 540 s ; `success: True`.
- **Reclassement.** `user_version` vaut encore 0. Au rythme mesuré (8,6 ms par section sous freinage, contre 4 ms en
  local), il faut trois passages de plus : 06:45, 12:45, 18:45. La bascule des classes s'achèverait vers 18:50 le
  20/12, si le rythme tient.
- **Cache.** 31 clés fraîches : personnalités ×10 (la requête répond), consommateurs ×9, matériaux ×8, zones ×4.
- **Sources déclarées.**
  - `rag` ×31 : attendu, puisque l'index n'est pas chargé dans `geopol-data-worker`.
  - `social` ×31 : défaut trouvé, corrigé au lot 6 bis.
- **Consommateurs.** Aucune ligne `[TQ:HELPER]` depuis le déploiement.
- **Collecte RSS.** Aucune ligne depuis le déploiement de 05:38. Le § 5 de L6 n'affichait alors rien ; il le dit
  désormais.

### Lot 6 bis (20/12/2026) : messages sociaux du contexte temporel

**Constat (L6).** La requête « social » de `run_temporal_query` nommait `platform`, `published_date` et
`sentiment_label`. La table PostgreSQL `social_posts` (`database_pg.py`) porte `source_type`, `pub_date` et
`sentiment_type`. La requête échouait donc à chaque appel, depuis sa création. L'ancienne route avalait l'erreur et
rendait une liste vide ; la déclaration des sources en échec du lot 6 l'a fait apparaître.

**Correction.** La requête lit les colonnes de la table. Les champs rendus gardent leurs noms (`platform`, `date`,
`sentiment_label`) pour les pages et les consommateurs.

**Test.** `test_social_posts_are_read_from_the_columns_of_the_postgres_table` s'exécute sur une base PostgreSQL réelle,
avec le schéma créé par `database_pg`. Sur l'ancien code : `UndefinedColumn: column "published_date" does not exist`.
Sans base PostgreSQL de test, il ne s'exécute pas, comme `test_osome_topics.py`.

**Entrées.** Le contexte temporel de l'Investo-mètre et de l'Oracle reçoit les messages sociaux : à dater au
déploiement.

### Lot 7 (20/12/2026) : des sources que le code privait de données (B2.4)

Décision de l'auteur du 20/12 : corriger, même si les entrées du Trade-Bot changent. Le lot se date au déploiement dans
le tableau des bascules et touche les deux moteurs de la même façon. Chaque test échoue d'abord sur l'ancien code.

| Constat (A18, 30 jours) | Correction | Tests |
|---|---|---|
| RESONANCE : `invalid input syntax for type interval: "%s days"` (240 + 240) | `omega_resonance.py` : le paramètre sort des apostrophes (`%s * INTERVAL '1 day'`). Essai sur PostgreSQL 16 : psycopg2 seul accepte `'%s days'`, `PgConnection` le rend tel quel (son traducteur double tout `%` d'un littéral), d'où l'erreur du serveur. La série de sentiment écarte les articles non analysés, avec le critère de la barre de presse (`investo_meter/press.py`) : marqués `deferred` et sans aucune trace d'analyse | `core/tests/test_resonance_press_series.py` (2, PostgreSQL réel) : sur l'ancien code, le message exact du serveur |
| GDELT : « Parentheses may only be used around OR'd statements » (6 471) | Les requêtes de cinq matériaux et la requête par défaut n'entourent plus un terme seul de parenthèses. Essai du 20/12 sur l'API réelle : l'ancienne forme reproduit l'erreur ; la nouvelle n'a pu être essayée (débit limité de GDELT, délais dépassés) | `core/tests/test_lot7_sources.py` : chaque groupe entre parenthèses contient un OU (6 matériaux échouent sur l'ancien code) |
| Comext : `Statut 404 pour ds-045409` (30 864) | `get_trade_by_product` interroge l'API de diffusion de Comext avec les dimensions du jeu (déclarant, partenaire, produit, flux, valeur en euros), et prend le dernier mois publié de chaque flux. Le partenaire est `WORLD` pour un pays, `EXT_EU27_2020` pour l'Union (seul rempli, essai du 20/12). Le solde n'est calculé que sur un même mois. Essai réel du code : France, batteries lithium-ion, 269,6 M€ importés et 45,7 M€ exportés en septembre 2026 ; Union, 3,70 Md€ importés en octobre. `trade_dependency` ne remplace plus un flux absent par 0 | mêmes fichiers (doublure JSON-stat) |
| OpenSanctions : `get_sanctions_summary() got an unexpected keyword argument 'limit'` (180) | Pas de réparation de l'appel. Ce résumé ne contient aucune entrée de sanction : en ligne, la liste des jeux de données ; hors ligne, une liste de pays écrite dans le code, que le repli publiait comme des entrées « OpenSanctions » de sévérité « Élevée », inventée. La source est déclarée non disponible, avec sa raison, dans l'agrégation comme dans le repli (règle 8) | mêmes fichiers |
| Menaces APT : `get_db_manager` importé de `Flask.database_pg`, où il n'existe pas (trouvé en lisant le code le 20/12) | Pas de réparation : le bloc aurait daté la « dernière activité » d'un groupe par le dernier article citant son nom, or une mention n'est pas une activité. Il est retiré ; l'étiquette de la source ne dit plus « + RSS », qu'elle annonçait sans que cette source ait jamais tourné (règle 5) | mêmes fichiers |

**Examinés, laissés tels quels.**
- **Taux à 10 ans, repli Eurostat** (`EurostatAPIClient()` sans gestionnaire de cache, 120). Réparé, il ferait entrer
  des moyennes mensuelles sans date à côté des taux quotidiens de la Banque de France. Or ces taux servent au calcul de
  l'écart OAT-Bund et du score de stress, que lit le Trade-Bot (`economic:bonds:signals`). Le repli FRED voisin
  (séries mensuelles de l'OCDE) pose la même question : à examiner, avec la date de chaque taux.
- **TEDRATE.**
  - Le chemin obligations-actions écarte déjà une observation de plus de 30 jours.
  - Le seul lecteur sans ce garde-fou (théorie des jeux, `_fetch_trade_data`) n'est jamais atteint : il suit la
    lecture du cache `comtrade:bilateral`, qui n'a pas d'écrivain.
  - `PRECURSOR_INDICATORS` du Trade-Bot n'est lu par aucun code.
  - Rien à corriger aujourd'hui.
- **Replis de `save_article`** (`score` 0, `neutral`, confiance 0,5). L'analyseur rend toujours ces champs ; les
  lecteurs des séries de presse écartent les articles non analysés. À revoir avec l'écriture d'un `NULL` pour un
  article non analysé.

**Test existant adapté.** `fluxStrategiques/tests/test_verite_v1.py::test_every_eurostat_query_for_a_product_filters_on_that_product`
(constat F1 de l'audit des données) observait la requête à travers `eurostat_client`, que `get_trade_by_product`
n'utilise plus. Il observe maintenant les requêtes HTTP envoyées à Comext, avec la même assertion : chacune filtre sur
le produit demandé. Sans cette doublure, il aurait interrogé Comext pour de vrai.

**Non vérifié.**
- Que les nouvelles requêtes GDELT rendent des articles.
- L'effet sur le serveur : à lire avec L7 après le déploiement.

### Lot 8 (20/12/2026) : des fonctions rendues véritables plutôt qu'honnêtes

Décision de l'auteur du 20/12 : ce que le lot 7 avait seulement déclaré « non disponible » (taux, TED, précurseurs,
OpenSanctions, menaces APT) doit fonctionner avec des données réelles. Recommandations acceptées :
- moyennes mensuelles de l'OCDE à part, utilisables pour les plafonds d'OMEGA à moins de deux mois ;
- successeur du TED : DCPF3M − DTB3, seuils calés sur 2008–2021 ;
- précurseurs en mesure seule.

Le lot change des entrées des moteurs : il se date au déploiement dans le tableau des bascules et touche les deux moteurs
de la même façon.

| Défaut | Correction | Tests |
|---|---|---|
| Taux souverains sans date. L'écart OAT-Bund rapprochait un OAT quotidien (Banque de France) et un Bund **mensuel** (moyenne OCDE via FRED), car le repli Eurostat n'a jamais tourné. Un « 2 ans US » pouvait être le bon à 13 semaines (^IRX). Le momentum du 10 ans comparait FRED aujourd'hui et Yahoo il y a cinq séances. Un JGB mensuel de tout âge entrait dans les plafonds d'OMEGA | `sovereign_yields.py` : chaque taux est un point (valeur, date, fréquence, source, série). Sources quotidiennes : FRED DGS, Banque de France (TEC), **Bundesbank** (connecteur nouveau, sans clé ; essai du 20/12 : 3,23 % au 18/12). Règles : un point quotidien de plus de 5 jours est écarté et publié comme périmé ; un écart se calcule entre deux quotidiens à 3 jours au plus, ou deux mensuels du même mois ; le momentum suit une seule série ; pas de 2 ans sans source à 2 ans. Les mensuels OCDE sont publiés à part (`monthly_reference`) et servent aux plafonds seulement à moins de 62 jours et sans point quotidien (`ceiling_levels`). Le spread OAT-Bund, prévu par le détecteur de divergence mais jamais transmis, l'est maintenant. Le nœud obligataire d'OMEGA n'est plus créé sans aucun taux mesuré (avant : valeur 0 ; son résumé tronquait une liste comme un texte). La route `/bonds/sovereign` et le tableau de bord montrent la date de chaque taux | `economic/tests/test_lot8_sovereign_points.py` (10) : les 8 tests de la tâche et de la route échouent sur l'ancien code (Bund 2,6 au lieu de 3,23 ; ^IRX publié en 2 ans ; momentum 3,2 au lieu de 3,95 ; JGB de 80 jours dans les plafonds ; écarts non calculés) |
| TEDRATE arrêté le 21/01/2022 (dernière valeur 0,09). La composante du détecteur restait toujours vide. La théorie des jeux lisait la valeur de 2022 comme courante : son cache `comtrade:bilateral` **a** un écrivain depuis le 12/12 (`bilateral_trade_tasks.py`), contrairement à ce qu'écrivait la section du lot 7, erreur de ma part | `credit_spread.py` : DCPF3M − DTB3, deux observations du même jour, 5 jours au plus. Il remplace TEDRATE dans le groupe FRED `risk`, les signaux obligataires (`cp_tbill_spread`), le détecteur de divergence et la théorie des jeux. Protocole de calage fixé le 20/12 avant tout résultat (fréquence de dépassement égale à celle du TED sur 2008–2021), commité avant la lecture de l'historique. Calage sur l'historique de T8 : 3 248 jours communs, corrélation 0,924. Seuils 0,35 / 0,86 / 1,90 pour les seuils TED 0,5 / 1,0 / 2,0, avec une concordance de 94,2 %, 98,5 % et 99,3 %. Contrôle hors protocole : 2008–2014 donne 0,26 / 0,85 / 1,67 ; 2015–2021 donne 0,38 / 1,06 / 2,57. Écart connu : en mars 2020, le successeur culmine à 2,57 et le TED à 1,42. Valeur du 17/12/2026 : 0,03 (aucun point de stress) L'indicateur international « TED Spread », qui affichait la valeur de 2022, est retiré | `economic/tests/test_lot8_cp_tbill.py` (8) ; sur l'ancien code, la théorie des jeux lisait 0,09, la valeur de 2022 |
| `PRECURSOR_INDICATORS` lu par aucun code ; série FRED « CAPE » inexistante ; TED arrêté | `precursors.py` et la tâche `precompute_precursors` (quotidienne, file `data`). Indicateurs datés : FRED (HY, NETFI, BOPGSTB, TOTBKCR en glissement annuel, VIX), BRI (crédit/PIB et écart, caches existants), successeur du TED, P/E de SPY (Yahoo, daté du jour de lecture), CAPE de R. Shiller (fichier `.xls`, lisible seulement si `xlrd` est installé). Publiés dans `economic:precursors` et `/economic/api/macro/precursors`, avec les seuils de la configuration comme repères. **Aucun moteur ne les lit** | `economic/tests/test_lot8_precursors.py` (5) |
| OpenSanctions sans clé : liste de pays écrite dans le code, totaux à 0 présentés comme un succès. Toute entrée de sanction sans sévérité était étiquetée « Élevée » | `opensanctions_public.py` : instantané des fichiers publics, toutes les 12 h (`sec:opensanctions:snapshot`). Il contient les statistiques par pays et par programme et les cibles vues pour la première fois le plus récemment. Essai du 20/12 : 74 846 cibles, lecture en flux du CSV de 86 Mo en 2,7 s, 29 Mo de mémoire. Sans clé, le connecteur sert ces données ; sans instantané, il échoue et le dit. Dans le résumé des sanctions, OpenSanctions est « en réserve » (il consolide OFAC, UE, ONU, France) et apporte ses entrées quand moins de trois listes directes répondent. Sévérité absente si la source n'en publie pas. Le téléchargement mensuel du jeu « sanctions » (480 Mo, lu par aucun code) est retiré | `core/tests/test_lot8_sanctions_apt.py` (15, dont les tests de sanctions) |
| Menaces APT : huit groupes écrits dans le code ; sévérité et nombre de techniques inventés, ce nombre publié comme « IOCs ». Le pont de l'Archiviste lisait la clé `groups`, jamais écrite | `attack_groups.py` : référentiel MITRE ATT&CK (Enterprise 20.1 ; 178 groupes actifs, 57 campagnes ; 55 Mo, retéléchargé seulement à une nouvelle version, tâche quotidienne). Pour chaque groupe : techniques et logiciels documentés, phrase d'attribution de MITRE telle quelle, campagnes datées. « Dernière activité documentée » : fin de la dernière campagne attribuée, ou dernier rapport OTX si une clé existe. Mentions de presse sur 30 jours comptées à part (nom ou alias de 4 lettres au moins, mot entier, contexte cyber exigé). Ni sévérité ni IOC inventés ; la jauge « Cyber » de la page publie le nombre de groupes cités, non qualifié | même fichier |
| Océan : 1 945 bouées listées par Open-WX, aucune fiche lue (A18) | `ndbc.py` : fichier public des dernières observations du NDBC (essai du 20/12 : 800 stations, 2 354 mesures). Seules les observations de moins de 6 h comptent. Open-WX reste un repli, et l'échec des deux est dit avec ses deux raisons | `satellite/tests/test_lot8_ndbc.py` (3, lignes réelles) |
| AKShare : `futures_zh_spot(symbol="商品期货")` en échec à chaque passage (« Length mismatch », 1 821 en 30 jours) | La fonction attend des codes de contrats Sina, pas une catégorie : elle n'est plus appelée, les contrats passent par la lecture individuelle existante. Dans la lecture groupée restante (`futures_spot_em`, absente des versions récentes), un champ manquant reste absent (avant : prix précédent, variation et volume à 0) ; une variation inconnue est comptée à part dans les statistiques (le test a d'abord révélé que la comparaison à 0 aurait planté sur `None`) | `economic/tests/test_lot8_akshare_batch.py` (2, AKShare en doublure : il n'est pas installé ici) |
| Banque mondiale : « The provided parameter value is not valid », de 3 100 à 3 135 fois par indicateur en 30 jours (A18). T8 (§ 8) : 1 245 erreurs en 3 jours, toutes pour le « pays » `other` | `other` est la part résiduelle des parts de production de référence (chaînes de dépendance, ARSENIC : CN 55, MA 15, other 30). L'agrégateur l'ajoutait aux pays dont il demande la gouvernance. Seuls des codes pays ISO sont maintenant demandés, dans l'agrégateur comme dans le collecteur. Depuis cet environnement, les 38 codes des catalogues passent | `fluxStrategiques/tests/test_lot8_wgi_codes.py` (3) |
| Texte vide noté +0,05 (« léger biais positif »), compté comme une mesure | Texte vide : modèle `none`, score 0, confiance 0. `none` rejoint `deferred` parmi les articles non analysés (`UNSCORED_MODELS`, `report_corpus.is_scored`, graphiques). `save_article` n'écrit plus de valeur de repli (score 0, confiance 0,5, modèle « traditional ») : l'analyseur rend toujours ces clés, et une clé absente resterait absente | `core/tests/test_lot8_unscored_text.py` (2) |

**Examinés, laissés tels quels.**
- **`roberta_score` reçoit le score quel que soit le modèle** (lexique de repli compris). 76 lectures dans le code : le
  passage à `NULL` demande un essai sur le serveur, qui n'est plus possible après le 21/12.
- **Seuils des plafonds souverains** (`YIELD_CEILINGS`). Le Bund quotidien (3,23 %) dépasse son seuil d'alerte (2,80 %) ;
  le seuil n'a pas été revu dans ce lot.

**Tests existants adaptés** (`core/tests/test_lot7_sources.py`).
- Les deux tests OpenSanctions du lot 7 fixent maintenant l'absence d'instantané. Leur assertion est inchangée : sans
  instantané, la source est non disponible, avec sa raison.
- Le test de l'étiquette des menaces APT fournit le référentiel ATT&CK en doublure. Assertion inchangée, élargie : l'étiquette
  ne nomme que les sources utilisées (ni OTX sans clé, ni RSS, ni presse non lue).

**Essais du serveur (T8, 20/12/2026, 20:43).**
- **FRED.** Toutes les séries du lot existent sur la clé du serveur, sauf « CAPE », comme attendu. Particularité :
  `BAMLH0A0HYM2` ne remonte qu'au 19/12/2023 (licence ICE, trois ans).
  - Dernières valeurs du 17/12 : DCPF3M 4,32 et DTB3 4,29.
  - Taux US : 10 ans 4,99, 2 ans 4,81.
- **Taux européens.** Bundesbank : 3,23 % au 18/12, joignable depuis le serveur. Banque de France : OAT 10 ans 4,516 %
  au 18/12.
  - Écart OAT-Bund quotidien : 129 pb. L'ancien calcul, avec le Bund mensuel de novembre (3,2955), donnait 122 pb.
  - Le score de stress en cache (34,6, « ELEVATED ») a sa composante souveraine à 100 dans les deux cas.
- **Caches FRED.** `flux:macro:fred:risk` contient encore TEDRATE (0,09 au 21/01/2022). Il passera à DCPF3M et DTB3 au
  premier calcul après le déploiement.
- **OTX.** La clé est présente dans `.env` et l'API répond 200. A18 relevait pourtant « non définie » dans les workers :
  L8 dira si la tâche APT la voit (source « + OTX »).
- **Open-WX.**
  - Les identifiants de stations ne sont pas ceux du NDBC (`0y2w3`).
  - Les coordonnées valent 0,0 et la fiche répond 404.
  - Le fichier du NDBC répond depuis le serveur (811 lignes).
- **AKShare 1.18.43.**
  - `futures_zh_spot` répond avec des codes de contrats (`RB0,CU0`, 2 lignes). Il échoue avec la catégorie, comme dans
    le code.
  - `futures_zh_realtime` est présente.
- **Shiller.** `shillerdata.com` refuse la connexion TLS depuis le serveur (`SSLEOFError`) : le CAPE reste absent,
  avec cette raison.
- **OpenSanctions.** Le dossier local contient encore `sanctions.jsonl` (465 Mo, 01/12), qu'aucun code ne lit. Sa
  suppression est laissée à l'auteur.

**Non vérifié.**
- La lecture individuelle des contrats AKShare (`get_commodity_future`) sur le serveur.
- La présence de `xlrd` sur le serveur (sans objet tant que `shillerdata.com` refuse la connexion).
- L'effet sur le serveur : commande L8 après le déploiement.

### Investo-mètre, pays d'exposition d'une fiche (20/12/2026, constat de l'auteur sur `HONA`)

- **Constat.** La fiche affichait un score d'exposition de 57,2 sans explication, et un seul pays, « États-Unis 24,5 ».
  Ce 24,5 est le risque du pays, pas sa contribution au score. Le pays est apparu plusieurs heures après la sélection.
- **Vérifié sur l'API du site.** 57,2 est la case États-Unis × défense de la carte d'exposition : 82 (référence
  structurelle) × (0,6 + 0,4 × 24,5/100) × 1,00 (OMEGA, niveau STABLE).
- **Retard.** La classification du ticker a bien lieu dès la sélection. Mais la fiche reprenait les pays du tableau
  général, recalculé chaque heure, puis restait 30 minutes en cache.
- **Défaut de méthode.** Quand le tableau n'avait pas de score, la fiche en calculait un autre, avec une formule mixte
  non documentée (carte 0,4 + risque 0,4 + sanctions), sur tous les pays rattachés, détenteurs compris.
- **Décision de l'auteur (20/12/2026) : compter les filiales.** Question posée : les pays rattachés restent-ils hors
  du score ? Réponse : « Compter les filiales ». Les pays des détenteurs et des déclarants 13F restent hors du score :
  ce sont les pays de gérants, pas des implantations.
- **Correction.**
  - Un seul calcul, celui de la méthodologie, sur la fiche et sur le tableau (même méthode `_subsidiary_countries`) :
    moyenne des cases pays × secteur des pays comptés.
  - Pays comptés : le siège social (registre, sinon profil Yahoo) et les pays des filiales connues de Wikidata.
    Chaque pays compte une fois, sans pondération : la taille des filiales n'est pas connue.
  - Les filiales viennent du cache des relations Wikidata (24 h, préchargé chaque jour pour les tickers actifs) et du
    graphe de la chaîne (1 h), qui reprend les mêmes relations. Sans l'un ni l'autre, seul le siège compte.
  - Wikidata : 10 relations par propriété au lieu de 5, noms résolus par lots de 50 au lieu de 20 (limite de l'API).
  - Pays des filiales : la table écrite à la main (QID → ISO) est complétée par une table générée depuis Wikidata
    (`investo_meter/wikidata_iso2.py`, 224 entrées, requête SPARQL sur P297). « Total Gabon » restait sans pays : Q1000
    manquait. La table écrite à la main reste prioritaire là où les deux existent.
  - Chaque case comptée est décomposée sur la fiche.
  - Les autres pays rattachés (maison mère ou actionnaire selon Wikidata ; détenteur institutionnel ; déclarant 13F) sont
    listés avec leur provenance et ne sont pas comptés.
  - La fiche lit le pays du registre dès qu'il est classé, avec un cache de 2 minutes tant qu'aucun pays n'est connu.
- **Effet.** Le score d'exposition est un affichage de l'Investo-mètre. Le Trade-Bot calcule le sien
  (`signal_aggregator._score_geopolitical`) et ne lit ni le tableau ni la fiche : aucune entrée des moteurs ne change.
- **Tests.** `investo_meter/tests/test_exposure_explain.py` (7). Sur `main`, les 7 échouent ; l'un d'eux montre un
  score de 16,8 calculé sur le seul pays d'un gérant (Norges Bank, Norvège). Sur `a46183c` (avant la décision sur les
  filiales), les 4 tests des filiales échouent.
- **Vérification visuelle.**
  - Panneau rendu avec les données réelles de `HONA` (carte, pays et chaîne lus sur le site) : « 82 réf. × 0.698
    (risque 24.5) × 1.00 (OMEGA) = 57.2 ». Aucune filiale de `HONA` n'est connue de Wikidata.
  - Panneau rendu avec les données réelles de `TTE` : siège France (27,1) et filiales Allemagne (34,8), Canada (44,7)
    et États-Unis (19,5). Score 31,5, contre 27,1 sur le site (siège seul).
- **Défaut introduit puis corrigé en cours de travail.** Un script d'édition a vidé `service.py` (fichier à 0 octet).
  Il a été restauré depuis `a46183c`, et les modifications ont été réappliquées avant tout commit ; le diff final ne
  contient que les changements voulus.
- **Non vérifié.**
  - La fiche du site après déploiement.
  - Le Gabon de TotalEnergies : le graphe du site porte un pays vide pour cette filiale. Il prendra « GA » au prochain
    rechargement des relations Wikidata (24 h), et non avant.
  - Les pays « d'investissement » se limitent à ce que publient Wikidata, les détenteurs du profil Yahoo et les
    déclarations 13F. Une filiale absente de Wikidata ne compte pas.

### Audit du site en ligne (20-21/12/2026, demande de l'auteur)

- **Méthode.** 22 pages publiques de geopolanalytics.fr, chargées une à une dans Chromium, en lecture seule, avec 3 s
  de pause entre deux pages. Pour chaque page : statut, durée, erreurs JavaScript, appels en échec, réponses d'API
  sauvegardées, texte affiché et capture d'écran. Les réponses ont ensuite été lues à la recherche d'indices (marqueurs,
  constantes, zéros, dates anciennes), et chaque indice a été remonté jusqu'au code.
- **Stabilité.**
  - Les 22 pages répondent 200, sans aucune erreur JavaScript.
  - Deux API sont en erreur : sanctions (500, S5) et préférences de l'Investo-mètre (401, S6).
  - Pages lentes : sécurité 49,9 s (sanctions bloquées), Flux stratégiques 27,9 s, tableau de bord 23,8 s.
- **Constats, et ce qui est corrigé (lot 9, PR séparée, décision de l'auteur du 21/12/2026).**

| | Où | Défaut | Moteurs | Lot 9 |
|---|---|---|---|---|
| S1 | Anomalies radio (Oracle, OMEGA) | « Confiance » constante par niveau (0,80 / 0,65 / 0,50, × 1,1 ou × 0,5) ; la confiance maximale reste quand le libellé est remplacé (« modérée » à 0,88) | Oui : `omega_graph.radio_evidence` et la composante « événements » de l'Oracle (nombre × confiance moyenne) | Non ; corrigé ensuite (option A, voir plus bas) |
| S2 | Page économie | Variation à 0 quand elle est absente (VIX : 0 écrit) ; volume 0, « plus actifs » trié sur des zéros | Non | Oui |
| S3 | Contrats chinois (AKShare) | Règlement 0 en séance (22 sur 25) ; un prix absent donnait un succès à 0. Reliquat du lot 8, qui n'avait corrigé que la lecture groupée | Non | Oui |
| S4 | Corruption (page sécurité) | Classement 0 et tendance « Stable » pour les 199 pays du WGI ; étiquettes « CPI » sur des valeurs WGI ; un score absent faisait tomber la source ; champ « percentile » rempli avec le nombre de décimales de l'API | Non | Oui |
| S5 | Sanctions (page sécurité) | `as_completed(timeout=30)` levait l'erreur de délai hors du `try` : une liste lente faisait échouer toute la consolidation. Route en 500, onglet par défaut vide, tâche planifiée en échec | **Oui** : `sec:sanctions:summary` est lu par le Trade-Bot (`decision_framework`, `ticker_discovery`) et l'Oracle (composante politique, 0,15) | Oui |
| S6 | Investo-mètre | 401 dans la console à chaque visite anonyme (appel des préférences) | Non | Oui |
| S7 | Oracle | Scénarios de repli statiques quand le modèle de langue manque (1 sur 50) : probabilités et facteurs écrits selon le seul seuil de tension | Les algorithmes lisent `ds_bel_*`, pas ces probabilités ; le dossier du méta-analyste du Trade-Bot les contenait | Non ; corrigé ensuite (voir plus bas) |

- **S1, décision de l'auteur du 21/12/2026 (option A).**
  - L'événement d'une anomalie radio porte la valeur de son dernier relevé, comme son libellé et son niveau. Avant, il
    gardait le maximum. La publication est isolée dans `sdr_tasks._publish_radio_events`, et `upsert_event` prend un
    paramètre `latest_confidence`.
  - La valeur est publiée comme ce qu'elle est : une estimation par seuils, non calibrée (méthodologie § 1.8). Le
    panneau des analyses montre le niveau au lieu d'un pourcentage ; la Console ne l'exposait déjà pas.
  - Option B écartée : retirer les anomalies radio d'OMEGA et de l'Oracle jusqu'à un calage.
  - Entrée des moteurs : la preuve radio d'OMEGA et la composante « événements » de l'Oracle changent quand un
    relevé plus faible suit un relevé plus fort. Les deux moteurs lisent OMEGA et l'Oracle : à dater au déploiement
    dans le tableau des bascules.
  - Le même défaut existait pour les alertes de protons (SEP), l'ionosphère et les radiations : libellé du dernier
    relevé, valeur maximale. Corrigé à la demande de l'auteur (21/12/2026) : les trois portent la valeur de leur
    dernier relevé.
  - Dans les mêmes fonctions, des valeurs absentes devenaient des zéros, désormais affichés « n.d. » ou « ? » :
    probabilité SEP « 0 % », échelles NOAA « G0/S0/R0 », flux « e=0 ». Une discrimination radiation sans valeur
    prenait 0,5 ; elle ne crée plus d'événement.
  - Test : `core/tests/test_s1_sensors_latest_reading.py` (3). Les 3 échouent sur `389621f`.
  - Test : `core/tests/test_s1_radio_latest_reading.py` (2). Sur `39e9dbb`, le test du dernier relevé échoue : la
    fonction de publication n'existait pas et la boucle gardait le maximum ; ce comportement est montré par
    `test_without_a_ceiling_the_highest_confidence_stays`. Le second test garantit que la règle des autres événements
    ne change pas.
- **S7, décision de l'auteur du 21/12/2026.**
  - Sans réponse du modèle de langue (non sollicité sous les seuils, indisponible ou illisible), l'Oracle ne publie
    aucun scénario. Il donne la raison (`scenarios_status`, `scenarios_reason`). Les croyances de Dempster-Shafer
    restent publiées.
  - La fonction des scénarios écrits d'avance (`_fallback_scenarios`) est retirée.
  - Une probabilité que le modèle ne donne pas reste absente. Avant, la normalisation en faisait un 0.
  - Le dossier de décision du Trade-Bot (`decision_framework._build_oracle`) ne contient que les scénarios publiés. Il
    lit leur texte dans `description`, garde une probabilité absente comme absente et donne la raison quand il n'y en
    a pas. Avant : champs `title` et `body` inexistants, donc un texte toujours vide ; une probabilité absente lue 0 ;
    des scénarios absents inventés à 0.
  - Le panneau des analyses affiche « — » pour un scénario absent. Avant : 0.
  - La méthodologie (§ 5.1, P3) décrivait une « réponse statique en cache » sous 0,30 de tension : réécrite.
  - Entrée des moteurs : les algorithmes des deux moteurs lisent les croyances, pas les scénarios. Le changement touche
    le dossier transmis au méta-analyste (modèle de langue) du Trade-Bot. À dater au déploiement.
  - Vu en chemin, non corrigé : le même dossier lit les croyances avec un 0 par défaut (`_safe_float(..., 0)`). Les
    algorithmes le lisent : décision de l'auteur.
  - Tests : `core/tests/test_s7_oracle_scenarios.py` (3). Sur `bf1d701` (S1 sans S7), les 3 échouent : scénarios
    statiques publiés, probabilité absente devenue 0, texte vide.
- **Correction de S5 : effet sur les moteurs.** Une liste en retard est déclarée en retard, et les autres gardent leurs
  entrées. La clé des sanctions est donc de nouveau rafraîchie quand une liste est lente, au lieu d'expirer. C'est une
  entrée commune aux deux moteurs, qui la lisent de la même façon. À dater au déploiement dans le tableau des bascules
  (`modules/economic/AUDIT_DONNEES_2026-10-16.md`).
- **Tests.**
  - `core/tests/test_lot9_audit_en_ligne.py` (7) et `static/js/tests/lot9_audit_en_ligne.test.js` (2).
  - Sur `452f8aa`, les 7 tests Python échouent. Le test de S5 échoue sur l'erreur réelle (« 1 (of 4) futures
    unfinished »).
  - Les 2 tests Node échouent aussi. Celui du bandeau échoue parce que la fonction n'existe pas : l'ancien code
    affichait la variation en ligne, avec `parseFloat(...)||0`.
  - Pas de test pour l'en-tête « SCORE WGI » ni pour l'affichage « — » des contrats chinois : vérification visuelle
    après déploiement.
- **Non corrigé dans le lot 9.**
  - S1 et S7 : décisions de l'auteur.
  - Le même motif `as_completed(timeout=…)` dans `acled_hdx_connector.py` : HDX bloque l'accès (WAF, non contourné).
- **Non concluant.** Les photos Wikimedia du Politico-Meter ont été bloquées pendant l'audit (429 de Wikimedia à
  l'environnement d'audit, image servie au second essai) : à contrôler depuis un navigateur ordinaire.
- **Vérifiés sains.**
  - `reliability_score` identique sur 24 nœuds d'OMEGA : c'est la précision moyenne mesurée de l'Oracle, la même pour
    tous par construction.
  - VIX constant sur 96 points : un dimanche, marché fermé.
- **Défauts que j'ai introduits, puis corrigés avant le commit.**
  - La suite complète de la PR 272 tournait dans le répertoire de travail pendant que j'y écrivais le lot 9. Son
    résultat aurait mêlé les deux versions : elle a été arrêtée et relancée dans une copie isolée de `452f8aa`.
  - En remaniant la tâche des « plus actifs », j'ai laissé une ligne de journal qui citait des variables supprimées.
    La tâche écrivait la clé, puis l'erreur était avalée et la tâche rendait un échec. Le contrôle flake8 bloquant l'a
    trouvée (5 noms non définis). Le test vérifie maintenant aussi le retour de la tâche : il échoue avec ce défaut.
- **Seconde passe, après le déploiement des PR 272 et 273 (21/12/2026, 17:01 UTC).** Mêmes 22 pages, même méthode.
  - Les 22 pages répondent 200, sans erreur JavaScript.
  - Page sécurité : 8,1 s au lieu de 49,9 s, sans 500. L'onglet Sanctions affiche 110 entrées ; avant, « NO RESULTS »
    et compteur 0 (vu à l'écran).
  - Investo-mètre : plus de 401.
  - Corruption : 199 pays, classement et tendance absents (`None`), étiquette « WGI Control of Corruption ».
  - Bandeau économie : `change` absent au lieu de 0. Liste « plus actifs » vide, avec sa raison.
  - Contrats chinois : règlement absent pour 22 contrats sur 25, au lieu de 0,0 ; réel pour les 3 autres.
  - Anomalies radio : 19 sur 20 encore à 0,88 et une à 0,715. S1 n'était pas déployé.
  - Fiche `HONA` : explication du score présente (PR 272).
  - Lenteurs ponctuelles : Flux stratégiques 50,9 s (27,9 s en passe 1). Quatre pages ont vu leur appel du bandeau
    des marchés (`/economic/api/markets/dashboard`) annulé par le délai de la page elle-même ; l'API répondait en
    1,9 s au contrôle suivant. C'est une charge du serveur au moment de la passe, pas un défaut constaté.
  - Photos Wikimedia du Politico-Meter : 8 bloquées au lieu de 15, toujours depuis l'environnement d'audit. Non
    concluant, comme en passe 1.
- **Dernier tour, en visiteur anonyme, avant l'arrêt du serveur (21/12/2026, 22:20–22:30 UTC).** 17 pages ; sur chacune,
  les onglets et boutons d'affichage hors bandeau sont cliqués un à un, jamais un formulaire, une connexion ni une action.
  - Aucune erreur JavaScript. Aucun texte NaN, undefined, [object Object] ni Infinity à l'écran après les clics.
  - `/oracle/latest` (22:45 CET) : `scenarios_status: llm`, 3 scénarios, probabilités numériques. S7 est en service.
  - `/oracle/events` : les anomalies radio mises à jour après le déploiement de S1 (19:18 CET) valent 0,715 (modérée) ou
    0,88 (majeure). Celles mises à jour avant gardent 0,88 même quand leur dernière lecture est « mineure » : c'est
    l'effet retardé déjà consigné, et elles sortent par la demi-vie (2 jours).
  - **T1, Investo-mètre : les filiales ne comptent que si un cache est chaud.** Fiche TTE : score 27,1, seul FR compté ;
    DE, US et d'autres pays n'apparaissent que comme « déclarant 13F ». Le 20/12, avec les relations Wikidata en cache, le
    même calcul donnait 31,5 (FR, DE, CA, US). `_subsidiary_countries` lit `investo:wikidata:{T}` (24 h) et
    `investo:supplychain:{T}` (1 h) sans appel réseau. Le premier n'est rempli que par `prehydrate_caches`, dont l'étape
    Wikidata vient après l'hydratation des prix (1,5 s par valeur) sous une échéance commune de 780 s : avec un registre
    fourni, elle n'est pas atteinte. Le second n'est rempli qu'à l'ouverture de l'onglet « chaîne » d'une fiche. L'appel
    de `/investo-meter/api/supply-chain/TTE` a construit 19 liens, surtout des filiales ; la fiche restait à 27,1
    (cache de 30 min). Le score d'un même actif dépend donc des visites. C'est un affichage (le Trade-Bot a son propre
    score), mais une valeur qui dépend des visites n'est pas une mesure. Piste : relations Wikidata gardées par une tâche
    à part, avant les prix ; sans elles, le score dit « filiales non chargées » au lieu de ne compter que le siège.
  - **T2, radio : rapport « ×0.0 », puissance et Kp par défaut dans la détection (entrée des moteurs).** Plusieurs
    événements publiés portent « ×0.0 baseline » (Aviation HF, Marine DSC, NATO HF). Dans `Flask/tasks/sdr_tasks.py` :
    - `count_ratio = signal_count / base_count if base_count > 0 else 0.0` : sans comptage de référence, le rapport est
      indéfini, pas 0. L'anomalie ne tient alors qu'à l'écart de puissance, et l'étiquette publie un faux « ×0.0 ».
    - `_aggregate_readings` donne −80,0 dB quand aucune station ne mesure de puissance (même repli dans le cache publié).
      L'écart avec la référence se calcule alors contre une puissance inventée : il peut créer une anomalie (seuil
      +12 dB pour « majeure ») ou en masquer une.
    - `kp_corr = sw_corr.get('kp', 0.0)` : un Kp absent est lu comme calme, ce qui choisit l'exigence la plus faible
      (1 région au lieu de 2) pour confirmer une anomalie.

    Règles 1 et 3. Ces événements entrent dans OMEGA, donc dans le Trade-Bot : la correction se date dans la table des
    bascules et touche les deux moteurs. Piste : rapport `None` sans référence, et « référence absente » dans
    l'étiquette ; pas d'écart de puissance sans puissance mesurée ; avec un Kp absent, l'exigence stricte et sa raison.
  - **T2, mesure sur le serveur (21/12/2026, 22:40 UTC, `sdr.db` en lecture seule, 24 h).** La détection est
    reconstruite à l'identique : référence = moyenne des 10 dernières lignes de `sdr_fft_activity`, lecture = médiane
    des stations du scan, mêmes seuils. Le défaut est plus large que le « ×0.0 ».
    - La reconstruction retrouve la détection : 317 anomalies sur 1 876 couples scan × fréquence (58 majeures, 107
      modérées, 152 mineures), contre 285 sur 1 792 dans `sdr_fft_daily` pour le 21/12 (fenêtre et confirmation spatiale
      expliquent l'écart).
    - **La référence n'en est pas une.** Chaque station écrit sa ligne, et chaque scan tire au hasard 17 stations, dont
      une partie seulement répond. Les 10 dernières lignes viennent donc du scan précédent (10 min) et d'autres
      stations : recouvrement des stations entre la référence et le scan, médiane 0,18 (indice de Jaccard), nul dans
      8 % des cas. La lecture est une médiane, la référence une moyenne.
    - **Les puissances ne se comparent pas d'une station à l'autre.** Puissance médiane par station (23 stations) : de
      −63,7 à −43,1 dB, quartiles −57,3 et −48,1. L'écart entre stations (20 dB) dépasse les seuils (6, 9 et 12 dB).
      86 anomalies sur 317 (27 %) ne tiennent qu'à l'écart de puissance.
    - **Comparée à son propre passé, chaque station ne confirme que 65 anomalies sur 317** (14 majeures, 13 modérées,
      38 mineures) : environ 4 sur 5 viennent du changement de stations entre deux scans, pas de l'activité radio.
    - Le « ×0.0 » (référence à zéro signal) ne concerne que 4 anomalies. Le repli à −80 dB ne s'applique pas en pratique :
      le scanner donne toujours une puissance mesurée pour une fréquence lue. Ma lecture précédente le citait comme
      cause possible : c'est corrigé ici.
    - **Kp jamais mesuré.** `_fetch_noaa_swpc` lit le champ `kp` de `planetary_k_index_1m.json`, qui est un texte
      (`'1M'`, `'0P'`) : `float('1M')` lève une erreur, avalée, et `kp = sw.get('kp', 0.0)` publie 0,0. Essai du
      21/12 à 22:38 UTC : NOAA donne `kp_index` 1 et `estimated_kp` 0,67 sur les dernières minutes ; le site publie
      `kp` 0,0 et `kp_max_3h` 0,0. Le nombre `estimated_kp` est dans le même fichier. `kp_max_3h` couvre en fait les
      20 dernières minutes. Même famille de replis dans la même tâche : F10.7 par défaut 120, flux X 1e-8, classe « A? ».
    - **Où le Kp entre dans les moteurs.**
      - `signal_aggregator._geo_space_weather` : `float(sw.get('kp') or 0)`, donc un score « calme » (10) dans la
        composante géopolitique.
      - `decision_framework` : `kp` 0,0 dans le dossier, `storm_warning` faux.
      - SDR : un Kp à 0 choisit toujours l'exigence la plus faible (1 région) pour confirmer une anomalie.

      Établi ensuite dans le code :
      - `SignalAggregator` est l'agrégateur de v1 (`tradebot_tasks`) ; `v2_inputs` n'en importe que des fonctions de
        calcul et ne lit pas la météo spatiale.
      - Les événements radio passent par OMEGA et l'Oracle, que lisent les deux moteurs.
    - **Depuis quand (mesure de l'auteur, `oracle_signals.db`, 21/12/2026).** Les 93 signaux de météo spatiale
      enregistrés, de juin à décembre 2026, portent tous `kp=0.0` : le Kp n'a jamais été mesuré sur toute la période
      enregistrée.
    - **Deux autres lectures NOAA fausses, trouvées par un essai le 21/12/2026.**
      - `f107_cm_flux.json` et `solar_probabilities.json` sont triés du plus récent au plus ancien ; le code prenait
        `data[-1]`, la ligne la plus ancienne. F10.7 (formule empirique de foF2, donc distances de saut) et probabilités
        SEP (état ionosphérique, événement de protons de l'Oracle) dataient du 10/11 et du 22/11 : 41 et 29 jours.
      - Valeurs par défaut de la même tâche : F10.7 120, flux X 1e-8, classe « A? », échelles et SEP 0, absorption
        polaire « green ».
    - **Correction (21/12/2026, pas encore déployée : le serveur s'arrête).** C'est une entrée des moteurs ; elle se
      date dans la table des bascules au déploiement, avec le même effet pour les deux.
      - Kp lu dans `estimated_kp`, sinon dans `kp_index`, avec sa date ; maximum sur les 3 h réelles.
      - F10.7 et SEP : ligne la plus récente par date, avec sa date. Flux X lu sur la bande 0,1-0,8 nm.
      - Toute valeur absente reste `None` ; l'état ionosphérique se calcule sur les seules mesures, et vaut
        « unknown » sans aucune.
      - Indice géomagnétique : Hp60 mesuré, sinon Kp mesuré.
        - Sans indice : exigence spatiale stricte (2 régions), calibration figée (EMA et mode Kp inchangés), pas
          d'événement « perturbation ionosphérique ».
        - La valeur de cet événement suit l'indice mesuré (avant : le Kp, toujours 0, donc une valeur 0).
      - Radio :
        - chaque station est comparée à sa propre référence : ses 10 dernières lectures sur 3 jours, au moins 3 ;
        - la fréquence prend les médianes des rapports et des écarts de ses stations qui ont une référence, au
          moins 2 ; sinon, pas d'anomalie ;
        - le rapport est `None` quand la référence n'a aucun signal ;
        - la confirmation spatiale compte les régions des stations qui voient l'anomalie.
      - Trade-Bot : `signal_aggregator._geo_space_weather` ne donne pas de score sans Kp mesuré (avant : 4 ou 10,
        « calme ») ; dans `decision_framework`, `storm_warning` vaut `None` sans Kp.
      - Affichages : rapport absent écrit « n.d. » (étiquette des événements, page SDR, alertes du tableau de bord).
    - **Tests** : `core/tests/test_t2_radio_kp.py` (7 ici, 8 avec le mapping ci-dessous). Sur `93ac80f` (avant correction), les 7 échouent :
      - changement de stations lu comme une anomalie majeure ;
      - Kp absent lu « calme », donc confirmation par 1 région ;
      - « ×0.0 » au lieu d'un rapport absent ;
      - Kp absent, F10.7 du 10/11 et SEP du 22/11 ;
      - score « calme » de 4,0 au Trade-Bot ;
      - `TypeError` sur un état sans mesure.

      Le test « une vraie poussée reste détectée » est un test de non-régression : sur l'ancien code, la détection
      passait, et seuls les nouveaux champs (`n_ref_stations`, `reference`) manquaient.
    - **États ionosphériques du score de v1 (décision de l'auteur du 21/12/2026 : mapping).**
      - `_geo_space_weather` lisait `ionospheric_state` avec un vocabulaire (`quiet`, `active`, `minor_storm`…) que
        le SDR ne publie pas (`normal`, `disturbed`, `blackout`, `unknown`) : le bonus d'état valait toujours 0.
      - L'historique du dépôt montre ce décalage dès son premier envoi (28/09/2026) ; un fonctionnement antérieur
        (février, souvenir de l'auteur) n'y est pas visible.
      - Correspondance avec l'échelle d'origine, aux mêmes seuils :
        - `normal` = quiet (0) ;
        - `disturbed` = minor_storm (20) ;
        - `blackout` = severe_storm (50).
      - Le Kp compte aussi dans la base du score, comme dans la table d'origine.
      - Test : 8e test de `test_t2_radio_kp.py`. Sur l'ancien code : 20, 20, 20 points pour normal, perturbé et
        blackout ; sur le nouveau : 20, 40, 70.
    - **Suite (PR suivante, décisions de l'auteur des 21 et 22/12/2026).**
      - **Référence dans la zone solaire.** Les 10 dernières lectures d'une station mêlaient le jour et la nuit : une
        activité de nuit ordinaire ressortait en anomalie face à des lectures de jour. La référence ne compte plus que
        les lectures prises dans la même zone solaire que la station maintenant (jour, crépuscule ou nuit, selon
        `_solar_zone` à sa position et à l'heure de chaque lecture). Fenêtre de 7 jours (le crépuscule ne dure qu'une
        heure environ, deux fois par jour) ; une station sans position connue n'a pas de référence.
      - **Composantes de tempête du score de v1.** Dst, protons GOES (`goes_sep_active`) et état ionosphérique :
        mesurés ou publiés, sinon pas de score. Avant, Dst et G absents valaient 0, les protons absents « non », et
        l'état absent ne comptait pas. L'échelle G non publiée est celle que définit le Kp mesuré (NOAA : G1 à Kp 5
        … G5 à Kp 9). La publication de la météo spatiale écrit `goes_sep_active` à `None` quand GOES ne répond pas
        (avant : `False`).
      - **Tests :** `test_t2_radio_kp.py`.
        - Ajoutés (3) : référence dans la zone solaire ; composante de tempête absente ; G défini par le Kp.
          Sur `1d99e57`, les 3 échouent :
          - référence à 1,6 (jour et nuit mêlés), donc une anomalie « modérée » ;
          - score de 70,0 sans Dst ;
          - score de 76,6 au lieu de 84,6 sans G.
        - Modifiés : stations de test placées à 89,9° N, où la zone solaire ne change pas dans la journée, et
          lectures de météo spatiale complétées. Les assertions ne changent pas.
        - `tradebot/tests/test_geo_carry.py` : sa lecture de météo spatiale `{'kp': 5, 'dst': -20}` est complétée
          sous la forme que publie le SDR. Le test porte sur le report des entrées avec leur âge, et il passe aussi
          sur l'ancien code.
      - **Index et purge de `sdr_fft_activity` (demande de l'auteur du 22/12/2026).** La table n'avait ni index ni
        purge : environ 12 600 lignes par jour depuis juin, relues en entier pour chaque fréquence à chaque scan et à
        chaque passage de l'archive.
        - Index : `(frequency_khz, scan_time)` et `(scan_time)`, créés par le scan s'ils manquent.
        - Purge : l'archive garde déjà l'agrégat horaire par station et par fréquence (`sdr_fft_hourly`). Après un
          passage réussi, elle supprime les relevés bruts de plus de 30 jours, jamais au-delà de la dernière heure
          archivée moins la marge de reprise. Elle le fait par lots de 20 000, au plus 400 000 par passage : la
          première purge s'étale donc sur plusieurs passages.
        - La plus longue fenêtre lue est de 7 jours (référence par station) : les mesures ne changent pas. Le fichier
          ne rétrécit pas sans `VACUUM` ; la place libérée est réutilisée.
        - Tests : `archive/tests/test_sdr_purge.py` (3) et un test de l'index dans `test_t2_radio_kp.py`. Sur
          `d133018`, la purge, la borne d'une archive en retard et l'index échouent ; « rien n'est purgé quand
          l'archive échoue » passe sur les deux versions.
  - **T3, réseaux sociaux : un post non analysé est enregistré « neutre, 0,0, confiance 0 ».** Au-delà de 50 posts par
    collecte (`osome/routes_social.py`), et quand l'analyse échoue (`tasks/social_tasks.py`), le post est enregistré
    ainsi. `reanalyze_neutral_loop` le reprend ensuite. L'Investo-mètre écarte ces lignes (drapeau `scored`) ; le pont
    Maslow écarte tout 0,0, vrai 0,0 compris. Politico-Meter, OSoME, `social_comparator` et `snapshot_tasks` ne sont pas
    vérifiés. Piste : sentiment `NULL` et statut « non analysé » à l'écriture, comme pour la presse (lot 7).
  - **T4, `/social` : le bouton « Actualiser » est proposé à un visiteur anonyme et reçoit 401** (`fetch-posts`, sous
    `@login_quota('job')`). C'est le même cas que S6 : masquer le bouton, ou afficher « connexion requise ».
  - Non retenus : les délais de clic sur la carte, le tableau de bord et OSoME viennent du parcours (un panneau ouvert
    par le clic précédent couvre le suivant). Les onglets de la carte, cliqués seuls, répondent.
  - Non vérifiés :
    - #275 : aucun événement SEP, ionosphère ou radiation n'était actif.
    - Le Kp de 0,0 publié par `/api/v1/sdr/calibration/status` (k_boulder 0,6) est plausible par temps calme. Mais le
      code lit aussi un Kp absent comme 0 (T2) : depuis l'extérieur, on ne peut pas les distinguer.
- **Captures.** Pages, réponses d'API et constats sont dans le dossier de travail de la session (passe 1). Ils ne sont
  pas versionnés : ils contiennent des textes d'articles de presse.

## 7. Journal du serveur (A18, 17/12/2026, 01:38 UTC) : lecture

- **Fenêtre** : 30 jours (17/11 → 17/12), 14 services. 7,2 millions de lignes lues, dont 816 057 avertissements et
  erreurs, regroupés en 4 065 types de messages. La synthèse (922 lignes) a été transmise par l'auteur. Le fichier
  complet masqué est sur le serveur (`references_202612/journal_alertes_20261217-0138.txt.gz`) et part avec la sauvegarde.
- **Rythme** : de 1 300 à 5 500 erreurs par jour, sans tendance sur le mois. Le journal ne montre ni dégradation ni
  amélioration récente.
- **Niveaux.** Celery range au niveau WARNING tout ce que les tâches écrivent par `print()`. Ainsi 183 237 lignes
  « [INFO] Nouvel article » comptent comme avertissements. Les comptes par niveau surestiment donc les avertissements
  réels.

### B2.1 Le pool de `geopol-worker` se renouvelle sans cesse

- **Mesure.** 19 170 fois en 30 jours, soit environ 640 par jour, Celery attend un nouveau processus du pool qui ne se
  déclare pas prêt (« Timed out waiting for UP message ») et le tue. On compte 21 118 arrêts `SIGKILL` dans ce service,
  dont environ 1 500 seulement viennent des limites dures. Le phénomène ne touche que `geopol-worker` (file `celery`,
  3 processus).
- **Délai en cause.** Celery attend 4 s (`worker_proc_alive_timeout`, valeur par défaut, non réglée dans
  `celery_app.py`).
- **Cause non établie.**
  - Hypothèse : la pression mémoire. Un processus créé par copie d'un parent dont une partie est dans le swap peut mettre
    plus de 4 s à démarrer.
  - A18 ne le prouve pas : il faudrait l'activité du swap heure par heure, en regard de ces arrêts.

### B2.2 L'application est recréée dans chaque nouveau processus

- **Mesure.** La bannière « GEOPOL ANALYTICS - System Initialization » (`Flask/init/core.py`) s'imprime à chaque
  création de l'application, une fois par processus, au premier appel de `_get_app()`. En 30 jours :

| Service | Créations | Par jour |
|---|---|---|
| `geopol-data-worker` | 5 213 | 174 |
| `geopol-worker` | 1 977 | 66 |
| `geopol-slow-worker` | 509 | 17 |
| `geopol-llm-worker` | 434 | 14 |
| `geopol-tradebot-worker` | 140 | 5 |

- **Coût par création.**
  - Selon un commentaire de `celery_app.py`, environ 4 minutes. Ce chiffre n'est pas mesuré.
  - Dans `geopol-data-worker`, une création sur quinze charge aussi XLM-RoBERTa (341 chargements).
- **Conséquence, à confirmer.** Si le chiffre de 4 minutes est juste, 174 créations par jour occupent près de 12 heures
  des 48 heures-processus quotidiennes de `geopol-data-worker`.
- **Rapprochement avec B1.2.** Le coût d'initialisation expliquerait que des tâches de quelques secondes atteignent leur
  limite :
  - tremblements de terre : médiane de 2,3 s, et pourtant 206 arrêts à 600 s ;
  - `omega-sweep` : 595 arrêts à 1 200 s pour environ 2 900 passages, soit 20 %. OMEGA est le cœur du système.
- **Mesure à faire** : la durée réelle de chaque création, entre la bannière et « [CELERY] App Flask créée », par
  processus (A20).
- **Mesuré par A20 (B2.7)** : l'hypothèse est fausse pour `geopol-data-worker` (6 s en médiane) ; la lenteur est
  propre à `geopol-worker`.

### B2.3 Le redémarrage de 04:00 interrompt des tâches

Chaque nuit à 04:00, le redémarrage des workers envoie SIGTERM aux tâches en cours. On en compte 124 dans
`geopol-data-worker` en 30 jours, et autant de traces dans `geopol-worker`. Avec `task_acks_late` et
`task_reject_on_worker_lost`, elles sont remises en file. Le coût est donc un passage perdu, pas une donnée perdue.
C'est la vraie nature des `WorkerLostError` d'A15 (correction en B1.2).

### B2.4 Défauts de code que le journal rend visibles

Chaque cause est vérifiée dans le code. La colonne « Moteurs » dit si une correction changerait une entrée d'OMEGA ou du
Trade-Bot : dans ce cas, elle se date dans l'audit des données et touche les deux moteurs de la même façon.

| Journal (30 j) | Cause dans le code | Effet | Moteurs |
|---|---|---|---|
| `[RESONANCE] media_volume` et `media_sentiment` : `invalid input syntax for type interval: "%s days"` (240 + 240) | `Flask/lib/omega_resonance.py` : `INTERVAL '%s days'`. Le traducteur de requêtes (`database_pg._translate`) ne remplace pas un `%s` placé entre apostrophes | Les deux séries de presse n'entrent jamais dans les corrélations `RESONATES_WITH` d'OMEGA | Oui |
| `[SANCTIONS] … get_sanctions_summary() got an unexpected keyword argument 'limit'` (180) | `security_governance/__init__.py` (`_aggregate_direct_connectors`) passe `limit` à toutes les sources ; la méthode d'OpenSanctions n'en prend pas | Le résumé des sanctions (`sec:sanctions:summary`) a 4 sources sur 5 ; OpenSanctions n'y entre jamais | Oui : le Trade-Bot, l'Oracle et le RAG lisent ce résumé |
| `[GDELT] Réponse non-JSON: Parentheses may only be used around OR'd statements.` (6 471) | `Flask/modules/economic/connectors/gdelt.py`, l. 504 : la requête par défaut met un seul terme entre parenthèses (`(lithium) AND (…)`), ce que GDELT refuse | Pas de mesure GDELT pour les matériaux sans requête dédiée | Oui (risques des matériaux) |
| `Statut 404 pour ds-045409` (30 864) | `Flask/eurostat/hybrid_connector.py` interroge le jeu Comext à l'adresse générale d'Eurostat, avec des dimensions d'un autre jeu (`geo`, `indic_et`, `stk_flow`). **Essai du 17/12** : l'adresse actuelle répond 404. `…/api/comext/dissemination/…` avec `reporter`, `partner`, `product`, `flow`, `indicators` et `sinceTimePeriod` répond 200, avec des valeurs (importations françaises de batteries lithium-ion depuis la Chine : 139,9 M€ en juin 2025). `lastTimePeriod` ne rend rien : le jeu déclare des périodes futures vides | Le repli Eurostat du commerce par produit n'a jamais fonctionné (déjà noté : lot V3 de l'audit des données) | Oui |
| `[BONDS] EurostatAPIClient init: … missing 1 required positional argument: 'cache_manager'` (120) | `Flask/tasks/scheduled_tasks.py`, l. 5068 : `EurostatAPIClient()` sans gestionnaire de cache | Le repli Eurostat des taux à 10 ans (FR, DE) ne tourne jamais quand la Banque de France manque | Oui, quand la Banque de France échoue |
| `[SKIP] RAG Indexer v2 (rag_indexer): 'RagEmbedder' object has no attribute '_can_load'` (369) | `Flask/modules/ia/__init__.py`, l. 120 : l'attribut n'existe pas. L'indexeur est pourtant installé juste avant ; seule la ligne de journal échoue | Message faux : le RAG est annoncé absent alors qu'il fonctionne (203 recherches FAISS « embedder=OK ») | Non |
| `Template archiviste_compare.html non trouvé: Could not build url for endpoint 'archiviste_v4_frontend.index'` (pendant A15) | `archiviste_compare.html` (deux copies) : le nom de route omet le blueprint parent (`archiviste_v4.archiviste_v4_frontend.index`) | La page de comparaison de l'Archiviste ne s'affiche pas ; A15 ne l'a pas vue (erreur attrapée) | Non |
| `Eurostat indisponible, utilisation estimations par défaut` (9 218) | `fluxStrategiques/indicators/trade_dependency.py`, l. 321 : le message date d'avant l'audit des données ; le code rend `ABSENT` | Message faux ; la donnée est honnête | Non |
| `[INFO] Nouvel article (ID: None)` (89 759, jusqu'au 15/12 10:34) | `Flask/rss_manager.py` : l'insertion tombe sur un lien déjà présent (`ON CONFLICT DO NOTHING`, `lastrowid` vide). Le lien a été inséré entre la vérification et l'insertion, par un autre passage | Aucun article perdu. Le message est faux, et l'analyse de sentiment a tourné pour rien sur un tiers des « nouveaux » articles. Cause de la concurrence à établir | Non |
| — (relevé en lisant le même code) | `Flask/rss_manager.py`, insertion : `sentiment_result.get('score', 0)`, `.get('type', 'neutral')`, `.get('confidence', 0.5)` ; `roberta_score` reçoit le score quel que soit le modèle | Repli chiffré dans une donnée stockée (règles 1 et 3), si l'analyse rend un résultat incomplet. Fréquence à mesurer | Oui, potentiellement |

### B2.5 Sources externes en échec : échecs déclarés, rien à corriger dans le code à court terme

- **Refus de débit.**
  - GDELT : 429 à 30 113 reprises.
  - OpenSky : 429 à chaque instantané (1 296 sur 1 296).
  - YouTube : quota quotidien dépassé chaque jour (11 650 sur 10 000).
- **Format ou contenu changé.**
  - Océan : 1 945 bouées listées, 0 fiche lue, à chaque passage.
  - AKShare `futures_zh_spot` : « Length mismatch », 1 821 fois.
  - Indicateurs de gouvernance de la Banque mondiale (`GOV_WGI_*`) : « The provided parameter value is not valid », de
    3 100 à 3 135 fois pour chacun des six. Non vérifié par essai : l'API n'a pas répondu depuis cet environnement.
- **Sources vides ou injoignables.**
  - FIRMS (jusqu'au 11/12), qualité de l'air, neige.
  - Foudre (blitzortung, 502 depuis le 29/11), AISStream (du 24/11 au 14/12), UCDP (du 12 au 16/12).
  - WHO, Nitter, aperçus Telegram (302), Twitter (pas de jeton).
  - Une trentaine de récepteurs KiwiSDR et OpenWebRX.
  - Le service local Open-WX (`:5580`) : erreur 500 sur les stations USGS, 2 694 fois.
- **Fournisseurs d'IA du DS_Agent** (373 fois, du 18/11 au 15/12) : le résumé du démon reste vide.
  - Le modèle gratuit d'OpenRouter est retiré (404 : « use this slug instead »).
  - Ollama Cloud demande des crédits (402).
  - Gemini est surchargé (503).
  - À régler avant de donner au moteur unique l'accès aux analyses du DS_Agent (décision de l'auteur du 17/12).
- **Cours.** Plusieurs symboles Yahoo sont sans cours :
  - `SH000300` et `SZ399001`, codes AKShare demandés à Yahoo par un module autre que l'archive (corrigée) ;
  - `CT=F` depuis le 10/12 ;
  - `QRVO`, `AII.TO`, `SOXX` (délais) ;
  - `COFFEE` et `SILVER`, demandés par le Trade-Bot pour une période de 6 mois.
- **FRED.** La série `TEDRATE` est arrêtée par la Fed depuis 2022.

### B2.6 Bruit

- Le cache sert des valeurs périmées (« HIT (stale) … age: 0 jours ») : environ 40 000 lignes de `geopol.service`.
- Les bannières d'initialisation et les avertissements de bibliothèques (`pkg_resources`, propriétés CSS ignorées).
- Les clés absentes des fournisseurs abandonnés (`ANTHROPIC_API_KEY`, `DEEPSEEK_API_KEY`) et `phi_agent`.

Ce bruit occupe une grande part du journal sans rien signaler.

### B2.7 Mesure des workers (A20, 17/12/2026, 23:25 UTC, avant le déploiement du lot 3)

Journal des 7 derniers jours des six workers, définition des unités, historique du swap (`sar`, 193 heures).

**La création de l'application est rapide partout, sauf dans `geopol-worker`.** Durée de la bannière à « Application
créée », par processus :

| Service | Créations en 7 j | Médiane | p90 | Max | Tuées avant la fin |
|---|---|---|---|---|---|
| `geopol-worker` (profil `worker`) | 558 | 62 s | 10,1 min | 18,2 min | 239 (43 %) |
| `geopol-data-worker` (profil `data`) | 1 251 | 6 s | 23 s | 12,4 min | 11 |
| `geopol-slow-worker` | 115 | 7 s | 14 s | 30 s | 0 |
| `geopol-llm-worker` | 125 | 17 s | 25 s | 44 s | 30 |
| `geopol-tradebot-worker` (profil `data`) | 40 | 18 s | 34 s | 68 s | 0 |

- **L'hypothèse de B2.2 est fausse pour `geopol-data-worker`.** Ses 179 créations par jour coûtent environ une
  demi-heure par jour, pas 12 heures. Le commentaire de `celery_app.py` (« ~4 min au 1er appel ») n'est vrai nulle part
  en médiane.
- **Le code n'explique pas `geopol-worker`.** Son profil charge moins de modules que le profil `data` (ni analyseurs, ni
  SDR, ni satellite, ni flux) : `Flask/app_factory.py`, `WORKER_PROFILES`. Il est pourtant dix fois plus lent en
  médiane, et cinquante fois au 90e centile. La cause est dans l'environnement du service.
- **Son environnement est un plafond de mémoire serré.** L'unité impose `MemoryHigh=1500M` et `MemoryMax=2000M`. A16
  l'avait mesuré à 1 999 Mo, plus 564 Mo de swap : le service vit contre son plafond. Au-delà de `MemoryHigh`, le noyau
  freine le service et le force à rendre de la mémoire. Les autres workers ont des plafonds de 3,5 à 8 Go.
- **Le swap de la machine n'explique pas les processus tués au démarrage.** Heure par heure, la corrélation entre la
  lecture du swap et ces processus vaut 0,10. Médiane du swap lu : 109 pages/s les heures sans processus tué, 186 les
  heures à 10 tués ou plus. Le lien est faible ; le plafond propre au service reste la piste. A22 lit les compteurs de
  freinage de chaque service pour trancher.

**Ce que cela coûte, dans `geopol-worker`, en 7 jours.**
- **La moitié des arrêts à la limite dure tombent pendant une création** : 237 sur environ 470.
- **OMEGA** (`omega-sweep`) : 114 passages tués.
  - 56 de ces passages portaient une création. La création y dure 304 s en médiane, et la tâche 10,2 min, contre
    232 s pour l'ensemble des passages.
  - 48 de ces 56 ont été tués avant même la fin de la création.
- **Autres tâches tuées pendant la création** : `check-alerts` 63 (limite de 300 s), stations météo 56,
  tremblements de terre 41, Safecast 21. Ce sont des tâches de quelques secondes.
- **Processus tués au démarrage** : 3 160 en 7 jours, tous depuis le 14/12 à 20:04 (2 le 11/12, aucun les 12 et 13/12).
  Ils arrivent en 16 rafales ; la plus longue en compte 963 de suite en 82 minutes, le 14/12 de 20:04 à 21:26.
  Pendant une rafale, aucun nouveau processus du pool ne démarre.

**Autres constats.**
- **Tâches courtes tuées sans création dans `geopol-data-worker`.**
  - `fetch_conflicts_snapshot` (médiane 3 s) : 23 fois ;
  - `fft_spectrum_scan` (médiane 19 s) : 55 fois ;
  - `batch_refresh_yfinance` (médiane 7 s) : 18 fois.

  Ce n'est pas l'initialisation : piste d'appels réseau sans délai ou d'attentes de verrou, à étudier tâche par tâche.
- **`build_homepage` (médiane 20 s) : 70 arrêts dans `geopol-worker`**, dont 3 seulement pendant une création.
- **`fetch_rss_auto` : 78 arrêts en 7 jours**, mais des passages réussis existent (médiane 25,1 min). A17 dira s'ils
  suivent le déploiement du lot 2 (réponse en B2.11 : les réussites finissent après la limite souple, un seul paquet
  traité).
- **`geopol-tradebot-worker` tourne avec le profil `data`** (`CELERY_WORKER_TYPE=data`).
- **La mémoire relevée par A20 n'est pas représentative.** A20 lit 8 390 Mo disponibles et 1 635 Mo de swap, mais
  7 minutes après le redémarrage de tous les services par le déploiement du lot 3 (23:18 UTC, voir B2.8). 36 minutes après ce redémarrage, A22
  relève 2 142 Mo disponibles et 4 914 Mo de swap, comme A16.
- **Le délai de 30 s du lot 3** ne suffira que si les processus démarrent en moins de 30 s. Sous un plafond qui freine,
  rien ne le garantit : le second passage d'A20 le dira.

### B2.8 Pression mémoire par service (A22, 17/12/2026, 23:54 UTC)

Compteurs du noyau de chaque groupe de contrôle, depuis le redémarrage de 23:18 UTC (36 minutes). Ce redémarrage est
le déploiement du lot 3 (#266), le 18/12/2026 à 00:18:17 heure de Paris, d'après la sauvegarde du déploiement
(`/var/backups/geopol-deploy/20261218-001817`, relevée par l'auteur) : A22 mesure donc le service avec le délai de
démarrage de 30 s. A20 (23:25 UTC) lit 7 jours de journal, dont 7 minutes après ce déploiement : c'est bien la mesure
« avant ». La fenêtre suit
donc un démarrage, avec le préchauffage des caches (`_prewarm_caches`, une douzaine de tâches lourdes dans les
4 premières minutes) et le chargement des modèles. Ce n'est pas une moyenne de la journée.

| Service | Mémoire | MemoryHigh / MemoryMax | Swap | Freinages (`high`) | Bloqué (full) depuis le démarrage | Bloqué, dernière minute |
|---|---|---|---|---|---|---|
| `geopol-worker` | 1 572 Mo | 1 573 / 2 097 Mo | 536 Mo | 301 339 | 43,3 % | 0,9 % |
| `geopol-data-worker` | 4 581 Mo | 4 295 / 5 369 Mo | 0 | 592 575 | 68,5 % | 93,2 % |
| `geopol-slow-worker` | 7 160 Mo | 7 340 / 8 389 Mo | 537 Mo | 2 483 | 0,1 % | 0 |
| `geopol-llm-worker` | 2 552 Mo | 3 985 / 4 719 Mo | 83 Mo | 68 | 0,1 % | 0 |
| `geopol-tradebot-worker` | 2 110 Mo | 3 221 / 3 670 Mo | 0 | 0 | 0 | 0 |
| `geopol-stream-worker` | 143 Mo | 682 / 839 Mo | 134 Mo | 0 | 0,1 % | 0 |
| `geopol` (site) | 2 249 Mo | sans plafond | 2 276 Mo | 0 | 0 | 0 |
| `geopol-bge-embed` (depuis 18 h) | 3 081 Mo | 3 670 / 4 194 Mo | 537 Mo | 2 285 | 0 | 0 |

- **Le freinage est confirmé et ne touche pas que `geopol-worker`.**
  - `geopol-worker` est à son plafond `MemoryHigh`. Il a passé 43 % du temps depuis son démarrage entièrement
    bloqué sur la mémoire.
  - `geopol-data-worker` dépasse le sien : bloqué 68,5 % du temps, et 93 % dans la dernière minute.
  - Dans un service bloqué, une tâche de quelques secondes peut atteindre sa limite de temps sans calculer :
    c'est le constat de B1.2 et B2.7.
- **La machine entière est saturée.**
  - Disponible : 2 142 Mo sur 24 031. Swap : 4 914 Mo.
  - Sur la dernière minute, la machine a passé 60 % de son temps bloquée sur la mémoire (PSI global, `full`).
- **Les plafonds dépassent la mémoire physique.**
  - Les `MemoryHigh` des sept services plafonnés font 24 766 Mo, et leurs `MemoryMax` 29 277 Mo, pour 24 031 Mo de
    mémoire. Il faut y ajouter le site, sans plafond (2 249 Mo + 2 276 Mo de swap), PostgreSQL et Redis.
  - Les services ne peuvent pas tous atteindre leur plafond en même temps. Relever celui de `geopol-worker`
    déplacerait la pression vers les autres : ce n'est pas un remède à lui seul.
- **Aucun arrêt par le noyau** (ni global, ni dans un service) : les plafonds freinent, ils ne tuent pas.
- **Cercle vicieux dans `geopol-worker` (déduit d'A20 et d'A22, non prouvé processus par processus).**
  1. Une tâche tuée à sa limite fait remplacer son processus.
  2. La première tâche du nouveau processus doit recréer l'application, sous freinage.
  3. Elle est souvent tuée avant la fin (43 %), et le cycle recommence.
- **Non vérifié.**
  - La moyenne sur une journée : relancer A22 l'après-midi, les compteurs partant du redémarrage de 04:00.
  - Les processus et les tâches qui tiennent la mémoire : A23 les échantillonne pendant 10 minutes.

### B2.9 Le lot 3 seul, puis la cause dans `geopol-worker` (A20, A22, A23 du 18/12/2026, 20:43–20:55 UTC)

Les services ont redémarré vers 20:37 UTC, soit six minutes avant les relevés, selon A22 ; c'est
vraisemblablement le déploiement du lot 4. La ligne « 12-18 » d'A20 couvre donc la journée sous le lot 3 seul, de
00:18 à environ 21:37, heure de Paris. A22 et A23 mesurent les services de 6 à 17 minutes après leur démarrage.
L'auteur a lancé la version d'A20 sans la section par période ; la ligne du 18/12 en tient lieu.

**Effet du lot 3** (délai de démarrage de 30 s) : **aucun processus tué au démarrage le 18/12**, contre 1 901, 649,
342 et 266 les quatre jours précédents. Les 12 et 13/12 n'en comptaient pas non plus : les rafales vont et viennent,
et une journée ne prouve rien. Les arrêts à la limite dure de `geopol-worker` ne baissent pas (59 le 18/12 sur
environ 21 h, contre 65 à 80 par jour), ni les créations de l'application (64). Ce n'était pas l'objet du lot 3.

**La cause, mesurée processus par processus (A23).**

| Processus de `geopol-worker` | Mémoire (dont swap) | Ce qu'il fait |
|---|---|---|
| parent | 92 Mo | distribue les tâches |
| enfant 1 | 1 363 à 1 390 Mo (320) | `omega_sweep`, 491 s (médiane des réussites : 206 s) |
| enfant 2 | 1 351 Mo (203) | rien pendant 10 minutes, sauf `build_homepage` (62 s ; médiane 18 s) |
| enfant 3, nouveau | 227 à 285 Mo | `fetch_earthquakes_snapshot` pendant plus de 586 s (médiane 2 s) : il crée l'application, à petite vitesse, puis il est tué à la limite de 600 s et remplacé |

- **Un enfant qui a créé l'application occupe environ 1,35 Go.** Le service est plafonné à 1 500 Mo
  (`MemoryHigh`) et 2 000 Mo (`MemoryMax`) : deux enfants chargés dépassent déjà le plafond, et le troisième ne peut
  que créer l'application sous freinage. C'est le cercle vicieux de B2.8, vu en direct.
- **Freinage pendant que deux tâches tournent** : 73,6 % du temps bloqué en moyenne, jusqu'à 97 %. Les tâches
  terminées, le blocage retombe à 0 en une minute. La mémoire reste à 1 572 Mo, tenue par des enfants qui ne font
  rien.
- **Dès son démarrage, le service est freiné** : 79 % du temps bloqué depuis le redémarrage (A22). Les autres services,
  frais, ne le sont pas encore ; la machine dispose alors de 11,9 Go.
- **`geopol-data-worker`, à froid, tient sous son plafond** : 2 enfants d'environ 1,5 Go, 3,2 Go en tout, aucun
  freinage. Le 17/12, 36 minutes après un démarrage, il était à 4,6 Go et bloqué 68 % du temps : ses enfants
  grossissent avec le temps. `geopol-slow-worker` et `geopol-llm-worker` n'avaient pas encore chargé leurs modèles
  (moins de 100 Mo) ; le RAG (environ 7 Go) se charge à la première tâche.

**Remède proposé (C1, décision de l'auteur) : un seul processus enfant pour `geopol-worker`.**
- **La charge le permet.** La file `celery` reçoit 18 entrées du planificateur, environ 7 heures de calcul par jour
  aux durées médianes d'A20 (OMEGA : 96 passages de 206 s ; accueil : 144 de 18 s), soit 30 % d'un processus. Ces
  durées sont mesurées sous freinage : sans lui, elles seront plus courtes.
- **La mémoire le permet.** Un enfant chargé (1,35 Go) et le parent tiennent sous le plafond de 1 500 Mo.
- **OMEGA peut attendre une tâche longue** (vent, 350 s ; théorie des jeux, 287 s ; 4 fois par jour chacune), mais
  moins que son délai d'expiration de 900 s.
- **Mise en œuvre.** C1 lit la commande de lancement actuelle et remplace `--concurrency` dans un fichier de réglage
  à part (`zz-concurrence-audit.conf`). Sans argument, elle n'affiche qu'un aperçu ; elle ne redémarre rien
  d'elle-même ; on revient en arrière en supprimant ce fichier.
- **Appliquée le 19/12/2026 à 00:40:47, heure de Paris** (décision de l'auteur). Après le redémarrage, `geopol-worker`
  compte un seul processus enfant. C1 est datée dans le tableau des bascules de l'audit des données, avec les lots 1
  à 4. OMEGA devrait tourner sans freinage et être moins souvent tué : ses sorties, lues par les deux moteurs du
  Trade-Bot, seraient plus fraîches. La méthode ne change pas.
- **Dates des déploiements** (dossiers `/var/backups/geopol-deploy`, relevés par l'auteur le 19/12) :
  - lots 1 et 2 : 17/12 à 03:11:02 ;
  - lot 3 : 18/12 à 00:18:17 ;
  - lot 4 : 18/12 à 21:35:31.

  La collecte par paquets (lot 2) tourne donc depuis le 17/12. Le pic de 12 236 articles ce jour-là (A19, § 8) en est
  très probablement l'effet. A17 (B2.11) ne le confirme pas : il couvre les dernières 24 heures, pas le 17/12.
- **Pour `geopol-data-worker`, qui grossit avec le temps** : recycler un enfant au-delà d'un seuil de mémoire
  (`worker_max_memory_per_child`), réglé pour ce seul profil. Le profil `data` est aussi celui de
  `geopol-tradebot-worker`. Une création coûte 6 s dans ce service. Proposition pour le lot 5.

### B2.10 Effet de C1, et `geopol-data-worker` (A20, A22, A23 du 20/12/2026, 02:57–03:09 UTC)

A20 compte par période, la dernière allant de C1 (19/12, 00:37) au relevé (20/12, 03:55), soit 27,3 h. A22 couvre les
24 heures depuis le redémarrage quotidien. A23 a croisé le redémarrage de 04:00 (03:00:26 UTC) : les compteurs y
repartent de zéro (deltas négatifs), et l'on voit les services redémarrer.

**C1 règle `geopol-worker`.**

| `geopol-worker`, par 24 h | Avant C1 (périodes du 13 au 19/12) | Sous C1 (27,3 h) |
|---|---|---|
| Arrêts à la limite dure | 49 à 89 | **1** |
| Créations de l'application (médiane) | 63 à 123 (22 à 248 s) | **9 (14 s)** |
| Passages d'OMEGA réussis / tués | 65 à 97 / 0 à 30 | **97 / 0** |

- **OMEGA aboutit à chaque passage prévu** (96 par jour). La médiane de ses réussites sur 7 jours tombe à 112 s.
- **Freinage** : 722 freinages en 24 h et 0,0 % du temps bloqué (A22), contre 301 339 freinages en 36 minutes le 17/12.
- **Le service se contente d'un enfant** de 1 054 Mo, dont 463 de swap, plus le parent.

**`geopol-data-worker` reste freiné, et la collecte RSS en est la cause principale.**
- **Freinage.** Bloqué 28,8 % des dernières 24 heures (A22). Pic de 4 665 Mo pour un plafond de 4 295 Mo, et
  48,7 millions de freinages.
- **Arrêts.** 47 arrêts à la limite dure par 24 h sous C1, contre 32 à 52 avant : rien ne change ici.
- **Ce que montre A23.** Après le redémarrage de 04:00, l'enfant qui exécute `fetch_rss_auto` passe de 1,1 à 3,4 Go
  en une minute et y reste. Le service atteint son plafond deux minutes après le démarrage. Avant le redémarrage, un
  enfant oisif tenait 2 078 Mo.
- **La collecte reste tuée.** `fetch_rss_auto` compte 77 arrêts à la limite dure en 7 jours, et ses réussites durent
  26,5 min en médiane, près de la limite dure de 30 min. Le lot 2, déployé le 17/12, n'a pas réduit ces arrêts :
  le journal le confirme (B2.11).
- **Ce que le recyclage du lot 5 change.** Il remplace un enfant au-delà de 2 Go après sa tâche, comme l'enfant
  oisif de 2 078 Mo. Il n'empêche pas l'enfant de la collecte de monter à 3,4 Go pendant son passage.

**Ailleurs.**
- **`geopol-llm-worker`** : pic de 4 277 Mo pour un plafond de 3 985 Mo, bloqué 3,3 % du temps.
- **Le site (`geopol`)** : 4 260 Mo, plus 3 854 Mo de swap, et 2,4 millions de défauts majeurs en 30 heures. Il est
  sans plafond, donc jamais freiné, mais ses pages relisent le swap.
- **La machine** : 3,7 Go disponibles, 7,2 Go de swap sur 9,2.

### B2.11 Lots 1 et 2 sur le serveur, et le journal de la collecte RSS (A17 du 20/12/2026, 02:57 UTC)

Code déployé : `dafb727` (lot 4). Le lot 2 tourne depuis le 17/12, 03:11 (heure de Paris).

**Lot 1 : conforme.**
- Plus de déclencheur `rag_trg_*`, ni de fonction `fn_rag_enqueue`, ni de table `rag_reindex_queue`. La base pèse
  6 061 Mo.
- Les trois pages répondent 404, 404 et 501, chacune avec un message.
- Un visiteur ne voit plus, des réglages des courriels, que `enabled`.
- INSEE : relevé avant 19:00, aucune ligne. À refaire après 19:05.

**Lot 2 : la collecte reste tuée.** Journal de `geopol-data-worker` du 19/12, 04:25, au 20/12, 04:09 (heure de
Paris) :
- **12 passages terminés** entre le 19/12, 04:30, et le 20/12, 02:35. **10 tués** à la limite dure de 1 800 s.
- **Les 2 autres** (06:29 et 02:35) finissent 3 minutes après la limite souple de 1 500 s, avec **un seul paquet
  traité** : 64 flux sur 758 et sur 755.
- **Téléchargement d'un paquet de 64 flux** : 8 à 40 s le plus souvent, mais 140 et 498 s une fois chacun.
- **Traitement des articles d'un paquet** : de 65 à 1 674 s. Par exemple 104, 110, 115, 133, 134, 337, 390, 407, 523,
  1 534 et 1 674 s.
- **Passages tués sans aucun paquet consigné** : 4 sur les 9 que l'extrait couvre en entier (10:30, 14:32, 22:31,
  00:35). Leur premier paquet n'a pas fini en 30 minutes. Le passage tué à 04:30 a commencé avant le début de
  l'extrait.
- **Après le redémarrage de 04:00**, quatre paquets en 8 minutes environ (traitement de 65 à 150 s). La suite du
  passage n'est pas dans l'extrait.

**Causes, établies dans le code.**
- **Le budget est contrôlé entre deux paquets seulement.** Un paquet commencé avant 1 100 s n'est borné par rien.
  Exemple : le 19/12, un quatrième paquet commence vers 16:07, 6 minutes après le début du passage. Il n'a pas
  fini à 16:30, quand le passage est tué.
- **La limite souple est avalée article par article.** `SoftTimeLimitExceeded` est une `Exception`. Le `except
  Exception` de l'analyse de sentiment, de `save_article` et de `process_article` la prend pour l'échec d'un article,
  et le passage continue. A18 comptait 187 « Erreur RoBERTa: SoftTimeLimitExceeded() » en 30 jours.
- **Défaut du lot 2, que j'ai introduit.** Le lot 2 supposait qu'un dernier paquet tenait sous la limite souple, en
  ne comptant que son téléchargement (200 s au plus). Le temps de traitement des articles n'était pas mesuré : il
  dépasse à lui seul la limite souple.

**Pourquoi un paquet prend 65 s ou 28 minutes : non établi.** Deux pistes, que le journal ne permet pas de
départager :
- le freinage du service (B2.10 : bloqué 28,8 % du temps, l'enfant de la collecte à 3,4 Go) ;
- le nombre d'articles neufs du paquet, chacun passant par RoBERTa. Les flux les plus anciens passent d'abord ; un
  paquet de flux non lus depuis longtemps en apporte beaucoup.

**Correction : lot 5** (§ 6), échéance par article et limite souple respectée.

**Risque qui reste.** L'échéance ne borne pas le téléchargement. Un paquet commencé juste avant 1 100 s, dont le
téléchargement prendrait 498 s comme le 19/12 à 20:31, atteindrait la limite souple pendant le téléchargement. La tâche
répondrait alors par un échec déclaré (`success: False`), mais `ThreadPoolExecutor` laisse finir les téléchargements
déjà en file : la limite dure reste possible dans ce cas.

## 8. Santé des flux et volumes quotidiens (A19, 17/12/2026, 23:23 UTC) : lecture

- **Flux.** 952 flux dans la liste, 808 actifs. Parmi les actifs :
  - 747 répondent normalement, 51 sont en quarantaine, 10 dégradés ;
  - 52 des 61 flux en difficulté sont refusés par leur site (`blocked` : 403, protection anti-robots). Ces refus sont
    respectés, sans contournement ;
  - 39 n'ont jamais été lus avec succès, dont Carnegie, RAND, Chatham House, ISW, ACLED (Cloudflare), The Economist et
    deux adresses `rsshub.app` ;
  - 156 (19 %) sont lus correctement mais n'ont publié aucun article neuf depuis 30 jours. Ils coûtent un
    téléchargement à chaque passage sans rien apporter. `rss_health` ne les signale comme muets qu'à 90 jours.
- **Couverture de la collecte.** Presque tous les flux actifs ont été lus avec succès dans les 48 h qui précèdent le
  relevé (US 261 sur 283, FR 189 sur 201, CN 66 sur 68).
  - Si le lot 2 n'était pas encore déployé, des passages tués à leur limite (B1.1) atteignaient donc quand même
    l'essentiel des flux en deux jours.
  - S'il l'était, c'est en partie son effet. Le lot 2 est déployé depuis le 17/12, 03:11 (heure de Paris,
    sauvegarde du déploiement) : la fenêtre de 48 h d'A19 en couvre environ 21.
  - 35 flux actifs n'ont pas de pays d'édition.
- **Volumes.** 411 067 articles en 60 jours, environ 6 100 par jour sur le dernier mois, sans tendance. Quelques jours
  isolés montent fort : 19 002 le 22/10, 13 511 le 02/12, 12 236 le 17/12. Le 21/11 est très bas (1 208).
  - **Recoupement avec A18.** La base compte 183 013 articles entrés du 17/11 au 16/12. Le journal comptait 183 237
    « Nouvel article (ID: n) » sur la même période : l'écart est de 0,1 %. Les 89 759 « ID: None » n'ont donc rien
    inséré, ce qui confirme par la mesure la lecture de B2.4.
  - Le 17/12 (12 236 articles) est presque entier sous le lot 2, déployé à 03:11. Que le pic en soit l'effet n'est
    pas établi.
- **Sentiment : la colonne ne mesure rien.** A19 donne « 100 % des articles avec sentiment » chaque jour. Le chiffre
  est vide de sens : `save_article` écrit toujours un type, `neutral` à défaut d'analyse (§ 6, lot 3, « Laissé tel
  quel »). La part réellement analysée se lit par modèle d'analyse (`analysis_model`, `deferred` = non analysé) :
  c'est l'objet d'A21.
- **Thèmes.** De 36 à 47 % des articles reçoivent au moins un thème, de façon stable sur 60 jours. Aucune rupture le
  15/12, date où cessent les « ID: None ».
- **Composition du corpus par pays d'édition** (semaines complètes, novembre et décembre) :
  - FR et US font chacun 10 000 à 12 800 articles par semaine ; ensemble, près de la moitié du corpus ;
  - RU, environ 6 300 par semaine avec 37 flux ; CN, environ 3 800 avec 68 flux ;
  - QA, environ 2 200 par semaine avec 3 flux seulement.

  Toute part de presse par pays dépend donc de quelques flux très prolifiques ; à garder en tête pour l'analyse de la
  presse (B3). Quelques pays n'ont qu'un flux irrégulier : VA, OM et IR publient une semaine sur deux. Un flux letton
  est apparu la semaine du 07/12.
- **Messages sociaux.** Volumes stables sur 60 jours, par jour : Bluesky ~1 550, Mastodon ~1 250, VKontakte ~870,
  Telegram ~300, YouTube ~220 (malgré le quota épuisé, A18), Weibo ~30, Hacker News ~15, think tanks ~5. Aucune rupture.
- **Heure du serveur.** Le relevé de 23:23 UTC compte déjà des messages au 18/12. Les dates des tables sont en heure de
  Paris (UTC+1), ce qui confirme B1.4.

## 9. Audit de l'Archiviste du 20/12/2026 : vérification dans le code

L'auteur a fait auditer l'Archiviste le 20/12 par un autre agent (document « ARCHIVISTE v4 — audit module,
intégration, fonctionnel », copié tel quel dans `Flask/archiviste_v4/AUDIT_ARCHIVISTE_2026-12-20.md`), à la suite de son comportement erratique de recherche dans les sources. Chaque constat est
vérifié ici par lecture du code et, quand c'est possible, par un essai. Rien n'est corrigé : les défauts confirmés
touchent les entrées d'OMEGA, de l'Investo-mètre et de l'Oracle, et attendent le redémarrage.

### Constats de l'audit

| Constat | Vérification | Verdict |
|---|---|---|
| A1 : deux bases, `core/database.py` lirait `archiviste.db` | `database.py:141` lit `instance/archiviste_v4.db` à la racine, comme tous les autres lecteurs : rapports, RAG, Trade-Bot, et OMEGA par le dossier `instance` de l'application, qui est aussi la racine (essayé). `config.DB_PATH`, chemin relatif, n'a aucun lecteur, pas plus que l'entrée `archiviste` de `get_all_database_paths`. La base vide de `Flask/instance` (A15) n'est écrite par aucun code actuel ; son origine n'est pas établie | Faux dans sa cause : une seule base en service. Deux lignes de code mort |
| A2 : `geopol_fold` non maîtrisée | Définie (`fold_text`), enregistrée à chaque connexion, déterministe ; « pétrole » et « petrole » donnent la même forme (essai) | Faux. Le défaut est son coût et ses échecs avalés (R2) |
| A3 : pas de dédoublon par empreinte à l'ingestion | `provenance_by_sha256` est appelée à l'ingestion (`document_ingester.py:537`). `document_content` porte `UNIQUE(source_file, page, section_title)` avec `INSERT OR REPLACE` : une réingestion remplace. Seul un même PDF renommé, ingéré sans provenance, ferait doublon | Faux pour l'essentiel |
| A4 : cache en mémoire seul, deux couches non synchronisées | `AdaptiveCache` garde, par processus du site, les analyses de périodes ; il ne touche pas `archiviste:tq:*` | Vrai pour la mémoire par processus ; aucun défaut de justesse |
| A5 : la santé se dit `archiviste_v5`, version `5.1.0` | Vrai (`api_routes.py:515`). Le code nomme lui-même la tâche de pré-calcul « ARCHIVISTE V5 » | Vrai, mineur : aucune donnée en dépend |
| A6 et F1 : SQL brut ; source en échec silencieuse | `days` est converti en entier et borné à 365 avant la requête : pas d'injection. Une source en échec est journalisée et rend une liste vide, sans que la réponse le dise (règle 4) | Vrai pour l'échec silencieux |
| B1 : Archiviste absent des workers | Vrai, et plus grave que décrit (R1) | Vrai |
| B2 : pré-calcul par `test_client`, 0,5 s entre deux requêtes | Vrai : 32 requêtes, soit 16 s d'attente. L'audit dit 25 requêtes « toutes les 6 min » : le planificateur le lance 4 fois par jour, à :45 toutes les 6 heures | Vrai, chiffres corrigés |
| B3 : `reclassify_sections` sans garde de version | Gardé par `PRAGMA user_version` (version 2 des détecteurs) | Faux. Un autre défaut s'y trouve (R3) |
| B4 : double écriture Redis et Tier-2 | C'est le cache commun du logiciel (`redis_set`). Le Tier-2 refuse une donnée de plus de trois durées de vie. Aucune divergence établie | Non établi |
| B5 : aucun test d'intégration | Vrai : aucun test ne vérifie que la route existe dans le service qui l'appelle. C'est ce qui aurait attrapé B1 | Vrai |

### Ce que la vérification ajoute

**R1. Le contexte temporel de l'Archiviste n'atteint pas ses consommateurs.**
- **La route n'existe que dans le site.** Le blueprint de l'Archiviste n'est enregistré que dans le site (`app_factory.py`, bloc `if not _is_worker`).
- **Ses appelants tournent dans des workers.** Le pré-calcul tourne dans `geopol-data-worker`. Le secours de `temporal_helper` sert l'Investo-mètre, l'Oracle et les rapports, dans `geopol-llm-worker`. Tous deux appellent la route par `test_client` : dans un worker, la réponse est 404, et le code ne journalise rien quand la réponse n'est pas 200.
- **Le pré-calcul se déclare réussi** (« 0 computed ») sans avoir rien calculé.
- **Recoupements dans le journal (A18, 30 jours).**
  - Aucune ligne `[TEMPORAL]` dans aucun service : la route ne s'exécute jamais dans un worker.
  - 2 320 « EXPIRED archiviste:tq » dans `geopol-data-worker`.
  - 267 « Fallback failed … application context » dans `geopol-llm-worker`.
  - Des clés jusqu'à 100 jours d'âge.
- **Conséquence pour les moteurs.** L'Investo-mètre, l'Oracle et les rapports ne reçoivent ce contexte que si une personne a lancé la même requête depuis le site dans les 6 heures. Pour les requêtes du pré-calcul, cela n'arrive en pratique jamais. Le contexte manque, et rien ne le dit.

**R2. Les 130 « user-defined function raised exception » viennent d'OMEGA, et l'échec est avalé.**
- **Ce sont des recherches d'OMEGA.** Les erreurs sont toutes dans `geopol-worker`. OMEGA y cherche des précédents documentaires (`omega_engine._search_precedent_documents`), par un balayage plein texte : `geopol_fold(text_content) LIKE`, une fonction Python appelée sur chaque section.
- **Essai : le type de l'exception se perd.** Toute exception levée dans `geopol_fold`, y compris la limite souple de Celery tombée pendant l'appel, sort sous ce message exact, sans son type.
- **L'échec passe pour une absence.** `search_documents` avale l'erreur et rend une liste vide. OMEGA continue sans précédent documentaire, comme s'il n'en existait aucun : une absence prise pour une mesure (règles 1 et 4).
- **Pourquoi la limite souple tombe là.**
  - `omega_sweep` a atteint sa limite souple 677 fois en 30 jours (A18).
  - Un balayage de 321 858 sections prend environ 11 s sur une machine ni freinée ni en swap (essai local, sections de
    2,2 Ko). 321 858 est le plus grand identifiant de section relevé par A21 ; A24 donne le compte exact et le temps
    réel sur le serveur.
  - Avant C1, `geopol-worker` était bloqué 43 % du temps.
- **Hypothèse forte, non établie.** A24 la tranche : les erreurs suivent-elles une limite souple de quelques secondes, et en reste-t-il depuis C1 ?

**R3. La reclassification des sections est tout ou rien.**
- **Le défaut.** `reclassify_sections` lit toutes les sections en mémoire d'un coup : la base pèse 304 Mo (A21). Elle les met à jour dans une seule transaction, validée à la fin avec la version. Interrompue, par exemple à la limite souple de 540 s, que le pré-calcul avale (`except Exception`), elle est entièrement annulée, et recommence au passage suivant.
- **Qu'elle tourne n'est pas établi.** A18 ne montre aucun « Reclassement des sections: ». A24 lit `user_version` : 2 veut dire qu'elle a abouti.
- **Le pré-calcul atteint sa limite souple à presque chaque passage** : 122 fois en 30 jours, pour 4 passages par jour. Ses requêtes échouent en 404 en quelques millisecondes : ce qui prend 540 s n'est pas établi. A24 donne la suite des lignes du journal de ses derniers passages.

### Mesures du serveur (A24, 20/12/2026, 03:54 UTC)

- **Base.** Une seule base en service : `instance/archiviste_v4.db`, 304,7 Mo, 81 111 sections (texte moyen de 2 441
  caractères), ingérées du 17/08 au 19/12. Le 321 858 d'A21 était le plus grand identifiant : les remplacements à la
  réingestion consomment des identifiants. La base de `Flask/instance` date du 21/03/2026 et ne contient aucune ligne.
- **R3 confirmé : la reclassification n'a jamais abouti.** `PRAGMA user_version` vaut 0 pour une version 2 attendue.
  - Chaque passage du pré-calcul consigne « Reclassement des sections: SoftTimeLimitExceeded() » à 540 s, ou finit tué
    à 600 s.
  - Les sections gardent donc les classes des anciens détecteurs, ceux qui ignoraient les accents et classaient par
    sous-chaîne. Or OMEGA filtre ses recherches de précédents sur ces classes.
- **R1 confirmé.** Aucune clé `archiviste:tq:*` dans Redis. Le Tier-2 en garde 62, dont la plus récente a 73 heures :
  au-delà de trois durées de vie, les lecteurs les refusent. Le pré-calcul répond pourtant `success: True` avec
  `computed: 0`. `[TQ:HELPER]` échoue 74 fois en 7 jours.
- **Défaut de plus.** La requête des personnalités du pré-calcul échoue à chaque passage : « cannot import name
  'db_manager' from 'Flask.database_pg' ».
- **R2 : l'hypothèse tient, le lien par processus n'est pas établi.**
  - 26 erreurs « user-defined function raised exception » en 7 jours. 25 sont antérieures à C1. La 26ᵉ, à 00:37:31,
    précède le redémarrage de 00:40:47 : aucune depuis que C1 s'applique.
  - 11 erreurs suivent de 5 s au plus une limite souple de `geopol-worker`, 25 de 10 min au plus. Mais le service avait
    alors trois enfants : la limite souple peut avoir frappé un autre enfant.
  - Un balayage plein texte réel prend 2,2 s (« petrole », 1 848 sections), mesure prise hors freinage.

### Corrections proposées, pour la remise en service

Faites au lot 6 (§ 6), le 20/12, sur décision de l'auteur : 1, 2 (sans FTS5 ni colonne repliée : le balayage mesuré
prend 2,2 s), 3, 4 et l'étiquette de 5 ; le code mort d'A1 reste.

Toutes changent ce que reçoivent OMEGA, l'Investo-mètre ou l'Oracle, sauf A5 et le code mort d'A1. Chacune se date
dans l'audit des données et touche les deux moteurs du Trade-Bot de la même façon.

1. **Appel direct au lieu de `test_client`** (B1, B2, R1).
   - Extraire le calcul de `/temporal-query` dans une fonction de service, que la route enveloppe.
   - Le pré-calcul et `temporal_helper` l'appellent directement : plus de dépendance au blueprint, plus de 404 silencieux.
   - Test d'abord : la fonction est disponible dans les profils `data` et `llm`. Il échoue aujourd'hui (B5).
2. **Recherche plein texte bornée et déclarée** (R2).
   - `SoftTimeLimitExceeded` traverse `search_documents`, comme pour la collecte RSS (lot 5).
   - Un échec est rendu comme tel, distinct de « aucun précédent ».
   - Le coût se réduit sans fonction Python par ligne : une colonne de texte replié remplie à l'ingestion, ou FTS5. FTS5 est intégré à SQLite, avec `remove_diacritics` ; il fonctionne en local (SQLite 3.45.1), sa présence sur le serveur reste à vérifier.
3. **Reclassification par lots validés**, reprise là où elle s'est arrêtée (R3).
4. **Sources en échec déclarées par `/temporal-query`** : `source_errors`, `partial` (A6, F1).
5. **Étiquette de santé** (A5), et retrait du code mort d'A1.

## 10. Ce qui n'est pas vérifié

- Tout ce qui dépend des données du serveur, avant la réception d'A15.
- Archiviste (§ 9) : R1 et R3 sont confirmés par A24. Pour R2, la disparition des erreurs depuis C1 est mesurée ; le
  lien avec la limite souple, processus par processus, ne l'est pas. L'origine de la base vide de `Flask/instance`
  (21/03/2026) n'est pas établie.
- A18 et A20 (§ 7) : la durée des créations de l'application est mesurée (B2.7). Le freinage de `geopol-worker` par son
  plafond de mémoire reste une hypothèse tant qu'A22 ne l'a pas lu.
- Les défauts de B2.4 sont établis dans le code. Le lot 3 (§ 6) corrige ceux qui ne touchent pas les moteurs ; les autres attendent le redémarrage.
- L'effet du délai de 30 s sur les processus du pool : à compter dans le journal après le déploiement.
- L'échéance de la collecte RSS (lot 5) est prouvée avec des doublures (horloge, téléchargements, base) : son effet
  sur le serveur reste à lire dans le journal, ligne « arrêt au milieu du paquet (échéance) » et bilan « réussi … »
  avant 1 500 s. Le temps de traitement par article, et donc la part des flux lus par passage, n'est pas mesuré.
- Le relevé local des pages se fait sans base PostgreSQL ni données. Les erreurs liées aux données locales absentes
  sont écartées : par exemple, la table `pm_countries` du Politico-Meter manque en local.
- Les appels des pages construits par concaténation de variables ne sont pas tous reconnus par la recherche de chemins :
  F2 peut être incomplet.
- La liste des fichiers jamais servis ne tient pas compte d'un chargement par une route qui lirait un fichier par son
  nom sans `render_template` ni balise `<script>`.
