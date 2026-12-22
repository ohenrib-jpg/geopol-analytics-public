# -*- coding: utf-8 -*-
"""
FluxStrategiques - Generateur d'alertes automatique

Job background qui scanne periodiquement les sources de donnees
et publie des alertes dans la table flux_strategiques_alerts.

Sources exploitees :
  1. GDELT — articles supply-chain avec mots-cles disruptifs
  2. RSS   — articles locaux (scope geographique utilisateur)
  3. Prix  — variations anormales yFinance / AKShare
  4. Sanctions — pays producteurs sous sanctions (si disponible)

Appele par scheduled_jobs.py toutes les 30 minutes.
"""

import logging
import os
import sqlite3
import time
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional
from Flask.utils.redis_cache import redis_get as _rc_get
from .gdelt_severity import severity_from_tone

logger = logging.getLogger(__name__)

# Materiaux prioritaires pour le scan (les plus critiques)
PRIORITY_MATERIALS = [
    "NEODYMIUM", "DYSPROSIUM", "GALLIUM", "GERMANIUM",
    "LITHIUM", "COBALT", "NICKEL", "COPPER", "GRAPHITE",
    "SILICON", "TERBIUM", "MANGANESE",
]

# Seuils pour declenchement d'alertes
THRESHOLDS = {
    "gdelt_risk_critical": 65,      # Score GDELT >= 65 → alerte critical
    "gdelt_risk_high": 45,          # Score GDELT >= 45 → alerte high
    "rss_risk_critical": 60,        # Score RSS >= 60 → alerte critical
    "rss_risk_high": 40,            # Score RSS >= 40 → alerte high
    "price_change_critical": 8.0,   # Variation prix >= 8% → critical
    "price_change_high": 4.0,       # Variation prix >= 4% → high
    "rss_supply_chain_min": 2,      # Min mentions supply-chain pour alerte RSS
}

# Duree de deduplication : pas de doublon si titre similaire < X heures
DEDUP_HOURS = 12


class FluxAlertsGenerator:
    """
    Generateur d'alertes pour le module Flux Strategiques.
    Concu pour etre appele periodiquement par le scheduler.
    """

    def __init__(self, app=None):
        """
        Args:
            app: Instance Flask (optionnel, pour acces au contexte)
        """
        self.app = app
        self._alerts_service = None
        self._gdelt_client = None
        self._rss_enricher = None
        self._yfinance_client = None
        self._skipped_gdelt: Dict[str, str] = {}      # matériau → raison pour laquelle GDELT n'a produit aucune synthèse

    @property
    def alerts_service(self):
        if self._alerts_service is None:
            from .alerts_integration import get_flux_alerts_service
            # Base partagée de l'application quand on la connaît (worker Celery : sans cela le service retombe sur un
            # SQLite local que le site web ne lit jamais)
            db_manager = self.app.config.get('economic_db_manager') if self.app else None
            self._alerts_service = get_flux_alerts_service(db_manager=db_manager)
        return self._alerts_service

    @property
    def gdelt_client(self):
        if self._gdelt_client is None:
            # Priorite au connecteur structure (Events API) depuis le contexte Flask
            try:
                if self.app:
                    self._gdelt_client = self.app.config.get('gdelt_structured_connector')
                else:
                    from flask import current_app
                    self._gdelt_client = current_app.config.get('gdelt_structured_connector')
            except RuntimeError:
                pass  # Hors contexte request
            # Fallback vers l'ancien connecteur si le nouveau n'est pas disponible
            if self._gdelt_client is None:
                try:
                    from Flask.modules.economic.connectors.gdelt import GDELTStructuredConnector
                    self._gdelt_client = GDELTStructuredConnector()
                except Exception as e:
                    # Avant : alias d'import erroné → NameError avalé → source GDELT muette sans un mot dans le journal
                    logger.warning(f"[ALERTS_GEN] Connecteur GDELT indisponible: {e}")
        return self._gdelt_client

    @property
    def rss_enricher(self):
        if self._rss_enricher is None:
            try:
                from .indicators.rss_enricher import RSSMaterialEnricher
                self._rss_enricher = RSSMaterialEnricher(db_manager=self.app.config.get('db_manager') if self.app else None)
            except Exception as e:
                logger.warning(f"[ALERTS_GEN] RSSMaterialEnricher indisponible: {e}")
        return self._rss_enricher

    @property
    def yfinance_client(self):
        if self._yfinance_client is None:
            try:
                # Utiliser l'orchestrateur de marché si disponible
                if self.app:
                    orchestrator = self.app.config.get('market_orchestrator')
                    if orchestrator:
                        self._yfinance_client = orchestrator
                        return self._yfinance_client

                # Fallback : YFinanceConnector direct
                from Flask.modules.economic.connectors.yfinance import YFinanceConnector
                self._yfinance_client = YFinanceConnector()
            except Exception as e:
                logger.warning(f"[ALERTS_GEN] YFinanceConnector indisponible: {e}")
        return self._yfinance_client

    @staticmethod
    def _symbol_price(yf, ticker):
        """Prix d'un symbole. L'orchestrateur de marché accepte `module=` ; le YFinanceConnector brut non : l'appel
        unique avec `module=` levait une TypeError avalée et AUCUNE alerte de prix n'était jamais créée."""
        import inspect
        try:
            accepts_module = 'module' in inspect.signature(yf.get_any_symbol_price).parameters
        except (TypeError, ValueError):
            accepts_module = False
        return yf.get_any_symbol_price(ticker, module='alerts') if accepts_module else yf.get_any_symbol_price(ticker)

    def unavailable_sources(self):
        """Sources dont le client est introuvable dans ce processus (elles produiraient 0 alerte sans le dire)."""
        return [name for name, client in (('gdelt', self.gdelt_client), ('rss', self.rss_enricher),
                                          ('prix', self.yfinance_client)) if client is None]

    def run(self):
        """
        Point d'entree principal — lance un cycle complet de generation.
        Appele par le scheduler toutes les 30 min.
        """
        start = time.time()
        logger.info("[ALERTS_GEN] Debut du cycle de generation d'alertes...")
        self._skipped_gdelt = {}

        stats = {
            "gdelt_alerts": 0,
            "rss_alerts": 0,
            "price_alerts": 0,
            "risk_alerts": 0,
            "skipped_dedup": 0,
            "errors": 0,
        }

        for material_code in PRIORITY_MATERIALS:
            try:
                # 1. Alertes GDELT (articles supply-chain)
                stats["gdelt_alerts"] += self._scan_gdelt(material_code)

                # 2. Alertes RSS (signal local utilisateur)
                stats["rss_alerts"] += self._scan_rss(material_code)

                # 3. Alertes prix (variations anormales)
                stats["price_alerts"] += self._scan_prices(material_code)

                # 4. Alertes score de risque (depuis Redis precompute)
                stats["risk_alerts"] += self._scan_risk_scores(material_code)

            except Exception as e:
                logger.error(f"[ALERTS_GEN] Erreur pour {material_code}: {e}")
                stats["errors"] += 1

        # Nettoyage des alertes anciennes (> 30 jours)
        try:
            self.alerts_service.cleanup_old_alerts(days=30)
        except Exception:
            pass

        stats["gdelt_skipped"] = dict(self._skipped_gdelt)
        stats["unavailable"] = self.unavailable_sources()
        if stats["unavailable"]:
            logger.warning(f"[ALERTS_GEN] Sources indisponibles dans ce processus (0 alerte de leur part) : {stats['unavailable']}")
        elapsed = round(time.time() - start, 1)
        total = stats["gdelt_alerts"] + stats["rss_alerts"] + stats["price_alerts"] + stats["risk_alerts"]
        logger.info(
            f"[ALERTS_GEN] Cycle termine en {elapsed}s — "
            f"{total} alertes generees "
            f"(GDELT:{stats['gdelt_alerts']}, RSS:{stats['rss_alerts']}, "
            f"Prix:{stats['price_alerts']}, Risque:{stats['risk_alerts']}, "
            f"Erreurs:{stats['errors']})"
        )
        return stats

    # ------------------------------------------------------------------
    # Source 1 : GDELT — articles supply-chain
    # ------------------------------------------------------------------

    def _scan_gdelt(self, material_code: str) -> int:
        """Scanne GDELT pour un materiau et publie les alertes.

        NOTE (2026-05-23): lit les données pré-calculées dans Redis
        (flux:gdelt:risk:{CODE}) au lieu de faire des appels API directs.
        Les données sont alimentées par precompute_flux_gdelt_signals (8h/20h).
        Fallback sur appel API direct si Redis vide.
        """
        count = 0
        try:
            gdelt = self.gdelt_client
            if gdelt is None:
                return 0

            # Lire les risk_data pré-calculées depuis Redis+tier2
            risk_data = None
            try:
                risk_data = _rc_get(f"flux:gdelt:risk:{material_code}")
            except Exception:
                pass

            # Fallback API si Redis vide (premier lancement ou cache expiré)
            if not risk_data:
                risk_data = gdelt.get_geopolitical_risk(material_code, days=7)

            if not risk_data or risk_data.get("success") is False:
                self._skipped_gdelt[material_code] = (risk_data or {}).get("error") or "aucune donnée GDELT"
                return 0

            # Entrée de cache écrite avant la correction (sans `components`) : son score 50 + 0 + 20 n'est pas vérifiable
            # (ton absent lu comme 0, pays « Unknown » lu comme concentration) ; elle s'éteint seule à l'expiration (8 h)
            if "components" not in risk_data:
                self._skipped_gdelt[material_code] = "entrée antérieure à la correction du score : non vérifiable"
                return 0

            # Score absent (composante non mesurée) : aucune alerte de synthèse, et jamais de valeur « par défaut » (avant : 50)
            risk_score = risk_data.get("risk_score")
            if risk_score is None:
                self._skipped_gdelt[material_code] = risk_data.get("reason") or "score GDELT absent"

            # Construire les alertes depuis les details du risk_data
            raw_alerts = []
            if risk_data.get('details'):
                for detail in risk_data.get('details', []):
                    tone = detail.get('tone')
                    sev = severity_from_tone(tone)
                    if sev is None:
                        continue            # sans ton, un article n'a pas de gravité : ce n'est pas une alerte
                    raw_alerts.append({
                        'severity': sev,
                        'title': detail.get('title', ''),
                        'country': detail.get('country', ''),
                        'tone': tone,
                        'source_url': detail.get('source_url', ''),
                        'date': detail.get('date', ''),
                    })
            if not raw_alerts:
                return 0

            # Determiner la severite globale
            if risk_score is None:
                severity = None
            elif risk_score >= THRESHOLDS["gdelt_risk_critical"]:
                severity = "critical"
            elif risk_score >= THRESHOLDS["gdelt_risk_high"]:
                severity = "high"
            else:
                # Pas d'alerte si risque modere
                # Mais on publie quand meme les alertes individuelles critiques
                severity = None

            # Publier les alertes individuelles (articles avec keywords disruptifs)
            for alert in raw_alerts:
                sev = alert.get("severity", "MEDIUM")

                # Ne publier que les articles CRITICAL ou HIGH
                if sev not in ("CRITICAL", "HIGH"):
                    continue

                alert_severity = "critical" if sev == "CRITICAL" else "high"
                short_title = (alert.get("title", "") or "")[:50]
                title = f"GDELT: {material_code} — {short_title}"
                description = alert.get("title", "")

                if self._is_duplicate(material_code, title):
                    continue

                alert_id = self.alerts_service.publish_alert(
                    title=title,
                    description=description,
                    material_code=material_code,
                    severity=alert_severity,
                    category="geopolitical",
                    source="GDELT",
                    score=risk_score,
                    metadata={
                        "url": alert.get("source_url", ""),
                        "country": alert.get("country", ""),
                        "tone": alert.get("tone", 0),
                    }
                )
                if alert_id:
                    count += 1

            # Publier une alerte de synthese si risque global eleve
            if severity and risk_data:
                synth_title = f"Risque GDELT {severity.upper()}: {material_code}"
                if not self._is_duplicate(material_code, synth_title):
                    synth_id = self.alerts_service.publish_alert(
                        title=synth_title,
                        description=(
                            f"Score de risque geopolitique: {risk_score:.0f}/100. "
                            f"{len(raw_alerts)} articles detectes avec mots-cles disruptifs. "
                            f"Evenements: {risk_data.get('events_count', 'N/A')}."
                        ),
                        material_code=material_code,
                        severity=severity,
                        category="geopolitical",
                        source="GDELT_SYNTHESIS",
                        score=risk_score,
                        metadata=risk_data,
                    )
                    if synth_id:
                        count += 1

        except Exception as e:
            logger.error(f"[ALERTS_GEN] Erreur GDELT {material_code}: {e}")

        return count

    # ------------------------------------------------------------------
    # Source 2 : RSS — signal local (scope geographique utilisateur)
    # ------------------------------------------------------------------

    def _scan_rss(self, material_code: str) -> int:
        """
        Scanne les articles RSS pour un materiau.
        Le score RSS reflete le scope geographique configure par l'utilisateur
        via ses sources RSS — c'est un signal localise (ex: perception FR du risque).
        """
        count = 0
        try:
            enricher = self.rss_enricher
            if enricher is None:
                return 0

            signal = enricher.get_material_rss_signal(material_code, days=7)
            if signal is None:
                return 0

            metrics = signal.get("metrics", {})
            risk_indicator = metrics.get("risk_indicator", 0)
            article_count = metrics.get("article_count", 0)
            supply_chain_hits = metrics.get("supply_chain_mentions", 0)
            negative_count = metrics.get("negative_count", 0)

            # Conditions de declenchement
            if risk_indicator < THRESHOLDS["rss_risk_high"]:
                return 0

            if supply_chain_hits < THRESHOLDS["rss_supply_chain_min"]:
                return 0

            # Severite
            if risk_indicator >= THRESHOLDS["rss_risk_critical"]:
                severity = "critical"
            else:
                severity = "high"

            title = f"Signal RSS {severity.upper()}: {material_code}"

            if self._is_duplicate(material_code, title):
                return 0

            # Construire la description avec le contexte scope utilisateur
            desc_parts = [
                f"Score signal RSS: {risk_indicator:.0f}/100",
                f"{article_count} articles analyses (sources utilisateur)",
                f"{supply_chain_hits} mentions supply-chain",
                f"{negative_count} articles a tonalite negative",
            ]

            alert_id = self.alerts_service.publish_alert(
                title=title,
                description=". ".join(desc_parts),
                material_code=material_code,
                severity=severity,
                category="supply_chain",
                source="RSS_INTERNAL",
                score=risk_indicator,
                metadata={
                    "article_count": article_count,
                    "supply_chain_mentions": supply_chain_hits,
                    "negative_count": negative_count,
                    "avg_tone": metrics.get("avg_tone", 0),
                    "source_scope": "user_rss_feeds",
                    "note": "Score RSS reflete le perimetre geographique "
                            "des flux configures par l'utilisateur",
                }
            )
            if alert_id:
                count += 1

        except Exception as e:
            logger.error(f"[ALERTS_GEN] Erreur RSS {material_code}: {e}")

        return count

    # ------------------------------------------------------------------
    # Source 3 : Prix — variations anormales
    # ------------------------------------------------------------------

    def _scan_prices(self, material_code: str) -> int:
        """Detecte les variations de prix anormales via yFinance."""
        count = 0
        try:
            yf = self.yfinance_client
            if yf is None:
                return 0

            # Mapping materiau → ticker(s) proxy
            ticker = self._get_price_ticker(material_code)
            if not ticker:
                return 0

            # Recuperer les prix recents
            price_data = None
            try:
                price_data = self._symbol_price(yf, ticker)
            except Exception as e:
                logger.warning(f"[ALERTS_GEN] Prix {ticker} indisponible: {e}")

            if not price_data or not price_data.get("success"):
                return 0

            current_price = price_data.get("current_price", 0)
            change_pct_raw = price_data.get("change_percent", 0)

            if not current_price:
                return 0

            # Recalculer previous_close depuis current_price et change_percent
            # change_percent = ((current - prev) / prev) * 100
            # => prev = current / (1 + change_pct/100)
            if change_pct_raw != 0:
                previous_close = current_price / (1 + change_pct_raw / 100)
            else:
                previous_close = current_price

            # change_percent est déjà en % (ex: 2.5 = +2.5%)
            change_pct = abs(change_pct_raw)
            direction = "hausse" if change_pct_raw > 0 else "baisse"

            # Seuils
            if change_pct >= THRESHOLDS["price_change_critical"]:
                severity = "critical"
            elif change_pct >= THRESHOLDS["price_change_high"]:
                severity = "high"
            else:
                return 0

            title = f"Prix {severity.upper()}: {material_code} ({ticker})"

            if self._is_duplicate(material_code, title):
                return 0

            alert_id = self.alerts_service.publish_alert(
                title=title,
                description=(
                    f"Variation de {change_pct:.1f}% en {direction} "
                    f"({previous_close:.2f} → {current_price:.2f}). "
                    f"Proxy ETF/ticker: {ticker}."
                ),
                material_code=material_code,
                severity=severity,
                category="price_volatility",
                source="YFINANCE",
                score=min(100, change_pct * 5),  # Normaliser en 0-100
                metadata={
                    "ticker": ticker,
                    "current_price": current_price,
                    "previous_close": round(previous_close, 2),
                    "change_pct": round(change_pct, 2),
                    "direction": direction,
                }
            )
            if alert_id:
                count += 1

        except Exception as e:
            logger.error(f"[ALERTS_GEN] Erreur prix {material_code}: {e}")

        return count

    # ------------------------------------------------------------------
    # Source 4 : Scores de risque Redis (precomputes par Celery)
    # ------------------------------------------------------------------

    def _scan_risk_scores(self, material_code: str) -> int:
        """Genere des alertes depuis les scores precomputes en Redis."""
        count = 0
        try:
            payload = _rc_get(f"flux:risk:{material_code}:EU27")
            if not payload:
                return 0
            risk_score = payload.get("risk_score", 0)
            indicators = payload.get("indicators", {})

            if risk_score < 50:
                return 0

            # Determiner la severite
            if risk_score >= 80:
                severity = "critical"
            elif risk_score >= 65:
                severity = "high"
            else:
                severity = "warning"

            title = f"Risque {severity.upper()}: {material_code} ({risk_score:.0f}/100)"

            if self._is_duplicate(material_code, title):
                return 0

            # Description avec les indicateurs principaux
            desc_parts = []
            conc = indicators.get("concentration", {})
            if conc.get("risk_score", 0) >= 70:
                desc_parts.append(f"Concentration HHI {conc.get('hhi', 'N/A')}")
            geo = indicators.get("geopolitical", {})
            geo_score = geo.get("risk_score") or geo.get("weighted_risk_score", 0)
            if geo_score >= 60:
                desc_parts.append(f"Risque geopolitique {geo_score:.0f}/100")
            trade = indicators.get("trade_dependency", {})
            if trade.get("risk_score", 0) >= 70:
                desc_parts.append(f"Dependance import {trade.get('dependency_ratio', 'N/A')}%")
            media = indicators.get("media_intelligence", {})
            if media.get("risk_score", 0) >= 40:
                desc_parts.append(f"Signal media {media.get('risk_score', 0):.0f}/100")

            description = ". ".join(desc_parts) if desc_parts else f"Score composite: {risk_score:.1f}/100"

            alert_id = self.alerts_service.publish_alert(
                title=title,
                description=description,
                material_code=material_code,
                severity=severity,
                category="materials",
                source="RISK_COMPOSITE",
                score=risk_score,
                metadata={"risk_score": risk_score, "data_source": payload.get("data_source", "")}
            )
            if alert_id:
                count += 1

        except Exception as e:
            logger.error(f"[ALERTS_GEN] Erreur risk scores {material_code}: {e}")

        return count

    # ------------------------------------------------------------------
    # Utilitaires
    # ------------------------------------------------------------------

    def _is_duplicate(self, material_code: str, title: str) -> bool:
        """Verifie si une alerte similaire existe deja dans la fenetre de dedup."""
        try:
            conn = self.alerts_service.get_db_connection()
            cur = conn.cursor()
            cutoff = (datetime.utcnow() - timedelta(hours=DEDUP_HOURS)).strftime('%Y-%m-%d %H:%M:%S')    # heures de création en UTC
            cur.execute("""
                SELECT COUNT(*) FROM flux_strategiques_alerts
                WHERE material_code = ?
                  AND title = ?
                  AND created_at >= ?
            """, (material_code, title, cutoff))
            count = cur.fetchone()[0]
            conn.close()
            return count > 0
        except Exception:
            return False

    def _get_price_ticker(self, material_code: str) -> Optional[str]:
        """Retourne le ticker yFinance proxy pour un materiau."""
        # Mapping vers les ETFs/tickers les plus pertinents
        TICKER_MAP = {
            "LITHIUM": "LIT",        # Global X Lithium & Battery Tech
            "COBALT": "BATT",        # Amplify Lithium & Battery
            "NICKEL": "PICK",        # iShares MSCI Global Metals & Mining
            "COPPER": "COPX",        # Global X Copper Miners
            "NEODYMIUM": "REMX",     # VanEck Rare Earth
            "DYSPROSIUM": "REMX",
            "TERBIUM": "REMX",
            "GALLIUM": "REMX",
            "GERMANIUM": "REMX",
            "SILICON": "SOXX",       # iShares Semiconductor
            "GRAPHITE": "LIT",
            "MANGANESE": "PICK",
        }
        return TICKER_MAP.get(material_code)


# ======================================================================
# Fonction appelee par le scheduler
# ======================================================================

# Instance singleton
_generator = None


def get_alerts_generator() -> FluxAlertsGenerator:
    """Retourne l'instance singleton du generateur d'alertes."""
    global _generator
    if _generator is None:
        _generator = FluxAlertsGenerator()
    return _generator


def job_generate_flux_alerts():
    """
    Point d'entree pour le scheduler APScheduler.
    Appele toutes les 30 minutes.
    """
    try:
        generator = get_alerts_generator()
        stats = generator.run()
        return stats
    except Exception as e:
        logger.error(f"[ALERTS_GEN] Erreur fatale du job: {e}", exc_info=True)
        return None
