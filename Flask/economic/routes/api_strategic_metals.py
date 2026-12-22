"""
Routes API pour la matrice des metaux strategiques
Expose les donnees d'utilisation, production et criticite
+ Dependency chains (Sankey 3-level) et vulnerability scoring
"""
import json
import logging
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from flask import Blueprint, jsonify, request

logger = logging.getLogger(__name__)

bp = Blueprint('api_strategic_metals', __name__)

# Chemin vers le fichier de données (legacy matrix)
DATA_FILE = Path(__file__).parent.parent / 'data' / 'strategic_metals_matrix.json'


def load_strategic_metals_data():
    """Charge les données de la matrice stratégique"""
    try:
        with open(DATA_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        logger.error(f"[STRATEGIC_METALS] Erreur chargement données: {e}")
        return None


def _load_dependency_chains():
    """Lazy-load dependency_chains pour eviter import circulaire"""
    try:
        from Flask.fluxStrategiques.materials.dependency_chains import (
            DEPENDENCY_CHAINS, get_all_materials, get_material,
            get_by_bottleneck_type, get_byproducts, get_all_sectors,
            get_materials_by_sector, compute_vulnerability_score,
            BOTTLENECK_A, BOTTLENECK_B, BOTTLENECK_C, BOTTLENECK_D,
        )
        return {
            'chains': DEPENDENCY_CHAINS,
            'get_all_materials': get_all_materials,
            'get_material': get_material,
            'get_by_bottleneck_type': get_by_bottleneck_type,
            'get_byproducts': get_byproducts,
            'get_all_sectors': get_all_sectors,
            'get_materials_by_sector': get_materials_by_sector,
            'compute_vulnerability_score': compute_vulnerability_score,
            'BOTTLENECK_A': BOTTLENECK_A,
            'BOTTLENECK_B': BOTTLENECK_B,
            'BOTTLENECK_C': BOTTLENECK_C,
            'BOTTLENECK_D': BOTTLENECK_D,
        }
    except Exception as e:
        logger.error(f"[STRATEGIC_METALS] Erreur chargement dependency_chains: {e}")
        return None


# ==================== DEPENDENCY CHAINS ROUTES ====================

def _try_redis_cache(redis_key):
    """Try to get data from Redis cache (strategic:deps:*)"""
    try:
        from Flask.utils.redis_cache import redis_get
        cached = redis_get(redis_key)
        if cached:
            import json
            return json.loads(cached)
    except Exception:
        pass
    return None


@bp.route('/api/economic/strategic-metals/dependency-chains', methods=['GET'])
def get_dependency_chains():
    """
    Retourne toutes les chaines de dependance (21 materiaux)
    Format Sankey 3-level: Material -> Application -> Sector
    """
    try:
        dc = _load_dependency_chains()
        if not dc:
            return jsonify({'success': False, 'error': 'Dependency chains non disponibles'}), 500

        chains = dc['chains']
        result = []
        for code, mat in chains.items():
            vuln_score = dc['compute_vulnerability_score'](mat)
            result.append({
                'code': code,
                'symbol': mat['symbol'],
                'bottleneck_type': mat['bottleneck_type'],
                'is_byproduct': mat['is_byproduct'],
                'parent_metal': mat['parent_metal'],
                'recycling_rate': mat['recycling_rate'],
                'supply_elasticity': mat['supply_elasticity'],
                'criticality_score': mat['criticality_score'],
                'vulnerability_score': vuln_score,
                'mining_hhi': mat['mining']['hhi'],
                'refining_hhi': mat['refining']['hhi'],
                'refining_bottleneck': mat['refining'].get('bottleneck_detail', ''),
                'chains': mat['chains'],
                'tensions_count': len(mat.get('tensions', [])),
            })

        result.sort(key=lambda x: x['vulnerability_score'], reverse=True)
        return jsonify({'success': True, 'materials': result, 'count': len(result)})
    except Exception as e:
        logger.error(f"[STRATEGIC_METALS] dependency-chains error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


@bp.route('/api/economic/strategic-metals/dependency-chains/<material_code>', methods=['GET'])
def get_dependency_chain_detail(material_code):
    """Detail complet d'un materiau avec chaines, mining, refining, tensions"""
    try:
        dc = _load_dependency_chains()
        if not dc:
            return jsonify({'success': False, 'error': 'Dependency chains non disponibles'}), 500

        mat = dc['get_material'](material_code)
        if not mat:
            return jsonify({'success': False, 'error': f'{material_code} non trouve'}), 404

        return jsonify({
            'success': True,
            'code': material_code.upper(),
            'data': mat,
            'vulnerability_score': dc['compute_vulnerability_score'](mat),
        })
    except Exception as e:
        logger.error(f"[STRATEGIC_METALS] chain detail error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


@bp.route('/api/economic/strategic-metals/sankey', methods=['GET'])
def get_sankey_data():
    """
    Donnees formatees pour D3 Sankey 3-level:
    nodes: [{name, type, ...}]
    links: [{source, target, value, criticality}]
    """
    try:
        # Cache-first
        cached = _try_redis_cache('strategic:deps:sankey')
        if cached:
            cached['success'] = True
            return jsonify(cached)

        dc = _load_dependency_chains()
        if not dc:
            return jsonify({'success': False, 'error': 'Dependency chains non disponibles'}), 500

        nodes = []
        links = []
        node_index = {}

        def get_or_add_node(name, node_type, **extra):
            if name not in node_index:
                node_index[name] = len(nodes)
                node = {'name': name, 'type': node_type}
                node.update(extra)
                nodes.append(node)
            return node_index[name]

        chains = dc['chains']
        for code, mat in chains.items():
            vuln = dc['compute_vulnerability_score'](mat)
            mat_idx = get_or_add_node(
                code, 'material',
                symbol=mat['symbol'],
                bottleneck_type=mat['bottleneck_type'],
                vulnerability_score=vuln,
            )

            for chain in mat['chains']:
                app_name = chain['application']
                app_idx = get_or_add_node(app_name, 'application')

                links.append({
                    'source': mat_idx,
                    'target': app_idx,
                    'value': chain['pct_usage'],
                    'criticality': chain['criticality'],
                })

                for sector in chain['sectors']:
                    sec_idx = get_or_add_node(sector, 'sector')
                    links.append({
                        'source': app_idx,
                        'target': sec_idx,
                        'value': max(1, chain['pct_usage'] // len(chain['sectors'])),
                        'criticality': chain['criticality'],
                    })

        return jsonify({
            'success': True,
            'nodes': nodes,
            'links': links,
            'materials_count': len(chains),
        })
    except Exception as e:
        logger.error(f"[STRATEGIC_METALS] sankey error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


@bp.route('/api/economic/strategic-metals/bottlenecks', methods=['GET'])
def get_bottlenecks():
    """Materiaux groupes par type de goulot (A/B/C/D)"""
    try:
        cached = _try_redis_cache('strategic:deps:bottlenecks')
        if cached:
            return jsonify({'success': True, 'bottlenecks': cached})
        dc = _load_dependency_chains()
        if not dc:
            return jsonify({'success': False, 'error': 'Dependency chains non disponibles'}), 500

        result = {}
        for btype, label in [
            (dc['BOTTLENECK_A'], 'A - Monopole raffinage'),
            (dc['BOTTLENECK_B'], 'B - Dependance miniere'),
            (dc['BOTTLENECK_C'], 'C - Sous-produit (offre inelastique)'),
            (dc['BOTTLENECK_D'], 'D - Marche profond (resilient)'),
        ]:
            mats = dc['get_by_bottleneck_type'](btype)
            result[btype] = {
                'label': label,
                'materials': [
                    {
                        'code': k,
                        'symbol': v['symbol'],
                        'criticality_score': v['criticality_score'],
                        'refining_hhi': v['refining']['hhi'],
                        'vulnerability_score': dc['compute_vulnerability_score'](v),
                    }
                    for k, v in sorted(mats.items(), key=lambda x: x[1]['criticality_score'], reverse=True)
                ],
                'count': len(mats),
            }

        return jsonify({'success': True, 'bottlenecks': result})
    except Exception as e:
        logger.error(f"[STRATEGIC_METALS] bottlenecks error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


@bp.route('/api/economic/strategic-metals/byproducts', methods=['GET'])
def get_byproducts_route():
    """Sous-produits avec metal parent — offre inelastique"""
    try:
        dc = _load_dependency_chains()
        if not dc:
            return jsonify({'success': False, 'error': 'Dependency chains non disponibles'}), 500

        byp = dc['get_byproducts']()
        result = [
            {
                'code': k,
                'symbol': v['symbol'],
                'parent_metal': v['parent_metal'],
                'recycling_rate': v['recycling_rate'],
                'criticality_score': v['criticality_score'],
                'refining_hhi': v['refining']['hhi'],
                'bottleneck_detail': v['refining'].get('bottleneck_detail', ''),
            }
            for k, v in byp.items()
        ]
        return jsonify({'success': True, 'byproducts': result, 'count': len(result)})
    except Exception as e:
        logger.error(f"[STRATEGIC_METALS] byproducts error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


@bp.route('/api/economic/strategic-metals/sectors', methods=['GET'])
def get_sectors_route():
    """Tous les secteurs finaux et les materiaux qui les alimentent"""
    try:
        dc = _load_dependency_chains()
        if not dc:
            return jsonify({'success': False, 'error': 'Dependency chains non disponibles'}), 500

        sectors = dc['get_all_sectors']()
        result = {}
        for sector in sectors:
            materials = dc['get_materials_by_sector'](sector)
            result[sector] = {
                'materials': materials,
                'count': len(materials),
                'max_criticality': max((m['criticality'] for m in materials), default=0),
            }

        return jsonify({'success': True, 'sectors': result, 'count': len(result)})
    except Exception as e:
        logger.error(f"[STRATEGIC_METALS] sectors error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


@bp.route('/api/economic/strategic-metals/vulnerability-ranking', methods=['GET'])
def get_vulnerability_ranking():
    """Classement des 21 materiaux par score de vulnerabilite (formule 35/25/20/20)"""
    try:
        cached = _try_redis_cache('strategic:deps:ranking')
        if cached:
            return jsonify({'success': True, 'ranking': cached, 'count': len(cached)})
        dc = _load_dependency_chains()
        if not dc:
            return jsonify({'success': False, 'error': 'Dependency chains non disponibles'}), 500

        chains = dc['chains']
        ranking = []
        for code, mat in chains.items():
            vuln = dc['compute_vulnerability_score'](mat)
            ranking.append({
                'code': code,
                'symbol': mat['symbol'],
                'vulnerability_score': vuln,
                'criticality_score': mat['criticality_score'],
                'bottleneck_type': mat['bottleneck_type'],
                'is_byproduct': mat['is_byproduct'],
                'recycling_rate': mat['recycling_rate'],
                'mining_hhi': mat['mining']['hhi'],
                'refining_hhi': mat['refining']['hhi'],
            })

        ranking.sort(key=lambda x: x['vulnerability_score'], reverse=True)
        return jsonify({'success': True, 'ranking': ranking, 'count': len(ranking)})
    except Exception as e:
        logger.error(f"[STRATEGIC_METALS] vulnerability ranking error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


@bp.route('/api/economic/strategic-metals/geo-concentration', methods=['GET'])
def get_geo_concentration():
    """Aggrege par pays: materiaux mines + raffines, avec shares"""
    try:
        cached = _try_redis_cache('strategic:deps:geo')
        if cached:
            return jsonify({'success': True, 'countries': cached, 'count': len(cached)})
        dc = _load_dependency_chains()
        if not dc:
            return jsonify({'success': False, 'error': 'Dependency chains non disponibles'}), 500

        countries = {}
        chains = dc['chains']
        for code, mat in chains.items():
            for iso, share in mat['mining']['top_producers'].items():
                if iso not in countries:
                    countries[iso] = {'mining': [], 'refining': [], 'total_mining_share': 0, 'total_refining_share': 0}
                countries[iso]['mining'].append({'code': code, 'share': share})
                countries[iso]['total_mining_share'] += share

            for iso, share in mat['refining']['top_refiners'].items():
                if iso not in countries:
                    countries[iso] = {'mining': [], 'refining': [], 'total_mining_share': 0, 'total_refining_share': 0}
                countries[iso]['refining'].append({'code': code, 'share': share})
                countries[iso]['total_refining_share'] += share

        result = []
        for iso, data in countries.items():
            result.append({
                'iso': iso,
                'mining_materials': len(data['mining']),
                'refining_materials': len(data['refining']),
                'total_mining_share': data['total_mining_share'],
                'total_refining_share': data['total_refining_share'],
                'mining': sorted(data['mining'], key=lambda x: x['share'], reverse=True),
                'refining': sorted(data['refining'], key=lambda x: x['share'], reverse=True),
            })
        result.sort(key=lambda x: x['total_refining_share'], reverse=True)
        return jsonify({'success': True, 'countries': result, 'count': len(result)})
    except Exception as e:
        logger.error(f"[STRATEGIC_METALS] geo-concentration error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


def _load_actors():
    """Lazy-load actors_criticality"""
    try:
        from Flask.fluxStrategiques.materials.actors_criticality import (
            ACTORS_CRITICALITY, get_actors, get_actors_by_role,
            get_all_tickers, get_cn_actors, get_unique_companies, actor_stats,
        )
        return {
            'data': ACTORS_CRITICALITY,
            'get_actors': get_actors,
            'get_actors_by_role': get_actors_by_role,
            'get_all_tickers': get_all_tickers,
            'get_cn_actors': get_cn_actors,
            'get_unique_companies': get_unique_companies,
            'actor_stats': actor_stats,
        }
    except Exception as e:
        logger.error(f"[STRATEGIC_METALS] Erreur chargement actors_criticality: {e}")
        return None


def _dependency_reference():
    try:
        from Flask.fluxStrategiques.materials.dependency_chains import REFERENCE
        return REFERENCE
    except Exception:
        return None


def _revision_stats(revisions, today):
    """Moyennes de la valeur en vigueur chaque jour (jours antérieurs à la première observation exclus)."""
    dated = sorted((date.fromisoformat(d), v) for d, v in revisions if d)

    def in_force(day):
        value = None
        for d, v in dated:
            if d > day:
                break
            value = v
        return value

    def avg(n):
        values = [v for v in (in_force(today - timedelta(days=k)) for k in range(n)) if v is not None]
        return round(sum(values) / len(values), 1) if values else None

    week_ago = in_force(today - timedelta(days=7))
    current = revisions[-1][1]
    return {'avg_7d': avg(7), 'avg_30d': avg(30), 'avg_90d': avg(90),
            'trend_7d': round(current - week_ago, 1) if week_ago is not None else None,
            'sparkline': [v for _, v in revisions][-30:],
            'revision_dates': [d for d, _ in revisions][-30:]}


@bp.route('/api/economic/strategic-metals/vulnerability-history', methods=['GET'])
def get_vulnerability_history():
    """
    Révisions des scores de vulnérabilité.
    Le score dérive d'une référence statique (USGS, CNRS, AIE) : tant qu'elle n'a pas été révisée, il est publié
    comme référence (static True), sans moyenne glissante ni tendance, qui ne mesureraient rien (audit du
    16/10/2026, M3). Une référence révisée garde ses révisions ; moyennes et tendance portent alors sur la valeur
    en vigueur chaque jour, depuis la première observation.
    """
    try:
        dc = _load_dependency_chains()
        reference = _dependency_reference()
        history = _try_redis_cache('strategic:deps:history') or []
        if not history:
            if not dc:
                return jsonify({'success': False, 'error': 'Dependency chains non disponibles'}), 500
            history = [{'date': None,
                        'scores': {code: dc['compute_vulnerability_score'](mat) for code, mat in dc['chains'].items()}}]

        all_codes = set()
        for snap in history:
            all_codes.update((snap.get('scores') or {}).keys())

        today = datetime.now(timezone.utc).date()
        materials = {}
        for code in sorted(all_codes):
            revisions = []
            for snap in history:
                val = (snap.get('scores') or {}).get(code)
                if val is not None and (not revisions or revisions[-1][1] != val):
                    revisions.append((snap.get('date'), val))
            if not revisions:
                continue

            entry = {'current': revisions[-1][1], 'since': revisions[0][0], 'static': len(revisions) < 2,
                     'avg_7d': None, 'avg_30d': None, 'avg_90d': None, 'trend_7d': None, 'sparkline': []}
            if not entry['static']:
                entry.update(_revision_stats(revisions, today))
            materials[code] = entry

        return jsonify({'success': True, 'materials': materials, 'reference': reference,
                        'revisions': len(history)})
    except Exception as e:
        logger.error(f"[STRATEGIC_METALS] vulnerability-history error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


@bp.route('/api/economic/strategic-metals/prices', methods=['GET'])
def get_material_prices():
    """Prix temps reel des materiaux via ETF proxies (Phase 6)"""
    try:
        cached = _try_redis_cache('strategic:deps:prices')
        if not cached:
            return jsonify({'success': True, 'prices': {}, 'stale': True,
                            'message': 'Prix non encore calcules — attente tache Celery'})
        return jsonify({'success': True, 'prices': cached})
    except Exception as e:
        logger.error(f"[STRATEGIC_METALS] prices error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


@bp.route('/api/economic/strategic-metals/actors/<material_code>', methods=['GET'])
def get_actors_route(material_code):
    """Acteurs industriels pour un materiau — producteurs, raffineurs, transformateurs, end users"""
    try:
        ac = _load_actors()
        if not ac:
            return jsonify({'success': False, 'error': 'Actors data non disponible'}), 500

        actors = ac['get_actors'](material_code)
        if not actors:
            return jsonify({'success': False, 'error': f'Aucun acteur pour {material_code}'}), 404

        role = request.args.get('role')
        if role:
            actors = [a for a in actors if a['role'] == role]

        return jsonify({
            'success': True,
            'material': material_code.upper(),
            'actors': actors,
            'count': len(actors),
        })
    except Exception as e:
        logger.error(f"[STRATEGIC_METALS] actors error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


@bp.route('/api/economic/strategic-metals/actors/tickers', methods=['GET'])
def get_actors_tickers():
    """Tous les tickers uniques (yfinance + akshare) pour batch price fetching"""
    try:
        ac = _load_actors()
        if not ac:
            return jsonify({'success': False, 'error': 'Actors data non disponible'}), 500

        tickers = ac['get_all_tickers']()
        stats = ac['actor_stats']()
        return jsonify({
            'success': True,
            'tickers': tickers,
            'stats': stats,
        })
    except Exception as e:
        logger.error(f"[STRATEGIC_METALS] actors tickers error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


@bp.route('/api/economic/strategic-metals/actors/companies', methods=['GET'])
def get_actors_companies():
    """Liste dedup des entreprises avec tous les materiaux associes"""
    try:
        ac = _load_actors()
        if not ac:
            return jsonify({'success': False, 'error': 'Actors data non disponible'}), 500

        companies = ac['get_unique_companies']()
        result = sorted(companies.values(), key=lambda x: len(x['materials']), reverse=True)
        return jsonify({
            'success': True,
            'companies': result,
            'count': len(result),
        })
    except Exception as e:
        logger.error(f"[STRATEGIC_METALS] actors companies error: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


@bp.route('/api/economic/strategic-metals/matrix', methods=['GET'])
def get_full_matrix():
    """
    Retourne la matrice complète des métaux stratégiques

    Returns:
        JSON avec métadata, métaux, criticité et scénarios
    """
    try:
        data = load_strategic_metals_data()

        if not data:
            return jsonify({
                'success': False,
                'error': 'Données de matrice non disponibles'
            }), 500

        return jsonify({
            'success': True,
            'data': data,
            'count': len(data.get('metaux', {}))
        })

    except Exception as e:
        logger.error(f"[STRATEGIC_METALS] Erreur get_full_matrix: {e}", exc_info=True)
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@bp.route('/api/economic/strategic-metals/<metal_id>', methods=['GET'])
def get_metal_detail(metal_id):
    """
    Retourne les détails d'un métal spécifique

    Args:
        metal_id: Identifiant du métal (ex: lithium, cobalt, cuivre)

    Returns:
        JSON avec détails complets du métal
    """
    try:
        data = load_strategic_metals_data()

        if not data:
            return jsonify({
                'success': False,
                'error': 'Données de matrice non disponibles'
            }), 500

        metaux = data.get('metaux', {})
        metal = metaux.get(metal_id)

        if not metal:
            return jsonify({
                'success': False,
                'error': f'Métal {metal_id} non trouvé'
            }), 404

        return jsonify({
            'success': True,
            'metal_id': metal_id,
            'data': metal,
            'metadata': data.get('metadata', {})
        })

    except Exception as e:
        logger.error(f"[STRATEGIC_METALS] Erreur get_metal_detail {metal_id}: {e}", exc_info=True)
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@bp.route('/api/economic/strategic-metals/by-criticite/<niveau>', methods=['GET'])
def get_metals_by_criticite(niveau):
    """
    Filtre les métaux par niveau de criticité

    Args:
        niveau: tres_elevee, elevee, moyenne

    Returns:
        JSON avec liste des métaux du niveau de criticité
    """
    try:
        data = load_strategic_metals_data()

        if not data:
            return jsonify({
                'success': False,
                'error': 'Données de matrice non disponibles'
            }), 500

        indices = data.get('indices_criticite', {})
        niveau_data = indices.get(niveau)

        if not niveau_data:
            return jsonify({
                'success': False,
                'error': f'Niveau de criticité {niveau} non trouvé'
            }), 404

        metal_ids = niveau_data.get('metaux', [])
        metaux = data.get('metaux', {})

        # Récupérer les détails de chaque métal
        metals_detail = []
        for metal_id in metal_ids:
            metal = metaux.get(metal_id)
            if metal:
                metals_detail.append({
                    'id': metal_id,
                    'nom': metal.get('nom'),
                    'symbole': metal.get('symbole'),
                    'criticite': metal.get('criticite'),
                    'ticker': metal.get('ticker_proxy') or metal.get('ticker_direct'),
                    'applications_principales': list(metal.get('applications', {}).keys())[:3]
                })

        return jsonify({
            'success': True,
            'niveau_criticite': niveau,
            'score': niveau_data.get('score'),
            'criteres': niveau_data.get('criteres'),
            'metaux': metals_detail,
            'count': len(metals_detail)
        })

    except Exception as e:
        logger.error(f"[STRATEGIC_METALS] Erreur get_metals_by_criticite {niveau}: {e}", exc_info=True)
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@bp.route('/api/economic/strategic-metals/applications', methods=['GET'])
def get_applications_matrix():
    """
    Retourne une matrice métaux × applications

    Returns:
        JSON avec matrice d'utilisation croisée
    """
    try:
        data = load_strategic_metals_data()

        if not data:
            return jsonify({
                'success': False,
                'error': 'Données de matrice non disponibles'
            }), 500

        metaux = data.get('metaux', {})

        # Construire la matrice
        matrix = []
        for metal_id, metal_data in metaux.items():
            applications = metal_data.get('applications', {})

            for app_id, app_data in applications.items():
                matrix.append({
                    'metal_id': metal_id,
                    'metal_nom': metal_data.get('nom'),
                    'application': app_id,
                    'importance': app_data.get('importance'),
                    'pourcentage': app_data.get('pourcentage'),
                    'secteurs': app_data.get('secteurs', [])
                })

        return jsonify({
            'success': True,
            'matrix': matrix,
            'count': len(matrix)
        })

    except Exception as e:
        logger.error(f"[STRATEGIC_METALS] Erreur get_applications_matrix: {e}", exc_info=True)
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@bp.route('/api/economic/strategic-metals/geopolitics', methods=['GET'])
def get_geopolitical_risks():
    """
    Retourne l'analyse des risques géopolitiques

    Returns:
        JSON avec risques par métal et par région
    """
    try:
        data = load_strategic_metals_data()

        if not data:
            return jsonify({
                'success': False,
                'error': 'Données de matrice non disponibles'
            }), 500

        metaux = data.get('metaux', {})

        # Construire l'analyse géopolitique
        risks = []
        for metal_id, metal_data in metaux.items():
            geo_risks = metal_data.get('risques_geopolitiques', {})
            production = metal_data.get('production_mondiale', {})

            risks.append({
                'metal_id': metal_id,
                'metal_nom': metal_data.get('nom'),
                'niveau_risque': geo_risks.get('niveau'),
                'facteurs': geo_risks.get('facteurs', []),
                'concentration_production': production.get('concentration'),
                'principal_producteur': max(
                    production.get('principaux_producteurs', {}).items(),
                    key=lambda x: x[1].get('pourcentage', 0),
                    default=(None, {})
                )[0]
            })

        # Trier par niveau de risque
        risk_order = {'extreme': 5, 'tres_eleve': 4, 'eleve': 3, 'moyen_eleve': 2.5, 'moyen': 2, 'faible_moyen': 1.5}
        risks.sort(key=lambda x: risk_order.get(x['niveau_risque'], 0), reverse=True)

        return jsonify({
            'success': True,
            'risks': risks,
            'count': len(risks)
        })

    except Exception as e:
        logger.error(f"[STRATEGIC_METALS] Erreur get_geopolitical_risks: {e}", exc_info=True)
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@bp.route('/api/economic/strategic-metals/scenarios', methods=['GET'])
def get_scenarios():
    """
    Retourne les scénarios prospectifs 2050

    Returns:
        JSON avec projections de demande et tensions
    """
    try:
        data = load_strategic_metals_data()

        if not data:
            return jsonify({
                'success': False,
                'error': 'Données de matrice non disponibles'
            }), 500

        scenarios = data.get('scenarios_prospectifs', {})

        return jsonify({
            'success': True,
            'scenarios': scenarios
        })

    except Exception as e:
        logger.error(f"[STRATEGIC_METALS] Erreur get_scenarios: {e}", exc_info=True)
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500


@bp.route('/api/economic/strategic-metals/summary', methods=['GET'])
def get_summary():
    """
    Retourne un résumé synthétique de la situation

    Returns:
        JSON avec vue d'ensemble stratégique
    """
    try:
        data = load_strategic_metals_data()

        if not data:
            return jsonify({
                'success': False,
                'error': 'Données de matrice non disponibles'
            }), 500

        metaux = data.get('metaux', {})
        indices = data.get('indices_criticite', {})

        # Compter par niveau de criticité
        criticite_counts = {}
        for niveau, info in indices.items():
            criticite_counts[niveau] = {
                'count': len(info.get('metaux', [])),
                'score': info.get('score'),
                'metaux': [metaux.get(m, {}).get('nom') for m in info.get('metaux', [])]
            }

        # Identifier les métaux à plus haut risque géopolitique
        high_risk_metals = [
            {
                'nom': metal_data.get('nom'),
                'niveau_risque': metal_data.get('risques_geopolitiques', {}).get('niveau')
            }
            for metal_id, metal_data in metaux.items()
            if metal_data.get('risques_geopolitiques', {}).get('niveau') in ['extreme', 'tres_eleve']
        ]

        return jsonify({
            'success': True,
            'summary': {
                'total_metaux': len(metaux),
                'par_criticite': criticite_counts,
                'metaux_haut_risque': high_risk_metals,
                'metadata': data.get('metadata', {})
            }
        })

    except Exception as e:
        logger.error(f"[STRATEGIC_METALS] Erreur get_summary: {e}", exc_info=True)
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500
