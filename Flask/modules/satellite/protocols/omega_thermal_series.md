# Série thermique d'OMEGA : détections thermiques du monde en 24 heures

Protocole fixé le 09/12/2026, avant tout calcul de la série (audit satellite, feuille de route 0.2 b). Décision Q1b de
l'auteur, le même jour : **les deux satellites NOAA-20 et NOAA-21, emprise mondiale, départ le 09/12/2026**. Aucune
valeur de la série n'a été lue ni calculée à sa rédaction. Ce qui est calculé ensuite l'est selon ce texte, sans le
modifier. Un changement de source, d'emprise, de fenêtre ou de règle ouvre une autre série, sur décision datée de
l'auteur (T9).

Lu avant d'écrire, sans aucune valeur de la série :
- le code de la grille mondiale des feux (`Flask/modules/satellite/firms_grid.py`) et du service FIRMS
  (`services/firms_service.py`) ;
- la façon dont OMEGA juge une variation de comptage (`Flask/lib/omega_engine.py`, O0) ;
- les consignes de la NASA pour la fin de Suomi NPP (page LANCE et page FIRMS, sources en fin de texte) ;
- les comptes mondiaux FIRMS du 07/12/2026, relevés par l'audit (§ 7.3) pour choisir les sources, pas pour fixer un
  seuil : 39 006 détections pour NOAA-20 et 35 075 pour NOAA-21 en 24 h.

## Origine

OMEGA lisait `thermal_total` : les détections FIRMS de Suomi NPP acquises depuis le début du jour UTC sur une boîte
fixe (30° O – 50° E, 30° N – 70° N). Suomi NPP a cessé de livrer le 02/11/2026 à 13:00 UTC, selon FIRMS. Depuis la
PR S1, la série est absente, avec sa raison, et ses zéros écrits après l'arrêt sont marqués absents (décision Q1a). La
boîte fixe présupposait une aire d'étude, ce que le logiciel s'interdit (REGLES_DU_PROJET.md, outils et code existants, règle 3).

La nouvelle série ne prolonge pas l'ancienne. Elle porte une autre clé (`thermal_world_24h`). Aucune de ses valeurs
n'est comparée à une valeur de `thermal_total`, ni raccordée à elle.

## T1. Ce que mesure la série

Le nombre de détections de feux actifs et d'anomalies thermiques de VIIRS sur la Terre entière, pour les deux
satellites additionnés. Une détection compte si :
- elle a été acquise dans les 24 heures qui précèdent le calcul de la grille ;
- FIRMS l'avait déjà traitée à cet instant ;
- sa confiance est nominale ou élevée.

C'est un indicateur d'activité thermique mondiale. Ce n'est ni un nombre de feux, ni une surface brûlée, ni une
puissance.

## T2. Source

- **Produits** : FIRMS, VIIRS 375 m en temps quasi réel :
  - `VIIRS_NOAA20_NRT` (NOAA-20) ;
  - `VIIRS_NOAA21_NRT` (NOAA-21).
- **Choix** : les deux satellites. La NASA les désigne comme remplacement direct de Suomi NPP, à la même résolution
  de 375 m. Lire les deux rend la détection plus rapide.
- **Sentinel-3 SLSTR** n'entre pas dans la valeur : il sert de comparaison (T7).
- **Aucun repli** : un satellite en échec rend la valeur absente (T6). Jamais un autre satellite, MODIS ou SLSTR à sa
  place.

## T3. Emprise et fenêtre

- **Emprise** : le monde entier, `-180,-90,180,90`. Elle ne présuppose aucune aire d'étude.
- **Fenêtre** : les 24 heures glissantes qui finissent à l'instant du calcul de la grille, comptées sur l'heure
  d'acquisition (UTC), à la minute.
- **Latence** : les dernières heures de la fenêtre sont incomplètes, de l'ordre des trois heures du traitement en
  temps quasi réel. Ce déficit fait partie de la définition : il est le même à chaque relevé tant que FIRMS traite à
  son rythme ordinaire.
- **Pourquoi pas le jour UTC calendaire** de l'ancienne série : sa valeur repartait de zéro chaque nuit à minuit UTC et
  montait au fil du traitement. La variation d'un relevé à l'autre mesurait surtout l'avancement du traitement.

## T4. Lecture

- **Où** : dans la grille mondiale des feux de la carte stratégique. La clé Redis `map:firms:grid` est écrite toutes
  les 30 minutes par la tâche `fetch_firms_snapshot`. Aucune requête FIRMS de plus : la grille fait déjà ce calcul.
- **Valeur** : `by_satellite["NOAA-20"] + by_satellite["NOAA-21"]`, c'est-à-dire les détections retenues par satellite.
  Elles sont comptées avant le plafond de 6 000 cellules affichées, qui ne touche donc pas la valeur.
- **Définition épinglée** : la série compare la grille à sa propre définition, écrite dans le collecteur d'OMEGA. Elle
  ne la lit pas dans le code de la grille, pour qu'une modification de la grille ne change jamais la série en silence.
  Une grille calculée autrement donne une valeur absente (T6). La définition porte sur :
  - les sources (`VIIRS_NOAA20_NRT+VIIRS_NOAA21_NRT`) ;
  - la fenêtre (24 h) ;
  - l'emprise (`-180,-90,180,90`) ;
  - les confiances retenues (`nominal`, `high`).
- **Provenance**, publiée avec chaque valeur dans l'instantané d'OMEGA (`_thermal`) :
  - l'heure de calcul de la grille et son âge ;
  - le début et la fin de la fenêtre ;
  - le compte de chaque satellite et la dernière acquisition de chacun ;
  - le nombre de détections de confiance faible écartées ;
  - la comparaison avec SLSTR (T7) ;
  - la date de départ de la série et le chemin de ce protocole.

## T5. Dédoublonnage

- **Doublon exact** (même satellite, même instant, même position) : retiré par le service FIRMS avant la grille.
- **Feu vu aux deux passages** : NOAA-20 et NOAA-21 se suivent sur la même orbite, à une demi-orbite d'écart. Un feu vu
  aux deux passages compte deux détections. La série compte des détections, pas des feux. Aucune fusion spatiale entre
  satellites n'est tentée : elle demanderait une règle de distance et de délai, et fabriquerait des « feux » qu'aucun
  produit ne publie.
- **Confiance faible** (`l`) : écartée, comme sur la carte, et comptée à part dans la provenance. Elle regroupe
  notamment les reflets du soleil, dont la part varie avec la géométrie des passages.

## T6. Absences

La valeur est absente, avec sa raison publiée (`unavailable_reasons` d'OMEGA). Elle ne vaut jamais 0, ni la valeur
précédente, ni le compte d'un seul satellite. Les cas :

| Cas | Raison |
|---|---|
| Redis illisible | type de l'erreur |
| Grille absente de Redis | tâche pas encore passée, en échec ou grille expirée ; la raison d'un échec de la tâche est publiée par `/satellite/api/firms/grid` |
| Grille sans heure de calcul lisible, ou datée dans le futur | dit tel quel |
| Grille calculée il y a plus de 40 minutes | son âge : la tâche passe toutes les 30 minutes, une grille plus vieille signale une tâche en retard ou en échec |
| Définition de la grille différente de T4 | les écarts relevés ; une autre définition est une autre série, à décider (T9) |
| Un satellite en échec dans la grille | le satellite et la raison donnée par FIRMS ; la somme d'un seul satellite n'est pas la série |
| Un satellite sans détection retenue sur le monde en 24 h | zéro n'y est pas une mesure (règle déjà appliquée par la grille) |
| Satellite inattendu dans les comptes | son nom |
| Grille illisible (forme inattendue) | dit tel quel |

## T7. Comparaison avec Sentinel-3 SLSTR

La grille porte le contrôle croisé FIRMS / SLSTR (`cross_check`, PR S10) :
- la part des détections SLSTR qui tombent dans une cellule FIRMS ;
- la part des détections FIRMS qui tombent dans une cellule SLSTR.

Il est recopié dans la provenance de chaque valeur. Il n'est jamais additionné à la série, ni utilisé pour la corriger
ou la remplacer. Il permet de repérer une source qui dérive, ce qu'aucun seuil automatique ne décide ici.

## T8. Échelle et seuil

- **Pas de seuil fixe** : OMEGA juge la variation d'un comptage par son rang parmi les variations de la même métrique,
  au même écart de temps, sur ses 7 derniers jours (O0, `count_change_severity`). La variation est :
  - « modérée » au-delà de 95 % des variations passées ;
  - « élevée » au-delà de 99 % ;
  - « critique » au-delà de toutes.

  Le seuil absolu de la liste des métriques n'entre pas dans ce rang. Il ne compte que par son rapport au seuil
  adaptatif (III-4), qui module les queues. Ce rapport vaut 1 pour une clé absente de
  `Flask/config/omega_thresholds.json`. C'est le cas de la nouvelle clé, comme des métriques ajoutées en P5. Le nombre
  écrit dans la liste (5 000) n'est donc lu par aucun calcul : la feuille de route prévoyait de « refixer le seuil de
  500 sur la nouvelle échelle », sur une prémisse antérieure à O0.
- **Démarrage** : en deçà de 48 variations (`COUNT_MIN_SAMPLES`, une demi-journée de balayages), la gravité d'une
  variation est « inconnue », jamais un seuil de repli.
- **Rythme** : la grille change toutes les 30 minutes ; OMEGA compare chaque balayage à un instantané précédent, qui
  n'est pas toujours celui du balayage d'avant, et publie l'écart de temps réellement comparé (`gap_s`). Selon cet
  écart et l'heure du balayage, une variation couvre zéro, un ou deux calculs de la grille. Une variation nulle (la même
  grille relue) fait partie de l'histoire de 7 jours contre laquelle les autres sont jugées.
- **Après un trou** (serveur arrêté, grille absente) : OMEGA ne fabrique aucune variation sur une autre durée
  (`lagged_changes`). La variation qui enjambe le trou est de gravité inconnue.

## T9. Départ, bascule, changements

- **Départ** : la série est datée du 09/12/2026, jour de la décision de l'auteur et de ce protocole. Son premier
  relevé est le premier balayage d'OMEGA après le déploiement du code.
- **Pas de reconstitution** : aucune valeur n'est reconstituée pour les jours qui précèdent le déploiement. La valeur
  d'un relevé dépend de l'état du traitement de FIRMS à son instant, qui ne se rejoue pas, et les moteurs du Trade-Bot
  n'ont pas vu ces valeurs.
- **Bascule données** : OMEGA est lu par les deux moteurs du Trade-Bot. L'entrée en service de la série change donc
  leurs entrées, de la même façon pour les deux. La ligne de bascule se date au déploiement, avec la version et l'heure
  relevées sur le serveur, dans le tableau des dates de bascule de l'audit des données (archive des observations).
- **Changements** : un changement de source, d'emprise, de fenêtre, de confiance retenue ou de mode de lecture est une
  autre série, avec une autre clé, sa propre décision datée et sa propre ligne de bascule.

## Limites connues

- **Saisonnalité** : un compte mondial de feux suit les saisons de brûlage, agricoles pour une large part (par exemple
  l'Afrique au nord de l'équateur en saison sèche, de décembre à février). OMEGA juge une variation contre les 7
  derniers jours, et une dérive saisonnière lente y reste dans l'ordinaire. La série reste pourtant classée « risque »
  dans OMEGA, comme l'ancienne : une hausse mondiale des feux n'est pas en soi un fait géopolitique. Ce classement
  relève de l'auteur.
- **Traitement de FIRMS** : un retard du traitement en temps quasi réel fait baisser la valeur sans qu'aucun feu ne
  s'éteigne. La provenance publie la dernière acquisition de chaque satellite, qui permet de le voir.
- **Manœuvre ou panne d'un satellite** : la valeur est absente (T6). Elle n'est jamais ramenée au seul satellite qui
  reste.
- **Doublure des tests** : les tests prouvent la logique sur des grilles fabriquées, pas les données du serveur. La
  commande de contrôle est dans la feuille de route (§ 8.6 de l'audit).

## Corrections

Deux corrections, faites le 09/12/2026 avant tout déploiement. Aucune ne change une valeur de la série ni la règle
qui la calcule :
- **T8, rythme** : la première version (`ab01147`) affirmait qu'un balayage sur deux relit la même grille. OMEGA
  compare en fait chaque balayage à un instantané qui n'est pas toujours celui d'avant, et publie l'écart (`gap_s`). La
  description est corrigée.
- **T6, grille absente** : la raison devait citer le dernier échec tracé de la tâche (`map:firms:status`). Cette clé
  n'existe qu'en cas d'échec ; déclarée au catalogue commun, comme toute clé lue par OMEGA, elle compterait comme une
  source saine. La raison renvoie à la route de la grille, qui publie cet échec.

## Sources

- NASA Earthdata, LANCE : [Transitioning from Suomi NPP to NOAA-20 & NOAA-21: What LANCE Users Need to Know](https://www.earthdata.nasa.gov/news/blog/transitioning-from-suomi-npp-noaa-20-noaa-21-what-lance-users-need-know)
  (page identifiée par l'auteur le 09/12/2026 ; refusée à la lecture automatique, contenu connu par les extraits du
  moteur de recherche).
- NASA Earthdata, FIRMS : [Transitioning from Suomi NPP VIIRS & OMPS: What FIRMS Users Need to Know](https://www.earthdata.nasa.gov/news/blog/transitioning-from-suomi-npp-viirs-omps-what-firms-users-need-know).
- NASA Earthdata : [VIIRS Data Transition Resources](https://www.earthdata.nasa.gov/data/instruments/viirs/transition-resources).
