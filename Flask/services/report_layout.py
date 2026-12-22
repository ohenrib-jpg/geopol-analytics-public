"""
Flask/services/report_layout.py
Mise en page du corps du rapport : placement des figures dans le texte, scénarios en cartes, chaînes causales en composants.

Audit rapports A1 : les quatre graphiques étaient regroupés en tête du rapport, sans lien avec le texte, parce que leur place
dépendait de repères `<!-- CHART:id -->` que le modèle devait poser (instruction facultative : « si vous hésitez, n'insérez
rien »). Maintenant, le PLAN est dans le code : chaque figure est rattachée à la section qui en parle, après son premier
paragraphe. Un repère valide posé par le modèle est respecté ; un repère inconnu est retiré ; aucune figure ne disparaît.
"""

import html as _html
import re
from typing import Dict, List, Optional, Tuple

try:
    from Flask.services.report_labels import labels
except ImportError:                                                  # exécution depuis le dossier Flask/
    from services.report_labels import labels

esc = _html.escape

# Numéro de la section (dans la structure imposée au modèle) qui accueille chaque figure, par famille de rapport.
# Économie : 1 synthèse · 2 indicateurs · 3 matières premières · 4 régions · 5 scénarios · 6 signaux faibles · 7 veille.
# Géopolitique : 1 synthèse · 2 zones de tension · 3 cyber · 4 rapports de force · 5 scénarios · 6 signaux faibles · 7 veille.
CHART_PLAN = {
    'eco': {
        'fear_greed_gauge': 2, 'snapshot_indices': 2, 'market_indices': 2, 'quant_lab_summary': 2,
        'snapshot_commodities': 3, 'commodities_evolution': 3, 'energy_stress_gauge': 3,
        'facteur_z_table': 6, 'sentiment_timeline': 6, 'sentiment_distribution': 6, 'theme_distribution': 6,
    },
    'geo': {
        'sentiment_timeline': 2, 'sentiment_distribution': 2, 'theme_distribution': 2,
        'energy_stress_gauge': 4, 'quant_lab_summary': 4, 'fear_greed_gauge': 4,
        'facteur_z_table': 6, 'snapshot_indices': 4, 'snapshot_commodities': 4, 'market_indices': 4,
        'commodities_evolution': 4,
    },
}
FAMILY = {'economique-strategique': 'eco', 'economique': 'eco', 'synthese': 'eco',
          'geopolitique-securite': 'geo', 'geopolitique': 'geo', 'securite': 'geo'}
COMPACT = {'fear_greed_gauge', 'snapshot_indices', 'snapshot_commodities', 'quant_lab_summary', 'energy_stress_gauge',
           'sentiment_distribution'}

_CHART_PH = re.compile(r'<p>@@CHART-([A-Za-z0-9_]+)@@</p>')
_CAUSAL_PH = re.compile(r'<p>@@CAUSAL-(\d+)@@</p>')


def target_section(report_type: str, chart_id: str, n_sections: int) -> int:
    """Indice (1-based) de la section d'accueil d'une figure ; borné au nombre de sections réelles."""
    plan = CHART_PLAN[FAMILY.get(report_type, 'geo')]
    n = plan.get(chart_id, 2)
    return max(1, min(n, max(n_sections, 1)))


def _after_first_paragraph(section_html: str, insert: str) -> str:
    i = section_html.find('</p>')
    if i < 0:
        return section_html + insert
    i += len('</p>')
    return section_html[:i] + insert + section_html[i:]


def _rows(figures: List[Tuple[str, str]]) -> str:
    """Regroupe les figures compactes par deux (rangée), laisse les larges seules."""
    out, buf = [], []
    for fig_id, html in figures:
        if fig_id in COMPACT:
            buf.append(html)
            if len(buf) == 2:
                out.append(f'<div class="gp-figrow">{"".join(buf)}</div>')
                buf = []
        else:
            if buf:
                out.append(buf.pop())
            out.append(html)
    if buf:
        out.append(buf[0])
    return ''.join(out)


def place_figures(section_htmls: List[str], figures: Dict[str, str], report_type: str,
                  extra: Optional[List[Tuple[str, str, int]]] = None) -> Tuple[List[str], dict]:
    """Insère les figures dans le HTML des sections. `extra` = [(id, html, indice de section)] pour les figures dont la
    place vient du texte (observations satellite). Retourne (sections, {'by_marker': [...], 'by_plan': [...], 'dropped': [...]})."""
    sections = list(section_htmls)
    placed_by_marker: List[str] = []
    unplaced = dict(figures)

    # 1. repères du modèle : respectés quand l'identifiant existe et n'est pas déjà placé
    for i, html in enumerate(sections):
        def repl(m):
            fig_id = m.group(1)
            if fig_id in unplaced:
                placed_by_marker.append(fig_id)
                return unplaced.pop(fig_id)
            return ''                                                  # repère inconnu ou doublon : retiré, sans bruit ni trou
        sections[i] = _CHART_PH.sub(repl, html)

    # 2. plan du code : le reste, section par section
    by_section: Dict[int, List[Tuple[str, str]]] = {}
    order = ['fear_greed_gauge', 'snapshot_indices', 'market_indices', 'quant_lab_summary', 'snapshot_commodities',
             'commodities_evolution', 'energy_stress_gauge', 'sentiment_timeline', 'sentiment_distribution',
             'theme_distribution', 'facteur_z_table']
    ids = sorted(unplaced, key=lambda k: (order.index(k) if k in order else 99, k))
    placed_by_plan = []
    if sections:
        for fig_id in ids:
            idx = target_section(report_type, fig_id, len(sections))
            by_section.setdefault(idx, []).append((fig_id, unplaced[fig_id]))
            placed_by_plan.append(fig_id)
        for idx, figs in by_section.items():
            sections[idx - 1] = _after_first_paragraph(sections[idx - 1], _rows(figs))
    dropped = [] if sections else ids                                  # aucun texte : rien où accrocher (signalé, pas caché)

    # 3. figures dont la place vient du texte (satellite) : fin de la section qui parle du lieu
    for fig_id, html, idx in (extra or []):
        if sections:
            k = max(1, min(idx, len(sections))) - 1
            sections[k] = sections[k] + html
            placed_by_plan.append(fig_id)
    return sections, {'by_marker': placed_by_marker, 'by_plan': placed_by_plan, 'dropped': dropped}


def number_figures(html: str, lang: str) -> str:
    """Remplace chaque @@FIGN@@ par « Figure n — » dans l'ordre de lecture du document."""
    L = labels(lang)
    counter = iter(range(1, 1000))
    return re.sub(r'@@FIGN@@', lambda m: f"{L['fig_prefix']} {next(counter)} — ", html)


# ── Chaînes causales en composants ───────────────────────────────────────────

MAX_SOURCE_LINKS = 6


def _chip(css: str, label: str, value: str, tip: str = '') -> str:
    title = f' title="{esc(tip, quote=True)}"' if tip else ''
    return f'<span class="gp-chip {css}"{title}><b>{esc(label)}</b> {value}</span>'


def causal_meta(chain: dict, lang: str) -> str:
    """Pastilles sous une relation causale : type de relation (déclaré par le modèle), corroboration (calculée par le système
    d'après les articles cités dans le paragraphe), sources (renvois d'annexe) et confiance du modèle. Une pastille dont la donnée
    manque n'est pas affichée : rien n'est déduit. Info-bulle au survol sur le web ; le PDF garde les libellés courts, la notice
    méthodologique explique chaque terme."""
    L = labels(lang)
    chips = []
    relation = chain.get('relation')
    if relation in ('causal', 'precursor', 'association'):
        chips.append(_chip(f'gp-rel {relation}', L['cr_label'], esc(L[f'cr_{relation}']), L[f'cr_{relation}_tip']))
    level = chain.get('corroboration')
    if level:
        n, k = int(chain.get('n_sources') or 0), int(chain.get('n_fragile') or 0)
        if level == 'none':
            text = L['cco_none']
        elif level == 'fragile':
            text = L['cco_fragile']
        else:
            text = L['cco_one'] if n == 1 else L['cco_n'].format(n=n)
            if k:
                text += f' ({L["cco_of_which"].format(k=k)})'
        chips.append(_chip(f'gp-corr {level}', L['cco_label'], esc(text), L['cco_tip']))
    sources = [int(x) for x in (chain.get('sources') or [])]
    if sources:
        links = ' '.join(f'<a href="#src-{n}">[{n}]</a>' for n in sources[:MAX_SOURCE_LINKS])
        if len(sources) > MAX_SOURCE_LINKS:
            links += f' +{len(sources) - MAX_SOURCE_LINKS}'
        chips.append(_chip('gp-srcs', L['cs_label'], links))
    conf = chain.get('confidence')
    if conf in ('high', 'medium', 'low'):
        chips.append(_chip(f'gp-conf {conf}', L['cf_label'], esc(L[f'cf_{conf}']), L['cf_tip']))
    return f'<div class="gp-causal-meta">{"".join(chips)}</div>' if chips else ''


def causal_component(chain: dict, lang: str) -> str:
    L = labels(lang)
    arrow = re.compile(r'\s*(?:-+>|=+>|—>)\s*')                      # « a -> b » écrit par le modèle dans la conséquence
    chain = dict(chain, cause=arrow.sub(' → ', chain['cause']), effect=arrow.sub(' → ', chain['effect']))
    attrs = ''.join(f' data-{k}="{esc(str(chain.get(src) or ""), quote=True)}"'
                    for k, src in (('confidence', 'confidence'), ('relation', 'relation'), ('corroboration', 'corroboration')))
    return (f'<div class="gp-causal"{attrs}><div class="gp-causal-main">'
            f'<div class="gp-causal-part"><span class="gp-causal-label">{esc(L["causal_cause"])}</span>{esc(chain["cause"])}</div>'
            '<div class="gp-causal-arrow" aria-hidden="true">→</div>'
            f'<div class="gp-causal-part"><span class="gp-causal-label">{esc(L["causal_effect"])}</span>{esc(chain["effect"])}</div>'
            f'</div>{causal_meta(chain, lang)}</div>')


def render_causal(html: str, chains: List[dict], lang: str) -> str:
    by_n = {c['n']: c for c in chains}
    return _CAUSAL_PH.sub(lambda m: causal_component(by_n[int(m.group(1))], lang) if int(m.group(1)) in by_n else '', html)


# ── Scénarios en cartes ──────────────────────────────────────────────────────

_H3 = re.compile(r'<h3>(.*?)</h3>', re.S)
_KV = re.compile(r'<p class="gp-kv">(.*?)</p>', re.S)
_LABEL_NAMES = {
    'likelihood': ['likelihood', 'probability', 'probabilite', 'probable', 'estimated probability', 'probabilite estimee'],
    'horizon': ['horizon', 'time horizon', 'horizon temporel', 'horizon de temps'],
}


def _fold(s: str) -> str:
    import unicodedata
    return ''.join(c for c in unicodedata.normalize('NFKD', s) if not unicodedata.combining(c)).lower()


def _kv_split(inner: str) -> Tuple[str, str]:
    """('likelihood', 'valeur') depuis `<strong>Likelihood :</strong> likely — …`, sinon ('', texte)."""
    m = re.match(r'\s*<strong>\s*([^<:]{2,60}?)\s*:?\s*</strong>\s*:?\s*(.*)$', inner, re.S)
    if not m:
        return '', inner
    name = _fold(m.group(1)).strip(' :')
    for key, names in _LABEL_NAMES.items():
        if name in names:
            return key, m.group(2).strip()
    return '', inner


def _level(text: str, lang: str) -> Tuple[str, str]:
    """(classe, libellé) du niveau de probabilité lu dans le texte libre ('likely — signaux convergents…')."""
    L = labels(lang)
    t = _fold(re.sub(r'<[^>]+>', '', text))
    first = t.split('—')[0].split(' - ')[0].split('.')[0]
    if any(w in first for w in ('peu probable', 'unlikely', 'improbable', 'low')):
        return 'unlikely', L['lik_unlikely']
    if any(w in first for w in ('plausible', 'medium', 'moderate', 'moyen')):
        return 'plausible', L['lik_plausible']
    if any(w in first for w in ('probable', 'likely', 'high', 'eleve', 'haute')):
        return 'probable', L['lik_probable']
    return '', ''


def decorate_scenarios(section_html: str, lang: str) -> Tuple[str, int]:
    """Transforme chaque `<h3>Scénario …</h3>` suivi de lignes `**Libellé :** valeur` en carte, et ajoute un tableau de synthèse
    avant la première carte. Retourne (html, nombre de cartes). Une section sans ce format reste telle quelle."""
    L = labels(lang)
    pos, out, cards = 0, [], []
    for m in _H3.finditer(section_html):
        if m.start() < pos:
            continue
        # lignes « kv » consécutives qui suivent le titre
        rest = section_html[m.end():]
        kvs, consumed = [], 0
        while True:
            mm = re.match(r'\s*' + _KV.pattern, rest[consumed:], re.S)
            if not mm:
                break
            kvs.append(mm.group(1))
            consumed += mm.end()
        parsed = [_kv_split(k) for k in kvs]
        has = {k for k, _ in parsed if k}
        if len(kvs) < 2 or not ('likelihood' in has or 'horizon' in has):
            continue
        title = m.group(1)
        lik_text = next((v for k, v in parsed if k == 'likelihood'), '')
        horizon = re.sub(r'<[^>]+>', '', next((v for k, v in parsed if k == 'horizon'), '')).strip()
        cls, lik_label = _level(lik_text, lang)
        badges = ''
        if lik_label:
            badges += f'<span>{esc(L["likelihood"])}{L["colon"]}{esc(lik_label)}</span>'
        if horizon:
            badges += f'<span>{esc(L["horizon"])}{L["colon"]}{esc(horizon[:40])}</span>'
        # tous les champs sauf l'horizon (déjà en badge) ; la probabilité garde sa justification
        fields = []
        for (k, v), raw in zip(parsed, kvs):
            if k == 'horizon':
                continue
            if k == 'likelihood':                         # le niveau est dans le badge : on ne garde que la justification
                parts = re.split(r'\s[—–-]\s', v, maxsplit=1)
                if len(parts) < 2 or not parts[1].strip():
                    continue
                # le niveau est déjà dans le badge : l'intitulé du champ devient « Justification » (et non « Probabilité » en double)
                raw = f'<strong>{esc(L["lik_basis"])}{L["colon"].rstrip()}</strong> ' + parts[1].strip()
            fields.append(f'<p class="gp-kv">{raw}</p>')
        # l'en-tête et le premier champ forment un bloc insécable : un titre de scénario n'est jamais seul en bas de page
        first, rest = (fields[0], fields[1:]) if fields else ('', [])
        card = (f'<div class="gp-scen"><div class="gp-scen-start"><div class="gp-scen-head">{title}'
                f'<div class="gp-scen-badges">{badges}</div></div><div class="gp-scen-body">{first}</div></div>'
                f'<div class="gp-scen-body gp-scen-rest">{"".join(rest)}</div></div>')
        out.append((m.start(), m.end() + consumed, card))
        cards.append((re.sub(r'<[^>]+>', '', title), lik_label, horizon))
        pos = m.end() + consumed
    if not out:
        return section_html, 0
    result, last = [], 0
    for k, (start, end, card) in enumerate(out):
        result.append(section_html[last:start])
        if k == 0 and len(cards) >= 2:
            rows = ''.join(f'<tr><td>{esc(n)}</td><td>{esc(l)}</td><td>{esc(h)}</td></tr>' for n, l, h in cards)
            result.append(f'<h3>{esc(L["scen_summary"])}</h3><table class="gp-table"><thead><tr><th>{esc(L["scen_col_name"])}</th>'
                          f'<th>{esc(L["scen_col_likelihood"])}</th><th>{esc(L["scen_col_horizon"])}</th></tr></thead>'
                          f'<tbody>{rows}</tbody></table>')
        result.append(card)
        last = end
    result.append(section_html[last:])
    return ''.join(result), len(out)
