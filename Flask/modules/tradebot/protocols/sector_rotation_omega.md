# Rotation entre secteurs dirigée par OMEGA : protocole de validation prospective (PROTOCOLE FIXÉ le 02/12/2026)

Écrit le 02/12/2026 après l'addendum 135 (classement relatif d'OMEGA : critère atteint, information entre secteurs, IC
+0,145 ; à l'intérieur d'un secteur, +0,018) et la décision de l'auteur du même jour : le Trade-Bot relatif achète les
secteurs qu'OMEGA voit favorisés et vend ceux qu'il voit menacés, à montants égaux, pour rester dans l'esprit de
l'architecture et laisser le plus de latitude possible à OMEGA. Validé par l'auteur le 02/12/2026, point par point
(note des secteurs, positions couvertes par le marché mondial après la correction de S3, rythme hebdomadaire et
déclencheur, 26 semaines), AVANT toute donnée de validation : le texte est fixé (règle de l'addendum 85).

## Ce qui est connu, et ce que ce protocole doit prouver

L'addendum 135 a trouvé l'information sur une seule période (23/10 au 23/11/2026), pour l'essentiel deux paris
persistants (défense favorisée, semi-conducteurs menacés). Cette période sert au développement (rejeu descriptif, sans
valeur de preuve). La preuve viendra de données postérieures à l'export du 01/12/2026, donc de la réactivation du site.

## S1. Secteurs et paniers

- Secteurs : le champ `sector` du registre des actifs suivis, à la date de chaque rééquilibrage.
- Valeurs d'un secteur : ses actifs du domaine des actions (`omega_bulletin.domain_of`), hors indices (`equity_index`) ;
  un ETF de secteur (ITA, SOXX, XLV) compte pour une valeur. Les matières premières et les ETF de matériaux (URA,
  BATT) n'en font pas partie : ils ne se négocient pas comme des actions.
- Un secteur entre s'il compte au moins 3 valeurs avec des clôtures. Au registre du 01/12/2026 : énergie (15), métaux
  (12), semi-conducteurs (8), défense (6), agriculture (5), finance (5), santé (4), consommation (4), « rare » (3 :
  Air Liquide, Linde, AIQUF). Industrie (2), technologie (2) et télécoms (1) n'entrent pas.
- Panier : poids égal entre les valeurs du secteur (règle d'origine ; voir la correction du 03/12/2026).

**Correction du 03/12/2026, avant toute donnée de validation (décision de l'auteur : garder les valeurs sous 1 $, les
pondérer par leur volatilité et leur faire payer un coût réaliste ; voir aussi S5).** Constat du premier jour du livre
(addendum 139) : SEED (0,55 $), un cinquième du panier de l'agriculture, ouvre 17,7 % au-dessus de la veille puis perd
14 %. Résultat : −178, plus que le résultat de tout le secteur (−145). Les écarter n'est pas retenu.

Règle :
- **Pondération** : dans un panier, chaque valeur pèse l'inverse de sa volatilité, et les parts sont ramenées à 1.
- **Mesure de la volatilité** : écart robuste (1,4826 × écart absolu médian, `inertia.robust_sigma`, l'estimateur de
  l'inertie du v2.2) des rendements logarithmiques des 60 dernières séances archivées. Il faut 61 clôtures, dans les
  120 jours qui précèdent.
- **Volatilité non mesurée** : une valeur sans ces 61 clôtures n'en a pas. Son panier entier revient alors au poids
  égal : aucune volatilité n'est inventée. L'événement de rotation ou de déclenchement donne, pour chaque panier, la
  règle appliquée (`baskets`).
- **Calcul des parts** : à chaque rotation et à chaque déclenchement, sur les clôtures archivées du moment.
- **Rendement d'un panier** (S6) : il se mesure avec les mêmes parts.

## S2. Note d'un secteur (décision de l'auteur)

Moyenne des notes d'OMEGA (direction « intelligence » ; sens × force, plafonnée à 1 ; 0 pour une appréciation sans sens
net) des valeurs du secteur, sur la publication fraîche la plus récente. Valeur hors du graphe : absente de la moyenne.

## S3. Positions : pondérées par la note, couvertes par le marché mondial (décision de l'auteur)

Remarque de l'auteur : une pondération par la note ignore la contagion. Les secteurs de la chaîne logistique ou de
production où OMEGA ne voit rien à l'instant T seront pourtant touchés.

Règle retenue :
- **Mise sur un secteur = sa note** : un secteur noté 0 ne porte aucune position.
- **Couverture** : l'exposition nette (somme des mises) est compensée par la position contraire sur le marché mondial,
  ACWI (MSCI ACWI, déjà référence « marché mondial » du système : `organisation.SYSTEM_SYMBOLS`, clôtures archivées).
  Le livre parie « ce secteur fera mieux, ou moins bien, que le monde » ; il reste neutre au marché au premier ordre.
- Les mises et la couverture sont ensuite ramenées à une exposition brute (somme des valeurs absolues) égale au capital
  du livre.
- La contagion passe par OMEGA : quand elle atteint un secteur, sa note change et le déclencheur (S4) suit.
- Aucune position si toutes les notes sont nulles (« le silence est une réponse valide »).

Exemple : défense +0,4, semi-conducteurs −0,6, énergie −0,2, six secteurs à 0. Exposition nette −0,4, compensée par
ACWI +0,4. Les six autres secteurs restent exactement à 0. Exposition brute 1,6, mise à l'échelle du capital.

**Correction du 02/12/2026, avant toute donnée de validation.** La première version de S3 (commit `8b10907`) couvrait
l'exposition nette par le panier de nos propres secteurs à poids égal. Cette règle donne à chaque secteur sa note moins
la moyenne des notes : elle est identique à « l'écart à la moyenne », que la session avait présentée à tort comme
différente (dans l'exemple, les secteurs à 0 y valent +0,044 ; ils montent quand la plupart des notes sont négatives).
Elle achetait donc les secteurs où OMEGA ne voit rien, ce que la remarque de l'auteur voulait éviter. L'auteur a retenu
la couverture par ACWI le 02/12/2026.

## S4. Rythme (décision de l'auteur)

Remarque de l'auteur : cinq séances, c'est trop large ; chaque jour, c'est difficile à tenir ; une semaine fixe passe à
côté des emballements soudains et des effondrements systémiques.

Règle retenue :
- **Rééquilibrage complet chaque semaine** (tous les 5 jours de séance), sur la publication fraîche du jour.
- **Déclencheur** : à chaque scan (toutes les 30 minutes), un secteur dont la note s'écarte de **0,25** ou plus de celle
  de son dernier rééquilibrage est rééquilibré seul, couverture ajustée : seuls ce secteur et ACWI se négocient, à
  l'échelle de la dernière rotation hebdomadaire (l'exposition brute n'est ramenée au capital qu'à la rotation). Un vrai
  retournement dépasse cet écart ; un passage de +0,05 à −0,05 ne déclenche rien. 0,25 est déjà le seuil du moteur v2
  pour une couche « franchement » opposée (`V2_THRESHOLDS['opposing_layer']`), pas une valeur choisie sur des données.
  Exécution : marché ouvert, au cours du moment ; marché fermé, à l'ouverture suivante (ordres en attente existants).
- **Effondrement systémique** : le livre, neutre au marché, en est protégé mais n'en profite pas. Parier sur la baisse
  générale, c'est le pari d'ensemble que l'addendum 134 a trouvé sans compétence mesurée ; il reste hors de ce livre.

## S5. Exécution et coûts

Livre fictif à part, en mode fantôme, à côté des livres v1 et v2 (aucune entrée de ces moteurs ne change). Coûts du
modèle c1 (`config.COST_MODEL`) sur la seule valeur échangée à chaque ajustement, emprunt sur les jours calendaires des
ventes. Le disjoncteur du portefeuille (−10 %) s'applique comme aux autres livres.

**Correction du 02/12/2026, avant toute donnée de validation (décision de l'auteur).** La première version disait que
les limites de concentration des autres livres s'appliquaient aussi à celui-ci. Ces limites (12 positions au plus,
plafonds par couche, 2 positions au plus par moteur dominant d'OMEGA) visent des paris sur un seul actif ; appliquées à
un livre de paniers d'une soixantaine de valeurs, elles en bloqueraient la plupart. Pour ce livre, le risque est borné
par construction : mise = note, exposition brute égale au capital, aucun effet de levier. Les plafonds par position ne
s'y appliquent pas. Un ajustement ne négocie que l'écart entre la position et sa cible (décision de l'auteur du même
jour) : le livre tient son propre registre en valeur, et la comptabilité des livres v1 et v2 ne change pas.

**Correction du 03/12/2026, avant toute donnée de validation (même décision que celle de S1).**
- **Coût** : une valeur cotée sur une place américaine, dont le cours d'échange est inférieur à 1 $, paie 100 points de
  base par transaction (frais et glissement compris), au lieu des 15 du modèle c1. L'écart entre l'offre et la demande
  y est d'un autre ordre.
- **Limites** :
  - le seuil ne s'applique qu'aux cours en dollars ; les autres places ne sont pas converties ;
  - le registre ne dit pas si une valeur est hors cote, et ce critère n'est donc pas appliqué.

## S6. Validation prospective (décision de l'auteur : 26 semaines)

- Période : à partir du premier rééquilibrage après la réactivation du site, **26 rééquilibrages hebdomadaires**. Aucune
  donnée antérieure au 01/12/2026 n'y entre.
- Unité de test : chaque rééquilibrage hebdomadaire, une coupe : les notes des secteurs, et le rendement de chaque
  panier sur les 5 séances qui suivent, rapporté à sa volatilité (comme l'addendum 135).
- Statistique : IC de Spearman entre notes et rendements des secteurs, moyenné sur les 26 coupes.
- Test : permutation des étiquettes des secteurs, la même pour toute la période (5 000 tirages, graine 20261202).
- **Critère** : p < 0,05 ET résultat net du livre positif sur la période (déclencheurs et couverture compris, coûts c1).
- Publié à titre descriptif : le résultat du livre sans déclencheur (rééquilibrage hebdomadaire seul), pour savoir ce
  que le déclencheur apporte.

## S7. Conséquences

- Critère atteint : le livre par secteurs devient le Trade-Bot relatif ; la place des livres v1 et v2 se décide alors.
- Critère non atteint : on étudie d'abord la façon dont OMEGA calcule l'exposition d'un secteur, avant tout autre pari.

## S8. Développement (sans valeur de preuve)

Rejeu du livre sur l'export du 01/12/2026 (22/10 au 01/12), publié à titre de contrôle de la mécanique : positions,
rotations, coûts. Il porte sur les données de l'addendum 135 ; il ne sert pas à choisir les paramètres ci-dessus, qui
sont fixés avant lui.