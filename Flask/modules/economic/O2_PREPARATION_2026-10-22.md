# O2 — dossier de préparation (22/10/2026, pour la séance du soir)

Objet d'O2 (plan révisé validé le 22/10/2026) : le **câblage** du graphe OMEGA. O0 a rendu vraies les sorties, O1 les
preuves ; O2 refait les chemins par lesquels une preuve atteint un actif. Rien n'est codé : ce dossier inventorie ce
qu'O2 touche, propose une règle pour chaque point et liste les décisions qui reviennent à l'auteur.

État du serveur au départ (contrôle O1, 07:15–07:34) : 9 sources actives, LSI périmé, **aucun actif avec un sens**
(ni « intelligence » ni complet), donc v1 sans position directionnelle et v2 à 0,75 × tables (décision (a)).

## 1. Ce que le code fait aujourd'hui (références `Flask/lib/omega_graph.py`)

| # | Lien | Code | Défaut |
|---|---|---|---|
| C1 | LSI → **tous** les nœuds `flux_*` | l. 2584-2592 | Le commentaire dit « même région/matériau », le code relie tout ; poids plancher 0,45. C'est le chemin Gaza → LSI → tous les flux (constat N1). |
| C2 | Événement → LSI | l. 2594-2606 | Tout événement de type `conflict_escalation` (ou dont le libellé contient « oil », « détroit »…) rejoint le LSI, où qu'il se produise ; poids plancher 0,60. Gaza et Israël y entrent sans corridor. |
| C3 | LSI → Fear & Greed, carry, cascade, régime | l. 2544-2582 | Planchers 0,45 à 0,55 : le lien pèse au moins cela même quand le LSI est bas. |
| C4 | Liens entre indices du Quant-Lab (carry, cascade, corrélations, régime, obligations) | l. 2355-2671 | 20 planchers de 0,45 à 0,60 sur les mêmes formules `max(plancher, valeur × k)`. |
| C5 | Valeurs par défaut `.get('value', 0.3/0.5/0.6)` | 30 lectures, l. 692-2784 | Tous les nœuds sont créés avec une valeur : le défaut ne joue presque jamais, mais il contredit la règle 3 de `REGLES_DU_PROJET.md` et masquerait une absence. |
| C6 | Doublons d'une même histoire | événements Oracle `evt_7023` « Conflit à Gaza », `evt_7024` « Conflit en Israël » | Deux sources à 0,9 pour une seule guerre : la preuve est comptée deux fois (puis encore par chemins multiples, constat N3, traité en O3). |
| C7 | Événement = niveau, pas variation | l. 760-785 | `delta` = confiance de l'Oracle (0,9) pendant 30 jours : une guerre ancienne pèse autant qu'une escalade du jour. |

Les six planchers des l. 696-724 servent seulement à la taille d'affichage des nœuds : hors du calcul, ils restent.

Ce qui existe déjà et peut servir : `_LINKED_REGIONS` (`Flask/lib/intelligence_engine.py`, l. 181) relie Israël, Gaza,
Liban, Iran… et les détroits à leurs pays riverains ; les corridors du LSI (`logistics_stress_index.py`, l. 56)
déclarent leurs routes (CN_EU : Malacca, Suez ; ME_EU : Hormuz, Suez ; RU_EU : Bosphore…) ; les nœuds `flux_*` portent
leurs régions (EU27, ASIAPAC, AMERICAS).

## 2. Propositions

**P1 — Table des zones** (un module, une source de vérité, remplace `_LINKED_REGIONS`) : chaque zone a un nom, ses
pays et lieux (FR/EN, avec les variantes déjà gérées par le vocabulaire commun), et les détroits qu'elle borde.
Première liste : Israël-Palestine (Israël, Gaza, Cisjordanie), Liban-Syrie, Golfe (Iran, Irak, pays du Golfe →
Hormuz), mer Rouge (Yémen, Érythrée, Djibouti → Bab-el-Mandeb, Suez), Égypte (→ Suez), mer Noire (Ukraine, Russie,
Turquie → Bosphore), Asie du Sud-Est (→ Malacca), Taïwan-mer de Chine, Cachemire, Sahel, Corne de l'Afrique,
Amérique centrale (→ Panama).

**P2 — Dédoublonnage** : les événements d'une même zone et d'un même type forment une seule source, de preuve égale
à la plus forte (pas la somme). Gaza + Israël → une source « Israël-Palestine » à 0,9.

**P3 — Conflit → LSI seulement sur un corridor** : un événement rejoint le LSI (ou mieux, le **détroit** concerné) si
sa zone borde un détroit d'une route de corridor. Le lien va à `lsi_chokepoint_*` / `lsi_corridor_*`, pas au LSI
agrégé.

**P4 — LSI → flux seulement par région** : un corridor relie les flux de sa région de destination (CN_EU, ME_EU,
RU_EU, BR_EU, US_EU → EU27 ; CN_US → AMERICAS ; ME_Asia → ASIAPAC). Le LSI agrégé ne relie plus aucun flux
directement.

**P5 — Fin des planchers et des défauts** : poids = valeur × coefficient, sans plancher ; un nœud sans valeur ne crée
pas de lien. Les coefficients restent ceux du code (classe C), publiés tels quels.

**P6 — Fraîcheur de l'événement** : la preuve d'un événement décroît avec son âge (demi-vie à fixer), ou ne compte que
sur une variation de sa persistance. À défaut, une guerre de 30 jours reste une « nouvelle » chaque balayage.

**P7 — Chaînes incomplètes signalées** : chaque direction publiée dit par quels liens elle passe ; un chemin qui
traverse un nœud sans valeur ou un lien d'association est marqué « incomplet ».

**Mesure avant/après** (comme en O1) : rejouer l'export du graphe réel sur l'ancien et le nouveau câblage — nombre de
sources, de chemins, d'actifs avec un sens — et donner la commande de contrôle du serveur.

## 3. Questions pour l'auteur

1. **Gaza-Israël et Suez** : la guerre de Gaza touche le commerce par la mer Rouge, mais via les Houthis. Faut-il
   qu'Israël-Palestine borde Suez/Bab-el-Mandeb dans la table des zones (lien direct), ou que seul un événement
   « mer Rouge / Yémen » atteigne le corridor (lien par l'acteur réel) ? Je recommande la seconde option.
2. **Liste des zones** (P1) : à compléter ou corriger de votre connaissance du terrain (Sahel, Corne, Caucase…).
3. **Fraîcheur des événements** (P6) : demi-vie (7 jours ? 14 ?) ou variation de persistance seulement ?
4. **Matériau en plus de la région** (P4) : un corridor pétrolier (ME_*) doit-il ne toucher que les flux énergie, et
   un corridor manufacturier (CN_*) les métaux et terres rares ? Les corridors ne déclarent pas aujourd'hui ce qu'ils
   transportent ; il faudrait l'ajouter (référence statique sourcée).
5. **Radio** : relier les anomalies radio à des actifs seulement par zone et après examen du détecteur (une hausse
   de puissance seule peut venir de l'ionosphère), ou les laisser non reliées en O2 ? Je recommande de les laisser
   non reliées en O2.
6. **Calendrier** : O2 change les entrées des deux moteurs ; déploiement après la clôture américaine (22 h), daté
   dans l'audit, comme les lots précédents.

## 4. Hors d'O2 (rappel)

O3 : agrégation (une preuve par source, combinaison noisy-OR, composantes publiées, double comptage par chemins
multiples N3). O4 : importance structurelle par poids économique mesuré (parts de production, HHI). Défauts relevés en
chemin et non traités : branche « ≥ 5 signaux d'anticipation » inatteignable (`compute_risk_level`), boost de
l'Archiviste qui ignore le signe, requête `_rss_query` de l'Oracle (`params=()` avec `LIKE '%sanction%'`).

## 5. Causalités à instruire (échanges avec l'auteur, 22/10/2026 au soir)

Rien de ceci n'est câblé. Chaque lien entre dans le graphe seulement s'il est mesuré ou s'il repose sur une référence
sourcée et millésimée (règles du REGLES_DU_PROJET.md).

### O4 — l'importance d'un matériau n'est pas son marché

- **Complémentarité** : un intrant sans substitut arrête la ligne, quel que soit son coût (combustible nucléaire :
  marché de l'ordre d'un à deux milliards, environ 70 % de l'électricité française ; tantale des condensateurs : sans
  lui, pas d'électronique embarquée). Le poids d'un lien matériau → secteur suit la valeur de la production qui en
  dépend et la difficulté de remplacer le matériau (indice de substitution, stocks, délai), pas sa part du chiffre
  d'affaires. Base possible : importance économique et indice de substitution de la méthode de la Commission européenne
  (liste des matières premières critiques, 2023).
- **Le goulot de la chaîne** : `omega_knowledge.PRODUCERS` donne une seule part par matériau, surtout d'extraction
  (lithium : Australie 47 %, Chine 14 %). L'étranglement est souvent au raffinage, à la séparation ou à la
  transformation (lithium, cobalt, terres rares, aimants : Chine). Il faut des parts par étape et retenir l'étape la
  plus concentrée. Une restriction au raffinage perturbe les lignes de production et la logistique sans toucher leur
  secteur. Les liens corridor → matériau lisent la même table.
- **Les provenances réelles** : le tantale « rwandais » (21 %) est en partie extrait au Kivu ; une escalade au Kivu
  touche en pratique 63 % de l'offre, pas 42 %. À instruire avec les rapports du Groupe d'experts de l'ONU sur la RDC.
- Défense : la demande (couche lente, contrats pluriannuels) et la rupture d'un matériau (couche rapide) s'opposent ;
  les séparer par couche d'inertie plutôt que les additionner.

### O2-bis — contagion, mandataires, guerre asymétrique

- **Contagion entre théâtres** (hypothèse de l'auteur : Éthiopie–Érythrée → Grands Lacs) : canaux indirects (attention
  et moyens des médiateurs, flux d'armes et de combattants par le Soudan, puissances du Golfe, économie de guerre du
  coltan et de l'or, réfugiés). À mesurer sur l'historique ACLED/UCDP : intensité d'un théâtre qui en précède un
  autre, décalage, tendance commune contrôlée (Buhaug et Gleditsch 2008 : une part de l'effet de voisinage vient de
  facteurs de risque communs). Publiée en estimation bornée ; le lien n'entre que si la mesure le justifie.
- **Mandataires** (observation de l'auteur : l'Iran cherche à peser sur la Corne de l'Afrique par des intermédiaires
  de plus en plus variés). Le graphe suit l'acteur là où il agit (décision du 22/10) et le correctif rattache un
  événement au seul pays qu'il nomme. Un lien parrain → mandataire est une autre relation : il n'entre que lorsqu'une
  source l'établit (champs d'acteurs et d'acteurs associés d'ACLED, rapports des groupes d'experts de l'ONU), avec sa
  date et sa force de preuve, jamais par simple proximité idéologique.
- **Guerre asymétrique** (observation de l'auteur : extrémismes religieux greffés sur des conflits tribaux ou
  territoriaux) : mesurable par la composition des événements ACLED d'un théâtre. Part des engins explosifs, des
  attentats, des violences contre les civils et des enlèvements, comparée à celle des batailles ; nombre d'acteurs
  affiliés à des réseaux transnationaux (État islamique, al-Qaïda : ISCAP/ADF au Nord-Kivu et en Ituri, JNIM et État
  islamique au Sahel, al-Shabaab). La hausse de cette part signale le passage à une logique asymétrique ; elle change
  aussi la durée attendue d'un conflit (demi-vie plus longue, sursauts plus fréquents).
- Santé (demande accrue) et produits de première nécessité (prix dans le pays en guerre) : mêmes causalités de fait,
  à câbler avec leurs sources.

### État de fond : les canaux lents d'une guerre stable (échange du 23/10/2026)

Depuis #121, une guerre au rythme stable sort de la couche rapide (sa preuve s'éteint sans sursaut). Ses effets durables
ne passent pas par l'événement mais par des canaux mesurables ; l'état de fond les mesure directement, pays par pays,
plutôt que de prolonger l'événement. Exemple de l'auteur :

| Étape | Mesure envisagée |
|---|---|
| Guerre dans un grenier à blé (Ukraine, 4 ans) | l'événement (couche rapide) |
| Prix du blé, ruptures d'approvisionnement des pays du Sud | prix du blé ; dépendance de chaque importateur au blé UA/RU (COMTRADE) |
| Crise énergétique (Éthiopie : gallon de diesel vers 5 €, selon la source de l'auteur, non vérifié) | prix local du carburant ; change |
| Revenus du travail en recul | inflation alimentaire et énergétique rapportée aux salaires réels |
| Instabilité chronique, groupes armés (FLPT, Fano) | ACLED : part des violences, acteurs |
| Tension interétatique (Éthiopie–Érythrée : l'Érythrée arme des rebelles éthiopiens par crainte d'une prise d'Assab, accès de l'Éthiopie à la mer Rouge) | événements, mesures d'État, posture navale en mer Rouge |

- **Stress de subsistance** : coût de l'alimentation et du carburant rapporté aux revenus, par pays — l'extension de
  l'ICR (taux d'effort par tranche) aux importateurs fragiles (Éthiopie, Érythrée, Égypte, Yémen, Soudan…). Références :
  Bellemare (2015), Arezki et Brückner (2011) sur prix alimentaires et troubles.
- **Pour le détecteur d'événements (PR b)** : son répertoire ignore l'Érythrée, Assab, le Tigré et l'Amhara. Le lieu
  décide du chemin : « Érythrée » ou « Assab » borde la route de Suez (Bab-el-Mandeb) et atteint les corridors ;
  « Éthiopie », pays sans littoral, n'en atteint aucun. À ajouter : Assab → mer Rouge ; Tigré, Amhara → Éthiopie.

### Points chauds : la rémanence d'un conflit (décision de l'auteur, 23/10/2026)

- Les signaux de l'Oracle mesurent l'attention de la presse, pas l'activité d'un conflit : une guerre ancienne peut
  être masquée (lassitude médiatique, inégalité des niveaux événementiels) et rester un point chaud.
- **Fond (couche lente)** : un conflit reste présent tant qu'il n'est pas clos, même à basse intensité (« comme un
  herpès : sans poussée, on sait qu'il est là ; à la différence qu'un conflit peut finir »). Mesure : l'indice de
  conflit par pays (`investo:conflict_index` : morts ACLED sur 12 mois, plancher de belligérance UCDP, agitation
  rapportée à la normale du pays) ; la clôture se lit dans l'indice, les titres des flux RSS et les posts sociaux
  (cessez-le-feu, accord, fin des combats). Canaux structurels seulement : demande de défense, corridors bordés,
  risque d'approvisionnement chez les producteurs.
- **Choc (couche rapide)** : variation de l'indice ; regain d'attention de la presse (sursaut), où la règle du bruit
  (deux écarts-types) sera réexaminée.
- **Déclencheurs rapides (idée de l'auteur, 24/10/2026)** : les sources RSS et institutionnelles (évacuations
  d'ambassade, avis aux voyageurs, sanctions, fermetures d'espace aérien, mesures d'État) ont quelques heures de
  latence, contre des semaines pour ACLED et l'UCDP. Elles peuvent signaler une bascule (ouverture, escalade,
  **clôture** : trêve, cessez-le-feu) en déclencheur provisoire, borné, qui décroît sans corroboration par la mesure.
- **Guerre et police intérieure (échange du 24/10/2026)** : la criminalité organisée pèse comme un conflit de basse
  intensité et peut atteindre une production (modèle récursif des mafias : violence, captation du capital,
  réinvestissement pour blanchir), à la différence de la criminalité d'opportunité ou de contrainte, qui suit
  l'appauvrissement d'une société. Les groupes armés financés par une économie illicite (pavot en Afghanistan depuis
  les années 1980, coca des guérillas d'Amérique du Sud) sont en guerre interne avec les gouvernements et peuvent
  devenir le pouvoir légitime (Syrie : un ancien chef d'Al-Qaida devenu président, reconnu par les instances
  internationales). Un point chaud alterne alors entre **guerre** (définition des Nations unies ; conflit armé au sens
  de l'UCDP) et **police intérieure** (crime organisé au sens d'Interpol). Deux types de points chauds, et la mesure
  de leurs mutations, sont à construire ; la violence criminelle reste comptée dans le risque pays. Correctif du
  24/10 : seuls les conflits armés au sens de l'UCDP font aujourd'hui un point chaud.
- **Après le relevé du 24/10/2026, 04:23 (échange avec l'auteur)** :
  - *Canal direct et canaux d'intrants.* Une guerre menée à l'étranger menace nettement les agricultures des pays
    soutiens ou sanctionneurs, mais par les intrants : sanctions sur le gaz et le pétrole russes, gaz indispensable
    aux engrais azotés, diesel des livraisons ; baisses de rendement attendues chez les pays dépendants des engrais
    russes, hausse anticipée du blé pour la fin du premier trimestre 2027 (relevé de l'auteur : le blé au-dessus de
    600 en août-septembre 2026). Proposition : le canal direct « violence sur le territoire → offre du producteur »
    au seuil de guerre (60) ; un canal d'intrants explicite (pays producteur ou sanctionné → gaz, engrais azotés et
    potassiques, diesel → agricultures dépendantes, pondéré par la dépendance mesurée, COMTRADE SH 3102/3104/3105),
    décalé dans le temps (engrais du printemps → récolte), au lieu du point chaud « États-Unis » sur le soja. Rejoint
    O4 (complémentarité : un intrant sans substitut).
  - *Opérations clandestines.* Les opérations non revendiquées (« black operations ») échappent à l'UCDP, qui ne code
    que les parties reconnues, et brouillent la presse : une absence de mesure n'est pas une absence d'activité.
    Piste : un acteur « non attribué » plutôt qu'une attribution devinée, et une incertitude élargie (intervalle).
  - *Troubles sociaux.* Une manifestation ne coupe pas une récolte : les effets sont transversaux ou consécutifs
    (grèves des raffineries, des ports et des transports, blocages agricoles ; mai 1968, loi martiale, couvre-feux
    généralisés). Piste : le canal producteur des histoires exclut les troubles sociaux ; un trouble atteint les
    canaux logistiques et énergétiques quand la presse en montre l'effet (grève, blocage), et devient un point chaud
    de « police intérieure » s'il dégénère.
  - *Décisions de l'auteur (24/10/2026, 05:00)* : les trois pistes sont validées (acteur « non attribué » et
    incertitude élargie, « très Dempster-Shafer » ; canal direct au seuil 60 et canal d'intrants ; troubles sociaux
    hors du canal producteur, vers la logistique et l'énergie). Réserve : une guerre extérieure peut aussi provoquer des
    troubles intérieurs aux mêmes effets (mouvements anti-guerre, cinquièmes colonnes, terrorisme). Question d'étude de
    l'auteur : les mouvements sociaux des années 1960 ont-ils pesé sur les rendements agricoles, et pourquoi ?

### Chantier suivant (après la fin complète de celui-ci) : profondeur historique

1. Synchronisation des troubles : nombre de pays ayant une histoire « troubles sociaux » jeune ou en sursaut, chaque
   jour, à partir du déploiement du détecteur corrigé (#122).
2. Couche structurelle par pays (Goldstone, Turchin) : mobilisation des masses (taux d'effort, salaires réels),
   surproduction des élites (chômage des diplômés et des jeunes), détresse fiscale de l'État (dette, écarts de taux).
3. Analogies factuelles (1841 → 1848 : émeutes du recensement Humann, suppression du Conseil d'État polonais,
   pronunciamiento de Pampelune et assaut du palais à Madrid) : bases d'événements par pays et par an (Banks CNTS
   depuis 1815, payante ; Mass Mobilization 1990-2020 ; GDELT depuis 1979).
4. Archiviste dynamique : les sources interrogées (Bibliothèque du Congrès, Chronicling America, Gallica, Europeana,
   Wayback Machine) ne rendent pas de résultat (constat de l'auteur) ; seules les sources PDF hebdomadaires, le RAG et
   les flux alimentent. À auditer en premier.

### Canal d'intrants : évaluation des sources (24/10/2026, soir)

Sources proposées par l'auteur et par moi, interrogées depuis l'environnement de développement le 24/10/2026.

| Source | Réponse | Contenu utile | Fraîcheur | Verdict |
|---|---|---|---|---|
| Banque mondiale `AG.CON.FERT.PT.ZS` (API déjà utilisée) | 200 | consommation d'engrais en % de la production nationale : la **dépendance aux importations**, tous pays (FR 989, BR 855, IN 149, US 101, CN 96) | annuelle, 2024 (MAJ 08/10/2026) | **retenue** ; les États-Unis répètent 100,79 sur 2022-2024 (valeur reconduite probable) |
| Banque mondiale `AG.CON.FERT.ZS` | 200 | kg d'engrais par hectare arable (BR 397, CN 393, IN 214, FR 155, US 128) | annuelle, 2024 | **retenue** (intensité par pays) |
| Banque mondiale, *Pink Sheet* mensuel | 200 (xlsx) | prix mondiaux : urée, DAP, TSP, chlorure de potassium, gaz Europe et États-Unis, blé, maïs, soja, riz | mensuelle, **septembre 2026** | **retenue** (chocs de prix, couverture mondiale) ; gaz Europe 18,1 → 25,4 $/MMBtu de juillet à septembre |
| INSEE IPAMPA, base 2020 (`IPAGRI-BASE-2020`, SDMX ouvert) | 200 | prix d'achat des agriculteurs : carburants, engrais azotés, phosphatés, potassiques, composés | mensuelle, **août 2026** | **retenue** pour la France ; carburants 204,1 → 249,1 de juin à août (la crise du diesel agricole, mesurée). La série jointe par l'auteur (IPPAP 010776418) est le prix des **produits** agricoles, utile en sortie, pas en entrée |
| Commission européenne, agridata (API engrais) | 200 (après redirection vers api.tech.ec.europa.eu) | prix N, P, K en €/t | mensuelle, septembre 2026 | **retenue**, mais agrégat UE seulement (279 lignes « European Commission », aucune par État) |
| Eurostat `aei_fm_usefert` | 200 | consommation d'azote et de phosphore par pays (t) | annuelle, 2024 | **retenue** pour l'UE (complète la Banque mondiale) |
| COMTRADE (connecteur existant) | — | importations SH 3102/3104/3105 par partenaire : la part de la Russie, de la Biélorussie, de la Chine | annuelle | **retenue** (dépendance par fournisseur), sous le gouverneur de quotas |
| FRED | 200 | PPI des engrais azotés américains (PCU325311325311, septembre 2026) ; diesel NY Harbor (DDFUELNYH) | mensuelle / quotidienne | **retenue** pour les États-Unis et le diesel mondial |
| FAOSTAT (RFN) | **521** (serveur d'origine injoignable, deux essais) | usage par nutriment, production, importations | annuelle | à réessayer ; la Banque mondiale en reprend l'essentiel |
| VisioNet (FranceAgriMer) | **403** (accès automatisé refusé) | prix des marchés agricoles français | — | écartée pour la collecte automatique |
| Trading Economics | **410** (compte invité supprimé) | couverture mondiale | — | écartée : payante |

Diesel (correction de l'auteur) : l'alias « diesel » → Brent est juste, le Brent étant la base de raffinage des
carburants lourds (le WTI sert surtout à l'essence). Le *crack spread* existe déjà dans le sous-module Pétrole
(`Flask/tasks/refining_tasks.py`, clé `oil:refining:overview` : 3-2-1 sur le Brent et le WTI, fioul domestique NY Harbor
DHOILNYH) ; le canal d'intrants le lit au lieu d'une nouvelle série. Côté agriculteur : IPAMPA carburants (France).

Dempster-Shafer et années antérieures (décision de l'auteur) : les valeurs annuelles anciennes (dépendance, intensité)
sont lues en **tranches de niveau** par rapport à la série du pays (sa propre histoire), avec un intervalle, et non
comme une valeur ponctuelle du jour.

### Canal d'intrants, PR B : flux par bloc (échange du 24/10/2026, soir)

- Nuance de l'auteur : un pays sanctionné ne perd pas ses ventes d'engrais, il les redirige (engrais russes vers la
  Chine, l'Afrique, l'Inde). Le choc frappe les importateurs qui appliquent les sanctions ; ce qui reste au fournisseur
  dépend de la stabilité des volumes et de la monnaie de transaction. La production d'engrais se répartit entre trois
  blocs (UE et partenaires, États-Unis et partenaires, BRICS) : comparer leurs évolutions (volumes, prix, parts) donne
  la direction des flux.
- Sources BRICS testées (24/10/2026) : `brics.ibge.gov.br` 403 depuis le serveur et le développement (vérification
  Cloudflare), API `servicodados.ibge.gov.br` injoignable ; dépôt *BRICS-EDA* : projet d'étudiants sur les indicateurs
  de la Banque mondiale (déjà interrogée à la source) ; archive BRICS 2026 (Inde) : 403 (CloudFront), et ce sont des
  documents, pas des flux chiffrés (déclencheur institutionnel possible plus tard). Base retenue : COMTRADE, avec les
  déclarations des importateurs pour la Russie et la Biélorussie (qui ne déclarent plus depuis 2022).
- Suite (auteur) : un sous-module « Intrants agricoles » du Quant-Lab, à côté de « Pétrole », avec tableaux
  comparatifs par bloc mis à jour dynamiquement, et des endpoints lus par OMEGA et le Trade-Bot (PR C).
- Attentat isolé (décision de l'auteur, 25/10/2026) : aucun risque d'offre, sauf si l'auteur est lié à un État
  producteur et que les gouvernements rompent leurs relations (exemple de l'auteur : un attentat indépendantiste chinois
  à Khabarovsk pèserait sur le commerce sino-russe sans l'arrêter ; « la première des armes des États, c'est
  l'économie »). Règle empirique appliquée : le canal d'offre des histoires exige une guerre mesurée sur le territoire.
  Le motif « attentat → rupture → commerce » passe par les mesures d'État et le détecteur de bascule ; le capter
  directement demanderait un traitement supplémentaire (attribution de l'auteur à un État).
- Archive BRICS 2026 (Inde) : accessible depuis la France (filtrage géographique de nos serveurs). Ce sont des notes
  d'orientation par secteur (exemple fourni par l'auteur : *Food and Nutrition Security… Issues Note, BRICS 2025*,
  6 pages : 30 % des terres agricoles mondiales, projet de mécanisme de financement des importations par la NDB face
  aux flambées du prix des engrais et de l'énergie). Usage : contexte qualitatif pour l'Archiviste et le RAG (dépôt
  manuel), pas de séries chiffrées.
- Droits de douane européens sur les engrais russes et biélorusses (source institutionnelle fournie par l'auteur,
  Access2Markets, 23/07/2025 ; règlement (UE) 2025/1227, applicable au 1er juillet 2025) : azotés (SH 3102) et
  composés (3105) taxés à 6,5 % plus un prélèvement de 40 et 45 €/t (2025-2026), 60 et 70 (2026-2027), 80 et 95
  (2027-2028), puis 315 et 430 €/t à partir du 1er juillet 2028 (barème vérifié sur le texte du règlement, art. 1er,
  par. 2 ; « 430 €/t pour les deux » était une erreur, corrigée) ; potasse (3104) non visée. Seuils de volume
  (2,7, 1,8, 0,9 Mt par campagne : palier final imposé sous 21 jours) et surveillance des prix pendant quatre ans
  (suspension possible des droits sur les autres origines) : déclencheurs institutionnels à brancher plus tard. Confirmé par les flux mensuels (azotés −21,4 pts, composés −14,7 pts, potasse −3,5 pts) et par le
  pic de juin 2025 (54,3 %) avant l'entrée en vigueur : motif « annonce d'une mesure datée → stockage → rupture ».
  Access2Markets est une source candidate de déclencheurs institutionnels datés (mesures commerciales de l'UE).
- Motif « mesure datée → stockage → rupture » (décision de l'auteur, 25/10/2026) : la PR B2 lit l'échéancier vérifié
  (`Flask/lib/scheduled_measures.json`) dans les 60 jours ; l'apprentissage automatique du motif (amplitude et délai du
  stockage avant une mesure, appris sur les cas de l'archive) viendra quand l'archive comptera plusieurs cas. Mise en
  garde de l'auteur : en phase de multipolarisation, le signal risque d'être sous-estimé plutôt que surestimé ; la
  plausibilité ne doit pas être rabotée.

