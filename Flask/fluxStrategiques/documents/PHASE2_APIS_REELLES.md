# Phase 2 : Connexion aux APIs Réelles

## ✅ Objectif

Remplacer les données fallback (catalogues statiques) par des données réelles récupérées depuis:
- **World Bank API** : Production minérale + gouvernance (WGI)
- **yFinance API** : Prix et volatilité des proxy boursiers
- **Eurostat API** : Données de commerce (imports/exports)

---

## 📁 Fichiers créés/modifiés

### Nouveaux fichiers

**1. `data_collector.py`**
- Module central de collecte de données
- Classe `FluxStrategiquesDataCollector`
- Méthodes:
  - `get_mineral_production_data()` : Production depuis World Bank
  - `get_wgi_governance_scores()` : Scores WGI depuis World Bank
  - `get_price_history()` : Historique prix depuis yFinance
  - `get_trade_data()` : Commerce depuis Eurostat
  - `get_comprehensive_data()` : Collecte complète pour un matériau

**2. `test_phase2_apis.py`**
- Script de test pour vérifier la connexion aux APIs
- 4 tests:
  1. Connexion World Bank
  2. Connexion yFinance
  3. Data Collector (collecte complète)
  4. Analyse complète avec données réelles

### Fichiers modifiés

**1. `analytics/risk_aggregator.py`**
- Ajout de l'import `FluxStrategiquesDataCollector`
- Initialisation du collector dans `__init__`
- Modification de `analyze_material_risk()`:
  - Appel à `data_collector.get_comprehensive_data()`
  - Passage des données réelles aux indicateurs
  - Ajout des champs `data_sources_used` et `real_data_available` au rapport

---

## 🔌 Architecture de collecte

### Flux de données

```
User Request
    ↓
SupplyRiskAggregator.analyze_material_risk()
    ↓
FluxStrategiquesDataCollector.get_comprehensive_data()
    ├── get_mineral_production_data()    → World Bank API
    ├── get_wgi_governance_scores()       → World Bank WGI
    ├── get_price_history()               → yFinance API
    └── get_trade_data()                  → Eurostat API
    ↓
Données réelles → Indicateurs
    ├── SupplyConcentrationIndicator (HHI)
    ├── GeopoliticalRiskIndicator
    ├── PriceVolatilityIndicator
    └── TradeDependencyIndicator
    ↓
Score composite + Rapport
```

### Fallback intelligent

Si une API n'est pas disponible ou ne retourne pas de données:
1. Le collector retourne `None` pour cette source
2. L'indicateur utilise automatiquement les données fallback du catalogue
3. Le rapport indique la source utilisée: `REAL_DATA` ou `CATALOG_ESTIMATE`

---

## 🧪 Tests

### Lancer les tests

```bash
cd Flask/fluxStrategiques
python test_phase2_apis.py
```

### Résultats attendus

✅ **Test 1: World Bank**
- Connexion au client
- Récupération PIB France
- Affichage de la valeur

✅ **Test 2: yFinance**
- Connexion au client
- Récupération prix MP Materials
- Affichage des données historiques

✅ **Test 3: Data Collector**
- Collecte complète pour NEODYMIUM
- Affichage des sources actives
- Détails production, prix, gouvernance

✅ **Test 4: Analyse Complète**
- Analyse risque NEODYMIUM avec données réelles
- Score composite
- Indicateurs détaillés
- Facteurs de risque

---

## 📊 Exemples de résultats

### Avec données réelles

```json
{
  "material_code": "NEODYMIUM",
  "region": "EU27",
  "composite_score": 78.5,
  "risk_category": "ÉLEVÉ",
  "real_data_available": true,
  "data_sources_used": [
    "world_bank_production",
    "world_bank_wgi",
    "yfinance"
  ],
  "indicators": {
    "concentration": {
      "hhi": 0.82,
      "risk_score": 85.2,
      "data_source": "REAL_DATA",
      "top_producers": [
        {"country": "CN", "share": 86.0},
        {"country": "US", "share": 8.5}
      ]
    },
    "geopolitical": {
      "weighted_risk_score": 72.3,
      "data_source": "REAL_DATA"
    },
    "price_volatility": {
      "risk_score": 65.8,
      "data_source": "REAL_DATA"
    },
    "trade_dependency": {
      "risk_score": 90.1,
      "data_source": "CATALOG_ESTIMATE"
    }
  }
}
```

### Sans données réelles (fallback)

```json
{
  "material_code": "NEODYMIUM",
  "real_data_available": false,
  "data_sources_used": [],
  "indicators": {
    "concentration": {
      "data_source": "CATALOG_ESTIMATE",
      "hhi": 0.80
    }
  }
}
```

---

## 🔑 Configuration requise

### World Bank

Aucune clé API requise (API publique)

### yFinance

Aucune clé API requise

### Eurostat

Aucune clé API requise

---

## 📝 Métadonnées matériaux requises

Pour que la collecte fonctionne, chaque matériau dans le catalogue doit avoir:

```python
{
    "code": "NEODYMIUM",
    "name": "Néodyme",

    # Pour World Bank (production)
    "world_bank_indicator": "TX.VAL.MRCH.CD.WT",  # Optionnel
    "main_producers": ["CN", "US", "AU"],         # Liste pays ISO2

    # Pour yFinance (prix)
    "yfinance_proxies": ["MP", "REMX", "LIT"],    # Tickers proxy

    # Pour Eurostat (commerce)
    "eurostat_cn_code": "2805300000",             # Code CN

    # Fallbacks (toujours présents)
    "supply_concentration_hhi": 0.80,
    "geopolitical_tension": 75.0,
    "price_volatility_index": 60.0
}
```

---

## ⚡ Performance

### Temps de réponse estimé

- **Sans données réelles** (fallback pur) : ~50ms
- **Avec World Bank seul** : ~1-2s (3-5 pays)
- **Avec yFinance seul** : ~2-3s (2-3 tickers)
- **Collecte complète** : ~3-5s (toutes sources)

### Optimisations futures

- Cache SQLite des données API (TTL 24h)
- Collecte asynchrone en arrière-plan
- Pre-warming des données critiques au démarrage

---

## 🐛 Dépannage

### World Bank ne retourne aucune donnée

**Cause** : Indicateur WB incorrect ou pays sans données

**Solution** :
1. Vérifier le code indicateur WB
2. Essayer d'autres codes pays
3. Utiliser fallback (automatique)

### yFinance timeout

**Cause** : Ticker invalide ou API lente

**Solution** :
1. Vérifier les symbols de ticker
2. Augmenter le timeout dans le collector
3. Utiliser fallback (automatique)

### Eurostat indisponible

**Cause** : Code CN invalide ou API maintenance

**Solution** :
1. Vérifier le code CN (8 chiffres)
2. Réessayer plus tard
3. Utiliser fallback (automatique)

---

## 📈 Prochaines étapes (Phase 3)

1. ✅ Graphiques Chart.js dans le dashboard
2. ✅ Comparaison côte-à-côte de matériaux
3. ✅ Export des rapports (JSON, CSV)
4. ✅ Documentation utilisateur complète

---

## 👨‍💻 Développé par

GEOPOL Analytics - Module FluxStrategiques
Phase 2 complétée le 2024-12-22

---

## 📚 Références

- [World Bank API Documentation](https://datahelpdesk.worldbank.org/knowledgebase/articles/889392)
- [yFinance Documentation](https://pypi.org/project/yfinance/)
- [Eurostat API Guide](https://ec.europa.eu/eurostat/web/main/data/web-services)
