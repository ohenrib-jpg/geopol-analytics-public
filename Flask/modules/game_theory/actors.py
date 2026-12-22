"""
Geopolitical Alliance Graph
============================
Models relationships between state actors for coalition game theory.

Three layers:
1. STATIC (baseline): UN voting concordance + formal treaties/orgs
2. DYNAMIC (signals): Travel advisories deltas + RSS co-occurrences
3. CONDITIONAL (expert): Manual red lines and conditional obligations

The combined graph is published next to each scenario as an observation (coalition_observation); it does not enter
the payoff matrices (decision of 07/11/2026: added uniformly to every strategy, it changed no equilibrium).
"""

import json
import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
from datetime import datetime


# ─��───────────────────────────────────────────────────────────────────────
# DATA STRUCTURES
# ────────��──────────────────────────────────────────────��─────────────────

@dataclass
class AllianceEdge:
    """Directed edge in the alliance graph."""
    source: str             # ISO-2 country code (or actor ID)
    target: str             # ISO-2 country code (or actor ID)
    weight: float           # [-1, +1] hostile←→supportive
    confidence: float       # [0, 1] how certain we are
    layer: str              # 'static', 'dynamic', 'conditional'
    context: str = ''       # relevant context/domain
    conditions: List[str] = field(default_factory=list)  # for conditional layer
    updated_at: str = ''
    source_info: str = ''   # where this data comes from


@dataclass
class ConditionalRule:
    """
    A conditional alliance rule (expert-encoded).

    Example:
        trigger: "Iran attacks Israel"
        consequences: [
            ("PK", "IR", +0.3, "Pakistan increases support to Iran"),
            ("US", "IR", -0.5, "US escalates against Iran"),
            ("QA", "IR", +0.1, "Qatar mediates but leans Iran"),
        ]
    """
    rule_id: str
    trigger: str                    # human-readable trigger condition
    trigger_keywords: List[str]     # keywords for automated detection in RSS
    consequences: List[Dict]        # [{source, target, weight_delta, description}]
    active: bool = True
    priority: int = 5              # 1=highest, 10=lowest
    created_by: str = 'system'
    created_at: str = ''
    notes: str = ''


# ──────────────��────────────────────────���───────────────────────────��─────
# STATIC BASELINE — Major geopolitical relationships (2024-2026)
# ────��───────────────────────���─────────────────────────────────��──────────

# Weight scale: -1.0 (active war/hostility) to +1.0 (formal alliance/defense pact)
# Confidence: how stable/certain this baseline is

STATIC_ALLIANCES = [
    # ═══ NATO CORE ═══
    ('US', 'GB', +0.90, 'Five Eyes + NATO', 0.95),
    ('US', 'FR', +0.70, 'NATO, occasional disagreements', 0.85),
    ('US', 'DE', +0.75, 'NATO economic anchor', 0.85),
    # Pas de traité de défense mutuelle : allié majeur hors OTAN (1987), protocole d'aide militaire décennal (2016)
    ('US', 'IL', +0.85, 'Strategic partnership: major non-NATO ally, military aid MoU; no mutual defence treaty', 0.90),
    ('US', 'JP', +0.80, 'Security treaty, Indo-Pacific', 0.90),
    ('US', 'KR', +0.75, 'Security treaty, tech alliance', 0.85),
    ('US', 'AU', +0.85, 'AUKUS + Five Eyes', 0.95),
    ('US', 'IN', +0.55, 'QUAD, growing but non-aligned tradition', 0.70),
    ('US', 'SA', +0.50, 'Oil-security pact, cooling 2024+', 0.65),
    ('US', 'TR', +0.35, 'NATO but divergent on many issues', 0.60),

    # ═══ IRAN SPHERE ═══
    ('IR', 'RU', +0.65, 'Strategic partnership, drones/oil', 0.80),
    ('IR', 'CN', +0.55, 'Economic partnership, oil buyer', 0.75),
    ('IR', 'PK', +0.50, 'Islamic solidarity, border tensions exist', 0.65),
    ('IR', 'SY', +0.80, 'Military alliance, Hezbollah corridor', 0.85),
    ('IR', 'IQ', +0.45, 'Influence via militias, complex', 0.60),
    ('IR', 'YE', +0.60, 'Houthi support, proxy warfare', 0.75),  # Houthis as YE proxy
    ('IR', 'LB', +0.55, 'Hezbollah influence', 0.70),
    ('IR', 'QA', +0.30, 'Diplomatic channel, gas field shared', 0.60),

    # ═══ US vs IRAN (hostile) ═══
    ('US', 'IR', -0.75, 'Sanctions, JCPOA dead, proxy conflicts', 0.90),
    ('IL', 'IR', -0.90, 'Existential threat framing both sides', 0.95),

    # ═══ RUSSIA SPHERE ═══
    ('RU', 'CN', +0.65, 'Strategic partnership, no-limits 2022', 0.80),
    ('RU', 'IN', +0.50, 'Historical arms buyer, cooling slightly', 0.70),
    ('RU', 'TR', +0.30, 'Complex: S-400, Syria, gas', 0.50),
    ('RU', 'US', -0.80, 'Post-Ukraine comprehensive hostility', 0.95),
    ('RU', 'UA', -0.95, 'Active war', 0.99),
    ('RU', 'GB', -0.70, 'High tension post-Skripal/Ukraine', 0.85),
    ('RU', 'KP', +0.55, 'Arms/troops exchange 2024+', 0.75),

    # ═══ CHINA SPHERE ═══
    ('CN', 'KP', +0.50, 'Buffer state, reluctant patron', 0.75),
    ('CN', 'PK', +0.70, 'CPEC, all-weather friendship', 0.85),
    ('CN', 'US', -0.45, 'Competition but economic interdependence', 0.80),
    ('CN', 'JP', -0.35, 'Historical tension, economic ties', 0.70),
    ('CN', 'IN', -0.40, 'Border disputes, BRICS coexistence', 0.75),
    ('CN', 'TW', -0.70, 'Unification pressure, military buildup', 0.85),
    ('CN', 'SA', +0.40, 'Oil buyer, arms sales, mediator', 0.65),

    # ═══ GULF ═══
    ('SA', 'AE', +0.70, 'GCC core, Yemen coalition', 0.80),
    ('SA', 'IR', -0.50, 'Sectarian + regional rivalry, 2023 thaw', 0.70),
    ('SA', 'IL', +0.25, 'Normalization path, Abraham accords adjacent', 0.50),
    ('QA', 'AE', +0.30, 'Post-blockade reconciliation, still wary', 0.55),
    ('QA', 'TR', +0.55, 'Military base, Al-Jazeera alignment', 0.70),
    ('AE', 'IL', +0.45, 'Abraham Accords 2020', 0.75),

    # ═══ SOUTH ASIA ═══
    ('IN', 'PK', -0.65, 'Kashmir, nuclear rivals', 0.90),
    ('IN', 'CN', -0.40, 'Border disputes LAC', 0.75),
    ('IN', 'RU', +0.50, 'Arms + energy, but balancing', 0.70),
    ('IN', 'US', +0.55, 'QUAD, defense deals, tech', 0.70),
    ('IN', 'IL', +0.55, 'Defense + tech cooperation', 0.75),
    ('PK', 'CN', +0.70, 'CPEC, strategic counterweight to India', 0.85),
    ('PK', 'SA', +0.55, 'Islamic solidarity, labor, arms', 0.70),
    ('PK', 'TR', +0.45, 'Islamic solidarity, defense', 0.65),

    # ═══ NUCLEAR STATUS (implicit capability modifier) ═══
    # Stored as metadata, not alliance per se
]

# Organizations/treaties (members share baseline positive weight). L'OTAN et l'UE viennent de la table des blocs, aux
# appartenances datées (`Flask/lib/blocs.py`, addendum 89) : `organizations()`. Les autres listes sont d'experts.
ORGANIZATIONS = {
    'BRICS': ['BR', 'RU', 'IN', 'CN', 'ZA', 'IR', 'SA', 'AE', 'EG', 'ET'],
    'SCO': ['CN', 'RU', 'IN', 'PK', 'KZ', 'UZ', 'IR'],
    'GCC': ['SA', 'AE', 'QA', 'KW', 'BH', 'OM'],
    'QUAD': ['US', 'JP', 'AU', 'IN'],
    'AUKUS': ['AU', 'GB', 'US'],
    'FIVE_EYES': ['US', 'GB', 'CA', 'AU', 'NZ'],
}
DATED_BLOCS = ('NATO', 'EU')


def organizations(on=None) -> Dict[str, List[str]]:
    """Organisations du graphe : listes d'experts, plus l'OTAN et l'UE à leurs membres du jour (`blocs.py`)."""
    from Flask.lib import blocs
    rows = blocs.seed()['members']
    out = dict(ORGANIZATIONS)
    for code in DATED_BLOCS:
        out[code] = sorted(blocs.members_on(rows, code, on))
    return out


# Nuclear states (affects escalation calculus)
NUCLEAR_STATES = {
    'US': 'declared', 'RU': 'declared', 'GB': 'declared',
    'FR': 'declared', 'CN': 'declared', 'IN': 'declared',
    'PK': 'declared', 'IL': 'undeclared', 'KP': 'declared',
}

# Travel advisory levels (used as dynamic signal)
# 1=normal, 2=vigilance accrue, 3=deconseille sauf imperatif, 4=formellement deconseille
ADVISORY_WEIGHT_MAP = {
    1: 0.0,    # neutral signal
    2: -0.1,   # mild tension
    3: -0.3,   # significant tension
    4: -0.6,   # near-hostile
}


# ──────────���───────────────────────────────────────────────────────��──────
# DEFAULT CONDITIONAL RULES (expert-encoded, enrichable via admin UI)
# ───────────���─────────────��───────────────────────────────────────────────

DEFAULT_CONDITIONALS = [
    {
        'rule_id': 'iran_attacks_israel',
        'trigger': "Iran lance une attaque directe contre Israel",
        'trigger_keywords': ['iran', 'israel', 'attack', 'strike', 'missile', 'frappe'],
        'consequences': [
            {'source': 'US', 'target': 'IR', 'weight_delta': -0.20, 'description': 'US escalade posture anti-Iran'},
            {'source': 'PK', 'target': 'IR', 'weight_delta': +0.15, 'description': 'Pakistan solidarite islamique'},
            {'source': 'SA', 'target': 'IR', 'weight_delta': -0.10, 'description': 'Arabie craint destabilisation'},
            {'source': 'RU', 'target': 'IR', 'weight_delta': +0.10, 'description': 'Russie soutien discret'},
            {'source': 'CN', 'target': 'IR', 'weight_delta': +0.05, 'description': 'Chine neutre mais achete petrole'},
        ],
        'priority': 2,
        'notes': 'Scenario escalade directe. Active cascade Pakistan-Inde.',
    },
    {
        'rule_id': 'hormuz_closure',
        'trigger': "Iran ferme ou bloque le detroit d Ormuz",
        'trigger_keywords': ['hormuz', 'closure', 'blockade', 'fermeture', 'blocus', 'mines'],
        'consequences': [
            {'source': 'US', 'target': 'IR', 'weight_delta': -0.30, 'description': 'US intervention navale probable'},
            {'source': 'CN', 'target': 'IR', 'weight_delta': -0.20, 'description': 'Chine perd 40% de son petrole'},
            {'source': 'IN', 'target': 'IR', 'weight_delta': -0.15, 'description': 'Inde perd approvisionnement'},
            {'source': 'SA', 'target': 'US', 'weight_delta': +0.20, 'description': 'Arabie se rapproche US pour protection'},
            {'source': 'QA', 'target': 'IR', 'weight_delta': -0.10, 'description': 'Qatar perd export GNL'},
            {'source': 'RU', 'target': 'IR', 'weight_delta': +0.15, 'description': 'Russie beneficie prix petrole'},
        ],
        'priority': 1,
        'notes': 'Scenario central Ormuz. Chine et Inde basculent contre Iran malgre BRICS.',
    },
    {
        'rule_id': 'pakistan_india_escalation',
        'trigger': "Escalade militaire Pakistan-Inde au Cachemire",
        'trigger_keywords': ['kashmir', 'cachemire', 'pakistan', 'india', 'loc', 'escalation', 'strike'],
        'consequences': [
            {'source': 'CN', 'target': 'PK', 'weight_delta': +0.15, 'description': 'Chine soutient Pakistan vs Inde'},
            {'source': 'US', 'target': 'IN', 'weight_delta': +0.10, 'description': 'US soutient Inde dans QUAD'},
            {'source': 'IR', 'target': 'PK', 'weight_delta': +0.10, 'description': 'Iran solidarite prudente'},
            {'source': 'SA', 'target': 'PK', 'weight_delta': +0.10, 'description': 'Arabie soutient Pakistan'},
            {'source': 'PK', 'target': 'IR', 'weight_delta': -0.15, 'description': 'Pakistan mobilise, moins dispo pour Iran'},
        ],
        'priority': 3,
        'notes': 'Distraction Pakistan = affaiblissement indirect du front Ormuz pour Iran.',
    },
    {
        'rule_id': 'israel_lebanon_operation',
        'trigger': "Israel lance une operation militaire majeure au Liban",
        'trigger_keywords': ['israel', 'lebanon', 'liban', 'operation', 'invasion', 'hezbollah', 'ground'],
        'consequences': [
            {'source': 'IR', 'target': 'IL', 'weight_delta': -0.25, 'description': 'Iran escalade contre Israel'},
            {'source': 'IR', 'target': 'US', 'weight_delta': -0.15, 'description': 'Iran vise interets US en reponse'},
            {'source': 'US', 'target': 'IL', 'weight_delta': +0.05, 'description': 'US soutien mais pression retenue'},
            {'source': 'FR', 'target': 'IL', 'weight_delta': -0.15, 'description': 'France hostile (ex-mandat, FINUL)'},
            {'source': 'QA', 'target': 'IR', 'weight_delta': +0.10, 'description': 'Qatar mediateur pro-Iran'},
            {'source': 'TR', 'target': 'IL', 'weight_delta': -0.20, 'description': 'Turquie condamne fortement'},
        ],
        'priority': 2,
        'notes': 'Red line iranienne explicite. Securite du Liban = condition de negoce Iran.',
    },
    {
        'rule_id': 'gulf_rapprochement_iran',
        'trigger': "Qatar et/ou EAU se rapprochent diplomatiquement de l Iran",
        'trigger_keywords': ['qatar', 'uae', 'emirates', 'iran', 'diplomatic', 'rapprochement', 'accord'],
        'consequences': [
            {'source': 'QA', 'target': 'IR', 'weight_delta': +0.15, 'description': 'Qatar ouvre canal diplomatique'},
            {'source': 'AE', 'target': 'IR', 'weight_delta': +0.10, 'description': 'EAU pragmatisme economique'},
            {'source': 'US', 'target': 'QA', 'weight_delta': -0.05, 'description': 'US inconfortable'},
            {'source': 'SA', 'target': 'QA', 'weight_delta': -0.10, 'description': 'Arabie voit defection'},
            {'source': 'IL', 'target': 'AE', 'weight_delta': -0.10, 'description': 'Israel refroidit avec EAU'},
        ],
        'priority': 4,
        'notes': 'Affaiblit la coalition anti-Iran, reduit isolement.',
    },
    {
        'rule_id': 'houthi_red_sea_escalation',
        'trigger': "Houthis intensifient attaques en Mer Rouge / Bab-el-Mandeb",
        'trigger_keywords': ['houthi', 'red sea', 'mer rouge', 'bab el mandeb', 'ship', 'attack', 'missile'],
        'consequences': [
            {'source': 'US', 'target': 'YE', 'weight_delta': -0.20, 'description': 'US frappes anti-Houthi'},
            {'source': 'IR', 'target': 'YE', 'weight_delta': +0.10, 'description': 'Iran augmente soutien proxy'},
            {'source': 'SA', 'target': 'US', 'weight_delta': +0.10, 'description': 'Arabie coopere anti-Houthi'},
            {'source': 'EG', 'target': 'US', 'weight_delta': +0.10, 'description': 'Egypte perd revenus Suez, cherche aide'},
            {'source': 'CN', 'target': 'IR', 'weight_delta': -0.05, 'description': 'Chine agacee par perturbation commerce'},
        ],
        'priority': 2,
        'notes': 'Proxy conflict = test Ormuz a moindre cout pour Iran.',
    },
]


# ─────────��───────────────────��──────────────────────────────��────────────
# ALLIANCE GRAPH CLASS
# ──────────��─────────────────────���────────────────────────────────────────

class AllianceGraph:
    """
    Multi-layered geopolitical alliance graph.

    Combines static baselines, dynamic signals, and conditional rules
    into a unified weight matrix used for coalition game theory.

    Usage:
        graph = AllianceGraph()

        # Get alliance weight between two actors
        w = graph.get_weight('IR', 'PK')  # → ~0.50

        # Get all allies of an actor
        allies = graph.get_allies('IR', threshold=0.3)

        # Apply conditional rule (triggered by RSS detection)
        graph.activate_rule('hormuz_closure')

        # Coalition published next to a game (not a payoff modifier)
        coalition = graph.coalition_observation('IR', 'US', ['CN', 'RU', 'SA'])
    """

    CONDITIONALS_FILE = os.path.join(os.path.dirname(__file__), 'data', 'conditionals.json')

    def __init__(self, db_manager=None):
        self.edges: Dict[Tuple[str, str], AllianceEdge] = {}
        self.conditionals: List[ConditionalRule] = []
        self.active_rules: List[str] = []
        self.db_manager = db_manager
        self._conditionals_file = self.CONDITIONALS_FILE

        self._load_static()
        self._load_conditionals()

    def _load_static(self):
        """Load static alliance baseline."""
        for src, tgt, weight, context, confidence in STATIC_ALLIANCES:
            edge = AllianceEdge(
                source=src, target=tgt, weight=weight,
                confidence=confidence, layer='static',
                context=context, updated_at='2026-01-01'
            )
            self.edges[(src, tgt)] = edge
            # Reciprocal (may differ slightly but start symmetric)
            if (tgt, src) not in self.edges:
                edge_rev = AllianceEdge(
                    source=tgt, target=src, weight=weight * 0.9,
                    confidence=confidence * 0.9, layer='static',
                    context=context + ' (reciprocal)', updated_at='2026-01-01'
                )
                self.edges[(tgt, src)] = edge_rev

    def _load_conditionals(self):
        """Load conditional rules from file or defaults."""
        # Try loading from persistent file first
        if os.path.exists(self._conditionals_file):
            try:
                with open(self._conditionals_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                known = set(ConditionalRule.__dataclass_fields__)
                for rule_data in data:
                    try:
                        self.conditionals.append(ConditionalRule(
                            **{k: v for k, v in rule_data.items() if k in known}))
                    except (TypeError, AttributeError):
                        continue  # entrée illisible : ignorée, les autres restent
                return
            except Exception:
                self.conditionals = []

        # Fall back to defaults
        for rd in DEFAULT_CONDITIONALS:
            self.conditionals.append(ConditionalRule(
                rule_id=rd['rule_id'],
                trigger=rd['trigger'],
                trigger_keywords=rd['trigger_keywords'],
                consequences=rd['consequences'],
                priority=rd.get('priority', 5),
                notes=rd.get('notes', ''),
                created_at=datetime.utcnow().isoformat(),
            ))

    def save_conditionals(self):
        """Persist conditional rules to JSON file."""
        os.makedirs(os.path.dirname(self._conditionals_file), exist_ok=True)
        data = []
        for rule in self.conditionals:
            data.append({
                'rule_id': rule.rule_id,
                'trigger': rule.trigger,
                'trigger_keywords': rule.trigger_keywords,
                'consequences': rule.consequences,
                'active': rule.active,
                'priority': rule.priority,
                'created_by': rule.created_by,
                'created_at': rule.created_at,
                'notes': rule.notes,
            })
        # Écriture atomique : un lecteur (autre worker, Celery) ne voit jamais un fichier tronqué
        tmp = f'{self._conditionals_file}.{os.getpid()}.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self._conditionals_file)

    # ─────────────────────────────────────────────────────────────────
    # QUERIES
    # ────────────���──────────────��───────────────────────────���─────────

    def get_weight(self, source: str, target: str) -> float:
        """Get combined alliance weight between two actors."""
        edge = self.edges.get((source, target))
        if edge:
            return edge.weight
        # Check organizations
        for org, members in organizations().items():
            if source in members and target in members:
                return 0.3  # baseline co-membership
        return 0.0  # unknown = neutral

    def get_confidence(self, source: str, target: str) -> float:
        """Get confidence in the alliance weight."""
        edge = self.edges.get((source, target))
        return edge.confidence if edge else 0.3

    def get_allies(self, actor: str, threshold: float = 0.3) -> List[Tuple[str, float]]:
        """Get all allies above threshold, sorted by weight."""
        allies = []
        for (src, tgt), edge in self.edges.items():
            if src == actor and edge.weight >= threshold:
                allies.append((tgt, edge.weight))
        return sorted(allies, key=lambda x: -x[1])

    def get_hostiles(self, actor: str, threshold: float = -0.3) -> List[Tuple[str, float]]:
        """Get all hostile actors below threshold."""
        hostiles = []
        for (src, tgt), edge in self.edges.items():
            if src == actor and edge.weight <= threshold:
                hostiles.append((tgt, edge.weight))
        return sorted(hostiles, key=lambda x: x[1])

    def is_nuclear(self, actor: str) -> bool:
        """Check if actor has nuclear capability."""
        return actor in NUCLEAR_STATES

    # ────────────���────────────────────────────────────────────────────
    # DYNAMIC UPDATES
    # ───────────���─────────────────���────────────────────────────���──────

    def update_from_advisory(self, issuer: str, target: str, level: int):
        """
        Update alliance weight based on travel advisory change.

        Args:
            issuer: country issuing the advisory
            target: country being advised about
            level: 1-4 advisory level
        """
        delta = ADVISORY_WEIGHT_MAP.get(level, 0)
        key = (issuer, target)

        if key in self.edges:
            # Blend with existing (advisory is secondary signal)
            edge = self.edges[key]
            # Advisory contributes 20% of signal
            edge.weight = edge.weight * 0.8 + (edge.weight + delta) * 0.2
            edge.weight = max(-1, min(1, edge.weight))
            edge.updated_at = datetime.utcnow().isoformat()
            edge.source_info = f'advisory_level_{level}'
        else:
            # Create new edge from advisory alone
            self.edges[key] = AllianceEdge(
                source=issuer, target=target,
                weight=delta, confidence=0.4,
                layer='dynamic', context=f'Travel advisory level {level}',
                updated_at=datetime.utcnow().isoformat()
            )

    def update_from_rss_cooccurrence(self, actor_a: str, actor_b: str,
                                      sentiment: float, n_articles: int):
        """
        Update from RSS co-occurrence patterns.

        Args:
            actor_a, actor_b: co-occurring actors
            sentiment: average sentiment when mentioned together [-1, +1]
            n_articles: number of co-occurrences (confidence proxy)
        """
        confidence = min(0.6, n_articles / 50)  # cap at 0.6 for RSS
        delta = sentiment * 0.2  # RSS moves weight by max ±0.2

        key = (actor_a, actor_b)
        if key in self.edges:
            edge = self.edges[key]
            # Blend: 70% existing + 30% new signal
            edge.weight = edge.weight * 0.7 + (edge.weight + delta) * 0.3
            edge.weight = max(-1, min(1, edge.weight))
            edge.confidence = max(edge.confidence, confidence)
            edge.updated_at = datetime.utcnow().isoformat()
        else:
            self.edges[key] = AllianceEdge(
                source=actor_a, target=actor_b,
                weight=delta, confidence=confidence,
                layer='dynamic', context='RSS co-occurrence',
                updated_at=datetime.utcnow().isoformat()
            )

    def update_from_un_votes(self, concordance_map: Dict[str, float]):
        """
        Update existing alliance weights using UNGA voting concordance.

        This is a background signal (15% blend) that reinforces or weakens
        existing edges based on how countries actually vote at the UN.
        Does NOT create new edges — only adjusts existing ones.

        Args:
            concordance_map: dict of "CC1:CC2" -> float (0.0 to 1.0)
        """
        updated = 0
        for (src, tgt), edge in list(self.edges.items()):
            key = f"{src}:{tgt}"
            concordance = concordance_map.get(key)
            if concordance is None:
                # Try reverse
                concordance = concordance_map.get(f"{tgt}:{src}")
            if concordance is None:
                continue

            # Transform concordance [0, 1] → weight signal [-0.5, +0.5]
            un_signal = (concordance - 0.5) * 1.0

            # Blend: 85% existing + 15% UN votes (stable background signal)
            edge.weight = edge.weight * 0.85 + un_signal * 0.15
            edge.weight = max(-1, min(1, edge.weight))
            edge.confidence = max(edge.confidence, 0.6)
            edge.updated_at = datetime.utcnow().isoformat()
            edge.source_info = f'un_votes_concordance_{concordance:.2f}'
            updated += 1

        return updated

    # ─────────────────────────────────────────────────────────────────
    # CONDITIONAL RULES
    # ─────────────────────────────────────────────────────────────────

    def activate_rule(self, rule_id: str):
        """
        Activate a conditional rule — modifies alliance weights.
        Called when RSS/GDELT detects a trigger event.
        """
        rule = next((r for r in self.conditionals if r.rule_id == rule_id), None)
        if not rule or not rule.active:
            return

        if rule_id in self.active_rules:
            return  # already active

        self.active_rules.append(rule_id)

        for consequence in rule.consequences:
            src = consequence['source']
            tgt = consequence['target']
            delta = consequence['weight_delta']
            key = (src, tgt)

            if key in self.edges:
                self.edges[key].weight += delta
                self.edges[key].weight = max(-1, min(1, self.edges[key].weight))
                self.edges[key].updated_at = datetime.utcnow().isoformat()
                self.edges[key].source_info = f'conditional:{rule_id}'
            else:
                self.edges[key] = AllianceEdge(
                    source=src, target=tgt,
                    weight=delta, confidence=0.5,
                    layer='conditional',
                    context=consequence.get('description', ''),
                    conditions=[rule_id],
                    updated_at=datetime.utcnow().isoformat()
                )

    def deactivate_rule(self, rule_id: str):
        """Reverse a conditional rule activation."""
        rule = next((r for r in self.conditionals if r.rule_id == rule_id), None)
        if not rule or rule_id not in self.active_rules:
            return

        self.active_rules.remove(rule_id)

        for consequence in rule.consequences:
            src = consequence['source']
            tgt = consequence['target']
            delta = consequence['weight_delta']
            key = (src, tgt)
            if key in self.edges:
                self.edges[key].weight -= delta  # reverse
                self.edges[key].weight = max(-1, min(1, self.edges[key].weight))

    def check_triggers(self, text: str) -> List[str]:
        """
        Check if any conditional rules are triggered by text (from RSS).
        Returns list of triggered rule_ids.
        """
        text_lower = text.lower()
        triggered = []

        for rule in self.conditionals:
            if not rule.active:
                continue
            # Need at least 2 keywords to match
            matches = sum(1 for kw in rule.trigger_keywords if kw in text_lower)
            if matches >= 2:
                triggered.append(rule.rule_id)

        return triggered

    # ──���───────────────────────────���──────────────────────────────────
    # CONDITIONAL RULES CRUD (for admin interface)
    # ────────────────────────────────────────────────���────────────────

    def add_conditional(self, rule_id: str, trigger: str,
                        trigger_keywords: List[str],
                        consequences: List[Dict],
                        priority: int = 5,
                        created_by: str = 'admin',
                        notes: str = '') -> ConditionalRule:
        """Add a new conditional rule (admin interface)."""
        from .validation import DuplicateError, clean_conditional
        clean = clean_conditional({
            'rule_id': rule_id, 'trigger': trigger, 'trigger_keywords': trigger_keywords,
            'consequences': consequences, 'priority': priority, 'notes': notes,
        })
        # Check no duplicate
        if any(r.rule_id == clean['rule_id'] for r in self.conditionals):
            raise DuplicateError(f"La règle « {clean['rule_id']} » existe déjà")

        rule = ConditionalRule(
            created_by=created_by,
            created_at=datetime.utcnow().isoformat(),
            **clean,
        )
        self.conditionals.append(rule)
        self.save_conditionals()
        return rule

    def update_conditional(self, rule_id: str, **kwargs) -> Optional[ConditionalRule]:
        """Update an existing conditional rule."""
        from .validation import RULE_FIELDS, clean_conditional
        rule = next((r for r in self.conditionals if r.rule_id == rule_id), None)
        if not rule:
            return None

        # Seuls les champs éditables, validés (ni rule_id, ni created_by/created_at)
        clean = clean_conditional({k: v for k, v in kwargs.items() if k in RULE_FIELDS},
                                  partial=True)
        for key, value in clean.items():
            setattr(rule, key, value)

        self.save_conditionals()
        return rule

    def delete_conditional(self, rule_id: str) -> bool:
        """Delete a conditional rule."""
        if not any(r.rule_id == rule_id for r in self.conditionals):
            return False
        # Annuler l'effet de la règle avant de la retirer (deactivate_rule la cherche)
        if rule_id in self.active_rules:
            self.deactivate_rule(rule_id)
        self.conditionals = [r for r in self.conditionals if r.rule_id != rule_id]
        self.save_conditionals()
        return True

    def list_conditionals(self) -> List[Dict]:
        """List all conditional rules (for admin UI)."""
        return [
            {
                'rule_id': r.rule_id,
                'trigger': r.trigger,
                'trigger_keywords': r.trigger_keywords,
                'consequences': r.consequences,
                'active': r.active,
                'priority': r.priority,
                'created_by': r.created_by,
                'created_at': r.created_at,
                'notes': r.notes,
                'is_activated': r.rule_id in self.active_rules,
            }
            for r in sorted(self.conditionals, key=lambda x: x.priority)
        ]

    # ───────────────���───────────────────────��─────────────────────────
    # GAME THEORY INTEGRATION
    # ─────────���───────────────────���───────────────────────────────────

    def _support(self, source: str, target: str) -> Tuple[Optional[float], Optional[str]]:
        """Poids d'experts de `source` envers `target` et son fondement ; (None, None) sans lien connu (absent)."""
        edge = self.edges.get((source, target))
        if edge:
            return edge.weight, f'{edge.layer} : {edge.context}'
        for org, members in organizations().items():
            if source in members and target in members:
                return 0.3, f'membres de {org}'
        return None, None

    def coalition_observation(self, actor_a: str, actor_b: str, scenario_actors: List[str]) -> Dict:
        """
        Coalition de chaque joueur, publiée à côté du jeu (décision de l'auteur du 07/11/2026) : soutiens des tiers
        (poids d'experts > 0,2, doublés pour une puissance nucléaire), appui nucléaire, engagements d'alliance datés
        (`blocs.engagements_of`). Elle n'entre pas dans les gains : ajoutée uniformément à toutes les stratégies, elle
        ne changeait aucun équilibre, seulement la valeur du jeu et l'intervalle robuste lus par le Trade-Bot.
        """
        from datetime import date
        from Flask.lib import blocs
        rows = blocs.seed()['members']
        thirds, strength = [], {actor_a: 0.0, actor_b: 0.0}
        backing = {actor_a: self.is_nuclear(actor_a), actor_b: self.is_nuclear(actor_b)}
        for third in scenario_actors:
            if third in (actor_a, actor_b):
                continue
            row = {'actor': third, 'nuclear': self.is_nuclear(third)}
            for player, key in ((actor_a, 'a'), (actor_b, 'b')):
                w, basis = self._support(third, player)
                row[f'weight_to_{key}'], row[f'basis_to_{key}'] = w, basis
                if w is not None and w > 0.2:
                    strength[player] += w * (2.0 if row['nuclear'] else 1.0)
                    backing[player] = backing[player] or row['nuclear']
            thirds.append(row)

        def engagements(country):
            return [{k: e.get(k) for k in ('bloc', 'nature', 'clause', 'condition', 'status')}
                    for e in blocs.engagements_of(rows, country, date.today()) if e.get('shown', True)]

        return {
            'actor_a': actor_a, 'actor_b': actor_b,
            'actor_a_coalition_strength': round(strength[actor_a], 3),
            'actor_b_coalition_strength': round(strength[actor_b], 3),
            'actor_a_nuclear_backing': backing[actor_a], 'actor_b_nuclear_backing': backing[actor_b],
            'third_parties': thirds,
            'engagements': {actor_a: engagements(actor_a), actor_b: engagements(actor_b)},
            'nature': "observation : poids d'experts et engagements datés ; n'entre pas dans les gains du jeu",
        }

    def get_graph_summary(self) -> Dict:
        """Summary stats for API/display."""
        return {
            'total_edges': len(self.edges),
            'total_actors': len(set(e.source for e in self.edges.values()) |
                               set(e.target for e in self.edges.values())),
            'conditional_rules': len(self.conditionals),
            'active_rules': self.active_rules,
            'organizations': list(organizations().keys()),
            'nuclear_states': list(NUCLEAR_STATES.keys()),
        }
