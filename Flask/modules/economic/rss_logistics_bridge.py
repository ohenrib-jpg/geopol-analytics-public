# -*- coding: utf-8 -*-
"""
RSS Logistics Bridge — Pont RSS → LSI (Logistics Stress Index)

Exploite les ~1000 flux RSS multilingues (FR, EN, ZH, RU) pour détecter
les perturbations maritimes et logistiques AVANT qu'elles ne se matérialisent
dans les données AIS.

Signal avancé : un article mentionne "Houthi attack Red Sea" → le LSI
monte immédiatement, avant le reroutage visible en AIS (24-48h de délai).

Distinction producteur/raffineur :
  - Perturbation chez un producteur (RU, SA, IR) → stress export brut
  - Perturbation chez un raffineur (CN, IN, KR, JP) → stress produits finis
  - Les deux ensemble → stress maximal (cascade)
"""

import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


# ── Lexique multilingue de perturbations maritimes/logistiques ────────────────

# Mots-clés de disruption par langue — pondérés par sévérité (1-3)
DISRUPTION_KEYWORDS = {
    # ANGLAIS
    'en': {
        # Sévérité 3 — blocage/conflit actif
        'blockade': 3, 'port closure': 3, 'strait closed': 3,
        'shipping attack': 3, 'missile strike ship': 3, 'naval mine': 3,
        'embargo oil': 3, 'seized tanker': 3, 'hijack vessel': 3,
        'piracy attack': 3, 'canal blocked': 3,
        # Sévérité 2 — perturbation significative
        'shipping disruption': 2, 'rerouting': 2, 'supply chain disruption': 2,
        'port congestion': 2, 'chokepoint': 2, 'shipping delay': 2,
        'trade sanctions': 2, 'oil sanctions': 2, 'tanker insurance': 2,
        'freight rate surge': 2, 'container shortage': 2,
        'refinery shutdown': 2, 'refinery attack': 2, 'pipeline sabotage': 2,
        'lng terminal': 2, 'export ban': 2, 'fuel shortage': 2,
        # Sévérité 1 — tension/risque
        'shipping risk': 1, 'maritime security': 1, 'naval exercise': 1,
        'trade war': 1, 'tariff escalation': 1, 'port strike': 1,
        'dock workers strike': 1, 'supply concern': 1,
        'oil production cut': 1, 'opec cut': 1, 'refining capacity': 1,
    },
    # FRANÇAIS
    'fr': {
        # Sévérité 3
        'blocus': 3, 'fermeture port': 3, 'détroit fermé': 3,
        'attaque maritime': 3, 'missile navire': 3, 'mine navale': 3,
        'embargo pétrolier': 3, 'saisie pétrolier': 3, 'piraterie': 3,
        'canal bloqué': 3, 'navire détourné': 3,
        # Sévérité 2
        'perturbation maritime': 2, 'déroutement': 2, 'rupture approvisionnement': 2,
        'congestion portuaire': 2, 'goulet étranglement': 2, 'retard livraison': 2,
        'sanctions commerciales': 2, 'sanctions pétrolières': 2,
        'assurance maritime': 2, 'fret en hausse': 2, 'pénurie containers': 2,
        'arrêt raffinerie': 2, 'attaque raffinerie': 2, 'sabotage pipeline': 2,
        'terminal gnl': 2, 'interdiction export': 2, 'pénurie carburant': 2,
        # Sévérité 1
        'risque maritime': 1, 'sécurité maritime': 1, 'exercice naval': 1,
        'guerre commerciale': 1, 'grève portuaire': 1, 'grève dockers': 1,
        'tension approvisionnement': 1, 'réduction production opep': 1,
        'capacité raffinage': 1,
    },
    # CHINOIS (simplifié)
    'zh': {
        # Sévérité 3
        '封锁': 3, '港口关闭': 3, '海峡封锁': 3,
        '袭击船舶': 3, '导弹攻击': 3, '水雷': 3,
        '石油禁运': 3, '扣押油轮': 3, '海盗袭击': 3,
        '运河堵塞': 3, '劫持船只': 3,
        # Sévérité 2
        '航运中断': 2, '改道': 2, '供应链中断': 2,
        '港口拥堵': 2, '咽喉要道': 2, '航运延误': 2,
        '贸易制裁': 2, '石油制裁': 2, '海运保险': 2,
        '运费飙升': 2, '集装箱短缺': 2,
        '炼厂停工': 2, '炼厂遇袭': 2, '管道破坏': 2,
        '液化天然气': 2, '出口禁令': 2, '燃油短缺': 2,
        '能源安全': 2, '原油进口': 2,
        # Sévérité 1
        '航运风险': 1, '海上安全': 1, '军事演习': 1,
        '贸易战': 1, '关税升级': 1, '港口罢工': 1,
        '供应担忧': 1, '减产': 1, '炼油能力': 1,
        '马六甲': 1, '霍尔木兹': 1, '苏伊士': 1,
    },
    # RUSSE
    'ru': {
        # Sévérité 3
        'блокада': 3, 'закрытие порта': 3, 'пролив закрыт': 3,
        'атака на судно': 3, 'ракетный удар': 3, 'морская мина': 3,
        'нефтяное эмбарго': 3, 'захват танкера': 3, 'пиратство': 3,
        'канал заблокирован': 3,
        # Sévérité 2
        'нарушение судоходства': 2, 'перенаправление': 2,
        'сбой цепочки поставок': 2, 'перегрузка порта': 2,
        'задержка доставки': 2, 'торговые санкции': 2,
        'нефтяные санкции': 2, 'морское страхование': 2,
        'рост фрахта': 2, 'нехватка контейнеров': 2,
        'остановка нпз': 2, 'атака на нпз': 2, 'диверсия трубопровод': 2,
        'терминал спг': 2, 'запрет экспорта': 2, 'дефицит топлива': 2,
        'нехватка бензина': 2, 'азс дефицит': 2,
        # Sévérité 1
        'морской риск': 1, 'морская безопасность': 1, 'учения вмф': 1,
        'торговая война': 1, 'эскалация тарифов': 1, 'забастовка порт': 1,
        'снижение добычи': 1, 'опек сокращение': 1,
        'нефтепереработка': 1, 'мощности нпз': 1,
    },
}

# ── Association passage stratégique ↔ mots-clés géographiques ────────────────

PASSAGE_MARKERS = {
    'Ormuz': {
        'en': ['hormuz', 'persian gulf', 'iran strait', 'gulf of oman'],
        'fr': ['ormuz', 'golfe persique', 'détroit iran', 'golfe oman'],
        'zh': ['霍尔木兹', '波斯湾', '伊朗海峡', '阿曼湾'],
        'ru': ['ормуз', 'персидский залив', 'иранский пролив', 'оманский залив'],
    },
    'Malacca': {
        'en': ['malacca', 'singapore strait', 'south china sea shipping'],
        'fr': ['malacca', 'détroit singapour', 'mer de chine méridionale'],
        'zh': ['马六甲', '新加坡海峡', '南海航运'],
        'ru': ['малакка', 'сингапурский пролив', 'южно-китайское море'],
    },
    'Suez': {
        'en': ['suez canal', 'red sea', 'bab el mandeb', 'houthi', 'yemen shipping'],
        'fr': ['canal suez', 'mer rouge', 'bab el-mandeb', 'houthi', 'yémen maritime'],
        'zh': ['苏伊士运河', '红海', '曼德海峡', '胡塞', '也门航运'],
        'ru': ['суэцкий канал', 'красное море', 'баб-эль-мандеб', 'хуситы', 'йемен'],
    },
    'Bab-el-Mandeb': {
        'en': ['bab el mandeb', 'red sea attack', 'houthi ship', 'yemen strait'],
        'fr': ['bab el-mandeb', 'attaque mer rouge', 'houthi navire', 'détroit yémen'],
        'zh': ['曼德海峡', '红海袭击', '胡塞武装', '也门海峡'],
        'ru': ['баб-эль-мандеб', 'атака красное море', 'хуситы судно', 'йеменский пролив'],
    },
    'Panama': {
        'en': ['panama canal', 'panama drought', 'panama transit'],
        'fr': ['canal panama', 'sécheresse panama', 'transit panama'],
        'zh': ['巴拿马运河', '巴拿马干旱', '巴拿马通行'],
        'ru': ['панамский канал', 'засуха панама', 'транзит панама'],
    },
    'Bosphore': {
        'en': ['bosphorus', 'dardanelles', 'turkish strait', 'black sea shipping'],
        'fr': ['bosphore', 'dardanelles', 'détroit turc', 'mer noire navigation'],
        'zh': ['博斯普鲁斯', '达达尼尔', '土耳其海峡', '黑海航运'],
        'ru': ['босфор', 'дарданеллы', 'турецкий пролив', 'черноморское судоходство'],
    },
    'Taiwan': {
        'en': ['taiwan strait', 'formosa strait', 'china taiwan military'],
        'fr': ['détroit taiwan', 'détroit formose', 'chine taiwan militaire'],
        'zh': ['台湾海峡', '台海局势', '军事演习台湾'],
        'ru': ['тайваньский пролив', 'пролив формоза', 'китай тайвань'],
    },
    'Gibraltar': {
        'en': ['gibraltar', 'strait of gibraltar'],
        'fr': ['gibraltar', 'détroit de gibraltar'],
        'zh': ['直布罗陀', '直布罗陀海峡'],
        'ru': ['гибралтар', 'гибралтарский пролив'],
    },
    'Cap de Bonne-Espérance': {
        'en': ['cape of good hope', 'cape route', 'africa reroute'],
        'fr': ['cap de bonne-espérance', 'route du cap', 'détournement afrique'],
        'zh': ['好望角', '绕行非洲', '非洲航线'],
        'ru': ['мыс доброй надежды', 'маршрут мыс', 'обход африки'],
    },
}

# ── Événements géopolitiques suivis par la théorie des jeux (S3b, 15 octobre 2026) ──────────────────────────────
# Un article compte pour un thème s'il nomme le LIEU et l'ÉVÉNEMENT, dans sa langue. Ce détecteur est indépendant du
# lexique logistique (un article sur un échange de tirs au Cachemire ne parle pas de fret) et ne nourrit PAS le score
# LSI : il est publié à part (`event_signals`) pour les déclencheurs des scénarios, qui étaient jusqu'ici des constantes
# (exercices de l'APL, ventes d'armes à Taïwan, tension sur la LAC, Cachemire). Le Cachemire n'est pas un passage
# maritime : il n'entre pas dans PASSAGE_MARKERS.
_TAIWAN = {'en': ['taiwan'], 'fr': ['taïwan', 'taiwan'], 'zh': ['台湾', '台海'], 'ru': ['тайван']}
_KASHMIR = {'en': ['kashmir', 'line of control', 'jammu'], 'fr': ['cachemire', 'ligne de contrôle', 'jammu'],
            'zh': ['克什米尔', '控制线'], 'ru': ['кашмир', 'линия контроля', 'джамму']}
EVENT_MARKERS = {
    'pla_drills': {
        'place': _TAIWAN,
        'event': {'en': ['joint sword', 'strait thunder', 'pla drill', 'military drills', 'live-fire', 'encirclement',
                         'blockade drill', 'pla exercise'],
                  'fr': ['exercices militaires', 'exercice militaire', 'manœuvres', 'manoeuvres', 'tirs réels',
                         'encerclement'],
                  'zh': ['联合利剑', '海峡雷霆', '军事演习', '实弹', '演习'],
                  'ru': ['военные учения', 'учения']},
    },
    'taiwan_arms_sale': {
        'place': _TAIWAN,
        'event': {'en': ['arms sale', 'weapons sale', 'arms package', 'foreign military sale'],
                  'fr': ["vente d'armes", "ventes d'armes", "contrat d'armement"],
                  'zh': ['军售'], 'ru': ['продажа оружия', 'поставки оружия']},
    },
    'kashmir_tension': {
        'place': _KASHMIR,
        'event': {'en': ['ceasefire violation', 'cross-border firing', 'shelling', 'infiltration', 'gunfight',
                         'encounter', 'militants', 'attack'],
                  'fr': ['violation du cessez-le-feu', 'tirs transfrontaliers', 'bombardement', 'infiltration',
                         'fusillade', 'attentat', 'attaque'],
                  'zh': ['违反停火', '交火', '炮击', '渗透', '袭击'],
                  'ru': ['нарушение перемирия', 'обстрел', 'перестрелка', 'теракт', 'нападение']},
    },
    'kashmir_terror': {
        'place': _KASHMIR,
        'event': {'en': ['terror attack', 'terrorist attack', 'suicide bomb', 'massacre'],
                  'fr': ['attentat', 'attaque terroriste', 'kamikaze', 'massacre'],
                  'zh': ['恐怖袭击', '自杀式'], 'ru': ['теракт', 'террористическая атака']},
    },
    'india_china_border': {
        'place': {'en': ['ladakh', 'line of actual control', 'galwan', 'arunachal', 'doklam'],
                  'fr': ['ladakh', 'ligne de contrôle effectif', 'galwan', 'arunachal', 'doklam'],
                  'zh': ['拉达克', '实际控制线', '加勒万', '藏南', '洞朗'],
                  'ru': ['ладакх', 'линия фактического контроля', 'галван']},
        'event': {'en': ['clash', 'standoff', 'incursion', 'skirmish', 'face-off', 'troops'],
                  'fr': ['affrontement', 'face-à-face', 'incursion', 'accrochage', 'troupes'],
                  'zh': ['冲突', '对峙', '越界', '军队'], 'ru': ['столкновение', 'противостояние', 'вторжение', 'войска']},
    },
    'india_pakistan_mediation': {
        'place': {'en': ['india and pakistan', 'india-pakistan', 'pakistan and india', 'indo-pak'],
                  'fr': ["l'inde et le pakistan", 'inde-pakistan', 'le pakistan et l\'inde', 'indo-pakistanais'],
                  'zh': ['印巴'], 'ru': ['индия и пакистан', 'индо-пакистан']},
        'event': {'en': ['mediation', 'mediate', 'ceasefire agreement', 'de-escalation', 'peace talks'],
                  'fr': ['médiation', 'accord de cessez-le-feu', 'désescalade', 'pourparlers'],
                  'zh': ['调解', '停火协议', '降级'],
                  'ru': ['посредничество', 'соглашение о прекращении огня', 'деэскалация']},
    },
}
EVENT_RECENT_DAYS = 3

# Posture navale par zone (S3b-bis, 15/10/2026) : porte-avions américain (déclencheur du modificateur des scénarios
# Ormuz et Taïwan) et renforcement naval toutes marines confondues (destroyers, frégates, sous-marins, groupes
# amphibies, chasseurs de mines), preuve d'escalade plus faible. Corroborés par la persistance SDR (Flask/lib/sea_zones).
_SEA_ZONES = {
    'gulf': {'en': ['persian gulf', 'arabian gulf', 'gulf of oman', 'arabian sea', 'strait of hormuz', 'hormuz'],
             'fr': ['golfe persique', "golfe d'oman", "mer d'arabie", 'ormuz'],
             'zh': ['波斯湾', '阿曼湾', '阿拉伯海', '霍尔木兹'],
             'ru': ['персидский залив', 'оманский залив', 'аравийское море', 'ормуз']},
    'red_sea': {'en': ['red sea', 'gulf of aden', 'bab el-mandeb', 'bab el mandeb', 'bab al-mandab'],
                'fr': ['mer rouge', "golfe d'aden", 'bab el-mandeb'],
                'zh': ['红海', '亚丁湾', '曼德海峡'], 'ru': ['красное море', 'аденский залив', 'баб-эль-мандеб']},
    'west_pacific': {'en': ['south china sea', 'taiwan strait', 'philippine sea', 'east china sea', 'western pacific'],
                     'fr': ['mer de chine méridionale', 'détroit de taïwan', 'détroit de taiwan', 'mer des philippines',
                            'mer de chine orientale', 'pacifique occidental'],
                     'zh': ['南海', '台湾海峡', '台海', '菲律宾海', '东海', '西太平洋'],
                     'ru': ['южно-китайское море', 'тайваньский пролив', 'филиппинское море',
                            'восточно-китайское море']},
}
_US_CARRIER = {
    'en': ['u.s. aircraft carrier', 'us aircraft carrier', 'american aircraft carrier', 'carrier strike group',
           'uss nimitz', 'uss abraham lincoln', 'uss carl vinson', 'uss theodore roosevelt', 'uss harry s. truman',
           'uss harry s truman', 'uss dwight d. eisenhower', 'uss eisenhower', 'uss george washington',
           'uss ronald reagan', 'uss gerald r. ford', 'uss gerald ford', 'uss george h.w. bush',
           'uss george h. w. bush', 'uss john c. stennis'],
    'fr': ['porte-avions américain', 'porte-avions us', 'groupe aéronaval américain', 'uss '],
    'zh': ['美国航母', '美航母', '美军航母', '航母打击群'],
    'ru': ['американский авианосец', 'авианосец сша', 'авианосная ударная группа'],
}
_NAVAL_BUILDUP = {
    'en': ['destroyer', 'frigate', 'submarine', 'warship', 'amphibious assault ship', 'amphibious ready group',
           'minesweeper', 'mine countermeasure', 'naval buildup', 'naval build-up', 'naval deployment',
           'fast attack craft', 'irgc navy', 'pla navy', 'carrier strike group', 'aircraft carrier'],
    'fr': ['destroyer', 'frégate', 'sous-marin', 'navire de guerre', 'bâtiment de guerre', 'groupe amphibie',
           'chasseur de mines', 'renforcement naval', 'déploiement naval', 'porte-avions'],
    'zh': ['驱逐舰', '护卫舰', '潜艇', '军舰', '两栖', '扫雷', '航母'],
    'ru': ['эсминец', 'фрегат', 'подводная лодка', 'военный корабль', 'десантный', 'тральщик', 'авианосец'],
}
for _zone, _place in _SEA_ZONES.items():
    EVENT_MARKERS[f'carrier_{_zone}'] = {'place': _place, 'event': _US_CARRIER}
    EVENT_MARKERS[f'navy_{_zone}'] = {'place': _place, 'event': _NAVAL_BUILDUP}


def match_event_themes(text: str, lang: str) -> List[str]:
    """Thèmes dont le lieu ET l'événement sont nommés dans le texte (en minuscules), dans sa langue ; l'anglais sert
    aussi pour toutes les langues (dépêches reprises telles quelles)."""
    hits = []
    for theme, markers in EVENT_MARKERS.items():
        langs = (lang, 'en') if lang != 'en' else ('en',)
        place = any(m in text for lg in langs for m in markers['place'].get(lg, []))
        if place and any(m in text for lg in langs for m in markers['event'].get(lg, [])):
            hits.append(theme)
    return hits


def _is_recent(published, days: int) -> int:
    """1 si l'article date de moins de `days` jours (date ISO ou datetime), 0 sinon ou si la date est illisible."""
    if isinstance(published, str):
        try:
            published = datetime.fromisoformat(published.replace('Z', '+00:00'))
        except ValueError:
            return 0
    if not isinstance(published, datetime):
        return 0
    if published.tzinfo is not None:
        published = published.replace(tzinfo=None) - (published.utcoffset() or timedelta(0))
    return int(published >= datetime.utcnow() - timedelta(days=days))


def event_score(articles: int) -> float:
    """Même calibration que les passages, à sévérité 2 : 1 article → 30, 3 → 60, 7 → 90, plafond 100."""
    import math
    return round(min(100.0, 2 * 15 * math.log2(1 + articles)), 1) if articles else 0.0


# ── Pays producteurs vs raffineurs ───────────────────────────────────────────

PRODUCER_COUNTRIES = {
    # Grands producteurs de brut
    'RU': {'label': 'Russie', 'type': 'producer+refiner', 'weight': 1.5,
            'markers': {'en': ['russia oil', 'russian crude', 'urals blend'],
                       'fr': ['pétrole russe', 'brut russe', 'brut oural'],
                       'zh': ['俄罗斯石油', '乌拉尔原油', '俄油'],
                       'ru': ['российская нефть', 'урал нефть', 'нпз россия']}},
    'SA': {'label': 'Arabie Saoudite', 'type': 'producer', 'weight': 1.4,
            'markers': {'en': ['saudi oil', 'saudi aramco', 'opec production'],
                       'fr': ['pétrole saoudien', 'aramco', 'production opep'],
                       'zh': ['沙特石油', '沙特阿美', '欧佩克产量'],
                       'ru': ['саудовская нефть', 'арамко', 'добыча опек']}},
    'IR': {'label': 'Iran', 'type': 'producer', 'weight': 1.3,
            'markers': {'en': ['iran oil', 'iranian crude', 'iran sanctions oil'],
                       'fr': ['pétrole iranien', 'brut iranien', 'sanctions iran pétrole'],
                       'zh': ['伊朗石油', '伊朗原油', '伊朗制裁'],
                       'ru': ['иранская нефть', 'иранский экспорт', 'санкции иран нефть']}},
    'IQ': {'label': 'Irak', 'type': 'producer', 'weight': 1.1,
            'markers': {'en': ['iraq oil', 'iraqi crude', 'basra crude'],
                       'fr': ['pétrole irakien', 'brut irakien', 'basra'],
                       'zh': ['伊拉克石油', '巴士拉原油'],
                       'ru': ['иракская нефть', 'басра']}},
    'VE': {'label': 'Venezuela', 'type': 'producer', 'weight': 0.9,
            'markers': {'en': ['venezuela oil', 'pdvsa', 'venezuelan crude'],
                       'fr': ['pétrole vénézuélien', 'pdvsa'],
                       'zh': ['委内瑞拉石油', '委油'],
                       'ru': ['венесуэльская нефть', 'pdvsa']}},
    'NG': {'label': 'Nigeria', 'type': 'producer', 'weight': 0.8,
            'markers': {'en': ['nigeria oil', 'bonny light', 'niger delta'],
                       'fr': ['pétrole nigérian', 'delta niger'],
                       'zh': ['尼日利亚石油', '尼日尔三角洲'],
                       'ru': ['нигерийская нефть', 'дельта нигер']}},
}

REFINER_COUNTRIES = {
    # Grands raffineurs/importateurs
    'CN': {'label': 'Chine', 'type': 'refiner+importer', 'weight': 1.5,
            'markers': {'en': ['china refinery', 'chinese oil imports', 'teapot refinery'],
                       'fr': ['raffinerie chine', 'importations pétrole chine'],
                       'zh': ['中国炼厂', '原油进口', '地方炼厂', '炼化'],
                       'ru': ['китайский нпз', 'импорт нефти китай']}},
    'IN': {'label': 'Inde', 'type': 'refiner+importer', 'weight': 1.3,
            'markers': {'en': ['india refinery', 'indian oil imports', 'reliance refinery'],
                       'fr': ['raffinerie inde', 'importations pétrole inde'],
                       'zh': ['印度炼厂', '印度原油进口'],
                       'ru': ['индийский нпз', 'импорт нефти индия']}},
    'KR': {'label': 'Corée du Sud', 'type': 'refiner+importer', 'weight': 1.2,
            'markers': {'en': ['korea refinery', 'korean oil', 'sk energy'],
                       'fr': ['raffinerie corée', 'pétrole coréen'],
                       'zh': ['韩国炼厂', '韩国原油进口'],
                       'ru': ['корейский нпз', 'южная корея нефть']}},
    'JP': {'label': 'Japon', 'type': 'refiner+importer', 'weight': 1.2,
            'markers': {'en': ['japan refinery', 'japanese oil imports', 'jxtg'],
                       'fr': ['raffinerie japon', 'importations pétrole japon'],
                       'zh': ['日本炼厂', '日本原油进口'],
                       'ru': ['японский нпз', 'импорт нефти япония']}},
    'DE': {'label': 'Allemagne', 'type': 'refiner', 'weight': 1.0,
            'markers': {'en': ['germany refinery', 'german oil', 'schwedt refinery'],
                       'fr': ['raffinerie allemagne', 'pétrole allemand', 'schwedt'],
                       'zh': ['德国炼厂', '德国石油'],
                       'ru': ['немецкий нпз', 'шведт', 'германия нефть']}},
}


class RSSLogisticsBridge:
    """
    Analyse les articles RSS récents pour détecter des signaux de perturbation
    maritime/logistique et les traduire en score LSI.

    Requête PostgreSQL sur les articles des 7 derniers jours.
    Score composite basé sur : sévérité × volume × sentiment négatif.
    """

    def __init__(self, db_manager=None):
        self.db_manager = db_manager

    def compute_signal(self, days: int = 7) -> Dict:
        """Calcule le signal RSS logistique sur les N derniers jours.

        Returns:
            {
                'score': 0-100,
                'passage_scores': {passage: score},
                'producer_alerts': [{country, type, articles, severity}],
                'refiner_alerts': [{country, type, articles, severity}],
                'top_articles': [{title, source, severity, passage}],
                'article_count': int,
            }
        """
        try:
            articles = self._fetch_recent_articles(days)
        except Exception as e:
            logger.warning(f"[RSS-LSI] Erreur fetch articles: {e}")
            return {'score': 0, 'passage_scores': {}, 'article_count': 0, 'error': str(e)}

        if not articles:
            return {'score': 0, 'passage_scores': {}, 'article_count': 0}

        # Analyser chaque article
        passage_hits = {}   # {passage: [(severity, sentiment, title)]}
        event_hits = {}     # {thème: {'articles', 'recent', 'sample'}}
        producer_hits = {}  # {country_code: [(severity, title)]}
        refiner_hits = {}   # {country_code: [(severity, title)]}
        top_articles = []

        for art in articles:
            title = (art.get('title') or '').lower()
            content = (art.get('content') or art.get('summary') or '').lower()
            text = f"{title} {content}"
            sentiment = art.get('sentiment_score', 0) or 0  # -1 to +1

            # Détecter la langue (heuristique simple)
            lang = self._detect_lang(text)

            # Événements géopolitiques (indépendants du lexique logistique)
            published = art.get('published_date')
            for theme in match_event_themes(text, lang):
                slot = event_hits.setdefault(theme, {'articles': 0, 'recent': 0, 'sample': ''})
                slot['articles'] += 1
                slot['recent'] += _is_recent(published, EVENT_RECENT_DAYS)
                slot['sample'] = slot['sample'] or (art.get('title') or '')[:120]

            # Score de disruption
            max_severity = 0
            matched_keywords = []
            lang_kw = DISRUPTION_KEYWORDS.get(lang, DISRUPTION_KEYWORDS['en'])
            for keyword, severity in lang_kw.items():
                if keyword in text:
                    max_severity = max(max_severity, severity)
                    matched_keywords.append(keyword)

            if max_severity == 0:
                continue

            # Amplifier si sentiment négatif
            neg_boost = 1.0 + max(0, -sentiment) * 0.5  # négatif → boost 1.0-1.5

            # Identifier le passage concerné
            matched_passage = self._match_passage(text, lang)
            if matched_passage:
                passage_hits.setdefault(matched_passage, [])
                passage_hits[matched_passage].append((max_severity * neg_boost, sentiment, art.get('title', '')))

            # Identifier producteur/raffineur concerné
            for code, info in PRODUCER_COUNTRIES.items():
                markers = info.get('markers', {}).get(lang, [])
                if any(m in text for m in markers):
                    producer_hits.setdefault(code, [])
                    producer_hits[code].append((max_severity * neg_boost, art.get('title', '')))

            for code, info in REFINER_COUNTRIES.items():
                markers = info.get('markers', {}).get(lang, [])
                if any(m in text for m in markers):
                    refiner_hits.setdefault(code, [])
                    refiner_hits[code].append((max_severity * neg_boost, art.get('title', '')))

            # Top articles
            if max_severity >= 2:
                top_articles.append({
                    'title': art.get('title', ''),
                    'source': art.get('source_name', art.get('feed_url', '')),
                    'severity': max_severity,
                    'passage': matched_passage,
                    'sentiment': round(sentiment, 2),
                    'published': art.get('published_date', ''),
                })

        # ── Calculer les scores par passage ──────────────────────────────
        passage_scores = {}
        import math
        for passage, hits in passage_hits.items():
            # Calibration : 1 article sev3 → ~25, 5 articles sev2 → ~50, 10+ sev3 → 80+
            n = len(hits)
            avg_sev = sum(h[0] for h in hits) / n if n else 0
            # Formule : avg_severity × 15 × log2(1 + n_articles)
            # 1 art sev3 → 3×15×1 = 45 max
            # 3 art sev2 → 2×15×2 = 60
            # 10 art sev3 → 3×15×3.46 = ~155 → cap 100
            score = min(100, avg_sev * 15 * math.log2(1 + n))
            passage_scores[passage] = round(score, 1)

        # ── Score global ─────────────────────────────────────────────────
        if passage_scores:
            # Max passage + bonus si plusieurs passages touchés
            max_passage = max(passage_scores.values())
            multi_bonus = min(20, (len(passage_scores) - 1) * 5) if len(passage_scores) > 1 else 0
            global_score = min(100, max_passage + multi_bonus)
        else:
            global_score = 0

        # Bonus producteur/raffineur
        producer_score = self._score_country_hits(producer_hits, PRODUCER_COUNTRIES)
        refiner_score = self._score_country_hits(refiner_hits, REFINER_COUNTRIES)
        # Si les deux sont touchés → cascade
        if producer_score > 20 and refiner_score > 20:
            cascade_bonus = min(15, (producer_score + refiner_score) / 10)
            global_score = min(100, global_score + cascade_bonus)

        # Top articles triés par sévérité
        top_articles.sort(key=lambda x: x['severity'], reverse=True)

        return {
            'score': round(global_score, 1),
            'passage_scores': passage_scores,
            'producer_alerts': self._format_country_alerts(producer_hits, PRODUCER_COUNTRIES),
            'refiner_alerts': self._format_country_alerts(refiner_hits, REFINER_COUNTRIES),
            'top_articles': top_articles[:10],
            'article_count': len(articles),
            'matched_count': sum(len(h) for h in passage_hits.values()),
            # Thèmes suivis par la théorie des jeux : tous présents (0 article = mesuré, rien de signalé)
            'event_signals': {theme: dict(event_hits.get(theme, {'articles': 0, 'recent': 0, 'sample': ''}),
                                          score=event_score(event_hits.get(theme, {}).get('articles', 0)),
                                          window_days=days, recent_days=EVENT_RECENT_DAYS)
                              for theme in EVENT_MARKERS},
            'computed_at': datetime.utcnow().isoformat(),
        }

    def _fetch_recent_articles(self, days: int) -> List[Dict]:
        """Récupère les articles des N derniers jours depuis PostgreSQL."""
        if not self.db_manager:
            return []

        cutoff = (datetime.utcnow() - timedelta(days=days)).isoformat()
        query = """
            SELECT title, content, feed_url,
                   sentiment_score, pub_date
            FROM articles
            WHERE pub_date >= %s
            ORDER BY pub_date DESC
            LIMIT 5000
        """
        try:
            rows = self.db_manager.execute_query(query, (cutoff,))
            return [dict(zip(
                ['title', 'content', 'feed_url',
                 'sentiment_score', 'published_date'], row
            )) for row in rows]
        except Exception as e:
            logger.warning(f"[RSS-LSI] Query error: {e}")
            return []

    def _detect_lang(self, text: str) -> str:
        """Heuristique rapide de détection de langue."""
        # Chinois : caractères CJK
        cjk_count = sum(1 for c in text[:200] if '\u4e00' <= c <= '\u9fff')
        if cjk_count > 5:
            return 'zh'
        # Russe : caractères cyrilliques
        cyr_count = sum(1 for c in text[:200] if '\u0400' <= c <= '\u04ff')
        if cyr_count > 10:
            return 'ru'
        # Français vs anglais : mots discriminants
        fr_markers = ['le ', 'la ', 'les ', 'des ', 'une ', 'est ', 'dans ', 'pour ']
        fr_count = sum(1 for m in fr_markers if m in text[:300])
        if fr_count >= 3:
            return 'fr'
        return 'en'

    def _match_passage(self, text: str, lang: str) -> Optional[str]:
        """Identifie le passage stratégique mentionné dans le texte."""
        for passage, markers_by_lang in PASSAGE_MARKERS.items():
            markers = markers_by_lang.get(lang, markers_by_lang.get('en', []))
            if any(m in text for m in markers):
                return passage
        return None

    def _score_country_hits(self, hits: Dict, countries: Dict) -> float:
        """Score composite pour les alertes pays."""
        if not hits:
            return 0
        total = 0
        for code, articles in hits.items():
            weight = countries.get(code, {}).get('weight', 1.0)
            raw = sum(h[0] for h in articles)
            total += raw * weight
        return min(100, total * 5)

    def _format_country_alerts(self, hits: Dict, countries: Dict) -> List[Dict]:
        """Formate les alertes pays pour l'API."""
        alerts = []
        for code, articles in hits.items():
            info = countries.get(code, {})
            avg_sev = sum(h[0] for h in articles) / len(articles) if articles else 0
            alerts.append({
                'country': code,
                'label': info.get('label', code),
                'type': info.get('type', 'unknown'),
                'articles': len(articles),
                'avg_severity': round(avg_sev, 1),
                'sample': articles[0][1][:80] if articles else '',
            })
        alerts.sort(key=lambda x: x['avg_severity'], reverse=True)
        return alerts
