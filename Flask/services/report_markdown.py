"""
Flask/services/report_markdown.py
Markdown (sortie du modèle) → HTML des rapports : titres, paragraphes, listes imbriquées, tableaux, citations, code.

Pourquoi un convertisseur maison (audit rapports, 8 octobre 2026) :
  - la bibliothèque `markdown` laisse passer le HTML brut écrit par le modèle, qui était ensuite injecté tel quel dans la
    fenêtre du tableau de bord et dans l'e-mail ; ici TOUT texte est échappé, seules les constructions Markdown connues
    produisent des balises ;
  - la version de secours précédente aplatissait les listes (sous-titres et éléments au même niveau) et ignorait les tableaux ;
  - la sortie ne porte plus de classes Tailwind (rien ne garantit qu'elles soient chargées dans l'e-mail ou à l'impression) :
    uniquement des classes `gp-…` définies par la feuille de style du rapport (report_theme.py).

Constructions reconnues : # à ###### ; paragraphes ; listes à puces et numérotées, imbriquées par indentation ; tableaux à
barres verticales ; citations `>` ; séparateurs ; blocs de code ; **gras**, *italique*, `code`, [texte](http…) ; renvois
⟦n, m⟧ produits par report_text (citations renumérotées) ; marqueurs de graphique `<!-- CHART:id -->`.
"""

import html as _html
import re
from typing import List, Tuple

REF_OPEN, REF_CLOSE = '⟦', '⟧'          # ⟦ ⟧ : renvoi vers une source du rapport
DATA_REF = '⟦D⟧'                         # renvoi aux données de marché du rapport (pas un article numéroté)
DATA_LABEL_PLACEHOLDER = '@@DATALABEL@@'  # remplacé par le libellé de la langue du rapport
CHART_PLACEHOLDER = '@@CHART-{}@@'
CAUSAL_PLACEHOLDER = '@@CAUSAL-{}@@'

_CHART_MARKER = re.compile(r'<!--\s*CHART\s*:\s*([A-Za-z0-9_]+)\s*-->')
_CHART_MARKER_ESC = re.compile(r'&lt;!--\s*CHART\s*:\s*([A-Za-z0-9_]+)\s*--&gt;')
_TAG = re.compile(r'</?[A-Za-z][^>]*>')
_HEADING = re.compile(r'^(#{1,6})\s+(.*?)\s*#*\s*$')
_HR = re.compile(r'^\s{0,3}([-*_])(?:\s*\1){2,}\s*$')
_BULLET = re.compile(r'^(\s*)([-*+•])\s+(.*)$')
_ORDERED = re.compile(r'^(\s*)(\d{1,3})[.)]\s+(.*)$')
_TABLE_SEP = re.compile(r'^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$')
_LABEL_LINE = re.compile(r'^\s*\*\*[^*]{2,60}\*\*\s*:|^\s*\*\*[^*]{2,60}:\*\*')
_SAFE_URL = re.compile(r'^(https?://|mailto:)', re.I)


def _pre(md: str) -> str:
    """Nettoyage avant analyse : balises HTML parasites retirées (le texte reste), marqueurs de graphique conservés."""
    md = (md or '').replace('\r\n', '\n').replace('\r', '\n').replace('\t', '    ')
    md = _CHART_MARKER.sub(lambda m: f'\n\n{CHART_PLACEHOLDER.format(m.group(1))}\n\n', md)
    md = re.sub(r'<br\s*/?>', '\n', md, flags=re.I)
    md = re.sub(r'</?(?:b|strong)>', '**', md, flags=re.I)
    md = re.sub(r'</?(?:i|em)>', '*', md, flags=re.I)
    md = re.sub(r'<!--.*?-->', '', md, flags=re.S)
    return _TAG.sub('', md)


def inline(text: str) -> str:
    """Markdown en ligne → HTML, après échappement complet."""
    out = _html.escape(text or '', quote=False)
    placeholders: List[str] = []

    def keep(fragment: str) -> str:
        placeholders.append(fragment)
        return f'\x00{len(placeholders) - 1}\x00'

    out = re.sub(r'`([^`]+)`', lambda m: keep(f'<code>{m.group(1)}</code>'), out)

    def link(m):
        label, url = m.group(1), _html.unescape(m.group(2)).strip()
        if not _SAFE_URL.match(url):
            return label
        return keep(f'<a href="{_html.escape(url, quote=True)}" target="_blank" rel="noopener noreferrer">{label}</a>')
    out = re.sub(r'\[([^\]]+)\]\(([^)\s]+)\)', link, out)

    def ref(m):
        nums = [n.strip() for n in m.group(1).split(',') if n.strip()]
        links = ', '.join(f'<a href="#src-{n}">{n}</a>' for n in nums)
        return keep(f'<sup class="gp-ref">[{links}]</sup>')
    out = re.sub(REF_OPEN + r'\s*([0-9,\s]+?)\s*' + REF_CLOSE, ref, out)
    if DATA_REF in out:
        out = out.replace(DATA_REF, keep(f'<sup class="gp-ref gp-ref-data">[<a href="#src-data">{DATA_LABEL_PLACEHOLDER}</a>]</sup>'))

    out = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', out)
    out = re.sub(r'(?<![\w])__(.+?)__(?![\w])', r'<strong>\1</strong>', out)
    out = re.sub(r'(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])', r'<em>\1</em>', out)
    out = re.sub(r'(?<![\w])_(?!\s)(.+?)(?<!\s)_(?![\w])', r'<em>\1</em>', out)
    return re.sub(r'\x00(\d+)\x00', lambda m: placeholders[int(m.group(1))], out)


def _split_row(line: str) -> List[str]:
    line = line.strip()
    if line.startswith('|'):
        line = line[1:]
    if line.endswith('|'):
        line = line[:-1]
    return [c.strip() for c in line.split('|')]


def _align(sep_cells: List[str]) -> List[str]:
    out = []
    for c in sep_cells:
        c = c.strip()
        out.append('right' if c.endswith(':') and not c.startswith(':') else 'center' if c.startswith(':') and c.endswith(':') else '')
    return out


_DATE_HEADERS = {'date', 'fecha', 'data', 'datum', 'дата', '日期'}
_ISO_DATE = re.compile(r'^\s*(\d{4}-\d{2}-\d{2})\b')


def _table(lines: List[str]) -> str:
    header, sep, rows = _split_row(lines[0]), _split_row(lines[1]), [_split_row(l) for l in lines[2:]]
    aligns = _align(sep)
    # calendrier (colonne « Date » en AAAA-MM-JJ) : lignes dans l'ordre chronologique, quel que soit l'ordre du modèle
    if header and header[0].strip().lower() in _DATE_HEADERS and len(rows) > 1 and all(r and _ISO_DATE.match(r[0]) for r in rows):
        rows.sort(key=lambda r: _ISO_DATE.match(r[0]).group(1))

    def cell(tag, text, i):
        a = aligns[i] if i < len(aligns) and aligns[i] else ''
        style = f' style="text-align:{a}"' if a else ''
        return f'<{tag}{style}>{inline(text)}</{tag}>'
    head = ''.join(cell('th', h, i) for i, h in enumerate(header))
    body = ''.join('<tr>' + ''.join(cell('td', c, i) for i, c in enumerate(r)) + '</tr>' for r in rows)
    return f'<table class="gp-table"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(' '))


def _list_block(lines: List[str]) -> str:
    """Liste (éventuellement imbriquée) : `lines` = lignes consécutives de la liste, y compris les suites indentées."""
    items: List[Tuple[int, str, str, List[str]]] = []          # (indent, 'ul'|'ol', texte, lignes de suite)
    for line in lines:
        m = _BULLET.match(line)
        kind = 'ul'
        if not m:
            m = _ORDERED.match(line)
            kind = 'ol'
        if m:
            items.append((len(m.group(1)), kind, m.group(3).strip(), []))
        elif items:
            items[-1][3].append(line.strip())

    def build(pos: int, base: int) -> Tuple[str, int]:
        kind = items[pos][1]
        html = [f'<{kind}>']
        while pos < len(items):
            indent, k, text, cont = items[pos]
            if indent < base:
                break
            if indent > base:                                   # sous-liste rattachée à l'élément précédent
                sub, pos = build(pos, indent)
                html[-1] = html[-1][:-5] + sub + '</li>' if html[-1].endswith('</li>') else html[-1] + sub
                continue
            body = inline(' '.join([text] + cont))
            html.append(f'<li>{body}</li>')
            pos += 1
        html.append(f'</{kind}>')
        return ''.join(html), pos

    out, pos = [], 0
    while pos < len(items):
        base = items[pos][0]
        chunk, pos = build(pos, base)
        out.append(chunk)
    return ''.join(out)


def to_html(md: str) -> str:
    """Convertit le Markdown du modèle en HTML (voir l'en-tête du module)."""
    lines = _pre(md).split('\n')
    out: List[str] = []
    i, n = 0, len(lines)
    para: List[str] = []

    def flush_para():
        if para:
            text = ' '.join(s.strip() for s in para if s.strip())
            if text:
                out.append(f'<p>{inline(text)}</p>')
            para.clear()

    while i < n:
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            flush_para()
            i += 1
            continue
        if stripped.startswith('```'):
            flush_para()
            i += 1
            code = []
            while i < n and not lines[i].strip().startswith('```'):
                code.append(lines[i])
                i += 1
            i += 1
            out.append('<pre class="gp-code">' + _html.escape('\n'.join(code), quote=False) + '</pre>')
            continue
        m = _HEADING.match(stripped)
        if m:
            flush_para()
            level = min(len(m.group(1)), 6)
            out.append(f'<h{level}>{inline(m.group(2))}</h{level}>')
            i += 1
            continue
        if _HR.match(stripped):
            flush_para()
            out.append('<hr>')
            i += 1
            continue
        if stripped.startswith('|') and i + 1 < n and _TABLE_SEP.match(lines[i + 1]):
            flush_para()
            block = [line, lines[i + 1]]
            i += 2
            while i < n and lines[i].strip().startswith('|'):
                block.append(lines[i])
                i += 1
            out.append(_table(block))
            continue
        if stripped.startswith('>'):
            flush_para()
            quote = []
            while i < n and lines[i].strip().startswith('>'):
                quote.append(lines[i].strip().lstrip('>').strip())
                i += 1
            out.append(f'<blockquote>{inline(" ".join(quote))}</blockquote>')
            continue
        if _BULLET.match(line) or _ORDERED.match(line):
            flush_para()
            block = []
            while i < n:
                cur = lines[i]
                if not cur.strip():
                    # ligne vide : la liste continue si l'élément suivant est encore une puce
                    j = i + 1
                    while j < n and not lines[j].strip():
                        j += 1
                    if j < n and (_BULLET.match(lines[j]) or _ORDERED.match(lines[j])):
                        i = j
                        continue
                    break
                if _BULLET.match(cur) or _ORDERED.match(cur):
                    block.append(cur)
                elif _indent(cur) > 0 and block:
                    block.append(cur)                              # suite d'un élément
                else:
                    break
                i += 1
            out.append(_list_block(block))
            continue
        if stripped.startswith('@@CHART-') or stripped.startswith('@@CAUSAL-'):
            flush_para()
            out.append(f'<p>{stripped}</p>')
            i += 1
            continue
        if _LABEL_LINE.match(line):
            flush_para()
            out.append(f'<p class="gp-kv">{inline(stripped)}</p>')
            i += 1
            continue
        para.append(line)
        i += 1
    flush_para()
    return '\n'.join(out)
