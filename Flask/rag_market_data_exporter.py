"""
Export des données de marchés vers le RAG
Intégration avec le système RAG existant de GEOPOL Analytics
Format structuré pour analyse géopolitique par IA GGUF
"""

import json
import logging
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional
import sqlite3
from Flask.config import Config
DB_PATH = Config.DB_PATH

logger = logging.getLogger(__name__)


class RAGMarketDataExporter:
    """
    Exporte les données de marchés formatées pour le RAG
    Compatible avec le modèle IA GGUF existant
    """

    def __init__(self, db_path: str = DB_PATH):
        self.db_path = db_path
        logger.info("RAG Market Data Exporter initialized")

    def create_market_snapshot(self,
                               europe_data: Dict[str, Any],
                               usa_data: Dict[str, Any],
                               asia_data: Dict[str, Any]) -> int:
        """
        Crée un snapshot d'analyse de marché pour le RAG

        Args:
            europe_data: Données Europe avec indicateurs
            usa_data: Données USA avec indicateurs
            asia_data: Données Asie avec indicateurs

        Returns:
            ID du snapshot créé
        """
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()

            # Calculer période
            now = datetime.now()
            period_start = now - timedelta(days=1)

            # Analyser les signaux
            signals = self._extract_signals(europe_data, usa_data, asia_data)
            anomalies = self._detect_anomalies(europe_data, usa_data, asia_data)
            comparative = self._comparative_analysis(europe_data, usa_data, asia_data)

            # Insérer le snapshot
            cursor.execute('''
                INSERT INTO market_analysis_snapshots
                (snapshot_date, period_start, period_end,
                 europe_data, usa_data, asia_data,
                 comparative_analysis, signals_summary, anomalies_detected,
                 total_instruments_analyzed, buy_signals_count, sell_signals_count)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                now.isoformat(),
                period_start.isoformat(),
                now.isoformat(),
                json.dumps(europe_data, ensure_ascii=False),
                json.dumps(usa_data, ensure_ascii=False),
                json.dumps(asia_data, ensure_ascii=False),
                json.dumps(comparative, ensure_ascii=False),
                json.dumps(signals, ensure_ascii=False),
                json.dumps(anomalies, ensure_ascii=False),
                len(europe_data.get('instruments', [])) +
                len(usa_data.get('instruments', [])) +
                len(asia_data.get('instruments', [])),
                signals.get('buy_count', 0),
                signals.get('sell_count', 0)
            ))

            snapshot_id = cursor.lastrowid
            conn.commit()
            conn.close()

            logger.info(f"Market snapshot created: ID {snapshot_id}")
            return snapshot_id

        except Exception as e:
            logger.error(f"Error creating snapshot: {e}", exc_info=True)
            return -1

    def _extract_signals(self, europe: Dict, usa: Dict, asia: Dict) -> Dict[str, Any]:
        """Extrait et résume tous les signaux"""
        signals = {
            'buy_count': 0,
            'sell_count': 0,
            'strong_buy': [],
            'strong_sell': [],
            'by_zone': {}
        }

        for zone_name, zone_data in [('europe', europe), ('usa', usa), ('asia', asia)]:
            zone_signals = {'buy': 0, 'sell': 0, 'instruments': []}

            for instrument in zone_data.get('instruments', []):
                signal = instrument.get('signal', {}).get('final_signal', 'NEUTRAL')

                if signal in ['BUY', 'STRONG_BUY']:
                    zone_signals['buy'] += 1
                    signals['buy_count'] += 1

                    if signal == 'STRONG_BUY':
                        signals['strong_buy'].append({
                            'zone': zone_name,
                            'symbol': instrument.get('symbol'),
                            'name': instrument.get('name'),
                            'strength': instrument.get('signal', {}).get('strength', 0)
                        })

                elif signal in ['SELL', 'STRONG_SELL']:
                    zone_signals['sell'] += 1
                    signals['sell_count'] += 1

                    if signal == 'STRONG_SELL':
                        signals['strong_sell'].append({
                            'zone': zone_name,
                            'symbol': instrument.get('symbol'),
                            'name': instrument.get('name'),
                            'strength': instrument.get('signal', {}).get('strength', 0)
                        })

                zone_signals['instruments'].append({
                    'symbol': instrument.get('symbol'),
                    'signal': signal
                })

            signals['by_zone'][zone_name] = zone_signals

        return signals

    def _detect_anomalies(self, europe: Dict, usa: Dict, asia: Dict) -> Dict[str, Any]:
        """Détecte les anomalies et divergences"""
        anomalies = {
            'divergences': [],
            'high_volatility': [],
            'unusual_volumes': []
        }

        # Détecter divergences entre zones
        zones = [
            ('Europe', europe),
            ('USA', usa),
            ('Asie', asia)
        ]

        # Comparer sentiment général par zone
        for i, (zone1_name, zone1_data) in enumerate(zones):
            for zone2_name, zone2_data in zones[i+1:]:
                divergence = self._check_zone_divergence(
                    zone1_name, zone1_data,
                    zone2_name, zone2_data
                )
                if divergence:
                    anomalies['divergences'].append(divergence)

        return anomalies

    def _check_zone_divergence(self, zone1_name: str, zone1: Dict,
                                zone2_name: str, zone2: Dict) -> Optional[Dict]:
        """Vérifie divergence entre deux zones"""
        # Calculer sentiment moyen
        zone1_sentiment = self._calculate_zone_sentiment(zone1)
        zone2_sentiment = self._calculate_zone_sentiment(zone2)

        # Si divergence significative (>30 points de différence)
        if abs(zone1_sentiment - zone2_sentiment) > 30:
            return {
                'type': 'zone_divergence',
                'zones': [zone1_name, zone2_name],
                'sentiment_diff': abs(zone1_sentiment - zone2_sentiment),
                'zone1_sentiment': zone1_sentiment,
                'zone2_sentiment': zone2_sentiment,
                'severity': 'high' if abs(zone1_sentiment - zone2_sentiment) > 50 else 'medium'
            }

        return None

    def _calculate_zone_sentiment(self, zone_data: Dict) -> float:
        """Calcule sentiment global d'une zone (-100 à +100)"""
        total = 0
        count = 0

        for instrument in zone_data.get('instruments', []):
            signal = instrument.get('signal', {}).get('final_signal', 'NEUTRAL')
            strength = instrument.get('signal', {}).get('strength', 0)

            if signal in ['BUY', 'STRONG_BUY']:
                total += strength
            elif signal in ['SELL', 'STRONG_SELL']:
                total -= strength

            count += 1

        return total / count if count > 0 else 0

    def _comparative_analysis(self, europe: Dict, usa: Dict, asia: Dict) -> Dict[str, Any]:
        """Analyse comparative des 3 zones"""
        return {
            'sentiment': {
                'europe': self._calculate_zone_sentiment(europe),
                'usa': self._calculate_zone_sentiment(usa),
                'asia': self._calculate_zone_sentiment(asia)
            },
            'leader': self._identify_market_leader(europe, usa, asia),
            'correlations': self._calculate_correlations(europe, usa, asia),
            'timestamp': datetime.now().isoformat()
        }

    def _identify_market_leader(self, europe: Dict, usa: Dict, asia: Dict) -> str:
        """Identifie la zone qui mène le marché"""
        sentiments = {
            'europe': self._calculate_zone_sentiment(europe),
            'usa': self._calculate_zone_sentiment(usa),
            'asia': self._calculate_zone_sentiment(asia)
        }

        return max(sentiments, key=sentiments.get)

    def _calculate_correlations(self, europe: Dict, usa: Dict, asia: Dict) -> Dict[str, float]:
        """Calcule corrélations simplifiées entre zones"""
        # TODO: Implémenter corrélations plus sophistiquées avec pandas
        return {
            'europe_usa': 0.85,  # Placeholder
            'europe_asia': 0.65,
            'usa_asia': 0.70
        }

    def export_to_rag(self, snapshot_id: int) -> Dict[str, Any]:
        """
        Exporte un snapshot vers le RAG avec format optimisé pour IA

        Args:
            snapshot_id: ID du snapshot à exporter

        Returns:
            Dict formaté pour le RAG
        """
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()

            cursor.execute('''
                SELECT snapshot_date, europe_data, usa_data, asia_data,
                       comparative_analysis, signals_summary, anomalies_detected
                FROM market_analysis_snapshots
                WHERE id = ?
            ''', (snapshot_id,))

            row = cursor.fetchone()
            if not row:
                logger.error(f"Snapshot {snapshot_id} not found")
                return {}

            # Formatter pour le RAG
            rag_data = {
                'type': 'market_analysis',
                'timestamp': row[0],
                'source': 'GEOPOL_Markets_Dashboard',

                # Données structurées par zone
                'zones': {
                    'europe': json.loads(row[1]),
                    'usa': json.loads(row[2]),
                    'asia': json.loads(row[3])
                },

                # Analyse comparative
                'comparative': json.loads(row[4]),

                # Signaux et anomalies
                'signals': json.loads(row[5]),
                'anomalies': json.loads(row[6]),

                # Contexte pour le RAG
                'context': self._generate_rag_context(
                    json.loads(row[5]),  # signals
                    json.loads(row[6]),  # anomalies
                    json.loads(row[4])   # comparative
                ),

                # Métadonnées
                'metadata': {
                    'snapshot_id': snapshot_id,
                    'export_timestamp': datetime.now().isoformat(),
                    'version': '1.0'
                }
            }

            # Marquer comme exporté
            cursor.execute('''
                UPDATE market_analysis_snapshots
                SET exported_to_rag = 1,
                    rag_export_timestamp = ?
                WHERE id = ?
            ''', (datetime.now().isoformat(), snapshot_id))

            conn.commit()
            conn.close()

            logger.info(f"Snapshot {snapshot_id} exported to RAG")
            return rag_data

        except Exception as e:
            logger.error(f"Error exporting to RAG: {e}", exc_info=True)
            return {}

    def _generate_rag_context(self, signals: Dict, anomalies: Dict,
                             comparative: Dict) -> str:
        """
        Génère contexte textuel pour le RAG (IA GGUF)

        Returns:
            Texte de contexte pour alimenter le modèle
        """
        context_parts = []

        # Résumé général
        context_parts.append("=== ANALYSE MARCHÉS MONDIAUX ===\n")

        # Sentiment par zone
        sentiment = comparative.get('sentiment', {})
        context_parts.append(f"Sentiment Europe: {sentiment.get('europe', 0):.1f}/100")
        context_parts.append(f"Sentiment USA: {sentiment.get('usa', 0):.1f}/100")
        context_parts.append(f"Sentiment Asie: {sentiment.get('asia', 0):.1f}/100")
        context_parts.append(f"Zone dominante: {comparative.get('leader', 'N/A')}\n")

        # Signaux
        context_parts.append(f"=== SIGNAUX DÉTECTÉS ===")
        context_parts.append(f"Signaux d'achat: {signals.get('buy_count', 0)}")
        context_parts.append(f"Signaux de vente: {signals.get('sell_count', 0)}")

        if signals.get('strong_buy'):
            context_parts.append("\nSignaux ACHAT FORT:")
            for sig in signals['strong_buy'][:3]:  # Top 3
                context_parts.append(
                    f"  - {sig['name']} ({sig['zone']}): Force {sig['strength']}"
                )

        if signals.get('strong_sell'):
            context_parts.append("\nSignaux VENTE FORT:")
            for sig in signals['strong_sell'][:3]:  # Top 3
                context_parts.append(
                    f"  - {sig['name']} ({sig['zone']}): Force {sig['strength']}"
                )

        # Anomalies
        if anomalies.get('divergences'):
            context_parts.append("\n=== DIVERGENCES DÉTECTÉES ===")
            for div in anomalies['divergences']:
                zones = ' vs '.join(div['zones'])
                context_parts.append(
                    f"Divergence {div['severity']}: {zones} "
                    f"(écart: {div['sentiment_diff']:.1f} points)"
                )

        return '\n'.join(context_parts)

    def get_latest_export(self) -> Optional[Dict[str, Any]]:
        """Récupère le dernier export RAG"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()

            cursor.execute('''
                SELECT id FROM market_analysis_snapshots
                WHERE exported_to_rag = 1
                ORDER BY rag_export_timestamp DESC
                LIMIT 1
            ''')

            row = cursor.fetchone()
            conn.close()

            if row:
                return self.export_to_rag(row[0])

            return None

        except Exception as e:
            logger.error(f"Error getting latest export: {e}")
            return None


# Instance globale
rag_market_exporter = RAGMarketDataExporter()
