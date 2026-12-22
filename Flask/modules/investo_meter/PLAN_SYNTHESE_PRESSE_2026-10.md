# Plan : « Synthèse de la presse » sur la fiche actif (Investo-Meter)

Statut : **plan, rien n'est codé.** À réaliser après le travail déjà planifié (Lot 3 OSoME, rattrapage d'août, relecture des
traductions es/ru/zh). Rédigé le 5 octobre 2026 d'après la lecture du code et les décisions de l'administrateur.

Chaque point porte son statut : **Décidé** (validé par l'administrateur), **Proposé** (à valider ou à calibrer), **Non vérifié**.

## 1. Objectif

Sous le cadre « Sentiment & signaux » de la fiche d'un actif, un texte court qui dit **ce que raconte la presse** de nos sources sur ce
ticker, rédigé par un LLM à partir des articles que la fiche affiche déjà. La barre de sentiment dit « combien » ; la synthèse dit « quoi ».

## 2. Ce qui existe (lu dans le code)

- `press.py` est le moteur de recherche de presse par actif : termes (nom, marque, symbole), 90 jours puis historique, score de pertinence,
  dédoublonnage par titre, 12 articles retenus. `get_asset_press` (service) en tire la liste et la barre de sentiment (30 jours + posts
  sociaux 7 jours), mises en cache dans Redis (`investo:press:<TICKER>`, 30 min).
- Le briefing quotidien (`get_daily_insight`) est le modèle à suivre : cache Redis, régénération par Beat sur la file `llm`, l'ancien
  texte n'est jamais écrasé en cas d'échec, le modèle réellement utilisé est enregistré.
- Le trade-bot apporte trois briques réutilisables (partie 5).

## 3. Décisions

| # | Décision | Statut |
|---|---|---|
| 1 | Nom : **« Synthèse de la presse »** (et non « consensus » : en finance, le consensus désigne les estimations des analystes) | Décidé |
| 2 | Matière : titres et résumés RSS des articles déjà retenus par la fiche (pas de lecture des articles complets : trop lourd en volume, surtout en cas de ruée sur un titre). L'encart le dit | Décidé |
| 3 | Mêmes 12 articles que la liste et la barre (« moteur unique »), numérotés dans la consigne ; la répartition de la barre est fournie en chiffres, jamais laissée au modèle | Décidé |
| 4 | Garde-fous : citations `[n]` ; rien que ces articles ; divergences signalées ; ni recommandation, ni prix cible, ni chiffre absent des articles ; texte rejeté si une citation désigne un article inexistant ; pas de génération sous 5 articles ou avec une source unique (message « pas assez d'articles ») | Décidé |
| 5 | Affichage de la vérité : sous le texte, modèle réellement utilisé, date de génération, « d'après N articles de M sources », liens vers les articles | Décidé |
| 6 | Génération **asynchrone** : jamais dans la requête. Sélection du ticker → lecture du cache ; absent ou périmé → tâche sur la file `llm`, dédupliquée par ticker, plafond de générations par heure ; l'encart affiche « rédaction en cours » et se rafraîchit | Décidé |
| 7 | Chaîne de fournisseurs LLM existante (Gemini en tête, repli automatique), sans imposer Gemini | Décidé |
| 8 | Régénération : au moins la moitié des 12 articles a changé, au moins 6 h après la précédente, TTL maximal 7 jours ; régénération aussi si la barre bouge de plus de 15 points | Décidé sur le principe ; **seuils à calibrer** sur la distribution réelle d'articles par ticker |
| 9 | **Tickers « Watch » : révision quotidienne** (la synthèse peut changer d'un jour à l'autre pour les valeurs volatiles) | Décidé ; « Watch » = tickers retenus par le trade-bot (partie 6) |

## 4. Esquisse d'implémentation (à confirmer au moment de coder)

- Service : `get_press_synthesis(ticker)` → états `ready` / `pending` / `insufficient` / `unavailable`. Clé Redis `investo:synthesis:<TICKER>`
  (texte, modèle, date, identifiants des articles, répartition de la barre au moment de la rédaction), TTL 7 jours, clé de verrou et
  d'intervalle minimal.
- Tâche Celery sur la file `llm` (`send_task` ignore `task_routes` : nommer la file), avec `expires`, dédupliquée par ticker.
- Route de lecture de l'état ; encart dans `static/js/investo_meter.js` sous « Sentiment & signaux » ; textes dans les 5 langues
  (`static/i18n/*.json`).
- Beat quotidien pour les tickers « Watch », sur la file `llm`, dans la limite du budget (partie 5).
- Tests avec un LLM factice : garde-fous (citation inexistante, moins de 5 articles, source unique), règles de régénération (articles
  changés, intervalle minimal, TTL, barre qui bouge), budget épuisé, déduplication, états de la route, échec LLM sans écrasement de l'ancien texte.

## 5. Ce que le trade-bot apporte, et ce qu'il y a à compléter

**À réutiliser**

- **Gouverneur de quota LLM** (`QuotaGovernor.try_consume_llm(call_type)`, budget quotidien `LLM_DAILY_BUDGET = 200`, atomique, ventilé par
  type). La synthèse y passerait avec son propre type (`press_synthesis`) et une part plafonnée. Les appels du service LLM d'Investo
  (`remote_llm_service` : briefing, rapports) ne passent **pas** par ce gouverneur : le budget affiché sous-estime donc la consommation
  réelle des fournisseurs.
- **Détecteur de mouvement** (`evaluate_trigger` : tension, écart à la moyenne propre de l'actif en écarts-types, nouveauté depuis la
  dernière décision, plafond de 4 décisions par actif et par jour ; scan toutes les 30 min). Il évite d'inventer une seconde notion de
  « volatilité » : un ticker dont le trade-bot déclenche une décision peut voir sa synthèse rafraîchie (sous le plafond horaire). **Proposé.**
- **Listes de tickers** : voir partie 6.

**À compléter (hors de la première PR)**

- **Deux moteurs de presse par ticker.** La fiche utilise `press.py` ; le trade-bot utilise `_batch_rss_sentiment` (listes de mots-clés
  `ASSET_RSS_KEYWORDS`, 3 jours, 1 000 lignes au plus, sans score de pertinence). Pour un même ticker, la barre affichée et le signal RSS
  sur lequel le bot décide peuvent donc diverger. Le bot n'en tire que deux nombres (nombre d'articles, sentiment moyen), pesés à 25 % de
  l'horizon tactique (certaines classes d'actifs, à partir de 3 articles) ; aucun titre n'est transmis à son LLM. **Proposé** : unifier à terme (le cache `investo:press:<TICKER>`
  deviendrait la source commune), mais c'est un changement de comportement du bot : d'abord en mode ombre, comparé avec son module de
  mesure, jamais en bascule directe.
- **Ne pas nourrir une décision de trading avec un texte généré** tant que son apport n'est pas mesuré (un LLM qui lit la sortie d'un
  autre LLM amplifie les erreurs). La synthèse reste d'abord un affichage.

## 6. Questions : réponses de l'administrateur (5 octobre 2026)

1. **« Watch » = les tickers que retient le trade-bot** (registre `economic:watched_tickers`, jusqu'à 500), eux-mêmes choisis d'après ce que
   l'intelligence OMEGA du bot lui indique comme influences. Cohérent avec le code : `ticker_discovery.py` convertit l'intelligence Redis
   (ACLED, sanctions, HHI, OMEGA, Facteur Z) en candidats, dont une stratégie qui parcourt le graphe OMEGA ; `watchlist_manager.py` gère
   la rotation et protège les tickers « seed » et classés à la main. **Décidé.** Les watchlists personnelles d'Investo ne sont pas
   concernées par la révision quotidienne (la génération à la sélection reste valable pour n'importe quel ticker).
2. **Quota Gemini : jugé suffisant si les requêtes sont assez espacées.** Souvenir de l'administrateur : gratuit jusqu'à environ
   1 800 requêtes par jour, partagées dans tout le système, et 2 à 3 requêtes par minute (souvenir incertain). Le code dit autre chose :
   limitation locale à 10 requêtes par minute (`remote_llm_service`) et un commentaire « 1 500 par jour ». **Non vérifié** : relever les limites
   réelles du modèle utilisé sur le tableau de bord de Google AI Studio avant de figer. D'ici là, retenir le plus prudent : au plus
   2 générations de synthèse par minute (la file `llm` n'a qu'un worker ; ajouter un délai entre deux appels), et comptabiliser aussi
   les appels dans le gouverneur du bot (part de 25 % au plus du budget de 200, soit 50 par jour). Ce budget du bot et le quota Gemini sont
   deux plafonds distincts : le second est partagé avec le briefing, les rapports et les traductions.
3. **Déclenchement par le détecteur du trade-bot : oui**, plafonné. **Décidé.**
4. **Unifier les deux moteurs de presse : oui**, après la synthèse, en mode ombre. **Décidé.**

## 7. Vérifications faites sur le serveur (5 octobre 2026) et suites

**Articles non scorés : constat établi.** Répartition des 30 derniers jours (`articles.analysis_model`) :

| analysis_model | articles | part |
|---|---|---|
| roberta_multilingual | 216 840 | 82,4 % |
| **deferred** | **46 045** | **17,5 %** |
| traditional_enhanced | 113 | 0,04 % |
| none | 49 | 0,02 % |

Un article `deferred` n'a **pas** été analysé (score 0,0, type neutre) : la ré-analyse (`reanalyze_articles_sentiment`) met à jour
`analysis_model` en même temps que le score, donc ces lignes sont réellement non scorées. Conséquences, d'après le code :
- la barre de la fiche range tout score ≥ 0 dans « neutre + » (`press._bucket`) et ne filtre pas ces articles : la part « neutre + » est
  gonflée, et les autres parts sont réduites d'autant ;
- le trade-bot compte ces articles à 0,0 dans sa moyenne de sentiment (`_batch_rss_sentiment`), ce qui la tire vers zéro ;
- plusieurs modules calculent des moyennes de sentiment (Investo-Meter, Maslow, détecteur d'anomalies, agrégateurs sociaux) et aucun
  n'exclut `deferred` ; **non vérifié** : lesquels portent sur la table `articles`.

**Cause : établie le 6 octobre par une pièce de l'administrateur** (`deploy_sentiment_pipeline_fix.ps1`, entre le 21 août et le 13 septembre) : « cause racine : `fetch_rss_auto` sur la file `data` (pas de RoBERTa) ; articles stockés neutral/0.0, jamais ré-analysés » ; le correctif a ajouté la tâche `reanalyze_articles_sentiment` (file `slow`, chaînée après chaque collecte RSS, fenêtre de 14 jours). Les pistes ci-dessous sont conservées pour mémoire ; la deuxième est la bonne.

Trois pistes, que deux requêtes départagent.
- *Hypothèse de l'administrateur : reliquat.* Après le retrait de la boucle de ré-analyse (introduite pour un retard de traitement), un
  rattrapage a été fait par script autonome, site arrêté pour réserver la RAM. Le stock `deferred` serait ce que ce rattrapage n'a pas
  couvert. Prédiction : la part de `deferred` par jour tombe près de 0 % après la date du rattrapage.
- *Production encore en cours.* Un article devient `deferred` si aucun analyseur n'est fourni au gestionnaire RSS, ou si l'analyseur lève
  une exception (journalisée puis avalée). D'après le code : le profil de worker `worker` n'initialise pas les analyseurs
  (`app_factory.WORKER_PROFILES`) ; la tâche de collecte est routée vers la file `data` (qui les initialise), mais l'entrée Beat
  `fetch-rss` ne nomme pas de file, alors que ses voisines le font, et un commentaire de `celery_app.py` place encore le RSS sur la file `celery`.
  Si une collecte s'exécute sur un worker sans analyseur, tout son lot est `deferred`. **Non vérifié** (cela dépend de la façon dont le
  processus Beat route la tâche).
- *Exceptions de l'analyseur* sur une partie des textes (part constante de `deferred` à toute heure).

Prédictions : par jour, un reliquat montre une chute après le rattrapage ; une production en cours garde une part non nulle jusqu'à
aujourd'hui. Par heure du jour, un mauvais routage donne des heures à près de 100 % (lots de la collecte) et d'autres à près de 0 % ;
des exceptions donnent une part plus uniforme.

À lancer depuis le serveur, chaque commande sur **une seule ligne** :

```bash
cd /var/www/geopol
psql "$(grep -E '^DATABASE_URL=' /var/www/geopol/.env | cut -d= -f2- | tr -d "'\"")" -c "SELECT created_at::date AS jour, count(*) FILTER (WHERE analysis_model='deferred') AS deferred, count(*) AS total, round(100.0*count(*) FILTER (WHERE analysis_model='deferred')/count(*),1) AS pct FROM articles WHERE created_at > NOW() - INTERVAL '14 days' GROUP BY 1 ORDER BY 1;"
psql "$(grep -E '^DATABASE_URL=' /var/www/geopol/.env | cut -d= -f2- | tr -d "'\"")" -c "SELECT extract(hour from created_at)::int AS heure_utc, count(*) FILTER (WHERE analysis_model='deferred') AS deferred, count(*) AS total, round(100.0*count(*) FILTER (WHERE analysis_model='deferred')/count(*),1) AS pct FROM articles WHERE created_at > NOW() - INTERVAL '7 days' GROUP BY 1 ORDER BY 1;"
psql "$(grep -E '^DATABASE_URL=' /var/www/geopol/.env | cut -d= -f2- | tr -d "'\"")" -c "SELECT feed_url, count(*) FILTER (WHERE analysis_model='deferred') AS deferred, count(*) AS total FROM articles WHERE created_at > NOW() - INTERVAL '7 days' GROUP BY 1 HAVING count(*) FILTER (WHERE analysis_model='deferred') > 0 ORDER BY 2 DESC LIMIT 15;"
```

(Les requêtes doivent être passées à `psql -c`, entre guillemets : collées telles quelles dans le shell, la première parenthèse provoque
une erreur de syntaxe.)

Ordre à suivre (révisé le 5 octobre au soir) : (1) corriger la barre, petite correction durable qui protège aussi d'un futur incident : exclure les articles
non scorés et afficher « N non analysés » ; (2) ré-analyser le stock de 48 233 articles (17 août - 13 septembre) : la tâche existante ne couvre que les 14 derniers
jours de `pub_date`, donc pas ce stock ; elle devrait recevoir une fenêtre en paramètre, être **simulée d'abord** (mesurer les secondes par article sur
un échantillon, comme pour le rattrapage OSoME), tourner sur la file `slow` (dont le profil charge les analyseurs), en lots de 200, hors des heures de charge.
Ce rattrapage est lourd en RAM et en processeur comme celui de la propagation OSoME d'août : les enchaîner dans une même fenêtre de maintenance, l'un après l'autre.
La production n'impose plus d'urgence ; la correction de la barre reste à faire avant la synthèse, qui s'appuie sur elle.

**Relevé des workers (5 octobre, vers 16 h UTC, après le redémarrage de 15 h 33).**
- Services `geopol-*` tous actifs (beat, bge-embed, data, llm, slow, worker « express », stream). Au `ping`, quatre nœuds répondent
  (llm, slow, data, stream) : **le worker « express » n'a pas répondu** dans le délai par défaut, et des « missed heartbeat » le visent à 16:07:11.
  À 16:07:26, tous les workers signalent en même temps des battements manqués et une « Substantial drift » : c'est la trace d'un blocage
  d'environ une minute (processus ou machine), pas d'une vraie dérive d'horloge. Cause non établie.
- `inspect active` : `fetch_rss_auto` s'exécute sur le worker `data` (celui qui initialise les analyseurs) ; files : `data` 13, les autres vides.
- Mémoire : 23 Gio, 13 utilisés, 9,7 disponibles ; swap 1,4 sur 9 Gio, échanges légers (`si` 28-51, `so` 0-153 Ko/s) ; aucun arrêt par le noyau
  (OOM) en 24 h. Mais disque et processeur très sollicités pendant le relevé : lectures de 276 à 369 Mo/s, `us` 36-53 %, `sy` 19-25 %,
  `wa` 12-15 %. Ce que lit le disque n'est pas identifié (requêtes PostgreSQL, chargement de modèles ou autre).
- Tâche tuée : `geopol.auth.check_alerts` a dépassé sa limite dure de 300 s à 15:06:24 (processus enfant tué par Celery, signal 9, et non
  par le noyau). Les SIGTERM de 15:33 sont les arrêts du redémarrage. Une tâche censée être rapide qui atteint 300 s indique une attente
  (base de données, disque, CPU) : à regarder.
- Les `maxrss` de `inspect stats` (≈ 71 Mo) concernent le processus principal de chaque nœud, pas les processus enfants : ils ne mesurent pas la
  mémoire réelle. `ps` donne les enfants (jusqu'à 3,6 Go pour un enfant du worker `data`).
- Plusieurs modules de tâches créent chacun leur propre application Flask complète dans un même processus enfant (`create_app` dans neuf
  modules de `Flask/tasks/`) : trois initialisations du gestionnaire RSS en 11 minutes dans le même enfant. C'est coûteux en mémoire, et à
  chaque création un enfant sans analyseurs en construit une aussi. Ampleur non mesurée ; hors du périmètre de ce plan.

**Articles non scorés : ce que ce relevé change.**
- Piste « exceptions de l'analyseur » **écartée** pour les dernières 24 h : 6 occurrences de « Erreur RoBERTa » (au plus quelques articles par jour,
  contre environ 1 500 `deferred` par jour en moyenne sur 30 jours).
- Une initialisation « analyseur: Aucun » (`sentiment: False`) a eu lieu dans un processus enfant à 15:45:10 et à 16:00:01 (créneau de la
  collecte), pendant que d'autres enfants s'initialisent avec `SentimentAnalyzer`. Ce n'est **pas** une preuve de production d'articles non scorés :
  tout processus du profil `worker` construit un gestionnaire sans analyseur, même s'il ne collecte rien. Il reste à établir si un
  `update_feeds` s'exécute dans un tel processus.
- **Départage (relevé du 5 octobre, 16 h UTC) : la production est saine, il reste un stock ancien, désormais daté.** Par heure sur 24 h et par
  jour du 21 septembre au 5 octobre (`created_at`) : **0 article `deferred` sur environ 118 000**. Datation du stock (tous les `deferred`,
  sans limite de date) : **48 233 articles**, aucun sans `created_at`, enregistrés entre le **17 août 23 h 50 et le 13 septembre 06 h 33**
  (`pub_date` jusqu'au 12 septembre ; le minimum, 2011, est une date de publication ancienne). Hypothèse de l'administrateur **confirmée** : reliquat de
  la période où la boucle de ré-analyse a été retirée, que le rattrapage par script n'a pas couvert ; aucun article non scoré n'est enregistré depuis le 13 septembre.
  Cette période recoupe celle du « trou » du pipeline OSoME (mi-août à début septembre).
- Conséquences : le signal RSS du trade-bot (fenêtre de 3 jours) n'est **pas** touché ; la barre de la fiche (30 jours sur `pub_date`) l'est encore,
  mais ces articles sortent de la fenêtre au plus tard vers le **12 octobre** (dernier `pub_date` : 12 septembre). Les analyses qui remontent plus loin
  (historique du 17 août au 13 septembre) restent faussées tant que le stock n'est pas ré-analysé.

**Budget LLM du trade-bot** (`tradebot:llm_budget`, une seule lecture, 5 octobre) : 14 appels sur 200 (`tradebot_remote` 9, `tradebot_v2` 5).
La marge est large, mais une lecture ne fait pas une moyenne : à relever à la fin de la journée sur deux ou trois jours. Les appels du
service LLM d'Investo n'y figurent pas (partie 5).

**Reste à faire avant de coder la synthèse**
- Distribution du nombre d'articles par ticker et par jour, pour calibrer les seuils de régénération.
- Relevé du budget en fin de journée, sur deux ou trois jours.

## 8. Pistes d'amélioration notées (hors de ce plan, à voir plus tard)

- **Blocage de 16:07 et 300 s de `check_alerts`** : l'administrateur soupçonne la montée en charge qui suit les redémarrages de l'après-midi
  (chaque processus enfant recréé charge ses modèles). Plausible et cohérent avec des lectures disque de 300 Mo/s ; à vérifier : relever `vmstat 1 5` une
  heure ou plus après un redémarrage, les lectures doivent retomber près de zéro. Au `ping`, le worker « express » (API rapides) répond avec un délai de 5 s.
- **Applications Flask en double dans un même processus** (neuf modules de `Flask/tasks/` appellent `create_app`) : mutualiser la création pour n'en
  avoir qu'une par processus serait probablement le gain de mémoire le plus net ; ajuster `worker_max_tasks_per_child` (200 dans le code, 100
  dans certaines unités) ou lui préférer `--max-memory-per-child` ; ou isoler certaines tâches sur un worker dédié. À mesurer avant de choisir.
- **Transactions ouvertes pendant le scoring** : deux relevés de `pg_stat_activity`, deux sessions « idle in transaction » différentes, de 6 à 7 minutes.
  (a) La requête de déduplication de `RSSManager.save_article` (`SELECT id FROM articles WHERE link = ...`) : la fonction lit, score l'article
  (RoBERTa) puis écrit, dans la même transaction. (b) Une requête qui correspond aux tâches de ré-analyse sociale (`social_tasks.py` :
  `analyze_sentiment_batch`, `reanalyze_neutral_loop`, lancées à la main, plus au Beat) : elles lisent jusqu'à 200 posts, les scorent puis écrivent
  avant de valider ; c'est le comportement prévu de ce schéma. Dans les deux cas, un scoring lent laisse la transaction ouverte, ce qui retient le nettoyage de
  PostgreSQL et bloque certains changements de schéma ; à ces durées, l'effet est faible. Piste : lire, fermer, scorer, puis écrire. Cause du cas (a) non établie
  (relevé unique) ; la tâche `fetch_rss_auto` a une limite de 1 800 s. À demander : une ré-analyse sociale a-t-elle été lancée cet après-midi (bouton ou script) ?
  Elle expliquerait une partie de la charge processeur mesurée.
- **Posts sociaux : enregistrés non scorés par conception, puis ré-analysés en chaîne.** Chaque collecte sociale (Beat, toutes les 4 h) enregistre
  **tous** les posts à 0,0 / neutre, puis lance `reanalyze_neutral_loop` sur la file `slow` (lots de 400, 30 s puis 60 s d'attente entre les lots,
  garde-fou de 5 000 posts par chaîne). Ce ne sont donc pas des commandes manuelles qui expliquent les chaînes du 5 octobre (journal du worker
  `slow`) : 1 657 posts traités de 08 h 4x à 09 h 23, 654 de 12 h 3x à 12 h 59 ; le `tail` n'affichait pas les lignes de la veille au soir. Débit relevé :
  400 posts en 8 à 10 minutes, soit 1,3 à 2,9 s par post (plus lent aux heures chargées). Conséquences :
  (a) la ré-analyse sociale occupe le worker `slow` et le processeur une part importante de la journée ; (b) pendant une chaîne, ces posts comptent comme
  « neutre + » dans la barre de la fiche (`search_social` ne filtre que les scores nuls, pas les 0,0) ; (c) une chaîne coupée par un redémarrage (celui de
  15 h 33, par exemple) se rattrape au cycle suivant, la boucle reprenant tous les posts neutres ; (d) un post dont l'analyse échoue retombe à 0,0 et est repris
  à chaque lot jusqu'au garde-fou. Piste : analyse par lots du modèle (appels groupés) plutôt que post par post, **à valider** : mêmes scores à tolérance près,
  gain de débit mesuré sur un échantillon avant toute bascule.
- **Ménage des workers (à planifier).** L'administrateur juge les niveaux de charge observés normaux : le worker `data` porte le SDR, la sécurité, le RAG,
  Investo, les flux et Politico, et l'ingestion du RAG avec Investo le fait déjà monter. Un nouveau tri des tâches entre workers est à prévoir, peut-être
  avec un petit worker supplémentaire ; il s'articule avec la mutualisation des applications Flask et le réglage des enfants ci-dessus.

## 9. Correction de la barre de presse (6 octobre 2026) : faite

Étape (1) de l'ordre révisé du § 7, indépendante du reste du plan :

- `press.py` : la requête lit `analysis_model` ; un article `deferred` (`UNSCORED_MODELS`) n'a plus de score ni d'étiquette de sentiment (`scored: false`), n'entre dans aucune part de la barre, et est compté à part (`unscored_count`, sur la même fenêtre que la barre). Les posts sociaux à 0,0 / neutre / confiance nulle sont traités de même : ils sont enregistrés ainsi en attendant leur ré-analyse (`reanalyze_neutral_loop`, qui écrit une confiance d'au moins 0,15 sur tout post analysé : un post neutre à 0,0 de confiance non nulle est donc bien analysé). Une ligne sans modèle d'analyse (anciennes lignes) reste considérée comme analysée.
- La fiche affiche « N non analysés » après les sources couvertes, « non analysé » sur l'article concerné, et, si tout ce qui a été trouvé est non analysé, « Articles et posts trouvés mais pas encore analysés : N » au lieu d'un faux « pas assez de données ». Textes en fr, en, es, ru, zh (es, ru, zh : traductions à relire).
- Tests (`tests/test_press.py`) : parts calculées sans les non analysés, comparaison avec l'ancien comportement (la part « neutre + » absorbait les non analysés), fenêtre commune, anciennes lignes, requêtes SQL, cas PostgreSQL (`INVESTO_TEST_PG_URL`).
- **Ne change pas** : le signal RSS du trade-bot (`_batch_rss_sentiment`, 3 jours) compte encore ces articles à 0,0 ; la ré-analyse du stock de 48 233 articles (§ 7) reste à faire, après simulation. Les réponses en cache (`investo:press:<ticker>`, 5 à 30 minutes) se renouvellent seules : aucune purge nécessaire.

**Mise à jour du 6 octobre : le stock `deferred` est peut-être déjà en partie scoré.** Un script autonome (`backfill_articles_sentiment.py --days 30 --batch 200`, services arrêtés : `deploy_backfill_sentiment.ps1`) a ré-analysé les articles des 30 derniers jours hors ligne. Ce script n'est pas dans le dépôt : on ignore s'il met à jour `analysis_model`. La barre ne s'y fie donc plus aveuglément : un article marqué `deferred` n'est « non analysé » que s'il ne porte **aucune trace d'analyse** (score nul ou absent, confiance nulle, pas de score RoBERTa) ; avec un score ou une confiance, il compte normalement. **Avant toute ré-analyse du stock de 48 233 articles**, compter ceux qui sont réellement non scorés (requête dans l'échange du 6 octobre) : le chantier est peut-être plus petit que prévu.

**Relevé du 6 octobre sur le stock `deferred` (48 233 articles)** : `sentiment_score` nul, `sentiment_confidence` nulle pour **toutes** les lignes ; `roberta_score` « non NULL » pour toutes, **ce qui ne prouve rien** : le gestionnaire RSS écrit 0,0 (et non NULL) dans `roberta_score` pour un article non analysé (`rss_manager.save_article`). La forme de ces lignes est donc celle d'un article jamais analysé ; seul le nombre de lignes dont `roberta_score` est **non nul** dirait si le script autonome en a traité une partie. La barre traite désormais un `roberta_score` non nul comme une trace d'analyse (et l'utilise comme score si `sentiment_score` vaut 0).

**Conclusion du 6 octobre sur le stock `deferred`** : second relevé : sur les 48 233 articles, `roberta_score` non nul pour **0** (tous à 0,0) : ils n'ont jamais été analysés. La barre les écarte déjà. Ils sortent de la fenêtre de 30 jours de la fiche vers le 13 octobre ; la ré-analyse du stock ne sert plus qu'à l'historique et n'exige pas de fenêtre d'arrêt : tâche de fond, par tranches, du plus récent au plus ancien (la tâche `reanalyze_articles_sentiment` est limitée aux 14 derniers jours : il faudrait lui donner une période). À décider après la synthèse, sans urgence.
