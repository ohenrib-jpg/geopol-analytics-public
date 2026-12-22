# ARCHIVISTE v4 — AUDIT MODULE, INTÉGRATION, FONCTIONNEL

**Objet :** audit du module Archiviste v4 à la suite des anomalies trouvées lors des tests du package.
**Auteur :** Cline (agent d'audit)
**Date :** 20/12/2026
**Statut :** guide de correction — à exécuter par l'auteur, une PR par défaut.

---

## 1. CONTEXTE ET MÉTHODE

Trois audits ont été menés :

1. **Audit du module** : lecture du code interne d'`Flask/archiviste_v4` (base, ingestion, recherche, cache, routes, config).
2. **Audit d'intégration** : insertion du module dans le logiciel (app_factory, Celery Beat, dépendances cross-module, workers, double base).
3. **Audit fonctionnel** : promesses (pages, API, méthodologie) vs réalité, données utilisées, fraîcheur, comportement en cas d'échec (règles de `REGLES_DU_PROJET.md`).

Sources : code du module, `Flask/app_factory.py`, `Flask/tasks/scheduled_tasks.py`, `Flask/database_paths.py`, `Flask/AUDIT_FONCTIONNEL_2026-12.md`, `REGLES_DU_PROJET.md`.

---

## 2. AUDIT DU MODULE (code interne)

### 2.1 Fichiers du module

| Fichier | Rôle | État |
|---|---|---|
| `archiviste_v4/__init__.py` | Export | OK |
| `archiviste_v4/app_integration.py` | Service factory `ArchivisteV4Service`, blueprint | OK (voir 2.6) |
| `archiviste_v4/config.py` | Configuration, sources, périodes, DB | Voir 2.2 |
| `archiviste_v4/core/database.py` | `ArchivisteDatabaseV4` : SQLite, documents, chaînes causales | Voir 2.3 |
| `archiviste_v4/core/resilient_archivist.py` | Archiviste multi-sources résilient | Non lu en détail |
| `archiviste_v4/core/research_engine.py` | Moteur de recherche avec apprentissage | Non lu en détail |
| `archiviste_v4/core/cache_manager.py` | `AdaptiveCache` (mémoire vive uniquement) | Voir 2.5 |
| `archiviste_v4/core/document_ingester.py` | Ingestion PDF / reclassification | Voir 2.4 |
| `archiviste_v4/routes/api_routes.py` | Endpoints REST `/archiviste-v4/api/*` | Voir 2.6, 2.7 |
| `archiviste_v4/routes/frontend_routes.py` | Routes HTML frontend | OK |
| `archiviste_v4/periods.py`, `async_utils.py` | Périodes historiques, utils async | OK |
| `archiviste_v4/tests/` | Tests (clé API, coroutines) | Partiels |

### 2.2 Anomalie A1 — Deux bases de données Archiviste

`Flask/database_paths.py` déclare deux bases distinctes :

- `archiviste_v4` → `instance/archiviste_v4.db` (ligne 58)
- `archiviste` → `instance/archiviste.db` (ligne 59)

`config.py` (ligne 309) utilise `ARCHIVISTE_DB_PATH` avec défaut `instance/archiviste_v4.db`.

`core/database.py` (ligne 140) utilise `get_database_path('archiviste.db')` si aucun chemin n'est passé.

**Conséquence :** le module écrit dans une base (`archiviste_v4.db` via config) tandis que d'autres appels ciblent `archiviste.db`. Le relevé serveur A15 (B1.6) confirme : *« Deux archiviste_v4.db : celle de Flask/instance est vide. »*

**Risque :** données dispersées, recherches qui ne trouvent rien, santé dégradée, tests qui ciblent une base vide.

### 2.3 Anomalie A2 — `geopol_fold` non maîtrisée

`core/database.py` appelle `geopol_fold(...)` dans `search_documents` et `search_causal_chains`, ainsi que `fold_text`, `term_stem`, `word_pattern`, `term_variants`, `STOPWORDS`.

Il faut vérifier que `geopol_fold` existe bien dans ce module et qu'elle est déterministe (accents, casse). Si elle est absente ou changeante, les recherches retournent des résultats incohérents entre appels.

### 2.4 Anomalie A3 — Ingestion documentaire sans contrôle de doublon par SHA256

`record_provenance` fait un `INSERT OR REPLACE` sur `document_provenance` clé par `(document_id, source_file)`. La table `document_content` n'a pas de contrainte d'unicité sur `sha256` visible dans le code lu. `provenance_by_sha256` existe mais n'est pas appelée à l'ingestion pour rejeter un doublon.

**Risque :** doublons de sections à la réingestion, gonflement de la base, statistiques fausses.

### 2.5 Anomalie A4 — Cache en mémoire vive uniquement

`AdaptiveCache` (cache_manager.py) est purement en mémoire (`max_size=1000`, TTL 1h). Il est perdu à chaque redémarrage de worker et n'est pas partagé entre les processus Celery / gunicorn.

**Conséquence :** le pré-calcul de `precompute_archiviste_contexts` stocke dans Redis (clé `archiviste:tq:*`) mais le service utilise son propre cache mémoire. Deux couches de cache non synchronisées.

### 2.6 Anomalie A5 — Endpoint `/api/health` usurpe la version

`api_routes.py` déclare :

```python
'service': 'archiviste_v5',
'version': '5.1.0',
```

Le module est **v4**, le blueprint s'appelle `archiviste_v4_api`, mais la santé se prétend `archiviste_v5` en version `5.1.0`. Mensonge sur l'identité du service (règle 5 de `REGLES_DU_PROJET.md` : *« Une étiquette dit la vérité »*).

### 2.7 Anomalie A6 — Endpoint `/api/temporal-query` couplage fort et SQL brut

L'endpoint `/temporal-query` exécute du SQL brut sur PostgreSQL via `service.db_manager.get_connection()` sur les tables `articles`, `social_posts`, `pm_personnalités`, `pm_daily_aggregates`. Il interroge aussi Redis (`sec:widget_data`, `sec:threats:*`) et RAG FAISS.

Problèmes :
- Requêtes SQL avec `INTERVAL '{days} days'` injecté dans la chaîne — fragile si `days` n'est pas strictement entié.
- Pas de gestion de l'absence de table : si `articles` n'existe pas, l'erreur est attrapée et le champ retourne `[]` silencieusement. L'utilisateur ne sait pas si la source est absente ou vide (règle 1 de `REGLES_DU_PROJET.md` : *« Une donnée absente reste absente »*).
- Le cache `archiviste:tq:` est partagé avec `precompute_archiviste_contexts` (même clé, même hash MD5 de `query:days`) — cohérence à vérifier.

---

## 3. AUDIT D'INTÉGRATION (dans le logiciel)

### 3.1 Anomalie B1 — Archiviste absent des profils de workers Celery

`app_factory.py` initialise le blueprint Archiviste V4 **uniquement si `not _is_worker`** (ligne 273). Donc :

- Sur les workers Celery (`data`, `slow`, `llm`, `worker`), Archiviste n'est **pas chargé**.
- Pourtant, trois tâches Celery ciblent Archiviste sur la queue `data` :
  - `archiviste-contexts-precompute` (`precompute_archiviste_contexts`, toutes les 6 min)
  - `archiviste-ensure-seeded` (dimanche 5h10)
  - `archiviste-ingest-local-sources` (1er du mois 4h30)

`precompute_archiviste_contexts` appelle `_get_app()` puis `current_app.blueprints.get('archiviste_v4_api')` et un `test_client` pour poster sur `/archiviste-v4/api/temporal-query`. Si le blueprint n'est pas enregistré (worker), l'appel retourne 404 ou échoue silencieusement.

**Conséquence :** les tâches planifiées Archiviste tournent dans le vide sur les workers, ou échargent le worker gunicorn.

### 3.2 Anomalie B2 — Pré-calcul par appels HTTP internes inefficace

`precompute_archiviste_contexts` utilise `current_app.test_client()` pour faire un POST HTTP en local sur `/archiviste-v4/api/temporal-query`, avec un `time.sleep(0.5)` entre chaque requête.

25 requêtes (10 PM + 8 matériaux + 5 zones + 10 consumer) × 0,5 s = **12,5 s minimum** de throttling, plus le temps de chaque requête. `time_limit=600`, `soft_time_limit=540` — large mais le modèle est lent et séquentiel.

Mieux : appeler directement la fonction métier (service ou route handler) sans passer par la pile HTTP Flask.

### 3.3 Anomalie B3 — `reclassify_sections` appelé à chaque pré-calcul

`precompute_archiviste_contexts` appelle `reclassify_sections(ArchivisteDatabaseV4())` à chaque exécution (toutes 6 min). Le commentaire dit *« une seule fois par version »*. Rien ne garde en mémoire la version déjà traitée.

**Risque :** réécriture inutile des sections à chaque passage, charge base CPU.

### 3.4 Anomalie B4 — Double écriture Redis + Tier-2 SQLite

`precompute_archiviste_contexts` stocke via `redis_set` (Redis + Tier-2 SQLite simultané). Le cache `archiviste:tq:` est aussi lu par `/temporal-query`. Si Redis évince (politique `allkeys-lru`, voir AUDIT B1.5) ou si Tier-2 diverge, les deux lecteurs ne voient pas la même chose.

### 3.5 Anomalie B5 — Aucun test d'intégration Archiviste → Celery → app_factory

Les tests existants (`test_api_key_management.py`, `test_coroutine_resolution.py`) testent des unités isolées. Aucun test ne vérifie que :
- le blueprint Archiviste est enregistré sur gunicorn,
- les tâches Celery Archiviste trouvent le blueprint,
- `/temporal-query` répond 200 avec des données réelles.

---

## 4. AUDIT FONCTIONNEL (promesses vs réalité)

### 4.1 Ce que le module promet

- Analyse résiliente d'une période historique avec thème (`/api/resilient-analysis`).
- Liste des périodes (`/api/periods`).
- Suggestions d'enrichissement (`/api/enrichment-suggestions`).
- Statistiques mémoire + documents + chaînes causales (`/api/memory-stats`).
- Statut des sources (`/api/sources/status`).
- Comparaison de périodes/thèmes (`/api/compare`).
- Requête temporelle cross-module (`/api/temporal-query`).
- Santé du service (`/api/health`).

### 4.2 Ce qui est réellement vérifié

| Fonction | Promesse | Réalité | Écart |
|---|---|---|---|
| Santé | `'status': 'ok'` | base vide → `'degradé'` | OK mais étiquette v5/5.1.0 fausse |
| Recherche documents | plein texte + filtres | `geopol_fold` non vérifié | Inconnu |
| Chaînes causales | CRUD + validation | `repair_self_loop_chains` existe | OK |
| Temporal-query | agrège RSS, social, RAG, politico, sécurité | SQL brut, silencieux si table absente | Donnée absente non signalée |
| Precompute | met en cache 25 sujets | appels HTTP lents, worker sans blueprint | Inefficace |

### 4.3 Comportement en cas d'échec

- `/temporal-query` : si PostgreSQL est absent ou la table manque, l'exception est loggée en WARNING et le champ retourne `[]`. L'utilisateur voit un résultat vide sans savoir si la source est en échec (viole règle 4 de `REGLES_DU_PROJET.md` : *« Une source qui échoue le dit »*).
- `analyze_period_resilient` : exceptions attrapées, retourne `{'success': False, 'error': ...}` — correct.
- `precompute_archiviste_contexts` : exception globale attrapée, retourne `{'success': False, 'error': ...}` — correct, mais les requêtes individuelles échouent silencieusement.

---

## 5. SYNTHÈSE DES ANOMALIES (ID + gravité)

| ID | Domaine | Anomalie | Gravité |
|---|---|---|---|
| A1 | Base | Deux bases `archiviste.db` / `archiviste_v4.db`, l'une vide | Bloquant |
| A2 | Recherche | `geopol_fold` / helpers non maîtrisés | Majeur |
| A3 | Ingestion | Pas de dédoublon par SHA256 à l'ingestion | Majeur |
| A4 | Cache | Cache mémoire seul, non partagé, non persistant | Majeur |
| A5 | Identité | Santé dit `archiviste_v5` / `5.1.0` | Mineur (vérité des données) |
| A6 | temporal-query | SQL brut, absence de source silencieuse | Majeur |
| B1 | Intégration | Archiviste absent des workers Celery, tâches dans le vide | Bloquant |
| B2 | Intégration | Pré-calcul par appels HTTP internes + throttle 0,5s | Majeur |
| B3 | Intégration | `reclassify_sections` à chaque pré-calcul | Mineur |
| B4 | Intégration | Double écriture Redis/Tier-2, risque de divergence | Majeur |
| B5 | Tests | Aucun test d'intégration Archiviste/Celery | Mineur |
| F1 | Fonctionnel | `/temporal-query` ne signale pas les sources en échec | Majeur |

---

## 6. CONCLUSIONS ET AXES D'AMÉLIORATION

### 6.1 Constat global

Le module Archiviste v4 est **fonctionnel en unité** (ingestion, recherche, chaînes causales, santé dégradée gérée), mais **fragile en intégration** :

- Il n'est pas chargé sur les workers Celery qui exécutent pourtant ses tâches planifiées.
- Son pré-calcul passe par des appels HTTP internes lents et séquentiels.
- Sa base de données est dupliquée (deux fichiers, l'un vide).
- Son cache n'est pas persistant ni partagé.
- Son endpoint de requête temporelle cache les échecs de sources derrière des tableaux vides.

### 6.2 Axes d'amélioration avec procédures de correction

Chaque correction doit s'accompagner d'un test qui échoue d'abord sur l'ancien code, puis passe (règle de `REGLES_DU_PROJET.md`).

#### A1 — Unifier la base de données Archiviste

**Procédure :**
1. Choisir une base canonique : `instance/archiviste_v4.db` (déjà utilisée par `config.py`).
2. Dans `core/database.py`, forcer `db_path = get_database_path('archiviste_v4.db')` par défaut au lieu de `get_database_path('archiviste.db')`.
3. Supprimer `instance/archiviste.db` (vide) ou le renommer en `.bak`.
4. Mettre à jour `database_paths.py` pour ne déclarer qu'une seule entrée `archiviste_v4`.
5. Test : vérifier qu'une ingestion écrite via `ArchivisteDatabaseV4()` est lisible par une nouvelle instance sans argument.

#### A2 — Maîtriser `geopol_fold`

**Procédure :**
1. Vérifier que `geopol_fold` est définie dans `core/database.py` et qu'elle est importable depuis `api_routes.py`.
2. Ajouter un test unitaire : `geopol_fold("pétrole") == geopol_fold("petrole")` et déterministe sur plusieurs appels.
3. Documenter le comportement (accents, casse, ponctuation).

#### A3 — Dédoublon par SHA256 à l'ingestion

**Procédure :**
1. Dans `document_ingester.py`, avant d'insérer une section, appeler `provenance_by_sha256(sha256)` ; si une entrée existe, sauter l'insertion ou faire un `INSERT OR REPLACE` sur `document_content` clé par `sha256`.
2. Ajouter une contrainte `UNIQUE(sha256)` sur `document_content` par migration.
3. Test : ingérer deux fois le même document, vérifier qu'il n'y a qu'une seule section.

#### A4 — Cache persistant et partagé

**Procédure :**
1. Remplacer `AdaptiveCache` (mémoire seule) par un cache Redis-backed pour le service Archiviste, avec clé `archiviste:cache:<theme>:<period>:<keywords>`.
2. Garder un cache mémoire L1 pour les lectures rapides, mais Redis comme L2 partagé.
3. Test : vider le cache mémoire d'un worker, vérifier que la valeur est encore lisible via Redis depuis un autre worker.

#### A5 — Corriger l'étiquette de santé

**Procédure :**
1. Dans `api_routes.py`, `/api/health`, remplacer `'service': 'archiviste_v5'` par `'service': 'archiviste_v4'` et `'version': '5.1.0'` par `'version': '4.0.0'`.
2. Test : appeler `/api/health`, vérifier que `service == 'archiviste_v4'`.

#### A6 — Signaler les sources en échec dans `/temporal-query`

**Procédure :**
1. Dans chaque bloc de source (RSS, social, RAG, politico, sécurité, stratégique), capturer l'exception et ajouter un champ `source_errors` au résultat : `{source: 'rss', error: str(e), available: False}`.
2. Retourner un code 200 avec `success: True` mais `partial: True` si au moins une source a échoué, ou `success: False` si toutes ont échoué.
3. Test : simuler une table PostgreSQL absente, vérifier que le champ RSS contient une erreur explicite et non un tableau vide silencieux.

#### B1 — Charger Archiviste sur les workers Celery

**Procédure :**
1. Dans `app_factory.py`, ajouter `'archiviste'` à la liste `WORKER_PROFILES['data']` (et éventuellement `'slow'`).
2. Ou bien, créer une initialisation légère d'Archiviste (service sans blueprint HTTP) pour les workers, suffisante pour que `current_app.blueprints.get('archiviste_v4_api')` ne soit pas nécessaire — remplacer par un appel direct au service.
3. Test : lancer un worker Celery `data`, exécuter `precompute_archiviste_contexts`, vérifier qu'il ne lève pas d'erreur "blueprint not found".

#### B2 — Appel direct au lieu de test_client dans le pré-calcul

**Procédure :**
1. Dans `precompute_archiviste_contexts`, remplacer l'appel `client.post('/archiviste-v4/api/temporal-query', ...)` par un appel direct à la fonction métier du service Archiviste (extraire la logique de `/temporal-query` dans une fonction appelable directement).
2. Supprimer le `time.sleep(0.5)` (plus nécessaire sans pile HTTP).
3. Test : mesurer la durée d'exécution de la tâche avant/après, vérifier qu'elle est inférieure à 60 s.

#### B3 — `reclassify_sections` une seule fois par version

**Procédure :**
1. Ajouter une table `meta(key, value)` dans la base Archiviste pour stocker `reclassify_version`.
2. Avant d'appeler `reclassify_sections`, lire la version stockée ; si identique à la version courante du code, sauter.
3. Test : exécuter deux fois le pré-calcul, vérifier que `reclassify_sections` n'est appelé qu'une fois.

#### B4 — Single source of truth pour le cache `archiviste:tq:`

**Procédure :**
1. Choisir Redis comme unique point de stockage pour `archiviste:tq:*` (Tier-2 SQLite en lecture seule de secours, pas en écriture simultanée).
2. Ajouter une clé de version dans le cache pour détecter la divergence.
3. Test : écrire dans Redis, lire depuis les deux chemins, vérifier cohérence.

#### B5 — Tests d'intégration

**Procédure :**
1. Créer `archiviste_v4/tests/test_integration_celery.py` : vérifier que le blueprint est enregistré sur gunicorn et qu'une tâche Celery Archiviste trouve le service.
2. Créer `archiviste_v4/tests/test_temporal_query_integration.py` : appeler `/temporal-query` avec une requête réelle, vérifier 200 et présence de résultats.
3. Intégrer ces tests dans la CI.

#### F1 — Même procédure que A6 (signaler les échecs de source)

---

## 7. PROCÉDURE DE MISE EN ŒUVRE (résumé pour l'auteur)

| Ordre | ID | Action | Fichiers concernés |
|---|---|---|---|
| 1 | A1 | Unifier la base de données | `core/database.py`, `database_paths.py`, `config.py` |
| 2 | A5 | Corriger l'étiquette de santé | `routes/api_routes.py` |
| 3 | A2 | Vérifier `geopol_fold` | `core/database.py` |
| 4 | A3 | Dédoublon SHA256 | `core/document_ingester.py`, `core/database.py` |
| 5 | A4 | Cache Redis partagé | `core/cache_manager.py`, `app_integration.py` |
| 6 | B1 | Charger Archiviste sur workers | `app_factory.py` |
| 7 | B2 | Appel direct pré-calcul | `tasks/scheduled_tasks.py` |
| 8 | B3 | Reclassify une fois/version | `tasks/scheduled_tasks.py`, `core/database.py` |
| 9 | B4 | Single cache `archiviste:tq:` | `tasks/scheduled_tasks.py`, `routes/api_routes.py` |
| 10 | A6/F1 | Signaler échecs sources | `routes/api_routes.py` |
| 11 | B5 | Tests d'intégration | `archiviste_v4/tests/` |

**Règle d'or :** chaque PR contient un test qui échoue sur l'ancien code et passe après correction. Aucun repli chiffré ne nourrit un score ou une entrée du Trade-Bot (règle 3 de `REGLES_DU_PROJET.md`).


