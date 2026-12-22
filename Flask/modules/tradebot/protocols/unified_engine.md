# Moteur unique du Trade-Bot : protocole (VALIDÉ par l'auteur le 06/12/2026, trois réglages à confirmer)

Écrit le 06/12/2026 sur les décisions de l'auteur du 05/12/2026 (Q1 à Q7 de la note
`note_qui_fixe_le_sens.md`, addendum 142). **Validé par l'auteur le 06/12/2026, point par point** (U1, U3, U5, U6, U7a,
U7b, U8 ; addendum 143), avant toute donnée de validation : le texte est fixé (règle de l'addendum 85). Trois réglages
restent à confirmer, et le seront aussi avant toute donnée de validation :
- les paramètres de l'intervention du modèle de langue (U5, marqués **PROPOSÉ**) ;
- la lecture des ETF thématiques par leurs positions (U1), qui dépend d'un essai des fichiers des émetteurs ;
- la règle de stabilité (U3), choisie après l'étude des sauts par le critère validé.

## Ce que ce protocole reprend, et ce qu'il change

Le moteur unique est le livre « secteurs » (`sector_rotation_omega.md`, S1 à S8), avec cinq changements :

1. son univers comprend les ETF thématiques d'actions (U1) ;
2. les notes d'OMEGA sont stabilisées par une règle fixée avant la réactivation (U3) ;
3. un modèle de langue rédige l'explication de chaque décision et peut avancer un rééquilibrage, dans des bornes
   fixées par les règles (U5) ;
4. les tables du v2 sont publiées en observation, à côté des notes (U6) ;
5. il remplace le livre « secteurs », et le sort des moteurs v1 et v2 se décide ici (U7).

Les positions, le rythme, l'exécution, les coûts et la validation sont ceux du livre « secteurs », sans changement.

## U0. Décisions de l'auteur reprises (05/12/2026, addendum 142)

| Question | Décision | Où elle s'applique |
|---|---|---|
| Q1. Qui fixe le sens | OMEGA, direction « intelligence » seule | U2 |
| Q2. Forme du pari | Relatif, entre secteurs, couvert par ACWI | U4 |
| Q3. Tables du v2 | Publiées en observation, hors de toute décision (ni sens ni taille) | U6 |
| Q4. Modèle de langue | Hors de la décision ; il rédige l'explication. **Précisée le 06/12** : il garde un rôle quand le sens est évident mais non déclenché, calibré par les règles du livre | U5 |
| Q5. Pari d'ensemble | Livre séparé, sur la direction d'ACWI ; protocole distinct | U10 |
| Q6. Stabilité d'OMEGA | Étudier les sauts, puis fixer une règle avant toute donnée de validation | U3 |
| Q7. Univers | Actions et ETF d'actions (de secteur, et thématiques reclassés dans les actions) ; ETF de marché et de pays en observation ; obligations : étude à part | U1, U10 |

## U1. Univers et paniers (Q7)

Règle de S1, avec un changement :
- **Les ETF thématiques d'actions** (classe `etf_strategic` du registre : URA, BATT) comptent comme une valeur de leur
  secteur, comme les ETF de secteur (ITA, SOXX, XLV).
- **Pourquoi S1 les écartait, et pourquoi ce motif ne tient pas.** S1 dit qu'ils « ne se négocient pas comme des
  actions ». Ce sont pourtant des paniers de titres cotés, négociés en bourse comme des actions. Le domaine de mesure
  (`omega_bulletin.DOMAINS`) les range dans les matières premières par leur thème, pas par ce qu'ils sont.
- **Effet sur le registre du 01/12/2026** (données de développement) : énergie 15 → 16 valeurs (URA), « rare » 3 → 4
  (BATT). Les autres paniers ne changent pas.
- **Effet sur les notes.** OMEGA leur donne rarement un sens : URA 2 jours sur 42, BATT 7 jours sur 42, contre 27 pour
  ITA et 28 pour SOXX. Une valeur notée 0 compte dans la moyenne du secteur (S2) : ces ETF diluent un peu la note de leur
  secteur (d'un seizième pour l'énergie, d'un quart pour « rare »).

**Les discriminer (décision de l'auteur du 06/12/2026 : « c'est même capital »).**
- **Pourquoi OMEGA les distingue mal aujourd'hui.** Il lit URA et BATT par un seul matériau
  (`omega_directions._ASSET_MATERIALS` : uranium pour URA, lithium pour BATT), comme un producteur concurrent. Il ne lit
  par ses positions que REMX (`fund_holdings.FUNDS`, fichier de l'émetteur). Sans événement sur ce matériau, leur
  exposition est nulle : c'était le cas de URA dans la publication du 01/12.
- **Lecture par les positions.** Avant la réactivation, on essaie les fichiers de positions publiés par les émetteurs
  (Global X pour URA, Amplify pour BATT), sur le modèle de REMX, sans contourner aucune restriction d'accès.
  - Si l'essai réussit, ils sont lus par leurs positions : chaque société de la table des acteurs y porte son sens, et le
    reste compte comme une largeur sectorielle, sans sens (règle 7).
  - Si l'essai échoue, ils restent lus par leur matériau, et la limite est publiée.
- **Distinction dans les publications.** Dans chaque panier, une valeur porte sa nature (action ou ETF). La note et la
  contribution des ETF sont publiées à part de celles des actions du même secteur. La variante « sans les ETF
  thématiques » (U8) mesure ce qu'ils changent.

Restent hors des paniers :
- les rendements et les indices de volatilité, observés, jamais négociés (addendum 142, § 6) ;
- les ETF de marché et de pays (SPY, EEM, un ETF de pays) : en observation, sans position. Les ajouter au registre, pour
  qu'OMEGA les note, est une décision à part (quotas de cours) ;
- les matières premières, le change, les indices et les cryptomonnaies : sans position (Q7) ;
- les obligations : étude à part (U10).

## U2. Sens et note d'un secteur (Q1)

Règle de S2, sans changement : moyenne des notes d'OMEGA (direction « intelligence » ; sens × force, plafonnée à 1 ;
0 pour une appréciation sans sens net) des valeurs du secteur. Valeur hors du graphe : absente de la moyenne. Ni la
direction complète, ni les tables du v2, ni un modèle de langue n'entrent dans la note. La seule différence est que la
note lue est la note stabilisée (U3).

## U3. Stabilité des notes (Q6) — règle fixée avant la réactivation

Constat (addenda 136 et 139) : dans le rejeu, les notes de secteur sautent de 0,25 ou plus 275 fois en six semaines ; un
saut dure 8 heures en médiane, 12 % reviennent dès la publication suivante. La note de la défense a valu 0,95, 0,11,
0,88 puis 0 en 36 heures. Sur deux séances, le déclencheur a coûté 327 de plus que le livre sans lui (addendum 140).

Démarche, dans cet ordre :
1. **Étude des sauts** sur l'export du 01/12/2026 (données de développement, sans aucun rendement). Pour chaque saut de
   0,25 ou plus de la note d'un actif entre deux publications : quelles composantes d'OMEGA apparaissent ou
   disparaissent. Chaque saut est rangé :
   - **artefact** : une source absente puis revenue, un seuil franchi de peu, une entrée périmée ;
   - **changement réel** : un nouvel événement, un nouveau chemin.
   Définitions de l'étude, **fixées le 06/12/2026 avant tout calcul** :
   - **Données** : l'archive des scans de l'export du 01/12/2026 (`tradebot_v2_observations`). Une publication est un
     `computed_at` distinct, lu au premier scan qui la porte. Les composantes (`explanations`) ne sont archivées que depuis
     le 15/11/2026 : l'étude par composantes porte sur les publications du 15/11 au 01/12 ; les comptes de sauts sont
     aussi donnés sur toute la période de l'export, sans classement.
   - **Note d'un actif** : celle de S2 (direction « intelligence », sens × force plafonnée à 1, 0 sans sens net).
     **Saut** : un écart de 0,25 ou plus entre deux publications consécutives.
   - **Composante dominante d'un saut** : celle dont la contribution change le plus entre les deux publications (une
     composante absente vaut 0).
   - **Classement d'un saut d'actif**, dans cet ordre :
     1. **seuil de cohérence** : le sens apparaît, disparaît ou s'inverse alors que la force (`score`) change de moins de
        0,10. Le saut vient du seuil de cohérence (0,5), pas des preuves ;
     2. **composante intermittente** : la composante dominante disparaît puis revient dans les 24 heures, ou apparaît
        puis disparaît dans les 24 heures. Le retour à l'état des 24 heures précédentes en fait aussi partie
        (correction du 06/12/2026, avant tout calcul : les tests ont montré que, sans elle, le retour d'une composante
        intermittente comptait comme un changement durable) ;
     3. **changement de chemin durable** : elle apparaît, ou disparaît, et le reste au moins 24 heures ;
     4. **variation d'intensité** : elle est présente avant et après, et sa valeur change ;
     5. **non classé** : composantes absentes de l'archive, ou moins de 24 heures de données après le saut.

     Les classes 1 et 2 sont des **candidats artefacts**, à vérifier cas par cas ; les classes 3 et 4 sont des
     changements de la lecture d'OMEGA.
   - **Note d'un secteur** : moyenne de S2 sur les paniers de S1 au registre de l'export. **Aller-retour** : un écart de
     0,25 ou plus entre deux publications consécutives, suivi dans les 24 heures d'un écart de 0,25 ou plus en sens
     contraire par rapport à la note atteinte. Un saut de secteur prend la classe du saut d'actif qui y contribue le plus.
   - **Publié** :
     - les comptes par classe, pour les actifs et pour les secteurs ;
     - le nombre d'allers-retours de secteur (base du critère de l'étape 3) ;
     - les composantes les plus fréquentes parmi les candidats artefacts ;
     - des cas relus à la main.

     Aucun cours n'est lu.
2. **Si les artefacts dominent**, la cause se corrige dans OMEGA. Résultat de l'étape 1 (addendum 144) : ils dominent
   (65 % des sauts d'actifs, 21 des 24 allers-retours de secteur), d'abord des matériaux qui quittent le graphe par
   moments. Correction décidée le 06/12/2026 (addendum 144, § 6) : collecte qui s'arrête proprement, clés datées, lecture
   jusqu'à 3 heures. C'est un changement d'OMEGA à part, daté, qui touche
   aussi les entrées des moteurs v1 et v2 (bascule à consigner).
3. **Règle de stabilité**, choisie parmi :
   - (a) **persistance** : la note d'un actif ne change qu'après k publications consécutives concordantes (k = 2 ou 3) ;
   - (b) **lissage** : moyenne des notes publiées sur les 24 dernières heures ;
   - (c) **aucune**, si l'étape 2 suffit.

**Critère de choix** (décision de l'auteur du 06/12/2026), fixé maintenant, sans aucun rendement : retenir la règle la plus simple qui divise au moins par deux le nombre d'allers-retours des notes de
secteur dans le rejeu des publications de développement. Un aller-retour est un écart de 0,25 ou plus, suivi dans les
24 heures d'un écart de 0,25 ou plus en sens contraire. Entre deux règles qui atteignent ce seuil, on prend celle dont le
retard médian sur un changement réel est le plus court. Ce critère ne lit aucun cours : il ne peut pas choisir la règle
qui aurait le mieux réussi sur le mois de développement.

Le déclencheur (S4) agit sur les notes stabilisées.

## U4. Positions, rythme, exécution et coûts (Q2)

Règles de S3, S4 et S5, avec leurs corrections du 02 et du 03/12/2026, sans changement :
- **Mise et couverture** : mise sur un secteur égale à sa note ; exposition nette couverte par ACWI ; exposition brute
  ramenée au capital du livre, sans effet de levier.
- **Rythme** : rotation complète tous les 5 jours de séance ; déclencheur à 0,25 entre deux rotations.
- **Exécution** : place ouverte, au cours de la séance en cours ; place fermée, à l'ouverture suivante.
- **Paniers et coûts** :
  - dans un panier, chaque valeur pèse l'inverse de sa volatilité ;
  - les coûts sont ceux du modèle c1, avec 100 points de base pour un cours américain sous 1 $, et l'emprunt sur les
    ventes.
- **Disjoncteur** : à −10 %, pause de 24 heures.

## U5. Rôle du modèle de langue (Q4, précisée par l'auteur le 06/12/2026)

Décision de l'auteur : l'explication, et une intervention quand le sens est « évident » mais pas déclenché. « On ne coupe
pas totalement les ailes du modèle de langue : il a son importance, et doit seulement être calibré suivant les règles de
trading définies. »

**1. Explication.**
- Après chaque rotation, déclenchement ou intervention, le modèle rédige une explication en langue naturelle.
- Il la tire du seul événement publié : notes des secteurs, chemins d'OMEGA, paniers, ordres. Il ne reçoit aucune autre
  donnée, et ne peut donc pas inventer de chiffre.
- Elle porte le nom du modèle et la mention « texte rédigé par un modèle de langue ».

**2. Intervention : sens évident, non déclenché.**
- **Quand.** Entre deux rotations, un secteur dont la note stabilisée (U3) s'écarte de sa référence d'au moins **0,10**
  (PROPOSÉ), sans atteindre le déclencheur (0,25). Dans cette zone, les règles n'agissent pas.
- **Ce qu'il reçoit.**
  - La note du secteur et son évolution depuis la référence.
  - Les chemins d'OMEGA, la cohérence et l'ignorance.
  - Les règles du livre (mise égale à la note, couverture par ACWI, coût d'un ajustement).
  - Aucun cours : la lecture du marché n'entre pas par cette porte (Q1).
- **Ce qu'il peut faire.** Une seule chose : avancer le rééquilibrage de ce secteur, comme le ferait le déclencheur.
  L'ordre se passe à la note du moment, couverture ajustée, aux règles d'exécution d'U4. Sinon, il attend.
- **Ce qu'il ne peut pas faire.**
  - Choisir le sens (c'est celui de la note) ou la taille (c'est la note).
  - Toucher un autre secteur.
  - Annuler ou retarder une décision des règles.
- **Modèle** : un seul, nommé dans le protocole avant la réactivation (PROPOSÉ : le modèle gratuit le plus stable des
  essais du banc, à température 0). S'il est indisponible, il n'y a pas d'intervention. Aucun autre modèle ne le remplace,
  pour que les décisions restent reproductibles (point retenu de l'addendum 141).
- **Budget** : au plus une consultation par secteur et par jour (PROPOSÉ), dans les quotas.
- **Trace** : chaque consultation est un événement du journal, avec le modèle, la question, la réponse et l'ordre
  éventuel.

**3. Échec.** Si le modèle échoue ou n'a plus de quota, l'explication est absente avec sa raison (règle 4), et aucune
intervention n'a lieu. Les règles continuent seules.

**4. Mesure.** La validation (U8) porte sur le livre entier, interventions comprises. La variante « sans intervention du
modèle de langue » mesure ce qu'il apporte ou coûte.

## U6. Tables du v2 en observation (Q3)

- **Calcul** : elles restent calculées et archivées à chaque scan (`tradebot_v2_observations`), comme aujourd'hui.
- **Publication** : par secteur, la moyenne des tables de ses valeurs, à côté de la note d'OMEGA, sous l'étiquette
  « observation, hors décision ».
- **Aucune influence** sur le sens, la taille ou le moment.
- **Mesure** : une étude à part, avec son protocole, sur la même méthode que l'addendum 135, quand les données le
  permettront.

Décision de l'auteur du 06/12/2026 : publication par secteur.

## U7. Livres et moteurs existants à la réactivation (décisions de l'auteur du 06/12/2026)

**a. Le livre « secteurs ».**
- Décision : **le moteur unique le remplace**, et sa validation (S6) devient celle du moteur unique.
- Pourquoi c'est permis : cette validation n'a pas commencé. Changer ses règles avant toute donnée de validation suit le
  précédent des corrections du 02 et du 03/12.

**b. Les moteurs v1 et v2.**
- Décision : **arrêtés à la réactivation**, leurs exports archivés pour la comparaison. Le moteur unique devient le
  livre publié.
- Raisons :
  - aucun des deux n'a d'avantage mesuré (addendum 134) ;
  - le v1 dépend de modèles de langue soumis aux quotas ;
  - leurs paris absolus ne se comparent pas à un livre relatif couvert.
- Conséquences :
  - le protocole « v1 sans modèle de langue » (addendum 141) devient sans objet ;
  - la méthodologie (§ 6) est réécrite ;
  - la page publique des performances montre le moteur unique.

## U8. Validation prospective

Règle de S6, sans changement, appliquée au moteur unique :
- **Période** : 26 rotations hebdomadaires, à partir de la première après la réactivation.
- **Unité de test** : à chaque rotation, une coupe : les notes des secteurs (stabilisées, U3) et le rendement de chaque
  panier sur les 5 séances qui suivent, rapporté à sa volatilité.
- **Statistique et test** : IC de Spearman moyen ; permutation des étiquettes des secteurs, la même pour toute la
  période (5 000 tirages, graine 20261202).
- **Critère** : p < 0,05 ET résultat net du livre positif sur la période.
- **Publiés à titre descriptif**, pour mesurer chaque changement de ce protocole :
  - le livre sans déclencheur ;
  - le livre sans la règle de stabilité (notes telles que publiées) ;
  - le livre avec les paniers de S1, sans les ETF thématiques ;
  - le livre sans intervention du modèle de langue (U5).

## U9. Conséquences

- **Critère atteint** : le moteur unique reste le Trade-Bot.
- **Critère non atteint** : on étudie d'abord la façon dont OMEGA calcule l'exposition d'un secteur, avant tout autre
  pari (S7).

## U10. Livres et études à part

Aucun n'entre dans ce moteur.
- **Pari d'ensemble (Q5)** : un livre séparé sur la direction d'ACWI, tirée de la lecture du marché d'OMEGA
  (orientation refuge). Protocole distinct.
- **Obligations souveraines (Q7)** : une étude, sur le modèle du signal précurseur. Si elle mesure un effet, il entre
  dans OMEGA comme une source, et se mesure alors par le classement d'OMEGA.

## U11. Développement (sans valeur de preuve)

Rejeu du moteur unique sur l'export du 01/12/2026, avec la règle de stabilité retenue. Il publie positions, rotations,
coûts et nombre de déclenchements, à titre de contrôle de la mécanique. Il ne sert à choisir aucun paramètre, sauf la
règle de U3, choisie par un critère qui ne lit aucun cours.

## U12. Ce que la validation ne dira pas

- L'information mesurée repose sur un mois et deux paris persistants (addendum 135). Vingt-six semaines restent un seul
  climat de marché, au mieux deux.
- Les variantes descriptives (U8) disent ce que coûte ou rapporte chaque changement, sans test : un seul livre est
  validé.
- Une correction d'OMEGA (U3, étape 2) pendant la validation changerait la chose mesurée. Elle se date, et la
  validation la mentionne.

## U13. Calendrier

1. **Avant le 15/12** : étude des sauts (U3, étape 1) ; essai des fichiers de positions de URA et BATT (U1) ;
   confirmation des réglages d'U5.
2. **Avant la réactivation** :
   - règle de stabilité fixée ;
   - correction d'OMEGA, s'il y a lieu ;
   - code et tests ;
   - méthodologie réécrite.
3. **À la réactivation** : mise en service, en mode fantôme, puis début de la validation.

## Décisions de l'auteur (06/12/2026)

| Point | Décision |
|---|---|
| U1 | ETF thématiques dans les paniers (« c'est même capital ») ; il faut pouvoir les discriminer : lecture par leurs positions à essayer, nature et contribution publiées à part |
| U3 | Critère : diviser au moins par deux les allers-retours de 24 h, au plus court retard |
| U5 | Explication, et intervention quand le sens est évident mais non déclenché, calibrée par les règles du livre ; paramètres PROPOSÉS à confirmer |
| U6 | Tables du v2 publiées par secteur, en observation |
| U7a | Le moteur unique remplace le livre « secteurs » |
| U7b | Moteurs v1 et v2 arrêtés à la réactivation, exports archivés |
| U8 | Les variantes descriptives, plus celle « sans intervention du modèle de langue » |

## Réglages à confirmer avant toute donnée de validation

| Réglage | Proposition |
|---|---|
| U5, seuil d'intervention | Écart de la note stabilisée à sa référence d'au moins 0,10 (le déclencheur reste à 0,25) |
| U5, modèle | Un seul modèle, nommé, à température 0, choisi sur les essais du banc ; aucun remplaçant |
| U5, budget | Au plus une consultation par secteur et par jour |
| U1, lecture par les positions | Selon l'essai des fichiers de Global X (URA) et d'Amplify (BATT) |
| U3, règle de stabilité | Choisie après l'étude des sauts, par le critère validé |
