"""
Trade-Bot — arbitrage LLM du moteur v2 (arbitrage du 2026-10-01, choix 1, 2, 7, 9).

Le LLM n'est consulte que lorsque les couches du moteur v2 se contredisent
franchement (strate B). Il recoit :
  - le tableau des contributions signees, couche par couche ;
  - les contre-arguments les plus forts dans chaque sens ;
  - des precedents FAISS2 (recherche non bloquante, delai borne) ;
  - un extrait du dossier (cadre de decision, Quant-Lab).
Il ne connait PAS les positions ouvertes (methodologie §5.7 : pas de biais
d'ancrage ; c'est l'algorithme qui gere les sorties).

Ordre d'appel : LLM distant d'abord ; petit modele local en dernier recours.
Toute reponse est validee (format, valeurs, coherence avec les couches) ;
une reponse invalide est rejetee et la decision reste prudente (WATCH).

Correctif du 2026-10-10 (audit de la premiere semaine) : le LLM ouvrait des
positions contre la conviction nette (ETH achete a -0,154, referme dans la
minute par le retournement du signal) ou tres en dessous du seuil d'action
(CORN +0,085, BTC +0,048). L'entree suivait le LLM, la sortie la conviction.
Desormais le seul pari admis est celui du sens de la conviction, au-dela du
seuil d'action (allowed_bet) : le LLM juge si la couche opposee l'emporte a
l'horizon de l'actif ; il ne retourne pas le moteur.
"""

import json
import logging
import os
import re
import urllib.request
from typing import Dict, List, Optional, Tuple

from . import engine_v2

logger = logging.getLogger(__name__)

ACTIONS = ('BUY', 'SELL', 'HOLD', 'WATCH')
LAYERS = ('tactical', 'strategic', 'structural', 'omega', 'none')
# Un pari arbitre doit s'appuyer sur au moins une couche de ce cote, a ce niveau
MIN_SUPPORTING_LAYER = 0.20
FAISS2_TIMEOUT_S = 2.0
FAISS2_BASE_URL = os.environ.get('GEOPOL_INTERNAL_BASE_URL', 'http://127.0.0.1:5000')

SYSTEM_PROMPT = """Tu es l'arbitre du moteur de decision du Trade-Bot GEOPOL.
Le moteur algorithmique a mesure, pour un actif, des contributions signees
(+ pousse a l'achat, - a la vente) reparties en trois couches :
tactique (1-5 jours, 30 %), strategique (1-4 semaines, 40 %), structurelle (1-6 mois, 30 %).
Ces tables pesent 75 % de la conviction ; l'appreciation directionnelle d'OMEGA, le moteur
d'intelligence du systeme, en pese 25 % (quand elle est disponible).
Ces lectures se contredisent : c'est la seule raison pour laquelle tu es consulte.

Ton role : dire laquelle des lectures doit l'emporter A L'HORIZON DE L'ACTIF, et pourquoi.
- Appuie-toi uniquement sur les donnees fournies ; n'invente rien.
- Le seul pari admis est celui indique dans le dossier : le sens de la conviction nette.
  Tu le confirmes si la couche opposee ne l'emporte pas a l'horizon de l'actif ;
  sinon tu reponds WATCH. Un pari de sens contraire sera rejete.
- Si aucune lecture ne domine clairement, reponds WATCH : le silence est une reponse valide.
- Formule le meilleur contre-argument a ta propre conclusion.
- Reponds en francais, puis termine par le bloc JSON demande."""

RESPONSE_FORMAT = """Termine par ce bloc JSON exact :
```json
{
  "action": "BUY|SELL|HOLD|WATCH",
  "confidence": 0.0-1.0,
  "dominant_layer": "tactical|strategic|structural|omega|none",
  "rationale": "1 a 2 phrases",
  "counter_argument": "le meilleur argument contraire, 1 phrase"
}
```"""


def search_precedents(query: str, timeout: float = FAISS2_TIMEOUT_S) -> List[Dict]:
    """Precedents FAISS2 via l'API interne. Jamais bloquant : [] en cas d'echec."""
    try:
        from Flask.utils.internal_token import auth_headers
        payload = json.dumps({'query': query, 'max_results': 5, 'mode': 'faiss',
                              'domains': ['economic', 'conflict', 'rss']}).encode('utf-8')
        req = urllib.request.Request(
            f'{FAISS2_BASE_URL}/api/rag/search', data=payload, method='POST',
            headers={'Content-Type': 'application/json', 'User-Agent': 'GEOPOL-TradeBot/2.0',
                     **auth_headers()})
        if not FAISS2_BASE_URL.startswith(('http://', 'https://')):
            raise ValueError('GEOPOL_INTERNAL_BASE_URL doit etre une URL http(s)')
        # Bandit B310 : schema http(s) verifie ci-dessus
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # nosec B310
            data = json.loads(resp.read().decode('utf-8', errors='replace'))
        docs = data.get('documents') or []
        return [{'title': (d.get('title') or '')[:160],
                 'date': d.get('date'),
                 'source': d.get('source'),
                 'excerpt': (d.get('content') or '')[:300],
                 'score': d.get('relevance_score')} for d in docs[:5]]
    except Exception as e:
        logger.debug("[TRADEBOT-V2] FAISS2 indisponible (%s)", e)
        return []


def counter_arguments(contributions: List[dict]) -> Dict[str, Optional[dict]]:
    """Contribution la plus forte dans chaque sens."""
    pos = max((c for c in contributions if c['value'] > 0), key=lambda c: c['value'], default=None)
    neg = min((c for c in contributions if c['value'] < 0), key=lambda c: c['value'], default=None)
    return {'buy_side': pos, 'sell_side': neg}


def allowed_bet(conv: dict) -> Optional[str]:
    """Le seul pari que l'arbitre peut retenir : le sens de la conviction nette, au-dela du seuil d'action.
    None sinon (conviction inconnue ou sous le seuil) : il ne reste que WATCH ou HOLD."""
    c = conv.get('conviction')
    if c is None or abs(c) < engine_v2.V2_THRESHOLDS['act']:
        return None
    return 'BUY' if c > 0 else 'SELL'


def build_prompt(asset_id: str, label: str, evaluation: dict, dossier: Optional[dict],
                 precedents: List[Dict], compact: bool = False) -> str:
    conv = evaluation['conviction']
    contributions = evaluation['contributions']
    bet = allowed_bet(conv)
    lines = [f"## Arbitrage — {label} ({asset_id})", '',
             '### Contributions signees du moteur', engine_v2.evidence_table(contributions, conv), '',
             '### Pari admis',
             f"- {bet} (sens de la conviction nette) ou WATCH" if bet else
             '- aucun : conviction sous le seuil d\'action ; reponds WATCH ou HOLD', '']
    ca = counter_arguments(contributions)
    lines.append('### Arguments les plus forts dans chaque sens')
    for side, c in (('Achat', ca['buy_side']), ('Vente', ca['sell_side'])):
        lines.append(f"- {side} : " + (f"{c['label']} ({c['value']:+.2f})" if c else 'aucun'))
    if precedents:
        lines += ['', '### Precedents (recherche semantique FAISS2)']
        for p in precedents[:3 if compact else 5]:
            lines.append(f"- {p.get('date') or 's.d.'} — {p['title']} : {p['excerpt'][:200]}")
    if dossier and not compact:
        df = dossier.get('decision_framework') or {}
        excerpt = {
            'oracle': {k: (df.get('oracle') or {}).get(k) for k in ('tension_score', 'confidence', 'ds_intervals')},
            # brief de situation de DS_Agent : le meme que dans le dossier du moteur v1, disponible ou absent avec sa
            # raison (Q12 de l'audit satellite, 11/12/2026 : la bascule touche les deux moteurs de la meme facon)
            'ds_agent_brief': (df.get('causal_intelligence') or {}).get('ds_agent_brief'),
            'game_theory': (df.get('game_theory') or {}).get('asset_relevant_scenarios'),
            'monetary_context': df.get('monetary_context'),
            'quant_lab': dossier.get('quant_lab'),
            # rendez-vous datés des actes de l'UE (OMEGA) : sans direction, points d'attention
            'omega_rendezvous': (df.get('omega_direction') or {}).get('rendezvous'),
        }
        text = json.dumps(excerpt, default=str, ensure_ascii=False)
        lines += ['', '### Extrait du dossier', text[:9000]]
    lines += ['', RESPONSE_FORMAT]
    return '\n'.join(lines)


def parse_response(text: str) -> Optional[dict]:
    if not text:
        return None
    for pattern in (r'```json\s*(\{.*?\})\s*```', r'```\s*(\{.*?\})\s*```', r'(\{[^{}]*"action"[^{}]*\})'):
        m = re.search(pattern, text, re.DOTALL)
        if not m:
            continue
        try:
            rec = json.loads(m.group(1))
        except (json.JSONDecodeError, IndexError):
            continue
        if isinstance(rec, dict) and 'action' in rec:
            return rec
    return None


def validate(rec: Optional[dict], conv: dict) -> Tuple[Optional[dict], Optional[str]]:
    """Controle strict d'une reponse LLM. Retourne (recommandation propre, motif de rejet)."""
    if not isinstance(rec, dict):
        return None, 'json_absent'
    action = str(rec.get('action', '')).upper().strip()
    if action not in ACTIONS:
        return None, 'action_invalide'
    try:
        confidence = float(rec.get('confidence'))
    except (TypeError, ValueError):
        return None, 'confiance_invalide'
    if confidence > 1:
        confidence /= 100.0
    if not 0 <= confidence <= 1:
        return None, 'confiance_hors_bornes'
    dominant = str(rec.get('dominant_layer') or 'none').lower().strip()
    if dominant not in LAYERS:
        return None, 'couche_invalide'
    rationale = str(rec.get('rationale') or '').strip()
    if not rationale:
        return None, 'justification_absente'
    layers = dict(conv.get('layers') or {})
    if conv.get('omega') is not None:
        layers['omega'] = conv['omega']
    if action in ('BUY', 'SELL'):
        side = 1 if action == 'BUY' else -1
        supporting = [l for l, v in layers.items() if v is not None and side * v >= MIN_SUPPORTING_LAYER]
        if not supporting:
            return None, 'aucune_couche_ne_soutient_le_pari'
        if dominant != 'none' and dominant not in supporting:
            return None, 'couche_dominante_incoherente'
        if action != allowed_bet(conv):
            c = conv.get('conviction')
            return None, ('pari_contraire_a_la_conviction' if c is not None and side * c < 0
                          else 'conviction_sous_le_seuil')
    return {
        'action': action,
        'confidence': round(confidence, 3),
        'dominant_layer': dominant,
        'rationale': rationale[:600],
        'counter_argument': str(rec.get('counter_argument') or '')[:400],
    }, None


def arbitrate(llm, asset_id: str, label: str, evaluation: dict, dossier: Optional[dict],
              remote_allowed: bool, precedents: Optional[List[Dict]] = None) -> Dict:
    """Consulte le LLM distant (si autorise) puis le local en dernier recours.

    Retourne {'recommendation', 'model_used', 'provider', 'rejections', 'precedents'}.
    recommendation vaut None si aucune reponse valide n'a ete obtenue.
    """
    if precedents is None:
        precedents = search_precedents(f"{label} {asset_id} geopolitique marche")
    conv = evaluation['conviction']
    rejections = []
    attempts = []
    remote = llm._get_remote() if (remote_allowed and llm is not None and hasattr(llm, '_get_remote')) else None
    if remote is not None:
        attempts.append(('remote', lambda: remote.generate_structured(
            system_prompt=SYSTEM_PROMPT,
            user_prompt=build_prompt(asset_id, label, evaluation, dossier, precedents),
            report_type='tradebot_v2_arbitration')))
    if llm is not None and hasattr(llm, '_is_local_up') and llm._is_local_up():
        attempts.append(('local', lambda: llm._try_local_structured(
            SYSTEM_PROMPT, build_prompt(asset_id, label, evaluation, None, precedents, compact=True),
            'tradebot_v2_arbitration', None)))

    for provider, call in attempts:
        try:
            resp = call()
        except Exception as e:
            rejections.append(f'{provider}:erreur')
            logger.warning("[TRADEBOT-V2] Arbitrage %s (%s) : %s", asset_id, provider, e)
            continue
        if not resp or not resp.get('success'):
            rejections.append(f'{provider}:echec')
            continue
        rec, reason = validate(parse_response(resp.get('text', resp.get('content', ''))), conv)
        if rec is None:
            rejections.append(f'{provider}:{reason}')
            logger.info("[TRADEBOT-V2] Reponse %s rejetee pour %s : %s", provider, asset_id, reason)
            continue
        return {'recommendation': rec, 'model_used': resp.get('model') or provider,
                'provider': provider, 'rejections': rejections, 'precedents': precedents}
    return {'recommendation': None, 'model_used': None, 'provider': None,
            'rejections': rejections, 'precedents': precedents}
