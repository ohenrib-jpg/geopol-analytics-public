"""
Contexte des Notes de la Rédaction automatiques (`Flask/tasks/editorial_tasks.py`).

Constat du 15/12/2026 : les notes parlaient toutes de pétrole. Sur les huit lectures de l'ancien collecteur, cinq
lisaient un champ que leur écrivain ne publie pas (Fear & Greed : `score` et `label` au lieu de `value` et
`classification` ; Facteur Z : `score` au lieu de `factor_z` ; morts sur 7 jours : `total` au lieu de
`total_deaths_mentioned` ; brief du DS-Agent : `text` ou `brief` au lieu de `brief_en` / `brief_fr`) ou une clé sans
écrivain (`ia:reports:latest_meta`), et `omega:situation:latest` n'est écrite que lorsqu'un visiteur ouvre la page
OMEGA (TTL 10 min). Le crack spread, avec ses chiffres, arrivait à chaque fois : le modèle écrivait sur lui.

Ici :
- chaque domaine lit ses clés par le catalogue commun (`data_catalog.read_many`), avec les champs vérifiés chez leur
  écrivain ; une valeur absente ne produit aucune ligne, une valeur reportée (plus ancienne que sa fraîcheur attendue)
  porte son âge ;
- un domaine sans aucune valeur n'existe pas pour la note ;
- le sujet principal tourne : jamais un domaine choisi dans les trois dernières notes s'il en reste un autre ; parmi les
  candidats, un domaine en alerte (seuil documenté par son module) passe d'abord, puis le moins récemment traité.
"""

import logging
from typing import Callable, Dict, List, Optional, Tuple

from Flask.lib import data_catalog as catalog

logger = logging.getLogger(__name__)

# Clés lues (nom logique -> clé Redis) ; toutes déclarées dans le catalogue (test statique)
KEYS: Dict[str, str] = {
    'omega_level': 'omega:risk_level:last',
    'omega_latest': 'omega:latest',
    'omega_resonance': 'omega:resonance:score',
    'omega_brief': 'omega:ds_agent_report',
    'conflict_index': 'investo:conflict_index',
    'gdacs': 'sec:gdacs:overview',
    'relations': 'relations:summary:latest',
    'fear_greed': 'economic:market_fear_greed:latest',
    'regime': 'economic:market_regime:signals',
    'refining': 'oil:refining:overview',
    'freight': 'logistics:freight_tension:latest',
    'lsi': 'economic:logistics_stress:signals',
    'social_fz': 'social:facteur_z:latest',
    'sector_fz': 'investo:facteur_z',
    'politico': 'pm:daily_summary',
    'game_theory': 'game_theory:all:llm_context',
}

# Clé lue hors du catalogue, et pourquoi. Sa déclaration ferait juger la fraîcheur du nœud `fin_fear_greed` d'OMEGA
# (`omega_graph.mark_stale_nodes`), donc changerait une entrée du Trade-Bot : hors du champ d'une note éditoriale. Elle
# n'est jamais ancienne : la tâche l'écrit avec un TTL de 4 h (`scheduled_tasks.compute_market_fear_greed`), présente
# elle a moins de 4 h.
UNDECLARED = {'economic:market_fear_greed:latest': 'Flask/tasks/scheduled_tasks.py'}

DOMAIN_LABELS = {
    'omega': 'OMEGA cross-domain risk engine',
    'conflicts': 'Armed conflicts and protest waves',
    'disasters': 'Natural disasters',
    'diplomacy': 'Bilateral relations and restrictive measures',
    'markets': 'Financial markets',
    'energy': 'Oil and refining',
    'logistics': 'Maritime freight and logistics',
    'social': 'Press versus social-media opinion',
    'politics': 'Political personalities in the news',
    'strategy': 'Strategic game-theory scenarios',
}
DOMAINS = tuple(DOMAIN_LABELS)

NO_REPEAT = 3                    # un domaine choisi dans les 3 dernières notes n'est pas repris s'il reste un candidat
MAX_SECONDARY = 4                # domaines de contexte donnés en plus du sujet principal


def _num(v) -> Optional[float]:
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f else None


def _age(env) -> str:
    """Suffixe d'âge pour une valeur reportée ; rien pour une valeur à jour."""
    if env.status != catalog.CARRIED or env.age_s is None:
        return ''
    hours = env.age_s / 3600
    return f' [carried value, {hours:.0f} h old]' if hours < 48 else f' [carried value, {hours / 24:.0f} days old]'


def _value(envs, name):
    env = envs.get(name)
    if env is None or env.status == catalog.ABSENT:
        return None, None
    return env.value, env


# ── Domaines : chacun rend (lignes de faits, alerte) ────────────────────────────────────────────────────────────────

def _omega(envs) -> Tuple[List[str], bool]:
    facts, salient = [], False
    level, env = _value(envs, 'omega_level')
    if isinstance(level, str) and level.strip().strip('"'):
        level = level.strip().strip('"')
        facts.append(f'OMEGA risk level: {level}{_age(env)}')
        salient = level in ('HIGH', 'CRITICAL')
    latest, env = _value(envs, 'omega_latest')
    if isinstance(latest, dict):
        if latest.get('direction'):
            facts.append(f"OMEGA overall direction: {latest['direction']}{_age(env)}")
        rank = {'critical': 0, 'high': 1}
        moves = [c for c in latest.get('changes') or []
                 if isinstance(c, dict) and c.get('severity') in rank and c.get('label')]
        moves.sort(key=lambda c: (rank[c['severity']], -abs(_num(c.get('pct_change')) or 0)))
        for c in moves[:5]:
            pct = _num(c.get('pct_change')) if c.get('type') == 'numeric' else None
            delta = f'{pct:+.1f} %' if pct is not None else (
                f"{_num(c.get('abs_change')):+.0f}" if _num(c.get('abs_change')) is not None else 'changed')
            facts.append(f"OMEGA {c['severity']} move: {c['label']} ({delta}){_age(env)}")
    resonance, env = _value(envs, 'omega_resonance')
    amp = _num(resonance.get('amplitude')) if isinstance(resonance, dict) else None
    if amp is not None:
        facts.append(f'OMEGA resonance amplitude (convergence of signals, 0-1): {amp:.2f}{_age(env)}')
    brief, env = _value(envs, 'omega_brief')
    if isinstance(brief, dict):
        text = (brief.get('brief_en') or brief.get('brief_fr') or '').strip()
        if text:
            facts.append(f'Data-science agent brief: {text[:600]}{_age(env)}')
    return facts, salient


def _conflicts(envs) -> Tuple[List[str], bool]:
    index, env = _value(envs, 'conflict_index')
    countries = index.get('countries') if isinstance(index, dict) else None
    if not isinstance(countries, dict):
        return [], False
    from Flask.modules.investo_meter.conflict_index import ACLED_NAMES, UNREST_SIGNIFICANT_Z
    name = lambda code: ACLED_NAMES.get(code, code)                       # noqa: E731
    facts = []
    scored = [(code, c) for code, c in countries.items() if isinstance(c, dict) and _num(c.get('score')) is not None]
    scored.sort(key=lambda x: -_num(x[1]['score']))
    for code, c in scored[:4]:
        deaths = _num(c.get('fatalities_12m'))
        extra = f', {deaths:.0f} deaths from political violence over 12 months' if deaths is not None else ''
        facts.append(f"{name(code)}: conflict index {_num(c['score']):.0f}/100{extra}{_age(env)}")
    waves = [(code, _num(c.get('unrest_z'))) for code, c in countries.items() if isinstance(c, dict)]
    waves = sorted([(code, z) for code, z in waves if z is not None and z >= UNREST_SIGNIFICANT_Z], key=lambda x: -x[1])
    for code, z in waves[:3]:
        facts.append(f'{name(code)}: protest and riot wave, {z:.1f} robust standard deviations above its own '
                     f'24-month norm (ACLED, month {index.get("reference_month") or "n/a"}){_age(env)}')
    if facts:
        facts.append('Scope: the countries tracked by the Investo-Meter, not the whole world.')
    return facts, bool(waves)


def _disasters(envs) -> Tuple[List[str], bool]:
    gdacs, env = _value(envs, 'gdacs')
    if not isinstance(gdacs, dict) or not gdacs.get('success'):
        return [], False
    facts = []
    red = [e for e in gdacs.get('red_alerts') or [] if isinstance(e, dict)]
    orange = [e for e in gdacs.get('orange_alerts') or [] if isinstance(e, dict)]
    for level, events in (('Red', red), ('Orange', orange)):
        for e in events[:3]:
            where = f" — {e['country']}" if e.get('country') else ''
            facts.append(f"GDACS {level} alert: {e.get('event_type_label') or e.get('event_type') or 'event'}{where}: "
                         f"{(e.get('title') or '').strip()[:160]}{_age(env)}")
    total = gdacs.get('total_events')
    if isinstance(total, int) and not facts:
        facts.append(f'GDACS: {total} natural-hazard events tracked worldwide, none at orange or red alert level'
                     f'{_age(env)}')
    return facts, bool(red)


def _diplomacy(envs) -> Tuple[List[str], bool]:
    rel, env = _value(envs, 'relations')
    if not isinstance(rel, dict):
        return [], False
    facts = []
    for p in (rel.get('hot_pairs') or [])[:4]:
        if isinstance(p, dict) and p.get('title'):
            facts.append(f"Possible bilateral shift ({p.get('date') or 'date n/a'}), detected in indexed press "
                         f"(GDELT), to be confirmed, not a signed act: {p['title']}{_age(env)}")
    countries = rel.get('countries') if isinstance(rel.get('countries'), dict) else {}
    targeted = sorted(((iso, c.get('against_7d')) for iso, c in countries.items()
                       if isinstance(c, dict) and isinstance(c.get('against_7d'), int) and c['against_7d'] > 0),
                      key=lambda x: -x[1])
    for iso, n in targeted[:3]:
        facts.append(f'{iso} (ISO 3166 code): target of {n} restrictive measure(s) — trade, sanctions or travel — '
                     f'over the last 7 days{_age(env)}')
    return facts, False


def _markets(envs) -> Tuple[List[str], bool]:
    facts = []
    fg, env = _value(envs, 'fear_greed')
    value = _num(fg.get('value')) if isinstance(fg, dict) else None
    if value is not None:
        facts.append(f"Market Fear & Greed composite: {value:.0f}/100 ({fg.get('classification') or 'n/a'})"
                     f"{_age(env)}")
    regime, env = _value(envs, 'regime')
    if isinstance(regime, dict) and regime.get('regime_label'):
        conf = _num(regime.get('confidence'))
        facts.append(f"Market regime: {regime['regime_label']}"
                     + (f' (confidence {conf:.2f})' if conf is not None else '') + _age(env))
    return facts, False


def _energy(envs) -> Tuple[List[str], bool]:
    ref, env = _value(envs, 'refining')
    if not isinstance(ref, dict):
        return [], False
    facts = []
    crack = _num(ref.get('crack_wti'))
    if crack is not None:
        facts.append(f"WTI 3-2-1 crack spread: {crack:.1f} $/bbl ({ref.get('level_wti') or 'n/a'}){_age(env)}")
    wti = _num(((ref.get('components') or {}).get('wti_price') or {}).get('value'))
    if wti is not None:
        facts.append(f"WTI crude price: {wti:.1f} $/bbl (as of {ref.get('date') or 'n/a'}){_age(env)}")
    return facts, False


def _logistics(envs) -> Tuple[List[str], bool]:
    facts, salient = [], False
    ft, env = _value(envs, 'freight')
    z = _num(ft.get('z')) if isinstance(ft, dict) else None
    if z is not None:
        facts.append(f"Container-freight tension index: {z:+.1f} standard deviations from its own history "
                     f"({ft.get('level') or 'n/a'}){_age(env)}")
        salient = ft.get('level') == 'crise'
        zones = [zn for zn, d in (ft.get('zones') or {}).items() if isinstance(d, dict) and d.get('disruption_hint')]
        if zones:
            facts.append(f"Maritime zones with persistent disruption signs: {', '.join(sorted(zones)[:5])}{_age(env)}")
    lsi, env = _value(envs, 'lsi')
    score = _num(lsi.get('score')) if isinstance(lsi, dict) else None
    if score is not None:
        facts.append(f'Logistics Stress Index: {score:.0f}/100{_age(env)}')
    return facts, salient


def _social(envs) -> Tuple[List[str], bool]:
    facts = []
    fz, env = _value(envs, 'social_fz')
    value = _num(fz.get('factor_z')) if isinstance(fz, dict) else None
    if value is not None:
        interp = (fz.get('interpretation') or '').strip()
        facts.append(f"Press versus social-media sentiment gap (Factor Z): {value:.2f}, tension "
                     f"{fz.get('tension_level') or 'n/a'}" + (f' — {interp[:200]}' if interp else '') + _age(env))
    raw, env = _value(envs, 'sector_fz')
    if raw is not None:
        from Flask.lib import facteur_z
        sectors = facteur_z.sectors(raw)
        # seules les divergences que l'Investo-Meter signale lui-même (`diverge`)
        diverging = [(sid, s) for sid, s in sectors.items() if s['diverge']]
        for sid, s in sorted(diverging, key=lambda x: -abs(x[1]['z']))[:3]:
            side = 'less' if s['z'] < 0 else 'more'
            facts.append(f'Sector "{sid}": social media {side} positive than the press (gap {s["z"]:+.1f}, '
                         f'flagged as divergent){_age(env)}')
    return facts, False


def _politics(envs) -> Tuple[List[str], bool]:
    pm, env = _value(envs, 'politico')
    countries = pm.get('countries') if isinstance(pm, dict) else None
    if not isinstance(countries, dict):
        return [], False
    facts = []
    rows = []
    for code, c in countries.items():
        tops = [p for p in (c or {}).get('top_personalities') or [] if isinstance(p, dict)]
        tops = [p for p in tops if isinstance(p.get('total_mentions'), int) and p['total_mentions'] > 0]
        if tops:
            top = max(tops, key=lambda p: p['total_mentions'])
            rows.append((top['total_mentions'], c.get('label') or code, top))
    for mentions, label, p in sorted(rows, key=lambda r: -r[0])[:4]:
        tone = p.get('dominant_sentiment')
        tone = f', dominant tone {tone}' if tone and tone != 'N/A' else ''
        role = f" ({p['role']})" if p.get('role') else ''
        facts.append(f"{label}: most-cited personality {p.get('name')}{role}, {mentions} mentions{tone}{_age(env)}")
    return facts, False


def _strategy(envs) -> Tuple[List[str], bool]:
    ctx, env = _value(envs, 'game_theory')
    if not isinstance(ctx, str) or not ctx.strip():
        return [], False
    return [f'Game-theory scenarios: {ctx.strip()[:900]}{_age(env)}'], False


BUILDERS: Dict[str, Callable] = {
    'omega': _omega, 'conflicts': _conflicts, 'disasters': _disasters, 'diplomacy': _diplomacy,
    'markets': _markets, 'energy': _energy, 'logistics': _logistics, 'social': _social,
    'politics': _politics, 'strategy': _strategy,
}


def collect(envs: dict) -> Dict[str, dict]:
    """{domaine: {'facts': [...], 'salient': bool}} pour les seuls domaines qui ont au moins un fait."""
    out = {}
    for domain in DOMAINS:
        try:
            facts, salient = BUILDERS[domain](envs)
        except Exception as e:                       # une charge utile inattendue n'emporte pas les autres domaines,
            logger.warning('[EDITORIAL] Domaine %s illisible : %s', domain, e, exc_info=True)       # mais se dit
            facts, salient = [], False
        if facts:
            out[domain] = {'facts': facts, 'salient': salient}
    return out


def read(rc, now: float = None) -> Dict[str, dict]:
    """Lecture groupée par le catalogue, puis faits par domaine.

    Redis injoignable lève RuntimeError : la lecture groupée du catalogue rendrait alors toutes les clés « absentes »,
    et un résultat vide ne se distinguerait pas d'un système sans données (constaté le 15/12/2026 : `redis_conn()` rend
    None sous un interpréteur sans le module redis, et la commande de contrôle n'affichait rien)."""
    if rc is None:
        raise RuntimeError('Redis injoignable : redis_conn() a rendu None (interpréteur sans le module redis, ou '
                           'serveur Redis arrêté)')
    try:
        rc.ping()
    except Exception as e:
        raise RuntimeError(f'Redis injoignable : {e}') from e
    return collect(catalog.read_many(rc, KEYS, now))


def choose_focus(domains: Dict[str, dict], recent: List[str]) -> Optional[str]:
    """Sujet principal : hors des NO_REPEAT derniers sujets s'il reste un candidat ; alerte d'abord ; puis le domaine le
    moins récemment traité (jamais traité avant tout), dans l'ordre de DOMAINS à égalité."""
    available = [d for d in DOMAINS if d in domains]
    if not available:
        return None
    candidates = [d for d in available if d not in recent[:NO_REPEAT]] or available

    def last_use(d):
        return recent.index(d) if d in recent else len(recent) + 1          # plus grand = plus ancien

    return sorted(candidates, key=lambda d: (not domains[d]['salient'], -last_use(d), DOMAINS.index(d)))[0]


def secondary(domains: Dict[str, dict], focus: str, recent: List[str]) -> List[str]:
    """Domaines de contexte : d'abord ceux qui n'ont pas été le sujet des NO_REPEAT dernières notes, dans l'ordre de
    DOMAINS à partir du sujet principal (le contexte tourne avec lui au lieu de rendre toujours les mêmes domaines)."""
    start = DOMAINS.index(focus)
    ring = DOMAINS[start + 1:] + DOMAINS[:start]
    others = [d for d in ring if d in domains]
    return sorted(others, key=lambda d: d in recent[:NO_REPEAT])[:MAX_SECONDARY]      # tri stable


def build_prompt(domains: Dict[str, dict], focus: str, recent_titles: List[str], recent: List[str] = ()) -> str:
    """Prompt utilisateur : le sujet principal, quelques domaines de contexte, les dernières notes à ne pas répéter."""
    lines = [f'MAIN SUBJECT OF THIS NOTE: {DOMAIN_LABELS[focus]}', '']
    lines += [f'- {f}' for f in domains[focus]['facts']]
    others = secondary(domains, focus, list(recent))
    if others:
        lines += ['', 'SECONDARY CONTEXT (use at most one link to the main subject, only if the data supports it):']
        for d in others:
            lines.append(f'[{DOMAIN_LABELS[d]}]')
            lines += [f'- {f}' for f in domains[d]['facts'][:3]]
    if recent_titles:
        lines += ['', 'RECENT EDITOR\'S NOTES (do not repeat their subject or angle):']
        lines += [f'- {t}' for t in recent_titles]
    lines += ['', f"Write your Editor's Note centred on: {DOMAIN_LABELS[focus]}. 4-5 sentences, sharp editorial style, "
                  'in English.']
    return '\n'.join(lines)
