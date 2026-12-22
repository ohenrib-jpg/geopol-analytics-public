"""
OMEGA Aliases — Dictionnaire sémantique centralisé
Résout les termes utilisateur (multilingues, synonymes, noms courants,
chaînes d'usage, concepts géopolitiques) vers les identifiants de nœuds
du graphe OMEGA.

Utilisé par : plus aucun module depuis le retrait du chat OMEGA (10 octobre 2026), qui s'en servait dans omega_chat_tools.py
(_extract_entity, tool_explain_path, tool_aliases ; étiquette git « avant-retrait-chat-omega »). Conservé comme ressource de
vocabulaire du graphe OMEGA : il peut servir aux routines autonomes (rapprocher un terme d'article d'un nœud du graphe).

Structure :
  ALIASES[terme_utilisateur] → node_id_partiel (matché contre id ou label)
  Un même node_id peut avoir N alias.

Axes de couverture :
  1. Noms techniques (cobalt, germanium, brent...)
  2. Traductions multilingues (FR/EN/ES/RU/ZH/DE/AR/PT)
  3. Chaînes d'usage (essence → brent, aimant → neodymium, acier → manganese)
  4. Concepts géopolitiques (OPEP → brent, sanctions → conflict)
  5. Noms courants vs spécialisés (coltan → cobalt, fibre optique → germanium)

Convention : clés en minuscules, accents préservés quand significatifs.
"""

# ─────────────────────────────────────────────────────────────────────────────
# Matières premières & flux stratégiques
# Pattern node_id : flux_{MATERIAL}_EU27
# ─────────────────────────────────────────────────────────────────────────────

ALIASES = {
    # ══════════════════════════════════════════════════════════════════════════
    # COBALT
    # ══════════════════════════════════════════════════════════════════════════
    'cobalt':       'cobalt',
    'кобальт':      'cobalt',
    'cobalto':      'cobalt',
    '钴':           'cobalt',
    'kobalt':       'cobalt',
    # Chaînes d'usage
    'coltan':       'cobalt',       # minerai source (cobalt + tantale)
    'cathode':      'cobalt',       # cathodes NMC contiennent du cobalt

    # ══════════════════════════════════════════════════════════════════════════
    # LITHIUM
    # ══════════════════════════════════════════════════════════════════════════
    'lithium':      'lithium',
    'litio':        'lithium',
    'литий':        'lithium',
    '锂':           'lithium',
    # Chaînes d'usage
    'batterie':     'lithium',
    'battery':      'lithium',
    'batería':      'lithium',
    'аккумулятор':  'lithium',
    '电池':         'lithium',
    'akkumulator':  'lithium',
    'li-ion':       'lithium',
    'spodumène':    'lithium',      # minerai source
    'saumure':      'lithium',      # extraction par saumure

    # ══════════════════════════════════════════════════════════════════════════
    # GALLIUM
    # ══════════════════════════════════════════════════════════════════════════
    'gallium':      'gallium',
    'galio':        'gallium',
    'галлий':       'gallium',
    '镓':           'gallium',
    # Chaînes d'usage
    'gaas':         'gallium',      # arséniure de gallium
    'gan':          'gallium',      # nitrure de gallium
    'radar':        'gallium',      # composant radar

    # ══════════════════════════════════════════════════════════════════════════
    # GERMANIUM
    # ══════════════════════════════════════════════════════════════════════════
    'germanium':    'germanium',
    'германий':     'germanium',
    '锗':           'germanium',
    # Chaînes d'usage
    'fibre optique': 'germanium',   # GeO2 dans les fibres
    'fiber optic':  'germanium',
    'fibra óptica': 'germanium',
    'оптоволокно':  'germanium',
    '光纤':         'germanium',
    'infrarouge':   'germanium',    # optique IR
    'infrared':     'germanium',
    'vision nocturne': 'germanium', # lentilles IR
    'night vision': 'germanium',

    # ══════════════════════════════════════════════════════════════════════════
    # CUIVRE / COPPER
    # ══════════════════════════════════════════════════════════════════════════
    'cuivre':       'copper',
    'copper':       'copper',
    'cobre':        'copper',
    'медь':         'copper',
    '铜':           'copper',
    'kupfer':       'copper',
    'cobre':        'copper',
    # Chaînes d'usage
    'câblage':      'copper',       # câblage électrique
    'wiring':       'copper',
    'cableado':     'copper',
    'проводка':     'copper',
    '布线':         'copper',
    'plomberie':    'copper',       # tuyauterie cuivre
    'tuyauterie':   'copper',

    # ══════════════════════════════════════════════════════════════════════════
    # NICKEL
    # ══════════════════════════════════════════════════════════════════════════
    'nickel':       'nickel',
    'níquel':       'nickel',
    'никель':       'nickel',
    '镍':           'nickel',
    # Chaînes d'usage
    'inox':         'nickel',       # acier inoxydable
    'stainless':    'nickel',
    'acier inoxydable': 'nickel',

    # ══════════════════════════════════════════════════════════════════════════
    # GRAPHITE
    # ══════════════════════════════════════════════════════════════════════════
    'graphite':     'graphite',
    'grafito':      'graphite',
    'графит':       'graphite',
    '石墨':         'graphite',
    # Chaînes d'usage
    'anode':        'graphite',     # anodes batteries Li-ion
    'réfractaire':  'graphite',     # moules et creusets

    # ══════════════════════════════════════════════════════════════════════════
    # INDIUM
    # ══════════════════════════════════════════════════════════════════════════
    'indium':       'indium',
    'индий':        'indium',
    '铟':           'indium',
    # Chaînes d'usage
    'ito':          'indium',       # oxyde indium-étain (écrans)
    'écran tactile': 'indium',
    'touchscreen':  'indium',
    'lcd':          'indium',

    # ══════════════════════════════════════════════════════════════════════════
    # MANGANESE
    # ══════════════════════════════════════════════════════════════════════════
    'manganèse':    'manganese',
    'manganese':    'manganese',
    'manganeso':    'manganese',
    'марганец':     'manganese',
    '锰':           'manganese',
    # Chaînes d'usage
    'acier':        'manganese',    # 90% de la demande mondiale
    'steel':        'manganese',
    'acero':        'manganese',
    'сталь':        'manganese',
    '钢':           'manganese',
    'stahl':        'manganese',

    # ══════════════════════════════════════════════════════════════════════════
    # SILICIUM / SILICON
    # ══════════════════════════════════════════════════════════════════════════
    'silicium':     'silicon',
    'silicon':      'silicon',
    'silicio':      'silicon',
    'кремний':      'silicon',
    '硅':           'silicon',
    # Chaînes d'usage
    'wafer':        'silicon',      # plaquettes de silicium
    'photovoltaïque': 'silicon',    # panneaux solaires
    'panneau solaire': 'silicon',
    'solar panel':  'silicon',

    # ══════════════════════════════════════════════════════════════════════════
    # ARSENIC
    # ══════════════════════════════════════════════════════════════════════════
    'arsenic':      'arsenic',
    'arsénico':     'arsenic',
    'мышьяк':       'arsenic',
    '砷':           'arsenic',

    # ══════════════════════════════════════════════════════════════════════════
    # TELLURE / TELLURIUM
    # ══════════════════════════════════════════════════════════════════════════
    'tellure':      'tellurium',
    'tellurium':    'tellurium',
    'telurio':      'tellurium',
    'теллур':       'tellurium',
    '碲':           'tellurium',
    # Chaînes d'usage
    'cdte':         'tellurium',    # cellules solaires CdTe
    'thermoélectrique': 'tellurium',

    # ══════════════════════════════════════════════════════════════════════════
    # TERRES RARES — TERBIUM
    # ══════════════════════════════════════════════════════════════════════════
    'terbium':      'terbium',
    'тербий':       'terbium',
    '铽':           'terbium',
    # Chaînes d'usage
    'sonar':        'terbium',      # terfenol-D pour sonar naval

    # ══════════════════════════════════════════════════════════════════════════
    # TERRES RARES — NÉODYME / NEODYMIUM
    # ══════════════════════════════════════════════════════════════════════════
    'néodyme':      'neodymium',
    'neodymium':    'neodymium',
    'neodimio':     'neodymium',
    'неодим':       'neodymium',
    '钕':           'neodymium',
    # Chaînes d'usage
    'aimant':       'neodymium',    # aimants permanents NdFeB
    'magnet':       'neodymium',
    'imán':         'neodymium',
    'магнит':       'neodymium',
    '磁铁':         'neodymium',
    'ndfeb':        'neodymium',    # alliage aimant
    'éolienne':     'neodymium',    # turbines à entraînement direct
    'wind turbine': 'neodymium',
    # Groupe terres rares (proxy vers néodyme, le plus courant)
    'terres rares': 'neodymium',
    'rare earth':   'neodymium',
    'rare earths':  'neodymium',
    'tierras raras':'neodymium',
    'редкоземельные': 'neodymium',
    '稀土':         'neodymium',
    'seltene erden': 'neodymium',

    # ══════════════════════════════════════════════════════════════════════════
    # TERRES RARES — DYSPROSIUM
    # ══════════════════════════════════════════════════════════════════════════
    'dysprosium':   'dysprosium',
    'диспрозий':    'dysprosium',
    '镝':           'dysprosium',

    # ══════════════════════════════════════════════════════════════════════════
    # TERRES RARES — PRASÉODYME
    # ══════════════════════════════════════════════════════════════════════════
    'praséodyme':   'praseodymium',
    'praseodymium': 'praseodymium',
    'praseodimio':  'praseodymium',
    'празеодим':    'praseodymium',
    '镨':           'praseodymium',

    # ══════════════════════════════════════════════════════════════════════════
    # TERRES RARES — EUROPIUM
    # ══════════════════════════════════════════════════════════════════════════
    'europium':     'europium',
    'европий':      'europium',
    '铕':           'europium',
    # Chaînes d'usage
    'luminophore':  'europium',     # LED rouge, écrans
    'phosphor':     'europium',
    'billet':       'europium',     # marqueurs sécurité billets

    # ══════════════════════════════════════════════════════════════════════════
    # TERRES RARES — LANTHANE
    # ══════════════════════════════════════════════════════════════════════════
    'lanthane':     'lanthanum',
    'lanthanum':    'lanthanum',
    'лантан':       'lanthanum',
    '镧':           'lanthanum',
    # Chaînes d'usage
    'catalyseur':   'lanthanum',    # craquage catalytique pétrole
    'catalyst':     'lanthanum',

    # ══════════════════════════════════════════════════════════════════════════
    # TERRES RARES — CÉRIUM
    # ══════════════════════════════════════════════════════════════════════════
    'cérium':       'cerium',
    'cerium':       'cerium',
    'церий':        'cerium',
    '铈':           'cerium',
    # Chaînes d'usage
    'polissage':    'cerium',       # polissage optique (CeO2)
    'pot catalytique': 'cerium',    # catalyseur auto
    'catalytic converter': 'cerium',

    # ═════════════════════════════════════════════════════════════════════════
    # MARCHÉS & INDICES FINANCIERS
    # Pattern node_id : res_* ou fin_*
    # ═════════════════════════════════════════════════════════════════════════

    # ── Pétrole / Oil → Brent ──
    'pétrole':      'brent',
    'petrole':      'brent',
    'oil':          'brent',
    'crude':        'brent',
    'brut':         'brent',
    'brent':        'brent',
    'wti':          'brent',        # proxy, même famille
    'нефть':        'brent',
    '石油':         'brent',
    'petróleo':     'brent',
    'erdöl':        'brent',
    'بترول':        'brent',        # arabe
    # Chaînes d'usage — carburants & énergie fossile
    'essence':      'brent',
    'gasoline':     'brent',
    'gasolina':     'brent',
    'бензин':       'brent',
    '汽油':         'brent',
    'benzin':       'brent',
    'carburant':    'brent',
    'fuel':         'brent',
    'combustible':  'brent',
    'топливо':      'brent',
    '燃料':         'brent',
    'diesel':       'brent',
    'gasoil':       'brent',
    'kérosène':     'brent',
    'kerosene':     'brent',
    'fioul':        'brent',
    'mazout':       'brent',
    'raffinerie':   'brent',
    'refinery':     'brent',
    'barrel':       'brent',        # "prix du baril"
    'baril':        'brent',
    # Concepts géopolitiques
    'opep':         'brent',
    'opec':         'brent',
    'опек':         'brent',
    '欧佩克':       'brent',
    'détroit hormuz': 'brent',      # chokepoint pétrolier
    'hormuz':       'brent',
    'ормузский':    'brent',
    'хормуз':       'brent',

    # ── Or / Gold ──
    'or':           'gold',
    'gold':         'gold',
    'oro':          'gold',
    'золото':       'gold',
    '黄金':         'gold',
    '金':           'gold',
    'ouro':         'gold',         # portugais
    'ذهب':          'gold',         # arabe
    # Chaînes d'usage
    'valeur refuge': 'gold',
    'safe haven':   'gold',
    'activo refugio': 'gold',
    'lingot':       'gold',
    'bullion':      'gold',
    'once':         'gold',         # "prix de l'once"
    'ounce':        'gold',
    'joaillerie':   'gold',
    'jewelry':      'gold',

    # ── Spread taux / Yield curve ──
    'spread':       'spread',
    'taux':         'spread',
    'courbe des taux': 'spread',
    'yield curve':  'spread',
    'curva de tipos': 'spread',
    'кривая доходности': 'spread',
    '收益率曲线':   'spread',
    'inversion':    'spread',       # inversion de la courbe
    'recession':    'spread',       # indicateur avancé
    'récession':    'spread',

    # ── Obligations / Taux longs ──
    'yield':        'dgs10',
    'rendement':    'dgs10',
    'obligation':   'dgs10',
    'bond':         'dgs10',
    'treasury':     'dgs10',
    'доходность':   'dgs10',
    '国债':         'dgs10',
    'bono':         'dgs10',        # espagnol
    'schuldverschreibung': 'dgs10', # allemand
    'taux long':    'dgs10',
    'long term rate': 'dgs10',
    'bon du trésor': 'dgs10',
    't-bond':       'dgs10',
    '10 ans':       'dgs10',
    '10 year':      'dgs10',

    # ── Fear & Greed ──
    'peur':         'fear',
    'fear':         'fear',
    'greed':        'fear',
    'avidité':      'fear',
    'miedo':        'fear',
    'codicia':      'fear',         # espagnol greed
    'страх':        'fear',
    'жадность':     'fear',         # russe greed
    '恐惧':         'fear',
    '贪婪':         'fear',         # chinois greed
    'angst':        'fear',         # allemand
    'panique':      'fear',
    'panic':        'fear',
    'паника':       'fear',
    'euphorie':     'fear',         # opposé mais même indice
    'euphoria':     'fear',

    # ── Sentiment médias ──
    'sentiment':    'media_sentiment',
    'opinion':      'media_sentiment',
    'tonalité':     'media_sentiment',
    'tone':         'media_sentiment',
    'тональность':  'media_sentiment',
    '舆情':         'media_sentiment',
    'narratif':     'media_sentiment',
    'narrative':    'media_sentiment',
    'médias':       'media_sentiment',
    'media':        'media_sentiment',
    'presse':       'media_sentiment',
    'press':        'media_sentiment',
    'пресса':       'media_sentiment',
    '媒体':         'media_sentiment',

    # ═════════════════════════════════════════════════════════════════════════
    # SECTEURS INDUSTRIELS
    # Pattern node_id : sector_*
    # ═════════════════════════════════════════════════════════════════════════

    # ── Automobile ──
    'automobile':   'automotive',
    'automotive':   'automotive',
    'voiture':      'automotive',
    'véhicule':     'automotive',
    'car':          'automotive',
    'coche':        'automotive',
    'auto':         'automotive',
    'автомобиль':   'automotive',
    '汽车':         'automotive',
    'fahrzeug':     'automotive',
    # Chaînes d'usage
    'véhicule électrique': 'automotive',
    'electric vehicle': 'automotive',
    'ev':           'automotive',
    'tesla':        'automotive',
    'byd':          'automotive',

    # ── Défense / Militaire ──
    'défense':      'defense',
    'defense':      'defense',
    'militaire':    'defense',
    'military':     'defense',
    'armée':        'defense',
    'army':         'defense',
    'ejército':     'defense',
    'армия':        'defense',
    'оборона':      'defense',
    '国防':         'defense',
    '军事':         'defense',
    'verteidigung': 'defense',
    'rüstung':      'defense',      # armement DE
    # Chaînes d'usage
    'armement':     'defense',
    'weapons':      'defense',
    'armas':        'defense',
    'оружие':       'defense',
    '武器':         'defense',
    'missile':      'defense',
    'munition':     'defense',
    'ammunition':   'defense',
    'blindage':     'defense',
    'drone':        'defense',

    # ── Semi-conducteurs ──
    'semiconducteur': 'semiconductors',
    'semiconductor': 'semiconductors',
    'semi-conducteur': 'semiconductors',
    'puce':         'semiconductors',
    'chip':         'semiconductors',
    'microchip':    'semiconductors',
    'micropuce':    'semiconductors',
    'полупроводник': 'semiconductors',
    '半导体':       'semiconductors',
    '芯片':         'semiconductors',
    'halbleiter':   'semiconductors',
    # Chaînes d'usage
    'tsmc':         'semiconductors',
    'intel':        'semiconductors',
    'nvidia':       'semiconductors',
    'asml':         'semiconductors',
    'fonderie':     'semiconductors',   # foundry
    'foundry':      'semiconductors',
    'gravure':      'semiconductors',   # lithographie
    'lithographie': 'semiconductors',
    'processeur':   'semiconductors',
    'processor':    'semiconductors',
    'gpu':          'semiconductors',
    'cpu':          'semiconductors',

    # ── Télécom ──
    'télécom':      'telecom',
    'telecom':      'telecom',
    'télécommunication': 'telecom',
    'telecommunication': 'telecom',
    'телеком':      'telecom',
    '电信':         'telecom',
    '5g':           'telecom',
    '6g':           'telecom',
    'antenne':      'telecom',
    'antenna':      'telecom',
    'réseau mobile': 'telecom',
    'mobile network': 'telecom',
    'huawei':       'telecom',

    # ── Énergie verte / Renouvelable ──
    'énergie verte': 'green_energy',
    'green energy': 'green_energy',
    'energía verde': 'green_energy',
    'зелёная энергия': 'green_energy',
    '绿色能源':     'green_energy',
    'renouvelable': 'green_energy',
    'renewable':    'green_energy',
    'renovable':    'green_energy',
    'возобновляемая': 'green_energy',
    '可再生':       'green_energy',
    'éolien':       'green_energy',
    'éolienne':     'green_energy',
    'solaire':      'green_energy',
    'solar':        'green_energy',
    'wind':         'green_energy',
    'hydrogène':    'green_energy',
    'hydrogen':     'green_energy',
    'hidrógeno':    'green_energy',
    'водород':      'green_energy',
    '氢':           'green_energy',
    'transition énergétique': 'green_energy',
    'energy transition': 'green_energy',

    # ── Stockage énergie ──
    'stockage':     'energy_storage',
    'storage':      'energy_storage',
    'almacenamiento': 'energy_storage',
    'хранение':     'energy_storage',
    '储能':         'energy_storage',
    'pile':         'energy_storage',
    'accumulateur': 'energy_storage',
    'supercondensateur': 'energy_storage',
    'supercapacitor': 'energy_storage',
    'powerwall':    'energy_storage',

    # ── Électronique grand public ──
    'électronique': 'consumer_tech',
    'electronic':   'consumer_tech',
    'electrónica':  'consumer_tech',
    'электроника':  'consumer_tech',
    '电子':         'consumer_tech',
    'smartphone':   'consumer_tech',
    'écran':        'consumer_tech',
    'screen':       'consumer_tech',
    'pantalla':     'consumer_tech',
    'экран':        'consumer_tech',
    '屏幕':         'consumer_tech',
    'tablette':     'consumer_tech',
    'tablet':       'consumer_tech',
    'laptop':       'consumer_tech',
    'ordinateur':   'consumer_tech',
    'computer':     'consumer_tech',
    'oled':         'consumer_tech',

    # ═════════════════════════════════════════════════════════════════════════
    # PAYS PRODUCTEURS
    # Pattern node_id : producer_*
    # ═════════════════════════════════════════════════════════════════════════

    # ── Chine ──
    'chine':        'producer_cn',
    'china':        'producer_cn',
    'китай':        'producer_cn',
    '中国':         'producer_cn',
    'pékin':        'producer_cn',
    'beijing':      'producer_cn',
    'пекин':        'producer_cn',
    '北京':         'producer_cn',
    # Concepts géopolitiques
    'route de la soie': 'producer_cn',
    'belt and road': 'producer_cn',
    'silk road':    'producer_cn',
    'новый шёлковый путь': 'producer_cn',
    '一带一路':     'producer_cn',
    'embargo chinois': 'producer_cn',
    'china ban':    'producer_cn',

    # ── Australie ──
    'australie':    'producer_au',
    'australia':    'producer_au',
    'австралия':    'producer_au',
    '澳大利亚':    'producer_au',
    'canberra':     'producer_au',
    'канберра':     'producer_au',

    # ═════════════════════════════════════════════════════════════════════════
    # CONCEPTS GÉOPOLITIQUES TRANSVERSAUX
    # Vers les nœuds anchor (conflict, strategic, media, etc.)
    # ═════════════════════════════════════════════════════════════════════════

    'conflit':      'conflict',
    'conflict':     'conflict',
    'conflicto':    'conflict',
    'конфликт':     'conflict',
    '冲突':         'conflict',
    'konflikt':     'conflict',
    'guerre':       'conflict',
    'war':          'conflict',
    'guerra':       'conflict',
    'война':        'conflict',
    '战争':         'conflict',
    'krieg':        'conflict',
    'sanctions':    'conflict',
    'sanction':     'conflict',
    'sanción':      'conflict',
    'санкции':      'conflict',
    '制裁':         'conflict',
    'embargo':      'conflict',
    'blocus':       'conflict',
    'blockade':     'conflict',
    'блокада':      'conflict',
    '封锁':         'conflict',
    'géopolitique': 'conflict',
    'geopolitics':  'conflict',
    'geopolítica':  'conflict',
    'геополитика':  'conflict',
    '地缘政治':     'conflict',

    # ── Flux stratégiques (anchor) ──
    'stratégique':  'strategic',
    'strategic':    'strategic',
    'estratégico':  'strategic',
    'стратегический': 'strategic',
    '战略':         'strategic',
    'supply chain': 'strategic',
    'chaîne approvisionnement': 'strategic',
    'cadena de suministro': 'strategic',
    'цепочка поставок': 'strategic',
    '供应链':       'strategic',
    'lieferkette':  'strategic',
    'dépendance':   'strategic',
    'dependency':   'strategic',
    'dependencia':  'strategic',
    'зависимость':  'strategic',
    '依赖':         'strategic',
    'pénurie':      'strategic',
    'shortage':     'strategic',
    'escasez':      'strategic',
    'дефицит':      'strategic',
    '短缺':         'strategic',
    'rupture':      'strategic',
    'disruption':   'strategic',
}


# ─────────────────────────────────────────────────────────────────────────────
# API publique
# ─────────────────────────────────────────────────────────────────────────────

def resolve(term: str) -> str | None:
    """Résout un terme utilisateur vers un fragment d'identifiant OMEGA."""
    return ALIASES.get(term.lower().strip())


def resolve_many(words: list[str]) -> list[str]:
    """Résout une liste de mots, retourne mots + alias résolus (dédupliqués)."""
    result = list(words)
    for w in words:
        alias = ALIASES.get(w.lower().strip())
        if alias and alias not in result:
            result.append(alias)
    return result


def list_aliases(node_fragment: str) -> list[str]:
    """Retourne tous les alias connus pour un fragment de node_id."""
    frag = node_fragment.lower()
    return [term for term, target in ALIASES.items() if target == frag]


def search(query: str) -> list[dict]:
    """Recherche floue dans le dictionnaire. Retourne [{term, target, score}]."""
    q = query.lower().strip()
    results = []
    for term, target in ALIASES.items():
        if q in term or q in target:
            score = len(q) / max(len(term), 1)
            results.append({'term': term, 'target': target, 'score': round(score, 2)})
    results.sort(key=lambda x: x['score'], reverse=True)
    return results[:10]


def stats() -> dict:
    """Statistiques du dictionnaire."""
    targets = set(ALIASES.values())
    return {
        'total_aliases': len(ALIASES),
        'unique_targets': len(targets),
        'targets': sorted(targets),
    }
