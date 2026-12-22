# Instructions pour la migration du module SDR vers l'architecture modulaire

## Introduction

Ce document explique comment migrer les 4 sections SDR existantes dans `app_factory.py` vers la nouvelle architecture modulaire unifiée.

## Structure actuelle (à remplacer)

Le fichier `app_factory.py` contient actuellement 4 sections SDR distinctes :

1. **MODULE SDR GLOBAL** (ligne ~1874)
2. **MODULE SDR NETWORK MONITOR** (ligne ~1978)
3. **MODULE SDR API** (ligne ~2006)
4. **MODULE SDR DASHBOARD** (ligne ~2035)

## Nouvelle structure modulaire

La nouvelle architecture unifie ces 4 modules en un seul module modulaire avec :

- **Fichier principal** : `Flask/sdr/__init__.py`
- **Routes API** : `Flask/sdr/routes_sdr_api.py`
- **Routes Dashboard** : `Flask/sdr/routes_sdr_dashboard.py`
- **Services** :
  - `Flask/sdr/services/websdr_checker.py`
  - `Flask/sdr/services/spectrum_analyzer.py`
  - `Flask/sdr/services/dashboard_manager.py`
  - `Flask/sdr/services/fft_activity_service.py`
- **Tests** : `Flask/sdr/tests/`
- **Intégration** : `Flask/sdr/integration.py`

## Étapes de migration

### Option 1: Remplacement manuel (recommandé)

1. **Localiser les sections SDR dans app_factory.py** :
   - Ouvrir `Flask/app_factory.py`
   - Rechercher les 4 sections commençant par `# ============================================================`
   - Ces sections commencent autour des lignes 1874, 1978, 2006, et 2035

2. **Sauvegarder le fichier actuel** :
   ```bash
   cp Flask/app_factory.py Flask/app_factory.py.backup_sdr_$(date +%Y%m%d_%H%M%S)
   ```

3. **Supprimer les 4 sections SDR existantes** :
   - Supprimer tout le code de `# ============================================================` avant "MODULE SDR GLOBAL"
   - Jusqu'à la fin de la section "MODULE SDR DASHBOARD" (avant "MODULE ALERTES")

4. **Insérer la nouvelle section SDR** :
   - Copier le contenu de `Flask/sdr/app_factory_sdr_section.py`
   - Le coller à l'emplacement où les anciennes sections SDR étaient

5. **Vérifier les imports** :
   - Assurez-vous que les imports suivants sont présents en haut du fichier :
   ```python
   import aiohttp
   import numpy as np
   from bs4 import BeautifulSoup
   ```

### Option 2: Utilisation du script de mise à jour

Un script est fourni pour automatiser la migration :

```bash
cd Flask/sdr
python update_app_factory.py
```

Ce script va :
1. Créer une sauvegarde de `app_factory.py`
2. Remplacer les 4 sections SDR par la nouvelle section unifiée
3. Conserver toutes les autres fonctionnalités intactes

## Fonctionnalités de la nouvelle architecture

### Avantages de la nouvelle structure :

1. **Modularité** : Chaque composant est isolé et testable indépendamment
2. **Maintenabilité** : Code plus propre et mieux organisé
3. **Extensibilité** : Facile d'ajouter de nouvelles fonctionnalités
4. **Tests unitaires** : Couverture complète des tests pour chaque composant
5. **Intégration AppContext** : Compatible avec l'architecture moderne de GEOPOL
6. **Fallback automatique** : En cas d'échec, bascule sur l'ancienne structure

### Points d'entrée principaux :

- **API Health** : `/api/sdr/health`
- **API Stations** : `/api/sdr/stations`
- **API GeoJSON** : `/api/sdr/geojson`
- **Dashboard** : `/sdr/dashboard`
- **Global Map** : `/sdr/global`
- **Stats Page** : `/sdr/global/stats`

## Compatibilité

La nouvelle architecture est conçue pour être **100% compatible** avec l'ancienne structure :

- Toutes les URL existantes sont conservées
- Les fonctionnalités existantes sont préservées
- Un mécanisme de fallback automatique est implémenté
- Les dépendances restent les mêmes (aiohttp, numpy, beautifulsoup4)

## Tests

Pour vérifier que la migration s'est bien passée :

1. **Lancer les tests unitaires** :
```bash
cd Flask/sdr
python -m unittest discover tests/ -v
```

2. **Vérifier les endpoints** :
- Accéder à `http://localhost:5000/sdr/dashboard`
- Accéder à `http://localhost:5000/api/sdr/health`
- Accéder à `http://localhost:5000/sdr/global`

3. **Vérifier les logs** :
- Rechercher `[SDR]` dans les logs pour confirmer l'initialisation
- Vérifier que le monitoring FFT est démarré

## Dépannage

### Problème : Module non trouvé
**Solution** : Vérifier que le chemin `Flask/sdr` est dans le PYTHONPATH

### Problème : Dépendances manquantes
**Solution** : Installer les dépendances requises
```bash
pip install aiohttp numpy beautifulsoup4
```

### Problème : Erreur de base de données
**Solution** : Vérifier que la base de données SQLite est accessible et que les tables sont créées

### Problème : Fallback vers l'ancienne structure
**Solution** : Vérifier les logs pour comprendre pourquoi la nouvelle structure n'a pas pu être chargée

## Rollback

Pour revenir à l'ancienne structure :

1. Restaurer la sauvegarde :
```bash
cp Flask/app_factory.py.backup_sdr_* Flask/app_factory.py
```

2. Redémarrer l'application

## Documentation supplémentaire

- **Architecture détaillée** : Voir les docstrings dans chaque fichier du module SDR
- **API Documentation** : Les routes Flask contiennent des docstrings détaillées
- **Tests unitaires** : Les fichiers de test montrent des exemples d'utilisation

## Support

Pour toute question ou problème, consulter :
- Les commentaires dans le code
- Les docstrings des classes et méthodes
- Les tests unitaires pour des exemples concrets

---

**Note** : Cette migration suit le même pattern que les autres modules GEOPOL (économique, sécurité, etc.) et utilise AppContext pour une intégration propre avec l'architecture globale.