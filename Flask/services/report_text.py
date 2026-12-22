"""
Flask/services/report_text.py
Texte brut du modèle → matière propre du rapport : nettoyage, chaînes causales, citations, sections.

Corrige les défauts de l'audit rapports (8 octobre 2026) :
  B1  les balises `[CAUSAL: cause -> effet (confidence: high)]` du prompt n'étaient jamais reconnues (l'expression régulière
      attendait « → » et « confiance: haute ») : balises visibles dans le texte et flux OMEGA vide. La reconnaissance accepte
      maintenant les deux flèches, `confidence`/`confiance`, high/medium/low et haute/moyenne/faible ; les schémas en
      caractères de boîte (│ ▼) recopiés du contexte sont retirés ou, quand ils se laissent lire, convertis en chaîne causale ;
  B2  l'annexe listait les 60 premiers articles du corpus : elle ne liste plus que les sources CITÉES, renumérotées dans
      l'ordre d'apparition dans le texte (les renvois à des numéros qui n'existent pas sont retirés et comptés) ;
  B3  « Supplementary Reference Sources » tirées de la mémoire du modèle : toute section finale de sources/références
      écrite par le modèle est supprimée (l'annexe est produite par le système) ;
  B4  espaces avant les points et virgules.
"""

import os
import re
import unicodedata
from typing import Dict, List, Optional, Tuple

try:
    from Flask.services.report_markdown import CAUSAL_PLACEHOLDER, DATA_REF, REF_CLOSE, REF_OPEN
except ImportError:                                                  # exécution depuis le dossier Flask/
    from services.report_markdown import CAUSAL_PLACEHOLDER, DATA_REF, REF_CLOSE, REF_OPEN

# ── Nettoyage général ────────────────────────────────────────────────────────

_THINK = re.compile(r'<think>[\s\S]*?</think>|<think>[\s\S]*$', re.I)

# Étiquettes internes du prompt que le modèle recopie parfois : [LABEL], [LABEL: …]
INTERNAL_LABELS = [
    'CONTEXTE ENRICHI', 'ENRICHED CONTEXT', "CORPUS D'ARTICLES", 'ARTICLE CORPUS', 'SENTIMENT STATISTICS',
    'STATISTIQUES', 'ACTEURS CLÉS', 'RAG', 'DONNÉES ÉCONOMIQUES STRUCTURÉES', 'PRÉCÉDENTS CAUSAUX',
    'SUPPLEMENTARY RESEARCH ENRICHMENT', 'snapshot_indices', 'snapshot_commodities', 'fear_greed_gauge',
    'facteur_z_table', 'quant_lab_summary', 'energy_stress_gauge', 'sentiment_timeline', 'sentiment_distribution',
    'theme_distribution', 'QUANT LAB', 'SYSTÉMIQUE', 'SYSTEMIQUE', 'MARKET DATA', 'DONNÉES MARCHÉ',
    'THEORIE DES JEUX', 'GAME THEORY', 'PYRAMIDE MASLOW', 'MASLOW PYRAMID', 'MACRO — PRÉVISIONS FMI', 'MACRO — BRI',
    'Sécurité énergétique', 'Energy Security',
]
_LABEL_RX = [re.compile(r'\[' + re.escape(label) + r'[^\]]*\]', re.I) for label in INTERNAL_LABELS]
_LABEL_LINE_RX = re.compile(
    r'^\s*(?:CONTEXTE ENRICHI|ENRICHED CONTEXT|CORPUS D.ARTICLES|ARTICLE CORPUS|STATISTIQUES|SENTIMENT STATISTICS|'
    r'ACTEURS CL[EÉ]S|DONN[EÉ]ES [EÉ]CONOMIQUES STRUCTUR[EÉ]ES|PR[EÉ]C[EÉ]DENTS CAUSAUX|QUANT LAB|SYST[EÉ]MIQUE|'
    r'MARKET DATA|DONN[EÉ]ES MARCH[EÉ])\b[^\n]{0,80}$', re.I | re.M)

_BOX = re.compile('[─-╿▲▼►◄]')
_BRACKET_ONLY = re.compile(r'^\s*\[[^\[\]]{1,140}\]\s*$')
_SOURCES_HEADING = re.compile(
    r'^\s*#{1,6}\s*(?:\d+[.)]\s*)?(?:supplementary\s+reference\s+sources?|additional\s+(?:reference\s+)?sources?|'
    r'r[eé]f[eé]rences?|bibliograph\w*|sources?(?:\s+(?:de\s+)?r[eé]f[eé]rences?)?|'
    r'sources?\s+(?:compl[eé]mentaires?|consult[eé]es?|used)|r[eé]f[eé]rences?\s+(?:compl[eé]mentaires?|bibliographiques?)|'
    r'sources?\s+de\s+r[eé]f[eé]rence\s+compl[eé]mentaires?)\s*:?\s*#*\s*$', re.I)
_ANY_HEADING = re.compile(r'^\s*#{1,6}\s+\S')


def strip_think(raw: str) -> str:
    return _THINK.sub('', raw or '').strip()


def strip_internal_labels(text: str) -> str:
    for rx in _LABEL_RX:
        text = rx.sub('', text)
    return _LABEL_LINE_RX.sub('', text)


def strip_trailing_sources(text: str) -> str:
    """Retire les sections « Sources / Références / Supplementary Reference Sources » écrites par le modèle (celles-ci
    viennent de sa mémoire, pas du corpus ; l'annexe du rapport est produite par le système)."""
    lines = text.split('\n')
    out, skipping = [], False
    for line in lines:
        if _SOURCES_HEADING.match(line):
            skipping = True
            continue
        if skipping and _ANY_HEADING.match(line):
            skipping = False
        if not skipping:
            out.append(line)
    return '\n'.join(out)


def convert_or_strip_diagrams(text: str) -> str:
    """Schémas en caractères de boîte (│ ▼ ┌ ─…) : retirés ; si le schéma encadre deux libellés `[Cause]` … `[Effet]` (et
    éventuellement `(Confidence: High)`), il est converti en balise [CAUSAL: …] pour ne pas perdre l'information."""
    lines = text.split('\n')
    n = len(lines)
    out: List[str] = []
    i = 0
    while i < n:
        if not _BOX.search(lines[i]) and not (_BRACKET_ONLY.match(lines[i]) and i + 1 < n and _BOX.search(lines[i + 1])):
            out.append(lines[i])
            i += 1
            continue
        # début d'un bloc de schéma : on avale les lignes contiguës de boîte ou de libellé entre crochets
        j = i
        while j < n and lines[j].strip() and (_BOX.search(lines[j]) or _BRACKET_ONLY.match(lines[j])
                                              or re.match(r'^\s*\(?\s*(?:confidence|confiance)\b', lines[j], re.I)):
            j += 1
        block = lines[i:j]
        labels = [b.strip()[1:-1].strip() for b in block if _BRACKET_ONLY.match(b)]
        joined = ' '.join(block)
        conf = re.search(r'(?:confidence|confiance)\s*[:=]?\s*([A-Za-zéèÉ]+)', joined, re.I)
        if len(labels) >= 2:
            out.append(f"[CAUSAL: {labels[0]} -> {labels[-1]} (confidence: {conf.group(1) if conf else 'medium'})]")
        i = max(j, i + 1)
    return '\n'.join(out)


def fix_typography(text: str) -> str:
    """Espaces parasites : avant un point ou une virgule, doubles espaces (hors blocs de code et tableaux)."""
    fixed = []
    in_code = False
    for line in text.split('\n'):
        if line.strip().startswith('```'):
            in_code = not in_code
        if in_code or line.lstrip().startswith('|'):
            fixed.append(line)
            continue
        line = re.sub(r'(?<=\S)[  ]+([.,])(?=\s|$|\)|\])', r'\1', line)
        line = re.sub(r'(?<=\S) {2,}(?=\S)', ' ', line)
        fixed.append(line)
    return '\n'.join(fixed)


def strip_leading_title(text: str) -> str:
    """Titre de niveau 1 écrit par le modèle en tête de rapport : retiré (la couverture porte déjà le titre)."""
    return re.sub(r'\A\s*#[ \t]+[^\n]*\n+', '', text, count=1)


# Renvois aux données de marché : le modèle écrit [Snapshot], [Data], [Snapshot; Quantitative Data] ou même [Snapshot, 188]
# (données + article 188 dans le même crochet). Ils deviennent une marque « données » (⟦D⟧) ; les numéros d'article restent des
# renvois ordinaires. Fait AVANT le retrait des étiquettes internes, qui supprimerait « [Market data] ».
DATA_LABELS = {'snapshot', 'data', 'market data', 'market snapshot', 'quantitative data', 'quant data', 'quant lab',
               'donnees', 'donnees de marche', 'donnees quantitatives', 'instantane de marche', 'donnees marche'}
_DATA_BRACKET = re.compile(r'\[\s*([^\[\]]{3,90}?)\s*\]')


def _fold_label(s: str) -> str:
    return ''.join(c for c in unicodedata.normalize('NFKD', s) if not unicodedata.combining(c)).lower().strip(' .:')


def mark_data_citations(text: str) -> str:
    def repl(m):
        parts = [p.strip() for p in re.split(r'[;,]', m.group(1)) if p.strip()]
        found, nums = 0, []
        for p in parts:
            if _fold_label(p) in DATA_LABELS:
                found += 1
            elif re.fullmatch(r'R?\d{1,4}', p):
                nums.append(p)
            else:
                return m.group(0)
        if not found:
            return m.group(0)
        return DATA_REF + (f"[{', '.join(nums)}]" if nums else '')
    out = _DATA_BRACKET.sub(repl, text)
    return re.sub(r'(?:' + re.escape(DATA_REF) + r'\s*){2,}', DATA_REF, out)


def clean_model_output(raw: str) -> str:
    """Enchaînement standard appliqué au texte brut avant toute analyse."""
    text = mark_data_citations(strip_leading_title(strip_think(raw)))
    text = strip_internal_labels(text)
    text = convert_or_strip_diagrams(text)
    text = strip_trailing_sources(text)
    text = fix_typography(text)
    return re.sub(r'\n{3,}', '\n\n', text).strip()


# ── Chaînes causales ─────────────────────────────────────────────────────────

CONFIDENCE_WORDS = {
    'high': 'high', 'haute': 'high', 'haut': 'high', 'elevee': 'high', 'élevée': 'high', 'forte': 'high', 'fort': 'high',
    'medium': 'medium', 'moyenne': 'medium', 'moyen': 'medium', 'modere': 'medium', 'modérée': 'medium',
    'low': 'low', 'faible': 'low', 'basse': 'low', 'bas': 'low',
}
CONFIDENCE_SCORE = {'high': 0.9, 'medium': 0.6, 'low': 0.3}
# Vocabulaire historique des consommateurs OMEGA / Tradebot (flux `omega:report_causal_chains`)
CONFIDENCE_LEGACY = {'high': 'haute', 'medium': 'moyenne', 'low': 'faible'}

# Type de relation déclaré par le modèle (lot 1 du 15 octobre 2026 : « confiance élevée » ne disait pas de QUOI)
RELATION_WORDS = {
    'causal': 'causal', 'causality': 'causal', 'causalite': 'causal', 'causalité': 'causal', 'cause': 'causal', 'documented': 'causal',
    'documentee': 'causal', 'documentée': 'causal', 'documented causality': 'causal', 'causalite documentee': 'causal',
    'causalité documentée': 'causal', 'mechanism': 'causal', 'mecanisme': 'causal', 'mécanisme': 'causal',
    'precursor': 'precursor', 'precurseur': 'precursor', 'précurseur': 'precursor', 'leading': 'precursor',
    'leading indicator': 'precursor', 'signal precurseur': 'precursor', 'signal précurseur': 'precursor', 'precursor signal': 'precursor',
    'association': 'association', 'correlation': 'association', 'corrélation': 'association', 'correlated': 'association',
    'co-movement': 'association', 'comovement': 'association',
}

_CAUSAL = re.compile(
    r'\[\s*CAUSAL\s*:\s*(?P<cause>.+?)\s*(?:->|-->|→|⇒|=>|—>|➔|➜)\s*(?P<effect>.+?)'
    r'(?P<meta>(?:(?:\s*[(,;|–—-]*\s*(?:confidence|confiance|conf\.?)\s*[:=]?\s*[A-Za-zéèÉÈ]+'
    r'|\s*[(,;|–—-]+\s*(?:type|relation)\s*[:=]\s*[A-Za-zéèÉÈ\- ]{3,30}?)\s*\)?)+)?\s*\]',
    re.I | re.S)
_META_CONF = re.compile(r'(?:confidence|confiance|conf\.?)\s*[:=]?\s*([A-Za-zéèÉÈ]+)', re.I)
_META_TYPE = re.compile(r'(?:type|relation)\s*[:=]\s*([A-Za-zéèÉÈ\- ]+?)\s*(?:[;,|)\]]|$)', re.I)


def normalize_confidence(word: Optional[str]) -> Optional[str]:
    return CONFIDENCE_WORDS.get((word or '').strip().lower()) if word else None


def normalize_relation(word: Optional[str]) -> Optional[str]:
    """'causal' | 'precursor' | 'association' | None (type absent ou inconnu : jamais deviné)."""
    return RELATION_WORDS.get(re.sub(r'\s+', ' ', (word or '').strip().lower())) if word else None


_LIST_LINE = re.compile(r'^\s*(?:[-*+•]|\d{1,2}[.)])\s+')


def _tag_scope(block: str, tag_pos: int) -> str:
    """Texte dont les renvois [n] sont ceux de la relation : l'élément de liste qui porte la balise, sinon le paragraphe entier."""
    lines = block.split('\n')
    if len(lines) > 1 and _LIST_LINE.match(lines[0]):
        offset = 0
        for line in lines:
            if offset <= tag_pos <= offset + len(line):
                return line
            offset += len(line) + 1
    return block


def extract_causal(text: str) -> Tuple[str, List[dict]]:
    """Remplace chaque balise [CAUSAL: …] par un marqueur de bloc @@CAUSAL-n@@ placé APRÈS le paragraphe qui la contient
    (une balise en fin de phrase, dans un paragraphe ou un élément de liste, ne casse ni l'un ni l'autre).
    Retourne (texte, [{'n', 'cause', 'effect', 'confidence' (high|medium|low|None), 'relation' (causal|precursor|association|None),
    'cited' [('a'|'r', numéro)…] : renvois du paragraphe, avant renumérotation}])."""
    chains: List[dict] = []
    blocks = re.split(r'\n\s*\n', text)
    out_blocks: List[str] = []
    previous = ''
    for block in blocks:
        found: List[int] = []

        def repl(m):
            cause = re.sub(r'\s+', ' ', m.group('cause')).strip(' .;:')
            effect = re.sub(r'\s+', ' ', m.group('effect')).strip(' .;:')
            if not cause or not effect or len(cause) > 300 or len(effect) > 300:
                return m.group(0)
            meta = m.group('meta') or ''
            cm, tm = _META_CONF.search(meta), _META_TYPE.search(meta)
            chains.append({'n': len(chains) + 1, 'cause': cause, 'effect': effect,
                           'confidence': normalize_confidence(cm.group(1)) if cm else None,
                           'relation': normalize_relation(tm.group(1)) if tm else None,
                           '_pos': m.start()})
            found.append(len(chains))
            return ''
        cleaned = _CAUSAL.sub(repl, block)
        alone = not cleaned.strip()                                    # balise seule dans son bloc : renvois du paragraphe précédent
        for n in found:
            c = chains[n - 1]
            pos = c.pop('_pos')
            c['cited'] = cited_refs(previous if alone else _CAUSAL.sub('', _tag_scope(block, pos)))
        cleaned = re.sub(r'[ \t]+\n', '\n', cleaned)
        cleaned = re.sub(r'[ \t]{2,}', ' ', cleaned).rstrip()
        if cleaned.strip():
            out_blocks.append(cleaned)
            previous = cleaned
        out_blocks.extend(CAUSAL_PLACEHOLDER.format(n) for n in found)
    return '\n\n'.join(out_blocks), chains


def cited_refs(text: str) -> List[Tuple[str, int]]:
    """Renvois [n] / [R n] d'un texte brut, dans l'ordre, sans doublon : [('a', 4), ('a', 9), ('r', 2)]."""
    out: List[Tuple[str, int]] = []
    for m in _CITE_GROUP.finditer(text):
        for kind, num in expand_refs(m.group(1)):
            key = ('r' if kind == 'R' else 'a', num)
            if key not in out:
                out.append(key)
    return out


def enrich_chains(chains: List[dict], order: List[Tuple[str, int]], articles: List[dict], rag_docs: Optional[List[dict]] = None) -> None:
    """Ajoute à chaque relation ce que le SYSTÈME sait d'elle, par opposition à ce que le modèle déclare (`confidence`, `relation`) :
      sources        numéros d'annexe des sources citées dans son paragraphe (les renvois supprimés ne comptent pas) ;
      n_sources      nombre de sources (éditeurs) DISTINCTES parmi elles ; n_fragile : dont à attribuer (média d'État, partisan,
                     opinion, réseau social, agrégateur) ;
      corroboration  none (aucune source) | fragile (que des sources à attribuer) | single (1 source solide) | moderate (2) | strong (≥ 3).
    Deux articles du même éditeur comptent pour une source ; deux éditeurs qui reprennent la même dépêche en comptent deux
    (l'indépendance éditoriale n'est pas mesurée : d'où « distinctes », pas « indépendantes »)."""
    try:
        from Flask.services import report_sources
    except ImportError:
        from services import report_sources
    index = {key: k for k, key in enumerate(order, 1)}
    by_ref = {a['ref']: a for a in articles if 'ref' in a}
    rag_docs = rag_docs or []
    for c in chains:
        keys = [k for k in c.pop('cited', []) if k in index]
        solid, fragile = set(), set()
        for kind, num in keys:
            if kind == 'a' and num in by_ref:
                art = by_ref[num]
                name = re.sub(r'\s+', ' ', str(art.get('source') or '')).strip().lower() or f"#{num}"
                (fragile if report_sources.is_fragile(art.get('source_type') or '') else solid).add(name)
            elif kind == 'r':
                doc = rag_docs[num - 1] if 1 <= num <= len(rag_docs) else {}
                solid.add('rag:' + (str(doc.get('source') or '').strip().lower() or str(num)))
        solid -= fragile                                              # un éditeur à la fois solide et fragile : fragile l'emporte
        n_solid = len(solid)
        c['sources'] = sorted(index[k] for k in keys)
        c['n_sources'] = n_solid + len(fragile)
        c['n_fragile'] = len(fragile)
        c['corroboration'] = ('none' if not c['n_sources'] else 'fragile' if not n_solid
                              else 'single' if n_solid == 1 else 'moderate' if n_solid == 2 else 'strong')


# Plafond de la confiance publiée au flux par la corroboration MESURÉE (décision du 15 octobre 2026). Le modèle déclare high / medium /
# low ; or le Trade-Bot lit cette estimation comme une fiabilité (`causal_learning.assess_chains_with_reliability` : trois chaînes
# « high » suffisent à rendre le signal décisif, donc à se passer du LLM) et le graphe OMEGA comme le poids d'un lien. Une relation
# sans source, appuyée sur des sources à attribuer seulement ou sur une seule source ne peut donc pas être « high » au flux.
# `REPORT_CAUSAL_CAP=0` rétablit les valeurs déclarées (retour arrière sans déploiement de code).
CORROBORATION_CAP = {'none': 'low', 'fragile': 'low', 'single': 'medium', 'moderate': 'high', 'strong': 'high'}
_RANK = {'low': 1, 'medium': 2, 'high': 3}


def cap_enabled() -> bool:
    return os.environ.get('REPORT_CAUSAL_CAP', '1').strip().lower() not in ('0', 'false', 'off', 'no')


def effective_confidence(declared: Optional[str], corroboration: Optional[str], enabled: Optional[bool] = None) -> Optional[str]:
    """Confiance publiée : la déclarée, plafonnée par la corroboration. Jamais relevée ; une corroboration inconnue (relation
    sans mesure : rapport d'avant ce lot, appel direct) ne plafonne pas."""
    if declared not in _RANK or corroboration not in CORROBORATION_CAP or not (cap_enabled() if enabled is None else enabled):
        return declared
    cap = CORROBORATION_CAP[corroboration]
    return declared if _RANK[declared] <= _RANK[cap] else cap


def _feed_entry(c: dict, enabled: Optional[bool] = None) -> dict:
    declared = c['confidence']
    effective = effective_confidence(declared, c.get('corroboration'), enabled)
    entry = {
        '@type': 'CausalRelation',
        'cause': c['cause'],
        'effect': c['effect'],
        'confidence': CONFIDENCE_LEGACY[effective],              # confiance publiée (plafonnée) : celle que les consommateurs lisent
        'confidence_score': CONFIDENCE_SCORE[effective],
        'declared_confidence': CONFIDENCE_LEGACY[declared],       # estimation du modèle, telle qu'il l'a écrite
        'declared_confidence_score': CONFIDENCE_SCORE[declared],
    }
    if effective != declared:
        entry['capped_by'] = c.get('corroboration')
    if c.get('relation'):
        entry['relation_type'] = c['relation']
    if c.get('corroboration'):
        entry.update({'corroboration': c['corroboration'], 'supporting_sources': c.get('n_sources', 0),
                      'fragile_sources': c.get('n_fragile', 0)})
    return entry


def causal_feed(chains: List[dict], report_type: str, now_iso: str) -> dict:
    """Document JSON-LD publié pour OMEGA / Tradebot. Les chaînes sans niveau de confiance ne partent pas au flux."""
    rated = [c for c in chains if c.get('confidence')]
    return {
        '@context': 'https://schema.org',
        '@type': 'AnalysisReport',
        'name': f'EMMA Intelligence — {report_type}',
        'dateCreated': now_iso,
        'report_type': report_type,
        'causal_chains': [_feed_entry(c) for c in rated],
    }


# ── Citations ────────────────────────────────────────────────────────────────

_CITE_GROUP = re.compile(r'\[\s*((?:R?\d{1,4})(?:\s*(?:,|;|–|-|et|and|&)\s*(?:R?\d{1,4}))*)\s*\]')
_CITE_TOKEN = re.compile(r'(R?)(\d{1,4})|([–-])')
def expand_refs(group: str) -> List[Tuple[str, int]]:
    """« 4, 9–11, R2 » → [('', 4), ('', 9), ('', 10), ('', 11), ('R', 2)] (les plages de 25 numéros au plus sont développées)."""
    tokens = [(m.group(1), int(m.group(2))) if m.group(2) else ('-', 0) for m in _CITE_TOKEN.finditer(group)]
    refs: List[Tuple[str, int]] = []
    i = 0
    while i < len(tokens):
        kind, num = tokens[i]
        if kind == '-':
            i += 1
            continue
        if i + 2 < len(tokens) and tokens[i + 1][0] == '-' and tokens[i + 2][0] != '-' \
                and tokens[i + 2][1] > num and tokens[i + 2][1] - num <= 25 and kind == tokens[i + 2][0]:
            refs.extend((kind, k) for k in range(num, tokens[i + 2][1] + 1))
            i += 3
            continue
        refs.append((kind, num))
        i += 1
    return refs


DANGLING_MARGIN = 40            # [n] avec n ≤ corpus + 40 : numéro de source inventé ; au-delà, c'est autre chose ([2026])


def renumber_citations(text: str, n_articles: int, n_rag: int = 0) -> Tuple[str, List[Tuple[str, int]], dict]:
    """Renumérote les renvois [n] dans l'ordre d'apparition. Retourne (texte avec ⟦a, b⟧, ordre, stats) où `ordre[k-1]`
    = ('a', numéro d'article) ou ('r', numéro de document RAG) pour le renvoi k du rapport.
    Les renvois à une source inexistante sont retirés et comptés (`dangling`)."""
    order: List[Tuple[str, int]] = []
    index: Dict[Tuple[str, int], int] = {}
    stats = {'groups': 0, 'dangling': 0, 'kept': 0, 'data_refs': text.count(DATA_REF)}

    def repl(m):
        refs = expand_refs(m.group(1))
        valid, invalid = [], 0
        for kind, num in refs:
            is_rag = (kind == 'R')
            limit = n_rag if is_rag else n_articles
            if 1 <= num <= limit:
                valid.append(('r' if is_rag else 'a', num))
            elif num <= limit + DANGLING_MARGIN:
                invalid += 1
            else:
                return m.group(0)                                       # [2026] et autres crochets : pas une citation
        stats['groups'] += 1
        stats['dangling'] += invalid
        if not valid:
            return ''
        new = []
        for key in valid:
            if key not in index:
                order.append(key)
                index[key] = len(order)
            new.append(index[key])
        stats['kept'] += len(new)
        return f"{REF_OPEN}{', '.join(str(k) for k in sorted(set(new)))}{REF_CLOSE}"

    out = _CITE_GROUP.sub(repl, text)
    # [1][3] → [1, 3] : les groupes collés sont fusionnés (lecture et annexe plus claires)
    adjacent = re.compile(re.escape(REF_OPEN) + r'([0-9, ]+)' + re.escape(REF_CLOSE) + r'\s*' + re.escape(REF_OPEN) + r'([0-9, ]+)' + re.escape(REF_CLOSE))
    while adjacent.search(out):
        out = adjacent.sub(lambda m: REF_OPEN + ', '.join(str(n) for n in sorted({int(x) for x in (m.group(1) + ',' + m.group(2)).split(',') if x.strip()})) + REF_CLOSE, out, count=1)
    # une citation retirée laisse parfois « mot  . » : l'espace avant la ponctuation est repris ici
    out = re.sub(r'(?<=\S)[ \u00a0]+([.,;])(?=\s|$)', r'\1', out)
    return out, order, stats


# ── Sections ─────────────────────────────────────────────────────────────────

_SECTION = re.compile(r'^##\s+(.*?)\s*#*\s*$', re.M)


def split_sections(text: str) -> Tuple[str, List[Tuple[str, str]]]:
    """(préambule, [(titre, corps Markdown)]) découpé sur les titres de niveau 2."""
    matches = list(_SECTION.finditer(text))
    if not matches:
        return text.strip(), []
    pre = text[:matches[0].start()].strip()
    sections = []
    for k, m in enumerate(matches):
        end = matches[k + 1].start() if k + 1 < len(matches) else len(text)
        title = re.sub(r'[*_`]+', '', m.group(1)).strip(' :\t')          # « ## **1. Résumé** » → « 1. Résumé »
        sections.append((title, text[m.end():end].strip()))
    return pre, sections


def section_number(title: str) -> Optional[int]:
    m = re.match(r'^\s*(\d{1,2})[.)]\s', title)
    return int(m.group(1)) if m else None


def _main(argv=None) -> int:
    """python -m Flask.services.report_text [--env CHEMIN/.env] : effet du plafond sur le flux OMEGA actuellement publié."""
    import argparse
    import json
    parser = argparse.ArgumentParser(description="Chaînes causales du dernier rapport : confiance déclarée et publiée")
    parser.add_argument('--env', default=None, help='chemin du fichier .env (REDIS_URL)')
    args = parser.parse_args(argv)
    try:
        from dotenv import load_dotenv
        load_dotenv(args.env) if args.env else load_dotenv()
    except ImportError:
        pass
    from Flask.utils.redis_cache import redis_get
    feed = redis_get('omega:report_causal_chains')
    if not isinstance(feed, dict) or not feed.get('causal_chains'):
        print("Aucune chaîne causale dans omega:report_causal_chains.")
        return 0
    print(f"{feed.get('name', '')} — {feed.get('dateCreated', '')} — plafond {'actif' if cap_enabled() else 'DÉSACTIVÉ (REPORT_CAUSAL_CAP=0)'}")
    capped = 0
    for c in feed['causal_chains']:
        declared = c.get('declared_confidence', c.get('confidence'))
        shown = f"{declared} → {c.get('confidence')}" if declared != c.get('confidence') else str(c.get('confidence'))
        capped += declared != c.get('confidence')
        print(f"  {shown:<18} {c.get('corroboration', 'non mesurée'):<10} {c.get('relation_type', '-'):<11} "
              f"{c.get('cause', '')[:48]} → {c.get('effect', '')[:48]}")
    print(f"{capped} chaîne(s) plafonnée(s) sur {len(feed['causal_chains'])}.")
    return 0


if __name__ == '__main__':
    raise SystemExit(_main())
