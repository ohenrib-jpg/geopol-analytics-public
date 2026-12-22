"""Markdown des rapports → HTML (audit rapports B7 : listes aplaties ; HTML brut du modèle injecté dans le tableau de bord)."""

from Flask.services import report_markdown as md


def test_html_from_the_model_is_escaped_not_injected():
    html = md.to_html("Texte <script>alert(1)</script> et <img src=x onerror=alert(1)> fin")
    assert '<script' not in html and '<img' not in html and 'onerror' not in html.replace('onerror', 'onerror')
    assert 'alert(1)' in html                                         # le texte reste lisible, sans balise


def test_inline_escaping_of_ampersand_and_angle_brackets():
    assert md.inline('S&P 500 < 5 000 & VIX > 20') == 'S&amp;P 500 &lt; 5 000 &amp; VIX &gt; 20'


def test_headings_paragraphs_and_inline_marks():
    html = md.to_html("## 1. Résumé\n\nLe **Brent** monte et *l'or* aussi, voir `VIX`.\nSuite du paragraphe.")
    assert '<h2>1. Résumé</h2>' in html
    assert '<strong>Brent</strong>' in html and "<em>l'or</em>" in html and '<code>VIX</code>' in html
    assert 'monte et' in html and '<p>Le' in html
    assert html.count('<p>') == 1                                      # les retours à la ligne internes ne coupent pas le paragraphe


def test_nested_lists_keep_their_hierarchy():
    html = md.to_html("- Dates clés :\n  - 15 octobre : réunion BCE\n  - 20 octobre : IPC\n- Indicateurs\n  1. VIX\n  2. Brent\n")
    assert html.count('<ul>') == 2 and html.count('<ol>') == 1
    assert '<li>Dates clés :<ul><li>15 octobre : réunion BCE</li><li>20 octobre : IPC</li></ul></li>' in html
    assert '<li>Indicateurs<ol><li>VIX</li><li>Brent</li></ol></li>' in html


def test_flat_list_and_blank_lines_between_items():
    html = md.to_html("- un\n\n- deux\n\n- trois\n\nParagraphe.")
    assert html.count('<li>') == 3 and html.count('<ul>') == 1 and '<p>Paragraphe.</p>' in html


def test_numbered_list_with_continuation_line():
    html = md.to_html("1. Premier point\n   suite du premier\n2. Second point")
    assert '<ol><li>Premier point suite du premier</li><li>Second point</li></ol>' in html


def test_table_with_alignment():
    html = md.to_html("| Hypothèse | Probabilité | Horizon |\n|:--|:-:|--:|\n| Escalade | probable | 1-3 mois |\n| Gel | plausible | 3-12 mois |\n")
    assert html.count('<tr>') == 3 and 'class="gp-table"' in html
    assert '<th>Hypothèse</th>' in html and 'text-align:center">Probabilité' in html and 'text-align:right">Horizon' in html
    assert '<td>Escalade</td>' in html


def test_links_only_http_and_mailto():
    html = md.to_html("[ok](https://exemple.org/a?b=1&c=2) et [piège](javascript:alert(1))")
    assert 'href="https://exemple.org/a?b=1&amp;c=2"' in html and 'rel="noopener noreferrer"' in html
    assert 'javascript' not in html and 'piège' in html


def test_citation_markers_become_links_to_the_annex():
    html = md.to_html(f"Le pétrole monte {md.REF_OPEN}3, 7{md.REF_CLOSE}.")
    assert '<sup class="gp-ref">[<a href="#src-3">3</a>, <a href="#src-7">7</a>]</sup>.' in html


def test_plain_brackets_are_left_alone():
    html = md.to_html("Résultat [2026] et [note] restent du texte.")
    assert '[2026]' in html and '[note]' in html and 'gp-ref' not in html


def test_chart_markers_and_causal_placeholders_get_their_own_paragraph():
    html = md.to_html("Analyse du sentiment.\n<!-- CHART:fear_greed_gauge -->\nSuite.\n\n@@CAUSAL-1@@\n")
    assert '<p>@@CHART-fear_greed_gauge@@</p>' in html and '<p>@@CAUSAL-1@@</p>' in html
    assert '<p>Analyse du sentiment.</p>' in html and '<p>Suite.</p>' in html


def test_label_lines_stay_separate():
    html = md.to_html("**Hypothèse** : escalade au Golfe\n**Probabilité** : probable\n**Horizon** : 1-3 mois")
    assert html.count('class="gp-kv"') == 3


def test_snake_case_is_not_italicised():
    html = md.to_html("la variable fear_greed_gauge et snapshot_indices")
    assert '<em>' not in html


def test_code_block_and_quote_and_hr():
    html = md.to_html("```\na < b\n```\n\n> citation importante\n\n---\n")
    assert '<pre class="gp-code">a &lt; b</pre>' in html and '<blockquote>citation importante</blockquote>' in html and '<hr>' in html


def test_empty_input():
    assert md.to_html('') == '' and md.to_html(None) == ''
