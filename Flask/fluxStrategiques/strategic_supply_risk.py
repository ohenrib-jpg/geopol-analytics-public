"""
Module d'analyse des risques d'approvisionnement en métaux stratégiques
Intégration GDELT + Métaux Stratégiques pour vision géopolitique globale

Séparation des tâches:
- Module Economique: Prix, valeurs, spéculation
- Module Flux Stratégiques: Risques approvisionnement, tensions géopolitiques

Scoring formula (validated):
R = 0.35 * refining_concentration + 0.25 * mining_concentration
  + 0.20 * geopolitical_risk + 0.20 * (1 - recycling_rate)
"""
import json
import logging
from pathlib import Path
from typing import Dict, List, Any, Optional
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)

# Legacy data (still used for some display routes)
STRATEGIC_METALS_DATA = Path(__file__).parent.parent / 'economic' / 'data' / 'strategic_metals_matrix.json'


def _get_dependency_chains():
    """Lazy-load dependency chains data"""
    try:
        from Flask.fluxStrategiques.materials.dependency_chains import (
            DEPENDENCY_CHAINS, compute_vulnerability_score,
            BOTTLENECK_A, BOTTLENECK_B, BOTTLENECK_C, BOTTLENECK_D,
        )
        return DEPENDENCY_CHAINS, compute_vulnerability_score
    except Exception as e:
        logger.warning(f"[SUPPLY_RISK] dependency_chains unavailable: {e}")
        return None, None


class StrategicSupplyRiskAnalyzer:
    """
    Analyseur de risques d'approvisionnement en métaux stratégiques
    Combine:
      - dependency_chains.py (21 materiaux, chaines 3-level, HHI mining/refining)
      - Données GDELT (événements géopolitiques)
      - Scores de vulnérabilité (formule 35/25/20/20)
    Fallback sur legacy strategic_metals_matrix.json si dependency_chains absent.
    """

    def __init__(self, gdelt_connector=None):
        self.gdelt = gdelt_connector
        self.dep_chains, self.compute_vuln = _get_dependency_chains()
        self.metals_data = self._load_metals_data()

    def _load_metals_data(self) -> Dict:
        """Charge les données des métaux stratégiques (legacy fallback)"""
        try:
            with open(STRATEGIC_METALS_DATA, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"[SUPPLY_RISK] Erreur chargement métaux: {e}")
            return {'metaux': {}}

    def get_supply_risk_dashboard(self) -> Dict[str, Any]:
        """
        Génère un dashboard complet des risques d'approvisionnement

        Returns:
            {
                'summary': {...},              # Vue d'ensemble
                'critical_metals': [...],      # Métaux critiques
                'geopolitical_tensions': [...], # Tensions actives
                'supply_chains': [...],         # Chaînes vulnérables
                'alerts': [...]                 # Alertes actives
            }
        """
        metaux = self.metals_data.get('metaux', {})

        # Build critical metals list — prefer dependency_chains
        critical_metals = []

        if self.dep_chains and self.compute_vuln:
            for code, dep_mat in self.dep_chains.items():
                vuln = self.compute_vuln(dep_mat)
                critical_metals.append({
                    'id': code,
                    'nom': code.capitalize(),
                    'symbol': dep_mat['symbol'],
                    'criticite': dep_mat['criticality_score'],
                    'risk_score': float(vuln),
                    'bottleneck_type': dep_mat['bottleneck_type'],
                    'is_byproduct': dep_mat['is_byproduct'],
                    'recycling_rate': dep_mat['recycling_rate'],
                    'mining_hhi': dep_mat['mining']['hhi'],
                    'refining_hhi': dep_mat['refining']['hhi'],
                    'principales_menaces': [t['event'] for t in dep_mat.get('tensions', [])],
                    'regions_a_risque': list(dep_mat['mining']['top_producers'].keys())[:3],
                })
        else:
            for metal_id, metal_data in metaux.items():
                if metal_data.get('criticite') in ['tres_elevee', 'extreme']:
                    risk_score = self._calculate_supply_risk_score(metal_id, metal_data)
                    critical_metals.append({
                        'id': metal_id,
                        'nom': metal_data.get('nom'),
                        'criticite': metal_data.get('criticite'),
                        'risk_score': risk_score,
                        'principales_menaces': self._identify_threats(metal_data),
                        'regions_a_risque': self._extract_risky_regions(metal_data)
                    })

        # Vue d'ensemble
        high_risk_count = sum(1 for m in critical_metals if m['risk_score'] >= 80)
        summary = {
            'total_metals': len(critical_metals) if self.dep_chains else len(metaux),
            'critical_count': high_risk_count,
            'high_risk_chains': sum(1 for m in critical_metals if m['risk_score'] >= 85),
            'active_alerts': 0,
            'scoring_formula': '35/25/20/20' if self.dep_chains else '30/30/20/20 (legacy)',
            'timestamp': datetime.now().isoformat()
        }

        # Trier par score de risque décroissant
        critical_metals.sort(key=lambda x: x['risk_score'], reverse=True)

        # Tensions géopolitiques actives (via GDELT si disponible)
        geopolitical_tensions = self._analyze_geopolitical_tensions(critical_metals)

        # Chaînes d'approvisionnement vulnérables
        supply_chains = self._analyze_supply_chains(metaux)

        # Alertes actives
        alerts = self._generate_supply_alerts(critical_metals, geopolitical_tensions)

        return {
            'success': True,
            'summary': summary,
            'critical_metals': critical_metals,
            'geopolitical_tensions': geopolitical_tensions,
            'supply_chains': supply_chains,
            'alerts': alerts,
            'generated_at': datetime.now().isoformat()
        }

    def _calculate_supply_risk_score(self, metal_id: str, metal_data: Dict) -> float:
        """
        Calcule un score composite de risque d'approvisionnement (0-100)

        Nouvelle formule (35/25/20/20):
          R = 0.35 * refining_HHI + 0.25 * mining_HHI
            + 0.20 * geopolitical_risk + 0.20 * (1 - recycling_rate)

        Utilise dependency_chains.py si disponible, sinon fallback legacy.
        """
        # Try dependency_chains first (21 materials, HHI data)
        if self.dep_chains and self.compute_vuln:
            dep_mat = self.dep_chains.get(metal_id.upper())
            if dep_mat:
                return float(self.compute_vuln(dep_mat))

        # Legacy fallback (strategic_metals_matrix.json)
        score = 0.0
        concentration = metal_data.get('production_mondiale', {}).get('concentration', '')
        concentration_points = {
            'extreme': 30, 'tres_elevee': 25, 'elevee': 20, 'moderee': 10
        }
        score += concentration_points.get(concentration, 0)

        geo_niveau = metal_data.get('risques_geopolitiques', {}).get('niveau', '')
        geo_points = {
            'extreme': 30, 'tres_eleve': 25, 'eleve': 20, 'moyen_eleve': 15, 'moyen': 10
        }
        score += geo_points.get(geo_niveau, 0)

        substitut_niveau = metal_data.get('substituabilite', {}).get('niveau', '')
        substitut_points = {
            'tres_faible': 20, 'faible': 15, 'moyenne': 10, 'elevee': 5
        }
        score += substitut_points.get(substitut_niveau, 0)

        criticite = metal_data.get('criticite', '')
        demande_points = {'tres_elevee': 20, 'elevee': 15, 'moyenne': 10}
        score += demande_points.get(criticite, 0)

        return min(100.0, score)

    def _identify_threats(self, metal_data: Dict) -> List[str]:
        """Identifie les principales menaces pour un métal"""
        threats = []

        # Facteurs géopolitiques
        geo_facteurs = metal_data.get('risques_geopolitiques', {}).get('facteurs', [])
        if geo_facteurs:
            threats.extend(geo_facteurs[:3])  # Top 3

        # Concentration de production
        production = metal_data.get('production_mondiale', {})
        if production.get('concentration') in ['extreme', 'tres_elevee']:
            # Identifier le producteur dominant
            producteurs = production.get('principaux_producteurs', {})
            if producteurs:
                top_producer = max(producteurs.items(), key=lambda x: x[1].get('pourcentage', 0))
                country, data = top_producer
                threats.append(f"Dépendance {country.upper()} ({data.get('pourcentage')}% production)")

        return threats[:5]  # Maximum 5 menaces

    def _extract_risky_regions(self, metal_data: Dict) -> List[Dict]:
        """Extrait les régions à risque pour un métal"""
        regions = []

        producteurs = metal_data.get('production_mondiale', {}).get('principaux_producteurs', {})
        for country, data in producteurs.items():
            risque_pays = data.get('risque', 'inconnu')
            if risque_pays in ['tres_eleve', 'eleve']:
                regions.append({
                    'pays': country,
                    'pourcentage_production': data.get('pourcentage'),
                    'niveau_risque': risque_pays,
                    'reserves': data.get('reserves', 'inconnues')
                })

        return regions

    def _analyze_geopolitical_tensions(self, critical_metals: List[Dict]) -> List[Dict]:
        """
        Analyse les tensions géopolitiques affectant les métaux critiques

        Returns:
            Liste de tensions avec impact estimé
        """
        tensions = []

        # Tensions geopolitiques de reference statique (REFERENTIEL)
        # Tensions structurelles connues publiquement — PAS issues d'une requete live.
        # source='referentiel_statique', donnees_reelles=False
        known_tensions = [
            {
                'zone': 'Chine - USA',
                'type': 'Guerre commerciale',
                'metaux_impactes': ['terres_rares', 'graphite', 'lithium'],
                'severite': 'elevee',
                'date_debut': '2023-12-01',
                'description': 'Restrictions chinoises sur exportations terres rares et graphite',
                'source': 'referentiel_statique', 'donnees_reelles': False
            },
            {
                'zone': 'RDC (République Démocratique du Congo)',
                'type': 'Instabilité politique',
                'metaux_impactes': ['cobalt', 'cuivre'],
                'severite': 'tres_elevee',
                'date_debut': '2020-01-01',
                'description': 'Conflits armés et travail des enfants dans les mines',
                'source': 'referentiel_statique', 'donnees_reelles': False
            },
            {
                'zone': 'Russie - Europe/USA',
                'type': 'Sanctions internationales',
                'metaux_impactes': ['nickel', 'palladium'],
                'severite': 'elevee',
                'date_debut': '2022-02-24',
                'description': 'Sanctions suite à l\'invasion de l\'Ukraine',
                'source': 'referentiel_statique', 'donnees_reelles': False
            },
            {
                'zone': 'Triangle du Lithium (Chili, Argentine, Bolivie)',
                'type': 'Instabilité réglementaire',
                'metaux_impactes': ['lithium'],
                'severite': 'moyenne',
                'date_debut': '2023-01-01',
                'description': 'Nationalisations et changements politiques',
                'source': 'referentiel_statique', 'donnees_reelles': False
            }
        ]

        # Enrichir avec données GDELT si disponible
        if self.gdelt:
            # À implémenter: requêtes GDELT sur zones critiques
            pass

        return known_tensions

    def _analyze_supply_chains(self, metaux: Dict) -> List[Dict]:
        """Analyse les chaînes d'approvisionnement vulnérables — dynamique si dependency_chains dispo"""

        # Dynamic: build from dependency_chains sectors
        if self.dep_chains and self.compute_vuln:
            from Flask.fluxStrategiques.materials.dependency_chains import get_all_sectors, get_materials_by_sector
            sectors = get_all_sectors()
            chains = []
            for sector in sectors:
                mats = get_materials_by_sector(sector)
                if not mats:
                    continue
                avg_crit = sum(m['criticality'] for m in mats) / len(mats)
                if avg_crit < 50:
                    continue
                top_mat_codes = [m['code'] for m in mats[:5]]
                blocages = []
                for m in mats[:3]:
                    dep = self.dep_chains.get(m['code'])
                    if dep:
                        top_refiner = max(dep['refining']['top_refiners'].items(), key=lambda x: x[1])
                        blocages.append(f"{m['code']} raffinage ({top_refiner[0]} {top_refiner[1]}%)")
                chains.append({
                    'nom': sector,
                    'metaux_critiques': top_mat_codes,
                    'vulnerabilite': 'tres_elevee' if avg_crit >= 80 else 'elevee' if avg_crit >= 60 else 'moyenne',
                    'points_de_blocage': blocages,
                    'secteurs_impactes': [sector],
                    'score_risque': round(avg_crit),
                    'materials_count': len(mats),
                })
            chains.sort(key=lambda x: x['score_risque'], reverse=True)
            return chains[:15]

        # FALLBACK LEGACY — chaines hardcodees (dependency_chains.py indisponible)
        # Estimations de reference, non issues d'un calcul dynamique.
        # source='referentiel_statique_legacy', donnees_reelles=False
        critical_chains = [
            {
                'nom': 'Batteries Véhicules Électriques',
                'metaux_critiques': ['lithium', 'cobalt', 'nickel', 'graphite'],
                'vulnerabilite': 'tres_elevee',
                'points_de_blocage': [
                    'Raffinage lithium (Chine 60%)',
                    'Production cobalt (RDC 70%)',
                    'Graphite sphérique (Chine 90%)'
                ],
                'secteurs_impactes': ['Automobile', 'Stockage énergie'],
                'score_risque': 85,
                'source': 'referentiel_statique_legacy', 'donnees_reelles': False
            },
            {
                'nom': 'Éoliennes Offshore',
                'metaux_critiques': ['terres_rares', 'cuivre'],
                'vulnerabilite': 'elevee',
                'points_de_blocage': [
                    'Terres rares pour aimants (Chine 90% raffinage)',
                    'Cuivre haute pureté'
                ],
                'secteurs_impactes': ['Énergie renouvelable'],
                'score_risque': 75,
                'source': 'referentiel_statique_legacy', 'donnees_reelles': False
            },
            {
                'nom': 'Semiconducteurs',
                'metaux_critiques': ['cuivre', 'terres_rares'],
                'vulnerabilite': 'elevee',
                'points_de_blocage': [
                    'Cuivre ultra-pur (Taiwan, Corée)',
                    'Terres rares pour polissage'
                ],
                'secteurs_impactes': ['Électronique', 'Défense'],
                'score_risque': 80,
                'source': 'referentiel_statique_legacy', 'donnees_reelles': False
            },
            {
                'nom': 'Aéronautique Haute Performance',
                'metaux_critiques': ['nickel', 'cobalt', 'terres_rares'],
                'vulnerabilite': 'elevee',
                'points_de_blocage': [
                    'Superalliages nickel-cobalt',
                    'Terres rares pour turbines'
                ],
                'secteurs_impactes': ['Aéronautique', 'Défense'],
                'score_risque': 70,
                'source': 'referentiel_statique_legacy', 'donnees_reelles': False
            }
        ]
        for chain in critical_chains:
            chain['metaux_details'] = []
            for metal_id in chain['metaux_critiques']:
                if metal_id in metaux:
                    metal = metaux[metal_id]
                    chain['metaux_details'].append({
                        'id': metal_id,
                        'nom': metal.get('nom'),
                        'criticite': metal.get('criticite'),
                        'concentration_prod': metal.get('production_mondiale', {}).get('concentration')
                    })
        critical_chains.sort(key=lambda x: x['score_risque'], reverse=True)
        return critical_chains

    def _generate_supply_alerts(
        self,
        critical_metals: List[Dict],
        tensions: List[Dict]
    ) -> List[Dict]:
        """Génère des alertes d'approvisionnement actives"""
        alerts = []

        # Alertes critiques basées sur score de risque
        for metal in critical_metals:
            if metal['risk_score'] >= 80:
                alerts.append({
                    'type': 'CRITIQUE',
                    'metal': metal['nom'],
                    'message': f"Risque d'approvisionnement très élevé ({metal['risk_score']:.0f}/100)",
                    'recommandations': [
                        'Diversifier sources d\'approvisionnement',
                        'Constituer stocks stratégiques',
                        'Développer alternatives technologiques'
                    ],
                    'severite': 'critique',
                    'timestamp': datetime.now().isoformat()
                })

        # Alertes géopolitiques
        for tension in tensions:
            if tension['severite'] in ['tres_elevee', 'elevee']:
                metaux_concernes = ', '.join([
                    m.capitalize() for m in tension['metaux_impactes']
                ])
                alerts.append({
                    'type': 'GEOPOLITIQUE',
                    'zone': tension['zone'],
                    'message': f"{tension['type']}: {tension['description']}",
                    'metaux_impactes': metaux_concernes,
                    'severite': tension['severite'],
                    'timestamp': datetime.now().isoformat()
                })

        return alerts

    def get_metal_supply_risk(self, metal_id: str) -> Dict[str, Any]:
        """
        Analyse détaillée du risque d'approvisionnement pour un métal spécifique

        Args:
            metal_id: Identifiant du métal (lithium, cobalt, etc.)

        Returns:
            Analyse complète du risque
        """
        metaux = self.metals_data.get('metaux', {})
        metal_data = metaux.get(metal_id)

        if not metal_data:
            return {
                'success': False,
                'error': f'Métal {metal_id} non trouvé'
            }

        # Score de risque
        risk_score = self._calculate_supply_risk_score(metal_id, metal_data)

        # Menaces identifiées
        threats = self._identify_threats(metal_data)

        # Régions à risque
        risky_regions = self._extract_risky_regions(metal_data)

        # Événements GDELT récents (si disponible)
        gdelt_events = []
        if self.gdelt:
            # À implémenter: requête GDELT pour le métal
            pass

        return {
            'success': True,
            'metal_id': metal_id,
            'metal_nom': metal_data.get('nom'),
            'risk_analysis': {
                'overall_score': risk_score,
                'level': (
                    'CRITIQUE' if risk_score >= 80 else
                    'ÉLEVÉ' if risk_score >= 60 else
                    'MOYEN' if risk_score >= 40 else
                    'FAIBLE'
                ),
                'threats': threats,
                'risky_regions': risky_regions,
                'gdelt_events': gdelt_events
            },
            'production_data': metal_data.get('production_mondiale', {}),
            'geopolitical_risks': metal_data.get('risques_geopolitiques', {}),
            'substitutes': metal_data.get('substituabilite', {}),
            'generated_at': datetime.now().isoformat()
        }
