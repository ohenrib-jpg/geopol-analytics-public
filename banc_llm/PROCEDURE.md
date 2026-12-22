# Banc d'essai des modèles locaux — procédure

Le banc rejoue sur le serveur deux sortes de situations :

- les arbitrages que le moteur v2 a réellement demandés à un LLM, peu nombreux
  pour l'instant ;
- les conflits que le moteur v2 aurait soumis à l'arbitrage. Le banc les retrouve
  en rejouant le moteur, avec ses propres fonctions, sur tous les scans archivés
  dans `tradebot_v2_observations` : une situation par actif et par jour.

Chaque modèle candidat reçoit le même prompt que le modèle local de production,
et ses réponses sont jugées par les fonctions de la production :

- `validate()` contrôle chaque réponse ;
- sans réponse valide, la décision retombe sur WATCH ;
- `classify_outcome()` juge le résultat à l'horizon de l'actif.

Le banc pose aussi dix questions de chat OMEGA. Vous jugerez les réponses à
l'aveugle.

Ce que le banc ne touche jamais :

- PostgreSQL, ouvert en lecture seule ;
- le llama-server de production et ses fichiers ;
- la configuration et le `.env`.

Il écrit uniquement dans `/var/lib/geopol-llm-bench` : environ 11 Go pour les
modèles, plus les résultats.

Modèles comparés par défaut :

| Clé | Modèle |
|---|---|
| `actuel` | modèle de production (fichier du llama-server détecté) |
| `ministral3b` | Ministral 3 3B Instruct (Mistral) |
| `phinance` | Phinance, Phi-3.5-mini affiné finance |
| `phi35` | Phi-3.5-mini d'origine (pour mesurer l'apport de l'affinage) |
| `qwen35_4b` | Qwen3.5 4B |

En option, ajoutez `--avec nexus,ministral8b` à la commande `preparer`.

---

## 0. Déployer le banc

Fusionnez la PR, puis lancez le déploiement habituel depuis Windows :

```powershell
.\deploy\deploy.ps1 -Server root@IP_DU_SERVEUR
```

Connectez-vous ensuite au serveur :

```bash
ssh root@IP_DU_SERVEUR
cd /var/www/geopol
python3 -m banc_llm etat
```

`etat` affiche plusieurs informations :

- la machine ;
- les services ;
- le llama-server de production et son modèle ;
- le python de l'application, suivi d'une ligne prête à copier, par exemple :

```
  -> copiez cette ligne dans le terminal :  PY=/var/www/geopol/.venv/bin/python
```

Copiez-collez cette ligne `PY=…` telle quelle (sans `$` devant), puis Entrée.
Toutes les commandes suivantes utilisent ensuite `$PY`. Si vous ouvrez une
nouvelle connexion SSH, recopiez la ligne.

## 1. Préparer, site EN MARCHE

```bash
$PY -m banc_llm preparer
```

Cette commande fait trois choses :

1. Elle extrait les arbitrages enregistrés et rejoue le moteur v2 sur les scans
   archivés, sans aucune écriture en base. Elle prépare aussi le contexte des dix
   questions du chat : le site doit tourner, car la recherche sémantique fournit
   ce contexte.
2. Elle télécharge la dernière compilation publiée de llama.cpp dans le dossier
   du banc.
3. Elle télécharge les modèles depuis Hugging Face. Chaque fichier est vérifié
   par son empreinte SHA-256, et un transfert coupé reprend là où il s'est
   arrêté.

Comptez de quelques minutes à une demi-heure selon le débit. La commande peut
être relancée sans risque : ce qui est déjà téléchargé est conservé.

## 2. Arrêter le système

```bash
$PY -m banc_llm arreter
```

Cette commande arrête gunicorn, Celery (worker et beat), les autres services de
l'application et le llama-server de production. PostgreSQL et Redis restent en
marche.

La liste de ce qui a été arrêté est notée dans
`/var/lib/geopol-llm-bench/services_arretes.json`, pour que `redemarrer` relance
exactement la même chose.

## 3. Essai : 3 cas et 1 question par modèle

```bash
$PY -m banc_llm essai
```

L'essai dure 10 à 20 minutes. À la fin, un tableau affiche le temps moyen
mesuré pour chaque modèle et **la durée estimée du banc complet**.

Un modèle qui ne se charge pas est signalé et écarté. Les autres continuent.

## 4. Banc complet, à l'abri d'une coupure SSH

```bash
nohup $PY -m banc_llm lancer > /var/lib/geopol-llm-bench/lancer.out 2>&1 &
tail -f /var/lib/geopol-llm-bench/logs/banc.log
```

`Ctrl+C` arrête seulement l'affichage du suivi : le banc continue de tourner.
Avant de vous déconnecter, tapez `disown` puis `exit` : le banc est alors détaché
de la session SSH.

À tout moment, depuis une autre connexion :

```bash
$PY -m banc_llm etat        # avancement par modèle
$PY -m banc_llm rapport     # rapport partiel
```

- **Plafonner la durée** : `lancer --max-heures 8` arrête proprement le banc au
  bout de 8 heures.
- **Reprendre** : relancez simplement `lancer`. Rien n'est rejoué.
- **Équilibre entre modèles** : les cas passent par tranches de 20, et tous les
  modèles jouent chaque tranche. Un banc interrompu reste donc comparable d'un
  modèle à l'autre.

## 5. Relancer le système

```bash
$PY -m banc_llm redemarrer
```

Vous pouvez aussi relancer le site entre deux sessions de banc. Pour reprendre
plus tard : `arreter`, puis `lancer`.

## 6. Récupérer le rapport

Depuis Windows (PowerShell) :

```powershell
scp root@IP_DU_SERVEUR:/var/lib/geopol-llm-bench/rapport.* .
```

Ouvrez `rapport.html`. Il contient :

- la synthèse par modèle ;
- les motifs de rejet ;
- le détail par cas ;
- le chat à noter, de 0 à 5.

Une fois les notes saisies, le bouton **« Copier mes notes »** les met dans le
presse-papiers. Envoyez-moi `rapport.json` avec vos notes.

## 7. Plus tard : les résultats de marché

Un pari ne se juge qu'à l'horizon de l'actif : 3 jours (rapide), 7 jours (moyen)
ou 14 jours (lent). Les cas récents n'ont donc pas encore de résultat.

Le banc garde toutes les réponses des modèles. Une à deux semaines plus tard, il
suffit de lancer, **site en marche** :

```bash
$PY -m banc_llm actualiser
```

La commande relit la base, en lecture seule. Elle complète les mouvements arrivés
à l'horizon :

- d'abord ceux mesurés par le système pour les décisions ;
- sinon le prix observé à l'horizon.

Elle refait ensuite le rapport. Aucun modèle n'est rejoué, et il n'y a rien à
arrêter.

---

## En cas de problème

**Ne déployez pas pendant le banc**
`deploy.ps1` redémarre gunicorn et Celery : il relancerait le site en pleine
mesure. Attendez `redemarrer`.


**« Le système tourne encore »**
Lancez d'abord `arreter`. L'option `--meme-si-actif` existe, mais les temps
mesurés seront faussés.

**llama.cpp ne démarre pas** (bibliothèque glibc trop ancienne : le binaire
publié demande Ubuntu 22.04 ou plus récent)
Plan B : compiler llama.cpp, environ 10 minutes sur 8 vCPU.

```bash
apt-get install -y build-essential cmake git
git clone --depth 1 https://github.com/ggml-org/llama.cpp /var/lib/geopol-llm-bench/llama.cpp/source
cd /var/lib/geopol-llm-bench/llama.cpp/source
cmake -B build -DLLAMA_CURL=OFF -DLLAMA_OPENSSL=OFF
cmake --build build -j 8 --target llama-server
cd /var/www/geopol
$PY -m banc_llm preparer --sans-cas \
    --llama-server /var/lib/geopol-llm-bench/llama.cpp/source/build/bin/llama-server
```

**Le modèle de production n'est pas détecté** (llama-server arrêté)
Ajoutez `--modele-actuel /chemin/du/modele.gguf` à `preparer`.

**`redemarrer` signale un échec**
Il affiche les dernières lignes du journal du service concerné. Vous pouvez
aussi relancer à la main : `systemctl start <service>`.

**Libérer la place après le banc**
`rm -rf /var/lib/geopol-llm-bench/modeles` supprime les modèles. Gardez celui
qui sera retenu.
