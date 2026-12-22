# Étude d'événements multi-blocs : crises politiques, défiance, crises interétatiques (PROTOCOLE FIXÉ le 11/11/2026)

Protocole validé par l'auteur, point par point, le 11/11/2026, et publié dans l'audit (addendum 103) AVANT tout calcul,
comme l'addendum 85. Les listes d'événements ci-dessous, leurs confirmations et les décisions de l'auteur en font partie,
dans l'état du commit qui fixe ce fichier. Les résultats s'ajoutent sous l'addendum 103, sans modifier ce texte. Aucun
rendement n'a été calculé à la date de la fixation.

## Statut des listes

Validées par l'auteur (08-10/11/2026) : France, Allemagne, Royaume-Uni, Japon, Corée du Sud, Inde, Chine, Hong Kong,
Turquie, Taïwan, Kazakhstan : première vague close. Prochaines étapes : confirmer les dates « de mémoire » sur
sources primaires ; ajouter à l'univers des prix ^BSESN, XU100.IS, ^TWII, HSBK.IL, KAP.IL ; fixer le protocole (test du
précurseur, comptage annuel des défiances, matrice des blocs, régimes V-Dem) ; puis seulement le code et le calcul.

## Protocole (validé par l'auteur le 11/11/2026)

Publié tel quel dans l'audit (addendum 103) avant tout rendement ; les résultats s'ajoutent dessous sans le modifier
(règle de l'addendum 85). Tous les choix ont été tranchés par l'auteur le 11/11/2026, relevés du serveur compris.

### P1. Questions

1. **Crise intérieure** dans le pays X : le marché de X baisse-t-il au-delà de l'ordinaire ? Et les marchés de son bloc,
   et ceux des autres blocs (matrice) ?
2. **Défiance** : même mesure, à part. Puis le précurseur : une défiance est-elle suivie d'une crise dans le même pays
   plus souvent que le hasard ne le voudrait ?
3. **Crise interétatique** : même mesure, à part ; puis les répercussions intérieures (violences dans le pays après le
   choc) et la confrontation au poids conflit → marchés d'OMEGA (0,75, demi-vie de 5 jours).
4. **Anticipation d'OMEGA** : pour les chocs que l'archive couvre, les signaux d'OMEGA sur le pays montaient-ils avant
   la publication ?

### P2. Événements

- Les listes de ce brouillon, dans leur état du jour de la validation (dates confirmées, corrections et décisions de
  l'auteur comprises), recopiées dans le code (`EVENTS`, une ligne par événement : pays, groupe, type, choc, heure si
  connue, intitulé, source). Les effets « boule de neige » ne sont jamais des événements.
- Un événement marqué CONFUSION est mesuré et publié, mais n'entre pas dans l'estimation ; une variante de robustesse
  l'y fait entrer.
- Un événement dont la base tombe avant la première séance de la série d'un marché est absent pour ce marché, avec sa
  raison ; jamais un zéro.

### P3. Marchés

| Pays | Série | Depuis |
|---|---|---|
| France | ^FCHI | archive |
| Allemagne | ^GDAXI | archive |
| Royaume-Uni | ^FTSE | archive |
| Japon | ^N225 | archive |
| Corée du Sud | ^KS11 | archive |
| Inde | ^BSESN (Sensex) | 07/1997 |
| Chine | 000001.SS (contrôle : 000300.SS) | 07/1997 (2005) |
| Hong Kong | ^HSI | 12/1986 |
| Turquie | XU100.IS | 07/1997 |
| Taïwan | ^TWII | 07/1997 |
| Kazakhstan | HSBK.IL et KAP.IL, chacun à part, approximations nommées | 12/2006 ; 11/2018 |
| États-Unis (colonne seulement) | ^GSPC | archive |
| Zone euro (colonne seulement) | ^STOXX50E | archive |

Pakistan : aucune série, source seulement. Rendements en monnaie locale, sur la clôture (`close`) de l'archive
(`series_archive`, `prices:yfinance`). Pas de conversion en dollars : l'archive n'a pas les changes de la roupie, de la
livre turque, du won, du dollar de Taïwan ni du tenge. La dérive d'un marché à forte inflation (Turquie) est neutralisée
par le placebo du même marché (P5).

### P4. Séance 0 et fenêtres

- Choc à l'heure connue : base = dernière clôture du marché M strictement avant le choc (heure UTC) ; séance 0 = la
  séance suivante. Choc à l'heure inconnue : base = dernière clôture de M avant le jour du choc (heure locale de X) ; le
  jour du choc est donc toujours dans la fenêtre.
- Heures de clôture locales (pour le seul passage choc → base), relevées le 11/11/2026 (investisseurs-heureux.fr,
  données au 10/11/2026) : Paris et Francfort (Xetra) 17 h 30 ; Londres 16 h 30 (aussi pour HSBK.IL et KAP.IL) ;
  Tokyo 15 h 30 ; Séoul 15 h 30 ; Mumbai (BSE) 15 h 30 ; Shanghai 15 h ; Istanbul 18 h ; Taipei 13 h 30 ;
  New York 16 h. Hong Kong (absent de la page) : 16 h, enchère de clôture jusqu'à 16 h 10 depuis le 25/07/2016 (HKEX).
  Changements d'horaire datés : Tokyo 15 h jusqu'au 01/11/2024, 15 h 30 depuis le 05/11/2024 (JPX, Jiji) ; Séoul 15 h
  jusqu'au 29/07/2016, 15 h 30 depuis le 01/08/2016 (Korea JoongAng Daily, Bloomberg) ; Istanbul 17 h 30 jusqu'au
  11/11/2016, 18 h depuis le 14/11/2016 (Borsa Istanbul, HSBC). Hong Kong avant 2012 : non relu.
- Fenêtres : 1, 5 et 20 séances du marché M, de la base à la clôture de la séance k. Fenêtre de décision : 5 séances.

### P5. Placebo

Pour un marché M et un pays X : toutes les fenêtres de 5 séances de M dont la base est à plus de 20 séances de tout
événement de X (tous groupes), sur la période où M a une série. Le placebo de la colonne « même pays » est donc celui
du marché du pays lui-même.

### P6. Matrice

- Lignes : pays de la crise X. Colonnes : chaque marché M. Chaque case lit la relation entre X et M **à la date du
  choc** (jamais un instantané d'aujourd'hui : les appartenances sont datées) : même pays ; même État (Chine et Hong
  Kong) ; même bloc militaire ; même bloc économique ; autre bloc.
- Logique des blocs (décision de l'auteur du 11/11/2026) : les alliances militaires d'abord, les alliances économiques
  ensuite ; l'ordre dépend de l'état de la relation entre X et M :
  - **en paix**, la logique économique est première : un bloc économique commun donne « même bloc économique » ; sinon
    un bloc militaire commun donne « même bloc militaire » ; sinon « autre bloc » ;
  - **en tension**, la logique militaire prend le dessus : un bloc militaire commun donne « même bloc militaire » ;
    sinon « autre bloc », même si un bloc économique est partagé (l'Inde et la Chine pendant Galwan). L'article 5 de
    l'OTAN n'oblige pas chaque membre à entrer dans un conflit ; les conséquences passent alors par les sanctions et les
    boycotts (guerre asymétrique), ce que mesure le marché.
  - Tension entre X et M, datée et vérifiable (validée par l'auteur le 11/11/2026) : (i) une crise interétatique de
    l'étude entre X et M dans les 252 séances précédentes, ou (ii) une dyade de conflit interétatique active entre X et
    M dans l'année, lue dans UCDP (connecteur existant, `game_theory/conflicts.py`). Sinon : en paix.
- Blocs militaires : ceux de `Flask/lib/blocs.py` (OTAN, OTSC, traités de défense américains avec le Japon, la Corée,
  les Philippines, ANZUS, etc.), déjà datés et sourcés.
- Blocs économiques à ajouter à `blocs.py`, sourcés et datés, avant le code : Union européenne (déjà présente) et union
  douanière UE-Turquie (31/12/1995) ; BRICS ; RCEP (2022) ; CPTPP (2018, Royaume-Uni en 2024) ; Union économique
  eurasiatique (2015) ; ALENA puis ACEUM (1994, 2020). Les accords bilatéraux (UE-Japon, etc.) n'en sont pas.
  Organisation de coopération de Shanghai : niveau économique (décision de l'auteur du 11/11/2026 : « marchepied » de
  la nouvelle route de la soie, sans clause d'assistance, entre des pays aux tensions latentes anciennes).
- Limite notée par l'auteur : un bloc ne pèse pas de la même façon sur tous ses membres (poids géopolitique,
  leadership ; un bloc est parfois « subi »). L'étude ne le mesure pas ; les cases sont publiées par couple (X, M), ce qui
  laisse voir une asymétrie (crise aux États-Unis vers ses alliés, crise chez un allié vers les États-Unis) sans la
  supposer.
- Agrégats publiés : par case (X, M) ; par relation, toutes crises confondues.

### P7. Règle de décision (par case, crises intérieures)

Une case est **soutenue** si, à 5 séances :
1. au moins 5 événements y sont mesurés (sinon : « insuffisant », absent, jamais zéro) ;
2. le marché baisse dans la majorité des événements ;
3. le rendement médian est sous le 25e centile du placebo de la case (miroir du 75e centile de l'addendum 85).

Publiés avec chaque case : nombre d'événements, médiane, intervalle (bootstrap des événements, 2 000 tirages, graine
20261111, 5e et 95e centiles), et la part de 2 000 tirages de n fenêtres du placebo dont la médiane est aussi basse
(probabilité de permutation, publiée, hors règle). Avec 12 marchés et 11 pays, des cases passeront par hasard : le
nombre de cases soutenues est publié à côté du nombre qu'on attendrait sans aucun effet (calculé sur le placebo).

### P8. Usage prévu (fixé avant les résultats)

- Règle d'OMEGA (crise politique : -1 sur les actions du pays, classe C), **par pays X**, case « même pays » :
  soutenue → la règle reste ; non soutenue avec au moins 5 événements → sa masse passe à l'ignorance pour X (plus de
  sens, seulement de l'incertitude). Pays de moins de 5 événements : la décision se prend par classe de régime (P9),
  sur les événements de tous les pays de la classe, l'année de chaque choc (décision de l'auteur du 11/11/2026 :
  l'influence d'un petit pays est limitée, et il dépend d'un pays « parrain »). Un événement sans classe (P9) n'entre
  pas dans ce regroupement.
- Toute modification d'OMEGA est une décision datée, consignée dans la table des dates de bascule, appliquée aux deux
  moteurs de la même façon.
- Cases « même bloc » et « autre bloc » : publiées, aucun usage automatique (OMEGA n'a pas de règle de propagation à
  corriger) ; une règle nouvelle demanderait son propre protocole.
- L'étude est versée à l'Archiviste comme précédent, lue par le dossier, jamais comme seconde preuve chiffrée.

### P9. Régimes

Classification V-Dem « Regimes of the World » (Our World in Data, CC-BY, annuelle), pour le pays et l'année du choc :
autocratie fermée, autocratie électorale, démocratie électorale, démocratie libérale. Lecture descriptive : médianes
par classe, sans règle (trop peu d'événements par classe). Connecteur à écrire (le fichier est essayé, 205 pays,
1789-2025) ; une année absente (2026) laisse la classe absente (décision de l'auteur du 11/11/2026), jamais reprise de
l'année précédente. Le connecteur relit le fichier publié à intervalle régulier : une classe absente se remplit d'elle-
même quand V-Dem publie l'année, et la lecture par classe est refaite (versée à l'Archiviste comme le reste de l'étude).

### P10. Défiance et précurseur

- Défiance : P4 à P7 à l'identique, groupe à part ; aucun usage automatique.
- Comptage publié : défiances par pays et par année ; en Chine, borne basse (China Dissent Monitor à partir de 2022,
  sous réserve de sa licence ; avant, absent).
- Précurseur : part des défiances suivies d'une crise du même pays dans les N séances, contre la même part pour des
  dates tirées au hasard dans la période du pays (2 000 tirages, graine 20261111). N = 63 séances (environ trois mois)
  en principal, 126 en variante ; seuil : 95e centile du tirage, plus exigeant que P7, car un précurseur ajouterait une
  entrée à OMEGA quand P7 n'en retire qu'un sens (validé par l'auteur le 11/11/2026).
- Usage : soutenu → proposition d'un signal faible pour OMEGA, sous protocole propre ; rien d'automatique.

### P11. Crises interétatiques

- P4 à P7, groupe à part, pour chaque pays du couple qui a un marché, et la matrice.
- Confrontation à OMEGA : les rendements médians à 1 et 5 séances sont publiés à côté du poids conflit → marchés
  (0,75, demi-vie de 5 jours) ; aucune correction automatique.
- Répercussions intérieures : nombre d'événements de violence intérieure du pays dans les 14 jours après le choc,
  contre les fenêtres de 14 jours du placebo ; l'attribution de ces violences n'est jamais mesurée.
  Essai d'ACLED sur le serveur (11/11/2026) : refusé. Le jeton OAuth (`acleddata.com/oauth/token`) et la lecture
  renvoient 403 avec la page de défi de Cloudflare (« Just a moment... »), pour 2019 comme pour 2025 ; non contourné.
  Source (décision de l'auteur du 11/11/2026) : UCDP GED, violences unilatérales (contre des civils) et non étatiques,
  au jour près ; elle ne compte que les événements mortels : borne basse, écrite comme telle. Le système ne lit
  aujourd'hui que les événements « candidate » de l'année en cours (`game_theory/conflicts.py`). Essai du 11/11/2026,
  depuis le conteneur de développement : le GED 26.1 (`ucdp.uu.se/downloads/ged/ged261-csv.zip`, 39 Mo, public, modifié
  le 08/06/2026) couvre 1989-2025 ; l'API de l'UCDP exige désormais un jeton (401), le fichier non. Inde : violences
  unilatérales surtout le fait des insurgés du Cachemire et des maoïstes ; la dyade non étatique « Hindus (India) –
  Muslims (India) » existe (246 événements, 1989-2025), avec ses pics aux grandes émeutes connues (1990, 1992, 2002,
  2013, 2020). Seules les violences mortelles d'une dyade enregistrée y entrent : le harcèlement, les agressions sans
  mort et les destructions de lieux de culte sans victime n'y sont pas. L'essai a porté sur la couverture de la source
  (deux fenêtres lues pour s'en assurer), pas sur la question : aucun résultat n'en est tiré.
  Seconde lecture proposée : ACLED par HDX, que le système lit déjà et qui répond au serveur (`sec:acled:summary`,
  « ACLED via HDX », 13 136 événements, relevé du 11/11/2026) : fichiers par pays « civilian_targeting » et
  « demonstration » (manifestations et émeutes), agrégés par mois et par région (`acled_hdx_connector.py`). Mesure
  mensuelle, plus grossière : événements du mois du choc et du mois suivant, contre les paires de mois du pays sans
  événement de l'étude. Couverture de l'Inde par ACLED : à relever dans le fichier.

### P12. Anticipation d'OMEGA

Pour les chocs postérieurs au début des séries d'OMEGA dans l'archive : moyenne d'un signal de risque du pays sur les
20 jours avant la publication, contre les fenêtres de 20 jours du placebo. Relevé du serveur (11/11/2026) : l'archive
tient 32 métriques d'OMEGA (`sqlite:omega_timeseries`), depuis le 01/10/2026 (certaines depuis le 22/10), toutes
globales (cours, volumes, `conflict_events`, `news_count`, `sentiment_negative`, `weak_signals`...), aucune par pays ;
SDR : relevés horaires depuis le 24/02/2026, quotidiens depuis le 19/04/2026. Un seul choc de l'étude tombe après le
01/10/2026 (France, 01/10/2026). P12 n'est donc pas mesurable aujourd'hui. Complément décidé par l'auteur
(11/11/2026) : archiver dès maintenant un signal d'OMEGA par pays, pour un test sur les chocs à venir, sans tout
reprendre à la main le cas échéant. Définition proposée, à valider avec le code : par jour et par pays (ISO 3166-1), le
nombre d'événements du graphe d'OMEGA dont le lieu est établi dans ce pays, et la somme de leurs poids ; un événement
dont le pays n'est pas établi (zone de théâtre seule, « Global ») n'est compté pour aucun pays (règle 8). Lecture descriptive (peu d'événements), aucun usage automatique.

### P13. Ce que l'étude ne dit pas

Aucune causalité : une baisse après un choc peut avoir d'autres causes, d'où le placebo, les CONFUSION et la variante
sans événements voisins (deux chocs du même pays à moins de 20 séances : signalés, et une variante les retire). Les
doublures des tests prouvent le calcul, pas le résultat ; les vraies valeurs se lisent sur le serveur.

## Décisions de l'auteur (06-08/11/2026)

- Question (addendum 85, décision 2) : une crise politique dans X pèse-t-elle sur le marché de X, de son bloc, des
  autres blocs (matrice) ? La règle d'OMEGA (crise politique : -1 sur les actions du pays, classe C) n'est pas soutenue
  pour les États-Unis ; elle est testée ailleurs, sans être corrigée sur les données américaines.
- Première vague : pays déjà dans l'archive des prix (France, Allemagne, Royaume-Uni, Japon, Corée du Sud, Inde, Chine,
  Hong Kong). Ajouts, dans l'ordre : Kazakhstan (source de crises seulement : indice KASE non disponible, option a),
  Turquie (BIST 100, depuis 1997), Taïwan (TAIEX, depuis 1997) ; ensuite Brésil (Bovespa, 1993), Mexique (IPC, 1991).
  Russie : MOEX retiré de Yahoo depuis 2022. Plus tard : Italie, Pologne, Belgique (vague suivante, à vérifier).
- Types de crise : chute d'un gouvernement (censure, démission, confiance refusée, échec de formation, crise de
  coalition), élection contestée, destitution, coup d'État ou tentative, dissolution anticipée, crise de la dette
  souveraine ou du budget (dont dégradations de la note). Manifestations : seulement dans le groupe « défiance », avec
  une date de début établie.
- Un seul choc par épisode : le choc primaire ; les suivants sont des effets « boule de neige ».
- Groupe « défiance politique », mesuré à part : votes et mouvements par lesquels un peuple ou ses représentants
  signifient leur défiance, sans l'entropie d'une crise ou en amont d'elle. Hypothèse de précurseur (défiance avant
  crise) : test propre, à fixer (crises dans les N mois, contre un placebo). Nombre de défiances par année publié.
- Classification des régimes : V-Dem, « Regimes of the World », via Our World in Data (CC-BY, annuelle 1789-2025,
  essai du 08/11/2026). Cycles de Turchin : phase actuelle datée pour les seuls États-Unis.
- Règle : celle de l'addendum 85 (fenêtres 1, 5, 20 séances ; placebo ; 75e centile ; bootstrap à graine fixée).
- Régimes fermés (10/11/2026) : la crise au sommet y prend la forme d'une « purge au sommet » (membre ou ancien membre
  du Bureau politique ou de la Commission militaire centrale ; jamais la lutte anticorruption ordinaire). Les
  concentrations du pouvoir (fin de la limite des mandats, congrès) sont écartées : « jeux d'ombres », non observables
  comme crises ; les retenir sur la réaction du marché serait sélectionner sur le résultat.
- Territoires autonomes (10/11/2026) : type « mise sous tutelle » (le pouvoir central réduit par décision publique
  une autonomie garantie). Tutelle partielle à Hong Kong, qui garde une latitude de fonctionnement par sa place sur
  les marchés de l'Asie du Sud-Est et de change (remarque de l'auteur).
- Attributions extérieures d'un mouvement (influence étrangère, direction par les autorités) : jamais dans la mesure
  sans source établie (règle 8), quel que soit le sens de l'attribution ; le mouvement est daté et compté, sa cause
  n'est pas supposée.
- Exercices militaires (10/11/2026) : seuls les exercices nommés par l'armée qui les conduit sont des chocs ; l'activité
  non nommée (incursions, patrouilles, « bruit de fond ») n'en est pas un. Critère objectif, choisi pour éviter les
  erreurs de traitement futures (décision de l'auteur).
- Le choc est le moment où l'information devient publique (annonce, communiqué, reconnaissance), pas celui de l'acte
  resté secret (validé par l'auteur le 11/11/2026). Limite : l'étude s'agrège à OMEGA et au Trade-Bot, elle n'est ni
  un substitut ni une béquille. Les prémices relèvent des signaux faibles d'OMEGA et de l'Archiviste ; la publication
  corrobore ou infirme. Test proposé : pour les chocs couverts par l'archive (2025-2026), les signaux faibles d'OMEGA
  sur le pays montaient-ils avant la publication, contre un placebo ?
- Une séance 0 qui se confond avec un autre choc majeur est écartée ou notée comme facteur de confusion.
- Épisodes liés (une escalade qui reprend après des semaines) : comptés comme épisodes distincts ; la lecture des
  inerties croissantes revient au lecteur (décision de l'auteur, 10/11/2026).
- Groupe « crise interétatique » (10/11/2026), mesuré à part comme la défiance, jamais mêlé aux crises intérieures :
  la question de l'addendum 85 porte sur les crises intérieures, dont le mécanisme diffère (menace extérieure,
  ralliement autour du gouvernement). Il met aussi à l'épreuve le poids conflit → marchés d'OMEGA (0,75, demi-vie de
  5 jours, `omega_knowledge.py`), d'origine non vérifiée. Un pays sans indice dans Yahoo (Pakistan : ^KSE, ^KSE100,
  KSE100.KA introuvables le 10/11/2026) n'y est que source.
- Répercussions intérieures (hypothèse de l'auteur, 10/11/2026) : une crise interétatique a des effets populaires
  intérieurs (ralliement, propagande, violences contre une minorité assimilée à l'adversaire : en Inde, contre des
  musulmans et des Cachemiris). Mesure proposée : événements de violence intérieure dans les N jours après le choc,
  contre un placebo, et défiances dans la même fenêtre. L'attribution de ces violences aux autorités n'entre dans la
  mesure que sourcée (décision de justice, enquête établie), jamais supposée (règle 8). Source à vérifier par essai :
  le connecteur ACLED existant (`security_governance/connectors/acled.py`, identifiants sur le serveur) ; couverture
  de l'Inde par ACLED : depuis 2016, de mémoire.

## France (CAC 40, ^FCHI)

Crises :
| Séance 0 | Choc | Type | Événement | Source |
|---|---|---|---|---|
| 22/04/1997 | 21/04/1997, 20 h | dissolution | Dissolution par Jacques Chirac | décret du 21/04/1997 |
| 16/01/2012 | 13/01/2012, après clôture | dette | S&P retire le AAA (AA+) | S&P ; AFT |
| 20/11/2012 | 19/11/2012, après clôture | dette | Moody's retire le Aaa (Aa1) | Moody's |
| 15/07/2013 | 12/07/2013 (vendredi) | dette | Fitch retire le AAA (AA+) | Fitch, communiqué du 12/07/2013 (relayé par next-finance) ; confirmé le 11/11/2026 |
| 25/08/2014 | 25/08/2014, matin | chute (démission) | Démission du gouvernement Valls I | Légifrance |
| 03/06/2024 | 31/05/2024, après clôture | dette | S&P : AA- | S&P ; AFT |
| 10/06/2024 | 09/06/2024, soir | dissolution | Dissolution après les européennes | décret du 09/06/2024 |
| 02/12/2024 | 02/12/2024, après-midi | chute (censure) | 49.3 de Barnier, censure le 04/12 (boule de neige) | JO |
| 25/08/2025 | 25/08/2025 | chute (confiance) | Bayrou annonce le vote de confiance, perdu le 08/09 | presse ; JO |
| 15/09/2025 | 12/09/2025, après clôture | dette | Fitch : A+ | Fitch |
| 06/10/2025 | 06/10/2025, matin | chute (démission) | Démission de Lecornu | presse |
| 20/10/2025 | 17/10/2025, après clôture | dette | S&P : A+ | S&P ; AFT |

Défiance :
| Séance 0 | Choc | Porté par | Événement |
|---|---|---|---|
| 22/04/2002 | 21/04/2002 | peuple | Le Pen au second tour |
| 30/05/2005 | 29/05/2005 | peuple | « Non » au référendum européen |
| 26/05/2014 | 25/05/2014 | peuple | FN en tête des européennes |
| 24/04/2017 | 23/04/2017 | peuple | Le Pen au second tour |
| 19/11/2018 | 17/11/2018 | peuple | Premier acte des Gilets jaunes |
| 27/05/2019 | 26/05/2019 | peuple | RN en tête des européennes |
| 11/04/2022 | 10/04/2022 | peuple | Le Pen au second tour |
| 20/06/2022 | 19/06/2022 | peuple | Perte de la majorité absolue |
| 19/01/2023 | 19/01/2023 | peuple | Première grève nationale contre la réforme des retraites (le 49.3 du 16/03 : boule de neige) |
| 23/01/2026 | 23/01/2026 | représentants | 49.3 du budget 2026, deux motions de censure (LFI, RN) |
| 01/10/2026 | 01/10/2026 | peuple | Mouvement lycéen, réunion de crise ; émeutes du 17/10 et grève générale du 05/11 : boule de neige |

Écartés : européennes 2024 (choc primaire : la dissolution) ; « Bloquons tout » (10/09/2025, confondu avec la chute de
Bayrou).

## Allemagne (DAX, ^GDAXI) — dates confirmées le 11/11/2026 (voir « Confirmations »)

Crises :
| Séance 0 | Choc | Type | Événement |
|---|---|---|---|
| 23/05/2005 | 22/05/2005, soir | dissolution | Schröder annonce des élections anticipées (confiance du 01/07, dissolution du 21/07 : boule de neige) |
| 20/11/2017 | 19/11/2017, nuit | chute (formation) | Échec de la coalition « Jamaïque » |
| 02/07/2018 | 01/07/2018, nuit | crise de coalition | Seehofer offre sa démission (migration) |
| 05/02/2020 | 05/02/2020 | crise politique | Thuringe : Kemmerich élu avec les voix de l'AfD |
| 15/11/2023 | 15/11/2023 | budget | Cour constitutionnelle : 60 milliards du fonds climat annulés |
| 07/11/2024 | 06/11/2024, soir | chute | Fin de la coalition « feu tricolore » — CONFUSION : réaction à l'élection américaine |

Défiance :
| Séance 0 | Choc | Porté par | Événement |
|---|---|---|---|
| 25/09/2017 | 24/09/2017 | peuple | L'AfD entre au Bundestag (12,6 %) |
| 08/01/2024 | 08/01/2024 | peuple | Semaine d'action des agriculteurs |
| 02/09/2024 | 01/09/2024 | peuple | AfD en tête en Thuringe |
| 24/02/2025 | 23/02/2025 | peuple | AfD deuxième aux fédérales (20,8 %) |
| 06/05/2025 | 06/05/2025 | représentants | Merz échoue au premier tour d'investiture |
| 07/09/2026 | 06/09/2026 | peuple | AfD en tête en Saxe-Anhalt (environ 44 %, 39 sièges sur 83) |

Écarté : européennes du 09/06/2024 (confondues avec la dissolution française).

## Royaume-Uni (FTSE 100, ^FTSE) — dates de mémoire (sauf 2026), à confirmer sur sources primaires

Crises :
| Choc | Type | Événement |
|---|---|---|
| 22/02/2013, après clôture | dette | Moody's retire le AAA |
| 18/04/2017, matin | dissolution | May annonce des élections anticipées |
| 24/05/2019, matin | chute (démission) | May annonce sa démission |
| 28/08/2019, matin | crise constitutionnelle | Suspension du Parlement (illégale selon la Cour suprême, 24/09 : boule de neige) |
| 29/10/2019, soir | dissolution | Les Communes votent des élections anticipées |
| 05/07/2022, soir | chute (démission) | Démissions de Sunak et Javid ; Johnson le 07/07 (boule de neige) |
| 23/09/2022, matin | dette | « Mini-budget » Truss-Kwarteng, crise des gilts ; démission de Truss le 20/10 (boule de neige) |
| 22/05/2024, après clôture | dissolution | Sunak annonce des élections anticipées |
| 18/06/2026 (résultat le 19/06) | chute (démission) | Burnham gagne l'élection partielle de Makerfield ; démission de Starmer le 22/06, Burnham chef du Labour le 17/07 et Premier ministre le 20/07 (boule de neige). Épisode distinct de la défiance de mai (environ 31 séances). Sources : Wikipédia (crise et élection interne du Labour, 2026), Vatican News |

Défiance :
| Choc | Porté par | Événement |
|---|---|---|
| 25/05/2014 | peuple | UKIP en tête des européennes |
| 23/06/2016 (résultat le 24/06) | peuple | Brexit (démission de Cameron le 24/06 : boule de neige) |
| 08/06/2017 (résultat le 09/06) | peuple | Parlement sans majorité |
| 26/05/2019 | peuple | Brexit Party en tête des européennes |
| 01/05/2025 (résultats le 02/05) | peuple | Percée de Reform UK aux locales |
| 07/05/2026 (résultats le 08/05) | peuple | Élections écossaises, galloises et locales (SNP 57, Labour et Reform 17 chacun en Écosse ; Plaid Cymru en tête au pays de Galles) ; mutation en crise de leadership au Labour (plus de 80 députés, démission de Streeting, gilts à 30 ans à 5,8 %, plus haut depuis 1998 : boule de neige) — exemple pour le test du précurseur : la crise de juin (chute de Starmer) suit à environ 31 séances |

Écartés : « Mercredi noir » (16/09/1992), attaque spéculative extérieure contre la livre, pas une crise politique
intérieure au sens des types (aucune chute, dissolution ni défiance votée ; règle 8) ; référendum écossais de 2014
(« non » : une menace écartée, pas une défiance) ; dégradations de 2016 (boule de neige du Brexit).

## Japon (Nikkei 225, ^N225) — dates confirmées le 11/11/2026 (voir « Confirmations »)

Crises :
| Choc | Type | Événement |
|---|---|---|
| 18/06/1993 | censure, dissolution | Défiance votée contre Miyazawa, dissolution ; le PLD perd le pouvoir (première depuis 1955) |
| 08/04/1994 | chute (démission) | Démission de Hosokawa (scandale financier) |
| 12/09/2007 | chute (démission) | Démission soudaine d'Abe (premier mandat) |
| 01/09/2008, soir | chute (démission) | Démission de Fukuda — CONFUSION probable : Lehman Brothers, 15/09/2008 |
| 02/06/2010 | chute (démission) | Démission de Hatoyama (base d'Okinawa) |
| 14/11/2012 | dissolution | Noda annonce la dissolution |
| 03/09/2021 | chute (retrait) | Suga renonce à se représenter |
| 14/08/2024 | chute (retrait) | Kishida renonce à se représenter (scandales de financement) |
| 07/09/2025 | chute (démission) | Démission d'Ishiba |
| 10/10/2025 | crise de coalition | Le Komeito quitte la coalition après 26 ans |
| 19/01/2026, après clôture | dissolution | Takaichi annonce la dissolution du 23/01 ; victoire écrasante du PLD le 08/02 (316 sièges sur 465, première majorité des deux tiers d'un parti seul depuis 1945 : boule de neige). Sources : IANS, CNN, Al Jazeera |

Dette souveraine (dégradations) : Moody's 31/05/2002 ; S&P 27/01/2011 ; Moody's 24/08/2011 ; Moody's 01/12/2014 ;
S&P 16/09/2015.

Défiance :
| Choc | Porté par | Événement |
|---|---|---|
| 30/08/2009 | peuple | Victoire écrasante du Parti démocrate, fin de la domination du PLD |
| 16/12/2012 | peuple | Désaveu du Parti démocrate, retour du PLD |
| 27/10/2024 | peuple | La coalition PLD-Komeito perd la majorité à la Chambre basse |
| 20/07/2025 | peuple | La coalition perd la majorité à la Chambre haute ; percée de Sanseito |

Écartés : démission d'Abe (28/08/2020, santé) ; AVC d'Obuchi (2000) ; élection de Takaichi à la tête du PLD
(04/10/2025, choix interne, le Nikkei bondit) ; résultat du 08/02/2026 (vote d'adhésion au gouvernement, pas une
défiance). Remarque de l'auteur (crise du yen, soutien du Trésor américain) : monnaie et relation avec les États-Unis,
hors des types de crise politique intérieure.

## Corée du Sud (KOSPI, ^KS11) — dates confirmées le 11/11/2026, sauf l'heure du vote du 09/12/2016

Crises :
| Choc | Type | Événement |
|---|---|---|
| 21/11/1997, soir | dette | Demande d'aide au FMI (crise asiatique) ; dégradations de décembre : boule de neige. Crise de la dette souveraine, à la différence du « Mercredi noir » britannique |
| 12/03/2004 | destitution | Destitution votée contre Roh Moo-hyun (invalidée par la Cour constitutionnelle le 14/05/2004) |
| 09/12/2016 (vote ouvert à 15 h, scrutin secret : résultat après la clôture de 15 h 30 très probable, séance 0 le 12/12 ; heure exacte non trouvée) | destitution | Destitution votée contre Park Geun-hye (234 voix contre 56) |
| 10/03/2017 | destitution | La Cour constitutionnelle révoque Park (environ 60 séances après le vote : épisode distinct) |
| 03/12/2024, 22 h 27 | coup d'État (auto-coup) | Loi martiale de Yoon Suk-yeol, levée par l'Assemblée dans la nuit ; destitution votée le 14/12 (boule de neige) |
| 04/04/2025 | destitution | La Cour constitutionnelle révoque Yoon (épisode distinct) |

Défiance :
| Choc | Porté par | Événement |
|---|---|---|
| 02/05/2008 | peuple | Début des manifestations contre l'importation de bœuf américain |
| 24/10/2016, soir | peuple | Révélation de l'affaire Choi Soon-sil (tablette, JTBC) ; manifestations aux bougies dès le 29/10 (boule de neige) |
| 10/04/2024 (jour férié, séance 0 le 11/04) | peuple | Législatives : défaite écrasante du parti présidentiel (PPP) |

Écartés : arrestation de Yoon (15/01/2025) et sa condamnation à perpétuité (19/02/2026), aboutissements judiciaires ;
élection présidentielle anticipée du 03/06/2025 (conséquence prévue de la révocation) ; élections locales du
03/06/2026 (résultat partagé : Parti démocrate 12 provinces, PPP 4 dont Séoul ; Korea Times, ISDP).

## Inde (Sensex, ^BSESN, depuis 07/1997) — dates confirmées le 11/11/2026, trois corrections (voir « Confirmations »)

Série : Sensex, décision de l'auteur du 10/11/2026 (le Nifty, ^NSEI, ne commence qu'en 09/2007 dans Yahoo) ; ^BSESN à
ajouter à l'univers de l'archive des prix avec les autres symboles de la vague.

Crises :
| Choc | Type | Événement |
|---|---|---|
| 28/11/1997 | chute (soutien retiré) | Le Congrès retire son soutien à Gujral (rapport de la commission Jain) ; dissolution du 04/12 (boule de neige) |
| 14/04/1999 | chute (confiance) | L'AIADMK retire son soutien ; Vajpayee perd la confiance par une voix le 17/04 (boule de neige) |
| 27/01/2004, soir | dissolution anticipée | Le cabinet recommande la dissolution, Vajpayee la porte au président Kalam (« India Shining ») ; dissolution le 06/02 (boule de neige). CORRIGÉ le 11/11/2026 : choc = l'annonce, pas l'acte |
| 08/07/2008 | crise de coalition | La gauche quitte l'UPA (accord nucléaire) ; confiance gagnée le 22/07 — CONFUSION possible : juillet 2008 |
| 18/09/2012, soir | crise de coalition | Le TMC quitte l'UPA (IDE dans la distribution) ; séance 0 peut-être fériée, à vérifier |
| 01/06/2020, soir | dette | Moody's : Baa3 — CONFUSION : COVID |

Défiance :
| Choc | Porté par | Événement |
|---|---|---|
| 13/05/2004 | peuple | Désaveu surprise de la NDA ; krach du 17/05 (boule de neige) |
| 05/04/2011 | peuple | Grève de la faim d'Anna Hazare ; arrestation du 16/08 (boule de neige) |
| 16/05/2014 | peuple | Désaveu de l'UPA (Congrès : 44 sièges) ; sondages de sortie des urnes le 12/05 |
| 18/07/2018 (admission, de mémoire, à confirmer) | représentants | Première motion de censure contre Modi, admise puis débattue et rejetée le 20/07, 135-330 (gardée, comme la France du 23/01/2026 ; choc = le dépôt admis, décision de l'auteur du 11/11/2026) |
| 10-11/12/2019 (jour exact à établir) | peuple | Manifestations contre la loi sur la citoyenneté (CAA), parties d'Assam (couvre-feu de Guwahati le 11/12 au soir) ; Jamia (15/12, boule de neige). CORRIGÉ le 11/11/2026 (13/12 dans la liste initiale) |
| 26/11/2020 | peuple | Marche des agriculteurs sur Delhi ; retrait des lois le 19/11/2021 (boule de neige) |
| 26/07/2023 | représentants | Motion de censure (Manipur) admise par le président de la Lok Sabha ; débat du 08/08, rejet le 10/08 (gardée). CORRIGÉ le 11/11/2026 : choc = le dépôt admis (08/08 dans la liste initiale) — validé par l'auteur le 11/11/2026 |
| 04/06/2024 | peuple | Le BJP perd la majorité absolue, contre les sondages de sortie des urnes |

Écartés : dégradations de 1998 (Moody's, S&P), boule de neige des essais nucléaires du 11/05/1998 et des sanctions,
conséquence géostratégique induite (décision de l'auteur) ; chute de Deve Gowda (04/1997) et gouvernement de 13 jours
(05/1996), avant les données ; élections de 2009 et 2019 (adhésion) ; élections d'État (nombreuses, à calendrier
régulier ; les retenir sur la réaction du marché serait sélectionner sur le résultat) ; démonétisation (08/11/2016,
confondue avec l'élection américaine) et article 370 (05/08/2019) : décisions d'un gouvernement majoritaire, hors des
types de crise intérieure ; émeutes du Gujarat (2002) ; actions judiciaires contre l'opposition (2023, 2024) ;
changements de perspective de note (2012). Attentats et crises avec le Pakistan ou la Chine : groupe « crise
interétatique » ci-dessous.

Classification : V-Dem classe l'Inde en autocratie électorale depuis 2018 environ (à vérifier dans le fichier OWID).

## Crises interétatiques — dates de mémoire, à confirmer sur sources primaires

Inde-Pakistan (marché : Sensex ; Pakistan source seulement) :
| Choc | Événement | Boule de neige |
|---|---|---|
| 26/05/1999 | Kargil : premières frappes aériennes indiennes | retrait pakistanais (juillet) |
| 13/12/2001 | Attentat contre le Parlement | mobilisation (opération Parakram) |
| 14/05/2002 | Kaluchak : attentat, les deux armées au bord de la guerre (épisode distinct, décision de l'auteur) | |
| 26/11/2008, soir | Attentats de Bombay (Bourse fermée le 27/11) — CONFUSION : crise financière | |
| 18/09/2016 | Attentat d'Uri | « frappes chirurgicales » (29/09) ; Modi sur l'Indus (26/09) |
| 14/02/2019 | Attentat de Pulwama | Balakot (26/02), combat aérien (27/02) |
| 27/01/2023 | L'Inde rend publique sa demande de modifier le traité de l'Indus, notifiée le 25/01 (tension diplomatique sans violence ; gardée par l'auteur). CORRIGÉ : choc = la publication | |
| 22/04/2025, après-midi | Attentat de Pahalgam, pendant la séance | traité de l'Indus suspendu (23/04), opération Sindoor (07/05), cessez-le-feu (10/05) |

Écarté : article 370 (05/08/2019), décision intérieure ; riposte pakistanaise (07/08) en boule de neige ; confondu avec
le passage du yuan au-dessus de 7.

Inde-Chine (marchés : Sensex, Shanghai, CSI 300, Hang Seng) — validés le 10/11/2026 :
| Choc | Événement |
|---|---|
| 26/06/2017 | Doklam : le ministère chinois des Affaires étrangères accuse les troupes indiennes (face-à-face commencé le 16-18/06) ; presse occidentale vers le 30/06 (Opex360) ; fin le 28/08 (Le Monde) |
| 10/05/2020 (dimanche) | Accrochages du lac Pangong (nuit du 05 au 06/05), reconnus par l'armée indienne le 10/05. CORRIGÉ : choc = la reconnaissance publique |
| 16/06/2020 | Galwan : 20 soldats indiens tués (nuit du 15 au 16), premier affrontement mortel depuis 1975, épisode distinct de Pangong (décision de l'auteur) ; interdiction des applications chinoises (29/06, boule de neige) |
| 12/12/2022 | Tawang (Yangtse) : accrochage du 09/12, rendu public le 12/12 |

## Chine (Shanghai Composite, 000001.SS, depuis 07/1997 ; contrôle : CSI 300, 000300.SS, depuis 03/2005) — dates confirmées le 11/11/2026, deux corrections

Crises :
| Choc | Type | Événement |
|---|---|---|
| 06/02/2012 | purge (succession) | Wang Lijun au consulat américain de Chengdu ; limogeage de Bo Xilai le 15/03 (boule de neige) |
| 29/07/2014 | purge | Enquête contre Zhou Yongkang, ancien membre du Comité permanent |
| 25/07/2023 | purge | Qin Gang démis par le Comité permanent, Wang Yi le remplace ; nouveaux chefs de la Force des fusées le 31/07 (boule de neige) |
| 24/10/2023 | purge | Li Shangfu démis (épisode distinct) |
| 17/10/2025 | purge | He Weidong et huit généraux exclus du Parti |
| 24/01/2026 (samedi) | purge | Enquête contre Zhang Youxia et Liu Zhenli (ministère de la Défense ; confirmée) |
| 24/05/2017 | dette | Moody's : A1 |
| 21/09/2017 | dette | S&P : A+ |
| 03/04/2025 | dette | Fitch : A — CONFUSION : droits de douane américains du 02/04 |

Défiance :
| Choc | Porté par | Événement |
|---|---|---|
| 25/04/1999 | peuple | Falun Gong à Zhongnanhai ; arrestations du 20/07 et interdiction du 22/07 (boule de neige ; CORRIGÉ : interdiction le 22/07) |
| 10/07/2022 | peuple | Déposants des banques rurales du Henan à Zhengzhou |
| 26/11/2022 (samedi) | peuple | Manifestations « feuilles blanches » après l'incendie d'Urumqi ; fin du zéro-COVID le 07/12 (boule de neige). Prélude : émeute de Foxconn à Zhengzhou (23/11), revendication de salaires et de niveau de vie, non retenue comme choc primaire (décision de l'auteur : émergence de revendications sociales sur les salaires et le niveau de vie, dont le plan quinquennal fait une priorité) |

Crises interétatiques (côté Chine ; détroit de Taïwan et Pelosi : liste de Taïwan) :
| Choc | Couple | Événement |
|---|---|---|
| 01/04/2001 | Chine–États-Unis | Collision de l'EP-3 près de Hainan |
| 09/04/2005 | Chine–Japon | Manifestations antijaponaises (manuels) |
| 10/09/2012 | Chine–Japon | Tokyo annonce l'achat des Senkaku (décision des ministres le 10/09, conseil des ministres le 11/09) ; émeutes antijaponaises des jours suivants (répercussions intérieures). CORRIGÉ : choc = l'annonce du 10/09 |
| 12/07/2016 | Chine–Philippines | Sentence arbitrale, mer de Chine méridionale |
| 04/02/2023 (samedi) | Chine–États-Unis | Ballon abattu |
| 17/06/2024 | Chine–Philippines | Récif Second Thomas |
| 14/11/2025 | Chine–Japon | Pékin déconseille le Japon après les propos de Takaichi sur Taïwan (07/11) |

Écartés : fin de la limite des mandats (25/02/2018) et 20e Congrès (22-24/10/2022), concentrations du pouvoir ;
guerre commerciale ; krach de 2015 ; Evergrande ; confinement de Shanghai ; Tiananmen (avant les données).

Comptage des défiances : borne basse (le régime efface la défiance des sources). Source : China Dissent Monitor
(Freedom House). Essai du 10/11/2026 : l'API publique de la page d'accueil (`api/dissent-overview/dissents`, la page
la charge en 30 requêtes) répond ; première page : 569 événements datés (date, province, lieu, type, groupe), du
2022-06-24 au 2026-06-08, non triés (2024 : 401) ; `last-start-date` renvoie 2022/05/14 (sens à établir) ; années
antérieures : absentes, jamais zéro. Licence et conditions de réutilisation à lire
avant tout connecteur.

## Hong Kong (Hang Seng, ^HSI, depuis 12/1986) — dates confirmées le 11/11/2026, sauf 31/08/2014 et 11/03/2021

Crises :
| Choc | Type | Événement |
|---|---|---|
| 10/03/2005 | chute (démission) | Démission de Tung Chee-hwa (santé, version officielle) |
| 31/08/2014 | mise sous tutelle | Décision du Comité permanent : candidats filtrés pour 2017 |
| 21/05/2020, soir | mise sous tutelle | Annonce de la loi de sécurité nationale ; promulgation (30/06) et fin du statut spécial américain (14/07) : boule de neige |
| 11/11/2020 | chute (destitution) | Quatre élus destitués ; démission collective des pro-démocrates |
| 11/03/2021 | mise sous tutelle | « Patriotes seulement » : refonte du système électoral |

Défiance :
| Choc | Porté par | Événement |
|---|---|---|
| 01/07/2003 | peuple | 500 000 manifestants contre l'article 23 ; retrait du projet le 05/09 (boule de neige) |
| 22/09/2014 | peuple | Grève des étudiants, début du mouvement des parapluies (date de l'auteur) ; gaz lacrymogènes et occupation du 28/09 (boule de neige) |
| 08/02/2016 (férié ; séance 0 le 11/02) | peuple | Émeute de Mong Kok |
| 09/06/2019 | peuple | Un million de manifestants contre la loi d'extradition ; 12/06 et 16/06 (boule de neige) |
| 24/11/2019 | peuple | Élections de district : victoire écrasante des pro-démocrates |

Écartés : retrait de Carrie Lam (04/04/2022), décision de Pékin, jeu d'ombres (décision de l'auteur) ; dégradations
de Fitch (06/09/2019, 20/04/2020) et de Moody's (20/01/2020), conséquences induites des manifestations ; krach du
23/10/1997 (attaque spéculative extérieure) ; rétrocession (01/07/1997, prévue).

## Turquie (BIST 100, XU100.IS, depuis 07/1997) — dates confirmées le 11/11/2026, une correction

Crises :
| Choc | Type | Événement |
|---|---|---|
| 19/02/2001 | crise au sommet | Querelle Sezer-Ecevit au Conseil de sécurité nationale ; flottement de la livre et crise bancaire (boule de neige) |
| 07/07/2002 (dimanche) | dissolution anticipée | Bahçeli exige des élections anticipées, la coalition se défait (démissions de ministres le 08/07) ; accord sur le scrutin du 03/11 le 16/07 (boule de neige). CORRIGÉ : choc le dimanche 07/07 |
| 27/04/2007, soir | coup (tentative : mémorandum) | « E-mémorandum » de l'armée (séance 0 le 30/04) ; annulation du premier tour (01/05) et élections anticipées (boule de neige). Type validé par l'auteur |
| 14/03/2008 | crise constitutionnelle | Demande de fermeture de l'AKP (rejetée le 30/07) |
| 17/12/2013 | crise gouvernementale | Rafle anticorruption ; démission de trois ministres le 25/12 (boule de neige) |
| 18/08/2015 | chute (formation) | Davutoğlu rend son mandat ; élections du 01/11 |
| 05/05/2016 | chute (démission) | Davutoğlu poussé au départ |
| 15/07/2016, soir | coup (tentative) | Séance 0 le 18/07 ; dégradation de S&P (20/07) et état d'urgence (boule de neige) |
| 06/05/2019, soir | élection contestée | Annulation de l'élection municipale d'Istanbul (7 voix contre 4) ; après la clôture, séance 0 le 07/05 |
| 27/01/2017 | dette | Fitch : BB+ |
| 14/06/2019 | dette | Moody's : B1 |
| 11/09/2020 | dette | Moody's : B2 |

Défiance :
| Choc | Porté par | Événement |
|---|---|---|
| 28/05/2013 | peuple | Gezi : début de l'occupation (date de l'auteur, cycle complet) ; assaut du 31/05 (boule de neige) |
| 07/06/2015 | peuple | L'AKP perd la majorité absolue |
| 31/03/2019 | peuple | Municipales : l'AKP perd Ankara et Istanbul |
| 23/06/2019 | peuple | Istanbul rejouée : victoire d'İmamoğlu (épisode distinct) |
| 31/03/2024 | peuple | Le CHP premier parti du pays, une première depuis 1977 |
| 19/03/2025 | peuple | Soulèvement après l'arrestation d'İmamoğlu ; l'arrestation elle-même, action judiciaire, n'est pas une crise (cohérence avec l'Inde et la Corée, décision de l'auteur) |
| 07/09/2025 (dimanche) | peuple | Manifestations après la mise sous administrateur du CHP d'Istanbul (02/09) ; rassemblement d'Ankara du 14/09 (boule de neige) |
| 26/05/2026 | peuple | Rassemblement d'Izmir appelé par Özel, dispersé aux gaz lacrymogènes, après l'éviction judiciaire de la direction du CHP (21/05) et l'entrée de la police au siège (24/05) ; rassemblement d'Ankara du 30/05 (boule de neige). Première date établie ; un rassemblement antérieur reste possible (Reuters, AP via Arab News, Al-Monitor) |

Crises interétatiques :
| Choc | Couple | Événement |
|---|---|---|
| 24/11/2015 | Turquie–Russie | Su-24 russe abattu ; sanctions russes (boule de neige) |
| 01/08/2018 | Turquie–États-Unis | Sanctions (affaire Brunson) ; effondrement de la livre le 10/08 (boule de neige) |
| 09/10/2019 | Turquie–Syrie, États-Unis | Opération « Source de paix » ; menaces de sanctions (14/10) |
| 27/02/2020, soir | Turquie–Syrie, Russie | Idlib : 33 soldats turcs tués (bilan annoncé dans la nuit ; séance 0 le 28/02) — CONFUSION : krach du COVID |
| 14/12/2020 | Turquie–États-Unis | Sanctions CAATSA (S-400) |

Tranché (logique par défaut, délégation de l'auteur du 10/11/2026) : 21/05/2026, la cour d'appel d'Ankara (36e chambre civile, mesure provisoire) annule le congrès du CHP de
2023, écarte Özgür Özel et ouvre le retour de Kılıçdaroğlu ; BIST 100 à plus de -6 % en séance, banques à plus de -8 %
(Reuters, Al Jazeera, Al-Monitor). Action judiciaire contre l'opposition : écartée comme crise ; le mouvement qui suit
est une défiance (26/05/2026, ci-dessus).

Écartés : gouverneurs de la banque centrale limogés (06/07/2019, 20/03/2021), décisions d'un gouvernement majoritaire ;
référendum de 2017 et présidentielle de 2023 (adhésion) ; Moody's du 23/09/2016 (conséquence induite du coup) ;
administrateurs judiciaires du CHP d'Istanbul (02/09/2025), action judiciaire (le mouvement qui suit : défiance).

## Taïwan (TAIEX, ^TWII, depuis 07/1997) — dates confirmées le 11/11/2026, sauf 27/06/2006

Crises :
| Choc | Type | Événement |
|---|---|---|
| 27/10/2000 (vendredi, annonce après la séance ; séance 0 le 30/10) | crise constitutionnelle | Arrêt de la 4e centrale nucléaire ; menace de révocation du président ; interprétation des grands juges (15/01/2001, boule de neige) |
| 19/03/2004, après clôture | élection contestée | Coups de feu sur Chen Shui-bian ; résultat du 20/03 (0,2 point) contesté, manifestations (boule de neige) ; séance 0 le 22/03 |
| 21/01/2025 (petit matin) | budget | Le Yuan législatif coupe et gèle une partie du budget 2025 (environ 6,6 %, record), après 20 heures de séance |

Défiance :
| Choc | Porté par | Événement |
|---|---|---|
| 18/03/2000 | peuple | Alternance : le KMT perd la présidence |
| 27/06/2006 | représentants | Motion de révocation de Chen, échouée (date : Bureau présidentiel, english.president.gov.tw/NEWS/2398, source fournie par l'auteur) |
| 12/08/2006 | peuple | Lancement de la campagne de signatures des « Chemises rouges » contre Chen Shui-bian : réaction effective, au-delà de la critique de presse, pivot du premier cycle (décision de l'auteur, 11/11/2026) ; sit-in du 09/09 (boule de neige) |
| 18/03/2014, soir | peuple | Tournesols : occupation du Yuan législatif |
| 29/11/2014 | peuple | Déroute du KMT aux locales ; démission du Premier ministre (boule de neige) |
| 16/01/2016 | peuple | Alternance : Tsai élue, le KMT perd le Parlement |
| 24/11/2018 | peuple | Déroute du DPP aux locales |
| 13/01/2024 | peuple | Le DPP perd la majorité au Parlement |
| 17/05/2024 | peuple | « Oiseaux bleus » contre les lois sur les pouvoirs du Parlement (premières manifestations ; 30 000 le 21/05, lois votées le 28/05 : boule de neige) |
| 26/07/2025 (samedi) | peuple | « Grand rappel » : les 24 révocations d'élus du KMT échouent, défiance envers le DPP qui soutenait la campagne (décision de l'auteur) |
| 26/12/2025 | représentants | Le Parlement engage la destitution de Lai (60-51), une première ; échec du vote le 19/05/2026 (56-50, 76 requis ; CNA, Focus Taiwan) : aboutissement |

Crises interétatiques (Taïwan–Chine ; exercices nommés seulement) :
| Choc | Événement |
|---|---|
| 09/07/1999 | Lee Teng-hui : « relations d'État à État » ; menaces de Pékin |
| 14/03/2005 | Loi anti-sécession |
| 02/08/2022 | Visite de Pelosi ; exercices du 04/08 (boule de neige) |
| 08/04/2023 (samedi) | « Joint Sword » |
| 23/05/2024 | « Joint Sword 2024A » |
| 14/10/2024 | « Joint Sword 2024B » |
| 01/04/2025 | Exercice commencé le 01/04, nommé « Strait Thunder 2025A » le 02/04 (choc : début de l'exercice ; l'événement compte d'abord, le nom ensuite s'il porte un message ; décision de l'auteur) |
| 29/12/2025 | « Justice Mission 2025 » (207 aéronefs en deux jours selon Taïwan) |

Aucun exercice nommé trouvé en 2026 (recherche du 10/11/2026 ; activité non nommée signalée par l'auteur en novembre) :
liste à compléter sur les communiqués du commandement du théâtre Est.

Mesure continue à essayer : l'archive des relevés SDR (`sdr_fft_daily`, `sdr_fft_hourly`, archivés par
`archive/sources.py`) et les comptes quotidiens d'aéronefs publiés par le ministère taïwanais de la Défense. Les
exercices nommés servent alors de vérité de terrain : le niveau SDR de la zone s'élève-t-il pendant ces exercices,
contre un placebo ? Profondeur de l'archive SDR à relever sur le serveur.

Écartés : arrestations de Chen Shui-bian (2008) et de Ko Wen-je (2024), actions judiciaires ; séisme du 21/09/1999 ;
crise du détroit de 1995-1996 (avant les données).

## Kazakhstan (approximations nommées : Halyk Bank, HSBK.IL, depuis 12/2006 ; Kazatomprom, KAP.IL, depuis 11/2018) — dates confirmées le 11/11/2026 ; heures lues sur la séance de Londres

Indice KASE absent de Yahoo. Deux titres cotés à Londres servent d'approximation, publiés sous leur nom, jamais
comme « l'indice » (décision de l'auteur, 10/11/2026). Canal de l'uranium : Kazatomprom contre Cameco (CCJ) et l'ETF
URA, déjà dans l'archive. Le site de la bourse KASE reste à revoir (outils et présentation, remarque de l'auteur).

Crises :
| Choc | Type | Événement |
|---|---|---|
| 19/03/2019, soir | chute (démission) | Démission surprise de Nazarbaïev ; intérim de Tokaïev |
| 05/01/2022 | chute (démission) | Démission du gouvernement, état d'urgence ; intervention de l'OTSC (06/01, boule de neige) |
| 17/02/2016 | dette | S&P : BBB → BBB- |

Défiance :
| Choc | Porté par | Événement |
|---|---|---|
| 26/05/2011 | peuple | Début de la grève des pétroliers d'Ozenmunaigas à Janaozen (vague commencée le 11/05 chez Ersai) (date de début, comme Gezi et les parapluies) ; massacre du 16/12/2011 (boule de neige) |
| 24/04/2016 | peuple | Atyraou, contre le code foncier ; moratoire du 05/05 (boule de neige) |
| 09/06/2019 | peuple | Manifestations le jour de la présidentielle anticipée |
| 02/01/2022 | peuple | Janaozen, contre le doublement du prix du GPL, extension au pays. La chute du gouvernement suit le 05/01 : crise distincte, cas limite du test du précurseur (trois séances ; décision de l'auteur) |

Écartés : fin de la limite des mandats (2007) et « Leader de la Nation » (2010), concentrations du pouvoir ; référendums
de 2022, du nucléaire (06/10/2024) et de la nouvelle Constitution (15/03/2026 : 87,15 % de oui, Kurultaï monocaméral,
vice-présidence, pouvoirs de nomination du président élargis ; Tengrinews, East Asia Forum), adhésion et concentration
du pouvoir ; élections du 23/08/2026 ; dévaluations du tenge (2014, 2015), décisions économiques.

## Confirmations (11/11/2026)

Méthode : chaque date donnée de mémoire est cherchée dans au moins une source datée (communiqué, agence, presse de
référence) ; les jours de scrutin sont ceux du calendrier électoral officiel. Une date non trouvée reste « à
confirmer » ; une date contredite est corrigée ici et dans la liste.

Allemagne — toutes confirmées :
- 22/05/2005 : Schröder et Müntefering annoncent des élections anticipées le soir de la défaite en Rhénanie-du-Nord-
  Westphalie (Mail & Guardian, 23/05/2005 ; Al Jazeera, 24/05/2005).
- 19/11/2017 : le FDP quitte les négociations « Jamaïque » peu avant minuit (CNBC, ING Think, 20/11/2017).
- 01/07/2018 : Seehofer offre sa démission dans la nuit (The Local, Al Jazeera, NPR, 01-02/07/2018).
- 05/02/2020 : Kemmerich élu au troisième tour, 45 voix contre 44 (Euronews/AP ; Clean Energy Wire).
- 15/11/2023 : la Cour constitutionnelle annule le transfert de 60 milliards au fonds climat (OSW, ING Think).
- 06/11/2024 : Scholz renvoie Lindner, fin de la coalition, le soir (Semafor, Irish Times).
- 08/01/2024 : début de la semaine d'action des agriculteurs (AP, Euronews).
- 06/05/2025 : Merz échoue au premier tour, 310 voix sur 316 requises (AP, Reuters).
- 06/09/2026 : AfD à 43,8 %, 39 sièges sur 83 (OSW, 07/09/2026 ; AP). Le « environ 44 % » de la liste est conservé.

Royaume-Uni :
- 22/02/2013, vendredi après clôture : Moody's, Aaa → Aa1 (CNN Money, Reuters via Business Standard). Confirmée.
- Non recherchés à part (faits de notoriété) : 18/04/2017, 24/05/2019, 28/08/2019, 29/10/2019, 05/07/2022,
  23/09/2022, 22/05/2024 ; jours de scrutin et 2026 sourcés à la création de la liste.

Japon :
- 31/05/2002 : Moody's abaisse de deux crans la note en monnaie locale, à A2 (Japan Times, 01/06/2002 ; VOA).
- 24/08/2011 : Moody's, Aa2 → Aa3 (Mail & Guardian, AsiaNews).
- 01/12/2014 : Moody's, Aa3 → A1 (ANSA ; historique des notes).
- 16/09/2015 : S&P, AA- → A+ (Reuters ; Japan Times, 17/09/2015).
- 08/04/1994 : Hosokawa annonce sa démission (CS Monitor ; Britannica) ; Hata Premier ministre le 28/04.
- 10/10/2025 : le Komeito quitte la coalition (Komeito, 11/10/2025 ; AP).
- 18/06/1993 : défiance votée contre Miyazawa (255-220), dissolution le jour même (CS Monitor, IPU).
- 12/09/2007 : Abe annonce sa démission (NPR, VOA, 12/09/2007).
- 01/09/2008, soir : Fukuda annonce sa démission (UPI, AP via Dawn).
- 02/06/2010 : Hatoyama annonce sa démission (CS Monitor, Japan Times).
- 14/11/2012 : Noda annonce la dissolution du 16/11 pendant le débat avec Abe (Tokyo Foundation, VOA).
- 03/09/2021 : Suga renonce (Wikipédia, élection du PLD 2021) ; 14/08/2024 : Kishida renonce (Al Jazeera, NPR).
- 07/09/2025 (dimanche) : Ishiba démissionne (AP, Semafor ; le Nikkei monte le 08/09).
- 27/01/2011 : S&P, AA → AA- (Japan Times, 28/01/2011 ; Marketplace).
- 19/01/2026 : Takaichi annonce la dissolution du 23/01 (AP, Al Jazeera).
- Jours de scrutin (calendrier officiel) : 30/08/2009, 16/12/2012, 27/10/2024, 20/07/2025.

Corée du Sud :
- 21/11/1997, 22 h 20 : Lim Chang-yuel annonce la demande d'aide au FMI (Hankyung ; CNN Money ; FMI).
- 12/03/2004 : destitution de Roh, 193-2 (Taipei Times, Washington Times) ; annulée le 14/05/2004 (Al Jazeera).
- 09/12/2016 : destitution de Park, 234-56 (Al Jazeera, Jurist) ; heure du vote non trouvée.
- 10/03/2017, matin : la Cour révoque Park, 8-0 (The Week, CS Monitor).
- 03/12/2024 : loi martiale déclarée à 22 h 27 (Wikipédia ; Carnegie : 22 h 23). CORRIGÉ : 22 h 25 dans la liste
  initiale ; la séance 0 (04/12) ne change pas.
- 02/05/2008 : premier rassemblement aux bougies, place Cheonggye (Korea Times).
- 04/04/2025 (révocation de Yoon) et 24/10/2016 (JTBC) : Korea Times, chronologie du 04/04/2025 ; non recherchés à part.
- 10/04/2024 : jour de scrutin, férié en Corée ; séance 0 le 11/04 (CORRECTION de la séance 0).

Inde :
- 28/11/1997 : le Congrès retire son soutien, Gujral démissionne le jour même (Britannica ; Deseret News, 29/11/1997).
- 14/04/1999 (mercredi) : l'AIADMK passe à l'opposition ; confiance perdue d'une voix le 17/04 (Reuters via Sunday
  Times de Colombo, 18/04/1999 ; The Quint).
- 27/01/2004, soir : recommandation de dissolution (Business Standard et domain-b, 28/01/2004) ; dissolution le
  06/02 (Al Jazeera, Dawn). CORRECTION : le choc est l'annonce.
- 08/07/2008 : la gauche retire son soutien (Business Standard, 09/07/2008 ; Oneindia).
- 18/09/2012 : le TMC quitte l'UPA (Al Jazeera, 18/09/2012 ; Tribune, 19/09/2012).
- 01/06/2020, soir : Moody's, Baa2 → Baa3 (Business Standard, 20 h 21 IST ; séance 0 le 02/06).
- 13/05/2004 : résultats ; Sensex -6,1 % le 14/05, -11,1 % le 17/05 (réponse au Parlement, eparlib).
- 05/04/2011 : début du jeûne d'Anna Hazare (Daily Star ; URI).
- 20/07/2018 : motion de censure du TDP, débattue et rejetée le jour même, 135-330 ; date d'admission (18/07 de
  mémoire) non trouvée.
- 26/07/2023 : motion admise (Business Standard, Deccan Chronicle). CORRECTION proposée : choc = le dépôt admis ;
  par cohérence, 2018 devrait suivre la même règle (admission), à valider.
- 10-11/12/2019 : début des manifestations en Assam (Scroll, Tribune) ; Jamia le 15/12 (Al Jazeera). CORRECTION.
- 26/11/2020 : début de « Delhi Chalo » (Down To Earth).
- Jours de scrutin : 16/05/2014 et 04/06/2024 (dépouillements, calendrier de la Commission électorale).

Chine (en cours) :
- 06/02/2012 : Wang Lijun au consulat de Chengdu (Wikipédia ; Time donne le 07/02) ; 15/03/2012 : Bo Xilai démis (NPR).
- 29/07/2014 : enquête contre Zhou Yongkang annoncée par Xinhua (China Daily, Al Jazeera).
- 24/10/2023 : Li Shangfu démis (Al Jazeera, NBC). Qin Gang : démis en juillet 2023 (25/07 de mémoire, non trouvé) ;
  Force des fusées (31/07) : non confirmé.
- 17/10/2025 : He Weidong et huit généraux exclus (ministère de la Défense, via Caixin et SCMP).
- 24/01/2026 : enquête contre Zhang Youxia et Liu Zhenli (ministère de la Défense, via SCMP, Dawn, Washington Times).
- 24/05/2017 : Moody's, Aa3 → A1 (Philstar, Asia Times ; 23/05 heure américaine) ; 21/09/2017 : S&P, AA- → A+ (Reuters
  via Business Standard, Caixin).
- 03/04/2025 : Fitch, A+ → A (Bloomberg, Business Standard) ; prévisions antérieures aux droits de douane du 02/04,
  confusion de marché maintenue.
- 25/04/1999 : Zhongnanhai, environ 10 000 personnes (Human Rights Watch, 2002) ; interdiction le 22/07/1999 (HRW).
  CORRECTION de la boule de neige.
- 10/07/2022 : déposants du Henan devant la Banque populaire à Zhengzhou (RFA, Fortune).
- 09/04/2005 (samedi) : marche antijaponaise à Pékin (Japan Times, Al Jazeera) ; manuels approuvés au Japon le 05/04.
- 10/09/2012 : décision d'achat des Senkaku annoncée (CS Monitor, VOA, 10/09/2012) ; conseil des ministres le 11/09
  (kantei.go.jp). CORRECTION : choc le 10/09.
- 14/11/2025, tard le vendredi (heure de Pékin) : avis aux voyageurs contre le Japon (Reuters via Dawn, The Star) ;
  séance 0 le 17/11.
- Non recherchés à part (faits de notoriété) : EP-3 (01/04/2001), sentence arbitrale (12/07/2016), ballon (04/02/2023),
  Second Thomas (17/06/2024), feuilles blanches (26/11/2022).

Remarque générale : la séance 0 est lue dans la série de prix (première séance au jour du choc ou après) ; les
week-ends et jours fériés (01/07 à Hong Kong, jours de scrutin en Corée) sont donc traités d'eux-mêmes. Seule
l'heure compte quand le choc tombe un jour de séance (avant ou après la clôture).

Hong Kong :
- 10/03/2005 : Tung remet sa démission (info.gov.hk, 10/03/2005 ; VOA) ; acceptée le 12/03.
- 21/05/2020, soir : projet de loi de sécurité nationale annoncé ; Hang Seng -5,56 % le 22/05 (Al Jazeera, Fortune).
- 11/11/2020 : quatre élus destitués après la décision du Comité permanent ; démission collective le 12/11 (CNBC,
  HKFP).
- 22/09/2014 : début de la grève des cours (Washington Times, 22/09/2014 ; HKU).
- 08/02/2016, nuit : émeute de Mong Kok, Nouvel An lunaire (Refworld, Jordan Times).
- Non trouvés dans cette passe : décision du Comité permanent du 31/08/2014 et refonte électorale du 11/03/2021
  (dates de notoriété, à citer sur le texte des décisions).

Turquie :
- 19/02/2001 : querelle au Conseil de sécurité nationale ; Bourse -14,6 % le jour même (WSWS ; Al Bawaba ; AA).
- 07/07/2002 (dimanche) : Bahçeli demande des élections anticipées (Oxford Business Group ; Al Bawaba). CORRECTION
  du jour du choc (08/07 dans la liste initiale ; séance 0 inchangée).
- 27/04/2007, 23 h 20 : « e-mémorandum » (Daily Sabah ; Hürriyet Daily News).
- 14/03/2008, 16 h 30 : acte d'accusation contre l'AKP (Hürriyet) ; pendant la séance de l'époque.
- 18/08/2015, tard : Davutoğlu rend le mandat (Hürriyet Daily News, Al Jazeera) ; élections convoquées le 24/08.
- 05/05/2016 : Davutoğlu annonce son départ (AP via Washington Times ; Dawn).
- 06/05/2019, soir : annulation de l'élection d'Istanbul (VOA ; Reuters, livre à 17 h 30 GMT).
- 27/01/2017 (vendredi) : Fitch, BBB- → BB+ (Reuters via Jerusalem Post) ; 11/09/2020 : Moody's, B1 → B2 (Bloomberg) ;
  Moody's B1 en juin 2019 (tableau d'intellinews), jour exact non trouvé.
- 27/02/2020 : frappe d'Idlib, bilan dans la nuit (Al Jazeera, 28/02/2020 ; NPR).
- 07/09/2025 (dimanche) : blocus policier du siège du CHP d'Istanbul, foule dispersée le soir ; entrée de
  l'administrateur le 08/09 (Medyascope, Al-Monitor). Défiance confirmée.
- Non recherchés à part (faits de notoriété) : Gezi (28/05/2013), rafle du 17/12/2013, coup du 15/07/2016, Su-24
  (24/11/2015), sanctions Brunson (01/08/2018), « Source de paix » (09/10/2019), CAATSA (14/12/2020), arrestation
  d'İmamoğlu (19/03/2025).

Taïwan :
- 27/10/2000 (vendredi) : arrêt de la 4e centrale annoncé ; les analystes attendent la baisse pour la séance suivante
  (Taipei Times, 30/10/2000 ; Taiwan Communiqué).
- 20-21/01/2025 : budget coupé et gelé en troisième lecture au petit matin du 21/01 (Taipei Times, Focus Taiwan).
- 17/05/2024 : début des manifestations des « Oiseaux bleus » (Wikipédia ; Taiwan FactCheck Center pour le 21/05).
- 09/09/2006 : sit-in des Chemises rouges (VOA, 09/09/2006) ; campagne lancée le 12/08 (China Daily).
- 27/06/2006 : la motion de révocation échoue « en juin » (China Daily) ; jour exact non trouvé.
- Non recherchés à part (faits de notoriété ou jours de scrutin) : 19/03/2004, Tournesols (18/03/2014), scrutins de
  2000, 2014, 2016, 2018, 2024, « grand rappel » (26/07/2025), crises du détroit nommées.

Kazakhstan :
- 26/05/2011 : grève d'Ozenmunaigas (base de Swarthmore) ; vague commencée le 11/05 (Ersai) ; fin le 16/12 (HRW).
- 24/04/2016 (dimanche) : Atyraou ; moratoire et démission du ministre de l'Économie le 05/05 (The Diplomat, HRW).
- 17/02/2016 : S&P, BBB → BBB- (communiqué repris par KASE).
- 19/03/2019, 19 h heure d'Astana (13 h GMT) : discours de démission de Nazarbaïev (inform.kz ; AP). Pendant la
  séance de Londres : la séance 0 de Halyk Bank et Kazatomprom est le 19/03 (approximations cotées à Londres).
- 02/01/2022 (dimanche) : début des manifestations à Janaozen ; démission du gouvernement le 05/01 (The Diplomat,
  Times of Oman).
- 09/06/2019 : manifestations le jour de la présidentielle ; non recherché à part.

Crises interétatiques :
- 27/01/2023 : la notification indienne du 25/01 sur le traité de l'Indus est rendue publique (India TV, Business
  Today, Business Standard, 27/01/2023). CORRECTION.
- 10/05/2020 : l'armée indienne reconnaît les accrochages de Pangong (nuit du 05 au 06/05) et de Naku La (09/05)
  (Wikipédia, chronologie ; GlobalSecurity). CORRECTION.
- 01-02/04/2025 : exercice commencé le 01/04, nommé « Strait Thunder-2025A » le 02/04 (USNI, Global Taiwan Institute).
- 22/04/2025 : attaque de Pahalgam entre 13 h et 14 h 45 IST environ, pendant la séance (Al Jazeera ; The Week).
- 14/02/2019 : attentat de Pulwama vers 15 h 15 IST, quinze minutes avant la clôture.
- 29/12/2025 : « Justice Mission 2025 » (Washington Times ; Jamestown), confirmé plus haut.
- Non recherchés à part (faits de notoriété) : Kargil (26/05/1999), Parlement (13/12/2001), Kaluchak (14/05/2002),
  Bombay (26/11/2008), Uri (18/09/2016), Galwan (15-16/06/2020), Tawang (12/12/2022), Lee Teng-hui (09/07/1999), loi
  anti-sécession (14/03/2005), Pelosi (02/08/2022), « Joint Sword » (08/04/2023, 23/05/2024, 14/10/2024). Doklam : date
  de la publicité de l'affaire (fin 06/2017) non trouvée.

Compléments de l'auteur (11/11/2026) et vérifications :
- Turquie, Moody's B1 : l'auteur proposait le 07/06/2019 (déduit d'un article de turquie-news.com) ; les sources
  datent l'action du vendredi 14/06/2019 après la clôture (Reuters via Yahoo, intellinews « Weekend whammy », Gulf
  Times). Le 14/06 est conservé.
- Corée, 09/12/2016 : le « 4 h 10 » de Wikipédia date le dépôt de la motion (03/12, 4 h 10 du matin), pas le vote ;
  vote ouvert à 15 h (Wikipédia).
- Doklam : accusation chinoise publique le 26/06/2017 (porte-parole Geng Shuang, mfa.gov.cn ; Daily Pakistan,
  27/06/2017) ; l'auteur signale la presse occidentale vers le 30/06 (Opex360) et la fin le 28/08 (Le Monde). Choc
  proposé : le 26/06, première publication.
- Hong Kong : 31/08/2014, décision du Comité permanent annoncée par Chine nouvelle (CNews, 31/08/2014, source de
  l'auteur) ; 11/03/2021, décision de l'Assemblée nationale populaire, annexes promulguées le 30/03 (auteur).
- Qin Gang : démis le mardi 25/07/2023 par le Comité permanent (AP via PBS, Semafor, RFA, 25/07/2023) ; l'auteur
  indiquait le 27/07 (article de franceinfo). Le 25/07 est conservé.
- Force des fusées : le 31/07/2023, Xi nomme Wang Houbin et Xu Xisheng à la tête de la Force des fusées de l'APL
  (forces nucléaires et de missiles), Li Yuchao écarté (RFA, 31/07/2023 ; Asia Times). Sans lien avec le lanceur
  spatial « Longue Marche » frappé par l'orage du 27/07 que l'auteur a trouvé dans ses recherches.
- Manipur : violences entre Meitei et Kuki depuis le 03/05/2023 (résolution du Parlement européen du 13/07/2023,
  2023/2781(RSP), JO C/2024/4009) ; hors des types de crise, la motion du 26/07/2023 reste le choc.
