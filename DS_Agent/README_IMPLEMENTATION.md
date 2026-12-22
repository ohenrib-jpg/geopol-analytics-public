# Implementation du sélecteur IA Locale/Distante

## Résumé

Cette fonctionnalité permet de choisir entre **IA Locale** (GGUF/llama.cpp) et **IA Distante** (OpenRouter) pour la génération de rapports dans GEOPOL Analytics.

## Architecture

### Services implémentés

1. **`Flask/services/report_generator.py`** - Dispatcher principal
   - Aiguille entre IA locale et IA distante
   - Utilise les mêmes données du RAG pour garantir la cohérence

2. **`Flask/services/remote_llm_service.py`** - Service IA distante
   - Utilise OpenRouter (API compatible OpenAI)
   - Récupère la configuration depuis l'APIKeysManager

3. **Système de paramètres existant** - Utilisé pour stocker la clé API OpenRouter
   - Géré via `APIKeysManager`
   - Configurable via l'interface (Paramètres → Gestion des Clés API)

### Modification des fichiers

| Fichier | Modifications |
|---------|---------------|
| `Flask/app_factory.py` | Initialisation des nouveaux services |
| `Flask/routes.py` | Nouvelle route `/api/generate-deep-analysis` |
| `Flask/services/report_generator.py` | Dispatcher avec configuration via APIKeysManager |
| `Flask/services/remote_llm_service.py` | Service OpenRouter intégré à l'APIKeysManager |
| `static/js/advanced-analysis.js` | Interface UI avec sélecteur IA |
| `templates/base.html` | Interface utilisateur (pas de modification directe nécessaire) |

## Configuration

### 1. Configurer OpenRouter

1. Allez dans **Paramètres** → **Gestion des Clés API**
2. Cliquez sur **Configurer** pour **OpenRouter**
3. Entrez votre clé API OpenRouter
4. Sélectionnez un modèle dans la liste déroulante
5. Cliquez sur **Sauvegarder**

### 2. Modèles recommandés (OpenRouter)

**Gratuits** (recommandés pour le test) :
- `mistral/devstral-2512:free` - Modèle de code spécialisé
- `meta-llama/llama-3.2-3b-instruct` - Llama 3.2 3B
- `meta-llama/llama-3.1-8b-instruct` - Llama 3.1 8B
- `mistralai/mistral-7b-instruct` - Mistral 7B
- `google/gemini-flash-1.5` - Gemini 1.5 Flash

**Payants** (plus performants) :
- `anthropic/claude-3.5-sonnet` - Claude 3.5 Sonnet
- `openai/gpt-4-turbo` - GPT-4 Turbo
- `meta-llama/llama-3.1-70b-instruct` - Llama 3.1 70B

## Utilisation

### 1. Via l'interface

1. Allez dans **"Analyses Profondes"** (menu gauche)
2. Configurez vos critères (période, thèmes, type de rapport)
3. Sélectionnez **IA Locale** ou **IA Distante**
4. Cliquez sur **"Générer le rapport IA"**

### 2. Via l'API (pour tests)

```bash
POST /api/generate-deep-analysis
Content-Type: application/json

{
  "query": "Analyse de la situation en Ukraine",
  "report_type": "geopolitique",
  "ai_preference": "remote",
  "date_from": "2024-01-01",
  "date_to": "2024-01-15",
  "themes": ["conflits", "geopolitique"]
}
```

## Avantages de cette implémentation

### ✅ Pas de fichier JSON manuel
- Toute la configuration est dans l'interface UI
- Pas de modification manuelle de fichiers
- Clés API sécurisées (chiffrées en base de données)

### ✅ Utilisation du système existant
- Intégration complète avec `APIKeysManager`
- Support pour OpenRouter (déjà présent)
- Configuration persistante en base de données

### ✅ Cohérence totale
- Les deux modes utilisent exactement les mêmes données du RAG
- Le contexte enrichi est identique
- Les prompts sont structurés de manière cohérente

### ✅ Backup intelligents
- Si IA distante échoue, retour automatique à IA locale
- Fallback avec rapport de secours

## Pour tester

1. **Sans clé API** : Sélectionnez "IA Locale" → le système utilisera GGUF
2. **Avec clé API** :
   - Configurez OpenRouter dans les paramètres
   - Sélectionnez "IA Distante"
   - Le système utilisera OpenRouter avec le modèle choisi

## Dépendances

```bash
# OpenRouter utilise l'API OpenAI, donc :
pip install openai
```

---

**Note** : Toute la configuration passe maintenant par l'interface UI et le système `APIKeysManager` existant. Aucun fichier JSON n'est plus nécessaire ! 🎉