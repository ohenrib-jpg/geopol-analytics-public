# Guide d'Intégration - FluxStrategiques dans GEOPOL Analytics

**Phase 3**: Intégration App
**Status**: ✅ Prêt pour intégration
**Date**: Décembre 2025

---

## 🎯 Objectif

Intégrer le module FluxStrategiques dans l'application principale GEOPOL Analytics via `app_factory.py`.

---

## 📋 Prérequis

### Fichiers Créés (Phase 3)

```
fluxStrategiques/
├── app_integration.py                          ⭐ Blueprint d'intégration
├── templates/fluxStrategiques/
│   └── dashboard.html                          ⭐ Template principal
├── static/fluxStrategiques/
│   ├── js/dashboard.js                         ⭐ JavaScript frontend
│   └── css/ (optionnel)
└── INTEGRATION_GUIDE.md                        ⭐ Ce fichier
```

### Dépendances

- Flask (déjà installé)
- Chart.js (chargé via CDN dans template)
- TailwindCSS (utilisé dans base.html)

---

## 🔧 Étapes d'Intégration

### Étape 1: Ajouter l'import dans `app_factory.py`

Localisez la section des imports de blueprints (vers ligne 20-50) et ajoutez:

```python
# Import FluxStrategiques
try:
    from .fluxStrategiques.app_integration import create_flux_strategiques_blueprint
    FLUX_STRATEGIQUES_AVAILABLE = True
except ImportError as e:
    print(f"⚠️ FluxStrategiques non disponible: {e}")
    FLUX_STRATEGIQUES_AVAILABLE = False
```

### Étape 2: Enregistrer le blueprint

Dans la fonction `create_app()`, après l'enregistrement des autres blueprints (cherchez les autres `app.register_blueprint`), ajoutez:

```python
    # ============================================================
    # FLUXSTRATEGIQUES - Risque d'approvisionnement
    # ============================================================
    if FLUX_STRATEGIQUES_AVAILABLE:
        try:
            print("\n" + "="*70)
            print("🏭 INITIALISATION FLUX STRATÉGIQUES")
            print("="*70)

            flux_bp = create_flux_strategiques_blueprint(db_manager)
            app.register_blueprint(flux_bp)

            print("✅ FluxStrategiques intégré")
            print(f"🌐 URL: http://localhost:5000{flux_bp.url_prefix}/")
            print(f"📊 API: http://localhost:5000{flux_bp.url_prefix}/api/health")
            print("="*70 + "\n")

        except Exception as e:
            print(f"❌ Erreur FluxStrategiques: {e}")
            import traceback
            traceback.print_exc()
    else:
        print("⚠️ FluxStrategiques non chargé")
```

### Placement Recommandé

**Option A**: Après les weak indicators (ligne ~410)

```python
    # Weak Indicators
    ...
    except Exception as e:
        print(f"⚠️ Weak Indicators: {e}")

    # ============================================================
    # FLUXSTRATEGIQUES (AJOUT ICI)
    # ============================================================
    if FLUX_STRATEGIQUES_AVAILABLE:
        ...
```

**Option B**: Avec les autres modules principaux (après custom tracking)

---

## 🧪 Vérification de l'Intégration

### Test 1: Santé de l'API

```bash
curl http://localhost:5000/flux-strategiques/api/health
```

**Réponse attendue**:
```json
{
  "status": "operational",
  "module": "FluxStrategiques",
  "version": "1.0.0",
  "phase": "3 - Integration App"
}
```

### Test 2: Liste des matériaux

```bash
curl http://localhost:5000/flux-strategiques/api/materials
```

**Réponse attendue**:
```json
{
  "success": true,
  "count": 14,
  "materials": [...]
}
```

### Test 3: Dashboard UI

Naviguer vers: `http://localhost:5000/flux-strategiques/`

**Éléments attendus**:
- ✅ Header avec sélecteur de région
- ✅ 3 KPIs (Matériaux Critiques, Risque Élevé, Score Moyen)
- ✅ Grille de matériaux critiques
- ✅ Graphiques Chart.js (HHI + Catégories)
- ✅ Listes Terres Rares + Semi-conducteurs

---

## 🔗 Points d'Entrée

### Pages UI

| URL | Description |
|-----|-------------|
| `/flux-strategiques/` | Dashboard principal |
| `/flux-strategiques/material/<CODE>` | Détail matériau (TODO Phase 3+) |
| `/flux-strategiques/comparison` | Comparaison (TODO Phase 3+) |

### API Endpoints

| Endpoint | Méthode | Description |
|----------|---------|-------------|
| `/flux-strategiques/api/health` | GET | Santé du module |
| `/flux-strategiques/api/materials` | GET | Liste matériaux |
| `/flux-strategiques/api/materials/<CODE>` | GET | Détail matériau |
| `/flux-strategiques/api/analyze/<CODE>` | GET | Analyse risque complète |
| `/flux-strategiques/api/dashboard` | GET | Données dashboard |
| `/flux-strategiques/api/compare` | POST | Comparaison matériaux |
| `/flux-strategiques/api/indicators/hhi/<CODE>` | GET | HHI uniquement |
| `/flux-strategiques/api/rare-earths/critical` | GET | Terres rares critiques |
| `/flux-strategiques/api/semiconductors/export-restricted` | GET | Semis restreints |
| `/flux-strategiques/api/semiconductors/taiwan-risk` | GET | Risque Taiwan |

---

## 📊 Exemple d'Utilisation API

### Analyse Complète d'un Matériau

```python
import requests

response = requests.get('http://localhost:5000/flux-strategiques/api/analyze/NEODYMIUM?region=EU27')
data = response.json()

print(f"Matériau: {data['material_name']}")
print(f"Score de risque: {data['composite_score']}/100")
print(f"Catégorie: {data['risk_category']}")
print(f"Recommandations: {data['recommendations']}")
```

### Dashboard Data

```javascript
fetch('/flux-strategiques/api/dashboard?region=EU27')
    .then(res => res.json())
    .then(data => {
        console.log('Matériaux critiques:', data.critical_materials);
        console.log('Résumé:', data.summary);
    });
```

---

## 🎨 Customisation UI

### Thème

Le module utilise le système de couleurs de GEOPOL (Tailwind):
- Backgrounds: `slate-800`, `slate-900`
- Accents: `blue`, `orange`, `red`, `green`
- Borders: `slate-700`

### Modification des Couleurs

Éditez `templates/fluxStrategiques/dashboard.html` section `<style>`:

```css
.risk-badge-critical {
    background: linear-gradient(135deg, #votre-couleur 0%, #votre-couleur 100%);
}
```

### Ajout de Graphiques

Le dashboard utilise Chart.js. Pour ajouter un graphique:

1. Ajouter un `<canvas>` dans `dashboard.html`
2. Créer une méthode `renderXXXChart()` dans `dashboard.js`
3. Appeler depuis `renderCharts()`

---

## 🐛 Troubleshooting

### Erreur: "Module not found"

**Cause**: Import FluxStrategiques échoue
**Solution**:
```bash
# Vérifier la structure
ls Flask/fluxStrategiques/app_integration.py

# Vérifier les imports Python
cd Flask
python -c "from fluxStrategiques.app_integration import create_flux_strategiques_blueprint"
```

### Erreur: "Template not found"

**Cause**: Dossier templates mal placé
**Solution**:
```bash
# Vérifier
ls Flask/fluxStrategiques/templates/fluxStrategiques/dashboard.html

# Le dossier doit être: templates/fluxStrategiques/ (pas templates/ directement)
```

### Erreur: "Static files 404"

**Cause**: Configuration static_folder incorrecte
**Solution**: Dans `app_integration.py`, vérifier:
```python
flux_bp = Blueprint(
    'flux_strategiques',
    __name__,
    template_folder='templates',  # Relatif au module
    static_folder='static'        # Relatif au module
)
```

### Dashboard vide ou erreur JS

**Cause**: API ne répond pas
**Solution**:
1. Tester `/flux-strategiques/api/health`
2. Ouvrir Console F12 pour voir les erreurs
3. Vérifier que `calculators.py` et `analytics/risk_aggregator.py` sont présents

---

## ✅ Checklist d'Intégration

- [ ] Import ajouté dans `app_factory.py`
- [ ] Blueprint enregistré avec `app.register_blueprint()`
- [ ] Serveur Flask redémarré
- [ ] `/flux-strategiques/api/health` retourne 200
- [ ] `/flux-strategiques/` affiche le dashboard
- [ ] Sélecteur de région fonctionne
- [ ] Graphiques Chart.js s'affichent
- [ ] Cartes de matériaux affichées
- [ ] Console F12 sans erreurs

---

## 🚀 Prochaines Étapes (Post-Phase 3)

### Templates Manquants

- [ ] `material_detail.html` - Page détail avec graphiques temporels
- [ ] `comparison.html` - Comparaison side-by-side
- [ ] `error.html` - Page erreur personnalisée

### Features Avancées

- [ ] Export PDF/Excel des analyses
- [ ] Alertes sur changements de risque
- [ ] Historique des analyses
- [ ] Intégration avec module Alerts GEOPOL

### Phase 4 (RAG)

- [ ] Intégration IA GGUF pour analyses textuelles
- [ ] Recommandations IA basées sur contexte
- [ ] Prédictions de tendances

---

## 📞 Support

Si problèmes d'intégration:
1. Vérifier logs console Flask
2. Tester endpoints API individuellement
3. Consulter `test_phase2_validation.py` pour exemples d'utilisation

Module développé pour **GEOPOL Analytics**
Architecture indépendante - Juridiquement conforme
