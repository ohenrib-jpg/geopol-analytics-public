"""
Export d'un résultat de théorie des jeux pour la réplication et la publication (lot 3 de l'audit, 12/12/2026).

Formats : JSON (le résumé complet), CSV (sections lisibles dans un tableur), LaTeX (tableaux prêts pour un article).
Chaque export porte son en-tête de reproductibilité : heure du calcul, heure de l'export, version du code déployé
(fichier `.deployed_commit` écrit par le déploiement, sinon absente), empreinte SHA-256 du résumé exporté, couverture des
sources et sources absentes. L'export porte des résultats et des entrées dérivées (écarts, comptes, scores), jamais les
données brutes des fournisseurs (ACLED, par exemple, n'en autorise pas la redistribution).
"""

import csv
import hashlib
import io
import json
import math
import os
from datetime import datetime, timezone
from typing import Dict, Optional

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
FORMATS = ('json', 'csv', 'latex')


def code_version(root: str = _REPO_ROOT) -> Optional[str]:
    """Commit déployé (écrit par deploy/deploy.ps1 dans `.deployed_commit`), ou None s'il est inconnu."""
    try:
        with open(os.path.join(root, '.deployed_commit'), encoding='utf-8') as f:
            value = f.read().strip()
        return value or None
    except OSError:
        return None


def fingerprint(summary: Dict) -> str:
    canonical = json.dumps(summary, sort_keys=True, ensure_ascii=False, separators=(',', ':'), default=str)
    return hashlib.sha256(canonical.encode('utf-8')).hexdigest()


def header(summary: Dict, version: Optional[str] = None) -> Dict:
    return {
        'scenario': summary.get('scenario'),
        'label': summary.get('label'),
        'computed_at': summary.get('timestamp'),
        'exported_at': datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        'code_version': version if version is not None else code_version(),
        'sha256': fingerprint(summary),
        'data_coverage': summary.get('data_coverage'),
        'missing_sources': summary.get('missing_sources') or [],
        'robust_alpha': summary.get('robust_alpha'),
        'source': 'Geopol Analytics, module Théorie des jeux (méthodologie § 5.3)',
    }


def _fmt(v, digits: int = 4) -> str:
    """Valeur pour un tableau : une valeur absente s'écrit « absent », jamais 0."""
    if v is None or (isinstance(v, float) and not math.isfinite(v)):
        return 'absent'
    if isinstance(v, float):
        return f'{v:.{digits}f}'.rstrip('0').rstrip('.') if v != int(v) else str(int(v))
    return str(v)


def to_json(summary: Dict, version: Optional[str] = None) -> str:
    return json.dumps({'header': header(summary, version), 'result': summary}, ensure_ascii=False, indent=2,
                      default=str)


def to_csv(summary: Dict, version: Optional[str] = None) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    for k, v in header(summary, version).items():
        w.writerow(['# ' + k, ', '.join(v) if isinstance(v, list) else _fmt(v)])
    w.writerow([])

    game = summary.get('game') or {}
    rows, cols = game.get('row_strategies') or [], game.get('col_strategies') or []
    if game:
        w.writerow(['section', 'gains (ligne ; colonne)', game.get('row_actor'), 'contre', game.get('col_actor')])
        w.writerow([''] + cols)
        for i, r in enumerate(rows):
            w.writerow([r] + [f"{_fmt(game['payoff_row'][i][j])} ; {_fmt(game['payoff_col'][i][j])}"
                              for j in range(len(cols))])
        w.writerow([])
        w.writerow(['section', 'équilibres de Nash trouvés', f"sélection : {game.get('selection')}"])
        w.writerow(['n', 'acteur', *(rows if rows else [])])
        for k, eq in enumerate(game.get('equilibria') or []):
            w.writerow([k + 1, game.get('row_actor'), *[_fmt(p) for p in eq['row']]])
            w.writerow([k + 1, game.get('col_actor'), *[_fmt(p) for p in eq['col']]])
        w.writerow([])
        w.writerow(['section', 'sensibilité du minimax robuste à alpha (composante à somme nulle)'])
        w.writerow(['alpha', 'valeur'])
        for item in game.get('robust_by_alpha') or []:
            w.writerow([_fmt(item['alpha']), _fmt(item['value'])])
        w.writerow([])

    w.writerow(['section', 'Dempster-Shafer (hypothèse : escalade)'])
    for key in ('escalation_belief', 'escalation_plausibility', 'ds_ignorance', 'ds_confidence'):
        w.writerow([key, _fmt(summary.get(key))])
    w.writerow(['game_value', _fmt(summary.get('game_value'))])
    w.writerow(['robust_interval', ' ; '.join(_fmt(x) for x in (summary.get('robust_interval') or [None, None]))])
    w.writerow(['overall_risk', _fmt(summary.get('overall_risk'))])
    w.writerow([])
    w.writerow(['section', 'signaux Delta (√JSD, absent = comportement non observé)'])
    for actor, d in (summary.get('delta_signals') or {}).items():
        w.writerow([actor, _fmt(d)])
    w.writerow([])
    w.writerow(['section', 'provenance des entrées'])
    w.writerow(['entrée', 'statut', 'source', 'âge (s)'])
    for name, prov in sorted((summary.get('input_provenance') or {}).items()):
        prov = prov if isinstance(prov, dict) else {}
        w.writerow([name, _fmt(prov.get('status')), _fmt(prov.get('source')), _fmt(prov.get('age_s'))])
    return buf.getvalue()


_LATEX_SPECIAL = {'\\': r'\textbackslash{}', '&': r'\&', '%': r'\%', '$': r'\$', '#': r'\#', '_': r'\_',
                  '{': r'\{', '}': r'\}', '~': r'\textasciitilde{}', '^': r'\textasciicircum{}'}


def _tex(text) -> str:
    return ''.join(_LATEX_SPECIAL.get(c, c) for c in str(text))


def to_latex(summary: Dict, version: Optional[str] = None) -> str:
    h = header(summary, version)
    game = summary.get('game') or {}
    rows, cols = game.get('row_strategies') or [], game.get('col_strategies') or []
    eqs = game.get('equilibria') or []
    support = set()
    for eq in eqs:
        support |= {(i, j) for i, p in enumerate(eq['row']) if p > 0 for j, q in enumerate(eq['col']) if q > 0}

    out = [
        '% Geopol Analytics -- module Theorie des jeux (methodologie, section 5.3)',
        f"% Scenario : {h['scenario']} -- calcule le {h['computed_at']} -- exporte le {h['exported_at']}",
        f"% Version du code : {h['code_version'] or 'inconnue'} -- SHA-256 du resume : {h['sha256']}",
        f"% Couverture des sources : {_fmt(h['data_coverage'])} -- absentes : {', '.join(h['missing_sources']) or 'aucune'}",
        '% Requiert \\usepackage{booktabs}',
        '',
    ]
    if game:
        out += [
            '\\begin{table}[ht]', '\\centering', '\\small',
            f"\\caption{{{_tex(summary.get('label') or h['scenario'])} : gains ({_tex(game.get('row_actor'))} ; "
            f"{_tex(game.get('col_actor'))}). En gras : support d'un \\'equilibre de Nash.}}",
            '\\begin{tabular}{l' + 'c' * len(cols) + '}', '\\toprule',
            ' & ' + ' & '.join(_tex(c) for c in cols) + ' \\\\', '\\midrule',
        ]
        for i, r in enumerate(rows):
            cells = []
            for j in range(len(cols)):
                cell = f"{_fmt(game['payoff_row'][i][j])} ; {_fmt(game['payoff_col'][i][j])}"
                cells.append(f'\\textbf{{{cell}}}' if (i, j) in support else cell)
            out.append(_tex(r) + ' & ' + ' & '.join(cells) + ' \\\\')
        out += ['\\bottomrule', '\\end{tabular}', '\\end{table}', '']

        out += ['\\begin{table}[ht]', '\\centering', '\\small',
                f"\\caption{{\\'Equilibres de Nash trouv\\'es (s\\'election : {_tex(game.get('selection'))}).}}",
                '\\begin{tabular}{rl' + 'c' * max(len(rows), len(cols)) + '}', '\\toprule',
                'n & acteur & strat\\\'egies mixtes \\\\', '\\midrule']
        for k, eq in enumerate(eqs):
            out.append(f"{k + 1} & {_tex(game.get('row_actor'))} & " + ' & '.join(_fmt(p) for p in eq['row']) + ' \\\\')
            out.append(f" & {_tex(game.get('col_actor'))} & " + ' & '.join(_fmt(p) for p in eq['col']) + ' \\\\')
        out += ['\\bottomrule', '\\end{tabular}', '\\end{table}', '']

    interval = summary.get('robust_interval') or [None, None]
    out += [
        '\\begin{table}[ht]', '\\centering', '\\small',
        '\\caption{Dempster-Shafer (hypoth\\`ese : escalade) et minimax robuste.}',
        '\\begin{tabular}{lr}', '\\toprule',
        f"Croyance $\\mathrm{{Bel}}$ & {_fmt(summary.get('escalation_belief'))} \\\\",
        f"Plausibilit\\'e $\\mathrm{{Pl}}$ & {_fmt(summary.get('escalation_plausibility'))} \\\\",
        f"Ignorance $\\mathrm{{Pl}}-\\mathrm{{Bel}}$ & {_fmt(summary.get('ds_ignorance'))} \\\\",
        f"Valeur de Nash (acteur en ligne) & {_fmt(summary.get('game_value'))} \\\\",
        f"Intervalle robuste, $(A-B)/2$ & [{_fmt(interval[0])} ; {_fmt(interval[1])}] \\\\",
        f"Risque global & {_tex(_fmt(summary.get('overall_risk')))} \\\\",
        '\\bottomrule', '\\end{tabular}', '\\end{table}',
    ]
    return '\n'.join(out) + '\n'


def render(summary: Dict, fmt: str, version: Optional[str] = None) -> str:
    if fmt not in FORMATS:
        raise ValueError(f'Format inconnu : {fmt} ({", ".join(FORMATS)})')
    return {'json': to_json, 'csv': to_csv, 'latex': to_latex}[fmt](summary, version)
