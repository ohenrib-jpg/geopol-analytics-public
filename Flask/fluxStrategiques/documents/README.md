# FluxStrategiques - Module d'Analyse de Risque d'Approvisionnement

**Version**: 1.0.0
**Architecture**: GEOPOL Analytics - Indépendant
**Status**: Phase 1 (Développement Standalone)

## 🎯 Objectif

Module d'évaluation du risque géopolitique d'approvisionnement en matières premières stratégiques (terres rares, semi-conducteurs) pour la suite logicielle GEOPOL Analytics.

## 🔑 Différenciation Juridique

**Architecture 100% indépendante** :
- Nom du module : `fluxStrategiques` (aucune similarité avec projets GPL-3)
- Structure code : Architecture propre GEOPOL
- Implémentation : From scratch, formules académiques publiques
- Intégration : APIs GEOPOL existantes (World Bank, Eurostat, yFinance)

**Fonctionnalités uniques** :
- ✅ Surveillance terres rares + semi-conducteurs (non couvert ailleurs)
- ✅ Intégration module boursier GEOPOL (temps réel)
- ✅ Focus tensions Taiwan + restrictions export Chine
- ✅ Architecture RAG-ready (IA GGUF future)

## 📦 Structure

```
fluxStrategiques/
├── __init__.py                    # Point d'entrée module
├── README.md                      # Ce fichier
├── routes.py                      # Blueprint Flask (API)
├── test_standalone.py             # Tests validation Phase 1
│
├── materials/                     # Catalogues matériaux
│   ├── __init__.py
│   ├── rare_earths.py            # 7 terres rares critiques
│   └── semiconductors.py         # 7 semi-conducteurs stratégiques
│
├── indicators/                    # Indicateurs de risque
│   ├── __init__.py
│   ├── hhi.py                    # Concentration production (HHI)
│   ├── geopolitical_risk.py      # Risque pays (World Bank WGI)
│   ├── price_volatility.py       # Volatilité prix (yFinance)
│   └── trade_dependency.py       # Dépendance imports (Eurostat)
│
├── analytics/                     # Agrégation & orchestration
│   ├── __init__.py
│   └── risk_aggregator.py        # Score composite + RAG engine
│
├── templates/fluxStrategiques/    # UI Flask (Phase future)
└── static/fluxStrategiques/       # Assets (Phase future)
```

## 🧪 Indicateurs Implémentés

### 1. **HHI** - Concentration de Production
- **Formule** : HHI = Σ(market_share_i)²
- **Source** : World Bank Mining Data (+ fallback catalogue)
- **Interprétation** : HHI > 0.5 = risque monopole

### 2. **Risque Géopolitique**
- **Méthode** : Composite pondéré des indicateurs WGI (World Bank)
  - Political Stability (40%)
  - Government Effectiveness (20%)
  - Rule of Law (25%)
  - Control of Corruption (15%)
- **Pondération** : Score pondéré par parts de production

### 3. **Volatilité Prix**
- **Métriques** :
  - Volatilité annualisée (écart-type returns)
  - Maximum Drawdown
  - Coefficient de variation
- **Source** : yFinance + module boursier GEOPOL
- **Proxies** : ETFs (REMX, SOXX, SMH) + fabricants (MP, LYNAS, TSMC)

### 4. **Dépendance Commerciale**
- **Formule** : IDR = Imports / (Production + Imports - Exports)
- **Source** : Eurostat Comext
- **HHI Fournisseurs** : Concentration des sources d'import

## 📊 Matériaux Couverts

### Terres Rares (7)
- **NEODYMIUM** - Aimants permanents (VE, éoliennes) - HHI: 0.92 ⚠️
- **DYSPROSIUM** - Turbines haute température - HHI: 0.95 🔴
- **TERBIUM** - LED, capteurs - HHI: 0.98 🔴
- **EUROPIUM** - Phosphores, écrans - HHI: 0.89
- **LANTHANUM** - Batteries Ni-MH - HHI: 0.82
- **CERIUM** - Catalyseurs - HHI: 0.79
- **PRASEODYMIUM** - Moteurs électriques - HHI: 0.88

### Semi-conducteurs (7)
- **SILICON** - Wafers puces - HHI: 0.45
- **GALLIUM** - GaN (5G, LED) - HHI: 0.94 🔴 + Restrictions export CN
- **GERMANIUM** - Optique IR - HHI: 0.91 🔴 + Restrictions export CN
- **INDIUM** - Écrans tactiles (ITO) - HHI: 0.78
- **ARSENIC** - GaAs (RF militaire) - HHI: 0.87 ⚠️
- **SELENIUM** - Photovoltaïque CIGS - HHI: 0.62
- **TELLURIUM** - CdTe solaire - HHI: 0.68

## 🚀 Utilisation

### Test Standalone (Phase 1)

```bash
cd Flask/fluxStrategiques
python test_standalone.py
```

### API Flask (Développement)

```bash
cd Flask/fluxStrategiques
python routes.py
# Serveur sur http://localhost:5001
```

### Endpoints Principaux

```http
GET /api/flux-strategiques/health
GET /api/flux-strategiques/materials
GET /api/flux-strategiques/materials/<CODE>
GET /api/flux-strategiques/analyze/<CODE>?region=EU27&profile=analyst
GET /api/flux-strategiques/dashboard?region=EU27
POST /api/flux-strategiques/compare
GET /api/flux-strategiques/indicators/hhi/<CODE>
GET /api/flux-strategiques/rare-earths/critical
GET /api/flux-strategiques/semiconductors/export-restricted
GET /api/flux-strategiques/semiconductors/taiwan-risk
```

### Exemple d'Analyse

```python
from fluxStrategiques.analytics.risk_aggregator import SupplyRiskAggregator

aggregator = SupplyRiskAggregator()
result = aggregator.analyze_material_risk("NEODYMIUM", region="EU27")

print(f"Score composite: {result['composite_score']}/100")
print(f"Catégorie: {result['risk_category']}")
print(f"Recommandations: {result['recommendations']}")
```

## 📈 Roadmap

### ✅ Phase 1 : Core Indicators (COMPLÉTÉE)
- [x] Structure module standalone
- [x] Catalogues matériaux (terres rares + semi-conducteurs)
- [x] 4 indicateurs de base
- [x] Agrégateur de scores
- [x] Blueprint Flask
- [x] Tests validation technique

### ✅ Phase 2 : Validation Technique (COMPLÉTÉE)
- [x] Tests avec données réelles (World Bank, Eurostat, yFinance)
- [x] Benchmarking résultats
- [x] Ajustement formules
- [x] Wrappers calculateurs (`calculators.py`)
- [x] Rapport validation JSON
- [x] Documentation complète (`PHASE2_VALIDATION.md`)

### ✅ Phase 3 : Intégration App (COMPLÉTÉE)
- [x] Blueprint d'intégration (`app_integration.py`)
- [x] Templates UI (dashboard.html)
- [x] Visualisations interactives (Chart.js)
- [x] JavaScript frontend (dashboard.js)
- [x] Documentation intégration (`INTEGRATION_GUIDE.md`)
- [x] Documentation Phase 3 (`PHASE3_INTEGRATION.md`)
- [x] 12 endpoints API fonctionnels
- [x] Design responsive Tailwind

### 🚧 Phase 4 : RAG Orchestrator (Ultérieur)
- [ ] Intégration IA GGUF
- [ ] Orchestration formules académiques + IA
- [ ] Méthodes hybrides
- [ ] Injection autres indicateurs

## 🔗 Intégration APIs GEOPOL

Le module s'intègre avec les APIs déjà présentes dans GEOPOL Analytics :

- **World Bank API** : WGI (gouvernance), production minière
- **Eurostat Comext** : Flux commerciaux UE
- **yFinance / Module Boursier** : Prix commodités, indices (REMX, SOXX)

## 📝 Dépendances

**Python >= 3.8**

```txt
Flask
logging (stdlib)
typing (stdlib)
datetime (stdlib)
```

**APIs externes** (déjà dans GEOPOL) :
- World Bank API Client
- Eurostat Client
- yFinance / Module Boursier

## 🛡️ Licence & Conformité

- **Code** : Propriétaire GEOPOL Analytics
- **Formules académiques** : Domaine public (HHI, WGI, etc.)
- **Architecture** : Indépendante, aucune dérivation GPL-3
- **Données** : Sources publiques (World Bank, Eurostat, yFinance)

## 📧 Contact

Module développé pour **GEOPOL Analytics**
Architecture différenciée - Juridiquement indépendant
