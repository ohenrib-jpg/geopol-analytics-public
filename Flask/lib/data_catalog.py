"""
Catalogue commun des sources Redis (S3b, 15 octobre 2026).

Trois lecteurs lisaient les mêmes clés chacun à sa façon : le contrat de cache du Trade-Bot (35 clés), le pont de la
théorie des jeux (`GameDataBridge`) et le collecteur d'OMEGA. Chacun avait ses noms et ses valeurs de repli ; c'est ainsi
que trois clés sans écrivain (`facteur_z:latest`, `lsi:current`, `market:tickers:latest`) ont nourri des scénarios de
valeurs par défaut sans que personne le voie.

Chaque source déclare ici la tâche (le fichier) qui l'écrit, sa forme, sa fraîcheur attendue et ses lecteurs. Un test
statique (`Flask/modules/game_theory/tests/test_data_catalog.py`) vérifie que toute clé lue par ces modules est
déclarée et qu'un écrivain existe dans le code : plus de clé morte silencieuse.

Toute lecture rend une enveloppe (`CacheEnvelope`, celle du contrat de cache du Trade-Bot, conservée) qui dit d'où vient
la valeur et quel âge elle a :
- `measured` : présente et plus récente que sa fraîcheur attendue ;
- `carried`  : présente mais plus ancienne (clé non expirée, ou mémoire de second niveau SQLite) ; la valeur est
  utilisable, son âge est connu et publié ;
- `absent`   : absente ou illisible. Une entrée absente ne produit aucune preuve : jamais de valeur par défaut déguisée.
"""

import json
import logging
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, Dict, Optional, Tuple

logger = logging.getLogger(__name__)

MEASURED, CARRIED, ABSENT, UNKNOWN = 'measured', 'carried', 'absent', 'unknown'
STATUS_WEIGHT = {MEASURED: 1.0, CARRIED: 0.5, ABSENT: 0.0, UNKNOWN: 0.0}

# Lecteurs (noms courts utilisés dans `readers`)
TRADEBOT, GAME_THEORY, OMEGA, EDITORIAL = 'tradebot', 'game_theory', 'omega_collector', 'editorial'

# I-1 : l'Investo-Meter date et versionne chaque écriture dans ce hash ({clé: {computed_at, version, ttl}})
INVESTO_STAMPS_KEY = 'investo:stamps'


@dataclass(frozen=True)
class Source:
    """Une clé Redis, son écrivain et son contrat de fraîcheur."""
    writer: str                       # fichier qui écrit la clé, depuis la racine du dépôt
    max_age_s: int                    # fraîcheur attendue : au-delà, la valeur est « reportée »
    unit: str = ''                    # forme ou unité de la valeur
    readers: Tuple[str, ...] = ()
    critical: bool = False            # Trade-Bot : périmée → dossier marqué « dégradé »
    fields: Optional[dict] = None     # nom -> type attendu (validation du contrat du Trade-Bot)
    contract: bool = False            # fait partie du contrat de cache du Trade-Bot (CACHE_CONTRACTS)
    stamped: bool = False             # âge lu dans investo:stamps (Investo-Meter, I-1)
    note: str = ''
    version: int = 1


_TB, _GT, _OM, _ED = (TRADEBOT,), (GAME_THEORY,), (OMEGA,), (EDITORIAL,)
_SCHED = 'Flask/tasks/scheduled_tasks.py'
_SEC = 'Flask/tasks/security_tasks.py'
_ORACLE = 'Flask/tasks/oracle_tasks.py'
_PATTERN = 'Flask/tasks/pattern_tasks.py'
_INVESTO = 'Flask/modules/investo_meter/service.py'

SOURCES: Dict[str, Source] = {
    # ── Quant-Lab : interpréteurs (Beat 3 à 6 h) ─────────────────────────────────────────────────────────────────────
    'economic:carry_trade:signals': Source(_SCHED, 9 * 3600, 'signaux carry (cpi.score)', _TB, True, contract=True),
    'economic:cascade_index:signals': Source(_SCHED, 9 * 3600, 'indice de cascade (cci.score)', _TB, True, contract=True),
    'economic:bonds:signals': Source(_SCHED, 11 * 3600, 'stress obligataire', _TB, contract=True),
    'economic:bond_equity_divergence:signals': Source(_SCHED, 11 * 3600, 'divergence actions-obligations', _TB, True,
                                                      contract=True),
    'economic:correlations:signals': Source(_SCHED, 9 * 3600, 'corrélations', _TB, contract=True),
    'economic:breadth:signals': Source(_SCHED, 9 * 3600, 'largeur de marché (bsi)', _TB, contract=True),
    'economic:concentration:signals': Source(_SCHED, 13 * 3600, 'concentration', _TB, contract=True),
    'economic:refuge_flow:signals': Source(_SCHED, 9 * 3600, 'flux refuges (rfi)', _TB, True, contract=True),
    'economic:market_regime:signals': Source(_SCHED, 9 * 3600, 'régime de marché', _TB, True,
                                             {'composite_score': (int, float)}, contract=True),
    'economic:fear_greed:latest': Source(_SCHED, 7 * 3600, 'peur et avidité', _TB, contract=True),
    # Fraîcheur attendue = plus grand écart entre deux passages de la tâche qui écrit la clé (calendrier Celery, nuit
    # comprise), plus 1 h de marge (audit, addendum 60) : une valeur à jour n'est jamais déclarée « reportée ».
    'ta:summary': Source(_SCHED, 7 * 3600, 'analyse technique par symbole', _TB, True, contract=True),
    'economic:icr:{country}:signals': Source(_SCHED, 13 * 3600, 'indice du coût réel (icr_index)', _TB, contract=True),
    'economic:logistics_stress:signals': Source(_SCHED, 9 * 3600, 'LSI composite (score 0-100)', _TB + _GT,
                                                contract=True),
    'economic:sector_rotation:score': Source(_PATTERN, 25 * 3600, 'rotation sectorielle', _TB, contract=True),
    'economic:carry_trade:history': Source(_SCHED, 86400, 'historique (couche lente)', _TB),
    'economic:cascade_index:history': Source(_SCHED, 86400, 'historique (couche lente)', _TB),
    'economic:bond_equity_divergence:history': Source(_SCHED, 86400, 'historique (couche lente)', _TB),
    'economic:correlations:history': Source(_SCHED, 86400, 'historique (couche lente)', _TB),
    'economic:breadth:history': Source(_SCHED, 86400, 'historique (couche lente)', _TB),
    'economic:refuge_flow:history': Source(_SCHED, 86400, 'historique (couche lente)', _TB),
    'economic:market_regime:history': Source(_SCHED, 86400, 'historique (couche lente)', _TB),
    'economic:logistics_stress:history': Source(_SCHED, 86400, 'historique (couche lente)', _TB),

    # ── OMEGA (Beat horaire) ────────────────────────────────────────────────────────────────────────────────────────
    'omega:latest': Source(_SCHED, 7200, 'situation OMEGA', _TB, True, contract=True),
    'omega:risk_level:last': Source(_SCHED, 21600, 'niveau de risque (texte)', _TB, contract=True),
    'omega:resonance:score': Source(_SCHED, 7200, 'résonance (amplitude 0-1)', _TB, contract=True),
    'omega:resonance:series:{series}': Source('Flask/lib/omega_resonance.py', 21600, 'série quotidienne', _TB,
                                              contract=True),
    'omega:directions': Source('Flask/lib/omega_directions.py', 7200, 'directions par actif', _TB),
    'omega:network_graph': Source(_SCHED, 86400, 'graphe causal', _TB),
    'omega:ds_agent_report': Source('Flask/tasks/ds_agent_tasks.py', 86400, 'rapport de l\'agent DS', _TB),
    'omega:report_causal_chains': Source('Flask/services/report_generator.py', 86400, 'chaînes causales du rapport',
                                         _TB),
    'omega:node_history': Source('Flask/lib/omega_resonance_scorer.py', 86400, 'historique des nœuds', _TB),

    # ── Investo-Meter (I-1 : écritures datées et versionnées dans investo:stamps) ────────────────────────────────────
    'investo:facteur_z': Source(_INVESTO, 10800, 'liste [{id, z (σ), rss, social, rssVol, socVol}]', _TB + _GT,
                                contract=True, stamped=True),
    'investo:facteur_z:history': Source('Flask/tasks/investo_tasks.py', 10800,
                                        'anneau [{avg_z, sectors {id: z}, ts}]', _TB + _GT, stamped=False),
    'investo:countries': Source(_INVESTO, 10800, 'pays [{code, risk, risk_breakdown}]', _TB, stamped=True),
    'investo:heatmap': Source(_INVESTO, 7200, 'exposition {pays: {secteur: score}}', _TB, stamped=True),
    'economic:agri_inputs:signals': Source('Flask/tasks/agri_inputs_tasks.py', 2 * 86400,
                                           'intrants agricoles {prices, france_ipampa, eu_agridata, countries}', _OM,
                                           note="canal d'intrants d'OMEGA (engrais, gaz, carburants)"),
    'economic:agri_inputs:bloc_flows': Source('Flask/tasks/agri_flows_tasks.py', 8 * 86400,
                                              "flux d'engrais par bloc {blocs: {importers, aggregate, change}}", _OM,
                                              note='part russe et biélorusse par importateur (intervalle des hubs)'),
    'economic:eu_measures:active': Source('Flask/tasks/eu_measures_tasks.py', 2 * 3600,
                                          "mesures datées des actes de l'UE {measures, pending, rendezvous, journal}",
                                          _OM, note="canal d'intrants d'OMEGA : charge inversée à 48 h, rendez-vous"),
    'investo:conflict_index': Source('Flask/tasks/investo_tasks.py', 3 * 86400,
                                     'indice de conflit {countries: {iso2: {score, lethal, floor, unrest}}}', _OM,
                                     note='points chauds du graphe OMEGA (fond mesuré des conflits)'),
    'investo:insight:daily': Source(_INVESTO, 28800, 'synthèse quotidienne', _TB, stamped=True),
    'investo:reports:history': Source(_INVESTO, 7 * 86400, 'rapports', _TB),

    # ── Énergie, flux stratégiques ──────────────────────────────────────────────────────────────────────────────────
    'energy:esi:all': Source('Flask/tasks/energy_tasks.py', 25 * 3600, '{ISO: {score, level}}', _TB + _GT, contract=True),
    'flux:hhi:latest': Source(_SCHED, 43200, 'concentration des matériaux', _TB, contract=True),
    'flux:hhi_temporal:{material}': Source(_SCHED, 30 * 86400, 'série annuelle {series: [{hhi}]}', _TB + _GT),
    'flux:gdelt:risk:{material}': Source(_SCHED, 43200, 'risque presse par matériau', _TB),
    'flux:risk:{material}:{region}': Source('Flask/fluxStrategiques/app_integration.py', 43200, 'risque matériau', _TB),
    'flux:trade:comtrade:{material}': Source(_SCHED, 30 * 86400, 'flux COMTRADE (Flux stratégiques)'),
    'comtrade:bilateral:{a}:{b}': Source('Flask/tasks/bilateral_trade_tasks.py', 8 * 86400,
                                         'commerce bilatéral annuel {coupling_index, shares, sectors, retention}', _GT,
                                         note='couplage économique de la théorie des jeux : absent sans déclaration'),
    'economic:comtrade:import_growth:{material}': Source('Flask/modules/economic/import_growth.py', 8 * 86400,
                                                         '{yoy_growth_pct, basis, year, scope}', _TB),
    'flux:macro:fred:real_rates': Source(_SCHED, 25 * 3600, 'taux réels (TIPS)', _TB),
    'flux:macro:fred:breakeven': Source(_SCHED, 25 * 3600, 'inflation anticipée', _TB),
    'flux:macro:fred:fed_policy': Source(_SCHED, 25 * 3600, 'bilan de la Fed', _TB),
    'futures:curve:{symbol}': Source(_PATTERN, 25 * 3600, 'courbe des contrats à terme', _TB),
    'gdelt:tone:strategic_access': Source(_SCHED, 21600, 'ton GDELT', _TB, contract=True),

    # ── Géopolitique ────────────────────────────────────────────────────────────────────────────────────────────────
    'sdr:space_weather:latest': Source('Flask/tasks/sdr_tasks.py', 7200, 'météo spatiale', _TB, contract=True),
    'sec:acled:summary': Source(_SEC, 43200, 'synthèse ACLED', _TB, True, contract=True),
    'sec:acled:recent': Source(_SEC, 21600, '{events: [{country, location, event_type, fatalities, actors, date}]}',
                               _GT, note='100 événements mondiaux au plus sur 7 jours : un compte nul n\'est pas un '
                                         'calme mesuré'),
    'sec:sanctions:summary': Source(_SEC, 86400, 'synthèse des sanctions', _TB, contract=True),
    'sec:death:days7': Source(_SEC, 43200, 'morts sur 7 jours', _TB, contract=True),
    'sec:ocha:data': Source(_SEC, 86400, 'OCHA', _TB, contract=True),
    'sec:local_conflicts:{days}_{min_articles}': Source(_SEC, 3600, 'GeoJSON {features: [{properties: '
                                                                    '{location, tension_score}}]}', _GT),
    'map:conflicts:geojson': Source(_SCHED, 21600, 'GeoJSON {features: [{properties: {country, tone}}]}', _GT),
    # Série thermique d'OMEGA (audit satellite 0.2 b, 09/12/2026) : grille mondiale des feux de la carte (30 min).
    # Âge lu sur le TTL (2 h, convention du catalogue) ; la série exige en plus une grille de moins de 40 min, lue dans
    # metadata.generated_at.
    'map:firms:grid': Source(_SCHED, 7200, 'GeoJSON de cellules FIRMS ; metadata {source, bbox, kept_confidence, '
                                           'window, sources, by_satellite, generated_at, cross_check}', _OM),
    'relations:summary:latest': Source('Flask/modules/relations/shift_runner.py', 10800,
                                       '{countries: {ISO: {against_7d, against_30d, by_30d, eased_30d, shifts_30d}}}',
                                       _TB + _GT, fields={'countries': dict}, contract=True),
    'travel:advisories:latest': Source('Flask/modules/game_theory/travel_advisory_connector.py', 86400,
                                       '{ISO: {risk_level 1-4}}', _GT + _OM),

    # ── Logistique (LSI, AIS, presse) ───────────────────────────────────────────────────────────────────────────────
    'lsi:transit:volumes': Source(_SCHED, 3600, '{deltas: {passage: %}}', _GT),
    'lsi:transit:history': Source(_SCHED, 86400, 'historique AIS', _TB),
    'lsi:rss:signals': Source(_SCHED, 21600, '{passage_scores, event_signals, article_count}', _GT),
    # S3b-bis : indice maison de tension du fret conteneurs, occupation des ports, mémoire radio par zone maritime
    'logistics:freight_tension:latest': Source(_SCHED, 32400, '{z (σ), level, coverage, components, observation, '
                                                              'zones}', _TB + _GT),
    'logistics:freight_tension:history': Source(_SCHED, 2 * 86400, 'relevés quotidiens de l\'indice', ()),
    'port:occupancy:all': Source(_SCHED, 43200, '{ports: {code: {occupancy %}}}', ()),
    'port:occupancy:history': Source(_SCHED, 2 * 86400, 'relevés quotidiens {date, regional, ports}', ()),
    'sdr:zones:activity': Source('Flask/tasks/sdr_tasks.py', 3600, '{zone: {jour: {catégorie: n}}}', _GT),
    'flux:macro:fred:harpex': Source(_PATTERN, 25 * 3600, 'ETF BDRY (vrac sec), pas le fret conteneurs', (),
                                     note='nommée « harpex » mais contient le vrac sec : non lue par la théorie des '
                                          'jeux'),

    # ── Social, politique ───────────────────────────────────────────────────────────────────────────────────────────
    'maslow:{country}:pyramid': Source('Flask/tasks/maslow_tasks.py', 25 * 3600, 'pyramide de Maslow', _TB, contract=True),
    'maslow:{country}:history': Source('Flask/tasks/maslow_tasks.py', 86400, 'historique Maslow', _TB),
    'politico:net_opinion:latest': Source('Flask/tasks/politico_tasks.py', 21600, 'opinion nette', _TB, contract=True),
    'pm:daily_summary': Source('Flask/tasks/politico_tasks.py', 86400, 'marchés de prédiction', _TB),
    'osome:dashboard:latest': Source(_SCHED, 21600, 'propagation OSoME', _TB, contract=True),

    # ── Oracle ──────────────────────────────────────────────────────────────────────────────────────────────────────
    'oracle:adjusted': Source(_ORACLE, 86400, 'croyances ajustées', _TB, True, {'ds_bel_tension': (int, float)},
                              contract=True),
    'oracle:domain_precision': Source(_ORACLE, 86400, 'précision par domaine', _TB, contract=True),
    'oracle:latest': Source(_ORACLE, 86400, 'croyances', _TB),
    'oracle:source_weights': Source(_ORACLE, 86400, 'poids des sources', _TB),

    # ── Théorie des jeux, marchés ───────────────────────────────────────────────────────────────────────────────────
    'game_theory:{scenario}:latest': Source(_SCHED, 25200, 'résumé du scénario (croyance, plausibilité, ignorance, '
                                                           'couverture)', _TB + _GT),
    'ticker:profile:{ticker}': Source('Flask/modules/economic/routes_tickers.py', 7 * 86400, 'profil yFinance', _TB),
    'yfinance_{md5}': Source('Flask/modules/economic/services/ticker_registry.py', 3600,
                             'cache yFinance {data: {current_price, change_percent}}', _TB + _GT),

    # ── Notes de la Rédaction (`Flask/lib/editorial_context.py`) : clés lues par la note seule ─────────────────────────
    # Fraîcheur attendue = plus grand écart entre deux passages de la tâche (calendrier Celery), plus 1 h.
    'oil:refining:overview': Source('Flask/tasks/refining_tasks.py', 4 * 3600,
                                    'crack spread {crack_wti, level_wti, components.wti_price.value, date}', _ED),
    'social:facteur_z:latest': Source('Flask/tasks/social_tasks.py', 7 * 3600,
                                      'écart presse / réseaux {factor_z, tension_level, interpretation}', _ED),
    'sec:gdacs:overview': Source(_SEC, 2 * 3600, 'catastrophes {total_events, red_alerts, orange_alerts}', _ED),
    'game_theory:all:llm_context': Source(_SCHED, 7 * 3600, 'scénarios de théorie des jeux (texte pour LLM)', _ED),
}

# Clés dont aucune tâche n'est l'écrivain, retirées de tous les lecteurs (audits du 10 et du 15 octobre 2026)
DEAD_KEYS = ('facteur_z:latest', 'lsi:current', 'market:tickers:latest', 'ais:tanker:anomalies',
             'comtrade:flow:{hs}:latest', 'omega:rag_queries_total', 'sec:corruption:summary')


def _pattern(key: str) -> re.Pattern:
    parts = re.split(r'(\{[^}]*\})', key)
    return re.compile('^' + ''.join('[^ ]+' if p.startswith('{') else re.escape(p) for p in parts) + '$')


_PATTERNS = [(k, _pattern(k)) for k in SOURCES if '{' in k]


def source_key(key: str) -> Optional[str]:
    """Clé déclarée (exacte ou motif) qui couvre `key`, ou None."""
    if key in SOURCES:
        return key
    for name, rx in _PATTERNS:
        if rx.match(key):
            return name
    return None


def source(key: str) -> Optional[Source]:
    name = source_key(key)
    return SOURCES[name] if name else None


# ── Enveloppe (celle du contrat de cache du Trade-Bot, conservée) ────────────────────────────────────────────────────

class CacheEnvelope:
    """Enveloppe de lecture d'une clé Redis avec sa provenance et son âge."""

    __slots__ = ('value', 'present', 'age_s', 'stale', 'schema_ok', 'critical', 'key', 'origin')

    def __init__(self, key: str, value=None, present: bool = False, age_s: float = None, stale: bool = True,
                 schema_ok: bool = True, critical: bool = False, origin: str = 'redis'):
        self.key = key
        self.value = value
        self.present = present
        self.age_s = age_s
        self.stale = stale
        self.schema_ok = schema_ok
        self.critical = critical
        self.origin = origin

    @property
    def status(self) -> str:
        if not self.present or self.value is None:
            return ABSENT
        return CARRIED if self.stale else MEASURED

    def to_dict(self) -> dict:
        return {
            'key': self.key,
            'present': self.present,
            'age_s': round(self.age_s, 0) if self.age_s is not None else None,
            'stale': self.stale,
            'schema_ok': self.schema_ok,
            'critical': self.critical,
        }

    def provenance(self) -> dict:
        """Ce que publient les lecteurs : statut, clé et âge."""
        return {'status': self.status, 'source': self.key,
                'age_s': round(self.age_s) if self.age_s is not None else None}


def absent(key: str) -> CacheEnvelope:
    s = source(key)
    return CacheEnvelope(key=key, present=False, stale=True, critical=bool(s and s.critical))


def safe_json(raw):
    if raw is None:
        return None
    if isinstance(raw, (dict, list)):
        return raw
    if isinstance(raw, bytes):
        raw = raw.decode('utf-8', errors='replace')
    try:
        return json.loads(raw)
    except (ValueError, TypeError):
        return raw if isinstance(raw, str) else None


_TS_FIELDS = ('computed_at', 'cached_at_utc', 'cached_at', 'updated_at', 'timestamp', 'scanned_at', 'fetched_at', 'created_at')


def extract_age(value, now: float) -> Optional[float]:
    """Âge d'une valeur en secondes via ses champs horodatés courants, ou None."""
    if not isinstance(value, dict):
        return None
    for name in _TS_FIELDS:
        ts = value.get(name)
        if not ts:
            continue
        try:
            if isinstance(ts, str):
                # ISO : gérer les décalages négatifs (2024-01-01T12:00:00-05:00) et l'absence de fuseau (UTC)
                clean = ts.replace('Z', '+00:00')
                if 'T' in clean:
                    tail = clean[clean.find('T'):]
                    if '+' not in tail and '-' not in tail:
                        clean += '+00:00'
                epoch = datetime.fromisoformat(clean).timestamp()
            elif isinstance(ts, (int, float)):
                epoch = float(ts)
            else:
                continue
            age = now - epoch
            if 0 <= age < 7 * 86400:            # plage plausible : 0 à 7 jours
                return age
        except (ValueError, TypeError, OSError):
            continue
    return None


def _stamp_age(stamp, now: float) -> Optional[float]:
    stamp = safe_json(stamp)
    return extract_age(stamp, now) if isinstance(stamp, dict) else None


def validate_schema(src: Source, value: dict) -> bool:
    if not src.fields:
        return True
    valid = True
    for name, expected in src.fields.items():
        # None : valeur absente publiée comme telle (audit du 16/10/2026), pas une erreur de type
        if name in value and value[name] is not None and not isinstance(value[name], expected):
            logger.warning("[CATALOG] Schéma : champ '%s' attendu %s, reçu %s (%r)", name, expected,
                           type(value[name]).__name__, value[name])
            valid = False
    return valid


def _envelope(key: str, raw, ttl, stamp, now: float) -> CacheEnvelope:
    s = source(key)
    critical = bool(s and s.critical)
    if raw is None or ttl == -2:
        return CacheEnvelope(key=key, present=False, stale=True, critical=critical)
    value = safe_json(raw)
    # Âge : écriture datée (investo:stamps), puis horodatage du contenu, puis TTL restant (convention producteur :
    # TTL initial = fraîcheur du contrat)
    age_s = _stamp_age(stamp, now) if stamp is not None else None
    if age_s is None:
        age_s = extract_age(value, now)
    if age_s is None and s and s.max_age_s and ttl and ttl > 0:
        age_s = max(0.0, s.max_age_s - ttl)
    stale = bool(s and age_s is not None and age_s > s.max_age_s)
    schema_ok = validate_schema(s, value) if (s and s.fields and isinstance(value, dict)) else True
    return CacheEnvelope(key=key, value=value, present=True, age_s=age_s, stale=stale, schema_ok=schema_ok,
                         critical=critical)


def read_many(rc, keys: Dict[str, str], now: float = None) -> Dict[str, CacheEnvelope]:
    """Lecture groupée {nom: clé} → {nom: enveloppe}, en un aller-retour (MGET + TTL + dates de l'Investo-Meter)."""
    now = now or time.time()
    if not keys:
        return {}
    names, key_list = list(keys), list(keys.values())
    stamped = [k for k in key_list if (source(k) or Source('', 0)).stamped]
    try:
        pipe = rc.pipeline(transaction=False)
        pipe.mget(key_list)
        for k in key_list:
            pipe.ttl(k)
        if stamped:
            pipe.hmget(INVESTO_STAMPS_KEY, stamped)
        results = pipe.execute()
    except Exception:
        return {name: absent(key) for name, key in keys.items()}
    raws, ttls = results[0], results[1:1 + len(key_list)]
    stamps = dict(zip(stamped, results[-1])) if stamped else {}
    out = {}
    for i, (name, key) in enumerate(zip(names, key_list)):
        raw = raws[i] if i < len(raws) else None
        ttl = ttls[i] if i < len(ttls) else None
        out[name] = _envelope(key, raw, ttl, stamps.get(key), now)
    return out


def read(rc, key: str, now: float = None) -> CacheEnvelope:
    """Lecture unitaire (GET + TTL, et la date de l'Investo-Meter pour ses clés)."""
    now = now or time.time()
    raw = rc.get(key)
    if raw is None:
        return absent(key)
    try:
        ttl = rc.ttl(key)
    except Exception:
        ttl = None                      # âge alors lu dans la date d'écriture ou le contenu seulement
    stamp = None
    if (source(key) or Source('', 0)).stamped:
        try:
            stamp = rc.hget(INVESTO_STAMPS_KEY, key)
        except Exception:
            stamp = None
    return _envelope(key, raw, ttl, stamp, now)


def reader(tier2: bool = True) -> Callable[[str], CacheEnvelope]:
    """Lecteur clé → enveloppe sur la connexion partagée ; à défaut de Redis, la mémoire de second niveau (SQLite),
    dont la valeur est rendue avec son âge réel (donc « reportée » au-delà de la fraîcheur attendue)."""
    def _read(key: str) -> CacheEnvelope:
        try:
            from Flask.utils.redis_cache import redis_conn
            rc = redis_conn()
        except Exception:
            rc = None
        try:
            env = read(rc, key) if rc is not None else absent(key)
        except Exception:
            env = absent(key)
        if env.present or not tier2:
            return env
        try:
            from Flask.utils.redis_cache import tier2_read
            hit = tier2_read(key)
        except Exception:
            hit = None
        if not hit:
            return env
        value, age = hit
        s = source(key)
        return CacheEnvelope(key=key, value=value, present=True, age_s=age,
                             stale=bool(s and age > s.max_age_s), critical=bool(s and s.critical), origin='tier2')
    return _read


def store_reader(store: dict, ages: Optional[Dict[str, float]] = None) -> Callable[[str], CacheEnvelope]:
    """Lecteur sur un dictionnaire (tests, rejeu) : âge éventuel par clé."""
    ages = ages or {}

    def _read(key: str) -> CacheEnvelope:
        if store.get(key) is None:
            return absent(key)
        s = source(key)
        age = ages.get(key)
        return CacheEnvelope(key=key, value=store[key], present=True, age_s=age,
                             stale=bool(s and age is not None and age > s.max_age_s),
                             critical=bool(s and s.critical), origin='store')
    return _read


# ── Couverture des entrées d'un modèle ───────────────────────────────────────────────────────────────────────────────

def coverage(statuses) -> Optional[float]:
    """Part des entrées attendues réellement observées : mesurée 1, reportée 0,5, absente ou sans source 0."""
    statuses = list(statuses)
    if not statuses:
        return None
    return round(sum(STATUS_WEIGHT.get(s, 0.0) for s in statuses) / len(statuses), 4)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class Inputs:
    """Entrées d'un modèle et leur provenance : {nom: {'status', 'source', 'age_s'}}."""
    data: dict = field(default_factory=dict)
    provenance: dict = field(default_factory=dict)

    def put(self, name: str, value, env: Optional[CacheEnvelope] = None, source_key_: str = '') -> bool:
        """Range `value` (None = absente) avec la provenance de l'enveloppe lue. Rend True si la valeur est utilisable."""
        if value is None:
            self.provenance[name] = {'status': ABSENT, 'source': source_key_ or (env.key if env else ''), 'age_s': None}
            return False
        self.data[name] = value
        if env is not None:
            prov = env.provenance()
            prov['status'] = CARRIED if env.status == CARRIED else MEASURED
            prov['source'] = source_key_ or env.key           # libellé lisible (cours yFinance : clé hachée)
        else:
            prov = {'status': MEASURED, 'source': source_key_, 'age_s': None}
        self.provenance[name] = prov
        return True

    def unknown(self, name: str, note: str = '') -> None:
        """Entrée sans aucune source dans le système : soumise à l'administrateur, jamais inventée."""
        self.provenance[name] = {'status': UNKNOWN, 'source': None, 'age_s': None, 'note': note}
