"""
Omega Collector — GEOPOL / EMMA Intelligence Platform
Collecte un snapshot complet des 32 métriques depuis les sources existantes.
13 financières (yFinance) + 19 comptages OSINT (DB, API, services).
Appelé toutes les 15 minutes depuis scheduled_jobs.py.
"""
import logging
from datetime import datetime
from typing import Optional

from .omega_engine import compute_omega, NUMERIC_METRICS, COUNT_METRICS
from .omega_memory import omega_memory

logger = logging.getLogger(__name__)

# Série OMEGA « Détections thermiques, monde, 24 h » (thermal_world_24h) : décision Q1b de l'auteur du 09/12/2026
# (NOAA-20 et NOAA-21, emprise mondiale, départ le 09/12/2026), protocole fixé le même jour avant tout calcul. Elle
# remplace thermal_total (Suomi NPP, boîte 30° O – 50° E / 30° N – 70° N, jour UTC), close avec l'arrêt du satellite
# le 02/11/2026, et ne la prolonge pas. La définition est écrite ici, pas importée du code de la grille : une grille
# calculée autrement est refusée (valeur absente), jamais suivie. La changer ouvre une autre série, avec une autre clé :
# décision de l'auteur, datée, consignée dans l'archive des observations, appliquée aux deux moteurs du Trade-Bot.
THERMAL_KEY = 'thermal_world_24h'
THERMAL_SERIES_START = '2026-12-09'
THERMAL_PROTOCOL = 'Flask/modules/satellite/protocols/omega_thermal_series.md'
THERMAL_GRID_KEY = 'map:firms:grid'                  # grille mondiale de la carte (fetch_firms_snapshot, 30 min)
THERMAL_SATELLITES = {'VIIRS_NOAA20_NRT': 'NOAA-20', 'VIIRS_NOAA21_NRT': 'NOAA-21'}
THERMAL_GRID_SOURCE = 'VIIRS_NOAA20_NRT+VIIRS_NOAA21_NRT'
THERMAL_BBOX = '-180,-90,180,90'
THERMAL_WINDOW_HOURS = 24
THERMAL_KEPT_CONFIDENCE = ['nominal', 'high']
THERMAL_GRID_MAX_AGE_S = 40 * 60                     # une tâche toutes les 30 min, 10 min de marge


def count_advised_against(advisories) -> int:
    """Pays déconseillés (niveau 3 ou plus) par au moins deux émetteurs : le niveau de consensus de
    travel:advisories:latest, pas le maximum (un seul émetteur à 4 faisait monter le compteur d'un tiers). Ancien format
    de la clé (sans consensus) : risk_level."""
    return sum(1 for v in (advisories or {}).values()
               if isinstance(v, dict) and v.get('consensus_level', v.get('risk_level', 1)) >= 3)


def _age_seconds(timestamp) -> Optional[float]:
    """Âge en secondes d'un horodatage ISO (naïf = UTC, comme datetime.utcnow().isoformat()) ; None s'il est illisible."""
    from datetime import timezone
    try:
        ts = datetime.fromisoformat(str(timestamp))
    except (TypeError, ValueError):
        return None
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - ts).total_seconds()


class OmegaCollector:
    """
    Collecte les métriques depuis les connecteurs existants du projet.
    Chaque méthode _collect_* est indépendante et ne lève jamais d'exception.
    En cas d'erreur, elle retourne {} et log un warning.
    """

    def __init__(self, app=None):
        self._app = app
        self._why = {}      # {métrique : raison} des métriques non collectées au dernier balayage
        self._sources_health = None   # état des sources du catalogue au dernier balayage
        self._thermal = None          # provenance de la valeur de la série thermique au dernier balayage

    def init_app(self, app):
        self._app = app

    # ─── Point d'entrée principal ─────────────────────────────────────────────

    def collect_snapshot(self) -> dict:
        """
        Collecte un snapshot complet de toutes les métriques (32).
        Retourne un dict plat {clé: valeur}.
        Silencieux sur les erreurs — retourne les données disponibles.
        """
        self._why = {}
        self._sources_health = None
        self._thermal = None
        snapshot = {}
        snapshot.update(self._collect_financial())       # 13 numeric (P5)
        snapshot.update(self._collect_conflicts())
        snapshot.update(self._collect_conflict_fatalities())
        snapshot.update(self._collect_thermal())
        snapshot.update(self._collect_air_traffic())
        snapshot.update(self._collect_sdr())
        snapshot.update(self._collect_rss())
        snapshot.update(self._collect_weak_signals())
        snapshot.update(self._collect_social())
        snapshot.update(self._collect_sanctions())
        snapshot.update(self._collect_rag_queries())
        snapshot.update(self._collect_monitoring())
        # P5 — nouveaux collecteurs OSINT
        snapshot.update(self._collect_sentiment_negative())
        snapshot.update(self._collect_earthquakes())
        snapshot.update(self._collect_cyber_threats())
        snapshot.update(self._collect_rss_sources_active())
        snapshot.update(self._collect_flux_alerts())
        snapshot.update(self._collect_travel_warnings())
        snapshot.update(self._collect_archiviste_searches())
        snapshot['_collected_at'] = datetime.utcnow().isoformat()
        # Métriques sans valeur : la raison est publiée (omega:latest.unavailable_reasons), jamais tue (O0-bis, audit
        # OMEGA du 22/10/2026 : cinq collecteurs étaient muets depuis au moins 7 jours sans que rien ne le dise)
        for key, *_ in NUMERIC_METRICS + COUNT_METRICS:
            if snapshot.get(key) is None:
                self._why.setdefault(key, 'non collectée (le collecteur ne publie pas de raison)')
        snapshot['_unavailable'] = dict(self._why)
        if self._sources_health:
            snapshot['_sources_health'] = self._sources_health
        if self._thermal:
            snapshot['_thermal'] = self._thermal
        return snapshot

    def _absent(self, key: str, reason: str) -> dict:
        """Métrique non collectée : sa raison est retenue pour publication, et rien n'est renvoyé."""
        self._why[key] = reason
        logger.info('[OMEGA] %s non collectée : %s', key, reason)
        return {}

    def run_sweep(self) -> dict:
        """
        Exécute un sweep complet :
        1. Collecte le snapshot courant
        2. Récupère le snapshot précédent
        3. Calcule le delta
        4. Persiste en mémoire
        Retourne l'OmegaResult sérialisé.
        """
        logger.info('[OMEGA] Début sweep')
        current  = self.collect_snapshot()
        previous = omega_memory.get_previous_snapshot() or {}

        if previous:
            result = compute_omega(current, previous, snapshot_time=current['_collected_at'])
        else:
            # Premier run : pas de delta calculable
            from .omega_engine import OmegaResult
            result = OmegaResult(snapshot_time=current['_collected_at'])
            logger.info('[OMEGA] Premier run — baseline enregistrée, pas de delta')

        omega_memory.save_run(current, result if previous else None)
        logger.info(
            '[OMEGA] Sweep terminé — direction:%s critical:%d high:%d',
            result.direction, result.critical_count, result.high_count
        )
        return result.to_dict()

    # ─── Collecteurs individuels ──────────────────────────────────────────────

    def _collect_financial(self) -> dict:
        """Métriques financières depuis yFinance (via connecteur existant)."""
        result = {}
        try:
            ctx = self._get_ctx()
            # Vérifier que economic_db_manager est réellement initialisé (pas juste défini)
            if ctx and getattr(ctx, 'economic_db_manager', None):
                with self._app.app_context() if self._app else _nullctx():
                    from Flask.modules.economic.connectors.yfinance import YFinanceConnector
                    yf_conn = YFinanceConnector()
                    # get_any_symbol_price retourne un dict {success, current_price, ...}
                    for metric_key, symbol in [
                        ('vix', '^VIX'), ('wti', 'CL=F'), ('brent', 'BZ=F'),
                        ('natgas', 'NG=F'), ('usd_index', 'DX-Y.NYB'),
                        ('gold', 'GC=F'), ('btc', 'BTC-USD'), ('10y_yield', '^TNX'),
                        # P5 — indices & devises supplémentaires
                        ('sp500', '^GSPC'), ('euro_stoxx', '^STOXX50E'),
                        ('eur_usd', 'EURUSD=X'), ('silver', 'SI=F'), ('copper', 'HG=F'),
                    ]:
                        try:
                            data = yf_conn.get_any_symbol_price(symbol)
                            if data.get('success') and data.get('current_price') is not None:
                                result[metric_key] = float(data['current_price'])
                        except Exception:
                            pass
        except Exception as e:
            logger.debug('[OMEGA] Financial collect partiel : %s', e)
        return result

    def _collect_conflicts(self) -> dict:
        """Nombre d'articles RSS des 48 h dont le titre contient un mot de conflit (ni GDELT ni ACLED : un volume de
        presse). Vide sur le serveur jusqu'au 22/10/2026 : sous PostgreSQL, les motifs '%strike%', '%soldier%' et
        '%shelling%' étaient pris pour des paramètres (database_pg._translate) et la requête échouait en silence."""
        result = {}
        try:
            ctx = self._get_ctx()
            if not ctx or not ctx.db_manager:
                return result
            conn = ctx.db_manager.get_connection()
            try:
                from datetime import timedelta
                cutoff = (datetime.utcnow() - timedelta(hours=48)).isoformat()
                c = conn.execute("""
                    SELECT COUNT(*) FROM articles
                    WHERE pub_date > ?
                    AND (title LIKE '%guerre%' OR title LIKE '%conflit%'
                         OR title LIKE '%attaque%' OR title LIKE '%frappe%'
                         OR title LIKE '%war%' OR title LIKE '%attack%'
                         OR title LIKE '%strike%' OR title LIKE '%conflict%'
                         OR title LIKE '%killed%' OR title LIKE '%mort%'
                         OR title LIKE '%bombing%' OR title LIKE '%bombard%'
                         OR title LIKE '%drone%' OR title LIKE '%missile%'
                         OR title LIKE '%casualties%' OR title LIKE '%victim%'
                         OR title LIKE '%offensive%' OR title LIKE '%invasion%'
                         OR title LIKE '%milice%' OR title LIKE '%militia%'
                         OR title LIKE '%military%' OR title LIKE '%militaire%'
                         OR title LIKE '%combat%' OR title LIKE '%battlefield%'
                         OR title LIKE '%airstrikes%' OR title LIKE '%airstrike%'
                         OR title LIKE '%shelling%' OR title LIKE '%artillery%'
                         OR title LIKE '%troops%' OR title LIKE '%soldier%'
                         OR title LIKE '%hamas%' OR title LIKE '%hezbollah%'
                         OR title LIKE '%ukraine%' OR title LIKE '%gaza%'
                         OR title LIKE '%tué%' OR title LIKE '%décès%'
                         OR title LIKE '%explosion%' OR title LIKE '%détruit%')
                """, (cutoff,)).fetchone()
                result['conflict_events'] = c[0] if c else 0
            finally:
                conn.close()
        except Exception as e:
            return self._absent('conflict_events', f'{type(e).__name__}: {e}'[:200])
        return result

    # O0-bis (22/10/2026) : le collecteur appelait ctx.cache_manager.get(clé), signature fausse (source, identifiant), et
    # l'exception empêchait même l'appel direct à OpenSky : aucun point en 7 jours. La tâche opensky_snapshot publie déjà
    # toutes les 10 min un instantané par zone ; OMEGA lit celui de l'Europe (35-60 N, 10 O-30 E), sans appel de plus
    # au quota anonyme d'OpenSky.
    AIR_ZONE_KEY = 'opensky:europe'
    AIR_MAX_AGE_S = 1800        # au-delà, l'instantané est le cache de résilience (TTL 3 h), pas une mesure

    def _collect_air_traffic(self) -> dict:
        """Avions en vol au-dessus de l'Europe, d'après le dernier instantané OpenSky (opensky_snapshot)."""
        try:
            from Flask.utils.redis_cache import redis_get
            snap = redis_get(self.AIR_ZONE_KEY)
            if not isinstance(snap, dict) or not isinstance(snap.get('features'), list):
                return self._absent('air_total', f'{self.AIR_ZONE_KEY} absent (tâche opensky_snapshot)')
            age = _age_seconds(snap.get('timestamp'))
            if age is None or age > self.AIR_MAX_AGE_S:
                return self._absent('air_total', f"{self.AIR_ZONE_KEY} périmé ou non daté (âge {age and round(age)} s)")
            return {'air_total': len(snap['features'])}
        except Exception as e:
            return self._absent('air_total', f'{type(e).__name__}: {e}'[:200])

    SDR_MAX_AGE_S = 86400       # statut d'un récepteur vérifié il y a plus d'un jour : plus une mesure

    def _collect_sdr(self) -> dict:
        """Nombre de récepteurs WebSDR en ligne (instance/sdr.db, table websdr_servers)."""
        result = {}
        try:
            import sqlite3, os
            ctx = self._get_ctx()
            if not ctx:
                return self._absent('sdr_online', "contexte applicatif absent dans le worker")
            instance_path = getattr(ctx, '_instance_path', None)
            if not instance_path and self._app:
                instance_path = self._app.instance_path
            if not instance_path:
                return self._absent('sdr_online', "dossier instance inconnu")
            sdr_path = os.path.join(instance_path, 'sdr.db')
            if not os.path.exists(sdr_path):
                return self._absent('sdr_online', f'{sdr_path} absent')
            conn = sqlite3.connect(sdr_path, timeout=5)
            try:
                # Table réelle : websdr_servers, tenue par le vérificateur WebSDR (la table receivers n'a jamais existé)
                online, last = conn.execute(
                    "SELECT SUM(CASE WHEN status='online' THEN 1 ELSE 0 END), MAX(last_seen) FROM websdr_servers"
                ).fetchone()
                age = _age_seconds(last)
                if age is None or age > self.SDR_MAX_AGE_S:
                    return self._absent('sdr_online', f'statuts WebSDR non rafraîchis (dernier contrôle : {last})')
                result['sdr_online'] = int(online or 0)
            except Exception as e:
                return self._absent('sdr_online', f'requête websdr_servers ({sdr_path}) : {e}'[:200])
            finally:
                conn.close()
        except Exception as e:
            return self._absent('sdr_online', f'{type(e).__name__}: {e}'[:200])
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
                    "SELECT COUNT(*) FROM articles WHERE pub_date > ?", (cutoff,)
                ).fetchone()
                result['news_count'] = row[0] if row else 0
            finally:
                conn.close()
        except Exception as e:
            logger.debug('[OMEGA] RSS collect : %s', e)
        return result

    def _collect_weak_signals(self) -> dict:
        """Signaux faibles actifs ou extrêmes détectés hier ou aujourd'hui (module weak_signals, table signal_events).
        O0-bis (22/10/2026) : le collecteur cherchait un service et une table weak_indicators qui n'existent pas."""
        try:
            from Flask.modules.weak_signals.store import recent_strong_events
            return {'weak_signals': recent_strong_events()}
        except Exception as e:
            return self._absent('weak_signals', f'signal_events : {type(e).__name__}: {e}'[:200])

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
                try:
                    row = conn.execute(
                        "SELECT COUNT(*) FROM social_posts WHERE pub_date > ?", (cutoff,)
                    ).fetchone()
                    result['social_posts'] = row[0] if row else 0
                except Exception:
                    result['social_posts'] = 0
                try:
                    # Compter propagations récentes (7 jours glissants)
                    from datetime import timedelta as _td
                    cutoff_7d = (datetime.utcnow() - _td(days=7)).isoformat()
                    row2 = conn.execute(
                        "SELECT COUNT(*) FROM social_propagation WHERE node_timestamp > ?", (cutoff_7d,)
                    ).fetchone()
                    result['osome_propagations'] = row2[0] if row2 else 0
                    # Fallback : total si aucune propagation récente
                    if result['osome_propagations'] == 0:
                        row3 = conn.execute(
                            "SELECT COUNT(*) FROM social_propagation"
                        ).fetchone()
                        result['osome_propagations'] = row3[0] if row3 else 0
                except Exception:
                    result['osome_propagations'] = 0
            finally:
                conn.close()
        except Exception as e:
            logger.debug('[OMEGA] Social collect : %s', e)
        return result

    def _collect_conflict_fatalities(self) -> dict:
        """Victimes conflits via ConflictDetector.get_death_stats() (48h)."""
        result = {}
        try:
            import os
            ctx = self._get_ctx()
            if not ctx:
                return result
            # Priorité : db_manager PostgreSQL (Phase 1+)
            db_manager = getattr(ctx, 'db_manager', None)
            from Flask.modules.geopolitical.conflict_detector import ConflictDetector
            if db_manager:
                detector = ConflictDetector(db_manager=db_manager)
            else:
                # Fallback SQLite legacy
                instance_path = getattr(ctx, '_instance_path', None)
                if not instance_path and self._app:
                    instance_path = self._app.instance_path
                if not instance_path:
                    return result
                db_path = os.path.join(instance_path, 'rss_analyzer.db')
                if not os.path.exists(db_path):
                    return result
                detector = ConflictDetector(db_path)
            stats = detector.get_death_stats(days=2)
            result['conflict_fatalities'] = stats.get('total_deaths_mentioned', 0)
        except Exception as e:
            logger.debug('[OMEGA] Conflict fatalities collect : %s', e)
        return result

    def _collect_thermal(self) -> dict:
        """Détections thermiques du monde entier sur les 24 dernières heures, NOAA-20 et NOAA-21 additionnés, lues dans
        la grille mondiale de la carte (protocole THERMAL_PROTOCOL, T1 à T6).

        Audit satellite du 07/12/2026 (0.2 b) ; décision Q1b de l'auteur du 09/12/2026. La grille est déjà calculée
        toutes les 30 minutes pour la carte : aucune requête FIRMS de plus. La valeur est la somme des détections de
        confiance nominale ou élevée de chaque satellite (`by_satellite`, comptées avant le plafond de cellules). Elle
        est absente, avec sa raison, quand la grille manque, est plus vieille que 40 minutes, a été calculée avec une
        autre définition, ou quand un satellite y est en échec ou sans détection retenue : jamais 0, ni la valeur
        précédente, ni la somme d'un seul satellite. La provenance accompagne la valeur (snapshot['_thermal']).
        """
        key = THERMAL_KEY
        try:
            from Flask.utils.redis_cache import redis_get
            grid = redis_get(THERMAL_GRID_KEY)
        except Exception as e:
            return self._absent(key, f'grille mondiale FIRMS illisible : Redis en échec ({e.__class__.__name__})')
        if grid is None:
            # La trace d'échec de la tâche (map:firms:status) n'est pas lue ici : elle n'existe qu'en cas d'échec, et
            # déclarée au catalogue commun elle compterait comme une source saine dans sources_ok
            return self._absent(key, 'grille mondiale FIRMS absente de Redis : tâche fetch_firms_snapshot pas encore '
                                     'passée, en échec, ou grille expirée (2 h) ; la raison d\'un échec est publiée '
                                     'par /satellite/api/firms/grid')
        meta = grid.get('metadata') if isinstance(grid, dict) else None
        if not isinstance(meta, dict):
            return self._absent(key, f'grille mondiale FIRMS illisible ({type(grid).__name__} sans métadonnées)')

        age = _age_seconds(meta.get('generated_at'))
        if age is None:
            shown = str(meta.get('generated_at'))[:40]
            return self._absent(key, f'grille FIRMS sans heure de calcul lisible ({shown})')
        if age < -300:
            return self._absent(key, f"grille FIRMS datée dans le futur ({meta.get('generated_at')})")
        if age > THERMAL_GRID_MAX_AGE_S:
            return self._absent(key, f"grille FIRMS calculée il y a {age / 60:.0f} min (au-delà de "
                                     f"{THERMAL_GRID_MAX_AGE_S // 60} : tâche fetch_firms_snapshot en retard ou "
                                     f"en échec)")

        window = meta.get('window') if isinstance(meta.get('window'), dict) else {}
        found = {'sources': meta.get('source'), 'fenêtre (h)': window.get('window_hours'),
                 'emprise': meta.get('bbox'), 'confiances retenues': meta.get('kept_confidence')}
        wanted = {'sources': THERMAL_GRID_SOURCE, 'fenêtre (h)': THERMAL_WINDOW_HOURS, 'emprise': THERMAL_BBOX,
                  'confiances retenues': THERMAL_KEPT_CONFIDENCE}
        gaps = [f'{name} {found[name]!r} au lieu de {wanted[name]!r}' for name in wanted if found[name] != wanted[name]]
        if gaps:
            return self._absent(key, 'grille FIRMS calculée avec une autre définition que celle de la série ('
                                     + ' ; '.join(gaps) + ') : une autre définition est une autre série, à décider')

        statuses = meta.get('sources') if isinstance(meta.get('sources'), dict) else {}
        by_satellite = meta.get('by_satellite') if isinstance(meta.get('by_satellite'), dict) else {}
        unexpected = sorted(str(s) for s in by_satellite if s not in THERMAL_SATELLITES.values())
        if unexpected:
            return self._absent(key, f"grille FIRMS : satellite inattendu dans les comptes ({', '.join(unexpected)})")
        counts = {}
        for source, satellite in THERMAL_SATELLITES.items():
            status = statuses.get(source) if isinstance(statuses.get(source), dict) else {}
            if status.get('success') is not True:
                return self._absent(key, f"{satellite} en échec dans la grille FIRMS : "
                                         f"{status.get('error') or 'raison non donnée'} ; la somme d'un seul satellite "
                                         f"n'est pas la série")
            n = by_satellite.get(satellite)
            if isinstance(n, bool) or not isinstance(n, int) or n <= 0:
                return self._absent(key, f"{satellite} : aucune détection retenue sur le monde en 24 h dans la grille "
                                         f"FIRMS ({n!r}) : zéro n'y est pas une mesure")
            counts[satellite] = n

        self._thermal = {
            'series': key, 'series_start': THERMAL_SERIES_START, 'protocol': THERMAL_PROTOCOL,
            'class': 'mesurée', 'source': 'NASA FIRMS, VIIRS 375 m, temps quasi réel (NOAA-20, NOAA-21)',
            'grid_generated_at': meta.get('generated_at'), 'age_s': round(age),
            'window': {k: window.get(k) for k in ('window_start', 'window_end', 'window_hours')},
            'by_satellite': counts, 'latest_by_satellite': meta.get('latest_by_satellite'),
            'low_confidence_dropped': meta.get('low_confidence_dropped'),
            'cross_check_slstr': self._thermal_cross_check(meta.get('cross_check')),
        }
        return {key: sum(counts.values())}

    @staticmethod
    def _thermal_cross_check(cc) -> Optional[dict]:
        """Comparaison FIRMS / Sentinel-3 SLSTR de la grille (protocole, T7) : publiée à côté de la valeur, jamais
        additionnée ni utilisée pour la corriger."""
        if not isinstance(cc, dict):
            return None
        if not cc.get('success'):
            return {'success': False, 'error': cc.get('error')}

        def share(part):
            return (cc.get(part) or {}).get('share') if isinstance(cc.get(part), dict) else None
        return {'success': True, 'partial': bool(cc.get('partial')), 'incomplete': cc.get('incomplete') or [],
                'slstr_in_firms_cells': share('slstr_in_firms_cells'),
                'firms_in_slstr_cells': share('firms_in_slstr_cells'),
                'slstr_detections': (cc.get('slstr') or {}).get('detections') if isinstance(cc.get('slstr'), dict)
                else None}

    SANCTIONS_WINDOW_DAYS = 7
    SANCTIONS_MAX_AGE_S = 36 * 3600   # collecte des mesures d'État à 6:40 et 18:40 : au-delà de 36 h, elle est en panne

    def _collect_sanctions(self) -> dict:
        """Nouvelles mesures de sanctions sur 7 jours glissants : actes distincts qui durcissent dans la couche
        « sanction » de relation_events (OFAC, liste britannique, carte des sanctions de l'UE, SEMA canadienne,
        Federal Register), les levées exclues.

        O0-bis/ter (22/10/2026, décision de l'auteur) : l'ancien collecteur cherchait des connecteurs absents du worker
        puis une table « sanctions » qui n'existe pas. Le jeu OpenSanctions téléchargé chaque mois ne varie pas d'un
        balayage à l'autre ; sec:sanctions:summary est un échantillon plafonné : ni l'un ni l'autre n'est une mesure."""
        try:
            from datetime import date, timedelta
            from Flask.modules.relations.store import PgStore
            counts = PgStore().tightening_acts('sanction', date.today() - timedelta(days=self.SANCTIONS_WINDOW_DAYS))
            age = _age_seconds(counts.get('last_observed'))
            if age is None or age > self.SANCTIONS_MAX_AGE_S:
                return self._absent('sanctions_entries',
                                    f"mesures d'État non collectées depuis {counts.get('last_observed')}")
            return {'sanctions_entries': counts['acts']}
        except Exception as e:
            return self._absent('sanctions_entries', f'relation_events : {type(e).__name__}: {e}'[:200])

    def _collect_rag_queries(self) -> dict:
        """Comptage de requêtes RAG traitées (RagIndexer, ou taille de l'index FAISS)."""
        result = {}
        try:
            ctx = self._get_ctx()
            if not ctx:
                return result
            # « omega:rag_queries_total » n'a jamais eu d'écrivain (catalogue commun des sources, S3b) : lecture retirée
            # Compteur du RagIndexer, sinon taille de l'index FAISS comme proxy d'activité
            rag = getattr(ctx, 'rag_indexer', None)
            if rag:
                if hasattr(rag, 'query_count'):
                    result['rag_queries'] = rag.query_count
                    return result
                # Utiliser le nombre de vecteurs indexés comme indicateur d'activité
                if hasattr(rag, '_indices'):
                    total_vectors = sum(
                        idx.ntotal for idx in rag._indices.values()
                        if hasattr(idx, 'ntotal')
                    )
                    result['rag_queries'] = total_vectors
                    return result
            result['rag_queries'] = 0
        except Exception as e:
            logger.debug('[OMEGA] RAG queries collect : %s', e)
        return result

    def _collect_monitoring(self) -> dict:
        """Sources saines : clés du catalogue commun (data_catalog) présentes et plus récentes que leur fraîcheur
        attendue. Les sources périmées ou absentes sont publiées (snapshot['_sources_health']).

        O0-ter (22/10/2026, décision de l'auteur) : l'ancien collecteur appelait api_monitor.get_healthy_count, qui
        n'existe nulle part. Le catalogue dit déjà, pour chaque source, son écrivain et sa fraîcheur."""
        try:
            from Flask.lib import data_catalog
            from Flask.utils.redis_cache import redis_conn
            rc = redis_conn()
            if rc is None:
                return self._absent('sources_ok', 'Redis inaccessible')
            keys = {k: k for k in data_catalog.SOURCES if '{' not in k}
            envelopes = data_catalog.read_many(rc, keys)
            by_status = {}
            for key, env in envelopes.items():
                by_status.setdefault(env.status, []).append(key)
            self._sources_health = {
                'declared': len(keys),
                'measured': len(by_status.get(data_catalog.MEASURED, [])),
                'carried': sorted(by_status.get(data_catalog.CARRIED, [])),
                'absent': sorted(by_status.get(data_catalog.ABSENT, [])),
            }
            return {'sources_ok': self._sources_health['measured']}
        except Exception as e:
            return self._absent('sources_ok', f'catalogue des sources : {type(e).__name__}: {e}'[:200])

    # ─── P5 — Nouveaux collecteurs ────────────────────────────────────────────

    def _collect_sentiment_negative(self) -> dict:
        """Articles avec sentiment négatif (score < -0.3) sur 48h."""
        result = {}
        try:
            ctx = self._get_ctx()
            if not ctx or not ctx.db_manager:
                return result
            conn = ctx.db_manager.get_connection()
            try:
                from datetime import timedelta
                cutoff = (datetime.utcnow() - timedelta(hours=48)).isoformat()
                row = conn.execute(
                    "SELECT COUNT(*) FROM articles WHERE pub_date > ? AND sentiment_score < -0.3",
                    (cutoff,)
                ).fetchone()
                result['sentiment_negative'] = row[0] if row else 0
            except Exception:
                result['sentiment_negative'] = 0
            finally:
                conn.close()
        except Exception as e:
            logger.debug('[OMEGA] Sentiment negative collect : %s', e)
        return result

    def _collect_earthquakes(self) -> dict:
        """Séismes M4+ sur 7 jours via USGS public API."""
        result = {}
        try:
            import urllib.request, json as _json
            url = 'https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_week.geojson'
            req = urllib.request.Request(url, headers={'User-Agent': 'EMMA/1.0'})
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = _json.loads(resp.read())
                features = data.get('features', [])
                result['earthquake_count'] = len(features)
        except Exception as e:
            logger.debug('[OMEGA] Earthquakes collect : %s', e)
        return result

    def _collect_cyber_threats(self) -> dict:
        """Menaces cyber (APT+CVE) via endpoints S&G internes."""
        result = {}
        try:
            if not self._app:
                return result
            import urllib.request, json as _json
            total = 0
            for endpoint in ('/security-governance/api/threats/apt',
                             '/security-governance/api/threats/cve'):
                try:
                    url = f'http://127.0.0.1:5000{endpoint}'
                    req = urllib.request.Request(url, headers={'User-Agent': 'OMEGA/1.0'})
                    with urllib.request.urlopen(req, timeout=5) as resp:
                        data = _json.loads(resp.read())
                        total += data.get('count', 0)
                except Exception:
                    pass
            result['cyber_threats'] = total
        except Exception as e:
            logger.debug('[OMEGA] Cyber threats collect : %s', e)
        return result

    def _collect_rss_sources_active(self) -> dict:
        """Nombre de sources RSS actives (enabled=1)."""
        result = {}
        try:
            ctx = self._get_ctx()
            if not ctx or not ctx.db_manager:
                return result
            conn = ctx.db_manager.get_connection()
            try:
                row = conn.execute(
                    "SELECT COUNT(*) FROM rss_sources WHERE active = 1"
                ).fetchone()
                result['rss_sources_active'] = row[0] if row else 0
            except Exception:
                result['rss_sources_active'] = 0
            finally:
                conn.close()
        except Exception as e:
            logger.debug('[OMEGA] RSS sources active collect : %s', e)
        return result

    def _collect_flux_alerts(self) -> dict:
        """Alertes flux stratégiques non-acquittées (48h)."""
        result = {}
        try:
            from datetime import timedelta
            from Flask.fluxStrategiques.alerts_integration import VERIFIABLE_ALERTS_SQL
            cutoff = (datetime.utcnow() - timedelta(hours=48)).isoformat()
            ctx = self._get_ctx()

            # Priorité : economic_db_manager (PostgreSQL ou SQLite via PgConnection)
            eco_mgr = getattr(ctx, 'economic_db_manager', None)
            if eco_mgr:
                try:
                    conn = eco_mgr.get_connection()
                    # Booléen passé en paramètre : en PostgreSQL la colonne est BOOLEAN, et « acknowledged = 0 » y échouait
                    # (boolean = integer), si bien que ce compte retombait toujours sur le fichier SQLite de repli, vide
                    row = conn.execute(
                        "SELECT COUNT(*) FROM flux_strategiques_alerts "
                        "WHERE created_at > ? AND acknowledged = ? AND " + VERIFIABLE_ALERTS_SQL,
                        (cutoff, False)
                    ).fetchone()
                    conn.close()
                    result['flux_alerts'] = row[0] if row else 0
                    return result
                except Exception as e:
                    logger.debug('[OMEGA] Flux alerts (manager): %s', e)

            # Fallback SQLite direct
            import sqlite3, os
            instance_path = getattr(ctx, '_instance_path', None) or (
                self._app.instance_path if self._app else None)
            if not instance_path:
                return result
            db_path = os.path.join(instance_path, 'geopol.db')
            if not os.path.exists(db_path):
                return result
            conn = sqlite3.connect(db_path, timeout=5)
            try:
                row = conn.execute(
                    "SELECT COUNT(*) FROM flux_strategiques_alerts "
                    "WHERE created_at > ? AND acknowledged = ? AND " + VERIFIABLE_ALERTS_SQL,
                    (cutoff, False)
                ).fetchone()
                result['flux_alerts'] = row[0] if row else 0
            except Exception:
                result['flux_alerts'] = 0
            finally:
                conn.close()
        except Exception as e:
            logger.debug('[OMEGA] Flux alerts collect : %s', e)
        return result

    def _collect_travel_warnings(self) -> dict:
        """Avis de voyage élevés (Level 3+4) via Redis travel:advisories:latest."""
        result = {}
        try:
            # Source primaire : Redis (alimenté par Celery task refresh_travel_advisories)
            import os, json as _json
            try:
                import redis as _redis
                r = _redis.from_url(os.getenv('REDIS_URL', 'redis://localhost:6379/0'), decode_responses=True)
                raw = r.get('travel:advisories:latest')
                if raw:
                    advisories = _json.loads(raw) if isinstance(raw, str) else raw
                    high_risk = count_advised_against(advisories)
                    result['travel_warnings'] = high_risk
                    return result
            except Exception:
                pass
            # Fallback : service direct si disponible
            ctx = self._get_ctx()
            if ctx:
                travel_svc = getattr(ctx, 'travel_advisories_service', None)
                if travel_svc and hasattr(travel_svc, 'scan_all_sources'):
                    try:
                        data = travel_svc.scan_all_sources()
                        result['travel_warnings'] = data.get('total_advisories', 0)
                        return result
                    except Exception:
                        pass
        except Exception as e:
            logger.debug('[OMEGA] Travel warnings collect : %s', e)
        return result

    def _collect_archiviste_searches(self) -> dict:
        """Nombre de recherches archiviste (7 derniers jours)."""
        result = {}
        try:
            import sqlite3, os
            ctx = self._get_ctx()
            instance_path = None
            if ctx:
                instance_path = getattr(ctx, '_instance_path', None)
            if not instance_path and self._app:
                instance_path = self._app.instance_path
            if not instance_path:
                return result
            db_path = os.path.join(instance_path, 'archiviste_v4.db')
            if not os.path.exists(db_path):
                return result
            conn = sqlite3.connect(db_path, timeout=5)
            try:
                from datetime import timedelta
                cutoff = (datetime.utcnow() - timedelta(days=7)).isoformat()
                row = conn.execute(
                    "SELECT COUNT(*) FROM research_memories WHERE created_at > ?",
                    (cutoff,)
                ).fetchone()
                result['archiviste_searches'] = row[0] if row else 0
            except Exception:
                result['archiviste_searches'] = 0
            finally:
                conn.close()
        except Exception as e:
            logger.debug('[OMEGA] Archiviste searches collect : %s', e)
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
omega_collector = OmegaCollector()
