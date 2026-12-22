# État initial du module FluxStrategiques avant refonte frontend

## Date
2026-01-02

## Actions réalisées (ÉTAPE 0)

### 1. Archivage du frontend V1
- Dossier d'archive créé : `_archive_frontend_v2/`
- Contenu archivé :
  - `static/fluxStrategiques/` (CSS + 6 managers JavaScript)
  - `templates/fluxStrategiques/` (5 templates HTML)
- README inclus dans l'archive

### 2. Validation du backend
- Routes principales vérifiées dans `app_integration.py` :
  - ✅ `/flux-strategiques/api/health`
  - ✅ `/flux-strategiques/api/materials`
  - ✅ `/flux-strategiques/api/materials/<CODE>`
  - ✅ `/flux-strategiques/api/gdelt/<CODE>`
  - ✅ `/flux-strategiques/api/gdelt/alerts/<CODE>`
  - ✅ `/flux-strategiques/api/compare` (POST)
- Blueprint vérifié dans `app_factory.py` : correctement intégré
- Module stable et opérationnel

### 3. Route manquante ajoutée
- Nouvelle route : `/flux-strategiques/api/materials/<CODE>/risk`
- Retourne :
  - `risk_score` (score composite)
  - `risk_category` (catégorie calculée)
  - `risk_color` (couleur HEX pour le frontend)
  - `risk_label` (label texte en français)
  - `indicators` (détail des indicateurs)
  - `updated_at` (timestamp)
- Formatage des couleurs/labels déplacé du frontend vers le backend

### 4. Standardisation des URLs
- Préfixe conservé : `/flux-strategiques` (avec tiret, comme implémenté)
- Fichier obsolète `routes.py` renommé en `routes.py.old`
- Route `/api/compare` mise à jour pour supporter GET et POST :
  - GET : paramètre `materials` (liste séparée par virgules)
  - POST : payload JSON avec `material_codes` (liste)
  - Ajout des champs `risk_color` et `risk_label` dans les réponses

### 5. Calculs frontend déplacés vers backend
- Ajout des champs `risk_color` et `risk_label` dans :
  - `/api/materials/<CODE>/risk`
  - `/api/analyze/<CODE>`
  - `/api/compare`
- Suppression future des fonctions `getRiskColor`, `getRiskClass`, `formatScore` du JavaScript

## Architecture backend actuelle
- Blueprint : `flux_strategiques` (prefix `/flux-strategiques`)
- Fichier principal : `app_integration.py` (environ 700 lignes)
- Connecteurs : GDELT, Alpha Vantage, FRED, World Bank, Eurostat, Yahoo Finance
- Agrégateur de risque : `SupplyRiskAggregator`
- Catalogue de matériaux : 14 terres rares + semi-conducteurs

## Prochaines étapes
1. **Étape 1** : Clarification métier (spécification)
2. **Étape 2** : Définition des vues métier (contrat UI)
3. **Étape 3** : Nouvelle architecture frontend
4. **Étape 4** : Normalisation API (fichier api.js)
5. **Étape 5** : Implémentation incrémentale
6. **Étape 6** : Nettoyage définitif

---
*Document généré automatiquement dans le cadre de la refonte frontend FluxStrategiques*