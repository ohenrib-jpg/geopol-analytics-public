"""
Routes API Energy Intelligence
Expose les donnees energetiques OWID + ESI pour le Quant Lab et les modules consumers.
"""

import logging
from flask import Blueprint, jsonify, request
from Flask.context import AppContext
from Flask.utils.redis_cache import redis_get

logger = logging.getLogger(__name__)


def create_energy_blueprint(ctx: AppContext) -> Blueprint:
    api_bp = Blueprint('economic_api_energy', __name__,
                       url_prefix='/economic/api/macro/energy')

    # ------------------------------------------------------------------
    # Profils G7+RU
    # ------------------------------------------------------------------

    @api_bp.route('/overview')
    def energy_overview():
        """Profils energetiques G7+Russie (derniere annee OWID)."""
        data = redis_get('energy:owid:g7ru')
        if data and isinstance(data, dict):
            return jsonify({'success': True, 'profiles': data,
                            'count': len(data)})
        return jsonify({'success': False,
                        'error': 'Donnees OWID pas encore en cache',
                        'warming': True}), 503

    # ------------------------------------------------------------------
    # Pays individuel
    # ------------------------------------------------------------------

    @api_bp.route('/country/<iso>')
    def energy_country(iso):
        """Historique energetique complet pour un pays (ISO3 ou ISO2)."""
        iso_upper = iso.upper()
        # Tenter ISO3 direct
        data = redis_get(f'energy:owid:{iso_upper}')
        if not data:
            # Tenter conversion ISO2→ISO3
            from Flask.modules.economic.connectors.owid_energy import ISO3_TO_ISO2
            iso2_to_iso3 = {v: k for k, v in ISO3_TO_ISO2.items()}
            iso3 = iso2_to_iso3.get(iso_upper)
            if iso3:
                data = redis_get(f'energy:owid:{iso3}')

        if data and isinstance(data, list):
            start = request.args.get('start', type=int)
            end = request.args.get('end', type=int)
            filtered = data
            if start:
                filtered = [r for r in filtered if r.get('year', 0) >= start]
            if end:
                filtered = [r for r in filtered if r.get('year', 9999) <= end]
            return jsonify({'success': True, 'iso': iso_upper,
                            'records': len(filtered), 'data': filtered})
        return jsonify({'success': False,
                        'error': f'Pays {iso_upper} non trouve'}), 404

    # ------------------------------------------------------------------
    # Mix electrique
    # ------------------------------------------------------------------

    @api_bp.route('/mix/<iso>')
    def energy_mix(iso):
        """Breakdown du mix electrique pour pie chart."""
        iso_upper = iso.upper()
        profiles = redis_get('energy:owid:g7ru')
        if not profiles or not isinstance(profiles, dict):
            return jsonify({'success': False, 'error': 'Donnees non disponibles'}), 503

        profile = profiles.get(iso_upper)
        if not profile:
            return jsonify({'success': False,
                            'error': f'Pays {iso_upper} non trouve'}), 404

        from Flask.modules.economic.connectors.owid_energy import OWIDEnergyConnector
        connector = OWIDEnergyConnector()
        mix = connector.compute_elec_mix(profile)

        return jsonify({
            'success': True,
            'iso': iso_upper,
            'country': profile.get('country', iso_upper),
            'year': profile.get('year'),
            'mix': mix,
        })

    # ------------------------------------------------------------------
    # ESI — Energy Security Index
    # ------------------------------------------------------------------

    @api_bp.route('/esi')
    def esi_scores():
        """Scores ESI pour tous les pays G7+RU."""
        data = redis_get('energy:esi:all')
        if data and isinstance(data, dict):
            return jsonify({'success': True, 'esi': data,
                            'count': len(data)})
        return jsonify({'success': False,
                        'error': 'ESI pas encore calcule',
                        'warming': True}), 503

    @api_bp.route('/esi/history')
    def esi_history():
        """Historique ESI (90 jours max)."""
        data = redis_get('energy:esi:history')
        if data and isinstance(data, list):
            return jsonify({'success': True, 'history': data,
                            'count': len(data)})
        return jsonify({'success': False,
                        'error': 'Historique ESI absent'}), 503

    # ------------------------------------------------------------------
    # Quant Lab — format compatible avec les autres sous-onglets
    # ------------------------------------------------------------------

    @api_bp.route('/quant/energy/overview')
    def quant_energy_overview():
        """Format Quant Lab: jauge ESI + composantes + signaux."""
        esi_data = redis_get('energy:esi:all')
        if not esi_data or not isinstance(esi_data, dict):
            return jsonify({'success': False,
                            'error': 'ESI pas encore calcule',
                            'warming': True}), 503

        # Score moyen G7+RU
        scores = [v.get('score', 0) for v in esi_data.values()]
        avg_score = round(sum(scores) / len(scores), 1) if scores else 0

        # Agreger les signaux
        all_signals = []
        for iso, data in esi_data.items():
            for sig in data.get('signals', []):
                sig_copy = dict(sig)
                sig_copy['country'] = iso
                all_signals.append(sig_copy)

        # Composantes moyennes
        avg_components = {}
        comp_keys = ['import_dependency', 'fossil_concentration',
                     'diversification', 'carbon_intensity',
                     'energy_intensity', 'renewable_trajectory']
        for key in comp_keys:
            vals = []
            for v in esi_data.values():
                comp = v.get('components', {}).get(key, {})
                if comp.get('score') is not None:
                    vals.append(comp['score'])
            if vals:
                avg_components[key] = {
                    'score': round(sum(vals) / len(vals), 1),
                    'label': esi_data.get('FR', {}).get('components', {}).get(key, {}).get('label', key),
                }

        from Flask.modules.economic.energy_security_index import classify_level
        level_info = classify_level(avg_score)

        return jsonify({
            'success': True,
            'esi_score': avg_score,
            'level': level_info['code'],
            'level_label': level_info['label'],
            'color': level_info['color'],
            'components': avg_components,
            'countries': esi_data,
            'signals': all_signals[:15],
            'signal_count': len(all_signals),
        })

    @api_bp.route('/quant/energy/history')
    def quant_energy_history():
        """Historique ESI pour chart Quant Lab."""
        data = redis_get('energy:esi:history')
        if data and isinstance(data, list):
            return jsonify({'success': True, 'history': data})
        return jsonify({'success': False, 'error': 'Historique absent'}), 503

    # ------------------------------------------------------------------
    # ODRE — France temps reel (eco2mix national)
    # ------------------------------------------------------------------

    @api_bp.route('/odre/latest')
    def odre_latest():
        """ODRE: timeline 48h consommation + production France."""
        data = redis_get('energy:odre:latest')
        if data and isinstance(data, list):
            return jsonify({'success': True, 'records': data,
                            'count': len(data), 'source': 'ODRE eco2mix'})
        return jsonify({'success': False,
                        'error': 'Donnees ODRE pas encore en cache',
                        'warming': True}), 503

    @api_bp.route('/odre/mix')
    def odre_mix():
        """ODRE: mix electrique France temps reel (% par source)."""
        data = redis_get('energy:odre:mix')
        if data and isinstance(data, dict):
            return jsonify({'success': True, 'mix': data, 'country': 'FR',
                            'source': 'ODRE eco2mix'})
        return jsonify({'success': False,
                        'error': 'Mix ODRE pas encore en cache'}), 503

    @api_bp.route('/odre/carbon')
    def odre_carbon():
        """ODRE: tendance intensite carbone France (derniers jours)."""
        data = redis_get('energy:odre:carbon_trend')
        if data and isinstance(data, list):
            return jsonify({'success': True, 'trend': data,
                            'count': len(data), 'source': 'ODRE eco2mix'})
        return jsonify({'success': False,
                        'error': 'Carbon trend ODRE absent'}), 503

    # ------------------------------------------------------------------
    # Eurostat — Balance energetique UE
    # ------------------------------------------------------------------

    @api_bp.route('/eurostat/balance')
    def eurostat_energy_balance():
        """Eurostat: balance energetique UE par pays et produit."""
        data = redis_get('energy:eurostat:balance')
        if data and isinstance(data, dict):
            # Filtrer par pays si demande
            geo = request.args.get('geo', '').upper()
            if geo and geo in data:
                return jsonify({'success': True, 'country': geo,
                                'data': data[geo], 'source': 'Eurostat nrg_bal_c'})
            return jsonify({'success': True, 'balance': data,
                            'count': len(data), 'source': 'Eurostat nrg_bal_c'})
        return jsonify({'success': False,
                        'error': 'Eurostat energy pas encore en cache',
                        'warming': True}), 503

    @api_bp.route('/eurostat/mix')
    def eurostat_eu_mix():
        """Eurostat: mix energetique UE agrege."""
        data = redis_get('energy:eurostat:eu_mix')
        if data and isinstance(data, dict):
            return jsonify({'success': True, 'mix': data,
                            'source': 'Eurostat nrg_bal_c'})
        return jsonify({'success': False,
                        'error': 'Mix UE pas encore en cache'}), 503

    @api_bp.route('/quant/energy/eurostat-overview')
    def quant_eurostat_overview():
        """Format Quant Lab: Eurostat balance + mix UE composite."""
        balance = redis_get('energy:eurostat:balance')
        eu_mix = redis_get('energy:eurostat:eu_mix')
        meta = redis_get('energy:eurostat:_meta')

        if not balance:
            return jsonify({'success': False, 'warming': True}), 503

        # Top producteurs UE (derniere annee, production totale)
        top_producers = []
        for geo, cdata in balance.items():
            if geo == 'EU27_2020':
                continue
            years = cdata.get('years', [])
            if not years:
                continue
            latest = cdata['balance'].get(years[-1], {})
            total = latest.get('total', {})
            prod = total.get('production', 0)
            conso = total.get('consumption', 0)
            top_producers.append({
                'geo': geo,
                'production_gwh': round(prod) if prod else 0,
                'consumption_gwh': round(conso) if conso else 0,
                'net_balance_gwh': round(prod - conso) if prod and conso else 0,
                'year': years[-1],
            })
        top_producers.sort(key=lambda x: x['production_gwh'], reverse=True)

        return jsonify({
            'success': True,
            'eu_mix': eu_mix,
            'top_producers': top_producers[:15],
            'country_count': len(top_producers),
            'updated_at': meta.get('updated_at') if meta else None,
            'source': 'Eurostat nrg_bal_c',
        })

    @api_bp.route('/quant/energy/odre-overview')
    def quant_odre_overview():
        """Format Quant Lab: ODRE overview composite France temps reel."""
        mix = redis_get('energy:odre:mix')
        carbon = redis_get('energy:odre:carbon_trend')
        latest = redis_get('energy:odre:latest')
        forecast = redis_get('energy:odre:forecast')
        balance = redis_get('energy:odre:balance')
        meta = redis_get('energy:odre:_meta')

        if not mix and not latest:
            return jsonify({'success': False, 'warming': True}), 503

        current = latest[-1] if latest else {}

        return jsonify({
            'success': True,
            'current_consumption_mw': current.get('consommation'),
            'current_production_mw': current.get('production'),
            'mix': mix,
            'carbon_trend': carbon,
            'forecast_accuracy': forecast,
            'import_export': balance,
            'updated_at': meta.get('updated_at') if meta else None,
            'source': 'ODRE eco2mix national',
        })

    # ------------------------------------------------------------------
    # ODRE — Stockage gaz France (Storengy + Terega)
    # ------------------------------------------------------------------

    @api_bp.route('/odre/gas-storage')
    def odre_gas_storage():
        """ODRE: niveaux stockage gaz France (quotidien, 90 jours)."""
        data = redis_get('energy:odre:gas_storage')
        if data:
            return jsonify({'success': True, 'data': data, 'source': 'ODRE stockage gaz'})
        return jsonify({
            'success': False,
            'error': 'Stockage gaz pas encore en cache',
            'warming': True}), 503

    # ------------------------------------------------------------------
    # ODRE — Mix electrique regional (13 regions)
    # ------------------------------------------------------------------

    @api_bp.route('/odre/regional')
    def odre_regional():
        """ODRE: mix electrique par region France."""
        data = redis_get('energy:odre:regional')
        if data:
            return jsonify({'success': True, 'data': data, 'source': 'ODRE eco2mix regional'})
        return jsonify({
            'success': False,
            'error': 'Mix regional pas encore en cache',
            'warming': True}), 503

    # ------------------------------------------------------------------
    # ODRE — Biomethane (capacites injection trimestrielles)
    # ------------------------------------------------------------------

    @api_bp.route('/odre/biomethane')
    def odre_biomethane():
        """ODRE: capacites injection biomethane France."""
        data = redis_get('energy:odre:biomethane')
        if data:
            return jsonify({'success': True, 'data': data, 'source': 'ODRE registre biomethane'})
        return jsonify({
            'success': False,
            'error': 'Biomethane pas encore en cache',
            'warming': True}), 503

    # ------------------------------------------------------------------
    # ODRE — Overview composite (Quant-Lab format)
    # ------------------------------------------------------------------

    @api_bp.route('/quant/energy/odre-france')
    def quant_odre_france():
        """Quant-Lab: overview composite energie France (elec + gaz + bio)."""
        mix = redis_get('energy:odre:mix')
        gas = redis_get('energy:odre:gas_storage')
        regional = redis_get('energy:odre:regional')
        bio = redis_get('energy:odre:biomethane')
        balance = redis_get('energy:odre:balance')

        if not mix and not gas:
            return jsonify({'success': False, 'warming': True}), 503

        return jsonify({
            'success': True,
            'electricity': {
                'mix': mix,
                'regional': regional,
                'import_export': balance,
            },
            'gas': {
                'storage': gas,
            },
            'biomethane': bio,
            'source': 'ODRE (RTE + Storengy + Terega)',
        })

    return api_bp
