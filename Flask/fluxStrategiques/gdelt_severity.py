# -*- coding: utf-8 -*-
"""
Gravité d'un article GDELT d'après son ton (seuils inchangés : < −5 critique, < −2 élevée, sinon moyenne).

Point unique : la conversion était copiée à cinq endroits avec `tone = detail.get('tone', 0)`, donc « MEDIUM » pour tout article
sans ton — c'est-à-dire pour TOUS les articles, `mode=artlist` ne portant pas de ton. Un ton absent donne une gravité absente (None).
"""
from typing import Optional

SEVERITY_SCORE = {"CRITICAL": 9, "HIGH": 7, "MEDIUM": 5, "LOW": 3}


def severity_from_tone(tone) -> Optional[str]:
    """'CRITICAL' | 'HIGH' | 'MEDIUM', ou None quand le ton est absent ou n'est pas un nombre."""
    if isinstance(tone, bool) or not isinstance(tone, (int, float)) or tone != tone:
        return None
    if tone < -5:
        return "CRITICAL"
    if tone < -2:
        return "HIGH"
    return "MEDIUM"


def severity_score(label) -> Optional[int]:
    """Cote numérique du libellé (9/7/5/3) ; None quand la gravité est absente."""
    return SEVERITY_SCORE.get(str(label).upper()) if label else None


# ── Lecture des entrées `flux:gdelt:risk:*` ──────────────────────────────────────────────────────────────────────────
# Les entrées écrites avant la correction du score n'ont pas de `components` : leur score (50 + 0 + 20) n'est pas vérifiable
# (ton absent lu comme 0, pays « Unknown » lu comme concentration). Le cache de second niveau (SQLite) les sert jusqu'à 3 × TTL
# (24 h) ; tous les lecteurs passent par ces deux fonctions, si bien que le déploiement n'a pas d'ordre à respecter.

def _is_verifiable(data) -> bool:
    return isinstance(data, dict) and 'components' in data


def _number(value) -> Optional[float]:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value == value else None


def measured_score(data) -> Optional[float]:
    """Score de risque d'une entrée GDELT s'il est mesuré (format avec composantes), sinon None."""
    return _number(data.get('risk_score')) if _is_verifiable(data) else None


def measured_tone(data) -> Optional[float]:
    """Ton moyen d'une entrée GDELT s'il est mesuré (format avec composantes), sinon None."""
    return _number(data.get('avg_tone')) if _is_verifiable(data) else None
