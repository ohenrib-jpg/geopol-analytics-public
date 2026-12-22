"""
Flask/services/report_theme.py
Feuille de style unique des rapports IA : un document « papier » (fond blanc, texte sombre) aux couleurs de GEOPOL.

Avant (audit rapports C2) : trois rendus du même HTML — fenêtre sombre du tableau de bord, impression claire, e-mail sombre —
avec des styles en ligne mêlés (couleurs pâles écrites pour un fond sombre, fond non imprimé : « clair sur clair », texte
presque illisible à l'impression). Maintenant : UNE présentation, jetons de couleur nommés, une feuille d'impression
(A4, sauts de page maîtrisés, fonds forcés à l'impression) ; l'e-mail reçoit la même feuille « mise en ligne » (inline_for_email).

Identité visuelle : bleu du logo GEOPOL (#0a57b0), bleu nuit du fond de carte (#0b1f4d), couleurs des continents en accent.
"""

import re
from typing import Dict

TOKENS: Dict[str, str] = {
    'ink': '#14213d',        # texte
    'ink2': '#3b4a63',       # texte secondaire
    'muted': '#5f6c7d',      # légendes (contraste 5,3 sur blanc)
    'line': '#d9e0ea',       # filets
    'paper': '#ffffff',
    'wash': '#f3f6fb',       # fonds de cartes et d'en-têtes de tableau
    'brand': '#0a57b0',      # bleu du logo
    'navy': '#0b1f4d',       # bleu nuit (couverture, en-têtes)
    'accent': '#168f83',     # sarcelle (Océanie du fond de carte), assombrie pour le contraste
    'up': '#12805c',
    'down': '#b83227',
    'warn': '#a65a00',
    'gold': '#b8860b',
}

COVER_IMAGE = '/static/images/report_cover.jpg'   # dérivé de static/fondgraphique.png (carte pâle), teinté et recadré
LOGO_IMAGE = '/static/images/report_logo.jpg'   # visuel « verre » de la page d'accueil (static/logo.png), allégé à 256 px

# ── Règles de base (aucun @media : ce sont elles que l'e-mail reprend en ligne) ─────────────────────────────────
BASE_CSS = """
.gp-report{font-family:"Inter","Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif;color:var(--ink);background:var(--paper);line-height:1.55;font-size:14px;max-width:880px;margin:0 auto;text-align:left;padding:22px 28px 26px}
.gp-report *{box-sizing:border-box}
.gp-report a{color:var(--brand)}
.gp-cover{background-color:#ffffff;background-image:linear-gradient(90deg,#ffffff 0%,rgba(255,255,255,.93) 40%,rgba(255,255,255,.30) 100%),url(__COVER__);background-size:cover;background-position:right center;color:var(--navy);border:1px solid var(--line);border-top:6px solid var(--navy);border-radius:10px;padding:22px 28px 18px}
.gp-cover-top{display:flex;align-items:center;gap:16px}
.gp-logo{width:70px;height:70px;border-radius:12px;display:block;box-shadow:0 1px 5px rgba(11,31,77,.35)}
.gp-brand{font-weight:700;font-size:17px;letter-spacing:.06em;text-transform:uppercase;color:var(--navy)}
.gp-tagline{font-size:12px;color:var(--ink2)}
.gp-title{font-size:28px;line-height:1.2;margin:24px 0 4px;font-weight:700;color:var(--navy);border:0;padding:0}
.gp-subtitle{font-size:14px;color:var(--ink2);margin:0}
.gp-meta{display:flex;flex-wrap:wrap;gap:4px 18px;font-size:12px;margin-top:14px;color:var(--ink2)}
.gp-alert{border:1px solid #e9c46a;background:#fff7e0;color:#5c3d00;border-radius:8px;padding:10px 14px;margin:14px 0;font-size:13px}
.gp-alert strong{display:block}
.gp-kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(98px,1fr));gap:10px;margin:16px 0}
.gp-kpi{border:1px solid var(--line);border-top:3px solid var(--brand);border-radius:6px;padding:8px 10px;background:var(--wash)}
.gp-kpi-label{font-size:11px;color:var(--muted);text-transform:uppercase;letter-spacing:.04em}
.gp-kpi-value{font-size:20px;font-weight:700;line-height:1.25;color:var(--ink)}
.gp-kpi-delta{font-size:12px;font-weight:600}
.gp-kpi-delta.up{color:var(--up)}
.gp-kpi-delta.down{color:var(--down)}
.gp-kpi-delta.flat{color:var(--muted)}
.gp-takeaways{border-left:4px solid var(--accent);background:var(--wash);padding:12px 18px 6px;margin:16px 0;border-radius:0 8px 8px 0}
.gp-takeaways h2{font-size:15px;margin:0 0 6px;color:var(--navy);border:0;padding:0}
.gp-toc{border:1px solid var(--line);border-radius:8px;padding:10px 18px;margin:16px 0;background:#ffffff}
.gp-toc h2{font-size:13px;text-transform:uppercase;letter-spacing:.05em;color:var(--muted);margin:0 0 4px;border:0;padding:0}
.gp-toc ol{margin:0;padding-left:20px;columns:2;column-gap:28px}
.gp-toc li{font-size:13px;padding:1px 0;break-inside:avoid}
.gp-sec h2{font-size:19px;color:var(--navy);border-bottom:2px solid var(--brand);padding-bottom:4px;margin:30px 0 12px;font-weight:700}
.gp-sec h3{font-size:15px;color:var(--navy);margin:18px 0 6px}
.gp-sec h4{font-size:14px;color:var(--ink2);margin:14px 0 4px}
.gp-sec p{margin:0 0 10px}
.gp-sec ul,.gp-sec ol{margin:0 0 10px;padding-left:22px}
.gp-sec li{margin:2px 0}
.gp-sec blockquote{margin:10px 0;padding:6px 14px;border-left:3px solid var(--line);color:var(--ink2)}
.gp-sec hr{border:0;border-top:1px solid var(--line);margin:16px 0}
.gp-sec code{background:var(--wash);padding:1px 5px;border-radius:3px;font-size:12px}
.gp-sec pre{background:var(--wash);padding:8px 10px;border-radius:6px;font-size:12px;white-space:pre-wrap}
.gp-kv{margin:0 0 6px}
.gp-kv strong{color:var(--navy)}
.gp-ref{font-size:11px;white-space:nowrap}
.gp-ref a{text-decoration:none;color:var(--brand);font-weight:600}
.gp-fig{border:1px solid var(--line);border-radius:8px;padding:12px 14px;margin:16px 0;background:#ffffff}
.gp-fig-title{font-size:13px;font-weight:700;color:var(--navy);margin:0 0 8px;padding-left:8px;border-left:3px solid var(--accent)}
.gp-fig img{max-width:100%;height:auto;display:block;margin:0 auto}
.gp-fig svg{max-width:100%;height:auto;display:block;margin:0 auto}
.gp-fig-note{font-size:11px;color:var(--muted);margin:8px 0 0}
.gp-figrow{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:16px 0}
.gp-figrow .gp-fig{margin:0}
.gp-table{width:100%;border-collapse:collapse;font-size:12.5px;margin:8px 0 12px}
.gp-table th{background:var(--wash);text-align:left;color:var(--ink2);padding:6px 8px;border-bottom:2px solid var(--line);font-weight:700}
.gp-table td{padding:5px 8px;border-bottom:1px solid var(--line);vertical-align:top}
.gp-table .num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.gp-table .pos{color:var(--up);font-weight:600}
.gp-table .neg{color:var(--down);font-weight:600}
.gp-table .strong{background:#fdecea}
.gp-table .mid{background:#fff4e5}
.gp-bar{height:8px;background:var(--line);border-radius:4px;overflow:hidden}
.gp-bar i{display:block;height:100%;border-radius:4px}
.gp-gauge-row{margin:0 0 9px}
.gp-gauge-head{display:flex;justify-content:space-between;font-size:12.5px;margin-bottom:3px}
.gp-gauge-head b{color:var(--ink)}
.gp-gauge-sub{font-size:10.5px;color:var(--muted);margin:2px 0 0}
.gp-z-status{font-size:12.5px;color:var(--ink2);margin:0 0 8px}
.gp-causal{margin:12px 0;border:1px solid var(--line);border-left:4px solid var(--brand);border-radius:6px;padding:9px 12px;background:var(--wash);font-size:13px}
.gp-causal-main{display:flex;align-items:stretch;gap:12px}
.gp-causal-meta{margin-top:7px}
.gp-chip{display:inline-block;font-size:10.5px;padding:2px 9px;border-radius:10px;background:#e8ecf2;color:var(--ink2);margin:0 5px 3px 0;white-space:nowrap}
.gp-chip b{font-weight:600;color:var(--muted);margin-right:2px}
.gp-chip a{text-decoration:none;color:var(--brand);font-weight:600}
.gp-corr.strong{background:#dff3ea;color:var(--up)}
.gp-corr.moderate{background:#e3edf9;color:var(--brand)}
.gp-corr.single{background:#fdebd0;color:var(--warn)}
.gp-corr.fragile{background:#f8dedb;color:var(--down)}
.gp-corr.none{background:#e8ecf2;color:var(--muted)}
.gp-causal-part{flex:1}
.gp-causal-label{display:block;font-size:10.5px;text-transform:uppercase;letter-spacing:.05em;color:var(--muted)}
.gp-causal-arrow{align-self:center;color:var(--brand);font-weight:700;font-size:20px}
.gp-conf.high{background:#dff3ea;color:var(--up)}
.gp-conf.medium{background:#fdebd0;color:var(--warn)}
.gp-conf.low{background:#e8ecf2;color:var(--muted)}
.gp-scen{border:1px solid var(--line);border-radius:8px;margin:14px 0;overflow:hidden}
.gp-scen-head{background:var(--navy);color:#ffffff;padding:8px 14px;font-weight:700;font-size:14px}
.gp-scen-badges{margin-top:3px;font-size:12px;font-weight:600}
.gp-scen-badges span{display:inline-block;background:rgba(255,255,255,.16);border-radius:10px;padding:1px 9px;margin-right:6px}
.gp-scen-body{padding:9px 14px 4px}
.gp-scen-rest{padding-top:0}
.gp-sat{display:flex;flex-wrap:wrap;gap:8px;justify-content:center}
.gp-sat figure{flex:1;min-width:150px;margin:0;text-align:center}
.gp-sat img{width:100%;border-radius:6px;border:1px solid var(--line)}
.gp-sat figcaption{font-size:11px;color:var(--muted);margin-top:4px}
.gp-annex{margin-top:30px}
.gp-annex h2{font-size:17px;color:var(--navy);border-bottom:2px solid var(--brand);padding-bottom:4px;margin:0 0 10px}
.gp-annex h3{font-size:13px;color:var(--ink2);margin:14px 0 6px}
.gp-src{list-style:none;margin:0;padding:0;font-size:12.5px}
.gp-src li{display:flex;gap:8px;padding:3px 0;border-bottom:1px solid var(--wash);line-height:1.4}
.gp-src-n{flex:0 0 34px;font-weight:700;color:var(--brand)}
.gp-src-meta{color:var(--muted)}
.gp-annex details{margin-top:10px}
.gp-annex summary{cursor:pointer;font-size:12.5px;font-weight:600;color:var(--ink2)}
.gp-note{font-size:11px;color:var(--muted);border-top:1px solid var(--line);margin-top:26px;padding-top:10px}
.gp-note h2{font-size:12px;text-transform:uppercase;letter-spacing:.05em;margin:0 0 4px;color:var(--ink2);border:0;padding:0}
.gp-note p{margin:0 0 6px}
.gp-note h3{font-size:11px;font-weight:700;color:var(--ink2);margin:8px 0 2px}
.gp-note ul{margin:0 0 4px;padding-left:16px}
.gp-note li{margin:0 0 2px}
.gp-note-layer{break-inside:avoid}
.gp-zmethod{margin-top:22px;font-size:11.5px;color:var(--muted)}
.gp-zmethod h2{font-size:12px;text-transform:uppercase;letter-spacing:.05em;margin:0 0 4px;color:var(--ink2);border:0;padding:0}
.gp-zmethod p{margin:0 0 5px}
""".replace('__COVER__', COVER_IMAGE)

# ── Impression : A4, fonds forcés, coupures maîtrisées ───────────────────────────────────────────────────────────
PRINT_CSS = """
@media print{
  @page{size:A4;margin:15mm 13mm 17mm}
  html,body{background:#ffffff !important}
  .gp-report{font-size:10.5pt;max-width:none;margin:0;padding:0}
  .gp-cover,.gp-kpi,.gp-takeaways,.gp-scen-head,.gp-table th,.gp-causal,.gp-chip,.gp-bar,.gp-bar i,.gp-alert,.gp-scen-badges span{-webkit-print-color-adjust:exact;print-color-adjust:exact}
  .gp-cover{break-after:avoid}
  .gp-sec h2,.gp-sec h3,.gp-annex h2{break-after:avoid}
  .gp-fig,.gp-causal,.gp-kpi,.gp-table tr,.gp-src li,.gp-takeaways,.gp-note-layer,.gp-zmethod{break-inside:avoid}
  .gp-scen-start{break-inside:avoid}
  .gp-scen-head{break-inside:avoid;break-after:avoid}
  .gp-scen-badges{break-before:avoid}
  .gp-scen-body p{break-inside:avoid;orphans:2;widows:2}
  .gp-table td{padding:3px 8px}
  .gp-table th{padding:4px 8px}
  .gp-src{font-size:11.5px}
  .gp-src li{padding:1.5px 0;line-height:1.3}
  .gp-table thead{display:table-header-group}
  .gp-annex details>*{display:block}
  .gp-annex details{display:block}
  .gp-annex details>summary{display:none}
  .gp-noprint,.no-print{display:none !important}
  .gp-report a{color:inherit;text-decoration:none}
}
"""

SCREEN_CSS = """
@media (max-width:640px){
  .gp-figrow{grid-template-columns:1fr}
  .gp-toc ol{columns:1}
  .gp-causal-main{flex-direction:column}
  .gp-causal-arrow{transform:rotate(90deg)}
  .gp-title{font-size:22px}
}
"""


# ── PDF serveur (WeasyPrint) : compléments à la feuille d'impression ─────────────────────────────────────────────
# WeasyPrint ne gère pas `gap` en flex ni `repeat(auto-fit, …)` en grille : les espacements sont rendus par des marges. Pied de
# page courant (titre, numéro de page / total), page de couverture sans pied, signets dans le panneau du lecteur PDF.
PDF_EXTRA_CSS = """
.gp-kpis{display:flex;flex-wrap:wrap;margin:16px -4px}
.gp-kpi{flex:1 1 90px;margin:0 4px 8px}
.gp-meta span{margin-right:18px}
.gp-cover-top > div:last-child{margin-left:16px}
.gp-src-n{display:inline-block;width:34px;margin-right:8px}
.gp-src li{display:block}
.gp-causal-part{margin-right:12px}
.gp-causal-arrow{margin-right:12px}
.gp-scen-badges span{margin-right:6px}
.gp-sec h2,.gp-annex h2{bookmark-level:1;bookmark-label:content()}
.gp-sec h3{bookmark-level:2;bookmark-label:content()}
.gp-takeaways h2,.gp-toc h2,.gp-note h2,.gp-zmethod h2{bookmark-level:none}
"""


def pdf_stylesheet(title: str, date_text: str) -> str:
    """Feuille complète pour le rendu PDF : jetons + base + impression + compléments + pied de page courant."""
    safe_title = (title or '').replace('\\', ' ').replace('"', "'").replace('\n', ' ')
    safe_date = (date_text or '').replace('\\', ' ').replace('"', "'")
    footer = (
        '@page{@bottom-left{content:"GEOPOL Analytics — %s — %s";font-size:8pt;color:#5f6c7d}'
        '@bottom-right{content:counter(page) " / " counter(pages);font-size:8pt;color:#5f6c7d}}'
        '@page:first{@bottom-left{content:none}@bottom-right{content:none}}'
    ) % (safe_title, safe_date)
    return root_vars() + BASE_CSS + PRINT_CSS + PDF_EXTRA_CSS + footer


def _resolve(css: str) -> str:
    """Remplace var(--x) par la valeur du jeton (e-mail : pas de variables CSS)."""
    return re.sub(r'var\(--([a-z0-9]+)\)', lambda m: TOKENS.get(m.group(1), m.group(0)), css)


def root_vars() -> str:
    body = ';'.join(f'--{k}:{v}' for k, v in TOKENS.items())
    return f'.gp-report{{{body}}}'


def stylesheet() -> str:
    """Feuille complète pour écran, impression et fenêtre du tableau de bord (variables CSS)."""
    return root_vars() + BASE_CSS + SCREEN_CSS + PRINT_CSS


def email_rules() -> str:
    """Règles de base avec jetons résolus, sans @media ni image de fond : de quoi les mettre en ligne."""
    css = _resolve(BASE_CSS)
    return re.sub(r'background-image:[^;}]*;?', '', css)


def style_tag() -> str:
    return f'<style>{stylesheet()}</style>'


# ── Mise en ligne pour l'e-mail ──────────────────────────────────────────────────────────────────────────────────

_RULE = re.compile(r'([^{}]+)\{([^{}]*)\}')


def inline_for_email(html: str, base_url: str = '') -> str:
    """Reprend les règles de base en attributs `style` (les clients de messagerie ignorent `var()` et souvent <style>).
    Sélecteurs gérés : `.a`, `.a.b`, `.a b`, `.a b c`, `tag`, séparés par des virgules. Les chemins `/static/…` deviennent
    absolus ; les balises <style> et les éléments marqués gp-noprint disparaissent."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html or '', 'html.parser')
    for tag in soup.find_all('style'):
        tag.decompose()
    for tag in soup.select('.gp-noprint, .no-print'):
        tag.decompose()
    rules = []
    for sel_group, decl in _RULE.findall(email_rules()):
        decl = decl.strip().rstrip(';')
        for sel in sel_group.split(','):
            sel = sel.strip()
            if sel:
                rules.append((sel, decl))
    for sel, decl in rules:
        try:
            matched = soup.select(sel)
        except Exception:                                           # sélecteur non pris en charge : ignoré
            continue
        for el in matched:
            existing = (el.get('style') or '').strip().rstrip(';')
            el['style'] = (decl + (';' + existing if existing else '')).replace(';;', ';')   # le style local l'emporte
    if base_url:
        for img in soup.find_all('img'):
            src = img.get('src') or ''
            if src.startswith('/'):
                img['src'] = base_url.rstrip('/') + src
    return str(soup)
