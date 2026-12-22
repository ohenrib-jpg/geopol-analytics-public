"""
Connecteur abuse.ch — Threat Intelligence (MalwareBazaar + ThreatFox + URLhaus)
Source: https://abuse.ch (Universite de Berne, Suisse)
Auth: cle gratuite via https://auth.abuse.ch/
3 APIs complementaires, meme auth-key :
  - MalwareBazaar : echantillons malware, familles, tags APT
  - ThreatFox : IOCs structures avec attribution APT + confiance
  - URLhaus : URLs malveillantes actives par tag/signature

Refresh recommande : 1x/jour (Beat queue data)
"""

import requests
import logging
import os
from datetime import datetime
from typing import Dict, Any, List, Optional
from collections import Counter

logger = logging.getLogger(__name__)

# Import du cache intelligent
try:
    from .security_cache import cached_connector_method
    CACHE_ENABLED = True
except ImportError:
    CACHE_ENABLED = False
    cached_connector_method = lambda source: lambda func: func


# Tags APT connus pour le mapping ThreatFox/MalwareBazaar → groupes
APT_TAG_MAPPING = {
    'apt28': {'name': 'APT28 (Fancy Bear)', 'country': 'RUS', 'targets': ['OTAN', 'Europe', 'USA']},
    'apt29': {'name': 'APT29 (Cozy Bear)', 'country': 'RUS', 'targets': ['USA', 'Europe', 'gouvernements']},
    'apt41': {'name': 'APT41 (Winnti)', 'country': 'CHN', 'targets': ['tech', 'sante', 'jeux video']},
    'lazarus': {'name': 'Lazarus Group', 'country': 'PRK', 'targets': ['finance', 'crypto', 'defense']},
    'kimsuky': {'name': 'Kimsuky', 'country': 'PRK', 'targets': ['Coree du Sud', 'USA', 'think tanks']},
    'turla': {'name': 'Turla (Snake)', 'country': 'RUS', 'targets': ['gouvernements', 'defense', 'ambassades']},
    'sandworm': {'name': 'Sandworm', 'country': 'RUS', 'targets': ['Ukraine', 'energie', 'infrastructure']},
    'mustangpanda': {'name': 'Mustang Panda', 'country': 'CHN', 'targets': ['Asie du Sud-Est', 'Europe', 'gouvernements']},
    'ta505': {'name': 'TA505', 'country': 'RUS', 'targets': ['finance', 'retail', 'sante']},
    'emotet': {'name': 'Emotet (Mealybug)', 'country': None, 'targets': ['email', 'finance', 'entreprises']},
    'cobalt': {'name': 'Cobalt Group', 'country': 'RUS', 'targets': ['banques', 'ATM', 'finance']},
    'gamaredon': {'name': 'Gamaredon', 'country': 'RUS', 'targets': ['Ukraine', 'gouvernement']},
    'charming_kitten': {'name': 'Charming Kitten (APT35)', 'country': 'IRN', 'targets': ['dissidents', 'journalistes', 'USA']},
    'muddywater': {'name': 'MuddyWater', 'country': 'IRN', 'targets': ['Moyen-Orient', 'gouvernements']},
    'sidewinder': {'name': 'SideWinder', 'country': 'IND', 'targets': ['Pakistan', 'Chine', 'defense']},
    'oceanlotus': {'name': 'OceanLotus (APT32)', 'country': 'VNM', 'targets': ['dissidents', 'entreprises', 'ASEAN']},
    'scattered_spider': {'name': 'Scattered Spider', 'country': None, 'targets': ['telecom', 'tech', 'finance']},
    'blackcat': {'name': 'BlackCat (ALPHV)', 'country': None, 'targets': ['ransomware', 'multi-secteur']},
    'lockbit': {'name': 'LockBit', 'country': None, 'targets': ['ransomware', 'multi-secteur']},
    'clop': {'name': 'Cl0p', 'country': None, 'targets': ['ransomware', 'supply chain']},
    'rhysida': {'name': 'Rhysida', 'country': None, 'targets': ['ransomware', 'sante', 'education']},
    'akira': {'name': 'Akira', 'country': None, 'targets': ['ransomware', 'PME', 'VPN']},
    'volt_typhoon': {'name': 'Volt Typhoon', 'country': 'CHN', 'targets': ['infrastructure critique US', 'telecom']},
    'salt_typhoon': {'name': 'Salt Typhoon', 'country': 'CHN', 'targets': ['telecom US', 'FAI']},
}


class AbuseCHConnector:
    """
    Connecteur unifie abuse.ch — MalwareBazaar + ThreatFox + URLhaus.
    Fournit une vue consolidee des menaces cyber actives.
    """

    BAZAAR_URL = "https://mb-api.abuse.ch/api/v1/"
    THREATFOX_URL = "https://threatfox-api.abuse.ch/api/v1/"
    URLHAUS_URL = "https://urlhaus-api.abuse.ch/v1"

    def __init__(self):
        self._auth_key = os.getenv('ABUSECH_API_KEY', '')
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'GEOPOL-Analytics/1.0 (+https://geopolanalytics.fr)',
            'Accept': 'application/json',
        })
        if self._auth_key:
            self.session.headers['Auth-Key'] = self._auth_key
            logger.info("[abuse.ch] API key configuree")
        else:
            logger.warning("[abuse.ch] Pas de ABUSECH_API_KEY — certaines requetes echoueront")
        self.timeout = 30

    # ══════════════════════════════════════════════════
    #  API PUBLIQUE — methodes agregees
    # ══════════════════════════════════════════════════

    def get_threat_overview(self) -> Dict[str, Any]:
        """
        Vue consolidee des menaces cyber actives.
        Combine ThreatFox (IOCs + APT) + MalwareBazaar (familles) + URLhaus (URLs).
        """
        results = {
            'success': True,
            'timestamp': datetime.now().isoformat(),
            'source': 'abuse.ch (MalwareBazaar + ThreatFox + URLhaus)',
            'donnees_reelles': True,
        }

        # 1. ThreatFox — IOCs recents avec attribution APT
        tf = self._fetch_threatfox_recent(days=3)
        results['threatfox'] = tf

        # 2. MalwareBazaar — familles malware actives
        mb = self._fetch_bazaar_recent()
        results['malware_bazaar'] = mb

        # 3. URLhaus — URLs malveillantes recentes (stats)
        uh = self._fetch_urlhaus_recent()
        results['urlhaus'] = uh

        # 4. Synthese APT — groupes actifs detectes
        active_groups = self._extract_active_apt_groups(tf, mb)
        results['active_apt_groups'] = active_groups

        # 5. Stats globales
        results['stats'] = {
            'iocs_last_3_days': tf.get('count', 0),
            'malware_families_active': mb.get('families_count', 0),
            'malicious_urls_recent': uh.get('count', 0),
            'apt_groups_detected': len(active_groups),
        }

        return results

    def get_active_apt_groups(self) -> Dict[str, Any]:
        """
        Retourne les groupes APT detectes dans les IOCs recents.
        Enrichi avec le mapping APT_TAG_MAPPING (pays, cibles).
        """
        tf = self._fetch_threatfox_recent(days=7)
        mb = self._fetch_bazaar_recent()
        groups = self._extract_active_apt_groups(tf, mb)

        return {
            'success': True,
            'timestamp': datetime.now().isoformat(),
            'source': 'abuse.ch ThreatFox + MalwareBazaar',
            'donnees_reelles': True,
            'groups': groups,
            'total': len(groups),
        }

    def get_malware_families(self) -> Dict[str, Any]:
        """Familles de malware les plus actives (dernieres 48h)."""
        mb = self._fetch_bazaar_recent()
        return {
            'success': True,
            'timestamp': datetime.now().isoformat(),
            'source': 'abuse.ch MalwareBazaar',
            'donnees_reelles': True,
            'families': mb.get('top_families', []),
            'total_samples': mb.get('count', 0),
        }

    def search_apt_tag(self, tag: str) -> Dict[str, Any]:
        """Recherche IOCs par tag APT dans ThreatFox."""
        return self._threatfox_taginfo(tag)

    # ══════════════════════════════════════════════════
    #  ThreatFox — IOCs structures
    # ══════════════════════════════════════════════════

    def _fetch_threatfox_recent(self, days: int = 3) -> Dict[str, Any]:
        """Recupere les IOCs recents depuis ThreatFox."""
        try:
            resp = self.session.post(
                self.THREATFOX_URL,
                json={"query": "get_iocs", "days": min(days, 7)},
                timeout=self.timeout
            )
            resp.raise_for_status()
            data = resp.json()

            if data.get('query_status') != 'ok':
                logger.warning(f"[ThreatFox] Status: {data.get('query_status')}")
                return {'success': False, 'count': 0, 'error': data.get('query_status')}

            iocs = data.get('data', [])

            # Agreger par malware et par tag
            malware_counter = Counter()
            tag_counter = Counter()
            threat_types = Counter()
            confidence_sum = 0
            confidence_count = 0

            for ioc in iocs:
                mw = ioc.get('malware', '')
                if mw:
                    malware_counter[mw] += 1
                for tag in ioc.get('tags', []) or []:
                    if tag:
                        tag_counter[tag.lower()] += 1
                tt = ioc.get('threat_type', '')
                if tt:
                    threat_types[tt] += 1
                conf = ioc.get('confidence_level', 0)
                if conf:
                    confidence_sum += conf
                    confidence_count += 1

            return {
                'success': True,
                'count': len(iocs),
                'top_malware': [
                    {'name': name, 'ioc_count': count}
                    for name, count in malware_counter.most_common(15)
                ],
                'top_tags': [
                    {'tag': tag, 'count': count}
                    for tag, count in tag_counter.most_common(20)
                ],
                'threat_types': dict(threat_types),
                'avg_confidence': round(confidence_sum / confidence_count) if confidence_count else 0,
            }

        except requests.exceptions.Timeout:
            logger.warning("[ThreatFox] Timeout")
            return {'success': False, 'count': 0, 'error': 'timeout'}
        except Exception as e:
            logger.warning(f"[ThreatFox] Erreur: {e}")
            return {'success': False, 'count': 0, 'error': str(e)}

    def _threatfox_taginfo(self, tag: str) -> Dict[str, Any]:
        """Recherche IOCs par tag dans ThreatFox."""
        try:
            resp = self.session.post(
                self.THREATFOX_URL,
                json={"query": "taginfo", "tag": tag, "limit": 100},
                timeout=self.timeout
            )
            resp.raise_for_status()
            data = resp.json()

            if data.get('query_status') != 'ok':
                return {'success': False, 'tag': tag, 'count': 0}

            iocs = data.get('data', [])
            return {
                'success': True,
                'tag': tag,
                'count': len(iocs),
                'iocs': [
                    {
                        'ioc': i.get('ioc', ''),
                        'type': i.get('ioc_type', ''),
                        'threat_type': i.get('threat_type', ''),
                        'malware': i.get('malware', ''),
                        'confidence': i.get('confidence_level', 0),
                        'first_seen': i.get('first_seen_utc', ''),
                        'last_seen': i.get('last_seen_utc', ''),
                    }
                    for i in iocs[:20]
                ],
            }
        except Exception as e:
            logger.warning(f"[ThreatFox] Erreur taginfo '{tag}': {e}")
            return {'success': False, 'tag': tag, 'count': 0, 'error': str(e)}

    # ══════════════════════════════════════════════════
    #  MalwareBazaar — echantillons malware
    # ══════════════════════════════════════════════════

    def _fetch_bazaar_recent(self) -> Dict[str, Any]:
        """Recupere les detections recentes depuis MalwareBazaar."""
        try:
            resp = self.session.post(
                self.BAZAAR_URL,
                data={"query": "get_recent", "selector": "time"},
                timeout=self.timeout
            )
            resp.raise_for_status()
            data = resp.json()

            if data.get('query_status') != 'ok':
                logger.warning(f"[MalwareBazaar] Status: {data.get('query_status')}")
                return {'success': False, 'count': 0, 'error': data.get('query_status')}

            samples = data.get('data', [])

            # Agreger par signature (famille malware)
            sig_counter = Counter()
            tag_counter = Counter()
            file_types = Counter()

            for s in samples:
                sig = s.get('signature')
                if sig:
                    sig_counter[sig] += 1
                for tag in s.get('tags', []) or []:
                    if tag:
                        tag_counter[tag.lower()] += 1
                ft = s.get('file_type')
                if ft:
                    file_types[ft] += 1

            return {
                'success': True,
                'count': len(samples),
                'families_count': len(sig_counter),
                'top_families': [
                    {'name': name, 'sample_count': count}
                    for name, count in sig_counter.most_common(15)
                ],
                'top_tags': [
                    {'tag': tag, 'count': count}
                    for tag, count in tag_counter.most_common(15)
                ],
                'file_types': dict(file_types.most_common(10)),
            }

        except requests.exceptions.Timeout:
            logger.warning("[MalwareBazaar] Timeout")
            return {'success': False, 'count': 0, 'error': 'timeout'}
        except Exception as e:
            logger.warning(f"[MalwareBazaar] Erreur: {e}")
            return {'success': False, 'count': 0, 'error': str(e)}

    # ══════════════════════════════════════════════════
    #  URLhaus — URLs malveillantes
    # ══════════════════════════════════════════════════

    def _fetch_urlhaus_recent(self) -> Dict[str, Any]:
        """Stats des URLs malveillantes recentes depuis URLhaus."""
        try:
            resp = self.session.get(
                f"{self.URLHAUS_URL}/urls/recent/",
                params={"limit": 500},
                timeout=self.timeout
            )
            resp.raise_for_status()
            data = resp.json()

            urls = data.get('urls', [])
            if not urls:
                return {'success': True, 'count': 0, 'by_threat': {}, 'by_country': {}}

            # Agreger par type de menace et par tag
            threat_counter = Counter()
            tag_counter = Counter()
            status_counter = Counter()

            for u in urls:
                tt = u.get('threat')
                if tt:
                    threat_counter[tt] += 1
                for tag in u.get('tags', []) or []:
                    if tag:
                        tag_counter[tag.lower()] += 1
                st = u.get('url_status')
                if st:
                    status_counter[st] += 1

            return {
                'success': True,
                'count': len(urls),
                'online_count': status_counter.get('online', 0),
                'offline_count': status_counter.get('offline', 0),
                'by_threat': dict(threat_counter.most_common(10)),
                'top_tags': [
                    {'tag': tag, 'count': count}
                    for tag, count in tag_counter.most_common(10)
                ],
            }

        except requests.exceptions.Timeout:
            logger.warning("[URLhaus] Timeout")
            return {'success': False, 'count': 0, 'error': 'timeout'}
        except Exception as e:
            logger.warning(f"[URLhaus] Erreur: {e}")
            return {'success': False, 'count': 0, 'error': str(e)}

    # ══════════════════════════════════════════════════
    #  Synthese — extraction groupes APT actifs
    # ══════════════════════════════════════════════════

    def _extract_active_apt_groups(self, tf_data: Dict, mb_data: Dict) -> List[Dict]:
        """
        Croise les tags ThreatFox + MalwareBazaar avec APT_TAG_MAPPING
        pour identifier les groupes APT actifs.
        """
        # Collecter tous les tags des deux sources
        all_tags = {}

        for item in tf_data.get('top_tags', []):
            tag = item['tag'].lower().replace(' ', '_').replace('-', '_')
            all_tags[tag] = all_tags.get(tag, 0) + item['count']

        for item in mb_data.get('top_tags', []):
            tag = item['tag'].lower().replace(' ', '_').replace('-', '_')
            all_tags[tag] = all_tags.get(tag, 0) + item['count']

        # Aussi chercher dans les noms de malware (ThreatFox)
        for item in tf_data.get('top_malware', []):
            name = item['name'].lower().replace(' ', '_').replace('-', '_')
            # Certains malware portent le nom du groupe
            if name in APT_TAG_MAPPING:
                all_tags[name] = all_tags.get(name, 0) + item['ioc_count']

        # Aussi chercher dans les familles (MalwareBazaar)
        for item in mb_data.get('top_families', []):
            name = item['name'].lower().replace(' ', '_').replace('-', '_')
            if name in APT_TAG_MAPPING:
                all_tags[name] = all_tags.get(name, 0) + item['sample_count']

        # Matcher avec le mapping APT
        active_groups = []
        for tag, count in sorted(all_tags.items(), key=lambda x: x[1], reverse=True):
            mapping = APT_TAG_MAPPING.get(tag)
            if mapping:
                active_groups.append({
                    'tag': tag,
                    'name': mapping['name'],
                    'attribution_country': mapping['country'],
                    'typical_targets': mapping['targets'],
                    'ioc_count': count,
                    'activity_level': 'HIGH' if count >= 10 else 'MODERATE' if count >= 3 else 'LOW',
                })

        return active_groups

    def get_geo_threat_summary(self) -> Dict[str, Dict]:
        """
        Retourne un dict {iso3: threat_score} base sur l'attribution
        des groupes APT actifs. Pour enrichir le risk_score geopolitique.
        """
        overview = self.get_threat_overview()
        groups = overview.get('active_apt_groups', [])

        country_scores = {}
        for g in groups:
            iso3 = g.get('attribution_country')
            if not iso3:
                continue
            score = g['ioc_count']
            if iso3 in country_scores:
                country_scores[iso3]['total_iocs'] += score
                country_scores[iso3]['groups'].append(g['name'])
            else:
                country_scores[iso3] = {
                    'total_iocs': score,
                    'groups': [g['name']],
                    'threat_level': 'HIGH',
                }

        # Normaliser threat_level
        if country_scores:
            max_iocs = max(c['total_iocs'] for c in country_scores.values())
            for iso3, data in country_scores.items():
                ratio = data['total_iocs'] / max_iocs if max_iocs else 0
                data['threat_level'] = 'CRITICAL' if ratio > 0.5 else 'HIGH' if ratio > 0.2 else 'MODERATE'

        return country_scores


# ── Factory ──

_instance = None

def get_abuse_ch_connector() -> AbuseCHConnector:
    global _instance
    if _instance is None:
        _instance = AbuseCHConnector()
    return _instance

__all__ = ['AbuseCHConnector', 'get_abuse_ch_connector', 'APT_TAG_MAPPING']
