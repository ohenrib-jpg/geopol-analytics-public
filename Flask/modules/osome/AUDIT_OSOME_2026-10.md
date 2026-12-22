# Module /osome — audit, relevé des corrections et axes d'amélioration

*Octobre 2026 · page https://geopolanalytics.fr/osome · gabarit `templates/osome_dashboard.html` · rendu `static/js/osome_constellation.js` · API `Flask/modules/osome/`*

Ce document suit les quatre étapes demandées : **1. audit**, **2. relevé des corrections**, **3. axes d'amélioration**, puis **4. implémentation** de ce qui sera choisi (la partie 4 attend tes décisions : voir « Choix à valider »). Rien n'a été modifié dans le code pour cet audit : seules la documentation et deux captures sont ajoutées.

**Méthode.** Reproduction dans Chromium (banc d'essai local, vraies pages, données de production en lecture seule) avec mesures dans le temps ; deux relectures de code indépendantes (front, pipeline) ; recoupement de chaque conclusion avec les API publiques de production. Chaque constat est marqué **mesuré** (observé), **code** (confirmé à la lecture) ou **hypothèse** (à vérifier sur le serveur : partie 5).

---

## 0. En bref

| Symptôme | Cause | Statut |
|---|---|---|
| Le graphe de `/osome` apparaît, dézoome, disparaît | La simulation n'a aucun rappel vers le centre : ~220 petites cascades sans lien se repoussent sans fin ; la caméra se cadre une seule fois, trop tôt, puis le nuage la dépasse ; une force de regroupement non décroissante achève de vider le centre | **Reproduit** et correctif validé sur une copie |
| Les compteurs n'évoluent pas | Quatre causes cumulées : plafonds fixes (800 nœuds / 400 liens) ; **trou d'analyse du 4 au 9 septembre** (posts récupérés après coup, jamais analysés) ; rythme de détection en baisse depuis août ; badge et horaires **codés en dur** (« 2 h » affiché, 4 h réel) | Trou et plafonds **mesurés** ; baisse : cause à confirmer |
| Les correctifs OSoME de la PR #22 ne marchent pas tous en production | Les routes `/api/osome/*` existent en **trois exemplaires** et c'est le plus ancien qui répond : `persist`, `max_nodes`, la réduction par cascades et l'envoi unique des nœuds sont **inactifs** | **Mesuré** en production (voir 1.3) |
| (non signalé) Faille d'injection HTML | L'info-bulle des nœuds insère le nom d'auteur d'un post, non échappé | **Code** : à corriger en priorité |

---

## 1. Audit

### 1.1 Affichage de `/osome` : le graphe qui disparaît

Mesure dans le banc d'essai (568 nœuds, 347 liens, données de production du 4 octobre), position de la caméra et rayon du nuage dans le temps :

| Temps | Rayon du nuage (nœud le plus éloigné) | Distance de la caméra |
|---|---|---|
| 3 s | 342 | 1067 |
| 5 s | 610 | 1252 (cadrage unique, `zoomToFit`) |
| 12 s | 973 | 1252 |
| 16 s et après | **1083** (stable) | 1252 |

Le module se cadre vers 5 s sur un nuage de rayon ~610, qui continue de grossir jusqu'à 1083 : la majorité des nœuds sort du champ, le reste est minuscule (captures `SNAPSHOOTS/audit-osome-2026-10/avant_module_osome_4_instants.jpg`). Sur un poste avec GPU la simulation va plus vite, le cadrage tombe encore plus tôt : l'effet « apparaît, dézoome, disparaît » est plus net.

Pourquoi `/osome` et pas le dashboard : le dashboard monte le même moteur **avec des réglages** (rappel vers le centre `gravity` 0,08, répulsion −40, nœuds ×3,2, marge de cadrage 24) ajoutés lors de la correction du centre vide ; `/osome` utilise les valeurs par défaut (aucun rappel, répulsion −60), dont le commit `ad40cea` avait déjà diagnostiqué les effets.

**Essai de correctif (copie du moteur, dépôt intact) :** rappel vers le centre par défaut + recadrage de la caméra à l'**arrêt** de la simulation (au lieu d'un minuteur fixe à 3,2 s). Résultat mesuré : rayon stable à **386** (au lieu de 1083), caméra à 1069, le nuage reste cadré (`apres_candidat_module_osome.jpg`). Les nœuds y sont encore petits : l'échelle des nœuds du module (×1) devra rejoindre celle du dashboard.

### 1.2 Compteurs : la chaîne de collecte à l'affichage

| Étape | Où | Rythme réel | Stockage |
|---|---|---|---|
| Collecte | `fetch_social_auto` (`Flask/celery_app.py:336`) | **toutes les 4 h** à hh:05 (heure de Paris), file `data`, expire 4 h | `social_posts`, enregistré **après** la collecte complète |
| Analyse de propagation | `analyze_propagation` (`celery_app.py:350`) | **4 fois par jour** : 01:30, 07:30, 13:30, 19:30 (Paris) | `social_propagation` |
| Surveillance | `build_osome_cache` + `_auto_heal_propagation` | toutes les 2 h à :50 ; relance l'analyse seulement si le suivi d'avancement a plus de 8 h | clés Redis `osome:*` |
| API | `Flask/modules/osome/routes.py` | calcul en direct à chaque appel (aucun cache) | lit `social_propagation`, fenêtre sur `pub_date` |

**Mesures sur la production (lecture seule) :**

- Collecte stable : **~4 500 posts par jour**, dernier post collecté à 18h52 UTC un jour où il est 20h19 UTC : la collecte tourne.
- Cascades détectées, par période (API `cascade-patterns`, `days` = 4, 7, 10, 14, 21, 25, 30, 45) : environ **144 par jour fin août**, ~80 par jour mi-septembre, ~45 à 50 par jour fin septembre-début octobre : **une baisse de plus des deux tiers** alors que la collecte ne baisse pas.
- **Aucune cascade entre le 4 et le 9 septembre** : le total sur 25 jours (1 571) est identique à celui sur 30 jours. C'est la période de panne dont les >55 000 posts ont été récupérés par script. Les posts sont en base (4 400 à 5 100 par jour), mais **aucun n'a été analysé**.
- Le réseau 30 jours est plafonné **à 800 nœuds pile** ; la densité affichée (« 0,611 ») est calculée `liens ÷ nœuds`, pas une densité de graphe.

### 1.3 Rectificatif : ce qui répond en production

`Flask/app_factory.py:192-193` enregistre `init_osome` avant `init_social` ; les deux (ainsi que `Flask/routes_osome.py`, ancien) déclarent `POST /api/osome/network`. Werkzeug garde la **première** règle : celle de `Flask/modules/osome/routes.py`. Les correctifs de la PR #22 (commits `171e736` et `ad40cea`) ont été faits dans la copie du module `social`, qui n'est jamais atteinte.

Test sur la production (appel en lecture, `{"days":7,"persist":false,"max_nodes":100}`) : **565 nœuds** renvoyés, pas de champ `truncated`, nœuds présents deux fois (`network.nodes` et `network.graph_data.nodes`). Conséquences :

- `persist: false` ignoré : **chaque affichage du dashboard enregistre un réseau en base** ;
- `max_nodes` ignoré, réduction par cascades entières jamais exécutée, réponse alourdie (~1 Mo) ;
- ce qui fonctionne : le filtre par sujet (il est dans l'analyseur partagé) et tout le rendu côté navigateur. Le dashboard est lisible grâce à ses réglages de rendu, pas à la réduction côté serveur.

C'était une erreur de ma part : mes affirmations de la PR #22 sur ces points étaient vraies dans le code mais fausses en production, faute d'avoir vérifié quelle route répondait. Un test (partie 2, C8) doit désormais l'empêcher.

---

## 2. Relevé des corrections

Gravité : **A** = à faire en premier (sécurité, symptôme signalé), **B** = compteurs et fiabilité, **C** = qualité et dette. Effort : S (< 1 h), M (demi-journée), L (plus).

### Affichage et sécurité (front)

| # | Gravité | Constat | Correctif proposé | Effort |
|---|---|---|---|---|
| C1 | **A** | Pas de rappel vers le centre, répulsion −60 ; cadrage unique à 3,2 s sur le centre (0,0,0) et non sur le nuage (**mesuré**) | Valeurs par défaut du moteur : `gravity` ≈ 0,06, répulsion −40, longueur des liens 26, échelle des nœuds ≈ 3 ; recadrage **à l'arrêt de la simulation** (`onEngineStop`), calcul du cadrage sur un rayon « percentile » (les rares nœuds éloignés ne dictent plus la distance) et distance bornée ; bouton « Recentrer » | M |
| C2 | **A** | Force de regroupement par catégorie : constante 0,002 non proportionnelle à `alpha`, compteur jamais remis à zéro à un rechargement (**code**) : implosion en quelques îlots | La proportionner à `alpha`, remettre le compteur à zéro dans `setData` | S |
| C3 | **A** | Rechargement du module sans garde de séquence ni conservation des positions : chaque ↺ ou fin d'analyse réchauffe la simulation et re-déclenche l'explosion ; réponses possiblement dans le désordre (**code**) | Reprendre le mécanisme du dashboard (`_loadSeq`, `preservePositions` au rafraîchissement) | S |
| C4 | **A** | **Info-bulle : HTML non échappé.** `nodeLabel` insère `author` et `_platform` (contenus de réseaux sociaux, donc non fiables) ; 3d-force-graph les rend en HTML. Un nom d'auteur piégé s'exécute sur le dashboard (public) et sur `/osome`. Le lien du popup (`href = node.link`) n'est pas contrôlé non plus (`javascript:`) (**code**) | Échapper les champs ; n'accepter que `http(s)://` pour les liens (comme le dashboard) | S |
| C5 | B | Après un clic sur une graine puis désélection, les sprites restent à ~0,25 d'opacité : la restauration ne remonte que sous 0,25 (**code**) | Restaurer à l'opacité de base | S |
| C6 | C | `clear()` ne libère pas le contexte WebGL (`_destructor`) : chaque cycle vide ou erreur en fuit un ; cache de textures non borné ; minuteurs de caméra non suivis (**code**) | Libérer proprement, borner le cache | S |
| C7 | C | Les catégories de sources sont devinées par regex non ancrées (« rand » reconnaît « grande », « gab » → « gabon », « media » passe avant « social ») : couleurs et regroupements faussés (**code**) | Catégorie fournie par le serveur (type de source) ou regex ancrées | S |

### Serveur et API

| # | Gravité | Constat | Correctif proposé | Effort |
|---|---|---|---|---|
| C8 | **A** | Routes `/api/osome/*` en triple ; la plus ancienne répond ; `persist`, `max_nodes`, `truncate_graph` morts (**mesuré**, 1.3) | Une seule source de vérité : porter `persist` / `max_nodes` / envoi unique des nœuds dans `modules/osome/routes.py`, retirer les doublons morts (`Flask/routes_osome.py`, partie de `modules/social/routes_networks.py`), **test qui vérifie la route résolue** (le test actuel enregistre le blueprint seul et ne peut pas voir l'ombrage) | M |
| C9 | B | Plafonds 800 nœuds / 400 liens, puis métriques **réécrites** avec les nombres filtrés ; densité = liens ÷ nœuds : les compteurs plafonnent et sont identiques à 14 et 30 jours (**mesuré**) | Afficher « nœuds affichés / total », garder les vraies métriques du réseau complet, densité de graphe correcte | S |
| C10 | B | Boutons ANALYSER / TOUT : réponse 202 sans résultat, toasts « 0 posts · 0 propagations » et rafraîchissement 1,5 s après (avant la fin) ; bouton FETCH exécuté dans un thread de gunicorn avec dictionnaire en mémoire : avec 2 processus, le suivi peut tomber sur l'autre (404) (**code**) | Suivre l'état de la tâche Celery (`AsyncResult`) et rafraîchir à la fin ; FETCH via Celery | M |
| C11 | B | Badge « COLLECTE AUTO (2 h) », « auto 2h », « 6h30 / 23h30 » **codés en dur** ; le statut du scheduler répond « non initialisé » (`USE_CELERY`). Réalité : collecte 4 h, analyse 4 fois par jour (**code** + **mesuré**) | Afficher les vraies informations : dernière collecte, dernière analyse, âge du suivi d'avancement, posts en attente (axe A1) | M |
| C12 | C | Table `osome_networks` : `created_at` toujours NULL ; un identifiant par jour et par sujet, écrasé par le dernier choix de période (**mesuré** : `created_at: null`) | Renseigner `created_at`, identifier par période, ne plus enregistrer à la consultation (avec C8) | S |

### Pipeline de collecte et d'analyse

| # | Gravité | Constat | Correctif proposé | Effort |
|---|---|---|---|---|
| C13 | **B (la plus importante pour les compteurs)** | Le suivi d'avancement de l'analyse est le `pub_date` du dernier post analysé (`WHERE pub_date > suivi`, `propagation_detector.py:627`). Tout post inséré **après coup** avec un `pub_date` plus ancien n'est **jamais** analysé : les 55 000 posts récupérés (trou 4-9 septembre, **mesuré**), mais aussi tout post en retard d'une source intermittente | (a) **Rattrapage ponctuel** de la période 4-10 septembre (tâche avec dates, simulation d'abord) ; (b) **correctif de fond** : avancer le suivi sur la date d'**insertion** (`created_at`, à indexer : aucun index aujourd'hui) | M |
| C14 | B | Analyse limitée à 2 000 posts par passage, 4 passages par jour : 8 000 par jour pour 4 500 reçus, marge faible ; en cas d'arrêt brutal du worker, le suivi n'avance pas et le même lot est ré-analysé ; la limite « douce » de temps serait avalée par un `except Exception` (**code**, à vérifier) | Lots plus petits et plus fréquents, suivi avancé par lot, laisser passer `SoftTimeLimitExceeded` | M |
| C15 | B | Recherche de candidats « similaires » limitée à **500 posts** (autres plateformes d'abord, les plus récents) : à ~190 posts par heure, cela ne couvre que 2 à 3 h en arrière, même si la fenêtre prévue est de 72 h : le taux de détection dépend du volume (**code**) | Génération de candidats indexée (similarité par trigrammes PostgreSQL ou empreintes), fenêtre réelle respectée | L |
| C16 | B | Identifiants `rss_<source>_<hash>` construits avec `hash()` de Python, **aléatoire à chaque processus** (rectifié au lot 3 : le sel ne change qu'au démarrage du processus principal ; voir 8.1) : après chaque redémarrage de service les mêmes posts de think-tanks / médias reçoivent de nouveaux identifiants → doublons, compteurs gonflés (**code**, `social_aggregator.py:2238`) | `hashlib` (déterministe) ; dédoublonnage des lignes existantes à étudier | S |
| C17 | C | Collecte « tout ou rien » : l'enregistrement a lieu après la collecte complète, limite 900 s : un dépassement n'enregistre rien (**hypothèse**) | Enregistrer par source | M |
| C18 | C | Divers : `find_similar_posts` fuit sa connexion sur exception ; fuseaux mélangés (sans effet : serveur en UTC) ; docstrings et seuils périmés ; trois fichiers morts (`Flask/templates/osome_dashboard.html`, `static/js/osome_dashboard.js`, `Flask/routes_osome.py`) ; marqueur « v6-polish » de débogage visible dans la page ; l'insertion en masse de 55 000 posts a déclenché le trigger RAG autant de fois | Nettoyage | S |

---

## 3. Axes d'amélioration

| # | Axe | Contenu |
|---|---|---|
| A1 | **Santé du pipeline, visible dans la page** | Bandeau « données » : dernière collecte (âge), dernière analyse, retard du suivi d'avancement, posts en attente d'analyse. Un compteur qui stagne devient explicable au premier regard |
| A2 | **Des compteurs qui racontent l'évolution** | Courbe journalière « posts collectés / posts analysés / nœuds en propagation » et couverture (%) : le trou du 4-9 septembre et la baisse de détection auraient été visibles |
| A3 | **Un seul réglage du rendu 3D pour les deux pages** | Préréglages `panneau` (dashboard) et `plein écran` (`/osome`) dans le moteur ; mêmes options ; plus d'écart entre les deux |
| A4 | **Navigation du module** | Même filtre de sujet que le dashboard, périodes 1 / 7 / 30 / 90 jours, recherche d'un auteur, légende cliquable pour filtrer par type de source, bouton « Recentrer » |
| A5 | **Cache et performance** | Réponse du réseau mise en cache par (sujet, période) et invalidée à la fin de l'analyse ; aujourd'hui la page recalcule 4 fois le réseau complet à chaque chargement (réseau, influenceurs, cascades, flux) |
| A6 | **Accessibilité** | Alternative textuelle (tableau des principales cascades), contrôles focalisables (↺ est un `<span onclick>`), fermeture du popup à `Échap`, légende non uniquement colorée, réduction des animations |
| A7 | **Qualité de détection** | Voir C15 ; seuils documentés et réglables ; indicateur de confiance par lien |
| A8 | **Tests** | Test de résolution de route (C8) ; test de suivi d'avancement avec posts rejoués (C13) ; test de régression « le nuage reste borné » en Chromium (script de banc d'essai) |

---

## 4. Ordre proposé et choix à valider

**Lot 1 : sécurité, affichage, routes** (C4, C8, C1, C2, C3, C5, C6, C7, A3). Corrige le symptôme signalé, ferme la faille d'injection, rend le correctif de la PR #22 réellement actif. Tests inclus. Risque faible.

**Lot 2 : compteurs fiables** (C13 avec rattrapage 4-10 septembre, C11, C9, C10, C12, A1, A2). Les compteurs redeviennent vrais et explicables.

**Lot 3 : qualité de détection et dette** (C14, C15, C16, C17, C18, A4 à A8). Plus long ; à planifier après les mesures du lot 2.

Décisions à prendre avant l'implémentation :

1. **Périmètre** : lot 1 seul, lots 1 + 2, ou tout ?
2. **Rattrapage 4-10 septembre** : une tâche Celery avec dates, en **simulation d'abord** (compte sans écrire), puis écriture : d'accord ?
3. **Suivi d'avancement sur `created_at`** (C13 b) : il impose un index sur `social_posts.created_at` (création possible à chaud) et une reprise à une date de départ à fixer. D'accord pour cette évolution, ou on garde `pub_date` avec des rattrapages ponctuels ?
4. **Cadence réelle** : le badge dit « 2 h » mais le système tourne en 4 h / 4 analyses par jour. On **affiche la vérité**, ou on **change la cadence** (collecte et analyse toutes les 2 h) ?
5. **Doublons morts** (C8, C18) : suppression maintenant (dans le lot 1) ou plus tard ?

---

## 5. À vérifier sur le serveur (hypothèses)

Chaque commande est prête à coller dans bash (voir `Flask/modules/main/AUDIT_DASHBOARD_2026-10.md`, partie 4.4, pour l'utilisation de Python et `psql`).

**Le suivi d'avancement de l'analyse** (C13) : sa valeur, et celle-ci comparée à l'heure actuelle UTC :

```bash
redis-cli -n 0 GET osome:watermark:last_analyzed
```

(Si la réponse est vide, essayer `-n 1`.) Puis, pour savoir quand la période du trou a été insérée :

```bash
psql "$(grep -E '^DATABASE_URL=' /var/www/geopol/.env | cut -d= -f2- | tr -d "'\"")" -c "SELECT date_trunc('day', pub_date)::date AS jour, count(*) AS posts, min(created_at) AS premier_insert, max(created_at) AS dernier_insert FROM social_posts WHERE pub_date BETWEEN '2026-09-03' AND '2026-09-12' GROUP BY 1 ORDER BY 1;"
```

Si `premier_insert` des 5-9 septembre est postérieur à l'analyse du 11 septembre, le saut est confirmé.

**Rythme de détection** : propagations enregistrées par jour :

```bash
psql "$(grep -E '^DATABASE_URL=' /var/www/geopol/.env | cut -d= -f2- | tr -d "'\"")" -c "SELECT date_trunc('day', node_timestamp)::date AS jour, count(*) FROM social_propagation WHERE node_timestamp > now() - interval '60 days' GROUP BY 1 ORDER BY 1;"
```

**Passages d'analyse réels** (réussis, abandonnés, tués) :

```bash
journalctl --since "3 days ago" --no-pager | grep -E "WATERMARK|Analyse terminee|OSOME-HEAL|TimeLimitExceeded|WorkerLostError" | tail -40
```

**File `data` consommée ?**

```bash
redis-cli -n 0 LLEN data
```

---

## 6. Limites de l'audit

- Les mesures d'affichage viennent du rendu logiciel d'un banc d'essai (pas d'un GPU) ; les valeurs de pixels sont donc des estimations, l'ordre de grandeur et la cause sont fiables.
- La baisse de détection depuis août (C13 mis à part) n'a pas de cause établie : les commandes de la partie 5 la départageront.
- Je n'ai pas eu accès aux journaux du serveur ni à la base ; ce qui n'est pas marqué **mesuré** ou **code** reste une hypothèse.

---

## 7. Mise en œuvre des lots 1 et 2 (octobre 2026)

Décisions prises : lots 1 et 2 ; rattrapage du 4 au 10 septembre en simulation d'abord ; suivi d'avancement sur `created_at` avec index ; **on affiche la vérité en toute circonstance, y compris les limites du système** ; suppression des copies obsolètes. Le lot 3 est réservé à une séance dédiée.

### 7.1 Ce qui est fait

| # | Élément | État | Où |
|---|---|---|---|
| C1, C2, C3, C5, C6 | Gravité vers le centre, cadrage sur la médiane et le 98ᵉ centile, force de regroupement, séquence de chargement, opacité restituée, destructeur | fait | `static/js/osome_constellation.js` |
| C4 | Injection par le nom d'auteur dans l'info-bulle (échappement) ; lien du popup limité à `http(s)` absolu | fait | `osome_constellation.js` (`escapeHtml`, `safeUrl`), les deux pages |
| C7 | Catégories de sources : mots entiers, plateformes sociales prioritaires (« Mastodon - World News » ≠ média) | fait | `osome_constellation.js` (`getCategory`) |
| A3 | Préréglages partagés `panel` / `full` | fait | `OsomeConstellation.PRESETS`, utilisés par `/dashboard` et `/osome` |
| C8 | Une seule définition par route `/api/osome/*` ; `persist` (défaut : non), `max_nodes`, nœuds envoyés une fois, `truncated` {shown, total} | fait | `Flask/modules/osome/routes.py` |
| C8 (suppression) | `Flask/modules/social/` entier (4 fichiers de routes masqués, tests, `init_social`), `Flask/routes_osome.py`, `Flask/routes_social.py`, `Flask/refactored_social.py`, `Flask/templates/osome_dashboard.html`, `Flask/templates/dashboard_analyses.html`, `static/js/osome_dashboard.js` | fait | |
| C8 (test) | Test qui balaie tout le code serveur : aucune route `/api/osome` ni `/api/social` définie deux fois ; résolution réelle de `POST /api/osome/network` ; `persist` / `max_nodes` testés **à travers l'URL** | fait | `Flask/modules/osome/tests/test_routes.py` |
| C13 | Suivi d'avancement sur la date d'**insertion** `(created_at, id)`, enregistré en base (table `osome_pipeline_state`), avancé tous les 100 posts ; index `(created_at, id)` ; démarrage à partir de l'ancien suivi | fait | `Flask/osome_pipeline.py`, `propagation_detector.py`, `database_pg.py` |
| C13 (rattrapage) | Tâche `backfill_propagation(since, until, dry_run=True)` : simulation (échantillon réellement analysé, sans écriture), puis exécution reprenable ; les posts déjà enregistrés comme nœuds sont ignorés (une propagation est identifiée par origine + nœud : ré-analyser un nœud pouvait lui ajouter une seconde origine, défaut corrigé après la première mise en production) ; bouton SIMULER / LANCER pour l'administrateur | fait | `scheduled_tasks.py`, `POST /api/osome/backfill`, page `/osome` |
| C14 (partie) | Lots de 500, suivi avancé par lot, `SoftTimeLimitExceeded` jamais avalée, verrou Redis (une seule analyse à la fois) | fait | `osome_pipeline.py`, `scheduled_tasks.py` |
| C15 (partie) | Le plafond de 500 candidats est devenu une constante nommée, affichée dans les limites connues (la génération de candidats indexée reste au lot 3) | fait | `propagation_detector.py` |
| C18 (partie) | Connexion de `find_similar_posts` fermée dans `finally` ; fichiers morts supprimés ; marqueur « v6-polish » retiré | fait | |
| C11 | Plus aucune valeur de cadence écrite en dur : calendrier lu dans Celery beat, dernière collecte et dernière analyse lues en base | fait | `GET /api/osome/pipeline/status`, `GET /api/osome/scheduler/status` |
| C9 | Compteurs « affichés / total » (nœuds et liens), note de réduction ; les métriques portent sur le réseau complet | fait | page `/osome` |
| C10 | Boutons FETCH / ANALYSER / TOUT : tâches Celery suivies par `GET /api/osome/tasks/<id>` ; les messages ne parlent qu'une fois la tâche terminée (collecte, analyse complète ou partielle, déjà en cours, échec) | fait | page `/osome` |
| C12 | `osome_networks.created_at` renseigné ; identifiant par sujet **et période** ; plus d'enregistrement à la consultation | fait | `osome_analyzer.py` |
| A1 | Pastilles d'état en tête de page, panneau « État du pipeline » (collecte, analyse, retard, rattrapages, alertes) | fait | page `/osome` |
| A2 | Couverture quotidienne : posts collectés et nœuds en propagation (deux graphiques, pas de double axe), jours sans propagation hachurés, tableau équivalent | fait | page `/osome` |
| — | Panneau « Limites connues du système » : valeurs lues dans le code en service (seuils, plafond de candidats, fenêtres, réduction à 800 nœuds, analyse après collecte) | fait | page `/osome` |
| i18n | Textes ajoutés en fr, en, es, ru, zh ; libellés devenus faux retirés (« COLLECTE AUTO (2h) ») | fait | `static/i18n/*.json` (**es, ru, zh à relire**) |

### 7.2 Ce qui n'est pas fait, et pourquoi

- **Lot 3** (séance dédiée) : C15 complet (génération de candidats indexée), **C16** (`hash()` aléatoire des identifiants `rss_…` : laissé au lot 3 car il faut décider du dédoublonnage des lignes existantes), C17, A4 à A7.
- **A8, partie Chromium** : les scripts de mesure (nuage borné, caméra, comptage) sont dans le banc d'essai de la session, pas dans le dépôt.
- **Code mort restant** : les autres fichiers `Flask/refactored_*.py` (aucun point d'entrée ne les charge ; `refactored_core.py` importe même un `refactored_sdr` qui n'existe pas), `Flask/routes.py`, l'ancien planificateur APScheduler (`osome_scheduler.py`, `scheduled_jobs.py`), et les autres gabarits dupliqués de `Flask/templates/` (`archiviste_*`, `base_*`, `index`, `settings`, `social`, etc.).
- **Page `/social`** : son bouton de collecte (`static/js/social-aggregator.js`) utilise toujours `/api/social/fetch-posts`, c'est-à-dire un thread de gunicorn avec un dictionnaire de suivi en mémoire (le défaut décrit en C10 y subsiste). Seule la page `/osome` est passée à Celery.
- **Cadence** : inchangée (collecte toutes les 4 h, analyse 4 fois par jour, filet toutes les 2 h si la dernière analyse a plus de 8 h). Un post collecté n'apparaît donc dans le graphe qu'au passage d'analyse suivant, et la page le dit (limites connues).
- **« Densité »** : la valeur affichée est le nombre de liens par nœud, pas la densité au sens des graphes. Libellé non modifié (lot 3).

### 7.3 Comportements qui changent

- `POST /api/osome/network` n'enregistre plus rien en base par défaut (`persist: true` pour enregistrer). La table `osome_networks` ne grossit donc plus à chaque consultation ; la liste `/api/osome/networks` n'en est plus alimentée.
- Le bouton FETCH passe par Celery (`fetch_social_auto`) au lieu d'un thread de gunicorn.
- `analyze_recent_posts(days=…)` : `days` n'est conservé que pour compatibilité ; l'analyse porte sur les posts **insérés** depuis le dernier passage.
- Premier passage après le déploiement : le suivi démarre à l'insertion du premier post publié après l'ancien suivi (`osome:watermark:last_analyzed`), 7 jours en arrière au plus. L'ancien suivi Redis n'est plus écrit.
- Ce que la page peut afficher d'inconfortable, désormais : jours sans propagation, retard d'analyse, baisse du taux de détection (« cause non établie »), cascades limitées à 500 candidats. C'est voulu.

### 7.4 Déploiement

Dans l'ordre. Chaque bloc se colle tel quel dans bash.

1. Mise à jour du code et **index** (création sans bloquer les écritures ; quelques minutes au plus) :

```bash
cd /var/www/geopol && git pull
psql "$(grep -E '^DATABASE_URL=' /var/www/geopol/.env | cut -d= -f2- | tr -d "'\"")" -c "CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_social_posts_created_id ON social_posts (created_at, id);"
```

2. Redémarrer gunicorn, le beat et le worker `data` (noms : `systemctl list-units --type=service | grep -iE 'geopol|celery'`).

3. Contrôler que la page répond avec l'état réel :

```bash
curl -s 'http://127.0.0.1:5000/api/osome/pipeline/status' | /var/www/geopol/.venv/bin/python3 -m json.tool | head -60
```

Avant le premier passage d'analyse, `analysis.cursor` est vide et l'alerte `cursor_pending` s'affiche : c'est normal. Lancer ⚙ ANALYSER (ou attendre 01 h 30, 07 h 30, 13 h 30, 19 h 30 heure de Paris) : le suivi s'initialise, la page indique alors le retard et si le passage est complet ou partiel.

### 7.5 Rattrapage du 4 au 10 septembre

Simulation d'abord, par le bouton **SIMULER** de la page `/osome` (administrateur), ou en ligne de commande (`until` est exclu : le 10 septembre inclus s'écrit `2026-09-11`). **En ligne de commande, `send_task` ignore le routage : il faut nommer la file (`queue='slow'`).** Envoyé sur `data`, le rattrapage attend derrière toutes les tâches de cette file (constaté le 4 octobre, partie 7.9) :

```bash
cd /var/www/geopol
/var/www/geopol/.venv/bin/python3 - <<'EOF'
from dotenv import load_dotenv
load_dotenv('/var/www/geopol/.env')
from Flask.celery_app import celery_app
r = celery_app.send_task('Flask.tasks.scheduled_tasks.backfill_propagation',
                         kwargs={'since': '2026-09-01', 'until': '2026-09-11', 'dry_run': True}, queue='slow')
print('envoyée :', r.id)
print(r.get(timeout=900))
EOF
```

La réponse donne le nombre de posts à analyser sur la période (ceux déjà présents dans des cascades sont ignorés), la durée estimée et le nombre de propagations attendu (d'après un échantillon de 30 posts réellement analysés, sans écriture). **Si la durée estimée ou le nombre de propagations semble aberrant, ne pas lancer l'écriture** : me communiquer le résultat.

Écriture (bouton **LANCER**, ou `'dry_run': False` dans le bloc ci-dessus sans la ligne `r.get`) : la tâche travaille par tronçons de 15 minutes, enregistre sa progression, se remet en file d'attente jusqu'à la fin de la période (sur la file `slow`, servie par le slow-worker ; les autres tâches de cette file passent entre deux tronçons) et reprend où elle s'est arrêtée si on la relance. Suivi dans le panneau « Rattrapages » de la page. Contrôle :

```bash
psql "$(grep -E '^DATABASE_URL=' /var/www/geopol/.env | cut -d= -f2- | tr -d "'\"")" -c "SELECT date_trunc('day', node_timestamp)::date AS jour, count(*) FROM social_propagation WHERE node_timestamp BETWEEN '2026-09-03' AND '2026-09-12' GROUP BY 1 ORDER BY 1;"
```

### 7.6 Retour arrière

`git revert` du commit suffit : la table `osome_pipeline_state` et l'index sont inoffensifs et peuvent rester. L'ancien suivi Redis (`osome:watermark:last_analyzed`) n'ayant plus été écrit, un retour au code précédent relancerait l'analyse depuis une date ancienne : à éviter sans me consulter.

### 7.7 Vérifications effectuées

- Tests : `Flask/modules/osome/tests/` (pipeline : posts rejoués, mêmes transactions, reprise, limite de temps, rattrapage, couverture, statut ; routes : unicité et résolution ; sujets) et `static/js/tests/osome_constellation.test.js` (fonctions pures du rendu).
- **PostgreSQL réel**, avec le vrai détecteur : posts insérés tardivement avec une date de publication de 20 jours analysés ; second passage sans effet ; rattrapage idempotent ; état de la page complet.
- **Chromium** (rendu logiciel) : le nuage reste borné (rayon 363 à 438 au lieu de ×3), la caméra se stabilise en moins de 10 s, 100 % des nœuds visibles, rien ne disparaît pendant 70 s, sur 7 et 30 jours et sur le panneau du dashboard ; boutons suivis jusqu'à la fin de la tâche ; changement de langue ; compteurs « 800 / 1600 ».
- Capture : `SNAPSHOOTS/audit-osome-2026-10/apres_lots_1_2_module_osome_banc_essai.jpg`. **Attention** : elle vient du banc d'essai ; le réseau est un réseau réel capturé en production le 4 octobre, mais la couverture quotidienne, l'état de collecte et d'analyse, l'alerte « 6 jours sans propagation » et le rattrapage affiché sont **simulés** (base d'essai) : ce n'est pas une mesure de la production.
- **Non vérifié** : le comportement sous la vraie charge du serveur (volume, durée réelle d'un passage d'analyse : c'est ce que mesure la simulation), et la relecture des traductions es, ru, zh.

### 7.8 Constat sur la production (4 octobre 2026, après déploiement)

Mesuré avec `GET /api/osome/pipeline/status` et trois requêtes SQL :

- **La collecte n'a pas manqué** : 4 400 à 5 300 posts par jour de façon continue du 15 août au 4 octobre, et pour chaque jour le premier post a été inséré le jour même de sa publication. Il y a eu des insertions tardives (dernières insertions jusqu'à 7 jours après la date de publication, du 17 au 27 août et du 31 août au 15 septembre) : ces posts-là échappaient à l'ancien suivi.
- **Deux trous d'analyse** : aucune propagation du 4 au 25 août (semaines du 10 et du 17 août absentes de la table, 9 lignes la semaine du 3), puis du 1ᵉʳ au 9 septembre (le 10 : 353 posts, 0 nœud). Entre les deux, du 26 au 30 août, 141, 291, 647, 693 puis 341 nœuds par jour, puis 15 le 31 : un passage d'analyse partiel, d'origine à établir. Le trou d'août est **hors de la fenêtre de 45 jours** de la page.
- **Changement de régime** : 1 500 à 21 000 propagations par semaine d'avril à fin juillet ; depuis le 11 septembre, 30 à 110 par jour, soit 1 à 2 % des posts. Cause non établie (volume des posts en hausse avec le plafond de 500 candidats, ou autre) ; la comparaison avec le nombre de posts par semaine la départagera. Le rattrapage restituera ce que le détecteur **actuel** trouve, pas les volumes de juin.
- Périodes à rattraper (aucune ne contient de nœuds : sans risque de recouvrement) : **2026-08-04 → 2026-08-26** et **2026-09-01 → 2026-09-11**. Une simulation d'abord pour chacune.

**Simulation du 4 au 11 septembre (production, 4 octobre)** : 29 138 posts, 0,2385 s par post, soit environ **116 minutes** de travail du worker `data` ; aucun nœud déjà présent. Sur l'échantillon de 30 posts, 0 propagation détectée : ce « 0 » n'est **pas** une estimation (à 1–2 % de détection, 30 posts donnent en moyenne 0,3 à 0,6 propagation) ; la simulation utilise désormais 300 posts et le dit quand l'échantillon est trop petit. Au même rythme, le 1ᵉʳ au 4 septembre représente environ 1 heure et le trou d'août (4 → 26 août, volume à confirmer) environ 7 heures.

Recommandation : rattraper **1ᵉʳ au 11 septembre** (environ 3 heures, dans la fenêtre des vues 30 jours, et homogène avec le régime actuel du détecteur), et **différer août** après le lot 3 : aucune vue de la page ne remonte à août (3, 7, 14, 30 jours), et le lot 3 change la recherche de candidats, donc ce que le détecteur trouve ; rattraper août maintenant avec le détecteur actuel représenterait 7 heures de calcul pour des données à recalculer ensuite.

### 7.9 File d'attente et rattrapage (4 octobre, soir)

Mesuré avec `celery inspect` et `LLEN` : le worker `data` a **2 places** (`--concurrency=2`) et sa file contenait **36 tâches** (météo spatiale, sécurité, marchés, décisions du bot de trading `v2_decide`, `mark_to_market`…) ; une des deux places était occupée depuis plus de 17 minutes par `fetch_rss_auto` (collecte RSS, sources en panne probables : à confirmer au débroussaillage). Les simulations de septembre, mises dans cette file, y attendaient leur tour (le « timeout » de la ligne de commande était l'attente du client, pas une erreur de la tâche).

Décision : le rattrapage passe sur la file **`slow`** (tâches lourdes de plus de 300 s, slow-worker, libre au moment de la mesure) : `BACKFILL_QUEUE` dans `scheduled_tasks.py` et route dans `celery_app.py`. Un rattrapage de plusieurs heures par tronçons de 15 minutes ne retire donc plus une des deux places de la file `data` aux tâches sensibles au temps. La simulation (lecture seule) ne prend plus de verrou et ne répond plus « déjà en cours ». Test : `Flask/modules/osome/tests/test_tasks.py`.

Contrôle après déploiement : le slow-worker doit consommer la file `slow` (`celery_app.control.inspect().active_queues()`).

---

## 8. Mise en œuvre du lot 3 (octobre 2026)

### 8.1 Ce qui est fait

| # | Ce qui change | État | Où |
|---|---|---|---|
| C16 | Identifiants `rss_…` et `weibo_…` **stables** (blake2b au lieu de `hash()`). Un article RSS déjà enregistré (même source, même lien, 7 derniers jours) **garde son identifiant** : pas de doublon à la bascule ni à un futur changement de schéma. **Rectificatif** : le sel de `hash()` ne change qu'au démarrage du processus principal (les enfants d'un worker Celery le reçoivent par fork : mesuré), donc à chaque **redémarrage de service**, pas à chaque recyclage de 200 tâches comme le disait le constat | fait | `Flask/stable_ids.py`, `social_aggregator.py` |
| C17 | Collecte **enregistrée source par source**. Le délai global de 300 s n'en était pas un : la sortie du `with ThreadPoolExecutor` attendait tous les threads (sources encore en file comprises) dont les posts étaient ensuite jetés. Maintenant : récupération de ce qui est prêt, annulation du reste, enregistrement au fil de l'eau ; une collecte interrompue (limite de 840 s) garde et analyse ce qu'elle a au lieu de tout relancer ; `save_social_posts` ne dissimule plus la limite de temps de Celery | fait | `social_aggregator.fetch_recent_posts`, `social_tasks.fetch_and_analyze` |
| C15 | **Index de candidats en mémoire** : chaque post est comparé à **tous** les posts de sa fenêtre temporelle (48 à 168 h), au lieu des 500 plus récents (2 à 3 h). **Même score, mêmes seuils, même filtre de conversation** : équivalence établie contre la méthode d'origine réelle sur PostgreSQL (0 écart sur 56 934 correspondances, plafond levé). Mesuré sur 36 000 posts : chargement ~4 s, ~49 ms par post (méthode d'origine : ~137 ms ; ~240 ms relevés en production), mémoire transitoire ~100 Mo. **Actif par défaut depuis le 5 octobre** (`OSOME_CANDIDATE_MODE=recent` rétablit la méthode d'origine) : voir 8.7 et 8.8 | fait, activé après simulation | `Flask/candidate_index.py`, `propagation_detector.py`, `osome_pipeline.py` |
| C19 | **Nouveau constat** : l'origine retenue n'avait pas de sentiment, donc `sentiment_shift` valait le sentiment du nœud (et un sentiment NULL faisait échouer tout le calcul des métriques de la propagation). Corrigé | fait | `propagation_detector.py` |
| C20 | **Nouveau constat** : `created_at` est l'heure de **début** de la transaction (`NOW()` de PostgreSQL) ; un lot validé tardivement porte une date antérieure à celle d'un lot déjà analysé, et le curseur le sautait pour toujours. Une insertion n'est analysée qu'**après 120 s** | fait | `osome_pipeline.SETTLE_SECONDS` |
| A4 | Navigation : **sujet** (menu de sujets du dashboard + mot-clé libre), périodes **1 / 3 / 7 / 14 / 30 / 90 jours**, **recherche d'un auteur** (clavier : flèches, Entrée, Échap), **légende cliquable** par type de source (avec le nombre de nœuds), bouton **RECENTRER**, adresse partageable (`?topic=…&days=…`) | fait | `templates/osome_dashboard.html`, `osome_constellation.js` |
| A5 | **Une seule requête** au chargement au lieu de quatre : influenceurs, patterns et flux viennent de la réponse du réseau (ils suivent maintenant le sujet choisi). Réponse gardée en mémoire par (sujet, période, plafond) jusqu'à la fin de la prochaine analyse (compteur de version dans Redis, délai maximal 10 min) ; les lecteurs en lecture seule (`/influencers`, `/cascade-patterns`, `/cross-platform`, `/metrics`) partagent un réseau en cache | fait | `Flask/osome_cache.py`, `routes.py`, `osome_analyzer.py` |
| A6 | Accessibilité : **tableau des 10 principales cascades** (alternative textuelle du graphe 3D), contrôles tous focalisables et nommés (le `↺` en `<span onclick>` est supprimé, son rôle est tenu par ↺ RÉSEAU), détail d'un post en **dialogue** (`Échap`, focus rendu), légende dont la catégorie ne dépend plus de la couleur seule (symbole + nom + nombre), **animations désactivables** (rotation, pulsation, particules : préférence système respectée, choix mémorisé), annonce du chargement aux lecteurs d'écran | fait | idem + `i18n.js` (`data-i18n-aria-label`) |
| A7 | **Confiance de chaque lien** : opacité du trait selon la bande (forte ≥ 0,70, moyenne 0,50 à 0,70, faible < 0,50), info-bulle « similarité 0,34 : confiance faible », filtre « confiance minimale », et **part des liens affichés par bande** dans les métriques. **Réglages** par variables d'environnement (8.3). **Simulation des variantes de score** (8.2) | fait | idem + `propagation_detector.py` |
| A8 | Tests : `test_stable_ids.py`, `test_collect.py`, `test_candidate_index.py`, `test_network_cache.py` (89 tests), 16 tests JS (`osome_constellation.test.js`) ; sabotages ciblés pour chaque règle | fait | |
| C18 (partie) | Reste **non fait** : l'insertion en masse de posts déclenche le trigger RAG autant de fois | à faire | |

### 8.2 Constat mesuré : 85 % des liens affichés sont de faible confiance

Mesuré sur les réseaux réels capturés en production le 4 octobre (`/api/osome/network`) :

| Période | Liens | Faible (< 0,50) | Moyenne | Forte (≥ 0,70) | Médiane | Liens à exactement 0,30 |
|---|---|---|---|---|---|---|
| 7 jours | 347 | **295 (85 %)** | 35 | 17 | 0,35 | 74 |
| 30 jours | 522 | **433 (83 %)** | 42 | 47 | 0,34 | 112 |

Les 17 liens forts sont de vraies reprises (mots communs : médiane 0,94). Pour les liens faibles (textes tronqués à 340 caractères dans la capture : mesure approximative) :

- 21 % n'ont **aucun mot en commun**, 34 % moins de 5 % ; 36 % ont des **ensembles d'entités identiques**. Le seuil entre plateformes (0,30) est exactement le poids des entités : **deux posts sans rapport lexical passent le seuil dès qu'ils partagent le même ensemble d'entités**.
- Les entités partagées les plus fréquentes sont **« un » (69), « ue » (65), « eu » (33)** : des **sous-chaînes** trouvées dans « jeune », « neutral », « queue »… (`ent in texte`), puis des sujets du moment (Russie, OTAN, Ukraine, Trump). **23 % des liens faibles ne partagent que ces fragments.**
- Les paires de sources dominantes sont mastodon ↔ bluesky (172 sur 295) et telegram ↔ vkontakte (50) : des posts sociaux sur un même thème, pas des reprises d'un texte.

**Ce que cela veut dire** : le graphe montre surtout des **co-occurrences thématiques entre plateformes**, pas des propagations de contenu. Ce n'est pas une panne : c'est ce que le score mesure. La page le dit désormais (opacité, part par bande, info-bulle, limite connue).

Deux réglages corrigent la cause, **inactifs par défaut** (le score reste celui d'avant le lot 3 tant qu'on ne les active pas ; le mode de recherche des candidats, lui, est passé à `window` : § 8.8) :

- `OSOME_ENTITY_MATCH=word` : entités en **mots entiers** ; « UN », « EU », « UE » seulement en majuscules (le « un » minuscule est un article). Estimation sur les captures (approximative) : **40 à 43 % des liens actuels disparaîtraient**, tous parmi les liens faibles.
- `OSOME_MIN_LEXICAL=0.10` : une paire n'est retenue que si 10 % au moins de ses mots sont communs.

**Décider sur la simulation, pas sur cette estimation** : la tâche `compare_candidate_modes` (8.4) rejoue un échantillon de la production avec les deux modes de recherche **et** avec cinq variantes du score, et donne pour chacune le nombre de posts qui gardent une origine, la répartition par bande de confiance et le nombre de liens perdus ou gagnés. Le score d'entités peut aussi **monter** quand on retire un fragment parasite des deux ensembles : `gained_origin_vs_window` le compte.

### 8.3 Réglages (variables d'environnement)

À placer dans l'environnement des services (gunicorn **et** workers `data` et `slow`) ; **redémarrer ensuite**. Une valeur invalide est ignorée (avertissement dans le journal, valeur par défaut conservée). La page affiche les valeurs réellement en service dans « Limites connues du système ».

| Variable | Défaut | Effet |
|---|---|---|
| `OSOME_CANDIDATE_MODE` | `window` (depuis le 5 octobre ; `recent` auparavant) | `window` : toute la fenêtre, en mémoire ; `recent` : les 500 posts antérieurs les plus récents, sans tenir compte de l'engagement ni des thèmes (méthode d'origine, retour arrière) |
| `OSOME_MAX_CANDIDATES` | 500 | plafond du mode `recent` |
| `OSOME_THRESHOLD_CROSS` | 0,30 | seuil de similarité entre plateformes différentes |
| `OSOME_THRESHOLD_INTRA` | 0,50 | seuil au sein d'une même plateforme |
| `OSOME_ENTITY_MATCH` | `substring` | `word` : entités en mots entiers (8.2) |
| `OSOME_MIN_LEXICAL` | 0 | part minimale de mots communs (0 à 1) |
| `OSOME_INDEX_MAX_POSTS` | 60 000 | garde-fou mémoire de l'index (~3,3 Ko par post, ~200 Mo) ; au-delà, les plus anciens sont écartés avec un avertissement |

### 8.4 Déploiement

Aucune migration. Dans l'ordre :

1. `cd /var/www/geopol && git pull`, puis redémarrer gunicorn, le beat et les workers `data` et `slow`. Rien ne change dans la détection tant qu'aucune variable n'est posée ; la page, elle, est nouvelle (cache, navigation, accessibilité, confiance des liens).

2. **Simulation** (lecture seule ; file `slow` ; quelques minutes) :

```bash
cd /var/www/geopol
/var/www/geopol/.venv/bin/python3 - <<'EOF'
from dotenv import load_dotenv
load_dotenv('/var/www/geopol/.env')
from Flask.celery_app import celery_app
r = celery_app.send_task('Flask.tasks.scheduled_tasks.compare_candidate_modes',
                         kwargs={'since': '2026-09-25', 'until': '2026-10-04', 'sample': 200}, queue='slow')
print('envoyée :', r.id)
print(r.get(timeout=1100))
EOF
```

Lecture de la réponse : `legacy` (méthode d'origine) et `window` (toute la fenêtre) donnent chacun `posts_with_origin`, `seconds_per_post`, `origin_age_hours` (médiane, 90ᵉ centile : de combien d'heures remonte la recherche), `origin_older_than_3h` et `similarity_bands` ; `found_only_by_window` compte les posts qui ne trouvaient rien avec les 500 candidats ; `different_best_origin` ceux dont l'origine change ; `found_only_by_legacy` doit valoir 0. `scoring_variants` rejoue la fenêtre avec `entity_word`, `min_lexical_0.10`, les deux, `threshold_cross_0.31`, `threshold_cross_0.35`, `threshold_cross_0.40` et `threshold_cross_0.50` (variantes de seuil ajoutées après le § 8.7 ; 0,50 est la valeur annoncée par le déploiement du 31 août, § 8.11) : `lost_origin_vs_window`, `gained_origin_vs_window` et les bandes de confiance restantes. **Si `seconds_per_post` ou `index_peak_posts` semble aberrant, ne pas activer : me communiquer le résultat.**

3. (Le mode `window` est devenu le défaut : § 8.8.) Activer ensuite, **un réglage à la fois**, si la simulation le justifie, `OSOME_ENTITY_MATCH=word` et `OSOME_MIN_LEXICAL`. Après chaque changement : redémarrer, lancer ⚙ ANALYSER, lire « Limites connues » et la part de liens par bande dans les métriques.

4. Les propagations **déjà enregistrées** ne sont pas recalculées : changer le score ne modifie que les analyses suivantes. Recalculer une période, c'est le rattrapage de la partie 7.5 (qui ignore les posts déjà dans une cascade : pour remplacer des liens existants, il faudrait d'abord les supprimer, décision à prendre avec les chiffres de la simulation).

**Rattrapage d'août** (différé après ce lot, voir 7.8) : à lancer **après** avoir choisi les réglages ci-dessus, avec le mode retenu.

### 8.5 Retour arrière

Variables : les retirer et redémarrer remet les réglages par défaut (dont `window`) ; pour revenir à la méthode d'origine, `OSOME_CANDIDATE_MODE=recent` dans le `.env` et redémarrer. Code : `git revert`. Les identifiants stables n'ont pas de retour arrière utile (ils ne font que supprimer des doublons) ; le cache et le délai de stabilisation sont inoffensifs.

### 8.6 Vérifications effectuées

- Tests Python : 89 nouveaux tests dans `Flask/modules/osome/tests/`, **sabotés un à un** (retirer la réutilisation d'identifiant, revenir à `hash()`, attendre de nouveau les threads, ignorer la garde lexicale, ne plus invalider le cache…) : chaque sabotage fait échouer au moins un test. Les tests sur PostgreSQL passent avec un PostgreSQL local (variable `GEOPOL_TEST_PG`, sinon ils sont ignorés). **L'intégration continue (`tests.yml`) n'exécute pas ces tests** (elle ne lance qu'un sous-ensemble).
- Équivalence du score à grande échelle sur PostgreSQL (12 000 posts, 60 posts, 56 934 correspondances, plafond de la méthode d'origine levé) : 0 écart ; 531 ms par post pour la méthode d'origine sans plafond, 11 ms pour l'index.
- **Chromium** (rendu logiciel, vraie page, vraies routes, réseaux réels du 4 octobre) : une seule requête de réseau au chargement ; légende (masquer « social » : 565 nœuds et 347 liens masqués) ; filtre de confiance (347 → 52 → 17 liens) ; recherche d'auteur au clavier, dialogue, `Échap` rend le focus au champ ; sujet et mot-clé libre (une requête chacun, adresse mise à jour) ; réponse servie du cache ; animations coupées par la préférence système, réactivables, mémorisées ; aucun contrôle sans nom accessible ; focus visible.
- **Non vérifié** : la charge réelle sur le serveur (durée et mémoire de l'index sur le volume de production : c'est ce que mesure la simulation) ; l'effet de `word` et `OSOME_MIN_LEXICAL` sur la production (l'estimation du 8.2 vient de textes tronqués) ; la relecture des **51 textes ajoutés en es, ru et zh** (les traductions sont de moi) ; l'effet de la collecte par source sous la vraie limite de temps (testé par simulation d'une limite de temps, pas en production).

### 8.7 Première simulation en production (5 octobre 2026) et rectificatif

Deux exécutions de `compare_candidate_modes` (période du 25 septembre au 4 octobre, 40 369 posts, échantillon aléatoire de 200 à chaque fois, file `slow`, 89 et 90 s). Les posts de l'échantillon sont **les mêmes** pour toutes les colonnes d'une exécution ; l'échantillon change d'une exécution à l'autre, d'où des écarts.

| | Exécution 1 | Exécution 2 | Cumul (400 posts) |
|---|---|---|---|
| Posts avec origine, méthode d'origine (500 candidats) | 2 (1 %) | 2 (1 %) | **4 (1 %)** |
| Posts avec origine, toute la fenêtre | 28 (14 %) | 45 (22,5 %) | **73 (18 %)** |
| Trouvés par la fenêtre seulement / par la méthode d'origine seulement | 26 / 0 | 43 / 0 | 69 / **0** |
| Même meilleure origine (là où les deux en trouvent une) | 2 sur 2 | 2 sur 2 | 4 sur 4 |
| Secondes par post (méthode d'origine → fenêtre) | 0,127 → 0,074 | 0,131 → 0,084 | |
| Âge de l'origine retenue, médiane / 90ᵉ centile / max (h) | 7,7 / 24,1 / 32,4 | 6,7 / 40,7 / 59,0 | |
| Origines à plus de 3 h du post | 21 sur 28 | 27 sur 45 | |
| Index : posts en mémoire au maximum, chargement | 22 247, 5,9 s | 33 807, 7,6 s | |
| Meilleure origine par bande (< 0,35 / 0,35–0,50 / 0,50–0,70 / ≥ 0,70) | 2 / 1 / 15 / 10 | 6 / 4 / 16 / 19 | 8 / 5 / 31 / 29 |

**Ce que cela établit**

1. **Le plafond de 500 candidats est la cause du régime à 1–2 % observé depuis le 11 septembre** : la méthode d'origine, rejouée sur des posts réels, en trouve 1 % (4 sur 400), exactement ce que la production enregistre (30 à 110 propagations par jour sur environ 4 500 posts). Avec toute la fenêtre, 14 à 22 % des posts trouvent une origine, soit **630 à 1 000 propagations par jour** : l'ordre de grandeur de la période avril-juillet (1 500 à 21 000 par semaine). Le plafond ne voyait que les 2 à 3 dernières heures ; les origines trouvées par la fenêtre ont en médiane 7 h (jusqu'à 59 h).
2. **La fenêtre ne perd rien** (aucun post trouvé seulement par la méthode d'origine, même meilleure origine là où les deux en trouvent une) **et coûte moins par post** (0,07 à 0,08 s contre 0,13 s).
3. **Avec toute la fenêtre, la qualité des liens remonte** : 82 % des meilleures origines (60 sur 73) ont une similarité ≥ 0,50, contre 15 % des liens affichés aujourd'hui (§ 8.2). Les 85 % de liens faibles venaient en grande partie de la même cause : avec 2 à 3 heures de candidats, la meilleure correspondance disponible était souvent une simple co-occurrence thématique.

**Rectificatif sur les réglages (§ 8.2)** : l'estimation « 40 à 43 % des liens actuels disparaîtraient avec `OSOME_ENTITY_MATCH=word` » venait de textes tronqués et ne se vérifie pas sur des posts réels : l'effet net est quasi nul (1 à 2 posts perdus, 1 à 5 gagnés) et il **ne réduit pas les origines faibles** (exécution 1 : de 2 à 6). Raison : une fois les fragments parasites (« un » dans « jeune ») retirés, des posts n'ont plus que des entités **identiques** en commun, et un ensemble identique pèse exactement 0,30, le seuil. Ce qui retire les origines faibles est `OSOME_MIN_LEXICAL=0.10` (origines à moins de 0,50 : de 3 à 1 dans l'exécution 1, de 10 à 6 dans la 2ᵉ) au prix de 2 à 3 posts qui perdent leur origine sur 28 à 45. Comme les paires « entités identiques, aucun mot commun » valent **exactement 0,30**, un **seuil entre plateformes à 0,31** les écarte toutes sans toucher aux paires qui partagent un mot ; deux variantes de seuil (0,31 et 0,35) ont donc été ajoutées à la simulation. Elles n'ont **pas encore été exécutées** (le test unitaire vérifie la paire à 0,30 retenue, et à 0,31 écartée).

**Limites de ces mesures** : deux échantillons de 200 posts (28 et 45 origines : la part de 14 % à 22 % est une fourchette, pas une valeur) ; les bandes comptent la **meilleure origine de chaque post**, pas tous les liens ; la mémoire de l'index n'a pas été mesurée (estimation ~3,3 Ko par post, soit 75 à 110 Mo au maximum relevé ; le garde-fou est à 60 000 posts, le maximum relevé est 33 807 sur une fenêtre de 7 jours).

**Ordre d'activation recommandé** : (1) `OSOME_CANDIDATE_MODE=window` seul (fait : § 8.8) ; (2) ne pas activer `OSOME_ENTITY_MATCH=word` ; (3) après déploiement des variantes de seuil, relancer la simulation avec un échantillon de 800 (environ 6 à 7 minutes) et choisir entre `OSOME_MIN_LEXICAL=0.10` et `OSOME_THRESHOLD_CROSS=0.31` en regardant, en production, la part de liens par bande (métriques de la page) après quelques jours en mode `window`.

### 8.8 Décision du 5 octobre : le mode `window` devient le défaut

**Le plafond de 500 n'était pas une sélection par engagement ni par thème** : la requête d'origine (`find_similar_posts`, présente depuis le premier dépôt) prend les 500 posts antérieurs de la fenêtre classés « autres plateformes d'abord, puis du plus récent au plus ancien » (`ORDER BY CASE WHEN source_type != … THEN 0 ELSE 1 END, pub_date DESC LIMIT 500`). Ni les réponses, ni les partages, ni les thèmes n'y entrent : c'était un simple plafond de coût, devenu une fenêtre de 2 à 3 heures quand le volume a monté (~190 posts par heure). Le mode `window` n'écarte donc aucune sélection pertinente.

Changement : `PropagationDetector.CANDIDATE_MODE` vaut `window` par défaut. Même score, mêmes seuils, même filtre de conversation ; seule la couverture change (§ 8.7). Sans réglage dans le `.env`, l'analyse du lendemain du déploiement utilise l'index. Si l'index ne peut pas être chargé (erreur de base, mémoire), le lot est analysé par la méthode d'origine et un avertissement est journalisé (`[OSOME-PIPELINE] index de candidats…`) : l'analyse ne s'arrête pas.

**Après le déploiement** (`deploy.ps1`, qui redémarre les services) : lancer ⚙ ANALYSER sur `/osome` ; le journal du worker `data` (ligne `[OSOME-PIPELINE] Analyse : …`) et `GET /api/osome/pipeline/status` (`analysis.last`) indiquent `candidate_mode: window` et l'état de l'index (posts en mémoire, durée de chargement) ; « Limites connues » affiche « Chaque post est comparé à tous les posts antérieurs de sa fenêtre temporelle ». Compter ensuite les propagations par jour : on attend 600 à 1 000 par jour au lieu de 30 à 110.

**Ce que ce changement ne fait pas** : les propagations déjà enregistrées ne sont pas recalculées, et le curseur ne repasse pas sur les posts passés. Le graphe se remplira donc au rythme des nouveaux posts. Combler le creux du 11 septembre au 5 octobre (et août) est un rattrapage à lancer à part, avec le mode `window` : environ 0,08 s par post, soit de l'ordre de 2 à 3 heures pour 25 jours (estimation d'après la simulation, à confirmer par le mode simulation du rattrapage avant écriture).

### 8.9 Constat du 5 octobre au soir : analyse « 0 post analysé, partielle »

**Ce que montrait la page** (après le déploiement du § 8.8) : dernier passage d'analyse « il y a 4 h », **0 post analysé, 0 propagation, partielle, 852 posts en attente** ; en revanche les rattrapages lancés à la main (21 → 25 août : 19 976 posts, 1ᵉʳ → 11 septembre) se terminaient normalement et leurs jours n'étaient plus signalés comme sans propagation.

**Défaut reproduit en local** (mais voir § 8.10 : il n'est pas établi qu'il ait causé cet incident) : l'analyse incrémentale préparait l'index pour **l'enveloppe** des 500 posts du lot, triés par date d'**insertion**. Un seul post dont la date de **publication** est ancienne ou aberrante (2011, 1970, 2099…) faisait charger tout l'intervalle qui le sépare des autres, par tranches de 12 h : reproduit sur PostgreSQL local avec un post de 2011, **10 964 requêtes et 162 s sur une base de 600 posts** (une date de 1970 en demanderait environ 41 000). Le budget de temps de l'analyse (1 500 s) était épuisé avant le premier post : statut « partielle », 0 post, et le même lot revenait à chaque passage. Les rattrapages et la simulation n'étaient pas touchés : ils trient les posts par date de publication et les préparent par petits groupes.

**Correctif** (`Flask/candidate_index.py`, `Flask/osome_pipeline.py`) :

- l'index charge **l'union des fenêtres** des posts du lot, et non leur enveloppe : un post isolé ne coûte que sa propre fenêtre (au plus 168 h, soit 14 tranches) ;
- un post dont la fenêtre n'est pas chargée est traité par la **méthode d'origine** au lieu de recevoir une réponse partielle (compteur `fallback` dans le résumé de l'index) ;
- l'analyse incrémentale avec index procède par **tranches de 100 posts** (ordre d'insertion, celui du curseur), chacune analysée par date de publication croissante ; **le curseur n'avance qu'à la fin d'une tranche** : une tranche interrompue est reprise depuis son début (l'enregistrement d'une propagation est idempotent), aucun post n'est sauté ;
- tests (`test_candidate_index.py`) : 9 tests, qui **échouent tous sur l'ancien code** et passent sur le nouveau, dont un cas complet sur PostgreSQL (lot de 301 posts avec un post de 2011 : analysé en quelques secondes, statut « ok »).

**À confirmer en production** (deux lectures, sans risque) : (1) la ligne `[OSOME-PIPELINE] Analyse : …` du passage de 19 h 30 (champ `index.coverage_hours`, durée) ; (2) les posts insérés depuis 24 h ont-ils des dates de publication très anciennes (`SELECT MIN(pub_date), COUNT(*) FILTER (WHERE pub_date < NOW() - INTERVAL '10 days') FROM social_posts WHERE created_at > NOW() - INTERVAL '24 hours'`).

**Contournement d'ici au déploiement du correctif** : `OSOME_CANDIDATE_MODE=recent` dans le `.env`, puis redémarrage du worker `data` : l'analyse reprend avec la méthode d'origine (aucune dépendance à l'index). À retirer après le déploiement.

**Affichage corrigé dans la foulée** : « prochain passage » était calculé en UTC alors que le calendrier est en heure de Paris (la page annonçait 02:05 pour un calendrier à 00:05 et 04:05). Le prochain passage est maintenant calculé dans le fuseau de l'application, heure d'été comprise (test avec horloge simulée).

**Alerte « 2026-08-25 : au moins 500 posts mais aucune propagation »** : exacte et attendue. Le rattrapage du 21 août s'arrêtait au 25 **exclu** (`until` n'est pas inclus) ; le 25 août n'a pas été rattrapé. Pour le combler : 2026-08-25 → 2026-08-26.

### 8.10 Premier passage après correctif (6 octobre, 00:02 heure de Paris) : le correctif fonctionne, la cause de l'incident reste ouverte

Ligne du journal du worker `data` (`[OSOME-PIPELINE] Analyse`) :

| Mesure | Valeur |
|---|---|
| Statut | `ok`, `caught_up: True`, `backlog: 0` (852 en attente avant) |
| Posts analysés / propagations détectées et enregistrées / erreurs | 852 / 181 / 0 |
| Durée | 40,6 s (soit 0,048 s par post, index compris) |
| Mode | `window` |
| Index | 12 849 posts en mémoire, **72,3 h** de couverture, 4,49 s de calcul des caractéristiques, 0 écarté (`trimmed`), **0 repli** sur la méthode d'origine (`fallback`) |

- **Taux de détection : 181 sur 852, soit 21 %**, dans la fourchette de la simulation du 5 octobre (14 à 22,5 %). La prédiction (1 % avec le plafond de 500 candidats, 18 % avec toute la fenêtre) se vérifie en production.
- **Charge** : 40 s pour 852 posts ; l'index tient dans environ 13 000 posts (la simulation en avait relevé 22 000 à 34 000 sur des échantillons plus étalés), loin du garde-fou de 60 000.
- **Ce que ce passage ne confirme PAS** : la couverture de 72,3 h et `fallback: 0` montrent que **ces 852 posts ne contenaient aucun post à date de publication ancienne ou aberrante**. Ce sont, d'après le compte, les mêmes 852 posts que ceux annoncés « en attente » lors de l'incident. L'hypothèse du § 8.9 (un post aberrant qui ferait charger des années) **n'explique donc pas** leur blocage. Le défaut décrit au § 8.9 est réel et reproduit, il est corrigé, mais **la cause du passage de 19 h 30 (0 post analysé, partielle) n'est pas établie**.
- **Pistes restantes** (par ordre de vraisemblance, aucune vérifiée) : (1) un passage lancé avec le budget de 45 s du repli web de la route (`/analyze`, si l'envoi à Celery a échoué pendant l'interruption des services) : le chargement de l'index dans gunicorn aurait suffi à épuiser ce budget avant le premier post ; (2) une base très chargée au moment du passage (rattrapages d'août en parallèle sur la file `slow`) ; (3) un arrêt de service pendant le passage. La ligne `[OSOME-PIPELINE] Analyse` de ce passage, si elle est dans le journal (`trigger`, `seconds`, `index`), tranchera.
- **Corrigé ensuite** : la tâche Celery passait toujours `trigger='beat'` à l'analyse, même lancée depuis le bouton ⚙ ANALYSER. Les boutons (⚙ ANALYSER, collecte + analyse) envoient maintenant `trigger='manual'` ; le passage planifié reste `beat`, et le repli web de la route reste `web`. L'état enregistré et le journal disent donc d'où vient un passage. Dans le panneau, « ✓ à jour » devient « ✓ à jour au dernier passage » quand des posts sont arrivés depuis (il décrit le passage, pas l'instant présent).

### 8.11 Chronologie de la coupure d'août (éléments fournis par l'administrateur, 6 octobre)

Quatre pièces de l'époque ont été communiquées : trois scripts de diagnostic (`diag_osome_20260803.py`, `diag_worker_ram.py`, `diag_neutral_social.py`) et un relevé de console du 10 août (`DEQUOI.md`, heures des journaux en heure d'Europe). Ce qu'elles établissent, et ce qu'elles n'établissent pas :

- **3 août** : un script de diagnostic OSoME est écrit (tables sociales, propagations des 7 derniers jours, caches Redis, présence de journaux OSoME dans les workers sur 24 h). On cherchait donc déjà, ce jour-là, pourquoi OSoME ne produisait plus : cela coïncide avec le début de la coupure mesurée (semaine du 3 août : 9 lignes seulement).
- **10 août, crise mémoire et files saturées** : RAM 23 Gio dont 20 utilisés, **swap 4,3 sur 9 Gio (47 %)** ; marges mémoire des workers (`MemoryMax` systemd) de 285 à 429 Mo sur `slow` et `llm`, 650 à 720 Mo sur `data` ; à 12 h 54, `Soft time limit (540 s)` sur une tâche du worker `data`, `Hard time limit (600 s)` sur `llm`, et **« missed heartbeat » simultané** des workers `stream`, `worker`, `data` et `slow` ; à 16 h 51, `geopol.rag.reindex_incremental` dépasse sa limite de 2 700 s dans `slow` (processus tué, SIGKILL) ; 200 erreurs par heure dans `geopol-worker` (12 h 53) et 208 dans `geopol-data-worker` (17 h 25) ; file `data` à 9 puis **34 tâches pour une seule place** (`--concurrency=1`), file `slow` à 21 tâches.
- **Après les correctifs du 10 août (relevé de 17 h 38)** : swap 790 Mo (9 %), RAM utilisée 15,4 Gio, mais `slow` à 95 % de sa limite (marge 285 Mo) et `llm` à 85 %.
- **OSoME le 10 août** : le cache du tableau de bord affiche **0 nœud, 0 lien** (139 octets) à 12 h 53 **et encore à 17 h 25**, après les correctifs : la coupure a continué 15 jours après cette séance (reprise partielle le 26 août). Ce que cette séance corrigeait n'a donc pas suffi à relancer l'analyse de propagation ; les pièces de fin août (reprise) et de début septembre (seconde coupure, 1ᵉʳ → 9 septembre) restent à examiner.
- **Collecte** : 3 276 puis 4 130 posts sociaux en 24 h le 10 août, 885 puis 1 187 articles : la collecte tournait.
- **Non établi par ces pièces** : l'hypothèse de tâches « envoyées dans le vide » (mauvaise file) : on y voit de la congestion, des morts de processus et de la mémoire saturée, pas un envoi vers une file sans consommateur. Elle peut figurer dans les pièces suivantes.
- **Redémarrage quotidien des workers** : confirmé le 6 octobre (`systemctl cat geopol-workers-restart.timer` : « Daily restart of GEOPOL Celery workers at 04:00 », `OnCalendar=*-*-* 04:00:00`, `Persistent=true`). Les workers `slow`, `llm` et `stream` avaient bien démarré à 04:00 le 10 août. Un rattrapage en cours à ce moment-là est interrompu : sa chaîne s'arrête (« à poursuivre » dans le panneau) et se relance sans perte à partir du curseur.
- **`diag_neutral_social.py`** : le diagnostic y affirme déjà que les posts neutres à 0,0 dont la **confiance est supérieure à 0 sont légitimement neutres et ne doivent pas être retraités**. La boucle `reanalyze_neutral_loop` ne filtre toujours pas sur la confiance (comptage total, comptage restant, sélection du lot) : elle ré-analyse ces posts à chaque lot. Correction possible en trois conditions SQL ; coût actuel à mesurer avec ce script.

**Pièces suivantes (20 et 21 août) et état mémoire du 6 octobre**

- **20 août (`deploy_slow_worker_fix_20260820.ps1`)** : « fix slow-worker RAM : `reanalyze_neutral_loop` 6×/jour → 2×/jour, délai 20 → 60 s, `max_total` 10 000 → 5 000 ». Le code actuel a bien un délai de 60 s et un plafond de 5 000, mais la boucle est **chaînée après chaque collecte** (`fetch_social_auto` → `fetch_and_analyze`, Beat toutes les 4 h) : 6 fois par jour. Le passage à 2×/jour n'est plus visible dans le code : réglage modifié depuis, ou perdu dans une refonte (à voir dans les pièces de fin août).
- **20-21 août (architecture des workers)** : étape 1 (RAG sur `slow`, SpaCy NER sur `data`, `security_governance` hors de `slow`, cibles de mémoire : `slow` < 3 Go, `data` < 2,5 Go), étape 2 (BGE-M3 isolé en micro-service HTTP sur `127.0.0.1:5099`, `RagEmbedder` devenu client HTTP), correctif BGE du 21 août (sans `--preload`, plus de repli local de +1,5 Go). La reprise partielle des propagations (26 août) vient environ 5 jours après : compatible, **non prouvé**.
- **Mémoire des workers le 6 octobre, vers 01 h 30** (`diag_worker_ram.py`) : `slow` 3,8 Go (pic 5,1 Go, limite 7,8 Go, marge 2,7 Go) ; `data` 4,0 Go (limite 5,0 Go, marge 778 Mo) ; `worker` 1,6 Go (limite 2,0 Go, **marge 372 Mo**) ; `stream` 352 Mo (limite 800 Mo, **marge 416 Mo**) ; `llm` 1,3 Go (limite 4,4 Go) ; RAM système 6,6 Go disponibles, swap 1,5 Go (16 %). Les limites ont été rééquilibrées depuis août (`slow` 5,4 → 7,8 Go, `worker` 8,0 → 2,0 Go, `stream` 1,5 → 0,8 Go, `llm` 3,0 → 4,4 Go). Les cibles de l'étape 1 (`slow` < 3 Go, `data` < 2,5 Go) ne sont pas atteintes aujourd'hui. L'index de candidats (~100 Mo) tient largement dans la marge de `slow`.

**Pièces de fin août (plan de réparation, relevé d'erreurs du 25 août, correctifs des 28 et 29 août)**

- **Plan de réparation des workers (10 août)** : chaque worker appelait `create_app()` et chargeait toute l'application (environ 2,5 Go chacun, soit une dizaine de Go gaspillés) ; solution : un profil de modules par worker (`CELERY_WORKER_TYPE`, `WORKER_PROFILES`) et des limites mémoire revues à la baisse. C'est l'origine des profils actuels.
- **Relevé du 25 août (après déploiement QuantLab)** : sur `slow`, `rag.reindex_incremental` dépasse sa limite de 2 700 s (SIGKILL), le micro-service d'embedding BGE ne répond pas (« timed out, pas de repli local », cinq fois, toutes les 5 minutes : boucle de nouvelles tentatives sans fin), erreur SQL de l'indexeur social (`'now'` littéral SQLite sous PostgreSQL) ; sur `data`, plusieurs erreurs de connecteurs (World Bank, OCHA, COMTRADE, UCDP) ; sur `llm`, des 429 dont le décompte brut était un artefact (environ 96 appels par 24 h, une vingtaine de vrais 429 : pas de sur-consommation).
- **28 août** : disjoncteur pour BGE (3 échecs, 10 minutes de pause), correction SQL de l'indexeur, version UCDP. **29 août** : correction de l'indexeur de conflits, lots BGE de 32 à 16 et délai de 300 à 120 s, **Beat de la réindexation RAG de toutes les 30 minutes à toutes les 2 heures** (pour réduire la pression sur le CPU).
- **Chaîne RSS → sentiment** (`deploy_sentiment_pipeline_fix.ps1`, non daté, entre le 21 août et le 13 septembre) : cause racine des articles `deferred` : collecte RSS sur la file `data` sans RoBERTa. **Ré-analyse hors ligne** (`deploy_backfill_sentiment.ps1`) : tous les services arrêtés, `backfill_articles_sentiment.py --days 30`.
- **Ce que ces pièces suggèrent pour la coupure OSoME, sans le prouver** :
  1. **Le worker `slow` (une seule place) était monopolisé** par la réindexation RAG (tâches de 45 minutes, déclenchées toutes les 30 minutes, avec des délais BGE) : la boucle de ré-analyse du sentiment, qui y tourne aussi, accumulait du retard ;
  2. **La file `data` était saturée pour une seule place** (34 tâches le 10 août) et ses tâches **expiraient en file** : cinq tâches de la file `data` sont reçues puis jetées dans la même seconde (« Discarding revoked task ») dans le relevé du 10 août à 17 h 24, ce qui est le signe d'une péremption (`expires`). L'analyse de propagation est envoyée avec `expires: 21600` (6 h) : si elle attend plus de 6 heures derrière d'autres tâches, elle est jetée sans bruit. **Aucune pièce ne montre directement ce sort pour `analyze_propagation`** ; c'est la piste la plus cohérente avec « des analyses qui ne s'exécutent pas » et elle se vérifie dans le journal du `data-worker` de la période (lignes « Discarding revoked task: Flask.tasks.scheduled_tasks.analyze_propagation »), si ce journal existe encore.
- Les pièces du 30 août propres à OSoME restent à examiner.

**Pièces du 31 août, propres à OSoME**

- **`deploy_osome_filter_20260831.ps1`** : « filtre 3 niveaux : cross-platform **0,50**, intra-différent **0,70**, même fil ignoré » ; correction des thèmes (`is_active` → `active`, colonne réelle sous PostgreSQL) ; « **LIMIT 500 candidats + tri autres plateformes d'abord** » ; redémarre `geopol-worker` et `geopol-beat` (« la propagation tourne sur la file `celery` » : l'analyse est routée aujourd'hui vers `data`).
- **`backfill_osome_propagation.py`** (autonome, workers coupés) : 30 jours par défaut, lecture par `pub_date` croissante avec `OFFSET`, ne saute pas les posts déjà dans une cascade, met à jour le repère Redis à la fin ; `deploy_osome_backfill_20260831.ps1` le dépose et propose un essai à blanc ; `diag_osome_coverage.py` compare posts et propagations par semaine ; le repère d'alors est `MAX(node_timestamp)`.
- **Le plafond de 500 candidats date de ce déploiement** (il y est annoncé comme une modification), ce qui confirme l'intuition de l'administrateur : une protection contre l'engorgement du pipeline. Il classe « autres plateformes d'abord, puis du plus récent », sans engagement ni thème (§ 8.8).
- **Écart sur les seuils, à expliquer** : le message du 31 août annonce 0,50 et 0,70 ; le code du premier dépôt (28 septembre) a **0,30 et 0,50**. Soit le message est inexact, soit les seuils ont été abaissés entre le 1ᵉʳ et le 28 septembre.
- **Hypothèse, à confirmer** : la **seconde coupure (1ᵉʳ → 9 septembre : 15 nœuds le 31 août, puis aucun)** pourrait être l'effet du filtre strict du 31 août, et le « changement de régime » du 11 septembre (30 à 110 par jour) l'effet d'un abaissement des seuils. Avant ce filtre, du 26 au 30 août, la détection donnait **141 à 693 propagations par jour**, soit 3 à 14 % des posts, le même ordre de grandeur que le mode fenêtre d'aujourd'hui (14 à 22 %), alors que le plafond de 500 seul donne 1 %.
- **Lien avec les liens faibles (§ 8.2)** : le poids des entités vaut exactement 0,30 ; avec un seuil entre plateformes à 0,30, deux posts sans aucun mot commun mais aux mêmes entités passent. Avec 0,50, c'est impossible. La simulation rejoue donc aussi 0,40 et 0,50 : le choix du seuil sera fait sur ses chiffres, pas sur cette hypothèse.

**Pièces du 9 et du 13 septembre : les trois régimes sont maintenant datés**

- **13 septembre, `deploy_osome_threshold_fix.ps1`** : « Fix OSoME propagation : **seuils trop stricts depuis le 31 août** ; cross-platform 0,50 → 0,30, intra 0,70 → 0,50 » ; redémarre `data-worker` et gunicorn ; test avec `analyze_propagation` sur la file `data`. C'est la confirmation, de la main de l'administrateur, de l'hypothèse posée plus haut : la seconde coupure (15 nœuds le 31 août, aucun du 1ᵉʳ au 9 septembre) vient du filtre à 0,50 / 0,70 déployé le 31 août.
- **9 septembre, `diag_bge_and_purge.py`** : purge de la file Redis `default` (**9 tâches, dont `precompute_correlations`, qui s'y accumulaient faute de route : « à router vers `data` »**). C'est un exemple direct de tâches envoyées dans une file **sans consommateur**, l'hypothèse de l'administrateur. État du dépôt au 28 septembre : file par défaut `celery` (consommée par `worker`), `precompute_correlations` routée vers `data` ; 11 entrées Beat sans file explicite (alertes, rapport quotidien, couches carte, etc.) vont à `celery`, qui a un consommateur.
- **9 septembre, BGE-M3** (`diag_bge_model.py`, `fix_bge_symlink.py`, `bge_embed_service.py`) : le micro-service ne répondait pas sur `127.0.0.1:5099` ; le script de contrôle au démarrage (`/usr/local/bin/check-bge-model.sh`) cherchait le modèle sous `/var/backups/bge-model/bge-m3-onnx`, absent ; corrigé par un lien symbolique vers `/root/.cache/huggingface/bge-m3-onnx`. Un BGE indisponible fait expirer les réindexations RAG (limite de 2 700 s) dans `slow` et aggrave la monopolisation de ce worker (§ ci-dessus).

**Chronologie consolidée de la détection de propagations**

| Période | Régime | Cause (source) |
|---|---|---|
| avril → début août | 1 500 à 21 000 par semaine | normal |
| 4 → 25 août | aucune | crise des workers : mémoire et swap saturés, processus tués, files saturées dont les tâches expirent, ML dans un worker dont les tâches n'arrivent pas ; réparations des 10, 20-21 et 28-29 août (pièces ci-dessus) |
| 26 → 30 août | 141 à 693 par jour (3 à 14 % des posts) | reprise partielle |
| 31 août → 13 septembre | quasi nulle | filtre à 0,50 / 0,70 et plafond de 500 candidats (31 août), **confirmé par la note du 13 septembre** |
| 13 septembre → 5 octobre | 30 à 110 par jour (1 à 2 %) | seuils 0,30 / 0,50 rétablis, mais plafond de 500 candidats (2 à 3 h de recherche) |
| depuis le 5 octobre | environ 21 % des posts | mode `window` (§ 8.8, 8.10) |

**Relevé du 6 octobre sur les 48 233 articles `deferred`** : sentiment, confiance et score RoBERTa tous à zéro : ces articles n'ont **jamais été analysés** (le script autonome ne les a pas touchés). La barre de presse ne les compte plus ; ils sortiront de la fenêtre de 30 jours de la fiche d'ici le 13 octobre environ. Leur ré-analyse ne concerne donc plus que l'historique (modules qui moyennent le sentiment sur plus de 30 jours) : elle peut se faire en tâche de fond, par tranches, sans arrêt du site.
