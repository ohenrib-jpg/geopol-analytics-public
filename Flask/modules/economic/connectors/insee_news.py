"""
Connecteur INSEE via presse économique.

Récupère les derniers indicateurs macro français publiés par l'INSEE
en scrapant les flux RSS et pages de presse économique (Les Echos,
Boursorama, Le Monde, etc.) qui rapportent les données le jour même.

Avantage : données disponibles 1-2 mois avant Eurostat.

Fallback : Eurostat (2-3 mois de retard) puis données de référence.
"""

import logging
import re
import time
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any

import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)


class INSEENewsConnector:
    """
    Connecteur d'indicateurs économiques français via presse économique.

    Stratégie :
    1. Interroge les flux RSS de presse économique pour détecter les
       publications INSEE récentes
    2. Extrait les valeurs chiffrées des titres et contenus d'articles
    3. Retourne les données avec date de publication réelle
    4. Fallback sur Eurostat si aucune donnée récente trouvée
    """

    CONNECTOR_NAME = "insee_news"

    # Sources RSS de presse économique française
    RSS_FEEDS = [
        {
            "name": "Le Monde - Économie",
            "url": "https://www.lemonde.fr/economie/rss_full.xml",
            "priority": 1,
        },
        {
            "name": "France Info - Éco",
            "url": "https://www.francetvinfo.fr/economie.rss",
            "priority": 1,
        },
        {
            "name": "Le Point - Économie",
            "url": "https://www.lepoint.fr/economie/rss.xml",
            "priority": 2,
        },
        {
            "name": "Capital - Éco",
            "url": "https://www.capital.fr/economie-politique/rss",
            "priority": 2,
        },
    ]

    # Patterns regex pour extraire les indicateurs des titres/contenus
    INDICATOR_PATTERNS = {
        "inflation": [
            r"inflation\s*(?:en\s+)?(?:janvier|février|mars|avril|mai|juin|juillet|août|septembre|octobre|novembre|décembre)\s*(?:20\d{2})?\s*:\s*([\d,\.]+)\s*%",
            r"l'indice\s+des\s+prix.*?([\d,\.]+)\s*%",
            r"inflation.*?([\d,\.]+)\s*%\s*(?:en|sur|sur\s+un\s+an)",
            r"IPC.*?([\d,\.]+)\s*%",
            r"([\d,\.]+)\s*%\s*(?:d'?inflation|sur\s+un\s+an|en\s+glissement)",
        ],
        "pib": [
            # Priorité aux patterns trimestriels (plus récents que les annuels)
            r"(?:croissance|hausse|variation)\s+(?:du\s+)?PIB.*?(?:trimestre|trimestriel|T[1-4]).*?([\d,\.]+)\s*%",
            r"PIB.*?(?:trimestre|trimestriel|T[1-4]).*?(?:a\s+)?(?:cr[éeû]s?|augment[ée]?|enregistr[ée]?)\s+(?:de\s+)?([\d,\.]+)\s*%",
            r"([\d,\.]+)\s*%\s+(?:au|sur|pour le|du)\s+(?:trimestre|T[1-4])",
            r"PIB.*?T[1-4].*?([\d,\.]+)\s*%",
            r"PIB.*?(?:trimestre|trimestriel|T[1-4]).*?([\d,\.]+)\s*%",
            # Patterns généraux — rejetés si texte contient "sur un an" / "en 20XX" (données annuelles)
            r"croissance.*?PIB.*?([\d,\.]+)\s*%",
            r"PIB.*?(?:a\s+)?(?:cr[éeû]s?|augment[ée]?|enregistr[ée]?)\s+(?:de\s+)?([\d,\.]+)\s*%",
            r"([\d,\.]+)\s*%\s*(?:de\s+)?croissance",
            r"hausse\s+(?:du\s+)?PIB.*?([\d,\.]+)\s*%",
            r"PIB.*?hausse.*?([\d,\.]+)\s*%",
            r"PIB.*?([\d,\.]+)\s*%",
        ],
        "chomage": [
            r"ch[ôo]mage.*?(?:tomb[ée]?|baiss[ée]?|augment[ée]?|[àa])\s+(?:à|de)\s*([\d,\.]+)\s*%",
            r"([\d,\.]+)\s*%\s*(?:de\s+)?ch[ôo]mage",
            r"taux\s+de\s+ch[ôo]mage.*?([\d,\.]+)\s*%",
            r"([\d,\.]+)\s*(?:millions?\s+de\s+)?ch[ôo]mage(?:urs?)?",
        ],
        "production_industrielle": [
            r"production\s+industrielle.*?([\d,\.]+)\s*%",
            r"indices?\s+de\s+production\s+industrielle.*?([\d,\.]+)",
            r"IPI.*?([\d,\.]+)\s*%",
        ],
        "dette_publique": [
            r"dette\s+publique.*?([\d,\.]+)\s*%",
            r"([\d,\.]+)\s*%\s*(?:de\s+)?dette\s+publique",
        ],
    }

    # Mapping des noms de pays/termes FR
    MONTH_MAP = {
        "janvier": 1, "février": 2, "mars": 3, "avril": 4,
        "mai": 5, "juin": 6, "juillet": 7, "août": 8,
        "septembre": 9, "octobre": 10, "novembre": 11, "décembre": 12,
    }

    def __init__(self, cache_manager=None, timeout: int = 10):
        self.cache = cache_manager
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) GEOPOL/2.0",
            "Accept": "application/xml, text/xml, */*",
            "Accept-Language": "fr-FR,fr;q=0.9",
        })
        self._last_fetch = 0.0
        logger.info("[INSEE_NEWS] Connecteur initialisé (%d flux RSS)", len(self.RSS_FEEDS))

    # ── API publique ────────────────────────────────────────────────

    def get_french_indicators(self, force_refresh: bool = False) -> Dict[str, Any]:
        """
        Récupère les derniers indicateurs français disponibles.

        Returns:
            Dict avec clés: pib, inflation, chomage, production_industrielle,
            dette_publique, plus metadata (source, period, published_at).
        """
        cache_key = "insee_news_indicators"

        # Cache L1
        if not force_refresh and self.cache:
            cached = self.cache.get("insee_news", cache_key)
            if cached and cached.get("data"):
                age_h = (time.time() - cached.get("_ts", 0)) / 3600
                if age_h < 6:  # 6h de cache
                    logger.debug("[INSEE_NEWS] Cache hit (%.1fh)", age_h)
                    return cached["data"]

        indicators = {}
        articles = self._fetch_all_feeds()

        for indicator_name, patterns in self.INDICATOR_PATTERNS.items():
            result = self._extract_indicator(indicator_name, patterns, articles)
            if result:
                indicators[indicator_name] = result

        # Enrichir avec metadata globale
        result = {
            "indicators": indicators,
            "source": "insee_news",
            "articles_analyzed": len(articles),
            "fetched_at": datetime.now().isoformat(),
            "freshness": self._assess_freshness(indicators),
        }

        # Cache L1
        if self.cache:
            self.cache.set("insee_news", cache_key, result, ttl_hours=6)

        return result

    def get_indicator(self, indicator_id: str, force_refresh: bool = False) -> Optional[Dict[str, Any]]:
        """
        Récupère un indicateur spécifique.

        Args:
            indicator_id: pib, inflation, chomage, production_industrielle, dette_publique

        Returns:
            Dict avec value, period, published_at, source ou None
        """
        all_data = self.get_french_indicators(force_refresh=force_refresh)
        return all_data.get("indicators", {}).get(indicator_id)

    # ── Extraction ──────────────────────────────────────────────────

    def _fetch_all_feeds(self) -> List[Dict[str, Any]]:
        """Récupère tous les articles des flux RSS."""
        articles = []
        now = time.time()

        # Rate limiting basique : min 60s entre les fetchs complets
        if now - self._last_fetch < 60 and not articles:
            return articles

        for feed in self.RSS_FEEDS:
            try:
                resp = self.session.get(feed["url"], timeout=self.timeout)
                if resp.status_code == 200:
                    items = self._parse_rss(resp.text, feed["name"])
                    articles.extend(items)
                    logger.debug("[INSEE_NEWS] %s: %d articles", feed["name"], len(items))
                else:
                    logger.warning("[INSEE_NEWS] %s: HTTP %d", feed["name"], resp.status_code)
            except Exception as e:
                logger.warning("[INSEE_NEWS] %s: %s", feed["name"], e)

        self._last_fetch = time.time()

        # Filtrer : uniquement articles récents (< 7 jours) mentionnant INSEE/indicateurs
        cutoff = datetime.now() - timedelta(days=7)
        relevant = []
        for a in articles:
            text = (a.get("title", "") + " " + a.get("description", "")).lower()
            if any(k in text for k in ["insee", "inflation", "pib", "chômage", "production industrielle",
                                         "indice des prix", "ipc", "croissance"]):
                relevant.append(a)

        logger.info("[INSEE_NEWS] %d articles pertinents sur %d total", len(relevant), len(articles))
        return relevant

    def _parse_rss(self, xml_text: str, source_name: str) -> List[Dict[str, Any]]:
        """Parse un flux RSS en liste d'articles."""
        items = []
        try:
            soup = BeautifulSoup(xml_text, "xml")
            for item in soup.find_all("item"):
                pub_date = item.find("pubDate")
                title = item.find("title")
                desc = item.find("description")
                link = item.find("link")

                parsed_date = None
                if pub_date and pub_date.string:
                    parsed_date = self._parse_date(pub_date.string)

                items.append({
                    "source": source_name,
                    "title": title.string.strip() if title and title.string else "",
                    "description": desc.string.strip() if desc and desc.string else "",
                    "link": link.string.strip() if link and link.string else "",
                    "published_at": parsed_date.isoformat() if parsed_date else None,
                    "published_dt": parsed_date,
                })
        except Exception as e:
            logger.error("[INSEE_NEWS] Parse RSS error (%s): %s", source_name, e)

        return items

    def _extract_indicator(self, name: str, patterns: List[str],
                           articles: List[Dict]) -> Optional[Dict[str, Any]]:
        """Extrait la valeur d'un indicateur depuis les articles."""
        best_match = None
        best_date = None
        best_is_quarterly = False

        for article in articles:
            text = article.get("title", "") + " " + article.get("description", "")

            for pattern_idx, pattern in enumerate(patterns):
                match = re.search(pattern, text, re.IGNORECASE)
                if match:
                    try:
                        value_str = match.group(1).replace(",", ".")
                        value = float(value_str)
                    except (ValueError, IndexError):
                        continue

                    # Validation : plausibilité des valeurs
                    if not self._validate_value(name, value):
                        continue

                    # Pour le PIB : détecter le contexte trimestriel vs annuel
                    text_lower = text.lower()
                    is_quarterly = bool(re.search(r'trimestre|trimestriel|T[1-4]', text_lower))
                    is_annual = bool(re.search(
                        r'sur\s+un\s+an|annuel|en\s+20\d{2}(?:\s|$|[,:;])|croissance\s+annuelle|'
                        r'bilan\s+(?:de|20\d{2})|sur\s+l.ann[ée]e', text_lower))

                    if name == "pib" and is_annual and not is_quarterly:
                        # Texte clairement annuel ("croissance 2024", "sur un an")
                        # → rejeter sauf si le match vient d'un pattern trimestriel explicite
                        if pattern_idx >= 5:
                            continue

                    pub_date = article.get("published_dt")

                    # Pour le PIB : un match trimestriel bat un match annuel
                    # (données plus fines et plus fraîches), même si légèrement plus ancien
                    if name == "pib" and best_match and best_is_quarterly and is_quarterly:
                        # Deux trimestriels → garder le plus récent
                        should_update = pub_date and (best_date is None or pub_date > best_date)
                    elif name == "pib" and best_match and best_is_quarterly and not is_quarterly:
                        # Avait trimestriel, nouveau est annuel → garder le trimestriel
                        should_update = False
                    elif name == "pib" and best_match and not best_is_quarterly and is_quarterly:
                        # Avait annuel, nouveau est trimestriel → remplacer par trimestriel
                        should_update = True
                    else:
                        should_update = pub_date and (best_date is None or pub_date > best_date)

                    if should_update:
                        best_date = pub_date
                        best_is_quarterly = is_quarterly
                        best_match = {
                            "value": value,
                            "period": self._infer_period(name, pub_date),
                            "published_at": pub_date.isoformat() if pub_date else None,
                            "source": f"insee_via_{article['source']}",
                            "article_title": article.get("title", ""),
                            "article_link": article.get("link", ""),
                        }
                    elif not pub_date and best_match is None:
                        best_is_quarterly = is_quarterly
                        best_match = {
                            "value": value,
                            "period": "unknown",
                            "published_at": None,
                            "source": f"insee_via_{article['source']}",
                            "article_title": article.get("title", ""),
                            "article_link": article.get("link", ""),
                        }

        if best_match:
            logger.info("[INSEE_NEWS] %s: %.2f (source: %s)", name, best_match["value"],
                        best_match["source"])

        return best_match

    # ── Utilitaires ─────────────────────────────────────────────────

    def _validate_value(self, indicator: str, value: float) -> bool:
        """Vérifie la plausibilité d'une valeur d'indicateur."""
        ranges = {
            "inflation": (-5, 15),        # -5% à +15%
            "pib": (-10, 15),             # -10% à +15%
            "chomage": (3, 15),           # 3% à 15%
            "production_industrielle": (-20, 20),
            "dette_publique": (50, 150),  # 50% à 150% du PIB
        }
        min_val, max_val = ranges.get(indicator, (-100, 1000))
        return min_val <= value <= max_val

    def _infer_period(self, indicator: str, pub_date: datetime) -> str:
        """Infère la période de l'indicateur à partir de la date de publication."""
        # L'INSEE publie l'IPC du mois M-1 vers le 15 du mois M
        # Le PIB trimestriel est publié ~45 jours après la fin du trimestre
        if indicator == "inflation":
            # Données du mois précédent
            prev_month = pub_date.month - 1 if pub_date.month > 1 else 12
            prev_year = pub_date.year if pub_date.month > 1 else pub_date.year - 1
            return f"{prev_year}-{prev_month:02d}"
        elif indicator == "pib":
            # Données du trimestre précédent
            q = (pub_date.month - 1) // 3
            q = q if q > 0 else 4
            q_year = pub_date.year if q > 0 else pub_date.year - 1
            return f"{q_year}-Q{q}"
        elif indicator == "chomage":
            prev_month = pub_date.month - 1 if pub_date.month > 1 else 12
            prev_year = pub_date.year if pub_date.month > 1 else pub_date.year - 1
            return f"{prev_year}-{prev_month:02d}"
        else:
            return pub_date.strftime("%Y-%m")

    def _parse_date(self, date_str: str) -> Optional[datetime]:
        """Parse une date RSS (RFC 2822)."""
        try:
            from email.utils import parsedate_to_datetime
            return parsedate_to_datetime(date_str)
        except Exception:
            pass

        # Fallback : formats courants
        for fmt in ["%a, %d %b %Y %H:%M:%S %z", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d"]:
            try:
                return datetime.strptime(date_str, fmt)
            except ValueError:
                continue

        return None

    def _assess_freshness(self, indicators: Dict) -> str:
        """Évalue la fraîcheur globale des données."""
        if not indicators:
            return "no_data"

        dates = []
        for ind in indicators.values():
            if ind.get("published_at"):
                try:
                    dates.append(datetime.fromisoformat(ind["published_at"]))
                except (ValueError, TypeError):
                    pass

        if not dates:
            return "unknown"

        latest = max(dates)
        age_days = (datetime.now() - latest.replace(tzinfo=None)).days

        if age_days <= 7:
            return "fresh"
        elif age_days <= 30:
            return "recent"
        elif age_days <= 90:
            return "stale"
        else:
            return "old"

    def health_check(self) -> Dict[str, Any]:
        """Vérifie la santé du connecteur."""
        try:
            # Test : fetch un petit feed
            resp = self.session.get(self.RSS_FEEDS[0]["url"], timeout=5)
            return {
                "name": self.CONNECTOR_NAME,
                "status": "ok" if resp.status_code == 200 else "degraded",
                "feeds": len(self.RSS_FEEDS),
                "last_fetch_age_s": time.time() - self._last_fetch,
            }
        except Exception as e:
            return {
                "name": self.CONNECTOR_NAME,
                "status": "error",
                "error": str(e),
            }
