# Masques d'eau des ports : contrôle et construction

Protocole écrit le 10/12/2026, avant tout calcul avec la référence choisie ici. Il fait suite au relevé des masques de
Shanghai et de Singapour (audit satellite, § 37.10) : masques bien placés, mais terminal à conteneurs de Singapour
classé en eau, « postes réels » sur la ville et les terre-pleins, quais du sud-ouest de Yangshan classés eau permanente.
Ces masques servent la mesure Sentinel-1 en service (méthode des postes réels, `port_engine.berth_zones`) et la mesure
NISAR en préparation (`protocols/nisar_ports.md`).

Points 1 et 2 de Q24 lancés par l'auteur le 10/12/2026 ; le point C ajouté au plan à sa demande, le même jour.

## A. Contrôle d'un masque contre une référence indépendante

**Référence** : ESA WorldCover 2021 (v2.0.0, 10 m, CC BY 4.0), tuiles du Microsoft Planetary Computer, la source que le
panneau lit déjà (`services/worldcover_service.py`). Tuiles au zoom 14 (9,5 m à l'équateur), lues au plus proche voisin
au centre de chaque pixel de la grille du masque du moteur (EPSG:4326, ligne 0 au nord).

**Classes** :
- eau : 80 (eaux permanentes), et pixel transparent (mer hors des données de la carte) ;
- terre : 10, 20, 30, 40, 50, 60, 70, 100 ;
- ambiguës, comptées à part et exclues des mesures : 90 (zones humides herbacées), 95 (mangroves), toute couleur hors
  de la légende officielle.

**Mesures**, sur l'emprise du port, zones du moteur recalculées par `port_engine.berth_zones` :
- `T_b` : part des pixels du bassin qui sont terre pour WorldCover ;
- `T_p` : part des pixels des postes réels qui sont terre ;
- `T_r` : part des pixels de la rade qui sont terre ;
- `E_m` : part de l'eau de WorldCover hors du bassin (eau manquée).

**Règle** (fixée avant le calcul) : un masque est **validé** si `T_p` ≤ 25 %, `T_b` ≤ 10 %, `T_r` ≤ 5 % et
`E_m` ≤ 15 %. Sinon il est **non validé**.
- `T_p` : la bande des postes a 6 pixels de large (20 à 80 m) ; un désaccord d'un pixel entre deux cartes à 10 m en
  met au plus un sixième (17 %) sur la terre ; au-delà de 25 %, les postes ne sont plus au bord de l'eau.
- `T_b` : le bord du bassin (un pixel) pèse peu devant sa surface sur une emprise de plusieurs kilomètres ; 10 % laisse
  la marge des remblais récents.
- `T_r` : la rade est à plus de 80 m de tout bord ; presque rien n'y peut être terre.
- `E_m` : l'eau manquée retire des postes sans en inventer ; seuil plus large.

**Ce qu'entraîne « non validé »** : décidé par l'auteur (Q24, b). Proposition : la mesure Sentinel-1 du port n'est
pas publiée (« masque non validé »), la mesure NISAR n'y est pas étalonnée. Un port non validé est regardé sur les
images (comme au § 37.10) pour nommer la cause ; la règle n'est pas changée après lecture des résultats.

**Limites** : WorldCover date de 2021 ; un remblai postérieur (Yangshan, Tuas) apparaît comme un désaccord. WorldCover a
ses propres erreurs (carte annuelle à 10 m). Le contrôle ne lit aucune occupation et n'interroge pas Copernicus.

**Calcul exploratoire, qui ne décide rien** : les mêmes mesures sur le masque `legacy` du cache (eau dans au moins
25 % des vues claires), débarrassé de ses petites taches d'eau, comme aperçu de la construction B (sans son minimum de
vues claires).

## B. Construction proposée du bassin (à valider par l'auteur avant tout déploiement)

Même requête qu'aujourd'hui (`EVALSCRIPT_WATER_FREQ` : part d'eau parmi les vues claires, nombre de vues claires), aucune
bande de plus ; seule la règle de décision change :

| | Aujourd'hui | Proposé |
|---|---|---|
| Fenêtre | 60 jours, 120 si trop peu de vues | 120 jours |
| Vues claires minimales d'un pixel | 3 | 8 ; en dessous, pixel inconnu |
| Bassin | eau dans ≥ 5 % des vues | eau dans ≥ 10 % des vues et au moins 2 fois (20 % proposés d'abord ; 10 % retenus le 10/12/2026, voir ci-dessous) |
| Eau permanente | ≥ 95 % | ≥ 95 % (inchangé), 8 vues au moins |
| Vue « en eau » | SCL eau ou MNDWI > 0,1 | la même, **et** plus sombre en proche infrarouge qu'en vert (B03 > B08, soit NDWI > 0) ; amendement du 10/12/2026 |
| Petites taches d'eau | gardées | retirées si moins de 0,5 % de l'emprise ; la terre enclavée n'est jamais comblée (jetées, ducs-d'albe) |
| Contrôle | aucun | règle A ; non validé = port sans valeur, avec sa raison |
| Emprise trop peu vue | masque construit quand même | masque absent si plus de 20 % des pixels sont inconnus |

- 20 % : un poste occupé jusqu'à 80 % du temps reste de l'eau ; une ombre ou un toit sombre pris pour de l'eau une
  fois parmi 8 vues ou plus (moins de 13 %) ne l'est plus.
- Risque connu : un port très nuageux (Singapour) peut ne pas atteindre 8 vues claires en 120 jours ; il n'aura alors
  pas de masque, donc pas de valeur, plutôt qu'une valeur fausse. Alternative à trancher : 180 jours.
- Coût : 120 jours au lieu de 60 lisent plus de scènes ; les unités de traitement d'une requête sont à mesurer sur un
  port avant toute reconstruction des 19.
- **Amendement du 10/12/2026 (proche infrarouge)**, sur la suggestion de l'auteur, après le contrôle A des 19 ports
  (§ 37.12) : le MNDWI seul prend pour de l'eau des surfaces bâties (conteneurs peints, toits), un défaut connu de
  l'indice ; l'eau, même turbide, est plus sombre en proche infrarouge qu'en vert, ce que ces surfaces ne sont pas. Le
  seuil est le seuil d'usage du NDWI (0), non ajusté. Une bande de plus (B08, 10 m) dans la requête.
- Changer le bassin change une entrée du Trade-Bot : bascule données (datée, inscrite dans l'archive des observations,
  appliquée aux deux moteurs).

## C. Vue des ports dans le panneau (demande de l'auteur du 10/12/2026, au plan)

Pour chaque port : les images (Sentinel-2 cloudless, Copernicus fausses couleurs infrarouge datées, NISAR de GIBS au
dernier passage, WorldCover) et, en transparence par-dessus, le bassin, les postes réels, la rade et l'eau permanente
du moteur, lus dans son cache, avec la légende, les dates (construction du masque, image) et le verdict du contrôle A.
Le rideau de comparaison sert à confronter deux images. Aucune requête à Copernicus, hors la couche Copernicus choisie
(comptée dans le quota). À construire après A et B.

## Décisions et constats datés

- **10/12/2026** : protocole écrit et règle A fixée avant tout calcul avec WorldCover, y compris sur les deux masques
  déjà regardés au § 37.10 ; points 1 et 2 de Q24 lancés par l'auteur ; point C ajouté au plan à sa demande.
- **10/12/2026, premiers résultats** (après le commit du protocole) : Shanghai et Singapour non validés (T_p 71 % et
  88 %) ; audit, § 37.11.
- **10/12/2026, contrôle A des 19 masques en service** (serveur, 18:01 UTC) : 1 validé sur 19 (Jebel Ali) ; part des
  postes sur la terre de 12 à 93 % (médiane 59 %) ; audit, § 37.12.
- **10/12/2026, amendement de B (proche infrarouge)** : essai exploratoire sur les scènes Sentinel-2 du Planetary
  Computer (sans quota Copernicus), mêmes 120 jours que les masques en service ; la règle de fréquence seule ne suffit
  pas (au mieux 3 ports validés), avec le proche infrarouge 14 masques sur 19 passent la règle A ; les 5 refus sont de
  l'eau manquée ou un bassin à peine trop large (audit, § 37.12).
- **10/12/2026, seuil du bassin ramené de 20 à 10 % par l'auteur**, sur ma recommandation, avant la mise en œuvre :
  20 % excluait les postes occupés plus de 80 % du temps (de 16 à 42 % de la surface des postes des ports validés), le
  défaut que l'addendum 67 avait corrigé en fixant 5 %. Comparaison faite après lecture des résultats de l'essai (avec
  le proche infrarouge et 2 vues en eau au moins) : 5 % valide 13 ports sur 19, 10 % et 20 % en valident 14 ; à 10 %,
  postes sur terre de 0 à 10 % aux ports validés. La règle A, fixée avant tout calcul, contrôle chaque masque
  reconstruit (audit, § 37.13).
- **10/12/2026, précision de A pour le moteur** : une tuile WorldCover absente (HTTP 404 « No assets found », hors de
  l'emprise de la carte, en pleine mer) laisse ses pixels ambigus, comme le faisait déjà le contrôle des 19 ports
  (S32) ; une autre erreur, ou aucune tuile lue, rend le contrôle impossible (non validé, refait au balayage suivant).
  Aucune des 19 emprises n'a de tuile absente (lecture du 10/12, audit § 37.13).
