"""
Trade-Bot P0 — Routes API (super-admin only).
Mode fantome : aucun ordre reel, consultation et simulation uniquement.
"""

import json
import logging
from datetime import datetime
from functools import wraps

from flask import Blueprint, jsonify, request, render_template

from Flask.context import AppContext
from Flask.utils.access import public_rate_limit
from .signal_aggregator import SignalAggregator
from .context_builder import ContextBuilder
from .meta_analyst import MetaAnalyst
from .config import GHOST_MODE, RISK_PROFILES, get_tracked_assets

logger = logging.getLogger(__name__)


# Routes publiques (A05, plan T3 du 15/10/2026) : au plus 20 requetes par minute et par adresse IP, ensemble
PUBLIC_RATE_LIMIT = 20


def _require_superadmin(f):
    """Decorateur : acces super-admin uniquement."""
    @wraps(f)
    def decorated(*args, **kwargs):
        try:
            from flask_login import current_user
            if current_user.is_authenticated and getattr(current_user, 'is_superadmin', False):
                return f(*args, **kwargs)
        except Exception:
            pass
        return jsonify({'error': 'Super-admin access required'}), 403
    return decorated


def _get_redis():
    """Obtient une connexion Redis."""
    try:
        from Flask.utils.redis_cache import redis_conn
        return redis_conn()
    except Exception:
        return None


def _pg_cursor(statement_timeout_ms=None):
    """Curseur PostgreSQL du pool du Trade-Bot : 5 s pour se connecter, 5 s par requete (plus pour les exports)."""
    from . import pg
    return pg.cursor(statement_timeout_ms=statement_timeout_ms or pg.STATEMENT_TIMEOUT_MS)


def daily_equity(raw_points) -> dict:
    """Points de la courbe (liste Redis, plus recent en tete) -> une valeur par jour UTC, la derniere du jour."""
    from .quotes import to_utc
    by_day = {}
    for raw in reversed(list(raw_points or [])):
        try:
            p = json.loads(raw)
            ts = to_utc(p.get('timestamp'))
            value = float(p['total_value'])
        except (TypeError, ValueError, KeyError):
            continue
        if ts is not None:
            by_day[ts.date().isoformat()] = value
    curve = [{'timestamp': day, 'total_value': round(value, 2)} for day, value in sorted(by_day.items())]
    return {'equity_curve': curve, 'count': len(curve), 'resolution': 'day'}


def create_tradebot_blueprint(ctx: AppContext, aggregator: SignalAggregator,
                               context_builder: ContextBuilder,
                               meta_analyst: MetaAnalyst) -> Blueprint:
    bp = Blueprint('tradebot', __name__, url_prefix='/tradebot')

    # ── Dashboard HTML (super-admin) ────────────────────────────────────
    @bp.route('/')
    @_require_superadmin
    def dashboard():
        return render_template('tradebot_dashboard.html')

    # ── Page publique performances ───────────────────────────────────────
    @bp.route('/performances')
    def public_performances():
        return render_template('tradebot_public.html')

    # ── Mesure (arbitrage 2026-10-01) ────────────────────────────────────
    def _metrics_summary():
        from Flask.tasks.tradebot_tasks import get_metrics_summary
        db = ctx.get_component('db_manager')
        if not db:
            raise RuntimeError('db_manager indisponible')
        return get_metrics_summary(db, _get_redis())

    @bp.route('/api/metrics', methods=['GET'])
    @_require_superadmin
    def api_metrics():
        """Synthese complete : trades, courbe de valeur, paris, abstentions,
        part LLM (totale, 14 jours, moteur en service)."""
        try:
            return jsonify(_metrics_summary())
        except Exception as e:
            logger.error("[TRADEBOT] api_metrics: %s", e, exc_info=True)
            return jsonify({'error': 'Metriques indisponibles'}), 500

    # ── v2.2 A1 : inertie mesuree et modele organisationnel (observation) ──
    @bp.route('/api/inertia', methods=['GET'])
    @_require_superadmin
    def api_inertia():
        """Couche declaree, mesuree, retenue et effective de chaque actif ; place dans l'organisation ; epinglages."""
        rc = _get_redis()
        if not rc:
            return jsonify({'error': 'Redis indisponible'}), 503
        try:
            from .inertia_runner import dashboard_payload
            return jsonify(dashboard_payload(rc, get_tracked_assets()))
        except Exception as e:
            logger.error("[TRADEBOT] api_inertia: %s", e, exc_info=True)
            return jsonify({'error': 'Inertie indisponible'}), 500

    @bp.route('/api/organisation/flows', methods=['GET'])
    @_require_superadmin
    def api_organisation_flows():
        """Sens des flux du systeme depuis 1999 (serie hebdomadaire, regime, H1, episodes d'inversion)."""
        rc = _get_redis()
        if not rc:
            return jsonify({'error': 'Redis indisponible'}), 503
        from .inertia_runner import KEY_FLOWS
        from .utils import safe_json
        flows = safe_json(rc.get(KEY_FLOWS))
        if not isinstance(flows, dict):
            return jsonify({'error': 'Sens des flux pas encore calcule (tache quotidienne de 1 h 40 UTC)'}), 404
        return jsonify(flows)

    @bp.route('/api/omega/bulletin', methods=['GET'])
    @_require_superadmin
    def api_omega_bulletin():
        """Bulletin d'OMEGA (S2) : appreciations notees a l'horizon de chaque actif, verdict du critere par couche,
        contrefactuel sans OMEGA. Calcule chaque dimanche (geopol.tradebot.omega_bulletin)."""
        rc = _get_redis()
        if not rc:
            return jsonify({'error': 'Redis indisponible'}), 503
        from .omega_bulletin import MIN_CALLS, PROTOCOL_DATE, VERDICTS
        from .omega_bulletin_runner import KEY
        from .utils import safe_json
        data = safe_json(rc.get(KEY))
        if not isinstance(data, dict):
            return jsonify({'error': "Bulletin pas encore calcule (chaque dimanche a 4 h 20 UTC)",
                            'protocol': {'date': PROTOCOL_DATE, 'min_calls': MIN_CALLS}, 'verdicts': VERDICTS}), 404
        return jsonify(dict(data, verdicts=VERDICTS))

    @bp.route('/api/inertia/pin', methods=['POST'])
    @_require_superadmin
    def api_inertia_pin():
        """Epingle a la main la couche d'un actif ({asset_id, layer: fast|medium|slow|null, note}). Journalise."""
        if not request.is_json:
            return jsonify({'error': 'JSON attendu'}), 415
        body = request.get_json(silent=True) or {}
        asset_id = str(body.get('asset_id') or '')
        layer = body.get('layer')
        if asset_id not in get_tracked_assets():
            return jsonify({'error': 'Actif inconnu'}), 400
        from .inertia import LAYER_ORDER
        if layer is not None and layer not in LAYER_ORDER:
            return jsonify({'error': 'Couche inconnue'}), 400
        rc = _get_redis()
        if not rc:
            return jsonify({'error': 'Redis indisponible'}), 503
        from flask_login import current_user
        from .inertia_runner import set_pin
        entry = set_pin(rc, asset_id, layer, author=getattr(current_user, 'username', '') or '',
                        note=str(body.get('note') or ''))
        return jsonify({'ok': True, 'entry': entry})

    # ── Profils de capacité des deux carnets (addendum 105) ──
    @bp.route('/api/profile', methods=['GET'])
    @_require_superadmin
    def api_profile():
        """Profil en vigueur, profils possibles, et vague de marché publiée en observation (market_wave.py)."""
        from . import profiles
        from .market_wave import REDIS_KEY as WAVE_KEY
        rc = _get_redis()
        wave = None
        if rc:
            try:
                raw = rc.get(WAVE_KEY)
                wave = json.loads(raw) if raw else None
            except Exception as e:
                logger.warning("[TRADEBOT] Vague illisible : %s", e)
        return jsonify({'state': profiles.read(rc), 'profiles': profiles.PROFILES, 'waves': list(profiles.ALLOWED_WAVES),
                        'min_sr_ratio': profiles.MIN_SR_RATIO, 'market_wave': wave})

    @bp.route('/api/profile', methods=['POST'])
    @_require_superadmin
    def api_profile_set():
        """Bascule de profil ({profile, wave si offensif, note}) : les deux carnets, de la même façon. Journalisée
        (tradebot_audit_log, profile_switch) avec l'auteur, l'heure et le profil quitté."""
        if not request.is_json:
            return jsonify({'error': 'JSON attendu'}), 415
        body = request.get_json(silent=True) or {}
        rc = _get_redis()
        if not rc:
            return jsonify({'error': 'Redis indisponible'}), 503
        from flask_login import current_user
        from . import profiles
        from .watchlist_manager import _persist_audit
        author = getattr(current_user, 'username', '') or ''
        before = profiles.read(rc)
        try:
            state = profiles.write(rc, str(body.get('profile') or ''), body.get('wave'), author)
        except ValueError as e:
            return jsonify({'error': str(e)}), 400
        _persist_audit('profile_switch', '', state['profile'].upper(), {
            'profile': state['profile'], 'wave': state['wave'], 'set_at': state['set_at'], 'author': author,
            'note': str(body.get('note') or '')[:200], 'previous': {k: before.get(k) for k in ('profile', 'wave')}})
        return jsonify({'ok': True, 'state': dict(state, status='regle')})

    # ── F-1 : recherches de l'Investo-Meter, quarantaine puis candidates (arbitrage du 15/10/2026) ──
    @bp.route('/api/registry/candidates', methods=['GET'])
    @_require_superadmin
    def api_registry_candidates():
        """Recherches de l'Investo-Meter par etat (eligibles, incompletes, en quarantaine) et inscriptions manuelles sans
        classification manuelle, a revoir. Aucune n'est evaluee par le Trade-Bot avant validation."""
        from Flask.modules.economic.services.ticker_registry import manual_entries_to_review, search_candidates
        data = search_candidates()
        if data.get('error'):
            return jsonify(data), 503
        data['manual_to_review'] = manual_entries_to_review()
        return jsonify(data)

    @bp.route('/api/registry/candidates/<action>', methods=['POST'])
    @_require_superadmin
    def api_registry_candidate_action(action):
        """Valide (entree dans l'univers du Trade-Bot) ou ecarte une recherche : {ticker, note}. Journalise."""
        if action not in ('validate', 'reject'):
            return jsonify({'error': 'Action inconnue'}), 404
        if not request.is_json:
            return jsonify({'error': 'JSON attendu'}), 415
        body = request.get_json(silent=True) or {}
        ticker = str(body.get('ticker') or '').strip().upper()[:16]
        note = str(body.get('note') or '')[:200]
        if not ticker:
            return jsonify({'error': 'Ticker manquant'}), 400
        from flask_login import current_user
        from Flask.modules.economic.services import ticker_registry
        from . import config as _config
        from .watchlist_manager import _persist_audit
        author = getattr(current_user, 'username', '') or ''
        handler = ticker_registry.validate_candidate if action == 'validate' else ticker_registry.reject_candidate
        result = handler(ticker, author=author, note=note)
        if not result.get('success'):
            return jsonify(result), 409
        if result.get('already_rejected'):
            return jsonify(result)                  # rien n'a changé : pas de second événement au journal
        _persist_audit('registry', ticker, action.upper(), {'author': author, 'note': note,
                                                            'first_source': result.get('first_source')})
        _config._registry_cache['ts'] = 0           # l'univers du bot se relit au prochain scan de ce processus
        return jsonify(result)

    @bp.route('/api/v2/status', methods=['GET'])
    @_require_superadmin
    def api_v2_status():
        """Moteur v2 : periode fantome, criteres de bascule, strates, angles morts."""
        try:
            return jsonify(_v2_status())
        except Exception as e:
            logger.error("[TRADEBOT] api_v2_status: %s", e, exc_info=True)
            return jsonify({'error': 'Statut v2 indisponible'}), 500

    def _v2_status():
        from datetime import date, timedelta
        from Flask.tasks.tradebot_tasks import get_metrics_summary
        from .config import TRADEBOT_ENGINE, V2_SWITCH_CRITERIA
        from .engine_v2 import ENGINE_V2_VERSION, OMEGA_WEIGHT, V2_THRESHOLDS
        from .portfolio_manager import PortfolioManager

        db = ctx.get_component('db_manager')
        rc = _get_redis()
        book = 'main' if TRADEBOT_ENGINE == 'v2' else 'v2'
        summary = get_metrics_summary(db, rc, book)
        current = (summary.get('current_engine') or {}).get('decisions') or {}

        rows = db.execute_query(
            "SELECT MIN(created_at) AS first FROM tradebot_recommendations WHERE engine_version = %s",
            (ENGINE_V2_VERSION,))
        first = rows[0]['first'] if rows else None
        trading_days = 0
        if first:
            d = first.date()
            while d <= date.today():
                trading_days += d.weekday() < 5
                d += timedelta(days=1)

        # Archive des lectures brutes : sert a juger les appreciations du moteur
        archive = {'observations': 0, 'since': None}
        try:
            arows = db.execute_query(
                "SELECT COUNT(*) AS n, MIN(observed_at) AS since FROM tradebot_v2_observations")
            if arows:
                archive = {'observations': arows[0]['n'],
                           'since': arows[0]['since'].isoformat() if arows[0]['since'] else None}
        except Exception:
            pass

        by_action = current.get('by_action') or {}
        crit = V2_SWITCH_CRITERIA
        criteria = [
            {'label': f"{crit['shadow_trading_days']} jours de bourse en mode fantome",
             'value': trading_days, 'ok': trading_days >= crit['shadow_trading_days']},
            {'label': f"Part LLM au plus {crit['max_llm_share_pct']:.0f} %",
             'value': current.get('llm_share_pct'),
             'ok': current.get('llm_share_pct') is not None
             and current['llm_share_pct'] <= crit['max_llm_share_pct']},
            {'label': f"Decisions avec prix au moins {crit['min_priced_pct']:.0f} %",
             'value': current.get('priced_pct'),
             'ok': current.get('priced_pct') is not None
             and current['priced_pct'] >= crit['min_priced_pct']},
            {'label': f"Au moins {crit['min_decisions']} decisions",
             'value': current.get('decisions', 0),
             'ok': current.get('decisions', 0) >= crit['min_decisions']},
            {'label': 'Paris dans les deux sens (BUY et SELL)',
             'value': f"{by_action.get('BUY', 0)} BUY / {by_action.get('SELL', 0)} SELL",
             'ok': by_action.get('BUY', 0) > 0 and by_action.get('SELL', 0) > 0},
        ]

        strata, blind = {'A': 0, 'B': 0, 'C': 0}, []
        top = []
        omega_states = {}                         # v2.2 : etat de l'appreciation OMEGA par actif au dernier scan
        scan_raw = rc.get('tradebot:last_scan') if rc else None
        if scan_raw:
            scan = json.loads(scan_raw)
            for aid, a in (scan.get('assets') or {}).items():
                v2 = a.get('v2') or {}
                if v2.get('stratum') in strata:
                    strata[v2['stratum']] += 1
                if v2:
                    omega_states[v2.get('omega_status') or 'absent'] = omega_states.get(v2.get('omega_status') or 'absent', 0) + 1
                    top.append({'asset_id': aid, 'label': a.get('label'), 'conviction': v2.get('conviction'),
                                'stratum': v2.get('stratum'), 'action': v2.get('action'),
                                'layers': v2.get('layers'),
                                # v2.2 : lecture instantanee, tables, OMEGA, rythme, organisation, ignorance
                                'raw': v2.get('raw'), 'tables': v2.get('tables'), 'omega': v2.get('omega'),
                                'omega_status': v2.get('omega_status'), 'degraded': v2.get('degraded'),
                                'coherence': v2.get('coherence'), 'ignorance': v2.get('ignorance'),
                                'layer': v2.get('layer'), 'sessions': v2.get('sessions'), 'reason': v2.get('reason')})
            blind = scan.get('v2_blind_spots') or []
        top.sort(key=lambda x: -abs(x.get('conviction') or 0))

        pm = PortfolioManager(db, book)
        state = pm.get_state()
        positions = pm.get_open_positions()
        for p in positions:
            for k in ('opened_at', 'last_mark_at', 'closed_at'):
                if p.get(k) and hasattr(p[k], 'isoformat'):
                    p[k] = p[k].isoformat()
        for k in ('updated_at', 'cb_activated_at'):
            if state.get(k) and hasattr(state[k], 'isoformat'):
                state[k] = state[k].isoformat()
        return {
            'engine': TRADEBOT_ENGINE,
            'v2_version': ENGINE_V2_VERSION,
            'book': book,
            'shadow_since': first.isoformat() if first else None,
            'trading_days': trading_days,
            'criteria': criteria,
            'ready_to_switch': all(c['ok'] for c in criteria),
            'omega_states': omega_states,
            'omega_weight': OMEGA_WEIGHT,
            'decisions': current,
            'trades': (summary.get('current_engine') or {}).get('trades'),
            'portfolio': state,
            'positions': positions,
            'strata': strata,
            'top_convictions': top[:12],
            'blind_spots': blind,
            'archive': archive,
            'thresholds': V2_THRESHOLDS,
        }

    # ── API publique : stats agregees (aucune donnee sensible) ───────────
    @bp.route('/api/public/stats', methods=['GET'])
    @public_rate_limit('tradebot_public', PUBLIC_RATE_LIMIT, 60)
    def api_public_stats():
        """Metriques agregees du Trade-Bot pour la page publique.

        Methodologie §5.7 : seules des metriques agregees sont publiees ; aucune
        position, aucun point d'entree ou de sortie, aucun signal individuel.
        Le taux de reussite porte sur les trades clos : un HOLD dont le prix
        reste stable est une abstention, evaluee a part, pas un gain.
        """
        rc = _get_redis()
        stats = {
            'ghost_mode': True,
            'assets_count': 0,
            'total_decisions': 0,
            'decisions_by_action': {},
            'active_since': None,
            'last_scan': None,
            'trades': None,
            'equity': None,
            'directional_calls': None,
            'abstentions': None,
            'llm_share_14d_pct': None,
            'win_rate': None,
        }

        try:
            with _pg_cursor() as cur:
                cur.execute("""
                    SELECT action, COUNT(*) AS cnt, MIN(created_at) AS first
                    FROM tradebot_recommendations
                    WHERE COALESCE(book, 'main') = 'main'
                    GROUP BY action
                """)
                rows = cur.fetchall()
                stats['decisions_by_action'] = {r['action']: r['cnt'] for r in rows}
                stats['total_decisions'] = sum(r['cnt'] for r in rows)
                firsts = [r['first'] for r in rows if r['first']]
                if firsts:
                    stats['active_since'] = min(firsts).strftime('%Y-%m-%d')
        except Exception as e:
            logger.error("[TRADEBOT] Public stats error: %s", e)

        try:
            summary = _metrics_summary()
            trades = summary.get('trades') or {}
            stats['trades'] = {k: trades.get(k) for k in (
                'closed_trades', 'wins', 'losses', 'win_rate_pct', 'expectancy',
                'expectancy_pct', 'profit_factor', 'total_pnl', 'avg_holding_days')}
            stats['equity'] = summary.get('equity')
            decisions = summary.get('decisions') or {}
            stats['directional_calls'] = decisions.get('directional_calls')
            stats['abstentions'] = decisions.get('abstentions')
            stats['llm_share_14d_pct'] = (summary.get('decisions_14d') or {}).get('llm_share_pct')
            stats['win_rate'] = trades.get('win_rate_pct')
        except Exception as e:
            logger.error("[TRADEBOT] Public metrics error: %s", e)

        # Redis : nombre d'actifs + dernier scan
        if rc:
            try:
                from Flask.modules.economic.services.ticker_registry import ZSET_KEY
                stats['assets_count'] = rc.zcard(ZSET_KEY) or 0
            except Exception:
                pass
            scan_raw = rc.get('tradebot:last_scan')
            if scan_raw:
                if isinstance(scan_raw, bytes):
                    scan_raw = scan_raw.decode()
                try:
                    scan = json.loads(scan_raw)
                    stats['last_scan'] = scan.get('scanned_at', '')
                except Exception:
                    pass

        return jsonify(stats)

    # ── API : Scan (Flux 1) ──────────────────────────────────────────────
    @bp.route('/api/scan', methods=['GET'])
    @_require_superadmin
    def api_scan():
        """
        Lance un scan complet des signaux.
        Retourne les scores de tension par actif + triggers.
        """
        rc = _get_redis()
        if not rc:
            return jsonify({'error': 'Redis unavailable'}), 503

        try:
            cached = rc.get('tradebot:last_scan_result')
            if cached:
                if isinstance(cached, bytes):
                    cached = cached.decode('utf-8', errors='replace')
                return jsonify(json.loads(cached))
            result = aggregator.scan(rc)
            rc.setex('tradebot:last_scan_result', 60,
                     json.dumps(result, default=str, ensure_ascii=False))
            return jsonify(result)
        except Exception as e:
            logger.error("Scan error: %s", e, exc_info=True)
            return jsonify({'error': str(e)}), 500

    # ── API : Build context (Flux 2) ─────────────────────────────────────
    @bp.route('/api/context/<asset_id>', methods=['GET'])
    @_require_superadmin
    def api_context(asset_id):
        """
        Construit le dossier JSON complet pour un actif.
        Normalement declenche par un trigger du scan.
        """
        if asset_id not in get_tracked_assets():
            return jsonify({'error': f'Unknown asset: {asset_id}'}), 400

        rc = _get_redis()
        if not rc:
            return jsonify({'error': 'Redis unavailable'}), 503

        # Lire le dernier scan (cache 60s) ou scanner
        scan_result = None
        try:
            cached = rc.get('tradebot:last_scan_result')
            if cached:
                if isinstance(cached, bytes):
                    cached = cached.decode('utf-8', errors='replace')
                scan_result = json.loads(cached)
        except Exception:
            pass
        if not scan_result:
            scan_result = aggregator.scan(rc)
        trigger_data = scan_result.get('assets', {}).get(asset_id, {})

        # Tenter d'obtenir db_manager pour PostgreSQL
        db_manager = None
        try:
            db_manager = ctx.get_component('db_manager')
        except Exception:
            pass

        try:
            dossier = context_builder.build(asset_id, trigger_data, rc, db_manager)
            return jsonify(dossier)
        except Exception as e:
            logger.error("Context build error for %s: %s", asset_id, e, exc_info=True)
            return jsonify({'error': str(e)}), 500

    # ── API : Analyze (Flux 3 — convocation LLM) ────────────────────────
    @bp.route('/api/analyze/<asset_id>', methods=['POST'])
    @_require_superadmin
    def api_analyze(asset_id):
        """
        Pipeline complet : scan -> context -> LLM meta-analyse.
        Profil du LLM : celui des carnets en vigueur (profiles.LLM_PROFILE, un seul contrôle, addendum 105) ; le corps de
        la requête ne le choisit plus.
        """
        if asset_id not in get_tracked_assets():
            return jsonify({'error': f'Unknown asset: {asset_id}'}), 400

        rc = _get_redis()
        if not rc:
            return jsonify({'error': 'Redis unavailable'}), 503

        from . import profiles
        risk_profile = profiles.LLM_PROFILE[profiles.read(rc)['profile']]

        # 1. Scan
        scan_result = aggregator.scan(rc)
        trigger_data = scan_result.get('assets', {}).get(asset_id, {})

        # ═══ NOUVEAU : Decision Cache (fingerprint + lookup) ═══
        from .decision_cache import fingerprint, get_cached_decision, put_cached_decision
        fp = fingerprint(asset_id, trigger_data, risk_profile)
        cached = get_cached_decision(rc, fp)
        if cached:
            logger.info("[TRADEBOT] Decision cache HIT fp=%s asset=%s", fp[:12], asset_id)
            return jsonify({
                'analysis': cached.get('analysis'),
                'recommendation': cached.get('recommendation'),
                'cached': True,
                'fingerprint': fp[:12],
                'scan': {
                    'tension': trigger_data.get('tension'),
                    'delta': trigger_data.get('delta'),
                    'triggered': trigger_data.get('triggered'),
                    'global_stress': scan_result.get('global_stress'),
                }
            })

        # 2. Context
        db_manager = None
        try:
            db_manager = ctx.get_component('db_manager')
        except Exception:
            pass

        try:
            dossier = context_builder.build(asset_id, trigger_data, rc, db_manager)
        except Exception as e:
            return jsonify({'error': f'Context build failed: {e}'}), 500

        # 3. LLM Meta-Analyse
        try:
            analysis = meta_analyst.analyze(dossier, risk_profile)
            scan_summary = {
                'tension': trigger_data.get('tension'),
                'delta': trigger_data.get('delta'),
                'triggered': trigger_data.get('triggered'),
                'global_stress': scan_result.get('global_stress'),
            }
            analysis['scan'] = scan_summary

            # 4. Enregistrer la recommandation en async (PostgreSQL)
            if analysis.get('recommendation'):
                try:
                    from Flask.tasks.tradebot_tasks import record_recommendation
                    record_recommendation.delay(
                        asset_id, scan_summary, analysis
                    )
                except Exception as rec_err:
                    logger.warning("Record recommendation async failed: %s", rec_err)

            # ═══ NOUVEAU : Stocker en cache décision ═══
            try:
                layer = trigger_data.get('layer', 'medium')
                put_cached_decision(rc, fp, analysis, layer=layer)
                logger.info("[TRADEBOT] Decision cache PUT fp=%s asset=%s layer=%s", fp[:12], asset_id, layer)
            except Exception as e:
                logger.warning("[TRADEBOT] Decision cache PUT failed: %s", e)

            return jsonify(analysis)
        except Exception as e:
            logger.error("Analysis error for %s: %s", asset_id, e, exc_info=True)
            return jsonify({'error': str(e)}), 500

    # ── API : Status / Config ────────────────────────────────────────────
    @bp.route('/api/status', methods=['GET'])
    @_require_superadmin
    def api_status():
        """Etat du module Trade-Bot."""
        rc = _get_redis()
        redis_ok = rc is not None

        # Verifier la sante des cles Redis critiques
        redis_health = {}
        if rc:
            from .config import REDIS_KEYS
            for name, key in REDIS_KEYS.items():
                try:
                    exists = rc.exists(key)
                    ttl = rc.ttl(key) if exists else -2
                    redis_health[name] = {
                        'exists': bool(exists),
                        'ttl': ttl,
                    }
                except Exception:
                    redis_health[name] = {'exists': False, 'ttl': -2}

        alive = sum(1 for v in redis_health.values() if v.get('exists'))
        total = len(redis_health)

        return jsonify({
            'module': 'Trade-Bot P0',
            'ghost_mode': GHOST_MODE,
            'redis_connected': redis_ok,
            'redis_keys_alive': f'{alive}/{total}',
            'redis_health': redis_health,
            'tracked_assets': list(get_tracked_assets().keys()),
            'risk_profiles': list(RISK_PROFILES.keys()),
            'last_scan': aggregator._last_scan_at,
        })

    # ── API : Historique des recommandations ────────────────────────────
    @bp.route('/api/history', methods=['GET'])
    @_require_superadmin
    def api_history():
        """
        Historique des recommandations LLM (PostgreSQL).
        Query params: asset_id, limit (default 20), action
        """
        db_manager = None
        try:
            db_manager = ctx.get_component('db_manager')
        except Exception:
            pass

        if not db_manager:
            return jsonify({'error': 'Database unavailable'}), 503

        asset_filter = request.args.get('asset_id')
        action_filter = request.args.get('action')
        book_filter = request.args.get('book', 'main')
        limit = min(int(request.args.get('limit', 20)), 100)

        query = """
            SELECT id, asset_id, action, confidence, confidence_status,
                   watch_reason, net_assessment, tension_score, delta,
                   risk_profile, model_used, ghost_mode, created_at,
                   recommendation_json
            FROM tradebot_recommendations
        """
        conditions = ["COALESCE(book, 'main') = %s"]
        params = [book_filter if book_filter in ('main', 'v2') else 'main']

        if asset_filter:
            conditions.append("asset_id = %s")
            params.append(asset_filter)
        if action_filter:
            conditions.append("action = %s")
            params.append(action_filter)

        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " ORDER BY created_at DESC LIMIT %s"
        params.append(limit)

        try:
            rows = db_manager.execute_query(query, tuple(params))
            results = []
            # Keys matching the SELECT order (14 columns)
            keys = ['id', 'asset_id', 'action', 'confidence', 'confidence_status',
                    'watch_reason', 'net_assessment', 'tension_score', 'delta',
                    'risk_profile', 'model_used', 'ghost_mode', 'created_at',
                    'recommendation_json']
            for row in (rows or []):
                if isinstance(row, dict):
                    r = row
                else:
                    r = dict(zip(keys, row))
                results.append({
                    'id': r.get('id'),
                    'asset_id': r.get('asset_id'),
                    'action': r.get('action'),
                    'confidence': r.get('confidence'),
                    'confidence_status': r.get('confidence_status'),
                    'watch_reason': r.get('watch_reason'),
                    'net_assessment': r.get('net_assessment'),
                    'tension_score': r.get('tension_score'),
                    'delta': r.get('delta'),
                    'risk_profile': r.get('risk_profile'),
                    'model_used': r.get('model_used'),
                    'ghost_mode': r.get('ghost_mode'),
                    'created_at': str(r.get('created_at')) if r.get('created_at') else None,
                    'recommendation': r.get('recommendation_json'),
                })
            return jsonify({'history': results, 'count': len(results)})
        except Exception as e:
            logger.error("History query error: %s", e)
            return jsonify({'error': str(e)}), 500

    # ── API : Historique des scans (Redis) ───────────────────────────────
    @bp.route('/api/scan-history', methods=['GET'])
    @_require_superadmin
    def api_scan_history():
        """Historique des scans depuis Redis (max 288 entrees = 6 jours)."""
        rc = _get_redis()
        if not rc:
            return jsonify({'error': 'Redis unavailable'}), 503

        try:
            limit = min(int(request.args.get('limit', 48)), 288)
            raw_entries = rc.lrange('tradebot:scan_history', 0, limit - 1)
            entries = []
            for raw in (raw_entries or []):
                if isinstance(raw, bytes):
                    raw = raw.decode('utf-8', errors='replace')
                try:
                    entries.append(json.loads(raw))
                except (json.JSONDecodeError, TypeError):
                    continue
            return jsonify({'history': entries, 'count': len(entries)})
        except Exception as e:
            logger.error("Scan history error: %s", e)
            return jsonify({'error': str(e)}), 500

    # ── API : Dernieres decisions autonomes ─────────────────────────────
    @bp.route('/api/decisions', methods=['GET'])
    @_require_superadmin
    def api_decisions():
        """
        Dernieres decisions autonomes (algo ou LLM) depuis Redis.
        Inclut la decision courante par actif + l'historique.
        """
        rc = _get_redis()
        if not rc:
            return jsonify({'error': 'Redis unavailable'}), 503

        # Decisions courantes par actif
        current = {}
        for asset_id in get_tracked_assets():
            raw = rc.get(f'tradebot:decision:{asset_id}')
            if raw:
                if isinstance(raw, bytes):
                    raw = raw.decode('utf-8', errors='replace')
                try:
                    current[asset_id] = json.loads(raw)
                except (json.JSONDecodeError, TypeError):
                    pass

        # Historique recent (max 200 pour pagination frontend)
        limit = min(int(request.args.get('limit', 100)), 200)
        raw_history = rc.lrange('tradebot:decision_history', 0, limit - 1)
        history = []
        for entry in (raw_history or []):
            if isinstance(entry, bytes):
                entry = entry.decode('utf-8', errors='replace')
            try:
                history.append(json.loads(entry))
            except (json.JSONDecodeError, TypeError):
                continue

        # Budget LLM du jour (via QuotaGovernor)
        from .quota_governor import QuotaGovernor
        try:
            gov = QuotaGovernor(rc)
            llm_stats = gov.get_llm_stats()
            llm_calls = llm_stats.get('calls_today', 0)
            max_calls = llm_stats.get('max_calls', 12)
        except Exception:
            llm_calls = 0
            max_calls = 12

        return jsonify({
            'current_decisions': current,
            'decision_history': history,
            'llm_budget': {
                'used_today': llm_calls,
                'max_per_day': max_calls,
                'remaining': max(0, max_calls - llm_calls),
            },
            'ghost_mode': GHOST_MODE,
        })

    # ── API : Assets list ────────────────────────────────────────────────
    @bp.route('/api/assets', methods=['GET'])
    @_require_superadmin
    def api_assets():
        """Liste des actifs suivis et leur configuration."""
        return jsonify({
            'assets': {
                k: {
                    'label': v.get('label', k),
                    'class': v.get('class', 'unknown'),
                    'tickers': v.get('tickers', [k]),
                    'correlated': v.get('correlated', []),
                }
                for k, v in get_tracked_assets().items()
            },
            'ghost_mode': GHOST_MODE,
        })

    # ── Episodes decisionnels (Axe 3) ──────────────────────────────

    @bp.route('/api/episodes')
    @_require_superadmin
    def list_episodes():
        """Episodes decisionnels : regroupement des evaluations repetees."""
        db_manager = None
        try:
            db_manager = ctx.get_component('db_manager')
        except Exception:
            pass
        if not db_manager:
            return jsonify({'error': 'Database unavailable'}), 503

        asset_filter = request.args.get('asset_id')
        open_only = request.args.get('open', 'false').lower() == 'true'
        limit = min(int(request.args.get('limit', 50)), 200)

        query = """
            SELECT id, asset_id, action, first_seen, last_seen,
                   n_evaluations, confidence_first, confidence_last,
                   confidence_min, confidence_max, confidence_trend,
                   tension_first, tension_last, watch_reason_dominant,
                   is_open, closed_by_action, closed_at
            FROM tradebot_decision_episodes
        """
        conditions = []
        params = []
        if asset_filter:
            conditions.append("asset_id = %s")
            params.append(asset_filter)
        if open_only:
            conditions.append("is_open = TRUE")
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " ORDER BY last_seen DESC LIMIT %s"
        params.append(limit)

        try:
            rows = db_manager.execute_query(query, tuple(params))
            episodes = []
            for r in rows:
                if isinstance(r, dict):
                    ep = dict(r)
                else:
                    ep = {
                        'id': r[0], 'asset_id': r[1], 'action': r[2],
                        'first_seen': r[3], 'last_seen': r[4],
                        'n_evaluations': r[5],
                        'confidence_first': r[6], 'confidence_last': r[7],
                        'confidence_min': r[8], 'confidence_max': r[9],
                        'confidence_trend': r[10],
                        'tension_first': r[11], 'tension_last': r[12],
                        'watch_reason_dominant': r[13],
                        'is_open': r[14], 'closed_by_action': r[15],
                        'closed_at': r[16],
                    }
                # Calculer la duree de l'episode
                if ep.get('first_seen') and ep.get('last_seen'):
                    try:
                        from datetime import datetime
                        fs = ep['first_seen']
                        ls = ep['last_seen']
                        if hasattr(fs, 'timestamp') and hasattr(ls, 'timestamp'):
                            duration_s = (ls - fs).total_seconds()
                            ep['duration_hours'] = round(duration_s / 3600, 1)
                        # Serialiser les datetimes
                        if hasattr(fs, 'isoformat'):
                            ep['first_seen'] = fs.isoformat()
                        if hasattr(ls, 'isoformat'):
                            ep['last_seen'] = ls.isoformat()
                        if ep.get('closed_at') and hasattr(ep['closed_at'], 'isoformat'):
                            ep['closed_at'] = ep['closed_at'].isoformat()
                    except Exception:
                        pass
                episodes.append(ep)

            # Stats resumees
            open_count = sum(1 for e in episodes if e.get('is_open'))
            closed_count = sum(1 for e in episodes if not e.get('is_open'))

            return jsonify({
                'episodes': episodes,
                'total': len(episodes),
                'open': open_count,
                'closed': closed_count,
            })
        except Exception as e:
            logger.error("[TRADEBOT] Episodes query error: %s", e)
            return jsonify({'error': str(e)}), 500

    # ── Export CSV historique decisions (tracabilite legale) ────────

    @bp.route('/api/export/decisions.csv')
    @_require_superadmin
    def export_decisions_csv():
        """Export CSV de toutes les decisions Trade-Bot (tradebot_recommendations).
        Compatible tableur (Excel, LibreOffice Calc)."""
        import csv
        import io
        from flask import Response

        days = request.args.get('days', 90, type=int)
        try:
            from .pg import EXPORT_TIMEOUT_MS
            with _pg_cursor(EXPORT_TIMEOUT_MS) as cur:
                cur.execute("""
                    SELECT id, asset_id, action, confidence, confidence_status,
                           watch_reason, net_assessment, tension_score, delta,
                           risk_profile, model_used, decision_path, ghost_mode,
                           price_at_recommendation, price_at_evaluation,
                           outcome, outcome_pct_change, outcome_evaluated_at,
                           created_at, engine_version, price_age_s,
                           COALESCE(book, 'main') AS book, conviction
                    FROM tradebot_recommendations
                    WHERE created_at >= NOW() - INTERVAL '%s days'
                    ORDER BY created_at DESC
                """, (days,))
                rows = cur.fetchall()
        except Exception as e:
            logger.error("[TRADEBOT] CSV export error: %s", e)
            return jsonify({'error': str(e)}), 500

        output = io.StringIO()
        if rows:
            writer = csv.DictWriter(output, fieldnames=rows[0].keys(),
                                    delimiter=';', quoting=csv.QUOTE_MINIMAL)
            writer.writeheader()
            for row in rows:
                clean = {}
                for k, v in row.items():
                    if hasattr(v, 'isoformat'):
                        clean[k] = v.isoformat()
                    elif v is None:
                        clean[k] = ''
                    else:
                        clean[k] = v
                writer.writerow(clean)

        today = datetime.utcnow().strftime('%Y%m%d')
        return Response(
            output.getvalue(),
            mimetype='text/csv; charset=utf-8',
            headers={
                'Content-Disposition': f'attachment; filename=tradebot_decisions_{today}.csv'
            }
        )

    @bp.route('/api/export/audit.csv')
    @_require_superadmin
    def export_audit_csv():
        """Export CSV du journal d'audit complet (tradebot_audit_log)."""
        import csv
        import io
        from flask import Response

        days = request.args.get('days', 90, type=int)
        try:
            from .pg import EXPORT_TIMEOUT_MS
            with _pg_cursor(EXPORT_TIMEOUT_MS) as cur:
                cur.execute("""
                    SELECT id, event_type, ticker, action, detail, created_at
                    FROM tradebot_audit_log
                    WHERE created_at >= NOW() - INTERVAL '%s days'
                    ORDER BY created_at DESC
                """, (days,))
                rows = cur.fetchall()
        except Exception as e:
            logger.error("[TRADEBOT] Audit CSV export error: %s", e)
            return jsonify({'error': str(e)}), 500

        output = io.StringIO()
        if rows:
            writer = csv.DictWriter(output, fieldnames=rows[0].keys(),
                                    delimiter=';', quoting=csv.QUOTE_MINIMAL)
            writer.writeheader()
            for row in rows:
                clean = {}
                for k, v in row.items():
                    if hasattr(v, 'isoformat'):
                        clean[k] = v.isoformat()
                    elif isinstance(v, dict):
                        clean[k] = json.dumps(v, default=str, ensure_ascii=False)
                    elif v is None:
                        clean[k] = ''
                    else:
                        clean[k] = v
                writer.writerow(clean)

        today = datetime.utcnow().strftime('%Y%m%d')
        return Response(
            output.getvalue(),
            mimetype='text/csv; charset=utf-8',
            headers={
                'Content-Disposition': f'attachment; filename=tradebot_audit_{today}.csv'
            }
        )

    # ── Phase E : Portefeuille virtuel ────────────────────────────────

    @bp.route('/api/portfolio')
    @_require_superadmin
    def api_portfolio():
        """Etat du portefeuille : cash, total_value, drawdown, positions ouvertes."""
        try:
            from .portfolio_manager import PortfolioManager
            db = ctx.get_component('db_manager')
            if not db:
                return jsonify({'error': 'db_manager indisponible'}), 500
            pm = PortfolioManager(db)
            state = pm.get_state()
            positions = pm.get_open_positions()
            # Calculer PnL latent pour chaque position
            rc = _get_redis()
            for pos in positions:
                mark = pos.get('last_mark_price') or pos.get('entry_price', 0)
                entry = pos.get('entry_price', 0)
                qty = pos.get('quantity', 0)
                if pos.get('action') == 'BUY':
                    pos['pnl_latent'] = (mark - entry) * qty
                else:
                    pos['pnl_latent'] = (entry - mark) * qty
                if pos.get('position_value'):
                    pos['pnl_latent_pct'] = (pos['pnl_latent'] / pos['position_value']) * 100
                else:
                    pos['pnl_latent_pct'] = 0
                # Serialiser datetimes
                for k in ('opened_at', 'last_mark_at'):
                    if pos.get(k) and hasattr(pos[k], 'isoformat'):
                        pos[k] = pos[k].isoformat()
            # Serialiser datetimes dans state
            for k in ('updated_at', 'cb_activated_at'):
                if state.get(k) and hasattr(state[k], 'isoformat'):
                    state[k] = state[k].isoformat()
            from .config import COST_MODEL
            from .costs import describe
            from .portfolio_manager import mark_status_key
            from .utils import safe_json
            mark_status = safe_json(rc.get(mark_status_key('main'))) if rc else None
            return jsonify({'portfolio': state, 'positions': positions, 'cost_basis': describe(COST_MODEL),
                            'mark_status': mark_status if isinstance(mark_status, dict) else None})
        except Exception as e:
            logger.error("[TRADEBOT] api_portfolio: %s", e, exc_info=True)
            return jsonify({'error': str(e)}), 500

    @bp.route('/api/trades')
    @_require_superadmin
    def api_trades():
        """Historique de tous les trades (ouvertes et fermees)."""
        try:
            from .portfolio_manager import PortfolioManager
            db = ctx.get_component('db_manager')
            if not db:
                return jsonify({'error': 'db_manager indisponible'}), 500
            pm = PortfolioManager(db)
            limit = request.args.get('limit', 50, type=int)
            trades = pm.get_trade_history(limit=min(limit, 200))
            for t in trades:
                for k in ('opened_at', 'closed_at', 'last_mark_at'):
                    if t.get(k) and hasattr(t[k], 'isoformat'):
                        t[k] = t[k].isoformat()
            return jsonify({'trades': trades, 'count': len(trades)})
        except Exception as e:
            logger.error("[TRADEBOT] api_trades: %s", e, exc_info=True)
            return jsonify({'error': str(e)}), 500

    @bp.route('/api/equity-curve')
    @_require_superadmin
    def api_equity_curve():
        """Historique total_value pour graphe equity curve (Redis list)."""
        try:
            rc = _get_redis()
            if not rc:
                return jsonify({'equity_curve': []})
            raw = rc.lrange('tradebot:portfolio:equity_history', 0, -1)
            points = [json.loads(r) for r in raw] if raw else []
            # Chronologique (plus ancien en premier)
            points.reverse()
            return jsonify({'equity_curve': points, 'count': len(points)})
        except Exception as e:
            logger.error("[TRADEBOT] api_equity_curve: %s", e, exc_info=True)
            return jsonify({'equity_curve': [], 'error': str(e)})

    @bp.route('/api/public-performance')
    @public_rate_limit('tradebot_public', PUBLIC_RATE_LIMIT, 60)
    def api_public_performance():
        """Page publique : valeur totale, rendement global, max drawdown.
        AUCUNE position individuelle divulguee."""
        try:
            from .portfolio_manager import PortfolioManager, starting_capital
            from .config import COST_MODEL
            from .costs import describe
            db = ctx.get_component('db_manager')
            if not db:
                return jsonify({'error': 'Performances indisponibles pour le moment'}), 503
            pm = PortfolioManager(db)
            state = pm.get_state()
            capital = starting_capital(state)
            total = state.get('total_value', capital)
            max_dd = state.get('max_drawdown_pct')
            if max_dd is None:
                max_dd = state.get('drawdown_pct', 0)
            return jsonify({
                'total_value': round(total, 2),
                'initial_capital': capital,
                'return_pct': round(((total - capital) / capital) * 100, 2),
                # Auparavant le drawdown courant, publie sous le libelle « max »
                'max_drawdown_pct': round(max(float(max_dd or 0), float(state.get('drawdown_pct') or 0)), 2),
                'current_drawdown_pct': round(state.get('drawdown_pct', 0), 2),
                'circuit_breaker_active': state.get('circuit_breaker', False),
                'cost_basis': describe(COST_MODEL),
            })
        except Exception as e:
            # Plus de valeurs inventees (100 000, rendement nul) quand la base ne repond pas : une erreur dite
            logger.error("[TRADEBOT] api_public_performance: %s", e, exc_info=True)
            return jsonify({'error': 'Performances indisponibles pour le moment'}), 503

    @bp.route('/api/public/equity-curve')
    @public_rate_limit('tradebot_public', PUBLIC_RATE_LIMIT, 60)
    def api_public_equity_curve():
        """Courbe publique : une valeur par jour (la derniere du jour UTC), sans position ni strategie. La courbe a la
        demi-heure permettait de dater chaque operation et de la reconstituer (A05, plan T3 du 15/10/2026)."""
        try:
            rc = _get_redis()
            if not rc:
                return jsonify({'equity_curve': [], 'resolution': 'day'})
            from .portfolio_manager import equity_history_key
            raw = rc.lrange(equity_history_key('main'), 0, -1)
            return jsonify(daily_equity(raw))
        except Exception as e:
            logger.error("[TRADEBOT] api_public_equity_curve: %s", e)
            return jsonify({'equity_curve': [], 'resolution': 'day'})

    # ── P0 Intelligence : monitoring quota/cache/causal ─────────────
    @bp.route('/api/intelligence/health', methods=['GET'])
    @_require_superadmin
    def api_intelligence_health():
        """Dashboard sante des modules P0 Intelligence."""
        try:
            rc = _get_redis()
            result = {}

            # Journal d'audit : lignes en attente de reprise (A05)
            from .audit import dlq_size
            result['audit_dlq'] = dlq_size(rc)

            # Quota governor stats
            try:
                from Flask.modules.tradebot.quota_governor import get_all_stats, LLMBudget
                result['api_quotas'] = get_all_stats()
                llm_budget = LLMBudget(rc)
                result['llm_budget'] = llm_budget.stats()
            except Exception as e:
                result['api_quotas'] = {'error': str(e)}

            # Cache health
            try:
                from Flask.modules.tradebot.cache_contract import get_cache_health
                result['cache_health'] = get_cache_health(rc)
            except Exception as e:
                result['cache_health'] = {'error': str(e)}

            # Decision cache stats
            try:
                from Flask.modules.tradebot.decision_cache import get_cache_stats
                result['decision_cache'] = get_cache_stats(rc)
            except Exception as e:
                result['decision_cache'] = {'error': str(e)}

            # Causal learning stats
            try:
                db_manager = ctx.get_component('db_manager') if ctx else None
                if db_manager:
                    from Flask.modules.tradebot.causal_learning import get_reliability_stats
                    result['causal_learning'] = get_reliability_stats(db_manager)
                else:
                    result['causal_learning'] = {'error': 'no db_manager'}
            except Exception as e:
                result['causal_learning'] = {'error': str(e)}

            # Calibration confiance vs win rate
            try:
                raw = rc.get('tradebot:calibration:confidence') if rc else None
                if raw:
                    import json as _json
                    result['calibration'] = _json.loads(raw)
                else:
                    result['calibration'] = {'status': 'not_yet_computed'}
            except Exception as e:
                result['calibration'] = {'error': str(e)}

            return jsonify(result)
        except Exception as e:
            return jsonify({'error': str(e)}), 500

    return bp
