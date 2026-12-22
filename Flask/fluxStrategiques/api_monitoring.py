# Flask/fluxStrategiques/api_monitoring.py
import logging
from typing import Dict, Any

logger = logging.getLogger(__name__)

class APIMonitor:
    def __init__(self):
        self.stats = {
            'world_bank': {'success': 0, 'failure': 0, 'fallback': 0},
            'eurostat': {'success': 0, 'failure': 0, 'fallback': 0},
            'yfinance': {'success': 0, 'failure': 0, 'fallback': 0}
        }
    
    def record_success(self, api_name: str):
        if api_name in self.stats:
            self.stats[api_name]['success'] += 1
    
    def record_failure(self, api_name: str):
        if api_name in self.stats:
            self.stats[api_name]['failure'] += 1
    
    def record_fallback(self, api_name: str):
        if api_name in self.stats:
            self.stats[api_name]['fallback'] += 1
    
    def get_health_status(self, api_name: str = None) -> Dict[str, Any]:
        if api_name:
            return self._calculate_api_health(api_name, self.stats.get(api_name, {}))
        else:
            result = {}
            for name, stats in self.stats.items():
                result[name] = self._calculate_api_health(name, stats)
            return result
    
    def _calculate_api_health(self, name: str, stats: Dict) -> Dict[str, Any]:
        total = stats.get('success', 0) + stats.get('failure', 0) + stats.get('fallback', 0)
        if total == 0:
            success_rate = 100
            health_score = 100
        else:
            success_rate = (stats.get('success', 0) / total) * 100
            fallback_rate = (stats.get('fallback', 0) / total) * 100
            failure_rate = (stats.get('failure', 0) / total) * 100
            health_score = max(0, 100 - failure_rate - (fallback_rate * 0.5))
        
        # Déterminer l'emoji selon la santé
        if health_score >= 80:
            emoji = '🟢'
        elif health_score >= 60:
            emoji = '🟡'
        else:
            emoji = '🔴'
        
        return {
            'api': name,
            'health_score': round(health_score, 1),
            'success_rate': round((stats.get('success', 0) / max(total, 1)) * 100, 1),
            'fallback_rate': round((stats.get('fallback', 0) / max(total, 1)) * 100, 1),
            'failure_rate': round((stats.get('failure', 0) / max(total, 1)) * 100, 1),
            'total_requests': total,
            'emoji': emoji
        }
    
    def get_dashboard_data(self) -> Dict[str, Any]:
        apis_health = self.get_health_status()
        
        # Calculer le score global
        total_score = sum(api['health_score'] for api in apis_health.values())
        global_score = round(total_score / len(apis_health) if apis_health else 100, 1)
        
        # Déterminer l'emoji global
        if global_score >= 80:
            global_emoji = '🟢'
        elif global_score >= 60:
            global_emoji = '🟡'
        else:
            global_emoji = '🔴'
        
        # Générer des alertes
        alerts = []
        for api_name, health in apis_health.items():
            if health['failure_rate'] > 20:
                alerts.append({
                    'api': api_name,
                    'message': f'Taux d\'échec élevé: {health["failure_rate"]}%',
                    'severity': 'critical'
                })
            elif health['fallback_rate'] > 50:
                alerts.append({
                    'api': api_name,
                    'message': f'Utilisation excessive de fallback: {health["fallback_rate"]}%',
                    'severity': 'warning'
                })
        
        return {
            'global_score': global_score,
            'global_emoji': global_emoji,
            'apis': apis_health,
            'alerts': alerts
        }
    
    def reset_stats(self):
        for api_stats in self.stats.values():
            api_stats['success'] = 0
            api_stats['failure'] = 0
            api_stats['fallback'] = 0

# Singleton instance
_monitor = None

def get_monitor():
    global _monitor
    if _monitor is None:
        _monitor = APIMonitor()
    return _monitor
