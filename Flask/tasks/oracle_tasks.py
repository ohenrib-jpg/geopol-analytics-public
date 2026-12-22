# Flask/tasks/oracle_tasks.py
"""
Tâches Celery — Oracle Prospective (P1→P3)
Orchestre le pipeline complet : extraction signaux → fusion DS → scénarios LLM.
Cycle toutes les 2h (tension haute) ou 6h (tension basse).
"""

import logging
import json
from datetime import datetime

logger = logging.getLogger(__name__)

# ── App Flask cached par worker (identique à ia_tasks.py) ────────────────────
_cached_app = None


def _get_app():
    global _cached_app
    if _cached_app is not None:
        return _cached_app
    try:
        from flask import current_app
        return current_app._get_current_object()
    except RuntimeError:
        pass
    import os
    from Flask.app_factory import create_app
    worker_type = os.environ.get('CELERY_WORKER_TYPE')
    _cached_app = create_app(worker_type=worker_type)
    logger.info(f"[CELERY] App Flask créée (profil={worker_type or 'full'})")
    return _cached_app


# ──────────────────────────────────────────────────────────────────────────────
# Import Celery
# ──────────────────────────────────────────────────────────────────────────────

try:
    from Flask.celery_app import celery_app
except ImportError:
    from celery_app import celery_app


# ──────────────────────────────────────────────────────────────────────────────
# Tâche principale Oracle P1→P3
# ──────────────────────────────────────────────────────────────────────────────

@celery_app.task(name='tasks.oracle.run_pipeline', bind=True, max_retries=2, queue='llm')
def run_oracle_pipeline(self, force_llm: bool = False):
    """
    Pipeline complet Oracle Prospective.
    1. P1 — SignalExtractor : lit les caches existants (geopol.db, rss_analyzer.db, Redis)
    2. P2 — FusionEngine    : Dempster-Shafer → tension_score + confiance
    3. P3 — ScenarioGenerator : LLM + RAG → 3 scénarios
    4. Persistance dans oracle_signals.db + Redis (clé oracle:latest)
    """
    ts_start = datetime.now().isoformat()
    logger.info("[ORACLE:TASK] Démarrage pipeline — %s", ts_start)

    try:
        # ── Import pipeline ────────────────────────────────────────────────────
        from Flask.oracle.signal_extractor  import SignalExtractor
        from Flask.oracle.fusion_engine     import FusionEngine
        from Flask.oracle.scenario_generator import ScenarioGenerator
        from Flask.oracle.oracle_db         import init_db, insert_signals, insert_forecast

        # Garantir que les tables existent (idempotent)
        init_db()

        # ── P1 : Extraction des signaux (le pipeline seul apprend l'histoire propre des composantes) ─────────────
        extractor = SignalExtractor()
        snapshot  = extractor.extract(persist=True)

        signal_id = insert_signals(snapshot)
        logger.debug("[ORACLE:P1] Snapshot persisté (id=%s)", signal_id)

        # ── P2 : Fusion Dempster-Shafer ────────────────────────────────────────
        fusion   = FusionEngine()
        fusion_result = fusion.fuse(snapshot)
        if not fusion_result.get('available'):
            # Aucun domaine mesuré : ni prévision ni cache. oracle:latest et oracle:adjusted expirent (3 h) et les deux
            # moteurs du Trade-Bot lisent alors l'Oracle comme absent, au lieu d'une croyance fabriquée.
            logger.warning("[ORACLE:TASK] Aucun domaine mesuré (couverture %s) : pas de prévision",
                           snapshot.get('coverage'))
            return {'success': False, 'reason': 'aucun domaine mesuré', 'signal_id': signal_id,
                    'coverage': snapshot.get('coverage')}
        tension  = fusion_result['tension_score']
        conf     = fusion_result['confidence']
        logger.info(
            "[ORACLE:P2] tension=%.3f conf=%.3f [Bel=%.3f Pl=%.3f] corr=%d contra=%d",
            tension, conf,
            fusion_result.get('ds_bel_tension'),
            fusion_result.get('ds_pl_tension'),
            len(fusion_result.get('corroborations', [])),
            len(fusion_result.get('contradictions', [])),
        )

        # ── P3 : Génération scénarios ──────────────────────────────────────────
        # Seuil bas → scénarios statiques (économise les tokens LLM)
        # Injecter le RAGIndexer pré-chargé depuis l'app Flask (évite reload BGE-M3)
        rag_indexer = None
        try:
            app = _get_app()
            rag_indexer = app.config.get('RAG_INDEXER')
        except Exception as e:
            logger.debug("[ORACLE:TASK] RAGIndexer non disponible: %s", e)

        gen      = ScenarioGenerator()
        forecast = gen.generate(fusion_result, snapshot, force_llm=force_llm,
                                rag_indexer=rag_indexer)
        logger.info(
            "[ORACLE:P3] Scénarios — modèle=%s RAG=%s",
            forecast.get('llm_model') or 'aucun (pas de scénario)',
            forecast.get('rag_used', False),
        )

        # ── Persistance forecast_history ──────────────────────────────────────
        scen = forecast.get('scenarios', {})
        forecast_id = insert_forecast({
            'timestamp_t':         forecast['timestamp'],
            'signal_snapshot_id':  signal_id,
            'tension_score':       tension,
            'confidence':          conf,
            'horizon_weeks':       4,
            'scenario_optimiste':  scen.get('optimiste', {}),
            'scenario_neutre':     scen.get('neutre', {}),
            'scenario_pessimiste': scen.get('pessimiste', {}),
            'ds_bel_tension':      forecast.get('ds_bel_tension'),
            'ds_pl_tension':       forecast.get('ds_pl_tension'),
            'ds_bel_stable':       forecast.get('ds_bel_stable'),
            'ds_pl_stable':        forecast.get('ds_pl_stable'),
            'corroborations':      forecast.get('corroborations', []),
            'contradictions':      forecast.get('contradictions', []),
            'llm_model':           forecast.get('llm_model', ''),
            'rag_used':            forecast.get('rag_used', False),
        })
        logger.debug("[ORACLE:P3] Forecast persisté (id=%s)", forecast_id)

        # ── Cache Redis (clé oracle:latest + oracle:adjusted, TTL 3h) ──────────
        _cache_oracle_result(forecast, signal_id, forecast_id)
        _cache_oracle_adjusted(forecast, fusion_result, signal_id, forecast_id)

        logger.info(
            "[ORACLE:TASK] Pipeline terminé — tension=%.3f conf=%.3f scénarios=%s",
            tension, conf, forecast.get('llm_model') or 'aucun (pas de scénario)',
        )
        return {
            'success':     True,
            'tension':     round(tension, 3),
            'confidence':  round(conf, 3),
            'forecast_id': forecast_id,
            'signal_id':   signal_id,
            'llm_model':   forecast.get('llm_model') or 'aucun (pas de scénario)',
        }

    except Exception as exc:
        logger.error("[ORACLE:TASK] Erreur pipeline: %s", exc, exc_info=True)
        raise self.retry(exc=exc, countdown=300)  # retry après 5 min


# ──────────────────────────────────────────────────────────────────────────────
# Cache Redis helper
# ──────────────────────────────────────────────────────────────────────────────

def _cache_oracle_result(forecast: dict, signal_id: int, forecast_id: int) -> None:
    """Stocke le dernier résultat Oracle dans Redis + tier-2 SQLite (TTL 3h)."""
    try:
        from Flask.utils.redis_cache import redis_set
        payload = {
            **forecast,
            'signal_id':   signal_id,
            'forecast_id': forecast_id,
        }
        redis_set('oracle:latest', payload, 10800)
        logger.debug("[ORACLE:CACHE] oracle:latest mis à jour (TTL=3h)")
    except Exception as e:
        logger.debug("[ORACLE:CACHE] Cache indisponible: %s", e)


def _cache_oracle_adjusted(forecast: dict, fusion_result: dict,
                           signal_id: int, forecast_id: int) -> None:
    """Stocke oracle:adjusted = oracle:latest enrichi des corrections Phase II.

    Contenu supplementaire par rapport a oracle:latest :
    - raw_tension : score brut AVANT correction biais
    - bias_corrected : True si le modele de calibration a ete applique
    - domain_precision : precision historique par domaine (eco/pol/emo)
    - calibration_stats : infos sur le modele de calibration LoRA
    - ds_uncertainty : incertitudes DS adaptatives utilisees
    """
    try:
        from Flask.utils.redis_cache import redis_set, redis_get
        from Flask.oracle.lora_trainer import get_calibration_stats

        # Recuperer la precision par domaine depuis oracle:source_weights
        from Flask.oracle.components import METHOD
        weights_data = redis_get('oracle:source_weights')
        domain_precision = {}
        if weights_data and 'avg_precision' in weights_data and weights_data.get('method') == METHOD:
            domain_precision = weights_data['avg_precision']

        payload = {
            **forecast,
            'signal_id': signal_id,
            'forecast_id': forecast_id,
            # Phase II — champs auto-correction
            'raw_tension': fusion_result.get('raw_tension', forecast.get('tension_score')),
            'bias_corrected': fusion_result.get('bias_corrected', False),
            'domain_precision': domain_precision,
            'calibration': get_calibration_stats(),
            # Fusion DS — scores/poids/patterns par domaine
            'domain_scores': fusion_result.get('domain_scores', {}),
            'domain_weights': fusion_result.get('domain_weights', {}),
            'domain_coverage': fusion_result.get('domain_coverage', {}),
            'domains_measured': fusion_result.get('domains_measured', []),
            'corroborations': fusion_result.get('corroborations', []),
            'contradictions': fusion_result.get('contradictions', []),
            'ds_bel_tension': fusion_result.get('ds_bel_tension'),
            'ds_pl_tension': fusion_result.get('ds_pl_tension'),
            # Sprint 2 — enveloppe epistemique (plage de lecture DS + correction GT)
            'epistemic': fusion_result.get('epistemic', {}),
            # Sprint 3 — conflit K cumulatif (coherence inter-sources Basava #5)
            'conflict_k': fusion_result.get('conflict_k'),
        }

        redis_set('oracle:adjusted', payload, 10800)

        # Cle separee pour consultation rapide par OMEGA/Trade-Bot
        if domain_precision:
            redis_set('oracle:domain_precision', {**domain_precision, 'method': METHOD}, 86400)

        logger.debug("[ORACLE:CACHE] oracle:adjusted mis a jour (TTL=3h)")
    except Exception as e:
        logger.debug("[ORACLE:CACHE] Cache adjusted indisponible: %s", e)


# ──────────────────────────────────────────────────────────────────────────────
# P4 — Validation des prévisions contre la réalité
# ──────────────────────────────────────────────────────────────────────────────

def _determine_realized_scenario(predicted_tension: float, reality_tension: float,
                                  scenarios: dict) -> str:
    """
    Détermine quel scénario (optimiste/neutre/pessimiste) correspond le mieux
    à la réalité observée, en croisant la direction de la tension.
    """
    delta = reality_tension - predicted_tension

    if delta > 0.10:
        # Tension a monté → le scénario pessimiste s'est réalisé
        return 'pessimiste'
    elif delta < -0.10:
        # Tension a baissé → scénario optimiste
        return 'optimiste'
    else:
        return 'neutre'


def _compute_domain_precision(snapshot_at_t: dict, snapshot_now: dict) -> dict:
    """
    Compare les composites par domaine entre la prévision (t0) et la réalité (t0+h).
    Retourne {domaine: précision 0-1} pour les seuls domaines mesurés aux deux dates.
    """
    from Flask.oracle.components import DOMAINS
    result = {}
    for domain in DOMAINS:
        old_val = (snapshot_at_t.get(domain) or {}).get('composite')
        new_val = (snapshot_now.get(domain) or {}).get('composite')
        if old_val is None or new_val is None:
            continue
        delta = abs(old_val - new_val)
        # précision : 1.0 si delta=0, 0.0 si delta≥0.5
        result[domain] = round(max(0.0, 1.0 - delta * 2), 4)
    return result


@celery_app.task(name='tasks.oracle.validate_forecasts', bind=True, queue='llm')
def validate_oracle_forecasts(self):
    """
    P4 — Valide les prévisions dont l'horizon est échu.

    Logique :
    1. Cherche les forecasts NON validés dont (timestamp_t + horizon_weeks) < maintenant
    2. Pour chaque prévision mature :
       a. Prend un snapshot frais des signaux réels (P1)
       b. Calcule le delta tension prévue vs réelle
       c. Mesure la précision par domaine (eco/pol/emo)
       d. Détermine le scénario réalisé
       e. Persiste dans forecast_outcome
    3. Met à jour les poids dynamiques de fusion (get_forecast_source_weights)
    """
    logger.info("[ORACLE:P4] Démarrage validation des prévisions échues")

    try:
        from Flask.oracle.oracle_db import get_connection
        from Flask.oracle.signal_extractor import SignalExtractor
        from Flask.oracle.fusion_engine import FusionEngine
        from Flask.oracle.components import DOMAINS, METHOD

        conn = get_connection()
        try:
            # ── 1. Trouver les prévisions matures non validées ────────────────
            # Comparaison Python-side (plus fiable que le datetime() SQLite
            # sur timestamps avec microsecondes au format ISO 8601T)
            candidates = conn.execute("""
                SELECT fh.id, fh.timestamp_t, fh.tension_score, fh.confidence,
                       fh.horizon_weeks, fh.signal_snapshot_id,
                       fh.scenario_optimiste, fh.scenario_neutre, fh.scenario_pessimiste,
                       sh.method AS signal_method
                FROM forecast_history fh
                LEFT JOIN forecast_outcome fo ON fo.forecast_id = fh.id
                LEFT JOIN signals_history sh ON sh.id = fh.signal_snapshot_id
                WHERE fo.id IS NULL
                ORDER BY fh.id ASC
                LIMIT 100
            """).fetchall()

            now = datetime.now()
            rows = []
            for r in candidates:
                try:
                    ts_str = r['timestamp_t']
                    # Normaliser le séparateur T→espace si besoin, tronquer microsecondes
                    ts_clean = ts_str.replace('T', ' ')[:19]
                    ts = datetime.fromisoformat(ts_clean)
                    horizon_days = (r['horizon_weeks'] or 4) * 7
                    if (now - ts).days >= horizon_days:
                        rows.append(r)
                        if len(rows) >= 20:
                            break
                except Exception as _te:
                    logger.debug("[ORACLE:P4] Timestamp parse error (id=%s): %s", r['id'], _te)

            if not rows:
                logger.info("[ORACLE:P4] Aucune prévision mature à valider (horizon ≥ %d j)",
                            (candidates[0]['horizon_weeks'] or 4) * 7 if candidates else 28)
                return {'success': True, 'validated': 0, 'message': 'rien à valider'}

            logger.info("[ORACLE:P4] %d prévisions matures à valider", len(rows))

            # ── 2. Snapshot frais de la réalité ───────────────────────────────
            extractor = SignalExtractor()
            reality_snapshot = extractor.extract()
            fusion = FusionEngine()
            reality_fusion = fusion.fuse(reality_snapshot)
            reality_tension = reality_fusion['tension_score']
            if reality_tension is None:
                logger.warning("[ORACLE:P4] Aucun domaine mesuré : validation reportée")
                return {'success': False, 'validated': 0, 'reason': 'aucun domaine mesuré'}
            reality_domains = {d: (reality_snapshot.get(d) or {}).get('composite') for d in DOMAINS}

            # ── S3.3 : Évaluer l'âge du cache des sources ────────────────
            cache_age_hours = 0.0
            try:
                from Flask.utils.redis_cache import redis_conn
                _rc = redis_conn()
                if _rc:
                    _cache_ages = []
                    for _ck in ('omega:latest', 'oracle:latest', 'economic:snapshot'):
                        _ttl = _rc.ttl(_ck)
                        if _ttl and _ttl > 0:
                            # TTL restant → age = TTL_max - TTL_restant
                            # omega:latest TTL 1800s, oracle:latest 10800s
                            _max_ttl = 10800 if 'oracle' in _ck else 1800
                            _age_s = max(0, _max_ttl - _ttl)
                            _cache_ages.append(_age_s / 3600.0)
                    if _cache_ages:
                        cache_age_hours = sum(_cache_ages) / len(_cache_ages)
            except Exception:
                pass

            logger.info("[ORACLE:P4] Réalité actuelle — tension=%.3f domaines=%s cache_age=%.1fh",
                        reality_tension, reality_domains, cache_age_hours)

            validated = 0
            for row in rows:
                forecast_id = row['id']
                predicted_tension = row['tension_score']
                horizon_w = row['horizon_weeks'] or 4

                # ── Récupérer le snapshot original (signaux au moment de la prévision)
                original_snapshot = {}
                if row['signal_snapshot_id']:
                    sig_row = conn.execute(
                        "SELECT * FROM signals_history WHERE id = ?",
                        (row['signal_snapshot_id'],)
                    ).fetchone()
                    if sig_row:
                        original_snapshot = {
                            'economic':    {'composite': sig_row['eco_composite']},
                            'supply':      {'composite': sig_row['sup_composite']},
                            'political':   {'composite': sig_row['pol_composite']},
                            'emotional':   {'composite': sig_row['emo_composite']},
                            'game_theory': {'composite': sig_row['gt_composite']},
                        }

                # ── Delta et précision globale ────────────────────────────────
                delta = abs(predicted_tension - reality_tension)
                # Précision : 1.0 si delta=0, 0.0 si delta≥0.5
                precision = round(max(0.0, 1.0 - delta * 2), 4)

                # ── S3.3 : Ajustement précision par âge du cache ─────────
                validation_inconclusive = False
                inconclusive_reason = None
                # Une prévision d'une autre méthode (avant la bascule) ne se compare pas à la réalité mesurée par la
                # méthode en cours : les deux tensions ne sont pas sur la même échelle
                if row['signal_method'] != METHOD:
                    validation_inconclusive = True
                    inconclusive_reason = f"méthode {row['signal_method'] or 'inconnue'} ≠ {METHOD}"
                elif cache_age_hours > 12:
                    inconclusive_reason = f'cache de {cache_age_hours:.1f} h'
                    validation_inconclusive = True
                    logger.warning(
                        "[ORACLE:P4] Cache age %.1fh > 12h — validation #%d marquee inconclusive",
                        cache_age_hours, forecast_id)
                elif cache_age_hours > 4:
                    precision_adj = precision * max(0.5, 1 - 0.1 * cache_age_hours)
                    logger.info(
                        "[ORACLE:P4] Cache age %.1fh — precision ajustee %.4f → %.4f",
                        cache_age_hours, precision, precision_adj)
                    precision = round(precision_adj, 4)

                # ── Précision par domaine ─────────────────────────────────────
                domain_prec = _compute_domain_precision(original_snapshot, reality_snapshot)

                # ── Scénario réalisé ──────────────────────────────────────────
                scenarios = {}
                for k in ('scenario_optimiste', 'scenario_neutre', 'scenario_pessimiste'):
                    try:
                        scenarios[k.replace('scenario_', '')] = json.loads(row[k]) if row[k] else {}
                    except Exception:
                        scenarios[k.replace('scenario_', '')] = {}

                realized = _determine_realized_scenario(predicted_tension, reality_tension, scenarios)

                # ── S3.3 : Si inconclusive, ne pas compter dans le hit rate ─
                if validation_inconclusive:
                    realized = 'inconclusive'
                    # NULL, ignoré par les moyennes (le 0.0 posé auparavant les tirait vers le bas)
                    precision = None
                    delta = None

                # ── Persister ─────────────────────────────────────────────────
                notes = json.dumps({
                    'method': row['signal_method'],
                    'domain_precision': domain_prec,
                    'predicted_tension': round(predicted_tension, 4),
                    'reality_tension': round(reality_tension, 4),
                    'horizon_weeks': horizon_w,
                    'reality_domains': reality_domains,
                    'cache_age_hours': round(cache_age_hours, 2),
                    'inconclusive': validation_inconclusive,
                    'inconclusive_reason': inconclusive_reason,
                }, default=str)

                conn.execute("""
                    INSERT INTO forecast_outcome
                    (forecast_id, timestamp_validation, reality_tension, delta,
                     precision_score, scenario_realized, notes)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    forecast_id,
                    datetime.now().isoformat(),
                    round(reality_tension, 4),
                    round(delta, 4) if delta is not None else None,
                    precision,
                    realized,
                    notes,
                ))
                validated += 1

                logger.info(
                    "[ORACLE:P4] Forecast #%d validé — prévu=%.3f réel=%.3f delta=%s "
                    "précision=%s scénario=%s (%s) domaines=%s",
                    forecast_id, predicted_tension, reality_tension,
                    delta, precision, realized, inconclusive_reason or 'concluante', domain_prec,
                )

            conn.commit()

            # ── 3. Recalculer les poids dynamiques ────────────────────────────
            _update_source_weights(conn)

            logger.info("[ORACLE:P4] %d prévisions validées avec succès", validated)
            return {
                'success': True,
                'validated': validated,
                'reality_tension': round(reality_tension, 4),
            }

        finally:
            conn.close()

    except Exception as exc:
        logger.error("[ORACLE:P4] Erreur validation: %s", exc, exc_info=True)
        return {'success': False, 'error': str(exc)}


def _update_source_weights(conn) -> None:
    """
    Recalcule et stocke les poids dynamiques des cinq domaines dans Redis depuis les précisions par domaine des
    validations concluantes de la méthode en cours (forecast_outcome).
    """
    try:
        rows = conn.execute("""
            SELECT notes FROM forecast_outcome
            WHERE notes IS NOT NULL
            ORDER BY id DESC LIMIT 30
        """).fetchall()

        # Notes de la méthode en cours seulement, validations concluantes seulement
        from Flask.oracle.oracle_db import outcome_notes, weights_from_precision
        notes = outcome_notes(rows)
        weights = weights_from_precision(notes)
        if weights is None:
            logger.info("[ORACLE:P4] Précisions insuffisantes sous la méthode en cours (%d validation(s)) : "
                        "poids a priori", len(notes))
            return

        # Stocker dans Redis pour lecture rapide par FusionEngine
        try:
            from Flask.utils.redis_cache import redis_set
            redis_set('oracle:source_weights', weights, 86400)
            # Cle separee pour consultation directe (II-2)
            # avec sa methode : les moteurs du Trade-Bot ne lisent que les precisions de la methode en cours
            redis_set('oracle:domain_precision', {**weights['avg_precision'], 'method': weights['method']}, 86400)
            logger.info("[ORACLE:P4] Poids + domain_precision mis a jour: %s", weights)
        except Exception as e:
            logger.debug("[ORACLE:P4] Cache indisponible pour poids: %s", e)

        # ── S3.2 : Seuils adaptatifs — calibrer oracle:confidence_threshold ──
        # Stratifier la precision par bins de confiance
        try:
            bins = {'low': [], 'mid': [], 'high': []}  # 0-0.3, 0.3-0.6, 0.6-1.0
            for data in notes:
                try:
                    pred_t = data.get('predicted_tension')
                    real_t = data.get('reality_tension')
                    if pred_t is None or real_t is None:
                        continue
                    # Utiliser la confiance comme proxy (tension normalisee)
                    prec = max(0.0, 1.0 - abs(pred_t - real_t) * 2)
                    # Classifier par confiance du forecast
                    # On recalcule conf = abs(pred_t - 0.5) * 2 comme proxy
                    conf_proxy = abs(pred_t - 0.5) * 2
                    if conf_proxy < 0.3:
                        bins['low'].append(prec)
                    elif conf_proxy < 0.6:
                        bins['mid'].append(prec)
                    else:
                        bins['high'].append(prec)
                except Exception:
                    continue

            # Ajuster le seuil : si les predictions basse confiance
            # sont plus precises que la moyenne, abaisser le seuil
            # Précision moyenne de toutes les prévisions évaluées (avg_eco/avg_pol/avg_emo venaient d'un autre bloc et
            # n'existaient pas ici : le calibrage levait NameError à chaque passage et n'avait jamais tourné)
            all_prec = bins['low'] + bins['mid'] + bins['high']
            avg_all = sum(all_prec) / len(all_prec) if all_prec else 0.0
            avg_low = sum(bins['low']) / len(bins['low']) if bins['low'] else 0
            current_threshold = 0.65

            try:
                from Flask.utils.redis_cache import redis_get as _rg
                raw_th = _rg('oracle:confidence_threshold')
                if raw_th is not None:
                    current_threshold = float(raw_th)
            except Exception:
                pass

            if len(bins['low']) >= 3 and avg_low > avg_all * 0.8:
                # Les predictions basse confiance marchent bien → abaisser
                new_threshold = max(0.45, current_threshold - 0.05)
            elif len(bins['high']) >= 3:
                avg_high = sum(bins['high']) / len(bins['high'])
                if avg_high < 0.3:
                    # Les predictions haute confiance sont mauvaises → relever
                    new_threshold = min(0.80, current_threshold + 0.05)
                else:
                    new_threshold = current_threshold
            else:
                new_threshold = current_threshold

            if new_threshold != current_threshold:
                from Flask.utils.redis_cache import redis_set as _rs
                _rs('oracle:confidence_threshold', new_threshold, 86400 * 7)
                logger.info("[ORACLE:P4] Seuil confiance ajuste: %.2f → %.2f", current_threshold, new_threshold)
        except Exception as th_err:
            logger.debug("[ORACLE:P4] Erreur calibration seuil: %s", th_err)

    except Exception as e:
        logger.warning("[ORACLE:P4] Erreur calcul poids: %s", e)
