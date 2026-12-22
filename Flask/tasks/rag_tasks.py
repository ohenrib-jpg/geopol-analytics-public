"""
Tâches Celery — RAG (réindexation FAISS BGE-M3)
Déporte l'indexation hors de gunicorn.

Post-migration PostgreSQL : la queue SQLite (RagQueue) est obsolète.
La réindexation est pilotée directement par Celery Beat :
  - reindex_incremental (*/30 min) : réindexe les domaines à fort volume
  - reindex_full (dimanche 4h) : réindexation complète de tous les domaines
  - reindex_domains : réindexation manuelle d'un ou plusieurs domaines
"""

import logging
import time
from Flask.celery_app import celery_app

logger = logging.getLogger(__name__)

# Domaines à fort volume → mode incrémental en routine
_INCREMENTAL_DOMAINS = ['rss', 'social', 'economic', 'conflict', 'intelligence', 'security', 'archive', 'relations',
                        'mesures', 'actes', 'documentation']
# Reconstruction complète : petits domaines d'abord, un domaine par tâche (une coupure ou un redémarrage ne perd que
# le domaine en cours ; constat du 26/10/2026 : demo et sdr non reconstruits depuis environ 44 jours)
FULL_ORDER = ['sdr', 'demo', 'economic', 'relations', 'intelligence', 'security', 'mesures', 'actes',
              'documentation', 'archive', 'conflict', 'rss', 'social']
# Domaines petits → réindexation complète uniquement
_FULL_ONLY_DOMAINS = ['sdr', 'demo']


def _update_rag_counters(rag_indexer, ttl):
    """
    Met à jour le compteur RAG de façon fiable, indépendamment de l'état mémoire.

    Écrit un fichier léger idx_{domain}.count par domaine chargé (lu ensuite par
    le snapshot homepage via get_rag_doc_count), puis met à jour la clé Redis
    `rag:index:doc_count` (fallback/backward-compat).
    """
    total_vecs = 0
    for _d, _idx in rag_indexer.indexes.items():
        if _idx.size > 0:
            try:
                _idx.index_path.with_suffix('.count').write_text(str(_idx.size))
            except Exception:
                pass
            total_vecs += _idx.size
    try:
        from Flask.utils.redis_cache import redis_conn as _rc
        _r = _rc()
        if _r and total_vecs > 0:
            _r.setex('rag:index:doc_count', ttl, total_vecs)
    except Exception:
        pass
    return total_vecs


@celery_app.task(name='geopol.rag.reindex_domains', bind=True,
                 max_retries=1, time_limit=1800, soft_time_limit=1500)
def reindex_domains(self, domains=None, force=False):
    """
    Réindexe un ou plusieurs domaines FAISS.
    Appelable manuellement : reindex_domains.delay(domains=['rss','social'])
    """
    try:
        app = _get_app()
        with app.app_context():
            rag_indexer = app.config.get('RAG_INDEXER')
            if not rag_indexer:
                return {'success': False, 'error': 'RAG_INDEXER non disponible'}

            target = domains or rag_indexer.DOMAINS
            success = []
            errors = {}

            for domain in target:
                try:
                    if domain in _INCREMENTAL_DOMAINS and not force:
                        n = rag_indexer.index_domain_incremental(domain)
                    else:
                        n = rag_indexer.index_domain(domain, force=force)
                    success.append({'domain': domain, 'chunks': n})
                    logger.info(f"[RAG] {domain}: {n} chunks indexés")
                except Exception as e:
                    errors[domain] = str(e)
                    logger.error(f"[RAG] Erreur indexation '{domain}': {e}")

            logger.info(f"[RAG] Reindex terminé: {len(success)} OK, {len(errors)} erreurs")
            return {'success': True, 'reindexed': success, 'errors': errors}

    except Exception as e:
        logger.error(f"[RAG] Erreur reindex_domains: {e}", exc_info=True)
        raise self.retry(exc=e, countdown=120)


@celery_app.task(name='geopol.rag.reindex_incremental',
                 time_limit=2700, soft_time_limit=2400)
def reindex_incremental():
    """
    Tâche Beat (*/30 min) : réindexation incrémentale — 1 domaine par cycle en rotation.
    Cycle : rss → social → economic → conflict → rss → ...
    Évite le time_limit en ne traitant qu'un domaine à la fois (~10-15 min max).
    """
    try:
        app = _get_app()
        with app.app_context():
            rag_indexer = app.config.get('RAG_INDEXER')
            if not rag_indexer:
                logger.error("[RAG] RAG_INDEXER absent — le worker n'a pas initialisé le module IA ou RAG standalone")
                return {'success': False, 'error': 'RAG_INDEXER non disponible'}

            # Rotation : Redis stocke l'index du prochain domaine
            try:
                from Flask.utils.redis_cache import redis_conn as _rc
                _r = _rc()
                idx = int(_r.get('rag:incremental:domain_idx') or 0) if _r else 0
            except Exception:
                idx = 0

            domain = _INCREMENTAL_DOMAINS[idx % len(_INCREMENTAL_DOMAINS)]
            next_idx = (idx + 1) % len(_INCREMENTAL_DOMAINS)

            t0 = time.time()
            try:
                n = rag_indexer.index_domain_incremental(domain)
                results = {domain: n}
                total_chunks = n
            except Exception as e:
                results = {domain: f'error: {e}'}
                total_chunks = 0
                logger.error(f"[RAG] Incrémental {domain}: {e}")

            # Avancer le curseur même en cas d'erreur (ne pas bloquer sur un domaine cassé)
            try:
                from Flask.utils.redis_cache import redis_conn as _rc
                _r2 = _rc()
                if _r2:
                    _r2.set('rag:incremental:domain_idx', next_idx)
                logger.info(f"[RAG] Curseur rotation avancé: {domain}(idx={idx}) → next={_INCREMENTAL_DOMAINS[next_idx]}(idx={next_idx})")
            except Exception as e:
                logger.error(f"[RAG] ERREUR avancement curseur Redis: {e} — rotation bloquée!")

            elapsed = time.time() - t0
            if total_chunks > 0:
                logger.info(
                    f"[RAG] Incrémental: {total_chunks} chunks ajoutés "
                    f"({domain}) en {elapsed:.1f}s"
                )

            # Mettre a jour le compteur RAG (fichiers .count + clé Redis fallback)
            try:
                _update_rag_counters(rag_indexer, 7200)
            except Exception:
                pass

            # Liberer la memoire des embeddings/FAISS intermediaires
            import gc
            gc.collect()

            return {
                'success': True,
                'total_chunks': total_chunks,
                'elapsed_s': round(elapsed, 1),
                'domain': domain,
                'domains': results
            }

    except Exception as e:
        logger.error(f"[RAG] Erreur reindex_incremental: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='geopol.rag.reindex_full',
                 time_limit=600, soft_time_limit=540, max_retries=0)
def reindex_full():
    """
    Tâche Beat (dimanche 4h) : reconstruction complète, un domaine par tâche, petits domaines d'abord (FULL_ORDER).
    Une tâche coupée (limite de temps, redémarrage du serveur) ne fait perdre que son domaine ; les suivants
    continuent.
    """
    from celery import chain
    jobs = chain(*(reindex_one_domain.si(domain).set(queue='slow') for domain in FULL_ORDER))
    jobs.apply_async()
    logger.info(f"[RAG] Reconstruction complète planifiée, domaine par domaine : {FULL_ORDER}")
    return {'success': True, 'scheduled': FULL_ORDER}


@celery_app.task(name='geopol.rag.reindex_one_domain',
                 time_limit=14400, soft_time_limit=14100,
                 acks_late=False, reject_on_worker_lost=False, max_retries=0)
def reindex_one_domain(domain):
    """Reconstruction complète d'un domaine. Une erreur est dite et rendue, sans arrêter la chaîne."""
    t0 = time.time()
    try:
        app = _get_app()
        with app.app_context():
            rag_indexer = app.config.get('RAG_INDEXER')
            if not rag_indexer:
                return {'success': False, 'domain': domain, 'error': 'RAG_INDEXER non disponible'}
            n = rag_indexer.index_domain(domain, force=True)
            try:
                _update_rag_counters(rag_indexer, 86400)
            except Exception:
                pass
            logger.info(f"[RAG] Reconstruction {domain} : {n} morceaux en {time.time() - t0:.0f} s")
            return {'success': True, 'domain': domain, 'chunks': n, 'elapsed_s': round(time.time() - t0, 1)}
    except Exception as e:
        logger.error(f"[RAG] Reconstruction {domain} en échec : {e}", exc_info=True)
        return {'success': False, 'domain': domain, 'error': str(e)}


@celery_app.task(name='geopol.rag.dedupe_indexes', time_limit=3600, soft_time_limit=3500)
def dedupe_indexes(domains=None):
    """Retire une fois pour toutes les morceaux identiques des index existants, sans revectoriser."""
    app = _get_app()
    with app.app_context():
        rag_indexer = app.config.get('RAG_INDEXER')
        if not rag_indexer:
            return {'success': False, 'error': 'RAG_INDEXER non disponible'}
        out = {}
        for domain in domains or rag_indexer.DOMAINS:
            try:
                out[domain] = rag_indexer.indexes[domain].dedupe()
            except Exception as e:
                out[domain] = {'error': str(e)}
        logger.info(f"[RAG] Dédoublonnage : {out}")
        failed = sorted(d for d, r in out.items() if r.get('error'))
        return {'success': not failed, 'domains': out, **({'failed': failed} if failed else {})}


# Compat : garder l'ancien nom pour les appels existants
reindex_check = reindex_incremental


def _get_app():
    """Crée/récupère l'app Flask — utilise le cache partagé."""
    from Flask.tasks.task_utils import _get_app as _shared_get_app
    return _shared_get_app()
