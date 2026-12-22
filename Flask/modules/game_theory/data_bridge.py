"""
Data Bridge — connects game theory scenarios to live infrastructure.

Toutes les lectures passent par le catalogue commun des sources (`Flask/lib/data_catalog.py`, S3b, 15 octobre 2026) :
chaque entrée d'un scénario est rangée avec sa provenance (mesurée, reportée avec son âge, absente) dans
`data['_inputs']`. Une entrée absente n'a pas de valeur : le scénario ne produit alors aucune preuve pour la source
concernée (son ignorance monte), au lieu d'une valeur par défaut déguisée.

Sources lues :
- lsi:transit:volumes (AIS), lsi:rss:signals (presse : passages maritimes et événements géopolitiques)
- economic:logistics_stress:signals (LSI), cache yFinance (VIX, pétrole, semi-conducteurs, terres rares)
- energy:esi:all, travel:advisories:latest, sec:local_conflicts:7_1, map:conflicts:geojson
- relations:summary:latest (mesures d'État contre chaque pays et prises par lui, bascules bilatérales)
- sec:acled:recent (incidents armés ; liste plafonnée à 100 événements mondiaux sur 7 jours : un compte nul n'est pas
  un calme mesuré, seul un compte positif est une preuve)
- investo:facteur_z (Facteur Z sectoriel, écart de sentiments mis à l'échelle (÷ 20), pas un écart-type, par le lecteur unique `Flask/lib/facteur_z.py`)
- flux:hhi_temporal:<MATERIAL>, game_theory:taiwan:latest (triple levier chinois)
- sdr:zones:activity (persistance radio par zone maritime) et la presse : posture navale (S3b-bis)
- logistics:freight_tension:latest (indice maison de tension du fret conteneurs, S3b-bis)

Audits : le 10/10/2026, `market:tickers:latest` et `lsi:current` n'avaient aucun écrivain (cours et stress logistique
lus ailleurs depuis) ; le 15/10/2026, `facteur_z:latest` non plus (remplacé par le Facteur Z sectoriel), la clé presse
d'Ormuz était cherchée sous « Hormuz » alors que le pont RSS publie « Ormuz », le LSI était déclaré disponible même
absent, et 17 déclencheurs étaient des constantes écrites en dur.
"""

from datetime import datetime, timezone
from typing import Dict, Iterable, List, Optional, Tuple

from Flask.lib import data_catalog as catalog
from Flask.lib import facteur_z, sea_zones

# Noms des passages dans lsi:transit:volumes (connecteur AIS, en français)
_PASSAGE_ALIASES = {
    'Hormuz': 'Ormuz', 'Bosphorus': 'Bosphore', 'Dover': 'Pas-de-Calais',
    'Oresund': 'Øresund', 'Cape of Good Hope': 'Cap de Bonne-Espérance',
}

# Secteurs du Facteur Z de chaque scénario (plan du lot 2, validé le 10/10/2026)
SCENARIO_FZ_SECTORS = {
    'ormuz': ('energy',),
    'red_sea': ('energy', 'agri'),
    'taiwan': ('semi', 'tech'),
    'kashmir': ('defense',),
    'china_triple_leverage': ('rare', 'semi', 'energy'),
}

# Seuils des déclencheurs tirés de la presse (articles sur la fenêtre récente de 3 jours ou sur 7 jours)
PRESS_RECENT_MIN = 2            # exercices de l'APL, tension sur la LAC, médiation, attentat : 2 articles en 3 jours
PRESS_WEEK_MIN = 2              # ventes d'armes à Taïwan : 2 articles en 7 jours
TSM_GAP_PCT = -3.0              # TSMC décroche de 3 points ou plus sous l'indice des semi-conducteurs (SOXX)
TERROR_FATALITIES = 5           # attentat : au moins 5 morts dans un événement de violence contre les civils

UNKNOWN_NOTES = {
    'iran_support_detected': "soutien iranien aux Houthis : aucune source dans le système",
    'egypt_suez_revenue_drop': "recettes du canal de Suez : aucune source dans le système",
    'nuclear_posture_change': "posture nucléaire indienne ou pakistanaise : aucune source dans le système",
}


def transit_delta(transit, passage: str) -> Optional[float]:
    """Variation de transit (%) d'un passage dans lsi:transit:volumes, ou None
    (passage inconnu ou sans données AIS). Les variations sont rangées sous
    'deltas' : {nom_du_passage: pct}."""
    if not isinstance(transit, dict):
        return None
    value = (transit.get('deltas') or {}).get(_PASSAGE_ALIASES.get(passage, passage))
    return float(value) if value is not None else None


US_ACTOR_MARKERS = ('united states', 'usa', 'u.s.', 'us forces', 'american')


def _actor_text(event: dict) -> str:
    actors = event.get('actors')
    return (' '.join(str(v) for v in actors.values()) if isinstance(actors, dict) else str(actors or '')).lower()


def _num(v) -> Optional[float]:
    try:
        return None if v is None or isinstance(v, bool) else float(v)
    except (TypeError, ValueError):
        return None


class GameDataBridge:
    """
    Bridge between game theory scenarios and live data infrastructure.

    Usage:
        bridge = GameDataBridge()
        data = bridge.collect_ormuz_data()          # data['_inputs'] : provenance de chaque entrée
    """

    # Symboles lus par les scénarios (VIX, pétrole, semi-conducteurs, terres rares)
    MARKET_SYMBOLS = ('^VIX', 'CL=F', 'BZ=F', 'TSM', 'SOXX', 'NVDA', 'REMX', 'MP', 'LIT', 'HG=F')

    def __init__(self, reader=None):
        self._reader = reader or catalog.reader()
        self._market_cache = None

    def _read(self, key: str) -> catalog.CacheEnvelope:
        try:
            return self._reader(key)
        except Exception:
            return catalog.absent(key)

    def _get(self, key: str, default=None):
        env = self._read(key)
        return env.value if env.present and env.value is not None else default

    # -------------------------------------------------------------------
    # SHARED READINGS : (valeur ou None, enveloppe)
    # -------------------------------------------------------------------

    def _conflict_tension(self, zones: list) -> Tuple[Optional[dict], catalog.CacheEnvelope]:
        """Tension maximale du ConflictDetector sur les zones ; {'tension': 0, ...} si la clé est lue sans zone touchée."""
        env = self._read('sec:local_conflicts:7_1')
        data = env.value if env.present else None
        if not isinstance(data, dict):
            return None, env
        features = data.get('features') or (data.get('geojson') or {}).get('features') or []
        zones_lower = [z.lower() for z in zones]
        best = {'tension': 0, 'severity': 'info', 'actors': [], 'avg_sentiment': 0}
        for f in features if isinstance(features, list) else []:
            props = f.get('properties', {}) if isinstance(f, dict) else {}
            loc = (props.get('location') or '').lower()
            if loc and any(z in loc or loc in z for z in zones_lower):
                tension = _num(props.get('tension_score')) or 0
                if tension > best['tension']:
                    best = {'tension': tension, 'severity': props.get('severity', 'info'),
                            'actors': (props.get('actors') or [])[:10], 'avg_sentiment': props.get('avg_sentiment', 0)}
        return best, env

    def _gdelt_conflict_stats(self, countries: list) -> Tuple[Optional[dict], catalog.CacheEnvelope]:
        """Événements GDELT/ACLED de la carte pour les pays donnés (code ISO ou deux premières lettres)."""
        env = self._read('map:conflicts:geojson')
        data = env.value if env.present else None
        if not isinstance(data, dict):
            return None, env
        wanted = [c.upper() for c in countries]
        tones, fatalities, count = [], 0, 0
        for f in data.get('features') or []:
            props = f.get('properties', {}) if isinstance(f, dict) else {}
            country = (props.get('country') or '').upper()
            if country in wanted or country[:2] in wanted:
                count += 1
                if isinstance(props.get('tone'), (int, float)):
                    tones.append(props['tone'])
                if isinstance(props.get('fatalities'), (int, float)):
                    fatalities += props['fatalities']
        return {'event_count': count, 'avg_tone': round(sum(tones) / len(tones), 2) if tones else 0,
                'fatalities': fatalities}, env

    def _market_entries(self) -> Dict[str, Tuple[dict, catalog.CacheEnvelope]]:
        """{symbole: ({price, change_pct}, enveloppe)} depuis le cache yFinance (connecteur et registre)."""
        if self._market_cache is not None:
            return self._market_cache
        try:
            from Flask.modules.tradebot.config import yf_cache_key
        except Exception:
            return {}
        out = {}
        for sym in self.MARKET_SYMBOLS:
            for prefix in ('any', 'index', 'commodity', 'stock'):
                env = self._read(yf_cache_key(f'yfinance_{prefix}_{sym}'))
                raw = env.value if env.present else None
                data = raw.get('data', raw) if isinstance(raw, dict) else None
                if isinstance(data, dict) and _num(data.get('current_price')) is not None:
                    out[sym] = ({'price': _num(data['current_price']),
                                 'change_pct': _num(data.get('change_percent')) or 0.0}, env)
                    break
        self._market_cache = out
        return out

    def _get_market_data(self) -> Dict:
        """{symbole: {price, change_pct}} (sans provenance), pour les lecteurs historiques."""
        return {sym: info for sym, (info, _env) in self._market_entries().items()}

    def _get_lsi(self) -> Dict:
        """Stress logistique au format attendu par les scénarios ({composite_score, level}) ; {} si absent."""
        value, _env = self._lsi()
        return {} if value is None else {'composite_score': value[0], 'level': value[1]}

    def _lsi(self):
        env = self._read('economic:logistics_stress:signals')
        lsi = env.value if env.present else None
        if isinstance(lsi, dict) and _num(lsi.get('score')) is not None:
            return (_num(lsi['score']), lsi.get('level')), env
        return None, env

    def _rss(self) -> Tuple[Optional[dict], catalog.CacheEnvelope]:
        """Signaux presse, seulement s'ils reposent sur un corpus (article_count > 0)."""
        env = self._read('lsi:rss:signals')
        rss = env.value if env.present else None
        if not isinstance(rss, dict) or not rss.get('article_count'):
            return None, env
        return rss, env

    def _rss_passage(self, names: Iterable[str]) -> Tuple[Optional[float], catalog.CacheEnvelope]:
        """Score presse maximal sur les passages donnés ; 0 mesuré si le corpus ne les mentionne pas."""
        rss, env = self._rss()
        if rss is None:
            return None, env
        scores = rss.get('passage_scores') or {}
        values = [_num(scores[n].get('score') if isinstance(scores[n], dict) else scores[n])
                  for n in names if n in scores]
        values = [v for v in values if v is not None]
        return (max(values) if values else 0.0), env

    def _press_event(self, theme: str) -> Tuple[Optional[dict], catalog.CacheEnvelope]:
        """Thème suivi par le détecteur d'événements de la presse ({articles, recent, score}) ; None sans détecteur."""
        rss, env = self._rss()
        events = (rss or {}).get('event_signals')
        if not isinstance(events, dict) or not isinstance(events.get(theme), dict):
            return None, env
        return events[theme], env

    def _relations(self, iso: str) -> Tuple[Optional[dict], catalog.CacheEnvelope, Optional[dict]]:
        """(compteurs du pays, enveloppe, synthèse) ; un pays absent de la synthèse compte zéro mesure."""
        env = self._read('relations:summary:latest')
        summary = env.value if env.present else None
        if not isinstance(summary, dict) or summary.get('countries') is None:
            return None, env, None
        c = (summary.get('countries') or {}).get(iso)
        c = c if isinstance(c, dict) else {}
        return {k: int(c.get(k) or 0) for k in ('against_7d', 'against_30d', 'by_30d', 'eased_30d', 'shifts_30d')}, \
            env, summary

    def _acled_events(self) -> Tuple[Optional[List[dict]], catalog.CacheEnvelope]:
        env = self._read('sec:acled:recent')
        data = env.value if env.present else None
        events = data.get('events') if isinstance(data, dict) else None
        return (events if isinstance(events, list) else None), env

    def _acled_match(self, countries: Iterable[str],
                     places: Iterable[str] = ()) -> Tuple[Optional[List[dict]], catalog.CacheEnvelope]:
        """Événements récents dans ces pays (noms anglais), filtrés sur les lieux s'ils sont donnés ; None si la liste
        est absente OU si aucun événement ne correspond (liste plafonnée : l'absence n'est pas une mesure)."""
        events, env = self._acled_events()
        if events is None:
            return None, env
        countries = [c.lower() for c in countries]
        places = [p.lower() for p in places]
        hits = []
        for e in events:
            if not isinstance(e, dict):
                continue
            country = str(e.get('country') or '').lower()
            if not any(c in country for c in countries):
                continue
            where = ' '.join(str(e.get(k) or '') for k in ('location', 'admin1', 'region')).lower()
            if places and not any(p in where for p in places):
                continue
            hits.append(e)
        return (hits or None), env

    def _esi(self, isos: Iterable[str]) -> Tuple[Dict[str, float], catalog.CacheEnvelope]:
        env = self._read('energy:esi:all')
        esi_all = env.value if env.present and isinstance(env.value, dict) else {}
        out = {}
        for iso in isos:
            entry = esi_all.get(iso) or esi_all.get(iso.upper()) or {}
            if isinstance(entry, dict) and _num(entry.get('esi_score')) is not None:
                out[iso] = _num(entry['esi_score'])
        return out, env

    def _advisory(self, iso: str) -> Tuple[Optional[int], catalog.CacheEnvelope]:
        env = self._read('travel:advisories:latest')
        adv = env.value if env.present else None
        if not isinstance(adv, dict) or iso not in adv:
            return None, env
        entry = adv[iso]
        level = entry.get('risk_level') if isinstance(entry, dict) else entry
        return (int(level) if _num(level) is not None else None), env

    def _fz(self, scenario_id: str) -> Tuple[Optional[float], Dict[str, Optional[float]], catalog.CacheEnvelope]:
        """(|z| maximal sur les secteurs du scénario, variation sur 24 h par secteur, enveloppe)."""
        env = self._read(facteur_z.FZ_KEY)
        sectors = facteur_z.sectors(env.value) if env.present else {}
        wanted = SCENARIO_FZ_SECTORS.get(scenario_id, ())
        if not sectors or not any(s in sectors for s in wanted):
            return None, {}, env
        hist_env = self._read(facteur_z.FZ_HISTORY_KEY)
        dz = facteur_z.dz_24h({s: sectors[s] for s in wanted if s in sectors},
                              hist_env.value if hist_env.present else None, datetime.now(timezone.utc))
        return facteur_z.max_abs_z(sectors, wanted), dz, env

    # -------------------------------------------------------------------
    # BUILDING BLOCKS COMMON TO THE SCENARIOS
    # -------------------------------------------------------------------

    @staticmethod
    def _start() -> catalog.Inputs:
        inp = catalog.Inputs()
        inp.data['collected_at'] = catalog.now_iso()
        return inp

    @staticmethod
    def _finish(inp: catalog.Inputs) -> Dict:
        data = inp.data
        data['_inputs'] = inp.provenance
        data['sources_available'] = sorted({p['source'] for p in inp.provenance.values()
                                            if p['status'] in (catalog.MEASURED, catalog.CARRIED) and p['source']})
        return data

    def _put_market(self, inp, *pairs):
        """pairs : (nom de l'entrée, symbole, champ 'price' ou 'change_pct')."""
        market = self._market_entries()
        for name, sym, fld in pairs:
            info, env = market.get(sym, (None, None))
            inp.put(name, info[fld] if info else None, env, f'yfinance:{sym}')

    def _put_conflict(self, inp, zones, countries):
        conflict, env = self._conflict_tension(zones)
        inp.put('conflict_tension', conflict['tension'] if conflict else None, env)
        if conflict:
            inp.data['conflict_severity'], inp.data['conflict_actors'] = conflict['severity'], conflict['actors']
        gdelt, env = self._gdelt_conflict_stats(countries)
        inp.put('gdelt_event_count', gdelt['event_count'] if gdelt else None, env)
        if gdelt:
            inp.data['gdelt_avg_tone'] = gdelt['avg_tone']

    def _put_relations(self, inp, *isos):
        """measures_against_<iso>_7d / _30d, measures_by_<iso>_30d, eased_<iso>_30d pour chaque pays."""
        summary = None
        for iso in isos:
            c, env, summary = self._relations(iso)
            low = iso.lower()
            for name, key in ((f'measures_against_{low}_7d', 'against_7d'),
                              (f'measures_against_{low}_30d', 'against_30d'),
                              (f'measures_by_{low}_30d', 'by_30d'), (f'eased_{low}_30d', 'eased_30d')):
                inp.put(name, c[key] if c else None, env)
        return summary

    def _put_fz(self, inp, scenario_id):
        z, dz, env = self._fz(scenario_id)
        inp.put('sector_dissonance', z, env)
        if dz:
            inp.data['sector_dissonance_dz_24h'] = dz

    def _put_esi(self, inp, isos):
        values, env = self._esi(isos)
        for iso in isos:
            inp.put(f'esi_{iso.lower()}', values.get(iso), env)

    def _put_advisories(self, inp, isos):
        for iso in isos:
            level, env = self._advisory(iso)
            inp.put(f'advisory_{iso.lower()}', level, env)

    def _put_naval(self, inp, zone: str, carrier_name: Optional[str] = None):
        """Posture navale d'une zone (S3b-bis) : porte-avions américain et renforcement naval attestés par la presse
        (2 articles sur 7 jours), corroborés par la persistance radio du SDR (3 jours d'activité sur 7)."""
        carrier, env = self._press_event(f'carrier_{zone}')
        navy, _env = self._press_event(f'navy_{zone}')
        sdr_env = self._read(sea_zones.KEY_ACTIVITY)
        memory = sdr_env.value if sdr_env.present and isinstance(sdr_env.value, dict) else None
        today = datetime.now(timezone.utc).date()
        c = sea_zones.naval_reading(carrier, memory, zone, today)
        n = sea_zones.naval_reading(navy, memory, zone, today)
        if carrier_name:
            inp.put(carrier_name, c['attested'], env)
        buildup = None if n['attested'] is None else bool(n['attested'] or c['attested'])
        inp.put('naval_buildup', buildup, env)
        if buildup is not None:
            inp.data['naval_corroborated'] = bool(n['corroborated'] or c['corroborated'])
            inp.data['naval_press_articles'] = {'carrier': c['press_articles'], 'navy': n['press_articles']}
        inp.put('sdr_activity_days', n['sdr_days'], sdr_env)

    def _put_freight(self, inp, zone: Optional[str] = None):
        """Indice maison de tension du fret conteneurs (écarts-types) et, par zone, l'indice de perturbation possible
        (persistance radio et ports de la zone)."""
        env = self._read('logistics:freight_tension:latest')
        ft = env.value if env.present and isinstance(env.value, dict) else {}
        if zone is None:
            inp.put('freight_tension_z', _num(ft.get('z')), env)
            if ft.get('z') is not None:
                inp.data['freight_coverage'] = _num(ft.get('coverage'))
                inp.data['freight_level'] = ft.get('level')
            return
        hint = ((ft.get('zones') or {}).get(zone) or {}).get('disruption_hint')
        inp.put('zone_disruption_hint', True if hint else None, env)        # signal faible : seul le positif compte

    def _put_lsi(self, inp):
        value, env = self._lsi()
        inp.put('lsi_score', value[0] if value else None, env)

    @staticmethod
    def _unknown(inp, *names):
        for name in names:
            inp.unknown(name, UNKNOWN_NOTES.get(name, ''))

    # -------------------------------------------------------------------
    # ORMUZ
    # -------------------------------------------------------------------

    def collect_ormuz_data(self) -> Dict:
        """Collect all data relevant to Ormuz scenario."""
        inp = self._start()
        env = self._read('lsi:transit:volumes')
        inp.put('transit_delta_pct', transit_delta(env.value, 'Ormuz') if env.present else None, env)
        score, env = self._rss_passage(['Ormuz'])            # le pont RSS publie « Ormuz », jamais « Hormuz »
        inp.put('rss_hormuz_severity', score, env)
        self._put_lsi(inp)
        self._put_market(inp, ('oil_price', 'CL=F', 'price'), ('oil_price_change_pct', 'CL=F', 'change_pct'),
                         ('vix', '^VIX', 'price'))
        self._put_conflict(inp, ['iran', 'strait of hormuz', 'tehran', 'iraq', 'persian gulf'], ['IR', 'IQ', 'AE', 'OM'])
        self._put_relations(inp, 'IR')
        c = {k: inp.data.get(k) for k in ('measures_against_ir_30d', 'eased_ir_30d')}
        if c['measures_against_ir_30d'] is not None:
            # Tension diplomatique : part des mesures restrictives parmi les mesures visant l'Iran (lissage de Laplace :
            # sans mesure, 0,5) ; au-delà de 0,7, le modificateur « tension diplomatique » s'applique
            a, e = c['measures_against_ir_30d'], c['eased_ir_30d'] or 0
            inp.put('diplomatic_score', round((a + 1) / (a + e + 2), 3), self._relations('IR')[1])
        else:
            inp.put('diplomatic_score', None, source_key_='relations:summary:latest')
        events, env = self._acled_match(['iran', 'oman', 'united arab emirates', 'iraq'],
                                        ['hormuz', 'gulf', 'strait', 'sea', 'port', 'bandar', 'musandam'])
        inp.put('incident_count', len(events) if events else None, env)
        self._put_fz(inp, 'ormuz')
        self._put_advisories(inp, ['IR'])
        self._put_esi(inp, ['IR', 'SA', 'AE', 'IQ'])
        self._put_naval(inp, 'gulf', 'carrier_present')
        self._put_freight(inp, 'gulf')
        return self._finish(inp)

    # -------------------------------------------------------------------
    # RED SEA / HOUTHIS
    # -------------------------------------------------------------------

    RED_SEA_PLACES = ('red sea', 'hodeidah', 'hudaydah', 'bab', 'mocha', 'mokha', 'aden', 'salif', 'ras isa',
                      'kamaran', 'sea', 'port')

    def collect_red_sea_data(self) -> Dict:
        """Collect data for Red Sea / Houthis scenario."""
        inp = self._start()
        env = self._read('lsi:transit:volumes')
        transit = env.value if env.present else None
        suez, bab = transit_delta(transit, 'Suez'), transit_delta(transit, 'Bab-el-Mandeb')
        inp.put('suez_transit_delta_pct', suez if suez is not None else bab, env)
        score, env = self._rss_passage(['Suez', 'Bab-el-Mandeb'])
        inp.put('rss_red_sea_severity', score, env)
        self._put_lsi(inp)
        self._put_market(inp, ('vix', '^VIX', 'price'))
        self._put_conflict(inp, ['yemen', 'red sea', 'gulf of aden', 'houthi', 'aden'], ['YE', 'DJ', 'ER', 'SO'])
        self._put_relations(inp, 'YE', 'IR')
        # Incidents sur la côte et en mer (la guerre civile de l'intérieur n'est pas une menace sur le transit)
        events, env = self._acled_match(['yemen'], self.RED_SEA_PLACES)
        inp.put('incident_count', len(events) if events else None, env)
        # Frappes américaines : tout événement au Yémen dont un acteur est américain (Sanaa, Saada comprises)
        events, env = self._acled_match(['yemen'])
        us = [e for e in events or [] if any(k in _actor_text(e) for k in US_ACTOR_MARKERS)]
        inp.put('us_strikes_reported', True if us else None, env)
        self._put_fz(inp, 'red_sea')
        self._put_advisories(inp, ['YE'])
        self._put_esi(inp, ['YE', 'DJ', 'EG', 'SA'])
        self._put_naval(inp, 'red_sea')
        self._put_freight(inp)
        self._put_freight(inp, 'red_sea')
        self._unknown(inp, 'iran_support_detected', 'egypt_suez_revenue_drop')
        return self._finish(inp)

    # -------------------------------------------------------------------
    # TAIWAN
    # -------------------------------------------------------------------

    def collect_taiwan_data(self) -> Dict:
        """Collect data for Taiwan Strait scenario."""
        inp = self._start()
        env = self._read('lsi:transit:volumes')
        inp.put('strait_transit_delta_pct', transit_delta(env.value, 'Taiwan') if env.present else None, env)
        score, env = self._rss_passage(['Taiwan'])
        inp.put('rss_taiwan_severity', score, env)
        self._put_lsi(inp)
        self._put_market(inp, ('vix', '^VIX', 'price'), ('semiconductor_index_change_pct', 'TSM', 'change_pct'))
        market = self._market_entries()
        if 'TSM' in market and 'SOXX' in market:
            gap = round(market['TSM'][0]['change_pct'] - market['SOXX'][0]['change_pct'], 2)
            inp.put('tsm_vs_soxx_pct', gap, market['TSM'][1])
            inp.put('tsmc_disruption_risk', gap <= TSM_GAP_PCT, market['TSM'][1])
        else:
            inp.put('tsm_vs_soxx_pct', None, source_key_='yfinance:TSM,SOXX')
            inp.put('tsmc_disruption_risk', None, source_key_='yfinance:TSM,SOXX')
        drills, env = self._press_event('pla_drills')
        inp.put('pla_exercises_active', drills['recent'] >= PRESS_RECENT_MIN if drills else None, env)
        arms, env = self._press_event('taiwan_arms_sale')
        inp.put('us_arms_sale_recent', arms['articles'] >= PRESS_WEEK_MIN if arms else None, env)
        self._put_conflict(inp, ['taiwan', 'south china sea', 'beijing', 'taipei'], ['TW', 'CN'])
        self._put_relations(inp, 'CN', 'TW')
        a7, a30 = inp.data.get('measures_against_cn_7d'), inp.data.get('measures_against_cn_30d')
        if a7 is not None:
            # Découplage technologique : mêmes seuils que la « pression occidentale » du triple levier chinois
            env = self._relations('CN')[1]
            inp.put('tech_decoupling_score', a30 + (inp.data.get('measures_by_cn_30d') or 0), env)
            inp.put('tech_decoupling_active', a7 >= 3 or a30 >= 10, env)
        else:
            inp.put('tech_decoupling_score', None, source_key_='relations:summary:latest')
            inp.put('tech_decoupling_active', None, source_key_='relations:summary:latest')
        self._put_fz(inp, 'taiwan')
        self._put_advisories(inp, ['TW', 'CN'])
        self._put_esi(inp, ['TW', 'CN', 'JP', 'KR'])
        self._put_naval(inp, 'west_pacific', 'us_carrier_pacific')
        self._put_freight(inp, 'west_pacific')
        return self._finish(inp)

    # -------------------------------------------------------------------
    # KASHMIR
    # -------------------------------------------------------------------

    KASHMIR_PLACES = ('kashmir', 'jammu', 'poonch', 'rajouri', 'kupwara', 'baramulla', 'anantnag', 'pulwama',
                      'srinagar', 'muzaffarabad', 'neelum', 'kotli', 'line of control')

    def collect_kashmir_data(self) -> Dict:
        """Collect data for Kashmir scenario."""
        inp = self._start()
        tension, env = self._press_event('kashmir_tension')
        inp.put('rss_kashmir_severity', tension['score'] if tension else None, env)
        events, ev_env = self._acled_match(['india', 'pakistan'], self.KASHMIR_PLACES)
        inp.put('kashmir_incidents_7d', len(events) if events else None, ev_env)
        # Attentat : événement ACLED meurtrier contre des civils au Cachemire, ou la presse (2 articles en 3 jours)
        terror_acled = any((_num(e.get('fatalities')) or 0) >= TERROR_FATALITIES and
                           'civilian' in str(e.get('event_type') or '').lower() for e in events or [])
        terror_press, env = self._press_event('kashmir_terror')
        if terror_acled:
            inp.put('terror_attack_recent', True, ev_env)
        else:
            inp.put('terror_attack_recent', terror_press['recent'] >= PRESS_RECENT_MIN if terror_press else None, env)
        # Tension sur la LAC : la presse, ou une bascule bilatérale Inde–Chine dans la synthèse des relations
        lac, env = self._press_event('india_china_border')
        summary = self._put_relations(inp, 'IN', 'PK')
        hot = [h.get('pair') for h in (summary or {}).get('hot_pairs') or [] if isinstance(h, dict)]
        lac_shift = any(isinstance(p, list) and set(p) == {'IN', 'CN'} for p in hot)
        if lac or summary is not None:
            inp.put('lac_tension', lac_shift or bool(lac and lac['recent'] >= PRESS_RECENT_MIN),
                    env if lac else self._relations('IN')[1])
        else:
            inp.put('lac_tension', None, env)
        mediation, env = self._press_event('india_pakistan_mediation')
        inp.put('mediation_active', mediation['recent'] >= PRESS_RECENT_MIN if mediation else None, env)
        self._put_market(inp, ('vix', '^VIX', 'price'))
        self._put_conflict(inp, ['kashmir', 'pakistan', 'india', 'islamabad', 'loc', 'line of control'], ['PK', 'IN'])
        self._put_fz(inp, 'kashmir')
        self._put_advisories(inp, ['PK', 'IN'])
        self._put_esi(inp, ['PK', 'IN', 'IR'])
        self._unknown(inp, 'nuclear_posture_change')
        return self._finish(inp)

    # -------------------------------------------------------------------
    # GENERIC
    # -------------------------------------------------------------------

    def collect_generic_chokepoint_data(self, passage: str) -> Dict:
        """Collect data for any chokepoint (Suez, Malacca, etc.)."""
        inp = self._start()
        inp.data['passage'] = passage
        env = self._read('lsi:transit:volumes')
        inp.put('transit_delta_pct', transit_delta(env.value, passage) if env.present else None, env)
        score, env = self._rss_passage([passage])
        inp.put('rss_severity', score, env)
        self._put_lsi(inp)
        return self._finish(inp)

    def collect_generic_data(self, scenario_id: str = '') -> Dict:
        """Collect minimal data for generic/custom scenarios (no specific feeds)."""
        return {'scenario_id': scenario_id, 'collected_at': catalog.now_iso(), 'sources_available': [],
                '_inputs': {}}

    # -------------------------------------------------------------------
    # CHINA TRIPLE LEVERAGE (critical minerals, energy, AI)
    # -------------------------------------------------------------------

    # Matériaux à dominante chinoise suivis par le HHI temporel (Flux stratégiques)
    CHINA_DOMINATED_MATERIALS = ('NEODYMIUM', 'GALLIUM', 'GERMANIUM', 'SILICON')

    def _hhi_critical(self) -> Tuple[Optional[float], Optional[catalog.CacheEnvelope]]:
        """HHI moyen (dernière année disponible) des matériaux à dominante chinoise ; None sans série."""
        values, last_env = [], None
        for code in self.CHINA_DOMINATED_MATERIALS:
            env = self._read(f'flux:hhi_temporal:{code}')
            d = env.value if env.present else None
            series = d.get('series') if isinstance(d, dict) else None
            if series and isinstance(series[-1], dict) and _num(series[-1].get('hhi')) is not None:
                values.append(_num(series[-1]['hhi']))
                last_env = env
        return (round(sum(values) / len(values), 4) if values else None), last_env

    def _sector_dissonance(self, sectors=('rare', 'semi', 'energy')) -> Optional[float]:
        """|z| maximal du facteur Z (dissonance presse/réseaux) sur les secteurs donnés ; None si absent."""
        return facteur_z.max_abs_z(facteur_z.sectors(self._get(facteur_z.FZ_KEY)), sectors)

    def collect_china_leverage_data(self) -> Dict:
        """Collect data for the China triple leverage scenario (minerals, energy, AI)."""
        inp = self._start()

        # Mesures d'État contre la Chine et prises par elle (module des relations entre États)
        c, env, _summary = self._relations('CN')
        if c is not None:
            inp.put('relations_available', True, env)
            for name, key in (('measures_against_cn_7d', 'against_7d'), ('measures_against_cn_30d', 'against_30d'),
                              ('measures_by_cn_30d', 'by_30d'), ('eased_cn_30d', 'eased_30d'),
                              ('shifts_cn_30d', 'shifts_30d')):
                inp.put(name, c[key], env)
        else:
            inp.put('relations_available', None, env)

        # Capacité structurelle : concentration des matériaux critiques
        hhi, env = self._hhi_critical()
        inp.put('hhi_critical', hhi, env, 'flux:hhi_temporal:{material}')

        # Marchés : mines de terres rares contre semi-conducteurs
        market = self._market_entries()
        minerals = [market[s][0]['change_pct'] for s in ('REMX', 'MP') if s in market]
        semis = [market[s][0]['change_pct'] for s in ('SOXX', 'NVDA') if s in market]
        divergence = round(sum(minerals) / len(minerals) - sum(semis) / len(semis), 2) if minerals and semis else None
        inp.put('minerals_vs_semis_pct', divergence, market.get('REMX', market.get('MP', (None, None)))[1],
                'yfinance:REMX,MP,SOXX,NVDA')
        self._put_market(inp, ('brent_change_pct', 'BZ=F', 'change_pct'), ('vix', '^VIX', 'price'))

        # Couplage avec Taïwan (même acteur, mêmes semi-conducteurs)
        env = self._read('game_theory:taiwan:latest')
        taiwan = env.value if env.present else None
        inp.put('taiwan_escalation_belief', _num((taiwan or {}).get('escalation_belief'))
                if isinstance(taiwan, dict) else None, env)

        # Dissonance médiatique sectorielle (facteur Z de l'Investo-Meter)
        self._put_fz(inp, 'china_triple_leverage')
        return self._finish(inp)
