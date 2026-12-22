# Le poids conflit → marchés d'OMEGA, mesuré par canaux (PROTOCOLE FIXÉ le 15/11/2026)

Brouillon du 14/11/2026, écrit à la demande de l'auteur après le résultat P11 de l'étude multi-blocs (addendum 103) :
après les 32 crises interétatiques de l'étude, les marchés nationaux des pays en crise ne baissent pas au-delà de
l'ordinaire (case « même pays » : médiane -0,10 % à 1 séance, -0,76 % à 5 séances, 50 mesures ; aucune des 84 cases
soutenue, 2,66 attendues par hasard). L'auteur juge ce résultat contre-intuitif au regard de la réalité ressentie. Ce
protocole cherche l'effet là où OMEGA le transmet, canal par canal. Rien n'est calculé avant sa validation ; une fois
validé, il est fixé et les résultats s'ajoutent dessous sans le modifier (règle de l'addendum 85).

## Ce que le poids fait aujourd'hui (relu dans le code le 14/11/2026)

- `omega_knowledge.PROPAGATION_MATRIX[('conflict', 'financial')]` = poids 0,75, latence 2 h, demi-vie 5 jours ;
  commentaire d'origine : « HFT + anticipation → repricing en 2h ; mean-reversion sous 5 jours si pas d'escalade ».
  Origine non vérifiée (addendum 103, P11).
- Le graphe (`omega_graph`, propagation temporelle) inscrit ces paramètres sur chaque lien d'un nœud du domaine
  « conflict » vers un nœud du domaine « financial ». Tout nœud de type `event` est rangé dans le domaine « conflict » :
  une élection, des troubles sociaux, des sanctions ou une crise politique reçoivent le même poids qu'une guerre.
- Le poids n'entre pas dans les directions d'OMEGA (`omega_directions`). Il entre dans le score de résonance
  (`omega_resonance_scorer` : amplitude propagée = amplitude de la source × poids × 2^(-âge/demi-vie), après la
  latence), lu par le Trade-Bot : couche géopolitique de base du v1 (`signal_aggregator`, `omega_resonance`) et lecture
  archivée du v2 (`v2_inputs`). Son usage exact dans la conviction du v2 est à relire avant toute décision.
- Il sert aussi au relevé des « non-résonances » (propagations attendues mais absentes du graphe).

## C1. Questions

1. Après une crise interétatique, les canaux par lesquels OMEGA transmet un conflit bougent-ils au-delà de l'ordinaire,
   dans le sens attendu ?
2. Si oui, à quelle vitesse l'effet s'éteint-il (la demi-vie de 5 jours tient-elle) ?
3. Le poids d'un conflit doit-il valoir pour les autres types d'événements (élection, troubles, sanctions) ?

## C2. Événements

a. Les 32 crises interétatiques de l'étude multi-blocs (`multibloc_events`, groupe « interetatique », 1999-2025), dans
   leur état fixé le 11/11/2026, CONFUSION comprises (mesurées, publiées, hors de l'estimation ; variante qui les inclut).
b. Les grandes guerres récentes, pour les canaux mondiaux (décision de l'auteur du 14/11/2026 : le nombre de pays
   impliqués le justifie), sur la liste C2b, sourcée et validée avant tout calcul. Elles n'entrent pas dans les cases
   « même pays » (leurs pays n'ont pas de marché dans l'archive), seulement dans les canaux mondiaux et les changes.
   Les deux groupes sont lus à part, puis ensemble.

### C2b. Grandes guerres : dates confirmées le 15/11/2026, liste validée par l'auteur le même jour

Le choc est le moment où l'information devient publique (règle de l'étude multi-blocs), en UTC. Relecture du 15/11/2026
sur sources datées (presse et chronologies citées) ; une heure non établie à l'heure près est « inconnue » et suit la
règle de P4 (base : dernière clôture avant le jour du choc, à l'heure locale du lieu du choc). Un choc tombé un jour sans
séance (samedi, dimanche) a pour base la dernière clôture d'avant ; la séance 0 est la suivante.

| Choc (UTC) | Événement | Source et lecture |
|---|---|---|
| 20/03/2003 03:16 | Début de l'invasion de l'Irak | PBS NewsHour : frappes vers 5 h 35 à Bagdad (9 h 25 du soir à New York, le 19) ; discours de G. W. Bush à 22 h 16 EST (03 h 16 UTC). Choc public : le discours |
| 08/08/2008, heure inconnue (Tbilissi) | Guerre russo-géorgienne | Civil.ge (chronique du 08/08/2008) ; offensive géorgienne sur Tskhinvali dans la nuit du 7 au 8, entrée des forces russes par le tunnel de Roki le 8 |
| 27/02/2014, heure inconnue (Simferopol) | Prise de la Crimée : hommes armés au parlement et au gouvernement de Crimée | Moscow Times, RIA Novosti (27/02/2014). Décision de l'auteur du 15/11/2026 : le 27/02, premier acte armé public ; variante publiée, hors règle : le 01/03/2014 (autorisation du recours à la force par le Conseil de la Fédération, un samedi). L'incendie de la Maison des syndicats d'Odessa (02/05/2014, 48 morts dans la journée) est postérieur et intérieur : hors de la liste |
| 14/09/2019 01:00 (samedi) | Attaque d'Abqaiq et Khurais | Vers 4 h, heure saoudienne (Iran Primer, USIP ; Wikipédia) |
| 03/01/2020, heure inconnue (Bagdad) | Mort de Qassem Soleimani | Frappe vers 1 h à Bagdad, le 2 au soir aux États-Unis (Iran Primer) ; l'annonce du Pentagone suit de quelques heures |
| 24/02/2022 02:55 | Invasion de l'Ukraine par la Russie | Annonce de V. Poutine peu avant 6 h, heure de Moscou (Moscow Times, 24/02/2022) ; frappes quelques minutes après |
| 07/10/2023 03:30 (samedi) | Attaque du Hamas contre Israël | Barrage de roquettes vers 6 h 30, heure d'Israël (UTC+3) ; Al Jazeera : infiltrations annoncées à 7 h 40 (04 h 40 GMT). Reuters écrit « 0430 GMT » pour 6 h 30 : écart d'une heure noté, sans effet (samedi) |
| 19/11/2023, heure inconnue (dimanche) | Saisie du Galaxy Leader, début des attaques houthies en mer Rouge | Wilson Center, Iran Primer |
| 11/01/2024 23:30 | Premières frappes américano-britanniques au Yémen | Janes : vers 2 h 30, heure locale, le 12 ; déclarations américaine et britannique le 11 au soir (heure de New York) |
| 13/04/2024 19:30 (samedi) | Attaque iranienne de drones et de missiles contre Israël | Annonce des Gardiens de la révolution vers 15 h 30, heure de New York (GlobalSecurity, Crisis24 : alerte de 20 h 25 UTC) |
| 01/10/2024 16:30 | Seconde attaque iranienne contre Israël | L'armée israélienne annonce l'attaque vers 19 h 30, heure d'Israël (UTC+3) : pendant la séance de New York |
| 26/10/2024, heure inconnue (Téhéran) | Frappes israéliennes en Iran | Explosions pendant plusieurs heures à Téhéran (Al Jazeera) ; heure non établie |
| 13/06/2025, heure inconnue (Téhéran) | Frappes israéliennes en Iran (guerre de douze jours) | Début dans la nuit du 12 au 13 (heure d'Iran) ; Iran : riposte le 13 au soir |
| 22/06/2025, heure inconnue (Téhéran, dimanche) | Frappes américaines sur Fordo, Natanz et Ispahan | Le 21 au soir aux États-Unis, le 22 en Iran (The Week, Forecast International) |
| 28/02/2026 06:10 (samedi) | Guerre des États-Unis et d'Israël contre l'Iran (Epic Fury, Roaring Lion) | CRS (R48887) ; Israël annonce l'attaque à 8 h 10 heure locale, D. Trump à 2 h 30 heure de New York (07 h 30 UTC) |

Écartés de la liste (décision de l'auteur du 15/11/2026) : les épisodes postérieurs de la guerre de 2026 (cessez-le-feu
d'avril, reprise des frappes à la fin de juin) et les attaques iraniennes de 2026 sur les pays du Golfe, effets « boule de
neige » du choc du 28/02 ; un cessez-le-feu relève de l'option B (désescalade), sous son propre protocole.

### C2c. Heures : tout en UTC, chaque série à sa propre clôture

Le serveur et l'étude travaillent en UTC (remarque de l'auteur du 14/11/2026 : des données de presque tous les fuseaux).
Ce n'est pas incompatible avec des clôtures locales : comme P4, chaque clôture est convertie en instant UTC par son
fuseau (heure d'été comprise, `zoneinfo`), et le choc est un instant UTC ; la base est la dernière clôture strictement
avant le choc. Les écarts ne viendraient que d'une clôture mal attribuée à une série : elles sont donc fixées série par
série, d'après les métadonnées de Yahoo relevées le 14/11/2026 (essai depuis le conteneur de développement) :

| Séries | Journée d'une barre quotidienne | Clôture retenue |
|---|---|---|
| Changes `=X` (USD/TRY, USD/INR, USD/TWD, USD/KRW, USD/PKR, USD/KZT, USD/PHP, USD/JPY, EUR/CHF) | journée de Londres | 23 h 59, Europe/London |
| Brent `BZ=F`, or `GC=F`, indice dollar `DX-Y.NYB` | journée de New York (00 h 00 - 23 h 59) | 23 h 59, America/New_York |
| VIX `^VIX` | séance du CBOE | 15 h 15, America/Chicago |
| Défense `ITA`, actions mondiales `ACWI` | séance de New York | 16 h 00, America/New_York |

Retenir la fin de la journée d'une barre, et non une heure de règlement plus tôt, garantit que la base précède le
choc : un choc survenu pendant la journée d'une barre a pour base la barre précédente, et le jour du choc est toujours
dans la fenêtre (aucune lecture de l'avenir). Vérifié dans le code le 15/11/2026 : l'archive date chaque séance par la
date de la barre Yahoo dans le fuseau de sa bourse (`prices.yfinance_fetch`, `stamp.date()` d'un index daté dans ce
fuseau) ; la journée d'une barre de l'archive est donc celle du tableau. Le prix d'une barre de contrat à terme (règlement ou dernier échange) n'est
pas documenté par Yahoo : limite écrite (C6).

## C3. Canaux et sens attendu (fixés avant les résultats)

| Canal | Série de l'archive | Sens attendu après une crise |
|---|---|---|
| Pétrole | Brent `BZ=F` | hausse |
| Or | `GC=F` | hausse |
| Volatilité | `^VIX` | hausse |
| Défense | ETF `ITA` | hausse |
| Valeur refuge, yen | `USDJPY=X` | baisse (le yen s'apprécie) |
| Valeur refuge, franc suisse | `EURCHF=X` | baisse (le franc s'apprécie) |
| Dollar | `DX-Y.NYB` | sans sens fixé : test des deux côtés, publié, hors usage |
| Actions mondiales | `ACWI` | baisse |

| Change du pays en crise | `USDTRY=X`, `USDINR=X`, `USDTWD=X`, `USDKRW=X`, `USDPKR=X`, `USDKZT=X`, `USDPHP=X`, `USDCNY=X`, `USDJPY=X` | hausse (la monnaie du pays se déprécie), pour chaque pays partie |

Changes ajoutés à l'archive des prix le 14/11/2026 (décision de l'auteur) ; essai du même jour : séries depuis 2002-2005
(USD/TRY depuis 2005), à rattraper par l'archive avant le calcul. Le yen est lu comme valeur refuge (baisse) pour une
crise qui ne touche pas le Japon, comme change du pays (hausse) pour une crise où le Japon est partie. Un événement
antérieur à la première séance d'une série est absent pour ce canal, avec sa raison, jamais un zéro.

## C4. Fenêtres, placebo, règle

- Fenêtres : 1, 5 et 20 séances ; décision à 5 séances (celle de l'étude multi-blocs). La latence de 2 h n'est pas
  mesurable sur des clôtures quotidiennes : elle reste non mesurée, dite comme telle.
- Placebo : pour chaque canal, toutes les fenêtres de 5 séances dont la base est à plus de 20 séances de toute crise
  interétatique de l'étude.
- Règle par canal (miroir de P7) : soutenu si au moins 5 événements sont mesurés, si la majorité va dans le sens
  attendu, et si la médiane dépasse le 75e centile du placebo (hausse attendue) ou passe sous son 25e centile (baisse
  attendue). Publiés : n, médiane, intervalle bootstrap (2 000 tirages, graine 20261111, 5e et 95e centiles), probabilité
  de permutation, et le nombre de canaux soutenus attendu sans aucun effet.
- Extinction (question 2), lecture descriptive pour un canal soutenu : rapport des médianes à 20 et à 5 séances, et
  demi-vie implicite, comparée aux 5 jours de la matrice.

## C5. Usage prévu (validé par l'auteur le 14/11/2026)

- Canal soutenu : le poids reste sur les liens d'un conflit vers ce canal, publié comme « sens soutenu, ampleur non
  calibrée » ; une calibration de l'ampleur demanderait son propre protocole.
- Canal non soutenu avec au moins 5 événements : le lien d'un conflit vers ce canal ne propage plus de résonance (aucun
  poids, absent plutôt que supposé).
- Moins de 5 événements : le poids reste, marqué « non mesuré ».
- Question 3 (décision de l'auteur du 14/11/2026) : tant qu'un type d'événement autre qu'un conflit n'a pas été mesuré
  (élection, troubles sociaux, sanctions, crise politique, crise diplomatique, choc de marché, crise énergétique), le
  poids d'un conflit ne lui est plus appliqué. Les conflits armés internes (guérillas, guerres contre les cartels)
  restent des conflits (`conflict_escalation`) et gardent le poids des canaux soutenus, sans être mesurés par cet
  échantillon interétatique : limite écrite (C6). Remarque de l'auteur : un module consacré à la criminalité serait une
  évolution naturelle du système (les comptabilités nationales, INSEE et Eurostat, mesurent le poids du trafic de drogue
  dans l'économie).
- Toute modification est une décision datée de l'auteur, consignée dans la table des dates de bascule, appliquée aux
  deux moteurs de la même façon.

## C6. Ce que l'étude ne dit pas

Aucune causalité : un mouvement après un choc peut avoir d'autres causes (d'où le placebo). Les conflits armés internes
ne sont pas mesurés ; le prix d'une barre de contrat à terme chez Yahoo (règlement ou dernier échange) n'est pas
documenté. Les crises de l'échantillon
sont surtout indo-pakistanaises et sino-taïwanaises ; les grandes guerres dont les pays n'ont pas de marché coté dans
l'archive (Russie, Ukraine, Iran) n'y sont pas, sauf par leurs effets sur les canaux mondiaux, que cette étude ne mesure
qu'à travers les chocs de la liste. Les doublures des tests prouvent le calcul, pas le résultat.

## Décisions de l'auteur (14/11/2026)

1. Canaux et sens attendus (C3) : validés ; les changes des pays en crise sont ajoutés.
2. Heures : tout en UTC, chaque série à sa clôture propre (C2c), comme P4.
3. Usage (C5) et restriction du poids aux seuls conflits : validés.
4. Grandes guerres récentes : ajoutées aux canaux mondiaux (C2b).

5. Liste C2b validée le 15/11/2026 : la Crimée au 27/02/2014 (variante au 01/03, publiée hors règle) ; les épisodes
   postérieurs de la guerre de 2026 ne sont pas comptés.

Le protocole est fixé le 15/11/2026, avant tout calcul ; les résultats s'ajouteront sous l'addendum 111 sans le
modifier.
