# Flask/lib/omega_graph.py
"""
Toile OMEGA — Graph Builder

Construit un graphe causal {nodes, links, meta} à partir des données
existantes (Oracle events, OMEGA metrics, co-occurrences SpaCy,
Flux Stratégiques, Fear & Greed, Facteur Z).

Appelé par omega_sweep() (Celery, toutes les 15 min) et par
GET /api/omega/network (cache Redis TTL 15 min).

Contraintes : < 2s, zero appel API externe. Les plafonds de developpement
(MAX_NODES, MAX_LINKS) sont leves.
"""

import json
import logging
import math
from datetime import datetime
from typing import Dict, List, Optional, Set, Tuple

logger = logging.getLogger(__name__)

# ── Types de nœuds et palette ────────────────────────────────────────────────

NODE_TYPES = {
    'event':     {'color': '#ff4d2e', 'label_fr': 'Événement',    'label_en': 'Event'},
    'media':     {'color': '#8b6dff', 'label_fr': 'Médiatique',   'label_en': 'Media'},
    'market':    {'color': '#2fd968', 'label_fr': 'Marché',       'label_en': 'Market'},
    'finance':   {'color': '#ff9f1c', 'label_fr': 'Finance',      'label_en': 'Finance'},
    'logistics': {'color': '#ffd23d', 'label_fr': 'Logistique',   'label_en': 'Logistics'},
    'demand':    {'color': '#4aa3ff', 'label_fr': 'Consommation', 'label_en': 'Demand'},
    'energy':    {'color': '#ff6b35', 'label_fr': 'Énergie',      'label_en': 'Energy'},
    'causal':    {'color': '#e040fb', 'label_fr': 'Chaîne causale', 'label_en': 'Causal chain'},
}

# Labels pour les types d'événements Oracle
_EVENT_BLURBS = {
    'conflict_escalation': 'Escalade conflictuelle — émetteur de choc primaire.',
    'diplomatic_crisis':   'Crise diplomatique — pression sur les canaux de négociation.',
    'sanctions_pressure':  'Régime de sanctions — perturbation des flux commerciaux.',
    'social_unrest':       'Troubles sociaux — incertitude politique et économique.',
    'market_shock':        'Choc de marché — volatilité et repricing du risque.',
    'energy_crisis':       'Crise énergétique — tension sur les approvisionnements.',
    'political_crisis':    'Crise politique — pouvoir contesté ou renversé, prime de risque du pays.',
    'election':            'Élection — rendez-vous daté, incertitude sans direction.',
}

# Métriques numériques OMEGA → labels lisibles
# Les cles du moteur OMEGA (omega_engine.NUMERIC_METRICS : natgas, 10y_yield,
# btc, euro_stoxx, eur_usd) differaient de celles-ci : le noeud affichait la cle
# brute (« natgas »). Les deux orthographes sont conservees.
_METRIC_LABELS = {
    'vix': 'VIX Fear Index', 'wti': 'Pétrole WTI', 'brent': 'Pétrole Brent',
    'natural_gas': 'Gaz naturel', 'natgas': 'Gaz naturel', 'usd_index': 'USD Index',
    'us_10y': 'Taux 10Y US', '10y_yield': 'Taux 10Y US', 'gold': 'Or',
    'bitcoin': 'Bitcoin', 'btc': 'Bitcoin', 'sp500': 'S&P 500',
    'eurostoxx50': 'Euro Stoxx 50', 'euro_stoxx': 'Euro Stoxx 50',
    'eurusd': 'EUR/USD', 'eur_usd': 'EUR/USD', 'silver': 'Argent', 'copper': 'Cuivre',
}

# Domaines OMEGA pour les métriques (financier par defaut)
_METRIC_DOMAINS = {
    'vix': 'financial', 'wti': 'financial', 'brent': 'financial',
    'natural_gas': 'financial', 'natgas': 'financial', 'usd_index': 'financial',
    'us_10y': 'financial', '10y_yield': 'financial', 'gold': 'financial',
    'bitcoin': 'financial', 'btc': 'financial', 'sp500': 'financial',
    'eurostoxx50': 'financial', 'euro_stoxx': 'financial',
    'eurusd': 'financial', 'eur_usd': 'financial', 'silver': 'financial', 'copper': 'financial',
    # Compteurs OMEGA (omega_engine.COUNT_METRICS) : ils etaient classes « financial »
    'conflict_events': 'conflict', 'conflict_fatalities': 'conflict',
    'travel_warnings': 'conflict', 'sanctions_entries': 'strategic',
    'flux_alerts': 'strategic', 'news_count': 'media', 'sentiment_negative': 'media',
    'osome_propagations': 'media', 'social_posts': 'social',
}

# Nœuds ancres synthétiques (plancher si graphe trop vide)
_ANCHOR_NODES = [
    {'id': 'anchor_financial', 'label': 'Marchés financiers', 'type': 'finance',
     'domain': 'financial', 'blurb': 'Agrégat des indicateurs financiers.'},
    {'id': 'anchor_conflict', 'label': 'Conflits & Sécurité', 'type': 'event',
     'domain': 'conflict', 'blurb': 'Agrégat des signaux de conflit.'},
    {'id': 'anchor_strategic', 'label': 'Flux stratégiques', 'type': 'logistics',
     'domain': 'strategic', 'blurb': 'Agrégat des dépendances stratégiques.'},
    {'id': 'anchor_media', 'label': 'Narratif médiatique', 'type': 'media',
     'domain': 'media', 'blurb': 'Agrégat des clusters narratifs.'},
    {'id': 'anchor_demand', 'label': 'Consommation & Opinion', 'type': 'demand',
     'domain': 'demand', 'blurb': 'Agrégat de la demande et du sentiment social.'},
]

# Plafonds de developpement (graphe peu dense pour le debug) : leves.
# None = aucune troncature ; un nombre reactive la limite correspondante.
MAX_NODES = None
MAX_LINKS = None
# Chaines causales chargees depuis l'Archiviste (toutes les chaines actives)
CAUSAL_CHAIN_LIMIT = 2000
# Effets de second ordre par chaine redigee (liens 'causal_indirect') : les noeuds
# les plus pertinents apres l'effet direct, atteints par un mot-cle de la chaine
SECOND_ORDER_PER_CHAIN = 3
# Recoupement narratif entre deux clusters : au moins deux pays ou entites communs
# (un seul pays commun passe par le noeud parent du pays)
NARRATIVE_OVERLAP_MIN_SHARED = 2


# ── Rattachement des chaines causales aux noeuds par le texte ───────────────
# Un seul mot commun suffisait (« mondiale » reliait le choc petrolier de 1973 a
# une journee mondiale du coeur). Score desormais : 1 point par mot significatif
# commun avec le texte de la chaine, 2 points par mot-cle de la chaine (liste
# choisie dans l'Archiviste : OPEP, carry trade, Ormuz...), hors mots generiques.
# Seuil 2 : un mot-cle, ou deux mots du texte.
_MIN_SHARED_TOKENS = 2
_KEYWORD_WEIGHT = 2
_MATCH_STOPWORDS = frozenset('''
    mondial mondiale mondiaux mondiales monde world global globale globales
    entreprise entreprises company companies societe societes
    marche marches market markets prix price prices
    hausse hausses baisse baisses forte forts fortes rise fall drop
    crise crises crisis choc chocs shock shocks risque risques risk risks
    effet effets effect effects impact impacts consequence consequences
    apres avant avec sans dans pour sous entre vers contre chez depuis pendant
    plus moins tres trop cette ces leur leurs notre votre elle elles ils
    sont etre avoir fait faire suite lors ainsi aussi
    from with into after before over under about that this those these
    which while during their there where when than then such
    niveau level signal signaux tendance trend force cluster narratif journee
    institut analyse donnees data index indice score total nouveau nouvelle
    general generale grand grande grands grandes
    transition transitions confiance detecte detectee detectees detected
'''.split())


def _strip_accents(text: str) -> str:
    import unicodedata
    return ''.join(c for c in unicodedata.normalize('NFKD', text or '')
                   if not unicodedata.combining(c))


def _stem(word: str) -> str:
    """Pluriel ramene au singulier (semi-conducteurs = semi-conducteur)."""
    return word[:-1] if len(word) > 4 and word[-1] in 'sx' else word


# Vocabulaire bilingue du graphe. Les chaines de l'Archiviste sont redigees en
# francais ; une partie des noeuds porte un libelle anglais (clusters de la presse
# anglophone, secteurs et materiaux de Flux Strategiques, series de marche).
# Chaque variante (anglais, adjectif, gentile) est ramenee a un terme pivot :
# « energetique », « Energy » et « energie » se retrouvent, comme « Hormuz » et
# « Ormuz ». C'est sur ces termes communs que des chaines distinctes se croisent.
_TERM_EQUIVALENTS = {
    # energie
    'energy': 'energie', 'energetique': 'energie',
    'oil': 'petrole', 'crude': 'petrole', 'petrolier': 'petrole', 'petroliere': 'petrole',
    'gas': 'gaz', 'gazier': 'gaz', 'gaziere': 'gaz',
    'renewable': 'renouvelable', 'solar': 'solaire', 'storage': 'stockage',
    'battery': 'batterie', 'electric': 'electrique', 'vehicle': 'vehicule',
    'automotive': 'automobile',
    # matieres et filieres
    'wheat': 'ble', 'copper': 'cuivre', 'gold': 'gold',
    'mining': 'minier', 'miniere': 'minier', 'mineral': 'minerai', 'minerau': 'minerai',
    'semiconductor': 'semiconducteur', 'chip': 'puce',
    'shipping': 'fret', 'freight': 'fret', 'strait': 'detroit',
    'logistics': 'logistique', 'logistic': 'logistique', 'shortage': 'penurie',
    'supply': 'approvisionnement', 'fuel': 'carburant', 'fioul': 'carburant',
    'delivery': 'livraison',
    'defence': 'defense', 'weapon': 'armement', 'military': 'militaire',
    'food': 'alimentaire', 'drought': 'secheresse', 'earthquake': 'seisme',
    # conflits, finance
    'war': 'guerre', 'conflict': 'conflit', 'debt': 'dette', 'bank': 'banque',
    'currency': 'devise',
    # pays et gentiles
    'china': 'chine', 'chinese': 'chine', 'chinois': 'chine', 'chinoise': 'chine',
    'russia': 'russie', 'russian': 'russie', 'russe': 'russie',
    'ukrainian': 'ukraine', 'ukrainien': 'ukraine', 'ukrainienne': 'ukraine',
    'japan': 'japon', 'japanese': 'japon', 'japonais': 'japon', 'japonaise': 'japon',
    'taiwanese': 'taiwan', 'taiwanais': 'taiwan', 'taiwanaise': 'taiwan',
    'iranian': 'iran', 'iranien': 'iran', 'iranienne': 'iran',
    'hormuz': 'ormuz', 'gulf': 'golfe', 'persian': 'persique',
    'israeli': 'israel', 'israelien': 'israel', 'israelienne': 'israel',
    'european': 'europe', 'europeen': 'europe', 'europeenne': 'europe',
}
# Mots de trois lettres pleinement significatifs (« gaz », « ble » : la regle des
# quatre lettres les ecartait, et la chaine Ukraine 2022 perdait ses mots-cles).
_SHORT_TERMS = frozenset({'gaz', 'ble', 'riz', 'yen', 'war', 'oil', 'gas'})


def _match_tokens(text: str) -> Set[str]:
    """Mots significatifs : 4 lettres et plus, sigles en capitales (3 lettres et plus)
    et termes courts du domaine (gaz, ble...).

    Un mot compose est aussi pris en entier (« semi-conducteurs » donne
    « semi », « conducteur » et « semiconducteur »), le pluriel est ramene
    au singulier et chaque variante a son terme pivot (_TERM_EQUIVALENTS),
    pour que le texte d'une chaine retrouve les noeuds du graphe.
    """
    import re
    text = re.sub(r"\b[lL]['’][oO]r\b", ' gold ', text or '')   # « l'or », pas « or » conjonction
    words = re.findall(r"[A-Za-zÀ-ÿ0-9]+", text)
    words += [w.replace('-', '') for w in re.findall(r"[A-Za-zÀ-ÿ0-9]+(?:-[A-Za-zÀ-ÿ0-9]+)+", text)]
    tokens = set()
    for word in words:
        plain = _strip_accents(word)
        low = plain.lower()
        if low in _MATCH_STOPWORDS or low.isdigit():
            continue
        if len(low) >= 4 or low in _SHORT_TERMS or (len(plain) >= 3 and plain.isupper()):
            stem = _stem(low)
            stem = _TERM_EQUIVALENTS.get(stem, _TERM_EQUIVALENTS.get(low, stem))
            if stem not in _MATCH_STOPWORDS:
                tokens.add(stem)
    return tokens


class _NodeMatcher:
    """Associe un texte (cause, effet) au noeud qui partage le plus de mots significatifs."""

    def __init__(self, nodes: List[Dict], exclude_types=('causal',)):
        self._index = []
        for n in nodes:
            if n.get('type') in exclude_types:
                continue
            # _match_terms : vocabulaire complementaire du noeud (cle et libelle
            # anglais d'une serie de marche : « Or » seul n'a pas de mot significatif)
            toks = _match_tokens(f"{n.get('label', '')} {n.get('blurb', '')} {n.get('_match_terms', '')}")
            if toks:
                self._index.append((n['id'], toks, float(n.get('value') or 0)))

    def ranked(self, text: str, exclude: Set[str] = frozenset(),
               keywords: Optional[List[str]] = None) -> List[Tuple[str, int, int, int]]:
        """Noeuds atteignant le seuil, du plus au moins pertinent :
        (id, score, mots-cles atteints, mots partages avec le texte).

        Les mots-cles d'une chaine valent pour ses deux cotes. Le noeud qui partage des
        mots avec le texte lui-meme (la cause, ou l'effet) passe donc devant celui que
        seuls les mots-cles atteignent : « semi-conducteur » et « chip » ne doivent pas
        faire du secteur des semi-conducteurs la cause de l'escalade autour de Taiwan.
        Puis le score, puis la valeur du noeud.
        """
        text_toks = _match_tokens(text)
        # Un mot-cle de plusieurs mots (« carry trade », « flight to safety ») ne
        # compte que si tous ses mots sont presents : « trade » ou « safety » seuls
        # rattachaient la chaine a n'importe quel cluster.
        phrases = []
        for kw in keywords or []:
            toks = frozenset(_match_tokens(str(kw)))
            if toks and toks not in phrases:
                phrases.append(toks)
        scored = []
        for nid, ntoks, value in self._index:
            if nid in exclude:
                continue
            matched = [p for p in phrases if p <= ntoks]
            covered = frozenset().union(*matched) if matched else frozenset()
            score = _KEYWORD_WEIGHT * len(matched) + len((text_toks & ntoks) - covered)
            if score >= _MIN_SHARED_TOKENS:
                shared = len(text_toks & ntoks)
                scored.append(((shared, score, value), nid, score, len(matched), shared))
        scored.sort(key=lambda s: s[0], reverse=True)
        return [(nid, score, n_kw, shared) for _, nid, score, n_kw, shared in scored]

    def best(self, text: str, exclude: Set[str] = frozenset(),
             keywords: Optional[List[str]] = None) -> Optional[str]:
        ranked = self.ranked(text, exclude=exclude, keywords=keywords)
        return ranked[0][0] if ranked else None

    def tokens(self, node_id: str) -> Set[str]:
        for nid, toks, _value in self._index:
            if nid == node_id:
                return toks
        return set()


def sanction_hits_market(event: Dict, market_label: str, names: Optional[Dict[str, str]] = None) -> bool:
    """Une sanction vise-t-elle un producteur de ce marché de l'énergie ? Producteurs : zones d'exposition du Trade-Bot
    (WTI, BRENT, NAT_GAS) ; cible : pays nommé après « contre », « visant », « against », « targeting »."""
    from Flask.lib.omega_zones import sanction_targets
    try:
        from Flask.modules.tradebot.config import GEO_EXPOSURE_ZONES
    except Exception:
        return False
    label = market_label.lower()
    keys = (['WTI'] if 'wti' in label else []) + (['BRENT'] if 'brent' in label else []) + \
        (['NAT_GAS'] if ('gaz' in label or 'gas' in label) else [])
    if not keys:                               # « pétrole » sans précision : les deux bruts
        keys = ['WTI', 'BRENT']
    producers = {cc for k in keys for cc in GEO_EXPOSURE_ZONES.get(k, [])}
    return bool(set(sanction_targets(event.get('label', ''), names)) & producers)


def _export_of_material(event: Dict) -> bool:
    """Contrôle à l'exportation d'un matériau nommé (pas du pétrole ni du gaz) ?"""
    from Flask.lib.omega_zones import is_export_control
    return is_export_control(event.get('label')) and bool(materials_named(event.get('label')))


def event_can_trigger(node: Optional[Dict], cause_text: str, names: Optional[Dict[str, str]] = None) -> bool:
    """Un événement ne déclenche une chaîne rédigée que s'il se produit là où la chaîne place sa cause : un pays nommé en
    commun entre l'événement (lieu, titre) et la cause (audit, addendum 62). Les autres nœuds (séries, indices) ne sont
    pas concernés. Relevé du 01/11/2026 : « Vote de l'ONU sur l'embargo américain contre Cuba » déclenchait « Embargo OPEP
    suite à la guerre du Kippour » par le seul mot « embargo », et « Déploiement militaire en Colombie » l'escalade
    militaire chinoise autour de Taïwan."""
    if not node or node.get('type') != 'event':
        return True
    from Flask.lib.omega_zones import countries_in, countries_named, theatres_in
    cause = set(countries_in(cause_text, names))
    # Un détroit, une mer ou une région précise est un lieu commun (addendum 75) : « Hormuz » ne nomme aucun pays, et la
    # seule règle des pays empêchait « Attaques de navires dans le détroit d'Hormuz » de déclencher la chaîne d'Ormuz
    cause_places = theatres_in(cause_text, names)
    if not cause and not cause_places:
        return False                      # cause sans lieu : un événement ne peut pas en établir l'occurrence
    where = set(countries_named(node.get('location', ''), names)) | set(countries_in(node.get('label', ''), names))
    where_places = theatres_in(node.get('location', ''), names) | theatres_in(node.get('label', ''), names)
    return bool(cause & where) or bool(cause_places & where_places)


# ── Sens des chaines causales, lu dans leur texte (methodologie §5.7) ────────
# Une chaine de l'Archiviste dit dans quel sens son effet porte : « Explosion prix
# gaz » fait monter le gaz, « crash tech » fait baisser la technologie. Le sens se
# lit dans la proposition qui nomme le noeud vise, selon la nature du noeud :
#   - noeud de prix (cours, secteur coté) : mots de hausse ou de baisse ;
#   - noeud de risque (evenement, stress, risque d'approvisionnement) : une crise
#     l'accroit, sauf mots de desescalade (apaisement, treve...).
_UP_WORDS = frozenset('''
    hausse explosion flambee envolee quadruplement doublement triplement rally
    rebond surchauffe prime augmentation montee record spike surge rise soar
    essor rencherissement
'''.split())
_DOWN_WORDS = frozenset('''
    baisse chute crash krach effondrement recession compression contraction recul
    repli decrochage plongeon vente deleveraging liquidation faillite defaut
    deflation inversion fall drop slump
'''.split())
_DEESCALATION_WORDS = frozenset('apaisement detente desescalade accalmie normalisation treve cessez'.split())

# Noeuds de prix : cours suivis par OMEGA (hors VIX, mesure de peur), series de
# resonance cotees, secteurs (actions du secteur). Tous les autres sont des noeuds
# de risque ou d'attention.
_PRICE_SERIES = frozenset({'gold_price', 'oil_brent', 'natural_gas', 'copper', 'dgs10', 't10y2y_spread'})


# Poids conflit → marchés de la matrice de propagation (0,75), mesuré par canaux (étude du 15/11/2026, addendum 111 ;
# décisions de l'auteur du 15/11/2026, protocole `archive/protocols/conflict_channels.md`, C5, lecture « ensemble ») :
# - il ne vaut que pour un conflit (`conflict_escalation`) : les autres types d'événements (élection, troubles, sanctions,
#   crise politique ou diplomatique, choc de marché, crise énergétique), non mesurés, ne le reçoivent plus ;
# - un canal non soutenu par l'étude ne reçoit plus de résonance d'un conflit (absent, jamais un poids supposé) : la
#   volatilité (VIX, Fear & Greed), les hydrocarbures (Brent, WTI, gaz naturel), les valeurs refuges (or, argent) et
#   les actions mondiales (S&P 500, Euro Stoxx, assimilés à l'ACWI). Les nœuds proches sont assimilés à leur canal
#   mesuré (décision de l'auteur : hydrocarbures ensemble, valeurs refuges ensemble) ;
# - le dollar (indice, EUR/USD) est publié hors usage : inchangé ; les canaux non mesurés (taux, bitcoin, cuivre) gardent
#   le poids, marqué « non mesuré ».
CONFLICT_CHANNELS_NOT_SUPPORTED = frozenset({
    'mkt_vix', 'res_vix', 'fin_fear_greed', 'res_fear_and_greed',
    'mkt_brent', 'mkt_wti', 'mkt_natgas', 'res_oil_brent', 'res_natural_gas',
    'mkt_gold', 'mkt_silver', 'res_gold_price',
    'mkt_sp500', 'mkt_euro_stoxx',
})
CONFLICT_CHANNELS_OUT_OF_USE = frozenset({'mkt_usd_index', 'mkt_eur_usd'})


def conflict_market_propagation(src: Dict, tgt: Dict, props: Optional[Dict]) -> Tuple[Optional[Dict], str]:
    """(paramètres de propagation à inscrire, statut) d'un lien événement → nœud financier. `props` : ceux de la
    matrice pour (conflict, financial). Statuts : 'hors_conflit' (pas de paramètres de la matrice : le lien garde son
    poids propre, comme tout lien hors de la matrice), 'non_soutenu' (aucune résonance), 'hors_usage', 'non_mesure',
    'soutenu' (aucun canal de l'étude ne l'est aujourd'hui pour l'ensemble)."""
    etype = src.get('_etype') or src.get('event_type')
    if etype != 'conflict_escalation':
        return None, 'hors_conflit'
    nid = tgt.get('id', '')
    if nid in CONFLICT_CHANNELS_NOT_SUPPORTED:
        return None, 'non_soutenu'
    if nid in CONFLICT_CHANNELS_OUT_OF_USE:
        return props, 'hors_usage'
    return props, 'non_mesure'


def _val(node: Optional[Dict]) -> float:
    """Valeur mesurée d'un nœud pour un poids de lien, NaN si elle manque (O2) : un poids qui en dépend devient NaN et
    son lien n'est pas créé (filtre final de build_omega_graph). Avant : des valeurs par défaut (0,3 à 0,6)."""
    import math
    v = node.get('value') if isinstance(node, dict) else None
    return float(v) if isinstance(v, (int, float)) else math.nan


def _node_space(node: Dict) -> str:
    nid = node.get('id', '')
    if nid.startswith('mkt_'):
        key = nid[4:]
        return 'price' if key in _METRIC_LABELS and key != 'vix' else 'risk'
    if nid.startswith('res_'):
        return 'price' if nid[4:] in _PRICE_SERIES else 'risk'
    if nid.startswith('sector_'):
        return 'price'
    return 'risk'


# ── O1 (audit OMEGA du 22/10/2026) : des preuves qui mesurent un changement ──────────────────────────────────────────

# Anomalie radio : le détecteur SDR qualifie lui-même l'ampleur (rapport au nombre habituel de signaux). La preuve vaut
# ce niveau pondéré par la confiance de détection ; une anomalie mineure n'en est pas une. Avant : la confiance seule
# (0,88 pour toutes, que l'anomalie soit « ×0,67 mineure » ou « ×3,33 majeure »).
RADIO_LEVEL_WEIGHT = {'major': 0.8, 'moderate': 0.6, 'minor': 0.0}

# TANKAN : enquête trimestrielle de la BOJ, publiée au début du trimestre suivant (mi-décembre pour le quatrième). Sa
# variation d'un trimestre à l'autre n'est une nouvelle que dans les semaines qui entourent sa publication.
TANKAN_WINDOW_BEFORE_DAYS, TANKAN_WINDOW_AFTER_DAYS = 30, 45


def radio_evidence(signals, confidence) -> Optional[float]:
    """Preuve d'une anomalie radio d'après les signaux de l'événement Oracle (« level:major », « ratio:3.33 ») ; None
    si le niveau est illisible (pas de preuve fabriquée)."""
    if isinstance(signals, str):
        try:
            signals = json.loads(signals)
        except (TypeError, ValueError):
            signals = []
    level = next((s.split(':', 1)[1] for s in signals or [] if isinstance(s, str) and s.startswith('level:')), None)
    if level not in RADIO_LEVEL_WEIGHT or not isinstance(confidence, (int, float)):
        return None
    return round(RADIO_LEVEL_WEIGHT[level] * min(1.0, float(confidence)), 3)


def _quarter_end(code) -> Optional[datetime]:
    """Fin du trimestre d'une date BOJ « AAAATT » (202603 = troisième trimestre 2026)."""
    text = str(code or '')
    if len(text) != 6 or not text.isdigit() or not 1 <= int(text[4:]) <= 4:
        return None
    from datetime import timedelta
    year, q = int(text[:4]), int(text[4:])
    return datetime(year + (q == 4), 1 if q == 4 else 3 * q + 1, 1) - timedelta(days=1)


def tankan_evidence(tankan: Dict, today: Optional[datetime] = None) -> Optional[float]:
    """Variation du TANKAN sur un trimestre, ramenée à ±1 (50 points), dans la fenêtre de sa publication ; None hors
    fenêtre, sans trimestre précédent ou à date illisible. Avant (jusqu'au 22/10/2026) : le niveau (+24 → 0,48), source
    active à chaque balayage pendant tout le trimestre."""
    from datetime import timedelta
    value, previous = tankan.get('value'), tankan.get('previous')
    end = _quarter_end(tankan.get('date'))
    if not isinstance(value, (int, float)) or not isinstance(previous, (int, float)) or end is None:
        return None
    today = today or datetime.utcnow()
    if not (end - timedelta(days=TANKAN_WINDOW_BEFORE_DAYS) <= today <= end + timedelta(days=TANKAN_WINDOW_AFTER_DAYS)):
        return None
    return round(max(-1.0, min(1.0, (float(value) - float(previous)) / 50)), 3)


# ── O2 (audit OMEGA du 22/10/2026) : le câblage ──────────────────────────────────────────────────────────────────────

# Entrée des événements Oracle : des places réservées aux événements géopolitiques, fusionnés par zone et par type (une
# source par histoire), et quelques places pour les capteurs. Avant : les 15 plus persistants, toutes familles mêlées ;
# le 22/10/2026, 13 sur 15 étaient des anomalies radio, il restait Gaza et Israël (deux sources pour une guerre).
GEO_EVENT_TYPES = {'conflict_escalation', 'sanctions_pressure', 'diplomatic_crisis', 'social_unrest', 'energy_crisis',
                   'market_shock', 'political_crisis'}
# Rendez-vous (27/10/2026) : une élection est datée, sans direction (décision C de l'auteur du 25/10/2026). Elle entre
# dans le graphe, fusionnée par histoire, avec une variation nulle : visible, reliée à son pays, sans pousser aucun actif.
RENDEZVOUS_EVENT_TYPES = {'election'}
MAX_GEO_EVENTS, MAX_SENSOR_EVENTS, MAX_RENDEZVOUS_EVENTS = 15, 5, 5

# Fraîcheur d'une histoire (décision de l'auteur, 22/10/2026) : sa preuve décroît avec une demi-vie de 7 jours, sauf
# sursaut de signaux (les dernières 24 h au-dessus de son rythme des 7 jours précédents), qui rend son poids à une
# escalade soudaine d'une histoire ancienne. Âge et signaux sont ceux de l'histoire entière (tous ses événements actifs,
# `oracle_db.get_story_activity`) : le détecteur crée un nouvel événement par jour pour la même guerre.
EVENT_HALF_LIFE_DAYS = 7.0


def event_evidence(confidence, age_days, signals_24h=None, signals_prev_7d=None, window_days=None):
    """(preuve, base) d'une histoire géopolitique : confiance × max(2^(-âge/7 j), sursaut). Le sursaut vaut
    (s24 − r) / (r + 1), borné à [0, 1], r étant le rythme quotidien des 7 jours précédents, rapporté aux jours que
    cette fenêtre couvre vraiment : `window_days` (base de l'Oracle : après la naissance de l'histoire et le début de
    la série de signaux comparable), à défaut l'âge − 1, au plus 7. Moins d'un jour de rythme passé : pas de sursaut
    mesurable, seule la décroissance joue (base 'decroissance'), comme sans comptage de signaux. None si la confiance
    ou l'âge manquent."""
    if not isinstance(confidence, (int, float)) or not isinstance(age_days, (int, float)):
        return None, 'absent'
    decay = 2 ** (-max(0.0, float(age_days)) / EVENT_HALF_LIFE_DAYS)
    surge = None
    window = min(7.0, float(window_days) if isinstance(window_days, (int, float)) else float(age_days) - 1.0)
    if isinstance(signals_24h, (int, float)) and isinstance(signals_prev_7d, (int, float)) and window >= 1.0:
        rate = float(signals_prev_7d) / window
        surge = max(0.0, min(1.0, (float(signals_24h) - rate) / (rate + 1.0)))
    factor, basis = (surge, 'sursaut') if surge is not None and surge > decay else (decay, 'decroissance')
    return round(min(1.0, float(confidence)) * factor, 3), basis


def story_stats(rows: List[Dict], names: Optional[Dict[str, str]] = None) -> Dict[tuple, Dict]:
    """Âge et signaux par histoire (zone, type) : l'âge du plus ancien événement et la plus longue fenêtre de rythme
    passé, les signaux additionnés (graphies et lieux d'une même zone réunis). Un champ absent de toutes les lignes
    reste None."""
    from Flask.lib.omega_zones import dedup_key
    stats: Dict[tuple, Dict] = {}
    for r in rows:
        s = stats.setdefault(dedup_key(r, names), {'age_days': None, 'signals_24h': None, 'signals_prev_7d': None,
                                                     'prev_window_days': None})
        for field in ('age_days', 'prev_window_days'):          # l'histoire existe depuis son plus ancien lieu
            v = r.get(field)
            if isinstance(v, (int, float)):
                s[field] = v if s[field] is None else max(s[field], v)
        for field in ('signals_24h', 'signals_prev_7d'):
            v = r.get(field)
            if isinstance(v, (int, float)):
                s[field] = (s[field] or 0) + v
    return stats


def _is_sensor_event(etype) -> bool:
    return str(etype or '') not in GEO_EVENT_TYPES | RENDEZVOUS_EVENT_TYPES


def select_events(events: List[Dict], activity: Optional[List[Dict]] = None) -> List[Dict]:
    """Événements retenus pour le graphe : géopolitiques fusionnés par histoire (zone, type), puis capteurs, chacun dans
    son quota. La preuve de chaque histoire est calculée ici (`_evidence`, `_evidence_basis`) sur son âge et ses signaux
    entiers : `activity` (toutes ses lignes, `oracle_db.get_story_activity`), à défaut les événements reçus
    (`_activity_scope` le dit). Le retenu de chaque histoire est son événement le plus confiant, puis le plus récent."""
    from Flask.lib.omega_zones import dedup_key, merge_events
    names = _country_names()
    geo, sensors, rendezvous = [], [], []
    for evt in events:
        if _is_sensor_event(evt.get('type')):
            sensors.append(evt)
            continue
        if evt.get('type') in RENDEZVOUS_EVENT_TYPES:
            rendezvous.append(dict(evt, _rank=(evt.get('confidence') or 0, -(evt.get('age_days') or 0))))
            continue
        e = dict(evt)
        age = e.get('age_days')
        e['_rank'] = (e.get('confidence') or 0, -age if isinstance(age, (int, float)) else 0)
        geo.append(e)
    from_events = story_stats(geo, names)
    from_activity = story_stats(activity, names) if activity else {}
    kept = []
    for head in merge_events(geo, '_rank', names):
        key = dedup_key(head, names)
        stats = from_activity.get(key)
        head['_activity_scope'] = 'histoire' if stats else 'evenements_recus'
        stats = stats or from_events.get(key) or {}
        head['story_age_days'] = stats.get('age_days')
        head['signals_24h'], head['signals_prev_7d'] = stats.get('signals_24h'), stats.get('signals_prev_7d')
        head['_evidence'], head['_evidence_basis'] = event_evidence(head.get('confidence'), stats.get('age_days'),
                                                                   head['signals_24h'], head['signals_prev_7d'],
                                                                   stats.get('prev_window_days'))
        if head['_evidence']:
            kept.append(head)
    kept.sort(key=lambda e: e['_evidence'], reverse=True)
    sensors.sort(key=lambda e: e.get('persistence_score') or 0, reverse=True)
    dated = merge_events(rendezvous, '_rank', names)
    dated.sort(key=lambda e: e['_rank'], reverse=True)
    return kept[:MAX_GEO_EVENTS] + sensors[:MAX_SENSOR_EVENTS] + dated[:MAX_RENDEZVOUS_EVENTS]


# Points chauds (décision de l'auteur, 23/10/2026) : un conflit reste présent tant que son activité mesurée ne retombe
# pas, même quand la presse s'en lasse (« comme un herpès : sans poussée, on sait qu'il est là »). Mesure : l'indice de
# conflit par pays de l'Investo-Meter (investo:conflict_index). Le nœud de fond (couche lente) nourrit les canaux
# structurels (demande de défense, corridors bordés, matériaux des pays producteurs), jamais les marchés d'actions du
# pays (son niveau est connu des marchés ; le choc passe par les histoires).
# Correctif du 24/10/2026 (décisions b et c de l'auteur) : un point chaud exige un conflit armé au sens de l'UCDP, et son
# poids ne compte que la violence meurtrière et le plancher. La violence criminelle sans conflit codé par l'UCDP (Brésil,
# Mexique) reste dans l'indice de risque pays, pas dans les points chauds ; l'agitation seule n'en fait jamais un.
HOTSPOT_MIN_SCORE = 28.3          # seuil UCDP du conflit armé (25 morts par an) sur l'échelle de l'indice
HOTSPOT_MAX_AGE_DAYS = 3.0        # tâche quotidienne : au-delà, l'indice est périmé et ne fait aucun nœud
# Âge maximal des données d'un pays (addendum 78) : l'indice est recalculé chaque jour, mais quand ACLED ne répond pas il
# reprend la valeur de la veille, ou lit un cache disque ; au-delà de 45 jours, ses données ne couvrent plus le mois de
# référence. Une valeur reprise sans date (indices d'avant la datation) ne fait aucun nœud.
HOTSPOT_DATA_MAX_AGE_DAYS = 45.0
# Poussée d'un point chaud (addendum 79) : l'escalade, pas le niveau. Le niveau d'une guerre est connu des marchés ; le
# relevé du 04/11/2026 montrait onze hausses de matières premières sur douze tirées de niveaux de conflits stables
# (Nigéria 83 : +0,834 au Brent chaque jour). Même seuil et même échelle que l'agitation de l'indice : |z| >= 2,
# intensité z / 3 bornée à 1, dans les deux sens (une désescalade pousse à l'inverse).
HOTSPOT_ESCALATION_Z = 2.0
HOTSPOT_ESCALATION_SCALE = 3.0


def _escalation_note(entry: Dict) -> str:
    esc = entry.get('escalation') or {}
    z = _num(esc.get('z'))
    return f", écart {z:+.1f} σ en {esc.get('month')}" if z is not None else ''


def hotspot_push(entry: Dict) -> float:
    """Poussée d'un point chaud : l'écart de ses morts à sa propre normale, 0 sous le seuil ou sans mesure. Une
    escalade pousse dès le premier mois ; une désescalade seulement si le mois d'avant l'était aussi (décision de
    l'auteur du 05/11/2026, addendum 81) : une sous-déclaration (Burkina Faso, 30 morts en septembre 2026 contre une
    médiane de 338,5, blackout médiatique) ou l'accalmie d'un cessez-le-feu ne sont pas, seules, un apaisement."""
    esc = entry.get('escalation') or {}
    z = _num(esc.get('z'))
    if z is None or abs(z) < HOTSPOT_ESCALATION_Z:
        return 0.0
    if z < 0:
        previous = _num(esc.get('z_previous'))
        if previous is None or previous > -HOTSPOT_ESCALATION_Z:
            return 0.0
    return round(max(-1.0, min(1.0, z / HOTSPOT_ESCALATION_SCALE)), 3)
# Canal direct « offre du producteur » (décision de l'auteur, 24/10/2026) : seule une guerre sur le territoire (seuil UCDP
# de la guerre, 1 000 morts par an = 60) menace la production du pays. Une guerre menée à l'étranger (frappes des
# États-Unis et du Royaume-Uni au Yémen) atteint l'agriculture par les intrants (gaz, engrais, diesel), canal distinct.
HOTSPOT_SUPPLY_MIN = 60.0


def war_territories(nodes: List[Dict]) -> Optional[Set[str]]:
    """Pays dont la violence mesurée sur le territoire atteint le seuil de guerre (points chauds `territory_war`) ; None
    quand le graphe ne porte aucun point chaud (indice de conflit absent ou périmé, signalé par `hotspots.status`) :
    l'intensité n'est alors pas mesurée et seule la règle de type s'applique."""
    hot = [n for n in nodes if str(n.get('id', '')).startswith('hotspot_')]
    if not hot:
        return None
    return {n['id'][len('hotspot_'):] for n in hot if n.get('territory_war')}


# Troubles sociaux (décision de l'auteur du 01/11/2026, addendum 63) : effets marginaux tant qu'ils ne durent pas ; à
# partir de 14 jours d'une même histoire, ils perturbent les flux (grèves, voies de communication)
UNREST_DURABLE_DAYS = 14


def unrest_durable(node: Dict) -> bool:
    """Une histoire de troubles sociaux active depuis au moins UNREST_DURABLE_DAYS jours (âge de l'histoire entière)."""
    age = node.get('age_days')
    return isinstance(age, (int, float)) and not isinstance(age, bool) and age >= UNREST_DURABLE_DAYS


def carries_supply_risk(node: Dict, war: Optional[Set[str]] = None, countries: Optional[List[str]] = None) -> bool:
    """Un événement peut-il porter un risque d'offre chez le pays producteur qu'il nomme ? Non pour les troubles sociaux
    (une manifestation ne coupe pas une récolte : leurs effets passent par la logistique et l'énergie, décision de
    l'auteur du 24/10/2026) ; pour un point chaud, seulement si la violence sur le territoire atteint le seuil de guerre.
    Une histoire de conflit, seulement dans un pays en guerre mesurée (`war`, décision de l'auteur du 25/10/2026) : un
    attentat isolé ne coupe pas une récolte ; ses effets passent par les relations entre États (rupture diplomatique,
    mesures), que suivent les mesures d'État et le détecteur de bascule. Sans l'ensemble `war` (indice de conflit absent
    du graphe, ou appel hors du graphe), seule la règle de type s'applique."""
    # Le graphe publié (lu par les directions) a perdu ses champs internes : le type public est event_type
    etype = node.get('_etype') or node.get('event_type')
    if etype == 'social_unrest':
        return unrest_durable(node)          # durables, ils perturbent les flux du pays (01/11/2026)
    if etype in ('political_crisis', 'election'):
        return False
    if node.get('layer') == 'fond':
        return bool(node.get('territory_war'))
    if war is not None:
        return bool(set(countries or []) & war)
    return True


def _num(v) -> Optional[float]:
    return float(v) if isinstance(v, (int, float)) else None


def hotspot_armed(cc: str, entry: Dict, countries: Dict[str, Dict]) -> Optional[str]:
    """Raison pour laquelle le pays est en conflit armé, ou None. Partie principale à un conflit actif de l'UCDP
    (plancher ≥ 28,3) ; ou violence meurtrière ≥ 28,3 sur un territoire du même théâtre qu'un État partie : l'UCDP code le
    lieu des guerres d'Israël contre le Hamas et le Hezbollah en Israël (gwno_loc 666), la Palestine et le Liban n'y ont
    ni plancher ni lieu propre (UCDP/PRIO ACD 26.1, année 2025)."""
    from Flask.lib.omega_zones import THEATRES, _country_zone
    floor, lethal = _num(entry.get('floor')), _num(entry.get('lethal'))
    if floor is not None and floor >= HOTSPOT_MIN_SCORE:
        return 'partie'
    if lethal is None or lethal < HOTSPOT_MIN_SCORE:
        return None
    zone = _country_zone().get(cc)
    if zone not in THEATRES:
        return None
    parties = [o for o in THEATRES[zone]['countries'] if o != cc and isinstance(countries.get(o), dict)
               and (_num(countries[o].get('floor')) or 0.0) >= HOTSPOT_MIN_SCORE]
    return f'theatre:{zone}' if parties else None


def hotspot_nodes(index: Optional[Dict], names: Optional[Dict[str, str]] = None,
                  now: Optional[datetime] = None) -> Tuple[List[Dict], Dict]:
    """Nœuds de fond des pays en conflit armé selon l'indice de conflit, et l'état de la source (absente, périmée,
    mesurée). Poids = max(violence meurtrière, plancher) / 100 ; un pays sans ces termes n'est pas un point chaud ; aucune
    valeur n'est inventée."""
    from Flask.lib.omega_zones import EXTRA_NAMES, zone_of
    if not isinstance(index, dict) or not isinstance(index.get('countries'), dict):
        return [], {'status': 'absent'}
    computed = str(index.get('computed_at') or '')
    try:
        written = datetime.fromisoformat(computed.replace('Z', ''))
    except ValueError:
        return [], {'status': 'absent', 'computed_at': computed or None}
    age_days = ((now or datetime.utcnow()) - written).total_seconds() / 86400
    if age_days > HOTSPOT_MAX_AGE_DAYS:
        return [], {'status': 'perime', 'computed_at': computed, 'age_days': round(age_days, 2)}
    names = names if names is not None else _country_names()
    countries = index['countries']
    nodes, excluded, outdated = [], [], []
    for cc, entry in sorted(countries.items()):
        if not isinstance(entry, dict):
            continue
        data_as_of = entry.get('data_as_of')
        if entry.get('stale') and not data_as_of:
            outdated.append(cc)                  # valeur reprise, d'âge inconnu
            continue
        if data_as_of:
            try:
                data_age = ((now or datetime.utcnow()) - datetime.fromisoformat(str(data_as_of).replace('Z', '')))
            except ValueError:
                outdated.append(cc)
                continue
            if data_age.total_seconds() / 86400 > HOTSPOT_DATA_MAX_AGE_DAYS:
                outdated.append(cc)
                continue
        armed = hotspot_armed(cc, entry, countries)
        if armed is None:
            if (_num(entry.get('score')) or 0.0) >= HOTSPOT_MIN_SCORE:
                excluded.append(cc)          # au-dessus du seuil de l'indice sans conflit armé (criminalité, agitation)
            continue
        level = max(v for v in (_num(entry.get('lethal')), _num(entry.get('floor'))) if v is not None)
        place = names.get(cc) or (EXTRA_NAMES.get(cc) or [cc])[0]
        weight = round(min(1.0, level / 100.0), 3)
        nodes.append({
            'id': f'hotspot_{cc}', 'type': 'event', 'domain': 'geopolitique',
            'label': f"Point chaud : {place} (conflit armé {level:.0f}{_escalation_note(entry)})",
            'value': weight, 'delta': hotspot_push(entry), 'location': place, 'zone': zone_of(place, names),
            'layer': 'fond', 'evidence_basis': 'fond_mesure', '_etype': 'conflict_escalation',
            'event_type': 'conflict_escalation',
            'territory_war': (_num(entry.get('lethal')) or 0.0) >= HOTSPOT_SUPPLY_MIN,
            'provenance': {'source': 'investo:conflict_index', 'computed_at': computed,
                           'reference_month': index.get('reference_month'), 'armed': armed,
                           'lethal': entry.get('lethal'), 'fatalities_12m': entry.get('fatalities_12m'),
                           'floor': entry.get('floor'), 'floor_conflict': entry.get('floor_conflict'),
                           'acled_report': bool(entry.get('stale')), 'data_as_of': data_as_of,
                           'escalation': entry.get('escalation')},
            'blurb': (f"Conflit armé mesuré ({place}) : violence meurtrière et plancher UCDP {level:.1f}/100. "
                      f"Fond (couche lente), indépendant de la presse ; seule l'escalade, écart des morts du dernier "
                      f"mois à leur normale de 24 mois, pousse les cours."),
        })
    return nodes, {'status': 'mesure', 'computed_at': computed, 'reference_month': index.get('reference_month'),
                   'count': len(nodes), 'excluded': excluded, 'outdated': outdated}


# Un conflit actif accroît la demande de défense (décision de l'auteur, 22/10/2026 : causalité attendue de toute chaîne
# de conflit). Poids prudent de classe C ; le bulletin d'OMEGA dira si ce sens se vérifie sur les marchés.
CONFLICT_DEFENSE_WEIGHT = 0.5


def conflict_demand_wiring(nodes: List[Dict]):
    """Liens signés conflit → secteur défense (`conflict_demand`, +) pour chaque conflit géopolitique du graphe. Le nœud
    secteur est créé s'il manque (il n'existe sinon que lorsqu'un matériau à risque l'alimente). Retourne (nœuds,
    liens)."""
    conflicts = [n for n in nodes if n.get('type') == 'event' and n.get('_etype') == 'conflict_escalation']
    if not conflicts:
        return [], []
    new_nodes = []
    if not any(n.get('id') == 'sector_defense' for n in nodes):
        new_nodes.append({'id': 'sector_defense', 'label': 'Defense', 'type': 'demand', 'value': None, 'delta': 0.0,
                          'domain': 'demand', 'location': '', '_sector': 'defense',
                          'blurb': 'Secteur défense : demande accrue par les conflits actifs.'})
    links = [{'source': n['id'], 'target': 'sector_defense', 'weight': CONFLICT_DEFENSE_WEIGHT,
              'type': 'conflict_demand', 'label': f"{n.get('label', n['id'])} → demande de défense"}
             for n in conflicts]
    # Exception de la défense (décision de l'auteur du 05/11/2026, addendum 79) : un point chaud ne pousse plus par son
    # niveau, sauf la demande de défense, que soutient toute guerre, même stable (une guerre installée produit sa propre
    # temporalité : l'Ukraine depuis quatre ans). Le niveau passe par un nœud de fond relié à la seule défense, sans
    # lieu : il n'atteint ni les marchés du pays, ni les corridors, ni les matières premières.
    for n in conflicts:
        level = n.get('value')
        if not str(n.get('id', '')).startswith('hotspot_') or not isinstance(level, (int, float)) or level <= 0:
            continue
        nid = f"niveau_{n['id']}"
        new_nodes.append({'id': nid, 'type': 'event', 'domain': 'geopolitique', 'layer': 'fond',
                          'label': f"{n.get('label', n['id'])}, niveau",
                          'value': level, 'delta': level,
                          'location': '', '_etype': 'conflict_level', 'event_type': 'conflict_level',
                          'evidence_basis': 'fond_mesure', 'provenance': n.get('provenance'),
                          'blurb': 'Niveau du conflit armé mesuré : soutient la seule demande de défense.'})
        links.append({'source': nid, 'target': 'sector_defense', 'weight': CONFLICT_DEFENSE_WEIGHT,
                      'type': 'conflict_demand',
                      'label': f"{n.get('label', n['id'])}, niveau → demande de défense"})
    return new_nodes, links


# ── Canal d'intrants (PR B2, décisions de l'auteur du 25/10/2026) ─────────────────────────────────────────────────────
# Une guerre, des sanctions ou un choc gazier atteignent l'agriculture par les intrants. Seules des mesures
# déclenchent : un choc de prix (variation sur 3 mois d'au moins 2 écarts-types de sa propre histoire, Pink Sheet),
# un décrochement mesuré de la part russe et biélorusse dans les importations d'un noyau occidental (lecture
# mensuelle COMTRADE), une mesure datée à venir (échéancier vérifié). Couche lente : en agriculture, les répercussions
# passent par les cycles de culture, à un an au moins (auteur).
INPUT_SHOCK_Z = 2.0               # règle des 2σ
INPUT_Z_SCALE = 4.0               # z = 4 donne la transmission entière
INPUT_SHIFT_MIN_PTS = 10.0        # décrochement minimal de la part russe et biélorusse (points, 3 mois sur un an)
INPUT_SHIFT_SCALE_PTS = 40.0
INPUT_GAS_TO_NITROGEN = 0.8       # le gaz fait l'essentiel du coût de l'ammoniac (coefficient de classe C)
# Besoins agronomiques (coefficients de classe C, validés par l'auteur) : blé, maïs, riz dépendent surtout de l'azote ;
# le soja, légumineuse qui fixe l'azote de l'air, de la potasse et du phosphate
CROP_NEEDS = {
    'wheat': {'nitrogen': 1.0, 'phosphate': 0.5, 'potash': 0.3},
    'maize': {'nitrogen': 1.0, 'phosphate': 0.5, 'potash': 0.5},
    'rice': {'nitrogen': 1.0, 'phosphate': 0.4, 'potash': 0.4},
    'soybean': {'nitrogen': 0.3, 'phosphate': 0.8, 'potash': 1.0},
}
CROP_LABELS = {'wheat': 'Blé', 'maize': 'Maïs', 'rice': 'Riz', 'soybean': 'Soja'}
INPUT_PRODUCTS = {
    'nitrogen': ('Engrais azotés', ('urea',), '3102'),
    'phosphate': ('Engrais phosphatés', ('dap', 'tsp'), '3105'),
    'potash': ('Potasse', ('potash',), '3104'),
}
INPUT_GAS = {'gas_eu': 'Gaz naturel (Europe)', 'gas_us': 'Gaz naturel (États-Unis)'}
_MEASURES_FILE = 'scheduled_measures.json'
RUSSIA_BELARUS = {'RU', 'BY'}                    # les producteurs suivis sont tous hors de ces deux origines
EU_DIRECTIONS = ('hausse', 'baisse')


def _z_delta(z) -> float:
    """Transmission d'un choc de prix : nulle sous 2 écarts-types, entière à 4."""
    if not isinstance(z, (int, float)) or abs(z) < INPUT_SHOCK_Z:
        return 0.0
    return round(math.copysign(min(1.0, abs(z) / INPUT_Z_SCALE), z), 3)


def scheduled_measures(path: Optional[str] = None) -> List[Dict]:
    """Échéancier des mesures commerciales datées (source institutionnelle, barème vérifié), lu tel quel ; vide sans
    fichier. Une échéance non vérifiée n'y figure pas."""
    import json as _json
    import os
    path = path or os.path.join(os.path.dirname(os.path.abspath(__file__)), _MEASURES_FILE)
    try:
        with open(path, encoding='utf-8') as f:
            return list((_json.load(f) or {}).get('measures') or [])
    except (OSError, ValueError):
        return []


def inputs_wiring(agri: Optional[Dict], flows: Optional[Dict], now: Optional[datetime] = None,
                  measures: Optional[List[Dict]] = None, horizon_days: int = 60, eu: Optional[Dict] = None):
    """Nœuds et liens signés du canal d'intrants. Retourne (nœuds, liens, méta).

    - choc de prix de l'urée, du DAP (à défaut TSP), de la potasse, du gaz (Europe, États-Unis) → nœud de fond
      `input_<produit>` ; le gaz alimente le coût des engrais azotés ;
    - engrais → cultures (`input_cost`, +, besoins agronomiques) et → producteurs hors Russie (`input_price`, +) ;
    - décrochement mesuré de la part russe et biélorusse dans un noyau occidental (UE des 27, États-Unis) → producteurs
      hors Russie (`input_substitution`, +) : l'offre n'est pas extensible ;
    - mesure datée dans les `horizon_days` jours → producteurs hors Russie (stockage avant la mesure, puis rupture) ;
    - mesures extraites des actes de l'UE (`eu`, economic:eu_measures:active) : un droit relevé sur des origines
      favorise les producteurs des autres origines, un droit abaissé ceux de l'origine (règle de l'auteur) ; poids
      calculé (variation en équivalent ad valorem / 25 points) ;
    - rendez-vous datés des actes (échéances, points de contrôle) : nœuds visibles, sans variation ni lien (aucune
      direction).

    Aucune valeur n'est inventée : un prix sans écart-type (histoire trop courte) ne déclenche rien, une part estimée
    (mois manquant) non plus ; une source absente ne fait aucun nœud et la méta le dit."""
    now = now or datetime.utcnow()
    nodes, links = [], []
    prices = (agri or {}).get('prices') or {}
    meta = {'prices': 'mesure' if prices else 'absent', 'flows': 'absent', 'shocks': [], 'shifts': [], 'measures': [],
            'rendezvous': []}
    origin_sectors = {}                               # nœuds de producteurs par origine (mesures des actes de l'UE)

    def node(nid, label, delta, value, provenance, blurb):
        nodes.append({'id': nid, 'type': 'event', 'domain': 'agriculture', 'label': label, 'value': value,
                      'delta': delta, 'location': '', 'layer': 'fond', 'fond_group': 'intrants',
                      'evidence_basis': 'intrants_mesures', '_etype': 'input_shock', 'event_type': 'input_shock',
                      'provenance': provenance, 'blurb': blurb})

    def reading(*names):
        for name in names:
            r = prices.get(name)
            if isinstance(r, dict) and r.get('z_3m') is not None:
                return name, r
        return None, None

    sectors = set()
    for product, (label, series, _hs) in INPUT_PRODUCTS.items():
        name, r = reading(*series)
        if r is None:
            continue
        delta = _z_delta(r['z_3m'])
        nid = f'input_{product}'
        node(nid, f"{label} : prix {r['change_3m']:+.0%} sur 3 mois (z {r['z_3m']:+.1f})", delta, r['z_3m'],
             {'source': 'economic:agri_inputs:signals', 'series': name, 'period': r.get('period'),
              'computed_at': (agri or {}).get('computed_at')},
             f"{label} ({name}, Pink Sheet de la Banque mondiale) : variation sur 3 mois en écarts-types de sa propre "
             f"histoire ; ne déclenche qu'au-delà de 2.")
        if delta:
            meta['shocks'].append({'product': product, 'series': name, 'z_3m': r['z_3m'], 'delta': delta})
        for crop, needs in CROP_NEEDS.items():
            links.append({'source': nid, 'target': f'crop_{crop}', 'weight': needs[product], 'type': 'input_cost',
                          'label': f"{label} → {CROP_LABELS[crop]} (besoin {needs[product]:.1f})"})
        links.append({'source': nid, 'target': f'sector_fertilizers_{product}', 'weight': 1.0, 'type': 'input_price',
                      'label': f"{label} → producteurs hors Russie"})
        sectors.add(product)
    for gas, label in INPUT_GAS.items():
        name, r = reading(gas)
        if r is None or 'nitrogen' not in sectors:
            continue
        nid = f'input_{gas}'
        delta = _z_delta(r['z_3m'])
        node(nid, f"{label} : prix {r['change_3m']:+.0%} sur 3 mois (z {r['z_3m']:+.1f})", delta, r['z_3m'],
             {'source': 'economic:agri_inputs:signals', 'series': gas, 'period': r.get('period'),
              'computed_at': (agri or {}).get('computed_at')},
             f"{label} : matière première des engrais azotés (ammoniac).")
        if delta:
            meta['shocks'].append({'product': gas, 'series': gas, 'z_3m': r['z_3m'], 'delta': delta})
        links.append({'source': nid, 'target': 'input_nitrogen', 'weight': INPUT_GAS_TO_NITROGEN,
                      'type': 'input_cost', 'label': f"{label} → engrais azotés"})

    monthly = (flows or {}).get('monthly') or {}
    if monthly.get('status') in ('ok', 'partiel'):
        meta['flows'] = 'mesure'
        for product, (label, _series, hs) in INPUT_PRODUCTS.items():
            worst = None
            for bloc in ('eu', 'us'):
                r = ((monthly.get('blocs') or {}).get(bloc) or {}).get(hs)
                d = (r or {}).get('delta_pts')          # mesuré seulement : une estimation ne déclenche rien
                if isinstance(d, (int, float)) and d <= -INPUT_SHIFT_MIN_PTS and (worst is None or d < worst[1]):
                    worst = (bloc, d, r)
            if worst is None:
                continue
            bloc, d, r = worst
            nid = f'input_supply_{product}'
            delta = round(min(1.0, abs(d) / INPUT_SHIFT_SCALE_PTS), 3)
            node(nid, f"{label} : part russe et biélorusse {r['share_rb_3m_prev_year']:.0%} → {r['share_rb_3m']:.0%} "
                      f"({bloc.upper()}, {d:+.1f} pts)", delta, d,
                 {'source': 'economic:agri_inputs:bloc_flows', 'bloc': bloc, 'latest': r.get('latest'),
                  'computed_at': (flows or {}).get('computed_at')},
                 f"{label} : l'importateur occidental se détourne de la Russie et de la Biélorussie (3 mois contre les "
                 f"mêmes mois un an plus tôt) ; l'offre n'est pas extensible, les autres producteurs y gagnent.")
            links.append({'source': nid, 'target': f'sector_fertilizers_{product}', 'weight': 1.0,
                          'type': 'input_substitution', 'label': f"{label} : substitution → producteurs hors Russie"})
            sectors.add(product)
            meta['shifts'].append({'product': product, 'bloc': bloc, 'delta_pts': d, 'delta': delta})
    elif flows:
        meta['flows'] = monthly.get('status') or 'absent'

    for m in measures if measures is not None else scheduled_measures():
        try:
            when = datetime.fromisoformat(str(m['date']))
        except (KeyError, ValueError):
            continue
        days = (when - now).total_seconds() / 86400
        weight = m.get('weight')
        if not (0 <= days <= horizon_days) or not isinstance(weight, (int, float)) or isinstance(weight, bool):
            continue                                  # une échéance sans poids déclaré ne compte pas
        for product in m.get('products') or []:
            if product not in INPUT_PRODUCTS:
                continue
            nid = f"measure_{m['id']}_{product}"
            delta = float(weight)                 # déclaré dans l'échéancier : ignorance large, sans sous-estimer (auteur)
            node(nid, f"Échéance {m['date']} : {m.get('label', m['id'])}", delta, round(days),
                 {'source': m.get('source'), 'reference': m.get('reference'), 'date': m['date']},
                 f"Mesure datée dans {days:.0f} jours ({m.get('label', m['id'])}) : stockage attendu avant, rupture "
                 f"après (juin 2025 avant le règlement (UE) 2025/1227).")
            links.append({'source': nid, 'target': f'sector_fertilizers_{product}', 'weight': 1.0,
                          'type': 'input_substitution', 'label': f"Échéance → producteurs hors Russie"})
            sectors.add(product)
            meta['measures'].append({'id': m['id'], 'product': product, 'days': round(days)})

    for m in (eu or {}).get('measures') or []:
        try:
            days = (datetime.fromisoformat(str(m['date'])) - now).total_seconds() / 86400
        except (KeyError, ValueError):
            continue
        product, weight, direction = m.get('product'), m.get('weight'), m.get('direction')
        origins = sorted(set(m.get('origins') or ()))
        if not (0 <= days <= horizon_days) or product not in INPUT_PRODUCTS or not origins \
                or not isinstance(weight, (int, float)) or isinstance(weight, bool) or direction not in EU_DIRECTIONS:
            continue                                  # hors horizon, sans origine ou sans poids : pas de direction
        if direction == 'hausse':
            if set(origins) <= RUSSIA_BELARUS:
                targets = [f'sector_fertilizers_{product}']
                sectors.add(product)
            else:
                targets = [f"sector_fertilizers_{product}_outside_{'_'.join(origins)}"]
                origin_sectors[targets[0]] = f"hors {', '.join(origins)}"
        else:
            targets = [f'sector_fertilizers_{product}_from_{iso}' for iso in origins]
            origin_sectors.update({t: f'origine {iso}' for t, iso in zip(targets, origins)})
        nid = f"measure_{m['id']}"
        node(nid, f"Échéance {m['date']} : règlement (UE) {m.get('act')}, art. {m.get('article')} ({product})",
             float(weight), round(days),
             {'source': m.get('source'), 'act': m.get('act'), 'article': m.get('article'), 'date': m['date'],
              'status': m.get('status'), 'delta_pts': m.get('delta_pts'), 'price': m.get('price'), 'fx': m.get('fx')},
             f"Droit {'relevé' if direction == 'hausse' else 'abaissé'} pour {', '.join(origins)} dans "
             f"{days:.0f} jours ({m.get('delta_pts'):+.1f} points en équivalent ad valorem) ; statut : "
             f"{m.get('status')}.")
        for target in targets:
            links.append({'source': nid, 'target': target, 'weight': 1.0, 'type': 'input_substitution',
                          'label': f"Acte de l'UE → producteurs ({'hors ' if direction == 'hausse' else ''}"
                                   f"{', '.join(origins)})"})
        meta['measures'].append({'id': m['id'], 'product': product, 'days': round(days), 'status': m.get('status'),
                                 'direction': direction, 'origins': origins})
    for r in (eu or {}).get('rendezvous') or []:
        try:
            days = (datetime.fromisoformat(str(r['date'])) - now).total_seconds() / 86400
        except (KeyError, ValueError):
            continue
        if not 0 <= days <= horizon_days:
            continue
        node(r['id'], f"Rendez-vous {r['date']} : règlement (UE) {r.get('act')}, art. {r.get('article')}", 0.0,
             round(days), {'source': r.get('source'), 'act': r.get('act'), 'article': r.get('article'),
                           'date': r['date'], 'role': r.get('role')},
             f"{r.get('text')} — rendez-vous daté, sans direction : son issue n'est pas connue.")
        meta['rendezvous'].append({k: r.get(k) for k in ('id', 'date', 'act', 'article', 'role', 'text', 'products',
                                                         'crops')})

    if any(l['type'] == 'input_cost' and l['target'].startswith('crop_') for l in links):
        for crop, label in CROP_LABELS.items():
            nodes.append({'id': f'crop_{crop}', 'type': 'demand', 'label': label, 'value': None, 'delta': 0.0,
                          'domain': 'agriculture', 'location': '',
                          'blurb': f"{label} : coût des intrants (engrais, gaz), à l'horizon de la récolte suivante."})
    for product in sorted(sectors):
        nodes.append({'id': f'sector_fertilizers_{product}', 'type': 'demand', 'domain': 'agriculture',
                      'label': f"Producteurs hors Russie : {INPUT_PRODUCTS[product][0].lower()}", 'value': None,
                      'delta': 0.0, 'location': '',
                      'blurb': 'Producteurs d\'engrais hors Russie et Biélorussie : gagnent quand l\'offre russe se '
                               'raréfie ou renchérit.'})
    for nid, scope in sorted(origin_sectors.items()):
        product = nid.split('_')[2]
        nodes.append({'id': nid, 'type': 'demand', 'domain': 'agriculture', 'value': None, 'delta': 0.0,
                      'label': f"Producteurs ({scope}) : {INPUT_PRODUCTS[product][0].lower()}", 'location': '',
                      'blurb': "Producteurs d'engrais visés par la règle de signe des actes de l'UE."})
    return nodes, links, meta


def corridor_wiring(nodes: List[Dict], corridors: Dict[str, Dict], producers: Dict[str, List[Dict]],
                    lsi_corridors: Optional[List[Dict]] = None, min_share: float = 0.10):
    """Nœuds de corridor et liens signés (O2) :

    - événement géopolitique → corridor (`corridor_disruption`, +) si la zone de l'événement borde un détroit de la
      route du corridor (lien par l'acteur réel : Gaza ne borde aucun détroit, le Yémen borde la route de Suez) ;
    - corridor → matériau (`corridor_supply`, +) pour les matériaux dont les pays d'origine du corridor sont
      producteurs (part ≥ 10 %, omega_knowledge.PRODUCERS), si la région de destination compte parmi celles du flux ;
      poids = part de production des pays d'origine.

    Les corridors sont la géographie des routes (référence statique) : leurs nœuds existent sans le LSI, qui ne leur
    apporte que son stress mesuré (affiché, jamais un poids). Retourne (nouveaux nœuds, liens)."""
    from Flask.lib.omega_zones import chokepoints_of, zone_of
    stress = {str(c.get('id', '')).upper(): c.get('stress') for c in (lsi_corridors or []) if isinstance(c, dict)}
    flux_by_material = {n.get('label', '').split('(')[0].strip().upper(): n
                        for n in nodes if n.get('type') == 'logistics' and n.get('id', '').startswith('flux_')}
    new_nodes, links = [], []
    for cid, spec in corridors.items():
        origin, dest = set(spec.get('origin') or ()), spec.get('destination')
        supplied = []
        for mat, prods in producers.items():
            share = sum(p.get('share', 0) for p in prods if p.get('country') in origin and p.get('share', 0) >= min_share)
            flux = flux_by_material.get(mat)
            if share and flux and dest in (flux.get('regions') or [flux.get('location')]):
                supplied.append((flux, round(min(1.0, share), 2)))
        node_id = f'corridor_{cid.lower()}'
        route = list(spec.get('route') or [])
        events = [n for n in nodes if n.get('type') == 'event' and not _is_sensor_event(n.get('_etype'))
                  and set(chokepoints_of(n.get('zone') or zone_of(n.get('location')))) & set(route)]
        if not supplied and not events:
            continue
        s = stress.get(cid.upper())
        new_nodes.append({
            'id': node_id, 'label': spec.get('label', cid), 'type': 'logistics',
            'value': round(min(1.0, s / 100), 3) if isinstance(s, (int, float)) else None,
            'stress': s, 'route': route, 'origin': sorted(origin), 'destination': dest, 'domain': 'strategic',
            'location': dest or '',
            'blurb': f"Corridor {spec.get('label', cid)} — route {' → '.join(route)}"
                     + (f", stress LSI {s}/100" if isinstance(s, (int, float)) else ', stress LSI non disponible') + '.',
        })
        for evt in events:
            # La route passe par le détroit que borde la zone : transmission entière (coefficient de classe C)
            links.append({'source': evt['id'], 'target': node_id, 'weight': 1.0, 'type': 'corridor_disruption',
                          'label': f"{evt.get('label', evt['id'])} → {spec.get('label', cid)}"})
        for flux, share in supplied:
            mat = flux.get('label', '').split('(')[0].strip().upper()
            region = REGIONAL_SCORE_REGIONS.get(dest)
            dependency = _import_dependency(mat, region)
            if dependency is None:
                # Sans score régional sourcé : le corridor atteint le matériau mondial, comme avant (addendum 83)
                label = f"{spec.get('label', cid)} → {flux.get('label', flux['id'])} (part {share:.0%})"
                links.append({'source': node_id, 'target': flux['id'], 'weight': share, 'type': 'corridor_supply',
                              'label': label})
                continue
            reg_id = _regional_node(flux, mat, region, dependency, new_nodes, links)
            weight = round(min(1.0, share * dependency), 2)
            links.append({'source': node_id, 'target': reg_id, 'weight': weight, 'type': 'regional_supply',
                          'label': f"{spec.get('label', cid)} → {mat} ({REGION_LABELS.get(region, region)}, part "
                                   f"{share:.0%} × dépendance {dependency:.0%})"})
    return new_nodes, links


# Régionalisation des matériaux (décision de l'auteur du 06/11/2026, addendum 83). Relevé du 05/11 : l'escalade du
# Yémen, par le corridor Chine → Europe, frappait le Nasdaq à pleine force (-1,52) par le gallium, alors que la route
# dessert l'Europe. Une route coupée atteint d'abord l'approvisionnement de sa région de destination, au prorata de la
# dépendance de cette région aux importations (fluxStrategiques.materials.region_scores : USGS 2024, EU Critical Raw
# Materials Act 2023, AIE 2024) ; les autres régions par le prix mondial (concurrence à l'achat d'une matière qui se
# raréfie), à GLOBAL_PRICE_COEF, coefficient de classe C fixé par l'auteur. Régions des corridors couvertes par un score
# exact : EU27 et Amériques (score des États-Unis) ; ailleurs, et pour les matériaux sans score régional, le corridor
# atteint le matériau mondial comme avant.
GLOBAL_PRICE_COEF = 0.5
REGIONAL_SCORE_REGIONS = {'EU27': 'EU27', 'AMERICAS': 'US'}
REGION_LABELS = {'EU27': 'UE-27', 'US': 'États-Unis', 'JP': 'Japon'}


def _regional_node(flux: Dict, mat: str, region: str, dependency: float, new_nodes: List[Dict],
                   links: List[Dict], existing: Optional[Set[str]] = None) -> str:
    """Nœud d'approvisionnement d'une région en un matériau (créé une fois, relié au prix mondial) ; retourne son id."""
    reg_id = f"appro_{region}_{flux['id']}"
    if reg_id in (existing or set()) or any(n['id'] == reg_id for n in new_nodes):
        return reg_id
    name = REGION_LABELS.get(region, region)
    new_nodes.append({
        'id': reg_id, 'type': 'logistics', 'value': None, 'delta': 0.0, 'domain': 'strategic',
        'label': f"{mat} — {name} (approvisionnement)", 'location': region, 'material': mat, 'supply_region': region,
        'blurb': f"Approvisionnement en {mat} de {name} : dépendance aux importations {dependency:.0%} "
                 f"(scores régionaux sourcés du module des matériaux stratégiques).",
    })
    links.append({'source': reg_id, 'target': flux['id'], 'weight': GLOBAL_PRICE_COEF, 'type': 'regional_price',
                  'label': f"{mat} : tension de {name} → prix mondial"})
    return reg_id


# ── Contrôles à l'exportation (décision de l'auteur du 06/11/2026, addendum 84) ─────────────────────────────────────
# Une restriction d'exportation d'un pays producteur vise des destinations : elle frappe l'approvisionnement de la
# région visée (au prorata de la part de production de l'émetteur et de la dépendance de la région), les autres régions
# par le prix mondial, comme une route coupée. Sans destination nommée, sans matériau nommé, ou si l'émetteur n'en est
# pas producteur (part ≥ 10 %), aucun lien (règle 8). Noms des matériaux : le nom seul, en français et en anglais ; pas
# les « chaînes d'usage » d'omega_aliases (« batteries » n'est pas le lithium dans un titre d'exportation), ni « terres
# rares », qui ne nomme aucun élément.
EXPORT_MATERIAL_NAMES = {
    'GALLIUM': ('gallium',), 'GERMANIUM': ('germanium',), 'ANTIMONY': ('antimoine', 'antimony'),
    'TUNGSTEN': ('tungstene', 'tungsten'), 'GRAPHITE': ('graphite',), 'INDIUM': ('indium',),
    'NEODYMIUM': ('neodyme', 'neodymium'), 'DYSPROSIUM': ('dysprosium',), 'TERBIUM': ('terbium',),
    'PRASEODYMIUM': ('praseodyme', 'praseodymium'), 'EUROPIUM': ('europium',), 'LANTHANUM': ('lanthane', 'lanthanum'),
    'CERIUM': ('cerium',), 'ARSENIC': ('arsenic',), 'SELENIUM': ('selenium',), 'TELLURIUM': ('tellure', 'tellurium'),
    'SILICON': ('silicium', 'silicon'), 'LITHIUM': ('lithium',), 'COBALT': ('cobalt',), 'NICKEL': ('nickel',),
    'MANGANESE': ('manganese',), 'COPPER': ('cuivre', 'copper'), 'URANIUM': ('uranium',),
}
EXPORT_REGIONS = {'EU': 'EU27', 'US': 'US', 'JP': 'JP'}   # régions des scores régionaux (UE-27 : EU et ses membres)
# Rendez-vous datés des contrôles à l'exportation : visibles dans les dossiers, sans direction (leur issue n'est pas
# connue). Sources : Reuters, 09/11/2025 (repris par Fastmarkets et Compound Semiconductor).
EXPORT_CONTROL_RENDEZVOUS = [
    {'id': 'rdv_cn_export_ga_ge_sb_2026_11_27', 'date': '2026-11-27', 'issuer': 'CN', 'targets': ['US'],
     'materials': ['GALLIUM', 'GERMANIUM', 'ANTIMONY'],
     'act': "Chine, ministère du Commerce : suspension (09/11/2025) de l'interdiction d'exporter vers les États-Unis "
            "(décembre 2024)",
     'text': "Fin de la suspension de l'interdiction chinoise d'exporter gallium, germanium et antimoine vers les "
             "États-Unis ; le régime chinois de licences d'exportation de 2023 reste en vigueur.",
     'source': 'Reuters, 09/11/2025 (Fastmarkets, Compound Semiconductor)'},
]


def materials_named(text: Optional[str]) -> List[str]:
    """Matériaux qu'un titre nomme par leur nom (EXPORT_MATERIAL_NAMES)."""
    from Flask.lib.omega_zones import _norm
    words = f' {_norm(text or "")} '
    return [mat for mat, names in EXPORT_MATERIAL_NAMES.items() if any(f' {n} ' in words for n in names)]


def export_control_wiring(nodes: List[Dict], producers: Dict[str, List[Dict]], names: Optional[Dict[str, str]] = None,
                          now: Optional[datetime] = None, horizon_days: int = 60):
    """Liens des contrôles à l'exportation (`export_control`, +) et rendez-vous datés. Retourne (nouveaux nœuds, liens,
    rendez-vous publiés). Une histoire (`sanctions_pressure`) qui parle d'exportations, nomme un matériau suivi et une
    destination, et dont le lieu est un pays producteur du matériau : histoire → approvisionnement de chaque région
    visée (part de l'émetteur × dépendance de la région) ; destination sans score régional : histoire → matériau
    mondial (part × GLOBAL_PRICE_COEF). L'histoire porte ses émetteurs (`export_issuers`) : un producteur de ces pays
    n'est pas une alternative (omega_directions._outside_disruption)."""
    from Flask.lib.omega_directions import _EU27
    from Flask.lib.omega_zones import countries_named, export_targets, is_export_control
    flux_by_material = {n.get('label', '').split('(')[0].strip().upper(): n
                        for n in nodes if n.get('type') == 'logistics' and n.get('id', '').startswith('flux_')}
    existing = {n['id'] for n in nodes}
    new_nodes, links = [], []
    for evt in nodes:
        etype = evt.get('_etype') or evt.get('event_type')
        if evt.get('type') != 'event' or etype != 'sanctions_pressure' or not is_export_control(evt.get('label')):
            continue
        issuers = set(countries_named(evt.get('location', ''), names))
        targets = [t for t in export_targets(evt.get('label'), names) if t not in issuers]
        mats = [m for m in materials_named(evt.get('label')) if m in flux_by_material]
        if not issuers or not targets or not mats:
            continue
        evt['export_issuers'] = sorted(issuers)
        for mat in mats:
            share = round(min(1.0, sum(p.get('share', 0) for p in producers.get(mat, [])
                                       if p.get('country') in issuers and p.get('share', 0) >= 0.10)), 2)
            if not share:
                continue                          # l'émetteur n'est pas producteur : pas d'effet sur l'offre
            flux = flux_by_material[mat]
            regions = {EXPORT_REGIONS.get('EU' if t in _EU27 else t) for t in targets}
            for region in sorted(r for r in regions if r):
                dependency = _import_dependency(mat, region)
                if dependency is None:
                    continue
                reg_id = _regional_node(flux, mat, region, dependency, new_nodes, links, existing)
                links.append({'source': evt['id'], 'target': reg_id, 'type': 'export_control',
                              'weight': round(min(1.0, share * dependency), 2),
                              'label': f"Contrôle à l'exportation → {mat} ({REGION_LABELS.get(region, region)}, "
                                       f"part {share:.0%} × dépendance {dependency:.0%})"})
            others = [t for t in targets if not EXPORT_REGIONS.get('EU' if t in _EU27 else t)
                      or _import_dependency(mat, EXPORT_REGIONS.get('EU' if t in _EU27 else t)) is None]
            if others:
                links.append({'source': evt['id'], 'target': flux['id'], 'type': 'export_control',
                              'weight': round(share * GLOBAL_PRICE_COEF, 2),
                              'label': f"Contrôle à l'exportation vers {', '.join(others)} → {mat} (prix mondial)"})
    rendezvous = []
    now = now or datetime.utcnow()
    for r in EXPORT_CONTROL_RENDEZVOUS:
        days = (datetime.fromisoformat(r['date']) - now).total_seconds() / 86400
        if not 0 <= days <= horizon_days:
            continue
        new_nodes.append({'id': r['id'], 'type': 'event', 'label': f"Rendez-vous {r['date']} : {r['act']}"[:120],
                          'value': 0.0, 'delta': 0.0, 'days': round(days), 'domain': 'strategic',
                          'location': '', 'source': r['source'],
                          'blurb': f"{r['text']} — rendez-vous daté, sans direction : son issue n'est pas connue."})
        rendezvous.append({k: r.get(k) for k in ('id', 'date', 'act', 'text', 'materials', 'issuer', 'targets',
                                                 'source')})
    return new_nodes, links, rendezvous


def _import_dependency(material: str, region: Optional[str]) -> Optional[float]:
    """Dépendance de la région aux importations du matériau (0-1), table régionale sourcée ; None sans score."""
    if not region:
        return None
    try:
        from Flask.fluxStrategiques.materials.region_scores import REGION_SCORES
    except Exception:
        return None
    score = ((REGION_SCORES.get(material) or {}).get(region) or {}).get('trade_dep')
    return float(score) / 100 if isinstance(score, (int, float)) else None


# Pétrole et détroits (décision de l'auteur du 05/11/2026, addendum 82). Relevé du 05/11 : l'escalade du Yémen
# (z = 29) atteignait le gallium et le terbium par le corridor Chine → Europe, mais aucun chemin ne menait au brut : les
# corridors ne mènent qu'aux matériaux stratégiques. Un conflit dans une zone qui borde un détroit pétrolier atteint le
# nœud du pétrole brut ; poids = débit de brut du détroit rapporté au plus grand (table des détroits du LSI, référence
# statique : Ormuz 21 Mb/j = 1,0 ; Malacca 16 ; Suez, mer Rouge comprise, 9). Coefficient de classe C.
OIL_CHOKEPOINT_TYPES = ('conflict_escalation',)
CRUDE_OIL_NODE = 'flux_petrole_brut'


def oil_chokepoint_wiring(nodes: List[Dict], chokepoints: Dict[str, Dict]):
    """Nœud du pétrole brut et liens signés conflit → pétrole (`chokepoint_oil`, +) pour chaque conflit d'une zone qui
    borde un détroit au débit de brut connu. Retourne (nouveaux nœuds, liens) ; rien sans conflit concerné."""
    from Flask.lib.omega_zones import chokepoints_of, zone_of
    flows = {cp: float(spec['oil_mbpd']) for cp, spec in (chokepoints or {}).items()
             if isinstance(spec, dict) and isinstance(spec.get('oil_mbpd'), (int, float)) and spec['oil_mbpd'] > 0}
    if not flows:
        return [], []
    top = max(flows.values())
    links = []
    for evt in nodes:
        if evt.get('type') != 'event' or (evt.get('_etype') or evt.get('event_type')) not in OIL_CHOKEPOINT_TYPES:
            continue
        straits = [cp for cp in chokepoints_of(evt.get('zone') or zone_of(evt.get('location'))) if cp in flows]
        if not straits:
            continue
        strait = max(straits, key=lambda cp: flows[cp])
        links.append({'source': evt['id'], 'target': CRUDE_OIL_NODE, 'weight': round(flows[strait] / top, 2),
                      'type': 'chokepoint_oil',
                      'label': f"{evt.get('label', evt['id'])} → détroit {strait} ({flows[strait]:g} Mb/j) "
                               f"→ pétrole brut"})
    if not links:
        return [], []
    node = {'id': CRUDE_OIL_NODE, 'label': 'Pétrole brut (détroits)', 'type': 'logistics', 'value': None,
            'delta': 0.0, 'domain': 'strategic', 'location': '', 'regions': ['AMERICAS', 'ASIAPAC', 'EU27'],
            'blurb': "Pétrole brut : risque d'approvisionnement par les détroits (débits de la table du LSI)."}
    return [node], links


# Pare-feu des vitalités : nœuds construits depuis une clé Redis, déclarée dans le catalogue commun. Une clé périmée (ou
# servie par la mémoire de second niveau) fait un nœud « périmé » : il reste affiché, mais n'est ni une source ni un
# relais de preuve (omega_directions). Avant : le LSI périmé du 22/10/2026 relayait encore Gaza et Israël vers tous les
# flux de matériaux.
_NODE_SOURCES = (
    ('fin_fear_greed', 'economic:market_fear_greed:latest'),
    ('demand_facteur_z', 'investo:facteur_z'),
    ('fin_carry_pressure', 'economic:carry_trade:signals'), ('carry_', 'economic:carry_trade:signals'),
    ('eco_tankan_mfg', 'economic:boj:snapshot'),
    ('fin_cascade_index', 'economic:cascade_index:signals'), ('cascade_', 'economic:cascade_index:signals'),
    ('fin_correlation_regime', 'economic:correlations:signals'), ('corr_', 'economic:correlations:signals'),
    ('fin_market_regime', 'economic:market_regime:signals'),
    ('fin_bond_signals', 'economic:bonds:signals'),
    ('fin_logistics_stress', 'economic:logistics_stress:signals'),
    ('lsi_chokepoint_', 'economic:logistics_stress:signals'),
    ('fin_breadth', 'economic:breadth:signals'),
    ('fin_refuge_flow', 'economic:refuge_flow:signals'),
    ('fin_concentration', 'economic:concentration:signals'),
    ('energy_stress_', 'energy:esi:all'),
    ('input_supply_', 'economic:agri_inputs:bloc_flows'),       # avant input_ : le premier préfixe l'emporte
    ('measure_eu_', 'economic:eu_measures:active'), ('rdv_', 'economic:eu_measures:active'),
    ('input_', 'economic:agri_inputs:signals'),
)


def node_source_key(node_id: str) -> Optional[str]:
    for prefix, key in _NODE_SOURCES:
        if node_id == prefix or (prefix.endswith('_') and node_id.startswith(prefix)):
            return key
    return None


def mark_stale_nodes(nodes: List[Dict], envelopes: Dict) -> List[str]:
    """Marque périmés les nœuds dont la clé source est reportée ou absente de Redis (alors servie par le second
    niveau) ; une clé que le catalogue ne déclare pas n'est pas jugée. Rend les identifiants marqués."""
    from Flask.lib import data_catalog
    marked = []
    lsi = envelopes.get('economic:logistics_stress:signals')
    for node in nodes:
        # Corridor (O2) : nœud de structure, jamais périmé ; seul son stress mesuré par le LSI se retire s'il est périmé
        if node.get('id', '').startswith('corridor_'):
            if lsi is not None and lsi.status != data_catalog.MEASURED:
                node['stress'], node['value'], node['stress_status'] = None, None, lsi.status
            continue
        key = node_source_key(node.get('id', ''))
        env = envelopes.get(key) if key else None
        if env is None or data_catalog.source(key) is None:
            continue
        if env.status != data_catalog.MEASURED:
            node['stale'] = True
            node['source_status'] = env.status
            node['source_age_s'] = round(env.age_s) if env.age_s is not None else None
            marked.append(node['id'])
    return marked


def _direction_words(text: str) -> Set[str]:
    import re
    return {_stem(w) for w in re.findall(r"[a-z0-9]+", _strip_accents(text or '').lower())}


def _clause_sign(clause: str, space: str) -> int:
    import re
    words = _direction_words(clause)
    if space == 'risk':
        return -1 if words & _DEESCALATION_WORDS else 1
    up = bool(words & _UP_WORDS) or bool(re.search(r"(?<![\w])\+\s?\d", clause))
    down = bool(words & _DOWN_WORDS) or bool(re.search(r"(?<![\w.,])[-−]\s?\d+(?:[.,]\d+)?\s?%", clause))
    if up and not down:
        return 1
    if down and not up:
        return -1
    return 0


def _text_direction(text: str, node: Dict, node_tokens: Set[str]) -> int:
    """Sens (+1, -1, 0 inconnu) que le texte d'une chaine donne au noeud vise.

    Le texte est decoupe en propositions (→ , ;) ; on lit celles qui nomment le
    noeud. Si elles ne portent aucun mot de sens, la chaine entiere le donne
    (« Rupture chaine semi-conducteurs → crash tech » : le crash vaut pour le
    secteur). Des propositions de sens opposes laissent le sens inconnu.
    """
    import re
    space = _node_space(node)
    clauses = [c for c in re.split(r"→|->|;|,", text or '') if c.strip()]
    named = [c for c in clauses if _match_tokens(c) & node_tokens]
    signs = {_clause_sign(c, space) for c in named} - {0}
    if not signs:
        signs = {_clause_sign(c, space) for c in clauses} - {0}
    return signs.pop() if len(signs) == 1 else 0


def _direction_label(sign: int) -> Optional[str]:
    return {1: 'positive', -1: 'negative'}.get(sign)


# Libelles francais des secteurs de SUPPLY_CHAINS : les chaines de l'Archiviste
# sont redigees en francais (« rupture chaine semi-conducteurs ») alors que les
# noeuds de secteur portaient le seul nom anglais (« Semiconductors »). Ce sont
# les vrais noms francais : « stockage d'energie » garde son energie, et une
# chaine du choc energetique atteint ces secteurs en effet de second ordre.
_SECTOR_LABELS_FR = {
    'automotive': 'automobile véhicules',
    'defense': 'défense armement',
    'energy': 'énergie',
    'energy_storage': "stockage d'énergie batteries",
    'semiconductors': 'semi-conducteurs puces électroniques',
    'telecom': 'télécommunications',
    'aerospace': 'aéronautique spatial',
    'medical': 'médical santé',
    'construction': 'construction bâtiment',
    'consumer_tech': 'électronique grand public',
    'industrial': 'industrie',
    'green_energy': 'énergies renouvelables solaire éolien',
}


def _country_names() -> Dict[str, str]:
    """Code ISO -> nom francais (pays producteurs, puis dictionnaire geo-narratif)."""
    import re
    names = {}
    try:
        from Flask.lib.omega_knowledge import PRODUCERS
        for prods in PRODUCERS.values():
            for p in prods:
                if p.get('country') and p.get('country_name'):
                    names.setdefault(p['country'], p['country_name'])
    except Exception:
        pass
    try:
        from Flask.geo_narrative_analyzer import GeoNarrativeAnalyzer
        for name, iso in GeoNarrativeAnalyzer.ENTITY_TO_ISO.items():
            # Premier nom rencontre : le nom francais du pays (la capitale suit)
            names.setdefault(iso, re.sub(r"(^|[ -])(\w)", lambda m_: m_.group(1) + m_.group(2).upper(), name))
    except Exception:
        pass
    return names


# ── Series de resonance OMEGA -> noeuds du graphe ────────────────────────────
_SERIES_NATURAL = {
    'vix': 'fin_fear_greed',
    'fear_and_greed': 'fin_fear_greed',
}
# Mots exacts du libelle (pas de sous-chaine dans les identifiants : « oil » dans
# causal_crisis_oil_1973 rattachait le Brent a la chaine du choc petrolier)
_SERIES_KEYWORDS = {
    'gold_price': ('gold', 'GC=F'),
    'oil_brent': ('brent', 'petrole', 'wti', 'oil', 'BZ=F'),
    'natural_gas': ('gaz', 'gas', 'natgas', 'NG=F'),
    'copper': ('copper', 'cuivre', 'HG=F'),
}
_SERIES_NODE_TYPES = ('market', 'finance', 'logistics', 'energy', 'resonance')
_SERIES_ANCHORS = {
    'vix': {'label': 'VIX', 'type': 'resonance', 'domain': 'financial'},
    'fear_and_greed': {'label': 'Fear & Greed', 'type': 'resonance', 'domain': 'financial'},
    'gold_price': {'label': 'Or (GC=F)', 'type': 'resonance', 'domain': 'financial'},
    'oil_brent': {'label': 'Brent (BZ=F)', 'type': 'resonance', 'domain': 'financial'},
    'natural_gas': {'label': 'Gaz naturel (NG=F)', 'type': 'resonance', 'domain': 'financial'},
    'copper': {'label': 'Cuivre (HG=F)', 'type': 'resonance', 'domain': 'strategic'},
    'dgs10': {'label': 'US 10Y', 'type': 'resonance', 'domain': 'macro'},
    't10y2y_spread': {'label': 'Spread 10Y-2Y', 'type': 'resonance', 'domain': 'macro'},
    'media_volume': {'label': 'Vol. médias', 'type': 'resonance', 'domain': 'media'},
    'media_sentiment': {'label': 'Sent. médias', 'type': 'resonance', 'domain': 'media'},
    'flux_risk_global': {'label': 'Risque matériaux', 'type': 'resonance', 'domain': 'strategic'},
    'facteur_z': {'label': 'Facteur Z', 'type': 'resonance', 'domain': 'social'},
}


def _make_series_resolver(nodes: List[Dict], node_ids: Set[str], resolved: Dict[str, str]):
    """Resolveur serie -> noeud : noeud naturel, puis libelle, sinon noeud ancre cree."""
    import re

    def resolve(series_name: str) -> Optional[str]:
        if not series_name:
            return None
        if series_name in resolved:
            return resolved[series_name]
        natural = _SERIES_NATURAL.get(series_name)
        if natural and natural in node_ids:
            resolved[series_name] = natural
            return natural
        keywords = _SERIES_KEYWORDS.get(series_name, ())
        if keywords:
            for n in nodes:
                if n.get('type') not in _SERIES_NODE_TYPES:
                    continue
                label = n.get('label', '')
                words = set(re.findall(r'[a-z0-9]+', _strip_accents(label.lower())))
                for kw in keywords:
                    hit = (kw.upper() in label.upper()) if '=' in kw else (kw.lower() in words)
                    if hit:
                        resolved[series_name] = n['id']
                        return n['id']
        anchor_id = f'res_{series_name}'
        if anchor_id not in node_ids:
            info = _SERIES_ANCHORS.get(series_name, {})
            try:   # libelles francais et anglais du registre : vocabulaire du rattachement
                from Flask.lib.omega_resonance import SERIES_REGISTRY
                reg = SERIES_REGISTRY.get(series_name, {})
                terms = f"{reg.get('label', '')} {reg.get('label_en', '')}"
            except Exception:
                terms = ''
            nodes.append({
                'id': anchor_id,
                'label': info.get('label', series_name),
                'type': 'resonance',
                'value': 0.4,
                'domain': info.get('domain', 'unknown'),
                '_match_terms': terms,
            })
            node_ids.add(anchor_id)
        resolved[series_name] = anchor_id
        return anchor_id

    return resolve


# ── Détection de cycles (feedback loops) ────────────────────────────────────
# Infrastructure générique : détecte aussi les boucles de revenus corporate
# (ex: Nvidia→OpenAI→Oracle→Nvidia) quand les nœuds corporate seront ajoutés.

def _detect_cycles(nodes: List[Dict], links: List[Dict],
                   directional_types: Set[str],
                   min_len: int = 2, max_len: int = 6) -> List[Dict]:
    """
    DFS sur le sous-graphe dirigé pour détecter les cycles de longueur 2-6.

    Retourne une liste de cycles, chacun = {
        'node_ids': [...], 'length': int,
        'total_weight': float, 'avg_weight': float,
        'classification': 'AMPLIFYING'|'DAMPENING'|'MIXED',
        'link_types': set(...)
    }
    """
    # Construire l'adjacence dirigée
    adj: Dict[str, List[Tuple[str, float, str]]] = {}  # src → [(tgt, weight, type)]
    for lnk in links:
        ltype = lnk.get('type', '')
        if ltype not in directional_types:
            continue
        src, tgt = lnk['source'], lnk['target']
        if src not in adj:
            adj[src] = []
        adj[src].append((tgt, lnk.get('weight', 0), ltype))

    if not adj:
        return []

    node_delta = {n['id']: n.get('delta') or 0 for n in nodes}    # delta absent (O1) : aucun mouvement
    all_node_ids = list(adj.keys())
    found_cycles: List[Tuple] = []  # tuples canoniques pour dédup

    # DFS itératif depuis chaque nœud
    for start in all_node_ids:
        # Stack : (current_node, path, weights, link_types)
        stack = [(start, [start], [], [])]
        while stack:
            current, path, weights, ltypes = stack.pop()
            neighbors = adj.get(current, [])
            for nxt, w, lt in neighbors:
                if nxt == start and len(path) >= min_len:
                    # Cycle trouvé — canoniser pour dédup
                    cycle_ids = tuple(path)
                    # Rotation canonique : commence par le plus petit ID
                    min_idx = cycle_ids.index(min(cycle_ids))
                    canonical = cycle_ids[min_idx:] + cycle_ids[:min_idx]
                    if canonical not in found_cycles:
                        found_cycles.append(canonical)
                elif nxt not in path and len(path) < max_len:
                    stack.append((nxt, path + [nxt], weights + [w], ltypes + [lt]))

    if not found_cycles:
        return []

    # Construire les résultats
    results = []
    for cycle_ids in found_cycles:
        ids_list = list(cycle_ids)
        # Recalculer les poids et types le long du cycle
        total_w = 0
        cycle_ltypes = set()
        for i in range(len(ids_list)):
            src = ids_list[i]
            tgt = ids_list[(i + 1) % len(ids_list)]
            for n, w, lt in adj.get(src, []):
                if n == tgt:
                    total_w += w
                    cycle_ltypes.add(lt)
                    break

        # Classification par deltas
        deltas = [node_delta.get(nid, 0) for nid in ids_list]
        non_zero = [d for d in deltas if d != 0]
        if not non_zero:
            classification = 'MIXED'
        elif all(d > 0 for d in non_zero):
            classification = 'AMPLIFYING'
        elif all(d < 0 for d in non_zero):
            classification = 'AMPLIFYING'
        elif any(d > 0 for d in non_zero) and any(d < 0 for d in non_zero):
            classification = 'DAMPENING'
        else:
            classification = 'MIXED'

        results.append({
            'node_ids': ids_list,
            'length': len(ids_list),
            'total_weight': round(total_w, 2),
            'avg_weight': round(total_w / len(ids_list), 2) if ids_list else 0,
            'classification': classification,
            'link_types': list(cycle_ltypes),
        })

    # Trier par poids total décroissant, garder top 10
    results.sort(key=lambda c: c['total_weight'], reverse=True)
    return results[:10]


# ── Calcul de la hierarchie visuelle des noeuds ──────────────────────────────

def _compute_node_visuals(nodes: List[Dict]) -> None:
    """
    Attribue a chaque noeud :
      - display_size  : rayon relatif (echelle log, 3..18)
      - visual_priority : score 0..1 pour l'intensite du halo / pulse

    Le score combine la valeur brute, la confiance, la persistence
    et le niveau d'importance selon le type de noeud.
    """
    if not nodes:
        return

    _IMPORTANCE_BOOST = {
        'systemique': 1.35,
        'structurel': 1.15,
        'tactique':   0.95,
    }

    raw_scores = []
    for n in nodes:
        ntype = n.get('type', '')
        # Taille d'affichage seulement (jamais une preuve ni un poids) : un nœud sans valeur mesurée s'affiche au plus petit
        value = float(n['value']) if isinstance(n.get('value'), (int, float)) else 0.0
        delta = float(n.get('delta', 0)) if isinstance(n.get('delta'), (int, float)) else 0

        if ntype == 'event':
            persistence = max(0.1, min(1.0, value))
            confidence = max(0.1, min(1.0, abs(delta)))
            boost = _IMPORTANCE_BOOST.get(n.get('importance_level', ''), 1.0)
            article_count = int(n.get('article_count', 0) or 0)
            article_boost = min(1.3, 1.0 + (article_count / 200.0))
            score = persistence * confidence * boost * article_boost
        elif ntype == 'causal':
            confidence = max(0.1, min(1.0, value))
            validation = int(n.get('validation_count', 0) or 0)
            invalidation = int(n.get('invalidation_count', 0) or 0)
            score = confidence * (1.0 + validation / 20.0) * (1.0 - invalidation / (validation + 5.0))
        elif ntype == 'market':
            level = str(n.get('level', '')).lower()
            level_mult = 1.25 if level == 'critical' else 1.1 if level == 'high' else 0.95
            score = max(0.1, value) * level_mult
        else:
            score = max(0.1, value)

        n['_visual_score'] = score
        raw_scores.append(score)

    max_score = max(raw_scores) if raw_scores else 1.0
    min_score = min(raw_scores) if raw_scores else 0.0
    score_range = max_score - min_score if max_score > min_score else 1.0

    for n in nodes:
        score = n.pop('_visual_score', 0.0)
        priority = (score - min_score) / score_range
        priority = max(0.2, min(1.0, priority))
        # Echelle logarithmique controlee : 2.0 .. 5.5
        # Le halo en JS est additif, donc on garde le coeur compact.
        display_size = 2.0 + math.log10(1.0 + priority * 9.0) * 3.5
        n['display_size'] = round(display_size, 2)
        n['visual_priority'] = round(priority, 3)


# ── Construction du graphe ───────────────────────────────────────────────────

def oracle_reliability_of(oracle_data) -> Optional[float]:
    """Précision moyenne des domaines de l'Oracle (validations P4 de la méthode en cours), ou None si aucune n'est
    publiée. None : la persistance d'un événement n'est pas pondérée (aucune fiabilité inventée ; auparavant 0,5)."""
    dp = oracle_data.get('domain_precision') if isinstance(oracle_data, dict) else None
    vals = [v for v in (dp or {}).values() if isinstance(v, (int, float)) and not isinstance(v, bool)] \
        if isinstance(dp, dict) else []
    return sum(vals) / len(vals) if vals else None


# Risques des matériaux (décision de l'auteur du 06/12/2026, addendum 144) : un score se lit avec sa date de mesure
# (stored_at, écrite par precompute_flux_risk), jusqu'à cet âge ; au-delà, le matériau est absent et la métadonnée du
# graphe le dit. Étude des sauts d'OMEGA (addendum 144) : le nœud du gallium quittait le graphe quand le calcul horaire,
# tué par sa limite de temps, laissait expirer sa clé, et tous les semi-conducteurs perdaient leur chemin d'un coup.
FLUX_RISK_MAX_AGE_S = 3 * 3600
FLUX_RISK_MIN_SCORE = 50


def flux_risk_nodes(r, node_ids: Set[str], now: Optional[datetime] = None) -> Tuple[List[Dict], Dict]:
    """Nœuds des matériaux à risque (clés flux:risk:{MATÉRIAU}:{RÉGION}) et l'état de la lecture : {'read', 'no_score',
    'stale', 'max_age_s'}. Un nœud par matériau : Flux Stratégiques publie le risque de chaque matériau pour chaque
    région (EU27, ASIAPAC, AMERICAS), le plus souvent avec le même score ; les régions et leurs scores restent dans le
    nœud. Un score absent n'est pas un 0 : la clé est comptée dans 'no_score' (règles 1 et 3). Une clé sans date de
    mesure (écrite avant le 06/12/2026 ou par la route d'analyse, durée de vie 2 h) est lue sans âge connu : sa durée de
    vie la borne sous l'âge maximal."""
    from datetime import timezone as _tz
    now = now or datetime.now(_tz.utc)
    meta = {'read': 0, 'no_score': [], 'stale': [], 'max_age_s': FLUX_RISK_MAX_AGE_S}
    # Toutes les clés, dans un ordre stable (les 20 premières, dans l'ordre arbitraire de Redis, pouvaient omettre le
    # gallium et avec lui le secteur des semi-conducteurs)
    keys = sorted(k.decode() if isinstance(k, bytes) else k for k in (r.keys('flux:risk:*') or []))
    by_material: Dict[str, list] = {}
    for key_str in keys:
        try:
            data = r.get(key_str)
            risk = json.loads(data) if isinstance(data, (str, bytes)) else data
        except (TypeError, ValueError):
            continue
        if not isinstance(risk, dict):
            continue
        score = risk.get('risk_score', risk.get('score'))
        if isinstance(score, bool) or not isinstance(score, (int, float)) or not math.isfinite(score):
            meta['no_score'].append(key_str)
            continue
        age = None
        try:
            at = datetime.fromisoformat(str(risk['stored_at']))
            age = (now - (at if at.tzinfo else at.replace(tzinfo=_tz.utc))).total_seconds()
        except (KeyError, TypeError, ValueError):
            pass
        if age is not None and age > FLUX_RISK_MAX_AGE_S:
            meta['stale'].append(key_str)
            continue
        meta['read'] += 1
        if score < FLUX_RISK_MIN_SCORE:
            continue
        parts = key_str.split(':')
        material = parts[2] if len(parts) > 2 else '?'
        region = parts[3] if len(parts) > 3 else 'global'
        by_material.setdefault(material, []).append((region, score, risk.get('hhi'), age))
    nodes = []
    for material, regions in by_material.items():
        # Région la plus exposée (à égalité, la première dans l'ordre) : elle fixe l'identifiant flux_{MATÉRIAU}_{RÉGION},
        # lu par le Trade-Bot
        region, score, hhi, _age = max(regions, key=lambda x: x[1])
        nid = f"flux_{material}_{region}"
        if nid in node_ids:
            continue
        names = [r_[0] for r_ in regions]
        scores = {round(r_[1], 1) for r_ in regions}
        detail = (f"score {score}/100" if len(scores) == 1 else
                  'scores ' + ', '.join(f"{r_[0]} {round(r_[1], 1)}" for r_ in regions))
        ages = [r_[3] for r_ in regions if r_[3] is not None]
        oldest = max(ages) if ages else None
        when = f", mesuré il y a {oldest / 3600:.1f} h" if oldest is not None else ', date de mesure inconnue'
        nodes.append({
            'id': nid,
            'label': f"{material.upper()} ({' · '.join(names)})",
            'type': 'logistics',
            'value': min(1.0, score / 100),
            'delta': min(1.0, (score - 50) / 50),
            'domain': 'strategic',
            'location': region,
            'regions': names,
            'measured_age_s': None if oldest is None else round(oldest),
            'blurb': f"Risque approvisionnement {material}: {detail}{when}, "
                     f"HHI concentration: {hhi if hhi is not None else 'non disponible'}.",
        })
    return nodes, meta


def build_omega_graph() -> Dict:
    """
    Point d'entrée principal. Retourne le graphe causal complet.
    Toutes les erreurs par source sont catchées individuellement
    pour garantir un résultat même si une source est indisponible.
    """
    from Flask.utils.redis_cache import redis_get, redis_set, redis_conn

    now = datetime.utcnow().isoformat()
    nodes: List[Dict] = []
    links: List[Dict] = []
    node_ids: Set[str] = set()

    # ── 1. Événements Oracle (type=event) + reliability_score (Phase III) ──
    try:
        oracle_reliability = oracle_reliability_of(redis_get('oracle:adjusted') or redis_get('oracle:latest'))
    except Exception:
        oracle_reliability = None

    try:
        from Flask.oracle.oracle_db import get_story_activity, get_strategic_events
        # O2 : un large vivier, puis une source par histoire (zone, type) et des quotas par famille (select_events) ;
        # fraîcheur mesurée sur l'histoire entière (tous ses événements actifs)
        try:
            activity = get_story_activity(GEO_EVENT_TYPES)
        except Exception as e:
            activity = None
            logger.warning("[OMEGA:GRAPH] Activité des histoires indisponible (fraîcheur sur les événements reçus) : %s", e)
        events = select_events(get_strategic_events(limit=200, max_age_days=30, min_persistence=0.1), activity)
        for evt in events:
            nid = f"evt_{evt.get('id', 0)}"
            if nid in node_ids:
                continue
            etype = evt.get('type', 'event')
            persistence = evt.get('persistence_score')
            if str(etype).startswith('radio'):
                delta = radio_evidence(evt.get('signals'), evt.get('confidence'))   # O1 : ampleur × confiance
            elif _is_sensor_event(etype):
                delta = None      # autres capteurs (radiation, météo spatiale) : affichés, pas des preuves
            elif etype in RENDEZVOUS_EVENT_TYPES:
                delta = 0.0       # rendez-vous daté : relié à son pays, sans direction
            else:
                delta = evt.get('_evidence')                                    # O2 : fraîcheur ou sursaut
            merged = evt.get('merged') or []
            label = evt.get('label', etype)
            nodes.append({
                'id': nid,
                'label': f"{label} (+{len(merged)} fusionné{'s' if len(merged) > 1 else ''})" if merged else label,
                'type': 'event',
                'value': (round(min(1.0, persistence) * (oracle_reliability if oracle_reliability is not None
                                                         else 1.0), 3)
                          if isinstance(persistence, (int, float)) else None),
                'delta': delta,
                'evidence_basis': evt.get('_evidence_basis'),
                'age_days': (round(evt['story_age_days'], 2) if isinstance(evt.get('story_age_days'), (int, float))
                             else round(evt['age_days'], 2) if isinstance(evt.get('age_days'), (int, float)) else None),
                'signals_24h': evt.get('signals_24h'),
                'signals_prev_7d': evt.get('signals_prev_7d'),
                'activity_scope': evt.get('_activity_scope'),
                'zone': evt.get('zone'),
                'merged': merged,
                'domain': evt.get('domain', 'geopolitique'),
                'location': evt.get('location', ''),
                'blurb': _EVENT_BLURBS.get(etype,
                    f"Événement {etype} — {evt.get('location', 'localisation inconnue')}."),
                '_etype': etype,  # interne, pour le linking
                'event_type': etype,  # public : le graphe publié perd _etype, les directions le lisent ici
                'reliability_score': round(oracle_reliability, 3) if oracle_reliability is not None else None,
            })
            node_ids.add(nid)
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Oracle events: %s', e)

    # ── 1 bis. Points chauds : le fond mesuré des conflits (indice de conflit) ──
    hotspots_meta = {'status': 'absent'}
    inputs_meta = {'status': 'absent'}
    try:
        from Flask.utils.redis_cache import redis_get as _rget
        hot, hotspots_meta = hotspot_nodes(_rget('investo:conflict_index'))
        for n in hot:
            if n['id'] not in node_ids:
                nodes.append(n)
                node_ids.add(n['id'])
        if hotspots_meta.get('status') != 'mesure':
            logger.warning('[OMEGA:GRAPH] Points chauds indisponibles : %s', hotspots_meta)
    except Exception as e:
        hotspots_meta = {'status': 'erreur', 'error': str(e)[:120]}
        logger.warning('[OMEGA:GRAPH] Points chauds : %s', e)

    # ── 2. Métriques OMEGA significatives (type=market) ──────────────────
    try:
        omega_raw = redis_get('omega:latest')
        if omega_raw and isinstance(omega_raw, dict):
            metrics = omega_raw.get('metrics', omega_raw.get('changes', {}))
            if isinstance(metrics, dict):
                for key, m in metrics.items():
                    if not isinstance(m, dict):
                        continue
                    level = m.get('level', m.get('severity', 'stable'))
                    if level not in ('CRITICAL', 'HIGH', 'critical', 'high'):
                        continue
                    nid = f"mkt_{key}"
                    if nid in node_ids:
                        continue
                    pct = m.get('pct_change', m.get('abs_change', 0))
                    label = _METRIC_LABELS.get(key) or m.get('label') or key
                    nodes.append({
                        'id': nid,
                        'label': label,
                        'type': 'market',
                        'value': min(1.0, abs(pct) / 10) if isinstance(pct, (int, float)) else None,
                        'delta': round(pct / 100, 2) if pct else 0,
                        'domain': _METRIC_DOMAINS.get(key, 'financial'),
                        'location': '',
                        'blurb': f"{label}: {pct:+.1f}% — niveau {level}.",
                        'severity': str(level).lower(),
                        'pct_change': pct,
                        'polarity': m.get('polarity'),      # O1 : un compteur neutre ne dit pas le sens du risque
                        '_match_terms': f"{key} {m.get('label', '')}",
                    })
                    node_ids.add(nid)
            elif isinstance(metrics, list):
                for m in metrics:
                    if not isinstance(m, dict):
                        continue
                    level = m.get('severity', 'stable')
                    if level not in ('critical', 'high'):
                        continue
                    key = m.get('key', '')
                    nid = f"mkt_{key}"
                    if nid in node_ids:
                        continue
                    pct = m.get('pct_change', 0)
                    label = _METRIC_LABELS.get(key) or m.get('label') or key
                    nodes.append({
                        'id': nid,
                        'label': label,
                        'type': 'market',
                        'value': min(1.0, abs(pct) / 10) if isinstance(pct, (int, float)) else None,
                        'delta': round(pct / 100, 2) if pct else 0,
                        'domain': _METRIC_DOMAINS.get(key, 'financial'),
                        'location': '',
                        'blurb': f"{label}: {pct:+.1f}% — niveau {level}.",
                        'severity': str(level).lower(),
                        'pct_change': pct,
                        'polarity': m.get('polarity'),      # O1 : un compteur neutre ne dit pas le sens du risque
                        '_match_terms': f"{key} {m.get('label', '')}",
                    })
                    node_ids.add(nid)
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] OMEGA metrics: %s', e)

    # ── 3. Fear & Greed (type=finance) ───────────────────────────────────
    try:
        fg = redis_get('economic:market_fear_greed:latest')
        if fg and isinstance(fg, dict) and fg.get('value') is not None:
            val = fg['value']
            classification = fg.get('classification', '')
            nid = 'fin_fear_greed'
            nodes.append({
                'id': nid,
                'label': f"Fear & Greed ({val})",
                'type': 'finance',
                'value': val / 100,
                'delta': (val - 50) / 100,  # >0 = greed, <0 = fear
                'domain': 'financial',
                'location': '',
                'blurb': f"Market Fear & Greed: {val}/100 ({classification}). "
                         f"Couverture: {fg.get('data_coverage', 0)}%.",
            })
            node_ids.add(nid)
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Fear & Greed: %s', e)

    # ── 4. Clusters narratifs SpaCy (type=media) ─────────────────────────
    try:
        r = redis_conn()
        if r:
            raw = r.get('geo_narrative:patterns:7:2')
            if raw:
                patterns = json.loads(raw) if isinstance(raw, (str, bytes)) else raw
                cluster_list = patterns if isinstance(patterns, list) else patterns.get('clusters', [])
                for i, cluster in enumerate(cluster_list or []):
                    if not isinstance(cluster, dict):
                        continue
                    strength = cluster.get('strength', 0)
                    if strength < 4:
                        continue
                    nid = f"media_{i}"
                    if nid in node_ids:
                        continue
                    entities = cluster.get('entities', {})
                    all_ents = entities.get('all_entities', []) if isinstance(entities, dict) else []
                    if isinstance(all_ents, list):
                        ent_str = ', '.join(str(e) for e in all_ents[:5])
                    else:
                        ent_str = str(all_ents)[:60]
                    theme = cluster.get('pattern', cluster.get('theme', f'Cluster #{i+1}'))
                    trend = cluster.get('trend', 'stable')
                    countries = cluster.get('countries', [])
                    nodes.append({
                        'id': nid,
                        'label': theme[:40] if len(theme) > 40 else theme,
                        'type': 'media',
                        'value': min(1.0, strength / 10),
                        'delta': 0.3 if trend == 'emerging' else (0.0 if trend == 'stable' else -0.2),
                        'domain': 'media',
                        'location': countries[0] if countries else '',
                        'blurb': f"Cluster narratif: {ent_str}. "
                                 f"Force: {strength}/10, tendance: {trend}.",
                        '_entities': all_ents,  # interne, pour le linking
                        '_countries': countries,
                    })
                    node_ids.add(nid)
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Co-occurrence clusters: %s', e)

    # ── 5. Flux stratégiques à risque (type=logistics) ───────────────────
    flux_meta = None
    try:
        r = redis_conn()
        if r:
            flux_nodes, flux_meta = flux_risk_nodes(r, node_ids)
            for node in flux_nodes:
                nodes.append(node)
                node_ids.add(node['id'])
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Flux risk: %s', e)

    # ── 6. Facteur Z — dissonance RSS/Social (type=demand) ──────────────
    try:
        fz_raw = redis_get('investo:facteur_z')
        if fz_raw and isinstance(fz_raw, list):
            z_vals = [abs(float(s.get('z', 0)))
                      for s in fz_raw if isinstance(s, dict) and s.get('z') is not None]
            if z_vals:
                avg_z = sum(z_vals) / len(z_vals)
                if avg_z > 1.0:
                    nid = 'demand_facteur_z'
                    nodes.append({
                        'id': nid,
                        'label': f"Facteur Z ({avg_z:.1f})",
                        'type': 'demand',
                        'value': min(1.0, avg_z / 3),
                        'delta': min(1.0, (avg_z - 1) / 2),
                        'domain': 'social',
                        'location': '',
                        'blurb': f"Dissonance RSS↔Social: |z| moyen = {avg_z:.2f} "
                                 f"sur {len(z_vals)} secteurs. Tension narrative.",
                    })
                    node_ids.add(nid)
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Facteur Z: %s', e)

    # ── 7. Nœuds sectoriels depuis SUPPLY_CHAINS (type=demand) ──────────
    try:
        from Flask.lib.omega_knowledge import SUPPLY_CHAINS
        # Compter combien de matériaux logistics présents alimentent chaque secteur
        flux_materials = {n.get('label', '').split('(')[0].strip().upper()
                         for n in nodes if n['type'] == 'logistics'}
        sector_counts = {}  # sector -> list of materials
        sector_stages = {}  # sector -> etapes de la filiere (texte francais de SUPPLY_CHAINS)
        for mat, chain in SUPPLY_CHAINS.items():
            if mat not in flux_materials:
                continue
            for step in chain:
                sec = step.get('sector', '')
                if sec and sec != 'industrial':  # skip generic industrial
                    sector_counts.setdefault(sec, set()).add(mat)
                    stage = step.get('stage', '')
                    if stage and stage not in sector_stages.setdefault(sec, []):
                        sector_stages[sec].append(stage)
        # Un noeud par secteur alimente par au moins un materiau a risque. (Le seuil
        # de deux materiaux et la limite de 8 secteurs etaient des contraintes de
        # densite du developpement : le secteur des semi-conducteurs n'apparaissait
        # pas avec le seul gallium a risque, et les chaines qui le visent restaient
        # sans effet dans le graphe.)
        for sec, mats in sorted(sector_counts.items(),
                                key=lambda x: len(x[1]), reverse=True):
            nid = f"sector_{sec}"
            if nid in node_ids:
                continue
            nodes.append({
                'id': nid,
                'label': sec.replace('_', ' ').title(),
                'type': 'demand',
                'value': min(1.0, len(mats) / 10),
                'delta': 0.0,
                'domain': 'demand',
                'location': '',
                'blurb': f"Secteur {_SECTOR_LABELS_FR.get(sec, sec)} ({sec}) : dépend de "
                         f"{len(mats)} matériaux critiques ({', '.join(sorted(mats)[:4])})"
                         + (f" — {' ; '.join(sector_stages[sec][:4])}." if sector_stages.get(sec) else "."),
                '_sector': sec,
                '_materials': mats,
            })
            node_ids.add(nid)
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Sector nodes: %s', e)

    # ── 8. Nœuds pays producteurs depuis PRODUCERS (type=event/geo) ─────
    try:
        from Flask.lib.omega_knowledge import PRODUCERS
        # Compter combien de matériaux chaque pays produit parmi ceux présents
        country_mats = {}  # country_code -> {materials}
        country_names = {}
        for mat, producers in PRODUCERS.items():
            if mat not in flux_materials:
                continue
            for p in producers:
                if p.get('share', 0) >= 0.10:  # seuil 10% part de marché
                    cc = p['country']
                    country_mats.setdefault(cc, set()).add(mat)
                    country_names[cc] = p.get('country_name', cc)
        # Tout pays producteur (>= 10 % de part) d'un materiau a risque. (Le top 6 et
        # le seuil de deux materiaux etaient des limites de densite du developpement.)
        for cc, mats in sorted(country_mats.items(),
                                key=lambda x: len(x[1]), reverse=True):
            nid = f"producer_{cc}"
            if nid in node_ids:
                continue
            nodes.append({
                'id': nid,
                'label': country_names.get(cc, cc),
                'type': 'event',  # géopolitique = event domain
                'value': min(1.0, len(mats) / 8),
                'delta': 0.0,
                'domain': 'geopolitique',
                'location': cc,
                'blurb': f"{country_names.get(cc, cc)}: producteur majeur (≥10%) de "
                         f"{len(mats)} matériaux ({', '.join(sorted(mats)[:5])}).",
                'is_parent': True,   # parent de ses materiaux (et des clusters qui le citent)
                '_country_code': cc,
                '_materials': mats,
            })
            node_ids.add(nid)
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Producer country nodes: %s', e)

    # ── 9. Carry Trade Pressure (type=finance) ──────────────────────────
    try:
        carry_raw = redis_get('economic:carry_trade:signals')
        if carry_raw and isinstance(carry_raw, dict) and carry_raw.get('success'):
            cpi = carry_raw.get('cpi', {})
            cpi_score = cpi.get('score', 0)
            cpi_level = cpi.get('level', 'LOW')
            carry_signals = carry_raw.get('signals', [])

            # Noeud CPI (toujours present si score > 20)
            if cpi_score > 20:
                nid = 'fin_carry_pressure'
                nodes.append({
                    'id': nid,
                    'label': f"Carry Pressure ({cpi_score:.0f})",
                    'type': 'finance',
                    'value': min(1.0, cpi_score / 100),
                    'delta': (cpi_score - 30) / 100,  # >0 si au-dessus de baseline
                    'domain': 'financial',
                    'location': '',
                    'blurb': f"Carry Pressure Index: {cpi_score:.1f}/100 ({cpi_level}). "
                             f"{len(carry_signals)} signaux actifs.",
                })
                node_ids.add(nid)

            # Noeuds par signal high/critical
            for sig in carry_signals:
                sev = sig.get('severity', 'low')
                if sev not in ('high', 'critical'):
                    continue
                sig_name = sig.get('signal', 'unknown')
                nid = f"carry_{sig_name.lower()}"
                if nid in node_ids:
                    continue
                nodes.append({
                    'id': nid,
                    'label': sig.get('badge', sig_name),
                    'type': 'finance',
                    'value': 0.9 if sev == 'critical' else 0.7,
                    'delta': sig.get('value', 0) / 100 if sig.get('value') else 0,
                    'domain': 'financial',
                    'location': '',
                    'blurb': sig.get('description', f'Signal carry trade: {sig_name}'),
                    '_carry_signal': sig_name,
                })
                node_ids.add(nid)
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Carry Trade: %s', e)

    # ── 9A. TANKAN — signal emotionnel Japon (type=market) ─────────────
    try:
        boj_snap = redis_get('economic:boj:snapshot')
        if boj_snap and isinstance(boj_snap, dict):
            boj_ind = boj_snap.get('indicators', {})
            tankan = boj_ind.get('tankan_mfg', {})
            if isinstance(tankan, dict) and tankan.get('value') is not None:
                tk_val = float(tankan['value'])
                # TANKAN DI : >0 = optimisme, <0 = pessimisme, +-50 extreme
                # Noeud significatif si |DI| > 5 (mouvement notable)
                if abs(tk_val) > 5:
                    nid = 'eco_tankan_mfg'
                    sentiment = 'optimiste' if tk_val > 0 else 'pessimiste'
                    severity = 'critical' if abs(tk_val) > 30 else 'high' if abs(tk_val) > 15 else 'medium'
                    change = tankan_evidence(tankan)        # O1 : variation trimestrielle, pas le niveau
                    nodes.append({
                        'id': nid,
                        'label': f"TANKAN Mfg {tk_val:+.0f}",
                        'type': 'market',
                        'value': min(1.0, abs(tk_val) / 50),
                        'delta': change,  # >0 = amélioration du moral des grandes entreprises JP
                        'domain': 'financial',
                        'location': 'JP',
                        'blurb': f"TANKAN Large Manufacturing DI: {tk_val:+.0f} "
                                 f"({sentiment}). Enquete trimestrielle BOJ — "
                                 f"indicateur leader sentiment entreprises japonaises.",
                    })
                    node_ids.add(nid)

                    # Edge : TANKAN → carry_pressure (si les deux existent)
                    if 'fin_carry_pressure' in node_ids:
                        links.append({
                            'source': nid,
                            'target': 'fin_carry_pressure',
                            'weight': 0.6,
                            'label': 'sentiment_jp_carry',
                            'type': 'bond_signal',
                        })
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] TANKAN: %s', e)

    # ── 9B. Crisis Cascade Index (type=finance) ─────────────────────────
    try:
        cascade_raw = redis_get('economic:cascade_index:signals')
        if cascade_raw and isinstance(cascade_raw, dict) and cascade_raw.get('success'):
            cci = cascade_raw.get('cci', {})
            cci_score = cci.get('score')       # None : aucune composante mesurée (audit du 16/10/2026, Q3)
            cci_level = cci.get('level')
            cascade_signals = cascade_raw.get('signals', [])
            active_vectors = cci.get('active_vectors', 0)

            # Noeud CCI (present si score > 25)
            if isinstance(cci_score, (int, float)) and cci_score > 25:
                nid = 'fin_cascade_index'
                nodes.append({
                    'id': nid,
                    'label': f"Cascade Index ({cci_score:.0f})",
                    'type': 'finance',
                    'value': min(1.0, cci_score / 100),
                    'delta': (cci_score - 30) / 100,
                    'domain': 'financial',
                    'location': '',
                    'blurb': f"Crisis Cascade Index: {cci_score:.1f}/100 ({cci_level}). "
                             f"{active_vectors}/6 vecteurs actifs, "
                             f"{len(cascade_signals)} signaux.",
                })
                node_ids.add(nid)

            # Noeuds pour signaux critical uniquement (eviter surcharge)
            for sig in cascade_signals:
                if sig.get('severity') != 'critical':
                    continue
                sig_name = sig.get('signal', 'unknown')
                nid = f"cascade_{sig_name.lower()}"
                if nid in node_ids:
                    continue
                nodes.append({
                    'id': nid,
                    'label': sig.get('badge', sig_name),
                    'type': 'finance',
                    'value': 0.9,
                    'delta': sig.get('value', 0) / 100 if isinstance(sig.get('value'), (int, float)) else 0,
                    'domain': 'financial',
                    'location': '',
                    'blurb': sig.get('description', f'Signal cascade: {sig_name}'),
                    '_cascade_signal': sig_name,
                })
                node_ids.add(nid)
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Cascade Index: %s', e)

    # ── 9C. Correlation Regime (type=finance) ──────────────────────────
    try:
        corr_raw = redis_get('economic:correlations:signals')
        if corr_raw and isinstance(corr_raw, dict) and corr_raw.get('success'):
            # Le calcul publie le régime sous regime.regime et le score sous regime_score.score ; regime.score et
            # regime.type lus jusqu'au 16/10/2026 n'existaient pas : le nœud n'apparaissait jamais (audit Q5).
            regime = corr_raw.get('regime') or {}
            regime_score = (corr_raw.get('regime_score') or {}).get('score')
            regime_type = regime.get('regime', 'UNKNOWN')
            anomalies = corr_raw.get('anomalies', [])
            corr_signals = corr_raw.get('signals', [])

            # Noeud régime corrélation (présent si score > 25)
            if isinstance(regime_score, (int, float)) and regime_score > 25:
                nid = 'fin_correlation_regime'
                nodes.append({
                    'id': nid,
                    'label': f"Corrélations ({regime_type})",
                    'type': 'finance',
                    'value': min(1.0, regime_score / 100),
                    'delta': (regime_score - 30) / 100,
                    'domain': 'financial',
                    'location': '',
                    'blurb': f"Régime corrélations: {regime_type} (score {regime_score:.0f}/100). "
                             f"{len(anomalies)} anomalies, {len(corr_signals)} signaux.",
                })
                node_ids.add(nid)

            # Noeuds pour signaux critiques uniquement
            for sig in corr_signals:
                if sig.get('severity') != 'critical':
                    continue
                sig_name = sig.get('signal', 'unknown')
                nid = f"corr_{sig_name.lower()}"
                if nid in node_ids:
                    continue
                nodes.append({
                    'id': nid,
                    'label': sig.get('badge', sig_name),
                    'type': 'finance',
                    'value': 0.85,
                    'delta': sig.get('value', 0) / 100 if isinstance(sig.get('value'), (int, float)) else 0,
                    'domain': 'financial',
                    'location': '',
                    'blurb': sig.get('description', f'Signal corrélation: {sig_name}'),
                    '_corr_signal': sig_name,
                })
                node_ids.add(nid)
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Correlation Regime: %s', e)

    # ── 9D. Market Regime Detector (type=finance) ────────────────────────
    try:
        mr_raw = redis_get('economic:market_regime:signals')
        # Régime inconnu (aucune composante mesurée) : pas de nœud (audit du 16/10/2026, Q2)
        if mr_raw and isinstance(mr_raw, dict) and mr_raw.get('success') \
                and isinstance(mr_raw.get('composite_score'), (int, float)):
            mr_regime = mr_raw.get('regime')
            mr_score = mr_raw['composite_score']
            mr_conf = mr_raw.get('confidence', 0)
            mr_sigs = mr_raw.get('signals', [])
            mr_trans = mr_raw.get('transitions', [])

            nid = 'fin_market_regime'
            nodes.append({
                'id': nid,
                'label': f"Régime: {mr_regime}",
                'type': 'finance',
                'value': min(1.0, mr_score / 100),
                'delta': (mr_score - 35) / 100,
                'domain': 'financial',
                'location': '',
                'blurb': f"Régime de marché: {mr_regime} (score {mr_score:.0f}/100, "
                         f"confiance {mr_conf:.0%}). "
                         f"{len(mr_sigs)} signaux, {len(mr_trans)} transitions détectées.",
            })
            node_ids.add(nid)
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Market Regime: %s', e)

    # ── 9F. Bond Signals (type=finance) ───────────────────────────────
    try:
        bond_raw = redis_get('economic:bonds:signals')
        bond_data = bond_raw.get('bonds') if isinstance(bond_raw, dict) else None
        # Sans aucun taux mesuré, l'absence de signal n'est pas un calme mesuré : pas de nœud (lot 8, 20/12/2026 ;
        # avant : nœud à 0 publié même quand toutes les sources de taux avaient échoué)
        if isinstance(bond_data, dict) and bond_data and bond_raw.get('success'):
            bond_signals = bond_raw.get('signals', [])
            # Résumé : liste de lignes {name, value, unit} (avant : la liste était tronquée comme un texte)
            summary = '; '.join(f"{s.get('name')} {s.get('value')} {s.get('unit', '')}".strip()
                                for s in (bond_raw.get('summary') or []) if isinstance(s, dict))

            # Calculer un score agrégé à partir des signaux
            sev_weights = {'critical': 1.0, 'high': 0.7, 'medium': 0.4, 'low': 0.15}
            bond_score = sum(sev_weights.get(s.get('severity', 'low'), 0.1)
                             for s in bond_signals) / max(1, len(bond_signals)) * 100
            bond_score = min(100, bond_score)

            us_10y = bond_data.get('us_10y', '—')
            de_10y = bond_data.get('de_10y', '—')
            vix = bond_raw.get('vix', '—')
            high_count = sum(1 for s in bond_signals if s.get('severity') in ('high', 'critical'))

            nid = 'fin_bond_signals'
            nodes.append({
                'id': nid,
                'label': f"Bonds ({len(bond_signals)} sig.)",
                'type': 'finance',
                'value': min(1.0, bond_score / 100),
                'delta': (bond_score - 30) / 100,
                'domain': 'financial',
                'location': '',
                'blurb': f"Signaux obligataires: {len(bond_signals)} signaux "
                         f"({high_count} high/critical). "
                         f"US 10Y: {us_10y}%, DE 10Y: {de_10y}%, VIX: {vix}. "
                         f"{summary[:120] if summary else ''}",
            })
            node_ids.add(nid)
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Bond Signals: %s', e)

    # ── 9E. Logistics Stress Index (type=logistics) ─────────────────────
    lsi_node = None
    lsi_corridor_nodes = []
    try:
        lsi_raw = redis_get('economic:logistics_stress:signals')
        if lsi_raw and isinstance(lsi_raw, dict) and lsi_raw.get('success'):
            lsi_score = lsi_raw.get('score', 0)
            lsi_level = lsi_raw.get('level_label', lsi_raw.get('level', '?'))
            lsi_conf = lsi_raw.get('confidence', 0)
            lsi_corridors = lsi_raw.get('corridors', [])
            lsi_chokepoints = lsi_raw.get('chokepoints', [])
            lsi_signals = lsi_raw.get('signals', [])

            stressed_corridors = [c for c in lsi_corridors if c.get('stress', 0) > 50]
            stressed_cps = [c for c in lsi_chokepoints if c.get('risk', 0) > 70]

            # Nœud agrégateur LSI (seuil score > 30)
            if lsi_score is not None and lsi_score > 30:     # score None : aucune composante mesurée
                nid = 'fin_logistics_stress'
                lsi_node = {
                    'id': nid,
                    'label': f"LSI ({lsi_score:.0f})",
                    'type': 'logistics',
                    'value': min(1.0, lsi_score / 100),
                    'delta': (lsi_score - 30) / 100,
                    'domain': 'strategic',
                    'location': '',
                    'blurb': f"Logistics Stress Index: {lsi_score:.1f}/100 ({lsi_level}), "
                             f"confiance {lsi_conf}%. "
                             f"{len(stressed_corridors)} corridor(s) sous tension, "
                             f"{len(lsi_signals)} signaux.",
                }
                nodes.append(lsi_node)
                node_ids.add(nid)

            # Les corridors sont des nœuds de structure (corridor_wiring, O2) : le LSI ne leur apporte que leur stress
            lsi_corridor_nodes = lsi_corridors

            # 1 chokepoint le plus risqué (risk > 70)
            if stressed_cps:
                cp = stressed_cps[0]
                nid = f"lsi_chokepoint_{cp['name'].lower()}"
                if nid not in node_ids:
                    nodes.append({
                        'id': nid,
                        'label': f"⚠ {cp['name']}",
                        'type': 'logistics',
                        'value': min(1.0, cp['risk'] / 100),
                        'delta': (cp['risk'] - 50) / 100,
                        'domain': 'strategic',
                        'location': '',
                        'blurb': f"Chokepoint {cp['name']} — risque {cp['risk']}/100, "
                                 f"{cp.get('oil_mbpd', '?')}M bpd pétrole. "
                                 f"Δ trafic: {cp.get('density_delta', 'N/A')}%",
                    })
                    node_ids.add(nid)
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] LSI: %s', e)

    # ── 9G. Market Breadth (type=finance) ──────────────────────────────
    try:
        bsi_raw = redis_get('economic:breadth:signals')
        if bsi_raw and isinstance(bsi_raw, dict) and bsi_raw.get('success'):
            # Le calcul publie l'indice sous 'bsi' (precompute_breadth) ; la clé 'breadth_score' lue jusqu'au
            # 16/10/2026 n'existait pas : le nœud n'apparaissait jamais. Score None : rien de mesuré.
            bsi_score = bsi_raw.get('bsi') or bsi_raw.get('breadth_score') or {}
            score_val = bsi_score.get('score')
            bsi_level = bsi_score.get('level', '?')
            bsi_signals = bsi_raw.get('signals', [])
            if isinstance(score_val, (int, float)) and score_val > 15:  # seuil WATCH
                nid = 'fin_breadth'
                nodes.append({
                    'id': nid,
                    'label': f"Breadth ({score_val:.0f})",
                    'type': 'finance',
                    'value': min(1.0, score_val / 100),
                    'delta': (score_val - 30) / 100,
                    'domain': 'financial',
                    'location': '',
                    'blurb': f"Market Breadth Stress: {score_val:.1f}/100 ({bsi_level}). "
                             f"{len(bsi_signals)} signal(s). "
                             f"{bsi_raw.get('summary', '')}",
                })
                node_ids.add(nid)
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Breadth: %s', e)

    # ── 9H. Refuge Flow (type=finance) ─────────────────────────────────
    try:
        rfi_raw = redis_get('economic:refuge_flow:signals')
        if rfi_raw and isinstance(rfi_raw, dict) and rfi_raw.get('success'):
            # Le calcul publie l'indice sous 'rfi' (precompute_refuge_flow) ; la cle
            # 'refuge_score' lue ici n'existait pas : le noeud n'apparaissait jamais.
            rfi_score = rfi_raw.get('rfi') or rfi_raw.get('refuge_score') or {}
            score_val = rfi_score.get('score')     # None : rien de mesuré (audit du 16/10/2026, Q4)
            rfi_level = rfi_score.get('level', '?')
            rfi_signals = rfi_raw.get('signals', [])
            if isinstance(score_val, (int, float)) and score_val > 15:  # seuil WATCH
                nid = 'fin_refuge_flow'
                nodes.append({
                    'id': nid,
                    'label': f"Refuge ({score_val:.0f})",
                    'type': 'finance',
                    'value': min(1.0, score_val / 100),
                    'delta': (score_val - 30) / 100,
                    'domain': 'financial',
                    'location': '',
                    'blurb': f"Refuge Flow Index: {score_val:.1f}/100 ({rfi_level}). "
                             f"{len(rfi_signals)} signal(s). "
                             f"{rfi_raw.get('summary', '')}",
                })
                node_ids.add(nid)
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Refuge Flow: %s', e)

    # ── 9I. Index Concentration (type=finance) ─────────────────────────
    try:
        conc_raw = redis_get('economic:concentration:signals')
        if conc_raw and isinstance(conc_raw, dict) and conc_raw.get('success'):
            conc_score = conc_raw.get('concentration_score', {})
            score_val = conc_score.get('score', 0)
            conc_level = conc_score.get('level', '?')
            conc_signals = conc_raw.get('signals', [])
            if score_val > 20:  # seuil MODERATE
                nid = 'fin_concentration'
                nodes.append({
                    'id': nid,
                    'label': f"Concentration ({score_val:.0f})",
                    'type': 'finance',
                    'value': min(1.0, score_val / 100),
                    'delta': (score_val - 30) / 100,
                    'domain': 'financial',
                    'location': '',
                    'blurb': f"Index Concentration Risk: {score_val:.1f}/100 ({conc_level}). "
                             f"{len(conc_signals)} signal(s). "
                             f"{conc_raw.get('summary', '')}",
                })
                node_ids.add(nid)
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Concentration: %s', e)

    # ── 9J. Energy Stress nodes (type=energy) ──────────────────────────
    try:
        esi_all = redis_get('energy:esi:all')
        if esi_all and isinstance(esi_all, dict):
            for iso, esi_data in esi_all.items():
                score = esi_data.get('score', 0)
                if score > 60 and (MAX_NODES is None or len(nodes) < MAX_NODES):
                    node_id = f'energy_stress_{iso}'
                    nodes.append({
                        'id': node_id,
                        'label': f'Stress energetique {iso}',
                        'type': 'energy',
                        'value': min(1.0, score / 100),
                        'delta': score - 50,
                        'domain': 'energy',
                        'location': iso,
                        'blurb': f'ESI {score}/100 — {esi_data.get("level_label", "?")}',
                        'size': max(4, score / 10),
                    })
                    node_ids.add(node_id)
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Energy nodes: %s', e)

    # ── 9K. Chaines causales Archiviste (seedees, historiques, decouvertes, analogies) ──
    # Le moteur d'intelligence apprend ses chaines causales via l'Archiviste.
    # Chaque chaine devient un noeud 'causal' + liens cause→chaine→effet :
    #   - decouvertes (correlations OMEGA promues) : rattachees aux noeuds de leurs
    #     series par identifiant, avec le signe (rho) et le delai mesures ;
    #   - analogies (III-3) : cause = noeud de la metrique OMEGA, lien
    #     'causal_historical' vers la chaine analogue (heritage historique) ;
    #   - chaines redigees : rattachement par au moins deux mots significatifs
    #     (ou un mot-cle) ; effet direct, puis effets de second ordre ('causal_indirect').
    # Le rattachement par le texte (chaines redigees, effet des analogies) se fait en
    # 7P3, une fois crees les noeuds des series de resonance : c'est sur ces series
    # (Brent, gaz, risque materiaux, Facteur Z...) qu'OMEGA mesure les correlations
    # par lesquelles des chaines distinctes se croisent.
    _causal_chain_count = 0
    _pending_series_links = []   # chaines decouvertes, rattachees en 7P2
    _pending_text_chains = []    # chaines redigees, rattachees en 7P3
    _pending_analogy_effects = []  # effet des analogies, rattache en 7P3
    try:
        from Flask.archiviste_v4.core.database import ArchivisteDatabaseV4
        arch_db = ArchivisteDatabaseV4()
        all_chains = arch_db.search_causal_chains(limit=CAUSAL_CHAIN_LIMIT)
        analogies = []

        for chain in all_chains:
            chain_id = chain.get('chain_id', '')
            if not chain_id:
                continue
            node_id = f'causal_{chain_id}'
            if node_id in node_ids:
                continue

            confidence = chain.get('confidence', 0.5)
            mechanism = chain.get('mechanism', '?')
            source_type = chain.get('source_type', 'seeded')
            cause_text = chain.get('cause', '')
            effect_text = chain.get('effect', '')
            val_count = chain.get('validation_count', 0)
            inval_count = chain.get('invalidation_count', 0)
            examples = chain.get('historical_examples') or []
            first_example = examples[0] if examples and isinstance(examples[0], dict) else {}

            # Noeud chaine causale
            label = cause_text[:40] if len(cause_text) > 40 else cause_text
            is_historical = source_type == 'historical'

            # Extraire l'annee de reference si historique (depuis chain_id ou keywords)
            historical_year = ''
            if is_historical:
                import re
                _year_match = re.search(r'(\d{4})', chain_id)
                if _year_match:
                    historical_year = _year_match.group(1)

            node = {
                'id': node_id,
                'label': label,
                'type': 'causal',
                'value': confidence,
                'delta': val_count - inval_count,
                'domain': 'causal',
                'blurb': (f'[Boyer {mechanism}] {cause_text} → {effect_text} '
                          f'(conf={confidence:.0%}, +{val_count}/-{inval_count}, {source_type})'),
                'size': max(4, confidence * 10),
                'mechanism': mechanism,
                'source_type': source_type,
                'is_historical': is_historical,
                'historical_year': historical_year,
                'validation_count': val_count,
                'invalidation_count': inval_count,
            }
            nodes.append(node)
            node_ids.add(node_id)
            _causal_chain_count += 1

            if source_type == 'discovered' and str(mechanism).startswith('omega_resonance:'):
                lag = int(first_example.get('lag_days') or 0)
                relation = first_example.get('relation') or ('precedes' if lag else 'co_movement')
                rho = first_example.get('rho')
                node.update({'relation': relation, 'rho': rho, 'lag_days': abs(lag)})
                _pending_series_links.append({
                    'node_id': node_id, 'cause': cause_text, 'effect': effect_text,
                    'relation': relation, 'rho': rho, 'lag_days': abs(lag),
                    'confidence': confidence,
                })
                continue

            if source_type == 'analogy':
                node.update({
                    'analogy_of': first_example.get('analogue_chain_id', ''),
                    'metric': first_example.get('metric', ''),
                    'expires_at': chain.get('expires_at'),
                })
                analogies.append((node, first_example, effect_text, confidence))
                continue

            _pending_text_chains.append({
                'node_id': node_id, 'label': label, 'cause': cause_text, 'effect': effect_text,
                'keywords': chain.get('keywords') or [], 'confidence': confidence,
            })

        # Analogies : la variation OMEGA d'aujourd'hui, reliee a son precedent
        for node, example, effect_text, confidence in analogies:
            node_id = node['id']
            metric = example.get('metric', '')
            if metric:
                metric_node = f'mkt_{metric}'
                if metric_node not in node_ids:
                    metric_label = _METRIC_LABELS.get(metric) or example.get('variation', {}).get('label') or metric
                    nodes.append({
                        'id': metric_node,
                        'label': metric_label,
                        'type': 'market',
                        'value': 0.3,
                        'delta': 0,
                        'domain': _METRIC_DOMAINS.get(metric, 'financial'),
                        'location': '',
                        'blurb': f"{metric_label} : variation a l'origine d'une analogie historique active.",
                        '_match_terms': metric,
                    })
                    node_ids.add(metric_node)
                trigger = {
                    'source': metric_node,
                    'target': node_id,
                    'weight': round(confidence, 2),
                    'type': 'causal_trigger',
                    'label': f"declenche: {node['label']}",
                }
                # L'analogie vaut pour une variation dans le sens observe
                pct = (example.get('variation') or {}).get('pct_change')
                if isinstance(pct, (int, float)) and pct:
                    trigger['direction'] = _direction_label(1 if pct > 0 else -1)
                    trigger['direction_source'] = 'variation'
                links.append(trigger)
            analogue_node = f"causal_{node.get('analogy_of', '')}"
            if analogue_node in node_ids:
                links.append({
                    'source': node_id,
                    'target': analogue_node,
                    'weight': round(confidence, 2),
                    'type': 'causal_historical',
                    'label': 'analogie : ' + str(example.get('analogue_cause', ''))[:40],
                })
            _pending_analogy_effects.append((node_id, effect_text, confidence))

        if _causal_chain_count:
            logger.info('[OMEGA:GRAPH] %d chaines causales Archiviste injectees (%d analogies)',
                        _causal_chain_count, len(analogies))
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Archiviste causal chains: %s', e)

    # ── Limiter les nœuds ────────────────────────────────────────────────
    # Garantir les nœuds structurels (pays, secteurs, finance, energy, causal) puis remplir
    # par valeur avec les media/logistics
    structural = [n for n in nodes if n['id'].startswith(('producer_', 'sector_', 'fin_', 'demand_', 'carry_', 'cascade_', 'corr_', 'regime_', 'lsi_', 'energy_stress_', 'causal_'))]
    others = [n for n in nodes if not n['id'].startswith(('producer_', 'sector_', 'fin_', 'demand_', 'carry_', 'cascade_', 'corr_', 'regime_', 'lsi_', 'energy_stress_', 'causal_'))]
    others.sort(key=lambda n: n.get('value', 0), reverse=True)
    if MAX_NODES is not None:
        nodes = structural + others[:max(0, MAX_NODES - len(structural))]
    node_ids = {n['id'] for n in nodes}

    # ── Garantie plancher ────────────────────────────────────────────────
    if len(nodes) < 5:
        for anchor in _ANCHOR_NODES:
            if anchor['id'] not in node_ids and len(nodes) < 6:
                a = dict(anchor)
                a['value'] = 0.2
                a['delta'] = 0.0
                a['location'] = ''
                nodes.append(a)
                node_ids.add(a['id'])

    # ── Construction des liens ───────────────────────────────────────────

    # 7A. Liens causaux Oracle (Intelligence Engine)
    try:
        from Flask.lib.intelligence_engine import (
            _CAUSAL_LINKS, _locations_linked
        )
        event_nodes = [n for n in nodes if n['type'] == 'event' and n.get('_etype')]
        for i, n1 in enumerate(event_nodes):
            for n2 in event_nodes[i + 1:]:
                t1, t2 = n1['_etype'], n2['_etype']
                pair = (t1, t2)
                pair_rev = (t2, t1)
                desc = _CAUSAL_LINKS.get(pair) or _CAUSAL_LINKS.get(pair_rev)
                if not desc:
                    continue
                loc1, loc2 = n1.get('location', ''), n2.get('location', '')
                if not _locations_linked(loc1, loc2):
                    continue
                weight = (_val(n1) + _val(n2)) / 2
                links.append({
                    'source': n1['id'], 'target': n2['id'],
                    'weight': round(weight, 2),
                    'type': 'causal',
                    'label': desc,
                })
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Causal links: %s', e)

    # 7B. Liens cross-domaine (métriques OMEGA de domaines différents, mêmes niveaux)
    try:
        market_nodes = [n for n in nodes if n['type'] == 'market']
        for i, n1 in enumerate(market_nodes):
            for n2 in market_nodes[i + 1:]:
                d1, d2 = n1.get('domain', ''), n2.get('domain', '')
                if d1 == d2:
                    continue  # même domaine, pas un lien cross
                # delta absent (O1 : TANKAN hors fenêtre de publication) : aucun co-mouvement, pas une erreur
                delta1, delta2 = n1.get('delta') or 0, n2.get('delta') or 0
                same_dir = (delta1 > 0 and delta2 > 0) or (delta1 < 0 and delta2 < 0)
                if same_dir:
                    weight = min(0.9, (abs(delta1) + abs(delta2)) * 5)
                    links.append({
                        'source': n1['id'], 'target': n2['id'],
                        'weight': round(weight, 2),
                        'type': 'cross_domain',
                        'label': f"Co-mouvement {n1['label']} ↔ {n2['label']}",
                    })
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Cross-domain links: %s', e)

    # 7C. Liens événement → marché (événement dans même zone qu'un impact marché)
    try:
        from Flask.lib.intelligence_engine import _locations_linked as _loc_linked
        event_nodes2 = [n for n in nodes if n['type'] == 'event']
        market_nodes2 = [n for n in nodes if n['type'] in ('market', 'finance')]
        for evt in event_nodes2:
            for mkt in market_nodes2:
                # Relier les événements énergétiques aux commodités
                etype = evt.get('_etype', '')
                if etype in ('energy_crisis', 'sanctions_pressure'):
                    mkt_label = mkt.get('label', '').lower()
                    if any(k in mkt_label for k in ('wti', 'brent', 'gaz', 'pétrole', 'oil', 'gas')):
                        # Une sanction ne pèse sur un cours de l'énergie que si elle vise un de ses producteurs (addendum
                        # 62) ; avant : toute sanction, « Sanctions américaines contre le Rwanda » montait le pétrole
                        if etype == 'sanctions_pressure' and not sanction_hits_market(evt, mkt_label):
                            continue
                        # Un contrôle à l'exportation d'un matériau (gallium vers les États-Unis) ne coupe pas le
                        # pétrole de sa destination : il passe par le canal des contrôles à l'exportation (addendum 84)
                        if etype == 'sanctions_pressure' and _export_of_material(evt):
                            continue
                        weight = (_val(evt) + _val(mkt)) / 2
                        links.append({
                            'source': evt['id'], 'target': mkt['id'],
                            'weight': round(min(weight, 0.95), 2),
                            'type': 'event_market',
                            'label': f"{evt['label']} → {mkt['label']}",
                        })
                # Relier market_shock au F&G
                if etype == 'market_shock' and mkt['id'] == 'fin_fear_greed':
                    links.append({
                        'source': evt['id'], 'target': mkt['id'],
                        'weight': round(_val(evt), 2),
                        'type': 'event_finance',
                        'label': f"Choc marché → Fear & Greed",
                    })
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Event→market links: %s', e)

    # 7D. Liens evenements → materiaux : l'evenement a lieu dans un pays producteur
    # (>= 10 % de part, omega_knowledge.PRODUCERS) du materiau. La regle « meme
    # region » ne rapprochait jamais les deux vocabulaires (evenements : Europe,
    # Mer Rouge, Chine... ; materiaux : EU27, ASIAPAC, AMERICAS), sauf par le joker
    # « Global » : trois anomalies radio « Global » etaient reliees a chacun des
    # materiaux (207 liens sans fondement).
    try:
        from Flask.lib.omega_knowledge import PRODUCERS
        producing = {}   # pays (termes significatifs du nom ou du code) -> materiaux
        for mat, prods in PRODUCERS.items():
            for p in prods:
                if p.get('share', 0) < 0.10:
                    continue
                for name in (p.get('country_name', ''), p.get('country', '')):
                    key = frozenset(_match_tokens(name))
                    if key:
                        producing.setdefault(key, set()).add(mat)
        flux_by_material = {f.get('label', '').split('(')[0].strip().upper(): f
                            for f in nodes if f['type'] == 'logistics'}
        from Flask.lib.omega_zones import countries_named
        war, _names = war_territories(nodes), _country_names()
        for evt in nodes:
            # Les pays producteurs sont deja relies a leurs materiaux (produces)
            if evt['type'] != 'event' or evt['id'].startswith('producer_') or not carries_supply_risk(
                    evt, war, countries_named(evt.get('location', ''), _names)):
                continue
            for mat in sorted(producing.get(frozenset(_match_tokens(evt.get('location', ''))), ())):
                flux = flux_by_material.get(mat)
                if not flux:
                    continue
                weight = (_val(flux) + _val(evt)) / 2
                links.append({
                    'source': evt['id'], 'target': flux['id'],
                    'weight': round(min(weight, 0.85), 2),
                    'type': 'event_logistics',
                    'label': f"{evt['label']} → {flux['label']}",
                })
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Flux→event links: %s', e)

    # 7E. Liens clusters narratifs → événements (entités partagées)
    try:
        media_nodes = [n for n in nodes if n['type'] == 'media' and n.get('_entities')]
        event_nodes4 = [n for n in nodes if n['type'] == 'event']
        for media in media_nodes:
            ents = set(str(e).lower() for e in media.get('_entities', []))
            countries = set(str(c).lower() for c in media.get('_countries', []))
            for evt in event_nodes4:
                loc = evt.get('location', '').lower()
                label = evt.get('label', '').lower()
                # Match si location ou label de l'événement dans les entités du cluster
                if loc and (loc in ents or loc in countries):
                    weight = _val(media) * 0.8
                    links.append({
                        'source': media['id'], 'target': evt['id'],
                        'weight': round(min(weight, 0.8), 2),
                        'type': 'media_event',
                        'label': f"Couverture: {media['label']} ↔ {evt['label']}",
                    })
                elif any(w in ents for w in label.split() if len(w) > 3):
                    weight = _val(media) * 0.6
                    links.append({
                        'source': media['id'], 'target': evt['id'],
                        'weight': round(min(weight, 0.7), 2),
                        'type': 'media_event',
                        'label': f"Narratif: {media['label']} ↔ {evt['label']}",
                    })
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Media→event links: %s', e)

    # 7F. Lien Facteur Z → clusters médiatiques (dissonance → narratif)
    try:
        fz_node = next((n for n in nodes if n['id'] == 'demand_facteur_z'), None)
        if fz_node:
            media_nodes2 = [n for n in nodes if n['type'] == 'media']
            for media in media_nodes2[:3]:  # top 3 clusters seulement
                links.append({
                    'source': fz_node['id'], 'target': media['id'],
                    'weight': round(_val(fz_node) * 0.7, 2),
                    'type': 'demand_media',
                    'label': f"Dissonance → {media['label']}",
                })
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] FacteurZ→media links: %s', e)

    # 7G. Liens Logistics↔Logistics (meme region), quand la region les distingue.
    # Si tous les materiaux a risque partagent une region (le cas d'EU27, ASIAPAC
    # et AMERICAS aujourd'hui), la relier deux a deux n'apprend rien et formait
    # une grappe de n(n-1)/2 liens par region (759 liens).
    try:
        flux_nodes2 = [n for n in nodes if n['type'] == 'logistics'
                       and (n.get('regions') or n.get('location'))]
        regions_of = {n['id']: set(n.get('regions') or [n.get('location')]) for n in flux_nodes2}
        region_count = {}
        for regs in regions_of.values():
            for reg in regs:
                region_count[reg] = region_count.get(reg, 0) + 1
        distinctive = {reg for reg, c in region_count.items() if c < len(flux_nodes2)}
        for i, n1 in enumerate(flux_nodes2):
            for n2 in flux_nodes2[i + 1:]:
                shared = regions_of[n1['id']] & regions_of[n2['id']] & distinctive
                if shared:
                    weight = (_val(n1) + _val(n2)) / 2 * 0.7
                    links.append({
                        'source': n1['id'], 'target': n2['id'],
                        'weight': round(min(weight, 0.8), 2),
                        'type': 'co_region',
                        'label': f"Même région: {', '.join(sorted(shared))}",
                    })
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Logistics↔Logistics links: %s', e)

    # 7H. Clusters narratifs : un noeud parent par pays, et un recoupement
    # narratif quand deux clusters partagent au moins deux pays ou entites.
    # Un seul pays commun (Etats-Unis, Iran...) reliait presque tous les clusters
    # deux a deux (965 liens) : ce n'est pas un recit commun mais un lieu commun.
    # Le pays devient le parent des clusters qui le mentionnent (un lien par
    # cluster) ; le noeud du pays producteur sert de parent quand il existe.
    try:
        media_with_ents = [n for n in nodes if n['type'] == 'media'
                           and (n.get('_entities') or n.get('_countries'))]
        for i, n1 in enumerate(media_with_ents):
            ents1 = set(str(e).lower() for e in n1.get('_entities', []))
            ctry1 = set(str(c).lower() for c in n1.get('_countries', []))
            for n2 in media_with_ents[i + 1:]:
                ents2 = set(str(e).lower() for e in n2.get('_entities', []))
                ctry2 = set(str(c).lower() for c in n2.get('_countries', []))
                shared = (ents1 & ents2) | (ctry1 & ctry2)
                if len(shared) >= NARRATIVE_OVERLAP_MIN_SHARED:
                    weight = min(len(shared) * 0.15, 0.75)
                    links.append({
                        'source': n1['id'], 'target': n2['id'],
                        'weight': round(weight, 2),
                        'type': 'narrative_overlap',
                        'label': f"Entités communes: {', '.join(sorted(shared)[:3])}",
                    })

        clusters_by_country = {}
        for m in media_with_ents:
            for cc in {str(c).upper() for c in m.get('_countries', []) if c}:
                clusters_by_country.setdefault(cc, []).append(m)
        names = _country_names()
        for cc, members in sorted(clusters_by_country.items()):
            hub = f'producer_{cc}' if f'producer_{cc}' in node_ids else f'country_{cc}'
            if hub not in node_ids:
                if len(members) < 2:
                    continue   # un parent n'a de sens que pour plusieurs clusters
                name = names.get(cc, cc)
                nodes.append({
                    'id': hub,
                    'label': name,
                    'type': 'event',
                    'value': min(1.0, 0.2 + 0.05 * len(members)),
                    'delta': 0.0,
                    'domain': 'geopolitique',
                    'location': name,
                    'blurb': f"{name} : pays commun a {len(members)} clusters narratifs.",
                    'is_parent': True,
                })
                node_ids.add(hub)
            hub_label = next((n['label'] for n in nodes if n['id'] == hub), cc)
            for m in members:
                links.append({
                    'source': m['id'], 'target': hub,
                    'weight': round(min(_val(m) * 0.6, 0.7), 2),
                    'type': 'media_event',
                    'label': f"Couverture: {m['label'][:30]} → {hub_label}",
                })
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Media↔Media links: %s', e)

    # 7I. Liens Media↔Logistics (cluster narratif lié à un matériau/région)
    # Mapping pays producteurs → matériaux pour connecter narratifs géo aux flux
    _PRODUCER_COUNTRIES = {
        'china': ['GALLIUM', 'GERMANIUM', 'RARE_EARTHS', 'TUNGSTEN', 'ANTIMONY',
                  'GRAPHITE', 'INDIUM', 'VANADIUM', 'MANGANESE'],
        'chine': ['GALLIUM', 'GERMANIUM', 'RARE_EARTHS', 'TUNGSTEN', 'ANTIMONY',
                  'GRAPHITE', 'INDIUM', 'VANADIUM', 'MANGANESE'],
        'congo': ['COBALT', 'TANTALUM', 'COBALT'],
        'rdc': ['COBALT', 'TANTALUM'],
        'australia': ['LITHIUM', 'RARE_EARTHS', 'TITANIUM'],
        'australie': ['LITHIUM', 'RARE_EARTHS', 'TITANIUM'],
        'chile': ['LITHIUM', 'COBALT'], 'chili': ['LITHIUM', 'COBALT'],
        'russia': ['PALLADIUM', 'PLATINUM', 'NICKEL', 'TITANIUM'],
        'russie': ['PALLADIUM', 'PLATINUM', 'NICKEL', 'TITANIUM'],
        'south africa': ['PLATINUM', 'PALLADIUM', 'MANGANESE'],
        'brazil': ['NIOBIUM', 'TANTALUM'], 'bresil': ['NIOBIUM', 'TANTALUM'],
        'indonesia': ['NICKEL', 'TITANIUM'], 'indonesie': ['NICKEL', 'TITANIUM'],
        'taiwan': ['GALLIUM', 'INDIUM'],  # semi-conducteurs
    }
    # Mots-clés sectoriels qui connectent aux matériaux critiques
    _SECTOR_KEYWORDS = {
        'semiconductor': ['GALLIUM', 'GERMANIUM', 'INDIUM'],
        'semi-conducteur': ['GALLIUM', 'GERMANIUM', 'INDIUM'],
        'battery': ['COBALT', 'LITHIUM', 'GRAPHITE', 'MANGANESE'],
        'batterie': ['COBALT', 'LITHIUM', 'GRAPHITE', 'MANGANESE'],
        'electric vehicle': ['COBALT', 'LITHIUM', 'RARE_EARTHS'],
        'defense': ['TUNGSTEN', 'TITANIUM', 'RARE_EARTHS'],
        'military': ['TUNGSTEN', 'TITANIUM', 'RARE_EARTHS'],
        'nuclear': ['COBALT', 'TUNGSTEN', 'TITANIUM'],
        'wind': ['NEODYMIUM', 'DYSPROSIUM', 'TERBIUM'],
        'eolien': ['NEODYMIUM', 'DYSPROSIUM', 'TERBIUM'],
        'export control': ['GALLIUM', 'GERMANIUM'],
        'sanctions': ['PALLADIUM', 'PLATINUM', 'TITANIUM'],
        'mining': ['COBALT', 'LITHIUM', 'RARE_EARTHS'],
    }
    try:
        media_with_ents2 = [n for n in nodes if n['type'] == 'media']
        flux_nodes3 = [n for n in nodes if n['type'] == 'logistics']
        flux_by_material = {}
        for f in flux_nodes3:
            mat = f.get('label', '').split('(')[0].strip().upper()
            flux_by_material[mat] = f

        for media in media_with_ents2:
            ents = set(str(e).lower() for e in media.get('_entities', []))
            ctry = set(str(c).lower() for c in media.get('_countries', []))
            label_lower = media.get('label', '').lower()
            text_pool = ents | ctry | set(label_lower.split())
            matched_materials = set()

            # Match par pays producteur
            for country_kw, materials in _PRODUCER_COUNTRIES.items():
                if any(country_kw in t for t in text_pool):
                    matched_materials.update(materials)

            # Match par mot-clé sectoriel
            for kw, materials in _SECTOR_KEYWORDS.items():
                if kw in label_lower or any(kw in t for t in text_pool):
                    matched_materials.update(materials)

            # Match direct par nom de matériau
            for mat_name in flux_by_material:
                if mat_name.lower() in text_pool:
                    matched_materials.add(mat_name)

            for mat in matched_materials:
                flux = flux_by_material.get(mat)
                if not flux:
                    continue
                weight = (_val(media) + _val(flux)) / 2 * 0.65
                links.append({
                    'source': media['id'], 'target': flux['id'],
                    'weight': round(min(weight, 0.75), 2),
                    'type': 'media_logistics',
                    'label': f"Narratif: {media['label'][:25]} → {flux['label']}",
                })
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Media↔Logistics links: %s', e)

    # 7J. Liens Finance → top nœuds (Fear & Greed comme hub contextuel)
    try:
        fg_node = next((n for n in nodes if n['id'] == 'fin_fear_greed'), None)
        if fg_node:
            # Connecter F&G aux top 3 de chaque type (logistics + media)
            for ntype in ('logistics', 'media'):
                top_typed = sorted(
                    [n for n in nodes if n['type'] == ntype],
                    key=lambda n: n.get('value', 0), reverse=True
                )[:3]
                for other in top_typed:
                    weight = (_val(fg_node) + _val(other)) / 2 * 0.8
                    links.append({
                        'source': fg_node['id'], 'target': other['id'],
                        'weight': round(min(weight, 0.85), 2),
                        'type': 'sentiment_impact',
                        'label': f"Sentiment marché → {other['label']}",
                    })
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Finance→top links: %s', e)

    # 7K. Liens FEEDS : matériau logistics → nœud sectoriel
    try:
        sector_nodes = {n.get('_sector'): n for n in nodes
                        if n['type'] == 'demand' and n.get('_sector')}
        flux_by_mat = {}
        for n in nodes:
            if n['type'] == 'logistics':
                mat = n.get('label', '').split('(')[0].strip().upper()
                flux_by_mat[mat] = n

        from Flask.lib.omega_knowledge import SUPPLY_CHAINS as _SC
        for mat, chain in _SC.items():
            flux = flux_by_mat.get(mat)
            if not flux:
                continue
            for step in chain:
                sec = step.get('sector', '')
                sec_node = sector_nodes.get(sec)
                if not sec_node:
                    continue
                weight = _val(flux) * 0.6
                links.append({
                    'source': flux['id'], 'target': sec_node['id'],
                    'weight': round(min(weight, 0.75), 2),
                    'type': 'feeds',
                    'label': f"{flux['label']} → {step.get('stage', sec)[:30]}",
                })
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] FEEDS links: %s', e)

    # 7L. Liens PRODUCES / DEPENDS_ON : pays producteur ↔ matériau
    try:
        producer_nodes = {n.get('_country_code'): n for n in nodes
                          if n.get('_country_code')}
        for cc, pnode in producer_nodes.items():
            p_mats = pnode.get('_materials', set())
            for mat in p_mats:
                flux = flux_by_mat.get(mat)
                if not flux:
                    continue
                # PRODUCES: pays → matériau
                links.append({
                    'source': pnode['id'], 'target': flux['id'],
                    'weight': round(min(len(p_mats) / 8, 0.85), 2),
                    'type': 'produces',
                    'label': f"{pnode['label']} produit {mat}",
                })
                # DEPENDS_ON: matériau → pays (vulnérabilité)
                links.append({
                    'source': flux['id'], 'target': pnode['id'],
                    'weight': round(min(_val(flux) * 0.7, 0.80), 2),
                    'type': 'depends_on',
                    'label': f"{flux['label']} dépend de {pnode['label']}",
                })
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] PRODUCES/DEPENDS_ON links: %s', e)

    # 7M. Liens pays producteur → clusters media (si pays mentionné)
    try:
        for cc, pnode in producer_nodes.items():
            cname_low = pnode.get('label', '').lower()
            for n in nodes:
                if n['type'] != 'media':
                    continue
                ents = set(str(e).lower() for e in n.get('_entities', []))
                ctry = set(str(c).lower() for c in n.get('_countries', []))
                pool = ents | ctry
                if cname_low in pool or cc.lower() in pool:
                    weight = (_val(pnode) + _val(n)) / 2 * 0.5
                    links.append({
                        'source': n['id'], 'target': pnode['id'],
                        'weight': round(min(weight, 0.65), 2),
                        'type': 'media_event',
                        'label': f"Narratif: {n['label'][:20]} → {pnode['label']}",
                    })
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Producer→media links: %s', e)

    # 7N. Liens RESONATES_WITH (corrélations temporelles cross-domaine)
    # _resolved est partage avec 7P (precursor) — initialise hors du try pour garantir l'existence
    _resolved = {}
    try:
        resonance_data = redis_get('omega:resonance:correlations')
        if resonance_data and isinstance(resonance_data, list):
            # Resolveur commun (module) : partage avec 7P et avec les chaines decouvertes
            _resolve_series_node = _make_series_resolver(nodes, node_ids, _resolved)

            # Collecter les séries impliquées dans au moins une corrélation
            involved = set()
            for corr in resonance_data:
                involved.add(corr.get('series_a', ''))
                involved.add(corr.get('series_b', ''))

            # Résoudre les nœuds pour chaque série impliquée
            for s in involved:
                if s:
                    _resolve_series_node(s)

            # Créer les liens
            for corr in resonance_data:
                series_a = corr.get('series_a', '')
                series_b = corr.get('series_b', '')
                rho = corr.get('rho', 0)
                src_id = _resolved.get(series_a)
                tgt_id = _resolved.get(series_b)
                if src_id and tgt_id and src_id != tgt_id:
                    links.append({
                        'source': src_id,
                        'target': tgt_id,
                        'weight': round(abs(rho), 2),
                        'type': 'resonates_with',
                        'label': corr.get('label', f"ρ={rho:.2f}"),
                        'rho': rho,
                        'direction': corr.get('direction', ''),
                    })
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] RESONATES_WITH links: %s', e)

    # 7O. Liens CAUSAL_REPORT — chaînes causales extraites des rapports IA (Phase 4)
    try:
        report_causal = redis_get('omega:report_causal_chains')
        if report_causal and isinstance(report_causal, dict):
            causal_list = report_causal.get('causal_chains', [])
            report_type = report_causal.get('report_type', '')
            _causal_added = 0

            # Rattachement par au moins deux mots significatifs (voir _NodeMatcher)
            report_matcher = _NodeMatcher(nodes)

            for chain in causal_list[:12]:  # max 12 chaînes
                conf_score = chain.get('confidence_score', 0.3)
                best_cause = report_matcher.best(chain.get('cause', ''))
                best_effect = report_matcher.best(chain.get('effect', ''))
                if not best_cause or not best_effect:
                    continue

                if best_cause == best_effect:
                    continue  # Pas de lien réflexif

                links.append({
                    'source': best_cause,
                    'target': best_effect,
                    'weight': round(conf_score, 2),
                    'type': 'causal_report',
                    'label': f"{chain.get('cause', '')} → {chain.get('effect', '')}",
                })
                _causal_added += 1

            if _causal_added:
                logger.info('[OMEGA:GRAPH] %d liens causal_report depuis rapports IA', _causal_added)
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] CAUSAL_REPORT links: %s', e)

    # 7P. Liens PRECURSOR — correlations lag (Phase III) comme signal anticipation
    # Reutilise _resolved de la section 7N (noeud ancre deja cree par _resolve_series_node)
    try:
        logger.info('[OMEGA:GRAPH] 7P _resolved=%d entries', len(_resolved))
        corr_raw = redis_get('omega:resonance:correlations')
        if corr_raw:
            pairs = corr_raw if isinstance(corr_raw, list) else corr_raw.get('pairs', corr_raw.get('correlations', []))
            _precursor_added = 0
            for entry in pairs:
                if not isinstance(entry, dict):
                    continue
                sa = entry.get('series_a', '')
                sb = entry.get('series_b', '')
                if not sa or not sb:
                    continue
                lag = int(entry.get('lag_days', entry.get('lag', 0)))
                rho = float(entry.get('rho', 0))
                if abs(lag) < 1 or abs(rho) < 0.4:
                    continue  # seuls les lags significatifs

                # Reutiliser le resolver de 7N (noeuds deja resolus/crees)
                src_id = _resolved.get(sa)
                tgt_id = _resolved.get(sb)
                if src_id and tgt_id and src_id != tgt_id:
                    if lag > 0:
                        links.append({
                            'source': src_id,
                            'target': tgt_id,
                            'weight': round(abs(rho), 2),
                            'type': 'precursor',
                            'label': f'{sa} precede {sb} de {lag}j (rho={rho:.2f})',
                            'lag_days': lag,
                            'rho': rho,
                        })
                    else:
                        links.append({
                            'source': tgt_id,
                            'target': src_id,
                            'weight': round(abs(rho), 2),
                            'type': 'precursor',
                            'label': f'{sb} precede {sa} de {abs(lag)}j (rho={rho:.2f})',
                            'lag_days': abs(lag),
                            'rho': rho,
                        })
                    _precursor_added += 1
            if _precursor_added:
                logger.info('[OMEGA:GRAPH] %d liens precursor (correlations lag)', _precursor_added)
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] PRECURSOR links: %s', e)

    # 7P2. Chaines decouvertes (correlations OMEGA promues) → noeuds de leurs series.
    # Rattachement par identifiant de serie, avec le signe (rho) et le delai mesures :
    # precedence = cause → chaine → effet ; co-mouvement = chaine ↔ series.
    try:
        _resolve_pending = _make_series_resolver(nodes, node_ids, _resolved)
        for p in _pending_series_links:
            src = _resolve_pending(p['cause'])
            tgt = _resolve_pending(p['effect'])
            rho = p.get('rho')
            signed = {'rho': rho, 'lag_days': p['lag_days'],
                      'direction': ('positive' if rho and rho > 0 else 'negative' if rho else '')}
            weight = round(p['confidence'], 2)
            if p['relation'] == 'precedes':
                if src:
                    links.append({'source': src, 'target': p['node_id'], 'weight': weight,
                                  'type': 'causal_trigger',
                                  'label': f"{p['cause']} precede de {p['lag_days']}j", **signed})
                if tgt and tgt != src:
                    links.append({'source': p['node_id'], 'target': tgt, 'weight': weight,
                                  'type': 'causal_effect', 'label': f"→ {p['effect']}", **signed})
            else:
                for series_node, series in ((src, p['cause']), (tgt, p['effect'])):
                    if series_node:
                        links.append({'source': p['node_id'], 'target': series_node, 'weight': weight,
                                      'type': 'resonates_with',
                                      'label': f"co-mouvement {series}", **signed})
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Chaines decouvertes → series: %s', e)

    # 7P3. Chaines redigees et effets des analogies → noeuds du graphe, par le texte.
    # Les noeuds des series de resonance existent desormais (7N, 7P2).
    try:
        matcher = _NodeMatcher(nodes)
        node_by_id = {n['id']: n for n in nodes}
        names_for_chains = _country_names()

        def _signed(link, text, target_id, default=0):
            # Sens lu dans le texte de la chaine pour le noeud vise (§5.7) ;
            # pour un declencheur sans mot de sens, la cause qui « se produit »
            # (default=+1). Un effet sans sens lisible reste non signe.
            sign = _text_direction(text, node_by_id.get(target_id, {}), matcher.tokens(target_id)) or default
            if sign:
                link['direction'] = _direction_label(sign)
                link['direction_source'] = 'text'
            return link

        for p in _pending_text_chains:
            node_id, confidence, effect_text = p['node_id'], p['confidence'], p['effect']
            effects = matcher.ranked(effect_text, keywords=p['keywords'])
            effect_words = {nid: shared for nid, _s, _k, shared in effects}
            # Un noeud que seuls les mots-cles rattachent a la cause, mais qui partage
            # des mots avec l'effet, appartient a l'effet (Ormuz : le Brent est la
            # « prime de risque petrole », pas la tension militaire)
            cause_node = next((nid for nid, _s, _k, shared in matcher.ranked(p['cause'], keywords=p['keywords'])
                               if (shared or not effect_words.get(nid))
                               and event_can_trigger(node_by_id.get(nid), p['cause'], names_for_chains)), None)
            effects = [e for e in effects if e[0] != cause_node]
            if cause_node:
                links.append(_signed({
                    'source': cause_node,
                    'target': node_id,
                    'weight': round(confidence, 2),
                    'type': 'causal_trigger',
                    'label': f"declenche: {p['label']}",
                }, p['cause'], cause_node, default=1))
            if effects:
                links.append(_signed({
                    'source': node_id,
                    'target': effects[0][0],
                    'weight': round(confidence, 2),
                    'type': 'causal_effect',
                    'label': f'→ {effect_text[:30]}',
                }, effect_text, effects[0][0]))
            # Effets de second ordre : les autres noeuds que le vocabulaire declare de
            # la chaine atteint (choc energetique → stockage d'energie, renouvelables).
            # Ce sont les points ou elle peut croiser d'autres chaines ; les correlations
            # OMEGA confirmeront ou non ces propagations.
            second = [nid for nid, _score, n_kw, _shared in effects[1:] if n_kw][:SECOND_ORDER_PER_CHAIN]
            for nid in second:
                links.append({
                    'source': node_id,
                    'target': nid,
                    'weight': round(confidence * 0.5, 2),
                    'type': 'causal_indirect',
                    'label': f'second ordre : {effect_text[:30]}',
                })
        for node_id, effect_text, confidence in _pending_analogy_effects:
            best = matcher.best(effect_text)
            if best:
                links.append(_signed({
                    'source': node_id,
                    'target': best,
                    'weight': round(confidence, 2),
                    'type': 'causal_effect',
                    'label': f'→ {effect_text[:30]}',
                }, effect_text, best))
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Chaines redigees → noeuds: %s', e)

    # 7I2. Liens Carry Trade → Finance/Market
    try:
        carry_cpi = next((n for n in nodes if n['id'] == 'fin_carry_pressure'), None)
        if carry_cpi:
            carry_sig_nodes = [n for n in nodes if n['id'].startswith('carry_')]
            # Signaux carry → noeud CPI
            for csn in carry_sig_nodes:
                links.append({
                    'source': csn['id'], 'target': carry_cpi['id'],
                    'weight': round(_val(csn), 2),
                    'type': 'carry_pressure',
                    'label': f"{csn['label']} → Carry Pressure",
                })
            # CPI → VIX (si present)
            # Poids plancher 0.55 pour survivre au tri MAX_LINKS
            cpi_val = _val(carry_cpi)
            vix_node = next((n for n in nodes if 'vix' in n['id'].lower()), None)
            if vix_node:
                links.append({
                    'source': carry_cpi['id'], 'target': vix_node['id'],
                    'weight': round(cpi_val * 0.8, 2),
                    'type': 'carry_pressure',
                    'label': 'Carry Pressure → Volatilité',
                })
            # CPI → Fear & Greed (si present)
            fg_node = next((n for n in nodes if n['id'] == 'fin_fear_greed'), None)
            if fg_node:
                links.append({
                    'source': carry_cpi['id'], 'target': fg_node['id'],
                    'weight': round(cpi_val * 0.7, 2),
                    'type': 'carry_pressure',
                    'label': 'Carry Pressure → Sentiment marché',
                })
            # CPI → indices (S&P, Nikkei si presents)
            for n in nodes:
                label_low = n.get('label', '').lower()
                if n['type'] == 'market' and any(k in label_low for k in ('s&p', 'nikkei', 'yen', 'jpy')):
                    links.append({
                        'source': carry_cpi['id'], 'target': n['id'],
                        'weight': round(cpi_val * 0.6, 2),
                        'type': 'carry_pressure',
                        'label': f"Carry Pressure → {n['label']}",
                    })
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Carry Trade links: %s', e)

    # 7P. Liens Cascade Index → Finance/Market
    try:
        cascade_node = next((n for n in nodes if n['id'] == 'fin_cascade_index'), None)
        if cascade_node:
            casc_val = _val(cascade_node)
            cascade_sig_nodes = [n for n in nodes if n['id'].startswith('cascade_')]
            # Signaux cascade → noeud CCI
            for csn in cascade_sig_nodes:
                links.append({
                    'source': csn['id'], 'target': cascade_node['id'],
                    'weight': round(_val(csn), 2),
                    'type': 'cascade_pressure',
                    'label': f"{csn['label']} → Cascade Index",
                })
            # CCI → CPI (carry pressure contribue au CCI)
            carry_node = next((n for n in nodes if n['id'] == 'fin_carry_pressure'), None)
            if carry_node:
                links.append({
                    'source': cascade_node['id'], 'target': carry_node['id'],
                    'weight': round(casc_val * 0.8, 2),
                    'type': 'cascade_pressure',
                    'label': 'Cascade Index ↔ Carry Pressure',
                })
            # CCI → Fear & Greed
            fg_node2 = next((n for n in nodes if n['id'] == 'fin_fear_greed'), None)
            if fg_node2:
                links.append({
                    'source': cascade_node['id'], 'target': fg_node2['id'],
                    'weight': round(casc_val * 0.7, 2),
                    'type': 'cascade_pressure',
                    'label': 'Cascade Index → Sentiment marché',
                })
            # CCI → Facteur Z (dissonance = composante du CCI)
            fz_node2 = next((n for n in nodes if n['id'] == 'demand_facteur_z'), None)
            if fz_node2:
                links.append({
                    'source': cascade_node['id'], 'target': fz_node2['id'],
                    'weight': round(casc_val * 0.6, 2),
                    'type': 'cascade_pressure',
                    'label': 'Cascade Index → Dissonance narrative',
                })
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Cascade Index links: %s', e)

    # 7Q. Liens Correlation Regime → Finance/Market
    try:
        corr_node = next((n for n in nodes if n['id'] == 'fin_correlation_regime'), None)
        if corr_node:
            corr_val = _val(corr_node)
            corr_sig_nodes = [n for n in nodes if n['id'].startswith('corr_')]
            # Signaux corrélation → noeud régime
            for csn in corr_sig_nodes:
                links.append({
                    'source': csn['id'], 'target': corr_node['id'],
                    'weight': round(_val(csn), 2),
                    'type': 'correlation_regime',
                    'label': f"{csn['label']} → Régime corrélations",
                })
            # Corrélations → Cascade Index (corrélations cross-market = composante CCI)
            cascade_node2 = next((n for n in nodes if n['id'] == 'fin_cascade_index'), None)
            if cascade_node2:
                links.append({
                    'source': corr_node['id'], 'target': cascade_node2['id'],
                    'weight': round(corr_val * 0.8, 2),
                    'type': 'correlation_regime',
                    'label': 'Corrélations → Cascade Index',
                })
            # Corrélations → Fear & Greed
            fg_node3 = next((n for n in nodes if n['id'] == 'fin_fear_greed'), None)
            if fg_node3:
                links.append({
                    'source': corr_node['id'], 'target': fg_node3['id'],
                    'weight': round(corr_val * 0.7, 2),
                    'type': 'correlation_regime',
                    'label': 'Régime corrélations → Sentiment marché',
                })
            # Corrélations → Carry Pressure (corrélations détectent carry unwind)
            carry_node2 = next((n for n in nodes if n['id'] == 'fin_carry_pressure'), None)
            if carry_node2:
                links.append({
                    'source': corr_node['id'], 'target': carry_node2['id'],
                    'weight': round(corr_val * 0.6, 2),
                    'type': 'correlation_regime',
                    'label': 'Corrélations → Carry Pressure',
                })
            # Corrélations → VIX (régime RISK-OFF corrèle avec VIX élevé)
            vix_node2 = next((n for n in nodes if 'vix' in n['id'].lower()), None)
            if vix_node2:
                links.append({
                    'source': corr_node['id'], 'target': vix_node2['id'],
                    'weight': round(corr_val * 0.6, 2),
                    'type': 'correlation_regime',
                    'label': 'Régime corrélations → Volatilité',
                })
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Correlation Regime links: %s', e)

    # 7R. Liens Market Regime → composantes Quant Lab
    try:
        regime_node = next((n for n in nodes if n['id'] == 'fin_market_regime'), None)
        if regime_node:
            rval = _val(regime_node)
            # Regime → Correlation Regime
            cr = next((n for n in nodes if n['id'] == 'fin_correlation_regime'), None)
            if cr:
                links.append({'source': cr['id'], 'target': regime_node['id'],
                              'weight': round(rval * 0.7, 2),
                              'type': 'market_regime', 'label': 'Corrélations → Régime marché'})
            # Regime → Cascade
            cc = next((n for n in nodes if n['id'] == 'fin_cascade_index'), None)
            if cc:
                links.append({'source': cc['id'], 'target': regime_node['id'],
                              'weight': round(rval * 0.8, 2),
                              'type': 'market_regime', 'label': 'Cascade → Régime marché'})
            # Regime → Carry
            cp = next((n for n in nodes if n['id'] == 'fin_carry_pressure'), None)
            if cp:
                links.append({'source': cp['id'], 'target': regime_node['id'],
                              'weight': round(rval * 0.6, 2),
                              'type': 'market_regime', 'label': 'Carry → Régime marché'})
            # Regime → Fear & Greed
            fg = next((n for n in nodes if n['id'] == 'fin_fear_greed'), None)
            if fg:
                links.append({'source': fg['id'], 'target': regime_node['id'],
                              'weight': round(rval * 0.6, 2),
                              'type': 'market_regime', 'label': 'Sentiment → Régime marché'})
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Market Regime links: %s', e)

    # 7T. Corridors (O2) et liens du Logistics Stress Index. Les chemins qui portent un sens passent par les corridors :
    # événement dans une zone qui borde un détroit → corridor → matériau importé par la région de destination
    # (corridor_wiring). Le LSI agrégé n'est plus relié ni aux événements ni aux flux : avant (jusqu'à O2), tout conflit
    # rejoignait le LSI où qu'il se produise, et le LSI rejoignait tous les flux (Gaza → LSI → tous les matériaux), avec
    # des poids planchers de 0,45 à 0,60.
    try:
        from Flask.lib.omega_knowledge import PRODUCERS
        from Flask.modules.economic.logistics_stress_index import TRADE_CORRIDORS
        c_nodes, c_links = corridor_wiring(nodes, TRADE_CORRIDORS, PRODUCERS, lsi_corridor_nodes)
        d_nodes, d_links = conflict_demand_wiring(nodes)
        c_nodes, c_links = c_nodes + d_nodes, c_links + d_links
        from Flask.modules.economic.logistics_stress_index import CHOKEPOINTS
        o_nodes, o_links = oil_chokepoint_wiring(nodes, CHOKEPOINTS)
        c_nodes, c_links = c_nodes + o_nodes, c_links + o_links
        x_nodes, x_links, export_rendezvous = export_control_wiring(nodes + c_nodes, PRODUCERS)
        c_nodes, c_links = c_nodes + x_nodes, c_links + x_links
        try:
            from Flask.utils.redis_cache import redis_get as _rget_in
            i_nodes, i_links, inputs_meta = inputs_wiring(_rget_in('economic:agri_inputs:signals'),
                                                          _rget_in('economic:agri_inputs:bloc_flows'),
                                                          eu=_rget_in('economic:eu_measures:active'))
            c_nodes, c_links = c_nodes + i_nodes, c_links + i_links
        except Exception as e:
            inputs_meta = {'status': 'erreur', 'error': str(e)[:120]}
            logger.warning('[OMEGA:GRAPH] Canal d\'intrants : %s', e)
        # Rendez-vous des contrôles à l'exportation : lus par les dossiers des actifs comme ceux des actes de l'UE
        inputs_meta.setdefault('rendezvous', []).extend(export_rendezvous)
        for cn in c_nodes:
            if cn['id'] not in node_ids:
                nodes.append(cn)
                node_ids.add(cn['id'])
        links.extend(c_links)
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Corridors: %s', e)
    try:
        if lsi_node and lsi_node['id'] in node_ids:
            lsi_val = lsi_node.get('value')

            # Corridors et détroit → agrégateur LSI (association : le LSI résume leur stress mesuré)
            for n in nodes:
                if (n['id'].startswith(('corridor_', 'lsi_chokepoint_')) and n['id'] in node_ids
                        and isinstance(n.get('value'), (int, float))):
                    links.append({
                        'source': n['id'], 'target': lsi_node['id'],
                        'weight': round(n['value'], 2),
                        'type': 'logistics_stress',
                        'label': f"{n['label']} → LSI",
                    })

            # LSI → indices du Quant-Lab (associations, poids proportionnel au stress, sans plancher)
            if isinstance(lsi_val, (int, float)):
                for target_id, k, label in (('fin_fear_greed', 0.7, 'Stress logistique → Sentiment'),
                                            ('fin_carry_pressure', 0.6, 'Stress logistique → Carry Pressure'),
                                            ('fin_cascade_index', 0.8, 'Stress logistique → Cascade'),
                                            ('fin_market_regime', 0.6, 'Stress logistique → Régime marché')):
                    if target_id in node_ids:
                        links.append({'source': lsi_node['id'], 'target': target_id,
                                      'weight': round(lsi_val * k, 2), 'type': 'logistics_stress', 'label': label})
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] LSI links: %s', e)

    # 7U. Liens Bond Signals → composantes Quant Lab (fondation obligataire)
    try:
        bond_node = next((n for n in nodes if n['id'] == 'fin_bond_signals'), None)
        if bond_node:
            bval = _val(bond_node)

            # Bonds → Carry Trade (yield differentials drive carry)
            cp = next((n for n in nodes if n['id'] == 'fin_carry_pressure'), None)
            if cp:
                links.append({
                    'source': bond_node['id'], 'target': cp['id'],
                    'weight': round(bval * 0.9, 2),
                    'type': 'bond_signal',
                    'label': 'Rendements obligataires → Carry Trade',
                })

            # Bonds → Cascade Index (spreads = composante cascade)
            cc = next((n for n in nodes if n['id'] == 'fin_cascade_index'), None)
            if cc:
                links.append({
                    'source': bond_node['id'], 'target': cc['id'],
                    'weight': round(bval * 0.8, 2),
                    'type': 'bond_signal',
                    'label': 'Signaux bonds → Cascade Index',
                })

            # Bonds → Market Regime (yield curve = signal macro)
            mr = next((n for n in nodes if n['id'] == 'fin_market_regime'), None)
            if mr:
                links.append({
                    'source': bond_node['id'], 'target': mr['id'],
                    'weight': round(bval * 0.7, 2),
                    'type': 'bond_signal',
                    'label': 'Courbe taux → Régime marché',
                })

            # Bonds → Fear & Greed (flight to safety = bond demand)
            fg = next((n for n in nodes if n['id'] == 'fin_fear_greed'), None)
            if fg:
                links.append({
                    'source': bond_node['id'], 'target': fg['id'],
                    'weight': round(bval * 0.6, 2),
                    'type': 'bond_signal',
                    'label': 'Bonds → Sentiment marché',
                })

            # Bonds → VIX (yield volatility)
            vix_node = next((n for n in nodes if 'vix' in n['id'].lower()), None)
            if vix_node:
                links.append({
                    'source': bond_node['id'], 'target': vix_node['id'],
                    'weight': round(bval * 0.7, 2),
                    'type': 'bond_signal',
                    'label': 'Signaux bonds → Volatilité',
                })

            # Bonds → Correlation Regime (bond/equity correlation shifts)
            cr = next((n for n in nodes if n['id'] == 'fin_correlation_regime'), None)
            if cr:
                links.append({
                    'source': bond_node['id'], 'target': cr['id'],
                    'weight': round(bval * 0.6, 2),
                    'type': 'bond_signal',
                    'label': 'Bonds → Régime corrélations',
                })
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Bond Signal links: %s', e)

    # ── 7V. Breadth + Refuge Flow links ─────────────────────────────────
    try:
        breadth_node = next((n for n in nodes if n['id'] == 'fin_breadth'), None)
        if breadth_node:
            # Breadth → Cascade Index (fragilité marché alimente cascade)
            if 'fin_cascade_index' in node_ids:
                links.append({
                    'source': 'fin_breadth', 'target': 'fin_cascade_index',
                    'weight': 0.55, 'type': 'breadth_signal',
                    'label': 'Breadth → Cascade',
                })
            # Breadth → Fear & Greed
            if 'fin_fear_greed' in node_ids:
                links.append({
                    'source': 'fin_breadth', 'target': 'fin_fear_greed',
                    'weight': 0.50, 'type': 'breadth_signal',
                    'label': 'Breadth → F&G',
                })
            # Breadth → Correlations
            if 'fin_correlation_regime' in node_ids:
                links.append({
                    'source': 'fin_breadth', 'target': 'fin_correlation_regime',
                    'weight': 0.45, 'type': 'breadth_signal',
                    'label': 'Breadth → Corrélations',
                })

        refuge_node = next((n for n in nodes if n['id'] == 'fin_refuge_flow'), None)
        if refuge_node:
            # Refuge → Fear & Greed (flight to safety = fear)
            if 'fin_fear_greed' in node_ids:
                links.append({
                    'source': 'fin_refuge_flow', 'target': 'fin_fear_greed',
                    'weight': 0.65, 'type': 'refuge_signal',
                    'label': 'Refuge → F&G',
                })
            # Refuge → Carry Trade (flight impacte carry)
            if 'fin_carry_pressure' in node_ids:
                links.append({
                    'source': 'fin_refuge_flow', 'target': 'fin_carry_pressure',
                    'weight': 0.55, 'type': 'refuge_signal',
                    'label': 'Refuge → Carry',
                })
            # Refuge → Cascade
            if 'fin_cascade_index' in node_ids:
                links.append({
                    'source': 'fin_refuge_flow', 'target': 'fin_cascade_index',
                    'weight': 0.50, 'type': 'refuge_signal',
                    'label': 'Refuge → Cascade',
                })
            # Bonds → Refuge (bonds feed refuge analysis)
            if 'fin_bond_signals' in node_ids:
                links.append({
                    'source': 'fin_bond_signals', 'target': 'fin_refuge_flow',
                    'weight': 0.45, 'type': 'bond_signal',
                    'label': 'Bonds → Refuge',
                })
        # Concentration → Breadth (concentration alimente breadth stress)
        conc_node = next((n for n in nodes if n['id'] == 'fin_concentration'), None)
        if conc_node:
            if 'fin_breadth' in node_ids:
                links.append({
                    'source': 'fin_concentration', 'target': 'fin_breadth',
                    'weight': 0.60, 'type': 'concentration_signal',
                    'label': 'Concentration → Breadth',
                })
            if 'fin_cascade_index' in node_ids:
                links.append({
                    'source': 'fin_concentration', 'target': 'fin_cascade_index',
                    'weight': 0.50, 'type': 'concentration_signal',
                    'label': 'Concentration → Cascade',
                })
            if 'fin_fear_greed' in node_ids:
                links.append({
                    'source': 'fin_concentration', 'target': 'fin_fear_greed',
                    'weight': 0.45, 'type': 'concentration_signal',
                    'label': 'Concentration → F&G',
                })
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Breadth/Refuge/Concentration links: %s', e)

    # ── 7W. Energy Stress links ──────────────────────────────────────────
    try:
        energy_nodes = [n for n in nodes if n['id'].startswith('energy_stress_')]
        for en in energy_nodes:
            eid = en['id']
            # Energy stress → Fear & Greed
            if 'fin_fear_greed' in node_ids:
                links.append({
                    'source': eid, 'target': 'fin_fear_greed',
                    'weight': round(min(_val(en) * 0.8, 1.0), 2),
                    'type': 'energy_dependency',
                    'label': f'{en.get("location", "?")} energy → F&G',
                })
            # Energy stress → Cascade Index
            if 'fin_cascade_index' in node_ids:
                links.append({
                    'source': eid, 'target': 'fin_cascade_index',
                    'weight': round(min(_val(en) * 0.7, 1.0), 2),
                    'type': 'energy_dependency',
                    'label': f'{en.get("location", "?")} energy → Cascade',
                })
            # Energy stress → LSI (energy feeds logistics stress)
            lsi_node = next((n for n in nodes if n['id'].startswith('lsi_')), None)
            if lsi_node:
                links.append({
                    'source': eid, 'target': lsi_node['id'],
                    'weight': round(min(_val(en) * 0.65, 1.0), 2),
                    'type': 'energy_dependency',
                    'label': f'{en.get("location", "?")} energy → LSI',
                })
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Energy links: %s', e)

    # ── Hierarchie visuelle (taille + priorite d'affichage) ──────────────
    # Calcule apres tous les noeuds crees (y compris ancres resonance)
    _compute_node_visuals(nodes)

    # ── Dédupliquer + limiter les liens ──────────────────────────────────
    seen_pairs: Set[Tuple[str, str]] = set()
    unique_links = []
    # Liens directionnels : produces/depends_on sont des paires inverses valides
    _DIRECTIONAL_TYPES = {'corridor_disruption', 'corridor_supply', 'regional_supply', 'regional_price', 'export_control', 'conflict_demand', 'produces', 'depends_on', 'feeds', 'causal', 'event_market', 'causal_report', 'carry_pressure', 'cascade_pressure', 'correlation_regime', 'market_regime', 'logistics_stress', 'bond_signal', 'breadth_signal', 'refuge_signal', 'concentration_signal', 'energy_dependency', 'precursor', 'causal_trigger', 'causal_effect', 'causal_indirect', 'causal_historical'}
    import math
    links_without_value = 0     # O2 : poids qui dépend d'une valeur absente (NaN, voir _val) : lien non créé
    for lnk in links:
        if 'source' not in lnk or 'target' not in lnk:
            continue
        w = lnk.get('weight')
        if not isinstance(w, (int, float)) or math.isnan(w):
            links_without_value += 1
            continue
        s, t = lnk['source'], lnk['target']
        if s not in node_ids or t not in node_ids:
            continue
        ltype = lnk.get('type', '')
        if ltype in _DIRECTIONAL_TYPES:
            pair = (s, t, ltype)  # directionnel : A→B ≠ B→A
        else:
            pair = (min(s, t), max(s, t))  # non-directionnel
        if pair in seen_pairs:
            continue
        seen_pairs.add(pair)
        unique_links.append(lnk)
    # Garantir la diversité : max 25 liens du même type, puis remplir par poids
    from collections import defaultdict
    by_type = defaultdict(list)
    for lnk in unique_links:
        by_type[lnk.get('type', 'unknown')].append(lnk)
    for t in by_type:
        by_type[t].sort(key=lambda l: l.get('weight', 0), reverse=True)

    MAX_PER_TYPE = 25
    MIN_PER_TYPE = 3  # garantir au moins 3 liens par type (diversite)
    diverse_links = []
    remaining = []
    for t, lnks in by_type.items():
        diverse_links.extend(lnks[:MAX_PER_TYPE])
        remaining.extend(lnks[MAX_PER_TYPE:])
    # Phase 1 : garantir MIN_PER_TYPE liens par type
    guaranteed = []
    overflow = []
    for t, lnks in by_type.items():
        top = lnks[:min(MIN_PER_TYPE, MAX_PER_TYPE)]
        guaranteed.extend(top)
        overflow.extend(lnks[len(top):MAX_PER_TYPE])
    # Phase 2 : remplir avec les meilleurs liens restants
    overflow.sort(key=lambda l: l.get('weight', 0), reverse=True)
    remaining.sort(key=lambda l: l.get('weight', 0), reverse=True)
    if MAX_LINKS is None:
        links = unique_links          # plafond de developpement leve : aucun lien ecarte
    else:
        links = guaranteed + overflow[:MAX_LINKS - len(guaranteed)]
        if len(links) < MAX_LINKS:
            links.extend(remaining[:MAX_LINKS - len(links)])

    # ── Détection de cycles (feedback loops) ────────────────────────────
    cycles = []
    try:
        cycles = _detect_cycles(nodes, links, _DIRECTIONAL_TYPES)
        if cycles:
            # Marquer les liens participant à un cycle
            cycle_edge_set = set()
            for cyc in cycles:
                ids = cyc['node_ids']
                for i in range(len(ids)):
                    cycle_edge_set.add((ids[i], ids[(i + 1) % len(ids)]))
            for lnk in links:
                if 'source' not in lnk or 'target' not in lnk:
                    continue
                if (lnk['source'], lnk['target']) in cycle_edge_set:
                    lnk['in_cycle'] = True
            logger.info('[OMEGA:GRAPH] %d cycle(s) détecté(s)', len(cycles))
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Cycle detection: %s', e)

    # ── Propagation temporelle : enrichir les liens cross-domaine ───────
    # Chaque lien reçoit les paramètres de la PROPAGATION_MATRIX si applicable
    try:
        from Flask.lib.omega_knowledge import PROPAGATION_MATRIX, LINK_VISUALS
        import math

        _TYPE_TO_DOMAIN_P = {
            'event': 'conflict', 'logistics': 'strategic', 'market': 'financial',
            'finance': 'financial', 'media': 'media', 'demand': 'demand',
        }
        # Index nœuds par id pour lookup rapide
        nodes_by_id = {n['id']: n for n in nodes}

        for lnk in links:
            src = nodes_by_id.get(lnk['source'])
            tgt = nodes_by_id.get(lnk['target'])
            if not src or not tgt:
                continue

            d1 = _TYPE_TO_DOMAIN_P.get(src.get('type'), src.get('domain', ''))
            d2 = _TYPE_TO_DOMAIN_P.get(tgt.get('type'), tgt.get('domain', ''))

            # Chercher dans la matrice de propagation
            props = PROPAGATION_MATRIX.get((d1, d2))
            if props and (d1, d2) == ('conflict', 'financial') and src.get('type') == 'event':
                props, status = conflict_market_propagation(src, tgt, props)
                lnk['propagation_status'] = status
                if status == 'non_soutenu':
                    lnk['propagation_weight'] = None      # absent : le score de résonance ignore ce lien
            if props:
                lnk['latency_h'] = props['latency_h']
                lnk['half_life_d'] = props['half_life_d']
                lnk['propagation_weight'] = props['weight']

            # Ajouter les specs visuelles du type de lien
            vis = LINK_VISUALS.get(lnk.get('type', ''))
            if vis:
                lnk['visual'] = {k: v for k, v in vis.items() if k != 'note'}

    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Propagation enrichment: %s', e)

    # ── Nettoyer les champs internes ─────────────────────────────────────
    for n in nodes:
        n.pop('_etype', None)
        n.pop('_entities', None)
        n.pop('_countries', None)
        n.pop('_sector', None)
        n.pop('_materials', None)
        n.pop('_match_terms', None)
        n.pop('_country_code', None)
        n.pop('_corridor_routes', None)
        n.pop('_carry_signal', None)
        n.pop('_cascade_signal', None)
        n.pop('_corr_signal', None)

    # ── Meta ─────────────────────────────────────────────────────────────
    # Récupérer le brief DS_Agent
    ds_brief = ''
    ds_timestamp = ''
    try:
        ds_report = redis_get('omega:ds_agent_report')
        if ds_report and isinstance(ds_report, dict):
            ds_brief = ds_report.get('report', '')
            ds_timestamp = ds_report.get('timestamp', ds_report.get('received_at', ''))
        elif ds_report and isinstance(ds_report, str):
            ds_brief = ds_report
    except Exception:
        pass

    # Pare-feu des vitalités (O1) : nœuds bâtis sur une clé périmée
    stale_nodes = []
    try:
        from Flask.lib import data_catalog
        keys = {k: k for k in {key for _, key in _NODE_SOURCES}}
        rc = redis_conn()
        if rc is not None:
            stale_nodes = mark_stale_nodes(nodes, data_catalog.read_many(rc, keys))
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] fraîcheur des sources : %s', e)

    # Niveau OMEGA final du dernier balayage achevé ; None s'il manque (O0, audit du 22/10/2026 : le graphe est
    # reconstruit pendant le balayage, quand omega:latest porte encore le niveau provisoire — avant, « STABLE »
    # écrit d'office, et « STABLE » par défaut)
    from Flask.lib.omega_engine import final_risk_level
    risk_level = final_risk_level()

    # Inclure les specs visuelles pour le JS
    try:
        from Flask.lib.omega_knowledge import LINK_VISUALS
        link_visuals = {k: {kk: vv for kk, vv in v.items() if kk != 'note'}
                        for k, v in LINK_VISUALS.items()}
    except Exception:
        link_visuals = {}

    _linked_ids = {l.get('source') for l in links} | {l.get('target') for l in links}
    graph = {
        'nodes': nodes,
        'links': links,
        'meta': {
            'generated_at': now,
            'risk_level': risk_level,
            'stale_nodes': stale_nodes,
            'hotspots': hotspots_meta,
            'flux_risk': flux_meta,
            'inputs': inputs_meta,
            'links_without_value': links_without_value,
            'node_count': len(nodes),
            'link_count': len(links),
            'resonance_count': len([l for l in links if l.get('type') == 'resonates_with']),
            'causal_report_count': len([l for l in links if l.get('type') == 'causal_report']),
            'causal_chain_count': len([n for n in nodes if n.get('type') == 'causal']),
            'precursor_count': len([l for l in links if l.get('type') == 'precursor']),
            'causal_trigger_count': len([l for l in links if l.get('type') == 'causal_trigger']),
            'causal_effect_count': len([l for l in links if l.get('type') == 'causal_effect']),
            'analogy_count': len([n for n in nodes if n.get('source_type') == 'analogy']),
            'causal_historical_count': len([l for l in links if l.get('type') == 'causal_historical']),
            'causal_indirect_count': len([l for l in links if l.get('type') == 'causal_indirect']),
            'isolated_causal_count': len([n for n in nodes if n.get('type') == 'causal'
                                          and n['id'] not in _linked_ids]),
            'cycles': cycles,
            'cycle_count': len(cycles),
            'ds_agent_brief': ds_brief,
            'ds_agent_timestamp': ds_timestamp,
        },
        'node_types': NODE_TYPES,
        'link_visuals': link_visuals,
    }

    logger.info(
        '[OMEGA:GRAPH] Graphe construit: %d nœuds, %d liens, risk=%s',
        len(nodes), len(links), risk_level,
    )

    # ── Non-résonances : propagations attendues mais non observées ───────
    # Stockées en Redis Tier-2 (TTL 7 jours) pour calibration future
    try:
        from Flask.lib.omega_knowledge import PROPAGATION_MATRIX

        # Domaines présents dans le graphe (via les nœuds)
        _TYPE_TO_DOMAIN = {
            'event': 'conflict', 'logistics': 'strategic', 'market': 'financial',
            'finance': 'financial', 'media': 'media', 'demand': 'demand',
        }
        present_domains = set()
        for n in nodes:
            d = _TYPE_TO_DOMAIN.get(n.get('type'), n.get('domain', ''))
            if d:
                present_domains.add(d)

        # Domaines connectés par au moins un lien
        connected_pairs = set()
        for lnk in links:
            src_node = next((n for n in nodes if n['id'] == lnk['source']), None)
            tgt_node = next((n for n in nodes if n['id'] == lnk['target']), None)
            if src_node and tgt_node:
                d1 = _TYPE_TO_DOMAIN.get(src_node.get('type'), src_node.get('domain', ''))
                d2 = _TYPE_TO_DOMAIN.get(tgt_node.get('type'), tgt_node.get('domain', ''))
                if d1 and d2 and d1 != d2:
                    connected_pairs.add((d1, d2))
                    connected_pairs.add((d2, d1))

        # Détecter les non-résonances
        non_resonances = []
        for (src_domain, tgt_domain), props in PROPAGATION_MATRIX.items():
            if src_domain in present_domains and tgt_domain in present_domains:
                if (src_domain, tgt_domain) not in connected_pairs:
                    non_resonances.append({
                        'source_domain': src_domain,
                        'target_domain': tgt_domain,
                        'expected_weight': props['weight'],
                        'expected_latency_h': props['latency_h'],
                        'observed_at': now,
                    })

        if non_resonances:
            # Accumuler avec l'historique existant
            history = redis_get('omega:non_resonances') or []
            if not isinstance(history, list):
                history = []
            # Garder les 500 dernières entrées
            history.extend(non_resonances)
            history = history[-500:]
            redis_set('omega:non_resonances', history, 604800)  # TTL 7 jours
            logger.info('[OMEGA:GRAPH] %d non-résonances détectées, %d en historique',
                        len(non_resonances), len(history))
    except Exception as e:
        logger.warning('[OMEGA:GRAPH] Non-résonances ERREUR: %s', e, exc_info=True)

    return graph
