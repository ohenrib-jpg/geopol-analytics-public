"""
Flask/services/report_blocks.py
Blocs de données des rapports (chiffres clés, jauges, tableaux de marché) : HTML sans couleur en dur pour un fond sombre,
libellés fr/en (report_labels), mise en forme numérique selon la langue.

Remplace les méthodes `_chart_snapshot_*` de chart_generator (audit rapports A2/A3) : leurs couleurs `#e8f4f0`/`rgba(232,244,240,…)`
étaient écrites pour un fond sombre non imprimé, et leurs libellés étaient en français dans un rapport anglais.
Chaque fonction renvoie le HTML d'une figure (`figure()`), ou '' si la donnée manque — jamais un bloc vide ni inventé.
"""

import html as _html
import math
from typing import Dict, List, Optional

try:
    from Flask.services.report_labels import (Z_DIVERGENCE, commodity_name, labels, z_level, z_reading,
                                              z_sector_name)
except ImportError:                                                  # exécution depuis le dossier Flask/
    from services.report_labels import (Z_DIVERGENCE, commodity_name, labels, z_level, z_reading,
                                        z_sector_name)

esc = _html.escape

TONE = {'extreme_fear': '#b83227', 'fear': '#b4530c', 'neutral': '#8a6d00', 'greed': '#1b7f4b', 'extreme_greed': '#0f6a3d'}
STRESS_COLORS = ((80, '#d64533'), (60, '#e8761a'), (40, '#d9a400'), (20, '#2e9e5b'), (0, '#1b7f4b'))


# ── Format des nombres ───────────────────────────────────────────────────────

def fmt_num(value, decimals: int = 2, lang: str = 'fr', signed: bool = False) -> str:
    """5842.3 → « 5 842,30 » (fr, espace insécable fine) / « 5,842.30 » (en)."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return ''
    if math.isnan(v) or math.isinf(v):
        return ''
    text = f'{abs(v):,.{decimals}f}'
    if lang == 'fr':
        text = text.replace(',', ' ').replace('.', ',')
    sign = '−' if v < 0 else ('+' if signed and v > 0 else '')
    return sign + text


def fmt_pct(value, decimals: int = 2, lang: str = 'fr', signed: bool = True) -> str:
    s = fmt_num(value, decimals, lang, signed)
    return f'{s} %' if s else ''


def _num(value) -> Optional[float]:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(v) or math.isinf(v) else v


def _tone(change: Optional[float]) -> str:
    if change is None or change == 0:
        return 'flat'
    return 'up' if change > 0 else 'down'


# ── Enveloppe d'une figure ───────────────────────────────────────────────────

def figure(fig_id: str, title: str, body: str, note: str = '', numbered: bool = True) -> str:
    """Carte de figure. Le titre porte `@@FIGN@@` : le gabarit le remplace par « Figure n — » dans l'ordre de lecture."""
    prefix = '<span class="gp-fig-n">@@FIGN@@</span>' if numbered else ''
    note_html = f'<p class="gp-fig-note">{note}</p>' if note else ''
    return (f'<div class="gp-fig" data-chart-id="{esc(fig_id, quote=True)}">'
            f'<div class="gp-fig-title">{prefix}{esc(title)}</div>{body}{note_html}</div>')


def _snap_note(snapshot: dict, L: dict, source: str = '', note: str = '') -> str:
    ts = esc((snapshot.get('snapshot_at') or '')[:16].replace('T', ' '))
    parts = [L['data_as_of'].format(ts=ts)] if ts else []
    if note:
        parts.append(esc(note))
    if source:
        parts.append(f"{L['source']}{L['colon']}{esc(source)}")
    return ' — '.join(parts)


# ── Jauge Fear & Greed ───────────────────────────────────────────────────────

def fear_greed(snapshot: dict, lang: str) -> str:
    L = labels(lang)
    mfg = (snapshot or {}).get('fear_greed_market')
    if not mfg or _num(mfg.get('value')) is None:
        return ''
    value = max(0.0, min(100.0, _num(mfg['value'])))
    if value <= 25:
        key = 'extreme_fear'
    elif value <= 45:
        key = 'fear'
    elif value <= 55:
        key = 'neutral'
    elif value <= 75:
        key = 'greed'
    else:
        key = 'extreme_greed'
    color = TONE[key]
    label = L[f'fg_{key}']
    cx, cy, r = 150, 140, 110
    angle = math.pi * (1 - value / 100)
    nx, ny = cx + (r - 25) * math.cos(angle), cy - (r - 25) * math.sin(angle)

    def arc_point(frac):
        a = math.pi * (1 - frac)
        return cx + r * math.cos(a), cy - r * math.sin(a)

    arcs = ''
    for f0, f1, col in ((0, .25, '#d64533'), (.25, .5, '#e8761a'), (.5, .75, '#d9a400'), (.75, 1, '#2e9e5b')):
        x0, y0 = arc_point(f0)
        x1, y1 = arc_point(f1)
        arcs += (f'<path d="M {x0:.1f} {y0:.1f} A {r} {r} 0 0 1 {x1:.1f} {y1:.1f}" fill="none" stroke="{col}" '
                 f'stroke-width="20" stroke-linecap="butt"/>')
    svg = (f'<svg viewBox="0 0 300 200" width="320" role="img" aria-label="{esc(L["fig_fear_greed"])} {value:.0f}/100">'
           f'{arcs}<line x1="{cx}" y1="{cy}" x2="{nx:.1f}" y2="{ny:.1f}" stroke="#14213d" stroke-width="3" stroke-linecap="round"/>'
           f'<circle cx="{cx}" cy="{cy}" r="7" fill="#14213d"/>'
           f'<text x="{cx}" y="{cy + 40}" text-anchor="middle" font-size="30" font-weight="bold" fill="{color}">{value:.0f}</text>'
           f'<text x="{cx}" y="{cy + 58}" text-anchor="middle" font-size="12" fill="#3b4a63">{esc(label)}</text>'
           f'<text x="{cx - r}" y="{cy + 16}" font-size="10" fill="#5f6c7d" text-anchor="middle">{esc(L["fg_axis_left"])}</text>'
           f'<text x="{cx + r}" y="{cy + 16}" font-size="10" fill="#5f6c7d" text-anchor="middle">{esc(L["fg_axis_right"])}</text>'
           '</svg>')
    weights = {k: w for k, w in ((mfg.get('weights_used') or {}).items()) if _num(w)}
    total_w = sum(_num(w) for w in weights.values())
    inputs = mfg.get('inputs') or {}
    rows = ''
    for k, v in (mfg.get('components') or {}).items():
        cv = _num(v)
        if cv is None:
            continue
        bar = '#d64533' if cv < 40 else '#d9a400' if cv < 60 else '#2e9e5b'
        name = L.get(f'fg_comp_{k}') or k.replace('_', ' ').title()
        detail = [t for t in (_fg_input(k, inputs.get(k), L, lang),
                              L['fg_weight'].format(w=f'{100 * _num(weights[k]) / total_w:.0f}') if k in weights else '') if t]
        sub = f'<div class="gp-gauge-sub">{esc(" · ".join(detail))}</div>' if detail else ''
        rows += (f'<div class="gp-gauge-row"><div class="gp-gauge-head"><span>{esc(name)}</span>'
                 f'<b>{cv:.0f}</b></div><div class="gp-bar"><i style="width:{max(0, min(100, cv)):.0f}%;background:{bar}"></i></div>{sub}</div>')
    notes = [L['fg_note']] + ([L['fg_note_weights']] if total_w and any(k in weights for k in (mfg.get('components') or {})) else [])
    coverage = _num(mfg.get('data_coverage'))
    if coverage is not None and 0 < coverage < 100:
        notes.append(L['fg_coverage'].format(c=f'{coverage:.0f}'))
    return figure('fear_greed_gauge', L['fig_fear_greed'], svg + (f'<div style="margin-top:10px">{rows}</div>' if rows else ''),
                  _snap_note(snapshot, L, note=' '.join(notes)))


def _fg_input(key: str, raw, L: dict, lang: str) -> str:
    """Valeur de marché qui a produit un sous-score (absente des anciens caches : alors rien n'est affiché, jamais une valeur
    reconstituée)."""
    if raw is None or isinstance(raw, bool):
        return ''
    if key == 'breadth':
        if isinstance(raw, (list, tuple)) and len(raw) == 2 and all(_num(x) is not None for x in raw):
            return L['fg_in_breadth'].format(up=int(raw[0]), n=int(raw[1]))
        return ''
    v = _num(raw)
    if v is None or f'fg_in_{key}' not in L:
        return ''
    text = fmt_pct(v, 2, lang) if key in ('momentum', 'safe_haven') else fmt_num(v, 2, lang)
    return L[f'fg_in_{key}'].format(v=text)


# ── Tableaux de cours ────────────────────────────────────────────────────────

def _price_rows(items: Dict[str, dict], order: List[str], limit: int, lang: str, names_by_symbol: bool = False) -> str:
    rows = []
    for sym in order[:limit]:
        info = items[sym]
        price, chg = _num(info.get('price')), _num(info.get('change_percent')) or 0.0
        if price is None or price == 0:
            continue                                                    # pas de cours : pas de ligne
        cls = 'pos' if chg > 0 else 'neg' if chg < 0 else ''
        arrow = '▲' if chg > 0 else '▼' if chg < 0 else '■'
        name = commodity_name(sym, str(info.get('name', sym)), lang) if names_by_symbol else str(info.get('name', sym))
        rows.append(f'<tr><td>{esc(name)}</td><td class="num">{fmt_num(price, 2, lang)}</td>'
                    f'<td class="num {cls}">{arrow} {fmt_pct(chg, 2, lang)}</td></tr>')
    return ''.join(rows)


def indices_table(snapshot: dict, lang: str) -> str:
    L = labels(lang)
    indices = (snapshot or {}).get('indices') or {}
    if not indices:
        return ''
    priority = ['^GSPC', '^DJI', '^IXIC', '^FCHI', '^GDAXI', '^FTSE', '^N225', '^HSI']
    order = [s for s in priority if s in indices] + [s for s in indices if s not in priority]
    rows = _price_rows(indices, order, 12, lang)
    vix = _num(((snapshot or {}).get('vix') or {}).get('value'))
    if vix:
        level = L['vol_high'] if vix > 25 else L['vol_mod'] if vix > 18 else L['vol_low']
        cls = 'neg' if vix > 25 else ''
        rows += (f'<tr><td><b>{esc(L["vix_label"])}</b></td><td class="num">{fmt_num(vix, 2, lang)}</td>'
                 f'<td class="num {cls}">{esc(level)}</td></tr>')
    if not rows:
        return ''
    table = (f'<table class="gp-table"><thead><tr><th>{esc(L["col_index"])}</th><th class="num">{esc(L["col_level"])}</th>'
             f'<th class="num">{esc(L["col_change"])}</th></tr></thead><tbody>{rows}</tbody></table>')
    return figure('snapshot_indices', L['fig_indices'], table, _snap_note(snapshot, L, L['source_yahoo_fred']))


def commodities_table(snapshot: dict, lang: str) -> str:
    L = labels(lang)
    commodities = (snapshot or {}).get('commodities') or {}
    if not commodities:
        return ''
    rows = _price_rows(commodities, list(commodities), 30, lang, names_by_symbol=True)
    if not rows:
        return ''
    table = (f'<table class="gp-table"><thead><tr><th>{esc(L["col_commodity"])}</th><th class="num">{esc(L["col_level"])}</th>'
             f'<th class="num">{esc(L["col_change"])}</th></tr></thead><tbody>{rows}</tbody></table>')
    return figure('snapshot_commodities', L['fig_commodities'], table, _snap_note(snapshot, L, L['source_yahoo']))


# ── Facteur Z ────────────────────────────────────────────────────────────────

def _z_signed(z: float, lang: str) -> str:
    return fmt_num(z, 2, lang, signed=True)


def facteur_z(snapshot: dict, lang: str) -> str:
    L = labels(lang)
    fz = [s for s in ((snapshot or {}).get('facteur_z_sectors') or []) if _num(s.get('z')) is not None]
    if not fz:
        return ''
    ordered = sorted(fz, key=lambda s: abs(_num(s['z'])), reverse=True)
    rows = []
    for s in ordered:
        z = _num(s['z'])
        level = z_level(z)
        cls = 'strong' if level == 'marked' else 'mid' if level == 'divergence' else ''
        color = '#d64533' if level == 'marked' else '#e8761a' if level == 'divergence' else '#8895a7'
        volumes = ''
        if _num(s.get('rss_n')) is not None and _num(s.get('social_n')) is not None:
            volumes = (f'<br><span class="gp-src-meta">'
                       f'{esc(L["z_volumes"].format(r=fmt_num(s["rss_n"], 0, lang), s=fmt_num(s["social_n"], 0, lang)))}</span>')
        rows.append(f'<tr class="{cls}"><td>{esc(z_sector_name(str(s.get("id", "?")), lang))}</td>'
                    f'<td><div style="display:flex;align-items:center;gap:8px"><div class="gp-bar" style="flex:1">'
                    f'<i style="width:{min(abs(z) / 3 * 100, 100):.0f}%;background:{color}"></i></div>'
                    f'<b style="min-width:48px;text-align:right">{_z_signed(z, lang)}</b></div></td>'
                    f'<td>{esc(z_reading(z, lang))}{volumes}</td></tr>')
    z_avg = sum(abs(_num(s['z'])) for s in fz) / len(fz)
    top = ordered[0]
    marked = [s for s in ordered if z_level(_num(s['z'])) == 'marked']
    top_name, top_z = z_sector_name(str(top.get('id', '?')), lang), _z_signed(_num(top['z']), lang)
    if marked:
        status = L['z_st_marked'].format(list=', '.join(f'{z_sector_name(str(s.get("id", "?")), lang)} ({_z_signed(_num(s["z"]), lang)})'
                                                       for s in marked))
    elif abs(_num(top['z'])) >= Z_DIVERGENCE:
        status = L['z_st_div'].format(name=top_name, z=top_z)
    else:
        status = L['z_st_none'].format(name=top_name, z=top_z)
    table = (f'<p class="gp-kv"><strong>{esc(L["z_mean"].format(z=fmt_num(z_avg, 2, lang)))}</strong></p>'
             f'<p class="gp-z-status">{esc(status)}</p>'
             f'<table class="gp-table"><thead><tr><th>{esc(L["col_sector"])}</th><th>{esc(L["col_z"])}</th>'
             f'<th>{esc(L["col_interp"])}</th></tr></thead><tbody>{"".join(rows)}</tbody></table>')
    return figure('facteur_z_table', L['fig_facteur_z'], table, _snap_note(snapshot, L, note=L['z_note']))


def zfactor_methodology(lang: str, sector: bool = True, feeds_fear_greed: bool = False, has_global: bool = False) -> str:
    """Résumé de la méthode du Facteur Z, en fin de rapport (après les sources). Chaque paragraphe n'apparaît que si le rapport
    utilise réellement ce que celui-ci décrit : le tableau sectoriel, son rôle dans le Fear & Greed, le Facteur Z global."""
    L = labels(lang)
    paras = ([L['zm_sector'], L['zm_scale']] if sector else []) + ([L['zm_feed']] if feeds_fear_greed else []) \
        + ([L['zm_global']] if has_global else [])
    if not paras:
        return ''
    return f'<section class="gp-zmethod"><h2>{esc(L["zm_title"])}</h2>' + ''.join(f'<p>{esc(p)}</p>' for p in paras) + '</section>'


# ── Jauges Quant Lab et sécurité énergétique ─────────────────────────────────

def _stress_color(v: float) -> str:
    for threshold, color in STRESS_COLORS:
        if v >= threshold:
            return color
    return STRESS_COLORS[-1][1]


def _gauge(value, label: str, level: str = '', color_fn=None) -> str:
    v = _num(value)
    if v is None:
        return ''
    color = (color_fn or _stress_color)(v)
    suffix = f' — {esc(str(level))}' if level else ''
    return (f'<div class="gp-gauge-row"><div class="gp-gauge-head"><span>{esc(label)}</span>'
            f'<b style="color:{color}">{v:.0f}/100{suffix}</b></div>'
            f'<div class="gp-bar"><i style="width:{max(0, min(100, v)):.0f}%;background:{color}"></i></div></div>')


def _regime_color(v: float) -> str:
    return '#d64533' if v >= 75 else '#e8761a' if v >= 55 else '#d9a400' if v >= 35 else '#2e9e5b'


def quant_lab(snapshot: dict, lang: str) -> str:
    L = labels(lang)
    quant = (snapshot or {}).get('quant_lab') or {}
    if not quant:
        return ''
    bars = []
    ct = quant.get('carry_trade') or {}
    if ct:
        bars.append(_gauge(ct.get('cpi_score', 0), L['q_carry'], ct.get('cpi_level', '')))
    cc = quant.get('cascade') or {}
    if cc:
        bars.append(_gauge(cc.get('cci_score', 0), L['q_cascade'], cc.get('cci_level', '')))
    co = quant.get('correlations') or {}
    if co:
        regime = co.get('regime') or {}
        bars.append(_gauge(regime.get('score', 0), L['q_corr'], regime.get('type', ''), _regime_color))
    mr = quant.get('regime') or {}
    if mr:
        bars.append(_gauge(mr.get('score', 0), L['q_regime'], mr.get('regime', ''), _regime_color))
    lsi = quant.get('logistics') or {}
    if lsi:
        bars.append(_gauge(lsi.get('score', 0), L['q_logistics'], lsi.get('level_label', lsi.get('level', ''))))
    bars = [b for b in bars if b]
    if not bars:
        return ''
    signals = []
    for key in ('carry_trade', 'cascade', 'correlations', 'regime', 'logistics'):
        sigs = (quant.get(key) or {}).get('signals', [])
        if isinstance(sigs, list):
            signals.extend(s if isinstance(s, dict) else {'type': s} for s in sigs if isinstance(s, (dict, str)))
    sig_html = ''
    if signals:
        chips = ''.join(f'<span style="display:inline-block;border:1px solid #b9c4d3;border-radius:4px;padding:1px 7px;'
                        f'margin:2px;font-size:11px">{esc(str(s.get("type", s.get("signal", "?"))))}</span>' for s in signals[:8])
        sig_html = f'<p class="gp-kv"><strong>{esc(L["signals_active"])} :</strong> {chips}</p>'
    trans = []
    for t in (mr.get('transitions') or [])[:3]:
        if isinstance(t, dict):
            desc = esc(str(t.get('description', t.get('transition', ''))))
            prob = t.get('probability', '')
            trans.append(f'<li>{desc}{f" ({esc(str(prob))})" if prob else ""}</li>')
    trans_html = (f'<p class="gp-kv"><strong>{esc(L["transitions_next"])} :</strong></p><ul>{"".join(trans)}</ul>') if trans else ''
    return figure('quant_lab_summary', L['fig_quant_lab'], ''.join(bars) + sig_html + trans_html,
                  _snap_note(snapshot, L, L['snapshot_redis']))


def energy_security(snapshot: dict, lang: str) -> str:
    L = labels(lang)
    energy = (snapshot or {}).get('energy_security') or {}
    if not energy:
        return ''
    countries = [('US', 'États-Unis', 'United States'), ('GB', 'Royaume-Uni', 'United Kingdom'), ('FR', 'France', 'France'),
                 ('DE', 'Allemagne', 'Germany'), ('IT', 'Italie', 'Italy'), ('CA', 'Canada', 'Canada'),
                 ('JP', 'Japon', 'Japan'), ('RU', 'Russie', 'Russia')]
    bars = []
    for code, name_fr, name_en in countries:
        data = energy.get(code) or {}
        score = data.get('esi_score', data.get('score'))
        if score is not None:
            bars.append(_gauge(score, f'{name_fr if lang == "fr" else name_en} ({code})', data.get('level', data.get('esi_level', ''))))
    bars = [b for b in bars if b]
    if not bars:
        return ''
    return figure('energy_stress_gauge', L['fig_energy'], ''.join(bars), _snap_note(snapshot, L, L['snapshot_redis']))


# ── Chiffres clés (calculés par le code, jamais par le modèle) ───────────────

def _kpi(label: str, value: str, delta_text: str = '', tone: str = 'flat') -> str:
    delta = f'<div class="gp-kpi-delta {tone}">{esc(delta_text)}</div>' if delta_text else ''
    return (f'<div class="gp-kpi"><div class="gp-kpi-label">{esc(label)}</div>'
            f'<div class="gp-kpi-value">{esc(value)}</div>{delta}</div>')


def _find(items: Dict[str, dict], symbols: List[str], names: List[str]) -> Optional[dict]:
    for s in symbols:
        if s in items:
            return items[s]
    for info in items.values():
        n = str(info.get('name', '')).lower()
        if any(w in n for w in names):
            return info
    return None


def key_figures(snapshot: dict, report_type: str, lang: str, corpus_stats: Optional[dict] = None,
                sentiment: Optional[dict] = None, cited: int = 0, chains: int = 0) -> str:
    """Bandeau de chiffres clés. Économie : marchés (instantané). Géopolitique : indicateurs du corpus. Une valeur absente
    n'est pas affichée."""
    L = labels(lang)
    cards: List[str] = []
    snap = snapshot or {}
    economic = report_type in ('economique-strategique', 'economique', 'synthese')
    if economic and snap and not snap.get('error'):
        fg = snap.get('fear_greed_market')
        if fg and _num(fg.get('value')) is not None:
            v = _num(fg['value'])
            key = 'extreme_fear' if v <= 25 else 'fear' if v <= 45 else 'neutral' if v <= 55 else 'greed' if v <= 75 else 'extreme_greed'
            cards.append(_kpi(L['kpi_fear_greed'], f'{v:.0f}/100', L[f'fg_{key}'], 'down' if v <= 45 else 'up' if v > 55 else 'flat'))
        vix = _num((snap.get('vix') or {}).get('value'))
        if vix:
            cards.append(_kpi(L['kpi_vix'], fmt_num(vix, 2, lang),
                              L['vol_high'] if vix > 25 else L['vol_mod'] if vix > 18 else L['vol_low'],
                              'down' if vix > 25 else 'flat'))
        indices = snap.get('indices') or {}
        for sym, key, names in (('^GSPC', 'kpi_sp500', ['s&p']), ('^FCHI', 'kpi_cac40', ['cac'])):
            info = _find(indices, [sym], names)
            if info and _num(info.get('price')):
                chg = _num(info.get('change_percent')) or 0.0
                cards.append(_kpi(L[key], fmt_num(info['price'], 0, lang), fmt_pct(chg, 2, lang), _tone(chg)))
        commodities = snap.get('commodities') or {}
        for syms, key, names in ((['BZ=F'], 'kpi_brent', ['brent']), (['GC=F'], 'kpi_gold', ['gold', ' or'])):
            info = _find(commodities, syms, names)
            if info and _num(info.get('price')):
                chg = _num(info.get('change_percent')) or 0.0
                cards.append(_kpi(L[key], fmt_num(info['price'], 2, lang), fmt_pct(chg, 2, lang), _tone(chg)))
    stats = corpus_stats or {}
    if not economic or len(cards) < 3:
        if stats.get('selected'):
            cards.append(_kpi(L['kpi_articles'], str(stats['selected']), L['meta_window'].format(hours=stats.get('window_hours', '')), 'flat'))
        sc = sentiment or {}
        scored = sum(sc.get(k, 0) for k in ('positive', 'neutral_positive', 'neutral', 'neutral_negative', 'negative'))
        if scored:
            neg = sc.get('negative', 0) + sc.get('neutral_negative', 0)
            cards.append(_kpi(L['kpi_negative'], f'{neg / scored * 100:.0f} %', '', 'flat'))
        if cited:
            cards.append(_kpi(L['kpi_cited'], str(cited), '', 'flat'))
        if chains:
            cards.append(_kpi(L['kpi_causal'], str(chains), '', 'flat'))
    if not cards:
        return ''
    return f'<div class="gp-kpis">{"".join(cards[:6])}</div>'
