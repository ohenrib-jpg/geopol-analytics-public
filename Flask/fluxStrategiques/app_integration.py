# -*- coding: utf-8 -*-
"""
FluxStrategiques – Integration Blueprint
Phase 3 : intégration dans l'application principale GEOPOL
"""

from __future__ import annotations

import logging
logger = logging.getLogger(__name__)

from typing import Any, Dict, List, Optional
import concurrent.futures
import threading
from datetime import datetime

import json
from flask import Blueprint, jsonify, render_template, request

# Import des calculateurs et agrégateurs
from .calculators import (
    GeopoliticalRiskCalculator,
    PriceVolatilityCalculator,
    TradeDependencyCalculator,
)
from .analytics.risk_aggregator import SupplyRiskAggregator
from .indicators.hhi import SupplyConcentrationIndicator
from .materials.rare_earths import RARE_EARTHS_CATALOG, get_rare_earth
from .materials.semiconductors import SEMICONDUCTORS_CATALOG, get_semiconductor
from .materials import STRATEGIC_MATERIALS
from .materials.region_scores import REGION_SCORES, REGION_DESCRIPTIONS
from .gdelt_severity import severity_from_tone, severity_score, measured_score
from Flask.modules.economic.connectors.gdelt import GDELTStructuredConnector as GDELTConnector
from .indicators.alpha_vantage_connector import AlphaVantageConnector
from .indicators.fred_connector import FREDConnector
from .indicators.rss_enricher import RSSMaterialEnricher

# Import des modules d'optimisation Phase 2
from .optimized import PrioritizedAPICaller, APITier, SmartCache
from .optimized.monitoring import get_metrics_collector, record_api_call
from .optimized.monitoring.flux_metrics import get_flux_metrics_collector

# Import COMTRADE depuis le module economic
import sys
import os
import sqlite3

try:
    from Flask.modules.economic.connectors.comtrade import ComtradeConnector
except ImportError:
    ComtradeConnector = None
    logger.warning("ComtradeConnector non disponible")

# Import AKSHARE depuis le module economic (optionnel)
try:
    from Flask.modules.economic.connectors.akshare import AKShareConnector
except ImportError:
    AKShareConnector = None
    logger.warning("AKShareConnector non disponible - module désactivé")

# Import YFINANCE depuis le module economic
try:
    from Flask.modules.economic.connectors.yfinance import YFinanceConnector
except ImportError:
    YFinanceConnector = None
    logger.warning("YFinanceConnector non disponible")

# ============================================================================
# CONFIGURATION D'OPTIMISATION - PHASE 1
# ============================================================================

# Configuration des timeouts par type d'API (en secondes)
API_TIMEOUTS = {
    "gdelt": 5,          # APIs temps réel rapides
    "yfinance": 5,
    "alpha_vantage": 5,
    "fred": 10,          # APIs économiques moyennes
    "akshare": 10,
    "world_bank": 15,    # APIs structurelles lentes
    "eurostat": 15,
    "comtrade": 15,
}

# Configuration parallélisation
PARALLEL_CONFIG = {
    "max_workers": 4,           # Nombre de matériaux analysés en parallèle
    "batch_size": 4,            # Taille des batchs de matériaux
    "material_timeout": 30,     # Timeout max par matériau (secondes)
}

# Chemin de la base de données pour scores pré-calculés
DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'instance', 'geopol.db')

# Cache pour le dashboard (30 minutes TTL)
import time
_dashboard_cache = {}
_DASHBOARD_CACHE_TTL = 1800  # 30 minutes

# Cache par matériau (Phase 1 - optimisation)
_material_cache = {}
_MATERIAL_CACHE_TTL = 3600  # 1 heure par défaut

# Cache résultat risk complet (évite les appels API externes répétés)
_risk_cache: dict = {}
_RISK_CACHE_TTL = 3600  # 1 heure

# ── Helper Redis cross-workers (délégué au module partagé + tier-2) ───────────
from Flask.utils.redis_cache import redis_set as _redis_set_raw, redis_get as _flux_redis_get, redis_conn as _r_flux
from Flask.utils.access import login_quota, superadmin_required

def _flux_redis_set(key: str, data, ttl: int):
    """Écrit une valeur JSON dans Redis avec TTL. Silencieux si Redis down."""
    try:
        _r_flux().setex(key, ttl, json.dumps(data, default=str))
    except Exception:
        pass

_WARMING = {"success": False, "status": "warming",
            "message": "Données en cours de calcul — rechargez dans quelques minutes"}

# ── Noms des pays (codes ISO → FR) ────────────────────────────────────────────
_COUNTRY_NAMES = {
    "CN": "Chine", "US": "États-Unis", "MM": "Myanmar", "AU": "Australie",
    "BR": "Brésil", "NO": "Norvège", "DE": "Allemagne", "KZ": "Kazakhstan",
    "UA": "Ukraine", "BE": "Belgique", "RU": "Russie", "KR": "Corée du Sud",
    "JP": "Japon", "CA": "Canada", "MA": "Maroc", "IN": "Inde",
    "CL": "Chili", "PE": "Pérou", "ZA": "Afrique du Sud",
    "CD": "Congo (RDC)", "PH": "Philippines", "ID": "Indonésie",
    "BO": "Bolivie", "MX": "Mexique", "AR": "Argentine", "MG": "Madagascar",
    "GB": "Royaume-Uni", "FR": "France", "IT": "Italie", "ES": "Espagne",
}


def _add_producers_to_indicators(indicators: dict, material_info: dict = None) -> None:
    """
    Enrichit indicators.concentration avec le champ 'producers' attendu par le frontend, depuis 'top_producers'
    (parts de référence, en %). Le risque de chaque pays est le sien (indicateur géopolitique, WGI), ou None.

    Audit du 16/10/2026 (F6) : sans top_producers, des parts étaient inventées (1,3 − 0,3·i) et chaque pays recevait le
    risque moyen du matériau. Désormais : pas de parts connues, pas de liste.
    """
    conc = indicators.get("concentration")
    if not isinstance(conc, dict) or conc.get("producers"):
        return
    country_risks = {c.get("country"): c.get("risk_score")
                     for c in (indicators.get("geopolitical") or {}).get("top_risk_countries") or []}
    conc["producers"] = [
        {
            "country": _COUNTRY_NAMES.get(p.get("country", ""), p.get("country", "")),
            "country_code": p.get("country", "") if len(p.get("country", "")) == 2 else "",
            "share": round(float(p.get("share", 0)) / 100, 4),
            "risk_score": country_risks.get(p.get("country")),
        }
        for p in conc.get("top_producers") or []
    ]

def risk_color_label(score):
    """Couleur et libellé d'un score de risque ; score absent : gris « Inconnu » (jamais « Faible » par défaut)."""
    if score is None:
        return "#64748b", "Inconnu"
    if score >= 75:
        return "#ef4444", "Critique"
    if score >= 50:
        return "#f97316", "Élevé"
    if score >= 25:
        return "#eab308", "Modéré"
    return "#22c55e", "Faible"


# TTL differentiels par type de donnees (Phase 1+)
MATERIAL_CACHE_TTL_CONFIG = {
    "default": 1800,     # 30 minutes - fallback pour APIs non listees
    "gdelt": 300,        # 5 minutes - donnees tres volatiles
    "yfinance": 900,     # 15 minutes - donnees marches
    "alpha_vantage": 900,
    "fred": 3600,        # 1 heure - donnees economiques
    "akshare": 3600,
    "world_bank": 86400, # 24 heures - donnees structurelles
    "eurostat": 86400,
    "comtrade": 86400,
}

# ============================================================================
# PHASE 2 - OPTIMISATION AVANCEE
# ============================================================================

# Instance SmartCache pour TTL differentiels
_smart_cache = None

# Singleton aggregator — assigné lors de create_flux_strategiques_blueprint()
# OU lazy-instancié par get_aggregator() dans les workers Celery
_aggregator_instance = None
_aggregator_lock = threading.Lock()

def get_aggregator():
    """Retourne (ou cree) l'instance SupplyRiskAggregator partagee.

    Dans le process Flask : assignee par create_flux_strategiques_blueprint().
    Dans les workers Celery : lazy-instanciee au premier appel (pattern _get_app).
    Thread-safe via verrou.
    """
    global _aggregator_instance
    if _aggregator_instance is not None:
        return _aggregator_instance

    with _aggregator_lock:
        if _aggregator_instance is not None:
            return _aggregator_instance

        logger.info("[CELERY] get_aggregator: lazy init de SupplyRiskAggregator...")
        try:
            from Flask.tasks.task_utils import _get_app
            _app = _get_app()

            with _app.app_context():
                _cfg = _app.config
                _wb = _cfg.get('world_bank_client')
                _es = _cfg.get('eurostat_client')
                _yf = _cfg.get('yfinance_client')
                _gdelt = _cfg.get('gdelt_structured_connector')
                _av = _cfg.get('alpha_vantage_client')
                _fred = _cfg.get('fred_client')
                _ct = _cfg.get('comtrade_client')
                _ak = _cfg.get('akshare_client')

                # Fallbacks pour connecteurs absents de la config
                if _gdelt is None:
                    _gdelt = GDELTConnector()
                if _fred is None:
                    _fred = FREDConnector()
                if _ct is None and ComtradeConnector is not None:
                    _comtrade_key = os.getenv('COMTRADE_API_KEY')
                    _ct = ComtradeConnector(
                        config={'api_keys': [_comtrade_key]} if _comtrade_key else {}
                    )

                _aggregator_instance = SupplyRiskAggregator(
                    world_bank_client=_wb,
                    eurostat_client=_es,
                    yfinance_client=_yf,
                    gdelt_client=_gdelt,
                    alpha_vantage_client=_av,
                    fred_client=_fred,
                    comtrade_client=_ct,
                    akshare_client=_ak,
                    api_caller=get_prioritized_caller(),
                )
                logger.info("[OK] get_aggregator: SupplyRiskAggregator initialise (Celery worker)")
        except Exception as _e:
            logger.error("[CELERY] get_aggregator lazy init echoue: %s", _e, exc_info=True)
            return None

    return _aggregator_instance

def get_smart_cache() -> SmartCache:
    """Recupere ou cree l'instance SmartCache"""
    global _smart_cache
    if _smart_cache is None:
        cache_path = os.path.join(os.path.dirname(__file__), 'cache')
        _smart_cache = SmartCache(
            ttl_config=MATERIAL_CACHE_TTL_CONFIG,
            persist_path=cache_path
        )
    return _smart_cache

# Instance PrioritizedAPICaller
_prioritized_caller = None

def get_prioritized_caller() -> PrioritizedAPICaller:
    """Recupere ou cree l'instance PrioritizedAPICaller"""
    global _prioritized_caller
    if _prioritized_caller is None:
        _prioritized_caller = PrioritizedAPICaller(
            smart_cache=get_smart_cache(),
            max_workers=PARALLEL_CONFIG["max_workers"] * 2
        )
    return _prioritized_caller


STATIC_WEIGHTS = {"hhi": 0.25, "geo": 0.25, "vol": 0.20, "trade": 0.15, "media": 0.15}
_TENSION_SCORES = {"LOW": 20, "MEDIUM": 40, "HIGH": 60, "VERY_HIGH": 80}
_VOLATILITY_SCORES = {"LOW": 20, "MEDIUM": 40, "HIGH": 60, "VERY_HIGH": 80, "EXTREME": 95}


def static_material_scores(info: dict, rs: dict, media=None) -> dict:
    """Scores de la vue statique (référence régionale du catalogue, sinon niveaux du catalogue), sans valeur inventée :
    une dimension absente reste None (plus de presse à 50, de dépendance = HHI × 70, de tension « MEDIUM » par défaut ;
    audit des données du 16/10/2026). Le composite est la moyenne pondérée des dimensions connues, avec sa couverture."""
    hhi_raw = info.get("supply_concentration_hhi")
    scores = {
        "hhi": rs.get("hhi", round(hhi_raw * 100, 1) if hhi_raw is not None else None),
        "geo": rs.get("geo", _TENSION_SCORES.get(info.get("geopolitical_tension"))),
        "vol": rs.get("vol", _VOLATILITY_SCORES.get(info.get("price_volatility_index"))),
        "trade": rs.get("trade_dep"),
        "media": media if media is not None else rs.get("media"),
    }
    known_w = sum(STATIC_WEIGHTS[k] for k, v in scores.items() if v is not None)
    composite = (round(sum(STATIC_WEIGHTS[k] * v for k, v in scores.items() if v is not None) / known_w, 1)
                 if known_w else None)
    return {"scores": scores, "composite": composite, "coverage": round(known_w, 2)}


def score_summary(materials: list) -> dict:
    """Moyenne et comptages sur les scores CONNUS seulement (un score absent n'est ni 0 ni compté)."""
    known = [m["score"] for m in materials if m.get("score") is not None]
    return {
        "average_score": round(sum(known) / len(known), 1) if known else None,
        "critical_count": sum(1 for v in known if v >= 75),
        "high_count": sum(1 for v in known if 50 <= v < 75),
        "unknown_count": len(materials) - len(known),
    }

def _get_static_dashboard(region: str):
    """Dashboard instantané basé sur les données statiques du catalogue.
    Retourne des scores différenciés par région grâce à REGION_SCORES
    (USGS/EU Critical Raw Materials Act 2023).
    Enrichi par les signaux GDELT depuis Redis (media_intelligence).
    """
    # Charger les scores GDELT depuis Redis+tier2 (pré-calculés par Celery)
    _gdelt_scores = {}
    for _code in STRATEGIC_MATERIALS:
        try:
            _data = _flux_redis_get(f"flux:gdelt:risk:{_code}")
            _score = measured_score(_data)                       # pas de 0 quand le score manque ; entrée antérieure à la correction ignorée
            if _score is not None:
                _gdelt_scores[_code] = min(round(_score, 1), 100)
        except Exception:
            pass

    materials_list = []
    for code, info in STRATEGIC_MATERIALS.items():
        # Scores régionaux différenciés (priorité sur les valeurs globales du catalogue), sans valeur inventée
        rs = REGION_SCORES.get(code, {}).get(region, {})
        st = static_material_scores(info, rs, media=_gdelt_scores.get(code))
        composite = st["composite"]

        criticality = info.get("criticality", "MEDIUM")
        cat_map = {"CRITICAL": "CRITIQUE", "HIGH": "ÉLEVÉ", "MEDIUM": "MODÉRÉ", "LOW": "FAIBLE"}

        materials_list.append({
            "code": code,
            "name": info.get("symbol", code),
            "score": composite,
            "coverage": st["coverage"],
            "category": cat_map.get(criticality, criticality),
            "indicators": {
                "hhi": st["scores"]["hhi"],
                "geopolitical_risk": st["scores"]["geo"],
                "price_volatility": st["scores"]["vol"],
                "trade_dependency": st["scores"]["trade"],
                "media_intelligence": st["scores"]["media"],
            },
            "has_error": False,
            "error_message": None,
            "data_source_detail": "static_regional" if rs else "static_global",
            "region_note": rs.get("description", ""),
        })

    materials_list.sort(key=lambda x: (x["score"] is not None, x["score"] or 0), reverse=True)
    summary = score_summary(materials_list)

    return {
        "success": True,
        "region": region,
        "region_description": REGION_DESCRIPTIONS.get(region, ""),
        "critical_materials": materials_list,
        "materials_analyzed": len(materials_list),
        "total_materials": len(materials_list),
        "partial": False,
        "data_source": "static_catalog",
        "summary": summary
    }


def _get_precomputed_dashboard(region: str):
    """Récupère les données du dashboard depuis les scores pré-calculés (Phase 3)"""
    try:
        # Utiliser economic_db_manager (PostgreSQL Phase 2) si disponible
        conn = None
        use_pg = False
        try:
            from flask import current_app
            eco_mgr = current_app.config.get('economic_db_manager')
            if eco_mgr:
                conn = eco_mgr.get_connection()
                use_pg = True
        except RuntimeError:
            pass  # Hors contexte Flask

        if conn is None:
            conn = sqlite3.connect(DB_PATH)

        cursor = conn.cursor()

        # Récupérer les scores les plus récents pour chaque matériau dans la région
        cursor.execute("""
            SELECT
                material_code,
                composite_score,
                risk_category,
                concentration_score,
                geopolitical_score,
                price_volatility_score,
                trade_dependency_score,
                indicators_json,
                analysis_timestamp,
                expiry_datetime
            FROM v_latest_precomputed_scores
            WHERE region = ?
            ORDER BY composite_score DESC
        """, (region,))

        rows = cursor.fetchall()
        if use_pg:
            conn.close()
        else:
            conn.close()

        if not rows:
            logger.debug(f"Aucun score pré-calculé trouvé pour la région {region}")
            return None

        critical_materials = []
        for row in rows:
            material_code, composite_score, risk_category, conc_score, geo_score, price_score, trade_score, indicators_json, analysis_ts, expiry_ts = row

            # Vérifier si le score a expiré (PostgreSQL retourne datetime, SQLite retourne str)
            if isinstance(expiry_ts, datetime):
                expiry_datetime = expiry_ts
            else:
                expiry_datetime = datetime.fromisoformat(str(expiry_ts))
            if datetime.now() > expiry_datetime:
                logger.debug(f"Score pré-calculé expiré pour {material_code}, ignoré")
                continue

            # Formater les indicateurs
            # Extraire media_intelligence depuis indicators_json si disponible
            media_score = 0
            if indicators_json:
                try:
                    ind_data = json.loads(indicators_json) if isinstance(indicators_json, str) else indicators_json
                    media_score = (ind_data.get("media_intelligence", {}) or {}).get("risk_score", 0) or 0
                except Exception:
                    pass
            flat_ind = {
                "hhi": conc_score,
                "geopolitical_risk": geo_score,
                "price_volatility": price_score,
                "trade_dependency": trade_score,
                "media_intelligence": media_score,
            }

            # Normaliser les timestamps pour la sérialisation JSON
            analysis_ts_str = analysis_ts.strftime('%Y-%m-%d %H:%M:%S') if isinstance(analysis_ts, datetime) else str(analysis_ts or '')
            expiry_ts_str = expiry_datetime.strftime('%Y-%m-%d %H:%M:%S')

            critical_materials.append({
                "code": material_code,
                "name": material_code,  # À améliorer: récupérer le nom depuis le catalogue
                "score": composite_score,
                "category": risk_category,
                "indicators": flat_ind,
                "has_error": False,
                "error_message": None,
                "from_precomputed": True,
                "analysis_timestamp": analysis_ts_str,
                "expiry_datetime": expiry_ts_str
            })

        if not critical_materials:
            logger.debug(f"Tous les scores pré-calculés expirés pour la région {region}")
            return None

        # Calculer les agrégats
        _summary = score_summary(critical_materials)
        critical_count, high_count = _summary["critical_count"], _summary["high_count"]
        average_score = _summary["average_score"]

        payload = {
            "success": True,
            "region": region,
            "materials_analyzed": len(critical_materials),
            "total_materials": len(rows),  # Tous les matériaux dans la base
            "partial": False,  # Données complètes depuis pré-calcul
            "from_precomputed": True,
            "critical_materials": critical_materials,
            "summary": {
                "critical_count": critical_count,
                "high_count": high_count,
                "average_score": average_score,
            },
            "freshness": {
                "oldest_analysis": min(m["analysis_timestamp"] for m in critical_materials),
                "newest_analysis": max(m["analysis_timestamp"] for m in critical_materials),
                "all_valid": True
            }
        }
        logger.info(f"Dashboard chargé depuis scores pré-calculés: {len(critical_materials)} matériaux valides")
        return payload

    except Exception as e:
        logger.warning(f"Erreur récupération scores pré-calculés: {e}", exc_info=True)
        return None

def _get_cached_dashboard(region: str):
    """Récupère les données du dashboard depuis le cache si valides"""
    cache_key = f"dashboard_{region}"
    if cache_key in _dashboard_cache:
        data, timestamp = _dashboard_cache[cache_key]
        if time.time() - timestamp < _DASHBOARD_CACHE_TTL:
            logger.debug(f"Cache hit pour dashboard région {region}")
            return data
    return None

def _set_cached_dashboard(region: str, data):
    """Met en cache les données du dashboard"""
    cache_key = f"dashboard_{region}"
    _dashboard_cache[cache_key] = (data, time.time())
    logger.debug(f"Cache mis à jour pour dashboard région {region}")

# ============================================================================
# FONCTIONS CACHE MATÉRIAU (Phase 1)
# ============================================================================

def _get_cached_material(material_code: str, region: str) -> Optional[Dict]:
    """Récupère les données d'un matériau depuis le cache si valides"""
    cache_key = f"material_{material_code}_{region}"
    if cache_key in _material_cache:
        data, timestamp = _material_cache[cache_key]
        if time.time() - timestamp < _MATERIAL_CACHE_TTL:
            logger.debug(f"Cache hit pour matériau {material_code} ({region})")
            return data
    return None

def _set_cached_material(material_code: str, region: str, data: Dict):
    """Met en cache les données d'un matériau"""
    cache_key = f"material_{material_code}_{region}"
    _material_cache[cache_key] = (data, time.time())
    logger.debug(f"Cache mis à jour pour matériau {material_code} ({region})")

def _analyze_single_material(material_code: str, region: str, aggregator) -> Dict:
    """Analyse un seul matériau avec gestion d'erreur"""
    try:
        # Vérifier d'abord le cache
        cached = _get_cached_material(material_code, region)
        if cached:
            logger.debug(f"Utilisation cache pour {material_code}")
            return cached

        # Analyser le matériau
        analysis = aggregator.analyze_material_risk(material_code, region)

        # Formater pour le dashboard
        indicators = analysis.get("indicators", {})
        flat_ind = {
            "hhi": indicators.get("concentration", {}).get("risk_score"),
            "geopolitical_risk": indicators.get("geopolitical", {}).get("weighted_risk_score"),
            "price_volatility": indicators.get("price_volatility", {}).get("risk_score"),
            "trade_dependency": indicators.get("trade_dependency", {}).get("risk_score"),
        }

        result = {
            "code": material_code,
            "name": analysis.get("material_name", material_code),
            "score": analysis.get("composite_score"),
            "category": analysis.get("risk_category", "UNKNOWN"),
            "indicators": flat_ind,
            "has_error": bool(analysis.get("error")),
            "error_message": analysis.get("error") if analysis.get("error") else None,
            "data_source_detail": analysis.get("data_source")  # provenance réelle (audit F9)
        }

        # Mettre en cache
        _set_cached_material(material_code, region, result)
        logger.debug(f"✓ {material_code} analysé : score={analysis.get('composite_score')}")

        return result

    except Exception as e:
        logger.warning(f"Erreur analyse {material_code}: {e}")
        return {
            "code": material_code,
            "name": material_code,
            "score": 0,
            "category": "UNKNOWN",
            "indicators": {"hhi": None, "geopolitical_risk": None,
                         "price_volatility": None, "trade_dependency": None},
            "has_error": True,
            "error_message": str(e),
            "data_source_detail": None  # analyse en erreur : aucune provenance
        }

def _analyze_materials_parallel(material_codes: List[str], region: str, aggregator) -> List[Dict]:
    """Analyse plusieurs matériaux en parallèle (batch processing)"""
    results = []
    max_workers = PARALLEL_CONFIG["max_workers"]
    batch_size = PARALLEL_CONFIG["batch_size"]
    material_timeout = PARALLEL_CONFIG["material_timeout"]

    logger.info(f"Début analyse parallèle pour {len(material_codes)} matériaux "
                f"(max_workers={max_workers}, batch_size={batch_size})")

    # Diviser en batchs
    batches = [material_codes[i:i + batch_size]
               for i in range(0, len(material_codes), batch_size)]

    for batch_idx, batch in enumerate(batches, 1):
        logger.info(f"Traitement batch {batch_idx}/{len(batches)} ({len(batch)} matériaux)")

        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
            # Soumettre les tâches
            future_to_material = {
                executor.submit(_analyze_single_material, code, region, aggregator): code
                for code in batch
            }

            # Collecter les résultats avec timeout
            for future in concurrent.futures.as_completed(future_to_material, timeout=material_timeout):
                material_code = future_to_material[future]
                try:
                    result = future.result(timeout=1)  # Petit timeout supplémentaire
                    results.append(result)
                    logger.debug(f"Batch {batch_idx}: {material_code} terminé")
                except concurrent.futures.TimeoutError:
                    logger.warning(f"Timeout pour {material_code} dans batch {batch_idx}")
                    results.append({
                        "code": material_code,
                        "name": material_code,
                        "score": 0,
                        "category": "UNKNOWN",
                        "indicators": {"hhi": None, "geopolitical_risk": None,
                                     "price_volatility": None, "trade_dependency": None},
                        "has_error": True,
                        "error_message": f"Timeout après {material_timeout}s"
                    })
                except Exception as e:
                    logger.error(f"Erreur future pour {material_code}: {e}")
                    results.append({
                        "code": material_code,
                        "name": material_code,
                        "score": 0,
                        "category": "UNKNOWN",
                        "indicators": {"hhi": None, "geopolitical_risk": None,
                                     "price_volatility": None, "trade_dependency": None},
                        "has_error": True,
                        "error_message": str(e)
                    })

    return results

def _format_material_entry(
    code: str, material: Dict[str, Any], category: str
) -> Dict[str, Any]:
    return {
        "code": code,
        "name": material.get("name") or material.get("symbol") or code.title(),
        "category": category,
        "criticality": material.get("criticality", "UNKNOWN"),
        "hhi": material.get("supply_concentration_hhi"),   # absent : None, jamais 0
    }

def resolve_material_score(payload: Any, static_score: Optional[float]) -> Dict[str, Any]:
    """Score affiché d'un matériau et sa classe : calculé (Redis, avec sa date) > statique (catalogue) > absent.
    Un zéro calculé est une mesure ; une valeur absente reste None (jamais 0, jamais une valeur d'une autre classe)."""
    risk = payload.get("risk_score") if isinstance(payload, dict) else None
    if risk is not None:
        try:
            return {"score": round(float(risk), 1), "score_class": "computed",
                    "score_updated_at": payload.get("updated_at")}
        except (TypeError, ValueError):
            pass
    if static_score is not None:
        return {"score": static_score, "score_class": "static", "score_updated_at": None}
    return {"score": None, "score_class": None, "score_updated_at": None}


def _safe_get_material(code: str) -> Optional[Dict[str, Any]]:
    return get_rare_earth(code) or get_semiconductor(code)

def _safe_get_material_with_category(code: str) -> Optional[tuple[Dict[str, Any], str]]:
    """Get material data with its category"""
    material = get_rare_earth(code)
    if material:
        return material, "rare_earth"
    material = get_semiconductor(code)
    if material:
        return material, "semiconductor"
    return None

def create_flux_strategiques_blueprint(
    db_manager=None,
    world_bank_client=None,
    eurostat_client=None,
    yfinance_client=None,
    gdelt_client=None,
    alpha_vantage_client=None,
    fred_client=None,
    comtrade_client=None,
    akshare_client=None,
    rss_enricher=None,
    geo_narrative_analyzer=None,
    rag_pipeline=None,
) -> Blueprint:
    
    flux_bp = Blueprint(
        "flux_strategiques",
        __name__,
        url_prefix="/flux-strategiques",
        template_folder="templates",
        static_folder="static",
    )

    # Initialiser GDELT si non fourni — priorité au connecteur structuré (Events API)
    if gdelt_client is None:
        try:
            from flask import current_app
            gdelt_client = current_app.config.get('gdelt_structured_connector')
        except RuntimeError:
            pass  # Hors contexte request
        if gdelt_client is None:
            gdelt_client = GDELTConnector()

    # Initialiser Alpha Vantage si non fourni
    if alpha_vantage_client is None:
        alpha_vantage_client = AlphaVantageConnector()

    # Initialiser FRED si non fourni
    if fred_client is None:
        fred_client = FREDConnector()

    # Initialiser COMTRADE si non fourni
    if comtrade_client is None and ComtradeConnector is not None:
        comtrade_api_key = os.getenv('COMTRADE_API_KEY')
        comtrade_config = {'api_keys': [comtrade_api_key]} if comtrade_api_key else {}
        # Injecter redis_client pour circuit breaker persistant
        _rc = None
        try:
            from flask import current_app
            _cm = current_app.config.get('cache_manager')
            if _cm and _cm.redis_cache:
                _rc = _cm.redis_cache.redis_client
        except RuntimeError:
            pass
        comtrade_client = ComtradeConnector(config=comtrade_config, redis_client=_rc)
        if comtrade_api_key:
            logger.info("[OK] COMTRADE connecté avec clé API")
        else:
            logger.warning("[WARN] COMTRADE sans clé API (accès public limité)")
    elif comtrade_client is None:
        logger.warning("[WARN] COMTRADE non disponible - module désactivé")

    # Initialiser AKSHARE si non fourni — réutiliser cache/rate-limiter du boot si disponibles
    if akshare_client is None and AKShareConnector is not None:
        try:
            from flask import current_app
            _cm = current_app.config.get('cache_manager')
            _rl = current_app.config.get('rate_limiter')
        except RuntimeError:
            _cm, _rl = None, None
        akshare_client = AKShareConnector(config={}, cache_manager=_cm, rate_limiter=_rl)
        logger.info("[OK] AKSHARE connecte (marches asiatiques, fallback)")
    elif akshare_client is None:
        logger.warning("[WARN] AKSHARE non disponible - module desactive")

    # Initialiser YFINANCE si non fourni — réutiliser cache/rate-limiter du boot si disponibles
    if yfinance_client is None and YFinanceConnector is not None:
        try:
            from flask import current_app
            _cm = current_app.config.get('cache_manager')
            _rl = current_app.config.get('rate_limiter')
        except RuntimeError:
            _cm, _rl = None, None
        yfinance_client = YFinanceConnector(config={}, cache_manager=_cm, rate_limiter=_rl)
        logger.info("[OK] YFINANCE connecte (marches mondiaux, fallback)")
    elif yfinance_client is None:
        logger.warning("[WARN] YFINANCE non disponible - module désactivé")

    # Initialiser RSSMaterialEnricher si db_manager disponible
    if rss_enricher is None and db_manager is not None:
        try:
            rss_enricher = RSSMaterialEnricher(db_manager=db_manager)
            logger.info("[OK] RSSMaterialEnricher initialisé")
        except Exception as e:
            logger.warning(f"[WARN] RSSMaterialEnricher non disponible: {e}")

    # Initialisation des composants
    hhi_calc = SupplyConcentrationIndicator()
    geo_risk_calc = GeopoliticalRiskCalculator()
    price_vol_calc = PriceVolatilityCalculator()
    trade_dep_calc = TradeDependencyCalculator()

    # Initialiser le PrioritizedAPICaller pour optimisation des appels (Sprint 2.7)
    api_caller = get_prioritized_caller()
    logger.info("[OPTIM] PrioritizedAPICaller initialisé pour batch/tiered API calls")

    aggregator = SupplyRiskAggregator(
        db_manager=db_manager,
        world_bank_client=world_bank_client,
        eurostat_client=eurostat_client,
        yfinance_client=yfinance_client,
        gdelt_client=gdelt_client,
        alpha_vantage_client=alpha_vantage_client,
        fred_client=fred_client,
        comtrade_client=comtrade_client,
        akshare_client=akshare_client,  # NOUVEAU: injection AKShare
        rss_enricher=rss_enricher,
        api_caller=api_caller,  # NOUVEAU: injection caller pour optimisation
        geo_narrative_analyzer=geo_narrative_analyzer,  # Phase 3: patterns transnationaux
        rag_pipeline=rag_pipeline,  # Phase 3: contexte RAG
    )

    # Exposer l'aggregator comme singleton module-level (importable par tâches Celery)
    global _aggregator_instance
    _aggregator_instance = aggregator
    logger.info("[OK] FluxStrategiques aggregator singleton initialisé")

    # === ROUTES UI (HTML) ===
    @flux_bp.route("/")
    def dashboard() -> str:
        return render_template("flux_strategiques.html")

    @flux_bp.route("/material")
    @flux_bp.route("/material/<material_code>")
    def material_detail(material_code: str = None) -> str:
        # Le frontend JavaScript gère l'affichage du matériau
        return render_template("flux_strategiques.html")

    @flux_bp.route("/alerts")
    def alerts() -> str:
        # Le frontend JavaScript gère les alertes
        return render_template("flux_strategiques.html")

    @flux_bp.route("/compare")
    @flux_bp.route("/comparison")
    def comparison() -> str:
        # Le frontend JavaScript gère la comparaison
        return render_template("flux_strategiques.html")

    @flux_bp.route("/map")
    def map_view() -> str:
        # Le frontend JavaScript gère la carte
        return render_template("flux_strategiques.html")

    @flux_bp.route("/supply-risk")
    def supply_risk_dashboard_page() -> str:
        """Page du dashboard des risques d'approvisionnement en métaux stratégiques"""
        return render_template("supply_risk_dashboard.html")

    # === ROUTES API (JSON) ===
    
    # Health check
    @flux_bp.route("/api/health")
    def api_health() -> Any:
        return jsonify({
            "status": "operational",
            "module": "FluxStrategiques",
            "version": "1.0.2",
            "phase": "3-Integration-App",
        })

    # Métriques Prometheus
    @flux_bp.route("/api/metrics")
    def api_metrics() -> Any:
        collector = get_flux_metrics_collector()
        from flask import Response
        return Response(
            collector.get_prometheus_text(),
            mimetype="text/plain; version=0.0.4; charset=utf-8",
        )

    @flux_bp.route("/api/metrics/json")
    def api_metrics_json() -> Any:
        collector = get_flux_metrics_collector()
        return jsonify(collector.get_json())

    # Catalogue
    @flux_bp.route("/api/materials")
    def api_materials() -> Any:
        all_materials: List[Dict[str, Any]] = []

        # Score calculé : clés Redis flux:risk:{code}:{région} (TTL 3 h, écrites par precompute_flux_risk).
        # Score statique : référence du catalogue (USGS / CRM Act). Les deux ne se confondent jamais.
        region = request.args.get('region', 'EU27')
        static_data = _get_static_dashboard(region)
        static_scores: Dict[str, Optional[float]] = {
            m['code']: m.get('score') for m in static_data.get('critical_materials', [])}

        for code, mat, category in (
                [(c, m, "rare_earth") for c, m in RARE_EARTHS_CATALOG.items()]
                + [(c, m, "semiconductor") for c, m in SEMICONDUCTORS_CATALOG.items()]):
            try:
                payload = _flux_redis_get(f'flux:risk:{code}:{region}')
            except Exception:
                payload = None
            entry = _format_material_entry(code, mat, category)
            entry.update(resolve_material_score(payload, static_scores.get(code)))
            all_materials.append(entry)

        # Scores connus d'abord, par ordre décroissant ; un score absent ne passe jamais devant un score connu
        all_materials.sort(key=lambda m: (m['score'] is not None, m['score'] if m['score'] is not None else 0),
                           reverse=True)

        total = len(all_materials)
        try:
            limit = int(request.args.get('limit', ''))
        except ValueError:
            limit = 0
        if limit > 0:
            all_materials = all_materials[:limit]

        return jsonify({
            "success": True,
            "count": total,
            "materials": all_materials
        })

    @flux_bp.route("/api/materials/<material_code>")
    def api_material_detail(material_code: str) -> Any:
        code_upper = material_code.upper()
        result = _safe_get_material_with_category(code_upper)
        if not result:
            return jsonify({
                "success": False,
                "error": f"Material {material_code} not found",
            }), 404
        material, category = result
        # Add code and formatted name to response
        # Remove 'category' from material to avoid overriding our mapped category
        material_without_category = {k: v for k, v in material.items() if k != 'category'}
        formatted_material = {
            "code": code_upper,
            "name": material.get("name") or material.get("symbol") or code_upper.title(),
            "category": category,
            **material_without_category  # Include all original fields except category
        }
        return jsonify({"success": True, "material": formatted_material})

    # Risque du matériau
    @flux_bp.route("/api/materials/<material_code>/risk")
    def api_material_risk(material_code: str) -> Any:
        region = request.args.get("region", "EU27")
        code = material_code.upper()

        # Essayer d'abord les données statiques comme fallback rapide
        info = STRATEGIC_MATERIALS.get(code)

        # 1. Vérifier Redis+tier2 (pré-calculé par Celery toutes les heures)
        _risk_key = f"{code}_{region}"
        try:
            _redis_val = _flux_redis_get(f"flux:risk:{code}:{region}")
            if _redis_val:
                logger.debug("Redis hit flux:risk:%s:%s", code, region)
                return jsonify(_redis_val)
        except Exception as _re:
            logger.debug("Redis indisponible pour flux risk: %s", _re)

        # 2. Vérifier le cache mémoire local (fallback inter-requêtes)
        _risk_entry = _risk_cache.get(_risk_key)
        if _risk_entry:
            _cached_result, _cached_ts = _risk_entry
            if time.time() - _cached_ts < _RISK_CACHE_TTL:
                logger.debug("Mémoire hit risk pour %s (%s)", code, region)
                return jsonify(_cached_result)

        try:
            result = aggregator.analyze_material_risk(code, region=region)
            composite_score = result.get("composite_score")
            risk_category = result.get("risk_category", "INCONNU")
            # Enrichir indicators.concentration avec 'producers' (frontend attend ce champ)
            _inds = result.get("indicators")
            if _inds is not None:
                _add_producers_to_indicators(_inds, info)
        except Exception as exc:
            # Échec de l'analyse : dit comme tel. L'ancien repli fabriquait un composite (presse 50, dépendance = HHI × 70,
            # parts de producteurs inventées) étiqueté « static_catalog » (audit du 16/10/2026).
            logger.warning("Analyse de risque indisponible pour %s : %s", code, exc)
            return jsonify({"success": False, "material_code": code, "region": region,
                            "error": "Analyse de risque indisponible", "detail": str(exc),
                            "reference": {"supply_concentration_hhi": info.get("supply_concentration_hhi"),
                                          "source": "catalogue (référence statique)"} if info else None}), 503

        # Formatage couleur/label
        risk_color, risk_label = risk_color_label(composite_score)

        # Ajouter alias 'source' pour compatibilité frontend
        data_source = result.get("data_source")       # provenance réelle (résumé par indicateur)
        response_data = {
            "success": True, "material_code": code, "region": region,
            "risk_score": composite_score, "risk_category": risk_category,
            "risk_color": risk_color, "risk_label": risk_label,
            "indicators": result.get("indicators", {}),
            "updated_at": result.get("updated_at"),
            "data_source": data_source,
            "source": data_source  # alias pour frontend
        }
        # Mettre en cache mémoire (TTL 1h)
        _risk_cache[_risk_key] = (response_data, time.time())
        # Mettre en cache Redis+tier2 (TTL 2h) pour partage cross-workers ; date de mesure lue par OMEGA (addendum 144)
        try:
            from datetime import datetime as _dt, timezone as _tz
            _flux_redis_set(f"flux:risk:{code}:{region}", dict(response_data, stored_at=_dt.now(_tz.utc).isoformat()),
                            7200)
        except Exception:
            pass  # Redis indisponible — cache mémoire suffit
        return jsonify(response_data)

    # Analyse complète
    @flux_bp.route("/api/analyze/<material_code>")
    def api_analyze_material(material_code: str) -> Any:
        region = request.args.get("region", "EU27")
        profile = request.args.get("profile", "default")
        code = material_code.upper()

        # Profil default : lire Redis d'abord (pré-calculé par precompute_flux_risk toutes les heures)
        # Évite un appel live bloquant de 10-30s par requête
        if profile == "default":
            try:
                _cached = _flux_redis_get(f"flux:risk:{code}:{region}")
                if _cached:
                    payload = _cached
                    # Normaliser les champs pour compatibilité frontend
                    payload.setdefault("composite_score", payload.get("risk_score"))
                    payload.setdefault("success", True)
                    payload["data_source_detail"] = payload.get("data_source", "precomputed_celery")
                    logger.debug("[ANALYZE] Redis hit flux:risk:%s:%s", code, region)
                    return jsonify(payload)
            except Exception:
                pass  # Redis indisponible — appel live ci-dessous

        # Appel live : profil custom ou cache froid (première heure après démarrage)
        try:
            if profile != "default":
                tmp_agg = SupplyRiskAggregator(
                    db_manager=db_manager,
                    world_bank_client=world_bank_client,
                    eurostat_client=eurostat_client,
                    yfinance_client=yfinance_client,
                    gdelt_client=gdelt_client,
                    alpha_vantage_client=alpha_vantage_client,
                    fred_client=fred_client,
                    weight_profile=profile,
                )
                result = tmp_agg.analyze_material_risk(code, region=region)
            else:
                result = aggregator.analyze_material_risk(code, region=region)

            result.setdefault("success", True)
            composite_score = result.get("composite_score")
            risk_color, risk_label = risk_color_label(composite_score)
            result["risk_color"] = risk_color
            result["risk_label"] = risk_label
            result["data_source_detail"] = result.get("data_source")
            return jsonify(result)

        except Exception as exc:
            logger.exception("Erreur d'analyse du matériau %s (region=%s)", material_code, region)
            return jsonify({"success": False, "error": str(exc)}), 500

    # Dashboard
    @flux_bp.route("/api/dashboard")
    def api_dashboard_data() -> Any:
        region = request.args.get("region", "EU27")
        mode = request.args.get("mode", "auto")  # auto, fast, full

        # Mode rapide (auto/fast) : données statiques du catalogue, instantané
        if mode != "full":
            # Vérifier le cache uniquement si les données sont complètes
            cached = _get_cached_dashboard(region)
            if cached is not None and not cached.get("partial", False) and cached.get("materials_analyzed", 0) >= 10:
                logger.info(f"Dashboard cache complet pour {region}")
                return jsonify(cached)
            # Générer depuis le catalogue statique
            logger.info(f"Dashboard mode={mode}: données statiques pour {region}")
            static_data = _get_static_dashboard(region)
            _set_cached_dashboard(region, static_data)
            return jsonify(static_data)

        # Mode full : vérifier le cache d'abord
        cached = _get_cached_dashboard(region)
        if cached is not None and not cached.get("partial", False):
            logger.info(f"Retour des données dashboard depuis le cache pour région {region}")
            return jsonify(cached)

        # Vérifier les scores pré-calculés (Phase 3)
        precomputed = _get_precomputed_dashboard(region)
        if precomputed is not None:
            logger.info(f"Retour des données dashboard depuis scores pré-calculés pour région {region}")
            _set_cached_dashboard(region, precomputed)
            return jsonify(precomputed)

        # 4. Mode full : analyse complète avec APIs externes (lent)
        try:
            critical_materials: List[Dict[str, Any]] = []
            test_materials = [
                "NEODYMIUM", "DYSPROSIUM", "TERBIUM", "EUROPIUM",
                "LANTHANUM", "CERIUM", "PRASEODYMIUM",
                "SILICON", "GALLIUM", "GERMANIUM", "INDIUM",
                "ARSENIC", "SELENIUM", "TELLURIUM"
            ]

            start_time = time.time()
            GLOBAL_TIMEOUT = 60
            timeout_reached = False

            try:
                critical_materials = _analyze_materials_parallel(
                    test_materials, region, aggregator
                )
                elapsed = time.time() - start_time
                if elapsed > GLOBAL_TIMEOUT:
                    timeout_reached = True
                logger.info(f"Analyse parallèle terminée en {elapsed:.1f}s "
                          f"({len(critical_materials)}/{len(test_materials)} matériaux)")
            except Exception as e:
                logger.error(f"Erreur analyse parallèle: {e}")
                return jsonify({
                    "success": False,
                    "error": "Analyse parallèle échouée",
                    "detail": str(e),
                    "data_source": "error",
                    "region": region,
                }), 503

            critical_materials.sort(key=lambda x: (x["score"] is not None, x["score"] or 0), reverse=True)
            _summary = score_summary(critical_materials)
            critical_count, high_count = _summary["critical_count"], _summary["high_count"]
            average_score = _summary["average_score"]

            payload = {
                "success": True,
                "region": region,
                "materials_analyzed": len(critical_materials),
                "total_materials": len(test_materials),
                "partial": timeout_reached,
                "data_source": "flux:risk (provenance par matériau)",
                "critical_materials": critical_materials,
                "summary": {
                    "critical_count": critical_count,
                    "high_count": high_count,
                    "average_score": average_score,
                },
            }
            _set_cached_dashboard(region, payload)
            return jsonify(payload)

        except Exception as exc:
            logger.exception("Erreur generation du dashboard")
            return jsonify({
                "success": False,
                "error": "Erreur génération dashboard",
                "detail": str(exc),
                "data_source": "error",
                "region": region,
            }), 503

    # ============================================================================
    # ROUTES PHASE 2 - CHARGEMENT PROGRESSIF
    # ============================================================================

    @flux_bp.route("/api/dashboard/cached")
    def api_dashboard_cached() -> Any:
        """Retourne les donnees du dashboard depuis le cache uniquement (instantane)"""
        region = request.args.get("region", "EU27")
        smart_cache = get_smart_cache()

        # Verifier le cache rapide
        cache_key = f"dashboard_{region}"
        cached_data, freshness = smart_cache.get_with_freshness(cache_key, "dashboard")

        if cached_data is not None:
            return jsonify({
                "success": True,
                "from_cache": True,
                "data": cached_data,
                "freshness": freshness
            })

        # Verifier le cache legacy
        cached = _get_cached_dashboard(region)
        if cached is not None:
            return jsonify({
                "success": True,
                "from_cache": True,
                "data": cached,
                "freshness": {"label": "Cache", "age_seconds": 0}
            })

        # Verifier les scores pré-calculés (Phase 3)
        precomputed = _get_precomputed_dashboard(region)
        if precomputed is not None:
            # Mettre en cache mémoire pour accès futur
            _set_cached_dashboard(region, precomputed)
            return jsonify({
                "success": True,
                "from_cache": False,
                "from_precomputed": True,
                "data": precomputed,
                "freshness": {"label": "Precomputed", "age_seconds": 0}
            })

        return jsonify({
            "success": False,
            "from_cache": False,
            "error": "Aucune donnee en cache"
        })

    @flux_bp.route("/api/dashboard/tier/<tier>")
    def api_dashboard_tier(tier: str) -> Any:
        """Retourne les donnees du dashboard pour un tier specifique"""
        region = request.args.get("region", "EU27")
        smart_cache = get_smart_cache()
        metrics_collector = get_metrics_collector()

        # Mapping tier -> APIs
        tier_apis = {
            "tier1": ["gdelt", "yfinance", "alpha_vantage"],
            "tier2": ["fred", "akshare"],
            "tier3": ["world_bank", "eurostat", "comtrade"]
        }

        if tier not in tier_apis:
            return jsonify({
                "success": False,
                "error": f"Tier invalide: {tier}. Valeurs acceptees: tier1, tier2, tier3"
            }), 400

        try:
            start_time = time.time()
            tier_data = {"materials": {}, "apis": tier_apis[tier]}

            # Pour chaque materiau, recuperer les donnees du tier specifique
            test_materials = [
                "NEODYMIUM", "DYSPROSIUM", "TERBIUM", "EUROPIUM",
                "LANTHANUM", "CERIUM", "PRASEODYMIUM",
                "SILICON", "GALLIUM", "GERMANIUM", "INDIUM",
                "ARSENIC", "SELENIUM", "TELLURIUM"
            ]

            for material_code in test_materials:
                material_data = {}

                for api_name in tier_apis[tier]:
                    cache_key = f"{material_code}_{api_name}_{region}"
                    cached, freshness = smart_cache.get_with_freshness(cache_key, api_name)

                    if cached is not None:
                        material_data[api_name] = {
                            "data": cached,
                            "freshness": freshness,
                            "from_cache": True
                        }
                    else:
                        # Marquer comme a charger
                        material_data[api_name] = {
                            "data": None,
                            "freshness": None,
                            "from_cache": False,
                            "pending": True
                        }

                tier_data["materials"][material_code] = material_data

            response_time = time.time() - start_time
            metrics_collector.record_call(
                api_name=f"dashboard_{tier}",
                response_time=response_time,
                success=True,
                tier=int(tier[-1])
            )

            return jsonify({
                "success": True,
                "tier": tier,
                "region": region,
                "data": tier_data,
                "response_time_ms": round(response_time * 1000, 2),
                "freshness": smart_cache.get_freshness_report()
            })

        except Exception as exc:
            logger.exception(f"Erreur chargement tier {tier}")
            return jsonify({"success": False, "error": str(exc)}), 500

    @flux_bp.route("/api/cache/stats")
    def api_cache_stats() -> Any:
        """Retourne les statistiques du cache"""
        smart_cache = get_smart_cache()
        return jsonify({
            "success": True,
            "stats": smart_cache.get_stats()
        })

    @flux_bp.route("/api/cache/freshness")
    def api_cache_freshness() -> Any:
        """Retourne le rapport de fraicheur des donnees"""
        smart_cache = get_smart_cache()
        return jsonify({
            "success": True,
            "freshness": smart_cache.get_freshness_report()
        })

    @flux_bp.route("/api/monitoring/metrics")
    def api_monitoring_metrics() -> Any:
        """Retourne les metriques de performance des APIs (JSON)"""
        metrics_collector = get_metrics_collector()
        return jsonify({
            "success": True,
            "metrics": metrics_collector.get_dashboard_metrics()
        })

    @flux_bp.route("/metrics")
    def prometheus_metrics() -> Any:
        """Métriques au format Prometheus : non disponibles.

        La vue appelait `get_prometheus_text()`, une méthode que le collecteur (`APIMetricsCollector`) n'a jamais eue :
        chaque appel répondait 500, sans le dire (audit fonctionnel du 17/12/2026). Les mêmes mesures sont servies en
        JSON par /flux-strategiques/api/monitoring/metrics. Règle 6 de REGLES_DU_PROJET.md : la façade non branchée le dit.
        """
        return ("# Métriques Prometheus non disponibles : le collecteur de ce module ne produit pas ce format.\n"
                "# Les mesures sont servies en JSON par /flux-strategiques/api/monitoring/metrics.\n",
                501, {'Content-Type': 'text/plain; charset=utf-8'})

    @flux_bp.route("/api/monitoring/errors")
    def api_monitoring_errors() -> Any:
        """Retourne les erreurs recentes"""
        metrics_collector = get_metrics_collector()
        limit = request.args.get("limit", 10, type=int)
        return jsonify({
            "success": True,
            "errors": metrics_collector.get_recent_errors(limit=limit)
        })

    # Comparaison
    @flux_bp.route("/api/compare", methods=["GET", "POST"])
    def api_compare_materials() -> Any:
        # Gestion GET: paramètres query
        if request.method == "GET":
            materials_param = request.args.get("materials")
            if not materials_param:
                return jsonify({
                    "success": False,
                    "error": "Paramètre « materials » requis (liste de codes séparés par des virgules).",
                }), 400
            material_codes = [code.strip().upper() for code in materials_param.split(",") if code.strip()]
            region = request.args.get("region", "EU27")
        # Gestion POST: payload JSON
        else:
            payload = request.get_json(silent=True) or {}
            material_codes = payload.get("material_codes")
            region = payload.get("region", "EU27")
            if not material_codes or not isinstance(material_codes, list):
                return jsonify({
                    "success": False,
                    "error": "Paramètre « material_codes » requis et doit être une liste.",
                }), 400

        mode = request.args.get("mode", "auto")

        # Mode rapide : données statiques du catalogue
        if mode != "full":
            # Pré-calculer les signaux RSS pour tous les matériaux demandés
            rss_signals: Dict[str, float] = {}
            if rss_enricher is not None:
                for _code in material_codes:
                    try:
                        sig = rss_enricher.get_material_rss_signal(_code.upper(), days=14)
                        if sig:
                            _ri = sig.get("metrics", {}).get("risk_indicator")
                            if _ri is not None:                  # pas de 50 quand l'indicateur manque
                                rss_signals[_code.upper()] = _ri
                    except Exception:
                        pass

            comparisons: List[Dict[str, Any]] = []
            for code in material_codes:
                info = STRATEGIC_MATERIALS.get(code.upper())
                if not info:
                    comparisons.append({"material": code, "error": f"Matériau {code} inconnu"})
                    continue
                rs = REGION_SCORES.get(code.upper(), {}).get(region, {})
                # Mode statique (référence régionale du catalogue), sans valeur inventée ; presse : RSS mesuré
                st = static_material_scores(info, rs, media=rss_signals.get(code.upper()))
                composite, known_w = st["composite"], st["coverage"]
                hhi_score, geo_score = st["scores"]["hhi"], st["scores"]["geo"]
                vol_score, trade_score = st["scores"]["vol"], st["scores"]["trade"]
                risk_color, risk_label = risk_color_label(composite)
                comparisons.append({
                    "success": True, "material": code.upper(),
                    "material_name": info.get("name", code),
                    "composite_score": composite, "risk_color": risk_color, "risk_label": risk_label,
                    "coverage": round(known_w, 2),
                    "indicators": {
                        "concentration":    {"risk_score": hhi_score,   "contribution_percentage": 25},
                        "geopolitical":     {"risk_score": geo_score,    "contribution_percentage": 25},
                        "price_volatility": {"risk_score": vol_score,    "contribution_percentage": 20},
                        "trade_dependency": {"risk_score": trade_score,  "contribution_percentage": 15},
                        "regional_factors": {"risk_score": geo_score,    "contribution_percentage": 15},
                    },
                    "region_description": rs.get("description", ""),
                    "data_source": "static_catalog_region",
                })
            return jsonify({"success": True, "region": region, "count": len(comparisons), "comparisons": comparisons})

        # Mode full : analyse avec APIs externes (lent)
        comparisons: List[Dict[str, Any]] = []
        for code in material_codes:
            try:
                analysis = aggregator.analyze_material_risk(code.upper(), region)
                if analysis.get("error"):
                    comparisons.append({"material": code, "error": analysis["error"]})
                else:
                    analysis["success"] = True
                    composite_score = analysis.get("composite_score")
                    risk_color, risk_label = risk_color_label(composite_score)
                    analysis["risk_color"] = risk_color
                    analysis["risk_label"] = risk_label
                    analysis["data_source_detail"] = analysis.get("data_source")   # provenance réelle (audit F9)
                    comparisons.append(analysis)
            except Exception as exc:
                logger.exception("Erreur comparaison du matériau %s", code)
                comparisons.append({"material": code, "error": str(exc)})

        return jsonify({
            "success": True,
            "region": region,
            "count": len(comparisons),
            "comparisons": comparisons,
        })

    # Indicateurs isolés
    @flux_bp.route("/api/indicators/hhi/<material_code>")
    def api_hhi(material_code: str) -> Any:
        code = material_code.upper()
        region = request.args.get("region", "EU27")

        # Redis+tier2 first : extraire HHI depuis le payload precompute_flux_risk
        try:
            payload = _flux_redis_get(f"flux:risk:{code}:{region}")
            if payload:
                inds = payload.get("indicators", {})
                # HHI peut être sous indicators.concentration ou indicators.hhi
                conc = inds.get("concentration") or inds.get("hhi") or {}
                if isinstance(conc, dict):
                    hhi_val = conc.get("hhi") or conc.get("hhi_score") or conc.get("value")
                    top_prod = conc.get("top_producers") or conc.get("producers") or []
                else:
                    hhi_val = conc if isinstance(conc, (int, float)) else None
                    top_prod = []
                if hhi_val is not None:
                    return jsonify({
                        "success": True,
                        "material_code": code,
                        "hhi_score": hhi_val,
                        "hhi": hhi_val,
                        "risk_score": conc.get("risk_score", 0) if isinstance(conc, dict) else 0,
                        "risk_level": conc.get("concentration_level", "") if isinstance(conc, dict) else "",
                        "top_producers": top_prod,
                        "data_source": conc.get("data_source", "precomputed_celery") if isinstance(conc, dict) else "precomputed_celery",
                        "is_dynamic": True,
                    })
        except Exception:
            pass  # Redis indisponible — appel World Bank ci-dessous

        # Fallback : catalogue statique
        try:
            mat_info = STRATEGIC_MATERIALS.get(code, {})
            fallback_hhi = mat_info.get("supply_concentration_hhi")
            main_prod = mat_info.get("main_producers", [])
            if fallback_hhi is not None:
                result = hhi_calc.analyze_material(code, fallback_hhi=fallback_hhi, main_producers=main_prod)
                result["success"] = True
                return jsonify(result)
            return jsonify({"success": False, "error": f"No HHI data for {code}"}), 404
        except Exception as exc:
            logger.exception("HHI error for %s", material_code)
            return jsonify({"success": False, "error": str(exc)}), 500

    @flux_bp.route("/api/stress-index")
    def api_stress_index() -> Any:
        """Stress Index composite — cache-only Redis."""
        try:
            cached = _flux_redis_get('stress:index')
            if cached:
                return jsonify(cached)

            # Fallback live si pas de cache
            from Flask.fluxStrategiques.indicators.stress_index import StressIndex
            engine = StressIndex(redis_client=_r_flux())
            result = engine.compute()
            return jsonify(result)
        except Exception as exc:
            logger.exception("Stress Index error")
            return jsonify({"success": False, "error": str(exc)}), 500

    @flux_bp.route("/api/indicators/hhi/temporal/<material_code>")
    def api_hhi_temporal(material_code: str) -> Any:
        """Évolution temporelle HHI (2018→2023) — cache-only Redis."""
        code = material_code.upper()
        try:
            cached = _flux_redis_get(f"flux:hhi_temporal:{code}")
            if cached:
                return jsonify(cached)
        except Exception:
            pass

        # Pas de cache → retourner une réponse informative
        return jsonify({
            "success": False,
            "material_code": code,
            "error": "HHI temporal data not yet computed",
            "note": "Data is pre-computed weekly by Celery Beat (Sunday 3AM)"
        }), 404

    # Terres rares critiques
    @flux_bp.route("/api/rare-earths/critical")
    def api_critical_rare_earths() -> Any:
        critical: List[Dict[str, Any]] = []
        for code, mat in RARE_EARTHS_CATALOG.items():
            hhi = mat.get("supply_concentration_hhi", 0)
            if hhi >= 0.8:
                critical.append({
                    "code": code,
                    "name": mat.get("name") or mat.get("symbol") or code.title(),
                    "hhi": hhi,
                    "top_producer": (mat.get("top_producers") or [{}])[0],
                })
        critical.sort(key=lambda x: x["hhi"], reverse=True)

        return jsonify({
            "success": True,
            "count": len(critical),
            "critical_rare_earths": critical,
        })

    # Semi-conducteurs avec restrictions
    @flux_bp.route("/api/semiconductors/export-restricted")
    def api_restricted_semiconductors() -> Any:
        restricted: List[Dict[str, Any]] = []
        for code, mat in SEMICONDUCTORS_CATALOG.items():
            if mat.get("export_restrictions"):
                restricted.append({
                    "code": code,
                    "name": mat.get("name") or mat.get("symbol") or code.title(),
                    "restrictions": mat.get("export_restrictions", {}),
                    "hhi": mat.get("supply_concentration_hhi", 0),
                })
        return jsonify({
            "success": True,
            "count": len(restricted),
            "restricted_semiconductors": restricted,
        })

    # Risque Taiwan
    @flux_bp.route("/api/semiconductors/taiwan-risk")
    def api_taiwan_risk() -> Any:
        taiwan_dependent: List[Dict[str, Any]] = []
        for code, mat in SEMICONDUCTORS_CATALOG.items():
            top = mat.get("top_producers", [])
            taiwan_share = next(
                (p["share"] for p in top if p.get("country") == "Taiwan"), 0
            )
            if taiwan_share > 0.30:
                taiwan_dependent.append({
                    "code": code,
                    "name": mat.get("name") or mat.get("symbol") or code.title(),
                    "taiwan_share": round(taiwan_share * 100, 1),
                    "risk_level": "CRITICAL" if taiwan_share > 0.5 else "HIGH",
                })
        taiwan_dependent.sort(key=lambda x: x["taiwan_share"], reverse=True)

        return jsonify({
            "success": True,
            "count": len(taiwan_dependent),
            "taiwan_dependent_materials": taiwan_dependent,
        })

    # ============================================================
    # ROUTES GDELT (donnees temps reel)
    # ============================================================

    @flux_bp.route("/api/gdelt/<material_code>")
    def api_gdelt_data(material_code: str) -> Any:
        """Donnees GDELT pour un materiau — cache Redis+tier2 TTL 2h, fallback appel direct"""
        code = material_code.upper()
        _redis_key = f"flux:gdelt:news:{code}"

        # 1. Consulter Redis+tier2 (pré-chauffé ou issu d'une précédente requête)
        try:
            _cached = _flux_redis_get(_redis_key)
            if _cached:
                logger.debug("[GDELT] Redis hit flux:gdelt:news:%s", code)
                return jsonify(_cached)
        except Exception:
            pass

        # 2. Cache miss — appel direct + mise en cache pour les prochaines requêtes
        try:
            days = int(request.args.get("days", 30))
            max_results = int(request.args.get("max_results", 50))
            data = gdelt_client.search_material_news(code, days=days, max_results=max_results)
            result = {
                "success": True,
                "material": code,
                "data": data if data else {"articles": [], "metrics": {}},
            }
            try:
                _flux_redis_set(_redis_key, result, 7200)  # TTL 2h
            except Exception:
                pass
            return jsonify(result)
        except Exception as e:
            logger.error(f"Erreur GDELT {material_code}: {e}")
            return jsonify({"success": False, "error": str(e)}), 500

    # ============================================================
    # ROUTE INTELLIGENCE CROISEE (Phase 3)
    # ============================================================

    @flux_bp.route("/api/narrative-boosts")
    def api_narrative_boosts() -> Any:
        """Boosts narratifs issus des patterns transnationaux"""
        if not aggregator.intelligence_crossover:
            return jsonify({
                "success": True,
                "boosts": {},
                "note": "IntelligenceCrossover non disponible"
            })
        try:
            days = int(request.args.get("days", 7))
            boosts = aggregator.intelligence_crossover.get_material_risk_boosts(days=days)
            return jsonify({
                "success": True,
                "boosts": boosts,
                "materials_affected": len(boosts),
                "analysis_days": days,
            })
        except Exception as e:
            logger.error(f"Erreur narrative-boosts: {e}")
            return jsonify({"success": False, "error": str(e)}), 500

    @flux_bp.route("/api/gdelt/risk/<material_code>")
    def api_gdelt_risk(material_code: str) -> Any:
        """Score de risque GDELT — appel live avec cache Redis+tier2 TTL 2h."""
        code = material_code.upper()
        _redis_key = f"flux:gdelt:risk:{code}"
        force = request.args.get('force_refresh', '').lower() in ('true', '1', 'yes')

        # 1. Cache Redis+tier2 (sauf force_refresh)
        if not force:
            try:
                _cached = _flux_redis_get(_redis_key)
                if _cached:
                    logger.debug("[GDELT] Redis hit flux:gdelt:risk:%s", code)
                    return jsonify(_cached)
            except Exception:
                pass

        # 2. Appel live GDELT → résultat complet (articles, tone, score)
        try:
            days = int(request.args.get("days", 30))
            risk_data = gdelt_client.get_geopolitical_risk(code, days=days)
            if risk_data and risk_data.get('success'):
                if risk_data.get('events_count', 0) > 0:             # « aucun article » n'est pas mis en cache comme une mesure durable
                    try:
                        _flux_redis_set(_redis_key, risk_data, 7200)
                    except Exception:
                        pass
                return jsonify(risk_data)
        except Exception as e:
            logger.warning(f"[GDELT] Live call error {code}: {e}")

        # 3. Pas de repli chiffré : ni la valeur d'une autre série (`flux:risk`, `geopolitical_score`), ni un 0 (« risque nul »).
        #    Le cas « l'API a répondu mais n'a renvoyé aucun article » est servi ci-dessus par `risk_data` ; ici, c'est un échec.
        return jsonify({"success": False, "material": code, "risk_score": None, "avg_tone": None, "events_count": None,
                        "details": [], "error": "Score GDELT indisponible (appel direct sans résultat et aucun cache)"}), 503

    @flux_bp.route("/api/gdelt/alerts", methods=["GET"])
    def api_gdelt_alerts_global() -> Any:
        """Alertes GDELT agrégées — lit Redis+tier2 flux:gdelt:alerts:{code} (Celery 8h/18h), fallback live."""
        from .alerts_generator import PRIORITY_MATERIALS
        materials_param = request.args.get("materials")

        if materials_param:
            codes = [c.strip().upper() for c in materials_param.split(",") if c.strip()]
        else:
            codes = PRIORITY_MATERIALS[:6]

        severity_map = {"CRITICAL": 9, "HIGH": 7, "MEDIUM": 5, "LOW": 3}
        type_map = {
            "shortage": "Penurie", "shortfall": "Deficit",
            "disruption": "Perturbation", "embargo": "Embargo",
            "sanction": "Sanction", "export ban": "Restriction export",
            "import ban": "Restriction import", "supply chain": "Chaine logistique",
            "crisis": "Crise", "rationing": "Rationnement",
            "stockout": "Rupture stock", "production halt": "Arret production",
            "mine closure": "Fermeture mine", "labor strike": "Greve",
            "logistics issue": "Probleme logistique",
        }

        all_alerts = []
        seen: set = set()
        cache_hits = 0
        live_fallback_count = 0

        for code in codes:
            alerts_list = []

            # 1. Lire Redis+tier2 flux:gdelt:alerts:{code} — pré-chauffé par Celery generate_flux_alerts
            try:
                _payload = _flux_redis_get(f"flux:gdelt:alerts:{code}")
                if _payload:
                    alerts_list = _payload.get("alerts", _payload) if isinstance(_payload, dict) else _payload
                    cache_hits += 1
            except Exception:
                pass

            # 2. Fallback: lire flux:gdelt:risk:{code} (Celery precompute) et transformer en alertes
            if not alerts_list:
                try:
                    _risk_data = _flux_redis_get(f"flux:gdelt:risk:{code}")
                    if _risk_data:
                            for detail in _risk_data.get('details', []):
                                sev = severity_from_tone(detail.get('tone'))       # ton absent : gravité absente, pas « MEDIUM »
                                alerts_list.append({
                                    "event_type": type_map.get(sev.lower(), "Evenement") if sev else "Evenement",
                                    "location": detail.get("country", "Source inconnue"),
                                    "severity": severity_score(sev),
                                    "description": detail.get("title", ""),
                                    "impact": sev.lower() if sev else None,
                                    "source_url": detail.get("source_url", ""),
                                    "date": detail.get("date", ""),
                                })
                            if alerts_list:
                                cache_hits += 1
                except Exception:
                    pass

            # 3. Fallback live GDELT — max 2 matériaux pour éviter timeout
            if not alerts_list and live_fallback_count < 2:
                try:
                    result = gdelt_client.get_supply_chain_alerts(code)
                    raw = result.get("alerts", []) if isinstance(result, dict) else (result or [])
                    formatted_fallback = []
                    for a in raw:
                        sev_text = a.get("severity")
                        formatted_fallback.append({
                            "event_type": type_map.get(sev_text.lower(), "Evenement") if sev_text else "Evenement",
                            "location": a.get("country", "Source inconnue"),
                            "severity": severity_score(sev_text),
                            "description": a.get("title", ""),
                            "impact": sev_text.lower() if sev_text else None,
                            "source_url": a.get("source_url", ""),
                            "date": a.get("date", ""),
                        })
                    try:
                        if formatted_fallback:
                            _flux_redis_set(f"flux:gdelt:alerts:{code}",
                                           {"alerts": formatted_fallback, "material": code}, 3600)
                    except Exception:
                        pass
                    alerts_list = formatted_fallback
                    live_fallback_count += 1
                except Exception as e:
                    logger.warning(f"GDELT global alert fallback error for {code}: {e}")
                    live_fallback_count += 1

            # Dédupliquer et ajouter le code matériau
            for a in alerts_list:
                key = (a.get("description", "") or a.get("title", ""))[:80]
                if key and key not in seen:
                    seen.add(key)
                    a_copy = dict(a)
                    a_copy["material_code"] = code
                    # Normaliser severity si c'est un texte (une gravité inconnue reste absente, pas 5)
                    if isinstance(a_copy.get("severity"), str):
                        a_copy["severity"] = severity_score(a_copy["severity"])
                    all_alerts.append(a_copy)

        all_alerts.sort(key=lambda x: x.get("severity") if isinstance(x.get("severity"), (int, float)) else 0,
                        reverse=True)      # gravité absente : classée en dernier, sans valeur inventée
        logger.debug("[GDELT] alerts global: %d/%d codes depuis Redis, %d alertes", cache_hits, len(codes), len(all_alerts))
        return jsonify({"success": True, "alerts": all_alerts[:50], "materials_scanned": codes,
                        "cache_hits": cache_hits})

    @flux_bp.route("/api/gdelt/alerts/<material_code>")
    def api_gdelt_alerts(material_code: str) -> Any:
        """Alertes GDELT supply chain — transformees au format frontend"""
        code = material_code.upper()
        _redis_key = f"flux:gdelt:alerts:{code}"

        # Cache Redis+tier2 — évite appels GDELT directs (3-15s par requête)
        try:
            _cached = _flux_redis_get(_redis_key)
            if _cached:
                logger.debug("[GDELT] Redis hit flux:gdelt:alerts:%s", code)
                return jsonify(_cached)
        except Exception:
            pass

        severity_map = {"CRITICAL": 9, "HIGH": 7, "MEDIUM": 5, "LOW": 3}
        type_map = {
            "shortage": "Penurie", "shortfall": "Deficit",
            "disruption": "Perturbation", "embargo": "Embargo",
            "sanction": "Sanction", "export ban": "Restriction export",
            "import ban": "Restriction import", "supply chain": "Chaine logistique",
            "crisis": "Crise", "rationing": "Rationnement",
            "stockout": "Rupture stock", "production halt": "Arret production",
            "mine closure": "Fermeture mine", "labor strike": "Greve",
            "logistics issue": "Probleme logistique",
        }

        # Fallback intermédiaire : construire depuis flux:gdelt:risk:{code} (Celery precompute)
        try:
            _risk_data = _flux_redis_get(f"flux:gdelt:risk:{code}")
            if _risk_data:
                    formatted_from_risk = []
                    for detail in _risk_data.get('details', []):
                        sev = severity_from_tone(detail.get('tone'))              # ton absent : gravité absente
                        formatted_from_risk.append({
                            "event_type": type_map.get(sev.lower(), "Evenement") if sev else "Evenement",
                            "location": detail.get("country", "Source inconnue"),
                            "severity": severity_score(sev),
                            "description": detail.get("title", ""),
                            "impact": sev.lower() if sev else None,
                            "source_url": detail.get("source_url", ""),
                            "date": detail.get("date", ""),
                        })
                    if formatted_from_risk:
                        _result = {
                            "success": True, "material": code,
                            "alerts": formatted_from_risk, "count": len(formatted_from_risk),
                            "source": "GDELT Project (cached risk)"
                        }
                        try:
                            _flux_redis_set(_redis_key, _result, 1800)
                        except Exception:
                            pass
                        return jsonify(_result)
        except Exception:
            pass

        try:
            result = gdelt_client.get_supply_chain_alerts(code)
            raw_alerts = result.get("alerts", []) if isinstance(result, dict) else (result or [])

            # Transformer au format attendu par le frontend
            formatted = []
            for a in raw_alerts:
                sev_text = a.get("severity")
                formatted.append({
                    "event_type": type_map.get(sev_text.lower(), "Evenement") if sev_text else "Evenement",
                    "location": a.get("country", "Source inconnue"),
                    "severity": severity_score(sev_text),
                    "description": a.get("title", ""),
                    "impact": sev_text.lower() if sev_text else None,
                    "source_url": a.get("source_url", ""),
                    "date": a.get("date", ""),
                })

            _result = {
                "success": True,
                "material": code,
                "alerts": formatted,
                "count": len(formatted),
                "source": "GDELT Project"
            }
            # Mettre en cache Redis+tier2 (TTL 30min)
            try:
                _flux_redis_set(_redis_key, _result, 1800)
            except Exception:
                pass
            return jsonify(_result)
        except Exception as e:
            logger.error(f"Erreur alertes GDELT {material_code}: {e}")
            return jsonify({"success": False, "error": str(e)}), 500

    # ============================================================
    # ROUTES ALPHA VANTAGE (commodites, ETFs, forex)
    # ============================================================

    @flux_bp.route("/api/alpha-vantage/commodity/<commodity_code>")
    def api_av_commodity(commodity_code: str) -> Any:
        """Prix d'une commodite — Redis first (pré-calc Celery 2h), live+cache fallback."""
        code = commodity_code.upper()
        rk = f"flux:prices:av:{code}"
        cached = _flux_redis_get(rk)
        if cached:
            return jsonify(cached)
        try:
            interval = request.args.get("interval", "monthly")
            data = alpha_vantage_client.get_commodity_price(code, interval=interval)
            if data and "error" not in data:
                result = {"success": True, "data": data}
                _flux_redis_set(rk, result, 10800)  # TTL 3h
                return jsonify(result)
            elif data and "error" in data:
                return jsonify({"success": False, "error": "rate_limit",
                                "message": data.get("message", "Limite API atteinte")}), 429
            return jsonify({"success": False, "error": f"Commodite {code} non disponible"}), 404
        except Exception as e:
            logger.error(f"Erreur Alpha Vantage {code}: {e}")
            return jsonify({"success": False, "error": str(e)}), 500

    @flux_bp.route("/api/alpha-vantage/etf/<symbol>")
    def api_av_etf(symbol: str) -> Any:
        """Cours d'un ETF — Redis first, live+cache fallback (TTL 3h)."""
        sym = symbol.upper()
        rk = f"flux:prices:yf:{sym}"
        cached = _flux_redis_get(rk)
        if cached:
            return jsonify(cached)
        try:
            data = alpha_vantage_client.get_etf_quote(sym)
            if data and "error" not in data:
                result = {"success": True, "data": data}
                _flux_redis_set(rk, result, 10800)
                return jsonify(result)
            elif data and "error" in data:
                return jsonify({"success": False, "error": "rate_limit"}), 429
            return jsonify({"success": False, "error": f"ETF {sym} non disponible"}), 404
        except Exception as e:
            logger.error(f"Erreur Alpha Vantage ETF {sym}: {e}")
            return jsonify({"success": False, "error": str(e)}), 500

    @flux_bp.route("/api/alpha-vantage/material/<material_code>")
    def api_av_material(material_code: str) -> Any:
        """Prix proxy materiau — Redis first (pré-calc Celery), warming si vide."""
        code = material_code.upper()
        rk = f"flux:prices:av:{code}"
        cached = _flux_redis_get(rk)
        if cached:
            return jsonify(cached)
        # Fallback live léger (AV proxy est rapide)
        try:
            data = alpha_vantage_client.get_material_price_proxy(code)
            if data:
                result = {"success": True, "data": data}
                _flux_redis_set(rk, result, 10800)
                return jsonify(result)
            return jsonify({"success": False, "error": f"Pas de proxy pour {code}"}), 404
        except Exception as e:
            logger.error(f"Erreur Alpha Vantage material {code}: {e}")
            return jsonify(_WARMING)

    @flux_bp.route("/api/alpha-vantage/forex/<from_currency>/<to_currency>")
    def api_av_forex(from_currency: str, to_currency: str) -> Any:
        """Taux de change — Redis first, live+cache fallback (TTL 1h)."""
        frm, to = from_currency.upper(), to_currency.upper()
        rk = f"flux:prices:av:forex:{frm}_{to}"
        cached = _flux_redis_get(rk)
        if cached:
            return jsonify(cached)
        try:
            data = alpha_vantage_client.get_exchange_rate(frm, to)
            if data:
                result = {"success": True, "data": data}
                _flux_redis_set(rk, result, 3600)  # TTL 1h
                return jsonify(result)
            return jsonify({"success": False, "error": f"Taux {frm}/{to} non disponible"}), 404
        except Exception as e:
            logger.error(f"Erreur forex {frm}/{to}: {e}")
            return jsonify({"success": False, "error": str(e)}), 500

    # ============================================================
    # ROUTES FRED (indicateurs macro US)
    # ============================================================

    @flux_bp.route("/api/fred/series/<series_id>")
    def api_fred_series(series_id: str) -> Any:
        """Série FRED — Redis first, live+cache fallback (TTL 25h)."""
        sid = series_id.upper()
        rk = f"flux:macro:fred:series:{sid}"
        cached = _flux_redis_get(rk)
        if cached:
            return jsonify(cached)
        try:
            limit = int(request.args.get("limit", 12))
            data = fred_client.get_series(sid, limit=limit)
            if data:
                result = {"success": True, "data": data}
                _flux_redis_set(rk, result, 90000)  # TTL 25h
                return jsonify(result)
            return jsonify({"success": False, "error": f"Serie {sid} non disponible"}), 404
        except Exception as e:
            logger.error(f"Erreur FRED {sid}: {e}")
            return jsonify({"success": False, "error": str(e)}), 500

    @flux_bp.route("/api/fred/group/<group_name>")
    def api_fred_group(group_name: str) -> Any:
        """Groupe de séries FRED — Redis first, live+cache fallback (TTL 25h)."""
        grp = group_name.lower()
        rk = f"flux:macro:fred:group:{grp}"
        cached = _flux_redis_get(rk)
        if cached:
            return jsonify(cached)
        try:
            data = fred_client.get_group(grp)
            if data:
                result = {"success": True, "group": group_name,
                          "series_count": len(data), "data": data}
                _flux_redis_set(rk, result, 90000)
                return jsonify(result)
            return jsonify({"success": False, "error": f"Groupe {grp} inconnu"}), 404
        except Exception as e:
            logger.error(f"Erreur FRED group {grp}: {e}")
            return jsonify({"success": False, "error": str(e)}), 500

    @flux_bp.route("/api/fred/snapshot")
    def api_fred_snapshot() -> Any:
        """Snapshot macro FRED — cache-only (Celery 6h)."""
        cached = _flux_redis_get("flux:macro:fred:snapshot")
        if cached:
            return jsonify(cached)
        return jsonify(_WARMING)

    @flux_bp.route("/api/fred/commodities")
    def api_fred_commodities() -> Any:
        """PPI commodités FRED — cache-only (Celery 6h)."""
        cached = _flux_redis_get("flux:macro:fred:commodities")
        if cached:
            return jsonify(cached)
        return jsonify(_WARMING)

    @flux_bp.route("/api/fred/risk")
    def api_fred_risk() -> Any:
        """Indicateurs de risque FRED — cache-only (Celery 6h)."""
        cached = _flux_redis_get("flux:macro:fred:risk")
        if cached:
            return jsonify(cached)
        return jsonify(_WARMING)

    @flux_bp.route("/api/fred/trade")
    def api_fred_trade() -> Any:
        """Balance commerciale FRED — cache-only (Celery 6h)."""
        cached = _flux_redis_get("flux:macro:fred:trade")
        if cached:
            return jsonify(cached)
        return jsonify(_WARMING)

    # ============================================================
    # ROUTES COMTRADE (commerce international)
    # ============================================================

    @flux_bp.route("/api/comtrade/<material_code>")
    def api_comtrade_data(material_code: str) -> Any:
        """Données COMTRADE — cache-only (Celery quotidien 7h)."""
        code = material_code.upper()
        region = request.args.get("region", "EU27")
        rk = f"flux:trade:comtrade:{code}"
        cached = _flux_redis_get(rk)
        if cached:
            return jsonify(cached)
        return jsonify(_WARMING)

    @flux_bp.route("/api/comtrade/test")
    def api_comtrade_test() -> Any:
        """Statut COMTRADE — vérifie si le cache est peuplé."""
        has_data = _flux_redis_get("flux:trade:comtrade:NEODYMIUM") is not None
        return jsonify({
            "success": True,
            "cache_populated": has_data,
            "api_key_configured": bool(os.getenv('COMTRADE_API_KEY'))
        })

    # ============================================================
    # ROUTES AKSHARE (marches asiatiques)
    # ============================================================

    def _require_akshare():
        """Guard : retourne True si akshare_client est disponible, sinon retourne une Response 503."""
        if akshare_client is None:
            return jsonify({"success": False, "error": "AkShare indisponible — connecteur non initialisé"}), 503
        return None

    @flux_bp.route("/api/akshare/index/<index_code>")
    def api_akshare_index(index_code: str) -> Any:
        """Indice asiatique — Redis first, live+cache fallback (TTL 4h)."""
        guard = _require_akshare()
        if guard:
            return guard
        code = index_code.lower()
        rk = f"flux:prices:ak:index:{code}"
        cached = _flux_redis_get(rk)
        if cached:
            return jsonify(cached)
        try:
            data = akshare_client.get_index_data(code)
            if data and data.get('success'):
                result = {"success": True, "data": data}
                _flux_redis_set(rk, result, 14400)  # TTL 4h
                return jsonify(result)
            return jsonify({"success": False, "error": f"Indice {code} non disponible"}), 404
        except Exception as e:
            logger.error(f"Erreur AkShare index {code}: {e}")
            return jsonify({"success": False, "error": str(e)}), 500

    @flux_bp.route("/api/akshare/stock/<stock_code>")
    def api_akshare_stock(stock_code: str) -> Any:
        """Action A-share chinoise — Redis first, live+cache fallback (TTL 4h)."""
        guard = _require_akshare()
        if guard:
            return guard
        rk = f"flux:prices:ak:stock:{stock_code}"
        cached = _flux_redis_get(rk)
        if cached:
            return jsonify(cached)
        try:
            data = akshare_client.get_stock_data(stock_code)
            if data and data.get('success'):
                result = {"success": True, "data": data}
                _flux_redis_set(rk, result, 14400)
                return jsonify(result)
            return jsonify({"success": False, "error": f"Action {stock_code} non disponible"}), 404
        except Exception as e:
            logger.error(f"Erreur AkShare stock {stock_code}: {e}")
            return jsonify({"success": False, "error": str(e)}), 500

    @flux_bp.route("/api/akshare/summary")
    def api_akshare_summary() -> Any:
        """Résumé marché asiatique — cache-only (Celery 3h)."""
        guard = _require_akshare()
        if guard:
            return guard
        cached = _flux_redis_get("flux:prices:ak:summary")
        if cached:
            return jsonify(cached)
        return jsonify(_WARMING)

    @flux_bp.route("/api/akshare/main-indices")
    def api_akshare_main_indices() -> Any:
        """Indices principaux asiatiques — cache-only (Celery 3h)."""
        guard = _require_akshare()
        if guard:
            return guard
        cached = _flux_redis_get("flux:prices:ak:main_indices")
        if cached:
            return jsonify(cached)
        return jsonify(_WARMING)

    @flux_bp.route("/api/akshare/material/<material_code>")
    def api_akshare_material(material_code: str) -> Any:
        """Matériau via actions chinoises — Redis first, live+cache (TTL 4h)."""
        guard = _require_akshare()
        if guard:
            return guard
        code = material_code.upper()
        rk = f"flux:prices:ak:material:{code}"
        cached = _flux_redis_get(rk)
        if cached:
            return jsonify(cached)
        try:
            from .akshare_material_mapping import get_chinese_stocks_for_material
            material_info = get_chinese_stocks_for_material(code)
            if not material_info:
                return jsonify({"success": False, "error": f"Pas de mapping pour {code}"}), 404
            stocks_data = []
            for sc in material_info.get('stocks', []):
                sd = akshare_client.get_stock_data(sc)
                if sd.get('success'):
                    stocks_data.append(sd)
            index_code = material_info.get('index')
            index_data = akshare_client.get_index_data(index_code) if index_code else None
            future_data = None
            try:
                future_data = akshare_client.get_strategic_material_future(code)
            except Exception:
                pass
            result = {
                "success": True, "material": code,
                "sector": material_info.get('sector'),
                "description": material_info.get('description'),
                "stocks_count": len(stocks_data), "stocks": stocks_data,
                "sector_index": index_data, "commodity_future": future_data
            }
            _flux_redis_set(rk, result, 14400)
            return jsonify(result)
        except Exception as e:
            logger.error(f"Erreur AkShare material {code}: {e}")
            return jsonify({"success": False, "error": str(e)}), 500

    @flux_bp.route("/api/akshare/futures")
    def api_akshare_futures() -> Any:
        """Futures chinoises — cache-only (Celery 3h)."""
        guard = _require_akshare()
        if guard:
            return guard
        cached = _flux_redis_get("flux:prices:ak:futures:all")
        if cached:
            return jsonify(cached)
        return jsonify(_WARMING)

    @flux_bp.route("/api/akshare/futures/<commodity>")
    def api_akshare_future_detail(commodity: str) -> Any:
        """Future chinois détail — Redis first, live+cache (TTL 4h)."""
        guard = _require_akshare()
        if guard:
            return guard
        rk = f"flux:prices:ak:futures:{commodity}"
        cached = _flux_redis_get(rk)
        if cached:
            return jsonify(cached)
        try:
            data = akshare_client.get_commodity_future(commodity)
            if data and data.get('success'):
                result = {"success": True, "data": data}
                _flux_redis_set(rk, result, 14400)
                return jsonify(result)
            return jsonify({"success": False, "error": f"Future {commodity} non disponible"}), 404
        except Exception as e:
            logger.error(f"Erreur AkShare future {commodity}: {e}")
            return jsonify({"success": False, "error": str(e)}), 500

    # ============================================================
    # ROUTES YFINANCE (marches mondiaux)
    # ============================================================

    @flux_bp.route("/api/yfinance/index/<symbol>")
    def api_yfinance_index(symbol: str) -> Any:
        """Indice mondial — Redis first, live+cache (TTL 3h)."""
        sym = symbol.upper()
        rk = f"flux:prices:yf:index:{sym}"
        cached = _flux_redis_get(rk)
        if cached:
            return jsonify(cached)
        try:
            data = yfinance_client.get_index_data(sym)
            if data and data.get('success'):
                result = {"success": True, "data": data}
                _flux_redis_set(rk, result, 10800)
                return jsonify(result)
            return jsonify({"success": False, "error": f"Indice {sym} non disponible"}), 404
        except Exception as e:
            logger.error(f"Erreur yFinance index {sym}: {e}")
            return jsonify({"success": False, "error": str(e)}), 500

    @flux_bp.route("/api/yfinance/commodity/<symbol>")
    def api_yfinance_commodity(symbol: str) -> Any:
        """Commodité — Redis first, live+cache (TTL 3h)."""
        sym = symbol.upper()
        rk = f"flux:prices:yf:commodity:{sym}"
        cached = _flux_redis_get(rk)
        if cached:
            return jsonify(cached)
        try:
            data = yfinance_client.get_commodity_data(sym)
            if data and data.get('success'):
                result = {"success": True, "data": data}
                _flux_redis_set(rk, result, 10800)
                return jsonify(result)
            return jsonify({"success": False, "error": f"Commodite {sym} non disponible"}), 404
        except Exception as e:
            logger.error(f"Erreur yFinance commodity {sym}: {e}")
            return jsonify({"success": False, "error": str(e)}), 500

    @flux_bp.route("/api/yfinance/stock/<symbol>")
    def api_yfinance_stock(symbol: str) -> Any:
        """Action stratégique — Redis first, live+cache (TTL 3h)."""
        sym = symbol.upper()
        rk = f"flux:prices:yf:stock:{sym}"
        cached = _flux_redis_get(rk)
        if cached:
            return jsonify(cached)
        try:
            data = yfinance_client.get_strategic_stock_data(sym)
            if data and data.get('success'):
                result = {"success": True, "data": data}
                _flux_redis_set(rk, result, 10800)
                return jsonify(result)
            return jsonify({"success": False, "error": f"Action {sym} non disponible"}), 404
        except Exception as e:
            logger.error(f"Erreur yFinance stock {sym}: {e}")
            return jsonify({"success": False, "error": str(e)}), 500

    @flux_bp.route("/api/yfinance/all-indices")
    def api_yfinance_all_indices() -> Any:
        """Tous les indices — cache-only (Celery 2h)."""
        cached = _flux_redis_get("flux:prices:yf:all_indices")
        if cached:
            return jsonify(cached)
        return jsonify(_WARMING)

    @flux_bp.route("/api/yfinance/all-materials")
    def api_yfinance_all_materials() -> Any:
        """Toutes les commodités stratégiques — cache-only (Celery 2h)."""
        cached = _flux_redis_get("flux:prices:yf:all_materials")
        if cached:
            return jsonify(cached)
        return jsonify(_WARMING)

    @flux_bp.route("/api/yfinance/historical/<symbol>")
    def api_yfinance_historical(symbol: str) -> Any:
        """Historique — Redis first, live+cache (TTL 6h)."""
        sym = symbol.upper()
        period = request.args.get("period", "6mo")
        rk = f"flux:prices:yf:hist:{sym}:{period}"
        cached = _flux_redis_get(rk)
        if cached:
            return jsonify(cached)
        try:
            data = yfinance_client.get_historical_data(sym, period=period)
            if data and data.get('success'):
                result = {"success": True, "data": data}
                _flux_redis_set(rk, result, 21600)  # TTL 6h
                return jsonify(result)
            return jsonify({"success": False, "error": f"Historique non disponible pour {sym}"}), 404
        except Exception as e:
            logger.error(f"Erreur yFinance historical {sym}: {e}")
            return jsonify({"success": False, "error": str(e)}), 500

    # ============================================================
    # ROUTES RISQUES APPROVISIONNEMENT MÉTAUX STRATÉGIQUES
    # ============================================================

    # Import de l'analyseur de risques d'approvisionnement
    try:
        from .strategic_supply_risk import StrategicSupplyRiskAnalyzer
        supply_risk_analyzer = StrategicSupplyRiskAnalyzer(gdelt_connector=gdelt_client)
        supply_risk_available = True
        logger.info("[OK] StrategicSupplyRiskAnalyzer initialisé")
    except Exception as e:
        supply_risk_analyzer = None
        supply_risk_available = False
        logger.warning(f"[WARN] Service risques approvisionnement non disponible: {e}")

    @flux_bp.route("/api/supply-risk/dashboard")
    def api_supply_risk_dashboard() -> Any:
        """
        Dashboard complet des risques d'approvisionnement en métaux stratégiques

        Returns:
            - summary: Vue d'ensemble (total métaux, critiques, alertes)
            - critical_metals: Métaux critiques triés par score de risque
            - geopolitical_tensions: Tensions géopolitiques actives
            - supply_chains: Chaînes d'approvisionnement vulnérables
            - alerts: Alertes actives
        """
        if not supply_risk_available:
            return jsonify({
                "success": False,
                "error": "Service risques approvisionnement non disponible"
            }), 503

        try:
            dashboard = supply_risk_analyzer.get_supply_risk_dashboard()
            return jsonify(dashboard)
        except Exception as e:
            logger.error(f"[SUPPLY_RISK] Erreur dashboard: {e}", exc_info=True)
            return jsonify({
                "success": False,
                "error": str(e)
            }), 500

    @flux_bp.route("/api/supply-risk/metal/<metal_id>")
    def api_supply_risk_metal(metal_id: str) -> Any:
        """
        Analyse détaillée du risque d'approvisionnement pour un métal spécifique

        Args:
            metal_id: Identifiant du métal (lithium, cobalt, cuivre, etc.)

        Returns:
            - risk_analysis: Score global, niveau, menaces, régions à risque
            - production_data: Données de production mondiale
            - geopolitical_risks: Risques géopolitiques détaillés
            - substitutes: Possibilités de substitution
            - gdelt_events: Événements GDELT récents (si disponible)
        """
        if not supply_risk_available:
            return jsonify({
                "success": False,
                "error": "Service risques approvisionnement non disponible"
            }), 503

        try:
            risk_analysis = supply_risk_analyzer.get_metal_supply_risk(metal_id.lower())
            return jsonify(risk_analysis)
        except Exception as e:
            logger.error(f"[SUPPLY_RISK] Erreur analyse {metal_id}: {e}", exc_info=True)
            return jsonify({
                "success": False,
                "error": str(e)
            }), 500

    # ============================================================
    # ROUTES ALERTES FLUXSTRATEGIQUES
    # ============================================================

    # Import du service d'alertes — passer db_manager pour eviter le fallback SQLite corrompu
    try:
        from .alerts_integration import get_flux_alerts_service
        alerts_service = get_flux_alerts_service(db_manager=db_manager)
        alerts_available = True
    except ImportError:
        alerts_service = None
        alerts_available = False
        logger.warning("[WARN] Service alertes FluxStrategiques non disponible")

    @flux_bp.route("/api/alerts")
    def api_flux_alerts() -> Any:
        """Recupere les alertes FluxStrategiques"""
        if not alerts_available:
            return jsonify({"success": False, "error": "Service non disponible"}), 503

        hours = int(request.args.get("hours", 24))
        material = request.args.get("material")
        severity = request.args.get("severity")
        category = request.args.get("category")
        limit = int(request.args.get("limit", 50))

        alerts = alerts_service.get_alerts(
            hours=hours,
            material_code=material,
            severity=severity,
            category=category,
            limit=limit
        )

        return jsonify({
            "success": True,
            "source": "FluxStrategiques",
            "count": len(alerts),
            "alerts": alerts
        })

    @flux_bp.route("/api/alerts/count")
    def api_flux_alerts_count() -> Any:
        """Compte les alertes par severite"""
        if not alerts_available:
            return jsonify({"success": False, "error": "Service non disponible"}), 503

        hours = int(request.args.get("hours", 24))
        counts = alerts_service.get_alerts_count(hours=hours)

        return jsonify({
            "success": True,
            "timeframe_hours": hours,
            "counts": counts
        })

    @flux_bp.route("/api/alerts/status")
    def api_flux_alerts_status() -> Any:
        """Dernier passage du générateur d'alertes (trace Redis écrite par la tâche Celery).

        Sans cela, « le générateur a tourné et n'a rien trouvé » est indiscernable de « il n'a jamais tourné » : la page
        affichait « Aucune alerte détectée » avec une pastille verte dans les deux cas (audit alertes, 7 octobre 2026).
        """
        from .alerts_integration import summarize_last_run
        return jsonify({"success": True, **summarize_last_run(_flux_redis_get("flux:alerts:last_run"))})

    @flux_bp.route("/api/alerts/generate", methods=["POST"])
    @login_quota('job')
    def api_trigger_alert_generation() -> Any:
        """Déclenche manuellement la génération d'alertes (sans attendre le job toutes les 30min)."""
        try:
            from .alerts_generator import FluxAlertsGenerator
            generator = FluxAlertsGenerator()
            result = generator.run()
            return jsonify({"success": True, "generated": result or 0})
        except Exception as e:
            logger.error(f"Erreur génération alertes manuelle: {e}")
            return jsonify({"success": False, "error": str(e)}), 500

    @flux_bp.route("/api/alerts", methods=["POST"])
    @superadmin_required     # audit alertes : ouverte aux anonymes (écriture globale + XSS stockée) ; aucune page n'appelle cette route
    def api_publish_alert() -> Any:
        """Publie une nouvelle alerte"""
        if not alerts_available:
            return jsonify({"success": False, "error": "Service non disponible"}), 503

        data = request.get_json(silent=True) or {}

        title = data.get("title", "").strip()
        if not title:
            return jsonify({"success": False, "error": "Titre requis"}), 400

        alert_id = alerts_service.publish_alert(
            title=title,
            description=data.get("description", ""),
            material_code=data.get("material_code"),
            severity=data.get("severity", "warning"),
            category=data.get("category", "supply_chain"),
            source=data.get("source", "MANUAL"),
            region=data.get("region", "EU27"),
            score=data.get("score"),
            metadata=data.get("metadata")
        )

        if alert_id:
            return jsonify({"success": True, "alert_id": alert_id})
        else:
            return jsonify({"success": False, "error": "Erreur publication"}), 500

    @flux_bp.route("/api/alerts/<int:alert_id>/acknowledge", methods=["POST"])
    @superadmin_required     # le drapeau « acquittée » est global (une alerte pour tout le monde) : réservé au super-admin
    def api_acknowledge_alert(alert_id: int) -> Any:
        """Acquitte une alerte"""
        if not alerts_available:
            return jsonify({"success": False, "error": "Service non disponible"}), 503

        success = alerts_service.acknowledge_alert(alert_id)
        if success:
            return jsonify({"success": True})
        else:
            return jsonify({"success": False, "error": "Alerte non trouvee"}), 404

    logger.info("[OK] Blueprint flux_strategiques cree")
    logger.info(f"   URL-prefix   : {flux_bp.url_prefix}")
    logger.info(f"   Nombre de routes enregistrées : {len(flux_bp.deferred_functions)}")

    return flux_bp
