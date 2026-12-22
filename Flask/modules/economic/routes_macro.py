"""
Routes API Macro — Terminal Financier
Endpoints cache-only pour ticker band, market movers, FRED bankrate, IMF/BIS.
Aucun appel API externe — tout est lu depuis Redis (pre-calcule par Celery Beat).
"""

import logging
import math
import re
from flask import Blueprint, Response, jsonify, request
from Flask.context import AppContext
from Flask.utils.redis_cache import redis_get, redis_set
from Flask.utils.access import superadmin_required

logger = logging.getLogger(__name__)


def _sanitize_nan(obj):
    """Remplace recursivement float NaN/Inf par None pour JSON valide."""
    if isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            return None
        return obj
    if isinstance(obj, dict):
        return {k: _sanitize_nan(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_sanitize_nan(v) for v in obj]
    return obj


def create_macro_blueprint(ctx: AppContext) -> Blueprint:
    api_bp = Blueprint('economic_api_macro', __name__, url_prefix='/economic/api/macro')

    def _cache_response(redis_key, label):
        """Retourne les donnees Redis ou 503 si pas en cache."""
        data = redis_get(redis_key)
        if data and isinstance(data, dict):
            return jsonify(_sanitize_nan(data))
        return jsonify({'success': False, 'error': f'{label} pas encore en cache', 'warming': True}), 503

    # ── Ticker Band ────────────────────────────────────────────────────────
    @api_bp.route('/ticker-band')
    def ticker_band():
        return _cache_response('economic:ticker_band', 'Ticker band')

    # ── Market Movers ──────────────────────────────────────────────────────
    @api_bp.route('/movers')
    def market_movers():
        return _cache_response('economic:movers:all', 'Market movers')

    # ── FRED Bankrate Monitor ──────────────────────────────────────────────
    @api_bp.route('/fred/bankrate')
    def fred_bankrate():
        return _cache_response('flux:macro:fred:bankrate', 'FRED Bankrate')

    @api_bp.route('/fred/labor-debt')
    def fred_labor_debt():
        return _cache_response('flux:macro:fred:labor_debt', 'FRED Labor/Debt')

    @api_bp.route('/fred/treasury-curve')
    def fred_treasury_curve():
        return _cache_response('flux:macro:fred:treasury_curve', 'FRED Treasury Curve')

    # ── IMF WEO ────────────────────────────────────────────────────────────
    @api_bp.route('/imf/weo')
    def imf_weo():
        data = redis_get('economic:imf:weo_snapshot')
        if not data or not isinstance(data, dict):
            return jsonify({'success': False, 'error': 'IMF WEO pas encore en cache', 'warming': True}), 503

        country = request.args.get('country', '').upper()
        if country and 'data' in data:
            filtered = {k: v for k, v in data['data'].items() if k.upper() == country}
            return jsonify({'success': True, 'data': filtered})
        return jsonify(data)

    # ── BIS Credit Gap ─────────────────────────────────────────────────────
    @api_bp.route('/bis/credit-gap')
    def bis_credit_gap():
        return _cache_response('economic:bis:credit_gap', 'BIS Credit Gap')

    @api_bp.route('/bis/reer')
    def bis_reer():
        return _cache_response('economic:bis:reer', 'BIS REER')

    @api_bp.route('/bis/property-prices')
    def bis_property_prices():
        return _cache_response('economic:bis:property_prices', 'BIS Property Prices')

    @api_bp.route('/bis/credit-total')
    def bis_credit_total():
        return _cache_response('economic:bis:credit_total', 'BIS Credit Total')

    # ── Obligations & Signaux ─────────────────────────────────────────────
    @api_bp.route('/bonds/signals')
    def bond_signals():
        return _cache_response('economic:bonds:signals', 'Bond Signals')

    @api_bp.route('/bonds/sovereign')
    def sovereign_bonds():
        """Rendements souverains et écarts au Bund, en points datés (lot 8 de l'audit fonctionnel, 20/12/2026).

        `yields` : taux quotidiens frais (FRED, Banque de France, Bundesbank). `monthly` : moyennes mensuelles OCDE
        (FRED), chacune avec son mois. Un écart au Bund se calcule entre deux points quotidiens à au plus 3 jours
        d'écart, ou entre deux moyennes mensuelles du même mois ; jamais entre un taux quotidien et une moyenne
        mensuelle (avant : l'OAT quotidien et le BTP mensuel étaient rapprochés du même Bund, sans date)."""
        from Flask.modules.economic import sovereign_yields as sy
        bonds_raw = redis_get('economic:bonds:signals')
        bonds_raw = bonds_raw if isinstance(bonds_raw, dict) else {}
        daily = bonds_raw.get('bond_points') if isinstance(bonds_raw.get('bond_points'), dict) else {}
        monthly = bonds_raw.get('monthly_reference') if isinstance(bonds_raw.get('monthly_reference'), dict) else {}
        if not monthly:      # signaux pas encore recalculés : moyennes mensuelles lues dans le cache FRED, datées
            monthly = sy.monthly_points(redis_get('flux:macro:fred:sovereign_bonds'))

        labels = [('fr_10y', 'OAT-Bund'), ('it_10y', 'BTP-Bund'), ('es_10y', 'Bonos-Bund'), ('gb_10y', 'Gilt-Bund'),
                  ('jp_10y', 'JGB-Bund'), ('ca_10y', 'Canada-Bund'), ('us_10y', 'UST-Bund')]
        spreads, spread_points = {}, {}
        for key, label in labels:
            for freq, src in (('D', daily), ('M', monthly)):
                v = sy.spread_bps(src.get(key), src.get('de_10y'))
                if v is not None:
                    spreads[label] = v
                    spread_points[label] = {'value': v, 'freq': freq, 'date': src[key]['date'],
                                            'bund_date': src['de_10y']['date']}
                    break

        return jsonify({
            'success': True,
            'yields': {k: p['value'] for k, p in daily.items()},
            'yield_points': daily,
            'monthly': monthly,
            'spreads_vs_bund': spreads,
            'spread_points': spread_points,
            'reference': 'Bund DE 10Y',
            'timestamp': bonds_raw.get('timestamp'),
        })

    @api_bp.route('/precursors')
    def precursors():
        """Indicateurs précurseurs (Boyer, Lamfalussy), datés ; mesure seule, aucun moteur ne les lit (lot 8)."""
        return _cache_response('economic:precursors', 'Indicateurs précurseurs')

    @api_bp.route('/fred/real-rates')
    def fred_real_rates():
        return _cache_response('flux:macro:fred:real_rates', 'FRED Real Rates (TIPS)')

    @api_bp.route('/fred/breakeven')
    def fred_breakeven():
        return _cache_response('flux:macro:fred:breakeven', 'FRED Breakeven Inflation')

    @api_bp.route('/fred/fed-policy')
    def fred_fed_policy():
        return _cache_response('flux:macro:fred:fed_policy', 'FRED FED Policy')

    # ── Prix historiques (graphiques progression) ─────────────────────────
    @api_bp.route('/history/<ticker>')
    def price_history(ticker):
        data = redis_get(f'economic:history:{ticker}')
        if data and isinstance(data, dict):
            return jsonify(data)
        return jsonify({'success': False, 'error': f'Historique {ticker} pas en cache', 'warming': True}), 503

    # ── Composite Macro Pulse ─────────────────────────────────────────────
    @api_bp.route('/composite-pulse')
    def composite_pulse():
        """Agrégation macro : Market F&G + yield curve + credit gap."""
        fg = redis_get('economic:market_fear_greed:latest') or {}
        treasury = redis_get('flux:macro:fred:treasury_curve') or {}
        credit = redis_get('economic:bis:credit_gap') or {}
        bonds = redis_get('economic:bonds:signals') or {}

        fg_val = fg.get('value') or fg.get('data', {}).get('value')
        signal_count = bonds.get('signal_count', 0)

        return jsonify({
            'success': True,
            'fear_greed': {'value': fg_val, 'classification': fg.get('classification')},
            'treasury_curve': treasury.get('data') if isinstance(treasury, dict) else None,
            'credit_gap': credit.get('data') if isinstance(credit, dict) else None,
            'bond_signals': bonds.get('signals', []),
            'bond_summary': bonds.get('summary', []),
            'signal_count': signal_count,
            'timestamp': bonds.get('timestamp'),
        })

    # ── Market Fear & Greed Composite ─────────────────────────────────────
    @api_bp.route('/market-fear-greed')
    def market_fear_greed():
        return _cache_response('economic:market_fear_greed:latest', 'Market Fear & Greed')

    # ── Fiche pays agrégée (cache-only) ─────────────────────────────────
    @api_bp.route('/country/<code>/summary')
    def country_summary(code):
        """Agrège toutes les données macro disponibles pour un pays."""
        code = code.upper()
        result = {'success': True, 'country': code, 'sections': {}}

        # IMF WEO
        weo = redis_get('economic:imf:weo_snapshot')
        if weo and isinstance(weo, dict):
            weo_data = weo.get('data', {})
            if code in weo_data:
                result['sections']['weo'] = weo_data[code]

        # BIS (credit gap, reer, property prices, credit total)
        for bis_key, label in [
            ('economic:bis:credit_gap', 'credit_gap'),
            ('economic:bis:reer', 'reer'),
            ('economic:bis:property_prices', 'property_prices'),
            ('economic:bis:credit_total', 'credit_total'),
        ]:
            raw = redis_get(bis_key)
            if raw and isinstance(raw, dict):
                bis_data = raw.get('data', {})
                if code in bis_data:
                    result['sections'].setdefault('bis', {})[label] = bis_data[code]

        # Eurostat (EU uniquement)
        eurostat = redis_get('eurostat:eu_dashboard')
        if eurostat and isinstance(eurostat, dict):
            countries = eurostat.get('countries', {})
            if code in countries:
                result['sections']['eurostat'] = countries[code]

        # Obligations (US/FR/DE uniquement)
        bonds = redis_get('economic:bonds:signals')
        if bonds and isinstance(bonds, dict) and bonds.get('success'):
            bond_map = {'US': 'us_10y', 'FR': 'fr_10y', 'DE': 'de_10y'}
            bond_key = bond_map.get(code)
            if bond_key and bonds.get('bonds', {}).get(bond_key) is not None:
                result['sections']['bonds'] = {
                    'yield_10y': bonds['bonds'].get(bond_key),
                    'signals': [s for s in bonds.get('signals', [])
                                if code.lower() in s.get('signal', '').lower()
                                or (code == 'US' and 'us' not in s.get('signal', '').lower()
                                    and 'fr' not in s.get('signal', '').lower())],
                    'summary': [s for s in bonds.get('summary', [])
                                if code.lower() in s.get('label', '').lower()
                                or code == 'US'],
                }

        # FRED (US uniquement)
        if code == 'US':
            for fred_key, label in [
                ('flux:macro:fred:risk', 'risk'),
                ('flux:macro:fred:snapshot', 'snapshot'),
                ('flux:macro:fred:treasury_curve', 'treasury_curve'),
            ]:
                raw = redis_get(fred_key)
                if raw and isinstance(raw, dict):
                    result['sections'].setdefault('fred', {})[label] = raw.get('data', raw)

        if not result['sections']:
            return jsonify({'success': False, 'error': f'Aucune donnée pour {code}', 'country': code}), 404

        return jsonify(result)

    # ── FRED Trade Balance ──────────────────────────────────────────────
    @api_bp.route('/fred/trade')
    def fred_trade():
        return _cache_response('flux:macro:fred:trade', 'FRED Trade')

    # ── Vue structurelle agrégée ──────────────────────────────────────
    @api_bp.route('/structural/overview')
    def structural_overview():
        """Agrège toutes les données structurelles pour la page Tendances."""
        result = {'success': True, 'sections': {}}

        # Treasury curve
        tc = redis_get('flux:macro:fred:treasury_curve')
        if tc and isinstance(tc, dict):
            result['sections']['treasury_curve'] = tc.get('data', tc)

        # Labor & Debt
        ld = redis_get('flux:macro:fred:labor_debt')
        if ld and isinstance(ld, dict):
            result['sections']['labor_debt'] = ld.get('data', ld)

        # Bankrate
        br = redis_get('flux:macro:fred:bankrate')
        if br and isinstance(br, dict):
            result['sections']['bankrate'] = br.get('data', br)

        # Trade balance US
        tr = redis_get('flux:macro:fred:trade')
        if tr and isinstance(tr, dict):
            result['sections']['trade'] = tr.get('data', tr)

        # BIS Property Prices (multi-pays)
        pp = redis_get('economic:bis:property_prices')
        if pp and isinstance(pp, dict):
            result['sections']['property_prices'] = pp.get('data', {})

        # BIS Credit Total (multi-pays)
        ct = redis_get('economic:bis:credit_total')
        if ct and isinstance(ct, dict):
            result['sections']['credit_total'] = ct.get('data', {})

        # Manufacturing
        mfg = redis_get('flux:macro:fred:manufacturing')
        if mfg and isinstance(mfg, dict) and mfg.get('success'):
            result['sections']['manufacturing'] = mfg.get('data', mfg)

        # Consumer indicators
        cons = redis_get('flux:macro:fred:consumer')
        if cons and isinstance(cons, dict) and cons.get('success'):
            result['sections']['consumer'] = cons.get('data', cons)

        # Consumer credit
        cred = redis_get('flux:macro:fred:credit')
        if cred and isinstance(cred, dict) and cred.get('success'):
            result['sections']['credit'] = cred.get('data', cred)

        # Treasury International Capital
        tic = redis_get('flux:macro:fred:tic')
        if tic and isinstance(tic, dict) and tic.get('success'):
            result['sections']['tic'] = tic.get('data', tic)

        # Housing
        hsg = redis_get('flux:macro:fred:housing')
        if hsg and isinstance(hsg, dict) and hsg.get('success'):
            result['sections']['housing'] = hsg.get('data', hsg)

        # Flux Strategiques — top risques matériaux
        materials = ['NEODYMIUM', 'SILICON', 'GALLIUM', 'GERMANIUM', 'COBALT', 'LITHIUM']
        mat_risks = []
        for mat in materials:
            risk = redis_get(f'flux:risk:{mat}:EU27')
            trade = redis_get(f'flux:trade:comtrade:{mat}')
            entry = {'material': mat}
            if risk and isinstance(risk, dict):
                entry['risk_score'] = risk.get('composite_score', risk.get('risk_score'))
                entry['risk_level'] = risk.get('risk_level')
            if trade and isinstance(trade, dict):
                td = trade.get('data', {})
                entry['dependency_ratio'] = td.get('dependency_ratio')
                entry['imports'] = td.get('imports')
                entry['exports'] = td.get('exports')
                entry['trade_balance'] = td.get('trade_balance')
            if len(entry) > 1:
                mat_risks.append(entry)
        if mat_risks:
            result['sections']['strategic_materials'] = mat_risks

        return jsonify(result)

    # ── Quant Lab — Carry Trade ─────────────────────────────────────────
    @api_bp.route('/quant/carry-trade/overview')
    def carry_trade_overview():
        return _cache_response('economic:carry_trade:signals', 'Carry Trade')

    @api_bp.route('/quant/carry-trade/history')
    def carry_trade_history():
        data = redis_get('economic:carry_trade:history')
        if data and isinstance(data, list):
            return jsonify(_sanitize_nan({'success': True, 'history': data}))
        return jsonify({'success': False, 'error': 'Historique pas encore en cache', 'warming': True}), 503

    # ── Quant Lab — Crisis Cascade Index ──────────────────────────────────
    @api_bp.route('/quant/cascade/overview')
    def cascade_index_overview():
        return _cache_response('economic:cascade_index:signals', 'Cascade Index')

    @api_bp.route('/quant/cascade/history')
    def cascade_index_history():
        data = redis_get('economic:cascade_index:history')
        if data and isinstance(data, list):
            return jsonify(_sanitize_nan({'success': True, 'history': data}))
        return jsonify({'success': False, 'error': 'Historique pas encore en cache', 'warming': True}), 503

    # ── Quant Lab — Correlations Dynamiques ──────────────────────────────
    @api_bp.route('/quant/correlations/overview')
    def correlations_overview():
        return _cache_response('economic:correlations:signals', 'Correlations')

    @api_bp.route('/quant/correlations/history')
    def correlations_history():
        data = redis_get('economic:correlations:history')
        if data and isinstance(data, list):
            return jsonify(_sanitize_nan({'success': True, 'history': data}))
        return jsonify({'success': False, 'error': 'Historique pas encore en cache', 'warming': True}), 503

    # ── Quant Lab — Market Regime Detector ──────────────────────────────
    @api_bp.route('/quant/regime/overview')
    def market_regime_overview():
        return _cache_response('economic:market_regime:signals', 'Market Regime')

    @api_bp.route('/quant/regime/history')
    def market_regime_history():
        data = redis_get('economic:market_regime:history')
        if data and isinstance(data, list):
            return jsonify(_sanitize_nan({'success': True, 'history': data}))
        return jsonify({'success': False, 'error': 'Historique pas encore en cache', 'warming': True}), 503

    # ── Logistics Stress Index ──────────────────────────────────────
    @api_bp.route('/quant/logistics/overview')
    def logistics_stress_overview():
        return _cache_response('economic:logistics_stress:signals', 'Logistics Stress')

    @api_bp.route('/quant/logistics/history')
    def logistics_stress_history():
        data = redis_get('economic:logistics_stress:history')
        if data and isinstance(data, list):
            return jsonify(_sanitize_nan({'success': True, 'history': data}))
        return jsonify({'success': False, 'error': 'Historique pas encore en cache', 'warming': True}), 503

    @api_bp.route('/quant/logistics/transit')
    def logistics_transit_volumes():
        data = redis_get('lsi:transit:volumes')
        if data and isinstance(data, dict):
            return jsonify(_sanitize_nan({'success': True, **data}))
        return jsonify({'success': False, 'error': 'Transit volumes pas encore en cache', 'warming': True}), 503

    @api_bp.route('/quant/logistics/inertia')
    def logistics_inertia():
        data = redis_get('lsi:inertia:projections')
        if data and isinstance(data, dict):
            return jsonify(_sanitize_nan({'success': True, **data}))
        return jsonify({'success': False, 'error': 'Projections inertie pas encore calculées', 'warming': True}), 503

    @api_bp.route('/quant/logistics/rss')
    def logistics_rss_signals():
        """Signal prédictif RSS — perturbations maritimes détectées dans la presse."""
        data = redis_get('lsi:rss:signals')
        if data and isinstance(data, dict):
            return jsonify(_sanitize_nan({'success': True, **data}))
        return jsonify({'success': False, 'error': 'RSS bridge pas encore calculé', 'warming': True}), 503

    # ── Port Occupancy Tracker ──────────────────────────────────────────
    @api_bp.route('/quant/ports/overview')
    def port_occupancy_overview():
        data = redis_get('port:occupancy:all')
        if data and isinstance(data, dict):
            return jsonify(_sanitize_nan({'success': True, **data}))
        return jsonify({'success': False, 'error': 'Port scan pas encore exécuté', 'warming': True}), 503

    @api_bp.route('/quant/ports/history')
    def port_occupancy_history():
        data = redis_get('port:occupancy:history')
        if data and isinstance(data, list):
            return jsonify(_sanitize_nan({'success': True, 'history': data}))
        return jsonify({'success': False, 'error': 'Historique pas encore disponible', 'warming': True}), 503

    @api_bp.route('/quant/ports/preview')
    @superadmin_required
    def port_bbox_preview_sheet():
        """Planche de contrôle : chaque port avec sa bbox satellite (rouge) et sa zone
        AIS (cyan) sur une image récente en couleurs naturelles. Bbox à vérifier en tête."""
        from html import escape
        from Flask.modules.satellite.port_occupancy import STRATEGIC_PORTS
        ports = sorted(STRATEGIC_PORTS, key=lambda p: (not p.get('bbox_review'), p['region'], p['code']))
        cards = ''.join(
            f'<figure><img loading="lazy" src="/economic/api/macro/quant/ports/{escape(p["code"])}/preview" '
            f'alt="{escape(p["name"])}"><figcaption>{escape(p["code"])} — {escape(p["name"])} '
            f'· bbox {escape(str(p["bbox"]))}{" · <b>à vérifier</b>" if p.get("bbox_review") else ""}'
            f'</figcaption></figure>'
            for p in ports)
        page = ('<!doctype html><html lang="fr"><head><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width,initial-scale=1">'
                '<title>Contrôle des bbox portuaires</title><style>'
                'body{margin:0;padding:16px;background:#0b1220;color:#e2e8f0;font:13px system-ui,sans-serif}'
                'main{display:grid;grid-template-columns:repeat(auto-fill,minmax(420px,1fr));gap:16px}'
                'figure{margin:0}img{width:100%;border:1px solid #334155;background:#111827;min-height:200px}'
                'figcaption{margin-top:4px;color:#94a3b8}</style></head><body>'
                '<h1 style="font-size:16px">Contrôle des bbox portuaires</h1>'
                '<p>Rouge : zone analysée par le satellite. Cyan : zone de comptage AIS. '
                'Image Sentinel-2 en couleurs naturelles, scène peu nuageuse des 45 derniers jours.</p>'
                f'<main>{cards}</main></body></html>')
        return Response(page, mimetype='text/html', headers={'Cache-Control': 'no-store'})

    @api_bp.route('/quant/ports/<code>/preview')
    @superadmin_required
    def port_bbox_preview(code):
        """Aperçu PNG de la bbox d'un port (voir port_bbox_preview_sheet)."""
        from Flask.modules.satellite.port_occupancy import _PORT_BY_CODE, render_bbox_preview
        port = _PORT_BY_CODE.get(code.upper())
        if not port:
            return jsonify({'success': False, 'error': f'Port {code} inconnu'}), 404
        token_data = redis_get('sat:cdse:token')
        token = token_data.get('token') if isinstance(token_data, dict) else None
        if not token:
            return jsonify({'success': False, 'error': 'Jeton Copernicus indisponible'}), 503
        png = render_bbox_preview(port, token)
        if not png:
            return jsonify({'success': False, 'error': 'Image Sentinel-2 indisponible'}), 502
        return Response(png, mimetype='image/png', headers={'Cache-Control': 'private, max-age=3600'})

    @api_bp.route('/quant/ports/<code>')
    def port_occupancy_detail(code):
        data = redis_get(f'port:occupancy:{code.upper()}')
        if data and isinstance(data, dict):
            return jsonify(_sanitize_nan({'success': True, **data}))
        return jsonify({'success': False, 'error': f'Port {code} pas en cache'}), 404

    # ── Quant Lab — Indice du Coût Réel (ICR) ────────────────────────────
    @api_bp.route('/quant/icr/overview')
    def icr_overview():
        country = request.args.get('country', 'FR').upper()
        return _cache_response(f'economic:icr:{country}:signals', f'ICR {country}')

    @api_bp.route('/quant/icr/history')
    def icr_history():
        country = request.args.get('country', 'FR').upper()
        data = redis_get(f'economic:icr:{country}:history')
        if data and isinstance(data, list):
            return jsonify(_sanitize_nan({'success': True, 'history': data}))
        return jsonify({'success': False, 'error': f'Historique ICR {country} pas encore en cache', 'warming': True}), 503

    @api_bp.route('/quant/icr/countries')
    def icr_countries():
        from Flask.modules.economic.real_cost_index import COUNTRY_PROFILES
        results = {}
        for code, profile in COUNTRY_PROFILES.items():
            cached = redis_get(f'economic:icr:{code}:signals')
            results[code] = {
                'label': profile['label'],
                'currency': profile['currency'],
                'available': cached is not None and isinstance(cached, dict),
                'icr_index': cached.get('icr_index') if isinstance(cached, dict) else None,
                'level': cached.get('level') if isinstance(cached, dict) else None,
                'level_color': cached.get('level_color') if isinstance(cached, dict) else None,
            }
        return jsonify({'success': True, 'countries': results})

    @api_bp.route('/quant/icr/comparison')
    def icr_comparison():
        from Flask.modules.economic.real_cost_index import COUNTRY_PROFILES
        rows = []
        for code, profile in COUNTRY_PROFILES.items():
            cached = redis_get(f'economic:icr:{code}:signals')
            if cached and isinstance(cached, dict):
                rows.append({
                    'country': code,
                    'label': profile['label'],
                    'icr_index': cached.get('icr_index'),
                    'official_cpi': cached.get('official_cpi'),
                    'divergence': cached.get('divergence'),
                    'divergence_pct': cached.get('divergence_pct'),
                    'engel_coefficient': cached.get('engel_coefficient'),
                    'level': cached.get('level'),
                    'level_color': cached.get('level_color'),
                    'confidence': cached.get('confidence'),
                })
        # Moyenne OCDE si disponible
        oecd = redis_get('economic:icr:OECD:signals')
        oecd_avg = oecd.get('icr_index') if isinstance(oecd, dict) else None
        return jsonify({
            'success': True,
            'countries': rows,
            'oecd_average': oecd_avg,
            'count': len(rows),
        })

    # ── Quant Lab — ICR Profils menages (P8) ─────────────────────────────
    @api_bp.route('/quant/icr/profiles')
    def icr_profiles():
        """ICR par profil de menage pour un pays."""
        from Flask.modules.economic.real_cost_index import HOUSEHOLD_PROFILES
        country = request.args.get('country', 'FR').upper()
        profile_filter = request.args.get('profile')

        profiles = {}
        for prof_key, prof_cfg in HOUSEHOLD_PROFILES.items():
            if profile_filter and prof_key != profile_filter:
                continue
            cached = redis_get(f'economic:icr:{country}:profiles:{prof_key}')
            if cached and isinstance(cached, dict):
                profiles[prof_key] = {
                    'label': prof_cfg['label'],
                    'icr_index': cached.get('icr_index'),
                    'official_cpi': cached.get('official_cpi'),
                    'divergence': cached.get('divergence'),
                    'engel_coefficient': cached.get('engel_coefficient'),
                    'level': cached.get('level'),
                    'level_color': cached.get('level_color'),
                    'confidence': cached.get('confidence'),
                    'components': cached.get('components'),
                    'signals': cached.get('signals'),
                }

        if not profiles:
            return jsonify({'success': False, 'error': 'Profils pas encore en cache',
                            'warming': True}), 503
        return jsonify({
            'success': True,
            'country': country,
            'profiles': profiles,
            'available_profiles': list(HOUSEHOLD_PROFILES.keys()),
        })

    @api_bp.route('/quant/icr/effort')
    def icr_effort():
        """Taux d'effort contraint par quintile de revenu (enquête HBS revalorisée par l'IPCH, revenus EU-SILC), en
        intervalle. Les anciennes tranches « SMIC / médian / supérieur » (montants et coefficients sans source) sont
        remplacées par les quintiles mesurés (décision du 17/10/2026)."""
        country = request.args.get('country', 'FR').upper()
        cached = redis_get(f'economic:icr:{country}:effort:quintiles')
        if not isinstance(cached, dict):
            return jsonify({'success': False, 'error': "Taux d'effort pas encore en cache", 'warming': True}), 503
        if cached.get('status') != 'ok':
            return jsonify({'success': False, 'country': country, 'status': cached.get('status'),
                            'error': cached.get('reason') or 'non disponible'}), 404
        quintiles = cached.get('quintiles') or {}
        signals = []
        for key, q in sorted(quintiles.items()):
            span = (f"{q['change_low']:+.1f} à {q['change_high']:+.1f} pts depuis l'enquête"
                    if q.get('change_low') is not None else 'variation inconnue')
            if q.get('squeeze_alert'):
                signals.append({'type': 'EFFORT_SQUEEZE', 'severity': 'high', 'quintile': key,
                                'detail': f"{q['label']} : {q['effort_low']:.0f}-{q['effort_high']:.0f} % du revenu "
                                          f"({span})"})
            elif q.get('relief'):
                signals.append({'type': 'EFFORT_RELIEF', 'severity': 'low', 'quintile': key,
                                'detail': f"{q['label']} : allègement ({span})"})
        return jsonify(_sanitize_nan({'success': True, 'country': country, **cached, 'signals': signals}))

    # ── Quant Lab — Bond-Equity Divergence ───────────────────────────────
    @api_bp.route('/quant/bed/overview')
    def bed_overview():
        return _cache_response('economic:bond_equity_divergence:signals', 'Bond-Equity Divergence')

    @api_bp.route('/quant/bed/history')
    def bed_history():
        data = redis_get('economic:bond_equity_divergence:history')
        if data and isinstance(data, list):
            return jsonify(_sanitize_nan({'success': True, 'history': data}))
        return jsonify({'success': False, 'error': 'Historique pas encore en cache', 'warming': True}), 503

    # ── Quant Lab — Market Breadth ──────────────────────────────────────
    @api_bp.route('/quant/breadth/overview')
    def breadth_overview():
        return _cache_response('economic:breadth:signals', 'Market Breadth')

    @api_bp.route('/quant/breadth/history')
    def breadth_history():
        data = redis_get('economic:breadth:history')
        if data and isinstance(data, list):
            return jsonify(_sanitize_nan({'success': True, 'history': data}))
        return jsonify({'success': False, 'error': 'Historique pas encore en cache', 'warming': True}), 503

    # ── Quant Lab — Refuge Flow ──────────────────────────────────────────
    @api_bp.route('/quant/refuge-flow/overview')
    def refuge_flow_overview():
        return _cache_response('economic:refuge_flow:signals', 'Refuge Flow')

    @api_bp.route('/quant/refuge-flow/history')
    def refuge_flow_history():
        data = redis_get('economic:refuge_flow:history')
        if data and isinstance(data, list):
            return jsonify(_sanitize_nan({'success': True, 'history': data}))
        return jsonify({'success': False, 'error': 'Historique pas encore en cache', 'warming': True}), 503

    # ── Quant Lab — Index Concentration ─────────────────────────────────
    @api_bp.route('/quant/concentration/overview')
    def concentration_overview():
        return _cache_response('economic:concentration:signals', 'Index Concentration')

    @api_bp.route('/quant/concentration/history')
    def concentration_history():
        data = redis_get('economic:concentration:history')
        if data and isinstance(data, list):
            return jsonify(_sanitize_nan({'success': True, 'history': data}))
        return jsonify({'success': False, 'error': 'Historique pas encore en cache', 'warming': True}), 503

    # ── Quant Lab — Game Theory (Von Neumann + Dempster-Shafer) ──────────
    _SCENARIO_ID_RE = re.compile(r'^[a-z0-9][a-z0-9_-]{0,47}$')
    _ACTOR_RE = re.compile(r'^[A-Z0-9_]{1,24}$')

    def _actor_arg(name, default):
        value = (request.args.get(name) or default).strip().upper()
        return value if _ACTOR_RE.match(value) else None

    def _gt_error(context, exc, status=500):
        logger.warning("[GameTheory] %s: %s", context, exc)
        return jsonify({'success': False, 'error': 'Erreur interne du module Game Theory'}), status

    @api_bp.route('/quant/game-theory')
    def game_theory_overview():
        """Analyse game theory — resultats caches par Celery Beat. ?scenario=ormuz|red_sea|taiwan|kashmir"""
        scenario = request.args.get('scenario', 'ormuz')
        if not _SCENARIO_ID_RE.match(scenario):
            return jsonify({'success': False, 'error': 'Scénario invalide'}), 400
        cache_key = f'game_theory:{scenario}:latest'
        data = redis_get(cache_key)
        if data and isinstance(data, dict):
            return jsonify(_sanitize_nan({'success': True, **data}))
        # Fallback: calcul on-demand (~200ms), mis en cache comme le ferait Celery
        try:
            from Flask.modules.game_theory.projector import StrategicProjector
            projector = StrategicProjector()
            projector.analyze(scenario)
            summary = projector.get_summary(scenario)
            redis_set(cache_key, summary, 25200)
            return jsonify(_sanitize_nan({'success': True, **summary}))
        except ValueError:
            return jsonify({'success': False, 'error': f'Scénario {scenario} inconnu'}), 404
        except Exception as e:
            logger.warning(f"[GameTheory] Erreur calcul {scenario}: {e}")
            return jsonify({'success': False, 'error': f'Game theory {scenario} pas encore calcule', 'warming': True}), 503

    @api_bp.route('/quant/game-theory/scenarios')
    def game_theory_scenarios():
        """Liste des scenarios disponibles avec resultats caches."""
        try:
            from Flask.modules.game_theory.projector import StrategicProjector
            from Flask.modules.game_theory.custom_scenarios import CustomScenarioManager
            CustomScenarioManager.sync_registry()
            scenarios = StrategicProjector.list_scenarios()
            # Add cached status
            for s in scenarios:
                cached = redis_get(f"game_theory:{s['id']}:latest")
                s['cached'] = cached is not None
                if cached and isinstance(cached, dict):
                    s['overall_risk'] = cached.get('overall_risk', 'unknown')
                    s['game_value'] = cached.get('game_value')
            return jsonify(_sanitize_nan({'success': True, 'scenarios': scenarios}))
        except Exception as e:
            return _gt_error('Scenarios', e)

    # ── Bac à sable et export (lot 3 de l'audit du module, 12/12/2026) ─────────────────────────────────

    _SANDBOX_PER_MINUTE = 30     # calcul public : 0,24 s au plus par jeu (6x6), borné par adresse IP

    @api_bp.route('/quant/game-theory/sandbox/presets')
    def game_theory_sandbox_presets():
        """Jeux classiques du bac à sable (gains ordinaux des manuels, référence et leçon)."""
        from Flask.modules.game_theory.sandbox import SANDBOX_MAX_STRATEGIES, list_presets
        return jsonify({'success': True, 'presets': list_presets(), 'max_strategies': SANDBOX_MAX_STRATEGIES})

    @api_bp.route('/quant/game-theory/sandbox', methods=['POST'])
    def game_theory_sandbox():
        """Résout un jeu à deux joueurs saisi à la main ({preset} ou stratégies et matrices). Rien n'est enregistré."""
        from Flask.utils.rate_limit import client_ip, hit
        if not hit('gt_sandbox', client_ip(), _SANDBOX_PER_MINUTE, 60):
            return jsonify({'success': False, 'error': 'Trop de calculs : réessayez dans une minute'}), 429
        body = _json_body()
        if body is None:
            return jsonify({'success': False, 'error': 'Objet JSON attendu'}), 400
        try:
            from Flask.modules.game_theory.sandbox import analyze_game, clean_game
            game = clean_game(body)
        except ValueError as e:
            return jsonify({'success': False, 'error': str(e)}), 400
        try:
            return jsonify(_sanitize_nan({'success': True, **analyze_game(game)}))
        except Exception as e:
            return _gt_error('Sandbox', e)

    @api_bp.route('/quant/game-theory/export')
    def game_theory_export():
        """Export du dernier résultat calculé d'un scénario : ?scenario=taiwan&format=json|csv|latex.
        Lit le résultat publié (cache), avec son en-tête de reproductibilité ; ne lance aucun calcul."""
        from Flask.modules.game_theory.export import FORMATS, render
        scenario = request.args.get('scenario', '')
        fmt = request.args.get('format', 'json')
        if not _SCENARIO_ID_RE.match(scenario):
            return jsonify({'success': False, 'error': 'Scénario invalide'}), 400
        if fmt not in FORMATS:
            return jsonify({'success': False, 'error': f'Format : {", ".join(FORMATS)}'}), 400
        summary = redis_get(f'game_theory:{scenario}:latest')
        if not summary or not isinstance(summary, dict):
            return jsonify({'success': False, 'error': f'Aucun résultat publié pour {scenario}', 'warming': True}), 503
        try:
            body = render(summary, fmt)
        except Exception as e:
            return _gt_error('Export', e)
        ext, mime = {'json': ('json', 'application/json'), 'csv': ('csv', 'text/csv'),
                     'latex': ('tex', 'application/x-tex')}[fmt]
        day = str(summary.get('timestamp') or '')[:10] or 'sans-date'
        return Response(body, mimetype=f'{mime}; charset=utf-8', headers={
            'Content-Disposition': f'attachment; filename="geopol_theorie_des_jeux_{scenario}_{day}.{ext}"'})

    @api_bp.route('/quant/game-theory/conflicts')
    def game_theory_conflicts():
        """Conflits UCDP (belligérants, guerres extérieures, engagements d'alliance), calculés une fois par jour
        (addendum 89). Absent : « pas encore calculé », jamais une liste vide présentée comme un résultat."""
        from Flask.modules.game_theory.conflicts import REDIS_KEY
        data = redis_get(REDIS_KEY)
        if data and isinstance(data, dict):
            return jsonify(_sanitize_nan({'success': True, **data}))
        return jsonify({'success': False, 'error': 'Conflits pas encore calculés', 'warming': True}), 503

    @api_bp.route('/quant/game-theory/alliances')
    def game_theory_alliances():
        """Graphe d'alliances et coalitions. ?row=IR&col=US pour personnaliser."""
        row_actor, col_actor = _actor_arg('row', 'IR'), _actor_arg('col', 'US')
        if not row_actor or not col_actor:
            return jsonify({'success': False, 'error': 'Acteur invalide'}), 400
        try:
            from Flask.modules.game_theory.actors import AllianceGraph
            graph = AllianceGraph()
            row_allies = graph.get_allies(row_actor, 0.2)
            col_allies = graph.get_allies(col_actor, 0.2)
            # Tiers : ceux du scénario aux mêmes joueurs, sinon ceux d'Ormuz (coalition publiée, hors des gains)
            from Flask.modules.game_theory.scenarios.ormuz import OrmuzScenario
            from Flask.modules.game_theory.projector import SCENARIO_REGISTRY
            coalitions = [getattr(reg.get('class'), 'COALITION', None) for reg in SCENARIO_REGISTRY.values()]
            thirds = next((c[2] for c in coalitions if c and c[:2] == (row_actor, col_actor)),
                          OrmuzScenario.COALITION[2])
            coalition = graph.coalition_observation(row_actor, col_actor, thirds)
            return jsonify(_sanitize_nan({
                'success': True,
                'row_actor': row_actor,
                'col_actor': col_actor,
                'row_allies': [{'actor': a, 'weight': w} for a, w in row_allies],
                'col_allies': [{'actor': a, 'weight': w} for a, w in col_allies],
                # Backward-compatible aliases
                'iran_allies': [{'actor': a, 'weight': w} for a, w in row_allies],
                'us_allies': [{'actor': a, 'weight': w} for a, w in col_allies],
                'coalition': coalition,
                'graph_summary': graph.get_graph_summary(),
            }))
        except Exception as e:
            return _gt_error('Alliances', e)

    @api_bp.route('/quant/game-theory/coupling')
    def game_theory_coupling():
        """Couplage economique bilateral."""
        actor_a, actor_b = _actor_arg('a', 'IR'), _actor_arg('b', 'US')
        if not actor_a or not actor_b:
            return jsonify({'success': False, 'error': 'Acteur invalide'}), 400
        try:
            from Flask.modules.game_theory.economic_coupling import EconomicCouplingEngine
            engine = EconomicCouplingEngine()
            result = engine.compute_coupling(actor_a, actor_b)
            cost = engine.get_escalation_cost(actor_a, actor_b)
            return jsonify(_sanitize_nan({
                'success': True,
                'status': result.status,             # 'absent' : commerce bilatéral non mesuré, rien d'appliqué
                'coupling_index': result.coupling_index,
                'game_modifier': result.game_modifier,
                'escalation_level': result.escalation_level,
                'basic_needs_affected': result.basic_needs_affected,
                'interpretation': result.interpretation,
                'escalation_cost': cost,
            }))
        except Exception as e:
            return _gt_error('Coupling', e)

    @api_bp.route('/quant/game-theory/conditionals')
    def game_theory_conditionals():
        """Liste des regles conditionnelles (ecriture : super-admin, voir ci-dessous)."""
        try:
            from Flask.modules.game_theory.actors import AllianceGraph
            return jsonify({'success': True, 'rules': AllianceGraph().list_conditionals()})
        except Exception as e:
            return _gt_error('Conditionals', e)

    def _json_body():
        body = request.get_json(silent=True)
        return body if isinstance(body, dict) else None

    @api_bp.route('/quant/game-theory/conditionals', methods=['POST'])
    @superadmin_required
    def game_theory_conditionals_create():
        """Creer une regle conditionnelle."""
        from Flask.modules.game_theory.validation import DuplicateError
        body = _json_body()
        if body is None:
            return jsonify({'success': False, 'error': 'Objet JSON attendu'}), 400
        try:
            from Flask.modules.game_theory.actors import AllianceGraph
            rule = AllianceGraph().add_conditional(
                rule_id=body.get('rule_id'),
                trigger=body.get('trigger'),
                trigger_keywords=body.get('trigger_keywords', []),
                consequences=body.get('consequences', []),
                priority=body.get('priority', 5),
                notes=body.get('notes', ''),
            )
            return jsonify({'success': True, 'rule': {
                'rule_id': rule.rule_id, 'trigger': rule.trigger,
                'priority': rule.priority, 'created_at': rule.created_at,
            }})
        except DuplicateError as e:
            return jsonify({'success': False, 'error': str(e)}), 409
        except ValueError as e:
            return jsonify({'success': False, 'error': str(e)}), 400
        except Exception as e:
            return _gt_error('Conditionals create', e)

    @api_bp.route('/quant/game-theory/conditionals/<rule_id>', methods=['PUT'])
    @superadmin_required
    def game_theory_conditionals_update(rule_id):
        """Modifier une regle conditionnelle."""
        body = _json_body()
        if body is None:
            return jsonify({'success': False, 'error': 'Objet JSON attendu'}), 400
        try:
            from Flask.modules.game_theory.actors import AllianceGraph
            from Flask.modules.game_theory.validation import RULE_FIELDS
            # Le formulaire renvoie aussi rule_id : seuls les champs modifiables passent
            changes = {k: v for k, v in body.items() if k in RULE_FIELDS}
            rule = AllianceGraph().update_conditional(rule_id, **changes)
            if not rule:
                return jsonify({'success': False, 'error': 'Règle introuvable'}), 404
            return jsonify({'success': True, 'rule_id': rule.rule_id})
        except ValueError as e:
            return jsonify({'success': False, 'error': str(e)}), 400
        except Exception as e:
            return _gt_error('Conditionals update', e)

    @api_bp.route('/quant/game-theory/conditionals/<rule_id>', methods=['DELETE'])
    @superadmin_required
    def game_theory_conditionals_delete(rule_id):
        """Supprimer une regle conditionnelle."""
        try:
            from Flask.modules.game_theory.actors import AllianceGraph
            if not AllianceGraph().delete_conditional(rule_id):
                return jsonify({'success': False, 'error': 'Règle introuvable'}), 404
            return jsonify({'success': True, 'deleted': rule_id})
        except Exception as e:
            return _gt_error('Conditionals delete', e)

    # ── Custom Scenarios CRUD ─────────────────────────────────────────

    @api_bp.route('/quant/game-theory/custom-scenarios')
    def game_theory_custom_scenarios_list():
        """Liste des scenarios custom."""
        try:
            from Flask.modules.game_theory.custom_scenarios import CustomScenarioManager
            scenarios = CustomScenarioManager.load_all()
            return jsonify({'success': True, 'scenarios': scenarios})
        except Exception as e:
            return _gt_error('Custom scenarios', e)

    @api_bp.route('/quant/game-theory/custom-scenarios', methods=['POST'])
    @superadmin_required
    def game_theory_custom_scenarios_create():
        """Creer un scenario custom."""
        from Flask.modules.game_theory.validation import DuplicateError
        body = _json_body()
        if body is None:
            return jsonify({'success': False, 'error': 'Objet JSON attendu'}), 400
        try:
            from Flask.modules.game_theory.custom_scenarios import CustomScenarioManager
            scenario = CustomScenarioManager.create(body)
            return jsonify({'success': True, 'scenario': scenario})
        except DuplicateError as e:
            return jsonify({'success': False, 'error': str(e)}), 409
        except ValueError as e:
            return jsonify({'success': False, 'error': str(e)}), 400
        except Exception as e:
            return _gt_error('Custom scenario create', e)

    @api_bp.route('/quant/game-theory/custom-scenarios/<scenario_id>', methods=['DELETE'])
    @superadmin_required
    def game_theory_custom_scenarios_delete(scenario_id):
        """Supprimer un scenario custom."""
        try:
            from Flask.modules.game_theory.custom_scenarios import CustomScenarioManager
            deleted = CustomScenarioManager.delete(scenario_id)
            if not deleted:
                return jsonify({'success': False, 'error': 'Scénario introuvable'}), 404
            return jsonify({'success': True, 'deleted': scenario_id})
        except ValueError as e:
            return jsonify({'success': False, 'error': str(e)}), 409
        except Exception as e:
            return _gt_error('Custom scenario delete', e)

    logger.info("[OK] Blueprint economic_api_macro enregistre (47 routes)")
    return api_bp
