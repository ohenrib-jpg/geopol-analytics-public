"""
Flask/modules/weak_signals/registry.py
Registre des mesures et des sujets. Une mesure = un identifiant, un panneau, une lignée de données (pour la règle d'indépendance
de la corroboration), l'unité, le traitement avant l'écart (log d'un comptage), et sa RÉSOLUTION (`floor_abs`) : le plus petit
écart qui a un sens, faute de quoi une série quasi constante fabriquerait des écarts géants.

Sujets : `type:identifiant` (`zone:ormuz`, `system:lsi`, `sector:energie`…). L'identifiant est en minuscules ASCII, tirets.
"""

import re
import unicodedata
from dataclasses import dataclass
from typing import Callable, Dict, Optional, Tuple

from Flask.modules.weak_signals import stats

SUBJECT_TYPES = ('country', 'pair', 'zone', 'material', 'asset', 'theme', 'sector', 'system', 'port')
PANELS = ('relations', 'media', 'field', 'flows', 'markets', 'system')
TRANSFORMS: Dict[Optional[str], Callable] = {None: None, 'log1p': stats.log1p_count}
_SUBJECT = re.compile(r'^(' + '|'.join(SUBJECT_TYPES) + r'):[a-z0-9][a-z0-9._-]*$')


def slug(text: str) -> str:
    """Identifiant ASCII en minuscules : « Cap de Bonne-Espérance » -> « cap-de-bonne-esperance », « Øresund » -> « oresund »."""
    text = (text or '').replace('Ø', 'O').replace('ø', 'o').replace('Æ', 'AE').replace('æ', 'ae')
    ascii_text = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode()
    return re.sub(r'[^a-z0-9._]+', '-', ascii_text.lower()).strip('-')


def subject(kind: str, ident: str) -> str:
    out = f'{kind}:{slug(ident)}'
    if not _SUBJECT.match(out):
        raise ValueError(f'sujet invalide : {kind!r}, {ident!r}')
    return out


def valid_subject(value: str) -> bool:
    return bool(isinstance(value, str) and _SUBJECT.match(value))


# Unités : un code par unité (traduit dans static/i18n/*.json, signals.units.<code>) ; le texte français sert de repli.
UNITS_FR: Dict[str, str] = {
    'points_100': 'points (0 à 100)', 'index_100': 'indice (0 à 100)', 'points_15': 'points (0 à 15)',
    'pp': 'points de pourcentage', 'vessels_day': 'navires par jour', 'nodes_day': 'nœuds par jour',
    'z_investo': 'points de z Investo', 'acts_day': 'actes par jour ouvré',
    'tone_diff': 'écart de parts (−1 à 1)', 'share_pct': '% des articles analysés',
}

# Limites connues des mesures : un code par limite (traduit dans static/i18n/*.json, signals.limits.<code>), le texte français
# sert de repli et à la documentation.
LIMITS_FR: Dict[str, str] = {
    'derived': "Indice dérivé : il recombine d'autres mesures et ne confirme aucun autre signal.",
    'fixed_thresholds': "Seuils fixes dans le calcul d'origine de l'indice.",
    'lsi_dead_components': "Trois composantes sur neuf de l'indice sont mortes au 8 octobre 2026 : plancher structurel constant.",
    'dead_component': "Une composante morte reste constante : aucun écart n'est alors calculé.",
    'low_count': "Effectif faible aux petits passages (une dizaine de navires au Bosphore) : sous 20 navires par jour de médiane, "
                 "aucun écart n'est calculé.",
    'ais_coverage': "Couverture AIS et brouillage non maîtrisés.",
    'definition_versioned': "La définition du comptage est versionnée : un changement de définition coupe l'historique.",
    'one_value_per_day': "Une nouvelle valeur par jour au mieux (scènes optiques, nuages).",
    'mixed_port_sets': "L'indice mélange des ensembles de ports variables.",
    'pixel_ratio': "L'occupation est un ratio de pixels de quai, pas un débit.",
    'breadth_horizon': "Rendement sur 1 jour ou 5 jours selon la source (à vérifier).",
    'not_zscore': "Ce n'est pas un z-score : le calcul d'origine n'a pas d'écart-type de référence.",
    'magnitude_only': "Valeur en grandeur seulement : le signe est perdu en amont.",
    'social_includes_media': "« Réseaux sociaux » inclut des médias et des think-tanks.",
    'validation_condition': "La condition de validation des événements n'est jamais satisfaite : un seul segment (partie 22.9).",
    'fixed_divisor': "Diviseur fixe de 20 dans le calcul d'origine, sans écart-type réel.",
    'three_day_window': "Fenêtre de 3 jours ; secteurs repérés par mots-clés.",
    'no_text_no_value': "Aucune valeur les jours où la presse ou les réseaux n'ont aucun texte du secteur.",
    'omega_nodes': "Les nœuds de médias (identifiants par position) sont exclus ; les nœuds de marché n'existent qu'aux niveaux "
                   "HIGH et CRITICAL.",
    'business_days': "Série des jours ouvrés seulement : les actes d'un samedi ou d'un dimanche sont comptés le lundi.",
    'sources_start': "Les sources de mesures n'ont pas toutes la même date de début : la série commence le jour où la dernière est "
                     "en place, et l'ajout d'une nouvelle source change son niveau.",
    'collector_outage': "Une source qui ne répond pas fait baisser le compte : un jour sans acte et un jour sans relevé ne se "
                        "distinguent pas.",
    'press_corpus': "Le corpus est celui des flux RSS configurés (40 % des flux activés n'ont rien produit en sept jours, le volume a "
                    "baissé de 28 % depuis le 10 septembre) : la mesure décrit ce corpus, pas la presse mondiale.",
    'keyword_themes': "Les thèmes sont posés par mots-clés pondérés (confiance d'au moins 0,5) : un article peut porter plusieurs "
                      "thèmes, et un thème n'est pas un sujet.",
    'themes_since_august': "L'étiquetage par thèmes date du 19 août 2026 : la série commence à cette date, et un jour où il n'a pas "
                           "tourné n'est jamais comblé.",
    'overlapping_windows': "Fenêtre glissante de 3 jours : deux relevés consécutifs partagent deux jours sur trois, donc la "
                           "persistance « actif » compte des relevés qui ne sont pas indépendants.",
    'original_tone': "Ton d'origine de RoBERTa (positif, négatif, neutres), avant l'harmonisation par grappes d'articles ; les "
                     "articles sans analyse sont exclus.",
    'small_windows': "Quelques dizaines d'articles par fenêtre pour les thèmes peu fréquents : un article de plus ou de moins "
                     "déplace sensiblement la valeur.",
    'title_keywords': "Secteurs repérés par des mots-clés dans le seul titre, en mots entiers (table du Facteur Z de "
                      "l'Investo-Meter) : un article peut compter pour plusieurs secteurs, et un mot-clé n'est pas un sujet.",
}


@dataclass(frozen=True)
class Metric:
    id: str
    panel: str
    lineage: Tuple[str, ...]
    unit_key: str                           # code de UNITS_FR
    label: str                              # libellé français provisoire (les clés i18n arrivent avec l'onglet)
    method: str                             # une phrase de méthode
    limits: Tuple[str, ...] = ()            # codes de LIMITS_FR
    derived: bool = False                   # recombine d'autres signaux : affiché, jamais compté comme confirmation
    transform: Optional[str] = None
    floor_abs: float = 0.0
    floor_rel: float = stats.FLOOR_REL_DEFAULT
    window_days: int = 28
    min_n: int = 14
    min_level: Optional[float] = None
    detect: bool = True
    # Compte qui s'accumule dans la journée (addendum 130) : celui du jour en cours est une BORNE BASSE du compte du jour.
    # Une hausse déjà atteinte est acquise ; une baisse n'apprend rien avant la fin de la journée.
    lower_bound_today: bool = False

    @property
    def unit(self) -> str:
        return UNITS_FR[self.unit_key]

    @property
    def i18n_key(self) -> str:
        """Clé de traduction : le moteur d'i18n coupe les clés sur les points, l'identifiant n'en porte donc pas (`log_ais_transit`)."""
        return self.id.replace('.', '_')

    @property
    def family(self) -> str:
        return 'derived' if self.derived else '+'.join(self.lineage)

    def detect_kwargs(self) -> dict:
        return {'window_days': self.window_days, 'min_n': self.min_n, 'transform': TRANSFORMS[self.transform],
                'floor_rel': self.floor_rel, 'floor_abs': self.floor_abs, 'min_level': self.min_level}


def _composite(mid, label, unit='points_100'):
    return Metric(mid, 'markets', (), unit, label,
                  "Valeur quotidienne d'un indice composite du Quant-Lab, écart robuste à sa propre médiane sur 28 jours.",
                  ('derived', 'fixed_thresholds'), derived=True, floor_abs=1.0)


METRICS: Tuple[Metric, ...] = (
    Metric('log.ais_transit', 'flows', ('ais',), 'vessels_day', 'Transit maritime par passage (AIS)',
           'Médiane des relevés du jour du nombre de navires dans la zone de comptage, log(1+x), écart robuste sur 28 jours.',
           ('low_count', 'ais_coverage', 'definition_versioned'),
           transform='log1p', floor_abs=0.05, min_level=20),
    Metric('log.ais_transit_merchant', 'flows', ('ais',), 'vessels_day', 'Transit marchand par passage (AIS)',
           'Médiane des relevés du jour du nombre de cargos et de pétroliers en route dans la zone de comptage, '
           'log(1+x), écart robuste sur 28 jours.',
           ('low_count', 'ais_coverage', 'definition_versioned'),
           transform='log1p', floor_abs=0.05, min_level=20),
    Metric('log.lsi_score', 'flows', (), 'points_100', 'Indice de stress logistique',
           "Score quotidien de l'indice de stress logistique, écart robuste sur 28 jours.",
           ('derived', 'lsi_dead_components'), derived=True, floor_abs=1.0),
    Metric('log.lsi_component', 'flows', (), 'points_100', "Composante de l'indice de stress logistique",
           "Score quotidien d'une composante de l'indice, écart robuste sur 28 jours.",
           ('derived', 'dead_component'), derived=True, floor_abs=1.0),
    Metric('log.port_activity', 'flows', ('optical',), 'index_100', "Activité portuaire par satellite",
           "Indice quotidien d'occupation des quais (mondial ou régional), écart robuste sur 28 jours.",
           ('one_value_per_day', 'mixed_port_sets', 'pixel_ratio'), floor_abs=1.0),
    Metric('log.port_berth_occupancy', 'flows', ('sar',), 'index_100', "Occupation des postes réels par radar",
           "Indice quotidien d'occupation des postes à quai déjà fréquentés (radar Sentinel-1, mondial ou régional), "
           "écart robuste sur 28 jours.",
           ('mixed_port_sets', 'pixel_ratio', 'definition_versioned'), floor_abs=1.0),
    Metric('log.port_berths_checked', 'flows', ('sar',), 'index_100',
           "Occupation des postes réels par radar, masques contrôlés",
           "Indice quotidien d'occupation des postes à quai déjà fréquentés (radar Sentinel-1, mondial ou régional), "
           "sur des masques d'eau construits avec le proche infrarouge et contrôlés contre WorldCover, écart robuste sur "
           "28 jours.",
           ('mixed_port_sets', 'pixel_ratio', 'definition_versioned'), floor_abs=1.0),
    Metric('mkt.breadth_sp_div', 'markets', ('prices',), 'pp', 'Largeur de marché : S&P 500 moins S&P équipondéré',
           'Écart de rendement entre l\'indice pondéré par les capitalisations et son équivalent équipondéré, écart robuste sur 28 jours.',
           ('breadth_horizon',), floor_abs=0.1),
    Metric('mkt.breadth_ndx_div', 'markets', ('prices',), 'pp', 'Largeur de marché : Nasdaq 100 moins Nasdaq composite',
           "Écart de rendement entre Nasdaq 100 et Nasdaq composite, écart robuste sur 28 jours.", (), floor_abs=0.1),
    _composite('mkt.cascade_index', 'Indice de cascade (CCI)'),
    _composite('mkt.carry_trade_index', 'Indice de carry trade (CPI)'),
    _composite('mkt.correlation_regime', 'Régime des corrélations inter-classes'),
    _composite('mkt.regime_score', 'Score composite du régime de marché'),
    _composite('mkt.bond_equity_divergence', 'Divergence obligations / actions'),
    _composite('mkt.refuge_flow_index', 'Indice des flux vers les valeurs refuges'),
    _composite('mkt.concentration_index', 'Indice de concentration des indices boursiers'),
    Metric('soc.fz_global', 'media', ('rss', 'social'), 'points_15', 'Écart presse / réseaux sociaux (Facteur Z global)',
           'Dernière valeur du jour du Facteur Z global, écart robuste sur 28 jours.',
           ('not_zscore', 'magnitude_only', 'social_includes_media', 'validation_condition'), floor_abs=0.1),
    Metric('soc.fz_sector', 'media', ('rss', 'social'), 'z_investo', 'Écart presse / réseaux par secteur (Investo)',
           'Dernière valeur du jour du z sectoriel signé (réseaux moins presse), écart robuste sur 28 jours.',
           ('fixed_divisor', 'three_day_window', 'no_text_no_value', 'social_includes_media'), floor_abs=0.1),
    Metric('rel.measures_rhythm', 'relations', ('state_measures',), 'acts_day', "Rythme des mesures d'État (sanctions, commerce)",
           "Nombre d'actes distincts datés du jour ouvré, par couche (sanctions ou mesures commerciales) et toutes sources de "
           "mesures confondues, écart robuste sur les 28 jours qui précèdent.",
           ('business_days', 'sources_start', 'collector_outage'), floor_abs=1.0, lower_bound_today=True),
    Metric('med.tone', 'media', ('rss',), 'tone_diff', 'Ton de la presse par thème',
           "Part d'articles positifs moins part d'articles négatifs parmi les articles du thème analysés par RoBERTa (classes "
           "d'origine), sur le jour ou sur 3 jours glissants selon le volume du thème, écart robuste sur 28 jours.",
           ('press_corpus', 'keyword_themes', 'themes_since_august', 'original_tone', 'small_windows', 'overlapping_windows'),
           floor_abs=0.02),
    Metric('med.theme_share', 'media', ('rss',), 'share_pct', "Part d'un thème dans la presse analysée",
           "Part des articles analysés par RoBERTa qui portent le thème, sur le jour ou sur 3 jours glissants selon le volume du "
           "thème, écart robuste sur 28 jours ; une part et non un compte, donc insensible au volume global de presse.",
           ('press_corpus', 'keyword_themes', 'themes_since_august', 'overlapping_windows'), floor_abs=0.005),
    # Part d'un secteur de l'Investo-Meter dans la presse (décision de l'auteur du 29/11/2026, addendum 128) : le panneau
    # « Signaux faibles · par secteur » de l'Investo-Meter lit cette mesure
    Metric('med.sector_share', 'media', ('rss',), 'share_pct', "Part d'un secteur dans la presse analysée",
           "Part des articles analysés par RoBERTa dont le titre porte un mot-clé du secteur (table du Facteur Z de "
           "l'Investo-Meter, mots entiers), sur le jour ou sur 3 jours glissants selon le volume du secteur, écart robuste "
           "sur 28 jours ; une part et non un compte, donc insensible au volume global de presse.",
           ('press_corpus', 'title_keywords', 'overlapping_windows'), floor_abs=0.005),
    Metric('sys.omega_new_nodes', 'system', (), 'nodes_day', "Nouveaux nœuds du graphe OMEGA",
           'Nombre de nœuds apparus dans la journée (identifiants stables, hors amorçage), log(1+x), écart robuste sur 28 jours.',
           ('derived', 'omega_nodes'), derived=True, transform='log1p', floor_abs=0.35, lower_bound_today=True),
)

BY_ID: Dict[str, Metric] = {m.id: m for m in METRICS}
