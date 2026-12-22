# Règles du projet Geopol Analytics

Ce fichier fixe les règles de tout travail sur ce dépôt. Ses règles ne se négocient pas avec le confort
d'une livraison : en cas de conflit, elles l'emportent. Elles viennent de deux constats, le chantier « vérité des
données » de mars 2026 et l'audit du 16/10/2026 (`Flask/modules/economic/AUDIT_DONNEES_2026-10-16.md`) : des façades
vides, des valeurs fabriquées présentées comme mesures, et des tests écrits pour rassurer plutôt que pour vérifier.

## Vérité des données

1. **Une donnée absente reste absente** : `None`, avec sa provenance. Jamais 0, 50, 100, une moyenne, une part
   inventée, une valeur d'une autre série ou une valeur ancienne non datée à sa place.
2. **Toute valeur publiée porte sa classe** : mesurée (source, date, âge), estimée (méthode et bornes), statique
   (référence sourcée et millésimée), absente.
3. **Aucun repli chiffré n'entre dans un calcul** : `.get(x, 0)`, `or 50`, constante « par défaut » ne nourrissent
   jamais un score, un composite, une conviction ni une entrée du Trade-Bot. Un zéro qui est une vraie mesure est
   commenté comme tel.
4. **Une source qui échoue le dit** : échec explicite (`success: False`, raison), jamais un succès vide ou des zéros.
5. **Une étiquette dit la vérité** : jamais `live_apis`, `REAL_DATA` ou « mesuré » sur une valeur qui ne l'est pas.
6. **Une façade non branchée le dit** (« non disponible ») au lieu d'afficher des valeurs plausibles.
7. **Les estimations sont des intervalles** quand l'incertitude est connue : bornes publiées, largeur traitée comme
   de l'ignorance par les moteurs (croyance, plausibilité).
8. **Une indication absente vaut mieux qu'une indication fausse** (règle de l'auteur du 28/10/2026) : un lieu, un pays,
   une attribution ou une direction que les données ne permettent pas d'établir restent absents. Les sorties du système
   nourrissent le Trade-Bot, dont les performances ne dépendent que de la fiabilité de ses sources et de la justesse
   d'OMEGA, le cœur du système : une fausse indication ne se pardonne pas.
9. **Une valeur par défaut d'un schéma n'est pas une mesure** : une colonne remplie par son `DEFAULT` (langue `fr` des
   flux RSS, par exemple) ne sert à aucun calcul.

## Outils et code existants

1. **On utilise d'abord ce qui existe déjà dans le système** (modules, bibliothèques installées, tables, règles déjà
   tranchées dans un autre module) avant d'ajouter quoi que ce soit.
2. **En cas de doute sur ses capacités, on les vérifie par un essai** sur des cas réels, et on consigne le résultat
   (ce qui marche, ce qui ne marche pas), au lieu de les supposer. Cela vaut aussi pour le schéma des tables : une
   colonne peut être ajoutée par la migration d'un module (`rss_feeds.country`, par le Politico-Meter), pas seulement
   par le `CREATE TABLE`.
3. **Le logiciel ne présuppose aucune aire d'étude** (règle de l'auteur du 29/10/2026) : ce sont les choix de
   configuration (thèmes, flux, réseaux sociaux) qui la définissent, pour des mesures quasi mondiales. Un flux porte le
   pays de son édition, ou rien ; jamais une catégorie « international ». Le flux d'une institution transnationale ou
   supranationale (UE, ONU) n'a pas de pays d'édition : il porte le bloc de son institution, jamais un pays (décision du
   29/10/2026). La distinction national / international
   n'existe que dans le Politico-Meter et OSoME, pour mesurer l'adhésion aux politiques des personnalités inscrites,
   pays par pays : elle s'y calcule par rapport au pays de chaque personnalité, à partir du pays du flux.

## Tests honnêtes

1. Un test de correction **échoue d'abord sur l'ancien code**, puis passe : le montrer dans la PR.
2. Un test ne vérifie jamais une valeur que le code fabrique lui-même ; il vérifie le comportement face à une entrée
   réelle, absente ou en échec.
3. Les doublures (fausses API, faux Redis) prouvent la logique, **pas les données réelles** : le dire, et donner la
   commande qui permet de contrôler les vraies valeurs sur le serveur.
4. Ne jamais affaiblir, sauter, désactiver ou contourner un test pour obtenir du vert.

## Méthodologie publique (`templates/methodology.html`)

1. **Le corps décrit le système tel qu'il fonctionne aujourd'hui**, au présent, sans « depuis le… », « ne… plus »,
   « auparavant » ni étiquette de version ou de date dans les titres. Une évolution **réécrit** la section concernée ;
   elle n'ajoute pas de carte datée à côté de l'ancienne.
2. **Chaque changement de méthode ajoute une ligne au Journal des méthodes** (§08) : date, module, changement et sa
   raison (le défaut de l'ancienne méthode quand c'en est un), référence (PR, addendum de l'audit).
3. **Une date reste dans le corps quand elle date une mesure ou un engagement** : relevé (« mesuré le 17 octobre »),
   millésime d'une référence, protocole fixé avant tout résultat, début d'une série. Pas quand elle date l'entrée en
   service d'une méthode.
4. La page est rédigée en anglais. Les numéros de section suivent la fonction (collecte, analyse, corrélation,
   synthèse, surveillance, Trade-Bot, rétroaction) ; un renvoi `&sect;` vers une section qui n'existe plus est un défaut.

## Compte rendu

- Dire ce qui n'a **pas** été vérifié, et les défauts trouvés en chemin, y compris ceux qu'on a soi-même introduits.
- Aucune affirmation de réussite sans preuve (sortie de test, commande, capture).
- Une décision qui change les entrées des moteurs du Trade-Bot pendant la période fantôme est datée et consignée dans
  l'archive des observations, et touche les deux moteurs de la même façon.
