# Occupation des ports mesurée sur le radar NISAR (bande L)

Protocole proposé le 09/12/2026 (audit satellite, piste « Ports » ; décision Q20 de l'auteur du même jour : « la
solution la plus précise », une mesure sur les fichiers NISAR plutôt que le seul affichage). **Aucune valeur de
rétrodiffusion n'a été lue ni calculée à sa rédaction.**

Il devient le protocole de l'étude à deux conditions :
- l'étape P0 est faite (structure d'un fichier réel, sans aucune occupation calculée) ;
- ses choix (P10) sont validés par l'auteur.

Ce qui est calculé ensuite l'est selon ce texte, sans le modifier ; les résultats s'ajoutent à l'audit, en addendum.

Lu avant d'écrire, sans aucune valeur de rétrodiffusion :
- le moteur des ports (`Flask/modules/satellite/port_engine.py`, méthode « postes réels ») ;
- le relevé des passages NISAR sur les 19 ports (audit, § 37.1, catalogue public d'ASF) ;
- le guide des données NISAR d'ASF : format HDF5, produit GCOV, projections, accès ;
- la description de la couche NISAR de la NASA (Worldview).

## Origine

Le moteur mesure l'occupation des postes à quai sur le radar de Sentinel-1 :
- bande C, polarisation VV, pixels de 10 m, lu par l'API Process de Copernicus ;
- un navire est une composante brillante d'au moins 6 dB au-dessus de la médiane de l'eau, dans la bande de 20 à 80 m
  qui longe les quais.

Shanghai et Ningbo n'ont qu'un passage de Sentinel-1 tous les 12 jours, Singapour et Durban deux. NISAR y ajoute 1,9 à
2,7 passages, sur d'autres traces et à d'autres heures (§ 37.1). L'étude teste si NISAR mesure la même chose ; rien
d'autre.

Trois pièges connus, que le protocole traite d'avance :
- **La bande L n'est pas la bande C.** Le contraste entre un navire et l'eau, le chatoiement (speckle) et l'écho des
  murs de quai y diffèrent : le seuil de 6 dB du moteur ne se transpose pas sans étalonnage (P6).
- **La résolution est deux fois plus grossière.** Un pixel GCOV fait 20 m pour une bande passante de 20 MHz, 10 m pour
  40 MHz et 80 m pour 5 MHz (guide d'ASF). À 20 m, la bande des postes (20 à 80 m) ne fait que trois pixels de large, et
  un petit navire n'en couvre qu'un ou deux.
- **La géométrie change d'un passage à l'autre.** Selon la trace, ascendante ou descendante, les murs de quai et les
  grues ne renvoient pas le même écho. Chaque mesure porte sa trace.

## P0. Lecture d'un fichier réel, avant tout calcul

Sur un produit GCOV par port, ou à défaut sur les ports de Shanghai, Singapour, Durban et Rotterdam, relever sans
calculer aucune occupation :
- les chemins et les noms des jeux de données : couches `HHHH` et `HVHV` de `frequencyA`, coordonnées, projection,
  `mask`, `numberOfLooks`, `rtcGammaToSigmaFactor` ;
- l'espacement des pixels, la projection (EPSG), la valeur de remplissage et la signification du masque ;
- le découpage du fichier en blocs, et le nombre d'octets lus pour extraire l'emprise d'un port ;
- pour les trois ports témoins (P6), le nombre de visites « à quai » de Global Fishing Watch qui couvrent l'heure de
  chaque passage de la période d'étalonnage (des comptes de navires, aucune rétrodiffusion).

Le relevé est consigné dans l'audit. Si un nom, une unité ou une convention diffère de ce qu'écrit P2, P2 est corrigé
avant P1 ; la correction est datée.

## P1. Question

Sur les ports du moteur, la part des postes réels couverte par des navires, mesurée sur NISAR, s'accorde-t-elle :
- avec celle de Sentinel-1, quand les deux passent à moins de C6 heures d'intervalle ;
- avec les navires à quai déclarés par l'AIS (visites au port de Global Fishing Watch) ?

Si oui, NISAR donne des mesures de plus, publiées à part (P5). Sinon, NISAR reste une image à regarder.

## P2. Données

- **Produit** : NISAR L2 GCOV validé (`NISAR_L2_GCOV_V1`), rétrodiffusion corrigée du relief (gamma-0), en puissance
  linéaire, flottants de 32 bits. Les produits provisoires et « beta » sont exclus (C8).
- **Couches lues** : `frequencyA` seulement, `HHHH` (polarisation directe) et `HVHV` (croisée) ; `mask` ;
  `numberOfLooks` ; `rtcGammaToSigmaFactor`, pour publier aussi la valeur en sigma-0. Les produits observés sur les
  ports sont en double polarisation HH et HV (§ 37.1).
- **Relevé de P0 (09/12/2026, quatre produits validés)** : groupe `/science/LSAR/GCOV/grids/frequencyA` ; couches de
  512 × 512 compressées (gzip) ; `HHHH` et `HVHV` en float32 ; `mask` en uint8, numéro de la sous-fauchée des
  échantillons valides ; `inputDataExceptionMask` en uint16, codes d'anomalie des données d'entrée (0 : aucune),
  couche non prévue ici ; `numberOfLooks` fractionnaire ; `xCoordinates` et `yCoordinates` en mètres, `projection`
  (code EPSG), `numberOfSubSwaths`. Espacement de 20 m (Shanghai, Rotterdam) ou de 10 m (Singapour, Durban) ;
  fichiers de 1,2 à 5,9 Go.
- **Conventions relevées en P0 (09/12/2026, attributs du produit de Rotterdam)** :
  - `mask` : numéro de la sous-fauchée (1 à `numberOfSubSwaths`) d'un échantillon valide ; 0, échantillon partiellement
    focalisé ou invalide ; 255, hors de l'acquisition (`_FillValue`) ;
  - `inputDataExceptionMask` : les bits inférieurs à 256 portent les codes d'anomalie (0 : aucune ; 2 : glissement
    d'échantillons), les bits 256 (HH) et 512 (HV) sont allumés quand la polarisation est entièrement focalisée ;
    65535, remplissage ;
  - `HHHH`, `HVHV`, `numberOfLooks` : `NaN` pour une valeur absente (`_FillValue`) ;
  - `numberOfLooks` va de presque 0 aux bords à environ 17 ; moyenne de 9,2 sur ce produit à 20 m.
- **Grille** : la projection UTM du produit (WGS 84) et son espacement, lus dans le fichier et publiés avec chaque
  mesure.
- **Accès** :
  - les passages, sur le catalogue public d'ASF ;
  - la lecture, sur le fichier hébergé par la NASA, avec le jeton Earthdata du serveur (`EARTHDATA_TOKEN`), par
    requêtes partielles sur la seule emprise du port, jamais le fichier entier (1,2 Go).
- **Dépendance nouvelle** : `h5py`, la bibliothèque HDF5 de Python. Le reste existe déjà : `requests` pour les requêtes
  partielles, `numpy` et `scipy` comme le moteur. `pyproj` n'est pas installé sur le serveur (relevé du 09/12/2026) :
  la conversion en UTM est écrite dans le code (série de Snyder), à moins d'un millimètre de `pyproj` sur les emprises
  des ports.
- **Aucun repli** : un fichier illisible, un jeton refusé (HTTP 401, le jeton expire au bout de 60 jours) ou une emprise
  hors de la trace rendent la mesure absente, avec sa raison ; jamais une autre source à sa place.

## P3. Ports, emprises et masques

- **Ports** : ceux du moteur (`STRATEGIC_PORTS`), avec leurs emprises. Aucune liste propre à l'étude.
- **Masques** : ceux du moteur, tirés de Sentinel-2 sur 60 jours (bassin, eau permanente, postes réels), reprojetés sur
  la grille du produit NISAR au plus proche voisin. Aucun masque n'est refait sur NISAR.
- **Postes réels** : à 20 m, la bande de 20 à 80 m le long des quais devient les pixels à 1 à 4 pixels du bord, le
  premier écarté comme dans le moteur (C5).

## P4. Mesure d'un passage

1. Extraire `HHHH` et `HVHV` sur l'emprise, avec une marge de 200 m.
2. Garder les seuls pixels valides (conventions de P2, relevées en P0) : `mask` entre 1 et `numberOfSubSwaths` ;
   `inputDataExceptionMask` différent de 65535, sans code d'anomalie (bits inférieurs à 256 à zéro), bits 256 (HH) et
   512 (HV) allumés ; `HHHH` et `HVHV` finis et strictement positifs. Comme dans le moteur, la part observable de
   l'eau analysée doit atteindre 50 %, et au moins un poste réel être observé, sinon la mesure est absente avec sa
   raison (`insufficient_view`), pour tous les seuils.
3. Filtrer le chatoiement (C2) : aucun filtre si la médiane de `numberOfLooks` sur les postes réels valides dépasse 4,
   sinon le filtre de Lee du moteur ; la médiane et le choix sont publiés avec la mesure.
4. Prendre pour référence la médiane de `HHHH`, en dB, sur l'eau permanente de l'emprise.
5. Marquer navire un pixel de `HHHH` d'au moins T dB au-dessus de cette référence (T fixé par P6, C3).
6. Garder les composantes d'au moins C4 pixels.
7. Calculer l'occupation : la part des pixels de postes réels couverts par une composante, comme dans le moteur. Les
   navires plus au large sont comptés à part, « en rade ».

## P5. Ce qui est publié

Pour chaque port et chaque passage :
- l'occupation et le nombre de composantes ;
- la date et l'heure du passage, la trace (sens, orbite, cadre), l'espacement des pixels ;
- le seuil T, la référence de l'eau, la part observable ;
- la classe « mesurée, méthode en validation ».

La série est distincte de celle de Sentinel-1 : elles ne sont jamais moyennées. Elle n'entre ni dans l'indice
portuaire, ni dans la tension du fret, ni dans l'Oracle, ni dans le Trade-Bot avant la validation de P7 et une décision
de l'auteur (P8).

## P6. Étalonnage du seuil, avant toute comparaison

Étalonnage prospectif (décision Q23 de l'auteur, 09/12/2026), après les essais de P0 sur les références possibles
(audit, § 37.8) : les visites au port de Global Fishing Watch ne donnent pas les navires présents aux postes d'un
terminal, et les relevés Sentinel-1 du code en service ne datent pas le passage radar qu'ils mesurent.

- **Ports témoins**, où Sentinel-1 passe tous les un à trois jours et où AISStream reçoit : Rotterdam, Anvers,
  Hambourg (C3).
- **Période** : à partir du déploiement du code de la mesure, jusqu'à 20 paires (ci-dessous) sur les trois ports
  témoins ; au rythme relevé du 02/11 au 30/11, environ un mois.
- **Référence principale** : l'occupation des postes réels mesurée par le moteur sur Sentinel-1, avec l'heure de son
  passage radar, que l'historique des ports date depuis S6. Une paire réunit un passage NISAR validé et le passage
  Sentinel-1 le plus proche, à moins de C6 heures (12 h).
- **Contrôle indépendant** : les navires amarrés d'AISStream (`moored`) du relevé le plus proche du passage NISAR, à
  15 minutes près (historique de S30). Publié à côté, il ne choisit pas le seuil.
- **Mesure de chaque passage** : l'occupation est calculée pour chaque seuil de la grille, de 3 à 12 dB par pas de
  0,5 dB, et gardée ; aucune n'est publiée comme valeur tant que le seuil n'est pas fixé.
- **Seuil retenu** : celui de la grille dont l'écart absolu médian à l'occupation Sentinel-1 des paires est le plus
  faible ; à égalité, le plus élevé (moins de fausses détections). Il est fixé une fois pour toutes à la vingtième paire
  et publié, avec la liste des paires.
- **Ce qui est lu pour l'étalonnage** : les seuls passages des ports témoins pendant la période. Les passages des autres
  ports sont mesurés et gardés, mais aucune comparaison n'est faite avant que le seuil soit fixé.
- **Ce que dit le résultat** : l'étude dira si NISAR reproduit l'occupation de Sentinel-1, pas si l'une ou l'autre
  mesure juste (essai du 02/11/2026 : écarts de ± 30 points entre le radar et l'optique au même port).

## P7. Validation

Sur les passages validés postérieurs à la fixation du seuil, aux 19 ports (ports témoins compris), et sur les passages
des autres ports mesurés pendant l'étalonnage :
- **NISAR face à Sentinel-1**, sur les paires de passages à moins de C6 heures d'intervalle : écart absolu moyen des
  occupations et corrélation de rang, avec leurs intervalles de confiance (bootstrap).
- **NISAR face à l'AIS** : écart entre composantes et navires amarrés d'AISStream (`moored`) du relevé le plus proche,
  à 15 minutes près, là où AISStream reçoit.
- **Réussite (C7)** : au moins 20 paires, un écart absolu moyen de 10 points ou moins, une corrélation de rang de 0,6
  ou plus, et la borne basse de l'intervalle au-dessus de 0,3. Sinon, échec ; il est publié tel quel.

## P8. Usage

- **En cas de réussite** : l'occupation NISAR est publiée à côté de celle de Sentinel-1, datée, dans les ports du
  panneau et du Quant-Lab. Son entrée dans un indice ou dans le Trade-Bot est une autre décision de l'auteur, avec sa
  ligne de bascule.
- **En cas d'échec** : NISAR reste une couche à regarder. Le résultat et ses raisons s'ajoutent à l'audit.

## P9. Limites connues

- Interruptions de la mission : jusqu'à 23 jours sans passage selon le port (§ 37.1).
- Délai de publication : 2 à 3 jours en médiane, 5,5 à Los Angeles.
- Un port hors de la trace d'un passage n'a pas de mesure ce jour-là ; c'est une absence, pas un port vide.
- L'AIS n'est pas une vérité complète : un navire peut couper son transpondeur à quai. L'étalonnage le compte comme une
  source d'erreur, pas comme une vérité.

## P10. Choix à valider par l'auteur

| # | Choix | Proposition |
|---|---|---|
| C1 | Polarisation de la détection | `HHHH` (écho le plus fort d'un navire), `HVHV` publiée à côté |
| C2 | Filtre du chatoiement | aucun si la médiane de `numberOfLooks` sur les postes réels valides dépasse 4 (le produit est déjà moyenné), sinon le filtre de Lee du moteur ; précisé le 09/12/2026 après P0 (statistique choisie par l'auteur : la médiane) |
| C3 | Ports témoins, période et référence de l'étalonnage | Rotterdam, Anvers, Hambourg ; prospectif, du déploiement à 20 paires (Q23) ; occupation Sentinel-1 datée, AIS en contrôle. Choix successifs : 01/07-30/09 (aucun produit validé), 21/10-15/11 avec Global Fishing Watch (Q22, référence écartée en P0) |
| C4 | Taille minimale d'un navire | 2 pixels à 20 m (800 m²), 8 à 10 m |
| C5 | Bande des postes à 20 m | pixels 2 à 4 depuis le bord, le premier écarté (écho des murs de quai) |
| C6 | Fenêtre d'appariement avec Sentinel-1 | 12 heures |
| C7 | Critères de réussite | P7 : 20 paires, écart moyen ≤ 10 points, corrélation de rang ≥ 0,6, borne basse > 0,3 |
| C8 | Produits admis | validés seulement (`NISAR_L2_GCOV_V1`) |

## Décisions et constats datés

- **09/12/2026, l'auteur valide les choix C1 à C8** et fait faire P0 sur le serveur, avec `h5py` installé (script
  `Flask/modules/satellite/nisar_p0.py`).
- **09/12/2026, constat avant P0, sur le catalogue d'ASF seul** : les produits GCOV validés ne commencent qu'entre le
  21 et le 26/10/2026 (dès le 09/07 à Los Angeles) ; avant, les produits de ces ports sont provisoires ou d'urgence. Les
  ports témoins n'ont donc aucun produit validé sur la période d'étalonnage de C3 (01/07 au 30/09) : C3 et C8 ne
  tiennent pas ensemble. Décision attendue de l'auteur (Q22 de l'audit), avant tout calcul. P0 relève les références de
  Global Fishing Watch sur toute la période validée, ce qui laisse le choix ouvert.
- **09/12/2026, l'auteur précise C2** après P0 (nombre de vues fractionnaire, minimum sous 1, médiane de 4,6 à 9,2 sur
  quatre produits) : la statistique est la médiane de `numberOfLooks` sur les postes réels valides.
- **09/12/2026, essai technique de la mesure demandé par l'auteur**, sur le serveur, avant le déploiement : la mesure
  tourne sur le produit validé le plus récent de ports non témoins (Shanghai, Singapour), le rapport ne garde aucune
  occupation ni aucun compte de navires ; il relève la lecture, la validité, les vues, la référence de l'eau et le
  recalage des masques du moteur sur l'image (audit, § 37.9).
- **09/12/2026, l'auteur tranche Q23 : étalonnage prospectif**, après le second passage de P0 (audit, § 37.8) :
  références Sentinel-1 daté et AIS, à partir du déploiement ; P6 et P7 réécrits, Q22 remplacée.
- **09/12/2026, l'auteur tranche Q22 (option A)**, avant toute lecture de rétrodiffusion : étalonnage sur les passages
  validés des ports témoins du 21/10 au 15/11/2026, validation sur les passages suivants et sur les autres ports (P6,
  P7 et C3 réécrits en conséquence).

## Sources

- ASF, guide des données NISAR : [format HDF5](https://nisar-docs.asf.alaska.edu/data-format/),
  [produit GCOV](https://nisar-docs.asf.alaska.edu/gcov), [projections](https://nisar-docs.asf.alaska.edu/projections),
  [accès](https://nisar-docs.asf.alaska.edu/access-overview).
- NASA Worldview : [description de la couche NISAR](https://worldview.earthdata.nasa.gov/config/metadata/layers/nisar/NISAR_L2_Geocoded_Polarimetric_Covariance.html).
- Catalogue public d'ASF : [API de recherche](https://api.daac.asf.alaska.edu/services/search/param) (relevé du
  09/12/2026, audit § 37.1).
