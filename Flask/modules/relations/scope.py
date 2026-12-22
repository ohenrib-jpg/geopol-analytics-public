"""
Flask/modules/relations/scope.py
Périmètre de la lecture GDELT (relations bilatérales) : les pays-clés suivis, et la traduction des codes de pays de
GDELT (codes « CAMEO », proches de l'ISO alpha-3) en codes ISO alpha-2 du reste du système.

Pourquoi un périmètre : GDELT code des dizaines de milliers de couples de pays, presque tous trop rares pour qu'un écart
à leur historique ait un sens. On suit les couples dont les deux pays sont dans la liste ci-dessous (G20 + pays
émergents + théâtres de tension). Liste éditable : ajouter un code ISO alpha-2 suffit. Chaque jour agrégé porte la SIGNATURE du périmètre avec lequel il a été
calculé (`scope_signature`) ; un jour calculé avec un autre périmètre est relu par le rattrapage et, en attendant, ignoré
par le détecteur (sinon les couples du pays ajouté auraient un historique de zéros et feraient de fausses rafales).

Pièges de codage de GDELT (observés sur 48 h de fichiers réels, 7 octobre 2026) :
- des codes de région (EUR, AFR, WST, SEA, SAS, MEA…) figurent à la place d'un pays : jamais devinés, écartés ;
- TMP (Timor oriental) n'est pas un code ISO : vu 31 fois dans l'échantillon ;
- PSE (Palestine) : vu 3 741 fois ; GZA et WSB (Gaza, Cisjordanie), ainsi que ROM, ZAR et YUG (anciens codes de la
  Roumanie, du Congo-Kinshasa et de la Serbie), sont des codes CAMEO documentés mais NON vus dans l'échantillon : ajoutés
  par précaution, sans effet s'ils n'apparaissent pas.
"""

import hashlib
from typing import Iterable, Optional

from Flask.modules.game_theory.advisory_geo import ISO3_TO_ISO2

# Pays-clés (ISO alpha-2), par motif d'inclusion
KEY_COUNTRIES_BY_REASON = {
    'G20': ('AR', 'AU', 'BR', 'CA', 'CN', 'FR', 'DE', 'IN', 'ID', 'IT', 'JP', 'KR', 'MX', 'RU', 'SA', 'ZA', 'TR',
            'GB', 'US'),
    'Moyen-Orient': ('IR', 'IL', 'PS', 'IQ', 'SY', 'LB', 'JO', 'EG', 'AE', 'QA', 'YE'),
    'Asie du Sud et centrale': ('PK', 'AF', 'BD', 'KZ', 'UZ'),
    'Asie de l’Est et du Sud-Est': ('KP', 'TW', 'VN', 'TH', 'PH'),
    'Europe et voisinage': ('UA', 'BY', 'PL', 'ES', 'NL', 'CH', 'SE', 'NO', 'GR', 'HU', 'RS', 'RO', 'FI', 'AZ', 'AM'),
    'Afrique': ('NG', 'ET', 'KE', 'DZ', 'MA', 'LY', 'SD', 'CD'),
    'Amériques': ('VE', 'CU', 'CO'),
}

KEY_COUNTRIES = frozenset(c for group in KEY_COUNTRIES_BY_REASON.values() for c in group)

# Codes CAMEO qui ne se lisent pas comme un code ISO alpha-3
CAMEO_OVERRIDES = {'TMP': 'TL', 'ROM': 'RO', 'ZAR': 'CD', 'YUG': 'RS', 'SRB': 'RS', 'PSE': 'PS', 'GZA': 'PS',
                   'WSB': 'PS'}


def cameo_to_iso2(code: str) -> Optional[str]:
    """Code de pays d'un acteur GDELT -> ISO alpha-2 ; None pour une région, un groupe ou un code inconnu."""
    code = (code or '').strip().upper()
    if not code:
        return None
    return CAMEO_OVERRIDES.get(code) or ISO3_TO_ISO2.get(code)


# Familles de faits de GDELT (EventRootCode, 2 chiffres) : de la coopération au conflit matériel
# QuadClass : 1 coopération verbale, 2 coopération matérielle, 3 conflit verbal, 4 conflit matériel
QUAD_LABELS = {1: 'coopération verbale', 2: 'coopération matérielle', 3: 'conflit verbal', 4: 'conflit matériel'}

# Faits précis suivis en plus de la famille (EventBaseCode, 3 chiffres) : ce sont ceux qui annoncent un changement
# de relation (accords, coopération militaire, ruptures, sanctions) et non le bruit ordinaire des déclarations.
TRACKED_BASE_CODES = {
    '031': 'intention de coopérer (économie, armée, justice, renseignement)',
    '036': 'intention de rencontrer ou de négocier',
    '042': 'visite',
    '043': 'accueil d’une visite',
    '046': 'négociation',
    '057': 'signature d’un accord formel',
    '061': 'coopération économique',
    '062': 'coopération militaire',
    '064': 'partage de renseignement',
    '161': 'réduction des relations diplomatiques',
    '163': 'embargo, boycott ou sanctions',
    '164': 'arrêt des négociations',
    '166': 'expulsion ou retrait',
    '172': 'sanctions administratives',
}

MAX_LAG_DAYS = 2     # un événement dont la date est plus ancienne que l'ajout de plus de 2 jours est ignoré (1 % des lignes)


AGGREGATION_VERSION = 1      # à incrémenter si la façon d'agréger change (filtres, codes suivis) : les jours sont relus


def scope_signature(countries: Iterable[str] = None) -> str:
    """Empreinte courte du périmètre ET des règles d'agrégation : pays suivis, limite de date, codes de faits suivis,
    version d'agrégation. Deux jours comparables ont la même empreinte."""
    countries = KEY_COUNTRIES if countries is None else countries
    material = '|'.join([','.join(sorted(countries)), str(MAX_LAG_DAYS), ','.join(sorted(TRACKED_BASE_CODES)),
                         str(AGGREGATION_VERSION)])
    return hashlib.sha1(material.encode('utf-8')).hexdigest()[:12]      # nosec B324 : empreinte, pas de sécurité
