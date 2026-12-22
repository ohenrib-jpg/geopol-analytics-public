"""
Service NASA GIBS (Global Imagery Browse Services).

Construit les URLs WMTS des couches GIBS, datées de ce que GIBS sert réellement.

Les tuiles restent chargées par le navigateur (Leaflet). Le serveur ne fait qu'une vérification légère par produit et
par date : une requête HEAD sur la tuile 0/0/0, dont l'en-tête `layer-time-actual` donne l'heure de l'image servie
(audit satellite du 07/12/2026, constat B7 ; PR S5). Avec le temps `default`, GIBS sert sa dernière image : on lit ainsi
la dernière date d'un produit, sans les 6,4 Mo des capacités WMTS. Essais du 08/12/2026 : une HEAD répond en 0,2 s ;
`default` donne le 02/12/2026 pour MODIS Terra (série arrêtée), le 09/11/2026 pour le NDVI Aqua de 16 jours, l'image
de la dernière dizaine de minutes pour les géostationnaires ; une date sans image répond 404 ; une date seule, sur un
produit à pas de 10 minutes, sert l'image de 00:00 UTC.

Le début de la série d'un produit quotidien ou composite vient de son domaine temporel (`DescribeDomains` de GIBS),
lu une fois par jour et partagé entre les workers (audit satellite, reste de 0.4). Essais du 08/12/2026 : 400 à 1 000
octets, 0,2 à 0,4 s ; VIIRS NOAA-20 servi depuis le 05/01/2018, NOAA-21 depuis le 10/02/2023, Aqua depuis le
03/07/2002, NDVI Aqua depuis le 04/07/2002, GHRSST depuis le 01/06/2002, NDVI NOAA-20 depuis le 22/09/2025, chacun avec
ses jours manquants. Seul le début est pris dans le domaine ; la dernière date reste celle de l'image servie, lue par
la HEAD. Les deux peuvent porter le lendemain UTC : le 08/12 vers 21:40 UTC, GIBS servait déjà une journée partielle du
09/12 pour l'Aqua, la neige et NOAA-21.
"""

import logging
import re
import threading
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional

logger = logging.getLogger(__name__)


def _fr(date_iso: Optional[str]) -> str:
    """AAAA-MM-JJ → JJ/MM/AAAA (messages du panneau)."""
    if not date_iso:
        return 'inconnue'
    y, m, d = date_iso[:10].split('-')
    return f'{d}/{m}/{y}'


def _parse_utc(value: str) -> Optional[datetime]:
    """Heure ISO de GIBS (`2026-12-08T18:40:00Z`) en datetime UTC ; None si elle ne se lit pas."""
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except (AttributeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


_DATE = re.compile(r'^\d{4}-\d{2}-\d{2}')


def first_date_of_domain(xml_text: str) -> Optional[str]:
    """Première date (AAAA-MM-JJ) du domaine temporel d'une réponse `DescribeDomains` ; None si elle ne se lit pas.

    Le domaine est une liste d'intervalles `début/fin/pas` (ou d'instants) séparés par des virgules, chaque coupure
    étant une période sans image : `2018-01-05/2018-02-21/P1D,2018-02-24/…`.
    """
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return None
    for dim in root.iter():
        if not dim.tag.endswith('DimensionDomain'):
            continue
        ident = next((e.text for e in dim if e.tag.endswith('Identifier')), None)
        domain = next((e.text for e in dim if e.tag.endswith('Domain')), None)
        if (ident or '').strip() != 'time' or not domain:
            continue
        starts = [part.strip().split('/')[0][:10] for part in domain.split(',')]
        starts = [d for d in starts if _DATE.match(d)]
        return min(starts) if starts else None
    return None


class SharedStore:
    """Cache Redis partagé entre les workers (`Flask.utils.redis_cache`) ; un échec de lecture ou d'écriture vaut
    absence, et la valeur sera relue sur GIBS."""

    def get(self, key: str):
        try:
            from Flask.utils.redis_cache import redis_get
            return redis_get(key)
        except Exception as e:
            logger.debug("[GIBS] lecture %s impossible : %s", key, e.__class__.__name__)
            return None

    def set(self, key: str, value, ttl: int) -> None:
        try:
            from Flask.utils.redis_cache import redis_set
            redis_set(key, value, ttl=ttl)
        except Exception as e:
            logger.debug("[GIBS] écriture %s impossible : %s", key, e.__class__.__name__)


class _ProcessStore:
    """Cache du seul processus (tests, ou service construit sans cache partagé)."""

    def __init__(self):
        self._values = {}

    def get(self, key: str):
        return self._values.get(key)

    def set(self, key: str, value, ttl: int) -> None:
        self._values[key] = value


class GIBSService:
    """URLs WMTS NASA GIBS, avec la date servie lue sur GIBS."""

    WMTS_BASE = "https://gibs.earthdata.nasa.gov/wmts/epsg3857/best"
    PROBE_TIMEOUT_S = 4
    PROBE_TTL = timedelta(minutes=10)
    PROBE_CACHE_MAX = 512
    DOMAIN_TTL = timedelta(hours=24)
    DOMAIN_KEY = 'sat:gibs:domain:{product}:{tms}'

    def __init__(self, session=None, now: Optional[Callable[[], datetime]] = None, store=None):
        """
        Args:
            session: objet offrant `head(url, timeout=...)` et `get(url, timeout=...)` (par défaut, le module
                `requests`) ;
            now: horloge UTC (tests) ;
            store: cache des domaines temporels, offrant `get(clé)` et `set(clé, valeur, ttl)` ; `SharedStore()` pour
                le partager entre les workers, sinon le cache du seul processus.
        """
        self._session = session
        self._now = now or (lambda: datetime.now(timezone.utc))
        self._probes = {}
        self._lock = threading.Lock()
        self._store = store if store is not None else _ProcessStore()

    def _http(self):
        if self._session is not None:
            return self._session
        import requests
        return requests

    # ── Adresses ────────────────────────────────────────────────────────────────────────────────────────────────

    def build_wmts_url(self, gibs_product: str, date: str,
                       gibs_format: str = 'jpg',
                       tilematrixset: str = 'GoogleMapsCompatible_Level9') -> str:
        """URL template WMTS ({z}/{y}/{x} pour Leaflet) ; `date` est une date (AAAA-MM-JJ) ou une heure ISO."""
        return (
            f"{self.WMTS_BASE}/{gibs_product}/default/{date}/"
            f"{tilematrixset}/{{z}}/{{y}}/{{x}}.{gibs_format}"
        )

    def get_latest_date(self, offset_days: int = 1) -> str:
        """Date du jour moins `offset_days` (UTC)."""
        return (self._now() - timedelta(days=offset_days)).strftime('%Y-%m-%d')

    def validate_date(self, date: str) -> bool:
        """Date AAAA-MM-JJ bien formée. Les bornes viennent de GIBS, produit par produit : le début de la série
        (`first_date`) et la dernière image servie, qui peut porter le lendemain UTC (journée partielle)."""
        try:
            datetime.strptime(date, '%Y-%m-%d')
        except (TypeError, ValueError):
            return False
        return True

    # ── Vérification de ce que GIBS sert ────────────────────────────────────────────────────────────────────────

    def served_time(self, product: str, tilematrixset: str, fmt: str, time: str = 'default') -> dict:
        """Ce que GIBS sert pour `product` au temps `time` (date, heure ISO ou `default` pour la dernière image).

        Returns:
            {'status': 'served', 'time': '2026-12-08T00:00:00Z'} : image servie, heure lue dans `layer-time-actual` ;
            {'status': 'no_data'} : GIBS répond 404, aucune image à ce temps ;
            {'status': 'unverified', 'reason': ...} : GIBS injoignable ou réponse sans heure ; rien n'est affirmé.
        Seules les deux premières réponses sont gardées en cache (dix minutes).
        """
        key = (product, tilematrixset, fmt, time)
        now = self._now()
        with self._lock:
            hit = self._probes.get(key)
            if hit and now - hit[0] < self.PROBE_TTL:
                return dict(hit[1])
        url = f"{self.WMTS_BASE}/{product}/default/{time}/{tilematrixset}/0/0/0.{fmt}"
        try:
            resp = self._http().head(url, timeout=self.PROBE_TIMEOUT_S)
        except Exception as e:  # réseau, délai : la date n'est pas vérifiée, et le dit
            logger.warning("[GIBS] Vérification impossible pour %s (%s) : %s", product, time, e.__class__.__name__)
            return {'status': 'unverified', 'reason': f'GIBS injoignable ({e.__class__.__name__})'}
        if resp.status_code == 404:
            result = {'status': 'no_data'}
        elif resp.status_code == 200 and resp.headers.get('layer-time-actual'):
            result = {'status': 'served', 'time': resp.headers.get('layer-time-actual')}
        elif resp.status_code == 200:
            return {'status': 'unverified', 'reason': "GIBS n'a pas transmis l'heure de l'image"}
        else:
            return {'status': 'unverified', 'reason': f'GIBS a répondu {resp.status_code}'}
        with self._lock:
            if len(self._probes) >= self.PROBE_CACHE_MAX:
                self._probes.clear()
            self._probes[key] = (now, result)
        return dict(result)

    def first_date(self, product: str, tilematrixset: str) -> dict:
        """Début de la série de `product` : première date du domaine temporel servi par GIBS (`DescribeDomains`).

        Lu au plus une fois par jour et par produit, dans le cache partagé ; une lecture plus ancienne que 24 h (repli
        SQLite du cache, par exemple) est relue. Seules les lectures réussies sont gardées.

        Returns:
            {'status': 'read', 'first_date': 'AAAA-MM-JJ', 'read_at': heure ISO de la lecture} ;
            {'status': 'unverified', 'reason': ...} : GIBS injoignable ou réponse illisible ; aucun début n'est affirmé.
        """
        key = self.DOMAIN_KEY.format(product=product, tms=tilematrixset)
        now = self._now()
        cached = self._store.get(key)
        if isinstance(cached, dict) and cached.get('first_date'):
            read_at = _parse_utc(str(cached.get('read_at')))
            if read_at is not None and timedelta(0) <= now - read_at < self.DOMAIN_TTL:
                return {'status': 'read', 'first_date': cached['first_date'], 'read_at': cached['read_at']}
        url = f"{self.WMTS_BASE}/1.0.0/{product}/default/{tilematrixset}/all/all.xml"
        try:
            resp = self._http().get(url, timeout=self.PROBE_TIMEOUT_S)
        except Exception as e:
            logger.warning("[GIBS] Domaine temporel de %s illisible : %s", product, e.__class__.__name__)
            return {'status': 'unverified', 'reason': f'GIBS injoignable ({e.__class__.__name__})'}
        if resp.status_code != 200:
            return {'status': 'unverified', 'reason': f'domaine temporel refusé par GIBS ({resp.status_code})'}
        first = first_date_of_domain(resp.text)
        if first is None:
            return {'status': 'unverified', 'reason': 'domaine temporel de GIBS sans date lisible'}
        entry = {'first_date': first, 'read_at': now.strftime('%Y-%m-%dT%H:%M:%SZ')}
        self._store.set(key, entry, int(self.DOMAIN_TTL.total_seconds()))
        return {'status': 'read', **entry}

    # ── Couche du catalogue ─────────────────────────────────────────────────────────────────────────────────────

    def get_wmts_url_for_layer(self, layer_data: dict, date: Optional[str] = None) -> dict:
        """URL WMTS d'une couche GIBS du catalogue, datée de l'image servie.

        - Produit à pas de 10 minutes (`gibs_time_step`, géostationnaires) : la dernière image, l'heure dans l'adresse.
        - Mosaïque fixe (`date_support` faux) : adresse sans date, comme GIBS la sert ; la date de la mosaïque est dite.
        - Produit quotidien ou composite : la date demandée (par défaut la veille, dernière journée complète des
          produits de fauchée), jamais au-delà de la dernière image servie ; la date de l'image servie est dite (un
          composite de 16 jours sert l'image du début de sa période). Le début de la série (`first_date`) est lu dans
          le domaine temporel de GIBS : une date antérieure est un échec dit, sans requête à GIBS.

        Returns:
            dict avec url_template, date (date de l'image servie, ou date demandée si la vérification a échoué), time
            (heure de l'image, produits à pas de 10 minutes), requested_date, latest_date, served_check
            ('verified' | 'unverified'), unverified_reason, stale_series (dernière image plus ancienne que le délai
            habituel du produit), max_age_days / max_age_hours, max_zoom, format, product, first_date (début de la
            série, produits quotidiens et composites ; None s'il n'a pas été lu) et first_date_reason (pourquoi).
            Ou, sans image : error ('no_data_for_date' | 'no_data'), message, requested_date, latest_date, first_date.
        """
        product = layer_data.get('gibs_product', '')
        fmt = layer_data.get('gibs_format', 'jpg')
        tms = layer_data.get('gibs_tilematrixset', 'GoogleMapsCompatible_Level9')
        out = {
            'max_zoom': layer_data.get('gibs_max_zoom', 9), 'format': fmt, 'product': product,
            'date': None, 'time': None, 'requested_date': date if date and self.validate_date(date) else None,
            'latest_date': None, 'served_check': 'unverified', 'unverified_reason': None, 'stale_series': False,
            'max_age_days': layer_data.get('gibs_max_age_days'), 'max_age_hours': layer_data.get('gibs_max_age_hours'),
            'first_date': None, 'first_date_reason': None, 'vintage_label': None,
        }
        latest = self.served_time(product, tms, fmt, 'default')
        if latest['status'] == 'no_data':
            return {**out, 'error': 'no_data', 'message': "GIBS ne sert aucune image de ce produit"}
        latest_time = latest.get('time')
        if latest_time:
            out['latest_date'] = latest_time[:10]

        # Produits à pas de 10 minutes : la dernière image
        if layer_data.get('gibs_time_step'):
            out['requested_date'] = None
            if latest['status'] != 'served':
                out.update(url_template=self.build_wmts_url(product, 'default', fmt, tms),
                           unverified_reason=latest['reason'])
                return out
            out.update(url_template=self.build_wmts_url(product, latest_time, fmt, tms), date=latest_time[:10],
                       time=latest_time, served_check='verified')
            max_h = layer_data.get('gibs_max_age_hours')
            image_at = _parse_utc(latest_time)
            out['stale_series'] = bool(max_h is not None and image_at is not None
                                       and self._now() - image_at > timedelta(hours=max_h))
            return out

        # Mosaïque fixe : adresse sans date
        if not layer_data.get('date_support', False):
            out['requested_date'] = None
            out['url_template'] = (f"{self.WMTS_BASE}/{product}/default/"
                                   f"{tms}/{{z}}/{{y}}/{{x}}.{fmt}")
            # Une référence datée par son millésime (`vintage_label` du catalogue) n'a pas de date d'image ; un temps
            # postérieur à l'an prochain est le temps fictif d'une couche intemporelle (2899-12-31 pour GPW, essai du
            # 09/12/2026, audit satellite § 29), jamais une date à afficher.
            out['vintage_label'] = layer_data.get('vintage_label')
            if latest['status'] == 'served':
                out['served_check'] = 'verified'
                if not out['vintage_label'] and int(latest_time[:4]) <= self._now().year + 1:
                    out['date'] = latest_time[:10]
                else:
                    out['latest_date'] = None
            else:
                out['unverified_reason'] = latest['reason']
            return out

        # Produit quotidien ou composite
        target = out['requested_date'] or self.get_latest_date(offset_days=1)
        domain = self.first_date(product, tms)
        if domain['status'] == 'read':
            out['first_date'] = domain['first_date']
            if target < out['first_date']:
                return {**out, 'requested_date': target, 'error': 'no_data_for_date',
                        'message': (f"Aucune image GIBS pour le {_fr(target)} : "
                                    f"la série commence le {_fr(out['first_date'])}")}
        else:
            out['first_date_reason'] = domain['reason']
        if latest['status'] != 'served':
            out.update(url_template=self.build_wmts_url(product, target, fmt, tms), date=target,
                       unverified_reason=latest['reason'])
            return out
        if target >= out['latest_date']:
            served = latest_time
        else:
            probe = self.served_time(product, tms, fmt, target)
            if probe['status'] == 'no_data':
                return {**out, 'requested_date': target, 'error': 'no_data_for_date',
                        'message': (f"Aucune image GIBS pour le {_fr(target)} "
                                    f"(dernière date servie : {_fr(out['latest_date'])})")}
            if probe['status'] != 'served':
                out.update(url_template=self.build_wmts_url(product, target, fmt, tms), date=target,
                           unverified_reason=probe['reason'])
                return out
            served = probe['time']
        out.update(url_template=self.build_wmts_url(product, served[:10], fmt, tms), date=served[:10],
                   served_check='verified')
        max_d = layer_data.get('gibs_max_age_days')
        age_days = (self._now().date() - datetime.strptime(out['latest_date'], '%Y-%m-%d').date()).days
        out['stale_series'] = bool(max_d is not None and age_days > max_d)
        return out
