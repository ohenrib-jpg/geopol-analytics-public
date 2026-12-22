"""
Taches Celery pour les dependances strategiques.
Pre-calcul des scores de vulnerabilite et stockage Redis.
Pas besoin de Flask app context — calcul pur sur donnees statiques.
"""

import json
import logging
from datetime import datetime, timezone
from Flask.celery_app import celery_app
from Flask.utils.redis_cache import redis_set, redis_get

logger = logging.getLogger(__name__)

REDIS_KEY_PREFIX = 'strategic:deps'
REDIS_TTL = 7200  # 2h
HISTORY_KEY = f'{REDIS_KEY_PREFIX}:history'
HISTORY_TTL = 90 * 86400  # 90 days
MAX_HISTORY_DAYS = 90

# Mapping materiau → ticker yfinance proxy (ETF, futures ou stock dominant)
# Utilisé par Phase 6 pour enrichir le scoring avec prix temps réel
MATERIAL_PRICE_PROXIES = {
    'LITHIUM':    {'ticker': 'LIT',    'type': 'ETF',     'name': 'Global X Lithium & Battery Tech'},
    'COBALT':     {'ticker': 'PICK',   'type': 'ETF',     'name': 'iShares MSCI Global Metals & Mining'},
    'NICKEL':     {'ticker': 'PICK',   'type': 'ETF',     'name': 'iShares MSCI Global Metals & Mining'},
    'MANGANESE':  {'ticker': 'PICK',   'type': 'ETF',     'name': 'PICK (proxy mines)'},
    'GRAPHITE':   {'ticker': 'REMX',   'type': 'ETF',     'name': 'VanEck Rare Earth/Strategic Metals'},
    'GALLIUM':    {'ticker': 'REMX',   'type': 'ETF',     'name': 'VanEck (proxy)'},
    'GERMANIUM':  {'ticker': 'REMX',   'type': 'ETF',     'name': 'VanEck (proxy)'},
    'INDIUM':     {'ticker': 'REMX',   'type': 'ETF',     'name': 'VanEck (proxy)'},
    'SILICON':    {'ticker': 'TAN',    'type': 'ETF',     'name': 'Invesco Solar (proxy silicium PV)'},
    'TUNGSTEN':   {'ticker': 'REMX',   'type': 'ETF',     'name': 'VanEck (proxy)'},
    'TITANIUM':   {'ticker': 'REMX',   'type': 'ETF',     'name': 'VanEck (proxy)'},
    'NEODYMIUM':  {'ticker': 'REMX',   'type': 'ETF',     'name': 'VanEck Rare Earth'},
    'DYSPROSIUM': {'ticker': 'REMX',   'type': 'ETF',     'name': 'VanEck Rare Earth'},
    'PRASEODYMIUM': {'ticker': 'REMX', 'type': 'ETF',     'name': 'VanEck Rare Earth'},
    'TERBIUM':    {'ticker': 'REMX',   'type': 'ETF',     'name': 'VanEck Rare Earth'},
    'EUROPIUM':   {'ticker': 'REMX',   'type': 'ETF',     'name': 'VanEck Rare Earth'},
    'COPPER':     {'ticker': 'COPX',   'type': 'ETF',     'name': 'Global X Copper Miners'},
    'PLATINUM':   {'ticker': 'PPLT',   'type': 'ETF',     'name': 'abrdn Platinum'},
    'PALLADIUM':  {'ticker': 'PALL',   'type': 'ETF',     'name': 'abrdn Palladium'},
    'VANADIUM':   {'ticker': 'REMX',   'type': 'ETF',     'name': 'VanEck (proxy)'},
    'ANTIMONY':   {'ticker': 'REMX',   'type': 'ETF',     'name': 'VanEck (proxy)'},
    'TANTALUM':   {'ticker': 'REMX',   'type': 'ETF',     'name': 'VanEck (proxy)'},
    'URANIUM':    {'ticker': 'URA',    'type': 'ETF',     'name': 'Global X Uranium ETF'},
}


@celery_app.task(name='Flask.tasks.strategic_deps_tasks.precompute_vulnerability_scores',
                 soft_time_limit=30, time_limit=60)
def precompute_vulnerability_scores():
    """
    Pre-calcule les scores de vulnerabilite pour les 21 materiaux
    et stocke le classement + donnees Sankey dans Redis.
    """
    try:
        from Flask.fluxStrategiques.materials.dependency_chains import (
            DEPENDENCY_CHAINS, compute_vulnerability_score,
            get_all_sectors, get_materials_by_sector, get_byproducts,
            get_by_bottleneck_type,
            BOTTLENECK_A, BOTTLENECK_B, BOTTLENECK_C, BOTTLENECK_D,
        )

        # 1. Vulnerability ranking
        ranking = []
        for code, mat in DEPENDENCY_CHAINS.items():
            vuln = compute_vulnerability_score(mat)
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
        redis_set(f'{REDIS_KEY_PREFIX}:ranking', json.dumps(ranking), ttl=REDIS_TTL)

        # 2. Sankey data (nodes + links)
        nodes = []
        links = []
        node_index = {}

        def get_or_add(name, ntype, **extra):
            if name not in node_index:
                node_index[name] = len(nodes)
                node = {'name': name, 'type': ntype}
                node.update(extra)
                nodes.append(node)
            return node_index[name]

        for code, mat in DEPENDENCY_CHAINS.items():
            vuln = compute_vulnerability_score(mat)
            mi = get_or_add(code, 'material', symbol=mat['symbol'],
                            bottleneck_type=mat['bottleneck_type'],
                            vulnerability_score=vuln)
            for chain in mat['chains']:
                ai = get_or_add(chain['application'], 'application')
                links.append({'source': mi, 'target': ai,
                              'value': chain['pct_usage'],
                              'criticality': chain['criticality']})
                for sector in chain['sectors']:
                    si = get_or_add(sector, 'sector')
                    links.append({'source': ai, 'target': si,
                                  'value': max(1, chain['pct_usage'] // len(chain['sectors'])),
                                  'criticality': chain['criticality']})

        sankey = {'nodes': nodes, 'links': links, 'materials_count': len(DEPENDENCY_CHAINS)}
        redis_set(f'{REDIS_KEY_PREFIX}:sankey', json.dumps(sankey), ttl=REDIS_TTL)

        # 3. Bottleneck summary
        bottlenecks = {}
        for btype, label in [
            (BOTTLENECK_A, 'A — Monopole raffinage'),
            (BOTTLENECK_B, 'B — Dependance miniere'),
            (BOTTLENECK_C, 'C — Sous-produit'),
            (BOTTLENECK_D, 'D — Marche profond'),
        ]:
            mats = get_by_bottleneck_type(btype)
            bottlenecks[btype] = {
                'label': label,
                'count': len(mats),
                'materials': sorted(
                    [{'code': k, 'symbol': v['symbol'],
                      'criticality_score': v['criticality_score'],
                      'refining_hhi': v['refining']['hhi'],
                      'vulnerability_score': compute_vulnerability_score(v)}
                     for k, v in mats.items()],
                    key=lambda x: x['criticality_score'], reverse=True
                ),
            }
        redis_set(f'{REDIS_KEY_PREFIX}:bottlenecks', json.dumps(bottlenecks), ttl=REDIS_TTL)

        # 4. Geo concentration
        countries = {}
        for code, mat in DEPENDENCY_CHAINS.items():
            for iso, share in mat['mining']['top_producers'].items():
                if iso not in countries:
                    countries[iso] = {'mining': [], 'refining': [], 'tm': 0, 'tr': 0}
                countries[iso]['mining'].append({'code': code, 'share': share})
                countries[iso]['tm'] += share
            for iso, share in mat['refining']['top_refiners'].items():
                if iso not in countries:
                    countries[iso] = {'mining': [], 'refining': [], 'tm': 0, 'tr': 0}
                countries[iso]['refining'].append({'code': code, 'share': share})
                countries[iso]['tr'] += share

        geo = sorted([
            {
                'iso': iso,
                'mining_materials': len(d['mining']),
                'refining_materials': len(d['refining']),
                'total_mining_share': d['tm'],
                'total_refining_share': d['tr'],
                'mining': sorted(d['mining'], key=lambda x: x['share'], reverse=True),
                'refining': sorted(d['refining'], key=lambda x: x['share'], reverse=True),
            }
            for iso, d in countries.items()
        ], key=lambda x: x['total_refining_share'], reverse=True)
        redis_set(f'{REDIS_KEY_PREFIX}:geo', json.dumps(geo), ttl=REDIS_TTL)

        logger.info(f"[OK] Strategic deps precomputed: {len(ranking)} materials, "
                     f"{len(nodes)} sankey nodes, {len(geo)} countries")
        return {
            'success': True,
            'materials': len(ranking),
            'sankey_nodes': len(nodes),
            'sankey_links': len(links),
            'countries': len(geo),
        }

    except Exception as e:
        logger.error(f"[CELERY] Strategic deps precompute error: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.strategic_deps_tasks.snapshot_vulnerability_scores',
                 soft_time_limit=30, time_limit=60)
def snapshot_vulnerability_scores():
    """
    Journal des révisions des scores de vulnérabilité.
    Les scores dérivent d'une référence statique (dependency_chains.REFERENCE) : une entrée n'est ajoutée que
    lorsqu'ils changent, datée du jour où le changement est observé. Une photographie quotidienne identique
    fabriquait une série et des moyennes glissantes qui ne pouvaient pas bouger (audit du 16/10/2026, M3).
    """
    try:
        from Flask.fluxStrategiques.materials.dependency_chains import (
            DEPENDENCY_CHAINS, compute_vulnerability_score,
        )

        today = datetime.now(timezone.utc).strftime('%Y-%m-%d')
        scores = {code: compute_vulnerability_score(mat) for code, mat in DEPENDENCY_CHAINS.items()}

        raw = redis_get(HISTORY_KEY)
        history = []
        for snap in (json.loads(raw) if raw else []):
            # Les photographies quotidiennes héritées se résorbent en leur première observation.
            if not history or snap.get('scores') != history[-1].get('scores'):
                history.append(snap)

        revised = not history or history[-1].get('scores') != scores
        if revised:
            history.append({'date': today, 'scores': scores})
        history = history[-MAX_HISTORY_DAYS:]

        redis_set(HISTORY_KEY, json.dumps(history), ttl=HISTORY_TTL)

        logger.info(f"[OK] Strategic deps snapshot: {len(scores)} materials, "
                    f"{'révision enregistrée' if revised else 'référence inchangée'}, {len(history)} révision(s)")
        return {'success': True, 'date': today, 'materials': len(scores), 'revised': revised,
                'revisions': len(history)}

    except Exception as e:
        logger.error(f"[CELERY] Strategic deps snapshot error: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.strategic_deps_tasks.precompute_price_enrichment',
                 soft_time_limit=540, time_limit=600)
def precompute_price_enrichment():
    """
    Fetch prix temps reel via yfinance pour les 21 materiaux (ETF proxies).
    Calcule variation 1d/7d/30d et un price_stress_score (0-100).
    Stocke dans Redis strategic:deps:prices TTL 4h.
    """
    try:
        import yfinance as yf

        # Deduplicate tickers
        unique_tickers = {}
        for code, info in MATERIAL_PRICE_PROXIES.items():
            t = info['ticker']
            if t not in unique_tickers:
                unique_tickers[t] = []
            unique_tickers[t].append(code)

        # Batch download — 30 jours d'historique
        ticker_list = list(unique_tickers.keys())
        logger.info(f"[PRICE] Fetching {len(ticker_list)} tickers: {ticker_list}")

        data = yf.download(ticker_list, period='1mo', interval='1d',
                           group_by='ticker', progress=False, threads=True)

        prices = {}
        for ticker in ticker_list:
            try:
                if len(ticker_list) == 1:
                    closes = data['Close'].dropna()
                else:
                    closes = data[ticker]['Close'].dropna()

                if len(closes) < 2:
                    continue

                current = float(closes.iloc[-1])
                prev_1d = float(closes.iloc[-2]) if len(closes) >= 2 else current
                prev_7d = float(closes.iloc[-6]) if len(closes) >= 6 else closes.iloc[0]
                prev_30d = float(closes.iloc[0])

                chg_1d = ((current - prev_1d) / prev_1d * 100) if prev_1d else 0
                chg_7d = ((current - prev_7d) / prev_7d * 100) if prev_7d else 0
                chg_30d = ((current - prev_30d) / prev_30d * 100) if prev_30d else 0

                # Volatility: std of daily returns over 30d
                returns = closes.pct_change().dropna()
                volatility = float(returns.std() * 100) if len(returns) > 1 else 0

                # Price stress score: combines absolute change and volatility
                # High negative change = higher stress, high volatility = higher stress
                abs_change = abs(chg_30d)
                stress = min(100, abs_change * 2 + volatility * 10)
                if chg_30d < 0:
                    stress = min(100, stress * 1.3)  # penalty for decline

                ticker_data = {
                    'ticker': ticker,
                    'price': round(current, 2),
                    'chg_1d': round(chg_1d, 2),
                    'chg_7d': round(chg_7d, 2),
                    'chg_30d': round(chg_30d, 2),
                    'volatility': round(volatility, 2),
                    'price_stress': round(stress, 1),
                }

                # Assign to all materials using this ticker
                for code in unique_tickers[ticker]:
                    prices[code] = {
                        **ticker_data,
                        'proxy_name': MATERIAL_PRICE_PROXIES[code]['name'],
                        'proxy_type': MATERIAL_PRICE_PROXIES[code]['type'],
                    }

            except Exception as e:
                logger.warning(f"[PRICE] Error processing {ticker}: {e}")
                continue

        redis_set(f'{REDIS_KEY_PREFIX}:prices', json.dumps(prices), ttl=14400)  # 4h

        logger.info(f"[OK] Strategic deps prices: {len(prices)}/{len(MATERIAL_PRICE_PROXIES)} materials priced")
        return {'success': True, 'priced': len(prices), 'tickers': len(ticker_list)}

    except ImportError:
        logger.error("[PRICE] yfinance not installed")
        return {'success': False, 'error': 'yfinance not installed'}
    except Exception as e:
        logger.error(f"[CELERY] Strategic deps price error: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}
