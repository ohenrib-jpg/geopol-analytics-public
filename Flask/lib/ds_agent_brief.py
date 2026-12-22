"""Brief de situation de DS_Agent : découpage bilingue.

Le démon (DS_Agent/daemon_analyzer.py) écrit dans Redis `omega:ds_agent_report` un objet qui porte `brief_fr` et
`brief_en`, puis envoie le même brief, brut (« [FR] … [EN] … »), à /api/omega/ds-agent-report, qui réécrit la clé. La
route découpe donc le brief comme le démon : la clé porte toujours `brief_fr`, que lit le cadre de décision du Trade-Bot
(Q12 de l'audit satellite, décision de l'auteur du 11/12/2026).
"""
import re

_BILINGUAL = re.compile(r'\[FR\]\s*(.*?)\s*\[EN\]\s*(.*)', re.DOTALL)


def split_bilingual(raw):
    """(brief_fr, brief_en) d'un brief « [FR] … [EN] … ». Sans ces marqueurs, ou si une moitié est vide, tout le texte
    est le brief français et brief_en est vide : la règle de DaemonAnalyzer._parse_bilingual_brief."""
    text = (raw or '').strip()
    m = _BILINGUAL.search(text)
    if m and m.group(1).strip() and m.group(2).strip():
        return m.group(1).strip(), m.group(2).strip()
    return text, ''
