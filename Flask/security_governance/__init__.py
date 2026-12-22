"""
Module Sécurité & Gouvernance - VERSION ENRICHIE
Surveillance sanctions, corruption et menaces cyber
Intégration complète des 3 plugins newarchi
+ UN OCHA/HDX (crises, conflits, humanitaire)
+ Global Incident Map (terrorisme, cyberattaques, tensions)
"""

from flask import Blueprint, render_template, jsonify, request
import requests
from datetime import datetime, timedelta
import logging
import json
import sys
import os
import concurrent.futures
import time
from Flask.utils.access import superadmin_required

# Import du SelfUpdatingFallback pour les données widget
try:
    from .security_cache import SelfUpdatingFallback
except ImportError:
    SelfUpdatingFallback = None

# Import des nouveaux connecteurs
try:
    from .ocha_hdx_connector import get_ocha_hdx_connector
    ocha_connector = get_ocha_hdx_connector()
    logger = logging.getLogger(__name__)
    logger.info("[OK] OCHA/HDX Connector chargé")
except Exception as e:
    logger = logging.getLogger(__name__)
    logger.warning(f"[WARN] Erreur chargement OCHA Connector: {e}")
    ocha_connector = None

def _get_gdelt_structured():
    """Accès lazy au GDELTStructuredConnector (Events API) depuis current_app."""
    try:
        from flask import current_app
        c = current_app.config.get('gdelt_structured_connector')
        if c:
            return c
    except RuntimeError:
        pass
    return None

try:
    # Essayer d'abord le chemin correct dans modules/
    from Flask.modules.security_governance.connectors.acled import ACLEDConnector, get_acled_connector
    # Initialiser immédiatement avec les variables d'environnement
    acled_connector = get_acled_connector()
    if acled_connector.email and acled_connector.password:
        logger.info("[OK] ACLED Connector initialise avec credentials .env")
    else:
        logger.warning("[WARN] ACLED Connector initialise SANS credentials (API limitee)")
except ImportError:
    try:
        # Fallback vers le chemin local
        from .acled_connector import ACLEDConnector, get_acled_connector
        acled_connector = get_acled_connector()
        if acled_connector.email and acled_connector.password:
            logger.info("[OK] ACLED Connector initialise avec credentials .env (fallback)")
        else:
            logger.warning("[WARN] ACLED Connector initialise SANS credentials (API limitee - fallback)")
    except Exception as e:
        logger.warning(f"[WARN] Erreur import ACLED Connector (tous chemins): {e}")
        acled_connector = None

# ACLED via HDX (Humanitarian Data Exchange) - données agrégées gratuites, sans authentification
try:
    from .acled_hdx_connector import get_acled_hdx_connector, PRIORITY_HOTSPOTS
    acled_hdx_connector = get_acled_hdx_connector()
    logger.info("[OK] ACLED HDX Connector initialisé (données ACLED gratuites via HDX)")

    # Warm-up en arrière-plan : précharger les 8 pays prioritaires au démarrage
    def _warmup_hdx_cache():
        try:
            logger.info("[HDX] Warm-up cache arrière-plan démarré (8 pays prioritaires)...")
            result = acled_hdx_connector.get_recent_conflicts(months=1, countries=PRIORITY_HOTSPOTS)
            if result.get('success'):
                logger.info(f"[HDX] Cache préchauffé : {result['total_events']} événements, "
                            f"{result['countries_loaded']} pays")
        except Exception as _e:
            logger.debug(f"[HDX] Warm-up ignoré: {_e}")

    import threading
    threading.Thread(target=_warmup_hdx_cache, daemon=True, name="hdx-warmup").start()

except Exception as e:
    logger.warning(f"[WARN] Erreur import ACLED HDX Connector: {e}")
    acled_hdx_connector = None

# UCDP (Uppsala Conflict Data Program) - remplacement ACLED Archive
try:
    from .ucdp_connector import UCDPConnector
    ucdp_connector = UCDPConnector()
    logger.info("[OK] UCDP Connector initialisé (remplacement ACLED Archive)")
except Exception as e:
    logger.warning(f"[WARN] Erreur import UCDP Connector: {e}")
    ucdp_connector = None

# ACLED Archive désactivé (remplacé par UCDP)
acled_archive_connector = None

# MultiConflictAggregator - Agrégation multi-sources pour les conflits (instance UNIQUE)
multi_conflict_aggregator = None
conflict_rss_analyzer = None  # Sera initialisé plus tard via init avec db_manager
# Utiliser acled_hdx_connector (gratuit, sans auth) en priorité
acled_for_aggregator = acled_hdx_connector if acled_hdx_connector else acled_connector

try:
    from .multi_conflict_aggregator import get_multi_conflict_aggregator

    multi_conflict_aggregator = get_multi_conflict_aggregator(
        ucdp_connector=ucdp_connector,
        gdelt_connector=_get_gdelt_structured(),
        conflict_rss_analyzer=None,  # Sera injecté plus tard via init_security_governance_connectors
        acled_connector=acled_for_aggregator
    )
    logger.info("[OK] MultiConflictAggregator initialisé")
except Exception as e:
    logger.warning(f"[WARN] Erreur import/init MultiConflictAggregator: {e}")

# ConflictService - Service unifié, réutilise le même aggregator (pas de duplication)
try:
    from .conflict_service import get_conflict_service
    conflict_service = get_conflict_service(
        aggregator=multi_conflict_aggregator,
        ucdp_connector=ucdp_connector,
        acled_connector=acled_for_aggregator if multi_conflict_aggregator is None else None
    )
    if conflict_service.is_available():
        logger.info("[OK] ConflictService initialisé (UCDP comme source)")
    else:
        logger.warning("[WARN] ConflictService initialisé mais aucune source disponible")
except Exception as e:
    logger.warning(f"[WARN] Erreur import ConflictService: {e}")
    conflict_service = None

# AlienVault OTX (Open Threat Exchange) - Threat Intelligence
try:
    from .alienvault_otx_connector import AlienVaultOTXConnector, get_alienvault_otx_connector
    alienvault_connector = get_alienvault_otx_connector()
    # Vérifier la clé API
    if alienvault_connector.api_key:
        logger.info("[OK] AlienVault OTX Connector initialisé avec clé API")
    else:
        logger.warning("[WARN] AlienVault OTX Connector initialisé SANS clé API (fonctionnalités limitées)")
except Exception as e:
    logger.warning(f"[WARN] Erreur import AlienVault OTX Connector: {e}")
    alienvault_connector = None

# OpenSanctions - Sanctions, PEPs, Crime
try:
    from .opensanctions_connector import OpenSanctionsConnector, get_opensanctions_connector
    opensanctions_connector = get_opensanctions_connector()
    if opensanctions_connector.api_key:
        logger.info("[OK] OpenSanctions Connector initialise avec cle API")
    else:
        logger.info("[OK] OpenSanctions Connector initialise (sans cle API - rate limit)")
except Exception as e:
    logger.warning(f"[WARN] Erreur import OpenSanctions Connector: {e}")
    opensanctions_connector = None

# OFAC SDN - Direct connector
try:
    from .ofac_sdn_connector import OFACSDNConnector, get_ofac_sdn_connector
    ofac_connector = get_ofac_sdn_connector()
    logger.info("[OK] OFAC SDN Direct Connector chargé")
except Exception as e:
    logger.warning(f"[WARN] Erreur import OFAC SDN Connector: {e}")
    ofac_connector = None

# EU Sanctions - Direct connector
try:
    from .eu_sanctions_connector import EUSanctionsConnector
    eu_sanctions_connector = EUSanctionsConnector()
    logger.info("[OK] EU Sanctions Direct Connector chargé")
except Exception as e:
    logger.warning(f"[WARN] Erreur import EU Sanctions Connector: {e}")
    eu_sanctions_connector = None

# UN Sanctions - Conseil de Sécurité
try:
    from .un_sanctions_connector import UNSanctionsConnector, get_un_sanctions_connector
    un_sanctions_connector = get_un_sanctions_connector()
    logger.info("[OK] UN Sanctions Connector chargé")
except Exception as e:
    logger.warning(f"[WARN] Erreur import UN Sanctions Connector: {e}")
    un_sanctions_connector = None

# DG Trésor - Gels d'avoirs France
try:
    from .dg_tresor_connector import DGTresorConnector, get_dg_tresor_connector
    dg_tresor_connector = get_dg_tresor_connector()
    logger.info("[OK] DG Trésor Connector chargé")
except Exception as e:
    logger.warning(f"[WARN] Erreur import DG Trésor Connector: {e}")
    dg_tresor_connector = None

# French Sanctions - Connecteur unifié (DG Trésor + UE appliquées par la France)
try:
    from .french_sanctions_connector import get_french_sanctions_connector
    french_sanctions_connector = get_french_sanctions_connector(dg_tresor_connector=dg_tresor_connector)
    logger.info("[OK] French Sanctions Connector chargé")
except Exception as e:
    logger.warning(f"[WARN] Erreur import French Sanctions Connector: {e}")
    french_sanctions_connector = None

# Transparency CPI - Direct connector
try:
    from .transparency_cpi_connector import get_transparency_cpi_connector
    cpi_connector = get_transparency_cpi_connector()
    logger.info("[OK] Transparency CPI Connector chargé")
except Exception as e:
    logger.warning(f"[WARN] Erreur import CPI Connector: {e}")
    cpi_connector = None

# World Bank Corruption - Direct connector
try:
    from .worldbank_corruption_connector import get_worldbank_corruption_connector
    worldbank_corruption_connector = get_worldbank_corruption_connector()
    logger.info("[OK] World Bank Corruption Connector chargé")
except Exception as e:
    logger.warning(f"[WARN] Erreur import World Bank Corruption Connector: {e}")
    worldbank_corruption_connector = None

# Dashboard Analytics
try:
    from .analytics_dashboard import get_security_analytics_dashboard
    security_analytics_dashboard = get_security_analytics_dashboard()
    logger.info("[OK] Security Analytics Dashboard chargé")
except Exception as e:
    logger.warning(f"[WARN] Erreur chargement Analytics Dashboard: {e}")
    security_analytics_dashboard = None

# Cache Monitoring
try:
    from .cache_monitoring import get_cache_monitor
    cache_monitor = get_cache_monitor()
    logger.info("[OK] Cache Monitor chargé")
except Exception as e:
    logger.warning(f"[WARN] Erreur chargement Cache Monitor: {e}")
    cache_monitor = None

# Report Generator
try:
    from .report_generator import get_report_generator
    report_generator = get_report_generator()
    logger.info("[OK] Report Generator chargé")
except Exception as e:
    logger.warning(f"[WARN] Erreur chargement Report Generator: {e}")
    report_generator = None

# Circuit Breaker Manager
try:
    from .circuit_breaker import CircuitBreakerManager
    circuit_breaker_manager = CircuitBreakerManager()
    logger.info("[OK] Circuit Breaker Manager chargé")
except Exception as e:
    logger.warning(f"[WARN] Erreur chargement Circuit Breaker Manager: {e}")
    circuit_breaker_manager = None

# ============================================================================
# PLUGINS NEWARCHI - CORRECTION TOTALE
# ============================================================================

import sys
import os
import logging

logger = logging.getLogger(__name__)

# Ajouter le chemin des plugins newarchi
current_dir = os.path.dirname(os.path.abspath(__file__))
geo_root = os.path.dirname(os.path.dirname(current_dir))  # Remonter a GEO/
newarchi_dir = os.path.join(geo_root, 'newarchi')
corruption_path = os.path.join(newarchi_dir, 'plugins', 'corruption-monitoring')
sanctions_path = os.path.join(newarchi_dir, 'plugins', 'sanctions-monitor')
threat_path = os.path.join(newarchi_dir, 'plugins', 'threat-intelligence')

logger.info(f"[PLUGIN] Chemin corruption: {corruption_path}")
logger.info(f"[PLUGIN] Chemin sanctions: {sanctions_path}")
logger.info(f"[PLUGIN] Chemin threat: {threat_path}")

# Vérifier l'existence des répertoires
for name, path in [('corruption', corruption_path), ('sanctions', sanctions_path), ('threat', threat_path)]:
    if os.path.exists(path):
        logger.info(f"[PLUGIN] Répertoire {name} trouvé: {path}")
    else:
        logger.warning(f"[PLUGIN] Répertoire {name} introuvable: {path}")

# Import dynamique pour éviter le cache des modules
import importlib.util

def load_plugin_from_path(plugin_path, plugin_name):
    """Charge un plugin depuis son chemin avec importlib pour éviter le cache"""
    plugin_file = os.path.join(plugin_path, 'plugin.py')
    if not os.path.exists(plugin_file):
        logger.warning(f"[PLUGIN] Fichier plugin.py introuvable: {plugin_file}")
        return None

    # Créer un nom de module unique pour éviter les collisions
    module_name = f"newarchi_plugin_{plugin_name}"

    spec = importlib.util.spec_from_file_location(module_name, plugin_file)
    if spec is None:
        logger.warning(f"[PLUGIN] Impossible de créer spec pour: {plugin_file}")
        return None

    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)

    return module.Plugin({})

# CORRUPTION PLUGIN
try:
    logger.info(f"[PLUGIN] Import corruption depuis: {corruption_path}")
    corruption_plugin = load_plugin_from_path(corruption_path, 'corruption')
    if corruption_plugin:
        logger.info("[OK] Plugin Corruption Monitoring chargé")
    else:
        logger.warning("[WARN] Plugin Corruption Monitoring non chargé")
except Exception as e:
    logger.warning(f"[WARN] Erreur chargement Corruption Plugin: {e}", exc_info=True)
    corruption_plugin = None

# SANCTIONS PLUGIN
try:
    logger.info(f"[PLUGIN] Import sanctions depuis: {sanctions_path}")
    sanctions_plugin = load_plugin_from_path(sanctions_path, 'sanctions')
    if sanctions_plugin:
        logger.info("[OK] Plugin Sanctions Monitor chargé")
    else:
        logger.warning("[WARN] Plugin Sanctions Monitor non chargé")
except Exception as e:
    logger.warning(f"[WARN] Erreur chargement Sanctions Plugin: {e}", exc_info=True)
    sanctions_plugin = None

# THREAT PLUGIN
try:
    logger.info(f"[PLUGIN] Import threat depuis: {threat_path}")
    threat_plugin = load_plugin_from_path(threat_path, 'threat')
    if threat_plugin:
        logger.info("[OK] Plugin Threat Intelligence chargé")
    else:
        logger.warning("[WARN] Plugin Threat Intelligence non chargé")
except Exception as e:
    logger.warning(f"[WARN] Erreur chargement Threat Plugin: {e}", exc_info=True)
    threat_plugin = None

# incident_connector : anciennement GDELTConflictConnector, maintenant
# accessible via _get_gdelt_structured() (lazy via current_app.config).
# Conservé à None pour compatibilité — les routes utilisent _get_gdelt_structured().
incident_connector = None

# ============================================================================
# WIDGET FALLBACK — Données auto-actualisables
# ============================================================================

def _fetch_widget_live_data():
    """Fonction de mise à jour pour le widget fallback (appelée en arrière-plan)"""
    try:
        conflicts = 0
        corruption = 43
        sanctions = 0

        # Essayer de récupérer des données réelles
        if conflict_service and conflict_service.is_available():
            try:
                summary = conflict_service.get_recent_summary(days=7)
                conflicts = summary.get('total_events', 0)
            except Exception:
                pass

        if cpi_connector:
            try:
                cpi_data = cpi_connector.get_cpi_data()
                if cpi_data.get('success'):
                    corruption = cpi_data.get('average_score', 43)
            except Exception:
                pass

        return {
            'active_conflicts': conflicts or 'N/A',
            'corruption_index': corruption if corruption != 'N/A' else 'N/A',
            'recent_sanctions': sanctions or 'N/A'
        }
    except Exception:
        return {'active_conflicts': 'N/A', 'corruption_index': 'N/A', 'recent_sanctions': 'N/A'}


_widget_fallback = None
if SelfUpdatingFallback:
    try:
        _widget_fallback = SelfUpdatingFallback(
            name='widget',
            update_func=_fetch_widget_live_data,
            ttl_seconds=1800,  # 30 minutes
            initial_data={'active_conflicts': 'N/A', 'corruption_index': 'N/A', 'recent_sanctions': 'N/A'}
        )
        logger.info("[OK] Widget fallback auto-actualisable initialisé")
    except Exception as e:
        logger.warning(f"[WARN] Erreur init widget fallback: {e}")


# ============================================================================
# FONCTIONS UTILITAIRES — SOURCES GRATUITES ACCESSIBLES
# ============================================================================

def _fetch_cisa_kev_live(limit=20):
    """Récupère les vulnérabilités CISA KEV (Known Exploited Vulnerabilities) — gratuit, sans auth."""
    try:
        url = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
        resp = requests.get(url, timeout=8)
        resp.raise_for_status()
        data = resp.json()
        # Trier du plus récent au plus ancien (dateAdded décroissant)
        all_vulns = data.get('vulnerabilities', [])
        all_vulns_sorted = sorted(all_vulns, key=lambda x: x.get('dateAdded', ''), reverse=True)
        vulns = all_vulns_sorted[:limit]
        result = []
        for v in vulns:
            severity = 'High'
            if v.get('cvssScore'):
                score = float(v.get('cvssScore', 0))
                severity = 'Critical' if score >= 9.0 else ('High' if score >= 7.0 else 'Medium')
            result.append({
                'menace': v.get('cveID', ''),
                'type': 'Vulnerabilité',
                'severite': severity,
                'acteurs': 'Connus (exploitée activement)',
                'cibles': v.get('product', '') + ' / ' + v.get('vendorProject', ''),
                'description': v.get('shortDescription', '')[:200],
                'iocs': 0,
                'premiere_observation': v.get('dateAdded', ''),
                'derniere_activite': v.get('dueDate', ''),
                'source': 'CISA KEV'
            })
        return result
    except Exception as e:
        logger.warning(f"[CISA KEV] Erreur fetch: {e}")
        return []


def _fetch_nvd_cvss_scores(cve_ids):
    """Lookup CVSS scores pour une liste de CVE IDs via NVD API.
    Rate limit: 5 req/30s — on limite a 5 lookups max.
    Retourne {cve_id: score}."""
    import time
    scores = {}
    for cve_id in cve_ids[:5]:
        try:
            url = f"https://services.nvd.nist.gov/rest/json/cves/2.0?cveId={cve_id}"
            resp = requests.get(url, timeout=10)
            if resp.status_code != 200:
                time.sleep(6)
                continue
            data = resp.json()
            vulns = data.get('vulnerabilities', [])
            if vulns:
                cve = vulns[0].get('cve', {})
                metrics = cve.get('metrics', {})
                for key in ('cvssMetricV31', 'cvssMetricV30', 'cvssMetricV2'):
                    if metrics.get(key):
                        score = metrics[key][0].get('cvssData', {}).get('baseScore', 0.0)
                        if score > 0:
                            scores[cve_id] = score
                        break
            time.sleep(6)
        except Exception:
            pass
    return scores


def _fetch_nvd_critical_cves(limit=10):
    """Récupère les CVE critiques récentes depuis NVD/NIST — gratuit, sans auth."""
    try:
        url = "https://services.nvd.nist.gov/rest/json/cves/2.0"
        params = {'resultsPerPage': limit, 'cvssV3Severity': 'CRITICAL'}
        resp = requests.get(url, params=params, timeout=8)
        resp.raise_for_status()
        data = resp.json()
        result = []
        for item in data.get('vulnerabilities', []):
            cve = item.get('cve', {})
            cve_id = cve.get('id', '')
            desc = next((d['value'] for d in cve.get('descriptions', []) if d.get('lang') == 'en'), '')
            metrics = cve.get('metrics', {})
            score = 0.0
            for key in ('cvssMetricV31', 'cvssMetricV30', 'cvssMetricV2'):
                if metrics.get(key):
                    score = metrics[key][0].get('cvssData', {}).get('baseScore', 0.0)
                    break
            result.append({
                'menace': cve_id,
                'type': 'Vulnerabilité',
                'severite': f'CVSS {score}',
                'acteurs': 'N/A',
                'cibles': 'Systèmes variés',
                'description': desc[:200],
                'iocs': 0,
                'premiere_observation': cve.get('published', '')[:10],
                'derniere_activite': cve.get('lastModified', '')[:10],
                'source': 'NVD/NIST'
            })
        return result
    except Exception as e:
        logger.warning(f"[NVD CVE] Erreur fetch: {e}")
        return []


def _fetch_ocha_hdx_conflicts():
    """Récupère les données de conflits via OCHA HDX — gratuit, sans auth."""
    try:
        url = "https://data.humdata.org/api/3/action/package_search"
        params = {'q': 'conflict violence armed 2025 2026', 'rows': 8,
                  'sort': 'metadata_modified desc', 'fq': 'tags_exact:conflict-violence'}
        resp = requests.get(url, params=params, timeout=8)
        resp.raise_for_status()
        data = resp.json()
        results = data.get('result', {}).get('results', [])
        events = []
        for pkg in results:
            events.append({
                'event_date': pkg.get('metadata_modified', '')[:10],
                'country': pkg.get('groups', [{}])[0].get('title', 'Global') if pkg.get('groups') else 'Global',
                'event_type': 'Conflict Data',
                'fatalities': 0,
                'notes': (pkg.get('title', '') + ' — ' + (pkg.get('notes', '') or '')[:100]).strip(),
                'source': 'OCHA HDX',
                'url': f"https://data.humdata.org/dataset/{pkg.get('name', '')}",
                'organization': pkg.get('organization', {}).get('title', '') if pkg.get('organization') else ''
            })
        return events
    except Exception as e:
        logger.warning(f"[OCHA Conflicts] Erreur fetch: {e}")
        return []


def _get_static_active_conflicts():
    """DESACTIVEE — retourne une liste vide.
    Les donnees statiques hardcodees violaient la regle fondamentale :
    jamais de fausses donnees, uniquement des sources reelles ou N/A.
    """
    return []


def _get_static_terrorism_incidents():
    """DESACTIVEE — retourne une liste vide. Donnees reelles ou N/A uniquement."""
    return []


def _get_static_political_tensions():
    """DESACTIVEE — retourne une liste vide. Donnees reelles ou N/A uniquement."""
    return []


# Créer le blueprint
security_bp = Blueprint(
    'security_governance',
    __name__,
    url_prefix='/security-governance',
    template_folder='../templates'
)


@security_bp.route('/')
def dashboard():
    """Page principale du dashboard Sécurité & Gouvernance"""
    return render_template('security_governance.html')


@security_bp.route('/circuit-breakers')
def circuit_breakers_dashboard():
    """Dashboard de monitoring des circuit breakers"""
    return render_template('circuit_breaker_dashboard.html')


@security_bp.route('/api/health')
def health():
    """Endpoint de santé du module"""
    return jsonify({
        'status': 'ok',
        'module': 'security_governance',
        'plugins': {
            'sanctions': 'loaded' if sanctions_plugin else 'error',
            'corruption': 'loaded' if corruption_plugin else 'error',
            'threats': 'loaded' if threat_plugin else 'error'
        },
        'connectors': {
            'ocha_hdx': 'loaded' if ocha_connector else 'error',
            'ucdp': 'loaded' if ucdp_connector else 'error',
            'acled': 'loaded' if (acled_archive_connector or acled_connector) else 'error',
            'acled_archive': 'not_loaded',  # Remplacé par UCDP
            'acled_api': 'loaded' if acled_connector else 'not_loaded',
            'global_incident': 'loaded' if _get_gdelt_structured() else 'not_loaded',
            'alienvault_otx': 'loaded' if alienvault_connector else 'not_loaded',
            'alienvault_otx_api_key': 'configured' if (alienvault_connector and alienvault_connector.api_key) else 'missing',
            'opensanctions': 'loaded' if opensanctions_connector else 'not_loaded',
            'opensanctions_api_key': 'configured' if (opensanctions_connector and opensanctions_connector.api_key) else 'missing',
            'ofac_direct': 'loaded' if ofac_connector else 'not_loaded',
            'eu_direct': 'loaded' if eu_sanctions_connector else 'not_loaded',
            'un_sanctions': 'loaded' if un_sanctions_connector else 'not_loaded',
            'dg_tresor': 'loaded' if dg_tresor_connector else 'not_loaded'
        },
        'timestamp': datetime.now().isoformat()
    })


@security_bp.route('/api/circuit-breakers')
def circuit_breakers():
    """Endpoint pour les statistiques des circuit breakers"""
    if circuit_breaker_manager:
        stats = circuit_breaker_manager.get_all_stats()
        return jsonify({
            'status': 'ok',
            'circuit_breakers': stats,
            'count': len(stats),
            'timestamp': datetime.now().isoformat()
        })
    else:
        return jsonify({
            'status': 'error',
            'message': 'Circuit breaker manager not available',
            'timestamp': datetime.now().isoformat()
        }), 500


# ============================================================================
# HELPERS REDIS — cache cross-workers pour les routes lentes (30 min - 24h)
# ============================================================================

from Flask.utils.redis_cache import redis_get as _sec_redis_get, redis_set as _sec_redis_set


@security_bp.route('/api/widget-data')
def get_widget_data():
    """Endpoint pour les données du widget dashboard principal — cache-only (Celery Beat cycle 20 min)"""
    try:
        # Cache Redis cross-workers (30 min) — Celery Beat refresh_widget_data (cycle 20 min)
        _cached = _sec_redis_get('sec:widget_data')
        if _cached:
            return jsonify(_cached)

        # Cache vide → warming, Celery pré-calcule dans les 20 prochaines minutes
        return jsonify({
            'success': True,
            'data': {
                'active_conflicts': 0,
                'corruption_index': 'N/A',
                'recent_sanctions': 0,
                'timestamp': datetime.now().isoformat()
            },
            'status': 'warming',
            'message': 'Données en cours de chargement (Celery Beat, cycle 20 min)...',
            'sources': 'cache_warming',
            'has_real_data': False
        })
    except Exception as e:
        logger.error(f"Erreur widget data: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500




# ============================================================================
# PLUGIN 1: SANCTIONS MONITOR - INTÉGRATION COMPLÈTE
# ============================================================================

def _contains_real_sanctions_data(data):
    """
    Vérifie si les données contiennent des sanctions réelles (sources attendues)
    Retourne True si au moins une entrée a une source contenant:
    OFAC, UE, EU, ONU, DG Trésor, Douanes Françaises
    """
    if not data:
        return False

    real_sources_keywords = ['OFAC', 'UE', 'EU', 'ONU', 'DG Trésor', 'Douanes Françaises']
    for entry in data:
        source = entry.get('source', '')
        if any(keyword in source for keyword in real_sources_keywords):
            return True
    return False


def _augment_with_missing_sources(plugin_data):
    """
    Augmente les données du plugin avec les connecteurs manquants (ONU, DG Trésor)
    Retourne les données fusionnées
    """
    augmented = list(plugin_data)  # copie

    # 1. Vérifier si ONU est présent
    has_onu = any('ONU' in entry.get('source', '') for entry in plugin_data)
    if un_sanctions_connector:  # Toujours ajouter si connecteur disponible
        try:
            logger.info("[SANCTIONS] Ajout données ONU manquantes")
            un_result = un_sanctions_connector.get_sanctions_list(limit=20)
            logger.info(f"[SANCTIONS] Résultat UN: success={un_result.get('success')}, sanctions count={len(un_result.get('sanctions', []))}")
            if un_result.get('success') and un_result.get('sanctions'):
                added = 0
                for sanction in un_result['sanctions']:
                    # Normaliser le format
                    augmented.append({
                        'pays_cible': sanction.get('pays', ''),
                        'type': sanction.get('type', 'individu'),
                        'sanction_type': sanction.get('programme', ''),
                        'secteurs_impactes': sanction.get('raison', ''),
                        'date_entree_vigueur': sanction.get('date_ajout', ''),
                        'statut': 'Actif',
                        'source': 'ONU',
                        'severite': sanction.get('severite', 'Élevée')
                    })
                    added += 1
                logger.info(f"[SANCTIONS] {added} sanctions ONU ajoutées")
        except Exception as e:
            logger.warning(f"[SANCTIONS] Erreur ajout ONU: {e}")

    # 2. Vérifier si DG Trésor est présent
    has_dg = any('DG Trésor' in entry.get('source', '') for entry in plugin_data)
    if dg_tresor_connector:  # Toujours ajouter si connecteur disponible
        try:
            logger.info("[SANCTIONS] Ajout données DG Trésor manquantes")
            dg_result = dg_tresor_connector.get_sanctions_list(limit=20)
            if dg_result.get('success') and dg_result.get('sanctions'):
                for sanction in dg_result['sanctions']:
                    augmented.append({
                        'pays_cible': sanction.get('pays', ''),
                        'type': sanction.get('type', 'individu'),
                        'sanction_type': sanction.get('programme', ''),
                        'secteurs_impactes': sanction.get('raison', ''),
                        'date_entree_vigueur': sanction.get('date_ajout', ''),
                        'statut': 'Actif',
                        'source': 'DG Trésor',
                        'severite': sanction.get('severite', 'Moyenne')
                    })
        except Exception as e:
            logger.warning(f"[SANCTIONS] Erreur ajout DG Trésor: {e}")

    return augmented


@security_bp.route('/api/sanctions')
def get_sanctions():
    """
    Récupère les données de sanctions internationales RÉELLES
    Sources: Connecteurs directs (OFAC/UE/ONU/DG Trésor/France) → Plugin newarchi → Fallback
    """
    # Cache Redis cross-workers (6h) — les listes de sanctions sont stables
    _cached = _sec_redis_get('sec:sanctions:summary')
    if _cached:
        return jsonify(_cached)
    result = get_consolidated_sanctions_data()
    if result.get('success'):
        _sec_redis_set('sec:sanctions:summary', result, 21600)
        return jsonify(result)
    else:
        # En cas d'erreur, retourner le résultat avec code 500
        return jsonify(result), 500


@security_bp.route('/api/sanctions/douanes-map')
def get_douanes_map():
    """Récupère l'iframe de la carte Douanes Françaises"""
    try:
        if sanctions_plugin:
            plugin_result = sanctions_plugin.run()
            carte_data = plugin_result.get('carte_douanes', None)

            if carte_data:
                return jsonify({
                    'success': True,
                    'carte': carte_data
                })

        return jsonify({
            'success': True,
            'carte': {
                'url': 'https://www.google.com/maps/d/embed?mid=198oYCCQQSKzPt7GmXaeWHvBgt-Q&ehbc=2E312F',
                'width': 640,
                'height': 480,
                'titre': 'Carte des sanctions internationales - Douanes Françaises'
            }
        })

    except Exception as e:
        logger.error(f"Erreur carte Douanes: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/sanctions/ofac')
def get_ofac_data():
    """Récupère spécifiquement les données OFAC SDN — connecteur direct"""
    try:
        if ofac_connector:
            limit = request.args.get('limit', 100, type=int)
            program = request.args.get('program', None)
            result = ofac_connector.get_sdn_list(limit=limit, program_filter=program)
            data = result.get('entries', result.get('data', []))
            return jsonify({
                'success': result.get('success', True),
                'timestamp': datetime.now().isoformat(),
                'source': 'OFAC SDN',
                'data': data,
                'count': len(data)
            })

        return jsonify({'success': False, 'error': 'Connecteur OFAC non disponible'}), 503

    except Exception as e:
        logger.error(f"Erreur OFAC: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


def _normalize_sanction_entry(entry, source_name):
    """Normalise une entrée de sanction au format attendu par le JS"""
    return {
        'pays_cible': entry.get('pays', entry.get('country', entry.get('countries', 'Non spécifié'))),
        'source': source_name,
        # Sévérité publiée par la source, sinon absente (avant : « Élevée » par défaut pour toute entrée, règle 5)
        'severite': entry.get('severite', entry.get('severity')),
        'sanction_type': entry.get('programme', entry.get('program', entry.get('sanction_type', 'Sanctions'))),
        'nom': entry.get('nom', entry.get('name', '')),
        'type': entry.get('type', 'entite'),
        'date_entree_vigueur': entry.get('date_ajout', entry.get('listed_date', entry.get('date', ''))),
        'secteurs_impactes': entry.get('raison', entry.get('remarks', '')),
        'statut': 'Actif'
    }


def _fetch_connector_data(connector, method_name, source_name, limit=50):
    """Appelle un connecteur et normalise les données"""
    try:
        if connector is None:
            return {'source': source_name, 'status': 'not_loaded', 'data': [], 'count': 0}

        method = getattr(connector, method_name)
        result = method(limit=limit)

        if not result.get('success', False):
            return {'source': source_name, 'status': 'error', 'data': [], 'count': 0,
                    'error': result.get('error', 'Unknown')}

        # Récupérer les entrées selon le format du connecteur
        entries = result.get('sanctions', result.get('sdn_entries', []))
        normalized = [_normalize_sanction_entry(e, source_name) for e in entries]

        return {
            'source': source_name,
            'status': 'success',
            'data': normalized,
            'count': len(normalized),
            'total_available': result.get('total_available', len(normalized))
        }
    except Exception as e:
        logger.warning(f"[SANCTIONS] Erreur connecteur {source_name}: {e}")
        return {'source': source_name, 'status': 'error', 'data': [], 'count': 0, 'error': str(e)}


def _fetch_opensanctions_sanctions_data(limit=50):
    """OpenSanctions dans l'agrégation : cibles les plus récemment apparues de l'instantané public quotidien
    (lot 8 de l'audit fonctionnel, 20/12/2026). Avant : sans clé d'API, une liste de pays écrite dans le code, chaque
    régime transformé en « entrée » de sévérité « Élevée » ; le lot 7 l'avait déclarée non disponible."""
    try:
        from Flask.security_governance import opensanctions_public as osp
        snap = osp.load_snapshot()
        if snap is None:
            return {'source': 'OpenSanctions', 'status': 'unavailable', 'data': [], 'count': 0, 'error': osp.ABSENT}
        normalized = [_normalize_sanction_entry(e, 'OpenSanctions') for e in osp.aggregate_entries(snap, limit)]
        return {
            'source': 'OpenSanctions',
            'status': 'success',
            'data': normalized,
            'count': len(normalized),
            'total_available': snap.get('target_count'),
            'version': snap.get('version'),
            'updated_at': snap.get('updated_at'),
        }
    except Exception as e:
        logger.warning(f"[SANCTIONS] Erreur OpenSanctions: {e}")
        return {'source': 'OpenSanctions', 'status': 'error', 'data': [], 'count': 0, 'error': str(e)}


# OpenSanctions consolide les listes déjà lues directement (OFAC, UE, ONU, France) et bien d'autres : ses entrées ne
# s'ajoutent au résumé qu'en repli, quand moins de trois sources directes répondent, pour ne pas compter deux fois les
# mêmes désignations. Hors repli, son statut est publié (« réserve ») avec la version de l'instantané.
OPENSANCTIONS_STANDBY = ("réserve : consolide les listes lues directement (OFAC, UE, ONU, France) ; ses entrées entrent "
                         "dans le résumé quand moins de trois sources directes répondent")


SANCTIONS_FETCH_TIMEOUT_S = 30


def _parallel_with_deadline(calls, timeout):
    """Appels en parallèle avec un délai commun : ({nom: résultat ou exception}, [noms en retard]). Aucune erreur de
    délai n'est levée, et le fil en retard n'est pas attendu (l'exécuteur est fermé sans attente). Audit en ligne du
    21/12/2026 (S5)."""
    executor = concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(calls)))
    futures = {executor.submit(fn): name for name, fn in calls}
    done, not_done = concurrent.futures.wait(futures, timeout=timeout)
    out = {}
    for f in done:
        try:
            out[futures[f]] = f.result()
        except Exception as e:                      # erreur d'une source : rendue, pas levée
            out[futures[f]] = e
    executor.shutdown(wait=False, cancel_futures=True)
    return out, [futures[f] for f in not_done]


def _aggregate_direct_connectors(limit=50):
    """Agrège les données des 5 connecteurs directs en parallèle.
    Note: french_sanctions_connector retiré car il dupliquait DG Trésor + UE.
    DG Trésor fournit les sanctions propres françaises, EU les sanctions européennes.
    OpenSanctions ajouté comme 5e source (12 datasets de sanctions)."""
    connectors = [
        (ofac_connector, 'get_sdn_list', 'OFAC'),
        (eu_sanctions_connector, 'get_sanctions_list', 'UE'),
        (un_sanctions_connector, 'get_sanctions_list', 'ONU'),
        (dg_tresor_connector, 'get_sanctions_list', 'France'),
    ]

    # Exécution parallèle, avec un délai : une liste en retard est déclarée en retard, les autres gardent leurs
    # résultats (audit en ligne du 21/12/2026, S5 : `as_completed(timeout=30)` levait l'erreur de délai hors du try,
    # toute la consolidation échouait, la route répondait 500 et la tâche planifiée ne rafraîchissait plus la clé)
    done, late = _parallel_with_deadline(
        [(name, (lambda c=conn, m=method, n=name: _fetch_connector_data(c, m, n, limit)))
         for conn, method, name in connectors],
        timeout=SANCTIONS_FETCH_TIMEOUT_S)
    results = []
    for _conn, _method, name in connectors:
        if name in late:
            logger.warning(f"[SANCTIONS] {name} : délai de {SANCTIONS_FETCH_TIMEOUT_S} s dépassé")
            results.append({'source': name, 'status': 'timeout', 'data': [], 'count': 0,
                            'error': f'délai de {SANCTIONS_FETCH_TIMEOUT_S} s dépassé'})
            continue
        r = done.get(name)
        if isinstance(r, dict):
            results.append(r)
        else:
            logger.warning(f"[SANCTIONS] {name} : {r}")
            results.append({'source': name, 'status': 'error', 'data': [], 'count': 0, 'error': str(r)[:200]})
    from Flask.security_governance import opensanctions_public as osp
    try:
        _os_snap = osp.load_snapshot()
    except Exception as e:
        logger.warning(f"[SANCTIONS] instantané OpenSanctions illisible: {e}")
        _os_snap = None
    if _os_snap is None:
        results.append({'source': 'OpenSanctions', 'status': 'unavailable', 'data': [], 'count': 0,
                        'error': osp.ABSENT})
    else:
        results.append({'source': 'OpenSanctions', 'status': 'standby', 'data': [], 'count': 0,
                        'total_available': _os_snap.get('target_count'), 'error': None,
                        'note': f"{OPENSANCTIONS_STANDBY} (version {_os_snap.get('version')})"})

    # Combiner toutes les données
    all_data = []
    sources_status = []
    for r in results:
        all_data.extend(r['data'])
        sources_status.append({
            'source': r['source'],
            'status': r['status'],
            'count': r['count'],
            'total_available': r.get('total_available', r['count']),
            'error': r.get('error'),
            **({'note': r['note']} if r.get('note') else {}),
        })

    if not all_data:
        return None

    return {
        'data': all_data,
        'sources_status': sources_status,
        'total': len(all_data)
    }


def get_consolidated_sanctions_data():
    """
    Récupère les données de sanctions consolidées (plugin → connecteurs directs → fallback)
    Retourne un dictionnaire avec les mêmes champs que la route /api/sanctions
    """
    try:
        # 1. Essayer d'abord les connecteurs directs (données les plus fraîches)
        logger.info("[SANCTIONS] Priorité aux connecteurs directs")
        aggregated = _aggregate_direct_connectors(limit=50)
        if aggregated:
            sources_active = [s for s in aggregated['sources_status'] if s['status'] == 'success']
            logger.info(f"[SANCTIONS] Connecteurs directs: {len(aggregated['data'])} entrées, {len(sources_active)} sources actives")

            # Si < 3 sources actives, ajouter OpenSanctions comme source complémentaire
            if len(sources_active) < 3:
                opensanctions_result = _fetch_opensanctions_sanctions_data(limit=50)
                if opensanctions_result['status'] == 'success':
                    aggregated['data'].extend(opensanctions_result['data'])
                    sources_active.append({'source': 'OpenSanctions', 'status': 'success'})
                    aggregated['sources_status'] = [st for st in aggregated['sources_status']
                                                    if st.get('source') != 'OpenSanctions']
                    aggregated['sources_status'].append({k: v for k, v in opensanctions_result.items() if k != 'data'})
                    logger.info(f"[SANCTIONS] OpenSanctions ajouté en fallback: {opensanctions_result['count']} entrées supplémentaires")

            return {
                'success': True,
                'timestamp': datetime.now().isoformat(),
                'data': aggregated['data'],
                'sources': [s['source'] for s in sources_active],
                'sources_status': aggregated['sources_status'],
                'plugin_status': 'direct_connectors'
            }

        # 2. Fallback: plugin newarchi (données consolidées)
        if sanctions_plugin:
            logger.info(f"[SANCTIONS] Aucune donnée directe, essai plugin: id={id(sanctions_plugin)}")
            plugin_result = sanctions_plugin.run()
            logger.info(f"[SANCTIONS] Résultat plugin: status={plugin_result.get('status')}, data_len={len(plugin_result.get('data', []))}")
            if plugin_result.get('status') == 'success' and len(plugin_result.get('data', [])) > 0:
                # Vérifier si les données sont réelles (pas seulement fallback statique)
                if _contains_real_sanctions_data(plugin_result['data']):
                    logger.info("[SANCTIONS] Plugin a retourné des données réelles")
                    # Augmenter avec les sources manquantes (ONU, DG Trésor)
                    augmented_data = _augment_with_missing_sources(plugin_result['data'])
                    logger.info(f"[SANCTIONS] Données augmentées: {len(augmented_data)} total (avant: {len(plugin_result['data'])})")
                    return {
                        'success': True,
                        'timestamp': plugin_result.get('timestamp', datetime.now().isoformat()),
                        'data': augmented_data,
                        'metrics': plugin_result.get('metrics', {}),
                        'carte_douanes': plugin_result.get('carte_douanes', None),
                        'sources': ['Douanes Françaises', 'OFAC SDN', 'UE Sanctions', 'ONU', 'DG Trésor'],
                        'plugin_status': 'active'
                    }
                else:
                    logger.warning("[SANCTIONS] Plugin a retourné des données fallback")

        # Aucune source disponible — N/A
        logger.warning("[SANCTIONS] Aucune source disponible — retour N/A")
        return {
            'success': True,
            'timestamp': datetime.now().isoformat(),
            'data': [],
            'status': 'unavailable',
            'message': 'Aucune source de sanctions disponible'
        }

    except Exception as e:
        logger.error(f"Erreur recuperation sanctions: {e}")
        return {
            'success': False,
            'error': str(e),
            'data': []
        }


@security_bp.route('/api/sanctions/un')
def get_un_sanctions():
    """Récupère les sanctions ONU — Conseil de Sécurité"""
    try:
        if not un_sanctions_connector:
            return jsonify({'success': False, 'error': 'Connecteur ONU non disponible'}), 503

        limit = request.args.get('limit', 100, type=int)
        country = request.args.get('country', None)
        result = un_sanctions_connector.get_sanctions_list(limit=limit, country_filter=country)
        return jsonify(result)
    except Exception as e:
        logger.error(f"Erreur sanctions ONU: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/sanctions/eu-direct')
def get_eu_sanctions_direct():
    """Récupère les sanctions UE — Financial Sanctions Database"""
    try:
        if not eu_sanctions_connector:
            return jsonify({'success': False, 'error': 'Connecteur EU non disponible'}), 503

        limit = request.args.get('limit', 100, type=int)
        country = request.args.get('country', None)
        result = eu_sanctions_connector.get_sanctions_list(limit=limit, country_filter=country)
        return jsonify(result)
    except Exception as e:
        logger.error(f"Erreur sanctions EU: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/sanctions/dg-tresor')
def get_dg_tresor_sanctions():
    """Récupère les gels d'avoirs — DG Trésor France"""
    try:
        if not dg_tresor_connector:
            return jsonify({'success': False, 'error': 'Connecteur DG Trésor non disponible'}), 503

        limit = request.args.get('limit', 100, type=int)
        country = request.args.get('country', None)
        result = dg_tresor_connector.get_sanctions_list(limit=limit, country_filter=country)
        return jsonify(result)
    except Exception as e:
        logger.error(f"Erreur DG Trésor: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/sanctions/ofac-direct')
def get_ofac_sanctions_direct():
    """Récupère les sanctions OFAC SDN — connecteur direct"""
    try:
        if not ofac_connector:
            return jsonify({'success': False, 'error': 'Connecteur OFAC non disponible'}), 503

        limit = request.args.get('limit', 100, type=int)
        program = request.args.get('program', None)
        result = ofac_connector.get_sdn_list(limit=limit, program_filter=program)
        return jsonify(result)
    except Exception as e:
        logger.error(f"Erreur OFAC direct: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/sanctions/consolidated')
def get_consolidated_sanctions():
    """Agrège les 4 sources de sanctions en parallèle avec statistiques"""
    try:
        limit = request.args.get('limit', 50, type=int)
        aggregated = _aggregate_direct_connectors(limit=limit)

        if not aggregated:
            return jsonify({
                'success': False,
                'error': 'Aucun connecteur disponible',
                'data': [],
                'status': 'unavailable'
            }), 503

        # Statistiques par pays
        country_counts = {}
        for entry in aggregated['data']:
            country = entry.get('pays_cible', 'Inconnu')
            country_counts[country] = country_counts.get(country, 0) + 1

        top_countries = sorted(country_counts.items(), key=lambda x: x[1], reverse=True)[:15]

        # Entrées récentes (triées par date)
        recent = sorted(
            [e for e in aggregated['data'] if e.get('date_entree_vigueur')],
            key=lambda x: x.get('date_entree_vigueur', ''),
            reverse=True
        )[:20]

        return jsonify({
            'success': True,
            'timestamp': datetime.now().isoformat(),
            'data': aggregated['data'],
            'total': aggregated['total'],
            'sources_status': aggregated['sources_status'],
            'statistics': {
                'top_countries': [{'country': c, 'count': n} for c, n in top_countries],
                'by_source': {s['source']: s['count'] for s in aggregated['sources_status']},
                'total_entries': aggregated['total']
            },
            'recent_entries': recent
        })
    except Exception as e:
        logger.error(f"Erreur consolidated sanctions: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/sanctions/search')
def search_sanctions():
    """Recherche multi-sources dans les sanctions"""
    try:
        query = request.args.get('q', '').strip()
        if not query or len(query) < 2:
            return jsonify({'success': False, 'error': 'Paramètre q requis (min 2 caractères)'}), 400

        limit = request.args.get('limit', 50, type=int)
        results = []
        sources_queried = []

        def _search_connector(connector, method_name, source_name):
            try:
                if connector is None:
                    return []
                method = getattr(connector, method_name)
                result = method(query, limit=limit)
                entries = result.get('sanctions', result.get('sdn_entries', []))
                return [_normalize_sanction_entry(e, source_name) for e in entries]
            except Exception as e:
                logger.warning(f"[SEARCH] Erreur {source_name}: {e}")
                return []

        search_tasks = [
            (un_sanctions_connector, 'search_entities', 'ONU'),
            (dg_tresor_connector, 'search_entities', 'DG Trésor'),
        ]

        # EU et OFAC n'ont pas de search_entities, on filtre manuellement. Délai de 10 s : une source en retard est
        # laissée de côté, les autres gardent leurs résultats (S5 : même défaut que la consolidation)
        done, _late = _parallel_with_deadline(
            [(name, (lambda c=conn, m=method, n=name: _search_connector(c, m, n)))
             for conn, method, name in search_tasks], timeout=10)
        for _conn, _method, name in search_tasks:
            if isinstance(done.get(name), list):
                results.extend(done[name])
                sources_queried.append(name)

        # Recherche dans EU et OFAC par filtrage sur les données
        query_lower = query.lower()
        if eu_sanctions_connector:
            try:
                eu_result = eu_sanctions_connector.get_sanctions_list(limit=200)
                if eu_result.get('success'):
                    eu_entries = eu_result.get('sanctions', [])
                    matches = [e for e in eu_entries
                               if query_lower in e.get('nom', '').lower()
                               or query_lower in e.get('pays', '').lower()]
                    results.extend([_normalize_sanction_entry(e, 'UE') for e in matches[:limit]])
                    sources_queried.append('UE')
            except Exception as e:
                logger.warning(f"[SEARCH] Erreur EU: {e}")

        if ofac_connector:
            try:
                ofac_result = ofac_connector.get_sdn_list(limit=200)
                if ofac_result.get('success'):
                    ofac_entries = ofac_result.get('sdn_entries', [])
                    matches = [e for e in ofac_entries
                               if query_lower in e.get('nom', e.get('name', '')).lower()
                               or query_lower in e.get('pays', e.get('country', '')).lower()
                               or query_lower in e.get('program', '').lower()]
                    results.extend([_normalize_sanction_entry(e, 'OFAC') for e in matches[:limit]])
                    sources_queried.append('OFAC')
            except Exception as e:
                logger.warning(f"[SEARCH] Erreur OFAC: {e}")

        return jsonify({
            'success': True,
            'timestamp': datetime.now().isoformat(),
            'query': query,
            'results': results[:limit],
            'count': len(results[:limit]),
            'sources_queried': sources_queried
        })
    except Exception as e:
        logger.error(f"Erreur recherche sanctions: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


def get_sanctions_fallback():
    """DESACTIVEE — retourne une liste vide. Donnees reelles OFAC/UE/ONU ou N/A."""
    return []


# ============================================================================
# PLUGIN 2: CORRUPTION MONITORING - INTÉGRATION COMPLÈTE
# ============================================================================

@security_bp.route('/api/corruption')
def get_corruption():
    """
    Récupère les indices de corruption via plugin newarchi → CPI direct → World Bank → fallback
    Sources: Transparency International CPI, FATF, World Bank
    """
    try:
        # Cache Redis cross-workers (24h) — données CPI annuelles, très stables
        _cached = _sec_redis_get('sec:corruption:summary')
        if _cached:
            return jsonify(_cached)

        # 1. Plugin newarchi (priorité)
        if corruption_plugin:
            try:
                plugin_result = corruption_plugin.run()
                logger.info(f"[CORRUPTION] Plugin result: status={plugin_result.get('status')}, data_count={len(plugin_result.get('data', []))}")
                if plugin_result.get('status') == 'success' and len(plugin_result.get('data', [])) > 2:
                    _res = {
                        'success': True,
                        'timestamp': plugin_result['timestamp'],
                        'data': plugin_result['data'],
                        'metrics': plugin_result['metrics'],
                        'sources': ['Transparency International', 'FATF', 'World Bank'],
                        'plugin_status': 'active'
                    }
                    _sec_redis_set('sec:corruption:summary', _res, 86400)
                    return jsonify(_res)
            except Exception as plugin_err:
                logger.warning(f"[CORRUPTION] Plugin error: {plugin_err}")

        # Lignes normalisées comme la tâche planifiée (corruption_rows) : score absent → ligne absente, classement et
        # tendance publiés par la source ou absents, étiquette de la source réelle (audit en ligne du 21/12/2026, S4)
        from Flask.security_governance import corruption_rows as _cr

        # 2. Connecteur CPI direct (Transparency International)
        if cpi_connector:
            try:
                cpi_result = cpi_connector.get_cpi_data()
                rows = _cr.cpi_rows(cpi_result.get('data')) if cpi_result.get('success') else []
                if rows:
                    logger.info(f"[CORRUPTION] CPI direct: {len(rows)} pays")
                    _res = _cr.summary(rows, ['Transparency International CPI'], 'cpi_direct',
                                       datetime.now().isoformat())
                    _sec_redis_set('sec:corruption:summary', _res, 86400)
                    return jsonify(_res)
            except Exception as cpi_err:
                logger.warning(f"[CORRUPTION] CPI direct error: {cpi_err}")

        # 3. Banque mondiale, WGI (CC.EST) : même lecture que la tâche planifiée
        if worldbank_corruption_connector:
            try:
                wb_result = worldbank_corruption_connector.get_latest_data(limit=200)
                rows = _cr.wgi_rows(wb_result.get('corruption_data')) if wb_result.get('success') else []
                if len(rows) > 2:
                    logger.info(f"[CORRUPTION] World Bank WGI: {len(rows)} pays")
                    _res = _cr.summary(rows, ['World Bank WGI (CC.EST)'], 'worldbank_wgi',
                                       datetime.now().isoformat())
                    _sec_redis_set('sec:corruption:summary', _res, 86400)
                    return jsonify(_res)
            except Exception as wb_err:
                logger.warning(f"[CORRUPTION] World Bank error: {wb_err}")

        # Aucune source disponible — N/A
        logger.warning("[CORRUPTION] Aucune source disponible — retour N/A")
        _res = {
            'success': False,               # échec déclaré, pas un succès vide (règle 4)
            'timestamp': datetime.now().isoformat(),
            'data': [],
            'metrics': {'pays_surveilles': 0, 'score_moyen_corruption': None},
            'sources': [],
            'status': 'unavailable',
            'message': 'Aucune source de corruption disponible (CPI, World Bank, plugin)'
        }
        _sec_redis_set('sec:corruption:summary', _res, 1800)  # TTL court pour re-essai rapide
        return jsonify(_res)

    except Exception as e:
        logger.error(f"Erreur recuperation corruption: {e}")
        return jsonify({
            'success': False,
            'error': str(e),
            'data': []
        }), 500


@security_bp.route('/api/corruption/cpi')
def get_cpi_indices():
    """Récupère uniquement les indices CPI (Corruption Perception Index)"""
    try:
        if corruption_plugin:
            plugin_result = corruption_plugin.run({'corruption_type': 'indices'})

            # Filtrer uniquement les indices CPI
            cpi_data = [
                d for d in plugin_result.get('data', [])
                if d.get('type_corruption') == 'Indice Perception'
            ]

            return jsonify({
                'success': True,
                'timestamp': datetime.now().isoformat(),
                'source': 'Transparency International',
                'data': cpi_data,
                'count': len(cpi_data)
            })

        return jsonify({'success': False, 'error': 'Plugin non disponible'}), 503

    except Exception as e:
        logger.error(f"Erreur CPI: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/corruption/cases')
def get_major_cases():
    """Récupère les affaires de corruption majeures"""
    try:
        if corruption_plugin:
            plugin_result = corruption_plugin.run({'corruption_type': 'cases'})

            # Filtrer uniquement les affaires majeures
            cases_data = [
                d for d in plugin_result.get('data', [])
                if d.get('type_corruption') == 'Affaire Majeure'
            ]

            return jsonify({
                'success': True,
                'timestamp': datetime.now().isoformat(),
                'data': cases_data,
                'count': len(cases_data),
                'note': 'Affaires majeures: 1MDB Malaisie, State Capture Afrique du Sud, etc.'
            })

        return jsonify({'success': False, 'error': 'Plugin non disponible'}), 503

    except Exception as e:
        logger.error(f"Erreur cases: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/corruption/laundering')
def get_money_laundering():
    """Récupère les données de blanchiment d'argent"""
    try:
        if corruption_plugin:
            plugin_result = corruption_plugin.run({'corruption_type': 'laundering'})

            # Filtrer uniquement le blanchiment
            laundering_data = [
                d for d in plugin_result.get('data', [])
                if d.get('type_corruption') == 'Blanchiment Argent'
            ]

            return jsonify({
                'success': True,
                'timestamp': datetime.now().isoformat(),
                'source': 'FATF',
                'data': laundering_data,
                'count': len(laundering_data),
                'note': 'Panama Papers, listes FATF, surveillance accrue'
            })

        return jsonify({'success': False, 'error': 'Plugin non disponible'}), 503

    except Exception as e:
        logger.error(f"Erreur laundering: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


def get_corruption_fallback():
    """DESACTIVEE — retourne une liste vide. Donnees reelles CPI/World Bank ou N/A."""
    return []


# ============================================================================
# PLUGIN 3: THREAT INTELLIGENCE - INTÉGRATION COMPLÈTE
# ============================================================================

@security_bp.route('/api/threats')
def get_threats():
    """
    Récupère les menaces cyber — lit le cache Redis (Celery Beat, cycle 4h).
    Jamais d'appel HTTP live depuis cette route.
    """
    try:
        _cached = _sec_redis_get('sec:threats:cve')
        if _cached:
            return jsonify(_cached)
        # Cache vide → en cours de précalcul Celery
        return jsonify({
            'success': True,
            'data': [],
            'status': 'warming',
            'message': 'Données menaces en cours de chargement (Celery Beat, cycle 4h)...',
            'timestamp': datetime.now().isoformat()
        })
    except Exception as e:
        logger.error(f"Erreur récupération menaces: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/threats/apt')
def get_apt_threats():
    """Récupère uniquement les menaces APT (Advanced Persistent Threats)"""
    try:
        # Cache Redis cross-workers (6h) — listes APT stables
        _cached = _sec_redis_get('sec:threats:apt')
        if _cached:
            return jsonify(_cached)

        if threat_plugin:
            plugin_result = threat_plugin.run({'threat_type': 'apt'})

            # Filtrer uniquement les APT depuis le plugin
            plugin_apt = [
                d for d in plugin_result.get('data', [])
                if d.get('type') == 'APT'
            ]

            # Si le plugin renvoie des APTs pertinents (au moins 5), les utiliser seuls
            if len(plugin_apt) >= 5:
                _res = {
                    'success': True,
                    'timestamp': datetime.now().isoformat(),
                    'data': plugin_apt,
                    'count': len(plugin_apt),
                    'source': 'AlienVault OTX',
                    'note': 'APT28 Fancy Bear, APT29 Cozy Bear, Lazarus Group, etc.'
                }
                _sec_redis_set('sec:threats:apt', _res, 21600)
                return jsonify(_res)

        # PAS de fallback statique — donnees reelles ou N/A
        return jsonify({
            'success': True,
            'data': [],
            'count': 0,
            'status': 'warming',
            'message': 'Donnees APT en cours de chargement (Celery Beat, cycle 4h)...',
            'timestamp': datetime.now().isoformat()
        })

    except Exception as e:
        logger.error(f"Erreur APT: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/threats/cve')
def get_cve_vulnerabilities():
    """Récupère les CVE — lit le cache Redis (Celery Beat refresh_cve_threats, cycle 4h).
    Jamais d'appel HTTP live depuis cette route."""
    try:
        _cached = _sec_redis_get('sec:threats:cve')
        if _cached:
            return jsonify(_cached)
        return jsonify({
            'success': True,
            'data': [],
            'count': 0,
            'status': 'warming',
            'message': 'Données CVE en cours de chargement (Celery Beat, cycle 4h)...',
            'timestamp': datetime.now().isoformat()
        })
    except Exception as e:
        logger.error(f"Erreur CVE: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/threats/iocs')
def get_iocs():
    """Récupère les IOCs — extrait depuis les caches Redis APT+CVE (Celery Beat).
    Jamais d'appel plugin live depuis cette route."""
    try:
        iocs_summary = []
        all_threats = []
        _cached_apt = _sec_redis_get('sec:threats:apt')
        _cached_cve = _sec_redis_get('sec:threats:cve')
        if _cached_apt:
            all_threats.extend(_cached_apt.get('data', []))
        if _cached_cve:
            all_threats.extend(_cached_cve.get('data', []))
        for threat in all_threats:
            # None : la source ne publie pas d'indicateurs (les groupes ATT&CK n'en portent pas ; lot 8, 20/12/2026 :
            # le nombre de techniques MITRE était publié comme nombre d'IOC)
            ioc_count = threat.get('iocs')
            if isinstance(ioc_count, (int, float)) and ioc_count > 0:
                iocs_summary.append({
                    'menace': threat.get('menace'),
                    'iocs_count': ioc_count,
                    'severite': threat.get('severite'),
                    'type': threat.get('type'),
                    'source': threat.get('source', 'MITRE'),
                })
        return jsonify({
            'success': True,
            'timestamp': datetime.now().isoformat(),
            'data': iocs_summary,
            'total_iocs': sum(d['iocs_count'] for d in iocs_summary),
            'status': 'cache' if all_threats else 'warming',
            'note': "Nombre d'indicateurs publiés par chaque source (vulnérabilités) ; les groupes APT n'en portent pas"
        })
    except Exception as e:
        logger.error(f"Erreur IOCs: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/threats/cyber-rss')
def get_cyber_rss_threats():
    """Retourne l'intelligence cyber extraite des flux RSS (cache Redis uniquement).
    Calculé 1x/jour à 3h30 UTC par la tâche Celery scan_cyber_rss."""
    try:
        _cached = _sec_redis_get('sec:cyber:rss')
        if _cached:
            return jsonify(_cached)
        # Cache vide → retourner état "pas encore calculé"
        return jsonify({
            'success': False,
            'error': 'Scan RSS cyber non encore exécuté (prévu 3h30 UTC quotidien)',
            'articles_found': 0,
            'articles': [],
            'cves_extracted': {},
            'apts_extracted': {},
            'keywords_freq': {},
        })
    except Exception as e:
        logger.error(f"[CYBER-RSS] Erreur: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/threats/abuse-ch')
def get_abuse_ch_overview():
    """Vue consolidee abuse.ch — MalwareBazaar + ThreatFox + URLhaus.
    Cache Redis (Celery Beat, cycle 24h)."""
    try:
        _cached = _sec_redis_get('sec:abuse_ch:overview')
        if _cached:
            return jsonify(_cached)
        return jsonify({
            'success': True,
            'data': [],
            'status': 'warming',
            'message': 'Donnees abuse.ch en cours de chargement (Celery Beat, cycle 24h)...',
            'timestamp': datetime.now().isoformat()
        })
    except Exception as e:
        logger.error(f"[ABUSE.CH] Erreur: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/threats/icc')
def get_icc_overview():
    """Vue ICC/CPI — situations, mandats, fugitifs.
    Cache Redis (Celery Beat, cycle hebdomadaire)."""
    try:
        _cached = _sec_redis_get('sec:icc:overview')
        if _cached:
            return jsonify(_cached)
        return jsonify({
            'success': True,
            'data': [],
            'status': 'warming',
            'message': 'Donnees ICC en cours de chargement (Celery Beat, cycle hebdomadaire)...',
            'timestamp': datetime.now().isoformat()
        })
    except Exception as e:
        logger.error(f"[ICC] Erreur: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/threats/gdacs')
def get_gdacs_overview():
    """Catastrophes naturelles GDACS — seismes, inondations, cyclones, feux.
    Cache Redis (Celery Beat, cycle horaire)."""
    try:
        _cached = _sec_redis_get('sec:gdacs:overview')
        if _cached:
            return jsonify(_cached)
        return jsonify({
            'success': True,
            'data': [],
            'status': 'warming',
            'message': 'Donnees GDACS en cours de chargement (Celery Beat, cycle horaire)...',
            'timestamp': datetime.now().isoformat()
        })
    except Exception as e:
        logger.error(f"[GDACS] Erreur: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/asn/lookup')
def asn_lookup():
    """Recherche ASN/IP/domaine via ip-api.com (gratuit, 45 req/min, pas d'auth)."""
    query = request.args.get('q', '').strip()
    if not query:
        return jsonify({'success': False, 'error': 'Paramètre q requis (IP, domaine ou ASN)'}), 400
    # Sanitize: only allow alphanum, dots, colons (IPv6), hyphens, slashes
    import re
    if not re.match(r'^[a-zA-Z0-9.:_/\-]+$', query):
        return jsonify({'success': False, 'error': 'Caractères non autorisés'}), 400
    try:
        import urllib.request
        import json as _json
        # ip-api.com: free, no key, returns ASN + geo + ISP
        url = f'http://ip-api.com/json/{query}?fields=status,message,query,country,countryCode,region,regionName,city,zip,lat,lon,timezone,isp,org,as,asname,reverse,mobile,proxy,hosting'
        req = urllib.request.Request(url, headers={'User-Agent': 'GEOPOL/1.0'})
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = _json.loads(resp.read())
        if data.get('status') == 'fail':
            return jsonify({'success': False, 'error': data.get('message', 'Requête échouée'), 'query': query})
        # Parse AS number
        as_field = data.get('as', '')
        as_number = as_field.split()[0] if as_field else ''
        result = {
            'success': True,
            'query': data.get('query', query),
            'ip': data.get('query', ''),
            'reverse': data.get('reverse', ''),
            'country': data.get('country', ''),
            'country_code': data.get('countryCode', ''),
            'region': data.get('regionName', ''),
            'city': data.get('city', ''),
            'lat': data.get('lat'),
            'lon': data.get('lon'),
            'timezone': data.get('timezone', ''),
            'isp': data.get('isp', ''),
            'org': data.get('org', ''),
            'as_number': as_number,
            'as_name': data.get('asname', ''),
            'as_full': as_field,
            'is_proxy': data.get('proxy', False),
            'is_hosting': data.get('hosting', False),
            'is_mobile': data.get('mobile', False),
        }
        return jsonify(result)
    except Exception as e:
        logger.error(f"[ASN-LOOKUP] Erreur: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


# ============================================================================
# GOOGLE TRENDS — Recherches tendances par pays
# ============================================================================

# Mapping pays (5 langues) → geo code pytrends
_TRENDS_GEO_MAP = {
    # FR
    'france': ('france', 'FR'), 'états-unis': ('united_states', 'US'), 'etats-unis': ('united_states', 'US'),
    'royaume-uni': ('united_kingdom', 'GB'), 'allemagne': ('germany', 'DE'), 'espagne': ('spain', 'ES'),
    'italie': ('italy', 'IT'), 'russie': ('russia', 'RU'), 'chine': ('china', 'CN'),
    'japon': ('japan', 'JP'), 'brésil': ('brazil', 'BR'), 'bresil': ('brazil', 'BR'),
    'inde': ('india', 'IN'), 'turquie': ('turkey', 'TR'), 'ukraine': ('ukraine', 'UA'),
    'pologne': ('poland', 'PL'), 'canada': ('canada', 'CA'), 'australie': ('australia', 'AU'),
    'mexique': ('mexico', 'MX'), 'argentine': ('argentina', 'AR'), 'colombie': ('colombia', 'CO'),
    'corée du sud': ('south_korea', 'KR'), 'coree du sud': ('south_korea', 'KR'),
    'iran': ('iran', 'IR'), 'israël': ('israel', 'IL'), 'israel': ('israel', 'IL'),
    'egypte': ('egypt', 'EG'), 'égypte': ('egypt', 'EG'), 'arabie saoudite': ('saudi_arabia', 'SA'),
    'afrique du sud': ('south_africa', 'ZA'), 'nigeria': ('nigeria', 'NG'),
    'taiwan': ('taiwan', 'TW'), 'taïwan': ('taiwan', 'TW'),
    'pays-bas': ('netherlands', 'NL'), 'belgique': ('belgium', 'BE'), 'suisse': ('switzerland', 'CH'),
    'portugal': ('portugal', 'PT'), 'grèce': ('greece', 'GR'), 'grece': ('greece', 'GR'),
    'suède': ('sweden', 'SE'), 'suede': ('sweden', 'SE'), 'norvège': ('norway', 'NO'), 'norvege': ('norway', 'NO'),
    'finlande': ('finland', 'FI'), 'danemark': ('denmark', 'DK'), 'autriche': ('austria', 'AT'),
    'roumanie': ('romania', 'RO'), 'hongrie': ('hungary', 'HU'), 'tchéquie': ('czech_republic', 'CZ'),
    'algérie': ('algeria', 'DZ'), 'algerie': ('algeria', 'DZ'), 'maroc': ('morocco', 'MA'),
    'tunisie': ('tunisia', 'TN'), 'irak': ('iraq', 'IQ'), 'syrie': ('syria', 'SY'),
    # EN
    'united states': ('united_states', 'US'), 'united kingdom': ('united_kingdom', 'GB'),
    'germany': ('germany', 'DE'), 'spain': ('spain', 'ES'), 'italy': ('italy', 'IT'),
    'russia': ('russia', 'RU'), 'china': ('china', 'CN'), 'japan': ('japan', 'JP'),
    'brazil': ('brazil', 'BR'), 'india': ('india', 'IN'), 'turkey': ('turkey', 'TR'),
    'south korea': ('south_korea', 'KR'), 'south africa': ('south_africa', 'ZA'),
    'saudi arabia': ('saudi_arabia', 'SA'), 'netherlands': ('netherlands', 'NL'),
    'switzerland': ('switzerland', 'CH'), 'sweden': ('sweden', 'SE'), 'norway': ('norway', 'NO'),
    'czech republic': ('czech_republic', 'CZ'), 'morocco': ('morocco', 'MA'),
    # ES
    'estados unidos': ('united_states', 'US'), 'reino unido': ('united_kingdom', 'GB'),
    'alemania': ('germany', 'DE'), 'españa': ('spain', 'ES'), 'italia': ('italy', 'IT'),
    'rusia': ('russia', 'RU'), 'japón': ('japan', 'JP'), 'japon': ('japan', 'JP'),
    'corea del sur': ('south_korea', 'KR'), 'sudáfrica': ('south_africa', 'ZA'),
    'sudafrica': ('south_africa', 'ZA'), 'países bajos': ('netherlands', 'NL'),
    'suecia': ('sweden', 'SE'), 'noruega': ('norway', 'NO'), 'dinamarca': ('denmark', 'DK'),
    'marruecos': ('morocco', 'MA'),
    # RU
    'сша': ('united_states', 'US'), 'великобритания': ('united_kingdom', 'GB'),
    'германия': ('germany', 'DE'), 'испания': ('spain', 'ES'), 'италия': ('italy', 'IT'),
    'россия': ('russia', 'RU'), 'китай': ('china', 'CN'), 'япония': ('japan', 'JP'),
    'бразилия': ('brazil', 'BR'), 'индия': ('india', 'IN'), 'турция': ('turkey', 'TR'),
    'украина': ('ukraine', 'UA'), 'франция': ('france', 'FR'), 'польша': ('poland', 'PL'),
    'южная корея': ('south_korea', 'KR'), 'израиль': ('israel', 'IL'),
    'иран': ('iran', 'IR'), 'египет': ('egypt', 'EG'),
    # ZH
    '法国': ('france', 'FR'), '美国': ('united_states', 'US'), '英国': ('united_kingdom', 'GB'),
    '德国': ('germany', 'DE'), '西班牙': ('spain', 'ES'), '意大利': ('italy', 'IT'),
    '俄罗斯': ('russia', 'RU'), '中国': ('china', 'CN'), '日本': ('japan', 'JP'),
    '巴西': ('brazil', 'BR'), '印度': ('india', 'IN'), '土耳其': ('turkey', 'TR'),
    '乌克兰': ('ukraine', 'UA'), '韩国': ('south_korea', 'KR'), '以色列': ('israel', 'IL'),
    '台湾': ('taiwan', 'TW'),
}

# Aussi accepter directement les codes ISO 2-lettres et les noms pytrends
_TRENDS_ISO2_MAP = {
    'FR': 'france', 'US': 'united_states', 'GB': 'united_kingdom', 'DE': 'germany',
    'ES': 'spain', 'IT': 'italy', 'RU': 'russia', 'CN': 'china', 'JP': 'japan',
    'BR': 'brazil', 'IN': 'india', 'TR': 'turkey', 'UA': 'ukraine', 'PL': 'poland',
    'CA': 'canada', 'AU': 'australia', 'MX': 'mexico', 'AR': 'argentina', 'CO': 'colombia',
    'KR': 'south_korea', 'IR': 'iran', 'IL': 'israel', 'EG': 'egypt', 'SA': 'saudi_arabia',
    'ZA': 'south_africa', 'NG': 'nigeria', 'TW': 'taiwan', 'NL': 'netherlands',
    'BE': 'belgium', 'CH': 'switzerland', 'PT': 'portugal', 'GR': 'greece',
    'SE': 'sweden', 'NO': 'norway', 'FI': 'finland', 'DK': 'denmark', 'AT': 'austria',
    'RO': 'romania', 'HU': 'hungary', 'CZ': 'czech_republic', 'DZ': 'algeria',
    'MA': 'morocco', 'TN': 'tunisia', 'IQ': 'iraq', 'SY': 'syria',
}


def _resolve_trends_geo(country_input: str):
    """Résout un nom de pays (5 langues) ou code ISO → (pn_code, iso2).
    Retourne (None, None) si non trouvé.
    """
    q = country_input.strip().lower()
    # 1. Recherche directe dans le mapping multilingue
    if q in _TRENDS_GEO_MAP:
        return _TRENDS_GEO_MAP[q]
    # 2. Code ISO 2-lettres
    q_upper = country_input.strip().upper()
    if q_upper in _TRENDS_ISO2_MAP:
        return (_TRENDS_ISO2_MAP[q_upper], q_upper)
    # 3. Nom pytrends direct (ex: "united_states")
    if q.replace(' ', '_') in _TRENDS_ISO2_MAP.values():
        pn = q.replace(' ', '_')
        iso2 = next((k for k, v in _TRENDS_ISO2_MAP.items() if v == pn), '')
        return (pn, iso2)
    return (None, None)


@security_bp.route('/api/google-trends')
def google_trends_lookup():
    """Recherches Google tendance pour un pays — via pytrends (gratuit, sans clé API).

    GET /security-governance/api/google-trends?country=France
    GET /security-governance/api/google-trends?country=US
    """
    from Flask.utils.redis_cache import redis_get, redis_set

    country_input = request.args.get('country', '').strip()
    if not country_input:
        # Retourner la liste des pays disponibles
        seen = {}
        for name, (pn, iso2) in _TRENDS_GEO_MAP.items():
            if iso2 not in seen:
                seen[iso2] = name.title()
        return jsonify({'success': True, 'available_countries': [
            {'code': iso2, 'name': name} for iso2, name in sorted(seen.items(), key=lambda x: x[1])
        ]})

    pn_code, iso2 = _resolve_trends_geo(country_input)
    if not pn_code:
        return jsonify({'success': False, 'error': f'Pays non reconnu: {country_input}',
                        'hint': 'Essayez: France, United States, Россия, 中国, US, FR...'}), 400

    # Cache Redis — TTL 2h (les tendances changent lentement)
    cache_key = f"sec:gtrends:{iso2}"
    cached = redis_get(cache_key)
    if cached:
        # Vérifier l'âge du cache — refresh si > 2h
        try:
            ts = cached.get('timestamp', '')
            if ts:
                from datetime import datetime as _dt
                age = (_dt.now() - _dt.fromisoformat(ts)).total_seconds()
                if age <= 7200:
                    cached['from_cache'] = True
                    return jsonify(cached)
                # Cache périmé — on continue pour rafraîchir
            else:
                cached['from_cache'] = True
                return jsonify(cached)
        except Exception:
            cached['from_cache'] = True
            return jsonify(cached)

    # Flux RSS Google Trends (stable, pas de dépendance)
    try:
        import urllib.request
        import xml.etree.ElementTree as ET

        rss_url = f'https://trends.google.com/trending/rss?geo={iso2}'
        req = urllib.request.Request(rss_url, headers={
            'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0',
        })
        with urllib.request.urlopen(req, timeout=12) as resp:
            raw = resp.read().decode('utf-8')

        root = ET.fromstring(raw)
        ns = {'ht': 'https://trends.google.com/trending/rss'}

        trends = []
        rank = 1
        for item in root.findall('.//item'):
            title = item.findtext('title', '').strip()
            traffic = item.findtext('ht:approx_traffic', '', ns).strip()
            # news_item/news_item_title = contexte (article associé)
            context = item.findtext('.//ht:news_item_title', '', ns).strip()
            if title:
                trends.append({
                    'rank': rank,
                    'query': title,
                    'traffic': traffic,
                    'context': context,
                })
                rank += 1

        result = {
            'success': True,
            'country': country_input,
            'geo': iso2,
            'trends': trends[:100],
            'count': len(trends[:100]),
            'timestamp': datetime.now().isoformat(),
            'source': 'Google Trends RSS',
        }
        redis_set(cache_key, result, 7200)
        return jsonify(result)

    except Exception as e:
        logger.error(f"[GTRENDS] Erreur pour {iso2}: {e}")
        return jsonify({'success': False, 'error': str(e), 'geo': iso2}), 500


def get_threats_fallback():
    """Données de fallback pour les menaces"""
    return [
        {
            'menace': 'APT28 Fancy Bear',
            'type': 'APT',
            'severite': 'High',
            'acteurs': 'APT28, Cozy Bear',
            'cibles': 'Gouvernement, Military, Critical Infrastructure',
            'iocs': 15,
            'premiere_observation': '2024-12-20',
            'derniere_activite': '2024-12-20'
        },
        {
            'menace': 'CVE-2024-1234',
            'type': 'Vulnerabilité',
            'severite': 'High',
            'acteurs': 'N/A',
            'cibles': 'Windows, Linux',
            'iocs': 0,
            'premiere_observation': '2024-12-15',
            'derniere_activite': '2024-12-16'
        }
    ]


# ============================================================================
# ROUTES GLOBALES ET STATISTIQUES
# ============================================================================

@security_bp.route('/api/stats')
def get_global_stats():
    """Récupère les statistiques globales de tous les plugins"""
    try:
        stats = {
            'success': True,
            'timestamp': datetime.now().isoformat(),
            'modules': {}
        }

        # Stats Sanctions
        if sanctions_plugin:
            sanctions_result = sanctions_plugin.run()
            stats['modules']['sanctions'] = sanctions_result.get('metrics', {})

        # Stats Corruption
        if corruption_plugin:
            corruption_result = corruption_plugin.run()
            stats['modules']['corruption'] = corruption_result.get('metrics', {})

        # Stats Threats
        if threat_plugin:
            threat_result = threat_plugin.run()
            stats['modules']['threats'] = threat_result.get('metrics', {})

        return jsonify(stats)

    except Exception as e:
        logger.error(f"Erreur stats globales: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/dashboard-data')
def get_dashboard_data():
    """Récupère toutes les données pour le dashboard en une seule requête"""
    try:
        dashboard = {
            'success': True,
            'timestamp': datetime.now().isoformat(),
            'sanctions': [],
            'corruption': [],
            'threats': []
        }

        # Données Sanctions (top 10)
        if sanctions_plugin:
            sanctions_result = sanctions_plugin.run()
            dashboard['sanctions'] = sanctions_result.get('data', [])[:10]

        # Données Corruption (toutes)
        if corruption_plugin:
            corruption_result = corruption_plugin.run()
            dashboard['corruption'] = corruption_result.get('data', [])

        # Données Threats (top 10)
        if threat_plugin:
            threat_result = threat_plugin.run()
            dashboard['threats'] = threat_result.get('data', [])[:10]

        return jsonify(dashboard)

    except Exception as e:
        logger.error(f"Erreur dashboard data: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


# ============================================================================
# UN OCHA/HDX - DONNÉES CRISES & CONFLITS
# ============================================================================

@security_bp.route('/api/ocha/crisis')
def get_ocha_crisis():
    """Récupère les données de crises humanitaires (UN OCHA/HDX + fallback statique)"""
    try:
        if not request.args.get('force_refresh', 'false').lower() == 'true':
            _cached = _sec_redis_get('sec:ocha:data')
            if _cached and _cached.get('sections', {}).get('crisis'):
                return jsonify(_cached['sections']['crisis'])

        if ocha_connector:
            result = ocha_connector.get_crisis_data()
            crises = result.get('crises') or result.get('data') or result.get('datasets') or []
            if result.get('success') and crises:
                return jsonify(result)

        # Fallback: données OCHA HDX via recherche directe + crises statiques
        today = datetime.now().strftime('%Y-%m-%d')
        ocha_datasets = _fetch_ocha_hdx_conflicts()
        static_crises = [
            {'name': 'Soudan — Crise humanitaire', 'country': 'SDN', 'severity': 'Critical',
             'displaced_persons': 12500000, 'people_in_need': 25000000,
             'description': 'Guerre civile SAF vs RSF depuis avril 2023 — plus grande crise de déplacement mondiale',
             'source': 'OCHA', 'last_updated': today},
            {'name': 'Gaza — Crise humanitaire', 'country': 'PSE', 'severity': 'Critical',
             'displaced_persons': 1900000, 'people_in_need': 2300000,
             'description': 'Conflit armé — destruction infrastructures, accès humanitaire très limité',
             'source': 'OCHA', 'last_updated': today},
            {'name': 'Ukraine — Crise humanitaire', 'country': 'UKR', 'severity': 'High',
             'displaced_persons': 6500000, 'people_in_need': 14600000,
             'description': 'Invasion russe — déplacements internes et réfugiés en Europe',
             'source': 'OCHA', 'last_updated': today},
            {'name': 'Myanmar — Crise humanitaire', 'country': 'MMR', 'severity': 'High',
             'displaced_persons': 2600000, 'people_in_need': 18600000,
             'description': 'Coup d\'état militaire (2021) — conflit armé multi-fronts',
             'source': 'OCHA', 'last_updated': today},
            {'name': 'Yémen — Crise humanitaire', 'country': 'YEM', 'severity': 'High',
             'displaced_persons': 4500000, 'people_in_need': 21600000,
             'description': 'Conflit armé prolongé depuis 2015 — pire crise humanitaire au monde',
             'source': 'OCHA', 'last_updated': today},
            {'name': 'Éthiopie — Crise humanitaire', 'country': 'ETH', 'severity': 'High',
             'displaced_persons': 4200000, 'people_in_need': 20000000,
             'description': 'Conflits Tigray/Amhara/Oromia — insécurité alimentaire grave',
             'source': 'OCHA', 'last_updated': today},
            {'name': 'Haïti — Crise humanitaire', 'country': 'HTI', 'severity': 'High',
             'displaced_persons': 700000, 'people_in_need': 5500000,
             'description': 'Gangs armés contrôlent Port-au-Prince — effondrement état',
             'source': 'OCHA', 'last_updated': today},
        ]
        return jsonify({
            'success': True,
            'crises': static_crises,
            'count': len(static_crises),
            'ocha_datasets': ocha_datasets[:5],
            'source': 'OCHA HDX + Données statiques 2026',
            'note': 'Connecteur OCHA indisponible — crises majeures listées depuis sources OCHA officielles'
        })

    except Exception as e:
        logger.error(f"Erreur OCHA crisis: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/ocha/conflicts')
def get_ocha_conflicts():
    """Récupère les données de conflits armés (UN OCHA/HDX)"""
    try:
        if ocha_connector:
            result = ocha_connector.get_conflict_data()
            return jsonify(result)

        return jsonify({
            'success': False,
            'error': 'OCHA connector not available'
        }), 503

    except Exception as e:
        logger.error(f"Erreur OCHA conflicts: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/ocha/displacement')
def get_ocha_displacement():
    """Récupère les données de déplacements de population (UN OCHA/HDX)"""
    try:
        if ocha_connector:
            result = ocha_connector.get_displacement_data()
            return jsonify(result)

        return jsonify({
            'success': False,
            'error': 'OCHA connector not available'
        }), 503

    except Exception as e:
        logger.error(f"Erreur OCHA displacement: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/ocha/humanitarian-access')
def get_ocha_humanitarian():
    """Récupère les données d'accès humanitaire (UN OCHA/HDX)"""
    try:
        if ocha_connector:
            result = ocha_connector.get_humanitarian_access()
            return jsonify(result)

        return jsonify({
            'success': False,
            'error': 'OCHA connector not available'
        }), 503

    except Exception as e:
        logger.error(f"Erreur OCHA humanitarian: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/ocha/country/<country>')
def get_ocha_country(country):
    """Récupère toutes les données OCHA pour un pays"""
    try:
        if ocha_connector:
            result = ocha_connector.get_country_data(country)
            return jsonify(result)

        return jsonify({
            'success': False,
            'error': 'OCHA connector not available'
        }), 503

    except Exception as e:
        logger.error(f"Erreur OCHA country {country}: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/ocha/summary')
def get_ocha_summary():
    """Résumé global des crises (UN OCHA/HDX)"""
    try:
        if not request.args.get('force_refresh', 'false').lower() == 'true':
            _cached = _sec_redis_get('sec:ocha:data')
            if _cached and _cached.get('sections', {}).get('summary'):
                return jsonify(_cached['sections']['summary'])

        if ocha_connector:
            result = ocha_connector.get_summary()
            if result.get('success'):
                return jsonify(result)

        # Fallback statique au format attendu par populateOCHA()
        today = datetime.now().strftime('%Y-%m-%d')
        return jsonify({
            'success': True,
            'source': 'Données OCHA officielles (fallback statique 2026)',
            'statistics': {
                'total_crisis_datasets': 47,
                'total_conflict_datasets': 23,
                'total_displacement_datasets': 31,
                'crisis_types': [
                    'Conflit armé', 'Déplacement forcé', 'Insécurité alimentaire',
                    'Catastrophe naturelle', 'Crise sanitaire', 'Crise complexe'
                ],
                'affected_regions': [
                    'Afrique de l\'Est', 'Moyen-Orient', 'Sahel',
                    'Asie du Sud-Est', 'Amérique centrale'
                ]
            },
            'latest_updates': [
                {
                    'title': 'Soudan — Crise humanitaire : 25M de personnes dans le besoin',
                    'notes': 'Guerre civile SAF vs RSF depuis avril 2023. Plus grande crise de déplacement au monde avec 12,5M de déplacés internes.',
                    'tags': ['soudan', 'conflit', 'déplacement', 'famine'],
                    'organization': 'OCHA Sudan',
                    'updated': today,
                    'url': 'https://data.humdata.org/group/sdn'
                },
                {
                    'title': 'Gaza — Situation humanitaire catastrophique',
                    'notes': 'Destruction massive des infrastructures. 1,9M de déplacés, accès humanitaire extrêmement limité.',
                    'tags': ['gaza', 'palestine', 'conflit', 'urgence'],
                    'organization': 'OCHA oPt',
                    'updated': today,
                    'url': 'https://data.humdata.org/group/pse'
                },
                {
                    'title': 'Ukraine — Conflit armé et déplacements',
                    'notes': 'Invasion russe en cours. 6,5M de déplacés internes, 14,6M de personnes dans le besoin.',
                    'tags': ['ukraine', 'conflit', 'déplacement', 'réfugiés'],
                    'organization': 'OCHA Ukraine',
                    'updated': today,
                    'url': 'https://data.humdata.org/group/ukr'
                },
                {
                    'title': 'Myanmar — Crise multi-dimensionnelle',
                    'notes': 'Coup d\'état militaire (2021). Conflit armé multi-fronts, 2,6M de déplacés, 18,6M dans le besoin.',
                    'tags': ['myanmar', 'conflit', 'coup', 'déplacement'],
                    'organization': 'OCHA Myanmar',
                    'updated': today,
                    'url': 'https://data.humdata.org/group/mmr'
                },
                {
                    'title': 'RD Congo — Insécurité et déplacements massifs',
                    'notes': 'Conflits armés dans l\'est (M23, ADF). 6,9M de déplacés internes, insécurité alimentaire aiguë.',
                    'tags': ['rdc', 'conflit', 'déplacement', 'M23'],
                    'organization': 'OCHA DRC',
                    'updated': today,
                    'url': 'https://data.humdata.org/group/cod'
                },
                {
                    'title': 'Sahel — Crise sécuritaire et alimentaire',
                    'notes': 'Insécurité croissante au Burkina Faso, Mali, Niger. Déplacements forcés et insécurité alimentaire.',
                    'tags': ['sahel', 'sécurité', 'famine', 'déplacement'],
                    'organization': 'OCHA West Africa',
                    'updated': today,
                    'url': 'https://data.humdata.org/group/bfa'
                },
                {
                    'title': 'Éthiopie — Post-conflit Tigray et insécurité alimentaire',
                    'notes': 'Cessez-le-feu Tigray fragile. Conflits Amhara/Oromia. 20M de personnes dans le besoin.',
                    'tags': ['éthiopie', 'tigray', 'conflit', 'famine'],
                    'organization': 'OCHA Ethiopia',
                    'updated': today,
                    'url': 'https://data.humdata.org/group/eth'
                },
                {
                    'title': 'Yémen — Crise humanitaire prolongée',
                    'notes': 'Conflit depuis 2015. 21,6M de personnes dans le besoin, 4,5M de déplacés.',
                    'tags': ['yémen', 'conflit', 'famine', 'choléra'],
                    'organization': 'OCHA Yemen',
                    'updated': today,
                    'url': 'https://data.humdata.org/group/yem'
                }
            ]
        })

    except Exception as e:
        logger.error(f"Erreur OCHA summary: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


# ============================================================================
# ACLED - ARMED CONFLICT LOCATION & EVENT DATA
# ============================================================================

@security_bp.route('/api/acled/recent')
def get_acled_recent():
    """Récupère les événements de conflits récents (UCDP en priorité, ACLED API en fallback)"""
    try:
        days = int(request.args.get('days', 7))
        limit = int(request.args.get('limit', 100))
        force_refresh = request.args.get('force_refresh', 'false').lower() == 'true'
        # Cache uniquement pour les paramètres par défaut
        if not force_refresh and days == 7 and limit == 100:
            _cached = _sec_redis_get('sec:acled:recent')
            if _cached:
                return jsonify(_cached)
        logger.info(f"[ACLED] Requête récente: days={days}, limit={limit}")

        # Priorité 1: ConflictService (UCDP - gratuit, sans auth)
        if conflict_service and conflict_service.is_available():
            logger.info("[ACLED] ConflictService disponible, appel UCDP")
            events = conflict_service.get_recent_events(days=days, limit=limit)
            if events:
                logger.info(f"[ACLED] UCDP: {len(events)} événements retournés")
                return jsonify({
                    'success': True,
                    'events': events,
                    'count': len(events),
                    'period_days': days,
                    'source': 'UCDP (ConflictService)',
                    'note': 'Données UCDP mises à jour quotidiennement'
                })
            else:
                logger.warning("[ACLED] UCDP: Aucun événement retourné")

        # Priorité 2: ACLED API (si configuré avec credentials)
        if acled_connector:
            logger.info(f"[ACLED] ACLED API disponible, email={acled_connector.email is not None}")
            try:
                events = acled_connector.get_recent_events(days=days, limit=limit)
                if events:
                    logger.info(f"[ACLED] API: {len(events)} événements retournés")
                    return jsonify({
                        'success': True,
                        'events': events,
                        'count': len(events),
                        'period_days': days,
                        'source': 'ACLED API',
                        'note': 'UCDP non disponible, fallback ACLED API'
                    })
                else:
                    logger.warning("[ACLED] API: Aucun événement retourné")
            except Exception as e:
                logger.error(f"[ACLED] Erreur API: {e}")

        # Priorité 3: Fallback données statiques enrichies
        logger.info("[ACLED] Fallback données statiques enrichies")
        static_events = _get_static_active_conflicts()
        logger.info(f"[ACLED] Fallback: {len(static_events[:limit])} événements retournés")
        return jsonify({
            'success': True,
            'events': static_events[:limit],
            'count': len(static_events[:limit]),
            'period_days': days,
            'source': 'Données statiques 2026',
            'note': 'Sources temps réel (UCDP/ACLED) temporairement indisponibles'
        })

    except Exception as e:
        logger.error(f"[ACLED] Erreur conflits récents: {e}")
        static_events = _get_static_active_conflicts()
        return jsonify({
            'success': True,
            'events': static_events[:50],
            'count': len(static_events[:50]),
            'period_days': days,
            'source': 'Données statiques 2026',
            'error': str(e)
        })


@security_bp.route('/api/acled/country/<country_code>')
def get_acled_country(country_code):
    """Récupère les événements par pays — UCDP en priorité, ACLED en fallback"""
    try:
        days = int(request.args.get('days', 30))
        limit = int(request.args.get('limit', 100))
        code = country_code.upper()
        logger.info(f"[ACLED] Requête pays: country={code}, days={days}, limit={limit}")

        # Priorité 1: ConflictService (UCDP — gratuit, sans auth)
        if conflict_service and conflict_service.is_available():
            logger.info(f"[ACLED] ConflictService disponible, appel UCDP pour {code}")
            events = conflict_service.get_events_by_country(
                country_code=code, days=days, limit=limit
            )
            if events is not None:
                logger.info(f"[ACLED] UCDP: {len(events)} événements retournés pour {code}")
                return jsonify({
                    'success': True,
                    'country_code': code,
                    'events': events,
                    'count': len(events),
                    'period_days': days,
                    'source': 'UCDP (ConflictService)'
                })
            else:
                logger.warning(f"[ACLED] UCDP: Aucun événement retourné pour {code}")

        # Priorité 2: ACLED API
        if acled_connector:
            logger.info(f"[ACLED] ACLED API disponible, appel pour {code}")
            events = acled_connector.get_events_by_country(
                country_code=code, days=days, limit=limit
            )
            if events:
                logger.info(f"[ACLED] API: {len(events)} événements retournés pour {code}")
                return jsonify({
                    'success': True,
                    'country_code': code,
                    'events': events,
                    'count': len(events),
                    'period_days': days,
                    'source': 'ACLED API'
                })
            else:
                logger.warning(f"[ACLED] API: Aucun événement retourné pour {code}")

        # Fallback: données statiques par pays
        logger.info(f"[ACLED] Fallback données statiques pour {code}")
        static_events = [e for e in _get_static_active_conflicts() if e.get('country').upper() == code]
        logger.info(f"[ACLED] Fallback: {len(static_events)} événements retournés pour {code}")
        return jsonify({
            'success': True,
            'country_code': code,
            'events': static_events,
            'count': len(static_events),
            'period_days': days,
            'source': 'Données statiques 2026',
            'note': 'UCDP/ACLED temporairement indisponibles'
        })

    except Exception as e:
        logger.error(f"[ACLED] Erreur conflits pays {country_code}: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/acled/conflicts')
def get_acled_conflicts():
    """Récupère les conflits armés (Battles) — UCDP en priorité, ACLED en fallback"""
    try:
        days = int(request.args.get('days', 7))
        limit = int(request.args.get('limit', 50))

        # Priorité 1: ConflictService (UCDP — gratuit, sans auth)
        if conflict_service and conflict_service.is_available():
            summary = conflict_service.get_security_summary(days=days)
            if summary.get('success'):
                events = [e for e in summary.get('events_sample', [])
                          if e.get('event_type') == 'Battles']
                if events:
                    return jsonify({
                        'success': True,
                        'conflicts': events,
                        'count': len(events),
                        'total_in_period': summary.get('by_type_counts', {}).get('Battles', len(events)),
                        'period_days': days,
                        'type': 'Battles',
                        'source': 'UCDP (ConflictService)'
                    })

        # Priorité 2: ACLED API
        connector = acled_connector
        if connector:
            try:
                conflicts = connector.get_conflicts(days=days, limit=limit)
                if conflicts:
                    return jsonify({
                        'success': True,
                        'conflicts': conflicts,
                        'count': len(conflicts),
                        'period_days': days,
                        'type': 'Battles',
                        'source': 'ACLED API'
                    })
            except Exception:
                pass

        # Priorité 3: Fallback OCHA HDX + données statiques
        logger.info("[Conflicts] Fallback OCHA HDX + données statiques")
        ocha_events = _fetch_ocha_hdx_conflicts()
        static_events = [e for e in _get_static_active_conflicts() if e.get('event_type') == 'Battles']
        all_conflicts = static_events + ocha_events
        return jsonify({
            'success': True,
            'conflicts': all_conflicts[:limit],
            'count': len(all_conflicts[:limit]),
            'period_days': days,
            'type': 'Battles',
            'source': 'Données statiques 2026 + OCHA HDX',
            'note': 'Sources temps réel (UCDP/ACLED) temporairement indisponibles'
        })

    except Exception as e:
        logger.error(f"Erreur ACLED conflicts: {e}")
        static_events = [e for e in _get_static_active_conflicts() if e.get('event_type') == 'Battles']
        return jsonify({'success': True, 'conflicts': static_events, 'count': len(static_events),
                        'source': 'Données statiques 2026'})


@security_bp.route('/api/acled/terrorism')
def get_acled_terrorism():
    """Récupère les explosions/violences à distance — UCDP en priorité, ACLED en fallback"""
    try:
        days = int(request.args.get('days', 7))
        limit = int(request.args.get('limit', 50))

        # Priorité 1: ConflictService (UCDP)
        if conflict_service and conflict_service.is_available():
            summary = conflict_service.get_security_summary(days=days)
            if summary.get('success'):
                events = [e for e in summary.get('events_sample', [])
                          if e.get('event_type') in ('Explosions/Remote violence', 'One-sided violence')]
                if events:
                    return jsonify({
                        'success': True,
                        'terrorism_events': events,
                        'count': len(events),
                        'period_days': days,
                        'type': 'Explosions/Remote violence',
                        'source': 'UCDP (ConflictService)'
                    })

        # Priorité 2: ACLED API
        connector = acled_connector
        if connector:
            try:
                terrorism = connector.get_terrorism_events(days=days, limit=limit)
                if terrorism:
                    return jsonify({
                        'success': True,
                        'terrorism_events': terrorism,
                        'count': len(terrorism),
                        'period_days': days,
                        'type': 'Explosions/Remote violence',
                        'source': 'ACLED API'
                    })
            except Exception:
                pass

        # Priorité 3: Fallback données statiques terrorisme
        logger.info("[Terrorism] Fallback données statiques")
        static_terror = _get_static_terrorism_incidents()
        terror_events = [{'event_date': t['date'], 'country': t['country'], 'event_type': 'Explosions/Remote violence',
                          'notes': t['description'], 'source': t['source'], 'severity': t['severity']} for t in static_terror]
        return jsonify({
            'success': True,
            'terrorism_events': terror_events,
            'count': len(terror_events),
            'period_days': days,
            'type': 'Explosions/Remote violence',
            'source': 'Données statiques 2026',
            'note': 'Sources temps réel (UCDP/ACLED) temporairement indisponibles'
        })

    except Exception as e:
        logger.error(f"Erreur ACLED terrorism: {e}")
        return jsonify({'success': True, 'terrorism_events': _get_static_terrorism_incidents(),
                        'count': len(_get_static_terrorism_incidents()), 'source': 'Données statiques 2026'})


@security_bp.route('/api/acled/protests')
def get_acled_protests():
    """Récupère les manifestations — UCDP (pas de données protests) + ACLED fallback"""
    try:
        days = int(request.args.get('days', 7))
        limit = int(request.args.get('limit', 50))

        # UCDP n'a pas de catégorie "Protests" → ACLED en priorité si dispo
        connector = acled_connector
        if connector:
            try:
                protests = connector.get_protests(days=days, limit=limit)
                if protests:
                    return jsonify({
                        'success': True,
                        'protests': protests,
                        'count': len(protests),
                        'period_days': days,
                        'type': 'Protests',
                        'source': 'ACLED API'
                    })
            except Exception:
                pass

        # Fallback: données statiques manifestations majeures en cours
        today = datetime.now().strftime('%Y-%m-%d')
        protests_static = [
            {'event_date': today, 'country': 'Serbie', 'event_type': 'Protests',
             'notes': 'Manifestations massives contre le gouvernement Vučić — contexte effondrement gare Novi Sad',
             'source': 'Données statiques 2026', 'intensity': 'high'},
            {'event_date': today, 'country': 'Roumanie', 'event_type': 'Protests',
             'notes': 'Manifestations politiques post-électorales — annulation des résultats présidentiels',
             'source': 'Données statiques 2026', 'intensity': 'medium'},
            {'event_date': today, 'country': 'Bangladesh', 'event_type': 'Protests',
             'notes': 'Manifestations étudiantes — réformes gouvernementales (post-chute Hasina août 2024)',
             'source': 'Données statiques 2026', 'intensity': 'medium'},
            {'event_date': today, 'country': 'Kenya', 'event_type': 'Protests',
             'notes': 'Manifestations anti-gouvernementales Nairobi — hausse taxes et corruption',
             'source': 'Données statiques 2026', 'intensity': 'medium'},
            {'event_date': today, 'country': 'Géorgie', 'event_type': 'Protests',
             'notes': 'Manifestations pro-UE — opposition à la loi "agents étrangers"',
             'source': 'Données statiques 2026', 'intensity': 'medium'},
        ]
        return jsonify({
            'success': True,
            'protests': protests_static,
            'count': len(protests_static),
            'period_days': days,
            'type': 'Protests',
            'source': 'Données statiques 2026',
            'message': 'ACLED API requis pour données temps réel — manifestations majeures listées manuellement'
        })

    except Exception as e:
        logger.error(f"Erreur ACLED protests: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/acled/violence-civilians')
def get_acled_violence():
    """Récupère les violences contre civils — UCDP en priorité, ACLED en fallback"""
    try:
        days = int(request.args.get('days', 7))
        limit = int(request.args.get('limit', 50))

        # Priorité 1: ConflictService (UCDP — One-sided violence)
        if conflict_service and conflict_service.is_available():
            summary = conflict_service.get_security_summary(days=days)
            if summary.get('success'):
                events = [e for e in summary.get('events_sample', [])
                          if e.get('event_type') in ('Violence against civilians', 'One-sided violence')]
                return jsonify({
                    'success': True,
                    'violence_events': events,
                    'count': len(events),
                    'period_days': days,
                    'type': 'Violence against civilians',
                    'source': 'UCDP (ConflictService)'
                })

        # Priorité 2: ACLED API
        connector = acled_connector
        if connector:
            violence = connector.get_violence_civilians(days=days, limit=limit)
            return jsonify({
                'success': True,
                'violence_events': violence,
                'count': len(violence),
                'period_days': days,
                'type': 'Violence against civilians',
                'source': 'ACLED API'
            })

        # Fallback: données statiques violences contre civils
        violence_static = [e for e in _get_static_active_conflicts()
                           if e.get('event_type') in ('Violence against civilians', 'Explosions/Remote violence')]
        return jsonify({
            'success': True,
            'violence_events': violence_static,
            'count': len(violence_static),
            'period_days': days,
            'type': 'Violence against civilians',
            'source': 'Données statiques 2026',
            'note': 'UCDP/ACLED temporairement indisponibles'
        })

    except Exception as e:
        logger.error(f"Erreur ACLED violence: {e}")
        violence_static = [e for e in _get_static_active_conflicts() if e.get('event_type') != 'Battles']
        return jsonify({'success': True, 'violence_events': violence_static,
                        'count': len(violence_static), 'source': 'Données statiques 2026'})


@security_bp.route('/api/acled/summary')
def get_acled_summary():
    """Résumé sécuritaire global - HDX (sans auth) en priorité, UCDP en fallback"""
    try:
        force_refresh = request.args.get('force_refresh', 'false').lower() == 'true'
        days = int(request.args.get('days', 7))
        if not force_refresh and days == 7:
            _cached = _sec_redis_get('sec:acled:summary')
            if _cached:
                return jsonify(_cached)
        # Convertir days en mois (arrondi supérieur) pour HDX qui travaille par mois
        months = max(1, (days + 29) // 30)
        logger.info(f"[Conflicts] Requête summary, days={days}, months={months}")

        # Priorité 1: ACLED via HDX (données officielles ACLED, gratuites, sans auth)
        if acled_hdx_connector:
            try:
                from .acled_hdx_connector import PRIORITY_HOTSPOTS
                # Limiter aux 8 pays prioritaires pour un chargement rapide (~20s vs ~120s)
                hdx_data = acled_hdx_connector.get_recent_conflicts(
                    months=months, countries=PRIORITY_HOTSPOTS
                )
                if hdx_data.get('success') and hdx_data.get('total_events', 0) > 0:
                    logger.info(f"[ACLED HDX] {hdx_data['total_events']} événements récupérés")
                    # Adapter au format attendu par le frontend
                    # Décomposer by_type depuis top_countries HDX pour le frontend
                    top = hdx_data.get('top_countries', [])
                    by_type = [{'type': f"Conflits — {tc['country']}", 'count': tc['count']}
                                for tc in top[:6]] if top else \
                               [{'type': 'Political Violence', 'count': hdx_data['total_events']}]
                    return jsonify({
                        'success': True,
                        'total_events': hdx_data['total_events'],
                        'total_fatalities': hdx_data.get('total_fatalities', 0),
                        'top_countries': top,
                        'by_country': hdx_data.get('by_country', {}),
                        'events_sample': hdx_data.get('events_sample', []),
                        'by_type': by_type,
                        # Clés reconnues par les badges frontend ('ACLED', 'UCDP', 'GDELT', 'RSS')
                        'sources_used': ['ACLED'],
                        'by_source': {'ACLED': hdx_data['total_events']},
                        'source': hdx_data.get('source', 'ACLED via HDX (données officielles)'),
                        'countries_loaded': hdx_data.get('countries_loaded', 0),
                        'period_months': months,
                        'updated_at': hdx_data.get('updated_at', ''),
                    })
            except Exception as e_hdx:
                logger.warning(f"[ACLED HDX] Erreur: {e_hdx} — tentative UCDP")

        # Priorité 2: ConflictService (UCDP - gratuit, sans auth)
        if conflict_service and conflict_service.is_available():
            summary = conflict_service.get_security_summary(days=days)
            logger.info(f"[ConflictService] Résumé récupéré depuis UCDP")
            return jsonify(summary)

        # Priorité 3: ACLED API connector (si configuré avec credentials valides)
        if acled_connector and acled_connector.email:
            summary = acled_connector.get_security_summary(days=days)
            logger.info(f"[ACLED API] Résumé récupéré depuis API")
            return jsonify(summary)

        # Priorité 4: Archive connector (fallback)
        if acled_archive_connector:
            summary = acled_archive_connector.get_security_summary(days=days)
            logger.info(f"[ACLED Archive] Résumé récupéré depuis archives")
            return jsonify(summary)

        logger.warning("[Conflicts] Aucun connecteur disponible — fallback données statiques")
        conflicts = _get_static_active_conflicts()
        by_type = {}
        by_country_counts = {}
        for c in conflicts:
            et = c.get('event_type', 'Unknown')
            by_type[et] = by_type.get(et, 0) + 1
            country = c.get('country', 'Unknown')
            by_country_counts[country] = by_country_counts.get(country, 0) + 1
        top_countries = [{'country': k, 'count': v} for k, v in
                         sorted(by_country_counts.items(), key=lambda x: x[1], reverse=True)[:10]]
        return jsonify({
            'success': True,
            'total_events': len(conflicts),
            'total_fatalities': 0,
            'by_type': [{'type': k, 'count': v} for k, v in by_type.items()],
            'events_sample': conflicts[:10],
            'top_countries': top_countries,
            'source': 'Données statiques 2026',
            'sources_used': ['Statique'],
            'by_source': {'Statique': len(conflicts), 'UCDP': 0, 'GDELT': 0, 'RSS': 0},
            'note': 'Connecteurs UCDP/ACLED temporairement indisponibles'
        })

    except Exception as e:
        logger.error(f"Erreur conflict summary: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/acled/hdx-summary')
def get_acled_hdx_summary():
    """
    Données ACLED via HDX (Humanitarian Data Exchange) — données officielles ACLED agrégées.
    Gratuites, sans authentification, mise à jour hebdomadaire.
    Paramètres: months (défaut: 3), country (optionnel, filtre 1 pays)
    """
    try:
        months = int(request.args.get('months', 3))
        country = request.args.get('country')

        if not acled_hdx_connector:
            return jsonify({'success': False, 'error': 'ACLED HDX Connector non disponible'}), 503

        if country:
            data = acled_hdx_connector.get_country_summary(country, months=months)
        else:
            data = acled_hdx_connector.get_recent_conflicts(months=months)

        return jsonify(data)

    except Exception as e:
        logger.error(f"Erreur ACLED HDX summary: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/acled/recent-news')
def get_acled_recent_news():
    """
    Événements conflictuels récents depuis la DB articles locale (PostgreSQL).
    Interroge directement les articles RSS indexés contenant des mots-clés conflit,
    au lieu d'appeler GDELT live (rate-limited, lent).
    """
    try:
        hours = int(request.args.get('hours', 48))
        limit = int(request.args.get('limit', 30))
        force_refresh = request.args.get('force_refresh', 'false').lower() == 'true'
        days = max(1, hours // 24)

        # ── Redis cache_only (TTL 1800s) ──
        _redis_key = f"sec:gdelt:recent_news:{hours}_{limit}"
        if not force_refresh:
            _cached = _sec_redis_get(_redis_key)
            if _cached:
                return jsonify(_cached)

        events = []
        sources_count = {'RSS': 0, 'GDELT': 0}

        # ── Source unique : articles DB locale (même base que ConflictDetector) ──
        from flask import current_app
        db = current_app.config.get('db_manager')
        if db:
            try:
                from datetime import datetime, timedelta
                cutoff = (datetime.utcnow() - timedelta(hours=hours)).isoformat()

                # Mots-clés conflit (sous-ensemble performant des 128 du ConflictDetector)
                _CONFLICT_KW = [
                    'war', 'guerre', 'attack', 'attaque', 'bombing', 'bombardement',
                    'killed', 'tué', 'missile', 'airstrike', 'frappe',
                    'explosion', 'terrorism', 'attentat', 'offensive',
                    'conflict', 'conflit', 'casualties', 'victimes',
                    'drone', 'sanctions', 'invasion', 'rebel',
                    'crisis', 'crise', 'escalation', 'escalade',
                    'refugee', 'réfugiés', 'genocide', 'génocide',
                ]
                # Construire la clause OR LIKE (max 20 termes pour perf)
                kw_subset = _CONFLICT_KW[:20]
                like_clauses = ' OR '.join(['LOWER(title) LIKE %s'] * len(kw_subset))
                like_params = [f'%{kw}%' for kw in kw_subset]

                query = f"""
                    SELECT title, link, pub_date, sentiment_score, feed_url
                    FROM articles
                    WHERE ({like_clauses})
                      AND pub_date > %s
                      AND title IS NOT NULL
                    ORDER BY pub_date DESC
                    LIMIT %s
                """
                params = tuple(like_params) + (cutoff, limit * 2)
                rows = db.execute_query(query, params)

                if rows:
                    seen_titles = set()
                    for row in rows:
                        if isinstance(row, dict):
                            title = row.get('title', '')
                            link = row.get('link', '')
                            pub_date = str(row.get('pub_date', ''))
                            sentiment = row.get('sentiment_score')
                            feed_url = row.get('feed_url', '')
                        else:
                            title, link, pub_date, sentiment, feed_url = row[0], row[1], str(row[2]), row[3], row[4] or ''

                        # Dédup par titre (clusters RSS)
                        title_key = title.lower()[:60]
                        if title_key in seen_titles:
                            continue
                        seen_titles.add(title_key)

                        # Classifier le type d'événement à partir du titre
                        event_type = _classify_article_event_type(title)
                        # Extraire le nom de source depuis feed_url
                        source_name = _extract_source_name(feed_url)

                        events.append({
                            'date': pub_date[:10],
                            'country': '',
                            'event_type': event_type,
                            'description': title,
                            'source_name': source_name,
                            'source_url': link,
                            'data_source': 'RSS',
                            'sentiment': round(float(sentiment), 2) if sentiment else None,
                        })

                    sources_count['RSS'] = len(events)
            except Exception as e:
                logger.warning(f"[recent-news] DB query error: {e}")

        events = events[:limit]

        result = {
            'success': True,
            'events': events,
            'total': len(events),
            'period_hours': hours,
            'sources': sources_count,
        }
        if events:
            _sec_redis_set(_redis_key, result, 1800)
        return jsonify(result)

    except Exception as e:
        logger.error(f"Erreur recent-news: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


def _classify_article_event_type(title):
    """Classifie un article en type d'événement depuis son titre."""
    t = title.lower()
    if any(k in t for k in ('attack', 'attaque', 'bombing', 'bombardement', 'airstrike', 'frappe', 'explosion', 'missile', 'drone')):
        return 'Armed Attack'
    if any(k in t for k in ('killed', 'tué', 'dead', 'mort', 'casualties', 'victimes', 'genocide', 'génocide', 'massacre')):
        return 'Casualties'
    if any(k in t for k in ('terrorism', 'terrorisme', 'attentat', 'jihadist', 'djihadiste')):
        return 'Terrorism'
    if any(k in t for k in ('protest', 'manifestation', 'riot', 'émeute', 'uprising', 'soulèvement')):
        return 'Protest'
    if any(k in t for k in ('sanction', 'embargo', 'ban')):
        return 'Sanctions'
    if any(k in t for k in ('refugee', 'réfugiés', 'displaced', 'déplacés', 'humanitarian', 'humanitaire', 'famine')):
        return 'Humanitarian'
    if any(k in t for k in ('crisis', 'crise', 'escalation', 'escalade', 'tension')):
        return 'Crisis'
    return 'Conflict'


def _extract_source_name(feed_url):
    """Extrait un nom de source lisible depuis l'URL du feed RSS."""
    if not feed_url:
        return 'RSS'
    try:
        from urllib.parse import urlparse
        host = urlparse(feed_url).hostname or ''
        # Nettoyer : retirer www., .com, .fr, etc.
        host = host.replace('www.', '').replace('feeds.', '').replace('rss.', '')
        # Garder le domaine principal
        parts = host.split('.')
        if len(parts) >= 2:
            return parts[-2].capitalize()
        return host.capitalize() if host else 'RSS'
    except Exception:
        return 'RSS'


@security_bp.route('/api/acled/countries')
def get_acled_countries():
    """
    Retourne la liste dynamique des pays détectés dans les sources de conflits.
    Alimente le sélecteur pays de l'onglet ACLED côté frontend.
    """
    try:
        countries_data = {}  # {code: {name, count, sources}}

        # Source 0 : ACLED via HDX (données officielles, gratuites, sans auth)
        if acled_hdx_connector:
            try:
                from .acled_hdx_connector import HOTSPOT_COUNTRIES
                # Utiliser le cache si disponible, sinon la liste statique avec count=0
                hdx_cache = acled_hdx_connector._cache
                for country_name in HOTSPOT_COUNTRIES.keys():
                    # Clé courte pour le sélecteur (max 8 chars)
                    key = country_name.upper().replace(' ', '_')[:8]
                    if key not in countries_data:
                        countries_data[key] = {'name': country_name, 'count': 0, 'sources': set()}
                    # Si données en cache, récupérer le total des events
                    if country_name in hdx_cache:
                        rows = hdx_cache[country_name]['data']
                        total_events = sum(int(r.get('Events', 0) or 0) for r in rows)
                        countries_data[key]['count'] += total_events
                    countries_data[key]['sources'].add('ACLED/HDX')
            except Exception as e:
                logger.debug(f"[countries] HDX error: {e}")

        # Source 1 : ConflictService (UCDP / agrégateur)
        if conflict_service and conflict_service.is_available():
            try:
                summary = conflict_service.get_security_summary(days=90)
                for entry in summary.get('top_countries', []):
                    c = entry.get('country', '')
                    if c and c != 'Unknown':
                        key = c.upper().replace(' ', '_')[:8]
                        if key not in countries_data:
                            countries_data[key] = {'name': c, 'count': 0, 'sources': set()}
                        countries_data[key]['count'] += entry.get('count', 1)
                        countries_data[key]['sources'].add('UCDP')
            except Exception as e:
                logger.debug(f"[countries] UCDP error: {e}")

        # Source 2 : GDELT incidents récents
        if _get_gdelt_structured():
            try:
                gdelt_result = _get_gdelt_structured().get_security_summary(days=14)
                for inc in gdelt_result.get('incidents', []):
                    for c in inc.get('countries', []):
                        if c and c != 'Unknown':
                            key = c.upper().replace(' ', '_')[:8]
                            if key not in countries_data:
                                countries_data[key] = {'name': c, 'count': 0, 'sources': set()}
                            countries_data[key]['count'] += 1
                            countries_data[key]['sources'].add('GDELT')
            except Exception as e:
                logger.debug(f"[countries] GDELT error: {e}")

        # Source 3 : ConflictRSSAnalyzer
        if conflict_rss_analyzer:
            try:
                rss_result = conflict_rss_analyzer.extract_conflict_events(days=14)
                for ev in rss_result.get('events', []):
                    c = ev.get('country', '')
                    if c and c != 'Unknown':
                        key = c.upper().replace(' ', '_')[:8]
                        if key not in countries_data:
                            countries_data[key] = {'name': c, 'count': 0, 'sources': set()}
                        countries_data[key]['count'] += 1
                        countries_data[key]['sources'].add('RSS')
                # Hotspots RSS
                for hs in rss_result.get('hotspots', []):
                    c = hs.get('country', '')
                    if c and c != 'Unknown':
                        key = c.upper().replace(' ', '_')[:8]
                        if key not in countries_data:
                            countries_data[key] = {'name': c, 'count': 0, 'sources': set()}
                        countries_data[key]['count'] += hs.get('article_count', 1)
                        countries_data[key]['sources'].add('RSS')
            except Exception as e:
                logger.debug(f"[countries] RSS error: {e}")

        # Trier par count décroissant, convertir sets en listes
        result_list = []
        for key, data in sorted(countries_data.items(), key=lambda x: x[1]['count'], reverse=True):
            result_list.append({
                'code': key,
                'name': data['name'],
                'count': data['count'],
                'sources': list(data['sources']),
            })

        # Fallback si aucune donnée dynamique : liste minimale hardcodée
        if not result_list:
            result_list = [
                {'code': 'UKR', 'name': 'Ukraine', 'count': 0, 'sources': []},
                {'code': 'SYR', 'name': 'Syria', 'count': 0, 'sources': []},
                {'code': 'PSE', 'name': 'Palestine', 'count': 0, 'sources': []},
                {'code': 'SDN', 'name': 'Sudan', 'count': 0, 'sources': []},
                {'code': 'MMR', 'name': 'Myanmar', 'count': 0, 'sources': []},
                {'code': 'YEM', 'name': 'Yemen', 'count': 0, 'sources': []},
            ]

        return jsonify({'success': True, 'countries': result_list, 'total': len(result_list)})

    except Exception as e:
        logger.error(f"Erreur get_acled_countries: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e), 'countries': []}), 500


def _classify_gdelt_event_type(category: str) -> str:
    """Convertit une catégorie GDELT en type d'événement lisible."""
    mapping = {
        'terrorism': 'Explosions/Remote violence',
        'conflict': 'Battles',
        'protest': 'Protests',
        'cyber': 'Strategic developments',
        'political': 'Strategic developments',
    }
    return mapping.get(category, 'Battles')


@security_bp.route('/api/acled/hotspots')
def get_acled_hotspots():
    """Identifie les zones de forte activité sécuritaire - Utilise ConflictService (UCDP) en priorité"""
    try:
        days = int(request.args.get('days', 7))
        min_events = int(request.args.get('min_events', 5))

        # Priorité 1: ConflictService (UCDP - gratuit)
        if conflict_service and conflict_service.is_available():
            hotspots = conflict_service.get_hotspots(days=days, min_events=min_events)
            if hotspots:
                return jsonify({
                    'success': True,
                    'hotspots': hotspots,
                    'count': len(hotspots),
                    'period_days': days,
                    'source': 'UCDP (ConflictService)'
                })

        # Priorité 2: ACLED connectors
        connector = acled_archive_connector or acled_connector
        if connector:
            try:
                hotspots = connector.get_hotspots(days=days, min_events=min_events)
                if hotspots:
                    return jsonify({
                        'success': True,
                        'hotspots': hotspots,
                        'count': len(hotspots),
                        'period_days': days,
                        'source': 'ACLED Archive' if connector == acled_archive_connector else 'ACLED API'
                    })
            except Exception:
                pass

        # Fallback: hotspots statiques basés sur conflits actifs connus
        hotspots_static = [
            {'country': 'Ukraine', 'iso3': 'UKR', 'latitude': 49.0, 'longitude': 32.0,
             'event_count': 150, 'fatalities': None, 'intensity': 'very_high',
             'dominant_type': 'Battles', 'source': 'Données statiques 2026'},
            {'country': 'Palestine', 'iso3': 'PSE', 'latitude': 31.5, 'longitude': 34.4,
             'event_count': 80, 'fatalities': None, 'intensity': 'very_high',
             'dominant_type': 'Battles', 'source': 'Données statiques 2026'},
            {'country': 'Soudan', 'iso3': 'SDN', 'latitude': 15.5, 'longitude': 32.5,
             'event_count': 60, 'fatalities': None, 'intensity': 'high',
             'dominant_type': 'Battles', 'source': 'Données statiques 2026'},
            {'country': 'Myanmar', 'iso3': 'MMR', 'latitude': 21.9, 'longitude': 95.9,
             'event_count': 45, 'fatalities': None, 'intensity': 'high',
             'dominant_type': 'Battles', 'source': 'Données statiques 2026'},
            {'country': 'RD Congo', 'iso3': 'COD', 'latitude': -4.0, 'longitude': 21.8,
             'event_count': 35, 'fatalities': None, 'intensity': 'high',
             'dominant_type': 'Battles', 'source': 'Données statiques 2026'},
            {'country': 'Mali', 'iso3': 'MLI', 'latitude': 17.5, 'longitude': -4.0,
             'event_count': 25, 'fatalities': None, 'intensity': 'medium',
             'dominant_type': 'Explosions/Remote violence', 'source': 'Données statiques 2026'},
            {'country': 'Somalie', 'iso3': 'SOM', 'latitude': 5.1, 'longitude': 46.2,
             'event_count': 20, 'fatalities': None, 'intensity': 'medium',
             'dominant_type': 'Explosions/Remote violence', 'source': 'Données statiques 2026'},
        ]
        return jsonify({
            'success': True,
            'hotspots': hotspots_static,
            'count': len(hotspots_static),
            'period_days': days,
            'source': 'Données statiques 2026',
            'note': 'UCDP/ACLED temporairement indisponibles — zones identifiées basées sur sources publiques'
        })

    except Exception as e:
        logger.error(f"Erreur conflict hotspots: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


# ============================================================================
# GLOBAL INCIDENT MAP - TERRORISME & CYBERATTAQUES
# ============================================================================

@security_bp.route('/api/incidents/recent')
def get_recent_incidents():
    """Cache-only — lit sec:threats:cve (Celery refresh_cve_threats, cycle 4h) + données statiques"""
    try:
        # Cache Redis first — PAS d'appel CISA live
        cisa = []
        cached_cve = _sec_redis_get('sec:threats:cve')
        if cached_cve and cached_cve.get('data'):
            cisa = cached_cve['data'][:5]

        terror = _get_static_terrorism_incidents()
        tensions = _get_static_political_tensions()[:3]
        incidents = (
            [{'date': c.get('premiere_observation', ''), 'type': 'cyber', 'title': c['menace'],
              'description': c.get('description', ''), 'severity': c['severite'], 'source': 'CISA KEV'} for c in cisa]
            + [{'date': t['date'], 'type': 'terrorism', 'title': t['title'],
                'description': t['description'], 'severity': t['severity'], 'country': t['country'], 'source': t['source']} for t in terror]
            + [{'date': ten['date'], 'type': 'political', 'title': ten['title'],
                'description': ten['description'], 'severity': 'medium', 'source': ten['source']} for ten in tensions]
        )
        return jsonify({
            'success': True,
            'incidents': incidents,
            'count': len(incidents),
            'source': 'CISA KEV (cache Redis) + Données statiques 2026',
            'note': 'GDELT temporairement indisponible'
        })

    except Exception as e:
        logger.error(f"Erreur incidents récents: {e}")
        return jsonify({'success': True, 'incidents': _get_static_terrorism_incidents(),
                        'count': len(_get_static_terrorism_incidents()), 'source': 'Données statiques 2026'})


@security_bp.route('/api/incidents/terrorism')
def get_terrorism_incidents():
    """Récupère les données sur le terrorisme (données statiques 2026 + GDELT si disponible)"""
    try:
        incidents = _get_static_terrorism_incidents()
        return jsonify({
            'success': True,
            'incidents': incidents,
            'count': len(incidents),
            'source': 'Données statiques 2026',
            'note': 'Source GDELT temporairement indisponible — données actualisées manuellement'
        })

    except Exception as e:
        logger.error(f"Erreur terrorism data: {e}")
        return jsonify({'success': True, 'incidents': _get_static_terrorism_incidents(),
                        'count': len(_get_static_terrorism_incidents()), 'source': 'Données statiques 2026'})


@security_bp.route('/api/incidents/cyber')
def get_cyber_incidents():
    """Cache-only — lit sec:threats:cve (Celery refresh_cve_threats, cycle 4h)"""
    try:
        cached_cve = _sec_redis_get('sec:threats:cve')
        if cached_cve and cached_cve.get('data'):
            cisa_threats = cached_cve['data'][:20]
            return jsonify({
                'success': True,
                'cyber_attacks': cisa_threats,
                'count': len(cisa_threats),
                'source': 'CISA KEV (cache Redis)',
                'note': 'Catalogue officiel CISA des vulnérabilités exploitées activement'
            })
        return jsonify({
            'success': True,
            'cyber_attacks': [],
            'count': 0,
            'status': 'warming',
            'message': 'Données en cours de calcul — rechargez dans quelques minutes'
        })

    except Exception as e:
        logger.error(f"Erreur cyber attacks: {e}")
        return jsonify({'success': True, 'cyber_attacks': [], 'count': 0, 'source': 'Cache indisponible'})


@security_bp.route('/api/incidents/political-tensions')
def get_political_tensions_data():
    """Récupère les données sur les tensions politiques (données statiques 2026)"""
    try:
        tensions = _get_static_political_tensions()
        return jsonify({
            'success': True,
            'tensions': tensions,
            'count': len(tensions),
            'source': 'Données statiques 2026',
            'note': 'Source GDELT temporairement indisponible — tensions majeures actualisées'
        })

    except Exception as e:
        logger.error(f"Erreur political tensions: {e}")
        return jsonify({'success': True, 'tensions': _get_static_political_tensions(),
                        'count': len(_get_static_political_tensions()), 'source': 'Données statiques 2026'})


@security_bp.route('/api/incidents/security-summary')
def get_security_summary_data():
    """Résumé global de la situation sécuritaire (GDELT live → fallback statique + CISA KEV)"""
    try:
        # Priorité : incident_connector (GDELT live)
        if _get_gdelt_structured():
            try:
                gdelt_result = _get_gdelt_structured().get_security_summary(days=7)
                if gdelt_result.get('success'):
                    logger.info("[INCIDENTS] Données GDELT live utilisées")
                    return jsonify(gdelt_result)
            except Exception as gdelt_err:
                logger.warning(f"[INCIDENTS] GDELT fallback: {gdelt_err}")

        # Fallback : données statiques + CISA KEV (cache Redis — PAS d'appel live)
        conflicts = _get_static_active_conflicts()
        terrorism = _get_static_terrorism_incidents()
        tensions = _get_static_political_tensions()
        cisa = []
        cached_cve = _sec_redis_get('sec:threats:cve')
        if cached_cve and cached_cve.get('data'):
            cisa = cached_cve['data'][:5]
        return jsonify({
            'success': True,
            'global_security_status': {
                'overall_threat_level': 'high',
                'terrorism_threat': 'high' if len(terrorism) > 5 else 'medium',
                'cyber_threat': 'high' if len(cisa) > 3 else 'medium',
                'political_stability': 'low'
            },
            'statistics': {
                'total_incidents_tracked': len(conflicts) + len(terrorism) + len(tensions),
                'high_priority_threats': len(cisa),
                'terrorism_incidents': len(terrorism),
                'cyber_incidents': len(cisa),
                'political_incidents': len(tensions),
                'countries_affected': len(set(
                    [c.get('country', '') for c in conflicts] +
                    [t.get('pays', '') for t in terrorism]
                ))
            },
            'maps': {
                'global_incidents': 'https://www.globalincidentmap.com/',
                'terrorism': 'https://www.globalincidentmap.com/home.php'
            },
            'source': 'Données statiques 2026 + CISA KEV (cache Redis)'
        })

    except Exception as e:
        logger.error(f"Erreur security summary: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/incidents/maps')
def get_incident_maps():
    """Récupère les infos pour embed des cartes Global Incident Map"""
    try:
        return jsonify({
            'success': True,
            'maps': [],
            'note': 'Global Incident Map temporairement indisponible'
        })

    except Exception as e:
        logger.error(f"Erreur maps info: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


# ============================================================================
# ALIENVAULT OTX - THREAT INTELLIGENCE
# ============================================================================

@security_bp.route('/api/otx/pulses')
def get_otx_pulses():
    """Récupère les pulses (collections de menaces) depuis AlienVault OTX"""
    try:
        if not request.args.get('force_refresh', 'false').lower() == 'true':
            _cached = _sec_redis_get('sec:otx:data')
            if _cached and _cached.get('sections', {}).get('pulses'):
                return jsonify(_cached['sections']['pulses'])

        if alienvault_connector:
            days = int(request.args.get('days', 7))
            limit = int(request.args.get('limit', 50))
            result = alienvault_connector.get_subscribed_pulses(limit=limit, days=days)
            return jsonify(result)

        return jsonify({
            'success': False,
            'error': 'AlienVault OTX connector not available'
        }), 503

    except Exception as e:
        logger.error(f"Erreur OTX pulses: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/otx/search')
def search_otx_pulses():
    """Recherche dans les pulses AlienVault OTX"""
    try:
        if alienvault_connector:
            query = request.args.get('q', 'malware')
            limit = int(request.args.get('limit', 20))
            result = alienvault_connector.search_pulses(query=query, limit=limit)
            return jsonify(result)

        return jsonify({
            'success': False,
            'error': 'AlienVault OTX connector not available'
        }), 503

    except Exception as e:
        logger.error(f"Erreur OTX search: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/otx/threats')
def get_otx_threats():
    """Récupère les menaces récentes depuis AlienVault OTX"""
    try:
        if not request.args.get('force_refresh', 'false').lower() == 'true':
            _cached = _sec_redis_get('sec:otx:data')
            if _cached and _cached.get('sections', {}).get('threats'):
                return jsonify(_cached['sections']['threats'])

        if alienvault_connector:
            days = int(request.args.get('days', 7))
            limit = int(request.args.get('limit', 50))
            result = alienvault_connector.get_recent_threats(days=days, limit=limit)
            return jsonify(result)

        return jsonify({
            'success': False,
            'error': 'AlienVault OTX connector not available'
        }), 503

    except Exception as e:
        logger.error(f"Erreur OTX threats: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/otx/summary')
def get_otx_summary():
    """Récupère un résumé des menaces depuis AlienVault OTX"""
    try:
        if not request.args.get('force_refresh', 'false').lower() == 'true':
            _cached = _sec_redis_get('sec:otx:data')
            if _cached and _cached.get('sections', {}).get('summary'):
                return jsonify(_cached['sections']['summary'])

        if alienvault_connector:
            result = alienvault_connector.get_threat_summary()
            return jsonify(result)

        return jsonify({
            'success': False,
            'error': 'AlienVault OTX connector not available'
        }), 503

    except Exception as e:
        logger.error(f"Erreur OTX summary: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/otx/check-ioc')
def check_otx_ioc():
    """Vérifie si un IOC (IP, domaine, hash, etc.) est connu comme malveillant"""
    try:
        if alienvault_connector:
            ioc = request.args.get('ioc', '')
            ioc_type = request.args.get('type', 'auto')

            if not ioc:
                return jsonify({
                    'success': False,
                    'error': 'Paramètre "ioc" requis'
                }), 400

            result = alienvault_connector.check_ioc(ioc=ioc, ioc_type=ioc_type)
            return jsonify(result)

        return jsonify({
            'success': False,
            'error': 'AlienVault OTX connector not available'
        }), 503

    except Exception as e:
        logger.error(f"Erreur OTX check IOC: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/otx/indicator/<indicator_type>/<path:indicator>')
def get_otx_indicator_details(indicator_type, indicator):
    """Récupère les détails d'un indicateur spécifique"""
    try:
        if alienvault_connector:
            result = alienvault_connector.get_indicator_details(
                indicator_type=indicator_type,
                indicator=indicator
            )
            return jsonify(result)

        return jsonify({
            'success': False,
            'error': 'AlienVault OTX connector not available'
        }), 503

    except Exception as e:
        logger.error(f"Erreur OTX indicator details: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/otx/verify-key')
def verify_otx_api_key():
    """Vérifie si la clé API AlienVault OTX est valide"""
    try:
        if alienvault_connector:
            result = alienvault_connector.verify_api_key()
            return jsonify(result)

        return jsonify({
            'success': False,
            'error': 'AlienVault OTX connector not available'
        }), 503

    except Exception as e:
        logger.error(f"Erreur OTX verify key: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


# ============================================================================
# OPENSANCTIONS - SANCTIONS, PEPS, CRIME
# ============================================================================

@security_bp.route('/api/opensanctions/search')
def opensanctions_search():
    """Recherche d'entites dans OpenSanctions"""
    try:
        if opensanctions_connector:
            query = request.args.get('q', '')
            dataset = request.args.get('dataset', 'default')
            schema = request.args.get('schema')
            countries = request.args.get('countries', '').split(',') if request.args.get('countries') else None
            limit = int(request.args.get('limit', 50))

            if not query:
                return jsonify({'success': False, 'error': 'Parametre q requis'}), 400

            result = opensanctions_connector.search_entities(
                query=query, dataset=dataset, schema=schema,
                countries=countries, limit=limit
            )
            return jsonify(result)

        # Retourner des données offline au lieu de 503
        offline_data = {
            'success': True,
            'offline': True,
            'message': 'OpenSanctions connector non disponible - données de référence',
            'sanctioned_countries': [
                {'country_code': code, 'country_name': info['name'],
                 'sanctions_regimes': info['sanctions_regimes'], 'regime_count': len(info['sanctions_regimes'])}
                for code, info in (OpenSanctionsConnector.OFFLINE_SANCTIONED_COUNTRIES if 'OpenSanctionsConnector' in dir() else {}).items()
            ],
            'total_sanctioned_countries': len(OpenSanctionsConnector.OFFLINE_SANCTIONED_COUNTRIES if 'OpenSanctionsConnector' in dir() else {}),
            'results': [],
            'total': 0,
            'datasets': [],
            'entities': [],
            'peps': [],
            'is_hit': False,
            'match_count': 0,
            'matches': [],
            'entity': None
        }
        return jsonify(offline_data)
    except Exception as e:
        logger.error(f"Erreur OpenSanctions search: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/opensanctions/match', methods=['POST'])
def opensanctions_match():
    """Matching d'entite pour screening KYC/AML"""
    try:
        if opensanctions_connector:
            data = request.get_json() or {}
            name = data.get('name', request.args.get('name', ''))
            dataset = data.get('dataset', request.args.get('dataset', 'default'))
            schema = data.get('schema', request.args.get('schema', 'Person'))
            birth_date = data.get('birth_date')
            nationality = data.get('nationality')
            threshold = float(data.get('threshold', 0.7))

            if not name:
                return jsonify({'success': False, 'error': 'Parametre name requis'}), 400

            result = opensanctions_connector.match_entity(
                name=name, dataset=dataset, schema=schema,
                birth_date=birth_date, nationality=nationality, threshold=threshold
            )
            return jsonify(result)

        # Retourner des données offline au lieu de 503
        offline_data = {
            'success': True,
            'offline': True,
            'message': 'OpenSanctions connector non disponible - données de référence',
            'sanctioned_countries': [
                {'country_code': code, 'country_name': info['name'],
                 'sanctions_regimes': info['sanctions_regimes'], 'regime_count': len(info['sanctions_regimes'])}
                for code, info in (OpenSanctionsConnector.OFFLINE_SANCTIONED_COUNTRIES if 'OpenSanctionsConnector' in dir() else {}).items()
            ],
            'total_sanctioned_countries': len(OpenSanctionsConnector.OFFLINE_SANCTIONED_COUNTRIES if 'OpenSanctionsConnector' in dir() else {}),
            'results': [],
            'total': 0,
            'datasets': [],
            'entities': [],
            'peps': [],
            'is_hit': False,
            'match_count': 0,
            'matches': [],
            'entity': None
        }
        return jsonify(offline_data)
    except Exception as e:
        logger.error(f"Erreur OpenSanctions match: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/opensanctions/sanctions/<country_code>')
def opensanctions_sanctions_country(country_code):
    """Entites sanctionnees pour un pays"""
    try:
        if opensanctions_connector:
            limit = int(request.args.get('limit', 100))
            result = opensanctions_connector.get_sanctions_by_country(country_code, limit=limit)
            return jsonify(result)

        # Retourner des données offline au lieu de 503
        offline_data = {
            'success': True,
            'offline': True,
            'message': 'OpenSanctions connector non disponible - données de référence',
            'sanctioned_countries': [
                {'country_code': code, 'country_name': info['name'],
                 'sanctions_regimes': info['sanctions_regimes'], 'regime_count': len(info['sanctions_regimes'])}
                for code, info in (OpenSanctionsConnector.OFFLINE_SANCTIONED_COUNTRIES if 'OpenSanctionsConnector' in dir() else {}).items()
            ],
            'total_sanctioned_countries': len(OpenSanctionsConnector.OFFLINE_SANCTIONED_COUNTRIES if 'OpenSanctionsConnector' in dir() else {}),
            'results': [],
            'total': 0,
            'datasets': [],
            'entities': [],
            'peps': [],
            'is_hit': False,
            'match_count': 0,
            'matches': [],
            'entity': None
        }
        return jsonify(offline_data)
    except Exception as e:
        logger.error(f"Erreur OpenSanctions sanctions: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/opensanctions/peps/<country_code>')
def opensanctions_peps_country(country_code):
    """Personnes politiquement exposees pour un pays"""
    try:
        if opensanctions_connector:
            limit = int(request.args.get('limit', 100))
            result = opensanctions_connector.get_peps_by_country(country_code, limit=limit)
            return jsonify(result)

        # Retourner des données offline au lieu de 503
        offline_data = {
            'success': True,
            'offline': True,
            'message': 'OpenSanctions connector non disponible - données de référence',
            'sanctioned_countries': [
                {'country_code': code, 'country_name': info['name'],
                 'sanctions_regimes': info['sanctions_regimes'], 'regime_count': len(info['sanctions_regimes'])}
                for code, info in (OpenSanctionsConnector.OFFLINE_SANCTIONED_COUNTRIES if 'OpenSanctionsConnector' in dir() else {}).items()
            ],
            'total_sanctioned_countries': len(OpenSanctionsConnector.OFFLINE_SANCTIONED_COUNTRIES if 'OpenSanctionsConnector' in dir() else {}),
            'results': [],
            'total': 0,
            'datasets': [],
            'entities': [],
            'peps': [],
            'is_hit': False,
            'match_count': 0,
            'matches': [],
            'entity': None
        }
        return jsonify(offline_data)
    except Exception as e:
        logger.error(f"Erreur OpenSanctions PEPs: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/opensanctions/crime')
def opensanctions_crime():
    """Entites criminelles (mafias, cartels, trafiquants)"""
    try:
        if opensanctions_connector:
            countries = request.args.get('countries', '').split(',') if request.args.get('countries') else None
            limit = int(request.args.get('limit', 100))
            result = opensanctions_connector.get_crime_entities(countries=countries, limit=limit)
            return jsonify(result)

        # Retourner des données offline au lieu de 503
        offline_data = {
            'success': True,
            'offline': True,
            'message': 'OpenSanctions connector non disponible - données de référence',
            'sanctioned_countries': [
                {'country_code': code, 'country_name': info['name'],
                 'sanctions_regimes': info['sanctions_regimes'], 'regime_count': len(info['sanctions_regimes'])}
                for code, info in (OpenSanctionsConnector.OFFLINE_SANCTIONED_COUNTRIES if 'OpenSanctionsConnector' in dir() else {}).items()
            ],
            'total_sanctioned_countries': len(OpenSanctionsConnector.OFFLINE_SANCTIONED_COUNTRIES if 'OpenSanctionsConnector' in dir() else {}),
            'results': [],
            'total': 0,
            'datasets': [],
            'entities': [],
            'peps': [],
            'is_hit': False,
            'match_count': 0,
            'matches': [],
            'entity': None
        }
        return jsonify(offline_data)
    except Exception as e:
        logger.error(f"Erreur OpenSanctions crime: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/opensanctions/entity/<entity_id>')
def opensanctions_entity(entity_id):
    """Details d'une entite specifique"""
    try:
        if opensanctions_connector:
            result = opensanctions_connector.get_entity(entity_id)
            return jsonify(result)

        # Retourner des données offline au lieu de 503
        offline_data = {
            'success': True,
            'offline': True,
            'message': 'OpenSanctions connector non disponible - données de référence',
            'sanctioned_countries': [
                {'country_code': code, 'country_name': info['name'],
                 'sanctions_regimes': info['sanctions_regimes'], 'regime_count': len(info['sanctions_regimes'])}
                for code, info in (OpenSanctionsConnector.OFFLINE_SANCTIONED_COUNTRIES if 'OpenSanctionsConnector' in dir() else {}).items()
            ],
            'total_sanctioned_countries': len(OpenSanctionsConnector.OFFLINE_SANCTIONED_COUNTRIES if 'OpenSanctionsConnector' in dir() else {}),
            'results': [],
            'total': 0,
            'datasets': [],
            'entities': [],
            'peps': [],
            'is_hit': False,
            'match_count': 0,
            'matches': [],
            'entity': None
        }
        return jsonify(offline_data)
    except Exception as e:
        logger.error(f"Erreur OpenSanctions entity: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/opensanctions/catalog')
def opensanctions_catalog():
    """Catalogue des datasets disponibles"""
    try:
        if opensanctions_connector:
            result = opensanctions_connector.get_catalog()
            return jsonify(result)

        # Retourner des données offline au lieu de 503
        offline_data = {
            'success': True,
            'offline': True,
            'message': 'OpenSanctions connector non disponible - données de référence',
            'sanctioned_countries': [
                {'country_code': code, 'country_name': info['name'],
                 'sanctions_regimes': info['sanctions_regimes'], 'regime_count': len(info['sanctions_regimes'])}
                for code, info in (OpenSanctionsConnector.OFFLINE_SANCTIONED_COUNTRIES if 'OpenSanctionsConnector' in dir() else {}).items()
            ],
            'total_sanctioned_countries': len(OpenSanctionsConnector.OFFLINE_SANCTIONED_COUNTRIES if 'OpenSanctionsConnector' in dir() else {}),
            'results': [],
            'total': 0,
            'datasets': [],
            'entities': [],
            'peps': [],
            'is_hit': False,
            'match_count': 0,
            'matches': [],
            'entity': None
        }
        return jsonify(offline_data)
    except Exception as e:
        logger.error(f"Erreur OpenSanctions catalog: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/opensanctions/summary')
def opensanctions_summary():
    """Resume global des sanctions"""
    try:
        if opensanctions_connector:
            result = opensanctions_connector.get_sanctions_summary()
            return jsonify(result)

        # Retourner des données offline au lieu de 503
        offline_data = {
            'success': True,
            'offline': True,
            'message': 'OpenSanctions connector non disponible - données de référence',
            'sanctioned_countries': [
                {'country_code': code, 'country_name': info['name'],
                 'sanctions_regimes': info['sanctions_regimes'], 'regime_count': len(info['sanctions_regimes'])}
                for code, info in (OpenSanctionsConnector.OFFLINE_SANCTIONED_COUNTRIES if 'OpenSanctionsConnector' in dir() else {}).items()
            ],
            'total_sanctioned_countries': len(OpenSanctionsConnector.OFFLINE_SANCTIONED_COUNTRIES if 'OpenSanctionsConnector' in dir() else {}),
            'results': [],
            'total': 0,
            'datasets': [],
            'entities': [],
            'peps': [],
            'is_hit': False,
            'match_count': 0,
            'matches': [],
            'entity': None
        }
        return jsonify(offline_data)
    except Exception as e:
        logger.error(f"Erreur OpenSanctions summary: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


# ============================================================================
# ROUTE GLOBALE - DASHBOARD COMPLET
# ============================================================================

@security_bp.route('/api/complete-dashboard')
def get_complete_dashboard():
    """
    Récupère TOUTES les données pour le dashboard complet:
    - Sanctions (plugin newarchi)
    - Corruption (plugin newarchi)
    - Threats (plugin newarchi)
    - Crises & Conflits (UN OCHA/HDX)
    - Incidents de sécurité (Global Incident Map)
    """
    try:
        dashboard = {
            'success': True,
            'timestamp': datetime.now().isoformat(),
            'sources': [],
            'data': {}
        }

        # Sanctions
        sanctions_result = get_consolidated_sanctions_data()
        if sanctions_result.get('success'):
            sanctions_data = sanctions_result.get('data', [])
            dashboard['data']['sanctions'] = {
                'count': len(sanctions_data),
                'data': sanctions_data[:10],
                'metrics': sanctions_result.get('metrics', {})
            }
            # Ajouter les sources actives
            sources = sanctions_result.get('sources', [])
            if sources:
                dashboard['sources'].append(f"Sanctions: {', '.join(sources)}")
            else:
                dashboard['sources'].append('Sanctions (fallback)')

        # Corruption
        if corruption_plugin:
            corruption_result = corruption_plugin.run()
            if corruption_result.get('status') == 'success':
                corruption_all = corruption_result.get('data', [])
                dashboard['data']['corruption'] = {
                    'count': len(corruption_all),
                    'data': corruption_all,
                    'metrics': corruption_result.get('metrics', {}),
                    'top_10': corruption_all[:10],
                    'bottom_10': corruption_all[-10:] if len(corruption_all) > 10 else corruption_all
                }
                dashboard['sources'].append('Transparency International / FATF')

        # Threats
        if threat_plugin:
            threat_result = threat_plugin.run()
            if threat_result.get('status') == 'success':
                dashboard['data']['threats'] = {
                    'count': len(threat_result.get('data', [])),
                    'data': threat_result.get('data', [])[:10],
                    'metrics': threat_result.get('metrics', {})
                }
                dashboard['sources'].append('AlienVault OTX / CVE Database')

        # UN OCHA/HDX - Crises
        if ocha_connector:
            try:
                ocha_summary = ocha_connector.get_summary()
                if ocha_summary.get('success'):
                    dashboard['data']['humanitarian'] = {
                        'statistics': ocha_summary.get('statistics', {}),
                        'latest_updates': ocha_summary.get('latest_updates', [])[:5]
                    }
                    dashboard['sources'].append('UN OCHA / HDX')
            except Exception as e:
                logger.warning(f"OCHA data unavailable: {e}")

        # ── Incidents GDELT + Conflits UCDP — soumis en parallèle ──────────────
        # Pattern shutdown(wait=False) : les threads continuent en arrière-plan
        # si timeout; le cache TTL=1800s sera chaud pour la prochaine requête.
        _executor = concurrent.futures.ThreadPoolExecutor(max_workers=2)
        _gdelt = _get_gdelt_structured()
        _fut_gdelt = _executor.submit(_gdelt.get_security_summary, 7) \
            if _gdelt else None
        _fut_ucdp  = _executor.submit(conflict_service.get_security_summary, 30) \
            if conflict_service else None

        # ── GDELT — Incidents globaux ─────────────────────────────────────────
        try:
            incident_summary = _fut_gdelt.result(timeout=22) if _fut_gdelt else None
            if incident_summary and incident_summary.get('success') \
                    and incident_summary.get('statistics', {}).get('total_incidents_tracked', 0) > 0:
                gs = incident_summary.get('global_security_status', {})
                st = incident_summary.get('statistics', {})
                dashboard['data']['security_incidents'] = {
                    'global_security_status': gs,
                    'statistics': {
                        'total_events_tracked': st.get('total_incidents_tracked', 0),
                        'high_priority_threats': st.get('terrorism_incidents', 0),
                        'cyber_incidents':       st.get('cyber_incidents', 0),
                        'terrorism_incidents':   st.get('terrorism_incidents', 0)
                    },
                    'maps': incident_summary.get('maps', {
                        'global_incidents': 'https://www.globalincidentmap.com/',
                        'terrorism': 'https://www.globalincidentmap.com/home.php'
                    }),
                    'period_days': 7
                }
                dashboard['sources'].append('GDELT Project API')
            else:
                raise ValueError("GDELT vide ou échec")
        except Exception as e_gdelt:
            logger.warning(f"[GDELT] Fallback CISA KEV: {e_gdelt}")
            try:
                cisa_items    = _fetch_cisa_kev_live(limit=10)
                static_terror = _get_static_terrorism_incidents()
                total_tracked = len(cisa_items) + len(static_terror)
                dashboard['data']['security_incidents'] = {
                    'global_security_status': {
                        'overall_threat_level': 'high' if total_tracked > 10 else 'medium',
                        'cyber_threat': 'high',
                        'terrorism_threat': 'high',
                        'political_stability': 'medium'
                    },
                    'statistics': {
                        'total_events_tracked': total_tracked,
                        'high_priority_threats': len([c for c in cisa_items if c.get('severite') == 'Critical']),
                        'cyber_incidents': len(cisa_items),
                        'terrorism_incidents': len(static_terror)
                    },
                    'maps': {
                        'global_incidents': 'https://www.globalincidentmap.com/',
                        'terrorism': 'https://www.globalincidentmap.com/home.php'
                    }
                }
                dashboard['sources'].append('CISA KEV + Données statiques')
            except Exception:
                pass

        # ── UCDP — Conflits actifs ────────────────────────────────────────────
        try:
            ucdp_summary = _fut_ucdp.result(timeout=5) if _fut_ucdp else None
            if ucdp_summary and ucdp_summary.get('success') and ucdp_summary.get('total_events', 0) > 0:
                top_countries = ucdp_summary.get('top_countries', [])
                dashboard['data']['conflicts'] = {
                    'recent_events': ucdp_summary.get('events_sample', [])[:5],
                    'hotspots': [
                        {'country': c['country'], 'event_count': c.get('count', 1),
                         'severity': 'High' if c.get('count', 0) > 20 else 'Medium'}
                        for c in top_countries[:5]
                    ],
                    'statistics': {
                        'total_events':     ucdp_summary.get('total_events', 0),
                        'total_fatalities': ucdp_summary.get('total_fatalities', 0),
                        'by_type':          ucdp_summary.get('by_type', []),
                        'top_countries':    top_countries[:8]
                    },
                    'source':      ucdp_summary.get('source', 'UCDP'),
                    'period_days': ucdp_summary.get('period_days', 30)
                }
                dashboard['sources'].append('UCDP (Uppsala Conflict Data Program)')
            else:
                raise ValueError("UCDP vide ou non disponible")
        except Exception as e_ucdp:
            logger.warning(f"[UCDP] Fallback statique: {e_ucdp}")
            static_conflicts = _get_static_active_conflicts()
            dashboard['data']['conflicts'] = {
                'recent_events': static_conflicts[:5],
                'hotspots': [
                    {'country': c['country'], 'event_count': 1,
                     'severity': c.get('intensity', 'medium').title(),
                     'lat': c.get('latitude'), 'lng': c.get('longitude')}
                    for c in static_conflicts[:5]
                ],
                'statistics': {
                    'total_events': len(static_conflicts),
                    'total_fatalities': 0,
                    'by_type': [
                        {'type': 'Battles',                    'count': 7},
                        {'type': 'Explosions/Remote violence', 'count': 2},
                        {'type': 'Violence against civilians', 'count': 1}
                    ],
                    'top_countries': [{'country': c['country'], 'count': 1} for c in static_conflicts[:8]]
                },
                'source':      'Données statiques 2026',
                'period_days': 30
            }
            dashboard['sources'].append('Données statiques 2026')

        # Libérer l'executor sans bloquer sur les threads encore en cours
        _executor.shutdown(wait=False)

        logger.info(f"[OK] Complete dashboard: {len(dashboard['sources'])} sources")
        return jsonify(dashboard)

    except Exception as e:
        logger.error(f"Erreur complete dashboard: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

# ============================================================================
# DASHBOARD ANALYTICS API - INTÉGRATION PHASE 1
# ============================================================================

@security_bp.route('/api/analytics/overview')
def get_analytics_overview():
    """Récupère la vue d'ensemble globale du dashboard analytics"""
    try:
        if security_analytics_dashboard:
            overview = security_analytics_dashboard.get_global_overview()
            return jsonify(overview)

        # Fallback : agréger les données des connecteurs directs
        overview = {
            'success': True,
            'available': True,
            'timestamp': datetime.now().isoformat(),
            'source': 'Agrégation connecteurs directs (fallback)',
            'modules': {},
            'global_risk_score': 0,
            'active_sources': 0,
            'total_sources': 7
        }

        active = 0

        # Sanctions
        sanctions_sources = []
        if ofac_connector:
            sanctions_sources.append('OFAC SDN')
            active += 1
        if eu_sanctions_connector:
            sanctions_sources.append('EU Sanctions')
            active += 1
        if un_sanctions_connector:
            sanctions_sources.append('UN CSNU')
            active += 1
        if dg_tresor_connector:
            sanctions_sources.append('DG Trésor')
            active += 1
        overview['modules']['sanctions'] = {
            'status': 'active' if sanctions_sources else 'unavailable',
            'sources': sanctions_sources,
            'source_count': len(sanctions_sources)
        }

        # Corruption
        if cpi_connector or worldbank_corruption_connector or corruption_plugin:
            overview['modules']['corruption'] = {
                'status': 'active',
                'sources': [s for s, c in [('CPI', cpi_connector), ('World Bank', worldbank_corruption_connector), ('Plugin', corruption_plugin)] if c]
            }
            active += 1
        else:
            overview['modules']['corruption'] = {'status': 'fallback', 'sources': ['Données statiques']}

        # Menaces
        if alienvault_connector or threat_plugin:
            overview['modules']['threats'] = {'status': 'active', 'sources': ['CISA KEV', 'NVD'] + (['AlienVault OTX'] if alienvault_connector else [])}
            active += 1
        else:
            overview['modules']['threats'] = {'status': 'fallback', 'sources': ['CISA KEV', 'NVD']}
            active += 1  # CISA/NVD toujours accessibles

        # Conflits
        if ucdp_connector or conflict_service:
            overview['modules']['conflicts'] = {'status': 'active', 'sources': ['UCDP']}
            active += 1
        elif acled_connector:
            overview['modules']['conflicts'] = {'status': 'active', 'sources': ['ACLED']}
            active += 1
        else:
            overview['modules']['conflicts'] = {'status': 'fallback', 'sources': ['Données statiques']}

        overview['active_sources'] = active
        overview['global_risk_score'] = min(100, max(20, 40 + (7 - active) * 10))

        return jsonify(overview)

    except Exception as e:
        logger.error(f"Erreur analytics overview: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/analytics/country-profile/<country_code>')
def get_analytics_country_profile(country_code):
    """Récupère le profil complet d'un pays"""
    try:
        if security_analytics_dashboard:
            profile = security_analytics_dashboard.get_country_profile(country_code)
            return jsonify(profile)
        return jsonify({
            'success': False,
            'error': 'Dashboard analytics non disponible',
            'available': False
        }), 503
    except Exception as e:
        logger.error(f"Erreur country profile {country_code}: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/analytics/top-risks')
def get_analytics_top_risks():
    """Récupère les principaux risques identifiés"""
    try:
        limit = int(request.args.get('limit', 10))
        if security_analytics_dashboard:
            risks = security_analytics_dashboard.get_top_risks(limit=limit)
            return jsonify(risks)
        return jsonify({
            'success': False,
            'error': 'Dashboard analytics non disponible',
            'available': False
        }), 503
    except Exception as e:
        logger.error(f"Erreur top risks: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/analytics/trends')
def get_analytics_trends():
    """Récupère l'analyse des tendances"""
    try:
        months = int(request.args.get('months', 6))
        if security_analytics_dashboard:
            trends = security_analytics_dashboard.get_trends_analysis(months=months)
            return jsonify(trends)
        return jsonify({
            'success': False,
            'error': 'Dashboard analytics non disponible',
            'available': False
        }), 503
    except Exception as e:
        logger.error(f"Erreur trends: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/analytics/report')
def get_analytics_report():
    """Récupère le rapport complet formaté"""
    try:
        if security_analytics_dashboard:
            report = security_analytics_dashboard.generate_comprehensive_report()
            return jsonify({
                'success': True,
                'available': True,
                'timestamp': datetime.now().isoformat(),
                'report': report,
                'length': len(report)
            })
        return jsonify({
            'success': False,
            'error': 'Dashboard analytics non disponible',
            'available': False
        }), 503
    except Exception as e:
        logger.error(f"Erreur report: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/analytics/export')
def get_analytics_export():
    """Exporte toutes les données analytics en JSON"""
    try:
        format_type = request.args.get('format', 'json')
        if security_analytics_dashboard:
            data = security_analytics_dashboard.export_data(format=format_type)
            if format_type == 'json':
                return jsonify({
                    'success': True,
                    'available': True,
                    'timestamp': datetime.now().isoformat(),
                    'format': 'json',
                    'data': json.loads(data)  # Convertit le JSON string en dict
                })
            else:
                return jsonify({
                    'success': True,
                    'available': True,
                    'timestamp': datetime.now().isoformat(),
                    'format': 'dict',
                    'data': data
                })
        return jsonify({
            'success': False,
            'error': 'Dashboard analytics non disponible',
            'available': False
        }), 503
    except Exception as e:
        logger.error(f"Erreur export: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/analytics/health')
def get_analytics_health():
    """Vérifie la santé du dashboard analytics"""
    try:
        if security_analytics_dashboard:
            available = security_analytics_dashboard.is_available()
            return jsonify({
                'success': True,
                'available': available,
                'timestamp': datetime.now().isoformat(),
                'dashboard_health': 'healthy' if available else 'unavailable',
                'connectors_count': len(security_analytics_dashboard.connectors) if hasattr(security_analytics_dashboard, 'connectors') else 0
            })
        return jsonify({
            'success': False,
            'available': False,
            'error': 'Dashboard analytics non initialisé'
        }), 503
    except Exception as e:
        logger.error(f"Erreur health check: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


# ============================================================================
# CACHE MONITORING API - PHASE 2
# ============================================================================

@security_bp.route('/api/cache/stats')
def get_cache_statistics():
    """Récupère les statistiques détaillées du cache"""
    try:
        if cache_monitor:
            stats = cache_monitor.get_cache_statistics()
            return jsonify(stats)
        return jsonify({
            'success': False,
            'available': False,
            'error': 'Cache monitor non disponible'
        }), 503
    except Exception as e:
        logger.error(f"Erreur cache stats: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/cache/health')
def get_cache_health():
    """Récupère l'état de santé du cache"""
    try:
        if cache_monitor:
            health = cache_monitor.get_cache_health()
            return jsonify(health)
        return jsonify({
            'success': False,
            'healthy': False,
            'error': 'Cache monitor non disponible'
        }), 503
    except Exception as e:
        logger.error(f"Erreur cache health: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/cache/source/<source_name>')
def get_cache_source_details(source_name):
    """Récupère les détails d'une source spécifique du cache"""
    try:
        if cache_monitor:
            details = cache_monitor.get_source_details(source_name)
            return jsonify(details)
        return jsonify({
            'success': False,
            'available': False,
            'error': 'Cache monitor non disponible'
        }), 503
    except Exception as e:
        logger.error(f"Erreur cache source details {source_name}: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/cache/hit-rate')
def get_cache_hit_rate():
    """Récupère le taux de hit estimé du cache"""
    try:
        source = request.args.get('source', None)
        if cache_monitor:
            hit_rate = cache_monitor.calculate_hit_rate(source=source)
            return jsonify(hit_rate)
        return jsonify({
            'success': False,
            'available': False,
            'error': 'Cache monitor non disponible'
        }), 503
    except Exception as e:
        logger.error(f"Erreur cache hit rate: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/cache/report')
def get_cache_report():
    """Génère un rapport textuel du cache"""
    try:
        include_details = request.args.get('details', 'false').lower() == 'true'
        if cache_monitor:
            report = cache_monitor.generate_report(include_details=include_details)
            return jsonify({
                'success': True,
                'available': True,
                'timestamp': datetime.now().isoformat(),
                'report': report,
                'length': len(report)
            })
        return jsonify({
            'success': False,
            'available': False,
            'error': 'Cache monitor non disponible'
        }), 503
    except Exception as e:
        logger.error(f"Erreur cache report: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/cache/cleanup', methods=['POST'])
@superadmin_required
def cleanup_cache():
    """Nettoie les entrées de cache expirées"""
    try:
        dry_run = request.args.get('dry_run', 'true').lower() == 'true'
        if cache_monitor:
            result = cache_monitor.clear_expired_cache(dry_run=dry_run)
            return jsonify(result)
        return jsonify({
            'success': False,
            'error': 'Cache monitor non disponible'
        }), 503
    except Exception as e:
        logger.error(f"Erreur cache cleanup: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


# ============================================================================
# REPORT GENERATION API - PHASE 3
# ============================================================================

@security_bp.route('/api/reports/generate')
def generate_report():
    """Génère un rapport dans le format spécifié"""
    try:
        format_type = request.args.get('format', 'html').lower()
        include_cache = request.args.get('include_cache', 'true').lower() == 'true'
        save_report = request.args.get('save', 'false').lower() == 'true'

        if not security_analytics_dashboard or not report_generator:
            return jsonify({
                'success': False,
                'error': 'Services requis non disponibles'
            }), 503

        # Récupérer données analytics
        analytics_data = security_analytics_dashboard.export_data(format='dict')

        # Récupérer données cache si demandé
        cache_stats = None
        cache_health = None
        if include_cache and cache_monitor:
            cache_stats = cache_monitor.get_cache_statistics()
            cache_health = cache_monitor.get_cache_health()

        # Générer rapport selon format
        if format_type == 'html':
            report_content = report_generator.generate_html_report(
                analytics_data, cache_stats, cache_health
            )
            saved_path = None
            if save_report:
                saved_path = report_generator.save_report(
                    content=report_content,
                    format='html'
                )
            response = {
                'success': True,
                'format': 'html',
                'content': report_content,
                'length': len(report_content),
                'timestamp': datetime.now().isoformat()
            }
            if saved_path:
                response['saved_path'] = saved_path
                response['filename'] = os.path.basename(saved_path)
            return jsonify(response)

        elif format_type == 'json':
            report_content = report_generator.generate_json_report(
                analytics_data, cache_stats, cache_health
            )
            saved_path = None
            if save_report:
                saved_path = report_generator.save_report(
                    content=report_content,
                    format='json'
                )
            response = {
                'success': True,
                'format': 'json',
                'content': json.loads(report_content),  # Convertir en dict pour JSON response
                'length': len(report_content),
                'timestamp': datetime.now().isoformat()
            }
            if saved_path:
                response['saved_path'] = saved_path
                response['filename'] = os.path.basename(saved_path)
            return jsonify(response)

        elif format_type == 'text' or format_type == 'txt':
            report_content = report_generator.generate_text_report(
                analytics_data, cache_stats, cache_health
            )
            saved_path = None
            if save_report:
                saved_path = report_generator.save_report(
                    content=report_content,
                    format='txt'
                )
            response = {
                'success': True,
                'format': 'text',
                'content': report_content,
                'length': len(report_content),
                'timestamp': datetime.now().isoformat()
            }
            if saved_path:
                response['saved_path'] = saved_path
                response['filename'] = os.path.basename(saved_path)
            return jsonify(response)

        elif format_type == 'pdf':
            # Générer PDF et retourner chemin
            pdf_path = report_generator.generate_pdf_report(
                analytics_data, cache_stats, cache_health
            )
            if pdf_path:
                response = {
                    'success': True,
                    'format': 'pdf',
                    'file_path': pdf_path,
                    'filename': os.path.basename(pdf_path),
                    'timestamp': datetime.now().isoformat()
                }
                # Le PDF est toujours sauvegardé, on indique le chemin
                response['saved_path'] = pdf_path
                return jsonify(response)
            else:
                return jsonify({
                    'success': False,
                    'error': 'Génération PDF non disponible (WeasyPrint requis)'
                }), 503

        else:
            return jsonify({
                'success': False,
                'error': f'Format non supporté: {format_type}',
                'supported_formats': ['html', 'json', 'text', 'pdf']
            }), 400

    except Exception as e:
        logger.error(f"Erreur génération rapport: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/reports/download/<filename>')
def download_report(filename):
    """Télécharge un rapport précédemment généré"""
    try:
        # Vérifier sécurité du nom de fichier
        if '..' in filename or filename.startswith('/'):
            return jsonify({'success': False, 'error': 'Nom de fichier invalide'}), 400

        # Déterminer chemin du fichier
        reports_dir = os.path.join(os.path.dirname(__file__), '..', 'reports')
        filepath = os.path.join(reports_dir, filename)

        if not os.path.exists(filepath):
            return jsonify({'success': False, 'error': 'Fichier non trouvé'}), 404

        # Déterminer type MIME
        mime_types = {
            '.html': 'text/html',
            '.pdf': 'application/pdf',
            '.json': 'application/json',
            '.txt': 'text/plain'
        }
        ext = os.path.splitext(filename)[1].lower()
        mime_type = mime_types.get(ext, 'application/octet-stream')

        # Lire et retourner fichier
        with open(filepath, 'rb') as f:
            content = f.read()

        from flask import Response
        return Response(
            content,
            mimetype=mime_type,
            headers={'Content-Disposition': f'attachment; filename="{filename}"'}
        )

    except Exception as e:
        logger.error(f"Erreur téléchargement rapport {filename}: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@security_bp.route('/api/reports/list')
def list_reports():
    """Liste les rapports disponibles"""
    try:
        reports_dir = os.path.join(os.path.dirname(__file__), '..', 'reports')
        os.makedirs(reports_dir, exist_ok=True)

        reports = []
        for filename in os.listdir(reports_dir):
            filepath = os.path.join(reports_dir, filename)
            if os.path.isfile(filepath) and filename.startswith('security_report_'):
                stats = os.stat(filepath)
                reports.append({
                    'filename': filename,
                    'size': stats.st_size,
                    'modified': datetime.fromtimestamp(stats.st_mtime).isoformat(),
                    'format': os.path.splitext(filename)[1][1:].lower()
                })

        # Trier par date de modification (plus récent d'abord)
        reports.sort(key=lambda x: x['modified'], reverse=True)

        return jsonify({
            'success': True,
            'count': len(reports),
            'reports': reports,
            'directory': reports_dir,
            'timestamp': datetime.now().isoformat()
        })

    except Exception as e:
        logger.error(f"Erreur liste rapports: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


# === Nouvelles routes pour l'analyse multi-sources des conflits ===
@security_bp.route('/api/conflicts/rss-analysis')
def conflicts_rss_analysis():
    """
    Analyse des conflits via les articles RSS
    Paramètres: days (default 7), min_confidence (default 0.7)
    """
    try:
        days = int(request.args.get('days', 7))
        min_confidence = float(request.args.get('min_confidence', 0.7))

        # Utiliser l'aggregator si disponible et a un analyseur RSS
        if multi_conflict_aggregator and multi_conflict_aggregator.rss:
            result = multi_conflict_aggregator.rss.extract_conflict_events(
                days=days, min_confidence=min_confidence
            )
            return jsonify(result)
        elif conflict_service and hasattr(conflict_service, 'aggregator') and conflict_service.aggregator and conflict_service.aggregator.rss:
            # Fallback via ConflictService
            result = conflict_service.aggregator.rss.extract_conflict_events(
                days=days, min_confidence=min_confidence
            )
            return jsonify(result)
        else:
            return jsonify({
                'success': False,
                'error': 'Analyseur RSS non disponible',
                'message': 'Le module d\'analyse RSS des conflits n\'est pas configuré'
            }), 503
    except Exception as e:
        logger.error(f"Erreur analyse RSS conflits: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@security_bp.route('/api/conflicts/sources-breakdown')
def conflicts_sources_breakdown():
    """
    Répartition des sources utilisées pour les données de conflits
    Paramètres: days (default 30)
    """
    try:
        days = int(request.args.get('days', 30))

        # Utiliser l'aggregator si disponible
        if multi_conflict_aggregator:
            # Récupérer les données des sources
            result = multi_conflict_aggregator.fetch_all_sources(days=days)
            if result.get('success'):
                source_results = result.get('source_results', {})
                breakdown = []
                for source, data in source_results.items():
                    status = data.get('status', 'unknown')
                    events_count = data.get('events_count', 0)
                    weight = multi_conflict_aggregator.weights.get(source, 0)
                    breakdown.append({
                        'source': source,
                        'status': status,
                        'events_count': events_count,
                        'weight': weight,
                        'available': status == 'success'
                    })
                return jsonify({
                    'success': True,
                    'period_days': days,
                    'breakdown': breakdown,
                    'weights': multi_conflict_aggregator.weights,
                    'timestamp': datetime.now().isoformat()
                })
            else:
                return jsonify(result), 503
        elif conflict_service and hasattr(conflict_service, 'aggregator') and conflict_service.aggregator:
            # Via ConflictService
            result = conflict_service.aggregator.fetch_all_sources(days=days)
            if result.get('success'):
                source_results = result.get('source_results', {})
                breakdown = []
                for source, data in source_results.items():
                    status = data.get('status', 'unknown')
                    events_count = data.get('events_count', 0)
                    weight = conflict_service.aggregator.weights.get(source, 0)
                    breakdown.append({
                        'source': source,
                        'status': status,
                        'events_count': events_count,
                        'weight': weight,
                        'available': status == 'success'
                    })
                return jsonify({
                    'success': True,
                    'period_days': days,
                    'breakdown': breakdown,
                    'weights': conflict_service.aggregator.weights,
                    'timestamp': datetime.now().isoformat()
                })
        else:
            return jsonify({
                'success': False,
                'error': 'Agrégateur multi-sources non disponible',
                'message': 'Le module d\'agrégation multi-sources n\'est pas configuré'
            }), 503
    except Exception as e:
        logger.error(f"Erreur breakdown sources conflits: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@security_bp.route('/api/conflicts/temporal-trends')
def conflicts_temporal_trends():
    """
    Tendances temporelles des mentions de conflits par source.
    Retourne un format 'timeline' avec dates/ucdp/gdelt/rss pour le graphique frontend.
    Paramètres: days (default 30), interval ('daily' ou 'weekly')
    """
    try:
        days = int(request.args.get('days', 30))
        interval = request.args.get('interval', 'daily')

        current_date = datetime.now()
        dates = []
        ucdp_counts = []
        gdelt_counts = []
        rss_counts = []
        trends = []

        # Tenter d'extraire des données réelles depuis le RSS analyzer
        rss_daily = {}
        if multi_conflict_aggregator and multi_conflict_aggregator.rss:
            try:
                rss_result = multi_conflict_aggregator.rss.extract_conflict_events(
                    days=days, min_confidence=0.5
                )
                if rss_result and rss_result.get('events'):
                    for ev in rss_result['events']:
                        ev_date = ev.get('date', '')[:10]
                        if ev_date:
                            rss_daily[ev_date] = rss_daily.get(ev_date, 0) + 1
            except Exception as e:
                logger.warning(f"Impossible de charger tendances RSS: {e}")

        for i in range(days, 0, -1):
            date = current_date - timedelta(days=i)
            date_str = date.strftime('%Y-%m-%d')
            date_short = date.strftime('%m-%d')
            dates.append(date_short)

            rss_count = rss_daily.get(date_str, 0)
            rss_counts.append(rss_count)
            ucdp_counts.append(0)
            gdelt_counts.append(0)

            trends.append({
                'date': date_str,
                'event_count': rss_count,
                'mention_count': rss_count,
                'avg_sentiment': 0.0
            })

        return jsonify({
            'success': True,
            'period_days': days,
            'interval': interval,
            'trends': trends,
            'timeline': {
                'dates': dates,
                'ucdp': ucdp_counts,
                'gdelt': gdelt_counts,
                'rss': rss_counts
            },
            'timestamp': datetime.now().isoformat()
        })
    except Exception as e:
        logger.error(f"Erreur tendances temporelles conflits: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@security_bp.route('/api/conflicts/entity-network')
def conflicts_entity_network():
    """
    Réseau d'entités (pays, groupes) co-occurrent dans articles conflits
    Paramètres: days (default 30), min_cooccurrence (default 2)
    """
    try:
        days = int(request.args.get('days', 30))
        min_cooccurrence = int(request.args.get('min_cooccurrence', 2))

        # Pour l'instant, retourner un réseau simulé
        # À implémenter avec l'analyseur RSS et extraction d'entités
        nodes = [
            {'id': 'Syria', 'type': 'country', 'size': 10},
            {'id': 'Ukraine', 'type': 'country', 'size': 8},
            {'id': 'Yemen', 'type': 'country', 'size': 6},
            {'id': 'Russia', 'type': 'country', 'size': 9},
            {'id': 'USA', 'type': 'country', 'size': 7},
            {'id': 'ISIS', 'type': 'group', 'size': 5},
            {'id': 'Taliban', 'type': 'group', 'size': 4}
        ]
        links = [
            {'source': 'Syria', 'target': 'ISIS', 'weight': 8},
            {'source': 'Syria', 'target': 'Russia', 'weight': 6},
            {'source': 'Ukraine', 'target': 'Russia', 'weight': 10},
            {'source': 'Ukraine', 'target': 'USA', 'weight': 7},
            {'source': 'Yemen', 'target': 'ISIS', 'weight': 4},
            {'source': 'USA', 'target': 'Taliban', 'weight': 3}
        ]

        return jsonify({
            'success': True,
            'period_days': days,
            'min_cooccurrence': min_cooccurrence,
            'nodes': nodes,
            'links': links,
            'timestamp': datetime.now().isoformat(),
            'note': 'Données simulées - implémentation en cours'
        })
    except Exception as e:
        logger.error(f"Erreur réseau entités conflits: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

def init_security_governance_connectors(db_manager):
    """
    Initialise les connecteurs du module Sécurité & Gouvernance avec le db_manager.
    - Recrée ACLED avec db_manager (credentials DB)
    - Initialise ConflictRSSAnalyzer
    - Met à jour l'aggregator UNIQUE (partagé entre module et ConflictService)
    """
    global acled_connector, conflict_rss_analyzer

    # Recréer ACLED avec db_manager pour accès credentials DB
    try:
        logger.info(f"[INIT] Initialisation ACLED avec db_manager: {db_manager is not None}")
        if ACLEDConnector:
            acled_connector = ACLEDConnector(db_manager=db_manager)
            logger.info(f"[OK] ACLED Connector initialisé avec DB Manager, connecteur: {acled_connector is not None}")
        else:
            logger.warning("[WARN] ACLEDConnector non disponible")
    except Exception as e:
        logger.error(f"[ERROR] Erreur init ACLED avec DB: {e}")
        acled_connector = None

    # Initialiser ConflictRSSAnalyzer et injecter dans l'aggregator unique
    try:
        if db_manager:
            from .conflict_rss_analyzer import get_conflict_rss_analyzer
            sentiment_analyzer = None
            try:
                from Flask.sentiment_analyzer import get_sentiment_analyzer
                sentiment_analyzer = get_sentiment_analyzer()
                logger.info("[INIT] Analyseur de sentiment chargé pour ConflictRSSAnalyzer")
            except ImportError:
                logger.debug("[INIT] Analyseur de sentiment non disponible pour ConflictRSSAnalyzer")

            conflict_rss_analyzer = get_conflict_rss_analyzer(
                db_manager=db_manager,
                sentiment_analyzer=sentiment_analyzer
            )
            logger.info("[OK] ConflictRSSAnalyzer initialisé avec DB Manager")

            # Mettre à jour l'aggregator unique (partagé par module-level ET ConflictService)
            if multi_conflict_aggregator:
                multi_conflict_aggregator.rss = conflict_rss_analyzer
                multi_conflict_aggregator._adjust_weights_for_availability()
                logger.info("[OK] MultiConflictAggregator mis à jour avec ConflictRSSAnalyzer")
        else:
            logger.warning("[INIT] DB Manager non fourni, ConflictRSSAnalyzer non initialisé")
            conflict_rss_analyzer = None
    except Exception as e:
        logger.error(f"[ERROR] Erreur init ConflictRSSAnalyzer: {e}")
        conflict_rss_analyzer = None


logger.info("[OK] Module Sécurité & Gouvernance chargé avec 6 sources intégrées (3 plugins + OCHA/HDX + ACLED Archives + Global Incident)")
