# Guide de Production - Module Satellite

## Sommaire

1. [Prérequis Système](#prerequis-systeme)
2. [Configuration Production](#configuration-production)
3. [Déploiement](#deploiement)
4. [Monitoring et Surveillance](#monitoring-et-surveillance)
5. [Sécurité](#securite)
6. [Performance](#performance)
7. [Maintenance](#maintenance)
8. [Troubleshooting](#troubleshooting)
9. [Checklist Production](#checklist-production)

## Prérequis Système

### Configuration Matérielle Recommandée

**Pour un déploiement de production :**

- **CPU**: 8 cœurs minimum (16 recommandé)
- **RAM**: 16 GB minimum (32 GB recommandé)
- **Stockage**: 100 GB SSD minimum (500 GB recommandé)
- **Réseau**: 1 Gbps minimum

**Pour un déploiement de développement/test :**

- **CPU**: 4 cœurs
- **RAM**: 8 GB
- **Stockage**: 50 GB SSD
- **Réseau**: 100 Mbps

### Dépendances Logicielles

```bash
# Système
sudo apt-get update
sudo apt-get install -y python3.10 python3.10-venv python3.10-dev
sudo apt-get install -y nginx supervisor
sudo apt-get install -y redis-server postgresql

# Python packages (déjà installés via requirements.txt)
pip install -r requirements.txt
```

### Environnement Python

```bash
# Créer l'environnement virtuel
python3.10 -m venv venv
source venv/bin/activate

# Installer les dépendances
pip install -r requirements.txt

# Vérifier l'installation
python -c "import ultralytics; print('YOLO OK')"
python -c "import numpy; print('NumPy OK')"
```

## Configuration Production

### Variables d'Environnement

Créer un fichier `.env.production` :

```bash
# Base URL
FLASK_APP=app.py
FLASK_ENV=production
FLASK_DEBUG=False

# Base de données
DATABASE_URL=postgresql://user:password@localhost/geopol_prod
REDIS_URL=redis://localhost:6379/0

# Cache
CACHE_TYPE=redis
CACHE_REDIS_URL=redis://localhost:6379/1

# Sécurité
SECRET_KEY=votre_clé_secrète_très_longue_et_aléatoire
CORS_ORIGINS=https://votre-domaine.com

# Satellite
SATELLITE_MAX_ZOOM=16
SATELLITE_MAX_TILES=16
YOLO_MODEL_PATH=/chemin/vers/yolov8s.pt

# Logs
LOG_LEVEL=INFO
LOG_FILE=/var/log/geopol/satellite.log
```

### Configuration Nginx

Créer `/etc/nginx/sites-available/geopol-satellite` :

```nginx
server {
    listen 80;
    server_name votre-domaine.com;
    
    # Redirection HTTPS
    return 301 https://$server_name$request_uri;
}

server {
    listen 443 ssl http2;
    server_name votre-domaine.com;
    
    # SSL Configuration
    ssl_certificate /etc/ssl/certs/geopol.crt;
    ssl_certificate_key /etc/ssl/private/geopol.key;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_ciphers ECDHE-RSA-AES128-GCM-SHA256:ECDHE-RSA-AES256-GCM-SHA384;
    ssl_prefer_server_ciphers off;
    
    # Security Headers
    add_header X-Frame-Options DENY;
    add_header X-Content-Type-Options nosniff;
    add_header X-XSS-Protection "1; mode=block";
    add_header Strict-Transport-Security "max-age=31536000; includeSubDomains";
    add_header Content-Security-Policy "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline';";
    
    # Rate Limiting
    limit_req_zone $binary_remote_addr zone=api:10m rate=100r/m;
    limit_req_zone $binary_remote_addr zone=health:10m rate=10r/s;
    
    # Static Files
    location /static {
        alias /chemin/vers/geopol/static;
        expires 1y;
        add_header Cache-Control "public, immutable";
    }
    
    # API Routes
    location /satellite/api/ {
        limit_req zone=api burst=20 nodelay;
        
        proxy_pass http://127.0.0.1:5000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        
        # Timeouts
        proxy_connect_timeout 60s;
        proxy_send_timeout 60s;
        proxy_read_timeout 60s;
    }
    
    # Health Check (pas de rate limiting)
    location /satellite/api/health {
        proxy_pass http://127.0.0.1:5000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
    
    # Default
    location / {
        proxy_pass http://127.0.0.1:5000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

Activer la configuration :

```bash
sudo ln -s /etc/nginx/sites-available/geopol-satellite /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl reload nginx
```

### Configuration Supervisor

Créer `/etc/supervisor/conf.d/geopol-satellite.conf` :

```ini
[program:geopol-satellite]
command=/chemin/vers/venv/bin/gunicorn -w 4 -b 127.0.0.1:5000 app:app
directory=/chemin/vers/geopol
user=geopol
autostart=true
autorestart=true
stderr_logfile=/var/log/geopol/satellite.err.log
stdout_logfile=/var/log/geopol/satellite.out.log
environment=PATH="/chemin/vers/venv/bin",FLASK_ENV="production"

[group:geopol]
programs=geopol-satellite
```

Démarrer le service :

```bash
sudo supervisorctl reread
sudo supervisorctl update
sudo supervisorctl start geopol-satellite
```

## Déploiement

### 1. Préparation du Code

```bash
# 1. Cloner le dépôt
git clone https://github.com/votre-organisation/geopol.git
cd geopol

# 2. Créer l'environnement
python3.10 -m venv venv
source venv/bin/activate

# 3. Installer les dépendances
pip install -r requirements.txt

# 4. Télécharger le modèle YOLO
wget https://github.com/ultralytics/assets/releases/download/v0.0.0/yolov8s.pt -O yolov8s.pt

# 5. Configurer l'environnement
cp .env.production .env
# Éditer .env avec vos valeurs
```

### 2. Configuration de la Base de Données

```bash
# 1. Créer la base de données
sudo -u postgres createdb geopol_prod
sudo -u postgres createuser geopol_user

# 2. Configurer les permissions
sudo -u postgres psql -c "ALTER USER geopol_user WITH PASSWORD 'votre_mot_de_passe';"
sudo -u postgres psql -c "GRANT ALL PRIVILEGES ON DATABASE geopol_prod TO geopol_user;"

# 3. Exécuter les migrations
python -m Flask db upgrade
```

### 3. Configuration du Cache Redis

```bash
# 1. Configurer Redis pour la production
sudo nano /etc/redis/redis.conf

# Modifier les paramètres suivants :
# maxmemory 2gb
# maxmemory-policy allkeys-lru
# save 900 1
# save 300 10
# save 60 10000

# 2. Redémarrer Redis
sudo systemctl restart redis-server
```

### 4. Lancement en Production

```bash
# 1. Vérifier la configuration
python -c "from Flask.modules.satellite import create_app; app = create_app(); print('OK')"

# 2. Démarrer Supervisor
sudo supervisorctl start geopol-satellite

# 3. Vérifier le statut
sudo supervisorctl status geopol-satellite

# 4. Vérifier les logs
sudo tail -f /var/log/geopol/satellite.out.log
```

## Monitoring et Surveillance

Le module n'expose pas de métriques Prometheus : le sous-paquet `monitoring/` (compteurs, tableau Grafana), qui n'a
jamais été enregistré dans l'application, a été retiré au lot 5 de l'audit satellite
(`AUDIT_SATELLITE_2026-12.md`). La santé se lit par `/satellite/api/health` (script de la section Maintenance) et
par la santé mesurée des sources du panneau (`/satellite/api/sources/health`).

## Sécurité

### 1. SSL/TLS

```bash
# Obtenir un certificat Let's Encrypt
sudo apt-get install certbot
sudo certbot certonly --nginx -d votre-domaine.com

# Configurer la rotation automatique
sudo crontab -e
# Ajouter: 0 12 * * * /usr/bin/certbot renew --quiet
```

### 2. Firewall

```bash
# Configurer UFW
sudo ufw allow 22/tcp    # SSH
sudo ufw allow 80/tcp    # HTTP
sudo ufw allow 443/tcp   # HTTPS
sudo ufw enable
```

### 3. Authentification

Les routes qui changent l'état du serveur (`/advanced/enable`, `/advanced/disable`, `/cache/clear`) sont réservées
au superadmin (`@superadmin_required` dans `routes.py`) : un visiteur reçoit 401, un inscrit 403.

### 4. Journalisation de Sécurité

```bash
# Configurer fail2ban
sudo apt-get install fail2ban
sudo cp /etc/fail2ban/jail.conf /etc/fail2ban/jail.local

# Configurer pour protéger contre les attaques
sudo nano /etc/fail2ban/jail.local
```

## Performance

### 1. Optimisation Gunicorn

```ini
# Configuration Gunicorn (dans supervisor)
command=/chemin/vers/venv/bin/gunicorn \
    -w 4 \
    -b 127.0.0.1:5000 \
    --worker-class gevent \
    --worker-connections 1000 \
    --max-requests 1000 \
    --max-requests-jitter 50 \
    --timeout 60 \
    app:app
```

### 2. Cache Redis Optimisé

```conf
# /etc/redis/redis.conf
maxmemory 4gb
maxmemory-policy allkeys-lru
tcp-keepalive 300
timeout 0
tcp-backlog 511
```

### 3. Optimisation Base de Données

```sql
-- Indexes importants
CREATE INDEX CONCURRENTLY idx_satellite_requests_timestamp ON satellite_requests(timestamp);
CREATE INDEX CONCURRENTLY idx_satellite_requests_endpoint ON satellite_requests(endpoint);
CREATE INDEX CONCURRENTLY idx_yolo_detections_timestamp ON yolo_detections(timestamp);

-- Configuration PostgreSQL
shared_buffers = 256MB
effective_cache_size = 1GB
work_mem = 4MB
maintenance_work_mem = 64MB
checkpoint_completion_target = 0.9
wal_buffers = 16MB
default_statistics_target = 100
random_page_cost = 1.1
effective_io_concurrency = 200
```

### 4. CDN pour les Tuiles

```nginx
# Configuration CDN pour les tuiles satellites
location ~* \.(png|jpg|jpeg|gif|svg)$ {
    proxy_pass http://cdn-provider.com;
    proxy_cache_valid 200 1h;
    add_header Cache-Control "public, max-age=3600";
}
```

## Maintenance

### 1. Backup

```bash
#!/bin/bash
# backup.sh

DATE=$(date +%Y%m%d_%H%M%S)
BACKUP_DIR="/backup/geopol/$DATE"

mkdir -p $BACKUP_DIR

# Backup base de données
pg_dump geopol_prod > $BACKUP_DIR/geopol_prod.sql

# Backup Redis
redis-cli BGSAVE
sleep 5
cp /var/lib/redis/dump.rdb $BACKUP_DIR/redis_dump.rdb

# Backup configuration
tar -czf $BACKUP_DIR/config.tar.gz /etc/nginx /etc/supervisor /etc/redis

# Backup logs (derniers 7 jours)
find /var/log/geopol -name "*.log" -mtime -7 -exec cp {} $BACKUP_DIR/ \;

# Compression et nettoyage
tar -czf /backup/geopol/geopol_$DATE.tar.gz $BACKUP_DIR
rm -rf $BACKUP_DIR

# Nettoyage des anciens backups (conservation 30 jours)
find /backup/geopol -name "*.tar.gz" -mtime +30 -delete
```

### 2. Monitoring de Santé

```bash
#!/bin/bash
# health_check.sh

URL="https://votre-domaine.com/satellite/api/health"
TIMEOUT=10

response=$(curl -s --max-time $TIMEOUT $URL)
status=$?

if [ $status -eq 0 ]; then
    if echo $response | grep -q '"status":"healthy"'; then
        echo "OK: Service healthy"
        exit 0
    else
        echo "WARNING: Service not healthy"
        exit 1
    fi
else
    echo "CRITICAL: Service unreachable"
    exit 2
fi
```

### 3. Nettoyage du Cache

```python
# cache_cleanup.py
import redis
import time

def cleanup_expired_cache():
    r = redis.Redis(host='localhost', port=6379, db=1)
    
    # Nettoyer les clés expirées
    keys = r.keys('*')
    cleaned = 0
    
    for key in keys:
        ttl = r.ttl(key)
        if ttl == -1:  # Pas de TTL
            r.expire(key, 3600)  # 1 heure par défaut
            cleaned += 1
    
    print(f"Nettoyage terminé: {cleaned} clés mises à jour")

if __name__ == "__main__":
    cleanup_expired_cache()
```

### 4. Mise à Jour du Système

```bash
#!/bin/bash
# update_system.sh

# 1. Backup avant mise à jour
./backup.sh

# 2. Mise à jour du code
cd /chemin/vers/geopol
git pull origin main

# 3. Mise à jour des dépendances
source venv/bin/activate
pip install -r requirements.txt

# 4. Mise à jour de la base de données
python -m Flask db upgrade

# 5. Redémarrage du service
sudo supervisorctl restart geopol-satellite

# 6. Vérification
sleep 10
./health_check.sh
```

## Troubleshooting

### Problèmes Courants

#### 1. Erreur de Mémoire

```bash
# Vérifier l'utilisation mémoire
free -h
ps aux | grep python

# Solution: Augmenter la mémoire ou réduire le nombre de workers
# Modifier supervisor.conf: -w 2 au lieu de -w 4
```

#### 2. Erreur de Connexion Redis

```bash
# Vérifier Redis
sudo systemctl status redis-server
redis-cli ping

# Solution: Redémarrer Redis
sudo systemctl restart redis-server
```

#### 3. Erreur de Modèle YOLO

```bash
# Vérifier le modèle
ls -lh yolov8s.pt
python -c "from ultralytics import YOLO; YOLO('yolov8s.pt')"

# Solution: Télécharger à nouveau le modèle
wget https://github.com/ultralytics/assets/releases/download/v0.0.0/yolov8s.pt
```

#### 4. Erreur de Base de Données

```bash
# Vérifier la connexion
psql -h localhost -U geopol_user geopol_prod

# Solution: Vérifier les credentials et permissions
```

#### 5. Problèmes de Performance

```bash
# Analyser les requêtes lentes
sudo tail -f /var/log/geopol/satellite.out.log | grep -i "slow"

# Solution: Optimiser les requêtes, augmenter le cache
```

### Logs Importants

```bash
# Logs Application
tail -f /var/log/geopol/satellite.out.log

# Logs Erreurs
tail -f /var/log/geopol/satellite.err.log

# Logs Nginx
tail -f /var/log/nginx/geopol-satellite.access.log
tail -f /var/log/nginx/geopol-satellite.error.log

# Logs Supervisor
sudo supervisorctl tail -f geopol-satellite
```

## Checklist Production

### Avant le Déploiement

- [ ] Configuration système validée
- [ ] Variables d'environnement définies
- [ ] Certificats SSL installés
- [ ] Base de données configurée et migrée
- [ ] Redis configuré et fonctionnel
- [ ] Modèle YOLO téléchargé
- [ ] Tests unitaires passés
- [ ] Tests de charge effectués

### Pendant le Déploiement

- [ ] Backup effectué
- [ ] Code déployé
- [ ] Dépendances installées
- [ ] Service démarré
- [ ] Health check passé
- [ ] Santé du module vérifiée (`/satellite/api/health`)

### Après le Déploiement

- [ ] Tests de fonctionnalité
- [ ] Tests de performance
- [ ] Tests de sécurité
- [ ] Alertes configurées
- [ ] Documentation mise à jour

### Maintenance Régulière

- [ ] Backups quotidiens vérifiés
- [ ] Logs analysés
- [ ] Performance surveillée
- [ ] Sécurité mise à jour
- [ ] Dépendances mises à jour
- [ ] Documentation maintenue

## Support

Pour tout problème ou question :

- **Documentation**: [docs/](./)
- **Issues**: [GitHub Issues](https://github.com/votre-organisation/geopol/issues)
- **Support**: admin@votre-domaine.com
- **Urgence**: +33 1 23 45 67 89

---

**Dernière mise à jour**: 26/02/2026
**Version**: 2.0.0
**Auteur**: Équipe GEOPOL