# Grandes guerres et canaux mondiaux : test prospectif

Protocole fixé le 15/11/2026, avant tout choc, sur les décisions de l'auteur du même jour. Le module
`Flask/modules/archive/war_channels_prospective.py` en est la lecture exacte ; le registre des chocs est
`Flask/modules/archive/registers/war_shocks.csv`. Les résultats s'ajouteront sous l'addendum 111 de l'audit, sans
modifier ce texte.

## Origine

Après les 15 grandes guerres de l'étude par canaux (2003-2026, liste C2b de `conflict_channels.md`), trois canaux
allaient dans le sens attendu : le VIX (médiane +6,9 % à 5 séances, 9/15, permutation 0,019), l'ETF de défense ITA
(+1,5 %, 11/15, 0,066), le franc suisse (EUR/CHF -0,36 %, 9/15, 0,017, seul soutenu par la règle). Après les 32 crises
interétatiques régionales, rien. L'hypothèse est née de ces données : elles ne peuvent pas la valider. Le test porte
donc sur des chocs à venir.

Remarques de l'auteur (15/11/2026) :
- même classée en crise, une situation reste le plus souvent un plateau d'équilibre que les États cherchent à préserver
  (positions attentistes, logiques de bloc, ambiguïté stratégique) ; la rupture vient d'un effet « boule de neige » des
  alliances, selon le poids économique des alliés qui s'en mêlent, ou d'un événement déclencheur ;
- les belligérants frappent les alliés régionaux extérieurs à leur alliance qui sont des fournisseurs critiques de leurs
  opposants directs : il s'agit d'oblitérer les sources d'approvisionnement, ou au moins les flux logistiques (pétrole
  roumain puis soviétique de l'Allemagne nazie). Cela dépasse le cadre strict de la guerre : ce sont les
  infrastructures qui comptent, pas les morts ;
- le système est supposé apprendre de ses réussites et de ses erreurs : ce test en est un cas ;
- le projet est réputé continuer après la fermeture du site ; si le système est mis en veille, les chocs de la période
  sont inscrits à la main, en rattrapage.

Le brouillon du 15/11 proposait deux autres définitions, écartées : « l'entrée en guerre mesurée » datée par la mesure
(elle arrive 4 à 8 semaines après le choc : la fenêtre de 5 séances serait passée) et le « sursaut de presse dans une
guerre mesurée » (il saisit surtout des guerres locales, comme les 32 crises régionales pour lesquelles l'étude a déjà
répondu).

## W1. Question

Un choc de guerre majeure déplace-t-il, au-delà de l'ordinaire et à 5 séances, le VIX (hausse), l'ETF de défense ITA
(hausse) et le franc suisse (EUR/CHF en baisse) ; et, pour une attaque sur l'approvisionnement, le Brent et le gaz
naturel européen (TTF, hausse) ? Ce sont les canaux de l'hypothèse. Les autres canaux de C3 (or, yen, dollar, actions
mondiales, change des parties) et le gaz américain (Henry Hub, peu exporté) sont mesurés et publiés, hors règle.

Le gaz (décision de l'auteur du 15/11/2026, avant toute inscription) : il fait les engrais azotés, dont le système
surveille l'approvisionnement, et le TTF fixe le prix du GNL que visent les attaques du Golfe. Il n'est pas un canal de
l'étude par canaux ; il entre ici seulement. Séries : `TTF=F` (contrat « Dutch TTF » du NYMEX chez Yahoo, en euros,
séances depuis le 23/10/2017, essayé le 15/11/2026, ajouté à l'archive des prix) et `NG=F` (archivé) ; clôture : fin de
la journée de New York, comme le Brent.

## W2. Chocs

Tout en UTC ; un choc compte à partir du 16/11/2026 00:00 UTC. Trois populations, lues à part.

### W2a. Ouverture d'hostilités

Un acte armé public d'un État, ou d'une autorité de fait qui contrôle un territoire (Hamas à Gaza, Houthis au Yémen),
contre le territoire, les dirigeants ou les forces sur leur sol d'un autre État, de l'une des quatre sortes suivantes :
- `invasion` : invasion ou offensive terrestre à travers une frontière, prise armée d'un territoire ;
- `frappes` : frappes aériennes, de missiles ou de drones sur le territoire de l'autre État ;
- `dirigeant` : frappe qui tue un haut responsable d'un État ;
- `attaque_territoriale` : attaque massive d'une autorité de fait sur le territoire d'un État.

L'attaquant ou la cible est un État doté de l'arme nucléaire (États-Unis, Russie, Chine, France, Royaume-Uni, Inde,
Pakistan, Israël, Corée du Nord) ou un grand producteur d'hydrocarbures : au moins 2,5 % de la production mondiale de
pétrole ou de gaz en 2024 (Our World in Data, energy-data, d'après l'Energy Institute ; téléchargé le 15/11/2026) :
États-Unis, Russie, Arabie saoudite, Canada, Iran, Irak, Chine, Brésil, Émirats arabes unis, Koweït, Qatar, Australie,
Norvège.

N'en sont pas : les incidents de frontière sans armes à feu ou sans frappe (Galwan), un appareil abattu isolé (Su-24),
les exercices, les sanctions, les attentats d'un groupe qui ne contrôle aucun territoire, une frappe sur les forces d'un
État hors de son sol (Idlib, 2020) et la reprise des hostilités après un cessez-le-feu dans la même guerre (relève de
l'option B, désescalade, sous son propre protocole).

### W2b. Attaque sur l'approvisionnement

Un acte armé public (frappe, sabotage revendiqué ou attribué, saisie) d'une partie à un conflit armé contre :
- `energie` : une infrastructure d'approvisionnement énergétique (production, traitement, raffinage, terminaux
  d'exportation, oléoducs, gazoducs, GNL) d'un grand producteur de la liste de W2a ; ou
- `flux` : un flux logistique (navires marchands, ports, passage) d'un détroit des routes du LSI (Ormuz, Suez avec
  Bab-el-Mandeb et le golfe d'Aden, Malacca, Bosphore, Panama ; `omega_zones.CHOKEPOINT_ZONES`).

Aucun seuil de morts : une frappe sans victime sur un terminal compte.

### W2c. Entrée en guerre mesurée

Un pays de la liste ACLED de l'indice de conflit franchit le seuil de guerre des points chauds au mois M : 1 000 morts
de violence politique ou plus sur les 12 mois jusqu'à M, moins sur les 12 mois jusqu'à M-1 (séries ACLED, mois complets
seulement, au sens de `last_complete_month` ; une série qui ne couvre pas 13 mois n'est pas lue). Le choc est la création
de la première histoire de conflit de l'Oracle dans ce pays, en M-1 ou en M, après au moins 28 jours sans histoire de
conflit dans le pays (environ 20 séances). Sans une telle histoire, l'entrée est publiée « non datable », hors lecture.
La mesure ne date rien : elle confirme après coup, sans jugement.

### W2d. Un choc par épisode

Les actes du même attaquant contre la même cible (ou le même détroit) dans les 24 h sont un seul choc. Un nouveau choc
de la même paire exige 90 jours sans acte armé de l'attaquant contre la cible. Chaque sens d'une paire est distinct
(Iran contre Israël, Israël contre Iran). Dans C2b, les chocs distincts d'une même paire et d'un même sens sont espacés
d'au moins 171 jours (Iran contre Israël, du 13/04 au 01/10/2024) : tout seuil plus court les reproduit ; 90 jours (un
trimestre) est retenu, fixé ici avant tout choc. La reprise de la fin juin 2026 est écartée par la règle du cessez-le-feu
de W2a, non par ce seuil.

Contrôle rétrospectif (hors protocole, test `test_the_criteria_would_have_kept_the_fifteen_wars_of_c2b`) : les 15
guerres de C2b remplissent ces critères (Abqaiq et la mer Rouge en W2b, les frappes américaines et israéliennes du
28/02/2026 comme un seul choc). Aucune des 32 crises régionales n'est une ouverture au sens de W2a, à la lecture de
leurs libellés (incidents de frontière, appareils abattus, exercices, sanctions, attentats, frappe sur des forces hors de
leur sol ; l'offensive turque en Syrie de 2019 n'a ni État doté de l'arme nucléaire ni grand producteur parmi
l'attaquant et la cible) ; cette lecture n'est pas automatisée. La frappe israélienne près d'Ispahan du 19/04/2024, que
C2b ne compte pas, n'a pas été revendiquée par Israël : elle n'entrerait que si le gouvernement iranien l'avait
publiquement attribuée, ce qui n'a pas été vérifié.

### W2e. Inscription

- Revue mensuelle exhaustive, dans le mois qui suit : les histoires de conflit de l'Oracle du mois et le bulletin
  mensuel CrisisWatch de l'International Crisis Group ; chaque acte qui remplit W2a ou W2b est inscrit, aucun n'est
  choisi. Une inscription peut aussi se faire au fil de l'eau. Aide à la lecture :
  `python -m Flask.modules.archive.war_review AAAA-MM` (histoires du mois et leurs titres, avec un tri préalable qui
  signale les mots d'infrastructure, les détroits, les mots d'ouverture et les pays du critère ; il ne décide de rien,
  et les histoires non signalées restent à lire).
- Une ligne : population, instant UTC (`AAAA-MM-JJ HH:MM`, ou le jour seul si l'heure n'est pas établie à l'heure près :
  minuit du jour local du lieu, colonne `fuseau`, règle de P4), attaquant et cible (codes ISO 3166-1 alpha-2 ; une
  autorité de fait prend le code de son territoire), critère, détroit, libellé, sources datées, date d'inscription.
- L'attaquant est celui qui revendique l'acte, à défaut celui que désigne publiquement le gouvernement de la cible. Une
  attribution non établie laisse la ligne hors du test (règle 8 de REGLES_DU_PROJET.md : une indication absente vaut mieux qu'une
  fausse).
- L'inscription est un commit du dépôt : sa date est prouvée. Une inscription tardive (rattrapage d'une mise en veille)
  est permise, car les critères ne regardent jamais les marchés ; le nombre d'inscriptions postérieures à la clôture de
  la séance 5 du VIX est publié avec chaque lecture (`inscribed_after_session_5`).
- Le module écarte, avec sa raison, toute ligne qui ne remplit pas les critères vérifiables (population, critère,
  attaquant, date, sources, nucléaire ou producteur, détroit) et applique W2d entre les lignes inscrites. La nature de
  l'acte et les 90 jours de silence hors registre sont vérifiés par l'inscripteur sur ses sources.

W2c ne s'inscrit pas : il se calcule au moment de la lecture, sur les séries ACLED et la base de l'Oracle du serveur.

## W3. Règle

Celle de l'étude par canaux (C4, miroir de P7) : base (dernière clôture de chaque série avant le choc, à sa propre heure
UTC, C2c), fenêtres de 1, 5 et 20 séances, placebo des fenêtres de 5 séances dont la base est à plus de 20 séances de
tout choc connu (ceux de l'étude et ceux du test), majorité dans le sens attendu et médiane au-delà du 75e centile
(hausse attendue) ou en deçà du 25e (baisse attendue), intervalle bootstrap (2 000 tirages, graine 20261111),
probabilité de permutation et nombre de canaux soutenus attendu sans aucun effet.

Lecture d'une population quand au moins 10 de ses chocs ont leur fenêtre de 20 séances écoulée ; pas avant : le module
refuse de calculer et répond « en attente ». L'échantillon décisif est celui des 10 premiers chocs écoulés, dans l'ordre
chronologique ; les suivants sont publiés à part, hors règle. Pas de relecture jusqu'à ce que le test passe.

## W4. Usage

- Canal de l'hypothèse soutenu : proposition à l'auteur de rendre le poids conflit → marchés aux liens d'un choc de
  cette population vers ce canal. Le VIX et le Brent sont des nœuds du graphe d'OMEGA ; l'ETF de défense et le franc
  suisse n'en sont pas (les ajouter serait un changement à part). Le graphe ne reconnaît aujourd'hui ni une ouverture
  d'hostilités ni une attaque sur l'approvisionnement : l'usage demanderait aussi que l'Oracle les reconnaisse, autre
  changement à part.
- Non soutenu : rien ; le poids reste retiré.
- Toute modification est une décision datée, consignée dans la table des dates de bascule de l'audit, appliquée aux
  deux moteurs du Trade-Bot.

## Choix faits à l'écriture, validés par l'auteur le 15/11/2026

Validés avant la première ligne du registre et avant toute lecture de données : aucun n'est un ajustement sur les
résultats.
1. Les attaques sur l'infrastructure propre de l'adversaire direct (frappes ukrainiennes sur les raffineries russes)
   sont comprises dans W2b : elles visent ses sources d'approvisionnement. Une campagne continue ne produit qu'un choc
   (W2d).
2. Le Brent et le gaz européen sont les canaux ajoutés pour W2b (décision de l'auteur du 15/11/2026 pour le gaz ; la
   première rédaction l'écartait à tort, en disant le gaz absent de l'archive : le Henry Hub y était).
3. Le seuil de 2,5 % de la production mondiale pour « grand producteur ».
4. Les 90 jours de W2d.
