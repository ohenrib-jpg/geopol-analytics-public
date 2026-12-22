# TODOlist — Migrations GDELT restantes

**État** : 6/6 migrations faites ✅ — consolidation + nettoyage terminés.
**Nouveau connecteur** : `Flask/modules/economic/connectors/gdelt.py` — `GDELTStructuredConnector(ConnectorBase)`
**Disponible via** : `current_app.config['gdelt_structured_connector']` ou `ctx.gdelt_structured_connector`

---

## ✅ Migration 1 — `Flask/fluxStrategiques/app_integration.py` (FAIT)

- Lazy init ligne 507-515 : priorité `gdelt_structured_connector`, fallback `GDELTConnector()`
- Les 5 call sites (`search_material_news`, `get_geopolitical_risk`, `get_supply_chain_alerts`) utilisent la variable `gdelt_client` déjà résolue — pas de changement de code nécessaire
- Wrapper `search_material_news` ajouté au nouveau connecteur

---

## ✅ Migration 2 — `Flask/fluxStrategiques/alerts_generator.py` (FAIT)

- Property `gdelt_client` ligne 72-88 : priorité `current_app.config['gdelt_structured_connector']`, fallback `GDELTConnector(cache_ttl=600)`
- `_scan_gdelt()` inchangé — appelle `get_supply_chain_alerts` + `get_geopolitical_risk` (signatures identiques)

---

## ✅ Migration 3 — `Flask/security_governance/__init__.py` (FAIT)

- Accesseur `_get_gdelt_structured()` ajouté ligne 44-53 : priorité `current_app.config`, fallback `incident_connector`
- 4 call sites migrés : lines 2755, 2854, 3102, 3702
- `get_recent_incidents` remplacé par `get_security_summary` (format de retour identique)

---

## ✅ Migration 4 — `signals_routes.py` (FAIT)

- 2 call sites : `/api/signals/conflicts/geojson` + `/api/signals/health`
- Health check enrichi (api_mode, tone_coverage, geo_coverage)

---

## ✅ Migration 5 — Consolidation `GDELTConflictConnector` (FAIT)

- Paramètre `gdelt_conflict_connector` renommé en `gdelt_connector` dans `MultiConflictAggregator` + factory
- `conflict_service.py` : utilise `current_app.config['gdelt_structured_connector']` au lieu de `get_gdelt_conflict_connector()`
- `security_governance/__init__.py` : 2 call sites migrés vers `_get_gdelt_structured()` + `gdelt_connector=` param
- Import `global_incident_connector` supprimé (fallback `None`)

**Fichiers impactés :**
- `Flask/security_governance/multi_conflict_aggregator.py` — `self.gdelt` = instance du connecteur
- `Flask/security_governance/conflict_service.py` — instancie `get_gdelt_conflict_connector()`
- `Flask/security_governance/__init__.py` — 2 chemins passent `gdelt_conflict_connector=` à `get_multi_conflict_aggregator()`

**Interface attendue par `MultiConflictAggregator` :**
```python
self.gdelt.get_conflict_events(days=7, limit=200)
# Retourne: {'success': True, 'events_count': N, 'events': [...], 'by_country': {}, 'by_type': {}}
```

Le nouveau `GDELTStructuredConnector.get_conflict_events()` retourne exactement ce format.
La migration consiste à remplacer `GDELTConflictConnector()` par `ctx.gdelt_structured_connector` dans les 3 fichiers.

---

## ✅ Migration 6 — Nettoyage (FAIT)

- Fichiers renommés en `.deprecated` :
  - `Flask/security_governance/global_incident_connector.py`
  - `Flask/security_governance/gdelt_conflict_connector.py`
  - `Flask/fluxStrategiques/indicators/gdelt_connector.py`
- Imports restants supprimés (`__init__.py`, `init/services.py`)
- GDELT réactivé dans `archiviste_v4/config.py` (`GDELT_ENABLED = True`)

---

## Tests de validation

```bash
# Test Signals (migré)
curl "http://localhost:5000/api/signals/conflicts/geojson?days=7&sources=gdelt&limit=5"
curl "http://localhost:5000/api/signals/health"

# Test Flux Stratégiques (migré)
curl "http://localhost:5000/flux-strategiques/api/gdelt/NEODYMIUM"
curl "http://localhost:5000/flux-strategiques/api/materials/NEODYMIUM/risk"

# Test Security (migré)
curl "http://localhost:5000/api/incidents/security-summary"

# Health check qualité
python -c "
from Flask.modules.economic.connectors.gdelt import GDELTStructuredConnector
c = GDELTStructuredConnector()
print(c.health_check())
"
```

**Difficulté** : Faible — tous les appels sont dans `try/except` avec fallback.

### Call sites à migrer

| Ligne | Ancien appel | Remplacer par |
|---|---|---|
| ~509 | `GDELTConnector()` (lazy init) | Retirer — injecter via blueprint param `gdelt_client=ctx.gdelt_structured_connector` |
| ~1278 | `gdelt_client.search_material_news(...)` | **À adapter** — voir ci-dessous |
| ~1331 | `gdelt_client.get_geopolitical_risk(material_code, days=days)` | `connector.get_geopolitical_risk(material_code, days=days)` ✅ même signature |
| ~1369 | `gdelt_client.get_supply_chain_alerts(code)` | `connector.get_supply_chain_alerts(code)` ✅ même signature |
| ~1407 | `gdelt_client.get_supply_chain_alerts(material_code.upper())` | `connector.get_supply_chain_alerts(material_code)` ✅ même signature |
| ~1901 | `StrategicSupplyRiskAnalyzer(gdelt_connector=gdelt_client)` | `StrategicSupplyRiskAnalyzer(gdelt_connector=connector)` |

### Note sur `search_material_news`

La méthode `search_material_news(material_code, days, max_results)` n'existe pas dans le nouveau connecteur. Deux options :

**Option A** : Ajouter un wrapper dans `GDELTStructuredConnector` :
```python
def search_material_news(self, material_code: str, days: int = 7, max_results: int = 20) -> Dict:
    """Wrapper compatibilité — délègue à get_geopolitical_risk + details"""
    result = self.get_geopolitical_risk(material_code, days=days)
    return {
        'success': result.get('success', False),
        'news': result.get('details', [])[:max_results],
        'total': result.get('events_count', 0),
        'source': 'GDELT Events API',
    }
```

**Option B** : Remplacer l'appel par `get_geopolitical_risk` directement (le champ `details` contient les articles).

### Étapes

1. Lire `app_integration.py` lines 480-570 pour comprendre l'injection du blueprint
2. Ajouter `gdelt_client` au `get_flux_strategiques_blueprint()` params (si pas déjà fait)
3. Remplacer `GDELTConnector()` lazy init par `gdelt_client` (reçu du caller)
4. Tester chaque endpoint :
   - `GET /flux-strategiques/api/materials/NEODYMIUM/risk` → `get_geopolitical_risk`
   - `GET /flux-strategiques/api/materials/NEODYMIUM/supply-alerts` → `get_supply_chain_alerts`
   - `GET /flux-strategiques/api/gdelt/NEODYMIUM` → `search_material_news` (wrapper)

---

## Migration 2 — `Flask/fluxStrategiques/alerts_generator.py` (2 call sites)

**Difficulté** : Faible — job en arrière-plan, try/except avec fallback.

### Call sites à migrer

| Ligne | Ancien appel | Remplacer par |
|---|---|---|
| ~76 | `self._gdelt_client = GDELTConnector(cache_ttl=600)` (lazy @property) | Recevoir `gdelt_client` dans le constructor |
| ~167 | `gdelt.get_supply_chain_alerts(material_code)` | `self._gdelt.get_supply_chain_alerts(material_code)` ✅ |
| ~172 | `gdelt.get_geopolitical_risk(material_code, days=7)` | `self._gdelt.get_geopolitical_risk(material_code, days=7)` ✅ |

### Étapes

1. Modifier le constructor `FluxAlertsGenerator.__init__()` pour accepter `gdelt_client`
2. Retirer la propriété `@property gdelt_client` lazy init
3. Dans `init/services.py`, passer `ctx.gdelt_structured_connector` au constructeur de `FluxAlertsGenerator`
4. Vérifier que le job APScheduler tourne correctement :
   - Chercher `FluxAlertsGenerator` dans `scheduled_jobs.py` ou `app_factory.py`
   - Vérifier le timer (30 min)

---

## Migration 3 — `Flask/security_governance/__init__.py` (4 call sites)

**Difficulté** : Moyenne — fichier de 4600+ lignes, formats de retour subtils.

### Call sites à migrer

| Ligne | Ancien appel | Remplacer par |
|---|---|---|
| ~37-38 | `incident_connector = get_global_incident_connector()` (module-level) | Remplacer par `ctx.gdelt_structured_connector` injecté via `current_app.config` |
| ~2744 | `incident_connector.get_recent_incidents(days, limit)` | `connector.get_security_summary(days)` — **attention**: format différent |
| ~2843 | `incident_connector.get_recent_incidents(days=14, limit=100)` | `connector.get_security_summary(days=14)` |
| ~3091 | `incident_connector.get_security_summary(days=7)` | `connector.get_security_summary(days=7)` ✅ même nom |
| ~3691 | `incident_connector.get_security_summary` (callable) | `connector.get_security_summary` ✅ |

### Point critique — `get_recent_incidents` vs `get_security_summary`

L'ancien `get_recent_incidents` retourne :
```python
{'success': True, 'incidents_count': N, 'incidents': [...], 'by_category': {}, 'by_country': {}}
```

Le nouveau `get_security_summary` retourne le **même format**. Mais le nom du champ diffère :
- Ancien : `incidents_count` + `incidents`
- Nouveau : `incidents_count` + `incidents` (identique)

Donc la migration de `get_recent_incidents` → `get_security_summary` est directe.
Les routes qui appellent `get_recent_incidents` utilisent `result.get('incidents', [])` — le champ existe dans les deux.

### Étapes

1. Lire `security_governance/__init__.py` around line 37 pour comprendre l'instanciation module-level
2. Remplacer `incident_connector` par un lazy accessor vers `current_app.config['gdelt_structured_connector']`
3. Remplacer les 2 appels à `get_recent_incidents` par `get_security_summary`
4. Garder `get_security_summary` tel quel (marche déjà)
5. Tester les routes :
   - `GET /api/incidents/security-summary`
   - `GET /api/acled/recent-news`
   - Dashboard analytics overview

---

## Migration 4 — Consolidation `GDELTConflictConnector`

**Difficulté** : Élevée — `MultiConflictAggregator` + `conflict_service.py` + `security_governance/__init__.py`.

Le `GDELTConflictConnector` est utilisé comme `self.gdelt` dans `MultiConflictAggregator`.

### Fichiers à modifier

| Fichier | Change |
|---|---|
| `security_governance/multi_conflict_aggregator.py` | Remplacer `self.gdelt.get_conflict_events()` par le nouveau connector |
| `security_governance/conflict_service.py` | Remplacer `get_gdelt_conflict_connector()` par `ctx.gdelt_structured_connector` |
| `security_governance/__init__.py` (2 chemins) | Idem |

### Étapes

1. Lire `multi_conflict_aggregator.py` : le constructor accepte `gdelt_conflict_connector=None`
2. Remplacer par `gdelt_structured_connector` — même interface `get_conflict_events(days, limit)`
3. Modifier `conflict_service.py` pour injecter le nouveau connector
4. Tester via `GET /api/incidents/security-summary` (passe par `ConflictService`)

---

## Migration 5 — Nettoyage

**Difficulté** : Faible — supprimer du code mort.

### Actions

1. Renommer les fichiers obsolètes en `.deprecated` :
   - `Flask/security_governance/global_incident_connector.py` → `.deprecated`
   - `Flask/security_governance/gdelt_conflict_connector.py` → `.deprecated`
   - `Flask/fluxStrategiques/indicators/gdelt_connector.py` → `.deprecated`
2. Mettre à jour `archiviste_v4/config.py` pour réactiver GDELT (était désactivé)
3. Ajouter `ctx.gdelt_structured_connector` à `Flask/context.py` (champ optionnel)
4. Mettre à jour `flask_config` pour pointer vers le nouveau

---

## Tests de validation après chaque migration

```bash
# Test Signals (déjà migré)
curl "http://localhost:5000/api/signals/conflicts/geojson?days=7&sources=gdelt&limit=5"
curl "http://localhost:5000/api/signals/health"

# Test Flux Stratégiques (après migration 1)
curl "http://localhost:5000/flux-strategiques/api/gdelt/NEODYMIUM"
curl "http://localhost:5000/flux-strategiques/api/materials/NEODYMIUM/risk"
curl "http://localhost:5000/flux-strategiques/api/materials/NEODYMIUM/supply-alerts"

# Test Security (après migration 3)
curl "http://localhost:5000/api/incidents/security-summary"
curl "http://localhost:5000/api/acled/recent-news"

# Health check qualité
python -c "
from Flask.modules.economic.connectors.gdelt import GDELTStructuredConnector
c = GDELTStructuredConnector()
print(c.health_check())
"
```

---

## Résumé des signatures compatibles

| Méthode | Ancien | Nouveau | Compatible ? |
|---|---|---|---|
| `get_conflict_events(days, limit)` | GDELTConflictConnector | ✅ GDELTStructuredConnector | ✅ format identique |
| `get_security_summary(days)` | GlobalIncidentConnector | ✅ GDELTStructuredConnector | ✅ format identique |
| `get_recent_incidents(days, limit)` | GlobalIncidentConnector | → `get_security_summary(days)` | ✅ champs identiques |
| `get_geopolitical_risk(code, days)` | GDELTConnector (flux) | ✅ GDELTStructuredConnector | ✅ format identique |
| `get_supply_chain_alerts(code)` | GDELTConnector (flux) | ✅ GDELTStructuredConnector | ✅ format identique |
| `search_material_news(code, days, max)` | GDELTConnector (flux) | **Manquant** — wrapper nécessaire | ⚠️ voir note |
| `health_check()` | N'existait pas | ✅ GDELTStructuredConnector | ✅ nouveau |
