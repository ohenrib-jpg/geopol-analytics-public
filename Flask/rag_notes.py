"""
Notes du RAG tirées des données calculées du système (domaines `mesures`, `actes`, `documentation`).

Décisions de l'auteur (26/10/2026) : historique conservé (une note par calcul : une note identique à une note déjà
indexée n'est pas ajoutée deux fois, une valeur nouvelle l'est, datée) ; sources dans l'ordre intrants, actes et
mesures, OMEGA ; la classe de chaque donnée est citée.

La classe est écrite **dans le texte** de la note, entre crochets en tête (`[mesurée · COMTRADE · 2026-08] …`) : les
métadonnées ne sont pas lues par le modèle de langue, le texte l'est. Classes (REGLES_DU_PROJET.md) : mesurée (source, date),
estimée (méthode et bornes), statique (référence millésimée), extrait automatiquement non relu, texte officiel,
documentation. Une valeur absente ne fait pas de note : jamais de zéro ni de valeur par défaut à sa place.

Fonctions pures : elles reçoivent les publications (clés Redis, fichiers) et rendent des documents
{title, text, source, date, data_class} ; l'indexeur les découpe et les vectorise.
"""

import gzip
import json
import os
import re
from html import unescape
from typing import Dict, Iterable, List, Optional

PRICE_LABELS = {'urea': ('Urée', '$/t'), 'dap': ('DAP (phosphate diammonique)', '$/t'),
                'tsp': ('TSP (superphosphate triple)', '$/t'), 'potash': ('Chlorure de potassium', '$/t'),
                'gas_eu': ('Gaz naturel, Europe', '$/MMBtu'), 'gas_us': ('Gaz naturel, États-Unis', '$/MMBtu')}
HS_LABELS = {'3102': 'engrais azotés (SH 3102)', '3104': 'engrais potassiques (SH 3104)',
             '3105': 'engrais composés (SH 3105)'}
PRODUCT_LABELS = {'nitrogen': 'engrais azotés', 'phosphate': 'engrais phosphatés et composés', 'potash': 'potasse'}


def _pct(x) -> str:
    return f"{x * 100:.1f} %".replace('.', ',')


def _num(x, nd=1) -> str:
    return f"{x:,.{nd}f}".replace(',', ' ').replace('.', ',')


def note(title: str, data_class: str, source: str, date: Optional[str], body: str) -> Dict:
    label = ' · '.join(p for p in (data_class, source, date) if p)
    return {'title': title, 'text': f'[{label}] {body}', 'source': source, 'date': date or '', 'data_class': data_class}


# ── Intrants agricoles ──────────────────────────────────────────────────────────────────────────────────────────

def notes_input_prices(signals: Optional[Dict]) -> List[Dict]:
    out = []
    for name, r in sorted(((signals or {}).get('prices') or {}).items()):
        if name not in PRICE_LABELS or not isinstance(r, dict) or not isinstance(r.get('value'), (int, float)):
            continue
        label, unit = PRICE_LABELS[name]
        parts = [f"{label} : {_num(r['value'])} {unit} en {r.get('period')}"]
        if isinstance(r.get('change_3m'), (int, float)):
            parts.append(f"variation sur 3 mois {r['change_3m'] * 100:+.1f} %".replace('.', ','))
        if isinstance(r.get('z_3m'), (int, float)):
            parts.append(f"soit {r['z_3m']:+.1f} écart-type de sa propre histoire".replace('.', ','))
        out.append(note(f"Prix {label} {r.get('period')}", 'mesurée', 'Banque mondiale, Pink Sheet', r.get('period'),
                        ' ; '.join(parts) + '.'))
    return out


def notes_bloc_flows(flows: Optional[Dict]) -> List[Dict]:
    """Parts russe et biélorusse des engrais importés, par bloc : annuelles (intervalle des plateformes), mensuelles
    (mesurées) et mois manquants (estimés, en intervalle)."""
    out = []
    for bloc, entry in sorted(((flows or {}).get('blocs') or {}).items()):
        for hs, years in sorted(((entry or {}).get('aggregate') or {}).items()):
            if hs not in HS_LABELS or not years:
                continue
            year = max((y for y, a in years.items() if a), default=None)
            agg = years.get(year) if year else None
            share = (agg or {}).get('share_rb') or {}
            if not isinstance(share.get('low'), (int, float)) or not isinstance(share.get('high'), (int, float)):
                continue
            missing = agg.get('missing') or []
            out.append(note(
                f"Bloc {bloc}, {HS_LABELS[hs]}, {year}", 'mesurée (intervalle)', 'COMTRADE (ONU)', str(year),
                f"Bloc {bloc}, {HS_LABELS[hs]}, {year} : part russe et biélorusse des importations entre "
                f"{_pct(share['low'])} (achats directs) et {_pct(share['high'])} (en comptant ce que les plateformes "
                f"de revente ont pu acheter en Russie et en Biélorussie)"
                + (f" ; pays sans déclaration : {', '.join(missing)}" if missing else '') + '.'))
        for hs, ch in sorted(((entry or {}).get('change') or {}).items()):
            a, b = (ch or {}).get('share_rb_from') or {}, (ch or {}).get('share_rb_to') or {}
            if hs in HS_LABELS and all(isinstance(x.get('low'), (int, float)) for x in (a, b)):
                out.append(note(
                    f"Bloc {bloc}, {HS_LABELS[hs]}, évolution {ch['from']}-{ch['to']}", 'mesurée (intervalle)',
                    'COMTRADE (ONU)', str(ch['to']),
                    f"Bloc {bloc}, {HS_LABELS[hs]} : part russe et biélorusse (bornes basses) de {_pct(a['low'])} en "
                    f"{ch['from']} à {_pct(b['low'])} en {ch['to']}, sur le même panel de pays "
                    f"({', '.join(ch.get('panel') or [])})."))
    for bloc, per_hs in sorted((((flows or {}).get('monthly') or {}).get('blocs') or {}).items()):
        for hs, m in sorted((per_hs or {}).items()):
            if hs not in HS_LABELS or not isinstance(m, dict):
                continue
            latest = m.get('latest')
            now, prev, delta = m.get('share_rb_3m'), m.get('share_rb_3m_prev_year'), m.get('delta_pts')
            if all(isinstance(x, (int, float)) for x in (now, prev, delta)):
                out.append(note(
                    f"Bloc {bloc}, {HS_LABELS[hs]}, trois mois à {latest}", 'mesurée', 'COMTRADE (ONU), mensuel',
                    latest,
                    f"Bloc {bloc}, {HS_LABELS[hs]} : part russe et biélorusse sur les trois mois finissant en {latest} "
                    f"{_pct(now)}, contre {_pct(prev)} sur les mêmes mois un an plus tôt "
                    f"({'+' if delta > 0 else ''}{_num(delta)} points)."))
            est = m.get('share_rb_3m_estimated')
            if isinstance(est, dict) and isinstance(est.get('low'), (int, float)):
                out.append(note(
                    f"Bloc {bloc}, {HS_LABELS[hs]}, trois mois à {latest} (mois estimé)", 'estimée',
                    'COMTRADE (ONU), mois non déclaré', latest,
                    f"Bloc {bloc}, {HS_LABELS[hs]} : un mois non déclaré ({est.get('interpolated')}) est estimé ; part "
                    f"russe et biélorusse sur trois mois entre {_pct(est['low'])} et {_pct(est['high'])}. "
                    f"{est.get('note') or ''}".strip()))
    return out


# ── Actes de l'UE, mesures datées, veille ───────────────────────────────────────────────────────────────────────

def notes_eu_acts(index: Optional[Dict]) -> List[Dict]:
    out = []
    for ref, e in sorted((index or {}).items()):
        if not isinstance(e, dict) or not e.get('success'):
            continue
        app = ', '.join(f"{'jusqu’au' if d.get('role') == 'fin' else 'à partir du'} {d['date']} (art. {d['article']})"
                        for d in e.get('application') or [])
        rdv = '; '.join(f"{d['date']} (art. {d['article']}) : {d.get('text', '')[:160]}" for d in e.get('rendezvous')
                        or [])
        topics = ', '.join((e.get('channel_topics') or []) + (e.get('out_of_channel_topics') or []))
        body = (f"Règlement (UE) {e.get('number')} du {e.get('act_date')} ({e.get('title')}), publié au JO le "
                f"{e.get('oj_date')}." + (f" Application : {app}." if app else '')
                + (f" Rendez-vous : {rdv}." if rdv else '') + (f" Domaines touchés : {topics}." if topics else '')
                + (f" Pays cités : {', '.join(e.get('countries_mentioned') or [])}."
                   if e.get('countries_mentioned') else ''))
        out.append(note(f"Règlement (UE) {e.get('number')} (résumé)", 'extrait automatiquement, non relu',
                        "Office des publications de l'UE (Cellar)", e.get('oj_date'), body))
    return out


def notes_eu_measures(payload: Optional[Dict]) -> List[Dict]:
    out = []
    p = payload or {}
    for key, status_label in (('measures', None), ('pending', 'en relecture'), ('superseded', None),
                              ('rejected', 'rejetée'), ('unweighted', 'sans poids')):
        for m in p.get(key) or []:
            product = PRODUCT_LABELS.get(m.get('product'), m.get('product'))
            weight = m.get('weight')
            body = (f"Règlement (UE) {m.get('act')}, art. {m.get('article')} : palier du {m.get('date')} pour les "
                    f"{product} originaires de {', '.join(m.get('origins') or []) or 'origines non citées'}")
            if isinstance(m.get('delta_pts'), (int, float)):
                body += (f", variation du droit {m['delta_pts']:+.1f} points en équivalent ad valorem "
                         f"(prix {(m.get('price') or {}).get('series')} {(m.get('price') or {}).get('usd_t')} $/t)")
            if isinstance(weight, (int, float)):
                body += f", poids {weight} (règle : variation / 25 points)"
            if m.get('human_weight') is not None:
                body += f" ; l'échéancier de l'auteur, prioritaire, retient {m['human_weight']}"
            body += f" ; statut : {status_label or m.get('status')}."
            out.append(note(f"Mesure datée {m.get('act')} {m.get('date')} {product}",
                            'extrait automatiquement, non relu' if key != 'superseded' else 'lecture de l’auteur',
                            'Actes de l’UE (Cellar), règle de poids du système', m.get('date'), body))
    for r in p.get('rendezvous') or []:
        out.append(note(f"Rendez-vous {r.get('date')} règlement {r.get('act')}", 'extrait automatiquement, non relu',
                        "Office des publications de l'UE (Cellar)", r.get('date'),
                        f"Rendez-vous daté du règlement (UE) {r.get('act')}, art. {r.get('article')} ({r.get('role')}) "
                        f"le {r.get('date')} : {r.get('text')} Issue inconnue : aucune direction n'en est tirée."))
    journal = p.get('journal') or {}
    if journal.get('comparisons'):
        out.append(note(f"Journal des mesures datées ({(p.get('computed_at') or '')[:10]})", 'mesurée',
                        'Journal des décisions (règle automatique contre lecture de l’auteur)',
                        (p.get('computed_at') or '')[:10],
                        f"{journal['comparisons']} comparaisons entre la règle automatique et la lecture de l'auteur ; "
                        f"écart moyen des poids {journal.get('mean_abs_gap')}."))
    return out


def notes_trade_watch(watch: Optional[Dict]) -> List[Dict]:
    out = []
    for c in (watch or {}).get('items') or []:
        if not c.get('candidate'):
            continue
        out.append(note(f"Annonce Access2Markets {c.get('date')} : {c.get('title')}", 'annonce officielle',
                        'Commission européenne, Access2Markets', c.get('date'),
                        f"{c.get('title')}. {c.get('summary') or ''} Règlements cités : "
                        f"{', '.join(c.get('regulations') or []) or 'aucun'}. Lien : {c.get('url')}"))
    return out


# ── OMEGA ───────────────────────────────────────────────────────────────────────────────────────────────────────

def notes_omega_directions(directions: Optional[Dict]) -> List[Dict]:
    out = []
    d = directions or {}
    day = (d.get('computed_at') or '')[:10]
    for asset, e in sorted((d.get('assets') or {}).items()):
        if not isinstance(e, dict) or not e.get('direction'):
            continue                                 # pas de direction : rien n'est affirmé
        paths = '; '.join(f"{x.get('path')} ({x.get('contribution'):+.2f})" for x in e.get('explanation') or []
                          if isinstance(x.get('contribution'), (int, float)))
        out.append(note(f"Direction OMEGA {asset} {day}", 'estimée (graphe causal OMEGA)', 'OMEGA', day,
                        f"{asset} : direction {'haussière' if e['direction'] == 'up' else 'baissière'}, force "
                        f"{e.get('score')}, cohérence {e.get('coherence')}, couche {e.get('layer')}. "
                        f"Chemins principaux : "
                        f"{paths or 'non publiés'}."))
    return out


# ── Textes officiels et documentation ───────────────────────────────────────────────────────────────────────────

def act_article_docs(xhtml: str, ext: Dict, max_articles: int = 200) -> List[Dict]:
    """Un document par article du dispositif d'un acte (texte officiel du JO)."""
    from Flask.modules.economic import eu_acts as ea
    _, articles, _ = ea.split_act(ea.to_text(xhtml))
    number = ext.get('number')
    out = []
    for art, block in list(articles.items())[:max_articles]:
        text = re.sub(r'\s*\|\s*', ' ', block.replace('\n', ' '))
        text = re.sub(r'\s+', ' ', text).strip()
        if text:
            out.append(note(f"Règlement (UE) {number}, article {art}", 'texte officiel',
                            f"Journal officiel de l'UE, {ext.get('celex')}", ext.get('oj_date'),
                            f"Article {art}. {text}"))
    return out


def act_docs_from_store(base_dir: str) -> List[Dict]:
    """Actes déposés sous SOURCES/UE_Actes (XHTML compressé et extraction JSON)."""
    out = []
    root = os.path.join(base_dir, 'SOURCES', 'UE_Actes')
    if not os.path.isdir(root):
        return out
    for year in sorted(os.listdir(root)):
        folder = os.path.join(root, year)
        if not os.path.isdir(folder):
            continue
        for name in sorted(os.listdir(folder)):
            if not name.endswith('.json'):
                continue
            celex = name[:-5]
            try:
                ext = json.load(open(os.path.join(folder, name), encoding='utf-8'))
                with gzip.open(os.path.join(folder, f'{celex}.xhtml.gz'), 'rt', encoding='utf-8') as f:
                    out.extend(act_article_docs(f.read(), dict(ext, celex=celex)))
            except (OSError, ValueError):
                continue                             # un dépôt incomplet ne fait rien, sans valeur inventée
    return out


def _strip_html(html: str) -> str:
    t = re.sub(r'<(script|style)[^>]*>.*?</\1>', ' ', html, flags=re.S)
    t = re.sub(r'<br\s*/?>|</(p|li|tr|div|h\d)>', '\n', t)
    t = re.sub(r'<[^>]+>', ' ', t)
    return re.sub(r'[ \t\xa0]+', ' ', unescape(t))


def methodology_docs(html: str) -> List[Dict]:
    """La méthodologie publique, une section par titre (h2, h3)."""
    out = []
    parts = re.split(r'<h([23])[^>]*>(.*?)</h\1>', html, flags=re.S)
    for i in range(1, len(parts) - 2, 3):
        title = re.sub(r'\s+', ' ', _strip_html(parts[i + 1])).strip()
        body = re.sub(r'\n\s*\n+', '\n', _strip_html(parts[i + 2])).strip()
        if title and len(body) > 80:
            out.append(note(f"Méthodologie : {title}", 'documentation', 'Méthodologie publique (geopolanalytics.fr)',
                            None, f"{title}. {body}"))
    return out


_DATE_FR = re.compile(r'(\d{2})/(\d{2})/(\d{4})')


def markdown_docs(md: str, source: str, min_len: int = 80) -> List[Dict]:
    """Un document par section de niveau 2 (« ## ») ; date de la section quand son titre en porte une."""
    out = []
    for block in re.split(r'\n(?=## )', md):
        lines = block.strip().split('\n', 1)
        if not lines or not lines[0].startswith('## ') or len(lines) < 2 or len(lines[1]) < min_len:
            continue
        title = lines[0][3:].strip()
        m = _DATE_FR.search(title)
        date = f'{m.group(3)}-{m.group(2)}-{m.group(1)}' if m else None
        out.append(note(title, 'documentation', source, date, f"{title}. {lines[1].strip()}"))
    return out


def documentation_docs(repo_root: str, files: Iterable = (
        ('templates/methodology.html', None),
        ('Flask/modules/economic/AUDIT_DONNEES_2026-10-16.md', 'Audit des données (2026)'),
        ('Flask/modules/economic/O2_PREPARATION_2026-10-22.md', 'Dossier O2 (OMEGA)'))) -> List[Dict]:
    out = []
    for rel, source in files:
        path = os.path.join(repo_root, rel)
        try:
            text = open(path, encoding='utf-8').read()
        except OSError:
            continue
        out.extend(methodology_docs(text) if rel.endswith('.html') else markdown_docs(text, source))
    return out
