# Module Core - API Reference

## 📋 CoreService

### Classe `CoreService`

**Description** : Service principal du module core qui encapsule la logique métier.

**Constructeur** :
```python
CoreService(ctx: AppContext)
```

**Attributs** :
- `ctx` : AppContext - Contexte de l'application
- `app` : Flask - Instance de l'application Flask
- `config` : Dict[str, Any] - Configuration de l'application
- `logger` : Logger - Logger configuré (peut être un logger nul)
- `_initialized` : bool - Indicateur d'initialisation

### Méthodes

#### `initialize_core() -> bool`

**Description** : Initialise complètement le service core.

**Returns** : `True` si l'initialisation a réussi

**Raises** : `RuntimeError` si l'initialisation échoue

**Exemple** :
```python
service = CoreService(ctx)
result = service.initialize_core()
```

#### `get_status() -> Dict[str, Any]`

**Description** : Retourne l'état actuel du service.

**Returns** : Dictionnaire contenant l'état du service

**Exemple** :
```python
status = service.get_status()
# {
#   'initialized': True,
#   'config_loaded': True,
#   'app_configured': True,
#   'db_available': False
# }
```

#### `_load_configuration()`

**Description** : Charge et valide la configuration.

**Raises** : `ValueError` si la configuration est invalide

**Visibilité** : Méthode privée

#### `_configure_flask_app()`

**Description** : Configure l'application Flask.

**Raises** : `RuntimeError` si la configuration échoue

**Visibilité** : Méthode privée

#### `_init_components()`

**Description** : Initialise les composants optionnels.

**Visibilité** : Méthode privée

#### `_create_null_logger() -> object`

**Description** : Crée un logger nul pour éviter les erreurs.

**Returns** : Logger nul avec les méthodes de base

**Visibilité** : Méthode privée

## 📋 Fonctions du Module

### `init_core_module(ctx: AppContext) -> AppContext`

**Description** : Initialise le module core et l'ajoute au contexte.

**Parameters** :
- `ctx` : AppContext - Contexte de l'application

**Returns** : AppContext mis à jour avec le module core initialisé

**Raises** :
- `ValueError` : Si une dépendance critique est manquante
- `RuntimeError` : En cas d'erreur d'initialisation

**Exemple** :
```python
from Flask.modules.core import init_core_module

ctx = create_app_context(app, config)
ctx = init_core_module(ctx)
```

## 📋 Routes HTTP

### `serve_geojson(filename: str) -> Response`

**URL** : `/static/data/<filename>`

**Méthode** : GET

**Parameters** :
- `filename` : Nom du fichier GeoJSON à servir

**Returns** :
- `200` : Fichier GeoJSON
- `404` : Fichier non trouvé (JSON avec erreur)
- `500` : Erreur serveur (JSON avec erreur)

**Exemple de réponse (404)** :
```json
{
  "error": "Fichier non trouvé",
  "filename": "missing.geojson",
  "available_files": ["file1.geojson", "file2.geojson"]
}
```

### `debug_static_files() -> Response`

**URL** : `/debug/static`

**Méthode** : GET

**Returns** :
- `200` : JSON avec les informations de diagnostic
- `500` : Erreur serveur (JSON avec erreur)

**Exemple de réponse (200)** :
```json
{
  "status": "success",
  "static_folder": "static/data",
  "files": ["file1.geojson", "file2.geojson"],
  "count": 2,
  "total_size_bytes": 1024,
  "total_size_human": "1.0 KB"
}
```

### `health_check() -> Response`

**URL** : `/core/health`

**Méthode** : GET

**Returns** :
- `200` : Module en bonne santé
- `503` : Module en mode dégradé
- `500` : Module non sain

**Exemple de réponse (200)** :
```json
{
  "status": "healthy",
  "module": "core",
  "details": {
    "initialized": true,
    "config_loaded": true,
    "app_configured": true,
    "db_available": false
  }
}
```

## 📋 Fonctions Utilitaires

### `validate_config(config: Dict, required_keys: List) -> bool`

**Description** : Valide qu'une configuration contient toutes les clés requises.

**Parameters** :
- `config` : Dictionnaire de configuration
- `required_keys` : Liste des clés requises

**Returns** : `True` si la configuration est valide

**Raises** : `ValueError` si des clés sont manquantes

### `load_json_config(file_path: str) -> Dict`

**Description** : Charge un fichier de configuration JSON.

**Parameters** :
- `file_path` : Chemin vers le fichier JSON

**Returns** : Configuration chargée

**Raises** :
- `FileNotFoundError` : Si le fichier n'existe pas
- `json.JSONDecodeError` : Si le JSON est invalide

### `ensure_directory_exists(directory: str) -> bool`

**Description** : S'assure qu'un répertoire existe.

**Parameters** :
- `directory` : Chemin du répertoire

**Returns** : `True` si le répertoire existe

### `get_file_list(directory: str, extension: Optional[str]) -> List`

**Description** : Liste les fichiers dans un répertoire.

**Parameters** :
- `directory` : Répertoire à scanner
- `extension` : Extension optionnelle pour filtrer

**Returns** : Liste des fichiers

### `format_bytes(size_bytes: int) -> str`

**Description** : Formate une taille en octets.

**Parameters** :
- `size_bytes` : Taille en octets

**Returns** : Taille formatée (ex: "1.2 MB")

## 📋 Contrats d'Interface

### AppContext

Le module core s'attend à ce que le contexte contienne :

**Composants requis** :
- `app` : Instance Flask
- `config` : Configuration de l'application

**Composants optionnels** :
- `db_manager` : DatabaseManager (pour la base de données)
- `logger` : Logger (pour le logging)

**Composants ajoutés** :
- `core_service` : Instance de CoreService
- `core_blueprint` : Blueprint Flask
- `core_initialized` : Indicateur booléen

### Configuration

**Paramètres requis** :
- `SECRET_KEY` : Clé secrète Flask
- `STATIC_FOLDER` : Dossier des fichiers statiques
- `DATABASE_PATH` : Chemin de la base de données

**Paramètres optionnels** :
- `TEMPLATES_FOLDER` : Dossier des templates
- `MAX_CONTENT_LENGTH` : Taille max des uploads
- `JSON_SORT_KEYS` : Tri des clés JSON

## 📋 Exceptions

### `ValueError`

**Causes** :
- Configuration manquante ou invalide
- Paramètre requis manquant

**Exemple** :
```python
# Configuration manquante
app.config['SECRET_KEY'] = None
# ValueError: Paramètre de configuration manquant: SECRET_KEY
```

### `RuntimeError`

**Causes** :
- Erreur d'initialisation du module
- Échec de la configuration Flask
- Problème avec les dépendances

**Exemple** :
```python
# Application Flask non disponible
service._configure_flask_app()
# RuntimeError: Application Flask non disponible
```

## 📋 Bonnes Pratiques

### Utilisation recommandée

```python
# ✅ Bon : Vérifier l'initialisation
if ctx.has_component('core_initialized'):
    core_service = ctx.get_component('core_service')

# ✅ Bon : Gérer les exceptions
try:
    ctx = init_core_module(ctx)
except RuntimeError as e:
    logger.error(f"Échec core: {e}")

# ✅ Bon : Utiliser les méthodes publiques
status = core_service.get_status()
```

### Utilisation à éviter

```python
# ❌ Mauvais : Accès direct aux attributs privés
service._initialized = True

# ❌ Mauvais : Supposer que les dépendances existent
core_service._init_components()

# ❌ Mauvais : Ignorer les exceptions
init_core_module(ctx)  # Sans try/except
```

## 📋 Exemples Complets

### Initialisation et Utilisation

```python
from flask import Flask
from Flask.context import create_app_context
from Flask.modules.core import init_core_module

# 1. Créer l'application Flask
app = Flask(__name__)
app.config.update({
    'SECRET_KEY': 'ma-cle-secrete',
    'STATIC_FOLDER': 'static/data',
    'DATABASE_PATH': 'instance/geopol.db'
})

# 2. Créer le contexte
ctx = create_app_context(app, app.config)

# 3. Initialiser le module core
try:
    ctx = init_core_module(ctx)
    print("✅ Module core initialisé")
except RuntimeError as e:
    print(f"❌ Échec: {e}")
    exit(1)

# 4. Utiliser le module
core_service = ctx.get_component('core_service')
status = core_service.get_status()
print(f"Statut: {status}")

# 5. Accéder aux routes
with app.test_client() as client:
    response = client.get('/core/health')
    print(f"Santé: {response.json}")
```

### Intégration avec d'autres Modules

```python
from Flask.modules.database import init_database
from Flask.modules.core import init_core_module

# Initialiser la base de données
ctx = init_database(ctx)

# Initialiser le module core
ctx = init_core_module(ctx)

# Le module core détecte automatiquement la base de données
core_service = ctx.get_component('core_service')
status = core_service.get_status()
print(f"DB disponible: {status['db_available']}")
```

### Gestion des Erreurs

```python
from Flask.modules.core import init_core_module

# Configuration incomplète
app.config['SECRET_KEY'] = None
ctx = create_app_context(app, app.config)

try:
    ctx = init_core_module(ctx)
except RuntimeError as e:
    print(f"Erreur attendue: {e}")
    # Gérer l'erreur de manière appropriée
```

---

**Documentation API créée le 22 janvier 2026**
**Version** : 1.0
**Statut** : Complète et à jour