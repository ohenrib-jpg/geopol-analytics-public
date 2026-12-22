# Qui fixe le sens d'un pari ? Note préparatoire à la fusion des moteurs (05/12/2026)

Note demandée par l'auteur le 05/12/2026, après l'audit externe du Trade-Bot (addendum 141). Elle répond à la question
laissée ouverte par l'addendum 138 : qui fixe le sens d'un pari, et que deviennent les tables du v2. Elle ne décide
rien. Elle décrit ce que fait le code aujourd'hui et ce que chaque lecture a mesuré, puis met des options devant
l'auteur. Le protocole du moteur unique s'écrira ensuite, sur ses décisions, avant toute donnée.

## 1. Aujourd'hui : trois livres, trois façons de fixer le sens

| | v1 (livre publié, `main`) | v2 (fantôme) | Livre « secteurs » (fantôme, en validation) |
|---|---|---|---|
| **Qui fixe le sens** | La direction **complète** d'OMEGA | La **conviction** : 0,75 × tables + 0,25 × OMEGA « intelligence » | La direction **« intelligence »** d'OMEGA, moyennée par secteur |
| **Sans direction d'OMEGA** | Pas de pari (garde-fou) | Les tables seules décident (évaluation « dégradée ») | Secteur noté 0 : aucune position |
| **Qui décide d'agir** | L'algorithme si les signaux sont clairs ; sinon un modèle de langue, qui confirme ou décline le sens d'OMEGA sans pouvoir l'inverser | L'algorithme ; un modèle de langue seulement en cas de conflit au-dessus du seuil d'action | La règle du protocole : rotation hebdomadaire et déclencheur |
| **Pari** | Absolu : cet actif montera, ou baissera | Absolu | Relatif : ce secteur fera mieux, ou moins bien, que le marché mondial (ACWI) |
| **Taille** | Règle unique : 0,5 % du capital risqué jusqu'au stop, modulé par la confiance | Même règle, modulée par la conviction et l'ignorance | Mise égale à la note ; parts selon la volatilité dans le panier |
| **Sorties** | Stop de perte par couche (3, 5, 8 %), horizon | Stop initial et suiveur, retournement du signal, horizon | Rotation, déclencheur, disjoncteur |

### Les deux directions d'OMEGA

OMEGA publie deux directions par actif (`Flask/lib/omega_directions.py`).
- **« Intelligence »** : les chaînes causales, les événements, les filières (graphe, chemins par pays et par secteur).
- **« Complète »** : l'intelligence plus une **lecture du marché**.
  - L'orientation refuge : transitions du régime, fuite vers l'or ou les obligations, liquidation.
  - La cascade des métaux précieux.
  - Le choc de taux.

  Cette lecture se calcule sur les cours récents : elle décrit ce que le marché vient de faire.

Le v1 suit la direction complète. Le v2 et le livre « secteurs » ne retiennent que l'intelligence (décision A1 du
21/10/2026 : la lecture du marché est déjà dans les tables du v2).

### Le v2 en détail (`engine_v2.py`, version 2.5)

- **Tables** : trois couches, pondérées 30, 40 et 30 %.
  - **Tactique** : analyse technique 50 %, momentum à l'horizon propre de l'actif 25 %, ton de la presse 25 %.
  - **Stratégique** : régime de risque 35 %, théorie des jeux 35 %, exposition géopolitique 20 %, fragilité des
    actions 10 %.
  - **Structurelle** (taux réels, coût réel, logistique, concentration) : hors de la conviction depuis la v2.5
    (03/11/2026), publiée à titre d'observation. Les deux autres couches se partagent donc tout le poids.
- **Les signes des tables sont écrits à la main.** Exemples :
  - stress de marché : actions −1, or +1, VIX +1 ;
  - escalade à Taïwan : TSM et SOXX −1, or +0,5 ;
  - conflit dans un pays d'exposition : matières premières +1, actions −0,8 à −1.

  Au total, ils traduisent une règle commune : « la tension fait baisser les actions et monter les refuges ».
- **Seuil d'action : 0,30.** OMEGA pèse au plus 0,25 : **à lui seul, il ne peut jamais déclencher un pari du v2.** Les
  tables doivent aller dans le même sens.
- **Les paris naissent au seuil.** Dans l'export du 04/12, depuis le 01/11, les 66 décisions d'achat ou de vente du v2
  ont une conviction médiane de 0,301 (en valeur absolue), et 74 % sont sous 0,32. Les 28 positions effectivement
  ouvertes ont la même médiane. L'export ne sépare pas la part d'OMEGA de celle des tables : on ne sait pas laquelle des
  deux porte ces paris.

## 2. Ce que chaque lecture a mesuré

Mesures du 01 et du 02/12/2026 (addenda 134 et 135), du 22/10 au 01/12, sur l'archive des observations. Le « brut »
compare le sens annoncé au mouvement de l'actif. Le « relatif » le compare au mouvement moyen des autres actifs du même
domaine, aux mêmes dates : il neutralise la tendance du marché. Dans cette mesure, le hasard se situe vers 52 %.

| Lecture | Brut à h* | Part de baisses annoncées | Relatif à h* | Classement entre secteurs (IC) |
|---|---|---|---|---|
| OMEGA, direction complète (v1) | 63,0 % (230) | 82 % | 53,1 % | +0,068 (p 0,041) |
| OMEGA, direction « intelligence » | 57,2 % (229) | 75 % | 53,1 % | **+0,118 (p 0,0044)**, dont +0,145 entre secteurs |
| Tables du v2 | 55,3 % | 53 % | 51,4 % | — |
| Régime de risque (tables) | 41,8 % (383) | 43 % | 48,9 % | — |
| Paris v1 enregistrés | 58,1 % | 89 % | 47,5 % | — |
| Paris v2 enregistrés | 60,7 % | 98 % | 43,6 % | — |
| Témoin « toujours acheter » | 40,0 % | 0 % | 52,4 % | — |

**Correction du 05/12 (addendum 142).** Le rendement américain à 10 ans (`^TNX`), classé à tort comme un indice
boursier, comptait parmi les 67 actifs du domaine des actions. Relu sans lui : IC +0,112 (p 0,0066), +0,132 entre
secteurs, direction complète inchangée (+0,068). Les conclusions ci-dessous tiennent.

Ce qu'on en tire :
1. **Les réussites brutes viennent de la tendance.** Plus une lecture annonce de baisses, mieux elle réussit en brut,
   dans une période où les cours ont surtout baissé. En relatif, **aucune lecture ne bat le hasard** quand on prend les
   actifs un par un.
2. **La seule information mesurée est le classement d'OMEGA « intelligence » entre secteurs.**
   - Il est meilleur que celui de la direction complète (+0,118, ou +0,112 sans `^TNX`, contre +0,068) : la lecture du marché ajoutée par la
     direction complète n'apporte rien au classement, elle l'affaiblit.
   - À l'intérieur d'un même secteur, l'IC est de +0,018 : OMEGA ne départage pas les entreprises d'un même secteur.
   - L'information repose surtout sur deux paris persistants, la défense contre les semi-conducteurs (sans la défense,
     IC +0,042). C'est une preuve faible : un mois, environ deux bons paris sectoriels.
3. **Les tables du v2 n'ont pas d'information mesurée**, ni en brut (52 % sans OMEGA, sur les paris rejoués), ni en
   relatif. Le régime de risque, qui porte la règle « la tension fait baisser », est sous le hasard en brut.
4. **Les sources « pays » d'OMEGA**, les meilleures en brut (68 % sur 90), ne le sont plus dans le classement relatif
   (IC −0,04 sur 12 coupes).
5. **Les effets lointains** (deux ou trois sauts dans le graphe) ne font pas mieux que les effets directs.
6. **Seules les actions ont été mesurées** (67 actions, 32 coupes). Pour les matières premières, le change, les indices
   et les cryptomonnaies, rien n'est mesuré : trop peu d'actifs par coupe.

## 3. Ce qui fragilise le sens aujourd'hui

1. **Les appréciations d'OMEGA sont instables.**
   - Dans le rejeu de l'addendum 136, les notes de secteur sautent de 0,25 ou plus 275 fois en six semaines. Un saut
     dure 8 heures en médiane, et 12 % reviennent dès la publication suivante.
   - Le 02 et le 04/12, la note de la défense est passée de 0,95 à 0,11, puis à 0,88, puis à 0, en 36 heures (addendum
     139, § 7).
   - La cause : des appréciations qui passent de « un sens » à « sans sens », souvent pour plusieurs valeurs à la fois.

   Un moteur qui suit chaque publication suit ces sauts. Sur deux séances, le déclencheur du livre « secteurs » a coûté
   327 de plus que le même livre sans lui (addendum 140).
2. **La lecture du marché est mêlée au sens du v1.** La direction complète additionne l'intelligence et une description
   du marché récent : c'est le « pari d'ensemble » que l'auteur a décidé de mesurer à part (addendum 138).
3. **Le modèle de langue décide d'agir dans la majorité des cas du v1.**
   - En novembre, 78 % des décisions du v1 passent par lui.
   - Le modèle change au gré des quotas (Gemini 3.5 et 3.1 Flash Lite, Ernie, un Qwen local de 1,5 milliard de
     paramètres).
   - Il ne fixe pas le sens, mais il décide si un sens donné devient un pari, et cette part n'est ni reproductible ni
     mesurée séparément.
4. **Le v2 mélange une information mesurée (OMEGA, 25 %) et une information qui ne l'est pas (les tables, 75 %).** Et
   la règle du seuil donne aux tables le dernier mot : sans elles, pas de pari.
5. **Le livre publié (v1) et le livre « secteurs » ne parient pas la même chose.** L'un parie sur des actifs dans
   l'absolu, l'autre sur des secteurs contre le marché mondial. Seul le second correspond à ce qui a été mesuré.

## 4. Les questions à trancher, et les options

Chaque option ci-dessous est réalisable. La recommandation est donnée à part, avec sa raison.

### Q1. Quelle lecture fixe le sens ?

- (a) OMEGA « intelligence » seul.
- (b) OMEGA, direction complète.
- (c) Un mélange d'OMEGA et des tables : c'est le v2 actuel.

**Recommandation : (a).** C'est la seule lecture dont l'information a été mesurée, et la lecture du marché affaiblit le
classement. La lecture du marché n'est pas jetée : elle devient le « pari d'ensemble » mesuré à part (Q5).

### Q2. Quelle forme de pari ?

- (a) Relatif : les secteurs entre eux, contre le marché mondial. C'est le livre « secteurs ».
- (b) Absolu : chaque actif seul, comme le v1 et le v2.
- (c) Les deux, dans deux livres distincts.

**Recommandation : (a) pour les actions.** C'est la forme mesurée. Le pari absolu sur un actif mêle la tendance du
marché et l'information d'OMEGA, et l'on ne sait plus ce que l'on mesure.

### Q3. Que deviennent les tables du v2 ?

- (a) Supprimées.
- (b) Gardées en observation : calculées et publiées, hors de toute décision. C'est le précédent des niveaux
  structurels (v2.5).
- (c) Gardées pour la taille ou le risque seulement.

**Recommandation : (b).** Elles ne coûtent presque rien et permettront une mesure plus tard, sur plus de données. Mais
elles ne fixent plus le sens et ne règlent pas la taille tant qu'elles n'ont pas montré d'information. L'option (c)
ferait entrer par la taille ce qui sort par le sens.

### Q4. Quel rôle pour le modèle de langue ?

- (a) Retiré de la décision : l'algorithme seul, avec le garde-fou d'OMEGA. Le modèle reste pour l'explication en
  langue naturelle, publiée avec la décision.
- (b) Gardé dans la décision, avec un seul modèle figé.
- (c) Statu quo.

**Recommandation : (a) dans le moteur unique**, puisque la forme relative (Q2) n'en a pas besoin. Pour le v1 tant qu'il
tourne : un protocole compare le v1 sans modèle de langue au v1 actuel (point retenu de l'addendum 141).

### Q5. Que devient le « pari d'ensemble » (la tension fait-elle baisser le marché) ?

Décision déjà prise (addendum 138) : il se mesure à part.

**Proposition** : un pari séparé sur la direction du marché mondial (ACWI), tiré de la lecture du marché d'OMEGA,
c'est-à-dire de l'orientation refuge. Livre distinct, protocole distinct. Il faudra de nombreux épisodes de hausse et de
baisse avant de conclure.

### Q6. Faut-il stabiliser les appréciations d'OMEGA avant de s'en servir ?

- (a) Non : on suit chaque publication. C'est le livre « secteurs » avec son déclencheur.
- (b) Exiger une persistance : un changement de sens ne compte que s'il tient sur plusieurs publications successives.
- (c) Lisser les notes, par exemple par une moyenne sur une journée.
- (d) Corriger la cause dans OMEGA : comprendre pourquoi des appréciations passent de « un sens » à « sans sens » d'une
  publication à l'autre.

**Recommandation : (d) d'abord, puis (b) ou (c) fixé dans le protocole, avant toute donnée de validation.** L'instabilité
est une question d'OMEGA lui-même. Si les sauts viennent d'un artefact (une source qui disparaît puis revient, un seuil
franchi de peu), un moteur qui les suit paiera des frais pour rien. Le livre « secteurs » publiera de toute façon son
résultat avec et sans déclencheur : on verra ce que coûte le suivi à la publication.

### Q7. Quel univers ?

- (a) Seulement ce qui est mesuré : les actions, par secteur.
- (b) Tout l'univers du Trade-Bot (112 actifs).

**Recommandation : (a).** Les matières premières, le change, les indices et les cryptomonnaies restent en observation
tant que l'information d'OMEGA à leur sujet n'est pas mesurée (règle 8 : une indication absente vaut mieux qu'une
indication fausse). Leur mesure sera une étude à part.

## 5. Esquisse du moteur unique, si l'auteur suit les recommandations

1. **Sens** : OMEGA « intelligence », moyenné par secteur, stabilisé selon la règle retenue en Q6.
2. **Pari** : relatif, entre secteurs, couvert par ACWI, avec la mécanique du livre « secteurs » (parts selon la
   volatilité, coûts réalistes, registre en valeur, disjoncteur).
3. **Tables du v2** : publiées en observation, hors décision.
4. **Modèle de langue** : explication seulement.
5. **Pari d'ensemble** : livre séparé, sur la direction d'ACWI.
6. **Autres classes d'actifs** : en observation.
7. **v1 et v2** : arrêtés à la réactivation, si l'auteur le décide. Leurs exports restent archivés pour la comparaison.

En pratique, le moteur unique serait le livre « secteurs », rendu plus stable et complété par deux livres d'observation.
Le risque est clair : tout repose alors sur l'information d'OMEGA entre secteurs. Si la validation prospective ne la
confirme pas, le moteur n'aura plus de sens à suivre. C'est exactement ce que la validation doit dire, et le protocole
du livre « secteurs » prévoit la suite (S7 : étudier d'abord comment OMEGA calcule l'exposition d'un secteur).

## 6. Ce qui n'est pas établi

- Toutes les mesures portent sur environ sept semaines et un seul climat de marché, surtout baissier.
- L'information relative d'OMEGA repose sur un mois et deux paris persistants.
- Il n'y a pas de mesure séparée de l'effet du modèle de langue dans le v1.
- Les sauts des appréciations d'OMEGA sont décrits, pas expliqués.
- Les évaluations de production qui ont servi aux comparaisons brutes contiennent des défauts connus : ticker de
  repli et divisions d'actions (addendum 134), sorties au cours de la veille, corrigées le 05/12 (addendum 140).

## 7. Pour la suite

L'auteur tranche Q1 à Q7. Viennent ensuite :
1. le protocole du moteur unique, écrit avant toute donnée, sur le modèle des deux protocoles de ce dossier ;
2. pour Q6 (d), une étude des sauts d'OMEGA sur l'export du 01/12 : quelles sources apparaissent et disparaissent ;
3. à la réactivation, la mise en service en fantôme et la validation prospective.

## 8. Décisions de l'auteur (05/12/2026)

- **Q1 à Q6 : les recommandations de la note sont retenues** (addendum 142, § 1).
- **Q7 : la recommandation est retenue** (addendum 142, § 5), sur la proposition de l'auteur (actions et ETF,
  historique des obligations souveraines) : les actions et les ETF d'actions (de secteur, et thématiques reclassés dans
  les actions), les ETF de marché et de pays en observation ; les obligations, une étude à part, qui n'entre dans OMEGA
  qu'une fois mesurée.

Le protocole du moteur unique s'écrit sur ces sept décisions, avant toute donnée.

**Précision du 06/12/2026 (addendum 143).** En validant le protocole (`unified_engine.md`, U5), l'auteur a précisé Q4 :
le modèle de langue rédige l'explication et garde un rôle borné quand le sens est évident mais non déclenché. Il peut
alors avancer un rééquilibrage, au sens et à la taille fixés par la note d'OMEGA.
