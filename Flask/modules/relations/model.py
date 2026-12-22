"""
Flask/modules/relations/model.py
Événement de relation entre États : un acte daté (mesure commerciale, sanction, restriction d'entrée, embargo…)
d'un acteur A à l'égard d'une cible B, avec sa source.

Un événement = une ligne (source, identifiant dans la source, acteur, cible). Un même texte officiel qui vise
plusieurs pays donne une ligne par pays. `target == '*'` : mesure générale ou thématique, sans pays visé.
`payload` garde le détail brut utile (mesures, liens, noms) ; le même JSON sert au RAG (`rag_document`).
"""

import json
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Dict

# Familles
LAYER_TRADE = 'trade'            # droits de douane, interdictions d'importer ou d'exporter, contrôles à l'exportation
LAYER_SANCTION = 'sanction'      # désignations, gels d'avoirs, régimes de sanctions, embargos sur les armes
LAYER_TRAVEL = 'travel'          # interdictions et limitations d'entrée ou de séjour, avis aux voyageurs
LAYER_DIPLOMACY = 'diplomacy'    # écarts marqués des échanges bilatéraux (GDELT), corroborés par une autre famille
LAYER_FINANCE = 'finance'        # détentions de dette souveraine (chantier à venir : TIC, Banque de France, FRED, FMI)
LAYERS = (LAYER_TRADE, LAYER_SANCTION, LAYER_TRAVEL, LAYER_DIPLOMACY, LAYER_FINANCE)

# Nature de l'acte
KINDS = ('tariff', 'import_ban', 'export_control', 'embargo', 'arms_embargo', 'designation', 'delisting',
         'asset_freeze', 'regime', 'national_emergency', 'entry_restriction', 'general_license',
         'advisory',            # avis aux voyageurs relevé ou abaissé (couche travel)
         'bilateral_shift',     # écart marqué des échanges bilatéraux, corroboré (couche diplomacy)
         'holdings_change',     # variation d'une détention de dette souveraine (couche finance, chantier à venir)
         'un_resolution',       # résolution du Conseil de sécurité sans mesure de sanction (mandat, situation, thème)
         'un_vote',             # vote du Conseil de sécurité sur un projet de résolution, positions par État
         'other')

# Sens de l'acte : durcit, assouplit, ou ne change rien de net (reconduction, modification de périmètre)
STANCES = ('tighten', 'ease', 'neutral')

# Intensité : 1 simple information, 2 reconduction ou ajustement, 3 mesure nouvelle ou ciblée, 4 interdiction large
SEVERITIES = (1, 2, 3, 4)

ALL_TARGETS = '*'


@dataclass
class RelationEvent:
    source: str
    source_id: str
    layer: str
    kind: str
    actor: str
    event_date: date
    title: str
    target: str = ALL_TARGETS
    stance: str = 'neutral'
    severity: int = 2
    summary: str = ''
    url: str = ''
    payload: Dict[str, Any] = field(default_factory=dict)

    def key(self) -> tuple:
        return (self.source, self.source_id, self.actor, self.target)

    def to_dict(self) -> dict:
        return {'source': self.source, 'source_id': self.source_id, 'layer': self.layer, 'kind': self.kind,
                'stance': self.stance, 'actor': self.actor, 'target': self.target, 'severity': self.severity,
                'event_date': self.event_date.isoformat(), 'title': self.title, 'summary': self.summary,
                'url': self.url, 'payload': self.payload}


def row_to_dict(row: dict) -> dict:
    """Ligne de la base -> dictionnaire sérialisable (dates en ISO, charge utile décodée)."""
    out = dict(row)
    for k, v in out.items():
        if hasattr(v, 'isoformat'):
            out[k] = v.isoformat()
    if isinstance(out.get('payload'), str):
        out['payload'] = json.loads(out['payload'])
    return out


def rag_document(row: dict) -> dict:
    """Document pour l'index RAG : un texte court lisible + la charge utile JSON sérialisée.
    Format des autres domaines : `_row_id`, `title`, `text`, `source`, `url`, `date`, `theme`."""
    r = row_to_dict(row)
    actor, target = r.get('actor') or '?', r.get('target') or ALL_TARGETS
    who = f"{actor} -> {target}" if target != ALL_TARGETS else f"{actor} (mesure générale)"
    head = (f"{r.get('event_date', '')} | {who} | {r.get('layer', '')}/{r.get('kind', '')} "
            f"({r.get('stance', 'neutral')}, intensité {r.get('severity', 2)}) : {r.get('title', '')}")
    body = r.get('summary') or ''
    payload = json.dumps(r.get('payload') or {}, ensure_ascii=False, sort_keys=True)
    return {'_row_id': r.get('id', 0), 'title': r.get('title', ''), 'text': f"{head}. {body} {payload}".strip(),
            'source': r.get('source', 'relations'), 'url': r.get('url', ''), 'date': r.get('event_date', ''),
            'theme': 'relations'}


def is_mirror(row: dict) -> bool:
    """Second sens d'une bascule bilatérale (symétrique) : même fait que le premier, pas un document de plus pour le RAG."""
    payload = row.get('payload')
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except ValueError:
            return False
    return bool(isinstance(payload, dict) and payload.get('mirror'))
