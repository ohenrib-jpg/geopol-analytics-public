# -*- coding: utf-8 -*-
"""
FluxStrategiques - Integration au systeme d'alertes central GEOPOL
"""

import sqlite3
import os
import json
import logging
from datetime import datetime, timedelta
from typing import List, Dict, Optional, Any

logger = logging.getLogger(__name__)


class FluxStrategiquesAlertsService:
    """
    Service d'integration des alertes FluxStrategiques au systeme central GEOPOL

    Gere:
    - Publication des alertes GDELT vers le systeme central
    - Detection des materiaux a risque critique
    - Notifications de perturbations chaine d'approvisionnement
    """

    SOURCE_NAME = "FluxStrategiques"

    ALERT_CATEGORIES = [
        "supply_chain",
        "materials",
        "geopolitical",
        "price_volatility"
    ]

    SEVERITY_LEVELS = {
        "critical": 4,
        "high": 3,
        "warning": 2,
        "info": 1
    }

    def __init__(self, db_path: str = None, db_manager=None):
        self._db_manager = db_manager  # PostgresDatabaseManager/DatabaseManager (prioritaire)
        if db_path is None and db_manager is None:
            instance_dir = os.path.join(
                os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                'instance'
            )
            db_path = os.path.join(instance_dir, 'geopol.db')
        self.db_path = db_path
        self.init_tables()

    def get_db_connection(self):
        """Connexion a la base de donnees (PostgreSQL si db_manager, SQLite sinon)."""
        if self._db_manager:
            return self._db_manager.get_connection()
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        from Flask.database import get_optimized_connection
        return get_optimized_connection(self.db_path, row_factory=False)

    def init_tables(self):
        """Initialise les tables pour les alertes FluxStrategiques"""
        conn = self.get_db_connection()
        cur = conn.cursor()

        # Table des alertes FluxStrategiques
        cur.execute("""
            CREATE TABLE IF NOT EXISTS flux_strategiques_alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                material_code TEXT,
                title TEXT NOT NULL,
                description TEXT,
                severity TEXT DEFAULT 'warning',
                category TEXT DEFAULT 'supply_chain',
                source TEXT DEFAULT 'GDELT',
                region TEXT DEFAULT 'EU27',
                score REAL,
                metadata TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                acknowledged BOOLEAN DEFAULT 0,
                acknowledged_at TIMESTAMP
            )
        """)

        # Index pour performances
        cur.execute("""
            CREATE INDEX IF NOT EXISTS idx_flux_alerts_created
            ON flux_strategiques_alerts(created_at)
        """)
        cur.execute("""
            CREATE INDEX IF NOT EXISTS idx_flux_alerts_material
            ON flux_strategiques_alerts(material_code)
        """)
        cur.execute("""
            CREATE INDEX IF NOT EXISTS idx_flux_alerts_severity
            ON flux_strategiques_alerts(severity)
        """)

        conn.commit()
        conn.close()

        logger.info("[OK] Tables alertes FluxStrategiques initialisees")

    def publish_alert(
        self,
        title: str,
        description: str = "",
        material_code: str = None,
        severity: str = "warning",
        category: str = "supply_chain",
        source: str = "GDELT",
        region: str = "EU27",
        score: float = None,
        metadata: Dict = None
    ) -> Optional[int]:
        """
        Publie une alerte vers le systeme central

        Args:
            title: Titre de l'alerte
            description: Description detaillee
            material_code: Code du materiau concerne (ex: NEODYMIUM)
            severity: critical, high, warning, info
            category: supply_chain, materials, geopolitical, price_volatility
            source: GDELT, HHI, PRICE, etc.
            region: EU27, USA, CHN, WORLD
            score: Score de risque (0-100)
            metadata: Donnees supplementaires (JSON)

        Returns:
            ID de l'alerte creee ou None en cas d'erreur
        """
        try:
            conn = self.get_db_connection()
            cur = conn.cursor()

            # Heure de création en UTC, écrite explicitement : `NOW()` de PostgreSQL (colonne TIMESTAMP sans fuseau) donnait
            # l'heure locale du serveur, que l'API publiait ensuite avec le suffixe « GMT »
            cur.execute("""
                INSERT INTO flux_strategiques_alerts
                (material_code, title, description, severity, category, source, region, score, metadata, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                material_code,
                title,
                description,
                severity,
                category,
                source,
                region,
                score,
                json.dumps(metadata) if metadata else None,
                _utc_now()
            ))

            alert_id = cur.lastrowid
            conn.commit()
            conn.close()

            logger.info(f"[ALERT] Publiee: {title} (ID: {alert_id}, severity: {severity})")
            return alert_id

        except Exception as e:
            logger.error(f"[ERROR] Publication alerte: {e}")
            return None

    def publish_material_risk_alert(
        self,
        material_code: str,
        score: float,
        indicators: Dict,
        region: str = "EU27"
    ) -> Optional[int]:
        """
        Publie une alerte basee sur le score de risque d'un materiau

        Args:
            material_code: Code du materiau
            score: Score composite de risque
            indicators: Dictionnaire des indicateurs
            region: Region analysee
        """
        # Determiner la severite selon le score
        if score >= 75:
            severity = "critical"
            title = f"Risque CRITIQUE: {material_code}"
        elif score >= 50:
            severity = "high"
            title = f"Risque ELEVE: {material_code}"
        else:
            # Ne pas publier pour les scores faibles
            return None

        # Construire la description
        desc_parts = []
        if indicators.get('concentration', {}).get('risk_score', 0) >= 70:
            desc_parts.append("Concentration de production elevee")
        if indicators.get('geopolitical', {}).get('weighted_risk_score', 0) >= 70:
            desc_parts.append("Instabilite geopolitique des producteurs")
        if indicators.get('price_volatility', {}).get('risk_score', 0) >= 70:
            desc_parts.append("Forte volatilite des prix")
        if indicators.get('trade_dependency', {}).get('risk_score', 0) >= 70:
            desc_parts.append("Dependance aux importations critique")

        description = ". ".join(desc_parts) if desc_parts else f"Score de risque global: {score:.1f}/100"

        return self.publish_alert(
            title=title,
            description=description,
            material_code=material_code,
            severity=severity,
            category="materials",
            source="HHI_ANALYSIS",
            region=region,
            score=score,
            metadata={"indicators": indicators}
        )

    def publish_gdelt_alert(
        self,
        material_code: str,
        gdelt_data: Dict,
        region: str = "EU27"
    ) -> Optional[int]:
        """
        Publie une alerte basee sur les donnees GDELT

        Args:
            material_code: Code du materiau
            gdelt_data: Donnees retournees par GDELT
            region: Region concernee
        """
        if not gdelt_data:
            return None

        # Extraire les informations GDELT
        risk_score = gdelt_data.get('risk_score', 0)
        risk_level = gdelt_data.get('risk_level', 'LOW')

        if risk_level not in ['CRITICAL', 'HIGH']:
            return None

        severity = "critical" if risk_level == "CRITICAL" else "high"

        return self.publish_alert(
            title=f"Alerte GDELT: {material_code}",
            description=gdelt_data.get('summary', 'Perturbation detectee dans les actualites'),
            material_code=material_code,
            severity=severity,
            category="geopolitical",
            source="GDELT",
            region=region,
            score=risk_score,
            metadata=gdelt_data
        )

    def get_alerts(
        self,
        hours: int = 24,
        material_code: str = None,
        severity: str = None,
        category: str = None,
        limit: int = 50
    ) -> List[Dict]:
        """
        Recupere les alertes recentes

        Args:
            hours: Nombre d'heures a remonter
            material_code: Filtrer par materiau
            severity: Filtrer par severite
            category: Filtrer par categorie
            limit: Nombre max d'alertes
        """
        conn = self.get_db_connection()
        cur = conn.cursor()

        cutoff = (datetime.utcnow() - timedelta(hours=hours)).strftime('%Y-%m-%d %H:%M:%S')
        query = """
            SELECT id, material_code, title, description, severity, category,
                   source, region, score, metadata, created_at, acknowledged
            FROM flux_strategiques_alerts
            WHERE created_at >= ? AND """ + VERIFIABLE_ALERTS_SQL + """
        """
        params = [cutoff]

        if material_code:
            query += " AND material_code = ?"
            params.append(material_code)

        if severity:
            query += " AND severity = ?"
            params.append(severity)

        if category:
            query += " AND category = ?"
            params.append(category)

        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)

        cur.execute(query, params)
        rows = cur.fetchall()
        conn.close()

        alerts = []
        for row in rows:
            alerts.append({
                'id': row[0],
                'material_code': row[1],
                'title': row[2],
                'description': row[3],
                'severity': row[4],
                'category': row[5],
                'source': row[6],
                'region': row[7],
                'score': row[8],
                'metadata': json.loads(row[9]) if row[9] else None,
                'created_at': _utc_iso(row[10]),
                'acknowledged': bool(row[11])
            })

        return alerts

    def get_alerts_count(self, hours: int = 24) -> Dict[str, int]:
        """Compte les alertes par severite"""
        conn = self.get_db_connection()
        cur = conn.cursor()

        cutoff = (datetime.utcnow() - timedelta(hours=hours)).strftime('%Y-%m-%d %H:%M:%S')
        cur.execute("""
            SELECT severity, COUNT(*)
            FROM flux_strategiques_alerts
            WHERE created_at >= ? AND """ + VERIFIABLE_ALERTS_SQL + """
            GROUP BY severity
        """, [cutoff])

        rows = cur.fetchall()
        conn.close()

        counts = {sev: 0 for sev in self.SEVERITY_LEVELS.keys()}
        for row in rows:
            counts[row[0]] = row[1]

        counts['total'] = sum(counts.values())
        return counts

    def acknowledge_alert(self, alert_id: int) -> bool:
        """Marque une alerte comme acquittee"""
        conn = self.get_db_connection()
        cur = conn.cursor()

        # Booléen passé en paramètre : « SET acknowledged = 1 » échouait en PostgreSQL (colonne BOOLEAN)
        cur.execute("""
            UPDATE flux_strategiques_alerts
            SET acknowledged = ?, acknowledged_at = ?
            WHERE id = ?
        """, [True, _utc_now(), alert_id])

        success = cur.rowcount > 0
        conn.commit()
        conn.close()

        return success

    def cleanup_old_alerts(self, days: int = 30) -> int:
        """Supprime les alertes plus anciennes que X jours"""
        conn = self.get_db_connection()
        cur = conn.cursor()

        cutoff = (datetime.utcnow() - timedelta(days=days)).strftime('%Y-%m-%d %H:%M:%S')
        cur.execute("""
            DELETE FROM flux_strategiques_alerts
            WHERE created_at < ?
        """, [cutoff])

        deleted = cur.rowcount
        conn.commit()
        conn.close()

        if deleted > 0:
            logger.info(f"[CLEANUP] {deleted} alertes supprimees (> {days} jours)")

        return deleted


def _utc_now() -> str:
    """Instant présent en UTC, sans fuseau (forme des colonnes TIMESTAMP)."""
    return datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')


def _utc_iso(value):
    """Heure de création lue en base (datetime naïf ou texte, toutes deux en UTC) → ISO 8601 suffixé « Z » ; absente → None."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.strftime('%Y-%m-%dT%H:%M:%S') + 'Z'
    text = str(value).strip()
    return text.replace(' ', 'T', 1)[:19] + 'Z' if len(text) >= 19 else text

# Alertes de synthèse GDELT écrites avant la correction du score (audit, addendum 40) : leur `metadata` est la sortie de l'ancien
# calcul, sans `components` ; leur score (toujours 70 : volume + ton absent lu comme 0 + pays inconnu lu comme concentration) n'est
# pas vérifiable. Les lignes restent en base ; elles ne sont plus servies (écran des flux, Trade-Bot, comptes d'OMEGA).
VERIFIABLE_ALERTS_SQL = "NOT (source = 'GDELT_SYNTHESIS' AND (metadata IS NULL OR metadata NOT LIKE '%\"components\"%'))"


# Instance singleton
_alerts_service = None

# Au-delà de cet âge, le générateur est « en panne » : il tourne à 8 h 15 et 20 h 15 UTC (12 h d'écart) + marge
ALERTS_STALE_HOURS = 14


def summarize_last_run(last, now=None) -> dict:
    """État du générateur d'alertes à partir de sa trace (`flux:alerts:last_run`) : {last_run, age_hours, stale}.
    Pas de trace, trace illisible, passage en échec ou trop ancien → `stale` (jamais « aucune alerte » présenté comme sain)."""
    from datetime import datetime
    if not isinstance(last, dict) or not last.get('at'):
        return {'last_run': None, 'age_hours': None, 'stale': True}
    try:
        at = datetime.fromisoformat(str(last['at']).replace('Z', '+00:00')).replace(tzinfo=None)
        age = round(((now or datetime.utcnow()) - at).total_seconds() / 3600.0, 1)
    except ValueError:
        age = None
    return {'last_run': last, 'age_hours': age, 'stale': age is None or age > ALERTS_STALE_HOURS or bool(last.get('error'))}


def get_flux_alerts_service(db_manager=None) -> FluxStrategiquesAlertsService:
    """Retourne l'instance singleton du service d'alertes.
    Utilise db_manager passe en parametre, ou economic_db_manager (PostgreSQL Phase 2) si disponible."""
    global _alerts_service
    # Un service créé SANS base partagée (SQLite local de repli, hors contexte) est refait dès qu'on en fournit une :
    # sinon le choix du premier appel du processus durait toute sa vie (alertes écrites là où le site web ne lit pas)
    if _alerts_service is not None and db_manager is not None and getattr(_alerts_service, '_db_manager', None) is None:
        _alerts_service = None
    if _alerts_service is None:
        if db_manager is None:
            try:
                from flask import current_app
                db_manager = current_app.config.get('economic_db_manager')
            except RuntimeError:
                pass  # Hors contexte Flask
        _alerts_service = FluxStrategiquesAlertsService(db_manager=db_manager)
    return _alerts_service
