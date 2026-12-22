# Configuration Prometheus & Grafana - Module FluxStrategiques

## 📊 Endpoints Disponibles

### Métriques Prometheus (format texte) : non disponibles
```
GET /flux-strategiques/metrics
```
**Non disponible** (audit fonctionnel du 17/12/2026) : le collecteur du module (`APIMetricsCollector`) n'a jamais produit
ce format. L'adresse répond 501 avec un message explicite, au lieu d'une erreur 500 muette. Les métriques et noms décrits
plus bas sont un projet, pas l'état du code. Les mesures existantes sont servies en JSON (section suivante).

**Exemple de configuration Prometheus** :
```yaml
scrape_configs:
  - job_name: 'flux_strategiques'
    scrape_interval: 30s
    static_configs:
      - targets: ['localhost:5000']
    metrics_path: '/flux-strategiques/metrics'
```

### Métriques JSON (pour dashboards custom)
```
GET /flux-strategiques/api/monitoring/metrics
```
Retourne les métriques agrégées au format JSON.

### Erreurs récentes
```
GET /flux-strategiques/api/monitoring/errors?limit=10
```
Liste des dernières erreurs d'API.

---

## 📈 Métriques Exposées

### Compteurs
- `flux_api_calls_total` (labels: source, material, status)
- `flux_alerts_total` (labels: material, severity)

### Histogrammes
- `flux_data_latency_seconds` (labels: source, material)

### Gauges
- `flux_risk_score` (labels: material, region, indicator)
- `flux_data_freshness_hours` (labels: material, source)

---

## 🎨 Dashboards Grafana

### Import du Dashboard
1. Ouvrir Grafana (http://localhost:3001 par défaut)
2. Créer un nouveau dashboard ou importer
3. Sélectionner la source de données Prometheus
4. Configurer les panels avec les métriques ci-dessus

### Panels Recommandés

| Panel | Metric | Description |
|-------|--------|-------------|
| Risk Scores Global | `flux_risk_score` | Score de risque moyen par matériau |
| API Latency P95 | `flux_data_latency_seconds` | Latence 95e percentile |
| API Success Rate | `flux_api_calls_total` | Taux de succès des appels API |
| Data Freshness | `flux_data_freshness_hours` | Ancienneté des données |
| Alerts by Severity | `flux_alerts_total` | Nombre d'alertes par sévérité |

---

## 📝 Structured Logging (JSON)

Le module utilise désormais un logger structuré en JSON. Les logs sont émis sur `stdout` et peuvent être collectés par :

### Avec Promtail (Loki)
```yaml
scrape_configs:
  - job_name: 'flux_strategiques_logs'
    static_configs:
      - targets:
          - localhost
        labels:
          job: 'flux_strategiques'
          __path__: '/var/log/geopol/flux_strategiques.log'  # si fichier configuré
```

### Avec Filebeat
```yaml
filebeat.inputs:
  - type: log
    enabled: true
    paths:
      - /var/log/geopol/flux_strategiques.log
    json.keys_under_root: true
    json.add_error_key: true
```

### Champs des logs JSON
```json
{
  "timestamp": "2026-03-04T06:10:00.000Z",
  "level": "INFO",
  "logger": "Flask.fluxStrategiques.data_collector",
  "module": "data_collector",
  "function": "get_mineral_production_data",
  "line": 134,
  "message": "[OK] World Bank: 10 pays avec données pour NEODYMIUM",
  "material_code": "NEODYMIUM",
  "api_type": "world_bank",
  "response_time_ms": 1250.5,
  "cache_hit": false,
  "data_source": "world_bank_production"
}
```

---

## 🔧 Activation du Logging Fichier

Pour activer l'écriture des logs dans un fichier (recommandé pour la production) :

```python
# Dans Flask/refactored_economic.py ou point d'entrée de l'app
from fluxStrategiques.logging_config import configure_flux_logging

configure_flux_logging(
    log_level="INFO",
    json_format=True,
    log_file="/var/log/geopol/flux_strategiques.log",  # Chemin absolu
    max_bytes=10_000_000,  # 10 MB par fichier
    backup_count=5  # 5 fichiers de rotation
)
```

---

## 🚀 Vérification de l'Intégration

### Tester les métriques Prometheus
```bash
curl http://localhost:5000/flux-strategiques/metrics | head -20
```
Doit afficher des lignes commençant par `# HELP` et des métriques.

### Tester le structured logging
```bash
# Générer une requête vers le dashboard
curl "http://localhost:5000/flux-strategiques/api/dashboard?region=EU27"

# Vérifier les logs stdout (JSON)
# Les logs doivent être au format JSON avec champs contextuels
```

### Vérifier dans Grafana
1. Créer un dashboard
2. Ajouter un panel de type "Time series"
3. Query: `flux_risk_score{material="NEODYMIUM"}`
4. Doit afficher les valeurs si des analyses ont été effectuées

---

## 📊 Dashboard Pré-Configuré

Un dashboard Grafana JSON est disponible dans :
```
Flask/fluxStrategiques/optimized/monitoring/templates/monitoring/dashboard.html
```

Pour l'importer :
1. Grafana → + → Import
2. Uploader le fichier HTML (il contient le JSON de Dashboard)
3. Sélectionner la source de données Prometheus
4. Ajuster les targets si nécessaire

---

## 🐛 Dépannage

### Les métriques ne s'affichent pas dans Prometheus
- Vérifier que `prometheus_client` est installé :
  ```bash
  pip list | grep prometheus
  ```
- Vérifier que l'endpoint `/flux-strategiques/metrics` retourne du texte (pas JSON)
- Consulter les logs de Prometheus : `prometheus --config.file=...`

### Les logs ne sont pas au format JSON
- Vérifier que `configure_flux_logging(json_format=True)` est appelé au démarrage
- Les logs sont envoyés à `stdout` par défaut, vérifier la sortie de l'application

### structured_logger non disponible dans un module
- Importer avec `from .logging_config import get_structured_logger`
- Vérifier que `logging_config.py` est présent dans le même package

---

## 📚 Références

- [Prometheus Client Python](https://github.com/prometheus/client_python)
- [Grafana Loki](https://grafana.com/oss/loki/)
- [FluxStrategiques PHASE2_RAPPORT.md](../PHASE2_COMPLETED.md)

---

**Dernière mise à jour** : 2026-03-04 (Sprint 2.8)
