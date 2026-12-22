"""
Connecteur ACLED via HDX (Humanitarian Data Exchange)
-------------------------------------------------------
ACLED publie ses données agrégées (mois/région) sur HDX sans authentification.
- API CKAN : https://data.humdata.org/api/3/action/package_show?id=<slug>
- Données : Country / Admin1 / Month / Year / Events / Fatalities
- Mise à jour : hebdomadaire (ACLED publie chaque mardi)
- Format : XLSX (feuille "Data")

Avantage : aucune clé API, aucun token, données officielles ACLED gratuites.
Limitation : données agrégées par mois/région (pas event-level).
"""

import gzip
import io
import json
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from collections import defaultdict
from typing import Dict, Any, List, Optional

import requests

logger = logging.getLogger(__name__)

# Pays prioritaires avec leur slug HDX (nom du dataset)
HOTSPOT_COUNTRIES = {
    'Ukraine':              'ukraine-acled-conflict-data',
    'Sudan':                'sudan-acled-conflict-data',
    'Palestine':            'palestine-acled-conflict-data',
    'Myanmar':              'myanmar-acled-conflict-data',
    'DR Congo':             'democratic-republic-of-congo-acled-conflict-data',
    'Ethiopia':             'ethiopia-acled-conflict-data',
    'Somalia':              'somalia-acled-conflict-data',
    'Mali':                 'mali-acled-conflict-data',
    'Nigeria':              'nigeria-acled-conflict-data',
    'Yemen':                'yemen-acled-conflict-data',
    'Syria':                'syria-acled-conflict-data',
    'Afghanistan':          'afghanistan-acled-conflict-data',
    'Iraq':                 'iraq-acled-conflict-data',
    'Iran':                 'iran-acled-conflict-data',
    'Haiti':                'haiti-acled-conflict-data',
    'Burkina Faso':         'burkina-faso-acled-conflict-data',
    'Niger':                'niger-acled-conflict-data',
    'South Sudan':          'south-sudan-acled-conflict-data',
    'Mozambique':           'mozambique-acled-conflict-data',
    'Libya':                'libya-acled-conflict-data',
}

# Noms des mois EN → numéro
MONTH_MAP = {
    'January': 1, 'February': 2, 'March': 3, 'April': 4,
    'May': 5, 'June': 6, 'July': 7, 'August': 8,
    'September': 9, 'October': 10, 'November': 11, 'December': 12,
}

HDX_API = 'https://data.humdata.org/api/3/action'

# Fichiers ACLED publiés par pays : political_violence (événements et victimes),
# civilian_targeting, demonstration (manifestations et émeutes, sans victimes)
DEFAULT_KIND = 'political_violence'

# Pays prioritaires pour le chargement initial (les plus actifs — chargés en premier)
PRIORITY_HOTSPOTS = [
    'Ukraine', 'Palestine', 'Sudan', 'Myanmar',
    'DR Congo', 'Ethiopia', 'Yemen', 'Syria',
]


class ACLEDHDXConnector:
    """
    Récupère les données ACLED via HDX sans authentification.
    Cache disque persistant (JSON gzip) + mémoire L1 pour éviter les téléchargements.
    Les fichiers XLSX sont parsés puis stockés sur SSD — au restart, seule
    la fraîcheur est vérifiée (données HDX mises à jour ~1×/semaine).
    """

    PROVIDER = 'HDX (fichiers XLSX)'

    # Données HDX mises à jour 1×/semaine (mardi) — TTL disque 24h suffit
    DISK_CACHE_TTL = 24 * 3600   # 24h avant re-téléchargement
    MEMORY_CACHE_TTL = 6 * 3600  # 6h avant relecture disque

    def __init__(self, cache_dir: str = None):
        self.session = requests.Session()
        self.session.headers.update({'User-Agent': 'GEOPOL-Analytics/1.0'})
        self._cache: Dict[str, Any] = {}   # L1 mémoire {country: {'data': [...], 'ts': float}}
        self._cache_dir = cache_dir or os.path.join('instance', 'hdx_cache')
        os.makedirs(self._cache_dir, exist_ok=True)

    # ------------------------------------------------------------------
    # Méthodes publiques
    # ------------------------------------------------------------------

    def get_recent_conflicts(self, months: int = 3, countries: Optional[List[str]] = None) -> Dict[str, Any]:
        """
        Retourne un résumé des conflits actifs pour les N derniers mois.

        Args:
            months: Fenêtre temporelle (défaut 3 mois)
            countries: Liste de pays à inclure (défaut: HOTSPOT_COUNTRIES)

        Returns:
            {success, total_events, total_fatalities, top_countries, by_country, events_sample}
        """
        target = countries or list(HOTSPOT_COUNTRIES.keys())
        cutoff_year, cutoff_month = self._cutoff(months)

        all_rows: List[Dict] = []
        errors = []

        # Téléchargements parallèles (4 workers max pour ne pas surcharger HDX)
        def _fetch_country(country):
            rows = self._get_country_data(country)
            return country, [
                r for r in rows
                if self._in_window(r.get('Year'), r.get('Month'), cutoff_year, cutoff_month)
                and (r.get('Events', 0) or 0) > 0
            ]

        with ThreadPoolExecutor(max_workers=3) as pool:
            futures = {pool.submit(_fetch_country, c): c for c in target}
            for future in as_completed(futures, timeout=400):
                country = futures[future]
                try:
                    _, recent = future.result(timeout=60)
                    all_rows.extend(recent)
                except Exception as e:
                    logger.debug(f"[HDX] {country}: {e}")
                    errors.append(country)

        if not all_rows:
            return {
                'success': False,
                'error': 'Aucune donnée récupérée depuis HDX',
                'total_events': 0,
                'events': [],
                'errors': errors,
            }

        # Agréger par pays
        by_country: Dict[str, Dict] = defaultdict(lambda: {'events': 0, 'fatalities': 0, 'regions': set()})
        for r in all_rows:
            c = r.get('Country', 'Unknown')
            by_country[c]['events']    += int(r.get('Events', 0) or 0)
            by_country[c]['fatalities'] += int(r.get('Fatalities', 0) or 0)
            if r.get('Admin1'):
                by_country[c]['regions'].add(r['Admin1'])

        top_countries = sorted(
            [{'country': k, 'count': v['events'], 'fatalities': v['fatalities'],
              'regions': list(v['regions'])[:5]}
             for k, v in by_country.items()],
            key=lambda x: x['count'], reverse=True
        )

        # Construire un échantillon d'événements (1 par région active la plus récente)
        events_sample = self._build_events_sample(all_rows, top_countries[:10])

        total_events     = sum(r.get('Events', 0) or 0 for r in all_rows)
        total_fatalities = sum(r.get('Fatalities', 0) or 0 for r in all_rows)

        logger.info(f"[HDX ACLED] {total_events} événements / {total_fatalities} victimes "
                    f"({len(by_country)} pays, {months} mois)")

        return {
            'success':          True,
            'source':           'ACLED via HDX (données officielles)',
            'period_months':    months,
            'total_events':     total_events,
            'total_fatalities': total_fatalities,
            'top_countries':    top_countries[:15],
            'by_country':       {k: {'events': v['events'], 'fatalities': v['fatalities']}
                                  for k, v in by_country.items()},
            'events_sample':    events_sample,
            'countries_loaded': len(by_country),
            'countries_error':  errors,
            'updated_at':       datetime.now().isoformat(),
        }

    def get_country_summary(self, country: str, months: int = 6) -> Dict[str, Any]:
        """Résumé détaillé pour un pays spécifique."""
        try:
            rows = self._get_country_data(country)
            cutoff_year, cutoff_month = self._cutoff(months)
            recent = [
                r for r in rows
                if self._in_window(r.get('Year'), r.get('Month'), cutoff_year, cutoff_month)
            ]

            by_month: Dict[str, int] = defaultdict(int)
            by_region: Dict[str, int] = defaultdict(int)
            total_events = 0
            total_fatalities = 0

            for r in recent:
                ev = int(r.get('Events', 0) or 0)
                ft = int(r.get('Fatalities', 0) or 0)
                if ev > 0:
                    key = f"{r.get('Year')}-{str(MONTH_MAP.get(r.get('Month',''), 0)).zfill(2)}"
                    by_month[key] += ev
                    by_region[r.get('Admin1', 'Unknown')] += ev
                    total_events    += ev
                    total_fatalities += ft

            return {
                'success':          True,
                'country':          country,
                'period_months':    months,
                'total_events':     total_events,
                'total_fatalities': total_fatalities,
                'by_month':         dict(sorted(by_month.items())),
                'top_regions':      sorted(
                    [{'region': k, 'events': v} for k, v in by_region.items()],
                    key=lambda x: x['events'], reverse=True
                )[:10],
                'updated_at':       datetime.now().isoformat(),
            }
        except Exception as e:
            logger.error(f"[HDX] get_country_summary({country}): {e}")
            return {'success': False, 'error': str(e), 'country': country}

    # ------------------------------------------------------------------
    # Méthodes internes
    # ------------------------------------------------------------------

    # ------------------------------------------------------------------
    # Cache disque persistant (JSON gzip)
    # ------------------------------------------------------------------

    def _disk_cache_path(self, country: str, kind: str = DEFAULT_KIND) -> str:
        """Chemin du fichier cache pour un pays (fichier « violence politique » par défaut)."""
        safe_name = country.lower().replace(' ', '_').replace(',', '')
        suffix = '' if kind == DEFAULT_KIND else f'__{kind}'
        return os.path.join(self._cache_dir, f'hdx_{safe_name}{suffix}.json.gz')

    def _disk_as_of(self, country: str, kind: str = DEFAULT_KIND) -> Optional[str]:
        """Date (UTC, ISO) du téléchargement que le cache disque conserve, None sans cache."""
        path = self._disk_cache_path(country, kind)
        if not os.path.exists(path):
            return None
        return datetime.utcfromtimestamp(os.path.getmtime(path)).isoformat()

    def _load_from_disk(self, country: str, kind: str = DEFAULT_KIND, any_age: bool = False) -> Optional[List[Dict]]:
        """Charge les données depuis le cache disque si frais (< DISK_CACHE_TTL), ou quel que soit son âge avec
        `any_age` (repli quand HDX refuse le téléchargement : de vraies données, datées)."""
        path = self._disk_cache_path(country, kind)
        if not os.path.exists(path):
            return None
        try:
            age = time.time() - os.path.getmtime(path)
            if age > self.DISK_CACHE_TTL and not any_age:
                return None  # Expiré — re-télécharger
            with gzip.open(path, 'rt', encoding='utf-8') as f:
                rows = json.load(f)
            logger.info(f"[HDX] {country}: {len(rows)} lignes chargées depuis disque (âge: {int(age/3600)}h)")
            return rows
        except Exception as e:
            logger.warning(f"[HDX] Erreur lecture cache disque {country}: {e}")
            return None

    def _save_to_disk(self, country: str, rows: List[Dict], kind: str = DEFAULT_KIND):
        """Sauvegarde les données parsées sur disque (JSON gzip)."""
        path = self._disk_cache_path(country, kind)
        try:
            with gzip.open(path, 'wt', encoding='utf-8') as f:
                json.dump(rows, f, ensure_ascii=False)
            logger.debug(f"[HDX] {country}: {len(rows)} lignes sauvegardées sur disque")
        except Exception as e:
            logger.warning(f"[HDX] Erreur sauvegarde cache disque {country}: {e}")

    # ------------------------------------------------------------------
    # Récupération données avec cache L1 mémoire + L2 disque + L3 réseau
    # ------------------------------------------------------------------

    def _get_country_data(self, country: str, kind: str = DEFAULT_KIND) -> List[Dict]:
        """
        Récupère les données pour un pays avec hiérarchie de cache :
        L1 mémoire (6h) → L2 disque gzip (24h) → L3 téléchargement HDX
        kind : fichier HDX (« political_violence » par défaut, « demonstration »...).
        """
        key = country if kind == DEFAULT_KIND else f'{country}|{kind}'
        # L1 — mémoire
        cached = self._cache.get(key)
        if cached and time.time() - cached['ts'] < self.MEMORY_CACHE_TTL:
            return cached['data']

        # L2 — disque
        rows = self._load_from_disk(country, kind)
        if rows is not None:
            self._cache[key] = {'data': rows, 'ts': time.time(), 'as_of': self._disk_as_of(country, kind)}
            return rows

        # L3 — téléchargement réseau ; s'il est refusé, le cache disque quel que soit son âge, avec sa date (depuis le
        # 02/11/2026, HDX oppose au serveur un contrôle anti-robot : 202, x-amzn-waf-action: challenge ; audit,
        # addendum 78). Sans cache, l'échec remonte.
        try:
            rows = self._download_country(country, kind)
        except Exception as e:
            rows = self._load_from_disk(country, kind, any_age=True)
            if rows is None:
                raise
            as_of = self._disk_as_of(country, kind)
            logger.warning('[HDX] %s : téléchargement impossible (%s) ; données du cache du %s', country, e, as_of)
            self._cache[key] = {'data': rows, 'ts': time.time(), 'as_of': as_of}
            return rows
        self._save_to_disk(country, rows, kind)
        self._cache[key] = {'data': rows, 'ts': time.time(), 'as_of': datetime.utcnow().isoformat()}
        return rows

    def data_as_of(self, country: str, kind: str = DEFAULT_KIND) -> Optional[str]:
        """Date (UTC, ISO) du téléchargement d'où viennent les données servies pour ce pays, None si aucune."""
        key = country if kind == DEFAULT_KIND else f'{country}|{kind}'
        return (self._cache.get(key) or {}).get('as_of')

    def get_monthly_totals(self, country: str, kind: str = DEFAULT_KIND) -> Dict:
        """Totaux mensuels du pays, toutes régions confondues :
        {(année, mois): {'events': n, 'fatalities': n}}."""
        totals: Dict = {}
        for r in self._get_country_data(country, kind):
            try:
                ym = (int(r.get('Year')), MONTH_MAP[str(r.get('Month', '')).strip()])
            except (TypeError, ValueError, KeyError):
                continue
            t = totals.setdefault(ym, {'events': 0, 'fatalities': 0})
            t['events'] += int(r.get('Events', 0) or 0)
            t['fatalities'] += int(r.get('Fatalities', 0) or 0)
        return totals

    def _download_country(self, country: str, kind: str = DEFAULT_KIND) -> List[Dict]:
        """Télécharge et parse les données XLSX depuis HDX."""
        slug = HOTSPOT_COUNTRIES.get(country)
        if not slug:
            slug = f"{country.lower().replace(' ', '-').replace(',', '')}-acled-conflict-data"

        # Récupérer les métadonnées du dataset via CKAN
        r = self.session.get(f'{HDX_API}/package_show', params={'id': slug}, timeout=(5, 12))
        if not r.ok:
            raise ValueError(f"Dataset HDX introuvable pour {country} (slug: {slug})")

        item = r.json().get('result', {})
        resources = item.get('resources', [])

        # Préférer "political_violence" (plus complet que "civilian_targeting")
        xlsx_url = None
        for res in resources:
            name = res.get('name', '').lower()
            fmt  = res.get('format', '').upper()
            if fmt in ('XLSX', 'XLS') and kind in name:
                xlsx_url = res['url']
                break

        # Repli sur un autre fichier seulement pour le fichier par défaut : des
        # manifestations ne doivent jamais être lues dans un fichier de violence
        if not xlsx_url and resources and kind == DEFAULT_KIND:
            xlsx_url = next((r['url'] for r in resources if r.get('format', '').upper() in ('XLSX', 'XLS')), None)

        if not xlsx_url:
            raise ValueError(f"Aucun XLSX trouvé pour {country}")

        logger.info(f"[HDX] Téléchargement {country}: {xlsx_url[-60:]}")
        r2 = self.session.get(xlsx_url, timeout=(10, 25), allow_redirects=True)
        if not r2.ok:
            raise ValueError(f"Téléchargement échoué ({r2.status_code})")

        rows = self._parse_xlsx(r2.content)
        logger.info(f"[HDX] {country}: {len(rows)} lignes téléchargées depuis HDX")
        return rows

    def _parse_xlsx(self, content: bytes) -> List[Dict]:
        """Parse le XLSX ACLED HDX (feuille 'Data')."""
        try:
            import openpyxl
        except ImportError:
            raise ImportError("openpyxl requis : pip install openpyxl")

        wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        # La feuille de données s'appelle 'Data', les autres sont 'TOU'
        sheet_name = 'Data' if 'Data' in wb.sheetnames else wb.sheetnames[-1]
        ws = wb[sheet_name]

        rows_iter = ws.iter_rows(values_only=True)
        headers = [str(v).strip() if v else '' for v in next(rows_iter)]

        rows = []
        for row in rows_iter:
            if not any(v for v in row):
                continue
            d = dict(zip(headers, row))
            # Normaliser les types
            d['Events']     = int(d.get('Events', 0) or 0)
            d['Fatalities'] = int(d.get('Fatalities', 0) or 0)
            rows.append(d)

        wb.close()
        return rows

    def _cutoff(self, months: int):
        """Retourne (year, month) du seuil N mois en arrière."""
        dt = datetime.now() - timedelta(days=months * 30)
        return dt.year, dt.month

    def _in_window(self, year, month_str, cutoff_year, cutoff_month) -> bool:
        """Vérifie si (year, month_str) est dans la fenêtre temporelle."""
        try:
            y = int(year)
            m = MONTH_MAP.get(str(month_str), 0)
            if m == 0:
                return False
            return (y, m) >= (cutoff_year, cutoff_month)
        except (TypeError, ValueError):
            return False

    def _build_events_sample(self, rows: List[Dict], top_countries: List[Dict]) -> List[Dict]:
        """
        Construit un échantillon d'événements représentatifs
        (1 par région active par pays, mois le plus récent).
        """
        # Index les données par (country, admin1, year, month)
        by_country_region: Dict = defaultdict(lambda: defaultdict(lambda: {'events': 0, 'fatalities': 0, 'year': 0, 'month': 0}))

        for r in rows:
            c     = r.get('Country', 'Unknown')
            a1    = r.get('Admin1', 'Unknown')
            ev    = r.get('Events', 0) or 0
            ft    = r.get('Fatalities', 0) or 0
            y     = int(r.get('Year', 0) or 0)
            m     = MONTH_MAP.get(r.get('Month', ''), 0)
            if ev > 0:
                entry = by_country_region[c][a1]
                if (y, m) > (entry['year'], entry['month']):
                    entry.update({'events': ev, 'fatalities': ft, 'year': y, 'month': m})
                else:
                    entry['events']    += ev
                    entry['fatalities'] += ft

        # Générer l'échantillon (top régions par pays)
        top_country_names = {tc['country'] for tc in top_countries}
        sample = []
        for country in top_country_names:
            regions = by_country_region.get(country, {})
            # Trier les régions par nb d'events décroissant
            for region, stats in sorted(regions.items(), key=lambda x: x[1]['events'], reverse=True)[:3]:
                if stats['events'] > 0:
                    sample.append({
                        'id':         f"hdx_{country}_{region}".replace(' ', '_').lower(),
                        'event_type': 'Political Violence',
                        'country':    country,
                        'location':   region,
                        'date':       f"{stats['year']}-{str(stats['month']).zfill(2)}",
                        'fatalities': stats['fatalities'],
                        'description': f"{stats['events']} événements violents en {region} ({country})",
                        'source':     'ACLED / HDX',
                        'latitude':   None,
                        'longitude':  None,
                    })

        sample.sort(key=lambda x: x.get('fatalities', 0), reverse=True)
        return sample[:30]


def get_acled_hdx_connector() -> ACLEDHDXConnector:
    return ACLEDHDXConnector()


__all__ = ['ACLEDHDXConnector', 'get_acled_hdx_connector', 'HOTSPOT_COUNTRIES']
