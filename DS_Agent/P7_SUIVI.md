# P7 — Système Nerveux Proactif — Carnet de suivi

## Objectif
Ajouter à DS_Agent/EMMA une capacité proactive : fetch internet, injecter dans les pipelines, enrichir le contexte RAG pour DeepSeek.

Plan original : `IDEE.txt`

---

## Étapes

### Étape 1/5 — `pipeline_injector.py` ✅
- Écriture bypass SQLite direct
- `inject_articles()` → `rss_analyzer.db/articles` (dedup par link)
- `inject_flux_alert()` → `geopol.db/flux_strategiques_alerts`
- `notify_rag_update()` → POST `/api/rag/index/incremental`
- **Statut** : ✅ Terminé le 2026-03-17
- **Validation** : `python pipeline_injector.py` → 35 518 articles, 2 alertes en base

### Étape 2/5 — `web_fetcher.py` ✅
- Fetch proactif (urllib only, zéro dépendance)
- `fetch_gdelt(query)` → API GDELT v2 publique
- `fetch_multi_rss(topic)` → 8 sources mondiales
- `fetch_topic(topic)` → GDELT + RSS combinés, dedup URL
- **Statut** : ✅ Terminé le 2026-03-17
- **Validation** : GDELT 429 (rate limit normal), RSS: BBC, Al Jazeera, France24, Le Monde, DW, NPR OK
- **Note** : Reuters DNS fail sur cette machine, RTBF 404 (flux déplacé)

### Étape 3/5 — `proactive_feeder.py` + `feeder_config.json` ✅
- Daemon 10min
- `run_once()` → cycle complet (fetch → inject → notify → contexte)
- `run_daemon(interval=600)` → boucle
- Config : 4 topics (conflits, maritime, sanctions, matières premières)
- **Statut** : ✅ Terminé le 2026-03-17
- **Validation** : cycle complet 26.8s, 5 articles injectés, 1 alerte, dedup OK

### Étape 4/5 — `agent.py` modifié ⬜
- Flag `--rag` : ajoute contexte FAISS2 au prompt
- Flag `--feed` : fetch internet + inject + contexte RAG + répond
- Sans flag : comportement identique à l'actuel
- **Statut** : En cours

### Étape 3/5 — `proactive_feeder.py` + `feeder_config.json` ⬜
- Daemon 10min
- `run_once()` → cycle complet (fetch → inject → notify → contexte)
- `run_daemon(interval=600)` → boucle
- Config : topics, sources extra, cibles d'injection
- **Statut** : À faire

### Étape 4/5 — `agent.py` modifié ✅
- Flag `--rag` : ajoute contexte FAISS2 au prompt via `rag_bridge.py`
- Flag `--feed` : fetch internet (`web_fetcher`) + inject (`pipeline_injector`) + RAG + répond
- Sans flag : comportement identique à l'actuel
- **Statut** : ✅ Terminé le 2026-03-17
- **Validation** : `parse_args()` OK, `build_rag_context()` fallback OK, `read_files()` OK

### Étape 5/5 — Dashboard EMMA accessible ✅
- Flask démarré via `run.py` — port 5000
- Tous les endpoints EMMA répondent 200
- **Statut** : ✅ Terminé le 2026-03-17

| Endpoint | Status |
|----------|--------|
| `http://localhost:5000/` | ✅ 200 |
| `http://localhost:5000/dashboard` | ✅ 200 |
| `http://localhost:5000/api/omega/current` | ✅ 200 |
| `http://localhost:5000/health` | ✅ 200 |

---

## Résumé final

Le **Système Nerveux Proactif P7** est complet :

| Module | Fichier | Rôle |
|--------|---------|------|
| RAG Bridge | `rag_bridge.py` | Lecture FAISS2 via API Flask |
| Pipeline Injector | `pipeline_injector.py` | Écriture SQLite + notification RAG |
| Web Fetcher | `web_fetcher.py` | Fetch GDELT + RSS (8 sources) |
| Proactive Feeder | `proactive_feeder.py` | Daemon 10min, 4 topics configurés |
| Agent Enhanced | `agent.py` | Flags `--rag` et `--feed` |
| Config | `feeder_config.json` | Topics, seuils, sources |

### Flux complet opérationnel :
```
[topic] → fetch_topic() → inject_articles() → notify_rag()
                                 ↓
         search_rag(topic) → chunks FAISS2
                                 ↓
         prompt = fichiers + RAG chunks + articles injectés
                                 ↓
         DeepSeek → apply() → modifications fichiers
```

---

## Architecture du flux complet

```
[topic] → fetch_topic() → inject_articles() → notify_rag()
                                 ↓
         search_rag(topic) → chunks FAISS2
                                 ↓
         prompt = fichiers + RAG chunks + titre articles injectés
                                 ↓
         DeepSeek → apply() → modifications fichiers
```

## Schemas BD utilisés

### rss_analyzer.db — articles
| Colonne | Type |
|---------|------|
| id | INTEGER PK |
| title | TEXT |
| content | TEXT |
| link | TEXT (dedup key) |
| pub_date | TIMESTAMP |
| sentiment_type, sentiment_score | TEXT, REAL |
| feed_url | TEXT |
| created_at | TIMESTAMP DEFAULT CURRENT_TIMESTAMP |

### geopol.db — flux_strategiques_alerts
| Colonne | Type |
|---------|------|
| id | INTEGER PK |
| material_code | TEXT |
| title | TEXT |
| description | TEXT |
| severity | TEXT DEFAULT 'warning' |
| category | TEXT DEFAULT 'supply_chain' |
| source | TEXT DEFAULT 'GDELT' |
| region | TEXT DEFAULT 'EU27' |
| score | REAL |
| metadata | TEXT |
| created_at | TIMESTAMP DEFAULT CURRENT_TIMESTAMP |
