# Flask/tasks/event_detector_tasks.py
"""
Phase 3 — EVENT DETECTOR (Celery Beat, minutes 0 et 45 de chaque heure)

Pipeline hybride :
  1. Pattern matcher déterministe → candidats depuis articles PostgreSQL (fenêtre 2h), publiés depuis moins de 24 h ;
     histoires actives nourries, histoires nouvelles rapportées par au moins deux rédactions en 24 h
  2. Enrichissement OMEGA → Redis omega:latest pour aligner le contexte
  3. Validation LLM (usage « light » de Flask/services/llm_routes : Gemma 4, puis 3.1-flash-lite plafonné) → confidence
     calibrée + label propre ; pattern-only si aucun modèle ne répond
  4. Déduplication + persistance via oracle_db.upsert_event()

Queue : data
Schedule : {'minute': '*/45'} → minutes 0 et 45, soit 48 passages par jour
"""

import json
import logging
import os
import re
import time
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Optional

from Flask.lib import russian

logger = logging.getLogger(__name__)

# ──────────────────────────────────────────────────────────────────────────────
# Patterns de détection par type d'événement
# ──────────────────────────────────────────────────────────────────────────────

_EVENT_PATTERNS = {
    # Termes forts : à eux seuls, ils disent une violence armée organisée
    'conflict_escalation': [
        'guerre', 'combats', 'bombardement', 'bombardements', 'offensive', 'artillerie', 'aviation militaire',
        'attaque armée', 'civils tués', 'frappe aérienne', 'frappes aériennes', 'frappe de drone', 'frappes de drones',
        'war', 'airstrike', 'airstrikes', 'air strike', 'air strikes', 'drone strike', 'drone strikes',
        'missile strike', 'missile strikes', 'shelling', 'troops', 'gun battle',
    ],
    'diplomatic_crisis': [
        'expulsion ambassadeur', 'rappel ambassadeur', 'rupture diplomatique',
        'crise diplomatique', 'tensions diplomatiques', 'ultimatum',
        'ambassador expelled', 'diplomatic row', 'severed ties',
    ],
    'sanctions_pressure': [
        'sanctions', 'embargo', 'gel avoirs', 'restrictions commerciales',
        'liste noire', 'mesures punitives', 'rétorsion', 'guerre commerciale', 'guerre tarifaire',
        'asset freeze', 'trade ban', 'blacklist', 'trade war', 'tariff war',
    ],
    'social_unrest': [
        'manifestation', 'manifestations', 'manifestants', 'émeute', 'émeutes', 'grève générale', 'protestation',
        'révolte', 'soulèvement', 'troubles', 'violences', 'violences urbaines', 'couvre-feu',
        'protest', 'protests', 'protesters', 'riot', 'riots', 'unrest', 'uprising', 'curfew', 'general strike',
        'on strike', 'strike action', 'walkout',
    ],
    # « crash » et « effondrement » seuls n'en sont pas (décision de l'auteur du 29/11/2026, addendum 124) : sur 60
    # articles des 14 jours typés par l'un d'eux seul, 4 parlaient d'un marché ; les autres, d'accidents de la route ou
    # d'avion, de sport, d'un immeuble effondré, d'un sens figuré (« visa numbers crash ») ; et 15 des 18 événements des
    # 30 jours étaient des faits divers. Ils ne comptent que dans une expression de marché.
    'market_shock': [
        'krach', 'chute bourse', 'crise financière', 'défaut souverain', 'dévaluation', 'faillite bancaire',
        'crash boursier', 'crash des marchés', 'crash du marché', 'crash de la bourse', 'effondrement des marchés',
        'effondrement du marché', 'effondrement de la bourse', 'effondrement des bourses', 'effondrement boursier',
        'effondrement des cours', 'effondrement de la monnaie', 'effondrement de la devise',
        'market crash', 'market crashes', 'stock market crash', 'stock market crashes', 'stock crash', 'stocks crash',
        'shares crash', 'share price crash', 'bank crash', 'bank collapse', 'currency crash', 'bond market crash',
        'price crash', 'prices crash', 'market collapse', 'sovereign default', 'bank failure',
    ],
    'energy_crisis': [
        'coupure gaz', 'rupture approvisionnement', 'pénurie énergie',
        'pipeline coupé', 'prix pétrole', 'crise énergétique',
        'gas cut', 'energy shortage', 'pipeline disruption', 'oil spike',
    ],
    # Crise politique (décision de l'auteur du 27/10/2026, constat de l'élection brésilienne) : le pouvoir lui-même est
    # contesté ou renversé. « Coup » seul n'y est pas (« coup de pouce »), ni l'état d'urgence (catastrophes naturelles).
    'political_crisis': [
        'fraude électorale', 'élection truquée', 'élections truquées', 'résultats contestés', 'conteste les résultats',
        'contestent les résultats', 'contestation des résultats', 'refuse de reconnaître sa défaite',
        'refuse de reconnaître les résultats', "coup d'État", "tentative de coup d'État", 'putsch', 'loi martiale',
        'crise constitutionnelle', 'crise politique', 'destitution', 'procédure de destitution',
        'electoral fraud', 'election fraud', 'vote rigging', 'rigged election', 'rigged elections', 'stolen election',
        'contested election', 'disputed election', 'disputed result', 'disputed results', 'refuses to concede',
        'refused to concede', 'coup attempt', 'military coup', 'staged a coup', "coup d'etat", 'martial law',
        'constitutional crisis', 'political crisis', 'impeachment', 'was rigged',
        'fraude eleitoral', 'eleição fraudada', 'golpe de estado', 'fraude electoral', 'wahlbetrug', 'staatsstreich',
        'kriegsrecht',
    ],
    # Élection : un rendez-vous daté, sans direction (règle des rendez-vous, décision C de l'auteur du 25/10/2026)
    'election': [
        # « élection » seule : le validateur écarte les élections internes (entreprise, club, parlement)
        'élection', 'élections', 'election', 'elections', 'élection présidentielle',
        'élections présidentielles', 'présidentielle', 'élections législatives',
        'élection législative', 'législatives', 'élections générales', 'second tour', 'référendum', 'scrutin',
        'bureaux de vote', 'presidential election', 'presidential elections', 'general election', 'general elections',
        'parliamentary election', 'parliamentary elections', 'legislative elections', 'presidential runoff',
        'runoff election', 'runoff vote',     # « runoff » seul : le ruissellement agricole
        'referendum', 'polls close', 'polls open', 'election day', 'votes today', 'goes to the polls',
        'eleição presidencial', 'eleições', 'segundo turno', 'elecciones', 'segunda vuelta', 'präsidentschaftswahl',
        'stichwahl', 'parlamentswahl',
    ],
}

# Termes faibles de conflit : ils ne disent un conflit qu'avec un acteur armé dans le même article. Seuls, ils
# captaient les faits divers (fusillade de Trappes : « un mort et quatre blessés »), la cybercriminalité (« une
# cyberattaque frappe ») et les métaphores (« EA… killed a legendary studio ») : relevé du 23/10/2026.
_CONFLICT_WEAK = [
    'frappe', 'frappes', 'combat', 'escalade', 'assaut', 'missile', 'missiles', 'chars', 'tirs', 'blessés', 'morts',
    'tués', 'assault', 'killed', 'wounded', 'attack', 'attacks', 'attaque', 'attaques',
    # Formes manquantes des mêmes verbes (addendum 132) : « Militants attacked a village », « Rebels kill 12 » n'étaient
    # pas lus ; elles restent faibles (un acteur armé est exigé). « attaqué(s) » se lisait déjà : sans accent, c'est
    # « attaque(s) »
    'kill', 'kills', 'killing', 'killings', 'attacked', 'attacking', 'tué', 'tuée', 'tuées', 'attaquée', 'attaquées',
]
_ARMED_ACTORS = [
    'armée', 'armées', 'army', 'soldat', 'soldats', 'soldier', 'soldiers', 'militaire', 'militaires', 'military',
    'militant', 'militants', 'milice', 'milices', 'militia', 'militias', 'rebelle', 'rebelles', 'rebel', 'rebels',
    'insurgés', 'insurgents', 'djihadiste', 'djihadistes', 'jihadist', 'jihadists', 'terroriste', 'terroristes',
    'terrorist', 'terrorists', 'paramilitaire', 'paramilitaires', 'paramilitary', 'forces armées', 'armed forces',
    'groupe armé', 'groupes armés', 'armed group', 'armed groups', 'drone', 'drones', 'hamas', 'hezbollah', 'houthis',
    'houthi', 'tsahal', 'idf', 'wagner', 'taliban', 'talibans', 'al shabaab', 'shebab', 'fano', 'tplf', 'flpt',
]

# Expressions retirées du texte avant de chercher un type : une « guerre commerciale » n'est pas une guerre (relevé du
# 22/10/2026 : l'histoire « conflit en Chine » venait de la gouvernance mondiale, des robots, des véhicules électriques),
# une frappe aérienne n'est pas une grève.
_NOT_A_WAR = [
    'kill switch', 'kill switches',                       # un dispositif de coupure (mesure du 01/12/2026, addendum 132)
    'trade war', 'trade wars', 'price war', 'tariff war', 'currency war', 'war of words', 'culture war', 'robot wars',
    'star wars', 'war room', 'guerre commerciale', 'guerre des prix', 'guerre tarifaire', 'guerre des monnaies',
    'guerre des mots', 'guerre culturelle',
    # Une menace n'est pas un acte (décision de l'auteur du 26/11/2026, addendum 118) : « un signal faible de possible
    # évolution, mais pas d'acte » ; la menace reste un ressort du champ diplomatique
    'threat of attack', 'threat of attacks', 'threat of strikes', 'threat of war', 'threat of invasion',
    'risk of attack', 'risk of attacks', 'risk of strikes', 'risk of war', 'threatened to attack', 'threatens to attack',
    'threatening to attack', "menace d'attaque", "menace d'attaques", "menaces d'attaques", 'menace de frappes',
    'menace de guerre', "menace d'invasion", "risque d'attaque", "risque d'attaques", 'risque de guerre',
    # Une guerre passée n'est pas un acte d'aujourd'hui (mesure du 27/11/2026, addendum 119 ; à valider) : les
    # commémorations du 11-Novembre, une émission d'histoire, un film formaient des « conflits en France » une fois
    # situés par le registre des lieux ; comme « холодная война » et « до войны » en russe
    'première guerre mondiale', 'seconde guerre mondiale', 'deuxième guerre mondiale', 'grande guerre',
    'guerre de 14-18', 'guerre de 1914-1918', 'guerre de 39-45', 'guerre de 1939-1945', 'guerre froide',
    "guerre d'algérie", "guerre d'indochine", 'guerre du vietnam', 'world war i', 'world war ii', 'world war one',
    'world war two', 'world war 1', 'world war 2', 'first world war', 'second world war', 'great war', 'cold war',
    'vietnam war', 'korean war', 'wwi', 'wwii', 'ww1', 'ww2',
]
_NOT_A_STRIKE = ['air strike', 'air strikes', 'airstrike', 'airstrikes', 'drone strike', 'drone strikes',
                 'missile strike', 'missile strikes', 'strike on', 'strikes on']
_EXCLUSIONS = {'conflict_escalation': _NOT_A_WAR, 'social_unrest': _NOT_A_STRIKE}


# Russe (décisions de l'auteur du 23/11/2026, addendum 115) : mots écrits à leur forme de base, comparés aux formes de
# base des mots de l'article (`russian.lemmatize`, pymorphy3) ; « ударов », « ударами » sont « удар ». Ils ne comptent que
# dans un article russe (KEYWORD_LANGUAGES). Listes à valider sur des articles réels (titre et 200 premiers caractères du
# corps, décision de l'auteur) avant le déploiement.
RU_EVENT_PATTERNS = {
    'conflict_escalation': [
        # « война » seul est un terme faible en russe (décision du 23/11/2026, addendum 116) : la presse russe l'emploie
        # surtout dans la rhétorique (« заявление о войне », « объявление войны » entre guillemets)
        'боевые действия', 'обстрел', 'артобстрел', 'артиллерийский обстрел', 'ракетный обстрел',
        'бомбардировка', 'авиаудар', 'авиаудары', 'ракетный удар', 'удар беспилотника', 'атака беспилотника',
        'атака дронов', 'вторжение', 'погибли мирные жители',
    ],
    'diplomatic_crisis': [
        'высылка посла', 'отзыв посла', 'отозвать посла', 'выслать посла', 'разрыв дипломатических отношений',
        'дипломатический кризис', 'персона нон грата',     # « ультиматум » : presque toujours figuré (validation)
    ],
    'sanctions_pressure': [
        'санкция', 'санкции', 'эмбарго', 'заморозка активов', 'черный список', 'торговая война', 'тарифная война',
    ],
    'social_unrest': [
        'протест', 'протесты', 'акция протеста', 'протестующие', 'беспорядки', 'массовые беспорядки', 'забастовка',
        'всеобщая забастовка', 'комендантский час', 'демонстранты',
    ],
    'market_shock': [
        'обвал рынка', 'обвал биржи', 'обвал рубля', 'дефолт', 'девальвация', 'банкротство банка',
        # « крах », « финансовый кризис » : figurés (« крах Британии », « крах Голливуда »), retirés après validation
    ],
    'energy_crisis': [
        'энергетический кризис', 'прекращение поставок газа', 'перебои с поставками газа', 'дефицит топлива',
        'скачок цен на нефть',
    ],
    'political_crisis': [
        'государственный переворот', 'военный переворот', 'попытка переворота', 'военное положение', 'импичмент',
        'политический кризис', 'конституционный кризис', 'фальсификация выборов',
    ],
    'election': [
        'выборы', 'президентские выборы', 'парламентские выборы', 'второй тур выборов', 'референдум',
        'избирательный участок',                            # « второй тур » seul : un tournoi (tennis)
    ],
}
RU_CONFLICT_WEAK = ['война', 'удар', 'атака', 'нападение', 'бой', 'наступление', 'теракт', 'взрыв', 'погибнуть', 'убить',
                    'ранить', 'ракета', 'штурм']
RU_ARMED_ACTORS = ['армия', 'войска', 'военный', 'военные', 'солдат', 'военнослужащий', 'боевик', 'боевики',
                   'повстанцы', 'террорист', 'террористы', 'джихадист', 'ВСУ', 'ЦАХАЛ', 'ХАМАС', 'Хезболла', 'хуситы',
                   'беспилотник', 'дрон', 'ополченцы', 'группировка', 'Талибан']
RU_NOT_A_WAR = ['торговая война', 'ценовая война', 'тарифная война', 'информационная война', 'холодная война',
                'война слов',
                # « война » comme repère de temps, pas comme fait (validation du 23/11/2026)
                'до войны', 'после войны', 'с начала войны', 'после начала войны', 'начало войны',
                # une menace n'est pas un acte (addendum 118) : « предупредили компании… о риске атак » ; tous les cas
                # du nom, dont la forme de base varie (« о риске » donne « риска »)
                ] + [f'{threat} {target}' for threat in ('риск', 'риска', 'риску', 'риском', 'риске', 'угроза', 'угрозы',
                                                         'угрозе', 'угрозу', 'угрозой')
                     for target in ('атак', 'атаки', 'удара', 'ударов', 'нападения', 'войны')]
# « протест » est aussi la protestation diplomatique (« МИД выразил протест Финляндии ») : pas une manifestation
RU_NOT_UNREST = ['выразить протест', 'заявить протест', 'решительный протест', 'нота протеста', 'заявлен протест']
RU_EXERCISE = ['учения', 'военные учения', 'маневры', 'симуляция']
RU_ACCIDENT = ['авария', 'крушение', 'разбиться', 'столкновение поездов', 'катастрофа самолета', 'катастрофа вертолета']
RU_SHOT_DOWN = ['сбить', 'сбитый', 'перехватить', 'перехвачен']
RU_PLOT = ['заговор', 'предотвратить теракт', 'предотвратить', 'планировать теракт', 'готовить теракт']


# Acteur armé désigné par un État (décisions de l'auteur du 24/11/2026, addendum 116) : un adjectif national juste devant
# un nom d'attaque (« украинских ударов », « российская атака »), un nom de pays ou de capitale juste devant un verbe
# d'attaque (« Украина атаковала », « Россия нанесла удар ») disent l'action armée d'un État ; ils comptent comme acteur
# armé. Pas dans un article de sport (« удар по воротам », « атака сборной ») : la règle ne joue pas s'il y a un mot du
# sport (remarque de l'auteur). Ces mots désignent l'attaquant, pas le lieu (`omega_zones._attacker`).
RU_ATTACK_WORDS = russian.ATTACK_NOUNS
RU_SPORT = ['матч', 'турнир', 'чемпионат', 'сборная', 'футбол', 'хоккей', 'теннис', 'баскетбол', 'волейбол', 'гол',
            'ворота', 'тренер', 'поединок', 'боксер', 'олимпиада', 'лига', 'нападающий', 'полузащитник', 'клуб',
            'плей-офф', 'полуфинал', 'финал', 'спортсмен', 'соревнование', 'шахматист', 'болельщик', 'стадион']
_RU_STATE = {}


# Une mort ne suffit pas (décision de l'auteur du 26/11/2026, addendum 118) : dans la voie faible, « погибнуть », « убить »,
# « ранить » et un acteur armé exigent aussi un mot d'attaque (« Ветеран ВСУ погиб… после пожара при зарядке протеза »,
# « Полковник ВСУ… умер в Киеве, причины неизвестны » faisaient des conflits)
RU_DEATH_WORDS = ['погибнуть', 'убить', 'ранить']
# Mots d'attaque qui accompagnent une mort, en plus des termes faibles (mesure du 26/11/2026 : « при падении обломков
# БПЛА », « атаковали … из артиллерии », « сбито 104 беспилотника », « ранен FPV-дроном » perdaient un conflit réel)
RU_ATTACK_EVIDENCE = ['обломок', 'сбить', 'сбитый', 'атаковать', 'обстрелять', 'обстреливать', 'обстрел', 'налет',
                      'артиллерия', 'беспилотник', 'дрон', 'БПЛА', 'снаряд', 'мина', 'бомба', 'бомбардировка']


def _ru_deaths() -> set:
    if 'deaths' not in _RU_STATE:
        _RU_STATE['deaths'] = {_kw_key(w) for w in RU_DEATH_WORDS}
        _RU_STATE['evidence'] = _compile(RU_ATTACK_EVIDENCE)
    return _RU_STATE['deaths']


def _alternation(words) -> str:
    return '|'.join(map(re.escape, sorted(set(words), key=len, reverse=True)))


def _national_attack(text: str, words: list, title: str) -> set:
    """Acteurs armés désignés par un État, dans un texte russe à ses formes de base (`text`, dont `words` sont les mots
    selon `russian.tokens`) : adjectif national devant un nom d'attaque ; pays ou capitale pouvant être sujet devant un
    verbe d'attaque conjugué (`russian.attacker_role` : ni « с Россией ударит », ni « пригрозил ударить »). Aucun si le
    titre (`title`, à ses formes de base) parle de sport : un mot du sport dans le corps écartait des frappes réelles
    (« Футболисты «Локомотива» ехали в поезде, попавшем под удар ВСУ », mesure du 24/11/2026)."""
    if 'adjectives' not in _RU_STATE:
        try:
            from Flask.lib.russian_places import RU_PLACES
            from Flask.lib.russian_places import RU_ISO
        except Exception as e:
            logger.warning('[EVENT_DETECTOR] lieux russes illisibles : %s', e)
            RU_PLACES, RU_ISO = {}, {}
        adjectives = [k for k, v in RU_PLACES.items() if v[0] == 'cc' and v[3] and k.endswith('кии')]
        # États : pays et capitales ; une localité ou un oblast (`RU_ISO`) est une cible, pas un acteur (addendum 117)
        states = [k for k, v in RU_PLACES.items() if v[0] == 'cc' and not v[3] and k not in RU_ISO]
        nouns = [_kw_key(w) for w in russian.ATTACK_NOUNS]
        _RU_STATE['adjectives'] = (re.compile(rf'\b((?:{_alternation(adjectives)}) (?:{_alternation(nouns)}))\b')
                                   if adjectives else None)
        _RU_STATE['states'] = re.compile(rf'\b({_alternation(states)})\b') if states else None
        _RU_STATE['sport'] = _compile(RU_SPORT)
    if _RU_STATE['sport'].search(title):
        return set()
    found = set()
    if _RU_STATE['adjectives'] is not None:
        found |= {m.group(1) for m in _RU_STATE['adjectives'].finditer(text)}
    if _RU_STATE['states'] is not None:
        lemmas = ' '.join(w for w, _c, _r in words)
        for m in _RU_STATE['states'].finditer(lemmas):
            start = lemmas[:m.start()].count(' ')
            end = start + len(m.group(1).split())
            if russian.attacker_role(words, start, end):
                found.add(' '.join(w for w, _c, _r in words[start:end + 1]))
    return found


def _kw_key(phrase: str) -> str:
    """Forme comparée d'un mot-clé : normalisé (`_norm`) ; un mot russe, à sa forme de base (`russian.lemmatize`)."""
    from Flask.lib.omega_zones import _norm
    if russian.has_cyrillic(phrase) and russian.available():
        return russian.lemmatize(phrase)[0]
    return _norm(phrase)


def _compile(phrases):
    """Motif de mots entiers, accents et casse ignorés (« war » n'est pas dans « software », « mali » pas dans
    « somalie »), l'expression la plus longue d'abord."""
    keys = sorted({_kw_key(p) for p in phrases if _kw_key(p)}, key=len, reverse=True)
    return re.compile(r'\b(' + '|'.join(re.escape(k) for k in keys) + r')\b')


for _etype, _words in RU_EVENT_PATTERNS.items():
    _EVENT_PATTERNS[_etype] = _EVENT_PATTERNS[_etype] + _words
_CONFLICT_WEAK = _CONFLICT_WEAK + RU_CONFLICT_WEAK
_ARMED_ACTORS = _ARMED_ACTORS + RU_ARMED_ACTORS
_NOT_A_WAR = _NOT_A_WAR + RU_NOT_A_WAR
_EXCLUSIONS['conflict_escalation'] = _NOT_A_WAR
_EXCLUSIONS['social_unrest'] = _EXCLUSIONS['social_unrest'] + RU_NOT_UNREST


_PATTERNS = {etype: _compile(words) for etype, words in _EVENT_PATTERNS.items()}
_EXCLUDE = {etype: _compile(words) for etype, words in _EXCLUSIONS.items()}
_WEAK = {'conflict_escalation': _compile(_CONFLICT_WEAK)}
_ACTORS = _compile(_ARMED_ACTORS)


# « war on offshore wind », « war on woke » : figurés ; « war on terror » reste un conflit
_FIGURATIVE_WAR = re.compile(r'\bwar on (?!terror\b|terrorism\b)\w+')

# Choc de marché redouté, parié ou mis en garde (décision de l'auteur du 29/11/2026, addendum 126) : « n'est pas un choc
# de marché, mais un potentiel précurseur de choc », que le système surveille par les signaux faibles. Comme la menace
# d'une attaque (addendum 118), l'expression de marché qu'un mot d'anticipation gouverne est retirée avant de chercher le
# choc : « making a lonely bet on a 40% stock-market crash », « terrified of a market crash », « repousser une crise
# financière » (relevé après déploiement du 29/11/2026 : 4 des 19 articles typés). Le mot d'anticipation doit précéder
# l'expression, séparé d'elle par trois mots de liaison au plus (« bet on a 40 », pas « fear more losses after », qui
# rapporte un krach advenu), ou la suivre (« crash fears », « krach annoncé »). `anticipated_market_shocks` rend ces
# expressions pour la mesure des signaux faibles.
_ANTICIPATION_BEFORE = [
    'risk', 'risks', 'fear', 'fears', 'feared', 'fearing', 'bet', 'bets', 'betting', 'wager', 'wagers', 'warn', 'warns',
    'warned', 'warning', 'warnings', 'brace', 'braces', 'bracing', 'prepare', 'prepares', 'preparing', 'terrified',
    'scared', 'worried', 'worry', 'worries', 'afraid', 'predict', 'predicts', 'predicted', 'predicting', 'forecast',
    'forecasts', 'forecasting', 'expect', 'expects', 'expecting', 'odds', 'chance', 'chances', 'threat', 'threatens',
    'spectre', 'specter', 'prospect', 'possibility', 'avoid', 'avoids', 'avert', 'averts', 'averting', 'prevent',
    'prevents', 'preventing', 'could', 'might', 'may', 'would', 'looming',
    'risque', 'risques', 'crainte', 'craintes', 'craindre', 'craint', 'craignent', 'peur', 'peurs', 'redoute',
    'redoutent', 'redouter', 'pari', 'parie', 'parient', 'parier', 'menace', 'menaces', 'spectre', 'perspective',
    'alerte', 'alertent', 'avertit', 'avertissent', 'prévient', 'préviennent', 'prédit', 'prédisent', 'prévoit',
    'prévoient', 'anticipe', 'anticipent', 'éviter', 'évite', 'évitent', 'repousser', 'repousse', 'empêcher', 'conjurer',
    'pourrait', 'pourraient', 'hypothèse', 'scénario']
_ANTICIPATION_LINKS = [
    'of', 'on', 'for', 'about', 'against', 'that', 'to', 'a', 'an', 'the', 'another', 'new', 'next', 'big', 'major',
    'possible', 'potential', 'coming', 'imminent', 'sudden', 'global', 'full', 'blown', 'massive', 'huge', 'trigger',
    'cause', 'see', 'be', 'face', 'suffer', 'us',
    'de', 'd', 'du', 'des', 'contre', 'sur', 'un', 'une', 'le', 'la', 'l', 'nouveau', 'nouvelle', 'prochain', 'prochaine',
    'éventuel', 'éventuelle', 'grand', 'gros', 'véritable', 'provoquer', 'déclencher', 'connaître', 'subir', 'vers', 'à',
    'au']
_ANTICIPATION_AFTER = [
    'fears', 'fear', 'risk', 'risks', 'warning', 'warnings', 'looms', 'looming', 'ahead', 'odds', 'scenario',
    'prediction', 'predictions', 'annoncé', 'annoncée', 'redouté', 'redoutée', 'à venir', 'imminent', 'imminente',
    'possible', 'probable', 'guette', 'se profile']


def _anticipation_pattern():
    def alt(words):
        return '|'.join(re.escape(k) for k in sorted({_kw_key(w) for w in words}, key=len, reverse=True))
    phrases = alt(w for w in _EVENT_PATTERNS['market_shock'] if not russian.has_cyrillic(w))
    return re.compile(rf'\b(?:{alt(_ANTICIPATION_BEFORE)})(?: (?:{alt(_ANTICIPATION_LINKS)}|\d+)){{0,3}} ({phrases})\b'
                      rf'|\b({phrases}) (?:{alt(_ANTICIPATION_AFTER)})\b')


_ANTICIPATED_SHOCK = _anticipation_pattern()


def anticipated_market_shocks(normalized_text: str) -> list:
    """Expressions de marché que l'article redoute, parie ou annonce (« bet on a 40% stock market crash ») : un
    précurseur, pas un choc (addendum 126)."""
    return sorted({m.group(1) or m.group(2) for m in _ANTICIPATED_SHOCK.finditer(normalized_text)})
# Accidents et complots (décisions de l'auteur du 23/11/2026, addendum 114) : un conflit lu seulement par un terme faible
# et un acteur armé (« soldiers killed ») n'en est pas un quand l'article rapporte un accident (« killed in helicopter
# crash ») ou un projet d'attaque, déjoué, jugé ou annoncé (« plot », « complot », « foiled ») : le mot n'est pas l'acte.
# Relevé du serveur (30 jours, 6 477 articles lus comme conflit) : 67 cas, presque tous justes (avions et hélicoptères
# militaires tombés, train en Espagne ; inculpations de RAF Fairford, attentats « déjoués » du FSB). Un appareil abattu,
# intercepté ou touché n'est pas un accident (« missile crashes in Ukraine », pertes d'avions de guerre). Perte acceptée
# (règle 8) : « Iran Denies 'Dirty Bomb' Plot, Continues Attacking Neighbors with Drones » ; ces attaques sont rapportées
# ailleurs avec des termes forts. Un terme fort (frappe aérienne, bombardement, guerre) garde le conflit. « foils »,
# « foiling » : relevé en production du 27/11/2026 (« What is known about FSB foiling terrorist attack ») ; pas
# « thwarts » : « Bahrain thwarts drone attack » rapporte une attaque interceptée (mesure du 27/11/2026).
_ACCIDENT = _compile(['accident', 'accidents', 'crash', 'crashes', 'crashed', 'collision', 'collided', 'mishap',
                      'derailed', 'derailment', 'capsized', 'déraillement', "s'écrase", "s'est écrasé",
                      "s'est écrasée", 'chavire', 'chaviré'] + RU_ACCIDENT)
_SHOT_DOWN = _compile(['shot down', 'downed', 'abattu', 'abattue', 'abattus', 'abattues', 'intercepted', 'intercepté',
                       'interceptée', 'interceptés', 'hit by', 'struck by', 'touché par', 'touchée par'] + RU_SHOT_DOWN)
# Affaires judiciaires (décision de l'auteur du 01/12/2026, addendum 132) : un procès, une peine, une exécution
# repoussée rapportent un acte passé ou une procédure, pas un acte armé. Mesure du 01/12/2026 (76 874 articles des 14
# jours) : avec les verbes faibles ajoutés, 11 articles sur l'exécution repoussée du tireur de Fort Hood (« killing »
# dans le rappel des faits de 2009), « Syria jails soldiers over medic's killing », « Israel to seek death penalty »,
# « une décision susceptible d'être attaquée » (au sens juridique) devenaient des conflits. « execution » seul n'y est
# pas : l'exécution d'otages ou de civils est un acte
_JUDICIAL = _compile(['judge', 'judges', 'court', 'courts', 'court-martial', 'trial', 'trials', 'sentenced', 'sentencing',
                      'convicted', 'conviction', 'jailed', 'jails', 'acquitted', 'verdict', 'indicted', 'lawsuit',
                      'lawsuits', 'sues', 'sued', 'death penalty', 'death sentence', 'death row', 'firing squad',
                      'juge', 'juges', 'tribunal', 'tribunaux', 'procès', 'condamné', 'condamnée', 'condamnés',
                      'condamnées', 'condamnation', 'peine de mort', "peloton d'exécution", "cour d'assises",
                      "cour d'appel", 'rapporteur public', "conseil d'état", 'mis en examen', 'inculpé', 'inculpés',
                      'acquitté'])
_PLOT = _compile(['complot', 'complots', 'déjoué', 'déjouée', 'déjoués', "projet d'attentat", 'projetait', 'plot',
                  'plots', 'plotting', 'plotted', 'foiled', 'foils', 'foiling', 'thwarted', 'conspiracy', 'planning an attack',
                  'planned attack', 'accused of planning', 'suspected of planning'] + RU_PLOT)


def not_an_act(normalized_text: str) -> bool:
    """Accident (sans appareil abattu ni intercepté), projet d'attaque (addendum 114) ou affaire judiciaire (addendum
    132) : ce que rapporte l'article n'est pas un acte armé."""
    accident = bool(_ACCIDENT.search(normalized_text)) and not _SHOT_DOWN.search(normalized_text)
    return accident or bool(_PLOT.search(normalized_text)) or bool(_JUDICIAL.search(normalized_text))


# Élections qui ne sont pas un rendez-vous politique (décisions de l'auteur du 29/11/2026, addenda 124 et 125). Sur 60
# articles des 14 jours typés par le seul mot « élection(s) » : 4 concours de beauté (« Miss Tahiti 2026 »), 4 élections
# professionnelles ou administratives (élections HLM, bureau de vote électronique), 3 élections internes
# d'organisations internationales (OIAC, Francophonie). Elles ne comptent pas quand l'article n'a que ce mot ; un terme
# fort (présidentielle, législatives, référendum) garde l'élection. Organisations internationales nommées dans le titre :
# toutes, ONU, FMI et institutions de l'Union européenne comprises (addendum 125) ; le type « élection » est un
# rendez-vous national, et une élection interne prenait le pays d'un membre nommé (essai du 29/11/2026 : « UN Security
# Council election: Denmark, Greece win seats » formait une élection au Danemark). Les élections européennes des
# citoyens restent : des votes nationaux. En français, « Miss » ne nomme qu'un concours de beauté.
_ELECTION_AMBIGUOUS = frozenset(_kw_key(w) for w in ('élection', 'élections', 'election', 'elections'))
_BEAUTY = _compile(['miss universe', 'miss world', 'miss earth', 'miss international', 'miss america', 'miss usa',
                    'miss teen usa', 'miss grand international', 'beauty pageant', 'beauty pageants', 'beauty contest',
                    'beauty contests', 'beauty queen', 'concours de beauté', 'reine de beauté'])
_FRENCH_MISS = re.compile(r'\bmiss [a-z]')
_PROFESSIONAL_ELECTIONS = _compile([
    'élections professionnelles', 'élection professionnelle', 'représentants du personnel', 'représentant du personnel',
    'représentants des personnels', 'bureau de vote électronique', 'élections hlm', 'représentants des locataires',
    'comité social et économique', 'élections du cse', 'élections syndicales', 'élection syndicale',
    "chambre d'agriculture", "chambres d'agriculture", 'chambre de commerce', 'chambres de commerce',
    'élections ordinales', "conseil de l'ordre", 'union election', 'union elections', 'board election',
    'board elections'])
_INTERNAL_ORGANISATIONS = _compile([
    # ONU et ses organes (« UN » seul est l'article « un » en français : ses organes sont nommés)
    'united nations', 'nations unies', 'onu', 'security council', 'conseil de sécurité', 'un secretary-general',
    'un secretary general', 'secretary-general of the united nations', 'un general assembly',
    'international court of justice', 'cour internationale de justice', 'international criminal court',
    'cour pénale internationale', 'unhcr', 'unicef', 'undp', 'pnud', 'opcw', 'oiac',
    'organisation for the prohibition of chemical weapons', 'organization for the prohibition of chemical weapons',
    "organisation pour l'interdiction des armes chimiques", 'unesco', 'fao', 'food and agriculture organization', 'ilo',
    'oit', 'international labour organization', 'organisation internationale du travail', 'itu', 'uit',
    'international telecommunication union', 'wipo', 'ompi', 'icao', 'oaci', 'imo', 'international maritime organization',
    'universal postal union', 'union postale universelle', 'wmo', 'world meteorological organization',
    'world health organization', 'world health organisation', 'oms', 'organisation mondiale de la santé', 'iaea', 'aiea',
    'international atomic energy agency', "agence internationale de l'énergie atomique",
    # Institutions financières et commerciales
    'imf', 'fmi', 'international monetary fund', 'fonds monétaire international', 'world bank', 'banque mondiale',
    'bank for international settlements', 'banque des règlements internationaux', 'wto', 'omc',
    'world trade organization', 'organisation mondiale du commerce', 'opec', 'opep',
    # Organisations régionales et Union européenne
    'european parliament', 'parlement européen', 'european commission', 'commission européenne', 'european council',
    'conseil européen', 'eurogroup', 'eurogroupe', 'nato', 'otan', 'african union', 'union africaine', 'osce',
    'council of europe', "conseil de l'europe", 'asean', 'arab league', 'ligue arabe', 'francophonie', 'oif',
    'commonwealth', 'interpol',
    # Fédérations sportives internationales
    'fifa', 'uefa', 'ioc', 'cio', 'international olympic committee', 'comité international olympique'])
_CITIZENS_EUROPEAN = _compile(['élections européennes', 'élection européenne', 'european elections',
                               'european election', 'european parliament elections', 'european parliamentary elections',
                               'elections to the european parliament', 'élections au parlement européen'])


# « Midterms » : les élections de mi-mandat des États-Unis (décision de l'auteur du 29/11/2026, addendum 125 : « un terme
# très majoritairement utilisé par la presse mondiale »). Une élection lue par le seul mot « élection » prenait le lieu
# de l'action de l'article : « US strikes Iran's Qeshm Island ahead of midterm elections » formait des « élections
# législatives en Iran ». Sauf si l'article nomme un autre pays qui tient des élections de mi-mandat (Philippines,
# Mexique, Argentine) : le lieu reste alors celui de l'article.
_MIDTERMS = _compile(['midterm', 'midterms', 'mi-mandat'])
_OTHER_MIDTERM_COUNTRIES = frozenset({'PH', 'MX', 'AR'})


def midterms_place(hits, normalized_text: str, raw_text: str) -> Optional[str]:
    """Lieu d'une élection que l'article ne désigne que par « élection » et par « midterms » : les États-Unis ; None
    sinon (le lieu reste celui de l'article)."""
    if not hits or not set(hits) <= _ELECTION_AMBIGUOUS or not _MIDTERMS.search(normalized_text):
        return None
    from Flask.lib.omega_zones import countries_in, country_label
    if _OTHER_MIDTERM_COUNTRIES & set(countries_in(raw_text)):
        return None
    return country_label('US')


def not_an_election(normalized_title: str, normalized_text: str, lang=None) -> bool:
    """Concours de beauté, élection professionnelle ou élection interne d'une organisation internationale (addenda 124
    et 125) : l'article ne rapporte pas un rendez-vous politique national."""
    if _BEAUTY.search(normalized_text) or (lang == 'fr' and _FRENCH_MISS.search(normalized_text)):
        return True
    if _PROFESSIONAL_ELECTIONS.search(normalized_text):
        return True
    return bool(_INTERNAL_ORGANISATIONS.search(normalized_title)) and not _CITIZENS_EUROPEAN.search(normalized_text)


# Exercices et simulations : des termes forts (« nuclear air strike simulation ») sans combat
_EXERCISE = _compile(['simulation', 'simulations', 'exercise', 'exercises', 'drill', 'drills', 'exercice',
                      'exercices', 'manoeuvres', 'maneuvers', 'wargame', 'war game', 'war games'] + RU_EXERCISE)


# Langue des mots-clés (décision de l'auteur du 15/11/2026, addendum 113). Un mot ne compte que dans un article de sa
# langue : échantillon du serveur (20 000 articles sur 14 jours), les « conflits » allemands venaient tous de « war »
# (« était » : un défilé de lampions à Chemnitz, une fuite de l'AfD), l'italien « guerre » (« guerres ») était figuré, le
# russe « crash » un plantage d'ordinateur. Les mots des listes sont français ou anglais, sauf ceux-ci, ajoutés exprès.
# Langue incertaine ou non mesurée (détecteur absent, texte court) : tous les mots comptent, comme avant.
DEFAULT_KEYWORD_LANGUAGES = ('fr', 'en')
KEYWORD_LANGUAGES = {
    'fraude eleitoral': ('pt',), 'eleição fraudada': ('pt',), 'golpe de estado': ('pt', 'es'),
    'fraude electoral': ('es',), 'wahlbetrug': ('de',), 'staatsstreich': ('de',), 'kriegsrecht': ('de',),
    'eleição presidencial': ('pt',), 'eleições': ('pt',), 'segundo turno': ('pt',), 'elecciones': ('es',),
    'segunda vuelta': ('es',), 'präsidentschaftswahl': ('de',), 'stichwahl': ('de',), 'parlamentswahl': ('de',),
}


def _keyword_languages() -> dict:
    """Langue de chaque mot-clé, à sa forme comparée : les mots marqués, et tous les mots russes (addendum 115)."""
    out = {_kw_key(k): v for k, v in KEYWORD_LANGUAGES.items()}
    russian_words = [w for ws in RU_EVENT_PATTERNS.values() for w in ws] + RU_CONFLICT_WEAK + RU_ARMED_ACTORS
    out.update({_kw_key(w): ('ru',) for w in russian_words})
    return out


_KEYWORD_LANGS = _keyword_languages()


def speaks(word: str, lang) -> bool:
    """Le mot-clé (normalisé) compte-t-il dans un article de langue mesurée `lang` (None : incertaine) ?"""
    return lang is None or lang in _KEYWORD_LANGS.get(word, DEFAULT_KEYWORD_LANGUAGES)


def _hits(event_type: str, normalized_text: str, lang=None, russian_words: Optional[tuple] = None,
          normalized_title: Optional[str] = None) -> list:
    """Mots-clés du type trouvés dans le texte normalisé, après retrait des expressions qui n'en relèvent pas. Pour
    un conflit : un terme fort, ou un terme faible accompagné d'un acteur armé ; ni guerre figurée, ni exercice. `lang` :
    langue mesurée de l'article ; un mot d'une autre langue ne compte pas (`speaks`). `russian_words` : pour un article
    russe, (mots de l'article selon `russian.tokens`, titre à ses formes de base), qui permettent de lire l'acteur armé
    désigné par un État (`_national_attack`). `normalized_title` : titre normalisé, où une élection lue par le seul mot
    « élection » se révèle celle d'une organisation internationale (`not_an_election`)."""
    text = normalized_text
    if event_type in _EXCLUDE:
        text = _EXCLUDE[event_type].sub(' ', text)
    if event_type == 'market_shock':
        text = _ANTICIPATED_SHOCK.sub(' ', text)       # un krach redouté est un précurseur, pas un choc (addendum 126)
    if event_type == 'conflict_escalation':
        text = _FIGURATIVE_WAR.sub(' ', text)
        if _EXERCISE.search(text):
            return []                               # un exercice n'est pas un combat
    hits = {m.group(1) for m in _PATTERNS[event_type].finditer(text) if speaks(m.group(1), lang)}
    if (event_type == 'election' and hits and hits <= _ELECTION_AMBIGUOUS
            and not_an_election(normalized_title or '', text, lang)):
        return []                                   # Miss, élection professionnelle, organisation (addendum 124)
    if event_type == 'conflict_escalation' and not hits and not_an_act(text):
        return []                                   # accident ou complot, sans terme fort (addendum 114)
    if event_type in _WEAK:
        actors = {m.group(1) for m in _ACTORS.finditer(text) if speaks(m.group(1), lang)}
        weak = {m.group(1) for m in _WEAK[event_type].finditer(text) if speaks(m.group(1), lang)}
        if (lang == 'ru' and event_type == 'conflict_escalation' and weak and weak <= _ru_deaths()
                and not _RU_STATE['evidence'].search(text)):
            weak = set()            # une mort sans mot d'attaque (« погиб после пожара ») : pas un acte (addendum 118)
        if lang == 'ru' and event_type == 'conflict_escalation' and russian_words is not None:
            # « украинских ударов », « Украина атаковала » : l'acteur et l'acte à la fois (addendum 116) ; un verbe
            # d'attaque ne compte que conjugué au passé ou au présent, après son sujet (pas « пригрозил ударить »)
            state = _national_attack(text, *russian_words)
            actors |= state
            weak |= state
        if weak and actors:
            hits |= weak | actors
    return sorted(hits)


# Apaisement conclu (décisions de l'auteur du 14/11/2026, addendum 111) : un cessez-le-feu, une trêve ou un accord de paix
# conclus, des sanctions levées ne sont ni une escalade, ni une pression, ni une crise. Constat du 14/11/2026 sur 30 jours
# du serveur : 86 articles sur 2 870 portaient un mot d'apaisement dans des histoires de conflit, de sanctions ou de crise
# diplomatique, et un tel article y poussait dans le sens de l'escalade (« Ukraine and Russia agree ceasefire » : conflit
# en Ukraine). Mais le mot ne fait pas l'acte : sur quinze exemples relevés, environ cinq rapportaient un apaisement réel ;
# les autres, des violences « depuis le cessez-le-feu », un échec, un démenti, des pourparlers, un scénario, une
# métaphore. Seul un acte conclu, sans marque d'hypothèse, de rupture, de négation, d'intention ou de violence, est retenu
# (règle 8 : sinon,
# l'article reste lu comme aujourd'hui). Un tel article ne nourrit aucune histoire de ces trois types ; l'histoire en cours
# s'éteint par son silence (demi-vie de 7 jours). La désescalade ne pousse pas encore en sens inverse (option B) : elle
# demande son propre protocole.
_CALM_TYPES = ('conflict_escalation', 'sanctions_pressure', 'diplomatic_crisis')
_CALM_NOUNS = _compile(['cessez-le-feu', 'cessez le feu', 'trêve', 'armistice', 'ceasefire', 'cease-fire', 'cease fire',
                        'truce', 'accord de paix', 'traité de paix', 'peace deal', 'peace agreement', 'peace accord',
                        'peace treaty'])
_CALM_ACTS = _compile([
    'agree', 'agrees', 'agreed', 'reach', 'reaches', 'reached', 'sign', 'signs', 'signed', 'broker', 'brokers',
    'brokered', 'secure', 'secures', 'secured', 'announce', 'announces', 'announced', 'declare', 'declares', 'declared',
    'take effect', 'takes effect', 'took effect', 'comes into force', 'came into force', 'in force', 'holds', 'held',
    'holding', 'begins', 'began', 'accept', 'accepts', 'accepted', 'seal', 'seals', 'sealed', 'clinch', 'clinches',
    'clinched', 'conclu', 'conclue', 'conclus', 'conclut', 'concluent', 'signé', 'signée', 'signés', 'signent',
    'obtenu', 'obtenue', 'obtiennent', 'annoncé', 'annoncée', 'entre en vigueur', 'entré en vigueur', 'en vigueur',
    'accepté', 'acceptée', 'acceptent', 'instauré', 'instaurée', 'décrété', 'décrétée', 'respecté', 'respectée', 'tient',
    'proclamé', 'proclamée', 'scellé', 'scellée'])
_SANCTIONS_LIFTED = _compile(['lève les sanctions', 'lèvent les sanctions', 'levée des sanctions', 'allègement des sanctions',
                              'lifts sanctions', 'lift sanctions', 'lifted sanctions', 'eases sanctions',
                              'eased sanctions', 'sanctions lifted', 'sanctions are lifted', 'sanctions were lifted'])
_NOT_CALM = _compile([
    'since', 'depuis', 'despite', 'malgré', 'even after', 'même après', 'violation', 'violations', 'violated', 'violates',
    'violate', 'viole', 'violée', 'violé', 'rompu', 'rompue', 'rompt', 'broken', 'breaks', 'broke', 'collapse',
    'collapses', 'collapsed', 'effondrement', 'échec', 'failure', 'fails', 'failed', 'denies', 'denied', 'dément',
    'démenti', 'refuse', 'refuses', 'refused', 'rejects', 'rejected', 'rejette', 'scenario', 'scenarios', 'scénario',
    'scénarios', 'could', 'might', 'would', 'pourrait', 'pourraient', 'hope', 'hopes', 'espoir', 'espoirs', 'talks',
    'pourparlers', 'négociations', 'negotiations', 'proposal', 'proposes', 'proposed', 'propose', 'draft', 'projet',
    'opinion', 'tribune', 'killed', 'tués', 'morts', 'dead', 'suspend', 'suspends', 'suspended', 'suspendu',
    'fin de la trêve', 'ends truce', 'threat', 'threatens', 'menace', 'menacent', 'calls for', 'urges', 'appelle',
    'pas de', 'no ceasefire', 'no truce', 'without',
    # Négation et intention (mesure du serveur du 14/11/2026 : « US not lifting sanctions », « Trump Considers Lifting
    # Sanctions », « US looking at lifting sanctions » étaient lus comme des levées)
    'not', 'pas', 'considers', 'considering', 'considered', 'looking at', 'weighs', 'weighing', 'mulls', 'mulling',
    'plans', 'planning', 'envisage', 'envisagent', 'étudie', 'possible', 'possibles'])


def concluded_calm(title: str) -> bool:
    """Le titre rapporte-t-il un apaisement conclu (cessez-le-feu, trêve ou accord de paix conclus, sanctions levées),
    sans marque d'hypothèse, de rupture, de négociation ni de violence ? Le titre seul : c'est lui qui affirme le fait."""
    from Flask.lib.omega_zones import _norm
    text = _norm(title)
    if not text or _NOT_CALM.search(text):
        return False
    if _SANCTIONS_LIFTED.search(text):
        return True
    return bool(_CALM_NOUNS.search(text) and _CALM_ACTS.search(text))


# Seuils de confidence selon le nombre de sources indépendantes (pas d'articles : addendum 76, événement 8562, dix
# articles d'un même magazine d'opinion comptés comme dix rédactions)
MAX_STORY_CONFIDENCE = 0.75   # ce que six rédactions établissent ; plafond d'une histoire, à vie (addendum 77)


def _confidence_from_count(n: int) -> float:
    if n >= 6: return MAX_STORY_CONFIDENCE
    if n >= 4: return 0.65
    if n >= 2: return 0.55
    return 0.40


# ── Sources indépendantes et fraîcheur (addendum 76) ─────────────────────────────────────────────────────────────────
# Événement 8562 du 04/11/2026 (« Contestation des résultats électoraux par Trump ») : dix articles d'un seul flux
# (newrepublic.com), publiés du 29/10 au 03/11 avant le scrutin, ingérés en 46 secondes le 04/11 à 06:28, comptés
# comme dix preuves fraîches (confiance 0,7). Il orientait 33 actifs américains à la baisse.
MIN_SOURCES = 2                # une histoire que rapporte une seule source n'est pas un événement
LATE_HOURS = 24                # un article publié plus de 24 h avant sa lecture ne fait pas l'actualité du cycle
# Plateformes qui servent les flux de nombreux médias sous un même hôte : la source est alors le flux
_AGGREGATOR_HOSTS = {'feeds.feedburner.com', 'feedburner.com', 'feeds2.feedburner.com', 'feedproxy.google.com'}
# Sous-domaines techniques d'un même média (feeds.nbcnews.com et www.nbcnews.com sont une rédaction)
_FEED_SUBDOMAINS = ('www.', 'feeds.', 'feed.', 'rss.', 'rssfeeds.', 'newsfeed.')


def outlet(feed_url: Optional[str]) -> Optional[str]:
    """Rédaction d'un flux : son hôte sans sous-domaine technique (france24.com/fr et france24.com/en sont une même
    rédaction), ou le flux lui-même sur une plateforme d'agrégation. None si le flux est inconnu : un article sans
    flux ne compte pas comme une source indépendante."""
    from urllib.parse import urlparse
    if not feed_url or not str(feed_url).strip():
        return None
    url = str(feed_url).strip()
    parsed = urlparse(url if '://' in url else f'//{url}')
    host = (parsed.hostname or '').lower()
    if not host:
        return None
    if host in _AGGREGATOR_HOSTS:
        segment = next((s for s in parsed.path.split('/') if s), '')
        return f'{host}/{segment.lower()}' if segment else host
    for prefix in _FEED_SUBDOMAINS:
        if host.startswith(prefix) and host.count('.') >= 2:
            host = host[len(prefix):]
            break
    return host


def fresh_articles(articles: list, now: Optional[datetime] = None) -> list:
    """Articles publiés depuis moins de `LATE_HOURS` au moment de la lecture. Un flux lu en retard livrait d'un bloc des
    articles de plusieurs jours : ils passaient pour l'actualité du cycle. Un article sans date de publication est
    gardé : son retard n'est pas établi (l'ingestion date de l'heure de lecture ce qu'elle ne sait pas dater,
    `article_dates` ; ce repli ne peut pas faire paraître ancien un article récent)."""
    from Flask.article_dates import to_naive_utc, utc_now
    limit = (now or utc_now()) - timedelta(hours=LATE_HOURS)
    kept = []
    for art in articles:
        published = to_naive_utc(art.get('pub_date'))
        if published is None or published >= limit:
            kept.append(art)
    return kept


# ──────────────────────────────────────────────────────────────────────────────
# Accès PostgreSQL
# ──────────────────────────────────────────────────────────────────────────────

def _fetch_recent_articles(after_id: Optional[int] = None, hours: int = 2, limit: int = 2000) -> list:
    """Articles PostgreSQL (titre + contenu) postérieurs au dernier traité (`after_id`), dans les `hours` dernières
    heures au plus ; à défaut de curseur, les `hours` dernières heures. Un article n'est lu qu'une fois : la fenêtre
    glissante de 2 h relue toutes les 45 min liait le même article jusqu'à trois fois au même événement (28 072
    doublons dans la base du 23/10/2026)."""
    db_url = os.environ.get('DATABASE_URL', '')
    if not db_url or 'postgresql' not in db_url:
        return []
    try:
        import psycopg2
        import psycopg2.extras
        conn = psycopg2.connect(db_url, connect_timeout=5)
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute("""
                SELECT id, title, content AS summary, feed_url AS source_name, pub_date, created_at
                FROM articles
                WHERE created_at >= NOW() - INTERVAL %s
                  AND id > %s
                  AND title IS NOT NULL
                ORDER BY id ASC
                LIMIT %s
            """, (f'{hours} hours', after_id or 0, limit))
            rows = cur.fetchall()
        conn.close()
        return list(rows)
    except Exception as e:
        logger.warning('[EVENT_DETECTOR] Lecture articles PostgreSQL: %s', e)
        return []


def _count_country_press(articles: list) -> None:
    """Presse des pays (Flask/lib/country_press.py) : chaque article est compté une fois, avec son propre curseur, que
    la validation du cycle aboutisse ou non. Le curseur avance avant le comptage : un échec sous-compte, jamais deux
    fois le même article."""
    try:
        from Flask.lib import country_press
        from Flask.utils.redis_cache import redis_conn
        rc = redis_conn()
        if rc is None:
            logger.warning('[EVENT_DETECTOR] Presse des pays non comptée : Redis indisponible')
            return
        seen = rc.get(COUNTRY_PRESS_CURSOR_KEY)
        seen = int(seen) if seen is not None and str(seen.decode() if isinstance(seen, bytes) else seen).isdigit() else 0
        fresh = [a for a in articles if a['id'] > seen]
        if not fresh:
            return
        rc.set(COUNTRY_PRESS_CURSOR_KEY, max(a['id'] for a in fresh), ex=7 * 86400)
        result = country_press.count(rc, fresh)
        if not result.get('success'):
            logger.warning('[EVENT_DETECTOR] Presse des pays non comptée : %s', result.get('reason'))
    except Exception as e:
        logger.warning('[EVENT_DETECTOR] Presse des pays non comptée : %s', e)


# ──────────────────────────────────────────────────────────────────────────────
# Pattern matching
# ──────────────────────────────────────────────────────────────────────────────

# Événements dont le lieu n'est pas celui de l'institution qui les rapporte ou les ordonne (décisions de l'auteur du
# 26/11/2026, addendum 118) : les conflits seulement. Dans une sanction, l'institution est la cible (« sanctions on Rwandan
# defense ministry ») ; dans une crise diplomatique, son pays est une partie (« Президент Армении отозвал послов ») ;
# dans la vie politique (élection, crise politique, troubles, marchés, énergie), il est le lieu (« Iran's president
# resigns »). Mesure du 27/11/2026 sur 198 051 articles.
INSTITUTION_TYPES = frozenset({'conflict_escalation'})


def _story_buckets(articles: list) -> list:
    """
    Applique les motifs (mots entiers) et regroupe par (type, lieu). Le lieu est celui de l'action
    (`omega_zones.locate` : lieu ou ville avant pays, titre avant résumé). Un article dont aucun lieu n'est reconnu
    (« Global ») ne forme aucune histoire (décision de l'auteur du 14/11/2026, addendum 110) : tous les articles non
    situés d'un type tombaient dans une même histoire « Global », que le modèle intitulait d'après son titre le plus
    saillant (« Démission du président du Paraguay » mêlait un article sur le Pentagone ; des « Conflict Escalation »,
    les MTV VMAs), qui ne se taisait jamais et se reliait à tout. Une indication absente vaut mieux qu'une fausse.
    Rend toutes les histoires du lot, avec leurs articles, leurs rédactions distinctes (`outlet`) et jusqu'à dix titres
    suivis de leur rédaction ; la confiance de départ suit le nombre de rédactions, pas d'articles.
    """
    from Flask.lib.emitter import language
    from Flask.lib.omega_zones import _norm, locate
    buckets: dict = defaultdict(lambda: {'articles': [], 'keywords': set(), 'titles': [], 'outlets': set()})

    calm_skipped = foreign_skipped = 0
    for art in articles:
        title, summary = art.get('title', '') or '', art.get('summary', '') or ''
        text, russian_words = _norm(f"{title} {summary}"), None
        normalized_title = _norm(title)
        lang = language(f"{title} {summary}")              # langue mesurée, ou None (addendum 113)
        if lang == 'ru' and russian.available():
            words = russian.tokens(f"{title} {summary}")    # formes de base des mots russes (addendum 115)
            text = ' '.join(w for w, _c, _r in words)
            russian_words = (words, russian.lemmatize(title)[0])
        locations = {}
        calm = concluded_calm(title)
        kept = dropped = False
        for event_type in _EVENT_PATTERNS:
            if calm and event_type in _CALM_TYPES:
                continue                                   # apaisement conclu : ni escalade, ni pression (addendum 111)
            hits = _hits(event_type, text, lang, russian_words, normalized_title)
            kept = kept or bool(hits)
            dropped = dropped or (not hits and lang is not None and bool(_hits(event_type, text)))
            if not hits:
                continue
            scope = event_type in INSTITUTION_TYPES
            if scope not in locations:
                locations[scope] = locate(title, summary, source=art.get('source_name'), institutions=scope)
            location = locations[scope]
            if event_type == 'election':
                location = midterms_place(hits, text, f"{title} {summary}") or location   # addendum 125
            if location == 'Global':
                continue                                   # aucun lieu reconnu : aucune histoire (addendum 110)
            bucket = buckets[(event_type, location)]
            bucket['articles'].append(art['id'])
            bucket['keywords'].update(hits)
            source = outlet(art.get('source_name'))
            if source:
                bucket['outlets'].add(source)
            if len(bucket['titles']) < MAX_TITLES:
                bucket['titles'].append(f"{title[:140]} — {source or 'source inconnue'}")

        calm_skipped += calm
        foreign_skipped += dropped and not kept
    if foreign_skipped:
        logger.info('[EVENT_DETECTOR] %d article(s) dont les mots-clés sont d\'une autre langue que la leur', foreign_skipped)
    if calm_skipped:
        logger.info('[EVENT_DETECTOR] %d article(s) d\'apaisement conclu hors des histoires d\'escalade', calm_skipped)
    stories = []
    for (event_type, location), data in buckets.items():
        sources = len(data['outlets'])
        stories.append({
            'type':        event_type,
            'location':    location,
            'label':       None,          # sera rempli par LLM
            'confidence':  _confidence_from_count(sources),
            'article_ids': data['articles'],
            'keywords':    sorted(data['keywords'])[:8],
            'titles':      data['titles'],
            'article_count': len(data['articles']),
            'sources':     sources,
            'outlets':     sorted(data['outlets']),
        })
    return stories


def _match_articles(articles: list, min_sources: int = 1) -> list:
    """Histoires du lot rapportées par au moins `min_sources` rédactions, choisies pour le validateur
    (`select_candidates`) ; sans corroboration entre les cycles (voir `corroborate`)."""
    return select_candidates([c for c in _story_buckets(articles) if c['sources'] >= min_sources])


# ── Corroboration entre les cycles (addendum 77) ─────────────────────────────────────────────────────────────────────
# Le cycle ne lit que les articles arrivés depuis le précédent (45 min) : au premier cycle de la règle des deux
# rédactions (05/11/2026, 00:11), 19 histoires d'un seul article étaient écartées, dont « conflit / Hormuz » et « crise
# politique / Iran ». Une histoire établie n'était plus nourrie, et une histoire que deux rédactions rapportent à une
# heure d'intervalle n'était jamais vue. Fenêtre : 24 h, celle de la fraîcheur (la presse de douze fuseaux horaires
# corrobore plus lentement que les réseaux sociaux, décalés de 6 h sur la presse dans le comparateur social).
PENDING_KEY = 'event_detector:pending'
CORROBORATION_HOURS = LATE_HOURS


def _story_key(c: dict) -> str:
    return f"{c['type']}|{c['location']}"


def corroborate(stories: list, pending: Optional[dict], active: set, now: Optional[datetime] = None):
    """Histoires soumises au validateur, et histoires isolées en attente.

    - Une histoire déjà active (corroborée à un cycle antérieur, `active` : couples (type, lieu)) est nourrie par ses
      nouveaux articles, même d'une seule rédaction ; sa confiance ne monte pas pour autant (`upsert_event` garde la
      plus haute, sous le plafond).
    - Une histoire nouvelle devient candidate quand au moins `MIN_SOURCES` rédactions l'ont rapportée dans les
      `CORROBORATION_HOURS` dernières heures, ce cycle compris : elle porte alors tous ses articles de la fenêtre.
    - Sinon, ses rédactions, articles et titres attendent (rédactions et articles datés de leur lecture), et l'attente
      expire au bout de la fenêtre.

    Rend (candidats, attente mise à jour). Les candidats nés de l'attente portent `pending_key`."""
    from Flask.article_dates import utc_now
    now = now or utc_now()
    limit = (now - timedelta(hours=CORROBORATION_HOURS)).isoformat()
    stamp = now.isoformat()
    waiting = {}
    for key, entry in (pending or {}).items():
        if not isinstance(entry, dict):
            continue
        outlets = {o: t for o, t in (entry.get('outlets') or {}).items() if isinstance(t, str) and t >= limit}
        if outlets:
            articles = {str(a): t for a, t in (entry.get('articles') or {}).items()
                        if isinstance(t, str) and t >= limit}
            waiting[key] = {'outlets': outlets, 'articles': articles, 'titles': list(entry.get('titles') or []),
                            'keywords': list(entry.get('keywords') or [])}

    candidates = []
    for story in stories:
        key = _story_key(story)
        if (story['type'], story['location']) in active:
            candidates.append(dict(story, continues=True))
            continue
        entry = waiting.get(key) or {'outlets': {}, 'articles': {}, 'titles': [], 'keywords': []}
        for o in story['outlets']:
            entry['outlets'][o] = stamp
        for a in story['article_ids']:
            entry['articles'].setdefault(str(a), stamp)
        entry['titles'] = list(dict.fromkeys(entry['titles'] + story['titles']))[-MAX_TITLES:]
        entry['keywords'] = sorted(set(entry['keywords']) | set(story['keywords']))[:8]
        sources = len(entry['outlets'])
        if sources >= MIN_SOURCES:
            ids = list(dict.fromkeys([int(a) if str(a).isdigit() else a for a in entry['articles']]
                                     + list(story['article_ids'])))
            candidates.append(dict(story, article_ids=ids, article_count=len(ids), titles=entry['titles'],
                                   keywords=entry['keywords'], sources=sources, outlets=sorted(entry['outlets']),
                                   confidence=_confidence_from_count(sources), pending_key=key))
            waiting.pop(key, None)
        else:
            waiting[key] = entry
            logger.info('[EVENT_DETECTOR] %s/%s en attente de corroboration : %d source(s) en %d h (minimum %d)',
                        story['type'], story['location'], sources, CORROBORATION_HOURS, MIN_SOURCES)
    return candidates, waiting


# Candidats par cycle (20 jusqu'à l'addendum 78) : avec les histoires actives nourries par un seul article (addendum 77),
# le cycle de 02:45 le 05/11/2026 en remplissait exactement 20.
MAX_CANDIDATES = 40
MAX_TITLES = 10       # titres montrés au validateur (5 jusqu'à l'addendum 76 : il n'en voyait que la moitié)


def select_candidates(candidates: list, limit: int = MAX_CANDIDATES) -> list:
    """Candidats soumis au validateur : le meilleur de chaque type d'abord, puis les autres par nombre d'articles ; une
    histoire située passe avant une histoire sans lieu (« Global »), qui n'atteint aucun pays dans OMEGA.
    Jusqu'au 28/10/2026, les 10 plus gros tous types confondus : sur 2 904 articles en 6 heures, la crise politique au
    Brésil (4 articles, rang 21), les trois crises diplomatiques et six des sept histoires de sanctions n'étaient jamais
    validées ; la dernière crise énergétique datait du 20/10. Le même jour, sur 3 145 articles, trois des vingt places
    allaient à des histoires sans lieu (élection, troubles, conflit « Global »)."""
    ranked = sorted(candidates, key=lambda c: (c['location'] != 'Global', c['article_count']), reverse=True)
    kept, seen_types = [], set()
    for c in ranked:                                   # une place réservée par type, à sa meilleure histoire située
        if c['type'] not in seen_types:
            seen_types.add(c['type'])
            kept.append(c)
    for c in ranked:
        if len(kept) >= limit:
            break
        if c not in kept:
            kept.append(c)
    if len(ranked) > len(kept):
        logger.info('[EVENT_DETECTOR] %d histoire(s) hors des %d candidats du cycle', len(ranked) - len(kept), limit)
    kept = kept[:limit]
    kept.sort(key=lambda c: c['article_count'], reverse=True)
    return kept


# ──────────────────────────────────────────────────────────────────────────────
# Enrichissement OMEGA
# ──────────────────────────────────────────────────────────────────────────────

def _get_omega_context() -> dict:
    """Lit le dernier snapshot OMEGA depuis Redis (tier-2 SQLite fallback)."""
    try:
        from Flask.utils.redis_cache import redis_get
        return redis_get('omega:latest') or {}
    except Exception:
        return {}


# ──────────────────────────────────────────────────────────────────────────────
# Validation LLM
# ──────────────────────────────────────────────────────────────────────────────

_VALIDATION_PROMPT = """Tu es un analyste géopolitique. Valide ces candidats d'événements détectés automatiquement dans la
presse, en lisant leurs titres.

Pour chaque candidat, réponds au format JSON strict :
[
  {{
    "type": "<type inchangé>",
    "location": "<location inchangée>",
    "label": "<label court en français, ex: 'Escalade militaire en Ukraine'>",
    "confidence": <float 0.0-1.0>,
    "valid": true/false
  }},
  ...
]

Définitions :
- conflict_escalation : violence armée entre acteurs organisés (États, armées, groupes armés, milices, terroristes).
  Ne sont PAS des conflits : un fait divers (fusillade, meurtre, rixe), une cyberattaque, un accident, une
  métaphore (« killed a studio »), un article d'armement ou de défense sans combat, une guerre seulement citée en
  passant (« amid Ukraine war »).
- social_unrest : manifestations, émeutes, grèves, couvre-feux, troubles civils.
- sanctions_pressure : sanctions, embargos, restrictions commerciales, guerres commerciales ou tarifaires.
- diplomatic_crisis : rupture ou crise entre États (ambassadeurs, ultimatums).
- market_shock : krach, défaut, faillite bancaire, dévaluation.
- energy_crisis : coupure ou pénurie d'énergie, choc sur les prix du pétrole ou du gaz.
- political_crisis : le pouvoir est contesté ou renversé dans un pays (résultat d'élection contesté, accusation de
  fraude par un camp, coup d'État, loi martiale, destitution, crise constitutionnelle). Une élection qui se déroule
  normalement n'en est pas une.
- election : une élection nationale (présidentielle, législatives, référendum) qui se tient, se prépare ou dont les
  résultats tombent. Ne sont PAS des élections : un vote au parlement, une élection interne d'entreprise ou de club.

Règles :
- valid=false si les titres ne correspondent pas à la définition du type ;
- valid=false pour conflict_escalation, sanctions_pressure ou diplomatic_crisis si les titres rapportent surtout un
  apaisement conclu (cessez-le-feu ou trêve conclus, accord de paix signé, sanctions levées) : ce n'est pas une
  escalade. Des négociations, des propositions, des espoirs, ou des violences malgré une trêve ne sont pas un apaisement ;
- valid=false si les titres ne situent pas l'événement au lieu indiqué (un Philippin tué par un drone saoudien n'est
  pas un conflit aux Philippines) : ne corrige jamais le lieu, rejette le candidat ;
- valid=false si les titres ne rapportent pas un fait : une question (« va-t-il tricher ? », « impeachment and
  succession? »), une hypothèse ou un scénario (« pourrait », « envisage », « if », « could », « considers »), une
  opinion ou un commentaire, une projection d'avant l'événement. « Un camp accuse le scrutin de fraude » est un fait ;
  « des commentateurs se demandent s'il contestera » n'en est pas un ;
- le label ne dit que ce que les titres établissent : il n'attribue jamais à un acteur un acte que les titres ne lui
  attribuent pas ;
- chaque titre est suivi de sa source ; « sources » compte les rédactions distinctes : des titres d'une même source ne
  se corroborent pas entre eux ;
- confidence > 0.7 si l'événement est clairement réel et significatif ;
- confidence 0.4-0.7 si probable mais incertain ;
- confidence < 0.4 si c'est anecdotique.

Candidats à valider :
{candidates_json}

Contexte OMEGA actuel : niveau={omega_level}, entrées_critiques={omega_critical}

Réponds UNIQUEMENT avec le JSON, sans explication."""


# Lots de 10 candidats (environ 5 400 jetons d'invite, dix titres chacun) et 1 000 jetons de réponse (à 500, dix
# réponses étaient tronquées). Pause entre deux lots : le limiteur local de Gemma admet 12 800 jetons par minute ; quatre
# lots de 5 candidats à dix titres (13 200 jetons) faisaient partir le dernier sur le modèle de secours, plafonné à 150
# appels par jour pour tous les petits appels (cycles de 02:15 et 02:45 le 05/11/2026 ; addendum 78).
VALIDATION_BATCH = 10
VALIDATION_MAX_TOKENS = 1000
BATCH_PAUSE_SECONDS = 35


def _validate_with_llm(candidates: list, omega_ctx: dict):
    """
    Valide les candidats par la chaîne « light » de llm_routes (Gemma 4 d'abord : 14 400 requêtes/jour, au lieu du quota de
    500/jour de gemini-3.5-flash-lite réservé aux rapports et au Trade-Bot ; décision du 10 octobre 2026), par lots de
    `VALIDATION_BATCH` candidats. Rend la liste des candidats validés, ou None si la validation n'a pas pu se faire (pas
    de clé, aucun modèle, réponse illisible ou incomplète) : rien n'entre alors sans validation, et le cycle le dit. Le
    repli « pattern-only » acceptait tout en silence (cycle du 23/10/2026, 22:45 : 10 candidats sur 10).
    """
    if not candidates:
        return candidates
    if not os.environ.get('GEMINI_API_KEY', ''):
        logger.warning('[EVENT_DETECTOR] Validation impossible : GEMINI_API_KEY absent')
        return None
    from Flask.services import llm_routes

    omega_level = omega_ctx.get('status', 'UNKNOWN')
    omega_critical = len([
        m for m in omega_ctx.get('metrics', {}).values()
        if isinstance(m, dict) and m.get('level') in ('HIGH', 'CRITICAL')
    ])
    result, model = [], None
    for i in range(0, len(candidates), VALIDATION_BATCH):
        if i:
            time.sleep(BATCH_PAUSE_SECONDS)              # deux lots au plus par minute (budget de Gemma)
        batch = candidates[i:i + VALIDATION_BATCH]
        simplified = [
            {
                'type':          c['type'],
                'location':      c['location'],
                'article_count': c['article_count'],
                'sources':       c.get('sources'),
                'keywords':      c['keywords'][:5],
                'titles':        c.get('titles', [])[:MAX_TITLES],
                'confidence':    c['confidence'],
            }
            for c in batch
        ]
        prompt = _VALIDATION_PROMPT.format(
            candidates_json=json.dumps(simplified, ensure_ascii=False, indent=2),
            omega_level=omega_level,
            omega_critical=omega_critical,
        )
        try:
            # Chaîne « light » : chaque appel parti est compté dans llm_usage sous l'origine event_detector
            response, model = llm_routes.gemini_generate('event_detector', prompt, max_tokens=VALIDATION_MAX_TOKENS,
                                                         temperature=0.2,
                                                         timeout=30, total_timeout=75)
            json_match = re.search(r'\[.*\]', response or '', re.DOTALL)
            validated = json.loads(json_match.group(0)) if json_match else None
        except Exception as e:
            logger.warning('[EVENT_DETECTOR] Validation impossible (%s) : aucun candidat retenu ce cycle', e)
            return None
        if not isinstance(validated, list) or len(validated) != len(batch):
            logger.warning('[EVENT_DETECTOR] Validation illisible ou incomplète (%s réponses pour %d candidats) : aucun '
                           'candidat retenu ce cycle', len(validated) if isinstance(validated, list) else 'aucune',
                           len(batch))
            return None
        for orig, llm_item in zip(batch, validated):
            if not isinstance(llm_item, dict) or not llm_item.get('valid', False):
                logger.debug('[EVENT_DETECTOR] Candidat rejeté par le LLM: %s/%s', orig['type'], orig['location'])
                continue
            orig['label'] = llm_item.get('label') or orig['type'].replace('_', ' ').title()
            conf = llm_item.get('confidence')
            # Le modèle peut baisser la confiance, jamais la porter au-delà de ce que les sources indépendantes
            # établissent (addendum 76 : 0,7 pour dix articles d'une seule source)
            if isinstance(conf, (int, float)) and not isinstance(conf, bool):
                orig['confidence'] = round(min(float(conf), orig['confidence']), 3)
            # le lieu reste celui du détecteur : le modèle traduisait (« Chine » → « China ») et faisait deux histoires
            result.append(orig)

    logger.info('[EVENT_DETECTOR] LLM (%s) validé: %d/%d candidats acceptés', model, len(result), len(candidates))
    return result


# ──────────────────────────────────────────────────────────────────────────────
# Classification d'importance (Intelligence Engine Phase 1)
# ──────────────────────────────────────────────────────────────────────────────

# Mots-clés indicateurs de magnitude
# Ni « effondrement » ni « collapse » (décision de l'auteur du 29/11/2026, addendum 124) : un immeuble effondré à
# Marseille ou un pont en RDC rendaient « systémique » un « choc de marché » (10 des 18 événements des 30 jours)
# Les pluriels sont écrits : la lecture en mots entiers ne les trouve plus dans le singulier (mesure du 01/12/2026, addendum
# 132 : cinq histoires « élection » de mots-clés « elections » passaient de structurel à ponctuel)
_SYSTEMIC_KEYWORDS = [
    'guerre', 'guerres', 'war', 'wars', 'warfare', 'invasion', 'invasions', 'nucléaire', 'nucléaires', 'nuclear',
    'crise financière', 'crises financières', 'financial crisis', 'financial crises', 'pandémie', 'pandémies',
    'pandemic', 'pandemics', 'rupture alliance', 'alliance break',
]
_STRUCTURAL_KEYWORDS = [
    'sanctions', 'embargo', 'embargos', 'embargoes', 'accord', 'accords', 'agreement', 'agreements', 'traité', 'traités',
    'treaty', 'treaties', 'ipo', 'ipos', 'entrée en bourse', 'interdiction export', 'export ban', 'export bans',
    'accord de paix', 'accords de paix', 'peace deal', 'peace deals', 'cessez-le-feu', 'ceasefire', 'ceasefires',
    'intervention militaire', 'interventions militaires', 'military intervention', 'military interventions',
    'coup d\'état', 'coups d\'état', 'tentative de coup d\'état', 'putsch', 'putschs', 'military coup', 'military coups',
    'coup attempt', 'coup attempts', 'staged a coup',
    'élection', 'élections', 'election', 'elections', 'référendum', 'référendums', 'referendum', 'referendums',
]
# Mots entiers, accents et casse ignorés, comme les motifs du détecteur (addendum 132) : la recherche en sous-chaîne
# rendait « systémique » (demi-vie de 30 jours) tout libellé contenant « warn », « toward » ou « award » (« war »), et
# « structurel » tout texte contenant « beaucoup » ou « coupe » (« coup ») ; les formes de « coup » sont celles des
# motifs de la crise politique (« coup » seul est un mot courant en français : coup dur, coup d'envoi)
_IMPORTANCE_PATTERNS: dict = {}


def _importance_patterns():
    if not _IMPORTANCE_PATTERNS:
        _IMPORTANCE_PATTERNS.update(systemic=_compile(_SYSTEMIC_KEYWORDS), structural=_compile(_STRUCTURAL_KEYWORDS))
    return _IMPORTANCE_PATTERNS

# Mapping type d'événement → domaine
_EVENT_DOMAIN = {
    'conflict_escalation': 'geopolitique',
    'diplomatic_crisis':   'geopolitique',
    'sanctions_pressure':  'securite',
    'social_unrest':       'social',
    'market_shock':        'economique',
    'energy_crisis':       'economique',
    'political_crisis':    'geopolitique',
    'election':            'geopolitique',
}


CURSOR_KEY = 'event_detector:last_article_id'
COUNTRY_PRESS_CURSOR_KEY = 'press:country:last_article_id'
STORY_CONTINUITY_HOURS = 72


def _classify_importance(candidate: dict) -> tuple:
    """
    Détermine (importance_level, domain) d'un événement détecté.

    Heuristique :
    - Systémique : mots-clés systémiques OU article_count >= 15
    - Structurel : mots-clés structurels OU article_count >= 6
    - Ponctuel : tout le reste
    """
    from Flask.lib.omega_zones import _norm
    full_text = _norm(f"{' '.join(candidate.get('keywords', []))} {candidate.get('label') or ''}")
    n_articles = candidate.get('article_count', 1)
    patterns = _importance_patterns()

    # Check systemic first
    if n_articles >= 15 or patterns['systemic'].search(full_text):
        importance = 'systemique'
    elif n_articles >= 6 or patterns['structural'].search(full_text):
        importance = 'structurel'
    else:
        importance = 'ponctuel'

    domain = _EVENT_DOMAIN.get(candidate.get('type', ''), 'geopolitique')

    return importance, domain


# ──────────────────────────────────────────────────────────────────────────────
# Tâche Celery
# ──────────────────────────────────────────────────────────────────────────────

try:
    from Flask.celery_app import celery_app
except ImportError:
    from celery_app import celery_app


@celery_app.task(
    name='Flask.tasks.event_detector_tasks.detect_events',
    bind=True,
    time_limit=600,
    soft_time_limit=540,
    queue='celery',       # libère la queue llm pour les rapports
    max_retries=0,
)
def detect_events(self):
    """
    Cycle de détection d'événements géopolitiques :
      1. Lit les articles RSS arrivés depuis le dernier cycle (curseur `event_detector:last_article_id`, 2 h au plus)
      2. Applique les motifs (mots entiers) par type d'événement ; lieu de l'action par la table des zones ; garde
         les articles publiés depuis moins de 24 h ; nourrit les histoires actives ; une histoire nouvelle attend
         d'être rapportée par deux rédactions en 24 h (`corroborate`)
      3. Valide + labellise via le LLM, qui voit les titres (chaîne « light » de llm_routes, fallback pattern-only)
      4. Persiste via upsert_event() : une histoire (type, lieu) reste un événement tant qu'elle reçoit des articles
         (continuité 72 h) ; chaque article est lié une fois
    """
    start = datetime.now()
    logger.info('[EVENT_DETECTOR] Démarrage cycle — %s', start.isoformat())

    # ── 0. Curseur : le dernier article déjà traité ───────────────────────────
    try:
        from Flask.utils.redis_cache import redis_get, redis_set
        last_id = redis_get(CURSOR_KEY)
    except Exception:
        redis_set, last_id = None, None
    last_id = int(last_id) if isinstance(last_id, (int, float, str)) and str(last_id).isdigit() else None

    # ── 1. Récupérer les articles nouveaux ────────────────────────────────────
    articles = _fetch_recent_articles(after_id=last_id, hours=2)
    if not articles:
        logger.info('[EVENT_DETECTOR] Aucun nouvel article — cycle ignoré')
        return {'success': True, 'events_created': 0, 'events_updated': 0, 'articles': 0}

    def advance_cursor():
        """Le curseur n'avance qu'une fois les articles traités : un cycle sans validation les relira."""
        if redis_set is None:
            return
        try:
            redis_set(CURSOR_KEY, max(a['id'] for a in articles), ttl=7 * 86400)
        except Exception as e:
            logger.warning('[EVENT_DETECTOR] Curseur non enregistré (les articles seront relus) : %s', e)

    logger.info('[EVENT_DETECTOR] %d articles analysés', len(articles))
    _count_country_press(articles)

    # ── 2. Pattern matching ───────────────────────────────────────────────────
    # Articles du jour seulement, histoires rapportées par au moins deux rédactions (addendum 76)
    fresh = fresh_articles(articles)
    if len(fresh) < len(articles):
        logger.info('[EVENT_DETECTOR] %d article(s) publiés plus de %d h avant leur lecture : hors détection',
                    len(articles) - len(fresh), LATE_HOURS)
    # Histoires déjà actives nourries, histoires nouvelles corroborées sur 24 h (addendum 77)
    try:
        from Flask.oracle.oracle_db import active_stories
        active = active_stories(STORY_CONTINUITY_HOURS)
    except Exception as e:
        logger.warning('[EVENT_DETECTOR] Histoires actives illisibles (%s) : aucune nourrie par un seul article', e)
        active = set()
    pending = redis_get(PENDING_KEY) if redis_set is not None else None
    stories, waiting = corroborate(_story_buckets(fresh), pending if isinstance(pending, dict) else None, active)
    candidates = select_candidates(stories)

    def save_waiting():
        """L'attente n'est enregistrée qu'avec le curseur : un cycle sans validation relira ses articles."""
        if redis_set is None:
            return
        try:
            redis_set(PENDING_KEY, waiting, ttl=2 * CORROBORATION_HOURS * 3600)
        except Exception as e:
            logger.warning('[EVENT_DETECTOR] Attente de corroboration non enregistrée : %s', e)

    if not candidates:
        logger.info('[EVENT_DETECTOR] Aucun candidat détecté')
        save_waiting()
        advance_cursor()
        return {'success': True, 'events_created': 0, 'events_updated': 0, 'articles': len(articles)}

    logger.info('[EVENT_DETECTOR] %d candidats avant validation', len(candidates))

    # ── 3. Contexte OMEGA ─────────────────────────────────────────────────────
    omega_ctx = _get_omega_context()

    # ── 4. Validation LLM ─────────────────────────────────────────────────────
    validated = _validate_with_llm(candidates, omega_ctx)
    if validated is None:
        # Rien n'entre sans validation ; le curseur ne bouge pas : le prochain cycle relira ces articles (2 h au plus)
        return {'success': False, 'reason': 'validation indisponible', 'articles': len(articles),
                'candidates': len(candidates), 'events_created': 0, 'events_updated': 0}

    # ── 5. Persistance ────────────────────────────────────────────────────────
    try:
        from Flask.oracle.oracle_db import init_db, upsert_event, add_event_signal
    except ImportError:
        from oracle.oracle_db import init_db, upsert_event, add_event_signal

    init_db()  # idempotent — crée les tables si besoin

    n_created = 0
    n_updated = 0

    for candidate in validated:
        signals_meta = [
            f"articles:{candidate['article_count']}",
            *[f"kw:{kw}" for kw in candidate['keywords'][:3]],
        ]
        if omega_ctx.get('status'):
            signals_meta.append(f"omega:{omega_ctx['status']}")

        # Intelligence Engine : classification importance + domaine
        importance, domain = _classify_importance(candidate)

        event_id, created = upsert_event(
            event_type=candidate['type'],
            location=candidate['location'],
            label=candidate.get('label') or candidate['type'],
            confidence=candidate['confidence'],
            signals=signals_meta,
            importance_level=importance,
            domain=domain,
            article_count=candidate.get('article_count', 0),
            continuity_hours=STORY_CONTINUITY_HOURS,
            max_confidence=MAX_STORY_CONFIDENCE,
        )

        # Lier chaque article source comme signal, une fois (plus de plafond à 5 : une flambée de 50 articles comptait 5)
        for art_id in candidate['article_ids']:
            add_event_signal(event_id, source_type='rss', reference_id=str(art_id), unique=True)

        if created:
            n_created += 1
        else:
            n_updated += 1

    save_waiting()
    advance_cursor()
    elapsed = round((datetime.now() - start).total_seconds(), 1)
    logger.info(
        '[EVENT_DETECTOR] Cycle terminé en %.1fs — %d créés, %d mis à jour',
        elapsed, n_created, n_updated,
    )

    return {
        'success':        True,
        'elapsed':        elapsed,
        'articles':       len(articles),
        'candidates':     len(candidates),
        'events_created': n_created,
        'events_updated': n_updated,
    }


# ──────────────────────────────────────────────────────────────────────────────
# Intelligence Engine — Maintenance des événements stratégiques
# ──────────────────────────────────────────────────────────────────────────────

@celery_app.task(
    name='Flask.tasks.event_detector_tasks.maintain_strategic_events',
    bind=True,
    time_limit=600,
    soft_time_limit=540,
    queue='celery',
    max_retries=0,
)
def maintain_strategic_events(self):
    """
    Maintenance quotidienne des événements stratégiques :
    1. Résout les événements dont le persistence_score est tombé sous le seuil
    2. Log un résumé des événements actifs par importance
    """
    import math

    try:
        from Flask.oracle.oracle_db import init_db, get_connection
    except ImportError:
        from oracle.oracle_db import init_db, get_connection

    init_db()
    conn = get_connection()
    try:
        # Lire tous les événements actifs
        # Âge = silence depuis la dernière mise à jour (une histoire continue n'est pas close tant qu'elle reçoit des
        # articles), en heure locale du serveur comme les dates écrites par l'Oracle
        rows = conn.execute("""
            SELECT id, type, label, location, confidence, importance_level,
                   half_life_days, domain,
                   julianday('now', 'localtime') - julianday(COALESCE(updated_at, created_at)) AS age_days
            FROM events
            WHERE status = 'active'
        """).fetchall()

        resolved = 0
        active_by_importance = {'systemique': 0, 'structurel': 0, 'ponctuel': 0}

        for r in rows:
            age = r['age_days'] or 0
            half_life = r['half_life_days'] or 2.0
            confidence = r['confidence'] or 0.5
            persistence = confidence * math.pow(2, -age / half_life)

            if persistence < 0.03:
                # Score trop bas → résoudre
                conn.execute(
                    "UPDATE events SET status='resolved', updated_at=? WHERE id=?",
                    (datetime.now().isoformat(), r['id'])
                )
                resolved += 1
            else:
                level = r['importance_level'] or 'ponctuel'
                active_by_importance[level] = active_by_importance.get(level, 0) + 1

        conn.commit()

        total_active = sum(active_by_importance.values())
        logger.info(
            '[INTELLIGENCE_ENGINE] Maintenance: %d résolu(s), %d actif(s) '
            '(systémiques=%d, structurels=%d, ponctuels=%d)',
            resolved, total_active,
            active_by_importance.get('systemique', 0),
            active_by_importance.get('structurel', 0),
            active_by_importance.get('ponctuel', 0),
        )

        return {
            'success': True,
            'resolved': resolved,
            'active_total': total_active,
            'active_by_importance': active_by_importance,
        }
    finally:
        conn.close()
