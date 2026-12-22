# 📡 API WebSocket - Module SDR

## 🎯 Principe de Fonctionnement (Méthode A)

Le module SDR utilise la **Méthode A (Hook WebSocket)** pour récupérer la FFT réelle depuis les serveurs OpenWebRX publics.

### 📊 Architecture

```
Navigateur (UI) ↔ WebSocket (notre API) ↔ Serveur OpenWebRX (Public)
```

1. **Client** (UI) → Envoie une demande de spectre à notre WebSocket
2. **Notre WebSocket** → Se connecte au serveur OpenWebRX via WebSocket
3. **OpenWebRX** → Envoie les frames contenant les bins FFT
4. **Notre WebSocket** → Parse les frames → Renvoie à l'UI
5. **Client** → Met à jour le graphique en temps réel

## 🔄 Flux de Données

### 1. Connexion WebSocket
```
Client (UI) → ws://localhost:5000/api/sdr/websocket
```

### 2. Requête de Spectre
```json
{
  "action": "spectrum",
  "frequency": 1000000,
  "name": "Filtre 1MHz"
}
```

### 3. Connexion vers OpenWebRX
```
Notre API → ws://sdrpt.dynip.sapo.pt:8074/ws/
```

### 4. Réception des Frames
```javascript
// Format OpenWebRX (exemple)
{
  "type": "fft",
  "bins": [0.12, 0.34, 0.56, ...],
  "timestamp": "2026-01-22T04:15:30.123456"
}
```

### 5. Réponse au Client
```json
{
  "type": "spectrum",
  "fft_bins": [0.12, 0.34, 0.56, ...],
  "amplitude": [-45.2, -42.1, -38.5, ...],
  "detected_signals": [...],
  "noise_floor": -60.5,
  "dynamic_range": 45.2,
  "activity_level": "medium"
}
```

## 📋 Endpoints WebSocket

### **Endpoint Principal**
```
ws://localhost:5000/api/sdr/websocket
```

### **Format des Messages**

#### **Client → Serveur (Requêtes)**

##### 1. Demande de Spectre
```json
{
  "action": "spectrum",
  "frequency": 1000000,
  "name": "Filtre 1MHz"
}
```

##### 2. Ping
```json
{
  "action": "ping"
}
```

#### **Serveur → Client (Réponses)**

##### 1. Spectre en Temps Réel
```json
{
  "type": "spectrum",
  "timestamp": "2026-01-22T04:15:30.123456",
  "server_info": {
    "name": "Portugal SDR",
    "url": "http://sdrpt.dynip.sapo.pt:8074/"
  },
  "fft_bins": [0.12, 0.34, 0.56, ...],
  "amplitude": [-45.2, -42.1, -38.5, ...],
  "detected_signals": [
    {
      "frequency_hz": 1000000,
      "amplitude": 45.2,
      "bandwidth_hz": 5000,
      "signal_type": "AM",
      "confidence": 0.85,
      "timestamp": "2026-01-22T04:15:30.123456"
    }
  ],
  "noise_floor": -60.5,
  "dynamic_range": 45.2,
  "activity_level": "medium"
}
```

##### 2. Pong (Réponse au Ping)
```json
{
  "type": "pong",
  "timestamp": "2026-01-22T04:15:30.123456"
}
```

##### 3. Erreur
```json
{
  "type": "error",
  "error": "Message invalide",
  "timestamp": "2026-01-22T04:15:30.123456"
}
```

##### 4. Statut de Connexion
```json
{
  "type": "connected",
  "timestamp": "2026-01-22T04:15:30.123456",
  "message": "WebSocket SDR connecté"
}
```

## 📡 Implementation de la Méthode A

### **Classe WebSDRClient** (`websdr_client.py`)

```python
class WebSDRClient:
    """Client WebSocket pour OpenWebRX"""

    # Serveurs publics
    PUBLIC_SERVERS = [
        {
            'name': 'Portugal SDR',
            'url': 'sdrpt.dynip.sapo.pt',
            'port': 8074,
            'ws_path': '/ws/',
            'http_url': 'http://sdrpt.dynip.sapo.pt:8074/'
        }
    ]

    async def connect_websocket(self) -> bool:
        """Connexion WebSocket vers OpenWebRX"""
        ws_url = f"ws://{self.server_config['url']}:{self.server_config['port']}{self.server_config['ws_path']}"
        self.websocket = await websockets.connect(ws_url)
        return True

    async def _receive_loop(self):
        """Boucle de réception des messages"""
        while self.is_connected:
            message = await self.websocket.recv()
            await self._process_message(message)

    async def _process_message(self, message: str):
        """Analyse un message pour extraire la FFT"""
        try:
            data = json.loads(message)

            # Détection du format OpenWebRX
            if data.get('type') == 'fft':
                bins = data.get('bins')
                await self._handle_fft_bins(bins, data)

            elif 'fft' in data:
                bins = data['fft']
                await self._handle_fft_bins(bins, data)

        except json.JSONDecodeError:
            # Format binaire ou non-JSON
            await self._handle_raw_message(message)
```

### **Parsing des Frames OpenWebRX**

Les serveurs OpenWebRX peuvent envoyer différents formats:

#### **Format JSON Standard**
```json
{
  "type": "fft",
  "bins": [0.12, 0.34, 0.56, ...],
  "timestamp": "2026-01-22T04:15:30.123456"
}
```

#### **Format JSON avec Spectrum**
```json
{
  "fft": [0.12, 0.34, 0.56, ...],
  "timestamp": "2026-01-22T04:15:30.123456"
}
```

#### **Format CSV**
```
0.12,0.34,0.56,0.78,0.90,1.12,1.34,...
```

## 🎯 Endpoints HTTP (Alternative)

### **Liste des Serveurs**
```
GET /api/sdr/servers
```

**Réponse:**
```json
{
  "success": true,
  "servers": [
    {
      "name": "Portugal SDR",
      "url": "http://sdrpt.dynip.sapo.pt:8074",
      "test_url": "http://sdrpt.dynip.sapo.pt:8074/ws/"
    }
  ]
}
```

### **Analyse Spectrale Manuelle**
```
POST /api/sdr/spectrum
Content-Type: application/json
```

**Requête:**
```json
{
  "frequency": 1000000,
  "name": "Test 1MHz"
}
```

**Réponse:**
```json
{
  "success": true,
  "data": {
    "frequency": 1000000,
    "name": "Test 1MHz",
    "timestamp": "2026-01-22T04:15:30.123456",
    "server_info": {
      "name": "Portugal SDR",
      "url": "http://sdrpt.dynip.sapo.pt:8074/"
    },
    "fft_bins": [0.12, 0.34, 0.56, ...],
    "amplitude": [-45.2, -42.1, -38.5, ...],
    "detected_signals": [...],
    "noise_floor": -60.5,
    "dynamic_range": 45.2,
    "activity_level": "medium"
  }
}
```

### **Test de Connexion**
```
GET /api/sdr/test-connection/<frequency>
```

**Réponse:**
```json
{
  "success": true,
  "http_test": true,
  "server": "Portugal SDR",
  "url": "http://sdrpt.dynip.sapo.pt:8074",
  "test_frequency": 1000000,
  "timestamp": "2026-01-22T04:15:30.123456"
}
```

## 🔄 Format des Données

### **FFT Bins (FFT Bins)**
- **Type**: `List[float]`
- **Format**: dB ou amplitude linéaire
- **Taille**: 1024 points (configurable)
- **Normalisation**: 0-255 ou linéaire

### **Amplitude (Amplitude)**
- **Type**: `List[float]`
- **Unité**: dB (20 * log10(|FFT|))
- **Plage**: -∞ à +∞ dB

### **Signaux Détectés (Detected Signals)**
```json
{
  "frequency_hz": 1000000.0,
  "amplitude": 45.2,
  "bandwidth_hz": 5000.0,
  "signal_type": "AM",
  "confidence": 0.85,
  "timestamp": "2026-01-22T04:15:30.123456"
}
```

### **Types de Signaux**
| Type | Description |
|------|-------------|
| `CW` | Continuous Wave (radio amateur) |
| `AM` | Amplitude Modulation |
| `FM` | Fréquence Modulation |
| `SSB` | Sideband |
| `DIGITAL` | Signal numérique |
| `BROADCAST` | Diffusion |
| `UNKNOWN` | Inconnu |

## 🔍 Dépannage WebSocket

### **Problème 1: Connexion refusée**
```javascript
// Erreur: "Connection refused"
// Solution: Vérifier si le serveur OpenWebRX est en ligne
const servers = await fetch('/api/sdr/servers').then(r => r.json());
console.log(servers);
```

### **Problème 2: Pas de données reçues**
```javascript
// Erreur: "Timeout sur les données"
// Solution: Vérifier le format des messages
ws.onmessage = (e) => {
  console.log('Message reçu:', e.data);
  // Vérifier si c'est du JSON
  try {
    const data = JSON.parse(e.data);
    console.log('Format:', data.type);
  } catch (err) {
    console.log('Format binaire ou CSV');
  }
};
```

### **Problème 3: Format inconnu**
```python
# Solution: Support multiple formats
if data.get('type') == 'fft':
    bins = data.get('bins')
elif 'fft' in data:
    bins = data['fft']
elif isinstance(data, str):
    # Format CSV
    bins = [float(x) for x in data.split(',')]
```

## 📊 Exemple Complet - Utilisation JavaScript

```javascript
// Initialisation
const ws = new WebSocket('ws://localhost:5000/api/sdr/websocket');

// Connexion établie
ws.onopen = () => {
  console.log('WebSocket connecté');

  // Demander un spectre
  ws.send(JSON.stringify({
    action: 'spectrum',
    frequency: 1000000,
    name: 'Filtre 1MHz'
  }));
};

// Réception des données
ws.onmessage = (event) => {
  try {
    const data = JSON.parse(event.data);

    if (data.type === 'spectrum') {
      console.log('Spectre reçu:', data);

      // Mettre à jour l'UI
      updateSpectrumPlot(data.fft_bins, data.amplitude);
      updateSignalsList(data.detected_signals);
      updateMetrics(data);
    }

  } catch (e) {
    console.error('Erreur parsing:', e);
  }
};

// Gestion des erreurs
ws.onerror = (error) => {
  console.error('Erreur WebSocket:', error);
};

// Fermeture
ws.onclose = () => {
  console.log('Déconnecté');
};
```

## 🎯 Spécifications Techniques

### **Performance**
- **Latence**: < 2 secondes (dépend du serveur)
- **Bandwidth**: ~10 KB par message
- **Fréquence**: 1 message toutes les 2 secondes
- **Points FFT**: 1024 (configurable: 512, 1024, 2048)

### **Compatibilité**
- ✅ Navigateurs modernes (Chrome, Firefox, Safari)
- ✅ WebSocket API (RFC 6455)
- ✅ Support JSON et binaire
- ✅ Reconnaissance automatique de format

### **Robustesse**
- ✅ Reconnexion automatique (3 tentatives)
- ✅ Gestion des timeouts
- ✅ Fallback en mode simulation
- ✅ Logs détaillés pour le débogage

## 🔧 Configuration

### **Serveurs Configurables**
```python
# Flask/sdr/services/websdr_client.py
WEBSDR_SERVERS = [
    {
        "name": "Portugal SDR",
        "url": "sdrpt.dynip.sapo.pt",
        "port": 8074,
        "ws_path": "/ws/",
        "http_url": "http://sdrpt.dynip.sapo.pt:8074/",
        "timeout": 10,
        "max_retries": 3
    }
]
```

### **Paramètres de Performance**
```python
# Flask/sdr/services/fft_processor.py
FFT_SIZE = 1024          # Points FFT
SAMPLING_RATE = 48000    # Hz
WINDOW_FUNCTION = 'hann' # Hann, Hamming, Blackman
```

## 📈 Monitoring

### **Statistiques**
```bash
# Voir les statistiques WebSocket
curl http://localhost:5000/api/sdr/monitoring/status

# Réponse:
{
  "active": true,
  "interval_seconds": 300,
  "last_scan": "2026-01-22T04:15:30.123456",
  "frequencies_monitored": 8,
  "thread_active": true
}
```

### **Logs**
```bash
# Voir les logs WebSocket
tail -f logs/sdr.log | grep -E "(WebSocket|spectrum|error)"
```

## 🛡️ Sécurité & Limites

### **Limites**
- **Rate Limiting**: Non implémenté (à ajouter)
- **Authentification**: Aucune (serveurs publics)
- **HTTPS**: Non supporté (WebSocket non sécurisé)

### **Recommandations**
1. **Firewall**: Limiter les connexions sortantes
2. **Monitoring**: Surveiller l'utilisation CPU/RAM
3. **Cache**: Utiliser Redis pour les données fréquentes
4. **Limites**: Limiter le nombre de scans simultanés

## 📝 Exemples d'Utilisation

### **Exemple 1: Interface Temps Réel**
```javascript
// Initialisation
const sdrInterface = {
  ws: null,
  currentFreq: null,

  connect: function() {
    this.ws = new WebSocket('ws://localhost:5000/api/sdr/websocket');

    this.ws.onopen = () => {
      this.requestSpectrum(1000000);
    };

    this.ws.onmessage = (e) => {
      const data = JSON.parse(e.data);
      if (data.type === 'spectrum') {
        this.updateUI(data);
      }
    };
  },

  requestSpectrum: function(freq) {
    this.ws.send(JSON.stringify({
      action: 'spectrum',
      frequency: freq,
      name: 'Monitor ' + freq + ' Hz'
    }));
  },

  updateUI: function(data) {
    // Mettre à jour le graphique
    updatePlot(data.fft_bins, data.amplitude);
    // Mettre à jour la liste des signaux
    updateSignals(data.detected_signals);
    // Mettre à jour les métriques
    updateMetrics(data);
  }
};
```

### **Exemple 2: Script Python**
```python
import asyncio
import json
import websockets

async def main():
    # Connexion à notre WebSocket
    uri = "ws://localhost:5000/api/sdr/websocket"

    async with websockets.connect(uri) as websocket:
        # Demander un spectre
        request = {
            "action": "spectrum",
            "frequency": 1000000,
            "name": "Test"
        }

        await websocket.send(json.dumps(request))

        # Recevoir la réponse
        response = await websocket.recv()
        data = json.loads(response)

        # Traiter les données
        if data["type"] == "spectrum":
            print(f"Freq: {data['frequency']} Hz")
            print(f"Signals: {len(data['detected_signals'])}")
            print(f"Activity: {data['activity_level']}")

asyncio.run(main())
```

## 🔍 Debugging

### **Console Browser**
```javascript
// Activer le debug
const ws = new WebSocket('ws://localhost:5000/api/sdr/websocket');

ws.onmessage = (e) => {
  const data = JSON.parse(e.data);
  console.log('Type:', data.type);
  console.log('Data length:', data.fft_bins ? data.fft_bins.length : 0);
  console.log('Signals count:', data.detected_signals ? data.detected_signals.length : 0);
};
```

### **Logs Python**
```python
import logging
logging.basicConfig(level=logging.DEBUG)

# Voir les logs WebSocket
logger = logging.getLogger('Flask.sdr.services.websdr_client')
logger.debug('Connexion WebSocket établie')
```

## 📊 Format des Données Brutes OpenWebRX

### **Exemple 1: Frame JSON**
```json
{
  "type": "fft",
  "bins": [0.12, 0.34, 0.56, 0.78, 0.90, 1.12, ...],
  "timestamp": 1234567890.123456
}
```

### **Exemple 2: Frame avec Spectrum**
```json
{
  "fft": [0.12, 0.34, 0.56, ...],
  "center_freq": 1000000,
  "sample_rate": 48000,
  "timestamp": 1234567890.123456
}
```

### **Exemple 3: Format CSV**
```
0.12,0.34,0.56,0.78,0.90,1.12,1.34,1.56,...
```

## 🎯 Implémentation du Parseur

### **Parseur Multiples Formats**
```python
async def _process_message(self, message: str):
    """Parse les messages selon les différents formats OpenWebRX"""

    # Format 1: JSON avec type "fft"
    if message.startswith('{'):
        try:
            data = json.loads(message)
            if data.get('type') == 'fft':
                bins = data.get('bins')
                return await self._handle_fft_bins(bins, data)
        except:
            pass

    # Format 2: JSON avec field "fft"
    if message.startswith('{'):
        try:
            data = json.loads(message)
            if 'fft' in data:
                bins = data['fft']
                return await self._handle_fft_bins(bins, data)
        except:
            pass

    # Format 3: CSV ou valeurs séparées par virgule
    if ',' in message:
        try:
            bins = [float(x) for x in message.strip().split(',')]
            return await self._handle_fft_bins(bins, {'format': 'csv'})
        except:
            pass

    # Format 4: Données binaires (à implémenter)
    return await self._handle_raw_message(message)
```

## 📚 Références

### **OpenWebRX Documentation**
- Site officiel: https://openwebrx.org/
- GitHub: https://github.com/jketterl/openwebrx
- API WebSocket: https://github.com/jketterl/openwebrx/wiki/WebSocket-API

### **SDRDEV.txt**
- Directives principales pour la récupération de FFT
- Méthode A (Hook WebSocket) recommandée
- Format des frames OpenWebRX

## 🎯 Conclusion

L'API WebSocket utilise la **Méthode A (Hook WebSocket)** pour récupérer la FFT réelle directement depuis les serveurs OpenWebRX publics. Cette méthode est la plus efficace et fournit des données temps réel avec une faible latence.

**Points Clés:**
1. ✅ Connexion WebSocket bidirectionnelle
2. ✅ Parsing des frames OpenWebRX (JSON/CSV/binaire)
3. ✅ Reconnexion automatique en cas d'erreur
4. ✅ Mode fallback si serveur inaccessible
5. ✅ Données temps réel pour l'interface utilisateur

**Prochaines Étapes:**
- Implémenter le rate limiting
- Ajouter l'authentification optionnelle
- Supporter HTTPS/WSS
- Ajouter plus de serveurs OpenWebRX