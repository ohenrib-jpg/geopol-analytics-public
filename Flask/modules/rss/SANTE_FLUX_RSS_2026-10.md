# Santé des flux RSS (octobre 2026)

Module : `Flask/rss_health.py` · branchement : `Flask/rss_manager.py` (`update_feeds`) · tâches : `Flask/tasks/scheduled_tasks.py`
(`rss_feed_housekeeping`, `rss_feed_probe`) · API : `Flask/routes_feeds.py` (`/api/feeds/health`, `/api/feeds/health/purge`) ·
page : Réglages (`templates/settings.html`) · tests : `Flask/modules/rss/tests/`.

## 1. Constat (code, avant la modification)

- La collecte (`fetch_rss_auto` → `RSSManager.update_feeds`) parcourait les flux **un par un**, avec un délai de 15 s par requête
  (appliqué à la connexion et à chaque lecture). Une source morte coûtait donc jusqu'à 15 s **à chaque passage, toutes les 2 heures,
  indéfiniment** : le 4 octobre, une collecte tournait depuis plus de 17 minutes sur une des deux places du worker `data`.
- Toute erreur était avalée : réseau coupé, page 404, HTML renvoyé à la place d'un flux, XML invalide et flux vide donnaient tous
  « zéro article ». Le code HTTP n'était pas lu. Rien n'était retenu d'un passage à l'autre : aucun compteur d'échecs, aucune date de
  dernier succès, aucune cause.
- La seule façon d'écarter une source était de la décocher à la main. La page Réglages ne montrait que 15 flux et lisait un champ
  `active` que l'API ne renvoie pas (elle renvoie `enabled`) : tous les flux apparaissaient « sains ».
- Le verrou anti-doublon de `fetch_rss_auto` expirait au bout de 600 s, avant la fin possible d'une collecte longue.

## 2. Ce que fait le module

Chaque passage consigne ce qui s'est réellement passé : `ok`, `timeout`, `dns`, `ssl`, `connection`, `http_<code>`, `not_a_feed`
(réponse qui n'est pas un flux), `too_large`. Un flux valide mais vide est un succès. L'état est enregistré en base (table
`rss_feed_health`, créée toute seule, une ligne par URL de flux) et pilote la suite :

| État | Quand | Effet |
|---|---|---|
| `ok` | dernier passage réussi | collecté à chaque passage |
| `degraded` | 1er ou 2e échec de suite | réessayé à chaque passage |
| `quarantined` | 3 échecs de suite | **sauté** jusqu'au prochain essai : 6 h, puis 24 h, 72 h, 7 jours (plafond) |
| `auto_disabled` | échecs continus depuis **14 jours** | `rss_feeds.enabled` passe à faux, motif enregistré ; resondé une fois par semaine |

- **Accès refusé** (HTTP 401, 403, 429, ou page de contrôle anti-robot à la place du flux) : le site est vivant mais fermé à ce
  serveur. Ce n'est pas une source morte : le flux est mis en quarantaine (un essai par semaine au plus) mais **jamais passé en
  inactif ni proposé à la suppression** (`AUTO_DISABLE_BLOCKED = False`). La page Réglages le range à part (« accès refusé »).
- Page HTML reçue à la place d'un flux (`not_a_feed`) : si la page annonce son flux (`<link rel="alternate" type="application/rss+xml">`),
  l'adresse découverte est consignée dans la dernière erreur et dans le résultat de la sonde. Rien n'est remplacé automatiquement.
- Un succès remet tout à zéro (un flux intermittent n'est jamais désactivé : le compteur de 14 jours repart).
- Un flux écarté automatiquement n'est **jamais réactivé tout seul** : s'il répond de nouveau, il est signalé « de nouveau joignable »
  et l'administrateur décide (bouton ▶ dans Réglages).
- Un flux réactivé à la main repart d'un état neuf. Un flux décoché à la main reste hors du suivi.
- **Muet** : le flux répond mais n'a livré aucun article neuf depuis 90 jours (date lue dans `articles`, une fois par jour). Signalé,
  jamais désactivé automatiquement.
- **Candidats à la suppression** (liste, jamais suppression automatique) : écarté automatiquement depuis plus de 90 jours et toujours
  en échec (un flux « revenu » en est exclu), ou muet depuis plus de 180 jours. Suppression dans Réglages : simulation d'abord, puis
  confirmation, uniquement des candidats listés. Les **articles déjà collectés sont conservés** (`articles.feed_url` n'est pas une clé
  étrangère). Un flux « par défaut » supprimé revient au bouton RESET.
- Collecte : les flux dus sont téléchargés **en parallèle** (8 à la fois) puis traités un par un ; un serveur qui envoie ses octets
  goutte à goutte ne retient plus personne (délai total de 25 s par flux, réponse limitée à 5 Mo).

Seuils : constantes en tête de `rss_health.py` (affichées telles quelles par la page).

## 3. Déploiement

1. `git pull`, redémarrer gunicorn **et** le worker `data` et le beat (nouvelle tâche planifiée à 04 h 35, heure de Paris).
   Aucune migration à lancer : la table se crée au premier passage.
2. **Balayage de départ, en lecture seule** (file `slow`, jusqu'à 25 minutes ; n'enregistre rien) :

```bash
cd /var/www/geopol
/var/www/geopol/.venv/bin/python3 - <<'PYEOF'
from dotenv import load_dotenv
load_dotenv('/var/www/geopol/.env')
from Flask.celery_app import celery_app
r = celery_app.send_task('Flask.tasks.scheduled_tasks.rss_feed_probe', kwargs={'apply': False}, queue='slow')
print('envoyée :', r.id)
res = r.get(timeout=1500)
print(res['feeds'], 'flux,', res['failing_count'], 'en échec -', res['seconds'], 's')
print('par famille :', res['by_kind'])
print('par résultat :', res['by_outcome'])
from itertools import groupby
for kind, group in groupby(res['failing'], key=lambda f: f['kind']):
    group = list(group)
    print('\n==', kind, '(%d)' % len(group))
    print(', '.join('%s[%s]' % ((f['name'] or '')[:26], f['id']) for f in group))
print('\nflux annoncés par les pages HTML :')
for f in res['failing']:
    if f.get('suggested_url'):
        print(f['id'], (f['name'] or '')[:30], f['suggested_url'])
PYEOF
```

3. Après lecture du résultat : `'apply': True` fait compter la sonde comme **un passage** (l'état se remplit sans attendre) ; les passages
   suivants (toutes les 2 heures) poursuivent le compte : quarantaine au 3e échec, inactif au 14e jour.
4. Suivi : page Réglages (bilan, filtre « En panne », « Inactifs automatiques », « Muets », « Candidats »), ou en SQL :

```bash
psql "$(grep -E '^DATABASE_URL=' /var/www/geopol/.env | cut -d= -f2- | tr -d "'\"")" -c "SELECT status, count(*) FROM rss_feed_health GROUP BY 1 ORDER BY 2 DESC;"
```

## 4. Limites et points non vérifiés

- **Refus des sites (403, 429)** : voir la partie 5. La cause établie est l'adresse enregistrée (une page web et non un flux) ; la collecte
  en parallèle n'envoie de toute façon qu'une requête à la fois par site (au moins 1 s d'écart). Le nombre de flux « accès refusé » doit
  baisser à mesure que les adresses sont corrigées avec l'outil de recherche.
- La sonde n'accélère pas la désactivation automatique : une source morte depuis des mois n'est passée en inactif qu'au 14ᵉ jour d'échecs
  *enregistrés*. Pour écarter tout de suite les cas évidents, le bouton ⏸ de Réglages (désactivation à la main) reste disponible.
- Un serveur qui refuse le « User-Agent » du site (403) ou limite le débit (429) compte comme un échec : sur 14 jours continus, il est
  écarté ; avant cela, la liste « En panne » permet de le repérer.
- Les résultats de classification ont été vérifiés sur des flux réels (flux valides, 404, page HTML, domaine inexistant) depuis
  l'environnement de développement ; la distinction `dns` / `connection` dépend du texte de l'erreur réseau et n'a pas été éprouvée sur
  le serveur de production.
- L'outil de recherche d'adresse (réservé à l'administrateur) refuse les adresses locales ou privées écrites en clair ; il ne résout pas
  les noms de domaine à l'avance et ne contrôle pas les redirections : c'est un garde-fou de saisie, pas une isolation réseau.
- Les sources des réseaux sociaux (instances Nitter et Redlib, listes noires en mémoire perdues au redémarrage) ne sont pas couvertes ici.

## 5. Constat du balayage de départ (5 octobre 2026, production)

952 flux, 882 actifs, balayage en lecture seule : **115 en échec**, en 87 secondes (la collecte en parallèle fonctionne : l'ancienne
boucle séquentielle aurait eu besoin de bien plus). Répartition : 57 `not_a_feed` (page HTML reçue), 41 `http_403`, 6 `http_429`,
4 `ssl`, 2 `http_404`, 2 `http_500`, 2 `timeout`, 1 `http_401`.

- **Seuls une dizaine de flux sont réellement injoignables** (404, 500, SSL, délai dépassé). Les autres répondent par un refus ou par
  une page HTML, le plus souvent parce que l'adresse enregistrée est une page web et non un flux (ci-dessous) : y figurent des sources de premier plan (The Economist, RAND, Chatham House, S&P Global,
  NBC, Reuters, Reddit…).
- **Cause des refus : en grande partie, l'adresse enregistrée n'est pas celle d'un flux.** Le flux n° 56 (The Economist) a servi de mesure :
  l'adresse en base est `https://www.economist.com/topics/geopolitics/`, **une page web**, et `curl` y reçoit lui aussi un 403 (en HTTP/2
  comme en HTTP/1.1). Le test qui répondait 200 portait sur un vrai flux du même site, pas sur cette adresse. Les hypothèses
  successives (adresse du serveur bloquée, empreinte du client Python, rythme de la collecte en parallèle) sont donc **écartées pour ce
  flux** ; elles n'ont pas été vérifiées une à une pour les autres. Le remède est de **corriger les adresses**, pas de changer de client HTTP.
  Second balayage (111 flux en échec) : 55 « accès refusé » (dont 8 pages de contrôle anti-robot, « Just a moment… »), 49 « page HTML
  au lieu d'un flux » (dont 13 où la page annonce elle-même son flux), 4 erreurs réseau, 2 erreurs serveur, 1 adresse disparue (404/410).
  Un site qui répond 403 à une page web n'est pas forcément fermé aux flux : il faut essayer l'adresse du flux.
- **Outil de correction d'adresse (Réglages, administrateur)** : sous chaque flux qui ne livre rien, l'adresse enregistrée est affichée et le
  bouton « 🔎 chercher un flux » essaie (30 s au plus) le flux annoncé par la page, puis des adresses courantes (`/feed/`, `/rss.xml`,
  `/atom.xml`…), et ne propose que celles qui répondent avec **au moins un article** (avec un titre d'exemple, pour juger de la source).
  Rien n'est modifié tant que l'administrateur ne clique pas sur « Remplacer l'adresse » (confirmation). Le remplacement revérifie l'adresse,
  réactive le flux et remet son suivi de santé à zéro ; les articles déjà collectés sont conservés. Si le flux proposé est hébergé sur un
  **autre site** que l'adresse actuelle, la proposition est signalée : à vérifier avant de remplacer (par exemple, un journal disparu dont le
  nom de domaine est repris par un site sans rapport). Les adresses privées ou locales ne sont jamais téléchargées.
  Contourner un contrôle anti-robot (page « Just a moment… ») n'est pas prévu : pour ces sites, soit un autre flux répond, soit la source
  reste « accès refusé ».
- **Conséquence pour le nettoyage** : sans la distinction « accès refusé », la première vague de désactivation (14ᵉ jour d'échecs enregistrés,
  soit autour du 19 octobre) aurait retiré une centaine de flux vivants. Avec elle, seuls les flux réellement injoignables ou qui renvoient
  une page HTML sans flux annoncé passent en inactif.
