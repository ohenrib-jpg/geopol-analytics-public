"""
Secteurs des chaînes de dépendance (`DEPENDENCY_CHAINS`, champ `sectors`) → secteurs GICS des fichiers de positions des
fonds indiciels (libellés d'iShares : « Communication » pour Communication Services). Correspondance proposée et validée
par l'auteur le 08/11/2026 (addendum 97).

Un secteur GICS est l'étiquette que les fournisseurs d'indices posent sur une société, pas un jugement économique : les
cellules solaires suivent l'étiquette de leurs fabricants (First Solar : « Information Technology » dans le fichier
d'IVV du 05/11/2026), le secteur GICS « Energy » ne contenant que le pétrole, le gaz, le charbon et les combustibles. Au
niveau du secteur, un matériau ne donne qu'une borne haute de l'exposition d'un indice (les semi-conducteurs se diluent
dans les technologies de l'information, logiciels compris) : la largeur est publiée comme ignorance, jamais comme un
sens (règle 7) ; l'exposition établie passe par les sociétés de la table des acteurs.

Secteurs sans correspondance (absents, règle 8) : Finance (l'europium des billets ne fait pas des banques ses
utilisateurs), Pêche, Photographie, Stades, Stockage. Éclairage et Énergie solaire concentrée : validés par l'auteur le
08/11/2026 (addendum 98).
"""

from typing import Dict, Set, Tuple

IT, IND, CD, MAT = 'Information Technology', 'Industrials', 'Consumer Discretionary', 'Materials'
ENE, UTI, HC, COM, CS = 'Energy', 'Utilities', 'Health Care', 'Communication', 'Consumer Staples'

CHAIN_SECTOR_GICS: Dict[str, Tuple[str, ...]] = {
    # Technologies de l'information
    'Semi-conducteurs': (IT,), 'Photolithographie': (IT,), 'Electronique': (IT,), 'Ecrans': (IT,), 'LED': (IT,),
    'IA': (IT,), 'Datacenters': (IT,), 'Photovoltaique': (IT,), 'Optique': (IT,),
    'Internet': (IT,),                     # germanium des fibres optiques : équipement, pas services
    # Cellules (étiquette de leurs fabricants), installations, producteurs d'électricité solaire
    'Energie solaire': (IT, IND, UTI),
    'Energie solaire concentree': (IT, IND, UTI),     # cellules multi-jonctions au germanium : même lecture
    # Industrie
    'Aeronautique': (IND,), 'Defense': (IND,), 'Defense (vision nocturne)': (IND,), 'Munitions non-toxiques': (IND,),
    'Spatial': (IND,), 'Eoliennes': (IND,), 'Eoliennes offshore': (IND,), 'Infrastructure electrique': (IND,),
    'Smart grid': (IND,), 'Stockage energie': (IND,), 'Turbines': (IND,), 'Robotique': (IND,), 'Soudage': (IND,),
    'Industrie': (IND,), 'Construction': (IND,), 'Climatisation': (IND,), 'Plomberie': (IND,), 'Securite': (IND,),
    'Securite incendie': (IND,),
    'Eclairage': (IND,),                  # lampes et luminaires (luminophores) : équipement électrique ; les LED à part
    # Consommation discrétionnaire
    'Automobile': (CD,), 'Vehicules electriques': (CD,), 'Vehicules hybrides': (CD,),
    'Electronique grand public': (CD,), 'Textile': (CD,), 'Sport': (CD,),
    # Matériaux
    'Chimie': (MAT,), 'Siderurgie': (MAT,), 'Metallurgie': (MAT,), 'Aluminium': (MAT,), 'Mines': (MAT,),
    # Énergie ; le nucléaire : le combustible et les centrales, liés (et liés au militaire, par les mêmes États)
    'Petrochimie': (ENE,), 'Pipeline': (ENE,), 'Nucleaire': (ENE, UTI),
    # Services aux collectivités
    'Energie': (UTI,), 'Hydrogene': (UTI,), 'Dessalement': (UTI,),
    # Santé ; communication ; consommation de base
    'Medical': (HC,), 'Sante': (HC,), 'Pharma': (HC,),
    'Telecom': (COM,), 'Telecom 5G': (COM,),
    'Cosmetique': (CS,),
}

# Libellés allemands du fichier d'iShares Core DAX (EXS1) → libellés anglais des autres fichiers
GERMAN_SECTORS = {
    'IT': IT, 'Industrie': IND, 'Zyklische Konsumgüter': CD, 'Nichtzyklische Konsumgüter': CS, 'Materialien': MAT,
    'Energie': ENE, 'Versorger': UTI, 'Gesundheitsversorgung': HC, 'Kommunikation': COM, 'Finanzwesen': 'Financials',
    'Immobilien': 'Real Estate',
}

# Classification de Hang Seng (HSICS, fiche mensuelle du Hang Seng Index) → libellés GICS des autres fichiers
# (correspondance validée par l'auteur le 08/11/2026, addendum 101). L'étiquette du fournisseur est gardée (Tencent :
# « Information Technology » chez Hang Seng). « Properties & Construction » : les foncières de la fiche (Real Estate,
# aucune chaîne) ; une entreprise de construction y serait mal classée. « Conglomerates » : sans équivalent, absent.
HSICS_SECTORS = {
    'Financials': 'Financials', 'Information Technology': IT, 'Consumer Discretionary': CD, 'Consumer Staples': CS,
    'Healthcare': HC, 'Telecommunications': COM, 'Energy': ENE, 'Materials': MAT, 'Industrials': IND, 'Utilities': UTI,
    'Properties & Construction': 'Real Estate', 'Conglomerates': None,
}


def material_gics(material: str) -> Set[str]:
    """Secteurs GICS où un matériau entre, par ses chaînes d'usage ; vide si aucune chaîne n'a de correspondance."""
    from Flask.fluxStrategiques.materials.dependency_chains import DEPENDENCY_CHAINS
    chains = (DEPENDENCY_CHAINS.get(material) or {}).get('chains') or []
    return {g for ch in chains for s in ch.get('sectors') or [] for g in CHAIN_SECTOR_GICS.get(s, ())}
