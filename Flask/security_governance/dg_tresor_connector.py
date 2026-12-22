"""
Connecteur DG Trésor — Gels d'avoirs et sanctions françaises
Source: https://gels-avoirs.dgtresor.gouv.fr/ApiPublic/api/v1/publication/derniere-publication-flux-json
API REST JSON publique, consolide FR+UE+ONU, sans clé API (User-Agent requis)
"""

import requests
import logging
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional

logger = logging.getLogger(__name__)

# Import du circuit breaker
try:
    from .circuit_breaker import CircuitBreakerManager
    CIRCUIT_BREAKER_ENABLED = True
except ImportError:
    CIRCUIT_BREAKER_ENABLED = False
    CircuitBreakerManager = None


class DGTresorConnector:
    """
    Connecteur pour l'API publique DG Trésor (gels d'avoirs)
    Consolide les sanctions françaises, européennes et ONU
    """

    API_URL = "https://gels-avoirs.dgtresor.gouv.fr/ApiPublic/api/v1/publication/derniere-publication-flux-json"

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'GEOPOL-Analytics/1.0',
            'Accept': 'application/json'
        })
        # Augmenter timeout et ajouter retries
        self.timeout = 30
        # Configurer retries avec backoff
        from requests.adapters import HTTPAdapter
        from urllib3.util.retry import Retry
        retry_strategy = Retry(
            total=3,
            backoff_factor=1,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["GET"]
        )
        adapter = HTTPAdapter(max_retries=retry_strategy)
        self.session.mount("https://", adapter)
        self.session.mount("http://", adapter)

        # Cache interne 24h
        self._cache = None
        self._cache_timestamp = None
        self._cache_duration = 86400  # 24 heures

        # Cache fichier persistant
        self._cache_file = 'instance/dg_tresor_cache.json'
        self._load_persistent_cache()

        # Circuit breaker
        if CIRCUIT_BREAKER_ENABLED and CircuitBreakerManager:
            self._circuit_breaker = CircuitBreakerManager.get_breaker(
                name='dg_tresor_api',
                failure_threshold=2,
                reset_timeout=600,
                fallback_func=self._get_fallback_data
            )
        else:
            self._circuit_breaker = None

    def _load_persistent_cache(self):
        """Charge le cache depuis le fichier (ignore les caches vides)"""
        import json, os
        if os.path.exists(self._cache_file):
            try:
                with open(self._cache_file, 'r') as f:
                    data = json.load(f)
                    cache_age = datetime.now().timestamp() - data.get('timestamp', 0)
                    cached_data = data.get('data', [])
                    if cache_age < self._cache_duration and cached_data:
                        self._cache = cached_data
                        self._cache_timestamp = datetime.fromtimestamp(data.get('timestamp'))
                        logger.info(f"[DG_TRESOR] Cache persistant chargé ({len(self._cache)} entrées, âge: {int(cache_age/3600)}h)")
                    elif not cached_data:
                        logger.info("[DG_TRESOR] Cache persistant ignoré (vide)")
            except Exception as e:
                logger.warning(f"[DG_TRESOR] Erreur chargement cache: {e}")

    def _save_persistent_cache(self, data):
        """Sauvegarde le cache dans le fichier"""
        import json, os
        try:
            os.makedirs(os.path.dirname(self._cache_file), exist_ok=True)
            cache_data = {
                'timestamp': datetime.now().timestamp(),
                'data': data
            }
            with open(self._cache_file, 'w') as f:
                json.dump(cache_data, f)
            logger.info(f"[DG_TRESOR] Cache persistant sauvegardé ({len(data)} entrées)")
        except Exception as e:
            logger.warning(f"[DG_TRESOR] Erreur sauvegarde cache: {e}")

    def _is_cache_valid(self) -> bool:
        if not self._cache or self._cache_timestamp is None:
            return False
        age = (datetime.now() - self._cache_timestamp).total_seconds()
        return age < self._cache_duration

    def _fetch_data(self) -> List[Dict[str, Any]]:
        """Récupère et parse les données depuis l'API DG Trésor"""
        if self._is_cache_valid():
            logger.debug("[DG_TRESOR] Utilisation cache interne")
            return self._cache

        logger.info("[DG_TRESOR] Téléchargement données gels d'avoirs...")

        try:
            if self._circuit_breaker:
                response = self._circuit_breaker.call(
                    self.session.get, self.API_URL, timeout=self.timeout
                )
            else:
                response = self.session.get(self.API_URL, timeout=self.timeout)

            response.raise_for_status()
            data = response.json()
        except Exception as e:
            logger.warning(f"[DG_TRESOR] Erreur fetch: {e}")
            # Fallback: utiliser le cache persistant si disponible
            if self._cache and len(self._cache) > 0:
                logger.info("[DG_TRESOR] Fallback sur cache interne après erreur")
                return self._cache
            # Sinon, charger depuis fichier cache persistant
            import json, os
            if os.path.exists(self._cache_file):
                try:
                    with open(self._cache_file, 'r') as f:
                        cached = json.load(f)
                        cache_age = datetime.now().timestamp() - cached.get('timestamp', 0)
                        if cache_age < self._cache_duration * 2:  # Accepter cache jusqu'à 48h
                            self._cache = cached.get('data', [])
                            self._cache_timestamp = datetime.fromtimestamp(cached.get('timestamp'))
                            logger.info(f"[DG_TRESOR] Cache persistant utilisé après erreur ({len(self._cache)} entrées)")
                            return self._cache
                except Exception as cache_err:
                    logger.warning(f"[DG_TRESOR] Erreur cache persistant: {cache_err}")
            return []  # Aucune donnée disponible

        entries = []
        # L'API retourne { "Publications": { "DatePublication": ..., "PublicationDetail": [...] } }
        publications = data.get('Publications', data)
        if isinstance(publications, dict):
            publication_detail = publications.get('PublicationDetail', publications.get('publicationDetail', []))
            date_publication = publications.get('DatePublication', publications.get('datePublication', ''))
        else:
            publication_detail = data.get('PublicationDetail', data.get('publicationDetail', []))
            date_publication = data.get('DatePublication', data.get('datePublication', ''))
        if not publication_detail and isinstance(data, list):
            publication_detail = data

        for entry in publication_detail:
            parsed = self._parse_entry(entry, date_publication)
            if parsed:
                entries.append(parsed)

        logger.info(f"[DG_TRESOR] {len(entries)} entrées parsées")
        self._cache = entries
        self._cache_timestamp = datetime.now()
        # Sauvegarder dans le cache persistant
        self._save_persistent_cache(entries)
        return entries

    def _parse_entry(self, entry: Dict, date_publication: str) -> Optional[Dict[str, Any]]:
        """Parse une entrée du flux DG Trésor au format standardisé"""
        try:
            nom = entry.get('Nom', entry.get('nom', ''))
            if not nom:
                return None

            nature = entry.get('Nature', entry.get('nature', ''))
            id_registre = entry.get('IdRegistre', entry.get('idRegistre', ''))

            # Extraire les détails du registre
            # Nouveau format API: Valeur est une liste de dicts, pas une string
            details = {}
            registre_detail = entry.get('RegistreDetail', entry.get('registreDetail', []))
            for field in registre_detail:
                type_champ = field.get('TypeChamp', field.get('typeChamp', ''))
                valeur = field.get('Valeur', field.get('valeur', ''))
                if not type_champ or not valeur:
                    continue
                key = type_champ.upper()
                if isinstance(valeur, list) and valeur and isinstance(valeur[0], dict):
                    first = valeur[0]
                    if key == 'FONDEMENT_JURIDIQUE':
                        labels = [str(v.get('FondementJuridiqueLabel', '')) for v in valeur if isinstance(v, dict) and v.get('FondementJuridiqueLabel')]
                        details[key] = ' | '.join(labels)
                        full = details[key]
                        if 'UE' in full or 'EU' in full:
                            details['REFERENCE_UE'] = full
                        if 'ONU' in full:
                            details['REFERENCE_ONU'] = full
                    elif key == 'PRENOM':
                        details[key] = first.get('Prenom', '')
                    elif key == 'MOTIFS':
                        details[key] = first.get('Motifs', '')
                    elif key == 'COMMENTAIRE':
                        details[key] = first.get('Commentaire', '')
                    elif key == 'NATIONALITE':
                        details[key] = first.get('Nationalite', first.get('Pays', ''))
                    elif key == 'LIEU_DE_NAISSANCE':
                        details[key] = first.get('Pays', '')
                    elif key in ('ADRESSE_PP', 'ADRESSE_PM'):
                        details[key] = first.get('Pays', first.get('Ville', ''))
                    else:
                        for v in first.values():
                            if isinstance(v, str) and v.strip():
                                details[key] = v
                                break
                elif isinstance(valeur, str):
                    details[key] = valeur

            # Extraire pays
            pays = self._get_country(details)

            # Fallback: extraire pays du fondement juridique si non trouvé
            if pays == 'Non spécifié' and details.get('FONDEMENT_JURIDIQUE'):
                pays = self._extract_country_from_programme(details['FONDEMENT_JURIDIQUE'])

            # Extraire programme/fondement juridique
            programme_parts = []
            if details.get('FONDEMENT_JURIDIQUE'):
                programme_parts.append(details['FONDEMENT_JURIDIQUE'])
            if details.get('REFERENCE_UE'):
                programme_parts.append(f"UE: {details['REFERENCE_UE']}")
            if details.get('REFERENCE_ONU'):
                programme_parts.append(f"ONU: {details['REFERENCE_ONU']}")
            programme = ' | '.join(programme_parts) if programme_parts else 'Gel d\'avoirs FR'

            # Raison
            raison = details.get('MOTIFS', details.get('COMMENTAIRE', ''))

            # Prénom pour les personnes physiques
            prenom = details.get('PRENOM', '')
            nom_complet = f"{prenom} {nom}".strip() if prenom else nom

            # Sévérité basée sur le type de mesure
            severite = 'Élevée'
            if details.get('REFERENCE_ONU'):
                severite = 'Élevée'
            elif details.get('REFERENCE_UE'):
                severite = 'Élevée'
            else:
                severite = 'Moyenne'

            return {
                'nom': nom_complet,
                'type': self._nature_to_type(nature),
                'pays': pays,
                'programme': programme[:200],
                'date_ajout': date_publication[:10] if date_publication else datetime.now().strftime('%Y-%m-%d'),
                'source': 'DG Trésor',
                'raison': raison[:300] if raison else '',
                'severite': severite
            }
        except Exception as e:
            logger.warning(f"[DG_TRESOR] Erreur parsing entrée: {e}")
            return None

    def _get_country(self, details: Dict[str, str]) -> str:
        """Extrait le pays depuis les détails du registre"""
        # Priorité : NATIONALITE > ADRESSE_PP/PM > LIEU_DE_NAISSANCE
        for key in ('NATIONALITE', 'ADRESSE_PP', 'ADRESSE_PM', 'LIEU_DE_NAISSANCE', 'PAYS'):
            val = details.get(key, '')
            if val:
                # Extraire le pays du champ (souvent en fin de chaîne)
                country = self._normalize_country(val)
                if country:
                    return country
        return 'Non spécifié'

    def _normalize_country(self, raw: str) -> str:
        """Normalise un nom de pays"""
        raw_upper = raw.upper().strip()
        mapping = {
            'RUSSIE': 'Russie', 'RUSSIA': 'Russie', 'FÉDÉRATION DE RUSSIE': 'Russie',
            'RUSSIAN FEDERATION': 'Russie',
            'IRAN': 'Iran', 'RÉPUBLIQUE ISLAMIQUE D\'IRAN': 'Iran',
            'SYRIE': 'Syrie', 'SYRIA': 'Syrie', 'RÉPUBLIQUE ARABE SYRIENNE': 'Syrie',
            'CORÉE DU NORD': 'Corée du Nord', 'NORTH KOREA': 'Corée du Nord',
            'RÉPUBLIQUE POPULAIRE DÉMOCRATIQUE DE CORÉE': 'Corée du Nord', 'DPRK': 'Corée du Nord',
            'BIÉLORUSSIE': 'Biélorussie', 'BELARUS': 'Biélorussie',
            'MYANMAR': 'Myanmar', 'BIRMANIE': 'Myanmar',
            'CUBA': 'Cuba', 'VENEZUELA': 'Venezuela',
            'SOUDAN': 'Soudan', 'SUDAN': 'Soudan',
            'LIBYE': 'Libye', 'LIBYA': 'Libye',
            'AFGHANISTAN': 'Afghanistan', 'YÉMEN': 'Yémen', 'YEMEN': 'Yémen',
            'IRAK': 'Irak', 'IRAQ': 'Irak',
            'SOMALIE': 'Somalie', 'SOMALIA': 'Somalie',
            'CHINE': 'Chine', 'CHINA': 'Chine',
            'TURQUIE': 'Turquie', 'TURKEY': 'Turquie', 'TÜRKIYE': 'Turquie',
            'LIBAN': 'Liban', 'LEBANON': 'Liban',
            'MALI': 'Mali', 'GUINÉE': 'Guinée',
            'TUNISIE': 'Tunisie', 'ALGÉRIE': 'Algérie',
            'FRANCE': 'France', 'ALLEMAGNE': 'Allemagne', 'GERMANY': 'Allemagne',
        }
        for key, val in mapping.items():
            if key in raw_upper:
                return val
        # Si c'est un seul mot, le retourner capitalisé
        if len(raw.split()) <= 2 and len(raw) < 30:
            return raw.strip().title()
        return ''

    def _extract_country_from_programme(self, programme: str) -> str:
        """Extrait le pays cible depuis le texte du fondement juridique.
        Ex: '(UE) 2022/332 du 25/02/2022 (UE Ukraine intégrité territoriale)' → 'Ukraine'"""
        if not programme:
            return 'Non spécifié'
        programme_upper = programme.upper()
        country_keywords = {
            'UKRAINE': 'Ukraine', 'RUSSIE': 'Russie', 'RUSSIA': 'Russie',
            'SYRIE': 'Syrie', 'SYRIA': 'Syrie', 'IRAN': 'Iran',
            'BIÉLORUSSIE': 'Biélorussie', 'BELARUS': 'Biélorussie',
            'CORÉE': 'Corée du Nord', 'DPRK': 'Corée du Nord',
            'LIBYE': 'Libye', 'LIBYA': 'Libye', 'MALI': 'Mali',
            'SOMALIE': 'Somalie', 'SOMALIA': 'Somalie',
            'SOUDAN': 'Soudan', 'SUDAN': 'Soudan',
            'YEMEN': 'Yémen', 'YÉMEN': 'Yémen',
            'IRAK': 'Irak', 'IRAQ': 'Irak',
            'CUBA': 'Cuba', 'VENEZUELA': 'Venezuela',
            'MYANMAR': 'Myanmar', 'BIRMANIE': 'Myanmar',
            'AFGHANISTAN': 'Afghanistan', 'LIBAN': 'Liban',
            'TUNISIE': 'Tunisie', 'GUINÉE': 'Guinée',
            'TERRORIS': 'International', 'PROLIFÉRAT': 'International',
        }
        for keyword, country in country_keywords.items():
            if keyword in programme_upper:
                return country
        return 'Non spécifié'

    def _nature_to_type(self, nature: str) -> str:
        """Convertit la nature DG Trésor en type standardisé"""
        nature_lower = (nature or '').lower()
        if 'physique' in nature_lower:
            return 'individu'
        elif 'morale' in nature_lower:
            return 'entite'
        elif 'navire' in nature_lower:
            return 'navire'
        return 'entite'

    def get_sanctions_list(self, limit: int = 100, country_filter: Optional[str] = None) -> Dict[str, Any]:
        """Récupère la liste des sanctions DG Trésor"""
        try:
            entries = self._fetch_data()

            # Fallback si aucune donnée récupérée
            if not entries:
                logger.warning("[DG_TRESOR] Aucune entrée récupérée, utilisation fallback")
                return self._fallback_response()

            if country_filter:
                country_lower = country_filter.lower()
                entries = [e for e in entries if country_lower in e.get('pays', '').lower()]

            limited = entries[:limit]

            return {
                'success': True,
                'timestamp': datetime.now().isoformat(),
                'source': 'DG Trésor (gels d\'avoirs)',
                'sanctions': limited,
                'count': len(limited),
                'total_available': len(entries)
            }
        except Exception as e:
            logger.error(f"[DG_TRESOR] Erreur get_sanctions_list: {e}")
            return self._fallback_response()

    def get_sanctions_by_country(self, country: str, limit: int = 50) -> Dict[str, Any]:
        """Récupère les sanctions par pays"""
        return self.get_sanctions_list(limit=limit, country_filter=country)

    def get_recent_sanctions(self, days: int = 30, limit: int = 50) -> Dict[str, Any]:
        """Récupère les sanctions récentes (basé sur DatePublication)"""
        try:
            entries = self._fetch_data()
            cutoff = (datetime.now() - timedelta(days=days)).strftime('%Y-%m-%d')
            recent = [e for e in entries if e.get('date_ajout', '') >= cutoff]
            limited = recent[:limit]

            return {
                'success': True,
                'timestamp': datetime.now().isoformat(),
                'source': 'DG Trésor (gels d\'avoirs)',
                'sanctions': limited,
                'count': len(limited),
                'total_available': len(recent),
                'query': {'days': days, 'limit': limit}
            }
        except Exception as e:
            logger.error(f"[DG_TRESOR] Erreur get_recent_sanctions: {e}")
            return self._fallback_response()

    def search_entities(self, query: str, limit: int = 50) -> Dict[str, Any]:
        """Recherche par nom dans les sanctions"""
        try:
            entries = self._fetch_data()
            query_lower = query.lower()
            matches = [e for e in entries if query_lower in e.get('nom', '').lower()]
            limited = matches[:limit]

            return {
                'success': True,
                'timestamp': datetime.now().isoformat(),
                'source': 'DG Trésor (gels d\'avoirs)',
                'sanctions': limited,
                'count': len(limited),
                'query': query
            }
        except Exception as e:
            logger.error(f"[DG_TRESOR] Erreur search_entities: {e}")
            return self._fallback_response()

    def _get_fallback_data(self, *args, **kwargs):
        """Données statiques de fallback"""
        logger.warning("[DG_TRESOR] Utilisation des données fallback")
        return self._fallback_response()

    def _fallback_response(self) -> Dict[str, Any]:
        """Pas de donnees inventees — retourne liste vide si API indisponible"""
        logger.warning("[DG_TRESOR] API indisponible, retour vide")
        return {
            'success': False,
            'timestamp': datetime.now().isoformat(),
            'source': 'unavailable',
            'sanctions': [],
            'count': 0,
            'total_available': 0,
            'fallback': True,
            'error': 'DG Tresor API indisponible'
        }


def get_dg_tresor_connector() -> DGTresorConnector:
    """Factory pour obtenir le connecteur DG Trésor"""
    return DGTresorConnector()


__all__ = ['DGTresorConnector', 'get_dg_tresor_connector']
