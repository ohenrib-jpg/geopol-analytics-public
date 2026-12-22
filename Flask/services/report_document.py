"""
Flask/services/report_document.py
Assemblage du rapport : couverture, chiffres clés, points clés, sommaire, sections (figures, chaînes causales, scénarios),
annexe des sources CITÉES, notice méthodologique. Une seule présentation (report_theme), dans la langue du rapport.

Entrée : le texte brut du modèle + les données que le système possède (corpus numéroté, documents RAG, instantané de marché,
figures déjà produites). Sortie : le HTML du document (feuille de style incluse : il se suffit à lui-même dans la fenêtre du
tableau de bord, à l'impression, dans l'archive et, une fois mis en ligne, dans l'e-mail), le texte Markdown propre (archive,
Archiviste), et les mesures de qualité (sections, citations, renvois inexistants retirés, chaînes causales, figures).

Rien n'est inventé ici : un chiffre clé absent de l'instantané n'est pas affiché, une source non citée n'entre pas dans
l'annexe numérotée (elle est listée à part, repliée), un renvoi à une source inexistante est retiré et compté.
"""

import html as _html
import re
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

try:
    from Flask.services import (report_blocks, report_citations, report_corpus, report_layout, report_markdown, report_resources,
                                report_sources, report_text, report_theme)
    from Flask.services.chart_generator import detect_strategic_locations
    from Flask.services.report_labels import labels, report_type_label
except ImportError:                                                  # exécution depuis le dossier Flask/
    from services import (report_blocks, report_citations, report_corpus, report_layout, report_markdown, report_resources,
                          report_sources, report_text, report_theme)
    from services.chart_generator import detect_strategic_locations
    from services.report_labels import labels, report_type_label

esc = _html.escape

MONTHS_FR = ['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre']
MONTHS_EN = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
_TAKEAWAYS = re.compile(r'^(?:\d+[.)]\s*)?(key\s+takeaways?|key\s+points?|points?\s+cl[eé]s?|[àa]\s+retenir|essentiel)\b', re.I)
EXPECTED_SECTIONS = 7

_FR_WORDS = set('le la les des du de un une et en est sont pour dans sur par avec qui que ce cette ces au aux mais ou où plus sera pas'.split())
_EN_WORDS = set('the of and to in is are for on with that this these by as at from which will be not has have an or but its it'.split())


def language_matches(text: str, lang: str) -> bool:
    """Vrai si le texte est plausiblement dans la langue demandée (comptage de mots-outils français / anglais ; sans verdict
    sur les textes trop courts)."""
    words = re.findall(r"[a-zà-ÿ']+", (text or '').lower())
    if len(words) < 80:
        return True
    fr = sum(1 for w in words if w in _FR_WORDS)
    en = sum(1 for w in words if w in _EN_WORDS)
    if lang == 'fr':
        return fr >= en * 0.7
    return en >= fr * 0.7


def quality_issues(quality: dict, lang: str = 'en') -> dict:
    """{'critical': [...], 'warnings': [...]} : critique = rapport amputé (régénéré une fois) ; avertissement = signalé dans le
    journal et dans les mesures, jamais caché au lecteur (notice méthodologique, compteurs)."""
    critical, warnings = [], []
    if quality.get('sections', 0) == 0:
        critical.append('no_sections')
    elif quality['sections'] < EXPECTED_SECTIONS - 2:
        critical.append('missing_sections')
    if quality.get('text_chars', 0) < 1500:
        critical.append('too_short')
    if quality.get('truncated'):
        critical.append('truncated')
    if not quality.get('has_takeaways'):
        warnings.append('no_takeaways')
    if quality.get('cited', 0) == 0 and quality.get('coverage') is not None:
        warnings.append('no_citations')
    if quality.get('dangling', 0):
        warnings.append('dangling_references')
    if quality.get('coverage') is not None and quality['coverage'] < 0.15 and quality.get('cited', 0):
        warnings.append('low_corpus_coverage')
    if quality.get('language_ok') is False:
        warnings.append('wrong_language')
    if quality.get('figures_dropped'):
        warnings.append('figures_dropped')
    if ((quality.get('citation_check') or {}).get('by_kind') or {}).get('number_unsourced'):
        warnings.append('unsourced_numbers')                          # un chiffre du texte ne figure dans aucune source fournie
    return {'critical': critical, 'warnings': warnings}


def report_blocks_snapshot_text(snapshot: Optional[dict]) -> str:
    """Texte des données de marché tel que le modèle les a reçues (les nombres que le rapport peut citer avec [Data])."""
    if not snapshot:
        return ''
    try:
        from Flask.services.data_snapshot import format_snapshot_for_prompt
    except ImportError:
        from services.data_snapshot import format_snapshot_for_prompt
    return format_snapshot_for_prompt(snapshot)


def report_blocks_place_name(key: str, lang: str) -> str:
    """Nom d'un lieu d'observation satellite dans la langue du rapport."""
    try:
        from Flask.services.chart_generator import PLACES
    except ImportError:
        from services.chart_generator import PLACES
    return PLACES.get(key, {}).get('fr' if lang == 'fr' else 'en', key)


def fmt_long_date(dt: datetime, lang: str) -> str:
    months = MONTHS_FR if lang == 'fr' else MONTHS_EN
    if lang == 'fr':
        return f"{dt.day}{'er' if dt.day == 1 else ''} {months[dt.month - 1]} {dt.year}"
    return f"{dt.day} {months[dt.month - 1]} {dt.year}"


def _strip_number(title: str) -> str:
    return re.sub(r'^\s*\d{1,2}[.)]\s*', '', title)


# ── Annexe ───────────────────────────────────────────────────────────────────

def _src_item(n, title, source, date, url, kind_label='', also=''):
    title_html = (f'<a href="{esc(url, quote=True)}" target="_blank" rel="noopener noreferrer">{esc(title)}</a>'
                  if url else esc(title))
    meta = ' · '.join(x for x in (esc(source or ''), esc(str(date or '')[:10]), esc(kind_label), also) if x)
    return (f'<li><span class="gp-src-n" id="src-{n}">[{n}]</span>'
            f'<span>{title_html}<br><span class="gp-src-meta">{meta}</span></span></li>')


def build_annex(order: List[Tuple[str, int]], articles: List[dict], rag_docs: List[dict], lang: str,
                dangling: int = 0, data_snapshot_ts: Optional[str] = None) -> Tuple[str, List[dict]]:
    """Annexe des sources citées dans l'ordre d'apparition + liste repliée des articles lus mais non cités.
    Retourne (html, citations) ; `citations[k]` décrit le renvoi k+1 du rapport."""
    L = labels(lang)
    by_ref = {a['ref']: a for a in articles if 'ref' in a}
    citations: List[dict] = []
    items = []
    for n, (kind, num) in enumerate(order, 1):
        if kind == 'a' and num in by_ref:
            a = by_ref[num]
            also = L['annex_also'].format(sources=esc(', '.join(a['also_in'][:4]))) if a.get('also_in') else ''
            url = a.get('url') or a.get('link') or ''
            items.append(_src_item(n, a.get('title') or '—', a.get('source'), a.get('pub_date'), url,
                                   kind_label=report_sources.type_label(a.get('source_type') or '', lang), also=also))
            citations.append({'n': n, 'kind': 'article', 'id': a.get('id'), 'title': a.get('title'), 'source': a.get('source'),
                              'date': str(a.get('pub_date') or '')[:10], 'url': url,
                              'source_type': a.get('source_type') or ''})
        elif kind == 'r' and 1 <= num <= len(rag_docs):
            d = rag_docs[num - 1]
            items.append(_src_item(n, d.get('title') or '—', d.get('source'), d.get('date'), d.get('url'), L['annex_rag']))
            citations.append({'n': n, 'kind': 'rag', 'title': d.get('title'), 'source': d.get('source'),
                              'date': str(d.get('date') or '')[:10], 'url': d.get('url') or ''})
    if data_snapshot_ts is not None:                       # le texte renvoie aux données de marché : l'annexe dit lesquelles
        ts = str(data_snapshot_ts)[:16].replace('T', ' ') or '—'
        text = L['annex_data'].format(ts=ts)
        items.append(f'<li class="gp-src-data"><span class="gp-src-n" id="src-data">[{esc(L["data_tag"])}]</span>'
                     f'<span>{esc(text)}</span></li>')
        citations.append({'n': len(citations) + 1, 'kind': 'data', 'title': text, 'source': 'snapshot', 'date': ts[:10], 'url': ''})
    cited_refs = {num for kind, num in order if kind == 'a'}
    uncited = [a for a in articles if a.get('ref') not in cited_refs]

    parts = [f'<section class="gp-annex" id="annex"><h2>{esc(L["annex_sources"])}</h2>']
    parts.append(f'<ul class="gp-src">{"".join(items)}</ul>' if items else f'<p class="gp-src-meta">{esc(L["annex_none"])}</p>')
    if dangling:
        parts.append(f'<p class="gp-src-meta">{esc(L["dangling_note"].format(n=dangling))}</p>')
    if uncited:
        lis = ''.join(f'<li><span>{esc(a.get("title") or "—")} <span class="gp-src-meta">— {esc(a.get("source") or "")} '
                      f'· {esc(str(a.get("pub_date") or "")[:10])}</span></span></li>' for a in uncited)
        parts.append(f'<details class="gp-noprint"><summary>{esc(L["annex_uncited"].format(n=len(uncited)))}</summary>'
                     f'<ul class="gp-src">{lis}</ul></details>')
    parts.append('</section>')
    return ''.join(parts), citations


# ── Couverture et notice ─────────────────────────────────────────────────────

def _cover(report_type: str, lang: str, generated_at: datetime, stats: dict, cited: int, rag_count: int,
           snapshot: Optional[dict]) -> str:
    L = labels(lang)
    edition = L['edition'].format(date=fmt_long_date(generated_at, lang)) + f" · {generated_at.strftime('%H:%M')} UTC"
    meta = []
    if stats.get('selected'):
        meta.append(L['meta_corpus'].format(n=stats['selected'], pool=stats.get('pool', stats['selected']),
                                            hours=stats.get('window_hours', '')) if stats.get('window_hours') else
                    f"{stats['selected']} articles")
    if cited:
        meta.append(L['meta_cited_one'] if cited == 1 else L['meta_cited'].format(n=cited))
    if rag_count:
        meta.append(L['meta_rag_one'] if rag_count == 1 else L['meta_rag'].format(n=rag_count))
    snap_ts = ((snapshot or {}).get('snapshot_at') or '')[:16].replace('T', ' ')
    if snap_ts:
        meta.append(L['data_as_of'].format(ts=snap_ts))
    return ('<header class="gp-cover">'
            f'<div class="gp-cover-top"><img class="gp-logo" src="{report_theme.LOGO_IMAGE}" alt="GEOPOL">'
            f'<div><div class="gp-brand">{esc(L["brand"])}</div><div class="gp-tagline">{esc(L["brand_tagline"])}</div></div></div>'
            f'<h1 class="gp-title">{esc(report_type_label(report_type, lang))}</h1>'
            f'<p class="gp-subtitle">{esc(edition)}</p>'
            f'<div class="gp-meta">{"".join(f"<span>{esc(m)}</span>" for m in meta)}</div></header>')


def _layer(title: str, lead: str, items: List[str]) -> str:
    if not items:
        return ''
    return (f'<div class="gp-note-layer"><h3>{esc(title)}</h3><p>{esc(lead)}</p>'
            f'<ul>{"".join(f"<li>{esc(i)}</li>" for i in items)}</ul></div>')


def _method_note(lang: str, stats: dict, layers: Dict[str, List[str]]) -> str:
    """Notice méthodologique : trois couches construites par report_resources.describe (seules les ressources effectivement
    mobilisées y figurent), puis les limites de couverture, l'échelle de probabilité et l'avertissement."""
    L = labels(lang)
    limits = []
    if stats.get('filter_fallback'):
        limits.append(L['filter_fallback'])
    if stats.get('omitted'):
        limits.append(L['method_omitted'].format(relevant=stats.get('relevant', 0), omitted=stats['omitted']))
    if stats.get('pool_truncated') and stats.get('pool_oldest'):
        limits.append(L['method_partial'].format(oldest=str(stats['pool_oldest']).replace('T', ' ')))
    return (f'<footer class="gp-note"><h2>{esc(L["method"])}</h2>'
            f'{_layer(L["ml_source"], L["ml_source_lead"], layers["source"])}'
            f'{_layer(L["ml_derived"], L["ml_derived_lead"], layers["derived"])}'
            f'{_layer(L["ml_synth"], L["ml_synth_lead"], layers["synth"] + limits)}'
            f'<p>{esc(L["method_scale"])}</p><p>{esc(L["disclaimer"])}</p></footer>')


# ── Document ─────────────────────────────────────────────────────────────────

def render_report(*, raw_text: str, report_type: str, lang: str = 'en', corpus: Optional[dict] = None,
                  rag_docs: Optional[List[dict]] = None, snapshot: Optional[dict] = None,
                  figures: Optional[Dict[str, str]] = None, satellite: Optional[Dict[str, str]] = None,
                  success: bool = True, error: str = '', model: str = '',
                  generated_at: Optional[datetime] = None, with_style: bool = True, evidence: str = '',
                  resources: Optional[dict] = None, fallback_from: str = '') -> dict:
    L = labels(lang)
    rag_docs = rag_docs or []
    figures = dict(figures or {})
    generated_at = generated_at or datetime.now(timezone.utc)
    articles = (corpus or {}).get('articles') or []
    stats = dict((corpus or {}).get('stats') or {})

    # 1. texte : nettoyage, chaînes causales, citations
    text = report_text.clean_model_output(raw_text or '')
    text, chains = report_text.extract_causal(text)
    text, order, cite_stats = report_text.renumber_citations(text, n_articles=len(articles), n_rag=len(rag_docs))
    report_text.enrich_chains(chains, order, articles, rag_docs)         # sources, corroboration : mesurées par le système
    pre, raw_sections = report_text.split_sections(text)

    takeaways_md, sections = '', []
    for title, body in raw_sections:
        if _TAKEAWAYS.match(title) and not takeaways_md:
            takeaways_md = body
        else:
            sections.append((title, body))

    # 2. sections en HTML (scénarios en cartes), puis figures placées dans le texte
    section_htmls, scen_cards = [], 0
    for title, body in sections:
        html, n_cards = report_layout.decorate_scenarios(report_markdown.to_html(body), lang)
        scen_cards += n_cards
        section_htmls.append(html)
    sat_extra = []

    def mentions(key: str, text_: str) -> int:
        return next((c for k, c in detect_strategic_locations(text_, 50) if k == key), 0)
    for place_key, block in (satellite or {}).items():
        counts = [mentions(place_key, f'{t} {b}') for t, b in sections]
        idx = (counts.index(max(counts)) + 1) if counts and max(counts) > 0 else min(2, max(len(sections), 1))
        sat_extra.append((f'satellite:{place_key}', block, idx))
    section_htmls, placement = report_layout.place_figures(section_htmls, figures, report_type, extra=sat_extra)
    section_htmls = [report_layout.render_causal(h, chains, lang) for h in section_htmls]
    lead_html = report_markdown.to_html(pre) if pre else ''
    lead_html = report_layout.render_causal(lead_html, chains, lang)

    # 3. blocs d'en-tête
    sentiment = report_corpus.sentiment_counts(articles) if articles else {}
    kpis = report_blocks.key_figures(snapshot or {}, report_type, lang, corpus_stats=stats, sentiment=sentiment,
                                     cited=len(order), chains=len(chains))
    takeaways_html = ''
    if takeaways_md:
        takeaways_html = f'<div class="gp-takeaways"><h2>{esc(L["takeaways"])}</h2>{report_markdown.to_html(takeaways_md)}</div>'
    toc_html = ''
    if len(sections) >= 3:
        lis = ''.join(f'<li><a href="#sec-{i}">{esc(_strip_number(t))}</a></li>' for i, (t, _) in enumerate(sections, 1))
        toc_html = f'<nav class="gp-toc"><h2>{esc(L["toc"])}</h2><ol>{lis}</ol></nav>'

    body_html = ''.join(f'<section class="gp-sec" id="sec-{i}"><h2>{esc(t)}</h2>{h}</section>'
                        for i, ((t, _), h) in enumerate(zip(sections, section_htmls), 1))
    if not sections and not (lead_html or takeaways_html):
        body_html = ''

    alert = ''
    if not success:
        alert = (f'<div class="gp-alert"><strong>{esc(L["degraded_title"])}</strong>'
                 f'{esc(L["degraded_text"].format(error=error or "—"))}</div>')
        if not sections and figures:                                   # mode dégradé : données seules, sans texte
            body_html += (f'<section class="gp-sec"><div>{"".join(figures.values())}</div></section>')
            placement['dropped'] = []

    cited_articles = {num for kind, num in order if kind == 'a'}
    try:
        snapshot_text = report_blocks_snapshot_text(snapshot)
        check = report_citations.check_citations(text, order, articles, snapshot_text=snapshot_text, evidence_text=evidence)
    except Exception as e:                       # le contrôle ne doit jamais empêcher la production du rapport
        check = {'error': str(e)[:200]}

    data_ts = ((snapshot or {}).get('snapshot_at') or '') if cite_stats.get('data_refs') else None
    annex_html, citations = build_annex(order, articles, rag_docs, lang, dangling=cite_stats['dangling'], data_snapshot_ts=data_ts)
    if not articles and not rag_docs and not order and data_ts is None:
        annex_html = ''

    # méthodologie du Facteur Z : après les sources, seulement si le rapport s'en sert (tableau affiché ou valeurs transmises au modèle)
    sector_z = 'facteur_z_table' in figures or report_resources.uses(resources, 'facteur_z_sectors')
    feeds_fg = (('fear_greed_gauge' in figures or report_resources.uses(resources, 'fear_greed_market'))
                and 'factor_z' in ((snapshot or {}).get('fear_greed_market') or {}).get('components', {}))
    z_method = report_blocks.zfactor_methodology(lang, sector=sector_z, feeds_fear_greed=feeds_fg,
                                                 has_global=report_resources.uses(resources, 'facteur_z'))
    satellite_places = [report_blocks_place_name(k, lang) for k in (satellite or {})]
    layers = report_resources.describe(
        resources, lang=lang, stats=stats, snapshot=snapshot, model=model, fallback_from=fallback_from, figure_ids=list(figures),
        satellite_places=satellite_places, cited_articles=len(cited_articles), selected=len(articles),
        data_refs=cite_stats.get('data_refs', 0), chains=len(chains), citation_check=check)
    document = (f'<article class="gp-report" lang="{esc(lang)}" data-report-type="{esc(report_type, quote=True)}">'
                f'{report_theme.style_tag() if with_style else ""}'
                f'{_cover(report_type, lang, generated_at, stats, len(order), len(rag_docs), snapshot)}'
                f'{alert}{kpis}{takeaways_html}{toc_html}{lead_html}{body_html}{annex_html}{z_method}'
                f'{_method_note(lang, stats, layers)}</article>')
    document = report_layout.number_figures(document, lang).replace(report_markdown.DATA_LABEL_PLACEHOLDER, esc(L['data_tag']))

    plain = re.sub(report_markdown.REF_OPEN + r'([0-9, ]+)' + report_markdown.REF_CLOSE, r'[\1]', text)
    plain = plain.replace(report_markdown.DATA_REF, f"[{L['data_tag']}]")
    last_line = next((l.strip() for l in reversed(plain.split('\n')) if l.strip()), '')
    quality = {
        'truncated': bool(len(last_line) > 80 and re.search(r'[A-Za-zÀ-ÿ0-9,;]$', last_line)),
        'language_ok': language_matches(plain, lang),
        'sections': len(sections), 'expected_sections': EXPECTED_SECTIONS, 'has_takeaways': bool(takeaways_md),
        'cited': len(order), 'dangling': cite_stats['dangling'], 'data_refs': cite_stats.get('data_refs', 0),
        'coverage': round(len(cited_articles) / len(articles), 3) if articles else None,
        'chains': len(chains), 'scenarios': scen_cards, 'figures_placed': len(placement['by_marker']) + len(placement['by_plan']),
        'figures_dropped': placement['dropped'], 'text_chars': len(plain),
        'citation_check': check, 'source_types': check.get('source_types', {}) if isinstance(check, dict) else {},
        'method_layers': layers,
    }
    return {
        'html': document, 'markdown': plain, 'sections': [{'n': i, 'title': t} for i, (t, _) in enumerate(sections, 1)],
        'citations': citations, 'chains': chains, 'stats': stats, 'quality': quality, 'sentiment': sentiment,
        'takeaways': takeaways_md, 'generated_at': generated_at.isoformat(), 'lang': lang, 'report_type': report_type,
    }
