"""
Les cas du banc, préparés pendant que le site tourne encore :

- arbitrages enregistrés : chaque décision v2 pour laquelle le moteur a consulté
  un LLM (tradebot_recommendations.v2_evidence.arbitration) ;
- conflits reconstitués : le moteur v2 rejoué sur les scans archivés
  (tradebot_v2_observations), avec ses propres fonctions ; chaque situation où les
  couches se contredisaient (décision « needs_llm ») devient un cas, une par actif
  et par jour ;
- dans les deux cas, le prompt est celui que la production envoie au modèle local
  (arbiter_v2.build_prompt, version compacte, sans dossier) ; le résultat de marché
  est celui que le système a mesuré à l'horizon de l'actif (outcome_pct_change), à
  défaut le prix observé à cet horizon ;
- chat OMEGA : dix questions, avec le contexte que la recherche sémantique du
  site fournit au moment de la préparation (identique pour tous les modèles).

Base lue en session « read only » : le banc n'écrit jamais dans PostgreSQL.
"""

import hashlib
import json
import os
import re
import urllib.request
from collections import OrderedDict, defaultdict
from datetime import datetime, timedelta, timezone

ARBITRATION_SQL = """
    SELECT id, asset_id, created_at, action, confidence, model_used, decision_path,
           conviction, v2_evidence, book, engine_version, price_at_recommendation,
           outcome, outcome_pct_change
    FROM tradebot_recommendations
    WHERE v2_evidence IS NOT NULL
      AND jsonb_typeof(v2_evidence->'arbitration') = 'object'
      AND COALESCE(v2_evidence->'arbitration'->>'cached', 'false') <> 'true'   -- arbitrage repris du cache v2 : doublon
    ORDER BY created_at, id
"""

OBSERVATIONS_SQL = """
    SELECT observed_at, readings, assets
    FROM tradebot_v2_observations
    ORDER BY observed_at, id
"""

# Système du chat OMEGA, niveau « llm », en français. Le chat a été retiré du site le 10 octobre 2026 : sa construction de
# system_prompt (Flask/modules/core/omega_chat_routes.py) se lit sous l'étiquette git « avant-retrait-chat-omega ».
CHAT_SYSTEM_PROMPT = (
    "Tu es OMEGA, l'analyste intelligence de GEOPOL Analytics. "
    "Reponds en francais, de maniere concise (max 3 paragraphes). "
    "Base-toi PRIORITAIREMENT sur les articles et donnees fournis dans le contexte. "
    "Cite les sources et dates des articles. Si le contexte ne contient pas assez "
    "d'informations pour repondre, dis-le clairement. Reste factuel et analytique."
)

CHAT_QUESTIONS = [
    "Quels sont les principaux facteurs de tension sur le marché du pétrole en ce moment ?",
    "Comment la politique monétaire de la Fed pèse-t-elle actuellement sur l'euro et le yen ?",
    "Quel est l'impact des tensions autour de Taïwan sur les semi-conducteurs ?",
    "Pourquoi l'or a-t-il tendance à monter quand les taux réels baissent ?",
    "Résume la situation au Moyen-Orient et ses conséquences sur les marchés de l'énergie.",
    "Quels risques pèsent aujourd'hui sur les routes maritimes (mer Rouge, Ormuz, Panama) ?",
    "Quelles sanctions récentes visent la Russie, et quels marchés sont concernés ?",
    "Le franc CFA est-il exposé aux décisions de la BCE ? Explique le mécanisme.",
    "Où en est le marché des terres rares et quelle est la position de la Chine ?",
    "Quel était le cours exact du Brent à la clôture d'hier ?",
]

DEFAULT_MAX_CASES = 120


def _iso(dt):
    if dt is None:
        return None
    if isinstance(dt, str):
        return dt
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def _as_dict(value):
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return {}
    return {}


def _float(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f else None


def evaluation_from_row(row):
    """Évaluation v2 telle que l'arbitre l'a reçue (contributions, couches, conviction)."""
    ev = _as_dict(row.get('v2_evidence'))
    conv = {'conviction': _float(row.get('conviction')) or 0.0,
            'intensity': _float(ev.get('intensity')) or 0.0,
            'layers': ev.get('layers') or {}}
    return {'conviction': conv, 'contributions': ev.get('contributions') or []}


def make_case(asset_id, label, layer, horizon_days, created_at, evaluation, price0, source,
              recorded=None, reference=None, outcome_pct=None, rec_ids=()):
    from Flask.modules.tradebot import arbiter_v2

    # Appel local de la production : version compacte, sans dossier ; les précédents
    # FAISS2 n'ont été archivés que par leur titre : aucun modèle ne les reçoit.
    prompt = arbiter_v2.build_prompt(asset_id, label, evaluation, None, [], compact=True)
    return {
        'case_id': hashlib.sha1((arbiter_v2.SYSTEM_PROMPT + prompt).encode('utf-8')).hexdigest()[:12],
        'source': source, 'rec_ids': list(rec_ids),
        'asset_id': asset_id, 'label': label, 'layer': layer,
        'horizon_days': horizon_days, 'created_at': _iso(created_at),
        'recorded': recorded, 'reference': reference,
        'price0': _float(price0),
        'outcome_pct': _float(outcome_pct),
        'outcome_source': 'systeme' if _float(outcome_pct) is not None else None,
        'conv': evaluation['conviction'],
        'system_prompt': arbiter_v2.SYSTEM_PROMPT,
        'user_prompt': prompt,
    }


def build_case(row, label, layer, horizon_days):
    """Cas tiré d'une décision v2 arbitrée (tradebot_recommendations)."""
    arb = _as_dict(row.get('v2_evidence')).get('arbitration') or {}
    rec = arb.get('recommendation') or None
    reference = None
    if arb.get('provider') == 'remote' and rec:
        reference = {'action': rec.get('action'), 'confidence': rec.get('confidence'),
                     'dominant_layer': rec.get('dominant_layer'), 'model': row.get('model_used')}
    recorded = {'action': row.get('action'), 'path': row.get('decision_path'),
                'model_used': row.get('model_used'), 'provider': arb.get('provider'),
                'rejections': arb.get('rejections') or []}
    return make_case(row['asset_id'], label, layer, horizon_days, row.get('created_at'),
                     evaluation_from_row(row), row.get('price_at_recommendation'), 'decision',
                     recorded=recorded, reference=reference,
                     outcome_pct=row.get('outcome_pct_change'), rec_ids=[row['id']])


# ── Situations reconstituées depuis tradebot_v2_observations ────────────────
# Le rejeu du moteur vit avec le moteur (Flask/modules/tradebot/replay_v2.py) : le bulletin d'OMEGA s'en sert aussi.
# Import tardif, comme ailleurs dans le banc.

def ta_from_observation(a):
    from Flask.modules.tradebot.replay_v2 import ta_from_observation as impl
    return impl(a)


def replay_observations(rows, tracked, with_omega=True):
    """Rejoue le moteur v2 scan par scan (replay_v2.replay_observations) :
    (observed_at, asset_id, lecture brute, évaluation, décision)."""
    from Flask.modules.tradebot.replay_v2 import replay_observations as impl
    return impl(rows, tracked, with_omega=with_omega)


def observed_conflicts(rows, tracked, horizons, labels):
    """Situations où le moteur aurait demandé un arbitrage (couches en conflit), une
    par actif et par jour : les scans voisins décrivent la même situation."""
    seen, out, total = set(), [], 0
    for observed_at, asset_id, a, evaluation, decision in replay_observations(rows, tracked):
        if decision['path'] != 'needs_llm':
            continue
        total += 1
        day = _iso(observed_at)[:10]
        if (asset_id, day) in seen or not a.get('price'):
            continue
        seen.add((asset_id, day))
        cfg = tracked.get(asset_id, {})
        layer = cfg.get('layer', 'medium')
        out.append(make_case(asset_id, labels(asset_id), layer, horizons.get(layer, 7), observed_at,
                             evaluation, a.get('price'), 'observation'))
    return out, total


def dedupe(cases):
    """Un même prompt n'est joué qu'une fois (scans successifs d'une même situation)."""
    unique = OrderedDict()
    for c in cases:
        first = unique.get(c['case_id'])
        if first is None:
            unique[c['case_id']] = c
        else:
            first['rec_ids'].extend(c['rec_ids'])
    return list(unique.values())


def select_cases(cases, max_n):
    """Au plus max_n cas : d'abord tous ceux que le modèle distant a tranchés (seul point
    de comparaison), puis les autres répartis entre actifs, résultat de marché connu
    en premier."""
    ordered = sorted(cases, key=lambda c: c['created_at'] or '')
    if len(ordered) <= max_n:
        return ordered
    selected = [c for c in ordered if c['reference']][:max_n]
    rest = sorted((c for c in ordered if not c['reference']),
                  key=lambda c: (c['outcome_pct'] is None, c['created_at'] or ''))
    by_asset = defaultdict(list)
    for c in rest:
        by_asset[c['asset_id']].append(c)
    while len(selected) < max_n and any(by_asset.values()):
        for asset in sorted(by_asset):
            if by_asset[asset] and len(selected) < max_n:
                selected.append(by_asset[asset].pop(0))
    return sorted(selected, key=lambda c: c['created_at'] or '')


def _parse_dt(value):
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    try:
        dt = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def price_series(rows):
    """{clé d'actif: [(instant, prix)]} triés, depuis les observations."""
    series = defaultdict(list)
    for row in rows:
        at = _parse_dt(row.get('observed_at'))
        for key, a in _as_dict(row.get('assets')).items():
            price = _float((a or {}).get('price'))
            if at and price:
                series[key].append((at, price))
    for v in series.values():
        v.sort(key=lambda x: x[0])
    return series


def fill_from_observations(cases, series, now=None):
    """Résultat à l'horizon quand le système ne l'a pas mesuré : premier prix observé
    dans le jour qui suit l'horizon (même calcul : écart en % au prix de départ)."""
    now = now or datetime.now(timezone.utc)
    filled = 0
    for c in cases:
        created = _parse_dt(c['created_at'])
        if c['outcome_pct'] is not None or not c['price0'] or created is None:
            continue
        target = created + timedelta(days=c['horizon_days'])
        if target > now:
            continue
        price = None
        for key in c.get('asset_keys') or [c['asset_id']]:
            price = next((p for at, p in series.get(key, ())
                          if target <= at < target + timedelta(days=1)), None)
            if price:
                break
        if price:
            c['outcome_pct'] = round((price - c['price0']) / c['price0'] * 100, 4)
            c['outcome_source'] = 'observations'
            filled += 1
    return filled


def _tracked():
    try:
        from Flask.modules.tradebot.config import get_tracked_assets
        return get_tracked_assets()
    except Exception:
        from Flask.modules.tradebot.config import TRACKED_ASSETS
        return dict(TRACKED_ASSETS)


def _horizons():
    try:
        from Flask.tasks.tradebot_tasks import _OUTCOME_HORIZONS
        return dict(_OUTCOME_HORIZONS)
    except Exception:
        from Flask.modules.tradebot.risk_manager import HORIZON_DAYS
        return dict(HORIZON_DAYS)


def assemble(decision_rows, observation_rows, tracked, horizons, max_cases, now=None):
    """Décisions arbitrées + conflits reconstitués -> cas retenus et statistiques."""
    from Flask.modules.tradebot.config import TRACKED_ASSETS, resolve_asset_id

    def cfg_of(asset_id):
        return tracked.get(asset_id) or TRACKED_ASSETS.get(resolve_asset_id(asset_id)) or {}

    full = {k: cfg_of(k) for k in set(tracked) | {k for r in observation_rows
                                                   for k in _as_dict(r.get('assets'))}}
    cases = []
    for row in decision_rows:
        asset_id = resolve_asset_id(row['asset_id'])
        cfg = cfg_of(asset_id)
        layer = cfg.get('layer', 'medium')
        case = build_case(dict(row, asset_id=asset_id), cfg.get('label', asset_id), layer,
                          horizons.get(layer, 7))
        # Les observations peuvent être clées par le ticker d'origine
        case['asset_keys'] = list(OrderedDict.fromkeys([asset_id, row['asset_id']]))
        cases.append(case)
    observed, conflicts = observed_conflicts(observation_rows, full, horizons,
                                             lambda k: full.get(k, {}).get('label', k))
    unique = dedupe(cases + observed)
    chosen = select_cases(unique, max_cases)
    filled = fill_from_observations(chosen, price_series(observation_rows), now=now)
    times = [_iso(r['observed_at']) for r in observation_rows]
    stats = {'decisions': len(decision_rows), 'observations': len(observation_rows),
             'observations_du': times[0][:10] if times else None,
             'observations_au': times[-1][:10] if times else None,
             'conflits_reconstitues': conflicts, 'situations_reconstituees': len(observed),
             'uniques': len(unique), 'retenus': len(chosen),
             'retenus_decisions': sum(1 for c in chosen if c['source'] == 'decision'),
             'avec_reference': sum(1 for c in chosen if c['reference']),
             'avec_resultat': sum(1 for c in chosen if c['outcome_pct'] is not None),
             'resultat_par_observations': filled}
    return chosen, stats


def refresh_outcomes(doc, decision_rows, observation_rows, now=None):
    """Ajoute aux cas les mouvements arrivés à l'horizon depuis la préparation :
    d'abord celui que le système a mesuré pour la décision (outcome_pct_change),
    sinon le prix observé à l'horizon. Rend le nombre de cas complétés."""
    measured = {r['id']: _float(r.get('outcome_pct_change')) for r in decision_rows}
    added = 0
    for c in doc['cases']:
        if c.get('outcome_pct') is not None:
            continue
        pct = next((measured[i] for i in c.get('rec_ids') or [] if measured.get(i) is not None), None)
        if pct is not None:
            c['outcome_pct'], c['outcome_source'] = pct, 'systeme'
            added += 1
    added += fill_from_observations(doc['cases'], price_series(observation_rows), now=now)
    return added


def read_tables(database_url):
    """Décisions arbitrées et scans archivés, en session « read only »."""
    import psycopg2
    import psycopg2.extras

    conn = psycopg2.connect(database_url)
    conn.set_session(readonly=True)
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(ARBITRATION_SQL)
            decision_rows = cur.fetchall()
            cur.execute(OBSERVATIONS_SQL)
            observation_rows = cur.fetchall()
    finally:
        conn.close()
    return decision_rows, observation_rows


def load_cases(database_url, max_cases=DEFAULT_MAX_CASES, log=print):
    decision_rows, observation_rows = read_tables(database_url)
    chosen, stats = assemble(decision_rows, observation_rows, _tracked(), _horizons(), max_cases)
    log('  %(decisions)d décisions arbitrées enregistrées ; %(observations)d scans archivés '
        '(%(observations_du)s → %(observations_au)s), %(conflits_reconstitues)d conflits rejoués, '
        'soit %(situations_reconstituees)d situations actif-jour' % stats)
    log('  %(retenus)d cas retenus : %(retenus_decisions)d décisions, %(avec_reference)d tranchées '
        'par le modèle distant, %(avec_resultat)d avec résultat de marché' % stats)
    return chosen, stats


# ── Chat OMEGA ──────────────────────────────────────────────────────────────

def _strip_html(text):
    return re.sub(r'<[^>]+>', '', text or '')


def rag_documents(question, base_url, timeout=30):
    """Documents de la recherche sémantique du site (API interne, comme l'arbitre)."""
    from Flask.utils.internal_token import auth_headers
    payload = json.dumps({'query': question, 'max_results': 8, 'mode': 'faiss'}).encode('utf-8')
    req = urllib.request.Request(base_url + '/api/rag/search', data=payload, method='POST',
                                 headers={'Content-Type': 'application/json',
                                          'User-Agent': 'GEOPOL-LLM-Bench/1.0', **auth_headers()})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read().decode('utf-8', errors='replace'))
    return data.get('documents') or []


def chat_context(docs):
    """Contexte au format du chat OMEGA : « [domaine — date] contenu »."""
    parts = []
    for doc in docs[:8]:
        content = _strip_html(doc.get('content', doc.get('text', '')))[:800]
        domain = doc.get('domain') or doc.get('source', '')
        date = doc.get('date') or doc.get('published', '')
        if content:
            prefix = '[%s — %s]' % (domain, str(date)[:10]) if date else '[%s]' % domain
            parts.append('%s %s' % (prefix, content))
    return parts


def build_chat_cases(base_url=None, log=print, search=None):
    from Flask.modules.tradebot.arbiter_v2 import FAISS2_BASE_URL
    base_url = base_url or os.environ.get('GEOPOL_INTERNAL_BASE_URL') or FAISS2_BASE_URL
    search = search or (lambda q: rag_documents(q, base_url))
    out, missing = [], 0
    for i, question in enumerate(CHAT_QUESTIONS, 1):
        try:
            parts = chat_context(search(question))
        except Exception as e:
            parts = []
            missing += 1
            log('  Contexte indisponible pour la question %d (%s)' % (i, e))
        out.append({'id': 'q%02d' % i, 'question': question, 'context_docs': len(parts),
                    'system_prompt': CHAT_SYSTEM_PROMPT,
                    'user_prompt': '\n\n'.join(parts + [question])})
    if missing:
        log('  Attention : %d question(s) sans contexte. La recherche sémantique du site doit '
            'tourner pendant « preparer ».' % missing)
    return out
