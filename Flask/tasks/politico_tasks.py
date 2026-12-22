"""
Taches Celery — Politico-meter
Scan periodique des articles/posts + agregation quotidienne.
Snapshot Redis pour injection RAG (Phase C).
Collecte sociale dediee par pays (round-robin exhaustif, zero biais).
"""

import json
import logging
from datetime import datetime, timedelta

from Flask.celery_app import celery_app

logger = logging.getLogger(__name__)

# Pays couverts par la collecte sociale PM
PM_COUNTRIES = ['FR', 'US', 'RU', 'CN', 'EU']


def _get_app():
    """Cree/recupere l'app Flask — utilise le cache partage."""
    from Flask.tasks.task_utils import _get_app as _shared_get_app
    return _shared_get_app()


def _get_service():
    """Recupere le PoliticoMeterService depuis le contexte Flask."""
    app = _get_app()
    svc = app.config.get('politico_meter_service')
    if not svc:
        raise RuntimeError("politico_meter_service non disponible dans app.config")
    return svc


@celery_app.task(name='geopol.politico.scan_mentions',
                 bind=True, max_retries=1, time_limit=600,
                 soft_time_limit=540)
def scan_mentions(self):
    """Scan incrementiel des articles + posts sociaux (depuis 48h)."""
    try:
        app = _get_app()
        with app.app_context():
            from datetime import datetime, timedelta
            svc = _get_service()
            since = datetime.utcnow() - timedelta(hours=48)
            rss = svc.scan_articles(since=since)
            social = svc.scan_social_posts(since=since)
            logger.info("[POLITICO] Scan Celery termine — RSS: %s, Social: %s", rss, social)
            return {'rss': rss, 'social': social}
    except Exception as e:
        logger.error("[POLITICO] scan_mentions erreur: %s", e, exc_info=True)
        raise self.retry(exc=e, countdown=120)


@celery_app.task(name='geopol.politico.aggregate_daily',
                 bind=True, max_retries=1, time_limit=1200,
                 soft_time_limit=1140)
def aggregate_daily(self):
    """Recalcule les agregats quotidiens (30j) + composite scores."""
    try:
        app = _get_app()
        with app.app_context():
            svc = _get_service()
            n = svc.compute_daily_aggregates(days=30)
            logger.info("[POLITICO] Agregation Celery termine — %d jours traites", n)
            return {'days_updated': n}
    except Exception as e:
        logger.error("[POLITICO] aggregate_daily erreur: %s", e, exc_info=True)
        raise self.retry(exc=e, countdown=120)


@celery_app.task(name='geopol.politico.scrape_wikipedia',
                 bind=True, max_retries=0, time_limit=600,
                 soft_time_limit=540)
def scrape_wikipedia_all(self):
    """Scrape Wikipedia pour toutes les personnalites (photos + resumes). A lancer manuellement."""
    try:
        app = _get_app()
        with app.app_context():
            svc = _get_service()
            results = svc.scrape_all_wikipedia(force=False)
            ok = sum(1 for r in results if r.get('ok'))
            skipped = sum(1 for r in results if r.get('skipped'))
            logger.info("[POLITICO] Wikipedia scrape termine — %d OK, %d skipped, %d total",
                        ok, skipped, len(results))
            return {'ok': ok, 'skipped': skipped, 'total': len(results)}
    except Exception as e:
        logger.error("[POLITICO] scrape_wikipedia erreur: %s", e, exc_info=True)
        return {'error': str(e)}


@celery_app.task(name='geopol.politico.recalc_scope',
                 bind=True, max_retries=0, time_limit=1800,
                 soft_time_limit=1740)
def recalc_scope(self):
    """Recalcule le scope NAT/INT des mentions existantes + re-agregation."""
    try:
        app = _get_app()
        with app.app_context():
            svc = _get_service()
            rss_result = svc.recalc_scope()
            social_result = svc.recalc_scope_social()
            n = svc.compute_daily_aggregates(days=365)
            logger.info("[POLITICO] recalc_scope Celery — rss=%s, social=%s, agregation: %d jours",
                        rss_result, social_result, n)
            return {'recalc_rss': rss_result, 'recalc_social': social_result, 'days_updated': n}
    except Exception as e:
        logger.error("[POLITICO] recalc_scope erreur: %s", e, exc_info=True)
        return {'error': str(e)}


@celery_app.task(name='geopol.politico.retroanalyze',
                 bind=True, max_retries=0, time_limit=28800,
                 soft_time_limit=28200)
def retroanalyze(self):
    """Retro-analyse complete (tous les articles, sans filtre date). A lancer manuellement."""
    try:
        app = _get_app()
        with app.app_context():
            svc = _get_service()
            rss = svc.scan_articles()
            social = svc.scan_social_posts()
            n = svc.compute_daily_aggregates(days=365)
            logger.info("[POLITICO] Retro-analyse complete — RSS: %s, Social: %s, Agg: %d", rss, social, n)
            return {'rss': rss, 'social': social, 'days_updated': n}
    except Exception as e:
        logger.error("[POLITICO] retroanalyze erreur: %s", e, exc_info=True)
        return {'error': str(e)}


# ── Snapshot Redis pour RAG Phase C ──────────────────────────────────────────

@celery_app.task(name='geopol.politico.snapshot_to_redis',
                 bind=True, max_retries=0, time_limit=1200,
                 soft_time_limit=1100)
def snapshot_to_redis(self):
    """Pousse un résumé PM (top personnalités par pays, 7j) dans Redis pour le RAG.

    Clé Redis : pm:daily_summary (TTL 6h)
    Contenu : {countries: {FR: {personalities: [...], stats: {...}}, ...}, generated_at: ...}
    """
    try:
        app = _get_app()
        with app.app_context():
            svc = _get_service()
            countries = svc.get_countries()

            summary = {'countries': {}, 'generated_at': datetime.utcnow().isoformat()}
            total_pers = 0

            for c in countries:
                code = c['code']
                try:
                    personalities = svc.get_personalities_with_aggregates(
                        country_code=code, days=7, skip_live_counts=True
                    )
                except Exception as e:
                    logger.warning("[POLITICO:SNAPSHOT] %s erreur: %s", code, e)
                    continue

                if not personalities:
                    continue

                # Top 10 par volume de mentions pour le snapshot RAG
                sorted_by_mentions = sorted(personalities,
                                            key=lambda x: x.get('total_mentions', 0),
                                            reverse=True)
                top = []
                for p in sorted_by_mentions[:10]:
                    sent = p.get('sentiment_pct', {})
                    dominant = max(sent, key=sent.get) if sent else 'N/A'
                    top.append({
                        'name': p.get('name', '?'),
                        'role': p.get('role', ''),
                        'affiliation': p.get('affiliation', ''),
                        'composite_score': p.get('composite_score', 0),
                        'score_nat': p.get('score_nat', 0),
                        'score_int': p.get('score_int', 0),
                        'total_mentions': p.get('total_mentions', 0),
                        'rss_mentions': p.get('rss_count_nat', 0) + p.get('rss_count_int', 0),
                        'social_mentions': p.get('social_count_nat', 0) + p.get('social_count_int', 0),
                        'dominant_sentiment': dominant,
                        'sentiment_pct': sent,
                    })

                summary['countries'][code] = {
                    'label': c.get('label', code),
                    'n_personalities': c.get('n_personalities', 0),
                    'top_personalities': top,
                }
                total_pers += len(top)

            # Écrire dans Redis (TTL 6h)
            from Flask.utils.redis_cache import redis_conn
            r = redis_conn()
            if r:
                r.setex('pm:daily_summary', 43200, json.dumps(summary, ensure_ascii=False))
                # Clés scores/net_opinion attendues par le dashboard et le diag
                scores_data = {}
                net_opinion_data = {}
                for code, cdata in summary.get('countries', {}).items():
                    tops = cdata.get('top_personalities', [])
                    if tops:
                        scores_data[code] = [
                            {'name': p['name'], 'score': p['composite_score'],
                             'mentions': p['total_mentions']}
                            for p in tops[:5]
                        ]
                        # Net opinion = moyenne pondérée du sentiment dominant
                        pos_sum, neg_sum, count = 0, 0, 0
                        for p in tops:
                            sp = p.get('sentiment_pct', {})
                            pos_sum += sp.get('positive', 0)
                            neg_sum += sp.get('negative', 0)
                            count += 1
                        if count > 0:
                            net_opinion_data[code] = round(
                                (pos_sum - neg_sum) / count, 2
                            )
                scores_payload = {
                    'countries': scores_data,
                    'generated_at': summary.get('generated_at'),
                }
                opinion_payload = {
                    'countries': net_opinion_data,
                    'generated_at': summary.get('generated_at'),
                }
                r.setex('politico:scores:latest', 43200,
                        json.dumps(scores_payload, ensure_ascii=False))
                r.setex('politico:net_opinion:latest', 43200,
                        json.dumps(opinion_payload, ensure_ascii=False))
                # Tier-3 : archiver scores PM (cle distincte pour ne pas reset TTL)
                try:
                    from Flask.utils.redis_cache import persist_indicator
                    persist_indicator('politico_scores', scores_payload,
                                      redis_key='ts:politico_scores', ttl=86400)
                    persist_indicator('politico_net_opinion', net_opinion_data,
                                      redis_key='ts:politico_net_opinion', ttl=86400)
                except Exception:
                    pass
                logger.info(
                    "[POLITICO:SNAPSHOT] Redis pm:daily_summary + scores + net_opinion"
                    " — %d pays, %d personnalités",
                    len(summary['countries']), total_pers,
                )
            else:
                logger.warning("[POLITICO:SNAPSHOT] Redis indisponible, snapshot non écrit")

            return {
                'countries': len(summary['countries']),
                'personalities': total_pers,
            }
    except Exception as e:
        logger.error("[POLITICO:SNAPSHOT] erreur: %s", e, exc_info=True)
        return {'error': str(e)}


# ── Collecte sociale dédiée par pays ──────────────────────────────────────────
# Round-robin exhaustif : chaque personnalité × chaque plateforme.
# Planifié 1x/jour par pays, échelonné sur 24h via Beat.

def _get_social_aggregator():
    """Récupère le SocialAggregator depuis le contexte Flask."""
    app = _get_app()
    agg = app.config.get('social_aggregator')
    if not agg:
        raise RuntimeError("social_aggregator non disponible dans app.config")
    return agg


@celery_app.task(name='geopol.politico.social_country',
                 bind=True, max_retries=1, time_limit=1800,
                 soft_time_limit=1740)
def social_country(self, country_code: str):
    """Collecte sociale exhaustive pour toutes les personnalités d'un pays.

    Recherche chaque nom sur Bluesky, Reddit, Nitter, Mastodon.
    Les posts collectés sont sauvegardés dans social_posts,
    puis scan_mentions les rattachera aux personnalités.
    """
    try:
        app = _get_app()
        with app.app_context():
            agg = _get_social_aggregator()
            result = agg.fetch_pm_social_for_country(country_code, max_per_platform=20)
            logger.info("[POLITICO:SOCIAL:%s] %s", country_code, result)
            return result
    except Exception as e:
        logger.error("[POLITICO:SOCIAL:%s] erreur: %s", country_code, e, exc_info=True)
        raise self.retry(exc=e, countdown=300)


@celery_app.task(name='geopol.politico.social_all_countries',
                 bind=True, max_retries=0, time_limit=7200,
                 soft_time_limit=7100)
def social_all_countries(self):
    """Lance la collecte PM séquentielle pour tous les pays.

    Utilisé comme fallback si les tâches par pays ne sont pas planifiées.
    Exécute FR → US → RU → CN → EU en séquence.
    """
    try:
        app = _get_app()
        with app.app_context():
            agg = _get_social_aggregator()
            results = {}
            for cc in PM_COUNTRIES:
                try:
                    results[cc] = agg.fetch_pm_social_for_country(cc, max_per_platform=20)
                except Exception as e:
                    logger.error("[POLITICO:SOCIAL:%s] erreur: %s", cc, e)
                    results[cc] = {'error': str(e)}
            logger.info("[POLITICO:SOCIAL:ALL] Terminé — %s", {k: v.get('total_posts', 0) for k, v in results.items()})
            return results
    except Exception as e:
        logger.error("[POLITICO:SOCIAL:ALL] erreur: %s", e, exc_info=True)
        return {'error': str(e)}
