# Flask/archiviste_v4/routes/api_routes.py
"""
Routes API pour Archiviste v4
"""

from flask import Blueprint, jsonify, request, render_template
import json as _json
import logging
import time
from datetime import datetime
from ..config import HISTORICAL_PERIODS
from ..core.database import STOPWORDS, fold_text
from ..core.search_utils import (_PG_ACCENTS, _PG_FOLD, compact_results, filter_semantic_results,
                                 pg_word_filter as _pg_word_filter)
from ..core.archiviste_metrics import get_archiviste_metrics, PROMETHEUS_AVAILABLE
from Flask.utils.access import login_quota, public_rate_limit, superadmin_required

try:
    from celery.exceptions import SoftTimeLimitExceeded
except ImportError:                       # hors de Celery
    class SoftTimeLimitExceeded(Exception):
        """Signal de la limite souple de Celery (substitut hors de Celery)."""

logger = logging.getLogger(__name__)

# Mapping unifié des IDs texte vers des IDs entiers de la table themes
THEME_ID_MAPPING = {
    'dip_eu': 1,
    'pol_fran': 2,
    'pol_inter': 3,
    'sc_te': 4,
    'secgouv': 5,
    'eco_fin': 6,
    # alias alternatifs
    'politique_france': 2,
    'geopolitique': 3,
    'economie': 6,
    'defense': 5,
    'conflits-armes': 1,
    'diplomatie': 1,
    'securite': 5,
}


def _remember_search(kind, query, period_key='', start_year=None, end_year=None, days=None,
                     results=None, sources=None, duration_ms=None, from_cache=False):
    """Mémorise une recherche et rend les précédentes de la même requête (date, nombre
    de résultats) ; une erreur de mémorisation ne bloque jamais la recherche."""
    try:
        from ..core.database import ArchivisteDatabaseV4
        db = ArchivisteDatabaseV4()
        previous = db.previous_searches(query, kind=kind, period_key=period_key if kind == 'archives' else None,
                                        limit=3)
        compact = results if isinstance(results, list) else compact_results(results)
        db.record_search(kind, query, period_key=period_key, start_year=start_year, end_year=end_year,
                         days=days, sources=sources, results=compact, duration_ms=duration_ms,
                         from_cache=from_cache)
        return [{'created_at': p['created_at'], 'total': p['total']} for p in previous]
    except Exception as e:
        logger.warning(f"[HISTORY] Mémorisation impossible : {e}")
        return []


def _package_version():
    from .. import __version__
    return __version__


def run_temporal_query(service, query, days=30, limit=20, domains=None, with_sentiment=True,
                       use_cache=True, remember=True):
    """Calcul de la requête temporelle cross-module (articles, messages sociaux, RAG, Politico-mètre, sécurité,
    dépendances stratégiques, chaînes validées, documents et chaînes de l'Archiviste).

    Appelable sans requête HTTP (lot 6 de l'audit fonctionnel, 20/12/2026) : le pré-calcul et `temporal_helper`
    l'appelaient par `test_client` sur une route enregistrée dans le seul site, d'où une réponse 404, silencieuse, dans
    les workers (A18, A24). `service` porte `db_manager` et, s'ils existent, `rag_indexer` et `roberta`.

    Une source en échec ou non disponible figure dans `source_errors`, et `partial` le signale ; si toutes les sources
    interrogées échouent, `success` est faux. La limite souple de Celery n'est pas avalée par une source.
    """
    if domains is None:
        domains = ['rss', 'economic', 'conflict', 'archive']
    logger.info(f"[TEMPORAL] query={query!r} days={days} limit={limit}")

    # ── 0. Cache Tier-2 → Redis → live ──────────────────────
    import hashlib
    cache_key = 'archiviste:tq:' + hashlib.md5(
        f"{query}:{days}".encode()
    ).hexdigest()

    try:
        if not use_cache:
            raise LookupError('cache non lu')
        from Flask.utils.redis_cache import redis_get as _cache_get
        cached = _cache_get(cache_key)
        if cached and isinstance(cached, dict) and cached.get('success'):
            import time as _time
            cached_at = cached.get('_cached_at', 0)
            age = _time.time() - cached_at if cached_at else 999999
            # Servir le cache si < 6h (21600s)
            if age < 21600:
                cached['_from_cache'] = True
                cached['_cache_age_s'] = int(age)
                logger.info(f"[TEMPORAL] Cache hit {cache_key} (age {int(age)}s)")
                if remember:
                    cached['previous'] = _remember_search(
                        'internal', query, days=days, results=cached.get('results'),
                        from_cache=True)
                return cached
            else:
                logger.debug(f"[TEMPORAL] Cache stale {cache_key} (age {int(age)}s)")
    except LookupError:
        pass
    except Exception as e:
        logger.debug(f"[TEMPORAL] Cache check error: {e}")

    # Construire les mots-clés pour la recherche SQL (split sur espaces)
    keywords = [w for w in query.split() if len(w) >= 3]
    if not keywords:
        keywords = [query]
    # Termes significatifs (sans mots vides) : documents, chaînes, confirmation RAG
    terms = [w for w in keywords if fold_text(w) not in STOPWORDS] or keywords
    started = time.time()

    results = {'rss': [], 'social': [], 'rag': [],
               'politico': [], 'security': [], 'strategic': []}
    # Source en échec ou non disponible : déclarée (règle 4), jamais une liste vide qui se lirait « rien trouvé »
    source_errors = {}
    attempted = ['rss', 'social', 'politico', 'security', 'strategic', 'patterns', 'source_documents']

    def _fail(source, exc):
        if isinstance(exc, SoftTimeLimitExceeded):
            raise exc                   # limite souple de Celery : elle arrête l'appelant, pas une seule source
        source_errors[source] = f"{type(exc).__name__}: {exc}"[:200]

    # ── 1. Articles RSS (PostgreSQL) ──────────────────────────────
    # Mot entier, sans tenir compte des accents ni de la casse : « Delos »
    # trouve « Délos », mais plus « modelos »
    try:
        conn = service.db_manager.get_connection()
        cursor = conn.cursor()

        where_keywords, params = _pg_word_filter(keywords[:5])
        sql = f"""
            SELECT id, title, content, pub_date, sentiment_type,
                   sentiment_score, feed_url, global_score
            FROM (
                SELECT *, {_PG_FOLD.format("coalesce(title, '') || ' ' || coalesce(content, '')")} AS folded
                FROM articles
                WHERE pub_date >= NOW() - INTERVAL '{days} days'
            ) a
            WHERE {where_keywords}
            ORDER BY pub_date DESC
            LIMIT %s
        """
        params = list(_PG_ACCENTS) + params + [limit]

        cursor.execute(sql, params)
        rows = cursor.fetchall()

        for row in rows:
            results['rss'].append({
                'id': row[0],
                'title': row[1],
                'snippet': (row[2] or '')[:300],
                'date': row[3].isoformat() if row[3] else None,
                'sentiment_type': row[4],
                'sentiment_score': row[5],
                'source': row[6] or '',
                'global_score': row[7] or 0.0
            })
        conn.close()
        logger.info(f"[TEMPORAL] RSS: {len(results['rss'])} articles trouvés")
    except Exception as e:
        logger.warning(f"[TEMPORAL] RSS query error: {e}")
        _fail('rss', e)

    # ── 2. Posts sociaux (PostgreSQL) ─────────────────────────────
    try:
        conn = service.db_manager.get_connection()
        cursor = conn.cursor()

        # Colonnes de la table PostgreSQL (database_pg.py) : source_type, pub_date, sentiment_type. La requête
        # nommait platform, published_date et sentiment_label, absentes : elle échouait à chaque appel, en silence
        # jusqu'au lot 6, qui l'a fait apparaître dans source_errors (contrôle L6 du 20/12/2026 : 31 contextes sur 31)
        where_kw_s, params_s = _pg_word_filter(keywords[:5])
        sql_social = f"""
            SELECT id, content, author, source_type, pub_date,
                   sentiment_type, sentiment_score
            FROM (
                SELECT *, {_PG_FOLD.format("coalesce(content, '') || ' ' || coalesce(author, '')")} AS folded
                FROM social_posts
                WHERE pub_date >= NOW() - INTERVAL '{days} days'
            ) s
            WHERE {where_kw_s}
            ORDER BY pub_date DESC
            LIMIT %s
        """
        params_s = list(_PG_ACCENTS) + params_s + [limit]

        cursor.execute(sql_social, params_s)
        rows_s = cursor.fetchall()

        for row in rows_s:
            results['social'].append({
                'id': row[0],
                'content': (row[1] or '')[:300],
                'author': row[2] or '',
                'platform': row[3] or '',
                'date': row[4].isoformat() if row[4] else None,
                'sentiment_label': row[5],
                'sentiment_score': row[6]
            })
        conn.close()
        logger.info(f"[TEMPORAL] Social: {len(results['social'])} posts trouvés")
    except Exception as e:
        logger.warning(f"[TEMPORAL] Social query error: {e}")
        _fail('social', e)

    # ── 3. RAG FAISS (multi-domaines, dont les archives historiques) ──
    # Le plus-proche-voisin rend toujours k documents : sans plancher, un mot
    # rare (« Delos ») ramenait des articles sans rapport. On garde un document
    # s'il dépasse le plancher de pertinence ou s'il contient un terme (ou son
    # équivalent) ; pour une requête courte, la présence d'un terme est exigée.
    # Les domaines d'actualité respectent la fenêtre de dates.
    rag_rejected = []
    if getattr(service, 'rag_indexer', None):
        attempted.append('rag')
        try:
            rag_docs = service.rag_indexer.search(
                query, domains=domains, k=limit * 2
            )
            kept, rag_rejected = filter_semantic_results(rag_docs or [], terms, days)
            for doc in kept[:limit]:
                results['rag'].append({
                    'title': doc.get('title', ''),
                    'text': (doc.get('text') or '')[:300],
                    'domain': doc.get('domain') or doc.get('source', ''),
                    'date': doc.get('date', ''),
                    'relevance': round(doc.get('relevance_score', 0), 3),
                    'lexical': doc.get('_lexical', False),
                })
            logger.info(f"[TEMPORAL] RAG: {len(results['rag'])} docs retenus, "
                        f"{len(rag_rejected)} écartés")
        except Exception as e:
            logger.warning(f"[TEMPORAL] RAG search error: {e}")
            _fail('rag', e)
    else:
        source_errors['rag'] = "non disponible : index RAG non chargé dans ce service"

    # ── 4. Bridge retour — Politico-meter (PostgreSQL) ────────────
    try:
        conn_pm = service.db_manager.get_connection()
        cur_pm = conn_pm.cursor()

        # Chercher les personnalités dont le nom, rôle ou keywords match
        pm_like = []
        pm_params = []
        for kw in keywords[:5]:
            pm_like.append(
                "(LOWER(p.name) LIKE %s OR LOWER(p.role) LIKE %s "
                "OR LOWER(p.keywords) LIKE %s)"
            )
            pm_params.extend([f'%{kw.lower()}%'] * 3)

        pm_where = ' OR '.join(pm_like)  # OR: toute personnalité liée

        sql_pm = f"""
            SELECT p.id, p.name, p.country_code, p.role, p.affiliation,
                   p.wiki_photo_url,
                   COALESCE(a.composite_score, 0) AS composite,
                   COALESCE(a.score_nat, 0) AS score_nat,
                   COALESCE(a.score_int, 0) AS score_int,
                   COALESCE(a.rss_count_nat, 0) + COALESCE(a.rss_count_int, 0) AS mentions,
                   a.rss_sent_nat
            FROM pm_personalities p
            LEFT JOIN LATERAL (
                SELECT composite_score, score_nat, score_int,
                       rss_count_nat, rss_count_int, rss_sent_nat
                FROM pm_daily_aggregates
                WHERE personality_id = p.id
                ORDER BY day DESC LIMIT 1
            ) a ON true
            WHERE p.enabled = true AND ({pm_where})
            ORDER BY COALESCE(a.composite_score, 0) DESC
            LIMIT 10
        """

        cur_pm.execute(sql_pm, pm_params)
        for row in cur_pm.fetchall():
            # Parse le JSON sentiment stocké
            sent_data = {}
            if row[10]:
                try:
                    sent_data = _json.loads(row[10]) if isinstance(row[10], str) else row[10]
                except Exception:
                    pass
            results['politico'].append({
                'id': row[0],
                'name': row[1],
                'country': row[2],
                'role': row[3] or '',
                'affiliation': row[4] or '',
                'photo_url': row[5] or '',
                'composite_score': row[6],
                'score_nat': row[7],
                'score_int': row[8],
                'mentions': row[9],
                'sentiment': sent_data
            })
        conn_pm.close()
        logger.info(f"[TEMPORAL] Politico: {len(results['politico'])} personnalités")
    except Exception as e:
        logger.warning(f"[TEMPORAL] Politico bridge error: {e}")
        _fail('politico', e)

    # ── 5. Bridge retour — Sécurité (Redis cache) ────────────────
    try:
        from Flask.utils.redis_cache import redis_get as _arch_redis_get

        query_lower = query.lower()

        # 5a. Widget data (conflits actifs, sanctions, corruption)
        widget_raw = _arch_redis_get('sec:widget_data')
        if widget_raw:
            widget = widget_raw if isinstance(widget_raw, dict) else {}
            if widget:
                results['security'].append({
                    'type': 'overview',
                    'active_conflicts': widget.get('active_conflicts', 0),
                    'corruption_index': widget.get('corruption_index', 'N/A'),
                    'recent_sanctions': widget.get('recent_sanctions', 0),
                    'timestamp': widget.get('timestamp', '')
                })

        # 5b. CVE threats — filtrer par query
        cve_raw = _arch_redis_get('sec:threats:cve')
        if cve_raw and isinstance(cve_raw, dict):
            cve_list = cve_raw.get('vulnerabilities', cve_raw.get('cves', []))
            matched_cve = 0
            for cve in (cve_list or [])[:200]:
                desc = (cve.get('description') or cve.get('summary') or '').lower()
                cve_id = (cve.get('cve_id') or cve.get('id') or '').lower()
                if any(kw.lower() in desc or kw.lower() in cve_id for kw in keywords):
                    results['security'].append({
                        'type': 'cve',
                        'id': cve.get('cve_id') or cve.get('id', ''),
                        'description': (cve.get('description') or cve.get('summary') or '')[:300],
                        'severity': cve.get('severity') or cve.get('cvss_severity', ''),
                        'cvss': cve.get('cvss_score') or cve.get('cvss', 0),
                        'date': cve.get('published') or cve.get('pub_date', '')
                    })
                    matched_cve += 1
                    if matched_cve >= 5:
                        break

        # 5c. APT threats — filtrer par query
        apt_raw = _arch_redis_get('sec:threats:apt')
        if apt_raw and isinstance(apt_raw, dict):
            # La tâche publie ses groupes sous « data » (lu « groups » ici : jamais trouvé) ; depuis le lot 8
            # (20/12/2026), groupes MITRE ATT&CK : nom, alias, phrase d'attribution de MITRE. Aucun pays structuré
            # n'est publié : le champ reste absent plutôt que deviné (règle 8).
            apt_list = apt_raw.get('data') or apt_raw.get('groups') or apt_raw.get('apt_groups') or []
            matched_apt = 0
            for apt in apt_list:
                name = apt.get('menace') or apt.get('name') or ''
                desc = apt.get('attribution') or apt.get('description') or ''
                aliases = ' '.join(apt.get('aliases') or [])
                hay = f"{name} {aliases} {desc}".lower()
                if any(kw.lower() in hay for kw in keywords):
                    results['security'].append({
                        'type': 'apt',
                        'name': name,
                        'description': desc[:300],
                        'attack_id': apt.get('attack_id'),
                        'last_documented_activity': apt.get('derniere_activite'),
                        'press_mentions_30d': apt.get('mentions_presse_30j'),
                    })
                    matched_apt += 1
                    if matched_apt >= 5:
                        break

        logger.info(f"[TEMPORAL] Security: {len(results['security'])} éléments")
    except Exception as e:
        logger.warning(f"[TEMPORAL] Security bridge error: {e}")
        _fail('security', e)

    # ── 6. Bridge retour — Dép. Stratégiques (catalogue + Redis) ──
    try:
        from Flask.utils.redis_cache import redis_get as _arch_redis_get2

        # Charger les 3 catalogues de matériaux
        all_materials = {}
        for _cat_mod, _cat_name in [
            ('rare_earths', 'RARE_EARTHS_CATALOG'),
            ('semiconductors', 'SEMICONDUCTORS_CATALOG'),
            ('critical_minerals', 'CRITICAL_MINERALS_CATALOG'),
        ]:
            try:
                _mod = __import__(
                    f'Flask.fluxStrategiques.materials.{_cat_mod}',
                    fromlist=[_cat_name]
                )
                all_materials.update(getattr(_mod, _cat_name, {}))
            except ImportError:
                pass

        query_lower = query.lower()

        for code, mat in all_materials.items():
            mat_name = code.lower().replace('_', ' ')
            mat_apps = ' '.join(mat.get('applications', [])).lower()
            mat_producers = ' '.join(mat.get('main_producers', [])).lower()

            # Match si le query contient le nom du matériau ou vice-versa
            if any(kw.lower() in f"{mat_name} {mat_apps} {mat_producers}"
                   for kw in keywords):
                entry = {
                    'code': code,
                    'category': mat.get('category', ''),
                    'criticality': mat.get('criticality', ''),
                    'applications': mat.get('applications', [])[:5],
                    'main_producers': mat.get('main_producers', []),
                    'geopolitical_tension': mat.get('geopolitical_tension', ''),
                    'hhi': mat.get('supply_concentration_hhi', 0)
                }

                # Enrichir avec score risque Redis si disponible
                risk_data = _arch_redis_get2(f'flux:risk:{code}:EU27')
                if risk_data and isinstance(risk_data, dict):
                    entry['risk_score'] = risk_data.get('risk_score',
                                            risk_data.get('composite_score', 0))
                    entry['threats'] = risk_data.get('principales_menaces',
                                        risk_data.get('threats', []))[:3]

                results['strategic'].append(entry)

                if len(results['strategic']) >= 10:
                    break

        logger.info(f"[TEMPORAL] Strategic: {len(results['strategic'])} matériaux")
    except Exception as e:
        logger.warning(f"[TEMPORAL] Strategic bridge error: {e}")
        _fail('strategic', e)

    # ── 6b. Pattern Engine — chaînes causales validées ────────────
    results['patterns'] = []
    try:
        db_mgr = getattr(service, 'db_manager', None)
        if db_mgr:
            _pe_conn = db_mgr.get_connection()
            _pe_cur = _pe_conn.cursor()
            # Recherche full-text sur conditions_summary, outcome_summary, narrative
            _pe_like_clauses = ' OR '.join(
                ["conditions_summary ILIKE %s OR outcome_summary ILIKE %s OR narrative ILIKE %s"]
                * len(keywords)
            )
            _pe_params = []
            for kw in keywords:
                pat = f'%{kw}%'
                _pe_params.extend([pat, pat, pat])

            _pe_cur.execute(f"""
                SELECT chain_id, pattern_type, confidence, horizon_days,
                       conditions_summary, outcome_summary, narrative,
                       created_at
                FROM validated_chains
                WHERE {_pe_like_clauses}
                ORDER BY confidence DESC, created_at DESC
                LIMIT %s
            """, (*_pe_params, limit))

            for row in _pe_cur.fetchall():
                created_at = row[7]
                if hasattr(created_at, 'isoformat'):
                    created_at = created_at.isoformat()
                results['patterns'].append({
                    'chain_id': row[0],
                    'pattern_type': row[1],
                    'confidence': round(float(row[2]), 3) if row[2] else 0,
                    'horizon_days': row[3],
                    'conditions': row[4] or '',
                    'outcome': row[5] or '',
                    'narrative': row[6] or '',
                    'date': str(created_at)[:10] if created_at else '',
                    'source': 'pattern_engine',
                })
            logger.info(f"[TEMPORAL] Patterns: {len(results['patterns'])} chaînes causales")
    except Exception as e:
        logger.warning(f"[TEMPORAL] Pattern Engine bridge error: {e}")
        _fail('patterns', e)

    # ── 6c. Documents SOURCES/ ingérés (Phase I) ───────────────────
    results['source_documents'] = []
    results['causal_chains'] = []
    try:
        from ..core.database import ArchivisteDatabaseV4
        arch_db = ArchivisteDatabaseV4()

        # Documents ingérés (PDF, Hérodote, Persée...) : par leur texte, chaque
        # terme en mot entier. search_documents exigeait aussi le terme dans les
        # mots-clés du classificateur : un nom propre n'était jamais trouvé.
        source_docs = arch_db.search_documents_text(terms[:5], limit=limit)
        for doc in source_docs:
            results['source_documents'].append({
                'document_id': doc['document_id'],
                'source_file': doc['source_file'],
                'page': doc['page'],
                'section_title': doc['section_title'],
                'text': doc['text_content'],
                'text_length': doc['text_length'],
                'keywords': doc['keywords'],
                'mechanisms': doc['mechanisms'],
                'crisis_types': doc['crisis_types'],
                'asset_classes': doc['asset_classes'],
                'source': 'sources_pdf',
            })

        # Chaînes causales : cause, effet, mots-clés, avec les équivalents
        # français/anglais ; les plus de termes retrouvés d'abord
        for chain in arch_db.search_causal_chains_terms(terms[:5], limit=10):
            results['causal_chains'].append({
                'chain_id': chain['chain_id'],
                'cause': chain['cause'],
                'effect': chain['effect'],
                'mechanism': chain['mechanism'],
                'confidence': chain['confidence'],
                'reliability': chain['reliability'],
                'source_type': chain['source_type'],
                'historical_examples': chain['historical_examples'],
                'asset_classes': chain['asset_classes'],
                'validation_count': chain['validation_count'],
                'invalidation_count': chain['invalidation_count'],
                'terms_matched': chain.get('terms_matched', 0),
                'source': 'causal_chains_db',
            })

        logger.info(
            "[TEMPORAL] Source docs: %d, Causal chains: %d",
            len(results['source_documents']),
            len(results['causal_chains'])
        )
    except Exception as e:
        logger.warning(f"[TEMPORAL] Source docs/chains error: {e}")
        _fail('source_documents', e)

    # ── 7. Enrichissement sentiment RoBERTa ───────────────────────
    sentiment_stats = None
    roberta = getattr(service, 'roberta', None)
    if with_sentiment and roberta is not None and roberta.is_available:
        try:
            # Analyser les articles RSS qui n'ont pas encore de sentiment
            enriched = 0
            for art in results['rss']:
                if not art.get('sentiment_type'):
                    s = roberta.analyze_article(
                        art['title'], art.get('snippet', '')
                    )
                    art['sentiment_type'] = s['sentiment']
                    art['sentiment_score'] = s['score']
                    art['sentiment_confidence'] = s['confidence']
                    enriched += 1

            # Statistiques globales de sentiment
            all_sentiments = [
                a.get('sentiment_type', 'neutral')
                for a in results['rss']
            ]
            sentiment_stats = {
                'positive': all_sentiments.count('positive'),
                'negative': all_sentiments.count('negative'),
                'neutral': all_sentiments.count('neutral'),
                'enriched': enriched,
                'total': len(all_sentiments)
            }
            logger.info(f"[TEMPORAL] Sentiment: {enriched} articles enrichis")
        except Exception as e:
            logger.warning(f"[TEMPORAL] Sentiment error: {e}")
            _fail('sentiment', e)

    # Pays nommés dans chaque résultat : la carte les situe
    from ..core.search_utils import detect_countries
    for key, fields in (('rss', ('title', 'snippet')), ('social', ('content',)),
                        ('rag', ('title', 'text')), ('source_documents', ('section_title', 'text'))):
        for item in results.get(key, []):
            item['countries'] = detect_countries(' '.join(str(item.get(f) or '') for f in fields))

    # ── 8. Réponse unifiée + cache-write ─────────────────────────
    import time as _time
    total = sum(len(v) for v in results.values())
    failed_all = all(src in source_errors for src in attempted)
    response_data = {
        'success': not failed_all,
        'query': query,
        'days': days,
        'total_results': total,
        'results': results,
        'sentiment_stats': sentiment_stats,
        'sources_hit': {k: len(v) for k, v in results.items()},
        'rag_rejected': rag_rejected,
        'source_errors': source_errors,
        'partial': bool(source_errors),
        '_cached_at': _time.time()
    }
    if failed_all:
        response_data['error'] = 'toutes les sources interrogées ont échoué'
    # Toutes les recherches sont mémorisées (réutilisation, calibration)
    if remember:
        response_data['previous'] = _remember_search(
            'internal', query, days=days, results=results,
            sources={'rag_rejected': {'count': len(rag_rejected), 'items': rag_rejected[:20]}},
            duration_ms=int((time.time() - started) * 1000))

    # Écrire dans cache Tier-2 + Redis (TTL 6h)
    if total > 0 and use_cache and not failed_all:
        try:
            from Flask.utils.redis_cache import redis_set as _cache_set
            _cache_set(cache_key, response_data, 21600)
            logger.debug(f"[TEMPORAL] Cached {cache_key} ({total} results)")
        except Exception as e:
            logger.debug(f"[TEMPORAL] Cache write error: {e}")

    return response_data


def create_archiviste_routes(service):
    """
    Crée le blueprint avec toutes les routes API

    Args:
        service: Instance d'ArchivisteV4Service

    Returns:
        Blueprint configuré
    """
    bp = Blueprint('archiviste_v4_api', __name__)

    @bp.route('/')
    def index():
        """Page d'accueil Archiviste v4"""
        try:
            return render_template('archiviste_v4.html')
        except Exception as e:
            logger.error(f"Template archiviste_v4.html non trouvé: {e}")
            return jsonify({
                'status': 'Interface en développement',
                'message': 'Utilisez les API endpoints directement',
                'api_docs': '/archiviste-v4/api/docs'
            })

    @bp.route('/docs')
    def api_docs():
        """Documentation API"""
        return jsonify({
            'endpoints': {
                'POST /resilient-analysis': {
                    'description': 'Analyse résiliente d\'une période avec un thème',
                    'params': {
                        'period_key': 'Clé de période (ex: "1970-1980")',
                        'theme_id': 'ID du thème',
                        'theme_name': 'Nom du thème',
                        'keywords': 'Liste de mots-clés',
                        'max_results': 'Nombre max de résultats (défaut: 50)'
                    }
                },
                'GET /periods': {
                    'description': 'Liste des périodes disponibles'
                },
                'GET /enrichment-suggestions/<theme_id>/<period_key>': {
                    'description': 'Suggestions d\'enrichissement'
                },
                'GET /memory-stats': {
                    'description': 'Statistiques de mémoire'
                },
                'GET /sources/status': {
                    'description': 'Statut des sources d\'archives'
                },
                'GET /cache-stats': {
                    'description': 'Statistiques du cache intelligent'
                },
                'POST /cache/clear': {
                    'description': 'Vide complètement le cache'
                },
                'POST /cache/cleanup': {
                    'description': 'Nettoie les entrées expirées du cache'
                },
                'POST /compare': {
                    'description': 'Comparaison avancée de périodes/thèmes',
                    'params': {
                        'periods': 'Liste de périodes à comparer',
                        'themes': 'Liste de thèmes à comparer',
                        'keywords': 'Mots-clés communs',
                        'max_results': 'Nombre max de résultats par période'
                    }
                }
            }
        })

    @bp.route('/resilient-analysis', methods=['POST'])
    @login_quota('report')
    def resilient_analysis():
        """
        Endpoint principal: analyse résiliente d'une période historique
        """
        try:
            data = request.get_json()
            logger.info(f"[DOWNLOAD] Requête reçue: période={data.get('period_key')}, thème={data.get('theme_id')}")

            # Valider les paramètres requis
            required = ['period_key', 'theme_id', 'theme_name', 'keywords']
            missing = [p for p in required if p not in data]

            if missing:
                logger.warning(f"[WARN] Paramètres manquants: {missing}")
                return jsonify({
                    'success': False,
                    'error': f'Paramètres manquants: {", ".join(missing)}'
                }), 400

            # Extraire les paramètres
            period_key = data['period_key']
            theme_name = data['theme_name']
            keywords = data.get('keywords', [])
            max_results = data.get('max_results', 50)

            # Gérer theme_id qui peut être un entier ou une chaîne
            theme_id_raw = data.get('theme_id')

            if theme_id_raw is None:
                return jsonify({
                    'success': False,
                    'error': 'Paramètre theme_id manquant ou invalide'
                }), 400

            # Utilise THEME_ID_MAPPING (module-level) pour la conversion

            if isinstance(theme_id_raw, int):
                theme_id = theme_id_raw
            elif isinstance(theme_id_raw, str) and theme_id_raw.isdigit():
                theme_id = int(theme_id_raw)
            elif isinstance(theme_id_raw, str):
                theme_id = THEME_ID_MAPPING.get(theme_id_raw)
                if theme_id is None:
                    logger.warning(f"[WARN] Theme ID '{theme_id_raw}' non reconnu, utilisation de l'ID par défaut 1")
                    theme_id = 1
            else:
                logger.warning(f"[WARN] Format theme_id inattendu: {type(theme_id_raw)}, valeur: {theme_id_raw}")
                theme_id = 1

            force_fresh = data.get('force_fresh', False)

            logger.info(f"[TARGET] Début analyse: {theme_name} ({period_key}) force_fresh={force_fresh}")

            # CORRECTION : Appeler la méthode synchrone
            result = service.analyze_period_resilient(
                period_key=period_key,
                theme_id=theme_id,
                theme_name=theme_name,
                keywords=keywords,
                max_results=max_results,
                force_fresh=force_fresh
            )

            logger.info(f"[OK] Analyse terminée: succès={result.get('success', False)}")
            return jsonify(result)

        except Exception as e:
            logger.error(f"[ERROR] Erreur /api/resilient-analysis: {e}", exc_info=True)
            return jsonify({
                'success': False,
                'error': f"Erreur serveur: {str(e)}",
                'type': type(e).__name__
            }), 500

    @bp.route('/periods', methods=['GET'])
    def get_periods():
        """Retourne toutes les périodes disponibles"""
        try:
            result = service.get_available_periods()
            return jsonify(result)
        except Exception as e:
            logger.error(f"[ERROR] Erreur /api/periods: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/enrichment-suggestions/<theme_id>/<period_key>', methods=['GET'])
    def enrichment_suggestions(theme_id, period_key):
        """Suggestions d'enrichissement pour un thème/période"""
        try:
            # Conversion theme_id (string ou int) via mapping unifié
            if isinstance(theme_id, str) and theme_id.isdigit():
                theme_id_int = int(theme_id)
            elif isinstance(theme_id, str):
                theme_id_int = THEME_ID_MAPPING.get(theme_id, 1)
            else:
                theme_id_int = int(theme_id)

            # Nettoyer period_key (enlever suffixe :1)
            if ':' in period_key:
                period_key = period_key.split(':')[0]

            result = service.get_enrichment_suggestions(theme_id_int, period_key)
            return jsonify(result)
        except Exception as e:
            logger.error(f"[ERROR] Erreur /api/enrichment-suggestions: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/memory-stats', methods=['GET'])
    def memory_stats():
        """Statistiques de la mémoire résiliente + documents + chaînes causales"""
        try:
            result = service.get_memory_stats()

            # Enrichir avec stats Phase I (documents + chaînes)
            try:
                from ..core.database import ArchivisteDatabaseV4
                arch_db = ArchivisteDatabaseV4()
                doc_stats = arch_db.get_document_stats()
                if isinstance(result, dict):
                    result['intelligence_engine'] = doc_stats
                elif isinstance(result, tuple) and isinstance(result[0], dict):
                    result[0]['intelligence_engine'] = doc_stats
            except Exception as e:
                logger.debug(f"[MEMORY-STATS] Doc stats error: {e}")

            return jsonify(result)
        except Exception as e:
            logger.error(f"[ERROR] Erreur /api/memory-stats: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/cache-stats', methods=['GET'])
    def cache_stats():
        """Statistiques du cache intelligent"""
        try:
            result = service.get_cache_stats()
            return jsonify(result)
        except Exception as e:
            logger.error(f"[ERROR] Erreur /api/cache-stats: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/cache/clear', methods=['POST'])
    @superadmin_required
    def clear_cache():
        """Vide complètement le cache"""
        try:
            result = service.clear_cache()
            return jsonify(result)
        except Exception as e:
            logger.error(f"[ERROR] Erreur /api/cache/clear: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/cache/cleanup', methods=['POST'])
    @superadmin_required
    def cleanup_cache():
        """Nettoie les entrées expirées du cache"""
        try:
            result = service.cleanup_cache()
            return jsonify(result)
        except Exception as e:
            logger.error(f"[ERROR] Erreur /api/cache/cleanup: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/sources/status', methods=['GET'])
    def sources_status():
        """Statut de toutes les sources d'archives"""
        try:
            result = service.get_sources_status()
            return jsonify(result)
        except Exception as e:
            logger.error(f"[ERROR] Erreur /api/sources/status: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/themes', methods=['GET'])
    def get_themes():
        """Retourne tous les thèmes disponibles depuis la base de données"""
        try:
            # Récupérer le db_manager depuis le service
            if not hasattr(service, 'db_manager'):
                return jsonify({
                    'success': False,
                    'error': 'Database manager non disponible'
                }), 500

            conn = service.db_manager.get_connection()
            cursor = conn.cursor()

            cursor.execute("""
                SELECT id, name, keywords, description, color
                FROM themes
                WHERE active = 1 OR active IS NULL
                ORDER BY name
            """)

            themes = []
            for row in cursor.fetchall():
                import json
                keywords = []
                if row[2]:
                    try:
                        keywords = json.loads(row[2])
                    except:
                        keywords = [k.strip() for k in str(row[2]).split(',') if k.strip()]

                themes.append({
                    'id': row[0],
                    'name': row[1],
                    'keywords': keywords,
                    'description': row[3] or '',
                    'color': row[4] or '#6366f1'
                })

            conn.close()

            logger.info(f"[OK] {len(themes)} thèmes retournés")

            return jsonify({
                'success': True,
                'themes': themes
            })

        except Exception as e:
            logger.error(f"[ERROR] Erreur /api/themes: {e}", exc_info=True)
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/compare', methods=['POST'])
    def compare():
        """
        Comparaison avancée de périodes/thèmes
        """
        try:
            data = request.get_json()
            logger.info(f"[COMPARE] Requête de comparaison reçue")

            # Valider les paramètres requis
            required = ['periods', 'themes', 'keywords']
            missing = [p for p in required if p not in data]

            if missing:
                logger.warning(f"[WARN] Paramètres manquants: {missing}")
                return jsonify({
                    'success': False,
                    'error': f'Paramètres manquants: {", ".join(missing)}'
                }), 400

            periods = data['periods']
            themes = data['themes']
            keywords = data.get('keywords', [])
            max_results = data.get('max_results', 50)

            # Valider les périodes
            valid_periods = [p for p in periods if p in HISTORICAL_PERIODS]
            if not valid_periods:
                return jsonify({
                    'success': False,
                    'error': 'Aucune période valide fournie'
                }), 400

            # Valider les thèmes
            valid_themes = []
            for theme in themes:
                if isinstance(theme, int) or (isinstance(theme, str) and theme.isdigit()):
                    valid_themes.append(int(theme))
                elif isinstance(theme, str):
                    # Utilise le mapping unifié THEME_ID_MAPPING
                    if theme in THEME_ID_MAPPING:
                        valid_themes.append(THEME_ID_MAPPING[theme])
                    else:
                        logger.warning(f"[WARN] Theme ID '{theme}' non reconnu")
                else:
                    logger.warning(f"[WARN] Format de theme non supporté: {type(theme)}")

            if not valid_themes:
                return jsonify({
                    'success': False,
                    'error': 'Aucun thème valide fourni'
                }), 400

            # Recherche locale en base (articles archives + documents PDF)
            # PAS de scraping web en temps reel — compare utilise les donnees deja indexees
            from ..core.database import ArchivisteDatabaseV4
            arch_db = ArchivisteDatabaseV4()

            comparisons = []
            for period in valid_periods:
                period_info = HISTORICAL_PERIODS[period]

                # 1. Articles archives pour cette periode
                articles = arch_db.get_articles_by_period(
                    period_key=period,
                    theme_id=valid_themes[0] if valid_themes else None,
                    limit=max_results
                )

                # Filtrer par keywords si fournis
                if keywords and articles:
                    kw_lower = [k.lower() for k in keywords]
                    scored = []
                    for art in articles:
                        text = f"{art.get('title', '')} {art.get('description', '')}".lower()
                        kw_found = [k for k in kw_lower if k in text]
                        art['keyword_matches'] = len(kw_found)
                        scored.append(art)
                    # Trier par pertinence keywords puis score
                    scored.sort(key=lambda a: (a['keyword_matches'], a.get('relevance_score', 0)), reverse=True)
                    articles = scored[:max_results]

                # 2. Documents PDF pertinents pour cette periode
                docs = arch_db.search_documents(
                    keywords=keywords[:5] if keywords else None,
                    limit=10,
                )

                comparisons.append({
                    'success': True,
                    'period': {
                        'key': period,
                        'name': period_info['name'],
                        'start': period_info['start'],
                        'end': period_info['end'],
                    },
                    'theme': valid_themes[0] if valid_themes else None,
                    'articles': articles,
                    'articles_count': len(articles),
                    'source_documents': docs,
                    'source_documents_count': len(docs),
                })

            # Chaines causales pertinentes (globales, pas par periode)
            causal_chains = []
            if keywords:
                for kw in keywords[:3]:
                    chains = arch_db.search_causal_chains(
                        cause_keyword=kw, limit=5,
                    )
                    for chain in chains:
                        if not any(c['chain_id'] == chain['chain_id']
                                   for c in causal_chains):
                            causal_chains.append(chain)

            return jsonify({
                'success': True,
                'comparisons': comparisons,
                'total_comparisons': len(comparisons),
                'causal_chains': causal_chains,
            })

        except Exception as e:
            logger.error(f"[ERROR] Erreur /api/compare: {e}", exc_info=True)
            return jsonify({
                'success': False,
                'error': f"Erreur serveur: {str(e)}",
                'type': type(e).__name__
            }), 500

    @bp.route('/health', methods=['GET'])
    def health():
        """Health check incluant le moteur d'intelligence"""
        health_data = {
            'status': 'ok',
            # Le module et son blueprint s'appellent archiviste_v4 ; la version est celle que déclare le paquet
            # (`archiviste_v4.__version__`). Elle se disait « archiviste_v5 », version 5.1.0 (audit de l'Archiviste, A5).
            'service': 'archiviste_v4',
            'version': _package_version(),
        }
        try:
            from ..core.database import ArchivisteDatabaseV4
            arch_db = ArchivisteDatabaseV4()
            stats = arch_db.get_document_stats()
            n_docs = stats.get('total_documents', 0)
            n_chains = stats.get('total_causal_chains', 0)
            health_data['intelligence_engine'] = {
                'documents_ingested': n_docs,
                'sections_indexed': stats.get('total_sections', 0),
                'causal_chains': n_chains,
                'avg_chain_confidence': stats.get('avg_chain_confidence', 0),
                'status': 'active' if n_chains > 0 and n_docs > 0 else 'empty',
            }
            # S4.4 : status global degraded si base documentaire vide
            if n_docs == 0 or n_chains == 0:
                health_data['status'] = 'degraded'
        except Exception:
            health_data['intelligence_engine'] = {'status': 'unavailable'}
            health_data['status'] = 'degraded'
        return jsonify(health_data)

    @bp.route('/metrics', methods=['GET'])
    def get_archiviste_metrics_json():
        """Retourne les métriques Archiviste-v4 au format JSON"""
        try:
            metrics = get_archiviste_metrics()
            metrics_data = metrics.get_json_metrics()

            return jsonify({
                'success': True,
                'metrics': metrics_data,
                'prometheus_available': PROMETHEUS_AVAILABLE,
                'timestamp': datetime.now().isoformat()
            })
        except Exception as e:
            logger.error(f"[ARCHIVISTE-V4-METRICS] Erreur métriques JSON: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/metrics/prometheus', methods=['GET'])
    def get_prometheus_metrics():
        """Retourne les métriques au format Prometheus text"""
        if not PROMETHEUS_AVAILABLE:
            return jsonify({
                'success': False,
                'error': 'Prometheus client non installé'
            }), 503

        try:
            metrics = get_archiviste_metrics()
            prometheus_text = metrics.get_prometheus_text()

            return prometheus_text, 200, {
                'Content-Type': 'text/plain; charset=utf-8',
                'X-Prometheus-Version': '2.0.0'
            }
        except Exception as e:
            logger.error(f"[ARCHIVISTE-V4-METRICS] Erreur métriques Prometheus: {e}")
            return f"# Error: {e}\n", 500, {'Content-Type': 'text/plain'}

    @bp.route('/metrics/health', methods=['GET'])
    def get_archiviste_health():
        """Retourne le statut de santé des sources Archiviste-v4"""
        try:
            metrics = get_archiviste_metrics()
            health_status = metrics.get_health_status()

            return jsonify({
                'success': True,
                'health': health_status,
                'timestamp': datetime.now().isoformat()
            })
        except Exception as e:
            logger.error(f"[ARCHIVISTE-V4-HEALTH] Erreur santé: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/metrics/sources', methods=['GET'])
    def get_source_metrics():
        """Retourne les métriques détaillées par source"""
        try:
            metrics = get_archiviste_metrics()
            metrics_data = metrics.get_json_metrics()

            return jsonify({
                'success': True,
                'sources': metrics_data.get('sources', {}),
                'total_sources': len(metrics_data.get('sources', {})),
                'active_sources': len([s for s in metrics_data.get('sources', {}).values() if s.get('total_requests', 0) > 0]),
                'timestamp': datetime.now().isoformat()
            })
        except Exception as e:
            logger.error(f"[ARCHIVISTE-V4-SOURCES] Erreur métriques sources: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @bp.route('/metrics/reset', methods=['POST'])
    @superadmin_required
    def reset_archiviste_metrics():
        """Réinitialise les compteurs de métriques"""
        try:
            metrics = get_archiviste_metrics()
            metrics.reset()

            logger.info("[ARCHIVISTE-V4-METRICS] Compteurs réinitialisés")

            return jsonify({
                'success': True,
                'message': 'Compteurs Archiviste-v4 réinitialisés',
                'timestamp': datetime.now().isoformat()
            })
        except Exception as e:
            logger.error(f"[ARCHIVISTE-V4-METRICS] Erreur réinitialisation: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    # ── Phase 1C — Endpoint cross-module temporal-query ─────────────────────

    @bp.route('/temporal-query', methods=['POST'])
    def temporal_query():
        """
        Requête temporelle cross-module.
        Agrège articles RSS (PostgreSQL), posts sociaux, et RAG FAISS
        pour un sujet donné sur une plage de dates.

        Body JSON:
            query (str): sujet de recherche (ex: "lithium supply chain")
            days (int): fenêtre temporelle en jours (défaut 30, max 365)
            domains (list): domaines RAG à interroger (défaut ['rss','economic','conflict'])
            limit (int): nombre max de résultats par source (défaut 20, max 100)
            with_sentiment (bool): enrichir avec RoBERTa (défaut true)
        """
        try:
            data = request.get_json() or {}
            query = (data.get('query') or '').strip()
            if not query:
                return jsonify({'success': False, 'error': 'Paramètre "query" requis'}), 400

            days = min(int(data.get('days', 30)), 365)
            limit = min(int(data.get('limit', 20)), 100)
            domains = data.get('domains', ['rss', 'economic', 'conflict', 'archive'])
            with_sentiment = data.get('with_sentiment', True)

            payload = run_temporal_query(service, query, days=days, limit=limit, domains=domains,
                                         with_sentiment=with_sentiment)
            return jsonify(payload), (200 if payload.get('success') else 502)

        except Exception as e:
            logger.error(f"[TEMPORAL] Error: {e}", exc_info=True)
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    # ═══════════════════════════════════════════════════════════════════════
    # ARCHIVES EXTERNES — diffusées source par source
    # ═══════════════════════════════════════════════════════════════════════

    @bp.route('/archive-search', methods=['POST'])
    @login_quota('query')
    def archive_search():
        """
        Archives externes (11 sources) pour une requête et une période (cycles de
        Turchin, dynasties chinoises ; vide : toutes époques). Réponse NDJSON, une
        ligne par événement :
          start  : sources interrogées et écartées, résultats déjà mémorisés ;
          source : réponse d'une source (statut, délai, résultats), à mesure ;
          done   : sélection finale classée, mémorisée dans l'historique ;
          error  : échec de l'analyse.
        """
        import queue
        import threading
        import asyncio as _asyncio
        from flask import Response
        from ..periods import resolve_period
        from ..core.search_utils import article_view

        data = request.get_json(silent=True) or {}
        query = (data.get('query') or '').strip()
        if not query:
            return jsonify({'success': False, 'error': 'Paramètre "query" requis'}), 400
        period_key = data.get('period_key') or ''
        period = resolve_period(period_key)
        if period is None:
            return jsonify({'success': False, 'error': f'Période inconnue : {period_key}'}), 400
        theme_raw = data.get('theme_id')
        theme_id = (int(theme_raw) if str(theme_raw or '').isdigit()
                    else THEME_ID_MAPPING.get(str(theme_raw or ''), 0))
        keywords = [query] + [k for k in (data.get('keywords') or []) if k and k != query][:8]
        max_results = max(5, min(int(data.get('max_results') or 30), 80))

        archivist = service.archivist
        planned, skipped = archivist.plan_sources(period['start'], period['end'])
        try:
            from ..core.database import ArchivisteDatabaseV4
            previous = ArchivisteDatabaseV4().previous_searches(
                query, kind='archives', period_key=period_key, limit=1)
        except Exception:
            previous = []
        start_event = {
            'type': 'start',
            'period': {'key': period_key, 'name': period['name'],
                       'start': period['start'], 'end': period['end']},
            'sources': [{'source': name, 'range': list(rng)} for name, _c, rng in planned],
            'skipped': skipped,
            # Recherche déjà faite : ses résultats s'affichent aussitôt, la recherche
            # en direct les complète
            'memory': ({'created_at': previous[0]['created_at'], 'results': previous[0]['results']}
                       if previous else None),
        }

        events = queue.Queue()
        started = time.time()

        def on_source(name, articles, info):
            events.put({'type': 'source', 'source': name, **info,
                        'articles': [article_view(a) for a in articles[:max_results]]})

        def worker():
            try:
                result = _asyncio.run(service.analyze_period_resilient_async(
                    period_key=period_key, theme_id=theme_id, theme_name='',
                    keywords=keywords, max_results=max_results, force_fresh=True,
                    on_source=on_source))
                if not result or not result.get('success'):
                    events.put({'type': 'error',
                                'error': (result or {}).get('error') or 'Analyse impossible'})
                    return
                selection = [article_view(a) for a in result.get('strategic_selection') or []]
                sources = result.get('sources_status') or {}
                search_id = None
                try:
                    from ..core.database import ArchivisteDatabaseV4
                    search_id = ArchivisteDatabaseV4().record_search(
                        'archives', query, period_key=period_key, start_year=period['start'],
                        end_year=period['end'], sources=sources,
                        results=compact_results({'archives': selection}),
                        duration_ms=int((time.time() - started) * 1000))
                except Exception as e:
                    logger.warning(f"[ARCHIVES] Mémorisation impossible : {e}")
                events.put({
                    'type': 'done',
                    'selection': selection,
                    'rag_enrichment': result.get('rag_enrichment') or [],
                    'sources_status': sources,
                    'metadata': result.get('resilience_metadata') or {},
                    'confidence': result.get('confidence_score'),
                    'search_id': search_id,
                    'elapsed': round(time.time() - started, 1),
                })
            except Exception as e:
                logger.error(f"[ARCHIVES] Erreur : {e}", exc_info=True)
                events.put({'type': 'error', 'error': str(e)})
            finally:
                events.put(None)

        def generate():
            yield _json.dumps(start_event, ensure_ascii=False, default=str) + '\n'
            threading.Thread(target=worker, daemon=True, name='archiviste-archives').start()
            while True:
                try:
                    event = events.get(timeout=180)
                except queue.Empty:
                    yield _json.dumps({'type': 'error', 'error': 'Délai dépassé (180 s)'}) + '\n'
                    return
                if event is None:
                    return
                yield _json.dumps(event, ensure_ascii=False, default=str) + '\n'

        return Response(generate(), mimetype='application/x-ndjson',
                        headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})

    @bp.route('/omega-context', methods=['GET'])
    def omega_context():
        """Nœuds du graphe OMEGA (dernière reconstruction) liés à une requête (?q=...) :
        libellé ou description contenant un terme ou son équivalent français/anglais.
        Les plus connectés d'abord, avec quelques voisins."""
        from ..core.database import term_variants, word_pattern
        query = (request.args.get('q') or '').strip()
        if not query:
            return jsonify({'success': False, 'error': 'Paramètre "q" requis'}), 400
        try:
            from Flask.utils.redis_cache import redis_get
            graph = redis_get('omega:network_graph') or {}
        except Exception:
            graph = {}
        nodes = {n.get('id'): n for n in (graph.get('nodes') or []) if isinstance(n, dict)}
        if not nodes:
            return jsonify({'success': True, 'available': False, 'nodes': []})
        terms = [w for w in query.split() if len(w) >= 3 and fold_text(w) not in STOPWORDS] or [query]
        groups = [[word_pattern(v) for v in term_variants(t)] for t in terms]
        neighbours = {}
        for link in graph.get('links') or []:
            src, tgt = link.get('source'), link.get('target')
            src = src.get('id') if isinstance(src, dict) else src
            tgt = tgt.get('id') if isinstance(tgt, dict) else tgt
            neighbours.setdefault(src, set()).add(tgt)
            neighbours.setdefault(tgt, set()).add(src)
        matched = []
        for nid, node in nodes.items():
            text = f"{node.get('label', '')} {node.get('blurb', '')}"
            hits = sum(1 for group in groups if any(p.search(text) for p in group))
            if hits:
                near = sorted(neighbours.get(nid, ()), key=lambda x: len(neighbours.get(x, ())), reverse=True)
                matched.append({
                    'id': nid, 'label': node.get('label', nid), 'type': node.get('type', ''),
                    'delta': node.get('delta'), 'degree': len(neighbours.get(nid, ())),
                    'terms_matched': hits,
                    'neighbours': [nodes[x].get('label', x) for x in near[:4] if x in nodes],
                })
        matched.sort(key=lambda m: (m['terms_matched'], m['degree']), reverse=True)
        meta = graph.get('meta') or {}
        return jsonify({'success': True, 'available': True, 'nodes': matched[:12],
                        'total_matched': len(matched), 'graph_nodes': len(nodes),
                        'generated_at': meta.get('generated_at'), 'page': '/omega/network'})

    @bp.route('/search-history', methods=['GET'])
    def search_history():
        """Recherches antérieures d'une requête (?q=...), les plus récentes d'abord."""
        query = (request.args.get('q') or '').strip()
        if not query:
            return jsonify({'success': False, 'error': 'Paramètre "q" requis'}), 400
        from ..core.database import ArchivisteDatabaseV4
        searches = ArchivisteDatabaseV4().previous_searches(
            query, kind=request.args.get('kind') or None, limit=20)
        return jsonify({'success': True, 'query': query, 'searches': searches})

    # ═══════════════════════════════════════════════════════════════════════
    # PHASE I — MOTEUR D'INTELLIGENCE : Documents + Chaînes causales
    # Points d'entrée pour OMEGA, Trade-Bot et recherche manuelle
    # ═══════════════════════════════════════════════════════════════════════

    @bp.route('/search-documents', methods=['POST'])
    @public_rate_limit('archiviste_search', 120, 60)
    def search_documents():
        """
        Recherche documentaire dans les PDFs SOURCES/ ingérés.
        Utilisé par Trade-Bot (via outils) et OMEGA (corrélation).

        Body JSON:
            query (str): recherche plein texte
            keywords (list): mots-clés spécifiques
            asset_class (str): classe d'actif (equity, bond, commodity, forex, crypto)
            crisis_type (str): type de crise (financial, sovereign_debt, currency, commodity, geopolitical, systemic)
            mechanism (str): mécanisme Boyer (A, B, C, D, E)
            limit (int): max résultats (défaut 20)
        """
        try:
            data = request.get_json() or {}

            from ..core.database import ArchivisteDatabaseV4
            db = ArchivisteDatabaseV4()

            docs = db.search_documents(
                query=data.get('query'),
                keywords=data.get('keywords'),
                asset_class=data.get('asset_class'),
                crisis_type=data.get('crisis_type'),
                mechanism=data.get('mechanism'),
                limit=data.get('limit', 20),
            )

            # Chercher aussi les chaînes causales pertinentes
            chains = []
            search_term = data.get('query') or ''
            if data.get('keywords'):
                search_term = ' '.join(data['keywords'])

            if search_term:
                chains = db.search_causal_chains(
                    cause_keyword=search_term,
                    mechanism=data.get('mechanism'),
                    asset_class=data.get('asset_class'),
                    limit=10,
                )

            return jsonify({
                'success': True,
                'documents': docs,
                'causal_chains': chains,
                'total_documents': len(docs),
                'total_chains': len(chains),
            })

        except Exception as e:
            logger.error("[ARCHIVISTE] search-documents error: %s", e, exc_info=True)
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/causal-chains', methods=['GET'])
    def list_causal_chains():
        """
        Liste toutes les chaînes causales, avec filtres optionnels.
        Paramètres query string: chain_id, cause, effect, mechanism, asset_class, min_confidence
        """
        try:
            from ..core.database import ArchivisteDatabaseV4
            db = ArchivisteDatabaseV4()

            mechanism = request.args.get('mechanism')
            asset_class = request.args.get('asset_class')
            cause = request.args.get('cause')
            effect = request.args.get('effect')
            chain_id = request.args.get('chain_id')
            min_conf = float(request.args.get('min_confidence', 0.0))
            # Le graphe OMEGA (reconstruit toutes les 15 min) peut montrer une analogie
            # expiree depuis : son detail reste consultable
            include_expired = request.args.get('include_expired') in ('1', 'true')

            chains = db.search_causal_chains(
                cause_keyword=cause,
                effect_keyword=effect,
                mechanism=mechanism,
                asset_class=asset_class,
                min_confidence=min_conf,
                limit=50,
                chain_id=chain_id,
                include_expired=include_expired,
            )

            return jsonify({
                'success': True,
                'chains': chains,
                'total': len(chains),
            })

        except Exception as e:
            logger.error("[ARCHIVISTE] causal-chains error: %s", e, exc_info=True)
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/causal-chains/validate', methods=['POST'])
    @public_rate_limit('causal_validate', 30, 3600)
    def validate_chain():
        """
        Feedback loop : valide ou invalide une chaîne causale.
        Body JSON: { chain_id: str, validated: bool }
        Appelé par OMEGA quand un pattern s'est vérifié ou non.
        """
        try:
            data = request.get_json(silent=True) or {}
            chain_id = data.get('chain_id')
            validated = data.get('validated')
            # bool('false') vaudrait True : seules des valeurs explicites sont admises
            validated = {'true': True, 'false': False}.get(str(validated).lower()) \
                if not isinstance(validated, bool) else validated

            if not chain_id or validated is None:
                return jsonify({
                    'success': False,
                    'error': 'chain_id et validated (true/false) requis'
                }), 400

            from ..core.database import ArchivisteDatabaseV4
            db = ArchivisteDatabaseV4()

            if db.get_causal_chain(chain_id) is None:
                return jsonify({
                    'success': False,
                    'chain_id': chain_id,
                    'error': "Chaîne inconnue de l'Archiviste (le graphe sera à jour à sa prochaine reconstruction)",
                }), 404

            ok = db.validate_causal_chain(chain_id, validated)
            if not ok:
                return jsonify({
                    'success': False,
                    'chain_id': chain_id,
                    'error': "Enregistrement impossible (base de l'Archiviste occupée) : réessayez",
                }), 503
            chain = db.get_causal_chain(chain_id) or {}

            return jsonify({
                'success': True,
                'chain_id': chain_id,
                'action': 'validated' if validated else 'invalidated',
                'chain': {k: chain.get(k) for k in ('validation_count', 'invalidation_count',
                                                     'confidence', 'reliability', 'last_validated')},
            })

        except Exception as e:
            logger.error("[ARCHIVISTE] validate chain error: %s", e, exc_info=True)
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/ingest-sources', methods=['POST'])
    @superadmin_required
    def ingest_sources():
        """
        Ingère les PDFs du répertoire SOURCES/ dans la base documentaire.
        Opération lourde — à lancer une seule fois ou après ajout de documents.
        """
        try:
            from ..core.document_ingester import ingest_sources_directory
            from ..core.database import ArchivisteDatabaseV4

            db = ArchivisteDatabaseV4()

            # Trouver le répertoire SOURCES/
            import os
            sources_dir = data_dir = None
            for candidate in [
                os.path.join(os.getcwd(), 'SOURCES'),
                '/var/www/geopol/SOURCES',
                os.path.join(os.path.dirname(os.path.dirname(
                    os.path.dirname(os.path.dirname(__file__)))), 'SOURCES'),
            ]:
                if os.path.isdir(candidate):
                    sources_dir = candidate
                    break

            if not sources_dir:
                return jsonify({
                    'success': False,
                    'error': 'Répertoire SOURCES/ introuvable'
                }), 404

            subdir = (request.get_json(silent=True) or {}).get('subdir') or None
            report = ingest_sources_directory(db, sources_dir, subdir=subdir)
            if report.get('error'):
                return jsonify({'success': False, 'error': report['error'], 'report': report}), 400

            return jsonify({
                'success': True,
                'report': report,
            })

        except Exception as e:
            logger.error("[ARCHIVISTE] ingest-sources error: %s", e, exc_info=True)
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/seed-chains', methods=['POST'])
    def seed_chains():
        """
        Insère les chaînes causales fondamentales (Boyer + crises historiques).
        Idempotent : peut être relancé sans doublon (INSERT OR REPLACE).
        """
        try:
            from ..core.causal_chains_seeder import seed_all_chains
            from ..core.database import ArchivisteDatabaseV4

            db = ArchivisteDatabaseV4()
            counts = seed_all_chains(db)

            return jsonify({
                'success': True,
                'seeded': counts,
                'total': sum(counts.values()),
            })

        except Exception as e:
            logger.error("[ARCHIVISTE] seed-chains error: %s", e, exc_info=True)
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/document-stats', methods=['GET'])
    def document_stats():
        """Statistiques sur les documents ingérés et chaînes causales."""
        try:
            from ..core.database import ArchivisteDatabaseV4
            db = ArchivisteDatabaseV4()

            stats = db.get_document_stats()
            memory_stats = db.get_memory_stats()

            return jsonify({
                'success': True,
                'documents': stats,
                'memory': memory_stats,
            })

        except Exception as e:
            logger.error("[ARCHIVISTE] document-stats error: %s", e, exc_info=True)
            return jsonify({'success': False, 'error': str(e)}), 500

    logger.info("[OK] Routes Archiviste v4 créées (+ temporal-query + Phase I moteur intelligence)")

    return bp