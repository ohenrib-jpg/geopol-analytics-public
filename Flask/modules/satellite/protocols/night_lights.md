# Lumières nocturnes : indicateur exploratoire de coupures de courant

Protocole proposé le 09/12/2026 (audit satellite, feuille de route 4.3 ; décision Q7 de l'auteur du 08/12/2026 : ouvrir
l'étude, protocole fixé avant tout calcul). **Aucune valeur de radiance n'a été lue ni calculée à sa rédaction.** Il ne
devient le protocole de l'étude qu'une fois ses choix (N9) validés par l'auteur ; ce qui sera calculé ensuite le sera
selon ce texte, sans le modifier. Les résultats s'ajouteront à l'audit satellite, en addendum.

Ce qui a été lu avant d'écrire, sans aucune valeur de radiance : la documentation de NASA Black Marble (guide de
l'utilisateur, version 1.3 de septembre 2022, tableaux 4, 6, 7 et 8), les fiches des produits au catalogue Earthdata,
l'annonce du produit NOAA-21 en temps quasi réel (septembre 2026), et la configuration du système (pays de l'indice de
conflit, théâtres d'OMEGA).

## Origine

La bande jour/nuit de VIIRS voit les lumières artificielles la nuit. Une coupure de courant étendue, une ville vidée
par la guerre ou un réseau détruit se voient comme une baisse de radiance. Le panneau affiche ces lumières en image
(couche GIBS de NOAA-20, mosaïque Black Marble) ; aucune valeur n'en est tirée, et la couche GIBS ne se lit pas en
valeurs (ses couleurs ne sont pas toutes dans sa table, audit § 32). L'étude teste un indicateur chiffré, et rien
d'autre : il n'entre ni dans OMEGA ni dans le Trade-Bot avant validation de ses résultats par l'auteur (N8).

Deux pièges connus, que le protocole traite d'avance :
- **une zone sombre n'est pas à elle seule une coupure** : nuages, neige, Lune, angle de visée et bruit du capteur
  font varier la radiance (la description de la couche du panneau le dit déjà) ;
- **une valeur comblée n'est pas une mesure** : Black Marble publie une couche « comblée » qui remplace un jour manquant
  par une valeur plus ancienne. Elle n'est jamais lue (règle 1 de REGLES_DU_PROJET.md).

## N1. Question

Sur les zones issues de la configuration du système, une baisse de la radiance nocturne des surfaces éclairées, au-delà
de la variabilité ordinaire de la zone et en tenant les nuits mal observées pour de l'ignorance, coïncide-t-elle avec
les coupures de courant documentées (N6) ? Et à quel taux de fausses alertes, sur les nuits sans coupure connue ?

Lecture secondaire, publiée hors règle : la baisse durable (médiane glissante de 30 nuits) sur les mêmes zones, pour les
effondrements d'activité (villes vidées, réseaux détruits).

## N2. Données

- **Produit** : NASA Black Marble VJ146A2 (NOAA-20, collection 2), « Gap-Filled Lunar BRDF-Adjusted Nighttime Lights
  Daily », grille de 15 secondes d'arc (environ 500 m à l'équateur), tuiles de 10° × 10°, depuis le 19/01/2018 ;
  corrigé de l'atmosphère et du clair de lune (modèle de réflectance de la surface sous la Lune). Accès : LAADS DAAC,
  avec un compte Earthdata gratuit (jeton gardé sur le serveur, jamais dans le dépôt). Données ouvertes de la NASA, à
  citer.
- **Couches lues** : `DNB_BRDF-Corrected_NTL` (radiance, nW·cm⁻²·sr⁻¹, facteur 0,1, valeur manquante 65 535),
  `Mandatory_Quality_Flag`, `Snow_Flag`, `QF_Cloud_Mask`, `DNB_Lunar_Irradiance`.
- **Couche jamais lue** : `Gap_Filled_DNB_BRDF-Corrected_NTL` (valeur ancienne mise à la place d'une absence).
- **NOAA-21** : VJ246A2 (et sa version en temps quasi réel VJ246A2_NRT, publiée en septembre 2026). Série distincte de
  NOAA-20, jamais fusionnée avec elle : une moyenne de radiances de deux instruments mêlerait leurs écarts
  d'étalonnage. La série thermique d'OMEGA, elle, additionne les comptes de détections des deux satellites, produits par
  le même algorithme de FIRMS (décision Q1b du 09/12/2026) : elle ne moyenne aucune radiance. Lue selon les mêmes
  règles, publiée à part.
- **Avant toute collecte, sans lire de radiance** : relever pour chaque produit la date de la dernière journée publiée
  et le délai de publication (liste des fichiers de LAADS), et l'existence des tuiles des zones. Un produit au délai de
  plusieurs semaines sert la lecture rétrospective, pas l'alerte ; c'est dit avec l'indicateur.
- **Aucun repli** : un produit injoignable rend l'indicateur absent, avec sa raison ; jamais une autre source à sa place.
- **Volume** : seuls les agrégats de zone (N5) sont gardés ; les tuiles sont lues puis jetées.

## N3. Zones

- **Origine** : la configuration du système, pas une liste de l'étude (règle de l'auteur du 29/10/2026) : les pays
  configurés de l'indice de conflit (`Flask/modules/investo_meter/conflict_index.py`, `ACLED_NAMES`), et les pays des
  théâtres d'OMEGA (`Flask/lib/omega_zones.py`, `THEATRES`) à la date de la lecture ; la liste lue est publiée avec
  chaque lecture.
- **Emprise d'un pays** : ses frontières selon une référence statique millésimée, choisie à la validation (N9, C1).
- **Surfaces éclairées** (masque) : pixels du pays dont la radiance médiane de l'année de référence (N4) est d'au moins
  0,5 nW·cm⁻²·sr⁻¹ (seuil de bruit des composites mensuels et annuels de la NASA) et marqués « lumières persistantes »
  (`Mandatory_Quality_Flag` = 0) sur au moins la moitié de leurs nuits valides de cette année. Un pixel qui a moins de
  60 nuits valides dans l'année de référence est hors du masque.
- **Lieux** : la lecture par pays est la seule de la règle. Une lecture par lieu (ville, port, détroit) demanderait des
  emprises que la configuration ne fixe pas encore : elle n'entre pas ici.

## N4. Observation valide, ignorance

- **Pixel-nuit valide** : radiance présente (≠ 65 535) ; `QF_Cloud_Mask`, bits 6-7 = 00 (« Confident Clear ») ;
  `Snow_Flag` = 0 ; `Mandatory_Quality_Flag` = 0 ou 2. Le drapeau 1 (« lumières éphémères » : feux, torchères, bateaux)
  est exclu, ce n'est pas l'électricité d'une ville. Le drapeau 2 (« valeur aberrante, nuage possible ») est gardé : une
  coupure peut être classée aberrante par l'algorithme ; la part des pixels à 2 est publiée avec chaque zone-nuit.
- **Ignorance** : un pixel du masque sans observation valide (nuage, neige, absence, drapeau 255) n'est ni sombre ni
  éclairé ; il élargit l'intervalle (N5), il n'est jamais remplacé par une valeur.
- **Lune** : le produit corrige le clair de lune ; l'audit demande en outre de la traiter comme de l'ignorance. Une
  zone-nuit est marquée « Lune » quand la Lune est au-dessus de l'horizon au passage du satellite (vers 1 h 30, heure
  solaire locale, au centre de la zone) et éclairée à 50 % ou plus ; calcul astronomique, indépendant des radiances. Les
  zones-nuits « Lune » sont publiées et exclues de la lecture décisive (N7), incluses dans une lecture de sensibilité.
- **Année de référence** : l'année civile qui précède la nuit lue (nuits de 2020 lues contre 2019) ; les nuits de 2018
  ne sont pas lues (série commencée le 19/01/2018).

## N5. Indicateur

Pour la zone Z et la nuit d, avec B_p la radiance médiane du pixel p dans l'année de référence, sur ses nuits valides :

- borne basse  L(Z,d) = Σ_valides r_p / Σ_masque B_p  (pixels sans observation tenus pour éteints) ;
- borne haute  H(Z,d) = (Σ_valides r_p + Σ_non valides B_p) / Σ_masque B_p  (tenus pour ordinaires) ;
- couverture   c(Z,d) = Σ_valides B_p / Σ_masque B_p ; largeur H − L = 1 − c : c'est l'ignorance.

Une zone-nuit est **lisible** si c ≥ 0,5 ; sinon elle est publiée « non lisible » avec sa couverture, sans valeur.
Le rapport est un intervalle, publié comme tel (règle 7), jamais ramené à un nombre.

**Signal de baisse** : la borne haute H(Z,d) est sous le 5e centile des rapports de la zone pendant l'année de
référence, calculés sur ses nuits de couverture ≥ 0,8 et hors « Lune » (au moins 30 de ces nuits, sinon la zone-année
est « non lisible »). Même en tenant toutes les surfaces non vues pour ordinaires, la zone est plus sombre que 95 % de
ses nuits de l'année précédente.

Lecture secondaire (hors règle) : médiane glissante sur 30 nuits des bornes L et H des nuits lisibles, publiée avec le
nombre de nuits lisibles de la fenêtre.

## N6. Registre des coupures

- **Coupure inscrite** : une coupure de courant qui touche au moins un million de personnes ou la majeure partie d'un
  pays de N3, et couvre l'heure du passage (environ 1 h 30, heure solaire locale), selon une déclaration du
  gestionnaire du réseau ou du gouvernement, ou deux sources de presse indépendantes. Une ligne : pays (ISO 3166-1),
  début et fin (UTC, au jour si l'heure n'est pas établie), étendue, sources datées, date d'inscription.
- **Registre rétrospectif** : coupures du 01/01/2019 au jour de la clôture, dans les pays de N3. Il est constitué et
  fermé (commit daté) **avant tout calcul de l'indicateur** ; aucune ligne n'y est ajoutée après. Sa revue est
  exhaustive, sur des sources fixées à la validation (N9, C6).
- **Registre prospectif** : coupures postérieures à la clôture, inscrites au fil de l'eau ou par revue mensuelle, comme
  le registre des chocs de l'étude des guerres (W2e) ; l'inscription est un commit, sa date est prouvée, et le nombre
  d'inscriptions faites après le calcul de leurs nuits est publié.
- Les deux registres sont lus séparément ; le rétrospectif décide, le prospectif confirme.

## N7. Règle

- **Nuits d'une coupure** : les nuits dont le passage tombe entre le début et la fin de la coupure. Coupure **détectée**
  : signal (N5) sur au moins une de ses nuits lisibles hors « Lune ». Coupure **non lisible** : aucune de ses nuits
  n'est lisible hors « Lune » ; elle est comptée à part, ni détectée ni manquée.
- **Fausse alerte** : signal sur une nuit lisible hors « Lune » d'une zone sans coupure inscrite à moins de 30 jours.
- **Taux publiés** : part des coupures lisibles détectées, avec son intervalle (Wilson, 95 %) ; taux de fausses alertes
  par zone et toutes zones ; nombre de coupures non lisibles.
- **Réussite** (seuils fixés à la validation, N9, C7) : part des coupures lisibles détectées d'au moins 70 %, et taux de
  fausses alertes d'au plus 5 % (le 5e centile en donne environ 5 % si l'année de référence ressemble à l'année lue).
  Lecture décisive quand au moins 10 coupures lisibles du registre rétrospectif sont lues ; pas avant.

## N8. Usage

- Réussite : proposition à l'auteur d'afficher l'indicateur dans le panneau (intervalle, couverture, mention
  « exploratoire »), et rien d'autre. Toute entrée dans OMEGA ou dans le Trade-Bot serait une décision à part, avec son
  propre protocole, datée dans la table des dates de bascule de l'audit et appliquée aux deux moteurs.
- Échec : rien n'est affiché ; les résultats sont publiés.
- En aucun cas une zone sombre n'est donnée pour une coupure sans le dire indicateur exploratoire, avec sa couverture.

## N9. Choix à valider par l'auteur avant tout calcul

Proposés à l'écriture, sans aucune valeur lue ; chacun peut être changé à la validation, pas après.
1. **C1, frontières** : référence statique millésimée (Natural Earth 1:10 m, ou geoBoundaries), à télécharger et dater.
2. **C2, nuages** : « Confident Clear » seul (proposé), ou aussi « Probably Clear » (plus de nuits lisibles, plus de
   bruit).
3. **C3, drapeau 2** : gardé (proposé, une coupure peut y tomber), ou exclu.
4. **C4, Lune** : seuil d'éclairement de 50 % et Lune au-dessus de l'horizon ; ou exclusion de toute nuit de Lune
   levée.
5. **C5, couverture et centile** : lisible à c ≥ 0,5 ; signal sous le 5e centile ; référence sur les nuits à c ≥ 0,8.
6. **C6, sources du registre** : gestionnaires de réseau et gouvernements ; presse : deux sources indépendantes, parmi
   des agences à fixer (AFP, Reuters, AP, agences nationales).
7. **C7, réussite** : 70 % des coupures lisibles détectées, au plus 5 % de fausses alertes, 10 coupures au moins.
8. **C8, NOAA-21** : série lue à part (proposé), ou différée.

## Limites connues avant tout calcul

- **Angle de visée** : la NASA signale un fort effet angulaire sur la radiance des villes (plus forte au nadir) ;
  VJ146A2 ne porte pas l'angle de visée (VJ146A1 le porte). Le centile de l'année de référence mêle tous les angles :
  le signal en est plus prudent, la détection moins sensible. Une correction par l'angle demanderait un autre
  protocole.
- **Heure du passage** : vers 1 h 30, heure solaire locale. Une coupure de jour, rétablie avant la nuit, n'est pas vue.
- **Saisons** : neige (exclue), feuillage, fêtes et ramadan font varier la radiance ; l'année de référence entière les
  contient, sans les corriger.
- **Délai** : celui du produit standard est à relever (N2) ; le produit en temps quasi réel de NOAA-21 est plus rapide,
  et moins corrigé.
- **Aurores** : elles éclairent, elles n'assombrissent pas ; elles ne créent pas de faux signal de baisse, mais
  peuvent masquer une coupure aux hautes latitudes.

## Sources

- NASA Black Marble, guide de l'utilisateur v1.3 (septembre 2022), tableaux 4, 6, 7, 8 :
  https://ladsweb.modaps.eosdis.nasa.gov/api/v2/content/archives/Document%20Archive/Science%20Data%20Product%20Documentation/VIIRS_Black_Marble_UG_v1.3_Sep_2022.pdf
  (guide de la collection 2.0, mai 2025 : https://www.earthdata.nasa.gov/s3fs-public/2025-05/BlackMarbleUserGuide_Collection2.0.pdf,
  non lu : accès refusé au téléchargement le 09/12/2026 ; à lire avant validation, ses tableaux 9 et 10 décrivant les
  mêmes drapeaux)
- VJ146A2 : https://ladsweb.modaps.eosdis.nasa.gov/missions-and-measurements/products/VJ146A2 ;
  https://www.earthdata.nasa.gov/data/catalog/laads-vj146a2-2
- VJ246A2 et VJ246A2_NRT : https://www.earthdata.nasa.gov/data/catalog/laads-vj246a2-2 ;
  https://www.earthdata.nasa.gov/data/alerts-outages/noaa-21-viirs-nrt-nighttime-lights-product-released
