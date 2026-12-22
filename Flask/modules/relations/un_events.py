"""
Flask/modules/relations/un_events.py
Décisions du Conseil de sécurité -> événements de relation (acteur « UN », cible = le pays visé ou « * »).

- RÉSOLUTION (source `un_sc_resolutions`, daté du jour d'adoption, disponible dès la publication du texte) : couche
  `sanction` si le texte reconduit, pose ou lève des mesures (embargo sur les armes, gel d'avoirs, interdiction de voyager,
  groupe d'experts), couche `diplomacy` sinon (mandat de mission, situation, thème). Sens : `tighten` pour des mesures
  posées par ce texte, `ease` pour des mesures levées, `neutral` pour une reconduction.
- VOTE (source `un_sc_votes`, daté de la séance, disponible quand le compte rendu est publié, 2 à 3 semaines après) : positions
  de chaque État, projet adopté, rejeté faute de voix ou bloqué par un veto. Intensité : 1 unanimité, 2 abstentions,
  3 une voix contre ou l'abstention d'un membre permanent ou un rejet, 4 un veto.
Les lectures du texte sont des heuristiques (voir `un_parse`) : les mesures sont dites « lues dans le texte ».
"""

from typing import List, Optional

from Flask.modules.relations.model import LAYER_DIPLOMACY, LAYER_SANCTION, RelationEvent
from Flask.modules.relations.un_parse import P5

SOURCE_RESOLUTIONS = 'un_sc_resolutions'
SOURCE_VOTES = 'un_sc_votes'
ACTOR = 'UN'

_FLAG_LABELS = (('arms_embargo', 'embargo sur les armes'), ('asset_freeze', "gel d'avoirs"),
                ('travel_ban', 'interdiction de voyager'), ('panel_of_experts', "groupe d'experts"),
                ('chapter_vii', 'chapitre VII'), ('mandate', 'mandat'),
                ('authorization', 'autorisation de force ou de mission'))


def _classify(flags: dict):
    """(couche, nature, sens, intensité, libellé court) d'après les mesures lues dans le texte."""
    measure = any(flags.get(k) for k in ('arms_embargo', 'asset_freeze', 'travel_ban', 'panel_of_experts'))
    action = flags.get('renewal') or flags.get('new_measures') or flags.get('lifts')
    if measure and action:
        kind = ('arms_embargo' if flags.get('arms_embargo') else 'asset_freeze' if flags.get('asset_freeze')
                else 'entry_restriction' if flags.get('travel_ban') else 'regime')
        if flags.get('lifts'):
            return LAYER_SANCTION, kind, 'ease', 2, 'sanctions measures lifted'
        if flags.get('new_measures') and not flags.get('renewal'):
            return LAYER_SANCTION, kind, 'tighten', 3, 'sanctions measures imposed'
        return LAYER_SANCTION, kind, 'neutral', 2, 'sanctions measures renewed'
    if flags.get('authorization') and not flags.get('renewal'):
        return LAYER_DIPLOMACY, 'un_resolution', 'neutral', 3, 'force or mission authorized'
    if flags.get('chapter_vii') and not flags.get('renewal'):
        return LAYER_DIPLOMACY, 'un_resolution', 'neutral', 3, 'Chapter VII decision'
    if flags.get('mandate') or flags.get('renewal'):
        return LAYER_DIPLOMACY, 'un_resolution', 'neutral', 2, 'mandate or situation renewed'
    return LAYER_DIPLOMACY, 'un_resolution', 'neutral', 1, 'resolution'


def resolution_events(parsed: dict) -> List[RelationEvent]:
    flags = parsed['flags']
    layer, kind, stance, severity, label = _classify(flags)
    n, y, day = parsed['number'], parsed['year'], parsed['date']
    read = [text for key, text in _FLAG_LABELS if flags.get(key)]
    targets = parsed['targets'] or ['*']
    title = f'UN Security Council resolution {n} ({y}): {label}'
    summary = (f"Résolution {n} ({y}) du Conseil de sécurité, adoptée le {day.isoformat()}"
               f"{' à la ' + str(parsed['meeting']) + 'e séance' if parsed.get('meeting') else ''}. "
               f"Pays visés : {', '.join(parsed['targets']) if parsed['targets'] else 'aucun pays en particulier'}. "
               f"Lu dans le texte : {', '.join(read) if read else 'aucune mesure repérée'}. Lecture automatique du texte "
               f"(heuristique), à confirmer avec le texte officiel.")
    payload = {'resolution': n, 'year': y, 'meeting': parsed.get('meeting'), 'flags': {k: v for k, v in flags.items() if v},
               'subject_scores': parsed.get('subject_scores', {}), 'reading': 'lecture automatique du texte'}
    return [RelationEvent(source=SOURCE_RESOLUTIONS, source_id=f'S/RES/{n}({y})', layer=layer, kind=kind, actor=ACTOR,
                          target=t, event_date=day, stance=stance, severity=severity, title=title, summary=summary,
                          url=f'https://undocs.org/S/RES/{n}({y})', payload=payload) for t in targets]


def vote_severity(vote: dict) -> int:
    if vote['result'] == 'vetoed':
        return 4
    if vote['result'] in ('rejected', 'not_adopted'):
        return 3
    p5_abstain = any(iso in P5 for iso in vote['abstaining'])
    if vote['against'] or p5_abstain:
        return 3
    return 2 if vote['abstaining'] else 1


def is_resolution_vote(vote: dict) -> bool:
    """Seuls les votes sur un projet de résolution deviennent des événements (pas l'ordre du jour, un amendement, un alinéa)."""
    return (vote.get('object') or '').startswith('draft resolution') and vote['result'] in ('adopted', 'rejected', 'vetoed', 'not_adopted')


def _outcome(vote: dict) -> str:
    if vote['result'] == 'adopted' and vote.get('resolution'):
        return f"adopted as resolution {vote['resolution'][0]} ({vote['resolution'][1]})"
    if vote['result'] == 'vetoed':
        return f"not adopted (veto: {', '.join(vote['vetoes']) or 'permanent member'})"
    return 'not adopted (insufficient votes)' if vote['result'] == 'rejected' else 'not adopted'


def vote_events(meeting: dict, vote: dict, index: int, targets: Optional[List[str]] = None) -> List[RelationEvent]:
    n_for, n_against, n_abs = len(vote['in_favour']), len(vote['against']), len(vote['abstaining'])
    targets = (targets if targets is not None else meeting['targets']) or ['*']
    day, number = meeting['date'], meeting['meeting']
    draft = vote.get('draft') or 'draft'
    title = f"UN Security Council vote on {draft}: {_outcome(vote)}"
    dissent = [f"contre : {', '.join(vote['against'])}"] if vote['against'] else []
    dissent += [f"abstentions : {', '.join(vote['abstaining'])}"] if vote['abstaining'] else []
    summary = (f"Séance {number} du {day.isoformat()}"
               f"{' (point : ' + meeting['agenda'] + ')' if meeting.get('agenda') else ''}. Projet {draft} : {n_for} pour, "
               f"{n_against} contre, {n_abs} abstention(s)"
               f"{' (' + '; '.join(dissent) + ')' if dissent else ''}. "
               f"{'Veto : ' + ', '.join(vote['vetoes']) + '. ' if vote['vetoes'] else ''}"
               f"{'Parrains : ' + ', '.join(vote['sponsors']) + '. ' if vote.get('sponsors') else ''}"
               "Source : compte rendu officiel de la séance.")
    payload = {'meeting': number, 'agenda': meeting.get('agenda'), 'draft': vote.get('draft'),
               'resolution': list(vote['resolution']) if vote.get('resolution') else None, 'result': vote['result'],
               'in_favour': vote['in_favour'], 'against': vote['against'], 'abstaining': vote['abstaining'],
               'vetoes': vote['vetoes'], 'sponsors': vote.get('sponsors', []), 'p5_dissent': [
                   iso for iso in vote['against'] + vote['abstaining'] if iso in P5],
               'invited': meeting.get('invited', [])}
    return [RelationEvent(source=SOURCE_VOTES, source_id=f'S/PV.{number}:{index}', layer=LAYER_DIPLOMACY, kind='un_vote',
                          actor=ACTOR, target=t, event_date=day, stance='neutral', severity=vote_severity(vote),
                          title=title, summary=summary, url=f'https://undocs.org/S/PV.{number}', payload=payload)
            for t in targets]
