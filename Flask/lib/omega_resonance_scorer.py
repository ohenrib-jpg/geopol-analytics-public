"""
OMEGA Resonance Scorer — Score d'amplitude de résonance.

Calcule un score global de résonance à partir du graphe OMEGA (nœuds + liens).
Algorithme : Weighted Convergence BFS 1-hop avec propagation temporelle.

Quand plusieurs nœuds vibrent simultanément et que leurs signaux convergent
via des arêtes pondérées → résonance = vrai signal géostratégique.

Le delta engine compare deux photos. Le scorer de résonance détecte les interférences.

Propagation temporelle :
  - Chaque nœud a un first_seen (quand il a commencé à vibrer)
  - L'amplitude décroît : amp(t) = amp₀ × 2^(-Δt / half_life_d)
  - Le signal ne traverse un lien qu'après latency_h heures
  - Historique des nœuds stocké dans Redis omega:node_history (TTL 30j)
"""

import logging
from dataclasses import dataclass, asdict
from datetime import datetime, timezone, timedelta
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


@dataclass
class ResonanceScore:
    amplitude: float            # 0.0-1.0, force globale de résonance
    convergent_paths: int       # nombre de nœuds recevant 2+ signaux
    top_convergences: list      # top 3 [{node_id, node_label, sources, score}]
    correlation_boost: float    # multiplicateur Spearman (1.0 = pas de boost)
    vibrating_count: int        # nombre de nœuds vibrants
    temporal_decay_active: int  # nombre de nœuds dont l'amplitude a été réduite par décroissance
    computed_at: str

    def to_dict(self) -> dict:
        return asdict(self)


# ── Historique temporel des nœuds ────────────────────────────────────────

def update_node_history(nodes: List[Dict]) -> Dict[str, str]:
    """Met à jour l'historique des nœuds vibrants dans Redis.

    Pour chaque nœud avec value > 0.1, enregistre son first_seen (ISO).
    Quand un nœud disparaît du graphe, son entrée reste (TTL Redis = 30j).

    Returns:
        dict node_id → first_seen ISO string
    """
    try:
        from Flask.utils.redis_cache import redis_get, redis_set
    except ImportError:
        return {}

    history = redis_get('omega:node_history') or {}
    if not isinstance(history, dict):
        history = {}

    now = datetime.now(timezone.utc).isoformat()
    active_ids = set()

    for n in nodes:
        nid = n['id']
        val = n.get('value', 0) or 0
        if val < 0.1:
            continue
        active_ids.add(nid)
        if nid not in history:
            history[nid] = now

    # Purger les nœuds disparus depuis plus de 7 jours
    cutoff = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
    to_remove = [nid for nid, ts in history.items()
                 if nid not in active_ids and ts < cutoff]
    for nid in to_remove:
        del history[nid]

    try:
        redis_set('omega:node_history', history, 2592000)  # TTL 30 jours
    except Exception as e:
        logger.debug('[OMEGA:HISTORY] Redis write: %s', e)

    return history


def _get_node_history() -> Dict[str, str]:
    """Lit l'historique des nœuds depuis Redis."""
    try:
        from Flask.utils.redis_cache import redis_get
        history = redis_get('omega:node_history')
        return history if isinstance(history, dict) else {}
    except Exception:
        return {}


def compute_resonance_score(graph: dict) -> ResonanceScore:
    """Calcule le score de résonance depuis un graphe OMEGA construit.

    Args:
        graph: dict avec 'nodes' et 'links' (sortie de build_omega_graph()).

    Returns:
        ResonanceScore — pure computation + lecture historique temporel.
    """
    nodes = graph.get('nodes', [])
    links = graph.get('links', [])

    if not nodes or not links:
        return _empty_score()

    import math

    nodes_by_id = {n['id']: n for n in nodes}
    now = datetime.now(timezone.utc)

    # ── 0. Historique temporel : first_seen par nœud ─────────────────────
    node_history = _get_node_history()

    # ── 1. Tous les nœuds participent, pondérés par leur value ────────────
    node_domains = {}  # node_id → domain
    for n in nodes:
        node_domains[n['id']] = n.get('domain', n.get('type', 'unknown'))

    # ── 2. Construire l'adjacence (liens DYNAMIQUES uniquement) ─────────
    _STRUCTURAL_TYPES = {'produces', 'depends_on', 'feeds', 'co_region'}

    structural_degree: Dict[str, int] = {}
    for lnk in links:
        if lnk.get('type', '') in _STRUCTURAL_TYPES:
            s, t = lnk.get('source', ''), lnk.get('target', '')
            if s:
                structural_degree[s] = structural_degree.get(s, 0) + 1
            if t:
                structural_degree[t] = structural_degree.get(t, 0) + 1

    # adjacency: node_id → [(neighbor, propagation_weight, latency_h, half_life_d)]
    adjacency: Dict[str, List[Tuple[str, float, float, float]]] = {}
    for lnk in links:
        ltype = lnk.get('type', '')
        if ltype in _STRUCTURAL_TYPES:
            continue

        src = lnk.get('source', '')
        tgt = lnk.get('target', '')
        # Lien d'un conflit vers un canal que l'étude ne soutient pas (addendum 111) : aucune résonance, jamais le poids
        # propre du lien à la place
        if 'propagation_weight' in lnk and lnk['propagation_weight'] is None:
            continue
        w = lnk.get('weight', 0.5)
        pw = lnk.get('propagation_weight', w)
        latency_h = lnk.get('latency_h', 0)
        half_life_d = lnk.get('half_life_d', 30)  # défaut 30j si non spécifié

        if src and tgt:
            adjacency.setdefault(src, []).append((tgt, pw, latency_h, half_life_d))
            adjacency.setdefault(tgt, []).append((src, pw, latency_h, half_life_d))

    # ── 3. Propagation 1-hop avec décroissance temporelle ────────────────
    # received[node_id] = {source_id: (amplitude, source_domain)}
    received: Dict[str, Dict[str, tuple]] = {}
    temporal_decay_count = 0

    for n in nodes:
        src_id = n['id']
        src_amp = n.get('value', 0) or 0
        src_domain = node_domains.get(src_id, 'unknown')
        if src_amp < 0.1:
            continue

        # Décroissance temporelle du nœud source
        # Plus le nœud vibre depuis longtemps, plus son amplitude décroît
        first_seen_iso = node_history.get(src_id)
        decay_factor = 1.0
        if first_seen_iso:
            try:
                first_seen = datetime.fromisoformat(first_seen_iso.replace('Z', '+00:00'))
                if first_seen.tzinfo is None:
                    first_seen = first_seen.replace(tzinfo=timezone.utc)
                age_hours = max(0, (now - first_seen).total_seconds() / 3600)
            except (ValueError, TypeError):
                age_hours = 0
        else:
            age_hours = 0  # nœud nouveau, pas de décroissance

        for (neighbor, edge_pw, latency_h, half_life_d) in adjacency.get(src_id, []):
            # Latence : le signal ne traverse le lien qu'après latency_h heures
            if age_hours < latency_h:
                continue  # signal pas encore arrivé

            # Décroissance : temps écoulé DEPUIS que le signal a traversé le lien
            # = âge du nœud source - latence du lien
            effective_age_h = age_hours - latency_h
            half_life_h = half_life_d * 24  # convertir jours → heures
            if half_life_h > 0 and effective_age_h > 0:
                decay_factor = 2.0 ** (-effective_age_h / half_life_h)
                if decay_factor < 1.0:
                    temporal_decay_count += 1
            else:
                decay_factor = 1.0

            propagated = src_amp * edge_pw * decay_factor
            if propagated < 0.05:
                continue
            existing = received.get(neighbor, {}).get(src_id)
            if not existing or existing[0] < propagated:
                received.setdefault(neighbor, {})[src_id] = (propagated, src_domain)

    # ── 4. Convergence CROSS-DOMAINE ──────────────────────────────────────
    # La vraie résonance = un nœud reçoit des signaux de domaines DIFFÉRENTS.
    # Intra-domaine (logistics→logistics) = connectivité structurelle, pas résonance.
    convergences = []

    for node_id, sources in received.items():
        # Grouper par domaine source
        domains_seen: Dict[str, float] = {}  # domain → max amplitude
        for _src_id, (amp, domain) in sources.items():
            domains_seen[domain] = max(domains_seen.get(domain, 0), amp)

        n_domains = len(domains_seen)
        if n_domains < 2:
            continue  # Pas de convergence cross-domaine

        # Score = moyenne des amplitudes par domaine × diversité (n_domains - 1)
        # 2 domaines = ×1, 3 = ×2, 4 = ×3 (récompense la diversité)
        avg_domain_amp = sum(domains_seen.values()) / n_domains
        convergence_score = avg_domain_amp * (n_domains - 1)

        # Multiplicateur hub structurel : un nœud critique dans la chaîne
        # d'approvisionnement (beaucoup de produces/depends_on/feeds)
        # qui reçoit AUSSI des signaux dynamiques = perturbation amplifiée.
        # 2 liens struct → ×1.2, 4 → ×1.4, 8 → ×1.6, 16 → ×1.8
        sd = structural_degree.get(node_id, 0)
        if sd >= 2:
            hub_boost = 1.0 + math.log2(sd) * 0.2
            convergence_score *= hub_boost

        node_label = nodes_by_id.get(node_id, {}).get('label', node_id)
        convergences.append({
            'node_id': node_id,
            'node_label': node_label,
            'domains': n_domains,
            'domain_list': list(domains_seen.keys()),
            'sources': len(sources),
            'structural_degree': sd,
            'hub_boost': round(hub_boost, 2) if sd >= 2 else 1.0,
            'score': round(convergence_score, 4),
        })

    convergences.sort(key=lambda c: c['score'], reverse=True)

    # ── 5. Amplitude globale ──────────────────────────────────────────────
    # Top 5 convergences cross-domaine.
    # Calibration : score ~0.5 typique (2 domaines, amp moyenne 0.5)
    #               score ~2.0 extrême (4 domaines, amp haute)
    # Sigmoïde centrée sur 1.0 : <0.5 → basse, ~1.0 → 0.5, >2.0 → haute
    if convergences:
        top_scores = [c['score'] for c in convergences[:5]]
        raw_amplitude = sum(top_scores) / max(len(top_scores), 1)
        # Sigmoïde : 0.3→0.15, 0.5→0.22, 1.0→0.50, 1.5→0.73, 2.0→0.88
        amplitude = 1.0 / (1.0 + math.exp(-2.0 * (raw_amplitude - 1.0)))
    else:
        amplitude = 0.0

    # ── 6. Boost Spearman (corrélations cross-domaine) ────────────────────
    # Boost modéré : max +20% (cappé)
    correlation_boost = 1.0
    try:
        from Flask.utils.redis_cache import redis_get
        correlations = redis_get('omega:resonance:correlations')
        if correlations and isinstance(correlations, list):
            strong_corrs = [abs(c.get('rho', 0)) for c in correlations if abs(c.get('rho', 0)) > 0.65]
            if strong_corrs:
                avg_rho = sum(strong_corrs) / len(strong_corrs)
                correlation_boost = 1.0 + min(0.2, avg_rho * 0.2)
    except Exception:
        pass

    amplitude = min(1.0, amplitude * correlation_boost)

    vibrating_count = sum(1 for n in nodes if (n.get('value', 0) or 0) >= 0.5)

    # ── Résultat ──────────────────────────────────────────────────────────
    top3 = []
    for c in convergences[:3]:
        top3.append({
            'node_id': c['node_id'],
            'node_label': c['node_label'],
            'domains': c['domains'],
            'domain_list': c.get('domain_list', []),
            'sources': c['sources'],
            'structural_degree': c.get('structural_degree', 0),
            'hub_boost': c.get('hub_boost', 1.0),
            'score': c['score'],
        })

    return ResonanceScore(
        amplitude=round(amplitude, 4),
        convergent_paths=len(convergences),
        top_convergences=top3,
        correlation_boost=round(correlation_boost, 3),
        vibrating_count=vibrating_count,
        temporal_decay_active=temporal_decay_count,
        computed_at=datetime.now(timezone.utc).isoformat(),
    )


def _empty_score() -> ResonanceScore:
    return ResonanceScore(
        amplitude=0.0,
        convergent_paths=0,
        top_convergences=[],
        correlation_boost=1.0,
        vibrating_count=0,
        temporal_decay_active=0,
        computed_at=datetime.now(timezone.utc).isoformat(),
    )
