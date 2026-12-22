# Procédure de redémarrage — Geopol Analytics

Écrite le 12/12/2026, avant l'expiration du serveur du 15/12/2026. Elle sert à remonter le site sur une machine neuve,
à partir de la sauvegarde hors serveur et du dépôt GitHub.

Sources :
- relevés A12, A13 et A14 du 12/12 (addendum 145 de `Flask/modules/economic/AUDIT_DONNEES_2026-10-16.md`, §§ 9 et 11) ;
- guide de la sauvegarde (`Flask/modules/cartographie/AUDIT_CARTE_2026-10.md`, partie 27).

L'étape PostgreSQL est éprouvée par le test de restauration du dernier soir : commande V1 de `ETAT_AVANCEMENT.md`,
réussie le 15/12/2026 (addendum 145, § 15). Le reste n'a jamais été joué de bout en bout : chaque étape dit ce qu'on contrôle avant de
passer à la suivante.

## 0. Ce que l'auteur doit avoir en main, hors du serveur

- **La phrase secrète de restic.** Sans elle, la sauvegarde est illisible ; elle n'est pas dans la sauvegarde.
- **L'accès au Google Drive** qui porte le dépôt `geopol-backup`. Le jeton de rclone n'est pas sauvegardé : on refait
  `rclone config` (partie 27.3, étape 5 du guide).
- **L'accès au dépôt GitHub** : le code (`main`), et la branche de données `dev/donnees-revue-tradebot`, qui contient
  les exports du Trade-Bot.
- **Le nom de domaine** `geopolanalytics.fr`, pour le faire pointer vers la nouvelle machine.

## 1. La machine

État du serveur arrêté (A13), à reprendre au moins :

| Élément | Serveur du 12/12/2026 | Remarque |
|---|---|---|
| Système | Ubuntu 24.04.4 LTS | |
| Python (environnement de l'application) | 3.12.3 | la CI teste en 3.11 : écart à aligner |
| PostgreSQL | 16.16 | |
| Redis | 7.0.15 | |
| nginx | 1.24.0 | certificats Let's Encrypt |
| restic, rclone | 0.16.4, 1.60.1 | restic 0.14 au moins |
| Mémoire | 24 Go, 9 Go de swap | **saturée** (addendum 145, § 7) : 32 Go conseillés |
| Disque | 387 Go, 246 occupés | le fond de carte seul pèse 138 Go |
| Processeurs | 8 | |

## 2. Outils, puis configuration sauvegardée

1. Installer restic et rclone : `apt update && apt install -y restic rclone`. Refaire `rclone config`, sous le nom
   `gdrive` (partie 27.3, étape 5). Recréer le fichier de la phrase secrète depuis le gestionnaire de mots de passe
   (`/root/.config/geopol-backup/restic.pass`, mode 600).
2. Lister les instantanés :

   ```bash
   export RESTIC_REPOSITORY=rclone:gdrive:geopol-backup RESTIC_PASSWORD_FILE=/root/.config/geopol-backup/restic.pass
   restic snapshots --tag config ; restic snapshots --tag postgres ; restic snapshots --tag sqlite ; restic snapshots --tag redis
   ```

   Contrôle : un instantané de chaque étiquette, daté du dernier soir (V1).
3. Restaurer la configuration dans un dossier de travail :

   ```bash
   restic restore latest --tag config --target /root/restauration-config
   ```

   Ce dossier contient, sous leurs chemins d'origine :
   - le `.env` de l'application ;
   - les unités systemd (`*geopol*`, `*celery*`, `ds-agent`, `llama-assistant`, `llama`, les deux exporteurs) ;
   - la configuration nginx : `sites-available`, et `sites-enabled/geopol`, qui est un vrai fichier ;
   - `/etc/cron.daily/geopol-pgdump` ;
   - la configuration de PostgreSQL (`postgresql.conf`, `pg_hba.conf`) et de Redis (`redis.conf`) ;
   - `/etc/letsencrypt` ;
   - `prometheus.yml` et la base de Grafana ;
   - les listes de paquets (`backups/pip_freeze_20261212.txt`, `backups/apt_manuel_20261212.txt`) ;
   - les données uniques ajoutées le 12/12 (X1) : `instance/omega_archive`, `instance/reports`, `instance/lora_exports`,
     les sauvegardes des marquages Q1a et Q25, le dossier `data/`, les deux `countries*.geojson`.

   Les instantanés antérieurs au 12/12 ne contiennent que le `.env`, les unités `*geopol*` et `*celery*`, nginx
   `sites-available` et la tâche cron.
4. Paquets système : relire `apt_manuel_20261212.txt`, puis installer ce qui manque (PostgreSQL 16, Redis, nginx,
   certbot, outils de compilation de llama.cpp…).

## 3. Code et environnement Python

1. Le code : `git clone https://github.com/ohenrib-jpg/geopol-analytics.git /var/www/geopol`. Écrire le commit déployé
   dans `/var/www/geopol/.deployed_commit` (`git -C /var/www/geopol rev-parse HEAD > /var/www/geopol/.deployed_commit`),
   pour que les déploiements suivants par `deploy/deploy.ps1` n'envoient que les changements.
2. Remettre le `.env` restauré dans `/var/www/geopol/.env` (mode 600).
3. L'environnement Python, **avec les versions réelles du serveur**. Ce ne sont pas celles de `requirements.txt` : par
   exemple yfinance 1.2.0, contre 0.2.40 dans le fichier.

   ```bash
   cd /var/www/geopol && python3.12 -m venv .venv
   .venv/bin/pip install -r /root/restauration-config/var/www/geopol/backups/pip_freeze_20261212.txt
   ```

4. Remettre les données uniques restaurées à leur place : `instance/omega_archive`, `instance/reports`,
   `instance/lora_exports`, `data/`, `static/data/countries*.geojson`.

## 4. Bases de données

1. **PostgreSQL.**
   - Remettre `postgresql.conf` et `pg_hba.conf`, puis créer le rôle et la base que nomme `DATABASE_URL` dans le `.env`.
   - Restaurer le dump (partie 27.4 du guide) :

     ```bash
     install -d -m 700 /var/tmp/restauration
     restic dump --tag postgres latest /var/tmp/geopol-backup/geopol.sql > /var/tmp/restauration/geopol.sql
     sudo -u postgres psql -v ON_ERROR_STOP=1 -q -d <base> < /var/tmp/restauration/geopol.sql
     ```

   - Contrôle : les comptes de `series_archive` et de `tradebot_audit_log` relevés par V1 le dernier soir, soit
     2 986 021 et 5 749 lignes dans le dump du 14/12/2026 à 23:15 CET. Un instantané plus récent en a davantage.
2. **SQLite** : `restic restore latest --tag sqlite --target /root/restauration-sqlite`, puis copier les bases dans
   `instance/` et `Flask/instance/`. Contrôle : `PRAGMA quick_check` sur chaque base. L'avertissement connu
   d'`oracle_signals.db` est expliqué dans la partie 27.7 du guide.
3. **Redis** : restaurer l'instantané (`--tag redis`), Redis arrêté. Mettre le fichier RDB à la place de
   `/var/lib/redis/dump.rdb`, propriétaire `redis`, puis démarrer. L'état des portefeuilles du Trade-Bot et les courbes
   de valeur sont dans Redis : ne pas repartir d'un Redis vide si on veut reprendre les livres.

## 5. Ce qui se retélécharge ou se recalcule

| Élément | Taille | Comment |
|---|---|---|
| Fond de carte `static/data/basemap.pmtiles` | 137,6 Go | construction Protomaps de la planète (PMTiles v3, zooms 0 à 15) ; celle du serveur datait du 28/08/2026, une plus récente convient |
| Modèle du LLM local (`llama-assistant`) | environ 1,6 Go | `qwen2.5-1.5b-instruct-q8_0.gguf` (Hugging Face), dans le dossier des modèles de llama.cpp ; compiler llama.cpp |
| Autres modèles de llama.cpp | 13,9 Go | Qwen3-0.6B Q8_0, Qwen3.5-2B Q2_K, Qwen3.5-9B UD-Q2_K_XL, Qwen3.8-2B Q8_0 : seulement s'ils servent encore |
| Index RAG (`instance/rag_indexes`) | 1,2 Go | recalculés par la tâche `geopol.rag.reindex_full` (le dimanche à 4 h, ou à la main) à partir des bases restaurées |
| `SOURCES/` (publications FMI, NBER, BRICS, Banque de France) | 636 Mo | retéléchargées par les clients de l'Archiviste, sauf si elles ont été ajoutées à la sauvegarde |
| `Flask/security_governance/bulk_data` | 807 Mo | origine à établir avant le redémarrage, sauf si ce dossier a été ajouté à la sauvegarde |
| `instance/celerybeat-schedule` | 477 Mo | recréé par le beat ; sa taille était anormale (chantier des workers) |
| Historique de Prometheus | 607 Mo | perdu sans dommage |

## 6. Services, dans l'ordre

Les unités de l'application déclarent toutes `After=redis-server`, mais aucune `After=postgresql` (A13) : démarrer
PostgreSQL à la main d'abord, et ajouter cette dépendance aux unités (chantier des workers).

1. `postgresql@16-main`, `redis-server`.
2. `geopol.service` (Flask derrière gunicorn), puis contrôler une page.
3. Les workers Celery, avec leurs files :

   | Unité | File | Concurrence | Tâches par processus |
   |---|---|---|---|
   | `geopol-worker` | `celery` | 3 | 500 |
   | `geopol-data-worker` | `data` | 2 | 100 |
   | `geopol-llm-worker` | `llm` | 1 | 20 |
   | `geopol-slow-worker` | `slow` | 1 | 200 |
   | `geopol-stream-worker` | `stream` | 3 | sans limite |
   | `geopol-tradebot-worker` | `tradebot` | 2 | 100 |

   Le calcul horaire des risques des matériaux tourne sur la file `data`.
4. `geopol-beat` : les tâches périodiques partent. C'est là que les entrées du Trade-Bot recommencent à changer.
5. `ds-agent`, `geopol-bge-embed`, `llama-assistant`.
6. nginx. Faire pointer le domaine vers la machine ; `certbot renew` si les certificats ont expiré.
7. Les minuteries `geopol-backup.timer` (sauvegarde, après un `restic check`) et `geopol-workers-restart.timer`.
8. La surveillance, en dernier : `geopol-celery-exporter`, `postgres_exporter`, `redis_exporter`, Prometheus, Grafana.

## 7. Contrôles après redémarrage

Les commandes de `ETAT_AVANCEMENT.md`, § 6 :
- A12 : la sauvegarde repart (premier passage, puis `verify`) ;
- A9 : les clés des risques des matériaux se calculent et sont lues par OMEGA ;
- A1 : l'état du livre « secteurs » ;
- A6 : rendements et VIX jamais négociés ;
- A10 et A11 : les processus Celery, leur mémoire, les durées.

Le journal du serveur (`journalctl`) ne survit pas à la machine : les relevés d'avant l'arrêt sont dans l'audit.

## 8. Trade-Bot : pas de reprise silencieuse

La pause coupe les séries : la période fantôme ne reprend pas comme si de rien n'était.
- **Dater la reprise** dans l'audit, comme la pause du dernier soir, et l'inscrire au tableau des dates de bascule.
- **Moteur unique**, d'après le protocole validé (addendum 143, `unified_engine.md`) :
  - les moteurs v1 et v2 s'arrêtent à la réactivation ; leurs exports sont archivés (décision U7b) ;
  - le moteur unique remplace le livre « secteurs ».
- **Avant toute donnée de validation** :
  - la règle de stabilité des notes d'OMEGA (U3, étape 3) ;
  - l'essai des fichiers de positions de URA et de BATT (U1) ;
  - la confirmation des réglages d'U5.
- **La validation prospective de 26 semaines** ne commence qu'ensuite. Sa date de départ s'inscrit dans l'audit avant
  le premier résultat.
