"""
Connecteur ODRE (Open Data Reseaux Energie) — eco2mix national.
Donnees temps reel du reseau electrique francais (30 min).
API OpenDataSoft v2.1, gratuite, sans authentification.
"""

import logging
import time
from datetime import datetime, timezone
from typing import Dict, List, Optional

import requests

logger = logging.getLogger(__name__)

# Sources de production electrique suivies par eco2mix
PRODUCTION_SOURCES = [
    'nucleaire', 'eolien', 'solaire', 'hydraulique',
    'gaz', 'charbon', 'bioenergies', 'fioul',
]

# Couleurs pour le frontend (coherent avec le design EMMA)
SOURCE_COLORS = {
    'nucleaire':    '#8b5cf6',
    'eolien':       '#06b6d4',
    'solaire':      '#eab308',
    'hydraulique':  '#3b82f6',
    'gaz':          '#f97316',
    'charbon':      '#6b7280',
    'bioenergies':  '#22c55e',
    'fioul':        '#ef4444',
}


class ODREEnergyConnector:
    """Connecteur eco2mix national — production, consommation, CO2."""

    BASE_URL = 'https://odre.opendatasoft.com/api/explore/v2.1/catalog/datasets'
    DATASET = 'eco2mix-national-tr'
    TIMEOUT = 30

    # Circuit breaker
    _MAX_FAILURES = 3
    _COOLDOWN_S = 900  # 15 min

    def __init__(self, timeout: int = 30):
        self.timeout = timeout
        self._session = requests.Session()
        self._session.headers.update({
            'User-Agent': 'GEOPOL-Analytics/1.0 (energy-research)',
            'Accept': 'application/json',
        })
        self._consecutive_failures = 0
        self._circuit_open_until = 0

    # ------------------------------------------------------------------
    # Fetch
    # ------------------------------------------------------------------

    def fetch_latest_national(self, hours: int = 48) -> List[Dict]:
        """Recupere les derniers enregistrements eco2mix national.

        Args:
            hours: fenetre temporelle (defaut 48h = ~96 records a 30 min)

        Returns:
            Liste de dicts tries par date_heure ASC
        """
        if self._is_circuit_open():
            logger.warning('[ODRE] Circuit breaker ouvert, skip')
            return []

        url = f'{self.BASE_URL}/{self.DATASET}/records'
        params = {
            'where': f'date_heure >= now(hours=-{hours})',
            'order_by': 'date_heure ASC',
            'limit': 100,
        }

        try:
            resp = self._session.get(url, params=params, timeout=self.timeout)
            if resp.status_code == 429:
                logger.warning('[ODRE] Rate limit 429 — backoff')
                self._record_failure()
                return []
            resp.raise_for_status()
            data = resp.json()
            results = data.get('results', [])
            records = [self._clean_record(r) for r in results if r]
            records = [r for r in records if r.get('date_heure')]
            self._consecutive_failures = 0
            logger.info('[ODRE] %d records recuperes (fenetre %dh)', len(records), hours)
            return records

        except requests.exceptions.Timeout:
            logger.warning('[ODRE] Timeout %ds', self.timeout)
            self._record_failure()
            return []
        except requests.exceptions.RequestException as e:
            logger.warning('[ODRE] Erreur requete: %s', e)
            self._record_failure()
            return []
        except (ValueError, KeyError) as e:
            logger.warning('[ODRE] Erreur parsing JSON: %s', e)
            return []

    # ------------------------------------------------------------------
    # Compute
    # ------------------------------------------------------------------

    def compute_current_mix(self, records: List[Dict]) -> Optional[Dict]:
        """Calcule le mix electrique a partir des records les plus recents.

        Returns:
            {source: pct, ..., total_production_mw, total_consumption_mw, timestamp}
        """
        if not records:
            return None

        # Moyenne des 2 derniers records pour stabilite
        recent = records[-2:] if len(records) >= 2 else records[-1:]
        mix = {}
        total_prod = 0

        for src in PRODUCTION_SOURCES:
            avg_mw = sum(r.get(src, 0) for r in recent) / len(recent)
            mix[src] = max(avg_mw, 0)
            total_prod += max(avg_mw, 0)

        # Convertir en pourcentages
        result = {}
        for src in PRODUCTION_SOURCES:
            result[src] = round(mix[src] / total_prod * 100, 1) if total_prod > 0 else 0

        avg_conso = sum(r.get('consommation', 0) for r in recent) / len(recent)
        result['total_production_mw'] = round(total_prod)
        result['total_consumption_mw'] = round(avg_conso)
        result['timestamp'] = recent[-1].get('date_heure', '')
        result['taux_co2'] = recent[-1].get('taux_co2', 0)
        result['colors'] = SOURCE_COLORS

        return result

    def compute_carbon_trend(self, records: List[Dict]) -> List[Dict]:
        """Tendance quotidienne de l'intensite carbone (gCO2/kWh).

        Returns:
            [{date, avg_co2, min_co2, max_co2}, ...]
        """
        if not records:
            return []

        by_day = {}
        for r in records:
            dt = r.get('date_heure', '')
            if not dt:
                continue
            day = dt[:10]  # YYYY-MM-DD
            co2 = r.get('taux_co2')
            if co2 is None:
                continue
            by_day.setdefault(day, []).append(co2)

        trend = []
        for day in sorted(by_day):
            vals = by_day[day]
            trend.append({
                'date': day,
                'avg_co2': round(sum(vals) / len(vals), 1),
                'min_co2': round(min(vals), 1),
                'max_co2': round(max(vals), 1),
            })
        return trend

    def compute_forecast_accuracy(self, records: List[Dict]) -> Optional[Dict]:
        """Precision des previsions J vs consommation reelle.

        Returns:
            {mape_pct, bias_mw, sample_count}
        """
        errors = []
        biases = []
        for r in records:
            actual = r.get('consommation', 0)
            forecast = r.get('prevision_j', 0)
            if actual and forecast and actual > 0:
                errors.append(abs(forecast - actual) / actual * 100)
                biases.append(forecast - actual)

        if not errors:
            return None

        return {
            'mape_pct': round(sum(errors) / len(errors), 2),
            'bias_mw': round(sum(biases) / len(biases)),
            'sample_count': len(errors),
        }

    def compute_import_export_balance(self, records: List[Dict]) -> Optional[Dict]:
        """Balance import/export physique.

        Returns:
            {net_balance_mw, is_net_exporter, avg_hourly_mw}
        """
        exchanges = [r.get('ech_physiques', 0) for r in records if r.get('ech_physiques') is not None]
        if not exchanges:
            return None

        net = sum(exchanges) / len(exchanges)
        # Convention ODRE/RTE : ech_physiques négatif = export, positif = import
        # On inverse pour que net_balance_mw positif = export (plus intuitif)
        return {
            'net_balance_mw': round(-net),
            'is_net_exporter': net < 0,
            'avg_hourly_mw': round(-net),
        }

    def compute_consumption_timeline(self, records: List[Dict]) -> List[Dict]:
        """Timeline consommation + production pour graphique.

        Returns:
            [{timestamp, consommation, production, nucleaire, eolien, solaire, ...}, ...]
        """
        timeline = []
        for r in records:
            entry = {
                'timestamp': r.get('date_heure', ''),
                'consommation': r.get('consommation', 0),
            }
            total_prod = 0
            for src in PRODUCTION_SOURCES:
                val = r.get(src, 0)
                entry[src] = val
                total_prod += max(val, 0)
            entry['production'] = round(total_prod)
            timeline.append(entry)
        return timeline

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _clean_record(self, raw: Dict) -> Dict:
        """Normalise un record OpenDataSoft."""
        cleaned = {}
        for key, val in raw.items():
            if val is None:
                cleaned[key] = 0 if key in PRODUCTION_SOURCES else val
            elif isinstance(val, (int, float)):
                cleaned[key] = val
            elif isinstance(val, str):
                # Tenter conversion numerique pour les champs de production
                if key in PRODUCTION_SOURCES or key in (
                    'consommation', 'prevision_j', 'prevision_j1',
                    'taux_co2', 'ech_physiques', 'pompage',
                ):
                    try:
                        cleaned[key] = float(val)
                    except (ValueError, TypeError):
                        cleaned[key] = 0
                else:
                    cleaned[key] = val
            else:
                cleaned[key] = val
        return cleaned

    def _is_circuit_open(self) -> bool:
        if self._consecutive_failures >= self._MAX_FAILURES:
            if time.time() < self._circuit_open_until:
                return True
            # Reset apres cooldown
            self._consecutive_failures = 0
        return False

    def _record_failure(self):
        self._consecutive_failures += 1
        if self._consecutive_failures >= self._MAX_FAILURES:
            self._circuit_open_until = time.time() + self._COOLDOWN_S
            logger.warning('[ODRE] Circuit breaker OUVERT pour %ds', self._COOLDOWN_S)

    # ------------------------------------------------------------------
    # Dataset generique
    # ------------------------------------------------------------------

    def _fetch_dataset(self, dataset_id: str, where: str = '',
                       order_by: str = '', limit: int = 100) -> List[Dict]:
        """Fetch generique pour n'importe quel dataset ODRE."""
        if self._is_circuit_open():
            return []

        url = f'{self.BASE_URL}/{dataset_id}/records'
        params = {'limit': limit}
        if where:
            params['where'] = where
        if order_by:
            params['order_by'] = order_by

        try:
            resp = self._session.get(url, params=params, timeout=self.timeout)
            if resp.status_code == 429:
                logger.warning('[ODRE] Rate limit 429 sur %s', dataset_id)
                self._record_failure()
                return []
            resp.raise_for_status()
            data = resp.json()
            self._consecutive_failures = 0
            return data.get('results', [])
        except requests.exceptions.Timeout:
            logger.warning('[ODRE] Timeout %s', dataset_id)
            self._record_failure()
            return []
        except requests.exceptions.RequestException as e:
            logger.warning('[ODRE] Erreur %s: %s', dataset_id, e)
            self._record_failure()
            return []
        except (ValueError, KeyError) as e:
            logger.warning('[ODRE] JSON parse error %s: %s', dataset_id, e)
            return []

    # ==================================================================
    # STOCKAGE GAZ — Storengy + Terega (quotidien depuis 2010)
    # ==================================================================

    DS_GAS_STOCK = 'stock-quotidien-stockages-gaz'
    DS_GAS_FLOW = 'debit-quotidien-stockages-gaz'

    def fetch_gas_storage(self, days: int = 90) -> Dict:
        """Niveaux de stockage gaz France (Storengy + Terega).

        Returns:
            {current, history: [{date, storengy_gwh, terega_gwh, total_gwh}],
             fill_rate_pct, yoy_delta_pct, trend}
        """
        where = f'date >= now(days=-{days})'
        records = self._fetch_dataset(
            self.DS_GAS_STOCK, where=where,
            order_by='date ASC', limit=100
        )
        if not records:
            return {}

        # Agrouper par date (Storengy + Terega separes)
        by_date = {}
        for r in records:
            d = r.get('date', '')
            if not d:
                continue
            day = d[:10]
            source = (r.get('source') or r.get('pits') or '').lower()
            val = r.get('stock_fin_de_journee', 0) or 0
            if day not in by_date:
                by_date[day] = {'storengy': 0, 'terega': 0}
            if 'storengy' in source:
                by_date[day]['storengy'] = val
            elif 'terega' in source or 'tere' in source:
                by_date[day]['terega'] = val

        history = []
        for day in sorted(by_date):
            s = by_date[day]
            total = s['storengy'] + s['terega']
            history.append({
                'date': day,
                'storengy_gwh': round(s['storengy'], 1),
                'terega_gwh': round(s['terega'], 1),
                'total_gwh': round(total, 1),
            })

        if not history:
            return {}

        current = history[-1]
        # Capacite max estimee ~130 TWh = 130000 GWh (France)
        MAX_CAPACITY_GWH = 130000
        fill_pct = round(current['total_gwh'] / MAX_CAPACITY_GWH * 100, 1)

        # YoY si donnees suffisantes
        yoy_delta = None
        if len(history) >= 2:
            first = history[0]['total_gwh']
            last = current['total_gwh']
            if first > 0:
                yoy_delta = round((last - first) / first * 100, 1)

        # Tendance 7 derniers jours
        trend = 'stable'
        if len(history) >= 7:
            recent_7 = [h['total_gwh'] for h in history[-7:]]
            delta_7d = recent_7[-1] - recent_7[0]
            if delta_7d > 500:
                trend = 'injection'
            elif delta_7d < -500:
                trend = 'soutirage'

        logger.info('[ODRE] Gas storage: %d jours, fill=%.1f%%', len(history), fill_pct)

        return {
            'current': current,
            'history': history,
            'fill_rate_pct': fill_pct,
            'yoy_delta_pct': yoy_delta,
            'trend': trend,
            'max_capacity_gwh': MAX_CAPACITY_GWH,
            'operators': ['Storengy', 'Terega'],
        }

    # ==================================================================
    # ECO2MIX REGIONAL — production par region et par source
    # ==================================================================

    DS_REGIONAL = 'eco2mix-regional-cons-def'

    # Regions metropolitaines
    REGIONS = {
        '84': 'Auvergne-Rhone-Alpes',
        '27': 'Bourgogne-Franche-Comte',
        '53': 'Bretagne',
        '24': 'Centre-Val de Loire',
        '94': 'Corse',
        '44': 'Grand Est',
        '32': 'Hauts-de-France',
        '11': 'Ile-de-France',
        '28': 'Normandie',
        '75': 'Nouvelle-Aquitaine',
        '76': 'Occitanie',
        '52': 'Pays de la Loire',
        '93': "Provence-Alpes-Cote d'Azur",
    }

    def fetch_regional_mix(self, hours: int = 4) -> Dict:
        """Mix electrique par region francaise (dernieres heures).

        Returns:
            {regions: [{code, name, consommation, production, mix: {src: mw}, balance}],
             national_summary: {total_conso, total_prod, regions_count},
             timestamp}
        """
        where = f'date_heure >= now(hours=-{hours})'
        records = self._fetch_dataset(
            self.DS_REGIONAL, where=where,
            order_by='date_heure DESC', limit=100
        )
        if not records:
            return {}

        # Garder le dernier timestamp par region
        latest_by_region = {}
        for r in records:
            code = r.get('code_insee_region', '')
            if not code or code in latest_by_region:
                continue
            latest_by_region[code] = r

        regions = []
        total_conso = 0
        total_prod = 0
        timestamp = ''

        for code, r in sorted(latest_by_region.items()):
            conso = self._to_float(r.get('consommation', 0))
            mix = {}
            prod = 0
            for src in PRODUCTION_SOURCES:
                val = self._to_float(r.get(src, 0))
                mix[src] = val
                prod += max(val, 0)

            balance = round(prod - conso)
            regions.append({
                'code': code,
                'name': r.get('libelle_region', self.REGIONS.get(code, code)),
                'consommation_mw': round(conso),
                'production_mw': round(prod),
                'mix': {k: round(v) for k, v in mix.items()},
                'balance_mw': balance,
                'is_exporter': balance > 0,
            })
            total_conso += conso
            total_prod += prod
            if not timestamp:
                timestamp = r.get('date_heure', '')

        logger.info('[ODRE] Regional mix: %d regions', len(regions))

        return {
            'regions': regions,
            'national_summary': {
                'total_conso_mw': round(total_conso),
                'total_prod_mw': round(total_prod),
                'regions_count': len(regions),
            },
            'timestamp': timestamp,
        }

    # ==================================================================
    # BIOMETHANE — injection capacites par trimestre
    # ==================================================================

    DS_BIOMETHANE = 'registre-biomethane-trimestre'

    def fetch_biomethane_capacity(self) -> Dict:
        """Capacites d'injection biomethane France par trimestre.

        Returns:
            {current_capacity_gwh_an, installations_count,
             history: [{trimestre, capacite_gwh_an, nb_installations}],
             growth_pct}
        """
        records = self._fetch_dataset(
            self.DS_BIOMETHANE,
            order_by='trimestre DESC', limit=50
        )
        if not records:
            return {}

        history = []
        for r in records:
            trim = r.get('trimestre', '')
            cap = self._to_float(r.get('capacite_de_production_cumulee_gwh_an',
                                       r.get('capacite', 0)))
            nb = r.get('nombre_d_installations_cumulees',
                       r.get('nb_installations', 0)) or 0

            if trim:
                history.append({
                    'trimestre': trim,
                    'capacite_gwh_an': round(cap, 1),
                    'nb_installations': nb,
                })

        # Trier chronologiquement
        history.sort(key=lambda x: x['trimestre'])

        if not history:
            return {}

        current = history[-1]
        growth = None
        if len(history) >= 5:
            yoy = history[-5]  # 4 trimestres avant = 1 an
            if yoy['capacite_gwh_an'] > 0:
                growth = round((current['capacite_gwh_an'] - yoy['capacite_gwh_an'])
                               / yoy['capacite_gwh_an'] * 100, 1)

        logger.info('[ODRE] Biomethane: %d trimestres, cap=%.1f GWh/an',
                    len(history), current['capacite_gwh_an'])

        return {
            'current_capacity_gwh_an': current['capacite_gwh_an'],
            'installations_count': current['nb_installations'],
            'history': history,
            'growth_yoy_pct': growth,
        }

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _to_float(val) -> float:
        """Conversion robuste en float."""
        if val is None:
            return 0.0
        if isinstance(val, (int, float)):
            return float(val)
        try:
            return float(val)
        except (ValueError, TypeError):
            return 0.0
