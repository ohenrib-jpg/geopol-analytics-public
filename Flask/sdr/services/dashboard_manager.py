"""
Service Dashboard Manager - Agrégation des métriques pour le dashboard SDR

Ce service fournit :
- Résumé global du réseau WebSDR
- Métriques par zone géopolitique
- Timeline d'évolution
- Alertes et anomalies
- Données pour graphiques
"""

import json
import logging
import os
import random
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


@dataclass
class DashboardSummary:
    """Résumé complet du dashboard SDR"""
    global_metrics: Dict[str, Any] = field(default_factory=dict)
    zones: Dict[str, Any] = field(default_factory=dict)
    alerts: List[Dict[str, Any]] = field(default_factory=list)
    timestamp: str = field(default_factory=lambda: datetime.utcnow().isoformat())

    def to_dict(self) -> Dict[str, Any]:
        return {
            'global': self.global_metrics,
            'zones': self.zones,
            'alerts': self.alerts,
            'timestamp': self.timestamp
        }


class DashboardManager:
    """Gestionnaire du dashboard SDR - agrège les métriques réseau"""

    # Table de normalisation des noms de pays (variantes -> nom standard)
    COUNTRY_NORMALIZATION = {
        # Europe
        'netherlands': 'Netherlands',
        'the netherlands': 'Netherlands',
        'holland': 'Netherlands',
        'nl': 'Netherlands',
        'uk': 'United Kingdom',
        'united kingdom': 'United Kingdom',
        'great britain': 'United Kingdom',
        'england': 'United Kingdom',
        'scotland': 'United Kingdom',
        'wales': 'United Kingdom',
        'gb': 'United Kingdom',
        'germany': 'Germany',
        'deutschland': 'Germany',
        'de': 'Germany',
        'greece': 'Greece',
        'portugal': 'Portugal',
        'spain': 'Spain',
        'españa': 'Spain',
        'poland': 'Poland',
        'polska': 'Poland',
        'france': 'France',
        'italy': 'Italy',
        'italia': 'Italy',
        'belgium': 'Belgium',
        'switzerland': 'Switzerland',
        'austria': 'Austria',
        'sweden': 'Sweden',
        'norway': 'Norway',
        'denmark': 'Denmark',
        'finland': 'Finland',
        'czech': 'Czech Republic',
        'czech republic': 'Czech Republic',
        'czechia': 'Czech Republic',
        'hungary': 'Hungary',
        'romania': 'Romania',
        'bulgaria': 'Bulgaria',
        'ukraine': 'Ukraine',
        'ireland': 'Ireland',
        # North America
        'usa': 'United States',
        'us': 'United States',
        'united states': 'United States',
        'united states of america': 'United States',
        'america': 'United States',
        'canada': 'Canada',
        'mexico': 'Mexico',
        # Asia
        'japan': 'Japan',
        'china': 'China',
        'india': 'India',
        'russia': 'Russia',
        'russian federation': 'Russia',
        'south korea': 'South Korea',
        'korea': 'South Korea',
        'taiwan': 'Taiwan',
        'singapore': 'Singapore',
        'thailand': 'Thailand',
        'indonesia': 'Indonesia',
        'malaysia': 'Malaysia',
        'philippines': 'Philippines',
        'vietnam': 'Vietnam',
        # South America
        'brazil': 'Brazil',
        'brasil': 'Brazil',
        'argentina': 'Argentina',
        'uruguay': 'Uruguay',
        'chile': 'Chile',
        'colombia': 'Colombia',
        'peru': 'Peru',
        'venezuela': 'Venezuela',
        # Oceania
        'australia': 'Australia',
        'new zealand': 'New Zealand',
        'nz': 'New Zealand',
        # Africa
        'south africa': 'South Africa',
        'egypt': 'Egypt',
        'morocco': 'Morocco',
        'kenya': 'Kenya',
        'nigeria': 'Nigeria',
    }

    # Configuration des zones de surveillance SDR (5 zones géopolitiques)
    # Les pays sont maintenant les noms normalisés
    SDR_MONITORING_ZONES = {
        'Europe': {
            'frequencies': ['0-30MHz', '30-50MHz', '50-144MHz'],
            'types': ['HF', 'VHF'],
            'coordinates': [52.5, 13.5],
            'radius_km': 2000,
            'countries': ['Netherlands', 'United Kingdom', 'Germany', 'Greece', 'Portugal', 
                         'Spain', 'Poland', 'France', 'Italy', 'Belgium', 'Switzerland', 
                         'Austria', 'Sweden', 'Norway', 'Denmark', 'Finland', 'Czech Republic',
                         'Hungary', 'Romania', 'Bulgaria', 'Ukraine', 'Ireland']
        },
        'North America': {
            'frequencies': ['0-30MHz', '30-50MHz', '144-430MHz'],
            'types': ['HF', 'VHF', 'UHF'],
            'coordinates': [40.0, -100.0],
            'radius_km': 3000,
            'countries': ['United States', 'Canada', 'Mexico']
        },
        'Asia': {
            'frequencies': ['0-30MHz', '30-50MHz', '50-144MHz'],
            'types': ['HF', 'VHF'],
            'coordinates': [35.0, 105.0],
            'radius_km': 2500,
            'countries': ['Japan', 'China', 'India', 'Russia', 'South Korea', 'Taiwan',
                         'Singapore', 'Thailand', 'Indonesia', 'Malaysia', 'Philippines', 'Vietnam']
        },
        'South America': {
            'frequencies': ['0-30MHz', '30-50MHz'],
            'types': ['HF'],
            'coordinates': [-15.0, -55.0],
            'radius_km': 2000,
            'countries': ['Brazil', 'Argentina', 'Uruguay', 'Chile', 'Colombia', 'Peru', 'Venezuela']
        },
        'Oceania': {
            'frequencies': ['0-30MHz', '30-50MHz', '50-144MHz'],
            'types': ['HF', 'VHF'],
            'coordinates': [-25.0, 135.0],
            'radius_km': 1500,
            'countries': ['Australia', 'New Zealand']
        },
        'Africa': {
            'frequencies': ['0-30MHz', '30-50MHz'],
            'types': ['HF'],
            'coordinates': [0.0, 20.0],
            'radius_km': 3000,
            'countries': ['South Africa', 'Egypt', 'Morocco', 'Kenya', 'Nigeria']
        }
    }

    @classmethod
    def is_available(cls) -> bool:
        """Vérifie si le module SDR est disponible (utilisé par app_factory)"""
        try:
            project_root = Path(__file__).parent.parent.parent.parent
            db_path = project_root / 'instance' / 'sdr.db'
            if db_path.exists():
                conn = sqlite3.connect(str(db_path))
                conn.execute('SELECT COUNT(*) FROM websdr_servers')
                conn.close()
                return True
            return False
        except Exception:
            return False

    def __init__(self, db_manager: Optional[Any] = None, sdr_analyzer: Optional[Any] = None):
        """
        Initialise le DashboardManager

        Args:
            db_manager: Gestionnaire de base de données (optionnel)
            sdr_analyzer: Analyseur spectral (optionnel)
        """
        self.db_manager = db_manager
        self.sdr_analyzer = sdr_analyzer
        self.sdr_monitoring_zones = self.SDR_MONITORING_ZONES
        # Créer un index inversé pour trouver la zone d'un pays normalisé
        self._country_to_zone = {}
        for zone_name, zone_config in self.SDR_MONITORING_ZONES.items():
            for country in zone_config['countries']:
                self._country_to_zone[country] = zone_name
        logger.info("[DASHBOARD] DashboardManager initialisé")

    def _normalize_country(self, country: Optional[str]) -> Optional[str]:
        """
        Normalise un nom de pays vers le format standard
        
        Args:
            country: Nom du pays (peut être dans n'importe quel format)
            
        Returns:
            Nom normalisé du pays ou None si non reconnu
        """
        if not country:
            return None
        # Nettoyer et mettre en minuscule
        clean_country = country.strip().lower()
        # Chercher dans la table de normalisation
        return self.COUNTRY_NORMALIZATION.get(clean_country, country.title() if country else None)
    
    def _get_zone_from_coordinates(self, lat: Optional[float], lon: Optional[float]) -> Optional[str]:
        """
        Détermine la zone géographique à partir des coordonnées GPS
        
        Args:
            lat: Latitude
            lon: Longitude
            
        Returns:
            Nom de la zone ou None si non déterminable
        """
        if lat is None or lon is None:
            return None
            
        # Délimitation approximative des zones continentales
        if 35 < lat < 72 and -25 < lon < 45:
            return 'Europe'
        elif 15 < lat < 72 and -170 < lon < -50:
            return 'North America'
        elif -60 < lat < 15 and -90 < lon < -30:
            return 'South America'
        elif -50 < lat < 55 and 60 < lon < 180:
            return 'Asia'
        elif -50 < lat < -10 and 100 < lon < 180:
            return 'Oceania'
        elif -40 < lat < 40 and -20 < lon < 55:
            return 'Africa'
        return None

    def _get_db_conn(self):
        """Obtient une connexion optimisée vers sdr.db"""
        project_root = Path(__file__).parent.parent.parent.parent
        db_path = project_root / 'instance' / 'sdr.db'
        if not db_path.exists():
            db_path = project_root / 'instance' / 'geopol.db'
            if not db_path.exists():
                return sqlite3.connect(':memory:')
        conn = sqlite3.connect(str(db_path), timeout=30)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=15000")
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    def _get_global_metrics(self) -> Dict[str, Any]:
        """Récupère les métriques globales du réseau WebSDR"""
        try:
            conn = self._get_db_conn()
            cursor = conn.cursor()
            cursor.execute('''
                SELECT
                    COUNT(*) as total,
                    SUM(CASE WHEN status = 'online' THEN 1 ELSE 0 END) as active,
                    SUM(CASE WHEN status IN ('offline', 'down', 'unknown') THEN 1 ELSE 0 END) as inactive
                FROM websdr_servers
            ''')
            row = cursor.fetchone()
            conn.close()

            total, active, inactive = row if row else (0, 0, 0)
            total = total or 0
            active = active or 0
            inactive = inactive or 0

            return {
                'total_stations': total,
                'total_active': active,
                'total_inactive': inactive,
                'availability_rate': active / total if total > 0 else 0.0
            }
        except Exception as e:
            logger.error(f"[DASHBOARD] Erreur métriques globales: {e}")
            return {
                'total_stations': 0,
                'total_active': 0,
                'total_inactive': 0,
                'availability_rate': 0.0
            }

    def _get_zone_metrics(self) -> Dict[str, Dict[str, Any]]:
        """
        Calcule les métriques par zone géopolitique
        
        Utilise deux stratégies pour assigner un serveur à une zone:
        1. Normalisation du nom de pays et recherche dans les zones configurées
        2. Si pas de pays, utilise les coordonnées GPS pour déterminer la zone
        """
        zone_results = {}
        try:
            conn = self._get_db_conn()
            cursor = conn.cursor()

            # Récupérer TOUS les serveurs avec leurs infos
            cursor.execute('''
                SELECT 
                    id, name, status, country, latitude, longitude
                FROM websdr_servers
            ''')
            all_servers = cursor.fetchall()
            
            # Initialiser les compteurs pour chaque zone
            zone_stats = {
                zone_name: {'total': 0, 'active': 0, 'anomalies': 0, 'unassigned': 0}
                for zone_name in self.sdr_monitoring_zones.keys()
            }
            zone_stats['Unknown'] = {'total': 0, 'active': 0, 'anomalies': 0, 'unassigned': 0}
            
            # Parcourir chaque serveur et l'assigner à une zone
            for server in all_servers:
                server_id, name, status, country, lat, lon = server
                
                # Déterminer la zone
                zone = None
                
                # Stratégie 1: Utiliser le pays normalisé
                if country:
                    normalized_country = self._normalize_country(country)
                    if normalized_country and normalized_country in self._country_to_zone:
                        zone = self._country_to_zone[normalized_country]
                
                # Stratégie 2: Utiliser les coordonnées GPS
                if not zone and lat is not None and lon is not None:
                    try:
                        zone = self._get_zone_from_coordinates(float(lat), float(lon))
                    except (ValueError, TypeError):
                        pass
                
                # Si toujours pas de zone, mettre dans "Unknown"
                if not zone:
                    zone = 'Unknown'
                
                # Mettre à jour les compteurs
                if zone not in zone_stats:
                    zone_stats[zone] = {'total': 0, 'active': 0, 'anomalies': 0, 'unassigned': 0}
                
                zone_stats[zone]['total'] += 1
                if status == 'online':
                    zone_stats[zone]['active'] += 1
                elif status in ('offline', 'down', 'unknown'):
                    zone_stats[zone]['anomalies'] += 1
            
            # Construire les résultats pour chaque zone configurée
            for zone_name, zone_config in self.sdr_monitoring_zones.items():
                stats = zone_stats.get(zone_name, {'total': 0, 'active': 0, 'anomalies': 0})
                total = stats['total']
                active = stats['active']
                
                zone_results[zone_name] = {
                    'name': zone_name,
                    'total': total,
                    'active': active,
                    'inactive': total - active,
                    'anomaly_count': stats['anomalies'],
                    'availability_rate': active / total if total > 0 else 0.0,
                    'status': 'active' if active > 0 else 'inactive',
                    'frequencies': zone_config['frequencies'],
                    'types': zone_config['types']
                }
            
            # Ajouter les serveurs non assignés si nécessaire
            if zone_stats.get('Unknown', {}).get('total', 0) > 0:
                stats = zone_stats['Unknown']
                zone_results['Unknown'] = {
                    'name': 'Non classé',
                    'total': stats['total'],
                    'active': stats['active'],
                    'inactive': stats['total'] - stats['active'],
                    'anomaly_count': stats['anomalies'],
                    'availability_rate': stats['active'] / stats['total'] if stats['total'] > 0 else 0.0,
                    'status': 'active' if stats['active'] > 0 else 'inactive',
                    'frequencies': [],
                    'types': []
                }

            conn.close()
        except Exception as e:
            logger.error(f"[DASHBOARD] Erreur métriques zones: {e}")

        return zone_results

    # Le scan FFT tourne toutes les 10 minutes et son résultat expire au bout de 700 s : au-delà de 20 min, il est en panne
    FFT_SCAN_STALE_MINUTES = 20

    def get_fft_scan_status(self, now=None) -> Dict[str, Any]:
        """Dernier scan FFT connu : {last_scan, scanned, stale}. Sans cela, un scan en panne (résultat expiré → liste
        vide) s'affichait « Aucune alerte active », indiscernable d'une situation calme (audit alertes, 7 octobre 2026)."""
        status = {'last_scan': None, 'scanned': None, 'stale': True}
        try:
            import redis as _r
            r = _r.from_url(os.environ.get('REDIS_URL', 'redis://localhost:6379/0'), decode_responses=True, socket_timeout=2)
            raw = r.get('sdr:fft:anomalies')
        except Exception as e:
            logger.debug('[DASHBOARD] Redis fft:anomalies (état): %s', e)
            return status
        return self.fft_scan_status_from_payload(raw, now)

    @classmethod
    def fft_scan_status_from_payload(cls, raw, now=None) -> Dict[str, Any]:
        """Même état à partir de la valeur Redis brute (None = clé expirée = aucun scan récent)."""
        status = {'last_scan': None, 'scanned': None, 'stale': True}
        if not raw:
            return status
        try:
            data = json.loads(raw)
            ts = str(data.get('timestamp') or '')
            when = datetime.fromisoformat(ts.replace('Z', '+00:00')).replace(tzinfo=None)
            age_min = ((now or datetime.utcnow()) - when).total_seconds() / 60.0
        except (ValueError, TypeError, AttributeError):
            return status
        status.update(last_scan=ts, scanned=data.get('scanned'), stale=age_min > cls.FFT_SCAN_STALE_MINUTES)
        return status

    def _get_recent_anomalies(self, limit: int = 10) -> List[Dict[str, Any]]:
        """
        Récupère les alertes récentes : anomalies FFT (Redis + DB) + serveurs offline.
        Triées par timestamp décroissant.
        """
        alerts: List[Dict[str, Any]] = []

        # ── 1. Anomalies FFT temps réel depuis Redis ──────────────────
        try:
            import redis as _r
            r = _r.from_url(
                os.environ.get('REDIS_URL', 'redis://localhost:6379/0'),
                decode_responses=True, socket_timeout=2,
            )
            raw = r.get('sdr:fft:anomalies')
            if raw:
                data = json.loads(raw)
                ts = data.get('timestamp', '')
                for a in (data.get('anomalies') or []):
                    t = a.get('triangulation')
                    loc = ''
                    if t:
                        loc = f" → {t.get('region', '?')} ({t.get('lat', 0):.1f}°N, {t.get('lon', 0):.1f}°E ±{t.get('confidence_km', 0):.0f} km)"
                    level_map = {'major': 'CRITICAL', 'moderate': 'WARNING', 'minor': 'INFO'}
                    alerts.append({
                        'level': level_map.get(a.get('level', ''), 'WARNING'),
                        'message': f"Anomalie radio — {a.get('name', '?')} (×{a.get('count_ratio') if a.get('count_ratio') is not None else 'n.d.'} baseline)",
                        'description': f"{a.get('category', 'utility')}{loc} · {a.get('n_stations', 0)} stations",
                        'timestamp': ts,
                        'source': 'fft_realtime',
                        'freq_khz': a.get('freq_khz'),
                        'triangulation': t,
                    })
        except Exception as e:
            logger.debug('[DASHBOARD] Redis fft:anomalies: %s', e)

        # ── 2. Anomalies FFT journalières depuis DB (sdr_fft_daily) ───
        try:
            conn = self._get_db_conn()
            cursor = conn.cursor()
            cursor.execute('''
                SELECT frequency_khz, freq_name, freq_category,
                       anomaly_count, max_anomaly_lvl, first_anomaly_ts,
                       last_anomaly_ts, max_ratio, best_region, best_conf_km
                FROM sdr_fft_daily
                WHERE anomaly_count > 0
                  AND scan_date >= date('now', '-2 days')
                ORDER BY last_anomaly_ts DESC
                LIMIT ?
            ''', (limit,))
            for row in cursor.fetchall():
                (freq_khz, fname, fcat, anom_c, max_lvl,
                 first_ts, last_ts, max_r, region, conf) = row
                level_map = {'major': 'CRITICAL', 'moderate': 'WARNING', 'minor': 'INFO'}
                loc = f" → {region} (±{conf:.0f} km)" if region else ''
                alerts.append({
                    'level': level_map.get(max_lvl, 'INFO'),
                    'message': f"Anomalie {fcat or 'radio'} — {fname or f'{freq_khz} kHz'} (×{f'{max_r:.1f}' if max_r is not None else 'n.d.'})",
                    'description': f"{anom_c} détection(s){loc}",
                    'timestamp': last_ts or first_ts or '',
                    'source': 'fft_daily',
                    'freq_khz': freq_khz,
                })
            conn.close()
        except Exception as e:
            logger.debug('[DASHBOARD] DB fft_daily anomalies: %s', e)

        # ── 3. Serveurs offline ───────────────────────────────────────
        try:
            conn = self._get_db_conn()
            cursor = conn.cursor()
            cursor.execute('''
                SELECT name, url, status, last_seen, country
                FROM websdr_servers
                WHERE status IN ('offline', 'down')
                ORDER BY last_seen DESC
                LIMIT ?
            ''', (max(3, limit // 3),))
            for row in cursor.fetchall():
                alerts.append({
                    'level': 'INFO',
                    'message': f"Station {row[0]} ({row[4] or '?'}) hors ligne",
                    'description': f"URL: {row[1]}",
                    'timestamp': row[3] or '',
                    'source': 'station_offline',
                })
            conn.close()
        except Exception as e:
            logger.debug('[DASHBOARD] DB offline stations: %s', e)

        # Déduplique par freq_khz (garder la plus récente)
        seen_freqs = set()
        deduped = []
        for a in sorted(alerts, key=lambda x: x.get('timestamp', ''), reverse=True):
            fk = a.get('freq_khz')
            if fk and fk in seen_freqs:
                continue
            if fk:
                seen_freqs.add(fk)
            deduped.append(a)

        return deduped[:limit]

    def get_dashboard_summary(self) -> DashboardSummary:
        """Retourne le résumé complet du dashboard"""
        global_metrics = self._get_global_metrics()
        zones = self._get_zone_metrics()
        alerts = self._get_recent_anomalies(5)

        return DashboardSummary(
            global_metrics=global_metrics,
            zones=zones,
            alerts=alerts
        )

    def get_timeline_data(self, hours: int = 24, interval_minutes: int = 30) -> List[Dict[str, Any]]:
        """Retourne la timeline d'évolution"""
        try:
            conn = self._get_db_conn()
            cursor = conn.cursor()
            cursor.execute('''
                SELECT
                    stat_time,
                    online_servers,
                    total_servers
                FROM sdr_monitoring_stats
                WHERE stat_time > datetime('now', ?)
                ORDER BY stat_time
            ''', (f'-{hours} hours',))
            rows = cursor.fetchall()
            conn.close()

            return [{
                'timestamp': row[0],
                'active_stations': row[1] or 0,
                'availability_rate': (row[1] or 0) / (row[2] or 1)
            } for row in rows]
        except Exception as e:
            logger.error(f"[DASHBOARD] Erreur timeline: {e}")
            return []

    def get_zone_distribution(self) -> Dict[str, Any]:
        """Retourne les données de distribution par zone pour graphique camembert"""
        zones = self._get_zone_metrics()
        labels = list(zones.keys())
        values = [z['total'] for z in zones.values()]
        return {'labels': labels, 'values': values}

    def get_status_distribution(self) -> Dict[str, Any]:
        """Retourne la distribution des statuts pour graphique camembert"""
        metrics = self._get_global_metrics()
        return {
            'labels': ['En ligne', 'Hors ligne'],
            'values': [metrics['total_active'], metrics['total_inactive']],
            'colors': ['#22c55e', '#ef4444']
        }

    def get_availability_trend(self, hours: int = 24) -> Dict[str, Any]:
        """Retourne la tendance de disponibilité (health checks).
        Format Chart.js : {labels: [...], values: [...]}"""
        timeline = self.get_timeline_data(hours)
        if timeline:
            return {
                'labels': [t['timestamp'][:16] for t in timeline],
                'values': [round(t.get('availability_rate', 0) * 100, 1) for t in timeline],
            }
        # Fallback : dispo actuelle comme unique point
        try:
            metrics = self._get_global_metrics()
            total = metrics.get('total_stations', 1) or 1
            active = metrics.get('total_active', 0)
            rate = round(active / total * 100, 1)
            now_label = datetime.utcnow().strftime('%H:%M')
            return {'labels': [now_label], 'values': [rate]}
        except Exception:
            return {'labels': [], 'values': []}

    def get_anomaly_timeline(self, hours: int = 24) -> Dict[str, Any]:
        """Retourne la timeline des anomalies FFT (derniers 14 jours).
        Format Chart.js : {labels: [...], values: [...]}"""
        try:
            conn = self._get_db_conn()
            cursor = conn.cursor()
            cursor.execute('''
                SELECT scan_date, SUM(anomaly_count) as total_anomalies
                FROM sdr_fft_daily
                WHERE scan_date >= date('now', '-14 days')
                GROUP BY scan_date
                ORDER BY scan_date
            ''')
            rows = cursor.fetchall()
            conn.close()

            if rows:
                return {
                    'labels': [row[0] for row in rows],
                    'values': [row[1] or 0 for row in rows],
                }
            return {'labels': [], 'values': []}
        except Exception as e:
            logger.error(f"[DASHBOARD] Erreur anomaly timeline: {e}")
            return {'labels': [], 'values': []}
