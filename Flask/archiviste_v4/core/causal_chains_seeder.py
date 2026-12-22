"""
Phase I-2 : Seeder des chaines causales Boyer (5 mecanismes) + 8 crises historiques.
Ces chaines sont la FONDATION du moteur d'intelligence.
Le systeme les valide/invalide au fil du temps (feedback loop).
"""

import logging
from typing import List, Dict

logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════
# MÉCANISMES BOYER (A-E) — Chaînes causales fondamentales
# ══════════════════════════════════════════════════════════════════════════

BOYER_MECHANISMS = [
    # ── Mécanisme A : Marchés de promesses ──
    {
        'chain_id': 'boyer_A1',
        'cause': 'Titrisation massive et produits derives complexes',
        'effect': 'Deconnexion entre valeur reelle des actifs et prix de marche',
        'mechanism': 'A',
        'confidence': 0.85,
        'source_type': 'seeded',
        'source_document': 'boyer_2012',
        'keywords': ['titrisation', 'derive', 'CDO', 'CDS', 'subprime',
                     'securitization', 'shadow banking'],
        'asset_classes': ['bond', 'equity'],
        'historical_examples': ['Subprimes 2007-2008', 'Dot-com 2000',
                                'Tulipes 1637', 'South Sea Bubble 1720'],
    },
    {
        'chain_id': 'boyer_A2',
        'cause': 'Anticipations auto-realisatrices sur les marches a terme',
        'effect': 'Bulle speculative suivie de correction brutale',
        'mechanism': 'A',
        'confidence': 0.80,
        'source_type': 'seeded',
        'source_document': 'boyer_2012',
        'keywords': ['speculation', 'bulle', 'anticipation', 'futures',
                     'forward', 'contango', 'backwardation'],
        'asset_classes': ['commodity', 'equity', 'crypto'],
        'historical_examples': ['Bulle internet 2000', 'Crypto 2017-2018',
                                'Bulle immobiliere US 2006'],
    },

    # ── Mécanisme B : Prise de risque procyclique ──
    {
        'chain_id': 'boyer_B1',
        'cause': 'Levier financier excessif en phase haussiere',
        'effect': 'Amplification des pertes et appels de marge en cascade',
        'mechanism': 'B',
        'confidence': 0.90,
        'source_type': 'seeded',
        'source_document': 'boyer_2012',
        'keywords': ['levier', 'leverage', 'margin call', 'deleveraging',
                     'procyclique', 'surendettement', 'carry trade'],
        'asset_classes': ['equity', 'forex', 'bond'],
        'historical_examples': ['LTCM 1998', 'Lehman Brothers 2008',
                                'Carry trade JPY 2024'],
    },
    {
        'chain_id': 'boyer_B2',
        'cause': 'Alea moral des institutions too big to fail',
        'effect': 'Prise de risque excessive sachant le sauvetage garanti',
        'mechanism': 'B',
        'confidence': 0.85,
        'source_type': 'seeded',
        'source_document': 'boyer_2012',
        'keywords': ['too big to fail', 'alea moral', 'moral hazard',
                     'bailout', 'sauvetage', 'garantie implicite'],
        'asset_classes': ['equity', 'bond'],
        'historical_examples': ['AIG 2008', 'Bear Stearns 2008',
                                'Credit Suisse 2023', 'SVB 2023'],
    },

    # ── Mécanisme C : Contagion inter-marchés ──
    {
        'chain_id': 'boyer_C1',
        'cause': 'Choc sur un marche specifique (ex: immobilier)',
        'effect': 'Propagation par correlations cachees vers marches non lies',
        'mechanism': 'C',
        'confidence': 0.88,
        'source_type': 'seeded',
        'source_document': 'boyer_2012',
        'keywords': ['contagion', 'spillover', 'correlation', 'domino',
                     'transmission', 'resonance', 'systemic'],
        'asset_classes': ['equity', 'bond', 'commodity', 'forex'],
        'historical_examples': ['Crise asiatique 1997 → Russie 1998 → LTCM',
                                'Subprimes US → Europe 2008-2009',
                                'Covid 2020 : tous marches simultanes'],
    },
    {
        'chain_id': 'boyer_C2',
        'cause': 'Fuite vers la qualite (flight to safety) generalisee',
        'effect': 'Effondrement actifs risques + envolee or/USD/Treasuries',
        'mechanism': 'C',
        'confidence': 0.92,
        'source_type': 'seeded',
        'source_document': 'boyer_2012',
        'keywords': ['flight to safety', 'risk off', 'valeur refuge',
                     'or', 'gold', 'treasury', 'VIX', 'volatilite'],
        'asset_classes': ['commodity', 'bond', 'forex', 'equity'],
        'historical_examples': ['11 septembre 2001', 'Lehman 2008',
                                'Covid mars 2020', 'Invasion Ukraine 2022'],
    },

    # ── Mécanisme D : Résilience bancaire ──
    {
        'chain_id': 'boyer_D1',
        'cause': 'Erosion des fonds propres bancaires par pertes sur actifs',
        'effect': 'Credit crunch : restriction du credit a l economie reelle',
        'mechanism': 'D',
        'confidence': 0.87,
        'source_type': 'seeded',
        'source_document': 'boyer_2012',
        'keywords': ['credit crunch', 'fonds propres', 'solvabilite',
                     'ratio', 'bale', 'basel', 'NPL', 'creance douteuse'],
        'asset_classes': ['equity', 'bond'],
        'historical_examples': ['Crise bancaire 2008', 'Crise europeenne 2011-2012',
                                'Crise S&L US 1980s'],
    },
    {
        'chain_id': 'boyer_D2',
        'cause': 'Intervention massive banque centrale (QE, taux zero)',
        'effect': 'Stabilisation court terme mais distorsion prix actifs long terme',
        'mechanism': 'D',
        'confidence': 0.80,
        'source_type': 'seeded',
        'source_document': 'boyer_2012',
        'keywords': ['QE', 'quantitative easing', 'taux zero', 'ZIRP',
                     'banque centrale', 'BCE', 'Fed', 'BOJ', 'intervention'],
        'asset_classes': ['bond', 'equity', 'forex'],
        'historical_examples': ['QE Fed 2008-2014', 'QE BCE 2015-2022',
                                'BOJ YCC 2016-2024', 'Covid helicopter money 2020'],
    },

    # ── Mécanisme E : Incohérence de régime ──
    {
        'chain_id': 'boyer_E1',
        'cause': 'Deregulation financiere sans supervision adequate',
        'effect': 'Innovation financiere toxique non controlee',
        'mechanism': 'E',
        'confidence': 0.83,
        'source_type': 'seeded',
        'source_document': 'boyer_2012',
        'keywords': ['deregulation', 'Glass-Steagall', 'supervision',
                     'shadow banking', 'innovation financiere', 'fintech'],
        'asset_classes': ['equity', 'bond'],
        'historical_examples': ['Abrogation Glass-Steagall 1999 → subprimes 2007',
                                'Crypto DeFi non regulee → FTX 2022'],
    },
    {
        'chain_id': 'boyer_E2',
        'cause': 'Incoherence entre politique monetaire et politique budgetaire',
        'effect': 'Instabilite macroeconomique et perte de confiance des marches',
        'mechanism': 'E',
        'confidence': 0.78,
        'source_type': 'seeded',
        'source_document': 'boyer_2012',
        'keywords': ['politique monetaire', 'politique budgetaire', 'deficit',
                     'dette publique', 'inflation', 'stagflation', 'coordination'],
        'asset_classes': ['bond', 'forex', 'equity'],
        'historical_examples': ['Stagflation 1970s', 'Crise dette zone euro 2010-2012',
                                'UK mini-budget Truss 2022', 'Turquie 2021-2023'],
    },
]


# ══════════════════════════════════════════════════════════════════════════
# 8 CRISES HISTORIQUES — Chaînes causales vérifiées
# ══════════════════════════════════════════════════════════════════════════

HISTORICAL_CRISES = [
    # 1. Choc pétrolier 1973
    {
        'chain_id': 'crisis_oil_1973',
        'cause': 'Embargo OPEP suite a la guerre du Kippour',
        'effect': 'Quadruplement prix petrole → stagflation mondiale → recession',
        'mechanism': 'E',
        'confidence': 0.95,
        'source_type': 'historical',
        'source_document': 'crises_mondiales',
        'keywords': ['OPEP', 'embargo', 'petrole', 'Kippour', 'stagflation',
                     'choc petrolier', '1973'],
        'asset_classes': ['commodity', 'equity', 'bond'],
        'historical_examples': ['Embargo OPEP oct 1973 - mars 1974'],
    },
    # 2. Crise asiatique 1997
    {
        'chain_id': 'crisis_asia_1997',
        'cause': 'Fuite de capitaux et attaque speculatives sur devises asiatiques',
        'effect': 'Effondrement baht/ringgit/won → contagion Russie 1998 → LTCM',
        'mechanism': 'C',
        'confidence': 0.92,
        'source_type': 'historical',
        'source_document': 'lamfalussy_2005',
        'keywords': ['Asie', 'baht', 'contagion', 'FMI', 'devaluation',
                     'hot money', '1997'],
        'asset_classes': ['forex', 'equity', 'bond'],
        'historical_examples': ['Thailande jul 1997 → Coree → Indonesie → Russie 1998'],
    },
    # 3. Bulle internet 2000
    {
        'chain_id': 'crisis_dotcom_2000',
        'cause': 'Surévaluation massive des entreprises tech sans profits',
        'effect': 'NASDAQ -78%, destruction 5000 milliards USD de capitalisation',
        'mechanism': 'A',
        'confidence': 0.93,
        'source_type': 'historical',
        'source_document': 'lamfalussy_2005',
        'keywords': ['dotcom', 'internet', 'NASDAQ', 'bulle', 'tech',
                     'IPO', 'surévaluation', '2000'],
        'asset_classes': ['equity'],
        'historical_examples': ['NASDAQ pic mars 2000, creux oct 2002'],
    },
    # 4. Subprimes 2007-2008
    {
        'chain_id': 'crisis_subprime_2008',
        'cause': 'Titrisation de prets immobiliers risques (MBS/CDO)',
        'effect': 'Faillite Lehman → gel interbancaire → recession mondiale',
        'mechanism': 'A',
        'confidence': 0.95,
        'source_type': 'historical',
        'source_document': 'dezoom_2008',
        'keywords': ['subprime', 'CDO', 'MBS', 'Lehman', 'titrisation',
                     'immobilier', 'CDS', '2008'],
        'asset_classes': ['bond', 'equity', 'commodity'],
        'historical_examples': ['Bear Stearns mars 2008', 'Lehman sept 2008',
                                'AIG bailout', 'TARP'],
    },
    # 5. Crise zone euro 2010-2012
    {
        'chain_id': 'crisis_eurozone_2012',
        'cause': 'Dette souveraine PIIGS revelees insoutenables apres 2008',
        'effect': 'Spreads obligataires explosent, Grece quasi-defaut, BCE Whatever it takes',
        'mechanism': 'D',
        'confidence': 0.90,
        'source_type': 'historical',
        'source_document': 'kahn_verdier_europe',
        'keywords': ['zone euro', 'Grece', 'spread', 'dette souveraine',
                     'BCE', 'Draghi', 'austerite', 'troika', '2012'],
        'asset_classes': ['bond', 'forex', 'equity'],
        'historical_examples': ['Grece 2010', 'Irlande 2010', 'Portugal 2011',
                                'Espagne/Italie 2012', 'Draghi jul 2012'],
    },
    # 6. Choc Covid 2020
    {
        'chain_id': 'crisis_covid_2020',
        'cause': 'Pandemie mondiale → confinements → arret economie reelle',
        'effect': 'Crash eclair mars 2020 (-34% S&P), puis rebond historique par QE massif',
        'mechanism': 'C',
        'confidence': 0.95,
        'source_type': 'historical',
        'source_document': 'crises_mondiales',
        'keywords': ['Covid', 'pandemie', 'confinement', 'lockdown',
                     'QE', 'stimulus', 'rebond', '2020'],
        'asset_classes': ['equity', 'commodity', 'bond', 'crypto'],
        'historical_examples': ['S&P 500 crash fev-mars 2020',
                                'Petrole negatif avr 2020',
                                'Rally tech 2020-2021'],
    },
    # 7. Invasion Ukraine 2022 — choc matières premières
    {
        'chain_id': 'crisis_ukraine_2022',
        'cause': 'Invasion russe de Ukraine → sanctions occidentales → rupture chaines energie/ble',
        'effect': 'Explosion prix gaz/ble/petrole, inflation record, BCE hausse taux',
        'mechanism': 'E',
        'confidence': 0.93,
        'source_type': 'historical',
        'source_document': 'crises_mondiales',
        'keywords': ['Ukraine', 'Russie', 'sanctions', 'gaz', 'ble',
                     'Nord Stream', 'inflation', 'energie', '2022'],
        'asset_classes': ['commodity', 'equity', 'forex', 'bond'],
        'historical_examples': ['Invasion fev 2022', 'Gaz TTF x10',
                                'Ble +50%', 'BCE +450bp 2022-2023'],
    },
    # 8. Super-cycle matières premières actuel (2024-2026)
    {
        'chain_id': 'crisis_supercycle_2024',
        'cause': 'Transition energetique + demilitarisation chaines + IA → demande mineraux strategiques',
        'effect': 'Compression des gains sur minieres, volatilite extreme, arbitrages sectoriels',
        'mechanism': 'B',
        'confidence': 0.70,
        'source_type': 'historical',
        'source_document': 'SOURCES.txt',
        'keywords': ['super-cycle', 'lithium', 'cuivre', 'uranium',
                     'terre rare', 'transition', 'IA', 'data center',
                     'minerai', 'miniere'],
        'asset_classes': ['commodity', 'equity'],
        'historical_examples': ['EDM Resources +660% 2026',
                                'Mogot Metals +276% en 2 semaines',
                                'Comparaison: Southern Copper +269% 2002-2006'],
    },
]


# ══════════════════════════════════════════════════════════════════════════
# CHAÎNES CAUSALES OPÉRATIONNELLES (détectables par le système)
# ══════════════════════════════════════════════════════════════════════════

OPERATIONAL_CHAINS = [
    {
        'chain_id': 'op_elnino_tornado',
        'cause': 'El Nino (SST anomalie positive) + jet stream deplace',
        'effect': 'Hausse activite orageuse Tornado Alley US → dommages agricoles → prix cereales',
        'mechanism': 'C',
        'confidence': 0.65,
        'source_type': 'discovered',
        'source_document': 'systeme_geopol',
        'keywords': ['El Nino', 'SST', 'tornado', 'cereales', 'GFS',
                     'foudre', 'ble', 'mais', 'soja'],
        'asset_classes': ['commodity'],
        'historical_examples': ['El Nino 2015-2016 → secheresse Bresil'],
    },
    {
        'chain_id': 'op_ormuz_oil',
        'cause': 'Tension militaire detroit Ormuz (Iran/US/Israel)',
        'effect': 'Prime de risque petrole +10-30%, hausse fret maritime',
        'mechanism': 'E',
        'confidence': 0.80,
        'source_type': 'seeded',
        'source_document': 'game_theory_scenarios',
        'keywords': ['Ormuz', 'Iran', 'petrole', 'fret', 'tanker',
                     'Golfe Persique', 'blocus'],
        'asset_classes': ['commodity', 'equity'],
        'historical_examples': ['Tensions Iran 2019', 'Attaques Houthis Mer Rouge 2024'],
    },
    {
        'chain_id': 'op_china_taiwan',
        'cause': 'Escalade militaire chinoise autour de Taiwan',
        'effect': 'Rupture chaine semi-conducteurs → crash tech mondial',
        'mechanism': 'C',
        'confidence': 0.75,
        'source_type': 'seeded',
        'source_document': 'game_theory_scenarios',
        'keywords': ['Taiwan', 'Chine', 'semi-conducteur', 'TSMC',
                     'chip', 'blocus', 'detroits'],
        'asset_classes': ['equity', 'commodity'],
        'historical_examples': ['Exercices militaires CN aout 2022',
                                'Visite Pelosi Taiwan 2022'],
    },
    {
        'chain_id': 'op_yield_inversion',
        'cause': 'Inversion courbe des taux (2Y > 10Y) prolongee',
        'effect': 'Recession 6-18 mois apres avec probabilite ~70%',
        'mechanism': 'D',
        'confidence': 0.72,
        'source_type': 'seeded',
        'source_document': 'systeme_geopol',
        'keywords': ['yield curve', 'inversion', 'recession', '2Y10Y',
                     'spread', 'taux'],
        'asset_classes': ['bond', 'equity'],
        'historical_examples': ['Inversion 2006 → recession 2008',
                                'Inversion 2019 → Covid 2020',
                                'Inversion 2022 → ?'],
    },
    {
        'chain_id': 'op_carry_unwind',
        'cause': 'Hausse brutale du yen (JPY) apres carry trade massif',
        'effect': 'Deleveraging force → vente actifs risques mondiaux',
        'mechanism': 'B',
        'confidence': 0.78,
        'source_type': 'seeded',
        'source_document': 'systeme_geopol',
        'keywords': ['carry trade', 'yen', 'JPY', 'BOJ', 'deleveraging',
                     'margin call'],
        'asset_classes': ['forex', 'equity'],
        'historical_examples': ['Carry trade unwind aout 2024',
                                'Flash crash JPY oct 2022'],
    },
    {
        'chain_id': 'op_sanctions_cascade',
        'cause': 'Sanctions economiques majeures (SWIFT/gel actifs)',
        'effect': 'Reorganisation chaines approvisionnement, dedollarisation partielle',
        'mechanism': 'E',
        'confidence': 0.73,
        'source_type': 'seeded',
        'source_document': 'systeme_geopol',
        'keywords': ['sanctions', 'SWIFT', 'gel', 'dedollarisation',
                     'BRICS', 'yuan', 'contournement'],
        'asset_classes': ['forex', 'commodity', 'equity'],
        'historical_examples': ['Sanctions Russie 2022', 'Sanctions Iran',
                                'Sanctions Venezuela'],
    },
    {
        'chain_id': 'op_negative_real_rates',
        'cause': 'Taux reels negatifs (TIPS < 0) + inflation anticipee deancree',
        'effect': 'Fuite vers actifs reels (or, matieres premieres, crypto), '
                  'vente obligations souveraines, affaiblissement dollar, '
                  'repositionnement smart money (13-F), effet copycat inertiel',
        'mechanism': 'C',
        'confidence': 0.82,
        'source_type': 'seeded',
        'source_document': 'systeme_geopol',
        'keywords': ['TIPS', 'taux reel', 'real rate', 'inflation', 'breakeven',
                     'QE', 'QT', 'FED', 'bilan', 'reverse repo', 'SOFR',
                     'term premium', 'flight to real assets', 'or', 'gold',
                     'dedollarisation', 'T-bond', 'obligations'],
        'asset_classes': ['bond', 'commodity', 'forex', 'crypto', 'equity'],
        'historical_examples': [
            'Taux reels negatifs 2020-2022 → or +25%, BTC +300%',
            'QE3 2012-2014 → compression taux reels → rally commodites',
            'Volcker 1980 → taux reels +8% → crash or -65%',
            'Post-Covid 2021 → DFII10 -1.1% → super-cycle matieres premieres',
            'Gold 4500 aout 2026 → TIPS negatifs + dette 40T$ + FED hawkish',
        ],
    },
    {
        'chain_id': 'op_fed_liquidity_drain',
        'cause': 'Contraction bilan FED (QT) + hausse reverse repo + term premium eleve',
        'effect': 'Assechement liquidite globale, headwind equities, '
                  'stress credit, banques centrales acheteuses or en remplacement T-bonds',
        'mechanism': 'D',
        'confidence': 0.78,
        'source_type': 'seeded',
        'source_document': 'systeme_geopol',
        'keywords': ['WALCL', 'reverse repo', 'RRPONTSYD', 'QT',
                     'quantitative tightening', 'bilan FED', 'liquidite',
                     'term premium', 'ACMTP10', 'banques centrales', 'reserves'],
        'asset_classes': ['bond', 'equity', 'forex'],
        'historical_examples': [
            'QT 2018 → taper tantrum → -20% S&P Q4 2018',
            'QT 2022-2023 → SVB, Signature Bank, First Republic faillites',
            'Reverse repo pic 2.5T$ 2023 → drainage massif systeme',
        ],
    },
]


def seed_all_chains(db) -> Dict[str, int]:
    """
    Insere toutes les chaines causales dans la base Archiviste.

    Args:
        db: Instance de ArchivisteDatabaseV4

    Returns:
        Compteurs par categorie
    """
    counts = {'boyer': 0, 'historical': 0, 'operational': 0}

    for chain in BOYER_MECHANISMS:
        if db.save_causal_chain(chain):
            counts['boyer'] += 1

    for chain in HISTORICAL_CRISES:
        if db.save_causal_chain(chain):
            counts['historical'] += 1

    for chain in OPERATIONAL_CHAINS:
        if db.save_causal_chain(chain):
            counts['operational'] += 1

    total = sum(counts.values())
    logger.info(
        "[ARCHIVISTE] Chaines causales seedees: %d total "
        "(Boyer=%d, historiques=%d, operationnelles=%d)",
        total, counts['boyer'], counts['historical'], counts['operational']
    )
    return counts
