"""
omega_reporter.py - DS_Agent / EMMA Intelligence Platform

Combine résultats Omega + sources tactiques pour générer un rapport court.
Utilisé pour alimenter le cadre OMEGA du dashboard.
"""

import json
import logging
import os
import urllib.request
import urllib.error
import urllib.parse
from datetime import datetime
from typing import Optional

from internal_auth import internal_headers
from omega_bridge import trigger_sweep, get_current, test_connection

logger = logging.getLogger(__name__)

# ─── Sources tactiques ─────────────────────────────────────────────────────

def load_tactical_sources() -> list:
    """
    Charge la liste hardcodée des sources tactiques.
    Retourne une liste de dicts.
    """
    path = os.path.join(os.path.dirname(__file__), 'tactical_sources.json')
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        logger.warning('[OMEGA] Impossible de charger tactical_sources.json: %s', e)
        return []


def get_latest_tactical_info() -> str:
    """
    Récupère le dernier snippet des sources tactiques.
    Pour l'instant, retourne le premier disponible.
    À l'avenir : pourrait faire du scraping léger.
    """
    sources = load_tactical_sources()
    if not sources:
        return "Aucune source tactique disponible"
    # Prend la source la plus récente (par last_update)
    latest = max(sources, key=lambda s: s.get('last_update', ''))
    return f"{latest['name']}: {latest['last_snippet']}"


# ─── Analyse des variations Omega ──────────────────────────────────────────

def _format_changes(changes: list) -> str:
    """
    Formate les changements significatifs en une ligne lisible.
    """
    if not changes:
        return ""
    # On prend les 3 premiers changements de sévérité highest
    significant = [c for c in changes if c.get('severity') in ('critical', 'high', 'moderate')]
    if not significant:
        return ""
    parts = []
    for c in significant[:3]:
        label = c.get('label', c.get('key', '?'))
        pct = c.get('pct_change', 0)
        # Pour les comptages, on utilise abs_change
        if c.get('type') == 'count':
            abs_chg = c.get('abs_change', 0)
            parts.append(f"{label} {abs_chg:+d}")
        else:
            parts.append(f"{label} {pct:+.1f}%")
    return " • " + " • ".join(parts)


# ─── Génération du rapport ────────────────────────────────────────────────

def generate_omega_report(force_sweep: bool = False) -> dict:
    """
    Génère un rapport complet Omega + sources tactiques.

    Args:
        force_sweep: si True, déclenche un sweep avant de générer le rapport.

    Returns:
        {
            'available': bool,
            'direction': str,
            'critical_count': int,
            'high_count': int,
            'changes_summary': str,
            'tactical_info': str,
            'report_text': str,
            'timestamp': str,
        }
    """
    omega_data = {}
    available = test_connection()
    if available:
        try:
            if force_sweep:
                omega_data = trigger_sweep()
                # Le sweep POST retourne un dict avec 'success', mais le résultat
                # est envoyé via SSE. On récupère le dernier delta avec get_current.
                # On attend 2s pour que le sweep se termine.
                import time
                time.sleep(2)
            omega_data = get_current()
        except Exception as e:
            logger.warning('[OMEGA] Erreur récupération données: %s', e)
            available = False

    tactical = get_latest_tactical_info()

    if not available:
        # Fallback : uniquement sources tactiques
        report = f"{datetime.utcnow().strftime('%H:%M')} - {tactical}"
        return {
            'available': False,
            'direction': 'UNKNOWN',
            'critical_count': 0,
            'high_count': 0,
            'changes_summary': '',
            'tactical_info': tactical,
            'report_text': report,
            'timestamp': datetime.utcnow().isoformat() + 'Z',
        }

    # Données Omega valides
    direction = omega_data.get('direction', 'STABLE')
    changes = omega_data.get('changes', [])
    critical = omega_data.get('critical_count', 0)
    high = omega_data.get('high_count', 0)
    changes_summary = _format_changes(changes)

    # Construction du rapport texte (info tactique + heure uniquement)
    lines = []
    lines.append(f"{datetime.utcnow().strftime('%H:%M')} - {tactical}")

    report = "\n".join(lines)

    return {
        'available': True,
        'direction': direction,
        'critical_count': critical,
        'high_count': high,
        'changes_summary': changes_summary,
        'tactical_info': tactical,
        'report_text': report,
        'timestamp': datetime.utcnow().isoformat() + 'Z',
    }


def save_report_to_log(report: dict):
    """
    Sauvegarde le rapport dans un fichier log journalier.
    """
    log_dir = os.path.join(os.path.dirname(__file__), 'logs')
    os.makedirs(log_dir, exist_ok=True)
    today = datetime.utcnow().strftime('%Y-%m-%d')
    log_path = os.path.join(log_dir, f'omega_{today}.log')
    try:
        with open(log_path, 'a', encoding='utf-8') as f:
            f.write(f"[{report['timestamp']}] {report['report_text']}\n")
    except Exception as e:
        logger.debug('[OMEGA] Impossible d’écrire dans le log: %s', e)


def send_report_to_dashboard(report_text: str, source: str = 'DS_Agent'):
    """
    Envoie un rapport DS_Agent au dashboard via l'API Omega.

    Args:
        report_text: texte du rapport (3-5 lignes)
        source: identifiant de la source (par défaut 'DS_Agent')

    Returns:
        True si l'envoi a réussi, False sinon.
    """
    url = 'http://localhost:5000/api/omega/ds-agent-report'
    data = {
        'report': report_text,
        'source': source,
        'timestamp': datetime.utcnow().isoformat() + 'Z'
    }
    try:
        data_bytes = json.dumps(data).encode('utf-8')
        req = urllib.request.Request(
            url,
            data=data_bytes,
            headers={
                'User-Agent': 'EMMA-DS-Agent/1.0',
                'Content-Type': 'application/json',
                **internal_headers(),
            },
            method='POST'
        )
        with urllib.request.urlopen(req, timeout=3.0) as resp:
            resp_data = resp.read().decode('utf-8', errors='replace')
            if resp_data:
                result = json.loads(resp_data)
                return result.get('success', False)
            return False
    except urllib.error.URLError as e:
        logger.debug('[OMEGA] Échec envoi rapport dashboard: %s', e)
    except Exception as e:
        logger.debug('[OMEGA] Erreur inattendue lors de l\'envoi: %s', e)
    return False


# ─── Point d'entrée CLI ───────────────────────────────────────────────────

if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO)
    print('Generation du rapport Omega...')
    report = generate_omega_report(force_sweep=False)
    print('\n' + report['report_text'])
    print('\n--- Données structurées ---')
    print(json.dumps({k: v for k, v in report.items() if k != 'report_text'}, indent=2, ensure_ascii=False))
    save_report_to_log(report)
    print(f'\nRapport sauvegarde dans logs/omega_{datetime.utcnow().strftime("%Y-%m-%d")}.log')