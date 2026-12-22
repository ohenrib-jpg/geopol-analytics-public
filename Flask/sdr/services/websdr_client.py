"""
WebSDR Client - Connexion WebSocket aux serveurs OpenWebRX

Ce service est responsable de :
- Connexion aux serveurs OpenWebRX via WebSocket
- Récupération des frames contenant les bins FFT
- Parsing des données selon les formats OpenWebRX
- Gestion des reconnexions et erreurs

Méthode A: Hook WebSocket (prioritaire selon SDRDEV.txt)
"""

import asyncio
import websockets
import json
import logging
import numpy as np
from typing import Dict, List, Any, Optional, Callable
from datetime import datetime
import aiohttp

logger = logging.getLogger(__name__)


class WebSDRClient:
    """
    Client WebSocket pour OpenWebRX
    Récupère les bins FFT depuis des serveurs WebSDR publics
    """

    # Serveurs OpenWebRX publics (testables)
    PUBLIC_SERVERS = [
        {
            'name': 'Portugal SDR',
            'url': 'sdrpt.dynip.sapo.pt',
            'port': 8074,
            'ws_path': '/ws/',
            'http_url': 'http://sdrpt.dynip.sapo.pt:8074/'
        },
        {
            'name': 'Remote Radio UK',
            'url': 'remoteradio.changeip.org',
            'port': 8077,
            'ws_path': '/ws/',
            'http_url': 'http://remoteradio.changeip.org:8077/'
        },
        {
            'name': 'Berlin SDR',
            'url': 'thomas0177.ddns.net',
            'port': 8074,
            'ws_path': '/ws/',
            'http_url': 'http://thomas0177.ddns.net:8074/'
        }
    ]

    def __init__(self, server_config: Optional[Dict[str, Any]] = None):
        """
        Initialise le WebSDR Client

        Args:
            server_config: Configuration du serveur (si None, utilise le premier public)
        """
        self.server_config = server_config or self.PUBLIC_SERVERS[0]
        self.websocket = None
        self.is_connected = False
        self.fft_bins_callback: Optional[Callable] = None
        self.session = None

        # Configuration
        self.timeout = aiohttp.ClientTimeout(total=10)
        self.reconnect_delay = 5
        self.max_reconnect_attempts = 3

        logger.info(f"[WebSDRClient] Initialisé pour {self.server_config['name']}")

    async def connect_websocket(self) -> bool:
        """
        Établit la connexion WebSocket avec le serveur OpenWebRX

        Retourne:
            True si succès, False sinon
        """
        try:
            ws_url = f"ws://{self.server_config['url']}:{self.server_config['port']}{self.server_config['ws_path']}"

            logger.info(f"[WebSDRClient] Connexion à {ws_url}")

            self.websocket = await websockets.connect(ws_url)
            self.is_connected = True

            logger.info(f"[WebSDRClient] Connecté à {self.server_config['name']}")

            # Démarrer la boucle de réception
            asyncio.create_task(self._receive_loop())

            return True

        except Exception as e:
            logger.error(f"[WebSDRClient] Erreur connexion WebSocket: {e}")
            self.is_connected = False
            return False

    async def _receive_loop(self):
        """
        Boucle de réception des messages WebSocket
        Détecte les frames contenant les bins FFT
        """
        try:
            while self.is_connected and self.websocket:
                try:
                    message = await self.websocket.recv()
                    await self._process_message(message)

                except websockets.exceptions.ConnectionClosed:
                    logger.warning("[WebSDRClient] Connexion WebSocket fermée")
                    self.is_connected = False
                    break

                except Exception as e:
                    logger.error(f"[WebSDRClient] Erreur réception message: {e}")
                    await asyncio.sleep(1)

        except Exception as e:
            logger.error(f"[WebSDRClient] Erreur boucle réception: {e}")
            self.is_connected = False

    async def _process_message(self, message: str):
        """
        Analyse un message WebSocket pour extraire les bins FFT

        Format typique OpenWebRX:
        - JSON avec type="fft" et data contenant les bins
        - Ou format binaire avec header spécifique
        """
        try:
            # Essayer de parser en JSON
            data = json.loads(message)

            # Vérifier si c'est une frame FFT
            if isinstance(data, dict):
                # Format 1: {type: "fft", bins: [...]}
                if data.get('type') == 'fft':
                    bins = data.get('bins')
                    if bins:
                        await self._handle_fft_bins(bins, data)
                        return

                # Format 2: Divers messages OpenWebRX
                if 'fft' in data:
                    bins = data['fft']
                    await self._handle_fft_bins(bins, data)
                    return

                # Format 3: Données spectrum avec bins
                if 'spectrum' in data and 'bins' in data['spectrum']:
                    bins = data['spectrum']['bins']
                    await self._handle_fft_bins(bins, data)
                    return

            # Si pas JSON valide, essayer d'autres formats
            await self._handle_raw_message(message)

        except json.JSONDecodeError:
            # Message non-JSON, essayer format binaire ou autre
            await self._handle_raw_message(message)
        except Exception as e:
            logger.error(f"[WebSDRClient] Erreur traitement message: {e}")

    async def _handle_fft_bins(self, bins: Any, metadata: Dict[str, Any]):
        """
        Traite les bins FFT reçus
        """
        try:
            # Convertir en numpy array si nécessaire
            if isinstance(bins, list):
                fft_array = np.array(bins, dtype=np.float64)
            elif isinstance(bins, np.ndarray):
                fft_array = bins
            else:
                logger.warning(f"[WebSDRClient] Format bins inattendu: {type(bins)}")
                return

            # Normaliser si nécessaire (certaines implémentations utilisent 0-255)
            if fft_array.max() <= 255 and fft_array.min() >= 0:
                fft_array = fft_array / 255.0

            # Créer résultat
            result = {
                'fft_bins': fft_array,
                'timestamp': datetime.utcnow().isoformat(),
                'server': self.server_config['name'],
                'sample_count': len(fft_array),
                'metadata': metadata
            }

            # Appeler le callback si défini
            if self.fft_bins_callback:
                self.fft_bins_callback(result)

            logger.debug(f"[WebSDRClient] FFT reçue: {len(fft_array)} bins")

        except Exception as e:
            logger.error(f"[WebSDRClient] Erreur traitement bins FFT: {e}")

    async def _handle_raw_message(self, message: str):
        """
        Traite les messages non-JSON (format binaire ou texte brut)
        """
        try:
            # Essayer de détecter si c'est des données binaires
            # OpenWebRX peut envoyer du binaire encodé
            if isinstance(message, str):
                # Essayer de parser comme CSV ou format texte
                parts = message.strip().split(',')
                if len(parts) > 10:  # Minimum de bins
                    try:
                        bins = [float(p) for p in parts]
                        await self._handle_fft_bins(bins, {'format': 'csv'})
                    except ValueError:
                        pass

            logger.debug(f"[WebSDRClient] Message brut non traité: {type(message)}")

        except Exception as e:
            logger.error(f"[WebSDRClient] Erreur traitement message brut: {e}")

    async def test_connection_http(self) -> Dict[str, Any]:
        """
        Teste la connexion HTTP pour vérifier si le serveur est actif.
        
        LOGIQUE DE STATUT CORRIGÉE:
        - Un serveur est VIVANT (online) s'il répond à la requête HTTP
          (peu importe le code: 200, 403, 401, 500, etc.)
        - Un serveur est MORT (offline) s'il ne répond pas du tout
          (timeout, erreur DNS, erreur réseau)
        
        Retourne:
            Dictionnaire avec:
            - 'online': True si le serveur a répondu (vivant)
            - 'accessible': True si le code HTTP < 400
            - 'is_websdr': True si c'est un serveur WebSDR détecté
            - 'status_code': Code HTTP retourné
        """
        try:
            async with aiohttp.ClientSession(timeout=self.timeout) as session:
                http_url = self.server_config['http_url']

                async with session.get(http_url) as response:
                    status_code = response.status
                    is_accessible = status_code < 400
                    
                    # ✅ CORRECTION: Le serveur a RÉPONDU, il est donc VIVANT (online)
                    # Même un 403/401/500 signifie que le serveur fonctionne
                    result = {
                        'online': True,  # Le serveur a répondu
                        'accessible': is_accessible,
                        'status_code': status_code,
                        'is_websdr': False
                    }
                    
                    if is_accessible:
                        html = await response.text()
                        # Vérifier si c'est bien un serveur WebSDR
                        if 'WebSDR' in html or 'websdr' in html.lower() or 'openwebrx' in html.lower():
                            result['is_websdr'] = True
                            logger.info(f"[WebSDRClient] Serveur {self.server_config['name']} actif et WebSDR détecté")
                        else:
                            logger.warning(f"[WebSDRClient] Serveur {self.server_config['name']} actif mais pas un WebSDR détecté")
                    else:
                        logger.warning(f"[WebSDRClient] Serveur {self.server_config['name']} VIVANT mais pas accessible (HTTP {status_code})")
                    
                    return result

        except aiohttp.ClientError as e:
            # ❌ Erreur de connexion = serveur MORT (offline)
            logger.error(f"[WebSDRClient] Serveur {self.server_config['name']} OFFLINE: {e}")
            return {
                'online': False,
                'accessible': False,
                'status_code': 0,
                'is_websdr': False,
                'error': str(e)
            }
        except Exception as e:
            logger.error(f"[WebSDRClient] Erreur test HTTP: {e}")
            return {
                'online': False,
                'accessible': False,
                'status_code': 0,
                'is_websdr': False,
                'error': str(e)
            }

    async def scan_all_public_servers(self) -> List[Dict[str, Any]]:
        """
        Scanne tous les serveurs publics et teste leur disponibilité

        Retourne:
            Liste des serveurs avec leur statut
        """
        results = []

        for server in self.PUBLIC_SERVERS:
            client = WebSDRClient(server)

            # Test HTTP - retourne maintenant un dictionnaire
            test_result = await client.test_connection_http()

            results.append({
                'name': server['name'],
                'url': server['http_url'],
                'online': test_result.get('online', False),
                'accessible': test_result.get('accessible', False),
                'is_websdr': test_result.get('is_websdr', False),
                'status_code': test_result.get('status_code', 0),
                'timestamp': datetime.utcnow().isoformat()
            })

            status_str = 'ONLINE' if test_result.get('online') else 'OFFLINE'
            accessible_str = 'ACCESSIBLE' if test_result.get('accessible') else 'NOT ACCESSIBLE'
            logger.info(f"[WebSDRClient] {server['name']}: {status_str} ({accessible_str})")

        return results

    async def get_fft_from_server(self, frequency_hz: float = None, duration: float = 1.0) -> Optional[Dict[str, Any]]:
        """
        Récupère une FFT depuis le serveur (méthode synchrone pour usage simple)

        Args:
            frequency_hz: Fréquence à surveiller (optionnel)
            duration: Durée de l'échantillonnage

        Retourne:
            Dictionnaire avec les bins FFT ou None si erreur
        """
        try:
            # Essayer de se connecter
            if not self.is_connected:
                if not await self.connect_websocket():
                    return None

            # Attendre la prochaine frame FFT
            # Pour l'instant, on utilise un timeout simple
            # Dans une implémentation complète, on aurait un système de queue

            import asyncio

            # Collecter les bins pendant la durée spécifiée
            bins_collected = []

            async def collect_bins():
                start_time = asyncio.get_event_loop().time()
                while asyncio.get_event_loop().time() - start_time < duration:
                    # On attend que _handle_fft_bins ajoute les données
                    await asyncio.sleep(0.1)

            # Définir un callback temporaire
            def fft_callback(result):
                bins_collected.append(result['fft_bins'])

            self.fft_bins_callback = fft_callback

            # Lancer la collecte
            await collect_bins()

            self.fft_bins_callback = None

            if bins_collected:
                # Moyenner toutes les bins collectées
                all_bins = np.mean(bins_collected, axis=0)

                return {
                    'fft_bins': all_bins,
                    'sample_count': len(all_bins),
                    'server': self.server_config['name'],
                    'timestamp': datetime.utcnow().isoformat()
                }

            return None

        except Exception as e:
            logger.error(f"[WebSDRClient] Erreur récupération FFT: {e}")
            return None

    async def disconnect(self):
        """
        Ferme la connexion WebSocket proprement
        """
        try:
            self.is_connected = False
            if self.websocket:
                await self.websocket.close()
                self.websocket = None
            logger.info("[WebSDRClient] Déconnecté")
        except Exception as e:
            logger.error(f"[WebSDRClient] Erreur déconnexion: {e}")


class WebSDRSimpleScanner:
    """
    Scanner simple pour récupérer une FFT rapide depuis un serveur OpenWebRX
    Utilisation sans gestion de connexion persistante
    """

    @staticmethod
    async def fetch_fft_bins(server_url: str, timeout: float = 5.0) -> Optional[np.ndarray]:
        """
        Récupère les bins FFT depuis un serveur OpenWebRX

        Args:
            server_url: URL du serveur OpenWebRX (ex: sdrpt.dynip.sapo.pt:8074)
            timeout: Timeout de connexion

        Retourne:
            Array numpy des bins FFT ou None si erreur
        """
        try:
            # Essayer WebSocket d'abord
            ws_url = f"ws://{server_url}/ws/"

            async with websockets.connect(ws_url, timeout=timeout) as websocket:
                # Attendre un message
                message = await asyncio.wait_for(websocket.recv(), timeout=timeout)

                # Parser le message
                data = json.loads(message)

                # Extraire les bins
                bins = None
                if isinstance(data, dict):
                    if data.get('type') == 'fft':
                        bins = data.get('bins')
                    elif 'fft' in data:
                        bins = data['fft']
                    elif 'spectrum' in data and 'bins' in data['spectrum']:
                        bins = data['spectrum']['bins']

                if bins and isinstance(bins, list):
                    fft_array = np.array(bins, dtype=np.float64)
                    logger.info(f"[WebSDRSimpleScanner] FFT récupérée: {len(fft_array)} bins")
                    return fft_array

        except Exception as e:
            logger.debug(f"[WebSDRSimpleScanner] WebSocket échoué: {e}")

        # Si WebSocket échoue, essayer avec une requête HTTP spécifique
        try:
            import aiohttp

            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout)) as session:
                # Certaines implémentations ont une API HTTP pour récupérer le spectre
                # Ex: http://server:port/spectrum ou /fft
                endpoints = ['/spectrum', '/fft', '/api/spectrum']

                for endpoint in endpoints:
                    try:
                        http_url = f"http://{server_url}{endpoint}"
                        async with session.get(http_url) as response:
                            if response.status == 200:
                                data = await response.json()

                                # Extraire les bins
                                bins = None
                                if 'fft' in data:
                                    bins = data['fft']
                                elif 'spectrum' in data:
                                    bins = data['spectrum']

                                if bins and isinstance(bins, list):
                                    fft_array = np.array(bins, dtype=np.float64)
                                    logger.info(f"[WebSDRSimpleScanner] FFT HTTP: {len(fft_array)} bins")
                                    return fft_array
                    except:
                        continue

        except Exception as e:
            logger.error(f"[WebSDRSimpleScanner] Erreur HTTP: {e}")

        return None


# ============================================================================
# FACTORY FUNCTION POUR FACILEMENT OBTENIR UN CLIENT
# ============================================================================

def create_websdr_client(server_name: str = None) -> Optional[WebSDRClient]:
    """
    Crée une instance de WebSDRClient configurée

    Args:
        server_name: Nom du serveur ou None pour premier disponible

    Retourne:
        Instance WebSDRClient configurée
    """
    if server_name:
        # Trouver le serveur par nom
        for server in WebSDRClient.PUBLIC_SERVERS:
            if server['name'].lower() == server_name.lower():
                return WebSDRClient(server)
        logger.warning(f"[WebSDRClient] Serveur '{server_name}' non trouvé")
        return None

    # Utiliser le premier serveur
    return WebSDRClient()


# ============================================================================
# DÉMONSTRATION D'UTILISATION
# ============================================================================

async def demo_websdr_client():
    """
    Démonstration de l'utilisation du WebSDRClient
    """
    import sys

    print("=== Démonstration WebSDRClient ===\n")

    # 1. Scanner les serveurs disponibles
    print("1. Scan des serveurs publics...")
    scanner = WebSDRClient()
    servers = await scanner.scan_all_public_servers()

    for server in servers:
        status = "✅ ONLINE" if server['online'] else "❌ OFFLINE"
        print(f"  - {server['name']}: {status}")

    # 2. Tester connexion à un serveur en ligne
    print("\n2. Connexion à un serveur en ligne...")
    online_servers = [s for s in servers if s['online']]

    if online_servers:
        selected = online_servers[0]
        client = WebSDRClient(WebSDRClient.PUBLIC_SERVERS[0])

        print(f"  - Serveur sélectionné: {selected['name']}")

        # Test HTTP - retourne un dictionnaire
        http_result = await client.test_connection_http()
        http_ok = http_result.get('online', False) if isinstance(http_result, dict) else bool(http_result)
        print(f"  - Test HTTP: {'✅ OK' if http_ok else '❌ ÉCHEC'}")

        if http_ok:
            # Essayer de récupérer une FFT
            print("\n3. Tentative récupération FFT (3 secondes)...")
            fft_data = await client.get_fft_from_server(duration=3.0)

            if fft_data:
                print(f"  ✅ FFT récupérée!")
                print(f"  - Bins: {len(fft_data['fft_bins'])}")
                print(f"  - Valeur min: {fft_data['fft_bins'].min():.2f}")
                print(f"  - Valeur max: {fft_data['fft_bins'].max():.2f}")
                print(f"  - Moyenne: {fft_data['fft_bins'].mean():.2f}")
            else:
                print("  ❌ Aucune FFT récupérée (serveur peut ne pas envoyer de données)")

        await client.disconnect()
    else:
        print("  Aucun serveur en ligne disponible")

    print("\n=== Fin de la démonstration ===")


if __name__ == "__main__":
    # Configuration logging
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )

    # Exécuter la démo
    asyncio.run(demo_websdr_client())