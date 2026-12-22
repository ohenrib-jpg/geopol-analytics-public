# Signal précurseur : une défiance annonce-t-elle une crise, assez tôt pour agir ? (PROTOCOLE FIXÉ le 14/11/2026)

Écrit le 14/11/2026 à la demande de l'auteur (« on l'écrit maintenant, mais avec un délai minimal ») après le résultat du
précurseur de l'étude multi-blocs (protocole `multibloc_political_crises.md`, P10 ; résultats sous l'addendum 103).
Validé par l'auteur le 14/11/2026, point par point (délai de 20 séances, deux échantillons et leur combinaison, rendez-vous sans direction),
AVANT tout calcul : le texte est fixé, les résultats s'ajouteront sous l'addendum 103 sans le modifier (règle de
l'addendum 85).

## Origine

Étude multi-blocs, première vague (11 pays), relevé du 14/11/2026 : 8 défiances sur 69 suivies d'une crise du même pays
dans les 63 séances (part 0,1159 ; 95e centile du hasard 0,1014) ; 12 sur 69 dans les 126 séances (0,1739 ; 0,1594).
Soutenu aux deux horizons, mais à une paire près : le seuil vaut environ 7 paires à 63 séances, 11 à 126. Plusieurs
paires sont un même épisode plutôt qu'une annonce : Janaozen (Kazakhstan, 02/01/2022) et la démission du gouvernement
trois jours plus tard ; l'affaire Choi Soon-sil et la destitution de Park Geun-hye. Une annonce qui tombe le jour de la
crise ne laisse rien à faire à OMEGA ni au Trade-Bot.

## Ce que la première vague ne peut plus dire

Les paires de la première vague ont été lues (addendum 103) avant ce texte. Tout délai choisi maintenant l'est donc
après les avoir vues : relue avec ce délai, la première vague ne sert pas de test. Elle est relue et publiée, marquée
« relecture après coup, sans valeur de preuve ». Le test porte sur des défiances que personne n'a encore regardées (S5).

## S1. Question

Une défiance dans le pays X (groupe « défiance » de l'étude multi-blocs : votes et mouvements par lesquels un peuple ou
ses représentants signifient leur défiance) est-elle suivie, plus souvent que le hasard, d'une crise intérieure de X
(groupe « crise ») survenue **au moins D séances plus tard** et au plus N séances plus tard ?

## S2. Délai minimal D

**D = 20 séances** (décision de l'auteur du 14/11/2026), l'écart qui définit déjà, dans l'étude multi-blocs, deux chocs « voisins » du même pays
(P5, P13 : à 20 séances ou moins, deux chocs ne sont pas indépendants pour le marché). Une crise qui survient moins de
20 séances après la défiance appartient au même épisode : elle n'est pas annoncée, elle est en cours. Ce délai est une
règle déjà tranchée dans le système, pas une valeur choisie sur les paires.

Valeurs écartées : 5 séances (la fenêtre de décision de l'étude) et 10 séances (deux semaines).

## S3. Fenêtre, placebo, seuil

- Fenêtre : la crise doit tomber dans les séances ]d + D, d + N] après la séance 0 de la défiance d, avec N = 63 séances
  (environ trois mois) en principal et 126 en variante, comme P10.
- Placebo : des dates tirées au hasard dans la période du pays (2 000 tirages, graine 20261111), soumises à la même
  fenêtre ]t + D, t + N].
- Seuil : 95e centile du tirage (celui de P10 : un précurseur ajouterait une entrée à OMEGA).
- Un pays et sa série : le premier marché du pays dans l'ordre de P3 (`own_markets`), comme P10. Une défiance avant la
  première séance de la série est absente pour ce pays, avec sa raison.

## S4. Événements

Les règles de l'étude multi-blocs (P2, décisions de l'auteur du 06 au 11/11/2026) : un choc par épisode, le moment où
l'information devient publique, aucune attribution extérieure d'un mouvement sans source établie (règle 8). Les effets
« boule de neige » ne sont jamais des événements.

## S5. Échantillons du test (les deux, décision de l'auteur du 14/11/2026)

1. **Deuxième vague de pays** (Brésil, Mexique, puis Italie, Pologne, Belgique, déjà prévus par l'addendum 85,
   décision 2) : listes de crises et de défiances proposées pays par pays, sourcées, validées par l'auteur avant tout
   calcul, comme la première vague.
2. **Prospectif** : les défiances et les crises des 11 pays de la première vague postérieures à la date de fixation de
   ce texte, relevées au fil de l'eau, datées sur sources primaires. Lecture à faire quand au moins 20 défiances seront
   closes (leur fenêtre de N séances écoulée) ; pas avant.

Chaque échantillon est lu à part : le test est soutenu sur un échantillon s'il passe le seuil de S3 à 63 séances. La
variante à 126 séances est publiée sans entrer dans la règle. Combinaison des deux échantillons (décision de l'auteur
du 14/11/2026) : une proposition d'usage (S6) demande le soutien sur les deux ; un seul soutien est publié, sans usage.

## S6. Usage prévu, fixé avant les résultats (validé par l'auteur le 14/11/2026)

- Soutenu → proposition à l'auteur d'un rendez-vous daté dans OMEGA, sur le modèle des élections (décision C du
  25/10/2026) : après une défiance détectée dans X, une entrée « risque de crise » visible et reliée à X, entre D et N
  séances, **sans direction** sur aucun actif. Une défiance annonce une crise possible, jamais son effet ; l'effet d'une
  crise reste celui que la règle P8 de l'étude multi-blocs fixe pays par pays (sens en Turquie, en Inde et au
  Kazakhstan ; ignorance ailleurs).
- Non soutenu → rien.
- Dans les deux cas, rien d'automatique : toute entrée nouvelle d'OMEGA est une décision datée de l'auteur, consignée
  dans la table des dates de bascule, appliquée aux deux moteurs.
- Limite connue : le détecteur d'événements ne connaît pas de type « défiance ». Il connaît les élections (rendez-vous)
  et les troubles sociaux. Une défiance en production demanderait donc un type nouveau, ou une règle sur ces types
  (élection perdue par le pouvoir, mouvement daté). C'est un chantier à part, ouvert seulement si le test est soutenu.

## S7. Ce que le test ne dit pas

Aucune causalité : une défiance et une crise peuvent avoir une cause commune (une récession, un scandale). Le délai
minimal écarte les épisodes en cours, pas les causes communes. Les doublures des tests prouvent le calcul, pas le
résultat ; les vraies valeurs se lisent sur le serveur.

## Décisions de l'auteur (14/11/2026)

1. D = 20 séances.
2. Les deux échantillons : la deuxième vague de pays et le prospectif.
3. Usage : rendez-vous daté sans direction.
4. Combinaison : un usage n'est proposé que si le test est soutenu sur les deux échantillons.
