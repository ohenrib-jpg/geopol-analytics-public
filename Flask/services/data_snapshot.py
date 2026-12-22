"""
Data Snapshot — collecte les données live Redis pour enrichir les rapports IA.
Chaque snapshot est un dict horodaté reflétant l'état du marché au moment
de la génération du rapport.
"""
import logging
from datetime import datetime, timezone

logger = logging.getLogger(__name__)


def collect_market_snapshot() -> dict:
    """Collecte un snapshot complet des données marché depuis Redis.

    Retourne un dict avec les sections suivantes (chacune peut être None si indispo) :
    - fear_greed_market: F&G composite {value, classification, components}
    - fear_greed_crypto: F&G crypto {value, classification}
    - vix: {value, change_percent}
    - indices: {symbol: {name, price, change_percent}, ...}
    - commodities: {symbol: {name, price, change_percent}, ...}
    - facteur_z: [{id, z, interp}, ...]
    - flux_risk: {material: {risk_score, region}, ...}
    - snapshot_at: ISO timestamp
    """
    try:
        from Flask.utils.redis_cache import redis_get
    except ImportError:
        logger.warning("[SNAPSHOT] redis_cache indisponible")
        return {'snapshot_at': datetime.now(timezone.utc).isoformat(), 'error': 'redis unavailable'}

    snapshot = {'snapshot_at': datetime.now(timezone.utc).isoformat()}

    # ── Fear & Greed Market (composite) ──
    try:
        mfg = redis_get('economic:market_fear_greed:latest')
        if mfg and isinstance(mfg, dict) and 'value' in mfg:
            snapshot['fear_greed_market'] = {
                'value': mfg['value'],
                'classification': mfg.get('classification', ''),
                'components': mfg.get('components', {}),
                'weights_used': mfg.get('weights_used') or {},      # poids réellement appliqués (ceux des composants disponibles)
                'inputs': mfg.get('inputs') or {},                   # valeurs de marché derrière les sous-scores (absentes des anciens cachés)
                'data_coverage': mfg.get('data_coverage', 0),
                'fetched_at': mfg.get('fetched_at', ''),
            }
    except Exception as e:
        logger.debug("[SNAPSHOT] F&G market: %s", e)

    # ── Fear & Greed Crypto ──
    try:
        cfg = redis_get('economic:fear_greed:latest')
        if cfg and isinstance(cfg, dict):
            snapshot['fear_greed_crypto'] = {
                'value': cfg.get('value'),
                'classification': cfg.get('value_classification', cfg.get('classification', '')),
            }
    except Exception as e:
        logger.debug("[SNAPSHOT] F&G crypto: %s", e)

    # ── VIX ──
    try:
        vix_raw = redis_get('flux:macro:fred:risk')
        if vix_raw and isinstance(vix_raw, dict):
            vix_data = vix_raw.get('data', vix_raw)
            if isinstance(vix_data, dict) and 'VIXCLS' in vix_data:
                vix_info = vix_data['VIXCLS']
                snapshot['vix'] = {
                    'value': float(vix_info.get('latest_value', 0)),
                    'date': vix_info.get('date', ''),
                }
    except Exception as e:
        logger.debug("[SNAPSHOT] VIX: %s", e)

    # ── Indices de marché ──
    try:
        idx_raw = redis_get('flux:prices:yf:all_indices')
        if idx_raw and isinstance(idx_raw, dict):
            inner = idx_raw.get('data', {})
            idx_dict = inner.get('indices', inner) if isinstance(inner, dict) else {}
            indices = {}
            for sym, info in idx_dict.items():
                if not isinstance(info, dict):
                    continue
                indices[sym] = {
                    'name': info.get('name', sym),
                    'price': info.get('current_price', info.get('price', info.get('last', 0))),
                    'change_percent': info.get('change_percent', info.get('change_pct', 0)),
                }
            if indices:
                snapshot['indices'] = indices
    except Exception as e:
        logger.debug("[SNAPSHOT] indices: %s", e)

    # ── Commodités ──
    try:
        com_raw = redis_get('flux:prices:yf:all_materials')
        if com_raw and isinstance(com_raw, dict):
            inner = com_raw.get('data', {})
            com_dict = inner.get('commodities', inner) if isinstance(inner, dict) else {}
            commodities = {}
            for sym, info in com_dict.items():
                if not isinstance(info, dict):
                    continue
                commodities[sym] = {
                    'name': info.get('name', sym),
                    'price': info.get('current_price', info.get('price', info.get('last', 0))),
                    'change_percent': info.get('change_percent', info.get('change_pct', 0)),
                }
            if commodities:
                snapshot['commodities'] = commodities
    except Exception as e:
        logger.debug("[SNAPSHOT] commodités: %s", e)

    # ── Facteur Z (social — dissonance globale RSS vs réseaux) ──
    try:
        fz_social = redis_get('social:facteur_z:latest')
        if fz_social and isinstance(fz_social, dict) and fz_social.get('factor_z') is not None:
            snapshot['facteur_z'] = {
                'history': [{
                    'factor_z': float(fz_social['factor_z']),
                    'interpretation': fz_social.get('interpretation', ''),
                    'tension_level': fz_social.get('tension_level', ''),
                    'computed_at': fz_social.get('computed_at', ''),
                }]
            }
    except Exception as e:
        logger.debug("[SNAPSHOT] Facteur Z social: %s", e)

    # ── Facteur Z sectoriel (Investo) ──
    try:
        fz_raw = redis_get('investo:facteur_z')
        if fz_raw and isinstance(fz_raw, list):
            fz = []
            for s in fz_raw:
                if isinstance(s, dict) and s.get('z') is not None:
                    row = {
                        'id': s.get('id', ''),
                        'z': round(float(s['z']), 2),
                        'interp': s.get('interp', ''),
                        'interp_key': s.get('interp_key', ''),
                    }
                    for src, dst in (('rss', 'rss'), ('social', 'social'), ('rssVol', 'rss_n'), ('socVol', 'social_n')):
                        if isinstance(s.get(src), (int, float)) and not isinstance(s.get(src), bool):
                            row[dst] = s[src]               # sentiment moyen (0-100) et nombre d'articles / de publications
                    fz.append(row)
            if fz:
                snapshot['facteur_z_sectors'] = fz
    except Exception as e:
        logger.debug("[SNAPSHOT] Facteur Z sectors: %s", e)

    # ── Flux Risk Scores (top matériaux) ──
    try:
        from Flask.utils.redis_cache import redis_conn
        r = redis_conn()
        if r:
            risk_keys = []
            for key in r.scan_iter('flux:risk:*', count=100):
                if isinstance(key, bytes):
                    key = key.decode()
                risk_keys.append(key)
            if risk_keys:
                flux_risk = {}
                for rk in risk_keys[:20]:
                    data = redis_get(rk)
                    if data and isinstance(data, dict):
                        parts = rk.split(':')
                        material = parts[2] if len(parts) > 2 else rk
                        region = parts[3] if len(parts) > 3 else 'global'
                        flux_risk[f"{material}:{region}"] = {
                            'risk_score': data.get('risk_score', data.get('score', 0)),
                            'material': material,
                            'region': region,
                        }
                if flux_risk:
                    snapshot['flux_risk'] = flux_risk
    except Exception as e:
        logger.debug("[SNAPSHOT] flux risk: %s", e)

    # ── Quant Lab (Carry Trade CPI, Cascade CCI, Corrélations, Régime) ──
    try:
        quant = {}
        for key, label in [
            ('economic:carry_trade:signals', 'carry_trade'),
            ('economic:cascade_index:signals', 'cascade'),
            ('economic:correlations:signals', 'correlations'),
            ('economic:market_regime:signals', 'regime'),
            ('economic:logistics_stress:signals', 'logistics'),
            ('lsi:transit:volumes', 'transit_volumes'),
            ('lsi:rss:signals', 'rss_maritime'),
            ('lsi:inertia:projections', 'inertia'),
            ('port:occupancy:all', 'port_activity'),
            ('game_theory:ormuz:latest', 'game_theory'),
            ('game_theory:red_sea:latest', 'game_theory_red_sea'),
            ('game_theory:taiwan:latest', 'game_theory_taiwan'),
            ('game_theory:kashmir:latest', 'game_theory_kashmir'),
        ]:
            data = redis_get(key)
            if data and isinstance(data, dict):
                quant[label] = data
        if quant:
            snapshot['quant_lab'] = quant
    except Exception as e:
        logger.debug("[SNAPSHOT] Quant Lab: %s", e)

    # ── Energy Security (ESI per country + OWID G7/RU mix) ──
    try:
        esi_raw = redis_get('energy:esi:all')
        if esi_raw and isinstance(esi_raw, dict):
            snapshot['energy_security'] = esi_raw

        owid_raw = redis_get('energy:owid:g7ru')
        if owid_raw and isinstance(owid_raw, dict):
            snapshot['energy_mix'] = owid_raw

        # ODRE France temps reel
        odre_mix = redis_get('energy:odre:mix')
        if odre_mix and isinstance(odre_mix, dict):
            snapshot['energy_france_realtime'] = {'mix': odre_mix}
            odre_carbon = redis_get('energy:odre:carbon_trend')
            if odre_carbon and isinstance(odre_carbon, list) and odre_carbon:
                snapshot['energy_france_realtime']['carbon_latest'] = odre_carbon[-1]
    except Exception as e:
        logger.debug("[SNAPSHOT] energy: %s", e)

    # ── Macro fondamentaux (IMF WEO + BIS) ──
    try:
        weo = redis_get('economic:imf:weo_snapshot')
        if weo and isinstance(weo, dict) and weo.get('success') and weo.get('data'):
            snapshot['macro_weo'] = weo['data']
    except Exception as e:
        logger.debug("[SNAPSHOT] IMF WEO: %s", e)

    try:
        cg = redis_get('economic:bis:credit_gap')
        if cg and isinstance(cg, dict) and cg.get('success') and cg.get('data'):
            snapshot['macro_credit_gap'] = cg['data']
    except Exception as e:
        logger.debug("[SNAPSHOT] BIS credit_gap: %s", e)

    try:
        reer = redis_get('economic:bis:reer')
        if reer and isinstance(reer, dict) and reer.get('success') and reer.get('data'):
            snapshot['macro_reer'] = reer['data']
    except Exception as e:
        logger.debug("[SNAPSHOT] BIS REER: %s", e)

    try:
        pp = redis_get('economic:bis:property_prices')
        if pp and isinstance(pp, dict) and pp.get('success') and pp.get('data'):
            snapshot['macro_property'] = pp['data']
    except Exception as e:
        logger.debug("[SNAPSHOT] BIS property: %s", e)

    try:
        ct = redis_get('economic:bis:credit_total')
        if ct and isinstance(ct, dict) and ct.get('success') and ct.get('data'):
            snapshot['macro_credit_total'] = ct['data']
    except Exception as e:
        logger.debug("[SNAPSHOT] BIS credit_total: %s", e)

    # ── Maslow Souverain (pyramide FR) ──
    try:
        maslow = redis_get('maslow:fr:pyramid')
        if maslow and isinstance(maslow, dict) and maslow.get('levels'):
            snapshot['maslow_pyramid'] = maslow
    except Exception as e:
        logger.debug("[SNAPSHOT] Maslow: %s", e)

    sections = [k for k in snapshot if k not in ('snapshot_at', 'error')]
    logger.info("[SNAPSHOT] Collecté: %d sections (%s)", len(sections), ', '.join(sections))
    return snapshot


_FG_PROMPT_NAMES = {'vix': 'volatility (VIX)', 'momentum': 'S&P 500 momentum', 'safe_haven': 'safe haven (gold)',
                    'breadth': 'breadth (major indices)', 'factor_z': 'Z-factor dissonance'}


def _fg_components_text(mfg: dict) -> str:
    """Sous-scores du Fear & Greed pour le prompt. « vix=81 » à côté d'un VIX à 15 faisait lire un VIX de 81 : chaque sous-score est
    nommé comme tel, avec la valeur de marché qui l'a produit quand elle est connue."""
    comps = mfg.get('components') or {}
    inputs = mfg.get('inputs') or {}
    weights = mfg.get('weights_used') or {}
    total_w = sum(float(w) for w in weights.values() if isinstance(w, (int, float))) or 0.0
    parts = []
    for k, v in comps.items():
        detail = []
        raw = inputs.get(k)
        if k == 'vix' and isinstance(raw, (int, float)):
            detail.append(f"VIX {raw}")
        elif k == 'momentum' and isinstance(raw, (int, float)):
            detail.append(f"S&P 500 {raw:+.2f}%")
        elif k == 'safe_haven' and isinstance(raw, (int, float)):
            detail.append(f"gold {raw:+.2f}%")
        elif k == 'breadth' and isinstance(raw, (list, tuple)) and len(raw) == 2:
            detail.append(f"{raw[0]} of {raw[1]} indices up")
        elif k == 'factor_z' and isinstance(raw, (int, float)):
            detail.append(f"mean |Z| {raw}")
        if total_w and isinstance(weights.get(k), (int, float)):
            detail.append(f"weight {100 * float(weights[k]) / total_w:.0f}%")
        parts.append(f"{_FG_PROMPT_NAMES.get(k, k)} score={v}" + (f" ({', '.join(detail)})" if detail else ''))
    return ("  Component SCORES from 0 (fear) to 100 (greed) — these are scores, NOT market levels (a low VIX gives a HIGH volatility score): "
            + '; '.join(parts))


def format_snapshot_for_prompt(snapshot: dict, used: list = None) -> str:
    """Formate le snapshot en texte lisible pour injection dans le prompt LLM.
    `used` (liste fournie par l'appelant) reçoit l'identifiant de chaque section réellement écrite dans le texte : la notice
    méthodologique du rapport dit ce que le modèle a lu, pas ce que le cache contenait."""
    lines = []
    mark = used.append if used is not None else (lambda _name: None)
    ts = snapshot.get('snapshot_at', '')
    if ts:
        lines.append(f"DONNÉES MARCHÉ (snapshot {ts[:16]} UTC) :")
    else:
        lines.append("DONNÉES MARCHÉ :")

    # Fear & Greed
    mfg = snapshot.get('fear_greed_market')
    if mfg:
        lines.append(f"- Fear & Greed Market composite : {mfg['value']}/100 ({mfg['classification']})")
        mark('fear_greed_market')
        if mfg.get('components'):
            lines.append(_fg_components_text(mfg))

    cfg = snapshot.get('fear_greed_crypto')
    if cfg and cfg.get('value'):
        lines.append(f"- Fear & Greed Crypto : {cfg['value']}/100 ({cfg['classification']})")
        mark('fear_greed_crypto')

    # VIX
    vix = snapshot.get('vix')
    if vix:
        lines.append(f"- VIX (volatilité) : {vix['value']}")
        mark('vix')

    # Indices
    indices = snapshot.get('indices', {})
    if indices:
        mark('indices')
        lines.append("- Indices majeurs :")
        priority = ['^GSPC', '^DJI', '^IXIC', '^FCHI', '^GDAXI', '^FTSE', '^N225']
        for sym in priority:
            if sym in indices:
                i = indices[sym]
                chg = i.get('change_percent', 0)
                sign = '+' if chg and float(chg) >= 0 else ''
                lines.append(f"  {i['name']} : {i['price']} ({sign}{chg}%)")

    # Commodités
    commodities = snapshot.get('commodities', {})
    if commodities:
        mark('commodities')
        lines.append("- Matières premières :")
        for sym, c in commodities.items():
            chg = c.get('change_percent', 0)
            sign = '+' if chg and float(chg) >= 0 else ''
            lines.append(f"  {c['name']} : {c['price']} ({sign}{chg}%)")

    # Facteur Z global (social)
    fz_social = snapshot.get('facteur_z', {})
    if isinstance(fz_social, dict):
        hist = fz_social.get('history', [])
        if hist and hist[0].get('factor_z') is not None:
            lines.append(f"- Facteur Z global (dissonance RSS/social) : {hist[0]['factor_z']:.2f} ({hist[0].get('interpretation', '')})")
            mark('facteur_z')

    # Facteur Z sectoriel (Investo)
    fz_sectors = snapshot.get('facteur_z_sectors', [])
    if fz_sectors:
        try:
            from Flask.services.report_labels import Z_DIVERGENCE, z_reading
        except ImportError:
            from services.report_labels import Z_DIVERGENCE, z_reading
        z_vals = [abs(s['z']) for s in fz_sectors]
        z_avg = sum(z_vals) / len(z_vals) if z_vals else 0
        lines.append(f"- Facteur Z sectoriel moyen : {z_avg:.2f} (Z = écart entre le sentiment des réseaux sociaux et celui de la presse, "
                     "÷ 20 : écart de sentiments mis à l'échelle, PAS un test statistique ; Z > 0 = réseaux plus positifs que la presse ; "
                     f"|Z| ≥ {Z_DIVERGENCE} = divergence, |Z| ≥ 2 = écart marqué)")
        for s in sorted(fz_sectors, key=lambda x: abs(x['z']), reverse=True)[:3]:
            if abs(s['z']) >= Z_DIVERGENCE:
                lines.append(f"  {s['id']} : Z={s['z']:+.2f} ({z_reading(s['z'], 'fr')})")
        mark('facteur_z_sectors')

    # Flux Risk
    flux = snapshot.get('flux_risk', {})
    if flux:
        lines.append("- Scores de risque supply-chain :")
        sorted_flux = sorted(flux.values(), key=lambda x: x.get('risk_score', 0), reverse=True)
        for f in sorted_flux[:5]:
            lines.append(f"  {f['material']} ({f['region']}) : risque {f['risk_score']}")
        mark('flux_risk')

    # Quant Lab
    quant = snapshot.get('quant_lab', {})
    if quant:
        lines.append("- QUANT LAB :")
        ct = quant.get('carry_trade', {})
        if ct:
            lines.append(f"  Carry Trade CPI : {ct.get('cpi_score', '?')}/100 ({ct.get('cpi_level', '')})")
            mark('carry_trade')
        cc = quant.get('cascade', {})
        if cc:
            lines.append(f"  Crisis Cascade CCI : {cc.get('cci_score', '?')}/100 ({cc.get('cci_level', '')})")
            mark('cascade')
        co = quant.get('correlations', {})
        if co:
            regime = co.get('regime', {})
            lines.append(f"  Corrélations régime : {regime.get('type', '?')} (score {regime.get('score', '?')}/100)")
            mark('correlations')
        mr = quant.get('regime', {})
        if mr:
            lines.append(f"  Market Regime : {mr.get('regime', '?')} (score {mr.get('score', '?')}/100, confiance {mr.get('confidence', '?')}%)")
            mark('regime')
        lsi = quant.get('logistics', {})
        if lsi:
            lines.append(f"  Logistics Stress : {lsi.get('score', '?')}/100 ({lsi.get('level_label', lsi.get('level', '?'))})")
            mark('logistics')
            corridors = lsi.get('corridors', [])
            stressed = [c for c in corridors if c.get('stress', 0) > 30]
            if stressed:
                lines.append(f"  Corridors sous tension : {', '.join(c['label'] + ' (' + str(c['stress']) + ')' for c in stressed[:3])}")
        # Transit cargo mix
        tv = quant.get('transit_volumes', {})
        if tv and tv.get('cargo_mix'):
            mark('transit_volumes')
            cmix = tv['cargo_mix']
            # Top 3 passages par volume avec type dominant
            for p, cats in sorted(cmix.items(), key=lambda x: sum(v.get('count', 0) for v in x[1].values()), reverse=True)[:3]:
                dominant = max(cats.items(), key=lambda x: x[1].get('count', 0))
                lines.append(f"  {p} : {dominant[0]} {dominant[1].get('pct', 0)}% dominant")
        # RSS maritime intelligence (signal prédictif)
        rss_m = quant.get('rss_maritime', {})
        if rss_m and rss_m.get('score', 0) > 5:
            mark('rss_maritime')
            lines.append(f"  RSS prédictif maritime : score {rss_m['score']:.0f}/100 ({rss_m.get('matched_count', 0)} signaux)")
            for p, s in sorted(rss_m.get('passage_scores', {}).items(), key=lambda x: x[1], reverse=True)[:3]:
                lines.append(f"    {p} : tension RSS {s:.0f}")
            for alert in rss_m.get('producer_alerts', [])[:2]:
                lines.append(f"    Producteur {alert['label']} ({alert['type']}) : {alert['articles']} articles")
            for alert in rss_m.get('refiner_alerts', [])[:2]:
                lines.append(f"    Raffineur {alert['label']} ({alert['type']}) : {alert['articles']} articles")
        # Game Theory (Von Neumann + Dempster-Shafer) — multi-scenarios
        gt_scenarios = [
            ('game_theory', 'Ormuz'),
            ('game_theory_red_sea', 'Mer Rouge'),
            ('game_theory_taiwan', 'Taiwan'),
            ('game_theory_kashmir', 'Cachemire'),
        ]
        for gt_key, gt_label in gt_scenarios:
            gt = quant.get(gt_key, {})
            if gt and gt.get('overall_risk'):
                mark('game_theory')
                lines.append(f"  THEORIE DES JEUX ({gt_label}) : risque={gt['overall_risk'].upper()}")
                row_strat = gt.get('row_dominant_strategy') or gt.get('iran_dominant_strategy', {})
                col_strat = gt.get('col_dominant_strategy') or gt.get('us_dominant_strategy', {})
                row_actor = gt.get('row_actor', 'A')
                col_actor = gt.get('col_actor', 'B')
                if row_strat and col_strat:
                    lines.append(f"    Nash: {row_actor}>{row_strat.get('action','')} ({row_strat.get('probability',0):.0%}), {col_actor}>{col_strat.get('action','')} ({col_strat.get('probability',0):.0%})")
                elif gt.get('equilibrium_error'):
                    lines.append(f"    Nash: aucun equilibre calcule ({gt['equilibrium_error']})")
                # Check for deviations
                for actor_id, delta in gt.get('delta_signals', {}).items():
                    if isinstance(delta, (int, float)) and delta > 0.2:
                        lines.append(f"    ALERTE: {actor_id} devie du Nash (delta={delta:.2f})")
                ds = gt.get('ds_confidence', 0)
                lines.append(f"    DS: confiance={ds:.2f}, Bel(escalation)={gt.get('escalation_belief', 0):.2f}")

    # Energy Security
    esi = snapshot.get('energy_security', {})
    if esi:
        mark('energy_security')
        lines.append("- Sécurité énergétique (ESI) :")
        sorted_esi = sorted(esi.items(), key=lambda x: x[1].get('esi', 0) if isinstance(x[1], dict) else 0)
        for country, data in sorted_esi[:8]:
            if isinstance(data, dict) and 'esi' in data:
                lines.append(f"  {country} : ESI {data['esi']:.1f}/100")

    emix = snapshot.get('energy_mix', {})
    if emix:
        mark('energy_mix')
        lines.append("- Mix énergétique (G7+RU) :")
        for country, data in emix.items():
            if isinstance(data, dict):
                parts = []
                for src in ('fossil', 'nuclear', 'renewables', 'hydro'):
                    val = data.get(src)
                    if val is not None:
                        parts.append(f"{src}={val}%")
                if parts:
                    lines.append(f"  {country} : {', '.join(parts)}")

    odre = snapshot.get('energy_france_realtime', {})
    if odre:
        mark('energy_france_realtime')
        lines.append("- France energie temps reel (ODRE) :")
        mix = odre.get('mix', {})
        if mix:
            total = mix.get('total_production_mw', 0)
            lines.append(f"  Production: {total:.0f} MW")
            for src in ('nucleaire', 'eolien', 'solaire', 'hydraulique', 'gaz'):
                pct = mix.get(src, 0)
                if pct > 0.5:
                    lines.append(f"  {src}: {pct:.1f}%")
        carbon = odre.get('carbon_latest', {})
        if carbon:
            lines.append(f"  CO2: {carbon.get('avg_co2', '?')} gCO2/kWh")

    # Macro fondamentaux (IMF WEO)
    weo = snapshot.get('macro_weo', {})
    if weo:
        mark('macro_weo')
        lines.append("- MACRO — PRÉVISIONS FMI (World Economic Outlook) :")
        priority = ['FR', 'US', 'CN', 'DE', 'JP', 'GB', 'RU', 'BR', 'IN', 'AU']
        for iso in priority:
            c = weo.get(iso)
            if not c or not isinstance(c, dict):
                continue
            parts = []
            gdp = c.get('gdp_growth', {})
            if isinstance(gdp, dict) and gdp.get('current') is not None:
                parts.append(f"PIB {gdp['current']}%")
                if gdp.get('next') is not None:
                    parts.append(f"→{gdp['next']}%")
            inf = c.get('inflation', {})
            if isinstance(inf, dict) and inf.get('current') is not None:
                parts.append(f"inflation {inf['current']}%")
            ca = c.get('current_account', {})
            if isinstance(ca, dict) and ca.get('current') is not None:
                parts.append(f"compte courant {ca['current']}% PIB")
            if parts:
                lines.append(f"  {iso} : {', '.join(parts)}")

    # BIS Credit Gap (signal Bâle III)
    cg = snapshot.get('macro_credit_gap', {})
    if cg:
        mark('macro_credit_gap')
        lines.append("- MACRO — BRI Credit Gap (écart crédit/PIB du secteur privé par rapport à sa tendance ; positif = excès de crédit, signal macro-prudentiel Bâle III ; ne mesure pas la dette publique) :")
        alerts = []
        for iso, data in sorted(cg.items()):
            if not isinstance(data, dict):
                continue
            val = data.get('value')
            if val is None:
                continue
            label = ""
            try:
                v = float(val)
                # Signal Bâle III : l'ALERTE vaut pour un écart POSITIF (crédit au-dessus de sa tendance). Un écart négatif
                # = crédit sous sa tendance (désendettement), et n'est ni une alerte ni un indicateur de fragilité budgétaire.
                if v > 10:
                    label = " ⚠ ALERTE : crédit très au-dessus de sa tendance"
                elif v > 2:
                    label = " (crédit au-dessus de sa tendance)"
                elif v < -10:
                    label = " (crédit très en dessous de sa tendance : désendettement, pas un signal d'excès)"
                elif v < -2:
                    label = " (crédit en dessous de sa tendance)"
            except (ValueError, TypeError):
                pass
            lines.append(f"  {iso} : {val} pp{label}")

    # BIS REER
    reer = snapshot.get('macro_reer', {})
    if reer:
        mark('macro_reer')
        lines.append("- MACRO — BRI Taux de change effectif réel (REER, base 2020=100) :")
        for iso, data in sorted(reer.items()):
            if not isinstance(data, dict):
                continue
            val = data.get('latest_value')
            if val is None:
                continue
            label = ""
            try:
                v = float(val)
                if v > 115:
                    label = " (monnaie surévaluée)"
                elif v < 85:
                    label = " (monnaie sous-évaluée)"
            except (ValueError, TypeError):
                pass
            lines.append(f"  {iso} : {val}{label}")

    # BIS Property Prices
    pp = snapshot.get('macro_property', {})
    if pp:
        mark('macro_property')
        lines.append("- MACRO — BRI Prix immobilier résidentiel (indice) :")
        for iso, data in sorted(pp.items()):
            if not isinstance(data, dict):
                continue
            val = data.get('latest_value')
            if val is None:
                continue
            label = ""
            try:
                v = float(val)
                if v > 200:
                    label = " ⚠ bulle potentielle"
                elif v > 150:
                    label = " (élevé)"
            except (ValueError, TypeError):
                pass
            lines.append(f"  {iso} : {val}{label}")

    # BIS Credit Total
    ct_data = snapshot.get('macro_credit_total', {})
    if ct_data:
        mark('macro_credit_total')
        lines.append("- MACRO — BRI Crédit total au secteur non-financier (% PIB) :")
        for iso, data in sorted(ct_data.items()):
            if not isinstance(data, dict):
                continue
            val = data.get('latest_value')
            if val is None:
                continue
            label = ""
            try:
                v = float(val)
                if v > 250:
                    label = " ⚠ dette très élevée"
                elif v > 200:
                    label = " (dette élevée)"
            except (ValueError, TypeError):
                pass
            lines.append(f"  {iso} : {val}%{label}")

    # Maslow Souverain
    maslow = snapshot.get('maslow_pyramid', {})
    if maslow and maslow.get('levels'):
        mark('maslow_pyramid')
        lines.append("- PYRAMIDE MASLOW SOUVERAIN (France) :")
        level_names = {1: 'Subsistance', 2: 'Sécurité', 3: 'Appartenance', 4: 'Estime', 5: 'Réalisation'}
        for n in range(1, 6):
            lv = maslow['levels'].get(n, maslow['levels'].get(str(n), {}))
            if not lv:
                continue
            score = lv.get('score')
            avail = lv.get('n_available', 0)
            total = lv.get('n_total', 0)
            if score is not None:
                lines.append(f"  L{n} {level_names.get(n, '')} : {score}/100 ({avail}/{total} sources)")
        gap = maslow.get('gap')
        tension = maslow.get('tension')
        if gap is not None:
            lines.append(f"  Gap (L5-L1) : {gap} — Tension : {tension}")

    return '\n'.join(lines)
