"""
Delta Engine — GEOPOL Intelligence Platform
Calcule les variations significatives entre deux snapshots de données.
20 métriques : 8 financières (% de changement) + 12 comptages OSINT (seuil absolu).
"""
import hashlib
import re
import logging
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger(__name__)

# ─── Définition des métriques ────────────────────────────────────────────────

NUMERIC_METRICS = [
    # (clé, label, seuil %, yFinance symbol pour collecteur)
    ('vix',        'VIX Fear Index',   5.0,  '^VIX'),
    ('wti',        'WTI Crude',        3.0,  'CL=F'),
    ('brent',      'Brent Crude',      3.0,  'BZ=F'),
    ('natgas',     'Natural Gas',      5.0,  'NG=F'),
    ('usd_index',  'USD Index',        1.0,  'DX-Y.NYB'),
    ('10y_yield',  '10Y Treasury',     3.0,  '^TNX'),
    ('gold',       'Gold',             2.0,  'GC=F'),
    ('btc',        'Bitcoin',          5.0,  'BTC-USD'),
]

COUNT_METRICS = [
    # (clé, label, seuil absolu)
    ('conflict_events',    'Événements conflits',    5),
    ('conflict_fatalities','Victimes conflits',      10),
    ('thermal_total',      'Détections thermiques',  500),
    ('air_total',          'Avions trackés',         50),
    ('sdr_online',         'Récepteurs SDR',         3),
    ('news_count',         'Nouveaux articles RSS',  5),
    ('weak_signals',       'Signaux faibles actifs', 2),
    ('sources_ok',         'Sources connectées',     1),
    ('social_posts',       'Posts sociaux',          20),
    ('sanctions_entries',  'Entrées sanctions',      100),
    ('osome_propagations', 'Propagations OSoME',     3),
    ('rag_queries',        'Requêtes RAG',           5),
]

# Métriques utilisées pour calculer la direction globale
RISK_KEYS = {'vix', 'conflict_events', 'thermal_total', 'weak_signals', 'news_count'}


# ─── Dataclasses ─────────────────────────────────────────────────────────────

@dataclass
class DeltaEntry:
    key:        str
    label:      str
    previous:   Optional[float]
    current:    Optional[float]
    pct_change: float          # pour les numériques
    abs_change: float          # pour les comptages
    severity:   str            # 'critical' | 'high' | 'moderate' | 'stable'
    metric_type: str           # 'numeric' | 'count'

    def is_significant(self) -> bool:
        return self.severity in ('critical', 'high', 'moderate')

    def to_dict(self) -> dict:
        return {
            'key':        self.key,
            'label':      self.label,
            'previous':   self.previous,
            'current':    self.current,
            'pct_change': round(self.pct_change, 2),
            'abs_change': round(self.abs_change, 2),
            'severity':   self.severity,
            'type':       self.metric_type,
        }


@dataclass
class DeltaResult:
    changes:   list[DeltaEntry] = field(default_factory=list)
    direction: str = 'STABLE'   # 'ESCALATING' | 'STABLE' | 'DE-ESCALATING'
    critical_count: int = 0
    high_count:     int = 0
    snapshot_time:  Optional[str] = None

    def significant(self) -> list[DeltaEntry]:
        return [c for c in self.changes if c.is_significant()]

    def to_dict(self) -> dict:
        return {
            'changes':        [c.to_dict() for c in self.changes],
            'direction':      self.direction,
            'critical_count': self.critical_count,
            'high_count':     self.high_count,
            'snapshot_time':  self.snapshot_time,
        }


# ─── Moteur principal ─────────────────────────────────────────────────────────

class DeltaEngine:
    """
    Calcule les deltas entre deux snapshots de données OSINT/marché.

    Snapshot format attendu :
    {
        # Métriques financières (float)
        'vix': 18.5, 'wti': 72.3, 'brent': 76.1, ...

        # Métriques de comptage (int)
        'conflict_events': 23, 'air_total': 1250, ...
    }
    """

    def compute(
        self,
        current:  dict,
        previous: dict,
        snapshot_time: str | None = None,
    ) -> DeltaResult:
        """Calcule le delta entre current et previous."""
        result = DeltaResult(snapshot_time=snapshot_time)

        # Métriques numériques (% de changement)
        for key, label, threshold, _ in NUMERIC_METRICS:
            curr_val = self._to_float(current.get(key))
            prev_val = self._to_float(previous.get(key))
            if curr_val is None or prev_val is None or prev_val == 0:
                continue
            pct = ((curr_val - prev_val) / abs(prev_val)) * 100
            sev = self._numeric_severity(abs(pct), threshold)
            entry = DeltaEntry(
                key=key, label=label,
                previous=prev_val, current=curr_val,
                pct_change=pct, abs_change=curr_val - prev_val,
                severity=sev, metric_type='numeric',
            )
            result.changes.append(entry)

        # Métriques de comptage (seuil absolu)
        for key, label, threshold in COUNT_METRICS:
            curr_val = self._to_float(current.get(key))
            prev_val = self._to_float(previous.get(key))
            if curr_val is None or prev_val is None:
                continue
            diff = curr_val - prev_val
            sev = self._count_severity(abs(diff), threshold)
            pct = ((diff / abs(prev_val)) * 100) if prev_val != 0 else 0.0
            entry = DeltaEntry(
                key=key, label=label,
                previous=prev_val, current=curr_val,
                pct_change=pct, abs_change=diff,
                severity=sev, metric_type='count',
            )
            result.changes.append(entry)

        # Trier par sévérité
        sev_order = {'critical': 0, 'high': 1, 'moderate': 2, 'stable': 3}
        result.changes.sort(key=lambda e: sev_order.get(e.severity, 3))

        # Compter
        result.critical_count = sum(1 for c in result.changes if c.severity == 'critical')
        result.high_count      = sum(1 for c in result.changes if c.severity == 'high')

        # Direction globale
        result.direction = self._global_direction(result.changes)

        return result

    # ── Sévérité ──────────────────────────────────────────────────────────────

    @staticmethod
    def _numeric_severity(abs_pct: float, threshold: float) -> str:
        if abs_pct > threshold * 3:  return 'critical'
        if abs_pct > threshold * 2:  return 'high'
        if abs_pct > threshold:      return 'moderate'
        return 'stable'

    @staticmethod
    def _count_severity(abs_diff: float, threshold: int) -> str:
        if abs_diff > threshold * 3:  return 'critical'
        if abs_diff > threshold * 2:  return 'high'
        if abs_diff > threshold:      return 'moderate'
        return 'stable'

    # ── Direction globale ─────────────────────────────────────────────────────

    @staticmethod
    def _global_direction(changes: list[DeltaEntry]) -> str:
        """
        Calcule la direction sur les métriques RISK_KEYS.
        Une hausse de VIX / conflits / feux = 'ESCALATING'.
        """
        escalating_score = 0
        de_escalating_score = 0

        for entry in changes:
            if entry.key not in RISK_KEYS:
                continue
            if entry.severity == 'stable':
                continue
            weight = {'critical': 3, 'high': 2, 'moderate': 1}.get(entry.severity, 0)
            if entry.pct_change > 0 or entry.abs_change > 0:
                escalating_score += weight
            else:
                de_escalating_score += weight

        if escalating_score > de_escalating_score + 1:
            return 'ESCALATING'
        if de_escalating_score > escalating_score + 1:
            return 'DE-ESCALATING'
        return 'STABLE'

    # ── Déduplication sémantique ──────────────────────────────────────────────

    @staticmethod
    def semantic_hash(text: str) -> str:
        """
        Hash sémantique 12 chars pour déduplication d'alertes.
        Normalise le texte : retire timestamps, normalise chiffres, retire ponctuation.
        """
        t = text.lower()
        t = re.sub(r'\d{1,2}[:/]\d{2}(:[/\d]+)?', 'N', t)   # timestamps
        t = re.sub(r'\d+\.?\d*', 'N', t)                      # chiffres
        t = re.sub(r'[^\w\s]', '', t)                          # ponctuation
        t = re.sub(r'\s+', ' ', t).strip()
        return hashlib.sha256(t.encode()).hexdigest()[:12]

    # ── Utils ─────────────────────────────────────────────────────────────────

    @staticmethod
    def _to_float(val) -> Optional[float]:
        if val is None:
            return None
        try:
            return float(val)
        except (TypeError, ValueError):
            return None


# Singleton
_engine = DeltaEngine()


def compute_delta(current: dict, previous: dict, snapshot_time: str | None = None) -> DeltaResult:
    """Fonction raccourci pour usage externe."""
    return _engine.compute(current, previous, snapshot_time)


def semantic_hash(text: str) -> str:
    return DeltaEngine.semantic_hash(text)
