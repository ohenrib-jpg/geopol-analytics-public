# Module Core - Guide d'Utilisation

## 📖 Introduction

Ce guide explique comment utiliser le module core dans différentes situations.

## 🚀 Premier Pas

### Installation

Le module core est déjà intégré dans le projet. Aucune installation supplémentaire n'est nécessaire.

### Configuration Minimale

```python
from flask import Flask
from Flask.context import create_app_context
from Flask.modules.core import init_core_module

# 1. Créer une application Flask
app = Flask(__name__)

# 2. Configurer les paramètres requis
app.config['SECRET_KEY'] = 'votre-cle-secrete'
app.config['STATIC_FOLDER'] = 'static/data'
app.config['DATABASE_PATH'] = 'instance/geopol.db'

# 3. Initialiser le module core
ctx = create_app_context(app, app.config)
ctx = init_core_module(ctx)

print("Module core prêt à l'emploi !")
```

## 📂 Gestion des Fichiers Statiques

### Servir un fichier GeoJSON

```python
# Créer un client de test
client = app.test_client()

# Accéder à un fichier GeoJSON
response = client.get('/static/data/countries.geojson')

if response.status_code == 200:
    print("Fichier trouvé !")
    data = response.get_json()
    print(data)
elif response.status_code == 404:
    print("Fichier non trouvé")
    error_data = response.get_json()
    print(f"Erreur: {error_data['error']}")
    print(f"Fichiers disponibles: {error_data['available_files']}")
```

### Lister les fichiers statiques

```python
response = client.get('/debug/static')

if response.status_code == 200:
    data = response.get_json()
    print(f"Dossier statique: {data['static_folder']}")
    print(f"Nombre de fichiers: {data['count']}")
    print(f"Fichiers: {data['files']}")
    print(f"Taille totale: {data['total_size_human']}")
```

## 🏥 Vérification de Santé

### Vérifier l'état du module

```python
response = client.get('/core/health')

if response.status_code == 200:
    data = response.get_json()
    print(f"Statut: {data['status']}")
    print(f"Détails: {data['details']}")
```

### Vérifier l'état via le service

```python
core_service = ctx.get_component('core_service')
status = core_service.get_status()

print(f"Initialisé: {status['initialized']}")
print(f"Configuration chargée: {status['config_loaded']}")
print(f"Application configurée: {status['app_configured']}")
print(f"Base de données disponible: {status['db_available']}")
```

## 🔧 Configuration Avancée

### Personnaliser la configuration

```python
app.config.update({
    'SECRET_KEY': 'cle-production',
    'STATIC_FOLDER': 'custom/static',
    'DATABASE_PATH': '/var/data/geopol.db',
    'TEMPLATES_FOLDER': 'custom/templates',
    'MAX_CONTENT_LENGTH': 32 * 1024 * 1024,  # 32MB
    'JSON_SORT_KEYS': False
})
```

### Utiliser une configuration JSON

```python
import json

# Charger la configuration depuis un fichier
with open('config.json') as f:
    config = json.load(f)

app.config.update(config)
```

## 🔄 Intégration avec d'autres Modules

### Avec le module Database

```python
from Flask.modules.database import init_database

# Initialiser la base de données
ctx = init_database(ctx)

# Initialiser le module core
ctx = init_core_module(ctx)

# Vérifier que la base de données est détectée
core_service = ctx.get_component('core_service')
status = core_service.get_status()
assert status['db_available'] is True
```

### Avec le module Géopolitique

```python
from Flask.modules.geopolitical import init_geopolitical_module

# Initialiser le module core
ctx = init_core_module(ctx)

# Initialiser le module géopolitique
ctx = init_geopolitical_module(ctx)

# Les deux modules sont maintenant intégrés
```

## 🛡️ Gestion des Erreurs

### Capturer les exceptions

```python
try:
    ctx = init_core_module(ctx)
except RuntimeError as e:
    print(f"Erreur d'initialisation: {e}")
    # Gérer l'erreur de manière appropriée
except ValueError as e:
    print(f"Configuration invalide: {e}")
```

### Vérifier l'initialisation

```python
if ctx.has_component('core_initialized'):
    print("Module core initialisé avec succès")
else:
    print("Module core non initialisé")
```

### Mode dégradé

```python
# Le module core fonctionne même sans base de données
ctx = create_app_context(app, app.config)
ctx = init_core_module(ctx)  # Mode dégradé activé

# Vérifier le mode dégradé
core_service = ctx.get_component('core_service')
status = core_service.get_status()
if not status['db_available']:
    print("Fonctionnement en mode dégradé (sans base de données)")
```

## 📊 Monitoring et Diagnostic

### Vérifier les routes enregistrées

```python
# Lister toutes les routes
for rule in app.url_map.iter_rules():
    if rule.endpoint.startswith('core.'):
        print(f"Route: {rule.rule} -> {rule.endpoint}")
```

### Tester les performances

```python
import time

# Mesurer le temps d'initialisation
start_time = time.time()
ctx = init_core_module(ctx)
init_time = time.time() - start_time

print(f"Temps d'initialisation: {init_time:.3f} secondes")

# Mesurer le temps de réponse
start_time = time.time()
response = client.get('/core/health')
response_time = time.time() - start_time

print(f"Temps de réponse: {response_time:.3f} secondes")
```

## 🔧 Utilisation Avancée

### Accéder directement au service

```python
core_service = ctx.get_component('core_service')

# Accéder à l'application Flask
flask_app = core_service.app

# Accéder à la configuration
config = core_service.config

# Accéder au logger
logger = core_service.logger
logger.info("Message de log")
```

### Personnaliser le service

```python
# Étendre CoreService
class CustomCoreService(CoreService):
    def initialize_core(self):
        # Appeler l'initialisation parente
        super().initialize_core()

        # Ajouter une logique personnalisée
        self.custom_setup()

    def custom_setup(self):
        print("Configuration personnalisée appliquée")

# Utiliser le service personnalisé
custom_service = CustomCoreService(ctx)
custom_service.initialize_core()
```

## 📚 Recettes Courantes

### Recette 1 : Initialisation avec validation

```python
# Valider la configuration avant l'initialisation
required_keys = ['SECRET_KEY', 'STATIC_FOLDER', 'DATABASE_PATH']
for key in required_keys:
    if key not in app.config:
        raise ValueError(f"Configuration manquante: {key}")

# Initialiser le module
ctx = init_core_module(ctx)
```

### Recette 2 : Initialisation avec fallback

```python
try:
    ctx = init_core_module(ctx)
except Exception as e:
    print(f"Initialisation échouée: {e}")
    # Utiliser un fallback ou une configuration par défaut
    ctx = create_fallback_context()
```

### Recette 3 : Intégration dans une application existante

```python
# Application Flask existante
def create_app():
    app = Flask(__name__)
    app.config.from_pyfile('config.py')

    # Initialiser le contexte
    ctx = create_app_context(app, app.config)

    # Initialiser les modules
    ctx = init_core_module(ctx)
    ctx = init_database(ctx)

    # Enregistrer les blueprints
    app.register_blueprint(ctx.get_component('core_blueprint'))

    return app
```

## 🎯 Bonnes Pratiques

### Do

✅ **Valider la configuration** avant l'initialisation
✅ **Gérer les exceptions** avec try/except
✅ **Vérifier l'initialisation** avant d'utiliser le module
✅ **Utiliser les méthodes publiques** de CoreService
✅ **Documenter** les dépendances et configurations

### Don't

❌ **Accéder aux attributs privés** de CoreService
❌ **Modifier la configuration** après initialisation
❌ **Supposer que les dépendances** sont toujours disponibles
❌ **Ignorer les erreurs** d'initialisation
❌ **Créer plusieurs instances** de CoreService

## 📖 Dépannage

### Problème : Configuration manquante

**Symptôme** : `ValueError: Paramètre de configuration manquant: SECRET_KEY`

**Solution** :
```python
# Ajouter la configuration manquante
app.config['SECRET_KEY'] = 'votre-cle-secrete'
```

### Problème : Dossier statique introuvable

**Symptôme** : `FileNotFoundError: static/data`

**Solution** :
```python
# Créer le dossier
import os
os.makedirs('static/data', exist_ok=True)

# Ou configurer un autre dossier
app.config['STATIC_FOLDER'] = 'chemin/valide'
```

### Problème : Module déjà initialisé

**Symptôme** : `RuntimeError: CoreService déjà initialisé`

**Solution** :
```python
# Vérifier avant d'initialiser
if not ctx.has_component('core_initialized'):
    ctx = init_core_module(ctx)
```

### Problème : Base de données non disponible

**Symptôme** : Module en mode dégradé

**Solution** :
```python
# Initialiser la base de données avant le module core
ctx = init_database(ctx)
ctx = init_core_module(ctx)
```

## 📈 Optimisation

### Optimisation de la configuration

```python
# Désactiver le tri des clés JSON pour de meilleures performances
app.config['JSON_SORT_KEYS'] = False

# Augmenter la taille max des requêtes si nécessaire
app.config['MAX_CONTENT_LENGTH'] = 32 * 1024 * 1024
```

### Optimisation du logging

```python
# Utiliser un logger plus performant
import logging
logger = logging.getLogger('core')
logger.setLevel(logging.INFO)

# Configurer le logger dans le contexte
ctx.logger = logger
```

## 🔗 Ressources

- **Documentation** : `Flask/modules/core/docs/README.md`
- **API Reference** : `Flask/modules/core/docs/API.md`
- **Tests** : `Flask/modules/core/tests/`
- **Code Source** : `Flask/modules/core/`

---

**Guide d'utilisation créé le 22 janvier 2026**
**Version** : 1.0
**Statut** : Complète et à jour