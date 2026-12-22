"""
Delta Collector — GEOPOL Intelligence Platform
Collecte un snapshot complet des métriques depuis les sources existantes.
Appelé toutes les 15 minutes depuis scheduled_jobs.py.
"""
import logging
from datetime import datetime
from typing import Optional

from .delta_engine import compute_delta, NUMERIC_METRICS, COUNT_METRICS
from .delta_memory import delta_memory

logger = logging.getLogger(__name__)


class DeltaCollector:
    """
    Collecte les métriques depuis les connecteurs existants du projet.
    Chaque méthode _collect_* est indépendante et ne lève jamais d'exception.
    En cas d'erreur, elle retourne {} et log un warning.
    """

    def __init__(self, app=None):
        self._app = app

    def init_app(self, app):
        self._app = app

    # ─── Point d'entrée principal ─────────────────────────────────────────────

    def collect_snapshot(self) -> dict:
        """
        Collecte un snapshot complet de toutes les métriques.
        Retourne un dict plat {clé: valeur}.
        Silencieux sur les erreurs — retourne les données disponibles.
        """
        snapshot = {}
        snapshot.update(self._collect_financial())
        snapshot.update(self._collect_conflicts())
        snapshot.update(self._collect_air_traffic())
        snapshot.update(self._collect_sdr())
        snapshot.update(self._collect_rss())
        snapshot.update(self._collect_weak_signals())
        snapshot.update(self._collect_social())
        snapshot.update(self._collect_monitoring())
        snapshot['_collected_at'] = datetime.utcnow().isoformat()
        return snapshot

    def run_sweep(self) -> dict:
        """
        Exécute un sweep complet :
        1. Collecte le snapshot courant
        2. Récupère le snapshot précédent
        3. Calcule le delta
        4. Persiste en mémoire
        Retourne le DeltaResult sérialisé.
        """
        logger.info('[DELTA] Début sweep')
        current  = self.collect_snapshot()
        previous = delta_memory.get_previous_snapshot() or {}

        if previous:
            result = compute_delta(current, previous, snapshot_time=current['_collected_at'])
        else:
            # Premier run : pas de delta calculable
            from .delta_engine import DeltaResult
            result = DeltaResult(snapshot_time=current['_collected_at'])
            logger.info('[DELTA] Premier run — baseline enregistrée, pas de delta')

        delta_memory.save_run(current, result if previous else None)
        logger.info(
            '[DELTA] Sweep terminé — direction:%s critical:%d high:%d',
            result.direction, result.critical_count, result.high_count
        )
        return result.to_dict()

    # ─── Collecteurs individuels ──────────────────────────────────────────────

    def _collect_financial(self) -> dict:
        """Métriques financières depuis yFinance (via connecteur existant)."""
        result = {}
        try:
            # Import du connecteur yFinance existant dans le projet
            ctx = self._get_ctx()
            if ctx and hasattr(ctx, 'economic_db_manager'):
                # Essayer via l'API interne du module économique
                with self._app.app_context() if self._app else _nullctx():
                    from Flask.modules.economic.connectors.yfinance import YFinanceConnector
                    yf = YFinanceConnector()
                    # VIX
                    vix = yf.get_price('^VIX')
                    if vix: result['vix'] = float(vix)
                    # WTI
                    wti = yf.get_price('CL=F')
                    if wti: result['wti'] = float(wti)
                    # Brent
                    brent = yf.get_price('BZ=F')
                    if brent: result['brent'] = float(brent)
                    # Gold
                    gold = yf.get_price('GC=F')
                    if gold: result['gold'] = float(gold)
                    # BTC
                    btc = yf.get_price('BTC-USD')
                    if btc: result['btc'] = float(btc)
                    # 10Y yield
                    t10y = yf.get_price('^TNX')
                    if t10y: result['10y_yield'] = float(t10y)
        except Exception as e:
            logger.debug('[DELTA] Financial collect partiel : %s', e)
        return result

    def _collect_conflicts(self) -> dict:
        """Compte d'événements conflictuels depuis GDELT + ACLED (DB existante)."""
        result = {}
        try:
            ctx = self._get_ctx()
            if not ctx or not ctx.db_manager:
                return result
            conn = ctx.db_manager.get_connection()
            try:
                from datetime import timedelta
                cutoff = (datetime.utcnow() - timedelta(hours=24)).isoformat()
                # Articles avec sentiment négatif + mots-clés conflictuels
                c = conn.execute("""
                    SELECT COUNT(*) FROM articles
                    WHERE published_at > ?
                    AND (title LIKE '%guerre%' OR title LIKE '%conflit%'
                         OR title LIKE '%attaque%' OR title LIKE '%frappe%'
                         OR title LIKE '%war%' OR title LIKE '%attack%'
                         OR title LIKE '%strike%' OR title LIKE '%conflict%'
                         OR title LIKE '%killed%' OR title LIKE '%mort%')
                    AND (sentiment_score IS NULL OR sentiment_score < -0.1)
                """, (cutoff,)).fetchone()
                result['conflict_events'] = c[0] if c else 0
            finally:
                conn.close()
        except Exception as e:
            logger.debug('[DELTA] Conflicts collect : %s', e)
        return result

    def _collect_air_traffic(self) -> dict:
        """Comptage avions depuis le cache OpenSky existant."""
        result = {}
        try:
            ctx = self._get_ctx()
            if not ctx:
                return result
            # Essayer via le cache de la route air-traffic
            cache_key = 'air_traffic_count'
            if hasattr(ctx, 'cache_manager') and ctx.cache_manager:
                cached = ctx.cache_manager.get(cache_key)
                if cached:
                    result['air_total'] = int(cached)
                    return result
            # Fallback: appel direct OpenSky (pas d'authentification nécessaire)
            import urllib.request, json as _json
            url = 'https://opensky-network.org/api/states/all?lamin=30&lomin=-30&lamax=70&lomax=50'
            req = urllib.request.Request(url, headers={'User-Agent': 'GEOPOL/2.0'})
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = _json.loads(resp.read())
                count = len(data.get('states') or [])
                result['air_total'] = count
        except Exception as e:
            logger.debug('[DELTA] Air traffic collect : %s', e)
        return result

    def _collect_sdr(self) -> dict:
        """Nombre de récepteurs SDR actifs depuis instance/sdr.db."""
        result = {}
        try:
            import sqlite3, os
            ctx = self._get_ctx()
            if not ctx:
                return result
            # sdr.db est dans instance/ (PAS via db_manager selon MEMORY.md)
            instance_path = getattr(ctx, '_instance_path', None)
            if not instance_path and self._app:
                instance_path = self._app.instance_path
            if not instance_path:
                return result
            sdr_path = os.path.join(instance_path, 'sdr.db')
            if not os.path.exists(sdr_path):
                return result
            conn = sqlite3.connect(sdr_path, timeout=5)
            try:
                row = conn.execute(
                    "SELECT COUNT(*) FROM receivers WHERE status='online' OR last_seen > datetime('now','-1 hour')"
                ).fetchone()
                result['sdr_online'] = row[0] if row else 0
            except Exception:
                pass
            finally:
                conn.close()
        except Exception as e:
            logger.debug('[DELTA] SDR collect : %s', e)
        return result

    def _collect_rss(self) -> dict:
        """Comptage articles RSS des dernières 24h."""
        result = {}
        try:
            ctx = self._get_ctx()
            if not ctx or not ctx.db_manager:
                return result
            conn = ctx.db_manager.get_connection()
            try:
                from datetime import timedelta
                cutoff = (datetime.utcnow() - timedelta(hours=24)).isoformat()
                row = conn.execute(
                    "SELECT COUNT(*) FROM articles WHERE published_at > ?", (cutoff,)
                ).fetchone()
                result['news_count'] = row[0] if row else 0
            finally:
                conn.close()
        except Exception as e:
            logger.debug('[DELTA] RSS collect : %s', e)
        return result

    def _collect_weak_signals(self) -> dict:
        """Signaux faibles actifs ou extrêmes détectés hier ou aujourd'hui (module weak_signals, table `signal_events`), comme
        OMEGA. Addendum 130 : le balayage lisait la table `weak_indicators`, obsolète (premier développement du module, mis
        en dormance), et avalait l'erreur. Un échec le dit dans le journal ; la clé reste absente, jamais zéro."""
        try:
            from Flask.modules.weak_signals.store import recent_strong_events
            return {'weak_signals': recent_strong_events()}
        except Exception as e:
            logger.warning('[DELTA] signaux faibles non collectés (signal_events) : %s', e)
            return {}

    def _collect_social(self) -> dict:
        """Comptage posts sociaux des dernières 24h."""
        result = {}
        try:
            ctx = self._get_ctx()
            if not ctx or not ctx.db_manager:
                return result
            conn = ctx.db_manager.get_connection()
            try:
                from datetime import timedelta
                cutoff = (datetime.utcnow() - timedelta(hours=24)).isoformat()
                row = conn.execute(
                    "SELECT COUNT(*) FROM social_posts WHERE timestamp > ?", (cutoff,)
                ).fetchone()
                result['social_posts'] = row[0] if row else 0
                # Propagations OSoME
                row2 = conn.execute(
                    "SELECT COUNT(*) FROM social_propagation WHERE node_timestamp > ?", (cutoff,)
                ).fetchone()
                result['osome_propagations'] = row2[0] if row2 else 0
            finally:
                conn.close()
        except Exception as e:
            logger.debug('[DELTA] Social collect : %s', e)
        return result

    def _collect_monitoring(self) -> dict:
        """Compte de sources actives depuis api_monitoring."""
        result = {}
        try:
            ctx = self._get_ctx()
            if not ctx:
                return result
            monitor = getattr(ctx, 'api_monitor', None)
            if monitor and hasattr(monitor, 'get_healthy_count'):
                result['sources_ok'] = monitor.get_healthy_count()
        except Exception as e:
            logger.debug('[DELTA] Monitoring collect : %s', e)
        return result

    # ─── Helpers ──────────────────────────────────────────────────────────────

    def _get_ctx(self):
        """Récupère le AppContext depuis l'app Flask."""
        if not self._app:
            return None
        try:
            return self._app.config.get('APP_CONTEXT')
        except Exception:
            return None


class _nullctx:
    """Context manager vide pour les imports sans app context."""
    def __enter__(self): return self
    def __exit__(self, *a): pass


# Singleton
delta_collector = DeltaCollector()
