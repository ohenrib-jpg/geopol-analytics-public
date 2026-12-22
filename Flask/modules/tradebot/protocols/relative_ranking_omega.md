# Classement relatif d'OMEGA : dans un même domaine, ordonne-t-il les actifs selon leur parcours à venir ? (PROTOCOLE FIXÉ le 01/12/2026)

Écrit le 01/12/2026 après l'audit du Trade-Bot (addendum 134) et la décision de l'auteur du même jour : la sélection
relative des actifs par OMEGA devient le cœur de la revue du Trade-Bot (« point 1 »). Validé par l'auteur le 01/12/2026,
point par point, AVANT tout calcul : lecture « intelligence », note 0 d'une appréciation sans sens, critère (R6) ; pour
l'horizon et la note 0, l'auteur a proposé un alignement et une vérification, soumis à l'appréciation de la session et
retenus ci-dessous (R3, R4). Le texte est fixé : les résultats s'ajouteront sous l'addendum 135 sans le modifier
(règle de l'addendum 85).

## Origine, et ce qui est déjà connu

L'addendum 134 a noté le **sens** de chaque appréciation d'OMEGA contre la moyenne des autres actifs du même domaine :
au hasard à 3, 5 et h* séances (direction « intelligence » : 52,3 %, 50,2 %, 53,1 % ; référence du témoin vers 52 %).
OMEGA annonçait la baisse dans 75 à 82 % des cas : un sens presque uniforme ne peut pas départager des actifs.

Cette étude pose une autre question : le **classement** (sens et force) départage-t-il les actifs d'un même domaine, le
même jour ? Un OMEGA qui annonce la baisse de toutes les actions peut quand même annoncer une baisse plus forte pour
certaines. Elle porte sur la même période que l'addendum 134 : ce n'est pas un échantillon neuf. Un résultat positif
devra se confirmer sur des données postérieures, à la réactivation du site.

## R1. Question

Dans le domaine des actions, les actifs auxquels OMEGA donne la note la plus basse font-ils ensuite moins bien que ceux
auxquels il donne la note la plus haute, plus que le hasard ne le permet ?

## R2. Données

Export du serveur du 01/12/2026 (branche `dev/donnees-revue-tradebot`, archive sha256
`40c176330166a5167f576181974052a6e62dbed0d325ca5e208924c4af7758cf`) :
- les appréciations : `tradebot_v2_observations.readings.omega_directions`, du 01/10 au 01/12/2026 ;
- les clôtures : `series_archive`, source `prices:yfinance`, ajustées (`inertia.closes_from_rows`) ;
- le domaine de chaque actif : le registre exporté (`omega_bulletin.domain_of`). Un actif absent du registre n'a pas de
  domaine établi : il est écarté (règle 8).

## R3. La note d'OMEGA

- **Lecture principale** : la direction « intelligence » (chaînes causales, événements, filières ; entrée du moteur v2),
  archivée depuis le 01/10 (décision de l'auteur). La direction complète (sens du v1, orientation de marché comprise,
  archivée depuis le 21/10) est publiée en variante, sans critère.
- Note signée : + force si OMEGA annonce la hausse, − force s'il annonce la baisse, plafonnée à 1 (comme
  `engine_v2.omega_value`).
- **Appréciation sans sens net : note 0** (décision de l'auteur) : OMEGA a regardé l'actif sans y voir de direction,
  il le place entre les actifs qu'il voit baisser et ceux qu'il voit monter. Remarque de l'auteur : un 0 peut tenir à la
  nature de l'action (croissance lente et régulière, comme Air Liquide) plutôt qu'à une absence d'effet. Vérification
  publiée à titre descriptif : le même classement restreint aux actifs dotés d'un sens.
- Actif hors du graphe d'OMEGA : absent. Publication périmée ou absente (état du rejeu, `v2_inputs.omega_status`) : le
  scan ne compte pas.

## R4. Coupes et fenêtres

- Une coupe par jour : le premier scan du jour (UTC) dont la publication d'OMEGA est fraîche.
- Pour chaque actif de la coupe : entrée à la clôture de la première séance qui suit le jour du scan, sortie **h
  séances** plus tard, dans le calendrier de cet actif (la règle du bulletin d'OMEGA). Une fenêtre qui dépasse la
  dernière clôture de l'export ne compte pas.
- **Horizon aligné sur la vitesse de propagation** (proposition de l'auteur : les effets d'un choc se propagent à des
  vitesses différentes, en partie prévisibles par le système). h suit la couche de l'appréciation d'OMEGA, c'est-à-dire
  la distance du choc dans le graphe : rapide (1 saut) **3 séances**, moyenne (2 sauts) **5**, lente (3 sauts) **10**.
  Une appréciation sans sens n'a pas de distance : h suit alors la couche de l'actif dans le registre (moyenne à
  défaut). 2 séances pour la couche rapide, évoquées par l'auteur, ne sont pas retenues : aucune mesure ne les fonde
  avant le calcul.
- Des rendements à 3 et à 10 séances ne se comparent pas tels quels : chacun est rapporté à la volatilité propre de
  l'actif, r / (σ·√h) (règle du rythme du moteur v2), σ étant l'écart robuste (`inertia.robust_sigma`) des rendements
  logarithmiques quotidiens des 60 séances qui précèdent l'entrée (au moins 40, sinon l'actif ne compte pas ce jour-là).
- Variantes descriptives, sans critère : horizon uniforme de 3, 5 et 10 séances pour tous les actifs.
- Les fenêtres de deux jours voisins se recouvrent : le test (R6) en tient compte.

## R5. Domaine et actifs

- Domaine principal : les actions (environ 69 actifs avec des clôtures). Les indices de volatilité (`^VIX`,
  `engine_v2.VOLATILITY_ASSETS`) en sont retirés : ils montent quand les actions baissent.
- Les matières premières (7 actifs) sont publiées à titre descriptif ; les devises et les cryptos (un actif chacune) ne
  se classent pas.
- Une coupe n'entre que si elle a au moins 10 actifs avec une note et une fenêtre, et au moins deux notes distinctes.

## R6. Statistique et test

- Par coupe : la corrélation de rang (Spearman, rangs moyens en cas d'égalité) entre la note et le rendement rapporté
  à la volatilité (« IC »). **Statistique principale** : la moyenne des IC des coupes, horizons alignés (R4).
- Traduction économique : acheter le tiers le mieux noté et vendre le tiers le moins bien noté (rangs moyens : un groupe
  d'égalité va entier du côté de son rang moyen), à montants égaux, chaque position tenue sur son horizon ; écart =
  rendement simple moyen du tiers acheté − celui du tiers vendu ; moyenne des coupes, brute puis nette des coûts du
  modèle c1 (`config.COST_MODEL` : frais et glissement aux deux jambes de chaque côté, emprunt du côté vendeur sur les
  jours calendaires détenus, h × 7/5).
- Test : permutation des étiquettes d'actifs à l'intérieur du domaine, **la même pour toute la période** (la note de
  l'actif A, chaque jour, devient celle d'un autre actif B tiré au hasard), 5 000 tirages, graine 20261201. Cette
  permutation garde la persistance des notes et le recouvrement des fenêtres : elle ne compte pas soixante jours d'une
  même note comme soixante preuves. p = part des tirages dont l'IC moyen est au moins celui observé (unilatéral).
- **Critère** (décision de l'auteur) : p < 0,05 ET écart net moyen positif.

## R7. Strates (descriptives, sans critère)

- Par nature de la source principale d'OMEGA (pays, secteur, approvisionnement, substitution, orientation…) : IC
  moyen restreint aux actifs de cette nature, quand la coupe en compte au moins 10.
- Depuis le 15/11, avec les explications archivées (addendum 110) : lecture des composantes (pays, secteur) des
  actifs les mieux et les moins bien notés, pour comprendre, pas pour tester.

## R8. Puissance

Avec environ 69 actifs et une note qui change lentement, l'échantillon effectif se rapproche du nombre d'actifs plutôt
que du nombre de jours × actifs. Seul un classement nettement informatif (IC moyen de l'ordre de 0,1) a de bonnes
chances d'être vu ; les bons signaux de marché ont souvent un IC de 0,02 à 0,05. Un résultat négatif voudra dire « pas
d'information forte sur cette période », pas « aucune information ».

## R9. Conséquences

- Critère atteint : la revue construit un Trade-Bot neutre au marché sur le classement d'OMEGA (achat des mieux notés,
  vente des moins bien notés du même domaine), à valider ensuite sur des données postérieures à celles-ci.
- Critère non atteint : la revue porte d'abord sur la façon dont OMEGA calcule l'exposition d'un actif (chemins du
  graphe, natures de source) avant tout pari.
- Dans les deux cas, rien ne change en production ; toute décision est datée dans l'archive des observations.

## Correction avant calcul (01/12/2026, 23:13 UTC, aucun résultat calculé)

R3 se trompe sur l'archive : jusqu'à la v2.3 (21/10/2026), le champ archivé `assets` portait la direction complète, et
non la direction « intelligence » (`v2_inputs.omega_directions_reading` : une publication sans partie « intelligence »
donne la direction complète aux deux champs). La direction « intelligence » n'existe séparément que dans les scans qui
portent aussi `assets_full`, le premier le 22/10/2026 à 00:00:56 (heure de Paris) : 1 913 scans sur 2 823.

Règle corrigée : une coupe n'est retenue pour la lecture principale (et pour la variante complète) que si son scan porte
`assets_full` ; l'étude commence donc le 22/10/2026, pour les deux lectures. Le reste du protocole est inchangé. La même
erreur touche la ligne « OMEGA intelligence » de la commande de l'addendum 134, qui mêlait les deux directions avant le
22/10 : elle est relevée sous l'addendum 135.

## R10. Calcul

Module pur `Flask/modules/tradebot/relative_ranking_study.py` (coupes, fenêtres, IC, écart, permutation), testé sur des
doublures dont le résultat se calcule à la main, puis lancé sur l'export. Les doublures prouvent la logique, pas les
données.
