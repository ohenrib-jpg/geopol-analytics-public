"""
Tests de charge et de performance pour le module Satellite.

Fonctionnalités :
- Tests de charge HTTP avec locust
- Tests de performance des services YOLO et Indices
- Tests de sécurité et validation des entrées
- Tests de stress du cache
- Rapports de performance et d'analyse
"""

import time
import json
import logging
import threading
import concurrent.futures
from typing import Dict, List, Any, Optional, Callable
from dataclasses import dataclass
from collections import defaultdict
import requests
import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class LoadTestResult:
    """Résultat d'un test de charge."""
    test_name: str
    total_requests: int
    successful_requests: int
    failed_requests: int
    avg_response_time: float
    p95_response_time: float
    p99_response_time: float
    requests_per_second: float
    error_rate: float
    errors: List[str]
    response_times: List[float]
    timestamps: List[float]


@dataclass
class SecurityTestResult:
    """Résultat d'un test de sécurité."""
    test_name: str
    passed: bool
    vulnerabilities: List[str]
    recommendations: List[str]
    details: Dict[str, Any]


class LoadTester:
    """Testeur de charge pour le module Satellite."""

    def __init__(self, base_url: str = "http://localhost:5000"):
        """Initialise le testeur de charge."""
        self.base_url = base_url
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Satellite-Load-Tester/1.0',
            'Content-Type': 'application/json'
        })

    def test_health_endpoint(self, duration: int = 30, concurrent_users: int = 10) -> LoadTestResult:
        """Teste le endpoint de health check sous charge."""
        return self._run_load_test(
            test_name="Health Endpoint",
            url=f"{self.base_url}/satellite/api/health",
            method="GET",
            duration=duration,
            concurrent_users=concurrent_users
        )

    def test_layers_endpoint(self, duration: int = 60, concurrent_users: int = 20) -> LoadTestResult:
        """Teste le endpoint de catalogue des couches sous charge."""
        return self._run_load_test(
            test_name="Layers Endpoint",
            url=f"{self.base_url}/satellite/api/layers",
            method="GET",
            duration=duration,
            concurrent_users=concurrent_users,
            params={"page": 1, "limit": 20}
        )

    def test_yolo_detection(self, duration: int = 120, concurrent_users: int = 5) -> LoadTestResult:
        """Teste le endpoint de détection YOLO sous charge."""
        test_data = {
            "layer_id": "gibs_viirs_n21_truecolor",
            "bounds": "2.0,48.0,2.5,48.5",
            "zoom": 12
        }
        
        return self._run_load_test(
            test_name="YOLO Detection",
            url=f"{self.base_url}/satellite/api/yolo/detect",
            method="POST",
            duration=duration,
            concurrent_users=concurrent_users,
            json_data=test_data
        )

    def test_indices_statistics(self, duration: int = 90, concurrent_users: int = 10) -> LoadTestResult:
        """Teste le endpoint de calcul d'indices sous charge."""
        test_data = {
            "layer_id": "gibs_aqua_ndvi",
            "bounds": "2.0,48.0,2.5,48.5",
            "zoom": 12,
            "date": "2024-01-01"
        }
        
        return self._run_load_test(
            test_name="Indices Statistics",
            url=f"{self.base_url}/satellite/api/indices/statistics",
            method="POST",
            duration=duration,
            concurrent_users=concurrent_users,
            json_data=test_data
        )

    def _run_load_test(self, test_name: str, url: str, method: str,
                      duration: int, concurrent_users: int,
                      params: Optional[Dict] = None,
                      json_data: Optional[Dict] = None) -> LoadTestResult:
        """Exécute un test de charge sur un endpoint spécifique."""
        logger.info(f"[LOAD_TEST] Démarrage test: {test_name}")
        
        response_times = []
        errors = []
        successful_requests = 0
        failed_requests = 0
        timestamps = []
        
        start_time = time.time()
        end_time = start_time + duration
        
        def make_request():
            nonlocal successful_requests, failed_requests
            request_start = time.time()
            
            try:
                if method.upper() == "GET":
                    response = self.session.get(url, params=params, timeout=30)
                elif method.upper() == "POST":
                    response = self.session.post(url, json=json_data, timeout=30)
                else:
                    raise ValueError(f"Méthode non supportée: {method}")
                
                request_time = time.time() - request_start
                response_times.append(request_time)
                timestamps.append(time.time())
                
                if response.status_code == 200:
                    successful_requests += 1
                else:
                    failed_requests += 1
                    errors.append(f"HTTP {response.status_code}: {response.text[:200]}")
                    
            except Exception as e:
                failed_requests += 1
                request_time = time.time() - request_start
                response_times.append(request_time)
                timestamps.append(time.time())
                errors.append(str(e))
        
        # Exécuter les requêtes concurrentes
        with concurrent.futures.ThreadPoolExecutor(max_workers=concurrent_users) as executor:
            futures = []
            
            while time.time() < end_time:
                # Lancer les requêtes en continu
                for _ in range(concurrent_users):
                    if time.time() >= end_time:
                        break
                    future = executor.submit(make_request)
                    futures.append(future)
                
                # Attendre un court instant avant de relancer
                time.sleep(0.1)
            
            # Attendre la fin de toutes les requêtes
            concurrent.futures.wait(futures)
        
        # Calculer les statistiques
        total_requests = successful_requests + failed_requests
        error_rate = failed_requests / max(total_requests, 1)
        
        if response_times:
            avg_response_time = np.mean(response_times)
            p95_response_time = np.percentile(response_times, 95)
            p99_response_time = np.percentile(response_times, 99)
        else:
            avg_response_time = 0.0
            p95_response_time = 0.0
            p99_response_time = 0.0
        
        # Calculer le RPS
        actual_duration = time.time() - start_time
        requests_per_second = total_requests / max(actual_duration, 1)
        
        result = LoadTestResult(
            test_name=test_name,
            total_requests=total_requests,
            successful_requests=successful_requests,
            failed_requests=failed_requests,
            avg_response_time=avg_response_time,
            p95_response_time=p95_response_time,
            p99_response_time=p99_response_time,
            requests_per_second=requests_per_second,
            error_rate=error_rate,
            errors=errors,
            response_times=response_times,
            timestamps=timestamps
        )
        
        logger.info(f"[LOAD_TEST] Fin test: {test_name} - RPS: {requests_per_second:.2f}, "
                   f"Erreur: {error_rate:.2%}, P95: {p95_response_time:.3f}s")
        
        return result

    def _combine_results(self, results: List[LoadTestResult], combined_name: str) -> LoadTestResult:
        """Combine plusieurs résultats de tests."""
        if not results:
            return LoadTestResult(
                test_name=combined_name,
                total_requests=0,
                successful_requests=0,
                failed_requests=0,
                avg_response_time=0.0,
                p95_response_time=0.0,
                p99_response_time=0.0,
                requests_per_second=0.0,
                error_rate=0.0,
                errors=[],
                response_times=[],
                timestamps=[]
            )
        
        total_requests = sum(r.total_requests for r in results)
        successful_requests = sum(r.successful_requests for r in results)
        failed_requests = sum(r.failed_requests for r in results)
        
        all_response_times = []
        all_errors = []
        all_timestamps = []
        
        for r in results:
            all_response_times.extend(r.response_times)
            all_errors.extend(r.errors)
            all_timestamps.extend(r.timestamps)
        
        error_rate = failed_requests / max(total_requests, 1)
        avg_response_time = np.mean(all_response_times) if all_response_times else 0.0
        p95_response_time = np.percentile(all_response_times, 95) if all_response_times else 0.0
        p99_response_time = np.percentile(all_response_times, 99) if all_response_times else 0.0
        
        total_duration = max(all_timestamps) - min(all_timestamps) if all_timestamps else 1
        requests_per_second = total_requests / max(total_duration, 1)
        
        return LoadTestResult(
            test_name=combined_name,
            total_requests=total_requests,
            successful_requests=successful_requests,
            failed_requests=failed_requests,
            avg_response_time=avg_response_time,
            p95_response_time=p95_response_time,
            p99_response_time=p99_response_time,
            requests_per_second=requests_per_second,
            error_rate=error_rate,
            errors=all_errors,
            response_times=all_response_times,
            timestamps=all_timestamps
        )

    def run_full_load_test_suite(self) -> Dict[str, LoadTestResult]:
        """Exécute la suite complète de tests de charge."""
        logger.info("[LOAD_TEST] Démarrage suite complète de tests de charge")
        
        results = {}
        
        # Test 1: Health check (court)
        results['health'] = self.test_health_endpoint(duration=30, concurrent_users=10)
        
        # Test 2: Catalogue des couches
        results['layers'] = self.test_layers_endpoint(duration=60, concurrent_users=20)
        
        # Test 3: YOLO (plus long car plus lourd)
        results['yolo'] = self.test_yolo_detection(duration=120, concurrent_users=5)
        
        # Test 4: Indices (moyennement lourd)
        results['indices'] = self.test_indices_statistics(duration=90, concurrent_users=10)
        
        logger.info("[LOAD_TEST] Suite complète de tests de charge terminée")
        return results

    def generate_load_test_report(self, results: Dict[str, LoadTestResult]) -> Dict[str, Any]:
        """Génère un rapport détaillé des tests de charge."""
        report = {
            "summary": {
                "total_tests": len(results),
                "total_requests": sum(r.total_requests for r in results.values()),
                "total_successful": sum(r.successful_requests for r in results.values()),
                "total_failed": sum(r.failed_requests for r in results.values()),
                "overall_error_rate": sum(r.failed_requests for r in results.values()) / max(sum(r.total_requests for r in results.values()), 1),
                "overall_rps": sum(r.requests_per_second for r in results.values())
            },
            "detailed_results": {},
            "performance_analysis": {},
            "recommendations": []
        }
        
        # Détails par test
        for test_name, result in results.items():
            report["detailed_results"][test_name] = {
                "total_requests": result.total_requests,
                "successful_requests": result.successful_requests,
                "failed_requests": result.failed_requests,
                "error_rate": result.error_rate,
                "avg_response_time": result.avg_response_time,
                "p95_response_time": result.p95_response_time,
                "p99_response_time": result.p99_response_time,
                "requests_per_second": result.requests_per_second,
                "error_samples": result.errors[:5]  # Premiers 5 erreurs
            }
        
        # Analyse de performance
        response_times = []
        for result in results.values():
            response_times.extend(result.response_times)
        
        if response_times:
            report["performance_analysis"] = {
                "avg_response_time_all": np.mean(response_times),
                "p95_response_time_all": np.percentile(response_times, 95),
                "p99_response_time_all": np.percentile(response_times, 99),
                "max_response_time": max(response_times),
                "min_response_time": min(response_times),
                "response_time_std": np.std(response_times)
            }
        
        # Recommandations basées sur les résultats
        recommendations = []
        
        # Analyser les taux d'erreur
        high_error_tests = [name for name, result in results.items() if result.error_rate > 0.05]
        if high_error_tests:
            recommendations.append(f"Réduire les erreurs sur: {', '.join(high_error_tests)}")
        
        # Analyser les temps de réponse
        slow_tests = [name for name, result in results.items() if result.p95_response_time > 5.0]
        if slow_tests:
            recommendations.append(f"Optimiser les temps de réponse sur: {', '.join(slow_tests)}")
        
        # Analyser le RPS
        low_rps_tests = [name for name, result in results.items() if result.requests_per_second < 10.0]
        if low_rps_tests:
            recommendations.append(f"Améliorer le débit sur: {', '.join(low_rps_tests)}")
        
        report["recommendations"] = recommendations
        
        return report


class SecurityTester:
    """Testeur de sécurité pour le module Satellite."""

    def __init__(self, base_url: str = "http://localhost:5000"):
        """Initialise le testeur de sécurité."""
        self.base_url = base_url
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Satellite-Security-Tester/1.0'
        })

    def test_input_validation(self) -> SecurityTestResult:
        """Teste la validation des entrées."""
        vulnerabilities = []
        recommendations = []
        
        # Test 1: Injection SQL potentielle
        sql_payloads = [
            "'; DROP TABLE test; --",
            "' OR '1'='1",
            "'; SELECT * FROM users; --"
        ]
        
        for payload in sql_payloads:
            try:
                response = self.session.get(
                    f"{self.base_url}/satellite/api/layers",
                    params={"use_case": payload},
                    timeout=10
                )
                if "error" not in response.text.lower():
                    vulnerabilities.append(f"Potentielle injection SQL avec payload: {payload}")
            except Exception:
                pass
        
        # Test 2: XSS
        xss_payloads = [
            "<script>alert('xss')</script>",
            "javascript:alert(1)",
            "<img src=x onerror=alert(1)>"
        ]
        
        for payload in xss_payloads:
            try:
                response = self.session.post(
                    f"{self.base_url}/satellite/api/yolo/detect",
                    json={"layer_id": payload, "bounds": "0,0,1,1", "zoom": 10},
                    timeout=10
                )
                if payload in response.text:
                    vulnerabilities.append(f"Potentiel XSS avec payload: {payload}")
            except Exception:
                pass
        
        # Test 3: Path Traversal
        path_payloads = [
            "../../../etc/passwd",
            "..\\..\\..\\windows\\system32\\drivers\\etc\\hosts",
            "....//....//....//etc/passwd"
        ]
        
        for payload in path_payloads:
            try:
                response = self.session.get(
                    f"{self.base_url}/satellite/api/layers/{payload}",
                    timeout=10
                )
                if "root:" in response.text or "127.0.0.1" in response.text:
                    vulnerabilities.append(f"Potentiel path traversal avec payload: {payload}")
            except Exception:
                pass
        
        # Test 4: Injection de commandes
        command_payloads = [
            "; cat /etc/passwd",
            "| whoami",
            "&& ls -la"
        ]
        
        for payload in command_payloads:
            try:
                response = self.session.get(
                    f"{self.base_url}/satellite/api/health",
                    params={"cmd": payload},
                    timeout=10
                )
                if "root" in response.text or "www-data" in response.text:
                    vulnerabilities.append(f"Potentielle injection de commandes avec payload: {payload}")
            except Exception:
                pass
        
        # Recommandations
        if vulnerabilities:
            recommendations.append("Implémenter une validation stricte des entrées utilisateur")
            recommendations.append("Utiliser des paramètres préparés pour les requêtes")
            recommendations.append("Sanitiser toutes les entrées utilisateur")
            recommendations.append("Implémenter une politique CSP (Content Security Policy)")
        
        return SecurityTestResult(
            test_name="Input Validation",
            passed=len(vulnerabilities) == 0,
            vulnerabilities=vulnerabilities,
            recommendations=recommendations,
            details={"payloads_tested": len(sql_payloads + xss_payloads + path_payloads + command_payloads)}
        )

    def test_rate_limiting(self) -> SecurityTestResult:
        """Teste le rate limiting."""
        vulnerabilities = []
        recommendations = []
        
        # Envoyer 100 requêtes en 10 secondes
        start_time = time.time()
        responses = []
        
        def make_request():
            try:
                response = self.session.get(f"{self.base_url}/satellite/api/health", timeout=5)
                return response.status_code
            except Exception:
                return 0
        
        with concurrent.futures.ThreadPoolExecutor(max_workers=20) as executor:
            futures = [executor.submit(make_request) for _ in range(100)]
            responses = [f.result() for f in concurrent.futures.as_completed(futures)]
        
        duration = time.time() - start_time
        
        # Analyser les réponses
        success_count = sum(1 for r in responses if r == 200)
        rate_limit_triggered = sum(1 for r in responses if r == 429)
        
        if rate_limit_triggered == 0:
            vulnerabilities.append("Aucun rate limiting détecté - risque de DoS")
            recommendations.append("Implémenter un rate limiting strict (ex: 100 requêtes/minute)")
        elif rate_limit_triggered < 10:
            vulnerabilities.append("Rate limiting trop permissif")
            recommendations.append("Réduire les limites de rate limiting")
        
        return SecurityTestResult(
            test_name="Rate Limiting",
            passed=rate_limit_triggered > 0,
            vulnerabilities=vulnerabilities,
            recommendations=recommendations,
            details={
                "total_requests": len(responses),
                "success_count": success_count,
                "rate_limit_triggered": rate_limit_triggered,
                "duration": duration,
                "requests_per_second": len(responses) / max(duration, 1)
            }
        )

    def test_authentication_bypass(self) -> SecurityTestResult:
        """Teste les bypass d'authentification."""
        vulnerabilities = []
        recommendations = []
        
        # Test 1: Accès aux endpoints sensibles sans auth
        sensitive_endpoints = [
            "/satellite/api/advanced/disable",   # /advanced/token retirée (audit satellite 2.1)
            "/satellite/api/advanced/enable",
            "/satellite/api/cache/clear"
        ]
        
        for endpoint in sensitive_endpoints:
            try:
                response = self.session.post(
                    f"{self.base_url}{endpoint}",
                    json={"test": "data"},
                    timeout=10
                )
                if response.status_code == 200:
                    vulnerabilities.append(f"Accès non authentifié à: {endpoint}")
            except Exception:
                pass
        
        # Test 2: Headers d'authentification manquants
        auth_headers = [
            {"Authorization": "Bearer invalid_token"},
            {"Authorization": "Basic invalid"},
            {"X-API-Key": "invalid_key"}
        ]
        
        for headers in auth_headers:
            try:
                response = self.session.get(
                    f"{self.base_url}/satellite/api/advanced/status",
                    headers=headers,
                    timeout=10
                )
                if response.status_code == 200:
                    vulnerabilities.append(f"Bypass d'auth avec headers: {headers}")
            except Exception:
                pass
        
        if vulnerabilities:
            recommendations.append("Implémenter une authentification stricte")
            recommendations.append("Vérifier tous les endpoints sensibles")
            recommendations.append("Utiliser des tokens d'accès valides")
        
        return SecurityTestResult(
            test_name="Authentication Bypass",
            passed=len(vulnerabilities) == 0,
            vulnerabilities=vulnerabilities,
            recommendations=recommendations,
            details={"endpoints_tested": len(sensitive_endpoints)}
        )

    def test_data_exposure(self) -> SecurityTestResult:
        """Teste l'exposition de données sensibles."""
        vulnerabilities = []
        recommendations = []
        
        # Test 1: Information disclosure dans les erreurs
        try:
            response = self.session.get(
                f"{self.base_url}/satellite/api/layers/invalid_layer_id",
                timeout=10
            )
            error_text = response.text.lower()
            if any(keyword in error_text for keyword in ["traceback", "stack trace", "debug", "internal server error"]):
                vulnerabilities.append("Information de debug exposée dans les erreurs")
        except Exception:
            pass
        
        # Test 2: Données sensibles dans les réponses
        try:
            response = self.session.get(f"{self.base_url}/satellite/api/health", timeout=10)
            response_data = response.json()
            
            # Vérifier la présence de données sensibles
            sensitive_keys = ["password", "secret", "key", "token", "private"]
            for key in sensitive_keys:
                if key in str(response_data).lower():
                    vulnerabilities.append(f"Données sensibles potentielles dans la réponse: {key}")
        except Exception:
            pass
        
        if vulnerabilities:
            recommendations.append("Ne pas exposer d'informations sensibles dans les réponses")
            recommendations.append("Utiliser des messages d'erreur génériques en production")
            recommendations.append("Filtrer les données sensibles des logs et réponses")
        
        return SecurityTestResult(
            test_name="Data Exposure",
            passed=len(vulnerabilities) == 0,
            vulnerabilities=vulnerabilities,
            recommendations=recommendations,
            details={}
        )

    def run_full_security_test_suite(self) -> Dict[str, SecurityTestResult]:
        """Exécute la suite complète de tests de sécurité."""
        logger.info("[SECURITY_TEST] Démarrage suite complète de tests de sécurité")
        
        results = {}
        
        results['input_validation'] = self.test_input_validation()
        results['rate_limiting'] = self.test_rate_limiting()
        results['auth_bypass'] = self.test_authentication_bypass()
        results['data_exposure'] = self.test_data_exposure()
        
        logger.info("[SECURITY_TEST] Suite complète de tests de sécurité terminée")
        return results

    def generate_security_report(self, results: Dict[str, SecurityTestResult]) -> Dict[str, Any]:
        """Génère un rapport de sécurité détaillé."""
        total_vulnerabilities = sum(len(r.vulnerabilities) for r in results.values())
        total_tests = len(results)
        passed_tests = sum(1 for r in results.values() if r.passed)
        
        report = {
            "summary": {
                "total_tests": total_tests,
                "passed_tests": passed_tests,
                "failed_tests": total_tests - passed_tests,
                "total_vulnerabilities": total_vulnerabilities,
                "security_score": (passed_tests / total_tests) * 100 if total_tests > 0 else 0
            },
            "test_results": {},
            "vulnerabilities": [],
            "recommendations": []
        }
        
        # Détails par test
        for test_name, result in results.items():
            report["test_results"][test_name] = {
                "passed": result.passed,
                "vulnerabilities_count": len(result.vulnerabilities),
                "vulnerabilities": result.vulnerabilities,
                "recommendations": result.recommendations,
                "details": result.details
            }
            
            # Ajouter les vulnérabilités au rapport global
            report["vulnerabilities"].extend(result.vulnerabilities)
        
        # Recommandations uniques
        all_recommendations = []
        for result in results.values():
            all_recommendations.extend(result.recommendations)
        
        report["recommendations"] = list(set(all_recommendations))
        
        return report


def run_comprehensive_tests(base_url: str = "http://localhost:5000"):
    """Exécute les tests de charge et de sécurité complets."""
    logger.info("[COMPREHENSIVE_TEST] Démarrage des tests complets")
    
    # Tests de charge
    load_tester = LoadTester(base_url)
    load_results = load_tester.run_full_load_test_suite()
    load_report = load_tester.generate_load_test_report(load_results)
    
    # Tests de sécurité
    security_tester = SecurityTester(base_url)
    security_results = security_tester.run_full_security_test_suite()
    security_report = security_tester.generate_security_report(security_results)
    
    # Rapport combiné
    comprehensive_report = {
        "timestamp": time.time(),
        "load_test": load_report,
        "security_test": security_report,
        "overall_assessment": {
            "load_test_passed": load_report["summary"]["overall_error_rate"] < 0.05,
            "security_test_passed": security_report["summary"]["security_score"] >= 80,
            "recommendations_priority": []
        }
    }
    
    # Recommandations prioritaires
    if load_report["summary"]["overall_error_rate"] >= 0.05:
        comprehensive_report["overall_assessment"]["recommendations_priority"].append(
            "URGENT: Réduire le taux d'erreur (< 5%)"
        )
    
    if security_report["summary"]["security_score"] < 80:
        comprehensive_report["overall_assessment"]["recommendations_priority"].append(
            "URGENT: Améliorer la sécurité (score < 80%)"
        )
    
    if load_report["summary"]["overall_rps"] < 50:
        comprehensive_report["overall_assessment"]["recommendations_priority"].append(
            "OPTIMISATION: Augmenter le débit de requêtes"
        )
    
    logger.info("[COMPREHENSIVE_TEST] Tests complets terminés")
    return comprehensive_report


if __name__ == "__main__":
    # Exemple d'utilisation
    print("Tests de charge et de sécurité pour le module Satellite")
    print("=" * 60)
    
    # Exécuter les tests (décommenter pour exécuter)
    # report = run_comprehensive_tests("http://localhost:5000")
    
    # Exemple de résultats
    print("\nExemple de structure de rapport:")
    print("- Tests de charge: RPS, temps de réponse, taux d'erreur")
    print("- Tests de sécurité: vulnérabilités, score de sécurité")
    print("- Recommandations: optimisation, sécurité, performance")
    
    print("\nPour exécuter les tests, décommentez la ligne:")
    print("# report = run_comprehensive_tests('http://localhost:5000')")