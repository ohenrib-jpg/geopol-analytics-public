"""
Chaînes de valeur thématiques — ÉBAUCHE À CORRIGER (10 octobre 2026), non branchée sur les décisions.

Pourquoi : le « graphe relationnel » du système relie des États (GDELT, ONU, sanctions). Les propagations entre secteurs et
entreprises (valorisations de l'IA -> générateurs de secours, matériel électrique de puissance, climatisation des centres de
données) n'avaient aucune représentation ; aucune de ces entreprises ne pouvait entrer au registre du Trade-Bot, dont la
découverte puise dans 60 tickers écrits à la main (audit du 10/10/2026).

Thèmes retenus par l'administrateur pour 2027-2030 : guerre de l'IA (valorisations, modèles libres chinois, course à
l'énergie des centres de données, recyclage des capitaux par les géants du numérique), énergie (déficit de capacité,
raffinage saturé, quotas d'achat chinois), santé (biomédecine, crises sanitaires), immobilier et consommation (récessions
et mutations sectorielles).

Forme :
- un MAILLON regroupe des actifs qui réagissent à la même cause ; il porte ses tickers (symboles Yahoo) et les signaux que le
  système produit déjà (clés Redis) ;
- une ARÊTE (amont, aval, signe, délai, mécanisme) est une HYPOTHÈSE de propagation : signe +1 si une hausse de l'amont pousse
  l'aval à la hausse, -1 sinon ; délai en ordre de grandeur (jours, semaines, mois, trimestres), qui correspond aux couches
  d'inertie (rapide, moyenne, lente).

Usages prévus, après correction : mesurer chaque arête en avance-retard sur l'archive des prix quotidiens (une arête que les
prix contredisent est signalée, jamais conservée par principe) ; proposer au registre les tickers des maillons non suivis ;
transmettre une accélération d'inertie d'un maillon à ceux qui en dépendent.
"""

from typing import Dict, Iterable, List, Set, Tuple

LAGS = ('jours', 'semaines', 'mois', 'trimestres')

CHAINS: Dict[str, dict] = {
    # ── 1. Guerre de l'IA ───────────────────────────────────────────────────────────────────────────────────────────
    'ia': {
        'label': "Guerre de l'IA : des modèles aux centres de données",
        'thesis': ("Les géants du numérique financent la course aux modèles et reprennent leurs dépenses sous forme de "
                   "cloud (capitaux circulaires) ; la demande se propage aux puces, puis au matériel électrique, au "
                   "refroidissement et à l'électricité. Les modèles libres chinois compriment les valorisations ; un "
                   "retournement des dépenses descendrait la chaîne avec retard."),
        'links': {
            'capitaux': {
                'label': 'Géants du numérique (capitaux et demande)',
                'tickers': [('MSFT', 'Microsoft'), ('GOOGL', 'Alphabet'), ('AMZN', 'Amazon'), ('META', 'Meta'),
                            ('AAPL', 'Apple'), ('ORCL', 'Oracle')],
                'signals': ['investo:facteur_z', 'economic:concentration:signals', 'economic:breadth:signals'],
            },
            'puces': {
                'label': 'Puces de calcul et fonderie',
                'tickers': [('NVDA', 'NVIDIA'), ('AMD', 'AMD'), ('AVGO', 'Broadcom'), ('TSM', 'TSMC'), ('ASML', 'ASML'),
                            ('SMH', 'Semi-conducteurs (ETF)')],
                'signals': ['game_theory:taiwan:latest', 'game_theory:china_triple_leverage:latest', 'flux:hhi:latest'],
            },
            'memoire_reseau': {
                'label': 'Mémoire et réseau des centres de données',
                'tickers': [('MU', 'Micron'), ('000660.KS', 'SK Hynix'), ('ANET', 'Arista Networks')],
                'signals': ['game_theory:taiwan:latest'],
            },
            'equipement': {
                'label': 'Puissance, secours et refroidissement',
                'tickers': [('VRT', 'Vertiv'), ('ETN', 'Eaton'), ('SU.PA', 'Schneider Electric'), ('SIE.DE', 'Siemens'),
                            ('ENR.DE', 'Siemens Energy'), ('GEV', 'GE Vernova'), ('CAT', 'Caterpillar'),
                            ('CMI', 'Cummins'), ('TT', 'Trane Technologies'), ('CARR', 'Carrier')],
                'signals': ['economic:logistics_stress:signals'],
            },
            'electricite': {
                'label': 'Électricité des centres de données',
                'tickers': [('CEG', 'Constellation Energy'), ('VST', 'Vistra'), ('NEE', 'NextEra Energy'),
                            ('CCJ', 'Cameco'), ('URA', 'Uranium (ETF)'), ('NG=F', 'Gaz naturel')],
                'signals': ['energy:esi:all'],
            },
            'materiaux': {
                'label': 'Cuivre, terres rares, gallium et germanium',
                'tickers': [('HG=F', 'Cuivre'), ('FCX', 'Freeport-McMoRan'), ('COPX', 'Mines de cuivre (ETF)'),
                            ('MP', 'MP Materials'), ('REMX', 'Terres rares (ETF)')],
                'signals': ['flux:hhi:latest', 'sec:sanctions:summary'],
            },
            'contestation': {
                'label': 'Modèles libres et numérique chinois',
                'tickers': [('BABA', 'Alibaba (Qwen)'), ('BIDU', 'Baidu'), ('0700.HK', 'Tencent'),
                            ('KWEB', 'Internet chinois (ETF)')],
                'signals': ['game_theory:china_triple_leverage:latest', 'sec:sanctions:summary'],
            },
        },
        'edges': [
            ('capitaux', 'puces', +1, 'semaines', 'dépenses d\'investissement annoncées puis commandes de processeurs'),
            ('capitaux', 'memoire_reseau', +1, 'semaines', 'mêmes commandes, mémoire à haute bande passante et réseau'),
            ('capitaux', 'equipement', +1, 'mois', 'construction de centres de données : transformateurs, groupes, refroidissement'),
            ('equipement', 'electricite', +1, 'mois', 'mise en service : contrats d\'électricité de long terme (nucléaire, gaz)'),
            ('electricite', 'materiaux', +1, 'trimestres', 'réseaux électriques et câblage : demande de cuivre'),
            ('puces', 'materiaux', +1, 'mois', 'gallium, germanium, terres rares sous contrôle chinois d\'exportation'),
            ('contestation', 'capitaux', -1, 'jours', 'un modèle libre aussi bon à moindre coût comprime les valorisations'),
            ('contestation', 'puces', -1, 'jours', 'moins de calcul par modèle, puis contrôles américains à l\'exportation'),
            ('electricite', 'capitaux', -1, 'trimestres', 'une pénurie d\'électricité borne la construction des centres'),
        ],
    },

    # ── 2. Énergie ──────────────────────────────────────────────────────────────────────────────────────────────────
    'energie': {
        'label': 'Énergie : déficit de capacité et raffinage saturé',
        'thesis': ("Le pétrole recircule, mais le nombre de barils par jour a baissé et le raffinage tourne au maximum ; la "
                   "Chine relève ses quotas d'achat. Des années de sous-investissement rendent le réajustement brutal le "
                   "jour où il vient. Le coût de l'énergie se transmet aux engrais, aux céréales et au transport."),
        'links': {
            'brut': {
                'label': 'Pétrole brut et producteurs',
                'tickers': [('BZ=F', 'Brent'), ('CL=F', 'WTI'), ('2222.SR', 'Saudi Aramco'), ('XOM', 'ExxonMobil'),
                            ('CVX', 'Chevron'), ('SHEL', 'Shell'), ('TTE', 'TotalEnergies'), ('EQNR', 'Equinor'),
                            ('PBR', 'Petrobras')],
                'signals': ['game_theory:ormuz:latest', 'game_theory:red_sea:latest', 'energy:esi:all',
                            'sec:sanctions:summary'],
            },
            'passages': {
                'label': 'Détroits et transport maritime',
                'tickers': [('FRO', 'Frontline (pétroliers)'), ('STNG', 'Scorpio Tankers (produits raffinés)')],
                'signals': ['economic:logistics_stress:signals', 'game_theory:ormuz:latest', 'game_theory:red_sea:latest'],
                # Strates qui fixent le fret pétrolier (administrateur, 10/10/2026). Ce que le système ne mesure pas par des
                # variations détectées est laissé au moteur Dempster-Shafer (croyance, plausibilité, ignorance).
                'drivers': [
                    ('production', ['energy:esi:all', 'game_theory:ormuz:latest'], 'mesure'),
                    ('stress logistique', ['economic:logistics_stress:signals'], 'mesure'),
                    ('niveaux de stocks', ['oracle:latest'], 'dempster_shafer'),        # aucune série de stocks
                    ('consommation', ['oracle:latest'], 'dempster_shafer'),            # seulement annuelle (OWID)
                    ('prix des produits finaux', ['oil:refining:overview'], 'mesure'),  # essence, fioul, marges
                ],
            },
            'petrochimie': {
                'label': 'Pétrochimie (produits et matériaux issus du pétrole)',
                'tickers': [('BAS.DE', 'BASF'), ('LYB', 'LyondellBasell'), ('DOW', 'Dow')],
                'signals': ['oil:refining:overview', 'economic:icr:FR:signals'],
            },
            'raffinage': {
                'label': 'Raffinage (goulet d\'étranglement)',
                'tickers': [('VLO', 'Valero'), ('MPC', 'Marathon Petroleum'), ('PSX', 'Phillips 66')],
                'signals': ['oil:refining:overview', 'oil:refineries:events'],
            },
            'demande_chine': {
                'label': 'Demande chinoise',
                'tickers': [('000001.SS', 'Shanghai Composite'), ('USDCNY=X', 'Dollar/yuan')],
                'signals': ['game_theory:china_triple_leverage:latest'],
            },
            'gaz_engrais': {
                'label': 'Gaz et engrais',
                'tickers': [('NG=F', 'Gaz naturel'), ('LNG', 'Cheniere (GNL)'), ('CF', 'CF Industries'),
                            ('NTR', 'Nutrien'), ('MOS', 'Mosaic')],
                'signals': ['economic:icr:FR:signals', 'sec:sanctions:summary'],
            },
            'cereales': {
                'label': 'Céréales et négoce agricole',
                'tickers': [('ZW=F', 'Blé'), ('ZC=F', 'Maïs'), ('ZS=F', 'Soja'), ('ADM', 'Archer-Daniels-Midland'),
                            ('BG', 'Bunge')],
                'signals': ['economic:icr:FR:signals', 'economic:logistics_stress:signals', 'sec:acled:summary'],
            },
            'aval': {
                'label': 'Transport aérien : passagers et fret de marchandises légères',
                'tickers': [('DAL', 'Delta Air Lines'), ('AF.PA', 'Air France-KLM'), ('JETS', 'Compagnies aériennes (ETF)'),
                            ('FDX', 'FedEx'), ('UPS', 'UPS')],
                'signals': ['oil:refining:overview', 'economic:logistics_stress:signals'],
            },
            'avionneurs': {
                'label': 'Avionneurs',
                'tickers': [('AIR.PA', 'Airbus'), ('BA', 'Boeing')],
                'signals': [],
            },
        },
        'edges': [
            ('brut', 'raffinage', +1, 'semaines', 'raffinage saturé : la rareté se reporte sur les marges'),
            ('passages', 'brut', +1, 'jours', 'un détroit perturbé (Ormuz, mer Rouge) retire des barils du marché'),
            ('demande_chine', 'brut', +1, 'semaines', 'relèvement des quotas d\'importation chinois'),
            ('brut', 'gaz_engrais', +1, 'mois', 'coût de l\'énergie et du gaz dans les engrais azotés'),
            ('gaz_engrais', 'cereales', +1, 'trimestres', 'engrais chers : moins d\'apports, récoltes réduites'),
            ('passages', 'cereales', +1, 'semaines', 'fret et assurance maritime : coût logistique des céréales'),
            # Le carburant touche en priorité le transport aérien : fret léger ET passagers (administrateur, 10/10/2026)
            ('raffinage', 'aval', -1, 'semaines', 'kérosène plus cher : fret de marchandises légères et passagers'),
            ('aval', 'avionneurs', +1, 'trimestres', 'compagnies fragilisées : commandes d\'avions reportées'),
            ('raffinage', 'passages', +1, 'semaines', 'produits raffinés à déplacer : fret des transporteurs de produits'),
            ('brut', 'petrochimie', -1, 'semaines', 'naphta et matières premières plus chères : marges comprimées'),
            ('brut', 'aval', -1, 'semaines', 'coût du carburant'),
        ],
    },

    # ── 3. Santé ────────────────────────────────────────────────────────────────────────────────────────────────────
    'sante': {
        'label': 'Santé : percées biomédicales et crises sanitaires',
        'thesis': ("Une percée (un vaccin, une classe thérapeutique) entraîne tout le secteur par effet boule de neige et "
                   "peut durablement pénaliser d'autres secteurs ; les crises sanitaires se multiplient. Exemple récent : "
                   "les analogues du GLP-1 ont porté leurs laboratoires et pesé sur l'agroalimentaire et une partie des "
                   "technologies médicales."),
        'links': {
            'laboratoires': {
                'label': 'Grands laboratoires',
                'tickers': [('LLY', 'Eli Lilly'), ('NVO', 'Novo Nordisk'), ('JNJ', 'Johnson & Johnson'), ('PFE', 'Pfizer'),
                            ('ABBV', 'AbbVie'), ('MRK', 'Merck'), ('AZN', 'AstraZeneca'), ('SAN.PA', 'Sanofi')],
                'signals': ['investo:facteur_z'],
            },
            'biotech': {
                'label': 'Biotechnologies et vaccins',
                'tickers': [('XBI', 'Biotechnologies (ETF)'), ('MRNA', 'Moderna'), ('BNTX', 'BioNTech'),
                            ('VRTX', 'Vertex'), ('REGN', 'Regeneron')],
                'signals': ['map:who:geojson', 'investo:facteur_z'],
            },
            'outils': {
                'label': 'Outils, diagnostic et sous-traitance',
                'tickers': [('TMO', 'Thermo Fisher'), ('DHR', 'Danaher'), ('LONN.SW', 'Lonza'), ('2359.HK', 'WuXi AppTec')],
                'signals': ['map:who:geojson', 'sec:sanctions:summary'],
            },
            'assureurs': {
                'label': 'Assureurs et prestataires',
                'tickers': [('UNH', 'UnitedHealth'), ('XLV', 'Santé (ETF)')],
                'signals': ['politico:net_opinion:latest'],
            },
            'secteurs_touches': {
                'label': 'Secteurs touchés par une percée (ex. GLP-1)',
                'tickers': [('MDLZ', 'Mondelez'), ('PEP', 'PepsiCo'), ('XLP', 'Consommation de base (ETF)')],
                'signals': [],
            },
        },
        'edges': [
            ('biotech', 'laboratoires', +1, 'mois', 'rachats et licences : la percée remonte vers les grands laboratoires'),
            ('laboratoires', 'outils', +1, 'mois', 'montée en production : équipements, sous-traitance'),
            ('biotech', 'outils', +1, 'semaines', 'crise sanitaire : diagnostics et vaccins'),
            ('laboratoires', 'secteurs_touches', -1, 'trimestres', 'effet de substitution d\'une classe thérapeutique'),
            ('laboratoires', 'assureurs', -1, 'trimestres', 'coût des nouveaux traitements pour les assureurs'),
        ],
    },

    # ── 4. Immobilier et consommation ──────────────────────────────────────────────────────────────────────────────
    'immobilier_consommation': {
        'label': 'Immobilier et consommation : récessions et mutations',
        'thesis': ("Les taux pilotent le crédit immobilier, les mises en chantier et les foncières ; l'énergie et l'emploi "
                   "pilotent le revenu réel et la consommation. Mutations : bureaux vidés par le télétravail, centres de "
                   "données portés par l'IA, luxe dépendant de la demande chinoise."),
        'links': {
            'dette_souveraine': {
                'label': 'Dette souveraine (tensions internationales et difficultés des États)',
                'tickers': [('^TNX', 'Rendement US 10 ans'), ('^TYX', 'Rendement US 30 ans'), ('IEF', 'Obligations US 7-10 ans')],
                'signals': ['economic:bonds:signals', 'economic:carry_trade:signals', 'flux:macro:fred:real_rates'],
            },
            'taux': {
                'label': 'Taux hypothécaires et crédit',
                'tickers': [('TLT', 'Obligations US 20 ans +'), ('HYG', 'Haut rendement'), ('LQD', 'Obligations de qualité')],
                'signals': ['flux:macro:fred:bankrate', 'flux:macro:fred:housing'],
            },
            'logement': {
                'label': 'Logement et construction',
                'tickers': [('ITB', 'Construction de logements (ETF)'), ('DHI', 'D.R. Horton'), ('LEN', 'Lennar')],
                'signals': ['flux:macro:fred:housing'],
            },
            'foncieres': {
                'label': 'Foncières (bureaux, centres de données)',
                'tickers': [('VNQ', 'Immobilier coté (ETF)'), ('BXP', 'BXP (bureaux)'), ('EQIX', 'Equinix'),
                            ('DLR', 'Digital Realty')],
                'signals': ['flux:macro:fred:housing'],
            },
            'consommation': {
                'label': 'Consommation',
                'tickers': [('XLY', 'Consommation discrétionnaire (ETF)'), ('XLP', 'Consommation de base (ETF)'),
                            ('WMT', 'Walmart'), ('COST', 'Costco')],
                'signals': ['flux:macro:fred:consumer', 'maslow:us:pyramid', 'maslow:fr:pyramid'],
            },
            'alimentation': {
                'label': 'Coût de l\'alimentation',
                'tickers': [('ZW=F', 'Blé'), ('ZC=F', 'Maïs'), ('KR', 'Kroger'), ('CA.PA', 'Carrefour')],
                'signals': ['economic:icr:FR:signals', 'flux:macro:fred:cpi_components'],
            },
            'services': {
                'label': 'Services, in fine',
                'tickers': [('MCD', 'McDonald\'s'), ('BKNG', 'Booking Holdings'), ('MAR', 'Marriott')],
                'signals': ['flux:macro:fred:consumer', 'maslow:us:pyramid', 'maslow:fr:pyramid'],
            },
            'luxe': {
                'label': 'Luxe et demande chinoise',
                'tickers': [('MC.PA', 'LVMH'), ('RMS.PA', 'Hermès'), ('KER.PA', 'Kering')],
                'signals': ['game_theory:china_triple_leverage:latest', 'economic:concentration:signals'],
            },
            'marques_chinoises': {
                'label': 'Sous-traitants devenus marques (captation de clientèle)',
                'tickers': [('6181.HK', 'Laopu Gold'), ('1929.HK', 'Chow Tai Fook'), ('1211.HK', 'BYD')],
                'signals': ['game_theory:china_triple_leverage:latest', 'sec:sanctions:summary'],
            },
            'vehicules_electriques': {
                'label': 'Véhicules électriques occidentaux',
                'tickers': [('TSLA', 'Tesla'), ('VOW3.DE', 'Volkswagen'), ('STLA', 'Stellantis')],
                'signals': ['game_theory:china_triple_leverage:latest', 'sec:sanctions:summary'],
            },
        },
        'edges': [
            # Effet boule de neige (administrateur, 10/10/2026) : la tension sur la dette des États relève les taux ; le
            # crédit hypothécaire et l'alimentation renchérissent en premier, puis la consommation, puis les services
            ('dette_souveraine', 'taux', +1, 'jours', 'rendements souverains en hausse : coût de tout le crédit'),
            ('taux', 'alimentation', +1, 'mois', 'financement des stocks et des importations, change'),
            ('alimentation', 'consommation', -1, 'mois', 'part contrainte du budget des ménages'),
            ('consommation', 'services', +1, 'trimestres', 'les services absorbent la baisse en dernier'),
            # Luxe (administrateur, 10/10/2026) : paradoxalement porté en crise (concentration des capitaux : moins
            # d'acheteurs, plus de moyens) ; mais le savoir-faire confié aux sous-traitants chinois devient des marques
            # locales qui captent la clientèle asiatique. Même schéma à l'exportation pour les voitures électriques.
            ('dette_souveraine', 'luxe', +1, 'mois', 'en crise, la concentration des capitaux soutient le luxe'),
            ('marques_chinoises', 'luxe', -1, 'trimestres', 'marques locales sans prime de marque : ventes en Asie captées'),
            ('marques_chinoises', 'vehicules_electriques', -1, 'trimestres', 'même captation à l\'exportation'),
            ('taux', 'logement', -1, 'mois', 'taux hypothécaires plus élevés : moins de mises en chantier'),
            ('taux', 'foncieres', -1, 'semaines', 'actualisation des loyers futurs et coût de la dette'),
            ('logement', 'consommation', +1, 'trimestres', 'effet de richesse et équipement des ménages'),
            ('taux', 'consommation', -1, 'mois', 'coût du crédit à la consommation'),
        ],
        # Arêtes vers d'autres chaînes : (chaîne:maillon amont, maillon aval, signe, délai, mécanisme)
        'cross_edges': [
            ('ia:capitaux', 'foncieres', +1, 'mois', 'centres de données (Equinix, Digital Realty) portés par l\'IA'),
            ('energie:brut', 'consommation', -1, 'mois', 'énergie chère : revenu réel des ménages en baisse'),
            ('energie:demande_chine', 'luxe', +1, 'semaines', 'demande chinoise et achats de luxe'),
            ('energie:cereales', 'alimentation', +1, 'mois', 'céréales plus chères dans le panier alimentaire'),
        ],
    },
}


# ── Lecture ─────────────────────────────────────────────────────────────────────────────────────────────────────────

def tickers(chain_id: str = None) -> Set[str]:
    """Symboles des maillons (d'une chaîne, ou de toutes)."""
    out = set()
    for cid, chain in CHAINS.items():
        if chain_id and cid != chain_id:
            continue
        for link in chain['links'].values():
            out.update(sym for sym, _ in link['tickers'])
    return out


def untracked(tracked: Iterable[str]) -> Dict[str, List[Tuple[str, str]]]:
    """Par maillon (« chaîne:maillon »), les tickers que le registre ne suit pas encore : candidats à proposer."""
    tracked = set(tracked)
    out = {}
    for cid, chain in CHAINS.items():
        for lid, link in chain['links'].items():
            missing = [(s, n) for s, n in link['tickers'] if s not in tracked]
            if missing:
                out[f'{cid}:{lid}'] = missing
    return out


def validate() -> List[str]:
    """Incohérences de structure (vide si tout va bien) : arête vers un maillon inconnu, signe ou délai invalide."""
    errors = []
    for cid, chain in CHAINS.items():
        links = chain['links']
        for lid, link in links.items():
            if not link.get('tickers'):
                errors.append(f'{cid}:{lid} sans ticker')
            for name, keys, how in link.get('drivers', []):
                if how not in ('mesure', 'dempster_shafer') or not keys:
                    errors.append(f'{cid}:{lid} : strate {name} mal formée')
        for src, dst, sign, lag, why in chain.get('edges', []):
            for end in (src, dst):
                if end not in links:
                    errors.append(f'{cid} : maillon inconnu {end}')
            if sign not in (-1, 1) or lag not in LAGS or not why:
                errors.append(f'{cid} : arête {src} -> {dst} mal formée')
        for src, dst, sign, lag, why in chain.get('cross_edges', []):
            other, _, olink = src.partition(':')
            if olink not in CHAINS.get(other, {}).get('links', {}):
                errors.append(f'{cid} : maillon externe inconnu {src}')
            if dst not in links:
                errors.append(f'{cid} : maillon inconnu {dst}')
            if sign not in (-1, 1) or lag not in LAGS or not why:
                errors.append(f'{cid} : arête {src} -> {dst} mal formée')
    return errors
