"""
Taches Celery pour le registre dynamique de tickers.
- bootstrap_ticker_history : telecharge 1 an d'historique + prix courant
- refresh_watched_tickers : rafraichit les prix des tickers actifs
"""
import logging
from datetime import datetime, timedelta
from Flask.celery_app import celery_app
from Flask.modules.tradebot.quota_governor import may_call

logger = logging.getLogger(__name__)


@celery_app.task(name='Flask.tasks.ticker_tasks.bootstrap_ticker_history',
                 soft_time_limit=540, time_limit=600, queue='data')
def bootstrap_ticker_history(ticker: str, name: str = ''):
    """Bootstrap un ticker : 1 an d'historique OHLC en PG + prix courant en Redis."""
    try:
        import yfinance as yf
        from Flask.utils.redis_cache import persist_indicator
        from Flask.modules.economic.services.ticker_registry import (
            set_ticker_status, set_ticker_refreshed, store_yf_price
        )

        ticker = ticker.upper()
        logger.info(f"[TICKER] Bootstrap {ticker}...")

        # Vérification du quota yfinance
        if not may_call('yfinance'):
            logger.warning(f"[TICKER] Bootstrap {ticker} reporté : quota yfinance épuisé")
            set_ticker_status(ticker, 'error')
            return {'success': False, 'ticker': ticker, 'error': 'quota_exhausted'}

        set_ticker_status(ticker, 'bootstrapping')

        t = yf.Ticker(ticker)
        hist = t.history(period='1y')

        if hist.empty:
            logger.warning(f"[TICKER] Pas de donnees pour {ticker}")
            set_ticker_status(ticker, 'error')
            return {'success': False, 'ticker': ticker, 'error': 'no_data'}

        # Auto-classification via yFinance info (sauf si deja classifie manuellement)
        try:
            from Flask.utils.redis_cache import redis_conn as _rc
            r_cls = _rc()
            existing_source = r_cls.hget(f'economic:ticker_meta:{ticker}', 'classification_source') if r_cls else None
            existing_sector = r_cls.hget(f'economic:ticker_meta:{ticker}', 'sector') if r_cls else None
            # 'manual' sans secteur = inscription incomplete : on classe quand meme
            if existing_source != 'manual' or not existing_sector:
                try:
                    info = t.info or {}
                except Exception:
                    info = {}
                from Flask.modules.economic.services.ticker_classifier import classify_ticker
                classification = classify_ticker(ticker, yf_info=info)
                # yFinance muet : ne pas remplacer une classification yFinance deja
                # faite par une heuristique (secteur 'other', expo ['US'] par defaut).
                # Chaque ajout depuis le catalogue relance le bootstrap.
                degrade = (not info.get('quoteType') and existing_source == 'yfinance_auto'
                           and existing_sector)
                # Nom d'entreprise : les tickers ajoutes par la decouverte etaient inscrits sous leur seul symbole, ce qui
                # privait la recherche de presse de leur nom (audit du 10/10/2026)
                long_name = (info.get('longName') or info.get('shortName') or '').strip()
                if long_name and r_cls:
                    current = r_cls.hget(f'economic:ticker_meta:{ticker}', 'name')
                    if isinstance(current, bytes):
                        current = current.decode()
                    if not current or current.upper() == ticker:
                        r_cls.hset(f'economic:ticker_meta:{ticker}', 'name', long_name)
                if degrade:
                    logger.info(f"[TICKER] Classification {ticker} conservee (yFinance muet)")
                elif r_cls:
                    import json as _json
                    for field, value in classification.items():
                        store_val = _json.dumps(value) if isinstance(value, list) else str(value)
                        r_cls.hset(f'economic:ticker_meta:{ticker}', field, store_val)
                    logger.info(f"[TICKER] Classification {ticker}: {classification.get('sector')}/{classification.get('inertia_layer')}")
        except Exception as e:
            logger.warning(f"[TICKER] Classification {ticker} skip: {e}")

        last = hist.iloc[-1]
        prev = hist.iloc[-2] if len(hist) > 1 else last
        price = float(last['Close'])
        prev_price = float(prev['Close'])
        change_pct = round((price - prev_price) / prev_price * 100, 2) if prev_price else 0
        # Jamais de retour a une seance plus ancienne (voir yf_last_bar)
        from Flask.modules.economic.services.yf_last_bar import bar_date, newest
        as_of, price, change_pct = newest(ticker, bar_date(hist), price, change_pct)

        price_data = {
            'success': True,
            'symbol': ticker,
            'name': name or ticker,
            'current_price': price,
            'change_percent': change_pct,
            'as_of': as_of,
            'trend': 'up' if change_pct > 0 else ('down' if change_pct < 0 else 'stable'),
            'timestamp': datetime.utcnow().isoformat(),
            'source': 'Yahoo Finance',
            'data_source': {
                'type': 'real_api',
                'api': 'Yahoo Finance (yfinance)',
                'symbol': ticker,
                'confidence': 'high',
                'last_update': datetime.utcnow().isoformat(),
            }
        }
        store_yf_price(ticker, price_data, ttl=1800)

        ohlc_records = []
        for date, row in hist.iterrows():
            ohlc_records.append({
                'date': date.strftime('%Y-%m-%d'),
                'open': round(float(row['Open']), 4),
                'high': round(float(row['High']), 4),
                'low': round(float(row['Low']), 4),
                'close': round(float(row['Close']), 4),
                'volume': int(row['Volume']) if row['Volume'] else 0,
            })

        persist_indicator(
            f'ticker_history_{ticker.lower()}',
            {'ticker': ticker, 'records': ohlc_records, 'count': len(ohlc_records)},
            redis_key=f'ticker_history_{ticker}',
            ttl=86400,
        )

        set_ticker_status(ticker, 'active')
        set_ticker_refreshed(ticker)

        logger.info(f"[TICKER] Bootstrap {ticker} OK: {len(ohlc_records)} jours, prix={price}")
        return {'success': True, 'ticker': ticker, 'records': len(ohlc_records), 'price': price}

    except Exception as e:
        logger.error(f"[TICKER] Bootstrap {ticker} ERREUR: {e}", exc_info=True)
        try:
            from Flask.modules.economic.services.ticker_registry import set_ticker_status
            set_ticker_status(ticker, 'error')
        except Exception:
            pass
        return {'success': False, 'ticker': ticker, 'error': str(e)}


@celery_app.task(name='Flask.tasks.ticker_tasks.classify_unclassified_tickers',
                 soft_time_limit=540, time_limit=600, queue='data')
def classify_unclassified_tickers(limit: int = 80):
    """Classe (yFinance .info) les tickers du registre sans secteur, ou en 'other'
    sans jamais avoir ete verifies sur yFinance. Ne remplit que les champs absents
    (seul un 'other' non verifie est remplace). Complete le nom s'il vaut le ticker.

    `limit` borne les APPELS yFinance (et non les seuls succes) ; pause entre
    appels, arret sur 429, et un ticker muet n'est retente qu'apres 7 jours.
    """
    import json
    import time
    import yfinance as yf
    from Flask.utils.redis_cache import redis_conn, redis_get
    from Flask.modules.economic.services.ticker_registry import ZSET_KEY, META_PREFIX
    from Flask.modules.economic.services.ticker_classifier import (
        classify_ticker, TAXONOMY_VERSION, _ETF_SECTOR, exposure_from_profile, legacy_unverified_exposure
    )

    def _s(v):
        return v.decode() if isinstance(v, bytes) else (v or '')

    r = redis_conn()
    if not r:
        return {'success': False, 'error': 'redis_unavailable'}

    week_ago = (datetime.utcnow() - timedelta(days=7)).isoformat()
    classified, pending, attempts, muted, migrated = [], 0, 0, 0, []
    expo_fixed, expo_recheck_n = [], 0
    rate_limited = False
    for raw_tk in r.zrange(ZSET_KEY, 0, -1):
        tk = _s(raw_tk).upper()
        key = META_PREFIX + tk
        meta = {_s(k): _s(v) for k, v in (r.hgetall(key) or {}).items()}
        sector = meta.get('sector')

        # ── F-2 : exposition classee avant le 14/10/2026 sans verification (defaut ['US'], ou ['DE'] d'origine
        # inconnue, addendum 63). Profil yFinance en cache d'abord (pays declare, aucun appel) ; sans profil, une
        # action ou un ETF est reverifie sur yFinance dans le budget d'appels du passage.
        expo_recheck = False
        if legacy_unverified_exposure(meta):
            profile = redis_get(f'ticker:profile:{tk}')
            fund = (profile or {}).get('fundamentals') if isinstance(profile, dict) else None
            decided = exposure_from_profile(tk, meta.get('asset_class') or '', fund)
            if decided:
                expo, status = decided
                old_expo = meta.get('country_expo')
                r.hset(key, mapping={'country_expo': json.dumps(expo), 'expo_status': status})
                meta.update(country_expo=json.dumps(expo), expo_status=status)
                if json.dumps(expo) != old_expo:
                    expo_fixed.append(f"{tk}:{','.join(expo) or status}")
            else:
                expo_recheck = True
                expo_recheck_n += 1

        # ── Migration de taxonomie (v2 : secteur 'tech') ──────────────────
        # Seuls les secteurs automatiques 'semi' (Technology), 'agri' (Consumer
        # Defensive) et 'other' (fonds sectoriels) peuvent changer ; jamais un
        # classement manuel. Profil yFinance en cache d'abord (pas d'appel).
        if (sector and meta.get('classification_source') in ('yfinance_auto', 'heuristic')
                and meta.get('taxonomy_v') != str(TAXONOMY_VERSION)):
            if sector not in ('semi', 'agri', 'other'):
                r.hset(key, 'taxonomy_v', str(TAXONOMY_VERSION))
                continue
            info = None
            if tk in _ETF_SECTOR:
                info = {'quoteType': 'ETF'}
            else:
                profile = redis_get(f'ticker:profile:{tk}')
                fund = (profile or {}).get('fundamentals') if isinstance(profile, dict) else None
                if isinstance(fund, dict) and (fund.get('sector') or fund.get('industry')):
                    info = {'quoteType': fund.get('quote_type') or 'EQUITY',
                            'sector': fund.get('sector') or '', 'industry': fund.get('industry') or ''}
                elif not rate_limited and attempts < limit and may_call('yfinance'):
                    attempts += 1
                    if attempts > 1:
                        time.sleep(1.0)
                    try:
                        info = yf.Ticker(tk).info or {}
                    except Exception as e:
                        if '429' in str(e) or 'Too Many Requests' in str(e):
                            rate_limited = True
                        info = {}
            if not info or not info.get('quoteType'):
                pending += 1
                continue
            new_sector = classify_ticker(tk, yf_info=info)['sector']
            if new_sector and new_sector != 'other' and new_sector != sector:
                r.hset(key, 'sector', new_sector)
                migrated.append(f'{tk}:{sector}->{new_sector}')
                sector = new_sector
            r.hset(key, 'taxonomy_v', str(TAXONOMY_VERSION))
            # Un 'other' restant sera re-verifie par le passage normal un autre jour
            # (pas de second appel yFinance pour le meme ticker dans ce run)
            continue

        # 'other' d'une action = a reclasser s'il n'a jamais ete verifie sur yFinance,
        # ou s'il date de > 7 j (la taxonomie du classifier a pu s'enrichir depuis).
        # Forex/indices/crypto : 'other' est legitime.
        stale = (meta.get('classified_at') or '') < week_ago
        never_checked = (sector == 'other'
                         and (meta.get('classification_source') != 'yfinance_auto' or stale)
                         and meta.get('asset_class') not in ('forex', 'equity_index', 'crypto')
                         and not tk.startswith('^') and not tk.endswith(('=X', '=F')))
        if sector and not never_checked and not expo_recheck:
            continue
        # yFinance muet recemment (delisting, symbole inconnu) : pas avant 7 jours
        if (meta.get('classify_failed_at') or '') > week_ago:
            continue
        if rate_limited or attempts >= limit or not may_call('yfinance'):
            pending += 1
            continue
        attempts += 1
        if attempts > 1:
            time.sleep(1.0)
        try:
            info = yf.Ticker(tk).info or {}
        except Exception as e:
            if '429' in str(e) or 'Too Many Requests' in str(e):
                logger.warning("[TICKER] classify: yFinance rate-limit (429) — arret du run")
                rate_limited = True
                pending += 1
                continue
            logger.warning(f"[TICKER] classify {tk}: info indisponible ({e})")
            info = {}
        cls = classify_ticker(tk, yf_info=info)
        if not info.get('quoteType'):
            # yFinance muet : on retentera dans 7 jours plutot que figer 'other'
            r.hset(key, 'classify_failed_at', datetime.utcnow().isoformat())
            muted += 1
            continue
        # Re-verification d'un 'other' (hors manuel) : les champs derives du meme
        # .info (classe, pays, devise) sont mis a jour avec le secteur, sinon une
        # premiere classification a vide (expo ['US'], USD) restait figee.
        refreshable = {'sector', 'asset_class', 'country_expo', 'ccy', 'inertia_layer'}
        overwritable = {'classified_at', 'classification_source', 'expo_status'}
        if never_checked and meta.get('classification_source') != 'manual':
            overwritable |= refreshable
        elif expo_recheck:
            overwritable |= {'country_expo'}           # F-2 : l'exposition seule, le reste est deja classe
        for field, value in cls.items():
            if meta.get(field) and field not in overwritable:
                continue
            r.hset(key, field, json.dumps(value) if isinstance(value, list) else str(value))
        r.hdel(key, 'classify_failed_at')
        long_name = info.get('longName') or info.get('shortName')
        if long_name and (meta.get('name') or tk).upper() == tk:
            r.hset(key, 'name', long_name)
        classified.append(f"{tk}:{cls.get('sector')}")

    logger.info(f"[TICKER] Classification registre: {len(classified)} classes, {muted} muets, "
                f"{len(migrated)} migres (taxonomie v{TAXONOMY_VERSION}), "
                f"{pending} en attente ({attempts} appels) -> {classified} {migrated}")
    if expo_fixed or expo_recheck_n:
        logger.info(f"[TICKER] Exposition ancienne verifiee : {expo_fixed} ; {expo_recheck_n} a reverifier")
    coverage = None
    try:
        from Flask.modules.economic.services.ticker_registry import publish_exposure_coverage
        coverage = publish_exposure_coverage(r)
    except Exception as e:
        logger.warning(f"[TICKER] Couverture des expositions : {e}")
    return {'success': True, 'classified': classified, 'migrated': migrated, 'pending': pending,
            'muted': muted, 'attempts': attempts, 'rate_limited': rate_limited,
            'expo_fixed': expo_fixed, 'expo_recheck': expo_recheck_n, 'expo_coverage': coverage}


@celery_app.task(name='Flask.tasks.ticker_tasks.refresh_watched_tickers',
                 soft_time_limit=240, time_limit=300, queue='data')
def refresh_watched_tickers():
    """Rafraichit les prix des tickers actifs du registre (hors batch yFinance)."""
    try:
        import yfinance as yf
        from Flask.utils.redis_cache import redis_conn
        from Flask.modules.economic.services.ticker_registry import (
            get_active_tickers, set_ticker_refreshed, store_yf_price, yf_price_cache_key
        )
        from Flask.modules.economic.services.yf_last_bar import bar_date, newest

        active = get_active_tickers(max_age_days=30)
        if not active:
            return {'success': True, 'refreshed': 0, 'reason': 'no_active_tickers'}

        tickers_to_refresh = [t['ticker'] for t in active if t.get('status') == 'active']
        if not tickers_to_refresh:
            return {'success': True, 'refreshed': 0, 'reason': 'no_active_status'}

        r = redis_conn()
        fresh_tickers = []
        for t in tickers_to_refresh:
            if r:
                ttl = r.ttl(yf_price_cache_key(t))
                if ttl and ttl > 600:
                    continue
            fresh_tickers.append(t)

        if not fresh_tickers:
            return {'success': True, 'refreshed': 0, 'reason': 'all_cached'}

        batch_size = 50
        total_refreshed = 0

        for i in range(0, len(fresh_tickers), batch_size):
            batch = fresh_tickers[i:i + batch_size]
            symbols_str = ' '.join(batch)

            # Vérification du quota yfinance avant chaque batch
            if not may_call('yfinance'):
                logger.warning("[TICKER] Refresh interrompu : quota yfinance épuisé")
                break

            try:
                data = yf.download(symbols_str, period='2d', progress=False, threads=True)
                if data.empty:
                    continue

                for sym in batch:
                    try:
                        if len(batch) == 1:
                            close_col = data['Close']
                        else:
                            if sym not in data['Close'].columns:
                                continue
                            close_col = data['Close'][sym]

                        close_col = close_col.dropna()
                        if close_col.empty:
                            continue

                        price = float(close_col.iloc[-1])
                        prev = float(close_col.iloc[-2]) if len(close_col) > 1 else price
                        change = round((price - prev) / prev * 100, 2) if prev else 0
                        # Jamais de retour a une seance plus ancienne (voir yf_last_bar)
                        as_of, price, change = newest(sym, bar_date(close_col), price, change)

                        matching = [t for t in active if t['ticker'] == sym]
                        name = matching[0]['name'] if matching else sym

                        price_data = {
                            'success': True,
                            'symbol': sym,
                            'name': name,
                            'current_price': price,
                            'change_percent': change,
                            'as_of': as_of,
                            'trend': 'up' if change > 0 else ('down' if change < 0 else 'stable'),
                            'timestamp': datetime.utcnow().isoformat(),
                            'source': 'Yahoo Finance',
                            'data_source': {
                                'type': 'real_api',
                                'api': 'Yahoo Finance (yfinance)',
                                'symbol': sym,
                                'confidence': 'high',
                                'last_update': datetime.utcnow().isoformat(),
                            }
                        }
                        store_yf_price(sym, price_data, ttl=1800)
                        set_ticker_refreshed(sym)
                        total_refreshed += 1
                    except Exception as e:
                        logger.warning(f"[TICKER] Refresh {sym} skip: {e}")
            except Exception as e:
                logger.warning(f"[TICKER] Batch download failed: {e}")

        logger.info(f"[TICKER] Refresh termine: {total_refreshed}/{len(fresh_tickers)} tickers")
        return {'success': True, 'refreshed': total_refreshed, 'total': len(fresh_tickers)}

    except Exception as e:
        logger.error(f"[TICKER] Refresh ERREUR: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.ticker_tasks.refresh_sec_catalogue',
                 soft_time_limit=240, time_limit=300, queue='data')
def refresh_sec_catalogue():
    """Met à jour le catalogue des tickers de la SEC (recherche de l'Investo-Meter et de l'Explorateur) : un ticker
    introduit en bourse après le dernier téléchargement n'était pas trouvable (addendum 121). Échec explicite,
    fichier en place gardé (ticker_catalogue.refresh_catalogue)."""
    from Flask.modules.economic.services.ticker_catalogue import refresh_catalogue
    result = refresh_catalogue()
    if result.get('success') and result.get('uncompared'):
        logger.info(f"[TICKER] Catalogue SEC : {result['count']} tickers, "
                    f"changements inconnus ({result['uncompared']})")
    elif result.get('success'):
        logger.info(f"[TICKER] Catalogue SEC : {result['count']} tickers, {result['added_count']} nouveaux "
                    f"({', '.join(result['added'][:20])}), {result['removed_count']} retirés")
    else:
        logger.warning(f"[TICKER] Catalogue SEC non mis à jour : {result.get('reason')}")
    return result
