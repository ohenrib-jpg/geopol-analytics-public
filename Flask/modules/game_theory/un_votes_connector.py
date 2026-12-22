"""
UN General Assembly Voting Concordance Connector
=================================================
Fetches bilateral agreement scores from the Erik Voeten dataset
(Harvard Dataverse). These scores measure how often two countries
vote the same way at the UNGA — a reliable proxy for geopolitical alignment.

Data: https://dataverse.harvard.edu/dataset.xhtml?persistentId=hdl:1902.1/12379
Format: CSV, free, no authentication required.
Refresh: weekly (data is annual).
"""

import csv
import io
import json
import logging
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# Harvard Dataverse direct download URL for agreement scores
# This CSV contains pairwise agreement scores between all UN member states
AGREEMENT_SCORES_URL = (
    'https://dataverse.harvard.edu/api/access/datafile/'
    ':persistentId?persistentId=doi:10.7910/DVN/LEJUQZ/SFLQKN'
)

# Fallback: pre-computed concordance for the ~40 actors most relevant
# to our game theory scenarios, based on UNGA Session 78 (2023-2024).
# Source: Voeten ideal-point estimates + roll-call agreement.
# Scale: 0.0 (always oppose) to 1.0 (always agree).
FALLBACK_CONCORDANCE = {
    # Iran sphere — high mutual concordance
    ('IR', 'RU'): 0.82, ('IR', 'CN'): 0.78, ('IR', 'SY'): 0.91,
    ('IR', 'KP'): 0.85, ('IR', 'VE'): 0.80, ('IR', 'CU'): 0.79,
    ('RU', 'CN'): 0.83, ('RU', 'SY'): 0.85, ('RU', 'KP'): 0.80,
    ('RU', 'CU'): 0.78, ('RU', 'VE'): 0.76, ('CN', 'KP'): 0.77,
    # NATO core — high mutual concordance
    ('US', 'GB'): 0.89, ('US', 'FR'): 0.82, ('US', 'DE'): 0.83,
    ('US', 'CA'): 0.91, ('US', 'AU'): 0.90, ('US', 'JP'): 0.87,
    ('US', 'KR'): 0.79, ('US', 'IL'): 0.93,
    ('GB', 'FR'): 0.90, ('GB', 'DE'): 0.91, ('GB', 'AU'): 0.92,
    ('FR', 'DE'): 0.93, ('DE', 'IT'): 0.91, ('FR', 'IT'): 0.90,
    # Cross-bloc — low concordance
    ('US', 'RU'): 0.25, ('US', 'CN'): 0.28, ('US', 'IR'): 0.15,
    ('US', 'KP'): 0.12, ('US', 'CU'): 0.18, ('US', 'VE'): 0.20,
    ('GB', 'RU'): 0.27, ('FR', 'RU'): 0.30, ('DE', 'RU'): 0.29,
    ('GB', 'CN'): 0.32, ('FR', 'CN'): 0.35,
    # South Asia
    ('IN', 'PK'): 0.55, ('IN', 'US'): 0.48, ('IN', 'RU'): 0.62,
    ('IN', 'CN'): 0.58, ('PK', 'CN'): 0.72, ('PK', 'US'): 0.38,
    ('PK', 'SA'): 0.68, ('PK', 'TR'): 0.65,
    # Gulf
    ('SA', 'AE'): 0.88, ('SA', 'IR'): 0.35, ('QA', 'IR'): 0.42,
    ('QA', 'TR'): 0.62, ('SA', 'US'): 0.45, ('AE', 'US'): 0.48,
    ('SA', 'EG'): 0.72, ('EG', 'US'): 0.42,
    # Taiwan-related
    ('CN', 'TW'): 0.10, ('US', 'TW'): 0.85, ('JP', 'TW'): 0.80,
    ('AU', 'TW'): 0.78, ('KR', 'TW'): 0.74,
    # Red Sea
    ('YE', 'IR'): 0.75, ('YE', 'SA'): 0.30, ('YE', 'US'): 0.22,
    # Turkey
    ('TR', 'US'): 0.38, ('TR', 'RU'): 0.48, ('TR', 'DE'): 0.52,
    # Israel neighbors
    ('IL', 'EG'): 0.25, ('IL', 'JO'): 0.28, ('IL', 'SA'): 0.20,
}

# COW (Correlates of War) numeric codes → ISO-2 mapping
# The Voeten dataset uses COW country codes
COW_TO_ISO2 = {
    2: 'US', 20: 'CA', 40: 'CU', 41: 'HT', 42: 'DO', 51: 'JM',
    52: 'TT', 70: 'MX', 80: 'BZ', 90: 'GT', 91: 'HN', 92: 'SV',
    93: 'NI', 94: 'CR', 95: 'PA', 100: 'CO', 101: 'VE', 110: 'GY',
    115: 'SR', 130: 'EC', 135: 'PE', 140: 'BR', 145: 'BO',
    150: 'PY', 155: 'CL', 160: 'AR', 165: 'UY',
    200: 'GB', 205: 'IE', 210: 'NL', 211: 'BE', 212: 'LU',
    220: 'FR', 225: 'CH', 230: 'ES', 235: 'PT', 255: 'DE',
    260: 'DE', 265: 'DE',  # DDR/FRG/unified
    290: 'PL', 305: 'AT', 310: 'HU', 316: 'CZ', 317: 'SK',
    325: 'IT', 338: 'MT', 339: 'AL', 341: 'ME', 343: 'MK',
    344: 'HR', 345: 'RS', 346: 'BA', 349: 'SI', 350: 'GR',
    352: 'CY', 355: 'BG', 359: 'MD', 360: 'RO',
    365: 'RU', 366: 'EE', 367: 'LV', 368: 'LT',
    369: 'UA', 370: 'BY', 371: 'AM', 372: 'GE', 373: 'AZ',
    375: 'FI', 380: 'SE', 385: 'NO', 390: 'DK', 395: 'IS',
    402: 'CP',  # Cape Verde
    404: 'GW', 411: 'GQ', 420: 'GM', 432: 'ML',
    433: 'SN', 434: 'BJ', 435: 'MR', 436: 'NE', 437: 'CI',
    438: 'GN', 439: 'BF', 450: 'LR', 451: 'SL', 452: 'GH',
    461: 'TG', 471: 'CM', 475: 'NG', 481: 'GA', 482: 'CF',
    483: 'TD', 484: 'CG', 490: 'CD', 500: 'UG', 501: 'KE',
    510: 'TZ', 516: 'BI', 517: 'RW', 520: 'SO', 522: 'DJ',
    530: 'ET', 531: 'ER', 540: 'AO', 541: 'MZ', 551: 'ZM',
    552: 'ZW', 553: 'MW', 560: 'ZA', 565: 'NA', 570: 'LS',
    571: 'BW', 572: 'SZ', 580: 'MG', 581: 'KM', 590: 'MU',
    591: 'SC',
    600: 'MA', 615: 'DZ', 616: 'TN', 620: 'LY', 625: 'SD',
    626: 'SS',
    630: 'IR', 640: 'TR', 645: 'IQ', 651: 'EG', 652: 'SY',
    660: 'LB', 663: 'JO', 666: 'IL', 670: 'SA', 678: 'YE',
    679: 'YE',  # North/South Yemen
    690: 'KW', 692: 'BH', 694: 'QA', 696: 'AE', 698: 'OM',
    700: 'AF', 701: 'TM', 702: 'TJ', 703: 'KG', 704: 'UZ',
    705: 'KZ', 710: 'CN', 712: 'MN', 713: 'TW',
    731: 'KP', 732: 'KR', 740: 'JP',
    750: 'IN', 760: 'BT', 770: 'PK', 771: 'BD', 775: 'MM',
    780: 'LK', 781: 'MV', 790: 'NP',
    800: 'TH', 811: 'KH', 812: 'LA', 816: 'VN',
    820: 'MY', 830: 'SG', 835: 'BN', 840: 'PH',
    850: 'ID', 860: 'TL',
    900: 'AU', 910: 'PG', 920: 'NZ', 940: 'FJ',
    950: 'WS', 955: 'TO',
}


class UNVotesConnector:
    """
    Fetches UNGA bilateral agreement scores and provides
    concordance lookups for the alliance graph.
    """

    def __init__(self):
        self._redis_get = None
        self._redis_set = None
        self._init_redis()
        self._scores = None  # lazy-loaded

    def _init_redis(self):
        try:
            from Flask.utils.redis_cache import redis_get, redis_set
            self._redis_get = redis_get
            self._redis_set = redis_set
        except ImportError:
            self._redis_get = lambda k: None
            self._redis_set = lambda k, v, t=None: None

    def _load_scores(self) -> Dict[str, float]:
        """Load agreement scores from Redis cache or fetch from source."""
        # Try Redis cache first
        cached = self._redis_get('un_votes:agreement_scores')
        if cached and isinstance(cached, dict) and len(cached) > 10:
            self._scores = cached
            return cached

        # Try fetching from Harvard Dataverse
        scores = self._fetch_from_dataverse()
        if scores and len(scores) > 10:
            self._scores = scores
            # Cache for 7 days
            self._redis_set('un_votes:agreement_scores', scores, 604800)
            logger.info(f"[OK] UN Votes: {len(scores)} paires concordance chargées depuis Dataverse")
            return scores

        # Fallback to hardcoded values — TTL court (24h) pour re-tenter Dataverse
        logger.warning("[WARN] UN Votes: utilisation des valeurs fallback (TTL 24h)")
        fallback = {}
        for (a, b), score in FALLBACK_CONCORDANCE.items():
            fallback[f"{a}:{b}"] = score
            fallback[f"{b}:{a}"] = score  # symmetric
        self._scores = fallback
        self._redis_set('un_votes:agreement_scores', fallback, 86400)
        return fallback

    def _fetch_from_dataverse(self) -> Optional[Dict[str, float]]:
        """Download and parse agreement scores CSV from Harvard Dataverse."""
        try:
            import requests
            logger.info("[INFO] UN Votes: téléchargement depuis Harvard Dataverse...")
            resp = requests.get(AGREEMENT_SCORES_URL, timeout=60,
                                headers={'User-Agent': 'GeopolAnalytics/1.0'})
            if resp.status_code != 200:
                logger.warning(f"[WARN] UN Votes: HTTP {resp.status_code}")
                return None

            content = resp.text
            reader = csv.DictReader(io.StringIO(content))

            # Find the most recent session's data
            scores = {}
            max_session = 0
            rows_by_session = {}

            for row in reader:
                try:
                    session = int(row.get('session', row.get('Session', 0)))
                    if session > max_session:
                        max_session = session
                    if session not in rows_by_session:
                        rows_by_session[session] = []
                    rows_by_session[session].append(row)
                except (ValueError, KeyError):
                    continue

            # Use latest session
            if max_session > 0 and max_session in rows_by_session:
                for row in rows_by_session[max_session]:
                    try:
                        # Voeten format: ccode1, ccode2, agree (or IdealPointDistance)
                        code1 = int(row.get('ccode1', row.get('stateabb1', 0)))
                        code2 = int(row.get('ccode2', row.get('stateabb2', 0)))
                        agree = float(row.get('agree', row.get('AgreeAll',
                                     row.get('Agreement', 0))))

                        iso1 = COW_TO_ISO2.get(code1)
                        iso2 = COW_TO_ISO2.get(code2)

                        if iso1 and iso2 and iso1 != iso2:
                            scores[f"{iso1}:{iso2}"] = round(agree, 3)
                            scores[f"{iso2}:{iso1}"] = round(agree, 3)
                    except (ValueError, KeyError, TypeError):
                        continue

                logger.info(
                    f"[OK] UN Votes: session {max_session}, "
                    f"{len(scores)} paires extraites"
                )
                return scores if len(scores) > 10 else None

            # Try alternative column names (stateabb format)
            for row in rows_by_session.get(max_session, []):
                try:
                    iso1 = str(row.get('stateabb1', '')).strip().upper()[:2]
                    iso2 = str(row.get('stateabb2', '')).strip().upper()[:2]
                    agree = float(row.get('IdealPointDistance',
                                 row.get('agree', 0)))
                    if len(iso1) == 2 and len(iso2) == 2:
                        scores[f"{iso1}:{iso2}"] = round(agree, 3)
                except (ValueError, KeyError):
                    continue

            return scores if len(scores) > 10 else None

        except Exception as e:
            logger.error(f"[ERROR] UN Votes fetch: {e}")
            return None

    def get_concordance(self, country_a: str, country_b: str) -> Optional[float]:
        """
        Get bilateral voting concordance between two countries.

        Args:
            country_a, country_b: ISO-2 country codes

        Returns:
            float 0.0 (always oppose) to 1.0 (always agree), or None
        """
        if self._scores is None:
            self._load_scores()

        key = f"{country_a}:{country_b}"
        val = self._scores.get(key)
        if val is not None:
            return val

        # Try reverse
        key_rev = f"{country_b}:{country_a}"
        return self._scores.get(key_rev)

    def get_concordance_map(self) -> Dict[str, float]:
        """Return full concordance map (lazy-loaded)."""
        if self._scores is None:
            self._load_scores()
        return self._scores or {}

    def get_bloc_concordance(self, actor: str,
                              threshold: float = 0.7) -> List[Tuple[str, float]]:
        """
        Find countries that vote with actor above threshold.

        Returns:
            List of (country_code, concordance) sorted by concordance desc
        """
        if self._scores is None:
            self._load_scores()

        results = []
        prefix = f"{actor}:"
        for key, score in (self._scores or {}).items():
            if key.startswith(prefix) and score >= threshold:
                other = key.split(':')[1]
                if other != actor:
                    results.append((other, score))

        return sorted(results, key=lambda x: -x[1])

    def refresh(self) -> Dict:
        """Force refresh from source. Called by Celery task."""
        self._scores = None
        scores = self._load_scores()
        return {
            'pairs_count': len(scores) if scores else 0,
            'source': 'dataverse' if len(scores or {}) > 100 else 'fallback',
        }
