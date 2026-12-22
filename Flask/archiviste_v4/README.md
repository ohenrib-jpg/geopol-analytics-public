# Archiviste v4.0 - Recherche Historique Résiliente

## 📋 Statut du Projet

### ✅ PHASES 1, 2, 3, 5, 6 COMPLÉTÉES

**Phase 1 & 2 - Fondations créées:**
- ✅ Structure de dossiers complète
- ✅ Archivage de v3 → v3_archived
- ✅ Fichier de configuration (config.py)
- ✅ Base de données résiliente (core/database.py)
- ✅ Moteur de recherche avec apprentissage (core/research_engine.py)
- ✅ Orchestrateur multi-sources (core/resilient_archivist.py)

**Phase 3 - Clients de Sources:**
- ✅ `clients/base_client.py` - Classe abstraite
- ✅ `clients/google_news_archive.py` - Client principal (95% fiabilité)
- ⏳ `clients/chronicling_america.py` - Optionnel pour production
- ⏳ `clients/europeana_newspapers.py` - Optionnel pour production

**Phase 5 - Routes & Intégration:**
- ✅ `routes/api_routes.py` - Routes Flask complètes
- ✅ `app_integration.py` - Service + Factory

**Phase 6 - Intégration App:**
- ✅ `Flask/app_factory.py` - Intégration v4 terminée

### 🔄 PHASES 4 & 7 À COMPLÉTER (Optionnelles)

**Phase 4 - Analyse:**
- ⏳ `analysis/roberta_analyzer.py` - Adapter depuis v3 (optionnel)

**Phase 7 - Interface:**
- ⏳ `templates/archiviste_v4.html` - Interface utilisateur

**Tests & Docs:**
- ⏳ Tests unitaires
- ⏳ Documentation utilisateur

### 🎉 MODULE OPÉRATIONNEL
Le module est maintenant fonctionnel avec Google News Archive comme source principale.

---

## 🏗️ Architecture Créée

```
archiviste_v4/
├── __init__.py                 ✅ Package principal
├── config.py                   ✅ Configuration complète
├── README.md                   ✅ Ce fichier
│
├── core/                       ✅ Composants core (PHASE 2)
│   ├── __init__.py            ✅
│   ├── database.py            ✅ SQLite + mémoires résilientes
│   ├── research_engine.py     ✅ Apprentissage progressif
│   └── resilient_archivist.py ✅ Orchestrateur multi-sources
│
├── clients/                    ✅ Clients d'archives (PHASE 3)
│   ├── __init__.py            ✅
│   ├── base_client.py         ✅ Classe abstraite
│   ├── google_news_archive.py ✅ Client principal
│   ├── chronicling_america.py ⏳ Optionnel
│   └── europeana_newspapers.py⏳ Optionnel
│
├── analysis/                   ⏳ Analyse sentiment (PHASE 4)
│   ├── __init__.py            ✅
│   └── roberta_analyzer.py    ⏳ À adapter (optionnel)
│
├── routes/                     ✅ Routes Flask (PHASE 5)
│   ├── __init__.py            ✅
│   └── api_routes.py          ✅ Routes complètes
│
├── templates/                  ⏳ Interface utilisateur (PHASE 7)
│   └── archiviste_v4.html     ⏳ À créer (optionnel)
│
└── app_integration.py          ✅ Factory Flask (PHASE 5)
```

---

## 🔧 Configuration

### Variables d'environnement (.env)

Ajouter ces lignes dans le fichier `.env` :

```bash
# ARCHIVISTE V4
EUROPEANA_API_KEY=your_api_key_here_optional

# Optionnel: désactiver certaines sources
# GOOGLE_NEWS_ARCHIVE_ENABLED=false
# CHRONICLING_AMERICA_ENABLED=false
# EUROPEANA_NEWSPAPERS_ENABLED=false
```

### Sources actives par défaut:
1. **Google News Archive** (95% fiabilité) - Source principale
2. **Chronicling America** (90% fiabilité) - Archives US 1777-présent
3. **Europeana Newspapers** (85% fiabilité) - Archives européennes (requiert API key)

### Périodes historiques disponibles:
- `1970-1980`: Crises pétrolières
- `1980-1990`: Fin Guerre Froide
- `1990-2000`: Mondialisation
- `2000-2010`: Terrorisme et crise financière
- `2010-2020`: Réseaux sociaux et COVID-19

---

## 📊 Base de Données

### Tables créées (SQLite):

**1. `research_memories`** - Mémoires de recherche
- Stocke les requêtes passées
- S'enrichit avec chaque réutilisation
- Sélection stratégique 20+20 articles

**2. `article_associations`** - Associations entre articles
- Type: thématique, temporelle, sémantique
- Force d'association (0.0-1.0)
- Compteur de confirmations

**3. `thematic_enrichment`** - Enrichissements thématiques
- Patterns découverts
- Mots-clés raffinés
- Marqueurs temporels

**4. `archived_articles`** - Articles archivés
- Titre, URL, date, source
- Scores de pertinence
- Données sentiment (JSON)

---

## 🧠 Système de Mémoire Résiliente

### Comment ça fonctionne:

1. **Première recherche** (thème X + période Y):
   - Recherche dans les 3 sources
   - Sélection stratégique: 20 pertinents + 20 anciens
   - Création d'une mémoire avec patterns et tags
   - Sauvegarde en base

2. **Recherches suivantes** (même thème/période):
   - Récupération de la mémoire existante
   - Enrichissement avec nouveaux résultats
   - Apprentissage d'associations
   - Suggestions intelligentes de mots-clés

3. **Amélioration progressive**:
   - Compteur de réutilisation
   - Enrichment level augmente
   - Tags thématiques s'affinent
   - Confiance augmente

### Sélection stratégique:
- 10 articles plus pertinents (current)
- 10 articles plus pertinents (memory)
- 10 articles plus anciens (current) - diversification temporelle
- 10 articles plus anciens (memory)
- Déduplication et diversification (max 5 par source, 8 par décennie)

---

## 🚀 Utilisation (après complétion)

### API Endpoints (à venir Phase 5):

```python
POST /archiviste/api/resilient-analysis
{
    "period_key": "1920-1930",
    "theme_id": 5,
    "keywords": ["diplomatie", "traité"],
    "max_results": 50
}

Response:
{
    "success": true,
    "period": {"key": "1920-1930", "name": "..."},
    "sources_used": ["google_news_archive", "chronicling_america"],
    "articles_analyzed": 42,
    "strategic_selection": [...20 articles],
    "sentiment_analysis": {...},
    "resilience_metadata": {
        "strategy": "memory_enhanced",
        "memories_used": 2,
        "confidence_score": 0.88
    }
}
```

```python
GET /archiviste/api/enrichment-suggestions/<theme_id>/<period_key>

Response:
{
    "suggested_patterns": ["diplomatie active", "traité bilatéral"],
    "suggested_keywords": ["accord", "signature"],
    "temporal_markers": ["1922", "1925"],
    "confidence": 0.85
}
```

```python
GET /archiviste/api/memory-stats

Response:
{
    "total_memories": 245,
    "avg_reuse": 2.7,
    "avg_enrichment": 2.3,
    "total_articles": 12450
}
```

---

## 📝 TODO Liste pour Prochaine Session

### Priorité HAUTE (nécessaires pour fonctionnement de base):

1. ✅ **Créer `clients/base_client.py`** - Classe abstraite pour clients
   - Définir interface commune
   - Méthodes: search_by_period_theme(), get_source_name(), get_reliability_score()

2. ✅ **Copier clients depuis ArchivisteRenov**:
   - `google_news_archive.py` (source depuis `archiviste_v3_archived/ArchivisteRenov/`)
   - `chronicling_america.py`
   - `europeana_newspapers.py`
   - Les adapter pour hériter de BaseArchiveClient

3. ✅ **Créer `app_integration.py`**:
   - Classe `ArchivisteV4Service`
   - Factory `create_archiviste_v4_blueprint(db_manager, sentiment_analyzer)`

4. ✅ **Créer `routes/api_routes.py`**:
   - Route POST `/api/resilient-analysis`
   - Route GET `/api/enrichment-suggestions/<theme_id>/<period>`
   - Route GET `/api/memory-stats`
   - Route GET `/api/periods`
   - Route GET `/api/sources/status`

5. ✅ **Modifier `Flask/app_factory.py`**:
   - Remplacer bloc Archiviste v3 (lignes 425-607)
   - Importer et initialiser Archiviste v4
   - Enregistrer blueprint sur `/archiviste`

### Priorité MOYENNE:

6. ⏳ **Adapter `analysis/roberta_analyzer.py`** depuis v3
   - Réutiliser code existant
   - Simplifier (pas de mini-IA PyTorch pour l'instant)

7. ⏳ **Créer `templates/archiviste_v4.html`**
   - Formulaire recherche (période + thème)
   - Affichage résultats
   - Graphiques sentiment
   - Métadonnées résilience

### Priorité BASSE:

8. ⏳ Tests unitaires
9. ⏳ Documentation utilisateur complète

---

## 🎯 Avantages de cette architecture

1. **🧠 Apprentissage continu**: Base s'enrichit avec chaque recherche
2. **⚡ Performance**: Réutilisation des mémoires pertinentes
3. **🎯 Précision**: Sélection stratégique 20+20 articles
4. **🌍 Couverture mondiale**: 3 sources complémentaires
5. **🔄 Résilience**: Si une source échoue, autres compensent
6. **📈 Affinage progressif**: Tags et mots-clés s'améliorent

---

## 🔗 Références

- **Ancienne version**: `Flask/archiviste_v3_archived/`
- **Fichiers sources**: `Flask/archiviste_v3_archived/ArchivisteRenov/`

---

## 📞 Support

Pour questions ou problèmes, consulter:
- Les fichiers sources dans `archiviste_v3_archived/ArchivisteRenov/`
- La documentation de configuration dans `config.py`

---

**Dernière mise à jour**: Décembre 2024
**Version**: 4.0.0-beta
**Statut**: Opérationnel (Phases 1, 2, 3, 5, 6 complétées)
